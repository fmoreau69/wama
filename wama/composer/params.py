"""
Schéma de paramètres Composer — inspecteur contextuel du volet (compose-panel).

Params éditables per-item : `model` (le type music/sfx en est dérivé) + `duration`, et **format/qualité
de fichier via la BRIQUE COMMUNE** (output_format_params_for_app : domaine audio + early-binding déduits
d'APP_CATALOG). On garde les champs compose existants (id=) ; câblage via initFromSchema (panel dom_id-aware).
cardSettings générique lit les data-model/data-duration de la racine de card.
"""
from wama.common.utils.auto_model import intent_param
from wama.common.utils.param_schema import Param, schema_to_dicts, seed_param, temperature_param
from wama.common.utils.output_formats import output_format_params_for_app
from wama.composer.utils.model_choice import (AUTO_MUSIC, AUTO_SFX, LYRICS_RESOLUTION, LYRICS_TASK,
                                              PARTS_EXTRACTION_TASK, SCORE_EXTRACTION_TASK,
                                              SEPARATION_TASK, TASKS)
from wama.composer.utils.vocals import (AUTO as VOCALS_AUTO, CAPABILITY as VOCALS_CAPABILITY,
                                        CHOICES as VOCALS_CHOICES, SONG as VOCALS_SONG)

PANEL = ("panel",)
PANEL_ITEM = ("panel", "item")
# Batch = ce que la modale de lot POSTE (model/duration/format/qualité) — le prompt reste
# per-item. Modale batch DÉDIÉE (contrat reader, 17/08) rendue de ce schéma.
PANEL_ITEM_BATCH = ("panel", "item", "batch")
#: Ce qui ne sert qu'à un modèle qui CHANTE : la capacité de sa fiche (`vocals.CAPABILITY`).
SINGS_BINDING = {"field": "model", "capability": VOCALS_CAPABILITY, "mode": "reads",
                 "reason": "Ce modèle ne chante pas : il ne joue que de l'instrumental."}

