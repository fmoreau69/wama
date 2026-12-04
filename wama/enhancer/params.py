"""Schéma déclaratif des paramètres Enhancer — un schéma PAR DOMAINE (multi-domaine).

Enhancer est multi-domaine (image/vidéo + audio). Chaque domaine a son propre jeu de réglages, câblé
au volet droit correspondant (#imgSettings / #audioSettings) ET à la modale (WamaParams context:'item').
Les dom_id pointent sur les champs du template. Le format/qualité de sortie est partagé (brique commune).

Descriptions modèles (courtes + longues) = métadonnée-driven via help_fallback {valeur: {description,
description_long, recommended_vram_gb}} — mécanisme d'aide modèle (WamaModelHelp), pour les modèles hors
catalogue model_manager. Image/vidéo : dérivées de SUPPORTED_MODELS (source unique). Audio : curées.
"""
from wama.common.utils.auto_model import intent_param
from wama.common.utils.output_formats import output_format_params
from wama.common.utils.param_schema import Param, schema_to_dicts
from wama.enhancer.utils.auto_model import AUDIO_SPEC, MEDIA_SPEC
from wama.common.backends.ai_upscaler import SUPPORTED_MODELS


def _media_model_help():
    """Aide modèle image/vidéo (courte + longue) des modèles EMBARQUÉS, dérivée de
    SUPPORTED_MODELS — le REPLI quand le catalogue ne répond pas. Indexée par CLÉ de catalogue
    (2026-10-06) : ce sont les valeurs d'option du select. Un modèle installé par la chaîne n'y
    est pas (`model_key`, aucun fichier embarqué) : son aide est celle du catalogue."""
    out = {}
    for name, info in SUPPORTED_MODELS.items():
        if not info.get('file'):
            continue
        key = f'enhancer:{name}'
        desc = info.get('description', '')
        scale, vram, file = info.get('scale'), info.get('vram_usage'), info.get('file', '')
        if scale and scale > 1:
            long = f"{desc}. Facteur d'agrandissement ×{scale}"
        elif scale == 1:
            long = f"{desc}. Débruitage sans agrandissement (×1)"
        else:
            long = desc
        if vram:
            long += f", ~{vram} GB VRAM"
        long += f" — ONNX ({file})." if file else "."
        out[key] = {'description': desc, 'description_long': long, 'recommended_vram_gb': vram}
    return out


MEDIA_MODEL_HELP = _media_model_help()

#: Clé du moteur Resemble — c'est elle que portent l'option du select et la colonne (route F4b ⑤).
#: Ses réglages propres (mode, force, NFE) suivent sa capacité `params`, pas cette clé.
RESEMBLE_KEY = 'enhancer:resemble'

# Aide moteurs audio — courte + longue, curée ; le REPLI quand le catalogue ne répond pas,
# indexé par CLÉ de catalogue (2026-10-07) : ce sont les valeurs d'option du select.
AUDIO_ENGINE_HELP = {
    RESEMBLE_KEY: {
        'description': 'Diffusion restoration — denoising + bandwidth extension, best quality',
        'description_long': (
            "Resemble Enhance: a generative (diffusion) model that denoises AND restores the high "
            "frequencies (audio super-resolution). Higher quality but slower; the Mode / Strength / "
            "Quality (NFE) settings apply. Ideal for degraded voices."),
        'recommended_vram_gb': 4,
    },
    'enhancer:deepfilternet': {
        'description': 'Real-time denoising — fast, small footprint',
        'description_long': (
            "DeepFilterNet 3: real-time discriminative denoising (48 kHz), very fast and light, no "
            "bandwidth extension. Recommended to preprocess before transcription. The Mode / "
            "Strength / Quality settings do not apply."),
        'recommended_vram_gb': 1,
    },
}

#: Les surfaces de chaque réglage : le volet, la ⚙ d'un élément, et la ⚙ d'un LOT (2026-10-28) —
#: aucun réglage ne déclarait le lot : sa modale s'ouvrait VIDE dans les deux domaines, alors que
#: la route de lot (`batch_update`) sait les appliquer. Le converter les déclarait déjà ainsi.
PANEL_ITEM_BATCH = ('panel', 'item', 'batch')

