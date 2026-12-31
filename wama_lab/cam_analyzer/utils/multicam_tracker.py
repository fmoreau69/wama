"""
Tracker global multi-caméra (repère monde) pour cam_analyzer.

Associe les détections de TOUTES les caméras analysées (avant/arrière/gauche/droite) en
tracks GLOBAUX persistants : un objet garde un seul `global_track_id` en passant d'une
caméra à l'autre (hand-off) → plus de disparition/réapparition au bord du champ, et les
doublons (même objet vu par 2 caméras) partagent l'ID.

Post-traitement (pas de re-détection). Vérifie les caméras réellement analysées.
Association = plus-proche-voisin en repère monde avec gating + prédiction de position.
"""
import logging
import math
from collections import defaultdict

from django.apps import apps

logger = logging.getLogger(__name__)

#: ⚑ parked_off_road — marge de doute autour du bord de chaussée IGN (m) : une médiane plus proche
#: du bord que cela n'est ni « sur la voie » ni « garée » (placement latéral ± 0,8 m, mesuré par
#: rangée le 2026-09-30). Dans le doute, pas garé : on ne fige jamais un véhicule qui peut partir.
OFF_ROAD_MARGIN_M = 0.5
#: Métrique #7 (mobiles hors chaussée) : un véhicule ROULE s'il s'est déplacé d'au moins ce chemin net
#: (m, `robust_displacement`) — le double de la garde des garés (`PARKED_MOVE_M`), dont il garde le
#: plancher de vitesse (`PARKED_SPEED_FLOOR_MPS`) : la métrique ne retient que les mobiles sans doute.
OFF_ROAD_MOVING_M = 10.0
#: Métrique #9 (écart à la chaussée le long du rayon) : une position jugée par objet, caméra et pas de
#: temps (s) — le rayon coûte ~0,3 ms contre l'emprise IGN (mesuré le 2026-12-20, 3 706 sommets).
RAY_ROAD_STEP_S = 0.5
#: Familles qui peuvent être GARÉES (jamais un piéton immobile sur un trottoir).
PARKABLE_FAMILIES = ('four_wheel', 'two_wheel')
#: Garde contre les MOBILES placés hors des voies par une erreur latérale : déplacement net /
#: longueur du chemin (`net_sur_chemin`, sans dimension, bimodal — mode ≈ 0,95 pour ce qui roule).
#: Mesuré le 2026-09-30 : retenus hors voies p50 0,17 mais p95 0,86 ; les vus < 4 s (signature des
#: mobiles) p50 0,81. Ce n'est PAS le critère réfuté au §D.3 bis (séparer étalés et retenus) :
#: seulement l'élimination des tracks qui AVANCENT franchement.
MAX_NET_OVER_PATH = 0.8
#: ⚑ parked_motion_guard — déplacement ROBUSTE (médiane du 1er tiers → médiane du dernier tiers du
#: track) au-delà duquel un « hors voies » n'est pas garé : il faut LES DEUX (≥ 5 m et ≥ 0,5 m/s).
#: Mesuré le 2026-10-01 sur 1547 « hors voies » : p50 6,7 m, p75 16,4 m, p90 36 m — dont G2759,
#: traversant l'intersection (25,6 m, 4,9 m/s), figé en garé. Seuil NON validé (aucune vérité
#: terrain ; un critère « revu à un autre tour » s'est révélé non discriminant, 90 % partout).
PARKED_MOVE_M = 5.0
PARKED_MOVE_MPS = 0.5
#: ⚑ parked_motion_vs_shuttle — part du chemin de la NAVETTE (même intervalle) qu'un « hors voies » doit
#: dépasser pour être jugé mobile : en deçà, son déplacement est la dérive de placement que produit le
#: changement d'angle de vue (une garée « avançait » de 17 à 22 % du trajet de la navette sans la
#: correction de distorsion, mesuré le 2026-10-03).
PARKED_DRIFT_SHARE = 0.5
#: ⚑ parked_speed_floor — vitesse (m/s, ≈ 7 km/h) en deçà de laquelle un « hors voies » n'est pas un véhicule
#: qui roule, au lieu de `PARKED_MOVE_MPS` (1,8 km/h). Mesuré le 2026-10-13 sur 4da52df3 : 524 des 867
#: « en mouvement » allaient à moins de 2 m/s — l'allure de la dérive de placement pendant le passage de la
#: navette (Fabien : « 5 m sur la durée de passage de la navette, hors voie, c'est un garé »).
PARKED_SPEED_FLOOR_MPS = 2.0
#: Deux ANCRES de garés plus proches que ceci sont un même objet compté deux fois (mesure `parked_twins`).
PARKED_TWIN_M = 2.0

from .artifact_filter import is_giant_reflection as _giant_reflection, is_hidden_by_weak_large_boxes

from .prediction_adapter import (make_local_frame, shuttle_trajectory, pinhole_ego,
                               ego_to_world, _shuttle_pose_at, CLASS_DIMS,
                               camera_geometry, ground_projector_for, ground_ego,
                               undistorted_x, far_height_relay, far_blend_weight,
                               FAR_HEIGHT_FROM_M, FAR_HEIGHT_BLEND_M)


def world_to_vehicle(world_e, world_n, shuttle_e, shuttle_n, heading_deg):
    """Position monde → repère véhicule (inverse d'ego_to_world) : (latéral, longitudinal)."""
    de, dn = world_e - shuttle_e, world_n - shuttle_n
    h = math.radians(heading_deg)
    s, c = math.sin(h), math.cos(h)
    lateral = de * c - dn * s
    longitudinal = de * s + dn * c
    return lateral, longitudinal

# Orientation de montage de chaque caméra (deg, sens horaire depuis l'avant véhicule).
CAMERA_YAW = {'front': 0.0, 'right': 75.0, 'rear': 180.0, 'left': -75.0}   # défauts rig ENA (±75° latérales)


def _ratio_heading_candidates(bb, iw, ih, cls, geo, fov_v_deg, sh_heading):
    """Cap MONDE (mod 180°) d'un véhicule depuis le ratio largeur/hauteur de sa bbox —
    portage serveur du calcul JS (étendue apparente E = L·|sinθ| + W·|cosθ|, indépendante
    de la distance car celle-ci vient de la hauteur bbox). Retourne les 2 candidats."""
    from .distance_speed import CLASS_REAL_HEIGHT_M
    dims = CLASS_DIMS.get(cls)
    H = CLASS_REAL_HEIGHT_M.get(cls)
    if not dims or not H:
        return []
    L, W = dims[0], dims[1]
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    if bh < 12 or bw < 4:
        return []
    fy = ih / (2.0 * math.tan(math.radians(fov_v_deg) / 2.0))
    fx = iw / (2.0 * math.tan(math.radians(geo['fov_h']) / 2.0))
    E = max(W, min(math.hypot(L, W), H * (fy / fx) * (bw / bh)))
    disc = max(0.0, L * L + W * W - E * E)
    sq = math.sqrt(disc)
    los = sh_heading + geo['yaw'] + math.degrees(
        math.atan2((bb[0] + bb[2]) / 2.0 - iw / 2.0, fx))
    out = []
    for sg in (1.0, -1.0):
        s = (L * E + sg * W * sq) / (L * L + W * W)
        if -1e-9 <= s <= 1 + 1e-9:
            th = math.degrees(math.asin(min(1.0, max(0.0, s))))
            out.append((los + th) % 180.0)
            out.append((los - th) % 180.0)
    return out


