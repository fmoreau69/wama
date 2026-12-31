"""
Recalage ABSOLU par marquages ortho — étape 2b du plan de calibration sol
(CAM_ANALYZER_CHAINE_TRAITEMENT.md, idée Fabien validée 2026-07-20).

L'orthophoto IGN est géoréférencée par construction. On y segmente les passages piétons
avec SAM3 (vus du ciel → positions ABSOLUES lat/lon), puis on les MATCHE avec les
crossings agrégés depuis les caméras (`marking_world.py`). Le décalage médian mesuré =
offset de recalage par intersection (biais GPS + biais de projection caméra). C'est
l'ÉCHELLE/POSITION absolue que le solveur d'étalement 2a (angle seul) ne peut pas donner.

Complémentarité (jamais confondre) : 2a = ANGLE via ego-motion (sans vérité terrain) ;
2b = POSITION absolue via géométrie géoréférencée connue. Les crossings ortho n'ont pas
de correspondance inter-frame → ils entrent par la géométrie connue, pas par l'étalement.

v1 = fetch + segmentation + matching + RAPPORT (offset par intersection stocké dans
`results_summary['ortho_recalage']` + crossings ortho pour affichage). L'APPLICATION de
l'offset au positionnement se fera derrière une bascule après validation visuelle.
"""
import logging
import math
import statistics

logger = logging.getLogger(__name__)

TILE = 256
_WMTS = ("/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
         "&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&TILEMATRIXSET=PM"
         "&FORMAT=image/jpeg&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}")
ORTHO_ZOOM = 19          # 20 non servi partout (404) ; 19 ≈ 0.22 m/px, suffisant pour zébras


def _proxies():
    """Proxy pour joindre geopf.fr depuis WSL — délègue à la brique commune
    (`common/utils/http_proxy.py`, extraite 2026-07-29 ; le réglage historique
    `CAM_ANALYZER_ORTHO_PROXY` reste honoré)."""
    from wama.common.utils.http_proxy import outbound_proxies
    return outbound_proxies('CAM_ANALYZER_ORTHO_PROXY')


def _lonlat_to_tilexy(lon, lat, z):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
    return x, y


def _tilexy_to_lonlat(x, y, z):
    n = 2 ** z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    return lon, lat


def fetch_ortho_mosaic(lat, lon, radius_m=45.0, zoom=ORTHO_ZOOM, session_headers=None):
    """Mosaïque BGR des tuiles ortho couvrant un carré ~2·radius_m autour de (lat, lon).
    Retourne (image_bgr, to_lonlat) où to_lonlat(px, py) -> (lon, lat) (exact, Web Mercator).
    None si le réseau échoue."""
    import numpy as np
    import cv2
    import requests
    from wama.common.external_sources import base_url

    mpp = 156543.03 * math.cos(math.radians(lat)) / (2 ** zoom)
    half_px = radius_m / mpp
    cx, cy = _lonlat_to_tilexy(lon, lat, zoom)
    tx0 = int(math.floor(cx - half_px / TILE))
    ty0 = int(math.floor(cy - half_px / TILE))
    tx1 = int(math.floor(cx + half_px / TILE))
    ty1 = int(math.floor(cy + half_px / TILE))
    cols, rows = tx1 - tx0 + 1, ty1 - ty0 + 1
    if cols > 6 or rows > 6:
        return None   # garde-fou : rayon déraisonnable
    proxies = _proxies()
    mosaic = np.zeros((rows * TILE, cols * TILE, 3), dtype=np.uint8)
    ok = 0
    for j in range(rows):
        for i in range(cols):
            url = base_url('ign_geoplateforme') + _WMTS.format(z=zoom, x=tx0 + i, y=ty0 + j)
            try:
                r = requests.get(url, timeout=25, headers=session_headers or {},
                                 proxies=proxies)
                if r.status_code != 200:
                    continue
                tile = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
                if tile is None or tile.shape[:2] != (TILE, TILE):
                    continue
                mosaic[j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE] = tile
                ok += 1
            except Exception:
                logger.debug('ortho tile fetch failed z%s x%s y%s', zoom, tx0 + i, ty0 + j)
    if ok == 0:
        return None

    def to_lonlat(px, py):
        gx = tx0 + px / TILE
        gy = ty0 + py / TILE
        return _tilexy_to_lonlat(gx, gy, zoom)

    return mosaic, to_lonlat


def _poly_centroid_lonlat(poly, to_lonlat):
    if not poly:
        return None
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)
    return to_lonlat(cx, cy)


def segment_ortho_crossings(session, radius_m=45.0, min_conf=0.35):
    """Segmente les passages piétons sur l'ortho autour de chaque intersection.
    Retourne {intersection_index: [ {lat, lon, poly_latlon, conf} ]}.
    Charge SAM3 une fois (GPU). Nécessite le réseau (proxy WSL)."""
    wins = session.intersection_windows or []
    if not wins:
        return {}
    # lieux physiques (dédup lat/lon)
    places = {}
    for wi, w in enumerate(wins):
        if w.get('lat') is None:
            continue
        places.setdefault((round(w['lat'], 5), round(w['lon'], 5)), []).append(wi)
    if not places:
        return {}

    from .sam3_road_analyzer import SAM3RoadAnalyzer
    analyzer = SAM3RoadAnalyzer(
        marking_prompts=[{'label': 'crossing', 'prompt': 'pedestrian crossing zebra stripes'}],
        device='cuda')
    analyzer.load()
    out = {}
    try:
        for (lat, lon), wids in places.items():
            mos = fetch_ortho_mosaic(lat, lon, radius_m)
            if not mos:
                logger.warning('ortho mosaic indisponible pour %s,%s', lat, lon)
                continue
            image, to_lonlat = mos
            dets = analyzer.analyze_frame(image, min_confidence=min_conf)
            crossings = []
            for d in dets:
                if 'cross' not in (d.get('label') or '').lower():
                    continue
                poly = d.get('polygon') or []
                if not poly and d.get('bbox'):
                    b = d['bbox']
                    poly = [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]
                cll = _poly_centroid_lonlat(poly, to_lonlat)
                if not cll:
                    continue
                poly_ll = [list(to_lonlat(p[0], p[1])[::-1]) for p in poly[:40]]  # [lat, lon]
                crossings.append({'lat': round(cll[1], 7), 'lon': round(cll[0], 7),
                                  'poly_latlon': [[round(a, 7), round(b, 7)] for a, b in poly_ll],
                                  'conf': round(float(d.get('confidence') or 0), 2)})
            for wi in wids:
                out[str(wi)] = crossings
            logger.info('ortho crossings @ %s,%s : %d', lat, lon, len(crossings))
    finally:
        analyzer.unload()
    return out