# ── Domaine MEDIA (image / vidéo) — modèle Enhancement ────────────────────────
# name = clé POST (update_settings) ET data-attr de la card ; dom_id.panel/item = ids des champs volet/modale.
MEDIA_PARAMS = [
    # `default` (2026-10-11, volet GÉNÉRÉ) : ceux des colonnes du modèle — sans eux, un champ rendu
    # du schéma partait d'une autre valeur que l'élément qui naîtrait (« auto » ici, « both »,
    # 0,5 et 64 côté audio), et « Réinitialiser » vidait le select.
    Param(name='ai_model', type='select', label='Modèle AI', icon='fa-brain', chip=True,
          default='auto',
          dom_id={'panel': 'defaultAiModel', 'item': 'settingsAiModel'}, contexts=PANEL_ITEM_BATCH,
          # ── Route F4b, étape ⑤ (2026-10-06) — options par TÂCHE, clés ENTIÈRES ──────
          # Le domaine était `source='enhancer'` + `model_type` (2026-09-08) : un agrandisseur
          # installé depuis le model manager (Swin2SR, `huggingface:…`) n'y entrait pas, et les
          # valeurs étaient des identifiants NUS que la tâche recomposait en `enhancer:<id>`.
          # Comme l'imager (⑥) et le transcriber (⑦) : domaine par capacité, une seule
          # déclaration (`utils/auto_model.MEDIA_SPEC`, que le tirage « auto » lit aussi) —
          # `upscale` ET `denoise` (les IRCNN) ; valeurs = clés de catalogue (`enhancer:BSRGANx4`,
          # migration `0018`). Plus de `choices` statiques, comme l'imager : le select se peuple
          # par l'endpoint, et un identifiant nu posté par une surface d'avant (assistant, lot)
          # est normalisé par `Enhancement.save`.
          options_source='catalog',
          options_query=MEDIA_SPEC,
          # « auto » en 1ʳᵉ option + PRÉVISION (curseur C, 2026-09-21 — décision de Fabien :
          # la ligne « l'enhancer ne RÉSOUT pas auto, l'utilisateur désigne son moteur » qui
          # vivait ici est LEVÉE). Le lancement résout dans `utils/auto_model.py` : domaine =
          # celui-ci, restreint au FACTEUR demandé, classé au poids du curseur.
          options_auto=True,
          # Le FACTEUR est un BESOIN de l'élément (`needs`, 2026-10-14) : un modèle dont la
          # capacité `scale` vaut `upscale_factor`. Déclaré ICI, il est lu par le lancement (sur
          # l'élément) ET par la prévision (dans le formulaire) — elle se taisait jusque-là
          # (liste « agrandir, débruiter » multi-tâches), ou aurait annoncé un ×2 pour un ×4.
          options_resolution={'needs': {'scale': 'upscale_factor'}},
          # Catalogue (desc + VRAM) lu sur le DOMAINE du select (clés entières) ; le repli
          # statique reste.
          help_source='enhancer',
          help_fallback=MEDIA_MODEL_HELP,
          # Ce que chaque réglage PÉRIME (`Param.stales`, 2026-10-05) : `ProcessSpec.watched`
          # s'en dérive (function_specs.py n'y garde que les champs hors schéma).
          stales=('generate',)),
    # Le BESOIN que « auto » filtre avant de classer : ×2 et ×4 ne sont pas deux qualités,
    # ce sont deux résultats (un modèle désigné impose le sien — le champ ne sert qu'à auto).
    Param(name='upscale_factor', type='select', label="Facteur d'agrandissement", icon='fa-expand',
          choices=[('2', '×2'), ('4', '×4')], default='4',
          dom_id={'panel': 'mediaUpscaleFactor', 'item': 'settingsUpscaleFactor'},
          contexts=PANEL_ITEM_BATCH,
          show_if={'field': 'ai_model', 'equals': 'auto'}, stales=('generate',)),
    # Curseur rapide ↔ qualité (chantier C) — visible SEULEMENT sur « auto » : il pèse sur ce
    # tirage-là et rien d'autre. Rendu/tricolore : renderer commun `type='intent'` ; volet :
    # partial `common/_intent_slider.html`.
    Param(name='quality_intent',
          dom_id={'panel': 'mediaQualityIntent', 'item': 'settingsQualityIntent'},
          contexts=PANEL_ITEM_BATCH, stales=('generate',),
          **intent_param(show_if={'field': 'ai_model', 'equals': 'auto'})),
    Param(name='denoise', type='toggle', label='Débruitage', icon='fa-broom',
          chip=True, chip_label='Débruitage', default=False,
          help='Images seulement — appliqué avant l’agrandissement',
          # Une vidéo se traite trame par trame, sans débruiteur (`tasks.py` : `nature == 'image'`).
          applies_if={'field': 'media_type', 'equals': 'image',
                      'reason': 'Le débruitage ne s’applique qu’aux images.'},
          dom_id={'panel': 'defaultDenoise', 'item': 'settingsDenoise'}, contexts=PANEL_ITEM_BATCH,
          stales=('generate',)),
    Param(name='blend_factor', type='range', label='Blend', icon='fa-sliders-h', chip=True,
          dom_id={'panel': 'defaultBlendFactor', 'item': 'settingsBlendFactor'},
          min=0, max=1, step=0.1, default=0.0, min_label='100 % IA', max_label='100 % original',
          contexts=PANEL_ITEM_BATCH, stales=('generate',)),
]

