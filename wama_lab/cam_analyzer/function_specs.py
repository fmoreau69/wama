"""
Déclaration CAPABILITY des traitements cam_analyzer dans le catalogue WAMA Data.

But : n'oublier AUCUN traitement déjà intégré et l'exprimer dans le même langage de
capacités que les fonctions pures WAMA Data (voir `WAMA_DATA_FUNCTION_CARDS.md`).

Ces fonctions sont pour l'instant `binding='app'` : couplées à `AnalysisSession` (elles
lisent/écrivent la BDD via des passes Celery), donc cataloguées mais pas encore chaînables
comme les fonctions pures. Le portage vers `binding='pure'` (adaptateur de ports
detections/geo_track ↔ TypedFrame) se fera au cas par cas quand on voudra les chaîner.

Importé au chargement de l'app (`apps.py::ready`) → tout le catalogue voit ces traitements.
"""
from wama.common.catalog.data_types import DataType as DT
from wama.common.catalog.function_catalog import (
    FunctionSpec, PortSpec, ParamSpec, FunctionCategory as FC, Binding, register)

_APP = 'cam_analyzer'


def _spec(key, name, desc, category, impl, tags, inputs, outputs, params=None, cost=None, projects=('ENA',)):
    return register(FunctionSpec(
        key=f'cam_analyzer.{key}', name=name, description=desc, category=category,
        binding=Binding.APP, app=_APP, impl=impl, tags=tags,
        inputs=inputs, outputs=outputs, params=params or [], cost=cost or {},
        projects=list(projects)))


# ── Extraction & fenêtrage (les deux premières passes du registre `PASSES`) ────
# Déclarées le 2026-09-09 pour que CHAQUE passe du pipeline soit un nœud `function` (D13) :
# avant, `extraction` et `intersection_windows` n'existaient que dans le registre des passes.
_spec('extraction', 'Extraction RTMaps', "Décode le `.rec`/quadrature RTMaps : vidéos par caméra, "
      "trace GPS annotée (cap/vitesse), synchro GPS↔vidéo (scale/offset), accéléromètre stocké.",
      FC.TRANSFORM, 'cam_analyzer.tasks:extract_rtmaps_task', ['io', 'rtmaps', 'gnss'],
      inputs=[PortSpec('rec', DT.TABLE, description="Enregistrement RTMaps (.rec + CSV par canal).")],
      outputs=[PortSpec('video', DT.TABLE, produced_fields=['position', 'fps', 'path'],
                        description='Une vidéo par caméra.'),
               # ⚠ `ts` et non `time` : c'est le nom RÉELLEMENT écrit par le décodage RTMaps.
               # Le champ canonique d'un `geo_track` est `time` (`CANONICAL_FIELDS`) — relevé
               # le 2026-09-09 en soldant le même écart sur `trajectory_offset`. Sans effet
               # aujourd'hui (fonction app-bound : ses liens ORDONNENT, aucune frame ne
               # circule), mais à trancher le jour d'un portage `pure` : renommer ici suppose
               # de vérifier ce qu'écrit `extract_rtmaps_task`, pas seulement la déclaration.
               PortSpec('track', DT.GEO_TRACK,
                        produced_fields=['ts', 'lat', 'lon', 'heading', 'speed_kmh'],
                        description="Trace GPS de la navette annotée cap/vitesse, synchronisée "
                                    "sur les vidéos. C'est le RÉFÉRENTIEL de toute la chaîne : "
                                    "toutes les passes aval s'y rapportent.",
                        # levier 10 : cap = bearing entre fixes bruts, TENU si < 0,30 m —
                        # ±10-25° à basse vitesse (§[2]), la source d'erreur angulaire dominante.
                        # Non chiffrée par ligne : `declared` ; la valeur mesurée vit sur
                        # `shuttle_filter` (levier 15), qui en dérive.
                        estimates='heading', estimate_field='heading',
                        uncertainty={'model': 'declared',
                                     'note': '±10-25° à basse vitesse (§[2]) ; tenu si < 0,30 m'},
                        derived_from=['gps'])],
      cost={'cpu_bound': True})

_spec('intersection_windows', "Fenêtres d'intersection", "Découpe la trace en fenêtres temporelles "
      "autour des intersections déclarées (rayon d'ANALYSE) — ce que les passes aval regardent.",
      FC.DETECTOR, 'cam_analyzer.utils.window_recompute:recompute_intersection_windows', ['geo', 'per-section'],
      inputs=[PortSpec('track', DT.GEO_TRACK, required_fields=['lat', 'lon'],
                       description="Trace de la navette : c'est sa POSITION qui décide de "
                                   "l'entrée et de la sortie du rayon d'analyse.")],
      outputs=[PortSpec('windows', DT.SEGMENTS, produced_fields=['start', 'end', 'intersection'],
                        description="Une fenêtre par passage d'intersection ; `intersection` "
                                    "nomme laquelle. C'est le PÉRIMÈTRE que les passes aval "
                                    "regardent — hors fenêtre, elles ne calculent rien.")],
      cost={'cpu_bound': True})

# ── Détection & segmentation image ────────────────────────────────────────────
_spec('yolo_detect', 'Détection YOLO', "Détection/segmentation d'objets par frame (ultralytics).",
      FC.DETECTOR, 'cam_analyzer.tasks:process_session_task', ['vision', 'gpu'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps).')],
      outputs=[PortSpec('detections', DT.DETECTIONS,
                        produced_fields=['frame', 'bbox', 'class_name', 'confidence', 'track_id',
                                         'polygons'],
                        description="Détections par frame. `track_id` est LOCAL à une caméra — "
                                    "l'identité inter-caméras est le rôle du tracking 360° "
                                    "(`global_track_id`). Les confondre associerait deux "
                                    "objets distincts vus par deux caméras. `polygons` : le "
                                    "CONTOUR de l'objet (pixels, un ou plusieurs morceaux) quand "
                                    "le profil SEGMENTE — la boîte reste (2026-12-18).")],
      cost={'vram_gb': 4})

_spec('yolopv2_lanes', 'Zone roulable + voies (YOLOPv2)', "Segmentation zone roulable + lignes de voie.",
      FC.DETECTOR, 'cam_analyzer.tasks:process_session_task', ['vision', 'gpu'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps).')],
      outputs=[PortSpec('lanes', DT.DETECTIONS, produced_fields=['drivable', 'lane'],
                        description="Deux masques par frame : `drivable` = zone roulable, "
                                    "`lane` = lignes de voie. Masques image, PAS des objets "
                                    "suivis — ils n'ont ni `track_id` ni distance.")],
      cost={'vram_gb': 3})

