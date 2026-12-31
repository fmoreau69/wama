"""Copie d'une session À L'IDENTIQUE — le geste ⧉ de la page (`views.duplicate_session`) et les essais de
bascules sur copie (2026-12-29, demande de Fabien : « dupliquer la session pour tester différentes combinaisons
[…] sans complexifier les bascules de la session active »).

Ce qui est recopié ne s'énumère pas à la main : ce sont les tables qui pointent la session ou ses caméras
(`copied_tables`, lu sur les modèles). La liste écrite à la main avait oublié les cartes de profondeur
(`DepthFrame`) : sur une copie, la calibration sol se rabattait sans rien dire sur une autre source que celle
de l'originale, et la comparaison des deux aurait mesuré cet oubli.

Les vidéos sont PARTAGÉES (jamais réécrites ; `delete_session` ne les libère pas tant qu'une copie s'en sert).
Les cartes de profondeur sont recopiées, fichiers compris : leur passe les réécrit en place. De même les sorties
rangées sur le disque sous l'identifiant de la session (`output_folders`) : oubliées jusqu'au 2026-12-30, les
passes d'une copie s'annonçaient terminées alors que ses tableaux et ses vidéos anonymisées n'existaient pas.
"""
import os
import shutil
import uuid

from django.conf import settings
from django.db import connection, transaction


def copied_tables() -> dict:
    """{modèle: (champ vers la session ou None, champ vers la caméra ou None)} : toute table rattachée à une
    session ou à une de ses caméras, les caméras elles-mêmes exceptées (elles reçoivent un nouvel
    identifiant, que ces tables suivent)."""
    from ..models import AnalysisSession, CameraView
    tables = {}
    for slot, parent in enumerate((AnalysisSession, CameraView)):
        for relation in parent._meta.related_objects:
            if relation.related_model is not CameraView:
                tables.setdefault(relation.related_model, [None, None])[slot] = relation.field
    return {model: tuple(fields) for model, fields in tables.items()}


def _copy_rows(cursor, model, session_field, camera_field, source, copy, cameras) -> int:
    """Recopie les lignes d'une table DANS la base (`INSERT … SELECT`) : à l'octet près, sans relire des
    centaines de milliers de documents en Python. `cameras` = {ancien identifiant: nouveau}."""
    quote = connection.ops.quote_name
    table = quote(model._meta.db_table)
    followed = {f for f in (session_field, camera_field) if f is not None}
    kept = [quote(f.column) for f in model._meta.concrete_fields if not f.primary_key and f not in followed]
    columns, values, params = list(kept), [f't.{name}' for name in kept], []
    if session_field is not None:
        columns.append(quote(session_field.column))
        values.append('CAST(%s AS uuid)')
        params.append(str(copy.pk))
    join = ''
    if camera_field is not None:
        columns.append(quote(camera_field.column))
        values.append('m.new_id')
        pairs = list(cameras.items()) or [(None, None)]
        rows = ', '.join(['(CAST(%s AS bigint), CAST(%s AS bigint))'] * len(pairs))
        join = f' LEFT JOIN (VALUES {rows}) AS m(old_id, new_id) ON m.old_id = t.{quote(camera_field.column)}'
        params += [value for pair in pairs for value in pair]
    if session_field is not None:
        where = f't.{quote(session_field.column)} = CAST(%s AS uuid)'
        params.append(str(source.pk))
    else:
        where = 'm.new_id IS NOT NULL'
    cursor.execute(f"INSERT INTO {table} ({', '.join(columns)}) SELECT {', '.join(values)} "
                   f'FROM {table} t{join} WHERE {where} ORDER BY t.{quote(model._meta.pk.column)}', params)
    return cursor.rowcount


def _own_depth_maps(cameras):
    """Donne à la copie SES fichiers de cartes de profondeur. Une carte absente du disque garde son chemin :
    elle est aussi illisible chez l'originale, et `_load_depth_map` le dit."""
    from ..models import DepthFrame, depth_output_dir
    for camera in cameras:
        frames = list(DepthFrame.objects.filter(camera=camera))
        if not frames:
            continue
        folder = depth_output_dir(camera)
        moved = []
        for frame in frames:
            if not os.path.exists(frame.abs_path):
                continue
            target = os.path.join(folder, os.path.basename(frame.depth_path))
            shutil.copy2(frame.abs_path, os.path.join(settings.MEDIA_ROOT, target))
            frame.depth_path = target
            moved.append(frame)
        DepthFrame.objects.bulk_update(moved, ['depth_path'], batch_size=500)


