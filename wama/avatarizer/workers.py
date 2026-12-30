"""
WAMA Avatarizer - Celery Worker

Pipeline recommandé :
  1. (mode pipeline) Appel microservice TTS → WAV temporaire
  2. Résolution de l'image avatar (galerie partagée ou upload utilisateur)
  3. MuseTalk v1.5 : synchronisation labiale audio → vidéo
  4. (optionnel, mode qualité) CodeFormer : amélioration faciale
  5. Sauvegarde dans media/avatarizer/{user_id}/output/

Prérequis (voir setup_avatarizer.sh) :
  wama/common/backends/vendor/musetalk/    ← git clone TMElyralab/MuseTalk
  wama/common/backends/vendor/codeformer/  ← git clone sczhou/CodeFormer
  AI-models/models/lipsync/musetalk/    ← checkpoints MuseTalk
  AI-models/models/lipsync/codeformer/ ← checkpoints CodeFormer (via symlinks weights/)
"""

import os
import sys
import logging
from pathlib import Path

from celery import shared_task

from .models import AvatarJob
from wama.common.services.resource_governor import vram_reservation
from wama.common.utils.console_utils import push_console_line

# Backends hors process (contrat commun BaseModelBackend) — le worker orchestre, ils executent.
# Le MODÈLE porte son moteur ; le backend s'en dérive, son instance vient de la porte commune —
# cette app en gardait son propre cache jusqu'au 2026-12-03.
from wama.common.backends.manager import backend_instance_for_key

#: Le modèle catalogue de l'avatar 3D (moteur `talkinghead`) — déclaré dans `model_config`.
TALKINGHEAD_KEY = 'avatarizer:talkinghead'


logger = logging.getLogger(__name__)


# Client du microservice TTS : brique COMMUNE (`common/tts/service_client.py`, 2026-08-28 —
# ce fichier portait le 2ᵉ des 4 exemplaires du même POST /tts, sans détection du 503
# « loading » : un service en démarrage sortait en RuntimeError au lieu d'un retry).
from wama.common.tts.service_client import TTSServiceLoadingError, tts_via_service


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _console(user_id: int, message: str, level: str = 'info') -> None:
    try:
        push_console_line(user_id=user_id, line=message, app='avatarizer', level=level)
    except Exception:
        pass


def _settle_on_voice(job, turns, audio_path, language, ctx):
    """ÉTAGE B pour l'avatar 3D : un mot daté dont l'intervalle avale une pause de la voix est
    réécouté par l'aligneur du catalogue (brique commune `acoustic_alignment`). Sans cela
    TalkingHead étale le mot sur la pause et la bouche articule dans le silence (card #1532,
    « faisant » daté 3,78-4,78 s, dit à partir de 4,5 s). Rend les tours, recalés ou non : la
    vidéo se fait toujours — un aligneur absent du catalogue, ou en échec, garde l'étage A. Un
    aligneur à installer fait ATTENDRE la tâche (la route l'installe), comme tout modèle."""
    from wama.common.services import acoustic_alignment
    from wama.common.utils.task_skeleton import WAITS
    try:
        if not acoustic_alignment.doubt_words_over_silence(turns, audio_path):
            return turns
        refined = acoustic_alignment.refine(turns, audio_path, language, ctx=ctx)
    except WAITS:
        raise
    except Exception as exc:
        logger.warning("[Avatarizer] alignement acoustique du job #%s : %s", job.pk, exc)
        _console(job.user_id, "Avatar 3D : l'alignement acoustique a échoué — les lèvres gardent "
                              "les heures de la transcription.", 'warning')
        return turns
    if refined is None:
        _console(job.user_id, f"Avatar 3D : aucun aligneur au catalogue pour la langue "
                              f"« {language} » — les lèvres gardent les heures de la transcription.",
                 'warning')
        return turns
    turns, report, model = refined
    _console(job.user_id, acoustic_alignment.alignment_said(report, model.name), 'info')
    return turns


