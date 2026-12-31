"""
Adaptateur cam_analyzer ↔ Prédiction.

Reconstruit les trajectoires MONDE (repère métrique local) de la navette et des objets
suivis, puis calcule TTC/PET navette↔objet via le cœur Prédiction
(wama_data.functions.geometry + wama_data.functions.kinematics).

Pourquoi le repère monde : Prédiction extrapole les trajectoires ; comme la navette bouge,
un objet à position ego constante avance en réalité → il faut le monde pour un TTC juste.

Position ego de l'objet = reconstruction PINHOLE (distance_m + cap du bbox), plus fiable
que l'homographie (comprimée/biaisée). Puis ego → monde via GPS (position + cap navette).

🔴 **CE CHOIX EST UNE DÉCISION, PAS UN OUBLI** (rappelé par Fabien le 2026-09-12) : la
projection sol avait été RETIRÉE du TTC parce que le résultat était très mauvais avec
l'homographie — et la calibration sol de cette chaîne est justement dérivée de l'homographie
(`ground_calib[pos]['source'] = 'homographie'`). Elle ne sera recâblée qu'une fois
l'homographie améliorée. Le raccordement EXISTE désormais (⚑ `prediction_ground`, défaut
**OFF**) pour que ce jour-là il ne reste qu'à basculer, et pour qu'on puisse le MESURER
avant : mesuré le 2026-09-12, ON ferait passer 51 % des placements du TTC par le sol et
récupérerait 61 068 détections que le pinhole refuse (bbox coupées au bord).
⚠ Il a sa PROPRE bascule, distincte de ⚑ `auto_ground_calib` qui vaut pour le TRACKER : deux
placements, une différence VOULUE. J'avais d'abord câblé la prédiction sur la bascule du
tracker en croyant réparer une incohérence — *une frontière voulue se lit comme une réponse,
jamais comme un trou à combler*, et celle-ci était écrite trois lignes plus haut.
"""
import logging
import math

import numpy as np

from wama_data.functions.geometry import point_traj_to_shape

logger = logging.getLogger(__name__)
from wama_data.functions.kinematics import (extrapolate_speed_accel,
                                                   extrapolate_kalman, collision_detection)

# Dimensions (longueur, largeur) en m par classe pour les empreintes.
CLASS_DIMS = {
    'car': (4.5, 1.8), 'truck': (8.0, 2.5), 'bus': (10.0, 2.8),
    'person': (0.6, 0.6), 'bicycle': (1.8, 0.6), 'motorcycle': (2.0, 0.8),
}
SHUTTLE_DIMS = (5.5, 2.1)   # navette

# Orientation de montage de chaque caméra (deg, sens horaire depuis l'avant véhicule).
# Latérales : fixées aux épaules AVANT, orientées ~±75° de l'axe (70-80° d'après
# l'installation ENA — recouvrement avant↔latérales, aucun avec l'arrière). Ajustable
# par session via le bouton Yaw (session.config['camera_yaw']).
CAMERA_YAW = {'front': 0.0, 'right': 75.0, 'rear': 180.0, 'left': -75.0}


def configured_yaw_map(session):
    """Yaw de montage SAISI par caméra : défauts CAMERA_YAW surchargés par la calibration de
    session (`session.config['camera_yaw'] = {position: deg}`) — sur le terrain les
    caméras ne sont pas toutes montées exactement à 0/±90/180°, et une erreur de yaw
    décale latéralement tous les objets de la vue (sin(Δyaw)·distance) → hand-off
    inter-caméras impossible. Éditable depuis la vue de dessus (bouton Yaw). C'est aussi
    l'a priori de la mesure (`camera_intrinsics.measure_mount_yaw`)."""
    yaw = dict(CAMERA_YAW)
    try:
        for k, v in ((getattr(session, 'config', None) or {}).get('camera_yaw') or {}).items():
            if k in yaw:
                yaw[k] = float(v)
    except (TypeError, ValueError):
        pass
    return yaw


def camera_yaw_map(session):
    """Yaw de montage EFFECTIF : le saisi (`configured_yaw_map`), remplacé sous
    ⚑ measured_camera_yaw par le yaw MESURÉ des latérales (passe « Champ des caméras »,
    mouvement connu) quand la mesure est jugée applicable — c'est une mesure sur les images
    de CETTE session, elle l'emporte sur la saisie (même règle que ⚑ measured_camera_fov)."""
    yaw = configured_yaw_map(session)
    from .features import effective as _features_effective
    if _features_effective(session).get('measured_camera_yaw', False):
        from .camera_intrinsics import measured_yaw
        for pos in yaw:
            m = measured_yaw(session, pos)
            if m is not None:
                yaw[pos] = m
    return yaw


def square_pixel_fov(width, height, fov_h=None, fov_v=None):
    """Couple (champ H, champ V) d'un sténopé à pixels CARRÉS : une seule focale, donc l'un des
    champs fixe l'autre par les proportions de l'image. Rend None si aucun champ ni taille.

    Pourquoi : la fiche de la vari-focale latérale (F1015) donne 97° H ↔ 53° V au réglage large —
    des angles de bord à bord d'un objectif à DISTORSION, sur le capteur entier. Sur la vidéo
    384×244, ce couple donnait deux focales différentes (fx pour 97°, fy pour 53°) : mesuré le
    2026-10-02, 53° V tient (distances), et le sténopé qui va avec fait ~76° H, pas 97°."""
    if not width or not height:
        return None
    ratio = float(height) / float(width)
    if fov_v is not None:
        v = float(fov_v)
        h = math.degrees(2 * math.atan(math.tan(math.radians(v) / 2) / ratio))
    elif fov_h is not None:
        h = float(fov_h)
        v = math.degrees(2 * math.atan(math.tan(math.radians(h) / 2) * ratio))
    else:
        return None
    return round(h, 2), round(v, 2)


