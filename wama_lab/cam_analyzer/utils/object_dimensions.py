"""Passe « Dimensions des objets » — la hauteur RÉELLE de chaque objet, apprise de près.

`CAM_ANALYZER_CHAINE_TRAITEMENT §[E]` 3bis (proposition de Fabien, 2026-12-17 ; démarche validée le
même jour, puis le 2026-12-18 : la HAUTEUR d'abord, la longueur et la largeur ensuite). Le calcul est
la brique pure `wama_data.functions.geometry.object_dimensions` ; ce module en est l'adaptateur :
il lit les détections stockées, construit les vues, range les facteurs et les sert.

⚠ La RÉFÉRENCE de distance est la PROJECTION SOL du bas de boîte (`ground_ego`, calibration sol
persistée), pas la profondeur : mesuré le 2026-12-18 sur `4da52df3`, 185 détections sur 685 304
portent une profondeur (96 images échantillonnées) — trop peu pour apprendre un facteur par objet.
Sur la caméra avant, le plan de sol vient lui-même de la profondeur (`ground_calib.source = depth`).
La projection sol ne dépend pas de la taille de l'objet : c'est ce qui en fait un arbitre.

Un OBJET est un SEGMENT continu d'un identifiant de suivi LOCAL (`track_id` d'une caméra) : mesuré le
même jour, ~65 % des identifiants couvrent plus d'une minute, signe qu'ils se réutilisent d'une
fenêtre à l'autre. Un trou de plus de 4 s ouvre un nouvel objet (`local_tracks.LocalTracks`, sorti
d'ici le 2026-12-26 pour servir aussi les événements de voie et le TTC par caméra). L'identité inter-caméras (`global_track_id`) viendra avec la longueur et
la largeur, qui demandent le cap du véhicule, connu après le tracking.

Rangement : `session.config['object_scales']` = {caméra: {track_id: [[image début, image fin,
facteur RELATIF], …]}} ; le rapport à `results_summary['object_dimensions']`. Servi sous
⚑ object_dimensions par le tracking 360° et les indicateurs (`ObjectScales.factor`).
"""
from __future__ import annotations

import logging
from collections import defaultdict

from django.apps import apps

logger = logging.getLogger(__name__)

#: Marge (px) d'une boîte « entière » : la hauteur ne vaut que si aucun bord n'est touché.
FULL_BOX_MARGIN_PX = 8.0


def contour_ground_points(projector, polygons, *, column_px=2.0):
    """Les trois points AU SOL (m, repère caméra) de la ligne basse d'un contour : son extrémité gauche,
    son point le plus proche (le plus bas de l'image) et son extrémité droite — chacun pris au plus bas
    de sa colonne (`column_px`), là où l'objet touche le sol. Rend (gauche, proche, droite) ou None si
    l'un ne se projette pas. Le plus grand morceau du contour seul : les autres sont des débris."""
    pts = max(polygons or [[]], key=len)
    if len(pts) < 3:
        return None
    xs = [p[0] for p in pts]
    x0, x1 = min(xs), max(xs)
    left = max((p for p in pts if p[0] <= x0 + column_px), key=lambda p: p[1])
    right = max((p for p in pts if p[0] >= x1 - column_px), key=lambda p: p[1])
    near = max(pts, key=lambda p: p[1])
    out = [projector.project(p[0], p[1]) for p in (left, near, right)]
    return None if any(o is None for o in out) else tuple((o[0], o[1]) for o in out)


def collect_views(session):
    """Vues `(objet, groupe, référence_m, boîte_m)` des caméras dotées d'une projection sol, et les
    segments de chaque identifiant local. Rend `(vues, segments, caméras, emprises)` — `segments` =
    {(caméra, track_id, image de début): image de fin} ; `emprises` = vues du DÉTOURAGE
    `(objet, classe, référence_m, gauche, proche, droite)` des détections qui portent leur contour
    (passe « Contours des objets »), pour `object_footprints`."""
    from wama_data.functions.geometry.frame_edges import bbox_edges
    from wama_data.functions.geometry.object_dimensions import CHECK_RANGE_M
    from .distance_speed import CLASS_REAL_HEIGHT_M
    from .features import effective
    from .ground_relief import flat_reach_m, relief_by_image
    from .local_tracks import REUSE_GAP_S, LocalTracks
    from .multicam_tracker import session_ground_projectors
    from .prediction_adapter import camera_geometry, ground_ego
    DF = apps.get_model('cam_analyzer', 'DetectionFrame')
    geo = camera_geometry(session)
    # la projection sol du tracking 360° (tangage de ⚑ offset_pitch_calib compris) : la référence apprise
    # est celle que le facteur corrige
    features = effective(session)
    measured_pitch = features.get('offset_pitch_calib', False)
    projectors = {p: gp for p, (gp, _pitch) in session_ground_projectors(session, geo, measured_pitch).items()}
    views, segments, footprints = [], {}, []
    relief = relief_by_image(session, geo, features)              # ⚑ ground_relief, None éteinte
    far = CHECK_RANGE_M[1]
    for cam in session.cameras.filter(position__in=list(projectors)):
        pos, gp, g = cam.position, projectors[cam.position], geo[cam.position]
        iw, ih = cam.width or 384, cam.height or 248
        tracks = LocalTracks(REUSE_GAP_S * (cam.fps or 12.0))   # en IMAGES
        frames = DF.objects.filter(camera=cam).only('frame_number', 'detections').order_by('frame_number')
        for f in frames.iterator(chunk_size=2000):
            fn = f.frame_number
            for d in (f.detections or []):
                tid = d.get('track_id')
                if tid is None or d.get('predicted') or d.get('artifact'):
                    continue
                cls = (d.get('class_name') or '').lower()
                if cls not in CLASS_REAL_HEIGHT_M:
                    continue
                start = tracks.key(tid, fn)[1]
                segments[(pos, tid, start)] = fn
                dm, bb = d.get('distance_m'), d.get('bbox')
                if dm is None or not bb or bbox_edges(bb, iw, ih, margin_px=FULL_BOX_MARGIN_PX):
                    continue
                ge = ground_ego(gp, bb, flat_reach_m(relief))
                if relief is not None and ge is not None:
                    ge = relief(ge, pos, fn, cam.fps or 12.0)
                if ge is None or ge[1] > far:
                    continue
                # même axe des deux côtés : la profondeur le long de l'axe optique (`pinhole_ego`
                # rend (latéral, distance_m × dist_scale))
                views.append(((pos, tid, start), (pos, cls), ge[1], dm * g['dist_scale']))
                if d.get('polygons'):
                    three = contour_ground_points(gp, d['polygons'])
                    if relief is not None and three is not None:
                        three = tuple(relief(p, pos, fn, cam.fps or 12.0) for p in three)
                        three = three if all(three) else None
                    if three is not None:
                        footprints.append(((pos, tid, start), cls, ge[1]) + three)
    return views, segments, sorted(projectors), footprints


