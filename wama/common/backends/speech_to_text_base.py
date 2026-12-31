"""
Transcriber Backend Base Classes

Spécialisation MÉTIER (speech-to-text) du contrat de backend COMMUN
`wama.common.backends.base.BaseModelBackend`.

⚠️ Ne PAS re-définir ici un contrat concurrent : jusqu'au 2026-07-29 cette classe héritait
directement d'`ABC`, si bien que les 3 moteurs ASR (whisper, vibevoice, qwen_asr) échappaient à
la déclaration automatique d'empreinte VRAM au gouverneur de ressources — c'est-à-dire au
mécanisme même dont le transcriber avait été l'app de référence. Cf. PROJECT_STATUS §0 (3bis).

Ce qui vient du COMMUN (ne pas dupliquer) : cycle de vie (load/is_loaded/unload/process),
`missing_packages()`/`is_available()`/`pip_install_spec()` dérivés de `REQUIRED_PACKAGES`,
l'enveloppe automatique load/unload qui déclare/libère la VRAM (`__init_subclass__`), et
— depuis le 2026-08-20 — les FLAGS DE CAPACITÉ `supports_*` (+ la borne `timestamp_languages`).
Ce qui est PROPRE au domaine ici : le verbe `transcribe()`, `TranscriptionResult/Segment`
et `max_audio_seconds`.
"""

from abc import abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional
import logging
import re

from wama.common.backends.base import BaseModelBackend

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionSegment:
    """A segment of transcription with speaker and timing info."""
    speaker_id: str
    start_time: float  # seconds
    end_time: float    # seconds
    text: str
    confidence: Optional[float] = None
    # Timing mot-à-mot (si dispo) : liste de {word, start, end, probability}.
    # Alimente la synchro fine onde↔texte et la granularité de la heatmap.
    words: Optional[List[dict]] = None
    # Langue PARLÉE dans ce segment (code ISO 639-1) — un audio peut changer de langue
    # (2026-09-29). Posée par le moteur quand il la sait par passage, sinon par le worker.
    language: Optional[str] = None

    def to_dict(self) -> dict:
        d = {
            'speaker_id': self.speaker_id,
            'start_time': self.start_time,
            'end_time': self.end_time,
            'text': self.text,
            'confidence': self.confidence,
        }
        if self.words:
            d['words'] = self.words
        if self.language:
            d['language'] = self.language
        return d


@dataclass
class TranscriptionResult:
    """Result from a transcription operation."""
    success: bool
    text: str
    language: str = ''
    segments: List[TranscriptionSegment] = field(default_factory=list)
    error: Optional[str] = None
    # Entendu une phrase à la fois parce que l'audio mêle les langues : une durée qui n'est pas la vitesse du
    # moteur (posé par le worker, `_transcribe_maybe_chunked`).
    by_sentence: bool = False

    def to_dict(self) -> dict:
        return {
            'success': self.success,
            'text': self.text,
            'language': self.language,
            'segments': [s.to_dict() for s in self.segments],
            'error': self.error,
        }


#: Longueur maximale d'un segment bâti sur des mots horodatés (2026-10-01) : au-delà, il se
#: recoupe. Venue de NeMo (LinTO ne ponctue pas : 30 s de parole sortaient en UN segment, rien
#: pour la diarisation, l'éditeur ni le SRT), partagée avec Kyutai le jour même — deux moteurs
#: qui rendent des MOTS horodatés sans couper eux-mêmes.
MAX_SEGMENT_SECONDS = 12.0
#: Pause entre deux mots qui ouvre un nouveau segment.
PAUSE_SECONDS = 0.5


#: Écritures sans espace entre les mots (chinois, japonais) : leurs morceaux se recollent tels quels.
_UNSPACED = re.compile(r'[\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]')


def _joined(words: List[dict]) -> str:
    text = ''
    for word in (w['word'] for w in words):
        glued = text and word and _UNSPACED.match(text[-1]) and _UNSPACED.match(word[0])
        text += word if glued or not text else f' {word}'
    return text.strip()


