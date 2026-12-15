"""
FileManager views - API for file browsing and management.
"""
import os
import json
import mimetypes
import logging
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.http import JsonResponse, FileResponse, HttpResponse, HttpResponseBadRequest
from django.views.decorators.http import require_POST, require_GET, require_http_methods
from django.core.files.storage import default_storage
from django.utils.http import content_disposition_header

from .models import UserFile, MountedFolder
from wama.accounts.views import get_or_create_anonymous_user
# FORME du chemin d'app en UN SEUL endroit (`app_media_dir`) : préalable au domicile
# unique par utilisateur — 30 littéraux remplacés ici le 2026-09-11.
from wama.common.utils.media_paths import app_media_dir

logger = logging.getLogger(__name__)


def get_user(request):
    """Get current user or anonymous user."""
    return request.user if request.user.is_authenticated else get_or_create_anonymous_user()


#: Ce que lit un membre qui nomme un dossier LOCAL du serveur.
LOCAL_FOLDER_REFUSAL = ("Un dossier local du serveur se connecte par un administrateur. Vous pouvez "
                        "connecter un partage réseau (\\\\serveur\\partage) ou un nuage (adresse web).")


def local_folder_allowed(user) -> bool:
    """Connecter un dossier LOCAL du serveur — en parcourir l'arbre, en lire les fichiers — est
    réservé aux ADMINISTRATEURS (décision de Fabien du 2026-11-06, audit de sécurité : un membre
    connectait n'importe quel dossier du serveur, `.env` compris, puis le lisait — c'était le reste
    n° 1 de `PROFILES_PERMISSIONS §1.5bis`). Un membre garde les dossiers DISTANTS : partage réseau,
    nuage. Domicile UNIQUE de la règle : la connexion, le parcours (`api_browse_fs`), la recherche
    (`api_find_folder`) et la validation d'un chemin la lisent ici."""
    from wama.accounts.permissions import is_admin_tier
    return is_admin_tier(user)


def user_temp_path(user, rel_path: str):
    """Le chemin ABSOLU et RÉSOLU d'un chemin relatif à `MEDIA_ROOT` qui doit vivre dans le dossier
    TEMPORAIRE de `user` — ou None s'il en sort. C'est la frontière d'une ÉCRITURE (dépôt d'un
    dossier, déplacement) : un `..` fabriqué par l'assainisseur, un lien, un préfixe jumeau
    (`temp2`) sortaient du dossier par la seule comparaison de chaînes (audit du 2026-11-06).
    La résolution sous `MEDIA_ROOT` est celle du dépôt (`media_paths.resolve_under_media_root`) ;
    ici s'ajoute la frontière du dossier temporaire du compte."""
    from wama.common.utils.media_paths import OutsideMediaRoot, resolve_under_media_root
    try:
        target, _rel = resolve_under_media_root(
            str(rel_path or '').replace('\\', '/').lstrip('/'), must_exist=False)
    except (OutsideMediaRoot, OSError, RuntimeError):
        return None
    temp = (Path(settings.MEDIA_ROOT).resolve() / 'users' / str(user.id) / 'temp').resolve()
    if target == temp or target.is_relative_to(temp):
        return target
    return None


def get_user_media_root(user):
    """Get the media root path for a specific user."""
    return Path(settings.MEDIA_ROOT)


def _app_folders_config(user_id):
    """La DÉCLARATION des dossiers d'app de l'arbre — lue par l'arbre (le détecteur de
    changements `api_tree_mtime` qui la lisait aussi est retiré le 2026-10-13 : sa surveillance
    périodique n'était plus appelée depuis le 17/03, l'arbre suit les événements des apps).

    ⚠ DÉRIVÉE depuis le 2026-10-02 (route §10.6 point 6.1) : cette fonction écrivait un bloc par
    app — libellé, icône, sous-dossiers —, à tenir à la main à chaque app ajoutée, et citait les
    apps Lab par leur nom. Elle lit maintenant ce que chaque app déclare : son monde
    (`get_app_groups`), son identité (catalogue ou `register_surface`) et ses dossiers
    (`app_media_folders`). Les apps du monde Médias sont listées à plat ; un autre monde est un
    dossier à son nom. Une app de bac à sable n'y figure pas.

    ⚠ Sortie de `build_file_tree` le 2026-09-22 : le détecteur tenait sa PROPRE liste, restée à
    l'ancien domicile après la bascule du 12/09 pendant que l'arbre passait par `app_media_dir`.
    Rien ne cassait : il hachait l'heure de dossiers qui ne recevaient plus rien, et le
    gestionnaire ne se rafraîchissait plus quand une app produisait une sortie. *Deux listes du
    même ensemble finissent par en décrire deux.*

    Pure déclaration : aucune lecture disque (le détecteur est appelé toutes les 5 s).
    """
    from wama.common.app_registry import WORLD_SECTIONS, app_media_folders, get_app_groups

    def _app_node(app, label, icon, color):
        folders = app_media_folders(app)
        if not folders:
            return None
        return {
            'id': app, 'text': label, 'icon': icon, 'color': color, 'app_node': True,
            'children': [
                {'id': f"{app}_{sub.replace('/', '_')}", 'text': text,
                 'path': app_media_dir(app, user_id, sub),
                 # Une sortie se distingue d'une entrée par sa couleur, comme avant.
                 'icon': 'fa fa-folder ' + ('text-success' if sub.split('/')[0] == 'output'
                                            else 'text-secondary')}
                for sub, text in folders],
        }

    by_world = {}
    for group in get_app_groups():
        nodes = by_world.setdefault(group['world'], [])
        for name, entry in group['apps']:
            if entry.get('sandbox'):
                continue
            nodes.append(_app_node(name, entry['label'], entry['icon'], entry.get('color')))
        for surface in group['links']:
            nodes.append(_app_node(surface['app'], surface['label'], f"fas {surface['icon']}",
                                   surface.get('color')))

    config = []
    for world, nodes in by_world.items():        # déjà dans l'ordre des mondes
        nodes = sorted((n for n in nodes if n), key=lambda n: n['text'].lower())
        if not nodes:
            continue
        if world == 'media':
            config.extend(nodes)
        else:
            section = WORLD_SECTIONS[world]
            config.append({'id': f'world_{world}', 'text': section['label'],
                           'icon': f"fa {section['tree_icon']} text-info",
                           'is_category': True, 'world_node': True, 'children': nodes})
    return config


def build_file_tree(user):
    """
    Build a file tree structure for jstree with two collapsible sections:
    - Mes fichiers : temp folder + user-mounted folders
    - Applications : app-specific input/output folders
    """
    media_root = Path(settings.MEDIA_ROOT)
    user_id = user.id

    # ── Section 1 : Mes fichiers ─────────────────────────────────────────
    user_children = []

    temp_node = build_folder_node({
        'id': 'temp',
        'text': 'Temporaires',
        'icon': 'fa fa-folder text-warning',
        'path': f'users/{user_id}/temp',
    }, media_root, user_id)
    if temp_node:
        user_children.append(temp_node)

    for mount in MountedFolder.objects.filter(user=user).order_by('name'):
        user_children.append({
            'id': f'mount_{mount.id}',
            'text': mount.name,
            'icon': 'fa fa-plug text-info',
            'type': 'mount',
            'children': True,
            'data': {'path': f'mounts/{mount.id}', 'mount_id': mount.id,
                     'place_outputs': mount.place_outputs},
        })

    # ── Section 2 : Applications ─────────────────────────────────────────
    app_folders_config = _app_folders_config(user_id)

    app_children = []
    for config in app_folders_config:
        node = build_folder_node(config, media_root, user_id)
        if node:
            app_children.append(node)

    return [
        {
            'id': 'section_user',
            'text': 'Mes fichiers',
            'icon': 'fa fa-home text-body-emphasis',
            'type': 'section',
            'state': {'opened': True},
            'children': user_children,
            'data': {},
        },
        {
            'id': 'section_apps',
            'text': 'Applications',
            'icon': 'fa fa-th-large text-secondary',
            'type': 'section',
            'state': {'opened': False},
            'children': app_children,
            'data': {},
        },
    ]


def build_folder_node(config, media_root, user_id):
    """Build a folder node with its children."""
    node = {
        'id': config['id'],
        'text': config['text'],
        'icon': config.get('icon', 'fa fa-folder'),
        'type': 'folder',
        'state': {'opened': config['id'] == 'temp'},  # Open temp folder by default
        'children': []
    }
    # Nœud d'APP ou de MONDE : le client les reconnaît à ces drapeaux (`node.original`) au lieu de
    # tenir sa propre table d'identifiants — c'est par là qu'il ouvre le dossier de l'app courante.
    for flag in ('app_node', 'world_node'):
        if config.get(flag):
            node[flag] = True
    # Couleur d'IDENTITÉ de l'app (CARD_DESIGN §9), la même que dans le menu : portée par une
    # variable CSS sur l'ancre, lue par `filemanager.css`.
    if config.get('color'):
        node['a_attr'] = {'style': f"--wama-app-color: {config['color']};"}

    if 'path' in config:
        # Leaf folder: return lazy placeholder — jstree will call api_children on expand
        node['data'] = {'path': config['path']}
        node['children'] = True  # jstree lazy-load sentinel
    elif 'children' in config:
        # This is a parent folder with sub-folders
        for child_config in config['children']:
            child_node = build_folder_node(child_config, media_root, user_id)
            if child_node:
                node['children'].append(child_node)

    return node


def scan_folder_files(folder_path, relative_path, user_id):
    """Scan a folder for files and subfolders, returning jstree nodes recursively."""
    nodes = []
    try:
        # Sort: folders first, then files
        items = sorted(folder_path.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))

        for item in items:
            if item.is_dir():
                # Recursively scan subfolder
                subfolder_relative = f'{relative_path}/{item.name}'
                subfolder_children = scan_folder_files(item, subfolder_relative, user_id)

                nodes.append({
                    'id': f'folder_{subfolder_relative}'.replace('/', '_').replace('\\', '_'),
                    'text': item.name,
                    'icon': 'fa fa-folder text-warning',
                    'type': 'folder',
                    'state': {'opened': False},
                    'data': {
                        'path': subfolder_relative,
                    },
                    'children': subfolder_children
                })
            elif item.is_file():
                # Get file info
                stat = item.stat()
                mime_type = mimetypes.guess_type(item.name)[0] or 'application/octet-stream'

                # Determine icon based on mime type
                if mime_type.startswith('image/'):
                    icon = 'fa fa-file-image text-info'
                elif mime_type.startswith('video/'):
                    icon = 'fa fa-file-video text-warning'
                elif mime_type.startswith('audio/'):
                    icon = 'fa fa-file-audio text-success'
                elif mime_type == 'application/pdf':
                    icon = 'fa fa-file-pdf text-danger'
                else:
                    icon = 'fa fa-file text-secondary'

                nodes.append({
                    'id': f'file_{relative_path}/{item.name}'.replace('/', '_').replace('\\', '_'),
                    'text': item.name,
                    'icon': icon,
                    'type': 'file',
                    'data': {
                        'path': f'{relative_path}/{item.name}',
                        'size': stat.st_size,
                        'mime': mime_type,
                        'modified': stat.st_mtime,
                    }
                })
    except PermissionError:
        logger.warning(f"Permission denied scanning {folder_path}")
    except Exception as e:
        logger.error(f"Error scanning {folder_path}: {e}")

    return nodes


def resolve_mount_path(rel_path, user):
    """
    Resolve a virtual 'mounts/<id>[/subpath]' to an absolute Path.
    Returns (abs_path, MountedFolder) or (None, None) if invalid/unauthorized.
    """
    parts = rel_path.strip('/').split('/', 2)
    if len(parts) < 2 or parts[0] != 'mounts':
        return None, None
    try:
        mount_id = int(parts[1])
    except ValueError:
        return None, None
    try:
        mount = MountedFolder.objects.get(id=mount_id, user=user)
    except MountedFolder.DoesNotExist:
        return None, None
    # Re-run _resolve_path on the stored value: on WSL2 a UNC path stored as
    # //server/share must be converted to the actual Linux mount point.
    # On Windows this is a no-op (//server/share is already valid).
    resolved_local = _resolve_path(mount.local_path)
    base = Path(resolved_local)
    logger.warning(f"[Filemanager] resolve_mount_path: local_path='{mount.local_path}' → resolved='{resolved_local}' → base='{base}'")
    subpath = parts[2] if len(parts) == 3 else ''
    if subpath:
        # Prevent path traversal without filesystem I/O (no .resolve()). Un sous-chemin ABSOLU
        # (`mounts/5//etc/x`, `C:/…`) remplaçait la base dans `base / subpath` (audit du
        # 2026-11-06) : il ne désigne rien.
        clean = subpath.replace('\\', '/')
        if '..' in Path(clean).parts or clean.startswith('/') or (len(clean) > 1 and clean[1] == ':'):
            logger.warning(f"[Filemanager] Path traversal attempt blocked: {subpath}")
            return None, None
        target = base / clean
    else:
        target = base
    # Un lien symbolique DANS le dossier connecté (un partage où un tiers écrit) qui vise hors de
    # lui ne désigne rien non plus : jugé sur le chemin RÉEL, au moment de servir.
    real_base = os.path.realpath(base)
    real_target = os.path.realpath(target)
    if real_target != real_base and not real_target.startswith(real_base.rstrip(os.sep) + os.sep):
        logger.warning(f"[Filemanager] Link outside the mounted folder blocked: {subpath}")
        return None, None
    return target, mount


def scan_mount_folder(abs_folder, virtual_prefix):
    """Scan a mounted folder and return jstree nodes with virtual paths."""
    nodes = []
    err_id = f'mount_err_{virtual_prefix.replace("/", "_").replace(":", "_")}'
    try:
        items = list(abs_folder.iterdir())
        items.sort(key=lambda x: (x.is_file(), x.name.lower()))
        for item in items:
            virtual_path = f'{virtual_prefix}/{item.name}'
            safe_id = virtual_path.replace('/', '_').replace('\\', '_').replace(':', '_')
            if item.is_dir():
                nodes.append({
                    'id': f'mount_{safe_id}',
                    'text': item.name,
                    'icon': 'fa fa-folder text-warning',
                    'type': 'folder',
                    'children': True,
                    'data': {'path': virtual_path},
                })
            elif item.is_file():
                stat = item.stat()
                mime_type = mimetypes.guess_type(item.name)[0] or 'application/octet-stream'
                if mime_type.startswith('image/'):
                    icon = 'fa fa-file-image text-info'
                elif mime_type.startswith('video/'):
                    icon = 'fa fa-file-video text-warning'
                elif mime_type.startswith('audio/'):
                    icon = 'fa fa-file-audio text-success'
                elif mime_type == 'application/pdf':
                    icon = 'fa fa-file-pdf text-danger'
                else:
                    icon = 'fa fa-file text-secondary'
                nodes.append({
                    'id': f'mount_{safe_id}',
                    'text': item.name,
                    'icon': icon,
                    'type': 'file',
                    'data': {
                        'path': virtual_path,
                        'size': stat.st_size,
                        'mime': mime_type,
                        'modified': stat.st_mtime,
                    },
                })
    except PermissionError:
        logger.warning(f"Permission denied scanning mount {abs_folder}")
        nodes.append({
            'id': err_id, 'text': 'Accès refusé',
            'icon': 'fa fa-lock text-danger', 'type': 'error', 'children': False,
        })
    except Exception as e:
        logger.error(f"Error scanning mount {abs_folder}: {e}")
        nodes.append({
            'id': err_id, 'text': 'Erreur de lecture',
            'icon': 'fa fa-exclamation-triangle text-warning', 'type': 'error', 'children': False,
        })
    return nodes


