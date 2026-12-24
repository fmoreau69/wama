"""
Django views for Cam Analyzer.
"""
import csv
import io
import json
import logging
import os

import mimetypes

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection
from django.db.models import TextField
from django.db.models.functions import Cast
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import render, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from django.core.cache import cache

from .models import AnalysisSession, AnalysisProfile, CameraView, DetectionFrame, TemporalSegment
from .models import get_unique_filename
from wama.common.utils.console_utils import push_console_line, get_console_lines
from wama.common.utils.volet import volet
from .utils.features import catalog as _features_catalog
from .utils.pass_tracking import sam3_positions
from .utils.result_list import RESULT_FACETS, RESULT_SORTS

logger = logging.getLogger(__name__)


def _console(user_id: int, message: str) -> None:
    """Send message to WAMA console."""
    try:
        push_console_line(user_id, f"[Cam Analyzer] {message}")
        logger.info(message)
    except Exception as e:
        logger.warning(f"Failed to push console line: {e}")


def _get_available_models():
    """List available YOLO models from AI-models directory."""
    models_dir = os.path.join(settings.BASE_DIR, 'AI-models', 'models', 'vision', 'yolo')
    available = []

    for task_dir in ['detect', 'segment']:
        task_path = os.path.join(models_dir, task_dir)
        if not os.path.isdir(task_path):
            continue
        for root, dirs, files in os.walk(task_path):
            for f in files:
                if f.endswith('.pt'):
                    rel_path = os.path.relpath(os.path.join(root, f), settings.BASE_DIR)
                    available.append({
                        'name': f,
                        'path': rel_path.replace('\\', '/'),
                        'task': task_dir,
                    })

    available.sort(key=lambda x: (x['task'], x['name']))
    return available


def _extract_video_metadata(file_path):
    """Extract video metadata (duration, fps, resolution) using cv2."""
    try:
        import cv2
        cap = cv2.VideoCapture(file_path)
        if not cap.isOpened():
            return {}
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        duration = frame_count / fps if fps > 0 else 0
        cap.release()
        return {
            'duration': round(duration, 2),
            'fps': round(fps, 2),
            'width': width,
            'height': height,
        }
    except Exception as e:
        logger.warning(f"Failed to extract video metadata: {e}")
        return {}


# Backwards-compat shim — the real implementation lives in
# ``wama.common.utils.video_compat.ensure_h264`` since this helper is
# shared by upload_camera and the legacy quad-extraction fallback (and
# eventually by other apps + Converter as its trivial H.264 backend).
from wama.common.utils.video_compat import ensure_h264 as _ensure_h264  # noqa: F401


# COCO classes relevant for road analysis
COCO_ROAD_CLASSES = {
    0: 'person',
    1: 'bicycle',
    2: 'car',
    3: 'motorcycle',
    5: 'bus',
    7: 'truck',
    9: 'traffic light',
    11: 'stop sign',
    13: 'bench',
    15: 'cat',
    16: 'dog',
}


# =============================================================================
# Video streaming with Range request support (for seeking)
# =============================================================================

@login_required
@require_http_methods(["GET"])
def stream_video(request, camera_id):
    """Stream a camera video with HTTP Range support for seeking."""
    camera = get_object_or_404(CameraView, id=camera_id, session__user=request.user)
    if not camera.video_file:
        return HttpResponse(status=404)

    file_path = camera.video_file.path
    if request.GET.get('variant') == 'anonymized':
        # La vidéo floutée pour l'affichage (passe `anonymize_blur`) — jamais l'originale à sa
        # place : sans elle, 404, et le lecteur garde ce qu'il montrait.
        from .utils.display_anonymization import anonymized_video
        file_path = anonymized_video(camera)
        if file_path is None:
            return HttpResponse(status=404)
    if not os.path.isfile(file_path):
        return HttpResponse(status=404)

    # La règle des morceaux est COMMUNE depuis le 2026-10-15 (extraite d'ici) : `/media/` la
    # sert aussi, pour tous les lecteurs de WAMA.
    from wama.common.utils.ranged_response import ranged_file_response
    return ranged_file_response(request, file_path,
                                mimetypes.guess_type(file_path)[0] or 'video/mp4')


@login_required
@require_http_methods(["GET"])
def anonymize_detections(request, camera_id):
    """Le document de la passe `anonymize_detect` d'une caméra, tel quel (1 à 3 Mo sur une
    session ENA) — l'aperçu du seuil de floutage du panneau « Anonymisé » le trace sur la vidéo
    d'origine. 404 tant que la détection n'a pas tourné."""
    camera = get_object_or_404(CameraView, id=camera_id, session__user=request.user)
    from django.http import FileResponse
    from .utils.display_anonymization import detections_path
    path = detections_path(camera.session, camera.position)
    if not os.path.isfile(path):
        return HttpResponse(status=404)
    return FileResponse(open(path, 'rb'), content_type='application/json')


# =============================================================================
# Main view
# =============================================================================

@login_required
def index(request):
    """Main Cam Analyzer page."""
    sessions = AnalysisSession.objects.filter(user=request.user)[:20]
    profiles = AnalysisProfile.objects.filter(user=request.user)
    available_models = _get_available_models()

    context = {
        'sessions': sessions,
        'profiles': profiles,
        'available_models': json.dumps(available_models),
        'coco_classes': json.dumps(COCO_ROAD_CLASSES),
        # ⚠ DÉCLARÉ EXPLICITEMENT, jamais hérité (WAMA_VOLETS §5). Le volet de cam_analyzer
        # n'est PAS un inspecteur mais un PANNEAU DE TRAVAIL PERMANENT : les trois sections
        # y sont détournées — « Carte & passages » porte une mini-carte Leaflet de 320 px,
        # plus « Profil actif » et « Exports » —, pilotées par le JS métier et jamais par
        # WamaInspector. L'unité de sélection est une session/un passage, pas une card.
        # Hériter du défaut donnerait le même rendu AUJOURD'HUI ; le déclarer garantit qu'un
        # changement de défaut ne détruira pas la carte demain. Pour la même raison, ses sections
        # ne passent pas en briques avec celles des autres pages (2026-10-28) : elles le feront
        # élément par élément, chacune déclarée (`WAMA_VOLETS §3-ter`, étape ③).
        'volet': volet(medias=True, parametres=True, actions=True, arrangeable=False),
        # La barre commune des RÉSULTATS (2026-12-16) : une tuile par ligne des trois exports CSV,
        # filtrée et triée par la barre des registres — déclarée dans `utils/result_list.py`.
        'result_facets': RESULT_FACETS,
        'result_sort_options': RESULT_SORTS,
        # Cases « Caméras SAM3 » du profil (2026-12-19) : les positions et leurs libellés viennent
        # de la déclaration des caméras (`CameraView.Position`), pas du gabarit.
        'sam3_camera_choices': CameraView.Position.choices,
    }

    return render(request, 'cam_analyzer/index.html', context)


# =============================================================================
# Sessions API
# =============================================================================

@login_required
@require_http_methods(["GET"])
def list_sessions(request):
    """List all sessions for current user."""
    sessions = AnalysisSession.objects.filter(user=request.user)

    data = []
    for s in sessions:
        cameras = []
        for c in s.cameras.all():
            cameras.append({
                'id': c.id,
                'position': c.position,
                'label': c.label,
                'video_url': f'/lab/cam-analyzer/api/cameras/{c.id}/stream/' if c.video_file else None,
                'duration': c.duration,
                'fps': c.fps,
                'width': c.width,
                'height': c.height,
                'time_offset': c.time_offset,
            })
        data.append({
            'id': str(s.id),
            'name': s.name,
            'status': s.status,
            'camera_count': len(cameras),
            'cameras': cameras,
            'profile_id': s.profile_id,
            'created_at': s.created_at.isoformat(),
            'progress': s.progress,
        })

    return JsonResponse({'sessions': data})


@login_required
@require_http_methods(["POST"])
def create_session(request):
    """Create a new analysis session."""
    user_id = request.user.id
    name = request.POST.get('name', '').strip()
    profile_id = request.POST.get('profile_id')

    try:
        profile = None
        if profile_id:
            profile = AnalysisProfile.objects.filter(pk=profile_id, user=request.user).first()

        session = AnalysisSession.objects.create(
            user=request.user,
            name=name or f"Session {AnalysisSession.objects.filter(user=request.user).count() + 1}",
            profile=profile,
            status=AnalysisSession.Status.DRAFT,
        )
        _console(user_id, f"Session créée : {session.name}")

        return JsonResponse({
            'success': True,
            'session_id': str(session.id),
            'name': session.name,
        })

    except Exception as e:
        logger.error(f"Error creating session: {e}", exc_info=True)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(["GET"])
def get_session(request, session_id):
    """Get full session details."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    from .utils.display_anonymization import anonymized_video, detections_path

    cameras = []
    for c in session.cameras.all():
        cameras.append({
            'id': c.id,
            'position': c.position,
            'label': c.label,
            'video_url': f'/lab/cam-analyzer/api/cameras/{c.id}/stream/' if c.video_file else None,
            # La vidéo floutée de la passe `anonymize_blur`, que l'option « Anonymisé » du volet
            # droit sert à la place de l'originale (affichage seul).
            'anonymized_video_url': (f'/lab/cam-analyzer/api/cameras/{c.id}/stream/?variant=anonymized'
                                     if c.video_file and anonymized_video(c) else None),
            # …et ses détections, que l'aperçu du seuil de floutage trace (panneau « Anonymisé »).
            'anonymize_detections_url': (f'/lab/cam-analyzer/api/cameras/{c.id}/anonymize-detections/'
                                         if os.path.isfile(detections_path(session, c.position)) else None),
            'filename': os.path.basename(c.video_file.name) if c.video_file else '',
            'duration': c.duration,
            'fps': c.fps,
            'width': c.width,
            'height': c.height,
            'time_offset': c.time_offset,
        })

    # Trace de la vue de dessus : UNE entrée par fixe GPS (`gps_fixes`), toutes servies jusqu'à
    # 12 000 (2 h 20 à 1 Hz ≈ 8 400). Jusqu'au 2026-10-13 on servait une entrée sur 8 des 24 000 :
    # chaque fixe y figure trois fois (trames RMC, GGA, GLL), un point servi sur trois portait une
    # position déjà vieille de 0,4 s, et l'interpolation tous les 2,7 s dessinait la navette jusqu'à
    # 2,3 m en arrière (0,4 m en médiane).
    from .utils.ego_pose import gps_fixes
    gps_full = gps_fixes(session)
    if len(gps_full) > 12000:
        step = max(1, len(gps_full) // 12000)
        gps_sampled = [
            {'ts': p.get('ts'), 'lat': p.get('lat'), 'lon': p.get('lon'),
             'heading': p.get('heading'), 'speed_kmh': p.get('speed_kmh')}
            for p in gps_full[::step]
        ]
    else:
        gps_sampled = [
            {'ts': p.get('ts'), 'lat': p.get('lat'), 'lon': p.get('lon'),
             'heading': p.get('heading'), 'speed_kmh': p.get('speed_kmh')}
            for p in gps_full
        ]

    return JsonResponse({
        'id': str(session.id),
        'name': session.name,
        'status': session.status,
        'profile_id': session.profile_id,
        'config': session.config,
        'cameras': cameras,
        'progress': session.progress,
        'results_summary': session.results_summary,
        # Catalogue des bascules ⚑ Modes (registre + état effectif) — l'UI s'auto-génère
        # depuis ces métadonnées (libellé/description/scope), zéro HTML par bascule.
        'features': _features_catalog(session),
        'intersection_windows': session.intersection_windows,
        'gps_track': gps_sampled,
        'gps_time_offset': getattr(session, 'gps_time_offset', 0.0) or 0.0,
        'gps_time_scale': getattr(session, 'gps_time_scale', 1.0) or 1.0,
        'lane_width_m': getattr(session, 'lane_width_m', 0.0) or 0.0,
        'created_at': session.created_at.isoformat(),
        'error_message': session.error_message,
    })


@login_required
@require_http_methods(["POST"])
def set_gps_offset(request, session_id):
    """Enregistre l'offset de synchro GPS↔vidéo (secondes) — recalage manuel, appliqué
    à l'affichage, sans ré-analyse. Réutilisable à tout moment en cas de désync."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    try:
        offset = float(json.loads(request.body or '{}').get('gps_time_offset', 0.0))
    except (ValueError, TypeError):
        return JsonResponse({'error': 'offset invalide'}, status=400)
    session.gps_time_offset = offset
    session.save(update_fields=['gps_time_offset'])
    return JsonResponse({'success': True, 'gps_time_offset': offset})


