"""
NVIDIA NeMo ASR Backend for Transcriber — Canary 1B v2 and Parakeet TDT 0.6B v3.

POURQUOI CES DEUX-LÀ (2026-09-28). Banc Open ASR français (moyenne FLEURS/MCV/MLS, en cache dans
WAMA) : canary-1b-v2 4,79 %, parakeet-tdt-0.6b-v3 5,38 % — les deux meilleurs modèles OUVERTS qui
tiennent sur la carte, devant Qwen3-ASR (5,68 %) et Whisper large-v3 (6,24 %). Leurs poids étaient
installés depuis septembre (une archive `.nemo` chacun) sans aucun moteur pour les exécuter.

RUNTIME MESURÉ : `nemo_toolkit[asr]==3.0.0` épingle des versions qui RÉTROGRADERAIENT des paquets
partagés du venv (lightning 2.6.1 → 2.4.0, protobuf 7 → 6, fsspec — `pip install --dry-run`).
En `--no-deps`, avec ses 28 dépendances NOUVELLES seulement (liste exhaustive ci-dessous), il tourne
avec NOS versions — un seul patch (`apply_patches.py` n°8 : une signature de télémétrie). Preuve
hors venv, sur CPU : parakeet a transcrit un extrait français sans faute, horodaté au mot.

Deux familles, un moteur : Canary est un modèle MULTITÂCHE (AED) qui exige sa langue
(`source_lang`/`target_lang`) ; Parakeet (TDT) détecte la sienne. Les capacités propres à chacun
(langue exigée, durée maximale d'une passe) sont DÉCLARÉES dans `SUPPORTED_MODELS`.
"""

import gc
import logging
from pathlib import Path
from typing import List, Optional

from .speech_to_text_base import (MAX_SEGMENT_SECONDS, SpeechToTextBackend, TranscriptionResult,
                                  TranscriptionSegment, segments_from_words)

from wama.common.external_sources import hf_repo

logger = logging.getLogger(__name__)

DEFAULT_MODEL = 'parakeet-tdt-0.6b-v3'

#: Les 25 langues européennes des deux cartes — la vérité du MOTEUR ; le catalogue du transcriber
#: la lit (`model_config.NEMO_LANGUAGES`) au lieu d'en tenir une copie.
NEMO_LANGUAGES = ('bg', 'hr', 'cs', 'da', 'nl', 'en', 'et', 'fi', 'fr', 'de', 'el', 'hu', 'it',
                  'lv', 'lt', 'mt', 'pl', 'pt', 'ro', 'sk', 'sl', 'es', 'sv', 'ru', 'uk')