def _dist_m(lat1, lon1, lat2, lon2):
    m_lat = 111320.0
    m_lon = 111320.0 * math.cos(math.radians(lat1))
    return math.hypot((lat2 - lat1) * m_lat, (lon2 - lon1) * m_lon)


#: Un passage piéton de la caméra et celui de l'orthophoto ne sont appariés qu'à moins de cet écart
#: le long de la marche (au-delà : autre marquage).
PASS_MATCH_M = 8.0
#: Le passage ortho doit couper la route de la navette : son étendue latérale (repère navette)
#: englobe la trajectoire à cette marge près ; côté caméra, seuls les points de contact à moins de
#: `PASS_LATERAL_M` de l'axe comptent (un passage d'une rue latérale ne dit rien du « le long »).
PASS_PATH_MARGIN_M = 1.0
PASS_LATERAL_M = 6.0
PASS_MIN_OBS = 5


def ortho_polygons(ortho, window_index, to_local):
    """Passages piétons segmentés sur l'orthophoto pour une fenêtre (`results_summary
    ['ortho_markings']`), en repère local (est, nord) — polygones d'au moins 3 sommets."""
    polys = [[to_local(p[0], p[1]) for p in oc.get('poly_latlon') or []]
             for oc in ortho.get(str(window_index)) or ortho.get(window_index) or []]
    return [p for p in polys if len(p) >= 3]


def crossing_view_spans(session, positions, max_range_m=None):
    """Plages de TEMPS VIDÉO où un passage piéton de l'orthophoto est dans le champ de chaque caméra
    (zones « carte » de la reprise par ligne SAM3, 2026-12-24 — demande de Fabien : « relancer SAM3 sur toutes les images
    uniquement pour ce qui est localisé et utile »). La géométrie est la brique pure
    `landmark_visibility.landmark_view_spans` ; ici, ce que le cam_analyzer sait : la pose EFFECTIVE de la
    navette (`effective_gps_track`, point d'accès unique), les passages segmentés sur l'orthophoto
    (`results_summary['ortho_markings']`, dédoublonnés : plusieurs fenêtres d'un même carrefour portent les
    mêmes), la géométrie des caméras (`camera_geometry` : orientation, champ, montage), la portée du
    contrôle des caméras (`CONTROL_MAX_RANGE_M`). Rend {position: [[t0, t1], …]} ou {'reason': …}."""
    from wama_data.functions.geometry.landmark_visibility import landmark_view_spans
    from .ego_pose import effective_gps_track
    from .prediction_adapter import (make_local_frame, shuttle_trajectory, antenna_offset, camera_geometry,
                                     gps_time_mapping)
    ortho = (session.results_summary or {}).get('ortho_markings') or {}
    if not ortho:
        return {'reason': "aucun passage piéton segmenté sur l'orthophoto (lancer « Recalage ortho »)"}
    track = effective_gps_track(session)
    if len(track) < 2:
        return {'reason': 'trace GPS absente'}
    to_local = make_local_frame(track)
    traj = shuttle_trajectory(track, to_local, antenna=antenna_offset(session))
    seen, polygons = set(), []
    for crossings in ortho.values():
        for oc in crossings or []:
            key = tuple((round(a, 6), round(b, 6)) for a, b in (oc.get('poly_latlon') or []))
            if len(key) >= 3 and key not in seen:
                seen.add(key)
                polygons.append([to_local(a, b) for a, b in key])
    if not polygons:
        return {'reason': "aucun contour de passage sur l'orthophoto"}
    scale, off = gps_time_mapping(session)
    geo = camera_geometry(session)
    out = {}
    for pos in positions:
        g = geo.get(pos)
        if not g:
            continue
        spans = landmark_view_spans(traj.tolist(), polygons, yaw_deg=float(g['yaw']),
                                    fov_h_deg=float(g['fov_h']), mount=tuple(g.get('mount') or (0.0, 0.0)),
                                    max_range_m=max_range_m or CONTROL_MAX_RANGE_M)
        # temps GPS → temps VIDÉO (t_gps = t × scale + off, `video_to_gps_time`)
        out[pos] = [[max(0.0, (a - off) / scale), (b - off) / scale] for a, b in spans]
    return out


