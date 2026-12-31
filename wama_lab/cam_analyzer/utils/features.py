"""
Registre des bascules cam_analyzer — comparer AVEC/SANS chaque amélioration.

Mécanisme générique : `wama/common/utils/feature_flags.py`. Surcharges stockées dans
`AnalysisSession.config['features']` (endpoint `set_features`, panneau ⚑ Modes de la
vue de dessus). Un flag absent de la config retombe sur son défaut.

Règle : toute amélioration COMPARABLE du positionnement/cap/distances passe par une
bascule déclarée ici (jamais de if ad hoc dispersé) — voir CAM_ANALYZER_CHANGELOG.md.
"""
from wama.common.utils.feature_flags import (Feature, FeatureFamily, RECOMPUTE_SCOPES, resolve,
                                             is_enabled as _is_enabled, describe as _describe,
                                             sanitize_overrides, read_by as _read_by,
                                             with_legacy as _with_legacy)

# Passes qui LISENT chaque bascule (`processes`) : la changer les périme au panneau, et seulement
# elles — l'aval suit par la cascade du pipeline. MESURÉ le 2026-10-13 (graphe d'appels depuis la
# tâche de chaque passe, lectures `enabled(...)` / `<état>.get(...)`), puis vérifié à la main là où
# un argument coupe la lecture : `effective_gps_track(lane_map=False)` (la passe « Recalage voie +
# carte » ne lit pas sa bascule), `ortho=False` (le recalage ortho ne lit pas la sienne). Tenu par
# `tests_feature_scopes`.
#: placent quelque chose avec la pose navette et la géométrie des caméras
PLACEMENT_READERS = ('camera_intrinsics', 'depth_calc', 'lane_map_recalage', 'ortho_recalage',
                'ortho_correction', 'marking_control', 'global_tracking', 'indicators')
#: … qui prennent la pose SANS les recalages voie et ortho (`effective_gps_track(lane_map=False)`) :
#: ces deux bascules ne les périment pas — le contrôle des caméras joue les deux poses lui-même
UNCORRECTED_TRACK_READERS = ('marking_control',)
#: relisent la trajectoire de la NAVETTE (trace GPS effective) sans placer d'objet par caméra — les
#: bascules qui façonnent cette trajectoire les périment aussi (2026-10-29)
SHUTTLE_TRACK_READERS = ('vehicle_tables',)
#: … plus les passes qui mesurent DANS LE REPÈRE DE LA CAMÉRA, sans pose navette : le champ, la
#: distorsion et l'échelle des distances y changent la mesure (2026-12-18, « Dimensions des objets ») ;
#: le bras de levier et l'orientation de montage, non (`tests_feature_scopes.MEASURED_NOT_DECLARED`).
CAMERA_FRAME_READERS = PLACEMENT_READERS + ('object_dimensions',)
TRACKING = ('global_tracking',)

