import os, logging, socket, mimetypes, sys, warnings
from pathlib import Path
from dotenv import load_dotenv

# Types MIME audio/vidéo explicites (sinon servis en octet-stream selon l'OS,
# ce qui peut empêcher la lecture <audio>/<video> dans le navigateur — ex. .m4a).
mimetypes.add_type('audio/mp4', '.m4a')
mimetypes.add_type('audio/aac', '.aac')
mimetypes.add_type('audio/ogg', '.ogg')
mimetypes.add_type('audio/flac', '.flac')
mimetypes.add_type('audio/webm', '.weba')
# `.mjs` : un module ES refusé par le contrôle MIME STRICT du navigateur ne se charge pas du
# tout — et Windows ne connaît pas cette extension, donc `runserver` la sert en `text/plain`.
# Mesuré le 2026-09-23 : `talkinghead.mjs` cassé sur le serveur de dev (et lui seul — en
# production whitenoise sert juste), ce qui faisait échouer la garde « console propre » de
# TOUT smoke navigateur : 9/10 gestes au lieu de 10/10, un faux rouge qui coûte une enquête
# à chaque fois. Déclaré ici, comme les types audio ci-dessus : une fois, au démarrage.
mimetypes.add_type('text/javascript', '.mjs')

# Load environment variables from .env file
load_dotenv()

# Fonctionnalités conditionnelles
ENABLE_CELERY = True
APPEND_SLASH = True
ENABLE_LDAP = True
# Éteint par défaut depuis le 2026-11-08 (reste n°2 de l'audit de sécurité, décision de Fabien) :
# il était écrit en dur à True, parce que lui seul faisait servir `/static/` et `/media/` — ce
# que `wama/urls.py` fait désormais quel que soit `DEBUG`. Allumé, il affiche à tout visiteur la
# page d'erreur détaillée (réglages, code, variables). `start_wama_dev.sh` pose `WAMA_DEBUG=1`.
DEBUG = os.environ.get('WAMA_DEBUG', '') == '1'

