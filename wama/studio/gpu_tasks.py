"""Tâches GPU du studio — routées sur la file `gpu` (settings `CELERY_TASK_ROUTES`), PAS sur la
file `studio` : celle-ci est l'ORCHESTRATEUR (solo, un run la retient le temps d'un poll) ; y
faire tourner une inférence bloquerait tous les runs et échapperait au gouverneur VRAM.

`image_to_3d_task` = l'`impl` de la fonction `studio.image_to_3d` (§17ter trou 4).
"""
import logging
import os

from celery import shared_task

logger = logging.getLogger(__name__)


def _engine_of(job, task: str, model: str, owner, default: str = '', **refinements):
    """Le moteur PRÊT d'une tâche : le modèle que le nœud désigne, sinon (« auto ») le tirage commun parmi les
    installés de `task`, `default` à défaut. Absent, la ROUTE l'installe et la tâche revient d'elle-même (décision de
    Fabien, 2026-10-16) — la politique du squelette, hors squelette : une re-livraison Celery."""
    from wama.common.backends.manager import backend_for_key
    from wama.common.utils.auto_model import model_for_task
    from wama.common.utils.model_readiness import ensure_installed
    from wama.common.utils.task_skeleton import ServiceNotReady, redeliver_later
    model = model_for_task(task, model, user=owner, **refinements) or default
    if not model:
        raise ValueError(f"aucun modèle installé ne sait faire « {task} »")
    try:
        ensure_installed(model, user=owner, redelivered=bool(job.request.retries))
    except ServiceNotReady as wait:
        logger.info('[studio] %s : %s', task, wait)
        redeliver_later(job, wait)
    cls = backend_for_key(model)
    if cls is None:
        raise ValueError(f"aucun moteur ne pilote le modèle {model!r} (backend introuvable)")
    manques = cls.missing_packages()
    if manques:
        raise RuntimeError(f"{cls.__name__} indisponible — manque : {', '.join(manques)}")
    return cls()


def _new_output(user_id: int, name: str) -> tuple:
    """`(chemin absolu, chemin relatif)` d'une sortie du Studio qui n'écrase rien."""
    from django.conf import settings

    from wama.common.utils.media_paths import app_media_dir
    name = os.path.basename(name.replace('\\', '/'))          # un nom demandé au nœud, jamais un dossier
    folder, (stem, extension) = app_media_dir('studio', user_id, 'output'), os.path.splitext(name)
    rel, k = f'{folder}/{name}', 2
    while os.path.exists(os.path.join(settings.MEDIA_ROOT, rel)):
        rel, k = f'{folder}/{stem} ({k}){extension}', k + 1
    out = os.path.join(settings.MEDIA_ROOT, rel)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    return out, rel


def _source_file(image) -> str:
    """L'image que la tâche ouvre — confinée à ce qu'une donnée peut désigner ; protégée, elle borne les modèles de
    cette tâche (`services/protection_context`)."""
    from wama.common.services.protection import level_of_path
    from wama.common.services.protection_context import note
    from wama.common.utils.media_paths import resolve_media_file
    note(level=level_of_path(image), path=str(image))
    return str(resolve_media_file(image)[0])


def _owner_of(user_id: int):
    from django.contrib.auth import get_user_model
    return get_user_model().objects.filter(pk=user_id).first()


#: La tâche des modèles qui DÉCOUPENT, tirés parmi ceux qui lisent une description (`consumes`).
SEGMENT = 'segment'


@shared_task(bind=True)
def cut_out_task(self, image, user_id: int, subject: str = '', model: str = 'auto', asset_name: str = ''):
    """L'`impl` de `studio.cut_out` : l'objet que `subject` décrit, découpé dans l'image → PNG à fond transparent.

    Plusieurs objets répondent à la description : le PLUS GRAND est gardé (la voiture photographiée, pas celles du
    fond), et le journal dit combien il y en avait."""
    import cv2

    from wama.common.utils.app_metadata import process_prompt_for
    from wama.common.utils.detections import cut_out

    subject = (subject or '').strip()
    if not subject:
        raise ValueError("dites quel objet découper (« la voiture blanche »)")
    src = _source_file(image)
    owner = _owner_of(user_id)
    understood = process_prompt_for('studio', 'subject', subject, user=owner) or subject
    pixels = cv2.imread(src)
    if pixels is None:
        raise ValueError(f"image illisible : {os.path.basename(src)}")
    be = _engine_of(self, SEGMENT, model, owner, consumes=('prompt',))
    try:
        found = be.object_masks(pixels, understood)
    finally:
        be.unload()
    if not found:
        raise ValueError(f"« {subject} » (compris : « {understood} ») n'a pas été trouvé sur l'image")
    mask, score = max(found, key=lambda one: int((one[0] > 127).sum()))
    out, rel = _new_output(user_id, f"{(asset_name or '').strip() or os.path.splitext(os.path.basename(src))[0]}_cut.png")
    cv2.imwrite(out, cut_out(pixels, mask))
    logger.info('[studio] cut_out %s « %s » → %s (%d trouvé(s), le plus grand gardé, confiance %.2f)',
                image, understood, rel, len(found), score)
    return rel