# ── Géométrie RÉELLE du rig ENA (schéma claude/ENA_Installation + specs AXIS) ────────
# Avant/arrière : AXIS F4005-E dome, FOV 110°H / ~61°V, aux extrémités de la navette.
# Latérales : AXIS F1015 vari-focale réglées ~55°H → ~31°V (table constructeur
# 97°-52°H ↔ 53°-30°V), fixées aux épaules avant, orientées ~±75° de l'axe.
CAMERA_FOV_H = {'front': 110.0, 'right': 55.0, 'rear': 110.0, 'left': 55.0}
CAMERA_FOV_V = {'front': 61.0, 'right': 31.0, 'rear': 61.0, 'left': 31.0}
# FOV V utilisés HISTORIQUEMENT à l'annotation (anciens DEFAULT_FOV_V_DEG) : sessions
# analysées avant le correctif n'ont pas config['fov_v_used'] → on suppose ces valeurs
# pour le facteur de correction des distances stockées (latérales : 90° supposé vs 31°
# réel = distances 3,6× trop courtes).
LEGACY_FOV_V = {'front': 60.0, 'right': 90.0, 'rear': 60.0, 'left': 90.0}
# Montage (droite_m, avant_m) dans le repère véhicule, origine = CENTRE ARRIÈRE.
# Le point GPS (= l'antenne, coin arrière droit du rig ENA) est ramené à cette origine
# par le levier GPS_ANTENNA dans shuttle_trajectory(). Navya ≈ 4,75 m × 2,11 m.
CAMERA_MOUNT = {'front': (0.0, 4.5), 'right': (1.0, 3.4),
                'rear': (0.0, 0.0), 'left': (-1.0, 3.4)}
# Hauteur du centre optique AU-DESSUS DE LA ROUTE (m). ⚠ ESTIMÉE, pas mesurée : 2,4 m est le
# défaut du schéma pré-projet (le même que `marking_world` et la recherche 2a, bornée à
# 2,3-2,5 m) ; un ancien ajustement libre avait rendu 1,5-1,6 m. Surchargeable par session
# (`config['camera_height'] = {pos: m}`) — une mesure au ruban sur la navette la remplacerait.
# Sert d'ancre d'échelle à la profondeur monoculaire (2026-09-28) : son erreur relative se
# reporte, identique, sur toutes les distances issues de la profondeur.
CAMERA_HEIGHT_M = {'front': 2.4, 'right': 2.4, 'rear': 2.4, 'left': 2.4}


def camera_geometry(session):
    """Géométrie effective par caméra : {position: {yaw, fov_h, dist_scale, mount}}.
    Défauts du rig ENA surchargés par la calibration de session (`session.config` :
    `camera_yaw`, `camera_mount`, `fov_v_used` — ce dernier écrit par l'analyse pour
    que `dist_scale` devienne 1.0 quand les distances sont annotées avec le bon FOV)."""
    cfg = (getattr(session, 'config', None) or {})
    yaw = camera_yaw_map(session)
    fov_used = cfg.get('fov_v_used') or {}
    mounts = cfg.get('camera_mount') or {}
    # FOV RÉELS surchargables par session (`config['camera_fov'] = {pos: {'h':deg,'v':deg}}`)
    # — les F1015 latérales sont VARI-FOCALES (97-52°H) : le réglage terrain est incertain
    # (55° supposé, probablement resté au large 97°). Changer le FOV réel ajuste dist_scale
    # (tan(used/2)/tan(réel/2)) → les distances affichées/traquées se recalent SANS
    # ré-annotation. Éditable depuis le bouton Yaw de la vue de dessus.
    fov_over = cfg.get('camera_fov') or {}
    height_over = cfg.get('camera_height') or {}
    # Bascules de comparaison (⚑ Modes) : appliquées ICI et nulle part ailleurs —
    # camera_geometry est la source unique de la géométrie, donc couper une bascule
    # neutralise le levier partout (tracking, prédiction… le JS a son miroir camGeo).
    from .features import effective as _features_effective
    feat = _features_effective(session)
    geo = {}
    for pos in CAMERA_YAW:
        try:
            used = float(fov_used.get(pos, LEGACY_FOV_V[pos]))
        except (TypeError, ValueError):
            used = LEGACY_FOV_V[pos]
        ov = fov_over.get(pos) or {}
        try:
            real_h = float(ov.get('h', CAMERA_FOV_H[pos]))
            real_v = float(ov.get('v', CAMERA_FOV_V[pos]))
        except (TypeError, ValueError):
            real_h, real_v = CAMERA_FOV_H[pos], CAMERA_FOV_V[pos]
        # ⚑ measured_camera_fov : le champ MESURÉ par la passe `camera_intrinsics` (rotation
        # visuelle contre cap GPS) l'emporte sur la fiche technique ET sur la saisie manuelle —
        # c'est une mesure sur les images de CETTE session. Mesuré le 2026-09-30 : caméra avant
        # ~75° au lieu des 110° de la fiche AXIS.
        if feat.get('measured_camera_fov', False):
            from .camera_intrinsics import measured_fov
            mf = measured_fov(session, pos)
            if mf:
                real_h, real_v = mf
        # ⚑ measured_lens_distortion (2026-10-06) : la distorsion MESURÉE par les lignes droites des
        # images (passe `camera_intrinsics`, minimum net) l'emporte sur la saisie — pour les QUATRE
        # caméras ; sans mesure nette, la saisie (sous ⚑ lens_distortion) reste en vigueur.
        k1 = (float((cfg.get('camera_distortion') or {}).get(pos) or 0.0)
              if feat.get('lens_distortion', False) else 0.0)
        if feat.get('measured_lens_distortion', False):
            from .camera_intrinsics import measured_distortion
            mk = measured_distortion(session, pos)
            if mk is not None:
                k1 = mk
        m = mounts.get(pos) or CAMERA_MOUNT[pos]
        try:
            height = float(height_over.get(pos, CAMERA_HEIGHT_M[pos]))
        except (TypeError, ValueError):
            height = CAMERA_HEIGHT_M[pos]
        geo[pos] = {
            'yaw': yaw[pos],
            'fov_h': real_h,
            # FOV V réel : calculé ici depuis toujours (dist_scale), exposé depuis le 2026-09-28
            # pour la déprojection de profondeur — la focale verticale diffère de l'horizontale.
            'fov_v': real_v,
            'height_m': height,
            'dist_scale': (math.tan(math.radians(used) / 2) / math.tan(math.radians(real_v) / 2)
                           if feat.get('fov_dist_correction', True) else 1.0),
            'mount': (float(m[0]), float(m[1])) if feat.get('mount_lever_arm', True) else (0.0, 0.0),
            # ⚑ lens_distortion (2026-10-03) : distorsion radiale (modèle INVERSE, k > 0 = barillet)
            # de la caméra, saisie par session (`config['camera_distortion']`) — appliquée à la
            # projection sol, à la calibration et au placement pinhole. Nulle sans la bascule ;
            # MESURÉE sous ⚑ measured_lens_distortion (ci-dessus).
            'k1': k1,
        }
    return geo