def footprint_report(footprints):
    """Largeur et longueur au DÉTOURAGE (`object_footprints`), en RAPPORT seulement — jamais servies au
    placement. Mesuré le 2026-12-19 sur `4da52df3` (4722 objets) : justes en moyenne (voiture : largeur
    au coin 1,88 m, longueur à la plus grande emprise 4,45 m), mais trop dispersées objet par objet
    (largeur p10-p90 1,3-2,6 m, quand une voiture réelle tient entre 1,65 et 1,95 m), et elles ne
    décaleraient le centre que de ≈ 0,3 m (`CHAINE §[E]` 3bis). Rend le rapport global et, par caméra,
    les médianes des voitures — à LIRE, pas un étalon d'échelle : elles bougent de 20 % avec la sélection
    des objets (droite 2,18 ou 1,79 m, remesuré le 2026-12-19). Sans contour (« Contours des objets »
    non jouée) : None."""
    if not footprints:
        return None
    from wama_data.functions.geometry.object_dimensions import object_footprints
    from .prediction_adapter import CLASS_DIMS
    _dims, rep = object_footprints(footprints, CLASS_DIMS)
    rep['cars_by_camera'] = {}
    for cam in sorted({v[0][0] for v in footprints}):
        _d, r = object_footprints([v for v in footprints if v[0][0] == cam], CLASS_DIMS)
        rep['cars_by_camera'][cam] = (r['p10_p50_p90_n'] or {}).get('car')
    return rep


def measure_object_scales(session):
    """Le corps de la passe : vues → facteurs (brique pure) → contrôle loin de l'apprentissage.
    Rend `(table, rapport)` ; `table` vide et `rapport['skipped']` quand rien ne se mesure."""
    from wama_data.functions.geometry.object_dimensions import held_out_agreement, object_height_scales
    views, segments, cams, footprints = collect_views(session)
    if not cams:
        return {}, {'skipped': "aucune calibration sol : lancer « Calculs profondeur » ou un "
                               "« Tracking 360° » avec ⚑ Calibration sol auto"}
    scales, report = object_height_scales(views)
    report['footprint'] = footprint_report(footprints)
    from .ground_relief import relief_in_service
    report['on_terrain'] = relief_in_service(session)      # apprises sur les altitudes, ou sur un sol plat
    report['check_15_25m'] = held_out_agreement(views, scales)
    report['cameras'] = cams
    report['views'] = len(views)
    table = defaultdict(lambda: defaultdict(list))
    for (pos, tid, start), s in scales.items():
        table[pos][str(tid)].append([start, segments[(pos, tid, start)], s['relative']])
    report['per_camera'] = {pos: sum(len(v) for v in by_tid.values()) for pos, by_tid in table.items()}
    return {pos: dict(by_tid) for pos, by_tid in table.items()}, report


class ObjectScales:
    """Le facteur RELATIF d'une détection, d'après la table rangée par la passe. 1,0 hors table :
    un objet jamais vu de près garde la hauteur de sa classe."""

    def __init__(self, table):
        self._t = {pos: {int(tid): segs for tid, segs in (by_tid or {}).items()}
                   for pos, by_tid in (table or {}).items()}
        self.applied = 0

    def __bool__(self):
        return bool(self._t)

    def factor(self, position, track_id, frame):
        for f0, f1, k in (self._t.get(position) or {}).get(track_id, ()) if track_id is not None else ():
            if f0 <= frame <= f1:
                self.applied += 1
                return k
        return 1.0


def object_scales(session):
    """Les facteurs rangés pour cette session (vides si la passe n'a pas tourné). L'appelant décide
    de s'en servir — c'est lui qui lit ⚑ object_dimensions."""
    return ObjectScales((getattr(session, 'config', None) or {}).get('object_scales'))