@shared_task(bind=True)
def image_to_3d_task(self, image, user_id: int, resolution: int | None = None, foreground_ratio: float | None = None,
                     model: str = 'auto', asset_name: str = ''):
    """Image (chemin RELATIF à MEDIA_ROOT, fourni par le port `image`) → GLB chez l'utilisateur.

    Rend le chemin RELATIF du GLB — l'exécuteur du studio reconnaît un chemin média et le
    transmet au nœud « Sortie » comme un fichier (pas un texte).

    `model` : celui que le nœud désigne, sinon (« auto ») le tirage commun parmi les modèles
    installés de la tâche `image-to-3d` (2026-12-14, `ROUTE §10.6` 5.5), TripoSR à défaut.
    """
    from wama.common.backends.image_to_3d_backend import MODEL_KEY, TASK
    from wama.common.backends.manager import run_contract

    src = _source_file(image)
    be = _engine_of(self, TASK, model, _owner_of(user_id), default=MODEL_KEY)
    out, rel = _new_output(user_id, f"{(asset_name or '').strip() or os.path.splitext(os.path.basename(src))[0]}_3d.glb")
    try:
        be.load()
        run_contract(be, work_image=src, output_path=out, resolution=int(resolution) if resolution else None,
                     foreground_ratio=float(foreground_ratio) if foreground_ratio else None)
    finally:
        be.unload()
    logger.info('[studio] image_to_3d %s → %s', image, rel)
    return rel


@shared_task(bind=True)
def add_skeleton_task(self, object, user_id: int, seed: int = 0, model: str = 'auto', asset_name: str = ''):
    """L'`impl` de `studio.add_skeleton` : l'objet reçu (port `object`), articulé → GLB. Un autre format passe d'abord en
    GLB, par la mise en état commune."""
    import tempfile

    from wama.common.backends.manager import run_contract
    from wama.common.backends.skintokens_backend import TASK
    from wama.common.utils.object3d import prepare_object

    src = _source_file(object)
    stem, extension = os.path.splitext(os.path.basename(src))
    be = _engine_of(self, TASK, model, _owner_of(user_id))
    out, rel = _new_output(user_id, f"{(asset_name or '').strip() or stem}_rigged.glb")
    with tempfile.TemporaryDirectory() as folder:
        if extension.lower() != '.glb':
            prepare_object(src, os.path.join(folder, 'object.glb'))
            src = os.path.join(folder, 'object.glb')
        try:
            made = run_contract(be, work_object3d=src, output_path=out, seed=int(seed or 0))
        finally:
            be.unload()
    logger.info('[studio] add_skeleton %s → %s (%s os)', object, rel, (made or {}).get('bones'))
    return rel


@shared_task(bind=True)
def photos_to_place_task(self, user_id: int, photos=None, film=None, frames: int = 60, model: str = 'auto',
                         asset_name: str = ''):
    """L'`impl` de `studio.photos_to_place` : les photos reçues (port `photos`, plusieurs liens) et les images tirées du film
    (port `film`) → le lieu, en GLB. Tout se lit avant de charger le modèle : un film illisible ne coûte pas la carte."""
    import tempfile

    from wama.common.backends.manager import run_contract
    from wama.common.backends.mapanything_backend import TASK
    from wama.common.backends.place_reconstruction_base import PlaceReconstructionBackend

    sources = [_source_file(photo) for photo in ([photos] if isinstance(photos, str) else photos or [])]
    drawn = max(1, min(int(frames), PlaceReconstructionBackend.MOST_VIEWS - len(sources)))     # le film complète les photos
    with tempfile.TemporaryDirectory() as folder:
        views = [*sources, *(_spread_frames(_source_file(film), drawn, folder) if film else ())]
        if not views:
            raise ValueError("donnez des photos du lieu, ou un film tourné en s'y déplaçant")
        be = _engine_of(self, TASK, model, _owner_of(user_id))
        stem = os.path.splitext(os.path.basename(str(film or sources[0])))[0]
        out, rel = _new_output(user_id, f"{(asset_name or '').strip() or stem}_place.glb")
        try:
            made = run_contract(be, work_image=views[0], other_views=views[1:], output_path=out)
        finally:
            be.unload()
    logger.info('[studio] photos_to_place %d image(s) → %s (%s m)', len(views), rel,
                ' × '.join(str(side) for side in (made or {}).get('size') or ()))
    return rel


def _spread_frames(film: str, count: int, folder: str) -> list:
    """`count` images de `film`, réparties sur sa durée, écrites dans `folder` — leurs chemins, dans l'ordre du film. À
    intervalle RÉGULIER : prendre la plus nette de chaque intervalle dégrade le lieu (mesuré le 2026-12-30, 73 cm d'écart contre 24)."""
    import cv2

    from wama.common.utils.media_cut import read_frames
    capture = cv2.VideoCapture(film)
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    wanted = {int((rank + 0.5) * total / count) for rank in range(count)} if total else set()
    written = []
    try:
        for rank, image, _choice in read_frames(capture, lambda index: index in wanted, skip_unreadable=True):
            written.append(os.path.join(folder, f'{rank:08d}.png'))
            cv2.imwrite(written[-1], image)
    finally:
        capture.release()
    if not written:
        raise ValueError(f"film illisible : {os.path.basename(film)}")
    return written