@login_required
@require_http_methods(["POST"])
def set_camera_yaw(request, session_id):
    """Enregistre le yaw de montage réel de chaque caméra (deg, sens horaire depuis
    l'avant véhicule) dans `session.config['camera_yaw']` — les caméras terrain ne sont
    pas toutes exactement à 0/±90/180°, et une erreur de yaw décale latéralement tous
    les objets de la vue (sin(Δyaw)·distance). Appliqué immédiatement au rendu vue de
    dessus, et au tracking 360°/prédiction au prochain calcul (pas de ré-analyse)."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    _POS = ('front', 'right', 'rear', 'left')
    try:
        body = json.loads(request.body or '{}')
        yaw = {k: float(v) for k, v in (body.get('camera_yaw') or {}).items() if k in _POS}
        # FOV réels par caméra (vari-focales latérales : réglage terrain incertain) — `h` et/ou
        # `v`, complétés ci-dessous par les proportions de l'image.
        fov = {k: {a: float(x) for a, x in (v or {}).items() if a in ('h', 'v')}
               for k, v in (body.get('camera_fov') or {}).items() if k in _POS}
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': 'camera_yaw/camera_fov invalide'}, status=400)
    # Un sténopé à pixels carrés n'a QU'UNE focale : le champ donné (V de préférence — c'est lui
    # que les distances valident) fixe l'autre par les proportions de l'image de CETTE caméra. Le
    # couple de la fiche F1015 (97° H ↔ 53° V, angles de bord à bord d'un objectif à distorsion)
    # donnait deux focales sur la vidéo 384×244 — objets latéraux mal orientés aux jonctions
    # (mesuré le 2026-10-02). Un couple fourni en entier n'est gardé que s'il est cohérent.
    from .utils.prediction_adapter import square_pixel_fov
    dims = {c.position: (c.width, c.height) for c in session.cameras.all()}
    for pos, f in list(fov.items()):
        if not f:
            fov.pop(pos)
            continue
        w, h = dims.get(pos, (None, None))
        pair = square_pixel_fov(w, h, fov_v=f.get('v')) if 'v' in f else \
            square_pixel_fov(w, h, fov_h=f.get('h'))
        if pair is None:
            return JsonResponse({'error': f'taille d’image inconnue pour la caméra {pos}'}, status=400)
        if 'h' in f and 'v' in f and abs(pair[0] - f['h']) > 1.0:
            return JsonResponse({'error': (
                f"champ {f['h']}° H × {f['v']}° V incohérent pour l'image {w}×{h} de la caméra {pos} "
                f"(pixels carrés : {f['v']}° V ↔ {pair[0]}° H)")}, status=400)
        fov[pos] = {'h': pair[0], 'v': pair[1]}
    cfg = session.config or {}
    if yaw or 'camera_yaw' in (body or {}):
        cfg['camera_yaw'] = yaw
    if fov:
        cfg['camera_fov'] = {**(cfg.get('camera_fov') or {}), **fov}
    ant = body.get('gps_antenna')
    if isinstance(ant, (list, tuple)) and len(ant) >= 2:
        try:
            cfg['gps_antenna'] = [max(-2.0, min(2.0, float(ant[0]))),
                                  max(-1.0, min(5.0, float(ant[1])))]
        except (TypeError, ValueError):
            pass
    session.config = cfg
    session.save(update_fields=['config'])
    return JsonResponse({'success': True, 'camera_yaw': cfg.get('camera_yaw'),
                         'camera_fov': cfg.get('camera_fov'),
                         'gps_antenna': cfg.get('gps_antenna')})


@login_required
@require_http_methods(["POST"])
def set_features(request, session_id):
    """Surcharges des bascules de fonctionnalités (⚑ Modes) — comparer AVEC/SANS chaque
    amélioration du positionnement/cap/distances. Registre : `utils/features.py` ;
    mécanisme générique : `wama/common/utils/feature_flags.py`. Les bascules `live`
    agissent au rendu suivant ; les `compute` au prochain calcul d'indicateurs."""
    from .utils.features import clean_overrides, catalog
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    try:
        raw = json.loads(request.body or '{}').get('features')
    except ValueError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    cfg = session.config or {}
    cfg['features'] = {**(cfg.get('features') or {}), **clean_overrides(raw)}
    session.config = cfg
    session.save(update_fields=['config'])
    return JsonResponse({'success': True, 'features': catalog(session)})


@login_required
@require_http_methods(["POST"])
def sync_from_rec(request, session_id):
    """Recalcule la synchro GPS↔vidéo (scale+offset) depuis le .rec RTMaps + la largeur
    de voie. Cherche un .rec dans le dossier input de l'utilisateur (best-effort)."""
    import glob
    from django.conf import settings
    from wama_data.functions.io.rtmaps_rec import parse_rec
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    from wama.common.utils.media_paths import app_media_dir
    base = os.path.join(settings.MEDIA_ROOT,
                        app_media_dir('cam_analyzer', request.user.id, 'input'))
    recs = [r for r in glob.glob(os.path.join(base, '**', '*.rec'), recursive=True)
            if 'LogConsole' not in os.path.basename(r)]
    if not recs:
        return JsonResponse({'error': 'Aucun .rec trouvé dans le dossier input.'}, status=404)
    p = parse_rec(recs[0])
    vt = p.get('video_timestamps') or []
    gp = p.get('gps') or []
    if len(vt) < 100 or len(gp) < 10:
        return JsonResponse({'error': 'Parsing .rec insuffisant (vidéo/GPS).'}, status=422)
    front = session.cameras.filter(position='front').first()
    fps = getattr(front, 'fps', None) or 12.0
    session.gps_time_scale = round(fps * (vt[-1] - vt[0]) / (len(vt) - 1), 5)
    session.gps_time_offset = round(vt[0] - gp[0]['ts'], 4)
    lane = None
    try:
        from .utils.lane_estimator import estimate_lane_width
        if front and getattr(front, 'ground_homography', None):
            lane = estimate_lane_width(front)
            if lane:
                session.lane_width_m = lane
    except Exception:
        pass
    session.save(update_fields=['gps_time_scale', 'gps_time_offset', 'lane_width_m'])
    return JsonResponse({'success': True, 'gps_time_scale': session.gps_time_scale,
                         'gps_time_offset': session.gps_time_offset, 'lane_width_m': lane,
                         'rec': os.path.basename(recs[0])})


@login_required
@require_http_methods(["POST"])
def prediction_annotate(request, session_id):
    """Lance (en tâche de fond) le calcul des indicateurs Prédiction (TTC/PET par
    trajectoire) pour la session → stockés sur les détections (prediction_ttc/pet)."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    # Entrée API héritée : la passe `indicators` du pipeline est désormais le chemin principal
    # (bouton retiré du volet). Même tâche, même suivi de passe quel que soit le point d'entrée.
    # file de la session, comme toute passe (`launch_session_passes`)
    from .utils.pass_tracking import launch_session_passes
    res = launch_session_passes(session.id, ['indicators'])
    return JsonResponse({'success': True, **res})


@login_required
@require_http_methods(["POST"])
def update_session(request, session_id):
    """Update session name or profile."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    name = request.POST.get('name')
    profile_id = request.POST.get('profile_id')

    if name is not None:
        session.name = name.strip()
    if profile_id is not None:
        if profile_id:
            session.profile = AnalysisProfile.objects.filter(pk=profile_id, user=request.user).first()
        else:
            session.profile = None

    session.save()
    return JsonResponse({'success': True})


