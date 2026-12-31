"""
Le registre des passes du cam_analyzer et leur suivi — sur les LIGNES D'EXÉCUTION COMMUNES
(`common.ProcessRun`, `common/services/process_runs.py`, ROUTE §10.6 4.1) depuis le 2026-10-04.

Une passe est PÉRIMÉE (`STALE`) quand la photo des réglages prise à son lancement ne correspond
plus au profil, ou qu'un amont est périmé, en échec ou absent : la péremption descend en cascade
vers l'aval, ligne par ligne (passe × caméra).
"""
from __future__ import annotations

import logging
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

# ── LE REGISTRE DES PASSES — déclaration UNIQUE du pipeline (2026-09-07) ──────────────
# Avant ce registre, le même graphe était écrit SIX fois : `PassType.choices` (models),
# `_WATCHED`, `_STAGE`, `_DEPENDS_ON`, `_PER_CAMERA_PASSES` (ici), la liste `order` en dur de
# `get_passes_status`, et `views.run_passes.dispatch_map`. Six copies qui ne pouvaient que
# diverger (`depth`/`depth_calc` avaient un étage mais aucune dépendance déclarée). Patron :
# `features.FEATURES` — un registre, des dérivés. Les LIBELLÉS y sont aussi depuis le 2026-10-04
# (`label`, le champ du `ProcessSpec` commun) : `PassType` est parti avec `AnalysisPass`.
#
# C'est aussi la marche ① vers D13 (`WAMA_DATA_WORLD §9undecies.2`, tranchée le 24/08) : les
# passes sont déjà des `FunctionSpec` app-bound (`function_specs.py`) ; ce registre S'EXPORTE en
# manifeste `pipeline` à nœuds `function` depuis le 2026-09-09 (`pipeline_manifest()` ci-dessous —
# corrigé le 2026-09-15, la mention « quand le kind les acceptera » était périmée).
# Ce registre et l'ex-`AnalysisPass` ont été le MODÈLE du moteur commun de pipeline (photo des
# réglages, péremption STALE, cascade, lancement ciblé) — WAMA_APP_GENERATION_ROUTE.md §10.6 ; ils
# en sont devenus des UTILISATEURS (`Pass` = `ProcessSpec`, lignes = `ProcessRun`).
#
# Champs (outre `key`, `label`, `depends_on`, `watched`, `gpu`, `function` du `ProcessSpec`) :
#   label       libellé du panneau (ex-`AnalysisPass.PassType`, repris mot pour mot) ;
#   stage       'analyse' (perception : REGARDE les images, GPU) | 'calcul' (DÉRIVE des données
#               stockées, CPU, rejouable) — scinde le volet droit et pilote les ▶ d'étage ;
#   depends_on  amont dont la péremption (STALE/FAILED/absent) se propage à cette passe, et
#               ordre de la chaîne de lancement ;
#   watched     paramètres du PROFIL dont le changement rend la passe STALE (yolo_detect ne
#               surveille PAS target_classes/confidence : l'inférence stocke tout à conf ≥ 0,10,
#               le filtre est à la lecture) ;
#   per_camera  une ligne par caméra dans le panneau (et une passe par caméra en base) ;
#   task        attribut de `cam_analyzer.tasks` dispatché SEUL par `run_passes` — '' quand la
#               passe est portée par `process_session_task` (yolo/yolopv2/lane_events/distance
#               y sont enchaînés) ou synchrone (`intersection_windows`, `extraction` = panneau
#               RTMaps) ;
#   gpu         charge GPU (un ▶ d'étage Analyse le dit à l'utilisateur ; le ▶ Calculs jamais) ;
#   function    clé `FUNCTION_CATALOG` de la passe quand elle diffère de `cam_analyzer.<key>`
#               (`depth` → `cam_analyzer.depth_analysis`) — c'est le nœud `function` que le
#               registre devient au manifeste `pipeline` (D13, `pipeline_manifest()` ci-dessous) ;
#   eta_size    TAILLE de la passe pour l'ETA (unité `video_sec`, service commun
#               `eta_estimator`) : 'analysed' (secondes de vidéo analysées — de la caméra pour une
#               passe par caméra, la plus longue sinon), 'windows' (durée cumulée des fenêtres
#               d'intersection), 'video' (vidéo entière). ETA PAR PROCESS, clé `cam_analyzer:<passe>`
#               (ROUTE §10.6, 4.5 — ce registre est une des pièces du moteur commun) ;
#   scope_readers fonctions que la tâche appelle pour CHOISIR les images qu'elle traite, jamais ce
#               qu'elle y calcule (`crossing_view_spans` de SAM3 : la pose de la navette et la géométrie des
#               caméras disent où un passage piéton est en vue) — les bascules qu'elles lisent ne
#               périment pas la passe ; lu par la garde `tests_feature_scopes` (2026-12-24) ;
#   on_demand   passe lancée SEULEMENT quand on la nomme (son ▶, la sélection) — jamais par un
#               ▶ d'étage, « Compléter les passes » ni « Tout relancer » : une branche hors de
#               l'analyse (l'anonymisation pour l'affichage, des heures de GPU) ne part pas parce
#               qu'elle n'a jamais été jouée.
from dataclasses import dataclass, field as _field

from wama.common.services.process_pipeline import ProcessSpec


@dataclass(frozen=True)
class Pass(ProcessSpec):
    """Une passe EST un `ProcessSpec` du moteur commun (`common/services/process_pipeline.py`) —
    aligné le 2026-10-03, ROUTE §10.6 étape ③ : ce registre en était le MODÈLE, il en devient un
    utilisateur. `key`, `depends_on`, `watched`, `gpu` et `function` sont les champs communs ;
    s'y ajoutent ceux qui sont propres au cam_analyzer (étage, passe par caméra, tâche Celery
    dispatchée seule, taille pour l'ETA)."""
    stage: str = 'analyse'
    per_camera: bool = False
    task: str = ''
    eta_size: str = 'analysed'
    on_demand: bool = False
    scope_readers: tuple = ()

    @property
    def function_key(self) -> str:
        return self.function or f'cam_analyzer.{self.key}'