#: Les poses de la navette que joue le contrôle des caméras, et leur libellé (console, rapport).
SHUTTLE_TRACK_LABELS = {'gps': 'GPS sans recalage', 'lane': 'recalée par la voie'}
#: Portée maximale du contrôle des caméras (m) : au-delà, aucun marquage ne se voit au sol.
CONTROL_MAX_RANGE_M = 40.0
#: Portée maximale d'une bande de passage posée sur la carte pour lire la position de la navette le long
#: de la route (m) : plus loin, la bande projetée s'étire et sa surface ne dit plus où elle est.
ALIGN_MAX_RANGE_M = 15.0
#: Inclinaison par la longueur des bandes (⚑ marking_pitch) : grille de ±4° autour du tangage de la
#: CALIBRATION sol, jamais autour d'un tangage appliqué — la mesure ne relit pas sa propre sortie.
LENGTH_PITCH_SPAN_DEG = 4.0
LENGTH_PITCH_STEP_DEG = 0.25
#: Une bande est vue ENTIÈRE si aucun de ses sommets n'est à moins de ce nombre de pixels du bord.
WHOLE_BAND_MARGIN_PX = 3
#: Au-delà de cette portée (m), une bande entière ne tient qu'en quelques pixels : écartée.
LENGTH_MAX_RANGE_M = 25.0
#: La bande et le passage ortho qui la porte : centres à moins de cette distance (m) le long de la route.
LENGTH_MATCH_M = 8.0
#: Une inclinaison mesurée ne s'applique qu'avec ces bandes au moins et un intervalle à 95 % aussi étroit.
LENGTH_PITCH_MIN_BANDS = 20
LENGTH_PITCH_MAX_CI_DEG = 2.0


def whole_band(polygon, width, height, margin_px=WHOLE_BAND_MARGIN_PX):
    """Une bande vue ENTIÈRE : au moins trois sommets, aucun à moins de `margin_px` pixels d'un bord de
    l'image (une bande coupée au bord mesure le bord de l'image, pas la bande)."""
    if not polygon or len(polygon) < 3 or not width or not height:
        return False
    xs = [float(p[0]) for p in polygon]
    ys = [float(p[1]) for p in polygon]
    return (min(xs) >= margin_px and max(xs) <= width - margin_px
            and min(ys) >= margin_px and max(ys) <= height - margin_px)


def crossing_width_for_band(band, crossings, mount):
    """Largeur, LE LONG de la route, du passage ortho où tombe une bande — ou None. `band` et `crossings`
    en repère véhicule (latéral, longitudinal). La bande doit être allongée le long de la route (au moins
    1 m, deux fois plus longue que large), à moins de `LENGTH_MAX_RANGE_M` de la caméra ; le passage, EN
    TRAVERS de la route (plus large qu'épais), contenir son centre latéral (0,5 m près) et avoir son centre
    à moins de `LENGTH_MATCH_M` du sien le long de la route. La pose ne sert qu'à reconnaître le passage."""
    lat = [a for a, _b in band]
    lon = [b for _a, b in band]
    length, across = max(lon) - min(lon), max(lat) - min(lat)
    if length < 1.0 or length < 2.0 * across:
        return None
    if max(math.hypot(a - mount[0], b - mount[1]) for a, b in band) > LENGTH_MAX_RANGE_M:
        return None
    cx, cy = sum(lat) / len(lat), sum(lon) / len(lon)
    for poly in crossings:
        plat = [a for a, _b in poly]
        plon = [b for _a, b in poly]
        depth = max(plon) - min(plon)
        if (min(plat) - 0.5 <= cx <= max(plat) + 0.5 and abs((min(plon) + max(plon)) / 2 - cy) < LENGTH_MATCH_M
                and max(plat) - min(plat) > depth):
            return depth
    return None


def length_pitch(session, position, geo, candidates):
    """Inclinaison (tangage) d'une caméra mesurée sur un repère SÛR (2026-12-23, ⚑ marking_pitch, demande
    de Fabien : ne pas corriger un paramètre qui compenserait l'erreur d'un autre) : celle qui rend aux
    bandes de passage piéton vues ENTIÈRES la largeur du passage sur l'orthophoto
    (`landmark_alignment.length_matching_value`). Indépendante de la pose de la navette — les deux bouts
    d'une bande sont vus au même instant — et des autres caméras, à la différence de l'écartement des garés
    (⚑ offset_pitch_calib). Les latérales voient leurs bandes en travers du champ : leur longueur n'y
    dépend presque pas du tangage, la mesure n'y dit rien (rapporté tel quel).

    `candidates` = [(fenêtre, polygone image, passages ortho en repère véhicule)]. Grille de
    ±`LENGTH_PITCH_SPAN_DEG` autour du tangage de la calibration sol, à sa hauteur ; la bande et son
    passage sont retenus sous ce tangage, puis mesurés à chaque valeur. Rend la sortie de
    `length_matching_value` complétée de `from_deg`, `height_m`, `geometry`, ou {'reason', 'bands'}."""
    from wama_data.functions.geometry.landmark_alignment import length_matching_value
    from .homography_estimator import calibration_geometry
    from .prediction_adapter import cam_to_vehicle, ground_projector_for
    cal = ((session.config or {}).get('ground_calib') or {}).get(position) or {}
    if cal.get('pitch_deg') is None:
        return {'reason': 'aucune calibration sol', 'bands': 0}
    p0 = float(cal['pitch_deg'])
    n = int(round(LENGTH_PITCH_SPAN_DEG / LENGTH_PITCH_STEP_DEG))
    grid = [round(p0 + k * LENGTH_PITCH_STEP_DEG, 2) for k in range(-n, n + 1)]
    projectors = [ground_projector_for(session, position, geo, pitch_deg=p) for p in grid]
    if any(gp is None for gp in projectors):
        return {'reason': 'projection sol indisponible sur la grille de tangages', 'bands': 0}
    mnt = geo.get('mount') or (0.0, 0.0)

    def on_ground(gp, polygon):
        pts = [gp.project(q[0], q[1]) for q in polygon]
        if any(not q for q in pts):
            return None
        return [tuple(float(v) for v in cam_to_vehicle(X, Y, geo['yaw'], mnt)) for X, Y in pts]

    bands = []
    for window, polygon, crossings in candidates:
        veh = on_ground(projectors[n], polygon)
        width = crossing_width_for_band(veh, crossings, mnt) if veh else None
        if not width:
            continue
        ratios = []
        for gp in projectors:
            v = on_ground(gp, polygon)
            if v is None:
                break
            lon = [b for _a, b in v]
            ratios.append((max(lon) - min(lon)) / width)
        else:
            bands.append((str(window), ratios))
    res = length_matching_value(grid, bands)
    if res is None:
        return {'reason': ('aucune bande entière le long de la route' if not bands else
                           'la longueur des bandes ne passe pas par celle du passage dans la grille'),
                'bands': len(bands)}
    res['median_at'] = {f'{v:g}': m for v, m in res['median_at'].items()}
    res.update(from_deg=p0, height_m=cal.get('height_m'), geometry=calibration_geometry(geo))
    return res


