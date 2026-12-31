# Cam Analyzer — Chaîne de traitement de bout en bout

> **But** : document de référence expliquant TOUTE la chaîne, de la vidéo brute aux
> indicateurs d'intersection — étape par étape, avec les formules, les fichiers, les
> paramètres de calibration et les limites connues.
> **Voir aussi** : [`CAM_ANALYZER_CHANGELOG.md`](CAM_ANALYZER_CHANGELOG.md) (traçabilité +
> **État courant & RESTE À FAIRE** en tête), [`projects/ENA_CASA.md`](projects/ENA_CASA.md)
> (spécificités **projet** : données, calibration, rig — hors app générique),
> `docs/construction/archive/AUDIT_CAM_ANALYZER_VUE_DE_DESSUS_2026-07-15.md` (audit fondateur).
> Le raisonnement de conception (ex-`DISTANCE_DESIGN`) est désormais **absorbé** ci-dessous
> (§ Conception & justification) ; l'ancien doc est dans `archive/`.

> **Piliers de doc (3, rôles nets)** : `README` = carte d'entrée (modules/API/limites) ·
> **ce document** = comment ça marche + pourquoi (DOIT matcher le code) · `CHANGELOG` =
> historique + backlog + non-régression. Un changement de comportement ne touche que
> **CHAINE (si la logique change) + CHANGELOG (toujours)**.

Dernière mise à jour : **2026-09-05** (inventaire exhaustif mesuré dans le code — §INVENTAIRE ;
corrections §[2] IMU, §[4] voie ancienne, §[7] paramètres). Photo précédente : 2026-07-21.

---

## Vue d'ensemble

```
vidéos 4 caméras (RTMaps)          données véhicule (RTMaps)
        │                                   │
   [1] Analyse par caméra              [2] Piste GPS + capteurs
   YOLO+BoTSORT, YOLOPv2, SAM3         (ego_pose.py : cap = bearing entre fixes)
        │                                   │
   [3] Distances & vitesses (pinhole)       │
   [4] Projection sol (⚑ auto_ground_calib  │
       OFF ; ortho 2b ⚑ortho_correction)    │
        │                                   │
        └────────────┬──────────────────────┘
                     ▼
   [5] Repère ego → véhicule (pinhole_ego + cam_to_vehicle : FOV H, yaw, bras de levier)
                     ▼
   [6] Repère véhicule → monde (pose GPS interpolée, cap circulaire)
                     ▼
   [7] Tracking global 360° (hand-off inter-caméras, stationnés, classe stable, fantômes)
                     ▼
   [8] Prédiction TTC/PET par trajectoire
                     ▼
   [9] Vue de dessus (rendu live)      [10] Indicateurs d'intersection (conflits)
```

---

## [1] Analyse par caméra — `tasks.py` (`process_session_task`)

*(Corrigé le 2026-10-31 : `analyze_session_task` n'existe pas, la tâche est
`process_session_task`, `tasks.py:699` ; et le tracker est BoTSORT, pas ByteTrack.)*

Chaque caméra (`front`, `rear`, `left`, `right`) est analysée indépendamment :

- **YOLO + BoTSORT** (défaut Ultralytics : `profile.tracker` vaut `'botsort'`, `models.py:112`,
  mais n'atteint pas `model.track()` — `_track_base` ne passe aucun `tracker=`, `tasks.py:1045`,
  cf. §H ①) : détections avec `track_id` **par-caméra** (⚠ le même véhicule a un
  `track_id` différent sur chaque vue — l'ID unifié est `global_track_id`, étape [7]).
- **YOLOPv2** (caméra avant, option 4 vues) : zone roulable + lignes de voie (`road_mask`).
- **SAM3** : marquages au sol (`sam3_marking`), fenêtré sur les intersections.
- Attribution de voie (`lane_partition.py`, avant uniquement).

Persistance : `DetectionFrame.detections` = liste de dicts JSON, **dans l'espace pixel natif
de chaque caméra** (front 384×248, left 408×244, rear 408×248, right 384×244 — vérifié en base).

## [2] Pose ego (GPS) — `ego_pose.py`

- Piste GPS **1 fixe / s**, chaque fixe porté par TROIS trames NMEA (RMC, GGA, GLL, reçues à +0,
  +0,1, +0,4 s, même position) : la trace se lit par `ego_pose.gps_fixes` (une entrée par fixe, à
  sa 1ʳᵉ réception ; cap et vitesse recalculés). ⚠ Corrigé le 2026-10-13 : lue entrée par entrée,
  la vitesse était nulle 2 fois sur 3 (« à l'arrêt 78 % du temps », vrai : 36 %) et la vue servait
  1 entrée sur 8 — d'où le « ~1 fixe / 2,7 s » qu'écrivait cette ligne, et un retard d'affichage
  jusqu'à 2,3 m. **Cap = bearing entre fixes consécutifs** (maintenu si
  déplacement < 0,30 m) → **bruité à faible vitesse** (±10-25°), c'est LA source d'erreur
  angulaire dominante (bras de levier : 8 m × 15° ≈ 2 m d'arc sur les objets).
- Synchro vidéo↔GPS : `ts = t_vidéo × scale + offset`, `(scale, offset) =
  prediction_adapter.gps_time_mapping(session)` — accesseur UNIQUE : `gps_time_scale`,
  `gps_time_offset` de la session, plus sous ⚑ `gps_latency` la **latence du GPS** mesurée par la
  passe « Cap visuel » (+0,55 s sur ENA_CASA, 2026-10-13 ; confirmée par l'accéléromètre et la
  vitesse Doppler). Tout consommateur de la pose navette convertit par
  `prediction_adapter.video_to_gps_time` — la calib sol 2a et les marquages monde passaient le temps
  vidéo brut jusqu'au 2026-09-28 (~20 s à ~5 min d'écart ; garde AST `tests_gps_time_base`). Seules
  les lignes du cap visuel restent en synchro brute : ce sont elles qui MESURENT la latence.
- Interpolation backend : `_shuttle_pose_at` (prediction_adapter) — position lerp, **cap
  en interpolation CIRCULAIRE** (plus court arc ; l'ancien lerp linéaire passait par 180°
  au wrap 359°→1° — navette plein nord = wrap permanent).
- Rendu JS : cap lissé par **moyenne circulaire sur ±2 fixes** (`updateTopDown`).
- ⚠ **Accéléromètre : parsé, stocké, JAMAIS CONSOMMÉ** (mesuré 2026-09-05 — → consommé depuis le
  2026-09-11 comme COMMANDE du filtre navette, ⚑ `imu_command`, OFF, §D.4 ⑦ : `ego_pose.py:270`
  lit `session.imu_track`, `:339` la bascule ; `profile.use_imu` reste sans effet, mesuré le
  2026-10-31 ; `git log -S` : un seul
  commit, celui qui a créé `imu_track` le 2026-07-09). `EgoPose.accel` n'est lu par aucune méthode ;
  `profile.use_imu` n'a aucun consommateur. **Aucun filtre (Kalman ou autre) ne s'applique à la
  navette** : position = GPS brut interpolé linéairement, cap = bearing entre fixes. Le Kalman+RTS
  de `trajectory_smoother` ne sert que les OBJETS mobiles (§[7]). Détail : §INVENTAIRE D.1.
  → **Comblé le même jour derrière ⚑ `shuttle_filter` (OFF)** : `ego_pose.effective_gps_track`
  est désormais le point d'accès UNIQUE de la pose pour tout ce qui POSITIONNE (tracker,
  prédiction, calib 2a, marquages, branches, artefacts) ; fenêtres et couverture restent sur le
  brut (elles délimitent l'analyse). Le lisseur a rejoint `wama_data.kinematics.rts_smoother`,
  `trajectory_smoother` délègue (non-régression sur empreinte).

## [3] Distances & vitesses — `distance_speed.py`

- **Distance pinhole par la HAUTEUR de bbox** : `distance_m = H_classe · f_y / h_bbox_px`
  avec `f_y = ih / (2·tan(FOV_V/2))`. C'est **la** distance de référence (affichée sur les
  vues caméra et utilisée partout).
- `DEFAULT_FOV_V_DEG` = **valeurs réelles du rig** : avant/arrière 61° (AXIS F4005-E 110°H),
  latérales 31° (AXIS F1015 réglées ~55°H). ⚠ Les sessions annotées AVANT le 2026-07-16
  utilisaient 60/90° → distances latérales ×3,6 trop courtes, **corrigées rétroactivement**
  via `dist_scale` (voir [5]). L'analyse trace `session.config['fov_v_used']` par caméra.
- **Vitesse relative** = dérivée de distance (régression fenêtrée ~0,6 s) — une voiture
  garée « affiche » la vitesse de la navette qui s'en approche (suffixe « rel. » dans l'UI).
- **TTC** = distance / vitesse de rapprochement (ratio → insensible à l'échelle de distance).

## [4] Projection sol — `ground_projection.py` + `homography_estimator.py` (⚑ `auto_ground_calib`, OFF)

État 2026-07-21 — **deux générations** de calibration sol :

- **Ancienne voie (passages piétons SAM3, `CameraView.ground_homography`)** — calibrée depuis les
  passages SAM3 (dimensions normées), écrivait `dist_longitudinal_m`/`dist_lateral_m`/`ground_xy`.
  **Prouvée biaisée** sur les données réelles (inversion de signe #546 ; profondeur non monotone #537
  : 23,5 m pinhole vs 6,8 m homographie). ⚠ **CONDITIONNÉE, pas débranchée** (corrigé 2026-09-05) :
  l'analyse l'applique dès que `profile.geometry_enabled ∧ camera.ground_homography`
  (`tasks.py:1274-1292`, `1383-1392`) — et la calibration SAM3 (`_calibrate_from_crossing_polygons`)
  **force `geometry_enabled=True`**. Consommateurs effectifs : `marking_world` (marquages sur la
  carte, **sans condition** si elle existe) et `lane_estimator` (largeur de voie) — **pas le
  tracker** (qui lit 2a et le pinhole), ni le JS pour les véhicules. Détail : §INVENTAIRE D.2.
- **Voie retenue (`homography_estimator.py`, étape 2a)** — l'angle (pitch/hauteur) est estimé par
  **étalement monde des stationnés** (auto-calibration, gain ×5 mesuré, cf. § Calibration sol) et
  stocké dans `session.config['ground_calib']`. Le tracker 360° l'applique via `ground_ego`
  **UNIQUEMENT si `auto_ground_calib` est ON** (défaut **OFF**) ; sinon → placement pinhole `[3]`.
- **Recalage ortho 2b** (`ortho_markings.py`, `compute_ortho_recalage_task`) : offset absolu par
  intersection via passages piétons SAM3 sur ortho IGN (~5,1 m mesuré). La MESURE reste un
  rapport (`results_summary['ortho_recalage']`) ; son **APPLICATION** passe depuis le 2026-09-28
  par la passe `ortho_correction` et ⚑ `ortho_correction` (défaut OFF), côté serveur
  (`ego_pose.effective_gps_track`, `utils/ego_pose.py:408`) et JS — cf. §INVENTAIRE A « Recalage
  ortho 2b ». *(Corrigé le 2026-10-31 : cette ligne disait « RAPPORT SEUL, NON appliqué au
  positionnement (bascule à venir) ».)*

> ⚠ **Placement mixte quand `auto_ground_calib` = ON** (gap G7, cf. CHANGELOG) : `ground_ego` retombe
> **silencieusement** sur le pinhole hors de portée utile → un A/B « ON vs OFF » compare *pinhole* à
> *sol+pinhole mélangé*. Toute mesure A/B doit s'appuyer sur `distance_source` ∈ {homography, pinhole}
> (présent par détection) pour être honnête.

Voir § **Calibration sol — plan complet** (angle par le mouvement / échelle par les marquages) et
`projects/ENA_CASA.md` §2 (valeurs de calibration du run ENA_CASA).

## [5] Repère caméra → véhicule — `prediction_adapter.py`

`camera_geometry(session)` = **source unique** de la géométrie par caméra
(défauts rig ENA surchargés par `session.config`) :

| Paramètre | Défauts rig | Surcharge session | Rôle |
|---|---|---|---|
| `yaw` | front 0°, right **75°**, rear 180°, left **−75°** | `config['camera_yaw']` (bouton 🧭 Yaw) ; sous ⚑ `measured_camera_yaw`, le lacet MESURÉ des latérales (passe « Champ des caméras », mouvement connu, contrôle avant) | orientation de montage — ENA_CASA mesuré 2026-10-02 : droite **67,5°**, gauche **−77,5°** |
| `fov_h`/`fov_v` latérales | table F1015 | `config['camera_fov']` — depuis le 2026-10-02 le V est saisi, le H en est DÉRIVÉ par les proportions de l'image (sténopé à pixels carrés, `square_pixel_fov`) | 97° × 53° (fiche, angles de bord à bord d'un objectif à distorsion) = deux focales sur 384×244 ; le sténopé à 53° V fait 76,2° H (droite), 79,6° H (gauche, 408 px) |
| `fov_h` | 110/55/110/55° | — | focale latérale `f_x = iw/(2·tan(FOV_H/2))` |
| `dist_scale` | `tan(fov_v_used/2)/tan(fov_v_réel/2)` | `config['fov_v_used']` (écrit par l'analyse) | correction des distances annotées avec un ancien FOV |
| `mount` | front (0, +4.5), sides (±1.0, +3.4), rear (0,0) | `config['camera_mount']` | bras de levier (origine = **CENTRE arrière** du véhicule ; le point GPS = antenne coin arrière droit y est ramené via `gps_antenna`) |

- `pinhole_ego(det, iw, ih, fov_v, fov_h_deg, dist_scale)` → (latéral, longitudinal) :
  longitudinal = `distance_m × dist_scale` ; **latéral = dm·(bcx − cx)/f_x** avec la focale
  **HORIZONTALE réelle** (l'ancienne focale verticale 60° supposée compressait ~1,6×).
  Rejette les bbox coupées au bord (x1≤8 ou x2≥iw−8 : cap/latéral non fiables).
- `cam_to_vehicle(lat, long, yaw, mount)` : rotation yaw + translation bras de levier.
  Sans le mount, tous les objets avant étaient dessinés ~4,5 m trop près de la navette.

## [6] Véhicule → monde — `prediction_adapter.py`

`ego_to_world(se, sn, sh, xv, yv)` : rotation par le cap navette + translation à la position
GPS (repère local est/nord). Toute erreur de cap ego balaye les objets en arc (bras de levier).

## [7] Tracking global 360° — `multicam_tracker.py` (`annotate_global_tracks`)

Lancé par `compute_indicators_task` (bouton « Calculer les indicateurs »), par la passe dédiée
`compute_global_tracking_task`, et en fin de mode Live — via `_run_global_tracking` (`tasks.py:2683`).
*(Corrigé 2026-09-05 : `annotate_prediction_task` cité ici n'existe pas.)* Ordre interne complet :
§INVENTAIRE A.11.

- Association frame par frame en repère monde : gate prédictif `pe = e + ve·dt` (gate **croissant**
  `3,5 m + 1,5 m/s·Δt`, trou max **2,5 s** — pas 1 s, corrigé 2026-09-05 ; verrou de chaîne 4 s ;
  recollement de tracklets ≤ 6 s). **Vitesse de track lissée EMA α=0.3 + rejet des mesures >15 m/s** (le delta
  instantané brut transformait 25 cm de jitter en 3 m/s fantôme → hand-off cassé).
- Écrit `global_track_id` (ID unifié 360°, affiché `G<n>` sur les vidéos — s'il est identique
  entre deux vues, le hand-off fonctionne).
- **Stationnés** : étalement des positions monde < seuil sur la durée → `stationary_gids`
  (→ badge 🅿, bouton « Masquer garés », cap figé en vue de dessus).
- **Classe stable** : vote majoritaire pondéré par la confiance sur toute la durée du track
  → `stable_class` sur chaque détection (anti-flapping car↔truck).
- **Fantômes** (`predicted:true`, `vehicle_xy`) : comblement des trous de détection au
  hand-off — affichés SEULEMENT si le bouton Prédiction est ON.

## [8] Prédiction TTC/PET — `annotate_prediction_indicators`

Trajectoires monde par `global_track_id` → TTC/PET par extrapolation (pas 0,2 s, horizon 4 s).
Écrit `prediction_ttc`/`prediction_pet` ; le bouton Prédiction bascule la couleur des
gabarits sur ces valeurs (sinon `ttc_s` de la frame).

## [9] Vue de dessus (rendu live) — `static/cam_analyzer/js/index.js`

Recalcule les positions **par frame** à partir des champs persistés (pas de positions
pré-calculées) — mêmes formules que [5]/[6] avec `camGeo` (miroir JS de `camera_geometry`) :

- **Position — hiérarchie GLOBALE (2026-07-19)** : ① **ancre** monde (stationné, médiane du
  track) > ② **`world_en`** (mobile tracké : trajectoire monde fusionnée **Kalman avant +
  RTS arrière** sur toutes les observations du gid, toutes caméras — écrite par le
  tracker, caméra-indépendante, sans retard de phase) > ③ reconstruction par frame
  (repli : Y = `distance_m × distScale` EMA, X = pinhole `f_x` FOV H EMA — les gardes
  zone-fiable/bord-d'image ne s'appliquent qu'ici). Les frames analysées APRÈS le dernier
  « Calculer les indicateurs » restent en repli jusqu'au prochain calcul.
- **Cap objet** — fusion (voir §Cap ci-dessous).
- **Gabarit** : rectangle aux dimensions de `stable_class` (sinon vote live), orienté au cap.
- Ego : silhouette navette étendue vers l'AVANT depuis le point GPS (antenne à l'arrière).
- Badge d'état (« 360° ON · Préd OFF · objets: F7 R2… ») + bascules persistées (localStorage).

### §Cap — fusion trajectoire ↔ ratio de bbox (2026-07-16, pondération vitesse 2026-07-17)

1. **Trajectoire** : direction de la trace monde, points HORODATÉS (cap identique en
   lecture avant/arrière — orienté par le signe de Δt), EMA, MAJ seulement si déplacement
   > 0,8 m/fenêtre ; purge sur seek > 2 s.
2. **Ratio de bbox** : l'étendue apparente `E = L·|sinθ| + W·|cosθ|` se déduit du seul
   ratio pixels (`E = H·(f_y/f_x)·(w_px/h_px)`, indépendant de la distance). Inversion →
   `|θ|` vs ligne de visée → 2 candidats de cap mod 180° (gabarit = rectangle, le sens
   n'importe pas), départagés par continuité temporelle, lissés par **EMA axiale**
   (vecteur d'angle doublé). Gating : conf ≥ 0.4, hauteur ≥ 12 px, bbox non coupée,
   classe avec dimensions connues.
3. **Pondération CONTINUE par la vitesse** (`w_ratio = clamp((2 − v)/2, 0, 1)`, v estimée
   sur la fenêtre de trace) : ratio seul à l'arrêt/stationné, trajectoire seule ≥ 2 m/s
   (~7 km/h — le mouvement réel observé est sans ambiguïté), **fondu axial** entre les
   deux dans l'intervalle.
   Limite connue : E écrête au pic diagonal (~68° pour une voiture) → un vrai 90° peut
   être lu ~68-80° ; les miroirs/ombres gonflent légèrement le ratio.

## [10] Indicateurs d'intersection — `tasks.py` (`_compute_conflict_events`) + `intersection_analyzer.py`

Fenêtres d'intersection (GPS + zones nommées) → événements de conflit sur les véhicules en
voie navette (TTC/PET/distance min/vitesses) → tables et timeline de l'UI.

---

## Doctrine : calculs GÉNÉRIQUES, seule la SORTIE du rapport diffère (2026-07-18)

Toute la chaîne [1..9] est **identique pour tous les types de rapport** (intersections,
dépassements, …). Les capacités sont gouvernées par ce que le profil DÉCLARE, jamais
par `report_type` :

| Étape | Gouvernée par |
|---|---|
| YOLOPv2 (voies/zone roulable) | `profile.road_model_path` présent |
| Fenêtres spatiales | `profile.intersections` non vide |
| Distance/vitesse/TTC, tracking 360°, ancres, fantômes, prédiction | toujours (aucune condition) |

Seule l'étape [10] (segments temporels typés, événements de conflit, rendu du rapport)
branche sur `report_type` — c'est la couche de SORTIE. Interdit d'ajouter un
`if report_type` en amont de [10].

**Chantier noté** : les détecteurs de segments « dépassement » datent d'avant le
tracking 360° — les refonder sur les trajectoires monde par `global_track_id`
(un dépassement = un track qui passe de derrière à devant le long du flanc,
exactement la signature validée sur G242) au lieu des heuristiques par caméra.
✅ **Fait le 2026-10-29** pour les SORTIES (tableau des dépassements ci-dessous) ; les segments
`overtaking` par caméra (`_detect_overtaking`, pixels) restent, aiguillés par `report_type`.

### Tableaux PAR VÉHICULE — insertions aux intersections et dépassements (2026-10-29)

Demande initiale de Fabien, jamais consignée jusque-là (seuls t0/t1/t2 l'étaient, au gabarit) : un
tableau qui ne contient QUE les conflits aux intersections, une ligne par véhicule susceptible de
s'insérer. L'export `conflicts.csv` avait une ligne par track de CAMÉRA × étendue de voie, sans les
`G…` de la vue de dessus, sans t0/t1/t2 ni distances aux instants, ni véhicule arrière.

- **Calcul pur** : `wama_data/functions/driving/vehicle_interactions.py` ; **passe** `vehicle_tables`
  (CALCUL, CPU, après `indicators` et `intersection_windows`) ; **sorties** : `tables/<session>/
  vehicle_tables.json`, exports « Insertions par véhicule (CSV) » et « Dépassements (CSV) », et les
  deux listes en tête du rapport (pastilles t0/t1/t2 cliquables). Calculés pour tout `report_type`
  (doctrine ci-dessus).
- **Repère** : la trajectoire de la navette autour de la fenêtre (`PathFrame` : abscisse `s`, écart
  `lat` positif à droite) ; voie navette |lat| ≤ largeur/2, voie opposée de −1,5 à −0,5 largeur
  (largeur = `session.lane_width_m`, 2,8 m sur ENA). Dépassements : repère INSTANTANÉ de la navette
  (une session fait plusieurs tours : la projection sur le chemin entier sauterait d'un tour à l'autre).
- **« Susceptible de s'insérer »** : non garé, hors chaussée (marge 0,5 m) dans le rayon de
  l'intersection en venant DE CÔTÉ — arrêté ≥ 1 s, ou roulant à ≥ 35° de la voie (le trafic de passage,
  légèrement hors voie à l'élargissement du carrefour, roule dans l'axe : il n'en est pas) — et qui
  démarre ou s'insère pendant la fenêtre.

| colonne | définition |
|---|---|
| `vehicule_G`, `intersection`, `passage` | le `G…` de la vue de dessus, la fenêtre |
| `insertion_voie_navette` / `_opposee` | entre ensuite dans cette voie |
| `insertion_avant/apres_passage_navette` | à son entrée, devant / derrière le CENTRE de la navette ; + `ecart_au_centre_navette_a_t1_m`, `navette_au_point_dentree_s`, `marge_temporelle_navette_s` |
| `t0` | premier mouvement : départ (≥ 1 m/s tenu 0,5 s) après un arrêt (< 0,5 m/s ≥ 1 s) — `depart_apres_arret`, `attente_s` — sinon sa première observation (il roulait déjà) |
| `t1` / `t2` | entrée dans la voie (celle de la navette si elle est touchée, sinon l'opposée — `voie_de_t1_t2`) / sortie : `sortie` (il la quitte), `alignement` (il y roule dans l'axe, ≤ 25° : insertion achevée), `fin_observation` ; les deux voies ont aussi leurs propres t1/t2 |
| `d0`, `d1`, `d2`, `dmin` | distance au CENTRE de la navette à t0, t1, t2, et minimale |
| `vmax_kmh` | sur une médiane glissante de 0,6 s (`core.calculation.rolling`, la statistique glissante du monde Data — le bruit d'un bout de trace donnait 85–103 km/h) |
| `ttc_min_observe_s`, `distance_au_ttc_min_m` | TTC OBSERVÉ : positions et vitesses SUIVIES, prolongées à vitesse constante en EMPREINTES rectangulaires (`geometry.point_traj_to_shape`), collision par la brique de la passe Indicateurs (`kinematics.collision_detection`), horizon 10 s au pas de 0,2 s ; minimum de sa médiane glissante |
| `pet_observe_s`, `pet_premier_passe` | PET OBSERVÉ au point d'entrée dans la voie de la navette : de la libération du point par le premier à l'arrivée du second (véhicule d'abord / navette d'abord / chevauchement) |
| `ttc_predit_min_s` | le TTC de la passe Indicateurs, pour comparaison |
| `vehicule_arriere_navette`, `arriere_*` | véhicule dans la voie de la navette, derrière son pare-chocs (≤ 50 m), PENDANT la traversée (t1 → t2 dans sa voie ; à défaut, la présence) : présence, distance minimale, TTC de rapprochement et sa distance, distance moyenne |

Dépassements : un véhicule non garé qui passe de derrière la navette à devant (ou l'inverse en roulant
dans son sens), à moins de 3 m de caisse à caisse quand ils se recouvrent — `cote`, `debut`/`a_hauteur`/
`fin`, écart latéral, vitesses, TTC observé, et **rabattement** dans sa voie devant elle (instant, écart,
TTC quand la navette le rattrape).

**Mesuré sur 4da52df3** (essai sans écriture, 59 s) : 147 véhicules présents aux deux intersections,
39 insérés (32 dans la voie de la navette, 35 dans l'opposée, 16 avant / 23 après son passage), TTC
observé pour 35 (médiane 3,6 s, q1 2,4 s), PET observé pour 32 (médiane 12 s ; 14 fois le véhicule
d'abord, 18 fois la navette), véhicule arrière pendant 103 ; 60 dépassements (58 par la gauche, écart
latéral médian 1,5 m), 51 rabattements. Les CSV sont rendus par l'Exporter du monde Data
(`wama_data/core/export.py` : une `Declaration` par tableau, séparateur `;`).
**Revérification du 2026-10-29** : le TTC à DISQUES et la médiane comptée en observations du premier jet
étaient des variantes de briques existantes (`collision_detection`, `rolling`), et les colonnes un second
langage à côté de l'Exporter — ramenés. Les empreintes coûtaient ×6 (27 → 160 s) : une sortie EXACTE avant
elles (objets qui s'éloignent ou hors d'atteinte dans l'horizon) ramène à 59 s, tableaux identiques à
l'octet. ⏳ **Jumeau consigné, non ramené** : la lecture des trajectoires monde par `global_track_id`
(`vehicle_tables._vehicle_observations`) a une sœur dans `intersection_branches.learn_branches` (temps de
l'image, 400 points par track, sans vitesse), et le préambule « trace GPS effective → repère local →
trajectoire navette » se répète dans `prediction_adapter`, `multicam_tracker`, `intersection_branches` et
`vehicle_tables` — les unifier toucherait des calculs validés : à décider.
⚠ **Le PET PRÉDIT de la passe Indicateurs est dégénéré** : 0,2 s pour 185 506 des 285 764 détections
annotées (65 %), et le TTC prédit vaut 0,0 pour 31 285 — le minimum de ces séries ne qualifie aucun
véhicule. D'où les valeurs OBSERVÉES aux tableaux. ⏳ Instruire ce plancher dans
`prediction_adapter.ttc_pet_shuttle_object` (pas fait).
**Trous des dépassements** (même jour) : sur les 60, 56 continus et 4 trous réels de 1,1–1,3 s déjà
comblés par les fantômes ; parmi les dépassements COUPÉS en deux identifiants (fin derrière/à hauteur,
suite devant), 7 sur 10 ont un trou ≤ 2 s — sous les 6 s du recollement : c'est sa PORTE DE POSITION
qui les refuse (suite à 5–10 m de la position prolongée), pas la durée. 3 seulement ont 6–8 s, à 5–12 m
— allonger la durée n'en rattraperait que 3, au risque des lignes droites inventées (G459). ⏳ Levier
désigné : une porte élargie pour la voie voisine, même sens, de derrière à devant (sous ⚑, à mesurer).
⚠ À l'écran, les fantômes ne s'affichent qu'avec « Prédiction » cochée (`index.js`).
🔄 *(relevé du 2026-12-26 : expliqué et confirmé le jour même (curseur de confiance trop haut) ; restent
les boîtes déduites.)* **Constat de Fabien du 2026-12-17, en faisant défiler les tuiles des résultats**
(le véhicule de la
tuile choisie est mis en avant, les autres estompés) : *« le véhicule identifié disparaît parfois sur
certaines images ; si ces images correspondent à celles des événements temporels identifiés, on ne
voit pas le véhicule. Le souci vient du fantôme et de la continuité de la trajectoire. La trajectoire
devrait être complète, sans trous, par les calculs et leviers déjà en place ; il y a peut-être des
seuils temporels d'interpolation ou d'extrapolation trop courts. Un réglage dans l'interface plutôt
qu'un seuil fixe — mais ça viendra avec le portage »*. **Lu au code le même jour (rien mesuré)**, ce
qui peut faire disparaître un véhicule d'une image où il roule :
1. un fantôme n'est dessiné qu'avec « Prédiction » cochée (`index.js`, `if (det.predicted &&
   !usePrediction) return;` ; `usePrediction` faux au chargement) ;
2. un fantôme n'est posé que dans une image de la caméra AVANT qui existe (`multicam_tracker.py`,
   `front_frames`, `if not fr: continue`) — rien hors des plages analysées de l'avant ;
3. il comble un trou ENTRE deux observations du même identifiant, de 6 s au plus (`max_gap_frames =
   int(6.0 * fps)`) : rien avant la première ni après la dernière (aucune extrapolation), rien pour un
   stationné ;
4. une trajectoire coupée en deux identifiants (association `max_gap_s=2.5`, recollement
   `stitch_gap_s = 6.0` et sa porte de position, 2 s pour un lent) : le véhicule roule toujours, mais
   sous un AUTRE G — la mise en avant l'estompe comme les autres. Pour les dépassements, la mesure
   ci-dessus dit que c'est la PORTE DE POSITION, pas la durée, qui les coupe ;
5. dans les vues caméra, un fantôme n'a pas de boîte : il ne s'y dessine jamais (`drawDetections`).
**Mesuré le même jour** (session `4da52df3`, lecture seule en base — la question porte sur ce que la
page AFFICHE, et la page lit ce qui est en base ; scripts de session, non versionnés) :
- 6 280 trous (images sans détection ni fantôme entre la première et la dernière vue d'un gid), dont
  **4 907 de 6 s au plus, toutes images avant présentes : 4 901 sont des STATIONNÉS** (667 ancres), que
  le comblement saute par construction (cause 3 ci-dessus) ; il n'en reste que **6 chez les mobiles**
  (0,08 à 0,75 s). Le seuil de 6 s n'est donc PAS ce qui laisse des trous aux véhicules qui roulent.
- Trous des mobiles par longueur : 109 de 6 s au plus (comblés, ou bornés par des images avant absentes),
  17 de 6 à 15 s, **29 de plus de 60 s** — un identifiant qui revient des centaines de secondes plus tard
  (G4472 : 181,9 s, puis 1 184 s, 2 351 s, 4 762 s ; avant seule) : une identité réunie à tort, sujet
  du recollement, pas du fantôme.
- Autour de 185,7 s (le relevé de Fabien, image avant 2228 : un fantôme `car` sans boîte, deux boîtes
  réelles sans identifiant) : **aucun mobile n'a de trou en base** — G60 (179,1–187,6 s) = 96 images
  réelles + 7 fantômes sur 103, G59 = 229 + 8 sur 237. La disparition se joue à l'AFFICHAGE.
- Filtres d'affichage, sur les 238 371 couples (mobile, image) qui n'ont QUE des détections réelles
  (donc jamais de fantôme : le comblement ne remplit que les images non observées) : meilleure confiance
  sous 0,25 : 27 877 ; sous 0,30 : 40 812 ; sous 0,40 : 72 129 ; sous 0,50 : 101 942. Le curseur de
  confiance de la page (`overlayMinConf`, 0 par défaut, gardé au navigateur) les retire en vue caméra
  ET en vue de dessus — G60 tient de 0,10 à 0,29 entre 179,2 et 182,8 s. Classe hors cibles : 0 (cibles
  0, 1, 2, 3, 5, 7). « Reflet géant » : 0. Sans position monde (reconstruits image par image) : 1 351
  couples, 587 gids (tracks trop courts pour le lissage).
✅ **Confirmé par Fabien le même jour** : son curseur de confiance était au-dessus du seuil ; ramené à
20 %, la trajectoire est complète. Un réglage d'affichage, rien à corriger.
Proposé, non retenu (le réglage suffit) : juger la confiance d'une détection SUIVIE par son TRACK plutôt
que par l'image (la règle que la vue de dessus applique déjà au bord d'image : « TRACKÉE, on la dessine
quand même »).
⏳ **Accordé par Fabien, non fait** : dessiner dans les vues caméra des boîtes DÉDUITES là où le véhicule
n'a qu'un fantôme (cause 5), par l'interpolation COMMUNE (`common/utils/detections.by_frame` : Hermite —
la même courbe que les fantômes —, `interpolated: True`, dessinée grise en pointillé par
`WamaPreviewOverlay`), pas par une interpolation de plus. Comment, et pourquoi pas le jour même :
« Repris le 2026-12-17 » ci-dessous, point 2.

### Repris le 2026-12-17 — décisions et propositions de Fabien, à reprendre (rien de construit)

*(relevé du 2026-12-26 : le point 4 est construit depuis les 18 et 19/12.)*

> Consigné avant un clonage du disque, pour reprendre sans rien redécouvrir. Chaque point dit ce qui est
> DÉCIDÉ, ce qui est PROPOSÉ, ce que le code dit aujourd'hui (ligne) et la prochaine marche.

1. **La double lecture des segments** (décidé) — les tuiles des résultats et la zone temporelle sont deux
   lectures des MÊMES pistes, une même navigation, abonnées à l'axe ; domicile transverse :
   `WAMA_APP_GENERATION_ROUTE.md §10.7.16`. Ce que le cam a aujourd'hui : quatre pistes DÉCLARÉES
   (`apps.py:43-67` — fenêtres, conflits, passages par voie, situations), aucune lue par la page ; la
   page n'a ni l'axe (`WamaAxis`) ni la zone temporelle (aucune occurrence dans `wama_lab/cam_analyzer`),
   son horloge est celle de la première caméra (`ROUTE §F3b`, l.1674). Trois marches, dans l'ordre :
   ① **déclarer en pistes les insertions et les dépassements par véhicule** — aujourd'hui des lignes du
   JSON `vehicle_tables` (`read_tables`), avec leurs instants (t0/t1/t2 ; début, à hauteur, fin,
   rabattement) : des ÉVÉNEMENTS au sens commun (une marque à un instant) et des segments (t0→t2,
   début→fin), rattachés à leur fenêtre (`parent='windows'`). Forme à trancher à la reprise : une piste
   de segments dont les événements sont des attributs, ou une piste d'événements fille de celle des
   segments (`§10.7.3`, imbrication). `Track(source=…)` accepte un APPELABLE (`catalog/marks.py:175`,
   `:450-451`) : la piste peut lire le fichier par `vehicle_tables.read_tables`. Rien ne change à
   l'écran ; l'assistant les lit (`get_item_marks`).
   ② **le lecteur sur l'axe** (`ROUTE §F3b` ③ : quatre suiveurs à `time_offset`), le même chantier que
   le portage sur `video_view` + `media_transport` décidé pour la cascade du clavier (`WAMA_VOLETS §3-ter
   (f)`) ; préalable écrit le 2026-11-03 : établir le décalage d'environ 2 m entre caméra avant et vue de
   dessus.
   ③ **la liste des résultats devient la brique commune** « liste de marques abonnée à l'axe »
   (`§10.7.16`, à déclarer), et la zone temporelle des pistes arrive au Lab.
   ⚠ Faire suivre la liste à l'horloge actuelle de la page serait un pansement : refusé (« on ne fait que
   ce qui est sûr », Fabien).
2. **Les boîtes déduites dans les vues caméra** (accordé) — et la question du seuil. Fabien : *« 6 s peut
   ne pas suffire si un objet est très lent ou s'arrête. […] à partir du moment où une trajectoire est
   recomposée dans son ensemble, on connaît les parties réellement détectées de celles qui ont été
   recomposées. Boucher des trous ne demanderait donc pas de seuil. Seule l'extrapolation demanderait un
   seuil. »* (il évoquait aussi un double seuil temps + distance entre deux points détectés, puis l'a
   écarté au profit de l'absence de seuil). Ce que le code dit : `by_frame` trouve la suite d'un objet
   en balayant les images jusqu'au seuil (`common/utils/detections.py:1874-1876`) — sans seuil, chaque
   détection sans suite balaierait tout le document. D'où une seconde règle de liaison, PAR IDENTITÉ
   (la piste de la caméra, l'id global recollé), sans borne de temps — brique commune, que l'anonymizer
   lit aussi : `ROUTE §10.7.16`. Le comblement des FANTÔMES (`multicam_tracker.py`, `max_gap_frames =
   int(6.0 * fps)`) suit la même idée ; l'extrapolation garde un seuil (`by_frame(max_extrapolation=…)`,
   réglage déjà séparé). ✅ **Accordé par Fabien le même jour** (« oui, on peut écrire une seconde
   règle », tirée par OPTION de la même brique) : un paramètre de `by_frame` qui nomme la clé
   d'identité (la piste, ou l'id global que le cam écrit sur ses détections) ; `_links` relie d'abord
   les détections de même identité, consécutives quel que soit l'écart, puis cherche par la place, avec
   son seuil, pour celles qui n'en ont pas. **Par défaut, rien ne change** : l'anonymizer, qui ne passe
   pas l'option, garde son comportement par construction — la contre-épreuve sur ses documents reste
   due (sorties identiques avant/après). Pas écrite le jour même : sans la route des boîtes déduites
   ci-dessous, l'option n'aurait aucun consommateur. ⚠ Un identifiant réuni à tort (G4472, revenu
   après 1 000 s) serait alors comblé en ligne droite sur des milliers d'images : la règle sans seuil
   fait confiance au recollement, dont c'est le sujet. **Comment, côté cam** : ne pas toucher à `get_detections` (`wama_lab/cam_analyzer/views.py:1314`,
   le jsonb servi tel quel : 257 Mo, 18,8 s ramenées à 3,6 s le 2026-10-14) ; une route à part qui rend
   SEULEMENT les boîtes déduites d'une caméra, calculées par `by_frame` sur un adaptateur du format du
   cam (`_frames_of` lit `{'frames': [{'i', 'd'}]}`, `detections.py:1850-1855`), mises en cache ; le
   dessin dans le style déduit de l'aperçu. Le calcul serveur traverse le portage tel quel ; seul le
   dessin passera aux calques de `video_view` (`WAMA_VOLETS`, recette des calques, ⏳ décision).
3. **Le début et les jalons d'un dépassement** (proposé, à mesurer). Aujourd'hui
   (`wama_data/functions/driving/vehicle_interactions.py:486-551`) : `debut` = DERNIER instant où le
   véhicule est entièrement derrière la navette (`rel_long ≤ −clear`, `clear` = demi-longueurs + 1 m),
   `a_hauteur` = le passage des centres, `fin` = PREMIER instant entièrement devant, `rabattement` = la
   première observation dans la voie de la navette devant elle (centre dans la voie, `|lat| ≤ lane_w/2`).
   Fabien : la FIN d'un dépassement est l'instant où le CÔTÉ DROIT du véhicule coupe la ligne centrale pour
   revenir dans la voie de la navette ; le DÉBUT devrait être son symétrique au changement de voie — le
   dernier moment où le CÔTÉ GAUCHE commence à franchir la ligne centrale. À voir : les petits
   franchissements préalables (tentatives, hésitations à doubler) — un événement de plus, pas un début
   avancé. Et garder les jalons LONGITUDINAUX : arrivée à l'arrière de la navette (pare-chocs avant du
   véhicule au pare-chocs arrière de la navette), à hauteur, navette dépassée (le pare-chocs ARRIÈRE du
   véhicule passe le pare-chocs AVANT de la navette — ⚠ Fabien a écrit « pare-choc avant du véhicule qui
   dépasse vs pare-choc arrière de la navette » pour ce dernier jalon, ce qui décrit l'arrivée : à faire
   préciser). Ces instants latéraux demandent la position de la CAISSE (côté gauche / droit = centre ±
   demi-largeur, au cap) et la ligne centrale de la route (la voie de la navette, `lane_w`, déjà là) ;
   ils changent les CSV : une A/B chiffrée sur `4da52df3` (60 dépassements, 51 rabattements) avant d'écrire.
   Ils seront des événements de la piste des dépassements (point 1 ①).
   **Précisé par Fabien le même jour** (exemple : session `4da52df3`, image avant 2300, 191,7 s — la
   voiture dont le côté entre dans la voie de la navette, à l'image) : *« les deux informations sont
   intéressantes »*. Le SEGMENT de la manœuvre va du moment où la voiture **commence à se déporter en
   étant encore entièrement dans sa voie** jusqu'à celui où elle est **entièrement revenue dans sa
   voie** ; les autres instants sont des ÉVÉNEMENTS dans ce segment — le côté gauche qui franchit la
   ligne centrale, l'arrivée à l'arrière de la navette, à hauteur, navette dépassée (✅ confirmé : le
   pare-chocs ARRIÈRE du véhicule passe le pare-chocs AVANT de la navette), le côté droit qui recoupe
   la ligne centrale (la « fin » visuelle à l'image), le rabattement, et les hésitations. *« Ces
   événements sont encore en discussion, il faudra sûrement y revenir et préciser »* : ⏳ à
   reprendre avec Fabien avant d'écrire. ⚠ « Commence à se déporter » demande un critère sur l'ÉCART
   latéral (une dérive vers la ligne, tenue), pas un franchissement : à définir et mesurer.
4. **Les DIMENSIONS réelles de chaque objet** (domicile : `§[E]`, usage 3bis ci-dessous) — 🔄 étape 1
   (hauteur, ⚑ `object_dimensions` OFF, passe `on_demand`) construite le 2026-12-18 et mesurée sans
   gain sur le banc ; étape 2 décidée le 2026-12-18, livrée le 19 (`§[E]` 3bis) : ⚑ `far_object_height`
   (OFF, lointain 21,1 → 10,3 % et 23,9 → 13,3 % hors chaussée, caméra droite dégradée) et largeur /
   longueur au détourage, en RAPPORT seul (dispersées objet par objet, non éprouvées sous bascule ;
   étalon d'échelle par caméra) ; ⏳ décisions de Fabien (allumer, caméra droite, ⚑ des dimensions au
   centre, étalon), puis étape 3 servir la page au lieu de `CLASS_DIMS_JS`.
5. **Partager une session avec un autre utilisateur** (question de Fabien, même jour) : impossible
   aujourd'hui, et recommandé d'attendre le portage — cartographie et raisons dans
   `docs/construction/exploitation/WAMA_COLLABORATION.md §4.9` (37 lectures `user=request.user` dans
   `views.py`, clé UUID que la ligne de partage ne sait pas désigner).
6. **Remarques de la revérification du 2026-12-17 (`dec8919`), non corrigées** — relevées par le
   relecteur au contexte neuf, reconfirmées au code à la clôture :
   - l'ESTOMPAGE des véhicules non choisis a deux valeurs : 0,3 dans les vues caméra
     (`static/cam_analyzer/js/index.js:2845`) et 0,35 sur la vue de dessus (`:4231`), écrites à la
     main ; un jeton commun de « estompé » à déclarer (l'opacité dit déjà « estompé » ailleurs : la
     règle des couleurs de projet s'appuie dessus, `WAMA_COLLABORATION §4.9`) ;
   - le rapport « Exports par véhicule » est déclaré dans le registre commun des rapports
     (`wama/common/reports.py:38-43`, comme celui du pipeline, `:30-35`) : un monde Lab cité par le
     substrat. Le registre ne connaît pas ses producteurs ailleurs (règle des mondes) ; ici il
     les nomme — à rapatrier dans une déclaration de l'app, lue par le registre ;
   - l'explication des colonnes des deux CSV vit deux fois : dans le générateur du rapport
     (`scripts/reports/build_cam_analyzer_exports_report.py`) et dans la table de ce document
     (« Tableaux PAR VÉHICULE ») — l'Exporter du monde Data (`wama_data/core/export.py`,
     `Declaration`) pourrait porter le libellé de chaque colonne, lu par les deux ;
   - au DERNIER repère d'une tuile, Tab reste pris par la tuile (`WAMA_VOLETS §3-ter (f)`) ;
     `bindCardKeys` recopie une part d'`init` et sa portée déclarée diffère de l'inscrite (même
     endroit, ⏳).

### Analyse incrémentale par complétion (design 2026-07-18, ✅ IMPLÉMENTÉ 2026-07-19)

> Statut : les 3 étapes sont livrées — registre `coverage.py`, bouton « Compléter l'analyse »
> (`complete_analysis` → `process_session_task(completion_scope=…)`), mode Live (⚡,
> `live_analysis_task`). La complétion et la fin de Live enchaînent automatiquement le
> tracking 360° (`_run_global_tracking`). Le design ci-dessous reste la référence.

Problème : le rapport intersections restreint l'analyse aux fenêtres (~zones de 60 m),
le rapport dépassements exige le parcours complet → une session analysée « restreinte »
ne peut pas produire un rapport dépassements sans tout ré-analyser.

Design retenu (validé sur le principe avec Fabien) :

1. **Le scope d'analyse = union des besoins des rapports demandés.** Chaque type de
   rapport DÉCLARE son scope requis (dépassements : parcours complet ; intersections :
   fenêtres ∪ rayon ; ronds-points futurs : leurs zones). Le rayon d'un rapport ne
   gouverne que sa FENÊTRE de sortie — pas ce qui a été analysé.
2. **Registre de couverture** : intervalles `[t0, t1]` réellement analysés par caméra
   (`session.config['analyzed_ranges']`), tenu par l'analyse. La présence de
   `DetectionFrame` en base est la vérité de secours.
3. **Complétion** : scope demandé − couverture = intervalles manquants → l'analyse ne
   traite QUE ces tranches (l'itérateur fenêtré `_use_window_iter` sait déjà itérer des
   plages de frames ; timecodes = frame/fps, inchangés).
4. **Coutures** : les `track_id` BoTSORT (défaut Ultralytics ; « ByteTrack » ici jusqu'au
   2026-10-31) ne se recollent pas entre tranches — c'est le
   TRACKER 360° qui répare (verrou de chaîne + stitching en repère monde, déjà validé
   sur des trous > 2 s). Après complétion : relancer « Indicateurs » (obligatoire).
5. **Vidéo annotée** : PAS de patch incrémental (coût ≫ gain) — l'overlay live du player
   est dessiné depuis les DetectionFrames et couvre automatiquement les tranches
   complétées ; la vidéo annotée exportée reste un artefact à régénérer à la demande.
6. **Recommandation d'usage** : analyser le parcours COMPLET par défaut (une seule fois,
   tous les rapports deviennent des passes légères gratuites) ; la restriction reste une
   optimisation d'aperçu rapide, la complétion rattrape ensuite.

## Calibration par session (`AnalysisSession.config`)

| Clé | Écrite par | Consommée par |
|---|---|---|
| `camera_yaw` | panneau Calibration (Yaw 4×) | [5] backend + [9] JS |
| `camera_fov` | panneau Calibration (FOV lat.) | `camera_geometry` [5]/[9] |
| `camera_mount` | (manuel, pas d'UI) | [5] backend + [9] JS |
| `gps_antenna` | panneau Calibration (Antenne 2 champs) | `shuttle_trajectory` [7] (tracker/prediction/marking_world/branches/estimator) + `antennaCorrect` [9] (marqueur navette, parcours, **ET gabarit de voie `_sm`** — corrigé 552dd24 : le point GPS est l'antenne, coin arrière droit ≈ (1.0, 0.0), tout ramené au CENTRE arrière) |
| `fov_v_used` | l'analyse ([1]) | `dist_scale` [5]/[9] |
| `gps_time_offset/scale` | UI synchro | [2] |
| `features` | panneau ⚑ Modes | `effective(session)` (voir table bascules) |
| `analyzed_ranges` | [1] complétion/live | registre de couverture ([coverage.py]) |

`profile.sam3_fps` (cadence SAM3) et `profile.geometry_enabled` (active l'homographie sol)
sont sur le PROFIL (pas la session).
Chaque intersection du profil porte TROIS rayons (`intersection_analyzer`) : `radius_m`
(analyse), `interest_radius_m` (rapport) et `parked_radius_m` (2026-10-13) — autour du centre,
un immobile n'est jamais compté garé (porte `pres_intersection` du tracking ; absent → rayon
d'analyse, la règle historique, 30 m sur ENA_CASA). Réglable dans le formulaire d'intersection
(« Garés (m) », cercle bleu) ; le tracking le surveille (`parked_zones`), pas les fenêtres.

## Bascules de comparaison (⚑ Modes)

Chaque amélioration COMPARABLE est une bascule déclarée dans `utils/features.py`
(mécanisme générique : `wama/common/utils/feature_flags.py`, conçu pour WAMA Data) —
panneau ⚑ Modes de la vue de dessus, persistée dans `session.config['features']`.
Trois scopes, rangés dans cet ordre dans le panneau « Comparer » (un groupe repliable chacun,
du plus direct au plus coûteux — `feature_flags.SCOPES`, 2026-10-13) :
- `live` — affichage seul, effet immédiat ; **aucun calcul ne la lit** ;
- `hybrid` — la page en applique une partie tout de suite (la navette, depuis un calcul déjà
  stocké ; les objets non suivis, par sa propre géométrie `rebuildCamGeo`), et un calcul la lit
  aussi : les objets SUIVIS gardent l'état du dernier « Tracking 360° » jusqu'au prochain. ⚠ Un
  A/B au clic ne compare donc que la navette : l'écart navette ↔ objets suivis mêle deux états ;
- `compute` — aucun effet avant le recalcul.
Chaque bascule `hybrid`/`compute` NOMME les passes qui la lisent (`Feature.processes`) : chaque
passe range à son lancement la photo des siennes (`pass_tracking.mark_started`, clés `feature:*`),
et en changer une périme ces passes au panneau — et seulement elles, l'aval suivant par la
cascade ; « Compléter les passes » les relance, l'infobulle de la bascule les nomme. Une ligne
lancée avant la photo garde l'ancienne règle (sauf le tracking, qui rangeait déjà les bascules
vues, et les Indicateurs terminés après lui). **Le scope ET les passes se MESURENT**
(`tests_feature_scopes` : qui lit la bascule, la page ou un calcul ; graphe d'appels depuis la
tâche de chaque passe, écarts déclarés avec leur raison — `lane_map=False`/`ortho=False`, et
`sam3_homography`, qui ne périme pas la détection GPU). Jusqu'au 2026-10-13, trois bascules `live`
étaient lues par le tracking, sept bascules `compute` déplaçaient la navette au clic, et changer
une bascule ne périmait RIEN au panneau (seuls les Indicateurs le voyaient, en refaisant le
tracking — y compris pour une bascule du TTC/PET, qu'il ne lit pas).
Règle : **jamais de if ad hoc dispersé** pour une amélioration comparable.

⚠ **Table NON exhaustive** (précisé le 2026-10-31) : elle garde les bascules historiques ; le
registre en déclare **56** (`FEATURES`, `utils/features.py:30-525`, mesuré le 2026-10-31) — dont
`imu_command`, `prediction_kalman`, `visual_heading`, `measured_camera_fov`,
`measured_lens_distortion`, `measured_camera_yaw`, `lens_distortion`, `lane_map_recalage`,
`map_buildings`, `depth_estimation`, les `parked_*`, `stitch_*` et `prediction_*`. **La source est
le registre** (libellé, défaut, scope, passes lues : panneau ⚑) ; le détail de chacune vit dans la
section qui la concerne et dans le CHANGELOG.

| Bascule | Défaut | Scope | Effet |
|---|---|---|---|
| `fov_dist_correction` | ON | hybrid | correction des distances annotées avec un ancien FOV V |
| `mount_lever_arm` | ON | hybrid | bras de levier des caméras (montage vs centre arrière) |
| `heading_ratio` | ON | live | cap par ratio de bbox fondu avec la trajectoire |
| `antenna_lever` | ON | hybrid | point GPS = antenne (coin arrière droit ENA) ramené au centre arrière |
| `gps_latency` | OFF | hybrid | la synchro vidéo → GPS ajoute la latence du GPS mesurée par « Cap visuel » (+0,55 s sur ENA_CASA, 2026-10-13) |
| `artifact_filter` | ON | hybrid | masque les reflets/artefacts fixes (bbox immobile pendant que la navette avance) |
| `weak_large_boxes` | OFF | live | sous `artifact_filter`, masque aussi les grandes boîtes faibles SANS piste (> 25 % de l'image, conf < 0,35) — 110 fausses sur 111 mesurées le 2026-12-26 ; jamais celles d'une piste (18 vrais véhicules proches sur 89) |
| `split_reused_track_ids` | ON | compute | un numéro de piste par caméra revu après plus de 4 s est un autre véhicule : événements de voie, conflits, vitesse et TTC par caméra, segments, indicateurs d'un objet sans identité 360° (2026-12-26) |
| `anchor_heading` | ON | live | cap des garés = consensus axial du ratio sur toute la vie du track |
| `heading_cluster` | ON | compute | prior de cap : garés voisins <15 m partagent leur axe |
| `sam3_interp` | ON | live | interpolation des marquages SAM3 entre keyframes (fondu aux bords) |
| `world_markings` | ON | compute | stop_line/crossing projetés+agrégés en monde (bornes d'intersection) |
| `learned_branches` | ON | compute | voies croisantes apprises des trajectoires du trafic |
| `ortho_correction` | OFF | hybrid | étape 2b APPLIQUÉE (fonction `cam_analyzer.ortho_correction`) : biais caméra (médiane globale) écarté, correction GPS locale par intersection, interpolée et atténuée selon le masquage satellite BD TOPO |
| `sam3_homography` | ON | compute | la voie **DLT sur passage piéton** (`camera.ground_homography`) devient COMMUTABLE là où elle est consommée (analyse, `marking_world`, `lane_estimator`) — elle s'appliquait sans bascule (§INVENTAIRE D.2). ON = historique |
| `display_ema` | ON | live | l'**EMA α=0,3** de distance/latéral en repli d'affichage ③ (`index.js`) devient COMMUTABLE — hypothèse D.3 (retard de phase = garés qui « suivent la navette ») testable en direct, sans recalcul. ON = historique |
| `shuttle_filter` | OFF | hybrid | **pose NAVETTE filtrée** (Kalman vitesse-constante + RTS, brique pure `driving.ego_track_filter`) : position lissée, cap dérivé de la vitesse lissée et tenu sous 1 m/s. Calcul stocké (`results_summary.shuttle_filter`), bascule relue au point d'ingestion UNIQUE serveur (`ego_pose.effective_gps_track`) et JS (`_applyShuttleFilter`). Premier ⚑ qui touche la pose navette (2026-09-05). A/B console : déplacement RMS, écart de cap médian, part tenue |
| `track_speed_unified` | OFF | live | **distance, vitesse relative et TTC des étiquettes tirés de la position MONDE** de l'objet — celle de la vue de dessus (`world_en` lissé, ou ancre d'un garé) — et de sa vitesse lissée (`world_vel`), face à la silhouette de la navette (`index.js` : `trackMeasures`, `unifiedMeasuresOf`, `measureValues`, lus par l'étiquette des vidéos et la bulle de la carte). Distance à la CARROSSERIE (la mesure par caméra comptait depuis la caméra) ; un objet sans position monde garde la mesure de sa caméra. Construit le 2026-12-19 (déclaré depuis juillet) |

## Calibration sol — plan complet (angle par le mouvement + échelle par les marquages)

> **Insight fondateur (2026-07-20)** : la calibration homographique complète se décompose
> en DEUX inconnues aux sources DIFFÉRENTES et complémentaires. Ne jamais confondre les deux.
>
> - **L'ANGLE (tangage/roulis)** se récupère par le MOUVEMENT seul, sans vérité terrain :
>   un objet statique vu à plusieurs distances doit se projeter au même point monde
>   (ego-motion GPS = ancre). C'est l'auto-calibration → `homography_estimator.py`. La
>   cohérence contraint fortement l'angle (sensibilité différentielle à la distance) mais
>   est AVEUGLE à l'échelle (un facteur d'échelle global préserve le regroupement).
> - **L'ÉCHELLE ABSOLUE** exige des objets de GÉOMÉTRIE CONNUE au sol : passages piétons
>   (bandes ~50 cm), lignes axiales à intervalles normalisés. Ce sont des mètres-étalons.
>   Le mouvement ne peut PAS la déduire — c'est la limite mathématique, pas un manque d'effort.

**État `homography_estimator.py` (résout l'angle ; l'estimateur v1 reste un rapport) :**
- résout (pitch, hauteur) par étalement monde des stationnés + ancrage échelle pinhole ;
- MESURÉ caméra avant : baseline désaccord sol⟷pinhole 14,55 m → **3,05 m** à pitch 21,5°
  (hauteur physique 2,2 m). Gain ×5, entièrement dû à l'angle ;
- **k1 (distorsion) testé, ÉCARTÉ** : sature la borne sans gain (3,05→3,05) → pas le levier ;
- résiduel ~3 m = ancrage pinhole (±10 %) + bruit bas-de-bbox = **l'échelle manquante**.

**Étapes restantes (dans l'ordre) :**

- **2a — Pitch estimé : CÂBLÉ derrière `auto_ground_calib` (défaut OFF)** — `store_ground_calib`
  écrit `config['ground_calib']`, le tracker applique `ground_ego` (`multicam_tracker.py`).
  Caméra arrière = 3 stationnés seulement → non fiable (exclue). **Reste** : (i) une **métrique
  A/B objective** (désaccord sol⟷pinhole/ortho via `distance_source`, RMS reprojection) pour
  décider de basculer le défaut ; (ii) corriger le **placement mixte G7** (fallback pinhole
  silencieux) pour que l'A/B soit propre. La bascule seule ne « termine » pas 2a — la métrique si.
- **2b — Recalage ABSOLU via marquages ortho** (idée Fabien, l'échelle manquante) —
  ✅ **FAIT (mesure + application derrière ⚑ `ortho_correction`, OFF, depuis le 2026-09-28)** —
  mesure : commit `034912c`, `utils/ortho_markings.py`. SAM3 segmente
  les passages piétons **sur l'orthophoto IGN** (mosaïque WMTS z19 ≈ 0,22 m/px, géo-transform
  Web Mercator exacte), puis MATCHING avec nos crossings agrégés depuis les caméras
  (`marking_world.py`). Tâche `compute_ortho_recalage_task`, lancée par la passe « Recalage ortho »
  du pipeline (et la correction par la passe « Correction de trajectoire ortho ») ; crossings ortho
  tracés en orange sur la mini-carte. **MESURÉ** :
  2 passages piétons/intersection (conf ~0,7), offset global caméra→ortho **2,93 m E / 4,2 m N
  (~5,1 m)** = biais GPS + projection résiduel. ~~**RAPPORT SEUL** : l'offset est stocké
  (`results_summary.ortho_recalage`) mais PAS appliqué au positionnement — validation visuelle
  d'abord.~~ → **appliqué depuis le 2026-09-28** (corrigé le 2026-10-31) : la passe
  `ortho_correction` (`tasks.py:3069`) en tire des ancres (biais caméra écarté), appliquées sous
  ⚑ `ortho_correction` (OFF) côté serveur par `ego_pose.effective_gps_track` (`utils/ego_pose.py:408`)
  et côté JS ; sur `4da52df3` la correction locale est nulle (§INVENTAIRE A). Amers = marquages PERMANENTS uniquement (les véhicules statiques de l'ortho datent
  d'un autre jour ; piste secondaire = repérer les ZONES DE STATIONNEMENT). NB : les crossings
  n'ont pas de correspondance inter-frame → ils entrent par la GÉOMÉTRIE CONNUE, pas par le
  solveur d'étalement 2a. ~~**Reste 2b-app** : appliquer l'offset derrière une bascule.~~ —
  fait le 2026-09-28 (⚑ `ortho_correction`, `utils/features.py:92`).
- **2c — Calibration jointe** : une fois 2a+2b mesurés, résoudre angle+échelle+distorsion
  ensemble (contraintes mouvement ET marquages), écrire `camera.ground_homography` par caméra,
  brancher sur le placement des objets (fusion bas-de-bbox ⟷ pinhole).

## Retirer une session (2026-12-27)

« Supprimer » d'une session, et la croix d'une caméra, passent par le geste commun de WAMA
(`item_views.discard_element` ; la fenêtre et ses cas : `ROUTE §10.7.17`). Les vidéos ne sont plus effacées
avec elle : elles sont LIBÉRÉES, donc proposées à la suppression par une case décochée, puis rangées dans
« Inutilisés ». Une vidéo qu'une session dupliquée utilise encore n'est ni proposée ni touchée ; la croix d'une
caméra, elle, l'effaçait sans regarder. Les caméras se déclarent sur le modèle (`AnalysisSession.removal_parts`).

⏳ Restent sur le disque, comme avant : les fichiers CALCULÉS d'une session — vidéos anonymisées
(`utils/display_anonymization.py`) et cartes de profondeur (`DepthFrame`). Les effacer demande de regarder
d'abord si une session dupliquée lit les mêmes : la duplication recopie les lignes, pas les fichiers.
Mesuré le 2026-12-27 : aucun n'est aujourd'hui sans sa session (une session, 96 cartes, 8 vidéos, 850 Mo).
↳ *(2026-12-30 : une copie reçoit désormais ses propres fichiers — cartes, vidéos anonymisées, tableaux
(`session_copy.output_folders`) — donc aucun n'est partagé ; les retirer avec leur session reste à faire, comme le
profil « (copie) » qu'une session dupliquée laisse derrière elle.)*

**Quatre sessions de travail retirées le 2026-12-30** (accord de Fabien) : `fdad2686`, `d7b8a6cd`, `cf6bea64`,
`8cecc4a6`. Les mesures citées sous ces identifiants dans ce document et au CHANGELOG restent valables comme traces
datées ; elles ne se rejouent plus. Le cas de contrôle de `8cecc4a6` (image 6176) vit dans
`tests/tests_lateral_geometry.py::ReferenceFrameTest`. Vérifié : vidéos intactes, sessions gardées inchangées
(empreintes), aucune ligne orpheline.

## Autres limites connues / chantiers ouverts

1. **Unification distance/vitesse par track** (bascule `track_speed_unified`, OFF, à
   implémenter) : servir sur chaque détection la position/vitesse MONDE du `global_track_id`
   (tracker [7], `ve/vn` lissés) au lieu des valeurs par-caméra — une seule vérité par
   véhicule sur toutes les vues, améliore distance/vitesse/TTC génériquement.
   ✅ **Construit pour l'AFFICHAGE le 2026-12-19** (demande de Fabien) : la bascule passe en portée
   `live`, la page calcule les trois valeurs de la position de la vue de dessus et de la silhouette
   de la navette (table des bascules). Ce qui reste : le TTC par caméra (`ttc_s`) n'est remplacé
   qu'à l'étiquette, pas dans les calculs qui le lisent, et le TTC PRÉDIT (`prediction_ttc`,
   ⚑ `prediction_ground`) reste une autre mesure. L'écart entre caméras que la bascule fait
   disparaître des étiquettes : 6,11 m médian au placement pinhole (`camera_disagreement_m`, bras A
   de l'A/B du 2026-12-19, `cf6bea64`).
2. ✅ **Cap par cluster de stationnés** — FAIT (bascule `heading_cluster`, 2026-07-20) :
   l'axe est appris des voisins <15 m (mélange axial pondéré). Voir table bascules.
3. **YOLO-OBB / masques du mode segment** : la chaîne entière est indexée sur
   bbox/classe/conf/track (`_extract_detections` ne lit que `prediction.boxes`) → tout
   fonctionne à l'identique en segmentation, MAIS les masques sont JETÉS à l'extraction. Ils
   offrent : (a) orientation par `minAreaRect` = boîte orientée GRATUITE (OBB sans
   fine-tuning), (b) point de contact sol affiné (ligne des roues vs bas de bbox) → meilleure
   distance ET meilleure entrée pour la calibration 2a, (c) centre latéral robuste (centroïde
   vs centre bbox). À déclarer bascule `mask_geometry` le moment venu.
   ✅ **Contours GARDÉS depuis le 2026-12-18** (accord de Fabien : « on garde le contour des
   véhicules », segmentation ET boîtes) — mesuré avant : sur `4da52df3` (profil `yolo26s-seg`), les
   392 475 polygones en base étaient la route, les voies et les marquages, AUCUN véhicule.
   `_extract_detections` range désormais `polygons` (le contour, pixels, un ou plusieurs morceaux)
   à côté de `bbox`, par la brique commune de l'Anonymizer (`common/utils/detections.
   result_mask_polygons`, même clé que son document `detections`) ; le suivi en direct prend aussi
   ses masques à la taille de l'image. Pour une session déjà détectée : la passe « Contours des
   objets » (`object_contours`, GPU, à la demande) repasse le modèle sur les seules images
   détectées et ACCROCHE le contour à la détection rangée (même classe, même boîte,
   `detections.attach_polygons`) — relancer la détection, elle, efface toutes les détections de la
   caméra (`process_session_task`, `force_rerun`), marquages SAM3 et suivi compris, et impose de
   rejouer toute la chaîne. Jouée le jour même sur la copie `cf6bea64` : 94,5 % des objets
   reçoivent leur contour (recouvrement médian des boîtes ≥ 0,947), rien d'autre ne bouge
   (402 065 images identiques à l'origine, contours retirés), +92 Mo en base (283 → 375 Mo) ;
   puis sur l'origine `4da52df3`, devenue identique à la copie contours compris (CHANGELOG). 🔄 *(relevé
   du 2026-12-26 : la passe « Dimensions des objets » les lit depuis le 19/12 (`48bd2e19d`), au rapport
   seulement ; restent (a) à (c) et l'affichage contours ou boîtes.)* Rien ne LIT encore les contours :
   (a)-(c) ci-dessus, les dimensions
   par objet (`§[E]` 3bis, étape 2), et l'affichage au choix CONTOURS ou BOÎTES en surimpression
   (souhait de Fabien, même jour).
4. **Branches apprises — couverture** : une branche sans trafic croisant observé reste
   invisible (fallback bande symétrique). Complétée par 2b (marquages = géométrie sans trafic).
5. **Bbox coupées au bord** : pas affichées en vue de dessus (délibéré) ; le hand-off les
   ponte temporellement (gate croissant, gap 2,5 s).
6. **Cap ratio** : ambiguïté résiduelle aux angles > pic diagonal (~68°).
7. **Reflets « fantômes géants »** (vitrage latéral) : bbox ~90 % image, conf 0,3, fragments
   1-4 s — non couverts par `artifact_filter` (critère « statique en image ») → raffinement =
   analyse de transparence sur candidats (conf basse + bbox géante + fragments courts).
8. « Fixer » la zone routière rose (road_mask) : non opérationnel, sémantique à préciser.
9. ⏳ **À REPRENDRE — apports relevés par la session anonymizer (2026-11-25, demande de Fabien :
   « si on peut améliorer la précision des positions/distances des objets, c'est un gros plus » ;
   À REMESURER par l'instance qui portera ce travail, rien n'est changé dans le cam_analyzer)** :
   (a) **Profondeur d'un objet** — banc de l'anonymizer (23 images, 1 221 paires d'objets, arbitre
   = taille apparente, ZoeDepth-KITTI) : la **médiane de la carte sous l'objet**
   (`wama_data/functions/geometry/depth_geometry.masked_depth`) ordonne **96,2 %** des paires, le
   point de contact `contact_depth` (étage 1 de [E]) **90 à 93 %**. ⚠ Ce banc juge l'ORDRE des
   profondeurs, pas la distance MÉTRIQUE : confronter d'abord aux références du cam (`placement_spread`,
   `depth_distance_report`, stationnés ancrés, GPS) ; pistes — médiane sous le masque (limite n°3),
   sous la moitié basse de la boîte, ou les deux en A/B derrière ⚑ `depth_estimation`.
   (b) **Seuil de floutage par classe** — ✅ `display_anonymization.confident` DÉLÈGUE à
   `common/utils/detections.confident` depuis `769d82d9d` (2026-11-25) : sorties identiques mesurées
   avant le déport (4 documents réels, 117 182 boîtes, seuils des 4 profils, 3 000 cas tirés), suite
   du cam verte. ⏳ RESTE au cam, à sa session : (i) son panneau « Anonymisé » refait la règle dans
   le navigateur (`static/cam_analyzer/js/index.js:901-920`, `_anonClassOf` / seuils du profil) —
   la jumelle commune est `WamaPreviewOverlay.belowThreshold` lue sur `detections.threshold_payload` ;
   (ii) son profil garde sa forme (`anonymize_min_confidence` + `anonymize_class_min_confidence`,
   bornés par `clean_class_floors`) quand l'anonymizer a la forme commune `mapping` à
   `numeric_values` (`INPUT_MODEL_MATCHING §7ter`, bornes au serveur `param_schema._coerce_mapping`) ;
   (iii) sa confiance de stockage `_STORAGE_CONF` (`tasks.py:1043`) valait le plancher commun
   `detections.DETECTION_FLOOR` (0,10) et reste déclarée à part — à raison : le plancher MESURÉ de
   l'anonymizer est passé à **0,05** le 2026-11-26 (étape 2b, WIDER FACE : +2 points de rappel des
   visages) sans rien changer ici ; l'adopter est une A/B de la session du cam.
   (c) **Suivi** — un suivi commun a posteriori sur le document de détections (tout détecteur, pas
   seulement YOLO) est en conception au même chantier ; le MONDE (GPS, sol, navette) reste ici.
   ✅ **Les quatre pièces d'association sont au monde Data depuis le 2026-11-26**
   (`wama_data/functions/kinematics/track_association.py` : `claims_distinct_box`,
   `dominant_family` — les familles de véhicules passées par le cam, `CLASS_FAMILY` —,
   `one_to_one_stitches`, `duplicate_chain_merges` et leurs constantes), DÉPLACÉES mot pour mot ;
   `multicam_tracker` les importe, noms inchangés. Preuve : ancienne version (HEAD) contre
   nouvelle, 20 000 comparaisons sur des entrées tirées de la forme réelle, 0 différence ; suite
   du cam et de `wama_data/functions` verte (798 tests) ; garde `MovedAssociationPiecesTest`.
   ⚠ **Relevé en lisant la librairie (à vérifier en A/B par le cam, rien changé ici)** : en
   `.track()`, l'indice que rend le traceur est le rang de la boîte dans le sous-ensemble FILTRÉ
   (fortes ou faibles, `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/byte_tracker.py:292-298`, puis `:405`),
   appliqué au résultat COMPLET (`venv_linux/lib/python3.12/site-packages/ultralytics/trackers/track.py:96-97`) ; les boîtes
   de YOLO venant par confiance décroissante, une piste prolongée au SECOND appariement (0,1-0,25)
   reçoit les attributs d'une autre boîte — en segmentation, son MASQUE ; ses coordonnées, sa
   confiance et sa classe, elles, sont celles de la piste.
   ⚠ Mesuré dans `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/track.py:96-97` : en `.track()`, une boîte que le BoT-SORT
   n'associe pas est JETÉE (nouvelle piste ≥ `new_track_thresh` 0,25, second appariement ≥ 0,1,
   `venv_linux/lib/python3.12/site-packages/ultralytics/cfg/trackers/botsort.yaml:7-9`) — un seuil de détection plus bas que 0,25 n'agit qu'à moitié.

---

## [E] Piste EXPLORATOIRE — profondeur monoculaire (2026-08-05)

> ⚠ **1ère passe BRANCHÉE, non fumée au GPU (2026-08-05).** L'usage **4 (re-calage du plan de sol)**
> est câblé et sélectionnable via le flag global `depth_estimation` ; le reste de la section reste
> de la conception. **Aucun smoke GPU/navigateur** n'a été fait (GPU interdit sous WSL2 ici) →
> l'inférence Depth Pro et le gain `placement_spread` sont **à valider côté runtime/R760xa**.
> Détail dans `CAM_ANALYZER_CHANGELOG.md` (2026-08-05).
>
> 📏 **1er passage GPU RÉEL (2026-09-28, session `4da52df3`) — la chaîne tourne, la donnée d'entrée
> n'est pas exploitable.** Étage 1 : 96 cartes, 155 contacts, 87 s. Mais la profondeur est
> **aberrante** : la zone de route est vue entre **0,2 et 1 m** (cartes quasi uniformes) sur la
> grande majorité des images ; le désaccord médian profondeur↔pinhole vaut **10,6 m**. Rejoué sur
> **CPU float32** : cartes identiques → ni le float16 ni le GPU ne sont en cause, c'est la sortie du
> modèle sur ces images — prises derrière le vitrage (reflets d'habitacle visibles), en 384×248
> **natif** (flux quad 800×500, `projects/ENA_CASA.md` : aucune image plus fine n'existe). Symptôme :
> Depth Pro estime la focale avant/arrière à 227–324 px contre **≈ 134 px** réels, soit un champ faux
> d'un facteur ~2 ; cause non tranchée entre vitrage et grand-angle basse définition.
> ⚠ *Constat corrigé le 2026-12-01 (mesuré) : les « ≈ 134 px réels » sont la focale de la FICHE
> technique (110° H sur 384 px) ; la passe `camera_intrinsics` a mesuré le 2026-09-30 un champ de
> 73,7° (avant) et 70,9° (arrière), soit fx ≈ 256 et ≈ 270 px — Depth Pro, qui estime 296 et
> 301 px en médiane sur ces images, ne se trompait PAS de focale. Remesuré le même jour (lecture
> seule, l'étage 2 nourri en mémoire) : redresser l'image de sa distorsion mesurée fait tomber les
> cartes quasi uniformes de 8 à 3 (avant) et de 15 à 1 (arrière), sans rendre un plan de sol
> plausible ; la basse définition est hors de cause (Depth Pro sur des images ordinaires réduites
> à 384 px : même carte, corrélation de rang 0,997). Reste le vitrage, non prouvé faute d'images
> prises sans lui (`ROADMAP §17quater`).* Étage 2 : les **4 plans de
> sol sont REJETÉS par les gardes physiques** (hauteurs 0,04–1,1 m, pitch −12 à +6,5°) → repli
> homographie, rien de dégradé. **Conséquence : ⚑ `depth_estimation` ON ne change aujourd'hui aucun
> placement.** Étage 3 (overlay) : toujours **inexistant** — aucune vue ni JS ne lit `DepthFrame`.
> Détail et scripts de mesure : `CAM_ANALYZER_CHANGELOG.md` (2026-09-28).
>
> 📏 **Banc de modèles, même jour** (CPU, 96 images, arbitres = rig connu) : **ZoeDepth-KITTI** (MIT)
> reproduit le **profil de route attendu à ±7 %** (caméra avant) avec un **facteur d'échelle constant
> ×0,33**, et retrouve le **même facteur** contre le pinhole (avant ×0,30, arrière ×0,34) ; DA-V2 Metric
> Small ×2,2 à ×3,4 selon l'arbitre ; Depth Pro forme cassée. **La forme est juste, l'échelle est à
> ANCRER** — de préférence par la hauteur connue de la caméra, pour que la profondeur reste
> indépendante du pinhole (§E.2). ⚠ Le rig a une focale **anisotrope** (fx ≈ 134, fy ≈ 210 px — valeurs
> de FICHE ; mesurées depuis le 2026-09-30 : fx ≈ 256 px avant, ≈ 270 px arrière, `camera_intrinsics`,
> qui SUPPOSE des pixels carrés — l'anisotropie elle-même n'est donc pas remesurée) ~~que
> `deproject_depth` ne sait pas porter (une seule focale) : défaut aussi de la production~~ → corrigé
> le 2026-09-28 (`2f1aa9b6`) : `deproject_depth(…, focal_y_px=…)` porte fy
> (`wama_data/functions/geometry/depth_geometry.py:32`, `:51`).
>
> ✅ **BRANCHÉ le même jour** (détail : CHANGELOG 2026-09-28) : `depth_engine.DEPTH_MODELS` porte
> Depth Pro ET ZoeDepth (**défaut**), choix par `config['depth_model']` ; l'étage 1 écrit
> `results_summary['depth_model']` ; l'étage 2 (`ground_plane_from_stored_depth`) n'ajuste le plan
> que sur un vrai masque de route, en tire le pitch (indépendant de l'échelle) et, pour un modèle
> non métrique, **ancre l'échelle sur la hauteur de caméra** (`camera_geometry()['height_m']`,
> 2,4 m **estimée**, surchargeable `config['camera_height']`) ; le cross-check distance applique le
> facteur par caméra. Simulé en lecture seule : **pitch avant 16,3° vs 17,0° (calib 2a)**, facteur
> ×3,19 ; arbitrage G354 : ZoeDepth ancré ≈ projection sol, le pinhole surestime ×1,5-2,5 au-delà
> de 15 m. ⚠ Seule la caméra AVANT porte un masque de route (YOLOPv2 1 vue) : les 3 autres n'ont
> ni plan ni facteur tant que `yolopv2_all_views` n'est pas activé au profil.
>
> 🔧 **Borne corrigée le 2026-12-03** : les facteurs ci-dessus (×3,19 ; ×0,33) sont ceux de la borne que
> le dépôt publie, 10 m au lieu de 80 — le « facteur d'échelle constant » avait donc une cause. Les cartes
> sont 8 fois plus grandes, le facteur ancré 8 fois plus petit (×0,49 sur la session de référence), les
> distances inchangées ; une carte écrite avant est ramenée à la borne du jour à la lecture (CHANGELOG).

> 🧱 **DÉCOUPLAGE EN 3 ÉTAGES (2026-08-05, recadrage Fabien « analyse d'abord, calculs ensuite »).**
> La profondeur n'est plus un bloc monolithique greffé dans `global_tracking` (invisible) mais une
> chaîne de 3 étages indépendants, contrôlables séparément :
> - **ÉTAGE 1 — ANALYSE** = la **passe `depth`** du volet droit (registre `PASSES`, **session-wide**,
>   les 4 caméras en UNE ligne). GPU. Infère et **STOCKE la donnée brute** : cartes de profondeur
>   downsamplées (float16 `.npz` sur disque, modèle `DepthFrame`) + profondeur de contact par
>   détection (`depth_distance_m`, champ additif du JSON `detections`). **Indépendante du flag** —
>   on lance l'analyse une fois, on la garde.
> - **ÉTAGE 2 — CALCULS** = la **passe `depth_calc`** du volet (`compute_depth_calc_task`, session-wide,
>   juste après `depth`, avant `global_tracking`). CPU, **re-jouable sans re-payer le GPU** : relit
>   `DepthFrame` → plan de sol (RANSAC, `store_ground_calib`) et cross-check distance
>   (`depth_distance_report`). Aucun `import torch/cv2` → **exécutable sous WSL2**.
> - **ÉTAGE 3 — AFFICHAGE** = le flag `depth_estimation` (consomme le plan profondeur vs homographie ;
>   overlay de profondeur différé, la carte est déjà stockée pour l'alimenter).

### Pourquoi cette piste ouvre maintenant

Le format s'y prête, contrairement à ce qu'on pourrait craindre d'un « 360° » : le rig est fait de
caméras **perspectives** (F4005-E 61° V, F1015 31°), pas d'un capteur équirectangulaire. Les
modèles de profondeur monoculaire sont entraînés sur des images perspectives — ils s'appliquent
caméra par caméra, sans reprojection ni couture.

Modèle retenu : **`apple/DepthPro-hf`** — natif `transformers` (`DepthProForDepthEstimation`),
**métrique** ET **focale/FOV estimés**, **Apache-2.0**. Ce dernier point est décisif : le
monoculaire manque d'échelle absolue, et la focale estimée par Depth Pro fournit exactement
l'intrinsèque que le re-calage du plan de sol consomme (§Conception). Écarté : DA3
(`depth_anything_3`, package custom), UniDepth v2 (ops CUDA custom), DA V2 Metric (exige les
intrinsèques connus). ⚠ Piège : `apple/DepthPro` (sans `-hf`) est le checkpoint d'origine
(`depth_pro.pt`, non chargeable par `transformers`) — c'est bien `apple/DepthPro-hf` qu'il faut.
*(Choix du 2026-08-05. Depuis le 2026-09-28 le défaut est **ZoeDepth-KITTI**, Depth Pro restant au
choix via `config['depth_model']` — `DEFAULT_DEPTH_MODEL`, `wama/common/backends/depth_engine.py:56` ;
noté le 2026-10-31.)*

### Ce que la profondeur apporterait, par usage

**1. Reflets — attaque la limite connue n°7.** Un objet réel crée une **discontinuité de
profondeur le long de sa silhouette** : le fond saute derrière lui. Un reflet est *dans le plan de
la surface réfléchissante* (vitrage latéral, carrosserie, chaussée mouillée), donc le champ de
profondeur reste **continu** à travers le contour de la détection. Le critère n'est pas « quelle
profondeur » mais « y a-t-il une marche au bord » — plus discriminant que le critère « statique en
image » d'`artifact_filter`, et que l'analyse de transparence envisagée jusqu'ici.
⚠ Réserve : les modèles monoculaires hallucinent parfois une silhouette plausible pour un reflet.
C'est le test de discontinuité au contour, pas la valeur brute, qu'il faut évaluer.

**2. Statique vs mobile — plus fort qu'une stabilisation.** La caméra bouge, donc la profondeur
d'un véhicule stationné change : c'est normal. Ce qui est invariant, c'est qu'elle doit évoluer
**exactement comme l'ego-motion le prédit**. Confronter l'évolution observée à l'évolution prédite
(GPS + map-matching déjà en place) donne un discriminant statique/mobile. Enjeu réel : un véhicule
garé n'est pas une interaction, un véhicule qui roule en est une.

**3. Confrontation au pinhole — réciproque, pas redondante.** La distance de référence
(`H_classe · f_y / h_bbox_px`, cf. §Conception) échoue dans deux cas précis : `H_classe` est une
taille moyenne (enfant, camionnette → erreur proportionnelle et silencieuse), et la hauteur de
bbox suppose l'objet **entier et non tronqué** — un piéton dont les jambes sont masquées est
déclaré *plus loin qu'il n'est*, précisément au moment d'un croisement. La profondeur lit les
pixels : elle ne dépend ni de la taille supposée, ni de l'intégrité de la boîte. Inversement, le
pinhole fournit l'**ancrage d'échelle** qui manque au monoculaire. Un désaccord franc entre les
deux est lui-même un signal : occlusion, ou objet de taille atypique.

**3bis. Les DIMENSIONS réelles de chaque objet, au lieu du gabarit de sa classe** (proposition de
Fabien, 2026-12-17 ; 🔄 étape 1 (hauteur) et étape 2 (relais lointain, largeur et longueur au
détourage) construites et mesurées les 18-19/12, toutes sous bascule OFF ou en rapport — détail et
chiffres plus bas ; ⏳ étape 3). Le pinhole compare la hauteur de la boîte à
une hauteur MOYENNE de classe (`H_classe`, ci-dessus) ; le gabarit de la vue de dessus et les tableaux
par véhicule prennent aussi longueur et largeur de la classe (`stable_class`, §tracking ;
`vehicle_interactions`, `VEHICLE_LENGTH_M` / `VEHICLE_WIDTH_M` par défaut). Entre une citadine et un
SUV ou un monospace, l'erreur de distance est proportionnelle et silencieuse. L'idée : **mesurer les
dimensions d'un objet quand il est PROCHE, là où la distance est la plus sûre, puis s'en servir pour
tout le reste de sa trajectoire** —
- la distance la plus sûre : la profondeur en deçà de ~15 m (§Limites : « exploitable en deçà de
  15-20 m » ; arbitrage G354 ci-dessus : ZoeDepth ancré ≈ projection sol, le pinhole surestime ×1,5-2,5
  au-delà de 15 m), sur les caméras les mieux corrigées — avant et droite retenues par la calibration
  2a, arrière et gauche rejetées (`48b46df`, CHANGELOG) ; intrinsèques mesurées avant/arrière
  (`camera_intrinsics`, 2026-09-30) ; ⚠ seule l'avant porte un masque de route aujourd'hui ;
- la HAUTEUR : boîte × distance / focale (fy), quand la boîte n'est ni coupée au bord ni masquée ;
- la LARGEUR : la plus PETITE largeur du masque de segmentation de l'objet sur sa trajectoire (vu de
  face ou de dos) ; la LONGUEUR : la plus GRANDE (vu de profil) — à la distance de l'image, au cap connu.
  ⚠ Suppose les masques gardés (limite n°3, « masques JETÉS à l'extraction » : à remesurer, le mode
  segment a pu changer depuis) ;
- puis une dimension PAR OBJET (`global_track_id`), robuste (médiane des mesures proches), qui
  remplace `H_classe` dans le pinhole et le gabarit dans le TTC et les tableaux — et la fusion
  pinhole ↔ profondeur ↔ sol devrait mieux converger, voire se corriger d'elle-même (un désaccord
  devient une mesure de plus, pas un bruit). ⚠ Le TTC est insensible à un biais d'échelle constant
  (§Limites) ; ce qui gagne, ce sont les DISTANCES (dmin, d0/d1/d2, écarts latéraux, côtés de caisse
  du point 3 de « Repris le 2026-12-17 »).
⚠ Relevé à la clôture du même jour : les dimensions de classe sont aussi écrites deux fois dans le JS
de la page (`static/cam_analyzer/js/index.js:3009-3010`, `CLASS_DIMS_JS`, et `:4221-4222`, l'empreinte
de la vue de dessus) — une dimension par objet devra être SERVIE à la page, pas recopiée une troisième
fois.
✅ **Démarche validée par Fabien le même jour** : commencer par des essais sur les sessions DÉJÀ
traitées, sous la bascule de comparaison ; si l'estimation s'améliore — notamment la distance des
objets ÉLOIGNÉS, là où le pinhole surestime —, généraliser, et passer toutes les caméras sur ce qui
leur manque (masque de route, profondeur, masques des objets).
À la reprise : une ⚑ (OFF), une métrique chiffrée (dispersion des positions d'un même véhicule entre
caméras, `placement_spread` ; écart aux stationnés ancrés), le calcul pur au monde Data
(`wama_data/functions/geometry/`, à côté de `depth_geometry.masked_depth`).

🔄 **Étape 1 construite le 2026-12-18 — la HAUTEUR par objet** (plan accordé par Fabien le même jour :
hauteur d'abord, longueur et largeur à l'étape 2, servir la page à l'étape 3). Trois ÉCARTS à ce qui
est écrit ci-dessus, chacun mesuré :
- **la référence proche est la PROJECTION SOL, pas la profondeur** : sur `4da52df3`, la profondeur ne
  couvre que 185 détections sur 685 304 (96 images de profondeur) ; la projection sol, bas de boîte
  entier, est calibrée sur les quatre caméras ;
- **pas de masque d'objet** : ils ne sont pas gardés (limite n°3 confirmée), donc la largeur et la
  longueur attendent l'étape 2 (largeur de boîte + cap lissé APRÈS le tracking) ;
- **un objet est un SEGMENT de `track_id` local, pas un `global_track_id`** : la mesure se fait AVANT
  le tracking 360°, pour servir aussi le TTC, qui place au pinhole sans identifiant global ; un
  `track_id` se réutilise (≈ 65 % s'étendent sur plus de 60 s), un trou de plus de 4 s ouvre un autre
  objet — règle sortie au commun de l'app le 2026-12-26 (`utils/local_tracks`), lue aussi par les
  événements de voie, le TTC par caméra, les segments et les indicateurs (⚑ `split_reused_track_ids`).
Le facteur servi est **RELATIF** : la hauteur apparente de l'objet rapportée à la médiane de son
groupe (caméra, classe), jamais l'absolu — le biais commun d'une caméra par portée reste à ⚑
`range_correction`, sans double correction (contre-épreuve : servir l'absolu fait rougir la garde
`tests_object_dimensions`). Facteur borné à [0,6 ; 1,6], au moins 5 vues proches (1,5-15 m, boîte
entière à 8 px des bords), groupe d'au moins 10 objets, sinon la population.
Où : calcul pur `wama_data/functions/geometry/object_dimensions.py` (`object_height_scales`, au
catalogue) ; passe **« Dimensions des objets »** (`object_dimensions`, étage calcul, entrée de côté du
tracking comme `depth_calc`) qui écrit `config['object_scales']` et son rapport en
`results_summary['object_dimensions']` ; ⚑ `object_dimensions` (OFF) lue par le tracking 360°
(placement pinhole d'une boîte ENTIÈRE) et le TTC ; compteur `object_scales_applied` dans les deux
rapports. La passe est `on_demand` : elle ne part que nommée.
**Mesuré sur le banc `d7b8a6cd`, le 2026-12-18 — aucun gain** (A/B par `_run_global_tracking`, chaque
bras dans sa transaction annulée, base vérifiée intacte) :
- la mesure tient : 4026 objets sur 6269 vus de près reçoivent une hauteur (1399 trop peu de vues,
  844 hors bornes), facteurs p10/p50/p90 = 0,70 / 1,02 / 1,35 ; sur des vues qui n'ont PAS appris
  (15-25 m), l'écart boîte ↔ sol se divise par deux (0,229 → 0,116, 28 objets) ;
- mais le tracking n'en gagne rien. Facteur sur les boîtes entières seules : doublons 42 → 45, relais
  ratés 47 → 45, étalement des garés 1,27 → 1,31 m, accord entre caméras inchangé à ±0,02 — neutre,
  parce que le pinhole sur boîte entière ne place que 4 % des détections (sol 77 %, boîtes coupées
  19 %). Facteur AUSSI sur les boîtes coupées : doublons 42 → 62, relais ratés 47 → 56 — RETIRÉ de
  ce chemin (une hauteur tronquée n'est pas la hauteur de l'objet) ;
- ⚠ l'écart divisé par deux à 15-25 m se mesure contre une projection sol elle-même BIAISÉE à cette
  portée (« biais de distance » du banc, caméra avant : sol 0,73 à 10-20 m, 0,65 à 20-30 m) : ce
  n'est pas une vérité terrain, c'est l'accord de deux méthodes.
⚠ Un premier A/B, les deux bras dans UNE transaction, montrait des écarts entre caméras de 3,3 → 2,3 m
: FAUX, le bras ON héritait de la calibration sol réécrite par le bras OFF (copie superficielle de
`config`). Toujours un bras par transaction, depuis une copie PROFONDE.
⚠ Attente dite à Fabien avant d'écrire, et que la mesure confirme : la SURESTIMATION lointaine
(×1,5-2,5) est un rétrécissement des boîtes avec la distance, commun à tous les objets — affaire de
`range_correction`. ✅ *(relevé du 2026-12-26 : décidé le 18/12, étape 2 livrée le 19/12.)* Reste à
décider (Fabien) : essayer sur `4da52df3` (quatre caméras,
`range_correction` ON), passer à l'étape 2, ou retirer.
→ **Décidé le 2026-12-18 (Fabien) : étape 2**, avec son objectif reformulé — *« un meilleur placement des
objets en vue de dessus par une meilleure évaluation de la distance au-delà de 15 m […] que les voitures
suivent bien la route (ne se retrouvent pas sur les trottoirs, pelouses) »*. Le suivi d'un même objet n'est
qu'un moyen. Et la mesure des dimensions se fait « au moment opportun » depuis le DÉTOURAGE de la
segmentation : objet entier dans l'image, proche (là où la distance est la mieux mesurée), largeur quand
l'emprise mesurée est la plus petite, longueur quand elle est la plus grande — toujours sous bascule.
Pourquoi l'étape 1 ne pouvait pas y servir : loin, c'est la projection SOL qui place (77 % des
détections), et c'est elle qui comprime (« biais de distance », avant : 0,56 à 25-30 m, 0,51 à 30-40 m).
Deux préalables posés le jour même : **les contours gardés** (limite n°3 ci-dessus, passe
`object_contours`) et **la mesure de l'objectif**, ci-dessous.

**Métrique #7 — mobiles HORS de la chaussée, par portée** (2026-12-18, `placement_metrics.
off_road_by_range`, calculée à chaque tracking 360°, `results_summary['off_road']` + console) : positions
AFFICHÉES (`world_en`) des véhicules qui roulent (famille garable, hors garés), écart signé au bord de
l'emprise IGN (`road_footprint`, celle de ⚑ `parked_off_road`), par tranche de distance à leur caméra.
**Situation de départ sur `4da52df3`** (rejeu du vrai `_run_global_tracking`, transaction annulée, base
vérifiée intacte ; 243 711 positions) :

| part sortie de > 3 m | 0-15 m | 15-25 m | 25-40 m | 40-80 m |
|---|---|---|---|---|
| toutes caméras | 5,4 % | 10,5 % | 19,0 % | 20,9 % |
| avant | 3,8 % | 5,6 % | 11,8 % | 17,4 % |
| arrière | 4,0 % | 7,7 % | 16,3 % | 17,8 % |
| gauche | 4,7 % | 14,3 % | 33,7 % | 38,5 % |
| droite | 8,6 % | 30,9 % | 51,8 % (n=1612) | 53,7 % (n=287) |

De combien elles sortent (p90 des positions dehors) : 3,1 / 5,5 / 8,2 / 12,9 m. ⚠ La part « dehors » au
seuil de 0,5 m ne mesure PAS le placement : 45 % à moins de 15 m comme au-delà de 40 m, écart signé
médian ≈ 0 — l'emprise IGN est trop étroite pour le CENTRE d'un véhicule (largeurs sous-estimées,
débouchés de carrefour). D'où le seuil de 3 m, que la tranche proche valide (5,4 %). Les LATÉRALES
décrochent le plus : cohérent avec la métrique #6 (elles écartent les garés de +1,3 à +1,5 m).
C'est le chiffre que tout levier de distance lointaine (dimensions par objet, étape 2) doit faire
baisser, par tranche et par caméra, sans dégrader la tranche proche.

**Corrigée le 2026-12-19 : « qui roule » se MESURE** (`multicam_tracker.track_rolls`) — déplacement net
d'au moins 10 m, au plancher de vitesse des garés (2 m/s), par le déplacement ROBUSTE de la garde des garés
(`robust_displacement`, médianes du premier et du dernier tiers ; une première version prenait les deux
extrémités brutes, ramenée à la revérification du jour). « Pas qualifié garé » ne suffisait pas : la
ventilation par caméra ET méthode de placement (`off_road['by_source']`, ajoutée le même jour) montrait
les latérales mauvaises quelle que soit la méthode, signature possible de garés non reconnus. Référence
(1923 tracks qui roulent ; même rejeu, base intacte) :

| part sortie de > 3 m | 0-15 m | 15-25 m | 25-40 m | 40-80 m |
|---|---|---|---|---|
| toutes caméras | 6,7 % | 10,9 % | 21,1 % | 23,9 % |
| avant | 5,8 % | 6,0 % | 12,9 % | 20,9 % |
| arrière | 4,2 % | 7,8 % | 18,3 % | 18,3 % |
| gauche | 4,7 % | 17,3 % | 42,9 % | 62,7 % |
| droite | 13,3 % | 36,6 % | 48,2 % (n=916) | 56,6 % (n=263) |

Les latérales restent mauvaises : ce n'étaient donc pas (seulement) des garés. Par méthode (relevé avec
la première version du critère), la projection sol domine leurs sorties (droite, 15-25 m : 36,8 % sur 3098 positions) ; la hauteur de boîte, là où elle
place les lointains (arrière, 40-80 m : 11,7 % contre 23,8 % pour la projection sol), sort moins — mais
ces populations ne sont pas les mêmes objets.

**⚑ `far_object_height` (2026-12-19, OFF)** — au loin, la distance par la hauteur de boîte prend le relais
de la projection sol, par un fondu de 25 à 31 m de distance sol, sur une boîte entière seule (derrière une
projection sol, qui refuse les boîtes coupées en bas ou sur un côté ; une boîte coupée en HAUT garde la
projection sol) ; au tracking, chaque méthode garde sa correction de portée. Un RELAIS, pas une fusion :
les deux positions viennent de la même boîte, et `fusion/estimates` refuse de fusionner deux estimations
qui partagent leur donnée native — c'est un choix de méthode selon la portée, fondu pour qu'aucune
position ne saute (`prediction_adapter.far_height_relay`). Le même relais sert le tracking 360° et le
TTC (revérification du jour : il n'était d'abord branché qu'au tracking).

**Mesure finale** (code livré, critère robuste ci-dessus ; `4da52df3`, un bras par transaction annulée,
base vérifiée intacte) :

| bras | 0-15 | 15-25 | 25-40 | 40-80 | étalement des garés (RMS médian / p90) | relais ratés | tracks mélangeant 2 objets |
|---|---|---|---|---|---|---|---|
| OFF | 6,7 % | 10,9 % | 21,1 % | 23,9 % | 1,01 / 1,74 m | 74 | 205 |
| **ON** (142 583 détections relayées) | 5,6 % | 11,1 % | 10,3 % | 13,3 % | 1,05 / 1,85 m | 67 | 190 |

Par caméra : avant 25-40 m 12,9 → 7,8 %, 40-80 m 20,9 → 12,9 % ; arrière 18,3 → 7,8 % et 18,3 → 12,5 % ;
gauche 42,9 → 25,5 % et 62,7 → 56,9 % ; **droite dégradée** au-delà de 25 m (48,2 → 59,6 %, 56,6 →
72,3 %, sur 604 et 83 positions). ⚠ Pas à population fixe : « qui roule » se juge sur le placement de
chaque bras (1923 tracks OFF, 1541 ON), et les positions lointaines comptées baissent (40-80 m : 36 230
→ 19 930) ; les garés reconnus montent (612 → 652) — au loin, une projection sol qui divague faisait
« rouler » des garés.

Exploration qui a fixé les réglages (même jour, PREMIÈRE version du critère « roule », extrémités brutes —
les chiffres ne se comparent qu'entre eux) :

| bras | 0-15 | 15-25 | 25-40 | 40-80 | étalement des garés (RMS médian) | relais ratés | tracks mélangeant 2 objets |
|---|---|---|---|---|---|---|---|
| OFF | 6,2 % | 11,2 % | 19,2 % | 20,6 % | 1,01 m | 74 | 205 |
| ON, fondu dès 15 m, hauteur de l'objet | 5,6 % | 12,2 % | 10,9 % | 14,4 % | 1,21 m | 72 | 183 |
| ON, fondu dès 15 m, hauteur de la classe | 5,5 % | 12,1 % | 10,3 % | 13,8 % | 1,19 m | 63 | 187 |
| ON, dès 20 m, classe | 5,4 % | 12,4 % | 10,7 % | 13,7 % | 1,10 m | 67 | 188 |
| **ON, dès 25 m, classe (retenu)** | 5,4 % | 11,5 % | 10,9 % | 13,3 % | 1,05 m | 67 | 190 |

Départ à 15 et 20 m écartés (tranche 15-25 m et étalement des garés dégradés) ; le facteur par objet n'y
gagne rien (même constat qu'à l'étape 1) : la bascule prend la hauteur de la classe, celle de l'objet
seulement si ⚑ `object_dimensions` est ON. ⏳ `decision:cam-dimensions-des-objets` Décision de Fabien : l'allumer sur la session (droite à
part), et la caméra droite, qui décroche avec les deux méthodes.
🔄 *Diagnostic de la caméra droite (2026-12-19, ordre de Fabien)* : SAM3 se déclare désormais par
caméra (`sam3_positions`), la droite pour CONTRÔLE seulement — ni calibration ni agrégation monde ne
lisent ses marquages (une source de calibration n'en est pas le contrôle). La couche « Erreur GPS »
de la carte sépare la part de la POSE (fixe brut contre position recalée par la voie). ✅ *(relevé du
2026-12-26 : fait et mesuré le 20/12 sur les deux sessions (`d105e44fc`, `1e2610951`).)* Lancer SAM3
sur la droite de `cf6bea64` (puis de `4da52df3`, même profil 4), confronter ses passages piétons
projetés aux mêmes passages vus par l'avant et à l'IGN, courbe d'erreur par portée ; plus tard,
bâtiments IGN et panneaux normés comme références indépendantes.
✅ *Mesuré le 2026-12-20* (`cf6bea64`, SAM3 droite : 2 082 images en 23 min ; lecture seule) : bord de
contact des passages piétons SAM3, projeté par la calibration de la caméra, contre le BORD du passage
segmenté sur l'orthophoto IGN (`ortho_markings`, 14 fenêtres sur 28 ; écart médian, appariement ≤ 8 m),
par portée depuis la caméra, sous deux poses de la navette :

| caméra | pose | 2-5 m | 5-8 m | 8-12 m | 12-20 m | 20-40 m |
|---|---|---|---|---|---|---|
| avant | GPS sans recalage par la voie | 2,04 | 3,35 | 2,11 | 2,01 | 1,55 (n=112) |
| avant | recalée par la voie (⚑ ON, celle de la chaîne) | 1,24 | 0,95 | 0,90 | 1,15 | 0,83 (n=123) |
| droite | GPS sans recalage par la voie | 4,49 | 5,39 | 5,62 | 6,04 (n=64) | — |
| droite | recalée par la voie | 1,09 | 1,06 | 0,60 | 1,03 (n=80) | — |

Lecture : sans recalage, la droite porte un biais RADIAL de −2 à −3 m que la pose recalée efface
(+0,4 à −0,2 m) — c'était l'erreur latérale du GPS, vue dans l'axe de la caméra droite. Avec la pose
de la chaîne, la droite place ses marquages comme l'avant (≈ 1 m, sans croissance jusqu'à 20 m) : sa
calibration sol PROCHE n'est pas en cause. Son décrochage au-delà de 25 m (hors chaussée 48 → 60 %
sous ⚑ `far_object_height`) reste donc à chercher dans le LOINTAIN, où aucun passage ne la contrôle
(aucun au-delà de 20 m) : un écart de tangage invisible à 12 m croît comme le carré de la portée. 🔄
*(relevé du 2026-12-26 : mesuré sur `4da52df3` et façades essayées sans succès le 20/12 (`1e2610951`,
`3fa4dfc41`) ; reste une référence lointaine pour la caméra droite.)*
une référence lointaine pour la droite (façades IGN, rangées de garés), et la même mesure sur
`4da52df3` (sa ligne SAM3 droite est en attente, même profil).
✅ *Devenu une PASSE le 2026-12-20* (Fabien : « par la route du cam analyzer en ajoutant les étapes au
pipeline », « l'UI qui doit aussi comporter ces étapes ») : « Contrôle des caméras (passages piétons
IGN) », `marking_control`, étage CALCULS, après `sam3_markings`, `ortho_recalage` et
`lane_map_recalage`. Pour chaque caméra déclarée en SAM3 au profil (les quatre sur le profil 4 depuis
le même jour, SAM3 lancé sur toutes celles qui ne l'avaient pas), la mesure ci-dessus, sous les deux
poses — `ortho_markings.camera_marking_control`, sur la brique pure WAMA Data
`geometry.reference_gap_by_range` (métrique #8, la seule à vérité indépendante des caméras). Résultat
dans `results_summary['marking_control']`, lignes lisibles à la console et dans l'info-bulle de la
passe au panneau. Une MESURE : rien ne la lit dans la chaîne — *sauf, depuis le 2026-12-23, la correction
ortho sous ⚑ `abeam_anchors`* (ses passages au niveau d'un passage piéton en deviennent les ancres ; la passe
est déclarée avant la correction, cf. « Pourquoi la navette est mal placée… »).
✅ *Jouée le 2026-12-20 par son ▶ (route `launch_session_passes`) sur `4da52df3` et `cf6bea64`*, SAM3
fait sur les quatre caméras des deux : résultats IDENTIQUES entre l'original et la copie (mêmes vidéos,
mêmes détections SAM3 — 740 / 294 / 619 / 385 sur gauche / arrière / avant / droite, comme les contours
le 2026-12-17), et avant/droite identiques au centième à la mesure du script ci-dessus (rien perdu au
passage en passe). Gauche et arrière, écart médian (m) :

| caméra | pose | 2-5 m | 5-8 m | 8-12 m | 12-20 m | 20-40 m |
|---|---|---|---|---|---|---|
| gauche | GPS sans recalage par la voie | 1,64 | 1,36 | 2,85 | — | — |
| gauche | recalée par la voie | 1,43 | 1,26 (n=1504) | 1,65 | — | — |
| arrière | GPS sans recalage par la voie | 2,75 | 2,03 | 2,98 | 1,44 | 1,47 (n=22) |
| arrière | recalée par la voie | 1,55 | 1,10 | 1,31 | 1,53 | 1,10 (n=22) |

Lecture : sous la pose de la chaîne, les QUATRE caméras placent leurs passages proches à 0,6-1,7 m
(médiane), sans croissance avec la portée là où il y a des passages ; la pose GPS seule est moins bonne
partout, sauf l'arrière à 12-20 m (1,44 contre 1,53 m — corrigé le 2026-12-28). La gauche ne voit aucun passage au-delà de 12 m ; l'arrière garde un radial de −1 m à 2-5 m
(place trop loin) et la gauche de +0,6/+0,7 m à 5-12 m (trop près). La gauche ne porte pas le biais
miroir de celui de la droite sous la pose GPS (+0,1 à +0,6 m contre −2 à −3 m) — non expliqué : ses
passages sont vus à d'autres instants, où l'erreur du GPS peut différer (non vérifié). ⏳ inchangé : la
référence LOINTAINE (au-delà de 20 m, aucune caméra n'a de passage pour se contrôler).
🔄 *Référence lointaine de la droite, première mesure (2026-12-20, `4da52df3`, lecture seule ; demande de
Fabien)* — deux références EXISTANTES essayées au-delà de 20 m :
· **Garés** (métrique #4, point fixe pris sur les vues proches 4-12 m de TOUTES les caméras au lieu de la
  seule caméra jugée) : inutilisable pour la droite — **3 à 8 garés** vus au-delà de 25 m avec une
  référence proche, contre 214-247 pour l'avant et l'arrière ; leurs écarts (35-45 m) sont des erreurs
  d'association du suivi, pas une mesure. Le rejeu redonne la #4 en service pour avant / arrière / gauche
  (avant, sol : 0,87 à 20-25 m, 0,76 à 25-40 m, 0,55 à 40-80 m — la compression connue).
· **Chaussée IGN avec le SENS** (métrique #7 + part radiale du bord le plus proche) : la droite place
  peu de mobiles au-delà de 25 m (447 positions à 25-40 m, 79 à 40-80 m, contre 17 000 à 27 000 pour
  l'avant et l'arrière) ; dehors à 65 % et 54 %, et alors surtout TROP LOIN (225 contre 66 ; 42 contre
  1), médiane 4,4 et 5,7 m au-delà du bord — le contraire de la compression sol de l'avant et de
  l'arrière. Petit échantillon, et une autre rue sur le rayon fausse le sens.
⚠ Relevé en passant, non établi : la courbe de biais persistée de la droite (`config['range_bias']`,
boîte 1,37 / 1,60 / 1,62 de 4 à 20 m, Tracking 360° du 2026-10-29) ne se retrouve pas au rejeu avec la
géométrie actuelle (0,99 / 1,11 / 1,28), et ⚑ `range_correction` est ON sur les deux sessions.
✅ *Établi le même jour* (vraie `measure_range_bias`, entrées du tracking, lecture seule) : la courbe est
PÉRIMÉE pour la **droite** et l'**arrière**, à jour pour l'avant et la gauche — exactement les deux caméras
dont ⚑ `offset_pitch_calib` change le tangage (droite 20,75 → 19,0°, arrière 17,5 → 16,25° ; avant
13,05 → 13,05°, gauche = l'ancre). Cause : le tracking du 2026-10-29 a appris DANS LE MÊME calcul le
tangage par l'écartement des garés et la courbe de portée sur la projection de l'ANCIEN tangage ; le
calcul suivant appliquerait les deux — la référence proche de la courbe (projection sol) a changé sous
elle. Rapport mesuré / vrai après la correction en service, au prochain Tracking 360° (4-10 / 10-15 /
15-20 / 20-25 / 25-30 / 30-40 m) : arrière sol **1,07 / 1,15 / 1,30 / 1,34 / 1,37 / 1,26** (trop loin
jusqu'à 37 %, contre 1,03-1,10 dans les positions en base) ; droite sol 1,02 / 1,07 / 1,17, boîte
0,87 / 0,90 / 0,85. Avant et gauche : 0,96-1,01. Les positions EN BASE (tracking du 29/10) ne sont pas
touchées : droite sol corrigé 0,97 / 0,86 / 0,75 (trop près au loin), arrière 1,03-1,10. Décision de
Fabien (2026-12-20) : garder le tangage avec la courbe.
✅ *Fait le même jour*, ⚑ `range_curve_same_pitch` (OFF par défaut) — `multicam_tracker.range_curves_to_apply`,
`range_fix`, `depth_geometry.ground_point_at_pitch`. La courbe retient le tangage de sa projection
(`config['range_bias'][caméra]['pitch_deg']`) ; sous un autre tangage, le point projeté est RAMENÉ sous ce
tangage (même pixel, sol plat, hauteur de `ground_calib`) avant la courbe ; la courbe de hauteur de boîte
s'applique toujours. *La première forme (attendre un tangage identique) a été mesurée et abandonnée* : le
tangage par l'écartement des garés BOUGE d'un calcul à l'autre, courbes appliquées ou non (cinq passages
neutralisés : avant 13,05 ↔ 14,05°, droite 19,0 → 21,5 → 19,0 → 20,5 → 20,25°, arrière 16,25 → 15,5°) —
une courbe ne s'appliquait plus qu'un passage sur cinq. A/B de la forme retenue, trois passages
neutralisés de la vraie `annotate_global_tracks` (écritures bloquées : 3 `bulk_update`), passage 1 = courbes
du 29/10 avec le tangage où elles ont été apprises : arrière sol corrigé **1,12 / 0,97 / 1,00 / 1,02 /
1,00 / 0,93** (contre 1,28 / 1,10 / 1,28 / 1,29 / 1,36 / 1,24 sans la bascule), puis 1,00-1,02 aux passages
2 et 3 ; avant 0,94-1,00 au passage 3 sous un tangage passé de 13,05 à 13,55° ; arrière hors chaussée
(#7, au-delà de 3 m) 25-40 m **17,9 → 6,3-10,0 %**, 40-80 m **18,0 → 11,6-12,9 %**. La droite reste sans
référence au loin (sol jugé jusqu'à 15 m seulement ; une courbe de boîte à 2,74 sur une tranche maigre,
écartée par `range_curve_is_usable` au passage suivant). Script : scratchpad `ab_shift.py`.
⏳ **Le tangage par l'écartement des garés est MAL DÉTERMINÉ** (relevé ci-dessus ; une de ses deux causes, la
référence qui change, est traitée le 2026-12-31 par ⚑ `steady_reference_camera`, « La caméra de RÉFÉRENCE des
inclinaisons » plus bas ; l'autre, l'écart plat près de son minimum, reste) :
`offset_pitch_search` s'arrête à ±1° d'un passage à l'autre sur une même session (grille de 1° puis
±0,75° autour du meilleur point : l'écart médian des garés est plat près de son minimum, et l'ancre
change avec sa propre courbe). Au loin, 1° vaut un quart de la portée — ⚑ `range_curve_same_pitch` en
absorbe l'effet là où une courbe sol existe, pas au-delà de sa dernière tranche ni sur une caméra sans
garés lointains (la droite) : la projection y suit le tangage du passage. À trancher : un critère d'arrêt (ne
changer le tangage que si l'écart baisse franchement), ou une incertitude rendue avec le tangage.
🔄 *(relevé du 2026-12-26 : façades essayées le 20/12 (`3fa4dfc41`), leur pied n'est jamais visible sur
ce parcours, piste écartée ici ; la référence au loin reste à trouver.)* Référence vraiment INDÉPENDANTE
au loin : les façades IGN (BD TOPO, `geo.ign_vector.fetch_buildings`),
mesurées par la même brique que la #8 (`reference_gap` sur les emprises de bâtiments) — il faut le pied
des façades segmenté dans l'image (SAM3, invites déclarées au profil `sam3_markings_prompts`).
❌ *Essayé le 2026-12-20* (test SAM3 d'une image, invites essayées `building` et « bottom edge of a
building wall where it meets the ground », sans toucher au profil ; droite de `4da52df3`, les six images
de la planche de 24 où un bâtiment se voit — 6286, 35624, 48198, 52389, 60771, 81727) : SAM3 détoure bien
les BÂTIMENTS (2 à 8 masques par image à 0,4-0,8, aucun sur 81727), mais l'invite « pied de façade » ne
rend RIEN, et le bas des masques n'est jamais le pied du mur : haie, muret, clôture ou voiture devant, sur
les six. Projeter ce bas au sol placerait trop LOIN par construction. Et la résolution borne la mesure
même sans masquage : 384 × 248 px, 53° de champ vertical → 0,21°/px ; à 2,4 m de hauteur, une ligne
d'image vaut ≈ 1 m à 25 m et ≈ 2,5 m à 40 m. Sur ce parcours (périurbain, haies), les façades ne sont pas
une référence de PORTÉE pour la droite ; elles resteraient une référence de CAP (arêtes verticales des
bâtiments contre les coins IGN), qui ne dit rien de la portée.

**Métrique #9 — la chaussée LE LONG DU RAYON (2026-12-20)** — la suite proposée et acceptée le même jour
(« Ok pour […] la suite que tu proposes ») : la #7 dit qu'un mobile sort de la chaussée, pas dans quel
SENS la caméra se trompe (le bord le plus proche peut être celui d'une autre rue, de côté — c'était le
défaut du relevé (B) plus haut). Le rayon de la caméra vers le mobile coupe l'emprise IGN sur des plages
de portée (`geometry.ray_road_intervals`) ; un véhicule qui roule est dans l'une d'elles, et l'écart
signé à la plus proche dit trop près (> 0) ou trop loin (`ray_road_gap`, `ray_road_gap_by_range`, brique
pure WAMA Data, `FunctionSpec` auto-déclarée). Calculée à chaque tracking 360°, à côté de la #7 et sur
la même population (`track_rolls`), mais sur les placements BRUTS de chaque caméra (ceux de l'accord entre
caméras, avant lissage), une position par objet, caméra et demi-seconde (`RAY_ROAD_STEP_S`, ~0,3 ms le
rayon) : `results_summary['off_road']['ray_by_camera' | 'ray_by_source']`, une ligne de console par caméra.
Mesure seule, sans bascule. Jouée le jour même, neutralisée, sur `4da52df3` (OFF = config en service ; ON
= ⚑ `range_curve_same_pitch`, courbes du 29/10 ramenées à leur tangage) — part dans la chaussée / trop
près / trop loin, par tranche 0-15 / 15-25 / 25-40 / 40-80 m :

| caméra | OFF | ON |
|---|---|---|
| arrière | 63/18/19 · 53/25/22 · 55/20/25 · 59/17/25 % | **79/8/13 · 67/15/18 · 69/11/20** · 59/14/28 % |
| droite | 40/31/29 · 50/27/23 · 35/34/31 (n=140) · 47/12/41 (n=32) % | 39/39/22 · 39/33/28 · 35/44/21 (n=66) · — (n=2) |
| gauche | 49/12/39 · 50/36/14 · 40/25/35 · 37/18/46 % | inchangée (l'ancre) |
| avant | 52/13/35 · 56/11/34 · 58/9/33 · 61/8/31 % | 64/10/26 · 63/10/28 · 60/9/32 · 62/8/31 % |

Lecture : la #9 VOIT le défaut de la courbe périmée (arrière, part dans la chaussée +14 à +16 points jusqu'à 40 m
sous la bascule) — elle mesure ce qu'elle doit. Pour la droite, elle ne confirme PAS le « trop loin » du
relevé (B) au bord le plus proche : jusqu'à 40 m, ses positions hors chaussée se partagent presque à
égalité entre trop près et trop loin (31/29, 27/23, 34/31 %) — PAS DE SENS NET, de la dispersion plutôt
qu'un biais (*corrigé le 2026-12-21 : la première lecture disait « plutôt trop près » sur la seule médiane
des écarts, +0,6 à +3,8 m, que les parts ne soutiennent pas*) ; et seule la moitié de ses mobiles tombe
sur la chaussée de son rayon (40-50 %). Au loin l'échantillon est maigre (140 positions jugées à 25-40 m,
32 au-delà) — pas de conclusion sur sa portée lointaine. ⚠ Limite : un rayon qui file LE LONG
de sa rue (l'avant, l'arrière dans l'axe) ne la quitte qu'au bout, et l'écart à ce bout ne dit rien de la
portée — d'où le « trop loin » de −5 m de l'avant dès 0-15 m. ⏳ Ne juger que les rayons qui COUPENT une
rue (angle entre le rayon et l'axe de la rue traversée), à décider après lecture des cas.

**La navette AU NIVEAU d'un repère — sa position LE LONG de la route (2026-12-21)** — demande de Fabien
(« commence par la navette au niveau d'un repère » ; « il faut essayer de valider certains réglages […]
être capable de donner un minimum de garanties sur les estimations, mesure de l'erreur, imprécision,
incertitude de mesure ») et son principe : ne pas corriger un paramètre qui compenserait l'erreur d'un
autre. Les leviers appris par session (⚑ `offset_pitch_calib`, ⚑ `range_correction`) mettent les
caméras d'accord entre elles, donc absorbent toute autre erreur ; il faut des repères qui ISOLENT chaque
grandeur. Celle-ci isole la pose de la navette le long de la route.
· *Ce que SAM3 rend, vu sur les images* (`4da52df3`, droite fenêtre 6, gauche fenêtre 1) : il détoure
  chaque BANDE blanche d'un passage, pas le passage entier, sur une image clé toutes les 2 s. Les
  latérales ne regardent pas à 90° (gauche −70°, droite +65,5°, `camera_geometry`) et voient surtout les
  passages des rues LATÉRALES. *Première forme essayée et abandonnée* (sonde en lecture seule) : les deux
  bords d'un passage symétriques sur une ligne d'image — 35 images gardées sur 743 à gauche, 0 sur 396 à
  droite, un passage de 4,7 m à 2,5 m remplit le champ.
· *Forme retenue* — brique pure WAMA Data `geometry/landmark_alignment.py` (`FunctionSpec`
  `landmark_abeam_offset`, facette estimateur `offset`, σ par passage) : pour chaque image, les bandes vues
  à moins de 15 m (`ortho_markings.ALIGN_MAX_RANGE_M`), TOUS leurs sommets projetés (une bande peinte est
  au sol), placées sous la pose de la navette, sont GLISSÉES le long de la route jusqu'à tomber au mieux
  dans les passages de l'orthophoto (`along_alignment`, part de surface couverte sur une grille de 5 cm ;
  > 0 = la carte place le passage plus loin, la navette est dessinée en ARRIÈRE). Une image ne compte que
  si son plateau de glissements presque aussi bons fait moins de 2 m, sans second plateau (bandes
  répétées, deux passages) ni optimum au bord de la recherche de ±8 m (un passage voisin répond mieux).
  Par fenêtre, la médiane des images prises AU NIVEAU du passage (son milieu à moins de 3 m de la caméra
  le long de la route) : la part de la caméra s'y annule, quelles que soient ses erreurs de hauteur,
  d'inclinaison ou d'échelle (`abeam_offsets`, intervalle à 95 % par rééchantillonnage des images, dès
  trois images). Rangée dans la passe « Contrôle des caméras » (mêmes images, mêmes poses),
  `results_summary['marking_control']['pose_along'][pose]` : `passes`, `slopes`, `rejected`, et les
  `observations` gardées (fenêtre, caméra, temps GPS, glissement, m, plateau) pour rejouer l'analyse sans
  la vidéo. Mesure seule, sans bascule.
· *Jouée le jour même, la vraie fonction de la passe, écritures neutralisées* (`4da52df3`, 20 s) — pose
  recalée par la voie : **13 fenêtres** lues au niveau d'un passage, navette dessinée de **−2,05 à
  +5,25 m** le long de la route selon la fenêtre (médiane +1,55 m), **σ médian 0,41 m** là où trois images
  ou plus le disent ; pose GPS seule : 8 fenêtres, de −6,65 à +7,45 m. 265 images retenues sur 616
  (185 sans passage correspondant, 166 ambiguës). Cinq fenêtres portent une navette dessinée 4,4 à
  5,25 m en arrière (fenêtres 2, 9, 25, 10, 18) — du même ordre que ce que `measure_passes` relevait à
  la caméra avant (« 5 à 7 m trop en arrière à 2983 s ») ; la correspondance fenêtre par fenêtre n'est
  pas faite.
  ⚠ *Rejouée à la revérification du même jour — les chiffres ci-dessus sont PÉRIMÉS.* Deux défauts de la
  première version : (1) le contrôle projetait les bandes SANS l'inclinaison mesurée, alors que le tracking
  360° l'applique (⚑ `offset_pitch_calib`, ALLUMÉE sur `4da52df3` et `cf6bea64`) — il lit désormais la
  projection du tracking (`multicam_tracker.session_ground_projectors`), et la bascule périme aussi cette
  passe ; (2) « 166 ambiguës » mêlait trois causes. Rejeu (écritures neutralisées, 0 tentative, 27 s), pose
  recalée par la voie : **13 fenêtres, de −1,8 à +6,05 m (médiane +1,55 m), σ d'un passage médian
  0,38 m** ; 252 images retenues, écartées : 189 sans passage correspondant, 8 ambiguës (second plateau),
  66 au bord de la recherche de ±8 m (un passage voisin répond mieux), 94 au plateau trop large (bande trop
  courte pour dire où). Pose GPS seule : 8 fenêtres, de −6,65 à +7,45 m (108 retenues ; 285 / 1 / 148 /
  67). Pentes (pose recalée) : avant **−0,19** [−0,29 ; −0,09], arrière **−0,27** [−0,39 ; −0,19], droite
  −0,11 [−0,22 ; 0,00], gauche **+0,37** [+0,13 ; +0,53] — la lecture qui suit vaut toujours.
· *La PENTE avec la distance du repère* (`along_slopes`, par caméra, intervalle par rééchantillonnage des
  fenêtres) : avant **−0,18** [−0,27 ; −0,08], arrière **−0,16** [−0,28 ; −0,07], droite −0,30, gauche
  **+0,40** [+0,17 ; +0,55]. Deux lectures possibles, qui ne se corrigent pas de la même façon : (1)
  chaque caméra place les bandes trop loin (avant, arrière, droite) ou trop près (gauche) le long de la
  route ; (2) la pose de la navette DÉRIVE pendant le passage (l'avant voit le passage avant que la
  navette l'atteigne, l'arrière après) : une dérive donne la MÊME pente à TOUTES les caméras. ⚠ Le signe
  ne départage pas : des caméras qui placent trop loin donnent aussi une pente négative à l'avant comme à
  l'arrière (*corrigé le même jour, à la mise en schéma : la première rédaction disait qu'une même pente
  avant/arrière signait la dérive*). Ce qui penche : avant, arrière et droite sont proches (−0,16 à
  −0,30), et un contrôle indépendant du GPS (sonde `stripe_length.py`) — la longueur au sol d'une bande
  ENTIÈRE vue par l'arrière fait 3,8-4,2 m à 0-15 m pour un passage de 4,7 m sur l'orthophoto : l'arrière
  ne place donc PAS 20 % trop loin. La lecture (2) est la plus probable pour l'avant et l'arrière, non
  établie. La gauche, de pente opposée, porte une erreur propre (bandes de 3,4 m à 0-6 m).
  Schéma : « Un repère sûr dit où est vraiment la navette », rapport du cam_analyzer (`/reports/cam-analyzer/`,
  section « Le placement, en schémas »).
· *Ce que la mesure ne sépare pas — son budget d'incertitude*, à chiffrer avant toute publication : un
  décalage du MONTAGE d'une caméra le long de la navette (il entre tel quel : à mesurer au mètre sur le
  véhicule) ; un décalage d'HORLOGE vidéo ↔ GPS (vitesse × délai : des passages à vitesses différentes le
  séparent) ; le LACET d'une latérale (distance latérale du repère × tangente de l'erreur : 0,1-0,3 m à
  3-8 m pour 2°) ; le géoréférencement de l'orthophoto ; et la part restante de la caméra au niveau du
  repère, au plus pente × distance (0,2 × 1 m ≈ 0,2 m).
  ⚠ *Et l'intervalle lui-même est une BORNE BASSE* (relecteur neuf de la revérification, 2026-12-21) : il
  rééchantillonne les IMAGES d'un passage comme si elles étaient indépendantes, alors que des images
  consécutives voient les mêmes bandes sous presque le même angle ; et la part restante de la caméra (pente
  × `abs_m_p50`) n'y entre pas. L'en-tête de colonne du rapport et la docstring de la brique le disent
  (« borne basse »). ✅ *Tranché par Fabien le 2026-12-22, « a + b »* : l'incertitude d'un passage est
  désormais COMPOSÉE (méthode GUM, `landmark_alignment.with_camera_part`, `along_track_error`) — part A,
  l'écart-type de la médiane quand on tire au hasard des BLOCS d'une seconde d'images (temps GPS, `BLOCK_S`),
  dès trois blocs (`MIN_BLOCKS`) ; part B, la part restante de la caméra, bornée par sa pire pente (bout de
  l'intervalle compris) × la distance au niveau du repère, médiane des images, comptée en loi uniforme
  (borne / √3) ; `sigma_m` = racine de la somme des carrés, `ci95_m` = décalage ± 1,96 σ. Hors du budget,
  toujours : le géoréférencement de l'orthophoto et la peinture. Rejoué sur les observations rangées de
  `4da52df3` (pose recalée par la voie) : **6 passages sur 13 portent un σ** (les autres ont moins de trois
  secondes d'images au niveau du repère), **σ médian 0,54 m** (0,38 m avec l'ancienne borne basse) ; passage
  1 : part A 0,49 m, part B 0,24 m, σ 0,54 m. La colonne du rapport le dit. Contre-épreuves rouges : blocs
  neutralisés, part de la caméra mise à zéro.
🔄 *(relevé du 2026-12-26 : (a) départagé par la mesure le 23/12 (`f1a24821f`), (c) livré sous ⚑
`abeam_anchors` et ⚑ `marking_pitch` (`8d36c8234`) ; reste (b), un repère devant et un derrière.)* À
trancher par Fabien : (a) départager les lectures (1) et (2) — vitesse GPS contre défilement des
garés, ou pose ajustée PAR IMAGE au lieu d'une par fenêtre ; (b) la mesure « un repère devant, un repère
derrière » (second dessin du schéma du repère), qui en découle ; (c) seulement ensuite, corriger la pose
par ces mesures (comme `ortho_correction` le fait déjà avec la seule caméra avant) puis mesurer
l'inclinaison des caméras sur une pose sûre, rattachée au montage et non à la session.
*(Corrigé le 2026-12-24 : « rattachée au montage et non à la session » était une lecture FAUSSE, de la
session, de la question de Fabien du 23/12 — « pourquoi l'inclinaison est réestimée à chaque
traitement ? » : mesurée une fois par session sur un repère sûr, pas refaite à chaque calcul. Le partage
entre sessions d'une même expérimentation n'a jamais été demandé ; la mesure reste par session,
`models.py:386-388`.)*

**Pourquoi la navette est mal placée le long de la route, d'un passage à l'autre (2026-12-22)** — question
de Fabien (« Pourquoi ces écarts de placement de la navette en vue de dessus ? On peut le corriger ? »).
Mesuré sur les observations rangées de `4da52df3` (sondes en lecture seule) :
· *Ce n'est pas la mesure* : sur un même passage, gauche et droite disent la même chose à ~1 m près
  (passage 2 : gauche 4,05-4,9, droite 3,0 ; 18 : 6,45 contre 5,0-6,05 ; 22 : 1,8 contre 0,75-1,15), et le
  σ d'un passage (~0,5 m) est bien plus petit que l'écart entre passages (−1,8 à +6,05 m). C'est l'erreur
  de la pose GPS le long de la route, qui change en quelques minutes.
· *Ce n'est pas un retard d'horloge* : corrélation décalage ↔ vitesse −0,26 (vitesses 1,5-4,8 m/s).
· *Une part selon le SENS* : les 13 passages sont au même carrefour (Roumanille-Poincaré) ; vers le nord
  (cap 5-10°) médiane ≈ +3,4 m, vers le sud (≈ 180°) ≈ −0,2 m. Lecture possible, faiblement établie : une
  part commune ≈ 2 m (bras de levier de l'antenne, montage, ou ~0,8 s de retard) et une part liée au sens
  ≈ ±1 m (géoréférencement de la carte, biais local du GNSS).
· *Dans un passage, le glissement dérive quand la navette freine* (passage 17 : 0 → −1,45 m pendant que m
  passe de 0,15 à −1,3) : la pose avance plus que ce que la caméra voit.
· *La correction existante ne la voit pas* : ⚑ `ortho_correction` (allumée sur `4da52df3` et `cf6bea64`)
  ancre la pose sur le bord proche du passage vu par la seule caméra AVANT (`measure_passes`), dont l'erreur
  ne s'annule pas à distance, et n'applique qu'environ la moitié (alpha 0,52) ; ses ancres s'écartent de la
  mesure au niveau du repère jusqu'à 8,5 m (passage 18 : −2,45 contre +6,05).
✅ *Livré le 2026-12-23 (« Oui pour la bascule de correction ») : ⚑ `abeam_anchors`* (défaut OFF) — les
ancres de `ortho_correction` viennent des décalages AU NIVEAU du repère (`ortho_markings.abeam_correction_passes`,
instant `t_p50` des images au niveau du repère, poids entier, ±60 s), au lieu du bord proche de la caméra
avant ; seuls les passages qui disent leur σ font une ancre ; la part commune reste non appliquée. A/B
(`4da52df3`, lecture seule) : la caméra AVANT, tenue à l'écart et devenue contrôle indépendant, voit sa
dispersion entre les 7 passages ancrés passer de 1,19 m (sans correction) à 0,96 m (ancres actuelles, tirées
d'elle-même) et 0,53 m (nouvelles). Les 6 passages sans σ, essayés aussi, en contredisaient trois de 2-5 m
(9, 10, 21). La passe le redit en console (`trajectory_offset.correction_check`). *Jouée le 2026-12-23
(10:36) par son ▶ sur `4da52df3`, bascule cochée* : mêmes chiffres (7 ancres, 1,19 → 0,53 m, part commune
1,15 m non appliquée, déplacement moyen 1,47 m, au plus 3,25 m). Le panneau ne marquait pas l'aval périmé :
la péremption suit la photo des RÉGLAGES (`recompute_stale`), pas le recalcul d'un amont. ✅ Tracking 360° et
indicateurs relancés le même jour (11:04, demande de Fabien) : 7 596 tracks globaux, 133 interactions
annotées (TTC 89, PET 133, médianes 2,0 s et 0,2 s), écart entre caméras 5,9 m sur 3 991 paires — sans
photo d'avant (faute rattrapée ci-dessous). ✅ Conflits et tableaux par véhicule relancés à 11:22, photo
avant/après (copie complète des 963 conflits et du fichier des tableaux, hors dépôt) : **conflits
identiques ligne à ligne** (ils ne lisent pas la pose de la navette, `pass_tracking` : `depends_on=
('lane_events', 'distance')`) ; tableaux 147 → 159 insertions, 60 → 59 dépassements — mais ce relevé mêle
le code depuis le 03/11, le tracking refait (véhicules renumérotés) et la bascule.
**A/B juste de la bascule (2026-12-23)** : chaîne correction → tracking → indicateurs → tableaux rejouée
DEUX fois, bascule éteinte puis cochée, dans des transactions ANNULÉES (empreinte des 402 068 images de
détections identique avant/après, bascule et état relus intacts). Bascule éteinte → cochée : écart entre
caméras 7,99 → 7,90 m ; garés 640 → 642, étalement des 108 garés appariés 1,103 → 1,103 m ; TTC 99 → 106 ;
insertions 145 → 151 (140 appariées, 5 « inséré » changés), dépassements identiques à une ligne près. Les
14 fenêtres de Roumanille-ZA (pose immobile ou déplacée de moins de 0,4 m) gardent leurs nombres
d'insertions et d'insérés : les écarts sont tous à Roumanille-Poincaré, là où la pose diffère. Aucune régression mesurée, aucun gain
mesurable par ces grandeurs non plus (la correction est une translation locale à 7 passages ; l'écart
entre caméras compare deux caméras sous la MÊME pose, il n'en dépend presque pas). ⚠ Sous la bascule, 7
passages (fenêtres 9, 10, 14, 18, 21, 25, 26 ; mesuré le soir même, rectifie « 9 fenêtres » écrit le
matin : la 22 porte une ancre au niveau, nulle, et la 27 n'avait pas d'ancre propre) perdent la correction
de la caméra avant (0,3 à 1,5 m) sans en recevoir d'autre. ✅ **⚑ `abeam_front_fallback`** (défaut OFF,
demande de Fabien le même jour) la leur rend : ancres de la caméra avant calculées comme sans
⚑ abeam_anchors (un seul chemin, `tasks.ortho_correction_anchors`), gardées seulement à 60 s ou plus de
chaque ancre au niveau (`trajectory_offset.fill_unreached` ; entre deux instants, les deux sources se
mélangent comme deux ancres quelconques) ; le contrôle par la caméra avant reste sur les seules ancres
au niveau ; la console dit les passages repris, leur amplitude, ou pourquoi la caméra avant n'a rien pu
reprendre (revérification du soir, relecteur neuf). A/B à entrées figées (rejeux annulés) : bascule éteinte = la base et le code d'avant À
L'IDENTIQUE (ancres, rapport, chaîne entière) ; cochée, les 20 fenêtres où la pose ne bouge pas gardent
leurs nombres, et les 8 insertions et 3 « inséré » qui changent sont tous dans les 7 fenêtres reprises ;
écart entre caméras 7,90 → 8,01 m, garés appariés 1,104 → 1,113 m, TTC 106 → 98 — ni gain ni perte
établis, faute de vérité terrain sur ces passages. ⏳ `decision:cam-repli-des-ancres` Fabien : cocher ou non `abeam_front_fallback` sur `4da52df3`.
⚠ **Le tracking relit sa propre sortie** (revu le 2026-12-26 : une relance sans autre changement a porté la
gauche de 20 à 24°, la droite de 19 à 24°, et l'accord avant→gauche à 10-15 m de 0,75 à 0,61 — ce que ⚑
`stable_ground_calib` empêche) : chaque calcul mesure l'inclinaison des caméras par
l'écartement des garés et l'enregistre (`tasks.py`, `config['offset_pitch']`), le suivant l'applique
(`multicam_tracker`, ⚑ offset_pitch_calib). Mesuré : 10:50 a appliqué arrière 16,25° / avant 13,05°
(29/10) et mesuré 15,75° / 13,55° (droite 19,0° stable). Deux calculs de suite ne se comparent donc
JAMAIS directement : le tracking du worker (inclinaison du 29/10) et un rejeu à l'identique (inclinaison
de 10:50) diffèrent plus que la bascule (écart entre caméras 5,95 contre 7,90 m, garés 622 contre 642,
TTC 89 contre 106) — d'où l'A/B à entrées figées ci-dessus. C'est l'étape (c) du plan déjà écrit
(« mesurer l'inclinaison des caméras sur une pose sûre, rattachée au montage et non à la session »). Limite inchangée : un seul
carrefour mesuré ici — entre deux passages (minutes d'écart), la correction ne vaut rien ; elle vaut aux
carrefours, là où TTC et PET se calculent.

**L'inclinaison des caméras sur un repère sûr (2026-12-23, « passe à l'inclinaison des caméras et
déroule »)** — ✅ *Point (a) ci-dessus TRANCHÉ par la mesure* : la pente du glissement avec la distance ne
mesure pas l'inclinaison. Une mesure qui ne dépend PAS de la pose a été trouvée — la LONGUEUR d'une bande de
passage piéton vue entière, comparée à la largeur du passage sur l'orthophoto (les deux bouts sont vus au
même instant, sous la même pose). À l'inclinaison qu'elle donne, la pente reste négative à l'avant (−0,30)
ET à l'arrière (−0,16 ; pose recalée par la voie, rejeu des deux bascules) : même signe des deux côtés, donc une dérive de la pose pendant le passage
(lecture (2)), pas une erreur de caméra.
✅ *Livré, ⚑ `marking_pitch`* (défaut OFF) : la passe « Contrôle des caméras » mesure cette inclinaison par
caméra (`ortho_markings.length_pitch`, brique pure `landmark_alignment.length_matching_value`, FunctionSpec
`landmark_length_parameter`), sur une grille autour du tangage de la CALIBRATION — jamais d'un tangage
appliqué : la mesure ne relit pas sa sortie, deux contrôles de suite rendent la même valeur. Intervalle à
95 % par rééchantillonnage des passages. Cochée, elle passe avant l'écartement des garés dans la projection
commune (`multicam_tracker.session_ground_projectors`). Mesuré sur `4da52df3` : **avant 12,28°**
[11,48 ; 12,95], σ 0,38°, 33 bandes sur 11 passages (13,55° servis) ; **arrière 16,8°** [16,58 ; 17,08],
σ 0,13°, 83 bandes sur 12 passages (15,75° servis). Les latérales n'ont rien à mesurer : leurs bandes sont en travers du champ, où leur
longueur ne suit presque pas l'inclinaison (gauche), ou jamais vues entières (droite).
✅ *Livré, ⚑ `stable_ground_calib`* (défaut OFF) — la SECONDE boucle derrière « l'inclinaison réestimée à
chaque traitement » : sous ⚑ depth_estimation, seule l'avant a un plan de profondeur, les autres se
rabattent sur l'homographie, et le tracking refaisait toute la calibration sol à chaque calcul (gauche
20 → 24° et 2,3 → 2,5 m, arrière 18,5 → 17,5° et 2,3 → 2,4 m, droite 16,5 → 16°, sur les références du
calcul précédent). Cochée, seul un changement de source voulue recalibre
(`homography_estimator.ground_calib_refresh_needed`). Sans elle, la mesure de l'arrière, faite à 2,3 m, est
refusée au tracking qui l'a recalibrée à 2,4 m.
A/B à entrées figées (cinq chaînes complètes annulées, bruit nul, bascules éteintes = HEAD) : chiffres au
CHANGELOG du 2026-12-23. En bref : l'avant cesse de placer trop près au contrôle #8 (part radiale ≈ 0,4 →
≈ 0,1 m de 2 à 20 m — cohérent avec la mesure, pas indépendant d'elle) ; le reste de l'aval bouge dans les
deux sens, ni gain ni perte établis faute de vérité terrain.
**Budget d'incertitude de la mesure, pour une publication** : l'intervalle dit la dispersion entre passages
(−0,2/+0,3° à l'arrière, −0,8/+0,7° à l'avant). S'y ajoutent, non séparés par la mesure : une erreur
d'ÉCHELLE commune — hauteur de la caméra (1 % d'échelle ≈ 0,08° à l'avant, 0,05° à l'arrière, dit en
console par caméra) et largeur
du passage sur l'orthophoto (0,22 m par pixel) — et un masque SAM3 rogné aux bouts des bandes (≈ 1 pixel par
bout, ≈ 0,5° à 10 m, vers une inclinaison plus faible, croissant avec la portée).
⏳ Restes, nommés : (1) les LATÉRALES n'ont pas de repère sûr — leur inclinaison reste celle de
l'écartement des garés, désormais ancrée sur une caméra mesurée (sous les deux bascules, l'avant devient
l'ancre ; le calcul suivant proposerait gauche 20 → 18°, droite 19 → 14,75° : à mesurer avant de le
servir) ; (2) le recalage par la voie et le placement monde des marquages gardent l'inclinaison de la
calibration, comme sous l'écartement des garés ; (3) la hauteur des caméras (2,3-2,5 m, grille de la
calibration) et la largeur des passages sont à confronter à une mesure terrain (navette Navya) ; (4)
~~« rattachée au montage »~~ — retiré le 2026-12-24 (lecture fausse, cf. plus haut) : la mesure vit par
session (`models.py:386-388`) ; d'une session à l'autre d'une même expérimentation, elle se COMPARE (une
caméra qui a bougé ou chuté se voit à l'écart), elle ne se partage pas.

**Revu avec Fabien le 2026-12-24 — quatre constats mesurés (sondes en lecture seule), avant la suite :**
· *La correction ortho n'atteint que 10,4 % du temps analysé* (7 ancres « au niveau », ±60 s chacune —
  `trajectory_offset.PASS_REACH_S`, `offset_at` sans extrapolation ; session analysée en entier, 8 376 s).
  Remarque de Fabien : *« le passage pour piéton sert à calibrer sur toute la session, pas seulement quand il
  est visible »*. Ce qui est CONSTANT se calibre sur toute la session (l'inclinaison : ⚑ `marking_pitch` ;
  une part de l'erreur de pose) ; ce qui change en minutes (l'erreur GNSS) ne se corrige qu'au voisinage
  d'un repère, ou par le recalage par la voie (80 % des fixes corrigés, latéral seulement). Les 7 passages
  au niveau, écart le long de la marche : vers le nord +4,4 / +2,4 / +1,15 m, vers le sud −0,2 / −1,2 /
  +1,55 / −0,53 m — une part commune ≈ +1,3 m et une part selon le sens ≈ ±1,4 m, constantes candidates à
  une correction de TOUTE la session ; reste ≈ 1-1,4 m d'un passage à l'autre. ⚠ `decompose_passes` range
  la médiane en « biais caméra » et ne l'applique pas — pertinent pour la caméra avant (biais de distance),
  à réexaminer pour des mesures au niveau, où ce biais s'annule (sauf le lacet des latérales). Un seul
  carrefour (Roumanille-Poincaré) : une part « selon le sens » peut aussi être le géoréférencement LOCAL de
  la carte — l'étendre à la session est une hypothèse à éprouver sur d'autres carrefours.
· *SAM3 nomme les bandes au hasard d'une image à l'autre* (droite, images 6270-6312 : toutes « dents de
  requin » à 6270, toutes « passage piéton » à 6276, mêlées à 6288) ; la mesure de l'inclinaison ne prend que
  « passage piéton ». Décision de Fabien : REFAIRE la segmentation SAM3 sur TOUTES les images, là seulement où
  un passage de l'orthophoto est en vue, avant de changer la règle (sinon une segmentation fausse
  s'introduirait dans l'auto-calibration). La passe lit la cadence au profil AU LANCEMENT (`tasks.py:3810`),
  la RANGE au résumé de chaque caméra (`fps`, `stride`, `tasks.py:4010`) et `sam3_fps` est un champ surveillé
  (`pass_tracking.py:97`) — ✅ depuis `6c420d26a` (constat corrigé le 2026-12-26 : ces lignes disaient ⏳).
  ✅ Fait le 2026-12-24 par la REPRISE PAR LIGNE (`d9f48a244`, détail au CHANGELOG) : la ligne « passage
  piéton » reprise à toutes les images de ses zones « détectée » et « carte », jouée sur `4da52df3` ; puis
  le 2026-12-25 les marquages d'une passe plus ancienne retirés de l'avant (CHANGELOG). L'aval (contrôle,
  correction, tracking…) n'a PAS été recalculé depuis : il lit encore la segmentation d'avant (étape 3).
· *Les latérales* : pour elles, l'inclinaison se lit dans l'ESPACEMENT des bandes (elles se succèdent en
  s'éloignant), pas dans leur longueur — compter les bandes vues et leur pas, confronté à l'orthophoto
  (proposition de Fabien) ; et pour un passage sur une rue transversale, la longueur redevient la bonne
  mesure, dans l'axe de la CAMÉRA (le code suppose aujourd'hui un passage en travers de la route de la
  navette). Puis confrontation avec l'écartement des garés : deux mesures indépendantes par caméra.
  **Mesuré le 2026-12-25 sur `4da52df3`, en lecture seule (sondes hors dépôt, après la reprise SAM3)** :
  - l'orthophoto n'y porte que DEUX passages distincts : le « long » (11,5 × 4,3 m, en travers de la route de
    la navette, pas des bandes ≈ 1,30 m, autocorrélation 0,38) et le « court » (6,7 × 5,0 m, bandes le long de
    son axe de 5,0 m, pas ≈ 1,08 m, autocorrélation 0,65) ; résolution 0,22 m/px.
  - ESPACEMENT — **pas servable** : la gauche ne voit jamais trois bandes distinctes (une même bande portait
    deux libellés SAM3 : doublons fusionnés à 0,3 m près) ; la droite (271 images, 7 fenêtres, toutes sur le
    passage long) donne deux lectures contradictoires — espacement médian contre le pas de l'ortho ≈ 12,5-13°,
    rapport sans échelle dernier/premier écart ≈ 20,5° (il ne bouge que de ≈ 2 %/°, sensible au biais des
    masques lointains ; le pas de l'ortho n'est connu qu'à ≈ ±1° près, pas de 0,11 m).
  - LONGUEUR le long des bandes de SON passage (définition généralisée : largeur de référence prise sur l'axe
    court du passage de l'ortho, pas sur l'axe de la navette ; toute étiquette, l'ortho juge la bande) :
    gauche **15,07° [14,78 ; 15,43]** (1 384 bandes, 8 passages ; « crossing » seul 15,22°) contre 20° à la
    calibration et 18° proposés par les garés ; droite : 10 bandes, non mesurable ; avant 11,07° [10,67 ;
    11,35] contre 11,74° [11,06 ; 12,1] à la mesure actuelle rejouée ; arrière 15,89° [15,5 ; 16,07] contre
    16,71° [16,5 ; 17,08].
  - DÉFAUT de la mesure actuelle (`crossing_width_for_band`) : sa largeur de référence est l'étendue du
    passage dans l'axe de la NAVETTE, qui dépend de son cap (passage court : 4,845 m vue de l'avant, 4,66 m de
    l'arrière, 5,023 m le long de ses bandes ; bandes à 12,8° et 9,7° de l'axe) — ≈ 7 % d'écart, ≈ 1° de
    tangage, plus que l'intervalle rééchantillonné : à compter comme incertitude de type B.
  - ⏳ Décision de Fabien du 2026-12-26 : la mesure généralisée passera par une BASCULE (éteinte = mesure
    actuelle à l'identique), A/B à entrées figées ; questions ouvertes au message du jour (largeur de
    référence, part de type B, caméra droite, référence physique du montage).
· *Fausses détections* : rien n'a changé dans la détection (stockage à 10 %, `tasks.py:1052` ; filtre des
  reflets inchangé depuis octobre). Le curseur d'affichage part de 0 (`base.html:147`) et le seuil du profil
  (25 %) n'est appliqué qu'à l'export CSV (`wama_lab/cam_analyzer/views.py:1839`) : 23 à 28 % des boîtes sont sous 25 %. Les reflets
  qui clignotent (un reflet intérieur revient au même endroit, de même forme) échappent au filtre, qui exige
  10 s d'immobilité continue — ⏳ proposition : récurrence d'une même boîte d'image sur toute la session.
🔄 *(relevé du 2026-12-26 : SAM3 refait et latérales mesurées (gauche mesurable, droite non) ; restent
les bascules à cocher et la chaîne à relancer.)* Ordre convenu le 2026-12-24 : SAM3 sur toutes les
images utiles → mesure des latérales → cocher les deux
bascules et relancer la chaîne (photo avant/après). ✅ `stable_ground_calib` cochée sur `4da52df3` le 2026-12-26
(accord de Fabien), calibration d'origine remise, six passes relancées : chiffres au CHANGELOG du jour.
⏳ `decision:cam-deux-bascules-de-calibration` Fabien : cocher aussi `marking_pitch` sur `4da52df3`.

✅ **Tranché le 2026-12-28 (Fabien : « construis la bascule et coche-la sur 4da52df3 ») — ⚑
`stable_learned_measures`** (défaut OFF) : les deux mesures que chaque tracking garde pour le suivant
(inclinaison par l'écartement des garés `offset_pitch`, courbes de distance `range_bias`) servent et restent
tant que la calibration sous laquelle elles ont été apprises est en service. Chaque mesure porte son
ORIGINE (`config['learned_basis'][mesure]` : par caméra, tangage et hauteur de `ground_calib`, géométrie en
service — `homography_estimator.learned_measures_basis`) ; si l'origine ne correspond plus, elle n'est ni
servie ni gardée : ce calcul la réapprend, l'ancienne reste au résumé (`learned_measures.previous`). La mesure
du calcul du jour est toujours faite et dite, comme contrôle. Ce qui l'avait motivée : le 26/12, rejeux sans
écrire, elles ne se posaient pas (droite 19 → 20 → 19,25°, arrière 15,75 → 16,5°) et un tracking relancé sans
rien changer déplaçait garés (615 → 658) et mobiles hors chaussée (8,9 → 12,7 % à 15-25 m).
⚠ Garder n'est pas CHOISIR la meilleure valeur : c'est rendre deux calculs comparables. Et ce qui est gardé sur
`4da52df3` est lui-même un mélange : courbes apprises à 16,25° (arrière) et 13,05° (avant), appliquées avec des
inclinaisons de 15,75° et 13,55° — ce que ⚑ `range_curve_same_pitch` (éteinte) corrige.
↳ *(relevé du 2026-12-26 : il part du seuil du profil depuis le 26/12 (`65ee29642`).)*

**Le point sur les 68 bascules, et comment chercher la meilleure combinaison (2026-12-28)**

> Question de Fabien : *« J'ai l'impression que […] l'on mélange des calibrations et mesures plus ou moins
> périmées à de nouvelles et que ce mélange introduit des défauts. […] comment trouver la meilleure
> combinaison possible sur l'ensemble des bascules, sachant que certaines demandent des recalculs et
> redétections ? […] isoler les améliorations sûres de celles qui seraient à rejouer. »* Relevé sur
> `4da52df3` ; les chiffres viennent du CHANGELOG et de ce document, rien n'a été recalculé pour ce point.

**1. Le mélange est réel — ce que lit la chaîne aujourd'hui, et de quand cela date**

| entrée | jouée le | ce qui a changé depuis | effet |
|---|---|---|---|
| « Cap visuel » (`visual_yaw`) | 30/09 | focale de l'avant mesurée à nouveau le 07/10 (247,1 → 256,0 px) | **mesuré le 28/12** : la rotation vue vaut 1,049 fois celle du GPS [1,004 ; 1,072], 35 virages ; refaite avec la focale en service : ≈ 1,01 |
| « Champ des caméras » (`camera_intrinsics`) | 07/10 | les fixes GPS répétés ne sont écartés que depuis le 13/10 | non mesuré |
| « Recalage ortho » (`ortho_recalage`) | 01/10 | SAM3 refait le 24/12 | périmée au panneau ; effet non mesuré |
| « Contrôle des caméras », « Correction ortho » | 23/12 | SAM3 refait le 24/12 | périmées au panneau ; inclinaisons rejouées : avant 12,28 → 11,74°, arrière 16,8 → 16,71° |
| « Segments temporels » | 28/09 | ⚑ `split_reused_track_ids` (26/12) | non rejoués |
| courbes de distance | tracking du 24/12 | appliquées sous d'autres inclinaisons que celles où elles ont été apprises | arrière jusqu'à 36 % trop loin (mesuré le 20/12) ; corrigé par ⚑ `range_curve_same_pitch`, éteinte |

⚠ **Le panneau ne dit qu'une partie de cet âge** : « Cap visuel » s'affiche à jour. La péremption suit les
dépendances déclarées, les réglages surveillés et les bascules photographiées au lancement ; une ligne
d'avant le 13/10 n'a pas de photo, un amont recalculé APRÈS elle ne la périme pas, et aucune ne dit sous
quel code elle a tourné. ⏳ `decision:cam-peremption-amont-plus-recent` Fabien : marquer périmée une passe dont
un amont déclaré a été recalculé après elle (sur `4da52df3` : « Cap visuel »).

**2. Aucune bascule ne demande de redétecter les véhicules** (registre `features.FEATURES`, champ
`processes`) : 9 d'affichage pur, 2 lues par la passe SAM3, le reste par des passes de calcul. Les bascules de
géométrie et de pose touchent aussi « Recalage ortho » (GPU). Seule réserve : ⚑ `sam3_homography`, dont les
distances d'analyse ne suivraient qu'une nouvelle détection — profil à géométrie activée uniquement.

**3. Le tri** (68 = 9 + 11 + 2 + 26 + 3 + 6 + 11)

| groupe | bascules | pourquoi |
|---|---|---|
| **Affichage seul (9)** — hors du problème | `heading_ratio`, `server_heading`, `anchor_heading`, `weak_large_boxes` (éteinte), `track_speed_unified` (éteinte), `display_ema`, `sam3_interp`, `map_buildings`, `map_road_zones` | ne changent aucun résultat calculé |
| **Acquis (11)** — à garder, inutile de les rejouer en premier | `measured_camera_fov`, `lane_map_recalage`, `gps_bias_kalman`, `split_reused_track_ids`, `stitch_one_to_one`, `same_camera_exclusion`, `class_family_gate`, `ghost_on_smoothed`, `ghost_hermite`, `parked_twin_merge`, `sam3_shared_encoding` | effet isolé, grand, jugé par un repère extérieur (IGN, validation croisée) ou par le défaut lui-même compté avant et après |
| **Socle (2)** — condition de toute comparaison | `stable_ground_calib`, `stable_learned_measures` | n'améliorent pas : empêchent un calcul de se régler sur le précédent |
| **Allumées, gain à confirmer (26)** | pose : `shuttle_filter`, `imu_command`, `visual_heading`, `ortho_correction`, `abeam_anchors` · caméras : `measured_camera_yaw`, `lens_distortion`, `measured_lens_distortion`, `auto_ground_calib`, `depth_estimation`, `offset_pitch_calib`, `range_correction`, `vehicle_center_placement`, `cut_box_inner_edge`, `marking_axis_snap` · suivi : `chain_lock_priority`, `birth_same_camera_guard`, `trajectory_twin_merge`, `duplicate_chain_merge`, `stitch_bidirectional` · garés : `parked_off_road`, `parked_motion_guard`, `parked_speed_floor`, `parked_intersection_median`, `parked_long_exposure` · `prediction_kalman` | mesurées, mais avant un changement en amont, ou par la grandeur qu'elles servent à annuler, ou avec une contrepartie |
| **Éteintes, gain mesuré (3)** | `range_curve_same_pitch`, `far_object_height`, `heading_row_spacing` | candidates : voir 5 |
| **Éteintes, sans gain établi (6)** | `object_dimensions`, `parked_motion_vs_shuttle`, `abeam_front_fallback`, `marking_pitch`, `prediction_ground`, `prediction_offset_pitch` | à laisser éteintes tant qu'un repère indépendant ne dit pas autre chose |
| **Allumées, effet jamais isolé (11)** | `fov_dist_correction`, `mount_lever_arm`, `antenna_lever`, `gps_latency`, `artifact_filter`, `sam3_homography`, `sam3_label_arbitration`, `world_markings`, `learned_branches`, `heading_cluster`, `prediction_causal_smoothing` | justifiées par un raisonnement ou un constat, aucun avant/après chiffré |

Contreparties écrites, à regarder d'abord : `measured_lens_distortion` (doublons 26 → 36, étalement des garés
1,00 → 1,16 m), `lens_distortion` (relais ratés 42 → 54), `offset_pitch_calib` (doublons 21 → 34, l'arrière
dérive), `range_correction` (doublons 21 → 35, garés 698 → 661), `visual_heading` (cap médian 4,8 → 5,2°, mais
pires cas 23,0 → 19,5°), `far_object_height` (caméra droite 48 → 60 % hors chaussée à 25-40 m).

**4. Les bascules qui se tiennent — les seules à essayer ensemble**
(a) *distance* : `offset_pitch_calib` × `range_correction` × `range_curve_same_pitch` × `far_object_height`. Les gains
des deux dernières à l'arrière (25-40 m : 17,9 → 6,3-10 % et 18,3 → 7,8 %) se recouvrent probablement et ne
s'additionnent pas : jamais mesurées ensemble. (b) *latérales* : `measured_camera_yaw` × `lens_distortion` ×
`measured_lens_distortion` × `cut_box_inner_edge` × `offset_pitch_calib` (la distorsion mesurée rendait
l'inclinaison corrigée presque inutile : gauche +3,5 → +0,25°). (c) *inclinaison* : `marking_pitch` exige
`stable_ground_calib` et passe avant `offset_pitch_calib`. (d) *garés* : les cinq `parked_*` allumées, `parked_twin_merge`.
(e) *doublons* : `trajectory_twin_merge`, `duplicate_chain_merge`, `stitch_*`, `chain_lock_priority`, `birth_same_camera_guard`.

**5. La méthode proposée — pas toutes les combinaisons (68 interrupteurs : hors de portée)**
1. *Mettre l'amont à neuf, dans l'ordre, une fois* : Champ des caméras → Cap visuel → plan de sol → Recalage voie +
   carte → Recalage ortho → Contrôle → Correction ortho, photo avant/après à chaque étape (ordre corrigé le 29/12, voir 6). Tant qu'il est mêlé, on
   choisirait les bascules qui compensent ses défauts. ⚠ Si « Champ des caméras » rend une autre géométrie, le
   tracking suivant recalibre le sol et réapprend les deux mesures (voulu : c'est la règle du socle).
2. *Figer* (le socle ci-dessus) et poser une RÉFÉRENCE : l'état du jour. Bruit nul prouvé à entrées égales.
3. *Retirer ou ajouter UNE bascule à la fois*, en rejeu sans écrire : une trentaine ne touchent que le tracking,
   4 à 11 min chacune, trois en parallèle — une nuit suffit.
4. *Croiser seulement à l'intérieur des groupes de 4* : 16 essais au plus pour cinq bascules (plan
   fractionnaire), au lieu de 32.
5. *Juger sur un tableau fixe, écrit d'avance*, fait de mesures qu'aucune bascule essayée ne sert à annuler :
   passages piétons de l'orthophoto (#8, sauf pour `marking_pitch`), mobiles hors chaussée (#7, #9), continuité
   (#3 avec les allers-retours), accord entre caméras (#5). L'étalement des garés (#1), le résiduel de distance (#4) et
   l'écartement (#6) se lisent, mais ne décident pas : ils sont ce que ces corrections règlent.
6. *Choisir sur une moitié de la session, confirmer sur l'autre*, puis sur une autre session, avec un
   intervalle (rééchantillonnage par intersection). Règle : on garde ce qui gagne au-delà de l'intervalle sans
   rien dégrader au-delà ; à égalité, éteint.
⚠ Limite : sans position vraie de véhicules, on trouve la combinaison la plus COHÉRENTE avec l'IGN, pas la plus
juste. Quelques véhicules relevés sur le terrain (question Navya) vaudraient plus que toute autre mesure.
✅ Lancé le 2026-12-29 sur une COPIE (décision de Fabien : *« ne surtout rien casser sur la session actuelle »*) — voir 6.

**6. La campagne du 2026-12-29 — amont refait sur une copie, puis 51 essais**

`4da52df3` n'a pas été écrite (empreinte complète identique après la campagne). Copie de travail : `bb74ef6f`.
Outil : `manage.py cam_flag_campaign` (`utils/flag_campaign.py`) : le tracking rejoué en mémoire, connexion en
lecture seule, jugé sur huit mesures fixes par tranches de 2 minutes, intervalle à 95 % apparié
(`wama_data/functions/uncertainty`, `paired_block_change`), « confirmé » = le même verdict sur chaque moitié de la session.

*L'ordre des calculs, deux défauts corrigés.* « ▶ Calculs » jouait le recalage sur la voie AVANT la mesure de la
focale et de la rotation vue ; et la trace filtrée de la navette n'était refaite qu'au tracking, donc le plan de
sol, le recalage et le contrôle lisaient celle d'avant. L'ordre est maintenant : focale → rotation vue (et trace
filtrée aussitôt) → plan de sol → recalage voie → contrôle → correction ortho → tracking. Gardé par
`tests_pass_registry` et `tests_pass_lines`.

*L'amont refait, originale → copie* (focale et contours SAM3 gardés ; plan de sol d'origine remis) :

| mesure | originale | copie | intervalle de l'écart | |
|---|---|---|---|---|
| mobiles à plus de 3 m de la chaussée, placés par chaque caméra | 27,6 % | 24,6 % | −4,7 à −1,5 | mieux, confirmé |
| écart entre deux caméras sur le même objet | 3,12 m | 2,65 m | −0,72 à −0,21 | mieux, confirmé |
| relais ratés | 1,49 % | 1,07 % | −0,72 à −0,12 | mieux, non confirmé |
| passages piétons contre l'orthophoto | 1,52 m | 1,46 m | −0,11 à −0,01 | mieux, non confirmé |
| objets en double | 0,44 % | 0,63 % | +0,01 à +0,39 | moins bien, non confirmé |
| mobiles à plus de 3 m de la chaussée, affichés | 10,4 % | 11,5 % | −0,10 à +2,45 | pas d'écart établi |
| objets coupés · identités mêlées | 3,48 · 3,37 % | 3,54 · 3,63 % | contiennent 0 | pas d'écart établi |

⚠ La copie a 5,8 % de positions mobiles en moins (garés 615 → 657) : les deux ne jugent pas tout à fait la même
population.

*Le plan de sol ré-estimé dégrade.* Témoin sans aucune bascule changée, seul le plan recalculé (gauche 20 → 15,5°) :
mobiles hors chaussée par caméra 24,6 → 35,0 % (confirmé), accord entre caméras 2,65 → 3,34 m ; en face, passages
piétons 1,46 → 1,38 m et objets coupés 3,54 → 3,08 % (confirmés). Le plan d'origine est donc gardé.
✅ Décidé et livré le 2026-12-30 (Fabien) : « Calculs profondeur » ré-estimait ce plan à CHAQUE lancement, même
⚑ `stable_ground_calib` cochée ; elle le garde désormais (`homography_estimator.kept_ground_calib`, même règle que le
tracking), et mesure toujours le plan des cartes (`depth_planes`) sans remplacer celui en service. Elle le refait s'il
manque, si la géométrie d'une caméra a changé, ou si la source voulue a changé. Pour le refaire exprès : décocher,
relancer la passe, recocher. ⚠ Vaut une fois les workers relancés sur ce code.

*Les 44 bascules inversées une à une, puis 7 croisements : aucun essai n'a de gain confirmé sans une perte confirmée
en face* (`parked_motion_guard` mis à part, plus bas). La combinaison cochée reste la meilleure trouvée.
- **Confirmées utiles** (l'éteindre dégrade, sur les deux moitiés) : `lane_map_recalage` (hors chaussée 11,5 → 23,3 %),
  `mount_lever_arm` (passages piétons 1,46 → 2,38 m), `gps_latency` (→ 1,72 m), `cut_box_inner_edge` (→ 1,52 m),
  `birth_same_camera_guard`, `chain_lock_priority`, `fov_dist_correction`, `vehicle_center_placement`,
  `depth_estimation`, `range_correction`, et la géométrie mesurée (`measured_camera_fov` contre le témoin : 12,1 →
  23,0 % ; `measured_camera_yaw` : → 14,6 %). `stitch_one_to_one` et `same_camera_exclusion` échangent des coupures
  contre environ deux fois plus d'identités mêlées et des milliers d'allers-retours : à garder.
- **Un vrai compromis** : `far_object_height` avec `range_curve_same_pitch` (ou sans `offset_pitch_calib`, même effet) :
  mobiles affichés hors chaussée 11,5 → 7,9 % (confirmé), mais accord entre caméras 2,65 → 3,01 m (confirmé). Ces
  bascules se recouvrent bien : aucune ne s'ajoute à l'autre.
- **À égalité** : `measured_lens_distortion` et `offset_pitch_calib` éteintes ENSEMBLE valent les deux allumées, alors
  que chacune éteinte seule dégrade. Compatible avec deux corrections qui se compensent ; non prouvé.
- **Le tableau ne les voit pas** : les bascules des garés (`parked_*` : de 115 à 1305 garés sans qu'un verdict change,
  sauf `parked_motion_guard`, qui « gagne » en retirant 33 % des positions) ; et huit essais rendent des mesures
  identiques au chiffre près : `auto_ground_calib`, `ghost_hermite`, `ghost_on_smoothed`, `heading_cluster`,
  `heading_row_spacing`, `lens_distortion`, `object_dimensions`, `sam3_homography`. « Égal » n'y veut pas dire « inutile ».

⚠ **Limites.** (1) Deux règles de lecture ont été ajoutées APRÈS les premiers résultats : un écart de moins de 3 %, et
une part qui baisse sans qu'un défaut disparaisse, ne comptent pas. Sans elles, huit verdicts changent, dont six
essais annoncés « gain » : éteindre `artifact_filter`, `ortho_correction`, `parked_long_exposure`, `parked_off_road`,
`parked_twin_merge` ou `stitch_bidirectional` — des écarts de 0,14 point au plus sur les parts, 1 cm sur les passages
piétons, et 0,11 m, non confirmé, sur l'accord entre caméras. (2) 51 essais × 8 mesures : des écarts non confirmés sont
attendus par le seul hasard ; ne lire que les confirmés. (3) Une bascule lue aussi en amont n'est essayée que dans le
tracking (« amont non rejoué »). (4) Une seule session.

*Relecture à neuf du 2026-12-30 — ce qu'elle a changé.*
- **Le témoin réappris.** Les 31 essais de géométrie, de pose et de placement réapprennent l'inclinaison par
  l'écartement et les courbes de distance ; la base gardait les siennes. L'écart pouvait donc venir du réapprentissage
  et non de la bascule. Témoin joué (aucune bascule changée, mesures réapprises) : identique à la base sur les huit
  mesures. Les 31 verdicts tiennent. L'outil joue désormais ce témoin lui-même (`relearn=1`) et juge contre lui.
- **Règles corrigées** : une part qui MONTE à défauts égaux compte (de bonnes positions perdues) ; une mesure sans
  intervalle s'affiche « non mesuré », plus « égal » ; la signature des entrées couvre l'horloge GPS, les traces, le
  profil et les images. Les 51 décisions sont inchangées ; sept essais ont un détail qui bouge (`vehicle_center_placement`
  éteinte n'est plus dite « mieux » sur les mobiles affichés). ⚠ La signature ne couvre pas le CODE : après une
  modification du tracker, rejouer dans un autre dossier.
- **Contradictions levées** : à égalité, l'outil dit « reste comme elle est » — le point 5.6 (« éteint ») est une règle de
  choix, à appliquer à la main ; les passages piétons ne jugent pas `marking_pitch`, `lane_map_recalage` ni
  `ortho_correction`, qui s'en servent ou s'y rapportent ; « Recalage ortho » (carte graphique) se joue AVANT le recalage sur
  la voie, pas après comme l'écrit 5.1.
- ⏳ Restes, non corrigés : `visual_heading` et `imu_command` ne périment que le tracking alors que la trace filtrée, lue
  aussi par le recalage sur la voie, la profondeur et le contrôle, en dépend (`features.py`, exemption dans
  `tests_feature_scopes`) — le corriger marquerait des passes périmées sur les sessions existantes ; les segments
  temporels (`tasks._detect_intersection_insertion`) comparent des fenêtres en temps GPS à des images en temps vidéo,
  et `delta_t_s` porte le signe inverse de sa définition (`models.py`) : dits au rapport, sans effet sur les tableaux par
  véhicule.

**Les leviers sans bascule, par ordre d'intérêt (2026-12-30, question de Fabien)** — les quatre leviers de CALCUL (2 à 5) ont été
essayés le soir même, en mémoire, sur la copie `bb74ef6f` : tracking complet rejoué, rien d'écrit, juges de `cam_flag_campaign`.
Un seul semblait gagner, le relief ; le code livré le 2026-12-31 n'a pas confirmé ce gain (point 2). Scripts et résultats : `/home/fmoreau/cam_campaign/` (`relief_trial.py`, `color_trial.py`, `cmp.py`).
1. **Des positions vraies** : quelques véhicules garés relevés sur le terrain, et l'antenne et les caméras mesurées sur la
   navette. Ce n'est pas une correction, c'est ce qui permettrait de dire laquelle est juste (`far_object_height` : deux
   juges se contredisent).
2. **Le relief du sol** (plan « La pente du SOL », ci-dessous) : tout est placé sur un sol plat ; un sol 20 cm plus haut à 20 m
   déplace l'objet d'environ 1,7 m. 🔄 *Livré en bascule, SANS gain établi.* Terrain LiDAR HD de l'IGN (0,5 m),
   rayon ↔ terrain au lieu de rayon ↔ plan, tangage et dévers de la navette tirés du terrain sous elle ; déplacement médian
   0,2 m à moins de 10 m, 0,7 m entre 10 et 20 m, 1,8 m entre 20 et 30 m.
   · **Ce que rend le code LIVRÉ** (2026-12-31, rejoué en mémoire sur la copie ; ce sont ces chiffres qui comptent) :
     tout réappris sur le terrain, contre le même réapprentissage à plat, même référence : hors chaussée 11,45 → 10,74 %
     [−1,69 ; +0,25], objets doublés 0,65 → 0,43 %, accord entre caméras 2,64 → 2,95 m, identités mêlées 3,67 → 3,83 % : AUCUN
     écart ne sort de la marge, et 6 % de positions en moins (124 000 contre 132 000). Corrections apprises figées : hors
     chaussée 11,50 → 10,12 %, même sens sur les deux moitiés (non confirmé au critère strict), pistes coupées 3,54 → 3,71 %,
     garés 657 → 616, étalement d'un garé 1,15 → 1,21 m. Rendre les points que le terrain ramène en deçà de 40 m est, lui,
     confirmé utile : relais ratés 1,14 → 0,98 %.
   · *L'essai du 30/12* (script, pas ce code ; l'écart entre les deux n'est pas expliqué) — *pour* : véhicules hors chaussée 11,50 → 9,62 %, confirmé sur les deux moitiés, aucune des sept autres mesures dégradée.
     Courbes de distance réapprises, inclinaisons fixes, contre le même réapprentissage sans terrain : 11,66 → 9,92 %, même sens
     sur les deux moitiés (non « confirmé » au critère strict). Témoins négatifs : terrain INVERSÉ 12,79 % et rayons hors
     chaussée 24,6 → 29,0 %, terrain DÉCALÉ de 60 mailles 11,98 % et 27,9 % — c'est bien le relief du lieu qui agit. À l'avant,
     l'étalement des distances des garés baisse de 15 à 20 % entre 10 et 30 m (terrain inversé : il monte). Arrière : rien.
   · *Contre* : l'étalement des positions d'un même garé monte, 1,15 → 1,29 m (1,05 → 1,10 m courbes réapprises), et 657 → 629
     garés reconnus. Une seule session, pas de position vraie.
   · *Ce que le relief n'explique PAS* : le défaut au loin. À 30-40 m, la projection sol voit toujours les garés à 0,68 fois
     leur distance (0,69 à plat).
   · ✅ *Livré le 2026-12-31, ⚑ `ground_relief` (éteinte par défaut)* : passe « Relief du sol » (`utils/ground_relief.py`, grille
     rangée avec la session, lancée par son ▶ seul), brique pure `wama_data/functions/geo/terrain.py`, même correction aux cinq
     lieux qui placent un objet au sol ; `tests_tracking_levers.GroundReliefTest` relève tout autre appel resté à plat : les
     marquages (donc l'écart aux passages piétons et ⚑ `marking_pitch`), les lignes de voie, les distances écrites à l'analyse
     (profil `geometry_enabled`), et la recherche homographique de l'inclinaison. Celle-ci sert telle quelle à la caméra de
     référence ; les autres sont ensuite réglées sur le terrain (⚑ `offset_pitch_calib`). Refaite sur le terrain, elle bougerait
     de 0° à l'avant et à l'arrière, de −1,5° à gauche et de +2° à droite (13 et 14 garés) : la référence, l'avant, n'y perd
     rien. Un point que le sol plat mettait entre 40 et 80 m est rendu si le terrain le ramène en deçà ; un point sans altitude
     reste à plat, et la console le compte. La Géoplateforme est déclarée dans
     `external_sources`. Reste hors du registre : l'adresse des tuiles dans `index.js` et Overpass (`osm_vector.py`).
   · *Réapprendre l'inclinaison sur le terrain* demande la caméra de référence stable, juste en dessous : avec la gauche pour
     référence, rayons hors chaussée 24,6 → 32,0 % (dégradation confirmée, essai du 30/12).
   · 🔚 *Reste éteinte* : à rejuger sur un second enregistrement, dans une rue en pente, ou contre des positions vraies.

**La caméra de RÉFÉRENCE des inclinaisons (2026-12-31, Fabien : « on ne laisse pas de cause d'erreur dans la chaîne »)** —
⚑ `offset_pitch_calib` règle toutes les caméras sur une seule, élue par `agreeing_camera` : le plus petit écart entre ses deux
distances (projection au sol, hauteur de boîte).
· *Le défaut* : cet écart départage mal les caméras. Garés retirés au sort, 95 % des tirages : avant 0,07-0,13, gauche 0,05-0,14,
  droite 0,09-0,16, arrière 0,14-0,23. Sur la copie, la gauche est élue dans 62 % des tirages, l'avant dans 32 %, la droite dans
  6 %. Le premier tracking tire donc sa référence presque au hasard ; ensuite l'exclusion des caméras déjà réglées VERROUILLE ce
  tirage. `4da52df3` est réglée sur la gauche, sa copie `bb74ef6f` sur l'avant : même vidéo, 3,5° d'écart sur la droite.
· *Ce que coûte un mauvais tirage* (référence imposée, tout réappris, copie) — rayons hors chaussée : avant 24,6 %, gauche 32,7 %,
  droite 33,6 % ; relais ratés 1,07 / 1,41 / 1,41 %.
· ✅ *La règle*, ⚑ `steady_reference_camera` (éteinte par défaut ; `placement_metrics.reference_camera`,
  `multicam_tracker.steady_reference_camera`) : une caméra élue dans moins de 5 % des tirages est écartée ; entre les autres, la
  référence est celle qui voit le plus de garés dans sa tranche de distance la moins fournie (avant 253 à 267, gauche 79 à 83,
  droite 20 à 27). Jugée sous des inclinaisons qui ne doivent rien à une autre caméra (les garés jugés, eux, viennent du calcul
  en cours) : l'avant, aux quatre calculs mesurés (deux sessions, deux passages). Chaque réglage garde la règle qui a choisi sa
  référence (`homography_estimator.reference_rule`) : cocher ou décocher la bascule le fait réapprendre, avec les courbes de
  distance apprises sous lui, et aucun calcul ne le sert plus (dimensions, contrôle des caméras et TTC compris). Comme pour tout
  réglage neuf, le second tracking applique l'inclinaison avec une courbe de distance apprise sous la précédente :
  ⚑ `range_curve_same_pitch` les accorde. Les garés de la référence sont re-projetés sous SON inclinaison, comme ceux des autres : pris
  tels que le suivi les a placés, ils transmettaient sa courbe de portée ou un ancien réglage. Une caméra ne concourt qu'avec 20 garés dans chacune
  des deux tranches ; si aucune n'y arrive, rien n'est réglé, et la console le dit. ⚠ *Limite* : une caméra bien vue dont la
  chance tombe près de 5 % peut encore être retenue ou écartée selon les garés du calcul.
· *Avant/après, en mémoire* : copie (déjà sur l'avant), aucun écart hors de la marge ; `4da52df3`, contre le même
  réapprentissage sans la bascule : rayons hors chaussée 32,3 → 23,6 % et écart aux passages piétons 1,51 → 1,43 m, confirmés sur
  les deux moitiés ; hors chaussée 12,3 → 10,7 %. *Contre* : identités mêlées 3,44 → 3,84 %, pistes coupées 3,47 → 3,67 % ; et
  17 % de positions jugées en moins (159 000 → 132 000) : les parts ne portent pas exactement sur les mêmes véhicules.
· ⏳ *Ce qui bouge encore* : référence fixe, l'inclinaison de la DROITE varie de 15,5 à 18,5° d'un passage à l'autre (20 à 27
  garés seulement entre 10 et 15 m), les autres de moins de 1°. ⚑ `stable_learned_measures` la fige, elle ne la rend pas juste.
· ⏳ L'inclinaison de l'avant lui-même vient de la calibration (13,05°) ; la longueur des passages piétons dit 11,7° [11,1 ; 12,1]
  et la hauteur de boîte va dans le même sens (6 à 13 % trop près). À juger avec ⚑ `marking_pitch`, maintenant que la référence
  ne bouge plus.

3. **L'apparence** pour l'identité. ❌ *La COULEUR comme veto sur un lien : essayée le 2026-12-30 sur la copie
   `bb74ef6f`, non retenue.* Couleur médiane du contour (Lab, trois quartiles), sans carte graphique, 1 image sur 4. Un lien
   du tracking 360° dont les deux bouts ont des couleurs incompatibles est refusé, seuil laissant passer 95 % des vraies paires :
   · identités mêlées 3,63 → 3,54 %, écart trop petit pour compter ; relais ratés 1,07 → 1,33 %, dégradation CONFIRMÉE sur
     les deux moitiés. Seuil à 99 % : 3,60 % et 1,18 %, même sens. Refus au hasard en plus grand nombre : relais ratés 1,76 % ;
   · la couleur voit pourtant de vraies erreurs (60 liens jugés à l'œil, à l'aveugle : 17 vraies erreurs sur 36 liens qu'elle
     refuse, 5 sur 24 qu'elle accepte), mais refuser un lien ne redonne pas le bon : l'objet repart sous un identifiant neuf ;
   · son pouvoir de tri (0,5 = hasard, 1 = parfait) : 0,79 à 0,91 à 0,3 s dans une même caméra, 0,71 entre début et fin de
     piste, 0,58 d'une caméra à l'autre. Elle ne peut donc pas servir au passage de relais entre caméras.
   ✅ *Essayée en CONFIRMATION le 2026-12-31* (demande de Fabien), dans une même caméra, seuils pris sur de vraies paires :
   · en départage (le candidat le plus proche est contredit par la couleur, un autre lui ressemble) : 7 cas sur 19 615 débuts de
     piste. Sans effet ;
   · en confirmation (un début de piste un peu hors de la porte rejoint l'objet dont il a la couleur) : 87 liens de plus, relais
     ratés 1,07 → 1,00 %, objets doublés 0,63 → 0,60 %, identités mêlées 3,63 → 3,62 %. Couleur tirée au hasard : 155 liens,
     mais identités mêlées 3,73 %. Bon sens, gain dans la marge : pas de bascule ;
   · en signalement d'un lien douteux : 12 % des liens signalés, 47 % de vraies erreurs parmi eux contre 21 % ailleurs (60 liens
     jugés à l'œil). Contre une vérité indépendante (`switchbacks`), 26 % contre 20 % : trop faible pour marquer un objet.
   Ce qui la borne : 1 début de piste sur 17 seulement a une vue antérieure comparable dans la même caméra, sur des images de
   384 × 248 px. Le tracker du modèle ne compare PAS l'apparence (`with_reid: False`, §H ①) :
   la couleur n'a donc jamais été « déjà faite ».
   ✅ *La SIGNATURE VISUELLE, essayée le 2026-12-31 (demande de Fabien) — livrée sous ⚑ `visual_track_links`, éteinte.*
   · **Pourquoi pas la simple option du tracker** (ultralytics 8.4.14). Avec nos modèles (`yolo26`, tête de bout en bout),
     `with_reid` + `model: auto` ne lit pas le détecteur : il charge un autre classifieur, téléchargé hors de la route
     (module `trackers/track` d'ultralytics, lignes 48 à 53). L'apparence n'y compte que si les boîtes se recouvrent déjà (module `bot_sort`, lignes 211 à 224), et ne fait que
     rapprocher : elle ne refuse jamais. Or les coupures à réparer sont celles où les boîtes ne se recouvrent plus.
   · **La cause d'une partie des coupures** : `fuse_score` multiplie le recouvrement par la confiance. Une boîte de confiance 0,25
     recouverte à 75 % est refusée alors qu'elle est bien placée ; l'objet change de numéro.
   · **Les réglages du tracker**, rejoués sur 28 passages (375 196 boîtes) : mémoire de 5 ou 10 s, seuil bas, compensation de caméra
     coupée : effet de 3 % au plus ; `match_thresh` 0,9 : 16 % de pistes en moins, mais environ 30 % des raccords ajoutés sont faux
     à l'œil ; seuils de création à 0,4 : 8 à 14 % de boîtes perdues. Aucun retenu.
   · **Quelle signature** — 82 raccords possibles jugés à l'œil sans voir les notes (41 vrais, 41 faux), part de couples bien ordonnés :
     détecteur 0,62 · couleur 0,87 · DINOv3 0,91 · classifieur `yolo11s-cls` 0,92 · couleur + classifieur 0,93 (caméra notée laissée
     de côté). Retenu : couleur + classifieur (au catalogue, sans licence à accepter) ; 90 % des vrais gardés, 15 % des faux acceptés.
   · **Effet sur le 360°** (28 passages, copie `bb74ef6f`, mêmes entrées ; * = confirmé sur les deux moitiés) :

     | essai | relais ratés | hors chaussée | écart entre caméras | identités mêlées |
     |---|---|---|---|---|
     | sans raccord | 1,33 % | 5,51 % | 2,57 m | 5,31 % |
     | jointifs seuls (sans image) | 0,80 % | 5,67 % | 2,63 m | 5,17 % |
     | tous, géométrie seule | 0,28 % * | 6,43 % pire | 3,18 m pire | 5,60 % |
     | **tous, confirmés par l'image (livré)** | **0,39 % *** | 5,90 % | 2,76 m | 5,20 % |
     | les mêmes, si le sol est aussi d'accord | 0,80 % | 5,75 % | 2,58 m | 5,16 % |

   · **Garés et mobiles** : 6 043 observations « mobiles » deviennent « garées », 3 741 font l'inverse. À l'œil (24 morceaux tirés de
     chaque sens), presque tout ce qui devient garé l'est vraiment ; ce qui devient mobile est, le plus souvent, garé aussi. Bilan
     favorable, mais ces erreurs-là existent. ⚠ Le déplacement calculé ne dit PAS si un véhicule roule : de vraies voitures garées
     « bougent » de 20 à 30 m. Ce passage retire 6 % des positions mobiles : au-delà des 5 % tolérés, « Comparer les bascules »
     rendra « population différente » et non « gain ».
   ❌ *La même signature pour REFUSER un passage d'une caméra à l'autre*, essayée le même jour : elle ordonne bien 0,77 des couples (46
   liens jugés à l'œil, dont 18 faux). Au seuil qui refuse 44 % des faux et 11 % des justes : relais ratés 0,39 → 0,54 %, objets doublés
   0,39 → 0,92 %, rien de mieux ailleurs. Refuser un lien ne redonne pas le bon. Pas de bascule.
4. **Les dimensions et la continuité de taille** pour l'identité. ❌ *Mesurées le 2026-12-30, non retenues* (question de
   Fabien). D'une caméra à l'autre, hauteur 0,54, largeur 0,53, longueur 0,51 : elles ne distinguent pas deux véhicules, l'écart
   de mesure entre caméras couvre l'écart entre voitures. Dans une même caméra, la hauteur apparente ne contredit que 1,9 % des
   liens du tracking, moins que les 5 % attendus du seuil : rien à y gagner.
   ⚠ Limite commune à 3 et 4 : « même objet » vient du tracking lui-même, faute d'identités vraies.
5. **Pondérer les mesures par leur incertitude** (§E). ❌ *Essayé, sans effet* : bruit du lissage à 14 % de la portée (étalement
   mesuré sur les garés) au lieu de 1,5 m partout, donc la caméra la plus proche pèse plus. Hors chaussée 11,50 → 11,62 %, dans
   le bruit ; avec le relief, 9,62 → 9,86 %. ⚠ Une seule mesure de la campagne lit les positions lissées, celle-là.
6. **Une seconde session**, pour savoir si les réglages retenus valent ailleurs.

**Les dimensions de la navette et la position de l'antenne (2026-12-23, question de Fabien)** — « on utilise
des dimensions approximatives ; l'antenne est peut-être 50 cm plus vers le centre (courbure, carrosserie) ».
Ce que le code suppose (`prediction_adapter`) : origine au centre arrière, antenne au coin arrière droit
`GPS_ANTENNA = (1,0 ; 0,0)` (surchargeable par session, `config['gps_antenna']`, panneau Calibration),
caméras avant (0 ; 4,5), latérales (±1,0 ; 3,4) (`CAMERA_MOUNT`, `config['camera_mount']`, sans interface),
hauteur 2,4 m estimée (`CAMERA_HEIGHT_M`), navette ≈ 4,75 × 2,11 m. Ce qu'en dit la mesure au niveau du repère :
· *Seule compte la distance LONGITUDINALE antenne → caméra latérale* (3,4 m supposés) ; une erreur δ y entre
  telle quelle, de même signe dans les deux sens de marche (repère de la navette) — elle va dans la PART
  COMMUNE, jamais dans la part liée au sens.
· *La part commune mesurée est +2,0 m [+0,7 ; +3,4]* (moyenne des deux sens, rééchantillonnage des
  passages ; +1,6 m par les médianes), APRÈS la latence GPS déjà compensée (⚑ gps_latency, 0,55 s). Une
  antenne 50 cm plus vers l'avant que supposé la ferait CROÎTRE de 0,5 m (la navette serait dessinée 0,5 m
  plus en arrière encore) ; pour l'expliquer par la géométrie, les latérales devraient être ~5,4 m devant
  l'antenne, plus long que la navette. Elle ressemble plutôt à un reste de latence (~0,8 s à 2,4 m/s) —
  non établi (corrélation à la vitesse −0,26, vitesses trop proches pour trancher).
· *La part liée au sens, ±1,0 m [−0,4 ; +2,3], n'est pas établie* (l'intervalle contient 0) ; l'écart entre
  passages d'un même sens (écart-type 2,7 m) domine tout — c'est l'erreur du GPS, que corrige ⚑ abeam_anchors.
· *L'erreur LATÉRALE de l'antenne (0,5 m vers le centre) change de côté avec le sens* dans la vue de dessus :
  c'est là qu'elle se voit ; ⚑ lane_map_recalage la corrige par la voie vue, sans la nommer.
· La correction n'applique jamais la part commune (`decompose_passes`) : une géométrie fausse n'est pas
  compensée par la pose (règle de Fabien, « ne pas corriger un paramètre qui compenserait l'erreur d'un
  autre »). Mais la pose corrigée est juste AU NIVEAU de la caméra latérale : une erreur sur la position
  RELATIVE des caméras (avant 4,5 m, latérales 3,4 m) se reporte sur les autres.
⏳ *À mesurer sur la navette Navya (Fabien, à l'expérimentation)* : position de l'antenne (longitudinale,
latérale, hauteur) depuis le centre arrière ; position et hauteur du centre optique de chaque caméra ; si
possible leur orientation. Saisie : `gps_antenna` a son champ ; `camera_mount` et `camera_height` n'en ont pas —
ils entreront avec tout le profil dans le module de paramètres (marche R3, après le portage, décision du
2026-12-23).

**La pente du SOL et l'élévation IGN (2026-12-22, question de Fabien — ✅ livrée le 2026-12-31 sous ⚑ `ground_relief`, éteinte par défaut, verdict au levier 2 ci-dessus)** — la
« pente » des sections ci-dessus est celle de la régression glissement ↔ distance d'une caméra, pas celle
du sol ; mais un CHANGEMENT de pente du sol produit exactement une erreur qui croît avec la distance. Une
pente constante est sans effet (la navette s'incline avec elle) ; ce qui fausse, c'est un changement de
pente (bosse, creux) et le dévers. Ordre de grandeur, sol supposé plat : erreur ≈ Δz × d / h — caméra à
2,4 m, sol 0,2 m plus haut à 20 m : ~1,7 m. Sources IGN (Géoplateforme, déjà interrogée en WFS par
`wama_data/functions/geo/ign_vector.py`) : RGE ALTI 1 m (service d'altimétrie), LiDAR HD MNT 0,5 m (~10 cm
en vertical), et la Z des tronçons de la BD TOPO. Interpoler (bilinéaire) le MNT LiDAR HD suffit pour la
pente et le profil le long de la route ; le RGE ALTI plus ancien peut être juste au plus près et ne voit pas
le bombement de la chaussée. Plan : une brique pure `wama_data/functions/geo/` (tuiles de terrain par
session, source DÉCLARÉE dans `external_sources`, route des DONNÉES) ; tangage et roulis de la navette tirés
du MNT sous son empreinte ; intersection rayon ↔ terrain au lieu de rayon ↔ plan, derrière une bascule ⚑ ;
une mesure de Δz à la portée maximale par carrefour pour dire quand le sol plat suffit. Compléments : le
tangage d'une centrale inertielle s'il y en a une, des indices visuels (point de fuite des lignes, profondeur
estimée).

**Les schémas explicatifs (2026-12-21)** — demande de Fabien (« des schémas, dessins, graphiques simples à
comprendre, homogènes dans leur forme et style » ; dessins 2D en perspective avec cotes, lignes, flèches,
rattachés aux étapes du pipeline et aux familles de bascules). Une GRAMMAIRE commune à tous les rapports
(`scripts/reports/schema_drawing.py` : vue de côté et perspective, symboles, cotes, légende ; couleurs lues
dans les jetons `--sch-*` de l'enveloppe `report_shell.html`, clair et sombre) ; les schémas du cam_analyzer
DÉCLARÉS une fois (`scripts/reports/cam_analyzer_schemas.SCHEMAS`), chacun avec ce qu'il explique — passes
(`PASSES`), familles de bascules (`FEATURE_FAMILIES`), résultats (ports de sortie du catalogue) ; le
générateur du rapport les place, renvoie vers eux depuis la table des passes et dit ce qu'ils expliquent.
Leurs nombres sont CALCULÉS : géométrie du sol plat, et pour le schéma du repère la brique même de la mesure
sur la scène dessinée. Trois schémas : la distance par l'inclinaison (1° d'erreur sur 17,5°, caméra à 2,4 m :
+0,8 m soit 8 % à 10 m, +8,4 m soit 28 % à 30 m), la ligne de visée contre la chaussée (métrique #9, et le
cas où elle ne juge rien), le repère sûr (glissement et plateau ; décalage e contre pente c). Le rapport
porte aussi le tableau de `pose_along` dès que la passe « Contrôle des caméras » a tourné avec le code du
2026-12-21. Gardé par `wama/common/tests/tests_app_about.ReportSchemasTest` (grammaire, jetons, attaches)
et `wama_lab/cam_analyzer/tests/tests_pass_lines.LandmarkSchemaTest` (les nombres du schéma du repère sont
ceux de la brique). Revérifié le même jour : la grammaire ne porte plus que des symboles COMMUNS (caméra,
visée, juste/faux, cote) — navette, voiture, chaussée IGN et passages sont déclarés dans
`cam_analyzer_schemas.SYMBOLS` ; les jetons `--sch-shuttle*`/`--sch-car*` restent dans l'enveloppe, seule
feuille de style des rapports. La ligne de visée du schéma 2 se coupe par la brique de la métrique #9
(`placement_metrics.ray_road_intervals`), plus par un pas de 10 cm. ⚠ Le schéma 1 est ILLUSTRATIF : hauteur
2,4 m et inclinaison 17,5° posées à la main (ordres de grandeur des caméras de la navette), pas lues d'une
session. ✅ *Rapport des exports, 2026-12-22* (« les 2 nécessitent des schémas ») : deux schémas,
déclarés au même endroit avec le rapport qui les montre (`Schema.report`, `schemas_of`), joués par le calcul
même des exports sur une scène d'illustration — l'insertion (t0, t1, t2, d0/d1/d2, point d'entrée E et
écart à t1, PET ; TTC de deux rectangles prolongés : `insertion_rows`, `observed_ttc`) et le dépassement
(début, à hauteur, fin, rabattement, écart latéral, vu depuis la gauche de la navette : `overtaking_rows`).
Le lien d'une passe vers un schéma de l'autre rapport y mène (`schema_href`) ; « Explique : … » se lit au
même endroit pour les deux rapports (`cam_analyzer_schemas.explains`). Les deux ports de `vehicle_tables`
déclarent désormais les colonnes que les schémas expliquent. Gardé par `LandmarkSchemaTest` (ses nombres
sont ceux du calcul ; contre-épreuve rouge). Vus au navigateur (copie des pages servie à part : gunicorn
sert les gabarits en cache jusqu'à sa relance). ⏳ Schémas des autres étapes, au fil des mesures.

**Remarques de la revérification du 2026-12-21, non corrigées** — (a) le choix des caméras où jouer SAM3
(`AnalysisProfile.sam3_positions`) n'est réglable que dans le formulaire de profil écrit à la main, pas par
un schéma ; (b) les invites de `sam3_test_frame_task` n'ont ni route ni outil de l'assistant (`tool_api`) :
l'essai d'une image ne se lance que depuis la page. Les deux attendent le portage du Lab sur le schéma.
*Décidé le 2026-12-22* : (a) c'est la marche R3 de la ROUTE §10.6 (tout le profil en un module `params`
dérivé d'`AnalysisProfile`, modale au cycle commun `settingsModal`) — faire passer ce SEUL champ par un
schéma créerait une modale mixte, un second chemin ; (b) Fabien : « compléter l'assistant, seulement si on
n'aura pas à y revenir après le portage, sinon on attend » — le cam_analyzer n'a encore AUCUN outil
(`tool_api` ne le cite pas), on attend donc le portage. *Le 2026-12-23*, Fabien : « R3 après le portage ».
Corrigé dans la même passe : le compte des arbitrages SAM3 (`output_summary['arbitrated']`) était CUMULÉ
d'une caméra à l'autre — il est désormais celui de chaque caméra.

**Largeur et longueur au DÉTOURAGE (étape 2, 2026-12-19)** — brique pure `object_footprints`
(`wama_data/functions/geometry/object_dimensions.py`) : sur les vues proches (1,5-15 m) d'un objet, la
ligne basse de son contour donne trois points au sol (ses deux extrémités et son coin le plus proche,
`object_dimensions.contour_ground_points`). Deux faces vues à angle droit : la courte est une largeur, la
longue une longueur ; et la règle de Fabien, plus petite emprise = largeur, plus grande = longueur.
Mesuré sur `4da52df3` (362 564 vues détourées, 4722 objets mesurés) — voitures, p10/p50/p90 :

| lecture | largeur | longueur |
|---|---|---|
| deux faces vues (coin) | 1,31 / **1,88** / 2,55 m | 2,92 / 3,73 / 5,42 m |
| plus petite / plus grande emprise | 1,45 / 2,24 / 2,72 m | 3,19 / **4,45** / 6,29 m |

Justes en MÉDIANE (gabarit 1,8 × 4,5 m), trop dispersées objet par objet (une voiture réelle tient entre
1,65 et 1,95 m de large). **Pas servies au placement, et PAS ÉPROUVÉES sous bascule** (relevé à la
revérification du 2026-12-19 : la demande disait « toujours via la bascule ») — ce n'est pas une
mesure mais une PRÉDICTION : elles ne déplaceraient le centre d'un véhicule que de la moitié de leur
écart au gabarit (≈ 0,3 m, `visible_face_to_center`), quand l'erreur lointaine se compte en mètres. ⏳
Décision de Fabien : une ⚑ qui les sert au centre (à la place de `CLASS_DIMS`) et son A/B sur la
métrique #7, ou s'en tenir au rapport. ⚠ Deux limites à garder pour cette ⚑ : la ligne basse d'une
colonne extrême du contour peut être un porte-à-faux de carrosserie plutôt que le contact au sol, et le
facteur de hauteur de l'étape 1 dépend de la portée à laquelle l'objet a été vu (la référence sol vaut
0,73 à 10-20 m). Rangé au rapport de la passe « Dimensions des
objets » (`results_summary['object_dimensions']['footprint']`, ligne console).

⚠ **Corrigé le 2026-12-19 au soir : la médiane par caméra n'est PAS un étalon.** Ce paragraphe disait
« la caméra droite voit les voitures 20 % trop grandes au sol » (largeur médiane 2,18 m, contre 1,75 à
1,91 m ailleurs). Remesuré en lecture seule sur les mêmes vues (largeur au coin, médiane par voiture) :
la droite donne 2,18 m avec la borne du rapport (objets d'au moins 5 vues, valeurs hors 0,6-1,6 ×
gabarit écartées) et **1,79 m** sur les voitures d'au moins 5 coins sans borne (avant 1,95, arrière
1,93, gauche 1,73). Un chiffre qui change de 20 % avec la sélection ne mesure pas l'échelle d'une
caméra. **Ce que la dispersion est** (même relevé, 2976 voitures d'au moins 5 coins) : PAS du bruit
d'une vue à l'autre — l'écart médian des vues d'un même objet (0,28 m) fixe sa médiane à ±0,09 m —,
mais un écart PAR OBJET : entre objets, p10/p50/p90 0,92 / 1,82 / 2,83 m (écart médian 0,45 m), quand
une voiture réelle tient entre 1,6 et 2,0 m. Une part est une erreur de mesure qui dépend de la portée
(largeur médiane 1,90 m vue à 1,5-5 m, 1,60 m à 11-15 m) ; la largeur suit la hauteur relative de
l'étape 1 (corrélation 0,37 : 1,46 m sous 0,9, 2,14 m au-dessus de 1,1), ce que donnent aussi bien un
vrai SUV qu'une même erreur de distance sur les deux. Les erreurs de classe (fourgon pris pour une
voiture) n'expliquent que la queue haute. 🔄 *(relevé du 2026-12-26 : de près, c'est la passe « Contrôle
des caméras » depuis le 20/12 (`e78665350`) ; reste une référence au loin.)* L'étalon d'une caméra se
cherche dans une mesure qui ne
dépend pas de ses propres objets (marquages normés, panneaux, bâtiments IGN — `§[E]` 3bis « Restes »).

**Restes relevés à la revérification du 2026-12-19** (relecteur au contexte neuf, confrontés au code ; les
écarts corrigés sont au CHANGELOG du jour) :
- le TTC construit ses projections sol SANS le tangage de ⚑ `offset_pitch_calib`
  (`prediction_adapter.annotate_prediction_indicators`, `ground_projector_for(session, _pos, _geo[_pos])`),
  le tracking AVEC (`multicam_tracker.session_ground_projectors`) — écart antérieur à ce chantier, non
  corrigé : l'aligner change le TTC d'une session où la bascule est ON (`4da52df3`), donc A/B d'abord ;
  → *traité le 2026-12-19 par sa propre bascule, défaut OFF* : ⚑ `prediction_offset_pitch` fait prendre au
  TTC les projections du tracking (`prediction_adapter.prediction_ground_projectors` → le même
  `session_ground_projectors`, qui reçoit désormais un booléen : chaque appelant lit SA bascule). A/B sur
  `cf6bea64`, transactions annulées, mesure neuve `camera_disagreement_m` (écart entre caméras DIFFÉRENTES
  qui voient le même objet au même instant) : pinhole 6,11 m (3 564 instants) ; sol, tangage de la
  calibration 5,15 m (4 396) ; sol, tangage mesuré 5,06 m (4 396). Le gain vient de la paire avant/droite
  (3,43 → 2,49 m, 1 707 instants) ; arrière/droite empire un peu (17,2 → 18,5 m, 11 instants) ; le tangage
  mesuré fait retomber 30 493 détections au pinhole (16 970 → 47 463, garde des 40 m de `ground_ego`) et
  coûte 8 TTC (68 → 60). ⚠ La mesure favorise le placement du TRACKING : ce sont ses identités globales qui
  disent « même objet », et il place avec le tangage mesuré — l'écart pinhole/sol en est gonflé, et un
  gain de C sur B reste à confirmer par une mesure qui n'en dépend pas (`§[E]` 3bis « Restes »).
  ⏳ Fabien : allumer ou non (la projection sol du TTC reste OFF par décision, `CHANGELOG 43cf064`) ;
- la passe « Dimensions des objets » ne se périme ni quand les contours sont refaits ni quand la
  calibration sol change (aucune dépendance déclarée vers `object_contours` ni vers la calibration) —
  même choix assumé que `TRACKING_SIDE_INPUTS` ;
- `far_blend_weight` / `far_height_relay` et `track_rolls` sont des fonctions pures restées dans
  `cam_analyzer/utils/`, à côté des primitives qu'elles composent (`ground_ego`, `pinhole_ego`,
  `robust_displacement`), elles-mêmes hors de `wama_data/functions` : à porter ensemble, pas seules ;
- les gardes de câblage du tracking lisent le SOURCE (`inspect.getsource`) : elles voient un appel retiré
  ou déplacé, pas une formule fausse — le relais a désormais une garde de COMPORTEMENT
  (`FarObjectHeightTest`), pas le reste du placement.

**Questions de Fabien du 2026-12-19, lues au code** :
- *D'où vient le centre d'un véhicule (⚑ `vehicle_center_placement`) ?* Pas de la segmentation : le
  point mesuré est le BAS-CENTRE de la boîte (projection sol ou hauteur de boîte), puis
  `wama_data.functions.geometry.shapes.visible_face_to_center` le repousse le long de la ligne de
  visée de la distance centre → bord du rectangle de la CLASSE (`CLASS_DIMS`, voiture moyenne), selon
  un axe que `multicam_tracker._vehicle_axis` prend à la vitesse du track s'il roule (> 1,5 m/s),
  sinon PARALLÈLE à la navette (`return 0.0`). ⚠ Deux défauts en découlent, non corrigés : (1) un garé
  EN BATAILLE vu par une latérale est repoussé d'une demi-LARGEUR (~0,9 m) au lieu d'une
  demi-LONGUEUR (~2,3 m) — placé ~1,4 m trop près ; (2) les dimensions sont celles de la classe, pas
  celles de l'objet (les empreintes mesurées au détourage ne sont qu'au rapport, `91777fc`).
- *Les rangées de garés dessinées à 90° de leur cap* : c'est le même trou, vu de la carte. Les boîtes
  orientées (OBB) avaient été écartées pour leur temps de calcul et leur stockage en base ; les
  CONTOURS sont désormais gardés (`object_contours`, 2026-12-18), et `contour_ground_points` en tire
  l'empreinte au sol, donc l'axe propre de chaque garé. ⏳ Porter cet axe dans `_vehicle_axis` (et le
  cap des ancrés) derrière une bascule ⚑, A/B sur l'écartement des rangées (⚑ `heading_row_spacing`
  sait déjà dire bataille / créneau).

**4. Re-calage du plan de sol.** Le nuage de points permettrait de ré-estimer le plan de sol, donc
d'attaquer le biais d'homographie mesuré (23,5 m pinhole contre 6,8 m homographie) qui avait fait
débrancher cette voie.

**5. Ordre d'occlusion.** La profondeur *ordinale* (qui est devant qui) est la partie robuste des
modèles monoculaires — aucune précision absolue requise — et servirait la continuité du tracking à
travers les croisements.

### Limites à garder en tête avant de chiffrer

- **Portée.** L'erreur relative croît avec la distance ; au-delà de ~30-40 m le signal ne vaut
  plus grand-chose. En deçà de ~15-20 m il est exploitable — soit la zone où les interactions se
  jouent. La piste est donc **de proximité**, assumée comme telle.
- **Le TTC est insensible au biais d'échelle** (rapport distance/vitesse) : même une profondeur
  biaisée d'un facteur constant donne un TTC exploitable. C'est ce qui rend la piste intéressante
  malgré l'imprécision métrique.
- **Coût GPU.** Un modèle de plus par image, en surcroît de la détection. Atténuation possible :
  n'exécuter que sur les ROI candidates, ou à cadence réduite.
- **Dépendance aux intrinsèques.** La profondeur métrique en dépend : la même erreur de FOV qui a
  coûté un facteur 3,6 (cf. [3]) mordrait ici. Même discipline de calibration.
- **Validation.** Comme toute bascule ici : A/B à **métrique chiffrée**, jamais visuel seul. Le
  banc générique (`manage.py bench --task <tâche>`) accueillerait un protocole `depth-estimation`,
  et l'A/B se ferait contre la distance pinhole sur des séquences à occlusion connue.

### Intégration — plan (décidé 2026-08-05)

Les 5 usages ne forment PAS un silo neuf : **ils alimentent l'instrument A/B** déjà en place
(brique commune pure `geometry.placement_spread`). Le chiffre qui tranchera la profondeur est le
même qui tranche `auto_ground_calib`.

**UN SEUL flag global `depth_estimation`** porte TOUTE l'amélioration profondeur (décision Fabien
2026-08-05 : les scopes des 5 usages ne se recouvrent pas, des sous-flags par usage pollueraient la
liste ⚑ Modes déjà longue). Pas de `depth_ground_plane`/`depth_reflection`/… : quand le flag est
ON, chaque usage porté s'active.

| Usage [E] | Point d'accroche pipeline | Métrique A/B | État |
|---|---|---|---|
| **4. Re-calage plan de sol** *(PoC #1)* | `store_ground_calib` → `estimate_camera(..., seed=)` (graine profondeur, scoring inchangé) | **#1 `placement_spread`** | ✅ **câblé, BASCULE** (non fumé GPU) |
| **3. Réciproque du pinhole** | `depth_distance_report` (post-tracking) → champ `depth_distance_m` | désaccord médian profondeur↔pinhole / ↔homographie | ✅ **mesure-et-rapport** (non fumé GPU) |
| **1. Reflets** (limite n°7) | `depth_distance_report` : désaccord des `artifact` vs propres | reflet_pinhole_m vs clean_pinhole_m | ✅ **mesure-et-rapport** (non fumé GPU) |
| **5. Ordre d'occlusion** | logique hand-off du tracker | #3 discontinuité au hand-off | ⏳ conception (profondeur ordonnée au hand-off — 2ᵉ passe) |
| **2. Statique vs mobile** | détection stationnés `multicam_tracker.py:1480-1510` | stabilité classif. statique/mobile | ⏳ conception (exige profondeur COMPENSÉE de l'ego — 2ᵉ passe) |

**Ordre de déroulé** : usage **4 d'abord** (fait, 1ère passe) — il se valide sur `placement_spread`
déjà en place et attaque le biais 23,5 vs 6,8 m qui avait fait débrancher l'homographie ([3]). A/B
**loyal** : `estimate_ground_plane_ph` ne rend QUE le couple candidat `(pitch, hauteur)` ; le
scoring reste dans `estimate_camera` → `placement_spread` calculée à l'identique pour profondeur vs
homographie vs pinhole.

**Câblage effectif (2026-08-05, 1ère passe — 3 ÉTAGES)** :
- **Couche de calcul = briques PURES du tronc commun** (`wama_data/functions/geometry/depth_geometry.py`,
  numpy seul) : `deproject_depth`, `fit_plane_ransac` (RANSAC + raffinement SVD), `plane_pitch_height`,
  `ground_plane_from_depth`, `contact_depth`. Auto-déclarées au **catalogue** (`geometry.depth_ground_plane`,
  `geometry.depth_contact_distance`) + type `DataType.DEPTH_MAP`. **Aucune géométrie dans `utils/`** : la règle
  §3 (logique pure ↦ `common/`, jamais dans une app) est respectée ; pas d'inversion de dépendance.
- **ÉTAGE 1 (ANALYSE, GPU)** — `utils/depth_estimator.run_depth_analysis(session)`, déclenché par la
  **passe `depth`** (`tasks.compute_depth_task` ← `views.dispatch_map['depth']`). UNE inférence Depth Pro
  (ZoeDepth-KITTI par défaut depuis le 2026-09-28, Depth Pro au choix via `config['depth_model']`)
  échantillonnée (≤24 frames/cam, `load`/`estimate_depth` : keep_loaded, ~~`HF_HUB_CACHE` avant import HF~~ `cache_dir=` sans mutation d'environnement
  depuis — `wama/common/backends/depth_engine.py:117`, noté le 2026-10-31 —, fp16,
  `post_process_depth_estimation`). **STOCKE la donnée brute** : (a) carte downsamplée (long-side ≤384) en
  **float16 `.npz` disque** (`DepthFrame` + `depth_output_dir`, focale **déjà mise à l'échelle de la carte**
  pour une déprojection auto-cohérente) ; (b) profondeur de contact `depth_distance_m` en **champ additif** du
  JSON `DetectionFrame.detections` (calculée à pleine résolution, zéro migration). Catalogue : spec DETECTOR
  `cam_analyzer.depth_analysis` (sortie `DEPTH_MAP` + `detections.depth_distance_m`).
- **ÉTAGE 2 (CALCULS, CPU, re-jouable)** — passe `depth_calc` (`compute_depth_calc_task`) : orchestre les deux
  calculs dérivés. (a) `store_ground_calib(session)` → pour chaque caméra `estimate_ground_plane_ph(session, pos)`
  **relit** `DepthFrame` (`_load_depth_map`), rasterise la zone roulable à l'échelle carte, **DÉLÈGUE**
  déprojection/RANSAC/pitch aux briques pures, applique les gardes physiques rig (hauteur 1–4 m, pitch −10…35°),
  et estampe `source='depth'` dans `ground_calib` (repli homographie si ⚑ OFF/échec). (b) `depth_distance_report(session)`
  = **pure lecture** du champ `depth_distance_m` stocké (usages 3 + 1). **Aucun `import torch/cv2`** → sûrs sous
  WSL2, d'où une passe re-jouable à volonté. Briques déclarées au catalogue `Binding.APP` `cpu_bound`
  (`cam_analyzer.depth_ground_plane`, `cam_analyzer.depth_distance_report`), toutes deux lisant `DEPTH_MAP`.
  Le tracking (`global_tracking`) consomme ensuite la calib pré-stockée (recalcule seulement si la source diffère).
- `homography_estimator.estimate_camera(session, pos, seed=)` : `seed` fourni → score ce couple et
  court-circuite la grille ; `store_ground_calib` lit ⚑ `depth_estimation` (ON → graine profondeur,
  repli grille si échec) et **estampe `source`** (`'depth'`/`'homographie'`) dans `ground_calib[pos]`.
  `tasks.py` déclenche/**recalcule** la calib dès que la **source stockée diffère de la voulue** (plus
  seulement « calib absente ») ; le tracker (`multicam_tracker.py`) consomme la calib sous ⚑ `auto_ground_calib`
  **OU** `depth_estimation`. Console `plan de sol : profondeur | homographie | pinhole`.
- 🔴 ~~Convention de signe du pitch VALIDÉE (`atan2(nz, -ny)`)~~ — **FAUX, rectifié le 2026-09-28** :
  la formule rendait une caméra penchée VERS LE BAS avec un pitch NÉGATIF, alors que `GroundProjector`,
  la calib 2a et le garde-fou `−10…35°` supposent « positif = vers le bas ». La validation du 05/08
  générait sa route synthétique avec la convention qu'elle vérifiait (circulaire). Correctif :
  `atan2(−nz, −ny)`, gardé par `wama_data/functions/geometry/tests_depth_geometry.py` sur une route
  construite par ROTATION de la caméra. Même jour : la déprojection prend **fx ET fy** du rig
  (`camera_geometry` expose désormais `fov_v`) — avec la focale seule, une caméra à 22° / 2,4 m
  ressortait à 32,3° / 3,43 m.
- **Usages 3 + 1 (mesure-et-rapport)** : `depth_estimator.depth_distance_report(session)` est désormais
  **pure lecture** du champ `depth_distance_m` déjà écrit par l'ÉTAGE 1 (plus d'inférence propre : l'ancienne
  passe Depth Pro ad hoc de `_run_global_tracking` est supprimée au profit de la passe `depth` amont).
  **Ne bascule aucune source** : le placement continue de venir du pinhole/homographie. Deux lignes A/B console
  indépendantes — usage 3 : désaccord médian profondeur↔pinhole et ↔homographie (m) ; usage 1 : désaccord des
  détections `artifact` vs propres (un reflet projette une profondeur incohérente). Persisté
  `results_summary['depth_report']`.
- **Usages 2 et 5 différés en 2ᵉ passe** (raison, pas oubli) : la profondeur brute d'un track décroît
  quand la navette approche → statique/mobile (2) exige une profondeur **compensée de l'ego** ;
  l'ordre d'occlusion (5) exige une profondeur **ordonnée au hand-off**. Les deux méritent le run GPU
  de la 1ère passe (qualité Depth Pro confirmée) avant d'être câblés.

**Frontières / coordination (partition multi-instances)** :
- ✅ Tâche `depth-estimation` déclarée (`ModelTask`) — le garde-fou `check_model_taxonomy` passe.
- ✅ **Modèle onboardé via le mécanisme en place (2026-08-05)** : `pull_model apple/DepthPro-hf
  --category vision --family depth-pro` → `model.safetensors` + `config.json` dans
  `AI-models/models/vision/depth-pro/`. `settings.MODEL_PATHS['vision']['depth']` = `depth-pro` ;
  `model_registry._discover_depth_models()` (scan **filesystem**, source `huggingface`, **aucun import
  lab→core**) émet `huggingface:depthpro` (task=depth-estimation, vram 8 Go) ; sélectionnable
  VRAM-aware (8 Go ≤ budget 4090). Ancienne ligne DA3 (pk 226) purgée.
- ✅ **Base live = WSL2** : le `manage.py` Windows résout dynamiquement l'IP WSL2 (`_resolve_db_host`)
  et y écrit **directement** — pas de re-sync WSL2 séparé (croyance « deux bases » corrigée).
- ✅ Protocole banc `depth-estimation` (`bench.py::_bench_depth`) : latence/couverture/médiane/focale
  (grandeurs comparables, pas une note de qualité).
- ⚠ **GPU interdit sous WSL2** sur ce poste : inférence Depth Pro + déprojection + A/B `placement_spread`
  **à fumer côté runtime/R760xa**. Tout import torch/transformers/cv2 du loader est **paresseux** (dans
  les fonctions) pour que `manage.py check`/`py_compile` ne touchent jamais CUDA.

---

## INVENTAIRE EXHAUSTIF des traitements — MESURÉ dans le code au 2026-09-05

> **Pourquoi cette section, et pourquoi ce jour-là.** Le design d'origine (`archive/DISTANCE_DESIGN`,
> `§1quater.7` et son schéma de pipeline) déclarait la **fusion IMU+GPS faite** ; le code ne l'a
> **jamais faite** (`git log -S imu_track` : un seul commit, `89353afd` du 2026-07-09, celui qui a
> créé le champ — aucun ne l'a jamais lu). Une doc qui dit plus que le code fait re-câbler ce qui
> existe et croire fait ce qui ne l'est pas. **Tout ce qui suit a été lu dans la SOURCE** (docstring,
> signature, appelants par `grep`), jamais recopié d'un `.md`. Sert aussi de base aux présentations
> ENA : chaque traitement = entrées → traitement → sorties, dans l'ordre où il s'exécute.
>
> **Vocabulaire d'état** (à reprendre tel quel dans toute ligne de ce doc) :
> **CÂBLÉ** = s'exécute dans la chaîne nominale · **CONDITIONNÉ** = ne s'exécute que sous une condition
> de données/profil (préciser laquelle) · **⚑ OFF** = câblé derrière une bascule à défaut OFF ·
> **MESURE SEULE** = calcule et rapporte, ne modifie aucune donnée consommée · **JAMAIS EXÉCUTÉ** =
> câblé mais aucun run réel (GPU interdit sur le poste) · **DÉCLARÉ-MORT** = champ/drapeau existant
> sans aucun consommateur · **INEXISTANT** = cité par une doc, absent du code.

### A. Chronologie d'exécution — les passes (`pass_tracking.PASSES`) en trois étages

> ⚠ Recalé le 2026-10-04 : le titre disait « les 13 passes (`AnalysisPass.PassType`) » — le
> registre en compte **18**, et `PassType` est retiré avec `AnalysisPass` (les libellés sont dans
> le registre, l'état de chaque passe est une ligne commune `ProcessRun`). Le tableau ci-dessous
> garde sa date.

> **Les passes au Studio (mesuré le 2026-12-16)** — chaque passe est aussi un nœud fonction
> (`function_specs.py`, `impl` = ce que le nœud lance). Le nœud d'une passe à tâche lance la tâche
> que son ▶ envoie (`dispatch_table`) : 17 sur 17 depuis l'alignement de `global_tracking`
> (`8e02efa85`, garde `tests_pass_registry.DispatchTest.test_a_pass_node_launches_the_task_its_button_dispatches`).
> ⏳ **9 fonctions prennent encore l'OBJET session** et échouent au Studio, qui ne leur passe qu'un
> texte : `intersection_windows` (son ▶ est un recalcul synchrone, sans tâche) et 8 sous-étapes
> sans tâche propre, appelées au sein de `_run_global_tracking` et de `compute_depth_calc_task`
> (deux d'entre elles dans les deux). Leur réponse est
> le PORTAGE du Lab, pas un pansement : un outil qui lance une passe comme son ▶ (ce que D2 a donné
> aux apps Médias, `studio/tasks._run_app_process`) ou la brique pure qu'elles appellent. Détail
> et liste nominative : `WAMA_APP_GENERATION_ROUTE.md §10.6`, point 5 « Couche 3 » (bloc « Reste du Lab »).

Depuis le 2026-09-07 le pipeline est déclaré **UNE fois** : `pass_tracking.PASSES` (patron
`features.FEATURES`) — étage, dépendances, paramètres surveillés, granularité par caméra, tâche
dispatchable ; `_WATCHED`/`_STAGE`/`_DEPENDS_ON`/`_PER_CAMERA_PASSES`, l'ordre d'affichage et la
table de dispatch de `run_passes` en DÉRIVENT (il y avait **six copies** du même graphe, dont une
sans dépendances pour `depth`/`depth_calc`). Étage : **ANALYSE** regarde les pixels (GPU),
**CALCUL** dérive des données stockées (CPU, rejouable sans GPU). Le 3ᵉ étage, **AFFICHAGE**, n'est
pas une passe : c'est le JS (§C). **Lancement** : un ▶ par étage dans le volet droit (« ▶ tout »),
gating du ▶ Calculs dérivé du graphe (grisé sans détection `completed` ; le serveur refuse aussi,
409) ; les calculs demandés sont **chaînés en ordre topologique** (Celery `chain`, signatures
immuables) — ils partaient en parallèle avant. « Analyser » (barre d'outils et panneau) = le ▶ tout
de l'étage Analyse ; « SAM3 seul » (2 exemplaires) retiré = ▶ de la ligne `sam3_markings`.

| # | passe | ét. | fonction | entrées | traitement | sorties écrites | état |
|---|---|---|---|---|---|---|---|
| 1 | `extraction` | A | `tasks.extract_rtmaps_task` (3644) → `quadrature_video`, `rtmaps_parser`, `ego_pose.parse_gps_position/parse_accel/annotate_gps_heading_speed` | `.rec` RTMaps + CSV par canal + vidéo quad 800×500 | découpe 4 vues (~384×248 après split) ; GPS NMEA → lat/lon/ts ; **cap = bearing entre fixes, tenu si déplacement < 0,30 m** ; vitesse = distance/temps ; accéléro X/Y/Z fusionnés par ts ; synchro auto `gps_time_scale/offset` | `CameraView`×4, `session.gps_track [{ts,lat,lon,heading,speed_kmh}]`, `session.imu_track [{ts,ax,ay,az}]`, `gps_time_*` | CÂBLÉ — **sauf `imu_track` : écrit, JAMAIS LU** (voir §D.1) → lu depuis le 2026-09-11 par ⚑ `imu_command` (OFF, §D.4 ⑦) |
| 2 | `intersection_windows` | A | `window_recompute.recompute_intersection_windows` | `gps_track` + `profile.intersections [{lat,lon,radius_m}]` | fenêtres temporelles où la navette est à < `radius_m` d'une intersection déclarée ; `bearing_deg` d'entrée | `session.intersection_windows [{t_enter,t_exit,lat,lon,bearing_deg,radius_m}]` | CÂBLÉ (sync, CPU) |
| 3 | `yolo_detect` | A | `tasks.process_session_task` (699) → ultralytics YOLO + BoTSORT ; inline : `lane_partition`, `distance_speed`, `ground_projection` (conditionné), `coverage` | vidéos, `profile.model_path/confidence/iou/tracker`, fenêtres (si `restrict_to_intersection_windows`) | détection+tracking **par caméra** (`track_id` local) ; attribution de voie (avant) ; **distance pinhole** `H_classe·f_y/h_bbox` + vitesse rel./TTC ; homographie sol **si** `profile.geometry_enabled ∧ camera.ground_homography` ; registre de couverture | `DetectionFrame.detections [{bbox,class_name,confidence,track_id,proximity,distance_m,relative_speed_kmh,ttc_s,lane_id,in_shuttle_lane[,ground_xy,dist_*_m,distance_source]}]`, `config.fov_v_used`, `config.analyzed_ranges` | CÂBLÉ ; volet homographie **CONDITIONNÉ** (§D.2) |
| 4 | `yolopv2_lanes` | A | `yolopv2_segmenter` (TorchScript CAIC-AD) | vue avant (4 vues si `yolopv2_all_views`) | zone roulable + lignes de voie → polygones | `detections` type `road_mask` (drivable) et `lane (yolopv2)` | CÂBLÉ |
| 5 | `sam3_markings` | A | `tasks.analyze_sam3_only_task` (3310) → `sam3_road_analyzer.SAM3RoadAnalyzer` ; option `calibrate` → `_auto_calibrate_from_crossings` → `calibration.homography_from_quad` (DLT) → `_reannotate_ground_distances` | frames DANS les fenêtres à `sam3_fps`, prompts texte (`stop_line`, `crossing`, …) | segmentation open-vocab → polygone+bbox par marquage ; **option** : le plus grand polygone `crossing` → 4 coins → homographie DLT (dimensions FR 0,5 m) → écrit `camera.ground_homography` **et force `profile.geometry_enabled=True`**, puis ré-annote `ground_xy` sur tout l'existant | `detections` type `sam3_marking {label,polygon,bbox,confidence}` ; **`camera.ground_homography`** (si calibrate) | CÂBLÉ ; la calibration DLT est **le PRODUCTEUR de la voie « ancienne »** (§D.2). Depuis le 2026-12-19 : une ligne PAR CAMÉRA déclarée au profil (`sam3_positions`, l'avant par défaut), la passe ne joue que celles à faire ; seule l'avant CALIBRE et alimente l'agrégation monde (`pass_tracking.SAM3_CALIBRATION_POSITION`), les autres servent à la CONTRÔLER |
| 6 | `depth` (ét. 1) | A | `depth_estimator.run_depth_analysis` (166) — ZoeDepth-KITTI par défaut depuis le 2026-09-28 (Apple Depth Pro au choix, `config['depth_model']`) | ≤ 24 frames/caméra + détections | carte métrique + focale estimée ; profondeur au point de contact de chaque bbox | `DepthFrame` (`.npz` float16, `focal_px`), `detections.depth_distance_m` | CÂBLÉ ; **exécuté le 2026-09-28** (96 cartes) — cartes **aberrantes** sur ce rig, cf. §[E] |
| 7 | `lane_events` | C | `tasks._compute_lane_events` (438) | `detections.lane_id` + fenêtres | entrées/sorties de voie par track | `LaneEvent {track_id,lane_id,in_shuttle_lane,t_enter,t_exit,window_idx}` | CÂBLÉ |
| 8 | `temporal_segments` | C | `tasks.detect_temporal_segments` (636) : `_detect_close_following/_overtaking/_crossing/_intersection_insertion` + `intersection_analyzer` | détections + fenêtres + `gps_track` (vitesse) | arrêté→INSERTION/WAIT/TURN (t0/t1/t2, `D0_relative = h_frame/h_bbox`), suivi rapproché, dépassement, traversée | `TemporalSegment {type,start,end,metadata}` | CÂBLÉ |
| 9 | `distance` | C | `tasks.compute_distance_task` (1761) → `distance_speed` | détections stockées (bbox, classe, ts) | **ré-annote** distance/vitesse/TTC avec les FOV V RÉELS, trace `fov_v_used` (→ `dist_scale` = 1) | `detections.distance_m/relative_speed_kmh/ttc_s`, `config.fov_v_used` | CÂBLÉ |
| 10 | `depth_calc` (ét. 2) | C | `tasks.compute_depth_calc_task` (2025) → `depth_estimator.estimate_ground_plane_ph` (RANSAC sur roulable, briques pures `geometry.depth_geometry`), `depth_distance_report` | `DepthFrame` + `road_mask` + `depth_distance_m` | plan de sol → (pitch, hauteur) source `depth` ; désaccord profondeur↔pinhole↔homographie ; confirmation reflets | `config.ground_calib[pos]{source:'depth'}`, `results_summary.depth_report` | CÂBLÉ ; **exécuté le 2026-09-28** — 0 plan retenu (4 rejetés par les gardes physiques), cf. §[E] |
| 10b | `lane_map_recalage` | C | `tasks.compute_lane_map_recalage_task` → `utils.lane_map_recalage.compute_lane_map_recalage` → briques pures `driving.lane_map_matching.lane_map_recalage` + `gps_map_match.match_track` (Viterbi) ; `geo.ign_vector.fetch_roads` (réseau IGN) | lignes `lane (yolopv2)` de la caméra avant (projetées par `ground_calib`), `gps_track` (filtre navette appliqué, jamais sa propre correction), tronçons BD TOPO le long du parcours | écart au centre de voie + cap relatif (échelle latérale MESURÉE contre la carte), rattachement continu, centre attendu de la voie de droite → correction latérale + cap par ancre, interpolée en vecteur est/nord | `results_summary.lane_map_recalage {track:[{ts,de_m,dn_m,dh_deg,anchored}], report}` — lu par ⚑ `lane_map_recalage` (OFF) dans `ego_pose.effective_gps_track` + miroir JS | CÂBLÉ 2026-09-28 ; mesuré en lecture seule (75 % ancré), **pas encore exécuté par le worker** |
| 10c | `ortho_correction` | C | `tasks.compute_ortho_correction_task` → `trajectory_offset.decompose/build_anchors` + `ign_vector.sky_mask_at` | `results_summary.ortho_recalage` (passe `ortho_recalage`, étage A, GPU) | biais caméra écarté (médiane globale), écart LOCAL par intersection → ancres atténuées par le masque de ciel | `results_summary.ortho_correction {anchors, camera_bias, sky_mask_deg, report}` — lu par ⚑ `ortho_correction` dans `ego_pose.effective_gps_track` + miroir JS | CÂBLÉ 2026-09-28 (passe) ; correction nulle sur `4da52df3` (voir « Recalage ortho 2b » ci-dessous) |
| 10d | `camera_intrinsics` | C | `tasks.compute_camera_intrinsics_task` (2139) → `utils.camera_intrinsics.measure_camera_intrinsics` (`geometry.ego_rotation`, `known_motion_yaw`) | vidéos avant/arrière (et latérales pour le lacet) aux virages de la trace, `gps_track` | champ de vue avant/arrière par rotation vue contre cap GPS ; lacet de montage par le mouvement connu (contrôle : avant ≈ 0°) ; distorsion par les lignes droites | `results_summary.camera_intrinsics` — lu par `camera_geometry` sous ⚑ `measured_camera_fov`, `measured_camera_yaw`, `measured_lens_distortion` (OFF) | CÂBLÉ 2026-09-30 (ligne ajoutée le 2026-10-31 ; ENA_CASA : avant ~75° au lieu de 110°, droite 67,5°, gauche −77,5°) |
| 10e | `visual_yaw` | C | `tasks.compute_visual_yaw_task` (2215) → `utils.visual_yaw.compute_visual_yaw` + `measure_gps_latency` | vidéo avant (focale MESURÉE par `camera_intrinsics`, refus sans elle), `gps_track` | rotation de la navette vue par la caméra avant quand elle roule ; latence du GPS sur la vidéo | `results_summary.visual_yaw {fx_px, step, rows, gps_latency}` — lu par le filtre navette sous ⚑ `visual_heading` et par la synchro sous ⚑ `gps_latency` (OFF) | CÂBLÉ 2026-09-30 (ligne ajoutée le 2026-10-31 ; latence +0,55 s sur ENA_CASA, 2026-10-13) |
| 11 | `global_tracking` | C | `tasks._run_global_tracking` (2683) → `multicam_tracker.annotate_global_tracks` (924) puis `intersection_branches.learn_branches`, `marking_world.aggregate_markings` | détections des caméras analysées, `gps_track`, bascules | **§A.11 ci-dessous** (le cœur) | `detections.global_track_id/world_en/stable_class/artifact` + fantômes `{type:'ghost',predicted,vehicle_xy,world_en}` ; `results_summary.stationary_global_tracks/stationary_anchors/placement_spread/intersection_branches/intersection_markings[/depth_report]` ; `config.ground_calib` (si ⚑) | CÂBLÉ |
| 12 | `indicators` | C | `tasks.compute_indicators_task` (3150) = `_run_global_tracking` **+** `prediction_adapter.annotate_prediction_indicators` (493) | détections + `gps_track` | trajectoire monde par gid (pinhole_ego → véhicule → monde), **moyenne glissante 5 pts**, extrapolation `speed_accel` (défaut) ou `kalman`, pas 0,2 s, horizon 4 s, collision SAT navette↔objet | `detections.prediction_ttc/prediction_pet` | CÂBLÉ — c'est le bouton « Calculer les indicateurs ». ⚠ **Mais il RE-DÉRIVE les positions objets au pinhole et ne lit JAMAIS `world_en`** (0 occurrence dans le fichier, mesuré 11/09) : il hérite de la correction EGO mais d'aucune correction OBJET — §D.5 |
| 13 | `conflicts` | C | `tasks._compute_conflict_events` (520) | fenêtres + détections + `_gps_speed_at` | conflits en voie navette (qui passe premier, Δt, distance min, TTC min, sévérité) | `ConflictEvent` | CÂBLÉ |

**Branche d'AFFICHAGE — anonymisation** (2026-10-12 ; consignée ici le 2026-10-26, le tableau
ci-dessus est daté du 05/09) : `anonymize_detect` (étage A, GPU, par caméra, sur les seules
fenêtres d'intersection — les détecteurs que l'Anonymizer choisit pour `anonymize_classes` ×
`anonymize_quality`) → `<sortie>/anonymized/<session>/<position>_detections.json` ;
`anonymize_blur` (étage A, CPU, par caméra) → `<position>.mp4`, image entière floutée hors des
fenêtres. Les deux sont `on_demand` : aucun ▶ d'étage ni « Compléter » ne les lance, et RIEN de
l'analyse ne les lit (la vidéo floutée ne sert qu'au bouton « Anonymisé »). Depuis le 2026-10-26,
le floutage écarte les détections sous `anonymize_min_confidence` (profil, défaut 0,25), réglage
surveillé du floutage seul : le détecteur de plaques garde son propre seuil (0,10), d'où des
bandes floutées sur zébras et reflets. Le seuil se règle sous le ▾ du bouton, avec un aperçu.
Depuis le 2026-10-28, un seuil PAR CLASSE (`anonymize_class_min_confidence`, {classe: seuil} ; une
classe sans le sien prend le seuil commun) : une plaque et un visage oubliés n'ont pas le même coût,
et les fausses détections viennent des plaques. La détection se nomme comme son jeu de poids
(`license_plate`), le seuil comme le profil (`plate`) : la correspondance est la table commune
`model_coverage.formes_equivalentes`, servie aussi à l'aperçu. Toujours UNE passe de floutage — le
filtre porte sur la liste des détections, la vidéo n'est réécrite qu'une fois. Réglage surveillé
dérivé `anonymize_floors` ; un floutage antérieur compte pour le seuil commun sur toutes les classes.

**Recalage ortho 2b — PASSES depuis le 2026-09-28** (ils n'étaient que deux boutons du panneau
Calibration, qui restent) : `ortho_recalage` (étage ANALYSE, GPU : SAM3 sur l'orthophoto ; amonts
`sam3_markings` + `global_tracking`, qui agrège les marquages monde) → `results_summary.ortho_recalage`
(MESURE seule) ; `ortho_correction` (étage CALCUL, avant le tracking) → `results_summary.ortho_correction`
= ancres, **calculées bascule ON ou OFF** (la tâche sortait sans rien calculer bascule OFF) et
**appliquées CÔTÉ SERVEUR** par `ego_pose.effective_gps_track` sous ⚑ `ortho_correction` (elles ne
l'étaient qu'à l'affichage) ; `marking_world` lit la trace `ortho=False` (la mesure ne se corrige
jamais elle-même). ⚠ **Mesuré sur `4da52df3`** : 2 intersections physiques, ortho trouvée à UNE
seule (2 passages piétons), marquages caméra agrégés PAR LIEU (les 14 fenêtres d'un lieu portent le
même écart) → tout part en biais caméra, **correction GPS locale nulle par construction**. Pour que
2b corrige la dérive de CHAQUE passage, il faut des marquages placés par passage — décision de
Fabien. `live_analysis_task`
(2263) = étape 3 incrémentale au fil de la lecture, puis enchaîne `_run_global_tracking`.

#### A.11 — `annotate_global_tracks` : l'ordre INTERNE (c'est là que se jouent position et cap)

1. **Artefacts** (⚑ `artifact_filter` ON) : `artifact_filter.detect_static_artifacts` — bbox dont le centre
   dérive < 4 px RMS pendant ≥ 10 s alors que la navette a parcouru ≥ 8 m → `artifact:true`, **exclu de
   l'association** ; + `is_giant_reflection` (bbox > 50 % image ∧ conf < 0,55).
   ⚠ *Mesuré le 2026-12-26 sur `4da52df3`* : les 3 pistes que le critère d'immobilité y marque (avant 666 et
   721, droite 346) sont de VRAIES voitures, vues sur la vidéo ; il n'y trouve aucun reflet. Appliqué par
   passage plutôt que par numéro, il en marquerait davantage (9 pistes neuves hors plein écran, toutes
   vraies). ⏳ `decision:cam-filtre-reflets-fixes` Fabien : revoir ou retirer ce critère.
2. **Position ego par détection** : si ⚑ `auto_ground_calib` ou ⚑ `depth_estimation` ON **et** calib
   présente → `ground_ego` (projection du bas de bbox, valide **1 < Y < 40 m**, sinon `None`) ; **sinon
   `pinhole_ego`** (rejette bbox coupée `x1 ≤ 8 ∨ x2 ≥ iw−8`). ⚠ Le repli `ground_ego→pinhole` est
   **silencieux** jusqu'au 2026-09-05 (gap **G7**) ; depuis, chaque détection porte
   **`placement_source`** ∈ {`ground:homographie`, `ground:depth`, `pinhole`, `pinhole_relaxed`} et
   les compteurs sortent en console + `results_summary.placement_sources` — un placement mixte se
   COMPTE. Bbox coupée : mesure **dégradée** (`relaxed`) autorisée UNIQUEMENT pour prolonger une
   chaîne existante.
3. **Caméra → véhicule** : `cam_to_vehicle(yaw, mount)` — yaw de montage (défauts ±75°/0/180, surcharge
   `config.camera_yaw`), bras de levier (⚑ `mount_lever_arm`).
4. **Véhicule → monde** : `ego_to_world(pose navette)` — pose = `_shuttle_pose_at` : **interpolation
   linéaire** entre fixes (cap : interpolation **circulaire**), après levier d'antenne
   (⚑ `antenna_lever`). Fixes = `effective_gps_track` : **bruts par défaut**, filtrés Kalman+RTS
   si ⚑ `shuttle_filter` ON (calculé en tête de `_run_global_tracking`, §D.1).
5. **Association** plus-proche-voisin en monde : gate `3,5 m + 1,5 m/s·Δt`, trou max **2,5 s**,
   **verrou de chaîne** (un `track_id` caméra apparié garde son gid 4 s), vitesse de track EMA α=0,3,
   rejet > 15 m/s, dégradée : ratio < 0,7 et jamais de création.
6. **Recollement de tracklets** (stitching, trou ≤ 6 s, ≤ 2 s si < 1 m/s) : fin de A ajustée
   linéairement (2,5 s, en excluant 0,5 s de queue corrompue) → début de B à la position prédite.
7. **Stationnés** : ≥ 5 obs ∧ durée ≥ 4 s ∧ étalement < 6 m ∧ étalement/durée < 0,7 m/s ∧ **pas près
   d'une intersection** (`_near_intersection` — un arrêt au feu n'est pas un stationnement).
8. **Ancres** (stationnés) : position = **médiane** des observations ; cap = **consensus axial** du
   ratio l/h sur toute la vie du track (⚑ `anchor_heading`, `_ratio_heading_candidates` +
   `_axial_consensus` pic d'histogramme 5°) ; **prior de cluster** < 15 m (⚑ `heading_cluster`).
9. **Fantômes** (non-stationnés) : interpolation **monde** des trous ≤ 6 s, insérés dans les frames
   `front` (`predicted:true`, `vehicle_xy`, `world_en`, `dist_euclid_m`).
   **Depuis le 2026-09-29** (`reanchor_ghosts`, ⚑ `ghost_on_smoothed` ON) : interpolés entre les
   deux points LISSÉS qui encadrent le trou — ceux que l'affichage dessine — et non plus entre les
   positions brutes (saut au bord p90 2,19 → 0,46 m, p99 8,73 → 0,83 m, rejoué sur `4da52df3`) ;
   un fantôme tombé dans l'EMPRISE de la navette est retiré (155 sur 78 386).
10bis. **Marquages SAM3 en monde** (`marking_world`, 2026-09-29) : projection par la calibration 2a
   (puis DLT sous ⚑ `sam3_homography`), plus jamais à pitch 0° ; passages piétons calés sur le
   corridor (⚑ `marking_axis_snap`) — écart d'orientation au zébra de l'orthophoto 35° → 6°.
10ter. **Une boîte par véhicule et par image** (⚑ `same_camera_exclusion`, ON, 2026-09-29) : deux
   boîtes distinctes (IoU < 0,3) d'une même image d'une même caméra ne partagent plus un gid ;
   reflet couvrant > 90 % de l'image écarté quelle que soit sa confiance ; boîte coupée en bas ou sur
   un côté jamais projetée au sol. Rejoué : gids couvrant des objets distincts 46 181 → 446.
10. **Porte de famille de classe** (⚑ `class_family_gate`, ON, 2026-09-29) : un deux-roues n'est jamais
   relié à un quatre-roues ni à un piéton — ni au rattachement d'une nouvelle chaîne, ni au recollement
   (famille DOMINANTE du track, établie au-delà d'un seuil). Rejoué sur `4da52df3` : tracks mêlant deux
   familles 72 → 27, motos/vélos affichés « car » 1 458 → 543.
10. **Lissage Kalman + RTS** (`trajectory_smoother.smooth_track`, état `[x,y,vx,vy]`, vitesse constante,
    σa = 2,5, σm = 1,5) — **non-stationnés seulement, ≥ 5 obs, position seule (jamais le cap)** →
    `world_en` par détection.
11. **Classe stable** : vote pondéré par la confiance → `stable_class`.
12. **`placement_spread`** (brique pure `geometry.placement_metrics`) : RMS des positions des stationnés
    autour de leur barycentre — **la métrique A/B** (console + `results_summary`).

### B. Le chemin d'UNE bbox jusqu'à la carte — où chaque correction s'insère

```
bbox pixel (caméra native ~384×248)
 │  [distance]  H_classe·f_y/h_bbox  ·  ×dist_scale (⚑fov_dist_correction)  ·  EMA α=0,35 → vitesse/TTC
 ▼
ego caméra  (latéral = d·(bcx−cx)/f_x  |  OU projection sol ⚑auto_ground_calib / ⚑depth_estimation, 1<Y<40 m, repli pinhole SILENCIEUX)
 │  [véhicule]  rotation yaw montage  ·  + bras de levier (⚑mount_lever_arm)
 ▼
repère véhicule (origine centre arrière ; GPS ramené par levier d'antenne ⚑antenna_lever)
 │  [monde]  + pose navette : GPS BRUT interpolé linéairement, cap bearing-entre-fixes interpolé circulairement
 ▼
monde (est/nord local)
 │  [tracking]  association NN · stationné→ANCRE médiane · mobile→KALMAN+RTS (position)  · fantômes
 ▼
persisté : world_en | stationary_anchors | (rien pour les frames postérieures au dernier calcul)
 │  [affichage JS]  ① ancre  >  ② world_en  >  ③ RECONSTRUCTION par frame : EMA distance α=0,3 + EMA latéral α=0,3
 │                  cap objet : trace (EMA 0,25, MAJ si >0,8 m) ⊕ ratio bbox (⚑heading_ratio, poids (2−v)/2)
 │                  cap navette : moyenne circulaire ±2 fixes (JS seul)  ·  ortho ⚑ortho_correction (serveur ET JS depuis le 2026-09-28)
 ▼
mini-carte
```

Ce schéma dit **où** une erreur entre et **jusqu'où** elle se propage : tout ce qui est en amont
de « monde » est repris par le tracking ; tout ce qui touche la **pose navette** contamine
**toutes** les détections d'une même frame, et n'est corrigé nulle part.

### C. Inventaire EXHAUSTIF des LEVIERS de correction (43 relevés)

> C'est la liste que la « fusion de données » (§E) devra consommer. **Colonne ⚑** : `⚑ nom` = bascule
> déclarée dans `utils/features.py` ; `—` = codé en dur (un `if` ou une constante, **non comparable**
> A/B aujourd'hui) ; `param` = paramètre de fonction sans surface UI. **Colonne mesure** : la métrique
> objective qui permettrait de trancher — « aucune » veut dire que le levier n'a jamais été jugé que
> visuellement.

| # | levier | grandeur corrigée | source de données | où | ⚑ | état | mesure A/B |
|---|---|---|---|---|---|---|---|
| **Distance / vitesse (par caméra, étage ANALYSE et passe `distance`)** ||||||||
| 1 | pinhole hauteur de classe | distance | bbox + `CLASS_REAL_HEIGHT_M` | `distance_speed.pinhole_distance` | — | CÂBLÉ | référence de tout le reste ; ±20 % (jitter 1 px) |
| 2 | EMA α=0,35 + clamp de saut + régression 0,6 s + rejet > 130 km/h | vitesse rel., TTC | `distance_m` interne | `distance_speed.TrackKinematics` | — | CÂBLÉ | aucune |
| 3 | correction FOV V rétroactive `dist_scale = tan(used/2)/tan(réel/2)` | distance stockée | `config.fov_v_used` vs FOV réel | `prediction_adapter.camera_geometry` (+ miroir JS) | ⚑ `fov_dist_correction` ON | CÂBLÉ | ×3,6 latéral mesuré à l'audit 07-16 |
| 4 | focale **horizontale** réelle pour le latéral | latéral | `CAMERA_FOV_H` | `pinhole_ego` / JS 3206 | — | CÂBLÉ | compression ×1,6 corrigée (audit) |
| 5 | rejet bbox coupée (`x1 ≤ 8 ∨ x2 ≥ iw−8`) | latéral/cap | bbox | `pinhole_ego`, JS 3227 | — | CÂBLÉ | aucune |
| 6 | point de contact **masque** `seg_ground_px` | latéral | polygone de segmentation | `segmentation_bridge.mask_ground_point` → JS 3178 | — | CÂBLÉ si source segmentation | aucune |
| **Géométrie caméra → véhicule** ||||||||
| 7 | yaw de montage par caméra | latéral (sin Δyaw·d) | défauts rig + `config.camera_yaw` (bouton 🧭) ; MESURÉ par le mouvement connu (`known_motion_yaw`, contrôle caméra avant) | `camera_yaw_map` (+ miroir JS `camGeo.yaw`) | ⚑ `measured_camera_yaw` OFF (latérales seules) | CÂBLÉ | doublons de jonction 35 → 24, relais ratés 33 → 22 (A/B 2026-10-02, avec le champ cohérent) |
| 8 | bras de levier de montage `CAMERA_MOUNT` | position (4,5 m avant) | rig | `camera_geometry` | ⚑ `mount_lever_arm` ON | CÂBLÉ | aucune |
| 9 | levier d'antenne GPS (coin arrière droit, 1 m) | tout le repère | `config.gps_antenna` | `antenna_offset`, `shuttle_trajectory`, JS `antennaCorrect` | ⚑ `antenna_lever` ON | CÂBLÉ | 1,00 m mesuré |
| **Pose navette (étage EXTRACTION + consommation)** ||||||||
| 10 | cap = bearing entre fixes, **tenu** si < 0,30 m | cap ego | GPS brut | `ego_pose.annotate_gps_heading_speed` | — | CÂBLÉ | ±10-25° à basse vitesse (`§[2]`) — **source d'erreur angulaire dominante** |
| 11 | moyenne circulaire du cap sur ±2 fixes | cap ego (affichage) | `cachedGpsTrack.heading` | **JS seul** `index.js:2940`, `2998` | — | CÂBLÉ (JS) | aucune |
| 12 | interpolation **circulaire** du cap entre fixes | cap ego (calcul) | `shuttle_traj` | `_shuttle_pose_at` | — | CÂBLÉ | wrap 359→1° corrigé |
| 13 | interpolation **linéaire** de la position entre fixes (~2,7 s) | position ego | GPS brut | `_shuttle_pose_at`, JS | — | CÂBLÉ | aucune |
| 14 | synchro GPS↔vidéo `scale/offset` | temps | `.rec` | `extract_rtmaps_task` + réglage manuel | manuel | CÂBLÉ | aucune |
| 15 | **filtre de Kalman + RTS sur la navette**, cap dérivé de la vitesse lissée (tenu < 1 m/s) | position/vitesse/cap ego | `gps_track` | `driving.ego_trajectory_filter` (pur) → `ego_pose.compute_shuttle_filter` → `effective_gps_track` (serveur, 6 consommateurs) + `_applyShuttleFilter` (JS) | ⚑ `shuttle_filter` **OFF** | **LIVRÉ 2026-09-05** (était INEXISTANT le matin même) ; **accéléro en commande CÂBLÉ le 2026-09-11** (⚑ `imu_command`, défaut OFF — §D.4 ⑦ : +14,8 % à σa identique, +4,0 % net) ; ⚠ mesuré le 10/09 : ce filtre **ATTÉNUE l'accélération de ~35 %** (σ(dv/dt) 0,163 m/s² en sortie contre **0,246** au Doppler) — 1ʳᵉ mesure objective sur `σa = 0,8`, et le témoin du ⑦ montre que le baisser SEUL dégrade | rapport : déplacement RMS, écart de cap médian, part tenue ; puis `placement_spread` OFF/ON |
| 16 | **fusion accéléromètre + GPS** | position/vitesse ego | `session.imu_track` (stocké) | **nulle part** — `EgoPose.accel` assigné jamais relu ; `profile.use_imu` (défaut True) **0 consommateur** | — | **DÉCLARÉ-MORT** depuis 2026-07-09 — mais **le verrou est levé le 2026-09-10** : les axes sont MESURÉS (§D.4) et le résidu de `ax` vaut **0,20 m/s²** contre `σa = 0,8` du Kalman, soit **4× mieux** → **consommé depuis le 2026-09-11** comme COMMANDE du filtre navette (⚑ `imu_command`, OFF, §D.4 ⑦ ; `ego_pose.py:270`, `:339`) ; `profile.use_imu` reste sans effet (seule occurrence `models.py:228`, noté le 2026-10-31) | résidu vs σa ; dérive à l'intégration (§D.4) |
| **Position au sol (l'ANGLE)** ||||||||
| 17 | homographie sol par **DLT sur passage piéton SAM3** (« ancienne voie ») | distance/latéral (`ground_xy`, `dist_*_m`) | polygone `crossing` + dimensions FR | `calibration.homography_from_quad` ← `tasks._calibrate_from_crossing_polygons` → `camera.ground_homography` ; appliqué par `GroundProjector.distances_for_bbox` dans l'analyse | ⚑ `sam3_homography` **ON** (depuis 2026-09-05) ∧ `profile.geometry_enabled` (défaut False, forcé True par la calibration SAM3 — désormais annoncé en console) | **COMMUTABLE** — prouvée biaisée (#546, #537), ON = historique ; OFF coupe les 3 consommateurs sans toucher au profil (§D.2) | RMS de reprojection du quad seulement |
| 18 | pitch/hauteur auto par **étalement des stationnés** (2a) | angle → position | stationnés d'un run précédent + `distance_m` + ego GPS (ancre) | `homography_estimator.estimate_camera/store_ground_calib` → `ground_projector_for` → `ground_ego` | ⚑ `auto_ground_calib` **OFF** | ⚑ OFF ; garde-fous : ≥ 6 objets, étalement ≤ 2,5 m ; **repli pinhole silencieux (G7)** | `placement_spread` ; désaccord 14,55 → 3,05 m (caméra avant) |
| 19 | plan de sol par **profondeur monoculaire** (Depth Pro, RANSAC) | angle → position | `DepthFrame` + `road_mask` | `depth_estimator.estimate_ground_plane_ph` → `store_ground_calib(seed)` | ⚑ `depth_estimation` **OFF** | exécuté 2026-09-28 : **4/4 plans rejetés** (h 0,04–1,1 m, pitch −12…+6,5°) → repli homographie | `placement_spread` (même scoring que 18) — non atteint |
| 20 | **cross-check** distance profondeur ↔ pinhole ↔ homographie | (contrôle) | `depth_distance_m` | `depth_estimator.depth_distance_report` | ⚑ `depth_estimation` | MESURE SEULE, exécuté 2026-09-28 | désaccord médian profondeur↔pinhole **10,57 m**, ↔homographie 5,08 m |
| 21 | recalage **absolu** ortho 2b (SAM3 sur orthophoto IGN vs crossings caméra) | position absolue | tuiles WMTS z19 + `intersection_markings` | `ortho_markings` → `compute_ortho_recalage_task` | bouton | MESURE SEULE | offset par intersection (2,93 E / 4,2 N m mesurés) |
| 22 | **correction** de trajectoire par ancres ortho, biais caméra écarté, atténuée par masque de ciel BD TOPO | position GPS | `results_summary.ortho_correction` + `geo.ign_vector.sky_mask` | `driving.trajectory_offset` (pur) → `compute_ortho_correction_task` ; **appliqué côté serveur** (`ego_pose.effective_gps_track`, `utils/ego_pose.py:408`, depuis le 2026-09-28) **ET côté JS** (`_applyOrthoCorrection` au point d'ingestion de la trace) — corrigé le 2026-10-31 (« côté JS » seul) | ⚑ `ortho_correction` **OFF** | ⚑ OFF | rapport chiffré (décalage moyen/max, atténuation) |
| **Tracking 360° (étage CALCUL)** ||||||||
| 23 | filtre artefacts **cinématique** (bbox fixe ≥ 10 s, navette ≥ 8 m) + reflet géant | faux positifs | bbox + trajectoire navette | `artifact_filter` | ⚑ `artifact_filter` ON | CÂBLÉ | 91 artefacts marqués (run 07-19) |
| 24 | association NN gate croissant `3,5 + 1,5·Δt` m, trou 2,5 s | identité | positions monde | `annotate_global_tracks` | param | CÂBLÉ | aucune (hand-off qualitatif) |
| 25 | **verrou de chaîne** (4 s) | identité | `(caméra, track_id)` | idem | — | CÂBLÉ | 6 gids → 1 sur #166 (audit) |
| 26 | vitesse de track EMA α=0,3 + rejet > 15 m/s | prédiction de gate | positions | idem | — | CÂBLÉ | aucune |
| 27 | mesure **dégradée** (bbox coupée) pour prolonger seulement | continuité au dépassement | bbox | idem | — | CÂBLÉ | G432 (qualitatif) |
| 28 | recollement de tracklets (≤ 6 s ; ≤ 2 s si lent) | identité | extrémités ajustées | idem | — | CÂBLÉ | aucune |
| 29 | qualification **stationné** (≥ 5 obs, ≥ 4 s, < 6 m, < 0,7 m/s, hors intersection) | statique/mobile | `track_hist` | idem | param `spread_max_m` | CÂBLÉ | aucune ; **un garé PRÈS d'une intersection n'est jamais stationné** |
| 30 | **ancre** = médiane des positions | position des garés | `track_hist` | idem | — (structurel) | CÂBLÉ | `placement_spread` (mesure la dispersion qu'elle résume) |
| 31 | cap serveur par **consensus axial** du ratio l/h | cap des garés | bbox non coupées + **cap navette** | `_ratio_heading_candidates`, `_axial_consensus` | ⚑ `anchor_heading` ON | CÂBLÉ | 31/31 ancres avec cap (07-19) |
| 32 | **prior de cluster** (voisins < 15 m, soi ×2) | cap des garés | ancres voisines | idem | ⚑ `heading_cluster` ON | CÂBLÉ | aucune |
| 33 | **fantômes** interpolés en monde (trous ≤ 6 s) | continuité | `track_hist` | idem | — (affichage : bouton Prédiction) | CÂBLÉ | trou G242 comblé (18 fantômes) |
| 34 | **Kalman + RTS** (σa 2,5 / σm 1,5, vitesse constante) | position des **mobiles** | `track_hist` | `trajectory_smoother.smooth_track` → `world_en` | — | CÂBLÉ — **exclut les stationnés, position seule** | aucune |
| 35 | classe stable (vote pondéré) | gabarit | `class_name`×`confidence` | idem | — | CÂBLÉ | aucune |
| **Affichage (JS, repli ③ et cap)** ||||||||
| 36 | **EMA distance α=0,3** en repli ③ | distance affichée | `distance_m` | `index.js` (bloc `topDownDist`) | ⚑ `display_ema` **ON** (depuis 2026-09-05, live) | COMMUTABLE — ⚠ **retard de phase**, hypothèse §D.3 testable en direct | à l'œil + `placement_spread` inchangé (affichage seul) |
| 37 | EMA latéral α=0,3 en repli ③ | latéral affiché | `bcx` | `index.js` (bloc `topDownLat`) | ⚑ `display_ema` ON | COMMUTABLE | idem |
| 38 | zone fiable `0 < Y ≤ 60 ∧ |X| ≤ 25` (repli ③ seul) | faux positifs lointains | position ego | `index.js:3218` | — | CÂBLÉ (JS) | aucune |
| 39 | cap objet = direction de trace, EMA 0,25, MAJ si déplacement > 0,8 m, **figé** si stationné | cap des mobiles | trail lat/lon | `index.js:3292-3310` | — | CÂBLÉ (JS) | aucune |
| 40 | cap **ratio de bbox** fondu avec la trace, poids `(2−v)/2` | cap des lents | bbox + cap navette | `index.js:3325-3390` | ⚑ `heading_ratio` ON | CÂBLÉ (JS) | aucune ; limite : écrête ~68° |
| 41 | interpolation des marquages SAM3 entre keyframes | rendu marquages | `sam3_marking` | `index.js:2045-2128` | ⚑ `sam3_interp` ON | CÂBLÉ (JS) | aucune |
| **Structure & indicateurs** ||||||||
| 42 | branches apprises du trafic (rectitude, ≥ 4 véh., span ≥ 14 m) / marquages SAM3 agrégés en monde (2-12 m) | géométrie d'intersection | `world_en` / `sam3_marking` + `GroundProjector` (`ground_homography` **si présent**, sinon pitch 0) | `intersection_branches`, `marking_world` | ⚑ `learned_branches`, ⚑ `world_markings` ON | CÂBLÉ ; **aucune vérité terrain** (→ `geo.osm_control_nodes`, 2026-09-04) | aucune |
| 43 | moyenne glissante 5 pts + extrapolation `speed_accel`\|`kalman` + SAT | TTC/PET | trajectoires monde | `prediction_adapter.smooth_trajectory`, `ttc_pet_shuttle_object`, `kinematics.extrapolation` | param `method` — ⚠ **AUCUN APPELANT ne le pose** | **`speed_accel` CÂBLÉ · `kalman` INATTEIGNABLE** (`tasks.py:3182` appelle `annotate_prediction_indicators(session)` sans `method`) — mesuré 2026-09-11, §D.5 → **atteignable depuis le 2026-09-12** via ⚑ `prediction_kalman` (`utils/features.py:421`) | aucune |

**Déclaré, jamais implémenté** : ⚑ `track_speed_unified` (défaut OFF, 0 consommateur — le CHANGELOG le dit).
→ *Construit le 2026-12-19 pour l'affichage (portée `live`) : table des bascules et « Autres limites connues » 1.*
**Non câblé, mesurable** : `geometry.ego_rotation` (rotation caméra par flux de points, 2026-09-04) —
la seule 2ᵉ source de cap possible (levier 10 n'a aucun contradicteur) ; `geo.osm_control_nodes` —
la seule vérité terrain possible pour le levier 42.

**Ce que la liste révèle, en trois lignes.** (i) **13 des 43 leviers sont déclarés en ⚑**, les
30 autres sont des constantes : ils ne se comparent pas. (ii) **Un seul levier touche la pose
navette** (le 11, en JS, sur le cap seul) alors que le §B montre qu'elle contamine tout. (iii) **Un
seul chiffre A/B existe** (`placement_spread`) et il juge une configuration ENTIÈRE, jamais un
levier isolé — c'est ce que §E doit changer.

### D. Trois affirmations RÉFUTÉES par la lecture (la doc disait plus que le code)

**D.1 — « Fusion IMU + GPS pour l'ego-pose »** (`Décisions actées §7`, schéma du design, `ego_pose.py`
en-tête « GPS + accéléromètre (fallback) ») : **JAMAIS FAITE.** L'accéléromètre est parsé (3 CSV
→ `{ts,ax,ay,az}` en g), stocké (`session.imu_track`), annoncé en console — et **aucune ligne ne le
lit**. `EgoPose.__init__` l'assigne à `self.accel`, aucune méthode ne s'en sert. `profile.use_imu`
(défaut True, libellé « Fusionner l'accélérométrie… ») est une case UI **sans effet**. Le Kalman+RTS
n'a **jamais** été appliqué à la navette : un seul appelant, sur les objets mobiles, position seule.
La navette roule sur GPS brut interpolé linéairement. *Conséquence : avant tout re-câblage, savoir
que c'est un TROU et pas une régression — rien n'a été retiré.*
→ **Ce trou n'est plus un trou d'IGNORANCE depuis le 2026-09-10** : les axes sont mesurés et le
résidu de l'accéléromètre est chiffré (**§D.4**). Ce qui reste à faire est du CÂBLAGE, plus une
question ouverte. → câblé le 2026-09-11 (⚑ `imu_command`, OFF, §D.4 ⑦ — noté le 2026-10-31).

**Asymétrie à connaître** : le seul lissage du cap navette (moyenne circulaire ±2 fixes) vit dans le
JS, donc ne sert que le repli d'affichage ③ ; tout ce que le SERVEUR calcule (`world_en`, ancres,
TTC/PET, calibration 2a) hérite du cap brut à ±10-25°. Le chemin le mieux corrigé est le chemin de
secours. ⚠ Aucun ⚑ ne porte sur la pose navette (vérifié `features.py` : 14 bascules, zéro sur le
GPS) — c'est le premier trou à combler, derrière un ⚑ `shuttle_filter`.

**D.2 — « Ancienne voie (homographie SAM3) débranchée »** (`§[4]`) : **CONDITIONNÉE, pas débranchée.**
`process_session_task` l'applique dès que `profile.geometry_enabled ∧ camera.ground_homography`
(l. 1274-1292, 1383-1392) et écrit `distance_source='homography'`. Or la calibration SAM3
(`_calibrate_from_crossing_polygons`, `tasks.py:2533`, forçage l. 2592-2594) **force `geometry_enabled=True`** et
`analyze_sam3_only_task` l'appelle avec `calibrate`. `marking_world._projector_for` l'utilise
**sans condition** dès que `ground_homography` existe (`calibrated:true`), et `lane_estimator` en
dépend. Une session qui a lancé « Calib. SAM3 » remet donc en service une voie **prouvée biaisée**
(#546 inversion de signe, #537 profondeur non monotone).
*Périmètre RÉEL de l'impact (corrigé 2026-09-05 — la 1ʳᵉ rédaction disait « le tracker ne
l'ignore pas », c'était FAUX) : `multicam_tracker` lit `config.ground_calib` (2a) et `pinhole_ego`,
jamais `camera.ground_homography` ni `ground_xy` ; le JS ne lit `ground_xy` que si `distance_m`
est absent (l. 3215). Les consommateurs effectifs sont : l'analyse (écrit `ground_xy`/`dist_*_m`,
exploités par le seul export), **`marking_world`** (position des MARQUAGES sur la carte) et
**`lane_estimator`** (largeur de voie). Impact réel mais ÉTROIT : marquages et gabarit, pas les
véhicules.* Le switch que l'utilisateur connaît, ⚑ `auto_ground_calib`, porte sur 2a et est câblé
de bout en bout — pas sur cette voie, qui n'avait AUCUN ⚑ (gouvernée par `profile.geometry_enabled`).
→ **Comblé le même jour : ⚑ `sam3_homography` (ON = historique)** gate les 3 consommateurs
(analyse, `marking_world`, `lane_estimator`) sans toucher au profil ; le forçage de
`geometry_enabled` par la calibration SAM3 reste (le retirer changerait le comportement) mais
il est désormais **annoncé en console**.

**D.3 — Les garés qui « suivent la navette puis se décrochent » (constat Fabien 2026-09-05) —
HYPOTHÈSE, à mesurer.** En repli ③ (frames postérieures au dernier calcul, OU véhicule non
qualifié stationné — cf. levier 29, notamment **près d'une intersection**), la distance affichée est
une **EMA α=0,3** (levier 36). Une EMA échange du jitter contre du **retard de phase** : pour un
garé que la navette approche, la distance lissée reste trop grande → l'objet est posé trop loin
devant → il **avance avec la navette**, plus lentement ; quand elle ralentit ou le dépasse, l'EMA
rattrape → il **se stabilise**. Phénoménologie identique au constat ; l'état **mixte** (certains
fixes, d'autres qui dérivent) = hiérarchie ① ancre / ② `world_en` / ③ repli. **Test objectif, sans
GPU** : relever les gids qui dérivent, vérifier s'ils ont une ancre ou un `world_en`. Tous en ③ ⇒
confirmé. **Depuis le 2026-09-05 le test se fait aussi EN DIRECT** : ⚑ `display_ema` (live) coupe
l'EMA sans recalcul — si la dérive cesse (au prix du jitter), la cause est le lissage d'affichage ;
si elle persiste, elle vient de la pose ou du placement (→ ⚑ `shuttle_filter`, `placement_source`). *Le Kalman+RTS a été écrit « sans retard de phase » précisément pour remplacer ça — mais
il ne s'applique qu'après calcul, et jamais aux stationnés.*

#### ⭐ D.3 — LE VOLET OBJECTIF JOUÉ SUR DONNÉES RÉELLES (2026-09-09, session P97 `4da52df3`)

Le protocole prévoyait « relever les gids qui dérivent, vérifier s'ils ont une ancre ou un
`world_en` ; **tous en ③ ⇒ confirmé** ». Fait, en lecture seule, sans GPU ni navigateur —
1 209 155 détections, 655 843 suivies, **4352 gids**. Trois mesures, et **deux réfutations** :

| relevé | mesure |
|---|---|
| ① ancre / ② `world_en` / ③ repli | **77** / **3902** / **373** gids |
| immobiles (étalement ≤ 2,5 m) NON ancrés, ≥ 5 positions | **1142**, dont **970 véhicules** |
| étalement MÉDIAN : immobiles non ancrés ↔ ancrés | **1,22 m** ↔ **1,79 m** |

**① La forme absolue de l'hypothèse est FAUSSE** : 90 % des gids portent un `world_en`, on n'est
donc pas « tous en ③ ». **② Mais le mécanisme est confirmé par une voie plus forte** : 970
véhicules sont immobiles — *mieux* immobiles que ceux qui reçoivent une ancre — et **aucun n'en
reçoit**, donc tous sont rejoués frame par frame, donc soumis à l'EMA du levier 36.

**③ 🔴 RECTIFICATION DU MÊME JOUR — ce qui suivait ici était FAUX, et l'erreur vaut d'être
gardée.** J'avais écrit « 86 % des garés échappent à la qualification parce qu'ils sont vus
moins de 4 s », en reproduisant le filtre sur 858 « candidats ». **Fabien a demandé : « es-tu
sûr de ce que tu avances ? »** — non, et voici pourquoi.

*Le biais* : j'avais sélectionné ces candidats par un **étalement < 6 m**, calculé sur les
`world_en` PERSISTÉS. Or (a) ce champ est la position **LISSÉE** (Kalman+RTS,
`multicam_tracker.py:1873-1884`), pas celle que le filtre juge — il travaille sur `track_hist`,
BRUT ; (b) il n'est **pas écrit du tout** pour les stationnés ni pour les tracks < 5
observations ; (c) surtout, **un track court a mécaniquement un faible étalement**. J'ai donc
sur-sélectionné les tracks courts, puis « découvert » qu'ils étaient courts. *Une sélection
circulaire fait dire n'importe quoi à un comptage pourtant juste* — même famille que « un relevé
par motif oriente, il ne conclut pas », une strate plus bas. (Le temps aussi était faux de 4 % :
le tracker calcule `t = fn/fps * scale + off`, scale = 0,95996 ; je lisais `fn/fps` nu.)

*La mesure REFAITE sur des grandeurs qui ne dépendent d'AUCUN placement* — nombre
d'observations et durée (scale appliqué), les deux seuls critères non positionnels du filtre :

| grandeur | mesure |
|---|---|
| véhicules suivis | **3887** |
| ≥ 5 observations | 3478 (89,5 %) |
| vus ≥ 4 s | 2125 (54,7 %) |
| **RECEVABLES** (les deux) | **2114 (54,4 %)** — plafond absolu du filtre |
| **effectivement ANCRÉS** | **55** |

**→ 97,4 % des véhicules RECEVABLES ne sont pas qualifiés stationnés.** Ce n'est donc PAS la
durée qui élimine : ce sont les critères de POSITION (étalement < 6 m, étalement/durée
< 0,7 m/s) ou l'exclusion d'intersection. **Lequel exactement est INDÉTERMINABLE depuis le
persisté** — il faudrait instrumenter le tracker ou relire `track_hist` pendant un run.

#### 🔴 LA MESURE FAITE PAR LE CODE LUI-MÊME (2026-09-09, demande de Fabien)

*« Tu ne peux pas regarder directement ce que fait le code plutôt que de supposer ? Le pipeline
de traitement existe, les fonctions existent. »* — et il avait raison une seconde fois : les deux
passes ci-dessus faisaient de l'ARCHÉOLOGIE sur des positions persistées (lissées, partielles,
issues d'un run ancien) là où `annotate_global_tracks` est une fonction **CPU, rejouable**.
Le filtre a donc été **instrumenté** (`stationary_rejects`, compté DANS la boucle, sur les
positions BRUTES de `track_hist`) puis la fonction **exécutée sur la session réelle, écritures
neutralisées** (`DetectionFrame.save`/`AnalysisSession.save` remplacés — 237 318 tentatives
bloquées, base intacte), 94 s de calcul.

| porte de sortie du filtre | candidats | part |
|---|---|---|
| **étalement ≥ 6 m** (`trop_etale`) | **1904** | **45,4 %** |
| **vu moins de 4 s** | **1609** | **38,4 %** |
| moins de 5 observations | 555 | 13,2 % |
| **RETENU** | **77** | **1,8 %** |
| étalement/durée ≥ 0,7 m/s | 33 | 0,8 % |
| près d'une intersection | 12 | 0,3 % |

**Le verdict, enfin établi.** ① La cause DOMINANTE est l'**étalement** (45,4 %) — et c'est le
fait le plus lourd de tout ce §D.3 : *le filtre exige une précision de placement que la chaîne
ne fournit pas*. Un garé vu à 20 m avec le pinhole à ±20 % (levier 1) s'étale mécaniquement de
plusieurs mètres ; le seuil de 6 m mesure donc le BRUIT DE PLACEMENT autant que le mouvement de
l'objet. ② La brièveté pèse tout de même **51,6 %** au total (durée + nombre de vues) — ma
première conclusion la surestimait à 86 %, la seconde la déclarait négligeable : les deux
étaient fausses, la réalité est que **deux causes massives coexistent**. ③ L'exclusion
d'intersection est **négligeable (0,3 %)**, ce que §C laissait croire déterminant.

Relevés du même run, jamais mesurés jusqu'ici sur données réelles : `placement_spread` des
retenus = **0,85 m** (RMS médian, 77 tracks) ; **sources de placement** (G7 enfin compté) =
`ground:homographie` 264 281 · `pinhole` 252 278 · `pinhole_relaxed` 56 751 — soit **46 % de
pinhole et 10 % de repli dégradé** dans ce que l'on croit lire comme « projection sol ».

⚠ Le tracker rend **5210** tracks globaux là où la base en porte 4352 : les données persistées
viennent bien d'un autre run — d'où l'inanité des deux mesures externes.

*Et la question de Fabien, mesurée* : le taux de recevabilité reste plat (49-70 %) quelle que
soit la vitesse de la navette, mais la **durée médiane d'un track passe de 4,6 s à l'arrêt à
11,5 s entre 20 et 25 km/h**. Un seuil en secondes mêle donc la scène et le mouvement porteur —
et il est **en dur, invisible de l'interface** (`spread_max_m` est un argument, les 4 s et les
5 observations sont écrites dans le corps de la fonction).

**Le verdict de Fabien est le bon, et il est plus large que mon diagnostic** : dans une session
urbaine où la navette est à l'arrêt **77 % du temps** (mesuré sur les 24 143 fixes), **55 garés
reconnus sur 3887 véhicules — le filtre des garés n'a jamais fonctionné**. Ce qui reste vrai de
mon analyse : les non-ancrés sont rejoués frame par frame, donc soumis à l'EMA du levier 36, et
une EMA α=0,3 ne converge pas sur un objet vu quelques secondes.

🔴 **Chantier, pas réglage** (arbitrage Fabien, 2026-09-09) : « un garé se remarque uniquement
sur un ENSEMBLE d'images successives, non image par image ». Le seuil de 4 s n'est pas non plus
à baisser tel quel — le commentaire du code (2026-07-17) dit qu'il a été posé pour cesser de
marquer « garés » des véhicules ROULANTS vus brièvement (10 km/h × 1,5 s = 4 m < 6 m). Il faut
une autre grandeur que la durée : vitesse RELATIVE mesurée, ou cohérence de la position monde
entre observations — et le paramètre doit devenir RÉGLABLE.

#### ⭐ D.3 bis — LES GRANDEURS CANDIDATES, MESURÉES (2026-09-11) : le croisement qui tranche

Le verdict du 09/09 (« à REFAIRE, pas à régler ; il faut une autre grandeur ») ne disait pas
LAQUELLE. Quatre candidates ont donc été calculées pour chaque track (`track_descriptors`,
fonction pure extraite pour cela), et la population qui atteint la décision (**3635** tracks
≥ 5 obs) rejouée écritures neutralisées (**237 318** bloquées, base intacte) :

| candidate | ce qu'elle mesure | verdict MESURÉ |
|---|---|---|
| `spread_first` | distance max à la 1ʳᵉ observation — **ce que le filtre utilise** | continuum, **37,8 % au-delà de 20 m** ; aucun mode |
| `spread_robuste` | p90 des distances à la position médiane | continuum décroissant, médiane 6,8 m ; aucun mode |
| `pas_median` | vitesse médiane entre observations consécutives | **inutilisable : médiane 7,3 m/s (26 km/h)** pour des candidats « garés » — elle mesure le JITTER DE PLACEMENT, pas le mouvement (0,7 m de bruit à 10 fps = 7 m/s) |
| ⭐ `net_sur_chemin` | déplacement net / longueur du chemin, **sans dimension** | **seule bimodale** : mode à ~0 (**20,5 %** sous 0,05) ET remontée à ~0,95 (6,4 %, contre 2,8-3,6 % avant) |

**Et le croisement avec la porte de sortie actuelle est le fait qui décide :**

| porte du filtre ACTUEL | n | `net_sur_chemin` p25 · **p50** · p75 |
|---|---|---|
| `trop_etale` | **1904** | 0,034 · **0,118** · 0,329 |
| `retenu` | 77 | 0,056 · **0,127** · 0,314 |
| `trop_rapide` | 33 | 0,037 · **0,100** · 0,308 |
| `pres_intersection` | 12 | 0,011 · **0,114** · 0,195 |
| `vu_moins_de_4s` | 1609 | 0,238 · **0,521** · 0,846 |

🔴 **Les 1904 tracks écartés pour « trop étalés » sont INDISCERNABLES des 77 retenus** par la
grandeur sans dimension (0,118 contre 0,127). *La porte qui écarte 45 % des candidats rejette
une population qui se comporte exactement comme celle qu'elle garde* — ce que la mesure du
09/09 laissait présager (l'étalement mesure le bruit de placement) est ici **établi par
comparaison directe**, et non plus déduit.

⚠ **Et la même mesure RÉHABILITE le seuil de durée**, que j'aurais volontiers accusé avec le
reste : ce qu'il écarte est nettement plus mobile (p50 = **0,521** contre 0,118-0,127 partout
ailleurs). *Les deux gardes du filtre ne se valent pas : l'une trie, l'autre non.*

#### 🔴 RECTIFICATION LE JOUR MÊME — la candidate est RÉFUTÉE, et mon inférence était fautive

> La rédaction initiale de ce § concluait : *« remplacer la porte d'étalement par un seuil sur
> `net_sur_chemin` ; un seuil à 0,25 retiendrait ~1250 tracks au lieu de 77 »*. **Les deux
> moitiés sont fausses**, et c'est la mise à l'épreuve qui l'a montré — pas une relecture.

**① Le « ~1250 » était une extrapolation, pas une mesure.** Exécuté : le seuil à 0,25 rend
**143** retenus, pas 1250. Les 1904 écartés par l'étalement ne deviennent pas des retenus —
**1216 d'entre eux sont repris par la porte `trop_rapide`**, qui calcule `spread_first / durée`.
*J'avais remplacé une porte en laissant LA MÊME GRANDEUR agir dans la suivante* : il n'y avait
pas « un seul facteur changé », contrairement à ce que le commentaire du code annonçait.

| config | <5 obs | <4 s | trop_étalé | **trop_rapide** | inter. | **retenus** |
|---|---|---|---|---|---|---|
| actuel (étalement 6 m) | 555 | 1609 | **1904** | 33 | 12 | **77** |
| `net_sur_chemin ≥ 0,25` | 555 | 1609 | 637 | **1216** | 30 | **143** |

**② `placement_spread` NE PEUT PAS arbitrer ce chantier — c'est une circularité.** Il passe de
0,855 à 2,308 m, ce qui se lit volontiers « on a laissé entrer des mobiles ». Mais il mesure la
dispersion des positions monde, *c'est-à-dire le bruit de placement* — l'effet même qu'on
étudie. Un garé vu à 20 m avec le pinhole à ±20 % disperse de plusieurs mètres **sans bouger**.
*Juger un filtre « bruit de placement » avec une métrique faite de bruit de placement ne
conclut rien.*

**③ L'arbitre INDÉPENDANT : la distance à la navette.** Si les retenus supplémentaires étaient
des garés mal placés, ils seraient plus LOIN (là où le placement est mauvais). Mesuré :

| population | n | distance navette (méd.) | `rms` méd. | obs. méd. |
|---|---|---|---|---|
| les 77 actuels | 77 | **2,7 m** | 0,85 m | 101 |
| les 89 **supplémentaires** | 89 | **2,4 m** | **3,32 m** | 342 |

**À distance égale — plus près, même — ils dispersent 4× plus.** Ce ne sont donc pas des garés
mal placés. Et le critère fait **perdre 23 des 77 actuels** (54 communs seulement).

**④ Ce que ça change à la lecture du croisement.** « Les 1904 écartés sont indiscernables des
77 retenus par `net_sur_chemin` » reste VRAI ; l'inférence que j'en tirais (« donc la porte
d'étalement rejette de vrais garés ») ne l'est pas. L'explication plus parcimonieuse, et
soutenue par ③, est que **`net_sur_chemin` ne discrimine pas** — deux populations y ont la
même valeur parce que la grandeur est muette, pas parce qu'elles sont de même nature.
⭐ *Deux groupes qui se ressemblent selon une grandeur peuvent aussi bien dire que la GRANDEUR
est aveugle que qu'ils sont SEMBLABLES. Sans une troisième mesure, indépendante, les deux
lectures sont ouvertes — et j'ai publié la plus flatteuse pour mon hypothèse.*

**Ce qui reste acquis** : la porte d'étalement écarte 45,4 % des candidats ; la porte de durée,
elle, sépare quelque chose (p50 0,52 contre 0,12) ; `pas_median` est inutilisable ;
`net_sur_chemin` est réfutée comme discriminante ; et `placement_spread` est disqualifié comme
arbitre de CE chantier.

**Piste suivante, dictée par le symptôme d'origine** (§D.3, constat Fabien : *« les garés
suivent la navette puis se décrochent »*) : un garé a une position monde CONSTANTE pendant que
la navette bouge. Un track dont la position apparente se déplace **avec** la navette est un
artefact de placement, pas un mobile. La corrélation entre le déplacement apparent du track et
celui de la navette est sans dimension, indépendante de l'échelle du bruit — et elle vise
exactement ce qui a été OBSERVÉ à l'écran. À mesurer, pas à croire.

#### D.3 ter — LA PISTE MESURÉE : le déplacement contre le chemin de la navette (2026-10-13)

Constat de Fabien : *« des véhicules hors des 30 m et hors des voies continuent à bouger
légèrement et à apparaître malgré "garés masqués" »*. Sous ⚑ `parked_off_road`, la porte qui les
écarte est la garde de mouvement (⚑ `parked_motion_guard` : ≥ 5 m ET ≥ 0,5 m/s entre médianes du
premier et du dernier tiers) — 959 des 1714 « hors voies » au calcul de 11h34, contre 387 retenus.
La règle juge déjà la position MÉDIANE contre l'emprise IGN (l'idée « barycentre hors voie » de
Fabien est en place depuis le 30/09) : c'est la garde d'après qui prend la dérive pour un trajet.

Mesure (rejeu de `annotate_global_tracks`, écritures neutralisées, `parked_motion_stats`) — part
= déplacement robuste / chemin de la navette entre les deux mêmes instants :

| porte | n | déplacement p50 | vitesse p50 | part p25 / p50 / p75 |
|---|---|---|---|---|
| retenu | 416 | 1,6 m | 0,01 m/s | 0,0002 / 0,014 / 0,22 |
| en mouvement | 867 | 10,7 m | 1,7 m/s | 0,38 / 0,61 / 1,29 |
| avance | 68 | 57 m | 11 m/s | 21 / 179 / 284 |

**La part n'est PAS bimodale chez les « en mouvement »** : elle croît continûment avec le
déplacement (5-8 m : p50 0,41 ; 8-12 m : 0,52 ; 12-20 m : 0,77 ; 20-40 m : 1,64). Aucun seuil ne
sépare proprement la dérive d'un vrai mobile lent ; 0,5 est un compromis, pas une frontière.

⚑ `parked_motion_vs_shuttle` (OFF par défaut) : mobile seulement si, EN PLUS, déplacement > 0,5 ×
chemin de la navette ; la pose longue choisit ses fragments de même. Rejeu ON contre OFF sur
`4da52df3` : en mouvement 867 → 534, garés 416 → 508 objets, fragments réunis 584 → 1076 (pose
longue : 332 → 446 objets) — **mais garés en double (ancres < 2 m) 111 → 243**. Le gain en objets
est modeste parce que des fragments se réunissent ; le doublement des « garés en double » est le
coût à juger à l'œil (un même garé laissé en deux ancres, ou deux voisins réellement proches ?).
Le résumé garde désormais, par véhicule hors voies, sa porte, son déplacement, sa vitesse et le
chemin de la navette (`parked_motion_by_gid`) : « pourquoi CE G… n'est pas garé » se lit.

**Règles durcies le même jour (décision de Fabien : « 5 m sur la durée de passage de la navette,
hors voie, c'est un garé » ; « on ne prend pas de risque » — un mobile réel a un déplacement qui
le trahit, un véhicule qui attend au carrefour est exclu par le rayon d'intersection).** La garde
exigeait déjà ≥ 0,5 m/s (1,8 km/h) ; 524 des 867 « en mouvement » allaient à moins de 2 m/s.
⚑ `parked_speed_floor` (ON par défaut) porte le plancher à **2 m/s** (≈ 7 km/h) ; rayon « garés »
du profil 4 posé à **15 m** sur ses deux intersections. Rejeu sans écriture (⚑ contre la navette
OFF) : en mouvement 867 → **372**, près d'une intersection 301 → **126**, garés 416 → **643**
objets (pose longue : 491 objets, 1246 fragments réunis) — **mais garés en double 111 → 333** :
c'est le défaut suivant (des morceaux d'un même garé laissés à 1,5-2 m, ou vus ensemble comme
deux boîtes). ⚠ Le test « près d'une intersection » porte sur CHAQUE position du track, pas sur
sa médiane : avec la dérive, la zone réellement exclue dépasse le cercle dessiné.
→ **Tranché le 2026-10-28 (décision de Fabien)** : ⚑ `parked_intersection_median` (ON, un tracking
antérieur compte pour l'ancienne règle) juge sur la position MÉDIANE, celle où le garé est dessiné —
la zone exclue est le cercle. Rejeu sans écriture : près d'une intersection 140 → **50**, garés
661 → **703**, en mouvement 439 → 487 (la garde suivante reprend 48 des 90 libérés), référence de
calibration inchangée (116), suspects de doublon 35 → 41.
→ **⚑ `parked_motion_vs_shuttle` remesurée le 2026-10-28** (question de Fabien : la laisser décochée ?),
sur les réglages du jour (plancher 2 m/s, médiane, garés en double réunis) — rejeu sans écriture OFF →
ON : garés **667 → 667** ; la garde de mouvement elle-même ne libère presque plus rien (au seuil 0,5 du
chemin de la navette, 575 des 579 « en mouvement » absolus le restent : le plancher de vitesse a fait
son travail). Son effet passe par la pose longue (fragments candidats 2446 → 2375, en mouvement 487 →
382 par d'autres découpages) : référence de calibration 108 → 126, étalement moyen 1,168 → 1,141 m ;
suspects de doublon restants 5 → 9. Laissée OFF : rien de gagné sur les garés.

**Garés en double, par nature (2026-10-28, GO de Fabien).** Une paire de garés à moins de 2 m n'est
pas forcément un objet compté deux fois. Rejeu sans écriture sur `4da52df3`, 336 paires :
146 vues comme deux boîtes d'une même image (deux voitures côte à côte, rapprochées par le placement),
155 jamais vues au même passage (observations les plus proches à plus d'une minute ; un garé n'est
dessiné qu'aux images où il est détecté : jamais affichés ensemble), et **35 suspects** — vus au même
instant par deux caméras (5), ou au même passage sans jamais d'image commune (30) : un identifiant
changé en cours de suivi, ou deux caméras non recollées. La mesure (`parked_twin_kinds`) ne compte
plus que ceux-là ; ⚑ `parked_twin_merge` (OFF) les réunit après les portes, avant la position fixe
et le cap (brique `kinematics/parked_twins`) : 31 réunis, 3 suspects restants, référence de
calibration inchangée. ⚠ Le passage se juge sur les observations les PLUS PROCHES : la pose longue
réunit les passages d'un garé, dont la période couvre alors des heures — juger sur le chevauchement
des périodes (ventilation du 14/10) prenait 86 paires de passages distincts pour des suspects.

**Cap des garés par leur RANGÉE (2026-10-29).** Fabien : « tous en créneau alors qu'ils sont en
réalité tous en bataille ». Le cap venait du rapport largeur/hauteur des boîtes ; rejoué sur les 21
garés vus à l'image 6130, ce rapport vaut la LARGEUR d'une voiture (E/W médian 0,81–1,33 : la voisine
masque le flanc), les deux candidats retombent sur la ligne de visée, et le lissage par voisinage ramène
tout dans l'axe de la route. L'ESPACEMENT tranche : en créneau deux centres sont à ≥ 4,5 m, en bataille
à ≈ 2,3–2,5 m. Brique `kinematics/parked_rows` : la rangée d'un garé = ses voisins alignés à moins de
10 m (écart ≤ 1,5 m à l'axe principal), l'espacement = la médiane des écarts successifs (sous 1,6 m
écartés : deux ancres d'un même objet) ; sous 3,5 m en bataille (cap perpendiculaire à la rangée),
au-dessus de 4,5 m en créneau, entre les deux le cap actuel reste. Mesurée à chaque tracking
(`parked_row_kinds`, console « rangées ») ; appliquée sous ⚑ `heading_row_spacing` (OFF). Sur les 667
ancres persistées : espacement médian **2,37 m** (q1 2,01, q3 3,31) → 368 en bataille, 47 en créneau,
252 indécis ; rejeu OFF/ON : autour de l'image 6130, 31 des 43 garés passent de 8–15° (axe de la
route, cap navette ≈ 11°) à 89–106°. Les garés ne changent pas (le cap n'entre dans aucune porte).
G432, qui « sortait de sa place » : sans ancre dans le calcul persisté (écarté à la porte hors voies,
« sur la voie » ou « bord de voie »), il est dessiné à sa position lissée PAR IMAGE, qui glisse de
7,4 m au balayage de la visée ; le rejeu au code du jour le retient et l'ancre (cap 13,4°).

⚠ Ce qui n'a PAS été joué : les bascules ⚑ elles-mêmes (`display_ema` OFF, `shuttle_filter` ON)
et la comparaison `placement_spread` OFF/ON — elles demandent un RECALCUL de la session (les
données lues datent d'un run antérieur au 2026-09-05 : `placement_spread` et `placement_sources`
y sont absents) et, pour la dérive elle-même, l'œil sur la carte.

### ⭐ D.4 — L'ACCÉLÉROMÈTRE : les axes MESURÉS, et ce qu'il peut vraiment corriger (2026-09-10)

> Chantier ③ de la file ouverte au `§CLÔTURE 2026-09-09 (soir)` : *« identifier l'axe avant par
> corrélation avec dv/dt du GPS filtré — une MESURE, les axes X/Y ne sont écrits nulle part »*.
> Fait, sur la session P97 `4da52df3`, **en lecture seule** (aucune écriture en base, aucun
> comportement modifié). Question de Fabien en cours de mesure : *« il y a bien x, y et z, de quoi
> parles-tu ? »* — les trois canaux existent (`Accel_Sensor_{X,Y,Z}_axis.csv`, 80 477 échantillons
> à 10 Hz, zéro trou) ; ce qui manquait n'était pas leur EXISTENCE mais leur **correspondance avec
> le repère du véhicule**, que rien dans le dépôt ne déclare (`parse_accel` renomme des suffixes de
> fichiers, sans sémantique).

**① Les axes, par trois discriminants INDÉPENDANTS** — et chacun réclame un axe différent, ce qui
est la contre-épreuve (un seul test aurait pu se tromper de la même façon partout) :

| axe | gravité (moyenne) | r avec dv/dt | r avec v·ω (virage) | verdict |
|---|---|---|---|---|
| **`ax`** | −0,016 g | **+0,57** | −0,05 | **LONGITUDINAL — l'axe AVANT**, `+ax` = accélération |
| **`ay`** | −0,009 g | −0,06 | **−0,44** | **LATÉRAL** (négatif en virage à droite) |
| **`az`** | **+0,938 g** | −0,03 | +0,04 | **VERTICAL** |

Stable sur les 4 quarts temporels (`ax` : r ∈ [0,396 ; 0,432] ; `ay` : r ∈ [−0,39 ; −0,53]).

**② La synchro : l'import la PRÉSERVE** (question de Fabien : *« la synchro vit dans le .rec »*).
Vérifié fichier contre fichier : les `sample_ts` des CSV **sont** les `@ts` du `.rec` — écart
**0,0000 s** au début ET à la fin, sur les **six** canaux (`oPosition`, `Accel X/Y/Z`, `oUTCInfos`,
`ignition_mode`). GPS et IMU sont donc déjà mutuellement synchronisés une fois en base.
⚠ `gps_time_offset = 0,7239` (posé, réglable dans l'UI) vaut exactement `video_ts[0] − gps_ts[0]`
(1,5397 − 0,8158) : c'est la synchro **GPS↔vidéo**, une AUTRE question — sa ressemblance avec le
décalage ci-dessous est une coïncidence.

**③ ⚠ UN DÉCALAGE ANNONCÉ « RÉEL », QUI ÉTAIT LE MIEN.** La 1ʳᵉ mesure donnait un retard de
**+0,6 s** de l'IMU sur `dv/dt`, stable sur les 4 quarts — je l'ai consigné comme physique et à
élucider. Rejoué contre **`$GPVTG`** (vitesse **Doppler** du récepteur, qui ne passe ni par ma
différence de positions ni par mon Kalman) :

| référence de dv/dt | r avec `ax` | décalage |
|---|---|---|
| positions différenciées → Kalman+RTS (ma chaîne) | +0,41 | **+0,6 s** |
| **Doppler `$GPVTG`** | **+0,57** | **−0,3 s** (dans la résolution d'un VTG à 1 Hz) |

*La corrélation MONTE et le décalage CHANGE DE SIGNE : il n'y a aucun décalage d'appareil à
déclarer, le +0,6 s était produit par le traitement que j'avais choisi pour le mesurer.*
⭐ **Une propriété mesurée à travers sa propre chaîne de traitement décrit la chaîne autant que
l'objet** — la contre-épreuve n'est pas de refaire le même calcul, c'est d'entrer par une SOURCE
indépendante.

**④ LA PENTE : hypothèse NON confirmée, et la piste que j'avais proposée est MORTE.** `ax`
porte 1,7× l'amplitude de l'accélération réelle ; l'explication naturelle est que g·sin(pente) se
lit sur l'axe avant. J'avais relevé que `parse_gps_position` **jette l'altitude** (`ts;lat;lon[;alt…]`,
`ego_pose.py:89-91`) et proposé de la garder. Mesuré : `$GPGGA` donne une altitude qui varie de
87 → 125,8 m sur 14,2 km, mais la pente qu'on en tire vaut **4,5 % en médiane et 18 % au p95 sur
une base de 50 m** — c'est le bruit vertical du GPS, pas une route. La régression tranche :
`dv/dt ~ ax` rend r² = **0,317** ; `dv/dt ~ ax + g·pente` rend **0,356**, avec un coefficient de
pente de **−0,055** là où l'hypothèse en prédit ~1, et du mauvais signe. **Conserver l'altitude
n'aurait rien apporté.** Séparer tangage et accélération demanderait un GYROSCOPE — absent des
canaux enregistrés. *L'excès de variance de `ax` (×1,7) reste donc INEXPLIQUÉ.*

**⑤ ⭐ CE QU'IL PEUT CORRIGER — la question de Fabien : « on ne peut pas corriger les positions GPS
avec l'accélération x ? »** Oui, mais **pas comme source de position** — comme **ENTRÉE DE COMMANDE**
du filtre qui existe déjà (levier 15), dont le modèle CV suppose aujourd'hui « accélération
inconnue, `σa = 0,8 m/s²` ». La grandeur qui décide est le RÉSIDU :

| mesure | valeur |
|---|---|
| σ de `dv/dt` au Doppler (le signal à expliquer) | 0,246 m/s² |
| **σ du RÉSIDU `dv/dt − (k·ax·g + b)`** | **0,202 m/s²** |
| `DEFAULT_SIGMA_A` du Kalman | 0,8 m/s² → **4,0× plus grossier** |

⚠ **Et l'échelle n'est PAS anormale — c'est moi qui l'avais mal lue.** J'ai d'abord annoncé
`k ≈ 0,16` puis `0,30`, « loin de 1 ». Les deux signaux étant bruités (erreurs sur la variable
explicative), la régression directe SOUS-estime k et l'inverse le SUR-estime : l'encadrement
mesuré est **0,333 … 1,037**, donc **compatible avec 1**. *Prendre une atténuation de régression
pour un facteur d'échelle, c'est attribuer au capteur un défaut qui est dans l'estimateur.*

**Pourquoi PAS une source de position** — mesuré, pas argumenté : le biais résiduel vaut
**−0,16 m/s²** (= exactement la moyenne de `ax`, soit ~1,0° d'assiette de pose), et une double
intégration le transforme en **8 m après 10 s, 72 m après 30 s, 290 m après 60 s** sans GPS.
✅ *Mais ce biais est OBSERVABLE* : la navette est à l'arrêt **77 % du temps** — de quoi l'estimer
en continu là où v ≈ 0 et dv/dt ≈ 0.

**Ce que ça n'achète PAS** : le **cap**. L'erreur angulaire dominante (±10-25° à basse vitesse,
`§[2]`) demande un gyroscope ; un accéléromètre n'observe pas le lacet. Et cela ne touche pas non
plus le placement des OBJETS (pinhole ±20 %, le verrou du filtre des garés) — c'est la pose de la
NAVETTE qui s'améliore, dont tout l'aval hérite.

**⑥ ⭐ LE CAP PAR `ax` ET `ay` — question de Fabien : « en combinant l'accélération x et y, ne
peut-on pas estimer le cap ? »** Physiquement OUI, et la mesure le confirme au premier chiffre :
un véhicule qui ne dérape pas obéit à `a_latérale = v·ω`, donc `ω = ay/v`. Ajusté sur les points
qui roulent (décalage +0,4 s) :

> **`ay·g = c × (v·ω)` avec `c` mesuré = −1,004** — la relation non-holonome tient **à l'échelle 1**
> sur données réelles (r = −0,45 ; biais −0,078 m/s², où se loge le dévers moyen). `ay` PORTE bien
> le taux de lacet. La phrase « un accéléromètre n'observe pas le lacet », écrite plus haut le même
> jour, était **trop catégorique** : il ne l'observe pas SEUL, il l'observe divisé par la vitesse.

**Et pourtant l'intégration PERD, par une cause structurelle** — testé là où ça servirait, les
**61 segments** où le filtre TIENT le cap faute de déplacement (`heading_f_held`, durée médiane
18,6 s) :

| prédicteur du cap de sortie | \|erreur\| médiane | p90 |
|---|---|---|
| **tenir le cap** (comportement actuel) | **4,8°** | 23,0° |
| intégrer `ω = ay/v` | 65,5° | 150,8° |

Tenir gagne sur **54 segments sur 61** ; et même sur les 9 où le cap tourne de plus de 20°,
tenir erre de 30° contre 49° à l'IMU. **La raison n'est pas un réglage** : l'estimateur divise
par `v`, et le cap n'est mauvais QUE lorsque `v` est petit. À 0,5 m/s, un virage réel à 10°/s ne
produit que **0,087 m/s²** de latéral — **3× sous le plancher de bruit de l'axe** (σ(ay) =
0,27 m/s²). *Le signal cherché est sous le bruit précisément là où on en a besoin.*

**Où `ay` EST informatif** : bande **2-3 m/s**, r = 0,65 avec le taux de lacet GPS (0,32 à 1-2 m/s ;
~0 au-delà de 3 m/s, où cette navette — 5,1 m/s au maximum — roule DROIT : σ(ω) 1,1°/s contre
3,6°/s à 2-3 m/s). ⚠ *C'est ce dernier point qui a fait rater ma 1ʳᵉ version de cette mesure :
l'échelle y était ajustée sur `v > 3 m/s`, donc là où il n'y a pas de virage — elle rendait
`c ∈ [0,3 ; 24,9]`, et Q2/Q3 héritaient du facteur faux. **Ajuster un modèle sur la plage où son
signal est absent produit un coefficient absurde ET des conclusions d'aval crédibles.***

**Conclusion, la même que pour `ax`** : `ay` vaut comme **MESURE dans un filtre** (avec son σ, aux
côtés du GPS), **pas comme intégrateur autonome**. Tenir le cap à l'arrêt demande un **gyroscope** —
le seul capteur dont le signal ne s'effondre pas quand `v → 0`. Il est absent des canaux enregistrés.

**Reste ouvert** : le σ à déclarer pour la facette estimateur (§E.1) — 0,20 m/s² est le résidu
contre un Doppler lui-même bruité, donc une BORNE HAUTE, pas encore un σ ; et l'excès de
variance ×1,7 non expliqué.

#### ⑦ CÂBLÉ le 2026-09-11 — ⚑ `imu_command`, et le TÉMOIN qui a renversé la lecture

`filter_gps_points` accepte `accel_long` (callable) : le modèle passe de « accélération inconnue
±`σa` » à « accélération mesurée ±`σa_commanded` ». **Deux passes** — la 1ʳᵉ donne le cap, qui
projette l'accélération longitudinale en ENU (un accéléromètre mesure dans le repère du VÉHICULE,
le filtre travaille dans celui du TERRAIN). La commande entre dans la PRÉDICTION `x_pred = F·x + B·u`
du Kalman ; le passage arrière RTS est inchangé **parce que** sa récursion lit `x_pred`, qui la
porte déjà. Côté app, `ego_pose.longitudinal_accel_series` sert la série et **réestime le biais À
L'ARRÊT** (mesuré sur P97 : **−0,215 m/s²**, source « arrêt ») — un capteur monté avec ~1° d'assiette
lit g·sin(assiette) en permanence, et c'est quand le véhicule ne bouge pas qu'on le voit pur.

**A/B sur DONNÉES RÉELLES** (P97, lecture seule), arbitré par une source **indépendante** des deux
filtres — la vitesse **Doppler** `$GPVTG`, qu'aucun des deux ne consomme :

| configuration | écart RMS à la vitesse Doppler |
|---|---|
| libre, `σa = 0,8` (production actuelle) | 0,232 m/s |
| **témoin** `σa = 0,25` **sans** commande | **0,261 m/s** — *pire* |
| **commandée** `σa = 0,25` | **0,223 m/s** |

⭐ **Le témoin est ce qui rend ce tableau lisible, et il a renversé la lecture.** Le premier A/B
changeait DEUX choses à la fois (la commande ET `σa`) et affichait « +4 % » — un chiffre juste et
inattribuable. Le témoin montre que **baisser `σa` seul DÉGRADE** (le filtre devient trop raide
pour suivre les accélérations réelles) : le gain **propre à l'accéléromètre**, à `σa` identique,
est de **+14,8 %** (12,6 % en mouvement) et **n'est pas récupérable par un réglage**. Le gain NET
sur la configuration d'aujourd'hui reste **+4,0 %**, parce que `σa = 0,8` est déjà un compromis
correct. *Les deux chiffres sont vrais ; c'est le témoin qui dit lequel répond à quelle question.*

⚠ **Le banc synthétique annonçait +50 %** (`tests_ego_trajectory_filter.AccelerationCommandeeTest`) :
il nourrit le filtre avec l'accélération VRAIE bruitée, là où `ax` réel ne partage que r² = 0,32
avec elle. *Un test de gain sur données synthétiques mesure le mécanisme, jamais le capteur* — il
garde le câblage (commande arrivée, tournée par le cap, sans régression), pas la promesse.

`σa_commanded = 0,25` vient du **résidu mesuré** (0,202, arrondi prudent), **pas** d'un ajustement
sur cet A/B : la seule session disponible ne permettrait pas de distinguer un réglage d'un
surajustement. Défaut **OFF** (la bascule n'a d'effet qu'au RECALCUL, et seulement si ⚑
`shuttle_filter` sert la trace). ⚠ **Rien n'a été validé au navigateur ni recalculé en base.**

### ⭐ D.5 — OÙ S'APPLIQUENT LISSAGE ET PRÉDICTION : trois défauts de câblage MESURÉS (2026-09-11)

> Questions de Fabien : *« à quel moment inclure la prédiction et Kalman — au plus près des
> données brutes ou au bout de la chaîne pour profiter des corrections amont ? Kalman
> faut-il l'utiliser en aller-retour (c'est peut-être déjà le cas) et est-ce redondant avec
> mes scripts de prédiction de trajectoire ? »* Le code répond à trois des quatre.

**① L'aller-retour existe déjà, et il n'est PAS redondant avec la prédiction — les deux ne
peuvent pas se remplacer.** `kalman_rts_cv` est un Kalman avant **+ un lisseur RTS arrière**
(c'est l'aller-retour). La distinction qui compte n'est pas « Kalman ou pas » mais la
**causalité** :

| | ce que ça fait | voit le futur ? |
|---|---|---|
| **lissage RTS** (`kalman_rts_cv`) | ré-estime l'état PASSÉ avec toute la trace | **oui** |
| **prédiction** (`extrapolate_*`) | extrapole depuis l'historique **jusqu'à t0** | **non** |

⭐ **Nourrir un TTC avec un état qui a vu le futur donnerait un indicateur MEILLEUR que ce
qu'un véhicule réel peut calculer.** L'un reconstitue ce qui s'est passé, l'autre simule ce
qu'on pouvait savoir : ils ne se substituent jamais. *Cette règle décide aussi de la question
« brut ou bout de chaîne » : l'ENTRÉE de la prédiction se prend le plus corrigée possible,
l'EXTRAPOLATION reste causale à partir de t0.*

**② La prédiction est en bout de chaîne pour l'EGO et au plus près du BRUT pour les OBJETS.**
Mesuré : `grep -c world_en prediction_adapter.py` → **0**. Elle prend `effective_gps_track`
(donc ⚑ `shuttle_filter` s'applique) mais **re-dérive chaque position objet au pinhole**
(`:602`, dans `annotate_prediction_indicators` — `pinhole_ego` puis `ego_to_world`). Conséquence : **ni la projection sol (⚑
`auto_ground_calib`) ni le lissage Kalman+RTS du tracker n'atteignent le TTC.**
⚠ Ce n'est pas forcément un bug : `world_en` est **PARTIEL par conception** (absent pour les
stationnés et sous 5 observations, §D.1), donc la re-dérivation est un repli légitime. Le
défaut est qu'elle est le chemin **UNIQUE** : la forme juste est « `world_en` quand il existe,
pinhole sinon », derrière un ⚑ et avec l'A/B chiffré. **Arbitrage, pas évidence.**

**③ Un TROISIÈME idiome de lissage, local.** `prediction_adapter.smooth_trajectory` (`:663`)
est une moyenne glissante `window=5`, définie dans le fichier — ni la brique commune
(`kinematics.rts_smoother`), ni le RTS. La chaîne lisse donc les objets deux fois, de deux
manières, sur deux dérivations différentes de la même position.

**④ `extrapolate_kalman` est INATTEIGNABLE.** Le paramètre `method` existe, la fonction est
testée (`kinematics/test_prediction.py`), et **aucun appelant ne la choisit** :
`tasks.py:3182` appelle `annotate_prediction_indicators(session)` sans `method`, donc toujours
`speed_accel`. Le §C annonçait « param `method` · CÂBLÉ » — corrigé le même jour.
*Un paramètre qu'aucun appelant ne pose n'est pas un réglage, c'est une branche morte.*

**Ordre de traitement retenu (Fabien, 2026-09-11)** : consigner (ce §), puis régler **en
vérifiant le code en profondeur — sans jamais supposer qu'une brique n'est pas câblée ni la
réinventer**, puis reprendre les garés.

**✅ ÉTAT AU 2026-09-12** — ④ réglé (⚑ `prediction_kalman`), ③ réglé (⚑
`prediction_causal_smoothing`).

🔴 **② N'ÉTAIT PAS UN DÉFAUT — RECTIFIÉ LE JOUR MÊME.** *« On avait retiré la projection sol
du TTC car le résultat était très mauvais avec l'homographie. Mais on devrait améliorer
l'homographie avant de la recâbler »* (Fabien, 2026-09-12). La calib sol de cette chaîne
**dérive de l'homographie** (`ground_calib[pos]['source'] = 'homographie'`), et
l'homographie est **prouvée biaisée** — c'est déjà écrit au §D.2 (#546 inversion de signe,
#537 profondeur non monotone). Le pinhole du TTC était donc une **réponse**, pas un oubli.
⚠⚠ **Et la décision était écrite dans le docstring du module que je modifiais**, lignes
11-12 : *« reconstruction PINHOLE […], plus fiable que l'homographie (comprimée/biaisée) »*.
Je l'ai eue sous les yeux le jour même — elle a défilé dans la sortie d'un test en échec.
⭐ *Une frontière VOULUE se lit comme une réponse, jamais comme un trou à combler — et la
lire suppose d'ouvrir l'en-tête du fichier qu'on modifie, pas seulement la fonction.*
**Ce qui reste** : le raccordement existe, derrière ⚑ **`prediction_ground` défaut OFF**,
distinct de ⚑ `auto_ground_calib` (qui vaut pour le TRACKER — deux placements, une différence
voulue). Le jour où l'homographie sera améliorée, il n'y aura qu'à basculer — et l'A/B est
déjà mesuré : ON ferait passer **51 % des placements du TTC** par le sol et **récupérerait
61 068 détections que le pinhole refuse** (bbox coupées au bord). *Un gain de COUVERTURE réel,
sur une PRÉCISION encore mauvaise : c'est la précision qui commande, donc OFF.*

⚠ **`build_object_world_trajectory` : ce n'est pas un oubli non plus.** Née appelée
(`65881d48`, `d79f8615`), son appel est **retiré par `e5eb55d4`** au profit de la boucle
inline qui porte la géométrie PAR CAMÉRA — sa signature ne prend qu'un `(iw, ih, fov_v)` pour
tout un track, or un track global traverse plusieurs caméras. Six divergences accumulées
depuis (voir son docstring). 🔴 **Le vrai défaut est la façon dont elle est morte** : le
remplacement a été fait dans un commit annoncé comme un simple RENOMMAGE — *un changement de
comportement glissé dans un commit de refactor ne laisse aucune trace là où on la cherche.*

### ⭐ F. INTENTION DES INDICATEURS — pourquoi le TTC se recalcule à chaque pas (2026-09-12)

> **L'INTENTION qui suit n'était écrite nulle part** — mesuré sur tout le dépôt le
> 2026-09-12 : « comportement correctif » **0 fichier**, « trajectoire prédite » **0**,
> « décalage des pas de temps » **0**, « voie perpendiculaire » **0**. ⚠ *Ce relevé portait
> sur MES formulations* : en cherchant ensuite les CONCEPTS, deux chantiers adjacents se sont
> révélés déjà pendants dans `ROADMAP §9.0` (voir la table en fin de §). **L'intention, elle,
> reste absente partout** — vérifié aussi dans `docs/construction/archive/AUDIT_CAM_ANALYZER_VUE_DE_DESSUS_2026-07-15.md`
> (0 sur « prédite », « correction de trajectoire », « criticité », « décalage »).
> La conséquence s'est vue le jour même :
> une médiane de PET à 0,2 s a d'abord été lue comme un défaut possible, alors que c'est le
> **plancher de résolution de la méthode voulue**. *Une intention non écrite se fait
> re-découvrir par mauvaise interprétation d'une mesure.* Source : Fabien, 2026-09-12.

**Ce que la méthode fait, et pourquoi.** TTC et PET sont calculés **à chaque pas de temps sur
les trajectoires PRÉDITES**, pas une fois sur la trajectoire réelle. Deux raisons :

1. **la précision croît avec la proximité** — loin, les vitesses et accélérations extrapolées
   à l'instant t éloignent l'objet de sa trajectoire réelle ; près, elles convergent ;
2. **l'écart entre prédit et réel est lui-même l'information** : il s'assimile à un
   **comportement de correction de trajectoire**. La criticité d'une situation ne se lit donc
   pas sur la trajectoire réelle — qui peut ne montrer aucune criticité *parce que quelqu'un a
   corrigé* — mais sur ce qui serait arrivé **sans** ce comportement correctif.

> 🔴 **STATUT — à lire avant d'en faire une exigence.** Cette comparaison prédit/réel est une
> **idée personnelle de Fabien, venue d'un AUTRE projet**, qui explique sa méthode. Ce n'est
> **PAS un objectif du projet en cours** (décidé le 2026-09-12) ; il souhaite pouvoir la
> réutiliser à titre personnel. **Décision** : calculer **les deux en parallèle**, afficher la
> trajectoire **RÉELLE par défaut** et la **PRÉDITE en option**. Toute session qui lirait ce §
> comme un livrable du projet se tromperait de périmètre.

**⚠ Conséquence DURE sur le câblage — elle rectifie le §D.5 ① et ma recommandation du 11/09.**
J'avais recommandé de nourrir la prédiction avec `world_en` au motif que le TTC serait une
analyse a posteriori. **C'est faux au vu de l'intention ci-dessus** : `world_en` est lissé par
**Kalman + RTS**, donc porte **le futur du track** — c'est-à-dire *la correction qui a
effectivement eu lieu*. L'injecter réduirait **artificiellement** l'écart prédit/réel, soit
exactement la grandeur cherchée.

| ce qui est légitime en entrée de la prédiction | ce qui ne l'est pas |
|---|---|
| la **projection sol** (⚑ `auto_ground_calib`) : une *meilleure mesure à l'instant t* — et `ground_projector_for` / `ground_ego` sont **définis dans `prediction_adapter` lui-même** (`:318`, `:349`), le module possède la brique sans l'utiliser | le **lissage RTS** (`world_en`) : il voit tout le futur du track |
| | la **moyenne glissante CENTRÉE** de `smooth_trajectory` (`:663`, ±2 points ≈ 0,17 s) — elle triche déjà, de peu, mais elle triche |

*La question n'est donc pas « brut ou bout de chaîne » mais « corrigé, oui — informé du futur,
jamais ».*

**Le PET calculé N'EST PAS le PET officiel.** Mesuré dans `kinematics.collision_detection` :
`pet` = *le plus petit |Δt| de collision DÉCALÉE*, obtenu en glissant l'empreinte de ±`delta`
pas jusqu'à intersection. C'est la **méthode par décalage des pas de temps** de Fabien, jugée
à l'époque « plus intuitive et concrète que la méthode officielle » — et non le PET canonique
(temps entre la sortie de zone de conflit du premier et l'entrée du second, sur trajectoires
RÉELLES). ⚠ `delta` part de **1**, donc le plus petit PET restituable vaut **exactement un pas
= 0,2 s** : c'est un **plancher de résolution**, pas une épidémie de quasi-collisions.
**Confronter les deux méthodes est un sujet ouvert**, jamais instruit.

**Ce que le rapport du projet doit contenir, lui** (Fabien, 2026-09-12) : analyser toute la
séquence ne pose pas de problème, mais le rapport de sortie ne retient **dans un premier
temps** que les **interactions aux intersections**, et **uniquement pour les véhicules venant
de la voie perpendiculaire**.

**Chantiers nommés ce jour** — ⚠⚠ **ma première rédaction disait « non consigné » pour quatre
d'entre eux, et c'était FAUX.** Deux erreurs de méthode, la même cause :
1. j'ai cherché **mes propres formulations** au lieu des concepts ;
2. j'ai grepé `wama_lab/cam_analyzer/*.md` — un motif **NON RÉCURSIF**, qui exclut
   `archive/` et `projects/`. **Quatre `.md` de l'app étaient hors de ma mesure**, dont un
   dossier `projects/` que je n'avais jamais ouvert.
⭐ *Un relevé d'absence ne vaut que ce que vaut son PÉRIMÈTRE — et un glob non récursif est un
périmètre qu'on croit avoir balayé.* (Signalé par Fabien : « je pense que tu n'as pas regardé
tous les `.md` du cam analyzer ».)

**Les archives et le dossier projet de l'app** — à lire avant de déclarer un sujet neuf :
`archive/CONTEXT.md` (handoff complet ; **son §5 EST l'analyse critique de faisabilité du
rapport intersections/insertions**, celle d'origine), `archive/CAM_ANALYZER_TOPDOWN_STATUS.md`
(tracking 360°, fantômes, garés ancrés, **routes ⟂ ancrées balise**),
`archive/CAM_ANALYZER_DISTANCE_DESIGN.md` (échelle métrique par **largeur de voie** et période
des pointillés), `projects/ENA_CASA.md` (site, rig, FOV réels, `ground_calib` par caméra,
intersections déclarées au profil).

| chantier | déjà consigné ? |
|---|---|
| identifier les **voies perpendiculaires** aux intersections | **oui** — `ROADMAP §9.0` : *« Branche perpendiculaire IGN : tâche par fenêtre + rendu + filtre `nature` + mappage `nom=None` (`road_branches_at`) »*. Le MÉCANISME est donc pendant ; ce qui manquait est son USAGE (ne pas compter comme garé un véhicule en attente d'insertion ou de traversée) |
| restreindre le **rapport de sortie** | **partiellement** — `ROADMAP §9.0` : *« Rapport de sortie à revoir »* et *« Indicateurs de passage d'intersection À CONFIRMER »*. La CIBLE (intersections seules, voies perpendiculaires seules) n'y est pas |
| **gabarit de largeur de voie** pour écarter des garés au-delà du gabarit | **la GRANDEUR est consignée, pas cet USAGE** — `archive/CAM_ANALYZER_DISTANCE_DESIGN.md` la pose comme **échelle métrique** (largeur de voie + période des pointillés) et `lane_estimator` la calcule ; aucun consommateur côté garés |
| **map-matching + recalage** de la pose navette (gabarit de route, appariement passages piétons vue avant ↔ fond de carte) | **non** au sens du geste — le terme apparaît dans la doc vivante, aucune procédure, rien dans les archives. **Faisabilité MESURÉE le 2026-09-28** (CHANGELOG du jour) : à Roumanille-Poincaré le GPS est ≈ 2 m trop à droite de ce que disent l'axe IGN + la voie vue par la caméra (cohérent avec 2b) et son cap est figé à −5,9° ; verrous nommés (rattachement continu, disposition des voies, lignes YOLOPv2 intermittentes) ; design proposé, en attente de GO. ⚠ *Rectifié le jour même : ces « 512-531 s » étaient des secondes GPS ; au vrai point de Fabien la trace GPS est ~10 m à droite, sur les toits (orthophoto).* **CÂBLÉ le 2026-09-28** (GO Fabien) : passe `lane_map_recalage` (étage calcul, après `yolopv2_lanes`) + ⚑ `lane_map_recalage` (défaut OFF) appliqué dans `ego_pose.effective_gps_track` et son miroir JS ; briques pures `gps_map_match.match_track` (Viterbi) et `driving.lane_map_matching`. Mesuré : 75 % de la trace ancrée, correction médiane 2,7 m. ~~**Reste** : le biais GPS en état lisse (Kalman sur l'écart) — la dérive peut dépasser la distance à une route voisine plus proche, et le Viterbi prend alors la plus proche (≈ 6 800 s)~~ **FAIT le 2026-09-29** : ⚑ `gps_bias_kalman` (`kinematics.kalman_rts_bias_2d`) — biais (est, nord) lisse observé par projections latérales ; validation croisée RMS 2,74 → 1,65 m aux ancres masquées, couverture 77 → 96 % ; ~~boucle de 1386,9 s suivie~~ (RECTIFIÉ le soir même : correction éteinte à 1311 s GPS, σ > 1,5 m — l'incertitude croît avec le temps, pas avec le déplacement), trace de 6 800 s continue sur l'avenue |
| **modèle de PROFONDEUR** pour garés + 360°, surtout **dépassements** et **interactions d'intersection** | **le MÉCANISME oui, son OBJET non** — ⚑ `depth_estimation` existe et alimente la calib sol (`§[E]`) ; ce qu'on en attend pour les garés et les dépassements n'était écrit nulle part (le « profondeur » de `archive/CONTEXT.md` parle de profondeur d'ARBORESCENCE — faux ami vérifié) |
| améliorations du **tracking 360°** | **largement consigné** — `archive/CAM_ANALYZER_TOPDOWN_STATUS.md` (verrou de chaîne gid, trajectoires fusionnées, 99 % de dépassement tracké) ; les améliorations VOULUES aujourd'hui ne sont pas détaillées |

**D'où l'on part** — le cadrage initial du projet est
[`archive/CONTEXT.md`](archive/CONTEXT.md) **§5**, et il mérite d'être relu : il annonçait
comme « difficiles / à risque » **exactement** les deux verrous que la mesure a confirmés
trois ans plus tard — la **distance absolue en monoculaire** (« imprécis sans calibration »,
« dégrade > 15 m ») → **±20 % mesuré au pinhole** (`§D.3`) ; et les **garés** (« track
persistant + distance au centre d'intersection ») → **77 garés sur 3887 véhicules**, chantier
ouvert. *Un cadrage qui désigne juste ses propres risques mérite d'être relu quand on bute
dessus.*

⚠ **Fabien a re-versé cette analyse le 2026-09-12 et j'ai commencé par en faire un second
fichier d'archive** — avant de découvrir qu'elle y était déjà. Le doublon a été retiré dans le
même geste : *« pas de `.md` concurrent » se viole d'autant plus facilement qu'on n'a pas
ouvert le dossier où la chose existe déjà.*

**Ce que l'expérience a déplacé depuis ce cadrage** :

| prévu en §5 de `CONTEXT.md` | où ça en est |
|---|---|
| une caméra avant (+ arrière) | **quatre** caméras + **tracking global 360°** avec hand-off |
| ego-motion par flot optique compensé | pose navette par **GPS + cap**, Kalman+RTS optionnel (⚑ `shuttle_filter`), **accéléromètre en commande** depuis le 2026-09-11 (⚑ `imu_command`) |
| distance par marquages en approche frontale | **pinhole** + **projection sol** (⚑ `auto_ground_calib`) + homographie passage piéton — verrou de précision **mesuré** |
| garés par « présent uniquement dans la zone ±100 m » | filtre par **étalement + durée** — dont la mesure du 11/09 montre qu'il n'a **jamais fonctionné** |
| BEV + TTC/PET « phase avancée » | **fait** — et c'est l'objet de ce § |

### ⭐ G. AMÉLIORER L'HOMOGRAPHIE — état MESURÉ et plan (2026-09-12, préparation)

> Demande de Fabien : *« on devrait améliorer l'homographie avant de la recâbler »*, puis
> *« il faut ajouter un contrôle pour être sûr qu'ils sont proprement segmentés sinon on fait
> une homographie fausse »*. Tout ce qui suit est **mesuré en lecture seule** ; rien n'est
> codé. Le run qui manque est **GPU**, donc hors de ce poste.

**① L'état, mesuré.**

| | |
|---|---|
| caméras portant une `ground_homography` | **1 sur 4** (`front`) — `left`/`rear`/`right` : aucune |
| dimensions de calibration | `{width_m: 4.0, length_m: 2.5}` — les **défauts normatifs**. ⚠ Les champs `crossing_total_width_m`/`_length_m` que le code interroge **n'existent pas dans `AnalysisProfile`** : ils ne peuvent même pas être surchargés |
| métrique de qualité | `rms_error_m` = **0,0** |
| 2a en regard | `front` pitch 22,0° `scale_err_m` **3,06** · `right` 26,5° **4,95** |
| 2b (ortho) | **jamais lancée** sur ces sessions, alors que `ortho_markings` porte 28 éléments |

**② 🔴 Pourquoi `rms_error_m` vaut TOUJOURS 0 — c'est structurel, pas un bug.**
`homography_from_quad` construit 4 points sol depuis les dimensions SUPPOSÉES, résout par DLT
sur **4 correspondances**, puis `evaluate_homography` mesure l'erreur **sur ces mêmes 4
points**. Or une homographie a **8 degrés de liberté** et 4 points en donnent **8 équations** :
la solution est **exacte par construction**.
⭐ *La seule métrique de qualité de l'homographie est mathématiquement incapable de détecter
quoi que ce soit* — ni une dimension supposée fausse, ni un coin mal détecté, ni l'inversion
de signe #546. Elle a pu être « prouvée cassée » pendant que son indicateur affichait 0,0.
*Une métrique évaluée sur les points qui l'ont ajustée n'est pas une mesure, c'est un miroir.*

**③ Le matériau disponible, mesuré** (session `4da52df3`) : **1 365** polygones `crossing`
segmentés (+ 9 749 `stop_line`), tous sur `front`, d'aires **36 → 26 326 px²** (rapport 730×),
avec un étalement en profondeur réel (bas de bbox 0,40 → 1,00). **Le code en retient UN**
(`_polygon_area` max, appel `tasks.py:2580`, définition l. 2522) — *un sur mille trois cent soixante-cinq*, et
mécaniquement **le plus proche**, donc la zone où le pinhole est déjà le moins mauvais. Le
champ lointain, où l'erreur croît, **ne contraint rien**.

**④ Le contrôle demandé — et pourquoi il est INSÉPARABLE de l'amélioration.** Quatre critères
géométriques calculés sur les 1 365 (aucune vérité terrain requise) :

| critère | part qui passe |
|---|---|
| quad **convexe** (un passage vu en perspective l'est toujours) | **33,1 %** |
| aire quad / aire polygone ∈ [0,8 ; 1,25] | 27,1 % (médiane 0,72) |
| rapport petit/grand côté ≥ 0,15 | **12,5 %** — médiane **0,00**, soit un côté de longueur nulle une fois sur deux |
| confiance ≥ 0,5 | 100 % — **elle ne discrimine rien** |
| **les quatre** | **136 / 1365 = 10 %** |

⚠ **Et pourtant le passage actuellement retenu passe les quatre** (convexe, 0,84, 0,17,
conf 0,879) : l'heuristique « aire max » tombe juste **sur cette session**, par chance et non
par construction. *Le contrôle n'est donc pas nécessaire parce que le résultat d'aujourd'hui
serait faux — il l'est parce que rien ne le garantit, et parce que l'amélioration elle-même
va chercher dans les 90 % qui sont mauvais.* **Multi-passages sans contrôle = régression.**

⭐ **Le contrôle et l'amélioration sont le MÊME mécanisme.** Avec 4 points le résidu est nul
par construction, donc aucun contrôle n'est possible. Dès qu'on ajuste sur N passages à des
éloignements différents, le système est **surdéterminé** : le résidu devient une vraie mesure,
et une segmentation aberrante devient un **point aberrant** qu'un RANSAC écarte — en comptant
ses refus, comme `stationary_rejects` (un filtre doit dire par quelle porte il écarte).

**⑤ Ce que l'ortho apporte, et qui manque structurellement** : des coins **réels et
géoréférencés** (2b segmente les vrais passages sur l'ortho IGN, *« géo-transform 0 cm »*
vérifié au `034912c`) au lieu de dimensions normatives — et une **référence externe**, donc un
écart mesurable en mètres contre des points qui n'ont pas servi à l'ajustement. ⚠ `ortho_markings`
et `homography_estimator`/`calibration` **ne se parlent pas** aujourd'hui (grep : 0 occurrence).

**⑥ Le recalage de la navette et les bâtiments** (hypothèse de Fabien : les erreurs de position
dans la voie viennent en grande partie des bâtiments à droite). **Le mécanisme existe déjà en
partie** : `geo.ign_vector.fetch_buildings` charge la BD TOPO **avec les hauteurs**, `sky_mask()`
en dérive un **masquage satellite par azimut** (*urban canyon*), et `tasks.py:3113` l'appelle
par fenêtre d'intersection (`sky_mask_at`, rayon 300 m) → `sky_mask_deg`. **Mais il ne sert qu'à
ATTÉNUER** la correction ortho là où le ciel est dégagé ; il ne corrige rien, et **rien ne les
affiche** (pending `#7 bâtiments IGN`) → **affichés depuis** sous ⚑ `map_buildings` (OFF,
`utils/features.py:164`, route `api/sessions/<id>/buildings/`, `urls.py:42` — noté le
2026-10-31) ; reste : les bâtiments comme ENTRÉE de correction.
→ **Test disponible sans une ligne de code neuve** : la même tâche 2b produit l'**offset latéral
par intersection** ET le **profil de masquage par azimut**. Si l'offset pointe systématiquement
à l'**opposé** des azimuts bouchés, le multitrajet est confirmé et les bâtiments passent
d'atténuateur à **entrée de correction**. ⚠ Le signe n'est pas préjugé : c'est la mesure.

**⑦ LE RUN GPU À FAIRE (un seul, il débloque les trois sujets).** `ortho_recalage` est
**vision + GPU** (SAM3 sur les tuiles ortho) — interdit sur ce poste (WSL2, 7 crashs hôte) ;
`ortho_correction`, l'application, est du calcul pur. Ordre et lectures attendues :
1. lancer **2b** sur `4da52df3` → `results_summary['ortho_correction']` : `anchors`,
   `camera_bias`, `sky_mask_deg`, `report` (clé `camera_bias`, `tasks.py:3126` — `camera_bias_m`
   ici jusqu'au 2026-10-31) ;
2. lire l'**offset par intersection** et le confronter au **masque ciel** (⑥) ;
3. extraire les **coins géoréférencés** des passages ortho et les confronter au quad supposé
   4,0 × 2,5 m (⑤) — c'est la première mesure de ce que l'homographie vaut réellement ;
4. alors seulement, ajuster l'homographie **surdéterminée** sur les 136 passages plausibles,
   avec RANSAC et résidu rapporté (④), et comparer à `scale_err_m` 3,06/4,95 de 2a.

*Rien de tout cela ne change un comportement : ⚑ `prediction_ground` reste OFF, ⚑
`sam3_homography` reste ON (historique).*

### ⭐ H. IDENTITÉ DES OBJETS — empiler des leviers (idée Fabien, 2026-09-12) : état mesuré et design

> *« Ne peut-on pas empiler des tests (leviers) pour la conservation des IDs, GIDs et type
> d'objet ? On a la confiance, l'aire de bbox, la couleur du véhicule, la distance estimée.
> […] La difficulté, c'est les entrées/sorties de champ : on doit identifier le moment où un
> objet commence à sortir du champ pour informer que l'aire se réduit à cause de la sortie et
> non parce que l'objet change. »* — tout ce qui suit est **mesuré en lecture seule**.

**① Ce qui existe déjà, et qu'il ne faut pas réinventer.**

| levier | état RÉEL |
|---|---|
| **type d'objet stable** | ✅ **la proposition de Fabien EST implémentée** — `cls_votes[gid][classe] += confiance` puis `max` (`multicam_tracker.py:1278-1281`), écrit en `stable_class` sur **100 %** des 4 352 gids (`3dab195`, 16/07) |
| **couleur** | ❌ **rien**. BoTSORT *sait* faire du ReID par apparence mais `with_reid: False` dans la config installée — et le projet **ne passe même pas `tracker=`** à `model.track()` (`_track_base`, `tasks.py:1045`) : il prend le défaut d'Ultralytics. ~~La voie peu coûteuse existe (`model: auto`)~~ → *corrigé le 2026-12-31 : `model: auto` ne lit pas le détecteur sur nos modèles ; la couleur sert aux raccords sous ⚑ `visual_track_links` (levier 3)* |
| **sortie de champ** | ⚠ **connue partout, déclarée nulle part** (voir ③) |
| **distance estimée** | présente (`distance_m`), la confrontation profondeur attend la passe GPU |

**② Le scintillement de classe, chiffré** : **40,4 %** des gids changent de classe brute
(1 759 / 4 352), **45 701** bascules d'une détection à la suivante. Le vote les tranche
**nettement dans 95 % des cas** — seuls **88** gids ont un vote serré (2ᵉ classe ≥ 45 %).
⚠ J'ai testé l'alternative « pondérer par l'AIRE de bbox » (un objet de 12 px est mal classé) :
elle changerait **232 gids (13,2 %)** — mais **rien ne dit qu'elle a raison**, faute de vérité
terrain. *Remplacer une pondération arbitraire par une autre n'est pas une amélioration.*
⭐ **La réponse propre est de DÉCLARER LA MARGE** du vote, pas de changer la règle : les 88
votes serrés sont des décisions fragiles que la majorité tranche **sans le dire**. Même idiome
que la facette estimateur (§E) : une hésitation se déclare, elle ne se cache pas derrière un
verdict.

**③ 🔴 LE PRÉREQUIS DE TOUTE L'IDÉE EST CE QUI MANQUE — la sortie de champ n'est pas déclarée.**
Elle est redérivée à trois endroits, **avec deux seuils différents et une inférence par effet
de bord** :

| consommateur | comment il « sait » |
|---|---|
| `homography_estimator:53` | `bb[0] <= 6 or bb[2] >= size[0] - 6` → seuil **6 px** |
| `prediction_adapter:211` | `bb[0] <= 8 or bb[2] >= iw - 8` → seuil **8 px** |
| `multicam_tracker` (« mesure dégradée ») | l'infère de `pinhole_ego() is None` **après avoir écarté les autres causes** de ce `None` (l. 324-326 : `tid`/`dm`/`bb` re-testés, sinon `continue`) — donc seule la cause « coupée au bord » l'atteint |

⚠⚠ **RECTIFICATION LE JOUR MÊME** : la 1ʳᵉ rédaction de cette ligne accusait le tracker
d'« inférer d'un `None` à deux causes indistinguables ». **C'est faux** — le chemin dégradé
re-teste les deux autres causes et abandonne. Son raisonnement est SAIN. *Lire la moitié d'un
chemin suffit à condamner à tort l'autre moitié.* Ce qui reste vrai : une même notion vit en
**trois exemplaires**, avec **deux valeurs de marge** et une version implicite — donc aucun
levier d'aval ne peut s'y conditionner.

*Le levier « continuité d'aire » que Fabien désigne comme indispensable ne peut pas exister
tant que « l'aire diminue parce que l'objet SORT » n'est écrit nulle part.*

**④ ⚠⚠ UNE « INCOHÉRENCE DE FENÊTRES » QUE J'AI ANNONCÉE ET QUI N'EXISTE PAS.** J'avais écrit
qu'il y avait une bande de 1,5 s où BoTSORT recycle un identifiant pendant que le verrou de
chaîne (4 s) le rattache encore. **Faux deux fois**, vérifié dans la source installée :

1. les identifiants **ne sont pas recyclés à l'expiration** du `track_buffer` : `BaseTrack._count`
   est un compteur **de classe, monotone** (Ultralytics : la classe `BaseTrack` et son `next_id()`).
   Ils repartent à 1 uniquement quand un tracker est **construit** — le constructeur de
   `BYTETracker` appelle `reset_id()`. ⚠ Références au paquet INSTALLÉ, hors dépôt : elles se
   revérifient dans `venv_linux/lib/python3.12/site-packages/ultralytics/trackers/` ;
2. ce redémarrage est **délibéré et documenté** : *« persist=False on the FIRST frame of each
   window resets BoTSORT, so **track_ids are window-local**. This is correct semantically — no
   object survives between two intersections separated by minutes »* (`tasks.py:1065-1069`).
   La fenêtre de 4 s du verrou est là **pour ça**, et elle est bien dimensionnée : sur cette
   session, **28 fenêtres, écart minimum 19,3 s** (médiane 49 s) — **zéro** en dessous de 4 s.

⚠ *Complément du 2026-12-26* : le VERROU s'en gardait, les lecteurs qui regroupent par numéro sur toute la
vidéo, non — un événement de voie durait 7 235 s et le TTC par caméra partait de la distance du véhicule
précédent. Corrigé, ⚑ `split_reused_track_ids` (CHANGELOG du jour).

*Les 3 496 « réutilisations à plus de 4 s » que j'avais relevées sur `front` sont donc le
fonctionnement NORMAL : un identifiant local de fenêtre qui réapparaît une fenêtre plus tard,
sur un autre objet, et que le verrou refuse à raison de rattacher.*
⭐ **Un chiffre élevé n'est pas un défaut tant qu'on n'a pas lu le mécanisme qui le produit.**

**Ce qui reste VRAI de cette enquête** : ⚑ le ReID par apparence est **éteint** (`with_reid:
False`), et l'allumer ne servirait à rien ici (levier 3, 2026-12-31) ; et
`profile.tracker` n'est lu **que par les vues** — le choix de tracker dans l'éditeur de profil
**n'atteint jamais** `model.track()`, qui prend le défaut d'Ultralytics.

**⑤ Le design proposé — où tombe le coût.**
1. ✅ **FAIT le 2026-09-12** — `wama_data/functions/geometry/frame_edges.py` (brique PURE) :
   `bbox_edges()` rend l'ensemble des bords touchés, `touches_side_edge()` isole les bords
   **latéraux** (ceux qui tronquent la largeur et le centre ; le haut et le bas ne le font
   pas). `prediction_adapter` et `homography_estimator` s'y branchent. ⭐ **La marge reste un
   ARGUMENT** — 8 px et 6 px conservés : les unifier changerait le jeu d'observations de
   l'estimateur de pitch, donc c'est une décision à MESURER, pas un effet de bord de
   refactoring. **Aucun comportement changé** (gardé par un test qui compare, marge par marge
   et pixel par pixel, à l'expression littérale remplacée).
2. **La couleur se capture à l'ANALYSE, jamais à l'association** : la passe décode déjà chaque
   image, en extraire une signature (médiane RGB du cœur de bbox) y coûte quasi rien, et
   l'association travaille ensuite sur des **scalaires**. *Le coût tombe une fois, dans la
   passe qui décode déjà ; les leviers ne paient plus jamais.* ⚠ Non rétro-applicable sans
   re-décoder les 4 vidéos.
3. **Les leviers deviennent un SCORE**, chacun déclaré et commutable : distance monde
   (existant) · accord de classe · **continuité d'aire, conditionnée à « aucun bord touché »**
   · distance couleur · continuité de distance estimée. L'association est en O(N²) sur une
   poignée de détections : trois comparaisons scalaires de plus sont négligeables.
4. **Les fantômes en héritent mécaniquement** — ils sont émis *par gid*.

**Ordre** : ③ ✅ fait · ④ **sans objet** (réfuté ci-dessus) · ② déclarer la marge du vote de
classe — sans GPU · **couleur** et confrontation profondeur : avec la prochaine passe
d'analyse. ⚑ `with_reid` : écarté sur mesure le 2026-12-31 (levier 3) ; le câblage de `profile.tracker` est une décision à part.

⚠ **La leçon de ce § — quatre fois dans la même session.** J'ai désigné comme défauts : la
projection sol absente du TTC (c'était une DÉCISION, écrite dans le docstring du module), une
fonction « oubliée » (elle avait été REMPLACÉE, pour une raison structurelle), une inférence
« à deux causes indistinguables » (les autres causes étaient écartées trois lignes plus bas),
et une fenêtre de garde « plus large que sa garantie » (le mécanisme qu'elle protège est
documenté et bien dimensionné). *Dans une chaîne mûre, une anomalie apparente est plus souvent
une décision qu'on n'a pas lue qu'un défaut qu'on a trouvé — et le coût de l'inverser est
qu'on propose de casser ce qui protège.*

### E. Vers la FUSION de données — ce que la liste §C rend possible (cadre, PAS un chantier ouvert)

La doctrine actuelle est **comparer** (⚑ ON/OFF, un chiffre). Fabien vise **fusionner** : accumuler
les leviers comme des sources calculées, les combiner, garder le ON/OFF par levier pour mesurer
gain ou dégradation. Le §C montre ce qui manque, et ce n'est ni la provenance ni le stockage :

1. **L'incertitude.** Aucun levier ne dit *à quel point* il est sûr. `placement_spread` note une
   configuration, pas une estimation. Sans σ, fusionner = poser des poids arbitraires = un réglage
   caché de plus. Chaque levier doit devenir un **modèle de mesure** : « j'estime G, je vaux ±σ, dans
   ce domaine de validité ». Ex. levier 1 : σ ∝ d², invalide si bbox tronquée ou `H_classe`
   inconnue ; levier 40 : σ explose vers 68° ; levier 19 : σ croît fort au-delà de 15-20 m (`§[E]`).
2. **Le critère fusion / contrôle** n'est pas la qualité, c'est l'**indépendance**. Fusion ⟸ mesures
   indépendantes et non biaisées ; **confrontation** ⟸ mesures corrélées ou porteuses d'un biais
   systématique. Leviers 1 et 40 viennent de **la même bbox** : ils se confrontent, jamais ne se
   fusionnent. GPS et vision sont indépendants : ils se fusionnent. Le recalage 2b **écarte** le
   biais caméra (médiane) au lieu de le fusionner — c'est déjà la bonne règle, appliquée une fois.
3. **La provenance d'une VALEUR** n'existe qu'à un endroit : `distance_source ∈ {homography,
   pinhole}` par détection — et G7 dit qu'elle est incomplète (le repli `ground_ego→pinhole` n'écrit
   rien). `binding pure|app` décrit la **fonction**, pas la donnée. La généralisation est une facette
   sur les sorties existantes (`PortSpec` : grandeur, σ, domaine), **pas un 9ᵉ registre**.
4. **Le risque de dégradation est réel et a deux noms** : le **biais** (un levier biaisé tire la
   fusion au lieu de s'annuler — `H_classe` d'une camionnette, l'erreur FOV ×3,6) et la
   **corrélation** (N leviers issus de la même source = illusion de N confirmations). D'où : gain
   probable **uniquement mesuré levier par levier** — la règle `§2a` (« la bascule ne conclut rien,
   la métrique conclut ») étendue à chaque levier.
5. **« Calculer, stocker, basculer sans recalculer »** est déjà le patron (profondeur : ANALYSE →
   CALCULS → AFFICHAGE, décision 2026-08-05) et c'est le **seul** qui rende la fusion praticable :
   chaque levier stocke son estimation une fois, la fusion est un calcul CPU rejouable, une bascule
   ne rejoue que la fusion — sinon comparer 10 leviers = 2¹⁰ ré-analyses.

Ordre de travail retenu (Fabien, 2026-09-05) : **inventaire (cette section) → filtrage navette
(§D.1, après le test §D.3) → facette estimateur (§E.1/3) → fusion.**

**État au 2026-09-09 — la facette estimateur (E.1, E.3) est LIVRÉE, la fusion (E.2, E.4) a son
premier consommateur.** `PortSpec` porte `estimates` / `uncertainty` / `derived_from` /
`estimate_field` (vocabulaires fermés dans `function_catalog.py`, la même validation au catalogue
et au kind manifeste `function`) ; `wama_data/functions/fusion/estimates.py::fuse_estimates`
pondère en 1/σ² (vectoriel pour un cap), **refuse** deux sources qui partagent une donnée native
(E.2 : leviers 1 et 40 ne se fusionneront jamais), **écarte** ce qui n'est pas chiffré. Les
neuf producteurs de §C déclarés : σ chiffrées pour le cap filtré (levier 15, 3° mesurés sur
trace synthétique — provisoire) et le pinhole (levier 1, ±20 %) ; `declared` pour les sept
autres, parce que la colonne « mesure A/B » de §C dit « aucune » — la facette ne ment pas à la
place du relevé. **Aucun appelant dans la chaîne encore** : les deux sources de cap
indépendantes (levier 15, `ego_rotation`) ne sont pas câblées ensemble (§CHANGELOG 2026-09-09).

### F. Les modèles IA de la chaîne (chronologie, ce qu'ils apportent)

| ordre | modèle | passe | entrée | sortie | apport à la vue de dessus | état |
|---|---|---|---|---|---|---|
| 1 | **YOLO** (ultralytics, `profile.model_path`) + **BoTSORT** | `yolo_detect` | frame | bbox, classe, confiance, `track_id` par caméra | l'objet et sa hauteur (→ distance) ; l'identité locale (→ tracking) | CÂBLÉ |
| 2 | **YOLOPv2** (TorchScript, CAIC-AD) | `yolopv2_lanes` | frame avant (ou 4) | polygones zone roulable + lignes de voie | voie de la navette et des objets ; masque roulable pour le plan de sol profondeur | CÂBLÉ |
| 3 | **SAM3** (prompts texte) | `sam3_markings` | frames dans les fenêtres | polygones `stop_line`/`crossing` | bornes d'intersection en monde ; amers du recalage ortho ; **et** homographie DLT (§D.2) | CÂBLÉ |
| 4 | **SAM3 sur orthophoto IGN** | `ortho_recalage` (et bouton recalage) | tuiles WMTS z19 | crossings géoréférencés | l'échelle/position **absolue** que 2a ne donne pas | MESURE, appliquée par la passe `ortho_correction` sous ⚑ `ortho_correction` (OFF) depuis le 2026-09-28 (corrigé le 2026-10-31 : « MESURE SEULE ») |
| 5 | **ZoeDepth-KITTI** (défaut depuis le 2026-09-28, `depth_engine.py:56`) / **Apple Depth Pro** (au choix, `config['depth_model']`) | `depth` / `depth_calc` | frames échantillonnées | carte métrique + focale | plan de sol (angle) sans stationnés ; 3ᵉ source de distance ; discriminant reflets | exécuté 2026-09-28 : **sortie inexploitable sur ce rig** (route à 0,2–1 m, champ estimé faux ×2 avant/arrière) — §[E] |
| 6 | **NVIDIA LocateAnything-3B** (détection open-vocab) | — | — | — | amers élargis pour 2b (lignes d'arrêt, flèches, îlots) ; auto-labeling | ~~poids présents, capacité absente (`capabilities={}`, `backend_ref` vide, PoC seul)~~ → **backend au contrat commun écrit le 2026-09-08** (`wama/common/backends/locate_anything_backend.py`), jamais chargé en réel (« non éprouvé de bout en bout », l. 24) ; **aucun consommateur** côté cam_analyzer ni anonymizer (`wama/anonymizer/tasks.py:203`) — corrigé le 2026-10-31, ligne de catalogue non relue en base — licence non-commerciale |

---

## Conception & justification (design — absorbé de l'ex-`DISTANCE_DESIGN`)

> Raisonnement fondateur du chantier distances/vue-de-dessus. **Générique** (méthode, pas valeurs) ;
> les valeurs ENA_CASA sont dans `projects/ENA_CASA.md`. L'ancien doc est archivé.

### Décisions actées
1. **Option B (homographie sol)** comme méthode cible de distance, avec **fallback pinhole + lissage**
   quand la géométrie n'est pas calculable ou désactivée.
2. **Une primitive unifie tout** : projeter le **point-sol** de l'objet (centre-bas de bbox, supposé
   au sol) par l'homographie `H` (image→plan-sol) → position `(X, Y)` dans le repère navette. Distance,
   vitesse, TTC, vue de dessus et filtrage stationnés en découlent.
3. **`H` est constante par caméra** (montage rigide + sol plan) → les marquages **accumulent des
   correspondances dans le temps** pour estimer **une seule `H` stable** (auto-calibration en ligne),
   pas une `H` par frame.
4. **Sources hiérarchisées + confrontation** (chaque source émet `(valeur, confiance)`) : calibration
   utilisateur > lignes de voie (YOLOPv2) > passages piétons (SAM3) > **pinhole + lissage** (dernier
   recours, jamais faux « d'un coup »). Désaccord fort lignes⟷pinhole → segmentation douteuse → fallback.
5. **La calibration précise n'est PAS requise** : `H` estimée depuis les lignes **absorbe intrinsèques
   + extrinsèques**. L'échelle métrique vient des marquages (largeur voie + période pointillés, défauts
   normes FR). Seule contrainte : une caméra fisheye doit être **redressée d'abord**.
6. **Toutes les références métriques et dimensions sont surchargeables au profil** (idéalement mesurées).
7. **Fusion IMU (accéléromètre) + GPS** pour l'ego-pose : améliore vitesse propre et trajectoire, donne
   le tilt (pitch/roll via gravité). **N'apporte PAS le cap** (pas de gyro) → cap = course GPS en
   mouvement, tenu au dernier connu à l'arrêt.
   ⚠ **DÉCISION NON APPLIQUÉE** (mesuré 2026-09-05) : le design la déclarait faite (schéma
   `GPS + IMU ──▶ ego_pose.py (fusion)`), le code l'a **préparée** (parse + stockage + `use_imu`) et
   **jamais câblée**. C'est une intention, pas un état — voir §INVENTAIRE D.1 et levier 16.
   → **En partie réalisée le 2026-09-11** : l'accéléromètre est consommé comme COMMANDE du filtre
   navette (⚑ `imu_command`, OFF, §D.4 ⑦ ; `utils/features.py:444`) ; `profile.use_imu` reste sans
   effet (noté le 2026-10-31).
8. **Vue de dessus** = tracé des `(X, Y)` autour d'une silhouette navette dimensionnée (profil).
9. **Filtrage véhicules d'intérêt** — règle `of_interest` (implémentée, non destructive) : chaque
   segment d'intersection est tagué `of_interest = (event_type ∈ {insertion, wait}) ET (classe ∈
   ROAD_USER_CLASSES)`. Les `turn` (traversée sans interaction) et faux positifs COCO → masqués par
   défaut (bascule « Afficher tout »). Mesuré P97 : 130 segments → 5 d'intérêt.

### L'insight fondateur (2 inconnues, 2 sources — ne jamais confondre)
- **L'ANGLE (tangage/roulis)** se récupère par le **MOUVEMENT seul**, sans vérité terrain (un objet
  statique vu à plusieurs distances doit se projeter au même point monde ; ego-motion GPS = ancre).
  Contraint fortement l'angle mais **aveugle à l'échelle**.
- **L'ÉCHELLE ABSOLUE** exige des objets de **géométrie connue au sol** (passages ~50 cm, lignes à
  intervalles normalisés) = mètres-étalons. Le mouvement ne peut PAS la déduire (limite mathématique).

### Terminologie distances (actée)
- `dist_longitudinal_m` = **Y** (projection instantanée sur l'axe navette).
- `dist_lateral_m` = **X** (écart latéral).
- `dist_euclid_m` = **‖(X, Y)‖** (distance directe / euclidienne — préféré à « rectiligne »).