def cam_to_vehicle(lateral, longitudinal, yaw_deg, mount=(0.0, 0.0)):
    """Position repère caméra → repère VÉHICULE commun (via l'orientation de la caméra).
    `mount` = position de MONTAGE de la caméra dans le repère véhicule (droite, avant)
    en m, origine = CENTRE ARRIÈRE (le point GPS y est ramené via GPS_ANTENNA). La
    caméra avant est à l'extrémité AVANT (~4,5 m devant l'arrière) : sans ce bras de
    levier, tous les objets avant étaient dessinés ~4,5 m trop près. Audit 2026-07-16."""
    t = math.radians(yaw_deg)
    s, c = math.sin(t), math.cos(t)
    return (longitudinal * s + lateral * c + mount[0],
            longitudinal * c - lateral * s + mount[1])


def make_local_frame(gps_track):
    """Origine = 1er point GPS. Retourne to_local(lat, lon) -> (east, north) en mètres."""
    lat0, lon0 = gps_track[0]['lat'], gps_track[0]['lon']
    m_lat = 111320.0
    m_lon = 111320.0 * math.cos(math.radians(lat0))

    def to_local(lat, lon):
        return ((lon - lon0) * m_lon, (lat - lat0) * m_lat)
    return to_local


# Position de l'ANTENNE GPS dans le repère véhicule (latéral droite, longitudinal avant),
# origine = centre arrière. Rig ENA : antenne dans le COIN ARRIÈRE DROIT (schéma
# d'installation, confirmé utilisateur 2026-07-20) → tout le repère véhicule était calé
# ~1 m à droite de la réalité (le point GPS était traité comme le centre arrière) —
# composante du « décalage latéral systématique vers la droite » signalé à l'origine.
GPS_ANTENNA = (1.0, 0.0)


def antenna_offset(session=None):
    """Levier d'antenne effectif (latéral, longitudinal) — déclaré par session
    (config['gps_antenna']), défaut rig ENA, désactivable (⚑ antenna_lever)."""
    ant = list(GPS_ANTENNA)
    if session is not None:
        try:
            cfg = session.config or {}
            ov = cfg.get('gps_antenna')
            if isinstance(ov, (list, tuple)) and len(ov) >= 2:
                ant = [float(ov[0]), float(ov[1])]
            from .features import effective
            if not effective(session).get('antenna_lever', True):
                return (0.0, 0.0)
        except Exception:
            pass
    return (ant[0], ant[1])


def shuttle_trajectory(gps_track, to_local, antenna=None):
    """GPS → [t, east, north, heading_deg] (points avec cap valide, triés).
    `antenna` (latéral, longitudinal) : position de l'antenne dans le repère véhicule —
    le point GPS est ramené au CENTRE ARRIÈRE (origine des montages caméra) en
    retranchant le levier tourné par le cap."""
    ax, ay = antenna if antenna else (0.0, 0.0)
    rows = []
    for p in gps_track:
        h = p.get('heading')
        if h is None:
            continue
        e, n = to_local(p['lat'], p['lon'])
        if ax or ay:
            hr = math.radians(h)
            e -= ay * math.sin(hr) + ax * math.cos(hr)
            n -= ay * math.cos(hr) - ax * math.sin(hr)
        rows.append((p['ts'], e, n, h))
    rows.sort(key=lambda r: r[0])
    return np.array(rows) if rows else np.zeros((0, 4))


def undistorted_x(u, v, iw, ih, focal_px, k1):
    """Abscisse pixel REDRESSÉE (distorsion radiale, modèle INVERSE de
    `ground_projection.undistort_radial_inverse`, pixels carrés) — identité si `k1` est nul.
    ⚑ lens_distortion (2026-10-03)."""
    if not k1:
        return u
    from .ground_projection import undistort_radial_inverse
    return undistort_radial_inverse(u, v, float(k1), focal_px, focal_px, iw / 2.0, ih / 2.0)[0]


def pinhole_ego(det, iw, ih, fov_v_deg=60.0, fov_h_deg=None, dist_scale=1.0, k1=0.0):
    """Détection → position ego (latéral droite, longitudinal avant) en m, ou None.
    Reconstruction pinhole (comme l'affichage) : robuste au biais de l'homographie.
    `fov_h_deg` : FOV HORIZONTAL réel de la caméra → focale latérale correcte (l'ancien
    calcul appliquait la focale verticale 60° à toutes les caméras : latéral compressé
    ~1,6× sur la caméra avant 110°). `dist_scale` : correction des distances stockées
    annotées avec un mauvais FOV V (latérales : 90° supposé vs 31° réel = ×3,6).
    Audit 2026-07-16 (specs rig ENA)."""
    dm = det.get('distance_m')
    bb = det.get('bbox')
    if dm is None or not (isinstance(bb, (list, tuple)) and len(bb) >= 4):
        return None
    # Coupé au bord latéral → étendue apparente et centre faux, donc cap non fiable.
    # ⚠ La notion vit désormais dans `geometry.frame_edges` (brique pure) : elle était
    # redérivée ici, dans `homography_estimator` (marge 6) et implicitement dans le tracker.
    # La MARGE reste celle de cet appelant (8 px) — l'unifier changerait le comportement de
    # l'estimateur d'homographie, ce qui est une décision à mesurer (`CHAINE §H ③`).
    from wama_data.functions.geometry.frame_edges import touches_side_edge
    if touches_side_edge(bb, iw, ih, margin_px=8.0):
        return None
    dm = dm * dist_scale
    if fov_h_deg:
        focal = iw / (2.0 * math.tan(math.radians(fov_h_deg) / 2.0))
    else:
        focal = ih / (2.0 * math.tan(math.radians(fov_v_deg) / 2.0))
    bcx = undistorted_x((bb[0] + bb[2]) / 2.0, bb[3], iw, ih, focal, k1)
    lateral = dm * (bcx - iw / 2.0) / focal
    return lateral, dm       # [latéral, longitudinal]