def output_folders(session) -> list:
    """Les dossiers de sortie PROPRES à une session, dits par les modules qui les écrivent : vidéos anonymisées,
    tableaux par véhicule, altitudes du terrain et raccords visuels. (Les cartes de profondeur ont leurs lignes : `_own_depth_maps`.)"""
    from . import display_anonymization, ground_relief, track_links, vehicle_tables
    return [display_anonymization.output_dir(session), os.path.dirname(vehicle_tables.output_path(session)),
            os.path.dirname(ground_relief.grid_path(session)), os.path.dirname(track_links.links_path(session))]


def copy_output_files(source, copy) -> int:
    """Donne à `copy` ses fichiers de sortie ; un fichier qu'elle a déjà n'est jamais remplacé. Rend le nombre copié."""
    copied = 0
    for theirs, mine in zip(output_folders(source), output_folders(copy)):
        for name in sorted(os.listdir(theirs)) if os.path.isdir(theirs) else ():
            origin, target = os.path.join(theirs, name), os.path.join(mine, name)
            if os.path.isfile(origin) and not os.path.exists(target):
                os.makedirs(mine, exist_ok=True)
                shutil.copy2(origin, target)
                copied += 1
    return copied


def duplicate_profile(profile):
    """Une copie du profil, au même propriétaire, sous un nom libre (« … (copie) », puis « (copie 2) »…) —
    par la brique commune de duplication. Mêmes réglages : rien de la session copiée ne devient périmé."""
    from wama.common.utils.queue_duplication import duplicate_instance
    from ..models import AnalysisProfile
    taken = set(AnalysisProfile.objects.filter(user_id=profile.user_id).values_list('name', flat=True))
    name, n = f"{profile.name} (copie)", 1
    while name in taken:
        n += 1
        name = f"{profile.name} (copie {n})"
    return duplicate_instance(profile, reset_fields={'name': name})


def copy_session(source, name=None):
    """Une session neuve, identique à `source` (données extraites, détections, événements, calibrations,
    bascules, résumés, passes), sous `name` (défaut « … (copie) »). `source` n'est que LUE. Aucune analyse
    n'est relancée. Rend la copie."""
    from wama.common.models import ProcessRun
    from wama.common.services import process_runs
    from ..models import AnalysisSession, CameraView
    with transaction.atomic():
        new = AnalysisSession.objects.get(pk=source.pk)
        new._state.adding = True
        new.id = uuid.uuid4()
        new.name = name or f"{source.name} (copie)"
        new.task_id = ''
        # Le PROFIL est recopié lui aussi (Fabien, 2026-12-24 : « une vraie duplication de profile ») : une
        # copie sert à essayer des réglages, et un profil partagé faisait écrire dans celui de l'original.
        if source.profile_id:
            new.profile = duplicate_profile(source.profile)
        new.save(force_insert=True)

        cameras = {}
        for camera in CameraView.objects.filter(session_id=source.pk):
            old_id = camera.pk
            camera.pk = None
            camera._state.adding = True
            camera.session = new
            camera.save(force_insert=True)
            cameras[old_id] = camera

        ids = {old_id: camera.pk for old_id, camera in cameras.items()}
        with connection.cursor() as cursor:
            for model, (session_field, camera_field) in copied_tables().items():
                _copy_rows(cursor, model, session_field, camera_field, source, new, ids)
        _own_depth_maps(cameras.values())
        copy_output_files(source, new)

        # Passes = lignes d'exécution communes (`ProcessRun`) : la copie est « à l'identique », passes
        # comprises — leurs lignes suivent, réadressées sur la nouvelle session.
        address = process_runs.address(new)
        runs = []
        for run in process_runs.lines(source):
            run.pk = None
            run._state.adding = True
            run.object_id = address['object_id']
            runs.append(run)
        ProcessRun.objects.bulk_create(runs)
    return new
