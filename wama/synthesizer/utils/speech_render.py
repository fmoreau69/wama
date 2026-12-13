"""
Rendre un texte en parole — UNE chaîne pour la synthèse ET pour son aperçu (2026-09-28).

POURQUOI. L'aperçu de voix avait sa propre chaîne (vue SSE + cache + découpage maison +
concaténation des WAV côté navigateur, en-têtes compris) : il n'entendait donc pas ce que la
synthèse produirait — texte non nettoyé, modèle « auto » envoyé tel quel au service, options
Higgs ignorées, pas de limite de segment par moteur (CARD_DESIGN §11.11 Étape 3, note sur
l'aperçu). Le worker et l'aperçu appellent désormais les mêmes fonctions.
Depuis le 2026-12-01, l'aperçu (20 puis 50 premiers mots rendus en fichier) est REMPLACÉ par
« Écouter » dans la card d'entrée (`views.instant`, `CARD_DESIGN §11.8` exigence 6) : le texte
ENTIER, en flux par la voix commune ; il emprunte d'ici le tirage du modèle et les options
(`resolve_tts_model`, `speech_options`).

Ce qui reste hors d'ici, par nature : la POLITIQUE d'attente d'un service pas encore chaud (le
worker réessaie par Celery, l'écoute échoue vite) et le nettoyage du texte, fait en amont par la
brique commune `text_for_speech` (l'extracteur de document l'appelle pour la synthèse).

⚠ Candidate au commun (`common/tts/`) dès qu'une 2ᵉ app l'adopte : l'avatarizer fait UN appel
au service sans découpage, donc la même troncature que kokoro au-delà de ~400 caractères. Elle
vit ici tant qu'elle dépend de `local_model_name` (registre des backends du synthesizer).
"""
import logging
import os
import shutil

from wama.common.tts.service_client import tts_via_service
from wama.common.utils.param_schema import sampling_options

logger = logging.getLogger(__name__)

#: Longueur maximale d'un segment envoyé au service, par moteur (nom NU, cf. `local_model_name`).
#: kokoro : EspeakG2P (FR/ES/IT/PT) tronque les textes longs — rester court.
CHUNK_LIMITS = {  # wama:redondance-ok — limites de segment par moteur (info nouvelle)
    'bark': 200,
    'kokoro': 400,
    'higgs-audio': 500,
    'coqui-xtts': 1000,
}
DEFAULT_CHUNK_CHARS = 800
#: Silence posé entre deux segments assemblés (ms).
CHUNK_GAP_MS = 200


def resolve_tts_model(item, fallback, ctx=None):
    """Le modèle RÉEL d'un rendu de `item` : « auto » est tiré ici (capacités + VRAM libre du moment).

    La VOIX choisie borne le tirage — un enregistrement exige un moteur qui clone, une voix propre
    un modèle qui la nomme : « auto » reste proposable dans l'UI (jamais grisé), la contrainte est
    portée au tirage (décision du 13/09, étendue aux voix des moteurs le 2026-10-28 — clé `voice`).

    Le tirage est celui que le select DÉCLARE (`tts_model` : domaine, voix, curseur et compte de la
    card — `options_resolution`, la prévision sous le select), et dans un process (`ctx`) celui que
    le lancement a retenu (2026-12-13, marche 3b de `ROUTE §10.6` 4.5). Jusque-là la voix et le
    curseur étaient passés à la main, sans le compte : les modèles privés de l'utilisateur
    n'entraient pas au tirage, et un curseur laissé vide valait 50 au lieu du réglage de l'app."""
    from wama.common.utils.auto_model import launch_model_choice
    return launch_model_choice(item.tts_model or fallback, app_id=item._meta.app_label,
                               field='tts_model', item=item, ctx=ctx,
                               fallback=fallback) or fallback


def chunk_limit(model):
    """Longueur maximale d'un segment pour ce modèle.

    ⚠ La table est indexée par le nom NU du moteur ; `model` porte la clé catalogue entière
    depuis la migration 0018 — sans cette traduction elle ne correspondait JAMAIS (800 pour
    tous, kokoro compris, qui tronque au-delà de 400 ; mesuré le 13/09).
    """
    from wama.synthesizer.backends import local_model_name
    return CHUNK_LIMITS.get(local_model_name(model), DEFAULT_CHUNK_CHARS)


