"""
Composer Model Configuration

AudioCraft models (MusicGen + AudioGen) for music and SFX generation.
"""

import logging
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Model paths (AGENTS.md rule: paths first, then imports)
# ---------------------------------------------------------------------------

MODEL_PATHS = getattr(settings, 'MODEL_PATHS', {})

MUSICGEN_DIR = MODEL_PATHS.get('music', {}).get(
    'musicgen', settings.AI_MODELS_DIR / 'models' / 'music' / 'musicgen'
)
AUDIOGEN_DIR = MODEL_PATHS.get('music', {}).get(
    'audiogen', settings.AI_MODELS_DIR / 'models' / 'music' / 'audiogen'
)
MINIMAX_MUSIC3_DIR = MODEL_PATHS.get('music', {}).get(
    'minimax_music3', settings.AI_MODELS_DIR / 'models' / 'music' / 'MiniMax-Music3'
)

Path(MUSICGEN_DIR).mkdir(parents=True, exist_ok=True)
Path(AUDIOGEN_DIR).mkdir(parents=True, exist_ok=True)
Path(MINIMAX_MUSIC3_DIR).mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Anatomie déclarée (`composition`) — la forme AUDIOCRAFT, pas la forme transformers
# ---------------------------------------------------------------------------
# POURQUOI (2026-09-19, chantier VRAM décision A) : les dépôts `facebook/musicgen-*` et
# `audiogen-medium` portent DEUX formes des mêmes poids — la forme transformers
# (`pytorch_model.bin` ou `model*.safetensors`) et la forme audiocraft (`state_dict.bin` +
# `compression_state_dict.bin`). Sans déclaration, le poids par composant les additionne :
# mesuré, `musicgen-medium` sortait à 11,1 Go de fichiers pour 7,5 Go de modèle réel, et
# `musicgen-small` à 5,4 pour 2,2.
#
# Et c'est la forme AUDIOCRAFT que WAMA charge, la seule : `audiocraft_backend.py:199`
# (`MusicGen.get_pretrained`) et `:244` (`AudioGen.get_pretrained`) — la lib tire
# `compression_state_dict.bin` puis `state_dict.bin` (`audiocraft/models/loaders.py:71` et
# `:87`). Aucun `MusicgenForConditionalGeneration` n'existe dans WAMA : la forme transformers
# n'est JAMAIS touchée. *Deux formes dans un dépôt, une seule chargée — et le dépôt ne dit pas
# laquelle.*
#
# ⚠ Ce que la composition ne dit pas : l'encodeur de texte T5 (`t5-base` pour small, `t5-large`
# pour medium/melody/audiogen) est tiré par transformers dans le cache HF PARTAGÉ, pas dans le
# dépôt du modèle. C'est sa place (doctrine `AGENTS.md §sous-dépendances partagées`), mais il
# pèse dans la VRAM sans figurer ici.


def _audiocraft_composition() -> dict:
    """`composition` d'un modèle AudioCraft — mêmes deux fichiers pour toute la famille.

    Rôles nommés comme ceux de `minimax-music3` (`language_model`, `vocoder`…) : un même
    vocabulaire de rôles à travers le composer, pas un par moteur.
    """
    return {
        'components': [{'role': 'language_model', 'pattern': 'state_dict.bin'},
                       {'role': 'compression_model', 'pattern': 'compression_state_dict.bin'}],
        'runtime': {'engine': 'audiocraft'},
    }


# ---------------------------------------------------------------------------
# Model catalogue
# ---------------------------------------------------------------------------

