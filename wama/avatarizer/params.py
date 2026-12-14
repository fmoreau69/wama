"""
Schéma de paramètres Avatarizer — pour l'inspecteur contextuel du volet (compose-panel).

Comme Synthesizer : on GARDE les champs compose existants (id=/radios) et on câble l'inspecteur
contextuel dessus via WamaInspector.initFromSchema (panel read/apply dom_id-aware). dom_id du contexte
panel = id du champ (ou name du groupe radio). voice_preset hérite des voix centralisées
(options_source='voices' — utile si on rend la modale en WamaParams plus tard ; le compose garde ses
optgroups server-rendered pour l'instant). cardSettings (côté JS) lit les data-* du bouton ⚙ de la card.
"""
from wama.common.utils.auto_model import intent_param
from wama.common.utils.param_schema import (derive_from_model, schema_to_dicts, seed_param,
                                            temperature_param, top_p_param, voices_of)
from wama.avatarizer.models import AvatarJob
from wama.avatarizer.utils.model_config import ANIMATION_SPEC, FACE_TASK

PANEL = ("panel",)
PANEL_ITEM = ("panel", "item")   # P1 : la MODALE est générée par WamaParams (IDs legacy via dom_id)
PANEL_ITEM_BATCH = ("panel", "item", "batch")   # + modale de LOT (context='batch' → batch_update)

