"""
Transcriber Model Configuration

Centralized configuration for all models used by the Transcriber application.
Uses the centralized AI-models directory structure from settings.py.

Le dépôt de Whisper ne se déclare plus ici : il l'est à côté de son moteur, avec son modèle
d'origine (`common/backends/whisper_backend.WHISPER_REPOS`, 2026-11-05). Les utilitaires du premier jet
(`load_whisper_model` par la librairie `openai-whisper`, `setup_model_environment` qui posait
`WHISPER_CACHE`, `get_model_info`, `list_available_models`, `get_whisper_download_root`,
`DEFAULT_MODEL = 'whisper-base'`) sont RETIRÉS le même jour : aucun appelant (REMOVAL_LEDGER).
"""

from pathlib import Path

from django.conf import settings

from wama.common.backends.whisper_backend import (
    WHISPER_REPOS, whisper_base_model, whisper_folder, whisper_snapshot_root,
)
from wama.common.external_sources import hf_platform_ref

# =============================================================================
# MODEL PATHS CONFIGURATION
# =============================================================================

# Get centralized paths from settings
MODEL_PATHS = getattr(settings, 'MODEL_PATHS', {})

#: Le MODÈLE du débruitage (2026-12-14, `ROUTE §10.6` 5.5) : tiré par sa TÂCHE, comme ceux des
#: process du composer (`composer/utils/model_choice.py`) — le select `denoise_model` (params.py)
#: et la glu (`workers.denoiser`) lisent ces deux noms. Le domaine et l'ordre (DeepFilterNet
#: d'abord, mesuré) sont ceux du restaurateur d'audio commun (`output_formats.AUDIO_ENHANCER_*`),
#: que le converter lit aussi. Ici et non dans `function_specs` : le schéma ne doit pas importer le
#: pipeline, qui lit le schéma (`declared_stales`).
from wama.common.utils.output_formats import (  # noqa: E402
    AUDIO_ENHANCER_RESOLUTION as DENOISE_RESOLUTION)
from wama.common.utils.output_formats import AUDIO_ENHANCER_SPEC  # noqa: E402

DENOISE_TASK = AUDIO_ENHANCER_SPEC['task']
#: La sonde des langues parlées (2026-12-14) : sa tâche, déclarée par la brique commune.
from wama.common.utils.spoken_language import TASK as LANGUAGE_TASK  # noqa: E402

# VibeVoice models directory
VIBEVOICE_DIR = MODEL_PATHS.get('speech', {}).get('vibevoice',
    settings.AI_MODELS_DIR / "models" / "speech" / "vibevoice")

# Qwen3-ASR models directory
QWEN_ASR_DIR = MODEL_PATHS.get('speech', {}).get('qwen_asr',
    settings.AI_MODELS_DIR / "models" / "speech" / "qwen_asr")

# Aligneurs acoustiques (alignement forcé d'un texte repris sur l'audio)
ALIGNMENT_DIR = MODEL_PATHS.get('speech', {}).get('alignment',
    settings.AI_MODELS_DIR / "models" / "speech" / "alignment")

# ASR NVIDIA NeMo — un dossier de famille par modèle (là où l'installeur générique les a rangés)
CANARY_DIR = MODEL_PATHS.get('speech', {}).get('canary',
    settings.AI_MODELS_DIR / "models" / "speech" / "canary-1b-v2")
PARAKEET_DIR = MODEL_PATHS.get('speech', {}).get('parakeet',
    settings.AI_MODELS_DIR / "models" / "speech" / "parakeet-tdt-0.6b-v3")

# Diarisation (la recette pyannote et ses composants)
DIARIZATION_DIR = MODEL_PATHS.get('speech', {}).get('diarization',
    settings.AI_MODELS_DIR / "models" / "speech" / "diarization")

