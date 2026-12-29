"""Déposer les sorties d'une card AUPRÈS de son fichier d'entrée, dans le dossier CONNECTÉ d'où il vient
(2026-12-02, demande de Fabien : « placer les fichiers intermédiaires et de sorties à côté des fichiers
d'entrée pointés […] retrouver directement ses fichiers dans son dossier local ou distant sans avoir à
tout télécharger puis réorganiser »).

C'est la décision du 2026-08-25 (`BATCH_FORMAT`, la destination d'une sortie), dans son premier cas :
une COPIE, jamais un déplacement — le RÉSULTAT que WAMA montre, versionne et partage reste chez lui, et
sa durée de vie est celle du profil. La copie de travail de l'ENTRÉE, elle, s'efface une fois le dépôt
réussi (`light_inputs`, 2026-12-04) : l'utilisateur a déjà ce fichier. Rien n'est déclaré par app : la source se lit dans la provenance
(`InputProvenance`, nature `mount` ; une card dérivée suit sa card d'origine), les résultats par
l'écrivain d'archive du bouton ⬇ (`batch_views.ResultArchive`), les fichiers des étapes par
`export_formats.step_outputs` — une partition, des paroles dans les formats qu'on emporte
(`export_formats.file_formats`) — et les
cards dérivées (les pistes séparées) par leur entrée.

CE QUI EST GARANTI
  * OPT-IN, par dossier connecté (`MountedFolder.place_outputs`) : WAMA n'écrit nulle part chez
    l'utilisateur sans qu'il l'ait demandé ;
  * un fichier qui n'est pas de WAMA n'est JAMAIS écrasé : une relance remplace ce que la MÊME card avait
    déposé ET que personne n'a touché depuis (l'empreinte est au journal `RunOutcome`, signal `depose`) ;
    une copie corrigée sur place, ou tout autre nom pris, est contournée ;
  * rien n'est écrit quand la source n'est plus joignable : un partage décroché laisse à sa place un
    dossier VIDE du serveur ;
  * un dépôt qui échoue (partage décroché, droits, disque plein) ne fait pas échouer le travail : la card
    reste réussie, son propriétaire est prévenu ;
  * rien d'un élément PROTÉGÉ n'est déposé (`services/protection`), et son propriétaire est prévenu ;
  * rien n'est effacé chez l'utilisateur : supprimer la card laisse les copies, elles sont à l'utilisateur — une relance
    dont le résultat change de nom (autre modèle) laisse donc l'ancien à côté du nouveau.

⚠ Un stockage en ligne (rclone) reçoit d'abord la copie dans son cache, envoyée ensuite : un refus du
nuage (quota) arrive après, au journal des montages (`logs/rclone_mounts.log`), pas ici.

Le dépôt est une tâche À PART (`common.place_outputs`) : copier une vidéo vers un partage ne tient pas la
carte graphique.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

logger = logging.getLogger(__name__)

#: Le signal du journal : ce qu'une card a déposé, et où.
SIGNAL = 'depose'


def _source_of(item) -> PurePosixPath | None:
    """Le chemin virtuel (`mounts/<id>/…`) du fichier connecté d'où vient la card, ou None. La card qui
    en a reçu plusieurs suit son premier : celui par lequel elle est née."""
    from wama.common.models import InputProvenance
    from wama.common.services.user_files import is_mount_path
    from wama.common.utils.derived_cards import origin_of
    origin = origin_of(item)
    for card in [item] if origin.pk == item.pk else [item, origin]:
        for ref in InputProvenance.objects.filter(
                app=card._meta.app_label, object_type=type(card).__name__, object_id=card.pk,
                kind='mount').order_by('created_at', 'pk').values_list('ref', flat=True):
            if is_mount_path(ref):
                return PurePosixPath(ref)
    return None


def destination_of(item):
    """`(dossier absolu, chemin virtuel de la source, dossier connecté)` où déposer les sorties, ou None :
    elle ne vient pas d'un dossier connecté, ou ce dossier n'a pas l'option. La résolution est celle du
    gestionnaire (`resolve_mount_path` : le dossier est à l'utilisateur, on n'en sort pas)."""
    user = getattr(item, 'user', None)
    source = _source_of(item) if user is not None else None
    if source is None:
        return None
    from wama.filemanager.views import resolve_mount_path
    folder, mount = resolve_mount_path(str(source.parent), user)
    if folder is None or not mount.place_outputs:
        return None
    return Path(folder), source, mount


def _reachable(source, mount, user) -> bool:
    """Le fichier source est-il toujours à sa place ? Un stockage distant décroché se remonte d'abord,
    comme quand on l'ouvre dans l'arbre (`user_files.live_mount_path`, lu par `mounted_file`)."""
    from wama.common.services.user_files import mounted_file
    return mounted_file(source, user) is not None


def _deposits(**of) -> list:
    """Les dépôts consignés, du plus ancien au plus récent."""
    from wama.common.models import RunOutcome
    return [detail or {} for detail in RunOutcome.objects.filter(signal=SIGNAL, **of)
            .order_by('occurred_at', 'pk').values_list('detail', flat=True)]


def _card(item) -> dict:
    return {'app': item._meta.app_label, 'object_type': type(item).__name__, 'object_id': item.pk}


def _mark(data, target: Path) -> list:
    """Ce qui reconnaît le fichier déposé : sa taille, son empreinte — sa date quand il est trop gros
    pour être empreint (`provenance.sha256_of`)."""
    from wama.common.utils.provenance import sha256_of
    digest = sha256_of(data) if isinstance(data, Path) else hashlib.sha256(data).hexdigest()
    stat = target.stat()
    return [stat.st_size, digest, 0 if digest else int(stat.st_mtime)]


def _untouched(path, mark) -> bool:
    """Le fichier est-il encore CELUI que la card a déposé ?"""
    from wama.common.utils.provenance import sha256_of
    try:
        size, digest, written = mark
        stat = os.lstat(path)
        return stat.st_size == size and (sha256_of(path) == digest if digest else int(stat.st_mtime) == written)
    except (OSError, TypeError, ValueError):
        return False


def _outputs(item) -> tuple:
    """`(résultats, étapes)` de la card, chacun `{nom: octets ou chemin}` — un fichier une fois. Le
    résultat d'une app à formats prend le premier que CETTE card sait rendre (une partition lue par le
    Reader n'a pas de texte)."""
    from wama.common.utils.batch_common import link_row_of
    from wama.common.utils.batch_views import ResultArchive
    from wama.common.utils.export_formats import available_formats, step_outputs
    item.batch_link = link_row_of(item)
    archive = ResultArchive()
    formats = available_formats(item._meta.app_label, item)
    archive.add_elements(type(item), [item],
                         SimpleNamespace(GET={'format': formats[0]} if formats else {}, user=item.user))
    results = {PurePosixPath(name).name: data for name, data in archive.entries}
    taken = {data.resolve() for data in results.values() if isinstance(data, Path)}
    steps, founds = {}, {}
    for found in step_outputs(item) + [{'name': name, 'path': path} for name, path in _parts(item)]:
        if Path(found['path']).resolve() not in taken and found['name'] not in steps:
            steps[found['name']], founds[found['name']] = Path(found['path']), found
    return _with_formats(item, results), _with_formats(item, steps, founds)


