"""
Langue PARLÉE d'un audio — pour un moteur qui l'EXIGE avant de transcrire.

POURQUOI (2026-09-28). Le transcriber ne connaît jamais la langue d'un élément avant de le
transcrire : aucun réglage ne la demande, le worker ne la transmet pas, et les moteurs qu'il avait
jusque-là la détectaient seuls (Whisper, Qwen3-ASR, Parakeet). Canary 1B v2, lui, EXIGE sa langue
source — et c'est aussi un traducteur : lui donner la mauvaise ne produit pas d'erreur, il TRADUIT.
Mesuré au premier passage : un extrait français, faute de langue, a reçu la langue du site
(`LANGUAGE_CODE = 'en-us'`) et est ressorti EN ANGLAIS. *Un repli qui devine une langue est une
réponse fausse.*

COMMENT. faster-whisper — le moteur par défaut du transcriber, déjà installé — détecte la langue sur
les 30 premières secondes ; son modèle `tiny` (75 Mo) vit dans le dossier de famille de Whisper.
Sur CPU : aucun détenteur de VRAM de plus, rien que le gouverneur devrait arbitrer.

LE MODÈLE est une ligne du catalogue (`MODEL_KEY`, tâche `language-identification`,
`model_registry._discover_language_identification_models`) : une taille DÉCLARÉE du moteur
Whisper (`whisper_backend.WHISPER_REPOS['tiny']`), installée par la route comme tout dépôt du Hub
et lue sans réseau (2026-11-05 ; du 02 au 05/11, ses fichiers étaient déclarés un à un). Avant le
02/11, `WhisperModel('tiny', download_root=…)` le tirait au premier usage, sans ligne au
catalogue : jamais demandé à la route, jamais désinstallable. La glu qui va écouter le demande
d'abord (`transcriber.workers._language_plan`, `ctx.ensure_model(MODEL_KEY)`).

LE CHARGEMENT est celui de tout modèle (2026-11-06) : la porte de lancement commune
(`backends.manager.backend_instance_for_key`) rend le backend du contrat `language-identification`
qui sert la ligne (`WhisperLanguageBackend`), gardé chargé d'une sonde à l'autre par le cache
commun. Avant, ce module tenait son propre singleton et construisait `WhisperModel` lui-même.
"""
from __future__ import annotations

import logging
from typing import Iterable, Optional, Tuple

from wama.common.backends.whisper_backend import (
    WHISPER_REPOS, whisper_snapshot_root,
)

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
#: Fenêtre d'écoute : celle de Whisper, suffisante pour une langue.
WINDOW_SECONDS = 30

#: La taille que la sonde écoute — sur CPU, 75 Mo.
SIZE = 'tiny'
HF_REPO = WHISPER_REPOS[SIZE]['repo']
MODEL_KEY = f'huggingface:{HF_REPO}'
#: La TÂCHE de la sonde au catalogue (2026-12-14, `ROUTE §10.6` 5.5) : une card désigne son modèle
#: parmi ceux de cette tâche (le select `language_model` du transcriber) ; `MODEL_KEY` reste le
#: modèle d'avant le select, celui qu'écoute un appelant sans card.
TASK = 'language-identification'


def model_folder():
    """La racine du snapshot que lit `WhisperModel` (sous le dossier de famille de Whisper)."""
    return whisper_snapshot_root(SIZE)


def _identifier(model_key: str = None):
    """Le backend qui sert `model_key` (celui de la card ; sans card, `MODEL_KEY`), chargé — par la
    porte commune (`backend_instance_for_key`, puis `load`, idempotent). Un modèle absent LÈVE en
    le disant (`whisper_model_source`)."""
    from wama.common.backends.manager import backend_instance_for_key
    model_key = model_key or MODEL_KEY
    backend = backend_instance_for_key(model_key)
    backend.load(model_key)
    return backend