@login_required
@require_http_methods(["POST", "DELETE"])
def delete_session(request, session_id):
    """Delete an analysis session and its files."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    user_id = request.user.id

    # Delete camera video files — mais SEULEMENT si aucune AUTRE session ne référence
    # le même fichier (une session dupliquée partage les vidéos source) : sinon on
    # abîmerait la copie/l'original. Réf-aware (cf. safe_delete_file de common/).
    for camera in session.cameras.all():
        if camera.video_file:
            try:
                fname = camera.video_file.name
                shared = CameraView.objects.filter(video_file=fname).exclude(
                    session_id=session.id).exists()
                if shared:
                    logger.info(f"Fichier vidéo conservé (partagé) : {fname}")
                else:
                    camera.video_file.delete(save=False)
            except Exception as e:
                logger.warning(f"Failed to delete camera file: {e}")

    # Les LIGNES D'EXÉCUTION communes partent avec la session (même geste que le retrait d'une card
    # Médias, `queue_duplication.release_card_files`) : elles n'ont pas de clé étrangère.
    from wama.common.services import process_runs
    process_runs.safely(process_runs.forget, session)
    session.delete()
    _console(user_id, f"Session supprimée : {session.name}")

    return JsonResponse({'success': True})


@login_required
@require_http_methods(["POST"])
def duplicate_session(request, session_id):
    """
    Duplique une session À L'IDENTIQUE (données extraites + détections + passes +
    événements + calibration par caméra), en **partageant les fichiers vidéo source**
    (suppression réf-aware côté delete_session) → tester/debug sur une copie sans
    risquer la session d'origine (indispensable en WAMA Lab). Ne relance aucune analyse.
    """
    import uuid
    from django.db import transaction
    from .models import LaneEvent, ConflictEvent
    src = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    with transaction.atomic():
        # 1) Session (nouveau pk UUID).
        new = AnalysisSession.objects.get(pk=src.pk)
        new._state.adding = True
        new.id = uuid.uuid4()
        new.name = f"{src.name} (copie)"
        new.task_id = ''
        # Le PROFIL est recopié lui aussi (Fabien, 2026-12-24 : « une vraie duplication de profile ») : une
        # copie sert à essayer des réglages, et un profil partagé faisait écrire dans celui de l'original.
        if src.profile_id:
            new.profile = duplicate_profile(src.profile)
        new.save(force_insert=True)

        # 2) Caméras — fichiers vidéo PARTAGÉS (même chemin), ground_homography copiée.
        cam_map = {}
        for c in CameraView.objects.filter(session=src):
            old_id = c.pk
            c.pk = None
            c._state.adding = True
            c.session = new
            c.save(force_insert=True)
            cam_map[old_id] = c

        # 3) DetectionFrame (volumineux → bulk batché, streaming).
        BATCH = 2000
        buf = []

        def _flush(model, rows):
            if rows:
                model.objects.bulk_create(rows, batch_size=BATCH)

        for df in DetectionFrame.objects.filter(camera__session=src).iterator(chunk_size=BATCH):
            nc = cam_map.get(df.camera_id)
            if not nc:
                continue
            df.pk = None
            df._state.adding = True
            df.camera = nc
            buf.append(df)
            if len(buf) >= BATCH:
                _flush(DetectionFrame, buf)
                buf = []
        _flush(DetectionFrame, buf)

        # 4) LaneEvent (lié caméra).
        buf = []
        for ev in LaneEvent.objects.filter(camera__session=src).iterator():
            nc = cam_map.get(ev.camera_id)
            if not nc:
                continue
            ev.pk = None
            ev._state.adding = True
            ev.camera = nc
            buf.append(ev)
        _flush(LaneEvent, buf)

        # 5) Événements liés session (+ camera éventuelle).
        for Model in (ConflictEvent, TemporalSegment):
            buf = []
            for ev in Model.objects.filter(session=src).iterator():
                ev.pk = None
                ev._state.adding = True
                ev.session = new
                cid = getattr(ev, 'camera_id', None)
                if cid:
                    ev.camera = cam_map.get(cid)
                buf.append(ev)
            _flush(Model, buf)

        # 6) Passes = lignes d'exécution communes (`ProcessRun`) : la copie est « à l'identique »,
        # passes comprises — leurs lignes suivent, réadressées sur la nouvelle session.
        from wama.common.models import ProcessRun
        from wama.common.services import process_runs
        dst = process_runs.address(new)
        rows = []
        for run in process_runs.lines(src):
            run.pk = None
            run._state.adding = True
            run.object_id = dst['object_id']
            rows.append(run)
        _flush(ProcessRun, rows)

    _console(request.user.id, f"Session dupliquée : {new.name}")
    return JsonResponse({'success': True, 'id': str(new.id), 'name': new.name})


def duplicate_profile(profile):
    """Une copie du profil, au même propriétaire, sous un nom libre (« … (copie) », puis « (copie 2) »…) —
    par la brique commune de duplication. Mêmes réglages : rien de la session copiée ne devient périmé."""
    from wama.common.utils.queue_duplication import duplicate_instance
    taken = set(AnalysisProfile.objects.filter(user_id=profile.user_id).values_list('name', flat=True))
    name, n = f"{profile.name} (copie)", 1
    while name in taken:
        n += 1
        name = f"{profile.name} (copie {n})"
    return duplicate_instance(profile, reset_fields={'name': name})


@login_required
@require_http_methods(["POST"])
def calibrate_homography(request, session_id):
    """
    Calibration de l'homographie sol par 4 coins d'un objet-sol normé (passage
    piéton). Reçoit les 4 coins cliqués (repère pixel de la caméra) + les
    dimensions réelles du passage → calcule les coords sol (repère navette) →
    homographie par DLT → l'enregistre dans camera.ground_homography (par session)
    + profile.geometry_enabled.

    Conçu pour être RÉUTILISÉ tel quel par une future auto-détection SAM3 : seule
    la source des 4 coins changerait (clics → détection), tout l'aval est partagé.
    """
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    profile = session.profile
    if not profile:
        return JsonResponse({'error': "La session n'a pas de profil"}, status=400)
    try:
        data = json.loads(request.body or '{}')
        position = data['position']
        image_points = [[float(u), float(v)] for u, v in data['image_points']]
        crossing_width_m = float(data['crossing_width_m'])   # en travers (axe X)
        crossing_length_m = float(data['crossing_length_m'])  # le long (axe Y, proche→loin)
        near_distance_m = float(data.get('near_distance_m', 0.0))
        lateral_offset_m = float(data.get('lateral_offset_m', 0.0))
    except (KeyError, ValueError, TypeError) as e:
        return JsonResponse({'error': f'Paramètres invalides : {e}'}, status=400)
    if len(image_points) != 4:
        return JsonResponse(
            {'error': 'Il faut exactement 4 coins : proche-G, proche-D, loin-D, loin-G'},
            status=400)

    # Cœur partagé auto/manuel : coins ordonnés (clics dans l'ordre) → DLT + validation.
    import numpy as np
    from .utils.calibration import homography_from_quad
    res = homography_from_quad(
        image_points, crossing_width_m, crossing_length_m,
        near_distance_m=near_distance_m, lateral_offset_m=lateral_offset_m,
        reorder=False,   # les 4 clics sont déjà dans l'ordre proche-G/D, loin-D/G
    )
    if res is None:
        return JsonResponse(
            {'error': 'Homographie non résoluble (coins alignés / dégénérés)'}, status=400)
    H = np.asarray(res['H'])

    # Sanity : distance projetée du bas-centre de l'image (point sol le plus proche).
    cam = session.cameras.filter(position=position).first()
    if not cam:
        return JsonResponse({'error': f'Caméra « {position} » introuvable'}, status=400)
    sample = None
    if cam.width and cam.height:
        p = H @ np.array([cam.width / 2.0, cam.height - 1.0, 1.0])
        if abs(p[2]) > 1e-9:
            sample = {'pixel': [cam.width / 2.0, cam.height - 1.0],
                      'ground_xy': [round(float(p[0] / p[2]), 2), round(float(p[1] / p[2]), 2)]}

    # Stockage PAR CAMÉRA (par session) — plus sur le profil partagé (Phase 0).
    cam.ground_homography = {
        'homography': res['H'],
        'source': 'crossing_dlt',
        'rms_error_m': res['rms_error_m'],
        'crossing': {'width_m': crossing_width_m, 'length_m': crossing_length_m,
                     'near_distance_m': near_distance_m, 'lateral_offset_m': lateral_offset_m},
    }
    cam.save(update_fields=['ground_homography'])
    if not profile.geometry_enabled:
        profile.geometry_enabled = True
        profile.save(update_fields=['geometry_enabled'])
    _console(request.user.id,
             f"Calibration homographie « {position} » enregistrée (RMS {res['rms_error_m']} m)")
    return JsonResponse({'success': True, 'position': position, 'sample': sample,
                         'rms_error_m': res['rms_error_m']})


@login_required
@require_http_methods(["POST"])
def sam3_test_frame(request, session_id):
    """Lance un test SAM3 sur UNE frame (tâche gpu). Le front interroge sam3_test_result."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    try:
        data = json.loads(request.body or '{}')
        position = data['position']
        frame_number = int(data['frame_number'])
        min_conf = float(data.get('min_confidence', 0.0))
        calibrate = bool(data.get('calibrate', False))
    except (KeyError, ValueError, TypeError) as e:
        return JsonResponse({'error': f'Paramètres invalides : {e}'}, status=400)
    from django.core.cache import cache
    cache.set(f"sam3_test_{session_id}", {'status': 'running'}, 600)
    from .tasks import sam3_test_frame_task
    _pause_live(session_id)   # tâches GPU manuelles prioritaires sur le Live
    sam3_test_frame_task.delay(str(session_id), position, frame_number, min_conf, calibrate)
    return JsonResponse({'success': True, 'status': 'running'})


@login_required
@require_http_methods(["GET"])
def sam3_test_result(request, session_id):
    """Résultat du dernier test SAM3 (cache) : {status: running|done|error|idle, ...}."""
    get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    from django.core.cache import cache
    return JsonResponse(cache.get(f"sam3_test_{session_id}") or {'status': 'idle'})


# =============================================================================
# Camera management
# =============================================================================

@login_required
@require_http_methods(["POST"])
def upload_camera(request, session_id):
    """Upload a video file and assign it to a camera position."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    user_id = request.user.id

    position = request.POST.get('position')
    video_file = request.FILES.get('video_file')

    if not position or position not in dict(CameraView.Position.choices):
        return JsonResponse({'success': False, 'error': 'Position invalide'}, status=400)

    if not video_file:
        return JsonResponse({'success': False, 'error': 'Aucun fichier vidéo'}, status=400)

    try:
        # Delete existing camera at this position if any
        existing = session.cameras.filter(position=position).first()
        if existing:
            if existing.video_file:
                existing.video_file.delete()
            existing.delete()

        # Create new camera view
        camera = CameraView.objects.create(
            session=session,
            position=position,
            video_file=video_file,
            label=os.path.splitext(video_file.name)[0],
        )

        # Re-encode to H.264 if needed (MPEG-4 Part 2 etc. not playable in browser)
        from wama.common.utils.video_compat import ensure_h264
        converted = ensure_h264(camera.video_file.path)
        if converted:
            _console(user_id, f"  Vidéo ré-encodée en H.264 pour compatibilité navigateur")
            # If the extension was promoted (e.g. .avi → .mp4), update the DB pointer
            if isinstance(converted, str) and converted != camera.video_file.path:
                new_rel = os.path.relpath(converted, settings.MEDIA_ROOT).replace('\\', '/')
                camera.video_file.name = new_rel
                camera.save(update_fields=['video_file'])

        # Extract metadata
        meta = _extract_video_metadata(camera.video_file.path)
        if meta:
            camera.duration = meta.get('duration')
            camera.fps = meta.get('fps')
            camera.width = meta.get('width')
            camera.height = meta.get('height')
            camera.save()

        _console(user_id, f"Caméra {camera.get_position_display()} : {video_file.name}")

        return JsonResponse({
            'success': True,
            'camera': {
                'id': camera.id,
                'position': camera.position,
                'label': camera.label,
                'video_url': f'/lab/cam-analyzer/api/cameras/{camera.id}/stream/',
                'filename': video_file.name,
                'duration': camera.duration,
                'fps': camera.fps,
                'width': camera.width,
                'height': camera.height,
                'time_offset': camera.time_offset,
            }
        })

    except Exception as e:
        logger.error(f"Error uploading camera: {e}", exc_info=True)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(["POST", "DELETE"])
def delete_camera(request, camera_id):
    """Delete a camera from a session."""
    camera = get_object_or_404(CameraView, pk=camera_id, session__user=request.user)

    if camera.video_file:
        try:
            camera.video_file.delete()
        except Exception:
            pass

    camera.delete()
    return JsonResponse({'success': True})


@login_required
@require_http_methods(["POST"])
def update_camera_position(request, camera_id):
    """Update a camera's position (drag & drop reassignment)."""
    camera = get_object_or_404(CameraView, pk=camera_id, session__user=request.user)

    data = json.loads(request.body) if request.content_type == 'application/json' else request.POST
    new_position = data.get('position')

    if not new_position or new_position not in dict(CameraView.Position.choices):
        return JsonResponse({'success': False, 'error': 'Position invalide'}, status=400)

    # Swap if target position is occupied
    existing = CameraView.objects.filter(session=camera.session, position=new_position).first()
    if existing and existing.pk != camera.pk:
        old_position = camera.position
        existing.position = old_position
        existing.save()

    camera.position = new_position
    camera.save()

    return JsonResponse({'success': True})