FEATURES = [
    Feature('fov_dist_correction', 'Correction FOV distances',
            "Corrige les distances annotées avec un ancien FOV V supposé "
            "(caméras latérales : ×3,6 trop courtes). OFF = distances brutes stockées. Immédiat sur "
            "les objets non suivis ; le tracking 360° la lit aussi : les objets suivis changent au "
            "prochain « Tracking 360° ».",
            default=True, scope='hybrid',
            processes=CAMERA_FRAME_READERS),
    Feature('mount_lever_arm', 'Bras de levier caméras',
            "Positions de montage réelles des caméras (antenne GPS à l'arrière, caméra "
            "avant +4,5 m). OFF = toutes les caméras supposées à l'antenne. Immédiat sur les objets "
            "non suivis ; le tracking 360° la lit aussi : les objets suivis changent au prochain "
            "« Tracking 360° ».",
            default=True, scope='hybrid',
            processes=PLACEMENT_READERS),
    Feature('heading_ratio', 'Cap par ratio de bbox',
            "Cap des lents/stationnés estimé par le ratio largeur/hauteur de bbox, fondu "
            "avec la trajectoire selon la vitesse. OFF = trajectoire seule (cap figé à "
            "l'arrêt).",
            default=True, scope='live'),
    Feature('server_heading', 'Cap = trajectoire lissée (serveur)',
            "Le cap d'un véhicule qui roule (≥ 0,5 m/s) vient de la vitesse LISSÉE de TOUTE sa "
            "trajectoire (Kalman + RTS du tracking 360°), et non des quelques images que la page "
            "vient d'afficher : un saut dans la vidéo ne le fait plus retomber sur le cap de la "
            "navette, et il n'est plus bruité. OFF = cap tiré de la trace affichée (historique). "
            "Exige un « Tracking 360° » postérieur au 2026-10-02.",
            default=True, scope='live'),
    Feature('antenna_lever', "Levier d'antenne GPS",
            "Le point GPS est l'ANTENNE (coin arrière droit sur le rig ENA), pas le centre "
            "du véhicule : tout le repère est ramené au centre arrière via le levier déclaré "
            "(config gps_antenna). Corrige un biais systématique ~1 m vers la droite. La navette "
            "bouge tout de suite ; les objets suivis au prochain « Tracking 360° ».",
            default=True, scope='hybrid',
            processes=PLACEMENT_READERS + SHUTTLE_TRACK_READERS),
    Feature('gps_latency', 'Latence du GPS compensée',
            "Une position GPS arrive en retard sur l'image qu'elle accompagne (latence du récepteur) : "
            "la navette était dessinée en ARRIÈRE de ce que montrent les caméras, de vitesse × retard. "
            "La synchro vidéo → GPS ajoute ce retard, MESURÉ par la passe « Cap visuel » (rotation vue "
            "par la caméra avant contre cap GPS, en virage). Mesuré le 2026-10-13 sur ENA_CASA : "
            "+0,55 s (+0,3 à +0,45 s par l'accéléromètre et la vitesse Doppler, même sens), soit "
            "~1,8 m à 12 km/h. La navette bouge tout de suite ; les objets suivent au prochain "
            "« Tracking 360° ». OFF = synchro du .rec seule.",
            default=False, scope='hybrid',
            processes=PLACEMENT_READERS + ('intersection_windows',) + SHUTTLE_TRACK_READERS),
    Feature('artifact_filter', 'Filtre reflets/artefacts',
            "Masque les détections collées à l'image (reflets de vitrage : bbox immobile "
            "pendant que la navette avance). Le marquage/exclusion du tracking s'applique "
            "au prochain calcul des indicateurs ; le masquage à l'affichage est immédiat.",
            default=True, scope='hybrid',
            processes=TRACKING),
    Feature('weak_large_boxes', 'Masquer les grandes boîtes faibles sans piste',
            "Sous le filtre des reflets, masque aussi à l'affichage les boîtes de plus de 25 % de l'image "
            "à confiance < 0,35 qui ne portent AUCUNE piste (reflets qui clignotent, façade prise pour un "
            "train, trottoir). Mesuré le 2026-12-26 sur ENA_CASA, 200 boîtes jugées sur la vidéo : sans "
            "piste, 110 fausses sur 111 ; portées par une piste, 18 sur 89 étaient de vrais véhicules "
            "proches coupés par le bord — celles-là restent visibles. Le tracking 360° n'associe déjà pas "
            "les boîtes sans piste : rien ne change aux trajectoires ni aux indicateurs. Le compte par "
            "caméra est dit en console au « Tracking 360° ».",
            default=False, scope='live'),
    Feature('anchor_heading', 'Cap serveur des stationnés',
            "Cap des véhicules garés = consensus axial du ratio de bbox sur TOUTE la vie "
            "du track (calculé par le tracking 360°), au lieu de l'estimation frame par "
            "frame au rendu.",
            default=True, scope='live'),
    Feature('auto_ground_calib', 'Calibration sol auto (pitch)',
            "Position des objets par PROJECTION SOL (angle caméra estimé automatiquement "
            "depuis le mouvement + véhicules stationnés) au lieu du pinhole (hauteur de "
            "bbox). Étape 2a : corrige l'angle (gain ×5 mesuré) ; l'échelle absolue viendra "
            "des marquages ortho. Recalcule la calib au tracking si absente.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('stable_ground_calib', "Calibration sol gardée d'un tracking à l'autre",
            "Sous « Profondeur monoculaire », une caméra sans plan de profondeur se rabat sur la recherche "
            "homographique : un repli prévu. Mais le tracking y voyait une source fausse et refaisait TOUTE "
            "la calibration sol à chaque calcul, sur les immobiles de référence du calcul précédent : "
            "l'inclinaison et la hauteur des caméras changeaient d'un tracking à l'autre sans que rien "
            "d'autre ne change (mesuré le 2026-12-23 sur ENA_CASA : gauche 20° → 24° et 2,3 → 2,5 m, "
            "arrière 18,5° → 17,5° et 2,3 → 2,4 m, droite 16,5° → 16°). Cochée, la calibration n'est "
            "refaite que si elle manque, si la géométrie d'une caméra a changé, ou quand on coche ou "
            "décoche « Profondeur monoculaire ». Une inclinaison mesurée sur les passages piétons "
            "(« Inclinaison des caméras par la longueur des passages piétons ») reste alors valable d'un "
            "calcul à l'autre : elle est refusée quand la hauteur de calibration a changé depuis la mesure. "
            "La passe « Calculs profondeur » la garde aussi (elle mesure le plan des cartes sans remplacer "
            "celui en service). Pour la refaire : décocher, relancer « Calculs profondeur », recocher.",
            default=False, scope='compute',
            processes=('depth_calc',) + TRACKING),
    Feature('stable_learned_measures', "Mesures apprises gardées d'un tracking à l'autre",
            "Chaque tracking 360° apprend sur ses garés deux mesures qu'il range pour le SUIVANT : "
            "l'inclinaison des caméras (⚑ Inclinaison des caméras par l'écartement des garés) et les courbes "
            "de distance (⚑ Distances corrigées par la portée). Deux calculs de suite ne donnaient donc "
            "jamais le même résultat, sans que rien d'autre ne change. Mesuré le 2026-12-26 sur ENA_CASA, "
            "sans rien écrire : le calcul suivant aurait compté 658 garés au lieu de 615 et 12,7 % de mobiles "
            "à plus de 3 m de la chaussée au lieu de 8,9 % (à 15-25 m). Cochée, les mesures en place servent "
            "et restent ; celles de chaque calcul sont dites en console et au résumé, comme contrôle. Elles "
            "ne valent que sous la calibration où elles ont été apprises : si la calibration sol ou la "
            "géométrie d'une caméra change, elles sont écartées, puis réapprises. Garder n'est pas choisir "
            "la meilleure valeur : c'est rendre deux calculs comparables. Sous « Profondeur monoculaire », "
            "cocher aussi « Calibration sol gardée d'un tracking à l'autre », sinon elles sont écartées à "
            "chaque calcul. Pour les réapprendre : décocher, relancer, recocher.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('ortho_correction', 'Recalage GPS par marquages ortho',
            "Applique à la trajectoire l'offset mesuré à l'étape 2b (passages piétons de "
            "l'orthophoto IGN vs caméra) — l'ÉCHELLE/POSITION absolue que 2a ne peut pas "
            "donner. La médiane globale est tenue pour un biais de PROJECTION caméra et "
            "n'est PAS appliquée ; seul l'écart LOCAL par intersection corrige le GPS, "
            "interpolé entre intersections et atténué là où le ciel est dégagé (hauteurs "
            "BD TOPO). Calculé par la passe « Correction de trajectoire ortho » ; la bascule "
            "choisit de l'appliquer, au tracking comme à l'affichage. OFF = trajectoire "
            "brute, l'offset restant mesuré et rapporté.",
            default=False, scope='hybrid',
            processes=tuple(p for p in PLACEMENT_READERS if not p.startswith('ortho_')
                            and p not in UNCORRECTED_TRACK_READERS) + SHUTTLE_TRACK_READERS),
    Feature('abeam_anchors', 'Correction ortho : navette au niveau du passage piéton',
            "La correction de trajectoire ortho prend ses ancres là où la navette est AU NIVEAU d'un "
            "passage piéton, vu par les caméras latérales (passe « Contrôle des caméras ») : l'erreur de "
            "distance des caméras s'y annule, et chaque passage dit son incertitude. Seuls les passages "
            "qui la disent (au moins trois secondes d'images au niveau du passage) font une ancre, à "
            "poids entier sur ±60 s. Comme avant, la part commune à tous les passages (antenne, montage, "
            "latence) n'est PAS appliquée : seul l'écart propre à chaque passage corrige le GPS. Mesuré le "
            "2026-12-23 sur ENA_CASA (7 passages) : l'écart de la caméra AVANT, contrôle indépendant, se "
            "disperse de 1,19 m sans correction, 0,96 m avec les ancres de la caméra avant, 0,53 m avec "
            "celles-ci. OFF = ancres tirées du bord proche vu par la caméra avant, atténuées par le "
            "masque de ciel (comportement historique). Lancer « Contrôle des caméras » puis « Correction "
            "de trajectoire ortho » ; s'applique sous ⚑ Recalage GPS par marquages ortho.",
            default=False, scope='compute',
            processes=('ortho_correction',)),
    Feature('abeam_front_fallback', 'Correction ortho : caméra avant là où aucun passage au niveau',
            "Sous ⚑ Correction ortho : navette au niveau du passage piéton, les passages qu'aucune de ses "
            "ancres n'atteint (à 60 s ou plus de chacune) reprennent l'ancre tirée de la caméra AVANT, "
            "calculée comme quand la bascule « navette au niveau » est éteinte : écart propre au passage, "
            "atténué par le masque de ciel. Entre deux instants, une ancre reprise et une ancre au niveau "
            "se mélangent comme deux ancres quelconques. Si « Contrôle des caméras » n'a jamais tourné, la "
            "correction échoue en le disant, repli compris ; si aucun de ses passages ne dit son "
            "incertitude, la caméra avant reprend tous les siens. Mesuré le "
            "2026-12-23 sur ENA_CASA : 7 passages sur 14 (fenêtres 9, 10, 14, 18, 21, 25, 26) n'ont aucune "
            "ancre au niveau et perdaient leur correction (0,3 à 1,5 m) ; rendue, elle change 8 insertions "
            "sur 151, toutes dans ces fenêtres, sans gain ni perte mesurable ailleurs. Le contrôle par la caméra avant "
            "reste fait sur les seules ancres au niveau, qu'il est seul à pouvoir juger. OFF = ces passages "
            "sans correction. Sans effet si la bascule « navette au niveau » est éteinte.",
            default=False, scope='compute',
            processes=('ortho_correction',)),
    Feature('marking_axis_snap', 'Passages piétons calés sur le corridor',
            "Un passage piéton agrégé en monde (SAM3, toutes caméras, tous passages) prend "
            "l'orientation la plus proche de la rue de la navette ou de sa perpendiculaire, et une "
            "longueur bornée à une chaussée — l'axe du nuage de points dérivait (diagonales, "
            "traits étirés le long de la rue). OFF = axe principal du nuage. Sert l'affichage ET "
            "le recalage ortho, qui mesure sur ces marquages.",
            default=True, scope='compute',
            processes=('ortho_recalage', 'global_tracking')),
    Feature('gps_bias_kalman', 'Biais GPS lissé (Kalman)',
            "Le recalage voie + carte estime le BIAIS du GPS (est, nord) comme un état lent, "
            "observé par chaque ancre dans la seule direction perpendiculaire à la route : des "
            "routes d'orientations différentes (virage, giratoire) rendent les deux composantes "
            "observables, et la correction est portée dans les zones SANS ancre (boucle de "
            "retournement, carrefour) tant que son incertitude reste faible. OFF = correction "
            "interpolée entre ancres proches, nulle loin d'elles. Relancer la passe « Recalage "
            "voie + carte ».",
            default=True, scope='compute',
            processes=('lane_map_recalage',)),
    Feature('same_camera_exclusion', "Une boîte par véhicule et par image (tracking)",
            "Dans une même image d'une même caméra, deux détections sont deux objets : le tracking "
            "360° ne les fond plus dans le même véhicule (la fusion de doublons reste permise ENTRE "
            "caméras). OFF = une file de voitures garées proches pouvait porter un seul numéro.",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('chain_lock_priority', 'Tracking : les objets déjà suivis d\'abord',
            "Dans chaque image, les détections d'une trajectoire DÉJÀ suivie récupèrent leur numéro "
            "avant que les nouvelles ne cherchent le véhicule le plus proche. Sans cet ordre, une "
            "nouvelle détection traitée en premier pouvait prendre le numéro d'un véhicule suivi, qui "
            "devait alors en changer : un même véhicule éclaté sur plusieurs numéros. A/B : "
            "« Continuité du suivi » en console (chaînes éclatées, doublons, recollement). "
            "Mesuré sur ENA_CASA (2026-10-01) : chaînes éclatées 867 → 724. À remesurer : ce jour-là, "
            "aucun compteur ne voyait deux véhicules fondus sous un même numéro (compté depuis le 03/10).",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('birth_same_camera_guard', 'Tracking : un véhicule déjà vu par la caméra ne s\'absorbe pas',
            "Une NOUVELLE trajectoire d'une caméra ne peut pas rejoindre un véhicule que cette même "
            "caméra voit déjà par une autre trajectoire (vue il y a moins de 0,5 s) : c'est un autre "
            "objet. Sans cette garde, une trajectoire née pendant une détection manquée du voisin s'y "
            "fondait, puis les deux se disputaient le numéro. Une boîte qui recouvre la dernière de "
            "l'autre trajectoire reste permise (le détecteur a changé de numéro pour le même véhicule). "
            "Mesuré sur ENA_CASA avec la précédente (2026-10-01) : chaînes éclatées 867 → 597, doublons "
            "28 → 25, relais ratés 39 → 38 ; à remesurer comme la précédente (véhicules fondus sous un "
            "même numéro, comptés depuis le 03/10 seulement). A/B : « Continuité du suivi ».",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('split_reused_track_ids', 'Un numéro de piste repris plus loin = un autre véhicule',
            "Le suivi par caméra repart à 1 à chaque intersection : le même numéro désigne ensuite un autre "
            "véhicule. Un numéro revu après plus de 4 s compte désormais pour un autre véhicule dans les "
            "événements de voie, la vitesse et le TTC par caméra, les segments temporels, et les indicateurs "
            "d'un objet sans identité 360°. Mesuré le 2026-12-26 sur ENA_CASA : l'événement de voie le plus "
            "long passe de 7 235 à 63 s, le conflit le plus long de 7 022 à 26 s (963 → 1 087 conflits, "
            "411 → 413 critiques) ; à l'arrière, 13 899 TTC sous 3 s venaient de la distance du véhicule "
            "précédent. Le tracking 360° et ses trajectoires ne la lisent pas. OFF = un numéro, un véhicule, "
            "sur toute la vidéo. Relancer « Évènements de voie », « Distance / vitesse / TTC » et la suite.",
            default=True, scope='compute',
            processes=('lane_events', 'distance', 'temporal_segments', 'indicators'), legacy=False),
    Feature('class_family_gate', 'Porte de famille de classe (tracking)',
            "Le tracking 360° ne relie jamais un deux-roues (moto, vélo) à un quatre-roues "
            "(voiture, camion, bus) ni à un piéton : ni au rattachement d'une nouvelle chaîne, "
            "ni au recollement de tracklets. La famille comparée est la DOMINANTE du track "
            "(votes pondérés, établie seulement au-delà d'un seuil) — une image mal classée "
            "ne ferme rien. OFF = association sur la seule position (motos fondues dans une "
            "voiture voisine et affichées « car »).",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('ghost_on_smoothed', 'Fantômes sur la trajectoire lissée',
            "Les fantômes (positions reconstituées dans un trou de détection) sont interpolés "
            "entre les deux points LISSÉS qui encadrent le trou — ceux-là mêmes que "
            "l'affichage dessine — au lieu des positions brutes : l'objet ne saute plus à "
            "l'entrée et à la sortie du fantôme. OFF = interpolation entre positions brutes "
            "(saut mesuré p90 2,25 m, p99 9,1 m). Les fantômes tombés dans l'emprise de la "
            "navette sont retirés dans les deux cas (physiquement impossibles).",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('map_buildings', 'Bâtiments sur la carte',
            "Dessine les emprises des bâtiments BD TOPO autour de la navette sur la vue de "
            "dessus (IGN, chargées par zone). Ce sont eux qui dévient le GPS en canyon urbain "
            "et qui fondent le masquage satellite de la correction ortho : les voir aide à "
            "juger une trace. Affichage seul.",
            default=False, scope='live'),
    Feature('visual_heading', 'Cap visuel (rotation vue par la caméra avant)',
            "Sous 1 m/s le cap GPS ne vaut rien et le filtre navette le TENAIT. Avec cette bascule, "
            "il est propagé par la rotation VUE par la caméra avant (passe « Cap visuel ») tant que "
            "la navette roule — arrêtée, elle ne tourne pas. Mesuré sur 115 segments : erreur de "
            "cap p90 30,5° → 16,9°, vrais virages 30° → 14°. Exige la focale mesurée (passe "
            "« Champ des caméras »). Appliqué au prochain calcul du filtre (« Indicateurs »).",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('measured_camera_fov', 'Champ des caméras MESURÉ',
            "Utilise le champ de vue des caméras avant/arrière MESURÉ sur la session (passe "
            "« Champ des caméras » : rotation vue dans l'image contre cap GPS en virage) au lieu "
            "de la fiche technique (110° pour la caméra avant, mesurée ~75°). Change le latéral des "
            "objets, les largeurs de voie vues, le cap par ratio et la projection sol : "
            "calibration sol, recalage voie + carte et calculs sont à rejouer après bascule.",
            default=False, scope='hybrid',
            processes=CAMERA_FRAME_READERS),
    Feature('cut_box_inner_edge', 'Boîtes coupées par le bord INTÉRIEUR',
            "Une boîte coupée par le bord de l'image était placée au centre de sa partie VISIBLE, trop vers "
            "l'intérieur. On part de son bord intérieur (non coupé) et on prolonge de la demi-étendue "
            "apparente du véhicule. Constat du 2026-10-03, 519 s : une voiture coupée au bord de l'avant "
            "était placée à 8,7 m de la mesure de la latérale qui la voyait entière — le passage de relais "
            "ratait (G449 / G473).",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('lens_distortion', 'Distorsion des objectifs',
            "Applique la distorsion radiale de chaque caméra (session : `camera_distortion`) à la "
            "projection sol, à la calibration et au placement pinhole. Mesuré le 2026-10-03 : sans elle, "
            "une voiture GARÉE qui traverse l'image d'une latérale « avance » de 17 % (gauche) à 22 % "
            "(droite) du trajet de la navette — elle semble la suivre ; les bords de l'image, là où se font "
            "les passages avant ↔ latérales, sont les plus faux. Calculs à rejouer après bascule.",
            default=False, scope='compute',
            processes=CAMERA_FRAME_READERS),
    Feature('parked_long_exposure', 'Garés en « pose longue »',
            "Un garé ne bouge pas : comme un temps de pose long en photographie, il se juge sur TOUTES ses "
            "observations. Le suivi image par image coupe un objet immobile en fragments (sorties de champ, "
            "relais entre caméras, détections manquées) — trop brefs, ils n'étaient pas reconnus garés, ou "
            "devenaient plusieurs garés au même endroit. Les fragments HORS VOIES qui ne roulent pas et dont "
            "les positions coïncident (moins de 1,5 m, même famille, jamais vus ensemble par une caméra) sont "
            "réunis avant de juger ; la position fixe et le cap se prennent sur l'ensemble. Exige ⚑ « Garés = "
            "hors des voies ». Mesure : « garés en double » (ancres à moins de 2 m). Tracking à rejouer.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('parked_twin_merge', 'Garés en double réunis',
            "Deux garés retenus à moins de 2 m peuvent être UN objet compté deux fois : le suivi a changé "
            "d'identifiant en cours de route, ou deux caméras ne l'ont pas recollé — il s'affiche alors en "
            "deux positions fixes voisines. Sont réunis les garés de même famille vus en même temps par deux "
            "caméras, ou au cours d'un même passage de la navette (observations à moins d'une minute) ; "
            "jamais deux boîtes d'une même image (deux voitures côte à côte), jamais deux garés vus seulement "
            "à des passages différents. Chaque membre d'un groupe doit être proche de tous les autres : une file "
            "de garés ne s'enchaîne pas. Mesuré le 2026-10-28 sur ENA_CASA : 35 suspects sur 336 "
            "paires, 31 garés réunis, 3 suspects restants. "
            "Mesure : « garés en double » (suspects). Tracking à rejouer.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('trajectory_twin_merge', 'Trajectoires jumelles réunies (doublons)',
            "Un même véhicule vu par deux caméras (recouvrement avant ↔ latérale, au bord des images) peut "
            "recevoir deux identifiants qui roulent côte à côte : affiché deux fois, avec des fantômes qui ne "
            "se rejoignent pas. Deux identifiants restés proches (médiane < 2 m, au moins 12 images), jamais "
            "vus ensemble comme deux boîtes d'une même image, qui ROULENT dans le même sens (< 30°), sont "
            "réunis — jugés contre tout le groupe, jamais une voiture avec un deux-roues. Les immobiles "
            "relèvent de la « pose longue ». Mesure : les doublons (paires proches entre caméras). Tracking à "
            "rejouer.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('measured_lens_distortion', 'Distorsion des objectifs MESURÉE (lignes droites)',
            "La distorsion de CHAQUE caméra (les quatre) est mesurée sur ses propres images, sans mire : une "
            "arête droite du décor (bordure, marquage, façade) est droite dans une image sans distorsion ; "
            "la distorsion qui redresse le mieux les contours loin du centre est retenue (passe « Champ des "
            "caméras »). Elle remplace la saisie quand la mesure est nette. Mesuré le 2026-10-06 sur ENA_CASA : "
            "avant 0,69 et arrière 0,55 (saisies à 0), gauche 0,53 (saisie 0,5, mesurée aussi le 03/10 par "
            "les garés), droite 0,62 (saisie 0,7). Rejouer la passe « Champ des caméras », puis la calibration "
            "sol et le tracking.",
            default=False, scope='compute',
            processes=CAMERA_FRAME_READERS),
    Feature('vehicle_center_placement', 'Véhicules placés par leur CENTRE',
            "Une caméra place un véhicule par le bas de sa boîte : le contact au sol de la face qu'elle "
            "VOIT. Vu de profil il était placé une demi-largeur trop près (≈ 0,9 m), vu de dos une "
            "demi-longueur (≈ 2,25 m) — et dessiné centré sur ce point, donc à moitié sur la voie pour "
            "un garé vu par une latérale, qui n'était alors jamais reconnu garé. Le point est repoussé "
            "le long de la ligne de visée jusqu'au centre (axe : vitesse du véhicule s'il roule, sinon "
            "parallèle à la navette). Change tous les placements : calculs à rejouer après bascule.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('stitch_one_to_one', 'Recollement un pour un',
            "Le recollement des morceaux de trajectoire (un objet coupé en deux, par exemple en "
            "zone aveugle) ne prolonge une fin de trajectoire qu'UNE fois, et jamais vers un groupe "
            "dont un membre est présent au même moment. Sans cela, des recollements en chaîne "
            "fusionnaient des dizaines de véhicules en un seul (mesuré le 2026-10-03 : 46 478 "
            "allers-retours entre objets distincts sous un même numéro, 581 avec la bascule ; doublons "
            "et relais ratés inchangés). ON par défaut : c'est la correction d'un défaut, pas une option.",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('duplicate_chain_merge', 'Doublons de détection fondus',
            "Le détecteur suit parfois UNE voiture par deux chaînes (deux boîtes superposées dans la même "
            "image) : la seconde recevait son propre numéro de véhicule, puis le recollement pouvait la "
            "prolonger vers une autre voiture, et le comblement traçait entre les deux une trajectoire "
            "inventée. Constat du 2026-10-04, 525,1 s : G459, « un fantôme qui ne correspond à aucun "
            "véhicule » — deux images collées à G449, recollées 5,7 s plus tard à une voiture de l'arrière. "
            "Un numéro COURT (au plus ~1 s d'observations) qui n'est qu'un doublon (boîtes superposées, "
            "moins de 2 m) est fondu dans l'autre AVANT le recollement ; deux numéros vus une seule fois "
            "séparés dans une même image ne le sont jamais. Tracking à rejouer après bascule.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('stitch_bidirectional', 'Recollement dans les DEUX sens',
            "Deux morceaux de trajectoire sont jugés comme UNE trajectoire : en plus de prolonger la fin "
            "de A jusqu'au début de B, on ramène B en arrière (sa vitesse estimée sur ses premières "
            "secondes) jusqu'à la fin de A, et le meilleur raccord compte — entre deux morceaux qui "
            "ROULENT (≥ 3 m/s), et jamais s'ils vont en sens opposés ; les morceaux lents gardent la "
            "règle d'avant. Constat du 2026-10-05 : la Twingo G1588 (1780 s) qui ACCÉLÈRE pour doubler "
            "(~3 puis 6,5 m/s à l'arrière, 11 m/s à l'avant) — A prolongé la manquait de 9,4 m. "
            "Tracking à rejouer après bascule.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('range_correction', 'Distances corrigées par la portée (mesure automatique)',
            "À chaque calcul du tracking, la justesse des distances est MESURÉE automatiquement, par "
            "caméra et par méthode (projection sol, hauteur de boîte), sur les voitures garées : une "
            "garée ne bouge pas — sa position fixe vient de ses vues proches, et l'on compare la "
            "distance mesurée de loin à la distance vraie, par tranche (4-10 … 30-40 m). La bascule "
            "corrige les distances avec la courbe du calcul PRÉCÉDENT (plausibilité vérifiée) ; la "
            "courbe d'après correction s'affiche en console (contrôle : ~1,00). Mesuré le 2026-10-05 : "
            "projection sol arrière 0,60 à 30-40 m, avant 0,78 au-delà de 20 m. Universel : rien à "
            "saisir pour une nouvelle vue caméra. Tracking à rejouer (deux fois la 1ʳᵉ fois).",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('range_curve_same_pitch', 'Courbe de portée gardée avec son tangage',
            "La courbe de portée par projection sol (⚑ Distances corrigées par la portée) juge la projection "
            "d'UN tangage : au loin, un degré déplace le point d'un quart de sa portée. Le tracking apprend "
            "dans le même calcul le tangage par l'écartement des garés (⚑ Inclinaison des caméras) et la "
            "courbe sous l'ancien tangage ; le calcul suivant appliquait les deux. Mesuré le 2026-12-20 sur "
            "ENA_CASA_P97 : arrière placé jusqu'à 36 % trop loin. La courbe retient son tangage, et chaque "
            "point projeté est RAMENÉ sous ce tangage avant d'être corrigé (géométrie du sol plat, hauteur "
            "de la caméra) — attendre un tangage identique ne corrigerait presque jamais, il bouge d'un "
            "calcul à l'autre. Une courbe d'avant le 2026-12-20 n'a pas de tangage retenu : elle attend la "
            "suivante (dit en console). La courbe par hauteur de boîte ne dépend pas du tangage. Tracking à "
            "rejouer deux fois. OFF = la courbe appliquée telle quelle, comportement historique.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('offset_pitch_calib', "Inclinaison des caméras par l'écartement des garés (mesure automatique)",
            "Une voiture garée ne bouge pas : sa distance à la trajectoire de la navette ne doit pas "
            "dépendre de la caméra qui la voit. À chaque calcul du tracking, on cherche pour chaque caméra "
            "l'inclinaison (tangage) qui ANNULE cet écart avec la caméra de référence — celle dont la "
            "projection sol et la hauteur de boîte s'accordent. La bascule applique l'inclinaison du calcul "
            "PRÉCÉDENT (si elle réduit l'écart, sur au moins 20 garés, à ±5°). Constat du 2026-10-05 : les "
            "latérales écartaient les garés de +1,3 à +1,5 m de plus que l'avant — les trajectoires droites "
            "s'incurvaient autour de la navette. Universel : rien à régler pour une nouvelle vue caméra. "
            "Tracking à rejouer (deux fois la 1ʳᵉ fois). La passe « Dimensions des objets » apprend contre "
            "la même projection sol (2026-12-19), et « Contrôle des caméras » juge les caméras sous elle "
            "(2026-12-21).",
            default=False, scope='compute',
            processes=TRACKING + ('object_dimensions', 'marking_control')),
    Feature('steady_reference_camera', "Caméra de référence choisie avec sa marge d'erreur",
            "⚑ Inclinaison des caméras par l'écartement des garés règle toutes les caméras sur UNE caméra de "
            "référence : celle dont la projection au sol et la hauteur de boîte s'accordent le mieux. Cet écart "
            "départage mal les caméras : sur ENA_CASA_P97, l'avant, la gauche et la droite y sont à égalité, à "
            "la marge d'erreur près. Le choix se jouait au hasard, puis restait : deux sessions de la même vidéo "
            "se réglaient l'une sur la gauche, l'autre sur l'avant, et leur caméra droite différait de 3,5°. "
            "Mesuré sans rien écrire : réglées sur la gauche ou la droite, les caméras mettent 33 % des mobiles "
            "hors de la chaussée le long du rayon, contre 25 % sur l'avant. Bascule cochée, la session réglée sur la "
            "gauche passe de 32,3 à 23,6 % (confirmé), avec un peu plus d'identités mêlées (3,44 → 3,84 %) et 17 % "
            "de positions jugées en moins ; sur celle déjà réglée sur l'avant, aucun écart ne sort de la marge. Cochée, l'écart est rejugé en "
            "retirant des garés au sort ; une caméra presque jamais la meilleure est écartée, et entre les "
            "autres la référence est celle qui voit le plus de garés. Les inclinaisons qui servent à juger ne "
            "doivent rien à une autre caméra ; celles réglées sous l'autre règle, cochée ou non, sont réapprises. "
            "Tracking à lancer deux fois : le premier réapprend les inclinaisons, le second les applique (les "
            "chiffres ci-dessus sont ceux du second). Sa courbe de distance reste apprise sous l'inclinaison du "
            "premier : ⚑ Courbe de portée gardée avec son tangage les accorde. Ne "
            "change un placement que si l'inclinaison par l'écartement des garés sert (⚑ Inclinaison des caméras "
            "par l'écartement des garés, ou sa jumelle du TTC).",
            default=False, scope='compute',
            processes=TRACKING + ('object_dimensions', 'marking_control', 'indicators'), legacy=False),
    Feature('marking_pitch', "Inclinaison des caméras par la longueur des passages piétons (repère sûr)",
            "Une bande de passage piéton, parallèle à la route, a la largeur du passage sur l'orthophoto. "
            "Vue entière par une caméra, sa longueur au sol ne dépend que de la caméra (inclinaison, "
            "hauteur) : ni de la pose de la navette — ses deux bouts sont vus au même instant —, ni des "
            "autres caméras. « Contrôle des caméras » mesure à chaque passage l'inclinaison qui rend aux "
            "bandes leur longueur, sur une grille autour de la calibration sol (jamais autour d'une "
            "inclinaison déjà appliquée : rien ne se relit), avec son intervalle à 95 %. Cochée, cette "
            "inclinaison remplace celle de l'écartement des garés pour les caméras où elle s'applique (au "
            "moins 20 bandes, intervalle de 2° au plus, caméra et hauteur inchangées depuis la mesure) — "
            "tracking, dimensions, TTC/PET et le contrôle lui-même ; les autres gardent la leur. Sous "
            "« Profondeur monoculaire », cocher aussi « Calibration sol gardée d'un tracking à l'autre » : "
            "sans elle, le tracking refait la calibration des caméras homographiques et leur mesure, faite "
            "à une autre hauteur, est refusée (l'arrière, le 2026-12-23). Mesuré le "
            "2026-12-23 sur ENA_CASA : avant 12,3° (11,5 à 13,0°) au lieu de 13,55°, arrière 16,8° (16,6 à "
            "17,1°) au lieu de 15,75° ; les "
            "latérales voient leurs bandes en travers du champ, où l'inclinaison ne change presque pas leur "
            "longueur : rien à mesurer. Ce que la mesure ne sépare pas : une erreur commune d'échelle "
            "(hauteur de la caméra, carte) et un masque rogné aux bouts des bandes — la console dit ce que "
            "vaut 1 % d'échelle en degrés. Le recalage par la voie et le placement monde des marquages "
            "gardent l'inclinaison de la calibration, comme sous l'écartement des garés. Rejouer le "
            "contrôle des caméras, puis le tracking.",
            default=False, scope='compute',
            processes=TRACKING + ('object_dimensions', 'marking_control', 'indicators')),
    Feature('ghost_hermite', 'Trous comblés en COURBE',
            "Un trou de suivi (≤ 6 s) était comblé par une ligne droite entre ses deux bords : le cap "
            "cassait à l'entrée et à la sortie, et la ligne pouvait couper une file de garés. La courbe "
            "part dans la direction et à l'allure de l'arrivée et rejoint la sortie de même (vitesses "
            "lissées) ; repli sur la droite si les vitesses ne sont pas cohérentes avec la distance. "
            "Tracking à rejouer après bascule.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('measured_camera_yaw', 'Orientation des latérales MESURÉE',
            "Utilise l'orientation de montage des caméras latérales MESURÉE sur la session (passe "
            "« Champ des caméras » : le mouvement de la navette, tiré de la trace, contraint les "
            "points suivis dans l'image) au lieu de l'angle saisi (±75° par défaut ; mesuré ~67,5° à "
            "droite et ~−77,5° à gauche le 2026-10-02). Refusée si la caméra avant, contrôle de la "
            "méthode, ne retrouve pas ~0°. Change le placement de tout ce que voient les latérales "
            "et les jonctions avec l'avant : calibration sol et calculs sont à rejouer après bascule.",
            default=False, scope='hybrid',
            processes=PLACEMENT_READERS),
    Feature('parked_off_road', 'Garés = hors des voies',
            "Un véhicule est GARÉ si sa position médiane est HORS de l'emprise de chaussée IGN "
            "(à plus de 0,5 m du bord) : un immobile SUR la chaussée — à un feu, dans une file, à un "
            "carrefour — peut repartir et n'est jamais garé ; piétons exclus, et un track qui "
            "AVANCE franchement (déplacement net / chemin > 0,8) aussi. Remplace les seuils "
            "d'étalement en mètres, qui mesuraient le bruit de placement plus que le mouvement. "
            "OFF = règle historique. Emprise indisponible : règle historique, dite en console. "
            "Près d'une intersection, jamais garé (règle d'origine du filtre, rétablie le 2026-10-01).",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('parked_motion_guard', 'Garés : trajectoire immobile exigée',
            "Sous « Garés = hors des voies », un track ne peut être garé que s'il ne SE DÉPLACE pas : "
            "position médiane du premier tiers contre celle du dernier tiers (le bruit de placement "
            "s'y moyenne, un vrai déplacement reste) — à partir de 5 m ET 0,5 m/s, c'est un véhicule "
            "qui roule. Demande de Fabien (2026-10-01) : un véhicule de l'intersection figé en garé "
            "est une interaction PERDUE ; mieux vaut un garé affiché mobile. Seuil non validé contre "
            "une vérité terrain — compté en console. OFF = sans cette garde.",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('parked_speed_floor', 'Garés : un mobile va à plus de 7 km/h',
            "Sous « trajectoire immobile exigée », un véhicule hors voies n'est jugé en mouvement que "
            "s'il se déplace d'au moins 5 m à plus de 2 m/s (≈ 7 km/h), au lieu de 0,5 m/s. Une voiture "
            "garée « glisse » de quelques mètres dans nos calculs pendant que la navette passe : 5 m "
            "sur la durée de son passage, hors voie, c'est un garé. Mesuré le 2026-10-13 : 524 des 867 "
            "véhicules hors voies écartés « en mouvement » allaient à moins de 2 m/s. Un véhicule à "
            "l'arrêt au carrefour reste exclu par le rayon « Garés » de l'intersection. OFF = 0,5 m/s. "
            "Tracking à rejouer.",
            default=True, scope='compute',
            processes=TRACKING, legacy=False),
    Feature('parked_intersection_median', 'Garés : « près d\'une intersection » jugé sur la position médiane',
            "Un véhicule près d'une intersection n'est jamais garé (il peut y attendre et repartir). Le test "
            "portait sur CHAQUE position calculée du véhicule : avec la dérive de placement quand la navette "
            "passe, un garé voisin du cercle y entrait par un seul point, et la zone réellement exclue "
            "dépassait le cercle dessiné. Il porte désormais sur sa position médiane, celle où le garé est "
            "dessiné : la zone exclue est le cercle « Garés » de l'intersection. Décision de Fabien "
            "(2026-10-28). OFF = chaque position. Tracking à rejouer.",
            default=True, scope='compute',
            processes=TRACKING, legacy=False),
    Feature('parked_motion_vs_shuttle', 'Garés : mouvement jugé contre la navette',
            "Une voiture garée « bouge » dans nos calculs quand la navette passe : l'angle de vue change "
            "et sa position calculée glisse de plusieurs mètres. La garde « trajectoire immobile » la "
            "prenait pour un véhicule qui roule — constat du 2026-10-13 : 959 des 1714 véhicules hors "
            "voies écartés ainsi, contre 387 garés retenus, et autant de garés affichés qui tremblent "
            "malgré « garés masqués ». Avec cette bascule, un déplacement ne compte que s'il dépasse "
            "aussi la moitié du chemin de la navette sur le même intervalle : un vrai mobile se déplace "
            "par lui-même, navette arrêtée comprise. Un garé retenu est ensuite dessiné à position et "
            "cap fixes. Les fragments d'un garé (pose longue) sont choisis de même. Tracking à rejouer.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('sam3_label_arbitration', 'SAM3 : un marquage, un seul label',
            "Les prompts SAM3 sont interrogés séparément : un même marquage pouvait sortir sous "
            "deux labels (une rangée de triangles vue comme « triangles » ET « passage piéton »). "
            "Deux masques de labels différents qui se recouvrent à plus de 50 % du plus petit sont "
            "le même objet : seul le plus confiant est gardé. Compté en console. Agit à la passe "
            "SAM3 (à relancer).",
            default=True, scope='compute',
            processes=('sam3_markings',)),
    Feature('sam3_shared_encoding', 'SAM3 : une image encodée une seule fois',
            "SAM3 encodait l'image entière pour CHAQUE ligne de prompts (trois lignes, trois "
            "encodages). Activé : l'image est encodée une fois, puis chaque ligne n'interroge que sa "
            "partie texte. Les 20 premières images de chaque caméra sont aussi calculées à l'ancienne "
            "et confrontées (masques identiques ?, écart de score, temps des deux) : le résultat est "
            "au résumé de la passe et en console. Agit à la passe SAM3 (à relancer).",
            default=False, scope='compute',
            processes=('sam3_markings',)),
    Feature('map_road_zones', 'Chaussée IGN sur la carte',
            "Dessine l'emprise de la CHAUSSÉE autour de la navette : axes BD TOPO élargis de leur "
            "largeur puis unis — bords de voie, carrefours et giratoires ouverts. Remplace les "
            "bandes violettes des intersections (branche apprise ou bande symétrique), qui disaient "
            "qu'une route croisait sans dire où était la chaussée. OFF = les bandes violettes. "
            "Affichage seul.",
            default=True, scope='live'),
    Feature('shuttle_filter', 'Filtre de trajectoire navette (Kalman+RTS)',
            "Position et cap de la NAVETTE lissés par Kalman vitesse-constante + lisseur RTS "
            "(sans retard de phase) ; cap dérivé de la vitesse lissée, tenu à l'arrêt. Appliqué "
            "au point d'ingestion UNIQUE de la trace, côté serveur ET affichage : tout le "
            "positionnement (tracking 360°, ancres, TTC/PET, calibration sol) en hérite. OFF = "
            "GPS brut, cap = bearing entre fixes (±10-25° à basse vitesse — la source d'erreur "
            "angulaire dominante, §[2]). Premier levier qui touche la pose navette (inventaire "
            "2026-09-05 : aucun avant lui). Rapport A/B chiffré en console au recalcul. Une fois le "
            "filtre calculé, la navette bascule tout de suite ; les objets suivis au prochain "
            "« Tracking 360° ».",
            default=False, scope='hybrid',
            processes=PLACEMENT_READERS + ('visual_yaw',) + SHUTTLE_TRACK_READERS),
    Feature('prediction_ground', "Projection sol dans le TTC/PET",
            "Place les objets du calcul TTC/PET par PROJECTION SOL (calib `ground_calib`) au "
            "lieu du pinhole. 🔴 **OFF par DÉCISION, pas par prudence** : la projection sol "
            "avait été retirée du TTC parce que le résultat était très mauvais avec "
            "l'homographie — or la calib sol de cette chaîne en DÉRIVE. À rebrancher quand "
            "l'homographie sera améliorée. Mesuré le 2026-09-12 sur la session de référence : "
            "ON ferait passer 51 % des placements du TTC par le sol et récupérerait 61 068 "
            "détections que le pinhole refuse (bbox coupées au bord) — un gain de COUVERTURE "
            "réel, sur une PRÉCISION encore mauvaise. ⚠ Distincte de ⚑ `auto_ground_calib`, "
            "qui vaut pour le TRACKER : deux placements, une différence VOULUE.",
            default=False, scope='compute',
            processes=('indicators',)),
    Feature('prediction_offset_pitch', "Inclinaison mesurée des caméras aussi dans le TTC/PET",
            "Avec ⚑ « Projection sol dans le TTC/PET », place les objets avec l'inclinaison (tangage) "
            "que le tracking 360° mesure par l'écartement des garés (`offset_pitch`, quand elle est "
            "plausible) au lieu de celle de la calibration sol — les MÊMES projections que le tracking "
            "(`multicam_tracker.session_ground_projectors`). Sans effet si la projection sol du TTC est "
            "coupée. Le calcul dit l'écart entre caméras qui voient le même objet au même instant "
            "(`camera_disagreement_m`) : c'est ce que l'inclinaison doit réduire. Demande de Fabien du "
            "2026-12-19, à départager par cette mesure.",
            default=False, scope='compute',
            processes=('indicators',)),
    Feature('prediction_causal_smoothing', "Lissage CAUSAL en entrée de la prédiction",
            "La trajectoire objet servie au TTC/PET est lissée par une fenêtre TRAÎNANTE "
            "(le point courant et ses prédécesseurs) au lieu de la fenêtre CENTRÉE "
            "historique, qui moyenne aussi ±2 points POSTÉRIEURS (~0,17 s). ⚠ Pourquoi ça "
            "compte : la méthode calcule le TTC sur des trajectoires PRÉDITES à chaque pas, "
            "et l'écart prédit/réel s'interprète comme un comportement de CORRECTION "
            "(`CHAINE §F`) — tout ce qui informe l'entrée du futur réduit cet écart "
            "artificiellement. La fenêtre centrée regarde bien moins loin que le lissage RTS "
            "de `world_en` (tout le track), mais elle regarde quand même : différence de "
            "DEGRÉ, pas de nature. OFF = fenêtre centrée, comportement historique.",
            default=False, scope='compute',
            processes=('indicators',)),
    Feature('prediction_kalman', "Extrapolation Kalman pour le TTC/PET",
            "Les trajectoires navette et objet sont extrapolées par un filtre de Kalman à "
            "accélération constante au lieu de « vitesse + accélération constantes ». ⚠ Les "
            "DEUX existent depuis l'origine et la seconde est le PORTAGE du script MATLAB "
            "d'origine (`ExtrTraj_WithSpeedAndAccel.m`) ; la variante Kalman a été écrite "
            "parce que le Kalman MATLAB était incomplet — et elle est restée INATTEIGNABLE, "
            "aucun appelant ne posant le paramètre `method` (mesuré 2026-09-11, `CHAINE "
            "§D.5 ④`). ⚠ Extrapolation CAUSALE dans les deux cas (historique jusqu'à t0) : "
            "rien à voir avec le lissage RTS, qui voit le futur. OFF = le script d'origine, "
            "comportement historique.",
            default=False, scope='compute',
            processes=('indicators',)),
    Feature('lane_map_recalage', "Recalage voie + carte (latéral + cap navette)",
            "Corrige la position LATÉRALE et le CAP de la navette par la voie vue (lignes YOLOPv2 "
            "projetées au sol, caméra avant) et l'axe routier IGN BD TOPO (largeur, nombre de "
            "voies, sens), rattachés en continu (Viterbi). Le longitudinal reste au GPS et au "
            "recalage ortho. Calcul stocké par la passe « Recalage voie + carte » ; appliqué au "
            "point d'ingestion UNIQUE de la pose, après ⚑ shuttle_filter. Mesure fondatrice : "
            "GPS ≈ 2 m trop à droite et cap figé à −5,9° à Roumanille-Poincaré (2026-09-28). "
            "OFF = pose GPS (filtrée ou brute), comportement historique. Une fois la passe faite, la "
            "navette bascule tout de suite ; les objets suivis au prochain « Tracking 360° ».",
            default=False, scope='hybrid',
            processes=tuple(p for p in PLACEMENT_READERS if p != 'lane_map_recalage'
                            and p not in UNCORRECTED_TRACK_READERS) + SHUTTLE_TRACK_READERS),
    Feature('imu_command', "Accéléromètre en commande du filtre navette",
            "Le filtre de trajectoire navette (⚑ `shuttle_filter`) cesse de supposer "
            "« accélération inconnue ±0,8 m/s² » et prend l'accélération MESURÉE par "
            "l'accéléromètre embarqué, à son résidu près (±0,25 m/s² — mesuré 4× plus fin, "
            "`CHAINE §D.4 ⑤`). L'axe avant est `ax`, identifié par trois discriminants "
            "indépendants sur données réelles ; le biais de pose est réestimé À L'ARRÊT. "
            "N'a d'effet qu'au RECALCUL, et seulement si ⚑ `shuttle_filter` sert la trace. "
            "Ne corrige PAS le cap : ça demande un gyroscope (§D.4 ⑥). OFF = modèle à "
            "accélération inconnue, comportement historique.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('sam3_homography', 'Homographie sol par passage piéton (DLT)',
            "Utilise l'homographie calibrée sur un passage piéton (SAM3 ou clics, "
            "`camera.ground_homography`) là où elle est consommée : distances géométriques à "
            "l'analyse, projection des MARQUAGES en monde, largeur de voie auto. Voie PROUVÉE "
            "BIAISÉE sur les données réelles (#546 inversion de signe, #537 profondeur non "
            "monotone) mais restée active sans bascule jusqu'au 2026-09-05 (§INVENTAIRE D.2). "
            "OFF = projection paramétrique (FOV réels, hauteur 2,4 m, pitch 0) pour les marquages, "
            "aucune distance géométrique à l'analyse. Défaut ON = comportement historique. ⚠ Les "
            "distances géométriques de l'ANALYSE (profil `geometry_enabled`) ne suivent qu'une "
            "nouvelle détection : la bascule ne périme pas la détection YOLO (des heures de GPU).",
            default=True, scope='compute',
            # le contrôle des caméras projette comme le tracking 360° depuis le 2026-12-21
            # (`session_ground_projectors`), sans l'homographie : il ne la lit plus (garde
            # `tests_feature_scopes`, rouge depuis ce jour, vue le 2026-12-23)
            processes=('ortho_recalage', 'ortho_correction', 'global_tracking')),
    Feature('display_ema', "Lissage EMA d'affichage (repli par frame)",
            "En repli ③ (détection sans ancre ni world_en : frames postérieures au dernier calcul, "
            "ou véhicule non qualifié stationné), la distance et le latéral affichés sont lissés "
            "par EMA α=0,3. Une EMA échange du jitter contre un RETARD DE PHASE : hypothèse "
            "§INVENTAIRE D.3 pour les garés qui « suivent la navette puis se décrochent ». OFF = "
            "position brute par frame (jitter visible, aucun retard) — bascule LIVE : le test D.3 "
            "se fait à l'œil ET au chiffre sans recalcul. Défaut ON = comportement historique.",
            default=True, scope='live'),
    Feature('world_markings', 'Marquages SAM3 en monde',
            "Les stop_line/passages piétons segmentés par SAM3 sont projetés au sol et "
            "agrégés multi-passages : bornes réelles d'intersection sur la mini-map, et "
            "axe de la branche croisante même sans trafic observé.",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('sam3_interp', 'Interpolation des marquages SAM3',
            "Les marquages (passages piétons…) ne sont segmentés qu'aux keyframes "
            "(sam3_fps du profil) : l'affichage interpole entre deux keyframes "
            "(translation+échelle) pour un rendu continu, avec fondu aux extrémités.",
            default=True, scope='live'),
    Feature('learned_branches', 'Branches apprises du trafic',
            "Les voies croisantes aux intersections sont apprises des trajectoires monde "
            "des véhicules suivis (côté, azimut, étendue et largeur observés) au lieu "
            "d'une bande perpendiculaire symétrique aveugle.",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('heading_cluster', 'Prior de cluster (cap des garés)',
            "Les garés voisins (< 15 m) partagent souvent leur axe (rangée, épi) : mélange "
            "axial pondéré du cap individuel avec celui des voisins.",
            default=True, scope='compute',
            processes=TRACKING),
    Feature('heading_row_spacing', 'Cap des garés par leur rangée (bataille / créneau)',
            "Le rapport largeur/hauteur des boîtes ne voit pas l'axe d'un garé quand la voiture voisine "
            "masque son flanc : tous finissaient dans l'axe de la route, en créneau. L'ESPACEMENT de la "
            "rangée tranche — garés voisins alignés à moins de 10 m, écart médian le long de leur axe : sous "
            "3,5 m en bataille (cap perpendiculaire à la rangée), au-dessus de 4,5 m en créneau, entre les "
            "deux le cap actuel reste. Mesure : « rangées » (bataille / créneau / indécis), en console à "
            "chaque tracking, bascule cochée ou non. Tracking à rejouer.",
            default=False, scope='compute',
            processes=TRACKING),
    Feature('track_speed_unified', 'Distance, vitesse et TTC unifiés par objet suivi',
            "Les étiquettes (vidéos et bulles de la carte) disent la distance, la vitesse relative et le "
            "TTC tirés de la position MONDE de l'objet — celle de la vue de dessus : trajectoire lissée du "
            "tracking 360°, ou ancre d'un garé — et de sa vitesse lissée, face à la silhouette de la "
            "navette : une seule valeur quelle que soit la caméra, au lieu de la mesure par hauteur de "
            "boîte de chaque caméra. La distance est l'écart à la CARROSSERIE de la navette (la mesure par "
            "caméra comptait depuis la caméra) ; un objet sans position monde garde la mesure de sa "
            "caméra. Affichage seul, rien à recalculer (2026-12-19).",
            default=False, scope='live'),
    Feature('visual_track_links', "Raccords visuels des pistes d'une caméra",
            "Le suivi du détecteur coupe un même véhicule en plusieurs numéros quand sa boîte devient peu sûre ou qu'un "
            "autre le masque un instant. La passe « Raccords visuels des pistes » retrouve les suites dans chaque caméra : "
            "tout de suite après et au même endroit, ou à 3 s au plus, là où la piste allait, si les deux vues SE "
            "RESSEMBLENT (couleur et forme). Allumée, le tracking 360° suit les pistes raccordées comme une seule. "
            "Mesuré sur 28 passages d'ENA_CASA (2026-12-31) : relais ratés 1,33 → 0,39 %, gain confirmé sur les deux "
            "moitiés ; aucune autre mesure ne se dégrade de façon sûre (hors chaussée 5,51 → 5,90 %, écart entre caméras "
            "2,57 → 2,76 m). Sans regarder l'image, les mêmes raccords dégradent ces deux mesures (6,43 %, 3,18 m). À "
            "l'œil, environ un raccord à distance sur sept est faux. Sans la passe, la bascule ne change rien.",
            default=False, scope='compute',
            processes=TRACKING, legacy=False),
    Feature('ground_relief', 'Relief du sol (altitudes IGN)',
            "La projection au sol suppose une chaussée PLATE, prolongement de celle qui porte la navette : là où "
            "la rue monte, l'objet est placé trop loin, là où elle descend, trop près. La passe « Relief du "
            "sol » télécharge les altitudes de l'IGN (LiDAR HD, un point tous les 0,5 m) le long du parcours ; "
            "cochée, chaque point au sol est cherché là où le rayon de la caméra rencontre le TERRAIN. Sol plat "
            "ou pente constante : rien ne change. Vaut pour le tracking, ses mesures apprises (portée, "
            "inclinaison), les dimensions des objets et le TTC s'il place au sol ; pas pour les marquages. "
            "Mesuré le 2026-12-31 sur une copie d'ENA_CASA_P97 : PAS DE GAIN ÉTABLI. Corrections réapprises sur "
            "ce sol, mobiles affichés à plus de 3 m de la chaussée 11,5 → 10,7 %, écart dans la marge d'erreur, "
            "comme les autres mesures, sur 6 % de positions en moins ; corrections figées, 11,5 → 10,1 %, mais "
            "un peu plus de pistes coupées (3,54 → 3,71 %) et moins de garés reconnus (657 → 616). Ce n'est pas "
            "la cause des distances comprimées au loin. Un seul enregistrement mesuré. France seulement. "
            "Lancer la passe (son ▶, elle ne part que nommée), puis le tracking deux fois : le premier "
            "réapprend les corrections sur ce sol, le second les applique. OFF = sol plat.",
            default=False, scope='compute',
            processes=('global_tracking', 'object_dimensions', 'indicators'), legacy=False),
    Feature('object_dimensions', 'Hauteur réelle de chaque objet',
            "La distance par la hauteur de boîte supposait la hauteur MOYENNE de la classe (voiture "
            "1,5 m) : entre une citadine et un monospace, l'erreur est proportionnelle et silencieuse "
            "sur toute la trajectoire. La passe « Dimensions des objets » apprend la hauteur de chaque "
            "objet sur ses vues PROCHES (moins de 15 m, boîte entière), là où la projection sol — qui ne "
            "dépend pas de sa taille — est sûre, puis la sert au placement par hauteur de boîte ENTIÈRE "
            "et au TTC (jamais sur une boîte coupée au bord, dont la hauteur est tronquée). Le facteur "
            "est RELATIF à la médiane de sa classe sur sa caméra : la part commune reste à ⚑ "
            "range_correction. ESSAI : aucun gain mesuré sur le banc le 2026-12-18. Lancer d'abord la "
            "passe (son ▶, elle ne part que nommée), puis tracking et indicateurs. OFF = hauteur de "
            "classe, comportement historique.",
            default=False, scope='compute',
            processes=('global_tracking', 'indicators')),
    Feature('far_object_height', 'Au loin, la distance par la hauteur réelle',
            "Au loin, la projection sol se dégrade : un tangage d'un degré de la navette (freinage, "
            "dos-d'âne) y déplace l'objet de plusieurs mètres, et elle comprime les distances (rapport "
            "0,5 à 30-40 m avant correction). La distance par la hauteur de boîte n'en dépend pas. Sur une "
            "boîte ENTIÈRE, le placement passe progressivement de la projection sol (25 m) à la hauteur de "
            "boîte (31 m et au-delà), avec la hauteur de sa classe — ou celle de l'objet si ⚑ Hauteur "
            "réelle de chaque objet est ON ; au tracking 360°, chaque méthode garde sa correction de portée "
            "(⚑ range_correction). Une boîte coupée en haut garde la projection sol. Un relais, pas une "
            "fusion : les deux positions viennent de la même boîte. "
            "Même relais au tracking 360° et aux indicateurs (TTC). Mesuré le 2026-12-19 sur ENA_CASA_P97 "
            "(métrique #7, mobiles à plus de 3 m de la chaussée) : 25-40 m 21,1 → 10,3 %, 40-80 m 23,9 → "
            "13,3 %, en deçà inchangé ; la caméra droite se dégrade au-delà de 25 m (48 → 60 %). OFF = la "
            "projection sol jusqu'à 40 m, comportement historique.",
            default=False, scope='compute',
            processes=('global_tracking', 'indicators')),
    Feature('depth_estimation', 'Profondeur monoculaire (1ère passe)',
            "Profondeur par image (ZoeDepth KITTI, MIT, par défaut depuis le 2026-09-28 ; Depth Pro "
            "au choix via config['depth_model']). Chaîne en 3 ÉTAGES DÉCOUPLÉS (« analyse d'abord, "
            "calculs ensuite ») : ÉTAGE 1 ANALYSE = la passe `depth` du volet (session-wide, 4 caméras) "
            "infère et STOCKE la donnée brute (cartes → DepthFrame, profondeur de contact "
            "`depth_distance_m`) — indépendante de ce flag ; ÉTAGE 2 CALCULS (CPU, re-jouable) relit "
            "la db → plan de sol (RANSAC sur la zone roulable YOLOPv2, focales fx/fy du rig), pitch "
            "indépendant de l'échelle, échelle ANCRÉE sur la hauteur de caméra quand le modèle ne rend "
            "pas de mètres, et cross-check distance. CE FLAG = ÉTAGE 3 : quand ON, la projection "
            "CONSOMME le plan profondeur au lieu de la recherche homographique (tranché sur "
            "`placement_spread`) ; l'overlay de profondeur viendra plus tard. Voir "
            "CAM_ANALYZER_CHAINE_TRAITEMENT.md §[E].",
            default=False, scope='compute',
            processes=('depth_calc',) + TRACKING),
]

# Les FAMILLES de bascules (2026-12-19, validées par Fabien) : une par LEVIER, dans l'ordre de la
# chaîne — la navette, les caméras, puis ce qui en dépend. Le panneau les range ainsi, chacune avec
# sa bascule maîtresse DÉRIVÉE (« tout activer, puis désactiver celle que l'on sait qui dégrade »).
# Chaque bascule est d'une famille et d'une seule (`feature_flags.family_problems`, tenu par
# `tests_feature_scopes`). Les contrôles de précision n'ont pas de bascule : ce sont des mesures,
# dites au rapport de leur passe.
FEATURE_FAMILIES = (
    FeatureFamily('shuttle_pose', 'Pose de la navette (GPS)',
                  ('antenna_lever', 'gps_latency', 'shuttle_filter', 'imu_command',
                   'lane_map_recalage', 'gps_bias_kalman', 'ortho_correction', 'abeam_anchors',
                   'abeam_front_fallback', 'visual_heading'),
                  "Où est la navette et vers où elle regarde : la trace GPS corrigée, recalée, lissée."),
    FeatureFamily('camera_geometry', 'Géométrie des caméras',
                  ('fov_dist_correction', 'mount_lever_arm', 'measured_camera_fov',
                   'measured_camera_yaw', 'lens_distortion', 'measured_lens_distortion',
                   'auto_ground_calib', 'stable_ground_calib', 'stable_learned_measures',
                   'offset_pitch_calib', 'steady_reference_camera', 'marking_pitch',
                   'sam3_homography'),
                  "Où sont les caméras sur la navette, ce qu'elles voient et comment elles regardent le sol."),
    FeatureFamily('object_placement', 'Distances et placement des objets',
                  ('range_correction', 'range_curve_same_pitch', 'vehicle_center_placement', 'cut_box_inner_edge',
                   'ground_relief', 'object_dimensions', 'far_object_height', 'depth_estimation',
                   'track_speed_unified'),
                  "Comment une détection devient une position au sol : distance, centre, taille réelle."),
    FeatureFamily('tracking_360', 'Tracking 360°',
                  ('same_camera_exclusion', 'chain_lock_priority', 'birth_same_camera_guard',
                   'split_reused_track_ids', 'visual_track_links', 'class_family_gate', 'stitch_one_to_one',
                   'stitch_bidirectional',
                   'duplicate_chain_merge', 'trajectory_twin_merge', 'artifact_filter',
                   'weak_large_boxes'),
                  "Comment un même objet est suivi d'une image à l'autre et d'une caméra à l'autre."),
    FeatureFamily('parked', 'Véhicules garés',
                  ('parked_long_exposure', 'parked_twin_merge', 'parked_off_road',
                   'parked_motion_guard', 'parked_speed_floor', 'parked_intersection_median',
                   'parked_motion_vs_shuttle'),
                  "Ce qui fait qu'un véhicule est jugé garé, et comment ses doublons se réunissent."),
    FeatureFamily('heading', 'Cap des objets',
                  ('heading_ratio', 'server_heading', 'anchor_heading', 'heading_cluster',
                   'heading_row_spacing'),
                  "Vers où un objet est tourné, qu'il roule ou qu'il soit à l'arrêt."),
    FeatureFamily('markings', 'Marquages au sol',
                  ('marking_axis_snap', 'world_markings', 'sam3_interp', 'sam3_label_arbitration',
                   'sam3_shared_encoding'),
                  "Les passages piétons et lignes d'arrêt segmentés, placés dans le monde."),
    FeatureFamily('prediction', 'Prédiction (TTC / PET)',
                  ('prediction_ground', 'prediction_offset_pitch', 'prediction_causal_smoothing',
                   'prediction_kalman',
                   'ghost_on_smoothed', 'ghost_hermite', 'learned_branches'),
                  "Les trajectoires prolongées et les indicateurs de conflit qu'on en tire."),
    FeatureFamily('map_display', 'Carte et affichage',
                  ('map_buildings', 'map_road_zones', 'display_ema'),
                  "Ce que la carte et la vue de dessus montrent, sans rien recalculer."),
)


def enabled(session, key):
    return _is_enabled(FEATURES, getattr(session, 'config', None), key)


def effective(session):
    return resolve(FEATURES, getattr(session, 'config', None))


def compute_snapshot(session):
    """Bascules lues par un CALCUL (`compute`, et `hybrid` dont la page applique une partie tout de
    suite) en vigueur : ce qu'un calcul stocké a vu. Une bascule d'affichage (`live`) n'invalide
    aucun calcul, elle n'y figure donc pas."""
    eff = effective(session)
    return {f.key: eff[f.key] for f in FEATURES if f.scope in RECOMPUTE_SCOPES}


def read_by(session, pass_key):
    """Bascules que la passe `pass_key` lit, avec leur état : la photo rangée à son lancement."""
    return _read_by(FEATURES, getattr(session, 'config', None), pass_key)


def with_legacy(pass_key, photo):
    """Photo des bascules d'un calcul de `pass_key`, complétée de l'état qu'avait un calcul lancé
    avant les bascules nées depuis (`Feature.legacy`)."""
    return _with_legacy(FEATURES, pass_key, photo)


def catalog(session):
    """Catalogue du panneau ⚑, rangé par famille, chaque bascule avec les LIBELLÉS des passes qu'elle
    périme."""
    from .pass_tracking import PASSES
    labels = {p.key: p.label for p in PASSES}
    rows = _describe(FEATURES, getattr(session, 'config', None), FEATURE_FAMILIES)
    for row in rows:
        row['process_labels'] = [labels.get(k, k) for k in row['processes']]
    return rows


def clean_overrides(raw):
    return sanitize_overrides(FEATURES, raw)