def _call_tts_service(job: AvatarJob) -> str:
    """Synthétise `job.text_content` via la brique commune, renvoie un WAV temporaire.

    La voix est résolue par la brique COMMUNE `common.tts.voice_refs.speaker_wav_for`
    (ua_ médiathèque / cv_ voix personnalisée / presets), qui ne rend un fichier que si le
    MOTEUR clone — la même règle que le synthesizer, tenue à un seul endroit (13/09).
    Jusqu'au 2026-09-12 elle vivait dans le synthesizer et ce docstring l'appelait « la brique
    CENTRALISÉE du synthesizer » — une brique partagée par deux apps qui vit dans l'une d'elles
    n'est pas centralisée, elle est mal rangée. Le bloc manuel qui vivait ici avant elle ne
    couvrait que `cv_*` : les voix de la médiathèque étaient silencieusement ignorées."""
    from wama.common.tts.voice_refs import speaker_wav_for
    speaker_wav = speaker_wav_for(job.tts_model, job.voice_preset, user=job.user,
                                  language=job.language or '')
    # Les réglages de TIRAGE de la card (température 2026-10-21, graine et top_p 2026-10-22),
    # dans `options` comme au synthesizer — vides = ceux du moteur, rien n'est envoyé.
    from wama.common.utils.param_schema import sampling_options
    sampling = sampling_options(job, 'tts_')
    return tts_via_service(
        job.text_content, job.tts_model,
        language=job.language, voice_preset=job.voice_preset,
        speaker_wav=speaker_wav,
        options=sampling or None,
        user=job.user,   # son lexique de prononciation (2026-10-27)
    )


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------

def _video_seconds(job) -> float:
    """La durée de la vidéo d'une card : mesurée, sinon ~ texte / 15 (mode pipeline)."""
    duration = float(job.duration_seconds or 0)
    if not duration and job.mode == 'pipeline' and job.text_content:
        duration = len(job.text_content) / 15.0
    return duration


def avatarizer_eta_key_size(job, duration: float = None, avatar_3d: bool = None):
    """(clé, taille, unité) de l'ETA de l'ANIMATION — temps ∝ durée vidéo. Un rendu TalkingHead
    n'a pas le coût d'un lip-sync : clé à part, sinon il fausse l'ETA apprise de MuseTalk. UN
    lieu, partagé par la glu (durée mesurée, moteur TIRÉ) et la déclaration du process
    (`ProcessSpec.eta` : durée connue, sinon ~ texte / 15 ; avatar 3D lu sur la NATURE du fichier,
    `input_match.work_token_for`, la brique du tirage) — ROUTE §11 #37.

    ⚠ La clé d'une photo ne dépend plus de la qualité (2026-10-05) : depuis que l'amélioration
    faciale est un process à part (« Visage », qui apprend `avatarizer:codeformer`), l'animation
    seule apprend sous `avatarizer:fast` — la vue estimait encore une photo « qualité » sous
    `avatarizer:quality`, une clé que plus rien n'apprenait."""
    if avatar_3d is None:
        from .function_specs import is_3d_avatar
        avatar_3d = is_3d_avatar(job)
    if duration is None:
        duration = _video_seconds(job)
    key = TALKINGHEAD_KEY if avatar_3d else 'avatarizer:fast'
    return key, duration, 'video_sec'


def enhance_eta_key_size(job, duration: float = None, model_key: str = None):
    """(clé, taille, unité) de l'ETA du process « Visage » : l'amélioration faciale, ∝ durée vidéo,
    sous le modèle EMPLOYÉ (`model_key`, rendu par la glu) ou DEMANDÉ — « auto » sous le repli, que
    la prévision ne tire pas à chaque rafraîchissement ; None quand elle n'est pas demandée (le
    process ne fait que rendre la vidéo animée)."""
    from wama.common.utils.auto_model import is_auto
    from .utils.model_config import FACE_FALLBACK_KEY
    duration = _video_seconds(job) if duration is None else duration
    requested = getattr(job, 'face_model', '')
    # Le prédicat COMMUN (vide, « auto », « auto:<tâche> ») — `!= 'auto'` laissait une valeur
    # « Auto » ou bornée à une tâche passer pour une clé (revérification du 2026-12-15).
    key = model_key or (FACE_FALLBACK_KEY if is_auto(requested) else requested)
    return (key, duration, 'video_sec') if job.use_enhancer else None


def speak_eta_key_size(job, tts_model: str = None):
    """(clé, taille, unité) de l'ETA du process « Voix » : celle du service TTS commun, sous le
    modèle employé (`tts_model`, tiré au lancement) ou demandé."""
    from wama.common.tts.service_client import tts_eta_key_size
    return tts_eta_key_size(job.text_content, tts_model or job.tts_model)