def length_pitch_is_usable(entry, geo=None, calibration=None):
    """Le tangage mesuré par la longueur des bandes, s'il s'applique — sinon None. Il faut assez de bandes,
    un intervalle à 95 % étroit, et la caméra telle qu'elle était à la mesure : même géométrie (champ,
    orientation, montage, distorsion) et même hauteur de calibration sol — une mesure faite sous une autre
    ne vaut plus (`geo` = sa géométrie en service, `calibration` = sa calibration sol)."""
    try:
        if not entry or entry.get('reason') or entry.get('ci95') is None:
            return None
        if entry['bands'] < LENGTH_PITCH_MIN_BANDS or entry['ci95'][1] - entry['ci95'][0] > LENGTH_PITCH_MAX_CI_DEG:
            return None
        if geo is not None:
            from .homography_estimator import calibration_geometry
            if entry.get('geometry') != calibration_geometry(geo):
                return None
        if calibration is not None and entry.get('height_m') != calibration.get('height_m'):
            return None
        return float(entry['value'])
    except (KeyError, TypeError, IndexError):
        return None


def marking_pitches(session, geo):
    """Les tangages mesurés par la longueur des bandes (passe « Contrôle des caméras »), servis sous
    ⚑ marking_pitch : {caméra: tangage} des seules mesures qui s'appliquent ; {} bascule éteinte."""
    from .features import enabled
    if not enabled(session, 'marking_pitch'):
        return {}
    measured = ((session.results_summary or {}).get('marking_control') or {}).get('length_pitch') or {}
    calib = (session.config or {}).get('ground_calib') or {}
    out = {}
    for pos, entry in measured.items():
        value = length_pitch_is_usable(entry, geo.get(pos), calib.get(pos) or {}) if pos in geo else None
        if value is not None:
            out[pos] = value
    return out


def _vehicle_polygons(dets, gp, yaw_deg, mnt, max_range_m=ALIGN_MAX_RANGE_M):
    """Bandes de passage piéton d'une image, en repère VÉHICULE (latéral, avant) : TOUS les sommets
    projetés — une bande peinte est au sol, contrairement à un véhicule dont seul le bas touche le sol.
    Une bande dont un sommet ne se projette pas, ou passe au-delà de `max_range_m` de la caméra, est
    écartée entière (sa surface serait fausse)."""
    from .prediction_adapter import cam_to_vehicle
    out = []
    for d in dets:
        poly = d.get('polygon') or []
        if len(poly) < 3:
            continue
        pts = [gp.project(p[0], p[1]) for p in poly]
        if any(not q for q in pts):
            continue
        veh = [tuple(float(v) for v in cam_to_vehicle(X, Y, yaw_deg, mnt)) for X, Y in pts]
        if max(math.hypot(a - mnt[0], b - mnt[1]) for a, b in veh) <= max_range_m:
            out.append(veh)
    return out


