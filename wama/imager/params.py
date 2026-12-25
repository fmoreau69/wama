"""
Schéma de paramètres Imager — SOURCE UNIQUE pour la modale « Paramètres » d'un item
(context "item") et, à terme, le volet inspecteur (context "panel").

Imager a DEUX domaines (image / vidéo), chacun avec sa modale item :
  • IMAGE_PARAMS  → modale #generationSettingsModal (form #settingsForm, IDs `settings_*`)
  • VIDEO_PARAMS  → modale #videoSettingsModal    (form #videoSettingsForm, IDs `video_settings_*`)
Cette scission suit le schéma domaines→modes (`common/utils/app_modes.py`, générateur WamaModes) et
le double-schéma d'Enhancer (MEDIA / AUDIO).

Dérivé du modèle `ImageGeneration`. Rendu (P1/P2) par `WamaParams.render(container, JSON, {context})`.
Les `dom_id` reprennent les IDs LEGACY de chaque modale → JS/apparence existants préservés lors du
portage. Gabarit : reader/params.py, transcriber/params.py.

Exceptions app-spécifiques VOLONTAIREMENT hors schéma (widgets bespoke, pas des champs scalaires) :
  • `prompt` : entrée primaire de la card (pas un « réglage »).
  • `generation_mode` : c'est le MODE (badge lecture seule dans la modale) → piloté par WamaModes,
    pas un paramètre éditable.
La TAILLE de l'image (`width` / `height`) est au schéma depuis le 2026-11-29 : son choix par
préréglages est la liaison commune `cap_from` de mode `sizes` (le widget écrit à la main qui la
tenait hors schéma est retiré).
Sélecteurs de MODÈLE (route F4b, 2026-09-29) : options tirées du CATALOGUE par tâche
(`options_source="catalog"`), valeurs = CLÉS entières, aide et `cap_from` lus sur le même domaine
(`WamaParams._catalogDomain`) — plus aucune liste ni remplissage propre à l'imager.
"""
from wama.common.services.instruction_process import INSTRUCTION_KEY, style_param
from wama.common.services.translation_process import translator_param
from wama.common.utils.auto_model import intent_param
from wama.common.utils.output_formats import output_format_params_for_app
from wama.common.utils.param_schema import (
    ParamGroup, derive_from_model, groups_to_dicts, schema_to_dicts, seed_param,
)
from wama.imager.models import ImageGeneration


# ── Groupes de la modale ⚙ (ParamGroup, brique commune) ──────────────────────
# Sections communes aux deux domaines : Modèle → Qualité → Cadrage/Sortie.
# La taille de l'image (`width`/`height`) est dans le groupe 'sortie', avec son choix de taille.
IMAGE_GROUPS = [
    ParamGroup("modele", "Modèle", icon="fa-microchip"),
    ParamGroup("qualite", "Qualité de génération", icon="fa-sliders", columns=2),
    ParamGroup("sortie", "Sortie", icon="fa-image", columns=2),
]

VIDEO_GROUPS = [
    ParamGroup("modele", "Modèle", icon="fa-microchip"),
    ParamGroup("qualite", "Qualité de génération", icon="fa-sliders", columns=2),
    ParamGroup("sortie", "Sortie vidéo", icon="fa-film", columns=2),
]

# Les AUTRES noms que ses fichiers de prompts donnent à un réglage des deux domaines
# (`Param.line_names`, lus par l'app et par le Studio — ex-`prompt_parser.LINE_ALIASES`, 2026-12-07).
NEGATIVE_LINE_NAMES = ("negative", "np", "neg")
GUIDANCE_LINE_NAMES = ("cfg", "guidance")


