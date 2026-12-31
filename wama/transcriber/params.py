"""
Schéma de paramètres du Transcriber — SOURCE UNIQUE pour la modale (item/batch) et le
volet inspecteur (card/batch/file). La structure (type, choices, défaut) est DÉRIVÉE du
modèle `Transcript` ; seule la surcouche UI (libellés, options dynamiques, visibilité
conditionnelle, basique/avancé) est déclarée ici. Voir `common/utils/param_schema.py`.
"""

from wama.common.services.translation_process import translator_param
from wama.common.utils.auto_model import intent_param
from wama.common.utils.param_schema import derive_from_model, schema_to_dicts
from .utils.model_config import DENOISE_RESOLUTION, DENOISE_TASK, LANGUAGE_TASK
from .models import Transcript

# Ordre = ordre d'affichage. Les libellés/aides vivent ICI (un seul endroit) tant qu'ils
# ne sont pas portés dans le modèle (verbose_name/help_text).
PARAMS = derive_from_model(
    Transcript,
    include=[
        # Ordre = déroulé logique du process : moteur → mots-clés → prétraitement (avant transcription)
        # → diarisation → résumé → cohérence.
        # NB : temperature/max_tokens RETIRÉS des réglages utilisateur — en ASR on veut la
        # REPRODUCTIBILITÉ (pas la créativité), et ces deux réglages étaient inertes/trompeurs
        # (Whisper ne les utilise pas ; le câblage max_tokens était cassé). Le découpage des
        # audios longs se gère en interne (chunking + sync timestamps), pas via un plafond exposé.
        "backend",
        # Curseur rapide/qualité commun (chantier C) : depuis que le select sert « auto » (F4b ⑦,
        # 2026-09-30), toute app qui sert « auto » le porte (`tests_intent_vision`). Une COLONNE de
        # la card depuis le 2026-12-10 (il était un réglage d'app seul : réglé au volet d'une card
        # ou d'un lot, il se perdait au rechargement) ; vide, le réglage d'app de l'utilisateur —
        # `quality_intent_of(item, 'transcriber')`. Il arbitre DANS le palier de la politique
        # « Whisper d'abord » (`options_resolution` du select), il ne la remplace pas.
        "quality_intent",
        # L'usage de l'enregistrement (2026-12-19, `WAMA_QUALITE §10.13` M5 marche 2) : le tirage
        # « auto » classe sur la mesure WAMA des jeux qui le servent (`options_resolution.usage`).
        "usage",
        # Verbatim ou cohérence (2026-12-28) : ce que l'usage propose, et que l'utilisateur change ici ou
        # sur la page de correction. Ne relance rien.
        "fidelity",
        "hotwords",
        "clean_mode",
        "preprocess_audio",
        # Le modèle de ce débruitage (2026-12-14) — tiré par sa tâche, comme ceux du composer.
        "denoise_model",
        "level_speech",
        "use_prepared_audio",
        "vad_mode",
        "language_mode",
        # Le modèle qui écoute ces langues (2026-12-14) — tiré par sa tâche, comme le débruiteur.
        "language_model",
        "enable_diarization",
        "diarization_model",
        "generate_summary",
        "summary_type",
        "verify_coherence",
        "coherence_rewording",
        # Le modèle de langage de ces deux process (2026-12-12) — le select du Reader et du Describer.
        "llm_model",
        # La traduction (2026-12-31) : son interrupteur, sa langue, son modèle — l'étape du Describer.
        "translate_transcript",
        "output_language",
        "translation_model",
        # Le document de sortie (2026-10-21, page de correction devenue SURFACE — décision de
        # Fabien : des réglages de la card, rendus sur la surface par la brique « Réglages de
        # l'élément ») : titre, date, noms des intervenants. Contexte `surface` SEUL : ni la
        # modale, ni le volet, ni le nœud du Studio ne les montrent ; une route d'ÉLÉMENT les
        # écrit (`views.ITEM_ONLY_SETTINGS`), jamais celle d'un lot.
        "title",
        "meeting_date",
        "speaker_map",
        # La version écoutée de l'audio à la correction (2026-10-22) : un réglage de la PAGE, lu
        # et écrit par elle (`Surface.sources_setting`), que la brique « Écouter » du transport
        # pose — aucune surface de saisie ne le montre.
        "listened_sources",
    ],
    overrides={
        # dom_id = ID legacy SCOPÉ PAR CONTEXTE → migration sans casse : le volet (panel) et la
        # modale (item) gardent CHACUN leurs IDs/n​oms existants, donc le JS de chaque surface
        # continue de marcher, et on rend les deux depuis CE schéma unique sans collision d'ID.
        "backend": dict(
            chip=True,
            type="select", label="Modèle de transcription",
            icon="fa-microchip", dom_id={"panel": "backendSelect", "item": "settingsBackend"},
            # ── Route F4b ⑦ (2026-09-30, décision de Fabien) — les options viennent du CATALOGUE,
            # au grain MODÈLE (Qwen3-ASR 0.6B OU 1.7B, Canary OU Parakeet), bornées par la TÂCHE —
            # jamais par la source : un modèle installé depuis le model manager entre sans une
            # ligne de code, et s'il n'a pas de backend il est GRISÉ avec la raison (`backend_missing`).
            # Valeurs = CLÉS entières (migration 0027). Jusque-là : une liste de MOTEURS servie par un
            # endpoint propre à l'app et remplie en JS (`loadBackendsAsync`), traduite ensuite en
            # modèle par sous-chaîne.
            options_source="catalog",
            options_query={"task": "transcription"},
            # « auto » + prévision : le lancement résout (`backends.manager.resolve_auto_key`).
            options_auto=True,
            # Politique « Whisper d'abord » et entrée que la card FOURNIT (un audio : un modèle qui
            # exige autre chose ne sort pas du tirage). Déclarées ICI, lues par le lancement ET la
            # prévision — jusqu'au 2026-10-01 elles vivaient dans le gestionnaire, et la prévision
            # annonçait Qwen3-ASR quand le lancement tirait Whisper.
            # `usage` (2026-12-19) : le CHAMP de la card qui nomme son usage — lu sur l'élément au
            # lancement, envoyé par le navigateur pour la prévision (`auto_model.FIELD_RESOLUTION_KEYS`).
            # `language` (2026-12-20) : le champ qui porte la langue de la card (celle que la
            # transcription a entendue, '' avant) — le modèle porte une capacité par langue, la
            # card tire celle de SA langue (`unified_index.lot_capacities`).
            options_resolution={"priority": ["whisper", "vibevoice", "qwen"],
                                "available_inputs": ["work_audio"], "usage": "usage",
                                "language": "language"},
            # Les modèles DISTANTS que la clé de l'utilisateur ouvre (Albert…), selon son niveau
            # cloud — et, depuis le même soir, le tirage « auto » les reçoit aussi pour un profil
            # « cloud autorisé » (`auto_model.declared_cloud_keys`).
            options_cloud=True,
            default="auto",
            # Pas de domaine de porte (`options_domain`, retiré le 2026-10-07 — règle UNIQUE de
            # toutes les apps) : sans `choices`, la porte des outils ne refuse rien, `save()`
            # normalise (`catalogue_value`, anciens noms compris), le lancement refuse un modèle
            # que rien ne sert ; l'assistant découvre les modèles par `list_ai_models`.
            # Pas d'aide statique : la note de DONNÉE du champ (« Clé de catalogue… ») ne s'affiche
            # sous aucun select de catalogue (`param_schema.derive_from_model`, règle commune depuis
            # le 2026-12-15) ; le descriptif du modèle choisi s'affiche sous le select (WamaModelHelp).
            help_source="transcriber",
            help_fallback={"auto": "Choisit le modèle au lancement : Whisper d'abord, puis selon "
                                   "la mémoire GPU libre et, si votre profil l'autorise, un modèle "
                                   "distant."},
            # Ce que chaque réglage PÉRIME (`Param.stales`, 2026-10-05) : `ProcessSpec.watched`
            # s'en dérive. Les INTERRUPTEURS des process optionnels (diarisation, résumé,
            # cohérence) n'en déclarent pas : ils sont le `toggle` de leur process.
            stales=("transcribe",),
        ),
        # Le curseur pèse sur CHAQUE tirage « auto » de la card (`resolve_model_choice` le lit,
        # `quality_intent_of`) : le modèle de transcription, et le modèle de langage du résumé et de
        # la cohérence (2026-12-13 — « auto » y est le tirage commun depuis le 12/12).
        "quality_intent": intent_param(
            dom_id={"panel": "qualityIntent", "item": "settingsQualityIntent"},
            show_if={"any": [{"field": "backend", "equals": "auto"},
                             {"field": "language_model", "equals": "auto"},
                             {"all": ["preprocess_audio",
                                      {"field": "denoise_model", "equals": "auto"}]},
                             {"all": [{"any": ["generate_summary", "verify_coherence"]},
                                      {"field": "llm_model", "equals": "auto"}]},
                             {"all": ["translate_transcript",
                                      {"field": "translation_model", "equals": "auto"}]}]},
            stales=("transcribe", "denoise", "summarize", "coherence", "translate"),
        ),
        "usage": dict(
            type="select", label="Usage de l'enregistrement", icon="fa-people-group",
            # Toujours visible depuis le 2026-12-28 (il ne se montrait qu'avec le modèle « auto ») : il
            # propose aussi la fidélité. Avec un modèle nommé, le changer ne périme rien
            # (`auto_model.usage_unread`).
            help="Réunion, entretien, conférence… Il propose la fidélité ci-dessous, et guide le "
                 "modèle « auto » : choisi sur ce que WAMA a mesuré pour des enregistrements de ce "
                 "genre, quand il en a mesuré ; sinon sur toute sa mesure.",
            stales=("transcribe",)),
        "fidelity": dict(
            type="select", label="Fidélité", icon="fa-quote-right",
            help="Verbatim : chaque mot compte, hésitations et répétitions comprises. Cohérence : seul "
                 "le sens compte. « Selon l'usage » : verbatim pour un entretien, cohérence pour tout le "
                 "reste. Choisit le taux d'erreur mis en avant et les petits écarts montrés à la "
                 "correction ; ne relance pas la transcription.",
            stales=()),
        "hotwords": dict(
            chip=True,
            type="textarea", label="Mots-clés contextuels", icon="fa-tags",
            dom_id={"panel": "hotwordsInput", "item": "settingsHotwords"},
            help="Séparés par des virgules", stales=("transcribe",),
            # Lus par le modèle choisi ? Sa capacité `supports_hotwords` (déclarée par la classe
            # du moteur, `BaseModelBackend`) le dit : NeMo (Canary, Parakeet) les ignore. Le champ
            # est alors grisé, raison dite — jamais caché. ⚠ Un modèle installé par la prospection
            # (`huggingface:…`, FrWhisper) ne porte pas encore l'attribut de son moteur au
            # catalogue : inconnu, il reste intact (2026-10-13 ; le grisage de diarisation par
            # `WamaModelCaps`, retiré le 30/09, lisait une capacité qui ne disait pas ce qu'il
            # croyait ; celle-ci est l'attribut que le moteur honore, `workers.py` lui passant
            # les mots-clés dans tous les cas).
            cap_from={"field": "backend", "capability": "supports_hotwords", "mode": "reads",
                      "reason": "Ce modèle ne tient pas compte des mots-clés contextuels."},
        ),
        "clean_mode": dict(
            label="Texte édité (mode propre)", icon="fa-broom",
            help="Retire les répétitions et les mots de remplissage (« euh », « ben »…) : un texte "
                 "à lire plutôt qu'un verbatim. Seuls certains modèles le savent (Fluid Speech).",
            stales=("transcribe",),
            # Lu par le modèle choisi ? Sa capacité `supports_clean_mode` : FAUSSE pour tout moteur
            # de transcription (`SpeechToTextBackend`), vraie pour le modèle qui la déclare
            # (`SUPPORTED_MODELS[…]['capabilities']`) — grisé sinon, raison dite (motif des mots-clés).
            cap_from={"field": "backend", "capability": "supports_clean_mode", "mode": "reads",
                      "reason": "Ce modèle ne rend qu'une transcription verbatim."},
        ),
        "preprocess_audio": dict(
            # `type` et `default` DÉCLARÉS (2026-12-26) : la colonne garde plusieurs valeurs (JSON),
            # son type ne se dérive plus du champ — comme `backend`. Même règle pour `level_speech`,
            # `denoise_model`, `vad_mode` et `language_mode` (`default`).
            type="toggle", default=False,
            label="Prétraitement audio", icon="fa-wand-magic-sparkles",
            dom_id={"panel": "preprocessingToggle", "item": "settingsPreprocess"},
            # Risque MESURÉ (2026-09-25, lot #443 ; banc des prétraitements 2026-10-01,
            # WAMA_QUALITE §9bis) : le débruitage ne bat jamais le nivellement seul, et sur un
            # enregistrement BAS il efface la parole — d'où le nivellement imposé avant lui.
            help_html='Débruitage IA (le modèle ci-dessous), la parole étant d\'abord nivelée<br>'
                      '<span class="text-warning">Dégrade la transcription d\'un enregistrement '
                      'propre ou lointain : à réserver aux fonds très bruyants.</span><br>'
                      '<a href="#" class="text-info text-decoration-none" data-bs-toggle="modal" '
                      'data-bs-target="#preprocessingModal"><i class="fas fa-circle-question"></i> En savoir plus</a>',
            # L'INTERRUPTEUR du process `denoise` (`ProcessSpec.toggle`, 2026-10-21) : comme ceux
            # des autres process optionnels, il ne déclare pas de `stales`.
        ),
        # ── Le MODÈLE du débruitage (2026-12-14, `ROUTE §10.6` 5.5) ──────────────────────────────
        # Le process le nommait en dur (DeepFilterNet) quand la tâche `audio-enhance` en compte
        # plusieurs au catalogue. Le patron du composer (`separation_model`) : options du CATALOGUE
        # bornées par la TÂCHE, « auto » en tête, la même déclaration lue par la prévision et par la
        # glu (`utils/model_config.DENOISE_RESOLUTION` : DeepFilterNet d'abord, mesuré). Un seul modèle
        # installé : son nom à la place du menu.
        "denoise_model": dict(
            type="select", label="Modèle de débruitage", icon="fa-wand-magic-sparkles",
            options_source="catalog",
            options_query={"task": DENOISE_TASK},
            options_auto=True,
            options_resolution=DENOISE_RESOLUTION,
            default="auto",
            help_source="transcriber",
            help_fallback={"auto": "Choisi au lancement : DeepFilterNet, mesuré le plus sûr avant "
                                   "une transcription, sinon le meilleur modèle installé."},
            show_if="preprocess_audio",
            stales=("denoise",),
        ),
        "level_speech": dict(
            type="toggle", default=False,
            label="Nivellement de la parole", icon="fa-sliders",
            help="Amène chaque voix au même niveau tout au long de l'audio (les voix faibles sont "
                 "remontées, les fortes rabaissées, sans remonter le bruit des silences). Appliqué "
                 "en premier, avant le prétraitement. Mesuré : aide les enregistrements lointains "
                 "ou faits à bas niveau, neutre sur un enregistrement propre.",
            # L'INTERRUPTEUR du process `level` (`ProcessSpec.toggle`, 2026-11-18) : comme ceux des
            # autres process optionnels, il ne déclare pas de `stales` — la transcription, qui
            # écoute son audio, le suit par l'empreinte de cet audio. Coché d'office et verrouillé
            # quand le débruitage est activé (`required_by_steps`).
        ),
        "use_prepared_audio": dict(
            label="Transcrire l'audio préparé", icon="fa-ear-listen",
            help="Décoché : l'audio nivelé ou débruité reste produit et écoutable (aperçu, page de "
                 "correction — pour mieux entendre en corrigeant), mais la transcription et les "
                 "locuteurs écoutent l'original."),
            # L'interrupteur d'une LECTURE (`ProcessSpec.upstream_switch`, 2026-10-22), pas d'un
            # réglage surveillé : changer de source périme la transcription par la photo de ses
            # amonts, seulement si un audio préparé existe.
        "vad_mode": dict(
            type="select", default="auto", label="Filtre de parole (VAD)", icon="fa-wave-square",
            help="Whisper et Albert sautent les passages jugés sans parole. « Auto » vérifie "
                 "d'abord que le filtre "
                 "ne rejette pas une parole lointaine (entretien enregistré à distance) et le "
                 "désactive alors. « Désactivé » garde tout, au risque de texte inventé dans les "
                 "longs silences.", stales=("transcribe",)),
        "language_mode": dict(
            type="select", default="auto", label="Langues parlées", icon="fa-language",
            help="« Auto » écoute plusieurs passages de l'audio avant de transcrire : s'il entend "
                 "plusieurs langues, chaque passage est transcrit dans la sienne. « Une seule » "
                 "garde la même langue partout (évite qu'un passage bruité soit traduit). "
                 "« Plusieurs » la redécide à chaque passage de 30 s.", stales=("transcribe",)),
        "language_model": dict(
            type="select", label="Modèle d'écoute des langues", icon="fa-ear-listen",
            options_source="catalog", options_query={"task": LANGUAGE_TASK}, options_auto=True,
            help_source="transcriber",
            help_fallback={"auto": "Choisi au lancement parmi les modèles installés qui "
                                   "reconnaissent la langue parlée."},
            stales=("transcribe",)),
        "enable_diarization": dict(
            chip=True, chip_label="Diarisation",label="Identifier les locuteurs", icon="fa-users",
            dom_id={"panel": "diarizationToggle", "item": "settingsDiarization"},
            help="Séparation des locuteurs (pyannote)"),
        "diarization_model": dict(
            type="select", label="Modèle de diarisation", icon="fa-users-gear",
            show_if="enable_diarization",
            help="community-1 succède à 3.1 (mêmes auteurs). En cours d'évaluation sur des "
                 "réunions annotées : le meilleur des deux n'est pas encore établi.",
            stales=("diarize",)),
        "generate_summary": dict(
            chip=True, chip_label="Résumé",label="Générer un résumé", icon="fa-file-lines",
            dom_id={"panel": "globalGenerateSummary", "item": "settingsGenerateSummary"}),
        "summary_type": dict(
            type="radio", label="", icon="fa-list", show_if="generate_summary",
            radio_name={"panel": "globalSummaryType", "item": "summary_type"}, inline=True,
            choices=[("structured", "Structuré"), ("meeting", "Réunion")],
            stales=("summarize",),
        ),
        "verify_coherence": dict(
            chip=True, chip_label="Cohérence",label="Vérifier la cohérence", icon="fa-check-double",
            dom_id={"panel": "globalVerifyCoherence", "item": "settingsVerifyCoherence"},
            help="Relit toute la transcription : un score, des remarques, et les passages douteux, "
                 "à revoir un à un dans la page de correction."),
        "coherence_rewording": dict(
            label="Proposer des reformulations", icon="fa-pen-nib", show_if="verify_coherence",
            help="À cocher pour une réunion ou un compte rendu : chaque passage est proposé corrigé, "
                 "à accepter ou à écarter. Décoché (entretien, verbatim) : les passages douteux sont "
                 "signalés, rien n'est reformulé.",
            stales=("coherence",)),
        # ── Le modèle de LANGAGE du résumé et de la cohérence (2026-12-12, décision de Fabien) ──
        # Le select du Reader et du Describer (`reader/params.py`, « llm_model ») : options du
        # catalogue, distants que les clés du compte ouvrent (`options_cloud`), « auto » = le tirage
        # POUR le compte de la card (`llm_utils.card_llm_key`) : local, ou distant quand son profil
        # l'ouvre — le tirage commun du select, celui que la PRÉVISION affiche (`options_auto`) ; le
        # funnel local d'avant n'en est que le repli (catalogue muet). Une clé désigne un modèle,
        # jamais remplacé en silence.
        "llm_model": dict(
            type="select", label="Modèle de langage", icon="fa-brain", chip=True,
            options_source="catalog",
            options_query={"model_type": "llm"},
            options_auto=True,
            # Un modèle qui COMPLÈTE du texte (2026-12-13) : déclaré ici, le tirage au lancement et la
            # prévision sous le select le lisent au même lieu (`auto_model.RESOLUTION_KEYS`).
            options_resolution={"requires": ["completion"]},
            options_cloud=True,
            help_source="transcriber",
            help_fallback={"auto": "Choisi au lancement selon le curseur rapide/qualité : un "
                                   "modèle local, ou distant si votre profil autorise le cloud."},
            show_if={"any": ["generate_summary", "verify_coherence"]},
            stales=("summarize", "coherence"),
        ),
        "translate_transcript": dict(
            chip=True, chip_label="Traduction", label="Traduire la transcription", icon="fa-language",
            help="Ajoute la transcription dans une autre langue. Le texte entendu reste celui de la "
                 "card, celui que l'on corrige et que l'on mesure ; la traduction est à côté."),
        "output_language": dict(
            type="select", label="Traduire en", icon="fa-globe", show_if="translate_transcript",
            help="Un texte déjà dans cette langue n'est pas retraduit.", stales=("translate",)),
        "translation_model": translator_param(
            help_source="transcriber", show_if="translate_transcript", stales=("translate",)),
        "title": dict(type="text", label="Titre du document", icon="fa-heading",
                      contexts=("surface",), help="ex. Réunion projet WAMA"),
        "meeting_date": dict(label="Date", icon="fa-calendar", contexts=("surface",)),
        "speaker_map": dict(type="mapping", label="Intervenants", icon="fa-users",
                            contexts=("surface",),
                            help="Renommez chaque intervenant. Les noms apparaissent dans le "
                                 "document de sortie (l'audio et les segments ne sont pas modifiés)."),
        "listened_sources": dict(type="mapping", label="Version écoutée", icon="fa-headphones",
                                  contexts=("surface",),
                                  help="L'audio que lit la page de correction : l'original, ou la "
                                       "sortie d'un process qui le prépare."),
    },
)

PARAMS_JSON = schema_to_dicts(PARAMS)

# ── Réglages UTILISATEUR du volet (brique commune `user_settings`) — dérivés du schéma ────
# Le volet EST la surface des défauts utilisateur.
# La clé de stockage est celle de TOUTES les apps, `<domaine>.<nom>` d'un réglage retenu
# (`param_schema.setting_key`, bascule du 2026-11-12) : rien à déclarer ici.