def camera_marking_control(session, positions=None, evidence=None):
    """Contrôle de CHAQUE caméra par les passages piétons de l'orthophoto (2026-12-20, diagnostic de
    la caméra droite ; métrique #8, `placement_metrics.reference_gap_by_range`).

    Pour chaque caméra qui porte des passages SAM3 : bord de contact (`contact_points`), projeté par
    SA calibration (`marking_world._projector_for`), placé en monde par DEUX poses de la navette —
    `gps` (trace effective sans recalage par la voie NI ortho : la référence n'est pas lue pour
    placer ce qu'elle juge) et `lane` (la même, recalée par la voie, si le calcul existe) — puis
    confronté au bord du passage ortho le plus proche. Une erreur de pose se lit sur toutes les
    caméras et baisse de `gps` à `lane` ; une erreur de caméra lui est propre et croît avec la portée.
    La caméra qui calibre (`SAM3_CALIBRATION_POSITION`) est mesurée aussi, marquée : son écart est ce
    que le recalage ortho mesure déjà, pas un contrôle indépendant.

    Même passe, mêmes images : la POSITION DE LA NAVETTE LE LONG DE LA ROUTE (2026-12-21, demande de
    Fabien : « commence par la navette au niveau d'un repère »). Les bandes vues à moins de
    `ALIGN_MAX_RANGE_M`, entières, sont glissées le long de la route jusqu'à tomber dans les passages de
    l'orthophoto (`landmark_alignment.along_alignment`) ; par fenêtre, la médiane des glissements des
    images prises AU NIVEAU du passage (la part de la caméra s'y annule), la pente par caméra, et
    l'incertitude composée du passage — part des images par blocs d'une seconde, part restante de la
    caméra (`landmark_alignment.along_track_error`). Rangé sous `pose_along`.

    Mêmes images encore : l'INCLINAISON de chaque caméra par la longueur des bandes vues entières
    (`length_pitch`, 2026-12-23), rangée sous `length_pitch` — mesurée à chaque contrôle, sous
    ⚑ marking_pitch appliquée à la suite de CE contrôle (`length_pitch_applied`) puis, par la projection
    commune (`multicam_tracker.session_ground_projectors`), au reste de la chaîne.

    Rend {'cameras': {position: {'calibrates', 'frames', 'detections', 'tracks': {pose: [tranches]}}},
    'pose_along': {pose: {'observations', 'passes', 'slopes', 'rejected'}}, 'windows_with_ortho',
    'tracks', 'length_pitch'[, 'length_pitch_applied']} ; {'reason': …} quand rien n'est mesurable (`tracks` = les poses de la navette jouées :
    `gps`, et `lane` quand le recalage par la voie est calculé). `observations` = [fenêtre, caméra,
    temps GPS (s), glissement (m), m (m), plateau (m)] — gardées pour rejouer l'analyse sans la vidéo.

    `evidence` (une liste) : y range chaque point confronté, (pose, fenêtre, caméra, portée, écart), pour juger
    par intersection (`utils.flag_campaign`)."""
    from wama_data.functions.geometry.landmark_alignment import (alignment_rejection, along_alignment,
                                                                 along_track_error, usable_alignment)
    from wama_data.functions.geometry.placement_metrics import (reference_gap,
                                                                 reference_gap_by_range)
    from ..models import DetectionFrame
    from .ego_pose import apply_lane_map_correction, effective_gps_track
    from .features import effective
    from .marking_world import _LABEL_KIND, contact_points
    from .multicam_tracker import session_ground_projectors, world_to_vehicle
    from .pass_tracking import CAMERA_POSITIONS, SAM3_CALIBRATION_POSITION
    from .prediction_adapter import (make_local_frame, shuttle_trajectory, antenna_offset,
                                     camera_geometry, ego_to_world, _shuttle_pose_at,
                                     video_to_gps_time)
    rs = session.results_summary or {}
    ortho = rs.get('ortho_markings') or {}
    if not ortho:
        return {'reason': 'aucun passage ortho segmenté (lancer « Recalage ortho »)'}
    base = effective_gps_track(session, lane_map=False)
    if len(base) < 2:
        return {'reason': 'trace GPS absente'}
    tracks = {'gps': base}
    lane_rows = (rs.get('lane_map_recalage') or {}).get('track') or []
    if lane_rows:
        tracks['lane'] = apply_lane_map_correction(base, lane_rows)
    to_local = make_local_frame(base)
    trajs = {k: shuttle_trajectory(t, to_local, antenna=antenna_offset(session)) for k, t in tracks.items()}
    windows = session.intersection_windows or []
    polys_by_window = {}
    for wi, w in enumerate(windows):
        polys = ortho_polygons(ortho, wi, to_local)
        if polys and w.get('t_enter') is not None and w.get('t_exit') is not None:
            polys_by_window[wi] = polys
    geo = camera_geometry(session)
    # la projection sol du tracking 360° (tangage de ⚑ offset_pitch_calib compris) : le contrôle juge la
    # caméra telle que la chaîne l'emploie (revérification du 2026-12-21 ; bascule éteinte, identique à
    # l'ancien `_projector_for` sur les 8 caméras des deux sessions mesurées). Le tangage par la longueur
    # des bandes (⚑ marking_pitch) est celui de CE calcul, mesuré plus bas — jamais celui du précédent.
    offset_on = effective(session).get('offset_pitch_calib', False)
    projectors = session_ground_projectors(session, geo, offset_on, marking={})
    marking_on = effective(session).get('marking_pitch', False)
    length_track = 'lane' if 'lane' in trajs else 'gps'
    wanted = [p for p in CAMERA_POSITIONS if positions is None or p in positions]
    cameras = {}
    pitches, applied = {}, {}
    aligned = {k: [] for k in tracks}
    # une image écartée l'est pour UNE cause, comptée à part (revérification du 2026-12-21 : trois causes
    # étaient rangées sous « ambiguës ») ; `no_match` = rien ne tombe dans la carte (couverture < moitié)
    rejected = {k: {'no_match': 0, 'ambiguous': 0, 'at_search_edge': 0, 'wide_plateau': 0} for k in tracks}
    for cam in sorted(session.cameras.filter(position__in=wanted),
                      key=lambda c: CAMERA_POSITIONS.index(c.position)):
        g = geo.get(cam.position)
        gp = projectors.get(cam.position, (None,))[0] if g else None
        if gp is None:
            cameras[cam.position] = {'reason': 'aucune calibration sol'}
            continue
        yaw, mnt = math.radians(g['yaw']), g.get('mount') or (0.0, 0.0)
        seen = []
        for wi in polys_by_window:
            w = windows[wi]
            qs = (DetectionFrame.objects.filter(camera=cam, timestamp__gte=w['t_enter'],
                                                timestamp__lte=w['t_exit'])
                  .order_by('frame_number').only('detections', 'timestamp'))
            for df in qs.iterator(chunk_size=500):
                dets = [d for d in (df.detections or []) if d.get('type') == 'sam3_marking'
                        and _LABEL_KIND.get((d.get('label') or d.get('class_name') or '').lower()) == 'crossing']
                if dets:
                    seen.append((wi, video_to_gps_time(session, df.timestamp), dets))
        # l'inclinaison par la longueur des bandes entières (⚑ marking_pitch) : mesurée à chaque contrôle,
        # appliquée à la suite de CE contrôle et, par la projection commune, au reste de la chaîne
        candidates = []
        for wi, tg, dets in seen:
            whole = [d['polygon'] for d in dets if whole_band(d.get('polygon'), cam.width, cam.height)]
            if whole:
                se, sn, sh = _shuttle_pose_at(trajs[length_track], tg)
                crossings = [[world_to_vehicle(e, n, se, sn, sh) for e, n in P] for P in polys_by_window[wi]]
                candidates.extend((wi, poly, crossings) for poly in whole)
        try:
            pitches[cam.position] = length_pitch(session, cam.position, g, candidates)
        except Exception as exc:
            # la mesure se fait bascule éteinte aussi : elle ne fait jamais échouer le contrôle
            # (revérification du 2026-12-26) — rapportée comme une mesure impossible
            logger.warning('inclinaison par la longueur des bandes [%s] : %s', cam.position, exc, exc_info=True)
            pitches[cam.position] = {'reason': f'erreur de la mesure : {exc}', 'bands': len(candidates)}
        if marking_on:
            value = length_pitch_is_usable(
                pitches[cam.position], g, ((session.config or {}).get('ground_calib') or {}).get(cam.position) or {})
            if value is not None:   # par le même chemin que le tracking : une seule projection
                gp = session_ground_projectors(session, {cam.position: g}, offset_on,
                                               marking={cam.position: value})[cam.position][0]
                applied[cam.position] = value
        obs = {k: [] for k in tracks}
        frames = detections = 0
        for wi, tg, dets in seen:
            polys = polys_by_window[wi]
            frames += 1
            bands = _vehicle_polygons(dets, gp, g['yaw'], mnt)
            if bands:
                along = [b for v in bands for _, b in v]
                m = (min(along) + max(along)) / 2 - mnt[1]
                for k, traj in trajs.items():
                    se, sn, sh = _shuttle_pose_at(traj, tg)
                    ref = [[world_to_vehicle(e, n, se, sn, sh) for e, n in P] for P in polys]
                    a = along_alignment(bands, ref)
                    if a is None:
                        rejected[k]['no_match'] += 1
                    elif not usable_alignment(a):
                        rejected[k][alignment_rejection(a)] += 1
                    else:
                        aligned[k].append([str(wi), cam.position, round(float(tg), 2), a['shift_m'],
                                           round(float(m), 2), a['plateau_m']])
            for d in dets:
                pts = contact_points(d, gp, yaw, mnt, max_range_m=CONTROL_MAX_RANGE_M)
                if not pts:
                    continue
                detections += 1
                for k, traj in trajs.items():
                    se, sn, sh = _shuttle_pose_at(traj, tg)
                    camera_world = ego_to_world(se, sn, sh, mnt[0], mnt[1])
                    for lat_v, lon_v in pts:
                        gap = reference_gap(ego_to_world(se, sn, sh, lat_v, lon_v), camera_world, polys)
                        if gap is not None:
                            obs[k].append((math.hypot(lat_v - mnt[0], lon_v - mnt[1]), gap[0], gap[1]))
                            if evidence is not None:
                                evidence.append((k, wi, cam.position, obs[k][-1][0], gap[0]))
        if not detections:
            cameras[cam.position] = {'reason': 'aucun passage piéton SAM3 dans les fenêtres à référence'}
            continue
        cameras[cam.position] = {
            'calibrates': cam.position == SAM3_CALIBRATION_POSITION, 'frames': frames,
            'detections': detections,
            'tracks': {k: reference_gap_by_range(v) for k, v in obs.items()}}
    along_by_track = {}
    for k, rows in aligned.items():
        # le temps GPS de l'image forme les blocs du rééchantillonnage (décision « a + b » du 2026-12-22)
        along_by_track[k] = {'observations': rows, 'rejected': rejected[k],
                             **along_track_error((w, c, s, m, t) for w, c, t, s, m, _ in rows)}
    out = {'cameras': cameras, 'pose_along': along_by_track, 'windows_with_ortho': len(polys_by_window),
           'tracks': list(tracks), 'length_pitch': pitches}
    if marking_on:
        out['length_pitch_applied'] = applied
    return out


