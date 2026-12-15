"""
Schéma de paramètres Reader — SOURCE UNIQUE pour l'inspecteur (context "panel"), la modale BATCH
(context "batch") et la modale ⚙ d'ITEM (context "item" — rendue par le cycle commun
`WamaParams.settingsModal` depuis le 2026-09-24 ; « Reader n'a pas de modale item » était un
constat périmé).

Dérivé du modèle `ReadingItem` (mode = TextChoices du modèle ; le moteur, du CATALOGUE). Rendu par
`WamaParams.render(container, PARAMS_JSON, {context})`. Les `dom_id` reprennent les IDs LEGACY de
chaque surface → JS existant + apparence préservés. Gabarit : transcriber/params.py.

Depuis le 2026-10-13 la card porte un PIPELINE (`function_specs.PIPELINE` : lecture, mise en
forme, analyse) : chaque réglage déclare les process qu'il PÉRIME (`stales`) — changer de modèle
de langage ne relit pas le document. Les deux process optionnels ont leur interrupteur, et le
modèle de langage qu'ils emploient se choisit (`llm_model`).
"""
from wama.common.utils.auto_model import intent_param
from wama.common.utils.param_schema import (derive_from_model, schema_to_dicts, seed_param,
                                            temperature_param, top_p_param)
from wama.reader.models import ReadingItem
from wama.reader.utils.model_config import (OCR_SPEC, PAGE_ORIENTATION_TASK, SCORE_READING_TASK,
                                            SECOND_READER_SPEC)

#: Les réglages de la lecture du TEXTE ne valent que la case « partition » décochée (2026-11-08) :
#: la page cochée est lue par le process `read_score`, qui a son propre modèle.
READS_TEXT = {"not": "read_as_score"}
READS_SCORE = "read_as_score"

