"""
WAMA Common - Media Path Utilities

Centralized utilities for generating user-specific media paths across all applications.
Structure: media/{app_name}/{user_id}/{subfolder}/

This ensures:
- User isolation: each user sees only their files
- Consistent structure across all apps
- Easy migration path for existing apps
"""

import contextvars
import logging
import os
import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Union, Optional
from django.conf import settings


def get_app_media_path(app_name: str, user_id: Union[int, str], subfolder: str = 'input') -> Path:
    """
    Get the absolute path for an app's user-specific media folder.

    Args:
        app_name: Application name (e.g., 'anonymizer', 'enhancer')
        user_id: User ID
        subfolder: Subfolder name (e.g., 'input', 'output')

    Returns:
        Path object for: MEDIA_ROOT/{app_name}/{user_id}/{subfolder}/

    Example:
        get_app_media_path('anonymizer', 1, 'input')
        -> Path('/media/anonymizer/1/input/')
    """
    # DÉRIVÉ de `app_media_dir` : la forme absolue et la forme relative ne doivent pas
    # pouvoir diverger. Elles l'ont fait tant qu'elles étaient écrites deux fois.
    return Path(settings.MEDIA_ROOT) / app_media_dir(app_name, user_id, subfolder)


class OutsideMediaRoot(ValueError):
    """Le chemin demandé sort de MEDIA_ROOT (traversée `..`, dossier frère, absolu étranger)."""


def resolve_under_media_root(candidate, *, must_exist: bool = True):
    """Résout un chemin — absolu, ou RELATIF à MEDIA_ROOT — et GARANTIT qu'il y reste.

    Rend ``(abs_path, rel_posix)`` ; lève `OutsideMediaRoot` sinon, `FileNotFoundError` si
    ``must_exist`` et que le fichier manque.

    LA garde de confinement du dépôt (2026-09-05, `MEDIA_STORAGE_TIERING §8.6` D1-D3) —
    posée UNE fois, adoptée par tous les sites qui reçoivent un chemin de l'utilisateur
    (`server_path` d'un import filemanager, `-i` d'un fichier de lot, liste de chemins).
    Avant elle, six sites la réécrivaient chacun à sa façon et **deux étaient faux** :
      - `synthesizer/views.py` faisait ``Path(MEDIA_ROOT) / server_path`` sans `resolve()`
        ni contrôle — un ``../../…`` lisait n'importe quel fichier du serveur (🔴) ;
      - converter, avatarizer et le gabarit généré contrôlaient par
        ``str(abs).startswith(str(root))`` — un dossier FRÈRE (``media_backup/``) passait.
    Le contrôle juste est une FRONTIÈRE DE CHEMIN (`relative_to`), après résolution des
    liens et des ``..`` — c'est ce que `converter.quick_convert` faisait déjà seul.
    """
    root = Path(settings.MEDIA_ROOT).resolve()
    cand = Path(str(candidate))
    abs_path = (cand if cand.is_absolute() else root / cand).resolve()
    try:
        rel = abs_path.relative_to(root)
    except ValueError:
        # UNE exception, et une seule (2026-12-21) : l'entrée POINTÉE d'une card, lien que WAMA a posé et
        # ENREGISTRÉ vers le fichier d'un dossier connecté (`light_inputs.registered_pointer`). Le lien
        # se juge sur son adresse dans `media/` — `rel` reste celle-là, que l'appelant juge (`readable_by`).
        abs_path, rel = _registered_pointer(cand, root, candidate)
    if must_exist and not abs_path.exists():
        raise FileNotFoundError(f"Fichier introuvable : {candidate}")
    return abs_path, rel.as_posix()


def _registered_pointer(cand: Path, root: Path, candidate):
    """`(fichier où mène le lien, adresse du lien sous MEDIA_ROOT)` quand `cand` désigne une entrée
    pointée enregistrée ; lève `OutsideMediaRoot` sinon. L'adresse se juge SANS suivre les liens (`..`
    résolus à la lettre), contre la racine telle qu'elle est écrite et telle qu'elle se résout."""
    for base in (root, Path(os.path.normpath(settings.MEDIA_ROOT))):
        lexical = Path(os.path.normpath(cand if cand.is_absolute() else base / cand))
        try:
            rel = lexical.relative_to(base).as_posix()
        except ValueError:
            continue
        from wama.common.services.light_inputs import is_pointer, registered_pointer
        target = registered_pointer(rel)
        if target is not None:
            return target, Path(rel)
        if not lexical.exists() and is_pointer(rel):
            # le lien manque ou ne mène plus à rien : une entrée absente, que `resolve_media_file` relit
            # depuis le dossier connecté — jamais un chemin « hors de MEDIA_ROOT »
            return lexical, Path(rel)
    raise OutsideMediaRoot(f"Chemin hors de MEDIA_ROOT : {candidate}")


def resolve_media_file(candidate):
    """Le fichier à LIRE pour un chemin de média reçu : `(chemin disque, chemin relatif)`, sous la garde
    de `resolve_under_media_root`. L'entrée d'une card déposée n'est plus que dans le dossier connecté
    de son propriétaire (`light_inputs`, 2026-12-04) : c'est lui qui se lit, `rel` restant l'adresse de
    WAMA — celle sur laquelle l'appelant juge le droit (`readable_by`) AVANT de lire. Lève comme elle."""
    try:
        return resolve_under_media_root(candidate)
    except FileNotFoundError:
        from wama.common.services.light_inputs import read_path
        path, rel = resolve_under_media_root(candidate, must_exist=False)
        found = Path(read_path(rel))
        if not found.is_file():
            raise
        return found, rel


def name_in_use(path: Path) -> bool:
    """Ce nom est-il pris : par un fichier, ou par l'entrée d'une card qui n'est plus que dans un dossier
    connecté (`light_inputs`) ? Un import du même nom lui donnerait un autre contenu."""
    if path.exists() or path.is_symlink():               # un lien rompu occupe aussi son nom
        return True
    from wama.common.services.light_inputs import name_taken
    from wama.common.utils.file_references import relative_to_media
    return name_taken(relative_to_media(path))


def get_app_media_url(app_name: str, user_id: Union[int, str], subfolder: str = 'input') -> str:
    """
    Get the URL path for an app's user-specific media folder.

    Args:
        app_name: Application name (e.g., 'anonymizer', 'enhancer')
        user_id: User ID
        subfolder: Subfolder name (e.g., 'input', 'output')

    ⚠ DÉRIVÉ de `app_media_dir`, comme la forme absolue et la forme relative. Cette fonction
    composait la chaîne à la main jusqu'au 2026-09-12 — donc elle a survécu au portage des 61
    littéraux (elle EST une brique, on ne l'a pas cherchée comme un littéral) et elle serait
    restée seule à pointer vers l'ancien domicile après la bascule : des aperçus morts, sans
    la moindre erreur. *Une brique qui compose ce qu'une autre brique compose déjà est un
    littéral déguisé.*

    Returns:
        URL string: /media/users/{user_id}/{app_name}/{subfolder}/
    """
    return f"{settings.MEDIA_URL}{app_media_dir(app_name, user_id, subfolder)}/"


