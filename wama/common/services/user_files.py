"""
Retrouver un fichier de l'utilisateur PAR SON NOM, partout où le gestionnaire de fichiers le
montre — dossier temporaire, entrées et sorties de chaque app, dossiers CONNECTÉS (locaux,
réseau, nuage).

POURQUOI UNE BRIQUE (2026-10-11, fil web n° 32). L'assistant ne savait regarder que six dossiers
écrits à la main (`tool_api._FOLDER_MAP`, retiré le 2026-11-16 : `list_folder` lit un dossier de
l'arbre, `locations` les nomme), sans recherche par nom ni dossier connecté ; la
recherche du gestionnaire (`filemanager.views.api_search`) tenait sa propre liste de 25 dossiers,
écrite à la main elle aussi, sans les dossiers connectés. Deux listes du même ensemble, aucune
juste : *« deux listes du même ensemble finissent par en décrire deux »* (`_app_folders_config`).
Cette route n'avait plus d'appelant (la page filtre son arbre dans le navigateur) : retirée le
2026-12-16 (`REMOVAL_LEDGER R306`) — cette brique est la seule recherche par nom. Le volet la lit
depuis le 2026-12-25 (`filemanager:api_search`) : l'arbre du navigateur ne portait que les dossiers
déjà ouverts, et y chercher ne voyait pas les autres.

LE PÉRIMÈTRE N'EST PAS DÉCLARÉ ICI : il est LU là où l'arbre du gestionnaire le lit —
`_app_folders_config` (dossiers d'app dérivés du registre d'apps), le dossier temporaire, et les
`MountedFolder` de l'utilisateur résolus par `resolve_mount_path`. Ce que l'utilisateur voit dans
l'arbre est exactement ce qu'on cherche ; une app ajoutée y entre toute seule. La MÉDIATHÈQUE est dans
l'arbre depuis le 2026-12-28, rangée par nature et non par dossier : la recherche la lit en base
(`_library_matches`, le nom donné ou celui du fichier) ; `list_media_assets` la parcourt en entier.

BORNÉE, parce qu'un dossier connecté peut être un nuage lent ou un partage énorme : un budget de
temps et d'entrées par racine. Une racine non parcourue jusqu'au bout est DITE (`complete: False`)
— une recherche tronquée en silence ferait conclure à une absence.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from wama.common.utils.text_fold import fold

logger = logging.getLogger(__name__)

#: Secondes accordées à UNE racine locale (sous `MEDIA_ROOT`), puis à UN dossier connecté —
#: un nuage monté par rclone répond plus lentement qu'un disque.
LOCAL_BUDGET_S = 3.0
MOUNT_BUDGET_S = 5.0
#: Entrées (fichiers et dossiers) visitées au plus par racine.
MAX_ENTRIES_PER_ROOT = 20000
#: Préfixe des chemins VIRTUELS d'un dossier connecté (`mounts/<id>/…`), celui du gestionnaire.
MOUNT_PREFIX = 'mounts/'
#: Secondes pendant lesquelles un dossier distant qui ne se remonte pas n'est pas redemandé : une
#: page, un lot, une boucle de l'assistant résolvent le même dossier plusieurs fois.
REMOUNT_PAUSE = 60
#: Ce que dit la lecture d'un dossier connecté qui ne répond pas — jamais « vide ».
OFFLINE = 'Dossier connecté non accessible (hors ligne ?)'
#: Le nom court du dossier TEMPORAIRE, première racine de l'arbre (`search_roots`) : là où
#: arrivent les dépôts, et le dossier que `list_folder` lit quand on ne lui en nomme pas d'autre.
TEMP_FOLDER = 'temp'


def is_mount_path(path) -> bool:
    """Ce chemin désigne-t-il un dossier CONNECTÉ (`mounts/<id>/…`) ?"""
    return str(path or '').replace('\\', '/').lstrip('/').startswith(MOUNT_PREFIX)


def _mount_root(relative, target) -> Path:
    """La racine du dossier connecté d'une adresse `mounts/<id>/<sous-chemin>` déjà résolue en
    `target` (`resolve_mount_path` : `base / sous-chemin`, `..` refusé) — remontée sans seconde
    résolution."""
    parts = relative.split('/', 2)
    sub = parts[2].replace('\\', '/') if len(parts) == 3 else ''
    root = Path(target)
    for _part in (PurePosixPath(sub).parts if sub else ()):
        root = root.parent
    return root


def mount_alive(mount, root) -> bool:
    """Le dossier connecté `mount` (sa racine `root`) RÉPOND-il ? Distant : monté
    (`remote_mounts.is_mounted` — un point de montage persiste, vide, quand le montage tombe) ;
    local : sa racine est un dossier, et le point que le système DÉCLARE pour elle
    (`remote_mounts.declared_point`, un partage CIFS monté par `/etc/fstab`) est monté — la même
    règle, pour un partage tombé enregistré en local (2026-12-25)."""
    from wama.filemanager.remote_mounts import declared_point, is_mounted
    if mount.remote_config:
        return is_mounted(root)
    try:
        if not os.path.isdir(str(root)):
            return False
        point = declared_point(root)
        return point is None or os.path.ismount(point)
    except OSError:                          # point de montage décroché
        return False


def live_mount_path(path, user, remount=True):
    """`(chemin disque, montage)` d'un chemin `mounts/<id>/…` de CET utilisateur — `(None, None)`
    hors de ses montages. La résolution est celle du gestionnaire (`resolve_mount_path` : le montage
    doit appartenir à l'utilisateur, `..` refusé). Un dossier DISTANT tombé (WSL redémarré) se
    remonte d'abord, son secret étant gardé : UNE règle pour l'arbre de la page, les outils de
    l'assistant et le placement des sorties (2026-12-16 — elle vivait dans la vue de l'arbre seule,
    et l'assistant lisait un dossier tombé comme un dossier VIDE). « Tombé » se juge par
    `mount_alive` : un point de montage vide n'est pas vivant (2026-12-25).
    Un dossier connecté qui ne répond pas — distant que le remontage n'a pas ramené, partage local
    décroché — rend `(None, montage)` : NON ACCESSIBLE, jamais un dossier vide (2026-12-25 ; il
    rendait le point vide, que l'arbre et l'assistant lisaient vide). `(None, None)` reste « hors
    de ses montages ». Un remontage qui échoue ne se retente pas avant `REMOUNT_PAUSE`.
    `remount=False` (une lecture qui ne doit pas attendre un remontage, « Mon RAG ») : rien ne se
    remonte."""
    from wama.filemanager.views import resolve_mount_path
    relative = str(path).replace('\\', '/').lstrip('/')
    target, mount = resolve_mount_path(relative, user)
    if target is None or mount is None:
        return target, mount
    if mount_alive(mount, _mount_root(relative, target)):
        return target, mount
    if remount and mount.remote_config:
        from django.core.cache import cache

        from wama.filemanager.remote_mounts import ensure_mounted
        pause = f'user_files:remount:{mount.pk}'
        if not cache.get(pause):
            if ensure_mounted(mount):         # sa propre règle de « vivant » (`is_mounted`)
                return resolve_mount_path(relative, user)
            cache.set(pause, 1, REMOUNT_PAUSE)
    return None, mount


def mounted_file(path, user):
    """Le chemin DISQUE d'un fichier `mounts/<id>/…` de CET utilisateur, ou None.

    La résolution est `live_mount_path` (celle du gestionnaire, un distant tombé remonté) — aucune
    seconde règle. None aussi si le fichier n'existe pas."""
    target, _mount = live_mount_path(path, user)
    if target is None:
        return None
    try:
        return target if target.is_file() else None
    except OSError:                      # montage décroché, nuage injoignable
        return None


def mount_address(path, user_id):
    """`(adresse mounts/<id>/…, dossier connecté)` du fichier disque `path` quand il vit dans un dossier
    connecté de CE compte, hors de `MEDIA_ROOT` ; `(None, None)` sinon. L'inverse de `mounted_file` : un
    importeur du gestionnaire ne reçoit que le chemin disque (2026-12-21, entrée POINTÉE)."""
    from django.conf import settings

    from wama.filemanager.models import MountedFolder
    from wama.filemanager.views import _resolve_path          # la conversion de la route (UNC, lecteur)
    try:
        resolved = Path(path).resolve()
        if Path(settings.MEDIA_ROOT).resolve() in resolved.parents:
            return None, None
        for mount in MountedFolder.objects.filter(user_id=user_id).order_by('-pk'):
            root = Path(_resolve_path(mount.local_path)).resolve()
            if root in resolved.parents:
                return f'{MOUNT_PREFIX}{mount.pk}/{resolved.relative_to(root).as_posix()}', mount
    except (OSError, ValueError):
        pass
    return None, None


def _collect_app_leaves(nodes, parents, roots):
    """Les dossiers-FEUILLES de la déclaration de l'arbre (ceux qui portent un `path`), avec le
    chemin de libellés qui y mène — « Anonymizer › Entrées » —, dans l'ordre de l'arbre."""
    for node in nodes:
        trail = [*parents, node.get('text') or '']
        if node.get('path'):
            roots.append({'path': node['path'], 'location': ' › '.join(trail), 'mount': False})
        children = node.get('children')
        if isinstance(children, list):
            _collect_app_leaves(children, trail, roots)


def search_roots(user, *, remount: bool = False) -> list:
    """Les racines de recherche de cet utilisateur, dans l'ordre de l'arbre du gestionnaire :
    `[{'path', 'location', 'abs', 'mount'}]` — `path` est le chemin par lequel le gestionnaire et
    les outils le désignent (relatif à `MEDIA_ROOT`, ou `mounts/<id>`). `remount` : un dossier
    distant tombé se remonte d'abord (`live_mount_path`) — pour la recherche, qui les parcourt
    tous ; nommer les dossiers n'en remonte aucun."""
    from django.conf import settings

    from wama.filemanager.models import MountedFolder
    from wama.filemanager.views import _app_folders_config, resolve_mount_path

    roots = [{'path': f'users/{user.id}/temp', 'location': 'Temporaires', 'mount': False}]
    _collect_app_leaves(_app_folders_config(user.id, user), [], roots)
    media_root = Path(settings.MEDIA_ROOT)
    for root in roots:
        root['abs'] = media_root / root['path']

    for mount in MountedFolder.objects.filter(user=user).order_by('name'):
        virtual = f'{MOUNT_PREFIX}{mount.id}'
        target, owned = (live_mount_path if remount else resolve_mount_path)(virtual, user)
        if target is not None or owned is not None:
            # Non accessible : nommé, et dit tel quel par le parcours (`_walk_root`), jamais vide.
            roots.append({'path': virtual, 'location': mount.name,
                          'abs': Path(target) if target is not None else None, 'mount': True})
    return roots


def _walk_root(root, answers, found, budget_s):
    """Parcourt UNE racine, ajoute les fichiers dont le nom répond (`answers`) ; rend
    `(complete, error)`. Les dossiers cachés (`.git`, `.cache`…) ne sont pas descendus."""
    started = time.monotonic()
    visited = 0
    base = root['abs']
    if base is None:                     # dossier connecté qui ne répond pas (`live_mount_path`)
        return False, OFFLINE
    try:
        if not base.is_dir():
            return True, ''
        for current, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith('.')]
            for name in files:
                visited += 1
                if answers(name):
                    full = Path(current) / name
                    relative = full.relative_to(base).as_posix()
                    try:
                        stat = full.stat()
                    except OSError:
                        continue
                    found.append({
                        'name': name,
                        'path': f"{root['path']}/{relative}",
                        'location': root['location'],
                        'connected': root['mount'],
                        'size_mb': round(stat.st_size / 1_048_576, 2),
                        'modified': datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
                                            .isoformat(timespec='seconds'),
                    })
            visited += len(dirs)
            if visited >= MAX_ENTRIES_PER_ROOT or time.monotonic() - started > budget_s:
                return False, ''
    except OSError as e:                 # montage décroché, droits refusés
        logger.warning('[user_files] racine %s illisible : %s', root['path'], e)
        return False, str(e)
    return True, ''