@shared_task(bind=True, max_retries=60, default_retry_delay=10)
def generate_avatar(self, job_id: int, process: str = None):
    """Tâche Celery (queue gpu) : génère une vidéo avatar animée — par le squelette COMMUN
    (`run_item_task`, marche P6 du 2026-10-03) et le PIPELINE de l'app (`function_specs.PIPELINE`) :

      • `speak`   (mode pipeline) : synthèse audio via le service TTS ;
      • `animate` : résolution de l'avatar, MuseTalk ou TalkingHead ;
      • `enhance` (photo) : CodeFormer si demandé, sinon la vidéo animée telle quelle.

    Un lancement ne rejoue que ce qui n'est plus à jour (changer l'avatar ne re-synthétise pas la
    voix, demander l'amélioration faciale ne réanime pas) ; `process` le borne à UN process."""
    from wama.common.services.output_process import forget_lost_generation
    from wama.common.utils.task_skeleton import run_item_task
    from .function_specs import PIPELINE
    # « Visage » repart de la vidéo que l'animation a laissée : si elle n'est plus là, on réanime.
    known = AvatarJob.objects.filter(pk=job_id).first()
    if known is not None and known.output_video:
        forget_lost_generation(known, 'output_video', 'animate')
    if not (getattr(self.request, 'retries', 0) or 0):
        # « En cours » est posé par les LANCEURS (`begin_processing`). Un créateur qui envoie la
        # tâche seule (l'outil de l'assistant) laissait sinon l'élément « en attente » pendant son
        # traitement — geste gardé de l'ancienne tâche, à la PREMIÈRE livraison seulement (une
        # re-livraison ne doit pas remettre en cours ce que l'utilisateur a arrêté).
        AvatarJob.objects.filter(pk=job_id).exclude(status='RUNNING').update(
            status='RUNNING', task_id=self.request.id or '')
    run_item_task(self, app_id='avatarizer', model=AvatarJob, item_id=job_id,
                  pipeline=PIPELINE, processes=PROCESSES, notify_label='Avatarizer', only=process)


def _speak(job, ctx):
    """Process `speak` : le texte de la card → son audio (service TTS). L'audio généré est un
    ARTEFACT du job (l'entrée de l'animation), pas un temporaire : persisté dans `audio_input`,
    il se vérifie, s'écoute et se reprend. Rejoué, il REMPLACE l'ancien (garde de partage : un
    job dupliqué partage son fichier). Un service TTS qui charge encore fait re-livrer la tâche."""
    _console(job.user_id, f"Démarrage génération avatar #{job.id}", 'info')
    ctx.progress(10)
    tmp_audio_path = None
    try:
        # Choix AUTOMATIQUE du moteur TTS (brique commune `auto_model`, 2026-09-02) :
        # résolu AU LANCEMENT, sur le domaine que le schéma déclare pour les options
        # (`params.py` — le parc TTS par capacité, l'avatarizer n'en possède aucun).
        # Le modèle tiré n'est PAS écrit dans le réglage (contrat du squelette : « auto » reste
        # « auto », et un réglage surveillé qui changerait pendant son propre process se
        # périmerait lui-même) : il est dit dans la console et gardé sur la ligne d'exécution.
        from wama.common.utils.auto_model import is_auto, launch_model_choice, quality_intent_of
        requested = job.tts_model
        tts_model = requested
        if is_auto(requested):
            quality = quality_intent_of(job, 'avatarizer')
            # Le tirage que le select DÉCLARE (`tts_model` : la voix choisie le borne — un moteur
            # qui clone pour un enregistrement, un modèle qui la nomme pour une voix propre, même
            # règle que le synthesizer —, curseur et compte de la card), et celui que le LANCEMENT
            # a retenu (`ctx`, 2026-12-13, marche 3b de `ROUTE §10.6` 4.5). Jusque-là voix et
            # curseur passaient à la main, sans le compte : ses modèles privés n'entraient pas.
            tts_model = launch_model_choice(
                requested, app_id='avatarizer', field='tts_model', item=job, ctx=ctx,
                fallback=AvatarJob._meta.get_field('tts_model').get_default())
            _console(job.user_id,
                     f"Choix automatique du moteur TTS → {tts_model} "
                     f"(capacités + VRAM libre au lancement, curseur qualité {quality}/100)", 'info')
        ctx.ensure_model(tts_model)                # absent : la route l'installe, la tâche attend
        _console(job.user_id, "Synthèse audio via service TTS…", 'info')
        job.tts_model = tts_model                  # le temps de l'appel : la brique lit le job
        try:
            tmp_audio_path = _call_tts_service(job)
        finally:
            job.tts_model = requested
        ctx.progress(80)
        from django.core.files import File
        from wama.common.utils.queue_duplication import safe_delete_file
        if job.audio_input:
            safe_delete_file(job, 'audio_input')
        with open(tmp_audio_path, 'rb') as fh:
            job.audio_input.save(f"tts_job{job.id}.wav", File(fh), save=True)
        _console(job.user_id, "Audio TTS généré.", 'info')
        return {'fields': {'audio_input': job.audio_input.name}, 'label': 'audio de la voix',
                'console_success': "Audio TTS généré ✓",
                'models': [tts_model] if tts_model else None,
                'eta': speak_eta_key_size(job, tts_model),
                'output_ref': job.audio_input.name}
    except TTSServiceLoadingError as e:
        # Service TTS en démarrage — rendre le worker GPU et revenir (politique du squelette
        # commun : 60 × 10 s, puis échec dit).
        from wama.common.utils.task_skeleton import ServiceNotReady
        raise ServiceNotReady(
            "Service TTS en chargement", countdown=10, max_attempts=60,
            gave_up="Service TTS non disponible après 10 minutes d'attente (60 tentatives)") from e
    except Exception:
        ctx.reset_progress()
        raise
    finally:
        if tmp_audio_path and os.path.exists(tmp_audio_path):
            try:
                os.unlink(tmp_audio_path)
            except Exception:
                pass