PASSES: tuple = (
    # ── ANALYSE (perception) ────────────────────────────────────────────────────
    Pass('extraction', label='Extraction RTMaps', stage='analyse', eta_size='video'),
    Pass('intersection_windows', label="Fenêtres d'intersection", stage='analyse', depends_on=('extraction',), watched=('intersections',),
         eta_size='video'),
    Pass('yolo_detect', label='Détection YOLO', stage='analyse', depends_on=('extraction',),
         watched=('model_path', 'iou_threshold', 'tracker'), per_camera=True, gpu=True),
    Pass('yolopv2_lanes', label='Drivable + lanes (YOLOPv2)', stage='analyse', depends_on=('extraction',),
         watched=('road_model_path',), per_camera=True, gpu=True),
    Pass('sam3_markings', label='Marquages SAM3', stage='analyse', depends_on=('extraction', 'intersection_windows'),
         watched=('sam3_markings_enabled', 'sam3_markings_prompts', 'sam3_as_road_fallback', 'sam3_fps'),
         per_camera=True, task='analyze_sam3_only_task', gpu=True, eta_size='windows',
         scope_readers=('crossing_view_spans',)),
    # Profondeur (Depth Pro) : lit les bbox (profondeur de contact) → dépend de la détection.
    Pass('depth', label='Profondeur (monoculaire)', stage='analyse', depends_on=('yolo_detect',), task='compute_depth_task', gpu=True,
         function='cam_analyzer.depth_analysis'),
    # Recalage ortho 2b (2026-09-28, ex-bouton du panneau Calibration seul) : REGARDE l'orthophoto
    # (SAM3, GPU + réseau) et l'apparie aux passages piétons caméra agrégés en monde
    # (`marking_world`). Elle les agrège ELLE-MÊME depuis le 2026-09-29 : elle dépendait de
    # `global_tracking` pour cela seul, et cette dépendance d'une ANALYSE envers un CALCUL
    # empêchait de chaîner les deux étages en sous-pipelines (ROUTE §10.6 3.4).
    Pass('ortho_recalage', label='Recalage ortho (passages piétons IGN, mesure)', stage='analyse', depends_on=('sam3_markings', 'intersection_windows'),
         task='compute_ortho_recalage_task', gpu=True, eta_size='windows'),
    # Anonymisation pour l'AFFICHAGE (2026-10-12, démonstrations publiques) : une BRANCHE — rien
    # ne la lit dans l'analyse, qui garde les vidéos d'origine. Les deux process de l'Anonymizer
    # (« Détection » puis « Floutage »), sur les fenêtres d'intersection seules ; l'image entière
    # est floutée ailleurs (`utils/display_anonymization.py`).
    Pass('anonymize_detect', label='Anonymisation — détection (affichage)', stage='analyse',
         depends_on=('extraction', 'intersection_windows'),
         watched=('anonymize_classes', 'anonymize_quality'), per_camera=True,
         task='compute_anonymize_detect_task', gpu=True, eta_size='windows', on_demand=True),
    # Le seuil du floutage (2026-10-26), par classe depuis le 2026-10-28 (`anonymize_floors`,
    # dérivé), ne périme que le floutage : la détection garde tout. Ses finitions aussi
    # (`anonymize_blur_look`, 2026-10-29).
    Pass('anonymize_blur', label='Anonymisation — floutage (affichage)', stage='analyse',
         depends_on=('anonymize_detect',),
         watched=('anonymize_min_confidence', 'anonymize_floors', 'anonymize_blur_look'),
         per_camera=True,
         task='compute_anonymize_blur_task', eta_size='video', on_demand=True),
    # Contours des objets (2026-12-18) : le modèle de segmentation repassé sur les images DÉJÀ
    # détectées, le contour accroché à chaque détection — pour une session détectée avant que
    # l'extraction garde les contours, sans relancer la détection (qui efface tout l'aval).
    # À la demande : des heures de GPU, et rien ne la lit encore.
    Pass('object_contours', label='Contours des objets (segmentation)', stage='analyse',
         depends_on=('yolo_detect',), watched=('model_path',), per_camera=True,
         task='compute_object_contours_task', gpu=True, on_demand=True),
    # Raccords visuels des pistes (2026-12-31) : relit les vidéos aux deux bouts des pistes coupées et raccorde celles
    # qui se suivent et se ressemblent ; servis au tracking sous ⚑ visual_track_links (défaut OFF), sans dépendance
    # déclarée de lui vers elle — même raison que `lane_map_recalage`. Ni détection effacée, ni détection modifiée.
    Pass('visual_track_links', label='Raccords visuels des pistes', stage='analyse', depends_on=('yolo_detect',),
         task='compute_visual_track_links_task', gpu=True, eta_size='video', on_demand=True),
    # ── CALCUL (dérivation, CPU, rejouable) ─────────────────────────────────────
    Pass('lane_events', label='Évènements de voie', stage='calcul', depends_on=('yolo_detect', 'yolopv2_lanes'),
         task='compute_lane_events_task'),
    Pass('temporal_segments', label='Segments temporels', stage='calcul', depends_on=('yolo_detect', 'intersection_windows'),
         watched=('target_classes', 'confidence'), task='compute_temporal_segments_task'),
    Pass('distance', label='Distance / vitesse / TTC', stage='calcul', depends_on=('lane_events',), task='compute_distance_task'),
    # ORDRE DES MESURES D'AMONT (2026-12-29, demande de Fabien : « que chaque calcul utilise les bonnes données
    # au bon moment ») — chacune lit la précédente : la focale, puis la rotation vue (qui se compte en pixels
    # de cette focale), puis le plan de sol, puis le recalage sur la voie (qui projette par ce plan). Le
    # recalage était déclaré le premier : « ▶ Calculs » le jouait sur la focale et le plan d'AVANT. Seul
    # l'ordre change, aucune dépendance de plus (même raison que `lane_map_recalage`) ; gardé par
    # `tests_pass_registry`.
    # Champ des caméras MESURÉ (2026-09-30) : relit les VIDÉOS avant/arrière (CPU, OpenCV) aux
    # virages de la trace. Appliqué sous ⚑ measured_camera_fov (défaut OFF) — pas de dépendance
    # déclarée depuis l'aval, même raison que `lane_map_recalage`.
    Pass('camera_intrinsics', label='Champ et orientation des caméras (mesurés)', stage='calcul', depends_on=('extraction',),
         task='compute_camera_intrinsics_task', eta_size='video'),
    # Cap VISUEL (2026-09-30) : rotation vue par la caméra avant quand la navette roule — exige la
    # focale mesurée. Appliquée au filtre navette sous ⚑ visual_heading (défaut OFF).
    Pass('visual_yaw', label='Cap visuel (rotation vue par la caméra avant)', stage='calcul', depends_on=('camera_intrinsics',), task='compute_visual_yaw_task',
         eta_size='video'),
    Pass('depth_calc', label='Calculs profondeur (plan de sol / distances)', stage='calcul', depends_on=('depth',), task='compute_depth_calc_task'),
    # Recalage voie + carte (2026-09-28) : lit les lignes YOLOPv2 et la BD TOPO (réseau IGN),
    # écrit une correction de POSE navette — déclarée AVANT le tracking pour que le ▶ Calculs
    # la joue avant lui (ordre topologique stable). Pas de dépendance déclarée du tracking vers
    # elle : son effet passe par ⚑ lane_map_recalage (OFF par défaut) ; en faire une amont
    # rendrait PÉRIMÉ le tracking de toute session qui ne l'a jamais jouée.
    Pass('lane_map_recalage', label='Recalage voie + carte (latéral + cap navette)', stage='calcul', depends_on=('yolopv2_lanes',),
         task='compute_lane_map_recalage_task'),
    # Contrôle des caméras (2026-12-20, diagnostic de la caméra droite) : chaque caméra confrontée
    # par ses passages SAM3 aux passages de l'orthophoto, par portée, sous la pose GPS et la pose
    # recalée par la voie ; ses amonts sont ce qu'elle confronte. Une MESURE, que lisent la correction
    # ortho sous ⚑ abeam_anchors (2026-12-23) et, sous ⚑ marking_pitch, le tracking, les dimensions et le
    # TTC/PET (son tangage par la longueur des bandes) : déclarée AVANT la correction pour que le ▶ Calculs
    # joue la mesure d'abord — sans dépendance déclarée, même raison que `lane_map_recalage` (elle
    # périmerait l'aval de toute session qui n'a jamais joué le contrôle, bascules éteintes comprises).
    Pass('marking_control', label='Contrôle des caméras (passages piétons IGN)', stage='calcul',
         depends_on=('sam3_markings', 'ortho_recalage', 'lane_map_recalage'),
         task='compute_marking_control_task', eta_size='windows'),
    # Correction ortho (calcul pur + masque satellite BD TOPO) : ancres tirées de la MESURE
    # `ortho_recalage` (ou, sous ⚑ abeam_anchors, du contrôle ci-dessus), appliquées par
    # ⚑ ortho_correction. Avant le tracking, même raison que `lane_map_recalage` (et même absence de
    # dépendance déclarée du tracking vers elle).
    Pass('ortho_correction', label='Correction de trajectoire ortho (ancres)', stage='calcul', depends_on=('ortho_recalage',),
         task='compute_ortho_correction_task', eta_size='windows'),
    # Relief du sol (2026-12-31) : altitudes IGN de la zone du parcours, téléchargées une fois (réseau) et
    # servies sous ⚑ ground_relief (défaut OFF). Avant le tracking, sans dépendance déclarée de lui vers elle —
    # même raison que `lane_map_recalage`. `on_demand` : hors de France elle échoue, et rien ne la lit bascule
    # éteinte ; elle ne part que nommée. AVANT les dimensions des objets, qui la lisent.
    Pass('ground_relief', label='Relief du sol (altitudes IGN)', stage='calcul', depends_on=('extraction',),
         task='compute_ground_relief_task', on_demand=True),
    # Dimensions des objets (2026-12-18, `CHAINE §[E]` 3bis) : hauteur RÉELLE de chaque objet apprise
    # de près contre la projection sol, servie sous ⚑ object_dimensions. Avant le tracking, sans
    # dépendance déclarée de lui vers elle — même raison que `lane_map_recalage`. `on_demand` : l'A/B
    # du banc n'a montré aucun gain (CHANGELOG 2026-12-18) et sa table pèse ~110 Ko dans `config`,
    # servie à chaque ouverture de session — elle ne part que nommée, le temps des essais.
    Pass('object_dimensions', label='Dimensions des objets (hauteur réelle)', stage='calcul',
         depends_on=('yolo_detect', 'distance'), task='compute_object_dimensions_task', on_demand=True),
    # `parked_zones` : centre et rayon « jamais garé » de chaque intersection (réglage DÉRIVÉ,
    # `_DERIVED_SETTINGS`, 2026-10-13)
    Pass('global_tracking', label='Tracking 360° (gids + trajectoires)', stage='calcul', depends_on=('yolo_detect', 'distance'),
         watched=('parked_zones',), task='compute_global_tracking_task'),
    Pass('indicators', label='Indicateurs (TTC/PET + insertions)', stage='calcul', depends_on=('global_tracking', 'distance'),
         task='compute_indicators_task'),
    Pass('conflicts', label='Conflits', stage='calcul', depends_on=('lane_events', 'distance'),
         task='compute_conflict_events_task'),
    # Tableaux par véhicule (2026-10-29) : insertions aux intersections et dépassements, une ligne
    # par véhicule — ce que les exports et le rapport relisent (`utils/vehicle_tables.py`).
    Pass('vehicle_tables', label='Tableaux par véhicule (insertions, dépassements)', stage='calcul',
         depends_on=('indicators', 'intersection_windows'), task='compute_vehicle_tables_task',
         eta_size='video'),
)