# Ensure directories exist
Path(CANARY_DIR).mkdir(parents=True, exist_ok=True)
Path(PARAKEET_DIR).mkdir(parents=True, exist_ok=True)
VIBEVOICE_DIR.mkdir(parents=True, exist_ok=True)
QWEN_ASR_DIR.mkdir(parents=True, exist_ok=True)
Path(ALIGNMENT_DIR).mkdir(parents=True, exist_ok=True)

# =============================================================================
# MODEL DEFINITIONS
# =============================================================================

# Ce qu'un modèle DÉCLARE pour sa découverte (`model_registry._discover_transcriber_models`, qui
# l'aiguillait sur le PRÉFIXE du nom jusqu'au 2026-12-03) :
#   `dir`     dossier de famille (découverte et installation) ;
#   `type`    sa tâche au catalogue ('speech-to-text' → transcription, 'diarization', 'alignment') ;
#   `name`    nom affiché — absent : le nom du dépôt ; `format` — absent : 'safetensors'.
TRANSCRIBER_MODELS = {
    # UN SEUL moteur Whisper exposé par l'app (backend faster-whisper, modèle large-v3).
    # Les 5 variantes de taille (tiny/base/small/medium/large) étaient des stubs anglais jamais
    # affichés ni sélectionnables (aucun sélecteur de taille dans l'UI/params) — purgées, cf.
    # REMOVAL_LEDGER R10. Clé 'whisper' = nom du moteur backend = clé des stats ETA existantes
    # (`ModelRuntimeStat` : transcriber:whisper).
    # Description ABSENTE ici : la découverte la tire de la CLASSE backend
    # (`WhisperBackend.description`/`description_long`) — source unique = ce qui s'affiche.
    'whisper': {
        'model_id': 'large-v3',
        # Le dépôt que le moteur LIT (CTranslate2, Systran) — le modèle d'origine d'OpenAI voyage
        # avec la ligne (`base_model`, relation `quantized`), posé par la découverte (2026-11-05).
        'platform_ref': hf_platform_ref(WHISPER_REPOS['large-v3']['repo']),
        # Moteur : `faster-whisper` (cf. `WhisperBackend.ENGINE`) — la réimplémentation
        # CTranslate2, PAS la lib `openai-whisper`. C'est le MÊME backend que le Describer
        # consomme via `common/utils/whisper_utils`, avec un modèle différent.
        'engine': 'faster-whisper',
        'type': 'speech-to-text',
        'size_gb': 2.87,
        'dir': whisper_folder(),
        'name': 'Whisper Large-v3',
        'format': 'pt',
        # Là où le moteur LIT le dépôt, une fois installé — et son modèle d'ORIGINE (relation
        # `quantized`), que la ligne porte avec elle.
        'weights_path': whisper_snapshot_root('large-v3'),
        'extra_info': whisper_base_model('large-v3'),
    },
}

# VibeVoice ASR models (Microsoft)
VIBEVOICE_MODELS = {
    'vibevoice-asr': {
        'model_id': 'vibevoice-asr',
        'engine': 'vibevoice',
        'platform_ref': 'huggingface:microsoft/VibeVoice-ASR',
        'type': 'speech-to-text',
        'dir': VIBEVOICE_DIR,
        'name': 'VibeVoice ASR',
        'size_gb': 18,
        'vram_gb': 16,
        # Description ABSENTE : tirée de la CLASSE backend (VibeVoiceBackend) par la découverte
        # — source unique = ce qui s'affiche. (L'ancien stub dupliquait, avec VRAM-in-text.)
        # `supports_*` RETIRÉS le 2026-08-20 : DONNÉES MORTES. La seule boucle qui lit ce dict
        # (model_registry._discover_transcriber_models) n'en consommait que hf_model_id/size_gb/
        # vram_gb/description — jamais ces flags, ni avant ni après leur lecture sur la classe
        # backend. Ils donnaient l'illusion d'une source de vérité de plus.
        'max_audio_minutes': 60,
        'languages': '50+',
    },
}