# ── Domaine IMAGE ────────────────────────────────────────────────────────────
IMAGE_PARAMS = derive_from_model(
    ImageGeneration,
    include=[
        "model", "quality_intent", "negative_prompt", "num_images", "width", "height",
        "steps", "guidance_scale", "seed",
        "image_strength",
    ],
    overrides={
        "model": dict(
            type="select", label="Modèle", icon="fa-microchip",
            dom_id={"item": "settings_model", "panel": "model"},
            group="modele",
            help_source="imager",
            help="Modèle de génération (Auto = tirage VRAM-aware au lancement).",
            # Route F4b (2026-09-29) : les options viennent du CATALOGUE, bornées par la TÂCHE —
            # jamais par la source : un modèle installé depuis le model manager (Supra2-IMG…)
            # entre sans une ligne de code. Les valeurs sont les CLÉS ENTIÈRES (migration 0023).
            # Mesuré avant : `text-to-image,image-to-image` rend exactement les 8 modèles de
            # l'ancienne liste (`DiffusersBackend.SUPPORTED_MODELS`), plus Supra2-IMG.
            # `options_group="category"` : les logos en optgroup (capacité `category`).
            options_source="catalog",
            options_query={"task": "text-to-image,image-to-image"},
            options_group="category", options_auto=True,
            default="auto",
            # Chip de card : `card_chips` résout la clé en LIBELLÉ du catalogue (même domaine) —
            # la card affichait jusqu'ici la valeur brute, devenue une clé `imager:…`.
            chip=True,
        ),
        # Curseur rapide/qualité commun (chantier C, 2026-09-20) : visible sur « auto », lu au
        # LANCEMENT par le tirage (`resolve_auto_model` → `item=generation`). Rendu, liaison et
        # tricolore = renderer commun ; les surfaces lisent le schéma (rien à câbler par app).
        "quality_intent": intent_param(
            dom_id={"item": "settings_quality_intent", "panel": "quality_intent"},
            group="modele",
            # Le curseur guide aussi le tirage du TRADUCTEUR de la Consigne (2026-12-21).
            show_if={"any": [{"field": "model", "equals": "auto"},
                             {"field": "translation_model", "equals": "auto"}]},
        ),
        # Un RÉGLAGE, pas une entrée (INPUT_MODEL_MATCHING §6.1) : il vit au volet et dans la
        # modale ⚙, plus dans la card d'entrée (CARD_DESIGN §11.11 Étape 3 (c), 2026-09-28).
        "negative_prompt": dict(
            type="textarea", label="Prompt négatif", icon="fa-ban",
            dom_id={"item": "settings_negative_prompt", "panel": "negative_prompt"},
            group="modele",
            help="Ce qu'il faut éviter dans l'image.",
            line_names=NEGATIVE_LINE_NAMES,
        ),
        "num_images": dict(
            type="select", label="Nombre d'images", icon="fa-images",
            dom_id={"item": "settings_num_images", "panel": "num_images"},
            group="sortie",
            choices=[("1", "1"), ("2", "2"), ("3", "3"), ("4", "4")],
            chip=True, chip_label="img",
            help="Nombre d'images à générer en une passe.",
            line_names=("n",),
        ),
        # La TAILLE de l'image : deux réglages du schéma, les colonnes que la tâche lit (2026-11-29).
        # Hors schéma jusque-là (un widget à préréglages écrit trois fois — gabarit, volet, ⚙ —,
        # posté deux fois par la card), elle n'atteignait ni l'outil d'ajout de l'assistant, ni le
        # Studio, ni la jumelle générée. Le CHOIX par préréglages est la liaison commune `cap_from`
        # de mode `sizes` : les tailles que le modèle choisi accepte (`common:api_model_sizes`,
        # `model_capabilities.recommended_sizes` — la native d'abord, la seule sous une taille
        # FIXE, celle de l'image d'entrée en tête quand elle guide l'élément), écrites dans la
        # largeur ET la hauteur (`pair`). Guidée par une image, la sortie garde le ratio de
        # l'entrée et la taille en fixe le plus grand côté (`tasks._output_size`).
        "width": dict(
            type="number", label="Largeur", icon="fa-expand", unit="px",
            dom_id={"item": "settings_width", "panel": "width"},
            min=64, max=2048, step=1,
            group="sortie",
            help="Largeur de l'image en pixels, bornée par le modèle choisi.",
            line_names=("w",),
            cap_from={"field": "model", "capability": "native_resolution", "mode": "sizes",
                      "pair": "height", "label": "Taille"},
        ),
        "height": dict(
            type="number", label="Hauteur", icon="fa-expand", unit="px",
            dom_id={"item": "settings_height", "panel": "height"},
            min=64, max=2048, step=1,
            group="sortie",
            help="Hauteur de l'image en pixels, bornée par le modèle choisi.",
            line_names=("h",),
        ),
        "steps": dict(
            type="model_range", default=None, label="Steps", icon="fa-shoe-prints",
            dom_id={"item": "settings_steps", "panel": "steps"}, min=1, max=100, step=1,
            group="qualite",
            help="Nombre d'étapes de diffusion.",
            chip=True, chip_label="steps",
            # Laissés au MODÈLE tant que l'utilisateur ne les règle pas (type `model_range`, décision
            # de Fabien du 2026-12-03 : « Vide = celui du modèle ») : un modèle distillé se dégrade
            # avec les réglages d'un modèle plein. L'écran montre ceux du modèle choisi (capacité
            # `recommended_steps`) ; le lancement lit ceux du modèle réellement TIRÉ, « auto » compris.
            cap_from={"field": "model", "capability": "recommended_steps", "mode": "recommended",
                      "unit": " pas", "label": "Recommandé pour ce modèle :"},
        ),
        "guidance_scale": dict(
            type="model_range", default=None, label="Guidance scale", icon="fa-sliders-h",
            dom_id={"item": "settings_guidance_scale", "panel": "guidance_scale"},
            min=1, max=20, step=0.5,
            group="qualite",
            help="À quel point suivre le prompt.",
            line_names=GUIDANCE_LINE_NAMES,
            cap_from={"field": "model", "capability": "recommended_guidance", "mode": "recommended",
                      "label": "Guidage recommandé pour ce modèle :"},
        ),
        # La GRAINE commune (2026-10-22, `seed_param`) : la même que celle des modèles de langage,
        # de voix et de musique — vide = un tirage neuf, la fiche dit si le modèle la lit (tous les
        # moteurs d'image et de vidéo : `ImageGenerationBackend.reads_seed`). Elle reste dans la
        # Qualité, où on la cherche ici.
        "seed": seed_param(
            "model", dom_id={"item": "settings_seed", "panel": "seed"}, group="qualite",
        ),
        "image_strength": dict(
            type="range", label="Force de l'image de référence", icon="fa-image",
            dom_id={"item": "settings_image_strength"}, min=0, max=1, step=0.05,
            group="qualite",
            advanced=True,
            help="Influence de l'image de référence (img2img / style). 0=ignorer, 1=copier.",
        ),
    },
)


