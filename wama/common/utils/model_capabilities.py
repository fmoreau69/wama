"""
Vocabulaire CANONIQUE des capacités modèle (`AIModel.capabilities`) — SOURCE UNIQUE.

Contexte (audit consolidation 2026-07-01, cf. `UI_MECHANISMS_CONSOLIDATION.md` §0ter/§0quater) :
`AIModel.capabilities` est LA source unique lue par les consommateurs de génération :
  • `WamaModelCaps` (JS)          → filtre options/champs selon le modèle sélectionné ;
  • `lang_routing.py`            → décide traduction/routing via `capabilities['languages']` ;
  • `app_metadata._resolve_model`→ passe caps + type à la PromptPipeline ;
  • `model_selector`             → (à réconcilier) sélection VRAM-aware par capacité.

Mais les dicts produits par `model_registry._discover_<app>_models()` employaient un vocabulaire
HÉTÉROGÈNE (`multilingual` bool vs `languages_count` int vs `languages` array ; `native_diarization`
vs le flag backend `supports_diarization`). Ce module fige le vocabulaire commun + fournit des helpers
de lecture (dérivés) et un normaliseur des clés LEGACY — sans que chaque consommateur ré-invente la
sémantique. Module PUR (aucune dépendance Django) : importable par model_manager (producteur) ET
par common (consommateurs, ex. lang_routing) sans cycle.

Règle : `capabilities` = FAITS de capacité (ci-dessous). Le opérationnel (eta a-priori, install,
requires runtime) reste dans `AIModel.extra_info` — ne pas mélanger (divergence C1 de l'audit).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from wama.common.utils.request_memo import memo_per_page

# Sentinelle « toutes langues / agnostique » — cohérente avec lang_routing (`'*' in langs`).
ANY_LANGUAGE = "*"

#: Les clés de `capabilities` qui portent des LANGUES (décrites ci-dessous) : un seul vocabulaire.
LANGUAGE_CAPABILITIES = ("languages", "timestamp_languages", "fallback_languages")

#: Forme d'un code de langue : ISO 639 (2 ou 3 lettres minuscules), sous-étiquettes BCP 47
#: éventuelles (`zh-cn`, que le synthesizer déclare). Le vocabulaire est OUVERT — 678 codes
#: distincts au catalogue le 2026-11-06, dont l'ISO 639-3 des modèles massivement multilingues —,
#: c'est la FORME qui est fermée. Vécu le jour même : le rôle `model` a écrit `["50+ languages"]`
#: pour ACE-Step, et la proposition passait pour valide (aucune valeur existante refusée, mesuré).
_LANGUAGE_TAG = re.compile(r"[a-z]{2,3}(-[a-z0-9]{2,8})*")


def is_language_tag(value) -> bool:
    """Vrai pour un code de langue du vocabulaire (`fr`, `yue`, `zh-cn`) ou `ANY_LANGUAGE`."""
    return value == ANY_LANGUAGE or (isinstance(value, str) and bool(_LANGUAGE_TAG.fullmatch(value)))


def language_base(code) -> str:
    """La LANGUE d'un code, sans ses sous-étiquettes (`zh-cn` → `zh`, `fr_FR` → `fr`), en minuscules ;
    `*` reste `*`. La règle de COMPARAISON de deux codes (2026-12-23, accord de Fabien) : les selects
    de WAMA disent `zh-cn`, les cartes des modèles `zh` — comparés à la lettre, un profil chinois
    faisait traduire inutilement vers un modèle qui déclare `zh`. Les codes ENREGISTRÉS ne changent
    pas : les moteurs de voix attendent `zh-cn`."""
    return str(code or '').strip().lower().replace('_', '-').split('-')[0]


def speaks_language(languages, code) -> bool:
    """Vrai quand la liste `languages` (déclaration d'un modèle) couvre la langue `code` : `*`, ou la
    même langue de base (`language_base`)."""
    langs = list(languages or ())
    return ANY_LANGUAGE in langs or language_base(code) in {language_base(l) for l in langs}


def languages_outside_vocabulary(caps) -> Dict[str, list]:
    """`{clé: valeurs refusées}` des clés de langue de `caps` — une valeur qui n'est pas une liste
    est refusée entière. Lue par le validateur du manifeste `model` et par `check_model_taxonomy`."""
    out = {}
    for key in LANGUAGE_CAPABILITIES:
        value = (caps or {}).get(key) if isinstance(caps, dict) else None
        if value is None:
            continue
        off = [v for v in value if not is_language_tag(v)] if isinstance(value, list) else [value]
        if off:
            out[key] = off
    return out

#: Vocabulaire FERMÉ de `modalities` — il ne vivait que dans la description de la clé ci-dessous
#: (2026-09-19) ; `check_model_taxonomy` vérifie désormais les défauts par tâche contre lui.
MODALITIES = ("image", "video", "audio", "document", "text", "3d")   # 3d : 2026-09-30 (objets 3D)

#: Vocabulaire FERMÉ de `category` → libellé du groupe dans un select (2026-09-29). Un modèle SANS
#: catégorie reste hors groupe, en tête de liste : la catégorie distingue, elle ne range pas tout.
CATEGORY_LABELS = {"logo": "Logos"}

# ── Vocabulaire canonique : clé → description (documentation vivante) ──────────
# Les valeurs indiquent le TYPE attendu. Un modèle ne déclare que les clés pertinentes pour son type.
#: Une clé que du CODE nomme (2026-12-01) : la profondeur en mètres — la découverte l'écrit
#: (`model_registry`), un tirage l'exige (`requires`), le banc des mètres la départage. Déclarée
#: ICI, au vocabulaire, et lue de là (revérification du 2026-12-02 : elle était aussi écrite au moteur).
METRIC_DEPTH = 'metric_depth'
CANONICAL_CAPABILITIES: Dict[str, str] = {
    # Communes / structurelles
    "modalities":          "list[str] ⊂ {image,video,audio,document,text,3d} — média(s) traité(s)",
    # ⚠ Homonyme inter-mondes (question de Fabien, 2026-08-28) : `task='segment'` est la
    # segmentation SPATIALE (masques de pixels, taxonomie YOLO/SAM) — sans rapport avec le
    # type `DataType.SEGMENTS` du monde Data (portions de TEMPS bornées, cf.
    # `common/catalog/data_types.py`, type SEGMENTS, qui porte l'avertissement miroir). Les deux
    # vocabulaires ne se comparent JAMAIS par égalité de nom : un port parle en DataType,
    # un modèle parle en task, et la traduction se DÉCLARE dans le binding.
    "task":                "str — identifiant de tâche façon HF (ex. 'text-to-image', 'segment')",
    #: Les MÉTIERS d'un modèle qui en exerce plusieurs — `task` reste le principal (celui que
    #: lisent l'appariement et la sélection), `tasks` les énumère TOUS. Écrite par la découverte
    #: (`model_registry`, depuis le raccourci `tasks` des `model_config.py`) et lue par
    #: `benchmark_sync._local_categories`, qui donne alors UN BANC PAR MÉTIER au lieu d'un seul.
    #: ⚠ DÉCLARÉE ICI depuis le 2026-09-19 seulement : elle circulait sur 13 lignes (imager :
    #: les TI2V, qui font texte→vidéo ET image→vidéo) et était lue par les bancs, sans figurer
    #: au vocabulaire qui se dit « source unique ». Un audit de capacités ne la reconnaissait
    #: donc pas — exactement le trou que ce fichier existe pour fermer.
    "tasks":               "list[str] — tous les métiers exercés (`task` = le principal)",
    "languages":           "list[str] — codes ISO gérés ; ['*'] = agnostique/toutes langues",
    "context_length":      "int — fenêtre de contexte (llm/vlm)",
    #: La FICHE STRUCTURELLE d'un modèle (2026-12-23, décision de Fabien : « garde la fiche
    #: structurelle ») — écrite par la découverte Ollama (`model_registry`, fiche `/api/show`), lue
    #: par `model_quality.structural_fiche` (qui y ajoute les paramètres relevés dans les en-têtes des
    #: poids du Hub). `params_*_b` étaient écrits depuis le 2026-08-19 sans figurer ici.
    "params_total_b":      "float — paramètres totaux, en milliards (axe QUALITÉ de l'a priori)",
    "params_active_b":     "float — paramètres actifs par jeton d'un MoE, en milliards (axe COÛT)",
    "params_active_declared": "bool — actifs publiés par le tag (« 35b-a3b ») ; absent = estimés par le ratio d'experts",
    "experts_total":       "int — nombre d'experts d'un MoE",
    "experts_active":      "int — experts routés par jeton d'un MoE",
    "architecture":        "str — architecture déclarée par les poids (`general.architecture` d'un GGUF)",
    # Capacités d'un LLM/VLM — un ENSEMBLE, pas une tâche unique (cf. models.py §ModelTask :
    # « qwen3.6:35b rend [completion, vision, tools, thinking] ; `tools`/`thinking` n'ont aucun
    # équivalent HF »). Écrites par la découverte Ollama (`_capacites_canoniques`) et lues par
    # `select_model(requires=…)` / `llm_utils`. DÉCLARÉES ICI depuis le 2026-08-19 : elles
    # circulaient sans figurer au vocabulaire qui se dit « source unique » — la carte ignorait
    # l'axe LLM tout entier (relevé en répondant à la question de Fabien sur les sous-catégories).
    "completion":          "bool — génération de texte (chat/instruct) ; faux pour un embedding",
    "vision":              "bool — entrée IMAGE native (multimodal)",
    "audio":               "bool — entrée AUDIO native (gemma4 12b/e4b)",
    "tools":               "bool — appel d'outils (function calling) — décisif pour l'assistant",
    "thinking":            "bool — mode raisonnement explicite (chaîne de pensée)",
    "embedding":           "bool — produit des vecteurs, PAS du texte",
    "abilities":           "list[str] — capacités BRUTES telles que déclarées par Ollama",
    #: CATÉGORIE de présentation d'un modèle dans sa liste — un OPTGROUP du select, jamais un
    #: onglet ni un filtre (le modèle reste dans le domaine de sa tâche). Écrite par la découverte
    #: depuis la déclaration d'app (`model_registry`, « sert au groupement du <select> ») ; DÉCLARÉE
    #: ici le 2026-09-29, quand `api/models/options/?group=category` l'a lue pour l'imager.
    "category":            "str ⊂ CATEGORY_LABELS — groupe d'affichage dans le select (ex. 'logo')",
    # Capacités booléennes (préfixe supports_ — ALIGNÉ sur les flags backend)
    "supports_diarization": "bool — diarisation locuteur native (⇐ ex-`native_diarization`)",
    "supports_timestamps":  "bool — horodatage mot/segment",
    #: Une capacité peut être RESTREINTE À CERTAINES LANGUES — le booléen seul ment alors.
    #: Cas mesuré (2026-08-20) : Kokoro calcule les timestamps mot pendant la synthèse
    #: (`join_timestamps`, dérivés de `pred_dur`, donc exacts par construction) mais SEULEMENT
    #: pour l'anglais — `pipeline.py:374` teste `lang_code in 'ab'` et la branche non-anglaise
    #: yield un Result SANS `tokens`. Mettre `supports_timestamps=False` perdrait la capacité
    #: anglaise ; le mettre à True mentirait en français. D'où cette borne.
    #: ABSENTE = la capacité vaut pour toutes les langues du modèle (cas général).
    "timestamp_languages":  "list[str] — langues où `supports_timestamps` s'applique ; absent = toutes",
    #: Le PENDANT de `languages`, ajouté le 2026-08-29 : une langue peut n'être ni gérée ni
    #: refusée. Kokoro rabat 8 langues sur son pipeline anglais — il rend du son, avec une voix
    #: anglaise. Les mettre dans `languages` mentirait (le catalogue les annoncerait servies) ;
    #: les taire ferait dire à l'UI « impossible » là où un fichier sort. D'où cette 3ᵉ valeur.
    #: ABSENT = le moteur n'a pas de repli — cas général, et le défaut à préférer.
    "fallback_languages":   "list[str] — langues ACCEPTÉES par un pipeline d'emprunt, hors `languages` ; absent = aucune",
    "supports_hotwords":    "bool — biais lexical / hotwords",
    "supports_streaming":   "bool — inférence en flux (temps réel)",
    "supports_cloning":     "bool — clonage de voix (TTS)",
    #: Les VOIX PROPRES au moteur (2026-10-28, Phonon) : celles qu'il dit sans référence ni
    #: clonage. Déclarées par la classe (`VOICES`), lues par `apply_engine_flags` ; la source
    #: commune des voix les range en un groupe par modèle, montré sous CE modèle seulement.
    "voices":              "list[{value, label, language, gender}] — voix propres au moteur (TTS)",
    #: Le moteur sert le TEMPS RÉEL (voix de l'assistant, aperçus) : gardé chaud par le service
    #: vocal (`TTSBackend.keep_resident`). Lu par le choix automatique de la voix de l'assistant.
    "realtime":            "bool — gardé chaud pour le temps réel (TTS)",
    #: Délai MESURÉ avant le premier son, en secondes, dans le mode où le service vocal le sert
    #: (une phrase rendue en un fichier) — déclaré par la classe avec sa date (`first_audio_s`).
    "first_audio_s":       "float — délai mesuré avant le premier son (TTS, service vocal)",
    "supports_vad_filter":  "bool — filtre de parole (VAD) avant de transcrire, réglage `vad_mode` (ASR)",
    "supports_partial_text": "bool — le moteur rend son texte au fil de l'eau, pendant la transcription (`on_partial`, ASR)",
    "supports_clean_mode": "bool — le moteur rend, sur demande (`clean_mode`), un texte ÉDITÉ plutôt que verbatim (ASR)",
    "stems_by_query":       "bool — le séparateur rend les pistes qu'on lui NOMME, et non une liste fixe (pistes séparées)",
    "supports_score_planning": "bool — le moteur écrit une partition AVANT de la jouer (`plan_score`), en un process séparé du rendu (musique)",
    "supports_duration":   "bool — le moteur RÈGLE la durée de ce qu'il produit (réglage `duration`, musique) ; False = la chanson dure ce que ses paroles font durer",
    "supports_text_positions": "bool — l'OCR rend la boîte de chaque ligne et de chaque mot (`read_lines`), pas seulement le texte (OCR)",
    #: Fait du MODÈLE (pas du moteur : un même moteur peut servir un modèle qui chante et un qui
    #: ne chante pas), déclaré par son manifeste — 2026-10-04, réglage « Voix » du composer.
    "supports_vocals":     "bool — le modèle CHANTE des paroles balisées (musique) ; absent = instrumental seul",
    # Détection / segmentation
    "classes":             "list[str] — classes détectables (YOLO)",
    "text_promptable":     "bool — segmentation par prompt texte (SAM3)",
    # Profondeur monoculaire (2026-12-01) — le fait vit au moteur (`depth_engine.DEPTH_MODELS`,
    # `metric_scale`), la découverte le porte ici ; une plage en mètres l'exige (`requires`).
    METRIC_DEPTH:          "bool — la profondeur rendue est en MÈTRES, utilisable telle quelle ; False = à une échelle près",
    # Upscaling
    "scale":               "int — facteur d'agrandissement (x2, x4)",
    # Indices d'UI (champs de réglage pertinents pour ce moteur) — cf. enhancer
    "params":              "list[str] — noms de paramètres UI pertinents pour ce moteur",
    # Appariement card d'entrée ↔ modèles (INPUT_MODEL_MATCHING.md) : ids d'INPUT_TYPES
    # (app_modes.py). L'union sur les modèles d'une app DÉRIVE les slots de sa card d'entrée ;
    # une entrée fournie hors des inputs d'un modèle le DÉSACTIVE (avec raison, jamais caché).
    "inputs_required":     "list[str] — entrées REQUISES par le modèle (lancement gaté sinon)",
    "inputs_optional":     "list[str] — entrées ACCEPTÉES en option (ex. work_audio de MusicGen Melody)",
    #: Ce que le modèle exige des ATTRIBUTS d'une entrée (2026-09-30) — le rôle ne suffit pas
    #: toujours : TalkingHead prend un `work_object3d`, mais seulement riggé et au visage ARKit ;
    #: un maillage TripoSR (non riggé) a le bon rôle et ne fera jamais parler personne. Les
    #: attributs sont ceux de la nature (construction A′, `media_library/natures.py`), MESURÉS dans
    #: le fichier ; le verdict est `natures.asset_accepts` (3 états : requis manquant → refus,
    #: souhaité manquant → avertissement ; jamais caché, règle §6.7).
    "input_attributes":    "dict[token, {require: {attr: valeur|[valeurs]}, prefer: {…}}] — exigences "
                           "sur les ATTRIBUTS d'une entrée (nature A′), jugées par asset_accepts",
    #: Une ÉTAPE INTERNE de la chaîne d'une app (2026-09-29) : CodeFormer restaure les visages
    #: des images que MuseTalk vient de produire — ses entrées sont fabriquées par la chaîne,
    #: jamais fournies par l'utilisateur. Ses `inputs_*` restent vrais POUR LE MODÈLE, mais il
    #: n'ouvre aucun port d'entrée à l'app (`app_input_ports`). Mesuré avant : l'avatarizer
    #: exposait un faux port « Fichier de travail », venu de lui seul (question de Fabien).
    "pipeline_stage":      "bool — étape interne d'une chaîne d'app : n'ouvre aucun port d'entrée",
    # Limites NATIVES d'un modèle vidéo (2026-09-23, Fabien : « les paramètres modale/inspecteur
    # tirent leurs infos des capacités des modèles »). Déclarées par l'app (`model_config`),
    # transportées par la découverte, lues par l'écran (`WamaParams`, `cap_from`) ET par la
    # tâche — un seul fait pour les deux. Avant, la tâche les codait en dur par moteur et
    # l'écran ne les connaissait pas : 15 s proposées, 5 produites.
    "fps":                 "int — cadence NATIVE (images/s) d'un modèle vidéo ; imposée à la sortie",
    "max_frames":          "int — images produites au plus en UN passage",
    "max_duration_s":      "float — durée native maximale d'UNE sortie (vidéo : max_frames / fps ; "
                           "audio : le `max_duration` déclaré) : borne la zone NATIVE",
    "native_resolution":   "str 'LxH' — résolution d'entraînement ; en dessous la qualité baisse",
    #: Bornes de TAILLE de sortie d'un modèle image (2026-09-30), toutes sources confondues :
    #: déclaration d'app (`model_config`), manifeste d'un modèle installé, fait mécanique lu
    #: dans ses fichiers. Égales = résolution FIXE (Supra2-IMG : 256). Lues par l'écran
    #: (tailles proposées) — elles remplacent la table `MODEL_RESOLUTION_CONFIG` de l'imager,
    #: qui redéclarait par identifiant nu ce que les déclarations portaient déjà.
    "min_resolution":      "int — plus petit côté accepté (px)",
    "max_resolution":      "int — plus grand côté accepté (px) ; égal à min = résolution FIXE",
    #: Comment le modèle va AU-DELÀ de `max_duration_s` — absent = il ne va pas au-delà (la
    #: durée est bornée). 'segments' = passages image→vidéo enchaînés, chacun repartant de la
    #: dernière image du précédent : c'est une EXTRAPOLATION, la continuité n'est pas garantie.
    "duration_extension":  "str — 'continuation' (le segment suivant reprend les dernières images : "
                           "mouvement continu) | 'segments' (repart d'UNE image : extrapolé) ; absent = borné",
    "continuation_frames": "int — images de la fin d'un passage qui conditionnent le suivant (continuation)",
    #: Réglages d'ÉCHANTILLONNAGE recommandés par l'éditeur (2026-09-24) — un modèle DISTILLÉ se
    #: dégrade avec les réglages d'un modèle plein (LTX distillé lancé à 30 pas / guidage 15).
    #: Rappelés sous les champs (`cap_from`, mode note), pas imposés : c'est le rôle du backend
    #: quand la distillation l'exige (FastWan DMD).
    "recommended_steps":    "int — nombre de pas recommandé par l'éditeur",
    "recommended_guidance": "float — guidage (CFG) recommandé ; 1.0 = sans guidage",
    #: Photo → objet 3D (2026-12-30) : la place de l'objet dans l'image que CE modèle attend, mesurée ou publiée.
    #: Sa finesse aussi : le côté du volume qu'il remplit, en cases (TripoSR 64 à 512, TRELLIS.2 512 à 1536).
    "recommended_mesh_resolution": "int — côté du volume 3D conseillé par l'éditeur, en cases ; celui qui s'applique sans réglage",
    "min_mesh_resolution": "int — plus petit côté du volume 3D que le modèle remplit",
    "max_mesh_resolution": "int — plus grand côté du volume 3D que le modèle remplit",
    "recommended_foreground_ratio": "float — part du cadre à donner à l'objet (0,5 à 1) ; celle qui s'applique sans réglage",
    #: La TEMPÉRATURE d'échantillonnage (2026-10-21, Fabien : « une notion générale aux modèles
    #: IA quels que soient leur type ») — tout modèle qui TIRE sa sortie la lit : conversation,
    #: vision, voix, musique. Qu'il la lise se dit dans `params` (le nom `TEMPERATURE`) ; la valeur
    #: de l'éditeur, ici — celle que le moteur applique quand rien n'est demandé. Rappelée sous le
    #: réglage (`cap_from`, mode note) ; absente ou nulle = l'éditeur n'en publie pas.
    "recommended_temperature": "float — température recommandée par l'éditeur ; celle qui s'applique sans réglage",
    "max_temperature":     "float — température la plus haute que le moteur accepte (Anthropic : 1) ; borne le réglage",
    #: La plus basse (2026-10-21) : absente = 0, où le modèle prend toujours le choix le plus
    #: probable — même entrée, même résultat. Bark ne descend pas à 0 (il divise par elle).
    "min_temperature":     "float — température la plus basse que le moteur accepte ; absente = 0 (reproductible)",
    #: Même résultat à chaque lancement QUEL QUE SOIT le réglage : le modèle ne tire pas (Kokoro,
    #: BLIP en faisceau) ou tire avec une graine fixe (YuE). Dit sous le réglage de température.
    "reproducible":        "bool — même entrée, même résultat, quel que soit le réglage",
    #: Le TOP P de l'éditeur (2026-10-22) — celui qui s'applique sans réglage. Qu'il le lise se dit
    #: dans `params` (`TOP_P`), comme la graine (`SEED`) et la température.
    "recommended_top_p":   "float — top_p recommandé par l'éditeur ; celui qui s'applique sans réglage",
}

#: Le nom du réglage de température, dans `params` comme dans les schémas (`temperature_param`).
TEMPERATURE = "temperature"
#: La graine et le top_p (2026-10-22, `seed_param` / `top_p_param`) : leur nom dans `params`.
SEED = "seed"
TOP_P = "top_p"


def reads_temperature(caps: Dict[str, Any]) -> bool:
    """La fiche dit-elle que le modèle LIT la température ? (son nom dans `params`)."""
    return TEMPERATURE in ((caps or {}).get("params") or [])


def ollama_parameter(parameters: str, name: str):
    """Un réglage numérique du fichier de modèle d'Ollama (`/api/show` → `parameters`, une ligne
    « temperature 1 », « top_p 0.95 » parmi d'autres), ou None s'il n'en déclare pas."""
    for line in (parameters or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == name:
            try:
                return float(parts[1])
            except ValueError:
                return None
    return None


def ollama_recommended_temperature(parameters: str):
    """La température du fichier de modèle d'Ollama, ou None. MESURÉ le 2026-10-21 : gemma4 et
    qwen3.5 publient 1, glm-ocr 0, translategemma rien."""
    return ollama_parameter(parameters, TEMPERATURE)


def sampling_caps_from_declaration(config: Dict[str, Any]) -> Dict[str, Any]:
    """`recommended_steps` / `recommended_guidance` depuis `default_steps` /
    `default_guidance_scale` d'une déclaration d'app (image comme vidéo) ; et la température
    (`default_temperature`, tout modèle qui échantillonne — voix, musique…) : le modèle la LIT
    (`params`) et l'éditeur la recommande."""
    out: Dict[str, Any] = {}
    if config.get("default_steps"):
        out["recommended_steps"] = int(config["default_steps"])
    if config.get("default_guidance_scale") is not None:
        out["recommended_guidance"] = float(config["default_guidance_scale"])
    if config.get("default_temperature") is not None:
        out["recommended_temperature"] = float(config["default_temperature"])
        out["params"] = [*(config.get("params") or []), TEMPERATURE]
    return out


def duration_caps_from_declaration(config: Dict[str, Any]) -> Dict[str, Any]:
    """`max_duration_s` depuis le `max_duration` (secondes) d'une déclaration d'app — les modèles
    AUDIO (composer : MusicGen 30 s, Music 3 300 s). La même traduction sert la découverte (donc
    l'écran, par `cap_from`) ET la tâche qui plafonne la durée au lancement : un seul fait pour
    les deux. Avant (2026-10-02) la tâche lisait la déclaration et l'écran ne la connaissait pas :
    10 min proposées au curseur, 30 s produites."""
    value = config.get("max_duration")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return {"max_duration_s": float(value)}
    return {}


def video_caps_from_declaration(config: Dict[str, Any], tokens=()) -> Dict[str, Any]:
    """Les capacités VIDÉO tirées d'une déclaration d'app (`fps`, `max_frames`, `resolution`
    'LxH') — la traduction vit ICI et non dans la boucle de découverte, pour être testable sans
    la recopier (leçon de `derive_inputs_from_tasks`). La prolongation par segments n'est
    déclarée que pour un modèle qui fait IMAGE→VIDÉO (jeton `i2v`) : c'est elle qui repart de
    la dernière image. Un modèle texte→vidéo seul reste borné."""
    out: Dict[str, Any] = {}
    fps, max_frames = config.get("fps"), config.get("max_frames")
    if fps:
        out["fps"] = int(fps)
    if max_frames:
        out["max_frames"] = int(max_frames)
    if fps and max_frames:
        out["max_duration_s"] = round(float(max_frames) / float(fps), 2)
        # La CONTINUATION prime : déclarée par l'app quand le moteur sait se conditionner sur
        # plusieurs images (LTX). Sinon, un modèle image→vidéo peut repartir d'UNE image.
        if config.get("continuation_frames"):
            out["duration_extension"] = "continuation"
            out["continuation_frames"] = int(config["continuation_frames"])
        elif "i2v" in set(tokens or ()):
            out["duration_extension"] = "segments"
    out.update(resolution_caps_from_declaration(config))
    return out


def resolution_caps_from_declaration(config: Dict[str, Any]) -> Dict[str, Any]:
    """`native_resolution` / `min_resolution` / `max_resolution` tirés d'une déclaration (image
    comme vidéo) — la traduction UNIQUE (2026-09-30 ; elle vivait dans la seule branche vidéo).

    `resolution` accepte les deux formes des déclarations : 'LxH' = taille native ; un entier N =
    le plus grand côté (`max_resolution`), jamais un défaut — générer en 2048 par défaut serait
    lent et hasardeux : la taille par défaut d'un tel modèle est celle des bornes par défaut
    (`size_config`)."""
    out: Dict[str, Any] = {}
    res = config.get("resolution")
    if isinstance(res, str) and "x" in res.lower():
        out["native_resolution"] = res.lower()
    elif isinstance(res, (int, float)) and not isinstance(res, bool) and res > 0:
        out["max_resolution"] = int(res)
    for key in ("min_resolution", "max_resolution"):
        value = config.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            out[key] = int(value)
    return out


def resolution_bounds(caps: Dict[str, Any]) -> Dict[str, Any]:
    """Les bornes de taille d'un modèle, lues UNE fois : `{native: (L, H) | None, min, max,
    fixed}` (None si non déclaré). Lecteur commun de l'écran et de la tâche — un modèle à
    résolution FIXE (min == max) ne se propose qu'à sa taille."""
    caps = caps or {}
    native = None
    w, sep, h = str(caps.get("native_resolution") or "").lower().partition("x")
    if sep and w.isdigit() and h.isdigit():
        native = (int(w), int(h))
    lo, hi = caps.get("min_resolution"), caps.get("max_resolution")
    lo = int(lo) if lo else None
    hi = int(hi) if hi else None
    return {"native": native, "min": lo, "max": hi,
            "fixed": bool(lo and hi and lo == hi)}


# ── Les TAILLES qu'un modèle d'image accepte (2026-11-29) ─────────────────────────────────────
# Le choix de taille d'une image générée, lu des bornes ci-dessus. La règle vivait dans l'imager
# (`imager/models.py`, `get_recommended_resolutions`, 2026-09-30) et ne servait que son widget écrit
# à la main ; elle est ici depuis que la taille est un réglage du SCHÉMA (`width`/`height`, liaison
# `cap_from` de mode `sizes`) : la route commune `common:api_model_sizes` la sert à toute surface
# (volet, ⚙, Studio), et l'imager la lit encore pour son endpoint et l'outil de l'assistant.

#: Préréglages de taille, par ratio — `{« LxH »: {width, height, label, ratio}}`.
IMAGE_SIZE_PRESETS = {
    # Carré (1:1)
    "512x512": {"width": 512, "height": 512, "label": "512x512 (1:1)", "ratio": "1:1"},
    "768x768": {"width": 768, "height": 768, "label": "768x768 (1:1)", "ratio": "1:1"},
    "1024x1024": {"width": 1024, "height": 1024, "label": "1024x1024 (1:1)", "ratio": "1:1"},
    "2048x2048": {"width": 2048, "height": 2048, "label": "2048x2048 (1:1) 2K", "ratio": "1:1"},
    # Paysage 16:9
    "896x512": {"width": 896, "height": 512, "label": "896x512 (16:9)", "ratio": "16:9"},
    "1344x768": {"width": 1344, "height": 768, "label": "1344x768 (16:9)", "ratio": "16:9"},
    "1920x1088": {"width": 1920, "height": 1088, "label": "1920x1088 (16:9) HD", "ratio": "16:9"},
    "2048x1152": {"width": 2048, "height": 1152, "label": "2048x1152 (16:9) 2K", "ratio": "16:9"},
    # Portrait 9:16
    "512x896": {"width": 512, "height": 896, "label": "512x896 (9:16)", "ratio": "9:16"},
    "768x1344": {"width": 768, "height": 1344, "label": "768x1344 (9:16)", "ratio": "9:16"},
    "1088x1920": {"width": 1088, "height": 1920, "label": "1088x1920 (9:16) HD", "ratio": "9:16"},
    "1152x2048": {"width": 1152, "height": 2048, "label": "1152x2048 (9:16) 2K", "ratio": "9:16"},
    # Paysage 4:3
    "680x512": {"width": 680, "height": 512, "label": "680x512 (4:3)", "ratio": "4:3"},
    "1024x768": {"width": 1024, "height": 768, "label": "1024x768 (4:3)", "ratio": "4:3"},
    # Portrait 3:4
    "512x680": {"width": 512, "height": 680, "label": "512x680 (3:4)", "ratio": "3:4"},
    "768x1024": {"width": 768, "height": 1024, "label": "768x1024 (3:4)", "ratio": "3:4"},
    # Cinématique 21:9
    "1192x512": {"width": 1192, "height": 512, "label": "1192x512 (21:9)", "ratio": "21:9"},
    "2048x880": {"width": 2048, "height": 880, "label": "2048x880 (21:9) 2K", "ratio": "21:9"},
}

#: Bornes d'un modèle qui n'en déclare AUCUNE — celles de l'ancienne table de l'imager.
DEFAULT_SIZE_BOUNDS = {"min": 256, "max": 1024, "native": (512, 512)}


def size_config(caps: Dict[str, Any]) -> Dict[str, Any]:
    """`{min_size, max_size, default, fixed}` d'un modèle, tirés de ses CAPACITÉS
    (`resolution_bounds`) ; les bornes par défaut pour un modèle qui n'en déclare aucune."""
    bounds = resolution_bounds(caps)
    lo = bounds["min"] or DEFAULT_SIZE_BOUNDS["min"]
    hi = bounds["max"] or (max(bounds["native"]) if bounds["native"] else DEFAULT_SIZE_BOUNDS["max"])
    native = bounds["native"] or ((hi, hi) if bounds["fixed"] else DEFAULT_SIZE_BOUNDS["native"])
    return {"min_size": lo, "max_size": hi, "default": f"{native[0]}x{native[1]}",
            "fixed": bounds["fixed"]}


def recommended_sizes(caps: Dict[str, Any], reference_size=None) -> List[Dict[str, Any]]:
    """Les tailles qu'un modèle accepte : la NATIVE d'abord, puis les préréglages dont le PLUS
    GRAND côté tient dans ses bornes. Un modèle à résolution FIXE ne se propose qu'à sa taille —
    même si aucun préréglage ne la porte (256×256).

    `reference_size` (L, H) : l'élément est guidé par une image — la taille de l'image d'ENTRÉE
    est proposée en tête, ramenée aux bornes du modèle par la même règle que la tâche
    (`size_following_reference`, 2026-11-02)."""
    config = size_config(caps)
    lo, hi, default = config["min_size"], config["max_size"], config["default"]
    w, _, h = default.partition("x")
    native = {"key": default, "width": int(w), "height": int(h),
              "label": f"{w}x{h} (natif)", "ratio": ""}
    if config["fixed"]:
        return [native]
    presets = [{"key": key, **p} for key, p in IMAGE_SIZE_PRESETS.items()
               if lo <= max(p["width"], p["height"]) <= hi]
    rest = [p for p in presets if p["key"] != default]
    first = next((p for p in presets if p["key"] == default), native)
    if not reference_size:
        return [first] + rest
    from wama.common.backends.image_generation_base import size_following_reference
    rw, rh = size_following_reference(reference_size, reference_size, min_side=lo, max_side=hi)
    from_input = {"key": f"{rw}x{rh}", "width": rw, "height": rh, "ratio": "",
                  "label": f"{rw}x{rh} (taille de l'image d'entrée)", "reference": True}
    return [from_input] + [p for p in [first] + rest if p["key"] != from_input["key"]]


def size_choice(caps: Dict[str, Any], width, height) -> "str | None":
    """La taille « LxH » qu'un élément MONTRE sous ce modèle : la sienne si elle est offerte, ou si
    elle tient dans les bornes d'un modèle qui n'impose pas la sienne ; sinon la première offerte
    (la native). Jumeau serveur de `wama-params.js::sizeChoice` (2026-12-01) — la naissance d'un
    élément pose la même taille que l'écran quand on choisit ce modèle."""
    sizes = recommended_sizes(caps)
    config = size_config(caps)
    current = f"{width}x{height}"
    if any(s["key"] == current for s in sizes):
        return current
    try:
        w, h = int(width), int(height)
    except (TypeError, ValueError):
        w = h = 0
    side = max(w, h)
    fits = (w > 0 and h > 0 and not config["fixed"] and side >= config["min_size"]
            and side <= config["max_size"])
    return current if fits else (sizes[0]["key"] if sizes else None)


def video_limits(caps: Dict[str, Any]) -> Dict[str, Any]:
    """Les limites vidéo d'un modèle, lues UNE fois : `{fps, max_frames, max_duration_s,
    extension}` (valeurs None si non déclarées). Lecteur commun de la tâche et des tests —
    la même lecture que l'écran fait en JS sur les mêmes clés."""
    caps = caps or {}
    fps = caps.get("fps")
    max_frames = caps.get("max_frames")
    max_s = caps.get("max_duration_s")
    if max_s is None and fps and max_frames:
        max_s = round(float(max_frames) / float(fps), 2)
    return {"fps": fps, "max_frames": max_frames, "max_duration_s": max_s,
            "extension": caps.get("duration_extension"),
            "continuation_frames": caps.get("continuation_frames")}

# Clés LEGACY → remplacement canonique (pour normaliser les dicts existants).
#   `multilingual`/`languages_count` = MORTES (aucun lecteur) → converties en `languages` si possible.
_LEGACY_KEYS = {
    "native_diarization": "supports_diarization",
}


# ── Helpers de LECTURE (dérivés — les consommateurs passent par ici, pas de sémantique dupliquée) ──
def get_languages(caps: Dict[str, Any]) -> List[str]:
    """Langues gérées, ou [] si non déclaré (le repli par type est géré par lang_routing)."""
    v = (caps or {}).get("languages")
    return list(v) if isinstance(v, (list, tuple)) else ([] if v is None else [str(v)])


def is_multilingual(caps: Dict[str, Any]) -> bool:
    """Vrai si le modèle gère >1 langue ou est agnostique ('*'). Remplace l'ex-clé `multilingual`."""
    langs = get_languages(caps)
    return ANY_LANGUAGE in langs or len(langs) > 1


def languages_count(caps: Dict[str, Any]) -> int:
    """Nombre de langues déclarées (0 si inconnu). Remplace l'ex-clé `languages_count`."""
    langs = [l for l in get_languages(caps) if l != ANY_LANGUAGE]
    return len(langs)


def supports(caps: Dict[str, Any], flag: str) -> bool:
    """Lecture booléenne tolérante d'un `supports_*` (ex. supports('supports_cloning'))."""
    return bool((caps or {}).get(flag))


def catalog_capabilities(model_key: str) -> Dict[str, Any]:
    """Les capacités d'UN modèle telles que le catalogue les porte (`AIModel.capabilities`) — `{}`
    pour une clé vide, inconnue ou un catalogue illisible. LA lecture des capacités d'une clé
    (2026-11-05) : le pipeline d'une app y juge ce qu'un process exige de son modèle
    (`ProcessSpec.needs`), et le composer y lisait chacune à sa manière (`vocals.sings`,
    `model_choice._catalog_task`)."""
    return dict(_capabilities_row(model_key)) if model_key else {}


@memo_per_page
def _capabilities_row(model_key: str) -> Dict[str, Any]:
    try:
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=model_key).only('capabilities').first()
        return (row.capabilities or {}) if row else {}
    except Exception:
        return {}


def supports_timestamps_for(caps: Dict[str, Any], lang: str) -> bool:
    """
    Horodatage mot disponible POUR CETTE LANGUE.

    `supports_timestamps` seul ne suffit pas quand la capacité est bornée par
    `timestamp_languages` (cf. le vocabulaire ci-dessus, cas Kokoro). Les consommateurs
    passent par ici plutôt que de relire les deux clés — sinon la borne se perd au
    premier appelant qui l'ignore.

    Borne absente → la capacité vaut pour toutes les langues (cas général).
    """
    if not supports(caps, "supports_timestamps"):
        return False
    bornes = (caps or {}).get("timestamp_languages")
    if not isinstance(bornes, (list, tuple)) or not bornes:
        return True
    return speaks_language(bornes, lang or "")


# ── AUTORITÉ du moteur sur les flags qu'il DÉCLARE ─────────────────────────────────────────
def declared_engine_flag(cls, flag: str):
    """Valeur d'un `supports_*` telle que la classe de moteur la DÉCLARE — ou `None`.

    ⚠ « Déclare » n'est pas « porte ». Le contrat commun (`backends/base.py`) pose tous les
    flags à False par défaut — *« un backend ne promet rien tant qu'il ne l'a pas déclaré »*.
    Ce défaut est un SILENCE, pas un fait : il ne doit jamais contredire ce qu'un manifeste a
    pu établir. On remonte donc la MRO jusqu'au contrat, et on ne rend une valeur que si une
    classe EN DESSOUS du contrat l'a écrite dans son propre corps.

    Ce qui a motivé cette distinction (2026-09-12, mesuré sur le catalogue) : `Audio8Backend`
    déclare `supports_cloning = False` avec sa raison (l'API exige le transcript de la
    référence, que le flux de voix WAMA ne porte pas — promettre le clonage serait mentir) ;
    la ligne de catalogue disait `True`, héritée d'un manifeste antérieur au backend. L'UI
    offrait les voix clonées, le moteur les ignorait en silence. `Qwen3TTSBackend` : même
    déclaration, catalogue muet — même effet.
    """
    from wama.common.backends.base import BaseModelBackend      # paresseux : utilitaire feuille
    for klass in getattr(cls, "__mro__", ()):
        if klass is BaseModelBackend:
            return None                       # atteint le contrat : rien de déclaré en dessous
        if flag in vars(klass):
            return bool(vars(klass)[flag])
    return None


def declared_engine_value(cls, name: str):
    """`(déclaré, valeur)` d'un attribut que la classe de moteur écrit dans son PROPRE corps (ou
    celui d'une classe sous le contrat) — `(False, None)` s'il n'est que le défaut du contrat.
    Le pendant de `declared_engine_flag` pour une valeur qui n'est pas un booléen : `None` y est
    une déclaration (« ne la lit pas »), pas un silence."""
    from wama.common.backends.base import BaseModelBackend      # paresseux : utilitaire feuille
    for klass in getattr(cls, "__mro__", ()):
        if klass is BaseModelBackend:
            return False, None
        if name in vars(klass):
            return True, vars(klass)[name]
    return False, None


def _engine_temperature(caps: Dict[str, Any], cls) -> Dict[str, Any]:
    """La TEMPÉRATURE telle que le moteur la DÉCLARE (`default_temperature`, 2026-10-21) : il la lit
    (`params` ∋ `temperature`) et l'applique par défaut (`recommended_temperature`), ou il ne la
    lit pas (déclarée `None` : retirée des `params`, écrite nulle — la synchronisation fusionne clé
    par clé). Rien de déclaré : rien d'affirmé, `caps` intact."""
    for name in ("min_temperature", "reproducible"):
        declared, value = declared_engine_value(cls, name)
        if declared:
            caps[name] = value
    declared, value = declared_engine_value(cls, "default_temperature")
    if not declared:
        return caps
    params = [p for p in (caps.get("params") or []) if p != TEMPERATURE]
    if value is not None:
        params.append(TEMPERATURE)
    caps["params"] = params
    caps["recommended_temperature"] = None if value is None else float(value)
    return caps


def _engine_seed_top_p(caps: Dict[str, Any], cls) -> Dict[str, Any]:
    """La GRAINE et le TOP P tels que le moteur les DÉCLARE (2026-10-22), la règle de
    `_engine_temperature` : `reads_seed` (vrai : `params` ∋ `seed` ; faux : retirée) ;
    `default_top_p` (une valeur : il le lit et l'applique par défaut, `recommended_top_p` ; `None` :
    il ne le lit pas). Rien de déclaré : `caps` intact sur ce point."""
    declared, reads = declared_engine_value(cls, "reads_seed")
    if declared and reads is not None:
        params = [p for p in (caps.get("params") or []) if p != SEED]
        caps["params"] = params + ([SEED] if reads else [])
    declared, value = declared_engine_value(cls, "default_top_p")
    if declared:
        params = [p for p in (caps.get("params") or []) if p != TOP_P]
        caps["params"] = params + ([TOP_P] if value is not None else [])
        caps["recommended_top_p"] = None if value is None else float(value)
    return caps


def _engine_settings(caps: Dict[str, Any], cls) -> Dict[str, Any]:
    """Les autres réglages que le moteur DÉCLARE lire (`reads_settings`, 2026-12-01), ajoutés à ses
    `params` — la capacité que lit la liaison `cap_from` de mode `reads`. Rien de déclaré : `caps`
    intact."""
    declared, names = declared_engine_value(cls, "reads_settings")
    if declared and names:
        params = list(caps.get("params") or [])
        caps["params"] = params + [n for n in names if n not in params]
    return caps


def _engine_voice(caps: Dict[str, Any], cls) -> Dict[str, Any]:
    """Ce que le moteur DÉCLARE de sa voix (2026-10-28) : ses voix propres (`VOICES`), le temps réel
    (`keep_resident`) et le délai mesuré avant le premier son (`first_audio_s`). Rien de déclaré :
    `caps` intact sur ce point — la règle des autres valeurs."""
    declared, voices = declared_engine_value(cls, "VOICES")
    if declared:
        caps["voices"] = [{k: v[k] for k in ("value", "label", "language", "gender") if v.get(k)}
                          for v in (voices or ())]
    # `keep_resident` a un défaut dans le contrat des voix (`TTSBackend`, faux) : seul un moteur qui
    # l'écrit lui-même dit quelque chose — le défaut n'affirme rien.
    from wama.common.backends.tts_base import TTSBackend
    resident = next((vars(k)["keep_resident"] for k in getattr(cls, "__mro__", ())
                     if k is not TTSBackend and "keep_resident" in vars(k)
                     and issubclass(k, TTSBackend)), None)
    if resident is not None:
        caps["realtime"] = bool(resident)
    declared, first = declared_engine_value(cls, "first_audio_s")
    if declared and first is not None:
        caps["first_audio_s"] = float(first)
    return caps


#: Les ÉTAPES que le moteur sait jouer seules, appelées par la chaîne d'une app en un process à part
#: (`plan_score` du composer) — des faits du MOTEUR, écrits sur la fiche par `apply_engine_flags`
#: (2026-11-06) : le process qui les exige les lit au catalogue (`ProcessSpec.needs`), comme la
#: page, et non plus sur la classe qu'il résout lui-même. ⚠ `supports_text_positions` est de la
#: même nature, mais le process d'OCR choisit encore ses moteurs sur la classe
#: (`ocr_process.positioned_ocr_keys`) : il entrera ici avec son portage.
ENGINE_STEP_FLAGS = ("supports_score_planning",)

#: Ce que le moteur dit de SA FAÇON de rendre, qui n'est ni une étape ni un réglage (2026-12-12,
#: rangé à part le 2026-12-13) : le texte rendu au fil de l'eau. Écrit sur la fiche pour qu'une page
#: le lise sans charger la classe ; la card, elle, le lit sur le moteur qu'elle a en main pendant la
#: transcription (`transcriber.workers.partial_text_said`).
ENGINE_RENDERING_FLAGS = ("supports_partial_text",)

#: Les RÉGLAGES que le moteur dit régler ou non, par un booléen (2026-12-06) — écrits sur la fiche
#: comme les étapes, lus par la liaison `cap_from` de mode `reads`. Un booléen et non un nom dans
#: `params` quand le réglage vaut pour presque tous les moteurs d'une famille : vrai déclaré une
#: fois sur leur contrat, faux par l'exception, et une ligne pas encore réalignée n'est jamais
#: grisée (l'écran ne grise pas sur une absence).
ENGINE_SETTING_FLAGS = ("supports_duration",)

#: Ce qu'un moteur DÉCLARE et qu'UN de ses modèles peut dire autrement (2026-11-17) : la valeur de
#: la classe vaut pour tous ses modèles, `SUPPORTED_MODELS[<id>]['capabilities']` la précise pour
#: l'un d'eux — un moteur PARTAGÉ (NeMo sert Parakeet, sans texte édité, et Fluid Speech, avec).
MODEL_FLAGS = ("supports_clean_mode",)


def declared_model(cls, model_key: str = "") -> Dict[str, Any]:
    """L'entrée `SUPPORTED_MODELS` d'UN modèle sur la classe de son moteur, désigné par sa clé de
    catalogue — `{}` sinon. Elle se reconnaît comme la résolution la reconnaît : la clé entière (`model_key` de l'entrée) ou son dernier segment
    (`model_keys.backend_model_id`, la règle de `backend_for_model`)."""
    supported = getattr(cls, "SUPPORTED_MODELS", None)
    if not model_key or not isinstance(supported, dict):
        return {}
    from wama.common.utils.model_keys import backend_model_id
    short = backend_model_id(model_key)
    for key, spec in supported.items():
        if not isinstance(spec, dict):
            continue
        if model_key in (spec.get("model_key"), key) or key == short:
            return dict(spec)
    return {}


def declared_model_capabilities(cls, model_key: str = "") -> Dict[str, Any]:
    """Les capacités qu'un moteur déclare pour UN de ses modèles (`SUPPORTED_MODELS[…]
    ['capabilities']`), `{}` sans elles."""
    return dict(declared_model(cls, model_key).get("capabilities") or {})


def apply_engine_flags(caps: Dict[str, Any], cls, model_key: str = "") -> Dict[str, Any]:
    """Réaligne `caps` sur ce que la classe de moteur DÉCLARE — rend un NOUVEAU dict.

    Règle, dans le vocabulaire du dépôt (`merged_capabilities`, ex-`_capabilities_projectable`, 2026-08-31) : *« c'est la
    DÉCOUVERTE qui fait autorité — elle lit les flags sur les classes de backend ; on ne comble
    qu'un vide, on ne conteste jamais un fait »*. Le FAIT, quand il existe, est la déclaration
    du moteur ; le manifeste ne garde autorité que là où aucune classe ne se résout.

    Aujourd'hui la règle porte le CLONAGE, seul flag dont la contradiction avait une
    conséquence visible ; `inputs_optional` suit, parce que `reference_voice` n'est rien
    d'autre que « ce moteur accepte une voix à imiter » (INPUT_MODEL_MATCHING.md). Et la
    TEMPÉRATURE depuis le 2026-10-21 (`_engine_temperature`) : le moteur dit s'il la lit ; la
    graine et le top_p depuis le 2026-10-22 (`_engine_seed_top_p`). Les ÉTAPES qu'un process
    exige du moteur depuis le 2026-11-06 (`ENGINE_STEP_FLAGS`), et les réglages qu'il dit régler
    ou non depuis le 2026-12-06 (`ENGINE_SETTING_FLAGS`), et sa façon de rendre depuis le
    2026-12-12 (`ENGINE_RENDERING_FLAGS`). Et ce qu'il dit de UN de ses
    modèles depuis le 2026-11-17 (`MODEL_FLAGS`, `model_key` : la clé de la ligne réalignée). Et
    les autres réglages qu'il lit depuis le 2026-12-01 (`reads_settings`, `_engine_settings`).
    Les autres flags (`supports_timestamps`…) restent posés « seulement s'ils sont vrais » par la
    découverte — sémantique différente, hors de cette règle.
    """
    caps = _engine_settings(_engine_voice(_engine_seed_top_p(
        _engine_temperature(dict(caps or {}), cls), cls), cls), cls)
    for flag in ENGINE_STEP_FLAGS + ENGINE_SETTING_FLAGS + ENGINE_RENDERING_FLAGS:
        declared = declared_engine_flag(cls, flag)
        if declared is not None:
            caps[flag] = declared
    for_model = declared_model_capabilities(cls, model_key)
    for flag in MODEL_FLAGS:
        declared = bool(for_model[flag]) if flag in for_model else declared_engine_flag(cls, flag)
        if declared is not None:
            caps[flag] = declared
    declare = declared_engine_flag(cls, "supports_cloning")
    if declare is None:
        return caps                           # défaut de base seulement : on ne conteste rien
    caps["supports_cloning"] = declare
    optionnels = [x for x in (caps.get("inputs_optional") or []) if x != "reference_voice"]
    if declare:
        optionnels.append("reference_voice")
    if optionnels or "inputs_optional" in caps:
        caps["inputs_optional"] = optionnels
    return caps


# ── NORMALISATION des dicts LEGACY vers le vocabulaire canonique ──────────────
def normalize_capabilities(raw: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convertit un dict `capabilities` produit avec des clés legacy vers le vocabulaire canonique.

    - `native_diarization` → `supports_diarization`
    - `multilingual`(bool)/`languages_count`(int) → supprimées (mortes) ; si `languages` absent et
      `multilingual` True, on pose `languages=['*']` (agnostique) pour rester exploitable par lang_routing.
    - clés inconnues : conservées telles quelles (pas de perte — on ne « retire » rien silencieusement).
    """
    out: Dict[str, Any] = {}
    raw = raw or {}
    multilingual = bool(raw.get("multilingual"))
    for k, v in raw.items():
        if k in ("multilingual", "languages_count"):
            continue  # mortes — dérivées désormais depuis `languages`
        out[_LEGACY_KEYS.get(k, k)] = v
    if "languages" not in out and multilingual:
        out["languages"] = [ANY_LANGUAGE]
    return out


def is_canonical_key(key: str) -> bool:
    """Vrai si `key` fait partie du vocabulaire canonique (utilitaire d'audit/tests)."""
    return key in CANONICAL_CAPABILITIES


#: Jetons du raccourci `tasks` déclaré par app dans `model_config.py`. `style` a été ajouté le
#: 2026-09-11 (cf. `derive_inputs_from_tasks`).
TASK_TOKENS = ('t2i', 't2v', 'i2v', 'edit', 'i2i', 'style')

#: Les jetons qui décrivent une tâche de GÉNÉRATION. `style` n'en est pas une : un modèle à
#: transfert de style reste text-to-image, il accepte une entrée de conditionnement en plus.
GENERATIVE_TOKENS = ('t2i', 't2v', 'i2v', 'edit', 'i2i')


def derive_inputs_from_tasks(tasks: str, is_video: bool = False) -> Dict[str, Any]:
    """`tasks` (raccourci d'app) → vocabulaire CANONIQUE : task + entrées consommées.

    Extraite de `model_registry` le 2026-09-11, quand le jeton `style` y a été ajouté : la
    règle vivait au milieu d'une boucle de découverte de 400 lignes, donc la seule façon de la
    tester était d'en RECOPIER la logique — et une copie dérive de sa source sans rien dire.

    ⚠ `style` est le jeton qui MANQUAIT, et son absence était structurante. La dérivation ne
    savait produire que `work_image` : un modèle à transfert de style (IP-Adapter, ControlNet)
    aurait vu son image classée en fichier de TRAVAIL — « l'image qu'on édite » au lieu de
    « l'image qui guide ». Conséquence mesurée avant l'ajout : `reference_image` était déclaré
    par ZÉRO modèle du dépôt, non parce qu'aucun ne conditionne par une image, mais parce que
    le vocabulaire n'avait pas le mot pour le dire.
    (État de l'art, `INPUT_MODEL_MATCHING §6.2` : diffusers nomme ces rôles séparément —
    `image` l'init transformée, `ip_adapter_image` le style, `control_image` la structure.)

    Returns:
        {'task', 'inputs_required', 'inputs_optional', 'tokens'} — ids d'`INPUT_TYPES`, plus
        les JETONS reconnus dans `tasks` (triés), pour qui a besoin de TOUS les métiers déclarés.

    ⚠ `tokens` ajouté le 2026-09-12, et pas pour le confort : l'extraction du 11/09 a laissé
    dans `model_registry` (l. 584) une référence à `_tasks` — la variable locale qui portait ces
    jetons avant qu'ils ne soient calculés ici — sans plus rien qui la définisse. Mesuré dans le
    log Celery : **40 synchros du catalogue en échec sur la journée, toutes**
    (`name '_tasks' is not defined`), et le catalogue figé depuis le matin. Re-tokeniser dans la
    boucle aurait remis une seconde règle à côté de celle-ci ; la brique rend donc ce qu'elle
    calcule déjà, et la boucle le lit. *Une règle extraite doit rendre TOUT ce que son ancien
    domicile lisait — sinon l'extraction laisse une référence pendante que seul un RUN révèle.*
    """
    mode = (tasks or '').lower()
    for long, court in (('text-to-image', 't2i'), ('text-to-video', 't2v'),
                        ('image-to-video', 'i2v'), ('image-to-image', 'edit')):
        mode = mode.replace(long, court)
    jetons = {t for t in TASK_TOKENS if t in mode}
    if not jetons:                          # mode absent → déduit de la modalité
        jetons = {'t2v'} if is_video else {'t2i'}

    # `style` écarté du calcul de la tâche ET de l'obligation : sans ça,
    # `genere <= {'i2v','edit','i2i'}` deviendrait faux pour un `t2i+style`, et le modèle
    # exigerait une image de travail qu'il ne consomme pas.
    genere = jetons & set(GENERATIVE_TOKENS)
    if is_video:
        task = 'image-to-video' if genere == {'i2v'} else 'text-to-video'
    elif 'edit' in genere:
        task = 'image-to-image'
    else:
        task = 'text-to-image'

    requis, optionnels = ['prompt'], []
    if genere & {'i2v', 'edit', 'i2i'}:
        # L'image est OBLIGATOIRE si le modèle ne sait faire que ça, OPTIONNELLE s'il sait
        # aussi partir d'un simple prompt (LTX = t2v+i2v, SD = t2i+i2i).
        (requis if genere <= {'i2v', 'edit', 'i2i'} else optionnels).append('work_image')
    if 'style' in jetons:
        # TOUJOURS optionnelle : un modèle qui sait conditionner par une image sait aussi
        # générer sans elle. Un modèle qui l'exigerait le dirait en déclarant `style` SEUL —
        # cas inexistant aujourd'hui, à trancher s'il arrive.
        optionnels.append('reference_image')
    return {'task': task, 'inputs_required': requis, 'inputs_optional': optionnels,
            'tokens': sorted(jetons)}
