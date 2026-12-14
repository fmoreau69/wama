"""
Post-traitement cross-app du converter (wiring Phase 2 — ROADMAP §Converter, 2026-08-18).

POLITIQUE ici (quelles options, sur quel media_type, dans quel ordre) ; MÉCANISMES = les
fonctions inline de l'enhancer (`upscale_image_file`, la porte audio `restore_audio`) — même
convention d'appel direct inter-apps que `apply_inline_conversion` dans l'autre sens
(4 apps importent déjà le converter inline).

Appelé par tasks._convert APRÈS la conversion réussie, sur le fichier de sortie
(remplacement via os.replace — jamais de fichier partiel visible). Peut charger des
modèles GPU depuis la queue CPU 'default' — anticipé par la garde anti-boucle-de-crash
du squelette commun (cf. docstring tasks.py).

DIFFÉRÉ : upscale vidéo frame par frame. Le mécanisme n'est plus enfoui : la route
`enhancer/backends/media_backend.enhance_video` est sans Django depuis le 2026-09-21 et passe
par le rendu commun `common/utils/video_render.render_video` (son gardé) depuis le 2026-10-29 —
la brancher ici reste à décider (ROADMAP §Converter, phase 2).
"""
import logging
import os
import subprocess
import tempfile

logger = logging.getLogger(__name__)

# L'upscaler n'est plus nommé ici (2026-09-30) : il est TIRÉ du catalogue par la brique commune
# `output_formats.upscale_output_image` (tâche `upscale`, capacité `scale` = facteur, curseur
# qualité du job) — la même que l'imager. La table `{'x2': 'BSRGANx2', 'x4': 'RealESRGANx4'}`
# qui vivait ici figeait deux modèles ; un upscaler installé depuis le model manager y entre.


def apply_cross_app_options(job, output_path: str, console, progress, ensure_model=None,
                            ctx=None) -> None:
    """Applique les options cross-app du job sur `output_path` (remplacé en place).

    Filtre par le catalogue du media_type (une option enregistrée puis sortie du
    catalogue est ignorée). Une exception = FAILURE du job : le post-traitement a été
    demandé explicitement, un résultat silencieusement non traité serait un mensonge.

    `ensure_model` : celui du squelette (`ctx.ensure_model`, 2026-11-02) — le modèle d'un
    post-traitement absent, la ROUTE l'installe et la tâche attend (`model_readiness`), au moment
    où l'on sait qu'il servira ; jamais le moteur qui le tire lui-même.

    `ctx` : le contexte du process (2026-12-14) — sous « auto », le modèle d'un post-traitement
    est celui que le LANCEMENT a retenu pour son select (`model_for_task(ctx=, field=)`).
    """
    from .format_router import CROSS_APP_OPTIONS
    xa = job.cross_app_options or {}
    allowed = {o['id'] for o in CROSS_APP_OPTIONS.get(job.media_type, [])}
    xa = {k: v for k, v in xa.items() if k in allowed and v}
    if not xa:
        return

    if job.media_type == 'image':
        _enhance_image(xa, output_path, console, progress, job=job, ensure_model=ensure_model,
                       ctx=ctx)
    elif job.media_type == 'audio':
        _enhance_audio_file(job, xa, output_path, console, progress, ensure_model, ctx)
    elif job.media_type == 'video':
        _enhance_video_audio(job, xa, output_path, console, progress, ensure_model, ctx)


def _audio_enhancer(job, ensure_model, ctx=None) -> str:
    """Le modèle qui restaure l'audio de CETTE card : son réglage `audio_enhance_model`, ou le
    tirage « auto » parmi les installés de sa tâche (`format_router.AUDIO_ENHANCE_MODEL`) — le
    choix retenu au lancement dans un process. Rien d'installé : DeepFilterNet, le modèle d'avant
    le select, que la route installe. Demandé à la route avant d'être chargé."""
    from wama.common.backends.audio_enhancer_files import DEEPFILTERNET_KEY
    from wama.common.utils.auto_model import model_for_task
    from .format_router import AUDIO_ENHANCE_MODEL as declared
    key = (model_for_task(declared['query']['task'], getattr(job, declared['field'], None),
                          item=job, ctx=ctx, field=declared['field'],
                          **(declared.get('resolution') or {}))
           or DEEPFILTERNET_KEY)
    if ensure_model is not None:
        ensure_model(key)
    return key