#: Ordre de DÉCLARATION = ordre d'affichage du panneau (ex-liste `order` de get_passes_status).
ORDER: tuple = tuple(p.key for p in PASSES)
_BY_KEY: dict = {p.key: p for p in PASSES}

# Dérivés — mêmes noms qu'avant pour les consommateurs existants (recompute_stale, views…).
_WATCHED: dict[str, list[str]] = {p.key: list(p.watched) for p in PASSES}
_STAGE: dict[str, str] = {p.key: p.stage for p in PASSES}
_DEPENDS_ON: dict[str, list[str]] = {p.key: list(p.depends_on) for p in PASSES}


def stage_keys(stage: str) -> list:
    """Clés des passes d'un étage, dans l'ordre de déclaration."""
    return [p.key for p in PASSES if p.stage == stage]


def dispatch_table():
    """{clé: tâche Celery} des passes que `run_passes` dispatche SEULES — dérivé de `task`.

    Import paresseux (les tâches importent des modèles) ; une clé dont l'attribut n'existe
    pas lève : mieux vaut casser au premier appel que dispatcher dans le vide.
    """
    from wama_lab.cam_analyzer import tasks as _tasks
    return {p.key: getattr(_tasks, p.task) for p in PASSES if p.task}


def pipeline_graph(stage: str = None) -> dict:
    """Le registre sous la forme CANVAS du Studio (`{nodes, links}`) : une passe = un nœud
    `function` (clé du catalogue), une dépendance = un lien. C'est la forme que `graph_to_body`
    traduit en manifeste et que le Studio sait charger (« UNE représentation, DEUX éditeurs »,
    `WAMA_DATA_WORLD §9undecies`). Le `process` d'un nœud porte ce qui est propre à la passe
    et n'existe pas dans le `FunctionSpec` : étage, par-caméra, GPU, paramètres surveillés.
    `stage` restreint à un ÉTAGE (sous-pipeline, ROUTE §10.6 3.4) : ses passes et ses seuls
    liens internes — les amonts de l'autre étage sont ses ENTRÉES, pas des nœuds."""
    from wama.common.manifests.builtin.pipeline import FUNCTION_NODE_PREFIX
    kept = [p for p in PASSES if stage is None or p.stage == stage]
    keys = {p.key for p in kept}
    # La DÉCLARATION de la passe sous `process`, ses valeurs de réglage sous `params` (vides : un
    # registre ne décide rien) — séparées le 2026-10-18 (ROUTE §10.6 3.2), comme les process d'app.
    nodes = [{'id': p.key, 'app': f'{FUNCTION_NODE_PREFIX}{p.function_key}', 'params': {},
              'process': {'stage': p.stage, 'per_camera': p.per_camera, 'gpu': p.gpu,
                          'watched': list(p.watched), 'task': p.task}}
             for p in kept]
    links = [{'from': d, 'to': p.key, 'to_port': None}
             for p in kept for d in p.depends_on if d in keys]
    return {'nodes': nodes, 'links': links}


#: Les pipelines déclarés par le registre : le complet et ses deux étages (ROUTE §10.6 3.4).
#: ⏳ Le complet deviendra DEUX nœuds `pipeline` chaînés (§10.6 3.1) : ce type de nœud existe
#: (`manifests/builtin/pipeline.NODE_KINDS`, relevé du 2026-12-26), le portage reste à faire.
PIPELINES = {
    'cam_analyzer': (None, 'Cam Analyzer — chaîne complète'),
    'cam_analyzer.analyse': ('analyse', "Cam Analyzer — analyse d'image (perception)"),
    'cam_analyzer.calcul': ('calcul', 'Cam Analyzer — calculs (dérivation)'),
}


def pipeline_manifest(key: str = 'cam_analyzer') -> dict:
    """Manifeste `pipeline` du registre sous la clé `key` (le complet ou un étage, cf.
    `PIPELINES`) — inscrit par `function_specs.py` (`register_pipeline_source`), exporté par
    `manifest_export --kind pipeline` vers `manifests/pipelines/`. Le nom compte les passes
    (il disait « 13 passes » en dur, 16 depuis le 2026-09-28)."""
    from wama.common.manifests.builtin.pipeline import graph_to_body
    stage, label = PIPELINES[key]
    body = graph_to_body(pipeline_graph(stage))
    what = ("étage ANALYSE (perception, GPU) puis CALCUL (dérivation CPU rejouable)" if stage is None
            else f"étage {stage.upper()} seul — ses amonts de l'autre étage sont ses entrées")
    return {
        'manifest_kind': 'pipeline',
        'key': key,
        'schema_version': '1.0',
        'name': f"{label} ({len(body['nodes'])} passes)",
        'description': f"Pipeline déclaré en code (`pass_tracking.PASSES`) : {what} ; chaque "
                       "passe est un nœud `function` du catalogue, chaque dépendance un lien.",
        'world': 'lab',
        'owner': None,
        'visibility': 'public',
        'projects': ['ENA'],
        'source': {'type': 'extract', 'ref': 'cam_analyzer.utils.pass_tracking:PASSES'
                                              + (f'[stage={stage}]' if stage else '')},
        'body': body,
    }


def calc_chain_key(session_id) -> str:
    """Clé de cache du verrou « une chaîne ▶ Calculs est en file ou en cours » pour cette session :
    posé par `views.run_passes` au lancement, retiré par `tasks.release_calc_chain_task` en fin de
    chaîne (ou sur erreur), expiré au pire après `CALC_CHAIN_TTL_S`. Mesuré le 2026-09-29 : deux
    clics à 19 s d'intervalle, la 1re chaîne attendant derrière une autre tâche du worker GPU —
    aucune passe « running » donc aucun refus, et deux chaînes entrelacées (chaque passe jouée
    deux fois)."""
    return f"cam_analyzer_calc_chain_{session_id}"


CALC_CHAIN_TTL_S = 4 * 3600


def topological_order(keys) -> list:
    """Sous-ensemble `keys` trié pour que tout amont précède son aval (Kahn, STABLE : à égalité,
    l'ordre de déclaration). Les amonts ABSENTS de `keys` sont ignorés — on ordonne ce qu'on
    lance, on ne complète pas la demande.

    Raison d'être (2026-09-07) : `run_passes` lançait les passes de calcul en PARALLÈLE (un
    `.delay()` chacune) alors que `_DEPENDS_ON` les ordonne — `conflicts` pouvait partir avant
    `distance`. Une chaîne Celery bâtie sur cet ordre corrige ça pour tous les appelants.
    """
    # Le tri est celui du COMMUN (`manifests.builtin.pipeline.topo_order`, qui a repris cet
    # algorithme le 2026-10-03) : un seul tri stable pour le canvas, les apps et ce registre.
    from wama.common.manifests.builtin.pipeline import topo_order
    wanted = [k for k in ORDER if k in set(keys)]
    graph = {'nodes': [{'id': k} for k in wanted],
             'links': [{'from': d, 'to': k} for k in wanted
                       for d in _DEPENDS_ON.get(k, []) if d in wanted]}
    try:
        return [node['id'] for node in topo_order(graph)]
    except ValueError:                          # cycle : impossible par construction, mais on
        return wanted                           # préfère un ordre dégradé à un lancement refusé