# ── Domaine AUDIO — modèle AudioEnhancement ───────────────────────────────────
# Chaque réglage porte le NOM de sa colonne (2026-10-28, portage du domaine audio sur le modèle
# commun) : la force du débruitage s'appelait `strength` pour une colonne `denoising_strength`, et
# quatre vues recopiaient la correspondance à la main — la naissance commune d'un élément
# (`new_element_settings`) ne pouvait pas la poser.
AUDIO_PARAMS = [
    Param(name='engine', type='select', label='Moteur', icon='fa-cogs', chip=True, default='auto',
          dom_id={'panel': 'audioEngine', 'item': 'settingsAudioEngine'}, contexts=PANEL_ITEM_BATCH,
          # ── Route F4b, étape ⑤ (2026-10-07) — options par TÂCHE, clés ENTIÈRES ──────
          # Le domaine était `source='enhancer'` + `task` (2026-09-08) : un moteur de
          # restauration installé depuis le model manager n'y entrait pas, et les valeurs
          # étaient des identifiants NUS. Comme la branche média (`MEDIA_SPEC`) : domaine par
          # capacité, déclaré une fois (`utils/auto_model.AUDIO_SPEC`, que le tirage « auto »
          # lit aussi) ; valeurs = clés (`enhancer:resemble`, migration `0019`) ; plus de
          # `choices` statiques — un identifiant nu posté par une surface d'avant est normalisé
          # par `AudioEnhancement.save`.
          options_source='catalog',
          options_query=AUDIO_SPEC,
          # « auto » (curseur C, 2026-09-21) : DeepFilterNet (léger, rapide) ↔ Resemble
          # (diffusion, qualité) arbitrés au poids du curseur ; le NFE de Resemble se décline
          # alors du curseur (`utils/auto_model.audio_nfe`).
          options_auto=True,
          help_source='enhancer',   # aide du catalogue lue sur le DOMAINE ; repli statique
          help_fallback=AUDIO_ENGINE_HELP, stales=('generate',)),
    Param(name='quality_intent',
          dom_id={'panel': 'audioQualityIntent', 'item': 'settingsAudioQualityIntent'},
          contexts=PANEL_ITEM_BATCH, stales=('generate',),
          **intent_param(show_if={'field': 'engine', 'equals': 'auto'})),
    # mode/force/qualité : les réglages que le MOTEUR lit — sa capacité `params` (catalogue,
    # `model_registry`, Resemble les trois, DeepFilterNet aucun) les GRISE, raison dite, pour un
    # moteur qui ne les lit pas (`cap_from` « reads », 2026-10-13). Ils étaient affichés par le NOM
    # du moteur (`show_if engine == RESEMBLE_KEY`), à côté du fait que le catalogue portait déjà.
    # Cachés sous « auto » : le tirage choisit le moteur au lancement et le NFE se décline alors
    # du curseur (`utils/auto_model.audio_nfe`) — rien à régler ici.
    Param(name='mode', type='select', label='Mode', icon='fa-sliders-h', chip=True, default='both',
          dom_id={'panel': 'audioMode', 'item': 'settingsAudioMode'}, contexts=PANEL_ITEM_BATCH,
          choices=[('both', 'Débruitage + Amélioration (Recommandé)'),
                   ('denoise', 'Débruitage seul (Rapide)'),
                   ('enhance', 'Amélioration seule')],
          show_if={'field': 'engine', 'not_equals': 'auto'},
          cap_from={'field': 'engine', 'capability': 'params', 'mode': 'reads'},
          stales=('generate',)),
    Param(name='denoising_strength', type='range', label='Force débruitage', icon='fa-wind',
          dom_id={'panel': 'audioDenoisingStrength', 'item': 'settingsAudioStrength'},
          min=0, max=1, step=0.1, default=0.5, min_label='Doux', max_label='Fort',
          contexts=PANEL_ITEM_BATCH,
          show_if={'field': 'engine', 'not_equals': 'auto'},
          cap_from={'field': 'engine', 'capability': 'params', 'mode': 'reads'},
          stales=('generate',)),
    Param(name='quality', type='select', label='Qualité (NFE)', icon='fa-star', default='64',
          dom_id={'panel': 'audioQuality', 'item': 'settingsAudioQuality'}, contexts=PANEL_ITEM_BATCH,
          choices=[('32', 'Rapide (32 étapes)'),
                   ('64', 'Équilibré (64 étapes)'),
                   ('128', 'Meilleur (128 étapes)')],
          show_if={'field': 'engine', 'not_equals': 'auto'},
          cap_from={'field': 'engine', 'capability': 'params', 'mode': 'reads'},
          stales=('generate',)),
]