def ground_projector_for(session, position, geo, pitch_deg=None):
    """GroundProjector à partir du pitch/hauteur ESTIMÉS et persistés
    (`config['ground_calib'][pos]`, cf. homography_estimator.store_ground_calib).
    Retourne None si pas de calib pour cette caméra → l'appelant retombe sur le pinhole.
    Étape 2a du plan de calibration sol : l'ANGLE, derrière ⚑ auto_ground_calib.
    `pitch_deg` : tangage imposé à la place du tangage persisté (hauteur inchangée) — la recherche
    d'inclinaison par l'écartement des garés (`multicam_tracker.offset_pitch_search`) et son application
    (⚑ offset_pitch_calib)."""
    cal = ((session.config or {}).get('ground_calib') or {}).get(position)
    if not cal:
        return None
    cam = session.cameras.filter(position=position).first()
    if not cam or not cam.width or not cam.height:
        return None
    try:
        from .ground_projection import GroundProjector
        from .calibration import intrinsics_from_fov
        # champ VERTICAL effectif (`camera_geometry`, source unique) — cf. `estimate_camera`
        intr = intrinsics_from_fov(cam.width, cam.height, geo['fov_h'],
                                   geo.get('fov_v') or CAMERA_FOV_V.get(position, 61.0))
        _cal = dict(intr, height_m=cal['height_m'],
                    pitch_deg=cal['pitch_deg'] if pitch_deg is None else float(pitch_deg),
                    hfov_deg=geo['fov_h'], lens_type='rectilinear')
        if geo.get('k1'):
            _cal['radial_inverse'] = float(geo['k1'])                    # ⚑ lens_distortion
        gp = GroundProjector(_cal, (cam.width, cam.height))
        return gp if gp.available else None
    except Exception:
        return None


#: Portée utile (m, devant la caméra) d'un point lu au sol : au-delà, il n'est pas fiable.
GROUND_REACH_M = 40.0


def ground_ego(projector, bbox, max_forward_m=GROUND_REACH_M):
    """Position ego (latéral, longitudinal) par PROJECTION SOL du bas de bbox
    (point de contact) via le pitch estimé — alternative au pinhole (hauteur de bbox).
    Retourne None hors de portée utile → l'appelant garde le pinhole.
    ⚠ Boîte coupée en BAS : le point de contact sol est hors image, la projection ne mesure que
    le bord de l'image (mesuré le 2026-09-29, G4712 : 1,9-2,5 m au lieu de ~5 m vus par la
    caméra gauche) ; coupée sur un CÔTÉ : le centre latéral est faux. Refusée dans les deux cas
    (même règle que `pinhole_ego` pour les côtés) — l'appelant passe au chemin dégradé."""
    if projector is None or not bbox or len(bbox) < 4:
        return None
    size = getattr(projector, 'image_size', None)
    if size:
        from wama_data.functions.geometry.frame_edges import bbox_edges
        if bbox_edges(bbox, size[0], size[1], margin_px=4.0) & {'bottom', 'left', 'right'}:
            return None
    bcx = (bbox[0] + bbox[2]) / 2.0
    xy = projector.project(bcx, bbox[3])
    if not xy:
        return None
    lateral, longitudinal = xy[0], xy[1]
    if not (1.0 < longitudinal < max_forward_m):    # garde-fou : au-delà, projection sol non fiable
        return None
    return lateral, longitudinal


#: ⚑ far_object_height : distance sol (m) où la hauteur de boîte commence à prendre le relais, et
#: longueur du fondu (m) jusqu'au relais complet. 25 m mesuré le 2026-12-19 sur `4da52df3` (métrique #7) :
#: à 15 ou 20 m, la tranche 15-25 m se dégradait (11,2 → 12,1-12,4 %) et l'étalement des garés montait
#: de 1,01 à 1,10-1,21 m ; à 25 m, l'une et l'autre restent (11,5 %, 1,05 m) et le lointain garde son gain.
FAR_HEIGHT_FROM_M, FAR_HEIGHT_BLEND_M = 25.0, 6.0


def far_blend_weight(ego, *, start=FAR_HEIGHT_FROM_M, blend=FAR_HEIGHT_BLEND_M):
    """Poids (0 à 1) de la hauteur de boîte face à la projection sol pour une position caméra
    (latéral, longitudinal) : 0 en deçà de `start` m, 1 au-delà de `start + blend`, linéaire entre —
    jamais de saut de position à la frontière."""
    r = math.hypot(ego[0], ego[1])
    return min(1.0, max(0.0, (r - start) / blend))


def far_height_relay(ground, bbox, image_size, height_ego):
    """⚑ far_object_height : au loin, la position par la hauteur de boîte RELAIE la projection sol.
    `ground` = position par la projection sol (boîte non coupée en bas ni sur un côté, `ground_ego`),
    `height_ego` = fonction sans argument qui rend la position par la hauteur de boîte (calculée
    seulement si le relais joue). Rend `(position, relayée ?)`.

    Un RELAIS, pas une fusion : les deux positions viennent de la même boîte, et `wama_data.functions.
    fusion.estimates` refuse de fusionner deux estimations qui partagent leur donnée native (règle 1).
    C'est un choix de méthode selon la portée — la projection sol de près, la hauteur au loin —, fondu
    sur `FAR_HEIGHT_BLEND_M` pour qu'aucune position ne saute. Une boîte coupée en HAUT a une hauteur
    tronquée : elle garde la projection sol."""
    w = far_blend_weight(ground)
    if w <= 0:
        return ground, False
    if image_size and bbox and len(bbox) >= 4:
        from wama_data.functions.geometry.frame_edges import bbox_edges
        if 'top' in bbox_edges(bbox, image_size[0], image_size[1], margin_px=4.0):
            return ground, False
    alt = height_ego()
    if alt is None:
        return ground, False
    return (ground[0] + w * (alt[0] - ground[0]), ground[1] + w * (alt[1] - ground[1])), True


def ego_to_world(shuttle_e, shuttle_n, heading_deg, lateral, longitudinal):
    """Position ego (latéral, longitudinal) + pose navette → position monde (east, north)."""
    h = math.radians(heading_deg)
    east = shuttle_e + longitudinal * math.sin(h) + lateral * math.cos(h)
    north = shuttle_n + longitudinal * math.cos(h) - lateral * math.sin(h)
    return east, north