def ensure_app_media_dirs(app_name: str, user_id: Union[int, str]) -> dict:
    """
    Ensure input and output directories exist for an app/user.

    Args:
        app_name: Application name
        user_id: User ID

    Returns:
        Dict with 'input' and 'output' Path objects
    """
    input_path = get_app_media_path(app_name, user_id, 'input')
    output_path = get_app_media_path(app_name, user_id, 'output')

    input_path.mkdir(parents=True, exist_ok=True)
    output_path.mkdir(parents=True, exist_ok=True)

    return {
        'input': input_path,
        'output': output_path,
    }


def get_unique_filename(folder: Union[str, Path], filename: str) -> str:
    """
    Generate a unique filename in a folder.
    If 'file.mp4' exists, generates 'file_<uuid>.mp4'.

    Args:
        folder: Directory path
        filename: Original filename

    Returns:
        Unique filename (not full path)
    """
    folder = Path(folder)
    base, ext = os.path.splitext(filename)
    candidate = filename
    full_path = folder / candidate

    while name_in_use(full_path):
        candidate = f"{base}_{uuid.uuid4().hex[:8]}{ext}"
        full_path = folder / candidate

    return candidate


def app_media_dir(app_name: str, user_id: Union[int, str], subfolder: str = 'input') -> str:
    """Dossier média d'une app, RELATIF à `MEDIA_ROOT` — la FORME du chemin, en un seul endroit.

    ⚠ L'INTÉRÊT EST QU'ELLE SOIT SEULE. Mesuré le 2026-09-11 : **61 sites** fabriquaient cette
    chaîne à la main (`f'anonymizer/{user_id}/input'`), concentrés sur 4 fichiers — dont une
    table déclarative de 43 entrées dans l'arbre du gestionnaire de fichiers. Tant qu'ils
    existent, DÉPLACER le domicile des fichiers est impossible : chaque littéral oublié devient
    un dossier vide dans l'arbre, une preview morte ou un import qui écrit à l'ancien endroit —
    et rien ne le signale.

    ✅ LA BASCULE EST FAITE — 2026-09-12. Demande de Fabien (2026-09-11) : *« que tous les
    fichiers importés d'un utilisateur, quelle que soit la manière, aillent dans le dossier de
    l'utilisateur »*, condition d'un chiffrement PAR UTILISATEUR (ses octets doivent vivre dans
    UN sous-arbre). Cette fonction est le point de bascule : tout ce qui écrit un chemin média
    en dérive, donc changer cette seule ligne déplace le domicile de TOUTES les apps à la fois.
    Le parc existant a été déplacé par `manage.py migrate_media_to_user_home`.

    ⚠ L'ORDRE DES DEUX GESTES N'EST PAS INDIFFÉRENT, et c'est ce qui a rendu la bascule sûre :
    le portage des 61 sites s'est fait à forme CONSTANTE (la fonction rendait alors la forme
    historique), et le déplacement du parc n'a suivi qu'après. Les mélanger aurait rendu
    indébogable le moindre écart — on n'aurait pas su si un fichier manquait parce qu'un
    littéral avait été oublié ou parce qu'un rename avait échoué.

    ⚠ UNE PREMIÈRE TENTATIVE A ÉCHOUÉ EN VOL le 2026-09-11 (413 lignes / 30 fichiers à
    réparer). Ses deux causes — `max_length=100`, et les fichiers PARTAGÉS par
    `duplicate_instance` — sont désormais traitées DANS la commande de migration, qui porte le
    détail des quatre corrections (pré-vol bloquant, raisonnement par fichier, base écrite
    dans la transaction du rename, unités atomiques indépendantes). Elles ne sont plus décrites
    ici : ce sont des propriétés de la MIGRATION, pas de la forme du chemin.

    ⚠ CE QUI N'A PAS BOUGÉ, et qu'il ne faut pas croire fait : les fichiers ORPHELINS (~290 au
    12/09, aucune ligne de base ne les cite) dorment toujours dans les arbres d'app. Pour le
    chiffrement ils comptent — ce sont des octets d'utilisateur —, mais les déplacer est une
    décision distincte : certains lecteurs les retrouvent par GLOB (anonymizer `_blurred*`) et
    aucun test ne couvre ce chemin-là.

    Returns:
        `"users/{user_id}/{app_name}/{subfolder}"` — sans barre finale, séparateurs POSIX.
    """
    return f"users/{user_id}/{app_name}/{subfolder}"


def get_relative_media_path(app_name: str, user_id: Union[int, str], subfolder: str, filename: str) -> str:
    """
    Get the relative path for storing in Django FileField.

    Args:
        app_name: Application name
        user_id: User ID
        subfolder: Subfolder name ('input' or 'output')
        filename: Filename

    Returns:
        Relative path string: {app_name}/{user_id}/{subfolder}/{filename}
    """
    return f"{app_media_dir(app_name, user_id, subfolder)}/{filename}"


def _free_path(dest_dir: Path, name: str) -> Path:
    """`dest_dir/name`, ou `name_N` au premier nom libre (`name_in_use` : un fichier, un lien, une entrée
    gardée dans un dossier connecté)."""
    dest_path = dest_dir / name
    stem, suffix, counter = dest_path.stem, dest_path.suffix, 1
    while name_in_use(dest_path):
        dest_path = dest_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    return dest_path


#: Les copies faites par le geste en cours (`copies_undone_on_failure`), en chemins relatifs à `MEDIA_ROOT`.
_copies_made = contextvars.ContextVar('copies_made', default=None)


def note_copy(rel: str) -> None:
    made = _copies_made.get()
    if made is not None and rel:
        made.append(rel)


#: Et ses DÉPLACEMENTS, `(d'où, vers où)` en chemins absolus (`move_file`).
_moves_made = contextvars.ContextVar('moves_made', default=None)


def move_file(source, target) -> None:
    """Déplace un fichier de `media/`, son dossier d'arrivée créé — remis à sa place si le geste en cours échoue
    (`copies_undone_on_failure`) : sinon sa card, revenue à son propriétaire, désignerait un fichier parti (2026-12-29)."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.move(source, target)
    made = _moves_made.get()
    if made is not None:
        made.append((source, target))


def _put_back(moves) -> None:
    for source, target in reversed(moves):
        try:
            if not os.path.exists(source):
                os.makedirs(os.path.dirname(source), exist_ok=True)
                shutil.move(target, source)
        except OSError:
            logger.exception('fichier non remis à sa place : %s → %s', target, source)


@contextmanager
def copies_undone_on_failure():
    """La base annule ses lignes quand un geste échoue, pas ses fichiers : ceux qu'il a déplacés (`move_file`) reviennent,
    ceux qu'il a copiés et que plus rien ne désigne partent. À poser AUTOUR de la transaction du geste."""
    made, moves, token, moves_token = [], [], None, None
    try:
        token, moves_token = _copies_made.set(made), _moves_made.set(moves)
        yield
    except Exception:
        _copies_made.reset(token)
        _moves_made.reset(moves_token)
        token = None
        from wama.common.services.sharing import drop_orphan_copies
        _put_back(moves)
        drop_orphan_copies(made)
        raise
    finally:
        if token is not None:
            _copies_made.reset(token)
            _moves_made.reset(moves_token)
            for rel in made:
                note_copy(rel)
            if (outer := _moves_made.get()) is not None:
                outer.extend(moves)


