"""
Lignes d'exécution des process — la pièce du MOTEUR COMMUN de pipeline qui dit « tel process,
pour telle card, dans tel état ». Doc : `WAMA_APP_GENERATION_ROUTE.md §10.6` points 4.1 à 4.5
(marche P3).

D'OÙ ÇA VIENT. La sémantique est celle du suivi de passes du cam_analyzer
(`wama_lab/cam_analyzer/utils/pass_tracking.py` : `mark_started`, `mark_completed`,
`mark_failed`, `recompute_stale`), généralisée : la « session » devient n'importe quel ÉLÉMENT
porté par une card, la « passe » un NŒUD de son pipeline, la « caméra » la clé d'instance, le
« profil » les réglages que le process surveille.

CE QUE CE MODULE FAIT
  • annonce les process d'un lancement : `plan` (leurs lignes passent `PENDING`, « son tour
    n'est pas venu », avec la tâche qui les jouera) ;
  • écrit la ligne d'un process : `start`, `await_resources`, `succeed`, `fail` ;
  • estime la durée d'un process d'après ses lignes : `row_eta_seconds`, `last_duration` (règle
    reprise de `pass_tracking`, l'ETA par process du cam_analyzer, 2026-10-01), et celle d'un
    LANCEMENT : `launch_eta`, la somme de ses process (`ProcessSpec.eta`, 2026-10-05) ;
  • referme les lignes ouvertes d'un élément stoppé ou réconcilié : `close_open` ;
  • retire les lignes d'un élément supprimé (`forget`) et celles dont l'élément a disparu par un
    autre chemin — cascade, témoins du nocturne, jumelle retirée (`forget_orphans`, balayage
    quotidien `common.forget_orphan_process_runs`, 2026-10-27) ;
  • dit ce qui est périmé : `stale_nodes` (réglage surveillé changé, puis cascade vers l'aval) ;
  • dit une sortie PERDUE (fichier désigné, absent du disque) : `output_lost` ;
  • déduit l'état d'une card de ses process : `aggregate` (règle du point 4.4).

CE QU'IL NE FAIT PAS. Il ne lance rien et n'ordonne rien : l'exécution reste au squelette de
tâche (`common/utils/task_skeleton.py`) et, pour plusieurs process, au moteur. Il ne décide pas
non plus de l'état AFFICHÉ d'une card à un seul process : tant que l'élément porte ses colonnes
`status` / `progress`, c'est lui que l'interface lit (cf. `ProcessRun`).

⚠ BEST-EFFORT POUR LES ÉCRIVAINS DU CYCLE DE VIE. Le squelette et `process_control` passent par
`safely()` : une ligne qui ne s'écrit pas ne doit jamais faire échouer un traitement ni un arrêt
— mais elle se DIT (journal, niveau avertissement), elle ne s'avale pas.
"""
from __future__ import annotations

import logging
import os

from django.utils import timezone

from wama.common.models import (JOB_AWAITING_RESOURCES, JOB_FAILURE, JOB_PENDING, JOB_RUNNING,
                                JOB_STALE, JOB_SUCCESS)

logger = logging.getLogger(__name__)

#: Nœud d'une card à UN seul process — le cas normal d'une app Médias aujourd'hui.
MAIN_NODE = 'main'

#: États d'une ligne « ouverte » : le process est parti (ou attend son tour), rien n'est rendu.
OPEN_STATES = frozenset({JOB_RUNNING, JOB_AWAITING_RESOURCES})
#: États d'une ligne dont la photo de réglages est celle d'un RENDU : un succès, ou un succès
#: devenu périmé (`rendered_before`).
RENDERED_STATES = frozenset({JOB_SUCCESS, JOB_STALE})


def batch_step_status(statuses) -> str:
    """L'état COMMUN d'une étape sur les cards d'un lot où elle a lieu : en vol (`OPEN_STATES`, attente
    de VRAM comprise), sinon échec, sinon périmé, sinon à jour si toutes le sont, sinon à faire. Lue par la
    bande de la card mère (`wama_actions.batch_process_rows`) et par celle de la SOURCE d'un plan d'essais
    (`AppPipeline.lot_steps`). La même règle se rejoue au navigateur quand les filles avancent
    (`queue-actions.js`, `batchStepStatus`, 2026-12-07 — gardée à l'identique par
    `tests_process_views`)."""
    statuses = list(statuses)
    if any(s in OPEN_STATES for s in statuses):
        return 'RUNNING'
    for s in ('FAILURE', 'STALE'):
        if s in statuses:
            return s
    return 'SUCCESS' if statuses and statuses.count('SUCCESS') == len(statuses) else 'PENDING'

#: Degrés de liberté d'un process dans son pipeline (point 3.2).
REQUIRED = 'required'
OPTIONAL = 'optional'


def address(item) -> dict:
    """Adresse d'un élément : `{app, object_type, object_id}` — dérivée de l'élément SEUL, pour
    que tout écrivain (squelette, arrêt, réconciliation, moteur) désigne la même ligne."""
    meta = item._meta
    return {'app': meta.app_label, 'object_type': meta.object_name, 'object_id': str(item.pk)}


def lines(item):
    """Les lignes d'exécution d'un élément (une requête, ordonnée par nœud)."""
    from wama.common.models import ProcessRun
    return ProcessRun.objects.filter(**address(item))


def lines_by_item(items) -> dict:
    """`{pk (texte): [lignes]}` des éléments d'UN même modèle — UNE requête pour toute une page
    de file (la bande des process de chaque card ne doit pas coûter une requête par card)."""
    items = [item for item in items if item is not None]
    if not items:
        return {}
    from wama.common.models import ProcessRun
    meta = items[0]._meta
    grouped = {str(item.pk): [] for item in items}
    for row in ProcessRun.objects.filter(app=meta.app_label, object_type=meta.object_name,
                                         object_id__in=list(grouped)):
        grouped[row.object_id].append(row)
    return grouped


def stale_ids(model, object_ids) -> set:
    """Les éléments (pk en texte, parmi `object_ids`) dont une ligne de process est PÉRIMÉE —
    UNE requête, pour la barre de file (2026-11-08, Fabien : « ajouter à la barre de progression
    globale le nombre de cards périmées »). La péremption est écrite sur les lignes par
    `AppPipeline.refresh` (`mark_stale`), que joue tout rendu de card : une card s'affiche
    « Périmé » exactement quand ses lignes le disent. Pas de recalcul par card à chaque tour."""
    object_ids = [str(pk) for pk in object_ids]
    if not object_ids:
        return set()
    from wama.common.models import ProcessRun
    meta = model._meta
    return set(ProcessRun.objects.filter(
        app=meta.app_label, object_type=meta.object_name, object_id__in=object_ids,
        instance_key='', status=JOB_STALE).values_list('object_id', flat=True).distinct())