PARAMS = [
    # Ordre = ordre de DÉCLARATION (WamaParams déroule la liste). Le PROMPT ouvre la modale
    # (décision Fabien 18/08 : l'intention d'abord, les réglages ensuite) — contexts item
    # seulement, donc l'ordre du VOLET (Modèle → Durée → Format → Qualité) est inchangé.
    # Au LOT aussi (2026-11-05, demande de Fabien : « appliquer un prompt depuis la card mère aux
    # cards filles ») : la consigne de chaque fille est SON entrée (`batch_settings.input_settings`)
    # — gardée par défaut, remplacée quand on le choisit sur sa ligne (« remplacer aussi »).
    Param(name="prompt", type="textarea", label="Prompt", icon="fa-pen",
          dom_id={"item": "settingsPrompt", "batch": "batchSettingsPrompt"}, contexts=("item", "batch"),
          # Périme la partition et le rendu (`Param.stales`, dont `ProcessSpec.watched` se dérive).
          stales=("plan", "render")),
    # Route F4b (2026-10-01) : les options viennent du CATALOGUE, bornées par la TÂCHE — jamais par
    # la source : un modèle installé depuis le model manager (YuE2, prospecté) entre sans une ligne
    # de code. Valeurs = CLÉS ENTIÈRES (migration des lignes : `utils/model_choice.normalize`).
    # Groupes par tâche (Musique / Ambiances) et un « auto » PAR GROUPE (`auto:<tâche>`) — la
    # décision « pas de 2 modes : grouper côté serveur + un auto par groupe » ; le type
    # musique/bruitage se DÉRIVE du modèle choisi (décision 2026-07-02, pas de switch de type).
    Param(name="model", type="select", label="Modèle", icon="fa-music", chip=True,
          help_source="composer",
          help_fallback={
              AUTO_MUSIC: "Choix automatique : le meilleur modèle MUSIQUE tenant dans la VRAM libre au lancement.",
              AUTO_SFX: "Choix automatique : le meilleur modèle AMBIANCE / BRUITAGE tenant dans la VRAM libre au lancement.",
          },
          dom_id={"panel": "modelSelect", "item": "settingsModel", "batch": "batchSettingsModel"},
          contexts=PANEL_ITEM_BATCH,
          options_source="catalog",
          options_query={"task": ",".join(TASKS)},
          options_group="task", options_auto="group",
          # Les modèles proposés SONT ceux du composer : leurs entrées ouvrent les ports de la card
          # (la partition de YuE2, 2026-10-01) — `app_registry.app_input_ports`.
          options_ports=True,
          default=AUTO_MUSIC, stales=("plan", "render")),
    # Voix (2026-10-04, question de Fabien : « chant ou pas, dans le prompt ou par un réglage ? »).
    # Le prompt le dit par sa FORME (paroles balisées) — « auto » le lit ; le réglage tranche quand
    # la forme ne suffit pas. Lu au LANCEMENT (`utils/vocals.prepare_prompt`) et par le tirage
    # « auto » (seuls les modèles qui CHANTENT quand la voix est voulue).
    Param(name="vocals", type="select", label="Voix", icon="fa-microphone", chip=True,
          choices=VOCALS_CHOICES, default=VOCALS_AUTO,
          help="« Auto » : chanté si la card porte des paroles (le réglage « Paroles », ou "
               "un fichier de paroles), instrumental sinon. « Chanson » sans paroles : elles sont "
               "écrites pour vous, dans une langue que le modèle chante. Seuls certains modèles "
               "chantent ; en automatique, le tirage les retient.",
          dom_id={"panel": "vocalsSelect", "item": "settingsVocals", "batch": "batchSettingsVocals"},
          # Grisé, raison dite, sous un modèle qui ne chante pas : la capacité `supports_vocals` de sa
          # fiche (2026-11-05 — « quelle capacité du modèle rend ce réglage utile ? »).
          cap_from=SINGS_BINDING,
          contexts=PANEL_ITEM_BATCH, stales=("plan", "render")),
    # Paroles de l'ÉLÉMENT (2026-10-04) : écrites pour l'utilisateur quand il demande une chanson
    # sans en donner, et éditables ici. Masquées en instrumental (elles ne seraient pas chantées).
    Param(name="lyrics", type="textarea", label="Paroles", icon="fa-music",
          help="Paroles chantées, en sections balisées ([Verse], [Chorus]…). Laissées vides, elles "
               "se remplissent seules : écoutées dans le morceau repris (cover), écrites au "
               "lancement si vous demandez une chanson (étape « Paroles écrites »), ou écoutées "
               "dans le morceau produit (« Paroles chantées »). « Écrire les paroles » les écrit "
               "tout de suite, à la longueur du morceau, pour les relire avant de lancer. Des "
               "paroles balisées tapées dans la description y sont déplacées, et un fichier de "
               "paroles se donne par son onglet de la card.",
          show_if={"field": "vocals", "in": [VOCALS_AUTO, VOCALS_SONG]},
          cap_from=SINGS_BINDING,
          # Le bouton « Écrire les paroles » (2026-11-08, décision de Fabien) : la même fonction que
          # l'étape `write_lyrics` (`write_lyrics_for`), sur la description, la durée et le modèle
          # de CE formulaire.
          write_from={"app": "composer", "target": "prompt", "source": "prompt",
                      "duration": "duration", "model": "model", "llm": "llm_model",
                      "label": "Écrire les paroles"},
          dom_id={"item": "settingsLyrics"}, contexts=("item",), stales=("plan", "render")),
    # Curseur rapide/qualité commun (chantier C, 2026-09-20) : visible sur les « auto », lu au
    # LANCEMENT par le tirage (`resolve_auto_model` → `item=gen`). Rendu par le renderer commun
    # (volet : même hôte que le modèle ; modale/lot : lu génériquement par WamaParams.read).
    # Il arbitre AUSSI les modèles des process facultatifs sous « auto » (séparation, partitions
    # complètes, paroles — `model_for_task` passe la card au tirage commun) : visible quand l'un
    # d'eux est tiré, et il périme leurs étapes (2026-12-13, garde générique
    # `CurseurDeQualiteTest.test_the_slider_shows_and_stales_with_every_select_it_draws`).
    Param(name="quality_intent", dom_id={"panel": "qualityIntent", "item": "settingsQualityIntent",
                                          "batch": "batchSettingsQualityIntent"},
          contexts=PANEL_ITEM_BATCH,
          stales=("plan", "render", "separate", "extract_score", "rendered_score", "parts",
                  "rendered_parts", "extract_lyrics", "rendered_lyrics", "write_lyrics"),
          **intent_param(show_if={"any": [
              {"field": "model", "in": [AUTO_MUSIC, AUTO_SFX]},
              {"all": ["separate_stems", {"field": "separation_model", "equals": "auto"}]},
              {"all": [{"any": ["extract_reduced_score", "extract_rendered_score"]},
                       {"field": "score_model", "equals": "auto"}]},
              {"all": [{"any": ["extract_parts", "extract_rendered_parts"]},
                       {"field": "parts_model", "equals": "auto"}]},
              {"all": [{"any": ["extract_input_lyrics", "extract_rendered_lyrics"]},
                       {"field": "lyrics_model", "equals": "auto"}]},
              # L'écrivain des paroles : son select ne se montre que pour une voix « auto » ou
              # « Chanson » ; le curseur, lui, ne se conditionne qu'à des « auto »
              # (`CurseurDeQualiteTest`), comme le texte et la partition du reader.
              {"field": "llm_model", "equals": "auto"},
          ]})),
    # `default=210` (3:30, la durée d'une chanson — Fabien, 2026-10-04 ; c'était 10 s) : celui du
    # bouton « Réinitialiser » et d'un profil neuf. Sans défaut, un curseur rendu sans valeur se
    # posait au MILIEU de l'échelle (305 s) avec un libellé vide — vu au navigateur le 2026-10-03.
    # Un modèle qui produit moins (MusicGen : 30 s) le BORNE par `cap_from`.
    # `display_format` : « 3:30 » partout où la valeur se lit (curseur, bornes, chip).
    # `default_from` : un audio de travail déposé (cover) PROPOSE sa propre durée.
    # `step=1` (Fabien, 2026-12-05 ; c'était 5) : la durée d'un morceau repris tombe à la seconde,
    # un pas de 5 la ramenait au cran voisin dès que la ⚙ s'enregistrait (214 s → 215).
    Param(name="duration", type="range", label="Durée", icon="fa-clock", min=10, max=600, step=1,
          default=210, unit="s", display_format="duration", chip=True,
          default_from={"port": "work_audio", "property": "duration"},
          dom_id={"panel": "durationSlider", "item": "settingsDuration",
                  "batch": "batchSettingsDuration"},
          contexts=PANEL_ITEM_BATCH,
          # Le curseur S'ARRÊTE à ce que le modèle choisi sait produire (MusicGen 30 s, Music 3
          # 300 s) : avant, 10 min étaient proposées et la tâche réduisait en silence au
          # lancement. Capacité du catalogue, la même que `clamp_duration` lit ; « auto » ou
          # modèle sans plafond déclaré → curseur du schéma, intact.
          # Et GRISÉ, raison dite, sous un moteur qui ne la lit pas (2026-12-06, YuE2 : la chanson
          # dure ce que ses paroles font durer) — ce que son moteur déclare (`supports_duration`).
          # Capacité absente (ligne pas encore synchronisée, « auto ») : intact.
          cap_from=[{"field": "model", "capability": "max_duration_s"},
                    {"field": "model", "capability": "supports_duration", "mode": "reads",
                     "reason": "Ce modèle ne règle pas la durée : la chanson dure ce que ses "
                               "paroles font durer."}],
          # La durée est au RENDU seul : la partition ne la lit pas.
          stales=("render",)),
    # La TEMPÉRATURE du moteur (2026-10-21) : le réglage commun, lié au modèle — MusicGen la lit
    # (1 par défaut), un moteur qui ne la reçoit pas la grise. Au RENDU seul, comme la durée.
    Param(name="temperature", **temperature_param(
        "model", dom_id={"panel": "temperatureSlider", "item": "settingsTemperature",
                         "batch": "batchSettingsTemperature"},
        contexts=PANEL_ITEM_BATCH, stales=("render",))),
    # Sa GRAINE (2026-10-22) : le moteur qui la lit tire la même version du morceau. YuE la lit
    # pour la partition ET le rendu (`plan_score`) : elle périme les deux. Pas de top_p : aucun
    # moteur du composer ne le lit, le réglage y serait grisé partout.
    Param(name="seed", **seed_param(
        "model", dom_id={"panel": "seedInput", "item": "settingsSeed",
                         "batch": "batchSettingsSeed"},
        contexts=PANEL_ITEM_BATCH, stales=("plan", "render"))),
    # PARTITION RÉDUITE AUTONOME (2026-11-07, décision de Fabien) : la case du process `extract_score`
    # — la mélodie de l'audio repris, pour tout cover, même sans rien rendre. IMPOSÉE quand le
    # modèle choisi reprend le cover PAR sa partition (YuE2, `ProcessSpec.required_by`) : la case
    # se coche et se verrouille, en le disant. Ne périme qu'elle-même.
    Param(name="extract_reduced_score", type="toggle", label="Partition réduite",
          icon="fa-music",
          help="Écrit la mélodie de l'audio repris (cover) en partition, lisible et corrigeable "
               "dans la page « Éditer la partition ». Imposée par un modèle qui reprend le "
               "morceau par sa partition.",
          dom_id={"panel": "extractReducedScore", "item": "settingsExtractReducedScore",
                  "batch": "batchSettingsExtractReducedScore"},
          contexts=PANEL_ITEM_BATCH, stales=("extract_score",)),
    # RENDU FACULTATIF (2026-11-07, décision de Fabien : « la génération d'un cover ne devrait pas
    # être une étape obligatoire ») : la case du process `render`. Coupé, rien n'est rendu — ni sa
    # sortie, ni les partition et paroles de sortie, qui ne lisent que lui (`starved`) : la card
    # ne garde que ses partitions et ses paroles d'entrée.
    Param(name="generate_audio", type="toggle", label="Générer le morceau",
          icon="fa-wave-square", default=True,
          help="Rend l'audio depuis la consigne (et la partition, quand le modèle en suit une). "
               "Décochez pour n'obtenir que les partitions ou les paroles d'un morceau.",
          dom_id={"panel": "generateAudio", "item": "settingsGenerateAudio",
                  "batch": "batchSettingsGenerateAudio"},
          contexts=PANEL_ITEM_BATCH, stales=("render",)),
    # PISTES SÉPARÉES (2026-11-12, demande de Fabien) : la case du process optionnel `separate` —
    # l'audio repris → une piste par source (voix, batterie, basse…), chacune devenant une card du
    # lot de celle-ci, à transcrire seule. Ne périme qu'elle-même.
    Param(name="separate_stems", type="toggle", label="Séparation des pistes",
          icon="fa-layer-group",
          help="Sépare l'audio repris en pistes (voix, batterie, basse, guitare, piano, autres) : "
               "chaque piste devient une card du lot de celle-ci, avec ses propres réglages — par "
               "exemple pour écrire la partition d'un seul instrument, plus juste que celle du "
               "mélange. Les cards des pistes ne se lancent pas d'elles-mêmes.",
          dom_id={"panel": "separateStems", "item": "settingsSeparateStems",
                  "batch": "batchSettingsSeparateStems"},
          contexts=PANEL_ITEM_BATCH, stales=("separate",)),
    # Le MODÈLE des pistes séparées : le patron de `parts_model` (options du CATALOGUE bornées par
    # la TÂCHE, « auto » en tête). Le nombre de pistes est une capacité du modèle (`stems`).
    Param(name="separation_model", type="select", label="Modèle de séparation des pistes",
          icon="fa-layer-group",
          options_source="catalog",
          options_query={"task": SEPARATION_TASK},
          options_auto=True,
          help_source="composer",
          help_fallback={"auto": "Choisi au lancement : le meilleur modèle de séparation installé "
                                 "tenant dans la mémoire GPU libre."},
          default="auto",
          dom_id={"panel": "separationModel", "item": "settingsSeparationModel",
                  "batch": "batchSettingsSeparationModel"},
          contexts=PANEL_ITEM_BATCH, stales=("separate",)),
    # Les PISTES À EXTRAIRE (2026-11-13, SAM Audio) : un modèle par REQUÊTE extrait chaque source
    # qu'on lui nomme ; un modèle à liste fixe (Demucs) ne lit pas ce réglage — grisé, raison dite
    # (capacité `stems_by_query`). Libellés français du vocabulaire commun ou noms libres.
    Param(name="separation_stems", type="text", label="Pistes à extraire",
          icon="fa-list-check",
          help="Les instruments à extraire, séparés par des virgules (ex. « Voix, Batterie, Piano, "
               "Cordes ») — un nom par piste, une passe par piste. Vide : la liste que le modèle "
               "propose. Seuls les modèles qui séparent sur demande (SAM Audio) le lisent.",
          default="",
          cap_from={"field": "separation_model", "capability": "stems_by_query", "mode": "reads",
                    "reason": "Ce modèle rend des pistes fixes : il ne lit pas cette liste."},
          dom_id={"panel": "separationStems", "item": "settingsSeparationStems",
                  "batch": "batchSettingsSeparationStems"},
          contexts=PANEL_ITEM_BATCH, stales=("separate",)),
    # REFUSION (2026-11-16, demande de Fabien) : la case du process optionnel `remix` — l'original
    # recomposé sans les pistes dont la card est désactivée (2026-12-01), la SORTIE de l'étape (plus
    # une card du lot depuis le 2026-11-17). Ne périme qu'elle-même.
    Param(name="remix_stems", type="toggle", label="Refusion des pistes",
          icon="fa-sliders",
          help="Recompose le morceau à partir de ses pistes séparées, sans celles qu'on retire "
               "(« Pistes à retirer », ou la card d'une piste désactivée : par exemple sans la "
               "batterie, sans la voix), et avec celles qu'on y ajoute (« Éléments d'entrée » "
               "de la card). Le morceau d'origine sert de base : ce qu'on garde n'est "
               "pas abîmé par la séparation. Le résultat s'écoute dans l'onglet « Refusion des "
               "pistes » de l'aperçu de la card.",
          dom_id={"panel": "remixStems", "item": "settingsRemixStems",
                  "batch": "batchSettingsRemixStems"},
          contexts=PANEL_ITEM_BATCH, stales=("remix",)),
    # « Pistes à retirer » : LE fait de la refusion (2026-12-02, décision de Fabien, après le retrait
    # du 2026-12-01 qui avait privé le Studio, l'assistant et les lots de toute refusion en un seul
    # lancement — R270 annulé) : posé sur la card du morceau, AVANT comme après la séparation ; la
    # désactivation d'une card de piste l'ÉCRIT (`ProcessSpec.composes_derived` le nomme,
    # `card_activity`) ; l'état de chaque card de piste s'y LIT. Une SÉLECTION (clic droit) ne
    # l'écrit plus : elle vaut pour son rendu seul (2026-12-24).
    Param(name="remix_without", type="text", label="Pistes à retirer",
          icon="fa-volume-xmark",
          help="Les pistes à retirer de la refusion, séparées par des virgules (ex. « Batterie, "
               "Voix ») — les noms des pistes séparées. Se règle avant la séparation ; ensuite, "
               "désactiver la card d'une piste (menu « … ») l'ajoute ici, la réactiver l'en retire. "
               "Vide : le morceau d'origine, intact.",
          default="",
          dom_id={"panel": "remixWithout", "item": "settingsRemixWithout",
                  "batch": "batchSettingsRemixWithout"},
          contexts=PANEL_ITEM_BATCH, stales=("remix",)),
    # Les NIVEAUX (2026-11-17) : ce que règle le mixage en temps réel de la page d'édition (brique
    # « Mixage »), une piste par clé — sur la page seulement, comme les noms des intervenants.
    # La BORNE d'un niveau (2026-11-17) se déclare ICI, une fois : le curseur de la brique et la
    # refusion (`tasks.level_bounds`) la lisent. ×2 (+6 dB), ce que le curseur offrait — proposé,
    # la valeur est à Fabien (la refusion acceptait ×4).
    Param(name="remix_levels", type="mapping", label="Niveaux des pistes", icon="fa-sliders",
          help="Le niveau de chaque piste dans la refusion (1 = telle quelle, 0,5 = à moitié, "
               "1,5 = plus fort, 2 au plus) — réglé à l'oreille dans la page d'édition ; une piste "
               "à 0 reste un niveau : on la RETIRE par « Pistes à retirer » ou en désactivant sa "
               "card.",
          min=0.0, max=2.0,
          contexts=("surface",), stales=("remix",)),
    # LE COVER REPREND LA REFUSION (2026-11-18, décision de Fabien : « le cover peut se faire à
    # partir de l'audio d'entrée ou de la refusion ») : l'interrupteur de LECTURE du rendu et de la
    # partition réduite (`ProcessSpec.upstream_switch`), sur leur seul audio. Coché, la refusion est
    # cochée d'office et verrouillée (`required_by_steps`) ; sans pistes séparées, le rendu est privé
    # de son entrée et le dit. Sans objet sur une card piste (`inapplicable_settings`) : sa refusion
    # n'existe pas, le cover y reprend sa piste. Rangé avec le rendu, qu'il périme.
    Param(name="cover_from_remix", type="toggle", label="Le cover reprend la refusion",
          icon="fa-sliders",
          help="Coché : le cover part du morceau refusionné (sans les pistes retirées) au lieu de "
               "l'audio d'entrée — la refusion est alors faite d'office, et la partition réduite "
               "que suit le rendu en est tirée. Décoché : l'audio d'entrée, tel quel.",
          dom_id={"panel": "coverFromRemix", "item": "settingsCoverFromRemix",
                  "batch": "batchSettingsCoverFromRemix"},
          contexts=PANEL_ITEM_BATCH, stales=("render",)),
    # PARTITION COMPLÈTE (2026-10-16, décision de Fabien) : la case qui ACTIVE le process optionnel
    # `parts` (`ProcessSpec.toggle`) — depuis le 2026-10-26 sur l'ENTRÉE : l'audio repris, comme la
    # partition réduite. Ne périme qu'elle-même : le rendu suit la réduite, jamais celle-ci.
    Param(name="extract_parts", type="toggle", label="Partition complète",
          icon="fa-list-ol",
          help="Écrit une partie par instrument entendu (voix, piano, basse, batterie…) dans "
               "l'audio repris (cover), à côté de la partition réduite que le rendu suit. "
               "Lisible et calée sur l'audio dans la page « Éditer la partition ». Une "
               "transcription automatique : à relire.",
          dom_id={"panel": "extractParts", "item": "settingsExtractParts",
                  "batch": "batchSettingsExtractParts"},
          contexts=PANEL_ITEM_BATCH, stales=("parts",)),
    # PARTITION DU RENDU (2026-10-26, décision de Fabien : « on propose les deux ») : la case du
    # process optionnel `rendered_parts` — le morceau PRODUIT → sa partition complète, pour le
    # comparer à l'entrée. Ne périme qu'elle-même.
    # Libellés des cases = libellés des étapes (2026-11-08) : la modale les lit sur l'étape
    # (`wama-params.js`, `stepOfToggle`) ; ceux-ci sont ce que lisent l'assistant et les puces.
    Param(name="extract_rendered_parts", type="toggle", label="Partition complète jouée",
          icon="fa-list-ol",
          help="Après le rendu, écrit la partition complète du morceau PRODUIT, pour la comparer "
               "à celle de l'entrée dans la page « Éditer la partition ». Une transcription "
               "automatique : à relire.",
          dom_id={"panel": "extractRenderedParts", "item": "settingsExtractRenderedParts",
                  "batch": "batchSettingsExtractRenderedParts"},
          contexts=PANEL_ITEM_BATCH, stales=("rendered_parts",)),
    # PARTITION RÉDUITE DU RENDU (2026-11-08, décision de Fabien : la symétrie) : la case du process
    # `rendered_score` — la mélodie et les accords du morceau PRODUIT, par le modèle de la partition
    # réduite de l'entrée. Décochée par défaut. Ne périme qu'elle-même.
    Param(name="extract_rendered_score", type="toggle", label="Partition réduite jouée",
          icon="fa-music",
          help="Après le rendu, écrit la mélodie et les accords du morceau PRODUIT, pour les "
               "comparer à la partition de référence dans la page « Éditer la partition ».",
          dom_id={"panel": "extractRenderedScore", "item": "settingsExtractRenderedScore",
                  "batch": "batchSettingsExtractRenderedScore"},
          contexts=PANEL_ITEM_BATCH, stales=("rendered_score",)),
    # Le MODÈLE des partitions complètes (2026-10-19) : plusieurs modèles peuvent écrire ces process
    # — le patron des modèles de rôle du describer (`asr_model`, route F4b : options du CATALOGUE
    # bornées par la TÂCHE, « auto » en tête et sa prévision). ⚠ Après `model` :
    # `auto_model.catalog_field` rend le PREMIER select de catalogue, celui du rendu.
    # Il sert les DEUX process (entrée et rendu, 2026-10-26) : plus de `show_if` — il ne nomme
    # qu'un champ, et le réglage vaut dès que l'une des deux cases est cochée.
    # Pas de chip : la card ne liste pas un réglage d'un process éteint.
    Param(name="parts_model", type="select", label="Modèle des partitions complètes",
          icon="fa-list-ol",
          options_source="catalog",
          options_query={"task": PARTS_EXTRACTION_TASK},
          options_auto=True,
          help_source="composer",
          help_fallback={"auto": "Choisi au lancement : le meilleur modèle de partition complète "
                                 "installé tenant dans la mémoire GPU libre."},
          default="auto",
          dom_id={"panel": "partsModel", "item": "settingsPartsModel",
                  "batch": "batchSettingsPartsModel"},
          contexts=PANEL_ITEM_BATCH, stales=("parts", "rendered_parts")),
    # Le MODÈLE des partitions RÉDUITES (2026-12-15, `ROUTE §10.6` 5.5 B — un sous-process tire son
    # modèle par sa tâche : un menu s'il y en a plusieurs, son nom sinon) : le même patron, pour les
    # deux process (entrée, rendu). Jusque-là tiré par la tâche sans réglage (`score_extractor()`).
    Param(name="score_model", type="select", label="Modèle des partitions réduites",
          icon="fa-music",
          options_source="catalog",
          options_query={"task": SCORE_EXTRACTION_TASK},
          options_auto=True,
          help_source="composer",
          help_fallback={"auto": "Choisi au lancement : le meilleur modèle de partition réduite "
                                 "installé tenant dans la mémoire GPU libre."},
          default="auto",
          dom_id={"panel": "scoreModel", "item": "settingsScoreModel",
                  "batch": "batchSettingsScoreModel"},
          contexts=PANEL_ITEM_BATCH, stales=("extract_score", "rendered_score")),
    # LES PAROLES ÉCOUTÉES, le même geste en entrée et en sortie (2026-11-08, décision de Fabien) :
    # les cases des deux process d'écoute. Chacun range ses paroles horodatées au mot, que la page de
    # la partition montre sous les notes ; le champ « Paroles » n'est rempli que s'il est vide.
    Param(name="extract_input_lyrics", type="toggle", label="Paroles de l'entrée",
          icon="fa-microphone-lines", default=True,
          help="Écoute les paroles du morceau repris (cover) : posées sous les notes de la partition "
               "de référence, et dans le champ « Paroles » s'il est vide.",
          dom_id={"panel": "extractInputLyrics", "item": "settingsExtractInputLyrics",
                  "batch": "batchSettingsExtractInputLyrics"},
          contexts=PANEL_ITEM_BATCH, stales=("extract_lyrics",)),
    Param(name="extract_rendered_lyrics", type="toggle", label="Paroles chantées",
          icon="fa-microphone-lines",
          help="Après le rendu, écoute ce que le modèle a chanté : posé sous les notes de la "
               "partition jouée, pour comparer avec ce qui était demandé — et dans le champ "
               "« Paroles » s'il est resté vide.",
          dom_id={"panel": "extractRenderedLyrics", "item": "settingsExtractRenderedLyrics",
                  "batch": "batchSettingsExtractRenderedLyrics"},
          contexts=PANEL_ITEM_BATCH, stales=("rendered_lyrics",)),
    # Le MODÈLE qui écoute les PAROLES (2026-11-03, décision de Fabien : les récupérer d'une chanson
    # et les poser dans le champ « Paroles ») : le même patron. Son tirage est propre au chant
    # (`LYRICS_RESOLUTION`, mesuré : Qwen3-ASR entend le chant, Whisper invente — revu le 2026-11-08,
    # gardé). Qwen3-ASR ne date pas les mots : l'aligneur du catalogue les recale.
    Param(name="lyrics_model", type="select", label="Modèle d'écoute des paroles",
          icon="fa-microphone",
          options_source="catalog",
          options_query={"task": LYRICS_TASK},
          options_auto=True,
          options_resolution=LYRICS_RESOLUTION,
          help_source="composer",
          help_fallback={"auto": "Choisi au lancement : Qwen3-ASR d'abord, qui entend le chant là où "
                                 "Whisper invente, puis selon la mémoire GPU libre ; l'heure de "
                                 "chaque mot vient ensuite de l'aligneur."},
          default="auto",
          dom_id={"panel": "lyricsModel", "item": "settingsLyricsModel",
                  "batch": "batchSettingsLyricsModel"},
          contexts=PANEL_ITEM_BATCH, stales=("extract_lyrics", "rendered_lyrics")),
    # Le MODÈLE DE LANGAGE qui ÉCRIT les paroles (process `write_lyrics`, 2026-12-15, `ROUTE §10.6`
    # 5.5 B — jusque-là le réglage du serveur `WAMA_PROMPT_ENRICH_MODEL`) : le select du describer et
    # du reader, local seulement (pas d'`options_cloud` : l'écriture passe par l'enrichissement des
    # prompts, qui n'appelle aucun distant pour le compte). Lu par `app_metadata.lyrics_llm`, l'étape
    # ET le bouton ✍️ (`write_from['llm']`, la valeur du volet). Visible là où le champ « Paroles » et
    # son bouton le sont.
    Param(name="llm_model", type="select", label="Modèle des paroles écrites", icon="fa-brain",
          options_source="catalog",
          options_query={"model_type": "llm"},
          options_auto=True,
          options_resolution={"requires": ["completion"]},
          help_source="composer",
          help_fallback={"auto": "Choisi au lancement selon le curseur rapide/qualité, parmi les "
                                 "modèles de langage locaux."},
          default="auto",
          show_if={"field": "vocals", "in": [VOCALS_AUTO, VOCALS_SONG]},
          dom_id={"panel": "llmModel", "item": "settingsLlmModel", "batch": "batchSettingsLlmModel"},
          contexts=PANEL_ITEM_BATCH, stales=("write_lyrics",)),
]

# Format + qualité de sortie depuis la brique commune (audio, early-binding auto via le catalogue).
PARAMS += output_format_params_for_app(
    "composer",
    contexts=PANEL_ITEM_BATCH,
    dom_id_format={"panel": "output_format", "item": "settingsOutputFormat",
                   "batch": "batchSettingsOutputFormat"},
    dom_id_quality={"panel": "output_quality", "item": "settingsOutputQuality",
                    "batch": "batchSettingsOutputQuality"},
)

PARAMS_JSON = schema_to_dicts(PARAMS)

# ── Réglages UTILISATEUR — dérivés du schéma (contrat 3 de `WAMA_VERIFICATION §8`, 2026-10-18) ──
# La brique commune `user_settings` les garde, les relit et fait naître une génération avec eux
# (`new_element_settings`). Ils se gardent sous le NOM du réglage : c'était déjà le cas (modèle,
# durée, voix, format, qualité, écrits par une liste à la main dans les vues) — frontière des
# données, rien à migrer.
# La clé de stockage est celle de TOUTES les apps, `<domaine>.<nom>` d'un réglage retenu
# (`param_schema.setting_key`, bascule du 2026-11-12) : rien à déclarer ici.