def copy_into_app_input(source_path, app_name: str, user_id, subfolder: str = 'input',
                        allowed_exts=None, *, for_instance=None, field=None,
                        provenance_kind='temp', provenance_ref=None):
    """Copy a source file into an app's media folder with collision-safe naming.

    Centralises the logic duplicated by every ``import_to_<app>()`` helper:
    validate extension, ensure the destination dir, append ``_N`` on name
    collision, copy, and compute the MEDIA_ROOT-relative path.

    Args:
        source_path: Path (or str) of the file to copy.
        app_name:    Target app (e.g. 'reader', 'enhancer').
        user_id:     Owning user id.
        subfolder:   Destination subfolder ('input', 'input/audio', …).
        allowed_exts: Optional iterable of accepted extensions (lowercase,
                      dot-prefixed, e.g. {'.pdf', '.png'}). Raises ValueError
                      if the source extension is not in the set.
        for_instance/field: si donnés, la PROVENANCE est enregistrée ici — au SEUL endroit
                      où la copie se fait. La brique se souvient de ce qu'elle a fait ; aucune
                      app n'écrit la provenance elle-même (cf. `utils/provenance.py`).
        provenance_kind/ref: nature et adresse de la source. `temp` par défaut, parce que
                      c'est d'où vient l'écrasante majorité des imports (`users/<u>/temp/…`,
                      le dossier que le gestionnaire de fichiers alimente).

    Returns:
        (dest_path: Path, relative_path: str)
    """
    import shutil
    from pathlib import Path

    src = Path(source_path)
    ext = src.suffix.lower()
    if allowed_exts is not None and ext not in {e.lower() for e in allowed_exts}:
        raise ValueError(f"Format non supporté : {ext}")

    dest_dir = get_app_media_path(app_name, user_id, subfolder)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = _free_path(dest_dir, src.name)

    shutil.copy2(src, dest_path)
    relative_path = get_relative_media_path(app_name, user_id, subfolder, dest_path.name)
    note_copy(relative_path)

    if for_instance is not None and field:
        # ⚠ L'adresse de la SOURCE, pas celle de la copie : c'est ce qui permet de retrouver
        # « qui référence ce fichier » et « ai-je déjà copié cette source ». Par défaut on
        # rend le chemin relatif à MEDIA_ROOT quand la source y vit — sinon son chemin brut.
        from wama.common.utils.provenance import record_provenance, ref_for
        record_provenance(for_instance, field, kind=provenance_kind,
                          ref=provenance_ref if provenance_ref is not None else ref_for(src),
                          original_name=src.name, source_path=src)

    return dest_path, relative_path


def in_user_home(rel_path, user_id) -> bool:
    """Ce chemin (relatif à `MEDIA_ROOT`) est-il DANS l'arbre de CET utilisateur ?

    La frontière du pointage : `users/<uid>/…` — son dossier temporaire, sa médiathèque, les
    entrées et sorties de ses apps. Tout le reste (montage, cache, arbre d'un AUTRE utilisateur)
    n'y est pas, et se copie. La comparaison de l'identifiant est ce qui interdit à une card de
    pointer les octets d'autrui, condition du chiffrement par utilisateur.

    Jugé sur le chemin NORMALISÉ (`_normalised_rel`) : `users/<moi>/../<autre>/…` commence par
    mon préfixe et désigne l'arbre d'un autre (audit de sécurité du 2026-11-06, prouvé en test —
    `api_import_to_app` copiait alors chez moi le fichier d'autrui)."""
    rel = _normalised_rel(rel_path)
    return rel is not None and rel.startswith(f'users/{user_id}/')


def _normalised_rel(rel_path):
    """Le chemin relatif à `MEDIA_ROOT`, `..` et `.` résolus sans toucher au disque — ou None s'il
    remonte au-dessus de la racine. La forme sur laquelle se juge une frontière par préfixe."""
    import posixpath
    rel = str(rel_path or '').replace('\\', '/').lstrip('/')
    if not rel:
        return ''
    rel = posixpath.normpath(rel)
    return None if rel == '..' or rel.startswith('../') else rel


def reference_or_copy(source_path, app_name: str, user_id, subfolder: str = 'input',
                      allowed_exts=None, *, for_instance=None, field=None,
                      provenance_kind=None, provenance_ref=None, user=None):
    """POINTER le fichier s'il est déjà dans l'arbre de l'utilisateur, le COPIER sinon.

    Décision de Fabien du 2026-09-23 (`MEDIA_STORAGE_TIERING §Cible`, jalon annoncé le 12/09 :
    *« sortir les fichiers médias des apps et ne faire que les POINTER »*). Même contrat de retour
    que `copy_into_app_input` — `(chemin, chemin relatif)` — pour que les importeurs ne changent
    que d'appel : les métadonnées se lisent ensuite sur le fichier POINTÉ, ce qui est le même
    fichier.

    Pourquoi c'était possible sans rien casser (mesuré) : **un `FileField` EST déjà un pointeur**
    — il stocke un chemin relatif à `MEDIA_ROOT`, et l'aperçu commun sert `/media/<ce chemin>`
    (`preview_utils`, via `field.url`). Rien dans la chaîne ne suppose que le fichier vive dans le
    dossier de l'app : la route « importer un fichier déjà sur le serveur » du synthesizer le fait
    depuis des mois.
    ⚠ **Faux pour la tâche de l'anonymizer jusqu'au 2026-10-05** : elle RECONSTRUISAIT l'entrée en
    `anonymizer/input/<nom>` (`get_input_media_path`, REMOVAL_LEDGER R104) — toute card pointée
    échouait, « Input file not found ». Une tâche lit le champ fichier de sa card, jamais un
    dossier ; garde `anonymizer.tests_task…test_a_pointed_card_is_read_where_its_file_is`.

    Ce qui se copie encore, et pourquoi :
      * un dépôt depuis le poste (il n'a pas de source dans WAMA) ;
      * un dossier CONNECTÉ, SOUS le plafond réglable seulement (`_point_connected`) : depuis le
        2026-12-21 (décision de Fabien, `MEDIA_STORAGE_TIERING §8.8.1`), un tel fichier se POINTE
        par un lien enregistré — un jeu de données du monde Data ne se recopie pas en entier ;
      * une URL (matérialisée par `ensure_local_input`) ;
      * l'arbre d'un AUTRE utilisateur (`in_user_home` refuse) ;
      * une app qui lit ses entrées PAR DOSSIER (cam_analyzer, RTMaps) — elle garde son appel à
        `copy_into_app_input`, et le site le dit.
    Ce qui se POINTE en plus de l'arbre de l'utilisateur (2026-09-28) : un asset SYSTÈME actif
    (`is_system_asset_file`) — zone commune en lecture, jamais supprimée par une card ; et
    (2026-09-29, `user` fourni) un asset de médiathèque qu'un autre lui PARTAGE — un lien en
    lecture, que `owns_file` ne tient jamais pour le fichier d'une card (il vit chez son auteur).

    Returns:
        `(path: Path, relative_path: str)` — pointé : le chemin de la SOURCE ; copié : la copie.
    """
    from pathlib import Path

    src = Path(source_path)
    ext = src.suffix.lower()
    if allowed_exts is not None and ext not in {e.lower() for e in allowed_exts}:
        raise ValueError(f"Format non supporté : {ext}")

    rel = None
    try:
        _absolu, rel_candidat = resolve_under_media_root(str(src))
        # Un asset SYSTÈME (zone commune, sans propriétaire, hors du chiffrement par utilisateur)
        # se pointe aussi (2026-09-28) : `owns_file` ne le tient jamais pour le fichier d'une
        # card, aucune suppression de card ne l'atteint donc.
        if in_user_home(rel_candidat, user_id) or is_system_asset_file(rel_candidat) \
                or (user is not None and _is_shared_asset_file(rel_candidat, user)):
            rel = rel_candidat
    except (OutsideMediaRoot, FileNotFoundError):
        rel = None

    if rel is None:
        pointed = _point_connected(src, app_name, user_id, subfolder, for_instance=for_instance,
                                   field=field)
        if pointed is not None:
            return pointed
        return copy_into_app_input(
            src, app_name, user_id, subfolder, allowed_exts,
            for_instance=for_instance, field=field,
            provenance_kind=provenance_kind or 'temp', provenance_ref=provenance_ref)

    if for_instance is not None and field:
        # La provenance d'une entrée POINTÉE se désigne elle-même : « cette entrée EST ce
        # fichier de l'utilisateur ». La nature se dérive du chemin (temp, app, médiathèque) — et un
        # fichier du sas venu d'une adresse transmet cette adresse (`designated_origin`).
        from wama.common.utils.provenance import designated_origin, record_provenance
        # Une nature imposée par l'appelant garde le chemin pour adresse : l'héritage ne vaut que
        # pour l'origine dérivée.
        kind, ref, name = designated_origin(rel) if provenance_kind is None else (provenance_kind, rel, '')
        record_provenance(for_instance, field, kind=kind,
                          ref=provenance_ref if provenance_ref is not None else ref,
                          original_name=name or src.name, source_path=src)
    return src, rel


