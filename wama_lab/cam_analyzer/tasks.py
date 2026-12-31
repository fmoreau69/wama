"""
Celery tasks for Cam Analyzer.
YOLO detection + tracking pipeline on multi-camera video sessions.
"""
import bisect
import gc
import logging
import os
import time
from typing import Optional

import cv2
import torch
from celery import shared_task
from celery.exceptions import Retry
from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections
from django.utils import timezone
from ultralytics import YOLO

from wama.common.utils.console_utils import push_console_line

logger = logging.getLogger(__name__)

# Classes COCO pouvant réellement interagir avec la navette à une intersection
# (s'insérer / attendre). Sert à écarter les faux positifs COCO (airplane,
# bird, boat…) du périmètre « véhicules d'intérêt ». Voir
# CAM_ANALYZER_DISTANCE_DESIGN.md §2.9.
ROAD_USER_CLASSES = {'person', 'bicycle', 'car', 'motorcycle', 'bus', 'truck'}


# =============================================================================
# Helpers
# =============================================================================

def _console(user_id: int, message: str) -> None:
    """Send message to WAMA console."""
    try:
        push_console_line(user_id, f"[Cam Analyzer] {message}")
        logger.info(message)
    except Exception as e:
        logger.warning(f"Failed to push console line: {e}")


def set_session_progress(session_id: str, percent: float, status_message: str = None) -> None:
    """Update session progress in cache and DB."""
    from .models import AnalysisSession
    pct = max(0.0, min(100.0, float(percent)))
    cache.set(f"cam_analyzer_progress_{session_id}", pct, timeout=3600)
    if status_message:
        cache.set(f"cam_analyzer_status_{session_id}", status_message, timeout=3600)
    AnalysisSession.objects.filter(pk=session_id).update(progress=pct)


def stop_cam_analyzer(user_id: int) -> None:
    """Set cancellation flag for a user's running analysis."""
    # TTL long (= visibility_timeout Redis) : le flag doit SURVIVRE à la fenêtre de
    # re-livraison d'une tâche crashée, sinon une tâche SAM3 re-livrée après annulation
    # ne le verrait plus expiré et se relancerait. Toute vraie relance vide le flag
    # (run_passes/start_sam3), donc il ne bloque jamais un lancement légitime.
    cache.set(f"stop_cam_analyzer_{user_id}", True, timeout=21600)


def _is_cancelled(user_id: int) -> bool:
    """Check if cancellation was requested.

    Résiste à une panne Redis transitoire (ex. redémarrage du serveur pendant
    une tâche longue) : un blip ne doit pas tuer la tâche → on suppose « non
    annulé » plutôt que de propager la ConnectionError.
    """
    try:
        return bool(cache.get(f"stop_cam_analyzer_{user_id}", False))
    except Exception:
        return False


def _extract_detections(prediction, frame_height: int) -> list:
    """
    Extract detections from a YOLO Results object.
    Returns list of dicts with bbox, class info, track_id, proximity — and `polygons`, the CONTOUR of
    the object, when the model segments (2026-12-18, Fabien : « on garde le contour des véhicules » ;
    limite n°3 de `CHAINE`, les masques étaient jetés ici). Same key and same brick as the common
    detections document (`common/utils/detections.result_mask_polygons`) ; the box stays.
    """
    from wama.common.utils import detections as dets
    detections = []
    if not prediction.boxes or len(prediction.boxes) == 0:
        return detections
    masks = getattr(getattr(prediction, 'masks', None), 'data', None)

    for i, box in enumerate(prediction.boxes):
        bbox = box.xyxy[0].cpu().numpy().tolist()
        class_id = int(box.cls)
        class_name = prediction.names.get(class_id, str(class_id))
        confidence = float(box.conf)
        track_id = int(box.id) if hasattr(box, 'id') and box.id is not None else None

        # Proximity: ratio of bbox height to frame height
        bbox_height = bbox[3] - bbox[1]
        proximity = min(1.0, bbox_height / frame_height) if frame_height > 0 else 0.0

        entry = {
            'class_id': class_id,
            'class_name': class_name,
            'confidence': round(confidence, 3),
            'bbox': [round(v, 1) for v in bbox],
            'track_id': track_id,
            'proximity': round(proximity, 3),
        }
        polygons = dets.result_mask_polygons(masks, i, bbox, prediction.orig_shape)
        if polygons:
            entry['polygons'] = polygons
        detections.append(entry)

    return detections


def _unload_model(model):
    """Release YOLO model and free GPU memory."""
    try:
        del model
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.synchronize()
            torch.cuda.empty_cache()
    except Exception:
        pass


# =============================================================================
# Temporal Segment Detection (Phase 3)
# =============================================================================

def _merge_segments(segments, merge_gap: float = 1.0):
    """Merge segments that are closer than merge_gap seconds."""
    if len(segments) < 2:
        return segments

    merged = [segments[0]]
    for seg in segments[1:]:
        prev = merged[-1]
        if seg.start_time - prev.end_time <= merge_gap:
            # Merge: extend end_time, combine metadata
            prev.end_time = seg.end_time
            pm = prev.metadata
            sm = seg.metadata
            pm['max_proximity'] = max(pm.get('max_proximity', 0), sm.get('max_proximity', 0))
            # Weighted average proximity
            prev_dur = prev.end_time - prev.start_time
            seg_dur = seg.end_time - seg.start_time
            if prev_dur + seg_dur > 0:
                pm['avg_proximity'] = round(
                    (pm.get('avg_proximity', 0) * prev_dur + sm.get('avg_proximity', 0) * seg_dur)
                    / (prev_dur + seg_dur), 3)
        else:
            merged.append(seg)
    return merged


def _detect_close_following(session, camera, frames,
                            proximity_threshold=0.4, min_duration=2.0, merge_gap=1.0):
    """
    Detect close-following segments: sustained high proximity on a camera.
    Primarily relevant for rear camera but applied to all.
    """
    from .models import TemporalSegment

    segments = []
    current_start = None
    current_max_prox = 0.0
    prox_sum = 0.0
    prox_count = 0
    dominant_classes = {}

    for frame in frames:
        max_prox = max((d.get('proximity', 0) for d in frame.detections), default=0)

        if max_prox >= proximity_threshold:
            if current_start is None:
                current_start = frame.timestamp
            current_max_prox = max(current_max_prox, max_prox)
            prox_sum += max_prox
            prox_count += 1
            for d in frame.detections:
                if d.get('proximity', 0) >= proximity_threshold:
                    cls = d.get('class_name', 'unknown')
                    dominant_classes[cls] = dominant_classes.get(cls, 0) + 1
        else:
            if current_start is not None:
                duration = frame.timestamp - current_start
                if duration >= min_duration:
                    segments.append(TemporalSegment(
                        session=session, camera=camera,
                        segment_type='close_following',
                        start_time=round(current_start, 2),
                        end_time=round(frame.timestamp, 2),
                        metadata={
                            'max_proximity': round(current_max_prox, 3),
                            'avg_proximity': round(prox_sum / prox_count, 3) if prox_count else 0,
                            'dominant_class': max(dominant_classes, key=dominant_classes.get) if dominant_classes else '',
                        }
                    ))
            current_start = None
            current_max_prox = 0.0
            prox_sum = 0.0
            prox_count = 0
            dominant_classes = {}

    # Handle segment still open at end of video
    if current_start is not None and frames:
        last_ts = frames[len(frames) - 1].timestamp if hasattr(frames, '__getitem__') else current_start
        duration = last_ts - current_start
        if duration >= min_duration:
            segments.append(TemporalSegment(
                session=session, camera=camera,
                segment_type='close_following',
                start_time=round(current_start, 2),
                end_time=round(last_ts, 2),
                metadata={
                    'max_proximity': round(current_max_prox, 3),
                    'avg_proximity': round(prox_sum / prox_count, 3) if prox_count else 0,
                    'dominant_class': max(dominant_classes, key=dominant_classes.get) if dominant_classes else '',
                }
            ))

    return _merge_segments(segments, merge_gap)


def _local_tracks(session):
    """Le suivi des numéros de piste d'UNE caméra (`utils/local_tracks`), selon ⚑ split_reused_track_ids."""
    from .utils.features import enabled
    from .utils.local_tracks import LocalTracks
    return LocalTracks(split=enabled(session, 'split_reused_track_ids'))


def _track_kinematics(session):
    """La vitesse relative et le TTC des pistes d'UNE caméra (`utils/distance_speed`), selon la même bascule."""
    from .utils.distance_speed import TrackKinematics
    from .utils.features import enabled
    return TrackKinematics(split=enabled(session, 'split_reused_track_ids'))


def _detect_overtaking(session, camera, frames,
                       min_duration=1.0, min_proximity=0.15):
    """
    Detect overtaking segments: a tracked object traverses horizontally
    across left or right cameras.
    """
    from .models import TemporalSegment

    if camera.position not in ('left', 'right'):
        return []

    frame_width = camera.width or 1920

    # Track horizontal positions by vehicle: a reused track number is another one
    local = _local_tracks(session)
    tracks = {}  # (track_id, first seen) -> [(timestamp, x_center, class_name, proximity)]
    for frame in frames:
        for d in frame.detections:
            tid = d.get('track_id')
            if tid is None:
                continue
            bbox = d.get('bbox', [0, 0, 0, 0])
            x_center = (bbox[0] + bbox[2]) / 2.0
            tracks.setdefault(local.key(tid, frame.timestamp), []).append((
                frame.timestamp,
                x_center,
                d.get('class_name', 'unknown'),
                d.get('proximity', 0),
            ))

    segments = []
    for (tid, _), points in tracks.items():
        if len(points) < 2:
            continue

        duration = points[-1][0] - points[0][0]
        if duration < min_duration:
            continue

        max_prox = max(p[3] for p in points)
        if max_prox < min_proximity:
            continue

        # Check horizontal traversal: x-center range > 50% of frame width
        x_values = [p[1] for p in points]
        x_range = max(x_values) - min(x_values)
        if x_range < frame_width * 0.5:
            continue

        # Determine direction
        x_start = points[0][1]
        x_end = points[-1][1]
        direction = 'left_to_right' if x_end > x_start else 'right_to_left'

        # Most common class
        class_counts = {}
        for p in points:
            class_counts[p[2]] = class_counts.get(p[2], 0) + 1
        dominant_class = max(class_counts, key=class_counts.get)

        segments.append(TemporalSegment(
            session=session, camera=camera,
            segment_type='overtaking',
            start_time=round(points[0][0], 2),
            end_time=round(points[-1][0], 2),
            metadata={
                'track_id': tid,
                'direction': direction,
                'class_name': dominant_class,
                'max_proximity': round(max_prox, 3),
            }
        ))

    return segments


def _detect_crossing(session, camera, frames,
                     min_lateral_ratio=0.3, min_duration=0.5, max_duration=10.0):
    """
    Detect crossing segments: pedestrians/cyclists traversing laterally
    in front camera view.
    """
    from .models import TemporalSegment

    if camera.position != 'front':
        return []

    crossing_classes = {'person', 'bicycle', 'pedestrian'}
    frame_width = camera.width or 1920

    # Track lateral positions by vehicle: a reused track number is another one
    local = _local_tracks(session)
    tracks = {}  # (track_id, first seen) -> [(timestamp, x_center, class_name)]
    for frame in frames:
        for d in frame.detections:
            cls = d.get('class_name', '').lower()
            if cls not in crossing_classes:
                continue
            tid = d.get('track_id')
            if tid is None:
                continue
            bbox = d.get('bbox', [0, 0, 0, 0])
            x_center = (bbox[0] + bbox[2]) / 2.0
            tracks.setdefault(local.key(tid, frame.timestamp), []).append((
                frame.timestamp, x_center, d.get('class_name', 'unknown')
            ))

    segments = []
    for (tid, _), points in tracks.items():
        if len(points) < 2:
            continue

        duration = points[-1][0] - points[0][0]
        if duration < min_duration or duration > max_duration:
            continue

        # Check lateral traversal
        x_values = [p[1] for p in points]
        x_range = max(x_values) - min(x_values)
        if x_range < frame_width * min_lateral_ratio:
            continue

        segments.append(TemporalSegment(
            session=session, camera=camera,
            segment_type='crossing',
            start_time=round(points[0][0], 2),
            end_time=round(points[-1][0], 2),
            metadata={
                'track_id': tid,
                'class_name': points[0][2],
            }
        ))

    return segments


def _detect_intersection_insertion(session, camera, frames):
    """
    Detect vehicle insertions at intersections in front of the shuttle.

    Uses IntersectionAnalyzer with:
    - profile.intersections : known GPS coordinates of intersections
    - session.gps_track     : shuttle GPS telemetry (extracted from RTMaps or API CSV)
    - camera.position       : only 'front' camera is analyzed
    """
    if camera.position != 'front':
        return []

    from .models import TemporalSegment

    profile = session.profile
    if not profile:
        return []

    intersections = profile.intersections or []
    from .utils.ego_pose import gps_fixes
    gps_track = gps_fixes(session)

    if not intersections:
        logger.info("[intersection] No intersections configured in profile, skipping")
        return []

    if not gps_track:
        logger.info("[intersection] No GPS track in session, skipping")
        return []

    from .utils.intersection_analyzer import IntersectionAnalyzer

    analyzer = IntersectionAnalyzer(
        intersections=intersections,
        gps_track=gps_track,
        fps=camera.fps or 12.0,
        frame_height=camera.height or 250,
    )

    windows = analyzer.find_intersection_windows()
    if not windows:
        logger.info("[intersection] No intersection windows in GPS track")
        return []

    segments = []
    for window in windows:
        t_in = window['t_enter']
        t_out = window['t_exit']
        window_frames = [f for f in frames if t_in <= f.timestamp <= t_out]

        if not window_frames:
            continue

        results = analyzer.analyze_window(window, window_frames, _local_tracks(session))
        for r in results:
            # ── Pertinence : véhicule d'intérêt aux intersections ────────
            # Ne sont « d'intérêt » que les usagers de la route qui INTERAGISSENT
            # avec la navette (s'insèrent devant / attendent son passage). Les
            # 'turn' (traversée/virage sans interaction) et les faux positifs
            # COCO (airplane/bird…) sont tagués of_interest=False → masqués par
            # défaut dans le rapport (source du « trop de lignes »). Tag non
            # destructif : rien n'est supprimé, le frontend peut tout afficher.
            meta = dict(r.get('metadata') or {})
            event_type = meta.get('event_type')
            vclass = (meta.get('vehicle_class') or '').lower()
            meta['of_interest'] = bool(
                event_type in ('insertion', 'wait')
                and vclass in ROAD_USER_CLASSES
            )
            segments.append(TemporalSegment(
                session=session,
                camera=camera,
                segment_type=r['type'],    # 'insertion_front' | 'intersection_stop'
                start_time=r['start'],
                end_time=r['end'],
                metadata=meta,
            ))

    _n_interest = sum(1 for s in segments if s.metadata.get('of_interest'))
    logger.info(f"[intersection] {len(segments)} segments detected across {len(windows)} windows "
                f"({_n_interest} of interest)")
    return segments


def _compute_lane_events(camera, intersection_windows):
    """
    Phase 3 — scan a camera's DetectionFrame rows in chronological order and
    emit one LaneEvent per (vehicle, lane_id) contiguous span. A vehicle is a
    track number until it disappears (`utils/local_tracks`): the number alone
    chained the next vehicle to it, minutes later — 7 235 s for one event.

    Reads detections that were tagged with `lane_id` + `in_shuttle_lane`
    during the YOLO loop (Phase 2). Untagged detections (no track_id, no
    lane_id, or class is sam3_marking/road_mask) are skipped.
    """
    from .models import DetectionFrame, LaneEvent

    LaneEvent.objects.filter(camera=camera).delete()

    # active[(track_id, first seen)] = {lane_id, in_shuttle_lane, t_enter, last_t, class_name}
    active: dict = {}
    events: list = []
    local = _local_tracks(camera.session)

    def _close(track_id: int, cur: dict):
        events.append(LaneEvent(
            camera=camera,
            track_id=track_id,
            lane_id=cur['lane_id'],
            in_shuttle_lane=cur['in_shuttle_lane'],
            t_enter=cur['t_enter'],
            t_exit=cur['last_t'],
            class_name=cur['class_name'],
            intersection_window_idx=_window_idx_for(
                (cur['t_enter'] + cur['last_t']) / 2.0, intersection_windows
            ),
        ))

    for frame in DetectionFrame.objects.filter(camera=camera).only(
        'frame_number', 'timestamp', 'detections'
    ).order_by('frame_number').iterator(chunk_size=2000):
        ts = frame.timestamp
        for det in (frame.detections or []):
            track_id = det.get('track_id')
            lane_id = det.get('lane_id')
            if track_id is None:
                continue
            vehicle = local.key(track_id, ts)   # vu, même sans voie : sa présence ne s'interrompt pas
            if lane_id is None or lane_id < 0:
                continue
            in_lane = bool(det.get('in_shuttle_lane', False))
            cls_name = det.get('class_name', '')

            cur = active.get(vehicle)
            if cur is None:
                active[vehicle] = {
                    'lane_id': lane_id,
                    'in_shuttle_lane': in_lane,
                    't_enter': ts,
                    'last_t': ts,
                    'class_name': cls_name,
                }
                continue
            if cur['lane_id'] != lane_id:
                _close(track_id, cur)
                active[vehicle] = {
                    'lane_id': lane_id,
                    'in_shuttle_lane': in_lane,
                    't_enter': ts,
                    'last_t': ts,
                    'class_name': cls_name,
                }
            else:
                cur['last_t'] = ts

    for (track_id, _), cur in active.items():
        _close(track_id, cur)

    if events:
        LaneEvent.objects.bulk_create(events, batch_size=500)
    return len(events)


def _gps_speed_at(timestamp: float, gps_track: list) -> Optional[float]:
    """Return the shuttle's speed (km/h) at a given timestamp via nearest GPS sample."""
    if not gps_track:
        return None
    # Binary search would be cleaner; the track is small so linear is fine.
    best = min(gps_track, key=lambda g: abs(g.get('ts', 0) - timestamp))
    return best.get('speed_kmh')


def _compute_conflict_events(session, intersection_windows):
    """
    Phase 5 — for each LaneEvent in the shuttle lane that overlaps an
    intersection window, scan the corresponding DetectionFrames to compute:
      - min_distance_m / min_ttc_s during the span
      - delta_t_s : signed time-of-arrival difference between shuttle and
        object at the intersection centre (positive = shuttle first)
      - conflict_type heuristic
      - severity {'info' | 'warn' | 'critical'} from min_ttc_s + min_dist
    """
    from .models import ConflictEvent, DetectionFrame, LaneEvent

    ConflictEvent.objects.filter(session=session).delete()

    lane_events = LaneEvent.objects.filter(
        camera__session=session, in_shuttle_lane=True
    ).select_related('camera')
    if not lane_events.exists():
        return 0

    from .utils.ego_pose import gps_fixes
    gps_track = gps_fixes(session)
    conflicts = []

    for le in lane_events:
        # Only build a conflict for spans intersecting an intersection window
        if le.intersection_window_idx < 0:
            continue
        win = intersection_windows[le.intersection_window_idx] \
            if le.intersection_window_idx < len(intersection_windows) else None
        if not win:
            continue

        # Collect kinematics for this track over the lane-event span
        frames = DetectionFrame.objects.filter(
            camera=le.camera,
            timestamp__gte=le.t_enter,
            timestamp__lte=le.t_exit,
        ).only('timestamp', 'detections').order_by('frame_number')

        min_dist = None
        min_ttc = None
        last_dist = None
        last_speed_kmh = None
        for f in frames.iterator(chunk_size=500):
            for d in (f.detections or []):
                if d.get('track_id') != le.track_id:
                    continue
                dm = d.get('distance_m')
                if dm is not None:
                    if min_dist is None or dm < min_dist:
                        min_dist = dm
                    last_dist = dm
                ttc = d.get('ttc_s')
                if ttc is not None and (min_ttc is None or ttc < min_ttc):
                    min_ttc = ttc
                rs = d.get('relative_speed_kmh')
                if rs is not None:
                    last_speed_kmh = rs

        if min_dist is None and min_ttc is None:
            continue

        # delta_t : shuttle's t_closest minus the object's estimated arrival
        # at the intersection centre. Positive means shuttle arrives first.
        delta_t = None
        navette_first = None
        t_closest = win.get('t_closest', (win.get('t_enter', 0) + win.get('t_exit', 0)) / 2)
        if last_dist is not None and last_speed_kmh is not None and last_speed_kmh > 0.5:
            # last_speed_kmh > 0 means object approaching (closing distance)
            v_mps = last_speed_kmh / 3.6
            t_obj_arrival = le.t_exit + (last_dist / v_mps) if v_mps > 0 else None
            if t_obj_arrival is not None:
                delta_t = round(t_closest - t_obj_arrival, 2)
                navette_first = delta_t < 0  # shuttle arrives at t_closest BEFORE object

        # Severity heuristic
        severity = 'info'
        if min_ttc is not None and min_ttc < 3:
            severity = 'critical'
        elif (min_ttc is not None and min_ttc < 6) or (min_dist is not None and min_dist < 5):
            severity = 'warn'

        # Conflict type heuristic
        ctype = ConflictEvent.ConflictType.SAME_LANE_AHEAD
        if last_speed_kmh is not None and last_speed_kmh > 5:
            ctype = ConflictEvent.ConflictType.APPROACHING_FRONT

        conflicts.append(ConflictEvent(
            session=session,
            camera=le.camera,
            track_id=le.track_id,
            class_name=le.class_name,
            intersection_window_idx=le.intersection_window_idx,
            conflict_type=ctype,
            navette_passed_first=navette_first,
            delta_t_s=delta_t,
            min_distance_m=round(min_dist, 2) if min_dist is not None else None,
            min_ttc_s=round(min_ttc, 2) if min_ttc is not None else None,
            t_start=le.t_enter,
            t_end=le.t_exit,
            severity=severity,
        ))

    if conflicts:
        ConflictEvent.objects.bulk_create(conflicts, batch_size=500)
    return len(conflicts)


def _window_idx_for(t: float, intersection_windows: list) -> int:
    for idx, w in enumerate(intersection_windows or []):
        if w.get('t_enter', 0) <= t <= w.get('t_exit', 0):
            return idx
    return -1


def detect_temporal_segments(session):
    """Detect all temporal segments from DetectionFrame data.

    The segment detection logic branches on the profile's report_type:
    - 'proximity_overtaking' : suivi rapproché, dépassements, croisements (existant)
    - 'intersection_insertion' : insertions aux intersections devant la navette
    """
    from .models import TemporalSegment, DetectionFrame

    TemporalSegment.objects.filter(session=session).delete()

    profile = session.profile
    report_type = profile.report_type if profile else 'proximity_overtaking'

    segments = []
    for camera in session.cameras.all():
        frames = list(DetectionFrame.objects.filter(camera=camera).order_by('frame_number'))
        if not frames:
            continue

        if report_type == 'proximity_overtaking':
            segments += _detect_close_following(session, camera, frames)
            segments += _detect_overtaking(session, camera, frames)
            segments += _detect_crossing(session, camera, frames)
        elif report_type == 'intersection_insertion':
            segments += _detect_intersection_insertion(session, camera, frames)

    if segments:
        TemporalSegment.objects.bulk_create(segments)
    return len(segments)


# =============================================================================
# Main Celery Task
# =============================================================================

def _await_road_model(task, session, profile) -> None:
    """Le modèle route du profil est YOLOPv2 et il manque : la ROUTE du model manager l'installe
    (`model_readiness.ensure_installed`, ligne `YOLOPV2_KEY`), la session le dit et la tâche est
    RE-LIVRÉE quand l'installation a pu avancer — elle ne tourne plus « sans les voies » sur un
    fichier absent. Un autre chemin de profil (un modèle route choisi à la main) n'est pas touché."""
    from wama.model_manager.services.model_registry import (
        YOLOPV2_FILES, YOLOPV2_KEY, yolopv2_folder,
    )
    raw = getattr(profile, 'road_model_path', '') or ''
    if not raw:
        return
    path = raw if os.path.isabs(raw) else os.path.join(settings.BASE_DIR, raw)
    declared = str(yolopv2_folder() / YOLOPV2_FILES[0]['path'])
    if os.path.normpath(path) != os.path.normpath(declared) or os.path.exists(path):
        return
    from wama.common.utils.model_readiness import ensure_installed
    from wama.common.utils.task_skeleton import ServiceNotReady, redeliver_later
    try:
        ensure_installed(YOLOPV2_KEY, user=session.user, via='cam_analyzer',
                         console=lambda m: _console(session.user_id, m),
                         redelivered=bool(task.request.retries))
    except ServiceNotReady as wait:
        set_session_progress(str(session.pk), 1, str(wait))
        redeliver_later(task, wait)


def annotated_video_name(session, position) -> str:
    """Nom du fichier de la vidéo annotée d'une caméra. L'identifiant en fait partie : le nom seul, coupé à 30
    caractères, est le même pour une session et sa copie, et redétecter sur la copie réécrivait la vidéo de
    l'originale (2026-12-30)."""
    name = (session.name or '').replace(' ', '_')[:30]
    return '_'.join(part for part in (name, str(session.id)[:8], position, 'annotated.avi') if part)