def control_lines(control) -> list:
    """Le contrôle en lignes lisibles (console, info-bulle de la passe) : par caméra et par pose,
    l'écart médian de chaque tranche de portée."""
    names = SHUTTLE_TRACK_LABELS
    lines = []
    for pos, cam in (control.get('cameras') or {}).items():
        if cam.get('reason'):
            lines.append(f"{pos} : {cam['reason']}")
            continue
        for track_name, bands in cam['tracks'].items():
            cells = ' · '.join(f"{b['lo']:g}-{b['hi']:g} m {b['gap_p50_m']}" for b in bands if b['n'])
            lines.append(f"{pos}{' (calibre)' if cam['calibrates'] else ''}, "
                         f"{names.get(track_name, track_name)} : "
                         f"{cells or 'aucun point'}")
    for track_name, along in (control.get('pose_along') or {}).items():
        passes = along.get('passes') or []
        name = names.get(track_name, track_name)
        if not passes:
            lines.append(f"navette le long de la route, {name} : aucun passage vu au niveau d'un passage piéton")
            continue
        offs = sorted(p['offset_m'] for p in passes)
        sig = [p['sigma_m'] for p in passes if p.get('sigma_m') is not None]
        lines.append(f"navette le long de la route, {name} : {len(passes)} passages au niveau d'un passage "
                     f"piéton, écart médian {round(statistics.median(offs), 2)} m (de {offs[0]} à {offs[-1]} ; "
                     f"> 0 = dessinée en arrière)"
                     + (f", σ d'un passage (médiane) {round(statistics.median(sig), 2)} m, "
                        f"sur {len(sig)} passages" if sig else ''))
        slopes = ' · '.join(f"{c} {v['slope']}" + (f" [{v['ci95'][0]} ; {v['ci95'][1]}]" if v.get('ci95') else '')
                            for c, v in (along.get('slopes') or {}).items())
        if slopes:
            lines.append(f"  pente avec la distance du repère, {name} : {slopes}")
    applied = control.get('length_pitch_applied')
    for pos, entry in (control.get('length_pitch') or {}).items():
        if entry.get('reason'):
            lines.append(f"inclinaison par la longueur des bandes, {pos} : {entry['reason']} "
                         f"({entry.get('bands', 0)} bandes)")
            continue
        ci = entry.get('ci95')
        said = (f"inclinaison par la longueur des bandes, {pos} : {entry['value']}°"
                + (f" [{ci[0]} ; {ci[1]}]" if ci else ' (sans intervalle)')
                + f", calibration {entry['from_deg']}° à {entry.get('height_m')} m de haut, "
                  f"{entry['bands']} bandes entières sur {entry['passes']} passages")
        if entry.get('per_unit'):
            said += f" ; 1 % d'échelle commune = {round(0.01 / abs(entry['per_unit']), 2)}°"
        if applied is not None:
            said += ' — appliquée' if pos in applied else ' — non appliquée (trop peu de bandes ou intervalle trop large)'
        lines.append(said)
    return lines