def locations(user) -> list:
    """Les dossiers de l'arbre de cet utilisateur, tels qu'on les DÉSIGNE :
    `[{'path', 'location', 'connected'}]`, dans l'ordre de l'arbre."""
    return [{'path': r['path'], 'location': r['location'], 'connected': r['mount']}
            for r in search_roots(user)]


def folder_root(user, folder: str):
    """Le dossier `folder` de l'arbre de `user`, sous la forme d'une racine de parcours
    (`{'path', 'location', 'abs', 'mount'}`), ou None : une racine de `search_roots` ou l'un de ses
    sous-dossiers, jamais un chemin hors de l'arbre (`..` refusé ; un dossier connecté se résout
    par la règle du gestionnaire, un distant tombé remonté : `live_mount_path`)."""
    folder = str(folder or '').replace('\\', '/').strip('/')
    if not folder or '..' in folder.split('/'):
        return None
    roots = search_roots(user)
    if folder == TEMP_FOLDER:
        folder = roots[0]['path']
    for root in roots:
        if folder != root['path'] and not folder.startswith(root['path'] + '/'):
            continue
        if root['mount']:
            target, owned = live_mount_path(folder, user)
            if target is None and owned is None:
                return None
            base = Path(target) if target is not None else None     # non accessible : dit, pas vide
        else:
            base = root['abs'] / folder[len(root['path']):].lstrip('/')
        return {'path': folder, 'location': root['location'], 'abs': base, 'mount': root['mount']}
    return None