def line(item, node_id: str = MAIN_NODE, instance_key: str = ''):
    """La ligne d'un nœud, ou None s'il n'a jamais été lancé."""
    return lines(item).filter(node_id=node_id, instance_key=instance_key).first()


def snapshot(settings, watched) -> dict:
    """Photo des réglages SURVEILLÉS : `{clé: valeur}` pour chaque clé de `watched`, lue d'un
    dict ou des attributs d'un objet (élément, profil). Un réglage non surveillé n'y entre pas."""
    # Les valeurs sont écrites sous la forme qu'un JSONField gardera (la photo est relue de la
    # base avant d'être comparée : un champ fichier devient son chemin, un tuple une liste) —
    # par la règle que la RÉVISION applique déjà à ses réglages, pas par une seconde.
    from wama.common.services.revisions import json_safe
    if settings is None:
        return {}
    if isinstance(settings, dict):
        return {key: json_safe(settings.get(key)) for key in watched}
    # Un nom surveillé désigne un attribut — ou un PORT, lu au lecteur commun (`port_fields.
    # watched_value`, 2026-11-25) : changer l'avatar de l'avatarizer, passé dans la table des
    # entrées, périme toujours son animation — et, d'un port à PLUSIEURS fichiers (le contexte d'une
    # card, 2026-12-03), chaque fichier compte.
    from wama.common.utils.port_fields import watched_value
    return {key: json_safe(watched_value(settings, key)) for key in watched}


def settle_setting(item, nodes, name: str, value) -> int:
    """Un réglage qu'un process AVAL écrit depuis le résultat de ses amonts (les paroles écoutées
    dans le morceau rendu) : la photo de ces amonts le prend aussi. Ils n'ont pas tourné avec une
    autre valeur que celle-là, ils l'ont PRODUITE : les dire périmés ferait rejouer le morceau
    d'où elle vient. Rend le nombre de lignes reposées."""
    from wama.common.services.revisions import json_safe
    settled = 0
    for run in lines(item).filter(node_id__in=list(nodes)):
        taken = dict(run.settings_snapshot or {})
        if name in taken:
            taken[name] = json_safe(value)
            run.settings_snapshot = taken
            run.save(update_fields=['settings_snapshot'])
            settled += 1
    return settled


def _write(item, node_id, instance_key, defaults):
    from wama.common.models import ProcessRun
    run, _created = ProcessRun.objects.update_or_create(
        **address(item), node_id=node_id, instance_key=instance_key, defaults=defaults)
    return run


def plan(item, steps, *, task_id: str = '') -> int:
    """Le lancement ANNONCE les process qu'il va jouer : leurs lignes passent `PENDING` — « son
    tour n'est pas venu », la table des états de `ROUTE §10.6` — et portent la tâche qui les
    jouera. C'est ce qui dit, PENDANT le traitement, ce que fait CE lancement : un ▶ borné à un
    process n'y inscrit que lui et ses amonts périmés (`AppPipeline.steps_to_run(only=)`).

    `steps` : `[(nœud, clé de process, nature)]`. Ce que la ligne a rendu la fois d'avant (durée,
    taille, sortie, photo) est GARDÉ : `start` en relit la durée, la péremption la sortie. Seule
    l'erreur d'un échec passé est effacée — il ne décrit plus le lancement. Une ligne `PENDING`
    n'est pas « ouverte » (`OPEN_STATES`) : un arrêt la laisse telle quelle, « pas encore
    lancée ». Rend le nombre de lignes écrites.

    Le statut REMPLACÉ est gardé (`output_summary[PLANNED_FROM_KEY]`) : la photo de la ligne
    vient-elle d'un rendu ou d'un échec ? Une re-livraison (process suivant sur une autre file)
    relit les lignes APRÈS ce plan ; sans lui, la glu de mise en forme du Writer ne retrouvait
    jamais son dernier rendu et refaisait tout (mesuré sur le live le 2026-10-14). Une ligne déjà
    `PENDING` n'a rien rendu depuis : ce qu'elle disait est gardé tel quel."""
    written = 0
    for node_id, process_key, kind in steps:
        defaults = {'status': JOB_PENDING, 'task_id': task_id or '', 'error_message': ''}
        row = line(item, node_id)
        if row is None:
            defaults.update({'process_key': process_key or item._meta.app_label,
                             'process_kind': kind})
        elif row.status != JOB_PENDING:
            defaults['output_summary'] = {**(row.output_summary or {}), PLANNED_FROM_KEY: row.status}
        _write(item, node_id, '', defaults)
        written += 1
    return written


#: Clé de `output_summary` où `plan` garde le statut qu'il a remplacé.
PLANNED_FROM_KEY = 'planned_from'


def still_rendered(row, states=RENDERED_STATES) -> bool:
    """La ligne porte-t-elle encore un résultat RENDU dans un de ces états ? Vrai aussi quand un lancement l'a
    seulement annoncée (`plan`) ou qu'elle attend sa place : rien n'est effacé avant `start`."""
    return row.status in states or (row.status in (JOB_PENDING, JOB_AWAITING_RESOURCES) and
                                    (row.output_summary or {}).get(PLANNED_FROM_KEY) in states)


def rendered_before(row, task_id: str = '') -> bool:
    """La photo de réglages de `row` est-elle celle d'un RENDU (un succès, ou un succès devenu
    périmé) ? Vrai aussi pour une ligne que CE lancement (`task_id`) a annoncée par `plan` alors
    qu'elle portait un rendu : Celery garde l'identifiant de la tâche à travers ses re-livraisons
    (même lecture que `task_skeleton._launch_done`)."""
    if row is None:
        return False
    if row.status in RENDERED_STATES:
        return True
    return bool(task_id and row.status == JOB_PENDING and row.task_id == task_id
                and (row.output_summary or {}).get(PLANNED_FROM_KEY) in RENDERED_STATES)