# Répertoires de base
BASE_DIR = Path(__file__).resolve().parent.parent
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
# Le stockage de Django, qui tient pour PRIS le nom d'une entrée gardée dans un dossier connecté.
STORAGES = {
    'default': {'BACKEND': 'wama.common.utils.media_storage.MediaStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

# Les TESTS n'écrivent JAMAIS dans `media/` : le runner redirige `MEDIA_ROOT` vers un
# dossier jetable de `media_tests/`. Sans cela la suite déposait ses fichiers dans le média
# de production — 1069 relevés le 2026-08-25, jusque dans les dossiers d'utilisateurs réels
# — et les collisions de noms rendaient `test_filename_property` INSTABLE (cf. runners.py).
TEST_RUNNER = 'wama.common.runners.WamaTestRunner'

# =============================================================================
# CENTRALIZED AI MODELS CONFIGURATION
# =============================================================================
# All AI models are stored in AI-models/ at project root, organized by type/task
# This allows multiple applications to share the same models

AI_MODELS_DIR = BASE_DIR / "AI-models"
AI_MODELS_DIR.mkdir(parents=True, exist_ok=True)

# Code TIERS des moteurs vendorises (depots clones, executes en sous-processus : MuseTalk,
# CodeFormer). Meme nature qu'AI-models : jamais importe, volumineux, reconstruit a l'installation,
# gitignore. Declare UNE FOIS ici ; les backends adressent leur moteur par son NOM (`ENGINE`) sous
# cette racine — plus jamais en resolvant un paquet Python pour trouver un dossier (2026-09-07).
BACKEND_VENDOR_DIR = BASE_DIR / "wama" / "common" / "backends" / "vendor"

# PROGRAMMES externes que WAMA s'installe a lui, d'une archive officielle (Blender, 2026-12-26 ; forme
# `archive` d'`install.vendor`). Hors de `wama/` : ce n'est pas du code a lire, et ses milliers de
# fichiers doublaient la duree de tout parcours du code (13 s de plus sur /mnt/d, mesure).
PROGRAMS_DIR = BASE_DIR / "tools" / "programs"

# New centralized model paths (organized by domain, then by model family)
# Structure: models/<domain>/<model_family>/
MODEL_PATHS = {
    # Vision models (detection, segmentation, pose, classification)
    'vision': {
        'root': AI_MODELS_DIR / "models" / "vision",
        # YOLO models (all types: detect, segment, pose, classify, obb)
        'yolo': AI_MODELS_DIR / "models" / "vision" / "yolo",
        # SAM models (Segment Anything Model)
        'sam': AI_MODELS_DIR / "models" / "vision" / "sam",
        # Depth-estimation monoculaire (Apple Depth Pro : métrique + focale estimée) — cf.
        # cam_analyzer §[E]. Choix Depth Pro (vs DA3) : natif transformers + intrinsèque estimé,
        # ce que le re-calage du plan de sol consomme directement (2026-08-05).
        'depth': AI_MODELS_DIR / "models" / "vision" / "depth-pro",
        # ZoeDepth KITTI (MIT) — défaut de la chaîne profondeur depuis le 2026-09-28 : sur les
        # images ENA, forme juste et échelle constante à ancrer, là où Depth Pro rend des
        # cartes aberrantes (banc consigné dans CAM_ANALYZER_CHANGELOG).
        'zoedepth': AI_MODELS_DIR / "models" / "vision" / "zoedepth",
        # Reconstruction image → objet 3D (TripoSR, MIT — ROADMAP §17ter trou 4, 2026-09-13) :
        # `config.yaml` + `model.ckpt` de `stabilityai/TripoSR`, DÉCLARÉS et installés par le pilote
        # `files` (2026-10-18, `TRIPOSR_FILES`). Retenu vs TRELLIS / Hunyuan3D-2 / SF3D parce que
        # SEUL sans extension CUDA à compiler (marching cubes rabattu sur PyMCubes, wheel pip).
        'triposr': AI_MODELS_DIR / "models" / "vision" / "triposr",
        # TRELLIS.2 (2026-12-30) : seize Go de trois dépôts du Hub, l'encodeur DINOv3 compris
        # (`trellis2_backend.TRELLIS2_FILES`, pilote `files`).
        'trellis2': AI_MODELS_DIR / "models" / "vision" / "trellis2",
        # Pixal3D (2026-12-30) : bâti sur TRELLIS.2, ses propres poids (`pixal3d_backend.PIXAL3D_FILES`).
        'pixal3d': AI_MODELS_DIR / "models" / "vision" / "pixal3d",
        # SkinTokens (2026-12-30) : le squelette d'un objet 3D (`skintokens_backend.SKINTOKENS_FILES`).
        'skintokens': AI_MODELS_DIR / "models" / "vision" / "skintokens",
        # MapAnything (2026-12-30) : un lieu en 3D d'après ses photos, poids Apache (`mapanything_backend.MAPANYTHING_FILES`).
        'mapanything': AI_MODELS_DIR / "models" / "vision" / "mapanything",
        # MakeHuman (2026-12-26) : peaux, vêtements, coiffures et formes du visage des personnages 3D,
        # en archives DÉCLARÉES (`mpfb_backend.MAKEHUMAN_FILES`), installées par le pilote `files`.
        'makehuman': AI_MODELS_DIR / "models" / "vision" / "makehuman",
        # DeepFace (face_analyzer) — poids `.h5` téléchargés depuis les GitHub Releases de
        # `serengil/deepface_models` (la lib n'expose AUCUN chemin HuggingFace, vérifié le
        # 2026-09-05). La lib ajoute elle-même `.deepface/weights` sous ce dossier : c'est sa
        # convention, on la subit plutôt que de patcher — `DEEPFACE_HOME` pointe donc ICI.
        'deepface': AI_MODELS_DIR / "models" / "vision" / "deepface",
        # MediaPipe Tasks (face_analyzer) — `face_landmarker.task`, publié par Google sur son
        # serveur de modèles (source `mediapipe_models`), installé par la route (2026-10-11). Il
        # était VERSIONNÉ dans le dossier de l'app et retéléchargé là sans contrôle s'il manquait.
        'mediapipe': AI_MODELS_DIR / "models" / "vision" / "mediapipe",
        # LocateAnything-3B (NVIDIA) — détection open-vocabulary par prompt texte (ROADMAP §17).
        # Le dossier existait depuis le PoC du 2026-07-27 ; il est DÉCLARÉ ici le 2026-09-08,
        # à l'écriture du backend, pour que celui-ci le lise à sa source au lieu de le
        # reconstruire (règle : un CHEMIN vient de `MODEL_PATHS`, jamais d'une convention
        # recopiée dans un backend).
        'locate_anything': AI_MODELS_DIR / "models" / "vision" / "locate-anything",
        # EgoBlur (Meta, Apache-2.0) — détecteurs de plaques et de visages faits pour anonymiser
        # la vidéo embarquée (2026-10-10). Poids TorchScript remis à la main : Meta les distribue
        # derrière un formulaire, aucun dépôt ne les sert. `ego_blur_<lp|face>_gen<N>.jit` ici.
        'egoblur': AI_MODELS_DIR / "models" / "vision" / "egoblur",
        # Détecteurs d'objets `transformers` (RT-DETR…) — dossier de famille, `cache_dir=`.
        'object_detection': AI_MODELS_DIR / "models" / "vision" / "object-detection",
        # LPIPS (distance perceptuelle, 2026-10-14) — un INSTRUMENT de mesure du banc
        # d'agrandissement (`model_manager/services/bench.py`), pas un modèle du catalogue : le
        # paquet `lpips` embarque ses couches linéaires, l'AlexNet de torchvision est INSTALLÉ ICI
        # par le model manager (ligne `pytorch_download:lpips-alexnet`, tâche `quality-metric`, 2026-10-18) —
        # il était tiré par `torch.hub` au premier banc. ⚠ « pas un modèle du catalogue » ci-dessus
        # était vrai jusque-là : il y a désormais sa ligne, que la route installe et désinstalle.
        'lpips': AI_MODELS_DIR / "models" / "vision" / "lpips",
    },
    # Upscaling/Enhancement models (ONNX)
    'upscaling': {
        'root': AI_MODELS_DIR / "models" / "upscaling",
        'onnx': AI_MODELS_DIR / "models" / "upscaling" / "onnx",
    },
    # Speech models (ASR, TTS)
    'speech': {
        'root': AI_MODELS_DIR / "models" / "speech",
        'whisper': AI_MODELS_DIR / "models" / "speech" / "whisper",
        'coqui': AI_MODELS_DIR / "models" / "speech" / "coqui",
        'bark': AI_MODELS_DIR / "models" / "speech" / "bark",
        'higgs': AI_MODELS_DIR / "models" / "speech" / "higgs",
        'qwen_asr': AI_MODELS_DIR / "models" / "speech" / "qwen_asr",
        # ASR NVIDIA NeMo (transcriber, `NemoASRBackend`, 2026-09-28) — les dossiers où les
        # poids étaient DÉJÀ rangés par l'installeur générique ; les déclarer les rend au
        # transcriber (le balayage générique ne couvre que les familles non revendiquées).
        'canary': AI_MODELS_DIR / "models" / "speech" / "canary-1b-v2",
        'parakeet': AI_MODELS_DIR / "models" / "speech" / "parakeet-tdt-0.6b-v3",
        'diarization': AI_MODELS_DIR / "models" / "speech" / "diarization",
        # ⚠ PAS d'entrée pour pyannote community-1 ni pour LinTO (installés par la prospection) :
        # déclarer ici le dossier d'un modèle découvert par le balayage générique l'en SORT (dédup
        # par famille, `model_registry`) — sa ligne de catalogue n'est plus rafraîchie. Leur
        # backend trouve leurs poids par la CLÉ (`model_components.installed_snapshot`). Retiré le
        # 2026-10-01 pour community-1, déclaré la veille.
        # Aligneurs acoustiques (alignement forcé, étage B — `Wav2Vec2AlignerBackend`).
        'alignment': AI_MODELS_DIR / "models" / "speech" / "alignment",
        'resemble_enhance': AI_MODELS_DIR / "models" / "speech" / "resemble-enhance",
        'deepfilternet': AI_MODELS_DIR / "models" / "speech" / "deepfilternet",
        'kokoro': AI_MODELS_DIR / "models" / "speech" / "kokoro",
        # Fin de tour de la conversation vocale (Smart Turn, `common/tts/end_of_turn.py`).
        'smart_turn': AI_MODELS_DIR / "models" / "speech" / "smart-turn",
        # Phonon (Gradium), synthèse vocale sur le processeur (`common/backends/phonon_backend.py`).
        'phonon': AI_MODELS_DIR / "models" / "speech" / "phonon",
    },
    # Lip-sync / face restoration (avatarizer)
    'lipsync': {
        'root': AI_MODELS_DIR / "models" / "lipsync",
        'musetalk': AI_MODELS_DIR / "models" / "lipsync" / "musetalk",
        'codeformer': AI_MODELS_DIR / "models" / "lipsync" / "codeformer",
    },
    # Diffusion models (image/video generation)
    'diffusion': {
        'root': AI_MODELS_DIR / "models" / "diffusion",
        'hunyuan': AI_MODELS_DIR / "models" / "diffusion" / "hunyuan",
        'stable_diffusion': AI_MODELS_DIR / "models" / "diffusion" / "stable-diffusion",
        'cogvideox': AI_MODELS_DIR / "models" / "diffusion" / "cogvideox",
        'ltx': AI_MODELS_DIR / "models" / "diffusion" / "ltx",
        'mochi': AI_MODELS_DIR / "models" / "diffusion" / "mochi",
        'flux': AI_MODELS_DIR / "models" / "diffusion" / "flux",
        # Les poids GGUF d'une précision de FLUX.1-dev (`diffusers_backend.FLUX_GGUF_FILES`,
        # pilote `files`, 2026-11-06) — un fichier, pas un snapshot du Hub : à part de `flux/`.
        'flux_gguf': AI_MODELS_DIR / "models" / "diffusion" / "flux-gguf",
        'logo': AI_MODELS_DIR / "models" / "diffusion" / "logo",
        'qwen_image': AI_MODELS_DIR / "models" / "diffusion" / "qwen-image",
        'flux2_klein': AI_MODELS_DIR / "models" / "diffusion" / "flux2-klein",
        # FastWan 2.2 (servi par le backend Wan, 2026-09-15). Dossier posé tel quel par
        # `install_from_spec` le 2026-09-02 (~23 Go) — déclaré ici plutôt que déplacé.
        'fastwan': AI_MODELS_DIR / "models" / "diffusion" / "FastWan2.2-TI2V-5B-FullAttn-Diffusers",
    },
    # Vision-Language models (BLIP, LLaVA, etc.)
    # VLM (vision-language) — dossier = catégorie ModelType. Clé legacy 'vision_language'
    # conservée en alias pour compat ascendante des appels existants.
    'vlm': {
        'root': AI_MODELS_DIR / "models" / "vlm",
        'blip': AI_MODELS_DIR / "models" / "vlm" / "blip",
    },
    # OCR — modèles OCR/document (docTR). Dossier = catégorie (ex-'reader' = nom d'app). Les
    # modèles installés par la route (olmOCR-2…) se rangent sous `root` par famille ; le dossier
    # d'olmOCR v1, retiré le 2026-10-29 (R190), n'a plus d'entrée.
    'ocr': {
        'root':    AI_MODELS_DIR / "models" / "ocr",
        'doctr':   AI_MODELS_DIR / "models" / "ocr" / "doctr",
    },
    # Music generation models (AudioCraft: MusicGen + AudioGen)
    'music': {
        'root': AI_MODELS_DIR / "models" / "music",
        'musicgen': AI_MODELS_DIR / "models" / "music" / "musicgen",
        'audiogen': AI_MODELS_DIR / "models" / "music" / "audiogen",
        # MiniMax-Music3 (package GGUF audio.cpp, modele MULTI-COMPOSANTS — 2026-08-27).
        # Declarer la famille ici fait aussi sortir ses snapshots du balayage generique
        # du catalogue : l'app composer en devient l'autorite.
        'minimax_music3': AI_MODELS_DIR / "models" / "music" / "MiniMax-Music3",
        # MuScriptor large (audio → MIDI multi-instrument, la « Partition complète » du composer,
        # 2026-10-16) : ses fichiers sont DÉCLARÉS avec leur origine (`muscriptor_backend.
        # MUSCRIPTOR_FILES` — deux du Hub, le point de contrôle de Beat This! depuis le serveur
        # de ses auteurs) et installés par le pilote `files`. Déclarer la famille la sort du
        # balayage générique : la découverte `_discover_midi_extraction_models` en est l'autorité.
        'muscriptor': AI_MODELS_DIR / "models" / "music" / "muscriptor-large",
        # Lecture optique de PARTITION (2026-11-06, tâche `image-to-score`) — copisteria : son
        # modèle d'évidence et ses deux détecteurs de symboles, DÉCLARÉS dans le backend
        # (`copisteria_backend.COPISTERIA_FILES`, Hub à un commit), posés par le pilote `files`. Le
        # code vit à part (route `library` vendorisée) ; on lui passe les chemins de ces fichiers.
        'copisteria': AI_MODELS_DIR / "models" / "music" / "copisteria",
        # SÉPARATION DE SOURCES (2026-11-12, tâche `audio-source-separation`) — Demucs v4 (Meta) :
        # les poids de `htdemucs_6s` et `htdemucs_ft`, DÉCLARÉS dans le backend
        # (`demucs_backend.DEMUCS_FILES`, serveur de poids de Meta) et posés par le pilote `files`.
        'demucs': AI_MODELS_DIR / "models" / "music" / "demucs",
        # Séparation PAR REQUÊTE TEXTE (2026-11-13, même tâche) — SAM Audio (Meta) : `config.json`
        # et `checkpoint.pt` de chaque taille sous son dossier, DÉCLARÉS dans le backend
        # (`sam_audio_backend.SAM_AUDIO_FILES`, Hub à un commit, accès contrôlé) et posés par le
        # pilote `files`. Le code vit à part (route `library` vendorisée, `sam_audio`).
        'sam_audio': AI_MODELS_DIR / "models" / "music" / "sam-audio",
    },
    # Langage naturel hors génération (ModelType.NLP, 2026-10-28) — détecteurs de DONNÉES
    # PERSONNELLES de `common/privacy` (ROADMAP §16.4bis). Fichiers DÉCLARÉS dans leur backend,
    # posés par le pilote `files` ; déclarer la famille la sort du balayage générique.
    'nlp': {
        'root': AI_MODELS_DIR / "models" / "nlp",
        'bardsai_pii': AI_MODELS_DIR / "models" / "nlp" / "eu-pii-anonimization-multilang-v3",
        'gliner2_pii': AI_MODELS_DIR / "models" / "nlp" / "gliner2-privacy-filter-PII-multi",
    },
    # LLM models (reference to Ollama)
    'llm': {
        'root': AI_MODELS_DIR / "models" / "llm",
    },
    # HuggingFace cache (shared)
    'cache': {
        'huggingface': AI_MODELS_DIR / "cache" / "huggingface",
    },
}

# Alias ascendants : clés historiques (nom d'app / nom long) → catégorie canonique.
# Garantit que d'anciennes références MODEL_PATHS['vision_language'/'reader'] fonctionnent
# encore (filet de sécurité le temps de la migration vers les catégories).
MODEL_PATHS['vision_language'] = MODEL_PATHS['vlm']
MODEL_PATHS['reader'] = MODEL_PATHS['ocr']

# Create all model directories
for category in MODEL_PATHS.values():
    for path in category.values():
        path.mkdir(parents=True, exist_ok=True)

# =============================================================================
# LEGACY PATHS (for backward compatibility during migration)
# =============================================================================
# These will be removed after full migration to MODEL_PATHS

# Legacy MODELS_ROOT (deprecated - use MODEL_PATHS['detection']['yolo'])
MODELS_ROOT = AI_MODELS_DIR / "anonymizer" / "models--ultralytics--yolo"

# Legacy per-app paths (deprecated)
LEGACY_MODEL_PATHS = {
    'anonymizer_yolo': AI_MODELS_DIR / "anonymizer" / "models--ultralytics--yolo",
    'anonymizer_sam': AI_MODELS_DIR / "anonymizer" / "models--facebook--sam3",
    'enhancer_onnx': AI_MODELS_DIR / "enhancer" / "onnx",
    'imager_wan': AI_MODELS_DIR / "imager" / "wan",
    'imager_hunyuan': AI_MODELS_DIR / "imager" / "hunyuan",
    'synthesizer_tts': AI_MODELS_DIR / "synthesizer" / "tts",
    'synthesizer_bark': AI_MODELS_DIR / "synthesizer" / "bark",
}

# =============================================================================
# HUGGINGFACE CONFIGURATION
# =============================================================================
# HuggingFace cache - MUST be set before any HF imports

HF_DEFAULT_CACHE = MODEL_PATHS['cache']['huggingface']
os.environ.setdefault('HF_HOME', str(HF_DEFAULT_CACHE))
os.environ.setdefault('HF_HUB_CACHE', str(HF_DEFAULT_CACHE))
os.environ.setdefault('HUGGINGFACE_HUB_CACHE', str(HF_DEFAULT_CACHE))

# DeepFace (face_analyzer) — MÊME SOCLE, MÊME RÈGLE : posé UNE FOIS ici, jamais muté ailleurs.
# DeepFace ne passe pas par HuggingFace : il télécharge ses poids `.h5` en direct et les range
# sous `<DEEPFACE_HOME>/.deepface/weights`. Sans cette ligne, `get_deepface_home()` retombe sur
# `~` — mesuré le 2026-09-05 : **1,1 Go dans `$HOME/.deepface`** (age 514 Mo + gender 512 Mo +
# expression 5,7 Mo), hors d'`AI-models`, hors catalogue, invisible de toute page WAMA.
# `DEEPFACE_HOME` est l'aiguillage prévu PAR la librairie — même idiome que `TTS_HOME` plus bas :
# une variable propre à UNE lib, posée au démarrage, n'a aucun des effets de bord de `HF_HUB_CACHE`
# (qui, lui, emporte tout ce que la lib télécharge ensuite — cf. la règle du AGENTS.md).
os.environ.setdefault('DEEPFACE_HOME', str(MODEL_PATHS['vision']['deepface']))
# docTR — MÊME IDIOME (2026-10-12) : ses poids (OCR, et le classifieur d'ORIENTATION de page qui
# redresse une photo avant tout moteur d'OCR — `ocr_base.upright_image`) vont sous
# `<DOCTR_CACHE_DIR>/models`. Sans cette ligne, la brique d'orientation, appelée hors du moteur
# docTR (qui posait la variable lui-même dans `run()`), les aurait rangés dans `~/.cache/doctr`.
os.environ.setdefault('DOCTR_CACHE_DIR', str(MODEL_PATHS['ocr']['doctr']))
# Coqui (XTTS v2) — MÊME IDIOME (2026-10-31) : la librairie range ses poids sous `<TTS_HOME>/tts`
# (`trainer.io.get_user_data_dir`, qui lit `TTS_HOME` puis `XDG_DATA_HOME`). `coqui_backend.load`
# posait la variable lui-même, pour tout le processus — jamais dans un backend (AGENTS.md). Le
# service de voix, qui n'initialise pas Django, la pose dans son amorce (`common/tts/service.py`).
os.environ.setdefault('TTS_HOME', str(MODEL_PATHS['speech']['coqui']))
os.environ.setdefault('COQUI_TOS_AGREED', '1')
# torch — `torch.cuda.is_available()` par NVML (2026-11-02). Sans elle, ce simple test INITIALISE le
# pilote CUDA ; appelé dans le processus PARENT d'un pool qui forke (worker Celery `default` en
# prefork, gunicorn), il empoisonne les enfants : « Cannot re-initialize CUDA in forked
# subprocess », plafond de l'allocateur non posé (relevé à CHAQUE enfant du worker `default` depuis
# au moins le 31/10, et un « Failed to clear GPU cache » en série le 31/10). Mesuré sur un worker
# prefork jetable : avec la variable, l'enfant initialise CUDA lui-même et le plafond s'applique.
os.environ.setdefault('PYTORCH_NVML_BASED_CUDA_CHECK', '1')
# TensorFlow (DeepFace, FER du face_analyzer) — MÊME IDIOME (2026-11-08) : sans elle, un TensorFlow
# qui voit la carte en prend TOUTE la mémoire à la première opération. Mesuré : 23 579 Mio occupés
# pour 108 Mio utiles. Il la voit dès que PyTorch a été importé avant lui dans le processus (un
# worker de la queue `gpu` qui a déjà servi une tâche PyTorch : `WAMA_MANIFEST_SPEC §7.1`). Avec
# elle, il n'alloue que ce qu'il emploie (expression + âge + genre : ~4,6 Go, qu'il ne rend qu'à la
# fin du processus). Elle n'ACTIVE pas la carte : elle borne ce qui arrive déjà.
os.environ.setdefault('TF_FORCE_GPU_ALLOW_GROWTH', 'true')
# transformers >= 5.27 — MÊME IDIOME (2026-12-29) : par défaut, CHAQUE `from_pretrained` va chercher sur le
# Hub du code d'accélération (`kernels-community/…`), le range hors du catalogue et l'EXÉCUTE — un
# téléchargement au premier usage, que la route interdit. Mesuré sur VibeVoice-ASR : le Hub a répondu
# « 429 Too Many Requests », et un modèle entièrement installé n'a pas chargé. Une librairie s'installe
# par la route ; sans elles, le modèle tourne avec les calculs de torch.
os.environ.setdefault('USE_HUB_KERNELS', 'NO')

# HuggingFace access token — required for gated models (pyannote/speaker-diarization-3.1,
# FLUX.1-schnell…). Generate at https://huggingface.co/settings/tokens (read access), and
# accept each gated model's terms on its page.
#
# UN SEUL DOMICILE, `.env` (`HF_TOKEN`), lu par `load_dotenv()` ci-dessus. Jusqu'au 2026-09-02 le
# jeton ne vivait QUE dans `<HF_HOME>/token` (écrit par `huggingface-cli login` — HF_HOME étant
# redirigé vers AI-models/cache/huggingface, le fichier y dormait sans que personne ne sache
# où) : huggingface_hub le lisait, mais rien d'autre (registre des sources, sonde, workers
# lancés avec un autre HF_HOME). Règle : `.env` d'abord ; à défaut, le fichier historique est
# PROMU en variable d'environnement, pour que TOUS les consommateurs voient la même chose —
# et que la page « Sources externes » dise juste (« clé posée » / « clé absente »).
# huggingface_hub lit `HF_TOKEN` en priorité sur le fichier : promouvoir ne change rien pour
# lui, ça aligne les autres. Le fichier reste toléré, pas recommandé : le déplacer dans `.env`.
if not os.environ.get('HF_TOKEN'):
    _hf_token_file = Path(os.environ['HF_HOME']) / 'token'
    try:
        _hf_token_value = _hf_token_file.read_text(encoding='utf-8').strip()
    except OSError:
        _hf_token_value = ''
    if _hf_token_value:
        os.environ['HF_TOKEN'] = _hf_token_value
HUGGINGFACE_TOKEN = os.environ.get('HF_TOKEN') or None

# Anonymizer media paths
MEDIA_INPUT_URL = '/media/anonymizer/input'
MEDIA_INPUT_ROOT = MEDIA_ROOT / 'anonymizer' / 'input'
MEDIA_OUTPUT_URL = '/media/anonymizer/output'
MEDIA_OUTPUT_ROOT = MEDIA_ROOT / 'anonymizer' / 'output'

# Clé secrète & débogage
# ⚠️ JAMAIS de clé en dur ici (dépôt public). Définir DJANGO_SECRET_KEY dans .env (non commité).
# Le fallback ci-dessous est un placeholder DEV UNIQUEMENT — invalide pour la prod.
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-dev-only-CHANGE-ME-set-DJANGO_SECRET_KEY-in-.env',
)
# Clés de repli : permettent une rotation de SECRET_KEY SANS invalider les sessions
# ni les jetons signés (Django ≥ 3.1). La commande `rotate_secrets` y déplace
# automatiquement l'ancienne clé. Format env : clés séparées par espaces/virgules.
SECRET_KEY_FALLBACKS = os.environ.get('DJANGO_SECRET_KEY_FALLBACKS', '').replace(',', ' ').split()
ALLOWED_HOSTS = ['*']

# Allow same-origin framing (needed for PDF embed preview in Chrome)
# DENY (Django default) blocks even same-origin iframes/embed used by Chrome's PDF viewer
X_FRAME_OPTIONS = 'SAMEORIGIN'

# Nom d'hôte machine
try:
    HOSTNAME = socket.gethostname()
except:
    HOSTNAME = 'localhost'

# Base de données
def _resolve_db_host():
    """
    Hôte de la base — UNE SEULE base fait foi : celle de WSL2, qui sert l'application.

    Le piège historique : `HOST` valait `127.0.0.1` pour tout le monde, or `127.0.0.1` ne
    désigne pas la même machine des deux côtés. Sous WSL2 → le Postgres de WSL2 (le bon) ;
    depuis PowerShell → le service `postgresql-x64-17` de Windows, une base DIFFÉRENTE. Un
    `manage.py migrate` lancé depuis Windows semblait réussir tout en migrant une base que
    personne n'utilise, sans le moindre signal (constaté 2026-07-30).

    Sous Windows on résout donc dynamiquement l'IP de WSL2 (`wsl.exe hostname -I`) plutôt que
    de la figer : elle change à chaque redémarrage de WSL. `WAMA_DB_HOST` reste prioritaire et
    court-circuite tout ; en cas d'échec on retombe sur `127.0.0.1` avec un avertissement
    explicite, jamais en silence. `.env` étant PARTAGÉ par les deux côtés, il ne peut pas
    porter cette valeur — d'où la résolution ici.
    """
    explicit = os.environ.get('WAMA_DB_HOST')
    if sys.platform != 'win32':
        return explicit or '127.0.0.1'          # sous WSL2/Linux : la base locale EST la bonne
    # Sous Windows, une adresse de BOUCLAGE ne peut pas désigner la base de l'application :
    # celle-ci vit dans WSL2. Or `.env` (PARTAGÉ par les deux côtés) pose `WAMA_DB_HOST=127.0.0.1`,
    # valeur juste sous WSL2 et trompeuse ici — c'est ce qui rendait la garde inopérante à sa
    # première écriture. Un hôte explicite NON loopback reste prioritaire (base distante, CI…).
    if explicit and explicit.lower() not in ('127.0.0.1', 'localhost', '::1', '0.0.0.0'):
        return explicit
    try:
        import subprocess
        out = subprocess.run(['wsl.exe', '-e', 'hostname', '-I'],
                             capture_output=True, text=True, timeout=15)
        ip = (out.stdout or '').strip().split()
        if ip:
            return ip[0]
        raise RuntimeError('wsl.exe hostname -I sans réponse')
    except Exception as e:
        import warnings
        warnings.warn(
            f"[WAMA] IP de WSL2 non résolue ({e}) — repli sur 127.0.0.1, soit la base "
            f"POSTGRES DE WINDOWS, qui n'est PAS celle de l'application. Poser WAMA_DB_HOST "
            f"pour lever l'ambiguïté.", RuntimeWarning)
        return '127.0.0.1'


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get('WAMA_DB_NAME', 'wama_db'),
        "USER": os.environ.get('WAMA_DB_USER', 'wama_user'),
        "PASSWORD": os.environ.get('WAMA_DB_PASSWORD', ''),
        "HOST": _resolve_db_host(),
        "PORT": os.environ.get('WAMA_DB_PORT', '5432'),
    }
}