PARAMS = derive_from_model(
    AvatarJob,
    # PIPELINE DÉRIVÉ (2026-08-28, fin du standalone-only du 2026-07-15) : l'entrée peut
    # être un TEXTE — l'app enchaîne alors TTS (brique commune service_client + voix du
    # synthesizer) puis animation. Le mode n'est pas un réglage : il se DÉRIVE des entrées
    # (MODES_QUEUE_UX §2bis, précédent imager). Les champs TTS ne s'affichent que sur un
    # job porteur de texte (`show_if='text_content'` — un job standalone n'en a jamais).
    # Le couple de modes rapide/qualité est MORT (2026-08-03, décision route F2 enfin
    # appliquée à l'UI) : la « qualité » n'a jamais été qu'un alias du toggle CodeFormer —
    # le backend ne lit QUE use_enhancer. quality_mode survit en champ DÉRIVÉ (ETA/data).
    # ⚠ ORDRE : `tts_model` reste le PREMIER select `catalog` — `auto_model.catalog_field`
    # rend le premier, et le tirage du moteur TTS du worker (`app_id='avatarizer'`) lit SON
    # domaine. `animation_model` vient après, et son tirage passe un `spec` explicite.
    include=["text_content", "tts_model", "quality_intent", "language", "voice_preset",
             "tts_temperature", "tts_seed", "tts_top_p", "animation_model", "use_enhancer",
             "face_model", "bbox_shift"],
    overrides={
        # MODÈLE D'ANIMATION (2026-10-03) : les modèles `lip-sync` de l'avatarizer, au
        # catalogue — MuseTalk (photo), TalkingHead (avatar 3D riggé), et tout modèle qui s'y
        # ajoutera, sans retoucher ce schéma. « auto » = le modèle se tire d'après l'avatar
        # fourni (comportement d'avant, resté le défaut).
        # `options_auto="silent"` : PAS de prévision sous le select. Le tirage dépend de
        # l'avatar de CHAQUE élément, que la prévision ne connaît pas — elle annoncerait le
        # modèle le plus léger (TalkingHead) à quelqu'un qui a posé une photo. *La prévision
        # doit dire la vérité ou se taire* ; l'aide ci-dessous dit la règle à sa place.
        "animation_model": dict(
            type="select", label="Modèle d'animation", icon="fa-film", chip=True,
            help_source="avatarizer",
            help_fallback={"auto": "Choisi d'après l'avatar fourni : une photo est animée par "
                                   "MuseTalk, un avatar 3D (.glb) par TalkingHead."},
            # Domaine par TÂCHE, déclaré UNE fois (`model_config.ANIMATION_SPEC`, que le tirage
            # du worker lit aussi) ; valeurs = clés de catalogue (route F4b ⑤, 2026-10-07).
            options_source="catalog",
            options_query=ANIMATION_SPEC,
            options_auto="silent",
            dom_id={"panel": "animation_model", "item": "settingsAnimationModel",
                    "batch": "batchSettingsAnimationModel"},
            contexts=PANEL_ITEM_BATCH,
            # Jamais retenu d'un dépôt au suivant : un modèle nommé ne convient qu'à UNE nature
            # d'avatar, et le suivant peut en changer (ex-`NOT_REMEMBERED`).
            remember=False,
            # Ce que chaque réglage PÉRIME (`Param.stales`, 2026-10-05) : `ProcessSpec.watched`
            # s'en dérive (function_specs.py n'y garde que les champs hors schéma).
            stales=("animate",)),
        "text_content": dict(type="textarea", label="Texte à dire", icon="fa-quote-left",
                             show_if="text_content",   # auto-porté : vide (standalone) = masqué
                             dom_id={"item": "settingsTextContent"}, contexts=("item",),
                             help="La relance régénère la voix depuis ce texte.",
                             stales=("speak",)),
        # Options tirées du CATALOGUE (route F4b ②, 2026-09-01) — OBLIGATOIRE ici, pas
        # optionnel : `AvatarJob.tts_model` a perdu son `choices=` dans le même geste, donc
        # `derive_from_model` ne peut plus fournir la moindre option. Sans cette déclaration
        # le select de la modale serait VIDE — et un select vide ne lève pas, il ne propose
        # rien. La requête est la même que celle du synthesizer, par CAPACITÉ : c'est le
        # même parc, et l'avatarizer n'en possède aucun moteur.
        "tts_model":    dict(type="select", label="Modèle TTS", icon="fa-microchip", chip=True,
                             show_if="text_content", help_source="synthesizer",
                             options_source="catalog",
                             options_query={"task": "text-to-speech"},
                             # « auto » + prévision (brique commune auto_model, 2026-09-02)
                             # — le lancement résout dans workers.py.
                             options_auto=True,
                             # La voix choisie borne le tirage, prévision comprise (2026-10-28).
                             options_resolution={"voice": "voice_preset"},
                             dom_id={"panel": "tts_model", "item": "settingsTtsModel",
                                     "batch": "batchSettingsTtsModel"},
                             # La VOIX (moteur, langue, voix) se règle au VOLET, dans la modale et
                             # dans la modale de lot, comme au synthesizer (2026-10-22, décision de
                             # Fabien : « il faut aligner l'avatarizer ») — elle vivait dans la
                             # modale seule. Elle se retrouve au job suivant (`VOICE_SETTINGS`).
                             # Au volet, son `show_if` vise le texte de la card de dépôt, qui n'y
                             # est pas rendu : la condition ne se juge pas, le réglage reste
                             # visible (`wama-params.js::_bindConditional`).
                             contexts=PANEL_ITEM_BATCH, remember=True, stales=("speak",),
                             line_names=("tts", "model")),
        # Curseur de qualité du tirage « auto » — mêmes conditions de visibilité que le
        # select sur lequel il pèse (job porteur de texte ET modèle « auto »).
        "quality_intent": intent_param(
            dom_id={"panel": "quality_intent", "item": "settingsQualityIntent",
                    "batch": "batchSettingsQualityIntent"}, contexts=PANEL_ITEM_BATCH,
            # Il pèse aussi sur le modèle de l'amélioration faciale (2026-12-14) : même règle
            # que pour tout select qu'il tire (`CurseurDeQualiteTest`).
            show_if={"any": [{"field": "tts_model", "equals": "auto"},
                             {"all": ["use_enhancer", {"field": "face_model", "equals": "auto"}]}]},
            stales=("speak", "enhance"),
        ),
        "language":     dict(type="select", label="Langue", icon="fa-language",
                             show_if="text_content",
                             dom_id={"panel": "language", "item": "settingsLanguage",
                                     "batch": "batchSettingsLanguage"}, contexts=PANEL_ITEM_BATCH,
                             remember=True, stales=("speak",)),
        "voice_preset": dict(type="select", label="Voix", icon="fa-user", chip=True,
                             show_if="text_content", options_source="voices",
                             cap_from=voices_of("tts_model"),
                             dom_id={"panel": "voice_preset", "item": "settingsVoicePreset",
                                     "batch": "batchSettingsVoicePreset"}, contexts=PANEL_ITEM_BATCH,
                             remember=True, stales=("speak",), line_names=("voice",)),
        # La TEMPÉRATURE du moteur de voix (2026-10-21) : le réglage commun, lié au moteur — grisé
        # sous un moteur qui ne la reçoit pas. Volet et modale d'élément, comme au synthesizer
        # (pas `batch`, pour la même raison : `MODES_QUEUE_UX §5ter`).
        "tts_temperature": temperature_param(
            "tts_model", show_if="text_content",
            dom_id={"panel": "tts_temperature", "item": "settingsTtsTemperature"},
            contexts=PANEL_ITEM, stales=("speak",)),
        # Ses deux voisins (2026-10-22) : mêmes surfaces, même raison.
        "tts_seed": seed_param(
            "tts_model", show_if="text_content",
            dom_id={"panel": "tts_seed", "item": "settingsTtsSeed"},
            contexts=PANEL_ITEM, stales=("speak",)),
        "tts_top_p": top_p_param(
            "tts_model", show_if="text_content",
            dom_id={"panel": "tts_top_p", "item": "settingsTtsTopP"},
            contexts=PANEL_ITEM, stales=("speak",)),
        "use_enhancer": dict(type="toggle", label="Amélioration faciale", chip=True,
                             icon="fa-wand-magic-sparkles",
                             help="Restauration faciale haute qualité — légèrement plus lent. "
                                  "Photo animée seulement : sans effet sur un avatar 3D.",
                             dom_id={"panel": "use_enhancer", "item": "settingsUseEnhancer"},
                             contexts=PANEL_ITEM_BATCH, stales=("enhance",), line_names=("enhancer",)),
        # ── Le MODÈLE de l'amélioration faciale (2026-12-14, `ROUTE §10.6` 5.5) ──────────────────
        # Le patron des sous-process : options du CATALOGUE bornées par la TÂCHE, « auto » en tête,
        # la même déclaration lue par la prévision et par la glu (`workers.face_restorer`). Un seul
        # modèle installé : son nom à la place du menu.
        "face_model": dict(type="select", label="Modèle d'amélioration faciale",
                           icon="fa-wand-magic-sparkles",
                           options_source="catalog", options_query={"task": FACE_TASK},
                           options_auto=True, help_source="avatarizer",
                           help_fallback={"auto": "Choisi au lancement parmi les modèles de "
                                                  "restauration de visage installés."},
                           show_if="use_enhancer",
                           dom_id={"panel": "face_model", "item": "settingsFaceModel",
                                   "batch": "batchSettingsFaceModel"},
                           contexts=PANEL_ITEM_BATCH, stales=("enhance",)),
        "bbox_shift":   dict(type="range", label="Bbox shift", icon="fa-arrows-up-down", chip=True,
                             dom_id={"panel": "bbox_shift", "item": "settingsBboxShift"},
                             min=-10, max=10, step=1, contexts=PANEL_ITEM_BATCH,
                             help="Décalage vertical de la zone bouche (px). 0 = auto. "
                                  "Photo animée seulement : sans effet sur un avatar 3D.",
                             stales=("animate",), line_names=("bbox",)),
    },
)