def words_from_pieces(pieces: List[dict], join=''.join) -> List[dict]:
    """Recolle en MOTS les BOUTS de mots horodatés qu'une librairie rend (`{'word', 'start', 'end'}` : « ' person' »,
    « 'ne' »), avant `segments_from_words` : un mot commence à chaque bout précédé d'une espace (ou de `▁`, sa
    marque chez SentencePiece). `join` : ce qui rend le texte d'un mot depuis ses bouts, si la librairie a le sien.
    Donnés tels quels aux segments, ils s'écrivaient « person ne » (Nemotron 3.5 ASR, 2026-12-30)."""
    groups = []
    for piece in pieces:
        if not groups or piece['word'].startswith((' ', '▁')):
            groups.append([])
        groups[-1].append(piece)
    words = [{'word': join([p['word'] for p in group]).replace('▁', ' ').strip(),
              'start': group[0]['start'], 'end': group[-1]['end']} for group in groups]
    return [word for word in words if word['word']]


def segments_from_words(words: List[dict], speaker_id: str = '',
                        max_seconds: float = MAX_SEGMENT_SECONDS,
                        pause_seconds: float = PAUSE_SECONDS,
                        sentence_ends: str = '') -> List[TranscriptionSegment]:
    """Regroupe des mots horodatés (`{'word', 'start', 'end'}`) en segments : un nouveau s'ouvre à
    une pause ≥ `pause_seconds`, quand le segment en cours dépasserait `max_seconds`, ou — si
    `sentence_ends` est donné — après un mot qui finit une phrase. Pour un moteur qui émet ses mots
    avec un retard VARIABLE (Kyutai), l'écart entre deux mots ne mesure pas un silence : c'est sa
    ponctuation qui coupe, la pause n'étant plus qu'un filet large."""
    if not words:
        return []
    groups = [[words[0]]]
    for word in words[1:]:
        current = groups[-1]
        pause = word['start'] - current[-1]['end']
        too_long = word['end'] - current[0]['start'] > max_seconds
        sentence_over = bool(sentence_ends) and current[-1]['word'].endswith(tuple(sentence_ends))
        if pause >= pause_seconds or too_long or sentence_over:
            groups.append([word])
        else:
            current.append(word)
    return [TranscriptionSegment(speaker_id=speaker_id, start_time=group[0]['start'],
                                 end_time=group[-1]['end'],
                                 text=_joined(group), words=group)
            for group in groups]