class NemoASRBackend(SpeechToTextBackend):
    """Speech-to-text with NVIDIA NeMo (Canary / Parakeet), word-level timestamps included."""

    #: Moteur piloté (contrat commun) — la librairie qui exécute réellement le modèle.
    ENGINE = 'nemo'

    #: Modèles du catalogue servis (clés = `model_id` du catalogue, segment après `transcriber:`).
    #: `settings_key` = dossier de famille dans `MODEL_PATHS['speech']` ; `multitask` = exige sa
    #: langue (Canary) ; `max_audio_seconds` = une passe sûre (Canary est entraîné sur des
    #: segments ≤ 40 s) ; `passage_silence_seconds` = le silence posé autour de chaque passage. Parakeet :
    #: 10 s et 0,25 s de silence, MESURÉS le 2026-12-30 (6 enregistrements français, 4 min chacun, WER
    #: moyen) : 0,717 en passages de 30 s, 0,492 à 10 s, 0,438 à 10 s avec silence ; 600 s le rendaient
    #: presque muet (0,982, 2026-12-16). L'intégration n'y est pour rien — NeMo appelé seul rend la même
    #: erreur, au dixième, sur les mêmes passages : c'était la LONGUEUR que WAMA lui donnait.
    SUPPORTED_MODELS = {
        'canary-1b-v2': {'platform_ref': 'huggingface:nvidia/canary-1b-v2', 'settings_key': 'canary',
                         'multitask': True, 'max_audio_seconds': 30},
        'parakeet-tdt-0.6b-v3': {'platform_ref': 'huggingface:nvidia/parakeet-tdt-0.6b-v3', 'settings_key': 'parakeet',
                                 'multitask': False, 'max_audio_seconds': 10,
                                 'passage_silence_seconds': 0.25},
        # LinTO STT FR FastConformer (Linagora, CC-BY 4.0, 2026-10-01) — installé par la
        # prospection, intégré par la chaîne (rôle `model` : moteur `nemo` prouvé par le `.nemo`).
        # Sans `settings_key` : ses poids se trouvent par sa CLÉ de catalogue (cf.
        # `model_components.installed_snapshot` — déclarer son dossier dans `MODEL_PATHS` le
        # sortirait du balayage générique). Clé = dernier segment de la clé de catalogue, la règle
        # de `backend_for_model`. Français seul. Passe de 30 s (MESURÉ le 2026-10-02, 300 s de
        # SUMM-RE) : entraîné sur des énoncés de 30 s au plus (ses manifestes `…_max30`), il rend la
        # MOITIÉ des mots en une passe de 300 s (712 sur 1 335, WER 54 %) ; en fenêtres de 30 s
        # coupées dans une pause, 948 mots, WER 39 %. Passe de 10 s depuis le 2026-12-30 : WER moyen
        # 0,533 → 0,492 sur 6 enregistrements ; le silence, lui, le dessert (0,514).
        'linagora/linto_stt_fr_fastconformer_pc': {
            'platform_ref': 'huggingface:linagora/linto_stt_fr_fastconformer_pc',
            'model_key': 'huggingface:linagora/linto_stt_fr_fastconformer_pc',
            'multitask': False, 'max_audio_seconds': 10},
        # Fluid Speech Pro (FluidVoice-Labs, CC-BY 4.0, 2026-11-17) — installé par la prospection.
        # Parakeet TDT 0.6B v3 plus UN bloc entre le sous-échantillonnage et la 1ʳᵉ couche
        # Conformer (`frame_cleaner` : sa forme est lue dans l'archive, `cfg.fluid_speech`), et un
        # MODE PROPRE (texte édité, sans répétitions ni mots de remplissage) livré comme un
        # adaptateur de rang faible DANS le même point de contrôle. Le chargement ordinaire de NeMo
        # le refuse (« Unexpected key(s) … encoder.fv_insert ») : `_restore_fluid_speech`.
        # Passe de 600 s, la meilleure des six essayées le 2026-12-30 (WER 0,423 ; 0,445 à 10 s) : son bloc
        # de plus le rend insensible à la longueur, quand Parakeet v3, son modèle de base, s'effondre.
        'FluidVoice-Labs/fluid-speech-pro': {
            'platform_ref': 'huggingface:FluidVoice-Labs/fluid-speech-pro',
            'model_key': 'huggingface:FluidVoice-Labs/fluid-speech-pro',
            'multitask': False, 'max_audio_seconds': 600, 'frame_cleaner': True,
            # Ce que CE modèle sait de plus que son moteur (`model_capabilities.apply_engine_flags`).
            'capabilities': {'supports_clean_mode': True}},
    }
    name = "nemo"
    display_name = "NVIDIA NeMo (Canary / Parakeet / LinTO / Fluid Speech)"
    description = "NVIDIA NeMo — Canary 1B v2 / Parakeet TDT v3, 25 European languages, word timing."
    description_long = (
        "NVIDIA ASR engines: Canary 1B v2 (the most accurate in French among open models, the "
        "language must be given) and Parakeet TDT 0.6B v3 (very fast, language detected). 25 "
        "European languages, native word timestamps. Diarisation through pyannote. ~3–8 GB VRAM."
    )

    supports_diarization = False   # pyannote post-processing in workers.py
    supports_timestamps  = True    # word + segment timestamps from the decoder
    supports_hotwords    = False
    supports_streaming   = False

    #: Borne de la passe AVANT `load()` (le défaut le plus prudent) ; `load()` pose celle du
    #: modèle chargé sur l'instance — c'est elle que lit le découpage commun du worker.
    max_audio_seconds = 30

    REQUIRED_PACKAGES = ['nemo', 'lhotse', 'soundfile', 'librosa']
    #: `--no-deps` OBLIGATOIRE : honorer les pins de nemo_toolkit rétrograderait lightning,
    #: protobuf et fsspec. En contrepartie, la liste est EXHAUSTIVE — les 28 paquets que NeMo
    #: exige et que le venv n'a pas (relevé `pip install --dry-run --report`, 2026-09-28).
    PIP_PACKAGES = [
        'nemo-toolkit==3.0.0', 'lhotse==1.33.0', 'cytoolz==1.1.0', 'intervaltree==3.2.1',
        'nv-one-logger-core==2.3.1', 'overrides==7.7.0', 'StrEnum==0.4.15', 'toml==0.10.2',
        'nv-one-logger-pytorch-lightning-integration==2.3.1',
        'nv-one-logger-training-telemetry==2.3.1', 'toolz==1.1.0', 'webdataset==1.0.2',
        'aistore==1.26.0', 'braceexpand==0.1.7', 'humanize==4.16.0', 'msgspec==0.21.1',
        'tenacity==9.1.4', 'cuda-bindings==13.4.3', 'cuda-pathfinder==1.8.2', 'kaldialign==0.12.0',
        'sacrebleu==2.6.0', 'colorama==0.4.6', 'text-unidecode==1.3', 'wandb==0.30.0',
        'opentelemetry-exporter-http-transport==0.66b0',
        'opentelemetry-exporter-otlp-common==0.66b0', 'whisper_normalizer==0.1.15',
        'indic_numtowords==1.1.0', 'text2num==3.1.0',
    ]
    PIP_NO_DEPS = True

    min_vram_gb         = 3
    recommended_vram_gb = 8

    def __init__(self):
        super().__init__()
        self._model = None
        self._model_id = None
        self._clean_deltas = None      # {nom de tenseur: écart} du mode propre, si le modèle en a un
        self._clean_on = False

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @classmethod
    def model_id_for(cls, model_name: Optional[str]) -> str:
        """Id du catalogue d'une demande (id, ou dépôt HF d'un modèle servi) ; rien → le défaut."""
        if not model_name:
            return DEFAULT_MODEL
        name = str(model_name).split(':', 1)[-1].lower()
        if name in cls.SUPPORTED_MODELS:
            return name
        for model_id, spec in cls.SUPPORTED_MODELS.items():
            if hf_repo(spec['platform_ref']).lower() == name:
                return model_id
        return DEFAULT_MODEL

    @staticmethod
    def _family_dir(settings_key: str) -> Path:
        from django.conf import settings
        return Path(settings.MODEL_PATHS['speech'][settings_key])

    #: En dessous, la langue détectée d'un passage est INCERTAINE : on lui préfère le repli.
    UNSURE_PROBABILITY = 0.5

    @staticmethod
    def _spoken_language(audio, fallback: str = None, model_key: str = None) -> str:
        """Langue PARLÉE, détectée quand l'élément n'en donne pas (`spoken_language`). ⚠ Jamais
        la langue du site : c'était le repli du premier passage, et `LANGUAGE_CODE = 'en-us'` a
        fait TRADUIRE un extrait français en anglais par Canary (2026-09-28).

        `fallback` (2026-09-29) : la langue du passage PRÉCÉDENT, ou celle de la sonde du worker.
        Un passage dont la détection est hors des langues du moteur, ou incertaine, la prend —
        vécu sur FLEURS-CS (#904) : un passage de 30 s détecté « la » (latin, p = 0,40) faisait
        échouer TOUTE la card. Sans repli, le refus d'avant reste (jamais de langue devinée)."""
        from wama.common.utils.spoken_language import detect_spoken_language
        try:
            language, probability = detect_spoken_language(audio, supported=NEMO_LANGUAGES,
                                                           model_key=model_key)
        except Exception as exc:        # hors de ses langues, ou sonde illisible (absente : elle le dit)
            if fallback:
                logger.warning(f"[NeMo] {exc} — langue du repli : {fallback}")
                return fallback
            raise
        if fallback and language != fallback and probability < NemoASRBackend.UNSURE_PROBABILITY:
            logger.info(f"[NeMo] « {language} » incertaine (p={probability:.2f}) — repli : {fallback}")
            return fallback
        return language

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def load(self, model_name: str = None) -> bool:
        """Load a NeMo ASR model — catalogue id or HF id, default parakeet-tdt-0.6b-v3."""
        model_id = self.model_id_for(model_name)
        spec = self.SUPPORTED_MODELS[model_id]
        if self._loaded and self._model_id == model_id:
            logger.info(f"[NeMo] '{model_id}' already loaded — reusing")
            return True
        try:
            if self._model is not None:
                self.unload()
            import torch

            # Levier B de `hf_weights` : l'archive `.nemo` se charge par CHEMIN ; on la tire DANS
            # le dossier de famille (motif : l'archive seule, pas le reste du dépôt).
            if spec.get('settings_key'):
                from wama.common.utils.hf_weights import poids_locaux
                snapshot = Path(poids_locaux(hf_repo(spec['platform_ref']), self._family_dir(spec['settings_key']),
                                             patterns=['*.nemo']))
            else:
                # Modèle installé par la prospection : ses poids se désignent par la CLÉ.
                from wama.common.utils.model_components import installed_snapshot
                snapshot = installed_snapshot(spec['model_key'])
            archive = next(iter(sorted(snapshot.glob('*.nemo'))), None)
            if archive is None:
                raise FileNotFoundError(f"aucune archive .nemo dans {snapshot}")

            import nemo.collections.asr as nemo_asr
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
            logger.info(f"[NeMo] Loading '{model_id}' on {device} from {archive}")
            if spec.get('frame_cleaner'):
                self._model, self._clean_deltas = _restore_fluid_speech(nemo_asr, archive, device)
            else:
                self._model = nemo_asr.models.ASRModel.restore_from(str(archive), map_location=device)
            self._clean_on = False
            self._model.eval()
            self._disable_cuda_graph_decoding()

            self._model_id = model_id
            self._loaded = True
            self._current_model = hf_repo(spec['platform_ref'])   # lu par `catalogue_key_for`
            self.max_audio_seconds = spec['max_audio_seconds']
            self.passage_silence_seconds = spec.get('passage_silence_seconds', 0.0)
            logger.info(f"[NeMo] '{model_id}' loaded ✓ ({type(self._model).__name__})")
            return True
        except Exception as e:
            logger.error(f"[NeMo] Failed to load '{model_id}': {e}", exc_info=True)
            self._model = None
            self._loaded = False
            return False

    def _disable_cuda_graph_decoding(self) -> None:
        """Décodage glouton RNNT/TDT SANS graphes CUDA. Par défaut, NeMo rejoue des graphes CUDA
        capturés sur son propre flux : dans le worker GPU, où d'autres modèles restent RÉSIDENTS
        (le transcriber ne décharge pas entre deux cards), LinTO réutilisé après Kyutai faisait
        « illegal memory access » et corrompait le contexte CUDA — toute la file tombait ensuite
        (campagne du 2026-10-02, trois fois). Avec `CUDA_LAUNCH_BLOCKING=1`, la même séquence
        passait : une course entre flux, pas une mémoire trop petite. Le gain des graphes est
        mince à notre échelle (un fichier à la fois)."""
        try:
            import copy

            from omegaconf import open_dict
            decoding = copy.deepcopy(self._model.cfg.decoding)
            if 'greedy' not in decoding:
                return                                # AED (Canary) : pas de décodeur à graphes
            with open_dict(decoding):
                decoding.greedy.use_cuda_graph_decoder = False
            self._model.change_decoding_strategy(decoding, verbose=False)
            logger.info("[NeMo] décodage sans graphes CUDA")
        except Exception as e:                        # jamais bloquant : le défaut de NeMo reste
            logger.warning(f"[NeMo] graphes CUDA laissés actifs ({e})")

    def unload(self) -> None:
        if self._model is not None:
            logger.info("[NeMo] Unloading model…")
            del self._model
            self._model = None
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
            gc.collect()
            self._loaded = False
            self._model_id = None
            self._current_model = None
            self._clean_deltas, self._clean_on = None, False

    def _set_clean_mode(self, wanted: bool) -> None:
        """Le MODE PROPRE (Fluid Speech) : ses écarts de poids ajoutés au modèle chargé, ou retirés
        — un geste en place, sans recharger, d'une card à l'autre. Un modèle qui n'en a pas
        l'ignore (comme les mots-clés pour un moteur qui ne les lit pas : `workers.py` passe
        le réglage, la capacité au catalogue grise le champ)."""
        wanted = bool(wanted) and bool(self._clean_deltas)
        if wanted == self._clean_on:
            return
        import torch
        state = self._model.state_dict()
        with torch.no_grad():
            for name, delta in self._clean_deltas.items():
                target = state[name]
                change = clean_mode_delta(delta, target)
                target.add_(change if wanted else -change)
        self._clean_on = wanted
        logger.info(f"[NeMo] mode propre {'activé' if wanted else 'retiré'}")

    # ------------------------------------------------------------------
    # Transcription
    # ------------------------------------------------------------------

    def _load_audio(self, audio_path: str):
        """Mono float32 at 16 kHz, whatever the container (m4a/aac/mp3/video): common decoder."""
        from wama.common.utils.audio_decode import decode_audio_at
        return decode_audio_at(audio_path, target_sr=16000)[0]

    @staticmethod
    def _segments_of(hypothesis, duration: float) -> List[TranscriptionSegment]:
        """NeMo stamps → common segments, each with its words ({word, start, end, probability} —
        the same shape as Whisper's). No segment stamps → one segment over the whole chunk."""
        text = (getattr(hypothesis, 'text', '') or '').strip()
        stamps = getattr(hypothesis, 'timestamp', None) or {}
        words = [{'word': w.get('word', ''), 'start': float(w.get('start', 0.0)),
                  'end': float(w.get('end', 0.0)), 'probability': None}
                 for w in (stamps.get('word') or [])]
        segments = []
        for s in stamps.get('segment') or []:
            start, end = float(s.get('start', 0.0)), float(s.get('end', 0.0))
            inside = [w for w in words if start - 0.01 <= w['start'] and w['end'] <= end + 0.01]
            segments.append(TranscriptionSegment(speaker_id='', start_time=start, end_time=end,
                                                 text=(s.get('segment') or '').strip(),
                                                 words=inside or None))
        if not segments and text:
            segments = [TranscriptionSegment(speaker_id='', start_time=0.0,
                                             end_time=round(duration, 2), text=text,
                                             words=words or None)]
        return [part for segment in segments for part in NemoASRBackend._split_long(segment)]

    #: Un segment plus long est recoupé aux pauses de ses mots (2026-10-01). NeMo coupe ses
    #: segments sur la PONCTUATION : LinTO n'en rendait aucune. Le regroupement est COMMUN
    #: (`speech_to_text_base.segments_from_words`, partagé avec Kyutai).
    MAX_SEGMENT_SECONDS = MAX_SEGMENT_SECONDS

    @staticmethod
    def _split_long(segment: TranscriptionSegment) -> List[TranscriptionSegment]:
        words = segment.words or []
        if (segment.end_time - segment.start_time) <= NemoASRBackend.MAX_SEGMENT_SECONDS or not words:
            return [segment]
        return segments_from_words(words, segment.speaker_id, NemoASRBackend.MAX_SEGMENT_SECONDS)

    def transcribe(self, audio_path: str, language: str = None, **kwargs) -> TranscriptionResult:
        """Transcribe one audio file (≤ `max_audio_seconds`; the common chunking cuts longer ones)."""
        if not self._loaded or self._model is None:
            if not self.load():
                return TranscriptionResult(success=False, text='', error="Failed to load NeMo model")
        try:
            self._set_clean_mode(kwargs.get('clean_mode'))
            audio = self._load_audio(audio_path)
            options = {'timestamps': True}
            # Langue : donnée, sinon ENTENDUE — pour Canary qui l'exige, et pour tous parce que
            # le résultat la porte (l'aligneur acoustique est choisi par elle).
            lang = (language or '').split('-')[0].lower() or self._spoken_language(
                audio, fallback=kwargs.get('fallback_language'),
                model_key=kwargs.get('language_model'))
            if self.SUPPORTED_MODELS[self._model_id]['multitask']:
                # Canary : transcription = MÊME langue en entrée et en sortie (sinon il traduit).
                options.update(source_lang=lang, target_lang=lang, pnc='yes')
            hypothesis = self._model.transcribe([audio], **options)[0]
            if isinstance(hypothesis, (list, tuple)):      # certains décodeurs rendent (meilleures, toutes)
                hypothesis = hypothesis[0]
            text = (getattr(hypothesis, 'text', '') or '').strip()
            segments = self._segments_of(hypothesis, len(audio) / 16000)
            logger.info(f"[NeMo] Done — {len(text)} chars, {len(segments)} segment(s)")
            return TranscriptionResult(success=True, text=text, language=lang, segments=segments)
        except Exception as e:
            logger.error(f"[NeMo] Transcription failed: {e}", exc_info=True)
            return TranscriptionResult(success=False, text='', error=str(e))