# =============================================================================
# Analysis
# =============================================================================

@login_required
@require_http_methods(["POST"])
def start_analysis(request, session_id):
    """Start YOLO detection analysis for a session."""
    from .tasks import process_session_task

    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    user_id = request.user.id

    if session.cameras.count() == 0:
        return JsonResponse({'success': False, 'error': 'Aucune caméra assignée'}, status=400)

    if not session.profile:
        return JsonResponse({'success': False, 'error': 'Aucun profil d\'analyse sélectionné'}, status=400)

    if session.status in (AnalysisSession.Status.PROCESSING, AnalysisSession.Status.PENDING):
        return JsonResponse({'success': False, 'error': 'Analyse déjà en cours ou en attente'}, status=400)

    # Clear previous detection results if re-running
    DetectionFrame.objects.filter(camera__session=session).delete()

    session.status = AnalysisSession.Status.PENDING
    session.progress = 0.0
    session.error_message = ''
    session.results_summary = {}
    session.save()

    _pause_live(session_id)   # tâches GPU manuelles prioritaires sur le Live
    task = process_session_task.delay(str(session_id))
    cache.set(f"cam_analyzer_task_{session_id}", task.id, timeout=86400)
    _console(user_id, f"Analyse lancée pour la session : {session.name}")

    return JsonResponse({
        'success': True,
        'task_id': task.id,
    })


@login_required
@require_http_methods(["POST"])
def cancel_analysis(request, session_id):
    """Cancel a running analysis."""
    from .tasks import stop_cam_analyzer

    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    user_id = request.user.id

    if session.status not in (AnalysisSession.Status.PROCESSING, AnalysisSession.Status.PENDING):
        return JsonResponse({'success': False, 'error': 'Aucune analyse en cours'})

    _console(user_id, f"Annulation demandée pour la session : {session.name}")

    # Set cache flag (cooperative cancellation, checked every 100 frames)
    stop_cam_analyzer(user_id)

    # Force-revoke the running task — sends SIGTERM if YOLO is stuck
    task_id = cache.get(f"cam_analyzer_task_{session_id}")
    if task_id:
        try:
            from celery import current_app
            current_app.control.revoke(task_id, terminate=True, signal='SIGTERM')
            _console(user_id, f"Révocation forcée du task {task_id[:8]}...")
        except Exception as e:
            logger.warning(f"Failed to revoke task {task_id}: {e}")
        cache.delete(f"cam_analyzer_task_{session_id}")
    # une tâche tuée (SIGTERM) ne passe pas par sa propre annulation : file vidée, verrou levé ici
    from .utils.pass_tracking import abort_session_chain
    abort_session_chain(session.id)

    # Proposition C — Cancel maps to PAUSED, not FAILED, so partial data
    # (DetectionFrames already committed) remains usable. The user can
    # restart and the skip-if-done logic in process_session_task preserves
    # what was done.
    if session.status == AnalysisSession.Status.PENDING:
        session.status = AnalysisSession.Status.PAUSED
        session.error_message = "Annulé par l'utilisateur"
        session.progress = 0
        session.save()
        return JsonResponse({'success': True, 'message': 'Analyse annulée', 'immediate': True})

    session.status = AnalysisSession.Status.PAUSED
    session.error_message = "Annulé par l'utilisateur (données partielles conservées)"
    session.save(update_fields=['status', 'error_message'])

    return JsonResponse({'success': True, 'message': 'Annulation envoyée — données partielles conservées'})


@login_required
@require_http_methods(["GET"])
def list_passes(request, session_id):
    """
    Pipeline status: every pass of this session (its common execution line, `ProcessRun`),
    with stale/missing detection computed on the fly so the UI badge is fresh.
    """
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    from .utils.pass_tracking import (recompute_stale, get_passes_status,
                                      reconcile_interrupted_calc_passes)
    try:
        # une passe de calcul RUNNING sans chaîne en cours est INTERROMPUE : sans cette
        # réconciliation, son bouton restait ⏳ à vie et la relance était impossible
        reconcile_interrupted_calc_passes(session)
        recompute_stale(session)
    except Exception as exc:
        logger.warning(f"recompute_stale failed: {exc}")
    # `chain_queued` : une chaîne de calculs est en FILE ou en cours (verrou de `run_passes`) —
    # le panneau continue de suivre même si aucune passe n'a encore démarré.
    from .utils.pass_tracking import (calc_chain_key as _calc_chain_key, queued_session_passes,
                                      annotate_eta, chain_eta_remaining)
    rows = get_passes_status(session)
    queued = queued_session_passes(session.id)
    # ETA par passe et total restant (2026-10-01) — service commun `eta_estimator`, rendu `WamaEta`
    try:
        annotate_eta(session, rows)
        eta_chain = chain_eta_remaining(session, rows, queued)
    except Exception:
        logger.warning('ETA des passes indisponible', exc_info=True)
        eta_chain = None
    return JsonResponse({'passes': rows,
                         'chain_queued': bool(cache.get(_calc_chain_key(session.id))),
                         # passes EN FILE derrière la chaîne en cours (elles s'empilent, 2026-09-30)
                         'queued_passes': queued,
                         'eta_chain_s': eta_chain})


@login_required
@require_http_methods(["POST"])
def run_passes(request, session_id):
    """
    Orchestrator: dispatch the right Celery tasks for the requested
    pass types. Body: {"types": [...], "force": bool}. When ``types`` is
    empty or omitted, runs every missing-or-stale pass.
    """
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    if not session.profile:
        return JsonResponse({'success': False, 'error': 'Aucun profil assigné'}, status=400)

    try:
        body = json.loads(request.body) if request.content_type == 'application/json' else {}
    except Exception:
        body = {}
    requested = list(body.get('types') or [])
    force = bool(body.get('force', False))

    from .utils.pass_tracking import (recompute_stale, get_passes_status,
                                      reconcile_interrupted_calc_passes)
    reconcile_interrupted_calc_passes(session)
    recompute_stale(session)
    statuses = get_passes_status(session)

    needs_run = set()
    # Une passe `on_demand` (registre) ne part que NOMMÉE : ni « tout relancer », ni « compléter ».
    unnamed = [s for s in statuses if not s.get('on_demand')]
    if force and requested:
        needs_run.update(requested)
    elif force:
        needs_run.update(s['pass_type'] for s in unnamed)
    elif requested:
        needs_run.update(requested)
    else:
        # default: all missing or stale or failed (vocabulaire commun : une passe jamais jouée
        # est `PENDING`, comme dans la bande des process)
        from wama.common.models import JOB_FAILURE, JOB_PENDING, JOB_STALE
        for s in unnamed:
            if s['status'] in (JOB_PENDING, JOB_STALE, JOB_FAILURE):
                needs_run.add(s['pass_type'])

    # Dispatch matrix : a request can mix derived computers + full passes.
    # Order matters — heavy passes (process_session_task) before light ones.
    launched = []
    queued = []      # passes de calcul mises EN FILE derrière une chaîne en cours

    # 1. Windows recompute (synchronous, cheapest)
    if 'intersection_windows' in needs_run:
        from .utils.window_recompute import recompute_intersection_windows
        recompute_intersection_windows(session, session.profile)
        launched.append('intersection_windows')
        needs_run.discard('intersection_windows')

    # 2. Tout le reste en UNE chaîne ordonnée — détection (process_session_task, yolo + yolopv2
    #    et leurs suites internes), puis SAM3, profondeur, recalage ortho, puis les calculs —,
    #    MISE EN FILE si une chaîne tourne déjà pour la session (elles s'empilent, 2026-09-30).
    #    ⚠ Avant : une demande « détection + autre analyse » n'exécutait que la détection, le
    #    reste (profondeur, recalage ortho…) était ABANDONNÉ sans le dire.
    if needs_run:
        from .utils.pass_tracking import _STAGE, DETECTION_KEYS, launch_session_passes
        _detection = bool(needs_run & set(DETECTION_KEYS))
        # Gating DÉRIVÉ du graphe (2026-09-07) : un CALCUL dérive des détections ; sans une
        # seule DetectionFrame il n'a rien à lire — sauf si la détection est dans la demande.
        if not _detection and any(_STAGE.get(pt) == 'calcul' for pt in needs_run) \
                and not DetectionFrame.objects.filter(camera__session=session).exists():
            return JsonResponse({
                'success': False,
                'error': "Aucune détection en base : lancer l'ANALYSE d'abord — les calculs "
                         "dérivent des détections, ils n'ont rien à lire.",
            }, status=409)
        # Une relance EXPLICITE de yolo/yolopv2 = l'utilisateur veut la RE-exécuter → forcer.
        # Sinon le STALE la considère « déjà faite » (des frames existent) et la skip.
        _detect_force = force or bool(needs_run & set(requested) & set(DETECTION_KEYS))
        _pause_live(session_id)
        cache.delete(f"stop_cam_analyzer_{request.user.id}")
        res = launch_session_passes(session.id, needs_run, detect_force=_detect_force)
        launched.extend(res['launched'])
        queued.extend(res['queued'])

    return JsonResponse({
        'success': True,
        'launched': launched,
        'queued': queued,
        'requested': sorted({s for s in needs_run} | {l for l in launched} | set(queued)),
        'force': force,
    })


def _pause_live(session_id):
    """Suspend le mode Live (curseur purgé + flag stop) : les tâches GPU MANUELLES
    sont PRIORITAIRES sur l'analyse au fil de la lecture — elles partagent le même
    slot worker GPU, et une tâche batch coincée > 5 min derrière la boucle live
    déclenchait le watchdog « worker mort » (constat utilisateur 2026-07-19)."""
    cache.delete(f"cam_live_cursor_{session_id}")
    if cache.get(f"cam_live_lock_{session_id}"):
        cache.set(f"cam_live_stop_{session_id}", 'preempt', timeout=300)


