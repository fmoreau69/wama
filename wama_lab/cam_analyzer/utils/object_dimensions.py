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
fenêtre à l'autre. Un trou de plus de `SEGMENT_GAP_S` ouvre un nouvel objet — la tolérance du verrou de
chaîne du tracking 360° (4 s). L'identité inter-caméras (`global_track_id`) viendra avec la longueur et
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

#: Trou (s) au-delà duquel un même `track_id` local désigne un AUTRE objet.
SEGMENT_GAP_S = 4.0
#: Marge (px) d'une boîte « entière » : la hauteur ne vaut que si aucun bord n'est touché.
FULL_BOX_MARGIN_PX = 8.0


def collect_views(session):
    """Vues `(objet, groupe, référence_m, boîte_m)` des caméras dotées d'une projection sol, et les
    segments de chaque identifiant local. Rend `(vues, segments, caméras)` — `segments` =
    {(caméra, track_id, image de début): image de fin}."""
    from wama_data.functions.geometry.frame_edges import bbox_edges
    from wama_data.functions.geometry.object_dimensions import CHECK_RANGE_M
    from .distance_speed import CLASS_REAL_HEIGHT_M
    from .prediction_adapter import camera_geometry, ground_ego, ground_projector_for
    DF = apps.get_model('cam_analyzer', 'DetectionFrame')
    geo = camera_geometry(session)
    projectors = {p: gp for p in geo for gp in [ground_projector_for(session, p, geo[p])] if gp is not None}
    views, segments = [], {}
    far = CHECK_RANGE_M[1]
    for cam in session.cameras.filter(position__in=list(projectors)):
        pos, gp, g = cam.position, projectors[cam.position], geo[cam.position]
        iw, ih = cam.width or 384, cam.height or 248
        gap = SEGMENT_GAP_S * (cam.fps or 12.0)
        open_seg = {}   # track_id -> [début, dernière image]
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
                seg = open_seg.get(tid)
                if seg is None or fn - seg[1] > gap:
                    seg = open_seg[tid] = [fn, fn]
                seg[1] = fn
                segments[(pos, tid, seg[0])] = fn
                dm, bb = d.get('distance_m'), d.get('bbox')
                if dm is None or not bb or bbox_edges(bb, iw, ih, margin_px=FULL_BOX_MARGIN_PX):
                    continue
                ge = ground_ego(gp, bb)
                if ge is None or ge[1] > far:
                    continue
                # même axe des deux côtés : la profondeur le long de l'axe optique (`pinhole_ego`
                # rend (latéral, distance_m × dist_scale))
                views.append(((pos, tid, seg[0]), (pos, cls), ge[1], dm * g['dist_scale']))
    return views, segments, sorted(projectors)


def measure_object_scales(session):
    """Le corps de la passe : vues → facteurs (brique pure) → contrôle loin de l'apprentissage.
    Rend `(table, rapport)` ; `table` vide et `rapport['skipped']` quand rien ne se mesure."""
    from wama_data.functions.geometry.object_dimensions import held_out_agreement, object_height_scales
    views, segments, cams = collect_views(session)
    if not cams:
        return {}, {'skipped': "aucune calibration sol : lancer « Calculs profondeur » ou un "
                               "« Tracking 360° » avec ⚑ Calibration sol auto"}
    scales, report = object_height_scales(views)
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