def abeam_correction_passes(session):
    """Les passages de la navette AU NIVEAU d'un passage piéton (passe « Contrôle des caméras »,
    `pose_along`), mis dans la forme que lit la correction ortho (`trajectory_offset.decompose_passes`) —
    ⚑ abeam_anchors (2026-12-23, accord de Fabien du même jour).

    La pose mesurée est celle que la correction corrige : recalée par la voie quand ⚑ lane_map_recalage
    la sert (`effective_gps_track` applique l'ortho APRÈS la voie), sinon le GPS. Un passage ne fait une
    ancre que s'il dit son incertitude (`sigma_m`, au moins `MIN_BLOCKS` secondes d'images au niveau du
    passage) : mesuré le 2026-12-23 sur ENA_CASA, les trois passages qui contredisaient le contrôle
    indépendant de la caméra avant étaient parmi ceux qui ne la disaient pas. L'instant de l'ancre est
    celui des images au niveau du passage (`t_p50`, temps GPS), le cap celui de la pose à cet instant.

    Rend (passes, rapport) comme `measure_passes` : passes = [{'key', 'ts', 'heading_deg', 'along_m',
    'n', 'sigma_m'}] (`along_m` > 0 : dessinée en arrière, même signe)."""
    from .ego_pose import effective_gps_track
    from .features import enabled
    from .prediction_adapter import make_local_frame, shuttle_trajectory, antenna_offset, _shuttle_pose_at
    rs = session.results_summary or {}
    control = rs.get('marking_control') or {}
    along = control.get('pose_along') or {}
    lane = enabled(session, 'lane_map_recalage') and bool(
        (rs.get('lane_map_recalage') or {}).get('track'))
    track = 'lane' if lane else 'gps'
    report = {'source': 'abeam', 'track': track, 'windows': control.get('windows_with_ortho', 0),
              'measured': 0, 'skipped': {}}
    lines = (along.get(track) or {}).get('passes') or []
    if not lines:
        report['reason'] = ("aucun passage au niveau d'un passage piéton (lancer « Contrôle des caméras » "
                            "avec le code du 2026-12-23)")
        return [], report
    gt = effective_gps_track(session, lane_map=lane, ortho=False)
    traj = shuttle_trajectory(gt, make_local_frame(gt), antenna=antenna_offset(session))
    passes = []
    for line in lines:
        if line.get('sigma_m') is None or line.get('t_p50') is None:
            report['skipped'][str(line['pass'])] = ('sans instant' if line.get('t_p50') is None
                                                    else 'sans incertitude')
            continue
        _e, _n, heading = _shuttle_pose_at(traj, float(line['t_p50']))
        passes.append({'key': str(line['pass']), 'ts': float(line['t_p50']),
                       'heading_deg': round(float(heading) % 360.0, 1), 'along_m': float(line['offset_m']),
                       'n': int(line['frames']), 'sigma_m': line['sigma_m']})
    report['measured'] = len(passes)
    return passes, report