# Configuration du cache (Redis partagé entre workers Gunicorn)
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': 'redis://127.0.0.1:6379/1',
        'OPTIONS': {
            'db': 1,  # DB1 pour le cache (DB0 pour Celery)
        }
    }
}

# Tests : cache SÉPARÉ, en mémoire du process (2026-09-15). Les tests écrivaient dans le VRAI
# cache Redis — mesuré : des clés de réglages pour 217 comptes de test (pk 114 à 43 902), dont
# les identifiants recouvrent ceux des comptes réels. Depuis que `user_settings` lit le cache
# DEVANT la base, un test pouvait masquer le réglage d'un vrai compte pendant 30 jours.
from wama.common.services.runtime_side import running_tests as _running_tests
from wama.common.services.runtime_side import tasks_dispatched as _tasks_dispatched
WAMA_RUNNING_TESTS = _running_tests()

# Tâches Celery : seul un processus WSL hors tests atteint le VRAI broker (règle de Fabien,
# 2026-09-29 — `common/services/runtime_side.py`). Les tests (où qu'ils tournent) et tout processus
# Windows gardent leurs envois EN MÉMOIRE : jusque-là, un test lancé depuis WSL envoyait ses tâches
# aux workers de production (salves de `refresh_registry` des 27-28/09), et un `manage.py` Windows
# remplissait un Redis que personne ne lit. Garde : `common/tests/tests_runtime_side.py`.
WAMA_TASKS_DISPATCHED = _tasks_dispatched()

# Le CACHE suit la même règle (2026-09-29) : un `manage.py` Windows hors tests écrivait son cache
# dans le Redis WINDOWS (db1, clés `user_N_*`) — un autre serveur que celui de WSL, que WAMA ne lit
# pas. Hors du côté autorisé, cache en mémoire du process, comme les tests.
if WAMA_RUNNING_TESTS or not WAMA_TASKS_DISPATCHED:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

# Configuration LDAP
if ENABLE_LDAP:
    import ldap
    from django_auth_ldap.config import LDAPSearch

    # Serveur CANONIQUE Univ Gustave Eiffel (surchargeable par env). L'ancien
    # ldap-eiffel.ifsttar.fr répond encore mais semble une réplique OBSOLÈTE (2026-07-02 :
    # 6458 entrées vs 5618 sur le canonique ; comptes/mots de passe récents non synchronisés
    # → « mauvais login » pour les nouveaux arrivants alors que le flux WAMA était sain).
    AUTH_LDAP_SERVER_URI = os.environ.get('WAMA_LDAP_URI', 'ldap://ldap.univ-eiffel.fr')
    AUTH_LDAP_USER_SEARCH = LDAPSearch(
        'ou=people,dc=univ-eiffel,dc=fr',
        ldap.SCOPE_SUBTREE,
        '(uid=%(user)s)',
    )
    AUTH_LDAP_USER_ATTR_MAP = {
        "first_name": "givenName",
        "last_name": "sn",
        "email": "mail",
    }
    # Attributs SUPANN/eduPerson à RÉCUPÉRER en plus (appartenance organisationnelle → profil,
    # appliqués par wama/accounts/ldap.py au login). Sans cette liste, django_auth_ldap ne
    # ramène que les attributs de USER_ATTR_MAP.
    AUTH_LDAP_USER_ATTRLIST = [
        'givenName', 'sn', 'mail', 'uid',
        'supannEtablissement', 'supannEntiteAffectationPrincipale',
        'eduPersonPrimaryAffiliation', 'eduPersonAffiliation',
        'l', 'buildingName', 'roomNumber',    # le lieu de travail — `accounts.ldap.ORG_ATTRIBUTES`
    ]
    # Unités SUIVIES par le rapprochement quotidien des comptes (`accounts.directory.reconcile`) :
    # codes exacts séparés par « ; ». Propres à l'instance — dans son environnement, jamais ici.
    WAMA_DIRECTORY_FOLLOWED_UNITS = [code.strip() for code in os.environ.get(
        'WAMA_DIRECTORY_FOLLOWED_UNITS', '').split(';') if code.strip()]
    # Base des STRUCTURES (SUPANN) pour résoudre noms + hiérarchie institut→…→équipe
    # (`accounts/directory.py`, `sync_org_units`). Standard SUPANN ; surchargeable par env.
    LDAP_STRUCTURES_BASE_DN = os.environ.get(
        'WAMA_LDAP_STRUCTURES_DN', 'ou=structures,dc=univ-eiffel,dc=fr')
    AUTH_LDAP_ALWAYS_UPDATE_USER = True
    AUTHENTICATION_BACKENDS = [
        # EN TÊTE : le frein de connexion, lu par toute surface (2026-11-06, `moderation.py`).
        'wama.accounts.ldap_backend.LoginBrakeBackend',
        'wama.accounts.ldap_backend.WamaLDAPBackend',  # LDAP + modération 1re connexion
        'django.contrib.auth.backends.ModelBackend',
    ]
    LOGGING = {
        'version': 1,
        'disable_existing_loggers': False,
        'handlers': {
            'console': {
                'level': 'DEBUG',
                'class': 'logging.StreamHandler',
            },
        },
        'loggers': {
            'django_auth_ldap': {
                'level': 'DEBUG',
                'handlers': ['console'],
                'propagate': True,
            },
        },
    }
else:
    AUTHENTICATION_BACKENDS = [
        # EN TÊTE : le frein de connexion, lu par toute surface (2026-11-06, `moderation.py`).
        'wama.accounts.ldap_backend.LoginBrakeBackend',
        'wama.accounts.ldap_backend.WamaLDAPBackend',  # LDAP + modération 1re connexion
        'django.contrib.auth.backends.ModelBackend',
    ]

# Applications
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    "django_celery_results",
    "django_celery_beat",
    'django_wysiwyg',
    'wama.common',       # Composants communs à toutes les apps
    'wama.accounts',
    'wama.anonymizer',
    'wama.describer',    # AI Content Description
    'wama.enhancer',     # AI Image/Video Upscaling
    'wama.filemanager',  # File browser sidebar
    'wama.imager',
    'wama.synthesizer',
    'wama.transcriber',
    'wama.avatarizer',
    'wama.model_manager',  # AI Models Manager
    'wama.media_library',  # Médiathèque centralisée
    'wama.composer',       # Music & SFX generation (AudioCraft)
    'wama.reader',         # OCR Document — imprimé + manuscrit
    'wama.converter',      # Format Converter (image / video / audio)
    'wama.studio',         # Studio - méta-app (orchestration de pipelines)
    # Passerelle de canaux conversationnels (Tchap/Matrix, Discord) — ROADMAP §19.
    # App TECHNIQUE : délibérément HORS APP_CATALOG (la grille ne note que le catalogue ;
    # l'y inscrire l'afficherait à 0/72 sur des critères média qui ne la concernent pas).
    # ⚠ pas nommée « channels » : ce nom est celui de Django Channels et son label par
    # défaut rendrait ce paquet impossible à installer plus tard.
    'wama.gateway',
    # WAMA Data — le monde des DONNÉES (racine du dépôt, à côté de wama/ et wama_lab/).
    # Sorti de `wama/common/data/` le 2026-08-22 : un monde n'est pas un sous-dossier du substrat
    # (doctrine des MONDES, docs/construction/mondes/WAMA_VISION_COMPLET.md §Les quatre mondes). Son `ready()` déclare ses fonctions au
    # catalogue commun, resté dans `wama/common/catalog/` parce qu'il est la glu INTER-mondes.
    'wama_data',
    # WAMA Lab - Experimental/Research applications
    'wama_lab.face_analyzer',
    'wama_lab.cam_analyzer',
    # REST API
    'rest_framework',
    'rest_framework.authtoken',
]