# Qwen3-ASR models (Alibaba) — context biasing, 52 languages, low VRAM
QWEN_ASR_MODELS = {
    'qwen3-asr-0.6b': {
        'engine': 'transformers',
        'model_id': 'Qwen/Qwen3-ASR-0.6B',
        'platform_ref': 'huggingface:Qwen/Qwen3-ASR-0.6B',
        'type': 'speech-to-text',
        'dir': QWEN_ASR_DIR,
        'size_gb': 1.5,
        'vram_gb': 2,
        # Description PAR-MODÈLE (2 tailles pour un même moteur) — la VRAM vient du catalogue
        # (vram_gb), jamais du texte.
        'description': 'Qwen3-ASR 0.6B — fast, context biasing, 30 languages',
        # `supports_*` retirés — données mortes (cf. VIBEVOICE_MODELS ci-dessus).
        # 30 = `qwen_asr.inference.utils.SUPPORTED_LANGUAGES` (runtime 0.0.6) ; « 52 » était
        # l'annonce de la carte du modèle, que le runtime ne tient pas (2026-09-28).
        'languages': '30',
    },
    'qwen3-asr-1.7b': {
        'engine': 'transformers',
        'model_id': 'Qwen/Qwen3-ASR-1.7B',
        'platform_ref': 'huggingface:Qwen/Qwen3-ASR-1.7B',
        'type': 'speech-to-text',
        'dir': QWEN_ASR_DIR,
        'size_gb': 3.5,
        'vram_gb': 4,
        'description': 'Qwen3-ASR 1.7B — accurate, context biasing, 30 languages',
        # `supports_*` retirés — données mortes (cf. VIBEVOICE_MODELS ci-dessus).
        'languages': '30',
    },
}


# ASR NVIDIA NeMo (2026-09-28) — les DEUX meilleurs du banc Open ASR français parmi les modèles
# ouverts qui tiennent sur la carte (moyenne FLEURS/MCV/MLS : canary 4,79 %, parakeet 5,38 %, contre
# 6,24 % pour Whisper large-v3). Poids = une archive `.nemo` ; moteur `nemo` (`NemoASRBackend`),
# runtime `nemo_toolkit` installé en --no-deps (patch venv n°8). Langues : les 25 européennes
# des deux cartes. `dir` = dossier de famille (découverte + installation).
from wama.common.backends.nemo_asr_backend import NEMO_LANGUAGES  # noqa: E402 — la vérité du moteur
NEMO_ASR_MODELS = {
    'canary-1b-v2': {
        'engine': 'nemo',
        'model_id': 'nvidia/canary-1b-v2',
        'platform_ref': 'huggingface:nvidia/canary-1b-v2',
        'type': 'speech-to-text',
        'size_gb': 6.4,
        'vram_gb': 7.6,
        'dir': CANARY_DIR,
        'format': 'nemo',
        'description': 'Canary 1B v2 (NVIDIA) — 25 European languages, best open model on the French benchmark',
        'languages': list(NEMO_LANGUAGES),
    },
    'parakeet-tdt-0.6b-v3': {
        'engine': 'nemo',
        'model_id': 'nvidia/parakeet-tdt-0.6b-v3',
        'platform_ref': 'huggingface:nvidia/parakeet-tdt-0.6b-v3',
        'type': 'speech-to-text',
        'size_gb': 2.5,
        'vram_gb': 3,
        'dir': PARAKEET_DIR,
        'format': 'nemo',
        'description': 'Parakeet TDT 0.6B v3 (NVIDIA) — very fast, 25 languages, language detected',
        'languages': list(NEMO_LANGUAGES),
    },
}