def measure_passes(session, anchors=None):
    """Écart LE LONG DE LA MARCHE, passage par passage, entre un passage piéton vu par la caméra
    avant et le même passage sur l'orthophoto (2026-10-01).

    `anchors` (2026-12-23) : mesurer sous la pose corrigée par ces ancres — le contrôle indépendant de
    ⚑ abeam_anchors, dont les ancres viennent des caméras latérales.

    Pourquoi par passage : `match_recalage` compare des marquages agrégés PAR LIEU (tous passages
    confondus). Sur ENA_CASA les 14 fenêtres appariées sont 14 traversées du MÊME carrefour : une
    seule mesure, recopiée 14 fois, que la décomposition classait entièrement en biais caméra —
    correction nulle partout, alors que la navette était dessinée 5 à 7 m trop en arrière à 2983 s.

    Pourquoi le BORD PROCHE : la caméra voit le bord bas du marquage (le plus proche) ; le bord proche
    du polygone ortho change donc avec le sens de marche. Comparer des centres fabriquerait un écart
    qui s'inverse avec le sens — la signature même qui sépare biais caméra et biais GPS.

    Rend (passes, rapport) : passes = [{'key', 'ts' (temps GPS), 'heading_deg', 'along_m', 'n'}],
    `along_m` > 0 : la carte place le passage PLUS LOIN que la caméra ne le voit — la navette est
    dessinée en arrière de sa position vraie."""
    import statistics
    from ..models import DetectionFrame
    from .marking_world import _LABEL_KIND, _projector_for, contact_points
    from .ego_pose import effective_gps_track
    from .prediction_adapter import (make_local_frame, shuttle_trajectory, antenna_offset,
                                     camera_geometry, _shuttle_pose_at, video_to_gps_time)
    rs = session.results_summary or {}
    ortho = rs.get('ortho_markings') or {}
    report = {'windows': 0, 'measured': 0, 'skipped': {}}
    cam = session.cameras.filter(position='front').first()
    if cam is None or not ortho:
        report['reason'] = 'pas de caméra avant' if cam is None else 'aucun passage ortho segmenté'
        return [], report
    geo = camera_geometry(session).get('front')
    gp, _cal = _projector_for(cam, geo) if geo else (None, False)
    if gp is None:
        report['reason'] = 'caméra avant sans calibration sol (lancer « Tracking 360° »)'
        return [], report
    # la mesure ne lit JAMAIS sa propre correction (même règle que `marking_world`) ; des ancres
    # données sont celles d'une AUTRE source, qu'elle contrôle
    gt = effective_gps_track(session, ortho=False)
    if anchors:
        from .ego_pose import apply_ortho_correction
        gt = apply_ortho_correction(gt, anchors)
    to_local = make_local_frame(gt)
    sh_traj = shuttle_trajectory(gt, to_local, antenna=antenna_offset(session))
    yaw, mnt = math.radians(geo['yaw']), geo.get('mount') or (0.0, 0.0)
    passes = []
    for wi, w in enumerate(session.intersection_windows or []):
        polys = ortho_polygons(ortho, wi, to_local)
        if not polys or w.get('t_enter') is None or w.get('t_exit') is None:
            continue
        report['windows'] += 1
        deltas, stamps, heads = [], [], []
        qs = (DetectionFrame.objects.filter(camera=cam, timestamp__gte=w['t_enter'],
                                            timestamp__lte=w['t_exit'])
              .order_by('frame_number').only('detections', 'timestamp'))
        for df in qs.iterator(chunk_size=500):
            dets = [d for d in (df.detections or []) if d.get('type') == 'sam3_marking'
                    and _LABEL_KIND.get((d.get('label') or d.get('class_name') or '').lower()) == 'crossing']
            if not dets:
                continue
            tg = video_to_gps_time(session, df.timestamp)
            se, sn, hd = _shuttle_pose_at(sh_traj, tg)
            ue, un = math.sin(math.radians(hd)), math.cos(math.radians(hd))
            # bord proche (repère navette) des passages ortho qui COUPENT la route, devant
            ahead = []
            for P in polys:
                along = [(e - se) * ue + (n - sn) * un for e, n in P]
                lat = [(e - se) * un - (n - sn) * ue for e, n in P]
                if min(lat) <= PASS_PATH_MARGIN_M and max(lat) >= -PASS_PATH_MARGIN_M and min(along) > 0:
                    ahead.append(min(along))
            if not ahead:
                continue
            map_near = min(ahead)
            for d in dets:
                pts = [lo for la, lo in contact_points(d, gp, yaw, mnt) if abs(la) <= PASS_LATERAL_M]
                if not pts:
                    continue
                # flottants PYTHON : la projection rend du numpy, que `results_summary` (JSON)
                # refuserait à l'écriture
                delta = float(map_near - min(pts))
                if abs(delta) <= PASS_MATCH_M:
                    deltas.append(delta)
                    stamps.append(float(tg))
                    heads.append(float(hd))
        if len(deltas) < PASS_MIN_OBS:
            report['skipped'][str(wi)] = len(deltas)
            continue
        # cap médian en circulaire (un passage plein nord oscille entre 359° et 1°)
        hx = statistics.median(math.sin(math.radians(h)) for h in heads)
        hy = statistics.median(math.cos(math.radians(h)) for h in heads)
        passes.append({'key': str(wi), 'ts': round(statistics.median(stamps), 2),
                       'heading_deg': round(math.degrees(math.atan2(hx, hy)) % 360.0, 1),
                       'along_m': round(statistics.median(deltas), 2), 'n': len(deltas)})
    report['measured'] = len(passes)
    return passes, report


def match_recalage(session, ortho_crossings, max_match_m=12.0):
    """Apparie chaque crossing CAMÉRA (marking_world) au crossing ORTHO le plus proche
    et retourne l'offset médian (décalage caméra→ortho) par intersection + global.
    Retourne {'per_window': {wi: {de_m, dn_m, n}}, 'global': {de_m, dn_m, n}}."""
    cam_marks = (session.results_summary or {}).get('intersection_markings') or {}
    m_lat = 111320.0
    per_window = {}
    all_de, all_dn = [], []
    for wi, ocs in ortho_crossings.items():
        cam = [m for m in (cam_marks.get(wi) or []) if m.get('label') == 'crossing']
        if not cam or not ocs:
            continue
        m_lon = 111320.0 * math.cos(math.radians(ocs[0]['lat']))
        des, dns = [], []
        for cm in cam:
            # centre du segment caméra (a,b en [lat,lon])
            clat = (cm['a'][0] + cm['b'][0]) / 2.0
            clon = (cm['a'][1] + cm['b'][1]) / 2.0
            best, bd = None, max_match_m
            for oc in ocs:
                dd = _dist_m(clat, clon, oc['lat'], oc['lon'])
                if dd < bd:
                    bd, best = dd, oc
            if best:
                des.append((best['lon'] - clon) * m_lon)   # est (m)
                dns.append((best['lat'] - clat) * m_lat)    # nord (m)
        if des:
            des.sort(); dns.sort()
            per_window[wi] = {'de_m': round(des[len(des) // 2], 2),
                              'dn_m': round(dns[len(dns) // 2], 2), 'n': len(des)}
            all_de.extend(des); all_dn.extend(dns)
    result = {'per_window': per_window}
    if all_de:
        all_de.sort(); all_dn.sort()
        result['global'] = {'de_m': round(all_de[len(all_de) // 2], 2),
                            'dn_m': round(all_dn[len(all_dn) // 2], 2), 'n': len(all_de)}
    return result