def start(item, node_id: str = MAIN_NODE, *, process_key: str = '', kind: str = 'app',
          version: str = '', instance_key: str = '', settings_snapshot: dict | None = None,
          model_key: str = '', task_id: str = ''):
    """Le process PART : la ligne passe `RUNNING`, sa photo de réglages est prise, l'erreur et
    la sortie de l'exécution précédente sont effacées.

    La durée de l'exécution PRÉCÉDENTE survit sous `output_summary['previous_duration_s']`
    (c'est ce qui permet d'annoncer une durée pendant que le process tourne — repris de
    `pass_tracking.mark_started`), avec la TAILLE sur laquelle elle a été mesurée quand le
    process la déclare (`eta_size_s`) : sans elle, cette durée ne se met pas à l'échelle d'un
    run de taille différente — mesuré le 2026-10-04, quand les passes du cam_analyzer, qui la
    déclarent, sont passées sur ces lignes.
    """
    previous = line(item, node_id, instance_key)
    summary = {}
    if previous is not None and previous.duration_s:
        summary['previous_duration_s'] = previous.duration_s
        size = (previous.output_summary or {}).get(ETA_SIZE_KEY)
        if size:
            summary[ETA_SIZE_KEY] = size
        # Le chargement que cette durée comprenait (`LOAD_KEY`) la suit : sans lui, le TRAVAIL de
        # l'exécution précédente ne se relit plus pendant que celle-ci tourne (2026-12-23).
        load = (previous.output_summary or {}).get(LOAD_KEY)
        if load:
            summary[PREVIOUS_LOAD_KEY] = load
    return _write(item, node_id, instance_key, {
        'process_kind': kind,
        'process_key': process_key or item._meta.app_label,
        'process_version': version,
        'status': JOB_RUNNING,
        'settings_snapshot': dict(settings_snapshot or {}),
        'model_key': model_key or '',
        'output_ref': '',
        'output_summary': summary,
        'started_at': timezone.now(),
        'finished_at': None,
        'duration_s': None,
        'error_message': '',
        'task_id': task_id or '',
    })


def await_resources(item, node_id: str = MAIN_NODE, *, process_key: str = '',
                    instance_key: str = '', task_id: str = ''):
    """Le tour du process est venu, la VRAM libre ne suffit pas : la ligne le dit, sans effacer
    ce que l'exécution précédente avait rendu."""
    existing = line(item, node_id, instance_key)
    defaults = {'status': JOB_AWAITING_RESOURCES, 'error_message': '', 'task_id': task_id or ''}
    if existing is None:
        defaults['process_key'] = process_key or item._meta.app_label
    return _write(item, node_id, instance_key, defaults)


def resume(item, node_id: str = MAIN_NODE, *, instance_key: str = '', waited_s: float = 0.0):
    """La ligne qui attendait (`await_resources`) REPREND dans la même exécution : `RUNNING`, son
    départ reculé de l'attente — sa durée reste celle du travail, y compris ce qui a été fait avant
    d'attendre (un méta-process dont le deuxième membre attend sa place). Une ligne qui n'attend plus
    (arrêtée entre-temps) n'est pas touchée."""
    from datetime import timedelta
    existing = line(item, node_id, instance_key)
    if existing is None or existing.status != JOB_AWAITING_RESOURCES:
        return existing
    defaults = {'status': JOB_RUNNING}
    if existing.started_at:
        defaults['started_at'] = existing.started_at + timedelta(seconds=max(0.0, float(waited_s)))
    return _write(item, node_id, instance_key, defaults)


def follow_wait(item, node_id: str = MAIN_NODE, *, task_id: str = '', on_change=None):
    """Le `on_wait(attend)` d'un calcul qui attend sa place SANS rendre son worker
    (`resource_governor.cpu_place`) : la ligne du process dit l'attente, puis reprend. La card, elle,
    reste « en cours » — la règle de l'attente d'un service (`task_skeleton`, `ServiceNotReady`) —, et
    ne propose donc pas de libérer la carte graphique. `on_change(attend)` : ce que l'appelant ajoute
    aux deux bascules (la console d'une card, l'état d'un nœud du canvas)."""
    import time
    since = []

    def told(waiting: bool) -> None:
        if waiting == bool(since):
            return
        if waiting:
            since.append(time.monotonic())
            safely(await_resources, item, node_id, task_id=task_id)
        else:
            safely(resume, item, node_id, waited_s=time.monotonic() - since.pop())
        if on_change is not None:
            on_change(waiting)

    return told


def succeed(item, node_id: str = MAIN_NODE, *, instance_key: str = '', output_ref: str = '',
            output_summary: dict | None = None, model_key: str | None = None,
            process_key: str = '', settings_snapshot: dict | None = None):
    """Le process a RENDU son résultat : `SUCCESS`, durée mesurée depuis `start`.

    `settings_snapshot` : la photo des réglages surveillés À LA FIN du process, quand l'appelant
    la donne — elle remplace celle du départ. Une glu peut AJUSTER un réglage qu'elle surveille
    (le composer plafonne la durée à ce que le modèle sait rendre) : gardée telle qu'au départ,
    la photo rendrait le process périmé par son propre résultat (mesuré le 2026-10-03)."""
    existing = line(item, node_id, instance_key)
    now = timezone.now()
    summary = dict((existing.output_summary or {}) if existing else {})
    summary.update(output_summary or {})
    defaults = {'status': JOB_SUCCESS, 'finished_at': now, 'error_message': '',
                'output_ref': output_ref or '', 'output_summary': summary}
    if existing is not None and existing.started_at:
        defaults['duration_s'] = round((now - existing.started_at).total_seconds(), 2)
    if existing is None:
        # `start` n'a pas été appelé (chemin d'exécution ancien) : la ligne naît terminée.
        defaults.update({'process_key': process_key or item._meta.app_label, 'started_at': now})
    if model_key is not None:
        defaults['model_key'] = model_key
    if settings_snapshot is not None:
        defaults['settings_snapshot'] = dict(settings_snapshot)
    return _write(item, node_id, instance_key, defaults)


def output_lost(row) -> bool:
    """La ligne désigne une sortie FICHIER (`output_ref`, relatif à `MEDIA_ROOT`) que le disque ne
    porte plus — une sortie PERDUE, pas une sortie jamais gardée (`output_ref` vide). Commun à
    tout monde qui écrit ses lignes : une card (`AppPipeline` : rejouée par `steps_to_run`, dite
    par la bande des process), un nœud du studio (`run_results`). Une sortie perdue ne périme pas
    son aval (`_fingerprints_changed`) : elle se dit et se rejoue (2026-10-27)."""
    if row is None or not row.output_ref:
        return False
    from django.conf import settings

    from wama.common.utils.request_memo import file_exists
    return not file_exists(os.path.join(settings.MEDIA_ROOT, row.output_ref))


#: Ce que l'étape a APPLIQUÉ là où la card laisse le choix au modèle (`{réglage: valeur}`, 2026-12-04,
#: `process_pipeline.applied_settings`) — à côté du modèle employé, et gardé comme lui par une version.
EMPLOYED_KEY = 'employed'
#: Ce qu'une sortie de DÉTECTIONS a trouvé, par libellé (`{libellé: objets}`, 2026-11-19).
FOUND_KEY = 'found'
#: …et leurs objets rangés par cran de meilleure confiance (`detections.found_confidences`,
#: 2026-11-25) : la bande dit ce qui sera FLOUTÉ au seuil de la card, sans relire le document.
FOUND_CONF_KEY = 'found_conf'


