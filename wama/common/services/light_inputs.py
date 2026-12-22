"""Une card déposée ne garde pas de seconde copie de son ENTRÉE (2026-12-04, décision de Fabien).

Une card née d'un fichier de dossier CONNECTÉ travaille sur une copie (un traitement ne lit pas un disque
réseau). Ses résultats une fois déposés à côté de la source (`output_placement`), cette copie double un
fichier que l'utilisateur a déjà : elle s'efface. La card garde son champ fichier tel quel ; ce que WAMA
lit à cette adresse devient le fichier du dossier connecté, et une relance le recopie au même endroit.

CE QUI EST GARANTI
  * le fichier de l'utilisateur n'est JAMAIS écrit, déplacé ni effacé : on ne fait que le lire ;
  * la copie ne s'efface que si la source est là et IDENTIQUE, octet pour octet (taille et empreinte
    lues sur les deux fichiers au moment du geste), les résultats déposés sans erreur, l'option du
    dossier posée ;
  * la copie reste si une autre card la désigne (une card dupliquée, une coupe), si un traitement de la
    famille de la card est en cours, si elle n'est pas chez l'app (un fichier pointé) ;
  * la source se relit avant de servir : déplacée ou modifiée depuis, elle n'est pas montrée à la place
    de l'entrée d'hier — l'aperçu et la relance le DISENT.

L'ÉTAT vit en table (`LightenedInput`, une ligne par copie effacée, tant qu'elle l'est), écrit AVANT
d'effacer et retrouvé par le chemin : une card copiée ou dérivée, qui désigne le même, se lit donc de même.
Le nom reste pris (`name_taken`) : un import du même nom ne reçoit pas l'adresse d'une entrée allégée —
le stockage des fichiers le demande aussi (`media_storage.MediaStorage`).

L'ENTRÉE POINTÉE (2026-12-21, décision de Fabien : « dans le cas des dossiers connectés hors partage,
pointage par défaut ; copie locale temporaire sur demande explicite, ou un plafond réglable qui fait le
choix » — `MEDIA_STORAGE_TIERING §8.8.1`). Le fichier d'un dossier connecté n'est plus copié à l'import :
à l'adresse de la card, WAMA pose un LIEN SYMBOLIQUE vers lui (`point`), et la même ligne
`LightenedInput` le décrit. Tout lecteur — un traitement qui lit `item.<champ>.path`, l'aperçu, `/media/`
— suit le lien et lit le fichier de l'utilisateur EN PLACE, sans un octet copié ; retirer la card
n'efface que le lien. Ce que le lien demande, et qui est tenu ici ou à côté :
  * la frontière de `media/` : un lien qui en sort n'est accepté que s'il est ENREGISTRÉ (une ligne) et
    qu'il mène dans le dossier de sa ligne (`registered_pointer`, lu par
    `media_paths.resolve_under_media_root`) — aucun autre lien sortant n'ouvre quoi que ce soit ;
  * la sauvegarde des médias ne suit pas un lien qui sort de `media/` (`mirror_sync`) ;
  * un lien rompu (dossier déconnecté, fichier déplacé) se lit comme une entrée allégée : la même phrase,
    et une relance le RELIE au fichier retrouvé (`restore`) ; un transfert le MATÉRIALISE (le nouveau
    propriétaire n'a pas ce dossier) ;
  * le fichier de l'utilisateur suit sa vie : aucune empreinte n'est gardée pour juger d'un changement ;
  * retirer, purger ou remplacer la card n'ôte que le LIEN (`drop_pointer`), jamais le fichier ; un geste
    qui DÉPLACE un fichier désigné (la médiathèque) le refuse.
Le plafond (`accounts.limits.MOUNT_COPY_MB`, page « Seuils et limites ») : un fichier qui ne le dépasse
pas est COPIÉ comme avant (puis allégé après dépôt) ; 0, la valeur par défaut, pointe tout.
⚠ Ce qui reste à la charge des traitements : lire leur entrée, jamais l'ÉCRIRE en place — un lien se suit
aussi en écriture. Mesuré le 2026-12-21 : aucune écriture sur le chemin d'un champ fichier dans `wama/`,
`wama_lab/`, `wama_data/` (motifs `open(…path, 'w…')`, `imwrite`, `.save(…path)`).
"""
from __future__ import annotations

import logging
import os
import shutil
import uuid
from pathlib import Path

logger = logging.getLogger(__name__)