_spec('sam3_markings', 'Marquages SAM3', "Marquages au sol (passages piétons, lignes d'arrêt) segmentés par SAM3, "
      "dans les fenêtres d'intersection à la cadence générale ; puis, dans la même passe, les ZONES des lignes "
      "de prompts qui demandent une reprise (2026-12-24 : là où la lecture de base les a trouvées, ou là où un "
      "repère de la carte est en vue — `landmark_view_spans`), à une image sur N de la source, chaque image "
      "reprise interrogeant toutes les lignes. La cadence employée est celle du profil AU LANCEMENT, rangée au "
      "résumé de la passe avec sa durée réelle et les zones reprises.",
      FC.DETECTOR, 'cam_analyzer.tasks:analyze_sam3_only_task', ['vision', 'gpu'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps).')],
      outputs=[PortSpec('markings', DT.DETECTIONS, produced_fields=['label', 'polygon', 'bbox'],
                        description="Marquages au sol segmentés, en coordonnées IMAGE "
                                    "(`polygon`). Leur passage au monde est le rôle du "
                                    "tracking 360°, pas de cette passe.")],
      params=[ParamSpec('sam3_fps', 'float', 2.0, 0.5, 12.0, unit='img/s', description='Cadence de segmentation (12 = toutes les images '
                                                              'd\'une vidéo à 12 img/s).',
                        label='Cadence')],
      cost={'vram_gb': 8})

# ── Anonymisation pour l'AFFICHAGE (2026-10-12) — une branche, que l'analyse ne lit pas ──────
_spec('anonymize_detect', 'Anonymisation — détection (affichage)',
      "Le process « Détection » de l'Anonymizer sur les FENÊTRES d'intersection de chaque caméra : "
      "les détecteurs que l'Anonymizer retient pour les classes et le cran du curseur du profil.",
      FC.DETECTOR, 'cam_analyzer.tasks:compute_anonymize_detect_task', ['vision', 'gpu', 'privacy'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps).'),
              PortSpec('windows', DT.SEGMENTS, group='reference',
                       description="Les fenêtres d'intersection : seules leurs images sont "
                                   "anonymisées, pour ne pas payer le GPU sur toute la vidéo.")],
      outputs=[PortSpec('detections', DT.DETECTIONS, produced_fields=['frame', 'bbox', 'label'],
                        description="Visages, plaques… par image, au format `detections` de "
                                    "l'Anonymizer. Ne sert QU'AU floutage d'affichage.")],
      params=[ParamSpec('anonymize_quality', 'int', 50, 0, 100, unit='',
                        description="Curseur rapide/qualité de l'Anonymizer.",
                        label='Rapide / qualité')],
      cost={'vram_gb': 4})

_spec('object_contours', 'Contours des objets (segmentation)',
      "Le modèle de segmentation du profil repassé sur les images DÉJÀ détectées : le contour de chaque "
      "objet est accroché à sa détection (même classe, même boîte) — pour une session détectée avant "
      "que l'extraction garde les contours, sans relancer la détection, qui efface tout l'aval.",
      FC.DETECTOR, 'cam_analyzer.tasks:compute_object_contours_task', ['vision', 'gpu', 'segmentation'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps).'),
              PortSpec('detections', DT.DETECTIONS, required_fields=['frame', 'bbox', 'class_name'],
                       description="Les détections rangées : seules leurs images sont relues, et "
                                   "chacune reçoit le contour de l'objet de même boîte.")],
      outputs=[PortSpec('detections', DT.DETECTIONS, produced_fields=['polygons'],
                        description="Les mêmes détections, chacune avec son CONTOUR (`polygons`, "
                                    "pixels) ; rien n'est retiré ni déplacé, la boîte reste.")],
      cost={'vram_gb': 4})

_spec('visual_track_links', 'Raccords visuels des pistes (passe)',
      "La PASSE `visual_track_links` du volet : dans chaque caméra, les pistes qui se suivent — jointives, ou à 3 s au "
      "plus là où la piste allait — et dont les vues se ressemblent (couleur + avant-dernière couche d'un "
      "classifieur d'images). Rangées avec les sorties de la session ; sous ⚑ visual_track_links, le tracking 360° "
      "les suit comme une seule. Aucune détection n'est modifiée.",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_visual_track_links_task', ['vision', 'gpu', 'tracking'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps), relues aux bouts des pistes.'),
              PortSpec('detections', DT.DETECTIONS, required_fields=['frame', 'bbox', 'class_name', 'track_id'],
                       description="Les détections rangées et leur numéro de piste par caméra.")],
      outputs=[PortSpec('links', DT.TABLE, produced_fields=['track_id', 'first', 'last', 'root'],
                        description="Les pistes raccordées et leur racine (fichier de la session) ; rapport dans "
                                    "`results_summary['visual_track_links']`.")],
      cost={'vram_gb': 1})

_spec('anonymize_blur', 'Anonymisation — floutage (affichage)',
      "Le process « Floutage » de l'Anonymizer : chaque vidéo réécrite depuis ses détections, "
      "image entière floutée hors des fenêtres anonymisées. Même cadence, même taille, même "
      "nombre d'images que l'originale — l'affichage peut la servir à sa place.",
      FC.TRANSFORM, 'cam_analyzer.tasks:compute_anonymize_blur_task', ['video', 'blur', 'privacy'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps).'),
              PortSpec('detections', DT.DETECTIONS, group='reference',
                       description="Ce qu'il faut flouter (passe `anonymize_detect`).")],
      outputs=[PortSpec('video', DT.TABLE, produced_fields=['position', 'path'],
                        description="Une vidéo floutée par caméra, pour l'affichage seul.")],
      params=[ParamSpec('anonymize_min_confidence', 'float', 0.25, 0.0, 1.0, unit='',
                        description="Confiance minimale d'une détection pour être floutée (classes "
                                    "sans seuil propre).", label='Confiance minimale'),
              ParamSpec('anonymize_class_min_confidence', 'json', {},
                        description="Seuil propre à une classe, {classe: confiance} — une plaque et un "
                                    "visage n'ont pas le même coût d'oubli.",
                        label='Confiance par classe')],
      cost={'cpu_bound': True})

# ── Positionnement / géométrie ────────────────────────────────────────────────
_spec('distance', 'Distance / vitesse / TTC', "Distance pinhole/homographie + vitesse et TTC filtrés par track.",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_distance_task', ['vision', 'geo'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'track_id'],
                       description="Détections d'UNE caméra : la hauteur de `bbox` donne la "
                                   "distance pinhole, `track_id` permet le filtrage temporel."),
              PortSpec('track', DT.GEO_TRACK, optional=True, group='reference',
                       description="Trace de la navette, OPTIONNELLE : sans elle, la vitesse "
                                   "reste relative à la caméra au lieu d'être absolue.")],
      outputs=[PortSpec('detections', DT.DETECTIONS,
                        produced_fields=['distance_m', 'speed', 'ttc', 'ground_xy'],
                        description="Les mêmes détections, enrichies. `ground_xy` est le point "
                                    "de contact au sol dans le repère caméra — pas encore "
                                    "monde (c'est le tracking 360° qui y projette).",
                        # levier 1 : pinhole H_classe·f/h_bbox, ±20 % (jitter 1 px) — la
                        # référence de tout le reste, dérivée de la bbox SEULE.
                        estimates='distance', estimate_field='distance_m',
                        uncertainty={'model': 'relative', 'ratio': 0.2},
                        derived_from=['bbox'])])