def _point_connected(src: Path, app_name: str, user_id, subfolder: str, *, for_instance=None,
                     field=None):
    """Le fichier d'un DOSSIER CONNECTÉ de ce compte se POINTE (décision de Fabien du 2026-12-21,
    `MEDIA_STORAGE_TIERING §8.8.1`) : à l'adresse que la copie aurait eue, un lien enregistré vers lui
    (`light_inputs.point`) — sauf sous le plafond réglable (`accounts.limits.MOUNT_COPY_MB`, 0 = tout
    pointer), où il se copie comme avant. Rend `(lien, chemin relatif)`, ou None pour copier."""
    from django.contrib.auth import get_user_model

    from wama.accounts.limits import MOUNT_COPY_MB, effective
    from wama.common.services.light_inputs import point
    from wama.common.services.user_files import mount_address
    ref, mount = mount_address(src, user_id)
    if ref is None:
        return None
    user = get_user_model().objects.filter(pk=user_id).first()
    ceiling = effective(user, MOUNT_COPY_MB) if user is not None else 0
    if ceiling and src.stat().st_size <= ceiling * 1024 * 1024:
        return None
    for _attempt in range(5):
        dest_path = _free_path(get_app_media_path(app_name, user_id, subfolder), src.name)
        try:
            point(src, dest_path, user=user, ref=ref, folder=mount.local_path)
            break
        except FileExistsError:
            continue                                  # le nom vient d'être pris par un dépôt voisin
        except OSError as exc:
            # Aucun lien possible ici (système de fichiers, droits) : la copie, comme avant le pointage.
            logging.getLogger(__name__).warning('[entrée pointée] lien impossible pour %s (%s) : copie',
                                                src, exc)
            return None
    else:
        return None
    relative_path = get_relative_media_path(app_name, user_id, subfolder, dest_path.name)
    if for_instance is not None and field:
        from wama.common.utils.provenance import record_provenance
        record_provenance(for_instance, field, kind='mount', ref=ref, original_name=src.name,
                          source_path=src)
    return dest_path, relative_path


def is_system_asset_file(rel_path) -> bool:
    """Ce chemin est-il le fichier d'un asset SYSTÈME actif de la médiathèque ?

    Zone commune (`SYSTEM_ASSET_ROOT`), gérée par les admins, sans propriétaire : lisible par
    tous, jamais chiffrée par utilisateur. Le préfixe seul ne suffit pas — un fichier déposé là
    sans ligne `SystemAsset` active n'est pas un asset qu'on offre.
    """
    rel = str(rel_path or '').replace('\\', '/').lstrip('/')
    if not rel.startswith(SYSTEM_ASSET_ROOT + '/'):
        return False
    from wama.media_library.models import SystemAsset
    return SystemAsset.objects.filter(file=rel, is_active=True).exists()


def readable_by(rel_path, user) -> bool:
    """Cet utilisateur peut-il DÉSIGNER ce fichier comme entrée d'une card ?

    Son propre arbre (`users/<uid>/…` : temporaire, médiathèque, entrées et sorties de ses
    apps), un asset système actif, ou — depuis le 2026-09-29 — **un asset de médiathèque qu'un
    autre lui PARTAGE** (son labo, un projet, le public). Décision de Fabien : *« les niveaux de
    droits sont déjà gérés ; si l'utilisateur met à disposition de son labo ou en public, il doit
    être partagé par les groupes de personnes concernées »* (`WAMA_COLLABORATION §9`). La règle
    de visibilité est celle qui LISTE (`scoping.listable_by`) : aucune seconde règle, et le compte
    anonyme de service n'en hérite pas. Le chiffrement par utilisateur viendra plus tard ; il
    devra donner aux groupes concernés l'accès aux clés de ce qui leur est partagé.
    Et, depuis le 2026-10-16, **la sortie déclarée d'un élément qu'un autre lui partage** : en
    mode lecture, le destinataire d'une card peut « voir, télécharger, ENVOYER VERS une autre
    app, dupliquer » (`WAMA_COLLABORATION §3bis`). Le menu de la card reçue offrait le geste, le
    résolveur et l'import le refusaient (« Indisponible »). La règle est celle qui la LUI MONTRE
    (`scoping.listable_by`, par `send_to.item_for_output_path(visible=True)`) ; le fichier est
    alors COPIÉ chez lui (`reference_or_copy` ne pointe jamais l'arbre d'un autre).
    Depuis le 2026-11-08 (décisions de Fabien, reste n°2 de l'audit de sécurité), c'est aussi la
    règle qui SERT `/media/` (`common/utils/media_serving.serve_media`), et elle gagne deux cas :
    **un administrateur lit tout** (« oui pour l'admin »), et **l'ENTRÉE d'un élément partagé**
    se lit comme sa sortie (« oui pour les entrées partagées ») — un fichier que la card reçue
    PORTE dans un champ fichier.
    ⚠ Le fichier d'un autre utilisateur qui n'est ni un asset partagé ni un fichier d'un élément
    partagé (temporaire, fichier rangé à la main) reste illisible ici.
    Le chemin est jugé NORMALISÉ (`_normalised_rel`, 2026-11-06) : chaque règle ci-dessous compare
    des préfixes ou des chemins enregistrés, qu'un `..` contournait.
    """
    rel = _normalised_rel(rel_path)
    user_id = getattr(user, 'id', None)
    if not rel:
        return False
    from wama.accounts.middleware import is_visitor
    if not user_id or is_visitor(user):       # les fichiers d'une démonstration, et eux seuls
        return _is_demo_file(rel)
    from wama.accounts.permissions import is_admin_tier
    return (in_user_home(rel, user_id) or is_admin_tier(user) or is_system_asset_file(rel)
            or _is_shared_asset_file(rel, user) or _is_shared_item_file(rel, user)
            or _is_demo_file(rel) or _is_lent_file(rel, user))