def _enhance_image(xa, output_path, console, progress, job=None, ensure_model=None, ctx=None):
    """Upscale et/ou débruitage IA (ONNX) : l'agrandissement par la brique COMMUNE de sortie
    (upscaler tiré du catalogue), le débruiteur DÉSIGNÉ par la card ou tiré par sa tâche
    (`image_denoiser`, 2026-12-04 ; son select, 2026-12-14), demandé à la route avant d'être
    chargé."""
    from wama.common.backends.ai_upscaler import image_denoiser, upscale_image_file
    from wama.common.utils.output_formats import upscale_factor, upscale_output_image
    from .format_router import IMAGE_DENOISE_MODEL

    factor = xa.get('upscale') or ''
    field = IMAGE_DENOISE_MODEL['field']
    denoiser = (image_denoiser(item=job, app_id='converter', requested=getattr(job, field, None),
                               ctx=ctx, field=field)
                if xa.get('denoise') else '')
    if denoiser and ensure_model is not None:
        ensure_model(denoiser)
    if upscale_factor(factor) > 1:
        console(f"Post-traitement IA : upscaling {factor}"
                f"{f' + débruitage ({denoiser})' if denoiser else ''}…")
        w, h = upscale_output_image(
            output_path, factor, item=job, app_id='converter', denoise=denoiser,
            progress_callback=lambda p: progress(90 + int(p * 0.08)))
        console(f"Post-traitement IA terminé : {w}×{h}")
        return
    if not denoiser:
        return
    # Débruitage coché SANS agrandissement : le modèle passé EST le débruiteur (×1).
    console(f"Post-traitement IA : débruitage ({denoiser})…")

    suffix = os.path.splitext(output_path)[1] or '.png'
    fd, tmp = tempfile.mkstemp(prefix='wama_xa_', suffix=suffix)
    os.close(fd)
    try:
        w, h = upscale_image_file(
            output_path, tmp, model_name=denoiser,
            progress_callback=lambda p: progress(90 + int(p * 0.08)))
        os.replace(tmp, output_path)
        console(f"Post-traitement IA terminé : {w}×{h}")
    finally:
        _cleanup(tmp)


def _enhance_audio_file(job, xa, output_path, console, progress, ensure_model=None, ctx=None):
    """Restauration audio par le modèle de la card (`_audio_enhancer`) ; sortie WAV ré-encodée au
    format cible."""
    if not xa.get('audio_enhance'):
        return
    key = _audio_enhancer(job, ensure_model, ctx)
    from wama.common.backends.audio_enhancement_base import restore_audio

    console(f"Post-traitement IA : restauration audio ({key})…")
    fd, tmp_wav = tempfile.mkstemp(prefix='wama_xa_', suffix='.wav')
    os.close(fd)
    fd, tmp_out = tempfile.mkstemp(prefix='wama_xa_out_',
                                   suffix=f".{(job.output_format or 'wav').lower()}")
    os.close(fd)
    try:
        restore_audio(key, output_path, tmp_wav,
                      progress_callback=lambda p: progress(90 + int(p * 0.05)))
        fmt = (job.output_format or '').lower()
        if fmt in ('', 'wav'):
            os.replace(tmp_wav, output_path)
        else:
            # Ré-encodage au format demandé par la conversion (le moteur de restauration
            # sort du WAV) — mêmes options moteur que la conversion initiale.
            from ..backends.audio_backend import convert_audio
            convert_audio(tmp_wav, tmp_out, fmt, options=job.options or {})
            os.replace(tmp_out, output_path)
        progress(97)
        console("Restauration audio terminée.")
    finally:
        _cleanup(tmp_wav, tmp_out)


def _enhance_video_audio(job, xa, output_path, console, progress, ensure_model=None, ctx=None):
    """Restauration de la PISTE AUDIO d'une vidéo par le modèle de la card : demux → restauration
    → remux (flux vidéo copié tel quel — pas de ré-encodage vidéo)."""
    if not xa.get('audio_enhance'):
        return
    from wama.common.utils.ffmpeg_utils import (adapt_path_for_ffmpeg, get_ffmpeg_exe,
                                                get_ffprobe_exe)

    _fp = get_ffprobe_exe()
    probe = subprocess.run(
        [_fp, '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index',
         '-of', 'csv=p=0', adapt_path_for_ffmpeg(output_path, _fp)],
        capture_output=True, text=True)
    if not probe.stdout.strip():
        console("Restauration audio ignorée : la vidéo n'a pas de piste audio.")
        return

    key = _audio_enhancer(job, ensure_model, ctx)
    from wama.common.backends.audio_enhancement_base import restore_audio
    console(f"Post-traitement IA : restauration de la piste audio ({key})…")
    _ff = get_ffmpeg_exe()
    ext = os.path.splitext(output_path)[1].lower() or '.mp4'
    fd, raw_wav = tempfile.mkstemp(prefix='wama_xa_', suffix='.wav')
    os.close(fd)
    fd, enh_wav = tempfile.mkstemp(prefix='wama_xa_enh_', suffix='.wav')
    os.close(fd)
    fd, tmp_out = tempfile.mkstemp(prefix='wama_xa_out_', suffix=ext)
    os.close(fd)
    try:
        r = subprocess.run(
            [_ff, '-y', '-i', adapt_path_for_ffmpeg(output_path, _ff),
             '-vn', '-acodec', 'pcm_s16le', adapt_path_for_ffmpeg(raw_wav, _ff)],
            capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Extraction de la piste audio échouée : {r.stderr[-400:]}")
        progress(92)

        restore_audio(key, raw_wav, enh_wav,
                      progress_callback=lambda p: progress(92 + int(p * 0.04)))

        acodec = 'libopus' if ext == '.webm' else 'aac'
        r = subprocess.run(
            [_ff, '-y', '-i', adapt_path_for_ffmpeg(output_path, _ff),
             '-i', adapt_path_for_ffmpeg(enh_wav, _ff),
             '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', acodec,
             adapt_path_for_ffmpeg(tmp_out, _ff)],
            capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Remux de la piste audio échoué : {r.stderr[-400:]}")
        os.replace(tmp_out, output_path)
        progress(97)
        console("Piste audio améliorée et remuxée (vidéo copiée sans ré-encodage).")
    finally:
        _cleanup(raw_wav, enh_wav, tmp_out)


def _cleanup(*paths):
    for p in paths:
        try:
            if p and os.path.exists(p):
                os.unlink(p)
        except OSError:
            pass