# ── Format/qualité de SORTIE — la brique COMMUNE, pour les deux domaines (2026-10-28) ────────
# MEDIA : un Enhancement est image OU vidéo PAR ÉLÉMENT → formats en groupes par nature
# (`format_option_groups`) ; cette union était recopiée ici jusqu'au 2026-10-28, avec une qualité
# toujours affichée, même sous « Original ». « Garder la résolution d'origine » (2026-10-16,
# demande de Fabien) : la qualité gagnée, sans le poids d'un fichier agrandi — la sortie revient
# aux dimensions de l'entrée au process « Sortie » ; la qualité vaut alors aussi au format
# d'origine (`quality_applies`). Les `dom_id` sont ceux d'avant : le JS d'app les lit inchangés.
MEDIA_PARAMS += output_format_params(
    ('image', 'video'), contexts=PANEL_ITEM_BATCH,
    dom_id_format={'panel': 'output_format', 'item': 'settingsOutputFormat'},
    dom_id_quality={'panel': 'output_quality', 'item': 'settingsOutputQuality'},
    keep_size=True, dom_id_keep_size={'panel': 'outputKeepSize', 'item': 'settingsOutputKeepSize'},
    keep_size_extra=dict(chip=True, chip_label="Résolution d'origine"),
    format_extra=dict(chip=True, help='Doit correspondre au type du média (image ou vidéo).'),
)

# AUDIO : une seule nature → la brique telle quelle, au VOLET aussi depuis le portage du domaine
# sur le modèle commun (2026-10-28) : le dépôt fait naître l'élément avec les réglages du volet,
# que le volet retient ; format et qualité de sortie en sont, comme au domaine image/vidéo.
AUDIO_PARAMS += output_format_params(
    'audio', contexts=PANEL_ITEM_BATCH,
    dom_id_format={'panel': 'audioOutputFormat', 'item': 'settingsAudioOutputFormat'},
    dom_id_quality={'panel': 'audioOutputQuality', 'item': 'settingsAudioOutputQuality'},
)

MEDIA_PARAMS_JSON = schema_to_dicts(MEDIA_PARAMS)
AUDIO_PARAMS_JSON = schema_to_dicts(AUDIO_PARAMS)

# ── Réglages UTILISATEUR — dérivés du schéma (contrat 3 de `WAMA_VERIFICATION §8`, 2026-10-18) ──
# Gardés par la brique commune `user_settings`, pour les deux domaines. Une amélioration
# image/vidéo naît avec eux (`new_element_settings`).
# La clé de stockage est celle de TOUTES les apps, `<domaine>.<nom>` d'un réglage retenu
# (`param_schema.setting_key`, bascule du 2026-11-12) : rien à déclarer ici.