_spec('global_tracking', 'Tracking 360°', "Hand-off d'identité inter-caméras (gids), classes stables, "
      "stationnés+ancres, fantômes, lissage Kalman → world_en. Enchaîne branches et marquages monde.",
      # La tâche que le ▶ de la passe envoie (`pass_tracking.dispatch_table`), pas `_run_global_tracking`,
      # qui prend l'OBJET session : le nœud du Studio échouait (2026-12-16, `tests_pass_registry`).
      FC.ENRICHER, 'cam_analyzer.tasks:compute_global_tracking_task', ['vision', 'geo', 'per-vehicle'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'track_id', 'distance_m'],
                       cardinality='many', description='Détections des 4 caméras.'),
              PortSpec('track', DT.GEO_TRACK, required_fields=['lat', 'lon'], group='reference',
                       description="Pose de la navette : c'est elle qui ancre les détections "
                                   "dans le monde. Sans elle, `world_en` n'a pas de sens.")],
      outputs=[PortSpec('detections', DT.DETECTIONS,
                        produced_fields=['global_track_id', 'world_en', 'stable_class', 'artifact'],
                        description="Détections des 4 caméras RÉUNIES sous une identité unique "
                                    "(`global_track_id`) et posées en coordonnées monde "
                                    "est/nord (`world_en`).",
                        # position monde = distance bbox ∘ pose GPS : DEUX données natives,
                        # donc jamais fusionnable avec une source bbox OU gps seule. σ non
                        # chiffrée par détection — `placement_spread` en donne une par run.
                        estimates='position', estimate_field='world_en',
                        uncertainty={'model': 'declared',
                                     'note': "σ par run = placement_spread (RMS des stationnés)"},
                        derived_from=['bbox', 'gps'])])

_spec('artifact_filter', 'Filtre reflets/artefacts', "Reflets de vitrage : bbox fixe pendant que la navette "
      "avance (cinématique) OU bbox géante + confiance basse (fantôme géant).",
      FC.TRANSFORM, 'cam_analyzer.utils.artifact_filter:detect_static_artifacts', ['vision'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'track_id'],
                       description="Détections à filtrer : `track_id` est indispensable — le "
                                   "critère porte sur l'IMMOBILITÉ d'une piste dans le temps, "
                                   "pas sur une frame isolée."),
              PortSpec('track', DT.GEO_TRACK, required_fields=['lat', 'lon'], group='reference',
                       description="Trace de la navette : c'est son DÉPLACEMENT qui rend "
                                   "suspecte une bbox immobile (un reflet de vitrage suit la "
                                   "caméra, un objet réel non).")],
      outputs=[PortSpec('detections', DT.DETECTIONS, produced_fields=['artifact'],
                        description="Les mêmes détections, MARQUÉES `artifact` — aucune n'est "
                                    "supprimée : l'aval décide s'il les écarte.")])

_spec('ground_calib', 'Calibration sol auto (pitch)', "Estime le pitch/hauteur caméra en minimisant "
      "l'étalement monde des stationnés (auto-calibration par ego-motion).",
      FC.INDICATOR, 'cam_analyzer.utils.homography_estimator:store_ground_calib', ['vision', 'geo', 'needs-calibration'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'global_track_id', 'distance_m'],
                       description="Détections DÉJÀ suivies en monde : la calibration se règle "
                                   "sur les véhicules STATIONNÉS, qu'on ne peut isoler qu'avec "
                                   "une identité globale."),
              PortSpec('track', DT.GEO_TRACK, required_fields=['lat', 'lon'], group='reference',
                       description="Trace de la navette : l'ego-motion fournit la parallaxe qui "
                                   "rend le pitch observable sans mire.")],
      outputs=[PortSpec('ground_calib', DT.SCALAR, produced_fields=['pitch_deg', 'height_m'],
                        description="Pose de la caméra par rapport au sol — un seul couple pour "
                                    "la session, pas une valeur par frame.",
                        # levier 18 : l'angle par l'ego-motion (stationnés + GPS) — désaccord
                        # 14,55 → 3,05 m mesuré, mais aucune σ sur l'angle lui-même.
                        estimates='ground_plane', estimate_field='pitch_deg',
                        uncertainty={'model': 'declared',
                                     'note': 'jugée par placement_spread, pas par σ'},
                        derived_from=['bbox', 'gps'])])

_spec('placement_spread', 'Cohérence de placement (étalement stationnés)',
      "Métrique A/B OBJECTIVE : dispersion RMS monde des véhicules stationnés autour de leur "
      "barycentre (0 = idéal, plus bas = meilleur). Calculée en fin de tracking 360° via la brique "
      "commune WAMA Data `geometry.placement_spread` (pure), sans vérité terrain. Sert à trancher "
      "la bascule ⚑ auto_ground_calib ON/OFF sur un chiffre plutôt qu'« à l'œil ».",
      FC.INDICATOR, 'cam_analyzer.utils.multicam_tracker:annotate_global_tracks',
      ['geo', 'placement-quality', 'ab-metric', 'no-ground-truth'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['world_en', 'global_track_id'],
                       description="Détections posées en monde et suivies : la métrique mesure "
                                   "la DISPERSION des positions d'une même piste stationnée — "
                                   "sans identité globale, il n'y a rien à disperser.")],
      outputs=[PortSpec('placement_spread', DT.SCALAR,
                        produced_fields=['rms_median_m', 'rms_mean_m', 'rms_p90_m', 'n_tracks'],
                        description="Étalement RMS en mètres, un jeu par run. PLUS BAS = "
                                    "MEILLEUR ; `n_tracks` dit sur combien de pistes il porte "
                                    "(un RMS sur 2 pistes ne se compare pas à un RMS sur 50).")])

_spec('off_road', 'Mobiles hors chaussée par portée (métrique #7)',
      "Métrique A/B OBJECTIVE de l'objectif « les voitures suivent la route » (2026-12-18) : positions "
      "AFFICHÉES des véhicules qui roulent (`track_rolls`), écart signé au bord de l'emprise IGN "
      "(`road_side_m`), par tranche de distance à leur caméra, par caméra et par méthode de placement. "
      "Calculée en fin de tracking 360° via la brique commune WAMA Data `geometry.off_road_by_range` "
      "(pure), sans vérité terrain. Sert à juger tout levier de distance lointaine (⚑ far_object_height). "
      "Avec elle, la métrique #9 (2026-12-20, `geometry.ray_road_gap_by_range`) : les positions BRUTES de "
      "chaque caméra jugées le long de son rayon contre la plage de chaussée qu'il traverse — le SENS de "
      "l'erreur de portée (trop près / trop loin), au loin où aucun marquage ne se voit.",
      FC.INDICATOR, 'cam_analyzer.utils.multicam_tracker:annotate_global_tracks',
      ['geo', 'placement-quality', 'ab-metric', 'no-ground-truth'],
      inputs=[PortSpec('detections', DT.DETECTIONS,
                       required_fields=['world_en', 'global_track_id', 'placement_source'],
                       description="Détections posées en monde et suivies ; l'emprise de chaussée vient du "
                                   "réseau IGN le long du trajet.")],
      outputs=[PortSpec('off_road', DT.SCALAR,
                        produced_fields=['moving_tracks', 'all', 'by_camera', 'by_source',
                                         'ray_by_camera', 'ray_by_source'],
                        description="Par tranche (0-15, 15-25, 25-40, 40-80 m) : part sortie de plus de "
                                    "3 m, écart médian, p90 des sorties. PLUS BAS = MEILLEUR ; "
                                    "`moving_tracks` dit sur combien de véhicules elle porte. `ray_by_*` "
                                    "(#9) : parts sur la chaussée du rayon, trop près, trop loin, et écart "
                                    "médian signé des autres (> 0 : la caméra place trop près).")])