# ── Bac à sable d'apps (route §10.3 marche S) : jumelles régénérées `<app>_NN` ──────────
# Registre `wama/sandbox_apps.json` (gitignoré), écrit UNIQUEMENT par `manage.py app_sandbox`.
# Le helper est PUR (json/pathlib) — importable ici sans effet de bord ; garde anti-orphelin
# incluse (une entrée sans package ne casse pas le boot).
try:
    from wama.common.sandbox import sandbox_installed_apps
    INSTALLED_APPS += sandbox_installed_apps()
except Exception:
    pass

# Django REST Framework
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.TokenAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
}

# Middleware
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'wama.common.middleware.SecureCookiesOnHttpsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # Une page qui se lit ne repose pas deux fois la même question à la base (2026-12-25).
    'wama.common.middleware.RequestMemoMiddleware',
    # Ce qu'une requête lit de protégé borne les modèles qu'elle appelle (`ROADMAP §16.4bis`, 2026-12-29).
    'wama.common.middleware.ProtectionScopeMiddleware',
    # Permissions d'app (défense en profondeur) — après auth/messages (request.user requis).
    'wama.accounts.middleware.AppAccessMiddleware',
    # Une démonstration rejouée (`?demo=`, 2026-12-27) : sa file, et aucune écriture partie d'elle.
    'wama.common.services.demo_replay.DemoReplayMiddleware',
    # Un réglage illisible se refuse en le disant (400), quelle que soit la vue qui l'a reçu.
    'wama.common.middleware.SettingsRefusedMiddleware',
    # Un geste allé à la version de la personne (mode « Modification », 2026-12-28) : la réponse le dit.
    'wama.common.middleware.OwnVersionMiddleware',
    # Captation générique des gestes (telecharge/supprime/relance) vers RunOutcome — évite ~30
    # retouches par app et les trous silencieux quand une app est ajoutée (WAMA_MEMORY.md §7bis).
    # EN DERNIER : il lit `resolver_match` et le code de statut, donc il doit voir la réponse
    # finale, après les middlewares qui peuvent la remplacer (permissions d'app incluses).
    'wama.common.middleware.RunOutcomeCaptureMiddleware',
]

ROOT_URLCONF = 'wama.urls'

# ── Email (notifications utilisateur) ──────────────────────────────────────
# Pilotable par variables d'env (SMTP UGE en prod). En DEBUG sans SMTP → console.
import os as _os
EMAIL_HOST = _os.environ.get('WAMA_EMAIL_HOST', '')
EMAIL_PORT = int(_os.environ.get('WAMA_EMAIL_PORT', '587'))
EMAIL_HOST_USER = _os.environ.get('WAMA_EMAIL_USER', '')
EMAIL_HOST_PASSWORD = _os.environ.get('WAMA_EMAIL_PASSWORD', '')
EMAIL_USE_TLS = _os.environ.get('WAMA_EMAIL_USE_TLS', '1') == '1'
# SSL IMPLICITE (port 465, ex. partage.univ-eiffel.fr) — exclusif de STARTTLS (port 587) : Django
# refuse les deux à la fois. Poser WAMA_EMAIL_USE_SSL=1 éteint donc TLS.
EMAIL_USE_SSL = _os.environ.get('WAMA_EMAIL_USE_SSL', '0') == '1'
if EMAIL_USE_SSL:
    EMAIL_USE_TLS = False
# Expéditeur PROPRE à WAMA (Fabien, 2026-09-26) : `no-reply@univ-eiffel.fr` est partagé par
# d'autres services de l'université — un mail de WAMA doit se reconnaître comme tel.
DEFAULT_FROM_EMAIL = _os.environ.get('WAMA_EMAIL_FROM', 'WAMA <wama-noreply@univ-eiffel.fr>')

# Partages réseau (dossiers distants du gestionnaire de fichiers) — valeurs DE SITE, donc en
# `.env`, jamais en dur : suffixes essayés pour un nom de serveur court (WSL2 n'a aucun
# domaine de recherche) et domaine d'annuaire appliqué quand l'utilisateur n'en saisit pas.
WAMA_SMB_DNS_SUFFIXES = [s.strip().strip('.') for s in
                         os.environ.get('WAMA_SMB_DNS_SUFFIXES', '').split(',') if s.strip()]
WAMA_SMB_DEFAULT_DOMAIN = os.environ.get('WAMA_SMB_DEFAULT_DOMAIN', '').strip()

# Journal des connexions : durée de conservation en jours (six mois — recommandation CNIL :
# six mois à un an pour ce type de trace ; décision de Fabien, 2026-10-05).
WAMA_ACCESS_LOG_RETENTION_DAYS = int(os.environ.get('WAMA_ACCESS_LOG_RETENTION_DAYS', '183'))

# Modération des nouveaux comptes (login LDAP = toute l'université → gate).
WAMA_MODERATE_NEW_USERS = os.environ.get('WAMA_MODERATE_NEW_USERS', '1') == '1'
WAMA_MODERATOR_EMAILS = [e for e in os.environ.get('WAMA_MODERATOR_EMAILS', '').split(',') if e.strip()]
# Adresses FONCTIONNELLES du staff (2026-09-26, décision de Fabien : alias wama-admin@ / wama-dev@).
# Vides → repli sur l'adresse de chaque compte du niveau concerné (`notifications.staff_emails`).
WAMA_ADMIN_EMAILS = [e.strip() for e in os.environ.get('WAMA_ADMIN_EMAILS', '').split(',') if e.strip()]
WAMA_DEV_EMAILS = [e.strip() for e in os.environ.get('WAMA_DEV_EMAILS', '').split(',') if e.strip()]
# Adresse de RÉPONSE de tous les mails (l'expéditeur est un no-reply) ; vide → pas de Reply-To.
WAMA_SUPPORT_EMAIL = os.environ.get('WAMA_SUPPORT_EMAIL', '').strip()
if EMAIL_HOST:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
else:
    # Pas de SMTP configuré → console (dev) pour ne jamais bloquer.
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# Templates
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'wama' / 'templates',
            BASE_DIR / 'wama' / 'anonymizer' / 'templates',
            BASE_DIR / 'wama' / 'accounts' / 'templates',
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'wama.accounts.views.login_form',
                'wama.accounts.context_processors.user_role',
                # Volet droit DÉCLARATIF : fournit le dict complet par défaut (les trois
                # sections), qu'une vue remplace pour en retirer. Sans ce processor, une page
                # sans déclaration masquerait tout — cf. wama/common/utils/volet.py.
                'wama.common.context_processors.volet_defaut',
                # Avatar de l'assistant sur TOUTE page (conteneur dans base.html) : préférence
                # durable lue ici, rendue en data-* — cf. common/_assistant_avatar.html.
                'wama.common.context_processors.assistant_avatar',
                # Badge des notifications DANS WAMA (en-tête) — WAMA_COLLABORATION §2.3.
                'wama.common.context_processors.unread_notifications',
                # THÈME de la page (`common/themes.py`), posé sur <html> par base.html.
                'wama.common.context_processors.theme',
                # Adresse PUBLIQUE de l'instance (`WAMA_PUBLIC_URL`), pour la capture caméra/micro.
                'wama.common.context_processors.public_address',
                'wama.common.context_processors.demo_replay',
            ],
        },
    },
]

WSGI_APPLICATION = 'wama.wsgi.application'

# Validation des mots de passe
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalisation
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Europe/Paris'
USE_I18N = True
USE_L10N = True
USE_TZ = True

# Authentication
LOGIN_URL = '/'  # Rediriger vers la page d'accueil au lieu de /accounts/login/
LOGIN_REDIRECT_URL = '/anonymizer/'  # Après login, aller vers Anonymizer

# ⚠ UNE SAISIE FAUTIVE NE DOIT PAS EMPÊCHER WAMA DE DÉMARRER (durci le 31/08 en
# revérification). Un `int()` nu tue l'IMPORT des settings : le site ne démarre plus, et la
# trace ne nomme pas la variable fautive. Or ces valeurs se saisissent à la main dans `.env`,
# souvent à distance. On dégrade vers le défaut EN LE DISANT, plutôt que de tomber.
# ⚠ Défini AVANT ses appelants : la 1ʳᵉ version le posait 20 lignes plus bas, ce qui levait
# un `NameError` à l'import — un défaut qu'aucun test unitaire n'aurait vu (les settings sont
# déjà chargés quand un test tourne), seulement `manage.py check`.
def _entier_env(nom: str, defaut: int = 0) -> int:
    """Entier lu de l'environnement ; valeur invalide → défaut + avertissement."""
    brut = (os.environ.get(nom, '') or '').strip()
    if not brut:
        return defaut
    try:
        return int(brut)
    except ValueError:
        warnings.warn(f"{nom}={brut!r} n'est pas un entier — valeur ignorée "
                      f"(défaut {defaut}).", RuntimeWarning)
        return defaut


# Session configuration
#: Durée de vie historique d'une session WAMA quand l'auto-déconnexion est désactivée.
SESSION_AGE_PAR_DEFAUT = 86400 * 7  # 7 jours (en secondes)


def _politique_session_inactivite(minutes: int):
    """
    (SESSION_COOKIE_AGE, SESSION_SAVE_EVERY_REQUEST) pour N minutes d'INACTIVITÉ.

    `0` (défaut) rend EXACTEMENT la politique historique — 7 jours, sans renouvellement.
    C'est ce qui permet de livrer le mécanisme sans changer le comportement : il ne
    s'active qu'en posant une valeur, et il se désactive en la retirant.

    Au-delà de 0, l'expiration devient **GLISSANTE** et non absolue : `SESSION_COOKIE_AGE`
    borne l'inactivité, et `SESSION_SAVE_EVERY_REQUEST` repousse l'échéance à chaque
    requête. C'est la sémantique voulue par « auto-déconnexion » — une session ABANDONNÉE
    meurt, un utilisateur actif n'est jamais interrompu au milieu d'un travail.

    Fonction plutôt qu'un `if` en ligne pour qu'elle soit TESTABLE : le seul défaut qui
    compte ici est « la valeur par défaut a changé quelque chose », et il ne se voit pas à
    la lecture (cf. `accounts/tests/tests_session_policy.py`).
    """
    if minutes and minutes > 0:
        return minutes * 60, True
    return SESSION_AGE_PAR_DEFAUT, False


#: Minutes d'inactivité avant déconnexion automatique. **0 = désactivé** (défaut assumé :
#: WAMA sert en interne + VPN). Passer à 30/60 suffit à l'activer — rien d'autre à toucher.
#:
#: ⚠⚠ DEUX LIMITES À CONNAÎTRE AVANT DE L'ACTIVER, sans quoi on croira qu'elle protège :
#:  1. **Les POLLERS la neutralisent.** Une page de file laissée ouverte interroge le
#:     serveur toutes les ~1,2 s dès qu'une card n'est pas en SUCCESS
#:     (`anonymizer/js/queue.js` et ses jumelles) : ces requêtes comptent comme de
#:     l'activité, donc la session ne s'éteint JAMAIS sur cet écran. Un poste laissé sur
#:     une file reste connecté indéfiniment — exactement le cas que l'inactivité visait.
#:     Le traiter demanderait de distinguer activité HUMAINE et trafic de fond (en-tête
#:     sur les requêtes de polling + middleware qui ne repousse pas l'échéance) : c'est un
#:     chantier, pas un réglage. À faire AVANT de compter sur ce mécanisme.
#:  2. **Coût** : `SESSION_SAVE_EVERY_REQUEST` écrit la session à CHAQUE requête, et le
#:     backend de session est celui par défaut (base de données) — donc une écriture SQL
#:     par requête, polling compris. À surveiller si la valeur est activée.
WAMA_SESSION_IDLE_MINUTES = _entier_env('WAMA_SESSION_IDLE_MINUTES', 0)
SESSION_COOKIE_AGE, SESSION_SAVE_EVERY_REQUEST = _politique_session_inactivite(
    WAMA_SESSION_IDLE_MINUTES)

SESSION_EXPIRE_AT_BROWSER_CLOSE = False  # La session persiste même après fermeture du navigateur
SESSION_COOKIE_HTTPONLY = True  # Protection contre XSS
SESSION_COOKIE_SAMESITE = 'Lax'  # Protection CSRF
SESSION_COOKIE_NAME = 'wama_sessionid'  # Nom personnalisé pour éviter les conflits

# ── Exposition publique & HTTPS (DÉCLARATIF — valeurs dans .env) ────────────────
# UNE seule déclaration de « où WAMA est joignable depuis l'extérieur ». Elle sert deux
# consommateurs qui, déclarés séparément, divergeraient au premier changement d'adresse :
#   • le QR d'appariement de la passerelle (`gateway/services.py::pairing_url`) ;
#   • `CSRF_TRUSTED_ORIGINS`, OBLIGATOIRE dès qu'on sert en HTTPS derrière un reverse
#     proxy — sans lui Django refuse TOUT POST en 403, login compris, sans rien expliquer.
WAMA_PUBLIC_URL = (os.environ.get('WAMA_PUBLIC_URL', '') or '').strip().rstrip('/')
if WAMA_PUBLIC_URL:
    # ⚠ Django EXIGE le schéma dans `CSRF_TRUSTED_ORIGINS` (`ImproperlyConfigured` sinon,
    # à l'import). Une adresse saisie « wama.exemple.fr » sans `https://` est l'erreur
    # naturelle : on la refuse ici, en le disant, au lieu de faire tomber le site.
    if WAMA_PUBLIC_URL.startswith(('http://', 'https://')):
        CSRF_TRUSTED_ORIGINS = [WAMA_PUBLIC_URL]
    else:
        warnings.warn(
            f"WAMA_PUBLIC_URL={WAMA_PUBLIC_URL!r} n'a pas de schéma (http:// ou https://) : "
            "CSRF_TRUSTED_ORIGINS non posé, et le QR d'appariement produira une URL "
            "inutilisable. Corrigez la valeur dans .env.", RuntimeWarning)