# ── Domaine VIDÉO ────────────────────────────────────────────────────────────
VIDEO_PARAMS = derive_from_model(
    ImageGeneration,
    include=[
        "model", "quality_intent", "negative_prompt",
        "video_resolution", "video_duration", "video_fps", "seed",
        "steps", "guidance_scale",
    ],
    overrides={
        "model": dict(
            type="select", label="Modèle vidéo", icon="fa-film",
            dom_id={"item": "video_settings_model", "panel": "panel_video_model"},
            group="modele",
            help_source="imager",   # descriptif court + VRAM (catalogue), cf. domaine image
            # Même route que le domaine image (F4b) ; mesuré : `text-to-video,image-to-video`
            # rend les 5 modèles vidéo de l'ancienne liste (+ un modèle sans route, GRISÉ).
            options_source="catalog",
            options_query={"task": "text-to-video,image-to-video"},
            options_auto=True,
            default="auto",
            chip=True,   # libellé catalogue sur la card (cf. domaine image)
        ),
        "quality_intent": intent_param(
            dom_id={"item": "video_settings_quality_intent", "panel": "panel_video_quality_intent"},
            group="modele",
            # Le curseur guide aussi le tirage du TRADUCTEUR de la Consigne (2026-12-21).
            show_if={"any": [{"field": "model", "equals": "auto"},
                             {"field": "translation_model", "equals": "auto"}]},
        ),
        "negative_prompt": dict(
            type="textarea", label="Prompt négatif", icon="fa-ban",
            # Id de volet DISTINCT du domaine image : il est aussi la clé du réglage stocké.
            dom_id={"item": "video_settings_negative_prompt", "panel": "panel_video_negative_prompt"},
            group="modele",
            help="Ce qu'il faut éviter dans la vidéo.",
            line_names=NEGATIVE_LINE_NAMES,
        ),
        "video_resolution": dict(
            type="select", label="Résolution", icon="fa-expand",
            dom_id={"item": "video_settings_resolution", "panel": "panel_video_resolution"},
            group="sortie",
            # Rappel de la résolution d'ENTRAÎNEMENT (capacité `native_resolution`) : en
            # dessous, la qualité baisse (FastWan en 480p, relevé le 2026-09-23).
            cap_from={"field": "model", "capability": "native_resolution", "mode": "note",
                      "label": "Résolution native du modèle :"},
        ),
        "video_duration": dict(
            type="range", label="Durée (s)", icon="fa-clock",
            dom_id={"item": "video_settings_duration", "panel": "panel_video_duration"},
            min=1, max=15, step=1,
            group="sortie",
            chip=True, chip_label="s",
            # Zone native / extrapolée TIRÉE des capacités du modèle choisi (2026-09-23) :
            # FastWan 5 s natives puis segments enchaînés, Mochi borné à 2,8 s…
            cap_from={"field": "model", "capability": "max_duration_s",
                      "extension": "duration_extension", "unit": " s"},
        ),
        "video_fps": dict(
            type="number", label="FPS", icon="fa-tachometer-alt",
            dom_id={"item": "video_settings_fps", "panel": "panel_video_fps"},
            min=8, max=30, step=1,
            group="sortie",
            chip=True, chip_label="fps",
            # Cadence NATIVE du modèle choisi (capacité `fps`) : imposée, donc verrouillée et dite.
            cap_from={"field": "model", "capability": "fps", "mode": "fixed", "unit": " i/s",
                      "label": "Cadence native du modèle :"},
        ),
        # steps / guidance_scale : colonnes PARTAGÉES avec le domaine image, consommées par les
        # 4 backends vidéo (wan, ltx, hunyuan, cogvideox — 35 occurrences). Elles manquaient au
        # schéma alors que le volet les exposait : c'était la SOURCE qui divergeait, pas la
        # surface (règle cardinale 3, common/README.md).
        "steps": dict(
            type="model_range", default=None, label="Steps", icon="fa-shoe-prints",
            dom_id={"item": "video_settings_steps", "panel": "panel_video_steps"},
            min=1, max=100, step=1,
            group="qualite",
            chip=True, chip_label="steps",
            help="Nombre d'étapes de diffusion.",
            # Laissés au MODÈLE tant que l'utilisateur ne les règle pas (type `model_range`, décision
            # de Fabien du 2026-12-03 : « Vide = celui du modèle ») : un modèle distillé se dégrade
            # avec les réglages d'un modèle plein. L'écran montre ceux du modèle choisi (capacité
            # `recommended_steps`) ; le lancement lit ceux du modèle réellement TIRÉ, « auto » compris.
            cap_from={"field": "model", "capability": "recommended_steps", "mode": "recommended",
                      "unit": " pas", "label": "Recommandé pour ce modèle :"},
        ),
        "guidance_scale": dict(
            type="model_range", default=None, label="Guidance scale", icon="fa-sliders-h",
            dom_id={"item": "video_settings_guidance", "panel": "panel_video_guidance"},
            min=1, max=20, step=0.5,
            group="qualite",
            help="À quel point suivre le prompt.",
            line_names=GUIDANCE_LINE_NAMES,
            cap_from={"field": "model", "capability": "recommended_guidance", "mode": "recommended",
                      "label": "Guidage recommandé pour ce modèle :"},
        ),
        "seed": seed_param(
            "model", dom_id={"item": "video_settings_seed", "panel": "panel_video_seed"},
            group="qualite",
        ),
    },
)