# ── Profondeur monoculaire (⚑ depth_estimation, §[E]) ─────────────────────────
# Passes couplées session qui DÉLÈGUENT tout le calcul aux briques PURES WAMA Data
# `geometry.depth_ground_plane` / `geometry.depth_contact_distance` (patron placement_spread :
# la brique pure est cataloguée à part, ces entrées décrivent la passe qui l'emploie).
# Chaîne en 3 étages : ANALYSE (inférence+stockage) → CALCULS (lecture db, CPU) → AFFICHAGE (flag).
_spec('depth_analysis', 'Analyse de profondeur (monoculaire)',
      "ÉTAGE 1 de la chaîne profondeur : passe `depth` du volet (session-wide, 4 caméras). Infère la "
      "profondeur (ZoeDepth KITTI par défaut, Depth Pro au choix de la session — l'échelle d'un "
      "modèle non métrique est ancrée à l'étage 2) sur des frames échantillonnées et STOCKE la donnée brute "
      "ré-utilisable — carte par frame (disque float16 → DepthFrame) + profondeur de contact par "
      "détection (champ additif depth_distance_m). SEUL point d'inférence GPU ; les CALCULS "
      "(depth_ground_plane, depth_distance_report) la relisent SANS ré-inférer.",
      FC.DETECTOR, 'cam_analyzer.tasks:compute_depth_task',
      ['vision', 'gpu', 'depth', 'monocular'],
      inputs=[PortSpec('video', DT.TABLE, description='Frames caméra (RTMaps).'),
              PortSpec('detections', DT.DETECTIONS, required_fields=['bbox'],
                       description='Détections (bbox → profondeur de contact).')],
      outputs=[PortSpec('depth', DT.DEPTH_MAP, produced_fields=['focal_px'],
                        description='Carte métrique par frame (DepthFrame, sur disque).'),
               PortSpec('detections', DT.DETECTIONS, produced_fields=['depth_distance_m'],
                        description="Les détections reçoivent une distance issue de la CARTE "
                                    "de profondeur, indépendante de la bbox — c'est cette "
                                    "indépendance qui autorise à la fusionner avec le pinhole "
                                    "plutôt qu'à seulement la confronter.",
                        # levier 20 : distance de contact par la carte de profondeur —
                        # INDÉPENDANTE de la bbox (levier 1) : les deux SE FUSIONNENT ;
                        # σ croît fort au-delà de 15-20 m (§[E]), non chiffrée : declared.
                        estimates='distance', estimate_field='depth_distance_m',
                        uncertainty={'model': 'declared',
                                     'note': 'σ croît au-delà de 15-20 m (§[E]) ; jamais exécuté'},
                        derived_from=['depth_map'])],
      cost={'vram_gb': 8})

_spec('depth_ground_plane', 'Plan de sol par profondeur (usage 4)',
      "ÉTAGE 2 (CALCUL, CPU) : relit les cartes stockées (DepthFrame, par depth_analysis), déprojette "
      "la zone roulable → RANSAC (brique pure geometry.depth_ground_plane) → plan de sol. Sous ⚑ "
      "depth_estimation, PERSISTE ground_calib avec source='depth' au lieu de la recherche "
      "homographique ; l'A/B se lit sur placement_spread. AUCUNE ré-inférence GPU. Signe du pitch "
      "validé (test CPU) ; gain à confirmer au 1er run GPU.",
      FC.INDICATOR, 'cam_analyzer.utils.homography_estimator:store_ground_calib',
      ['vision', 'geo', 'depth', 'monocular', 'needs-calibration'],
      inputs=[PortSpec('depth', DT.DEPTH_MAP, description='Cartes de profondeur stockées (DepthFrame).'),
              PortSpec('detections', DT.DETECTIONS, required_fields=['polygon'],
                       description='Masque roulable (road_mask) par caméra.'),
              PortSpec('track', DT.GEO_TRACK, required_fields=['lat', 'lon'], group='reference',
                       description="Trace de la navette : situe les cartes de profondeur dans "
                                   "la session (elle n'entre pas dans l'ajustement du plan).")],
      outputs=[PortSpec('ground_calib', DT.SCALAR,
                        produced_fields=['pitch_deg', 'height_m', 'source'],
                        description="Même grandeur que `ground_calib`, obtenue par une donnée "
                                    "native DIFFÉRENTE : `source` dit laquelle a servi — c'est "
                                    "ce champ qui rend l'A/B lisible.",
                        # levier 19 : le même angle que ground_calib, par une donnée native
                        # DIFFÉRENTE (carte de profondeur) — c'est ce qui rend les deux
                        # confrontables ET fusionnables ; σ = résidu RANSAC, non exposé.
                        estimates='ground_plane', estimate_field='pitch_deg',
                        uncertainty={'model': 'declared', 'note': 'résidu RANSAC non exposé'},
                        derived_from=['depth_map', 'segmentation'])],
      cost={'cpu_bound': True})

_spec('depth_calc', 'Calculs profondeur (passe)',
      "La PASSE `depth_calc` du volet (session-wide, CPU) : relit les DepthFrame stockées et "
      "enchaîne les deux calculs catalogués à part — `depth_ground_plane` (plan de sol, "
      "store_ground_calib source='depth') puis `depth_distance_report` (cross-check). Déclarée "
      "comme passe pour que le pipeline soit exportable nœud par nœud (D13).",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_depth_calc_task', ['vision', 'geo', 'depth', 'monocular'],
      inputs=[PortSpec('depth', DT.DEPTH_MAP, description='Cartes stockées (DepthFrame).'),
              PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'depth_distance_m'],
                       description="Détections portant DÉJÀ leur profondeur de contact : cette "
                                   "passe RELIT, elle ne ré-infère jamais (aucun GPU).")],
      outputs=[PortSpec('ground_calib', DT.SCALAR, produced_fields=['pitch_deg', 'height_m', 'source'],
                        description="Sortie de `depth_ground_plane`, réémise ici parce que la "
                                    "passe enchaîne les deux calculs."),
               PortSpec('depth_report', DT.SCALAR,
                        produced_fields=['disagree_pinhole_m', 'disagree_homography_m'],
                        description="Sortie de `depth_distance_report`, même raison.")],
      cost={'cpu_bound': True})

_spec('lane_map_recalage', 'Recalage voie + carte (passe)',
      "La PASSE `lane_map_recalage` du volet (session-wide, CPU + réseau IGN) : projette au sol "
      "les lignes YOLOPv2 de la caméra avant (repère véhicule), collecte les tronçons BD TOPO le "
      "long du parcours, et appelle la brique pure `lane_map_recalage` (rattachement continu de "
      "`gps_map_match`). Écrit la correction latérale + cap de la navette ; appliquée sous "
      "⚑ lane_map_recalage au point d'ingestion unique de la pose.",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_lane_map_recalage_task', ['geo', 'gnss', 'lanes', 'ign'],
      inputs=[PortSpec('track', DT.GEO_TRACK, required_fields=['ts', 'lat', 'lon'],
                       description='Trace GPS de la session (filtrée si ⚑ shuttle_filter).'),
              PortSpec('lanes', DT.DETECTIONS, required_fields=['polygon'],
                       description='Lignes de voie YOLOPv2 (road_mask) de la caméra avant.',
                       group='reference')],
      outputs=[PortSpec('track', DT.GEO_TRACK,
                        produced_fields=['de_m', 'dn_m', 'dh_deg', 'anchored'],
                        description="Correction de la pose navette (est, nord, cap) par instant, "
                                    "stockée dans `results_summary['lane_map_recalage']`.")],
      cost={'cpu_bound': True, 'network': True})