class SpeechToTextBackend(BaseModelBackend):
    """
    Contrat des moteurs de reconnaissance de parole — spécialisation de `BaseModelBackend`.

    Un nouveau moteur = une sous-classe qui déclare ses `REQUIRED_PACKAGES`, ses capacités,
    et implémente `load()/unload()/transcribe()`. Rien d'autre : l'empreinte VRAM est déclarée
    au gouverneur automatiquement par le contrat commun.
    """

    # Class-level attributes to be overridden by subclasses
    name: str = "base"
    display_name: str = "Base Backend"
    # Descriptif COURT (une ligne) affiché sous le choix du moteur (volet/modale).
    description: str = ""
    # Descriptif LONG (paragraphe) pour l'à-propos / le tooltip détaillé / le catalogue.
    # Vide → on retombe sur `description`.
    description_long: str = ""

    # Feature flags : HÉRITÉS du contrat commun depuis le 2026-08-20 (ils y sont déclarés avec
    # les mêmes défauts `False`). Redéclarés ici jusque-là, ils faisaient croire que « capacité »
    # était une notion STT — or `supports_timestamps`/`supports_streaming` sont des notions de
    # PAROLE (la TTS les a aussi), et le vocabulaire commun listait même `supports_cloning`, qui
    # est purement TTS. Les moteurs concrets (whisper/qwen/vibevoice) continuent de les déclarer :
    # c'est leur rôle. Ne pas les re-poser ici — ce serait rouvrir la divergence.

    #: Le moteur rend, sur demande (`clean_mode`), un texte ÉDITÉ plutôt que verbatim — sans
    #: répétitions ni mots de remplissage. Une notion de TRANSCRIPTION (2026-11-17), donc déclarée
    #: ici, FAUSSE pour tous : c'est ce qui grise le réglage du transcriber pour un modèle qui ne
    #: l'a pas (`cap_from`). Un moteur partagé la dit par MODÈLE (`SUPPORTED_MODELS[…]
    #: ['capabilities']`, lu par `model_capabilities.apply_engine_flags`) : Fluid Speech l'a,
    #: Parakeet, servi par le même moteur, non.
    supports_clean_mode: bool = False

    #: Le réglage que `transcribe` reçoit pour chaque capacité DÉCLARÉE : un moteur qui se dit capable le
    #: lit sous CE nom, sinon le réglage s'offre et ne fait rien. Lu par le contrôle d'un backend proposé
    #: (`backend_proposals.check_source`) — Cohere Transcribe, 2026-12-29 : il lisait `transcript_mode`,
    #: le nom de sa librairie, et ignorait `clean_mode` ; son essai passait.
    READ_WHEN_DECLARED = {'transcribe': {'supports_hotwords': 'hotwords',
                                         'supports_vad_filter': 'vad_filter',
                                         'supports_clean_mode': 'clean_mode'}}

    # Resource requirements
    min_vram_gb: float = 0
    # `recommended_vram_gb` est HÉRITÉ du contrat commun : c'est la valeur de repli que le
    # gouverneur réserve quand la mesure autour de load() n'est pas concluante. Ce repli n'est
    # pas théorique ici — faster-whisper (CTranslate2) alloue HORS de l'allocateur PyTorch, donc
    # `torch.cuda.memory_allocated()` ne bouge pas : c'est la valeur déclarée qui fait foi.

    # Durée audio MAX (secondes) que le moteur traite d'un seul tenant. None = illimité
    # (ex. Whisper, fenêtré). Si un audio dépasse, la couche d'orchestration (workers) le
    # DÉCOUPE automatiquement en morceaux ≤ cette limite et recolle les timestamps. Sert
    # notamment aux moteurs génératifs (VibeVoice ≈ 60 min de budget tokens).
    # ⚠ À DÉCLARER par tout moteur. Une librairie qui découpe elle-même n'est « illimitée » (None) que si
    # elle calcule ses morceaux l'un après l'autre ; passés en UN lot à `generate`, leur mémoire croît
    # avec la durée : déclarer alors la durée pour laquelle `recommended_vram_gb` a été mesuré, 300 à défaut —
    # la garde de la carte ne réserve pas davantage. Le worker découpe au-delà et recolle les temps (mesuré le
    # 2026-12-29, Cohere Transcribe : 5,2 Go pour 5 min, 9,2 pour 26 ; rien ne reste d'un passage à l'autre).
    # ⚠ C'est le POINT DE DÉPART, pas la valeur servie : la durée qui rend le mieux ne se déduit pas (deux modèles
    # à la configuration identique préfèrent 10 et 60 s), WAMA la MESURE pour chaque modèle à son installation
    # (`model_manager/services/engine_tuning.py`, 2026-12-31) et la sert à sa place (`served_passage`). Ne pas la
    # régler à la main ici.
    max_audio_seconds: Optional[float] = None

    #: Silence (s) que le découpage commun pose autour de CHAQUE passage de ce moteur ; 0 = aucun. Certains
    #: modèles perdent les mots collés au bord d'une coupe, d'autres non : la valeur se MESURE par modèle,
    #: avec la durée des passages (`WAMA_QUALITE §9bis`, 2026-12-30 : Parakeet y gagne 5 points d'erreur, LinTO en perd 2, Fluid
    #: Speech n'y est pas sensible). Les temps rendus sont ceux de l'audio, silence déduit.
    passage_silence_seconds: float = 0.0

    # `catalogue_key` et `authorize()` : HÉRITÉS du contrat commun depuis le 2026-10-07 (posés
    # par le gestionnaire pour un modèle DISTANT, `albert:whisper-large-v3`).

    def __init__(self):
        self._loaded = False
        self._current_model = None

    # `is_available()` / `missing_packages()` / `pip_install_spec()` viennent du contrat commun
    # et se déduisent de `REQUIRED_PACKAGES` (find_spec). N'override que si la présence du paquet
    # ne suffit PAS à conclure — ainsi faisait le backend vendorisé de VibeVoice (retiré le
    # 2026-12-16, R304), dont le paquet pip homonyme est un TTS sans rapport : il vérifiait le
    # fichier de modeling ASR.

    @abstractmethod
    def load(self, model_name: str = None) -> bool:
        """
        Load the transcription model into memory.

        Args:
            model_name: Optional model identifier. If None, use default.

        Returns:
            True if loaded successfully, False otherwise.
        """
        pass

    @abstractmethod
    def transcribe(
        self,
        audio_path: str,
        language: str = None,
        hotwords: str = None,
        **kwargs
    ) -> TranscriptionResult:
        """
        Transcribe an audio file.

        Args:
            audio_path: Path to the audio file, at ITS OWN rate (44.1, 48 kHz…) : the engine brings it to
                the rate of its model (`load_audio(path, sampling_rate=…)` of the library, or librosa).
            language: Optional language code (e.g., 'en', 'fr'). Auto-detect if None.
            hotwords: Optional comma-separated list of domain-specific terms.
            **kwargs: What the transcriber passes by name. The settings of a DECLARED capability
                (`READ_WHEN_DECLARED`), to be translated into the engine's own arguments :
                `clean_mode=True` (an edited text, verbatim otherwise), `vad_filter`. The languages, OFFERED
                too : `multilingual=True` (several languages in the audio ; the transcriber then hands
                passes of a sentence at most, `workers._longest_pass`, each to be heard in ITS language,
                `language` being None) and `fallback_language` (what to assume for a pass the engine is
                unsure of). Two more are OFFERED to every engine
                by the transcriber, and ignored by one that cannot honour them :
                `progress_callback(ratio)` and `on_partial(text_so_far)` (2026-12-10, the
                convention of the OCR engines — `ocr_base.run`) : an engine that renders its
                text as the audio goes (Whisper, FrWhisper) hands it, and the card shows it.

        Returns:
            TranscriptionResult with text and optional segments.
        """
        pass

    def process(self, **kwargs) -> TranscriptionResult:
        """Point d'entrée métier générique (contrat commun BaseModelBackend) → délègue à transcribe()."""
        return self.transcribe(**kwargs)

    @abstractmethod
    def unload(self) -> None:
        """
        Unload the model from memory to free resources.
        """
        pass

    @property
    def is_loaded(self) -> bool:
        """Check if a model is currently loaded."""
        return self._loaded

    def get_info(self) -> dict:
        """Get backend information."""
        return {
            'name': self.name,
            'display_name': self.display_name,
            'available': self.is_available(),
            'loaded': self.is_loaded,
            'current_model': self._current_model,
            'supports_diarization': self.supports_diarization,
            'supports_timestamps': self.supports_timestamps,
            'supports_hotwords': self.supports_hotwords,
            'supports_streaming': self.supports_streaming,
            'min_vram_gb': self.min_vram_gb,
            'recommended_vram_gb': self.recommended_vram_gb,
        }