def _parts(item) -> list:
    """Les fichiers des cards DÉRIVÉES de celle-ci (les pistes séparées d'un morceau) : l'étape qui les
    écrit n'a pour sortie que leur index. Une coupe, elle, désigne le fichier de la source : rien à
    copier."""
    from django.conf import settings
    from wama.common.services.batch_identity import entry_file
    model = type(item)
    if not any(f.name == 'derived_from' for f in model._meta.concrete_fields):
        return []
    whole, out = entry_file(item), []
    for card in model.objects.filter(derived_from=item).order_by('pk'):
        rel = entry_file(card)
        path = Path(settings.MEDIA_ROOT) / rel
        if rel and rel != whole and path.is_file():
            out.append((path.name, path))
    return out


def _with_formats(item, entries: dict, founds: dict | None = None) -> dict:
    """Une PARTITION se dépose aussi sous les formes qu'on lit et qu'on importe (PDF, MusicXML, MIDI), des
    paroles horodatées en sous-titres (SRT, VTT) ; un fichier écrit tel quel prime sur sa conversion, une
    forme qui ne se rend pas manque seule. `founds` : les sorties d'étapes, par nom (`step_outputs`)."""
    from wama.common.utils.batch_common import card_label_of
    from wama.common.utils.export_formats import file_formats, step_output_file
    out = dict(entries)
    for name, data in entries.items():
        if isinstance(data, Path):
            found = (founds or {}).get(name) or {'name': name, 'path': data}
            for fmt in file_formats(found):
                built = step_output_file(found, fmt, title=card_label_of(item))
                if built is not None:
                    out.setdefault(*built)
    return out