def _is_lent_file(rel, user) -> bool:
    """Un fichier que PRÊTE un élément partagé hors des files — l'entrée d'un pipeline reçu pour l'exécuter : *« ce qui est
    commun, c'est l'entrée, le pipeline, la sortie »* (Fabien, 2026-12-30). Le modèle de sa famille le dit (`lends_file`)."""
    from wama.common.services.sharing import instance_models
    return any(model.lends_file(user, rel) for model in instance_models().values() if hasattr(model, 'lends_file'))


def _is_demo_file(rel) -> bool:
    """Un fichier d'une card de démonstration se lit comme elle (`services/demo_replay.py`, 2026-12-27)."""
    from wama.common.services.demo_replay import is_demo_file
    return is_demo_file(rel)


def _is_shared_item_file(rel, user) -> bool:
    """Ce chemin est-il la SORTIE déclarée, ou un fichier PORTÉ (son entrée), d'un élément que
    `user` voit (partagé avec lui) ?"""
    from wama.common.services.send_to import item_for_output_path
    _surface, item = item_for_output_path(user, rel, visible=True, carried=True)
    return item is not None


def _is_shared_asset_file(rel, user) -> bool:
    """Ce chemin est-il le fichier d'un asset de médiathèque VISIBLE par `user` (partagé) ?"""
    from wama.common.utils.scoping import listable_by
    from wama.media_library.models import UserAsset
    return listable_by(UserAsset.objects.filter(file=rel), user).exists()


#: Suffixe du champ POST d'une DÉSIGNATION : le chemin (relatif à `MEDIA_ROOT`) d'un fichier que
#: la card reçoit sans qu'on le lui téléverse — choisi dans la médiathèque, glissé depuis l'arbre.
#: La désignation du champ fichier `X` s'appelle `X__designated` (`file__designated`,
#: `reference_image__designated`…) : UNE règle, sans exception, qui rattache chaque désignation
#: au champ qu'elle remplace — une vue à plusieurs ports (avatarizer : audio ET image) les
#: distingue ainsi. Répété pour plusieurs fichiers ; mêmes champs de volet à côté.
DESIGNATION_SUFFIX = '__designated'


def designation_field(field: str) -> str:
    """Le champ POST qui porte la désignation du champ fichier `field`."""
    return f'{field}{DESIGNATION_SUFFIX}'


#: Le suffixe du champ POST qui demande de GARDER AUSSI au RAG les fichiers d'un port de contexte
#: (« garder aussi dans mon RAG », 2026-12-02) — miroir de `KEEP_RAG_SUFFIX` dans
#: `wama-app-base.js`, comme la désignation.
KEEP_RAG_SUFFIX = '__keep_rag'


def keep_in_rag_field(field: str) -> str:
    """Le champ POST qui demande de garder aussi au RAG les fichiers du port `field`."""
    return f'{field}{KEEP_RAG_SUFFIX}'


class ReceivedInput:
    """UN fichier reçu par une vue d'upload : téléversé, ou DÉSIGNÉ.

    La vue lit `name` (nom d'origine : extension, libellé) et assigne `value` au champ fichier
    de l'élément. `value` est le fichier téléversé, ou le CHEMIN relatif de la désignation —
    assigner une chaîne à un `FileField` enregistre le chemin sans rien écrire : c'est le
    pointage (`reference_or_copy`). `local_path` est un chemin lisible sur le disque pour une
    désignation (extraction d'audio, comptage de pages), `None` pour un téléversement.
    """

    def __init__(self, name, value, *, local_path=None, designation=None):
        self.name = name
        self.value = value
        self.local_path = local_path
        self.designation = designation

    @property
    def designated(self) -> bool:
        return self.designation is not None

    @property
    def size(self):
        if self.designated:
            return Path(self.local_path).stat().st_size
        return getattr(self.value, 'size', None)

    @property
    def content_type(self):
        if self.designated:
            import mimetypes
            return mimetypes.guess_type(self.name)[0] or 'application/octet-stream'
        return getattr(self.value, 'content_type', None)

    def chunks(self, chunk_size=64 * 1024):
        if not self.designated:
            yield from self.value.chunks()
            return
        with open(self.local_path, 'rb') as fh:
            while True:
                block = fh.read(chunk_size)
                if not block:
                    return
                yield block

    @contextmanager
    def readable_path(self):
        """Un chemin LISIBLE sur le disque, le temps du bloc — pour SONDER un fichier reçu avant de
        créer l'élément (2026-09-30 : juger qu'un GLB peut parler avant de l'ajouter à la file).
        Désignation : son `local_path`. Téléversement : le fichier temporaire de Django s'il
        existe, sinon une copie jetable (un petit fichier reste en mémoire), supprimée à la sortie."""
        if self.designated:
            yield self.local_path
            return
        temp = getattr(self.value, 'temporary_file_path', None)
        if callable(temp):
            yield temp()
            return
        import os
        import tempfile
        suffix = Path(self.name or '').suffix
        fd, path = tempfile.mkstemp(suffix=suffix, prefix='wama_received_')
        try:
            with os.fdopen(fd, 'wb') as out:
                for block in self.value.chunks():
                    out.write(block)
            self.value.seek(0)
            yield path
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def assign(self, instance, field):
        """Pose ce fichier dans le champ `field` d'un élément DÉJÀ créé, puis sa provenance.

        Pour les ports écrits APRÈS la création (`element.<port>.save(nom, fichier)`, imager,
        avatarizer…) : un téléversement est enregistré par son `upload_to` comme avant ; une
        désignation POSE le chemin — l'appel `.save(nom, fichier)` la recopierait.
        """
        if self.designated:
            setattr(instance, field, self.value)
            instance.save(update_fields=[field])
        else:
            getattr(instance, field).save(self.name, self.value)
        self.record(instance, field)

    def record(self, instance, field):
        """La PROVENANCE, une fois l'élément créé. Rien pour un téléversement : il n'a pas de
        source dans WAMA (`MEDIA_STORAGE_TIERING §8.6` D21) — et la trace de l'entrée qu'il
        REMPLACE s'oublie (`forget_provenance`), sinon elle désignerait encore l'ancienne source
        (restes du 2026-12-25 : seules les entrées des ports s'oubliaient)."""
        from wama.common.utils.provenance import (designated_origin, forget_provenance,
                                                  record_provenance)
        if not self.designated:
            forget_provenance(instance, field)
            return
        kind, ref, name = designated_origin(self.designation)
        record_provenance(instance, field, kind=kind, ref=ref, original_name=name or self.name,
                          source_path=Path(self.local_path))


class ReceivedInputs(list):
    """Les entrées reçues, plus `refusal` : le motif du premier refus (désignation illisible,
    hors `MEDIA_ROOT`, absente). Une vue qui ne reçoit RIEN le rend tel quel — un refus se dit."""
    refusal = ''