def _intersections_for_windows(profile):
    """Les intersections telles que les FENÊTRES les lisent : sans le rayon « garés », qui ne
    concerne que le tracking — sinon le changer périmait les fenêtres, et par cascade SAM3 et le
    recalage ortho (GPU). Une photo d'avant le 2026-10-13 ne porte pas ce rayon : elle reste égale."""
    return [{k: v for k, v in i.items() if k != 'parked_radius_m'} if isinstance(i, dict) else i
            for i in (getattr(profile, 'intersections', None) or [])]


def _parked_zones(profile, legacy=False):
    """Centre et rayon « jamais garé » de chaque intersection — la seule part du profil que le
    tracking lit dans ses intersections (`multicam_tracker`, `intersection_analyzer.parked_radius_m`).
    `legacy` : la règle d'avant le 2026-10-13, le rayon d'analyse pour tous."""
    from .intersection_analyzer import parked_radius_m
    return [[i.get('lat'), i.get('lon'),
             parked_radius_m({k: v for k, v in i.items() if k != 'parked_radius_m'} if legacy else i, 30.0)]
            for i in (getattr(profile, 'intersections', None) or []) if isinstance(i, dict)]


def _anonymize_floors(profile, legacy=False):
    """Seuil du floutage de chaque classe floutée (`display_anonymization.class_floors`).
    `legacy` : la règle d'avant le 2026-10-28, le seuil commun pour toutes les classes — un
    floutage plus ancien n'a connu que lui (et sa valeur est déjà dans la photo)."""
    from .display_anonymization import class_floors
    if legacy:
        default = float(getattr(profile, 'anonymize_min_confidence', 0.0) or 0.0)
        return {c: default for c in (getattr(profile, 'anonymize_classes', None) or [])}
    return class_floors(profile)


def _anonymize_blur_look(profile, legacy=False):
    """Finitions du floutage d'affichage (`display_anonymization.blur_look`) — elles ne viennent
    pas du profil mais du code, et un floutage fait avec d'autres est périmé.
    `legacy` : celles d'avant le 2026-10-29, le flou de l'Anonymizer à ses défauts."""
    from .display_anonymization import blur_look
    return {'style': 'anonymizer'} if legacy else blur_look()


#: Réglages surveillés DÉRIVÉS du profil : une passe ne surveille que la part d'un champ qu'elle lit.
_DERIVED_SETTINGS = {'intersections': _intersections_for_windows, 'parked_zones': _parked_zones,
                     'anonymize_floors': _anonymize_floors,
                     'anonymize_blur_look': _anonymize_blur_look}
#: Valeur qu'avait un réglage surveillé pour un calcul lancé AVANT qu'on le surveille. Sans elle, il
#: est absent de la photo, donc « inchangé » : le rayon garés posé à 15 m le 2026-10-13 ne périmait
#: pas un tracking du matin, et « Compléter les passes » ne l'aurait pas refait.
_LEGACY_SETTINGS = {'parked_zones': lambda profile: _parked_zones(profile, legacy=True),
                    'anonymize_floors': lambda profile: _anonymize_floors(profile, legacy=True),
                    'anonymize_blur_look': lambda profile: _anonymize_blur_look(profile, legacy=True)}


def _profile_snapshot(profile, watched_keys: list[str]) -> dict:
    """Capture the watched fields from the profile (dérivés compris, `_DERIVED_SETTINGS`)."""
    if profile is None:
        return {}
    return {k: (_DERIVED_SETTINGS[k](profile) if k in _DERIVED_SETTINGS else getattr(profile, k, None))
            for k in watched_keys}


# ── LIGNES D'EXÉCUTION COMMUNES (`ProcessRun`) — la SEULE trace des passes depuis le 2026-10-04 ──
# `AnalysisPass` a été le MODÈLE de la ligne d'exécution commune (`common.ProcessRun`,
# `common/services/process_runs.py`, ROUTE §10.6 4.1) ; les passes du Lab y sont passées PAR ÉTAPES
# (décision de Fabien) : (1) écriture en double, 2026-10-03 ; (2) historique repris puis lecteurs
# basculés, 2026-10-04 ; (3) `AnalysisPass` retiré et panneau au vocabulaire commun, 2026-10-04 —
# table sauvegardée avant sa suppression (CHANGELOG). Correspondance : élément = la SESSION, nœud =
# la passe, clé d'instance = la position de la caméra (vide pour une passe de niveau session),
# process = sa fonction du catalogue (`Pass.function_key`), photo des réglages = `settings_snapshot`.
# Les écritures sont DIRECTES (pas de `process_runs.safely`) : la ligne n'est plus une copie mais
# l'état même de la passe — une ligne qui ne s'écrit pas est une passe qui ne s'enregistre pas.

def instance_key(camera) -> str:
    """Clé d'instance d'une passe : la position de sa caméra, vide pour une passe de session."""
    return (getattr(camera, 'position', '') or '') if camera is not None else ''


def process_key(pass_type: str) -> str:
    """Process de la ligne commune : la fonction du catalogue de la passe."""
    spec = _BY_KEY.get(pass_type)
    return spec.function_key if spec is not None else f'cam_analyzer.{pass_type}'


def _common_runs():
    from wama.common.services import process_runs
    return process_runs


def mark_started(session, pass_type: str, profile=None, camera=None) -> None:
    """La passe PART : sa ligne passe `RUNNING`, avec la photo des réglages qu'elle surveille.

    `camera` : la passe est propre à cette caméra (détection, voies, SAM3) ; None = passe de
    session. La durée du run précédent survit au lancement (`previous_duration_s`, avec la taille
    sur laquelle elle a été mesurée) : c'est `process_runs.start` qui la garde."""
    from .features import read_by
    # + les bascules ⚑ que la passe LIT (`Feature.processes`) : les changer la périme
    snapshot = {**_profile_snapshot(profile, _WATCHED.get(pass_type, [])),
                **_switch_photo(read_by(session, pass_type))}
    _common_runs().start(session, pass_type, process_key=process_key(pass_type), kind='function',
                         instance_key=instance_key(camera), settings_snapshot=snapshot)


def mark_completed(session, pass_type: str, *, output_summary: dict | None = None,
                   camera=None) -> None:
    """La passe a RENDU : `SUCCESS`, durée mesurée depuis son départ (une passe terminée sans
    départ noté — chemin d'exécution ancien — naît terminée, comme le fait `process_runs`)."""
    # ETA (2026-10-01) : la taille du run voyage avec sa durée — c'est ce qui permet de RÉUTILISER
    # cette durée à la prochaine relance, à l'échelle si la taille a changé.
    size = pass_size_s(session, pass_type, camera.position if camera is not None else None)
    summary = dict(output_summary or {})
    if size:
        from wama.common.services.process_runs import ETA_SIZE_KEY
        summary[ETA_SIZE_KEY] = round(size, 1)
    run = _common_runs().succeed(session, pass_type, instance_key=instance_key(camera),
                                 output_summary=summary, process_key=process_key(pass_type))
    _record_pass_eta(session, pass_type, size, run.duration_s)


# ── ETA par process (2026-10-01, demande de Fabien) ──────────────────────────────────────
# Rien de neuf : le service commun `model_manager.services.eta_estimator` (moyenne mobile PAR
# MATÉRIEL, comptes de test exclus) apprend comme pour les apps média — ici en UN point,
# `mark_completed`, que toutes les passes traversent — et l'affichage est `WamaEta` (commun).
ETA_UNIT = 'video_sec'


def eta_key(pass_type: str) -> str:
    from wama.model_manager.services.eta_estimator import make_key
    return make_key('cam_analyzer', pass_type)