def found_summary(output_type: str, output_ref: str):
    """`{FOUND_KEY: {libellé: objets}, FOUND_CONF_KEY: {libellé: {cran: objets}}}` d'une sortie
    dont le TYPE déclaré est `detections` — le document relu une fois, quand la ligne passe en
    succès (`task_skeleton._line_summary`) ; None pour un autre type, un fichier absent ou
    illisible. Commun à toute app qui rend des détections (images, vidéos, passages d'un texte)."""
    doc = _read_detections(output_type, output_ref)
    if doc is None:
        return None
    from wama.common.utils import detections
    return {FOUND_KEY: detections.objects_by_label(doc),
            FOUND_CONF_KEY: detections.found_confidences(doc)}


def found_by_label(output_type: str, output_ref: str):
    """`{libellé: nombre d'objets}` d'une sortie de détections (`found_summary`), ou None."""
    summary = found_summary(output_type, output_ref)
    return None if summary is None else summary[FOUND_KEY]


#: Les types de sortie dont le DOCUMENT se lit au commun (`typed_output`) — aujourd'hui les
#: détections ; un type neuf se déclare ici avec son lecteur, jamais dans une app.
TYPED_OUTPUTS = ('detections',)


def typed_output(output_type: str, output_ref: str):
    """Le DOCUMENT d'une sortie d'un type déclaré (`TYPED_OUTPUTS`), relative à `MEDIA_ROOT` — None
    pour un autre type, ou un fichier absent ou illisible. Lu par l'étape commune de fusion
    (`fusion_process`, 2026-12-21) pour le résultat de chaque variation."""
    return _read_detections(output_type, output_ref)


def _read_detections(output_type: str, output_ref: str):
    """Le document de détections d'une sortie de ce TYPE, ou None (autre type, fichier absent ou
    illisible)."""
    from wama.common.catalog.data_types import DataType
    if output_type != DataType.DETECTIONS or not output_ref:
        return None
    from django.conf import settings
    from wama.common.utils import detections
    try:
        return detections.read(os.path.join(settings.MEDIA_ROOT, output_ref))
    except (OSError, ValueError):
        return None


#: Les PROPRIÉTÉS qu'une sortie typée donne à lire (`Param.options_from`) : `{type: (propriété,
#: …)}`, chacune une fonction de `common/utils/detections` qui prend le document. Une propriété
#: neuve se déclare ici, jamais dans une app.
#: Les attributs d'une qualification (couleur, taille — `detection_attributes`, 2026-11-24)
#: se lisent comme les libellés : un réglage les choisit parmi ce qui a été qualifié.
#: `depth_meters` (2026-12-01, à la place des positions de 0 à 100 du 2026-11-28, elles-mêmes à la
#: place de `planes`) : où sont les objets en profondeur, en mètres — les repères d'un curseur de
#: plage (`interval`). Le même jour (décision (a) de Fabien) : `depth_positions` revient pour un
#: modèle qui ne mesure pas en mètres, et `depth_unit` dit laquelle des deux unités vaut pour le
#: document — ce que lit la VARIANTE du réglage (`Param.variants_from`).
#: `found_confidences` (2026-11-25) : les objets par cran de confiance, `{libellé: {cran: n}}` — ce
#: qui dit combien d'objets d'un libellé dépassent son seuil (« Ce qu'on floute » les compte).
OUTPUT_PROPERTIES = {'detections': ('labels', 'colors', 'sizes', 'depth_meters', 'depth_positions',
                                    'depth_unit', 'found_confidences', 'object_places')}


def output_property(output_type: str, output_ref: str, prop: str):
    """La propriété `prop` de la sortie `output_ref` (relative à `MEDIA_ROOT`) d'un type déclaré —
    une liste (un dictionnaire pour une propriété qui en est un), `[]` si ce type ne la déclare pas
    ou si le fichier manque."""
    if prop not in OUTPUT_PROPERTIES.get(output_type, ()):
        return []
    doc = _read_detections(output_type, output_ref)
    if doc is None:
        return []
    from wama.common.utils import detections
    value = getattr(detections, prop)(doc)
    return value if isinstance(value, dict) else list(value)


def found_rows(summary, thresholds=None) -> list:
    """Ce que la bande d'une card écrit de `summary[FOUND_KEY]` : `[{label, count}]`, les plus
    nombreux d'abord — vide sans rien de trouvé. `thresholds` (`(seuil commun, {classe: seuil})`,
    ceux que la card DÉCLARE, `process_pipeline.declared_thresholds`, 2026-11-25) : seuls les
    objets au-dessus du seuil de leur classe comptent — ce qui sera flouté, pas le bruit du
    plancher. Une ligne d'avant les crans de confiance garde son compte entier. Le libellé est le nom
    AFFICHÉ de la classe (`class_label`, 2026-12-03)."""
    from wama.common.services.model_coverage import class_label
    from wama.common.utils import detections
    steps = (summary or {}).get(FOUND_CONF_KEY)
    if thresholds is not None and steps is not None:
        found = detections.found_above(steps, thresholds[0], thresholds[1])
    else:
        found = (summary or {}).get(FOUND_KEY) or {}
    return [{'label': class_label(label), 'count': int(n)}
            for label, n in sorted(found.items(), key=lambda kv: (-int(kv[1]), kv[0]))]


def annotate(item, node_id: str = MAIN_NODE, *, instance_key: str = '', **values):
    """Ajoute `values` à ce que la ligne retient de sa sortie (`output_summary`), sans toucher à
    son état — ce qui se MESURE sur une sortie après coup (les mesures sans référence,
    `result_evaluation.run_checks`, 2026-10-22). Sans ligne : rien. `start` les efface, comme
    tout le résumé d'une exécution précédente."""
    existing = line(item, node_id, instance_key)
    if existing is None:
        return None
    summary = dict(existing.output_summary or {})
    summary.update(values)
    return _write(item, node_id, instance_key, {'output_summary': summary})


def fail(item, node_id: str = MAIN_NODE, message: str = '', *, instance_key: str = '',
         process_key: str = ''):
    """Le process a ÉCHOUÉ — le message est gardé sur la ligne ; la sortie précédente, elle,
    n'est pas effacée (un échec ne détruit rien)."""
    existing = line(item, node_id, instance_key)
    defaults = {'status': JOB_FAILURE, 'finished_at': timezone.now(),
                'error_message': str(message or '')[:2000]}
    if existing is None:
        defaults['process_key'] = process_key or item._meta.app_label
    return _write(item, node_id, instance_key, defaults)