class InputRefused(ValueError):
    """Une désignation refusée : hors `MEDIA_ROOT`, absente, ou illisible pour cet utilisateur."""


def designate(path, user, app_name: str, subfolder: str = 'input') -> ReceivedInput:
    """UN fichier DÉSIGNÉ par son chemin (relatif à `MEDIA_ROOT`, ou absolu dessous), reçu pour
    `app_name` — LA fonction de désignation, partagée par les vues d'upload (`received_inputs`)
    et les outils de l'assistant (`tool_api.add_to_*`, 2026-09-28) : un fichier déposé au sas
    sans intention est POINTÉ par toutes les tâches qu'on lance dessus, quelle que soit la voie.

    Trois gardes : confinement (`resolve_under_media_root`, `..` compris), existence, lisibilité
    pour CET utilisateur (`readable_by`) ; puis `reference_or_copy` décide pointer ou copier.
    Lève `InputRefused` avec un motif lisible.

    Un DOSSIER CONNECTÉ (`mounts/<id>/…`, depuis le 2026-10-11) est résolu par la règle du
    gestionnaire (`user_files.mounted_file` → `resolve_mount_path` : SON montage, `..` refusé),
    puis POINTÉ par `reference_or_copy` (2026-12-21 ; copié sous le plafond réglable) — une card ne
    désigne jamais `mounts/…` (cf. `tests_playback_copy`), mais un lien enregistré à son adresse. La
    désignation
    garde l'adresse du montage : `record()` en tire la provenance `mount`. Avant, seul « Envoyer
    vers » savait le faire ; un glisser depuis l'arbre et l'assistant étaient refusés.
    """
    source, rel = _designated_source(path, user)
    local, value = reference_or_copy(source, app_name, user.id, subfolder, user=user)
    from wama.common.services.live_takes import shown_name
    return ReceivedInput(shown_name(source), value, local_path=str(local), designation=rel)


def _designated_source(path, user):
    """`(fichier source, chemin désigné)` d'une désignation qui passe les gardes de `designate` —
    le dossier connecté par la règle du gestionnaire, tout autre chemin par le confinement,
    l'existence et la lisibilité pour CET utilisateur. Lève `InputRefused`."""
    from wama.common.services.user_files import is_mount_path, mounted_file
    if is_mount_path(path):
        rel = str(path).replace('\\', '/').lstrip('/')
        source = mounted_file(rel, user)
        if source is None:
            raise InputRefused(f"Fichier non accessible : {os.path.basename(rel)}")
        return source, rel
    from wama.common.services.light_inputs import designation
    try:
        abs_path, rel = resolve_media_file(path)
    except (OutsideMediaRoot, FileNotFoundError) as exc:
        raise InputRefused(str(exc)) from exc
    if not readable_by(rel, user):
        raise InputRefused(f"Fichier non accessible : {os.path.basename(rel)}")
    # L'entrée d'une card déposée se désigne par son adresse dans le dossier connecté : c'est d'elle que
    # la nouvelle card est née, et c'est auprès d'elle que ses résultats iront.
    return abs_path, designation(rel, user) or rel


def designated_source(path, user):
    """`(fichier disque, chemin désigné)` d'une désignation qui passe les gardes de `designate`
    (confinement, existence, lisibilité pour CE compte) — sans rien pointer ni copier. Lève
    `InputRefused`.

    Pour le site qui reçoit un CHEMIN et décide lui-même de la suite (lot `-i`, conversion rapide,
    extraction de texte, dépôt d'un audio de l'arbre). Six sites appelaient le confinement seul
    (`resolve_under_media_root`), qui garantit « sous MEDIA_ROOT » et non « lisible par moi » : ils
    lisaient ou copiaient chez l'appelant le fichier de n'importe quel compte (audit de sécurité du
    2026-11-06, prouvé en test sur l'avatarizer)."""
    return _designated_source(path, user)


def check_designation(path, user) -> str:
    """Le chemin désigné, s'il passe les gardes de `designate` — sans rien pointer ni copier.

    Pour qui RETIENT une désignation avant qu'une app la reçoive (2026-10-20 : une card d'entrée
    du Studio désigne ses fichiers à la composition, l'outil de l'app les reçoit au lancement par
    `designate`) : un fichier illisible se refuse tout de suite, par la même règle. Lève
    `InputRefused`."""
    return _designated_source(path, user)[1]


def designated_file(path, user) -> str:
    """Le fichier DISQUE d'une désignation qui passe les gardes de `designate` — sans rien pointer
    ni copier.

    Pour qui LIT le fichier désigné sans le recevoir dans une app (2026-10-22 : le fichier de lot,
    le « Jeu de données » et la Sortie du Studio). Joindre `MEDIA_ROOT` au chemin désigné ne vaut
    que hors d'un dossier CONNECTÉ : un `mounts/<id>/…` passait la garde (`check_designation`)
    puis se lisait à une adresse qui n'existe pas. Lève `InputRefused`."""
    return str(_designated_source(path, user)[0])


def received_inputs(request, user, app_name: str, field: str = 'file',
                    subfolder: str = 'input') -> ReceivedInputs:
    """Ce qu'une vue d'upload reçoit : les fichiers TÉLÉVERSÉS sous `field`, puis les fichiers
    DÉSIGNÉS sous `designation_field(field)` — dans cet ordre.

    Une désignation passe trois gardes avant d'être reçue : le confinement dans `MEDIA_ROOT`
    (`resolve_under_media_root`, traversée `..` comprise), l'existence du fichier, et la
    lisibilité pour CET utilisateur (`readable_by`). Elle est ensuite POINTÉE ou copiée par
    `reference_or_copy` — la même décision que « Envoyer vers », en un seul endroit.
    Ne lève jamais : un refus est rangé dans `refusal`.
    """
    received = ReceivedInputs(ReceivedInput(f.name, f) for f in request.FILES.getlist(field))
    for raw in request.POST.getlist(designation_field(field)):
        try:
            received.append(designate(raw, user, app_name, subfolder))
        except InputRefused as exc:
            received.refusal = received.refusal or str(exc)
    return received


def received_port(request, user, app_name: str, port: str, *legacy: str,
                  subfolder: str = 'input') -> ReceivedInputs:
    """Ce qu'une vue de dépôt reçoit sur le PORT `port` : posté sous l'id du port (le contrat de
    tout geste qui crée un élément — `WamaApp.addToQueue(ports: 'card')`, les vues générées, le
    créateur de l'assistant et du Studio, `tool_api._card_creator`), sinon sous l'un des noms
    HISTORIQUES que la vue lisait avant (`legacy`, dans l'ordre : `file`, `voice_reference`…). Les
    noms historiques sont une liste qui ne doit que baisser : chacun tombe quand le JS de la page
    poste l'id du port. Le premier nom qui reçoit quelque chose — ou qui refuse une désignation —
    l'emporte (un refus se dit, il ne se masque pas sous le nom suivant)."""
    received = received_inputs(request, user, app_name, field=port, subfolder=subfolder)
    for name in legacy:
        if received or received.refusal:
            break
        received = received_inputs(request, user, app_name, field=name, subfolder=subfolder)
    return _on_one_card(request, app_name, port, received)