def split_text_into_chunks(text, max_chars):
    """Découpe un texte en segments d'au plus `max_chars`, aux limites de phrase.

    Les phrases sont celles de la brique du texte à dire (`tts_text.pause_segments` aux seules
    fins de phrase, 2026-10-18) : la regex qui vivait ici redisait ses marques, sans `…`."""
    from wama.common.utils.tts_text import pause_segments
    sentences = [segment for segment, _ in pause_segments(text, 1.0, 0.0)]
    chunks = []
    current = ''
    for sentence in sentences:
        if len(current) + len(sentence) + 1 <= max_chars:
            current += sentence + ' '
        else:
            if current:
                chunks.append(current.strip())
            current = sentence + ' '
    if current:
        chunks.append(current.strip())
    return chunks


def speech_segments(text, model):
    """Les SEGMENTS qu'un texte envoie au service pour ce modèle : lui-même s'il tient dans la limite
    du moteur (`chunk_limit`), sinon ses phrases regroupées sous cette limite. UNE décision pour le
    fichier (`render_speech`) et pour l'écoute en flux (`views.instant`, 2026-12-01) — sans elle, un
    texte long partait d'un bloc vers un moteur qui tronque (kokoro au-delà de 400 caractères)."""
    max_chars = chunk_limit(model)
    return split_text_into_chunks(text, max_chars) if len(text) > max_chars else [text]


def segment_gap(options) -> float:
    """Le silence (s) posé entre deux segments : la pause de fin de phrase réglée, sinon
    `CHUNK_GAP_MS` — la découpe par longueur coupe aux fins de phrase."""
    return options.get('sentence_pause') or CHUNK_GAP_MS / 1000


def speech_options(sentence_pause=0.0, clause_pause=0.0, sampling=None) -> dict:
    """Les `options` qu'une synthèse passe au service — ses PAUSES bornées et ses réglages de
    TIRAGE (`param_schema.sampling_options`). UNE construction pour le fichier (`render_speech`)
    et pour l'écoute en flux de la card (`views.instant`, 2026-12-01) : ce qu'on entend en
    direct est ce que la synthèse rendra."""
    from wama.common.backends.tts_base import bounded_pause
    return {'sentence_pause': bounded_pause(sentence_pause),
            'clause_pause': bounded_pause(clause_pause), **sampling_options(sampling or {})}


def listen_response(item):
    """« Écouter » d'une synthèse NON enregistrée (2026-12-01, `CARD_DESIGN §11.8` exigence 6) : son
    texte ENTIER dit en FLUX, avec les réglages qu'elle porte — la glu `instant_result(item)` de la
    forme générée (`views_gen`, vue `instant`), que la vue réelle appelle aussi : l'app et sa jumelle
    font le même geste. La chaîne de la synthèse, sans en recopier une décision : même nettoyage du
    texte, même tirage « auto » et même voix, mêmes pauses et même tirage, mêmes segments par moteur
    et même silence entre eux, mêmes options du dialogue (Higgs), même vitesse et même hauteur — par
    la fréquence de lecture du flux (`common/tts/streaming.speech_stream_response`).
    Rend la réponse en flux, ou la réponse JSON d'un refus GOUVERNÉ (carte qui se libère, service
    qui démarre : 503, `busy`) ; lève `RuntimeError`/`ValueError` pour le reste (502 à l'appelant)."""
    from django.http import JsonResponse

    from wama.common.services.resource_governor import release_in_progress
    from wama.common.tts.service_client import TTSServiceLoadingError
    from wama.common.tts.streaming import speech_stream_response
    from wama.common.tts.voice_refs import speaker_wav_for
    from wama.common.utils.tts_text import text_for_speech
    text = text_for_speech(item.text_content or '')
    if not text:
        raise ValueError('Le texte ne peut pas être vide')
    # Fenêtre de libération de la carte (B1) : pas de voix — même garde que la vocalisation.
    if release_in_progress():
        return JsonResponse({'error': 'La carte graphique se libère : réessayez dans un instant.',
                             'busy': True}, status=503)
    default_model = type(item)._meta.get_field('tts_model').get_default()
    model = resolve_tts_model(item, fallback=default_model)
    options = speech_options(item.sentence_pause, item.clause_pause, sampling_options(item))
    try:
        return speech_stream_response(
            speech_segments(text, model), model=model, language=item.language,
            voice_preset=item.voice_preset,
            speaker_wav=speaker_wav_for(model, item.voice_preset, item.user, language=item.language),
            options=options, user=item.user, gap_seconds=segment_gap(options),
            multi_speaker=bool(item.multi_speaker), scene_description=item.scene_description or '',
            rate_factor=float(item.speed or 1.0) * float(item.pitch or 1.0), read_timeout=60)
    except TTSServiceLoadingError:
        return JsonResponse({'error': 'Le service de synthèse vocale démarre : réessayez dans '
                                      'quelques secondes.', 'busy': True}, status=503)