# ── Fluid Speech : le bloc de plus et le mode propre (2026-11-17) ──────────────────────────────
# Réécrit d'après le chargeur que l'auteur publie dans son dépôt (`fluid_speech.py`, CC-BY 4.0) —
# jamais exécuté depuis le snapshot : le code d'un dépôt n'entre pas dans un processus de WAMA.
#: Préfixe des tenseurs de l'adaptateur du mode propre dans le point de contrôle.
CLEAN_MODE_PREFIX = 'clean_mode.'


def _frame_cleaner(width: int, dim: int, kernel: int):
    """Le bloc résiduel posé sur les trames sous-échantillonnées : LayerNorm, projection,
    convolution temporelle en profondeur, GELU, projection — la forme qu'en donne l'archive."""
    import torch.nn as nn

    class FrameCleaner(nn.Module):
        def __init__(self):
            super().__init__()
            self.ln = nn.LayerNorm(width)
            self.down = nn.Linear(width, dim)
            self.mix = nn.Conv1d(dim, dim, kernel, padding=kernel // 2, groups=dim)
            self.up = nn.Linear(dim, width)

        def forward(self, x):                                     # x : [lot, temps, largeur]
            h = self.down(self.ln(x)).transpose(1, 2)
            return x + self.up(nn.functional.gelu(self.mix(h)).transpose(1, 2))
    return FrameCleaner()


def _clean_mode_deltas(state: dict, adapter: dict, scale: float) -> dict:
    """Les ÉCARTS que le mode propre ajoute au modèle — `{nom du tenseur: écart}`, sur le processeur.
    Ses deux vecteurs d'entrée rejoignent les biais qu'ils rencontrent (le LSTM du décodeur, la
    jointure) ; chaque poids adapté de l'encodeur reçoit `scale · B @ A`, gardé sous sa forme de
    RANG FAIBLE `(B, A, scale)` et calculé à l'application (les écarts pleins de l'encodeur
    pèseraient autant que lui). Tous ADDITIFS : les retirer rend le modèle d'avant (aux arrondis
    du calcul près), d'où un mode qui se pose et se retire par card."""
    adapter = dict(adapter)
    lstm = 'decoder.prediction.dec_rnn.lstm'
    deltas = {f'{lstm}.bias_ih_l0': state[f'{lstm}.weight_ih_l0'] @ adapter.pop('decoder_input'),
              'joint.pred.bias': adapter.pop('joint_hidden')}
    for name in sorted({k.rsplit('.', 1)[0] for k in adapter}):
        key = f'encoder.{name}.weight'
        if key not in state:
            raise KeyError(f"le mode propre adapte {key}, que le modèle n'a pas")
        deltas[key] = (adapter[f'{name}.B'], adapter[f'{name}.A'], scale)
    return deltas


def clean_mode_delta(delta, target):
    """L'écart à ajouter à `target` (même forme, même appareil, même type) : un tenseur tel quel,
    ou `scale · B @ A` d'un adaptateur de rang faible."""
    if isinstance(delta, tuple):
        b, a, scale = delta
        full = scale * (b.to(target.device, target.dtype) @ a.to(target.device, target.dtype))
        return full.view_as(target)
    return delta.to(device=target.device, dtype=target.dtype)


def _restore_fluid_speech(nemo_asr, archive, device: str):
    """`(modèle, écarts du mode propre)` : l'archive restaurée SANS ses clés propres, le bloc posé
    après le sous-échantillonnage, puis TOUS les tenseurs chargés strictement — un tenseur manquant
    ou en trop lève, jamais un modèle qui tourne sans son bloc.

    L'archive n'est lue qu'UNE fois : extraite dans un dossier jetable, que NeMo restaure
    (`model_extracted_dir`) et dont le point de contrôle se relit. Mesuré le 2026-11-17 sur le
    processeur : 250 s de chargement, contre 266 s quand NeMo puis ce chargeur l'extrayaient
    chacun (Parakeet : 143 s) — l'essentiel est la lecture des 2,6 Go à travers `/mnt/d`."""
    import tarfile
    import tempfile

    import torch
    from nemo.core.connectors.save_restore_connector import SaveRestoreConnector
    with tempfile.TemporaryDirectory(prefix='wama_nemo_') as tmp:
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter='data')
        connector = SaveRestoreConnector()
        connector.model_extracted_dir = tmp
        model = nemo_asr.models.ASRModel.restore_from(str(archive), map_location=device, strict=False,
                                                      save_restore_connector=connector)
        checkpoint = next(Path(tmp).rglob('model_weights.ckpt'))
        state = torch.load(checkpoint, map_location='cpu', weights_only=True)
    spec = model.cfg.fluid_speech
    encoder = model.encoder
    encoder.fv_insert = _frame_cleaner(encoder.d_model, int(spec.insert_dim),
                                       int(spec.insert_kernel)).to(next(encoder.parameters()).device)

    def clean_frames(module, args, out):
        if isinstance(out, tuple):
            return (encoder.fv_insert(out[0]),) + tuple(out[1:])
        return encoder.fv_insert(out)
    encoder.pre_encode.register_forward_hook(clean_frames)

    adapter ={k[len(CLEAN_MODE_PREFIX):]: state.pop(k) for k in list(state)
               if k.startswith(CLEAN_MODE_PREFIX)}
    model.load_state_dict(state, strict=True)
    clean = spec.get('clean_mode') if hasattr(spec, 'get') else None
    deltas = (_clean_mode_deltas(state, adapter, float(clean.alpha) / int(clean.rank))
              if adapter and clean is not None else None)
    return model, deltas