# `supports_vocals` (2026-11-05) : le modèle CHANTE-t-il des paroles ? Fait de sa carte, DÉCLARÉ pour
# chacun — vrai OU faux — : les capacités d'un modèle se veulent EXHAUSTIVES (décision de Fabien),
# et l'écran ne grise jamais sur une absence (`cap_from` « reads »). MusicGen et AudioGen sont
# instrumentaux ; MiniMax-Music3 chante.
COMPOSER_MODELS = {
    'musicgen-small': {
        'supports_vocals': False,
        'engine': 'audiocraft',
        # Releve 2026-09-19 sur la carte HF : state_dict 0,78 Go + compression 0,22 = 1,0 Go (le depot en porte 5,4).
        'composition': _audiocraft_composition(),
        'platform_ref': 'huggingface:facebook/musicgen-small',
        'audiocraft_name': 'small',
        'type': 'music',
        'vram_gb': 4,
        'description': 'MusicGen Small — fast generation, 300M params',
        'description_long': "MusicGen Small (Meta AudioCraft, 300M): music generation from a text "
                            "prompt, the lightest and fastest version of the family. Lower "
                            "quality — ideal to sketch ideas before a render on Medium.",
        'max_duration': 30,
        'sample_rate': 32000,
        'cache_dir': MUSICGEN_DIR,
        # Estimation de durée (GPU chaud, RTX 4090) :
        # temps_total ≈ duration * gen_factor + overhead_s
        'gen_factor': 0.8,   # secondes de calcul par seconde d'audio
        'overhead_s': 12,    # chargement modèle + encodec
    },
    'musicgen-medium': {
        'supports_vocals': False,
        'engine': 'audiocraft',
        # Releve 2026-09-19 sur la carte HF : state_dict 3,43 Go + compression 0,22 = 3,6 Go (le depot en porte 11,1).
        'composition': _audiocraft_composition(),
        'platform_ref': 'huggingface:facebook/musicgen-medium',
        'audiocraft_name': 'medium',
        'type': 'music',
        'vram_gb': 8,
        'description': 'MusicGen Medium — best quality, 1.5B params',
        'description_long': "MusicGen Medium (Meta AudioCraft, 1.5B): the best quality/resources "
                            "balance of the MusicGen family. Coherent instrumental tracks from a "
                            "text prompt (English — translated automatically beforehand). The "
                            "default choice.",
        'max_duration': 30,
        'sample_rate': 32000,
        'cache_dir': MUSICGEN_DIR,
        'gen_factor': 2.0,
        'overhead_s': 20,
    },
    'musicgen-melody': {
        'supports_vocals': False,
        'engine': 'audiocraft',
        # Releve 2026-09-19 sur la carte HF : state_dict 2,58 Go + compression 0,22 = 2,8 Go (le depot en porte 8,6).
        'composition': _audiocraft_composition(),
        'platform_ref': 'huggingface:facebook/musicgen-melody',
        'audiocraft_name': 'melody',
        'type': 'music',
        # `work_audio` (2026-10-03, décision de Fabien) : il fait un COVER de l'audio fourni — sa mélodie
        # (chroma, batterie et basse retirées par DEMUCS) rejouée dans le style de la description. Le
        # morceau source est un fichier de TRAVAIL, optionnel : il improvise sans.
        'inputs_optional': ['work_audio'],
        'vram_gb': 8,
        'description': 'MusicGen Melody — conditioned on a reference melody',
        'description_long': "MusicGen Melody (Meta AudioCraft): generation guided by a reference "
                            "MELODY (audio file) on top of the prompt — the model follows the "
                            "given melodic line while changing style and instrumentation. To make "
                            "variations on an existing theme.",
        'max_duration': 30,
        'sample_rate': 32000,
        'cache_dir': MUSICGEN_DIR,
        'gen_factor': 2.2,
        'overhead_s': 22,
    },
    'minimax-music3': {
        'supports_vocals': True,
        'platform_ref': 'huggingface:audio-cpp/MiniMax-Music3-GGUF',
        # Discriminateur de MOTEUR (2026-08-27) : 'audiocpp' = binaire audio.cpp en
        # sous-processus (composants GGUF déclarés par le manifeste, AIModel.composition).
        # Les entrées sans 'backend' restent sur AudioCraft — défaut historique.
        'backend': 'audiocpp',
        'type': 'music',
        'vram_gb': 13,
        'description': 'MiniMax-Music3 — full songs with sung lyrics (Q8)',
        'description_long': "MiniMax-Music3 (MiniMax, GGUF Q8 package through audio.cpp): "
                            "generation of full SONGS — sung vocals, lyrics with [verse]/[chorus] "
                            "tags, long structure (up to 5 min). Complements MusicGen (short "
                            "instrumentals). The prompt it expects is rich: overall description "
                            "+ voice + arrangement, and the lyrics in tagged sections; without a "
                            "lyrics tag, the generation turns instrumental.",
        'max_duration': 300,
        'sample_rate': 32000,
        'cache_dir': MINIMAX_MUSIC3_DIR,
        # Estimations PROVISOIRES (aucune mesure locale encore — l'ETA auto-apprenant
        # affinera dès les premières générations, cf. eta_estimator).
        'gen_factor': 6.0,
        'overhead_s': 120,
    },
    'audiogen-medium': {
        'supports_vocals': False,
        'engine': 'audiocraft',
        # Releve 2026-09-19 : state_dict 3,43 Go + compression 0,22 = 3,65 Go, et ce depot ne
        # porte QUE la forme audiocraft — il n'y a rien a ecarter ici. La composition n'y sert
        # donc pas a corriger un poids, mais a dire les deux composants et leur moteur.
        'composition': _audiocraft_composition(),
        'platform_ref': 'huggingface:facebook/audiogen-medium',
        'audiocraft_name': 'facebook/audiogen-medium',
        'type': 'sfx',
        'vram_gb': 16,
        'description': 'AudioGen Medium — sound effects and ambiences, 1.5B params',
        'description_long': "AudioGen Medium (Meta AudioCraft, 1.5B): generation of SOUND EFFECTS "
                            "and ambiences (no music) from a text prompt — footsteps, rain, "
                            "crowds, machines… Complements MusicGen for sound design.",
        'max_duration': 30,
        'sample_rate': 16000,
        'cache_dir': AUDIOGEN_DIR,
        'gen_factor': 2.0,
        'overhead_s': 20,
    },
}