_spec('ground_relief', 'Relief du sol (passe)',
      "La PASSE `ground_relief` du volet (session-wide, réseau IGN) : altitudes du terrain (LiDAR HD, 0,5 m) de la "
      "zone du parcours, par la fonction `ign_elevation_grid`, rangées avec les sorties de la session. Sous "
      "⚑ ground_relief, chaque point au sol lu par une caméra est cherché là où son rayon rencontre ce terrain "
      "et non un plan. Rapport : de combien il déplace un point à 10, 20 et 30 m le long du parcours. "
      "Zone sans altitude publiée : la passe échoue et le dit.",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_ground_relief_task', ['geo', 'ign', 'relief'],
      inputs=[PortSpec('track', DT.GEO_TRACK, required_fields=['ts', 'lat', 'lon'],
                       description='Trace GPS de la session : la zone à télécharger.'),
              PortSpec('ground_calib', DT.SCALAR, optional=True, required_fields=['height_m'],
                       description="Hauteur des caméras, pour le rapport seul.", group='reference')],
      outputs=[PortSpec('elevation', DT.TABLE, produced_fields=['z', 'box'],
                        description="Grille d'altitudes (fichier de la session) ; rapport dans "
                                    "`results_summary['ground_relief']`.")],
      cost={'network': True})

_spec('object_dimensions', 'Dimensions des objets (passe)',
      "La PASSE `object_dimensions` du volet (session-wide, CPU) : pour chaque objet (segment continu "
      "d'un identifiant de suivi local), compare sur ses vues PROCHES (moins de 15 m, boîte entière) la "
      "projection sol du bas de boîte — indépendante de sa taille — à la distance par la hauteur de "
      "boîte, et appelle la brique pure `object_height_scales`. Range un facteur de hauteur RELATIF par "
      "objet ; servi sous ⚑ object_dimensions par le tracking 360° et les indicateurs. Contrôle : "
      "l'écart à la projection sol entre 15 et 25 m, avant et après le facteur (`held_out_agreement`). "
      "Et, quand les détections portent leur contour (passe « Contours des objets »), la largeur et la "
      "longueur au sol lues sur la ligne basse du contour (`object_footprints`) — en RAPPORT seul, par "
      "caméra : la médiane d'une classe connue mesure l'échelle de sa projection sol.",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_object_dimensions_task', ['vision', 'distance', 'per-object'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'class_name', 'track_id',
                                                                    'distance_m'],
                       description="Détections stockées, avec leur distance par la hauteur de boîte "
                                   "(passe « Distance »). La passe RELIT, elle ne ré-infère jamais."),
              PortSpec('ground_calib', DT.SCALAR, required_fields=['pitch_deg', 'height_m'],
                       description="Calibration sol par caméra : la RÉFÉRENCE. Sans elle, rien ne se "
                                   "mesure (la passe le dit et échoue).", group='reference'),
              PortSpec('contours', DT.DETECTIONS, optional=True, required_fields=['polygons'],
                       description="Contours de segmentation des détections (passe « Contours des "
                                   "objets ») : sans eux, pas de rapport de largeur et longueur.",
                       group='reference')],
      outputs=[PortSpec('object_scales', DT.TABLE,
                        produced_fields=['camera', 'track_id', 'frame_start', 'frame_end', 'relative'],
                        description="Un facteur par objet mesuré, rangé dans `config['object_scales']` ; "
                                    "multiplie la distance par la hauteur de boîte de CET objet. "
                                    "Pas de facette estimateur : un facteur d'échelle n'est pas une "
                                    "grandeur du vocabulaire fermé (`ESTIMATED_QUANTITIES`) — c'est la "
                                    "distance qu'il corrige qui en est une.")],
      cost={'cpu_bound': True})

_spec('camera_intrinsics', 'Champ des caméras (mesuré)',
      "La PASSE `camera_intrinsics` (session-wide, CPU) : relit les vidéos avant/arrière aux "
      "virages francs de la trace, mesure la rotation vue dans l'image (`geometry.ego_rotation`, "
      "focale supposée) contre le cap GPS, en tire la focale réelle "
      "(`focal_scale_from_rotation`) et le champ de vue horizontal et vertical (pixels carrés). "
      "Puis l'ORIENTATION DE MONTAGE de toutes les caméras, virages et lignes droites, par le "
      "mouvement connu (`geometry.known_motion_yaw`, focale connue) ; la caméra avant en est le "
      "contrôle. Appliqués sous ⚑ measured_camera_fov et ⚑ measured_camera_yaw (latérales seules) "
      "par `camera_geometry`.",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_camera_intrinsics_task', ['vision', 'calibration', 'gnss'],
      inputs=[PortSpec('track', DT.GEO_TRACK, required_fields=['ts', 'lat', 'lon', 'heading'],
                       description='Trace de la session : le cap GPS EN ROULANT est la référence, '
                                   'et le mouvement de la navette pour l\'orientation de montage.'),
              PortSpec('video', DT.DETECTIONS, required_fields=['frame_number'],
                       description='Vidéos des quatre caméras (lues image par image) : avant/arrière '
                                   'pour le champ, toutes pour l\'orientation.',
                       group='reference')],
      outputs=[PortSpec('camera_intrinsics', DT.SCALAR,
                        produced_fields=['fov_h', 'fov_v', 'fx_px', 'scale', 'n', 'mount_yaw',
                                         'yaw_control'],
                        description="Champ de vue mesuré par caméra (avant/arrière) et orientation "
                                    "de montage (`mount_yaw` : lacet, tangage, distorsion, retard de "
                                    "la trace, verdict `applicable`) par caméra, plus le contrôle "
                                    "avant (`yaw_control`), stockés dans "
                                    "`results_summary['camera_intrinsics']`, avec le recoupement "
                                    "par l'échelle latérale du recalage voie + carte.")],
      cost={'cpu_bound': True})

_spec('visual_yaw', 'Cap visuel (rotation vue)',
      "La PASSE `visual_yaw` (session-wide, CPU) : relit la vidéo avant et mesure, paire d'images "
      "par paire d'images, la rotation de la navette (`geometry.ego_rotation`, focale MESURÉE par "
      "`camera_intrinsics`) aux seuls instants où elle roule — arrêtée, un véhicule non holonome ne "
      "tourne pas et l'image ne montre que les autres usagers. Seconde source de cap, indépendante "
      "du GPS ; le filtre navette l'intègre là où il tenait le cap (⚑ visual_heading).",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_visual_yaw_task', ['vision', 'ego-motion'],
      inputs=[PortSpec('video', DT.DETECTIONS, required_fields=['frame_number'],
                       description='Vidéo de la caméra avant, lue image par image.'),
              PortSpec('camera_intrinsics', DT.SCALAR, required_fields=['fx_px'], group='reference',
                       description='Focale MESURÉE : sans elle, les rotations vues sont fausses de ×1,87.'),
              PortSpec('track', DT.GEO_TRACK, required_fields=['ts', 'speed_f_kmh'], group='reference',
                       description="Vitesse lissée de la navette : ne mesurer qu'en roulant.")],
      outputs=[PortSpec('visual_yaw', DT.TIMESERIES, produced_fields=['ts', 'yaw_deg'],
                        description="Rotation vue par paire d'images analysée (temps GPS), stockée "
                                    "dans `results_summary['visual_yaw']`.",
                        # levier : 2ᵉ source de cap, indépendante du GPS — validée sur les 115
                        # segments tenus (p90 30,5° → 16,9°) ; σ par paire non exposée en champ
                        estimates='yaw', estimate_field='yaw_deg',
                        uncertainty={'model': 'declared',
                                     'note': 'résidu médian de la paire ≤ 2 px, paires au-delà écartées'},
                        derived_from=['image'])],
      cost={'cpu_bound': True})