# Bascule HTTPS — OFF, et ce défaut est un choix. Derrière Apache, HTTPS est forcé SANS elle
# depuis le 2026-11-10 : le vhost :80 redirige vers le nom officiel, et les cookies deviennent
# `Secure` requête par requête (`SecureCookiesOnHttpsMiddleware`). ⚠ La poser ici vaudrait pour
# tout processus qui lit `.env` : la suite de tests et les contrôles nocturnes, qui parlent http
# à gunicorn, tomberaient (la redirection les envoie vers un https que gunicorn ne parle pas).
# Elle reste pour une instance sans frontal qui force lui-même.
WAMA_HTTPS = os.environ.get('WAMA_HTTPS', '') == '1'
# Le SCHÉMA de la requête, lui, se lit TOUJOURS chez le frontal — sorti de la bascule le
# 2026-10-13. Apache termine le TLS et parle http à Django : sans cet en-tête, Django se croit
# en clair, `request.is_secure()` reste faux, la garde `next` du login (accounts/views.py)
# raisonne sur le mauvais schéma, et `build_absolute_uri` rend des adresses `http://` à une
# page servie en https. Mesuré : l'aperçu de toute sortie HTML partait en `http://localhost/
# media/…`, et Chrome BLOQUE un cadre en contenu mixte (il ne relève que les images et les
# médias) — aucun aperçu HTML ne s'affichait, dans les cards comme au volet. Lire l'en-tête ne
# pose ni cookie `Secure` ni redirection : rien de ce qui casse une instance servie en http.
# Les deux vhosts Apache ÉCRASENT l'en-tête (`INFRA_WSL_VS_WINDOWS` §HTTPS) ; un appel direct à
# gunicorn n'en porte pas et reste en http.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
if WAMA_HTTPS:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# HSTS — DÉLIBÉRÉMENT séparé de la bascule ci-dessus : à n'activer qu'une fois le HTTPS
# ÉPROUVÉ. ⚠ Le navigateur MÉMORISE l'instruction pour toute la durée annoncée : posé sur
# une instance dont le certificat casse ensuite, il rend WAMA inaccessible et l'utilisateur
# ne peut PAS passer outre. Commencer petit (300) avant d'envisager un an. 0 = désactivé.
SECURE_HSTS_SECONDS = _entier_env('WAMA_HSTS_SECONDS', 0)

# Fichiers statiques et médias
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [
    BASE_DIR / 'wama' / 'static',
    BASE_DIR / 'wama' / 'common' / 'static',
    BASE_DIR / 'wama' / 'anonymizer' / 'static',
    BASE_DIR / 'wama' / 'synthesizer' / 'static',
    BASE_DIR / 'wama' / 'transcriber' / 'static',
]