#: Secondes pendant lesquelles un dossier distant qui ne se remonte pas n'est pas redemandé : une page
#: ouvre plusieurs fois la même entrée.
REMOUNT_PAUSE = 60


class InputUnreachable(RuntimeError):
    """L'entrée d'une card allégée ne peut pas être relue ; le message est pour l'utilisateur."""


def _local(rel: str) -> Path:
    from django.conf import settings
    return Path(settings.MEDIA_ROOT) / rel


def _normal(rel) -> str:
    return str(rel or '').replace('\\', '/').lstrip('/')


def _entry(rel: str):
    """La ligne `LightenedInput` de ce chemin, ou None. Ne lève jamais."""
    from wama.common.utils.file_references import _tolerated
    rel = _normal(rel)

    def read():
        from wama.common.models import LightenedInput
        return LightenedInput.objects.select_related('user').filter(path=rel).first()
    return _tolerated(read) if rel else None


def point(source, dest: Path, *, user, ref: str, folder: str) -> None:
    """Pose à `dest` (sous MEDIA_ROOT, nom libre choisi par l'appelant) le LIEN vers `source`, fichier du
    dossier connecté `folder` de `user` désigné par `ref` (`mounts/<id>/…`), et l'enregistre.

    Le LIEN d'abord, la ligne ensuite (revérification du 2026-12-22) : `os.symlink` ne pose rien sur un
    nom déjà pris — deux dépôts du même nom au même instant ne s'écrasent pas, et aucune ligne n'est
    retirée qu'on n'a pas écrite. Lève `FileExistsError` quand le nom vient d'être pris (l'appelant en
    choisit un autre), `OSError` quand aucun lien ne peut être posé. Entre les deux gestes, le lien
    sans sa ligne n'ouvre rien (`registered_pointer`) : un instant, pas une fuite."""
    from wama.common.models import LightenedInput
    source = Path(source).resolve()
    stat = os.stat(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(source, dest)
    rel = _relative(dest)
    try:
        LightenedInput.objects.update_or_create(path=rel, defaults={
            'user': user, 'ref': _normal(ref), 'folder': str(folder), 'size': stat.st_size, 'sha256': '',
            'written_at': int(stat.st_mtime), 'pointed': True})
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def _relative(path: Path) -> str:
    from django.conf import settings
    return Path(os.path.normpath(path)).relative_to(Path(os.path.normpath(settings.MEDIA_ROOT))).as_posix()


def _pointed(rel: str):
    """La ligne d'une entrée POINTÉE, ou None."""
    row = _entry(rel)
    return row if row is not None and row.pointed else None


def registered_pointer(rel: str):
    """Le fichier où mène le lien de `rel`, s'il est un lien que WAMA a posé et qui mène TOUJOURS dans le
    dossier connecté de sa ligne, ce dossier encore connecté par son propriétaire ; sinon None — un lien
    qui sort de `media/` sans tout cela n'ouvre rien (`media_paths.resolve_under_media_root`)."""
    from wama.filemanager.models import MountedFolder
    link = _local(_normal(rel))
    if not link.is_symlink():
        return None
    row = _pointed(rel)
    if row is None or not MountedFolder.objects.filter(user=row.user, local_path=row.folder).exists():
        return None
    target = Path(os.readlink(link))
    if not target.is_absolute():
        return None
    from wama.filemanager.views import _resolve_path          # la conversion de la route (UNC, lecteur)
    resolved, folder = target.resolve(), Path(_resolve_path(row.folder)).resolve()
    return resolved if folder in resolved.parents else None


def is_pointer(rel: str) -> bool:
    """`rel` est-il une entrée POINTÉE (un lien enregistré) — vivant ou rompu ?"""
    return _pointed(rel) is not None


def drop_pointer(rel: str) -> bool:
    """Plus aucune card ne désigne cette entrée pointée : le LIEN part (jamais le fichier où il mène) avec
    sa ligne. Rend True si c'en était une. Ne lève jamais."""
    try:
        if not is_linked(rel):
            return False                     # un lien qui manque : la ligne s'oublie avec l'absent
        _local(_normal(rel)).unlink()
        forget(rel)
        return True
    except Exception as exc:  # pragma: no cover
        logger.warning('[entrée pointée] %s non retirée : %s', rel, exc)
        return False


def materialize(card) -> list:
    """COPIE dans WAMA, à leur adresse, les entrées POINTÉES de `card` — un transfert (le nouveau
    propriétaire n'a pas ce dossier), la copie demandée par l'utilisateur. Lève `InputUnreachable` quand un
    fichier ne se lit pas. Rend les chemins copiés."""
    done = []
    for rel in _files(card):
        if not is_pointer(rel):
            continue
        source, reason = _source(rel)
        if source is None:
            raise InputUnreachable(reason or f"« {os.path.basename(rel)} » ne se lit pas.")
        link = _local(rel)
        partial = link.with_name(f'.{uuid.uuid4().hex}.wama')
        try:
            shutil.copy2(source, partial)
            os.replace(partial, link)                # le lien est remplacé par le fichier, d'un geste
            forget(rel)
        except OSError as exc:
            raise InputUnreachable(f"« {link.name} » n'a pas pu être copié depuis le dossier connecté : "
                                   f"{exc.strerror or exc}") from exc
        finally:
            partial.unlink(missing_ok=True)
        done.append(rel)
    return done


def bring_into_wama(card) -> list:
    """Ce que `card` ne lit que dans un dossier connecté revient DANS WAMA : l'entrée allégée est recopiée
    (`restore`), l'entrée pointée devient une copie (`materialize`). Le geste d'un transfert, et la copie
    que l'utilisateur demande en partageant (`sharing.copy_connected_inputs`, 2026-12-22). Lève
    `InputUnreachable` quand un fichier ne se lit pas ; rend les chemins revenus, chacun UNE fois — une
    entrée pointée dont le lien manquait est reliée par `restore` puis copiée par `materialize`, et le
    compte « N fichiers copiés » la comptait deux fois (revérification du 2026-12-22)."""
    return list(dict.fromkeys(restore(card) + materialize(card)))


def held_in_folder(cards) -> dict:
    """Les entrées que ces cards ne lisent que dans un dossier connecté — allégées ou pointées : leur
    nombre et leur poids (la taille relevée au dépôt), ce que la modale de partage propose de copier."""
    rels = {rel for card in cards for rel in _files(card) if _folder_only(rel)}
    from wama.common.models import LightenedInput
    size = sum(LightenedInput.objects.filter(path__in=rels).values_list('size', flat=True)) if rels else 0
    return {'count': len(rels), 'bytes': size}


def name_taken(rel: str) -> bool:
    """Ce chemin (relatif à MEDIA_ROOT) est-il celui d'une entrée allégée ? Il n'est pas libre, même si
    le disque ne le porte plus."""
    return _entry(rel) is not None


def in_folder_only(rel: str) -> bool:
    """Une card désigne-t-elle encore cette entrée allégée ? Ses fichiers dérivés (copie de lecture, onde)
    valent toujours : leur original est dans le dossier connecté."""
    from wama.common.utils.file_references import is_referenced_elsewhere
    return not _local(rel).exists() and name_taken(rel) and is_referenced_elsewhere(rel)


def lightened_paths(folder: str = '') -> set:
    """Les entrées qui ne sont que dans un dossier connecté (sous `folder` s'il est dit) — pour l'audit des
    médias, la restauration et le vidage d'un dossier : leur absence du disque n'est pas une perte."""
    from wama.common.models import LightenedInput
    rows = LightenedInput.objects.all()
    if folder:
        rows = rows.filter(path__startswith=_normal(folder).rstrip('/') + '/')
    return set(rows.values_list('path', flat=True))


def follow(old: str, new: str, *, folder: bool = False) -> None:
    """Le dossier (ou le nom) a changé dans WAMA : l'adresse suit, avec celle des cards
    (`file_references.repoint`)."""
    from wama.common.models import LightenedInput
    rows = (LightenedInput.objects.filter(path__startswith=old + '/') if folder
            else LightenedInput.objects.filter(path=old))
    for row in rows:
        LightenedInput.objects.filter(pk=row.pk).update(path=new + row.path[len(old):])


def forget(rel: str) -> None:
    """Plus aucune card ne désigne cette entrée : son adresse redevient libre."""
    from wama.common.models import LightenedInput
    LightenedInput.objects.filter(path=_normal(rel)).delete()


def only_in_folder(card) -> bool:
    """La card a-t-elle une entrée que WAMA ne garde pas — allégée, ou pointée ?"""
    return any(_folder_only(rel) for rel in _files(card))


def _folder_only(rel: str) -> bool:
    """`rel` n'est que dans un dossier connecté : allégée (absente du disque) ou pointée (un lien)."""
    return (not _local(rel).exists() or is_linked(rel)) and name_taken(rel)


def _unchanged(path, row) -> bool:
    """La source est-elle encore l'entrée de la card ? Même taille et même date ; date changée : même
    empreinte (un client de synchronisation qui la réécrit) — au-delà du seuil de `sha256_of`, une date
    changée vaut changement : une page n'attend pas la lecture de plusieurs Go."""
    from wama.common.utils.provenance import sha256_of
    try:
        stat = os.stat(path)
    except OSError:
        return False
    return stat.st_size == row.size and (int(stat.st_mtime) == row.written_at or sha256_of(path) == row.sha256)


def _current_ref(row) -> str:
    """L'adresse `mounts/<id>/…` d'aujourd'hui : un dossier reconnecté a un autre numéro."""
    from wama.filemanager.models import MountedFolder
    _mounts, number, rest = row.ref.split('/', 2)
    mine = MountedFolder.objects.filter(user=row.user)
    if not mine.filter(pk=number).exists():
        again = mine.filter(local_path=row.folder).order_by('-pk').first()
        if again is not None:
            return f'mounts/{again.pk}/{rest}'
    return row.ref


def _source(rel: str) -> tuple:
    """`(fichier du dossier connecté ou None, pourquoi il ne se lit pas)` d'une entrée allégée ;
    `(None, '')` quand le chemin n'en est pas une."""
    row = _entry(rel)
    if row is None:
        return None, ''
    user, ref, name = row.user, _current_ref(row), os.path.basename(row.ref)
    from django.core.cache import cache

    from wama.common.services.output_placement import _reachable
    from wama.common.services.user_files import mounted_file
    from wama.filemanager.views import resolve_mount_path
    target, mount = resolve_mount_path(ref, user)
    if target is None:
        return None, (f"« {name} » est resté dans un dossier connecté qui ne l'est plus. Reconnectez ce "
                      f"dossier, ou redonnez le fichier.")
    path = mounted_file(ref, user)
    if path is None and mount.remote_config:
        pause = f'light_inputs:remount:{mount.pk}'
        if not cache.get(pause):
            if _reachable(ref, mount, user):
                path = mounted_file(ref, user)
            else:
                cache.set(pause, 1, REMOUNT_PAUSE)
    if path is None:
        return None, (f"« {name} » n'est plus joignable dans le dossier connecté « {mount.name} » : dossier "
                      f"déconnecté, ou fichier déplacé.")
    if not row.pointed and not _unchanged(path, row):       # une entrée pointée suit la vie du fichier
        return None, (f"« {name} » a changé dans le dossier connecté « {mount.name} » depuis que cette card "
                      f"l'a traité. Redonnez-le pour le traiter à nouveau.")
    return path, ''


def read_path(rel: str) -> str:
    """Le fichier disque à LIRE pour un chemin relatif à MEDIA_ROOT : celui de WAMA, sinon celui du
    dossier connecté d'une entrée allégée ; à défaut l'adresse de WAMA, absente, que l'appelant constate
    comme avant. Jamais pour ÉCRIRE : ce peut être le fichier de l'utilisateur."""
    path = _local(str(rel or ''))
    if not rel or (path.exists() and not _off_folder(rel)):
        return str(path)
    return str(_source(rel)[0] or path)


def _off_folder(rel: str) -> bool:
    """Une entrée pointée dont le lien mène encore quelque part, mais plus dans un dossier connecté de son
    propriétaire (il l'a déconnecté) : elle se lit comme si le lien manquait."""
    return _local(_normal(rel)).is_symlink() and is_pointer(rel) and registered_pointer(rel) is None


def is_linked(rel: str) -> bool:
    """`rel` est-il un lien enregistré par WAMA ? Le disque d'abord (`lstat`, sans requête) : la plupart
    des fichiers lus n'en sont pas."""
    return _local(_normal(rel)).is_symlink() and is_pointer(rel)


def unreadable(rel: str) -> str:
    """Pourquoi l'entrée allégée (ou pointée) `rel` ne se lit pas, en une phrase ; '' quand elle se lit,
    ou quand ce chemin n'a rien d'une telle entrée."""
    return '' if not rel or (_local(rel).exists() and not _off_folder(rel)) else _source(rel)[1]


def require_readable(card) -> None:
    """Lève `InputUnreachable` si une entrée allégée de `card` ne se lit pas."""
    for rel in _files(card):
        reason = unreadable(rel)
        if reason:
            raise InputUnreachable(reason)


def designation(rel: str, user) -> str:
    """L'adresse `mounts/…` d'une entrée allégée pour SON propriétaire : ce qu'il désigne en la renvoyant
    à une autre app. '' pour tout autre chemin ou tout autre compte."""
    if not rel or (_local(rel).exists() and not is_linked(rel)):
        return ''
    row = _entry(rel)
    return _current_ref(row) if row is not None and row.user_id == getattr(user, 'pk', None) else ''


def _holders(card) -> list:
    """La card et les lignes de la table commune des entrées : tout ce qui porte une de ses entrées."""
    from wama.common.utils.port_fields import input_rows
    return [card, *input_rows(card)]


def _family(card) -> tuple:
    """`(card d'origine, toutes les cards dérivées)` — une piste lit aussi l'entrée de son morceau."""
    from wama.common.utils.derived_cards import origin_of
    origin, model = origin_of(card), type(card)
    if not any(f.name == 'derived_from' for f in model._meta.concrete_fields):
        return origin, []
    derived, level = [], [origin.pk]
    while level:
        born = list(model.objects.filter(derived_from__in=level).exclude(
            pk__in=[origin.pk, *(c.pk for c in derived)]))
        derived += born
        level = [c.pk for c in born]
    return origin, derived


def _lock(origin) -> None:
    """Le verrou que prennent l'allègement et la relecture d'une famille : la ligne de sa card d'origine
    (dans une transaction)."""
    list(type(origin).objects.select_for_update().filter(pk=origin.pk).values_list('pk', flat=True))


def _from_folder(card):
    """`(porteur, champ, chemin, adresse)` de chaque entrée de la card copiée d'un dossier connecté."""
    from wama.common.models import InputProvenance
    from wama.common.services.user_files import is_mount_path
    for holder in _holders(card):
        for field, ref in InputProvenance.objects.filter(
                app=holder._meta.app_label, object_type=type(holder).__name__, object_id=holder.pk,
                kind='mount').values_list('field', 'ref'):
            rel = getattr(getattr(holder, field, None), 'name', '') or ''
            if rel and is_mount_path(ref):
                yield holder, field, rel, ref


def _identical(local: Path, source: Path):
    """`{size, sha256, written_at}` de la source quand les deux fichiers sont les MÊMES octets et
    deux fichiers DIFFÉRENTS, None sinon. Un dossier connecté peut être un dossier des médias de WAMA :
    effacer « la copie » y effacerait le fichier de l'utilisateur."""
    from django.conf import settings

    from wama.common.utils.provenance import fresh_sha256
    if local.is_symlink() or os.path.samefile(local, source):
        return None
    if Path(settings.MEDIA_ROOT).resolve() in Path(source).resolve().parents:
        return None
    stat = os.stat(source)
    if stat.st_size != local.stat().st_size:
        return None
    digest = fresh_sha256(source)
    if digest != fresh_sha256(local):
        return None
    return {'size': stat.st_size, 'sha256': digest, 'written_at': int(stat.st_mtime)}


def lighten(card) -> list:
    """Efface la copie de travail des entrées de `card`, dont les résultats viennent d'être déposés, et de
    sa card d'origine, déjà déposée, qu'une card dérivée a fait recopier. Rend les chemins effacés. Ne lève
    pas : une copie qui reste ne gêne que le disque."""
    done = []
    try:
        from wama.common.services.output_placement import placed_by
        origin, _derived = _family(card)
        for one in [card] if origin.pk == card.pk or origin.user_id != card.user_id else [card, origin]:
            deposit = placed_by(one)
            if deposit and deposit['files'] and not deposit['error']:
                done += [rel for holder, field, rel, ref in list(_from_folder(one))
                         if _lighten_file(one, holder, field, rel, ref)]
    except Exception as exc:
        logger.warning('[entrée allégée] %s #%s : %s', card._meta.app_label, card.pk, exc)
    return done


def _lighten_file(card, holder, field, rel, ref) -> bool:
    from django.db import transaction

    from wama.common.models import LightenedInput
    from wama.common.services.user_files import mounted_file
    from wama.common.utils.file_references import is_referenced_elsewhere
    from wama.common.utils.queue_duplication import owns_file
    from wama.filemanager.views import resolve_mount_path
    from wama.common.services.sharing import is_shared
    local = _local(rel)
    if not local.is_file() or not owns_file(card, rel):
        return False
    # Une card PARTAGÉE garde sa copie (revérification du 2026-12-22) : le destinataire la lit, et une
    # copie demandée au partage (`sharing.copy_connected_inputs`) est un choix de l'utilisateur.
    if is_shared(card):
        return False
    _target, mount = resolve_mount_path(ref, card.user)
    source = mounted_file(ref, card.user) if mount is not None and mount.place_outputs else None
    mark = _identical(local, source) if source is not None else None
    if mark is None:
        return False
    LightenedInput.objects.update_or_create(              # l'état d'abord, le geste ensuite
        path=_normal(rel), defaults={**mark, 'user': card.user, 'ref': ref, 'folder': mount.local_path})
    try:
        with transaction.atomic():
            origin, derived = _family(card)
            _lock(origin)
            if not _busy(card, [origin, *derived]) and not is_referenced_elsewhere(
                    rel, label=holder._meta.label, pk=holder.pk, field=field):
                os.remove(local)
                return True
    finally:
        if local.exists():
            forget(rel)
    return False


def _busy(card, family) -> bool:
    """Un traitement peut-il lire ce fichier ? Les statuts se relisent en base, sous le verrou : une
    relance les a posés avant d'envoyer sa tâche."""
    from wama.common.models import JOB_AWAITING_RESOURCES, JOB_RUNNING
    if not any(f.name == 'status' for f in type(card)._meta.concrete_fields):
        return True                                  # rien ne dit si elle travaille : on ne touche pas
    status = dict(type(card).objects.filter(pk__in={c.pk for c in family} | {card.pk})
                  .values_list('pk', 'status'))
    return status.get(card.pk) != 'SUCCESS' or any(
        value in (JOB_RUNNING, JOB_AWAITING_RESOURCES) for value in status.values())


def restore(card) -> list:
    """Remet dans WAMA les entrées allégées que `card` va lire — avant un traitement, un transfert — et
    celles de sa card d'origine (une piste lit la pulsation du morceau). Sans effet quand elles y sont.
    Lève `InputUnreachable` quand la sienne ne peut pas revenir ; celle de l'origine, seulement journalisée
    (tous les traitements d'une piste ne la lisent pas). Rend les chemins remis."""
    from django.db import transaction
    origin, _derived = _family(card)
    with transaction.atomic():
        _lock(origin)                                # un effacement en cours se termine d'abord
    done = []
    for one in [card] if origin.pk == card.pk else [card, origin]:
        for rel in _files(one):
            try:
                if _bring_back(rel):
                    done.append(rel)
            except InputUnreachable as exc:
                if one is card:
                    raise
                logger.warning('[entrée allégée] %s, entrée de la card d\'origine : %s', rel, exc)
    return done


def _files(card) -> list:
    from wama.common.utils.file_references import card_files
    return list(dict.fromkeys(rel for holder in _holders(card) for _field, rel in card_files(holder)))


def _bring_back(rel: str) -> bool:
    """Recopie l'entrée allégée `rel` à sa place — RELIE l'entrée pointée dont le lien manque ou ne mène
    plus au fichier (sauvegarde tirée, dossier reconnecté ailleurs) ; False quand elle y est, ou n'a pas
    été allégée."""
    from wama.common.utils.provenance import fresh_sha256
    target, row = _local(rel), _entry(rel)
    if row is None or (target.exists() and not (row.pointed and _off_folder(rel))):
        return False
    source, reason = _source(rel)
    if source is None:
        if reason:
            raise InputUnreachable(reason)
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    if row.pointed:
        fresh = target.with_name(f'.{uuid.uuid4().hex}.wama')
        try:
            os.symlink(Path(source).resolve(), fresh)
            os.replace(fresh, target)
        except OSError as exc:
            raise InputUnreachable(f"« {target.name} » n'a pas pu être relié au dossier connecté : "
                                   f"{exc.strerror or exc}") from exc
        finally:
            if fresh.is_symlink():
                fresh.unlink()
        return True
    partial = target.with_name(f'.{uuid.uuid4().hex}.wama')       # deux cards de la famille à la fois
    try:
        shutil.copy2(source, partial)                # la date suit : ses fichiers dérivés restent à jour
        if fresh_sha256(partial) != row.sha256:
            raise InputUnreachable(f"« {target.name} » a changé pendant sa lecture dans le dossier connecté.")
        os.replace(partial, target)
        forget(rel)                                  # elle est revenue : sa perte serait une perte
    except OSError as exc:
        raise InputUnreachable(f"« {target.name} » n'a pas pu être relu dans le dossier connecté : "
                               f"{exc.strerror or exc}") from exc
    finally:
        partial.unlink(missing_ok=True)
    return True