@login_required
@require_http_methods(["POST"])
def complete_analysis(request, session_id):
    """Complétion d'analyse (étape 2 analyse incrémentale) : analyse UNIQUEMENT les
    tranches du scope demandé absentes du registre de couverture. Body :
    {"scope": "full" | "windows"}. Ne wipe rien ; les coutures se réparent au prochain
    « Calculer les indicateurs » (tracking 360°)."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    if not session.profile:
        return JsonResponse({'success': False, 'error': 'Aucun profil assigné'}, status=400)
    try:
        scope = (json.loads(request.body or '{}').get('scope') or 'full')
    except ValueError:
        scope = 'full'
    if scope not in ('full', 'windows'):
        return JsonResponse({'success': False, 'error': f'scope invalide: {scope}'}, status=400)
    if scope == 'windows' and not session.intersection_windows:
        return JsonResponse({'success': False,
                             'error': 'Aucune fenêtre d\'intersection sur cette session'}, status=400)
    from .tasks import process_session_task
    _pause_live(session_id)
    cache.delete(f"stop_cam_analyzer_{request.user.id}")
    session.status = AnalysisSession.Status.PENDING
    session.progress = 0
    session.save(update_fields=['status', 'progress'])
    task = process_session_task.delay(str(session.id), force_rerun=False,
                                      chain_sam3=False, completion_scope=scope)
    cache.set(f"cam_analyzer_task_{session.id}", task.id, timeout=86400)
    return JsonResponse({'success': True, 'scope': scope, 'task_id': task.id})


@login_required
@require_http_methods(["POST"])
def live_cursor(request, session_id):
    """Curseur du mode « analyse au fil de la lecture » (étape 3). Body :
    {"t": secondes_video, "enabled": bool, "lookahead": s}. Pose le curseur en cache et
    démarre `live_analysis_task` si aucune instance ne tourne (verrou). enabled=false
    efface le curseur (la tâche s'éteint d'elle-même après inactivité)."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    if not session.profile:
        return JsonResponse({'success': False, 'error': 'Aucun profil assigné'}, status=400)
    try:
        body = json.loads(request.body or '{}')
    except ValueError:
        body = {}
    if session.status in (AnalysisSession.Status.PENDING, AnalysisSession.Status.PROCESSING):
        # Une analyse batch est en file/en cours : le Live lui rendrait le slot GPU
        # inaccessible — refus explicite (le client désactive le bouton).
        return JsonResponse({'success': False, 'running': False,
                             'error': 'analyse en cours'}, status=409)
    # Curseur, arrêt explicite et verrou de lancement : brique COMMUNE `playhead_follow`
    # (2026-09-24) — mêmes clés `cam_live_*`, même comportement. Le verrou de lancement y porte
    # son cas vécu : 1 440 messages empilés en file le 2026-07-19 sans lui.
    from wama.common.services.playhead_follow import Channel, post_cursor
    from .tasks import live_analysis_task
    channel = Channel('cam_live', session_id)
    spawn = lambda: live_analysis_task.delay(str(session.id))  # noqa: E731
    if not body.get('enabled', True):
        # Arrêt EXPLICITE : la tâche sort immédiatement (au lieu d'attendre le délai
        # d'inactivité) et enchaîne le tracking global si elle a produit.
        return JsonResponse({'success': True, **post_cursor(channel, None, spawn)})
    try:
        t = max(0.0, float(body.get('t', 0.0)))
        lookahead = float(body.get('lookahead', 15.0))
    except (TypeError, ValueError):
        return JsonResponse({'success': False, 'error': 't invalide'}, status=400)
    return JsonResponse({'success': True,
                         **post_cursor(channel, {'t': t, 'lookahead': lookahead}, spawn)})


@login_required
@require_http_methods(["POST"])
def recompute_windows(request, session_id):
    """
    Pass A — recompute session.intersection_windows from the current profile
    + GPS track. No GPU, runs synchronously (~ms). Triggered manually from
    the right panel; also called automatically by save_profile.
    """
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    if not session.profile:
        return JsonResponse({'success': False, 'error': 'Aucun profil assigné'}, status=400)

    from .utils.window_recompute import recompute_intersection_windows
    try:
        windows = recompute_intersection_windows(session, session.profile)
    except Exception as exc:
        logger.error(f"recompute_windows failed for session {session_id}: {exc}", exc_info=True)
        return JsonResponse({'success': False, 'error': str(exc)}, status=500)

    return JsonResponse({
        'success': True,
        'count': len(windows),
        'intersection_windows': windows,
    })


@login_required
@require_http_methods(["POST"])
def start_sam3_only(request, session_id):
    """
    Pass C — re-run SAM3 markings on the profile's SAM3 cameras, in-window only,
    without re-running YOLO. Reuses existing extracted MP4 + current
    session.intersection_windows. Patches DetectionFrame.detections in
    place: drops old SAM3/road_mask entries, appends fresh ones.
    """
    from .tasks import analyze_sam3_only_task

    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    user_id = request.user.id

    if not session.profile:
        return JsonResponse({'success': False, 'error': 'Aucun profil assigné'}, status=400)
    if not session.profile.sam3_markings_enabled:
        return JsonResponse({'success': False, 'error': 'SAM3 désactivé sur ce profil'}, status=400)
    if session.status == AnalysisSession.Status.PROCESSING:
        return JsonResponse({'success': False, 'error': 'Une analyse est déjà en cours'}, status=400)
    if not session.cameras.filter(position__in=sam3_positions(session.profile)).exists():
        return JsonResponse({'success': False,
                             'error': "Aucune des caméras SAM3 du profil n'existe sur cette session"},
                            status=400)

    cache.delete(f"stop_cam_analyzer_{user_id}")
    task = analyze_sam3_only_task.delay(str(session.id))
    cache.set(f"cam_analyzer_task_{session_id}", task.id, timeout=86400)
    _console(user_id, f"SAM3 seul — lancement pour la session : {session.name}")

    return JsonResponse({'success': True, 'task_id': task.id})


@login_required
@require_http_methods(["GET"])
def session_buildings(request, session_id):
    """Emprises des bâtiments BD TOPO autour d'un point (⚑ map_buildings — AFFICHAGE seul).

    Le centre est calé sur une grille de 0,001° (~100 m) pour que les requêtes voisines
    partagent le cache (24 h) : le WFS IGN est lent, et la vue de dessus redemande une zone à
    chaque déplacement de 120 m. Rend {success, buildings: [{rings: [[[lat, lon], …]], h}]}."""
    from django.core.cache import cache
    get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    try:
        lat, lon = float(request.GET['lat']), float(request.GET['lon'])
        radius = min(max(float(request.GET.get('radius', 250)), 50.0), 400.0)
    except (KeyError, ValueError):
        return JsonResponse({'success': False, 'error': 'lat et lon requis'}, status=400)
    lat, lon = round(lat, 3), round(lon, 3)
    key = f"cam_analyzer_buildings:{lat:.3f}:{lon:.3f}:{int(radius)}"
    data = cache.get(key)
    if data is None:
        from wama_data.functions.geo.ign_vector import fetch_buildings
        try:
            found = fetch_buildings(lat, lon, radius)
        except Exception as e:
            return JsonResponse({'success': False, 'error': f"WFS IGN : {e}"}, status=502)
        data = [{'rings': [[[pt[1], pt[0]] for pt in ring] for ring in b['rings']], 'h': b.get('hauteur')}
                for b in found]
        cache.set(key, data, 86400)
    return JsonResponse({'success': True, 'buildings': data})


@login_required
@require_http_methods(["GET"])
def session_road_zones(request, session_id):
    """Emprise de CHAUSSÉE autour d'un point (⚑ map_road_zones — AFFICHAGE) : axes BD TOPO élargis
    de leur largeur puis unis (`wama_data.functions.geo.road_zones`). Même grille et même cache que
    `session_buildings`. Rend {success, zones: [{rings: [[[lat, lon], …], …], area_m2}]}."""
    from django.core.cache import cache
    get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    try:
        lat, lon = float(request.GET['lat']), float(request.GET['lon'])
        radius = min(max(float(request.GET.get('radius', 250)), 50.0), 400.0)
    except (KeyError, ValueError):
        return JsonResponse({'success': False, 'error': 'lat et lon requis'}, status=400)
    lat, lon = round(lat, 3), round(lon, 3)
    key = f"cam_analyzer_road_zones:{lat:.3f}:{lon:.3f}:{int(radius)}"
    data = cache.get(key)
    if data is None:
        from wama_data.functions.geo.ign_vector import road_map_frame
        from wama_data.functions.geo.road_zones import road_zones
        try:
            zones = road_zones(road_map_frame(lat, lon, radius))
        except Exception as e:
            return JsonResponse({'success': False, 'error': f"WFS IGN : {e}"}, status=502)
        data = [{'rings': [[list(pt) for pt in ring] for ring in z['rings']], 'area_m2': z['area_m2']}
                for z in zones.df.to_dict('records')]
        cache.set(key, data, 86400)
    return JsonResponse({'success': True, 'zones': data})


@login_required
@require_http_methods(["GET"])
def get_session_status(request, session_id):
    """Get session status and progress."""
    from django.core.cache import cache

    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    # Detect lost tasks: PENDING for > 300s without extraction activity = task dropped
    if session.status == AnalysisSession.Status.PENDING and session.updated_at:
        elapsed = (timezone.now() - session.updated_at).total_seconds()
        # Also check RTMaps extraction cache — if active, the task is running
        extract_active = bool(cache.get(f"cam_analyzer_extract_{session_id}"))
        if elapsed > 300 and not extract_active:
            session.status = AnalysisSession.Status.FAILED
            session.error_message = (
                "La tâche n'a pas été prise en charge par le worker. "
                "Vérifiez que le worker GPU Celery est démarré et relancez l'analyse."
            )
            session.save()

    # Get real-time progress from cache if processing/pending
    progress = session.progress
    status_message = None
    if session.status in (AnalysisSession.Status.PROCESSING, AnalysisSession.Status.PENDING):
        cached_progress = cache.get(f"cam_analyzer_progress_{session_id}")
        if cached_progress is not None:
            progress = cached_progress
        status_message = cache.get(f"cam_analyzer_status_{session_id}")

    return JsonResponse({
        'id': str(session.id),
        'status': session.status,
        'progress': progress,
        'status_message': status_message,
        'error_message': session.error_message,
        'results_summary': session.results_summary,
        'intersection_windows': session.intersection_windows,
    })