def render_speech(text, output_path, *, model, language, voice_preset, speaker_wav=None,
                  multi_speaker=False, scene_description='', speed=1.0, pitch=1.0,
                  sentence_pause=0.0, clause_pause=0.0, sampling=None,
                  on_segment=None, on_partial=None, console=None, read_timeout=None, user=None):
    """Rend `text` en WAV : segments par moteur → service TTS → assemblage → vitesse/hauteur.

    `output_path` reçoit l'assemblage ; le fichier FINAL (vitesse/hauteur appliquées) est rendu
    — c'est `output_path` lui-même quand il n'y a rien à transformer, un `<nom>_processed.wav`
    sinon. L'appelant supprime les deux.
    `on_segment(index, total)` est appelé avant chaque segment (progression) ; `console(msg)`
    reçoit les messages d'étape. Lève `TTSServiceLoadingError` (service pas encore chaud) et
    `RuntimeError` (toute autre indisponibilité) : la politique appartient à l'appelant.

    `on_partial(audio, done, total)` — l'aperçu « PENDANT » (2026-09-28) : après chaque segment
    SAUF le dernier, l'audio déjà assemblé (`AudioSegment`, AVANT vitesse/hauteur). Seulement
    pour un texte en plusieurs segments : un texte d'un seul segment n'a rien à montrer avant
    son résultat. L'assemblage est désormais fait AU FIL des segments — le fichier final est
    le même qu'avant (chaque segment suivi de `CHUNK_GAP_MS` de silence). Un rappel qui échoue
    n'arrête jamais le rendu.

    `sentence_pause` / `clause_pause` (s, 2026-10-18) : les PAUSES réglées, passées au service
    dans `options` — le contrat commun des moteurs les pose (`TTSBackend.synthesize`), comme pour
    la voix de l'assistant. La découpe par LONGUEUR ci-dessous coupe aux fins de phrase : le
    silence entre deux segments est alors la pause de fin de phrase, quand elle est réglée.

    `sampling` : les réglages de TIRAGE de la card (`param_schema.sampling_options` — température
    2026-10-21, graine et top_p 2026-10-22), dans `options` eux aussi — le moteur qui tire les lit
    (`BaseModelBackend.sampling_*`) ; une clé absente = la sienne, rien n'est envoyé.

    `user` (2026-10-27) : le compte de la card — son lexique de prononciation part avec chaque
    segment (`tts_via_service`).
    """
    from pydub import AudioSegment

    from .audio_processor import process_audio_output

    say = console or (lambda _m: None)
    chunks = speech_segments(text, model)
    if len(chunks) > 1:
        say('Texte long détecté, division en segments...')
    say(f'Génération audio: {len(chunks)} segment(s) via service TTS...')

    extra = {} if read_timeout is None else {'read_timeout': read_timeout}
    options = speech_options(sentence_pause, clause_pause, sampling)
    gap_ms = int(segment_gap(options) * 1000)
    total = len(chunks)
    combined = AudioSegment.empty()
    chunk_files = []
    try:
        for i, chunk in enumerate(chunks):
            if on_segment:
                on_segment(i, total)
            say(f'Génération segment {i + 1}/{total}...')
            chunk_files.append(tts_via_service(
                chunk, model, language=language, voice_preset=voice_preset,
                speaker_wav=speaker_wav, multi_speaker=multi_speaker,
                # La description de scène (Higgs) ouvre le dialogue : premier segment seulement.
                scene_description=scene_description if i == 0 else '',
                options=options, user=user, **extra))
            if total > 1:
                combined += AudioSegment.from_wav(chunk_files[-1])
                combined += AudioSegment.silent(duration=gap_ms)
                if on_partial and i < total - 1:
                    try:
                        on_partial(combined, i + 1, total)
                    except Exception as exc:
                        logger.warning(f'[speech_render] aperçu partiel ignoré : {exc}')

        if total == 1:
            shutil.move(chunk_files.pop(), output_path)
        else:
            say('Assemblage des segments audio...')
            combined.export(output_path, format='wav')
    finally:
        for chunk_file in chunk_files:
            try:
                os.remove(chunk_file)
            except OSError:
                pass

    say(f'Audio généré: {output_path}')
    return process_audio_output(output_path, speed=speed, pitch=pitch)
