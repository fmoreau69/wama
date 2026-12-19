"""Passe « Contours des objets » (2026-12-18, demande de Fabien : « on garde le contour des véhicules »).

Une session détectée AVANT que l'extraction garde les contours (`tasks._extract_detections`, limite
n°3 de `CHAINE` : les masques du modèle de segmentation étaient calculés puis jetés) a des boîtes sans
contour. Relancer la détection les donnerait, mais EFFACE toutes les détections de chaque caméra
(`process_session_task`, `force_rerun`) — marquages SAM3, distances, suivi — et oblige à rejouer
toute la chaîne. Cette passe fait l'inverse : elle repasse le modèle du profil sur les seules images
déjà détectées et ACCROCHE à chaque détection rangée le contour de même classe et de même boîte
(`common/utils/detections.attach_polygons`). Rien n'est retiré, déplacé ni périmé ; la boîte reste.

⚠ Elle écrit dans les détections : à lancer quand aucun calcul ne tourne sur la session (un calcul
qui réécrit une image après l'avoir lue avant elle effacerait le contour de cette image — rien
d'autre). Chaque lot d'images est relu VERROUILLÉ au moment de l'écrire, pour ne jamais écraser ce
qu'un calcul y a mis entre-temps.
"""
import logging
import statistics

logger = logging.getLogger(__name__)

CONTOUR_PASS = 'object_contours'
#: recouvrement minimal entre la boîte rangée (lissée par le suivi BoTSORT) et la boîte refaite
MIN_IOU = 0.5
#: images écrites par lot (relues verrouillées)
WRITE_BATCH = 200


def _objects(detections):
    """Les détections d'OBJETS du détecteur dans une image : ni marquage, ni masque de route, ni
    position prédite par le suivi."""
    return [d for d in (detections or [])
            if 'class_id' in d and d.get('bbox') and not d.get('predicted') and 'type' not in d]


def _found(result):
    """[(boîte, classe, polygones)] d'un résultat ultralytics de segmentation."""
    from wama.common.utils import detections as dets
    masks = getattr(getattr(result, 'masks', None), 'data', None)
    out = []
    for i, b in enumerate(result.boxes or []):
        box = b.xyxy[0].cpu().numpy().tolist()
        out.append((box, result.names.get(int(b.cls), str(int(b.cls))),
                    dets.result_mask_polygons(masks, i, box, result.orig_shape)))
    return out


def _write(pending):
    """Relit VERROUILLÉES les images d'un lot, y accroche les contours trouvés, les écrit. Rend les
    recouvrements des accroches et les octets de contour ajoutés (JSON, avant la compression de
    PostgreSQL)."""
    import json

    from django.db import transaction
    from wama.common.utils import detections as dets
    from ..models import DetectionFrame
    ious, added = [], 0
    with transaction.atomic():
        frames = list(DetectionFrame.objects.select_for_update()
                      .filter(id__in=list(pending)).only('id', 'detections'))
        for fr in frames:
            objs = [d for d in _objects(fr.detections) if not d.get('polygons')]
            ious += dets.attach_polygons(objs, pending[fr.id], min_iou=MIN_IOU,
                                         box_key='bbox', label_key='class_name')   # clés du stockage cam_analyzer
            added += sum(len(json.dumps(d['polygons'])) for d in objs if d.get('polygons'))
        DetectionFrame.objects.bulk_update(frames, ['detections'], batch_size=WRITE_BATCH)
    return ious, added


def contours_for_camera(camera, model, *, conf=0.10, iou=0.45, device='cuda', cancelled=None,
                        progress=None) -> dict:
    """Repasse `model` (segmentation) sur les images détectées de `camera` et accroche les contours.
    Rend le rapport : images relues, objets, contours accrochés, recouvrement médian, images
    illisibles, octets de contour ajoutés (taille en base, avant compression de PostgreSQL)."""
    import cv2

    from ..models import DetectionFrame
    cap = cv2.VideoCapture(camera.video_file.path)
    if not cap.isOpened():
        raise RuntimeError(f"vidéo illisible : {camera.video_file.path}")
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    imgsz = ((max(width, height) + 31) // 32) * 32
    qs = (DetectionFrame.objects.filter(camera=camera).order_by('frame_number')
          .only('id', 'frame_number', 'detections'))
    total = qs.count()
    report = {'frames': 0, 'objects': 0, 'attached': 0, 'unread': 0, 'contour_bytes': 0}
    ious, pending, position = [], {}, -1
    try:
        for n, fr in enumerate(qs.iterator(chunk_size=500)):
            if cancelled and n % 50 == 0 and cancelled():
                raise InterruptedError("Annulé par l'utilisateur")
            objs = [d for d in _objects(fr.detections) if not d.get('polygons')]
            if not objs:
                continue
            if fr.frame_number != position + 1:
                cap.set(cv2.CAP_PROP_POS_FRAMES, fr.frame_number)
            ok, img = cap.read()
            position = fr.frame_number
            if not ok:
                report['unread'] += 1
                continue
            result = model.predict(img, conf=conf, iou=iou, imgsz=imgsz, device=device,
                                   retina_masks=True, verbose=False)[0]
            report['frames'] += 1
            report['objects'] += len(objs)
            pending[fr.id] = _found(result)
            if len(pending) >= WRITE_BATCH or n == total - 1:
                got, added = _write(pending)
                ious += got
                report['contour_bytes'] += added
                pending = {}
                if progress:
                    progress(n / max(total, 1))
        if pending:
            got, added = _write(pending)
            ious += got
            report['contour_bytes'] += added
    finally:
        cap.release()
    report['attached'] = len(ious)
    report['median_iou'] = round(statistics.median(ious), 3) if ious else None
    return report