def _animate(job, ctx):
    """Process `animate` : l'avatar + l'audio → la vidéo (MuseTalk ou TalkingHead). L'audio vient
    du process `speak` ou de la card (mode standalone — une URL est rapatriée par le squelette
    avant cette glue, `WAMA_INGEST`). L'amélioration faciale est le process suivant (`_enhance`)."""
    import time as _time
    job_id = job.id
    try:
        if not job.audio_input:
            raise ValueError("Mode Standalone : aucun fichier audio (ni URL) fourni.")
        audio_path = job.audio_input.path
        ctx.progress(5)

        # ------------------------------------------------------------------
        # Résoudre l'image avatar
        # ------------------------------------------------------------------
        if job.avatar_source == 'gallery':
            if not job.avatar_gallery_name:
                raise ValueError("Galerie : aucun avatar sélectionné.")
            # La galerie est un `SystemAsset` depuis le 2026-09-12 : on ne compose plus son
            # chemin, on le DEMANDE. La clé reste le nom stocké dans `avatar_gallery_name`.
            from wama.media_library.services import gallery_path
            image_path = gallery_path(job.avatar_gallery_name)
            if not image_path or not os.path.exists(image_path):
                raise FileNotFoundError(f"Avatar introuvable : {job.avatar_gallery_name}")
        else:
            # L'avatar se lit au lecteur commun des entrées (`AvatarJob.avatar_file`), 2026-11-25.
            avatar = job.avatar_file
            if not avatar:
                raise ValueError("Upload : aucune image avatar fournie.")
            image_path = avatar.path

        ctx.progress(12)

        # ── Le MODÈLE D'ANIMATION se TIRE parmi ceux de l'avatarizer (2026-09-30) ──────────
        # Brique commune `resolve_model_choice` : les ENTRÉES fournies décident (une photo ne
        # laisse que MuseTalk, un GLB que TalkingHead — `available_inputs`/`consumes`), le
        # catalogue fait le reste (VRAM, backend présent). Plus d'aiguillage par extension ici :
        # un 3ᵉ modèle photo (SoulX-FlashHead…) entrera dans le même tirage sans toucher au worker.
        from wama.avatarizer.utils.model_config import ANIMATION_FALLBACK, ANIMATION_SPEC
        from wama.common.utils.auto_model import resolve_model_choice
        from wama.common.utils.input_match import input_attribute_verdict, work_token_for
        from wama.model_manager.models import AIModel
        avatar_token = work_token_for(image_path)
        if avatar_token not in ANIMATION_FALLBACK:
            raise ValueError("Avatar : une photo (JPG, PNG, WebP) ou un objet 3D riggé (.glb) est attendu.")
        # Le texte à dire sous le jeton que le modèle déclare (`models.TEXT_PORT` : TalkingHead en
        # tire les mots, donc les lèvres).
        from wama.avatarizer.models import TEXT_PORT
        available = ['work_audio', avatar_token] + ([TEXT_PORT] if (job.text_content or '').strip() else [])
        # Le job porte son CHOIX depuis le 2026-10-03 (`animation_model`) : « auto » tire comme
        # avant, un modèle NOMMÉ est pris tel quel — `resolve_model_choice` le rend sans juger.
        from wama.common.utils.auto_model import is_auto
        from wama.common.utils.model_keys import catalog_key
        # Clé de catalogue (route F4b ⑤) ; un identifiant nu d'avant se lit dans l'espace de l'app.
        requested = catalog_key((job.animation_model or '').strip(), 'avatarizer')
        named = bool(requested) and not is_auto(requested)
        # `item=job` (2026-12-13) : le curseur et le COMPTE de la card — ses modèles privés entrent
        # au tirage, comme partout ; « auto » reste tranché ici (`silent` : il dépend de l'avatar).
        model_id = resolve_model_choice(
            requested, app_id='avatarizer', spec=ANIMATION_SPEC, item=job,
            available_inputs=available, consumes=[avatar_token],
            fallback=ANIMATION_FALLBACK[avatar_token])
        model_key = model_id if ':' in model_id else f'avatarizer:{model_id}'
        chosen = AIModel.objects.filter(model_key=model_key).first()
        if named:
            # Un modèle NOMMÉ doit ANIMER l'avatar fourni : MuseTalk ne sait rien d'un GLB,
            # TalkingHead rien d'une photo. Refus AVANT tout calcul, avec la raison et l'issue —
            # jamais un repli silencieux sur un autre modèle que celui qui a été demandé.
            from wama.model_manager.services.model_selector import matches_inputs
            if chosen is None:
                raise ValueError(f"Modèle d'animation inconnu du catalogue : {requested}.")
            if not matches_inputs(chosen, task='lip-sync', consumes=[avatar_token]):
                nature = "un avatar 3D (.glb)" if avatar_token == 'work_object3d' else "une photo"
                raise ValueError(
                    f"{chosen.name} n'anime pas {nature}. Choisissez « auto » dans les réglages "
                    "de l'élément, ou le modèle qui accepte cet avatar.")
        # Le rendu 3D part des MOTS (datés), l'animation d'une photo du seul audio : c'est l'avatar
        # fourni qui le dit — le modèle tiré est l'un de ceux qui l'acceptent.
        avatar_3d = avatar_token == 'work_object3d'
        _console(job.user_id, f"Modèle d'animation → {model_key} "
                              + ("(choisi dans les réglages)" if named
                                 else "(choisi d'après l'avatar fourni)"), 'info')
        ctx.ensure_model(model_key)                # absent : la route l'installe, la tâche attend

        # Le fichier a le bon RÔLE ; encore faut-il les ATTRIBUTS que le modèle exige (un objet 3D
        # doit être riggé, au visage ARKit). Jugé sur le FICHIER, avant tout rendu : un maillage
        # TripoSR est refusé avec sa raison. Sans exigence déclarée (MuseTalk), rien n'est jugé.
        from wama.media_library.natures import INCOMPATIBLE, WARNING
        state, reason = input_attribute_verdict(chosen.capabilities if chosen else None,
                                                avatar_token, image_path)
        if state == INCOMPATIBLE:
            raise ValueError(
                f"Cet objet 3D ne peut pas servir d'avatar parlant ({reason}). Il faut un "
                "avatar riggé portant les 52 formes ARKit du visage (ex. un export MPFB).")
        if state == WARNING:
            _console(job.user_id, f"Avatar : {reason} — la bouche sera moins précise.", 'warning')

        # Sortie de l'app : le livrable, et RIEN d'autre (règle `MEDIA_STORAGE_TIERING.md` —
        # `media/` ne contient que `<app>/<user>/input|output/` et `users/`). Sa place et son nom
        # par la brique (`ctx.output_place`) : famille FICHIER, la source étant l'AUDIO (c'est lui
        # que l'utilisateur reconnaît ; l'avatar n'est qu'un paramètre de rendu). L'identifiant de
        # job reste porté : `output/` est PLAT, et deux jobs partant du même audio produiraient
        # sinon le même nom — Django en renommerait un et le lien affiché deviendrait faux.
        rel_path, target = ctx.output_place('.mp4', model=model_key.split(':', 1)[-1],
                                           source_name=audio_path)
        target = Path(target)
        output_folder = target.parent

        # L'animation REJOUE : la vidéo d'avant (et l'animée gardée sous une améliorée) part.
        from wama.common.services.output_process import drop_previous_outputs
        drop_previous_outputs(job, 'output_video')

        # Le travail se fait HORS de `media/` (2026-08-25). Avant, MuseTalk et CodeFormer
        # écrivaient dans `output/job_<id>/` : la vidéo finissait dans un sous-dossier `v15/`
        # (ou pire, DANS `codeformer_out/final_results/`), et les frames intermédiaires
        # restaient — 1715,7 Mo pour un job, 99,6 % du média de l'app.
        from wama.common.utils.work_dir import work_dir
        import shutil as _shutil

        # ------------------------------------------------------------------
        # Animation — TalkingHead (avatar 3D) ou MuseTalk (photo)
        # ------------------------------------------------------------------
        ctx.progress(25)
        _t_render = _time.time()

        with work_dir(f'avatarizer_job{job_id}') as travail:
            # Ce que la card GARDE de son audio (`cut_inputs`, 2026-12-01) : l'avatar ne dit que
            # ces plages, bout à bout. Les moteurs (MuseTalk en sous-processus, TalkingHead qui
            # envoie le son au navigateur puis le mêle à la vidéo) ne prennent qu'un FICHIER : le son
            # gardé s'écrit une fois, dans le dossier de travail du process, qui part avec lui.
            kept = ctx.kept_ranges('work_audio')
            if kept:
                from wama.common.utils.audio_decode import write_kept
                audio_path = write_kept(audio_path, kept, os.path.join(str(travail),
                                                                       'kept_audio.wav'))
            if avatar_3d:
                # Les lèvres viennent des MOTS, AUX HEURES OÙ ILS SONT DITS : l'audio est transcrit
                # (brique commune qui délègue au backend Whisper du transcriber — mots DATÉS).
                # • un AUDIO seul : les mots entendus sont ceux qu'on anime ;
                # • un TEXTE (pipeline TTS) : on le CONNAÎT, il prend l'heure des mots entendus —
                #   l'étage A de l'alignement forcé (`word_anchoring.anchor_turns`, le même que
                #   pour une transcription reprise). Jusqu'au 2026-11-02, le texte seul était RÉPARTI
                #   sur la durée de l'audio : les lèvres bougeaient pendant les silences (card #1532 :
                #   1,6 s de silence au milieu, et la fin muette).
                # Puis l'étage B (2026-11-03, `_settle_on_voice`) : un mot que Whisper date à
                # cheval sur une pause est réécouté par l'aligneur du catalogue.
                words, turns, lang = None, None, (job.language or 'fr')
                text = (job.text_content or '').strip()
                _console(job.user_id, "Avatar 3D : transcription de l'audio (mots datés)…", 'info')
                from wama.common.utils.task_skeleton import WAITS
                from wama.common.utils.whisper_utils import transcribe_audio
                from wama.transcriber.backends.manager import DEFAULT_MODEL_KEY
                try:
                    ctx.ensure_model(DEFAULT_MODEL_KEY)      # l'écoute, demandée à la route comme ailleurs
                    heard = transcribe_audio(audio_path, language=(job.language or None),
                                             word_timestamps=True, ctx=ctx)
                    heard_words = [w for seg in (heard.segments or []) for w in (seg.words or [])]
                except WAITS:
                    raise                   # un modèle de l'écoute s'installe : la tâche attend
                except Exception as exc:
                    if not text:
                        raise
                    # Le texte est là : la vidéo se fait quand même, sur l'estimation d'avant.
                    heard, heard_words = None, []
                    logger.warning("[Avatarizer] transcription des mots du job #%s : %s", job_id, exc)
                if text:
                    from wama.common.services.word_anchoring import anchor_turns
                    anchored = anchor_turns([{'text': text}], heard_words) if heard_words else None
                    if anchored:
                        turns, report = anchored
                        _console(job.user_id, f"Mots datés : {report['exact']} sur {report['tokens']} "
                                              f"retrouvés à l'écoute de la voix.", 'info')
                    else:
                        _console(job.user_id, "Avatar 3D : la voix n'a pas pu être transcrite — les "
                                              "lèvres suivent une estimation du texte.", 'warning')
                else:
                    if not heard_words:
                        raise ValueError("Avatar 3D : aucune parole reconnue dans l'audio — "
                                         "fournissez le texte dit.")
                    # La langue ENTENDUE choisit le module de visèmes (le job n'a pas de texte à dire).
                    lang = heard.language or lang
                    # Un mot entendu sans marque de temps compte pour sûr (`word_anchoring`).
                    turns = [{'text': ''.join(str(w.get('word') or '') for w in heard_words),
                              'words': [dict(w) for w in heard_words]}]
                    _console(job.user_id, f"Transcription : {len(heard_words)} mots ({lang}).", 'info')
                if turns:
                    turns = _settle_on_voice(job, turns, audio_path, lang, ctx)
                    words = [w for turn in turns for w in (turn.get('words') or [])]
                _console(job.user_id, "Avatar 3D : rendu TalkingHead image par image…", 'info')
                # Aperçu « PENDANT » (2026-10-06) : la dernière image rendue, toutes les ~2 s, par
                # la brique commune (`PartialFrames`, comme l'enhancer vidéo). MuseTalk, lancé
                # d'un bloc en sous-processus, ne montre rien avant la fin.
                frames = _partial_frames(job, output_folder)
                try:
                    animated_video = backend_instance_for_key(model_key, user=job.user).process(
                        avatar_path=image_path, audio_path=audio_path,
                        output_path=str(travail / 'talkinghead.mp4'),
                        text=job.text_content, words=words, language=lang,
                        progress=lambda f: ctx.progress(25 + int(f * 55)),
                        on_frame=lambda jpeg, index: _publish_frame(frames, jpeg, index))
                finally:
                    frames.close()         # la face SORTIE prend le relais ; le JPEG partiel part
                _console(job.user_id, "Rendu TalkingHead terminé.", 'info')
            else:
                _console(job.user_id, "MuseTalk : synchronisation labiale en cours…", 'info')
                animated_video = backend_instance_for_key(model_key, user=job.user).process(
                    image_path=image_path,
                    audio_path=audio_path,
                    output_dir=str(travail),
                    bbox_shift=job.bbox_shift,
                    progress=lambda f: ctx.progress(25 + int(f * 55)),
                )
                _console(job.user_id, "MuseTalk terminé.", 'info')

            ctx.progress(82 if avatar_3d else 78)
            if job.use_enhancer and avatar_3d:
                # CodeFormer restaure un visage PHOTO ; sur un rendu 3D il n'a rien à réparer.
                _console(job.user_id, "CodeFormer ignoré : sans objet sur un avatar 3D.", 'info')

            # ⚠ SORTIR le livrable AVANT la fin du bloc — après, `travail` n'existe plus.
            _shutil.move(str(animated_video), str(target))

        ctx.progress(95)

        # ------------------------------------------------------------------
        # Le résultat
        # ------------------------------------------------------------------
        fields = {'output_video': rel_path}

        # Durée du média (= durée audio) : métadonnée + taille pour le seeding ETA. Sous une coupe,
        # la durée GARDÉE — celle de la vidéo rendue (le son gardé est parti avec le dossier).
        _dur = 0.0
        if kept:
            from wama.common.utils.intervals import total_length
            _dur = total_length(kept)
        else:
            try:
                import soundfile as _sf
                _info = _sf.info(audio_path)
                _dur = float(_info.frames) / float(_info.samplerate) if _info.samplerate else 0.0
            except Exception:
                _dur = 0.0
        if _dur > 0:
            fields['duration_seconds'] = _dur

        # Seeding ETA : la durée est celle de CE process (l'animation seule — l'amélioration
        # faciale apprend la sienne, `_enhance`) : clé du moteur, jamais celle de la qualité.
        from wama.common.services.output_process import generated
        return generated(
            [str(target)],
            fields=fields,
            eta=(avatarizer_eta_key_size(job, duration=_dur, avatar_3d=avatar_3d)
                 if _dur > 0 else None),
            label=getattr(job, 'name', '') or f"avatar #{job_id}",
            console_success=f"Vidéo animée : {os.path.basename(str(target))}",
            models=[model_key])
    except Exception:
        ctx.reset_progress()
        raise