def _axial_consensus(cands):
    """Axe dominant (deg, mod 180°) d'un nuage de candidats : pic d'histogramme 5°
    (lissé sur 3 bins, circulaire) puis moyenne AXIALE (angle doublé) à ±15° du pic.
    La vraie orientation est stable à travers les gisements ; le candidat fantôme du
    ratio bouge avec la ligne de visée → le pic isole la vérité."""
    if not cands:
        return None
    bins = [0] * 36
    for a in cands:
        bins[int(a % 180.0 // 5)] += 1
    best = max(range(36), key=lambda i: bins[(i - 1) % 36] + bins[i] + bins[(i + 1) % 36])
    center = best * 5 + 2.5
    sx = sy = 0.0
    for a in cands:
        dv = ((a - center) % 180.0 + 90.0) % 180.0 - 90.0
        if abs(dv) <= 15.0:
            r = math.radians((center + dv) * 2.0)
            sx += math.cos(r)
            sy += math.sin(r)
    if sx == 0 and sy == 0:
        return None
    return (math.degrees(math.atan2(sy, sx)) / 2.0) % 180.0


def _cam_to_vehicle(lateral, longitudinal, yaw_deg):
    """Position dans le repère caméra → repère VÉHICULE commun (via l'orientation caméra)."""
    t = math.radians(yaw_deg)
    s, c = math.sin(t), math.cos(t)
    return (longitudinal * s + lateral * c, longitudinal * c - lateral * s)


def remap_by_alias(track_hist, cls_votes, root, frames=()):
    """Fusion d'identifiants (recollement, doublons, pose longue) appliquée PARTOUT : historiques et votes de
    classe regroupés sous la racine, détections des images `frames` réannotées. Rend (historiques, votes)."""
    hist = defaultdict(list)
    for gid, h in track_hist.items():
        hist[root(gid)].extend(h)
    votes = defaultdict(lambda: defaultdict(float))
    for gid, v in cls_votes.items():
        for c, w in v.items():
            votes[root(gid)][c] += w
    for f in frames:
        for d in (f.detections or []):
            g = d.get('global_track_id')
            if g is not None and root(g) != g:
                d['global_track_id'] = root(g)
    return hist, votes


def road_side_m(e, n, footprint, edge):
    """Distance SIGNÉE (m) d'un point au bord de l'emprise de chaussée : > 0 hors chaussée, < 0 dessus."""
    from shapely import prepare
    from shapely.geometry import Point
    # même réponse, sans relire toute l'emprise à chaque point (2026-12-29 : 173 s sur les 870 s d'un tracking
    # d'ENA_CASA) ; sans effet si elle est déjà préparée
    prepare(footprint)
    pt = Point(e, n)
    return (-1.0 if footprint.contains(pt) else 1.0) * edge.distance(pt)


def long_exposure_candidates(track_hist, cls_votes, footprint, edge, *, margin_m=OFF_ROAD_MARGIN_M,
                             moving=None):
    """⚑ parked_long_exposure — fragments qui PEUVENT être un morceau de garé : famille garable (vote
    majoritaire, même faible : un fragment bref n'a pas encore de famille ÉTABLIE), position médiane hors
    chaussée à plus de `margin_m`, et qui ne roule pas (`moving(hs)`, par défaut `robust_displacement`
    contre les seuils absolus). Rend [(gid, e, n, n_obs, famille)] pour
    `wama_data.functions.kinematics.static_fusion.long_exposure_groups`."""
    out = []
    for gid, hist in track_hist.items():
        fam = dominant_family(cls_votes.get(gid) or {}, min_weight=0.0, min_share=0.5)
        if fam not in PARKABLE_FAMILIES:
            continue
        hs = sorted(hist, key=lambda h: h[1])
        me, mn = median_position(hs)
        if road_side_m(me, mn, footprint, edge) < margin_m:
            continue
        if moving is not None:
            if moving(hs):
                continue
        else:
            dist, speed = robust_displacement(hs)
            if dist >= PARKED_MOVE_M and speed >= PARKED_MOVE_MPS:
                continue
        out.append((gid, me, mn, len(hs), fam))
    return out


def median_position(hs):
    """Position MÉDIANE (e, n), composante par composante, des observations `hs` = [(fn, t, e, n, …)] —
    la position fixe d'un garé (son ancre) et celle que jugent ses portes."""
    es, ns = sorted(h[2] for h in hs), sorted(h[3] for h in hs)
    return es[len(es) // 2], ns[len(ns) // 2]


def distinct_box_conflicts(observations, candidates, root):
    """Paires de candidats qu'une même caméra a vus DANS LA MÊME IMAGE comme deux boîtes distinctes
    (recouvrement < `DUPLICATE_BOX_IOU`) : deux objets, jamais réunis. `observations` = la trace de
    continuité (image, caméra, chaîne, gid, e, n, boîte)."""
    by_img = defaultdict(list)
    for ob in observations:
        g = root(ob[3])
        if g in candidates and len(ob) > 6 and ob[6] is not None:
            by_img[(ob[0], ob[1])].append((g, ob[6]))
    out = set()
    for rows in by_img.values():
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                if rows[i][0] != rows[j][0] and box_iou(rows[i][1], rows[j][1]) < DUPLICATE_BOX_IOU:
                    out.add(frozenset((rows[i][0], rows[j][0])))
    return out


def off_road_gate(hs, votes, footprint, edge, margin_m=OFF_ROAD_MARGIN_M):
    """Porte de sortie d'un track sous ⚑ parked_off_road : 'pas_un_vehicule', 'sur_voie',
    'bord_de_voie' ou 'retenu'. Médiane (composante par composante, comme les ancres) des positions
    `hs` = [(fn, t, e, n, classe)] confrontée à l'emprise de chaussée `footprint` (même repère) :
    dedans à plus de `margin_m` du bord → sur la voie (arrêté ou roulant, JAMAIS garé) ; dehors à
    plus de `margin_m` → garé ; entre les deux → doute, pas garé."""
    if dominant_family(votes) not in PARKABLE_FAMILIES:
        return 'pas_un_vehicule'
    signed = road_side_m(*median_position(hs), footprint, edge)   # > 0 : hors chaussée
    if signed <= -margin_m:
        return 'sur_voie'
    if signed < margin_m:
        return 'bord_de_voie'
    return 'retenu'


def near_intersection(hs, centers, *, on_median=False):
    """Le track `hs` = [(fn, t, e, n, classe)] est-il près d'une intersection — à moins de son rayon
    de l'un des `centers` = [(e, n, rayon)] ? Historiquement par CHAQUE position ; `on_median`
    (⚑ parked_intersection_median) : par la position MÉDIANE, composante par composante comme
    l'ancre d'un garé — avec la dérive de placement, un garé voisin du cercle y entrait par un
    seul point, et la zone réellement exclue dépassait le cercle dessiné."""
    if on_median and hs:
        points = [median_position(hs)]
    else:
        points = [(h[2], h[3]) for h in hs]
    return any(math.hypot(e - we, n - wn) <= wr for e, n in points for we, wn, wr in centers)


def thirds_motion(hs):
    """(distance m, t_a, t_b) entre la position MÉDIANE du premier tiers et celle du dernier tiers
    d'un track `[(fn, t, e, n, classe)]` trié, et les instants médians de ces deux tiers."""
    n = len(hs)
    if n < 3:
        return 0.0, 0.0, 0.0
    k = max(n // 3, 1)

    def med(part, i):
        v = sorted(h[i] for h in part)
        return v[len(v) // 2]
    a, b = hs[:k], hs[-k:]
    return math.hypot(med(b, 2) - med(a, 2), med(b, 3) - med(a, 3)), med(a, 1), med(b, 1)


def robust_displacement(hs):
    """(distance m, vitesse m/s) entre la position MÉDIANE du premier tiers et celle du dernier
    tiers d'un track `[(fn, t, e, n, classe)]` trié — le bruit de placement s'y moyenne, un vrai
    déplacement reste. Le rapport net/chemin (`MAX_NET_OVER_PATH`) ne le voit pas : le bruit
    allonge le chemin (G2759 : 25,6 m parcourus, net/chemin 0,27)."""
    dist, ta, tb = thirds_motion(hs)
    dt = tb - ta
    return dist, (dist / dt if dt > 1e-6 else 0.0)


def shuttle_travel_m(sh_traj, t0, t1):
    """Chemin parcouru par la navette (m) entre t0 et t1 : la LONGUEUR de sa trajectoire, pas son
    déplacement net (un virage ne la raccourcit pas). `sh_traj` = `shuttle_trajectory`."""
    if t1 <= t0 or len(sh_traj) < 2:
        return 0.0
    t = sh_traj[:, 0]
    inner = sh_traj[(t > t0) & (t < t1)]
    pts = ([_shuttle_pose_at(sh_traj, t0)[:2]] + [(r[1], r[2]) for r in inner]
           + [_shuttle_pose_at(sh_traj, t1)[:2]])
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def parked_motion(hs, sh_traj):
    """(distance m, vitesse m/s, chemin de la navette m) d'un track trié : son déplacement robuste
    (`thirds_motion`) et ce que la navette a parcouru entre les deux mêmes instants."""
    dist, ta, tb = thirds_motion(hs)
    dt = tb - ta
    return dist, (dist / dt if dt > 1e-6 else 0.0), shuttle_travel_m(sh_traj, ta, tb)


def is_moving(dist, speed, shuttle_m, *, vs_shuttle=False, drift_share=None, min_speed=PARKED_MOVE_MPS):
    """Garde des garés (⚑ parked_motion_guard) : le track SE DÉPLACE-t-il ? Il faut ≥ `PARKED_MOVE_M` ET
    ≥ `min_speed` (`PARKED_SPEED_FLOOR_MPS` sous ⚑ parked_speed_floor). Sous ⚑ parked_motion_vs_shuttle,
    il faut EN PLUS dépasser `drift_share` du chemin de la navette sur le même intervalle : la dérive de
    placement d'un immobile n'existe que quand la navette bouge (l'angle de vue change), et en reste une
    fraction ; un vrai mobile se déplace par lui-même, navette arrêtée comprise."""
    if dist < PARKED_MOVE_M or speed < min_speed:
        return False
    if vs_shuttle:
        return dist > (PARKED_DRIFT_SHARE if drift_share is None else drift_share) * shuttle_m
    return True


#: Parts du chemin de la navette essayées par `parked_motion_stats` : le seuil se choisit sur ce compte.
DRIFT_SHARES_TRIED = (0.2, 0.3, 0.5, 0.7, 1.0)


def parked_motion_stats(motion_by_gid, gate_by_gid, min_speed=PARKED_MOVE_MPS):
    """Mesure de ⚑ parked_motion_vs_shuttle sur les « hors voies » (`motion_by_gid` : gid → (distance,
    vitesse, chemin de la navette)) : par porte finale, quantiles de la part du chemin de la navette, et,
    pour chaque part de `DRIFT_SHARES_TRIED`, combien de tracks la garde ABSOLUE jugerait mobiles et
    combien le resteraient contre la navette — portes « avance » et « près d'une intersection » comprises,
    qui ne consultent pas la garde, pour juger le critère sur toute la population hors voies."""
    if not motion_by_gid:
        return {}
    by_gate = defaultdict(list)
    for gid, (dist, _speed, sh_m) in motion_by_gid.items():
        by_gate[gate_by_gid.get(gid, '?')].append(dist / sh_m if sh_m > 1e-6 else float('inf'))
    out = {'share_by_gate': {g: dict(_quantiles([v for v in vals if v != float('inf')]), n=len(vals),
                                     shuttle_still=sum(1 for v in vals if v == float('inf')))
                             for g, vals in by_gate.items()}}
    absolute = [m for m in motion_by_gid.values() if is_moving(*m, min_speed=min_speed)]
    out['min_speed_mps'] = min_speed
    out['absolute_moving'] = len(absolute)
    out['still_moving_vs_shuttle'] = {str(s): sum(1 for m in absolute if is_moving(
        *m, vs_shuttle=True, drift_share=s, min_speed=min_speed)) for s in DRIFT_SHARES_TRIED}
    return out


def track_descriptors(hs):
    """`[(fn, t, e, n, classe)]` TRIÉ → descripteurs d'un track global, pour la
    qualification « garé ».

    Quatre grandeurs, dont **trois ne servent pas encore au filtre** : elles sont mesurées
    pour le chantier de refonte (§D.3 — verdict Fabien 2026-09-09 : « un garé se remarque
    uniquement sur un ENSEMBLE d'images successives »), où la question est de savoir laquelle
    sépare un garé d'un mobile lent **sans exiger une précision de placement que la chaîne
    ne fournit pas** (pinhole ±20 %, soit plusieurs mètres à 20 m).

    - `spread_first` — distance max à la PREMIÈRE observation. ⚠ C'est ce que le filtre
      utilise depuis le 2026-07-17, et une première position bruitée fixe tout le verdict.
    - `spread_robuste` — **p90** des distances à la position MÉDIANE. ⚠ La 1ʳᵉ version prenait
      le MAX des distances à la médiane : un test l'a réfutée en naissant (une observation
      aberrante rendait `spread_first` = `spread_robuste` = 11,8 m). *La fragilité n'était pas
      dans le point de RÉFÉRENCE mais dans l'AGRÉGATEUR* — changer l'origine sans changer le
      max ne robustifie rien. C'est le quantile qui écarte l'aberration, pas la médiane.
    - `pas_median` — médiane de |Δposition| / Δt entre observations CONSÉCUTIVES : un garé
      jitte, un mobile avance régulièrement.
    - `net_sur_chemin` — |dernière − première| / longueur totale du chemin. **Sans dimension** :
      un garé jitte sur place (net ≈ 0, chemin long), un mobile avance (net ≈ chemin), et le
      rapport ne dépend PAS de l'échelle du bruit de placement — c'est ce qui en fait la
      candidate la plus directement opposée au verrou mesuré.
    """
    n = len(hs)
    out = {'n_obs': n, 'duree': (hs[-1][1] - hs[0][1]) if n >= 2 else 0.0,
           'spread_first': 0.0, 'spread_robuste': 0.0,
           'pas_median': 0.0, 'net_sur_chemin': 0.0}
    if n < 2:
        return out
    es = [h[2] for h in hs]
    ns = [h[3] for h in hs]
    e0, n0 = es[0], ns[0]
    out['spread_first'] = max(math.hypot(e - e0, n - n0) for e, n in zip(es, ns))
    em = sorted(es)[n // 2]
    nm = sorted(ns)[n // 2]
    dm = sorted(math.hypot(e - em, n - nm) for e, n in zip(es, ns))
    out['spread_robuste'] = dm[min(int(0.9 * (n - 1)), n - 1)]

    pas, chemin = [], 0.0
    for i in range(1, n):
        d = math.hypot(es[i] - es[i - 1], ns[i] - ns[i - 1])
        chemin += d
        dt = hs[i][1] - hs[i - 1][1]
        if dt > 1e-6:
            pas.append(d / dt)
    if pas:
        pas.sort()
        out['pas_median'] = pas[len(pas) // 2]
    net = math.hypot(es[-1] - e0, ns[-1] - n0)
    out['net_sur_chemin'] = (net / chemin) if chemin > 1e-6 else 0.0
    return out


def _quantiles(valeurs, qs=(0.05, 0.25, 0.5, 0.75, 0.95)):
    """Quantiles d'une liste — l'agrégat qui tient dans `results_summary` (5210 tracks n'y
    tiennent pas, et une moyenne ne dirait pas si la distribution est BIMODALE)."""
    if not valeurs:
        return {}
    v = sorted(valeurs)
    return {f'p{int(q * 100)}': round(v[min(int(q * (len(v) - 1)), len(v) - 1)], 4)
            for q in qs}


def _histogramme(valeurs, vmax, nb=20):
    """Comptes par classe sur [0, vmax], dernière classe = débordement.

    ⚠ Des quantiles ne disent PAS si une distribution est bimodale — or c'est exactement la
    question posée aux grandeurs candidates (§D.3) : une bonne discriminante sépare la
    population en deux modes, une mauvaise rend un continuum. 20 entiers y répondent et
    tiennent dans `results_summary`.
    """
    h = [0] * nb
    if not valeurs or vmax <= 0:
        return h
    for v in valeurs:
        k = int(v / vmax * (nb - 1))
        h[min(max(k, 0), nb - 1)] += 1
    return h


#: Bornes d'histogramme par descripteur (la dernière classe absorbe au-delà).
_BORNES_HISTO = {'duree': 60.0, 'spread_first': 20.0, 'spread_robuste': 20.0,
                 'pas_median': 5.0, 'net_sur_chemin': 1.0}


#: Familles de classe : YOLO fait alterner car↔truck (même gabarit, même FAMILLE) mais un
#: deux-roues n'est jamais un quatre-roues — les relier est une association fausse (mesuré le
#: 2026-09-29 : motos vues à droite fondues dans une voiture vue à l'avant, gid 743/739).
# Dérivées depuis le 2026-12-26 des familles d'objets COMMUNES (`model_coverage.OBJECT_FAMILIES`,
# celles que lisent aussi les surcouches) : les trois du suivi, sous les mêmes clés, la même table.
from wama.common.services.model_coverage import OBJECT_FAMILIES  # noqa: E402

TRACKED_FAMILIES = ('two_wheel', 'four_wheel', 'person')
CLASS_FAMILY = {name: family.key for family in OBJECT_FAMILIES if family.key in TRACKED_FAMILIES
                for name in family.classes}


# IoU de deux boîtes [x0, y0, x1, y1] (0 si l'une manque) — DÉLÈGUE au domicile unique depuis le
# 2026-10-05 (`wama_data.functions.geometry.shapes.box_iou`, porté au commun avec l'anonymizer et la
# métrique de continuité, qui en portaient chacun une copie identique). Le nom reste importable ici.
from wama_data.functions.geometry.shapes import box_iou  # noqa: E402


# Les pièces d'ASSOCIATION des pistes (doublon d'une même image, famille dominante, recollement
# un pour un, fusion des doublons de chaîne) vivent depuis le 2026-11-26 au monde Data
# (`wama_data.functions.kinematics.track_association`, `ROADMAP §17quater` 2c), DÉPLACÉES mot
# pour mot : l'anonymizer suit avec les mêmes. Les noms restent importables ici.
from wama_data.functions.kinematics.track_association import (  # noqa: E402,F401
    DUPLICATE_BOX_IOU, DUPLICATE_MERGE_M, DUPLICATE_MERGE_MAX_OBS, claims_distinct_box,
    duplicate_chain_merges, one_to_one_stitches)
from wama_data.functions.kinematics.track_association import dominant_family as _dominant_family  # noqa: E402


def dominant_family(votes, min_weight=2.0, min_share=0.7):
    """Famille DOMINANTE d'un track — la pièce commune (`track_association.dominant_family`)
    sur les familles de véhicules du cam_analyzer (`CLASS_FAMILY`)."""
    return _dominant_family(votes, min_weight, min_share, families=CLASS_FAMILY)


def families_conflict(fam_a, fam_b):
    """Deux familles établies et différentes : l'association est refusée."""
    return fam_a is not None and fam_b is not None and fam_a != fam_b


def _mixed_family_gids(cls_votes, min_weight=3.0, minority_share=0.2):
    """Métrique A/B de ⚑ class_family_gate : nombre de tracks dont une AUTRE famille pèse plus
    de `minority_share` des votes (deux-roues et quatre-roues fondus dans un même gid)."""
    n = 0
    for votes in cls_votes.values():
        by_family = defaultdict(float)
        for cls, w in votes.items():
            if CLASS_FAMILY.get(cls):
                by_family[CLASS_FAMILY[cls]] += w
        total = sum(by_family.values())
        if total >= min_weight and len(by_family) > 1 and \
                sorted(by_family.values())[-2] / total > minority_share:
            n += 1
    return n


def reanchor_ghosts(ghost_links, smoothed, shuttle_at, *, use_smoothed=True, ego_length_m=4.75,
                  ego_width_m=2.11, velocities=None, frame_dt=None, use_hermite=False):
    """Repose les fantômes sur la trajectoire LISSÉE et retire ceux tombés dans l'emprise navette.

    `ghost_links` : [(frame, détection fantôme, gid, f0, f1, a, fn)] — le fantôme de l'image `fn`
    est à la fraction `a` du trou entre les observations réelles `f0` et `f1` ; `smoothed` :
    {(gid, fn): (e, n)} des observations RÉELLES lissées ; `shuttle_at(fn)` → (e, n, cap) de la
    navette (centre arrière). Modifie les détections en place ; rend (sauts au bord du trou en m,
    nombre retirés). Sans les deux points lissés, le fantôme garde l'interpolation brute.

    ⚑ ghost_hermite (`use_hermite`, 2026-10-05) : entre les deux points lissés, une courbe qui
    respecte les VITESSES lissées aux deux bords (`velocities` = {(gid, image): (ve, vn)},
    `frame_dt` = secondes par image) au lieu de la ligne droite — plus de cassure de cap au bord du
    trou (`hermite_ghost` → `kinematics.gap_fill.hermite_gap`, repli linéaire si les vitesses ne sont
    pas cohérentes avec la corde)."""
    jumps, removed = [], 0
    for fr, det, gid, f0, f1, a, fn in ghost_links:
        s0, s1 = smoothed.get((gid, f0)), smoothed.get((gid, f1))
        lat, lon = det['vehicle_xy']
        if use_smoothed and s0 and s1:
            if use_hermite and velocities is not None and frame_dt:
                we, wn = hermite_ghost(s0, velocities.get((gid, f0)), s1, velocities.get((gid, f1)),
                                       (f1 - f0) * frame_dt, a)
            else:
                we, wn = s0[0] + a * (s1[0] - s0[0]), s0[1] + a * (s1[1] - s0[1])
            se, sn, sh = shuttle_at(fn)
            lat, lon = world_to_vehicle(we, wn, se, sn, sh)
            det['world_en'] = [round(we, 2), round(wn, 2)]
            det['vehicle_xy'] = [round(lat, 3), round(lon, 3)]
            det['dist_euclid_m'] = round(math.hypot(lat, lon), 1)
        # saut d'affichage au bord du trou (métrique A/B de la bascule)
        for edge, sp in ((f0 + 1, s0), (f1 - 1, s1)):
            if fn == edge and sp:
                jumps.append(math.hypot(det['world_en'][0] - sp[0], det['world_en'][1] - sp[1]))
        # emprise : origine = centre arrière, la silhouette s'étend vers l'avant (cf. JS)
        if abs(lat) < ego_width_m / 2 + 0.2 and -0.5 < lon < ego_length_m - 0.1:
            fr.detections.remove(det)
            removed += 1
    return jumps, removed


#: Champs qu'ÉCRIT le tracking 360° sur une détection RÉELLE. Un calcul les réécrit tous : ce
#: qu'il ne réécrit pas ne doit pas lui survivre (`reset_tracker_fields`).
TRACKER_FIELDS = ('global_track_id', 'world_en', 'world_vel', 'stable_class', 'stable_class_margin',
                  'artifact', 'placement_source')


def reset_tracker_fields(detections, removed=None) -> int:
    """Retire des détections réelles les champs d'un calcul PRÉCÉDENT du tracking 360° ; rend le
    nombre de détections touchées. Les fantômes (`predicted`) ont leur propre purge.

    Mesuré le 2026-09-30 (session 4da52df3) : le tracker n'écrivait ces champs que là où il avait
    une valeur, sans jamais effacer l'ancienne. 293 153 détections de STATIONNÉS (99,8 %) gardaient
    un `world_en` d'un calcul antérieur — le lissage exclut les stationnés —, à 6 m en médiane de
    leur ancre fraîche (p90 27 m, max 838 m : un autre objet, les gids ayant été renumérotés), et
    17 737 détections marquées artefact portaient un `global_track_id` alors que le tracker les
    exclut de l'association : les Indicateurs, qui regroupent par gid, les fondaient dans le track
    de l'objet qui porte aujourd'hui ce numéro."""
    n = 0
    for d in detections or []:
        if d.get('predicted'):
            continue
        keys = [k for k in TRACKER_FIELDS if k in d]
        for k in keys:
            del d[k]
        if keys:
            n += 1
            if removed is not None:      # pour mesurer, en fin de calcul, ce qui n'est PAS réécrit
                removed.append((d, frozenset(keys)))
    return n


def stale_fields_report(removed) -> dict:
    """Ce que la purge a réellement retiré de PÉRIMÉ : les détections qui portaient un gid ou une
    position monde et que le calcul courant ne réécrit pas. Le nombre de détections purgées, lui,
    compte aussi celles réécrites à l'identique — il ne dit rien du périmé."""
    out = {'detections_reset': len(removed), 'dropped_gid': 0, 'dropped_world_en': 0}
    for d, keys in removed:
        if 'global_track_id' in keys and 'global_track_id' not in d:
            out['dropped_gid'] += 1
        if 'world_en' in keys and 'world_en' not in d:
            out['dropped_world_en'] += 1
    return out


#: ⚑ stitch_bidirectional : le raccord par l'arrière et le refus des sens opposés ne valent qu'entre
#: deux morceaux qui ROULENT franchement. En deçà, la direction n'est que du bruit de placement —
#: A/B du 2026-10-05 avec un seuil de 1 m/s : 18 000 paires refusées, recollements 1282 → 1120,
#: relais ratés 54 → 58, garés 698 → 732 (des garés vus de deux caméras « roulent » à 1-2 m/s).
STITCH_MOVING_MS = 3.0


def stitch_link_ratio(end_fit, start, start_fit, gate_m, *, bidirectional=False):
    """Écart NORMALISÉ (1 = bord de la porte `gate_m + 1,5 × trou`) entre la fin d'un morceau A et
    le début d'un morceau B, et le sens du raccord. Rend `(ratio, refusé, par_l_arrière)`.

    `end_fit` = (t_fin, t_sain, e, n, ve, vn) de A — point SAIN et vitesse ajustés sur sa queue ;
    `start` = (t0, e0, n0), 1ʳᵉ observation de B ; `start_fit` = (t0, t_sain, e, n, ve, vn) de B,
    le même ajustement sur sa TÊTE (None s'il n'y en a pas).

    Sans `bidirectional` : la règle d'avant — A prolongé jusqu'au début de B.
    ⚑ stitch_bidirectional (2026-10-05) : A et B jugés comme UNE trajectoire — on garde aussi le
    raccord de B RAMENÉ en arrière jusqu'à la fin de A (comparé à A prolongé au même instant), et le
    meilleur des deux compte. Constat de Fabien (G1588, 1780 s) : la Twingo qui double par la gauche
    ACCÉLÈRE — vue à l'arrière à ~3 puis 6,5 m/s, puis à l'avant à 11 m/s ; la vitesse de fin de A,
    ajustée sur sa queue saine (qui exclut sa dernière ½ s, la plus rapide), la faisait attendre à
    9,4 m de son retour (porte 5,3 m) ; B ramené tombe à ~4 m. Entre deux morceaux qui ROULENT
    (≥ `STITCH_MOVING_MS`), un raccord est REFUSÉ quand leurs mouvements sont opposés.
    Morceaux plus lents : la règle d'avant, inchangée (A/B ci-dessus `STITCH_MOVING_MS`)."""
    te, tw, ew, nw, ve, vn = end_fit
    t0, e0, n0 = start
    gap = t0 - te
    gate = gate_m + 1.5 * gap
    ratio = math.hypot(e0 - (ew + ve * (t0 - tw)), n0 - (nw + vn * (t0 - tw))) / gate
    if not bidirectional or start_fit is None:
        return ratio, False, False
    _t0b, tb, eb, nb, vbe, vbn = start_fit
    sa, sb = math.hypot(ve, vn), math.hypot(vbe, vbn)
    # Seulement entre deux morceaux qui ROULENT franchement. A/B du 2026-10-05 sans cette borne :
    # 85 garés perdus (26 au solde) — un garé vu à l'avant recollé à SA vue de l'arrière, qui
    # « roule » à 1-2 m/s (placement qui dérive d'une caméra à l'autre) : le lien est peut-être
    # juste, mais le filtre des garés refuse ensuite l'objet ainsi réuni.
    if sa < STITCH_MOVING_MS or sb < STITCH_MOVING_MS:
        return ratio, False, False
    if ve * vbe + vn * vbn < 0:
        return ratio, True, False
    a_at_end = (ew + ve * (te - tw), nw + vn * (te - tw))
    b_back = (eb - vbe * (tb - te), nb - vbn * (tb - te))
    back = math.hypot(b_back[0] - a_at_end[0], b_back[1] - a_at_end[1]) / gate
    return (back, False, True) if back < ratio else (ratio, False, False)


def track_head_fit(hist):
    """Ajustement linéaire de la TÊTE d'un morceau — le jumeau de l'ajustement de fin du recollement :
    fenêtre de 2 s commençant 0,5 s APRÈS la 1ʳᵉ observation (les toutes premières, boîte coupée à
    l'entrée du champ, sont les plus corrompues). `hist` = [(image, t, e, n, …)]. Rend
    (t0, t_sain, e, n, ve, vn), ou None faute de 3 points."""
    hs = sorted(hist, key=lambda h: h[1])
    t0 = hs[0][1]
    win = [h for h in hs if t0 + 0.5 <= h[1] <= t0 + 2.5] or hs[:4]
    if len(win) < 3:
        return None
    tm = sum(h[1] for h in win) / len(win)
    em = sum(h[2] for h in win) / len(win)
    nm = sum(h[3] for h in win) / len(win)
    den = sum((h[1] - tm) ** 2 for h in win)
    if den <= 1e-6:
        return None
    ve = sum((h[1] - tm) * (h[2] - em) for h in win) / den
    vn = sum((h[1] - tm) * (h[3] - nm) for h in win) / den
    # point SAIN = la droite ajustée au 1er instant de la fenêtre (pas la mesure brute)
    tb = win[0][1]
    return (t0, tb, em + ve * (tb - tm), nm + vn * (tb - tm), ve, vn)


def hermite_ghost(p0, v0, p1, v1, gap_s, a):
    """Position d'un fantôme à la fraction `a` d'un trou de `gap_s` secondes entre p0 (vitesse v0) et
    p1 (vitesse v1) — courbe d'Hermite : elle part dans la direction et à l'allure de l'arrivée, et
    rejoint la sortie de même, là où la ligne droite cassait le cap aux deux bords (⚑ ghost_hermite,
    2026-10-05). Repli LINÉAIRE quand les vitesses sont incohérentes avec la corde (la courbe
    s'écarterait de plus de max(2 m, ¼ de la corde) : un détour inventé est pire qu'une droite).

    DÉLÈGUE depuis le 2026-10-05 au domicile commun `wama_data.functions.kinematics.gap_fill.
    hermite_gap` (porté pour l'anonymizer, qui comble ses trous de détection de la même façon) — mêmes
    seuils par défaut, la garde de lenteur `min_speed_share` n'est pas demandée ici."""
    from wama_data.functions.kinematics.gap_fill import hermite_gap
    return hermite_gap(p0, v0, p1, v1, gap_s, a)


def track_rolls(hist, *, min_m=OFF_ROAD_MOVING_M, min_ms=PARKED_SPEED_FLOOR_MPS):
    """Un track ROULE-t-il ? Positions brutes `(image, instant, est, nord, classe)`, lues dans l'ordre
    des instants : son déplacement robuste (`robust_displacement`, médianes du premier et du dernier
    tiers — celui de la garde des garés) d'au moins `min_m`, à `min_ms` au moins. Métrique #7."""
    dist, speed = robust_displacement(sorted(hist, key=lambda h: h[1]))
    return dist >= min_m and speed >= min_ms


def range_fix(ego, curve, shift=None, terrain=None):
    """⚑ range_correction : position caméra (latéral, longitudinal) dont la DISTANCE est corrigée par
    une courbe de biais (`placement_metrics.correct_range`) — la direction est gardée. Sans courbe : telle
    quelle. `shift` = (hauteur, tangage de la projection, tangage d'apprentissage de la courbe) : le point
    est d'abord ramené sous le tangage où la courbe a été apprise (⚑ range_curve_same_pitch) ; un point
    que ce tangage ne voit pas au sol reste tel quel, sans correction. `terrain` (⚑ ground_relief) : ce qui
    ramène un point du sol plat sur le terrain, APRÈS le changement de tangage — celui-ci retrouve le pixel
    en supposant le sol plat — et avant la courbe, apprise sur ce terrain."""
    if ego is None:
        return None
    on_terrain = terrain or (lambda point: point)
    if curve is None:
        return on_terrain(ego)
    if shift is not None:
        from wama_data.functions.geometry.depth_geometry import ground_point_at_pitch
        moved = ground_point_at_pitch(ego[0], ego[1], *shift)
        if moved is None:
            return on_terrain(ego)
        ego = moved
    ego = on_terrain(ego)
    if ego is None:
        return None
    from wama_data.functions.geometry.placement_metrics import correct_range
    r = math.hypot(ego[0], ego[1])
    if r <= 0:
        return ego
    k = correct_range(r, curve) / r
    return (ego[0] * k, ego[1] * k)


def measure_range_bias(per_cam, parked, geo, projectors, pose_at, *, applied=None, shifts=None,
                       relief=None, observed=None):
    """Courbes de BIAIS DE DISTANCE de chaque caméra, mesurées sur les garés de CE calcul (2026-10-05,
    demande de Fabien : « le plus universel possible, par mesure automatisée — ne pas refaire ça à la
    main pour chaque nouvelle vue caméra »). Arbitre : un garé ne bouge pas (`placement_metrics.
    static_range_ratios`) ; méthodes jugées : la projection sol (`ground`) et la hauteur de boîte
    (`box`), chacune BRUTE — la courbe se réapprend toujours sur le brut, elle ne s'empile pas.

    `per_cam` = {caméra: (largeur, hauteur, {image: DetectionFrame})} ; `parked` = gids des garés ;
    `projectors` = {caméra: GroundProjector} (la référence PROCHE ; sans projecteur, la hauteur de boîte
    sert de référence) ; `pose_at(image)` → (e, n, cap) de la navette ; `applied` = {(caméra, méthode):
    courbe} appliquée pendant ce calcul — son résiduel (`<méthode>_corrige`) est le contrôle automatique ;
    `shifts` = {caméra: (hauteur, tangage, tangage d'apprentissage)} ramène la projection sol au tangage
    de sa courbe avant de l'appliquer, comme le placement (`range_fix`) ; `relief` (⚑ ground_relief,
    `ground_relief.SessionRelief`) : la projection sol suit le terrain, comme au placement.
    `observed` (un dict) : y range les observations de chaque caméra, telles que jugées ici.
    Rend {caméra: {'objects', 'reference', 'ground', 'box', 'ground_corrige'?, 'box_corrige'?}}."""
    from wama_data.functions.geometry.placement_metrics import range_bias_curve, static_range_ratios
    applied, shifts = applied or {}, shifts or {}
    from .ground_relief import flat_reach_m
    parked, reach = set(parked or ()), flat_reach_m(relief)
    out = {}
    for pos, (iw, ih, frames) in per_cam.items():
        g = geo.get(pos)
        if g is None:
            continue
        gp = projectors.get(pos)
        obs = []
        for fn, f in frames.items():
            dets = [d for d in (f.detections or []) if d.get('global_track_id') in parked
                    and not d.get('predicted') and not d.get('artifact') and d.get('class_name') in CLASS_DIMS]
            if not dets:
                continue
            se, sn, sh = pose_at(fn)
            ce, cn = ego_to_world(se, sn, sh, g['mount'][0], g['mount'][1])
            for d in dets:
                flat = ground_ego(gp, d.get('bbox'), reach) if gp is not None else None
                terrain = relief.at(pos, se, sn, sh) if relief is not None else None
                ge = range_fix(flat, None, terrain=terrain)
                pe = pinhole_ego(d, iw, ih, g.get('fov_v') or 60.0, fov_h_deg=g['fov_h'],
                                 dist_scale=g['dist_scale'], k1=g.get('k1') or 0.0)
                ref = ge if gp is not None else pe
                if ref is None:
                    continue
                xv, yv = _cam_to_vehicle(ref[0], ref[1], g['yaw'])
                re_, rn_ = ego_to_world(se, sn, sh, xv + g['mount'][0], yv + g['mount'][1])
                ranges = {'ground': math.hypot(*ge) if ge else None, 'box': math.hypot(*pe) if pe else None}
                for method, ego, how in (('ground', flat, (shifts.get(pos), terrain)), ('box', pe, ())):
                    c = applied.get((pos, method))
                    fixed = range_fix(ego, c, *how) if c is not None else None
                    if fixed is not None:
                        ranges[f'{method}_corrige'] = math.hypot(*fixed)
                obs.append((d['global_track_id'], ce, cn, re_, rn_, math.hypot(*ref), ranges))
        if observed is not None:
            observed[pos] = obs
        ratios, used = static_range_ratios(obs)
        if not used:
            continue
        out[pos] = {'objects': used, 'reference': 'ground' if gp is not None else 'box',
                    **{m: range_bias_curve(pairs) for m, pairs in ratios.items()}}
    return out


def steady_reference_camera(session, per_cam, parked, geo, shuttle_at, *, relief=None):
    """⚑ steady_reference_camera : la caméra sur laquelle les autres se règlent, choisie avec sa marge d'erreur
    (`placement_metrics.reference_camera`) sous des inclinaisons qui ne doivent RIEN à une autre caméra —
    calibration sol, ou passages piétons. Les garés jugés, eux, sont ceux de ce calcul.
    Rend (caméra ou None, son écart entre méthodes, son inclinaison propre, le détail par caméra)."""
    from wama_data.functions.geometry.placement_metrics import reference_camera
    pitched = session_ground_projectors(session, geo, False)
    own, seen = {pos: gp for pos, (gp, _pitch) in pitched.items()}, {}
    measure_range_bias(per_cam, parked, geo, own, shuttle_at, relief=relief, observed=seen)
    # sans projection sol, une caméra se juge contre elle-même : elle ne peut pas servir de référence
    camera, detail = reference_camera({pos: obs for pos, obs in seen.items() if pos in own})
    if camera is None:
        return None, None, None, detail
    pitch = pitched[camera][1]
    if pitch is None:
        pitch = ((session.config or {}).get('ground_calib') or {})[camera]['pitch_deg']
    return camera, detail[camera]['gap'], pitch, detail


#: Écart (°) sous lequel le tangage d'apprentissage d'une courbe de portée est celui en service.
RANGE_CURVE_PITCH_TOL_DEG = 0.01


def range_curves_to_apply(range_bias, pitches, heights=None, *, same_pitch=False):
    """Courbes de portée à appliquer à CE calcul (⚑ range_correction), lues de `config['range_bias']`
    = {caméra: {'ground', 'box', 'reference', 'pitch_deg'?}} ; `pitches` = {caméra: tangage de la
    projection sol de ce calcul}, `heights` = {caméra: hauteur de la caméra (m)}. Une courbe s'applique si
    elle est plausible (`range_curve_is_usable`).

    Sous `same_pitch` (⚑ range_curve_same_pitch, 2026-12-20) : la courbe de projection SOL juge la
    projection d'un tangage, et au loin un degré déplace le point d'un quart de sa portée. Mesuré sur
    `4da52df3` : le tracking du 2026-10-29 a appris le tangage par l'écartement des garés ET la courbe sous
    l'ancien tangage ; les deux appliqués ensemble placent l'arrière jusqu'à 36 % trop loin. Et ce tangage
    bouge d'un calcul à l'autre (avant 13,05 ↔ 14,05°, droite 19 → 23,25° en cinq passages) : attendre un
    tangage identique ne corrigerait presque jamais. Le point est donc RAMENÉ sous le tangage
    d'apprentissage (`depth_geometry.ground_point_at_pitch`, sténopé sur sol plat) avant la courbe. Une
    courbe sol dont le tangage d'apprentissage ou la hauteur est inconnu (d'avant le 2026-12-20) attend ;
    la courbe de hauteur de boîte, qui ne dépend pas du tangage, s'applique toujours.
    Rend ({(caméra, méthode): courbe}, {caméra: (hauteur, tangage, tangage d'apprentissage)} à ramener,
    {caméra: (tangage d'apprentissage, tangage en service)} en attente)."""
    from wama_data.functions.geometry.placement_metrics import range_curve_is_usable
    heights = heights or {}
    applied, shifts, held = {}, {}, {}
    for pos, v in (range_bias or {}).items():
        v = v or {}
        for method in ('ground', 'box'):
            curve = v.get(method)
            if not (curve and range_curve_is_usable(curve)[0]):
                continue
            if same_pitch and method == 'ground':
                learned, now, h = v.get('pitch_deg'), pitches.get(pos), heights.get(pos)
                if learned is None or now is None or not h:
                    held[pos] = (learned, now)
                    continue
                if abs(learned - now) > RANGE_CURVE_PITCH_TOL_DEG:
                    shifts[pos] = (h, now, learned)
            applied[(pos, method)] = curve
    return applied, shifts, held


#: Recherche d'inclinaison par l'écartement des garés : ±5° autour du tangage en service, par pas de 1°
#: puis de 0,25° autour du meilleur. Au-delà de 5°, ce n'est plus un réglage fin : la calibration sol
#: elle-même est à reprendre.
OFFSET_PITCH_SPAN_DEG = 5.0
#: Garés minimum, vus de près par la caméra ET par l'ancre, pour qu'un tangage soit proposé.
OFFSET_PITCH_MIN_OBJECTS = 20


def offset_pitch_search(session, per_cam, parked, geo, anchor, anchor_obs, path, pose_at, time_at, pitches, *,
                        center_place=False, per_object=40, relief=None, anchor_pitch=None):
    """Tangage de chaque caméra qui ANNULE son écart d'écartement des garés avec l'ancre (2026-10-05,
    métrique #6 `static_offset_gaps`, demande de Fabien : trajectoires droites incurvées autour de la
    navette, et « le plus universel possible, par mesure automatisée »). Un garé ne bouge pas : sa
    distance à la trajectoire de la navette ne doit pas dépendre de la caméra qui le voit ; l'ancre est
    la caméra dont la projection sol et la hauteur de boîte s'accordent (`agreeing_camera`).

    Pour chaque caméra à projection sol (`pitches` = {caméra: tangage en service}) sauf l'ancre, ses
    garés sont RE-PROJETÉS à chaque tangage candidat — bas de boîte au sol, centre du véhicule sous
    `center_place` (axe parallèle à la navette, comme un garé), repère monde ; ni courbe de portée ni relais par
    la hauteur de boîte : c'est l'inclinaison qu'on règle, pas ce qui la corrige — et confrontés aux observations
    proches de l'ancre (`anchor_obs`, telles que le suivi les a placées, courbe de portée comprise).
    `pose_at(image)` → (e, n, cap) de la navette, `time_at(image)` → instant (même base que `path`).
    `per_object` borne le nombre d'observations par garé (coût) ; `relief` : le terrain (⚑ ground_relief),
    suivi ici comme au placement. `anchor_pitch` (⚑ steady_reference_camera) : l'inclinaison propre de l'ancre ;
    ses garés sont alors re-projetés EXACTEMENT comme ceux des autres, et `anchor_obs` ne sert pas — sans quoi les
    autres absorberaient sa courbe de portée, ou le réglage qu'elle tenait d'une ancienne référence. Rend {caméra: {'from_deg', 'pitch_deg',
    'gap_before_m', 'gap_after_m', 'objects', 'anchor'}} — mesure seule ; ⚑ offset_pitch_calib
    l'applique au calcul suivant."""
    from wama_data.functions.geometry.placement_metrics import static_offset_gaps
    from wama_data.functions.geometry.shapes import visible_face_to_center
    from .ground_relief import flat_reach_m
    parked, reach = set(parked or ()), flat_reach_m(relief)
    out = {}

    def samples_of(pos):
        g = geo[pos]
        _iw, _ih, frames = per_cam[pos]
        by_obj = defaultdict(list)
        for fn, f in frames.items():
            for d in (f.detections or []):
                gid = d.get('global_track_id')
                if (gid in parked and not d.get('predicted') and not d.get('artifact')
                        and d.get('class_name') in CLASS_DIMS and d.get('bbox')):
                    by_obj[gid].append((fn, d['bbox'], d['class_name']))
        samples = []
        for gid, rows in by_obj.items():
            step = max(1, len(rows) // per_object)
            for fn, bb, cls in rows[::step]:
                se, sn, sh = pose_at(fn)
                ce, cn = ego_to_world(se, sn, sh, g['mount'][0], g['mount'][1])
                samples.append((time_at(fn), gid, bb, cls, se, sn, sh, ce, cn))
        return samples

    def placed(pos, pitch, samples):
        """Les garés de `samples` au sol sous `pitch`, ou None sans projection."""
        g = geo[pos]
        gp = ground_projector_for(session, pos, g, pitch_deg=pitch)
        if gp is None:
            return None
        rows = []
        for t, gid, bb, cls, se, sn, sh, ce, cn in samples:
            ego = ground_ego(gp, bb, reach)
            if relief is not None:
                ego = relief.place(ego, pos, se, sn, sh)
            if ego is None:
                continue
            if center_place:
                dims = CLASS_DIMS[cls]
                ego = visible_face_to_center(ego[0], ego[1], dims[0], dims[1], 0.0 - g['yaw'])
            xv, yv = _cam_to_vehicle(ego[0], ego[1], g['yaw'])
            e, n = ego_to_world(se, sn, sh, xv + g['mount'][0], yv + g['mount'][1])
            rows.append((t, pos, gid, e, n, ce, cn))
        return rows

    if anchor_pitch is not None and anchor in per_cam:
        anchor_obs = placed(anchor, anchor_pitch, samples_of(anchor)) or []
    for pos, p0 in (pitches or {}).items():
        if pos == anchor or pos not in per_cam or p0 is None:
            continue
        samples = samples_of(pos)
        if not samples:
            continue

        def gap_at(pitch):
            rows = placed(pos, pitch, samples)
            if rows is None:
                return None, 0
            res = static_offset_gaps(list(anchor_obs) + rows, path).get('gaps', {}).get(f'{pos}-{anchor}')
            return (res['median_m'], res['objects']) if res else (None, 0)

        before, n0 = gap_at(p0)
        if before is None or n0 < OFFSET_PITCH_MIN_OBJECTS:
            continue
        tried = {p0: before}
        for k in range(-int(OFFSET_PITCH_SPAN_DEG), int(OFFSET_PITCH_SPAN_DEG) + 1):
            p = round(p0 + k, 2)
            if p not in tried:
                tried[p] = gap_at(p)[0]
        coarse = min((p for p, v in tried.items() if v is not None), key=lambda p: abs(tried[p]))
        for k in (-0.75, -0.5, -0.25, 0.25, 0.5, 0.75):
            p = round(coarse + k, 2)
            if abs(p - p0) <= OFFSET_PITCH_SPAN_DEG and p not in tried:
                tried[p] = gap_at(p)[0]
        best = min((p for p, v in tried.items() if v is not None), key=lambda p: abs(tried[p]))
        out[pos] = {'from_deg': round(p0, 2), 'pitch_deg': best, 'gap_before_m': before,
                    'gap_after_m': tried[best], 'objects': n0, 'anchor': anchor}
    return out


def tuned_under(offset_pitch, rule):
    """Les inclinaisons réglées, avec la règle qui a choisi leur caméra de référence quand ce n'est pas la règle
    historique (`homography_estimator.reference_rule`) : elles ne servent que sous la même, pour tous les
    calculs qui projettent (`session_ground_projectors`)."""
    return {pos: {**v, 'rule': rule} if rule else v for pos, v in offset_pitch.items()}


def offset_pitch_is_usable(entry):
    """Un tangage proposé par `offset_pitch_search` ne s'applique que s'il n'AGRANDIT pas l'écart, sur assez
    de garés, sans sortir de la plage de recherche. Rend le tangage, ou None.
    « N'agrandit pas » et non « réduit » : une caméra qui a CONVERGÉ (tangage inchangé, écart déjà ~0) doit
    garder son tangage — l'exigence stricte la renvoyait au tangage d'origine au calcul suivant (rejeu du
    2026-10-05 : gauche 19° → 15,5°, écart +0,01 → +1,29 m)."""
    if not entry:
        return None
    try:
        if (entry['objects'] >= OFFSET_PITCH_MIN_OBJECTS
                and abs(entry['pitch_deg'] - entry['from_deg']) <= OFFSET_PITCH_SPAN_DEG
                and abs(entry['gap_after_m']) <= abs(entry['gap_before_m'])):
            return float(entry['pitch_deg'])
    except (KeyError, TypeError):
        return None
    return None


def session_ground_projectors(session, geo, measured_pitch, marking=None):
    """Les projections sol de chaque caméra, telles que le tracking 360° les emploie : tangage de la
    calibration, ou, quand `measured_pitch` le demande, celui que le tracking mesure par l'écartement des
    garés (`offset_pitch`) s'il est plausible. Rend `{caméra: (projecteur, tangage appliqué ou None)}`.
    Partagé avec la passe « Dimensions des objets », qui apprend CONTRE cette projection (une autre l'aurait
    fait apprendre contre une référence que le tracking n'emploie pas, relevé le 2026-12-19), et avec le
    TTC/PET. Chaque appelant lit SA bascule : ⚑ offset_pitch_calib pour le tracking et les dimensions,
    ⚑ prediction_offset_pitch pour le TTC.

    ⚑ marking_pitch (2026-12-23) passe AVANT : le tangage mesuré sur un repère sûr — la longueur des bandes
    de passage piéton, passe « Contrôle des caméras » (`ortho_markings.marking_pitches`) — remplace, pour
    les caméras où il s'applique, celui de l'écartement des garés, pour TOUS les appelants (une même
    caméra ne se projette pas sous deux tangages dans une chaîne). `marking` = {caméra: tangage} imposé
    (le contrôle des caméras, qui sert sa propre mesure du moment) ; None = lu sous la bascule."""
    from .ortho_markings import marking_pitches
    marks = marking_pitches(session, geo) if marking is None else marking
    op_cfg = ((session.config or {}).get('offset_pitch') or {}) if measured_pitch else {}
    if op_cfg:                     # réglées sur une référence choisie autrement : le tracking ne les sert plus non plus
        from .features import effective
        from .homography_estimator import reference_rule
        rule = reference_rule(effective(session))
        op_cfg = {pos: v for pos, v in op_cfg.items() if (v or {}).get('rule') == rule}
    out = {}
    for pos in geo:
        pitch = marks.get(pos)
        if pitch is None:
            pitch = offset_pitch_is_usable(op_cfg.get(pos))
        gp = ground_projector_for(session, pos, geo[pos], pitch_deg=pitch)
        if gp is not None:
            out[pos] = (gp, pitch)
    return out


def annotate_global_tracks(session, fov_v_deg=60.0, gate_m=3.5, max_gap_s=2.5,
                           frame_range=None, spread_max_m=6.0, path_ratio_max=None, persist=True, evidence=None):
    """
    Assigne un `global_track_id` à chaque détection (objets suivis) de toutes les caméras
    ANALYSÉES, associées en repère monde. Retourne le nombre de tracks globaux créés.

    `persist=False` : le même calcul, sans écrire une détection (essai de bascules, `utils.flag_campaign`).
    `evidence` (un dict) : y range les OBSERVATIONS derrière les métriques #3, #5, #7 et #9, datées en temps GPS —
    {'continuity', 'pairs', 'moving', 'ray'} —, pour les juger par morceaux de session et non sur un total.
    """
    DF = apps.get_model('cam_analyzer', 'DetectionFrame')
    from .ego_pose import effective_gps_track   # ⚑ shuttle_filter : filtrée si ON, sinon brute
    gt = effective_gps_track(session)
    if len(gt) < 5:
        return 0
    to_local = make_local_frame(gt)
    from .prediction_adapter import antenna_offset
    sh_traj = shuttle_trajectory(gt, to_local, antenna=antenna_offset(session))
    if len(sh_traj) < 5:
        return 0

    # ── Caméras réellement analysées (position connue + détections présentes) ──
    cams = []
    for c in session.cameras.all():
        if c.position in CAMERA_YAW and DF.objects.filter(camera=c).exists():
            cams.append(c)
    if not cams:
        return 0

    fps = cams[0].fps or 12.0
    from .prediction_adapter import gps_time_mapping
    scale, off = gps_time_mapping(session)
    _geo = camera_geometry(session)  # yaw/FOV/montage réels par caméra (rig + session)
    from .features import effective as _features_effective
    _feat = _features_effective(session)
    _family_gate = _feat.get('class_family_gate', True)
    _same_cam_excl = _feat.get('same_camera_exclusion', True)
    _center_place = _feat.get('vehicle_center_placement', False)
    _cut_inner = _feat.get('cut_box_inner_edge', False)
    from wama_data.functions.geometry.shapes import visible_face_to_center, cut_box_face_center

    from .track_links import session_links
    _visual_links = session_links(session, _feat)   # ⚑ visual_track_links, None éteinte

    def _chain_key(det, pos):
        """La chaîne d'une détection : sa caméra et son numéro de piste — ou la piste qu'elle prolonge
        (⚑ visual_track_links) ; None sans numéro."""
        tid = det.get('track_id')
        if tid is None:
            return None
        return pos, (tid if _visual_links is None else _visual_links.key(pos, tid, fn))

    def _vehicle_axis(det, pos, t, shuttle_heading):
        """Axe long d'un véhicule dans le repère NAVETTE (°, horaire) : la vitesse de son track s'il
        roule, sinon parallèle à la navette (garés le long de la voie)."""
        _lk = chain.get(_chain_key(det, pos))
        _tr = by_gid.get(_lk['gid']) if _lk and (t - _lk['t']) <= 4.0 else None
        if _tr is not None and math.hypot(_tr['ve'], _tr['vn']) > 1.5:
            return math.degrees(math.atan2(_tr['ve'], _tr['vn'])) - shuttle_heading
        return 0.0
    # ── Artefacts collés à l'image (reflets de vitrage) — chantier 1, 2026-07-19 ──
    # Détectés par cinématique pure AVANT l'association : bbox quasi immobile pendant
    # que la navette avance = pas un objet du monde. Marqués (jamais supprimés) et
    # exclus du tracking quand la bascule ⚑ artifact_filter est active.
    _artifact_tids = set()
    if _feat.get('artifact_filter', True):
        try:
            from .artifact_filter import detect_static_artifacts
            _artifact_tids = detect_static_artifacts(session)
        except Exception:
            logger.warning('detect_static_artifacts failed (non-blocking)', exc_info=True)
    _head_obs = defaultdict(list)   # gid -> [(pos, t, bbox)] pour le cap serveur des ancrés
    _cam_dims = {c.position: (c.width or 384, c.height or 248) for c in cams}
    # ⚑ auto_ground_calib OU ⚑ depth_estimation (étape 2a / usage 4 §[E]) : projecteurs sol par
    # caméra depuis la calib persistée (angle estimé par homographie OU par profondeur). La calib
    # est produite en amont par store_ground_calib ; la SOURCE (homographie/profondeur) est
    # transparente ici — le tracker consomme le même champ. Vide si les deux bascules sont OFF
    # → placement pinhole inchangé.
    # SOURCE DE PLACEMENT par détection (gap G7 rendu VISIBLE, 2026-09-05) : le repli
    # `ground_ego → pinhole` était silencieux, donc un A/B ⚑ ON/OFF comparait du pinhole à un
    # MÉLANGE sol+pinhole sans le dire. Chaque détection reçoit `placement_source` ∈
    # {'ground:homographie', 'ground:depth', 'pinhole', 'pinhole_relaxed'} — suffixe '+height' quand
    # ⚑ far_object_height y a fondu la hauteur de boîte — et les compteurs
    # remontent au rapport — un placement mixte se COMPTE au lieu de se supposer.
    _gc_src = {p: ((v or {}).get('source') or 'homographie')
               for p, v in (((session.config or {}).get('ground_calib')) or {}).items()
               if isinstance(v, dict)}
    _src_counts = defaultdict(int)
    _gproj = {}
    # ⚑ offset_pitch_calib (2026-10-05) : tangage par caméra qui annule l'écart d'écartement des garés avec
    # l'ancre, MESURÉ au calcul précédent (`offset_pitch_search`, plus bas) — appliqué s'il est plausible.
    _op_cfg = ((session.config or {}).get('offset_pitch') or {}) if _feat.get('offset_pitch_calib', False) else {}
    # ⚑ marking_pitch (2026-12-23) : tangage mesuré sur la longueur des bandes de passage piéton, qui passe
    # avant le précédent (`session_ground_projectors`) — une caméra qu'il sert n'est pas « réglée sur l'ancre »
    from .ortho_markings import marking_pitches
    _marks = marking_pitches(session, _geo)
    _pitch_used = {}   # caméra -> tangage de sa projection sol dans CE calcul (base de la recherche)
    if _feat.get('auto_ground_calib', False) or _feat.get('depth_estimation', False):
        for pos, (gp, _op_p) in session_ground_projectors(
                session, _geo, _feat.get('offset_pitch_calib', False)).items():
            _gproj[pos] = gp
            _pitch_used[pos] = _op_p if _op_p is not None else (
                ((session.config or {}).get('ground_calib') or {}).get(pos) or {}).get('pitch_deg')
        if _op_cfg:
            logger.info('tangage par l\'écartement des garés (⚑ offset_pitch_calib) : %s',
                        {p: offset_pitch_is_usable(v) for p, v in _op_cfg.items()})
        if _marks:
            logger.info('tangage par la longueur des bandes de passage piéton (⚑ marking_pitch, passe AVANT '
                        'l\'écartement des garés) : %s', _marks)
        if _gproj:
            logger.info('projection sol active (⚑ auto_ground_calib/depth_estimation) pour %s',
                        sorted(_gproj.keys()))
    # ⚑ range_correction (2026-10-05) : courbes de BIAIS DE DISTANCE mesurées AUTOMATIQUEMENT au calcul
    # précédent (`measure_range_bias`, plus bas, sur ses garés) — par caméra et par méthode, sans rien à
    # saisir pour une nouvelle vue. Une courbe n'est appliquée que si elle est plausible
    # (`range_curve_is_usable` : rapports bornés, distance corrigée croissante).
    # Tangage de la projection sol de CE calcul, par caméra — celle que la mesure de portée prend pour
    # référence proche : retenu avec la courbe, il dit sous quel tangage elle a été apprise.
    _gcal = (session.config or {}).get('ground_calib') or {}
    _ref_pitch = {p: (_pitch_used.get(p) if p in _gproj else (_gcal.get(p) or {}).get('pitch_deg'))
                  for p in _geo}
    _rb_applied, _rb_shift, _rb_held = {}, {}, {}
    if _feat.get('range_correction', False):
        _rb_applied, _rb_shift, _rb_held = range_curves_to_apply(
            (session.config or {}).get('range_bias'), _ref_pitch,
            {p: (_gcal.get(p) or {}).get('height_m') for p in _geo},
            same_pitch=_feat.get('range_curve_same_pitch', False))
        logger.info('correction de portée (⚑ range_correction) : %s ; ramenées au tangage d\'apprentissage : '
                    '%s ; en attente : %s', sorted(_rb_applied) or 'aucune courbe', _rb_shift or 'aucune',
                    _rb_held or 'aucune')
    # ⚑ object_dimensions (2026-12-18) : hauteur RÉELLE de chaque objet, apprise de près par la passe
    # « Dimensions des objets » (`utils/object_dimensions`) — son facteur RELATIF multiplie la distance
    # par la hauteur de boîte de CET objet ; la part commune à la caméra reste à ⚑ range_correction.
    # Sans effet sur un placement par projection sol, qui ne dépend pas de la taille de l'objet.
    from .object_dimensions import object_scales
    _obj = object_scales(session) if _feat.get('object_dimensions', False) else None
    if _feat.get('object_dimensions', False):
        logger.info('hauteur réelle des objets (⚑ object_dimensions) : %s',
                    'facteurs rangés' if _obj else "aucun facteur : passe « Dimensions des objets » à lancer")
    # ⚑ far_object_height (2026-12-18) : au loin, la hauteur de boîte prend le relais de la projection
    # sol, que le tangage de la navette y fait divaguer. Fondu entre FAR_HEIGHT_FROM_M et
    # FAR_HEIGHT_FROM_M + FAR_HEIGHT_BLEND_M de distance sol, boîte entière seule (la projection sol
    # refuse une boîte coupée). Hauteur de la CLASSE, ou de l'objet si ⚑ object_dimensions est ON —
    # mesuré le 2026-12-19 : le facteur par objet n'y gagne rien (40-80 m : 14,4 % contre 13,8 %).
    _far_h = _feat.get('far_object_height', False)
    _far_used = 0
    # ⚑ ground_relief (2026-12-31) : la projection sol suit le terrain (altitudes IGN) au lieu d'un plan —
    # le même objet pour le placement et pour les deux mesures apprises plus bas
    from .ground_relief import flat_reach_m, session_relief
    _relief = session_relief(session, to_local, _geo, _feat)
    _reach = flat_reach_m(_relief)
    _relief_seen = None

    per_cam = {}
    for c in cams:
        iw = getattr(c, 'width', None) or 384
        ih = getattr(c, 'height', None) or 248
        _q = DF.objects.filter(camera=c)
        if frame_range:
            _q = _q.filter(frame_number__gte=frame_range[0], frame_number__lte=frame_range[1])
        frames = {f.frame_number: f for f in _q.only('frame_number', 'detections')}
        per_cam[c.position] = (iw, ih, frames)
    if _visual_links is not None:
        _visual_links.recognise({p: {fn: f.detections for fn, f in frames.items()} for p, (_w, _h, frames) in per_cam.items()})

    all_fns = sorted({fn for (_, _, frames) in per_cam.values() for fn in frames})
    tracks = []        # {id, e, n, ve, vn, last_t}
    track_hist = defaultdict(list)   # gid -> [(fn, t, world_e, world_n, class)]
    cls_votes = defaultdict(lambda: defaultdict(float))   # gid -> {classe: Σ confiance}
    chain = {}    # (pos, track_id) -> {'gid', 't'} : verrou de chaîne par caméra
    by_gid = {}   # gid -> track : accès direct pour le verrou de chaîne
    next_id = 1
    dirty = set()
    # Un calcul part de ZÉRO : sans cette purge, tout ce qu'il ne réécrit pas (stationnés non
    # lissés, artefacts exclus, détections qui ne s'associent plus) gardait l'état d'un calcul
    # antérieur — autre pose navette, autres numéros de track.
    _reset = []
    for (_iw, _ih, frames) in per_cam.values():
        for f in frames.values():
            if reset_tracker_fields(f.detections, _reset):
                dirty.add(f)

    _continuity_obs = []   # (image, caméra, chaîne détecteur, gid, e, n) — métrique #3
    _pair_obs = []         # (instant, caméra, gid, e, n, caméra e, caméra n, méthode) — métrique #5, mesures pleines
    _chain_switch = defaultdict(int)
    _live_chain = {}   # (gid, caméra) -> (chaîne détecteur, dernier instant) — ⚑ birth_same_camera_guard
    _birth_guard = _feat.get('birth_same_camera_guard', True)
    _weak_large_untracked = defaultdict(int)   # caméra -> grandes boîtes faibles sans piste (mesure)
    for fn in all_fns:
        t = fn / fps * scale + off
        se, sn, sh = _shuttle_pose_at(sh_traj, t)
        _cam_world = {}   # caméra -> sa position monde à cet instant (métrique #5)
        # Détections de cette frame (toutes caméras) en position monde.
        dets_here = []
        for pos, (iw, ih, frames) in per_cam.items():
            f = frames.get(fn)
            if not f:
                continue
            for d in (f.detections or []):
                # mesure seule, toutes classes (la page dessine aussi celles que le tracking ne suit pas) :
                # ce que la bascule d'affichage des grandes boîtes faibles masque — son A/B
                if is_hidden_by_weak_large_boxes(d, iw, ih):
                    _weak_large_untracked[pos] += 1
                if d.get('class_name') not in CLASS_DIMS:
                    continue
                # Accepte les détections suivies (track_id) ET les objets SEGMENTÉS sans
                # track_id (le tracker global les suit par position monde). Exclut les
                # fantômes (predicted) qui n'ont ni track_id ni source segmentation.
                if d.get('track_id') is None and d.get('source') != 'segmentation':
                    continue
                if ((pos, d.get('track_id')) in _artifact_tids
                        or (_feat.get('artifact_filter', True)
                            and _giant_reflection(d, iw, ih))):
                    d['artifact'] = True   # marqué, jamais supprimé (bascule ⚑ à l'affichage)
                    dirty.add(f)
                    continue               # exclu de l'association (pas un objet du monde)
                _g = _geo[pos]
                ego = None
                _psrc = None

                def _box_ego(d=d, pos=pos, _g=_g):
                    # distance par la hauteur de boîte ; facteur de l'objet (⚑ object_dimensions) lu ICI
                    # seulement, pour que `object_scales_applied` ne compte que les détections corrigées
                    _k = _obj.factor(pos, d.get('track_id'), fn) if _obj else 1.0
                    e = pinhole_ego(d, iw, ih, fov_v_deg, fov_h_deg=_g['fov_h'],
                                    dist_scale=_g['dist_scale'] * _k, k1=_g['k1'])
                    return None if e is None else range_fix(e, _rb_applied.get((pos, 'box')))  # ⚑ range_correction
                if _gproj.get(pos) is not None:
                    # ⚑ auto_ground_calib : projection SOL du bas de bbox (angle estimé)
                    # avec fallback pinhole si hors de portée utile — jamais de trou.
                    ego = range_fix(ground_ego(_gproj[pos], d.get('bbox'), _reach),
                                    _rb_applied.get((pos, 'ground')),            # ⚑ range_correction
                                    _rb_shift.get(pos),                          # ⚑ range_curve_same_pitch
                                    _relief.at(pos, se, sn, sh) if _relief is not None else None)  # ⚑ ground_relief
                    if ego is not None:
                        _psrc = 'ground:' + _gc_src.get(pos, 'homographie')
                        if _far_h:                                                # ⚑ far_object_height
                            ego, _relayed = far_height_relay(ego, d.get('bbox'), (iw, ih), _box_ego)
                            if _relayed:
                                _psrc += '+height'
                                _far_used += 1
                if ego is None:
                    ego = _box_ego()
                    if ego is not None:
                        _psrc = 'pinhole'
                relaxed = False
                if ego is None:
                    # Mesure DÉGRADÉE (bbox coupée au bord) : autorisée UNIQUEMENT pour
                    # PROLONGER une chaîne déjà appariée — jamais pour créer un track.
                    # Cas dépassement (audit 2026-07-17, G432) : le véhicule qui longe la
                    # navette est coupé au bord sur ~100 % des frames de la caméra
                    # latérale → il disparaissait du tracker pendant toute la phase de
                    # dépassement et ressortait avec un nouveau gid. Le latéral est
                    # biaisé (centre bbox tronqué) mais borné — suffisant pour maintenir
                    # la continuité.
                    tid = d.get('track_id')
                    dm = d.get('distance_m')
                    bb = d.get('bbox')
                    if (tid is None or dm is None
                            or not (isinstance(bb, (list, tuple)) and len(bb) >= 4)):
                        continue
                    dm = dm * _g['dist_scale']   # jamais ⚑ object_dimensions ici : boîte TRONQUÉE (A/B 2026-12-18)
                    if (pos, 'box') in _rb_applied:                                  # ⚑ range_correction
                        from wama_data.functions.geometry.placement_metrics import correct_range
                        dm = correct_range(dm, _rb_applied[(pos, 'box')])
                    fx = iw / (2.0 * math.tan(math.radians(_g['fov_h']) / 2.0))
                    _ux = undistorted_x((bb[0] + bb[2]) / 2.0, bb[3], iw, ih, fx, _g['k1'])
                    ego = (dm * (_ux - iw / 2.0) / fx, dm)
                    # ⚑ cut_box_inner_edge (2026-10-03) : le centre d'une boîte coupée est celui de la
                    # partie VISIBLE. On part du bord INTÉRIEUR (non coupé) et on prolonge de la demi-
                    # étendue apparente du véhicule — passage de 519 s : la boîte coupée de l'avant
                    # plaçait la voiture à 8,7 m de la mesure de la latérale, qui la voyait entière.
                    _cut_l, _cut_r = bb[0] <= 8, bb[2] >= iw - 8
                    _dims = CLASS_DIMS.get(d.get('class_name'))
                    if _cut_inner and _dims and _cut_l != _cut_r:
                        _inner = bb[2] if _cut_l else bb[0]
                        _xi = undistorted_x(_inner, bb[3], iw, ih, fx, _g['k1'])
                        ego = cut_box_face_center(dm * (_xi - iw / 2.0) / fx, dm, -1 if _cut_l else 1,
                                                  _dims[0], _dims[1], _vehicle_axis(d, pos, t, sh) - _g['yaw'])
                    relaxed = True
                    _psrc = 'pinhole_relaxed'
                d['placement_source'] = _psrc
                _src_counts[_psrc] += 1
                # ⚑ vehicle_center_placement (2026-10-03) : le point mesuré est le bas-centre de la
                # boîte — le contact au sol de la FACE VUE, pas le centre du véhicule. Repoussé le
                # long de la ligne de visée jusqu'au centre (`visible_face_to_center`). Axe du
                # véhicule : la vitesse de son track s'il roule, sinon parallèle à la navette (garés
                # le long de la voie). Constat de Fabien, 511,8 s : garés étiquetés 4-5 m, dessinés à
                # moitié sur la voie, donc jamais reconnus garés (rejet « sur_voie »).
                if _center_place:
                    _dims = CLASS_DIMS.get(d.get('class_name'))
                    if _dims:
                        ego = visible_face_to_center(ego[0], ego[1], _dims[0], _dims[1],
                                                     _vehicle_axis(d, pos, t, sh) - _g['yaw'])
                xv, yv = _cam_to_vehicle(ego[0], ego[1], _g['yaw'])
                xv, yv = xv + _g['mount'][0], yv + _g['mount'][1]
                e, n = ego_to_world(se, sn, sh, xv, yv)
                dets_here.append((f, d, e, n, pos, relaxed))

        # Association plus-proche-voisin (gating + prédiction). On autorise plusieurs
        # détections → même track (fusion des doublons vus par 2 caméras).
        # Gate CROISSANT avec le trou (2026-07-17) : à la COUTURE inter-caméras, le
        # véhicule est coupé au bord (exclu par le garde-fou pinhole) pendant ~1-2 s →
        # le gate fixe + gap 1 s cassait la continuité (perte du G entre avant et
        # latérale, constat #537/G313). On tolère un trou plus long, avec une exigence
        # de proximité qui se relâche avec l'incertitude (~1,5 m/s de dérive).
        # ⚑ same_camera_exclusion : les gids déjà pris DANS CETTE IMAGE par une détection de la
        # même caméra — deux boîtes d'une même image sont deux objets (la fusion de doublons
        # voulue plus haut est INTER-caméras). Mesuré le 2026-09-29 : trois voitures garées en
        # file vues à gauche, toutes G4712 (2,3 / 4,3 / 4,7 m).
        _claimed = defaultdict(dict)     # pos -> {gid: [bbox, ...]}
        # ⚑ chain_lock_priority (2026-10-01) : les chaînes DÉJÀ verrouillées réclament leur gid AVANT
        # que les chaînes nouvelles ne cherchent un plus-proche-voisin. Sans cet ordre, une chaîne
        # nouvelle traitée en premier pouvait prendre le gid d'un objet suivi, que sa propre chaîne
        # trouvait ensuite « pris par une autre boîte » : 1111 changements forcés de gid mesurés.
        if _feat.get('chain_lock_priority', True):
            def _locked_first(item):
                _d, _pos = item[1], item[4]
                _k = _chain_key(_d, _pos)
                return 0 if (_k and _k in chain and (t - chain[_k]['t']) <= 4.0) else 1
            dets_here.sort(key=_locked_first)
        for f, d, e, n, pos, relaxed in dets_here:
            _tid = d.get('track_id')
            ck = _chain_key(d, pos)
            best = None
            _lock_note = None
            # ── VERROU DE CHAÎNE ── : un track YOLO par caméra est une chaîne
            # temporellement cohérente — une fois appariée à un gid, elle le GARDE.
            # L'association frame par frame faisait churner le gid sur un même track
            # (track avant #166 = 6 gids différents, audit dépassement 2026-07-17).
            # Le plus-proche-voisin ne sert plus qu'à apparier les chaînes NOUVELLES.
            if ck and ck in chain and (t - chain[ck]['t']) <= 4.0:
                best = by_gid.get(chain[ck]['gid'])
                if _same_cam_excl and best is not None and \
                        claims_distinct_box(_claimed[pos].get(best['id']), d.get('bbox')):
                    best = None          # le gid est déjà pris par un AUTRE objet de cette caméra
                    _lock_note = 'verrou_pris_par_autre_boite'
            elif ck and ck in chain:
                _lock_note = 'verrou_expire'
            if best is None:
                # NN — STRICT pour les mesures dégradées (ratio < 0.7, jamais de
                # création) : c'est le pont physique du dépassement — le véhicule qui
                # longe la navette est vu par la caméra latérale mais 100 % coupé au
                # bord ; il peut REJOINDRE un track existant, pas en fonder un.
                best_ratio = 0.7 if relaxed else 1.0
                _dfam = CLASS_FAMILY.get(d.get('class_name')) if _family_gate else None
                for tr in tracks:
                    dt = t - tr['last_t']
                    if dt < 0 or dt > max_gap_s:
                        continue
                    # ⚑ class_family_gate : une nouvelle chaîne d'un deux-roues ne rejoint pas un
                    # track établi de quatre-roues (et inversement)
                    if _dfam and families_conflict(_dfam, tr.get('fam')):
                        continue
                    if _same_cam_excl and claims_distinct_box(_claimed[pos].get(tr['id']), d.get('bbox')):
                        continue
                    # ⚑ birth_same_camera_guard (2026-10-01) : CETTE caméra voit déjà ce track par une
                    # AUTRE chaîne, vivante il y a moins de 0,5 s (une détection manquée ne la tue
                    # pas) — c'est un autre objet. L'exclusion ci-dessus ne voyait que l'image en cours :
                    # une chaîne née pendant une détection manquée du voisin s'y fondait, puis les deux
                    # chaînes se disputaient le gid (913 changements forcés mesurés).
                    # Une boîte qui RECOUVRE la dernière de l'autre chaîne n'est pas un autre objet :
                    # c'est le détecteur qui a changé de numéro pour le même véhicule — elle doit
                    # pouvoir reprendre son gid (sans quoi la garde fabriquait des pertes).
                    if _birth_guard:
                        _lv = _live_chain.get((tr['id'], pos))
                        if (_lv is not None and _lv[0] != ck and t - _lv[1] <= 0.5
                                and box_iou(_lv[2], d.get('bbox')) < DUPLICATE_BOX_IOU):
                            continue
                    pe = tr['e'] + tr['ve'] * dt
                    pn = tr['n'] + tr['vn'] * dt
                    ratio = math.hypot(e - pe, n - pn) / (gate_m + 1.5 * dt)
                    if ratio < best_ratio:
                        best, best_ratio = tr, ratio
                if best is None and relaxed:
                    continue   # dégradée sans correspondance → ignorée
            if best is None:
                best = {'id': next_id, 'e': e, 'n': n, 've': 0.0, 'vn': 0.0, 'last_t': t}
                tracks.append(best)
                by_gid[next_id] = best
                next_id += 1
            else:
                dt = t - best['last_t']
                if dt > 1e-3:
                    # Vitesse LISSÉE (EMA α=0.3) + rejet des mesures aberrantes. Le delta
                    # instantané brut ((e−e₀)/dt, dt≈1/12 s) transformait ~25 cm de bruit
                    # de position (pinhole ±20 % + cap ego GPS) en ~3 m/s de vitesse
                    # fantôme : le gate prédictif (e+ve·dt) partait n'importe où → hand-off
                    # cassé, et les véhicules garés « roulaient » à 1-3 km/h.
                    # Audit vue de dessus 2026-07-16.
                    rve = (e - best['e']) / dt
                    rvn = (n - best['n']) / dt
                    if math.hypot(rve, rvn) > 15.0:   # >54 km/h en urbain = jitter
                        rve = rvn = 0.0
                    best['ve'] = 0.7 * best['ve'] + 0.3 * rve
                    best['vn'] = 0.7 * best['vn'] + 0.3 * rvn
                    best['e'], best['n'], best['last_t'] = e, n, t
            d['global_track_id'] = best['id']
            _continuity_obs.append((fn, pos, _tid, best['id'], e, n, d.get('bbox')))
            if not relaxed:   # une boîte coupée au bord est une mesure biaisée : hors de l'accord entre caméras
                _cw = _cam_world.get(pos)
                if _cw is None:
                    _cw = _cam_world[pos] = ego_to_world(se, sn, sh, *_geo[pos]['mount'])
                _pair_obs.append((t, pos, best['id'], e, n, _cw[0], _cw[1], d.get('placement_source')))
            # Diagnostic (2026-10-01) : une chaîne de détecteur qui CHANGE de gid, et pourquoi.
            if ck and ck in chain and chain[ck]['gid'] != best['id']:
                _chain_switch[_lock_note or 'autre'] += 1
            _claimed[pos].setdefault(best['id'], []).append(d.get('bbox'))
            if ck:
                chain[ck] = {'gid': best['id'], 't': t}   # verrou de chaîne (voir plus haut)
                _live_chain[(best['id'], pos)] = (ck, t, d.get('bbox'))
            _bb = d.get('bbox')
            if (not relaxed and isinstance(_bb, (list, tuple)) and len(_bb) >= 4
                    and _bb[0] > 8 and _bb[2] < _cam_dims.get(pos, (384, 248))[0] - 8):
                # Observation pour le CAP serveur des ancrés (bbox non coupée seulement —
                # une bbox tronquée fausse l'étendue apparente, donc le ratio).
                _head_obs[best['id']].append((pos, t, (float(_bb[0]), float(_bb[1]),
                                                       float(_bb[2]), float(_bb[3]))))
            track_hist[best['id']].append((fn, t, e, n, d.get('class_name', 'car')))
            # Vote de classe pondéré par la confiance : YOLO fait flapper car↔truck
            # d'une frame à l'autre sur le même véhicule → la classe STABLE d'un track
            # est la majorité pondérée sur toute sa durée (écrite en 2e passe).
            cls_votes[best['id']][d.get('class_name', 'car')] += float(d.get('confidence') or 0.5)
            if _family_gate:
                # famille dominante tenue À JOUR sur le track (lue en O(1) par l'association)
                best['fam'] = dominant_family(cls_votes[best['id']])
            dirty.add(f)

    # Métrique A/B de ⚑ same_camera_exclusion (avant recollement) : images×caméras où un même gid
    # porte deux boîtes réelles ou plus.
    _same_camera_shared = 0
    for (_iw, _ih, _frames) in per_cam.values():
        for _f in _frames.values():
            _by = defaultdict(list)
            for d in (_f.detections or []):
                if d.get('global_track_id') is not None and not d.get('predicted') and not d.get('artifact'):
                    _by[d['global_track_id']].append(d.get('bbox'))
            if any(len(bs) > 1 and any(box_iou(bs[0], b) < DUPLICATE_BOX_IOU for b in bs[1:])
                   for bs in _by.values()):
                _same_camera_shared += 1

    # ── RECOLLEMENT DE TRACKLETS (stitching) ─────────────────────────────────────
    # Cas dépassement (audit 2026-07-17, G432) : le véhicule qui double traverse la
    # zone AVEUGLE arrière↔latérale (aucun recouvrement caméras) et ses détections
    # latérales sont coupées au bord → le tracklet arrière et le tracklet avant
    # restaient deux gids distincts. On recolle les tracklets dont la CINÉMATIQUE
    # s'aligne : B commence peu après la fin de A, à la position PRÉDITE par la
    # vitesse de fin de A (gate croissant avec le trou, comme l'association).
    # Grâce au verrou de chaîne, les tracklets sont propres → le recollement par
    # extrémités est fiable. Les tracks lents (< 1 m/s) ne pontent que 2 s max
    # (deux garés voisins ne doivent JAMAIS fusionner).
    stitch_gap_s = 6.0
    alias = {}

    def _root(g):
        while g in alias:
            g = alias[g]
        return g

    # ⚑ duplicate_chain_merge (2026-10-04) : un identifiant qui n'est qu'un DOUBLON de détecteur d'un
    # autre (boîtes superposées dans une même image, à moins de 2 m) y est fondu AVANT le recollement —
    # sinon sa fin reste une fin de trajectoire, que le recollement peut prolonger vers un autre
    # véhicule (G459 à 525,1 s, `duplicate_chain_merges`). Historiques et votes de classe sont
    # regroupés tout de suite : le recollement ne doit plus voir le doublon comme un morceau à part.
    _dup_merges = {}
    if _feat.get('duplicate_chain_merge', False):
        _dup_merges = duplicate_chain_merges(_continuity_obs)
        if _dup_merges:
            alias.update(_dup_merges)
            track_hist, cls_votes = remap_by_alias(track_hist, cls_votes, _root)

    # État de FIN robuste par tracklet : ajustement linéaire (t → e, n) sur la queue
    # SAINE de l'historique — fenêtre 2,5 s finissant 0,5 s AVANT la vraie fin. Les
    # toutes dernières mesures d'un track qui sort du champ (bbox tronquée, portée
    # < 3 m) sont les plus corrompues : prédire depuis le dernier état brut faisait
    # systématiquement rater le pont du dépassement (constat G252→G256, données 4da52).
    _endfit = {}
    for gid, hist in track_hist.items():
        hs = sorted(hist, key=lambda h: h[1])
        te = hs[-1][1]
        win = [h for h in hs if te - 2.5 <= h[1] <= te - 0.5] or hs[-4:]
        tr = by_gid.get(gid)
        if len(win) >= 3:
            tm = sum(h[1] for h in win) / len(win)
            em = sum(h[2] for h in win) / len(win)
            nm = sum(h[3] for h in win) / len(win)
            den = sum((h[1] - tm) ** 2 for h in win)
            if den > 1e-6:
                ve = sum((h[1] - tm) * (h[2] - em) for h in win) / den
                vn = sum((h[1] - tm) * (h[3] - nm) for h in win) / den
                _endfit[gid] = (te, win[-1][1], win[-1][2], win[-1][3], ve, vn)
                continue
        if tr is not None:
            _endfit[gid] = (te, tr['last_t'], tr['e'], tr['n'], tr['ve'], tr['vn'])

    _starts = []
    for gid, hist in track_hist.items():
        hs = min(hist, key=lambda h: h[1])
        _starts.append((gid, hs[1], hs[2], hs[3]))
    _starts.sort(key=lambda s: s[1])
    # ⚑ stitch_bidirectional (2026-10-05) : la TÊTE de chaque morceau est ajustée comme sa queue,
    # pour juger un raccord dans les deux sens (`stitch_link_ratio`).
    _bidir = _feat.get('stitch_bidirectional', False)
    _startfit = {gid: track_head_fit(hist) for gid, hist in track_hist.items()} if _bidir else {}
    _fam_of = ({g: dominant_family(v, min_share=0.6) for g, v in cls_votes.items()}
               if _family_gate else {})
    _stitch_refused = 0
    # Diagnostic (2026-10-01) : pour chaque début de tracklet, POURQUOI il n'a pas été recollé — un
    # recollement qui écarte l'essentiel de ses candidats doit dire par quelle porte.
    _stitch_diag = defaultdict(int)
    # ⚑ stitch_one_to_one (2026-10-03) : le recollement n'avait AUCUNE contrainte d'appariement —
    # plusieurs débuts pouvaient prolonger la MÊME fin, et un début pouvait rejoindre un groupe dont un
    # autre membre était présent au même moment. De recollement en recollement, des groupes de
    # dizaines de véhicules se formaient (G2788 : 1584 observations sur 48 m, voitures, vélos et
    # motos, 20 chaînes à l'avant) — invisibles des doublons, qu'elles faisaient même baisser.
    # Mesuré par `tracking_continuity.switchbacks`. Une fin ne se prolonge qu'UNE fois, et jamais
    # vers un groupe déjà présent (tolérance 0,25 s).
    # L'attribution se fait au MEILLEUR AJUSTEMENT (couples triés par écart à la position prédite),
    # pas dans l'ordre d'apparition : sinon un mauvais candidat apparu le premier prenait la fin, et
    # le bon successeur était refusé (1342 refus mesurés en ordre d'apparition).
    _one_to_one = _feat.get('stitch_one_to_one', False)
    _span = {g: (min(h[1] for h in hist), max(h[1] for h in hist)) for g, hist in track_hist.items()}
    _pairs = []                                       # (écart, début, fin) candidats, ⚑ stitch_one_to_one
    for gid, t0, e0, n0 in _starts:
        best_g, best_ratio = None, 1.0
        _slow_in_gate = False
        _near = None
        _has_pair = False
        for og, fit in _endfit.items():
            if _root(og) == _root(gid):
                continue
            te, tw, ew, nw, ve, vn = fit
            gap = t0 - te
            if gap <= 0 or gap > stitch_gap_s:
                continue
            sp = math.hypot(ve, vn)
            # A prolongé jusqu'au début de B (depuis son point sain) ; sous ⚑ stitch_bidirectional,
            # aussi B ramené jusqu'à la fin de A, et le sens des deux mouvements
            ratio, _wrong_way, _by_back = stitch_link_ratio(fit, (t0, e0, n0), _startfit.get(gid),
                                                            gate_m, bidirectional=_bidir)
            if _wrong_way:
                _stitch_diag['paires_refusees_sens'] += 1
                continue
            if _by_back and ratio < 1.0:
                _stitch_diag['paires_dans_porte_par_l_arriere'] += 1
            if sp < 1.0 and gap > 2.0:
                _slow_in_gate = _slow_in_gate or ratio < 1.0
                continue
            _near = ratio if _near is None else min(_near, ratio)
            if ratio < best_ratio:
                # ⚑ class_family_gate — compté seulement quand le recollement aurait eu LIEU
                # (dans le gate) : c'est la métrique A/B, pas le nombre de paires examinées
                if _family_gate and families_conflict(_fam_of.get(gid), _fam_of.get(og)):
                    _stitch_refused += 1
                    continue
                if _one_to_one:
                    _pairs.append((ratio, gid, og))      # attribué plus bas, au meilleur ajustement
                    _has_pair = True
                    continue
                best_g, best_ratio = og, ratio
        if _has_pair:
            continue
        if best_g is not None:
            alias[_root(gid)] = _root(best_g)
            _stitch_diag['recolle'] += 1
        elif _near is not None and _near < 1.0:
            _stitch_diag['refuse_famille'] += 1
        elif _slow_in_gate:
            _stitch_diag['bloque_lent_trou_sup_2s'] += 1
        elif _near is not None and _near < 2.0:
            _stitch_diag['juste_hors_gate'] += 1
        else:
            _stitch_diag['aucun_candidat'] += 1

    if _one_to_one:
        _links, _overlap_refused = one_to_one_stitches(_pairs, _span)
        for gid, og in _links:
            alias[_root(gid)] = _root(og)
        _stitch_diag['recolle'] += len(_links)
        _stitch_diag['refuse_groupe_deja_present'] += _overlap_refused
        _stitch_diag['refuse_un_pour_un'] += len({g for _, g, _ in _pairs} - {g for g, _ in _links})

    if alias:
        # Remap gid → racine PARTOUT : historiques, votes de classe, détections annotées
        # (les fantômes/stationnés/classe stable calculés ensuite héritent de la fusion).
        track_hist, cls_votes = remap_by_alias(track_hist, cls_votes, _root, dirty)

    # ⚑ trajectory_twin_merge (Fabien, 2026-10-06 : « le meilleur levier pour les doublons est la comparaison
    # de trajectoires proches ; j'observe des fantômes incohérents ») : deux identifiants restés proches,
    # jamais vus ensemble comme deux boîtes d'une image, qui ROULENT dans le même sens, sont un même véhicule
    # (`twin_tracks.trajectory_twins` — le geste de la métrique « paires proches entre caméras »). Réunis, ils
    # n'ont plus qu'une trajectoire : leurs trous se comblent ensemble, sans fantômes divergents. Jamais une
    # voiture et un deux-roues.
    _twins = None
    if _feat.get('trajectory_twin_merge', False):
        from wama_data.functions.kinematics.twin_tracks import trajectory_twins
        _tw, _twins = trajectory_twins([(o[0], o[1], _root(o[3]), o[4], o[5], o[6]) for o in _continuity_obs])
        _fam_tw = {g: dominant_family(v) for g, v in cls_votes.items()}
        _tw = {g: r for g, r in _tw.items() if not families_conflict(_fam_tw.get(g), _fam_tw.get(r))}
        _twins['fusions_retenues'] = len(_tw)
        if _tw:
            alias.update(_tw)
            track_hist, cls_votes = remap_by_alias(track_hist, cls_votes, _root, dirty)
        logger.info('[trajectoires jumelles] %s', _twins)

    # ── Détection des véhicules STATIONNÉS (garés) ──────────────────────────────
    # Track à vitesse max ~nulle sur toute sa vie = garé, SAUF s'il passe près d'une
    # intersection (voiture arrêtée au carrefour = pertinente, on la garde).
    # « Près » = rayon `parked_radius_m` de CHAQUE intersection du profil (2026-10-13, réglable) ;
    # absent → son rayon d'analyse, la règle historique (lu jusque-là dans les fenêtres, copie du
    # même rayon). Les fenêtres ne servent plus que sans profil.
    from .intersection_analyzer import parked_radius_m
    windows = session.intersection_windows or []
    _centers = list(getattr(getattr(session, 'profile', None), 'intersections', None) or []) or windows
    win_local = []
    for w in _centers:
        if w.get('lat') is not None and w.get('lon') is not None:
            we, wn = to_local(w['lat'], w['lon'])
            win_local.append((we, wn, parked_radius_m(w, 30.0)))

    # ⚑ parked_intersection_median (Fabien, 2026-10-28) : jugé sur la position MÉDIANE du track — la
    # zone exclue est alors le cercle dessiné (`near_intersection`).
    _on_median = _feat.get('parked_intersection_median', True)

    def _near_intersection(hs):
        return near_intersection(hs, win_local, on_median=_on_median)

    # Descripteurs par track — extraits en fonction PURE le 2026-09-11 pour que le chantier
    # de refonte du filtre (§D.3, verdict Fabien : « à REFAIRE, pas à régler ») puisse MESURER
    # des grandeurs candidates sans rejouer un monkeypatch fragile sur une variable locale.
    # Le filtre ci-dessous n'utilise que ce qu'il utilisait déjà : comportement INCHANGÉ
    # (gardé par un test d'empreinte).
    #
    # Métrique robuste au bruit : ÉTALEMENT spatial de la position monde sur la vie du
    # track (un véhicule garé reste groupé ; un mobile s'étale le long de son trajet).
    # ⚠ Critère VITESSE-AWARE (2026-07-17) : l'étalement seul marquait « garés » des
    # véhicules ROULANTS trackés brièvement (10 km/h × 1,5 s = 4 m < 6 m). Un stationné
    # doit être vu ASSEZ LONGTEMPS (≥ 4 s) avec une vitesse moyenne quasi nulle
    # (étalement/durée < 0,7 m/s ≈ 2,5 km/h), en plus du plafond absolu d'étalement.
    # ⚠⚠ CE FILTRE NE DISAIT RIEN DE CE QU'IL REJETTE (instrumenté le 2026-09-09, demande de
    # Fabien : « regarder ce que fait le code plutôt que supposer »). Quatre conditions
    # s'enchaînaient en silence : on lisait « 55 garés » sans savoir si les 3800 autres étaient
    # mobiles, vus trop brièvement, ou trop étalés. Deux sessions d'analyse EXTERNE (sur les
    # positions PERSISTÉES, donc lissées) ont conclu faux avant qu'on ne compte ici, à la
    # source, sur les positions BRUTES que le filtre juge réellement.
    # Le compte part dans `results_summary['stationary_rejects']` et en console : un filtre qui
    # écarte 97 % de ses candidats doit DIRE par quelle porte.
    # ⚑ parked_off_road (Fabien, 2026-09-30) : un garé est HORS DES VOIES DE CIRCULATION — l'emprise
    # de chaussée IGN (`geo.road_zones`) — et un immobile SUR la chaussée (feu, file, carrefour)
    # peut repartir à tout instant : il n'est jamais garé. Critère LATÉRAL, l'axe où le placement
    # tient (± 0,8 m par rangée) ; les portes d'étalement en mètres, qui mesurent le bruit de
    # placement (§D.3 bis), ne sont plus consultées. Emprise indisponible (réseau IGN) → portes
    # historiques, et le rapport le dit (`stationary_rule`).
    _footprint = _edge = None
    _stationary_rule = 'etalement'
    if _feat.get('parked_off_road', False):
        try:
            from .lane_map_recalage import road_footprint
            _footprint = road_footprint(session, gt, to_local)
        except Exception:
            logger.warning('emprise de chaussée indisponible (⚑ parked_off_road)', exc_info=True)
        if _footprint is None or _footprint.is_empty:
            _footprint = None
            _stationary_rule = 'etalement (emprise IGN indisponible)'
        else:
            _edge = _footprint.boundary
            _stationary_rule = 'hors_voies'
    # ⚑ parked_long_exposure (Fabien, 2026-10-06) : « POSE LONGUE » des garés — un suivi image par image
    # COUPE un objet immobile en fragments (sorties de champ, relais, détections manquées) ; trop brefs, ils
    # n'étaient pas reconnus garés, ou devenaient plusieurs garés au même endroit. Les fragments hors voies
    # qui ne roulent pas et dont les positions coïncident sont RÉUNIS avant de juger : la qualification, la
    # position fixe et le cap (ci-dessous) portent alors sur TOUTES les observations de l'objet. Exige
    # l'emprise de chaussée (⚑ parked_off_road) : sans elle, rien n'est réuni.
    # ⚑ parked_motion_vs_shuttle (Fabien, 2026-10-13 : « des garés hors voies continuent à bouger
    # légèrement et à apparaître ») : la garde de mouvement prenait la DÉRIVE de placement d'un garé — sa
    # position calculée glisse quand l'angle de vue change, navette en marche — pour un déplacement
    # (« en mouvement » : 959 des 1714 « hors voies » de 4da52df3). Un déplacement n'est retenu que s'il
    # dépasse aussi une part du chemin de la navette sur le même intervalle (`is_moving`).
    _vs_shuttle = _feat.get('parked_motion_vs_shuttle', False)
    # ⚑ parked_speed_floor (Fabien, 2026-10-13 : « il faut durcir les règles des garés ») : un « hors
    # voies » qui va à moins de ~7 km/h ne roule pas — c'est la dérive de son placement.
    _min_speed = PARKED_SPEED_FLOOR_MPS if _feat.get('parked_speed_floor', True) else PARKED_MOVE_MPS

    def _moving(hs):
        return is_moving(*parked_motion(hs, sh_traj), vs_shuttle=_vs_shuttle, min_speed=_min_speed)
    _lexp = None
    if _feat.get('parked_long_exposure', False) and _footprint is not None:
        from wama_data.functions.kinematics.static_fusion import long_exposure_groups
        _frag = long_exposure_candidates(track_hist, cls_votes, _footprint, _edge,
                                         moving=_moving if (_vs_shuttle or _min_speed != PARKED_MOVE_MPS)
                                         else None)
        _cand = {f[0] for f in _frag}
        _lx = long_exposure_groups(_frag, distinct_box_conflicts(_continuity_obs, _cand, _root))
        _lexp = {'candidats': len(_frag), 'fragments_reunis': len(_lx), 'objets': len(set(_lx.values()))}
        if _lx:
            alias.update(_lx)
            track_hist, cls_votes = remap_by_alias(track_hist, cls_votes, _root, dirty)
            _ho = defaultdict(list)                      # le cap aussi se prend sur toutes les vues
            for gid, obs in _head_obs.items():
                _ho[_root(gid)].extend(obs)
            _head_obs = _ho
        logger.info('[pose longue des garés] %s', _lexp)
    stationary_gids = []
    _rejets = {'moins_de_5_obs': 0, 'vu_moins_de_4s': 0, 'trop_etale': 0,
               'trop_rapide': 0, 'pres_intersection': 0, 'retenu': 0}
    if _footprint is not None:
        _rejets = {'moins_de_5_obs': 0, 'vu_moins_de_4s': 0, 'pas_un_vehicule': 0,
                   'sur_voie': 0, 'bord_de_voie': 0, 'avance': 0, 'pres_intersection': 0,
                   'en_mouvement': 0, 'retenu': 0}
    _candidats = []          # descripteurs des tracks qui ATTEIGNENT la décision
    # RÉFÉRENCE DE CALIBRATION SOL (2026-10-01) : les immobiles COMPACTS — portes d'étalement, de
    # vitesse et de carrefour —, évaluées QUELLE QUE SOIT la règle des garés. Deux rôles, deux
    # besoins : la qualification « garé » (⚑ parked_off_road) tolère le bruit de placement, la
    # calibration le MESURE. Mesuré le 2026-09-30/10-01 (rejeu, écritures neutralisées) : sur les
    # garés « hors voies » (1433-1694 objets, observés à 19 m) la calibration rendait un étalement de
    # 2,7 à 7,8 m et rejetait toutes les caméras — placement 100 % pinhole ; sur les compacts (115-155,
    # à 13 m) 0,64 à 1,45 m, toutes acceptées, quel que soit le placement de départ.
    calibration_reference = []

    def _compactness_gate(d, hs):
        spread = d['spread_first']
        # La porte d'ÉTALEMENT — elle écarte 45,4 % des candidats (mesuré 09/09).
        # `path_ratio_max` permet de lui substituer le rapport SANS DIMENSION (§D.3 bis).
        # ⚠⚠ DEUX AVERTISSEMENTS, tous deux mesurés le 11/09 et tous deux contre ma première
        # rédaction de ce commentaire :
        # 1. Ce n'est PAS « un seul facteur changé ». La porte SUIVANTE (`trop_rapide`) calcule
        #    `spread_first / durée` : la grandeur remplacée ici continue d'agir juste après —
        #    1216 des 1904 écartés par l'étalement sont simplement repris par la vitesse.
        #    **Remplacer une porte ne remplace pas une GRANDEUR tant qu'elle sert ailleurs
        #    dans la même cascade.**
        # 2. La candidate est RÉFUTÉE (§D.3 bis ③) : à distance égale à la navette (2,4 m
        #    contre 2,7 m), les retenus supplémentaires dispersent 4× plus. Cet argument reste
        #    ici parce qu'il est la COUTURE DE MESURE du chantier, pas parce qu'il serait la
        #    solution — le jour où la bonne grandeur sera trouvée, il lui cédera la place.
        if path_ratio_max is None:
            trop = spread >= spread_max_m
        else:
            trop = d['net_sur_chemin'] >= path_ratio_max
        if trop:
            return 'trop_etale'
        if (spread / d['duree']) >= 0.7:
            return 'trop_rapide'
        if _near_intersection(hs):
            return 'pres_intersection'
        return 'retenu'

    # Porte de sortie PAR TRACK (2026-10-03) : « pourquoi ce véhicule n'est-il pas garé ? » se
    # répondait par un compteur global — la question de Fabien à 511,8 s portait sur SIX voitures.
    _gate_by_gid = {}
    _motion_by_gid = {}      # « hors voies » : (déplacement m, vitesse m/s, chemin de la navette m)
    for gid, hist in track_hist.items():
        hs = sorted(hist)
        d = track_descriptors(hs)
        dur = d['duree']
        if d['n_obs'] < 5:
            _rejets['moins_de_5_obs'] += 1
            _gate_by_gid[gid] = 'moins_de_5_obs'
            continue
        _candidats.append(d)
        if dur < 4.0:
            _rejets['vu_moins_de_4s'] += 1
            d['porte'] = 'vu_moins_de_4s'
            _gate_by_gid[gid] = 'vu_moins_de_4s'
            continue
        compact = _compactness_gate(d, hs)
        if compact == 'retenu':
            calibration_reference.append(gid)
        if _footprint is not None:
            porte = off_road_gate(hs, cls_votes.get(gid), _footprint, _edge)
            _motion = parked_motion(hs, sh_traj) if porte == 'retenu' else None
            if _motion is not None:
                _motion_by_gid[gid] = _motion
            if porte == 'retenu' and d['net_sur_chemin'] > MAX_NET_OVER_PATH:
                porte = 'avance'
            # Près d'une INTERSECTION : jamais garé — la règle d'ORIGINE du filtre (« voiture arrêtée
            # au carrefour = pertinente »), que la branche hors voies contournait depuis le
            # 2026-09-30 : un véhicule TRAVERSANT le carrefour (G2759) y était figé en garé.
            if porte == 'retenu' and _near_intersection(hs):
                porte = 'pres_intersection'
            if porte == 'retenu' and _feat.get('parked_motion_guard', True):
                if is_moving(*_motion, vs_shuttle=_vs_shuttle, min_speed=_min_speed):
                    porte = 'en_mouvement'
            _rejets[porte] += 1
            d['porte'] = porte
            _gate_by_gid[gid] = porte
            if porte == 'retenu':
                stationary_gids.append(gid)
            continue
        _rejets[compact] += 1
        d['porte'] = compact
        _gate_by_gid[gid] = compact
        if compact == 'retenu':
            stationary_gids.append(gid)
    # ⚑ parked_twin_merge (Fabien, 2026-10-28) : des garés RETENUS à moins de 2 m, un même objet compté deux
    # fois — identifiant changé en cours de suivi, ou deux caméras non recollées — sont réunis APRÈS les
    # portes : la pose longue réunit des fragments à 1,5 m avant de juger, ces suspects-là (1,6 m médian,
    # mesuré le 2026-10-14) lui échappent. Jamais deux boîtes d'une même image ni deux passages distincts
    # (`parked_twins`). Les absorbés sortent par la porte « reuni ».
    _ptm = None
    if _feat.get('parked_twin_merge', False) and stationary_gids:
        from wama_data.functions.kinematics.parked_twins import (parked_twin_groups, parked_twin_pairs,
                                                                 twin_pair_counts)
        _objs = []
        for gid in stationary_gids:
            hs = track_hist.get(gid) or []
            if not hs:
                continue
            _objs.append((gid, *median_position(hs), sorted(h[1] for h in hs),
                          dominant_family(cls_votes.get(gid) or {}, min_weight=0.0, min_share=0.5)))
        _two = distinct_box_conflicts(_continuity_obs, set(stationary_gids), _root)
        _pt = parked_twin_groups(_objs, _two, twin_m=PARKED_TWIN_M)
        _ptm = {'before': twin_pair_counts(parked_twin_pairs(_objs, _two, twin_m=PARKED_TWIN_M)),
                'merged': len(_pt),
                'objects': len(set(_pt.values()))}
        if _pt:
            alias.update(_pt)
            track_hist, cls_votes = remap_by_alias(track_hist, cls_votes, _root, dirty)
            _ho = defaultdict(list)                      # le cap aussi se prend sur toutes les vues
            for gid, obs in _head_obs.items():
                _ho[_root(gid)].extend(obs)
            _head_obs = _ho
            stationary_gids = [g for g in stationary_gids if g not in _pt]
            # Un absorbé QUITTE la référence de calibration sans y faire entrer sa racine : elle n'a pas
            # passé les portes de compacité (rejeu du 2026-10-28 : racines à 4-6 m d'étalement, moyenne
            # de la référence 1,17 → 1,32 m quand on les y faisait entrer).
            calibration_reference = [g for g in calibration_reference if g not in _pt]
            for gid in _pt:
                _gate_by_gid[gid] = 'reuni'
            _rejets['retenu'] -= len(_pt)
            _rejets['reuni'] = len(_pt)
        logger.info('[garés en double réunis] %s', _ptm)
    _stat_set = set(stationary_gids)
    logger.info('[référence de calibration] %s immobiles compacts (garés retenus : %s, règle %s)',
                len(calibration_reference), len(stationary_gids), _stationary_rule)
    logger.info('[stationnés] %s', ' · '.join(f'{k}={v}' for k, v in _rejets.items()))
    _motion_stats = parked_motion_stats(_motion_by_gid, _gate_by_gid, _min_speed)
    if _motion_stats:
        logger.info('[stationnés/mouvement contre la navette] %s', _motion_stats)

    # Distribution des grandeurs CANDIDATES sur la population qui atteint la décision
    # (≥ 5 observations). Des quantiles, pas une moyenne : la question posée au chantier
    # §D.3 est de savoir si une grandeur SÉPARE la population en deux modes — une moyenne
    # ne le dirait pas, et 5210 tracks ne tiennent pas dans `results_summary`.
    _stat_candidats = {'n': len(_candidats)}
    for _k, _vmax in _BORNES_HISTO.items():
        _vals = [c[_k] for c in _candidats]
        _stat_candidats[_k] = _quantiles(_vals)
        _stat_candidats[_k + '_histo'] = {'vmax': _vmax, 'bins': _histogramme(_vals, _vmax)}
    # CROISEMENT : que dit la grandeur candidate de ceux que le filtre ACTUEL écarte ?
    # Une distribution globale ne le dit pas — or c'est la question qui décide d'une refonte :
    # la nouvelle grandeur retiendrait-elle ce que l'ancienne rejette, ou les mêmes ?
    _par_porte = {}
    for _c in _candidats:
        _par_porte.setdefault(_c.get('porte', '?'), []).append(_c['net_sur_chemin'])
    _stat_candidats['net_sur_chemin_par_porte'] = {
        _p: dict(_quantiles(_v), n=len(_v)) for _p, _v in _par_porte.items()}
    logger.info('[stationnés/candidats] %s', _stat_candidats)

    # ── Ancres MONDE des stationnés ─────────────────────────────────────────────
    # Un stationné est STATIQUE par définition : sa position monde est unique. La
    # reconstruire PAR FRAME le faisait « bouger/tourner » hors de l'axe caméra
    # (erreur de focale × gisement : quand la navette passe devant, le gisement
    # balaie → la position reconstruite décrit un arc ; dans l'axe l'erreur
    # latérale est ~nulle — diagnostic utilisateur 2026-07-18). Ancre = MÉDIANE
    # de toutes les observations du track (robuste aux mesures aberrantes),
    # servie en lat/lon à l'affichage qui dessine le garé à position FIXE.
    lat0, lon0 = gt[0]['lat'], gt[0]['lon']
    _m_lat = 111320.0
    _m_lon = 111320.0 * math.cos(math.radians(lat0))
    # Phase 1 : position (médiane) + CAP SERVEUR (chantier 2, 2026-07-19) — consensus
    # axial du ratio-bbox sur TOUTES les observations du track (la navette balaie des
    # gisements variés en passant devant un garé : très informatif, et bien plus stable
    # que l'EMA par frame au rendu). Phase 2 : prior CLUSTER (chantier 3) — les garés
    # voisins (< 15 m) partagent souvent leur axe (rangée/épi) : mélange axial pondéré
    # (soi ×2, voisins ×1), débrayable (⚑ heading_cluster).
    _anchor_tmp = {}
    for gid in stationary_gids:
        hs = track_hist.get(gid) or []
        if not hs:
            continue
        me, mn = median_position(hs)
        cands = []
        _v = cls_votes.get(gid)
        _cls = max(_v, key=_v.get) if _v else 'car'
        for pos, tt, bb in (_head_obs.get(gid) or [])[:400]:
            iw_o, ih_o = _cam_dims.get(pos, (384, 248))
            _, _, shh = _shuttle_pose_at(sh_traj, tt)
            # champ VERTICAL effectif (`camera_geometry`), cohérent avec le champ horizontal utilisé
            cands.extend(_ratio_heading_candidates(
                bb, iw_o, ih_o, _cls, _geo[pos], _geo[pos]['fov_v'], shh))
        _anchor_tmp[gid] = (me, mn, _axial_consensus(cands))

    if _feat.get('heading_cluster', True):
        _blended = {}
        for gid, (me, mn, hd) in _anchor_tmp.items():
            neigh = [ohd for og, (oe, on, ohd) in _anchor_tmp.items()
                     if og != gid and ohd is not None
                     and math.hypot(oe - me, on - mn) <= 15.0]
            if hd is not None and len(neigh) >= 2:
                sx = 2.0 * math.cos(math.radians(hd * 2))
                sy = 2.0 * math.sin(math.radians(hd * 2))
                for oh in neigh:
                    sx += math.cos(math.radians(oh * 2))
                    sy += math.sin(math.radians(oh * 2))
                _blended[gid] = (math.degrees(math.atan2(sy, sx)) / 2.0) % 180.0
        for gid, hd in _blended.items():
            me, mn, _ = _anchor_tmp[gid]
            _anchor_tmp[gid] = (me, mn, hd)

    # CAP PAR LA RANGÉE (2026-10-29, Fabien : « tous en créneau alors qu'ils sont en bataille ») : le ratio des
    # boîtes ne voit pas l'axe quand la voisine masque le flanc ; l'espacement de la rangée le dit
    # (`parked_rows`). Toujours MESURÉ (« cap des garés par rangée ») ; appliqué sous ⚑ heading_row_spacing.
    from wama_data.functions.kinematics.parked_rows import row_headings, row_heading_counts
    _rows = row_headings([(g, me, mn) for g, (me, mn, _hd) in _anchor_tmp.items()])
    parked_row_kinds = row_heading_counts(_rows)
    if _feat.get('heading_row_spacing', False):
        for gid, (kind, row_hd, _spacing) in _rows.items():
            if kind != 'unknown':
                me, mn, _ = _anchor_tmp[gid]
                _anchor_tmp[gid] = (me, mn, row_hd)
    logger.info('[garés] cap par rangée : %s', parked_row_kinds)

    # GARÉS EN DOUBLE (2026-10-06) : deux ancres de garés à moins de 2 m sont un même objet compté deux fois
    # (deux voitures garées sont à ≈ 2,3 m centre à centre de profil) — la mesure de ⚑ parked_long_exposure.
    # Ces paires par NATURE (2026-10-28) : seules les « suspects » sont un objet compté deux fois — les deux
    # boîtes d'une même image sont deux voitures, deux passages distincts ne s'affichent jamais ensemble
    # (146 et 155 des 336 paires rejouées le 2026-10-28). `parked_twins` reste le compte brut (toutes les
    # paires), comparable aux mesures consignées depuis le 2026-10-06.
    from wama_data.functions.kinematics.parked_twins import parked_twin_pairs, twin_pair_counts
    parked_twin_kinds = twin_pair_counts(parked_twin_pairs(
        [(g, me, mn, sorted(h[1] for h in track_hist.get(g) or [])) for g, (me, mn, _hd) in _anchor_tmp.items()],
        distinct_box_conflicts(_continuity_obs, set(_anchor_tmp), _root), twin_m=PARKED_TWIN_M))
    parked_twins = parked_twin_kinds['pairs']
    logger.info('[garés] %s ancres, %s paires à moins de %s m : %s', len(_anchor_tmp), parked_twins,
                PARKED_TWIN_M, parked_twin_kinds)

    stationary_anchors = {}
    for gid, (me, mn, hd) in _anchor_tmp.items():
        stationary_anchors[gid] = [round(lat0 + mn / _m_lat, 7),
                                   round(lon0 + me / _m_lon, 7),
                                   round(hd, 1) if hd is not None else None]

    # ── Comblement des trous de détection au hand-off (empreintes prédites) ──────
    # Pour chaque track, on interpole en repère MONDE entre avant/après le trou, puis on
    # convertit en repère véhicule et on insère une détection "fantôme" (predicted) dans
    # la frame front manquante. Bornes : trou ≤ max_gap_frames.
    front_frames = per_cam.get('front', (None, None, {}))[2]
    # Trou comblé jusqu'à 6 s (2026-07-17, « boucher les trous d'affichage » des dépassements ;
    # 1,2 s avant), aligné sur le recollement — INTERPOLATION entre 2 mesures réelles du même track.
    # ⚠ Un recollement FAUX se voit donc ici : une ligne droite inventée entre deux véhicules (G459,
    # 525,1 s — ⚑ duplicate_chain_merge).
    max_gap_frames = int(6.0 * fps)
    ghosts = 0
    ghost_links = []   # (frame, détection, gid, f0, f1, a, fn) — repris après le lissage
    if front_frames:
        # Retirer les anciens fantômes (idempotence si on recalcule).
        for fr in front_frames.values():
            if fr.detections and any(d.get('predicted') for d in fr.detections):
                fr.detections = [d for d in fr.detections if not d.get('predicted')]
                dirty.add(fr)
        for gid, hist in track_hist.items():
            if gid in _stat_set:
                continue   # trajectoire d'un STATIONNÉ = rien à reconstituer
            hist.sort()
            # positions monde uniques par frame (moyenne si doublons)
            byfn = {}
            for fn, t, e, n, cls in hist:
                pe, pn, k = byfn.get(fn, (0.0, 0.0, 0))
                byfn[fn] = (pe + e, pn + n, k + 1)
            fns_h = sorted(byfn)
            # Classe MAJORITAIRE du track (pondérée confiance), pas celle de la 1re frame
            # — un fantôme doit hériter de la classe stable (gabarit cohérent).
            _v = cls_votes.get(gid)
            cls = max(_v, key=_v.get) if _v else hist[0][4]
            for i in range(1, len(fns_h)):
                f0, f1 = fns_h[i - 1], fns_h[i]
                gap = f1 - f0
                if gap <= 1 or gap - 1 > max_gap_frames:
                    continue
                e0, n0 = byfn[f0][0] / byfn[f0][2], byfn[f0][1] / byfn[f0][2]
                e1, n1 = byfn[f1][0] / byfn[f1][2], byfn[f1][1] / byfn[f1][2]
                for fn in range(f0 + 1, f1):
                    fr = front_frames.get(fn)
                    if not fr:
                        continue
                    a = (fn - f0) / gap
                    we, wn = e0 + a * (e1 - e0), n0 + a * (n1 - n0)   # interpolation monde
                    t = fn / fps * scale + off
                    se, sn, sh = _shuttle_pose_at(sh_traj, t)
                    lat, lon = world_to_vehicle(we, wn, se, sn, sh)
                    # lon <= 0 accepté (2026-07-17) : la trajectoire doit être
                    # reconstituée AUSSI derrière/à côté de la navette (dépassement).
                    if fr.detections is None:
                        fr.detections = []
                    fr.detections.append({
                        'type': 'ghost', 'predicted': True, 'global_track_id': gid,
                        'class_name': cls, 'vehicle_xy': [round(lat, 3), round(lon, 3)],
                        # Position MONDE interpolée : même canal de consommation que les
                        # détections réelles lissées (world_en) — affichage uniforme.
                        'world_en': [round(we, 2), round(wn, 2)],
                        # Distance GÉOMÉTRIQUE dérivée de la position interpolée (repère
                        # véhicule, origine antenne) : donne au fantôme un tooltip chiffré
                        # et une couleur par distance (au lieu du cyan « aucune mesure »).
                        'dist_euclid_m': round(math.hypot(lat, lon), 1),
                    })
                    dirty.add(fr)
                    ghosts += 1
                    ghost_links.append((fr, fr.detections[-1], gid, f0, f1, a, fn))

    # ── Trajectoires LISSÉES des mobiles (Kalman + RTS, 2026-07-19) ─────────────────
    # Agrège TOUTES les observations monde d'un même gid (toutes caméras, toute la
    # manœuvre) et les lisse par Kalman avant + RTS arrière — le lissage utilise le
    # futur ET le passé de chaque point (pas de retard de phase). La position lissée
    # est écrite sur chaque détection (`world_en`, repère monde) : l'affichage la
    # CONSOMME au lieu de re-reconstruire par frame/caméra — plus de sauts au
    # changement de caméra ni de disparitions dues aux gardes par-frame.
    # Stationnés exclus (les ancres font mieux).
    from .trajectory_smoother import smooth_track
    smoothed = {}   # (gid, fn) -> (e, n)
    # (gid, fn) -> (vx, vy) m/s : vitesse LISSÉE du même filtre (2026-10-01) — le cap d'affichage
    # en dérive (`world_vel`) au lieu de la recalculer sur les quelques images vues par la page
    smoothed_vel = {}
    for gid, hist in track_hist.items():
        if gid in _stat_set or len(hist) < 5:
            continue
        try:
            out = smooth_track([(t, e, n) for (_fn, t, e, n, _c) in hist])
        except Exception:
            logger.debug('smooth_track failed gid=%s', gid, exc_info=True)
            continue
        by_t = {round(t, 4): (e, n, vx, vy) for t, e, n, vx, vy in out}
        for fn, t, _e, _n, _c in hist:
            v = by_t.get(round(t, 4))
            if v:
                smoothed[(gid, fn)] = (v[0], v[1])
                smoothed_vel[(gid, fn)] = (v[2], v[3])

    # ── Fantômes REPOSÉS sur la trajectoire LISSÉE (⚑ ghost_on_smoothed, 2026-09-29) ─────
    # Un fantôme interpolait entre les positions BRUTES encadrant le trou, alors que les
    # détections réelles s'affichent sur la trajectoire LISSÉE (`world_en`, bloc ci-dessus) :
    # chaque entrée/sortie de fantôme faisait SAUTER l'objet. Mesuré sur `4da52df3` : saut
    # p50 0,56 m / p90 2,25 m / p99 9,1 m contre un pas normal p50 0,12 m. On interpole entre
    # les deux points LISSÉS qui encadrent le trou. Et un fantôme dans l'EMPRISE de la navette
    # est physiquement impossible (le lien entre ses deux bouts est faux) : retiré.
    _prof = getattr(session, 'profile', None)
    _use_smooth = _feat.get('ghost_on_smoothed', True)
    ghost_jumps, ghosts_in_footprint = reanchor_ghosts(
        ghost_links, smoothed, lambda fn: _shuttle_pose_at(sh_traj, fn / fps * scale + off),
        use_smoothed=_use_smooth,
        ego_length_m=float(getattr(_prof, 'ego_length_m', None) or 4.75),
        ego_width_m=float(getattr(_prof, 'ego_width_m', None) or 2.11),
        # ⚑ ghost_hermite : la courbe suit les vitesses LISSÉES aux deux bords du trou
        velocities=smoothed_vel, frame_dt=scale / fps,
        use_hermite=_feat.get('ghost_hermite', False))
    if ghost_links:
        logger.info("[fantômes] %s posés (%s), %s retirés dans l'emprise navette · saut au bord p50 %s p90 %s",
                    len(ghost_links) - ghosts_in_footprint,
                    'trajectoire lissée' if _use_smooth else 'positions brutes', ghosts_in_footprint,
                    _quantiles(ghost_jumps, (0.5,)).get('p50'), _quantiles(ghost_jumps, (0.9,)).get('p90'))

    # ── Classe STABLE par track (vote majoritaire pondéré confiance) ────────────────
    # YOLO fait flapper la classe (car↔truck) d'une frame à l'autre sur le même
    # véhicule → gabarit vue de dessus qui saute. La classe d'un TRACK est la majorité
    # pondérée sur toute sa durée, écrite sur chaque détection (`stable_class`) —
    # l'affichage la préfère à la classe brute de la frame.
    stable_cls = {gid: max(v, key=v.get) for gid, v in cls_votes.items() if v}
    # MARGE du vote (2026-09-12) — le verdict seul cachait sa propre fragilité.
    # Mesuré avant de l'écrire : 40,4 % des gids changent de classe brute (45 701 bascules),
    # et le vote les tranche NETTEMENT dans 95 % des cas — mais les 5 % restants sont
    # départagés à quelques pourcents, sans que rien ne le dise. Un consommateur qui dessine
    # un gabarit « truck » ne peut pas savoir qu'il repose sur 51 contre 49.
    # ⭐ On DÉCLARE l'hésitation au lieu de changer la règle : l'alternative testée (pondérer
    # par l'aire de bbox) déplacerait 232 gids, mais rien ne dit qu'elle a raison faute de
    # vérité terrain — remplacer une pondération arbitraire par une autre n'est pas une
    # amélioration. Même idiome que la facette estimateur (§E) : une incertitude se déclare.
    stable_marge = {}
    for gid, v in cls_votes.items():
        if not v:
            continue
        o = sorted(v.values(), reverse=True)
        tot = sum(o)
        stable_marge[gid] = round((o[0] - (o[1] if len(o) > 1 else 0.0)) / tot, 3) if tot else 1.0
    _cls_fragiles = sum(1 for m in stable_marge.values() if m < 0.1)
    logger.info('[classe stable] %s gids · marge < 0,10 : %s · marge médiane %.3f',
                len(stable_cls), _cls_fragiles,
                sorted(stable_marge.values())[len(stable_marge) // 2] if stable_marge else 1.0)
    for f in dirty:
        for d in (f.detections or []):
            g = d.get('global_track_id')
            sc = stable_cls.get(g)
            if sc:
                d['stable_class'] = sc
                d['stable_class_margin'] = stable_marge.get(g, 1.0)
            w = smoothed.get((g, f.frame_number)) if g is not None else None
            if w:
                d['world_en'] = [round(w[0], 2), round(w[1], 2)]
                wv = smoothed_vel.get((g, f.frame_number))
                if wv:
                    d['world_vel'] = [round(wv[0], 2), round(wv[1], 2)]

    # ── Biais de DISTANCE par portée, mesuré AUTOMATIQUEMENT à chaque calcul (2026-10-05) ──────────
    # Sur les garés de CE calcul, pour chaque caméra : la projection sol et la hauteur de boîte, BRUTES,
    # jugées par « un garé ne bouge pas ». La courbe est rendue (et persistée par la tâche) pour être
    # APPLIQUÉE au calcul suivant sous ⚑ range_correction ; sous la bascule, le résiduel corrigé de
    # ce calcul est le contrôle automatique (rapports attendus ~1). Mesuré à la main le 2026-10-05 :
    # sol arrière 0,60 à 30-40 m, hauteur de boîte sans compression — `CAM_ANALYZER_CHANGELOG`.
    if _relief is not None:
        _relief_seen = _relief.report()   # ce que le PLACEMENT a déplacé, avant les mesures apprises
    range_bias = {}
    try:
        _meas_proj = {p: (_gproj.get(p) or ground_projector_for(session, p, _geo[p])) for p in _geo}
        range_bias = measure_range_bias(
            per_cam, stationary_gids, _geo, {p: gp for p, gp in _meas_proj.items() if gp is not None},
            lambda fn: _shuttle_pose_at(sh_traj, fn / fps * scale + off), applied=_rb_applied,
            shifts=_rb_shift, relief=_relief)
        for _p, _v in range_bias.items():
            # le tangage de la référence proche, retenu avec la courbe (⚑ range_curve_same_pitch le lit)
            _v['pitch_deg'] = _ref_pitch.get(_p) if _v.get('reference') == 'ground' else None
        logger.info('[tracking 360°] biais de distance par portée : %s', {
            p: {m: [b['ratio'] for b in v[m]] for m in v if isinstance(v.get(m), list)}
            for p, v in range_bias.items()})
    except Exception:
        logger.warning('measure_range_bias (contrôle qualité) échoué', exc_info=True)

    # ── Accord de DISTANCE entre caméras, mesuré AUTOMATIQUEMENT à chaque calcul (2026-10-05) ───────────
    # Le biais par portée ci-dessus prend sa référence dans la caméra elle-même : une erreur d'échelle de
    # TOUTE la caméra lui échappe. Ici, un objet vu par deux caméras (recouvrement ou relais bref) doit
    # être placé au même endroit par les deux ; l'échelle de chaque caméra est rendue relative à celle dont
    # la projection sol et la hauteur de boîte s'accordent le mieux. Constat de Fabien : des trajectoires
    # droites qui s'incurvent autour de la navette. Mesure seule : aucune position n'est changée.
    camera_agreement, _own_pitch = {}, None
    _rooted = [(o[0], o[1], _root(o[2])) + o[3:] for o in _pair_obs]
    if evidence is not None:
        evidence['pairs'] = _rooted
        evidence['continuity'] = [(o[0] / fps * scale + off, o[:3] + (_root(o[3]),) + o[4:]) for o in _continuity_obs]
        evidence['moving'], evidence['ray'] = [], []
    try:
        from wama_data.functions.geometry.placement_metrics import (
            agreeing_camera, camera_pair_agreement, relative_camera_scales)
        _pairs = camera_pair_agreement(_rooted)
        _anchor, _anchor_gap = agreeing_camera(   # une caméra réglée sur l'ancre ne le devient pas
            range_bias, exclude={p for p, v in _op_cfg.items()
                                 if offset_pitch_is_usable(v) is not None and p not in _marks})
        # ⚑ steady_reference_camera (2026-12-31) : le minimum ci-dessus se joue à moins que sa marge d'erreur, et
        # l'exclusion verrouille ensuite ce tirage.
        if _feat.get('steady_reference_camera', False):
            # aucune caméra jugeable (trop peu de garés) : pas de référence, donc rien n'est réglé par ce calcul
            _anchor, _anchor_gap, _own_pitch, camera_agreement['anchor_choice'] = steady_reference_camera(
                session, per_cam, stationary_gids, _geo,
                lambda fn: _shuttle_pose_at(sh_traj, fn / fps * scale + off), relief=_relief)
        camera_agreement.update(pairs=_pairs, anchor=_anchor, anchor_methods_gap=_anchor_gap,
                                scales=relative_camera_scales(_pairs, _anchor) if _anchor else {})
        logger.info('[tracking 360°] accord de distance entre caméras : %s ; échelles (ancre %s) : %s',
                    {k: (v['ratio'], v['objects']) for k, v in _pairs.items()}, _anchor,
                    camera_agreement['scales'])
    except Exception:
        logger.warning('camera_pair_agreement (contrôle qualité) échoué', exc_info=True)
    # Métrique #6 : un garé ne bouge pas, quelle que soit la caméra qui le voit — son écartement à la
    # trajectoire de la navette doit être le même. C'est la grandeur du renflement vu de dessus.
    try:
        from wama_data.functions.geometry.placement_metrics import static_offset_gaps
        _parked = set(stationary_gids)
        camera_agreement['parked_offsets'] = static_offset_gaps(
            [o[:7] for o in _rooted if o[2] in _parked], sh_traj[:, :3])
        logger.info('[tracking 360°] écartement des garés selon la caméra : %s',
                    {k: v['median_m'] for k, v in camera_agreement['parked_offsets']['gaps'].items()})
    except Exception:
        logger.warning('static_offset_gaps (contrôle qualité) échoué', exc_info=True)
    # Tangage qui ANNULERAIT l'écart de chaque caméra avec l'ancre : mesuré à chaque calcul, appliqué au
    # suivant sous ⚑ offset_pitch_calib — rien à régler à la main pour une nouvelle vue.
    offset_pitch = {}
    try:
        _anc = camera_agreement.get('anchor')
        if _anc:
            offset_pitch = offset_pitch_search(
                session, per_cam, stationary_gids, _geo, _anc,
                [o[:7] for o in _rooted if o[1] == _anc and o[2] in set(stationary_gids)], sh_traj[:, :3],
                lambda fn: _shuttle_pose_at(sh_traj, fn / fps * scale + off),
                lambda fn: fn / fps * scale + off, _pitch_used, center_place=_center_place,
                relief=_relief, anchor_pitch=_own_pitch)
            from .homography_estimator import reference_rule
            offset_pitch = tuned_under(offset_pitch, reference_rule(_feat))
            logger.info('[tracking 360°] tangage par l\'écartement des garés (ancre %s) : %s', _anc, offset_pitch)
    except Exception:
        logger.warning('offset_pitch_search (contrôle qualité) échoué', exc_info=True)

    # Métrique #3 (2026-10-01) : ce que le suivi DUPLIQUE ou PERD, après recollement (gids racines).
    continuity = None
    try:
        from wama_data.functions.geometry.placement_metrics import tracking_continuity
        continuity = tracking_continuity(_continuity_obs, root=_root)
        continuity['stitch'] = dict(_stitch_diag)
        continuity['duplicate_merges'] = len(_dup_merges)   # ⚑ duplicate_chain_merge
        continuity['chain_switch'] = dict(_chain_switch)
        continuity['links'] = _visual_links.report() if _visual_links is not None else None   # ⚑ visual_track_links
        logger.info('[tracking 360°] continuité : %s', continuity)
    except Exception:
        logger.warning('tracking_continuity (contrôle qualité) échoué', exc_info=True)
    stale_reset = stale_fields_report(_reset)
    logger.info('[tracking 360°] état du calcul précédent : %s', stale_reset)

    # ── Contrôle qualité : cohérence caméra ↔ position monde (brique WAMA Data #2) ──
    # Sur les positions FRAÎCHES (mobiles lissés) : un objet placé derrière sa propre caméra est
    # impossible, et l'écart entre la profondeur affichée (étiquette) et celle de la position
    # dessinée se lit ici au lieu d'être découvert à l'écran.
    camera_check = None
    try:
        from wama_data.functions.geometry.placement_metrics import camera_consistency
        _obs = []
        for pos, (_iw, _ih, frames) in per_cam.items():
            _g = _geo[pos]
            _mx, _my = _g['mount']
            for fn, f in frames.items():
                ws = [d for d in (f.detections or []) if d.get('world_en') and not d.get('predicted')]
                if not ws:
                    continue
                se, sn, sh = _shuttle_pose_at(sh_traj, fn / fps * scale + off)
                for d in ws:
                    x, y = world_to_vehicle(d['world_en'][0], d['world_en'][1], se, sn, sh)
                    dm = d.get('distance_m')
                    _obs.append((pos, x, y, _g['yaw'], _mx, _my,
                                 dm * _g['dist_scale'] if isinstance(dm, (int, float)) else None))
        camera_check = camera_consistency(_obs)
        logger.info('[tracking 360°] cohérence caméra ↔ position : %s', camera_check)
    except Exception:
        logger.warning('camera_consistency (contrôle qualité) échoué', exc_info=True)

    # Métrique #7 (2026-12-18, l'objectif de Fabien mis en chiffre) : les véhicules qui ROULENT restent-ils
    # sur la chaussée vus de dessus ? Positions AFFICHÉES (`world_en`) des mobiles d'une famille de
    # véhicules, confrontées à l'emprise IGN, par tranche de distance à leur caméra. Mesure seule.
    off_road = None
    try:
        from wama_data.functions.geometry.placement_metrics import off_road_by_range
        _fp, _fe = _footprint, _edge
        if _fp is None:
            from .lane_map_recalage import road_footprint
            _fp = road_footprint(session, gt, to_local)
            _fe = _fp.boundary if _fp is not None and not _fp.is_empty else None
        if _fe is not None:
            # « Qui roule » se MESURE (`track_rolls`) : ne pas être qualifié garé ne suffit pas — un garé
            # non reconnu (fragment, dérive de placement) est légitimement hors chaussée. Corrigé le
            # 2026-12-19 ; les latérales restent les plus mauvaises après correction (droite 15-25 m :
            # 30,9 → 36,0 %), ce n'étaient donc pas seulement des garés (`CHAINE §[E]` 3bis).
            _still = set(stationary_gids)
            _veh = {g for g, v in cls_votes.items() if g not in _still and dominant_family(v) in PARKABLE_FAMILIES
                    and track_rolls(track_hist.get(g, ()))}
            _by_cam, _by_src = {}, {}
            for pos, (_iw, _ih, frames) in per_cam.items():
                _mx, _my = _geo[pos]['mount']
                for fn, f in frames.items():
                    ws = [d for d in (f.detections or []) if d.get('world_en') and not d.get('predicted')
                          and d.get('global_track_id') in _veh]
                    if not ws:
                        continue
                    se, sn, sh = _shuttle_pose_at(sh_traj, fn / fps * scale + off)
                    for d in ws:
                        e, n = d['world_en'][0], d['world_en'][1]
                        x, y = world_to_vehicle(e, n, se, sn, sh)
                        _ob = (math.hypot(x - _mx, y - _my), road_side_m(e, n, _fp, _fe))
                        _by_cam.setdefault(pos, []).append(_ob)
                        if evidence is not None:
                            evidence['moving'].append((fn / fps * scale + off, pos) + _ob)
                        _by_src.setdefault(f"{pos}:{d.get('placement_source')}", []).append(_ob)
            off_road = {'moving_tracks': len(_veh),
                        'all': off_road_by_range([o for v in _by_cam.values() for o in v],
                                                 margin_m=OFF_ROAD_MARGIN_M),
                        'by_camera': {c: off_road_by_range(v, margin_m=OFF_ROAD_MARGIN_M)
                                      for c, v in _by_cam.items()},
                        # par caméra ET méthode de placement : quelle méthode fait sortir les mobiles
                        'by_source': {k: off_road_by_range(v, margin_m=OFF_ROAD_MARGIN_M)
                                      for k, v in sorted(_by_src.items())}}
            logger.info('[tracking 360°] mobiles hors chaussée par portée : %s', off_road['all'])
            # Métrique #9 (2026-12-20) : la même population, placée par CHAQUE caméra (mesures brutes de
            # l'accord entre caméras, avant lissage), jugée LE LONG DU RAYON de sa caméra : dans quelle plage
            # de chaussée ce rayon devrait-il la mettre ? Le sens de l'erreur de PORTÉE, au loin où aucun
            # marquage ne se voit. Une position par objet, caméra et demi-seconde (coût : ~0,3 ms le rayon).
            from wama_data.functions.geometry.placement_metrics import (ray_road_gap, ray_road_gap_by_range,
                                                                         ray_road_intervals)
            _ray_cam, _ray_src, _ray_last = {}, {}, {}
            for _t, pos, g, e, n, ce, cn, _src in _rooted:
                if g not in _veh or _t < _ray_last.get((pos, g), -1e9) + RAY_ROAD_STEP_S:
                    continue
                _ray_last[(pos, g)] = _t
                _r = math.hypot(e - ce, n - cn)
                _ob = (_r, ray_road_gap(_r, ray_road_intervals((ce, cn), (e, n), _fp)))
                _ray_cam.setdefault(pos, []).append(_ob)
                if evidence is not None:
                    evidence['ray'].append((_t, pos) + _ob)
                _ray_src.setdefault(f'{pos}:{_src}', []).append(_ob)
            off_road['ray_by_camera'] = {c: ray_road_gap_by_range(v, margin_m=OFF_ROAD_MARGIN_M)
                                         for c, v in _ray_cam.items()}
            off_road['ray_by_source'] = {k: ray_road_gap_by_range(v, margin_m=OFF_ROAD_MARGIN_M)
                                         for k, v in sorted(_ray_src.items())}
            logger.info('[tracking 360°] écart à la chaussée le long du rayon : %s', off_road['ray_by_camera'])
    except Exception:
        logger.warning('off_road_by_range (contrôle qualité) échoué', exc_info=True)

    # Par lots, et ATOMIQUE : un `save()` par frame (~300 000) prenait ~3 min, et un worker
    # arrêté au milieu laissait la base mi-ancienne mi-nouvelle (2026-09-29, arrêt de 21:18).
    if persist:
        DF.objects.bulk_update(list(dirty), ['detections'], batch_size=500)

    # ── Métrique A/B objective : cohérence de placement des stationnés ────────────
    # Un objet réellement immobile doit se réduire à UN point monde ; la dispersion
    # RMS de ses positions autour de leur barycentre est un proxy sans-vérité-terrain
    # de la qualité du placement (0 = idéal, plus bas = meilleur). Brique commune WAMA
    # Data réutilisable. Comparer ce chiffre entre deux configs (⚑ auto_ground_calib
    # ON vs OFF) = A/B objectif au lieu d'une inspection « à l'œil » (cf. feedback).
    # Les stationnés sont exclus du lissage (plus haut) : leurs positions par
    # observation ne vivent que dans `track_hist`, filtré ici par `_stat_set`.
    placement_spread = None
    try:
        from wama_data.functions.geometry.placement_metrics import track_position_spread
        # Sur la RÉFÉRENCE de calibration, pas sur les garés : cette métrique tranche la source
        # de calibration, et doit mesurer la même population qu'elle (cf. `calibration_reference`).
        _pos_by_stat = {gid: [(h[2], h[3]) for h in track_hist.get(gid, [])]
                        for gid in calibration_reference}
        placement_spread = track_position_spread(_pos_by_stat, min_obs=3)
    except Exception:
        logger.warning('placement_spread (métrique de cohérence) échouée', exc_info=True)

    return {'tracks': next_id - 1, 'stationary_gids': stationary_gids,
            'stationary_anchors': stationary_anchors,
            # garés comptés deux fois (ancres < 2 m) et bilan de ⚑ parked_long_exposure
            'parked_twins': parked_twins,
            'parked_twin_kinds': parked_twin_kinds,   # les mêmes paires par nature ; 'suspects' = la mesure
            'parked_twin_merge': _ptm,                # bilan de ⚑ parked_twin_merge
            'parked_row_kinds': parked_row_kinds,     # cap par rangée : bataille / créneau / indécis (⚑ heading_row_spacing)
            'parked_long_exposure': _lexp,
            'trajectory_twins': _twins,      # bilan de ⚑ trajectory_twin_merge (portes, fusions)
            'calibration_reference_gids': calibration_reference,
            'placement_spread': placement_spread,
            'placement_sources': dict(_src_counts),
            # détections dont la distance par la hauteur de boîte a pris le facteur de SON objet
            # (⚑ object_dimensions) — None bascule coupée, 0 si la passe n'a rien rangé
            'object_scales_applied': _obj.applied if _obj is not None else None,
            # détections placées au loin par la hauteur de boîte (⚑ far_object_height), None bascule coupée
            'far_height_used': _far_used if _far_h else None,
            # points au sol déplacés par le terrain (⚑ ground_relief), None bascule coupée ou grille absente
            'relief': _relief_seen,
            # grandes boîtes faibles SANS piste, par caméra — ce que la bascule d'affichage des grandes
            # boîtes faibles masque à la page (mesure seule : le tracking ne les associe pas)
            'untracked_weak_large': dict(_weak_large_untracked),
            # courbes de biais de distance de CE calcul (⚑ range_correction les applique au suivant)
            'range_bias': range_bias,
            # ⚑ range_curve_same_pitch : courbes sol ramenées au tangage d'apprentissage, et celles en attente
            # (tangage d'apprentissage ou hauteur inconnus)
            'range_curves_shifted': _rb_shift,
            'range_curves_held': _rb_held,
            # accord de distance entre caméras (métrique #5) — mesure seule
            'camera_agreement': camera_agreement,
            # tangage par caméra qui annule l'écart d'écartement des garés (⚑ offset_pitch_calib l'applique au suivant)
            'offset_pitch': offset_pitch,
            # tangage par la longueur des bandes servi à CE calcul (⚑ marking_pitch ; {} bascule éteinte) — aux
            # seules caméras qui ont une projection sol dans ce calcul (revérification du 2026-12-26 : sans
            # ⚑ auto_ground_calib ni ⚑ depth_estimation, il était dit « servi » sans l'être)
            'marking_pitch_applied': {p: v for p, v in _marks.items() if p in _gproj},
            'stationary_rejects': _rejets,
            'stationary_gate_by_gid': _gate_by_gid,
            'stationary_motion_by_gid': _motion_by_gid,
            'stationary_motion_stats': _motion_stats,
            'stationary_rule': _stationary_rule,
            'stationary_candidates': _stat_candidats,
            'stable_class_fragiles': _cls_fragiles,
            'stable_class_margin_median': (sorted(stable_marge.values())[len(stable_marge) // 2]
                                           if stable_marge else None),
            'mixed_family_gids': _mixed_family_gids(cls_votes),
            'same_camera_shared_gids': _same_camera_shared,
            'stitch_refused_by_family': _stitch_refused,
            'ghosts': len(ghost_links) - ghosts_in_footprint,
            'ghosts_in_footprint_removed': ghosts_in_footprint,
            'ghost_boundary_jump_m': _quantiles(ghost_jumps, (0.5, 0.9, 0.99)),
            'stale_fields_reset': stale_reset,
            'camera_consistency': camera_check,
            # véhicules en mouvement placés hors de la chaussée, par portée (métrique #7) — mesure seule
            'off_road': off_road,
            'continuity': continuity}