@require_GET
def api_children(request):
    """
    Lazy-load children of a specific folder node (called by jstree when expanding).
    Returns file/subfolder nodes for the given path without scanning the whole tree.
    """
    user = get_user(request)
    rel_path = request.GET.get('path', '').strip('/')
    if not rel_path:
        return JsonResponse([], safe=False)

    # Handle mounted folder paths
    if rel_path.startswith('mounts/'):
        abs_path, mount = resolve_mount_path(rel_path, user)
        if abs_path is None:
            return JsonResponse([{
                'id': f'err_access_{rel_path.replace("/", "_")}',
                'text': 'Accès refusé', 'icon': 'fa fa-lock text-danger',
                'type': 'error', 'children': False,
            }], safe=False)
        try:
            import os
            path_ok = os.path.isdir(str(abs_path))
        except OSError as e:
            logger.warning(f"[Filemanager] Mount path check failed for '{abs_path}': {e}")
            path_ok = False
        # Un dossier DISTANT tombé (WSL redémarré) se remonte de lui-même : son secret est gardé.
        if not path_ok and mount.remote_config:
            from wama.filemanager.remote_mounts import ensure_mounted
            if ensure_mounted(mount):
                abs_path, mount = resolve_mount_path(rel_path, user)
                path_ok = abs_path is not None and os.path.isdir(str(abs_path))
        logger.warning(f"[Filemanager] api_children mount: path='{abs_path}' ok={path_ok}")
        if not path_ok:
            import sys
            abs_str = str(abs_path)
            if sys.platform.startswith('linux') and abs_str.startswith('//'):
                err_text = (
                    f'Partage réseau inaccessible depuis WSL2 : {abs_str} — '
                    'montez le partage CIFS dans WSL2 puis re-créez ce montage '
                    'avec le chemin Linux (ex: /mnt/shares/SAVES)'
                )
            else:
                err_text = 'Dossier non accessible (hors ligne ?)'
            return JsonResponse([{
                'id': f'err_offline_{rel_path.replace("/", "_")}',
                'text': err_text,
                'icon': 'fa fa-exclamation-triangle text-warning',
                'type': 'error', 'children': False,
            }], safe=False)
        nodes = scan_mount_folder(abs_path, rel_path)
        return JsonResponse(nodes, safe=False)

    # Le dossier déployé doit être dans l'arbre de CE compte (`in_user_home`, chemin normalisé)
    # ou dans son arbre historique (`is_path_allowed`) : le confinement seul listait les dossiers
    # de tous les comptes, `?path=users` compris (audit de sécurité du 2026-11-06).
    from wama.common.utils.media_paths import in_user_home
    if not (in_user_home(rel_path, user.id) or is_path_allowed(rel_path, user)):
        return JsonResponse({'error': 'Access denied'}, status=403)

    media_root = Path(settings.MEDIA_ROOT)
    folder_path = media_root / rel_path

    # Security: ensure resolved path stays within MEDIA_ROOT
    try:
        folder_path.resolve().relative_to(media_root.resolve())
    except ValueError:
        return JsonResponse({'error': 'Invalid path'}, status=400)

    if not folder_path.exists() or not folder_path.is_dir():
        return JsonResponse([], safe=False)

    nodes = scan_folder_files(folder_path, rel_path, user.id)
    return JsonResponse(nodes, safe=False)


@require_GET
def api_tree(request):
    """Get file tree for jstree."""
    user = get_user(request)
    tree = build_file_tree(user)
    return JsonResponse(tree, safe=False)


@require_GET
def api_search(request):
    """Search files by name."""
    user = get_user(request)
    query = request.GET.get('q', '').lower()

    if len(query) < 2:
        return JsonResponse({'results': []})

    results = []
    media_root = Path(settings.MEDIA_ROOT)

    # Search in all user-accessible folders
    search_paths = [
        f'users/{user.id}/temp',
        app_media_dir('anonymizer', user.id, 'input'),
        app_media_dir('anonymizer', user.id, 'output'),
        app_media_dir('avatarizer', user.id, 'input'),
        app_media_dir('avatarizer', user.id, 'output'),
        app_media_dir('composer', user.id, 'input'),
        app_media_dir('composer', user.id, 'output'),
        app_media_dir('describer', user.id, 'input'),
        app_media_dir('describer', user.id, 'output'),
        app_media_dir('enhancer', user.id, 'input'),
        app_media_dir('enhancer', user.id, 'output'),
        app_media_dir('imager', user.id, 'input/prompts'),
        app_media_dir('imager', user.id, 'input/references'),
        app_media_dir('imager', user.id, 'output/image'),
        app_media_dir('imager', user.id, 'output/video'),
        app_media_dir('reader', user.id, 'input'),
        app_media_dir('reader', user.id, 'output'),
        app_media_dir('synthesizer', user.id, 'input'),
        app_media_dir('synthesizer', user.id, 'output'),
        app_media_dir('transcriber', user.id, 'input'),
        app_media_dir('transcriber', user.id, 'output'),
        app_media_dir('face_analyzer', user.id, 'input'),
        app_media_dir('face_analyzer', user.id, 'output'),
        app_media_dir('cam_analyzer', user.id, 'input'),
        app_media_dir('cam_analyzer', user.id, 'output'),
    ]

    for search_path in search_paths:
        folder = media_root / search_path
        if folder.exists():
            for item in folder.rglob('*'):
                if item.is_file() and query in item.name.lower():
                    relative_path = str(item.relative_to(media_root)).replace('\\', '/')
                    results.append({
                        'name': item.name,
                        'path': relative_path,
                        'folder': search_path,
                    })

    return JsonResponse({'results': results[:50]})  # Limit to 50 results


@require_POST
def api_fetch_url(request):
    """Une ADRESSE déposée dans le sas (Temp), sans créer de card — téléchargée HORS de la requête,
    l'utilisateur prévenu à l'arrivée (`source_ingest.queue_sas_download`, 2026-12-15). L'assistant
    fait le même geste par `fetch_url_to_my_files`."""
    from wama.common.utils.source_ingest import queue_sas_download
    user = get_user(request)
    if not getattr(user, 'is_authenticated', False):
        return JsonResponse({'error': 'Connexion requise.'}, status=403)
    try:
        url = queue_sas_download(user, request.POST.get('url', ''))
    except ValueError as refused:
        return JsonResponse({'error': str(refused)}, status=400)
    return JsonResponse({'queued': True, 'url': url}, status=202)


@require_POST
def api_upload(request):
    """Upload file(s) to user's temp folder, preserving folder structure if provided."""
    user = get_user(request)
    files = request.FILES.getlist('files')

    if not files:
        return HttpResponseBadRequest('No files provided')

    # Get relative paths if provided (for folder uploads)
    paths_json = request.POST.get('paths', '[]')
    try:
        relative_paths = json.loads(paths_json)
    except json.JSONDecodeError:
        relative_paths = []

    # Ensure paths list matches files list
    if len(relative_paths) != len(files):
        relative_paths = [None] * len(files)

    uploaded = []
    folders_created = set()

    for i, file in enumerate(files):
        try:
            relative_path = relative_paths[i] if relative_paths[i] else None

            if relative_path:
                # Upload with folder structure preservation
                # Sanitize the relative path
                safe_path = sanitize_relative_path(relative_path)

                if safe_path:
                    # Build the full path: users/{user_id}/temp/{relative_path}
                    dest_dir = Path(settings.MEDIA_ROOT) / f'users/{user.id}/temp' / Path(safe_path).parent
                    # La frontière, sur le chemin RÉSOLU : le dossier temporaire de ce compte.
                    if user_temp_path(user, f'users/{user.id}/temp/{safe_path}') is None:
                        raise ValueError(f"chemin hors du dossier temporaire : {relative_path!r}")

                    # Create directories if needed
                    if not dest_dir.exists():
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        # Track created folders
                        folders_created.add(str(Path(safe_path).parent))

                    # Save file with its original folder structure — nom DÉ-COLLISIONNÉ
                    # (2026-09-05, MEDIA_STORAGE_TIERING §8.6 D8) : cette branche ÉCRASAIT
                    # un fichier homonyme déjà présent, seule voie du parc à le faire ; le
                    # dépôt simple, `reference_or_copy` et `UploadToUserPath` renomment tous.
                    from wama.common.utils.media_paths import get_unique_filename
                    nom_unique = get_unique_filename(dest_dir, Path(safe_path).name)
                    dest_path = f'users/{user.id}/temp/{(Path(safe_path).parent / nom_unique).as_posix()}'
                    full_dest = Path(settings.MEDIA_ROOT) / dest_path

                    # Write file content
                    with open(full_dest, 'wb+') as destination:
                        for chunk in file.chunks():
                            destination.write(chunk)

                    # Create UserFile record with the structured path
                    user_file = UserFile.objects.create(
                        user=user,
                        original_name=file.name,
                        mime_type=file.content_type or mimetypes.guess_type(file.name)[0] or '',
                        file_size=file.size,
                    )
                    # Manually set the file path (bypass upload_to)
                    user_file.file.name = dest_path
                    user_file.save()

                    uploaded.append({
                        'id': user_file.id,
                        'name': user_file.original_name,
                        'path': dest_path,
                        'size': user_file.file_size,
                        'relative_path': safe_path,
                    })
                    continue

            # Dépôt simple (sans arborescence) — geste PARTAGÉ avec la surface token
            # `/api/v1/files/upload/` (un bot de canal ne peut pas passer par cette vue :
            # ni token, ni CSRF, et `get_user()` retomberait sur l'utilisateur ANONYME).
            # Une seule implémentation : cf. `filemanager/services.py`.
            from .services import enregistrer_fichier_utilisateur
            uploaded.append(enregistrer_fichier_utilisateur(user, file))
        except Exception as e:
            logger.error(f"Error uploading file {file.name}: {e}")

    return JsonResponse({
        'uploaded': uploaded,
        'count': len(uploaded),
        'folders_created': len(folders_created)
    })


def sanitize_relative_path(path):
    """
    Sanitize a relative path to prevent directory traversal attacks.
    Returns None if path is invalid.
    """
    if not path:
        return None

    # Normalize path separators
    path = path.replace('\\', '/')

    # Remove leading slashes
    path = path.lstrip('/')

    # Split and filter path components
    parts = path.split('/')
    safe_parts = []

    for part in parts:
        # Remove any potentially dangerous characters — AVANT de juger le segment : le filtre
        # FABRIQUAIT un `..` à partir de `.*.` quand le test venait d'abord (audit du 2026-11-06).
        safe_part = ''.join(c for c in part if c.isalnum() or c in '._- ')
        # Skip empty parts and parent directory references
        if not safe_part or safe_part.strip('.') == '' or safe_part.strip() == '':
            continue
        safe_parts.append(safe_part)

    if not safe_parts:
        return None

    return '/'.join(safe_parts)


def _in_use_payload(in_use: dict, path: str) -> dict:
    """La réponse « fichier utilisé » — la même pour un fichier et pour un dossier.

    ⚠ Rendue en **200**, pas en 409 (corrigé le 2026-09-26 après le smoke navigateur) : demander
    confirmation est le déroulement NORMAL du geste, pas une erreur. Un code hors 2xx fait écrire
    « Failed to load resource » dans la console du navigateur — et la console est un SIGNAL surveillé
    par le filet nocturne. *Un statut d'erreur pour un cas prévu rend le contrôle aveugle à ce qui
    n'est pas prévu.* Le client décide sur `in_use`, jamais sur le statut.
    """
    return {
        'in_use': True,
        'path': path,
        'count': in_use['count'],
        'copies': in_use['copies'],
        'cards': [{'app': r['app'], 'object_type': r['object_type'], 'id': r['pk']}
                  for r in in_use['cards'][:20]],
        'message': (f"{in_use['count']} card(s) utilisent ce fichier. Supprimé, il leur manquera : "
                    f"il faudra leur en donner un autre pour les relancer."),
    }