def _write(data, target: Path) -> None:
    """Écrit d'un bloc : un dépôt coupé ne laisse pas un fichier tronqué sous son nom."""
    partial = target.with_name(f'.{target.name}.wama')
    try:
        if isinstance(data, Path):
            shutil.copyfile(data, partial)
        else:
            partial.write_bytes(data)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def place(item) -> dict | None:
    """Dépose les sorties de la card auprès de sa source : les résultats à côté d'elle, les fichiers des
    étapes dans un sous-dossier à son nom. Rend `{'folder', 'files', 'error'}` (chemins virtuels du
    gestionnaire) et le consigne au journal, ou None quand il n'y a rien à faire. Ne lève pas."""
    from wama.common.services.run_outcome import record
    from wama.common.utils.output_naming import free_name, user_file_name
    found = destination_of(item)
    if found is None:
        return None
    _folder, source, mount = found
    virtual, app, files, marks, error = str(source.parent), item._meta.app_label, [], {}, ''
    try:
        from wama.common.services.protection import LABELS, level_of
        if level := level_of(item):
            raise OSError(f'cet élément est protégé (« {LABELS[level]} ») : rien n\'en sort de WAMA')
        if not _reachable(source, mount, item.user):
            raise OSError(f'« {source.name} » n\'est plus joignable dans « {mount.name} »')
        folder = destination_of(item)[0]              # un remontage peut avoir changé son adresse
        results, steps = _outputs(item)
        if not results and not steps:
            return None
        mine = {name: mark for detail in _deposits(**_card(item))
                for name, mark in (detail.get('marks') or {}).items()}
        sub = user_file_name(f'{source.stem}_{app}{item.pk}')
        for entries, place_in, place_virtual in ((results, folder, virtual),
                                                 (steps, folder / sub, f'{virtual}/{sub}')):
            if not entries:
                continue
            if place_in != folder:
                if place_in.is_symlink():
                    raise OSError(f'« {sub} » est un lien : rien n\'y est écrit')
                place_in.mkdir(exist_ok=True)
            for name, data in entries.items():
                if isinstance(data, str):
                    data = data.encode('utf-8')
                name = free_name(place_in, user_file_name(name), lambda path: _untouched(
                    path, mine.get(f'{place_virtual}/{os.path.basename(path)}')))
                _write(data, place_in / name)
                files.append(f'{place_virtual}/{name}')
                marks[files[-1]] = _mark(data, place_in / name)
    except Exception as exc:                          # un rendu d'app peut lever de tout
        error = getattr(exc, 'strerror', None) or str(exc) or type(exc).__name__
        logger.warning('[dépôt] %s #%s vers %s : %s', app, item.pk, virtual, exc)
    done = {'folder': virtual, 'files': files, 'error': error}
    record(app, item, SIGNAL, detail={**done, 'marks': marks})
    from wama.common.services.light_inputs import lighten
    lighten(item)                                     # la copie de l'entrée ne double plus la source
    return done


def without_placed(paths: list, user) -> list:
    """Les fichiers d'un dossier connecté RENVOYÉ en entier, sans les résultats que WAMA y a déposés :
    ils reviendraient en entrées, et doubleraient à chaque passage. Celui que l'utilisateur a corrigé ou
    remplacé depuis est à lui : il reste. Un dossier qui ne porte que des résultats est rendu tel quel :
    c'est eux qu'on envoie."""
    from wama.common.services.user_files import mounted_file
    marks = {name: mark for detail in _deposits(user=user) for name, mark in (detail.get('marks') or {}).items()}
    return [path for path in paths
            if path not in marks or not _untouched(mounted_file(path, user) or '', marks[path])] or paths


def request_placement(item) -> bool:
    """Demande le dépôt des sorties d'une card qui vient d'aboutir — appelé par le squelette commun.
    Rien n'est envoyé quand la card n'a nulle part où déposer. Ne lève pas : un dépôt n'est pas le
    travail."""
    try:
        if destination_of(item) is None:
            return False
        from wama.common.tasks import place_outputs_task
        place_outputs_task.delay(item._meta.app_label, type(item).__name__, item.pk)
        return True
    except Exception as exc:
        logger.warning('[dépôt] %s #%s non demandé : %s', item._meta.app_label, item.pk, exc)
        return False


def placed_by(item) -> dict | None:
    """Le dernier dépôt de la card (`{'folder', 'files', 'error'}`), ou None — ce que dit l'assistant ;
    `input_only_in_folder` quand son entrée n'est plus que dans le dossier connecté (`light_inputs`)."""
    done = _deposits(**_card(item))
    if not done:
        return None
    last = {key: done[-1].get(key) for key in ('folder', 'files', 'error')}
    from wama.common.services.light_inputs import only_in_folder
    return {**last, 'input_only_in_folder': True} if only_in_folder(item) else last


def set_placement(user, folder: str, enabled: bool):
    """Pose l'option sur un dossier connecté de `user`, désigné par `mounts/<id>` (ou un chemin dedans)
    ou par son nom affiché. Rend le dossier, ou None s'il n'est pas à lui. L'écrivain unique : la page
    du gestionnaire et l'assistant y passent."""
    from wama.filemanager.models import MountedFolder
    mine = MountedFolder.objects.filter(user=user)
    parts = str(folder or '').replace('\\', '/').strip('/').split('/')
    if parts[0] == 'mounts' and len(parts) > 1 and parts[1].isdigit():
        mount = mine.filter(pk=int(parts[1])).first()
    else:
        named = list(mine.filter(name__iexact=str(folder or '').strip())[:2])
        mount = named[0] if len(named) == 1 else None
    if mount is None:
        return None
    mount.place_outputs = bool(enabled)
    mount.save(update_fields=['place_outputs'])
    return mount