_spec('depth_distance_report', 'Cross-check distance & reflets par profondeur (usages 3+1)',
      "ÉTAGE 2 (CALCUL, CPU) : LECTURE PURE des depth_distance_m déjà stockés par depth_analysis. "
      "MESURE-ET-RAPPORT (ne bascule AUCUNE source) : 3ᵉ source de distance indépendante (désaccord "
      "↔pinhole / ↔homographie = usage 3 ; confirmation des reflets = usage 1). Chaque usage écrit sa "
      "ligne A/B console ; résumé dans results_summary['depth_report']. AUCUNE ré-inférence GPU.",
      FC.ENRICHER, 'cam_analyzer.utils.depth_estimator:depth_distance_report',
      ['vision', 'geo', 'depth', 'monocular', 'ab-metric'],
      inputs=[PortSpec('detections', DT.DETECTIONS,
                       required_fields=['bbox', 'distance_m', 'depth_distance_m'],
                       description="Détections portant les DEUX distances — celle du pinhole "
                                   "et celle de la profondeur : c'est leur ÉCART qui est la "
                                   "mesure, aucune des deux n'est corrigée.")],
      outputs=[PortSpec('depth_report', DT.SCALAR,
                        produced_fields=['disagree_pinhole_m', 'disagree_homography_m'],
                        description="Désaccords en mètres entre sources de distance. RAPPORT "
                                    "SEUL : cette passe ne bascule aucune source.")],
      cost={'cpu_bound': True})

# ── Structure routière (apprise / marquée) ────────────────────────────────────
_spec('learned_branches', 'Branches apprises du trafic', "Voies croisantes aux intersections apprises "
      "des trajectoires monde des véhicules.",
      FC.AGGREGATE, 'cam_analyzer.utils.intersection_branches:learn_branches', ['geo', 'per-section'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['world_en', 'global_track_id'],
                       description="Trajectoires monde des AUTRES véhicules : c'est leur "
                                   "passage répété qui révèle les voies, sans carte."),
              PortSpec('track', DT.GEO_TRACK, group='reference',
                       description="Trace de la navette — situe l'intersection observée.")],
      outputs=[PortSpec('branches', DT.SEGMENTS, produced_fields=['bearing_deg', 'width_m', 'a', 'b'],
                        description="Une branche par voie apprise : `a`/`b` en bornent le "
                                    "segment monde, `bearing_deg` donne son azimut. APPRISES "
                                    "du trafic, donc absentes si personne n'est passé.")])

_spec('world_markings', 'Marquages SAM3 en monde', "stop_line/crossing projetés au sol et agrégés "
      "multi-passages (bornes d'intersection).",
      FC.AGGREGATE, 'cam_analyzer.utils.marking_world:aggregate_markings', ['vision', 'geo', 'per-section'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['polygon', 'label'],
                       description="Marquages segmentés en coordonnées IMAGE (sortie SAM3) — "
                                   "c'est cette passe qui les projette au sol."),
              PortSpec('track', DT.GEO_TRACK, group='reference',
                       description="Pose de la navette à chaque passage : elle fournit la "
                                   "projection image→monde et permet d'AGRÉGER les passages "
                                   "successifs sur un même marquage.")],
      outputs=[PortSpec('markings', DT.SEGMENTS, produced_fields=['a', 'b', 'label', 'bearing_deg'],
                        description="Marquages en MONDE, un segment `a`→`b` par marquage, "
                                    "consolidés sur plusieurs passages.")])

_spec('ortho_recalage', 'Recalage absolu ortho', "Segmente les passages piétons sur l'orthophoto IGN et "
      "mesure le décalage avec les crossings caméra (offset de recalage GPS/projection).",
      FC.INDICATOR, 'cam_analyzer.tasks:compute_ortho_recalage_task', ['vision', 'geo', 'gpu'],
      inputs=[PortSpec('markings', DT.SEGMENTS, required_fields=['a', 'b', 'label'],
                       description="Marquages vus par la CAMÉRA et projetés au monde — le côté "
                                   "mesuré de la comparaison ; l'orthophoto fournit l'autre."),
              PortSpec('road_map', DT.ROAD_MAP, optional=True, group='reference',
                       description="Référentiel routier, OPTIONNEL : sert au masquage satellite "
                                   "(bâti) qui pondère la confiance, pas au calcul de l'offset.")],
      outputs=[PortSpec('recalage', DT.SCALAR, produced_fields=['de_m', 'dn_m'],
                        description="Décalage est/nord en mètres entre marquages caméra et "
                                    "orthophoto — la SEULE position absolue de la chaîne. "
                                    "MESURE seule : l'appliquer est le rôle d'`ortho_correction`.",
                        # levier 21 : la seule POSITION ABSOLUE de la chaîne (2,93 E / 4,2 N m
                        # mesurés) — orthophoto ∘ marquages caméra ; σ = dispersion par
                        # intersection, non exposée en champ.
                        estimates='offset', estimate_field='de_m',
                        uncertainty={'model': 'declared',
                                     'note': 'dispersion par intersection dans le rapport'},
                        derived_from=['orthophoto', 'segmentation'])])