def pass_size_s(session, pass_type: str, position=None):
    """Taille ETA d'une passe (secondes de vidéo concernées), selon son `eta_size` déclaré.
    None quand rien ne la mesure (session sans caméra, sans fenêtre…)."""
    try:
        kind = _BY_KEY[pass_type].eta_size
    except KeyError:
        return None
    if kind == 'windows':
        total = sum(max(0.0, float(w.get('t_exit') or 0) - float(w.get('t_enter') or 0))
                    for w in (getattr(session, 'intersection_windows', None) or []))
        return total or None
    durations = {c.position: float(c.duration or 0.0) for c in session.cameras.all()}
    if kind == 'video':
        v = durations.get(position) if position else max(durations.values(), default=0.0)
        return v or None
    ranges = ((getattr(session, 'config', None) or {}).get('analyzed_ranges') or {})

    def analysed(pos):
        # Registre de couverture PRÉSENT : une caméra sans plage n'a pas été analysée (0).
        # ABSENT (session antérieure au registre) : la vidéo entière.
        if not ranges:
            return durations.get(pos, 0.0)
        return sum(max(0.0, float(r[1]) - float(r[0])) for r in (ranges.get(pos) or []) if len(r) >= 2)
    v = analysed(position) if position else max((analysed(p) for p in durations), default=0.0)
    return v or None


def _record_pass_eta(session, pass_type, size, duration_s) -> None:
    """Apprentissage : la durée réelle nourrit le service commun (défensif, jamais bloquant)."""
    if not size or not duration_s:
        return
    try:
        from wama.model_manager.services.eta_estimator import record_run
        record_run(eta_key(pass_type), size=size, unit=ETA_UNIT, process_seconds=duration_s,
                   load_seconds=None, user=getattr(session, 'user', None))
    except Exception:
        pass


def row_eta_seconds(size, last_duration, last_size, learned_seconds):
    """Durée estimée d'une passe — la règle est COMMUNE depuis le 2026-10-05
    (`process_runs.row_eta_seconds`, écrite ici le 2026-10-01 et remontée quand les process des
    apps ont eu besoin de la même) : la dernière durée sur cette session, à l'échelle ; sinon
    l'appris ; sinon None."""
    return _common_runs().row_eta_seconds(size, last_duration, last_size, learned_seconds)


def annotate_eta(session, rows) -> None:
    """Ajoute à chaque ligne du panneau `eta_seconds` (durée estimée) et, pour une passe EN
    COURS, `eta_remaining_s` (estimée − écoulée, jamais négative)."""
    from django.utils import timezone as _tz
    from wama.common.models import JOB_RUNNING
    started = {(l.node_id, l.instance_key or None): l.started_at
               for l in _common_runs().lines(session) if l.status == JOB_RUNNING}
    learned_cache = {}
    try:
        from wama.model_manager.services.eta_estimator import estimate
    except Exception:
        estimate = None
    now = _tz.now()
    for r in rows:
        pt, pos = r.get('pass_type'), r.get('camera')
        size = pass_size_s(session, pt, pos)
        last, last_size = _common_runs().last_duration(r)
        learned = None
        if not last and size and estimate is not None:
            k = (pt, round(size))
            if k not in learned_cache:
                # fallback 0 : sans apprentissage, `estimate` rend 0 — on n'affiche rien plutôt
                # qu'un a priori générique d'un autre domaine
                learned_cache[k] = estimate(eta_key(pt), size, ETA_UNIT, model_loaded=True,
                                            fallback_seconds=0.0)
            learned = learned_cache[k]
        eta = row_eta_seconds(size, last, last_size, learned)
        r['eta_seconds'] = round(eta, 1) if eta else None
        t0 = started.get((pt, pos)) or started.get((pt, None))
        if r.get('status') == JOB_RUNNING and eta and t0:
            r['eta_remaining_s'] = round(max(0.0, eta - (now - t0).total_seconds()), 1)


def chain_passes_key(session_id) -> str:
    """Passes de la chaîne EN COURS et son heure de départ — pour le total restant du panneau."""
    return f'cam_analyzer_chain_passes:{session_id}'


def chain_eta_remaining(session, rows, queued=()):
    """Temps restant de la chaîne en cours + des passes en file : passe en cours = son restant ;
    passe de la chaîne pas encore jouée = sa durée estimée ; passe déjà terminée depuis le départ de
    la chaîne = 0. None quand rien n'est en cours ni en file, ou qu'aucune durée n'est connue."""
    from datetime import datetime, timezone as _dtz
    from django.core.cache import cache
    from wama.common.models import JOB_RUNNING, JOB_SUCCESS
    info = cache.get(chain_passes_key(session.id)) or {}
    keys = list(dict.fromkeys(list(info.get('passes') or []) + list(queued or [])))
    if not keys:
        return None
    t_chain = info.get('started')
    total, known = 0.0, False
    for r in rows:
        if r.get('pass_type') not in keys:
            continue
        if r.get('status') == JOB_RUNNING:
            rem = r.get('eta_remaining_s')
        else:
            done_at = r.get('completed_at')
            fresh = False
            if done_at and t_chain and r.get('status') == JOB_SUCCESS:
                try:
                    fresh = datetime.fromisoformat(done_at).astimezone(_dtz.utc).timestamp() >= t_chain
                except ValueError:
                    fresh = False
            rem = 0.0 if fresh and r.get('pass_type') not in (queued or ()) else r.get('eta_seconds')
        if rem is not None:
            total += rem
            known = True
    return round(total, 1) if known else None


def mark_failed(session, pass_type: str, error_message: str, camera=None) -> None:
    """La passe a ÉCHOUÉ : le message est gardé sur sa ligne, son résultat précédent n'est pas
    effacé (un échec ne détruit rien)."""
    _common_runs().fail(session, pass_type, str(error_message), instance_key=instance_key(camera),
                        process_key=process_key(pass_type))


def fail_running(session, pass_type: str, error_message: str = '') -> int:
    """Passe(s) d'un type restées EN COURS → en échec (annulation, plantage de la tâche qui les
    portait). Rend le nombre de lignes changées.

    Remplace deux `update(status='failed')` écrits à la main dans `tasks.py` (SAM3 annulé /
    planté), qui ne passaient pas par ce module."""
    from wama.common.models import JOB_RUNNING
    pr = _common_runs()
    open_lines = [l for l in pr.lines(session) if l.node_id == pass_type and l.status == JOB_RUNNING]
    for l in open_lines:
        pr.fail(session, pass_type, str(error_message), instance_key=l.instance_key,
                process_key=process_key(pass_type))
    return len(open_lines)


#: Passes jouées par `process_session_task` (la DÉTECTION : YOLO + YOLOPv2, toutes vues)…
DETECTION_KEYS = ('yolo_detect', 'yolopv2_lanes')
#: …et les suites qu'elle enchaîne ELLE-MÊME : les redemander à côté les jouerait deux fois.
DETECTION_DOWNSTREAM = ('lane_events', 'distance', 'temporal_segments', 'conflicts')


def session_queue_key(session_id) -> str:
    """File des passes demandées pendant qu'une chaîne tourne (même session)."""
    return f'cam_analyzer_calc_queue:{session_id}'


def _queue(session_id) -> dict:
    from django.core.cache import cache
    q = cache.get(session_queue_key(session_id)) or {}
    return {'keys': list(q.get('keys') or []), 'detect_force': bool(q.get('detect_force'))}


def queued_session_passes(session_id) -> list:
    return _queue(session_id)['keys']


def order_session_items(pass_keys, detect_force=False) -> list:
    """Passes demandées → maillons ordonnés : la DÉTECTION d'abord (un seul maillon, qui remplace
    yolo + yolopv2 et leurs suites internes), puis le reste dans l'ordre des dépendances — SAM3,
    profondeur, recalage ortho, puis les calculs. Les passes sans tâche dédiée (extraction,
    fenêtres, synchrones) ne sont pas des maillons."""
    keys = set(pass_keys)
    items = []
    if keys & set(DETECTION_KEYS):
        items.append({'key': 'detection', 'force': bool(detect_force)})
        keys -= set(DETECTION_KEYS) | set(DETECTION_DOWNSTREAM)
    table = dispatch_table()
    items += [{'key': k} for k in topological_order(keys) if table.get(k) is not None]
    return items