def _on_one_card(request, app_name: str, port: str, received: ReceivedInputs,
                 domain: str = None) -> ReceivedInputs:
    """« Une seule card » (`gathered_files`, l'interrupteur de la zone de dépôt, 2026-12-28) : PLUSIEURS
    fichiers reçus sur un port de TRAVAIL se réunissent quand l'utilisateur l'a demandé — gardés tels
    quels par une card dont l'entrée en tient plusieurs, réunis en un seul sinon. Lu ici, à la lecture
    commune du dépôt : aucune vue ne le connaît. Un refus se range dans `refusal` et ne laisse RIEN :
    la vue répond comme pour une désignation refusée."""
    if len(received) < 2:
        return received
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.utils.gathered_files import GatherRefused, gather, wants_one_card
    if (INPUT_TYPES.get(port) or {}).get('port', 'travail') != 'travail' or not wants_one_card(request.POST):
        return received
    try:
        return gather(app_name, port, received, domain or '')
    except GatherRefused as refused:
        none = ReceivedInputs()
        none.refusal = str(refused)
        return none


def received_work(request, user, app_name: str, *legacy: str, domain: str = None,
                  subfolder: str = 'input') -> ReceivedInputs:
    """Le fichier de TRAVAIL d'un dépôt : reçu sous l'id de l'un des ports de travail que la card
    DÉCLARE pour ce domaine (`app_registry.studio_node_ports` → `ports_for_domain` — ils viennent
    des MODÈLES de l'app : `work_file`, `work_audio`…, `work` sans catalogue), sinon sous un nom
    historique (`legacy`, `file`). Une vue ne nomme donc jamais l'id d'un port qui dépend du
    catalogue : un modèle qui apporte un port de travail de plus y entre sans une ligne."""
    received, port = ReceivedInputs(), ''
    ports = _work_ports(app_name, domain)
    for name in (*ports, *legacy):
        if received or received.refusal:
            break
        received = received_inputs(request, user, app_name, field=name, subfolder=subfolder)
        port = name if name in ports else (ports or [''])[0]
    return _on_one_card(request, app_name, port, received, domain)


def _work_ports(app_name: str, domain: str = None) -> list:
    """Les ids sous lesquels un dépôt reçoit son fichier de TRAVAIL : les ports de travail que la
    card de `app_name` déclare pour ce domaine (ils viennent des modèles du catalogue), puis les
    jetons de travail du VOCABULAIRE (`app_modes.INPUT_TYPES`, port `travail`, plusieurs fichiers
    — un résultat existant n'en est pas). Le vocabulaire couvre l'écart entre deux lectures du
    catalogue : celle qui a dérivé l'outil d'ajout (à l'import) et celle de la requête."""
    from wama.common.app_registry import ports_for_domain, studio_node_ports
    from wama.common.utils.app_modes import INPUT_TYPES
    ports = ports_for_domain(app_name, domain, (studio_node_ports(app_name) or {}).get('inputs') or [])
    # Les ports de travail qui prennent PLUSIEURS fichiers : un résultat existant (`work_result`, un
    # seul fichier) porte sur l'élément créé, il n'est pas son fichier de travail.
    declared = [p['id'] for p in ports if p.get('group') == 'travail' and p.get('id')
                and p.get('multi', True)]
    vocabulary = [t for t, d in INPUT_TYPES.items()
                  if d.get('port') == 'travail' and d.get('kind') == 'file' and d.get('multi')]
    return list(dict.fromkeys(declared + vocabulary))


def received_content(request, user, app_name: str, *legacy: str, domain: str = None,
                     subfolder: str = 'input') -> ReceivedInputs:
    """Le DOCUMENT versé sur le port de CONTENU texte d'un dépôt (`work_text`, 2026-11-26,
    `INPUT_MODEL_MATCHING §6.13`) : un contenu se saisit OU se verse sous le même port. Versé, il
    est reçu tel quel (l'original, sa forme gardée) ; saisi, il se lit par
    `posted_text(role='travail')` et devient un `.txt` à la création. Même règle que
    `received_work` : les ports de contenu que la card DÉCLARE, puis ceux du vocabulaire, puis les
    noms historiques — une vue ne nomme jamais l'id d'un port."""
    received = ReceivedInputs()
    port = ''
    for name in (*_content_ports(app_name, domain), *legacy):
        if received or received.refusal:
            break
        received = received_inputs(request, user, app_name, field=name, subfolder=subfolder)
        port = name
    return _on_one_card(request, app_name, port, received, domain)


def _content_ports(app_name: str, domain: str = None) -> list:
    """Les ids des ports de CONTENU texte (rôle `travail`, `kind: 'text'`) : ceux que la card de
    `app_name` déclare pour ce domaine, puis ceux du vocabulaire (`app_modes.INPUT_TYPES`)."""
    from wama.common.app_registry import (is_content_token, is_text_port, ports_for_domain,
                                          studio_node_ports)
    from wama.common.utils.app_modes import INPUT_TYPES
    ports = ports_for_domain(app_name, domain, (studio_node_ports(app_name) or {}).get('inputs') or [])
    declared = [p['id'] for p in ports if p.get('id') and p.get('group') == 'travail' and is_text_port(p)]
    vocabulary = [t for t in INPUT_TYPES if is_content_token(t)]
    return list(dict.fromkeys(declared + vocabulary))


def work_posted(request, app_name: str, *legacy: str, domain: str = None) -> bool:
    """Un fichier de travail est-il POSTÉ (téléversé ou désigné) sur l'un des ports de travail de la
    card, ou sous un nom historique — sans rien recevoir (ni pointer ni copier) : pour la vue qui
    décide de la suite d'après ce qu'on lui donne (l'imager : image → image, image → vidéo)."""
    return any(request.FILES.getlist(name) or request.POST.getlist(designation_field(name))
               for name in (*_work_ports(app_name, domain), *legacy))


def posted_text(request, app_name: str, *legacy: str, domain: str = None, role: str = None) -> str:
    """Le TEXTE d'un dépôt (consigne, contenu à dire…) : posté sous l'id de l'un des ports texte que
    la card DÉCLARE pour ce domaine (groupe `prompt`, ou jeton de nature `text` d'`INPUT_TYPES`),
    sinon sous un nom historique (`legacy`, `text_content`). La règle de `received_work` pour un
    port texte : une vue ne nomme jamais l'id d'un port, un jeton texte neuf y entre sans retouche.

    `role` (2026-11-26, `INPUT_MODEL_MATCHING §6.13`) : le RÔLE du texte voulu, lu au champ `port`
    du vocabulaire — `'prompt'` la CONSIGNE, `'travail'` le CONTENU (`work_text`). Une card qui
    porte les deux les lit chacun par son rôle : sans lui, c'est le premier texte posté, quel qu'il
    soit (juste pour une card à un seul port texte). Les noms historiques sont ceux du rôle demandé."""
    from wama.common.app_registry import ports_for_domain, studio_node_ports
    from wama.common.utils.app_modes import INPUT_TYPES

    def of_role(token: str, group: str = None) -> bool:
        return role is None or ((INPUT_TYPES.get(token) or {}).get('port') or group) == role

    ports = ports_for_domain(app_name, domain, (studio_node_ports(app_name) or {}).get('inputs') or [])
    texts = [p['id'] for p in ports if p.get('id') and (
        p.get('group') == 'prompt' or (INPUT_TYPES.get(p['id']) or {}).get('kind') == 'text')
        and of_role(p['id'], p.get('group'))]
    # Puis les jetons texte du VOCABULAIRE (la règle de `_work_ports`).
    texts += [t for t, d in INPUT_TYPES.items() if d.get('kind') == 'text' and of_role(t)]
    texts = list(dict.fromkeys(texts))
    return posted_port(request, *texts, *legacy) if (texts or legacy) else ''


