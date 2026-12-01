"""La voix AU FIL DE L'EAU vers le navigateur — UNE réponse pour toute surface qui fait entendre un
texte pendant qu'il se calcule : la voix de l'assistant (`wama/views._tts_stream_response`,
2026-10-28) et « Écouter » d'une app de synthèse dans sa card d'entrée (2026-12-01, `CARD_DESIGN
§11.8` exigence 6). Le navigateur la joue par le lecteur commun (`WamaApp.Speech.stream`).

Le contrat : PCM 16 bits mono little-endian (`audio/L16`), la fréquence de LECTURE dans l'en-tête
`X-Sample-Rate`. Le premier son est déjà calculé quand la réponse part
(`service_client.tts_stream_via_service`) — une erreur du moteur reste donc une erreur que
l'appelant traduit ; fermer la réponse (le navigateur qui raccroche) arrête le calcul.
"""
from __future__ import annotations


def speech_stream_response(text: str, *, model: str, language: str, voice_preset: str,
                           speaker_wav=None, options=None, user=None, rate_factor: float = 1.0,
                           spoken: bool = False, read_timeout: int = 30):
    """La réponse en flux du texte `text`. Lève ce que lève le client du service
    (`TTSServiceLoadingError`, `RuntimeError`) : la politique appartient à l'appelant.

    `rate_factor` : la VITESSE × la HAUTEUR d'une synthèse. Elles s'appliquent toutes deux au
    fichier fini en relisant ses échantillons à `fréquence × facteur` puis en rééchantillonnant
    (`synthesizer/utils/audio_processor`, `_change_speed`, `_change_pitch`) — annoncer au lecteur
    cette fréquence-là rend donc EXACTEMENT le même son, sans calcul de plus.
    `spoken` : joindre le texte dit (`X-Spoken`, encodé) — l'écho de la voix de l'assistant s'y
    reconnaît ; un texte long de l'utilisateur n'a rien à faire dans un en-tête."""
    from urllib.parse import quote

    from django.http import StreamingHttpResponse

    from .service_client import tts_stream_via_service
    rate, chunks = tts_stream_via_service(
        text, model, language=language, voice_preset=voice_preset, speaker_wav=speaker_wav,
        options=options, read_timeout=read_timeout, user=user)
    response = StreamingHttpResponse(chunks, content_type='audio/L16')
    response['X-Sample-Rate'] = str(int(round(rate * (rate_factor or 1.0))))
    if spoken:
        response['X-Spoken'] = quote(text)
    # Aucun tampon entre le service et le navigateur (proxy frontal compris) : c'est tout l'objet.
    response['X-Accel-Buffering'] = 'no'
    response['Cache-Control'] = 'no-cache'
    return response