#: Une chaîne qui porte la DÉTECTION (YOLO + YOLOPv2 sur toutes les vues d'une longue session)
#: peut dépasser les 4 h d'une chaîne de calculs : verrou plus long, sinon il expirerait en cours
#: de route — une 2ᵉ chaîne démarrerait et la réconciliation déclarerait interrompues des passes
#: qui tournent. L'annulation lève le verrou explicitement (`abort_session_chain`).
DETECTION_CHAIN_TTL_S = 24 * 3600
#: Tâches GPU d'ANALYSE qu'« Annuler » doit pouvoir révoquer (la 1ʳᵉ de la chaîne est suivie).
_CANCELLABLE = ('process_session_task', 'analyze_sam3_only_task', 'compute_anonymize_detect_task')


def _signatures(item, sid):
    from wama_lab.cam_analyzer import tasks as _tasks
    if item['key'] == 'detection':
        # SAM3 n'est PAS enchaîné par la détection (`chain_sam3=False` : elle le lançait en
        # asynchrone, la chaîne l'aurait devancé) — s'il est demandé, c'est son propre maillon.
        return [_tasks.process_session_task.si(sid, force_rerun=item.get('force', False),
                                               chain_sam3=False)]
    return [dispatch_table()[item['key']].si(sid)]


def _start_session_chain(session_id, items) -> list:
    """Lance les maillons `items` (déjà ordonnés) en UNE chaîne, verrou posé/rafraîchi,
    libération en fin ET sur échec. Rend les noms de tâches lancées."""
    from celery import chain
    from django.core.cache import cache
    from wama_lab.cam_analyzer.tasks import release_calc_chain_task
    sid = str(session_id)
    from celery.utils import uuid
    sigs = [s for it in items for s in _signatures(it, sid)]
    names = [s.task.rsplit('.', 1)[-1] for s in sigs]
    # Une chaîne qui porte une passe GPU longue (détection, anonymisation d'affichage) garde le
    # verrou long : l'anonymisation d'une session ENA dépasse les 4 h d'une chaîne de calculs.
    ttl = DETECTION_CHAIN_TTL_S if any(it['key'] == 'detection' or getattr(_BY_KEY.get(it['key']), 'gpu', False)
                                       for it in items) else CALC_CHAIN_TTL_S
    cache.set(calc_chain_key(sid), names, timeout=ttl)
    import time as _time
    _pk = []
    for it in items:
        _pk += (list(DETECTION_KEYS) + list(DETECTION_DOWNSTREAM)) if it['key'] == 'detection' else [it['key']]
    cache.set(chain_passes_key(sid), {'passes': _pk, 'started': _time.time()}, timeout=ttl)
    # `cancel_analysis` révoque la tâche GPU suivie : l'id de la chaîne est celui de son DERNIER
    # maillon (la libération) — le révoquer ne couperait rien et laisserait le verrou en place.
    tracked = next((s for s, n in zip(sigs, names) if n in _CANCELLABLE), None)
    if items[0]['key'] == 'detection':
        _mark_detection_pending(sid)
    if tracked is not None:
        tracked.set(task_id=uuid())
    release = release_calc_chain_task.si(sid)
    result = chain(*sigs, release).apply_async(link_error=release)
    cache.set(f"cam_analyzer_task_{sid}",
              tracked.options['task_id'] if tracked is not None else result.id, timeout=86400)
    return names


def _mark_detection_pending(session_id) -> None:
    """La détection ouvre la chaîne qui démarre : session en attente (PENDING, progression 0).

    Au lancement de la CHAÎNE, pas au clic : une détection sortie de la FILE trouvait sinon la
    session COMPLETED (analyse précédente) et sa garde d'idempotence — pensée contre un message
    redélivré après succès — la sautait sans rien dire ; et une session PENDING depuis plus de
    300 s est déclarée échouée par `get_session_status`, ce qu'une détection en file serait
    devenue. `save()` et non `update()` : ce chien de garde lit `updated_at`."""
    from wama_lab.cam_analyzer.models import AnalysisSession
    s = AnalysisSession.objects.get(pk=session_id)
    s.status = AnalysisSession.Status.PENDING
    s.progress = 0
    s.save(update_fields=['status', 'progress', 'updated_at'])


def abort_session_chain(session_id, task=None) -> None:
    """ANNULATION par l'utilisateur : ni la suite de la chaîne, ni la file ne doivent partir.

    Une détection annulée RETOURNE normalement (elle attrape son `InterruptedError`) : sans ce
    geste, la chaîne enchaînait SAM3, profondeur… sur une analyse que l'on vient d'arrêter, puis
    la libération dépilait la file. `task` (tâche liée en cours) : sa suite de chaîne est coupée.
    Le verrou est levé ici puisque la libération ne tournera pas."""
    from django.core.cache import cache
    if task is not None:
        try:
            task.request.chain = None
        except Exception:
            pass
    sid = str(session_id)
    cache.delete(session_queue_key(sid))
    cache.delete(calc_chain_key(sid))
    cache.delete(chain_passes_key(sid))


def launch_session_passes(session_id, pass_keys, detect_force=False) -> dict:
    """Point de lancement UNIQUE des passes d'une session (`run_passes`, entrées héritées) —
    analyses ET calculs s'EMPILENT et se DÉPILENT, comme partout dans WAMA (demande de Fabien,
    2026-09-30).

    Une seule chaîne à la fois par session : deux chaînes simultanées s'entrelaçaient sur le worker
    `default` (prefork) et jouaient chaque passe deux fois (2026-09-29). Une demande pendant
    qu'une chaîne tourne rejoint la FILE de la session (plus de refus 409), et
    `release_calc_chain_task` la dépile à la fin de la chaîne courante (ou sur son échec). UNE
    file pour les deux étages : c'est ce qui garde l'ordre entre eux (la correction ortho attend le
    recalage ortho). Verrou pris par `cache.add` (atomique). Rend `{'launched': [tâches],
    'queued': [passes mises en file]}`."""
    from django.core.cache import cache
    items = order_session_items(pass_keys, detect_force)
    if not items:
        return {'launched': [], 'queued': []}
    sid = str(session_id)
    if cache.add(calc_chain_key(sid), [it['key'] for it in items], timeout=CALC_CHAIN_TTL_S):
        return {'launched': _start_session_chain(sid, items), 'queued': []}
    q = _queue(sid)
    wanted = [k for k in pass_keys if k not in q['keys']]
    cache.set(session_queue_key(sid), {'keys': q['keys'] + wanted,
                                       'detect_force': q['detect_force'] or bool(detect_force)},
              timeout=CALC_CHAIN_TTL_S)
    return {'launched': [], 'queued': wanted}


def dequeue_session_passes(session_id) -> list:
    """Fin d'une chaîne (`release_calc_chain_task`) : lance la chaîne suivante avec les passes en
    FILE (réordonnées ensemble), ou lève le verrou s'il n'y a plus rien. Le verrou n'est jamais
    levé entre deux chaînes : `reconcile_interrupted_calc_passes` ne voit pas de trou."""
    from django.core.cache import cache
    sid = str(session_id)
    q = _queue(sid)
    cache.delete(session_queue_key(sid))
    items = order_session_items(q['keys'], q['detect_force']) if q['keys'] else []
    if items:
        return _start_session_chain(sid, items)
    cache.delete(calc_chain_key(sid))
    cache.delete(chain_passes_key(sid))
    return []


INTERRUPTED_MESSAGE = ("Interrompue : la chaîne de calculs qui la portait est terminée sans elle "
                       "(worker arrêté ou redémarré) — relançable.")


