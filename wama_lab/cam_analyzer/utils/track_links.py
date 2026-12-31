"""Raccords visuels des pistes d'une caméra (2026-12-31, demande de Fabien : « utiliser la signature visuelle »).

Le suivi du détecteur coupe un même véhicule en plusieurs numéros : quand la confiance d'une boîte faiblit (BoT-SORT
multiplie le recouvrement par la confiance : une boîte bien placée mais peu sûre est refusée, et l'objet change de
numéro), ou quand un autre véhicule le masque un instant. Cette passe retrouve les suites, sans toucher aux
détections : jointives (deux images au plus, boîtes qui se recouvrent), ou plus loin (3 s au plus, là où la piste
allait) si les deux vues SE RESSEMBLENT. Le tracking 360° les lit sous ⚑ visual_track_links : les pistes
raccordées n'en font qu'une. Exiger en plus l'accord du sol a été essayé : la moitié du gain sur les relais y passe.

La ressemblance = la couleur (histogramme Lab du centre de la boîte) et l'avant-dernière couche d'un classifieur
d'images du catalogue (`ENCODER_KEY`). Choix MESURÉ sur 82 raccords possibles jugés à l'œil, sans voir les notes (part
de couples bien ordonnés, 0,5 = hasard) : signature du DÉTECTEUR 0,62, couleur 0,87, classifieur 0,92, DINOv3 0,91.
L'option `with_reid` de BoT-SORT n'est pas employée : sur nos modèles elle ne lit pas le détecteur, elle ne rapproche
que des boîtes qui se recouvrent déjà, et ne refuse jamais. Détail : `CHAINE` levier 3, CHANGELOG 2026-12-31.
"""
import logging
import os

import numpy as np

logger = logging.getLogger(__name__)

LINK_PASS = 'visual_track_links'
#: le classifieur dont on lit l'avant-dernière couche — une ligne du catalogue, installée par la route
ENCODER_KEY = 'anonymizer:yolo:yolo11s-cls.pt'
#: côté des vignettes (px) et tranches de l'histogramme de chaque canal Lab
VIEW_PX, COLOUR_BINS = 128, 16
#: une boîte plus petite ne se signe pas (px)
MIN_BOX_PX = 6
#: Règle « même véhicule » d'une caméra : poids de la couleur, du classifieur, et constante. Apprise sur les 82 cas
#: jugés ; jugée en laissant de côté la caméra notée : 90 % des bons raccords gardés, 15 % des faux acceptés.
SAME_CAMERA_RULE = (14.734, 10.45, -21.265)
BATCH = 32


def links_path(session) -> str:
    from django.conf import settings
    from wama.common.utils.media_paths import app_media_dir
    return os.path.join(settings.MEDIA_ROOT, app_media_dir('cam_analyzer', session.user_id, 'output'),
                        'track_links', str(session.id), 'links.npz')


def links_digest(session):
    """L'empreinte des raccords SERVIS, lue dans leur fichier (même raison que `ground_relief.grid_digest`)."""
    with np.load(links_path(session)) as stored:
        return str(stored['digest'])


def links_in_service(session, features=None) -> bool:
    """⚑ visual_track_links est allumée ET la passe a rangé ses raccords."""
    from .features import effective
    on = (effective(session) if features is None else features).get('visual_track_links', False)
    return bool(on) and os.path.isfile(links_path(session))


def looks_alike(colour, deep, rule=SAME_CAMERA_RULE) -> bool:
    """Deux vues dont la couleur et la forme se ressemblent à ce point (cosinus) sont-elles le même véhicule ?"""
    return rule[0] * colour + rule[1] * deep + rule[2] >= 0