_spec('marking_control', 'Contrôle des caméras (passages piétons IGN)',
      "Métrique #8, la seule à vérité INDÉPENDANTE des caméras (2026-12-20) : pour chaque caméra qui "
      "porte des passages piétons SAM3 (`sam3_positions` du profil), bord de contact projeté par SA "
      "calibration et placé en monde, confronté au bord du même passage segmenté sur l'orthophoto, par "
      "tranche de portée, sous deux poses de la navette (GPS sans recalage, recalée par la voie). Une "
      "erreur de pose se lit sur toutes les caméras et baisse avec le recalage ; une erreur de caméra lui "
      "est propre et croît avec la portée. Calcul via la brique commune WAMA Data "
      "`geometry.reference_gap_by_range` (pure). Même passe, mêmes images (2026-12-21) : la position de "
      "la NAVETTE le long de la route — les bandes vues à moins de 15 m glissées le long de la route "
      "jusqu'à tomber dans les passages de l'orthophoto ; par fenêtre, la médiane des glissements des "
      "images prises au niveau du passage (la part de la caméra s'y annule), son intervalle à 95 % et sa "
      "pente par caméra (brique pure `geometry.landmark_abeam_offset`). Une mesure, que seule la "
      "correction ortho lit, sous ⚑ abeam_anchors (2026-12-23) : ses passages au niveau d'un passage "
      "piéton y deviennent les ancres. Mêmes images encore (2026-12-23) : l'INCLINAISON de chaque caméra "
      "qui rend aux bandes vues entières la largeur du passage sur l'orthophoto — indépendante de la pose "
      "de la navette et des autres caméras (brique pure `geometry.landmark_length_parameter`) ; sous "
      "⚑ marking_pitch, servie à la suite du contrôle et, par la projection commune, au tracking, aux "
      "dimensions et au TTC/PET.",
      FC.INDICATOR, 'cam_analyzer.tasks:compute_marking_control_task',
      ['geo', 'placement-quality', 'ab-metric', 'ground-truth'],
      inputs=[PortSpec('markings', DT.DETECTIONS, required_fields=['label', 'polygon'],
                       description="Passages piétons SAM3 de chaque caméra, en coordonnées image."),
              PortSpec('recalage', DT.SCALAR, required_fields=['de_m', 'dn_m'], group='reference',
                       description="Passages segmentés sur l'orthophoto par `ortho_recalage` "
                                   "(`ortho_markings`) : la référence.")],
      outputs=[PortSpec('marking_control', DT.TABLE,
                        produced_fields=['cameras', 'pose_along', 'windows_with_ortho', 'tracks',
                                         'length_pitch', 'length_pitch_applied'],
                        description="Par caméra et par pose, une ligne par tranche de portée : écart "
                                    "médian et p90 au bord du passage de référence, part radiale "
                                    "médiane (> 0 : la caméra place trop près). PLUS BAS = MEILLEUR. "
                                    "`pose_along`, par pose : erreur de la navette le long de la route "
                                    "par fenêtre (> 0 : dessinée en arrière), σ et intervalle à 95 %, "
                                    "pente par caméra, et les images retenues pour rejouer l'analyse. "
                                    "`length_pitch`, par caméra : inclinaison par la longueur des bandes "
                                    "(°), intervalle à 95 %, bandes et passages, tangage et hauteur de la "
                                    "calibration de départ ; `length_pitch_applied` (sous ⚑ marking_pitch) "
                                    "celles servies.")])
_spec('ortho_correction', 'Correction de trajectoire (ortho)',
      "CALCULE les ancres de correction tirées du recalage mesuré ; la bascule ⚑ ortho_correction "
      "choisit à la lecture de les appliquer (serveur : `ego_pose.effective_gps_track` ; affichage : "
      "même interpolation). "
      "Mesure PAR PASSAGE (2026-10-01) : à chaque traversée, écart LE LONG DE LA MARCHE entre le "
      "bord proche d'un passage piéton vu par la caméra avant et le même passage sur l'orthophoto. "
      "La médiane des passages (constante dans le repère véhicule) est le biais de PROJECTION caméra "
      "et n'est PAS appliquée ; le reste de chaque passage, rapporté à son cap, corrige le GPS — "
      "seulement si des passages de sens opposés le rendent séparable. Ancres datées en temps GPS, "
      "de portée limitée (±60 s), atténuées là où le ciel est dégagé (masquage satellite BD TOPO). "
      "Sous ⚑ abeam_anchors (2026-12-23) : les ancres viennent des passages de la navette AU NIVEAU du "
      "passage piéton (`marking_control`, caméras latérales), à poids entier, seulement ceux qui disent "
      "leur incertitude ; la caméra avant devient le contrôle indépendant (dispersion de son écart, sans "
      "puis avec la correction). Sous ⚑ abeam_front_fallback en plus (2026-12-23) : les passages "
      "qu'aucune de ces ancres n'atteint reprennent l'ancre de la caméra avant, calculée comme sans "
      "⚑ abeam_anchors (`trajectory_offset.fill_unreached`) ; le contrôle reste sur les seules ancres au "
      "niveau. "
      "Séparée de la mesure : recalibrer ne relance pas la segmentation SAM3 des tuiles ortho.",
      FC.TRANSFORM, 'cam_analyzer.tasks:compute_ortho_correction_task', ['geo', 'gnss'],
      inputs=[PortSpec('recalage', DT.SCALAR, required_fields=['de_m', 'dn_m'],
                       description="Passages piétons segmentés sur l'orthophoto par `ortho_recalage` "
                                   "(`ortho_markings`), confrontés aux marquages SAM3 de la caméra "
                                   "avant, frame par frame."),
              PortSpec('marking_control', DT.TABLE, required_fields=['pose_along'], optional=True,
                       group='reference',
                       description="Sous ⚑ abeam_anchors : la position de la navette le long de la route "
                                   "au niveau de chaque passage piéton (`pose_along`, σ et instant par "
                                   "passage), mesurée par la passe « Contrôle des caméras ».")],
      outputs=[PortSpec('ortho_correction', DT.TABLE,
                        produced_fields=['anchors', 'camera_bias', 'passes', 'measure',
                                         'sky_mask_deg', 'report'],
                        description="Ce qui est PERSISTÉ de la correction : les `anchors` "
                                    "(quelques repères, jamais une trace dupliquée — tout "
                                    "consommateur rejoue l'interpolation), le `camera_bias` "
                                    "écarté à dessein, les `passes` mesurés (écart le long de la "
                                    "marche par traversée) et le rapport de `measure`, et le "
                                    "masquage de ciel qui atténue la correction là où le GPS est "
                                    "déjà bon.")])

_spec('shuttle_filter', 'Filtre de trajectoire navette (Kalman+RTS)',
      "Lisse position et cap de la NAVETTE (brique pure driving.ego_track_filter), stocke la "
      "trace filtrée ; la bascule ⚑ shuttle_filter choisit à la lecture entre brut et filtré, "
      "au point d'ingestion unique (serveur + affichage). Rapport A/B : déplacement RMS, écart "
      "de cap médian, part de cap tenu.",
      FC.ENRICHER, 'cam_analyzer.utils.ego_pose:compute_shuttle_filter', ['geo', 'gnss', 'ego-motion', 'ab-metric'],
      inputs=[PortSpec('track', DT.GEO_TRACK, required_fields=['lat', 'lon'],
                       description="Trace BRUTE de la navette, telle que décodée du `.rec`.")],
      outputs=[PortSpec('track', DT.GEO_TRACK,
                        produced_fields=['lat_f', 'lon_f', 'heading_f', 'speed_f_kmh', 'heading_f_held'],
                        description="Trace filtrée en champs SÉPARÉS (`_f`) : le brut n'est "
                                    "jamais écrasé, c'est la bascule ⚑ qui choisit à la "
                                    "lecture. `heading_f_held` marque les caps TENUS (navette "
                                    "quasi immobile) — un cap tenu n'est pas une mesure.",
                        # levier 15 : MÊME facette que la brique pure `ego_track_filter` qu'elle
                        # délègue (σ 3° mesurée sur trace synthétique, provisoire ; cap tenu =
                        # pas une mesure). Une seule donnée native : gps.
                        estimates='heading', estimate_field='heading_f',
                        uncertainty={'model': 'held', 'field': 'heading_f_held', 'sigma': 3.0},
                        derived_from=['gps'])],
      cost={'cpu_bound': True})