def reconcile_interrupted_calc_passes(session) -> int:
    """Passes de CALCUL restées RUNNING alors que plus aucune chaîne de calculs ne tourne → FAILED
    relançable. Rend le nombre de passes réconciliées.

    PREUVE POSITIVE, pas une supposition (règle de `common.utils.process_control`) : une passe de
    calcul ne s'exécute QUE dans une chaîne posée sous le verrou `calc_chain_key` — tout passe par
    `launch_session_passes` —, et ce verrou n'est levé qu'à la FIN de la dernière chaîne de la
    file (`release_calc_chain_task` → `dequeue_session_passes`, lien de succès ET d'échec) ou à
    l'expiration de `CALC_CHAIN_TTL_S`. Plus de verrou = plus de chaîne : une passe encore RUNNING
    a perdu son exécutant. Vécu le 2026-09-29 : worker `default` arrêté à 21:18:22 pendant les
    Indicateurs, verrou libéré à 21:19:24 par le lien d'échec, passe RUNNING à vie et bouton ⏳
    bloqué — la relance était impossible depuis le panneau.
    Les passes d'ANALYSE (GPU) ne sont pas concernées : elles n'ont pas cette preuve."""
    from django.core.cache import cache
    if cache.get(calc_chain_key(session.id)):
        return 0
    from wama.common.models import JOB_RUNNING
    calc = {p.key for p in PASSES if p.stage == 'calcul'}
    pr = _common_runs()
    open_lines = [l for l in pr.lines(session) if l.node_id in calc and l.status == JOB_RUNNING]
    for l in open_lines:
        pr.fail(session, l.node_id, INTERRUPTED_MESSAGE, instance_key=l.instance_key,
                process_key=process_key(l.node_id))
    return len(open_lines)


#: Passes qui changent ce que LIT le tracking 360° (pose navette, géométrie des caméras, plan de
#: sol) sans en être des amonts déclarés — les déclarer rendrait périmé le tracking de toute session
#: qui ne les a jamais jouées (cf. le registre). Leur date de fin compte donc à part.
TRACKING_SIDE_INPUTS = ('depth_calc', 'lane_map_recalage', 'ortho_correction', 'camera_intrinsics',
                        'visual_yaw', 'object_dimensions', 'ground_relief', 'visual_track_links')


#: … dont celles que le tracking ne lit que sous la bascule de MÊME nom : éteinte, la passe ne change rien pour lui,
#: et l'avoir lancée « pour voir » ne doit pas le faire refaire (relevé le 2026-12-31).
READ_UNDER_THEIR_TOGGLE = ('object_dimensions', 'ground_relief', 'visual_track_links')


def tracking_is_current(session, features) -> tuple:
    """Le tracking 360° stocké est-il à jour ? Rend (bool, raison, résumé de la passe).

    À jour = passe `global_tracking` terminée (ni périmée ni échouée — `recompute_stale` d'abord),
    calculée avec les MÊMES bascules de calcul (`features`, instantané rangé à sa fin), et plus
    récente que chacune des `TRACKING_SIDE_INPUTS`. Les Indicateurs le refaisaient à chaque fois
    (2026-09-30 : le même calcul de ~4 min joué deux fois quand on lançait les deux passes)."""
    from wama.common.models import JOB_SUCCESS
    wanted = ('global_tracking',) + TRACKING_SIDE_INPUTS
    rows = {}
    for p in _common_runs().lines(session):
        if p.node_id not in wanted:
            continue
        cur = rows.get(p.node_id)
        if cur is None or (p.finished_at and (not cur.finished_at or p.finished_at > cur.finished_at)):
            rows[p.node_id] = p
    gt = rows.get('global_tracking')
    if gt is None or gt.status != JOB_SUCCESS or not gt.finished_at:
        return False, 'tracking absent, périmé ou en échec', None
    summary = gt.output_summary or {}
    seen = summary.get('features')
    if seen is None:
        return False, 'tracking antérieur à l’instantané des bascules', summary
    # même règle que la péremption du panneau (`recompute_stale`, `process_runs._watched_changed`) :
    # une bascule absente de la photo n'a pas changé, c'est la surveillance qui a changé ; et seules
    # comptent celles que le tracking LIT (`Feature.processes`) — une bascule du TTC/PET ne le
    # refait plus
    # … et une bascule née depuis compte pour l'état qu'avait l'ancien calcul (`Feature.legacy`)
    from .features import FEATURES, with_legacy
    seen = with_legacy('global_tracking', seen)
    read = {f.key for f in FEATURES if 'global_tracking' in f.processes}
    changed = sorted(k for k in set(seen) & set(features) & read if seen[k] != features[k])
    if changed:
        return False, 'bascules changées depuis : ' + ', '.join(changed), summary
    for key in TRACKING_SIDE_INPUTS:
        if key in READ_UNDER_THEIR_TOGGLE and not features.get(key, False):
            continue
        r = rows.get(key)
        # seule une passe TERMINÉE a changé ce que lit le tracking — une passe en échec non
        # (2026-10-01 : une correction ortho échouée faisait refaire le tracking)
        if r is not None and r.status == JOB_SUCCESS and r.finished_at \
                and r.finished_at > gt.finished_at:
            return False, f'« {key} » recalculé après le tracking', summary
    return True, 'à jour', summary


def recompute_stale(session) -> int:
    """
    Recompute STALE flags for all passes of a session by comparing each
    pass's parameter snapshot to the profile's current values, then
    propagating staleness through the dependency graph.

    Returns the number of passes flipped (for logging).

    Lu et écrit sur les LIGNES COMMUNES (`ProcessRun`) depuis le 2026-10-04.
    """
    from wama.common.models import JOB_SUCCESS
    from wama.common.services.process_runs import stale_nodes
    profile = session.profile
    rows = list(_common_runs().lines(session))
    # Group by type — for per-camera types, the cascade considers a type
    # "available" if AT LEAST ONE camera-row is COMPLETED.
    by_type_any_completed: dict = {}
    for r in rows:
        cur = by_type_any_completed.get(r.node_id)
        if cur is None or r.status == JOB_SUCCESS:
            by_type_any_completed[r.node_id] = r

    # La RÈGLE est celle du commun (`process_runs.stale_nodes`, qui l'a reprise d'ici le
    # 2026-10-02) : (1) un réglage surveillé a changé depuis le lancement, (2) cascade — un amont
    # périmé, en échec ou jamais lancé périme son aval, jusqu'à point fixe. Ce module ne garde
    # que ce qui est propre au cam_analyzer : un nœud par LIGNE (type × caméra), et l'amont d'un
    # type par caméra = sa ligne terminée s'il y en a une (`by_type_any_completed`).
    node_of = {id(r): f'row:{index}' for index, r in enumerate(rows)}

    def upstream_node(dep_type):
        dep = by_type_any_completed.get(dep_type)
        return node_of[id(dep)] if dep is not None else f'missing:{dep_type}'

    # Les bascules ⚑ sont des réglages surveillés des passes qui les LISENT (`Feature.processes`) :
    # chaque ligne range à son lancement la photo des siennes (`mark_started`, clés `feature:*`).
    # Avant le 2026-10-13, seuls les Indicateurs les comparaient (`tracking_is_current`) : changer une
    # bascule ne périmait rien au panneau, et « Compléter les passes » ne relançait rien.
    # Une ligne SANS photo de bascules (lancée avant) garde l'ancienne règle — sinon toutes les passes
    # qui en lisent une seraient périmées d'un coup, recalage ortho (GPU) compris. Seule exception :
    # le tracking, qui rangeait déjà les bascules vues dans son résumé (`features`).
    # Et les Indicateurs : avant de réutiliser un tracking, ils vérifiaient qu'il avait vu les mêmes
    # bascules (`tracking_is_current`, ancienne règle : TOUTES), ou le refaisaient — ceux terminés
    # après lui ont donc vu SA photo.
    from .features import read_by, with_legacy
    tracking = max((r for r in rows if r.node_id == 'global_tracking' and r.finished_at
                    and (getattr(r, 'output_summary', None) or {}).get('features') is not None),
                   key=lambda r: r.finished_at, default=None)
    photos = {}
    for r in rows:
        photo = dict(r.settings_snapshot or {})
        if not _has_switches(photo):
            if r.node_id == 'global_tracking':
                seen = (getattr(r, 'output_summary', None) or {}).get('features')
                if seen is not None:
                    photo.update(_switch_photo(seen))
            elif r.node_id == 'indicators' and tracking is not None and r.finished_at \
                    and r.finished_at >= tracking.finished_at:
                photo.update(_switch_photo(tracking.output_summary['features']))
        # Lancée avant qu'un réglage soit surveillé ou qu'une bascule existe : l'état de l'ANCIEN
        # calcul (`_LEGACY_SETTINGS`, `Feature.legacy`), pas « inchangé ». Une photo VIDE garde la
        # règle d'origine du commun (`_watched_changed`).
        if profile is not None and photo:
            for key in _WATCHED.get(r.node_id) or []:
                if key in _LEGACY_SETTINGS and key not in photo:
                    photo[key] = _LEGACY_SETTINGS[key](profile)
        if _has_switches(photo):
            seen = {k[len(SWITCH_PREFIX):]: v for k, v in photo.items() if k.startswith(SWITCH_PREFIX)}
            photo.update(_switch_photo(with_legacy(r.node_id, seen)))
        photos[id(r)] = photo
    switches_now = {}

    def now(r):
        cur = _profile_snapshot(profile, _WATCHED.get(r.node_id) or [])
        if _has_switches(photos[id(r)]):
            if r.node_id not in switches_now:
                switches_now[r.node_id] = _switch_photo(read_by(session, r.node_id))
            cur.update(switches_now[r.node_id])
        return cur

    stale = stale_nodes(
        states={node_of[id(r)]: r.status for r in rows},
        depends_on={node_of[id(r)]: [upstream_node(d) for d in _DEPENDS_ON.get(r.node_id, [])]
                    for r in rows},
        snapshots={node_of[id(r)]: photos[id(r)] for r in rows},
        current={node_of[id(r)]: now(r)
                 for r in rows if _WATCHED.get(r.node_id) or _has_switches(photos[id(r)])})
    # PAR LIGNE (passe × caméra), pas par passe : chaque caméra a sa photo de réglages — la
    # détection relancée à l'arrière avec le nouveau modèle n'est pas périmée parce que l'avant
    # l'est (`tests_pass_registry`, « for THAT camera only »). `process_runs.mark_stale` périme
    # TOUTES les instances d'un nœud : il ne convient pas ici.
    pairs = [(r.node_id, r.instance_key) for r in rows if node_of[id(r)] in stale]
    if pairs:
        _stale_common_lines(session, pairs)
    return len(pairs)