def close_open(item, to_status: str = JOB_FAILURE, message: str = '') -> int:
    """Referme les lignes OUVERTES d'un élément qu'on arrête ou qu'on réconcilie : une tâche
    stoppée ou morte ne rendra plus rien, sa ligne ne doit pas rester « en cours ».

    Appelée par les écrivains d'état de `process_control` (`stop_instance`, réconciliations).
    Sans effet pour un élément sans ligne ouverte. Rend le nombre de lignes refermées.
    """
    return lines(item).filter(status__in=OPEN_STATES).update(
        status=to_status, finished_at=timezone.now(),
        error_message=str(message or '')[:2000], task_id='')


def forget(item) -> int:
    """Retire les lignes d'un élément qu'on SUPPRIME (une ligne sans élément ne se lit plus
    jamais). Rend le nombre de lignes retirées."""
    deleted, _detail = lines(item).delete()
    return deleted


#: Une ligne plus jeune que ce délai n'est jamais balayée : son élément peut naître dans une
#: transaction que le balayage ne voit pas encore.
ORPHAN_GRACE_SECONDS = 3600


def forget_orphans(*, dry_run: bool = False, chunk: int = 5000) -> dict:
    """Retire les lignes dont l'ÉLÉMENT n'existe plus (2026-10-28 : 1 366 mesurées ; Fabien : « si
    c'est sûr, il faut régler ça »). Le « 318 005 » du 27/10 était faux : un `distinct()` sans
    `order_by()` y faisait entrer le tri par défaut du modèle. `forget` n'est appelé qu'au retrait d'une card
    (`release_card_files`) : une suppression en cascade, le nettoyage des témoins du nocturne, une
    jumelle retirée laissaient les leurs. Rien ne les relit : une ligne est un ÉTAT adressé par son
    élément (`lines`, `lines_by_item`), pas un journal (`RunOutcome` l'est), et la seule lecture qui
    parcourt toute la table (`eta_estimator.relearn_lines_from_runs`) écarte une ligne sans élément.

    Par (app, type) : modèle introuvable → toutes ses lignes, sauf celles d'une jumelle encore au
    registre (`sandbox.sandbox_labels` — née après le démarrage de ce processus, elle n'y est pas
    chargée) ; sinon les lignes dont l'identifiant n'est plus en base, lu par le gestionnaire de
    BASE (un gestionnaire filtré ferait prendre un élément masqué pour un disparu). Un identifiant
    illisible est gardé, jamais deviné. Rend `{'orphans', 'deleted', 'by_type'}`.

    Le même balayage tient ce qu'une card AJOUTE à son pipeline (`PipelineExtension`, 2026-11-11) et
    ses ENTRÉES (`ElementInput`, 2026-11-25 — mesuré le jour même : sept lignes de témoins du
    nocturne survivaient à leurs cards) : même adressage, même raison — une ligne sans card ne se
    relit jamais. Seule la LIGNE s'oublie : son fichier n'est jamais effacé ici, il devient un
    fichier que plus rien ne désigne, comme celui d'une colonne quand une card part sans son retrait.

    Et ses VERSIONS (`ItemRevision`, 2026-12-02) : elles portent le contenu de ses résultats, qui ne
    doit pas survivre à une card partie par une cascade (compte supprimé, visiteur purgé). Elles sont
    rangées sous l'APP (`enhancer`, D1 du 2026-12-14 ; écrites avant, sous l'ancienne clé du domaine),
    que `_element_model` résout ; une app que
    ce processus ne connaît pas garde les siennes (`unknown_goes`) — une jumelle retirée emporte déjà
    ses versions (`app_sandbox`).

    Et les PISTES de ses réglages (`SettingTrack`, 2026-12-06) : même adressage, même raison. Et son
    HISTORIQUE (`CardGesture`, 2026-12-09), une fois sa table en base (`card_history.ready`).

    Et ses PARTAGES (2026-12-23, adressés par l'ÉTIQUETTE du modèle, `app.Modèle`), qu'une cascade
    ou un lot vidé en masse laisse : le rangement chez les destinataires (`ReceivedEntry`) part ;
    les accords (`ObjectGrant`) ne partent JAMAIS, ils se CLOSENT et restent comme trace
    (`access_requests.close_lines` — décision de Fabien et avis du concile du même jour : un litige
    ou une demande RGPD se lit sur eux), comptés à part (`closed`). Un modèle introuvable garde les
    siens : jamais deviné. Le CONSENTEMENT (`ShareConsent`) n'y entre pas : c'est une preuve."""
    from wama.common.models import (CardGesture, ElementInput, ItemRevision, ObjectGrant,
                                    PipelineExtension, ProcessRun, ReceivedEntry, SettingTrack)
    from wama.common.services import access_requests, card_history
    total = {'orphans': 0, 'deleted': 0, 'closed': 0, 'by_type': {}}
    swept = (ProcessRun, PipelineExtension, ElementInput, ItemRevision, SettingTrack)
    passes = [(model, {'unknown_goes': model is not ItemRevision})
              for model in swept + ((CardGesture,) if card_history.ready() else ())]
    passes += [(ReceivedEntry, {'unknown_goes': False, 'labelled': True}),
               (ObjectGrant, {'unknown_goes': False, 'labelled': True,
                              'narrow': access_requests.open_lines, 'close': access_requests.close_lines})]
    for model, how in passes:
        found = _forget_orphans_of(model, dry_run=dry_run, chunk=chunk, **how)
        for count in ('orphans', 'deleted', 'closed'):
            total[count] += found.get(count, 0)
        for key, n in found['by_type'].items():
            total['by_type'][key] = total['by_type'].get(key, 0) + n
    return total


def _element_model(app: str, object_type: str):
    """Le modèle d'élément désigné par `(app, type)` — `app` est une app Django, ou une clé de
    domaine qui déclare ce modèle (`enhancer.audio`). None s'il est introuvable ici."""
    from django.apps import apps

    from wama.common.utils.detail_registry import DetailRegistry
    try:
        return apps.get_model(app, object_type)
    except LookupError:
        model = (DetailRegistry.get(app) or {}).get('model')
        return model if model is not None and model.__name__ == object_type else None