@require_POST
def api_delete(request):
    """Delete a file."""
    user = get_user(request)

    try:
        data = json.loads(request.body)
        file_path = data.get('path', '')
        confirmed = bool(data.get('confirm'))
    except (json.JSONDecodeError, ValueError):
        file_path = request.POST.get('path', '')
        confirmed = request.POST.get('confirm') in ('1', 'true', 'True')

    if not file_path:
        return HttpResponseBadRequest('No file path provided')

    # Security check: ensure path is within allowed directories
    if not is_path_allowed(file_path, user):
        return JsonResponse({'error': 'Access denied'}, status=403)

    try:
        if default_storage.exists(file_path):
            # D20 (décision Fabien, 2026-09-22) : un fichier qu'une card UTILISE ne part pas sans
            # que l'utilisateur l'ait su. 409 + le compte ; le client redemande avec `confirm`.
            from wama.common.utils.file_references import detach, usage
            in_use = usage(file_path)
            if in_use['count'] and not confirmed:
                return JsonResponse(_in_use_payload(in_use, file_path))

            default_storage.delete(file_path)

            # Also delete from UserFile if it's a temp file
            UserFile.objects.filter(user=user, file=file_path).delete()
            # Un fichier LIBÉRÉ que l'utilisateur supprime : sa note n'a plus d'objet.
            from wama.common.models import ReleasedFile
            ReleasedFile.objects.filter(path=file_path).delete()
            # Confirmée : les cards RESTENT, détachées du fichier disparu — l'utilisateur leur
            # recharge une entrée s'il veut les réutiliser.
            detached = detach(file_path) if in_use['count'] else 0

            return JsonResponse({'deleted': True, 'path': file_path, 'detached': detached})
        else:
            return JsonResponse({'error': 'File not found'}, status=404)
    except Exception as e:
        logger.error(f"Error deleting {file_path}: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@require_POST
def api_delete_all(request):
    """Delete all files in a folder and its subfolders."""
    user = get_user(request)

    try:
        data = json.loads(request.body)
        folder_path = data.get('path', '')
        confirmed = bool(data.get('confirm'))
    except (json.JSONDecodeError, ValueError):
        folder_path = request.POST.get('path', '')
        confirmed = request.POST.get('confirm') in ('1', 'true', 'True')

    if not folder_path:
        return HttpResponseBadRequest('No folder path provided')

    # Security check: ensure path is within allowed directories
    if not is_path_allowed(folder_path, user):
        return JsonResponse({'error': 'Access denied'}, status=403)

    try:
        full_path = Path(settings.MEDIA_ROOT) / folder_path

        if not full_path.exists():
            return JsonResponse({'error': 'Folder not found'}, status=404)

        if not full_path.is_dir():
            return JsonResponse({'error': 'Path is not a folder'}, status=400)

        # D20 : même règle que pour un fichier seul, sur tout ce que le dossier contient.
        from wama.common.utils.file_references import detach, usage
        in_use = usage(folder_path, folder=True)
        if in_use['count'] and not confirmed:
            return JsonResponse(_in_use_payload(in_use, folder_path))

        deleted_count = 0
        deleted_folders = 0
        errors = []
        deleted_paths = []

        # Walk through all files in folder and subfolders
        for file_path in full_path.rglob('*'):
            if file_path.is_file():
                try:
                    relative_path = file_path.relative_to(settings.MEDIA_ROOT).as_posix()
                    file_path.unlink()
                    deleted_count += 1
                    deleted_paths.append(relative_path)

                    # Also delete from UserFile if exists
                    UserFile.objects.filter(user=user, file=relative_path).delete()
                except Exception as e:
                    errors.append(f"{file_path.name}: {str(e)}")
                    logger.error(f"Error deleting {file_path}: {e}")

        # Confirmée : détacher les cards des SEULS fichiers réellement partis — d'un coup pour le
        # dossier quand tout est parti, fichier par fichier si certains ont résisté.
        detached = 0
        if in_use['count']:
            if not errors:
                detached = detach(folder_path, folder=True)
            else:
                detached = sum(detach(p) for p in deleted_paths)

        # Check if this is a user temp folder - if so, also delete empty subfolders
        # Application folders (enhancer, anonymizer, etc.) should keep their structure
        is_temp_folder = folder_path.startswith(f'users/{user.id}/temp')

        if is_temp_folder:
            # Delete empty folders (bottom-up to handle nested empty folders)
            # We need to sort by depth (deepest first) to delete nested folders correctly
            empty_folders = []
            for dir_path in full_path.rglob('*'):
                if dir_path.is_dir():
                    empty_folders.append(dir_path)

            # Sort by path length descending (deepest folders first)
            empty_folders.sort(key=lambda p: len(str(p)), reverse=True)

            for dir_path in empty_folders:
                try:
                    # Check if folder is empty (no files, no subdirs)
                    if not any(dir_path.iterdir()):
                        dir_path.rmdir()
                        deleted_folders += 1
                except Exception as e:
                    logger.error(f"Error deleting empty folder {dir_path}: {e}")

        response = {'deleted_count': deleted_count, 'detached': detached}
        if deleted_folders > 0:
            response['deleted_folders'] = deleted_folders
        if errors:
            response['errors'] = errors

        return JsonResponse(response)

    except Exception as e:
        logger.error(f"Error deleting all in {folder_path}: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@require_POST
def api_rename(request):
    """Rename a file."""
    user = get_user(request)

    try:
        data = json.loads(request.body)
        old_path = data.get('path', '')
        new_name = data.get('new_name', '')
    except (json.JSONDecodeError, ValueError):
        old_path = request.POST.get('path', '')
        new_name = request.POST.get('new_name', '')

    if not old_path or not new_name:
        return HttpResponseBadRequest('Missing path or new_name')

    # Security check
    if not is_path_allowed(old_path, user):
        return JsonResponse({'error': 'Access denied'}, status=403)

    # Sanitize new name
    new_name = os.path.basename(new_name)  # Remove any path components
    if not new_name:
        return HttpResponseBadRequest('Invalid new name')

    try:
        old_full_path = Path(settings.MEDIA_ROOT) / old_path
        new_path = str(Path(old_path).parent / new_name)
        new_full_path = Path(settings.MEDIA_ROOT) / new_path

        if not old_full_path.exists():
            return JsonResponse({'error': 'File not found'}, status=404)

        from wama.common.utils.media_paths import name_in_use
        if name_in_use(new_full_path):
            return JsonResponse({'error': 'A file with this name already exists'}, status=400)

        is_folder = old_full_path.is_dir()
        old_full_path.rename(new_full_path)

        # Update UserFile if exists
        UserFile.objects.filter(user=user, file=old_path).update(
            file=new_path,
            original_name=new_name
        )
        # D20 : renommer, c'est déplacer — les cards qui désignent ce fichier (ou ce dossier)
        # suivent, sans rien demander. Avant, le renommage d'un fichier d'entrée cassait sa card.
        from wama.common.utils.file_references import repoint
        followed = repoint(old_path, Path(new_path).as_posix(), folder=is_folder)

        return JsonResponse({'renamed': True, 'old_path': old_path, 'new_path': new_path,
                             'repointed': followed})
    except Exception as e:
        logger.error(f"Error renaming {old_path} to {new_name}: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@require_POST
def api_move(request):
    """Move a file or folder to a different location (only within temp folder)."""
    user = get_user(request)

    try:
        data = json.loads(request.body)
        source_path = data.get('source', '')
        dest_folder = data.get('destination', '')
    except (json.JSONDecodeError, ValueError):
        source_path = request.POST.get('source', '')
        dest_folder = request.POST.get('destination', '')

    if not source_path or not dest_folder:
        return HttpResponseBadRequest('Missing source or destination')

    # Security check - source must be allowed
    if not is_path_allowed(source_path, user):
        return JsonResponse({'error': 'Access denied to source'}, status=403)

    # Only allow moves within user's temp folder — sur les chemins RÉSOLUS (`user_temp_path`) :
    # un préfixe de chaîne laissait passer `users/<id>/temp/../../<autre>/…` (audit du 2026-11-06).
    source_full = user_temp_path(user, source_path)
    if source_full is None:
        return JsonResponse({'error': 'Déplacement autorisé uniquement dans le dossier temporaire'}, status=403)

    dest_dir_full = user_temp_path(user, dest_folder)
    if dest_dir_full is None:
        return JsonResponse({'error': 'Destination doit être dans le dossier temporaire'}, status=403)

    try:
        import shutil

        if not source_full.exists():
            return JsonResponse({'error': 'Source non trouvée'}, status=404)

        is_folder = source_full.is_dir()

        # Prevent moving a folder into itself or its subdirectories
        if is_folder:
            dest_resolved = dest_dir_full.resolve()
            source_resolved = source_full.resolve()
            if dest_resolved == source_resolved or str(dest_resolved).startswith(str(source_resolved) + os.sep):
                return JsonResponse({'error': 'Impossible de déplacer un dossier dans lui-même'}, status=400)

        # Create destination directory if it doesn't exist
        dest_dir_full.mkdir(parents=True, exist_ok=True)

        # Build destination path
        dest_full = dest_dir_full / source_full.name

        # Handle duplicate names
        if dest_full.exists():
            stem = source_full.stem
            suffix = source_full.suffix if not is_folder else ''
            counter = 1
            while dest_full.exists():
                if is_folder:
                    dest_full = dest_dir_full / f"{stem}_{counter}"
                else:
                    dest_full = dest_dir_full / f"{stem}_{counter}{suffix}"
                counter += 1

        # Move the file or folder
        shutil.move(str(source_full), str(dest_full))

        # Le chemin ENREGISTRÉ est le chemin résolu, relatif aux médias — jamais la chaîne reçue.
        new_path = dest_full.relative_to(Path(settings.MEDIA_ROOT).resolve()).as_posix()

        # D20 : les cards qui désignent ce fichier (ou un fichier de ce dossier) suivent.
        from wama.common.utils.file_references import repoint
        followed = repoint(source_path, new_path, folder=is_folder)

        if is_folder:
            # Update all UserFile records that were inside this folder
            old_prefix = source_path + '/'
            new_prefix = new_path + '/'
            user_files = UserFile.objects.filter(user=user, file__startswith=old_prefix)
            for uf in user_files:
                uf.file = uf.file.replace(old_prefix, new_prefix, 1)
                uf.save()

            return JsonResponse({
                'moved': True,
                'is_folder': True,
                'old_path': source_path,
                'new_path': new_path,
                'repointed': followed,
            })
        else:
            # Update UserFile if exists
            UserFile.objects.filter(user=user, file=source_path).update(
                file=new_path,
                original_name=dest_full.name
            )

            return JsonResponse({
                'moved': True,
                'is_folder': False,
                'old_path': source_path,
                'new_path': new_path,
                'repointed': followed,
            })
    except Exception as e:
        logger.error(f"Error moving {source_path} to {dest_folder}: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@require_POST
def api_mkdir(request):
    """Create a new subfolder in the user's temp directory."""
    import re
    user = get_user(request)
    try:
        data = json.loads(request.body)
        folder_name = data.get('name', '').strip()
        parent_path = data.get('parent', '').strip('/')
    except (json.JSONDecodeError, ValueError):
        return HttpResponseBadRequest('Invalid JSON')

    if not folder_name:
        return JsonResponse({'error': 'Nom de dossier manquant'}, status=400)

    # Sanitize folder name
    folder_name = re.sub(r'[<>:"/\\|?*]', '_', folder_name)
    if not folder_name:
        return JsonResponse({'error': 'Nom invalide'}, status=400)

    media_root = Path(settings.MEDIA_ROOT)
    user_temp = media_root / f'users/{user.id}/temp'

    if parent_path:
        # Validate parent is within user temp dir
        target = (user_temp / parent_path / folder_name).resolve()
        allowed_base = user_temp.resolve()
        if not str(target).startswith(str(allowed_base)):
            return JsonResponse({'error': 'Chemin non autorisé'}, status=403)
    else:
        target = (user_temp / folder_name).resolve()
        allowed_base = user_temp.resolve()
        if not str(target).startswith(str(allowed_base)):
            return JsonResponse({'error': 'Chemin non autorisé'}, status=403)

    try:
        target.mkdir(parents=True, exist_ok=False)
        return JsonResponse({'success': True, 'path': str(target.relative_to(media_root)).replace('\\', '/')})
    except FileExistsError:
        return JsonResponse({'error': 'Ce dossier existe déjà'}, status=409)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


def api_download(request, path):
    """Download a file."""
    user = get_user(request)

    # Security check
    if not is_path_allowed(path, user):
        return JsonResponse({'error': 'Access denied'}, status=403)

    if path.startswith('mounts/'):
        full_path, mount = resolve_mount_path(path, user)
        if full_path is None:
            return JsonResponse({'error': 'Access denied'}, status=403)
    else:
        full_path = Path(settings.MEDIA_ROOT) / path

    if not full_path.exists():
        return JsonResponse({'error': 'File not found'}, status=404)

    try:
        return FileResponse(
            open(full_path, 'rb'),
            as_attachment=True,
            filename=full_path.name
        )
    except Exception as e:
        logger.error(f"Error downloading {path}: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@require_GET
def api_info(request):
    """Get file information."""
    user = get_user(request)
    file_path = request.GET.get('path', '')

    if not file_path:
        return HttpResponseBadRequest('No file path provided')

    # Security check
    if not is_path_allowed(file_path, user):
        return JsonResponse({'error': 'Access denied'}, status=403)

    if file_path.startswith('mounts/'):
        full_path, mount = resolve_mount_path(file_path, user)
        if full_path is None:
            return JsonResponse({'error': 'Access denied'}, status=403)
    else:
        full_path = Path(settings.MEDIA_ROOT) / file_path

    if not full_path.exists():
        return JsonResponse({'error': 'File not found'}, status=404)

    try:
        stat = full_path.stat()
        mime_type = mimetypes.guess_type(full_path.name)[0] or 'application/octet-stream'
        # L'USAGE du fichier (2026-09-30, décision de Fabien) : combien de cards l'appellent, et,
        # s'il n'est plus utilisé, depuis quand — affiché en rouge ; on prévient, on ne supprime pas.
        # Un fichier MONTÉ (NAS, cloud) n'est pas un fichier de WAMA : rien à en dire.
        usage_status = None
        if not file_path.startswith('mounts/'):
            from wama.common.services.released_files import status_of
            usage_status = status_of(file_path)
        # Ce qu'est le MÉDIA (2026-10-04, demande de Fabien : « compléter les infos des médias
        # depuis le filemanager ») : la sonde COMMUNE, déjà en cache par fichier — durée, codec,
        # kHz et canaux d'un audio ; dimensions et images/s d'une vidéo ; dimensions d'une
        # image ; pages d'un PDF ; entrées d'une archive ; maillages et rig d'un objet 3D.
        # Fail-safe : un fichier que rien ne sait sonder rend `{}`, la fenêtre reste lisible.
        media = {}
        if full_path.is_file():
            from wama.common.utils.media_probe import probe_media_cached
            probed = probe_media_cached(str(full_path)) or {}
            media = {k: probed.get(k) for k in ('media_type', 'duration', 'properties')
                     if probed.get(k)}

        return JsonResponse({
            'name': full_path.name,
            'path': file_path,
            'size': stat.st_size,
            'mime': mime_type,
            'modified': stat.st_mtime,
            'created': stat.st_ctime,
            'usage': usage_status,
            'media': media,
        })
    except Exception as e:
        logger.error(f"Error getting info for {file_path}: {e}")
        return JsonResponse({'error': str(e)}, status=500)


@require_GET
def api_preview(request):
    """Get file preview URL or thumbnail."""
    user = get_user(request)
    file_path = request.GET.get('path', '')

    if not file_path:
        return HttpResponseBadRequest('No file path provided')

    # Security check
    if not is_path_allowed(file_path, user):
        return JsonResponse({'error': 'Access denied'}, status=403)

    # Resolve path: mounted folder or MEDIA_ROOT
    if file_path.startswith('mounts/'):
        full_path, mount = resolve_mount_path(file_path, user)
        if full_path is None:
            return JsonResponse({'error': 'Access denied'}, status=403)
        # Build serve URL for inline display of mounted files
        parts = file_path.strip('/').split('/', 2)
        subpath = parts[2] if len(parts) > 2 else ''
        media_url = f'/filemanager/api/mounts/{mount.id}/serve/{quote(subpath)}'
    else:
        full_path = Path(settings.MEDIA_ROOT) / file_path
        media_url = settings.MEDIA_URL + quote(file_path)

    if not full_path.exists():
        return JsonResponse({'error': 'File not found'}, status=404)

    # LA fabrique commune des faces fichier (2026-10-12) — la même que l'Entrée et la Sortie des
    # cards : type MIME (`mime_utils`), et TEXTE extrait d'un document bureautique, servi sous
    # `content`. Cette vue en avait sa copie, seule à savoir extraire un .docx.
    from wama.common.utils.preview_utils import file_face
    return JsonResponse(file_face(media_url, path=full_path, name=full_path.name))


def _allowed_app_prefixes(user_id):
    """Préfixes de dossiers d'app autorisés POUR CET UTILISATEUR — dérivés
    automatiquement de APP_CATALOG et des apps hors catalogue qui déclarent des dossiers.

    Chaque préfixe inclut l'id utilisateur, ce qui garantit qu'un utilisateur ne peut accéder
    qu'à SES propres fichiers d'app, même en fabriquant un chemin à la main (pas seulement via
    l'arbre). La bascule au domicile unique (2026-09-12) ne change RIEN à cette propriété :
    `users/<user_id>/<app>/` porte l'id encore plus tôt dans le chemin.

    Ajouter une app à APP_CATALOG suffit : son dossier média devient
    automatiquement accessible — évite l'erreur chronique « aperçu non
    disponible » à la création d'une nouvelle app.

    ⚠ CE SITE AVAIT ÉCHAPPÉ AU PORTAGE DES 61 LITTÉRAUX (2026-09-11), et il faut comprendre
    pourquoi pour ne pas refaire l'erreur : la garde P2a cherchait le TRIPLET
    `<app>/<uid>/<sous-dossier>`, alors qu'ici la chaîne est une PAIRE `<app>/<uid>/`. Une
    garde écrite sur la forme complète d'un chemin ne voit pas ses PRÉFIXES — et un préfixe
    d'autorisation resté sur l'ancien domicile n'aurait rien cassé bruyamment : il aurait
    simplement refusé tous les fichiers, en rendant « aperçu non disponible ».

    ⚠ LES DEUX FORMES SONT AUTORISÉES, à dessein. La bascule a déplacé tout ce qu'une ligne de
    base désigne, mais ~290 fichiers ORPHELINS dorment encore dans les arbres d'app : ce sont
    des octets d'utilisateur, ils restent visibles et servables tant qu'on n'a pas tranché leur
    sort. Retirer l'ancien préfixe les ferait disparaître de l'arbre sans les supprimer — la
    pire des deux options.
    """
    from wama.common.utils.media_paths import app_media_dir

    def _paire(app):
        """`users/<uid>/<app>/` — les deux premiers segments de la forme canonique.

        DÉRIVÉE de `app_media_dir` plutôt que réécrite : c'est elle qui décide de la forme, et
        un second endroit qui la décide est un second endroit à changer le jour suivant.
        """
        return app_media_dir(app, user_id, '').rstrip('/') + '/'

    prefixes = set()
    labels = set()
    try:
        from wama.common.app_registry import APP_CATALOG, surfaces
        labels.update(APP_CATALOG)
        # Apps HORS catalogue qui ont des dossiers (le Lab) : celles qui en DÉCLARENT
        # (`register_surface(media_folders=…)`) — elles étaient citées ici par leur nom.
        labels.update(s['app'] for s in surfaces() if s.get('media_folders'))
    except Exception:
        pass
    for app in labels:
        prefixes.add(_paire(app))            # domicile unique — la forme d'aujourd'hui
        prefixes.add(f'{app}/{user_id}/')    # arbre historique — orphelins non migrés
    # ⚠ `avatarizer/gallery/` était autorisé ici comme dossier PARTAGÉ jusqu'au 2026-09-22 : la
    # galerie est une ressource système de la médiathèque depuis le 12/09 (`SystemAsset`), servie
    # par elle — ce dossier était vide et n'est plus lu par rien. Une autorisation sur un dossier
    # mort est une porte ouverte sur ce qu'on y déposerait par erreur.
    return prefixes


def is_path_allowed(path, user):
    """
    Check if a path is allowed for the given user.
    Users can only access:
    - Their own temp folder: users/{user_id}/temp/
    - Their OWN app media folders — `users/<user_id>/<app>/…` (domicile unique) et l'arbre
      historique `<app>/<user_id>/…`, qui porte encore les orphelins non migrés
    - Their mounted folders
    """
    path = path.replace('\\', '/')

    # Prevent path traversal — interdire le SEGMENT '..', pas la sous-chaîne :
    # les noms TTS tronqués ('Titre..._xtts_v2.wav') contiennent '...' et sont légitimes.
    if '..' in Path(path).parts:
        return False

    # Allow user's temp folder
    if path.startswith(f'users/{user.id}/temp/') or path.startswith(f'users/{user.id}/temp'):
        return True

    # Allow app folders — par-utilisateur (le préfixe inclut l'id)
    for prefix in _allowed_app_prefixes(user.id):
        if path.startswith(prefix):
            return True

    # Allow mounted folders owned by this user
    if path.startswith('mounts/'):
        abs_path, mount = resolve_mount_path(path, user)
        return abs_path is not None

    return False


@require_POST
def api_import_to_app(request):
    """
    Import one or more files from FileManager to an app's input folder.
    Supports single path (``path``) or multiple paths (``paths`` list).
    """
    user = get_user(request)

    try:
        data = json.loads(request.body)
        file_path = data.get('path', '')
        paths = data.get('paths', [])  # Multiple paths
        folder = data.get('folder', '')  # Dossier ENTIER — expansion récursive côté serveur
        target_app = data.get('app', '')
    except (json.JSONDecodeError, ValueError):
        return HttpResponseBadRequest('Invalid JSON')

    # Support single path, multiple paths, or a whole folder
    if paths:
        file_paths = [p for p in paths if p]
    elif file_path:
        file_paths = [file_path]
    elif folder:
        file_paths = None  # expansion après validation de l'app (le filtre d'extensions en dépend)
    else:
        return HttpResponseBadRequest('Missing path or app parameter')

    if not target_app:
        return HttpResponseBadRequest('Missing app parameter')

    # Validate app name — contre le REGISTRE `IMPORTERS` (bas de ce fichier), qui est aussi
    # le dispatch et aussi ce que le menu client reçoit. Une seule source : plus d'app
    # offerte-puis-refusée (l'ancienne liste écrite à la main en oubliait trois).
    # Une JUMELLE de bac à sable résout par dérivation (`importer_for`) et passe le même
    # portier que sa page (dev-only) — le menu la filtre déjà, ceci ferme la voie directe.
    importer = importer_for(target_app)
    if importer is None:
        return JsonResponse({'error': f'Invalid app: {target_app}'}, status=400)
    if target_app not in IMPORTERS:
        from wama.accounts.permissions import accessible
        if not accessible(user, 'app', target_app):
            return JsonResponse({'error': 'Access denied'}, status=403)

    if file_paths is None:
        # « Envoyer dossier vers… » (2026-08-13) : l'expansion se fait ICI, côté serveur.
        # L'ancienne expansion cliente lisait `children_d` d'un arbre jstree PARESSEUX
        # (api_tree pose `children: True` à l'expansion) → un dossier jamais déplié
        # n'envoyait que ses descendants déjà chargés, silencieusement.
        # Filtre = APP_CATALOG.input_extensions : la MÊME source que le menu client.
        if not is_path_allowed(folder, user):
            return JsonResponse({'error': 'Access denied'}, status=403)
        if folder.startswith('mounts/'):
            folder_root, _mount = resolve_mount_path(folder, user)
            if folder_root is None:
                return JsonResponse({'error': 'Access denied'}, status=403)
        else:
            folder_root = Path(settings.MEDIA_ROOT) / folder
        folder_root = Path(folder_root)
        if not folder_root.is_dir():
            return JsonResponse({'error': 'Folder not found'}, status=404)
        from wama.common.app_registry import APP_CATALOG
        exts = {e.lower() for e in (APP_CATALOG.get(target_app) or {}).get('input_extensions', ())}
        prefix = folder.rstrip('/')
        file_paths = sorted(
            f"{prefix}/{p.relative_to(folder_root).as_posix()}"
            for p in folder_root.rglob('*')
            if p.is_file() and p.suffix.lower() in exts
        )
        if folder.startswith('mounts/'):
            from wama.common.services.output_placement import without_placed
            file_paths = without_placed(file_paths, user)
        if not file_paths:
            return JsonResponse({'imported': False, 'count': 0, 'results': [], 'errors': [],
                                 'message': 'Aucun fichier compatible dans ce dossier'})

    def _import_single_file(fp):
        """Import a single file path into target_app. Returns result dict."""
        # Garde : l'arbre et les montages du compte (`is_path_allowed`), OU ce qu'il peut DÉSIGNER
        # comme entrée (`media_paths.readable_by` — la règle d'une désignation, par le glisser,
        # la médiathèque ou l'assistant) : un asset partagé, la sortie d'une card reçue
        # (« Envoyer vers » en mode lecture, `WAMA_COLLABORATION §3bis`, 2026-10-16). Le fichier
        # d'un autre est alors COPIÉ chez lui par l'importeur (`reference_or_copy`).
        from wama.common.utils.media_paths import readable_by
        if not (is_path_allowed(fp, user) or readable_by(fp, user)):
            return {'error': 'Access denied'}

        if fp.startswith('mounts/'):
            source_path, _mount = resolve_mount_path(fp, user)
            if source_path is None:
                return {'error': 'Access denied'}
        else:
            source_path = Path(settings.MEDIA_ROOT) / fp

        if not source_path.exists():
            return {'error': 'Source file not found'}
        # La PORTE, une fois pour tous les importeurs (2026-11-01) : les extensions que l'app
        # déclare, celles que le menu « Envoyer vers » propose (`accepts_file`). Le reader et le
        # synthesizer en recopiaient la liste ; describer, anonymizer et transcriber n'en avaient
        # aucune et créaient une card pour n'importe quel fichier envoyé par l'API.
        from wama.common.app_registry import accepts_file
        if not accepts_file(target_app, source_path.name):
            return {'error': f'Format non pris en charge : {source_path.suffix or source_path.name}'}

        try:
            result = importer(source_path, user)
        except Exception as e:
            logger.error(f"Error importing {fp} to {target_app}: {e}")
            return {'error': str(e)}
        # PROVENANCE — ICI, une fois pour les 11 importeurs et leurs jumelles (2026-09-22 : un
        # seul, le describer, l'enregistrait). L'importeur rend le chemin de SA COPIE ; les cards
        # qui la portent sont retrouvées par ce chemin et reçoivent leur source (`fp`, l'adresse
        # que le gestionnaire affiche — `mounts/<id>/…` compris). Un échec ne fait jamais
        # échouer l'import (règle de `utils/provenance.py`).
        if isinstance(result, dict) and result.get('path') and 'error' not in result:
            from wama.common.utils.provenance import kind_of, record_origin
            record_origin(result['path'], kind=kind_of(fp), ref=fp, source_path=source_path)
        # Le DOMAINE qui a reçu le fichier, pour une app qui en a plusieurs : la page de l'app
        # s'ouvrira sur lui (`WamaSendTo` le retient, `ROUTE §11 #42` ③). La règle de l'importeur,
        # fichier ou LOT (`sent_file_domain`, 2026-12-15 : un fichier de prompts envoyé à l'imager
        # n'annonçait aucun domaine, son lot naissait pourtant dans le domaine image).
        if isinstance(result, dict) and 'error' not in result:
            from wama.common.utils.app_modes import has_domain_tabs, sent_file_domain
            if has_domain_tabs(target_app):
                result.setdefault('domain', sent_file_domain(target_app, source_path.name))
        return result

    results = []
    errors = []

    for fp in file_paths:
        result = _import_single_file(fp)
        if 'error' in result:
            errors.append({'path': fp, 'error': result['error']})
        else:
            # Le chemin source permet au client d'émettre `wama:fileimported` par fichier
            # (indispensable au flux dossier, où le client ne connaît pas la liste).
            result.setdefault('path', fp)
            results.append(result)

    # ── Regroupement PAR ARRIVÉE — la déclaration COMMUNE de chaque app (2026-10-16) ──────
    # Les éléments importés ENSEMBLE (même requête : sélection, dossier, lot envoyé depuis une
    # autre app) forment un lot PAR NATURE ; un fichier seul, son lot d'un. Chaque importeur dit
    # ce qu'il a créé (`id` + `model`), et le regroupement est celui que l'app déclare à sa
    # fabrique de file (`queue_manipulation.consolidate_arrival` : `group_key`, `batch_extra`,
    # `item_extra`). Aucune app n'est nommée ici : une jumelle générée, ou une app nouvelle, est
    # couverte par sa fabrique.
    # ⚠ Il y avait ici une liste écrite à la main de SIX helpers `consolidate_*_into_batches`
    # (et une seconde pour le converter et ses jumelles) : imager et synthesizer n'y étaient pas,
    # et un lot envoyé vers eux arrivait en N cards séparées.
    # L'ancien regroupement par ACCUMULATION au chargement de page reste supprimé — il
    # fusionnait des envois individuels espacés dans le temps (constat Fabien 14/08).
    arrived = {}
    for r in results:
        if r.get('id') and r.get('model'):
            arrived.setdefault(r['model'], []).append(r['id'])
    if arrived:
        from django.apps import apps as django_apps
        from wama.common.utils.queue_manipulation import consolidate_arrival
        for label, ids in arrived.items():
            try:
                consolidate_arrival(django_apps.get_model(label), ids, user)
            except Exception as e:
                logger.warning(f"[filemanager] {target_app} : regroupement à l'arrivée échoué "
                               f"({label}) : {e}")

    if len(file_paths) == 1:
        # Backward compatibility: single path → return single result
        if results:
            return JsonResponse(results[0])
        return JsonResponse({'imported': False, 'error': errors[0]['error'] if errors else 'Unknown error'})
    else:
        return JsonResponse({
            'imported': len(results) > 0,
            'count': len(results),
            'results': results,
            'errors': errors,
        })


def import_to_describer(source_path, user, app_label='describer'):
    """Import a file to Describer app.

    `app_label` : re-cible l'importeur sur une JUMELLE de bac à sable (`describer_01`) —
    même contrat que `import_to_converter` (c'est ce paramètre que `importer_for()` détecte
    pour dériver l'importeur d'une jumelle ; mesuré par Fabien le 2026-09-03 : sans lui,
    « Envoyer vers describer_01 » n'existait pas — 3ᵉ occurrence du même trou).
    `detected_type` est posé À L'IMPORT (comme à l'upload) : c'est la clé de routage
    nature→backend (marche B1) — sans elle, le corps composé de la jumelle n'a rien à router.
    L'élément naît comme au dépôt de la card (2026-10-13) : options de l'auteur
    (`new_description_settings`) et propriétés du fichier — avant, défauts du modèle et aucune
    propriété.
    """
    from django.apps import apps as django_apps
    from wama.common.utils.media_paths import reference_or_copy
    from wama.common.utils.user_settings import element_columns, inputs_by_port
    from wama.describer.utils.content_analyzer import file_nature
    from wama.describer.views import get_file_properties, new_description_settings

    Description = django_apps.get_model(app_label, 'Description')

    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input')

    description = Description.objects.create(
        user=user, detected_type=file_nature(dest_path.name, app=app_label),
        **element_columns(new_description_settings(
            user, app=app_label, inputs=inputs_by_port(app_label, str(dest_path))), Description))
    description.input_file.name = relative_path
    description.filename = dest_path.name
    description.file_size = dest_path.stat().st_size
    description.properties = get_file_properties(description)
    description.save()
    # (La provenance est enregistrée par le répartiteur `api_import_to_app`, pour tous les
    # importeurs — cet appel-ci, le seul du 11/09, y a été remonté le 2026-09-22.)

    return {
        'imported': True,
        'app': app_label,
        'id': description.id, 'model': description._meta.label,
        'filename': dest_path.name,
        'path': relative_path,
    }


def import_to_enhancer(source_path, user, app_label='enhancer'):
    """Import a file to Enhancer app (image, video, or audio).

    `app_label` re-cible une JUMELLE de bac à sable (contrat `importer_for()`) — les 10
    importeurs sont paramétrés le 2026-09-03 : chaque nouvelle jumelle dérive le sien,
    plus jamais un cas à la fois (converter 30/08, describer 03/09 = 2 occurrences).

    Le DOMAINE qui reçoit le fichier est celui de sa nature (`app_modes.arrival_domain`, 2026-11-01
    — `ROUTE §11 #42` ③) : trois listes d'extensions vivaient ici, plus courtes que celles que le
    menu « Envoyer vers » offre (`.m4v`, `.avif`, `.aiff`… offerts puis refusés)."""
    from django.apps import apps as django_apps
    from wama.common.utils.app_modes import arrival_domain, domain_surface, file_nature
    from wama.common.utils.media_paths import reference_or_copy
    from wama.common.utils.user_settings import inputs_by_port

    ext = source_path.suffix.lower()
    domain = arrival_domain(app_label, source_path.name)

    # Le domaine qui a SA clé (`enhancer.audio`, son modèle d'élément) : la branche audio.
    if domain and domain_surface(app_label, domain) != app_label:
        # ── Audio ─────────────────────────────────────────────────────────────
        AudioEnhancement = django_apps.get_model(app_label, 'AudioEnhancement')

        dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input/audio')

        duration = 0.0
        file_size = dest_path.stat().st_size
        try:
            from wama.common.utils.video_utils import get_media_info
            info = get_media_info(str(dest_path))
            duration = info.get('duration', 0.0)
            file_size = info.get('file_size', file_size)
        except Exception:
            pass

        # Réglages de l'auteur, comme au dépôt de la card audio (`new_audio_settings`, 2026-10-28 :
        # le domaine audio suit le modèle commun — l'élément naissait sur les défauts du modèle).
        from wama.enhancer.views import new_audio_settings
        ae = AudioEnhancement.objects.create(
            user=user, duration=duration, file_size=file_size,
            **new_audio_settings(user, model=AudioEnhancement, app=app_label,
                                 inputs=inputs_by_port(app_label, str(dest_path))))
        ae.input_file.name = relative_path
        ae.save()
        return {
            'imported': True, 'app': app_label, 'media_type': 'audio',
            'id': ae.id, 'model': ae._meta.label, 'filename': dest_path.name,
            'duration': duration, 'status': ae.status, 'progress': ae.progress,
            'path': relative_path,
        }

    elif domain:
        # ── Image / Video ─────────────────────────────────────────────────────
        # Réglages de l'auteur, comme au dépôt de la card (`new_enhancement_settings`,
        # 2026-10-13) — la branche audio aussi depuis le 2026-10-28 (`new_audio_settings`).
        from wama.common.utils.video_utils import get_media_info
        from wama.enhancer.views import new_enhancement_settings

        Enhancement = django_apps.get_model(app_label, 'Enhancement')
        media_type = file_nature(app_label, domain, source_path.name)
        dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input/media')

        media_info = get_media_info(str(dest_path))
        enhancement = Enhancement.objects.create(
            user=user, media_type=media_type,
            width=media_info['width'], height=media_info['height'],
            duration=media_info['duration'], file_size=media_info['file_size'],
            **new_enhancement_settings(user, model=Enhancement, app=app_label,
                                       inputs=inputs_by_port(app_label, str(dest_path))),
        )
        enhancement.input_file.name = relative_path
        enhancement.save()
        return {
            'imported': True, 'app': app_label, 'media_type': media_type,
            'id': enhancement.id, 'model': enhancement._meta.label, 'filename': dest_path.name,
            'path': relative_path,
            'width': media_info['width'], 'height': media_info['height'],
        }

    else:
        raise ValueError(f"Unsupported file format: {ext}")


def import_to_imager(source_path, user, app_label='imager'):
    """
    Import a file to Imager app.
    Supports:
    - Lot files (the common lot formats, plus the imager's JSON and YAML) -> batch prompts
    - Image files -> reference images for img2img/style/describe modes

    `app_label` re-cible une JUMELLE de bac à sable (contrat `importer_for()`).
    """
    from django.apps import apps as django_apps
    from wama.common.utils.media_paths import reference_or_copy

    from wama.common.utils.app_modes import arrival_domain, sent_file_domain
    from wama.common.utils.batch_parsers import batch_file_refusal
    from wama.imager.utils.prompt_parser import EXTRA_PROMPT_FILE_FORMATS

    ImageGeneration = django_apps.get_model(app_label, 'ImageGeneration')
    ext = source_path.suffix.lower()

    # Determine file type and destination subfolder (user-specific paths)
    # Une image : le domaine de sa nature (`arrival_domain` — le premier déclaré qui la prend,
    # `image`), comme toute arrivée hors de la card. La liste écrite ici refusait `.tif`, `.heic`,
    # `.avif`, que le menu « Envoyer vers » offrait.
    if arrival_domain(app_label, source_path.name):
        file_type = 'reference_image'
        generation_mode = 'describe2img'  # Default, user can change mode
        subfolder = 'input/references'
    # Un fichier de CONSIGNES : un format de lot, lu par la porte commune des lots
    # (`batch_file_refusal`) avec les formats propres à l'imager (`EXTRA_PROMPT_FILE_FORMATS`,
    # JSON et YAML, que la porte du gestionnaire n'offre pas mais qu'un appelant peut donner).
    # 2026-12-15 : la liste écrite ici (`.txt` seul parmi les formats communs) refusait `.md`,
    # `.csv`, `.pdf` et `.docx`, que le menu « Envoyer vers » offrait.
    elif not batch_file_refusal(source_path.name, extra=EXTRA_PROMPT_FILE_FORMATS):
        file_type = 'prompt_file'
        generation_mode = 'file2img'
        subfolder = 'input/prompts'
    else:
        raise ValueError(f"Format not supported for Imager: {ext}")

    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, subfolder)

    if file_type == 'prompt_file':
        # ── LOT COMMUN (2026-09-10) — cette voie créait un PLACEHOLDER ────────────────────
        # Avant : un `ImageGeneration` en `file2img` portant le fichier dans son champ
        # `prompt_file`, avec le commentaire « the actual batch will be created when user opens
        # Imager ». Personne ne le créait jamais : mesuré au portage, **0 génération avec
        # `prompt_file` rempli** en base. L'utilisateur envoyait un .txt vers l'Imager et
        # obtenait une card fantôme intitulée « Batch from X (pending) ».
        # Le lot est un GESTE commun (décision Fabien 05/09 : « le LOT n'a pas de port, c'est le
        # GESTE qui le crée ») : cette porte d'entrée appelle donc le MÊME cœur que la card et
        # que la barre de détection — `creer_lot_de_prompts`, extraite de `handle_file2img`.
        from wama.imager.views import creer_lot_de_prompts

        batch, generations = creer_lot_de_prompts(
            dest_path, dest_path.name, user, app_label=app_label,
            domain=sent_file_domain(app_label, dest_path.name))
        if batch is None:
            raise ValueError(f"Aucun prompt exploitable dans {dest_path.name}")
        # Le domaine du lot CRÉÉ, dit par l'importeur : la réponse ne le prédit plus (son
        # `setdefault` ne joue que pour un importeur muet) — un `.json` y naît aussi.
        return {
            'imported': True, 'app': app_label, 'file_type': file_type,
            'batch_id': batch.id, 'count': len(generations), 'domain': batch.domain,
            'filename': dest_path.name, 'path': relative_path,
        }
    else:
        # For reference images, create a describe2img generation — née comme la card
        # `describe2img` (`handle_describe2img`, 2026-10-29) : la cascade de l'app (la taille de
        # l'image comprise, réglage du schéma depuis le 2026-11-29), et ce que l'image PROPOSE.
        # Elle naissait sur les défauts du modèle.
        from wama.common.utils.user_settings import inputs_by_port
        from wama.imager.views import new_generation_settings
        settings_values = new_generation_settings(
            user, generation_mode, model=ImageGeneration, app=app_label,
            inputs=inputs_by_port(app_label, str(dest_path)))
        generation = ImageGeneration.objects.create(
            **settings_values,
            user=user,
            generation_mode=generation_mode,
            prompt='[Awaiting prompt generation]',
            status='PENDING',
        )
        generation.reference_image.name = relative_path
        generation.save()

    return {
        'imported': True,
        'app': app_label,
        'id': generation.id, 'model': generation._meta.label,
        'type': file_type,
        'mode': generation_mode,
        'filename': dest_path.name,
        'path': relative_path,
    }


def import_to_anonymizer(source_path, user, app_label='anonymizer'):
    """Import a file to Anonymizer app. `app_label` re-cible une jumelle (importer_for)."""
    from django.apps import apps as django_apps
    from wama.anonymizer.views import add_media_to_db, new_media_settings
    from wama.common.utils.user_settings import inputs_by_port
    from wama.common.utils.media_paths import reference_or_copy
    import mimetypes

    Media = django_apps.get_model(app_label, 'Media')
    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input')

    # Get file extension and determine media type
    file_ext = dest_path.suffix.lower()
    mime_type, _ = mimetypes.guess_type(str(dest_path))

    # Determine initial media type based on mime
    if mime_type and mime_type.startswith('image/'):
        media_type = 'image'
    elif mime_type and mime_type.startswith('video/'):
        media_type = 'video'
    else:
        media_type = 'video'  # Default

    # Le média NAÎT avec les réglages de son auteur (brique `user_settings`, 2026-09-27), et ceux
    # que le fichier PROPOSE (`inputs_by_port`, 2026-10-29).
    media = Media.objects.create(
        user=user,
        file=relative_path,
        file_ext=file_ext,
        media_type=media_type,
        **new_media_settings(user, model=Media, app=app_label,
                             inputs=inputs_by_port(app_label, str(dest_path))),
    )

    # Add metadata (dimensions, fps, duration, etc.)
    try:
        add_media_to_db(media, str(dest_path))
    except Exception as e:
        logger.warning(f"Could not add metadata for {dest_path.name}: {e}")

    return {
        'imported': True,
        'app': app_label,
        'id': media.id, 'model': media._meta.label,
        'filename': dest_path.name,
        'path': relative_path,
    }


def import_to_synthesizer(source_path, user, app_label='synthesizer'):
    """Import a text file to Synthesizer app. `app_label` re-cible une jumelle (importer_for).

    La synthèse naît par le CHEMIN UNIQUE de l'app (`services.create_synthesis` — card, lot,
    Studio, assistant), avec les réglages de sa naissance (`synthesis_params`, la cascade commune
    — elle lisait les valeurs du VOLET jusqu'au 2026-10-29). Jusqu'au 2026-10-13 cet importeur créait à la main, langue et
    voix en dur : le seul des cinq chemins que le ralliement du 30/09 n'avait pas atteint.
    Le module `services` est celui de l'app CIBLE : une jumelle crée dans SES tables.
    """
    import importlib
    from django.apps import apps as django_apps
    from wama.common.utils.media_paths import ReceivedInput, reference_or_copy
    from wama.common.utils.user_settings import inputs_by_port
    from wama.synthesizer.views import synthesis_params

    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input')

    # Le fichier envoyé est le TEXTE À DIRE d'une card : la card le prend sur son port de travail
    # (`app_modes.arrival_domain`). Jusqu'au 2026-12-15 cet importeur DEVINAIT un lot par le contenu
    # (lignes à séparateur) et renvoyait ses lignes sans rien créer : « Envoyer vers » rechargeait la
    # page, le fichier était perdu sans un mot. Un fichier de lot entre par l'onglet « Lot » de la
    # card, qui déclare l'intention (Fabien, le même jour : « On a fait 2 ports séparés justement
    # pour retirer l'ambiguïté »).

    # Le fichier reçu a la forme d'une DÉSIGNATION (`media_paths.designate`) : pointé ou copié
    # ci-dessus, assigné par son chemin. Sa provenance définitive est posée par le répartiteur
    # (`api_import_to_app`), qui connaît l'adresse affichée dans le gestionnaire.
    work_file = ReceivedInput(dest_path.name, relative_path, local_path=str(dest_path),
                              designation=relative_path)
    services = importlib.import_module(f'{django_apps.get_app_config(app_label).name}.services')
    synthesis = services.create_synthesis(
        user, work_file=work_file,
        params=synthesis_params(user, {}, model=django_apps.get_model(app_label, 'VoiceSynthesis'),
                                app=app_label, inputs=inputs_by_port(app_label, work_file)))

    return {
        'imported': True,
        'app': app_label,
        'filename': dest_path.name,
        'path': relative_path,
        'synthesis_id': synthesis.id,
        # `id` + `model` : le contrat de TOUS les importeurs (2026-10-16) — le regroupement à
        # l'arrivée (`consolidate_arrival`) range ce qu'ils ont créé.
        'id': synthesis.id, 'model': synthesis._meta.label,
    }


def import_to_reader(source_path, user, app_label='reader'):
    """Import a document/image file to Reader (OCR) app. `app_label` re-cible une jumelle.

    L'élément naît comme au dépôt de la card (2026-10-13) : derniers réglages de l'auteur
    (`new_reading_settings`) et nombre de pages d'un PDF — avant, défauts du modèle."""
    from django.apps import apps as django_apps
    from wama.common.utils.media_paths import reference_or_copy
    from wama.common.utils.user_settings import element_columns, inputs_by_port
    from wama.reader.views import _wrap_reading_in_batch, new_reading_settings

    ReadingItem = django_apps.get_model(app_label, 'ReadingItem')
    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input')

    # Les COLONNES de la cascade commune (le curseur, réglage d'APP sans colonne, n'y est pas).
    settings_values = new_reading_settings(user, app=app_label,
                                           inputs=inputs_by_port(app_label, str(dest_path)))
    item = ReadingItem(user=user, original_filename=dest_path.name, status='PENDING',
                       **element_columns(settings_values, ReadingItem))
    item.input_file.name = relative_path
    item.save()

    if dest_path.suffix.lower() == '.pdf':
        try:
            from wama.reader.tasks import _count_pdf_pages
            pages = _count_pdf_pages(str(dest_path))
            if pages:
                item.page_count = pages
                item.save(update_fields=['page_count'])
        except Exception as exc:
            logger.warning(f"[filemanager] reader : pages de {dest_path.name} non comptées : {exc}")

    # Le lot d'un élément de la SOURCE seulement : celui d'une jumelle ne peut pas se lier aux
    # lots du reader (Django refuse l'instance d'un autre modèle — l'import échouait, après avoir
    # créé un lot vide chez la source) ; la page de la jumelle enveloppe ses orphelins.
    if app_label == 'reader':
        _wrap_reading_in_batch(item)

    return {
        'imported': True,
        'app': app_label,
        'id': item.id, 'model': item._meta.label,
        'filename': dest_path.name,
        'path': relative_path,
    }


def import_to_converter(source_path, user, app_label='converter'):
    """Import a file to the Converter queue.

    Like every other app: POINT the source when it lives in the user's tree, COPY it
    otherwise (`reference_or_copy`, since 2026-09-23), and create a PENDING ConversionJob
    referencing it (deleting the job never removes the user's original). The output format is
    the last one used for this media type, as on a card deposit — empty when there is none,
    the user then picks it on the Converter page (settings modal) — and the job is born
    COMPLETE with the schema defaults (`apply_birth_settings`, ROADMAP §23.2quater).
    The on-the-fly "Conversion rapide" is a separate flow (in-place, no copy).

    `app_label` : re-cible l'importeur sur une JUMELLE de bac à sable (`converter_01`) —
    même schéma par construction (facette data), tables et dossier d'input SÉPARÉS. C'est
    ce paramètre que `importer_for()` détecte pour dériver l'importeur d'une jumelle au
    lieu d'exiger une ligne écrite à la main au registre (une jumelle qui importerait dans
    sa SOURCE ne mesurerait plus rien).
    """
    from django.apps import apps as django_apps
    from wama.converter.utils.format_router import detect_media_type
    from wama.converter.utils.format_router import output_format_for
    from wama.converter.views import apply_birth_settings
    from wama.common.utils.media_paths import reference_or_copy

    ConversionJob = django_apps.get_model(app_label, 'ConversionJob')

    media_type = detect_media_type(source_path.name)
    if media_type is None:
        raise ValueError(f"Type de fichier non supporté par le Converter : {source_path.suffix}")

    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input')

    job = ConversionJob.objects.create(
        user=user,
        input_filename=dest_path.name,
        media_type=media_type,
        # Le format AUTOMATIQUE de la nature (la règle de toutes les voies) — il restait VIDE
        # quand l'utilisateur n'avait encore rien converti de cette nature.
        output_format=output_format_for(user, media_type, app=app_label),
        status='PENDING',
    )
    job.input_file.name = relative_path
    touched = ['input_file']
    # Une jumelle générée ne porte pas l'écriture des réglages (`poser_reglages`) : elle garde
    # les défauts de son modèle, comme avant.
    if hasattr(job, 'poser_reglages'):
        from wama.common.utils.user_settings import inputs_by_port
        touched += [f for f in apply_birth_settings(
            job, media_type, inputs=inputs_by_port(app_label, str(dest_path))) if f not in touched]
    job.save(update_fields=touched)

    return {
        'imported': True,
        'app': app_label,
        'id': job.id, 'model': job._meta.label,
        'filename': dest_path.name,
        'path': relative_path,
    }


def import_to_transcriber(source_path, user, app_label='transcriber'):
    """Import a file to Transcriber app. `app_label` re-cible une jumelle (importer_for).

    L'élément naît comme au dépôt de la card (2026-10-13) : réglages de l'auteur par la cascade
    commune (`new_transcript_settings`) et durée lue sur le fichier — avant, défauts du modèle,
    et une durée rattrapée seulement au rendu suivant de la file."""
    from django.apps import apps as django_apps
    from wama.common.utils.media_paths import reference_or_copy
    from wama.common.utils.user_settings import inputs_by_port
    from wama.transcriber.views import _describe_audio, new_transcript_settings

    Transcript = django_apps.get_model(app_label, 'Transcript')
    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input')

    # status='DRAFT' : une card BROUILLON dans la file, comme au dépôt (le « staging » à
    # valider est retiré depuis le 2026-06-29) ; rien n'est lancé.
    transcript = Transcript.objects.create(
        user=user, status='DRAFT',
        **new_transcript_settings(user, model=Transcript, app=app_label,
                                  inputs=inputs_by_port(app_label, str(dest_path))))
    transcript.audio.name = relative_path
    transcript.save()
    try:
        _describe_audio(transcript)
    except Exception as exc:
        logger.warning(f"[filemanager] transcriber : durée de {dest_path.name} non lue : {exc}")

    return {
        'imported': True,
        'app': app_label,
        'id': transcript.id, 'model': transcript._meta.label,
        'filename': dest_path.name,
        'path': relative_path,
        'staged': True,
    }


def import_to_face_analyzer(source_path, user, app_label='face_analyzer'):
    """Import a video file to Face Analyzer app. `app_label` re-cible une jumelle."""
    from django.apps import apps as django_apps
    from wama.common.utils.media_paths import reference_or_copy

    AnalysisSession = django_apps.get_model(app_label, 'AnalysisSession')
    dest_path, relative_path = reference_or_copy(source_path, app_label, user.id, 'input')

    session = AnalysisSession.objects.create(
        user=user,
        mode=AnalysisSession.AnalysisMode.VIDEO,
        status=AnalysisSession.Status.PENDING
    )
    session.input_file.name = relative_path
    session.save()

    return {
        'imported': True,
        'app': app_label,
        'id': str(session.id),
        'filename': dest_path.name,
        'path': relative_path,
    }


def import_to_cam_analyzer(source_path, user, app_label='cam_analyzer'):
    """Import a video file to Cam Analyzer app (copies to input folder).
    `app_label` re-cible une jumelle (importer_for) — pas de ligne ORM ici, la copie suffit.

    ⚠ LE SEUL IMPORTEUR QUI COPIE ENCORE, et c'est voulu (2026-09-23) : cam_analyzer lit ses
    entrées **PAR DOSSIER** — il cherche un `.rec` dans `users/<uid>/cam_analyzer/input` et range
    les sources RTMaps sous `input/rtmaps/` — et aucune ligne de base ne décrit ce qu'il importe.
    POINTER ne déposerait rien dans ce dossier : l'app ne verrait plus le fichier. La règle du
    dépôt (« aucune référence en base n'y signifie pas orphelin ») dit déjà la même chose.
    """
    from wama.common.utils.media_paths import copy_into_app_input

    dest_path, relative_path = copy_into_app_input(source_path, app_label, user.id, 'input')

    return {
        'imported': True,
        'app': app_label,
        'filename': dest_path.name,
        'path': relative_path,
    }


# ── Registre des apps RECEVABLES — la seule source du geste « Envoyer vers… » ──────────
#
# Le geste a deux moitiés, et elles étaient bâties sur des sources DIFFÉRENTES :
#   • le MENU, chez le client, listait toutes les entrées de `WAMA_APP_CATALOG` dont les
#     extensions correspondaient (13 apps) ;
#   • la RÉCEPTION, ici, validait contre un `valid_apps = [...]` écrit à la main (10 apps),
#     puis dispatchait par une chaîne if/elif — une SECONDE liste, à tenir en accord avec la
#     première.
# Rien n'obligeait les trois à coïncider, et l'écart ne produisait qu'un toast rouge :
# avatarizer, composer et converter_01 étaient OFFERTS puis REFUSÉS (« Invalid app »).
# Mesuré le 2026-08-28 par `<app>.send_to` — 8 OK / 3 échecs / 3 skips.
#
# Le registre ci-dessous EST le dispatch : on ne peut plus déclarer une app recevable sans
# lui donner sa fonction, ni écrire une fonction qui ne soit pas atteinte. Et `receivable_apps()`
# alimente le résolveur SERVEUR de « Envoyer vers… » (`common/services/send_to.py` — cards ET
# arbre de fichiers depuis le 2026-09-14), donc le menu ne peut plus proposer ce que le serveur
# refuse : une app sans importeur n'apparaît tout simplement pas.
#
# ⏳ Reste dû : avatarizer et composer n'ont toujours PAS d'importeur — ils ne mentent
# plus, c'est tout. Tous deux sont prompt-primaires (le fichier y est une RÉFÉRENCE : voix à
# cloner, mélodie) : leur importeur attend le contrat d'import PAR RÔLE (`CARD_DESIGN §11.8`).
# ✅ Le 3ᵉ trou (converter_01, app GÉNÉRÉE) est fermé le 2026-08-30 par la voie que ce
# commentaire réclamait : l'importeur d'une jumelle est DÉRIVÉ de sa source (`importer_for()`
# ci-dessous, via `generated_from` + le paramètre `app_label`), jamais une ligne écrite ici.
IMPORTERS = {
    'anonymizer':    import_to_anonymizer,
    'cam_analyzer':  import_to_cam_analyzer,
    'converter':     import_to_converter,
    'describer':     import_to_describer,
    'enhancer':      import_to_enhancer,
    'face_analyzer': import_to_face_analyzer,
    'imager':        import_to_imager,
    'reader':        import_to_reader,
    'synthesizer':   import_to_synthesizer,
    'transcriber':   import_to_transcriber,
}


def importer_for(target_app):
    """L'importeur d'une app — ou celui DÉRIVÉ de sa source pour une jumelle de bac à sable.

    Une jumelle (`APP_CATALOG[...]['generated_from']`) n'écrit jamais sa ligne au registre :
    elle hérite de l'importeur de sa SOURCE, re-ciblé sur son `app_label` — à condition que
    cet importeur sache être re-ciblé (paramètre `app_label` dans sa signature). Une source
    non paramétrable rend None : la jumelle n'apparaît pas au menu, plutôt qu'un import qui
    écrirait dans la SOURCE (une jumelle qui agit sur son original ne mesure plus rien).
    """
    fn = IMPORTERS.get(target_app)
    if fn is not None:
        return fn
    from wama.common.app_registry import APP_CATALOG
    from wama.common.sandbox import retarget_callable
    spec = APP_CATALOG.get(target_app) or {}
    source = spec.get('generated_from')
    if not source:
        return _born_importer(target_app) if spec.get('sandbox') else None
    src_fn = IMPORTERS.get(source or '')
    # La règle de dérivation, commune avec l'outil de création d'une jumelle (2026-10-29).
    return retarget_callable(src_fn, target_app) if src_fn is not None else None


def _born_importer(label):
    """L'importeur d'une app NÉE D'UN MANIFESTE (2026-11-05 — le Writer et le Translator
    n'apparaissaient pas à « Envoyer vers… »). Elle n'a pas de source dont re-cibler l'importeur ;
    elle a l'outil de création que l'assistant et le Studio empruntent déjà
    (`tool_api.add_to_<label>`, DÉRIVÉ de la vue de dépôt de sa card — `_card_creator`). L'import
    l'emprunte aussi : le fichier va au PREMIER port de la card qui prend sa nature
    (`app_registry.file_ports_for`, la lecture de l'intake et des naissances), pointé ou copié
    comme par tout importeur (`reference_or_copy`), puis désigné à ce port. Les gardes et les refus
    sont ceux du dépôt sur la card. None : aucun outil de création dérivable — l'app n'est pas offerte."""
    from wama.tool_api import TOOL_REGISTRY, creator_derivable
    if not creator_derivable(label) or f'add_to_{label}' not in TOOL_REGISTRY:
        return None

    def importer(source_path, user):
        from wama.common.app_registry import category_of_path, file_ports_for
        from wama.common.utils.media_paths import reference_or_copy
        ports = file_ports_for(label, category_of_path(source_path.name))
        if not ports:
            raise ValueError(f"Aucun port de {label} ne prend ce fichier ({source_path.suffix}).")
        dest_path, relative_path = reference_or_copy(source_path, label, user.id, 'input')
        created = TOOL_REGISTRY[f'add_to_{label}'](user, **{ports[0]['id']: relative_path})
        if created.get('error'):
            raise ValueError(created['error'])
        return {'imported': True, 'app': label, 'id': created.get('item_id'),
                'filename': dest_path.name, 'path': relative_path}
    return importer


def receivable_apps(user=None):
    """Les apps que le gestionnaire de fichiers sait REMPLIR, dans l'ordre alphabétique.

    Les apps du bac à sable s'y ajoutent quand leur importeur se DÉRIVE (`importer_for`) : une
    jumelle de celui de sa source, une app née d'un manifeste de son outil de création.
    `user` fourni → une app du bac à sable n'est listée que si sa PAGE lui est accessible
    (dev-only) : le menu suit le même portier que la surface, jamais un cran de plus.
    """
    jumelles = []
    try:
        from wama.common.app_registry import APP_CATALOG
        for app, spec in APP_CATALOG.items():
            if not (spec.get('generated_from') or spec.get('sandbox')) or app in IMPORTERS \
                    or importer_for(app) is None:
                continue
            if user is not None:
                from wama.accounts.permissions import accessible
                if not accessible(user, 'app', app):
                    continue
            jumelles.append(app)
    except Exception:
        # Repli SÛR : sans catalogue lisible, les jumelles n'apparaissent pas — les 10 apps
        # du registre, elles, restent servies.
        jumelles = []
    return sorted([*IMPORTERS, *jumelles])


# ── Mounted Folders API ────────────────────────────────────────────────────────

def _parse_unc_path(path_str):
    r"""
    Detect and parse a UNC path (\\server\share\sub or //server/share/sub).
    Returns {'server', 'share', 'subpath'} or None if not UNC.
    """
    import re
    p = path_str.strip().replace('\\', '/')
    m = re.match(r'^//([^/]+)/([^/]+)(/.*)?$', p)
    if not m:
        return None
    return {
        'server':  m.group(1),
        'share':   m.group(2),
        'subpath': (m.group(3) or '').lstrip('/'),
    }


def _resolve_smb_host(server):
    """`(host, error)` — le nom que `mount.cifs` saura résoudre.

    Un nom COURT (`serveur`) ne se résout pas de façon fiable depuis WSL2 : aucun domaine de
    recherche n'y est configuré, et la réponse dépend du relais de noms de Windows (mesuré le
    2026-10-04 : six échecs sur six, après une réussite isolée). On essaie donc D'ABORD les
    suffixes déclarés par le site (`WAMA_SMB_DNS_SUFFIXES`), puis le nom tel quel. Un nom qui
    porte déjà un point (nom complet, adresse IP) n'est jamais réécrit.
    """
    import socket

    def _known(name):
        try:
            socket.getaddrinfo(name, 445, type=socket.SOCK_STREAM)
            return True
        except OSError:
            return False

    candidates = [server]
    if '.' not in server:
        suffixes = list(getattr(settings, 'WAMA_SMB_DNS_SUFFIXES', []) or [])
        candidates = [f'{server}.{s}' for s in suffixes] + [server]
    for name in candidates:
        if _known(name):
            return name, None
    if '.' in server:
        return None, f"Serveur « {server} » introuvable sur le réseau (nom non résolu)."
    return None, (f"Serveur « {server} » introuvable : un nom court ne se résout pas depuis le "
                  f"serveur WAMA. Saisissez le nom complet (ex. {server}.mondomaine.fr).")


def _smb_identity(username, domain):
    """`(username, domain)` tels qu'ils partent au serveur.

    `DOMAINE\\utilisateur` est séparé ; sans domaine saisi, celui du site s'applique
    (`WAMA_SMB_DEFAULT_DOMAIN`) — un serveur rattaché à un annuaire refuse une session sans
    domaine (`STATUS_LOGON_FAILURE`, mesuré le 2026-10-04). Un identifiant `nom@domaine` porte
    déjà le sien : on n'y ajoute rien.
    """
    username = (username or '').strip()
    domain = (domain or '').strip()
    if '\\' in username:
        typed_domain, _, username = username.partition('\\')
        domain = domain or typed_domain.strip()
    if username and not domain and '@' not in username:
        domain = (getattr(settings, 'WAMA_SMB_DEFAULT_DOMAIN', '') or '').strip()
    return username, domain


def _try_cifs_mount(server, share, subpath='', username=None, password=None, domain=None):
    """
    Mount an SMB/CIFS share on Linux/WSL2 under /mnt/wama_mounts/<server>_<share>/.
    Tries guest access when no credentials are provided.

    Returns (success: bool, linux_path: str | None, error: str | None)
    Special error values: 'AUTH_REQUIRED' (no credentials were sent and the share refuses
    guests) and 'AUTH_REFUSED' (credentials were sent and the server rejected them).
    """
    import subprocess, os, re, sys

    if not sys.platform.startswith('linux'):
        return False, None, 'CIFS auto-mount uniquement sur Linux/WSL2.'

    sudoers_hint = (
        'Autorisez le montage sans mot de passe (une fois, dans WSL2) :\n'
        '  echo "$(whoami) ALL=(ALL) NOPASSWD: /usr/bin/mount, /usr/bin/umount, '
        '/bin/mount, /bin/umount" | sudo tee /etc/sudoers.d/wama-cifs'
    )

    # Sanitise mount point name
    safe = re.sub(r'[^\w_-]', '_', f'{server}_{share}')

    # Point de montage : brique partagée avec le montage rclone (`remote_mounts`).
    from wama.filemanager.remote_mounts import make_mount_point
    mount_point, mkdir_errors = make_mount_point(safe)
    if mount_point is None:
        return False, None, ('Impossible de créer le point de montage — '
                             + ' ; '.join(mkdir_errors) + '\n' + sudoers_hint)

    # Already mounted?
    check = subprocess.run(['mountpoint', '-q', str(mount_point)], capture_output=True)
    if check.returncode == 0:
        linux_path = str(mount_point / subpath) if subpath else str(mount_point)
        return True, linux_path, None

    # Le nom que mount.cifs saura résoudre (suffixe du site pour un nom court). Le point de
    # montage, lui, reste nommé d'après le nom SAISI : il ne change pas d'un essai à l'autre.
    host, host_error = _resolve_smb_host(server)
    if host is None:
        return False, None, host_error
    # La même garde de sortie que le chemin rclone (`remote_mounts.check_access`) : le réseau
    # privé admis, jamais le serveur WAMA lui-même (2026-11-27).
    from wama.filemanager.remote_mounts import target_refusal
    refusal = target_refusal({'type': 'smb', 'host': host})
    if refusal:
        return False, None, refusal

    # Build CIFS options — identifiants via fichier credentials 0600 (jamais dans la
    # ligne de commande : elle est visible de tous dans `ps`)
    uid = os.getuid()
    gid = os.getgid()
    opts = [f'uid={uid}', f'gid={gid}', 'vers=3.0', 'nounix']
    cred_file = None
    if username:
        import tempfile
        cf = tempfile.NamedTemporaryFile('w', delete=False,
                                         prefix='wama_cifs_', suffix='.cred')
        cf.write(f'username={username}\npassword={password or ""}\n')
        if domain:
            cf.write(f'domain={domain}\n')
        cf.close()
        os.chmod(cf.name, 0o600)
        cred_file = cf.name
        opts.append(f'credentials={cred_file}')
    else:
        opts.append('guest')

    # sudo -n : échoue immédiatement si un mot de passe serait requis (un process web
    # ne doit JAMAIS attendre un prompt sudo)
    cmd = ['sudo', '-n', 'mount', '-t', 'cifs',
           f'//{host}/{share}', str(mount_point),
           '-o', ','.join(opts)]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if result.returncode == 0:
            linux_path = str(mount_point / subpath) if subpath else str(mount_point)
            return True, linux_path, None
        err = (result.stderr.strip() or result.stdout.strip() or 'Erreur de montage inconnue')
        # 1) sudo lui-même refuse (config hôte, PAS les identifiants du partage)
        if 'password is required' in err or err.startswith('sudo:'):
            return False, None, ('Le serveur WAMA n\'est pas autorisé à monter sans mot de '
                                 'passe.\n' + sudoers_hint)
        # 2) Identifiants du partage refusés
        if any(k in err for k in ('Permission denied', 'NT_STATUS_LOGON_FAILURE',
                                   'NT_STATUS_ACCESS_DENIED', 'ERRDOS', 'Invalid argument')):
            # Le serveur dit la même chose dans les deux cas ; ce qui les distingue est ce
            # que NOUS avons envoyé. Sans cela l'écran répondait « renseignez vos
            # identifiants » à qui venait de les renseigner.
            return False, None, 'AUTH_REFUSED' if username else 'AUTH_REQUIRED'
        return False, None, err
    except subprocess.TimeoutExpired:
        return False, None, 'Timeout lors du montage CIFS (20 s).'
    except FileNotFoundError:
        return False, None, ('mount.cifs introuvable. Installez cifs-utils : '
                             'sudo apt install cifs-utils\n' + sudoers_hint)
    except Exception as e:
        return False, None, str(e)
    finally:
        if cred_file:
            try:
                os.unlink(cred_file)
            except OSError:
                pass


def _resolve_path(path_str):
    """Convert any path format (Windows absolute, UNC, Linux) to a server-accessible path.
    Handles WSL environment transparently via wslpath when available.
    """
    import sys
    import subprocess

    p = path_str.strip()
    if not p:
        return p

    # Normalise backslashes for analysis
    p_fwd = p.replace('\\', '/')

    if sys.platform.startswith('linux'):
        # Running in WSL2 — Windows/UNC paths must be converted via wslpath.
        # Check BEFORE the `startswith('/')` guard: a UNC path like \\server\share
        # becomes //server/share after normalisation, which starts with '/' but is
        # NOT a native Linux path.
        is_windows_drive = len(p_fwd) >= 3 and p_fwd[1] == ':'
        # UNC: original had backslashes OR normalised to //server/... (but not ///...)
        is_unc = '\\' in p or (p_fwd.startswith('//') and len(p_fwd) > 2 and p_fwd[2] not in ('/', ' '))

        if is_windows_drive or is_unc:
            # Try wslpath first (handles both drive letters and UNC shares)
            try:
                result = subprocess.run(
                    ['wslpath', p],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0 and result.stdout.strip():
                    return result.stdout.strip()
            except Exception:
                pass

            # Manual fallback: drive letter C:\... → /mnt/c/...
            if is_windows_drive:
                drive = p_fwd[0].lower()
                rest = p_fwd[3:]
                return f'/mnt/{drive}/{rest}'

            # UNC path with no wslpath result — return as-is (will fail isdir;
            # user must mount the CIFS share in WSL2 first)
            return p_fwd

        # Already a native Linux absolute path
        if p_fwd.startswith('/'):
            return p_fwd

    else:
        # Native Windows: //server/share is a valid UNC representation
        if p_fwd.startswith('/'):
            return p_fwd

    # Fallback: normalise to forward slashes
    return p_fwd


@require_GET
def api_find_folder(request):
    """Find a server-side folder path by name + file fingerprint.
    Called after the browser folder-picker gives us the folder name and a few file names/sizes.
    Query params:
      name  : folder name (e.g. "MEDIAS")
      files : comma-separated "filename:size" pairs for fingerprinting
    Returns: {path, found}
    """
    import threading

    # Retrouver un dossier du SERVEUR par son nom : même règle que le parcours (2026-11-06).
    if not local_folder_allowed(get_user(request)):
        return JsonResponse({'error': LOCAL_FOLDER_REFUSAL}, status=403)

    folder_name = request.GET.get('name', '').strip()
    files_param = request.GET.get('files', '').strip()

    if not folder_name:
        return JsonResponse({'path': None, 'found': False})

    # Parse fingerprint: {"filename": size_in_bytes, ...}
    fingerprint = {}
    for item in files_param.split(','):
        item = item.strip()
        if ':' in item:
            fname, _, fsize = item.rpartition(':')
            try:
                fingerprint[fname.strip()] = int(fsize)
            except ValueError:
                pass

    # Roots to search (WSL mounts, home, project area)
    candidate_roots = ['/mnt', '/home', '/data', str(Path(settings.BASE_DIR).parent)]
    search_roots = [r for r in candidate_roots if Path(r).is_dir()]

    def folder_matches(dirpath):
        if not fingerprint:
            return True
        needed = min(2, len(fingerprint))
        matched = 0
        for fname, fsize in list(fingerprint.items())[:5]:
            try:
                fp = Path(dirpath) / fname
                if fp.is_file() and fp.stat().st_size == fsize:
                    matched += 1
                    if matched >= needed:
                        return True
            except OSError:
                pass
        return False

    found_path = None

    def search(root, depth=0):
        nonlocal found_path
        if found_path or depth > 7:
            return
        try:
            with os.scandir(root) as entries:
                for entry in entries:
                    if found_path:
                        return
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if entry.name.startswith('.'):
                        continue
                    if entry.name == folder_name and folder_matches(entry.path):
                        found_path = entry.path
                        return
                    try:
                        search(entry.path, depth + 1)
                    except (PermissionError, OSError):
                        pass
        except (PermissionError, OSError):
            pass

    def run():
        for root in search_roots:
            if found_path:
                return
            search(root)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout=8)

    if found_path:
        return JsonResponse({'path': found_path, 'found': True})
    return JsonResponse({'path': None, 'found': False})


@require_GET
def api_validate_path(request):
    """Validate and resolve a user-provided path (Windows/UNC/Linux).
    Returns: {resolved, accessible, name, is_smb?, smb_server?, smb_share?, smb_subpath?, smb_hint?}
    """
    import os, sys
    path_str = request.GET.get('path', '').strip()
    if not path_str:
        return JsonResponse({'resolved': '', 'accessible': False, 'name': ''})

    # Une ADRESSE web (Nextcloud, WebDAV) : dossier distant monté par rclone (2026-10-10).
    from wama.filemanager import remote_mounts
    if remote_mounts.is_remote_url(path_str):
        config = remote_mounts.webdav_config(path_str)
        return JsonResponse({
            'resolved': config['url'], 'accessible': False,
            'name': remote_mounts.display_name(config),
            'is_remote': True, 'remote_vendor': config['vendor'],
            'remote_hint': ("Nuage de fichiers (WebDAV) : connectez-vous par le navigateur, ou "
                            "par identifiant et mot de passe."),
            # Les champs à saisir, DÉCLARÉS par le type de stockage (`remote_mounts`).
            'storage': remote_mounts.storage_form('webdav'),
        })

    last = path_str.replace('\\', '/').rstrip('/').rsplit('/', 1)[-1]
    unc = _parse_unc_path(path_str)
    # Un chemin LOCAL du serveur ne se sonde pas (« ce dossier existe-t-il ? ») hors d'un
    # administrateur — même règle que sa connexion (2026-11-06).
    if not unc and not local_folder_allowed(get_user(request)):
        return JsonResponse({'resolved': '', 'accessible': False, 'name': last,
                             'error': LOCAL_FOLDER_REFUSAL}, status=403)

    resolved = _resolve_path(path_str)
    try:
        accessible = os.path.isdir(resolved)
    except Exception:
        accessible = False

    response = {'resolved': resolved, 'accessible': accessible, 'name': last}

    # Detect SMB/UNC network path
    if unc:
        # Le domaine d'annuaire du site, pour PRÉREMPLIR le champ : un utilisateur n'a pas à le
        # connaître. Vide tant que le site ne le déclare pas.
        default_domain = getattr(settings, 'WAMA_SMB_DEFAULT_DOMAIN', '') or ''
        response.update({
            'is_smb':      True,
            'smb_server':  unc['server'],
            'smb_share':   unc['share'],
            'smb_subpath': unc['subpath'],
            'smb_default_domain': default_domain,
            'storage': remote_mounts.storage_form('smb', {'smb_domain': default_domain}),
        })
        if not accessible and sys.platform.startswith('linux'):
            response['smb_hint'] = (
                'Partage réseau détecté. Entrez vos identifiants AD pour le monter automatiquement '
                '(laissez vide pour tenter un accès invité).'
            )

    return JsonResponse(response)


@require_GET
def api_browse_fs(request):
    """Return subdirectories of a server path for the in-browser folder picker.
    Query param: ?path=<absolute_path>  (defaults to a sensible root)
    Returns: {path, parent, parts (breadcrumb), dirs}
    """
    import sys

    # Le parcours de l'arbre du SERVEUR est le geste de qui connecte un dossier LOCAL :
    # administrateur seul (2026-11-06). Les « racines sûres » d'avant (`/mnt`, `/home`, `/tmp`, le
    # dépôt, les médias) ouvraient à tout membre le dépôt et les médias de tous.
    user = get_user(request)
    if not local_folder_allowed(user):
        return JsonResponse({'error': LOCAL_FOLDER_REFUSAL}, status=403)

    raw = request.GET.get('path', '').strip()

    # Default starting point
    if not raw:
        if sys.platform.startswith('linux'):
            raw = '/mnt'
        else:
            import os
            raw = os.path.expanduser('~')

    target = Path(raw).resolve()

    if not target.exists() or not target.is_dir():
        return JsonResponse({'error': f'Dossier introuvable : {target}'}, status=404)

    # List subdirectories (non-hidden, sorted)
    try:
        dirs = sorted(
            [d.name for d in target.iterdir()
             if d.is_dir() and not d.name.startswith('.')]
        )
    except PermissionError:
        dirs = []

    # Breadcrumb parts: list of {name, path}
    parts = [{'name': p or '/', 'path': str(Path(*target.parts[:i+1]))}
             for i, p in enumerate(target.parts)]

    parent = str(target.parent) if target != target.parent else None

    return JsonResponse({
        'path': str(target),
        'parent': parent,
        'parts': parts,
        'dirs': dirs,
    })


@require_http_methods(["GET", "POST"])
def api_mounts(request):
    """GET: list user's mounted folders. POST: add a new mount."""
    user = get_user(request)

    if request.method == 'GET':
        mounts = list(
            MountedFolder.objects.filter(user=user).values('id', 'name', 'local_path', 'created_at')
        )
        # Les nuages DÉCLARÉS par l'instance (type `stockage`, adresse posée par un admin sur la
        # page Sources externes) : proposés dans la fenêtre de connexion (2026-10-10).
        from wama.common import external_sources as es
        from wama.filemanager import remote_mounts
        webdav = {t.source for t in remote_mounts.STORAGE_TYPES if t.key == 'webdav'}
        clouds = [{'key': s.key, 'label': s.label, 'url': es.base_url(s.key)}
                  for s in es.SOURCES if s.key in webdav and es.address_origin(s.key)]
        # Les stockages à connexion OAuth (Google Drive, OneDrive) dont l'instance a posé le
        # client : rien à saisir, l'accès s'accorde dans le navigateur (2026-10-11).
        return JsonResponse({'mounts': mounts, 'clouds': clouds,
                             'storages': remote_mounts.oauth_types_offered()})

    # POST — add a new mount
    try:
        data = json.loads(request.body)
        name = data.get('name', '').strip()
        local_path = data.get('local_path', '').strip()
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    if not name or not local_path:
        return JsonResponse({'error': 'Nom et chemin requis'}, status=400)

    from wama.filemanager import remote_mounts
    if remote_mounts.is_remote_url(local_path):
        return _add_remote_mount(user, name, local_path, data)

    smb_username = data.get('smb_username', '').strip()
    smb_password = data.get('smb_password', '').strip()
    smb_domain   = data.get('smb_domain',   '').strip()
    smb_username, smb_domain = _smb_identity(smb_username, smb_domain)

    import sys, os
    unc = _parse_unc_path(local_path)
    smb_config = None

    if unc and sys.platform.startswith('linux') and _smb_by_rclone(smb_password):
        # Partage réseau monté par rclone (2026-10-11) : sans `sudo`, et le mot de passe gardé
        # CHIFFRÉ permet le remontage au redémarrage, que le montage du noyau n'a jamais eu.
        host, host_error = _resolve_smb_host(unc['server'])
        if host is None:
            return JsonResponse({'error': host_error}, status=400)
        config = remote_mounts.smb_config(unc['server'], host, unc['share'], unc['subpath'],
                                          smb_username, smb_domain)
        return _save_remote_mount(user, name, config, smb_password)

    if unc and sys.platform.startswith('linux'):
        # Repli : le montage du noyau (cifs), sur une installation sans rclone.
        success, linux_path, error = _try_cifs_mount(
            unc['server'], unc['share'], unc['subpath'],
            username=smb_username or None,
            password=smb_password or None,
            domain=smb_domain or None,
        )
        if not success:
            return _mount_refusal({'type': 'smb', 'user': smb_username, 'domain': smb_domain},
                                  error)

        resolved = linux_path
        smb_config = {
            'server':   unc['server'],
            'share':    unc['share'],
            'subpath':  unc['subpath'],
            'username': smb_username or None,
            'domain':   smb_domain or None,
            'guest':    not smb_username,
        }
    else:
        # Un dossier LOCAL du serveur : administrateur seul (`local_folder_allowed`).
        if not unc and not local_folder_allowed(user):
            return JsonResponse({'error': LOCAL_FOLDER_REFUSAL}, status=403)
        resolved = _resolve_path(local_path)
        resolved_path = Path(resolved)
        # Allow saving even if temporarily offline
        if resolved_path.exists() and not resolved_path.is_dir():
            return JsonResponse({'error': 'Le chemin doit pointer vers un dossier.'}, status=400)

    mount = MountedFolder.objects.create(
        user=user, name=name, local_path=resolved, smb_config=smb_config
    )
    return JsonResponse({'success': True, 'id': mount.id, 'name': mount.name})


def _add_remote_mount(user, name, url, data):
    """Connecte un dossier DISTANT (Nextcloud, WebDAV) par rclone — `remote_mounts.py`.

    Les identifiants sont vérifiés AVANT tout enregistrement ; le mot de passe d'application est
    gardé CHIFFRÉ, ce qui permet de remonter le dossier au redémarrage.
    """
    from wama.common.utils import secret_crypto
    from wama.filemanager import remote_mounts

    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    if not username or not password:
        return JsonResponse({'error': "Identifiant et mot de passe requis — ou « Se connecter "
                                      "par le navigateur ».", 'needs_auth': True}, status=401)
    if not secret_crypto.storage_available():
        return _secret_storage_missing()
    return _save_remote_mount(user, name, remote_mounts.webdav_config(url, username), password)


def _secret_storage_missing():
    # Refuser AVANT d'écrire : une exception levée pendant `save()` casse la transaction.
    return JsonResponse({'error': "Enregistrement des identifiants indisponible sur ce "
                                  "serveur (DJANGO_SECRET_KEY absente de .env)."}, status=400)


def _smb_by_rclone(password):
    """Le partage réseau passe-t-il par rclone ? Oui dès que rclone le sait monter — sauf quand
    un mot de passe devrait être gardé et que le stockage chiffré manque. Le montage du noyau
    (`_try_cifs_mount`) reste alors le repli : une installation sans rclone ne perd rien."""
    from wama.common.utils import secret_crypto
    from wama.filemanager import remote_mounts
    return (bool(remote_mounts.rclone_binary()) and remote_mounts.backend_available('smb')
            and (not password or secret_crypto.storage_available()))


def _mount_refusal(config, error):
    """Ce que l'écran dit d'un montage refusé — un seul texte par cas, quel que soit le chemin
    de montage (rclone ou noyau)."""
    smb = config.get('type') == 'smb'
    if error == 'AUTH_REFUSED':
        if smb:
            user, domain = config.get('user') or '', config.get('domain') or ''
            tried = f"{domain}\\{user}" if domain else user
            text = (f"Identifiants refusés par le serveur pour « {tried} » — vérifiez le nom "
                    "d'utilisateur, le mot de passe et le domaine.")
        else:
            text = (f"Identifiants refusés par le serveur pour « {config.get('user')} ». Si le "
                    "nuage n'accepte pas le mot de passe du compte, utilisez « Se connecter par "
                    "le navigateur ».")
        return JsonResponse({'error': text, 'needs_auth': True, 'auth_refused': True}, status=401)
    if error == 'AUTH_REQUIRED':
        return JsonResponse({'error': 'Authentification requise pour ce partage.',
                             'needs_auth': True}, status=401)
    fallback = 'Impossible de monter le partage.' if smb else 'Impossible de monter le dossier.'
    return JsonResponse({'error': error or fallback}, status=400)


def _save_remote_mount(user, name, config, password):
    """Monte le dossier distant (identifiants vérifiés d'abord) et ne l'enregistre qu'ensuite.

    Un dossier que l'utilisateur a DÉJÀ connecté (même point de montage) n'est pas enregistré
    une seconde fois : le retrait du premier enregistrement laissait le second, et le dossier
    « réapparaissait » (vécu le 2026-10-12 — la connexion par identifiants lancée pendant que
    celle par le navigateur montait). La réponse le dit (`already`) ; le secret en trop est
    libéré, sauf un jeton OAuth, qui REMPLACE l'ancien : le révoquer retirerait l'accès entier,
    celui du dossier déjà connecté compris (même autorisation chez le fournisseur).
    """
    from django.contrib.auth import get_user_model
    from django.db import transaction
    from wama.filemanager import remote_mounts

    ok, linux_path, error = remote_mounts.mount(config, password)
    if not ok:
        return _mount_refusal(config, error)

    with transaction.atomic():
        # Verrou PAR UTILISATEUR : deux connexions simultanées ne créent pas deux enregistrements.
        get_user_model().objects.select_for_update().filter(pk=user.pk).first()
        existing = MountedFolder.objects.filter(user=user, local_path=linux_path).first()
        if existing is None:
            mount = MountedFolder.objects.create(user=user, name=name, local_path=linux_path,
                                                 remote_config=config,
                                                 remote_secret=password or '')
            return JsonResponse({'success': True, 'id': mount.id, 'name': mount.name})
        st = remote_mounts.storage_type(config.get('type'))
        if st and st.oauth and password:
            existing.remote_secret = password
            existing.save(update_fields=['remote_secret'])
    if not (st and st.oauth) and password and password != existing.remote_secret:
        remote_mounts.release_credentials(config, password)
    return JsonResponse({'success': True, 'id': existing.id, 'name': existing.name,
                         'already': True})


#: Connexions PAR LE NAVIGATEUR en cours (Login Flow de Nextcloud, OAuth), gardées dans la
#: SESSION : leurs jetons ne quittent jamais le serveur, et un utilisateur ne voit que les siennes.
_LOGIN_FLOWS_KEY = 'filemanager_login_flows'


def _live_flows(request):
    """Les connexions en cours de cette session, les expirées retirées."""
    import time
    from wama.filemanager import remote_mounts
    now = time.time()
    return {k: v for k, v in request.session.get(_LOGIN_FLOWS_KEY, {}).items()
            if now - v['started'] < remote_mounts.LOGIN_FLOW_LIFETIME_S}


@require_POST
def api_mount_login_flow(request):
    """Démarre la connexion à un nuage PAR LE NAVIGATEUR (Nextcloud Login Flow v2) et rend la
    page où l'utilisateur accorde l'accès. `remote_mounts.login_flow_start`."""
    import secrets
    import time
    from wama.common.utils import secret_crypto
    from wama.filemanager import remote_mounts

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    name = (data.get('name') or '').strip()
    url = (data.get('local_path') or '').strip()
    if not name or not remote_mounts.is_remote_url(url):
        return JsonResponse({'error': 'Nom et adresse du nuage requis.'}, status=400)
    if not secret_crypto.storage_available():
        return _secret_storage_missing()

    flow, error = remote_mounts.login_flow_start(url)
    if not flow:
        return JsonResponse({'error': error}, status=400)
    flows = _live_flows(request)
    flow_id = secrets.token_urlsafe(12)
    flows[flow_id] = {'server': flow['server'], 'endpoint': flow['endpoint'],
                      'token': flow['token'], 'url': url, 'name': name, 'started': time.time()}
    request.session[_LOGIN_FLOWS_KEY] = flows
    return JsonResponse({'flow_id': flow_id, 'login_url': flow['login']})


def _oauth_redirect_uri(request):
    """L'adresse de RETOUR déclarée chez le fournisseur : celle de l'instance quand elle est
    posée (`WAMA_PUBLIC_URL` — derrière un relais, l'adresse vue par Django peut différer),
    sinon celle de la requête."""
    from django.urls import reverse
    path = reverse('filemanager:api_mount_oauth_callback')
    base = (getattr(settings, 'WAMA_PUBLIC_URL', '') or '').strip().rstrip('/')
    return f'{base}{path}' if base else request.build_absolute_uri(path)


@require_POST
def api_mount_oauth(request):
    """Démarre la connexion à un stockage OAuth (Google Drive, OneDrive) : rend la page du
    fournisseur où l'utilisateur accorde l'accès. `remote_mounts.oauth_start`."""
    import time
    from wama.common.utils import secret_crypto
    from wama.filemanager import remote_mounts

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    key = (data.get('type') or '').strip()
    st = remote_mounts.storage_type(key)
    if not st or not st.oauth:
        return JsonResponse({'error': 'Stockage inconnu.'}, status=400)
    if not secret_crypto.storage_available():
        return _secret_storage_missing()

    flow, error = remote_mounts.oauth_start(key, _oauth_redirect_uri(request))
    if not flow:
        return JsonResponse({'error': error}, status=400)
    flows = _live_flows(request)
    flows[flow['state']] = {'kind': 'oauth', 'type': key, 'verifier': flow['verifier'],
                            'redirect_uri': flow['redirect_uri'], 'started': time.time(),
                            'name': (data.get('name') or '').strip()}
    request.session[_LOGIN_FLOWS_KEY] = flows
    return JsonResponse({'flow_id': flow['state'], 'login_url': flow['login']})


@require_GET
def api_mount_oauth_callback(request):
    """Le RETOUR du fournisseur, dans l'onglet ouvert pour l'accord : le code reçu est échangé
    contre un jeton, le dossier monté puis enregistré. L'issue est rangée dans la connexion en
    cours, que la fenêtre de WAMA interroge (`api_mount_login_flow_poll`) ; l'onglet ne montre
    qu'une ligne et peut se fermer.

    ⚠ `state` doit désigner une connexion ouverte PAR CETTE SESSION : c'est ce qui empêche un
    tiers de faire monter son propre stockage dans le compte d'un autre.
    """
    from django.utils.html import format_html
    from wama.filemanager import remote_mounts

    flows = _live_flows(request)
    state = request.GET.get('state', '')
    flow = flows.get(state)
    if not flow or flow.get('kind') != 'oauth' or 'result' in flow:
        return HttpResponse(format_html('<p>{}</p>', 'Connexion inconnue ou expirée — '
                                        'recommencez depuis WAMA.'), status=400)

    def finish(body, status):
        flow['result'] = {'body': body, 'status': status}
        request.session[_LOGIN_FLOWS_KEY] = flows
        text = (f"« {body.get('name')} » est connecté : vous pouvez fermer cet onglet."
                if status == 200 else body.get('error') or 'Connexion refusée.')
        return HttpResponse(format_html('<p style="font-family:sans-serif">{}</p>', text),
                            status=200 if status == 200 else 400)

    if request.GET.get('error') or not request.GET.get('code'):
        return finish({'error': "L'accès n'a pas été accordé."}, 400)
    token, error = remote_mounts.oauth_exchange(flow, request.GET['code'])
    if not token:
        return finish({'error': error}, 400)

    user = get_user(request)
    st = remote_mounts.storage_type(flow['type'])
    config = {'type': st.key, 'owner': user.id if user else '',
              **remote_mounts.oauth_account(st.key, token)}
    if st.key == 'onedrive' and not config.get('drive_id'):
        remote_mounts.release_credentials(config, token)
        return finish({'error': 'Aucun espace OneDrive trouvé pour ce compte.'}, 400)
    name = flow.get('name') or remote_mounts.display_name(config)
    response = _save_remote_mount(user, name, config, token)
    if response.status_code != 200:
        remote_mounts.release_credentials(config, token)   # pas d'accès orphelin
    return finish(json.loads(response.content), response.status_code)


@require_POST
def api_mount_login_flow_poll(request, flow_id):
    """Interroge une connexion par le navigateur : `pending` tant que l'accès n'est pas accordé ;
    une fois accordé, le dossier est monté et enregistré avec le secret reçu (mot de passe
    d'application de Nextcloud, jeton OAuth)."""
    import time
    from wama.filemanager import remote_mounts

    flows = request.session.get(_LOGIN_FLOWS_KEY, {})
    flow = flows.get(flow_id)
    if not flow:
        return JsonResponse({'error': 'Connexion inconnue ou terminée.'}, status=404)
    if time.time() - flow['started'] > remote_mounts.LOGIN_FLOW_LIFETIME_S:
        flows.pop(flow_id)
        request.session[_LOGIN_FLOWS_KEY] = flows
        return JsonResponse({'error': 'Délai dépassé — recommencez la connexion.'}, status=410)

    if flow.get('kind') == 'oauth':
        # Le montage s'est fait au RETOUR du fournisseur (`api_mount_oauth_callback`).
        if 'result' not in flow:
            return JsonResponse({'status': 'pending'})
        flows.pop(flow_id)
        request.session[_LOGIN_FLOWS_KEY] = flows
        return JsonResponse(flow['result']['body'], status=flow['result']['status'])

    status, payload = remote_mounts.login_flow_poll(flow)
    if status == 'pending':
        return JsonResponse({'status': 'pending'})
    flows.pop(flow_id)
    request.session[_LOGIN_FLOWS_KEY] = flows
    if status != 'granted':
        return JsonResponse({'error': payload}, status=400)

    login, password = payload['loginName'], payload['appPassword']
    user_id = remote_mounts.nextcloud_user_id(flow['server'], login, password)
    config = remote_mounts.webdav_config(flow['url'], user_id)
    config.update({'login_flow': True, 'server': flow['server'], 'login': login})
    response = _save_remote_mount(get_user(request), flow['name'], config, password)
    if response.status_code != 200:
        remote_mounts.release_credentials(config, password)   # pas d'accès orphelin au nuage
    return response


def remount_shares() -> dict:
    """Remonte les dossiers connectés au démarrage : partages réseau INVITÉS (CIFS) et dossiers
    DISTANTS (rclone, secret gardé chiffré). Rend `{remounted, skipped, errors}`.

    Le geste de `manage.py remount_shares`, que lance `start_wama_prod.sh` (2026-11-06). Il passait
    par cette route en HTTP sans session, autorisée par l'adresse `127.0.0.1` — une adresse que
    tout relais local porte aussi, et que la garde du gestionnaire refusait de toute façon au
    visiteur depuis le 2026-10-12 : le remontage au démarrage ne se faisait plus (mesuré : 403)."""
    import sys
    if not sys.platform.startswith('linux'):
        return {'remounted': 0, 'skipped': 0, 'errors': []}

    remounted, skipped, errors = 0, 0, []
    for mount in MountedFolder.objects.exclude(smb_config=None):
        cfg = mount.smb_config or {}
        server  = cfg.get('server', '')
        share   = cfg.get('share', '')
        subpath = cfg.get('subpath', '')
        if not server or not share:
            skipped += 1
            continue
        # Only auto-remount guest mounts (no stored password)
        if not cfg.get('guest', True):
            errors.append({'mount': mount.name, 'info': 'Credentials requis — reconnectez depuis l\'interface.'})
            skipped += 1
            continue
        success, linux_path, error = _try_cifs_mount(server, share, subpath)
        if success:
            remounted += 1
            # Update stored path in case mount point changed
            if linux_path and linux_path != mount.local_path:
                mount.local_path = linux_path
                mount.save(update_fields=['local_path'])
        else:
            skipped += 1
            errors.append({'mount': mount.name, 'error': error})

    # Dossiers DISTANTS (rclone) : leur secret est gardé chiffré, ils se remontent tous.
    from wama.filemanager.remote_mounts import ensure_mounted
    for mount in MountedFolder.objects.exclude(remote_config=None):
        if ensure_mounted(mount):
            remounted += 1
        else:
            skipped += 1
            errors.append({'mount': mount.name, 'error': 'remontage rclone impossible (journal)'})

    logger.warning(f'[Filemanager] remount_shares: remounted={remounted} skipped={skipped}')
    return {'remounted': remounted, 'skipped': skipped, 'errors': errors}


@require_GET
def api_remount_shares(request):
    """Remonter les dossiers connectés, à la demande d'un ADMINISTRATEUR (`is_admin_tier`, le
    niveau du profil). Le démarrage passe par `manage.py remount_shares` ; plus aucune adresse
    n'ouvre cette route (l'exemption `127.0.0.1` est retirée le 2026-11-06)."""
    from wama.accounts.permissions import is_admin_tier
    if not is_admin_tier(request.user):
        return JsonResponse({'error': 'Forbidden'}, status=403)
    return JsonResponse(remount_shares())


@require_POST
def api_mount_delete(request, pk):
    """Remove a mounted folder."""
    user = get_user(request)
    try:
        mount = MountedFolder.objects.get(pk=pk, user=user)
        mount.delete()
        # Un dossier distant n'est démonté que si plus aucun montage n'emploie ce chemin. Le
        # secret obtenu par le navigateur (mot de passe d'application, jeton OAuth) est alors
        # révoqué : rclone ne s'en sert plus.
        if mount.remote_config and not MountedFolder.objects.filter(
                local_path=mount.local_path).exists():
            from wama.filemanager.remote_mounts import release_credentials, unmount
            unmount(mount.local_path)
            release_credentials(mount.remote_config, mount.remote_secret)
        return JsonResponse({'success': True})
    except MountedFolder.DoesNotExist:
        return JsonResponse({'error': 'Non trouvé'}, status=404)


@require_POST
def api_mount_place_outputs(request, pk):
    """Déposer ou non les sorties des cards AUPRÈS des fichiers de ce dossier connecté (2026-12-02,
    `common/services/output_placement.py`). `{"enabled": true|false}`."""
    from wama.common.services.output_placement import set_placement
    try:
        enabled = bool(json.loads(request.body or '{}').get('enabled'))
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    mount = set_placement(get_user(request), f'mounts/{pk}', enabled)
    if mount is None:
        return JsonResponse({'error': 'Non trouvé'}, status=404)
    return JsonResponse({'success': True, 'place_outputs': mount.place_outputs})


@require_GET
def api_mount_serve(request, pk, path):
    """Serve a file from a mounted folder inline (for preview)."""
    user = get_user(request)
    if not path:
        return JsonResponse({'error': 'No file specified'}, status=400)
    # LA résolution d'un chemin de montage (`resolve_mount_path`) : propriété, `..`, sous-chemin
    # absolu, lien hors du dossier — cette vue refaisait la sienne, sans les deux derniers (2026-11-06).
    target, mount = resolve_mount_path(f'mounts/{pk}/{path}', user)
    if target is None:
        return JsonResponse({'error': 'Access denied'}, status=403)

    if not target.exists() or not target.is_file():
        return JsonResponse({'error': 'File not found'}, status=404)

    try:
        mime_type = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
        response = FileResponse(open(target, 'rb'), content_type=mime_type)
        response['Content-Disposition'] = content_disposition_header(False, f"{target.name}")
        return response
    except Exception as e:
        logger.error(f"Error serving mount file {target}: {e}")
        return JsonResponse({'error': str(e)}, status=500)