@login_required
@require_http_methods(["GET"])
def get_detections(request, session_id, camera_id):
    """Get detection frames for a camera (for canvas overlay)."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    camera = get_object_or_404(CameraView, pk=camera_id, session=session)

    start_frame = int(request.GET.get('start', 0))
    end_frame = int(request.GET.get('end', 100000))

    # Les détections sont servies TELLES QUE STOCKÉES (texte jsonb), sans les décoder puis les
    # réencoder en Python : à l'ouverture d'une session, l'interface demande toutes les images de
    # chaque caméra (257 Mo pour l'avant de 4da52df3 — 18,8 s, puis 3,6 s ainsi). Réponse
    # identique à l'octet près, mesurée sur les quatre caméras (2026-10-14) : Postgres rend le
    # jsonb avec les mêmes séparateurs que json.dumps, et dans l'ordre de clés que Python
    # recevait déjà.
    head = json.dumps({
        'camera_id': camera_id,
        'position': camera.position,
        'fps': camera.fps,
        'width': camera.width,
        'height': camera.height,
        'frames': [],
    }, cls=DjangoJSONEncoder)
    rows = (DetectionFrame.objects
            .filter(camera=camera, frame_number__gte=start_frame, frame_number__lt=end_frame)
            .order_by('frame_number')
            .annotate(raw=Cast('detections', TextField()))
            .values_list('frame_number', 'timestamp', 'raw'))
    frames = ', '.join('{"frame_number": %d, "timestamp": %s, "detections": %s}'
                       % (number, json.dumps(ts), raw if raw is not None else 'null')
                       for number, ts, raw in rows.iterator(chunk_size=5000))
    # `head` finit par `[]}` : on insère les images entre les crochets
    return HttpResponse(head[:-2] + frames + ']}', content_type='application/json')


# =============================================================================
# Profiles
# =============================================================================

@login_required
@require_http_methods(["GET"])
def list_profiles(request):
    """List analysis profiles."""
    profiles = AnalysisProfile.objects.filter(user=request.user)

    data = [{
        'id': p.id,
        'name': p.name,
        'report_type': p.report_type,
        'intersections': p.intersections,
        'road_model_path': p.road_model_path,
        'sam3_markings_enabled': p.sam3_markings_enabled,
        'sam3_markings_prompts': p.sam3_markings_prompts,
        'sam3_as_road_fallback': p.sam3_as_road_fallback,
        'sam3_fps': p.sam3_fps,
        'sam3_crossing_fps': p.sam3_crossing_fps,
        'sam3_positions': sam3_positions(p),
        'restrict_to_intersection_windows': p.restrict_to_intersection_windows,
        # servi depuis le 2026-12-19 : la modale le relit, et sans lui l'enregistrer le remettait à OFF
        'yolopv2_all_views': p.yolopv2_all_views,
        'analyzed_positions': p.analyzed_positions or ['front', 'rear'],
        **_anonymize_fields(p),
        'model_path': p.model_path,
        'task_type': p.task_type,
        'target_classes': p.target_classes,
        'confidence': p.confidence,
        'iou_threshold': p.iou_threshold,
        'tracker': p.tracker,
    } for p in profiles]

    return JsonResponse({'profiles': data})


@login_required
@require_http_methods(["POST"])
def save_profile(request):
    """Create or update an analysis profile."""
    try:
        data = json.loads(request.body) if request.content_type == 'application/json' else request.POST

        profile_id = data.get('id')
        name = data.get('name', '').strip()
        report_type = data.get('report_type', 'proximity_overtaking')
        intersections = data.get('intersections', [])
        road_model_path = data.get('road_model_path', '').strip()
        sam3_markings_enabled = bool(data.get('sam3_markings_enabled', False))
        sam3_markings_prompts = data.get('sam3_markings_prompts', [])
        sam3_as_road_fallback = bool(data.get('sam3_as_road_fallback', False))
        # Master switch: if SAM3 markings is off, force the fallback off too —
        # otherwise its checkbox stays hidden but its value persists, silently
        # triggering SAM3 loading on the next analysis.
        if not sam3_markings_enabled:
            sam3_as_road_fallback = False
        restrict_to_intersection_windows = bool(data.get('restrict_to_intersection_windows', True))
        yolopv2_all_views = bool(data.get('yolopv2_all_views', False))
        # Validate analyzed_positions against allowed positions; fall back to
        # front+rear if the payload is missing or empty.
        valid_positions = ['front', 'rear', 'left', 'right']
        analyzed_positions = data.get('analyzed_positions') or []
        if isinstance(analyzed_positions, str):
            analyzed_positions = json.loads(analyzed_positions)
        analyzed_positions = [p for p in analyzed_positions if p in valid_positions]
        if not analyzed_positions:
            analyzed_positions = ['front', 'rear']
        # Réglages posés SEULEMENT quand le formulaire les envoie (anonymisation pour l'affichage
        # 2026-10-12, caméras SAM3 2026-12-19) — un client qui ne les connaît pas ne les remet pas
        # à leur défaut.
        optional_settings = {}
        if 'anonymize_classes' in data:
            classes = data.get('anonymize_classes') or []
            if isinstance(classes, str):
                classes = json.loads(classes)
            classes = [str(c).strip() for c in classes if str(c).strip()]
            optional_settings['anonymize_classes'] = classes or ['face', 'plate']
        if 'anonymize_quality' in data:
            try:
                optional_settings['anonymize_quality'] = max(0, min(100, int(float(
                    data.get('anonymize_quality')))))
            except (TypeError, ValueError):
                pass
        if 'anonymize_min_confidence' in data:
            try:
                optional_settings['anonymize_min_confidence'] = round(max(0.0, min(1.0, float(
                    data.get('anonymize_min_confidence')))), 3)
            except (TypeError, ValueError):
                pass
        if 'anonymize_class_min_confidence' in data:
            from .utils.display_anonymization import clean_class_floors
            try:
                optional_settings['anonymize_class_min_confidence'] = clean_class_floors(
                    data.get('anonymize_class_min_confidence'))
            except (TypeError, ValueError):
                pass
        # Caméras où SAM3 cherche les marquages (2026-12-19) : posées seulement quand le formulaire
        # les envoie, comme l'anonymisation ; vide ou invalide → l'avant seul.
        if 'sam3_positions' in data:
            chosen = data.get('sam3_positions') or []
            if isinstance(chosen, str):
                chosen = json.loads(chosen)
            optional_settings['sam3_positions'] = sam3_positions(AnalysisProfile(sam3_positions=chosen))
        model_path = data.get('model_path', '')
        task_type = data.get('task_type', 'detect')
        target_classes = data.get('target_classes', [])
        confidence = float(data.get('confidence', 0.25))
        iou_threshold = float(data.get('iou_threshold', 0.45))
        tracker = data.get('tracker', 'botsort')

        if not name:
            return JsonResponse({'success': False, 'error': 'Nom requis'}, status=400)
        if not model_path:
            return JsonResponse({'success': False, 'error': 'Modèle requis'}, status=400)

        valid_report_types = [r[0] for r in AnalysisProfile.REPORT_TYPE_CHOICES]
        if report_type not in valid_report_types:
            report_type = 'proximity_overtaking'

        if isinstance(target_classes, str):
            target_classes = json.loads(target_classes)
        if isinstance(intersections, str):
            intersections = json.loads(intersections)
        if isinstance(sam3_markings_prompts, str):
            sam3_markings_prompts = json.loads(sam3_markings_prompts)

        if profile_id:
            profile = get_object_or_404(AnalysisProfile, pk=profile_id, user=request.user)
            profile.name = name
            profile.report_type = report_type
            profile.intersections = intersections
            profile.road_model_path = road_model_path
            profile.sam3_markings_enabled = sam3_markings_enabled
            profile.sam3_markings_prompts = sam3_markings_prompts
            profile.sam3_as_road_fallback = sam3_as_road_fallback
            try:
                profile.sam3_fps = max(0.5, min(12.0, float(data.get('sam3_fps') or 2.0)))
            except (TypeError, ValueError):
                pass
            try:
                profile.sam3_crossing_fps = _crossing_fps(data)
            except (TypeError, ValueError):
                pass
            profile.restrict_to_intersection_windows = restrict_to_intersection_windows
            profile.yolopv2_all_views = yolopv2_all_views
            profile.analyzed_positions = analyzed_positions
            for field, value in optional_settings.items():
                setattr(profile, field, value)
            profile.model_path = model_path
            profile.task_type = task_type
            profile.target_classes = target_classes
            profile.confidence = confidence
            profile.iou_threshold = iou_threshold
            profile.tracker = tracker
            profile.save()
        else:
            profile = AnalysisProfile.objects.create(
                user=request.user,
                name=name,
                report_type=report_type,
                intersections=intersections,
                road_model_path=road_model_path,
                sam3_markings_enabled=sam3_markings_enabled,
                sam3_markings_prompts=sam3_markings_prompts,
                sam3_as_road_fallback=sam3_as_road_fallback,
                sam3_fps=max(0.5, min(12.0, float(data.get('sam3_fps') or 2.0))),
                sam3_crossing_fps=_crossing_fps(data),
                restrict_to_intersection_windows=restrict_to_intersection_windows,
                yolopv2_all_views=yolopv2_all_views,
                analyzed_positions=analyzed_positions,
                model_path=model_path,
                task_type=task_type,
                target_classes=target_classes,
                confidence=confidence,
                iou_threshold=iou_threshold,
                tracker=tracker,
                **optional_settings,
            )

        # Auto-recompute intersection_windows for sessions using this profile
        # — light-weight, no GPU. Keeps mini-map circles + YOLO/SAM3 gating
        # aligned with the just-edited radii / centres.
        recomputed_session_ids = []
        try:
            from .utils.window_recompute import recompute_intersection_windows
            from .utils.pass_tracking import recompute_stale
            for s in profile.sessions.filter(user=request.user):
                if s.gps_track:
                    recompute_intersection_windows(s, profile)
                    recomputed_session_ids.append(str(s.id))
                # Watched parameters changed → re-evaluate stale flags so the
                # UI pipeline panel reflects the impact of this save.
                try:
                    recompute_stale(s)
                except Exception:
                    pass
        except Exception as exc:
            logger.warning(f"recompute_intersection_windows failed for profile {profile.id}: {exc}")

        return JsonResponse({
            'success': True,
            'recomputed_sessions': recomputed_session_ids,
            'profile': {
                'id': profile.id,
                'name': profile.name,
                'report_type': profile.report_type,
                'intersections': profile.intersections,
                'road_model_path': profile.road_model_path,
                'sam3_markings_enabled': profile.sam3_markings_enabled,
                'sam3_markings_prompts': profile.sam3_markings_prompts,
                'sam3_as_road_fallback': profile.sam3_as_road_fallback,
                'sam3_fps': profile.sam3_fps,
                'sam3_crossing_fps': profile.sam3_crossing_fps,
                'sam3_positions': sam3_positions(profile),
                'restrict_to_intersection_windows': profile.restrict_to_intersection_windows,
                'yolopv2_all_views': profile.yolopv2_all_views,
                'analyzed_positions': profile.analyzed_positions or ['front', 'rear'],
                **_anonymize_fields(profile),
                'model_path': profile.model_path,
                'task_type': profile.task_type,
                'target_classes': profile.target_classes,
                'confidence': profile.confidence,
                'iou_threshold': profile.iou_threshold,
                'tracker': profile.tracker,
            }
        })

    except Exception as e:
        logger.error(f"Error saving profile: {e}", exc_info=True)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@require_http_methods(["POST"])
def save_anonymize_threshold(request, profile_id):
    """Les seuils du floutage SEULS, depuis le panneau du bouton « Anonymisé » (2026-10-26) —
    `save_profile` réécrit tout le profil, il lui faut le formulaire entier. Reçoit le seuil commun
    (`anonymize_min_confidence`) et/ou les seuils par classe (`anonymize_class_min_confidence`,
    2026-10-28) ; ils ne périment que le floutage (`pass_tracking`, réglages surveillés de
    `anonymize_blur`) des sessions du profil : la détection garde tout."""
    from .utils.display_anonymization import clean_class_floors
    profile = get_object_or_404(AnalysisProfile, pk=profile_id, user=request.user)
    fields = []
    try:
        data = json.loads(request.body or b'{}')
        if 'anonymize_min_confidence' in data:
            profile.anonymize_min_confidence = round(max(0.0, min(1.0, float(
                data['anonymize_min_confidence']))), 3)
            fields.append('anonymize_min_confidence')
        if 'anonymize_class_min_confidence' in data:
            profile.anonymize_class_min_confidence = clean_class_floors(data['anonymize_class_min_confidence'])
            fields.append('anonymize_class_min_confidence')
    except (TypeError, ValueError, AttributeError):
        return JsonResponse({'success': False, 'error': 'Seuil invalide'}, status=400)
    if not fields:
        return JsonResponse({'success': False, 'error': 'Seuil invalide'}, status=400)
    profile.save(update_fields=fields)
    from .utils.pass_tracking import recompute_stale
    for s in profile.sessions.filter(user=request.user):
        try:
            recompute_stale(s)
        except Exception:
            logger.debug('recompute_stale', exc_info=True)
    return JsonResponse({'success': True, **_anonymize_fields(profile)})


def _crossing_fps(data):
    """Cadence SAM3 sur les passages piétons en vue : 0 (la cadence générale) ou 0,5 à 12 images/s."""
    value = float(data.get('sam3_crossing_fps') or 0.0)
    return 0.0 if value <= 0 else max(0.5, min(12.0, value))


def _anonymize_fields(profile):
    from .utils.display_anonymization import profile_fields
    return profile_fields(profile)


@login_required
@require_http_methods(["POST"])
def download_road_model(request):
    """YOLOPv2 pour le profil : INSTALLÉ PAR LA ROUTE du model manager (2026-10-16, règle
    « librairies et modèles par la route ») — sa ligne de catalogue (`YOLOPV2_KEY`, fichier déclaré,
    origine la version GitHub officielle) passe par `request_install` : garde d'espace disque,
    journal, désinstallation. Le téléchargement écrit ici (`road_model_downloader`) est retiré.
    Rend le chemin RELATIF à poser sur le profil — le même qu'avant."""
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.model_installer import request_install
    from wama.model_manager.services.model_registry import (
        YOLOPV2_FILES, YOLOPV2_KEY, yolopv2_folder,
    )

    rel = os.path.relpath(yolopv2_folder() / YOLOPV2_FILES[0]['path'],
                          settings.BASE_DIR).replace('\\', '/')
    row = AIModel.objects.filter(model_key=YOLOPV2_KEY).first()
    if row is not None and row.is_downloaded:
        return JsonResponse({'success': True, 'path': rel, 'name': row.name,
                             'message': "YOLOPv2 est déjà installé."})
    res = request_install(YOLOPV2_KEY, user=request.user, via='cam_analyzer')
    if not res.get('ok'):
        blocked = res.get('blocked') or {}
        error = res.get('error') or blocked.get('message') or res.get('reason') or 'refus'
        return JsonResponse({'success': False, 'error': f"Installation refusée : {error}"},
                            status=507 if res.get('reason') == 'insufficient_storage' else 409)
    return JsonResponse({
        'success': True, 'path': rel, 'name': 'YOLOPv2', 'installing': True,
        'message': ("Installation de YOLOPv2 lancée par le model manager (156 Mo) — son "
                    "avancement s'y suit. Le chemin est posé sur le profil ; une analyse lancée "
                    "avant la fin de l'installation l'ATTEND, puis reprend d'elle-même."),
    })