def _partial_frames(job, output_dir):
    """L'aperçu « pendant » du rendu : brique commune `PartialFrames` (JPEG sous la sortie de
    l'app, URL versionnée, retiré en fin de rendu), au plus une image toutes les 2 s."""
    from wama.common.utils.preview_utils import PartialFrames
    return PartialFrames('avatarizer', job.id, Path(output_dir) / 'partials')


def _publish_frame(frames, jpeg, index):
    """Publie l'image rendue si la cadence le permet. Un aperçu raté ne fait JAMAIS échouer le
    rendu : il est best-effort (le rendu attend ce rappel, une exception le romprait)."""
    try:
        if frames.due():
            frames.publish({'animation': ('Animation', jpeg)}, index=index)
    except Exception as exc:
        logger.debug('[avatarizer] aperçu pendant non publié : %s', exc)


def face_restorer(job, ctx=None) -> str:
    """Le modèle qui améliore le visage de CETTE card : son réglage `face_model`, ou le tirage
    « auto » parmi les modèles installés de la tâche — dans un process (`ctx`), celui que le
    lancement a retenu (`model_for_task`, le patron du composer). Rien d'installé : le repli, que
    la route installera."""
    from wama.common.utils.auto_model import model_for_task
    from .utils.model_config import FACE_FALLBACK_KEY, FACE_TASK
    return (model_for_task(FACE_TASK, getattr(job, 'face_model', None), item=job, ctx=ctx,
                           field='face_model') or FACE_FALLBACK_KEY)