SWITCH_PREFIX = 'feature:'


def _switch_photo(switches: dict) -> dict:
    """Bascules ⚑ en clés de réglage, préfixées pour ne jamais croiser un champ du profil."""
    return {f'{SWITCH_PREFIX}{k}': v for k, v in (switches or {}).items()}


def _has_switches(photo: dict) -> bool:
    return any(k.startswith(SWITCH_PREFIX) for k in photo)


def _stale_common_lines(session, pairs) -> int:
    """Passe `STALE` les lignes communes `SUCCESS` des couples (passe, clé d'instance) donnés."""
    from wama.common.models import JOB_STALE, JOB_SUCCESS
    pr = _common_runs()
    return sum(pr.lines(session).filter(node_id=node, instance_key=inst, status=JOB_SUCCESS)
               .update(status=JOB_STALE) for node, inst in pairs)


# Passes that are *per-camera* (one row per camera). Others are session-wide. Dérivé du registre.
_PER_CAMERA_PASSES = {p.key for p in PASSES if p.per_camera}


def _panel_row(spec, camera, line=None) -> dict:
    """Ligne du panneau d'une passe (et d'une caméra pour une passe par caméra) : l'état est
    celui de sa ligne commune, dans le vocabulaire commun (`JOB_*`) ; sans ligne, `PENDING` —
    jamais jouée, comme la bande des process commune la montre (`AppPipeline.card_rows`)."""
    from wama.common.models import JOB_PENDING
    return {
        'pass_type': spec.key,
        'label': spec.label or spec.key,
        'camera': camera,
        'status': line.status if line is not None else JOB_PENDING,
        'parameters': (line.settings_snapshot or {}) if line is not None else {},
        'output_summary': (line.output_summary or {}) if line is not None else {},
        'completed_at': line.finished_at.isoformat() if line is not None and line.finished_at else None,
        'duration_s': line.duration_s if line is not None else None,
        'error_message': (line.error_message or '') if line is not None else '',
        'on_demand': spec.on_demand,
    }


#: Positions de caméra du cam_analyzer, dans l'ordre des cases du profil.
CAMERA_POSITIONS = ('front', 'rear', 'left', 'right')

#: La caméra dont les marquages SAM3 CALIBRENT (2026-12-19) : l'auto-calibration par les passages
#: piétons et l'agrégation des marquages en monde (recalage ortho, ⚑ world_markings) ne lisent
#: qu'elle. Les marquages des autres caméras (`sam3_positions`) servent à les CONTRÔLER — une source
#: de calibration ne peut pas en être aussi le contrôle.
SAM3_CALIBRATION_POSITION = 'front'


def sam3_positions(profile) -> list:
    """Caméras où SAM3 cherche les marquages (`AnalysisProfile.sam3_positions`, 2026-12-19),
    valides et dans l'ordre ; l'avant seul quand rien n'est déclaré (`getattr` : lu aussi par un
    code en service avant la migration)."""
    declared = getattr(profile, 'sam3_positions', None) or []
    return [p for p in CAMERA_POSITIONS if p in declared] or ['front']


def cameras_to_run(session, pass_key, positions) -> list:
    """Caméras à jouer pour une passe par caméra : celles dont la ligne n'est pas à jour (jamais
    jouée, périmée, échouée) — le « sauter ce qui est fait » de la détection
    (`process_session_task`) ; toutes quand aucune n'en a besoin, pour qu'une relance nommée refasse
    la passe comme avant. Ajouter une caméra ne rejoue donc pas les autres."""
    from wama.common.models import JOB_SUCCESS
    done = {r['camera'] for r in get_passes_status(session)
            if r['pass_type'] == pass_key and r['status'] == JOB_SUCCESS}
    todo = [p for p in positions if p not in done]
    return todo or list(positions)


def get_passes_status(session) -> list[dict]:
    """Les passes de la session pour le panneau, dans l'ordre du registre : une ligne par passe
    de session, une par caméra concernée pour une passe par caméra. Lu sur les LIGNES COMMUNES."""
    # (nœud, clé d'instance ou None) → ligne commune
    by_key = {(l.node_id, l.instance_key or None): l for l in _common_runs().lines(session)}

    cameras = list(session.cameras.all().order_by('position'))
    # Positions réellement traitées par le pipeline (les autres sont ignorées).
    analyzed = list(getattr(getattr(session, 'profile', None), 'analyzed_positions', []) or [])
    if not analyzed:
        analyzed = ['front', 'rear']
    # yolo_detect = toutes les vues. yolopv2_lanes = front-only par défaut, 4 vues si
    # profile.yolopv2_all_views (Phase C 360°). SAM3 = les caméras déclarées au profil
    # (`sam3_positions`, l'avant par défaut).
    _sam3_here = set(sam3_positions(getattr(session, 'profile', None)))
    _yolopv2_all = bool(getattr(getattr(session, 'profile', None), 'yolopv2_all_views', False))
    out = []
    # Ordre d'affichage = ordre de déclaration du registre (plus de liste en dur ici).
    for spec in PASSES:
        if spec.per_camera:
            if spec.key == 'sam3_markings':
                relevant = [c for c in cameras if c.position in _sam3_here]
            elif spec.key == 'yolopv2_lanes' and not _yolopv2_all:
                # yolopv2 front-only par défaut (toggle OFF).
                relevant = [c for c in cameras if c.position == 'front']
            else:
                # yolo_detect (toutes vues) + yolopv2 si all_views activé — ligne
                # « non faite » (+ bouton lancer) conservée pour left/right.
                relevant = cameras
            for cam in relevant:
                line = by_key.get((spec.key, cam.position))
                # Repli sur la passe de NIVEAU SESSION (camera=None) UNIQUEMENT pour les
                # caméras réellement traitées (analyzed_positions) — compat des analyses
                # enregistrées avant le suivi par caméra, sans cocher left/right à tort.
                # SAM3 n'a jamais tourné ailleurs qu'à l'avant avant le 2026-12-19 : sa ligne de
                # session ne vaut que pour l'avant (sinon une caméra ajoutée paraîtrait faite).
                if line is None and cam.position in analyzed \
                        and (spec.key != 'sam3_markings' or cam.position == SAM3_CALIBRATION_POSITION):
                    line = by_key.get((spec.key, None))
                out.append(_panel_row(spec, cam.position, line))
        else:
            out.append(_panel_row(spec, None, by_key.get((spec.key, None))))
    # Étage d'affichage (analyse / calcul) — scinde visuellement le pipeline dans le volet droit.
    for d in out:
        d['stage'] = _STAGE.get(d.get('pass_type'), 'analyse')
    return out