# ── Évènements / indicateurs métier ───────────────────────────────────────────
_spec('lane_events', 'Évènements de voie', "Franchissements/attributions de voie par objet.",
      FC.DETECTOR, 'cam_analyzer.tasks:compute_lane_events_task', ['vision'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'track_id'],
                       description="Détections suivies : un franchissement est un CHANGEMENT "
                                   "de voie d'une même piste, il ne se lit pas sur une frame.")],
      outputs=[PortSpec('events', DT.EVENTS, produced_fields=['time', 'type', 'lane'],
                        description="Un événement daté par franchissement ou attribution de "
                                    "voie ; `lane` nomme la voie concernée.")])

_spec('temporal_segments', 'Segments temporels', "Détecte les segments temporels d'intérêt (approche, "
      "suivi, transverse) par objet.",
      FC.DETECTOR, 'cam_analyzer.tasks:compute_temporal_segments_task', ['vision', 'geo'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['bbox', 'track_id', 'distance_m'],
                       description="Détections suivies ET distancées : c'est l'ÉVOLUTION de la "
                                   "distance le long d'une piste qui distingue une approche "
                                   "d'un suivi ou d'un passage transverse.")],
      outputs=[PortSpec('segments', DT.EVENTS, produced_fields=['start', 'end', 'type'],
                        description="Plages temporelles d'intérêt par objet. ⚠ Typé `events` "
                                    "et non `segments` : ces plages sont rattachées à un objet "
                                    "suivi, pas à la session.")])

_spec('conflicts', 'Conflits', "Détecte les conflits (approche frontale, suivi rapproché, dépassement…) "
      "à partir des segments et des trajectoires.",
      FC.DETECTOR, 'cam_analyzer.tasks:compute_conflict_events_task', ['vision', 'geo'],
      inputs=[PortSpec('segments', DT.EVENTS, required_fields=['start', 'end', 'type'],
                       description="Plages d'intérêt par objet (sortie de `temporal_segments`) "
                                   "— elles bornent QUAND chercher un conflit."),
              PortSpec('detections', DT.DETECTIONS,
                       description="Trajectoires sur ces plages — elles disent QUI est en "
                                   "conflit avec qui. Aucun champ n'est exigé ici : la passe "
                                   "lit ce que la session a stocké.")],
      outputs=[PortSpec('conflicts', DT.EVENTS, produced_fields=['time', 'type', 'severity'],
                        description="Un événement daté par conflit détecté, gradué par "
                                    "`severity`. C'est la sortie MÉTIER de la chaîne.")])

# `indicators` = la clé de la PASSE (registre `pass_tracking.PASSES`, `compute_indicators_task`) ; la
# fonction s'appelait `prediction` jusqu'au 2026-09-09 — un nom pour trois objets (passe, tâche,
# fonction), sinon le registre des passes ne peut pas dériver son nœud sans table de traduction.
_spec('indicators', 'Indicateurs prédiction (TTC/PET)', "TTC/PET par prédiction de trajectoire (ré-annotation "
      "des détections, sans re-détection).",
      FC.ENRICHER, 'cam_analyzer.tasks:compute_indicators_task', ['geo', 'per-vehicle'],
      inputs=[PortSpec('detections', DT.DETECTIONS, required_fields=['world_en', 'global_track_id'],
                       description="Trajectoires MONDE suivies : la prédiction extrapole une "
                                   "trajectoire, ce qui exige des positions comparables entre "
                                   "caméras — donc `world_en`, pas la bbox.")],
      outputs=[PortSpec('detections', DT.DETECTIONS, produced_fields=['prediction_ttc', 'prediction_pet'],
                        description="Les mêmes détections, RÉ-ANNOTÉES : temps avant collision "
                                    "et temps post-empiètement, tous deux PRÉDITS par "
                                    "extrapolation — jamais observés.",
                        # levier 43 : extrapolation des trajectoires monde (bbox ∘ gps).
                        estimates='ttc', estimate_field='prediction_ttc',
                        uncertainty={'model': 'declared', 'note': 'aucune mesure A/B (§C)'},
                        derived_from=['bbox', 'gps'])])

# Tableaux PAR VÉHICULE (2026-10-29, Fabien) : la sortie métier lisible — une ligne par véhicule
# susceptible de s'insérer à une intersection, une ligne par dépassement. Le calcul est PUR
# (`wama_data.functions.driving.vehicle_interactions`) ; la passe le nourrit de ce que la session a stocké.
_spec('vehicle_tables', 'Tableaux par véhicule (insertions, dépassements)',
      "Une ligne par véhicule susceptible de s'insérer dans une intersection (t0/t1/t2, distances à la "
      "navette, TTC/PET, véhicule à l'arrière de la navette) et une ligne par dépassement (côté, écart "
      "latéral, vitesses, rabattement), dans le repère de la trajectoire de la navette.",
      FC.DETECTOR, 'cam_analyzer.tasks:compute_vehicle_tables_task', ['geo', 'per-vehicle', 'report'],
      inputs=[PortSpec('detections', DT.DETECTIONS,
                       required_fields=['world_en', 'world_vel', 'global_track_id'],
                       description="Trajectoires MONDE suivies et lissées (tracking 360°), annotées "
                                   "TTC/PET par la passe Indicateurs."),
              PortSpec('windows', DT.EVENTS, required_fields=['start', 'end'],
                       description="Fenêtres d'intersection : seules les insertions y sont cherchées.")],
      outputs=[PortSpec('insertions', DT.TABLE,
                        produced_fields=['id', 'intersection', 't0_s', 't1_s', 't2_s', 'd0_m', 'd1_m', 'd2_m',
                                         'gap_to_shuttle_at_t1_m', 'dmin_m', 'ttc_min_s', 'pet_s'],
                        description="Une ligne par véhicule susceptible de s'insérer."),
               PortSpec('overtakes', DT.TABLE,
                        produced_fields=['id', 'direction', 'side', 't_alongside_s', 'lateral_gap_min_m',
                                         'cut_in'],
                        description="Une ligne par dépassement.")])


# ── Le PIPELINE lui-même (D13 ③, 2026-09-09) ──────────────────────────────────
# Le registre des passes (`pass_tracking.PASSES`) s'inscrit comme source de manifeste
# `pipeline` sous la clé `cam_analyzer` : chaque passe est un nœud `function` (les specs
# ci-dessus), chaque dépendance un lien. Exporté par `manifest_export --kind pipeline`.
# Import paresseux : `pass_tracking` n'importe rien de Django au module, mais `function_specs`
# est chargé par `apps.ready()` et par `load_all()` hors cycle — la fabrique n'est appelée
# qu'à l'extraction.
from wama.common.manifests.builtin.pipeline import register_pipeline_source  # noqa: E402


def _pipeline_factory(key):
    def factory():
        from wama_lab.cam_analyzer.utils.pass_tracking import pipeline_manifest
        return pipeline_manifest(key)
    return factory


# Le complet et ses deux étages (sous-pipelines, ROUTE §10.6 3.4) — les clés de
# `pass_tracking.PIPELINES`, recopiées ici : importer `pass_tracking` au chargement du catalogue
# est évité (cf. ci-dessus) ; `tests_pass_registry` garde l'égalité des deux listes.
for _key in ('cam_analyzer', 'cam_analyzer.analyse', 'cam_analyzer.calcul'):
    register_pipeline_source(_key, _pipeline_factory(_key))