# ── Format et qualité de SORTIE — la brique COMMUNE (2026-10-28, décision de Fabien D5) ──────────
# L'avatarizer rendait sa vidéo dans le seul format du moteur. Ils s'appliquent APRÈS le visage,
# au même process (`enhance`, « Visage et sortie » : un seul original gardé, `then_settings`) —
# changer de format ne rejoue ni l'animation ni l'amélioration faciale.
from wama.common.utils.output_formats import output_format_params  # noqa: E402

_OUTPUT_PARAMS = output_format_params(
    "video", contexts=PANEL_ITEM_BATCH,
    dom_id_format={"panel": "output_format", "item": "settingsOutputFormat",
                   "batch": "batchSettingsOutputFormat"},
    dom_id_quality={"panel": "output_quality", "item": "settingsOutputQuality",
                    "batch": "batchSettingsOutputQuality"},
)
for _param in _OUTPUT_PARAMS:
    _param.stales = ("enhance",)
PARAMS += _OUTPUT_PARAMS
del _param

PARAMS_JSON = schema_to_dicts(PARAMS)

# ── Réglages UTILISATEUR — dérivés du schéma (contrat 3 de `WAMA_VERIFICATION §8`, 2026-10-18) ──
# La brique commune `user_settings` les garde, les relit et fait naître un job avec eux
# (`new_element_settings`). Ce que l'avatarizer RETIENT d'un dépôt au suivant était écrit à la main
# dans ses vues ; c'est déclaré ici, par la clé de stockage :
#   • les réglages du VOLET (amélioration, décalage), sous leur nom — comme avant ;
#   • la VOIX d'un job porteur de texte (moteur, langue, voix) : réglée dans la modale, pas au volet,
#     elle se retrouve au job suivant — retenue seulement quand elle a servi (`VOICE_SETTINGS`, lu
#     par la vue de création) ;
#   • PAS le modèle d'animation : un modèle nommé ne convient qu'à UNE nature d'avatar, et le
#     suivant peut en changer.
# Ce qui se retient est DÉCLARÉ sur le param (`remember=True` pour la voix, `remember=False` pour
# le modèle d'animation) ; `VOICE_SETTINGS` ne sert plus qu'à la vue de création, qui ne retient
# la voix que lorsqu'elle a servi.
VOICE_SETTINGS = ('tts_model', 'language', 'voice_preset')
# La clé de stockage est celle de TOUTES les apps, `<domaine>.<nom>` d'un réglage retenu
# (`param_schema.setting_key`, bascule du 2026-11-12) : rien à déclarer ici.