def typed_content(text: str, *, title: str = '', fallback: str = 'text') -> ReceivedInput:
    """Un CONTENU texte SAISI devient un DOCUMENT : le `.txt` que la card range sur son port de
    contenu (`work_text` — décision de Fabien du 2026-11-26, `INPUT_MODEL_MATCHING §6.13` : la
    consigne reste une valeur, le contenu saisi devient un fichier). Rendu comme un fichier REÇU
    (`ReceivedInput`, un téléversement) : il se range, se libère et se recopie par les règles de
    tout fichier d'entrée (`port_fields.store_port_inputs`). Ce qu'on lit est ce qu'on a écrit —
    UTF-8, sans mise en forme à deviner. Son nom : `title`, sinon les cinq premiers mots du texte,
    sinon `fallback`. LA règle, écrite une fois (elle vivait dans `synthesizer/services.py`)."""
    import re

    from django.core.files.base import ContentFile
    text = str(text or '')
    base = (title or ' '.join(text.split()[:5])).strip()
    stem = re.sub(r'[^\w\s-]', '', base)[:50].strip() or fallback
    return ReceivedInput(f'{stem}.txt', ContentFile(text.encode('utf-8'), name=f'{stem}.txt'))


def posted_port(request, port: str, *legacy: str) -> str:
    """Le TEXTE posté sur un port de consigne ou de contenu : sous l'id du port, sinon sous l'un de
    ses noms historiques (`text_content`…) — la règle de `received_port`, pour un port texte.
    Rendu sans les blancs de bord ; '' quand rien n'est posté."""
    for name in (port, *legacy):
        value = request.POST.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ''


class UploadToUserPath:
    """
    Callable class for Django FileField upload_to that generates user-specific paths.
    This class is serializable by Django migrations.

    Usage in models.py:
        file = models.FileField(upload_to=UploadToUserPath('anonymizer', 'input'))
    """

    def __init__(self, app_name: str, subfolder: str = 'input'):
        self.app_name = app_name
        self.subfolder = subfolder

    def __call__(self, instance, filename):
        user_id = instance.user_id if hasattr(instance, 'user_id') else instance.user.id
        # Ensure directory exists
        path = get_app_media_path(self.app_name, user_id, self.subfolder)
        path.mkdir(parents=True, exist_ok=True)
        # Generate unique filename if needed
        unique_name = get_unique_filename(path, filename)
        return get_relative_media_path(self.app_name, user_id, self.subfolder, unique_name)

    def deconstruct(self):
        """Required for Django migrations serialization."""
        return (
            'wama.common.utils.media_paths.UploadToUserPath',
            [self.app_name, self.subfolder],
            {}
        )


#: Racine des assets SYSTÈME de la médiathèque — sans propriétaire, gérés par les admins
#: (`MEDIA_STORAGE_TIERING §8bis`). Rangés par NATURE depuis le 2026-09-22 (décision de Fabien,
#: ligne D18 du §8.6) : ils étaient à plat, 9 avatars et 28 voix mêlés.
SYSTEM_ASSET_ROOT = 'media_library/system'


def system_asset_relpath(asset_type: str, filename: str) -> str:
    """Chemin relatif (sous `MEDIA_ROOT`) d'un asset système : un sous-dossier par NATURE.

    Par NATURE seulement — une voix ne devient pas un avatar, le chemin ne ment donc jamais.
    Jamais par TAXONOMIE (langue, âge, genre vivent dans `attributes`, décision D3) ni par
    VISIBILITÉ (mutable, décision D2) : le chemin ne porte que ce qui ne change pas.
    C'est le SEUL endroit qui compose ce chemin — l'`upload_to` et la commande de rangement
    (`organize_system_assets`) le lisent tous deux ici.
    """
    nature = ''.join(c for c in (asset_type or '').strip().lower() if c.isalnum() or c in '_-')
    return f'{SYSTEM_ASSET_ROOT}/{nature or "other"}/{os.path.basename(filename)}'


class UploadToSystemAssetPath:
    """`upload_to` de `SystemAsset.file` — `media_library/system/<asset_type>/<fichier>`.

    Classe appelable et DÉCONSTRUCTIBLE (sérialisable en migration), sur le patron
    d'`UploadToUserPath` ci-dessus. Les collisions de nom sont laissées au stockage Django,
    comme avant (l'ancien `upload_to` était une chaîne fixe).
    """

    def __call__(self, instance, filename):
        return system_asset_relpath(getattr(instance, 'asset_type', ''), filename)

    def deconstruct(self):
        """Required for Django migrations serialization."""
        return ('wama.common.utils.media_paths.UploadToSystemAssetPath', [], {})


def upload_to_user_input(app_name: str):
    """
    Convenience function to create an UploadToUserPath for input folder.

    Usage in models.py:
        file = models.FileField(upload_to=upload_to_user_input('anonymizer'), max_length=500)

    `max_length=500` toujours (2026-11-03) : le défaut de Django, 100, compte le CHEMIN entier
    (`users/<uid>/<app>/input/` + le nom) — un nom de 91 caractères faisait échouer l'import, et un
    fichier POINTÉ (`reference_or_copy`) ne peut pas être raccourci. Tenu par
    `tests_file_references.FileFieldLengthTest`.
    """
    return UploadToUserPath(app_name, 'input')


def upload_to_user_output(app_name: str):
    """
    Convenience function to create an UploadToUserPath for output folder.

    Usage in models.py:
        output_file = models.FileField(upload_to=upload_to_user_output('anonymizer'), max_length=500)
    """
    return UploadToUserPath(app_name, 'output')


def migrate_file_to_user_path(
    old_path: Union[str, Path],
    app_name: str,
    user_id: Union[int, str],
    subfolder: str = 'input',
    move: bool = True
) -> Optional[str]:
    """
    Migrate a file from old location to new user-specific location.

    Args:
        old_path: Current file path (relative to MEDIA_ROOT or absolute)
        app_name: Application name
        user_id: User ID
        subfolder: Target subfolder ('input' or 'output')
        move: If True, move the file. If False, copy it.

    Returns:
        New relative path for storing in DB, or None if file doesn't exist
    """
    import shutil

    # Handle relative paths
    if not os.path.isabs(old_path):
        old_path = Path(settings.MEDIA_ROOT) / old_path
    else:
        old_path = Path(old_path)

    if not old_path.exists():
        return None

    # Get new path
    new_dir = get_app_media_path(app_name, user_id, subfolder)
    new_dir.mkdir(parents=True, exist_ok=True)

    filename = old_path.name
    unique_name = get_unique_filename(new_dir, filename)
    new_path = new_dir / unique_name

    # Move or copy
    if move:
        shutil.move(str(old_path), str(new_path))
    else:
        shutil.copy2(str(old_path), str(new_path))

    return get_relative_media_path(app_name, user_id, subfolder, unique_name)