def _forget_orphans_of(table, *, dry_run: bool, chunk: int, unknown_goes: bool = True,
                       labelled: bool = False, narrow=None, close=None) -> dict:
    """Le balayage de `forget_orphans` sur UNE table adressée comme `ProcessRun` — ou, `labelled`,
    par l'étiquette `app.Modèle` seule (`ObjectGrant`, `ReceivedEntry`). `unknown_goes` : les
    lignes d'un modèle introuvable partent (sauf celles d'une jumelle au registre). `close` : les
    orphelines ne partent pas, elles se CLOSENT par cette fonction (lignes → nombre clos), et
    `narrow` ne regarde que celles qui restent à clore — une ligne close ne se relit pas chaque nuit."""
    from datetime import timedelta

    from django.apps import apps as django_apps

    from wama.common.sandbox import sandbox_labels

    # L'âge d'une ligne : sa dernière écriture, ou sa naissance pour une table qui ne se réécrit pas
    # (`ElementInput` : une entrée remplacée est une ligne NOUVELLE).
    stamp = 'updated_at' if any(f.name == 'updated_at' for f in table._meta.get_fields()) \
        else 'created_at'
    old = table.objects.filter(
        **{f'{stamp}__lt': timezone.now() - timedelta(seconds=ORPHAN_GRACE_SECONDS)})
    if narrow is not None:
        old = narrow(old)
    twins = set(sandbox_labels())
    by_type, doomed = {}, []
    if labelled:
        groups = []
        for label in old.values_list('object_type', flat=True).distinct().order_by():
            try:
                model = django_apps.get_model(label)
            except (LookupError, ValueError):
                model = None
            groups.append((label.partition('.')[0], label, old.filter(object_type=label), model))
    else:
        groups = [(app, f'{app}.{object_type}', old.filter(app=app, object_type=object_type),
                   _element_model(app, object_type))
                  for app, object_type in old.values_list('app', 'object_type').distinct().order_by()]
    for app, key, rows, model in groups:
        if model is None:
            ids = (list(rows.values_list('pk', flat=True)) if unknown_goes and app not in twins else [])
        else:
            ids, pk_field = [], model._meta.pk
            object_ids = list(rows.values_list('object_id', flat=True).distinct().order_by())
            for start in range(0, len(object_ids), chunk):
                keys = {}
                for object_id in object_ids[start:start + chunk]:
                    try:
                        keys[object_id] = pk_field.to_python(object_id)
                    except Exception:
                        continue
                present = {str(pk) for pk in model._base_manager.filter(
                    pk__in=list(keys.values())).values_list('pk', flat=True)}
                gone = [oid for oid, key in keys.items() if str(key) not in present]
                if gone:
                    ids += list(rows.filter(object_id__in=gone).values_list('pk', flat=True))
        if ids:
            by_type[key] = len(ids)
            doomed += ids
    deleted = closed = 0
    if not dry_run:
        for start in range(0, len(doomed), chunk):
            rows = table.objects.filter(pk__in=doomed[start:start + chunk])
            if close is not None:
                closed += close(rows)
            else:
                deleted += rows.delete()[0]
    return {'orphans': len(doomed), 'deleted': deleted, 'closed': closed, 'by_type': by_type}


def safely(writer, *args, **kwargs):
    """Appelle un écrivain de ce module SANS jamais lever : le cycle de vie d'un traitement ne
    dépend pas de sa ligne. L'échec est DIT (avertissement au journal), jamais avalé.

    L'écriture est faite sous un point de sauvegarde : si elle échoue DANS une transaction de
    l'appelant (une vue d'arrêt, un lanceur), elle seule est annulée — sans cela PostgreSQL
    refuserait toutes les requêtes suivantes de cette transaction.
    """
    from django.db import transaction
    try:
        with transaction.atomic():
            return writer(*args, **kwargs)
    except Exception:
        logger.warning("[process_runs] %s : ligne d'exécution non écrite", writer.__name__,
                       exc_info=True)
        return None


# ── Durée d'un process (ETA par process) ─────────────────────────────────────────────────────
# Reprise TELLE QUELLE de `pass_tracking` (cam_analyzer, 2026-10-01), qui la tenait pour ses
# passes : le moteur commun a désormais des process dans sept apps.

#: Clé de `output_summary` qui porte la TAILLE sur laquelle la durée d'une ligne a été mesurée
#: (dans l'unité de l'ETA du process) — `start` la garde avec `previous_duration_s`.
ETA_SIZE_KEY = 'eta_size_s'
#: Clé de `output_summary` : les secondes de chargement de modèle VÉCUES par l'exécution
#: (`model_loads.window`, posée par le squelette) — sa durée moins elles est son TRAVAIL
#: (`last_duration(..., work_only=True)`) ; `start` la garde avec la durée précédente.
LOAD_KEY, PREVIOUS_LOAD_KEY = 'load_s', 'previous_load_s'


def row_eta_seconds(size, last_duration, last_size, learned_seconds):
    """Durée estimée d'un process : sa DERNIÈRE durée sur cet élément (le meilleur prédicteur
    d'une relance), mise à l'échelle si la taille a changé ; sinon l'appris du service commun ;
    sinon None — pas d'a priori générique, dont l'ordre de grandeur serait faux ici."""
    if not size:
        return None
    if last_duration:
        return float(last_duration) * (size / last_size) if last_size else float(last_duration)
    return float(learned_seconds) if learned_seconds else None


def last_duration(row, work_only: bool = False) -> tuple:
    """`(durée, taille)` de la dernière exécution connue d'une ligne : sa durée mesurée, sinon
    celle que `start` a gardée de l'exécution précédente ; la taille sur laquelle elle l'a été
    (`ETA_SIZE_KEY`), ou None. `(None, None)` sans ligne ni durée.
    `work_only` (2026-12-23) : son TRAVAIL seul, le chargement de modèle qu'elle a vécu retiré
    (`LOAD_KEY`) — None s'il ne reste rien."""
    if row is None:
        return None, None
    if isinstance(row, dict):         # une ligne déjà SÉRIALISÉE (panneau du cam_analyzer)
        summary = row.get('output_summary') or {}
        duration = row.get('duration_s')
    else:
        summary = row.output_summary or {}
        duration = row.duration_s
    load = summary.get(LOAD_KEY) if duration else summary.get(PREVIOUS_LOAD_KEY)
    duration = duration or summary.get('previous_duration_s')
    if work_only and duration and load:
        duration = (float(duration) - float(load)) if float(duration) > float(load) else None
    return duration, summary.get(ETA_SIZE_KEY)