@login_required
@require_http_methods(["POST", "DELETE"])
def delete_profile(request, profile_id):
    """Delete an analysis profile."""
    profile = get_object_or_404(AnalysisProfile, pk=profile_id, user=request.user)
    profile.delete()
    return JsonResponse({'success': True})


# =============================================================================
# Console
# =============================================================================

@login_required
@require_http_methods(["POST"])
def upload_rtmaps(request, session_id):
    """
    Upload a RTMaps .rec file (+ optional API CSV) and launch extraction.
    The extraction task will parse the .rec, crop the quadrature video into
    front/rear views, extract GPS data, and finally trigger the YOLO analysis.
    """
    from .tasks import extract_rtmaps_task

    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    user_id = request.user.id

    rec_file = request.FILES.get('rec_file')
    csv_file = request.FILES.get('csv_file')

    if not rec_file:
        return JsonResponse({'success': False, 'error': 'Fichier .rec manquant'}, status=400)

    if not session.profile:
        return JsonResponse({'success': False, 'error': "Aucun profil d'analyse sélectionné"}, status=400)

    # Block if YOLO analysis is already running
    if session.status in (AnalysisSession.Status.PROCESSING, AnalysisSession.Status.PENDING):
        return JsonResponse(
            {'success': False, 'error': "Une analyse est déjà en cours sur cette session. Annulez-la avant de lancer l'extraction RTMaps."},
            status=400,
        )

    # Save uploaded files (under input/rtmaps/ to keep all source data under input/)
    from wama.common.utils.media_paths import app_media_dir
    rtmaps_dir = os.path.join(settings.MEDIA_ROOT,
                              app_media_dir('cam_analyzer', user_id, 'input'), 'rtmaps')
    os.makedirs(rtmaps_dir, exist_ok=True)

    rec_filename = get_unique_filename(rtmaps_dir, rec_file.name)
    rec_path = os.path.join(rtmaps_dir, rec_filename)
    with open(rec_path, 'wb') as f:
        for chunk in rec_file.chunks():
            f.write(chunk)

    csv_path = None
    if csv_file:
        csv_filename = get_unique_filename(rtmaps_dir, csv_file.name)
        csv_path = os.path.join(rtmaps_dir, csv_filename)
        with open(csv_path, 'wb') as f:
            for chunk in csv_file.chunks():
                f.write(chunk)

    # Reset session state
    session.status = AnalysisSession.Status.PENDING
    session.progress = 0.0
    session.error_message = ''
    session.results_summary = {}
    session.save(update_fields=['status', 'progress', 'error_message', 'results_summary'])

    task = extract_rtmaps_task.delay(str(session_id), rec_path, csv_path)
    _console(user_id, f"Extraction RTMaps lancée : {rec_file.name}")

    return JsonResponse({'success': True, 'task_id': task.id})


@login_required
@require_http_methods(["POST"])
def upload_quadrature_avi(request, session_id):
    """
    Import a pre-exported RTMaps quadrature AVI (800×500) + optional GPS CSV.
    Launches extract_rtmaps_task in AVI mode (skips binary .rec extraction).
    """
    from .tasks import extract_rtmaps_task

    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    user_id = request.user.id

    avi_file = request.FILES.get('avi_file')
    gps_csv_file = request.FILES.get('gps_csv_file')

    if not avi_file:
        return JsonResponse({'success': False, 'error': 'Fichier AVI manquant'}, status=400)

    if not session.profile:
        return JsonResponse({'success': False, 'error': "Aucun profil d'analyse sélectionné"}, status=400)

    if session.status in (AnalysisSession.Status.PROCESSING, AnalysisSession.Status.PENDING):
        return JsonResponse(
            {'success': False, 'error': "Une analyse est déjà en cours. Annulez-la d'abord."},
            status=400,
        )

    from wama.common.utils.media_paths import app_media_dir
    rtmaps_dir = os.path.join(settings.MEDIA_ROOT,
                              app_media_dir('cam_analyzer', user_id, 'input'), 'rtmaps')
    os.makedirs(rtmaps_dir, exist_ok=True)

    avi_filename = get_unique_filename(rtmaps_dir, avi_file.name)
    avi_path = os.path.join(rtmaps_dir, avi_filename)
    with open(avi_path, 'wb') as f:
        for chunk in avi_file.chunks():
            f.write(chunk)

    gps_csv_path = None
    if gps_csv_file:
        csv_filename = get_unique_filename(rtmaps_dir, gps_csv_file.name)
        gps_csv_path = os.path.join(rtmaps_dir, csv_filename)
        with open(gps_csv_path, 'wb') as f:
            for chunk in gps_csv_file.chunks():
                f.write(chunk)

    session.status = AnalysisSession.Status.PENDING
    session.progress = 0.0
    session.error_message = ''
    session.results_summary = {}
    session.save(update_fields=['status', 'progress', 'error_message', 'results_summary'])

    task = extract_rtmaps_task.delay(
        str(session_id),
        rec_path=None,
        csv_path=gps_csv_path,
        quad_avi_path=avi_path,
    )
    _console(user_id, f"Import quadrature AVI lancé : {avi_file.name}")

    return JsonResponse({'success': True, 'task_id': task.id})