# Ce que chaque réglage PÉRIME (`Param.stales`, 2026-10-05) : TOUS les réglages de génération des
# deux domaines périment la génération — `ProcessSpec.watched` s'en dérive (function_specs.py n'y
# garde que les champs hors schéma). Posé AVANT d'ajouter les réglages de SORTIE, qui sont au
# process `output` commun (`output_spec`) et ne périment pas la génération.
for _param in IMAGE_PARAMS + VIDEO_PARAMS:
    _param.stales = ("generate",)
del _param


# ── Le TRADUCTEUR de la Consigne (2026-12-21) ───────────────────────────────────
# Le process commun « Consigne » (`instruction_process`) traite le prompt et le prompt négatif pour
# le modèle de CE lancement : le modèle (et sous « auto », son curseur) et le prompt négatif le
# périment aussi — les langues que le modèle comprend décident de la traduction. Son traducteur est
# le select commun (`translator_param`), qui ne périme qu'elle.
for _param in IMAGE_PARAMS + VIDEO_PARAMS:
    if _param.name in ("model", "quality_intent", "negative_prompt"):
        _param.stales = (INSTRUCTION_KEY, "generate")
del _param

_TRANSLATOR = derive_from_model(ImageGeneration, include=["translation_model"], overrides={
    "translation_model": translator_param(
        help_source="imager", group="modele",
        dom_id={"item": "settings_translation_model", "panel": "translation_model"},
        stales=(INSTRUCTION_KEY,)),
})
_VIDEO_TRANSLATOR = derive_from_model(ImageGeneration, include=["translation_model"], overrides={
    "translation_model": translator_param(
        help_source="imager", group="modele",
        # Id de volet DISTINCT du domaine image : il est aussi la clé du réglage stocké.
        dom_id={"item": "video_settings_translation_model",
                "panel": "panel_video_translation_model"},
        stales=(INSTRUCTION_KEY,)),
})
# Le STYLE de la consigne (2026-12-25) : le réglage commun, un par domaine (ids distincts).
_STYLE = derive_from_model(ImageGeneration, include=["style"], overrides={
    "style": style_param(group="modele",
                         dom_id={"item": "settings_style", "panel": "style"}),
})
_VIDEO_STYLE = derive_from_model(ImageGeneration, include=["style"], overrides={
    "style": style_param(group="modele",
                         dom_id={"item": "video_settings_style", "panel": "panel_video_style"}),
})
IMAGE_PARAMS = IMAGE_PARAMS + _STYLE + _TRANSLATOR
VIDEO_PARAMS = VIDEO_PARAMS + _VIDEO_STYLE + _VIDEO_TRANSLATOR