def list_folder(user, folder: str, *, limit: int = 200) -> dict:
    """Les fichiers d'UN dossier de l'arbre (sous-dossiers compris), les plus récents d'abord :
    `{'files': [...], 'count', 'folder', 'location', 'complete', 'unreadable'?}`, chaque fichier sous
    la forme de `find_user_files`. Même parcours BORNÉ que la recherche : `complete: False` dit
    qu'un dossier trop grand ou injoignable n'a pas été lu jusqu'au bout. Un dossier hors de
    l'arbre rend `{'error', 'locations'}` — les dossiers qu'on peut nommer."""
    root = folder_root(user, folder)
    if root is None:
        return {'error': f"Dossier inconnu ou hors de votre espace : {folder!r}.",
                'locations': locations(user)}
    found = []
    complete, error = _walk_root(root, lambda name: True, found,
                                 MOUNT_BUDGET_S if root['mount'] else LOCAL_BUDGET_S)
    found.sort(key=lambda f: f['modified'], reverse=True)
    try:
        limit = max(1, min(int(limit or 200), 500))
    except (TypeError, ValueError):
        limit = 200
    return {'files': found[:limit], 'count': len(found), 'folder': root['path'],
            'location': root['location'], 'complete': complete,
            **({'unreadable': error} if error else {})}