MUSIC_MODELS = {k: v for k, v in COMPOSER_MODELS.items() if v['type'] == 'music'}
SFX_MODELS = {k: v for k, v in COMPOSER_MODELS.items() if v['type'] == 'sfx'}


def clamp_duration(value, model_id=None):
    """Durée bornée par la SOURCE UNIQUE = le schéma `params.py` (via `coerce_params`), plafonnée
    par la capacité `max_duration_s` du modèle si `model_id` est connu — la MÊME capacité que le
    curseur de l'écran lit (`cap_from`, `duration_caps_from_declaration`). Remplace les clamps
    hardcodés `max(10, min(600, …))` (cf. PROJECT_STATUS §21bis). Le cap modèle ne s'applique qu'au
    moment où le vrai modèle est résolu (pas pour les pseudo-modèles `auto-*` ni au dépôt batch).

    `model_id` : clé de catalogue (`composer:musicgen-small`) ou identifiant nu du composer. Un
    modèle d'une autre source (`huggingface:…`) n'a pas de déclaration ici : aucun plafond."""
    from wama.common.utils.model_capabilities import duration_caps_from_declaration
    from wama.common.utils.model_declarations import declaration_for
    from wama.common.utils.param_schema import coerce_params
    from wama.composer.params import PARAMS
    caps = {}
    limit = duration_caps_from_declaration(
        declaration_for(model_id, 'composer') or {} if model_id else {}).get('max_duration_s')
    if limit:
        caps['duration'] = limit
    return coerce_params(PARAMS, {'duration': value}, caps=caps).get('duration', value)


def estimate_seconds(model_id: str, duration: float) -> int:
    """
    Estimate generation time in seconds (warm GPU, RTX 4090).
    Formula: duration * gen_factor + overhead_s
    Note: first-ever run adds ~30-60s for model download.
    """
    cfg = COMPOSER_MODELS.get(model_id, {})
    return max(5, int(duration * cfg.get('gen_factor', 1.5) + cfg.get('overhead_s', 15)))