def _ensure_endpoint(hist, t0):
    """Ajoute un point interpolé à t0 en fin d'historique (grilles futures alignées)."""
    hist = np.asarray(hist, dtype=float)
    if abs(hist[-1, 0] - t0) < 1e-6:
        return hist
    a, b = hist[-2], hist[-1]
    f = (t0 - a[0]) / max(b[0] - a[0], 1e-9)
    pt = np.array([t0, a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2])])
    return np.vstack([hist, pt])


def gps_latency_s(session):
    """Latence du GPS sur la vidéo (s) appliquée à la synchro — 0 hors ⚑ gps_latency, ou si la
    mesure (passe « Cap visuel », `visual_yaw.measure_gps_latency`) manque ou n'est pas applicable."""
    try:
        from .features import enabled
        if not enabled(session, 'gps_latency'):
            return 0.0
    except Exception:
        return 0.0
    m = (((getattr(session, 'results_summary', None) or {}).get('visual_yaw') or {})
         .get('gps_latency') or {})
    if not m.get('applicable') or m.get('latency_s') is None:
        return 0.0
    return float(m['latency_s'])


def gps_time_mapping(session):
    """`(scale, offset)` de la synchro vidéo → GPS : t_gps = t_vidéo × scale + offset — accesseur
    UNIQUE (tracker, prédiction, calibrations, fenêtres, artefacts, affichage via la vue).

    `offset` = celui de la session (synchro du .rec ou réglage manuel) PLUS la latence du GPS sous
    ⚑ gps_latency : une position reçue en t décrit la navette en t − latence, donc l'image de
    l'instant t se place avec la position reçue en t + latence."""
    scale = float(getattr(session, 'gps_time_scale', None) or 1.0) or 1.0
    off = float(getattr(session, 'gps_time_offset', None) or 0.0)
    return scale, off + gps_latency_s(session)


def video_to_gps_time(session, t_video):
    """Temps VIDÉO (DetectionFrame.timestamp = frame / fps) → temps GPS, la base de temps de la
    trajectoire navette (`shuttle_trajectory`, `p['ts']`) : t_gps = t × scale + offset
    (`gps_time_mapping`).

    La calib sol 2a et les marquages monde interrogeaient la pose avec le temps VIDÉO jusqu'au
    2026-09-28 — avec scale 0,961 l'erreur vaut ~20 s à 8 min de vidéo et ~5 min en fin de session
    (même défaut que les fenêtres, corrigé le 2026-07-18, `41bef1a`)."""
    scale, off = gps_time_mapping(session)
    return float(t_video) * scale + off


def _shuttle_pose_at(shuttle_traj, ts):
    """Interpolation linéaire de la pose navette (east, north, heading) à ts."""
    t = shuttle_traj[:, 0]
    if ts <= t[0]:
        return shuttle_traj[0, 1], shuttle_traj[0, 2], shuttle_traj[0, 3]
    if ts >= t[-1]:
        return shuttle_traj[-1, 1], shuttle_traj[-1, 2], shuttle_traj[-1, 3]
    i = int(np.searchsorted(t, ts))
    a, b = shuttle_traj[i - 1], shuttle_traj[i]
    f = (ts - a[0]) / max(b[0] - a[0], 1e-9)
    # Cap : interpolation CIRCULAIRE (plus court arc). L'interpolation linéaire naïve
    # en degrés faisait passer le cap par ~180° au wrap 359°→1° (navette plein nord =
    # zone de wrap permanente) → tous les objets alentour balayaient un demi-tour
    # fantôme pendant l'intervalle GPS (~2,7 s), amplifié par le bras de levier
    # cap × distance. Audit vue de dessus 2026-07-16.
    dh = (b[3] - a[3] + 180.0) % 360.0 - 180.0
    return a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2]), (a[3] + f * dh) % 360.0


def build_object_world_trajectory(det_rows, shuttle_traj, iw, ih, fov_v_deg=60.0):
    """
    det_rows : liste de (ts, det) pour UN track_id, triés par ts.
    Retourne (T, 3) [t, east, north] de l'objet dans le repère monde, ou None si trop court.

    🔴 **SUPERSÉDÉE — ne pas la rebrancher.** Sans appelant depuis `e5eb55d4`, et ce n'est pas
    un oubli : ce commit RETIRE son appel et le remplace par la boucle inline de
    `annotate_prediction_indicators`, qui porte la géométrie **par caméra**
    (`cam_to_vehicle(..., CAMERA_YAW[c.position])`). La raison est dans sa SIGNATURE : elle
    prend UN seul `(iw, ih, fov_v_deg)` pour tout un track, alors qu'un track global traverse
    plusieurs caméras de yaw, FOV et montage différents.

    Six divergences accumulées depuis — les rebrancher réintroduirait chacune :
    pas de `fov_h_deg` (latéral compressé ×1,6 sur l'avant, audit 2026-07-16) · pas de
    `dist_scale` (×3,6 sur les latérales) · pas de `cam_to_vehicle` donc **ni yaw ni bras de
    levier de montage** (~4,5 m sur l'avant) · pas de projection sol (⚑ `auto_ground_calib`,
    câblée le 2026-09-12) · pas de déduplication des instants vus par deux caméras · pas de
    lissage causal (⚑ `prediction_causal_smoothing`).

    ⚠ **Le défaut à retenir n'est pas la fonction, c'est la façon dont elle est morte** : son
    remplacement a été fait dans un commit annoncé comme un simple RENOMMAGE (« renomme
    PROSPECT → prediction partout »). *Un changement de comportement glissé dans un commit de
    refactor ne laisse aucune trace là où on la cherche* — d'où ce bloc, écrit le 2026-09-12
    après l'avoir d'abord prise pour un oubli.

    Son sort (supprimer, ou la réécrire en prenant la géométrie par caméra pour factoriser la
    boucle inline) est une DÉCISION, pas un nettoyage : `REMOVAL_LEDGER.md`.
    """
    pts = []
    for ts, det in det_rows:
        ego = pinhole_ego(det, iw, ih, fov_v_deg)
        if ego is None:
            continue
        se, sn, sh = _shuttle_pose_at(shuttle_traj, ts)
        e, n = ego_to_world(se, sn, sh, ego[0], ego[1])
        pts.append((ts, e, n))
    if len(pts) < 3:
        return None
    return smooth_trajectory(np.array(pts), window=5)   # lissage anti-tremblement