def colour_signature(view):
    """Histogramme Lab du CENTRE d'une vignette BGR (le bord est la rue et les voisins), en racines, normé."""
    import cv2
    lab = cv2.cvtColor(view, cv2.COLOR_BGR2LAB)[VIEW_PX // 4:VIEW_PX * 3 // 4, VIEW_PX * 3 // 16:VIEW_PX * 13 // 16]
    bins = np.concatenate([np.histogram(lab[..., k], COLOUR_BINS, (0, 256))[0] for k in range(3)])
    return _unit(np.sqrt(bins.astype(np.float32)))


def _unit(v):
    return v / np.maximum(1e-6, np.linalg.norm(v, axis=-1, keepdims=True))


def classifier_encoder(model, device='cpu'):
    """`f(vignettes BGR)` → l'avant-dernière couche de `model` (classifieur ultralytics), une ligne normée par vignette."""
    import torch
    net = model.model.to(device).eval()
    seen = {}
    net.model[-1].linear.register_forward_pre_hook(lambda _module, args: seen.__setitem__('features', args[0]))

    def encode(views):
        batch = torch.from_numpy(np.stack([v[..., ::-1] for v in views]).copy()).permute(0, 3, 1, 2).float() / 255
        with torch.inference_mode():
            net(batch.to(device))
        return _unit(seen['features'].flatten(1).float().cpu().numpy())
    return encode


def camera_pieces(frames, fps):
    """Les pistes d'une caméra, coupées là où leur numéro resert à un autre objet (`LocalTracks`).
    `frames` = [(image, détections)] dans l'ordre. Rend [{'track_id', 'family', 'views': [(image, boîte)]}]."""
    from collections import Counter
    from .local_tracks import REUSE_GAP_S, LocalTracks
    from .multicam_tracker import CLASS_DIMS, CLASS_FAMILY
    local, pieces = LocalTracks(REUSE_GAP_S * fps), {}
    for frame, detections in frames:
        for d in detections or ():
            if (d.get('track_id') is None or d.get('predicted') or not d.get('bbox')
                    or d.get('class_name') not in CLASS_DIMS):
                continue
            views, families = pieces.setdefault(local.key(d['track_id'], frame), ([], Counter()))
            views.append((frame, [float(v) for v in d['bbox']]))
            families[CLASS_FAMILY.get(d['class_name'])] += 1
    return [{'track_id': tid, 'family': families.most_common(1)[0][0], 'views': views}
            for (tid, _first), (views, families) in pieces.items()]


def _signed_ends(video_path, wanted, encode, cancelled=None, progress=None):
    """{(piste, bout): (couleur, classifieur)} — `wanted` : {image: [(piste, bout, boîte)]}. Une boîte trop petite ou
    une image illisible n'a pas de signature."""
    import cv2
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"vidéo illisible : {video_path}")
    signed, keys, views, at = {}, [], [], -1

    def flush():
        if views:
            for key, view, deep in zip(keys, views, encode(views)):
                signed[key] = (colour_signature(view), deep)
            keys.clear()
            views.clear()
    try:
        for n, frame in enumerate(sorted(wanted)):
            if n % 50 == 0:
                if cancelled and cancelled():
                    raise InterruptedError("Annulé par l'utilisateur")
                if progress:
                    progress(n / len(wanted))
            if 0 <= frame - at <= 60:
                for _ in range(frame - at - 1):
                    cap.grab()
            else:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
            ok, image = cap.read()
            at = frame
            if not ok:
                continue
            for piece, end, box in wanted[frame]:
                x0, y0, x1, y1 = max(0, int(box[0])), max(0, int(box[1])), int(round(box[2])), int(round(box[3]))
                view = image[y0:y1, x0:x1]
                if min(view.shape[:2]) < MIN_BOX_PX:
                    continue
                keys.append((piece, end))
                views.append(cv2.resize(view, (VIEW_PX, VIEW_PX)))
                if len(views) == BATCH:
                    flush()
        flush()
    finally:
        cap.release()
    return signed


def camera_links(pieces, fps, sign):
    """Les raccords d'une caméra : ([racine de chaque piste], rapport). `sign(voulu)` rend les signatures des bouts
    demandés (`_signed_ends`)."""
    from wama_data.functions.kinematics.track_association import one_to_one_stitches, piece_continuations
    found = piece_continuations([p['views'] for p in pieces], [p['family'] for p in pieces], fps)
    wanted = {}
    for piece, end in sorted({key for _gap, start, stop, adjacent in found if not adjacent
                              for key in ((stop, 1), (start, 0))}):
        frame, box = pieces[piece]['views'][-1 if end else 0]
        wanted.setdefault(frame, []).append((piece, end, box))
    signed = sign(wanted) if wanted else {}
    kept, unsigned = [], 0
    for gap, start, stop, adjacent in found:
        a, b = signed.get((stop, 1)), signed.get((start, 0))
        if not adjacent and (a is None or b is None):
            unsigned += 1
        elif adjacent or looks_alike(float(a[0] @ b[0]), float(a[1] @ b[1])):
            kept.append((gap, start, stop))
    spans = {i: (p['views'][0][0], p['views'][-1][0]) for i, p in enumerate(pieces)}
    links, _refused = one_to_one_stitches(kept, spans, overlap_tolerance_s=0)
    adjacent = {(start, stop) for _gap, start, stop, adj in found if adj}
    root = list(range(len(pieces)))
    for start, stop in sorted(links, key=lambda link: spans[link[0]]):
        root[start] = root[stop]
    return root, {'tracks': len(pieces), 'possible': len(found), 'unsigned': unsigned, 'links': len(links),
                  'adjacent': sum(link in adjacent for link in links)}