#: Le réglage mesuré de la durée des passages (`engine_tuning.Tuning.key`).
PASS_LENGTH = 'pass-length'


def declared_passage(backend, model_key: str = '') -> tuple:
    """`(durée max d'un passage ou None, silence autour)` que DÉCLARE `backend` (classe ou instance) — pour
    `model_key`, l'entrée de `SUPPORTED_MODELS` d'un moteur qui en sert plusieurs passe devant sa classe."""
    from wama.common.utils.model_capabilities import declared_model
    spec = declared_model(backend if isinstance(backend, type) else type(backend), model_key)
    seconds = spec.get('max_audio_seconds', getattr(backend, 'max_audio_seconds', None))
    silence = spec.get('passage_silence_seconds', getattr(backend, 'passage_silence_seconds', 0.0))
    return seconds, float(silence or 0.0)


def served_passage(backend) -> tuple:
    """`(durée max d'un passage ou None, silence autour)` que WAMA SERT à `backend` : la valeur mesurée pour
    son modèle (`engine_tuning.tuned`), sinon ce qu'il déclare. Le seul lecteur de ces deux réglages au
    moment de transcrire."""
    key = getattr(backend, 'catalogue_key', '')
    if isinstance(key, str) and key:
        from wama.model_manager.services.engine_tuning import tuned
        measured = tuned(key, PASS_LENGTH)
        if measured is not None:
            return measured
    return (getattr(backend, 'max_audio_seconds', None),
            float(getattr(backend, 'passage_silence_seconds', 0.0) or 0.0))