# Diarisation — pyannote. DÉCLARÉE le 2026-09-04 (décision Fabien) : le modèle tournait
# depuis toujours (32 Mo sur le disque, chargé par `PyannoteDiarizerBackend`) sans exister au
# CATALOGUE — or « le catalogue est la source de vérité ; s'il ment, il trompe l'utilisateur »
# (ROADMAP §5b). Il était donc invisible de la page de gestion, des comptes d'occupation
# disque, de la licence et de la provenance.
#
# ⚠ CE QU'ON CATALOGUE EST LA RECETTE, pas ses poids. Le dépôt `speaker-diarization-3.1` ne
# contient qu'un `config.yaml` (0 octet de poids) qui NOMME ses deux composants ; les poids
# réels sont `segmentation-3.0` (5,7 Mo) et `wespeaker-voxceleb-resnet34-LM` (26 Mo). C'est
# ce que le CODE charge, et ce que l'utilisateur obtient (« diarisation ») — il ne choisit
# jamais entre deux modèles de segmentation. Les cataloguer séparément donnerait deux entrées
# que personne ne sélectionne, et aucune ne s'appellerait « diarisation ».
#
# `composition.components` porte donc les deux dépôts — MÊME champ que MiniMax-Music3 pour ses
# 5 GGUF : « plusieurs dépôts qui n'ont de sens qu'ensemble = UN modèle ». C'est cette
# déclaration que `check_model_layout` consomme pour ne plus les compter comme étrangers
# (jamais une table de noms écrite dans le substrat, cf. `common/utils/model_locations.py`).
DIARIZATION_MODELS = {
    'pyannote-diarization': {
        'model_id': 'pyannote/speaker-diarization-3.1',
        'platform_ref': 'huggingface:pyannote/speaker-diarization-3.1',
        'type': 'diarization',
        'dir': DIARIZATION_DIR,
        'name': 'pyannote 3.1 (diarization)',
        'format': 'pytorch',
        'weights_required': False,      # une RECETTE : ses poids sont ses composants
        'size_gb': 0.032,
        'description': "pyannote 3.1 — diarisation (who speaks, and when)",
        'composition': {
            'components': [
                {'role': 'segmentation', 'repo': 'pyannote/segmentation-3.0',
                 'note': "segmente la parole et les CHEVAUCHEMENTS sur des fenêtres courtes"},
                {'role': 'embedding', 'repo': 'pyannote/wespeaker-voxceleb-resnet34-LM',
                 'note': "empreinte vocale : regroupe les segments d'un même locuteur"},
            ],
            'runtime': {'engine': 'pyannote'},
        },
    },
}

# Alignement forcé (étage B, 2026-09-24) — un texte DÉJÀ écrit reçoit l'heure de ses mots. Ce
# n'est pas un moteur de transcription : sa tâche est `alignment`, il ne remonte donc dans aucun
# sélecteur d'ASR. Ses LANGUES sont celles de son alphabet — c'est par elles que l'appelant le
# choisit au catalogue, avec sa tâche (`common/services/acoustic_alignment.aligner_model` →
# `select_model` ; appelants : la correction du transcriber, l'avatar 3D de l'avatarizer) ;
# un aligneur d'une autre langue s'ajoute ici, sans toucher au code qui les emploie.
ALIGNMENT_MODELS = {
    'wav2vec2-fr-aligner': {
        'engine': 'transformers',
        'model_id': 'jonatasgrosman/wav2vec2-large-xlsr-53-french',
        'platform_ref': 'huggingface:jonatasgrosman/wav2vec2-large-xlsr-53-french',
        'type': 'alignment',
        'dir': ALIGNMENT_DIR,
        'name': 'wav2vec2-large-xlsr-53-french (alignment)',
        'size_gb': 1.26,
        'vram_gb': 2,
        'languages': ['fr'],
    },
}

# Combined models dictionary
TRANSCRIBER_MODELS = {
    **TRANSCRIBER_MODELS,
    **VIBEVOICE_MODELS,
    **QWEN_ASR_MODELS,
    **NEMO_ASR_MODELS,
    **DIARIZATION_MODELS,
    **ALIGNMENT_MODELS,
}