def camera_disagreement(points):
    """Écart d'un objet vu par plusieurs caméras au MÊME instant : `{(caméra, caméra): distance (m)}`, la
    plus grande par paire de caméras DIFFÉRENTES — deux détections d'une même caméra ne disent rien du
    placement. `points` = `[(caméra, est, nord), …]`. Un objet vu d'une seule caméra rend `{}`."""
    out = {}
    for i, (ca, ea, na) in enumerate(points):
        for cb, eb, nb in points[i + 1:]:
            if ca != cb:
                key = tuple(sorted((ca, cb)))
                out[key] = max(out.get(key, 0.0), math.hypot(ea - eb, na - nb))
    return out


def prediction_ground_projectors(session, geo, feat):
    """Les projections sol du TTC/PET : aucune sans ⚑ `prediction_ground` (le pinhole place tout) ; sinon
    les MÊMES que le tracking 360° (`multicam_tracker.session_ground_projectors`, un seul chemin), avec le
    tangage qu'il mesure par l'écartement des garés quand ⚑ `prediction_offset_pitch` le demande et qu'il
    est plausible (2026-12-19). Rend `({caméra: projecteur}, {caméra: tangage appliqué})`."""
    if not feat.get('prediction_ground', False):
        return {}, {}
    from .multicam_tracker import session_ground_projectors   # import local : le tracker importe ce module
    projectors = session_ground_projectors(session, geo, bool(feat.get('prediction_offset_pitch', False)))
    return ({pos: gp for pos, (gp, _p) in projectors.items()},
            {pos: p for pos, (_gp, p) in projectors.items() if p is not None})