def _restore_face(job, animated_copy, ctx):
    """L'amélioration faciale d'une vidéo animée, par le modèle de la card (`face_restorer`),
    jouée sur la COPIE que la brique de sortie lui tend ; rend le chemin de la vidéo améliorée,
    rangée dans la sortie de l'app."""
    import shutil as _shutil
    import time as _time
    from wama.common.utils.output_naming import compose_output_name
    from wama.common.utils.work_dir import work_dir
    key = face_restorer(job, ctx)
    ctx.ensure_model(key)
    _console(job.user_id, f"Amélioration faciale en cours ({key})…", 'info')
    ctx.progress(20)
    started = _time.time()
    with work_dir(f'avatarizer_face{job.id}') as travail:
        enhanced = backend_instance_for_key(key).process(
            animated_copy, str(travail), progress=lambda f: ctx.progress(20 + int(f * 70)))
        target = Path(animated_copy).parent / compose_output_name(
            app='avatarizer', model=key.split(':', 1)[-1],
            source_name=job.audio_input.name if job.audio_input else animated_copy,
            item_id=job.id, ext='.mp4')
        _shutil.move(str(enhanced), str(target))
    if os.path.abspath(str(target)) != os.path.abspath(str(animated_copy)) \
            and os.path.isfile(animated_copy):
        os.remove(animated_copy)
    _console(job.user_id, f"Amélioration faciale terminée ({_time.time() - started:.0f} s).", 'info')
    return str(target)