@shared_task(bind=True)
def process_session_task(self, session_id: str, force_rerun: bool = False,
                         chain_sam3: bool = True, positions: list = None,
                         completion_scope: str = None):
    """
    Process a cam analyzer session:
    - Load YOLO model from profile

    `completion_scope` ('full' | 'windows') : mode COMPLÉTION (étape 2 analyse
    incrémentale) — n'analyse QUE les tranches du scope demandé absentes du registre
    de couverture (`utils/coverage.py`). Ne wipe jamais, ne skip pas les caméras déjà
    partiellement analysées, ne génère pas de vidéo annotée. Les coutures entre
    tranches sont réparées ensuite par le tracking 360° (« Calculer les indicateurs »).
    - Run tracking on each camera's video
    - Store DetectionFrame records
    - Generate annotated output videos
    - Compute results_summary

    Args:
        session_id: AnalysisSession.id (UUID string)
        force_rerun: When True, existing DetectionFrames for each camera are
            wiped and re-computed. When False (default), cameras that already
            have DetectionFrames are skipped (Proposition B — skip-if-done).
    """
    close_old_connections()

    from .models import AnalysisSession, DetectionFrame

    model = None
    start_time = time.time()

    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        user_id = session.user_id
        profile = session.profile

        # Idempotency guard: if Redis redelivered the task after success
        # (visibility_timeout < runtime), bail out instead of re-running and
        # tripping the (camera, frame_number) UNIQUE constraint.
        if session.status == AnalysisSession.Status.COMPLETED:
            logger.info(
                f"[cam_analyzer] Session {session_id} already COMPLETED — "
                f"skipping redelivered task"
            )
            return {'already_completed': str(session_id)}

        if not profile:
            raise ValueError("Aucun profil d'analyse assigné à la session")

        _console(user_id, f"Démarrage de l'analyse : {session.name}")

        # Check cancellation
        if _is_cancelled(user_id):
            cache.delete(f"stop_cam_analyzer_{user_id}")
            session.status = AnalysisSession.Status.FAILED
            session.error_message = "Annulé par l'utilisateur"
            session.save()
            return {'cancelled': session_id}

        # Update status
        session.status = AnalysisSession.Status.PROCESSING
        session.started_at = timezone.now()
        session.save(update_fields=['status', 'started_at'])

        # Le modèle route du profil (YOLOPv2) absent : la ROUTE l'installe et l'analyse ATTEND,
        # avant de toucher quoi que ce soit (2026-10-16, décision de Fabien).
        _await_road_model(self, session, profile)

        # Cleanup derived events from a previous run (LaneEvent / ConflictEvent).
        # DetectionFrames are deleted per-camera further down. We do this at the
        # session level to invalidate stale event rows that pointed to about-to-
        # be-deleted DetectionFrames.
        from .models import LaneEvent, ConflictEvent
        _le_count = LaneEvent.objects.filter(camera__session=session).count()
        _ce_count = ConflictEvent.objects.filter(session=session).count()
        if _le_count or _ce_count:
            LaneEvent.objects.filter(camera__session=session).delete()
            ConflictEvent.objects.filter(session=session).delete()
            _console(session.user_id,
                     f"Nettoyage : {_le_count} LaneEvent et {_ce_count} ConflictEvent "
                     f"d'un run précédent supprimés")

        # Pipeline tracking — pass_tracking helpers. Per-camera passes
        # (yolo_detect, yolopv2_lanes) are registered INSIDE the camera
        # loop (Proposition A). Session-wide passes (intersection_windows,
        # temporal_segments, conflicts) are registered around their own
        # computers below.
        from .utils.pass_tracking import (
            mark_started, mark_completed, mark_failed,
        )
        # Capacité DÉCLARÉE du profil (modèle route présent), PAS le type de rapport :
        # les calculs sont génériques, seule la SORTIE du rapport diffère (doctrine
        # 2026-07-18). Le rapport dépassements a besoin des voies (attribution de voie)
        # autant que celui des intersections.
        _has_yolopv2 = (
            profile.road_model_path
            and 'yolopv2' in os.path.basename(profile.road_model_path).lower()
        )
        # SAM3 markings run as a SEPARATE chained Celery task at the end of
        # this one, NOT inline in the YOLO loop. Avoids loading YOLO +
        # YOLOPv2 + SAM3 in VRAM simultaneously (TDR/BSOD on RTX 4090 24GB).
        # The SAM3 pass is registered by analyze_sam3_only_task itself.
        _sam3_enabled = bool(getattr(profile, 'sam3_markings_enabled', False))

        set_session_progress(session_id, 2, "Chargement du modèle...")

        # =====================================================================
        # Load YOLO model
        # =====================================================================
        model_path = profile.model_path
        if not os.path.isabs(model_path):
            model_path = os.path.join(settings.BASE_DIR, model_path)

        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Modèle introuvable : {model_path}")

        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        _console(user_id, f"Chargement modèle : {os.path.basename(model_path)} ({device})")

        model = YOLO(model_path)
        class_names = {i: name.lower() for i, name in model.names.items()}

        # Resolve target class indices
        target_classes = profile.target_classes or []
        if target_classes and isinstance(target_classes[0], int):
            target_indices = target_classes
        else:
            # String class names → indices
            target_lower = [str(c).lower() for c in target_classes]
            target_indices = [i for i, name in class_names.items() if name in target_lower]

        _console(user_id, f"Classes cibles : {[class_names.get(i, i) for i in target_indices]}")

        set_session_progress(session_id, 5, "Modèle chargé")

        # =====================================================================
        # Process each camera
        # =====================================================================
        # Filter to the profile's analysed positions; lateral views can be
        # extracted purely for visualisation without paying the YOLO cost.
        analyzed_positions = list(getattr(profile, 'analyzed_positions', []) or [])
        if not analyzed_positions:
            analyzed_positions = ['front', 'rear']
        # Restriction optionnelle : relance CIBLÉE (ex. yolopv2 sur front seule) → ne
        # traiter qu'un sous-ensemble, sans relancer les autres vues (left/right…).
        if positions:
            analyzed_positions = [p for p in analyzed_positions if p in positions]

        all_cameras = list(session.cameras.all().order_by('position'))
        cameras = [c for c in all_cameras if c.position in analyzed_positions]
        skipped_positions = sorted(set(c.position for c in all_cameras) - set(analyzed_positions))
        num_cameras = len(cameras)

        if skipped_positions:
            _console(
                user_id,
                f"Vues en lecture seule (non analysées) : {', '.join(skipped_positions)}"
            )

        if num_cameras == 0:
            raise ValueError("Aucune caméra dans la session")

        summary = {
            'total_frames': 0,
            'cameras_processed': 0,
            'detections_total': 0,
            'by_class': {},
            'by_camera': {},
            'annotated_videos': {},
            'max_proximity': 0.0,
        }

        # ── Pre-compute intersection windows (for YOLO + SAM3 temporal gating) ──
        # Used by:
        #   - YOLO main loop (skip frames outside windows when restrict_to_intersection_windows)
        #   - SAM3 road markings (always gated to windows)
        # Persisted on session.intersection_windows for the frontend timeline.
        from .utils.window_recompute import recompute_intersection_windows
        _intersection_windows = recompute_intersection_windows(session, profile)
        _restrict_to_windows = False
        if _intersection_windows:
            _restrict_to_windows = bool(getattr(profile, 'restrict_to_intersection_windows', True))
            _console(
                user_id,
                f"Intersections : {len(_intersection_windows)} fenêtre(s) pré-calculée(s)"
                + (" — analyse restreinte aux fenêtres" if _restrict_to_windows else "")
            )

        for cam_idx, camera in enumerate(cameras):
            if _is_cancelled(user_id):
                raise InterruptedError("Annulé par l'utilisateur")

            cam_progress_start = 5 + (cam_idx / num_cameras) * 85
            cam_progress_end = 5 + ((cam_idx + 1) / num_cameras) * 85

            position = camera.position
            video_path = camera.video_file.path

            _console(user_id, f"Caméra {camera.get_position_display()} ({cam_idx + 1}/{num_cameras})")

            if not os.path.exists(video_path):
                _console(user_id, f"ERREUR: Fichier vidéo introuvable : {video_path}")
                continue

            # Get video metadata
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                _console(user_id, f"ERREUR: Impossible d'ouvrir la vidéo")
                continue

            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()

            _console(user_id, f"  {total_frames} frames, {fps:.1f} fps, {width}x{height}")

            # Proposition B — Skip-if-done check per camera.
            # When the camera already has DetectionFrames from a previous run,
            # skip it (preserves partial analyses across cancel/restart cycles).
            # force_rerun=True wipes existing data and re-computes.
            _prev_count = DetectionFrame.objects.filter(camera=camera).count()
            # En COMPLÉTION, une caméra déjà (partiellement) analysée n'est ni skippée
            # ni wipée : on ne traite que les tranches manquantes (voir plus bas).
            if _prev_count and not force_rerun and not completion_scope:
                _console(user_id,
                         f"  Caméra {position} déjà analysée ({_prev_count} DetectionFrames). "
                         f"Skip — utiliser 'Tout relancer' pour forcer une nouvelle passe.")
                summary['cameras_processed'] += 1  # counted as done for the summary
                summary['by_camera'][position] = summary['by_camera'].get(position, {})
                summary['by_camera'][position]['frames_existing'] = _prev_count
                continue
            elif _prev_count and force_rerun:
                DetectionFrame.objects.filter(camera=camera).delete()
                # Le wipe invalide la couverture consignée pour cette caméra (registre
                # d'analyse incrémentale) — elle sera re-consignée en fin de passe.
                try:
                    from .utils.coverage import reset_coverage
                    reset_coverage(session, position)
                except Exception:
                    logger.warning('reset_coverage failed (non-blocking)', exc_info=True)
                _console(user_id,
                         f"  Force rerun : {_prev_count} DetectionFrame d'un run précédent supprimée(s)")

            # Proposition A — per-camera pass tracking. YOLO and YOLOPv2 are
            # registered against this specific camera so the UI can show
            # "front: ✅ / rear: ⏵ in progress".
            mark_started(session, 'yolo_detect', profile, camera=camera)
            if _has_yolopv2:
                mark_started(session, 'yolopv2_lanes', profile, camera=camera)

            set_session_progress(session_id, cam_progress_start,
                                 f"Analyse caméra {position} ({cam_idx + 1}/{num_cameras})...")

            # ─── Road segmenter (intersection_insertion + front only) ─────────
            # Log explicitly which branch we take, including the "skipped"
            # cases — otherwise it's invisible from the worker output why no
            # road_mask is being produced.
            road_segmenter = None
            _road_path_raw = getattr(profile, 'road_model_path', '') or ''
            # (b) Portée yolopv2 : vue avant seule par défaut (léger/stable) ; les 4 vues
            # seulement si profile.yolopv2_all_views (Phase C 360° : voies latérales pour
            # calibrer les côtés). L'aval (événements de voie/insertion) reste front-only.
            _yolopv2_here = (position == 'front') or getattr(profile, 'yolopv2_all_views', False)
            if not _yolopv2_here:
                pass  # yolopv2 désactivé sur cette vue (front-only)
            # Doctrine 2026-07-18 : la segmentation route est un calcul GÉNÉRIQUE gouverné
            # par la capacité du profil (road_model_path), pas par le type de rapport —
            # le rapport dépassements a autant besoin des voies que les intersections.
            elif not _road_path_raw:
                _console(user_id, "  road_segmenter ignoré (road_model_path vide dans le profil)")
            else:
                road_model_path = _road_path_raw
                if not os.path.isabs(road_model_path):
                    road_model_path = os.path.join(settings.BASE_DIR, road_model_path)
                if os.path.exists(road_model_path):
                    # Dispatch on filename: yolopv2.pt is a TorchScript multi-task
                    # model, not an ultralytics checkpoint — needs its own loader.
                    fname = os.path.basename(road_model_path).lower()
                    if 'yolopv2' in fname:
                        try:
                            from .utils.yolopv2_segmenter import YOLOPv2RoadSegmenter
                            road_segmenter = YOLOPv2RoadSegmenter(road_model_path, device=device)
                            road_segmenter.load()
                            _console(user_id, f"  Segmenteur YOLOPv2 chargé: {os.path.basename(road_model_path)}")
                        except Exception as _yp_err:
                            _console(user_id, f"  ERREUR chargement YOLOPv2: {_yp_err}")
                            road_segmenter = None
                    else:
                        try:
                            from .utils.road_segmenter import RoadSegmenter
                            road_segmenter = RoadSegmenter(road_model_path, device=device)
                            road_segmenter.load()
                            _console(user_id, f"  Segmenteur routier (ultralytics) chargé: {os.path.basename(road_model_path)}")
                        except Exception as _rs_err:
                            _console(user_id, f"  ERREUR chargement RoadSegmenter: {_rs_err}")
                            road_segmenter = None
                else:
                    _console(user_id,
                             f"  AVERTISSEMENT: road_model_path introuvable sur disque: {road_model_path}")

            # SAM3 is intentionally NOT run here — see comment at the start of
            # process_session_task. It runs as a chained task
            # (analyze_sam3_only_task) after YOLO + YOLOPv2 have unloaded, so
            # VRAM is fresh when SAM3's ~8GB model loads. The inline block that
            # remained here could never run and named an undefined variable
            # (CHANGELOG G2) — removed 2026-09-27.

            # Setup annotated video writer
            from wama.common.utils.media_paths import app_media_dir
            output_dir = os.path.join(settings.MEDIA_ROOT,
                                      app_media_dir('cam_analyzer', user_id, 'output'))
            os.makedirs(output_dir, exist_ok=True)

            output_path = os.path.join(output_dir, annotated_video_name(session, position))

            if completion_scope:
                # Complétion : PAS de vidéo annotée incrémentale (design §complétion :
                # patcher un .avi existant coûte plus qu'il ne rapporte — l'overlay live
                # du player couvre les tranches complétées ; l'export se régénère à la
                # demande par une ré-analyse complète).
                vid_writer = None
            else:
                vid_writer = cv2.VideoWriter(
                    output_path,
                    cv2.VideoWriter_fourcc(*'MJPG'),
                    fps,
                    (width, height),
                    True
                )

                if not vid_writer.isOpened():
                    _console(user_id, f"  AVERTISSEMENT: Impossible de créer la vidéo annotée")
                    vid_writer = None

            # =================================================================
            # Run YOLO tracking
            # =================================================================
            # Inférence à conf=0.10 fixe (storage exhaustif), filtrage par
            # profile.confidence + target_classes au read time. Permet
            # d'ajouter des classes / monter le seuil sans re-run YOLO.
            # Voir ROADMAP §9.2.bis (décision A, 2026-05-07).
            _STORAGE_CONF = 0.10
            _imgsz = ((max(width, height) + 31) // 32) * 32
            _track_base = {
                'device': device,
                'imgsz': _imgsz,
                'conf': _STORAGE_CONF,
                'iou': profile.iou_threshold,
                'classes': None,  # store all classes; filter at read time
                'verbose': False,
            }
            if profile.task_type == 'segment':
                _track_base['task'] = 'segment'
                _track_base['retina_masks'] = True

            # ── Window-restricted iteration vs full-video streaming ───────
            # When restrict_to_windows is on, we seek cv2.VideoCapture to
            # each window's f_start and run model.track() on single frames
            # with persist=True. This skips inference entirely on the ~80%
            # of frames outside any intersection window (the legacy path
            # ran inference on 100k frames and skipped only post-processing
            # — wasting most of the GPU time).
            #
            # Tracker behaviour : persist=False on the FIRST frame of each
            # window resets BoTSORT, so track_ids are window-local. This is
            # correct semantically — no object survives between two
            # intersections separated by minutes, and lane/conflict events
            # are per-window anyway.
            _use_window_iter = bool(_restrict_to_windows and _intersection_windows)

            # Fenêtres → plages d'images fusionnées : `utils/window_clips` (sorti d'ici le
            # 2026-10-12, partagé avec l'anonymisation pour l'affichage).
            from .utils.window_clips import (extract_clip, merge_frame_ranges as _merge_ranges,
                                             window_frame_ranges)

            _frame_ranges = []
            if _use_window_iter:
                # les fenêtres qui tombent dans la vidéo (le compte de la ligne console)
                _raw_ranges = [w for w in _intersection_windows
                               if max(0, int(w['t_enter'] * fps))
                               <= min(total_frames - 1, int(w['t_exit'] * fps))]
                _frame_ranges = window_frame_ranges(_intersection_windows, fps, total_frames)
                _total_processing_frames = sum(fe - fs + 1 for fs, fe in _frame_ranges)
                _merged_note = (
                    f" (fusionnées en {len(_frame_ranges)} segments contigus)"
                    if len(_frame_ranges) != len(_raw_ranges) else ""
                )
                _console(user_id,
                         f"  Tracking YOLO démarré — mode fenêtres ({len(_intersection_windows)} "
                         f"fenêtres{_merged_note}, ~{_total_processing_frames} frames à analyser "
                         f"sur {total_frames} total → skip ~"
                         f"{(1 - _total_processing_frames / max(total_frames,1)) * 100:.0f}%)")
            else:
                _total_processing_frames = total_frames
                _console(user_id,
                         f"  Tracking YOLO démarré — mode complet ({total_frames} frames)")

            # ── Mode COMPLÉTION : n'analyser QUE les tranches manquantes du scope ────
            # (étape 2 analyse incrémentale). Écrase le choix fenêtré/complet ci-dessus :
            # scope demandé − registre de couverture = plages à traiter, converties en
            # plages de frames pour l'itérateur fenêtré existant.
            if completion_scope:
                from .utils.coverage import missing_ranges
                if completion_scope == 'windows' and _intersection_windows:
                    _scope_s = [[w['t_enter'], w['t_exit']] for w in _intersection_windows]
                else:
                    _scope_s = [[0.0, total_frames / fps]]
                _miss = missing_ranges(session, position, _scope_s, min_len=1.0 / fps)
                _raw_c = []
                for _a, _b in _miss:
                    fs = max(0, int(_a * fps))
                    fe = min(total_frames - 1, int(_b * fps))
                    if fs <= fe:
                        _raw_c.append((fs, fe))
                _frame_ranges = _merge_ranges(_raw_c)
                if not _frame_ranges:
                    _console(user_id, f"  [{position}] scope déjà entièrement couvert — rien à compléter")
                    summary['cameras_processed'] += 1
                    summary['by_camera'][position] = {'frames_existing': _prev_count,
                                                     'completion': 'already_covered'}
                    # La détection était marquée 'started' (ligne ~916) : sans rien à
                    # compléter on saute la fin de boucle → il FAUT clore la passe ici,
                    # sinon elle reste « en cours » à vie (bug complétion 2026-07-21).
                    mark_completed(session, 'yolo_detect', camera=camera,
                                   output_summary={'completion': 'already_covered',
                                                   'frames_existing': _prev_count})
                    if _has_yolopv2:
                        mark_completed(session, 'yolopv2_lanes', camera=camera,
                                       output_summary={'completion': 'already_covered'})
                    continue
                _use_window_iter = True
                _restrict_to_windows = False   # pas de skip hors-fenêtre : l'itérateur borne déjà
                _total_processing_frames = sum(fe - fs + 1 for fs, fe in _frame_ranges)
                _console(user_id,
                         f"  COMPLÉTION [{position}] scope={completion_scope} : "
                         f"{len(_frame_ranges)} tranche(s) manquante(s), "
                         f"~{_total_processing_frames} frames "
                         f"({_total_processing_frames / max(total_frames, 1) * 100:.0f}% de la vidéo)")

            # Periodic console heartbeat so the user sees real progress in the
            # worker log (set_session_progress only updates the UI bar).
            _console_pct_step = 10  # log every 10% of processed frames
            _last_console_pct = 0

            def _yield_predictions():
                """Yields (frame_idx, pred) pairs to process.

                Restrict mode (path F — batched via ffmpeg mini-clips) :
                    for each merged (f_start, f_end) range, ffmpeg extracts a
                    frame-accurate sub-clip; model.track(stream=True) processes
                    the clip in its native batched pipeline (typically 5-10×
                    faster than per-frame inference). BoTSORT auto-resets
                    between segments via persist=False.

                Restrict mode fallback (no ffmpeg) :
                    per-frame inference with cv2.VideoCapture seek (legacy).

                Full mode :
                    ultralytics streaming over the whole video, no gating.
                """
                if _use_window_iter:
                    import shutil as _sh
                    import tempfile as _tf
                    from .utils.window_clips import ffmpeg_path
                    _ff = ffmpeg_path()

                    if _ff is not None:
                        # ── Path F : ffmpeg mini-clip extraction + streaming ──
                        _tmp_dir = _tf.mkdtemp(prefix=f"wama_cam{camera.id}_seg_")
                        try:
                            for _seg_idx, (f_start, f_end) in enumerate(_frame_ranges):
                                _tmp_clip = os.path.join(_tmp_dir, f"seg_{_seg_idx:03d}.mp4")

                                # Extrait EXACT de la plage (`window_clips.extract_clip`).
                                if not extract_clip(video_path, f_start, f_end, fps, _tmp_clip,
                                                    ffmpeg=_ff):
                                    continue

                                # Stream-track the mini-clip in native mode.
                                # persist=False resets BoTSORT for each new
                                # segment (track_ids are window-local).
                                kwargs = dict(_track_base)
                                kwargs['source'] = _tmp_clip
                                kwargs['stream'] = True
                                kwargs['persist'] = False

                                try:
                                    for _sub_idx, _pred in enumerate(model.track(**kwargs)):
                                        _abs_fidx = f_start + _sub_idx
                                        if _abs_fidx > f_end:
                                            break  # safety guard
                                        yield _abs_fidx, _pred
                                except Exception as _trk_e:
                                    logger.warning(
                                        f"[track-seg] segment {_seg_idx} failed: {_trk_e}"
                                    )
                                finally:
                                    try:
                                        os.remove(_tmp_clip)
                                    except OSError:
                                        pass
                        finally:
                            try:
                                _sh.rmtree(_tmp_dir, ignore_errors=True)
                            except Exception:
                                pass
                        return

                    # ── Fallback : per-frame inference via cv2.VideoCapture ──
                    _console(user_id, "  AVERTISSEMENT: ffmpeg indisponible, fallback per-frame inference (lent)")
                    cap_iter = cv2.VideoCapture(video_path)
                    if not cap_iter.isOpened():
                        _console(user_id, f"  ERREUR: cannot open video for window iteration")
                        return
                    try:
                        for f_start, f_end in _frame_ranges:
                            cap_iter.set(cv2.CAP_PROP_POS_FRAMES, f_start)
                            persist = False  # reset BoTSORT for new segment
                            for fidx in range(f_start, f_end + 1):
                                ok, fbgr = cap_iter.read()
                                if not ok:
                                    break
                                kwargs = dict(_track_base)
                                kwargs['source'] = fbgr
                                kwargs['persist'] = persist
                                try:
                                    results = model.track(**kwargs)
                                except Exception as _trk_e:
                                    logger.warning(f"[track] frame {fidx} failed: {_trk_e}")
                                    continue
                                if results:
                                    yield fidx, results[0]
                                persist = True
                    finally:
                        cap_iter.release()
                else:
                    kwargs = dict(_track_base)
                    kwargs['source'] = video_path
                    kwargs['stream'] = True
                    try:
                        preds_full = model.track(**kwargs)
                    except Exception as _e:
                        _console(user_id, f"  ERREUR tracking: {_e}")
                        return
                    for fidx, pred_full in enumerate(preds_full):
                        yield fidx, pred_full

            # Iterate over predictions
            frames_to_create = []
            cam_detections_count = 0
            cam_max_proximity = 0.0
            last_progress_frame = 0
            _processed_frames = 0  # for progress in window-restricted mode

            # Kinematics tracker reset per-camera so track_id collisions
            # between cameras don't pollute each other's distance history.
            _kinematics = _track_kinematics(session)

            # Trace le FOV V utilisé pour l'annotation des distances de CETTE caméra →
            # camera_geometry() peut corriger les sessions annotées avec un ancien FOV
            # (dist_scale devient 1.0 quand fov_v_used == FOV réel du rig). Les sessions
            # SANS cette clé sont supposées annotées avec les anciens défauts (LEGACY_FOV_V).
            try:
                from .utils.distance_speed import DEFAULT_FOV_V_DEG as _FOVV
                _cfg = session.config or {}
                _cfg.setdefault('fov_v_used', {})[position] = _FOVV.get(position, 60.0)
                session.config = _cfg
                session.save(update_fields=['config'])
            except Exception:
                logger.debug('fov_v_used save failed (non-blocking)', exc_info=True)

            # Projecteur sol (homographie) — actif UNIQUEMENT si CETTE caméra a une
            # calibration (camera.ground_homography, par session) ET
            # profile.geometry_enabled. Sinon None → seules les distances pinhole
            # (distance_m) sont conservées (fallback non destructif).
            # Voir CAM_ANALYZER_DISTANCE_DESIGN.md §3 + Roadmap Phase 0.
            _ground_projector = None
            try:
                _profile = session.profile
                from .utils.features import enabled as _feat_on
                # ⚑ sam3_homography (défaut ON = historique) : la voie DLT est COMMUTABLE
                # depuis 2026-09-05 — elle était appliquée sans bascule (§INVENTAIRE D.2).
                if (_profile and getattr(_profile, 'geometry_enabled', False)
                        and _feat_on(session, 'sam3_homography')):
                    from .utils.ground_projection import GroundProjector
                    _cal = getattr(camera, 'ground_homography', None)
                    if _cal and camera.width and camera.height:
                        _gpj = GroundProjector(_cal, (camera.width, camera.height))
                        _ground_projector = _gpj if _gpj.available else None
                        if _ground_projector:
                            _console(user_id, f"  [{position}] homographie sol active")
            except Exception:
                logger.debug('ground projector init failed (non-blocking)', exc_info=True)

            for frame_idx, pred in _yield_predictions():
                # Cancellation check every 100 processed frames
                if _processed_frames % 100 == 0 and _is_cancelled(user_id):
                    raise InterruptedError("Annulé par l'utilisateur")

                timestamp = frame_idx / fps
                _processed_frames += 1

                # In full-video mode, keep the legacy out-of-window short-circuit
                # so the annotated video stays length-aligned with the source.
                # In window-restricted mode (_use_window_iter), every yielded
                # frame is in-window by construction — this block is bypassed.
                if not _use_window_iter and _restrict_to_windows and _intersection_windows:
                    _in_intersection = any(
                        w['t_enter'] <= timestamp <= w['t_exit']
                        for w in _intersection_windows
                    )
                    if not _in_intersection:
                        if vid_writer and pred.orig_img is not None:
                            try:
                                vid_writer.write(pred.orig_img)
                            except Exception:
                                pass
                        if frame_idx - last_progress_frame >= 50 and total_frames > 0:
                            cam_frac = frame_idx / total_frames
                            pct = cam_progress_start + cam_frac * (cam_progress_end - cam_progress_start)
                            set_session_progress(session_id, pct)
                            last_progress_frame = frame_idx
                        continue

                # Extract detections (in-window only)
                detections = _extract_detections(pred, height)

                # Append road mask regions (only front camera, intersection_insertion profile)
                if road_segmenter is not None and pred.orig_img is not None:
                    road_regions = road_segmenter.segment_frame(pred.orig_img)
                    detections.extend(road_regions)

                # ── Lane attribution (Phase 2) ───────────────────────────────
                # Only when YOLOPv2 produced lane polygons AND we're on the
                # front camera (lateral views see lanes obliquely — geometry
                # would be unreliable). Cheap: just point-in-polygon per bbox.
                if (position == 'front'
                        and detections
                        and any(d.get('class_name') == 'lane (yolopv2)' for d in detections)):
                    from .utils.lane_partition import (
                        annotate_detections_with_lane,
                        find_shuttle_lane,
                    )
                    lane_polys = [
                        d['polygon'] for d in detections
                        if d.get('type') == 'road_mask'
                        and d.get('class_name') == 'lane (yolopv2)'
                        and isinstance(d.get('polygon'), list)
                    ]
                    if lane_polys:
                        shuttle_lane = find_shuttle_lane(lane_polys, width, height)
                        annotate_detections_with_lane(detections, lane_polys, shuttle_lane)

                # ── Distance / vitesse / TTC (Phase 4) ───────────────────────
                # Pinhole simple : on suppose un FoV vertical par caméra et
                # on pioche la hauteur réelle dans CLASS_REAL_HEIGHT_M selon
                # la classe. Vitesse relative dérivée du Δdistance entre
                # frames consécutives du même track_id. Valeurs persistées
                # par détection : distance_m, relative_speed_kmh, ttc_s.
                from .utils.distance_speed import (
                    annotate_detections_with_distance,
                    DEFAULT_FOV_V_DEG,
                )
                fov_v = DEFAULT_FOV_V_DEG.get(position, 60.0)
                annotate_detections_with_distance(
                    detections, height, fov_v, timestamp, _kinematics
                )

                # Distances GÉOMÉTRIQUES par homographie (si disponible) : point-sol
                # de la bbox → (X, Y) au sol → dist_longitudinal/lateral/euclid +
                # ground_xy + distance_source='homography'. Complète (ne remplace pas)
                # les champs pinhole ; les masques et marquages sont exclus.
                if _ground_projector is not None:
                    for det in detections:
                        if det.get('type') in ('road_mask', 'sam3_marking'):
                            continue
                        bbox = det.get('bbox')
                        if not (isinstance(bbox, (list, tuple)) and len(bbox) >= 4):
                            continue
                        g = _ground_projector.distances_for_bbox(bbox)
                        if g:
                            det.update(g)

                # Track max proximity — skip non-vehicle entries (road_mask, sam3_marking…)
                for det in detections:
                    prox = det.get('proximity', 0.0)
                    if prox and prox > cam_max_proximity:
                        cam_max_proximity = prox
                    cls_name = det.get('class_name', '')
                    if cls_name:
                        summary['by_class'][cls_name] = summary['by_class'].get(cls_name, 0) + 1

                cam_detections_count += len(detections)

                frames_to_create.append(DetectionFrame(
                    camera=camera,
                    frame_number=frame_idx,
                    timestamp=round(timestamp, 4),
                    detections=detections,
                ))

                # Write annotated frame
                if vid_writer:
                    try:
                        annotated = pred.plot()
                        vid_writer.write(annotated)
                    except Exception:
                        pass

                # Report progress every 50 processed frames. cam_frac is the
                # fraction of TO-PROCESS frames done — accurate in both
                # window-restricted and full modes.
                if _processed_frames - last_progress_frame >= 50 and _total_processing_frames > 0:
                    cam_frac = _processed_frames / _total_processing_frames
                    pct = cam_progress_start + cam_frac * (cam_progress_end - cam_progress_start)
                    set_session_progress(session_id, pct)
                    last_progress_frame = _processed_frames

                    # Console heartbeat every N% of frames so the worker log
                    # shows real progress for long sessions (UI bar isn't
                    # visible from the Celery log).
                    cam_pct = int(cam_frac * 100)
                    if cam_pct - _last_console_pct >= _console_pct_step:
                        _console(user_id,
                                 f"    {position}: {cam_pct}% — {_processed_frames}/{_total_processing_frames} "
                                 f"frames traitées, {cam_detections_count} détections")
                        _last_console_pct = cam_pct

                # Bulk save every 500 frames
                if len(frames_to_create) >= 500:
                    # ignore_conflicts : en complétion, les BORDS de tranches peuvent
                    # recouvrir d'une frame l'existant (registre reconstruit ±0,25 s) —
                    # la ligne existante gagne, pas d'IntegrityError.
                    DetectionFrame.objects.bulk_create(frames_to_create, ignore_conflicts=True)
                    frames_to_create = []

            # Save remaining frames
            if frames_to_create:
                DetectionFrame.objects.bulk_create(frames_to_create, ignore_conflicts=True)

            # Release video writer
            has_annotated_video = False
            if vid_writer:
                vid_writer.release()
                has_annotated_video = True

            # ── Registre de COUVERTURE (étape 1 analyse incrémentale) ────────────
            # Consigne les plages de temps vidéo réellement analysées pour CETTE
            # caméra : mode fenêtré = les plages de frames itérées ; mode complet =
            # toute la vidéo. Fondation de la complétion (scope − couverture).
            try:
                from .utils.coverage import add_coverage
                if _use_window_iter and _frame_ranges:
                    _cov = [[fs / fps, (fe + 1) / fps] for fs, fe in _frame_ranges]
                else:
                    _cov = [[0.0, (total_frames or 0) / fps]] if total_frames else []
                add_coverage(session, position, _cov)
            except Exception:
                logger.warning('add_coverage failed (non-blocking)', exc_info=True)

            # Per-camera YOLO pass completed (Proposition A)
            try:
                mark_completed(session, 'yolo_detect', camera=camera, output_summary={
                    'frames': total_frames,
                    'detections': cam_detections_count,
                    'max_proximity': round(cam_max_proximity, 3),
                    'storage_conf': _STORAGE_CONF,
                })
                if _has_yolopv2:
                    mark_completed(session, 'yolopv2_lanes', camera=camera, output_summary={
                        'model_path': profile.road_model_path,
                    })
            except Exception as _mp:
                logger.warning(f"mark_completed (per-cam) failed: {_mp}")

            # ── Lane events (Phase 3) ─────────────────────────────────────
            # Only the front camera produces lane_id (cf. YOLO loop), so it's
            # the only one we scan. Cheap O(N_frames × N_detections).
            if position == 'front':
                try:
                    mark_started(session, 'lane_events', profile)
                    n_events = _compute_lane_events(camera, _intersection_windows)
                    if n_events:
                        _console(user_id, f"  {n_events} évènement(s) de voie calculés")
                    mark_completed(session, 'lane_events', output_summary={
                        'events_count': n_events,
                    })
                except Exception as _le:
                    logger.warning(f"_compute_lane_events failed: {_le}")
                    mark_failed(session, 'lane_events', str(_le))

            # Release road segmenter (if any) after this camera is done
            if road_segmenter is not None:
                road_segmenter.unload()
                road_segmenter = None

            # Update summary
            summary['total_frames'] += total_frames
            summary['cameras_processed'] += 1
            summary['detections_total'] += cam_detections_count
            summary['by_camera'][position] = {
                'frames': total_frames,
                'detections': cam_detections_count,
                'max_proximity': round(cam_max_proximity, 3),
            }
            if cam_max_proximity > summary['max_proximity']:
                summary['max_proximity'] = cam_max_proximity

            # Store annotated video path
            if has_annotated_video and os.path.exists(output_path):
                # ⚠ Ce chemin RELATIF est celui que le front concatène à `/media/` pour le lien
                # « vidéo annotée » (`index.js:1854`). Il DOIT dériver de la même brique que
                # `output_dir` (l. 979) — il était resté en dur après le portage du 12/09, donc
                # la vidéo était écrite au nouveau domicile et le lien pointait sur l'ancien.
                relative_path = f"{app_media_dir('cam_analyzer', user_id, 'output')}/{output_filename}"
                summary['annotated_videos'][position] = relative_path

            _console(user_id, f"  {cam_detections_count} détections, proximité max: {cam_max_proximity:.2f}")

            set_session_progress(session_id, cam_progress_end,
                                 f"Caméra {position} terminée")

        # =====================================================================
        # Temporal Segment Detection (Phase 3)
        # =====================================================================
        if _is_cancelled(user_id):
            raise InterruptedError("Annulé par l'utilisateur")

        set_session_progress(session_id, 92, "Détection des segments temporels...")
        try:
            mark_started(session, 'temporal_segments', profile)
            num_segments = detect_temporal_segments(session)
            summary['segments_detected'] = num_segments
            _console(user_id, f"{num_segments} segments temporels détectés")
            mark_completed(session, 'temporal_segments', output_summary={
                'count': num_segments,
                'target_classes': list(profile.target_classes or []),
                'confidence': profile.confidence,
            })
        except Exception as e:
            logger.warning(f"Segment detection failed: {e}")
            summary['segments_detected'] = 0
            mark_failed(session, 'temporal_segments', str(e))

        # =====================================================================
        # Phase 4 — Distance / vitesse / TTC : déjà calculés inline pendant la
        # boucle YOLO (par détection, persistés dans DetectionFrame.detections).
        # On enregistre juste le pass pour la traçabilité.
        # =====================================================================
        try:
            mark_completed(session, 'distance', output_summary={
                'method': 'pinhole + class height + Δdistance/Δt',
                'fov_v_deg': {k: v for k, v in {
                    'front': 60.0, 'rear': 60.0, 'left': 90.0, 'right': 90.0,
                }.items()},
            })
        except Exception as _de:
            logger.warning(f"distance pass mark failed: {_de}")

        # =====================================================================
        # Phase 5 — Conflits navette ↔ objets en voie navette
        # =====================================================================
        if _is_cancelled(user_id):
            raise InterruptedError("Annulé par l'utilisateur")
        set_session_progress(session_id, 96, "Calcul des conflits...")
        try:
            mark_started(session, 'conflicts', profile)
            num_conflicts = _compute_conflict_events(session, _intersection_windows)
            summary['conflicts_detected'] = num_conflicts
            _console(user_id, f"{num_conflicts} conflit(s) détecté(s)")
            mark_completed(session, 'conflicts', output_summary={
                'count': num_conflicts,
                'method': 'shuttle-lane × intersection-window × TTC',
            })
        except Exception as e:
            logger.warning(f"Conflict detection failed: {e}")
            summary['conflicts_detected'] = 0
            mark_failed(session, 'conflicts', str(e))

        # =====================================================================
        # Finalize
        # =====================================================================
        elapsed = time.time() - start_time
        summary['processing_time_seconds'] = round(elapsed, 1)
        summary['max_proximity'] = round(summary['max_proximity'], 3)

        session.results_summary = summary

        # Largeur de voie AUTO (marquages yolopv2 projetés au sol) → défaut du gabarit
        # de la vue de dessus. Nécessite la calibration (homographie) faite pendant
        # l'analyse. Best-effort (n'impacte pas le résultat si absente).
        try:
            from .utils.lane_estimator import estimate_lane_width
            _front_cam = session.cameras.filter(position='front').first()
            if _front_cam and getattr(_front_cam, 'ground_homography', None):
                _lw = estimate_lane_width(_front_cam)
                if _lw:
                    session.lane_width_m = _lw
        except Exception:
            logger.debug('lane width estimation failed (non-blocking)', exc_info=True)

        # Per-camera passes were marked COMPLETED inside the camera loop
        # (Proposition A). Nothing else to mark here for YOLO/YOLOPv2.
        # SAM3 (if enabled) is delegated to the chained analyze_sam3_only_task.

        # Free YOLO VRAM BEFORE handing off to SAM3 — critical to avoid the
        # double-model spike that triggered TDR/BSOD on the user's 4090.
        _unload_model(model)
        model = None

        if _sam3_enabled and chain_sam3:
            # Keep the session in PROCESSING so the frontend polling stays
            # alive and reflects the SAM3 phase. analyze_sam3_only_task will
            # flip status to COMPLETED at the end.
            session.progress = 95.0
            session.save(update_fields=['progress'])
            set_session_progress(session_id, 95, "Marquages SAM3 (post-pass)…")
            _console(user_id,
                     f"YOLO/YOLOPv2 terminé en {elapsed:.0f}s — "
                     f"{summary['detections_total']} détections. "
                     f"Lancement SAM3 en post-pass (VRAM fraîche).")
            from .tasks import analyze_sam3_only_task
            _sam3_task = analyze_sam3_only_task.delay(str(session.id))
            # Tracker l'ID de la tâche SAM3 CHAÎNÉE (nouveau task_id) pour que
            # cancel_analysis puisse la révoquer — sinon le cache pointait sur
            # process_session_task et l'annulation ne touchait jamais SAM3.
            try:
                from django.core.cache import cache as _cache
                _cache.set(f"cam_analyzer_task_{session_id}", _sam3_task.id, timeout=None)
            except Exception:
                pass
            return {'processed': session_id, 'sam3_queued': True}

        # No SAM3 — close the session right here.
        session.status = AnalysisSession.Status.COMPLETED
        session.completed_at = timezone.now()
        session.progress = 100.0
        session.save()

        set_session_progress(session_id, 100, "Terminé")
        _console(user_id, f"Analyse terminée en {elapsed:.0f}s — "
                          f"{summary['detections_total']} détections sur {summary['cameras_processed']} caméras")

        # COMPLÉTION : enchaîner le tracking global (gids + trajectoires lissées) pour
        # que les tranches fraîchement analysées rejoignent l'affichage fusionné —
        # même logique que la fin du mode Live (statut déjà COMPLETED → pas de
        # préemption croisée).
        if completion_scope:
            try:
                _console(user_id, "Complétion : tracking 360° (gids + trajectoires lissées)…")
                _run_global_tracking(session)
            except Exception:
                logger.warning('completion: enchaînement tracking échoué', exc_info=True)

        return {'processed': session_id}

    except Retry:
        raise           # une ATTENTE (installation de YOLOPv2) n'est pas un échec de la session
    except InterruptedError as e:
        if model:
            _unload_model(model)
        try:
            session = AnalysisSession.objects.get(pk=session_id)
            session.status = AnalysisSession.Status.FAILED
            session.error_message = str(e)
            session.save()
            cache.delete(f"stop_cam_analyzer_{session.user_id}")
            _console(session.user_id, f"Analyse annulée")
        except Exception:
            pass
        from .utils.pass_tracking import abort_session_chain
        abort_session_chain(session_id, task=self)
        return {'cancelled': session_id}

    except Exception as e:
        if model:
            _unload_model(model)
        logger.error(f"Error processing session {session_id}: {e}", exc_info=True)
        try:
            session = AnalysisSession.objects.get(pk=session_id)
            session.status = AnalysisSession.Status.FAILED
            session.error_message = str(e)
            session.save()
            try:
                from .utils.pass_tracking import mark_failed
                # SAM3 is in its own chained task — don't mark it failed here.
                for pt in ('yolo_detect', 'yolopv2_lanes',
                           'lane_events', 'temporal_segments'):
                    mark_failed(session, pt, str(e))
            except Exception:
                pass
            _console(session.user_id, f"ERREUR: {e}")
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


# =============================================================================
# Pass C — SAM3 markings only (re-uses extracted MP4 + existing windows)
# =============================================================================

# =============================================================================
# Decoupled computer tasks (Proposition D)
# Each computer is a standalone Celery task that operates on already-persisted
# DetectionFrames. Lets the user re-run lane events / temporal segments /
# conflicts independently of YOLO, e.g. after changing target_classes or
# confidence without paying the YOLO cost again.
# =============================================================================

def _check_data_available(session, required_camera_positions: list) -> tuple[bool, str]:
    """Return (can_run, error_msg). Required cameras need ≥1 DetectionFrame."""
    from .models import DetectionFrame
    missing = []
    for pos in required_camera_positions:
        cam = session.cameras.filter(position=pos).first()
        if cam is None:
            missing.append(f"{pos} (caméra absente)")
            continue
        if not DetectionFrame.objects.filter(camera=cam).exists():
            missing.append(f"{pos} (aucune détection — lancer YOLO d'abord)")
    if missing:
        return False, f"Données manquantes : {', '.join(missing)}"
    return True, ''


@shared_task(bind=True)
def compute_lane_events_task(self, session_id: str):
    """Run lane events computer on the front camera's existing DetectionFrames.
    Pre-requisite : YOLO must have run on the front camera AND lane_id must
    be set on its detections (which happens when YOLOPv2 ran in the same pass)."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed

    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        ok, err = _check_data_available(session, ['front'])
        if not ok:
            mark_failed(session, 'lane_events', err)
            return {'error': err, 'session_id': session_id}

        front = session.cameras.filter(position='front').first()
        _console(session.user_id, f"Recalcul lane_events (camera front)")
        mark_started(session, 'lane_events', session.profile)
        n_events = _compute_lane_events(front, session.intersection_windows or [])
        mark_completed(session, 'lane_events', output_summary={'events_count': n_events})
        _console(session.user_id, f"  lane_events : {n_events} évènements")
        return {'session_id': session_id, 'events_count': n_events}
    except Exception as e:
        logger.error(f"compute_lane_events_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'lane_events', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_distance_task(self, session_id: str):
    """Passe DÉCOUPLÉE « Distance / vitesse / TTC » : ré-annote distance_m,
    relative_speed_kmh et ttc_s sur les détections STOCKÉES — sans relancer YOLO
    (bbox + classe + timestamps suffisent). Utilise les FOV V COURANTS du rig
    (DEFAULT_FOV_V_DEG) et trace `config['fov_v_used']` par caméra : une session
    annotée avec d'anciens FOV est ainsi remise à niveau ici, et l'affichage cesse
    d'appliquer la correction rétroactive (dist_scale → 1). Manquait au dispatch de
    run_passes → le ▶ de la passe était un bouton mort (skip silencieux)."""
    close_old_connections()
    from .models import AnalysisSession, DetectionFrame
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.distance_speed import (annotate_detections_with_distance,
                                       DEFAULT_FOV_V_DEG)

    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        ok, err = _check_data_available(session, [])  # toute caméra analysée convient
        if not ok:
            mark_failed(session, 'distance', err)
            return {'error': err, 'session_id': session_id}

        mark_started(session, 'distance', session.profile)
        total_frames = 0
        for cam in session.cameras.all():
            if not cam.height:
                continue
            qs = (DetectionFrame.objects.filter(camera=cam)
                  .order_by('frame_number').only('detections', 'timestamp'))
            if not qs.exists():
                continue
            fov_v = DEFAULT_FOV_V_DEG.get(cam.position, 60.0)
            _console(session.user_id,
                     f"Recalcul distance/vitesse/TTC [{cam.position}] (FOV V {fov_v}°)")
            kin = _track_kinematics(session)   # reset par caméra (collisions de track_id)
            n = 0
            for df in qs.iterator(chunk_size=500):
                dets = df.detections or []
                if not dets:
                    continue
                annotate_detections_with_distance(dets, cam.height, fov_v, df.timestamp, kin)
                df.detections = dets
                df.save(update_fields=['detections'])
                n += 1
            total_frames += n
            cfg = session.config or {}
            cfg.setdefault('fov_v_used', {})[cam.position] = fov_v
            session.config = cfg
            session.save(update_fields=['config'])
            _console(session.user_id, f"  [{cam.position}] {n} frames ré-annotées")
        mark_completed(session, 'distance', output_summary={'frames': total_frames})
        _console(session.user_id, f"Distance/vitesse/TTC : {total_frames} frames ré-annotées")
        return {'session_id': session_id, 'frames': total_frames}
    except Exception as e:
        logger.error(f"compute_distance_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'distance', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_depth_task(self, session_id: str):
    """Passe ANALYSE profondeur (ÉTAGE 1, modèle de la session) : inférence sur les 4 caméras → STOCKE cartes
    (DepthFrame) + profondeur de contact (`depth_distance_m` sur les détections). Session-wide
    (une seule ligne dans le volet, pas de sous-division par caméra).

    Découplage « analyse d'abord, calculs ensuite » : cette passe ne fait AUCUN calcul dérivé. Les
    CALCULS (plan de sol + cross-check distance) relisent ces données SANS ré-inférer — passe
    `depth_calc`/`compute_depth_calc_task` (ÉTAGE 2, CPU, re-jouable). SEUL point d'inférence GPU de
    la chaîne profondeur (→ runtime/R760xa). Nommée `compute_*_task` comme la famille des passes."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils import depth_estimator

    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        model_key = depth_estimator.depth_model_for(session)
        if not depth_estimator.is_available(model_key):
            # La route du catalogue (2026-10-10) : la ligne déclare son `install_dir`.
            msg = (f"Poids absents pour {model_key} — bouton « Installer » du model manager "
                   f"(ligne huggingface:{model_key}) ou `pull_model huggingface:{model_key}`")
            mark_failed(session, 'depth', msg)
            _console(session.user_id, f"Profondeur : {msg}")
            return {'error': 'depth weights missing', 'session_id': session_id}
        ok, err = _check_data_available(session, [])   # toute caméra analysée convient
        if not ok:
            mark_failed(session, 'depth', err)
            return {'error': err, 'session_id': session_id}

        mark_started(session, 'depth', session.profile)
        _console(session.user_id, f"Analyse profondeur ({model_key}) : inférence sur les caméras…")
        rep = depth_estimator.run_depth_analysis(session)
        if not rep or not rep.get('maps'):
            msg = 'Analyse profondeur sans résultat (aucune frame exploitable)'
            mark_failed(session, 'depth', msg)
            _console(session.user_id, f"Profondeur : {msg}")
            return {'error': 'no depth output', 'session_id': session_id}
        # Le modèle qui a produit les cartes : l'étage 2 en lit l'échelle (métrique ou à ancrer).
        session.refresh_from_db(fields=['results_summary'])
        rs = session.results_summary or {}
        rs['depth_model'] = rep.get('model')
        session.results_summary = rs
        session.save(update_fields=['results_summary'])
        mark_completed(session, 'depth', output_summary=rep)
        _console(session.user_id,
                 f"Profondeur : {rep.get('maps', 0)} cartes, {rep.get('contacts', 0)} contacts "
                 f"stockés ({rep.get('cameras', 0)} caméras) — calculs (plan/distance) relanceront dessus")
        return {'session_id': session_id, **rep}
    except Exception as e:
        logger.error(f"compute_depth_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'depth', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


def _anonymize_cameras(session):
    """Les caméras de la session qui ont une vidéo, dans l'ordre des positions."""
    return [c for c in session.cameras.all().order_by('position') if c.video_file]


@shared_task(bind=True)
def compute_anonymize_detect_task(self, session_id: str):
    """Passe ANALYSE « Anonymisation — détection » (2026-10-12) : visages, plaques… dans les
    FENÊTRES d'intersection de chaque caméra, par les détecteurs que l'Anonymizer choisit pour
    les classes et le cran du profil (`utils/display_anonymization`). Branche d'AFFICHAGE : rien
    de ce que lit l'analyse ne change. Une ligne par caméra ; les détecteurs sont chargés une fois."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils import display_anonymization as anon
    from .utils.pass_tracking import mark_completed, mark_failed, mark_started
    from wama.common.utils import detections as dets

    pass_key = anon.DETECT_PASS
    detector_set = None
    session = None
    try:
        session = AnalysisSession.objects.select_related('profile', 'user').get(pk=session_id)
        profile = session.profile
        cameras = _anonymize_cameras(session)
        windows = session.intersection_windows or []
        models, missing = anon.detectors_for(profile)
        refusal = ("Aucune fenêtre d'intersection : rien à anonymiser (déclarer des "
                   "intersections au profil)." if not windows else
                   f"Aucun détecteur pour {', '.join(missing) or 'ces classes'}." if not models
                   else None)
        if refusal:
            for cam in cameras:
                mark_failed(session, pass_key, refusal, camera=cam)
            _console(session.user_id, f"Anonymisation : {refusal}")
            return {'error': refusal, 'session_id': session_id}
        if missing:
            _console(session.user_id, f"Anonymisation : aucun détecteur pour {', '.join(missing)}")
        settings_ = anon.anonymizer_settings()
        classes = list(profile.anonymize_classes or [])
        _console(session.user_id,
                 f"Anonymisation (cran {profile.anonymize_quality}) : "
                 + ', '.join(m.get('model_key') or m.get('name') or '?' for m in models))
        detector_set = anon.load_detectors(models, session.user)
        done = {}
        for cam in cameras:
            if _is_cancelled(session.user_id):
                mark_failed(session, pass_key, 'Annulée.', camera=cam)
                continue
            mark_started(session, pass_key, profile, camera=cam)
            try:
                doc = anon.detect_camera(
                    cam, windows, detector_set, classes=classes,
                    threshold=settings_.get('detection_threshold', 0.25),
                    cancelled=lambda: _is_cancelled(session.user_id))
                path = dets.write(anon.detections_path(session, cam.position), doc)
                found, scope = dets.count(doc), doc.get('scope') or []
                mark_completed(session, pass_key, camera=cam, output_summary={
                    'detections': found, 'ranges': len(scope),
                    'frames': sum(e - s + 1 for s, e in scope),
                    'models': doc.get('models') or [], 'file': os.path.basename(path)})
                done[cam.position] = found
                _console(session.user_id, f"Anonymisation [{cam.position}] : {found} détection(s) "
                                          f"sur {len(scope)} plage(s)")
            except InterruptedError as e:
                mark_failed(session, pass_key, str(e), camera=cam)
            except Exception as e:
                logger.error(f"anonymize_detect [{cam.position}] : {e}", exc_info=True)
                mark_failed(session, pass_key, str(e), camera=cam)
        return {'session_id': session_id, 'detections': done}
    except Exception as e:
        logger.error(f"compute_anonymize_detect_task failed: {e}", exc_info=True)
        if session is not None:
            from .utils.pass_tracking import fail_running
            fail_running(session, pass_key, str(e))
        return {'error': str(e), 'session_id': session_id}
    finally:
        anon.unload_detectors(detector_set)


@shared_task(bind=True)
def compute_anonymize_blur_task(self, session_id: str):
    """Passe ANALYSE « Anonymisation — floutage » (2026-10-12) : la vidéo de chaque caméra
    réécrite depuis ses détections (le process « Floutage » de l'Anonymizer, ses réglages par
    défaut), l'image entière hors des fenêtres anonymisées. Aucun modèle n'est chargé."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils import display_anonymization as anon
    from .utils.pass_tracking import mark_completed, mark_failed, mark_started
    from wama.common.utils import detections as dets

    pass_key = anon.BLUR_PASS
    session = None
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        settings_ = anon.anonymizer_settings()
        written = {}
        for cam in _anonymize_cameras(session):
            source = anon.detections_path(session, cam.position)
            if not os.path.isfile(source):
                mark_failed(session, pass_key, "Aucune détection : lancer d'abord "
                                                "« Anonymisation — détection ».", camera=cam)
                continue
            if _is_cancelled(session.user_id):
                mark_failed(session, pass_key, 'Annulée.', camera=cam)
                continue
            mark_started(session, pass_key, session.profile, camera=cam)
            try:
                doc = dets.read(source)
                # Seuil du floutage (profil, 2026-10-26), PAR CLASSE depuis le 2026-10-28 : les
                # détections plus faibles que le seuil de leur classe restent nettes.
                floor = float(getattr(session.profile, 'anonymize_min_confidence', 0.0) or 0.0)
                floors = anon.class_floors(session.profile)
                path = anon.blur_camera(cam, doc, settings_, anon.video_path(session, cam.position),
                                        min_confidence=floor, floors=floors)
                mark_completed(session, pass_key, camera=cam,
                               output_summary={'file': os.path.basename(path), 'min_confidence': floor,
                                               'min_confidence_by_class': floors,
                                               'detections': dets.count(doc),
                                               'blurred': dets.count(anon.confident(doc, floor, floors))})
                written[cam.position] = os.path.basename(path)
                _console(session.user_id, f"Anonymisation [{cam.position}] : vidéo floutée écrite")
            except Exception as e:
                logger.error(f"anonymize_blur [{cam.position}] : {e}", exc_info=True)
                mark_failed(session, pass_key, str(e), camera=cam)
        return {'session_id': session_id, 'videos': written}
    except Exception as e:
        logger.error(f"compute_anonymize_blur_task failed: {e}", exc_info=True)
        if session is not None:
            from .utils.pass_tracking import fail_running
            fail_running(session, pass_key, str(e))
        return {'error': str(e), 'session_id': session_id}


def _depth_planes_label(planes):
    """« front pitch=22.1° ×3.02, rear : moins de 2 cartes… » — la ligne console des plans."""
    parts = []
    for pos, p in planes.items():
        if 'skipped' in p:
            parts.append(f"{pos} : {p['skipped']}")
        else:
            parts.append(f"{pos} pitch={p['pitch_deg']}° ×{p['scale']}")
    return ', '.join(parts) or 'aucun'


@shared_task(bind=True)
def compute_depth_calc_task(self, session_id: str):
    """Passe CALCULS profondeur (ÉTAGE 2, CPU, re-jouable). RELIT les DepthFrame stockées par la passe
    `depth` (ÉTAGE 1) et DÉRIVE, SANS ré-inférer : (a) le plan de sol par caméra (RANSAC sur la zone
    roulable → `ground_calib` source='depth' quand ⚑ depth_estimation est ON) via `store_ground_calib`,
    (b) le cross-check distance profondeur↔pinhole/homographie (`depth_report`) via `depth_distance_report`.
    ⚑ stable_ground_calib cochée : le plan en service est GARDÉ (`kept_ground_calib`), celui des cartes est mesuré
    et rangé au rapport (`depth_planes`) sans le remplacer.

    Découplage « analyse d'abord, calculs ensuite » : on lance l'analyse (GPU) UNE fois, puis on relance
    ces calculs autant qu'on veut (CPU, aucun import torch/cv2 → sûr sous WSL2). Session-wide."""
    close_old_connections()
    from .models import AnalysisSession, DepthFrame
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils import depth_estimator
    from .utils.homography_estimator import kept_ground_calib, store_ground_calib

    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        if not DepthFrame.objects.filter(camera__session=session).exists():
            msg = "Aucune carte de profondeur : lancer d'abord la passe « Profondeur (analyse) »"
            mark_failed(session, 'depth_calc', msg)
            _console(session.user_id, f"Calculs profondeur : {msg}")
            return {'error': 'no depth frames', 'session_id': session_id}

        mark_started(session, 'depth_calc', session.profile)
        _console(session.user_id, "Calculs profondeur (ÉTAGE 2, CPU) : plan de sol + cross-check distance…")

        # (0) Plan de sol par caméra, UNE fois : pitch (indépendant de l'échelle) + facteur
        # d'échelle ancré sur la hauteur de caméra quand le modèle ne rend pas de mètres.
        planes = {pos: depth_estimator.ground_plane_from_stored_depth(session, pos)
                  for pos in ('front', 'rear', 'left', 'right')}
        seeds = {pos: (p['pitch_deg'], p['height_m']) for pos, p in planes.items() if 'skipped' not in p}
        scales = {pos: p['scale'] for pos, p in planes.items() if 'skipped' not in p and p.get('scale')}

        # (a) Calib sol : celle en service si ⚑ stable_ground_calib la garde, sinon refaite (repli
        # homographie si ⚑ depth_estimation OFF ou plan écarté).
        kept = kept_ground_calib(session)
        calib = store_ground_calib(session, depth_seeds=seeds) if kept is None else kept
        n_depth = sum(1 for v in (calib or {}).values()
                      if isinstance(v, dict) and v.get('source') == 'depth')

        # (b) Cross-check distance (lecture du champ `depth_distance_m` stocké à l'ÉTAGE 1, mis à
        # l'échelle par caméra).
        rep = depth_estimator.depth_distance_report(session, scales=scales)
        session.refresh_from_db(fields=['results_summary'])
        rs = session.results_summary or {}
        rs['depth_planes'] = planes
        if rep:
            rs['depth_report'] = rep
        session.results_summary = rs
        session.save(update_fields=['results_summary'])

        summary = {'ground_calib': calib, 'ground_calib_kept': kept is not None,
                   'planes_from_depth': n_depth, 'depth_planes': planes,
                   'depth_report': rep}
        mark_completed(session, 'depth_calc', output_summary=summary)
        _console(session.user_id,
                 f"Calculs profondeur : plans {_depth_planes_label(planes)} ; "
                 + ("calibration sol en service GARDÉE (⚑ Calibration sol gardée d'un tracking à l'autre ; la "
                    "décocher pour la refaire) ; " if kept is not None
                    else f"{n_depth} plan(s) de sol retenus par la calib ; ") +
                 f"cross-check distance {'écrit' if rep else 'sans donnée'} — le tracking consommera la calib")
        return {'session_id': session_id, **summary}
    except Exception as e:
        logger.error(f"compute_depth_calc_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'depth_calc', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task
def release_calc_chain_task(session_id: str):
    """Dernier maillon (et errback) d'une chaîne de calculs : DÉPILE la file de la session (passes
    demandées pendant la chaîne) en lançant la chaîne suivante, ou lève le verrou s'il n'y a plus
    rien (`pass_tracking.dequeue_session_passes`)."""
    from .utils.pass_tracking import dequeue_session_passes
    nxt = dequeue_session_passes(session_id)
    return {'session_id': session_id, 'released': not nxt, 'next': nxt}


@shared_task(bind=True)
def compute_lane_map_recalage_task(self, session_id: str):
    """Passe « Recalage voie + carte » (CALCUL, CPU + réseau IGN) : correction LATÉRALE et de CAP
    de la navette par la voie vue (lignes YOLOPv2 de la caméra avant) et l'axe BD TOPO, stockée
    dans `results_summary['lane_map_recalage']` ; appliquée à la lecture sous ⚑ lane_map_recalage
    (`ego_pose.effective_gps_track`). Détail : `utils.lane_map_recalage`."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.lane_map_recalage import compute_lane_map_recalage
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, 'lane_map_recalage', session.profile)
        _console(session.user_id, "Recalage voie + carte : lignes de voie + BD TOPO…")
        report = compute_lane_map_recalage(session)
        if report.get('skipped'):
            mark_failed(session, 'lane_map_recalage', report['skipped'])
            _console(session.user_id, f"Recalage voie + carte : {report['skipped']}")
            return {'session_id': session_id, **report}
        mark_completed(session, 'lane_map_recalage', output_summary=report)
        _console(session.user_id,
                 f"Recalage voie + carte : {report.get('anchors')} ancres sur "
                 f"{report.get('lane_observations')} observations de voie, "
                 f"{round(100 * (report.get('anchored_share') or 0))} % de la trace corrigée, "
                 f"correction médiane {report.get('correction_median_m')} m "
                 f"(p95 {report.get('correction_p95_m')}), cap {report.get('heading_correction_median_deg')}°, "
                 f"échelle latérale caméra ×{report.get('lateral_scale')} "
                 f"— appliquée si ⚑ Recalage voie + carte est ON")
        return {'session_id': session_id, **report}
    except Exception as e:
        logger.error(f"compute_lane_map_recalage_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'lane_map_recalage', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_object_contours_task(self, session_id: str):
    """Passe ANALYSE « Contours des objets » (2026-12-18, GPU, à la demande) : le modèle de
    segmentation du profil repassé sur les images DÉJÀ détectées, et le contour de chaque objet
    accroché à sa détection — sans rien effacer ni périmer (`utils/object_contours`). Pour les
    sessions détectées avant que l'extraction garde les contours ; une ligne par caméra."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils import object_contours as oc
    from .utils.pass_tracking import mark_completed, mark_failed, mark_started

    pass_key = oc.CONTOUR_PASS
    session = model = None
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        profile = session.profile
        cameras = [c for c in session.cameras.all() if getattr(c, 'video_file', None)]
        refusal = None
        if not profile or profile.task_type != 'segment':
            refusal = ("Le profil ne SEGMENTE pas (type de tâche « détection ») : son modèle ne donne "
                       "pas de contours.")
        else:
            model_path = profile.model_path
            if not os.path.isabs(model_path):
                model_path = os.path.join(settings.BASE_DIR, model_path)
            if not os.path.exists(model_path):
                refusal = f"Modèle introuvable : {model_path}"
        if refusal:
            for cam in cameras:
                mark_failed(session, pass_key, refusal, camera=cam)
            _console(session.user_id, f"Contours des objets : {refusal}")
            return {'error': refusal, 'session_id': session_id}
        from ultralytics import YOLO
        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        model = YOLO(model_path)
        _console(session.user_id, f"Contours des objets : {os.path.basename(model_path)} ({device}), "
                                  f"repassé sur les images déjà détectées — rien n'est effacé")
        done = {}
        for i, cam in enumerate(cameras):
            if _is_cancelled(session.user_id):
                mark_failed(session, pass_key, 'Annulée.', camera=cam)
                continue
            mark_started(session, pass_key, profile, camera=cam)
            try:
                rep = oc.contours_for_camera(
                    cam, model, iou=profile.iou_threshold, device=device,
                    cancelled=lambda: _is_cancelled(session.user_id),
                    progress=lambda f, i=i: set_session_progress(
                        session_id, 100.0 * (i + f) / max(len(cameras), 1)))
                mark_completed(session, pass_key, camera=cam, output_summary=rep)
                done[cam.position] = rep
                _console(session.user_id,
                         f"Contours [{cam.position}] : {rep['attached']}/{rep['objects']} objets reçoivent leur "
                         f"contour sur {rep['frames']} images (recouvrement médian des boîtes "
                         f"{rep['median_iou']}) ; +{rep['contour_bytes'] / 1e6:.1f} Mo de contours"
                         + (f" ; {rep['unread']} image(s) illisible(s)" if rep['unread'] else ''))
            except InterruptedError as e:
                mark_failed(session, pass_key, str(e), camera=cam)
            except Exception as e:
                logger.error(f"object_contours [{cam.position}] : {e}", exc_info=True)
                mark_failed(session, pass_key, str(e), camera=cam)
        return {'session_id': session_id, 'cameras': done}
    except Exception as e:
        logger.error(f"compute_object_contours_task failed: {e}", exc_info=True)
        if session is not None:
            from .utils.pass_tracking import fail_running
            fail_running(session, pass_key, str(e))
        return {'error': str(e), 'session_id': session_id}
    finally:
        if model is not None:
            _unload_model(model)


@shared_task(bind=True)
def compute_visual_track_links_task(self, session_id: str):
    """Passe « Raccords visuels des pistes » (ANALYSE, GPU s'il y en a, à la demande) : les pistes d'une même caméra
    qui se suivent et se ressemblent, rangées en fichier (`utils/track_links`) et servies au tracking 360° sous
    ⚑ visual_track_links ; le rapport dans `results_summary['visual_track_links']`. Aucune détection n'est touchée."""
    close_old_connections()
    from wama.anonymizer.utils.yolo_utils import model_path_for
    from wama.common.utils.model_readiness import ensure_installed
    from wama.common.utils.task_skeleton import ServiceNotReady, redeliver_later
    from .models import AnalysisSession
    from .utils import track_links as tl
    from .utils.pass_tracking import mark_completed, mark_failed, mark_started
    session = model = None
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, tl.LINK_PASS, session.profile)
        try:
            ensure_installed(tl.ENCODER_KEY, user=session.user, via='cam_analyzer',
                             console=lambda m: _console(session.user_id, m), redelivered=bool(self.request.retries))
        except ServiceNotReady as wait:
            set_session_progress(session_id, 1, str(wait))
            redeliver_later(self, wait)
        from ultralytics import YOLO
        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        model = YOLO(model_path_for(tl.ENCODER_KEY))
        _console(session.user_id, f"Raccords visuels des pistes : les bouts de piste relus dans les vidéos ({device})…")
        report = tl.link_session(session, tl.classifier_encoder(model, device),
                                 cancelled=lambda: _is_cancelled(session.user_id),
                                 progress=lambda share: set_session_progress(session_id, 100.0 * share))
        session.refresh_from_db(fields=['results_summary'])
        session.results_summary = {**(session.results_summary or {}), tl.LINK_PASS: report}
        session.save(update_fields=['results_summary'])
        mark_completed(session, tl.LINK_PASS, output_summary=report)
        _console(session.user_id, "Raccords visuels des pistes : " + ' · '.join(
            f"{position} {c['links']} raccords pour {c['tracks']} pistes (dont {c['adjacent']} jointifs)"
            for position, c in report['cameras'].items()) + " — servis si ⚑ Raccords visuels est ON, au prochain tracking")
        return {'session_id': session_id, **report}
    except Retry:
        raise
    except Exception as e:
        logger.error(f"compute_visual_track_links_task failed: {e}", exc_info=True)
        if session is not None:
            mark_failed(session, tl.LINK_PASS, str(e))
            _console(session.user_id, f"Raccords visuels des pistes : {e}")
        return {'error': str(e), 'session_id': session_id}
    finally:
        if model is not None:
            _unload_model(model)


@shared_task(bind=True)
def compute_object_dimensions_task(self, session_id: str):
    """Passe « Dimensions des objets » (CALCUL, CPU, rejouable) : hauteur RÉELLE de chaque objet,
    apprise sur ses vues proches contre la projection sol (`utils.object_dimensions`). Range les
    facteurs dans `config['object_scales']` — servis sous ⚑ object_dimensions par le tracking 360° et
    les indicateurs — et le rapport, contrôle 15-25 m compris, dans `results_summary`."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.object_dimensions import measure_object_scales
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, 'object_dimensions', session.profile)
        _console(session.user_id, "Dimensions des objets : hauteur apprise de près contre la projection sol…")
        table, report = measure_object_scales(session)
        if report.get('skipped'):
            mark_failed(session, 'object_dimensions', report['skipped'])
            _console(session.user_id, f"Dimensions des objets : {report['skipped']}")
            return {'session_id': session_id, **report}
        session.refresh_from_db(fields=['config', 'results_summary'])
        cfg = dict(session.config or {})
        cfg['object_scales'] = table
        rs = dict(session.results_summary or {})
        rs['object_dimensions'] = report
        session.config, session.results_summary = cfg, rs
        session.save(update_fields=['config', 'results_summary'])
        mark_completed(session, 'object_dimensions', output_summary=report)
        chk = report.get('check_15_25m') or {}
        _console(session.user_id,
                 f"Dimensions des objets : {report['kept']} objets mesurés sur {report['objects_seen_near']} "
                 f"vus de près ({report['too_few_views']} trop peu de vues, {report['out_of_bounds']} hors "
                 f"bornes) ; facteur relatif p10/p50/p90 {report.get('relative_p10_p50_p90')} ; contrôle "
                 f"15-25 m ({chk.get('objects')} objets) : écart à la projection sol {chk.get('mad_before')} → "
                 f"{chk.get('mad_after')} — servi si ⚑ Hauteur réelle de chaque objet est ON")
        _fp = report.get('footprint')
        if _fp:
            _console(session.user_id,
                     "Dimensions au détourage (rapport seul) : médianes des voitures par caméra — " + " · ".join(
                         f"{c} largeur {(v.get('width') or [None, None])[1]} m, longueur "
                         f"{(v.get('length_extent') or [None, None])[1]} m"
                         for c, v in (_fp.get('cars_by_camera') or {}).items() if v))
        return {'session_id': session_id, **report}
    except Exception as e:
        logger.error(f"compute_object_dimensions_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'object_dimensions', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_ground_relief_task(self, session_id: str):
    """Passe « Relief du sol » (CALCUL, réseau) : altitudes IGN de la zone du parcours, rangées en fichier
    (`utils.ground_relief`) et servies sous ⚑ ground_relief ; le rapport — étendue, et de combien ce terrain
    déplace un point à 10, 20 et 30 m — dans `results_summary['ground_relief']`."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.ground_relief import fetch_session_relief
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, 'ground_relief', session.profile)
        _console(session.user_id, "Relief du sol : altitudes IGN (LiDAR HD) de la zone du parcours…")
        report = fetch_session_relief(session)
        session.refresh_from_db(fields=['results_summary'])
        session.results_summary = {**(session.results_summary or {}), 'ground_relief': report}
        session.save(update_fields=['results_summary'])
        mark_completed(session, 'ground_relief', output_summary=report)
        _console(session.user_id,
                 f"Relief du sol : {report['cols']} × {report['rows']} altitudes au pas de {report['step_m']} m, de "
                 f"{report['altitude_m'][0]} à {report['altitude_m'][1]} m ; un point de la chaussée y bouge de "
                 + (" · ".join(f"{v['p50_m']} m à {reach} (un sur dix : plus de {v['p90_m']} m)"
                               for reach, v in report['effect'].items() if v) or "— (parcours trop court)")
                 + " — servi si ⚑ Relief du sol est ON, au prochain tracking")
        return {'session_id': session_id, **report}
    except Exception as e:
        logger.error(f"compute_ground_relief_task failed: {e}", exc_info=True)
        try:
            session = AnalysisSession.objects.get(pk=session_id)
            mark_failed(session, 'ground_relief', str(e))
            _console(session.user_id, f"Relief du sol : {e}")
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_camera_intrinsics_task(self, session_id: str):
    """Passe « Champ des caméras » (CALCUL, CPU) : champ de vue des caméras avant/arrière MESURÉ
    par la rotation vue dans l'image contre le cap GPS aux virages, et orientation de montage de
    toutes les caméras par le mouvement connu (contrôle : la caméra avant), stockés dans
    `results_summary['camera_intrinsics']` ; appliqués sous ⚑ measured_camera_fov et
    ⚑ measured_camera_yaw par `camera_geometry`. Détail : `utils.camera_intrinsics`."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.camera_intrinsics import measure_camera_intrinsics
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, 'camera_intrinsics', session.profile)
        _console(session.user_id, "Champ des caméras : rotation vue contre cap GPS aux virages…")
        report = measure_camera_intrinsics(session)
        measured = {p: report[p] for p in ('front', 'rear') if (report.get(p) or {}).get('fov_h')}
        yaws = {p: m['mount_yaw'] for p, m in report.items()
                if isinstance(m, dict) and 'yaw_deg' in (m.get('mount_yaw') or {})}
        if not measured and not yaws:
            reason = (report.get('front') or {}).get('skipped') or 'aucune caméra mesurée'
            mark_failed(session, 'camera_intrinsics', reason)
            _console(session.user_id, f"Champ des caméras : {reason} ({report.get('turn_windows')} virages)")
            return {'session_id': session_id, **report}
        session.refresh_from_db(fields=['results_summary'])
        rs = session.results_summary or {}
        rs['camera_intrinsics'] = report
        session.results_summary = rs
        session.save(update_fields=['results_summary'])
        summary = {p: {k: m.get(k) for k in ('fov_h_declared', 'fov_h', 'fov_v', 'scale', 'n')}
                   for p, m in measured.items()}
        for p, y in yaws.items():
            summary.setdefault(p, {}).update({'yaw_deg': y['yaw_deg'], 'yaw_prior_deg': y.get('yaw_prior_deg'),
                                              'yaw_applicable': y.get('applicable')})
        mark_completed(session, 'camera_intrinsics', output_summary=summary)
        ctl = report.get('yaw_control') or {}
        for p, y in yaws.items():
            _console(session.user_id,
                     f"Orientation [{p}] : {y['yaw_deg']}° mesurés (saisi {y.get('yaw_prior_deg')}°, "
                     f"sans distorsion {y.get('yaw_pinhole_deg')}°, tangage {y.get('pitch_deg')}°, "
                     f"k1 {y.get('k1')}, retard trace {y.get('lag_s')} s ; coût {y.get('cost_prior')} → "
                     f"{y.get('cost')}, netteté {y.get('rise_5deg')}"
                     + (", AU BORD de la grille" if y.get('at_bound') else "") + ")"
                     + (" — appliqué si ⚑ Orientation des latérales MESURÉE est ON"
                        if y.get('applicable') else " — non appliqué"))
            per = y.get('by_period') or []
            ok_per = [q['yaw_deg'] for q in per if q.get('measured')]
            if per:
                _console(session.user_id,
                         f"Orientation [{p}] par période ({len(ok_per)}/{len(per)} mesurées)"
                         + (f" : {min(ok_per)}° → {max(ok_per)}°" if ok_per else "")
                         + "".join(f" — RUPTURE entre {c['between'][0]:.0f} et {c['between'][1]:.0f} s "
                                   f"({c['yaw_before']}° → {c['yaw_after']}°, {c['delta_deg']:+.1f}°)"
                                   for c in (y.get('changes') or []))
                         + ("" if y.get('changes') else " — aucune rupture"))
        _console(session.user_id,
                 f"Orientation — contrôle caméra avant : {ctl.get('yaw_deg')}° "
                 + ("(OK)" if ctl.get('ok') else f"(ÉCHEC : écart > {ctl.get('max_deg')}°, latérales refusées)"))
        for p, m in measured.items():
            cross = m.get('lane_scale_cross_check')
            _console(session.user_id,
                     f"Champ des caméras [{p}] : {m['fov_h']}° H × {m['fov_v']}° V mesurés "
                     f"(fiche {m['fov_h_declared']}°, focale ×{m['scale']} sur {m['n']} virages, "
                     f"rapports p25-p75 {m['ratio_p25']}-{m['ratio_p75']})"
                     + (f" — recoupement voie + carte : {cross['fov_h']}°" if cross else "")
                     + " — appliqué si ⚑ Champ des caméras MESURÉ est ON")
        return {'session_id': session_id, **report}
    except Exception as e:
        logger.error(f"compute_camera_intrinsics_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'camera_intrinsics', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_visual_yaw_task(self, session_id: str):
    """Passe « Cap visuel » (CALCUL, CPU) : rotation de la navette vue par la caméra avant quand elle
    roule (focale mesurée), stockée dans `results_summary['visual_yaw']` ; intégrée par le filtre
    navette sous ⚑ visual_heading. Détail : `utils.visual_yaw`."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.visual_yaw import compute_visual_yaw, measure_gps_latency
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, 'visual_yaw', session.profile)
        _console(session.user_id, "Cap visuel : rotation vue par la caméra avant quand la navette roule…")
        # Sur une session neuve, la trace filtrée dont la mesure prend la vitesse n'existe pas encore : seul le
        # tracking, joué bien après, la calculait, et le premier « ▶ Calculs » échouait ici (2026-12-30).
        from .utils.ego_pose import compute_shuttle_filter
        from .utils.features import enabled as _feat_on
        if (_feat_on(session, 'shuttle_filter')
                and not ((session.results_summary or {}).get('shuttle_filter') or {}).get('track')):
            compute_shuttle_filter(session)
        data, report = compute_visual_yaw(session)
        if data is None:
            mark_failed(session, 'visual_yaw', report.get('skipped') or 'mesure impossible')
            _console(session.user_id, f"Cap visuel : {report.get('skipped')}")
            return {'session_id': session_id, **report}
        # la même rotation mesure le retard du GPS sur la vidéo (⚑ gps_latency l'applique)
        lat = measure_gps_latency(session, data)
        data['gps_latency'] = lat
        report['gps_latency_s'] = lat and lat['latency_s']
        if lat:
            _console(session.user_id,
                     f"Latence du GPS sur la vidéo : {lat['latency_s']:+.2f} s (corrélation {lat['r']}, "
                     f"{lat['r_at_zero']} sans décalage, {lat['samples']} instants en virage) — "
                     f"{'appliquée' if lat['applicable'] else 'NON applicable'} sous ⚑ Latence du GPS compensée")
        session.refresh_from_db(fields=['results_summary'])
        rs = session.results_summary or {}
        rs['visual_yaw'] = data
        session.results_summary = rs
        session.save(update_fields=['results_summary'])
        # La trace filtrée de la navette intègre cette rotation (⚑ visual_heading) : refaite ICI (2026-12-29),
        # parce que les passes qui suivent (plan de sol, recalage sur la voie, contrôle, correction ortho) la
        # lisent. Elle ne l'était qu'au tracking, après elles : toutes travaillaient sur la trace d'avant.
        if _feat_on(session, 'shuttle_filter'):
            compute_shuttle_filter(session)
        mark_completed(session, 'visual_yaw', output_summary=report)
        _console(session.user_id,
                 f"Cap visuel : {report['pairs']} paires analysées en roulant "
                 f"({round(100 * (report['lost_share'] or 0))} % inexploitables), rotation vue cumulée "
                 f"{report['rotation_total_abs_deg']}° (focale {report['fx_px']} px) — intégrée au filtre "
                 f"navette si ⚑ Cap visuel est ON")
        return {'session_id': session_id, **report}
    except Exception as e:
        logger.error(f"compute_visual_yaw_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'visual_yaw', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def live_analysis_task(self, session_id: str):
    """Analyse AU FIL DE LA LECTURE (étape 3 analyse incrémentale) : boucle qui suit le
    CURSEUR de lecture (posé en cache par l'endpoint `live_cursor`) et analyse les
    tranches du lookahead absentes du registre de couverture — modèles gardés chargés
    entre les itérations, ZÉRO GPU quand la zone est déjà couverte.

    Parité d'inférence avec l'analyse batch : mêmes conf/iou/imgsz/device, YOLO track
    (persist réinitialisé par tranche, comme le mode fenêtré), yolopv2 front + attribution
    de voie si le profil a un modèle route, distances/vitesses/TTC. Exclusions assumées :
    SAM3 (passe séparée), vidéo annotée. Sortie : curseur inactif > 90 s. Verrou cache
    (une instance par session). Les gid/indicateurs arrivent au prochain « Indicateurs »."""
    close_old_connections()
    import os
    import time
    import cv2
    import torch
    from .models import AnalysisSession, DetectionFrame
    from .utils.coverage import missing_ranges, add_coverage
    from .utils.distance_speed import (annotate_detections_with_distance,
                                       DEFAULT_FOV_V_DEG)

    session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
    profile = session.profile
    user_id = session.user_id
    if not profile:
        return {'error': 'no profile'}
    # Mécanique de suivi (verrou de lancement, verrou vivant et son battement, arrêt demandé,
    # refroidissement, inactivité 90 s, cession à l'analyse batch) : brique COMMUNE
    # `wama/common/services/playhead_follow.py` depuis le 2026-09-24, quand le transcriber en est
    # devenu le 2ᵉ utilisateur. Clés de cache INCHANGÉES (`cam_live_<nature>_<session>`) ; ce qui
    # reste ici est propre au cam_analyzer : les modèles, la tranche, la couverture.
    from wama.common.services.playhead_follow import Channel, follow

    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    state = {'model': None, 'road_segmenter': None}
    caps = {}
    slices_done = 0
    cams = []

    def start():
        from ultralytics import YOLO
        model_path = profile.model_path
        if not os.path.isabs(model_path):
            model_path = os.path.join(settings.BASE_DIR, model_path)
        state['model'] = YOLO(model_path)
        _road_raw = profile.road_model_path or ''
        if _road_raw and 'yolopv2' in os.path.basename(_road_raw).lower():
            try:
                from .utils.yolopv2_segmenter import YOLOPv2RoadSegmenter
                _rp = _road_raw if os.path.isabs(_road_raw) else os.path.join(settings.BASE_DIR, _road_raw)
                state['road_segmenter'] = YOLOPv2RoadSegmenter(_rp, device=device)
            except Exception:
                logger.warning('live: yolopv2 indisponible (analyse sans voies)', exc_info=True)
        _console(user_id, "Analyse live démarrée (suivra la lecture ; s'arrête après 90 s d'inactivité)")
        cams.extend(c for c in session.cameras.all() if getattr(c, 'video_file', None))

    def should_yield():
        # Les tâches BATCH sont PRIORITAIRES (même slot worker GPU) : si une analyse
        # est en attente/en cours, on rend le slot immédiatement — sinon elle restait
        # coincée en file > 5 min et le watchdog la marquait « worker mort »
        # (constat utilisateur 2026-07-19).
        _st = (AnalysisSession.objects.filter(pk=session_id)
               .values_list('status', flat=True).first())
        if _st in (AnalysisSession.Status.PENDING, AnalysisSession.Status.PROCESSING):
            _console(user_id, "Analyse batch détectée — mode Live suspendu (slot GPU rendu)")
            return True
        return False

    def step(cur):
        nonlocal slices_done
        model, road_segmenter = state['model'], state['road_segmenter']
        t0c = float(cur.get('t', 0.0))
        lookahead = min(30.0, float(cur.get('lookahead', 15.0)))
        scope = [[max(0.0, t0c - 1.0), t0c + lookahead]]
        worked = False
        for cam in cams:
            pos = cam.position
            fps_c = cam.fps or 12.0
            miss = missing_ranges(session, pos, scope, min_len=0.3)
            if not miss:
                continue
            a, b = miss[0]
            b = min(b, a + 6.0)              # tranche bornée par itération (réactivité)
            cap = caps.get(pos)
            if cap is None:
                cap = cv2.VideoCapture(cam.video_file.path)
                caps[pos] = cap
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or (cam.width or 384))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or (cam.height or 248))
            f0, f1 = int(a * fps_c), min(int(b * fps_c), max(total - 1, 0))
            if f1 < f0:
                continue
            imgsz = ((max(width, height) + 31) // 32) * 32
            fov_v = DEFAULT_FOV_V_DEG.get(pos, 60.0)
            kin = _track_kinematics(session)
            cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
            new_frames = []
            for fi in range(f0, f1 + 1):
                ok, img = cap.read()
                if not ok:
                    break
                res = model.track(
                    img, persist=(fi > f0),   # reset tracker en début de tranche (comme le batch fenêtré)
                    conf=0.10, iou=profile.iou_threshold, imgsz=imgsz,
                    device=device, verbose=False,
                    # contours à la taille de l'image, comme le traitement batch (`_track_base`)
                    **({'retina_masks': True} if profile.task_type == 'segment' else {}),
                )[0]
                dets = _extract_detections(res, height)
                if road_segmenter is not None and pos == 'front':
                    try:
                        dets.extend(road_segmenter.segment_frame(img))
                    except Exception:
                        pass
                if (pos == 'front' and dets
                        and any(d.get('class_name') == 'lane (yolopv2)' for d in dets)):
                    from .utils.lane_partition import (annotate_detections_with_lane,
                                                       find_shuttle_lane)
                    lane_polys = [d['polygon'] for d in dets
                                  if d.get('type') == 'road_mask'
                                  and d.get('class_name') == 'lane (yolopv2)'
                                  and isinstance(d.get('polygon'), list)]
                    if lane_polys:
                        annotate_detections_with_lane(
                            dets, lane_polys, find_shuttle_lane(lane_polys, width, height))
                annotate_detections_with_distance(dets, height, fov_v, fi / fps_c, kin)
                new_frames.append(DetectionFrame(
                    camera=cam, frame_number=fi,
                    timestamp=round(fi / fps_c, 4), detections=dets))
            if new_frames:
                DetectionFrame.objects.bulk_create(new_frames, ignore_conflicts=True)
                add_coverage(session, pos, [[f0 / fps_c, (f1 + 1) / fps_c]])
                slices_done += 1
                worked = True
        return worked

    try:
        _stop_reason = follow(Channel('cam_live', session_id), self.request.id, step,
                              on_start=start, should_yield=should_yield)
        if _stop_reason in ('cooldown', 'already_running'):
            # Cooldown post-préemption : sortie SILENCIEUSE — indispensable pour drainer un
            # éventuel arriéré de tâches empilées sans spam console ni churn de verrou.
            return {'skipped': _stop_reason}
        _console(user_id, f"Analyse live terminée ({slices_done} tranche(s) complétée(s))")
        # ── Enchaînement AUTO (validé utilisateur 2026-07-19) : si le live a produit,
        # relancer le TRACKING GLOBAL SEUL (gids + ancres + trajectoires lissées,
        # ~90 s CPU/DB) pour que les nouvelles détections rejoignent l'affichage
        # fusionné sans action manuelle. La phase prédiction TTC/PET (longue) reste
        # au bouton « Calculer les indicateurs ». GPU libéré AVANT (tracking sans GPU).
        if slices_done and _stop_reason != 'preempt':
            for cap in caps.values():
                try:
                    cap.release()
                except Exception:
                    pass
            caps = {}
            state['model'] = state['road_segmenter'] = None
            try:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
            _console(user_id, "Enchaînement auto : tracking 360° (gids + trajectoires lissées)…")
            try:
                _run_global_tracking(session)
            except Exception:
                logger.warning('live: enchaînement tracking échoué', exc_info=True)
        return {'session_id': session_id, 'slices': slices_done}
    except Exception as e:
        logger.error(f"live_analysis_task failed: {e}", exc_info=True)
        return {'error': str(e), 'session_id': session_id}
    finally:
        for cap in caps.values():
            try:
                cap.release()
            except Exception:
                pass
        state.clear()
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


@shared_task(bind=True)
def compute_temporal_segments_task(self, session_id: str):
    """Run temporal segment detection on existing DetectionFrames. Filters by
    profile.target_classes + confidence at read time."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed

    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        ok, err = _check_data_available(session, [])  # any camera is fine
        if not ok:
            mark_failed(session, 'temporal_segments', err)
            return {'error': err, 'session_id': session_id}

        _console(session.user_id, f"Recalcul temporal_segments")
        mark_started(session, 'temporal_segments', session.profile)
        n_segments = detect_temporal_segments(session)
        mark_completed(session, 'temporal_segments', output_summary={
            'count': n_segments,
            'target_classes': list(session.profile.target_classes or []),
            'confidence': session.profile.confidence,
        })
        _console(session.user_id, f"  temporal_segments : {n_segments} segments")
        return {'session_id': session_id, 'count': n_segments}
    except Exception as e:
        logger.error(f"compute_temporal_segments_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'temporal_segments', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_conflict_events_task(self, session_id: str):
    """Run conflict events computer on existing LaneEvents + DetectionFrames.
    Pre-requisite : LaneEvents must exist (front camera analysed)."""
    close_old_connections()
    from .models import AnalysisSession, LaneEvent
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed

    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        if not LaneEvent.objects.filter(camera__session=session).exists():
            err = "Aucun LaneEvent — lancer lane_events d'abord"
            mark_failed(session, 'conflicts', err)
            return {'error': err, 'session_id': session_id}

        _console(session.user_id, f"Recalcul conflict_events")
        mark_started(session, 'conflicts', session.profile)
        n_conflicts = _compute_conflict_events(session, session.intersection_windows or [])
        mark_completed(session, 'conflicts', output_summary={'count': n_conflicts})
        _console(session.user_id, f"  conflicts : {n_conflicts} conflit(s) détecté(s)")
        return {'session_id': session_id, 'count': n_conflicts}
    except Exception as e:
        logger.error(f"compute_conflict_events_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'conflicts', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


# Dimensions par défaut d'un passage piéton (m) si le profil n'en fournit pas.
# Normes FR indicatives ; surchargeables par une calibration manuelle précise.
CROSSING_DEFAULT_WIDTH_M = 4.0    # largeur en travers de la route (axe X)
CROSSING_DEFAULT_LENGTH_M = 2.5   # profondeur le long de la route (axe Y)

# Cadence d'inférence SAM3 dans les fenêtres. Un marquage est STATIQUE → inutile
# d'analyser à 12 fps : ~2 fps suffit largement pour détecter/calibrer, et divise
# la charge GPU (durée + risque de crash système) d'un ordre de grandeur.
SAM3_TARGET_FPS = 2.0
#: ⚑ sam3_shared_encoding : images de chaque caméra calculées aussi à l'ancienne (A/B, 2026-12-24).
SHARED_ENCODING_CHECK_FRAMES = 20


def _polygon_area(poly) -> float:
    """Aire d'un polygone image (shoelace) — sert à préférer le passage le mieux segmenté."""
    n = len(poly)
    a = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def _calibrate_from_crossing_polygons(session, camera, polygons, user_id,
                                      source='sam3_crossing_auto'):
    """
    Cœur PARTAGÉ (auto-scan DB + test 1-image) : depuis une liste de polygones de
    passage piéton (coords image), choisit le **mieux segmenté** (aire max) parmi
    ceux valides + à distance-échantillon plausible, enregistre l'homographie sol
    au profil (+ `geometry_enabled`) et retourne le meilleur `res` (ou None).

    N'effectue PAS la ré-annotation des distances : c'est au caller de le faire
    (l'auto-scan la fait déjà en aval). Voir CAM_ANALYZER_DISTANCE_DESIGN.md §3c.
    """
    profile = session.profile
    if not profile or not camera.width or not camera.height:
        return None
    import numpy as np
    from .utils.calibration import quad_from_polygon, homography_from_quad
    W = getattr(profile, 'crossing_total_width_m', None) or CROSSING_DEFAULT_WIDTH_M
    L = getattr(profile, 'crossing_total_length_m', None) or CROSSING_DEFAULT_LENGTH_M
    best, best_area = None, -1.0
    for poly in polygons:
        if not poly or len(poly) < 4:
            continue
        quad = quad_from_polygon(poly)
        if not quad:
            continue
        # 1) H dans le repère « passage à l'origine » (Y0=0).
        res0 = homography_from_quad(quad, W, L)
        if not res0:
            continue
        # 2) La distance du passage à la navette est INDÉTERMINÉE depuis l'image
        #    seule. Or décaler Y0 est une PURE translation du repère sol (T_k∘H).
        #    On ancre donc le repère pour que le bas-centre de l'image (sol le
        #    plus proche devant) tombe à ~`near_ground` (offset bas-de-vue→sol).
        H0 = np.asarray(res0['H'])
        pb = H0 @ np.array([camera.width / 2.0, camera.height - 1.0, 1.0])
        if abs(pb[2]) < 1e-9:
            continue
        yb0 = pb[1] / pb[2]
        near_ground = getattr(profile, 'ego_cam_to_bumper_m', None) or 2.0
        res = homography_from_quad(quad, W, L, near_distance_m=near_ground - yb0)
        if not res or not res.get('valid'):
            continue
        # Sanity finale : bas-centre plausible (devant, < 60 m).
        H = np.asarray(res['H'])
        p = H @ np.array([camera.width / 2.0, camera.height - 1.0, 1.0])
        if abs(p[2]) < 1e-9 or not (0.1 < p[1] / p[2] < 60.0):
            continue
        area = _polygon_area(poly)
        if area > best_area:
            best, best_area = res, area
    if best is None:
        return None
    # Stockage PAR CAMÉRA (par session) — plus sur le profil partagé (fin de la fuite).
    camera.ground_homography = {
        'homography': best['H'], 'source': source,
        'rms_error_m': best['rms_error_m'],
        'crossing': {'width_m': W, 'length_m': L},
    }
    camera.save(update_fields=['ground_homography'])
    if not profile.geometry_enabled:
        profile.geometry_enabled = True
        profile.save(update_fields=['geometry_enabled'])
        # Effet de bord sur le PROFIL (partagé entre sessions) : dit explicitement, et
        # désactivable par ⚑ sam3_homography sans toucher au profil (2026-09-05).
        _console(user_id, f"  ↳ profil « {profile.name} » : geometry_enabled forcé à True "
                          f"(homographie DLT consommée à l'analyse) — ⚑ sam3_homography la coupe.")
    _console(user_id, f"Calibration [{camera.position}] depuis passage piéton "
                      f"(aire {int(best_area)} px², RMS {best['rms_error_m']} m, {source})")
    return best


def _auto_calibrate_from_crossings(session, camera, user_id):
    """
    Auto-calibration de l'homographie sol depuis les passages piétons SAM3 déjà
    enregistrés en base (scan complet). Collecte les polygones `sam3_marking`
    'crossing' de la caméra → cœur partagé `_calibrate_from_crossing_polygons`.
    """
    from .models import DetectionFrame
    polys = []
    qs = DetectionFrame.objects.filter(camera=camera).only('detections')
    for df in qs.iterator():
        for d in (df.detections or []):
            if d.get('type') == 'sam3_marking' and 'cross' in (d.get('label') or '').lower():
                poly = d.get('polygon')
                if poly and len(poly) >= 4:
                    polys.append(poly)
    return _calibrate_from_crossing_polygons(session, camera, polys, user_id)


def _reannotate_ground_distances(camera, calib_entry):
    """
    Ré-annote les distances géométriques (dist_long/lat/euclid + ground_xy) sur les
    détections déjà stockées d'une caméra, via l'homographie calibrée — SANS relancer
    YOLO. Retourne le nombre de frames modifiées.
    """
    from .models import DetectionFrame
    from .utils.ground_projection import GroundProjector
    proj = GroundProjector(calib_entry, (camera.width, camera.height))
    if not proj.available:
        return 0
    n = 0
    for df in DetectionFrame.objects.filter(camera=camera).only('detections').iterator():
        dets = df.detections or []
        changed = False
        for det in dets:
            if det.get('type') in ('road_mask', 'sam3_marking'):
                continue
            bbox = det.get('bbox')
            if not (isinstance(bbox, (list, tuple)) and len(bbox) >= 4):
                continue
            g = proj.distances_for_bbox(bbox)
            if g:
                det.update(g)
                changed = True
        if changed:
            df.detections = dets
            df.save(update_fields=['detections'])
            n += 1
    return n


def _free_memory_before_sam3(user_id=None):
    """Nettoyage VRAM/RAM avant SAM3 (gros modèle, sujet aux crashes GPU) : décharge le
    modèle yolopv2 gardé en cache (keep_loaded, hors model_manager) + cleanup agressif du
    model_manager (modèles idle, GPU cache, GC ×3). Non bloquant."""
    try:
        from .utils.yolopv2_segmenter import clear_model_cache
        clear_model_cache()
    except Exception:
        logger.debug('clear yolopv2 cache failed', exc_info=True)
    try:
        from wama.model_manager.services import get_memory_cleaner
        get_memory_cleaner().aggressive_cleanup()
    except Exception:
        logger.debug('aggressive_cleanup failed', exc_info=True)
    try:
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass
    if user_id:
        try:
            _console(user_id, "VRAM/RAM nettoyées avant SAM3 (modèles déchargés)")
        except Exception:
            pass


def _run_global_tracking(session):
    """Cœur PARTAGÉ du tracking 360° : annote les gids/classes stables/trajectoires
    lissées (world_en) + persiste stationnaires et ancres dans results_summary, avec
    marquage de la passe `global_tracking` (panneau pipeline). Appelé par
    « Calculer les indicateurs », par la passe pipeline dédiée, et par
    l'enchaînement auto de fin de mode Live. Retourne le dict du tracker."""
    from .utils.multicam_tracker import annotate_global_tracks
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    try:
        mark_started(session, 'global_tracking', session.profile)
        # Bascules de CALCUL vues par CE calcul (lues au départ) : les Indicateurs réutilisent le
        # tracking tant qu'elles n'ont pas changé (`pass_tracking.tracking_is_current`).
        from .utils.features import compute_snapshot as _compute_snapshot
        _features_seen = _compute_snapshot(session)
        # La navette filtrée, le plan de sol et les mesures apprises — les entrées de CE calcul, préparées
        # comme pour un essai de bascules (`utils.flag_campaign`) : une seule écriture de cet ordre.
        from .utils.homography_estimator import with_learned_measures
        from .utils.tracking_inputs import prepare_tracking_inputs
        _basis, _measure_states, _outdated = prepare_tracking_inputs(
            session, _features_seen, lambda message: _console(session.user_id, message))
        _gt = annotate_global_tracks(session)
        if not isinstance(_gt, dict):          # 0 = prérequis manquants (GPS…)
            mark_failed(session, 'global_tracking', 'prérequis manquants (GPS/détections)')
            return {'tracks': 0}
        stat = _gt.get('stationary_gids', [])
        rs = session.results_summary or {}
        rs['stationary_global_tracks'] = stat
        # Immobiles COMPACTS : référence de la calibration sol (2026-10-01), distincte des garés.
        rs['calibration_reference_gids'] = _gt.get('calibration_reference_gids') or []
        # Ancres monde des stationnés (lat/lon, médiane du track) : l'affichage dessine
        # les garés à position FIXE au lieu de la reconstruction par frame (jitter).
        rs['stationary_anchors'] = _gt.get('stationary_anchors', {})
        # Compteurs de SOURCE de placement (G7 rendu visible) : un A/B ne vaut que si l'on
        # sait quelle part des détections est réellement passée par la projection sol.
        rs['placement_sources'] = _gt.get('placement_sources') or {}
        # ⚑ ground_relief : ce que le terrain a déplacé dans CE calcul — ou, cochée sans altitudes, qu'il est plat
        rs['relief_applied'] = _gt.get('relief')
        if _features_seen.get('ground_relief'):
            _rl = rs['relief_applied']
            _console(session.user_id, "⚑ Relief du sol est ON mais la passe « Relief du sol » n'a rien rangé : ce "
                     "calcul suppose un sol plat" if _rl is None else
                     f"Relief du sol : {_rl['placed']} points au sol suivis sur le terrain, déplacés de "
                     f"{_rl['shift_p50_m']} m en médiane (un sur dix : plus de {_rl['shift_p90_m']} m) ; "
                     f"{_rl['unreached']} hors de portée, placés par la hauteur de boîte"
                     + (f" ; {_rl['flat']} restés sur un sol plat, faute d'altitude" if _rl['flat'] else ''))
        _dims = rs.get('object_dimensions') or {}
        if _features_seen.get('object_dimensions') and _dims and (
                bool(_dims.get('on_terrain')) != (rs['relief_applied'] is not None)):
            _console(session.user_id, "⚑ Hauteur réelle de chaque objet : hauteurs apprises "
                     + ("sur le terrain, ce calcul suppose un sol plat" if _dims.get('on_terrain') else
                        "sur un sol plat, ce calcul suit le terrain") + " — relancer « Dimensions des objets »")
        # Biais de DISTANCE par portée (2026-10-05), mesuré AUTOMATIQUEMENT sur les garés de ce calcul,
        # par caméra et par méthode : persisté dans la config pour que ⚑ range_correction l'applique au
        # calcul SUIVANT — rien à saisir pour une nouvelle vue caméra. Le rapport complet (dont le
        # résiduel corrigé, contrôle automatique) va au résumé ; une ligne par caméra en console.
        _rb = _gt.get('range_bias') or {}
        # sous ⚑ stable_learned_measures, une mesure gardée n'est pas remplacée : celle de ce calcul reste au
        # résumé et en console, comme contrôle
        _op = _gt.get('offset_pitch') or {}
        _config_next = with_learned_measures(session.config, _basis, _measure_states, {
            'range_bias': {p: {k: v[k] for k in ('ground', 'box', 'objects', 'reference', 'pitch_deg') if k in v}
                           for p, v in _rb.items()},
            'offset_pitch': _op})
        _config_changed = bool(_outdated) or _config_next != (session.config or {})
        session.config = _config_next
        rs['learned_measures'] = {'states': _measure_states, **({'previous': _outdated} if _outdated else {})}
        if 'kept' in _measure_states.values():
            _console(session.user_id, "Mesures apprises gardées (⚑ Mesures apprises gardées d'un tracking à "
                     "l'autre) : celles que dit ce calcul sont un contrôle, le suivant ne les appliquera pas.")
        if _rb:
            rs['range_bias'] = _rb

            def _fmt(curve):
                return ' / '.join(f"{b['ratio']:.2f}" if b.get('ratio') else '—' for b in (curve or []))
            for _p, _v in _rb.items():
                _console(session.user_id,
                         f"Biais de distance {_p} ({_v.get('objects')} garés) — mesuré / vrai par tranche "
                         f"4-10…30-40 m : sol {_fmt(_v.get('ground'))} · hauteur de boîte {_fmt(_v.get('box'))}"
                         + (f" · après correction : sol {_fmt(_v['ground_corrige'])}" if _v.get('ground_corrige') else '')
                         + (f", boîte {_fmt(_v['box_corrige'])}" if _v.get('box_corrige') else ''))
        # ⚑ range_curve_same_pitch : courbes sol ramenées au tangage où elles ont été apprises, et celles
        # tenues à l'écart faute de connaître ce tangage — elles attendent la courbe apprise ici.
        for _p, (_h, _now, _learned) in (_gt.get('range_curves_shifted') or {}).items():
            _console(session.user_id,
                     f"Courbe de portée {_p} : projection à {_now}° ramenée à {_learned}°, tangage où la "
                     f"courbe a été apprise")
        for _p, (_learned, _now) in (_gt.get('range_curves_held') or {}).items():
            _console(session.user_id,
                     f"Courbe de portée sol {_p} non appliquée : tangage d'apprentissage inconnu (courbe "
                     f"d'avant le 2026-12-20) — la courbe apprise ici servira au suivant")
        # Accord de DISTANCE entre caméras (2026-10-05, métrique #5) : un objet vu par deux caméras doit
        # être placé au même endroit par les deux. Mesure seule, au résumé et en console.
        _ca = _gt.get('camera_agreement') or {}
        if _ca.get('pairs'):
            rs['camera_agreement'] = _ca
            _console(session.user_id,
                     "Accord de distance entre caméras (B place à × la distance de A) : " + " · ".join(
                         f"{k} {v['ratio']:.2f} ({v['objects']} objets, écart {v['gap_m']} m)"
                         for k, v in _ca['pairs'].items())
                     + (f" — échelle relative à {_ca['anchor']} : " + ", ".join(
                         f"{c} {v['scale']:.2f}" for c, v in sorted(_ca['scales'].items()))
                        if _ca.get('scales') else ''))
        if 'anchor_choice' in _ca and not _ca.get('anchor'):
            _console(session.user_id, "Caméra de référence : aucune ne voit assez de véhicules garés de près — les "
                                      "inclinaisons ne sont pas réglées par ce calcul (celles d'un calcul précédent, "
                                      "réglées par la même règle, restent)")
        elif _ca.get('anchor_choice'):   # ⚑ steady_reference_camera
            _console(session.user_id, f"Caméra de référence : {_ca['anchor']} — écart entre ses deux distances, "
                     "chance d'être la mieux accordée, garés vus : " + " · ".join(
                         f"{c} {v['gap']:.3f} [{v['low']:.3f} ; {v['high']:.3f}], {100 * v['chance']:.0f} %, "
                         f"{v['objects']}" for c, v in _ca['anchor_choice'].items()))
        # Tangage qui annule l'écart d'écartement des garés avec l'ancre (2026-10-05) : persisté dans la
        # config pour que ⚑ offset_pitch_calib l'applique au calcul SUIVANT, comme le biais par portée.
        if _op:
            rs['offset_pitch'] = _op
            _console(session.user_id, "Inclinaison qui annule l'écart d'écartement des garés : " + " · ".join(
                f"{p} {v['from_deg']}° → {v['pitch_deg']}° (écart {v['gap_before_m']:+.2f} → "
                f"{v['gap_after_m']:+.2f} m, {v['objects']} garés, réf. {v['anchor']})" for p, v in _op.items()))
        # ⚑ marking_pitch (2026-12-23) : le tangage mesuré sur la longueur des bandes, servi à CE calcul —
        # dit en console pour qu'on sache sous quelle inclinaison chaque caméra a placé ses objets
        rs['marking_pitch_applied'] = _gt.get('marking_pitch_applied') or {}
        if rs['marking_pitch_applied']:
            _console(session.user_id, "Inclinaison mesurée sur la longueur des bandes de passage piéton, "
                     "servie à ce calcul (⚑ marking_pitch) : " + " · ".join(
                         f"{p} {v}°" for p, v in sorted(rs['marking_pitch_applied'].items())))
        # Garés comptés deux fois (ancres < 2 m) et bilans des leviers ⚑ parked_long_exposure / ⚑
        # trajectory_twin_merge (2026-10-07) : calculés par le tracker, jusque-là ni au résumé ni en console.
        rs['parked_twins'] = _gt.get('parked_twins')
        # Les mêmes paires par NATURE (2026-10-28) : seules les « suspects » sont un garé compté deux fois.
        rs['parked_twin_kinds'] = _gt.get('parked_twin_kinds')
        rs['parked_twin_merge'] = _gt.get('parked_twin_merge')
        # Cap des garés par l'espacement de leur rangée (2026-10-29) — mesuré toujours, appliqué sous ⚑.
        rs['parked_row_kinds'] = _gt.get('parked_row_kinds')
        rs['parked_long_exposure'] = _gt.get('parked_long_exposure')
        rs['trajectory_twins'] = _gt.get('trajectory_twins')
        _ptk = _gt.get('parked_twin_kinds') or {}
        _ptm = _gt.get('parked_twin_merge')
        _console(session.user_id, f"Garés : {len(_gt.get('stationary_gids') or [])} — "
                 f"en double : {_ptk.get('suspects', '?')} suspects (paires à moins de 2 m : "
                 f"{_gt.get('parked_twins')}, dont {_ptk.get('same_image', 0)} vues dans une même image = deux "
                 f"voitures, {_ptk.get('distinct_passes', 0)} passages distincts)"
                 + (f" · réunis : {_ptm['merged']} en {_ptm['objects']} garés" if _ptm else '')
                 + (" · rangées : {angled} en bataille, {parallel} en créneau, {unknown} indécis".format(
                     **_gt['parked_row_kinds']) if _gt.get('parked_row_kinds') else '')
                 + (f" · pose longue : {_gt['parked_long_exposure']}" if _gt.get('parked_long_exposure') else '')
                 + (f" · trajectoires jumelles : {_gt['trajectory_twins']}" if _gt.get('trajectory_twins') else ''))
        _po = (_ca.get('parked_offsets') or {}).get('gaps') or {}
        if _po:
            rs['camera_agreement'] = _ca
            _console(session.user_id,
                     "Écartement des garés à la trajectoire selon la caméra (B écarte de plus que A) : "
                     + " · ".join(f"{k} {v['median_m']:+.2f} m ({v['objects']} garés)" for k, v in _po.items()))
        # POURQUOI le filtre des garés a écarté (2026-09-09). « 77 stationnés détectés » ne
        # disait pas si les 4113 autres étaient mobiles, vus trop brièvement, ou trop étalés —
        # et l'ignorer a fait conclure faux DEUX fois depuis les données persistées. Un filtre
        # qui retient 1,8 % de ses candidats doit dire par quelle porte sortent les autres.
        rs['stationary_rejects'] = _gt.get('stationary_rejects') or {}
        rs['stationary_rule'] = _gt.get('stationary_rule')
        # Pourquoi CE véhicule hors voies n'est pas garé (2026-10-13) : sa porte, son déplacement robuste,
        # sa vitesse et le chemin de la navette sur le même intervalle — le compteur global ne répondait
        # pas à « pourquoi ce garé bouge-t-il encore ? ». Les seuls « hors voies » (~1700 sur 4da52df3).
        _gates = _gt.get('stationary_gate_by_gid') or {}
        rs['parked_motion_by_gid'] = {
            str(g): [_gates.get(g)] + [round(float(x), 2) for x in m]
            for g, m in (_gt.get('stationary_motion_by_gid') or {}).items()}
        rs['parked_motion_stats'] = _gt.get('stationary_motion_stats') or {}
        _ms = rs['parked_motion_stats']
        if _ms.get('absolute_moving'):
            _console(session.user_id,
                     f"Garés — jugés en mouvement par la garde absolue : {_ms['absolute_moving']} ; "
                     "le resteraient contre la navette (part de son chemin) : " + ", ".join(
                         f"{s} → {n}" for s, n in _ms.get('still_moving_vs_shuttle', {}).items()))
        # État d'un calcul PRÉCÉDENT (2026-09-30) : gids et positions monde que ce calcul ne
        # réécrit pas, donc PÉRIMÉS — retirés au lieu de survivre. 0 attendu au 2ᵉ calcul d'affilée.
        # Contrôle qualité par caméra (2026-09-30) : objets placés derrière leur caméra
        # (impossible) et écart étiquette ↔ position dessinée — lisible à chaque calcul.
        _cc = _gt.get('camera_consistency') or {}
        rs['camera_consistency'] = _cc
        if _cc:
            _console(session.user_id, "Cohérence caméra ↔ position : " + " · ".join(
                f"{c} {v['behind_share'] * 100:.1f} % derrière"
                + (f", écart de profondeur méd. {v['depth_rel_err_median'] * 100:.0f} %"
                   if v.get('depth_rel_err_median') is not None else '')
                for c, v in _cc.items()))
        # Véhicules en mouvement placés HORS de la chaussée, par portée (métrique #7, 2026-12-18) : ce
        # que l'on voit vu de dessus — l'A/B de tout levier de distance lointaine.
        _or = _gt.get('off_road') or {}
        rs['off_road'] = _or
        if _or.get('all'):
            _console(session.user_id, "Mobiles hors chaussée (positions affichées ; > 3 m du bord, ce que "
                                      "l'emprise IGN n'explique plus) : " + " · ".join(
                f"{b['lo']:.0f}-{b['hi']:.0f} m {b['far_off_share'] * 100:.1f} % (n={b['n']}, "
                f"sortie p90 {b['off_p90_m']} m)" for b in _or['all'] if b['n']))
        # Le sens de l'erreur de PORTÉE (métrique #9, 2026-12-20) : par caméra, la part trop près / trop loin
        # de la chaussée que son rayon traverse.
        for _p, _bands in sorted((_or.get('ray_by_camera') or {}).items()):
            _cells = [f"{b['lo']:.0f}-{b['hi']:.0f} m trop près {b['too_near_share'] * 100:.0f} % / trop loin "
                      f"{b['too_far_share'] * 100:.0f} % (n={b['judged']})" for b in _bands if b['judged']]
            if _cells:
                _console(session.user_id, f"Portée contre la chaussée du rayon, {_p} : " + " · ".join(_cells))
        # Continuité de suivi (2026-10-01) : chaînes éclatées, doublons probables entre caméras, et
        # pourquoi le recollement n'a pas eu lieu — l'A/B de tout levier du tracking.
        _ct = _gt.get('continuity') or {}
        rs['tracking_continuity'] = _ct
        if _ct:
            _sd = _ct.get('stitch') or {}
            _console(session.user_id,
                     f"Continuité du suivi : {_ct.get('chain_splits')}/{_ct.get('chains')} chaînes de "
                     f"détecteur éclatées · {_ct.get('cross_camera_close_pairs')} paires proches entre "
                     f"caméras (doublons probables ; {_ct.get('same_camera_close_pairs')} paires proches "
                     f"de vrais voisins) · {_ct.get('relay_breaks')} relais ratés · recollement : "
                     + ", ".join(f"{k} {v}" for k, v in sorted(_sd.items())))
        if _features_seen.get('visual_track_links'):
            _lk = _ct.get('links')
            _console(session.user_id, "⚑ Raccords visuels est ON mais la passe « Raccords visuels des pistes » n'a rien "
                     "rangé : ce calcul s'en passe" if _lk is None else
                     f"Raccords visuels : {_lk['recognised']} pistes raccordées reconnues sur {_lk['expected']}"
                     + (" — la détection a été refaite depuis la passe, à relancer" if not _lk['recognised'] else ''))
        _st = _gt.get('stale_fields_reset') or {}
        rs['stale_fields_reset'] = _st
        if _st.get('dropped_gid') or _st.get('dropped_world_en'):
            _console(session.user_id,
                     f"Tracking 360° : état périmé d'un calcul précédent retiré — "
                     f"{_st.get('dropped_gid', 0)} identifiants de track, "
                     f"{_st.get('dropped_world_en', 0)} positions monde.")
        # Métrique A/B objective de cohérence de placement (étalement monde des
        # stationnés autour de leur barycentre — 0 = idéal). Persistée pour trancher
        # la bascule ⚑ auto_ground_calib ON/OFF sur un CHIFFRE, pas « à l'œil ».
        _ps = _gt.get('placement_spread')
        if _ps:
            rs['placement_spread'] = _ps
        # A/B de la bascule d'affichage des grandes boîtes faibles : ce qu'elle masque, par caméra
        _wl = _gt.get('untracked_weak_large')
        if _wl is not None:
            rs['untracked_weak_large'] = _wl
        # Branches d'intersection APPRISES DU TRAFIC (world_en fraîchement écrits) —
        # remplace la bande perpendiculaire symétrique quand des croisants sont observés.
        try:
            from .utils.features import effective as _feff
            if _feff(session).get('learned_branches', True):
                from .utils.intersection_branches import learn_branches
                rs['intersection_branches'] = learn_branches(session)
        except Exception:
            logger.warning('learn_branches failed (non-blocking)', exc_info=True)
        # Marquages SAM3 agrégés en monde (stop_line/crossing/lignes) — bornes réelles
        # d'intersection + axe de branche SANS trafic (complément des branches apprises).
        try:
            if _feff(session).get('world_markings', True):
                from .utils.marking_world import aggregate_markings
                rs['intersection_markings'] = aggregate_markings(session)
        except Exception:
            logger.warning('aggregate_markings failed (non-blocking)', exc_info=True)
        session.results_summary = rs
        session.save(update_fields=['results_summary', 'config'] if _config_changed else ['results_summary'])
        mark_completed(session, 'global_tracking', output_summary={
            'tracks': _gt['tracks'], 'stationary': len(stat), 'features': _features_seen})
        _console(session.user_id,
                 f"Tracking multi-caméra : {_gt['tracks']} tracks globaux (hand-off), "
                 f"{len(stat)} véhicules stationnés détectés.")
        _rej = _gt.get('stationary_rejects') or {}
        if _rej:
            _tr = sum(_rej.values()) or 1
            _console(session.user_id,
                     "Garés — pourquoi le filtre écarte"
                     f" (règle : {_gt.get('stationary_rule') or 'etalement'}) : " + ", ".join(
                         f"{k} {v} ({100.0 * v / _tr:.0f} %)"
                         for k, v in sorted(_rej.items(), key=lambda kv: -kv[1]))
                     + " — un seuil qui écarte l'essentiel de ses candidats se juge sur CETTE "
                       "répartition, pas sur le nombre de retenus.")
        _srcs = _gt.get('placement_sources') or {}
        if _srcs:
            _tot = sum(_srcs.values()) or 1
            _console(session.user_id,
                     "Source de placement : " + ", ".join(
                         f"{k} {v} ({100.0 * v / _tot:.0f} %)" for k, v in sorted(_srcs.items()))
                     + " — un A/B ⚑ ne compare deux configs que si ces parts sont connues (G7).")
        if _wl:
            _console(session.user_id,
                     "Grandes boîtes faibles sans piste (> 25 % de l'image, confiance < 0,35 ; masquées à "
                     "l'affichage par ⚑ « Masquer les grandes boîtes faibles sans piste ») : " + ", ".join(
                         f"{k} {v}" for k, v in sorted(_wl.items()))
                     + " — le tracking ne les associe pas : la bascule ne change que l'affichage.")
        # Métrique A/B chiffrée en console : étalement monde des stationnés (cohérence de
        # placement). À relever en faisant varier la SOURCE du plan de sol (pinhole →
        # ⚑ auto_ground_calib → ⚑ depth_estimation) pour décider sur un chiffre — plus bas =
        # meilleur. Le détail par track est dans results_summary.
        _agg = ((_gt.get('placement_spread') or {}).get('aggregate')) or {}
        if _agg.get('n_tracks'):
            try:
                _ff = _feff(session)
                _gcon = _ff.get('auto_ground_calib', False)
                _dcon = _ff.get('depth_estimation', False)
            except Exception:
                _gcon = _dcon = False
            # Source effective du plan de sol pour cet A/B : profondeur > homographie > pinhole.
            _gsrc = 'profondeur' if _dcon else ('homographie' if _gcon else 'pinhole')
            _console(session.user_id,
                     f"Cohérence placement (plan de sol : {_gsrc}) : "
                     f"étalement stationnés RMS médian {_agg['rms_median_m']:.2f} m sur "
                     f"{_agg['n_tracks']} garés (p90 {_agg['rms_p90_m']:.2f} m) — plus bas = meilleur.")
        # ── Profondeur (⚑ depth_estimation), usages parallèles §[E] : cross-check distance
        # (usage 3) + confirmation reflets (usage 1). ÉTAGE 2 (CALCULS) : PURE LECTURE du champ
        # `depth_distance_m` déjà écrit par l'ÉTAGE 1 (passe `depth`, GPU, amont) — aucune inférence
        # ici, donc CPU-safe (exécutable sous WSL2). Chaque usage écrit SA ligne A/B console ;
        # aucune source existante basculée (chemin OFF intact). Sans passe `depth`, le rapport est
        # simplement vide.
        try:
            if _feff(session).get('depth_estimation', False):
                from .utils.depth_estimator import depth_distance_report
                _dr = depth_distance_report(session)
                if _dr:
                    rs = session.results_summary or {}
                    rs['depth_report'] = _dr
                    session.results_summary = rs
                    session.save(update_fields=['results_summary'])
        except Exception:
            logger.warning('depth_distance_report failed (non-blocking)', exc_info=True)
        return _gt
    except Exception as e:
        try:
            mark_failed(session, 'global_tracking', str(e))
        except Exception:
            pass
        raise


@shared_task(bind=True)
def compute_global_tracking_task(self, session_id: str):
    """Passe pipeline découplée « Tracking 360° » : gids + ancres + trajectoires
    lissées, SANS la phase prédiction TTC/PET (la partie longue). CPU/DB seulement."""
    close_old_connections()
    from .models import AnalysisSession
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        r = _run_global_tracking(session)
        return {'session_id': session_id, 'tracks': r.get('tracks', 0)}
    except Exception as e:
        logger.error(f"compute_global_tracking_task failed: {e}", exc_info=True)
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_ortho_recalage_task(self, session_id: str):
    """Étape 2b — recalage ABSOLU par marquages ortho : segmente les passages piétons
    sur l'orthophoto IGN (SAM3, GPU + réseau), les matche avec les crossings caméra
    (marking_world) et mesure l'offset de recalage par intersection. RAPPORT seul —
    l'offset est stocké mais PAS appliqué au positionnement (validation d'abord).
    Passe `ortho_recalage` du pipeline depuis le 2026-09-28 (elle n'était qu'un bouton du panneau
    Calibration, invisible du volet des passes)."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.ortho_markings import segment_ortho_crossings, match_recalage
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        uid = session.user_id
        mark_started(session, 'ortho_recalage', session.profile)
        # Marquages caméra agrégés en monde : la passe les (re)calcule elle-même — elle ne dépend
        # plus du tracking pour cela (2026-09-29, cf. `pass_tracking.PASSES`).
        from .utils.marking_world import aggregate_markings
        rs0 = session.results_summary or {}
        rs0['intersection_markings'] = aggregate_markings(session)
        session.results_summary = rs0
        _console(uid, "Recalage ortho : segmentation SAM3 des passages piétons sur l'orthophoto…")
        oc = segment_ortho_crossings(session)
        n_cross = sum(len(v) for v in {tuple(sorted(w)): v for w, v in oc.items()}.values())
        rec = match_recalage(session, oc)
        rs = session.results_summary or {}
        rs['ortho_markings'] = oc
        rs['ortho_recalage'] = rec
        session.results_summary = rs
        session.save(update_fields=['results_summary'])
        g = rec.get('global')
        mark_completed(session, 'ortho_recalage', output_summary={
            'ortho_crossings': n_cross, 'matched': (g or {}).get('n', 0),
            'windows': len(rec.get('per_window') or {})})
        if g:
            import math as _m
            _console(uid, f"Recalage ortho : offset mesuré {_m.hypot(g['de_m'], g['dn_m']):.1f} m "
                          f"(E {g['de_m']:+.1f} / N {g['dn_m']:+.1f}, {g['n']} appariements) — "
                          f"application via « Correction de trajectoire » (bascule ⚑).")
        else:
            _console(uid, f"Recalage ortho : {n_cross} passages piétons ortho détectés, "
                          f"aucun appariement avec les crossings caméra (relancer le tracking ?).")
        return {'session_id': session_id, 'ortho_crossings': n_cross, 'recalage': rec.get('global')}
    except Exception as e:
        logger.error(f"compute_ortho_recalage_task failed: {e}", exc_info=True)
        try:
            _s = AnalysisSession.objects.get(pk=session_id)
            mark_failed(_s, 'ortho_recalage', str(e))
            _console(_s.user_id, f"Recalage ortho : échec ({e})")
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


def ortho_correction_message(dec, rep, n_masks, n_passes, n_windows):
    """Ligne de console de la correction ortho PAR PASSAGE. Le biais caméra est LE LONG DE LA
    MARCHE (`along_m`) ; sans ancre, le rapport n'a ni `mean_alpha` ni décalage — la ligne le dit
    au lieu de tomber (2026-10-01 : un `de_m` de l'ancien format avait fait échouer la passe APRÈS
    l'enregistrement de ses ancres). Sous ⚑ abeam_anchors (`rep['source'] == 'abeam'`), la part commune
    est celle de la NAVETTE (antenne, montage, latence), les ancres pèsent entier, et le contrôle par
    la caméra avant est dit ; sous ⚑ abeam_front_fallback (`rep['fallback']`), les passages repris par la
    caméra avant aussi."""
    cam = dec.get('camera') or {}
    abeam = rep.get('source') == 'abeam'
    common = ("part commune à tous les passages (antenne, montage des caméras, latence)" if abeam
              else "biais caméra")
    head = (f"Correction de trajectoire{' (navette au niveau du passage piéton)' if abeam else ''} : "
            f"{n_passes}/{n_windows} passages mesurés ; {common} "
            f"{float(cam.get('along_m') or 0.0):+.2f} m le long de la marche (non appliquée)")
    fallback = rep.get('fallback') if abeam else None
    # ⚑ abeam_front_fallback : dit même quand aucun passage n'en avait besoin, et pourquoi il n'a rien
    # repris quand la caméra avant ne le pouvait pas
    said = ''
    if fallback is not None:
        shifts = [p['shift_m'] for p in fallback.get('passes') or []]
        if fallback['anchors']:
            said = (f" ; dont {fallback['anchors']} passages sans ancre au niveau, corrigés par la caméra "
                    f"avant (fenêtres {', '.join(fallback['windows'])}"
                    + (f", de {min(shifts):.1f} à {max(shifts):.1f} m" if shifts else '')
                    + f", atténués par le masque de ciel, {n_masks} masques satellite)")
        elif fallback.get('reason'):
            said = f" ; repli par la caméra avant impossible : {fallback['reason']}"
        elif fallback.get('separable') is False:
            said = (" ; repli par la caméra avant impossible : ses passages sont d'un seul sens, sa part "
                    "commune et l'erreur GPS indiscernables")
        else:
            said = " ; aucun passage laissé sans ancre au niveau"
    if not cam.get('separable') and not (fallback or {}).get('anchors'):
        return head + (f" — passages d'un seul sens : {common} et erreur GPS indiscernables, "
                       "aucune correction appliquée" + said + ".")
    if not rep.get('n_anchors'):
        return head + " — aucune ancre" + said + "."
    weight = ("à poids entier" if abeam else
              f"atténuation moyenne ×{rep.get('mean_alpha', 1.0):.2f} ({n_masks} masques satellite)") + said
    check = rep.get('front_check') or {}
    control = (f" Contrôle indépendant, écart de la caméra avant sur {check['passes']} passages ancrés : "
               f"dispersion {check['sd_before_m']} m sans correction → {check['sd_after_m']} m avec "
               f"(plus bas = meilleur)." if check.get('sd_after_m') is not None else '')
    return (head + f" ; correction GPS sur {rep['n_anchors']} passages — moy {rep['mean_shift_m']:.1f} m, "
            f"max {rep['max_shift_m']:.1f} m, {weight} — appliquée si ⚑ Recalage GPS par marquages ortho "
            f"est ON." + control)


def ortho_correction_anchors(session, abeam, fallback_on):
    """Les ancres de la correction ortho, sans rien écrire (lu par `compute_ortho_correction_task`).

    `abeam` (⚑ abeam_anchors, 2026-12-23) : les ancres viennent des passages AU NIVEAU du passage piéton
    (caméras latérales, passe « Contrôle des caméras »), où l'erreur de distance des caméras s'annule et
    où chaque passage dit son incertitude — à poids entier (aucun masque de ciel : l'atténuation
    compensait le bruit d'une mesure à distance, que celle-ci n'a pas). Sinon, PAR PASSAGE vu par la
    caméra avant (2026-10-01 : l'agrégation par lieu de `match_recalage` faisait de 14 traversées du même
    carrefour une seule mesure, classée en biais caméra — correction nulle partout), atténuées par le
    masque de ciel.
    `fallback_on` (⚑ abeam_front_fallback, 2026-12-23, demande de Fabien) : sous `abeam`, les passages
    qu'aucune ancre au niveau n'atteint reprennent l'ancre de la caméra avant — calculée par le MÊME
    chemin que sans `abeam` (`front`, ci-dessous), gardée par `trajectory_offset.fill_unreached`.

    Rend {'reason'} (rien au niveau d'un passage piéton : la passe échoue en le disant, repli compris)
    ou {'passes', 'measure', 'dec', 'anchors', 'masks', 'report'} ; `report['front_check']` contrôle les
    SEULES ancres au niveau (celles de repli viennent de la caméra avant elle-même), `report['fallback']`
    dit le repli, ses échecs compris."""
    import math
    from wama_data.functions.driving.trajectory_offset import (
        decompose_passes, build_anchors, correction_report, correction_check, fill_unreached, PASS_REACH_S)
    from wama_data.functions.geo.ign_vector import sky_mask_at
    from .utils.ortho_markings import abeam_correction_passes, measure_passes
    wins = session.intersection_windows or []

    def sky_masks(keys):
        masks = {}
        for wi in keys:
            try:
                w = wins[int(wi)]
                sm = sky_mask_at(w['lat'], w['lon'], radius_m=300.0)
                if sm.get('available'):   # indisponible ≠ ciel dégagé : on n'inscrit rien
                    masks[wi] = sm['mean_deg']
            except Exception:
                logger.warning("[ortho] masque satellite indisponible pour le repère %r", wi)
        return masks

    def front(front_passes):
        """Ancres de la caméra avant : part commune retirée (`decompose_passes`), masque de ciel."""
        d = decompose_passes(front_passes)
        m = sky_masks(d.get('gps_local') or {})
        return d, m, build_anchors(wins, d, m or None, reach_s=PASS_REACH_S)

    if not abeam:
        passes, measure = measure_passes(session)
        dec, masks, anchors = front(passes)
        rep = correction_report(anchors)
        rep.update(passes_measured=len(passes), windows_with_ortho=measure.get('windows', 0),
                   separable=dec['camera']['separable'], camera_along_m=dec['camera']['along_m'],
                   source='front')
        return {'passes': passes, 'measure': measure, 'dec': dec, 'anchors': anchors, 'masks': masks,
                'report': rep}

    passes, measure = abeam_correction_passes(session)
    if measure.get('reason'):
        return {'reason': measure['reason']}
    dec = decompose_passes(passes)
    anchors = abeam_anchors = build_anchors(wins, dec, None, reach_s=PASS_REACH_S)
    masks = {}
    front_passes, front_measure = measure_passes(session)
    fallback = None
    if fallback_on:
        front_dec, front_masks, front_anchors = front(front_passes)
        anchors, kept = fill_unreached(abeam_anchors, front_anchors)
        kept_ts = {a['ts'] for a in kept}
        local = front_dec.get('gps_local') or {}
        windows = sorted((k for k, off in local.items() if off['ts'] in kept_ts), key=int)
        # seuls les masques des passages REPRIS : les autres n'ont rien atténué
        masks = {k: v for k, v in front_masks.items() if k in windows}
        fallback = {'anchors': len(kept), 'windows': windows,
                    'camera_along_m': front_dec['camera']['along_m'],
                    'separable': front_dec['camera']['separable'], 'reason': front_measure.get('reason'),
                    'passes': [{'key': k, 'ts': local[k]['ts'], 'along_m': local[k]['along_m'],
                                'shift_m': round(math.hypot(a['de_m'], a['dn_m']), 2), 'alpha': a['alpha']}
                               for k in windows for a in kept if a['ts'] == local[k]['ts']]}
    rep = correction_report(anchors)
    rep.update(passes_measured=len(passes), windows_with_ortho=measure.get('windows', 0),
               separable=dec['camera']['separable'], camera_along_m=dec['camera']['along_m'],
               source='abeam')
    if fallback is not None:
        rep['fallback'] = fallback
    if abeam_anchors:
        # contrôle INDÉPENDANT des ancres : l'écart de la caméra AVANT (bord proche), sous la pose sans
        # puis avec la correction, sur les passages ancrés — sa dispersion doit baisser
        keys = {p['key'] for p in passes}
        before = {p['key']: p['along_m'] for p in front_passes if p['key'] in keys}
        after = {p['key']: p['along_m'] for p in measure_passes(session, anchors=abeam_anchors)[0]
                 if p['key'] in keys}
        rep['front_check'] = correction_check(before, after)
    return {'passes': passes, 'measure': measure, 'dec': dec, 'anchors': anchors, 'masks': masks,
            'report': rep}


@shared_task(bind=True)
def compute_ortho_correction_task(self, session_id: str):
    """Étape 2b (2/2) — CALCULE les ancres de correction tirées du recalage mesuré ; la bascule
    ⚑ `ortho_correction` choisit, à la LECTURE, de les appliquer (`ego_pose.effective_gps_track`
    côté serveur, `_applyOrthoCorrection` côté affichage). Patron « calculer, stocker, basculer ».
    ⚠ Jusqu'au 2026-09-28 la tâche sortait SANS RIEN CALCULER quand la bascule était OFF — et le
    serveur n'appliquait la correction nulle part : activer la bascule n'avait d'effet que sur
    l'affichage, et encore seulement après un calcul lancé bascule ON.

    Séparée de la mesure à dessein : la mesure coûte SAM3 + GPU + réseau raster, alors que
    l'application est du calcul pur. Recalibrer `full_trust_mask_deg` ne doit pas relancer la
    segmentation ortho. Consomme `results_summary['ortho_recalage']`, produit
    `results_summary['ortho_correction']`.

    On ne stocke que les ANCRES (quelques entrées), jamais une trace dupliquée : tout
    consommateur rejoue `offset_at()`.
    """
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.features import enabled

    session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
    uid = session.user_id
    try:
        mark_started(session, 'ortho_correction', session.profile)
        if not (session.results_summary or {}).get('ortho_markings'):
            mark_failed(session, 'ortho_correction', "aucun recalage ortho mesuré")
            _console(uid, "Correction de trajectoire : aucun recalage mesuré "
                          "(lancer d'abord la passe « Recalage ortho »).")
            return {'session_id': session_id, 'applied': False, 'reason': 'no_recalage'}

        abeam = enabled(session, 'abeam_anchors')
        built = ortho_correction_anchors(session, abeam, abeam and enabled(session, 'abeam_front_fallback'))
        if built.get('reason'):
            mark_failed(session, 'ortho_correction', built['reason'])
            _console(uid, f"Correction de trajectoire : {built['reason']}.")
            return {'session_id': session_id, 'applied': False, 'reason': 'no_abeam_passes'}
        passes, measure, dec = built['passes'], built['measure'], built['dec']
        anchors, masks, rep = built['anchors'], built['masks'], built['report']
        rs = session.results_summary or {}
        rs['ortho_correction'] = {
            'anchors': anchors,
            'camera_bias': dec['camera'],
            'passes': passes,
            'measure': measure,
            'sky_mask_deg': masks,
            'report': rep,
        }
        session.results_summary = rs
        session.save(update_fields=['results_summary'])
        mark_completed(session, 'ortho_correction', output_summary=rep)

        _console(uid, ortho_correction_message(dec, rep, len(masks), len(passes),
                                                measure.get('windows', 0)))
        return {'session_id': session_id, 'applied': True, **rep}
    except Exception as e:
        logger.error(f"compute_ortho_correction_task failed: {e}", exc_info=True)
        try:
            mark_failed(session, 'ortho_correction', str(e))
            _console(uid, f"Correction de trajectoire : échec ({e})")
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_marking_control_task(self, session_id: str):
    """Passe « Contrôle des caméras (passages piétons IGN) » (2026-12-20, CALCUL, CPU) : chaque
    caméra qui porte des passages SAM3 confrontée aux passages de l'orthophoto, par portée et sous
    deux poses de la navette (`ortho_markings.camera_marking_control`, métrique #8). Une MESURE, que
    lisent la correction ortho sous ⚑ abeam_anchors (ses passages au niveau d'un passage piéton,
    2026-12-23) et la projection sol commune sous ⚑ marking_pitch (l'inclinaison par la longueur des
    bandes, même jour). Produit `results_summary['marking_control']`."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.ortho_markings import camera_marking_control, control_lines

    session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
    uid = session.user_id
    try:
        mark_started(session, 'marking_control', session.profile)
        control = camera_marking_control(session)
        if control.get('reason'):
            mark_failed(session, 'marking_control', control['reason'])
            _console(uid, f"Contrôle des caméras : {control['reason']}.")
            return {'session_id': session_id, 'reason': control['reason']}
        rs = session.results_summary or {}
        rs['marking_control'] = control
        session.results_summary = rs
        session.save(update_fields=['results_summary'])
        lines = control_lines(control)
        measured = [p for p, c in control['cameras'].items() if not c.get('reason')]
        mark_completed(session, 'marking_control', output_summary={
            'cameras': measured, 'windows_with_ortho': control['windows_with_ortho'], 'lines': lines})
        _console(uid, f"Contrôle des caméras par les passages IGN ({control['windows_with_ortho']} "
                      f"fenêtres à référence) — écart médian au bord du passage, par portée :")
        for line in lines:
            _console(uid, f"  {line}")
        return {'session_id': session_id, 'cameras': measured}
    except Exception as e:
        logger.error(f"compute_marking_control_task failed: {e}", exc_info=True)
        try:
            mark_failed(session, 'marking_control', str(e))
            _console(uid, f"Contrôle des caméras : échec ({e})")
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_indicators_task(self, session_id: str):
    """Passe INDICATEURS (CALCUL, CPU, re-jouable) : DÉRIVE les indicateurs de trafic des données
    déjà stockées, sans re-détecter — (a) tracks globaux 360° (continuité + hand-off), (b) TTC/PET
    par trajectoire annotés sur les détections (prediction_ttc/pet). Nommée `compute_*_task` comme
    la famille des passes ; déclarée `indicators` dans le registre `pass_tracking.PASSES`. Aucun import
    torch/cv2 → sûr sous WSL2. Session-wide."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.prediction_adapter import annotate_prediction_indicators
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, 'indicators', session.profile)
        _console(session.user_id, "Indicateurs (CALCUL, CPU) : tracks 360° + TTC/PET par trajectoire…")
        # 1) Tracks globaux multi-caméra → continuité 360° + hand-off. RÉUTILISÉS s'ils sont à
        #    jour (2026-09-30) : les refaire à chaque fois jouait deux fois le même calcul de ~4 min
        #    quand on lançait « Tracking 360° » puis « Indicateurs ».
        from .utils.features import compute_snapshot
        from .utils.pass_tracking import recompute_stale, tracking_is_current
        recompute_stale(session)
        _current, _why, _gts = tracking_is_current(session, compute_snapshot(session))
        if _current:
            ng = _gts.get('tracks', 0)
            _console(session.user_id, f"Indicateurs : tracks 360° à jour ({ng}), réutilisés.")
        else:
            _console(session.user_id, f"Indicateurs : tracks 360° à recalculer — {_why}.")
            _gt = _run_global_tracking(session)
            ng = _gt.get('tracks', 0)
        # 2) Prédiction TTC/PET par trajectoire.
        # ⚠ Depuis le 2026-09-11 la prédiction rend un DICT (elle rendait un entier) : son
        # A/B doit être CHIFFRÉ pour que ⚑ `prediction_kalman` se compare autrement qu'à
        # l'œil. Consommateur unique — si un second apparaît, il lira le même dict.
        pred = annotate_prediction_indicators(session)
        n = pred.get('annotated', 0)
        summary = {'global_tracks': ng, 'annotated': n, 'prediction': pred}
        mark_completed(session, 'indicators', output_summary=summary)
        _console(session.user_id,
                 f"Indicateurs : {ng} tracks 360°, {n} détections annotées (TTC/PET) · "
                 f"extrapolation {pred.get('method')} · TTC {pred.get('ttc')} "
                 f"(médiane {pred.get('ttc_median')} s) · PET {pred.get('pet')} "
                 f"(médiane {pred.get('pet_median')} s) · écart entre caméras "
                 f"{pred.get('camera_disagreement_m')} m ({pred.get('camera_disagreement_n')} instants)")
        return {'session': session_id, **summary}
    except Exception as e:
        logger.error(f"compute_indicators_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'indicators', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def compute_vehicle_tables_task(self, session_id: str):
    """Passe TABLEAUX PAR VÉHICULE (CALCUL, CPU, rejouable, 2026-10-29) : une ligne par véhicule
    susceptible de s'insérer aux intersections, une ligne par dépassement — relues par les exports CSV et
    le rapport (`utils/vehicle_tables.py`). Session-wide."""
    close_old_connections()
    from .models import AnalysisSession
    from .utils.pass_tracking import mark_started, mark_completed, mark_failed
    from .utils.vehicle_tables import PASS_KEY, compute_vehicle_tables
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        mark_started(session, PASS_KEY, session.profile)
        _console(session.user_id, "Tableaux par véhicule (CALCUL, CPU) : insertions et dépassements…")
        summary = compute_vehicle_tables(session)
        mark_completed(session, PASS_KEY, output_summary=summary)
        _console(session.user_id,
                 f"Tableaux par véhicule : {summary['insertions']} véhicules aux intersections "
                 f"({summary['inserted']} insérés) · {summary['overtakes']} dépassements "
                 f"({summary['cut_ins']} rabattements) · voie {summary['lane_width_m']} m")
        return {'session': session_id, **summary}
    except Exception as e:
        logger.error(f"compute_vehicle_tables_task failed: {e}", exc_info=True)
        try:
            mark_failed(AnalysisSession.objects.get(pk=session_id), 'vehicle_tables', str(e))
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}


@shared_task(bind=True)
def sam3_test_frame_task(self, session_id: str, position: str, frame_number: int,
                         min_confidence: float = 0.0, calibrate: bool = False, prompts=None):
    """
    Diagnostic : lance SAM3 sur UNE frame choisie et met en cache TOUS les masks
    (polygones + scores, seuil `min_confidence`, 0 = tout) → permet de vérifier si
    SAM3 accroche un passage clairement visible et de régler le seuil, SANS lancer
    un scan complet (charge GPU minime). Résultat en cache `sam3_test_<session>`.

    `prompts` ([{label, prompt}], 2026-12-20) : invites ESSAYÉES à la place de celles du profil, sans
    toucher au profil — essayer un repère neuf (pied des façades, référence lointaine de la caméra
    droite) avant de le déclarer. Sans elles : les invites du profil, comme avant.

    Si `calibrate=True` : utilise en plus le meilleur passage détecté sur cette
    frame pour calibrer l'homographie sol (cœur partagé avec l'auto-scan) puis
    ré-annote les distances sol — la chaîne « une frame → vue de dessus ».
    """
    import cv2
    from django.core.cache import cache
    from .models import AnalysisSession
    key = f"sam3_test_{session_id}"
    sam3 = None
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        cam = session.cameras.filter(position=position).first()
        if not cam or not getattr(cam, 'video_file', None):
            cache.set(key, {'status': 'error', 'error': 'Caméra/vidéo introuvable'}, 600)
            return
        capd = cv2.VideoCapture(cam.video_file.path)
        capd.set(cv2.CAP_PROP_POS_FRAMES, int(frame_number))
        ok, frame = capd.read()
        capd.release()
        if not ok:
            cache.set(key, {'status': 'error', 'error': 'Frame introuvable'}, 600)
            return
        prompts = list(prompts or getattr(session.profile, 'sam3_markings_prompts', []) or [])
        from .utils.sam3_road_analyzer import SAM3RoadAnalyzer
        _free_memory_before_sam3(session.user_id)   # libérer la VRAM avant SAM3
        from .utils.features import enabled as _feat_on
        sam3 = SAM3RoadAnalyzer(marking_prompts=prompts or None,
                                arbitrate=_feat_on(session, 'sam3_label_arbitration'))
        sam3.load()
        markings = sam3.analyze_frame(frame, min_confidence=float(min_confidence))
        out = [{'label': m.get('label'), 'confidence': m.get('confidence'),
                'polygon': m.get('polygon'), 'bbox': m.get('bbox')}
               for m in markings if m.get('type') == 'sam3_marking']

        calib_info = None
        if calibrate:
            cross_polys = [m['polygon'] for m in out
                           if m.get('polygon') and 'cross' in (m.get('label') or '').lower()]
            if not cross_polys:
                calib_info = {'ok': False, 'error': 'Aucun passage piéton détecté sur cette frame'}
            else:
                best = _calibrate_from_crossing_polygons(
                    session, cam, cross_polys, session.user_id, source='sam3_crossing_test')
                if best:
                    try:
                        _reannotate_ground_distances(cam, cam.ground_homography)
                    except Exception:
                        logger.debug('reannotate after test calib failed', exc_info=True)
                    calib_info = {'ok': True, 'position': cam.position,
                                  'rms_error_m': best['rms_error_m']}
                else:
                    calib_info = {'ok': False,
                                  'error': 'Passage détecté mais non exploitable (géométrie invalide)'}

        cache.set(key, {'status': 'done', 'frame_number': int(frame_number),
                        'width': cam.width, 'height': cam.height,
                        'prompts': [p.get('prompt') for p in prompts],
                        'markings': out, 'count': len(out),
                        'calibration': calib_info}, 600)
    except Exception as e:
        logger.error(f"sam3_test_frame failed: {e}", exc_info=True)
        cache.set(key, {'status': 'error', 'error': str(e)}, 600)
    finally:
        if sam3 is not None:
            try:
                sam3.unload()
            except Exception:
                pass


@shared_task(bind=True)
def analyze_sam3_only_task(self, session_id: str):
    """
    Re-run SAM3 road-marking detection on the cameras declared in the profile
    (`sam3_positions`, front only by default — 2026-12-19) without touching the
    YOLO results. Only the cameras whose line is not up to date run; all of them
    when none needs it. The crossings auto-calibration stays FRONT-only.

    Inputs (must already exist on the session):
      - CameraView(s) with an extracted .mp4
      - session.intersection_windows (recompute Pass A first if stale)
      - profile.sam3_markings_enabled = True (master switch)

    Behaviour:
      - For each frame inside any intersection window, run SAM3.
      - For the matching DetectionFrame (created by the previous YOLO pass):
          drop entries with type in {'sam3_marking', 'road_mask'}, append fresh
          SAM3 entries.
      - If no DetectionFrame exists for that frame_idx (user toggled
        restrict_to_intersection_windows OFF after a YOLO pass that ran with
        it ON, etc.), create one with the SAM3 entries only.
      - YOLO entries are never read or written.
    """
    close_old_connections()

    from .models import AnalysisSession, DetectionFrame
    sam3 = None
    _previous_status = None
    try:
        session = AnalysisSession.objects.select_related('profile').get(pk=session_id)
        user_id = session.user_id
        profile = session.profile

        # Garde d'idempotence : si l'analyse a été ANNULÉE (flag persistant), sortir
        # AVANT de charger SAM3. Sinon une tâche RE-LIVRÉE par Redis (crash worker →
        # visibility_timeout 6h) relançait SAM3 en boucle après annulation/redémarrage
        # — d'où « SAM3 se relance à chaque redémarrage » et « cancel sans effet ».
        # (La relance vide le flag via run_passes, donc une vraie relance repart bien.)
        if _is_cancelled(user_id):
            _console(user_id, "SAM3 : annulation détectée au démarrage — tâche ignorée (pas de relance).")
            return {'status': 'cancelled', 'reason': 'cancel_flag'}

        if not profile or not getattr(profile, 'sam3_markings_enabled', False):
            raise ValueError("SAM3 désactivé sur le profil")

        # Park the previous status (typically COMPLETED from the YOLO pass) and
        # flip to PROCESSING so the frontend polling keeps tracking progress
        # instead of stopping on the first tick. Restored to COMPLETED at the
        # end so the UI reloads the freshly-patched detections.
        _previous_status = session.status
        session.status = AnalysisSession.Status.PROCESSING
        session.progress = 0.0
        session.save(update_fields=['status', 'progress'])

        windows = session.intersection_windows or []
        raw_prompts = list(getattr(profile, 'sam3_markings_prompts', []) or [])

        # Enrichissement par le PIPELINE COMMUN (skill `cam_analyzer-transport`) :
        # traduit + met en forme « concept » anglophone attendu par SAM3, au lieu
        # de passer le prompt brut (fin de la particularité cam_analyzer). Fallback
        # = prompt d'origine si le LLM local est injoignable. Voir WAMA_LLM.md.
        try:
            from wama.common.utils.prompt_enrichment import enrich_on_demand
            _enriched = []
            for _pd in raw_prompts:
                _base = (_pd.get('prompt') or '').strip()
                if not _base:
                    continue
                try:
                    _concept = enrich_on_demand(_base, app='cam_analyzer', domain='transport')
                except Exception:
                    _concept = _base   # LLM injoignable → on garde le prompt tel quel
                _enriched.append({**_pd, 'prompt': _concept})
            if _enriched:
                raw_prompts = _enriched
        except Exception:
            logger.debug('SAM3 prompt enrichment skipped (non-blocking)', exc_info=True)
        # The "road fallback" is meant to make SAM3 generate the drivable area
        # mask when no other road segmenter is wired in. When the profile has
        # a road_model_path (YOLOPv2 or equivalent), that backend already
        # produces road_mask entries during the YOLO pass — running SAM3
        # globally would double-up and waste hours of GPU time. We disable
        # the fallback in that case, matching the historical inline behaviour
        # in process_session_task. SAM3 then runs ONLY inside the
        # intersection windows.
        fallback_requested = bool(getattr(profile, 'sam3_as_road_fallback', False))
        has_external_road_segmenter = bool(getattr(profile, 'road_model_path', ''))
        use_fallback = fallback_requested and not has_external_road_segmenter

        if not (raw_prompts or use_fallback):
            raise ValueError("Aucun prompt SAM3 configuré")
        if not windows and not use_fallback:
            raise ValueError("Aucune fenêtre d'intersection — recalcule d'abord (Pass A)")

        # Caméras DÉCLARÉES au profil (`sam3_positions`, l'avant par défaut — 2026-12-19), et parmi
        # elles celles dont la ligne n'est pas à jour : ajouter la droite ne rejoue pas l'avant.
        from .utils.pass_tracking import (mark_started, mark_completed, mark_failed,
                                          sam3_positions, cameras_to_run,
                                          SAM3_CALIBRATION_POSITION)
        _cams = {c.position: c for c in session.cameras.all()}
        targets = [_cams[p] for p in cameras_to_run(session, 'sam3_markings', sam3_positions(profile))
                   if p in _cams]
        if not targets:
            raise ValueError("Aucune des caméras SAM3 du profil n'existe sur cette session")
        for cam in targets:
            if not (cam.video_file and os.path.exists(cam.video_file.path)):
                raise FileNotFoundError(f"Vidéo introuvable pour la caméra {cam.position}")
        # REPRISE par ligne SAM3 (2026-12-24, Fabien : « en une seule passe, par détection automatique des zones
        # d'intérêt et repassage image par image […] la fréquence de la source ou une décimation à régler […] et
        # pas forcément que les passages piétons ») : une ligne de prompts peut demander que ses ZONES soient
        # reprises à une image sur N de la source (`resample_lines`). Les zones « carte » se calculent AVANT de
        # charger SAM3 ; sans repère sur la carte, la passe le dit et reprend les seules zones détectées.
        from .utils.features import enabled as _feat_on
        from .utils.sam3_road_analyzer import resample_lines, resample_zones
        lines = resample_lines(raw_prompts)
        map_scope = {}
        if any('map' in ln['zones'] for ln in lines):
            from .utils.ortho_markings import crossing_view_spans
            map_scope = crossing_view_spans(session, [c.position for c in targets])
            if map_scope.get('reason'):
                _console(user_id, f"SAM3 : zones « carte » non disponibles — {map_scope['reason']}")
                map_scope = {}

        _console(user_id, f"SAM3 seul : {session.name} — caméra(s) "
                          + ", ".join(c.position for c in targets))
        for cam in targets:
            mark_started(session, 'sam3_markings', profile, camera=cam)
        set_session_progress(session_id, 1, "Chargement SAM3...")

        from .utils.sam3_road_analyzer import SAM3RoadAnalyzer
        _free_memory_before_sam3(user_id)   # libérer la VRAM avant SAM3 (anti-crash)
        sam3 = SAM3RoadAnalyzer(
            marking_prompts=raw_prompts or None,
            road_fallback=use_fallback,
            arbitrate=_feat_on(session, 'sam3_label_arbitration'),
            shared_image=_feat_on(session, 'sam3_shared_encoding'),
        )
        sam3.load()
        # Log des prompts RÉELLEMENT utilisés (vérifier langue/forme : SAM3 attend
        # des descriptions nominales EN, ex. "pedestrian crossing zebra stripes").
        _prompts_str = " | ".join(
            f"{p.get('label', '?')}=«{p.get('prompt', '')}»" for p in raw_prompts
        ) or "(aucun)"
        _console(user_id, f"Prompts SAM3 : {_prompts_str}")
        logger.info("[SAM3] prompts utilisés : %s", [p.get('prompt') for p in raw_prompts])
        if use_fallback:
            scope_label = (
                f"  SAM3 chargé — {len(raw_prompts)} prompt(s) marquages "
                f"+ fallback route (aucun road_model_path) → "
                f"inférence sur TOUTES les frames"
            )
        elif fallback_requested and has_external_road_segmenter:
            scope_label = (
                f"  SAM3 chargé — {len(raw_prompts)} prompt(s) marquages "
                f"— fallback route IGNORÉ (road_model_path={os.path.basename(profile.road_model_path)} "
                f"fournit déjà le road_mask). SAM3 limité aux {len(windows)} fenêtre(s) d'intersection"
            )
        else:
            scope_label = (
                f"  SAM3 chargé — {len(raw_prompts)} prompt(s) marquages, "
                f"limité aux {len(windows)} fenêtre(s) d'intersection"
            )
        _console(user_id, scope_label)

        # Sous-échantillonnage : 1 frame sur `sam3_stride` — cadence déclarée au profil
        # (défaut 2 img/s ; l'affichage interpole entre keyframes, densifier = dernier recours).
        # La cadence est lue AU LANCEMENT et rangée au résumé de chaque caméra (`fps`, `stride`) : le
        # profil peut changer ensuite sans que la passe soit refaite (Fabien, 2026-12-24).
        _sam3_fps = float(getattr(profile, 'sam3_fps', 0) or SAM3_TARGET_FPS)
        totals = {'scanned': 0, 'updated': 0, 'created': 0}
        from wama.common.utils.intervals import total_length
        from wama.common.utils.media_cut import read_frames
        for cam_i, cam in enumerate(targets):
            video_path = cam.video_file.path
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                raise RuntimeError(f"Impossible d'ouvrir la vidéo : {video_path}")
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

            # Pre-fetch existing DetectionFrames for this camera, indexed by frame_number,
            # so we can patch in place without N round-trips to the DB.
            existing = {
                df.frame_number: df
                for df in DetectionFrame.objects.filter(camera=cam).only(
                    'id', 'frame_number', 'detections'
                )
            }

            new_frames = []
            counts = {'scanned': 0, 'updated': 0, 'created': 0, 'last_progress': 0, 'ab_tries': 0}
            # l'analyseur cumule ses arbitrages sur toutes les caméras : la part de CELLE-CI est la différence
            # (revérification du 2026-12-21 — chaque caméra recopiait le cumul des précédentes)
            arbitrated_before = dict(sam3.arbitrated)
            started_s = time.time()   # durée RÉELLE de la caméra, rangée au résumé (débit de SAM3)
            # ⚑ sam3_shared_encoding : l'A/B sur les premières images analysées (les deux encodages,
            # confrontés et chronométrés), rangé au résumé — pas de lancement à part.
            encoding_ab = {'frames': 0, 'identical': 0, 'score_diff': 0.0, 'noise_identical': 0,
                           'noise_score_diff': 0.0, 'separate_s': 0.0, 'shared_s': 0.0, 'kept': True}
            sam3_stride = max(1, int(round(fps / _sam3_fps)))
            shared_requested = bool(sam3.shared_image)
            found = {}   # label → instants où la lecture de BASE l'a trouvé (zones « détectée »)
            _console(user_id, f"SAM3 [{cam.position}] ~{_sam3_fps:g} fps (1 frame/{sam3_stride}) dans les fenêtres"
                              + (f" ; reprise de {', '.join(ln['label'] for ln in lines)} dans leurs zones"
                                 if lines else ''))

            def _analyse(frame_idx, frame_bgr, share):
                """SAM3 sur une image, écrite sur sa DetectionFrame ; `share` = part de la progression."""
                if counts['scanned'] % 20 == 0 and _is_cancelled(user_id):
                    raise InterruptedError("Annulé par l'utilisateur")
                counts['scanned'] += 1
                # Pendant le contrôle de l'encodage partagé, l'image est ANALYSÉE à la forme de référence
                # (un encodage par ligne) : rien de ce qui est écrit en base ne dépend du levier tant
                # qu'il n'est pas retenu (revérification du 2026-12-26 — les images du contrôle restaient
                # sinon en mode partagé, même quand il était écarté).
                checking = sam3.shared_image and counts['ab_tries'] < SHARED_ENCODING_CHECK_FRAMES
                if checking:
                    counts['ab_tries'] += 1
                    try:
                        _ab = sam3.compare_encoding(frame_bgr)
                        encoding_ab['frames'] += 1
                        encoding_ab['identical'] += int(bool(_ab.get('identical')))
                        encoding_ab['score_diff'] = max(encoding_ab['score_diff'], _ab.get('score_diff', 0.0))
                        encoding_ab['noise_identical'] += int(bool(_ab.get('noise_identical')))
                        encoding_ab['noise_score_diff'] = max(encoding_ab['noise_score_diff'],
                                                              _ab.get('noise_score_diff', 0.0))
                        encoding_ab['separate_s'] += _ab.get('separate_s', 0.0)
                        encoding_ab['shared_s'] += _ab.get('shared_s', 0.0)
                    except Exception as exc:
                        logger.debug(f"[SAM3-only] A/B encodage {cam.position} frame {frame_idx}: {exc}")
                    # REPLI : le partage s'écarte plus que le rejeu de l'ancienne forme → la caméra finit à
                    # l'ancienne (un levier de vitesse n'a pas le droit de changer un résultat). Un contrôle
                    # qui n'a confronté AUCUNE image (A/B en échec à chaque essai) ne le retient pas non plus.
                    if counts['ab_tries'] == SHARED_ENCODING_CHECK_FRAMES and (
                            encoding_ab['frames'] == 0
                            or encoding_ab['identical'] < encoding_ab['noise_identical']
                            or encoding_ab['score_diff'] > encoding_ab['noise_score_diff']):
                        sam3.shared_image = False
                        encoding_ab['kept'] = False
                        _console(user_id, f"SAM3 [{cam.position}] ⚑ encodage partagé ÉCARTÉ : il diffère plus "
                                          f"que le rejeu de l'ancienne forme — suite à l'encodage par ligne")
                try:
                    if checking:
                        keep_shared, sam3.shared_image = sam3.shared_image, False
                        try:
                            markings = sam3.analyze_frame(frame_bgr)
                        finally:
                            sam3.shared_image = keep_shared
                    else:
                        markings = sam3.analyze_frame(frame_bgr)
                except Exception as exc:
                    logger.debug(f"[SAM3-only] {cam.position} frame {frame_idx}: {exc}")
                    markings = []

                df = existing.get(frame_idx)
                if df is not None:
                    # On ne remplace `road_mask` (segmentation YOLOPv2) QUE si SAM3 sert
                    # de fallback route ; sinon on préserve la route et on ne remplace
                    # que les anciens marquages SAM3. (Bug : SAM3 écrasait la route même
                    # sans rien trouver → segmentation routière qui disparaissait.)
                    drop_types = ('sam3_marking', 'road_mask') if use_fallback else ('sam3_marking',)
                    kept = [
                        d for d in (df.detections or [])
                        if d.get('type') not in drop_types
                    ]
                    df.detections = kept + markings
                    df.save(update_fields=['detections'])
                    counts['updated'] += 1
                else:
                    new_frames.append(DetectionFrame(
                        camera=cam,
                        frame_number=frame_idx,
                        timestamp=round(frame_idx / fps, 4),
                        detections=markings,
                    ))
                    counts['created'] += 1
                    if len(new_frames) >= 500:
                        DetectionFrame.objects.bulk_create(new_frames)
                        new_frames.clear()

                # Libère périodiquement la VRAM (évite l'accumulation → crash) +
                # log de progression dans celery-gpu.log (aucun log intermédiaire avant).
                if counts['scanned'] % 50 == 0:
                    try:
                        import torch
                        torch.cuda.empty_cache()
                    except Exception:
                        pass
                    logger.info(f"[SAM3] {cam.position} {frame_idx}/{total_frames} balayées, "
                                f"{counts['scanned']} analysées ({counts['updated']} maj, {counts['created']} créées)")

                if frame_idx - counts['last_progress'] >= 50 and total_frames > 0:
                    done = share[0] + share[1] * frame_idx / total_frames
                    pct = 1 + (cam_i + done) / len(targets) * 98
                    set_session_progress(session_id, pct,
                                         f"SAM3 {cam.position} frame {frame_idx}/{total_frames}")
                    counts['last_progress'] = frame_idx
                return markings

            def _cancellable(pick):
                """⏹ vu toutes les 200 images LUES, analysées ou non — comme la boucle d'avant la lecture
                commune (revérification du 2026-12-26 : entre deux fenêtres, et pendant toute la lecture
                de reprise, il n'était plus vu qu'aux images analysées)."""
                def _pick(i):
                    if i % 200 == 0 and _is_cancelled(user_id):
                        raise InterruptedError("Annulé par l'utilisateur")
                    return pick(i)
                return _pick

            def _base_pick(i):
                t = i / fps
                return (i % sam3_stride) == 0 and (use_fallback or any(
                    w['t_enter'] <= t <= w['t_exit'] for w in windows))

            # 1) Lecture de BASE : les fenêtres, à la cadence générale, toutes les lignes.
            base_share = (0.0, 0.5 if lines else 1.0)
            try:
                for frame_idx, frame_bgr, _choice in read_frames(cap, _cancellable(_base_pick),
                                                                 skip_unreadable=True):
                    for m in _analyse(frame_idx, frame_bgr, base_share):
                        if m.get('type') == 'sam3_marking':
                            found.setdefault(m.get('label'), []).append(frame_idx / fps)
            finally:
                cap.release()
            base_scanned = counts['scanned']

            # 2) REPRISE : les zones des lignes qui la demandent, chacune à son pas ; une image reprise
            # interroge TOUTES les lignes (aucun lecteur des marquages ne voit d'image incomplète).
            resample_summary, plans = [], []
            for ln in lines:
                zones = resample_zones(ln, found.get(ln['label'], ()), sam3_stride / fps,
                                       map_scope.get(cam.position) or ())
                plans.append((ln['step'], zones, [a for a, _b in zones]))
                resample_summary.append({'label': ln['label'], 'step': ln['step'], 'zones': ln['zones'],
                                         'spans': len(zones), 'span_s': round(total_length(zones), 1)})

            def _resample_pick(i):
                if _base_pick(i):
                    return False
                t = i / fps
                for step, zones, starts in plans:
                    if i % step:
                        continue
                    k = bisect.bisect_right(starts, t) - 1
                    if k >= 0 and t <= zones[k][1]:
                        return True
                return False

            if any(zones for _step, zones, _starts in plans):
                for row in resample_summary:
                    _console(user_id, f"SAM3 [{cam.position}] reprise « {row['label']} » 1 image sur "
                                      f"{row['step']} : {row['spans']} zone(s), {row['span_s']:g} s "
                                      f"({' + '.join(row['zones'])})")
                cap = cv2.VideoCapture(video_path)
                counts['last_progress'] = 0   # la reprise relit la vidéo depuis le début : la barre repart d'elle
                try:
                    for frame_idx, frame_bgr, _choice in read_frames(cap, _cancellable(_resample_pick),
                                                                     skip_unreadable=True):
                        _analyse(frame_idx, frame_bgr, (0.5, 0.5))
                finally:
                    cap.release()
            if new_frames:
                DetectionFrame.objects.bulk_create(new_frames)
            scanned, updated, created = counts['scanned'], counts['updated'], counts['created']

            mark_completed(session, 'sam3_markings', camera=cam, output_summary={
                'scanned': scanned, 'updated': updated, 'created': created,
                # ce que la passe a RÉELLEMENT fait — la cadence du lancement, pas celle du profil
                'fps': _sam3_fps, 'stride': sam3_stride,
                'elapsed_s': round(time.time() - started_s, 1),
                'images_per_s': round(scanned / max(time.time() - started_s, 1e-6), 3),
                **({'resampled': scanned - base_scanned, 'resample': resample_summary} if lines else {}),
                **({'shared_encoding': {**encoding_ab, 'separate_s': round(encoding_ab['separate_s'], 2),
                                        'shared_s': round(encoding_ab['shared_s'], 2)}}
                   if shared_requested else {}),
                'prompts': [p.get('label', '') for p in (profile.sam3_markings_prompts or [])],
                'fallback': bool(getattr(profile, 'sam3_as_road_fallback', False)),
                # ⚑ sam3_label_arbitration : ce que l'arbitrage a tranché se COMPTE (A/B)
                'arbitrated': {f'{k} > {d}': n - arbitrated_before.get((k, d), 0)
                               for (k, d), n in sam3.arbitrated.items()
                               if n > arbitrated_before.get((k, d), 0)},
            })
            for k, v in (('scanned', scanned), ('updated', updated), ('created', created)):
                totals[k] += v
            _console(user_id, f"SAM3 [{cam.position}] — {scanned} frame(s) analysée(s)"
                              + (f" dont {scanned - base_scanned} reprise(s)" if lines else '')
                              + f", {updated} mises à jour, {created} créée(s)")
            if encoding_ab['frames']:
                _console(user_id, f"SAM3 [{cam.position}] ⚑ encodage partagé — A/B sur {encoding_ab['frames']} "
                                  f"image(s) : {encoding_ab['identical']} identique(s) (rejeu de l'ancienne forme : "
                                  f"{encoding_ab['noise_identical']}), écart de score max {encoding_ab['score_diff']:g} "
                                  f"(rejeu : {encoding_ab['noise_score_diff']:g}), {encoding_ab['separate_s']:.1f} s "
                                  f"par ligne contre {encoding_ab['shared_s']:.1f} s partagé"
                                  + ('' if encoding_ab['kept'] else ' — ÉCARTÉ'))
            sam3.shared_image = shared_requested   # la caméra suivante refait son propre contrôle

            # ── Auto-calibration homographie depuis les passages piétons détectés ──
            # Si un passage exploitable est trouvé : calibre H (cœur partagé) puis
            # ré-annote les distances géométriques SANS relancer YOLO. Best-effort,
            # non bloquant (le fallback pinhole reste si ça échoue). L'AVANT seul : les
            # marquages des autres caméras servent à les CONTRÔLER (2026-12-19), pas à les
            # calibrer — une source de calibration ne peut pas en être aussi le contrôle.
            if cam.position == SAM3_CALIBRATION_POSITION:
                try:
                    cal = _auto_calibrate_from_crossings(session, cam, user_id)
                    if cal:
                        n = _reannotate_ground_distances(cam, {'homography': cal['H']})
                        _console(user_id, f"Distances géométriques ré-annotées sur {n} frame(s) "
                                          f"[{cam.position}]")
                except Exception:
                    logger.debug('auto-calibration from SAM3 failed (non-blocking)', exc_info=True)

        # Mark COMPLETED so the polling loop on the frontend triggers
        # loadAllDetections() and the freshly-patched SAM3 entries become
        # visible in the canvas overlay.
        session.status = AnalysisSession.Status.COMPLETED
        session.progress = 100.0
        session.completed_at = timezone.now()
        session.save(update_fields=['status', 'progress', 'completed_at'])
        scanned, updated, created = totals['scanned'], totals['updated'], totals['created']

        set_session_progress(session_id, 100, "SAM3 terminé")
        _console(user_id,
                 f"SAM3 terminé — {scanned} frame(s) analysée(s), "
                 f"{updated} mises à jour, {created} créée(s)")
        if sam3.arbitrated:
            _console(user_id, "SAM3 — même marquage revendiqué par deux prompts (⚑ sam3_label_arbitration), "
                              "label gardé > label écarté : "
                              + ", ".join(f"{k} > {d} : {n}" for (k, d), n in sorted(sam3.arbitrated.items())))

        return {
            'session_id': session_id,
            'sam3_only': True,
            'scanned': scanned,
            'updated': updated,
            'created': created,
        }

    except InterruptedError as e:
        try:
            session = AnalysisSession.objects.get(pk=session_id)
            # Restore previous status so we don't leave the session stuck in
            # PROCESSING after a cancel.
            if _previous_status is not None:
                session.status = _previous_status
                session.save(update_fields=['status'])
            cache.delete(f"stop_cam_analyzer_{session.user_id}")
            # Ne pas laisser la passe SAM3 bloquée en 'running' après annulation (lignes du Lab ET
            # lignes communes, `pass_tracking.fail_running`).
            from .utils.pass_tracking import fail_running
            fail_running(session, 'sam3_markings', 'Annulée par l’utilisateur')
            _console(session.user_id, "SAM3 annulé")
        except Exception:
            pass
        from .utils.pass_tracking import abort_session_chain
        abort_session_chain(session_id, task=self)
        return {'cancelled': session_id}

    except Exception as e:
        logger.error(f"SAM3-only failed for session {session_id}: {e}", exc_info=True)
        try:
            session = AnalysisSession.objects.get(pk=session_id)
            if _previous_status is not None:
                session.status = _previous_status
                session.save(update_fields=['status'])
            # Ne pas laisser la passe SAM3 bloquée en 'running' après un crash.
            from .utils.pass_tracking import fail_running
            fail_running(session, 'sam3_markings', str(e))
            _console(session.user_id, f"ERREUR SAM3: {e}")
        except Exception:
            pass
        return {'error': str(e), 'session_id': session_id}

    finally:
        if sam3 is not None:
            try:
                sam3.unload()
            except Exception:
                pass


# =============================================================================
# RTMaps Extraction Task
# =============================================================================

@shared_task(bind=True)
def extract_rtmaps_task(self, session_id: str, rec_path: str = None, csv_path: str = None,
                        quad_avi_path: str = None):
    """
    Extract camera views and GPS data.

    Two modes:
    - rec_path provided: parse binary RTMaps .rec → extract H264 → crop views
    - quad_avi_path provided: AVI already extracted by RTMaps Player → crop views directly

    Steps:
    1. GPS: parse from .rec (NMEA) or csv_path (RTMaps oPosition / Navya API CSV)
    2. [rec_path only] Extract H264 frames from .rec binary → quadrature AVI
    3. Crop quadrature AVI → front.avi + rear.avi
    4. Create CameraView records
    5. Save GPS track to session.gps_track
    6. Launch process_session_task
    """
    close_old_connections()

    from .models import AnalysisSession, CameraView
    from .utils.rtmaps_parser import RTMapsParser, merge_with_api_csv
    from .utils.quadrature_video import (
        export_quadrature_view,
        LAYOUT_NAVYA,
        detect_quadrature_layout,
    )

    EXTRACT_CACHE_KEY = f"cam_analyzer_extract_{session_id}"

    def _set_progress(pct, msg=None):
        cache.set(EXTRACT_CACHE_KEY, {'progress': pct, 'status': msg or ''}, timeout=3600)

    try:
        session = AnalysisSession.objects.get(pk=session_id)
        user_id = session.user_id

        # Extracted views go alongside the input quadrature file under input/rtmaps/
        from wama.common.utils.media_paths import app_media_dir
        output_dir = os.path.join(settings.MEDIA_ROOT,
                                  app_media_dir('cam_analyzer', user_id, 'input'), 'rtmaps')
        os.makedirs(output_dir, exist_ok=True)

        import re as _re
        session_slug = _re.sub(r'[^a-zA-Z0-9_-]', '_', session.name or str(session_id)[:8])

        if quad_avi_path:
            # ── Mode AVI pré-exporté ─────────────────────────────────────
            _console(user_id, f"Import quadrature AVI : {os.path.basename(quad_avi_path)}")
            _set_progress(5, "Lecture du GPS...")

            # GPS from CSV only (no .rec parsing)
            gps_track = merge_with_api_csv([], csv_path)
            if not gps_track:
                _console(user_id, "AVERTISSEMENT: aucun GPS fourni — analyse intersection sans GPS")
            else:
                _console(user_id, f"GPS: {len(gps_track)} points (CSV RTMaps)")

            _set_progress(20, "Découpage des vues quadrature...")
            quad_path = quad_avi_path

        else:
            # ── Mode .rec binaire ────────────────────────────────────────
            _console(user_id, "Extraction RTMaps démarrée...")
            _set_progress(2, "Lecture du fichier .rec...")

            # ── 1. Parse GPS + metadata from .rec ────────────────────────
            parser = RTMapsParser()
            parsed = parser.parse(rec_path)
            _set_progress(15, "GPS extrait, fusion CSV...")

            gps_track = merge_with_api_csv(parsed['gps'], csv_path)
            if not gps_track:
                _console(user_id, "AVERTISSEMENT: aucune donnée GPS extraite")
            else:
                _console(user_id, f"GPS: {len(gps_track)} points extraits")

            _set_progress(20, "Extraction de la vidéo quadrature...")

            # ── 2. Extract H264 from .rec binary ─────────────────────────
            quad_path = os.path.join(output_dir, f"{session_slug}_quad.avi")
            _extract_h264_frames_to_avi(rec_path, quad_path, user_id)
            if not os.path.exists(quad_path):
                raise RuntimeError(f"Quadrature video extraction failed: {quad_path}")

        # ── Cleanup any prior CameraView records BEFORE extraction ───────
        # Previous extractions used the same deterministic output paths
        # ({slug}_front.mp4, {slug}_rear.mp4). If we did this AFTER extraction,
        # FileField.delete() would wipe the freshly-written files. Doing it
        # first makes re-extraction idempotent.
        for existing in session.cameras.all():
            if existing.video_file:
                try:
                    existing.video_file.delete(save=False)
                except Exception:
                    pass
        session.cameras.all().delete()

        _set_progress(60, "Crop des 4 vues...")

        # ── 4. Crop all 4 views from the quadrature ──────────────────────
        # Primary path : ffmpeg `-vf crop` × 4 in parallel, libx264 CRF 18.
        # Per-view fallback : OpenCV decoder → ffmpeg stdin pipe (path A).
        # Last-resort fallback : legacy OpenCV writer + _ensure_h264.
        layout = detect_quadrature_layout(quad_path) or LAYOUT_NAVYA
        if layout is LAYOUT_NAVYA:
            _console(user_id, "  Layout quadrature : par défaut (LAYOUT_NAVYA)")
        else:
            sizes = ', '.join(
                f"{p} {layout[p][2]-layout[p][0]}×{layout[p][3]-layout[p][1]}"
                for p in ('front', 'rear', 'left', 'right')
            )
            _console(user_id, f"  Layout quadrature auto-détecté : {sizes}")

        view_specs = [
            ('front', 65), ('rear', 73), ('left', 80), ('right', 87),
        ]
        view_pct = {p: pct for p, pct in view_specs}
        view_metas: dict = {}

        try:
            from .utils.quadrature_video import export_quadrature_views_parallel
            _set_progress(62, "Crop ffmpeg parallèle des 4 vues...")

            def _ffmpeg_progress_cb(pos, status):
                pct = view_pct.get(pos, 80)
                label_map = {
                    'ok': f"Vue {pos} prête",
                    'ok_via_pipe': f"Vue {pos} prête (via pipe)",
                    'failed_will_retry': f"Vue {pos} : retry via pipe…",
                    'failed': f"Vue {pos} échouée",
                }
                _set_progress(pct, label_map.get(status, f"Vue {pos}: {status}"))

            view_metas = export_quadrature_views_parallel(
                quad_path, layout, output_dir, session_slug,
                crf=18, progress_callback=_ffmpeg_progress_cb,
            )
            n_pipe = sum(1 for m in view_metas.values() if m.get('fallback_used') == 'pipe')
            if n_pipe:
                _console(user_id, f"  {n_pipe} vue(s) extraites via pipe OpenCV→ffmpeg (fallback)")
        except Exception as e:
            # Last-resort fallback when ffmpeg isn't available at all : legacy
            # OpenCV writer (MJPG/avc1) + _ensure_h264 re-encode.
            logger.warning(f"[RTMaps] parallel ffmpeg extraction unavailable ({e}), legacy path")
            _console(user_id, f"  AVERTISSEMENT: extraction ffmpeg indisponible ({e}), fallback legacy")
            from wama.common.utils.video_compat import ensure_h264
            view_metas = {}
            for pos, pct in view_specs:
                dst = os.path.join(output_dir, f"{session_slug}_{pos}.mp4")
                try:
                    meta = export_quadrature_view(quad_path, dst, pos, layout)
                    actual_path = meta.get('path')
                    if actual_path and os.path.exists(actual_path):
                        try:
                            converted = ensure_h264(actual_path)
                            if isinstance(converted, str):
                                meta['path'] = converted
                        except Exception as ee:
                            logger.warning(f"[RTMaps] ensure_h264 failed: {ee}")
                    view_metas[pos] = meta
                    _set_progress(pct, f"Vue {pos} prête (legacy)")
                except Exception as ee:
                    logger.error(f"[RTMaps] legacy extract failed for '{pos}': {ee}")
                    view_metas[pos] = {'error': str(ee)}
                    _set_progress(pct, f"Extraction {pos} échouée: {ee}")

        # ── 5. Create CameraView records ─────────────────────────────────
        for pos, meta in view_metas.items():
            if 'error' in meta:
                _console(user_id, f"AVERTISSEMENT: vue {pos} non disponible: {meta['error']}")
                continue
            actual_fpath = meta.get('path')
            if not actual_fpath:
                continue
            rel_path = os.path.relpath(actual_fpath, settings.MEDIA_ROOT).replace('\\', '/')
            cam = CameraView(
                session=session,
                position=pos,
                label=f"RTMaps {pos}",
            )
            cam.video_file.name = rel_path
            cam.fps = meta.get('fps')
            cam.width = meta.get('width')
            cam.height = meta.get('height')
            cam.duration = meta.get('duration')
            cam.save()
            _console(user_id, f"Caméra {pos} : {meta.get('frame_count', 0)} frames, {meta.get('duration', 0):.1f}s")

        # ── 6. Parse IMU (accéléromètre) depuis les CSV par canal ────────
        # Les fichiers Accel_Sensor_{X,Y,Z}_axis.csv sont dans le même dossier
        # RecFile_Data que le .rec / la CSV API. Best-effort : l'absence d'IMU
        # ne bloque pas l'extraction (ego-pose retombe sur le GPS seul).
        imu_track = []
        try:
            from .utils.ego_pose import parse_accel
            _rec_dir = os.path.dirname(rec_path or csv_path or '')
            if _rec_dir and os.path.isdir(_rec_dir):
                imu_track = parse_accel(_rec_dir)
                if imu_track:
                    _console(user_id, f"IMU : {len(imu_track)} échantillons accéléromètre")
        except Exception:
            logger.debug('IMU parsing failed (non-blocking)', exc_info=True)

        # ── 7. Save GPS + IMU tracks + source type + reset status ────────
        # Annoter cap + vitesse depuis les positions (sinon heading/speed restent à 0
        # dans le track stocké → vue de dessus mal orientée). C'est la même fonction
        # que celle utilisée par EgoPose, mais appliquée AU TRACK PERSISTÉ.
        # Une entrée par FIXE (`distinct_fixes`) : le .rec répète chaque position dans plusieurs
        # trames NMEA, ce qui annulait la vitesse deux fois sur trois.
        try:
            from .utils.ego_pose import annotate_gps_heading_speed, distinct_fixes
            gps_track = annotate_gps_heading_speed(distinct_fixes(gps_track))
        except Exception:
            logger.debug('annotate GPS heading/speed failed (non-blocking)', exc_info=True)
        session.gps_track = gps_track
        session.imu_track = imu_track
        session.source_type = 'rtmaps'
        # Reset to DRAFT so user can review videos before launching analysis manually
        session.status = AnalysisSession.Status.DRAFT
        session.progress = 0.0
        session.save(update_fields=['gps_track', 'imu_track', 'source_type', 'status', 'progress'])

        # Synchro GPS↔vidéo AUTO depuis le .rec (parser commun) : scale corrige un fps AVI
        # erroné (désync qui grandit) + offset = décalage de départ. Best-effort.
        try:
            import glob as _glob
            _sync_rec = rec_path if (rec_path and os.path.exists(rec_path)) else None
            if not _sync_rec:
                _cands = [r for r in _glob.glob(os.path.join(os.path.dirname(csv_path or ''), '*.rec'))
                          if 'LogConsole' not in os.path.basename(r)]
                _sync_rec = _cands[0] if _cands else None
            if _sync_rec:
                from wama_data.functions.io.rtmaps_rec import parse_rec
                _p = parse_rec(_sync_rec)
                _vt = _p.get('video_timestamps') or []
                _gp = _p.get('gps') or []
                _fps = getattr(session.cameras.first(), 'fps', None) or 12.0
                if len(_vt) >= 100 and len(_gp) >= 10:
                    session.gps_time_scale = round(_fps * (_vt[-1] - _vt[0]) / (len(_vt) - 1), 5)
                    session.gps_time_offset = round(_vt[0] - _gp[0]['ts'], 4)
                    session.save(update_fields=['gps_time_scale', 'gps_time_offset'])
                    _console(user_id, f"Synchro GPS auto (.rec) : scale={session.gps_time_scale} "
                                      f"offset={session.gps_time_offset}s")
        except Exception:
            logger.debug('GPS sync from .rec failed (non-blocking)', exc_info=True)

        _set_progress(100, "Extraction terminée — prêt pour analyse")
        try:
            from .utils.pass_tracking import mark_completed as _mc
            _mc(session, 'extraction', output_summary={
                'views': sorted(view_metas.keys()),
                'sizes': {k: f"{v.get('width','?')}x{v.get('height','?')}"
                          for k, v in view_metas.items()},
            })
        except Exception:
            logger.debug('extraction pass tracking failed', exc_info=True)
        _console(user_id, "Extraction terminée. Vérifiez les vues puis cliquez sur 'Analyser'.")
        return {'extracted': session_id}

    except Exception as e:
        logger.error(f"RTMaps extraction failed for session {session_id}: {e}", exc_info=True)
        try:
            session = AnalysisSession.objects.get(pk=session_id)
            session.status = AnalysisSession.Status.FAILED
            session.error_message = f"Extraction RTMaps échouée: {e}"
            session.save(update_fields=['status', 'error_message'])
            _console(session.user_id, f"ERREUR extraction RTMaps: {e}")
        except Exception:
            pass
        cache.set(
            f"cam_analyzer_extract_{session_id}",
            {'progress': 0, 'status': f'Erreur: {e}'},
            timeout=3600,
        )
        return {'error': str(e), 'session_id': session_id}


def _extract_h264_frames_to_avi(rec_path: str, output_avi: str, user_id: int) -> None:
    """
    Extract H264 video frames from RTMaps .rec binary stream and write them
    to an AVI file.

    RTMaps stores each video frame as a binary blob in the record line after '='.
    For H264 streams, the blob starts with a NAL unit header (0x00 0x00 0x00 0x01).

    Approach: scan rec file for lines matching the h264 stream, decode each
    frame using cv2.imdecode on the raw JPEG-encoded data embedded in NAL units,
    OR use ffmpeg to remux directly from the rec file if available.
    """
    import subprocess
    import re

    # Strategy 1: Try ffmpeg direct remux (fastest, most reliable)
    # RTMaps .rec files may be playable directly by ffmpeg as raw H264
    try:
        result = subprocess.run(
            ['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', rec_path],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0 and 'h264' in result.stdout.lower():
            proc = subprocess.run(
                ['ffmpeg', '-i', rec_path, '-c:v', 'copy', output_avi, '-y'],
                capture_output=True, text=True, timeout=600,
            )
            if proc.returncode == 0 and os.path.exists(output_avi):
                logger.info(f"[RTMaps] ffmpeg direct remux succeeded: {output_avi}")
                return
    except Exception as e:
        logger.debug(f"[RTMaps] ffmpeg direct remux not available: {e}")

    # Strategy 2: Parse .rec lines, extract JPEG signatures frame-by-frame
    # RTMaps sometimes encodes video frames as Motion JPEG or JPEG-in-H264
    logger.info(f"[RTMaps] Parsing .rec for video frames: {rec_path}")

    VIDEO_STREAM_RE = re.compile(r'h264_stream', re.IGNORECASE)
    LINE_RE = re.compile(r'^(\d+:\d+\.\d+)\s*/\s*([^#]+)#(\d+)@(\d+)=(.*)$', re.DOTALL)

    frames = []
    timestamps = []

    with open(rec_path, 'r', encoding='utf-8', errors='replace') as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue
            m = LINE_RE.match(line)
            if not m:
                continue
            _, stream_name, _, ts_str, value = m.groups()
            if not VIDEO_STREAM_RE.search(stream_name):
                continue

            # Attempt to decode as JPEG
            import numpy as np
            import cv2 as _cv2
            raw_bytes = value.encode('latin-1', errors='replace')
            jpeg_start = raw_bytes.find(b'\xff\xd8')
            if jpeg_start != -1:
                arr = np.frombuffer(raw_bytes[jpeg_start:], dtype=np.uint8)
                img = _cv2.imdecode(arr, _cv2.IMREAD_COLOR)
                if img is not None:
                    frames.append(img)
                    timestamps.append(int(ts_str))

    if not frames:
        logger.warning(f"[RTMaps] No video frames extracted from {rec_path}")
        raise RuntimeError(
            "Impossible d'extraire les frames vidéo du fichier .rec. "
            "Vérifiez que le fichier contient un stream H264/MJPEG."
        )

    # Compute FPS from timestamp differences
    import numpy as np
    fps = 12.0
    if len(timestamps) > 1:
        diffs = np.diff(timestamps)
        median_dt = float(np.median(diffs))
        if median_dt > 0:
            fps = round(1e9 / median_dt, 2)

    h, w = frames[0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*'MJPG')
    writer = cv2.VideoWriter(output_avi, fourcc, fps, (w, h))
    for frame in frames:
        writer.write(frame)
    writer.release()

    logger.info(f"[RTMaps] Wrote {len(frames)} frames @ {fps} fps -> {output_avi}")