def detect_spoken_language(audio_16k, supported: Optional[Iterable[str]] = None,
                           model_key: str = None) -> Tuple[str, float]:
    """(code ISO 639-1, probabilité) de la langue parlée dans `audio_16k` (mono float32, 16 kHz).

    `supported` : les langues du moteur appelant. La langue retenue est la PLUS PROBABLE, pas la
    plus probable parmi celles-là — si elle n'en fait pas partie, `ValueError` le dit : proposer
    au moteur la « moins mauvaise » de ses langues lui ferait traduire au lieu de transcrire.
    `model_key` : le modèle de la sonde que la card désigne (`MODEL_KEY` sans card).
    """
    language, probability = _identifier(model_key).identify_language(
        audio=audio_16k[:SAMPLE_RATE * WINDOW_SECONDS])
    logger.info('[spoken_language] %s (p=%.2f)', language, probability)
    if supported is not None and language not in set(supported):
        raise ValueError(f"langue parlée détectée « {language} » (p={probability:.2f}), "
                         "que ce moteur ne transcrit pas")
    return language, float(probability)


# ── Plusieurs langues dans un même audio (2026-09-29) ──────────────────────────────────────
# Question de Fabien : « si les locuteurs changent de langue au cours d'un enregistrement, les
# modèles gèrent-ils l'appariement de la langue au texte ? » — Whisper la décidait UNE fois (30
# premières secondes) pour tout le fichier ; la card n'en gardait qu'UNE, celle du 1er morceau.

#: Probabilité à partir de laquelle une fenêtre compte comme « entendue dans cette langue ».
#: En dessous, la fenêtre est muette ou ambiguë (bruit, rires, parole superposée) : elle ne vote pas.
CONFIDENT_PROBABILITY = 0.7
#: Fenêtres de la sonde : 10 s, la durée d'une phrase — PAS celle de Whisper (30 s). Mesuré le
#: 2026-09-29 sur FLEURS-CS (bascules toutes les 8-15 s) : en fenêtres de 30 s, 40 cards « auto »
#: sur 90 n'entendaient qu'UNE langue — une fenêtre mêlait 2-3 phrases, et le petit modèle y
#: rendait la majoritaire ou une probabilité trop basse pour voter.
PROBE_WINDOW_SECONDS = 10
PROBE_WINDOWS = 24
#: Passage le plus long qu'un moteur transcrit d'un bloc quand l'audio MÊLE les langues : la durée d'une
#: phrase, comme la sonde. Mesuré le 2026-12-29 sur FLEURS-CS, erreur par mot, bloc du moteur (30 s à 30 min)
#: → 10 s : Cohere 0,51 → 0,05, Qwen3-ASR 0,50 → 0,09, Canary 0,66 → 0,11, Parakeet 0,55 → 0,13, Fluid Speech
#: 0,61 → 0,09, Kyutai 0,48 → 0,22. Dans un bloc plus long, le moteur garde une langue et TAIT l'autre.
MIXED_PASS_SECONDS = PROBE_WINDOW_SECONDS