def face_wanted(job) -> bool:
    """L'amélioration faciale a-t-elle lieu ? Demandée, et sur une PHOTO animée : la tâche
    `face-restoration` restaure un visage photo, elle est sans objet pour un avatar 3D."""
    from .function_specs import is_3d_avatar
    return bool(job.use_enhancer) and not is_3d_avatar(job)


def _enhance(job, ctx):
    """Process `enhance` (« Visage et sortie ») : par la glu COMMUNE du process de sortie
    (`output_process.output_step`) avec la transformation de l'app — demandée, la vidéo animée
    est gardée à côté (`native_outputs`) et l'améliorée devient le rendu ; retirée, la vidéo
    animée reprend sa place sans rien recalculer. Le format et la qualité de sortie s'appliquent
    APRÈS (`then_settings`, 2026-10-28) : une photo animée comme un avatar 3D — l'amélioration
    faciale, elle, ne vaut que pour une photo (la restauration de visage vise une photo)."""
    from wama.common.services.output_process import output_step
    step = output_step('output_video', domain='video', app_id='avatarizer',
                       console=lambda item, message: _console(item.user_id, message),
                       transform=face_wanted, apply=_restore_face, then_settings=True,
                       what='Amélioration faciale et sortie')
    result = step(job, ctx)
    duration = float(job.duration_seconds or 0)
    if face_wanted(job) and duration > 0:
        # Le modèle EMPLOYÉ : dans un process, `face_restorer` rend celui que le lancement a
        # retenu — le même que `_restore_face`, jamais un second tirage ni un nom écrit ici.
        key = face_restorer(job, ctx)
        result['eta'] = enhance_eta_key_size(job, duration, model_key=key)
        result['models'] = [key]
    return result


#: La glu de chaque process du pipeline (`function_specs.PIPELINE`).
PROCESSES = {'speak': _speak, 'animate': _animate, 'enhance': _enhance}