def process_eta(spec, item):
    """L'ETA DÉCLARÉE d'un process pour cet élément (`ProcessSpec.eta`) : `(clé, taille, unité,
    modèle chargé, a priori de l'app)`, ou None — process sans déclaration, ou déclaration
    illisible (dite au journal, jamais levée : une estimation ne casse pas une vue).

    La fonction déclarée rend `(clé, taille, unité[, modèle chargé[, a priori]])` : les trois
    premiers sont ceux que la glu apprend (`record_run`) ; « modèle chargé » est ce que l'app SAIT
    de la résidence du modèle — absent ou None, le gouverneur tranche (`eta_estimator.pays_load`,
    2026-10-27 : il valait vrai par défaut, un modèle froid s'annonçait sans son chargement) ;
    l'a priori est le `fallback_seconds` de
    `eta_estimator.estimate` — l'estimation PROPRE à l'app avant tout apprentissage."""
    declared = getattr(spec, 'eta', None)
    if not declared:
        return None
    try:
        if isinstance(declared, str):
            from wama.common.catalog.function_catalog import resolve_impl
            declared = resolve_impl(declared)
        triplet = declared(item)
    except Exception:
        logger.warning("[process_runs] ETA du process « %s » illisible", spec.key, exc_info=True)
        return None
    if not triplet:
        return None
    key, size, unit = triplet[:3]
    return (key, size, unit, triplet[3] if len(triplet) > 3 else None,
            triplet[4] if len(triplet) > 4 else None)


def step_eta_seconds(spec, item, row, model_loaded=None, measured_only: bool = False) -> float | None:
    """Durée estimée d'UN process de la card : la règle de `row_eta_seconds` (sa dernière durée
    sur cet élément, mise à l'échelle, sinon l'appris), puis — démarrage à froid — l'a priori :
    celui de l'app quand elle le déclare, sinon celui du service commun (par modèle puis par
    domaine) — la règle de `eta_estimator.estimate`. Un process sans ETA déclarée ne vaut que sa
    dernière durée connue. `model_loaded` (2026-12-14) : force ce que l'app dit de la résidence du
    modèle — `True` pour le TRAVAIL seul, sans chargement : l'ordonnanceur de lot compte les
    changements de modèle à part (`batch_plan.switch_cost`), il ne les paie pas deux fois ; la
    dernière durée de l'étape se relit alors sans le chargement qu'elle a vécu (`LOAD_KEY`,
    2026-12-23 — elle le comprenait).
    `measured_only` (2026-12-23) : rien que du MESURÉ — None plutôt qu'un a priori, dont l'ordre de
    grandeur est faux ici (6 s par seconde de vidéo quand FastWan en a pris 300) : c'est ce que lit
    la durée max d'une étape (`task_skeleton`), qui a sa durée de repli pour l'inconnu.
    La dernière durée se relit sans son chargement dès que le modèle est RÉSIDENT — dit par
    l'appelant, ou à défaut par l'ETA que l'app déclare (2026-12-23, relecteur au contexte neuf :
    seul l'appelant comptait, et une app qui déclarait son modèle chargé relisait un chargement)."""
    eta = process_eta(spec, item)
    loaded = model_loaded if model_loaded is not None or eta is None else eta[3]
    last, last_size = last_duration(row, work_only=loaded is True)
    if eta is None:
        return float(last) if last else None
    key, size, unit, _declared, prior = eta
    from wama.model_manager.services.eta_estimator import estimate
    learned = estimate(key, size=size, unit=unit, model_loaded=loaded, fallback_seconds=0.0)
    seconds = row_eta_seconds(size, last, last_size, learned)
    if seconds is None and not measured_only:
        seconds = estimate(key, size=size, unit=unit, model_loaded=loaded,
                           fallback_seconds=prior) or None
    return seconds


def step_load_seconds(spec, item) -> float | None:
    """Ce que dure, APPRIS, un chargement du modèle d'un process (`eta_estimator.switch_seconds`,
    mesuré par l'enveloppe des backends), ou None — jamais mesuré, ou process sans ETA déclarée. Le
    garde-temps du squelette en juge un chargement qui ne finirait pas (2026-12-23)."""
    eta = process_eta(spec, item)
    if eta is None:
        return None
    key, _size, unit = eta[:3]
    from wama.model_manager.services.eta_estimator import switch_seconds
    return switch_seconds(key, unit, measured_only=True)[0] or None


def launch_steps(pipeline, item, rows) -> list:
    """Les process que joue le lancement EN COURS d'une card, dans l'ordre : ceux que `plan` a
    marqués de sa tâche ; avant qu'il ne tourne (ou sans lancement ouvert), ceux que `steps_to_run`
    retiendrait. `rows` : `pipeline.rows(item)`. Lève `ValueError` comme `steps_to_run`. Ce que
    lisent la durée du lancement (`launch_eta`) et l'ordonnanceur de lot (`batch_plan`)."""
    task_id = getattr(item, 'task_id', '') or ''
    if task_id and getattr(item, 'status', None) in OPEN_STATES:
        planned = [spec for spec in pipeline.ordered()
                   if spec.key in rows and rows[spec.key].task_id == task_id]
        if planned:
            return planned
    return pipeline.steps_to_run(item, pipeline.requested_model(item))


def launch_eta(item) -> float | None:
    """Durée TOTALE estimée du lancement d'une card à process : la somme de ses process — ceux
    que CE lancement joue (`plan` les a marqués de sa tâche ; avant qu'il ne tourne, ceux que
    `steps_to_run` retiendrait). Un process déjà rendu pendant ce lancement compte sa durée
    MESURÉE. C'est un total, la graine de `WamaEta` (`seedSeconds`) : le front le ramène au
    restant par la progression de la card, que le squelette pondère des mêmes process (`share`).

    None quand l'app n'a pas de pipeline, qu'aucun de ses process ne déclare d'ETA (la vue garde
    alors l'estimation de l'app, `make_progress_views(eta_for=…)`), ou que rien n'est estimable."""
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(item)
    if pipeline is None or not any(getattr(spec, 'eta', None) for spec in pipeline.specs):
        return None
    rows = pipeline.rows(item)
    task_id = getattr(item, 'task_id', '') or ''
    try:
        planned = launch_steps(pipeline, item, rows)
    except ValueError:
        return None
    total = 0.0
    for spec in planned:
        row = rows.get(spec.key)
        if (row is not None and task_id and row.task_id == task_id
                and row.status == JOB_SUCCESS and row.duration_s):
            total += float(row.duration_s)
            continue
        total += step_eta_seconds(spec, item, row) or 0.0
    return total if total > 0 else None


# ── Péremption (point 4.3) ───────────────────────────────────────────────────────────────────

MISSING_FINGERPRINT = 'missing:'


