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
def image_to_3d_task(self, image, user_id: int, resolution: int = 256, foreground_ratio: float | None = None,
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
        run_contract(be, work_image=src, output_path=out, resolution=int(resolution),
                     foreground_ratio=float(foreground_ratio) if foreground_ratio else None)
    finally:
        be.unload()
    logger.info('[studio] image_to_3d %s → %s', image, rel)
    return rel