# Configuration Celery (optionnelle)
if ENABLE_CELERY:
    CELERY_TIMEZONE = "Europe/Paris"
    CELERY_TASK_TRACK_STARTED = True
    # `memory://` hors du côté autorisé (`WAMA_TASKS_DISPATCHED`, plus haut) : l'envoi reste
    # dans le processus et s'y perd — c'est voulu, et `wama/celery.py` le DIT au journal.
    CELERY_BROKER_URL = "redis://127.0.0.1:6379/0" if WAMA_TASKS_DISPATCHED else "memory://"
    CELERY_RESULT_BACKEND = ("redis://127.0.0.1:6379/1" if WAMA_TASKS_DISPATCHED
                             else "cache+memory://")
    # 6h covers long-running cam_analyzer / batch jobs. Below the wall-time
    # ceiling and Redis won't redeliver mid-flight, but still bounded so a
    # truly orphaned task (worker crash + lost ack) eventually gets requeued.
    CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 21600}  # 6h
    CELERY_ACCEPT_CONTENT = ['application/json']
    CELERY_TASK_SERIALIZER = 'json'
    CELERY_RESULT_SERIALIZER = 'json'

    # Queue routing: GPU-heavy tasks → 'gpu' queue, light tasks → 'default'
    # Priorités : la file est une donnée de DÉPLOIEMENT (ici), la priorité une
    # décision d'ORDONNANCEMENT (gouverneur de ressources, source unique).
    # `resource_governor` est un module feuille (stdlib seule au niveau module) :
    # importable au chargement des settings sans cycle — vérifié empiriquement.
    # ⚠ NE PAS écrire les nombres à la main ici : dans le transport Redis la
    # priorité est INVERSÉE (0 = le plus prioritaire), `celery_priority_for` est
    # le seul endroit qui connaît cette inversion.
    from wama.common.services.resource_governor import celery_priority_for as _prio

    CELERY_TASK_ROUTES = {
        'wama.anonymizer.tasks.*': {'queue': 'gpu', 'priority': _prio('anonymizer')},
        'wama.imager.tasks.*': {'queue': 'gpu', 'priority': _prio('imager')},
        'wama.enhancer.tasks.*': {'queue': 'gpu', 'priority': _prio('enhancer')},
        'wama.synthesizer.workers.*': {'queue': 'gpu', 'priority': _prio('synthesizer')},
        'wama.transcriber.workers.*': {'queue': 'gpu', 'priority': _prio('transcriber')},
        'wama.describer.workers.*': {'queue': 'gpu', 'priority': _prio('describer')},
        'wama.avatarizer.workers.*': {'queue': 'gpu', 'priority': _prio('avatarizer')},
        'wama.reader.tasks.*': {'queue': 'gpu', 'priority': _prio('reader')},
        'wama.composer.tasks.*': {'queue': 'gpu', 'priority': _prio('composer')},
        'wama_lab.face_analyzer.tasks.*': {'queue': 'gpu', 'priority': _prio('face_analyzer')},
        'wama_lab.cam_analyzer.tasks.*': {'queue': 'gpu', 'priority': _prio('cam_analyzer')},
        # Étage CALCULS du cam_analyzer : CPU pur (aucun modèle, aucun contexte CUDA) — sur
        # `default` (prefork), à côté des traitements GPU. Sur `gpu` (solo) ils attendaient
        # derrière chaque transcription (constat de Fabien, 2026-09-29). Un nom EXACT l'emporte
        # sur le motif `*` ci-dessus. Liste JUMELLE du registre `pass_tracking.PASSES` (passes
        # `calcul` sans GPU) : `tests_calc_routing` échoue si elles divergent.
        **{f'wama_lab.cam_analyzer.tasks.{_t}': {'queue': 'default'} for _t in (
            'compute_lane_events_task', 'compute_temporal_segments_task', 'compute_distance_task',
            'compute_depth_calc_task', 'compute_lane_map_recalage_task', 'compute_camera_intrinsics_task',
            'compute_visual_yaw_task',
            'compute_ortho_correction_task', 'compute_marking_control_task',
            'compute_object_dimensions_task', 'compute_ground_relief_task', 'compute_global_tracking_task',
            'compute_indicators_task', 'compute_conflict_events_task', 'compute_vehicle_tables_task',
            'release_calc_chain_task')},
        'wama.converter.tasks.*': {'queue': 'default'},
        # Reprise d'un résultat EXISTANT (lecture d'un document, aucun modèle) — déclarée plutôt
        # que laissée au défaut, pour la même raison que `common.refresh_registry` plus bas.
        'wama.model_manager.tasks.*': {'queue': 'default'},
        # Orchestrateur studio : file DÉDIÉE. run_pipeline_task retient son worker pendant
        # toute la durée du pipeline (boucle de poll) ; sur une file partagée avec les tâches
        # d'app il attendait sa propre tâche converter (deadlock en pool solo, smoke 03/08).
        # Fonctions GPU du studio (image→3D…) : file `gpu`, JAMAIS `studio` — l'orchestrateur
        # (solo) doit rester libre de poller, et l'inférence doit passer par le gouverneur VRAM.
        'wama.studio.gpu_tasks.*': {'queue': 'gpu', 'priority': _prio('studio')},
        'wama.studio.tasks.*': {'queue': 'studio'},
        # Campagne de tests nocturnes : ORCHESTRATEUR, donc sa propre file (worker `nightly`,
        # `scripts/wama_services.sh`) — même règle que le Studio ci-dessus. Elle tournait sur
        # `gpu` (solo) : ses gestes de traitement y envoyaient des tâches qui n'étaient servies
        # qu'APRÈS elle, sur des éléments déjà effacés — 6 apps rouges chaque nuit, mesuré le
        # 2026-10-13 (`WAMA_VERIFICATION §9`). Le palier bas est gardé pour un lancement à la main.
        'common.run_nightly_tests': {'queue': 'nightly', 'priority': _prio('_nightly_tests')},
        # Actualisation d'un catalogue (scan disque, greps de code) : CPU pur, JAMAIS de GPU.
        # Elle tomberait déjà sur `default` par défaut — on la déclare parce qu'une tâche
        # générique, appelable pour n'importe quel registre présent ou futur, ne doit pas
        # dépendre d'un défaut pour rester hors de la file GPU.
        'common.refresh_registry': {'queue': 'default'},
        # Copie de LECTURE d'une vidéo illisible par le navigateur (ffmpeg, CPU) : jamais la file
        # GPU, où elle attendrait derrière un traitement (2026-10-06).
        'common.make_playback_copy': {'queue': 'default'},
        # Pics FINS de l'onde d'un média (ffmpeg, CPU), même règle (2026-10-21, `waveform`).
        'common.make_dense_peaks': {'queue': 'default'},
        # Pistes AUTOMATIQUES d'un média (plans d'une vidéo : ffmpeg, CPU), même règle
        # (2026-11-25, `media_marks`).
        'common.make_media_marks': {'queue': 'default'},
        # Relevé de fond d'un fichier (contenu d'une base de données : lecture seule, CPU), même
        # règle (2026-12-24, `file_surveys`).
        'common.make_file_survey': {'queue': 'default'},
        # Téléchargement de l'entrée d'une card créée avec une URL (réseau, CPU) : jamais la file
        # GPU, où il attendrait derrière un traitement (2026-10-13, `source_ingest`).
        'common.ingest_source': {'queue': 'default'},
        # Une adresse déposée au sas sans card (2026-12-15, `source_ingest.queue_sas_download`).
        'common.download_to_sas': {'queue': 'default'},
        # L'adresse donnée à une card qui existe déjà (2026-12-31, `card_inputs.fetch_address`).
        'common.fetch_card_input': {'queue': 'default'},
        # La copie dans WAMA des fichiers de dossier connecté d'un élément partagé (2026-12-22,
        # `sharing.copy_in_background`) : copie de fichiers, réseau compris — jamais la file GPU.
        'common.copy_connected_inputs': {'queue': 'default'},
        # Les versions des personnes suivent l'originale (2026-12-28, `fork_follow`) : base de données seule.
        'common.follow_original': {'queue': 'default'},
        # Passe LLM de la prospection : GPU (Ollama hôte = même carte) en --pool=solo →
        # SÉRIALISÉE derrière tout traitement utilisateur, jamais en concurrence (2026-08-19).
        'model_manager.assess_proposed': {'queue': 'gpu', 'priority': _prio('_prospect_assess')},
        # Vectorisation du RAG et des souvenirs (2026-10-16) : embeddings dans l'Ollama hôte, même
        # carte — même règle que la passe ci-dessus, sérialisée derrière les traitements.
        'common.reindex_memory': {'queue': 'gpu', 'priority': _prio('_memory_reindex')},
        # Propositions de souvenirs en fin d'échange (2026-12-01, `WAMA_HARNESS §9` E2) : le modèle
        # de conversation du compte peut être local — même carte, même palier que la passe ci-dessus.
        'common.propose_thread_memories': {'queue': 'gpu', 'priority': _prio('_memory_reindex')},
        # Consigne donnée dans une page d'édition (2026-12-04, `text_proposals`) : même carte.
        'common.propose_text_edits': {'queue': 'gpu', 'priority': _prio('_text_proposals')},
        # Indexation des médias de la file par contenu (2026-10-19, `WAMA_MEMORY §7sexies`) : même
        # carte, même règle — sérialisée derrière les traitements, au palier le plus bas.
        'common.index_media': {'queue': 'gpu', 'priority': _prio('_media_index')},
        # Mesure INTERNE d'un modèle (2026-12-19, `WAMA_QUALITE §10.13`) : l'entrée dans les mesures
        # existantes ne fait que poser des cards et mettre des passages en file (CPU) ; le rejeu d'un
        # banc charge le modèle sur la carte — derrière les traitements, au palier le plus bas.
        'model_manager.enroll_models': {'queue': 'default'},
        'model_manager.replay_bench': {'queue': 'gpu', 'priority': _prio('_measure_replay')},
    }
    CELERY_TASK_DEFAULT_QUEUE = 'default'

    # Active la priorité côté transport Redis. `priority_steps` DOIT être
    # identique chez le producteur (web) et le consommateur (workers) — c'est le
    # cas, tout vient de ce fichier. Kombu crée une liste Redis par palier
    # (`gpu`, `gpu\x06\x163`, …) et consomme la PREMIÈRE non vide : le palier 0
    # passe donc en premier. `sep` doit aussi correspondre des deux côtés.
    from wama.common.services.resource_governor import PRIORITY_STEPS as _STEPS

    # ⚠ FUSION, jamais réaffectation (corrigé le 2026-09-28) : depuis `8360b3e2` (29/07) ce bloc
    # REMPLAÇAIT le dict posé plus haut, et le `visibility_timeout` de 6 h disparaissait sans un
    # mot — la redélivrance retombait au défaut Redis d'une heure, sous la durée de la suite
    # nocturne GPU (2 h 16 mesurées) et des longues passes cam_analyzer. Garde :
    # `tests_calendar.BrokerTransportOptionsTest`.
    CELERY_BROKER_TRANSPORT_OPTIONS = {
        **CELERY_BROKER_TRANSPORT_OPTIONS,
        'queue_order_strategy': 'priority',
        'priority_steps': list(_STEPS),
        'sep': ':',
    }

    # Réconciliation périodique du catalogue model_manager (catalogue ↔ disque) :
    # garde la page de gestion des modèles fiable sans intervention manuelle.
    # Intervalle paramétrable (secondes) — modifiable ici ou via la variable d'env.
    MODEL_SYNC_INTERVAL_SECONDS = int(os.environ.get('MODEL_SYNC_INTERVAL_SECONDS', 2 * 3600))
    from celery.schedules import crontab
    # `after('<entrée>')` : l'étape part à la FIN d'une autre, sans heure à elle (2026-12-28).
    from wama.common.services.beat_chain import after, named
    CELERY_BEAT_SCHEDULE = {
        'model-manager-reconcile': {
            'task': 'model_manager.sync_models',
            'schedule': float(MODEL_SYNC_INTERVAL_SECONDS),
            'kwargs': {'clean': False},
            'options': {'queue': 'default'},  # tâche CPU (scan disque), jamais sur la queue GPU
        },
        # Fournisseurs CLOUD (2026-10-04) : relire chaque nuit les modèles que les clés d'API
        # ouvrent — la liste n'était relue qu'au geste « Enregistrer » du profil, donc figée.
        # Un appel HTTP par clé, aucun modèle chargé ; avant la plage des tests nocturnes.
        'cloud-models-refresh': {
            'task': 'model_manager.refresh_cloud_keys',
            'schedule': crontab(hour=1, minute=10),
            'options': {'queue': 'default'},
        },
        # Bancs TIERS (2026-10-10) : la note a priori d'un modèle ne se relisait qu'au bouton ou
        # après une prospection — les leaderboards bougent, les modèles distants aussi (relus
        # juste avant). Purement réseau, aucun modèle chargé ; une passe par nuit tient dans le
        # quota gratuit d'AA, et rafraîchit le cache que lit la synchro d'une installation.
        'benchmarks-refresh': {
            'task': 'model_manager.sync_benchmarks',
            'schedule': crontab(hour=1, minute=25),
            'options': {'queue': 'default'},
        },
        # Résidence de l'Ollama HÔTE au gouverneur (2026-09-14) : la synchro ci-dessus tourne
        # toutes les 2 h, une ligne du registre VRAM expire en 1 h. `/api/ps` seul, aucun modèle.
        'ollama-residency-refresh': {
            'task': 'model_manager.refresh_ollama_residency',
            'schedule': 600.0,
            'options': {'queue': 'default'},  # HTTP vers l'hôte, jamais la queue GPU
        },
        # Fichiers des éléments PROTÉGÉS (2026-12-29, `ROADMAP §16.4bis`) : la liste que confronte le crochet de
        # lecture des sessions de développement. Une seule requête tant que rien n'est protégé.
        'write-protected-files': {
            'task': 'common.write_protected_files',
            'schedule': 600.0,
            'options': {'queue': 'default'},
        },
        # Empreintes VRAM MESURÉES au chargement → catalogue (`extra_info['vram_measured']`,
        # 2026-09-14). Lecture Redis + écriture ORM, aucun modèle chargé.
        'persist-measured-vram': {
            'task': 'model_manager.persist_measured_vram',
            'schedule': 600.0,
            'options': {'queue': 'default'},
        },
        # Dernier USAGE de chaque modèle → catalogue (`AIModel.last_used_at`, 2026-12-06) : lecture
        # Redis + écriture ORM, aucun modèle chargé.
        'persist-model-usage': {
            'task': 'model_manager.persist_model_usage',
            'schedule': 600.0,
            'options': {'queue': 'default'},
        },
        # Modèles que plus rien n'utilise → PROPOSÉS à la désinstallation dans la supervision
        # (2026-12-06, demande de Fabien) ; rien n'est désinstallé sans un administrateur. Tirages
        # simulés en lecture seule. 02:10 = après les bancs (01:25), loin de la plage des tests.
        'flag-unused-models': {
            'task': 'model_manager.flag_unused_models',
            'schedule': crontab(hour=2, minute=10),
            'options': {'queue': 'default'},
        },
        # Librairies que plus rien n'exige → PROPOSÉES au retrait, environnements sans modèle →
        # SIGNALÉS, dans la supervision (2026-12-08, multi-venv étape 5) ; rien n'est retiré sans un
        # administrateur. Lecture des venvs et du code. HEBDOMADAIRE (Fabien, 2026-12-08 : la charge
        # des nuits est à réévaluer) : la nuit du vendredi au samedi, loin de la campagne
        # hebdomadaire des tests (dimanche 04:30) ; 02:20 = après les modèles inutilisés.
        'flag-unused-libraries': {
            'task': 'model_manager.flag_unused_libraries',
            'schedule': crontab(hour=2, minute=20, day_of_week='sat'),
            'options': {'queue': 'default'},
        },
        # MISES À JOUR des librairies (2026-12-08, multi-venv étape 4) : la version que PyPI publie,
        # SIMULÉE (pip --dry-run, rien n'est installé) dans chaque environnement où la librairie se
        # déclare, proposée à la supervision. Réseau + CPU, aucun modèle ; HEBDOMADAIRE comme la
        # précédente. Budget de 40 min (`library_updates.SIMULATION_BUDGET_S`), lectures de PyPI
        # comprises : la dernière simulation partie dans le budget peut le dépasser de 300 s au plus
        # (`simuler_installation`) — fin vers 03:25.
        'check-library-updates': {
            'task': 'model_manager.check_library_updates',
            'schedule': crontab(hour=2, minute=40, day_of_week='sat'),
            'options': {'queue': 'default'},
        },
        # Poids PAR COMPOSANT des modèles installés → catalogue (`extra_info['weights']`,
        # 2026-09-19, décision A). Lecture disque, aucun modèle chargé ; rien n'est refait tant
        # que la signature du snapshot ne bouge pas.
        'persist-weights': {
            'task': 'model_manager.persist_weights',
            'schedule': 3600.0,
            'options': {'queue': 'default'},
        },
        # Mesures que la MACHINE a empêchées (carte occupée, worker coupé) → reprises sans attendre la nuit
        # (2026-12-28, demande de Fabien), au palier le plus bas. Lecture ORM ; le calcul part sur `gpu`.
        'resume-held-measures': {
            'task': 'model_manager.resume_held_measures',
            'schedule': 1800.0,
            'options': {'queue': 'default'},
        },
        # Actions PROGRAMMÉES (calendrier, étape 3 — ROUTE §10.6 point 13) : UNE entrée pour
        # toutes, qui lance ce qui est dû par `tool_api`. Pas de `DatabaseScheduler` : les
        # programmations vivent dans `ScheduledAction`, beat ne fait que battre la minute.
        'dispatch-scheduled-actions': {
            'task': 'common.dispatch_scheduled_actions',
            'schedule': 60.0,
            'options': {'queue': 'default'},  # appelle un outil, ne charge aucun modèle
        },
        # Identités de l'ancien essai sans compte (retiré le 2026-12-27) : elles et leurs fichiers partent
        # après `WAMA_VISITOR_TTL_HOURS` sans geste (`accounts/visitors.py`).
        'purge-visitors': {
            'task': 'common.purge_visitors',
            # INTERVALLE, pas un rendez-vous : un `crontab(minute=20)` tombait chaque nuit dans
            # la plage réservée aux tests nocturnes (`tests_calendar`, corrigé le 2026-10-04).
            'schedule': 3600.0,
            'options': {'queue': 'default'},  # I/O disque, pas de GPU
        },
        # Journal des connexions : purge au-delà de la durée de conservation (six mois).
        'purge-access-log': {
            'task': 'common.purge_access_log',
            'schedule': crontab(hour=1, minute=40),
            'options': {'queue': 'default'},
        },
        # Comptes ↔ annuaire (2026-11-25) : arrivées et départs des unités SUIVIES, dits aux
        # administrateurs ; sans unité suivie (`WAMA_DIRECTORY_FOLLOWED_UNITS`), la tâche ne lit rien.
        'reconcile-directory-accounts': {
            'task': 'common.reconcile_directory_accounts',
            'schedule': crontab(hour=1, minute=42),
            'options': {'queue': 'default'},
        },
        # Sessions EXPIRÉES (2026-11-11, décision de Fabien) : `clearsessions` n'était joué par
        # personne — 27 639 sur 30 599 en base, surtout celles des tests nocturnes. Après la purge
        # du journal des connexions, loin de la plage réservée aux tests (04:15).
        'clear-expired-sessions': {
            'task': 'common.clear_expired_sessions',
            'schedule': crontab(hour=1, minute=55),
            'options': {'queue': 'default'},  # requêtes en base, aucun modèle
        },
        # Lignes de process ORPHELINES (2026-10-27) : celles dont l'élément a disparu sans passer
        # par son retrait (cascade, témoins du nocturne, jumelle retirée) — `process_runs.forget_orphans`.
        'forget-orphan-process-runs': {
            'task': 'common.forget_orphan_process_runs',
            'schedule': crontab(hour=1, minute=50),
            'options': {'queue': 'default'},  # requêtes en base, aucun modèle
        },
        # Reprise d'un élément dont le propriétaire se dessaisit (2026-12-23) : relance, puis la
        # personne suivante faute de réponse — `card_transfer.answer_deadlines`.
        'share-answer-deadlines': {
            'task': 'common.share_answer_deadlines',
            'schedule': crontab(hour=1, minute=52),
            'options': {'queue': 'default'},  # requêtes en base, aucun modèle
        },
        # Le RÉSUMÉ DU JOUR des notifications (2026-12-24) : la tâche passe chaque heure et n'envoie
        # qu'à l'heure réglée sur « Seuils et limites », une fois par jour (`send_daily_digests`).
        'notification-digests': {
            'task': 'common.send_notification_digests',
            'schedule': crontab(minute=5),
            'options': {'queue': 'default'},  # requêtes en base et e-mails, aucun modèle
        },
        # Corpus système de l'assistant : la doc déclarée, reprojetée chaque nuit (lecture de
        # fichiers, aucun modèle — `common/memory/docs_corpus.py`).
        'docs-corpus-sync': {
            'task': 'common.sync_docs_corpus',
            'schedule': crontab(hour=1, minute=25),
            'options': {'queue': 'default'},
        },
        # …et ses VECTEURS, avec ceux du RAG des utilisateurs et des souvenirs (2026-10-16,
        # décision de Fabien) : la page « Mon RAG » annonçait « le prochain lot d'indexation »
        # alors qu'aucun lot n'était planifié — seule la commande `sync_memory --reindex` les
        # calculait. 01:45 = après la reprojection de la doc (01:25), qui crée des fragments sans
        # vecteur, et loin de la plage réservée aux tests (04:15). File GPU (route ci-dessus) : la
        # passe attend derrière tout traitement, et le gouverneur décide de la résidence du modèle.
        'memory-reindex-nightly': {
            'task': 'common.reindex_memory',
            'schedule': crontab(hour=1, minute=45),
        },
        # Les échanges retombés relus pour proposer des souvenirs (2026-12-01, E2) : la période EST
        # le silence qui clôt un échange (`thread_proposals.IDLE`).
        'thread-memory-proposals': {
            'task': 'common.propose_thread_memories',
            'schedule': 30 * 60.0,
            # Une passe restée en file derrière un traitement EXPIRE avant la suivante, qui reprend
            # où la dernière s'est arrêtée (`thread_proposals.read_through`).
            'options': {'expires': 25 * 60},
        },
        # …puis les images des éléments de file (2026-10-19, `WAMA_MEMORY §7sexies`) : ce qu'une
        # recherche n'a pas déjà fait indexer, les fichiers changés, la purge des éléments
        # retirés. 02:05 = après la passe du RAG, loin de la plage des tests (04:15). Route GPU.
        'media-index-nightly': {
            'task': 'common.index_media',
            'schedule': crontab(hour=2, minute=5),
        },
        # Rétention : purge quotidienne des médias expirés (no-op si aucun user n'a de rétention).
        # APRÈS les sauvegardes : les médias qui expirent sont archivés, et la base sauvegardée dans
        # un état antérieur à la purge.
        'purge-expired-media': {
            'task': 'common.purge_expired_media',
            'schedule': after('retry-backups-daily'),
            'options': {'queue': 'default'},  # I/O disque, pas de GPU
        },
        # Les sauvegardes qui n'ont pas abouti se refont AVANT la purge (2026-12-28, Fabien) : elle
        # efface ce qu'elles devaient archiver. Rien ne manque : elle ne fait que lire l'état.
        'retry-backups-daily': {
            'task': 'common.retry_backups',
            'schedule': after('backup-db-daily'),
            'options': {'queue': 'default'},
        },
        # Sauvegarde quotidienne de la base (pg_dump + copie NAS + rotation keep-10).
        # La brique `backup_db` existait depuis le 27/07 mais n'était câblée à AUCUN
        # ordonnanceur : un seul dump (29/07) pour 7 coupures d'alimentation de l'hôte.
        'backup-db-daily': {
            'task': 'model_manager.backup_db',
            'schedule': after('backup-media-daily'),
            'options': {'queue': 'default'},  # pg_dump = CPU/IO, jamais de GPU la nuit
        },
        # Miroir quotidien des médias vers le NAS, AVANT la purge de rétention : les médias
        # sur le point d'expirer sont archivés avant de disparaître — c'est tout l'intérêt
        # d'un distant cumulatif. Incrémental (les fichiers déjà présents sont sautés),
        # sens unique, aucune suppression.
        'backup-media-daily': {
            'task': 'common.backup_media',
            'schedule': after('backup-config-daily'),
            'options': {'queue': 'default'},  # I/O réseau, jamais de GPU la nuit
        },
        # Miroir quotidien des MODÈLES (2026-09-30, décision de Fabien) : il ne partait qu'au
        # bouton, et sa ligne d'état s'effaçait 24 h après — un modèle installé dans la journée
        # n'était sauvegardé que si quelqu'un y pensait. Incrémental : une nuit sans nouveau
        # modèle ne fait qu'un parcours.
        # PREMIÈRE ÉTAPE de l'enchaînement de la nuit (2026-12-28, `services/beat_chain.py`) : elle
        # seule a une heure. Chaque étape finie lance la suivante — modèles → configuration →
        # médias → base → relance des incomplètes → purge → tests —, donc une seule écrit sur le
        # NAS à la fois.
        'backup-models-daily': {
            'task': 'model_manager.backup_all_models',
            'schedule': crontab(hour=1, minute=30),
            'options': {'queue': 'default'},  # I/O réseau, jamais de GPU la nuit
        },
        # Secrets d'installation (`.env`) — sans eux une réinstallation ne peut se
        # connecter ni à Postgres ni à Redis, et le mot de passe dont `pg_restore` a
        # besoin s'y trouve. Quasi gratuit : ne copie que si le contenu a changé.
        'backup-config-daily': {
            'task': 'common.backup_config',
            'schedule': after('backup-models-daily'),
            'options': {'queue': 'default'},
        },
        # Le filet de cet enchaînement : une étape morte avec son worker, ou plus longue que son
        # plafond (`calendar.BEAT_WINDOWS`), laisse partir la suivante. Lecture de Redis seule.
        'resume-beat-chain': {
            'task': 'common.resume_beat_chain',
            'schedule': 600.0,
            'options': {'queue': 'default'},
        },
    }

    # Rétention médias : plafond global (0 = pas de plafond) + pré-avis email (jours avant purge).
    WAMA_MAX_RETENTION_DAYS = int(os.environ.get('WAMA_MAX_RETENTION_DAYS', '0') or 0)
    WAMA_RETENTION_NOTICE_DAYS = int(os.environ.get('WAMA_RETENTION_NOTICE_DAYS', '3') or 0)
    # Longueur d'une réponse du CONCILE (avis et arbitre), réflexion comprise, en jetons : la règle
    # générale de la limite `council_reply_tokens` tant que la page des limites n'en pose aucune
    # (`accounts/limits.py`, 2026-12-14 ; 0 = sans plafond). Un tour ordinaire garde 4 096.
    WAMA_COUNCIL_REPLY_TOKENS = int(os.environ.get('WAMA_COUNCIL_REPLY_TOKENS', '16384') or 0)
    # Seuils du mode AUTO d'un lot (`common/services/batch_plan.py`, `ROUTE §10.6` 4.5, 2026-12-14) :
    # l'ordre optimisé seulement si son gain estimé atteint cette part du lot (%) ET ces minutes — la
    # règle générale des limites `batch_gain_share` / `batch_gain_minutes` tant que la page des
    # limites n'en pose aucune (0 = sans seuil).
    WAMA_BATCH_GAIN_SHARE = int(os.environ.get('WAMA_BATCH_GAIN_SHARE', '25') or 0)
    WAMA_BATCH_GAIN_MINUTES = int(os.environ.get('WAMA_BATCH_GAIN_MINUTES', '5') or 0)
    # Niveau minimal d'un modèle au tirage automatique (rang sur 100, `common/services/
    # development_models.py`, 2026-12-14) : la règle générale des seuils `assistant_rank_floor` et
    # `development_rank_floor` tant que la page des seuils n'en pose aucune (0 = sans seuil). 55 est
    # l'étalonnage du 2026-11-08 du niveau développement ; l'assistant outillé n'en avait pas.
    # 74 depuis le 2026-12-25 (décision de Fabien : « qualité max […] gemma-4-31b ou qwen3.8
    # minimum ») — mesuré ce jour : gemma-4-31b 78,7, qwen3.8 74,8 admis ; DeepSeek V4 Flash 71,7,
    # qwen-3.6 et ce qui est plus bas écartés (`development_models`).
    WAMA_ASSISTANT_RANK_FLOOR = int(os.environ.get('WAMA_ASSISTANT_RANK_FLOOR', '0') or 0)
    WAMA_DEVELOPMENT_RANK_FLOOR = int(os.environ.get('WAMA_DEVELOPMENT_RANK_FLOOR', '74') or 0)
    # Tests automatiques (2026-12-15, décision de Fabien, `WAMA_VERIFICATION §12.9`) : la plage
    # MAXIMALE d'une nuit, 02:00 → 08:00 en semaine, 02:00 → 10:00 le samedi et le dimanche matin, et
    # l'intervalle maximal sans verdict par criticité (critique 1 nuit, haute 2, normale 7, basse 30) —
    # les valeurs par défaut des réglages d'instance de la page « Seuils et limites »
    # (`accounts/limits.py`), que le planificateur lit (`common/services/nightly_plan.py`).
    WAMA_TESTS_WINDOW_START_HOUR = int(os.environ.get('WAMA_TESTS_WINDOW_START_HOUR', '2') or 0)
    WAMA_TESTS_WINDOW_END_HOUR = int(os.environ.get('WAMA_TESTS_WINDOW_END_HOUR', '8') or 0)
    WAMA_TESTS_WINDOW_END_HOUR_WEEKEND = int(
        os.environ.get('WAMA_TESTS_WINDOW_END_HOUR_WEEKEND', '10') or 0)
    # Le calme attendu après un commit avant de lancer un test (2026-12-26) : 0 = ne pas attendre.
    # 60 et non 30 : du 21 au 26/12, entre 2 h et 8 h, treize écarts de 30 à 96 min entre deux commits, dont
    # trois au-delà de l'heure.
    WAMA_TESTS_CALM_MINUTES = int(os.environ.get('WAMA_TESTS_CALM_MINUTES', '60') or 0)
    WAMA_TESTS_INTERVAL_CRITICAL = int(os.environ.get('WAMA_TESTS_INTERVAL_CRITICAL', '1') or 1)
    WAMA_TESTS_INTERVAL_HIGH = int(os.environ.get('WAMA_TESTS_INTERVAL_HIGH', '2') or 1)
    WAMA_TESTS_INTERVAL_NORMAL = int(os.environ.get('WAMA_TESTS_INTERVAL_NORMAL', '7') or 1)
    WAMA_TESTS_INTERVAL_LOW = int(os.environ.get('WAMA_TESTS_INTERVAL_LOW', '30') or 1)
    # Attente maximale de la carte par une tâche de développement (2026-12-22, `accounts/limits.py`
    # `development_card_wait_minutes`) : 5 min, la valeur que la garde des rôles écrivait (300 s).
    WAMA_DEVELOPMENT_CARD_WAIT_MINUTES = int(
        os.environ.get('WAMA_DEVELOPMENT_CARD_WAIT_MINUTES', '5') or 0)
    # Durée max d'une étape de traitement (2026-12-22, décision de Fabien ; `accounts/limits.py`
    # `task_eta_percent` / `task_floor_minutes` / `task_fallback_minutes`) : 400 % de sa durée prévue,
    # chargement du modèle non compté, jamais moins de 15 min ; 60 min quand sa durée n'est pas
    # encore connue (la plus longue étape sans durée prévue a pris 5,7 min, mesuré le 2026-12-23).
    # Le facteur est MESURÉ le même jour (`resource_governor.TaskTimeRule`) ; en % depuis le
    # 2026-12-23 (une règle se stocke en entier : 250 % = 2,5 fois).
    WAMA_TASK_ETA_PERCENT = int(os.environ.get('WAMA_TASK_ETA_PERCENT', '400') or 0)
    WAMA_TASK_FLOOR_MINUTES = int(os.environ.get('WAMA_TASK_FLOOR_MINUTES', '15') or 1)
    WAMA_TASK_FALLBACK_MINUTES = int(os.environ.get('WAMA_TASK_FALLBACK_MINUTES', '60') or 1)
    # Le ▶ d'UNE étape rejoue d'abord ses amonts périmés : il le DEMANDE quand rejouer l'un d'eux
    # durerait au moins ce temps (décision de Fabien du 2026-11-19, `ROUTE §10.6` (b) ; règle
    # générale du seuil `upstream_ask_seconds`). Mesuré le 2026-12-24 sur les lignes rendues : la
    # séparation la plus courte du composer dure 13 s, une mise en forme ou une sortie moins de 2 s.
    WAMA_UPSTREAM_ASK_SECONDS = int(os.environ.get('WAMA_UPSTREAM_ASK_SECONDS', '10') or 0)
    # Les relances automatiques d'un échec PASSAGER en fin de passe — bancs et lots (2026-12-25,
    # décision de Fabien : « par défaut 3 relances maximum par échec » ; règle générale du réglage
    # `failed_retries`, `network_retry.retry_rounds`). 0 = aucune relance.
    WAMA_FAILED_RETRIES = int(os.environ.get('WAMA_FAILED_RETRIES', '3') or 0)
    # Délai de réponse à une proposition de partage et sa relance (2026-12-23, décision de Fabien ;
    # `accounts/limits.py` `share_answer_days` / `share_reminder_days`) : 30 jours, relance à 15.
    WAMA_SHARE_ANSWER_DAYS = int(os.environ.get('WAMA_SHARE_ANSWER_DAYS', '30') or 30)
    WAMA_SHARE_REMINDER_DAYS = int(os.environ.get('WAMA_SHARE_REMINDER_DAYS', '15') or 15)
    # Le délai d'un ARBITRAGE (2026-12-23, décision de Fabien : 30 jours, réglable) : un retrait que
    # personne n'a consenti et qu'aucun administrateur n'a tranché à temps est REFUSÉ — l'accès reste.
    WAMA_SHARE_ARBITRATION_DAYS = int(os.environ.get('WAMA_SHARE_ARBITRATION_DAYS', '30') or 30)
    # L'EFFACEMENT RGPD d'un élément partagé (2026-12-24, décision de Fabien) : le délai d'un
    # administrateur pour le valider — le mois du RGPD (art. 12.3) ; au-delà, il se fait.
    WAMA_ERASURE_ANSWER_DAYS = int(os.environ.get('WAMA_ERASURE_ANSWER_DAYS', '30') or 30)
    # Les FAMILLES de notifications envoyées AUSSI par e-mail (2026-12-23, décision de Fabien ;
    # `common.utils.notifications.NOTIFICATION_FAMILIES`, réglables sur « Seuils et limites ») :
    # 0 = pas d'e-mail, 1 = aussitôt, 2 = dans le résumé du jour (2026-12-24). Les arbitrages et les
    # issues vont au résumé (« ne pas être submergé » ; l'exemple de Fabien le 24/12).
    WAMA_NOTIFY_EMAIL_SHARES = int(os.environ.get('WAMA_NOTIFY_EMAIL_SHARES', '1') or 0)
    WAMA_NOTIFY_EMAIL_REQUESTS = int(os.environ.get('WAMA_NOTIFY_EMAIL_REQUESTS', '1') or 0)
    WAMA_NOTIFY_EMAIL_REMINDERS = int(os.environ.get('WAMA_NOTIFY_EMAIL_REMINDERS', '1') or 0)
    WAMA_NOTIFY_EMAIL_ARBITRATIONS = int(os.environ.get('WAMA_NOTIFY_EMAIL_ARBITRATIONS', '2') or 0)
    WAMA_NOTIFY_EMAIL_OUTCOMES = int(os.environ.get('WAMA_NOTIFY_EMAIL_OUTCOMES', '2') or 0)
    WAMA_NOTIFY_EMAIL_JOBS = int(os.environ.get('WAMA_NOTIFY_EMAIL_JOBS', '1') or 0)
    WAMA_NOTIFY_EMAIL_OPERATIONS = int(os.environ.get('WAMA_NOTIFY_EMAIL_OPERATIONS', '1') or 0)
    # L'heure du RÉSUMÉ DU JOUR (2026-12-24, décision de Fabien : « chaque matin, à une heure réglée
    # sur la page ») — `notifications.send_daily_digests`.
    WAMA_NOTIFY_DIGEST_HOUR = int(os.environ.get('WAMA_NOTIFY_DIGEST_HOUR', '7') or 0)

    # Visiteur SANS COMPTE (2026-12-27) : l'assistant de l'accueil, messages par dix minutes — d'une
    # même adresse, et de tous (`services/visitor_assistant.py`).
    WAMA_VISITOR_CHAT_PER_ADDRESS = int(os.environ.get('WAMA_VISITOR_CHAT_PER_ADDRESS', '10') or 0)
    WAMA_VISITOR_CHAT_TOTAL = int(os.environ.get('WAMA_VISITOR_CHAT_TOTAL', '60') or 0)
    # Les identités de l'ancien essai sans compte s'éteignent (`accounts/visitors.py`).
    WAMA_VISITOR_TTL_HOURS = int(os.environ.get('WAMA_VISITOR_TTL_HOURS', '24') or 24)

    # ── TESTS NOCTURNES : une PLAGE RÉSERVÉE, après toute la maintenance (2026-09-28) ──────
    # (Le paragraphe suivant est l'historique ; depuis le 2026-12-15, la plage est un réglage et la
    # campagne un plan — bloc « UNE SEULE ENTRÉE » ci-dessous.)
    # Décision de Fabien : la plage des tests nocturnes est réservée — une tâche qui s'y
    # superpose rallonge les tests et fausse leurs durées. Jusqu'ici la cohérence partait à
    # 02:30 EN MÊME TEMPS que le miroir NAS des médias, et la suite fonctionnelle (≈ 2 h 15
    # mesurées, rapport `nightly_20260926_233909`) aurait couru sous la sauvegarde de 03:30 et
    # la purge de 04:00. Elles passent donc APRÈS la purge : 04:15 puis 04:30 — la tranche
    # 05:00-08:00 est la seule sans aucune activité utilisateur (histogramme de `RunOutcome`
    # par heure, mesuré le même jour). La durée RÉSERVÉE est mesurée sur les rapports et
    # déclarée dans `common/services/calendar.py::BEAT_WINDOWS` ; `tests_calendar` échoue si une
    # autre entrée planifiée entre dans une plage réservée.
    #
    # UNE SEULE ENTRÉE depuis le 2026-12-15 (`WAMA_VERIFICATION §12.6`, palier T2) : elle remplace
    # `nightly-consistency` (04:15), `nightly-functional-tests` (04:30, lundi-samedi) et
    # `nightly-weekly-tests` (04:30, dimanche). Ce n'est plus une heure : c'est un BATTEMENT, qui
    # démarre la campagne une fois par nuit dès que sa plage est ouverte (`nightly_plan.start_if_due`)
    # — la plage est un réglage d'instance de la page « Seuils et limites », lu à chaque battement,
    # et commence après la maintenance de la nuit. La campagne joue le PLAN de la nuit (criticité,
    # intervalle, durée mesurée) et ne lance un test que s'il finit avant la fin de la plage.
    # `NIGHTLY_TESTS_ENABLED=0` la retire (interrupteur d'exploitation). La cohérence (docs↔code,
    # secrets, CVE) y entre comme test critique : elle passe chaque nuit, sur la file `nightly`.
    if os.environ.get('NIGHTLY_TESTS_ENABLED', '1') != '0':
        # Depuis le 2026-12-28 elle part aussi à la FIN de la purge ; le battement reste, pour la
        # plage pas encore ouverte, le développement en cours et une campagne à reprendre.
        CELERY_BEAT_SCHEDULE['nightly-tests'] = {
            'task': 'common.start_planned_tests',
            'schedule': after('purge-expired-media', every=600.0),
            'options': {'queue': 'default'},     # lit la plage ; la campagne part sur `nightly`
        }
    named(CELERY_BEAT_SCHEDULE)                  # chaque étape porte son nom jusqu'à sa fin

    # Logging : les loggers wama.* propagent vers le handler Celery (logfile)
    # worker_hijack_root_logger=True (défaut) → Celery prend en charge le root logger
    # On s'assure que les loggers WAMA ne désactivent pas la propagation
    CELERY_WORKER_HIJACK_ROOT_LOGGER = True
    CELERY_WORKER_REDIRECT_STDOUTS = True
    CELERY_WORKER_REDIRECT_STDOUTS_LEVEL = 'INFO'