@login_required
@require_http_methods(["GET"])
def rtmaps_status(request, session_id):
    """Return extraction progress for a RTMaps session."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    cached = cache.get(f"cam_analyzer_extract_{session_id}") or {}
    return JsonResponse({
        'session_status': session.status,
        'progress': cached.get('progress', 0),
        'status_message': cached.get('status', ''),
    })


@login_required
@require_http_methods(["GET"])
def console_content(request):
    """Get console output for the current user."""
    console_lines = get_console_lines(request.user.id, limit=100)
    return JsonResponse({'output': console_lines})


# =============================================================================
# Export & Analytics (Phase 3)
# =============================================================================

@login_required
@require_http_methods(["GET"])
def export_detections_csv(request, session_id):
    """
    Export all detections as CSV — extended with Phase 2 (lane attribution)
    and Phase 4 (distance/speed/TTC) fields. Filters at read time using the
    profile's target_classes + confidence so the CSV reflects the user's
    current settings without requiring re-inference.
    """
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    profile = session.profile
    target_set = None
    min_conf = 0.0
    if profile:
        # COCO names → user's target classes (typically int ids on the profile)
        if profile.target_classes:
            tc = profile.target_classes
            if tc and isinstance(tc[0], int):
                target_set = set(tc)
            else:
                target_set = {str(c).lower() for c in tc}
        min_conf = float(profile.confidence or 0)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        'camera', 'frame', 'timestamp', 'type',
        'class_name', 'class_id', 'confidence', 'track_id',
        'bbox_x1', 'bbox_y1', 'bbox_x2', 'bbox_y2',
        'proximity', 'lane_id', 'in_shuttle_lane',
        'distance_m', 'relative_speed_kmh', 'ttc_s',
    ])

    for camera in session.cameras.all():
        for df in DetectionFrame.objects.filter(camera=camera).order_by('frame_number'):
            for det in df.detections or []:
                # Filtrage cohérent storage 0.10 → user threshold
                conf = det.get('confidence')
                if conf is not None and conf < min_conf:
                    continue
                if target_set is not None and det.get('type') not in ('road_mask', 'sam3_marking'):
                    cid = det.get('class_id')
                    cname = (det.get('class_name') or '').lower()
                    if not (cid in target_set or cname in target_set):
                        continue
                bbox = det.get('bbox', ['', '', '', ''])
                if len(bbox) < 4:
                    bbox = ['', '', '', '']
                writer.writerow([
                    camera.position, df.frame_number, df.timestamp,
                    det.get('type', 'object'),
                    det.get('class_name', ''), det.get('class_id', ''),
                    det.get('confidence', ''), det.get('track_id', ''),
                    *bbox,
                    det.get('proximity', ''),
                    det.get('lane_id', ''), det.get('in_shuttle_lane', ''),
                    det.get('distance_m', ''),
                    det.get('relative_speed_kmh', ''),
                    det.get('ttc_s', ''),
                ])

    return FileResponse(
        io.BytesIO(buffer.getvalue().encode('utf-8')),
        as_attachment=True,
        filename=f"{session.name or 'session'}_detections.csv",
        content_type='text/csv; charset=utf-8',
    )


@login_required
@require_http_methods(["GET"])
def export_session_json(request, session_id):
    """Export full session data as JSON."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    cameras_data = []
    for c in session.cameras.all():
        cameras_data.append({
            'position': c.position,
            'label': c.label,
            'duration': c.duration,
            'fps': c.fps,
            'width': c.width,
            'height': c.height,
        })

    profile_data = None
    if session.profile:
        p = session.profile
        profile_data = {
            'name': p.name,
            'model_path': p.model_path,
            'task_type': p.task_type,
            'target_classes': p.target_classes,
            'confidence': p.confidence,
            'iou_threshold': p.iou_threshold,
            'tracker': p.tracker,
        }

    segments_data = []
    for seg in TemporalSegment.objects.filter(session=session):
        segments_data.append({
            'type': seg.segment_type,
            'type_display': seg.get_segment_type_display(),
            'camera': seg.camera.position if seg.camera else None,
            'start_time': seg.start_time,
            'end_time': seg.end_time,
            'duration': round(seg.end_time - seg.start_time, 2),
            'metadata': seg.metadata,
        })

    # Phase 3 — lane events (already persisted by the YOLO pass)
    from .models import LaneEvent, ConflictEvent
    lane_events_data = [
        {
            'camera': le.camera.position,
            'track_id': le.track_id,
            'class_name': le.class_name,
            'lane_id': le.lane_id,
            'in_shuttle_lane': le.in_shuttle_lane,
            't_enter': le.t_enter,
            't_exit': le.t_exit,
            'intersection_window_idx': le.intersection_window_idx,
        }
        for le in LaneEvent.objects.filter(camera__session=session).select_related('camera')
    ]

    # Phase 5 — conflict events
    conflicts_data = [
        {
            'camera': c.camera.position,
            'track_id': c.track_id,
            'class_name': c.class_name,
            'intersection_window_idx': c.intersection_window_idx,
            'conflict_type': c.conflict_type,
            'navette_passed_first': c.navette_passed_first,
            'delta_t_s': c.delta_t_s,
            'min_distance_m': c.min_distance_m,
            'min_ttc_s': c.min_ttc_s,
            't_start': c.t_start,
            't_end': c.t_end,
            'severity': c.severity,
        }
        for c in ConflictEvent.objects.filter(session=session).select_related('camera')
    ]

    data = {
        'session': {
            'id': str(session.id),
            'name': session.name,
            'status': session.status,
            'created_at': session.created_at.isoformat(),
            'completed_at': session.completed_at.isoformat() if session.completed_at else None,
        },
        'profile': profile_data,
        'cameras': cameras_data,
        'results_summary': session.results_summary,
        'intersection_windows': session.intersection_windows or [],
        'segments': segments_data,
        'lane_events': lane_events_data,
        'conflict_events': conflicts_data,
    }

    content = json.dumps(data, indent=2, ensure_ascii=False).encode('utf-8')
    return FileResponse(
        io.BytesIO(content),
        as_attachment=True,
        filename=f"{session.name or 'session'}_report.json",
        content_type='application/json; charset=utf-8',
    )


@login_required
@require_http_methods(["GET"])
def export_conflicts_csv(request, session_id):
    """
    Phase 6 — export ConflictEvent rows as CSV. One row per (track_id ×
    intersection_window) conflict, with severity, delta_t and min values.
    Sortable by severity then t_start so the user reads critical events first.
    """
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    from .models import ConflictEvent
    severity_order = {'critical': 0, 'warn': 1, 'info': 2}

    rows = list(
        ConflictEvent.objects.filter(session=session).select_related('camera')
    )
    rows.sort(key=lambda r: (severity_order.get(r.severity, 3), r.t_start))

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        'severity', 'camera', 'track_id', 'class_name',
        'intersection_window_idx', 'intersection_name',
        'conflict_type', 'navette_passed_first', 'delta_t_s',
        'min_distance_m', 'min_ttc_s', 't_start', 't_end',
    ])
    windows = session.intersection_windows or []
    for c in rows:
        wname = ''
        if 0 <= c.intersection_window_idx < len(windows):
            wname = windows[c.intersection_window_idx].get('name', '')
        writer.writerow([
            c.severity, c.camera.position, c.track_id, c.class_name,
            c.intersection_window_idx, wname,
            c.conflict_type,
            '' if c.navette_passed_first is None else int(c.navette_passed_first),
            c.delta_t_s if c.delta_t_s is not None else '',
            c.min_distance_m if c.min_distance_m is not None else '',
            c.min_ttc_s if c.min_ttc_s is not None else '',
            c.t_start, c.t_end,
        ])

    return FileResponse(
        io.BytesIO(buffer.getvalue().encode('utf-8')),
        as_attachment=True,
        filename=f"{session.name or 'session'}_conflicts.csv",
        content_type='text/csv; charset=utf-8',
    )


def _vehicle_table_csv(session, kind, suffix):
    """CSV d'un des tableaux par véhicule (`utils/vehicle_tables.py`) — 404 tant que la passe n'a pas joué."""
    from .utils.vehicle_tables import csv_text, read_tables
    tables = read_tables(session)
    if tables is None:
        raise Http404("Tableaux par véhicule absents : lancer la passe « Tableaux par véhicule ».")
    return FileResponse(
        io.BytesIO(csv_text(tables, kind).encode('utf-8')),
        as_attachment=True,
        filename=f"{session.name or 'session'}_{suffix}.csv",
        content_type='text/csv; charset=utf-8',
    )


@login_required
@require_http_methods(["GET"])
def export_insertions_csv(request, session_id):
    """Une ligne par véhicule susceptible de s'insérer aux intersections (2026-10-29)."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    return _vehicle_table_csv(session, 'insertions', 'insertions')


@login_required
@require_http_methods(["GET"])
def export_overtakes_csv(request, session_id):
    """Une ligne par dépassement (2026-10-29)."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    return _vehicle_table_csv(session, 'overtakes', 'depassements')


@login_required
@require_http_methods(["GET"])
def get_vehicle_tables(request, session_id):
    """Les deux tableaux par véhicule, pour le rapport (`{available: false}` tant que la passe n'a pas joué)."""
    from .utils.vehicle_tables import read_tables
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)
    tables = read_tables(session)
    if tables is None:
        return JsonResponse({'available': False})
    return JsonResponse({'available': True, **tables})


@login_required
@require_http_methods(["GET"])
def export_segments_csv(request, session_id):
    """Export temporal segments as CSV."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(['type', 'type_display', 'camera', 'start_time', 'end_time', 'duration', 'metadata'])

    for seg in TemporalSegment.objects.filter(session=session):
        writer.writerow([
            seg.segment_type,
            seg.get_segment_type_display(),
            seg.camera.position if seg.camera else '',
            seg.start_time,
            seg.end_time,
            round(seg.end_time - seg.start_time, 2),
            json.dumps(seg.metadata, ensure_ascii=False),
        ])

    return FileResponse(
        io.BytesIO(buffer.getvalue().encode('utf-8')),
        as_attachment=True,
        filename=f"{session.name or 'session'}_segments.csv",
        content_type='text/csv; charset=utf-8',
    )


@login_required
@require_http_methods(["GET"])
def get_segments(request, session_id):
    """Get temporal segments for a session."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    segments = []
    for seg in TemporalSegment.objects.filter(session=session).select_related('camera'):
        segments.append({
            'id': seg.id,
            'type': seg.segment_type,
            'type_display': seg.get_segment_type_display(),
            'camera_position': seg.camera.position if seg.camera else None,
            'start_time': seg.start_time,
            'end_time': seg.end_time,
            'duration': round(seg.end_time - seg.start_time, 2),
            'metadata': seg.metadata,
        })

    return JsonResponse({'segments': segments})


def _max_proximity_by_bin(camera, bin_size):
    """(indice de case, proximité maximale) des images d'une caméra — `trunc` comme le `int()` de
    Python ; une proximité absente ou non numérique compte pour 0."""
    sql = f"""
        SELECT trunc(f.timestamp / %s),
               MAX(CASE WHEN jsonb_typeof(d->'proximity') = 'number'
                        THEN (d->>'proximity')::float8 ELSE 0 END)
        FROM {DetectionFrame._meta.db_table} f
        CROSS JOIN LATERAL jsonb_array_elements(f.detections) d
        WHERE f.camera_id = %s
        GROUP BY 1"""
    with connection.cursor() as cursor:
        cursor.execute(sql, [bin_size, camera.id])
        return cursor.fetchall()


@login_required
@require_http_methods(["GET"])
def get_analytics_data(request, session_id):
    """Get pre-computed analytics data for Chart.js visualization."""
    session = get_object_or_404(AnalysisSession, id=session_id, user=request.user)

    # Build proximity timeline: 1-second bins per camera
    proximity_timeline = {'timestamps': [], 'series': {}}
    cameras = list(session.cameras.all())

    if cameras:
        # Find max duration across cameras
        max_duration = 0
        for cam in cameras:
            if cam.duration and cam.duration > max_duration:
                max_duration = cam.duration

        if max_duration > 0:
            bin_size = 1.0
            num_bins = int(max_duration / bin_size) + 1
            proximity_timeline['timestamps'] = [round(i * bin_size, 1) for i in range(num_bins)]

            for cam in cameras:
                series = [0.0] * num_bins
                # Maximum de proximité par seconde, calculé PAR LA BASE : la boucle Python lisait
                # chaque image avec toutes ses détections (23 s pour 4da52df3, 0,9 s ainsi, mêmes
                # 4 × 8 383 valeurs — 2026-10-14). Une détection sans proximité compte pour 0,
                # comme `d.get('proximity', 0)` ; l'arrondi reste celui de Python.
                for second, max_prox in _max_proximity_by_bin(cam, bin_size):
                    bin_idx = int(second)
                    if 0 <= bin_idx < num_bins and max_prox > series[bin_idx]:
                        series[bin_idx] = round(max_prox, 3)

                proximity_timeline['series'][cam.position] = series

    # Class distribution from results_summary
    class_distribution = session.results_summary.get('by_class', {})

    # Segments count
    segments_count = TemporalSegment.objects.filter(session=session).count()

    return JsonResponse({
        'proximity_timeline': proximity_timeline,
        'class_distribution': class_distribution,
        'segments_count': segments_count,
    })