def _library_matches(user, answers) -> list:
    """Les fichiers de la médiathèque de `user` dont le nom répond (`answers`), sous la forme de `_walk_root` ;
    `holder` : la branche de l'arbre qui les range (`library/<nature>`), que leur chemin ne dit pas."""
    from wama.filemanager.views import LIBRARY_PREFIX
    from wama.media_library.models import UserAsset
    from wama.media_library.natures import ASSET_NATURES
    found = []
    for asset in UserAsset.objects.filter(user=user).exclude(file='').only(
            'name', 'file', 'asset_type', 'file_size', 'updated_at'):
        if answers(f'{asset.name} {PurePosixPath(asset.file.name).name}'):
            nature = ASSET_NATURES.get(asset.asset_type)
            found.append({'name': asset.name, 'path': asset.file.name, 'connected': False,
                          'location': f'Médiathèque › {nature.label if nature else asset.asset_type}',
                          'holder': f'{LIBRARY_PREFIX}{asset.asset_type}',
                          'size_mb': round((asset.file_size or 0) / 1_048_576, 2),
                          'modified': asset.updated_at.astimezone(timezone.utc).isoformat(timespec='seconds')})
    return found


def find_user_files(user, query: str, *, limit: int = 20, also=()) -> dict:
    """Les fichiers de `user` dont le NOM répond à `query` (la règle du moteur commun,
    `search_terms.matches` ; `also` : ses traductions), dans toutes les racines de `search_roots` et dans la médiathèque.

    Rend `{'results': [...], 'count', 'roots_searched', 'incomplete': [{'location', 'error'?}]}`
    — le nom exact d'abord, puis le plus récent. `incomplete` nomme les racines qui n'ont pas pu
    être parcourues jusqu'au bout (budget, montage injoignable) : l'absence n'y est pas prouvée.
    `path` est directement désignable : `designate` et les outils de l'assistant l'acceptent tel
    quel, dossier connecté compris (copié à l'entrée).
    """
    if not (query or '').strip():
        return {'error': 'query vide', 'results': [], 'count': 0}
    from ..utils.search_terms import matches

    def answers(name):
        return matches(name, query, also)
    found, incomplete = [], []
    roots = search_roots(user, remount=True)
    for root in roots:
        complete, error = _walk_root(root, answers, found,
                                     MOUNT_BUDGET_S if root['mount'] else LOCAL_BUDGET_S)
        if not complete:
            incomplete.append({'location': root['location'], **({'error': error} if error else {})})
    library = _library_matches(user, answers)
    # Un asset qui POINTE la sortie d'une app : une ligne, celle de l'app, qui dit aussi sa branche de médiathèque.
    kept = {file['path']: file for file in library}
    for file in found:
        if file['path'] in kept:
            file['holder'] = kept.pop(file['path'])['holder']
    found += kept.values()

    wanted = fold(' '.join((query or '').split()))
    found.sort(key=lambda f: f['modified'], reverse=True)
    found.sort(key=lambda f: fold(f['name']) != wanted)        # tri stable : l'exact devant
    try:
        limit = max(1, min(int(limit or 20), 100))
    except (TypeError, ValueError):
        limit = 20
    return {'results': found[:limit], 'count': len(found), 'roots_searched': len(roots),
            'incomplete': incomplete}