def _fingerprints_changed(taken, now) -> bool:
    """Les empreintes d'amont ont-elles changé ? Une sortie ABSENTE aujourd'hui (empreinte
    `missing:…`, `process_pipeline.output_fingerprint`) n'a pas d'empreinte : elle ne compte pas
    comme un changement. Seule une empreinte DIFFÉRENTE périme (décision de Fabien, 2026-10-27,
    après la perte de `media/` : 79 process étaient passés périmés pendant que leurs fichiers
    manquaient, et le restaurer à l'identique ne les rendait pas). Une sortie perdue se rejoue
    par `steps_to_run` (`output_lost`), pas par la péremption. Un amont qui n'est plus DANS la
    photo (process qui n'a plus lieu) reste un changement."""
    if not isinstance(taken, dict) or not isinstance(now, dict):
        return taken != now
    return any(
        not (isinstance(now.get(k), str) and now[k].startswith(MISSING_FINGERPRINT) and k in taken)
        and taken.get(k) != now.get(k)
        for k in set(taken) | set(now))


def _watched_changed(taken: dict, now: dict) -> bool:
    """Un réglage surveillé a-t-il changé entre la photo du lancement et aujourd'hui ?

    On compare les réglages surveillés AUX DEUX dates : un réglage ajouté à `watched` après le
    lancement (ou retiré) ne périme rien — il n'a pas changé, c'est la surveillance qui a changé.
    Sans cela, ajouter un réglage surveillé périmait d'un coup TOUTES les cards déjà rendues de
    l'app (2026-10-04 : la voix et les paroles du composer). Les clés en `@` (empreintes d'amont,
    `process_pipeline.UPSTREAM_KEY` ; réglages du nœud d'un process ajouté par la card,
    `process_pipeline.NODE_KEY`, 2026-11-11 ; coupe d'une entrée reçue coupée,
    `process_pipeline.CUT_KEY`, 2026-11-29) ne sont pas des champs de l'élément : elles se
    comparent toujours, une sortie absente exceptée (`_fingerprints_changed`). Une photo VIDE
    (ligne d'avant les photos) garde la règle d'origine."""
    if not taken:
        return taken != now
    keys = (set(taken) & set(now)) | {k for k in set(taken) | set(now) if k.startswith('@')}
    return any(_fingerprints_changed(taken.get(k), now.get(k)) if k.startswith('@')
               else taken.get(k) != now.get(k) for k in keys)


def stale_nodes(states: dict, depends_on: dict, snapshots: dict | None = None,
                current: dict | None = None, kept: dict | None = None) -> set:
    """Nœuds à passer `STALE`, parmi ceux qui sont en `SUCCESS`.

    `states`     : `{nœud: état}` — l'état connu de chaque nœud (absent = jamais lancé) ;
    `depends_on` : `{nœud: [amonts]}` — le graphe du pipeline ;
    `snapshots`  : `{nœud: photo prise au lancement}` ; `current` : `{nœud: réglages surveillés
                   aujourd'hui}`. Un nœud absent de `current` ne surveille rien ;
    `kept`       : `{nœud: {amonts}}` — les amonts PÉRIMÉS sur lesquels le nœud a été rendu avec
                   l'accord de l'utilisateur (« ne pas rejouer », `process_pipeline.KEPT_KEY`) :
                   leur péremption ne se propage pas à lui (décision de Fabien du 2026-12-24).
                   Un amont en échec ou jamais lancé le périme toujours, et la sortie d'un amont
                   rejoué le périme par la cause 1 (son empreinte est dans la photo).

    Deux causes, dans cet ordre (repris de `pass_tracking.recompute_stale`) :
      1. un réglage SURVEILLÉ a changé depuis le lancement ;
      2. un amont est périmé, en échec ou n'a jamais tourné — la péremption se propage en
         cascade jusqu'à point fixe.
    Un process en échec, en cours ou jamais lancé n'est pas « périmé » : il n'a rien rendu.
    """
    snapshots, current, kept = snapshots or {}, current or {}, kept or {}
    live = dict(states)
    stale = set()
    for node, state in live.items():
        if state == JOB_SUCCESS and node in current and _watched_changed(snapshots.get(node) or {},
                                                                        current[node]):
            stale.add(node)
            live[node] = JOB_STALE
    changed = True
    while changed:
        changed = False
        for node, state in list(live.items()):
            if state != JOB_SUCCESS:
                continue
            for upstream in depends_on.get(node, ()):
                if live.get(upstream) == JOB_STALE and upstream in kept.get(node, ()):
                    continue
                if live.get(upstream) in (None, JOB_STALE, JOB_FAILURE):
                    stale.add(node)
                    live[node] = JOB_STALE
                    changed = True
                    break
    return stale


def mark_stale(item, node_ids) -> int:
    """Passe `STALE` les lignes `SUCCESS` des nœuds donnés. Rend le nombre de lignes changées."""
    node_ids = list(node_ids)
    if not node_ids:
        return 0
    return lines(item).filter(node_id__in=node_ids, status=JOB_SUCCESS).update(status=JOB_STALE)


def mark_settled(item, node_ids) -> int:
    """L'inverse : les lignes `STALE` de ces nœuds, redevenues à jour (`AppPipeline.settle_back`)."""
    node_ids = list(node_ids)
    if not node_ids:
        return 0
    return lines(item).filter(node_id__in=node_ids, status=JOB_STALE).update(status=JOB_SUCCESS)


# ── Agrégation (point 4.4) ───────────────────────────────────────────────────────────────────

def aggregate(processes) -> str:
    """État d'une CARD déduit de ses process — la règle du point 4.4, validée telle quelle le
    2026-09-17.

    `processes` : une suite de `(état, degré)` pour chaque process ACTIVÉ du pipeline (un
    `optional` désactivé n'y figure pas ; un process jamais lancé y figure en `PENDING`).

      un process en cours                     → `RUNNING`
      sinon un process en attente de VRAM     → `AWAITING_RESOURCES`
      sinon un process REQUIS en échec        → `FAILURE`
      sinon au moins un process périmé        → `STALE`
      sinon tous les process en succès        → `SUCCESS`
      sinon (rien à lancer, reste à lancer)   → `PENDING`

    ⚠ Un process OPTIONNEL en échec ne rend pas la card `FAILURE` (la règle ne le dit que du
    requis) mais l'empêche d'être `SUCCESS` : elle reste `PENDING`, « reste à compléter » —
    c'est le cas que le transcriber avalait (résumé en échec, élément en succès).
    """
    processes = [(state, degree) for state, degree in processes]
    states = [state for state, _degree in processes]
    if JOB_RUNNING in states:
        return JOB_RUNNING
    if JOB_AWAITING_RESOURCES in states:
        return JOB_AWAITING_RESOURCES
    if any(state == JOB_FAILURE and degree == REQUIRED for state, degree in processes):
        return JOB_FAILURE
    if JOB_STALE in states:
        return JOB_STALE
    if states and all(state == JOB_SUCCESS for state in states):
        return JOB_SUCCESS
    return JOB_PENDING