def probe_languages(path, duration_s: float, windows: int = PROBE_WINDOWS,
                    window_s: float = PROBE_WINDOW_SECONDS, decode=None,
                    model_key: str = None) -> list:
    """[(langue, probabilité)] de fenêtres RÉPARTIES sur tout l'audio (pas seulement le début :
    une réunion peut s'ouvrir sur une autre langue que celle qu'elle parle). Modèle `tiny` sur
    CPU — aucune VRAM, quelques secondes. `decode` : la forme de `audio_decode.decode_window`,
    injectable comme dans `speech_activity` — sous une coupe, celui qui lit l'axe de ce que la card
    garde (`kept_window_decoder`, `duration_s` étant alors la durée gardée).
    `model_key` : le modèle de la sonde que la card désigne (`MODEL_KEY` sans card)."""
    if decode is None:
        from wama.common.utils.audio_decode import decode_window as decode
    duration_s = float(duration_s or 0)
    count = max(1, min(windows, int(duration_s // window_s) or 1))
    heard, identifier = [], None
    for i in range(count):
        start = max(0.0, (i + 0.5) * duration_s / count - window_s / 2) if duration_s else 0.0
        audio, _ = decode(path, target_sr=SAMPLE_RATE, start_s=start, duration_s=window_s)
        if audio is None or not len(audio):
            continue
        identifier = identifier or _identifier(model_key)  # chargé à la 1ʳᵉ fenêtre lue, comme avant
        heard.append(identifier.identify_language(audio=audio))
    logger.info('[spoken_language] sonde : %s', heard)
    return heard


#: Une langue n'est « entendue » que si elle gagne au moins autant de fenêtres sûres. Mesuré le
#: 2026-09-29 : en fenêtres de 10 s, UNE fenêtre d'une réunion toute française (`012c_EBPZ`) est
#: sortie « es » avec assurance — elle aurait fait transcrire la réunion en « plusieurs langues ».
#: Le prix, assumé : une seule phrase dans une autre langue ne déclenche pas le mode multilingue.
MIN_WINDOWS_PER_LANGUAGE = 2


def languages_heard(probe: list, min_probability: float = CONFIDENT_PROBABILITY,
                    min_windows: int = MIN_WINDOWS_PER_LANGUAGE) -> list:
    """Les langues que la sonde a entendues avec assurance, la plus fréquente d'abord. Une sonde
    d'une seule fenêtre (audio court) garde sa langue : exiger deux fenêtres l'y ferait taire."""
    from collections import Counter
    votes = Counter(lang for lang, p in probe if p >= min_probability)
    floor = min(min_windows, len(probe)) or 1
    return [lang for lang, count in votes.most_common() if count >= floor]


def language_shares(segments) -> dict:
    """{langue: secondes de parole} — segments objets (`TranscriptionSegment`) ou dicts."""
    shares = {}
    for s in segments or []:
        get = s.get if isinstance(s, dict) else (lambda k, s=s: getattr(s, k, None))
        lang = get('language')
        start, end = get('start_time'), get('end_time')
        if lang and isinstance(start, (int, float)) and isinstance(end, (int, float)):
            shares[lang] = shares.get(lang, 0.0) + max(0.0, end - start)
    return shares


def language_agreement(reference, hypothesis) -> dict:
    """Accord de langue d'une transcription avec sa référence, EN TEMPS.

    `agreement` : part du temps de parole de la référence (segments qui portent une langue) où un
    segment produit la RECOUVRE dans la même langue ; `covered` : part recouverte par un segment
    produit, quelle que soit sa langue. L'écart des deux dit ce qui est mal étiqueté ; ce qui
    manque à `covered`, ce qui n'a pas été transcrit. Segments objets ou dicts.
    """
    def spans(segments):
        out = []
        for s in segments or []:
            get = s.get if isinstance(s, dict) else (lambda k, s=s: getattr(s, k, None))
            start, end = get('start_time'), get('end_time')
            if isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start:
                out.append((float(start), float(end), get('language')))
        return out

    ref = [s for s in spans(reference) if s[2]]
    hyp = spans(hypothesis)
    total = sum(end - start for start, end, _ in ref)
    if not total:
        return {'agreement': None, 'covered': None}
    agree = covered = 0.0
    for r_start, r_end, r_lang in ref:
        for h_start, h_end, h_lang in hyp:
            overlap = min(r_end, h_end) - max(r_start, h_start)
            if overlap > 0:
                covered += overlap
                if h_lang == r_lang:
                    agree += overlap
    return {'agreement': round(min(agree / total, 1.0), 4),
            'covered': round(min(covered / total, 1.0), 4)}


def dominant_language(segments, fallback: str = '') -> str:
    """La langue la plus PARLÉE (en durée) — celle d'une card qui en porte plusieurs."""
    shares = language_shares(segments)
    return max(shares, key=shares.get) if shares else fallback