# =============================================================================
# DESCRIBER — Intelligent LLM model selection
# =============================================================================
# Models are chosen per tier based on content type and output format.
# Tier routing (see llm_utils.get_describer_model):
#   image   → multimodal vision model (used directly by Ollama /api/generate)
#   heavy   → meeting notes, scientific analysis, coherence verification
#   default → standard descriptions (detailed, audio, video)
#   fast    → quick summary, bullet_points
#
# Override any tier here; all fallback to 'default' if the key is absent.
# ⚠ Les défauts sont VIDES, et c'est le cœur du mécanisme : une valeur non vide IMPOSE un
# modèle et court-circuite la sélection intelligente. Tant que rien n'est posé ici, le tier est
# résolu par `select_model()` sur le catalogue — VRAM réellement libre, et préférence aux
# modèles DÉJÀ chargés pour éviter un déchargement/rechargement.
# Avant le 2026-08-04 ces clés portaient des noms en dur (moondream / qwen3.5:9b / qwen3.5:4b) :
# le dict était donc toujours plein, aucun catalogue n'était jamais consulté, et installer un
# modèle plus récent ne changeait rien à ce que les apps appelaient réellement.
# Ne remettre un nom ici que pour ÉPINGLER délibérément un modèle (repro d'une expérience,
# contournement d'une régression) — via la variable d'environnement, pas en dur.
DESCRIBER_LLM_MODELS = {
    'image':   os.environ.get('DESCRIBER_MODEL_IMAGE',   ''),
    'heavy':   os.environ.get('DESCRIBER_MODEL_HEAVY',   ''),
    'default': os.environ.get('DESCRIBER_MODEL_DEFAULT', ''),
    'fast':    os.environ.get('DESCRIBER_MODEL_FAST',    ''),
}