PARAMS = derive_from_model(
    ReadingItem,
    # `output_format` RETIRÉ le 2026-10-28 (décision de Fabien, D4) : le reader rend son texte au
    # TÉLÉCHARGEMENT (`export_binding='late'`, formats déclarés au catalogue) ; ce réglage, posé
    # avant la lecture, n'était lu par aucune tâche ni aucun téléchargement (`REMOVAL_LEDGER`).
    # Le choix du fichier dit seul si la mise en forme part avec lui (TXT : retirée).
    # quality_intent (chantier C, 2026-09-20) : le curseur rapide/qualité commun. Une COLONNE de
    # la card depuis le 2026-12-10 (il était un réglage d'app seul : réglé au volet d'une card ou
    # d'un lot, il se perdait au rechargement) ; vide, le réglage d'app de l'utilisateur (brique
    # `user_settings`) — `auto_model.quality_intent_of(item, 'reader')`, moteur sur « auto ».
    include=["read_as_score", "backend", "score_model", "orientation_model", "quality_intent",
             "mode", "language",
             "llm_model", "llm_temperature", "llm_seed", "llm_top_p", "format_markdown",
             "second_reading", "second_model", "generate_analysis"],
    overrides={
        # LIRE UNE PARTITION (2026-11-08, demande de Fabien : « une détection automatique avec switch
        # automatique, mais qui peut rester un choix de l'utilisateur ») : la case du process
        # optionnel `read_score` (`ProcessSpec.toggle`), que le FICHIER propose — des portées sur la
        # page (`has_staves`, `common/utils/score_page`) —, comme le PDF scanné coche l'OCR de
        # l'anonymizer (`needs_ocr`). Un choix de l'utilisateur reste le sien.
        "read_as_score": dict(
            type="toggle", label="Lire une partition", icon="fa-music",
            dom_id={"panel": "readAsScoreToggle", "batch": "batchSettingsReadAsScore",
                    "item": "rSettings_read_as_score"},
            default_from={"port": "work_file", "property": "has_staves"},
            help="Lit la page comme une PARTITION imprimée : elle est rendue gravée et éditable "
                 "(page « Éditer la partition »), téléchargeable en ABC ou en MusicXML. Cochée "
                 "d'office quand la page porte des portées — décochable.",
        ),
        "quality_intent": intent_param(
            dom_id={"panel": "qualityIntent", "batch": "batchSettingsQualityIntent",
                    "item": "rSettings_quality_intent"},
            stales=("read", "read_score", "format", "analyze"),
            # Le curseur pèse sur le tirage « auto » du modèle QUI LIRA : celui du texte, ou celui
            # de la partition — et sur celui du modèle de langage qui met en forme et analyse le
            # texte (2026-12-13 : « auto » y est le tirage commun depuis le 12/12).
            show_if={"any": [{"all": [READS_TEXT, {"field": "backend", "equals": "auto"}]},
                             {"all": [READS_SCORE, {"field": "score_model", "equals": "auto"}]},
                             {"all": [READS_TEXT, {"field": "llm_model", "equals": "auto"}]},
                             {"field": "orientation_model", "equals": "auto"}]},
        ),
        "backend": dict(
            type="select", label="Moteur OCR", icon="fa-microchip", chip=True,
            dom_id={"panel": "backendSelect", "batch": "batchSettingsBackend", "item": "rSettings_backend"},
            # ── Route F4b, étape ⑤ (2026-10-07) — options par TÂCHE, clés ENTIÈRES ──────
            # Le domaine était `source='reader'` + `task` (2026-09-08), au motif que le reader
            # « possédait » ses moteurs OCR. Ce n'était plus vrai : GLM-OCR est servi par Ollama
            # (sa ligne `ollama:glm-ocr:latest`), et `reader:glm-ocr` n'en était qu'un DOUBLON,
            # retiré (« les modèles ne sont plus déclarés par application », Fabien). Domaine par
            # capacité, déclaré UNE fois (`utils/model_config.OCR_SPEC`, que le tirage « auto »
            # lit aussi) ; valeurs = clés de catalogue (migration 0012) ; lancement par la porte
            # commune (`backend_instance_for_key`, contrat OCR).
            options_source="catalog",
            options_query=OCR_SPEC,
            # « auto » en 1ʳᵉ option + prévision sous le select : le reader RÉSOUT réellement
            # « auto » au lancement (`_select_best_backend`), donc l'option a un sens.
            options_auto=True,
            # Les OCR DISTANTS que les clés de l'utilisateur ouvrent (2026-12-05 : LightOnOCR chez
            # Albert, au catalogue et jamais proposé) — bornés par son profil, servis par
            # `remote_ocr_backend` ; « auto » les tire comme les autres (`declared_cloud_keys`).
            options_cloud=True,
            # Le TYPE des pages choisit le lecteur (2026-12-06, décision de Fabien) : le tirage classe
            # sur la mesure WAMA de ce type (`benchmark_family`, lu dans le champ `mode` de
            # l'élément) ; « Auto » : le type est demandé à un petit modèle au lancement, par le
            # détecteur COMMUN que ce schéma nomme (`detected_by`, 2026-12-07 —
            # `auto_model.FAMILY_DETECTORS`).
            options_resolution={"benchmark_family": "mode", "detected_by": "page_kind"},
            # Descriptif du moteur sous le select (WamaParams → WamaModelHelp ; le script
            # wama-model-help.js doit être CHARGÉ par la page, sinon déclaration inerte).
            # help_source = catalogue, lu sur le DOMAINE du select (desc + VRAM) ; repli statique
            # indexé par CLÉ de catalogue (les valeurs d'option).
            help_source="reader",
            show_if=READS_TEXT,
            help_fallback={
                "auto": "Choisit automatiquement le meilleur moteur disponible selon le document et le GPU "
                        "— un modèle distant compris, quand votre profil l'ouvre au tirage automatique.",
                "huggingface:allenai/olmOCR-2-7B-1025": "olmOCR-2 7B (Allen AI, octobre 2025) — OCR vision (mise en page, tableaux, équations, manuscrit). ~20 Go VRAM.",
                "reader:doctr": "docTR — pipeline détection + reconnaissance, tourne sur CPU. Idéal documents imprimés simples.",
                "ollama:glm-ocr:latest": "GLM-OCR 0.9B (via Ollama) — léger et rapide, bon compromis pour texte imprimé courant.",
            },
            stales=("read",),
        ),
        # Le modèle de la PARTITION (2026-11-08) : celui du process `read_score`, choisi dans la
        # tâche `image-to-score` du catalogue (« auto » = le tirage) — le patron de `parts_model` du
        # composer. Ne périme que lui.
        "score_model": dict(
            type="select", label="Modèle de lecture de partition", icon="fa-music", chip=True,
            options_source="catalog",
            options_query={"task": SCORE_READING_TASK},
            options_auto=True,
            help_source="reader",
            help="",
            help_fallback={"auto": "Choisi au lancement : le meilleur modèle de lecture de "
                                   "partition installé tenant dans la mémoire GPU libre."},
            show_if=READS_SCORE,
            dom_id={"panel": "scoreModelSelect", "batch": "batchSettingsScoreModel",
                    "item": "rSettings_score_model"},
            stales=("read_score",),
        ),
        # Le modèle qui REDRESSE les pages avant toute lecture, texte ou partition (2026-12-14,
        # `ROUTE §10.6` 5.5) : un sous-process tire son modèle par sa TÂCHE — un menu s'il y en a
        # plusieurs, son nom sinon. Le contrat OCR le reçoit par ce nom (`run_contract`).
        "orientation_model": dict(
            type="select", label="Modèle de redressement des pages", icon="fa-rotate",
            options_source="catalog", options_query={"task": PAGE_ORIENTATION_TASK},
            options_auto=True,
            help_source="reader",
            help_fallback={"auto": "Choisi au lancement parmi les modèles installés qui disent de "
                                   "combien une page photographiée est tournée."},
            dom_id={"panel": "orientationModelSelect", "batch": "batchSettingsOrientationModel",
                    "item": "rSettings_orientation_model"},
            stales=("read", "read_score"),
        ),
        # Mode et langue : les réglages que le MOTEUR lit — sa capacité `params` (GLM-OCR la langue
        # seule, docTR aucun ; `READER_MODELS[…]['params']` et `FAMILLES_OLLAMA`). ⚠ olmOCR-2 lit
        # avec la consigne de son auteur et ignore les deux, mais sa ligne (installée par la route)
        # ne déclare pas `params` : rien ne les grise — on ne grise pas sur une absence (⏳ R190).
        # Un moteur qui ne les lit pas les GRISE, raison dite (`cap_from` « reads », 2026-10-13).
        # Ce grisage était câblé à la main dans `reader.js` (`wireEngineParams`, 29/09) et ne
        # grisait plus rien depuis les clés entières du 07/10 (`'reader:' + 'reader:olmocr'`).
        # Depuis le 2026-12-06 il dit aussi le TYPE des pages, qui choisit le moteur en « auto » :
        # le lecteur le mieux mesuré sur ce type (manuscrit, tableaux, graphiques…).
        "mode": dict(
            type="select", label="Type des pages", icon="fa-pen-nib", chip=True,
            dom_id={"panel": "modeSelect", "batch": "batchSettingsMode", "item": "rSettings_mode"},
            help="Choisit le moteur le mieux mesuré sur ce type de page quand le moteur est sur "
                 "« auto ». Auto : un petit modèle de vision regarde les pages au lancement, quand "
                 "des moteurs sont mesurés par type de page.",
            cap_from={"field": "backend", "capability": "params", "mode": "reads",
                      "reason": "Ce moteur ne tient pas compte du type des pages."},
            show_if=READS_TEXT,
            stales=("read",),
        ),
        "language": dict(
            type="text", label="Langue", icon="fa-language", chip=True,
            dom_id={"panel": "languageInput", "batch": "batchSettingsLanguage", "item": "rSettings_language"},
            help="Optionnel (ex. fr, en). Auto-détection si vide.",
            cap_from={"field": "backend", "capability": "params", "mode": "reads",
                      "reason": "Ce moteur ne tient pas compte de la langue indiquée."},
            show_if=READS_TEXT,
            # La mise en forme la lit aussi (indice de langue donné au LLM).
            stales=("read", "format"),
        ),
        # ── Le modèle de LANGAGE et les process qui l'emploient (2026-10-13) ─────────────────
        # « auto » = leur comportement d'avant : le gabarit « par défaut » du describer pour la mise
        # en forme, le modèle par défaut de l'instance pour l'analyse. Une prévision du catalogue
        # ne dirait pas cette règle : le select se TAIT (`options_auto="silent"`, patron du
        # describer). Une clé désigne un modèle, jamais remplacé en silence.
        # Les DISTANTS (2026-12-10, demande de Fabien après le lot #3871) : ceux que les clés du
        # compte — la sienne ou celle que l'instance partage — ouvrent, bornés par son profil, sont
        # proposés ; « auto » tire un distant quand le profil ouvre le tirage automatique
        # (`llm_utils.card_llm_key`), la règle locale sinon. L'appel passe par le compte de la card.
        # ALIGNÉ le 2026-12-12 (décision de Fabien) : « auto » est le tirage commun de ce select,
        # local ou distant, curseur de la card compris — celui d'une app générée, et celui que la
        # PRÉVISION affiche (`options_auto=True`, jusque-là « silent »). La règle locale d'avant ne
        # reste que le repli d'un catalogue muet.
        "llm_model": dict(
            type="select", label="Modèle de langage", icon="fa-brain", chip=True,
            options_source="catalog",
            options_query={"model_type": "llm"},
            options_auto=True,
            # Un modèle qui COMPLÈTE du texte (2026-12-13) : déclaré ici, le tirage au lancement et la
            # prévision sous le select le lisent au même lieu (`auto_model.RESOLUTION_KEYS`).
            options_resolution={"requires": ["completion"]},
            options_cloud=True,
            help_source="reader",
            help_fallback={"auto": "Choisi au lancement selon le curseur rapide/qualité : un "
                                   "modèle local, ou distant si votre profil autorise le cloud."},
            dom_id={"panel": "llmModelSelect", "batch": "batchSettingsLlmModel",
                    "item": "rSettings_llm_model"},
            show_if=READS_TEXT,
            stales=("format", "analyze"),
        ),
        # Sa TEMPÉRATURE (2026-10-21) : le réglage commun, lié au choix du modèle de langage.
        "llm_temperature": temperature_param(
            "llm_model",
            dom_id={"panel": "llmTemperature", "batch": "batchSettingsLlmTemperature",
                    "item": "rSettings_llm_temperature"},
            show_if=READS_TEXT,
            stales=("format", "analyze"),
        ),
        # Ses deux voisins (2026-10-22) : vides = un tirage neuf, celui du modèle.
        "llm_seed": seed_param(
            "llm_model",
            dom_id={"panel": "llmSeed", "batch": "batchSettingsLlmSeed",
                    "item": "rSettings_llm_seed"},
            show_if=READS_TEXT,
            stales=("format", "analyze"),
        ),
        "llm_top_p": top_p_param(
            "llm_model",
            dom_id={"panel": "llmTopP", "batch": "batchSettingsLlmTopP",
                    "item": "rSettings_llm_top_p"},
            show_if=READS_TEXT,
            stales=("format", "analyze"),
        ),
        # Les INTERRUPTEURS des process optionnels : ils sont le `toggle` de leur process, ils ne
        # périment rien. La mise en forme est COCHÉE par défaut : elle avait toujours lieu.
        # Rebaptisé le 2026-10-28 (Fabien, D4) : « Mettre en forme (Markdown) » se lisait comme un
        # FORMAT de sortie. C'est une ÉTAPE (le process `format`), qui se rejoue seule sans refaire
        # la lecture ; le format, lui, se choisit au téléchargement.
        "format_markdown": dict(
            type="toggle", label="Mettre en forme par IA", icon="fa-heading",
            dom_id={"panel": "formatMarkdownToggle", "batch": "batchSettingsFormatMarkdown",
                    "item": "rSettings_format_markdown"},
            show_if=READS_TEXT,
            help="Une étape : un modèle de langage restructure le texte lu (titres, listes, "
                 "tableaux) sans rien en retrancher. Le format du fichier se choisit au "
                 "téléchargement. Le texte natif d'un PDF reste tel quel.",
        ),
        # La SECONDE LECTURE (2026-12-04) : l'interrupteur du process `second_read` et son modèle.
        "second_reading": dict(
            type="toggle", label="Relire avec un second modèle", icon="fa-glasses",
            dom_id={"panel": "secondReadingToggle", "batch": "batchSettingsSecondReading",
                    "item": "rSettings_second_reading"},
            show_if=READS_TEXT,
            help="Pour une page difficile, un manuscrit surtout : un autre modèle relit l'image sans "
                 "voir la première lecture. Là où ils diffèrent, « Corriger le texte » propose les "
                 "deux versions : à vous de choisir. Double le temps de lecture.",
        ),
        "second_model": dict(
            type="select", label="Second modèle", icon="fa-glasses", chip=True,
            options_source="catalog",
            options_query=SECOND_READER_SPEC,
            options_auto="silent",
            # Les distants aussi, et ceux-là seuls qu'un backend OCR sait faire LIRE (le contrat sous
            # lequel le second lecteur s'exécute, `auto_model.cloud_keys_for`) : un modèle de langage
            # d'Albert ou Claude, pas l'abonnement Claude Code.
            options_cloud="ocr",
            help_source="reader",
            help="",
            help_fallback={"auto": "Choisi au lancement : un autre moteur OCR que celui de la première "
                                   "lecture (jamais le même modèle servi ailleurs), sinon un modèle de "
                                   "langage qui voit les images — distants compris, selon votre "
                                   "profil."},
            dom_id={"panel": "secondModelSelect", "batch": "batchSettingsSecondModel",
                    "item": "rSettings_second_model"},
            show_if={"all": [READS_TEXT, "second_reading"]},
            stales=("second_read",),
        ),
        "generate_analysis": dict(
            type="toggle", label="Analyser (résumé, points clés)", icon="fa-magnifying-glass-chart",
            dom_id={"panel": "generateAnalysisToggle", "batch": "batchSettingsGenerateAnalysis",
                    "item": "rSettings_generate_analysis"},
            show_if=READS_TEXT,
        ),
    },
)

PARAMS_JSON = schema_to_dicts(PARAMS)

# ── Réglages UTILISATEUR — dérivés du schéma (contrat 3 de `WAMA_VERIFICATION §8`, 2026-10-18) ──
# La brique commune `user_settings` les garde, les relit et fait naître une lecture avec eux
# (`new_element_settings`). Ils se gardent sous le NOM du réglage : c'était déjà le cas (moteur,
# mode, format, langue et curseur, écrits par une liste à la main dans les vues) — frontière des
# données, rien à migrer —, et c'est sous ce nom que `auto_model.quality_intent_of` relit le curseur.
# La clé de stockage est celle de TOUTES les apps, `<domaine>.<nom>` d'un réglage retenu
# (`param_schema.setting_key`, bascule du 2026-11-12) : rien à déclarer ici.
