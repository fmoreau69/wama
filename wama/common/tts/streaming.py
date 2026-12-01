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


def speech_stream_response(text, *, model: str, language: str, voice_preset: str,
                           speaker_wav=None, options=None, user=None, rate_factor: float = 1.0,
                           spoken: bool = False, read_timeout: int = 30, gap_seconds: float = 0.0,
                           multi_speaker: bool = False, scene_description: str = ''):
    """La réponse en flux de `text` — un texte, ou la LISTE de ses segments, dits l'un après
    l'autre avec `gap_seconds` de silence entre eux : le découpage et le silence de l'assemblage
    d'un fichier (`synthesizer/utils/speech_render`), pour un moteur qui tronque au-delà d'une
    longueur. Chaque segment n'est demandé au service qu'une fois le précédent dit. Lève ce que
    lève le client du service pour le PREMIER (`TTSServiceLoadingError`, `RuntimeError`) : la
    politique appartient à l'appelant ; un segment suivant qui échoue coupe le flux.

    `rate_factor` : la VITESSE × la HAUTEUR d'une synthèse. Elles s'appliquent toutes deux au
    fichier fini en relisant ses échantillons à `fréquence × facteur` puis en rééchantillonnant
    (`synthesizer/utils/audio_processor`, `_change_speed`, `_change_pitch`) — annoncer au lecteur
    cette fréquence-là rend donc EXACTEMENT le même son, sans calcul de plus.
    `spoken` : joindre le texte dit (`X-Spoken`, encodé) — l'écho de la voix de l'assistant s'y
    reconnaît ; un texte long de l'utilisateur n'a rien à faire dans un en-tête.
    `scene_description` (Higgs) ouvre le dialogue : premier segment seulement, comme le fichier."""
    from urllib.parse import quote

    from django.http import StreamingHttpResponse

    from .service_client import tts_stream_via_service
    texts = [text] if isinstance(text, str) else [t for t in text if (t or '').strip()]

    def ask(index):
        return tts_stream_via_service(
            texts[index], model, language=language, voice_preset=voice_preset,
            speaker_wav=speaker_wav, options=options, read_timeout=read_timeout, user=user,
            multi_speaker=multi_speaker, scene_description=scene_description if index == 0 else '')

    rate, first = ask(0)

    def chunks():
        current = first
        try:
            for index in range(len(texts)):
                if index:
                    current = None
                    if gap_seconds > 0:
                        yield b'\x00\x00' * int(rate * gap_seconds)
                    segment_rate, current = ask(index)
                    if segment_rate != rate:
                        raise RuntimeError(f'fréquence variable entre segments ({rate} puis '
                                           f'{segment_rate} Hz)')
                yield from current
        finally:
            # Le navigateur qui raccroche ferme ce générateur : le segment en cours est rendu au
            # service, qui arrête son calcul (`ClosingChunks`).
            close = getattr(current, 'close', None)
            if close:
                close()

    response = StreamingHttpResponse(chunks(), content_type='audio/L16')
    response['X-Sample-Rate'] = str(int(round(rate * (rate_factor or 1.0))))
    if spoken:
        response['X-Spoken'] = quote(' '.join(texts))
    # Aucun tampon entre le service et le navigateur (proxy frontal compris) : c'est tout l'objet.
    response['X-Accel-Buffering'] = 'no'
    response['Cache-Control'] = 'no-cache'
    return response