# Moteur de recherche web par DÉFAUT de l'instance (clé d'une source `kind='recherche'` du
# registre : exa, staan, searxng, duckduckgo). Vide = le premier moteur utilisable. Chaque
# utilisateur peut le surcharger à son profil ; ce réglage ne fait que dire le défaut.
WAMA_SEARCH_ENGINE = os.environ.get('WAMA_SEARCH_ENGINE', '')

# Proxy SORTANT de l'instance — le réglage que la brique commune `outbound_proxies()` lit en
# PREMIER, avant `HTTPS_PROXY`/`HTTP_PROXY` de l'environnement.
# ⚠ Il n'était déclaré NULLE PART (mesuré le 2026-09-26 : `hasattr(settings, …)` = False) : la
# première branche de la brique ne pouvait donc jamais jouer, et seuls les tests le posaient
# par `override_settings`. Vide par défaut — le comportement ne change pas —, mais il existe
# désormais comme point de réglage unique, sans avoir à peupler l'environnement de chaque
# service. ⚠ Poser SEULEMENT `HTTP_PROXY` dans l'environnement ne suffit pas aux surfaces qui
# laissent `requests` décider seul : il ne trouve alors aucun proxy pour une URL HTTPS.
WAMA_OUTBOUND_PROXY = os.environ.get('WAMA_OUTBOUND_PROXY', '')

# TTS Microservice URL (FastAPI service for preloaded TTS models)
TTS_SERVICE_URL = os.environ.get('TTS_SERVICE_URL', 'http://localhost:8001')

# Ollama host (AI Assistant on the home page)
# If WAMA runs in WSL2 and Ollama runs on Windows, point this to the Windows host IP:
#   export OLLAMA_HOST=http://<windows-host-ip>:11434  (set in .env, do not hardcode)
OLLAMA_HOST = os.environ.get('OLLAMA_HOST', 'http://127.0.0.1:11434')

# Emplacement RÉEL du magasin de modèles Ollama (dépend de la machine, à poser UNE fois).
# Les modèles Ollama vivent hors de AI_MODELS_DIR ; on les y rend visibles par un lien
# symbolique `AI-models/models/llm/ollama` -> ce chemin, pour que TOUS les poids se lisent
# au même endroit (inventaire, comptabilité disque, navigation).
# Cette variable est la SOURCE DE VÉRITÉ du lien : elle sert à le vérifier/recréer, pas à
# être lue à chaque appel — le code passe par le lien, pas par le chemin brut.
# Vide = pas de lien attendu (Ollama dans son emplacement par défaut).
OLLAMA_MODELS_DIR = os.environ.get('OLLAMA_MODELS_DIR', '')

# LiteLLM — Unified LLM provider (Phase 1: local Ollama only)
# Clés personnelles : `accounts.UserApiKey` (chiffrées) ; 'ollama' = défaut 100 % local.
# Supported values: 'ollama' | 'albert' | 'openai' | 'anthropic' | 'grok' | 'mistral'
LITELLM_PROVIDER = os.environ.get('LITELLM_PROVIDER', 'ollama')

# Albert API (DINUM) — fournisseur compatible OpenAI, routé par `llm_chat(provider='albert')`.
# Adresse et variable de clé déclarées dans `common/external_sources.py` (clé `albert`) ; la
# clé d'instance vit sur la page « Sources externes » ou, en repli, dans `.env`
# (`ALBERT_API_KEY`). Vide = le `default_model` de la source (2026-10-07).
ALBERT_MODEL = os.environ.get('ALBERT_MODEL', '')

# Enrichissement de prompt génératif (« upsampling ») — PromptPipeline hook A (ROADMAP §16.6).
# Une passe LLM locale étoffe les prompts courts de génération (champs `enrich=True` dans
# app_metadata.PROMPT_TARGETS). Modèle optionnel ; None → défaut llm_chat (qwen3.5:9b, choix
# MESURÉ : cf. docstring de common/utils/prompt_enrichment.py).
#
# ⚠ Sémantique CHANGÉE (2026-07-30) : ce n'est plus l'interrupteur maître mais un **kill switch
# plateforme** (défaut ON). L'interrupteur réel est la préférence utilisateur
# `UserProfile.prompt_enrich` (défaut True) — l'utilisateur n'a pas à connaître la chaîne derrière
# son prompt, comme dans un environnement conversationnel, mais il peut la couper. Mettre
# WAMA_PROMPT_ENRICH=0 coupe pour TOUT LE MONDE (incident ressources, debug).
WAMA_PROMPT_ENRICH = os.environ.get('WAMA_PROMPT_ENRICH', '1') in ('1', 'true', 'True')
WAMA_PROMPT_ENRICH_MODEL = os.environ.get('WAMA_PROMPT_ENRICH_MODEL') or None

# Mode « dépannage GPU » (2026-08-28) — réduit la SUPERPOSITION de charges sur le GPU partagé
# hôte/WSL, le temps de diagnostiquer les crashs hôte pendant les montées en charge
# (INFRA_WSL_VS_WINDOWS §2026-08-28 : coupure franche Kernel-Power 41, facteur commun
# mesuré = la MONTÉE VRAM, côté hôte comme côté WSL2). Effets quand actif — et SEULEMENT quand actif :
#   ① les passes LLM de la pipeline de prompts (traduction, enrichissement) demandent à
#     Ollama de décharger son modèle aussitôt la réponse rendue (keep_alive=0) — sinon il
#     reste résident ~5 min pendant que la génération GPU monte en charge ;
#   ② les backends à sous-processus GPU (audio.cpp…) ATTENDENT que la VRAM mesurée suffise
#     avant de lancer, et échouent EN LE DISANT à l'épuisement du délai.
# Interrupteur de CONDITIONS, pas de fonctionnalité : =0 restitue le comportement nominal à
# l'octet. Posé dans .env de cet hôte (machine fragile), pas un défaut de la plateforme.
WAMA_GPU_SAFE_MODE = os.environ.get('WAMA_GPU_SAFE_MODE', '0') in ('1', 'true', 'True')

# « Prospecter » enchaîne la chaîne COMPLÈTE : candidats → bancs tiers (réseau) → jury LLM
# (GPU, file `gpu` palier basse, gouverné). Le jury avait été détaché le 2026-08-19 (crashs
# hôte) ; l'alimentation remplacée le 21/09, Fabien le rebranche le 2026-09-23. `=0` dans
# l'environnement le détache de nouveau ; `WAMA_GPU_SAFE_MODE` actif le détache aussi.
PROSPECT_ASSESS_AUTO = os.environ.get('PROSPECT_ASSESS_AUTO', '1') in ('1', 'true', 'True')

# Anthropic API Configuration (for AI Chat feature)
# Set your API key here or use ANTHROPIC_API_KEY environment variable
ANTHROPIC_API_KEY = os.environ.get('ANTHROPIC_API_KEY', None)