def annotate_prediction_indicators(session, method='speed_accel', max_range_m=45.0,
                                 fov_v_deg=60.0, frame_range=None):
    """
    Calcule TTC/PET par PRÉDICTION de trajectoire (navette↔objet) pour chaque détection
    suivie proche et les stocke (`prediction_ttc`/`prediction_pet`). Utilise les TRACKS GLOBAUX
    multi-caméra (`global_track_id`, à calculer avant via annotate_global_tracks) → une
    trajectoire CONTINUE par objet même en passant d'une caméra à l'autre = TTC/PET meilleurs.
    Repli sur `<caméra>:<track_id>` si les tracks globaux ne sont pas encore calculés.

    `method` : `speed_accel` (défaut — le PORTAGE du script MATLAB d'origine) ou `kalman`.
    ⚠ Jusqu'au 2026-09-11 aucun appelant ne le posait : la branche `kalman` était
    INATTEIGNABLE (`CHAINE §D.5 ④`). Le ⚑ `prediction_kalman` la rend sélectionnable — et
    `method` reste prioritaire s'il est passé explicitement (tests, appels ciblés).

    Retourne un DICT `{'annotated', 'ttc', 'pet', 'ttc_median', 'pet_median', 'method'}` —
    c'était un simple entier avant le 11/09. La règle « toute bascule comparable s'accompagne
    d'une métrique CHIFFRÉE » l'exige : sans ces compteurs, comparer OFF et ON se réduirait à
    regarder la carte. Consommateur unique : `tasks.compute_indicators_task`.
    """
    from collections import defaultdict
    from django.apps import apps
    DF = apps.get_model('cam_analyzer', 'DetectionFrame')
    from .ego_pose import effective_gps_track   # ⚑ shuttle_filter : filtrée si ON, sinon brute
    # Registre de bascules relu À CHAQUE appel, jamais mis en cache — même idiome que
    # `camera_geometry` et `antenna_offset` plus haut dans ce fichier.
    try:
        from .features import effective as _features_effective
        _feat = _features_effective(session)
    except Exception:
        _feat = {}
    # ⚑ `prediction_kalman` (un `method=` explicite reste prioritaire).
    if method == 'speed_accel' and _feat.get('prediction_kalman', False):
        method = 'kalman'
    # ⚑ `prediction_causal_smoothing` : fenêtre de lissage traînante au lieu de centrée
    # (§D.5 ③) — l'entrée de la prédiction cesse de regarder ±2 points dans le futur.
    _causal = bool(_feat.get('prediction_causal_smoothing', False))
    _vide = {'annotated': 0, 'ttc': 0, 'pet': 0, 'ttc_median': None, 'pet_median': None,
             'method': method, 'placement_sources': {}, 'causal_smoothing': _causal,
             'object_scales_applied': None, 'offset_pitch_applied': {},
             'camera_disagreement_m': None, 'camera_disagreement_n': 0, 'camera_disagreement_pairs': {}}
    gt = effective_gps_track(session)
    if len(gt) < 5:
        return dict(_vide)
    to_local = make_local_frame(gt)
    sh_traj = shuttle_trajectory(gt, to_local, antenna=antenna_offset(session))
    if len(sh_traj) < 5:
        return dict(_vide)
    cams = [c for c in session.cameras.all()
            if c.position in CAMERA_YAW and DF.objects.filter(camera=c).exists()]
    if not cams:
        return dict(_vide)
    _geo = camera_geometry(session)  # yaw/FOV/montage réels par caméra (rig + session)
    # PROJECTION SOL — même recette que `multicam_tracker` (l. 245-253 et 300-310), pas une
    # réécriture. Derrière ⚑ `prediction_ground`, **défaut OFF**.
    # 🔴 OFF PAR DÉCISION, pas par prudence : la projection sol avait été RETIRÉE du TTC parce
    # que le résultat était très mauvais avec l'homographie (Fabien, 2026-09-12) — et la
    # calib sol de cette chaîne en dérive (`ground_calib[pos]['source'] = 'homographie'`).
    # Elle se rebranchera quand l'homographie sera améliorée ; d'ici là le TTC reste au
    # pinhole, comme l'annonce le docstring du module.
    # ⚠ Bascule PROPRE à la prédiction, distincte de ⚑ `auto_ground_calib` qui vaut pour le
    # TRACKER : deux placements, une différence VOULUE. La 1ʳᵉ version de ce bloc les avait
    # confondus « pour ne pas dédoubler un interrupteur » — c'était lire une frontière voulue
    # comme une incohérence.
    # ⚠ Et on ne prendra JAMAIS `world_en` ici, même le jour où le sol reviendra : il est
    # lissé Kalman+RTS, donc informé du FUTUR — il détruirait l'écart prédit/réel que la
    # méthode cherche (`CHAINE §F`).
    _gproj, _op_applied = prediction_ground_projectors(session, _geo, _feat)
    _gc_src = {p: ((v or {}).get('source') or 'homographie')
               for p, v in (((session.config or {}).get('ground_calib')) or {}).items()
               if isinstance(v, dict)}
    _src_counts = defaultdict(int)   # G7 : un placement MIXTE se compte, il ne se suppose pas
    # ⚑ object_dimensions (2026-12-18) : le TTC place au PINHOLE — la distance par la hauteur de boîte
    # y prend le facteur de hauteur RÉELLE de son objet, comme au tracking 360° (`utils/object_dimensions`).
    from .object_dimensions import object_scales
    _obj = object_scales(session) if _feat.get('object_dimensions', False) else None
    # ⚑ far_object_height : le même relais qu'au tracking 360° (`far_height_relay`), pour que la vue de
    # dessus et le TTC placent un objet lointain de la même façon.
    _far_h = _feat.get('far_object_height', False)
    # ⚑ ground_relief : le même terrain qu'au tracking 360° (sans effet tant que le TTC place au pinhole)
    from .ground_relief import flat_reach_m, session_relief
    _relief = session_relief(session, to_local, _geo, _feat) if _gproj else None
    _reach = flat_reach_m(_relief)
    fps = cams[0].fps or 12.0
    scale, off = gps_time_mapping(session)

    # Collecte par global_track_id, avec position MONDE de chaque détection (toutes caméras).
    by_gid = defaultdict(list)   # gid -> [(ts, det, frame_obj, e, n, ego_long, class)]
    from .local_tracks import LocalTracks
    for c in cams:
        iw = getattr(c, 'width', None) or 384
        ih = getattr(c, 'height', None) or 248
        # un numéro de piste repris plus loin est un AUTRE véhicule (⚑ split_reused_track_ids)
        _local = LocalTracks(split=_feat.get('split_reused_track_ids', True))
        q = DF.objects.filter(camera=c)
        if frame_range:
            q = q.filter(frame_number__gte=frame_range[0], frame_number__lte=frame_range[1])
        for f in q.only('frame_number', 'detections').order_by('frame_number'):
            ts = f.frame_number / fps * scale + off
            se, sn, sh = _shuttle_pose_at(sh_traj, ts)
            for d in (f.detections or []):
                if d.get('class_name') not in CLASS_DIMS:
                    continue
                # Reflet/artefact collé à l'image : le tracking 360° l'exclut de l'association
                # (« pas un objet du monde », ⚑ artifact_filter — la marque n'existe que bascule
                # ON). Il n'a pas davantage sa place dans les indicateurs : sans ce garde, un reflet
                # sans gid devenait un objet `position:track_id`, collé à la navette.
                if d.get('artifact'):
                    continue
                gid = d.get('global_track_id')
                _vehicle = _local.key(d['track_id'], f.frame_number / fps) if d.get('track_id') is not None else None
                if gid is None:
                    if _vehicle is None:
                        continue
                    gid = '%s:%s@%s' % ((c.position,) + _vehicle)
                _g = _geo[c.position]
                ego, _psrc = None, None

                def _box_ego(d=d, c=c, f=f, _g=_g, iw=iw, ih=ih):
                    _k = _obj.factor(c.position, d.get('track_id'), f.frame_number) if _obj else 1.0
                    return pinhole_ego(d, iw, ih, fov_v_deg,
                                       fov_h_deg=_g['fov_h'], dist_scale=_g['dist_scale'] * _k)
                if _gproj.get(c.position) is not None:
                    ego = ground_ego(_gproj[c.position], d.get('bbox'), _reach)
                    if _relief is not None:                                   # ⚑ ground_relief
                        ego = _relief.place(ego, c.position, se, sn, sh)
                    if ego is not None:
                        _psrc = 'ground:' + _gc_src.get(c.position, 'homographie')
                        if _far_h:                                            # ⚑ far_object_height
                            ego, _relayed = far_height_relay(ego, d.get('bbox'), (iw, ih), _box_ego)
                            if _relayed:
                                _psrc += '+height'
                if ego is None:
                    ego = _box_ego()
                    if ego is not None:
                        _psrc = 'pinhole'
                if ego is None:
                    continue
                _src_counts[_psrc] += 1
                xv, yv = cam_to_vehicle(ego[0], ego[1], _g['yaw'], mount=_g['mount'])
                e, n = ego_to_world(se, sn, sh, xv, yv)
                by_gid[gid].append((ts, d, f, e, n, ego[1], d.get('class_name', 'car'), c.position))

    count, dirty = 0, set()
    _ttc, _pet = [], []      # A/B : ce que la bascule change SE COMPTE, ne se regarde pas
    _sh_cache = {}           # extrapolation navette par instant, commune à tous les objets
    # Écart entre caméras : un objet vu par deux caméras au même instant doit être placé au même
    # endroit — la mesure de ce que le placement (projection sol, tangage) fait de juste, sans référence
    # qui viendrait de la même calibration.
    _disagree, _pairs = [], defaultdict(list)
    for gid, rows in by_gid.items():
        rows.sort(key=lambda r: r[0])
        # Trajectoire monde continue ; dédupliquer les ts identiques (2 caméras) par moyenne.
        agg, _at = {}, defaultdict(list)
        for ts, _, _, e, n, _, _, pos in rows:
            pe, pn, k = agg.get(ts, (0.0, 0.0, 0))
            agg[ts] = (pe + e, pn + n, k + 1)
            _at[ts].append((pos, e, n))
        for pts in _at.values():
            _gap = camera_disagreement(pts)
            if _gap:
                _disagree.append(max(_gap.values()))
                for _pair, _m in _gap.items():
                    _pairs[_pair].append(_m)
        ts_sorted = sorted(agg)
        if len(ts_sorted) < 3:
            continue
        obj_traj = smooth_trajectory(
            np.array([[t, agg[t][0] / agg[t][2], agg[t][1] / agg[t][2]] for t in ts_sorted]),
            window=5, causal=_causal)
        cls = rows[0][6]
        # Échantillonnage : ne calculer que toutes les K détections et RÉUTILISER la valeur
        # sur l'intervalle (le TTC/PET varie lentement) → ~K× moins de calculs.
        K = 4
        last = {'ttc': None, 'pet': None}
        for idx, (ts, d, f, e, n, ego_long, _, _) in enumerate(rows):
            if ego_long > max_range_m:
                continue
            if idx % K == 0:
                last = ttc_pet_shuttle_object(sh_traj, obj_traj, ts, method=method, class_name=cls,
                                              shuttle_cache=_sh_cache)
            changed = False
            if last['ttc'] is not None:
                d['prediction_ttc'] = round(last['ttc'], 2); changed = True
                _ttc.append(float(last['ttc']))
            if last['pet'] is not None:
                d['prediction_pet'] = round(last['pet'], 2); changed = True
                _pet.append(float(last['pet']))
            if changed:
                dirty.add(f)
                count += 1
    # Par lots : un `save()` par frame faisait ~45 000 UPDATE sur la session de référence.
    DF.objects.bulk_update(list(dirty), ['detections'], batch_size=500)

    def _med(v):
        return round(sorted(v)[len(v) // 2], 3) if v else None

    rapport = {'annotated': count, 'ttc': len(_ttc), 'pet': len(_pet),
               'ttc_median': _med(_ttc), 'pet_median': _med(_pet), 'method': method,
               'placement_sources': dict(_src_counts), 'causal_smoothing': _causal,
               'object_scales_applied': _obj.applied if _obj is not None else None,
               'offset_pitch_applied': _op_applied,
               'camera_disagreement_m': _med(_disagree), 'camera_disagreement_n': len(_disagree),
               'camera_disagreement_pairs': {'/'.join(p): [_med(v), len(v)] for p, v in sorted(_pairs.items())}}
    logger.info('[prédiction] %s', ' · '.join(f'{k}={v}' for k, v in rapport.items()))
    return rapport


def smooth_trajectory(traj, window=5, causal=False):
    """Moyenne glissante sur les positions (réduit le tremblement GPS/pinhole).

    `causal=False` (défaut, historique) : fenêtre **CENTRÉE** — chaque point est moyenné avec
    ±`window//2` voisins, **donc avec des points POSTÉRIEURS**.
    `causal=True` : fenêtre **TRAÎNANTE** — uniquement le point courant et ses prédécesseurs.

    ⚠ Pourquoi ce choix existe (`CHAINE §D.5 ③` + `§F`) : la méthode calcule le TTC sur des
    trajectoires PRÉDITES à chaque pas, et l'écart entre prédit et réel s'interprète comme un
    **comportement de correction**. Tout ce qui informe l'entrée du FUTUR réduit cet écart
    artificiellement. La fenêtre centrée ne regarde que ±2 points (~0,17 s) — bien moins que
    le lissage RTS de `world_en`, qui voit tout le track —, mais *elle regarde quand même*.
    C'est une différence de DEGRÉ, pas de nature : d'où une bascule et une mesure, plutôt
    qu'une correction silencieuse dans un sens ou dans l'autre.
    """
    traj = np.asarray(traj, dtype=float)
    if len(traj) < window or window < 2:
        return traj
    out = traj.copy()
    k = window // 2
    for i in range(len(traj)):
        if causal:
            lo, hi = max(0, i - window + 1), i + 1
        else:
            lo, hi = max(0, i - k), min(len(traj), i + k + 1)
        out[i, 1] = traj[lo:hi, 1].mean()
        out[i, 2] = traj[lo:hi, 2].mean()
    return out


def ttc_pet_shuttle_object(shuttle_traj, obj_traj, t0, horizon_s=5.0,
                           method='speed_accel', class_name='car', shuttle_cache=None):
    """
    Calcule TTC/PET entre la navette et un objet à l'instant t0.
    Prend l'historique jusqu'à t0, extrapole les deux sur `horizon_s`, puis collision SAT.
    Retourne dict {'ttc', 'pet'} (secondes, ou None).

    `shuttle_cache` (dict, optionnel) : l'extrapolation de la NAVETTE à t0 ne dépend que de
    (trajectoire navette, t0, méthode) — la même pour tous les objets vus à cet instant.
    L'appelant qui évalue plusieurs objets sur UNE trajectoire navette passe un dict vide et
    le réutilise ; ne jamais le partager entre deux trajectoires navette ou deux méthodes.
    """
    dt = 0.2                       # pas plus grossier (2× moins d'étapes, résolution 0,2s)
    horizon_s = min(horizon_s, 4.0)
    n_future = int(horizon_s / dt)
    extra = extrapolate_kalman if method == 'kalman' else extrapolate_speed_accel
    key = (float(t0), n_future)
    if shuttle_cache is not None and key in shuttle_cache:
        sh_shape = shuttle_cache[key]
    else:
        # Fenêtre navette [t0-2s, t0] en [t, e, n]
        st = shuttle_traj
        mask = (st[:, 0] <= t0 + 1e-6) & (st[:, 0] >= t0 - 2.0)
        sh_hist = st[mask][:, :3]
        sh_shape = None
        if len(sh_hist) >= 3:
            # Forcer l'historique à finir à t0 → grilles futures alignées (t0, t0+dt, …).
            sh_fut = extra(_ensure_endpoint(sh_hist, t0), n_future, dt=dt)
            # Ne garder que le FUTUR (t >= t0) : TTC/PET mesurés depuis t0, et pas de
            # collision passée parasite → moitié moins de tests SAT.
            sh_fut = sh_fut[sh_fut[:, 0] >= t0 - 1e-6]
            if len(sh_fut) >= 2:
                sh_shape = point_traj_to_shape(sh_fut, *SHUTTLE_DIMS)
        if shuttle_cache is not None:
            shuttle_cache[key] = sh_shape
    if sh_shape is None:
        return {'ttc': None, 'pet': None}
    ob_hist = obj_traj[(obj_traj[:, 0] <= t0 + 1e-6) & (obj_traj[:, 0] >= t0 - 2.0)]
    if len(ob_hist) < 3:
        return {'ttc': None, 'pet': None}
    ob_fut = extra(_ensure_endpoint(ob_hist, t0), n_future, dt=dt)
    ob_fut = ob_fut[ob_fut[:, 0] >= t0 - 1e-6]
    if len(ob_fut) < 2:
        return {'ttc': None, 'pet': None}
    ob_shape = point_traj_to_shape(ob_fut, *CLASS_DIMS.get(class_name, (2.0, 1.0)))
    res = collision_detection(sh_shape, ob_shape, max_pet_steps=12)   # PET borné (±2,4s)
    return {'ttc': res['ttc'], 'pet': res['pet']}
