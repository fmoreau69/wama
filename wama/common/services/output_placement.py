"""Déposer les sorties d'une card AUPRÈS de son fichier d'entrée, dans le dossier CONNECTÉ d'où il vient
(2026-12-02, demande de Fabien : « placer les fichiers intermédiaires et de sorties à côté des fichiers
d'entrée pointés […] retrouver directement ses fichiers dans son dossier local ou distant sans avoir à
tout télécharger puis réorganiser »).

C'est la décision du 2026-08-25 (`BATCH_FORMAT`, la destination d'une sortie), dans son premier cas :
une COPIE, jamais un déplacement — le fichier que WAMA montre, versionne et partage reste chez lui, et
sa durée de vie est celle du profil. Rien n'est déclaré par app : la source se lit dans la provenance
(`InputProvenance`, nature `mount`), les résultats par l'écrivain d'archive du bouton ⬇
(`batch_views.ResultArchive`), les fichiers des étapes par `export_formats.step_outputs`.

CE QUI EST GARANTI
  * OPT-IN, par dossier connecté (`MountedFolder.place_outputs`) : WAMA n'écrit nulle part chez
    l'utilisateur sans qu'il l'ait demandé ;
  * un fichier qui n'est pas de WAMA n'est JAMAIS écrasé : une relance remplace ce que la MÊME card avait
    déposé (le journal `RunOutcome`, signal `depose`, le dit), tout autre nom pris est contourné ;
  * un dépôt qui échoue (partage décroché, droits, disque plein) ne fait pas échouer le travail : la card
    reste réussie, son propriétaire est prévenu ;
  * rien n'est effacé ici : supprimer la card laisse les copies, elles sont à l'utilisateur.

Le dépôt est une tâche À PART (`common.place_outputs`) : copier une vidéo vers un partage ne tient pas la
carte graphique.
"""
from __future__ import annotations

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
    for ref in InputProvenance.objects.filter(
            app=item._meta.app_label, object_type=type(item).__name__, object_id=item.pk,
            kind='mount').order_by('created_at', 'pk').values_list('ref', flat=True):
        if is_mount_path(ref):
            return PurePosixPath(ref)
    return None


def destination_of(item):
    """`(dossier absolu, chemin virtuel, nom de la source)` où déposer les sorties de la card, ou None :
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
    return Path(folder), str(source.parent), source.name


def _already_placed(item) -> set:
    """Les chemins virtuels que CETTE card a déjà déposés : les seuls qu'une relance peut remplacer."""
    from wama.common.models import RunOutcome
    return {name for detail in RunOutcome.objects.filter(
                app=item._meta.app_label, object_type=type(item).__name__, object_id=item.pk,
                signal=SIGNAL).values_list('detail', flat=True)
            for name in (detail or {}).get('files') or []}


def _outputs(item) -> tuple:
    """`(résultats, étapes)` de la card, chacun `[(nom, octets ou chemin)]` — un fichier une fois."""
    from wama.common.utils.batch_common import link_row_of
    from wama.common.utils.batch_views import ResultArchive
    from wama.common.utils.export_formats import step_outputs
    item.batch_link = link_row_of(item)
    archive = ResultArchive()
    archive.add_elements(type(item), [item], SimpleNamespace(GET={}, user=item.user))
    taken = {Path(data).resolve() for _name, data in archive.entries if isinstance(data, Path)}
    steps = [(found['name'], Path(found['path'])) for found in step_outputs(item)
             if Path(found['path']).resolve() not in taken]
    return list(archive.entries), steps


def _write(data, target: Path) -> None:
    """Écrit d'un bloc : un dépôt coupé ne laisse pas un fichier tronqué sous son nom."""
    partial = target.with_name(f'.{target.name}.wama')
    try:
        if isinstance(data, Path):
            shutil.copyfile(data, partial)
        else:
            partial.write_bytes(data if isinstance(data, bytes) else str(data).encode('utf-8'))
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def _free_name(folder: Path, virtual: str, name: str, mine: set) -> str:
    """`name`, ou le premier ` (2)`, ` (3)`… libre : seul un fichier déjà déposé par cette card cède."""
    stem, ext = os.path.splitext(name)
    candidate, rank = name, 1
    while (folder / candidate).exists() and f'{virtual}/{candidate}' not in mine:
        rank += 1
        candidate = f'{stem} ({rank}){ext}'
    return candidate


def place(item) -> dict | None:
    """Dépose les sorties de la card auprès de sa source : les résultats à côté d'elle, les fichiers des
    étapes dans un sous-dossier à son nom. Rend `{'folder', 'files', 'error'}` (chemins virtuels du
    gestionnaire) et le consigne au journal, ou None quand il n'y a rien à faire. Ne lève pas."""
    from wama.common.services.run_outcome import record
    from wama.common.utils.output_naming import user_file_name
    found = destination_of(item)
    if found is None:
        return None
    folder, virtual, source_name = found
    results, steps = _outputs(item)
    if not results and not steps:
        return None
    app = item._meta.app_label
    mine, files, error = _already_placed(item), [], ''
    sub = user_file_name(f'{Path(source_name).stem}_{app}{item.pk}')
    try:
        for entries, place_in, place_virtual in ((results, folder, virtual),
                                                 (steps, folder / sub, f'{virtual}/{sub}')):
            if not entries:
                continue
            if place_in != folder:
                place_in.mkdir(exist_ok=True)
            for name, data in entries:
                # Un nom d'archive peut porter un dossier (`card/fichier`) : seul le fichier se dépose.
                name = _free_name(place_in, place_virtual, user_file_name(PurePosixPath(name).name), mine)
                _write(data, place_in / name)
                files.append(f'{place_virtual}/{name}')
    except OSError as exc:
        error = exc.strerror or str(exc)
        logger.warning('[dépôt] %s #%s vers %s : %s', app, item.pk, virtual, exc)
    detail = {'folder': virtual, 'files': files, 'error': error}
    record(app, item, SIGNAL, detail=detail)
    return detail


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
    """Le dernier dépôt de la card (`{'folder', 'files', 'error'}`), ou None — ce que dit l'assistant."""
    from wama.common.models import RunOutcome
    return RunOutcome.objects.filter(
        app=item._meta.app_label, object_type=type(item).__name__, object_id=item.pk,
        signal=SIGNAL).values_list('detail', flat=True).first()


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