def link_session(session, encode, *, cancelled=None, progress=None):
    """Le corps de la passe : les raccords de chaque caméra, rangés dans UN fichier de la session. Rend le rapport."""
    import hashlib
    from ..models import DetectionFrame
    cameras = [c for c in session.cameras.all().order_by('position') if c.video_file]
    stored, report = {}, {'cameras': {}}
    for k, camera in enumerate(cameras):
        fps = camera.fps or 12.0
        pieces = camera_pieces(DetectionFrame.objects.filter(camera=camera).order_by('frame_number')
                               .values_list('frame_number', 'detections').iterator(chunk_size=500), fps)
        root, seen = camera_links(pieces, fps, lambda wanted: _signed_ends(
            camera.video_file.path, wanted, encode, cancelled,
            progress and (lambda share: progress((k + share) / len(cameras)))))
        report['cameras'][camera.position] = seen
        joined = {i for i, r in enumerate(root) if r != i} | {r for i, r in enumerate(root) if r != i}
        rows = [(p['track_id'], p['views'][0][0], p['views'][-1][0], root[i], *p['views'][0][1])
                for i, p in enumerate(pieces) if i in joined]
        stored[camera.position] = np.array(rows, dtype=np.float64).reshape(-1, 8)
    if not any(seen['tracks'] for seen in report['cameras'].values()):
        raise ValueError('aucune piste à raccorder : lancer la détection')
    report['digest'] = hashlib.md5(b''.join(p.encode() + v.tobytes() for p, v in sorted(stored.items()))).hexdigest()[:12]
    target = links_path(session)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    partial = f'{target}.{os.getpid()}.part.npz'       # un fichier à moitié écrit ne se lit jamais
    try:
        np.savez_compressed(partial, digest=np.array(report['digest']), **stored)
        os.replace(partial, target)
    finally:
        if os.path.exists(partial):
            os.remove(partial)
    return report


class TrackLinks:
    """Ce que le tracking 360° lit : la clé de chaîne d'une détection, commune aux pistes raccordées.

    Une piste ne se sert que RECONNUE dans les détections du calcul : son numéro, à sa première image, à la même
    boîte. Une détection refaite depuis la passe redonne les mêmes numéros à d'autres véhicules — ses raccords ne
    s'appliquent pas, et se comptent."""

    def __init__(self, rows_by_camera):
        self._rows, self._spans = rows_by_camera, {}
        self.expected, self.recognised = sum(len(rows) for rows in rows_by_camera.values()), 0

    def recognise(self, detections):
        """À appeler avant toute lecture ; `detections` = {caméra: {image: [détection]}}. Lues ici et non au fil du
        calcul : il écarte des boîtes (reflets, artefacts), et la première vue d'une piste peut en être une."""
        for position, rows in self._rows.items():
            for tid, first, last, root, *box in rows:
                seen = (detections.get(position) or {}).get(int(first)) or ()
                if any(d.get('track_id') == int(tid) and d.get('bbox') and not d.get('predicted')
                       and max(abs(a - b) for a, b in zip(d['bbox'], box)) < 1.0 for d in seen):
                    self._spans.setdefault((position, int(tid)), []).append((int(first), int(last), int(root)))
                    self.recognised += 1

    def key(self, position, track_id, frame):
        for first, last, root in self._spans.get((position, track_id), ()):
            if first <= frame <= last:
                return 'piece', position, root
        return track_id

    def report(self):
        return {'expected': self.expected, 'recognised': self.recognised}


def session_links(session, features):
    """Les raccords à servir à ce calcul, ou None (bascule éteinte, ou passe jamais jouée — dit au journal)."""
    if not features.get('visual_track_links', False):
        return None
    if not links_in_service(session, features):
        logger.warning("⚑ visual_track_links : aucun raccord rangé, passe « Raccords visuels des pistes » à lancer")
        return None
    with np.load(links_path(session)) as stored:
        return TrackLinks({p: stored[p] for p in stored.files if p != 'digest'})