# ── Format de sortie (brique commune) ──────────────────────────────────────────
# Imager est EARLY BINDING (app_registry : format choisi À LA GÉNÉRATION, pas au
# téléchargement) → la brique rend bien les deux champs, avec les dom_id `output_format` /
# `output_quality` qui sont déjà ceux du volet. Le volet les écrivait à la main : on
# consomme la brique à la place.
# 17/08 (demande Fabien) : ① `group="sortie"` — sans groupe, les params sortaient HORS
# sections, EN TÊTE du volet ; le format arrive maintenant EN DERNIER (ordre chronologique
# du process). ② contexte "item" AJOUTÉ : l'ancienne réserve (« update_settings ne
# les traite pas ») est PÉRIMÉE — la sauvegarde est générique par schéma depuis
# `coerce_schema_values` (views.py:1530), un champ du schéma présent au POST est appliqué.
# Ids d'item DISTINCTS par domaine (les deux modales coexistent dans la page).
# `include_upscale` (2026-09-30) : l'agrandissement est un réglage de SORTIE commun, appliqué
# par `apply_output_settings` après n'importe quel backend (il était un toggle propre à
# l'imager, que seul le backend diffusers générique appliquait).
IMAGE_PARAMS = IMAGE_PARAMS + output_format_params_for_app(
    "imager", contexts=("panel", "item"), group="sortie", domain="image",
    dom_id_format={"panel": "output_format", "item": "settings_output_format"},
    dom_id_quality={"panel": "output_quality", "item": "settings_output_quality"},
    include_upscale=True,
    dom_id_upscale={"panel": "output_upscale", "item": "settings_output_upscale"},
)
VIDEO_PARAMS = VIDEO_PARAMS + output_format_params_for_app(
    "imager", contexts=("panel", "item"), group="sortie", domain="video",
    # Ids de VOLET distincts du domaine image (2026-09-23) : ils sont aussi les clés du réglage
    # utilisateur stocké — partagés, un « webp » choisi pour l'image arrivait dans le select vidéo.
    dom_id_format={"panel": "panel_video_output_format", "item": "video_settings_output_format"},
    dom_id_quality={"panel": "panel_video_output_quality", "item": "video_settings_output_quality"},
)


# ── Réglages UTILISATEUR persistés (brique commune user_settings.py) ───────────
# DÉRIVÉS DU SCHÉMA — aucune seconde liste de défauts à tenir à jour (c'est la
# divergence que la brique A5-22 supprime). Seuls les params ayant une surface
# `panel` sont persistés : le volet EST la surface des défauts utilisateur.
# Image et vidéo partagent les noms `model`, `steps`, `seed`, `guidance_scale` : le DOMAINE les
# sépare (`image.model`, `video.model`).
# La clé de stockage est celle de TOUTES les apps, `<domaine>.<nom>` d'un réglage retenu
# (`param_schema.setting_key`, bascule du 2026-11-12) : rien à déclarer ici.
# Le modèle par défaut est « auto » : c'est le défaut que les deux schémas déclarent.


IMAGE_PARAMS_JSON = schema_to_dicts(IMAGE_PARAMS)
VIDEO_PARAMS_JSON = schema_to_dicts(VIDEO_PARAMS)
IMAGE_GROUPS_JSON = groups_to_dicts(IMAGE_GROUPS)
VIDEO_GROUPS_JSON = groups_to_dicts(VIDEO_GROUPS)
