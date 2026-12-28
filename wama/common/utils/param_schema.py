"""
Schéma de paramètres WAMA — source unique pour rendre les réglages d'une app dans
TOUTES les surfaces (modale item/batch, volet inspecteur card/batch/file) depuis une
seule description, au lieu de markup dupliqué par template (cause des divergences).

Principe (cf. ROADMAP §2) : la **structure** des champs est DÉRIVÉE du modèle Django
(type, choices, default, help_text, verbose_name) — pas de hardcode — et une surcouche
UI minimale (`overrides`) ajoute ce que le modèle ne connaît pas : contextes d'affichage,
source d'options dynamiques (ex. endpoint backends), visibilité conditionnelle, basique/avancé.

Le rendu (JS/Django) consommera `Param.to_dict()` ; ce module reste pur (aucun rendu ici).
"""

import json
from dataclasses import dataclass, field, asdict
from typing import Any, List, Optional, Tuple

# Feuille sans import Django : les noms des réglages de tirage, tels que la fiche d'un modèle les dit.
from wama.common.utils.model_capabilities import SEED, TEMPERATURE, TOP_P

# Contextes de rendu d'un paramètre :
#   item   = modale « Paramètres » d'un élément
#   batch  = modale « Paramètres » d'un batch
#   panel  = volet droit (inspecteur card/batch/file)
ALL_CONTEXTS = ("item", "batch", "panel")

#: Les AXES de l'image qu'une plage peut borner (`Param.image_axis`, 2026-12-06) : la place du centre
#: des objets, en largeur (de gauche à droite) et en hauteur (du haut vers le bas) — les deux plages
#: d'une ZONE (`detections.within_zone`) —, et leur PROFONDEUR (`"z"`, la distance à la caméra,
#: `detections.within_depth_span`) : les trois arêtes de la boîte où l'on choisit les objets
#: (`WamaParams`, `ROADMAP §17bis`).
IMAGE_AXES = ("x", "y", "z")
#: Les axes du PLAN de l'image : la zone qu'un lecteur dessine sur elle (`WamaPreviewOverlay.drawZone`).
PLANE_AXES = IMAGE_AXES[:2]


@dataclass
class Param:
    """Description d'UN paramètre, indépendante de la surface de rendu."""
    name: str
    type: str                                   # toggle|select|radio|text|textarea|number|range|intent|datetime
                                                # |date|mapping|multiselect|interval
                                                # (`interval` = une PLAGE entre deux bornes, un curseur
                                                #  à DEUX poignées borné par `min`/`max`/`step` —
                                                #  2026-11-28, le plan à flouter de l'anonymizer ; sa
                                                #  valeur : `{"low", "high"}`, `{}` = toute l'étendue,
                                                #  `"outside": true` quand elle est inversée
                                                #  (`invertible`) ; voir `_coerce_interval`)
                                                # (`model_range` = une plage dont VIDE veut dire
                                                #  « celle du modèle » — 2026-12-03, les pas et le
                                                #  guidage de l'imager ; voir `model_owned_values`)
                                                # (`multiselect` = une LISTE de choix, une case par
                                                #  option — 2026-11-19, « ce qu'on floute » de
                                                #  l'anonymizer ; voir `stores_unchecked`. Une longue
                                                #  liste se montre compacte : étiquettes et recherche,
                                                #  2026-12-03 ; ses options : `choices`,
                                                #  `option_groups` ou `options_source`)
                                                # (`datetime` = date et heure locales, 2026-09-28 :
                                                #  programmation d'une card)
                                                # (`date` = une date seule, `AAAA-MM-JJ` — vide l'EFFACE ;
                                                #  `mapping` = {clé: texte}, rendu par la brique qui
                                                #  connaît ses clés — 2026-10-21, titre, date et noms
                                                #  d'intervenants du transcriber, ROUTE §F3b)
                                                # (`intent` = le curseur rapide/qualité commun,
                                                #  `auto_model.intent_param` ; borné par coerce_params)
                                                # (`temperature` = la température d'échantillonnage
                                                #  commune, `temperature_param` ; vide/None = celle
                                                #  du MODÈLE — 2026-10-21)
    label: str = ""
    icon: str = ""                              # classe FontAwesome optionnelle (ex. "fa-microchip")
    dom_id: Any = ""                            # pont de migration : ID DOM legacy (sinon wp-{ctx}-{name}).
                                                # str = toutes surfaces ; dict {ctx: id} = scopé par contexte
                                                # (ex. {"panel": "backendSelect", "item": "settingsBackend"}).
    radio_name: Any = ""                        # nom du groupe radio (str ou dict par contexte, comme dom_id)
    inline: bool = False                        # radios sur une seule ligne (form-check-inline)
    help: str = ""
    help_html: str = ""                         # aide en HTML brut (ex. lien « En savoir plus ») — prime sur help
    default: Any = None
    choices: Optional[List[Tuple[str, str]]] = None   # [(value, label)]
    option_groups: Optional[List[Tuple[str, List[Tuple[str, str]]]]] = None
                                                # select GROUPÉ (optgroup) : [(libellé_groupe, [(value, label)])]
                                                # ex. voix : [("Voix par défaut", [...]), ("Mes voix", [...])]
    min: Optional[float] = None
    max: Optional[float] = None
    step: Any = None                            # pas de la grille (nombre) ; "any" = décimal LIBRE,
                                                # sans grille (un `float` de fonction, 2026-10-12 —
                                                # sans lui, un champ nombre n'accepte que des entiers
                                                # et sa flèche avance de 1 sur une borne de 0 à 1).
                                                # Absent = le comportement du navigateur (pas de 1).
    unit: str = ""                              # unité AFFICHÉE avec la valeur : suffixe d'un range,
                                                # d'un champ nombre (ex. "s", "m")
    min_label: str = ""                         # libellés FORMATÉS des bornes du range (ex. "10s"/"10min")
    max_label: str = ""                         #   — priment sur min/max bruts à l'affichage (P2-bis)
    scale: str = ""                             # "log" = logarithmique (`min` > 0) : la piste d'une
                                                # PLAGE (`interval` — la profondeur en mètres,
                                                # 2026-12-01 : 0,5–2 m y prend la place de 25–100 m),
                                                # et un NOMBRE dans le temps (2026-12-14, la vitesse de
                                                # lecture : sa courbe se dessine en log, et une copie
                                                # se ramène d'un réglage à l'autre dans l'échelle de
                                                # chacun) ; "" = linéaire
    open_ends: bool = False                     # `interval` : une poignée posée à un BOUT laisse ce côté
                                                # OUVERT (« dès 0 m », « jusqu'à l'infini ») — le
                                                # lecteur serveur de la plage applique la même règle
    on_image: bool = False                      # `interval` : la valeur se juge sur l'IMAGE où elle a été
                                                # réglée (2026-12-05, la zone de l'anonymizer, `ROADMAP
                                                # §17bis`) — elle garde son temps, `time` (secondes : la
                                                # marque d'un événement de l'axe, `catalog/marks.py`),
                                                # qu'une page qui montre l'image y pose ; absent : chaque
                                                # objet se juge à sa première image
    image_axis: str = ""                        # `interval` qui borne la PLACE dans l'image (2026-12-06,
                                                # `IMAGE_AXES`) : "x" la largeur, "y" la hauteur — les
                                                # plages d'une ZONE, que le lecteur dessine
                                                # (`WamaPreviewOverlay.drawZone`) et que la page
                                                # d'édition trace sur l'image (`brick-image-boxes.js`) —,
                                                # "z" la profondeur (2026-12-07) : les trois arêtes de la
                                                # BOÎTE que `WamaParams` dessine au-dessus des curseurs
    places_from: Optional[dict] = None          # Les OBJETS d'une sortie montrés à leur place dans cette
                                                # boîte (2026-12-07) : {"port", "property"} comme
                                                # `options_from`, une propriété qui rend `[[x, y, z]]`
                                                # (`detections.object_places`) ; le schéma servi pour UN
                                                # élément reçoit `places`. Posé sur UNE plage d'axe.
    over_time: bool = False                     # Le réglage PEUT VARIER dans le temps : une piste
                                                # d'IMAGES CLÉS par card (2026-12-06, `ROUTE §10.7.15`
                                                # ①, `common/utils/setting_tracks.py`). La moitié du
                                                # schéma ; l'autre est le process qui le lit et dit
                                                # comment il l'honore (`ProcessSpec.over_time`) — sans
                                                # elle, aucune piste n'est proposée. Sans piste, le
                                                # réglage reste sa valeur unique
    contexts: Tuple[str, ...] = ALL_CONTEXTS
    remember: Optional[bool] = None             # Le réglage se RETIENT-il d'un dépôt au suivant
                                                # (préférence de l'utilisateur, brique `user_settings`) ?
                                                # None = oui s'il est au VOLET (contexte `panel`) — le cas
                                                # de presque tous ; True = retenu hors du volet (la voix
                                                # de l'avatarizer, réglée dans la modale) ; False = jamais
                                                # (son modèle d'animation : il ne convient qu'à une nature
                                                # d'avatar). 2026-10-21 : déclaré ici, la règle vivait en
                                                # code dans les `params.py` (`remembered`).
    line_names: Tuple[str, ...] = ()            # Les AUTRES noms qu'une ligne de lot donne à ce réglage
                                                # (`--voice` pour `voice_preset`, `--cfg` pour
                                                # `guidance_scale`) : lus par `batch_parsers.line_settings`,
                                                # donc par l'app ET par le Studio (2026-12-07, décision de
                                                # Fabien : « aligner le Studio sur ce qui existe »). Ils
                                                # vivaient dans trois tables d'app que le Studio ne lisait pas.
    options_source: Optional[str] = None        # clé d'options dynamiques (ex. "backends")
    # ⚠ `options_domain` (porte + annonce aux assistants d'un select de catalogue) RETIRÉ le
    # 2026-10-07 (REMOVAL_LEDGER) : un seul utilisateur (le transcriber), une seule règle pour
    # toutes les apps (décision de Fabien) — un select de catalogue n'annonce rien à l'outil
    # et sa porte ne refuse rien (plus de `choices` préfixes) ; l'assistant découvre les modèles
    # par `list_ai_models`, le `save()` du modèle normalise, le lancement refuse ce que rien ne sert.
    options_query: Optional[dict] = None        # DOMAINE d'une source d'options qui en demande un :
                                                # {"task": "text-to-speech"} → querystring de l'endpoint.
                                                # Requis par `options_source="catalog"` : une clé ne porte
                                                # qu'une URL fixe, elle ne saurait pas DE QUOI parler.
                                                # ⚠ Ce champ MANQUAIT (ajouté 2026-09-01) : le socle F4b du
                                                # 31/08 a livré le LECTEUR (`_optionQuery`, wama-params.js)
                                                # et l'endpoint qui le sert, mais aucun schéma ne pouvait
                                                # l'émettre — `to_dict()` ne l'aurait jamais porté. Une
                                                # jambe livrée aux deux bouts et absente au milieu.
                                                # ⚠⚠ N'y mettre QUE ce qui borne le domaine (task /
                                                # model_type / modality / source). Jamais les entrées
                                                # fournies ni les capacités requises : celles-là GRISENT
                                                # côté client sur la liste complète (INPUT_MODEL_MATCHING
                                                # §2). Restreindre ici ferait une EXCLUSION serveur d'un
                                                # grisage expliqué — l'utilisateur perdrait « ce modèle
                                                # existe mais votre entrée l'écarte ».
    options_mode: Optional[dict] = None         # select `catalog` BORNÉ PAR LE MODE de l'élément
                                                # (2026-09-27) : {"app", "domain", "field"} — `field`
                                                # = le `mode_param` du domaine (`app_modes`). Le
                                                # navigateur ajoute `app/domain/mode=<valeur du champ>`
                                                # à la requête et la relance quand le mode change ; le
                                                # serveur en DÉRIVE ce que le mode impose au modèle
                                                # (`app_modes.mode_model_filter`). À part de
                                                # `options_query` À DESSEIN : les lecteurs serveur
                                                # passent celui-ci tel quel au catalogue. Déclarer par
                                                # `app_modes.options_mode_for(app, domain)`, jamais à la
                                                # main (le nom du champ vit dans `app_modes`).
    options_group: str = ""                     # select `catalog` : GROUPER les options ("task" = un
                                                # groupe par tâche, libellé du catalogue ;
                                                # "category" = un groupe par capacité `category`,
                                                # libellé `CATEGORY_LABELS`, les sans-catégorie
                                                # hors groupe — 2026-09-29). Drapeau d'UI, comme
                                                # `options_auto`.
    options_auto: bool | str = False            # select `catalog` : servir « auto » en 1ʳᵉ option
                                                # (+ PRÉVISION du modèle retenu sous le select).
                                                # "group" (2026-10-01) : un « auto:<tâche> » en tête
                                                # de CHAQUE groupe de tâche (`options_group="task"`).
                                                # "silent" (2026-10-03) : « auto » SANS prévision —
                                                # quand le tirage dépend des entrées de chaque
                                                # élément (avatarizer : la nature de l'avatar), la
                                                # prévision annoncerait un autre modèle que celui
                                                # du lancement. Elle dit vrai ou elle se tait.
                                                # OPT-IN par app : ne le déclarer QUE si le chemin de
                                                # lancement résout « auto » (brique commune
                                                # `common/utils/auto_model.py`) — sinon la valeur
                                                # stockée arriverait brute au dispatch.
    options_abilities: bool = False             # select `catalog` : afficher les capacités
                                                # DÉCLARÉES derrière le nom (« Vision, Outils ») —
                                                # ce que les rôles de l'assistant disaient en
                                                # épinglant des noms de modèles. Dérivé du
                                                # catalogue (`model_selector.abilities_of`).
    options_install_first: bool = False         # select `catalog` : aucune TÂCHE n'attend derrière ce
                                                # réglage (l'assistant) — un modèle absent s'installe
                                                # AVANT de servir : sa question ne propose pas de le
                                                # garder pour le premier lancement
                                                # (`wama-model-install.js`, 2026-12-26).
    options_cloud: bool | str = False           # select `catalog` : proposer AUSSI les modèles
                                                # DISTANTS que les clés d'API de l'utilisateur
                                                # ouvrent (`cloud=1` de l'endpoint). OPT-IN, comme
                                                # `options_auto` : une app dont le backend est
                                                # LOCAL ne doit pas proposer un modèle distant
                                                # qu'elle ne saurait pas exécuter. Une TÂCHE
                                                # (2026-12-05) : le modèle choisi s'exécute sous
                                                # le contrat de CETTE tâche (le second lecteur du
                                                # Reader : un modèle qui voit, lancé en OCR) — seuls
                                                # les distants dont la source a un backend de ce
                                                # contrat sont proposés (`auto_model.cloud_keys_for`) ;
                                                # sans contrat (`captioning`) ou à vrai, ceux que l'appel
                                                # commun sert — jamais un abonnement.
    options_resolution: Optional[dict] = None   # select `catalog` à `options_auto` : affinages du
                                                # TIRAGE « auto » — {"priority": [sous-chaînes de
                                                # clé], "available_inputs": [entrées que l'élément
                                                # FOURNIT], "needs": {capacité: champ de
                                                # l'élément} — 2026-10-14, enhancer `scale` ←
                                                # `upscale_factor`, "voice": champ de voix —
                                                # 2026-10-28, la voix choisie borne le tirage aux
                                                # modèles qui la disent}. Lus par le LANCEMENT
                                                # (`auto_model.resolve_model_choice`) ET par la
                                                # PRÉVISION (le navigateur les transmet à l'endpoint) :
                                                # un seul lieu. Jusqu'au 2026-10-01 le transcriber les
                                                # passait au lancement seul — la prévision annonçait
                                                # Qwen3-ASR quand le lancement tirait Whisper. Hors
                                                # d'`options_query` À DESSEIN : ils affinent le
                                                # TIRAGE, jamais la liste (lister n'est pas choisir).
    options_ports: bool = False                 # select `catalog` : les modèles qu'il PROPOSE sont
                                                # ceux de l'app — leurs entrées ouvrent les PORTS de
                                                # la card (`app_registry.app_input_ports`), en plus
                                                # de ceux de sa source (2026-10-01). Sans lui, un
                                                # modèle venu d'une autre source (YuE2 au composer)
                                                # entre au select mais pas à la card. OPT-IN : le
                                                # select de voix de l'avatarizer propose des modèles
                                                # d'une ÉTAPE, pas ceux de l'app.
    show_if: Any = None                        # visibilité conditionnelle. string = nom d'un champ
                                                # (visible si « truthy » : toggle coché / valeur non vide).
                                                # dict = condition par VALEUR : {"field": "media_type",
                                                # "in": ["video","image"]} ou {"field": "use_sam3",
                                                # "equals": True} ou {"field": "engine", "not_equals":
                                                # "auto"} (2026-10-13) ou {"any": [cond, cond…]}, vraie
                                                # si L'UNE des conditions l'est (2026-10-28 : la qualité
                                                # de sortie, sous un format choisi OU la résolution
                                                # d'origine gardée). Réévalué au change de n'importe quel champ.
    applies_if: Optional[dict] = None           # le réglage n'est SERVI que pour certains éléments
                                                # (2026-12-04, Fabien : « on ne le cache pas, on le
                                                # désactive simplement ») : une condition de la grammaire
                                                # `show_if`, jugée sur l'ÉLÉMENT (sa nature, qu'aucun
                                                # champ ne porte), et sa "reason". Ailleurs, la ⚙ et le
                                                # volet le GRISENT, raison dite ; ni pastille ni ligne de
                                                # détail. La valeur reste celle de l'utilisateur
                                                # (`unserved_settings`).
    advanced: bool = False                      # repliable sous « Avancé »
    help_source: Optional[str] = None           # select de MODÈLE : source catalogue (model_manager)
                                                 # → WamaParams affiche desc courte/longue + VRAM sous le select
    help_fallback: Optional[dict] = None         # {valeur_option: texte} pour backends HORS catalogue
                                                 # (ex. moteurs ASR/OCR maison) — repli si help_source absent/vide
    chip: bool = False                          # CARD_DESIGN §10.3 : le champ produit un CHIP méta sur la
                                                # card (état concis) — valeur courte (label d'option si
                                                # select), icône du schéma. Rendu : common/utils/card_chips.py.
    chip_label: str = ""                        # Libellé COURT du chip, quand le label du réglage est trop
                                                # long pour une card ("Diarisation" pour « Identifier les
                                                # locuteurs »). Vide = on reprend `label`. Le label complet
                                                # reste dans le title, donc rien n'est perdu.
    section: str = "settings"                   # CARD_DESIGN §11 : SECTION de la card v3 où le chip atterrit
                                                # ("settings" par défaut, "output" pour un champ qui décrit ce
                                                # qui va SORTIR — ex. format de sortie). Déclaré à la source :
                                                # ni la vue ni le template ne trient les chips.
    group: str = ""                             # Groupement UI des SURFACES de saisie (modale/volet) : clé
                                                # d'un ParamGroup déclaré par l'app. DISTINCT de `section`
                                                # (chips de card). Vide + advanced=True → groupe implicite
                                                # « Avancé » replié (WamaParams.render), sur TOUTE surface
                                                # depuis le 2026-10-22 (groupes déclarés ou non).
    pills: list = field(default_factory=list)   # Toggle rendu en sélecteur segmenté (2 pills radio) :
                                                # [libellé_off, libellé_on] — ex. ["YOLO", "SAM3"]. La valeur
                                                # lue/envoyée reste 'true'/'false' (contrat serveur inchangé).
    cap_from: Any = None                        # Curseur BORNÉ PAR LA CAPACITÉ DU MODÈLE choisi (2026-09-23,
                                                # un dict, ou une LISTE de dicts quand le réglage lit
                                                # plusieurs capacités — la température : la lit-il, sa
                                                # valeur recommandée, son maximum ; 2026-10-21,
                                                # `cap_bindings`),
                                                # Fabien : « les paramètres tirent leurs infos des capacités
                                                # des modèles dans le registre »). {"field": "<param modèle>",
                                                # "capability": "<clé de capabilities>", "extension":
                                                # "<clé qui autorise l'au-delà>", "unit": "s"}. Rendu :
                                                # zone NATIVE (bleue) jusqu'à la capacité ; au-delà, zone
                                                # EXTRAPOLÉE (rouge) si le modèle déclare l'extension, sinon
                                                # le curseur est BORNÉ à la capacité. Modèle « auto » ou sans
                                                # capacité → curseur du schéma, inchangé. Serveur : la tâche
                                                # lit les MÊMES capacités (ex. `video_caps_from_declaration`).
                                                # "mode": "reads" (2026-10-13) — le réglage est GRISÉ,
                                                # raison dite, quand le modèle ne le LIT pas : capacité
                                                # liste (`params`, appartenance du nom) ou booléenne
                                                # (`supports_*`) ; inconnue ou « auto » → intact.
                                                # "mode": "voices" (2026-10-28, `voices_of`) — un select
                                                # de voix ne garde que celles du modèle choisi.
                                                # "mode": "sizes" (2026-11-29) — le CHOIX DE TAILLE
                                                # d'un couple largeur × hauteur, déclaré sur la
                                                # largeur avec `"pair": "<la hauteur>"` : un select
                                                # des tailles que le modèle accepte (route
                                                # `common:api_model_sizes`) écrit les deux réglages.
                                                # "mode": "recommended" (2026-12-01) — la valeur que
                                                # le modèle RECOMMANDE (pas, guidage), sur un réglage
                                                # de type `model_range` : VIDE la désigne (2026-12-03),
                                                # l'écran la montre, le lancement la lit sur le modèle
                                                # réellement tiré (`model_owned_values`). La liste :
                                                # `CAP_FROM_MODES`.
    display_format: str = ""                    # FORMAT d'affichage de la valeur (2026-10-04) : "duration"
                                                # (secondes → « 3:30 ») | "size" (octets → « 3,8 Go »).
                                                # Remplace le suffixe nu `unit` partout où la valeur se LIT :
                                                # libellé du curseur, bornes, chip de card. Formateurs
                                                # COMMUNS (`WamaApp.formatDuration`/`formatSize`, Python
                                                # `DISPLAY_FORMATS`) — jamais une copie par app.
    default_from: Optional[dict] = None         # Valeur PROPOSÉE d'après une ENTRÉE de la card (2026-10-04,
                                                # Fabien : la durée du composer reprend celle de la chanson
                                                # à reprendre) : {"port": "<id du port>", "property":
                                                # "duration"}. Au dépôt (ou à la désignation) d'un fichier sur
                                                # ce port, la propriété est lue — chez le client pour un
                                                # fichier téléversé, par `common:api_media_probe` pour un
                                                # fichier désigné — et posée dans le champ, BORNÉE par son
                                                # max (y compris celui de `cap_from`). Une valeur que
                                                # l'utilisateur change ensuite reste la sienne.
    options_from: Optional[dict] = None         # Les CHOIX d'un élément lus sur la SORTIE d'un de ses
                                                # process (2026-11-19, Fabien : « ne relancer que
                                                # l'étape de floutage en sélectionnant ce que l'on veut
                                                # flouter parmi les objets dont on a le résultat
                                                # intermédiaire ») : {"port": "<port de sortie du
                                                # FunctionSpec>", "property": "labels"}. Le sibling de
                                                # `default_from` (qui lit une ENTRÉE) : le schéma servi
                                                # pour UN élément reçoit ses `choices`
                                                # (`process_pipeline.item_schema_choices`) ; sans
                                                # sortie encore, aucun choix — `empty_label` le dit.
    variants_from: Optional[dict] = None        # La DÉCLARATION du réglage dépend d'une propriété de
                                                # la SORTIE de l'élément (2026-12-01, décision (a) de
                                                # Fabien : l'unité de la profondeur floutée suit ce que
                                                # sait faire le modèle) : {"port", "property"}, comme
                                                # `options_from`. Le schéma servi pour UN élément reçoit
                                                # la variante de la valeur lue (`item_schema_choices`),
                                                # résolue AVANT ses choix ; sans sortie, la déclaration
                                                # de base.
    variants: Optional[dict] = None             # {valeur de la propriété: {attribut: valeur}} — ce qui
                                                # change d'une variante à l'autre (unité, bornes,
                                                # échelle, libellés, `options_from`). Un `interval` à
                                                # variantes porte son UNITÉ dans sa valeur
                                                # (`{"unit": …}`), assainie aux bornes de la variante.
    stores_unchecked: bool = False              # `multiselect` : la valeur liste les options
                                                # DÉCOCHÉES — une exclusion. Une option qui apparaît
                                                # plus tard (un objet qu'une nouvelle détection trouve)
                                                # part COCHÉE : ce qu'on n'a pas vu n'est jamais écarté.
    empty_label: str = ""                       # `multiselect` sans aucun choix : ce que le champ dit
                                                # à la place d'une liste vide muette. Et, d'une
                                                # `model_range` laissée vide, ce que ce vide veut dire
                                                # quand ce n'est pas « Du modèle » (2026-12-26 : la
                                                # taille d'un personnage, « Au hasard »).
    invertible: bool = False                    # La sélection de ce réglage s'INVERSE d'un geste
                                                # (2026-11-28, décision de Fabien : « l'inversion par
                                                # catégorie de réglage ») : un `multiselect` échange ses
                                                # cases cochées et décochées (aucun état de plus : la
                                                # valeur dit le résultat) ; un `interval` garde tout
                                                # ce qui est HORS de sa plage (`"outside": true`).
    numeric_values: bool = False                # `mapping` : des NOMBRES bornés par `min`/`max`/`step`
                                                # (2026-11-25 : un seuil par classe du floutage de
                                                # l'anonymizer), un curseur par clé ; ses clés lues sur
                                                # la sortie comme les choix (`options_from`), une clé
                                                # sans valeur propre montrant celle de `default_field`.
    default_field: str = ""                     # `mapping` à nombres : le réglage dont la valeur vaut
                                                # pour une clé qui n'a pas la sienne.
    key_defaults: Optional[dict] = None         # `mapping` à nombres (2026-11-26) : la valeur MESURÉE
                                                # d'une clé sans valeur propre, avant `default_field`
                                                # (les seuils de floutage mesurés d'une classe,
                                                # `detections.MEASURED_CLASS_THRESHOLDS`) ; ↺ y revient.
    write_from: Optional[dict] = None           # Un champ texte que le LLM sait ÉCRIRE à la demande
                                                # (2026-11-08, Fabien : « demander à générer les paroles dans
                                                # le champ depuis la modale ») : `{"app", "target": "<champ de
                                                # PROMPT_TARGETS qui le déclare>", "source": "<réglage de la
                                                # description>", "duration": "<réglage de la durée>",
                                                # "model": "<réglage du modèle>", "llm": "<select du
                                                # modèle de LANGAGE qui écrit — 2026-12-15>", "label"}`.
                                                # `WamaParams` pose le bouton sous le champ, qui appelle
                                                # `common:write_lyrics` — la MÊME fonction
                                                # (`write_lyrics_for`) que l'étape du pipeline qui les écrit
                                                # au lancement quand le champ est resté vide.
    keywords: Optional[dict] = None             # Un champ-prompt sous lequel se pose la PALETTE de
                                                # mots-clés (`WamaPromptChips`, 2026-11-24) :
                                                # `{"domain": "<domaine des mots-clés>", "only": bool}`
                                                # — `only` : ceux de ce domaine SEULS (sans le tronc
                                                # des générateurs d'images). Un mot présent dans le
                                                # texte s'allume : un défaut qui les porte est une
                                                # palette PRÉ-COCHÉE. Lu de la déclaration du champ
                                                # (`app_metadata.keywords_palette`).
    stales: Optional[Tuple[str, ...]] = None    # Process du pipeline de l'app que ce réglage PÉRIME quand il
                                                # change (2026-10-05, forme demandée par la session pipeline) :
                                                # `('plan', 'render')`. `ProcessSpec.watched` en est DÉRIVÉ
                                                # (`AppPipeline.watched_of`) — le réglage le dit une fois, au
                                                # lieu d'être recopié dans la liste de chaque process.
                                                # `()` = DÉCLARÉ sans péremption (réglage d'AFFICHAGE : les
                                                # `show_*` de l'anonymizer). `None` = non déclaré : la garde
                                                # `tests_process_watched` le refuse, sauf interrupteur d'un
                                                # process (`toggle`) ou réglage de sortie (`output_spec`).
    several: bool = False                       # Réglage à valeur unique qui peut en tenir PLUSIEURS
                                                # (2026-12-21, `WAMA_QUALITE §10.12.1`) : DÉDUIT, jamais
                                                # déclaré — un réglage d'un type à valeur unique
                                                # (`SEVERAL_TYPES` : choix, interrupteur, nombre) gardé
                                                # dans une colonne JSON (`derive_from_model`). Plusieurs
                                                # valeurs y sont encapsulées en liste, chacune dans le
                                                # type du réglage (`[true, false]` : avec ET sans) ; au
                                                # lancement, chaque combinaison devient une VARIATION de
                                                # la card. Ailleurs, une liste est refusée. Le modèle
                                                # seul le 2026-12-21 ; tout réglage dont la colonne est
                                                # convertie depuis le 2026-12-26 (décision de Fabien :
                                                # « la voie 1 », comme pour les modèles).
    auto_combines: bool = False                 # « Auto (plusieurs modèles) » COMBINE ses modèles DANS
                                                # la card au lieu d'une variation par modèle : l'app les
                                                # tire et unit leurs résultats en une tâche — sa
                                                # spécificité, option du fonctionnement commun (décision
                                                # de Fabien du 2026-12-09 : « L'"auto" de l'Anonymizer
                                                # garde sa combinaison actuelle […] à ranger en option du
                                                # fonctionnement commun », puis du 2026-12-23 : défaut
                                                # « Auto (un modèle) »). `["auto"]` seul ne fait donc pas
                                                # de lot ; mêlé à des modèles cochés, il est UNE variation
                                                # de plus, qui combine (`derived_cards.variation_parts`).
    effect_source: Optional[str] = None         # Curseur (`intent`) qui ÉCRIT des réglages de l'élément
                                                # (2026-11-25, décision de Fabien : « l'utilisateur est
                                                # toujours informé des réglages posés automatiquement ») :
                                                # la clé de la source qui dit ce qu'une position pose,
                                                # inscrite par l'app qui la possède (registre serveur
                                                # `common/utils/effect_sources`, 2026-11-26). Le curseur
                                                # le DIT sous lui et l'ÉCRIT dans les champs, que
                                                # l'« Avancé » surcharge ; la naissance commune et la
                                                # mémoire du volet lisent la même déclinaison.

    def to_dict(self) -> dict:
        return asdict(self)


def _format_size(value) -> str:
    """Octets → « 3,8 Go » — jumeau Python de `WamaApp.formatSize` (base 1024, unités FR)."""
    units, v, i = ('o', 'Ko', 'Mo', 'Go', 'To'), abs(float(value)), 0
    while v >= 1024 and i < len(units) - 1:
        v, i = v / 1024, i + 1
    text = f"{v:.0f}" if (v >= 100 or i == 0) else f"{v:.1f}".replace('.', ',')
    if text.endswith(',0'):
        text = text[:-2]
    return f"{'-' if float(value) < 0 else ''}{text} {units[i]}"


def format_display(value, display_format: str) -> Optional[str]:
    """La valeur dans le FORMAT déclaré (`Param.display_format`), None si le format est inconnu
    ou la valeur illisible — l'appelant garde alors son affichage d'avant."""
    try:
        if display_format == 'duration':
            from wama.common.utils.durations import format_duration
            return format_duration(float(value)) or None
        if display_format == 'size':
            return _format_size(value)
    except (TypeError, ValueError):
        return None
    return None


#: Les types de réglage À VALEUR UNIQUE qui peuvent en tenir PLUSIEURS quand leur colonne garde une
#: liste (`Param.several`, `WAMA_QUALITE §10.12.1`) : un choix, un interrupteur (« avec ET sans »), un
#: nombre. Les réglages de tirage (température, graine…) et le curseur d'intention n'y sont pas : leur
#: vide est une valeur (`EMPTY_IS_NONE_TYPES`), à décider le jour où l'un d'eux doit varier.
SEVERAL_TYPES = ('select', 'radio', 'toggle', 'number', 'range')


# ── Dérivation depuis un modèle Django ───────────────────────────────────────
def _django_field_to_param(f) -> Param:
    """Mappe un champ de modèle Django vers un Param (structure uniquement)."""
    internal = f.get_internal_type()
    choices = list(f.choices) if getattr(f, 'choices', None) else None

    if choices:
        ptype = "select"
    elif internal == "BooleanField":
        ptype = "toggle"
    elif internal in ("IntegerField", "FloatField", "PositiveIntegerField", "DecimalField"):
        ptype = "number"
    elif internal == "TextField":
        ptype = "textarea"
    elif internal == "DateField":
        ptype = "date"
    else:
        ptype = "text"

    # default : NOT_PROVIDED → None
    default = f.default
    try:
        from django.db.models.fields import NOT_PROVIDED
        if default is NOT_PROVIDED:
            default = None
    except Exception:
        pass
    if callable(default):
        default = None

    label = str(getattr(f, 'verbose_name', '') or f.name).strip()
    return Param(
        name=f.name,
        type=ptype,
        label=label[:1].upper() + label[1:] if label else f.name,
        help=str(getattr(f, 'help_text', '') or ''),
        default=default,
        choices=choices,
    )


def derive_from_model(model_class, include: List[str], overrides: dict = None) -> List[Param]:
    """
    Construit la liste de `Param` d'une app à partir des champs d'un modèle Django.

    Args:
        model_class : le modèle (ex. Transcript).
        include     : noms de champs à exposer, DANS L'ORDRE d'affichage.
        overrides   : { champ : {attr: valeur, …} } — surcouche UI (type, label, help,
                      contexts, options_source, show_if, advanced, min/max/step…).

    Returns:
        [Param] prêtes pour le rendu (cf. to_dict()).

    Lève `ValueError` pour une surcharge dont le champ n'est pas exposé (2026-10-22) : elle ne
    rendait rien, en silence — « Transcrire l'audio préparé » avait sa surcharge et son process,
    mais ni modale ni route ne le montraient ni ne l'écrivaient, faute d'être dans `include`.
    """
    overrides = overrides or {}
    orphans = sorted(set(overrides) - set(include))
    if orphans:
        raise ValueError(f"{model_class.__name__} : surcharge sans champ exposé "
                         f"({', '.join(orphans)}) — l'ajouter à `include`, ou la retirer")
    meta = model_class._meta
    params: List[Param] = []
    for name in include:
        ov = dict(overrides.get(name, {}))
        try:
            p = _django_field_to_param(meta.get_field(name))
        except Exception:
            # Champ hors modèle (paramètre transitoire UI) : tout vient de l'override.
            p = Param(name=name, type=ov.pop('type', 'text'))
        for k, v in ov.items():
            setattr(p, k, v)
        # Un select tiré du CATALOGUE n'affiche pas le `help_text` de son champ (2026-12-15) : c'est
        # une note de DONNÉE (« Clé de catalogue du modèle…, ou « auto » »), pas un texte pour
        # l'utilisateur — le descriptif du modèle choisi s'affiche sous le select (`help_source`,
        # `help_fallback`). Vu à l'écran le 2026-09-30 (transcriber), réglé alors réglage par réglage
        # (`help=""`, cinq fois) ; le 2026-12-15 il s'affichait encore sous huit selects de six apps,
        # dont un neuf (le redressement des pages du reader). Une aide DÉCLARÉE reste.
        if p.options_source == 'catalog' and 'help' not in ov:
            p.help = ''
        # PLUSIEURS valeurs (2026-12-21) : un réglage à valeur unique dont la colonne garde une liste.
        # Un type dont la valeur est déjà une liste ou un objet (`multiselect`, `mapping`,
        # `interval`) a sa colonne JSON pour LUI : il n'en tient jamais plusieurs.
        try:
            from django.db.models import JSONField
            p.several = p.type in SEVERAL_TYPES and isinstance(meta.get_field(name), JSONField)
        except Exception:
            p.several = False
        params.append(p)
    return params


@dataclass
class ParamGroup:
    """Groupe d'affichage d'une surface de saisie (modale ⚙ / volet) — l'app le déclare,
    WamaParams.render l'affiche (titre + éventuel show_if de groupe, même grammaire que
    Param.show_if). Le groupe « avancé » implicite (Param.advanced sans group) n'a PAS à
    être déclaré ici."""
    key: str                                    # référencé par Param.group
    title: str
    icon: str = ""                              # classe Font Awesome (ex. "fa-eye-slash")
    show_if: object = None                      # visibilité du groupe ENTIER
    collapsed: bool = False                     # rendu replié (details fermé)
    columns: int = 1                            # 2 = corps en 2 colonnes (sliders côte à côte)

    def to_dict(self) -> dict:
        return asdict(self)


def groups_to_dicts(groups: List[ParamGroup]) -> List[dict]:
    """Sérialise les groupes pour le front (JSON) / un template."""
    return [g.to_dict() for g in groups]


def schema_to_dicts(params: List[Param]) -> List[dict]:
    """Sérialise un schéma pour le front (JSON) / un template."""
    return [p.to_dict() for p in params]


def cap_bindings(p) -> List[dict]:
    """Les liaisons `cap_from` d'un réglage, toujours en LISTE (un dict seul, la forme d'avant
    le 2026-10-21, en est une à un élément). Jumeau serveur de `wama-params.js::_capBindings`."""
    cf = _pget(p, 'cap_from')
    if not cf:
        return []
    return [b for b in (cf if isinstance(cf, (list, tuple)) else [cf]) if b]


#: Les modes `cap_from` — LA liste (revérification du 2026-12-01 : le test des liaisons déclarées la
#: recopiait) ; `wama-params.js` les lit par leur nom (`_applyCap`, `_bindOneCap`).
CAP_FROM_MODES = ('range', 'fixed', 'note', 'reads', 'min', 'voices', 'sizes', 'recommended')

#: Les modes `cap_from` qui ÉCRIVENT une valeur du modèle choisi (le reste borne, grise ou dit).
#: `recommended` n'en est plus depuis le 2026-12-03 : le vide désigne la valeur du modèle.
MODEL_PRESET_MODES = ('sizes',)


def unread_settings(schema, caps) -> set:
    """Les réglages que le modèle de capacités `caps` ne LIT pas — ceux que l'écran grise (`cap_from`, mode
    `reads` : le nom absent de la liste, ou une capacité booléenne fausse ; une capacité que le modèle ne
    déclare pas ne dit rien). 2026-12-28 : un process qui joue tour à tour des modèles de tâches différentes
    n'envoie, et ne dit employés, que les réglages que le sien lit."""
    unread = set()
    for p in schema or ():
        for binding in cap_bindings(p):
            read = (caps or {}).get(binding.get('capability'))
            if binding.get('mode') != 'reads' or read is None:
                continue
            wanted = binding.get('param') or _pget(p, 'name')
            if (wanted not in read) if isinstance(read, (list, tuple)) else not read:
                unread.add(_pget(p, 'name'))
    return unread


def model_presets(schema, values) -> dict:
    """Ce que le modèle CHOISI (dans `values`) pose dans les réglages du schéma liés à lui —
    jumeau serveur des liaisons `cap_from` qui écrivent une valeur à l'écran (2026-12-01) :
    `sizes` → la taille que l'écran MONTRE sous ce modèle (`model_capabilities.size_choice`, jumeau
    de `sizeChoice`, depuis les défauts du couple : rien à poser si le modèle offre cette taille ou
    si elle tient dans ses bornes, sa native sinon), dans le réglage et son couple (`pair`). Les pas
    et le guidage RECOMMANDÉS n'y sont plus (2026-12-03) : laissés vides, ils se lisent au lancement
    (`model_owned_values`) — un élément sous « auto » y gagne ceux du modèle tiré. Les capacités sont celles du CATALOGUE (`catalog_capabilities`), la clé
    résolue dans l'espace que la liaison lit (`source`, sinon le `help_source` du champ modèle —
    la règle de `wama-params.js::_bindOneCap`). Modèle « auto », inconnu, capacité non déclarée :
    rien (le schéma décide). C'est la couche PRÉRÉGLAGE de la naissance d'un élément
    (`user_settings.new_element_settings`) : l'imager la tirait de sa propre déclaration, par
    identifiant nu (`get_model_defaults`, retirée — R261), et ne la trouvait jamais pour une clé."""
    from wama.common.utils.model_capabilities import catalog_capabilities, size_choice
    from wama.common.utils.model_keys import resolve_catalog_key
    by_name = {_pget(p, 'name'): p for p in schema}
    caps_of, out = {}, {}
    for p in schema:
        for cf in cap_bindings(p):
            mode, field = cf.get('mode'), cf.get('field')
            model_p = by_name.get(field)
            if mode not in MODEL_PRESET_MODES or model_p is None or not values.get(field):
                continue
            source = cf.get('source') or _pget(model_p, 'help_source') or ''
            if (field, source) not in caps_of:
                caps_of[(field, source)] = catalog_capabilities(
                    resolve_catalog_key(str(values[field]), source))
            caps = caps_of[(field, source)]
            if not caps:
                continue
            if cf.get('pair') in by_name:
                name, pair = _pget(p, 'name'), cf['pair']
                # Depuis les DÉFAUTS du couple : ce que la naissance poserait sans préférence, et ce
                # que l'écran montre sur un volet neuf — une taille gardée ou postée prime de toute
                # façon, et la sauvegarde (`save_panel_settings`) reconnaît ainsi celle du modèle.
                current = (_pget(p, 'default'), _pget(by_name[pair], 'default'))
                shown = size_choice(caps, *current)
                if shown and shown != f'{current[0]}x{current[1]}':
                    width, _, height = shown.partition('x')
                    out[name], out[pair] = int(width), int(height)
    return out


#: Une plage dont VIDE veut dire « celle du modèle » (2026-12-03, décision de Fabien : « Vide = celui
#: du modèle », comme la température) — les pas et le guidage de l'imager. Colonne nullable, défaut
#: `None`, liaison `cap_from` de mode `recommended` (la capacité qui porte la valeur du modèle).
MODEL_RANGE = 'model_range'


def own_value(p, caps):
    """La valeur que le modèle de fiche `caps` applique quand le réglage `p` est laissé VIDE (2026-12-04) :
    la capacité de sa liaison `recommended` pour une `model_range`, celle de l'éditeur pour la température
    et le top_p. None : le catalogue ne la dit pas, ou il n'y en a pas (une graine se tire)."""
    if _pget(p, 'type') == MODEL_RANGE:
        names = [cf['capability'] for cf in cap_bindings(p) if cf.get('mode') == 'recommended']
    else:
        names = {TEMPERATURE: ['recommended_temperature'], TOP_P: ['recommended_top_p']}.get(
            _pget(p, 'type'), [])
    return next((caps[name] for name in names if _posee((caps or {}).get(name))), None)


def model_owned_values(schema, source, model_key) -> dict:
    """`{réglage: valeur}` des réglages `model_range` de `schema` pour UN lancement sous le modèle
    `model_key` (une clé de catalogue RÉSOLUE, jamais « auto ») : la valeur de l'élément `source`
    (objet ou dict) si elle est réglée, sinon celle que ce modèle recommande au catalogue (la
    capacité de sa liaison `recommended`). Ni l'une ni l'autre : la clé est ABSENTE — le moteur
    applique la sienne, on n'en invente pas."""
    from wama.common.utils.model_capabilities import catalog_capabilities
    out, caps = {}, None
    for p in schema or ():
        if _pget(p, 'type') != MODEL_RANGE:
            continue
        name = _pget(p, 'name')
        value = source.get(name) if isinstance(source, dict) else getattr(source, name, None)
        if not _posee(value):
            if caps is None:
                caps = catalog_capabilities(model_key)
            value = own_value(p, caps)
        if _posee(value):
            out[name] = value
    return out


# ── La TEMPÉRATURE d'échantillonnage — un réglage COMMUN à tout modèle qui tire (2026-10-21) ──
# Demande de Fabien : « le modèle doit porter l'information et le réglage doit apparaître si le
# modèle le permet ». Le modèle la porte au catalogue (`model_capabilities` : `params` contient
# `temperature`, `recommended_temperature`, `max_temperature`) ; ce réglage se pose À CÔTÉ de
# n'importe quel choix de modèle (`model_field`) et en lit les trois par `cap_from` : grisé, raison
# dite, sous un modèle qui ne tire pas ; la valeur de l'éditeur à côté du curseur ; borné au maximum
# du moteur. Vide = « celle du modèle » : rien n'est envoyé, le moteur applique la sienne. Il n'entre
# PAS dans le curseur rapide/qualité (Fabien, même jour) : celui-là choisit le modèle, celle-ci règle
# sa façon de tirer.

TEMPERATURE_MAX = 2.0


def temperature_param(model_field: str, **overrides) -> dict:
    """Surcouche STANDARD du réglage de température, liée au choix de modèle `model_field` du
    même schéma — l'app déclare la colonne (`FloatField(null=True, blank=True)`) et passe
    `temperature_param('<champ modèle>', dom_id=…, stales=…)` en override."""
    base = dict(
        type='temperature', label='Température', icon='fa-temperature-half',
        default=None, min=0, max=TEMPERATURE_MAX, step=0.05,
        # Un réglage AVANCÉ (Fabien, 2026-10-22 : « c'est là si l'utilisateur veut aller plus loin,
        # mais s'il n'y touche pas, ça ne change rien ») : rangé dans le groupe « Avancé » replié.
        advanced=True,
        # La REPRODUCTIBILITÉ dépend de la valeur (Fabien, 2026-10-21) : à 0, le choix le plus
        # probable ; au-dessus, un tirage — « celle du modèle » est souvent au-dessus. La ligne
        # sous le curseur le dit pour la valeur du moment (`wama-params.js::_temperatureHint`).
        help="Le hasard du modèle. À 0, même entrée, même résultat ; plus haut, le résultat "
             "varie d'un lancement à l'autre. Un modèle distant ne garantit pas toujours le même "
             "résultat, même à 0.",
        # La valeur de l'éditeur (`recommended_temperature`) n'a plus de ligne de note : le curseur
        # l'affiche à côté de « Celle du modèle » (compacté le 2026-10-22), lue sur la fiche que
        # chaque liaison laisse au champ (`wamaModelCaps`).
        cap_from=[
            {'field': model_field, 'capability': 'params', 'mode': 'reads', 'param': TEMPERATURE,
             'reason': "Ce modèle ne reçoit pas de réglage de température."},
            {'field': model_field, 'capability': 'max_temperature'},
            {'field': model_field, 'capability': 'min_temperature', 'mode': 'min'},
        ],
    )
    base.update(overrides)
    return base


# ── La GRAINE et le TOP P — les deux voisins de la température (2026-10-22) ─────────────────────
# Fabien : « certains modèles comme dans l'Imager portent déjà seed ou graine. Vérifie bien ce qui
# existe déjà pour ne pas faire de doublon. On aligne tout parfaitement. » La graine vivait dans le
# seul imager (`seed`, type `number`, « vide = aléatoire » tenu par une exception de sa vue) ; le top_p
# nulle part, écrit en dur dans deux moteurs (Audio8, Higgs : 0,95). Mêmes règles que la température :
# le modèle dit s'il les lit (`params` ∋ `seed` / `top_p`), le réglage se grise sinon ; vide = un
# choix (`EMPTY_IS_NONE_TYPES`) ; réglages AVANCÉS. `nullable` n'est pas un champ de `Param` : un
# champ de plus réécrirait le schéma sérialisé de toutes les apps — ce sont deux TYPES.

#: Une graine tient dans une colonne `IntegerField` (PostgreSQL : entier signé de 32 bits).
SEED_MAX = 2 ** 31 - 1


def seed_for_launch(seed) -> int:
    """La graine de CE lancement : celle de la card, sinon un tirage neuf — dans les bornes de la
    colonne, pour que la graine tirée puisse être redonnée telle quelle (2026-12-04 : les moteurs
    d'image tiraient la leur sur 32 bits, une sur deux ne tenait pas dans le réglage)."""
    import secrets
    return secrets.randbelow(SEED_MAX + 1) if seed is None else int(seed)


def seed_param(model_field: str, **overrides) -> dict:
    """Surcouche STANDARD de la graine, liée au choix de modèle `model_field` : colonne
    `IntegerField(null=True, blank=True)`. Vide = un tirage neuf à chaque lancement."""
    base = dict(
        type='seed', label='Graine', icon='fa-dice', default=None, min=0, max=SEED_MAX, step=1,
        advanced=True,
        help="Vide : un tirage neuf à chaque lancement. Une graine fixée, avec les mêmes réglages "
             "et le même modèle, redonne le même résultat sur cette machine.",
        cap_from=[{'field': model_field, 'capability': 'params', 'mode': 'reads', 'param': SEED,
                   'reason': "Ce modèle ne reçoit pas de graine."}],
    )
    base.update(overrides)
    return base


def top_p_param(model_field: str, **overrides) -> dict:
    """Surcouche STANDARD du top_p, liée au choix de modèle `model_field` : colonne
    `FloatField(null=True, blank=True)`. Vide = celui du modèle, rien n'est envoyé."""
    base = dict(
        type='top_p', label='Top P', icon='fa-filter', default=None, min=0, max=1, step=0.05,
        advanced=True,
        help="Le modèle ne tire que parmi ses choix les plus probables, jusqu'à cette part du "
             "total : plus bas, un résultat plus sûr et moins varié ; 1, tous les choix.",
        cap_from=[{'field': model_field, 'capability': 'params', 'mode': 'reads', 'param': TOP_P,
                   'reason': "Ce modèle ne reçoit pas de top_p."}],
    )
    base.update(overrides)
    return base


def voices_of(model_field: str) -> dict:
    """La liaison `cap_from` d'un select de VOIX (`options_source='voices'`) au choix de modèle
    `model_field` (2026-10-28) : il ne garde que les voix que ce modèle peut dire — pas de voix
    clonée sous un moteur qui ne clone pas, la voix propre d'un moteur sous ceux qui la nomment
    (Phonon, Kokoro, Bark) — par la règle commune `WamaModelCaps.cloneVoiceFilter`. Sous « auto »,
    toutes restent : le tirage reçoit la voix choisie (`options_resolution.voice`). Toutes les
    surfaces où les deux champs sont rendus : volet, modale d'élément, modale de lot."""
    return {'field': model_field, 'capability': 'voices', 'mode': 'voices'}


#: Les réglages de TIRAGE d'un modèle — leur nom au schéma, sans préfixe, dans `options` et dans
#: les `params` de la fiche (les noms de `model_capabilities`), et le nom de leur TYPE de réglage.
SAMPLING_SETTINGS = (TEMPERATURE, SEED, TOP_P)


def sampling_of(source, prefix: str = '') -> dict:
    """Les réglages de tirage d'un élément (ses colonnes `<prefix>temperature`, `<prefix>seed`,
    `<prefix>top_p`) ou d'un dict d'options, par leur nom NU — TOUJOURS les trois clés : `None` y
    veut dire « celui du modèle » (graine : un tirage neuf), jamais « non dit ». Ce que les apps
    passent aux moteurs (`options`) et aux appels de langage (`**sampling_of(item, 'llm_')`), au
    lieu de relire chaque colonne."""
    def read(name):
        key = prefix + name
        return source.get(key) if isinstance(source, dict) else getattr(source, key, None)
    return {name: read(name) for name in SAMPLING_SETTINGS}


def sampling_options(source, prefix: str = '') -> dict:
    """`sampling_of` réduit à ce qui est RÉGLÉ — le `options` d'un moteur (le contrat uniforme de
    `BaseModelBackend.sampling_*`), où une clé absente laisse jouer celle du moteur."""
    return given_values(sampling_of(source, prefix))


def _pget(p, key, default=None):
    """Accès uniforme à un champ de schéma, que `p` soit un Param ou un dict (schema_to_dicts)."""
    return p.get(key, default) if isinstance(p, dict) else getattr(p, key, default)


def _show_if_met(cond, values) -> bool:
    """Le `show_if` d'un param est-il satisfait par `values` ? MÊME vocabulaire que le moteur
    JS (wama-params.js::met) : {field, equals:…} | {field, not_equals:…} | {field, in:[…]} |
    champ seul → truthy | {any: [conditions]} → l'une d'elles (2026-10-28) | {all: [conditions]}
    → toutes | {not: condition} → son contraire (2026-11-06 : ce qu'un process exige d'un modèle
    — « suit une partition SANS prendre l'audio » —, `ProcessSpec.needs`).

    Une valeur en LISTE veut dire « l'une de » (2026-10-18) : un porteur dont la valeur n'est pas
    encore connue — la nature de ce que recevra un nœud du Studio, image OU vidéo — satisfait la
    condition de chacune (`studio/services/graph_flow`, « inconnu n'est pas vide »)."""
    if not cond:
        return True
    if isinstance(cond, str):
        cond = {'field': cond}
    if cond.get('any'):
        return any(_show_if_met(one, values) for one in cond['any'])
    if cond.get('all'):
        return all(_show_if_met(one, values) for one in cond['all'])
    if 'not' in cond:
        return not _show_if_met(cond['not'], values)
    cur = values.get(cond.get('field'))
    if isinstance(cur, (list, tuple, set)):
        return any(_show_if_met(cond, {cond.get('field'): one}) for one in cur)
    if cond.get('in'):
        return str(cur) in [str(x) for x in cond['in']]
    if 'equals' in cond:
        return str(cur) == str(cond['equals'])
    if 'not_equals' in cond:
        return str(cur) != str(cond['not_equals'])
    return bool(cur) and cur not in ('false', '0')


def condition_met(cond, values) -> bool:
    """Une condition de la grammaire `show_if` est-elle satisfaite par `values` ? — la lecture
    PUBLIQUE de `_show_if_met`, pour qui juge autre chose que des réglages : les CAPACITÉS d'un
    modèle qu'un process exige (`ProcessSpec.needs`, 2026-11-05). Une grammaire, deux lecteurs
    (ici et `wama-params.js::conditionMet`), une garde de parité."""
    return _show_if_met(cond, values or {})


def unserved_settings(instance, schema, values=None) -> dict:
    """`{nom: raison}` des réglages que cet ÉLÉMENT ne sert pas (`Param.applies_if`) — la lecture de la
    ⚙ et du volet (`card_gear` → `data-unserved`, qui les grisent), des pastilles et du détail.
    `values` prime sur l'attribut, comme chez `gear_data`. Une nature inconnue ou vide ne juge rien :
    on ne grise jamais sur une absence d'information."""
    out = {}
    for p in schema or ():
        cond = _pget(p, 'applies_if')
        if not cond:
            continue
        read = {name: (values or {}).get(name, getattr(instance, name, None))
                for name in condition_fields(cond)}
        if all(v not in (None, '') for v in read.values()) and not _show_if_met(cond, read):
            out[_pget(p, 'name')] = cond.get('reason') or 'Sans effet sur cet élément.'
    return out


def condition_fields(cond) -> List[str]:
    """Les champs qu'une condition `show_if` LIT — un seul, ou ceux de chaque branche d'un `any`
    ou d'un `all`, ou de la condition qu'un `not` retourne.
    Lu par qui doit connaître la commande d'un réglage (`scoped_names`, la clause `when` des
    prompts) au lieu de supposer un `field` unique."""
    if not cond:
        return []
    if isinstance(cond, str):
        return [cond]
    for combined in ('any', 'all'):
        if cond.get(combined):
            return [name for one in cond[combined] for name in condition_fields(one)]
    if 'not' in cond:
        return condition_fields(cond['not'])
    return [cond['field']] if cond.get('field') else []


def condition_text(cond) -> str:
    """Une condition `show_if` DITE en une ligne — `qualify_objects = true`, `engine ≠ "auto"`,
    `media_type = "image" | "video"`. Même grammaire et même ordre de lecture que `_show_if_met` :
    à l'écran un réglage conditionné est caché, à qui ne voit pas l'écran (un modèle, par les
    arguments d'un outil) il se dit (2026-12-02)."""
    if not cond:
        return ''
    if isinstance(cond, str):
        cond = {'field': cond}
    for combined, word in (('any', ' ou '), ('all', ' et ')):
        if cond.get(combined):
            parts = [condition_text(one) for one in cond[combined]]
            return word.join(f'({p})' if ' ou ' in p or ' et ' in p else p for p in parts if p)
    if 'not' in cond:
        return f"pas ({condition_text(cond['not'])})"

    def said(value):
        return json.dumps(value, ensure_ascii=False, default=str)
    name = cond.get('field') or ''
    if cond.get('in'):
        return f"{name} = {' | '.join(dict.fromkeys(said(v) for v in cond['in']))}"
    if 'equals' in cond:
        return f"{name} = {said(cond['equals'])}"
    if 'not_equals' in cond:
        return f"{name} ≠ {said(cond['not_equals'])}"
    return f"{name} est posé"


def scoped_names(schema, names) -> List[str]:
    """Les réglages de la ⚙ d'UN process : `names` (ce qu'il surveille), plus le champ qui COMMANDE
    la condition d'un réglage retenu (et la commande de cette commande), plus les porteurs cachés —
    dans l'ordre du schéma. JUMEAU SERVEUR de `wama-params.js::scopedSchema` (la ⚙ d'une étape sur
    la card, 2026-10-13), même règle — garde de parité `tests_cap_from_js`. Lu par le nœud d'étape
    du Studio, qui montre la ⚙ de son étape, et par son exécuteur, qui écrit ce que le nœud a décidé
    (2026-10-18 : une seconde règle cachait l'interrupteur de l'étape et ne l'écrivait jamais — une
    étape éteinte sur l'élément ne se lançait pas). Les commandes hors de `names` y sont PORTÉES, pas
    montrées (`carried_names`, 2026-12-20)."""
    wanted = set(names or ())
    grew = True
    while grew:
        grew = False
        for p in schema:
            if _pget(p, 'name') not in wanted:
                continue
            for field in condition_fields(_pget(p, 'show_if')):
                if field not in wanted:
                    wanted.add(field)
                    grew = True
    return [_pget(p, 'name') for p in schema
            if _pget(p, 'type') == 'hidden' or _pget(p, 'name') in wanted]


def carried_names(schema, names) -> List[str]:
    """Ceux des réglages de `scoped_names` que la ⚙ PORTE sans les montrer : un champ qui ne commande
    qu'une condition (le curseur de qualité du composer lit l'interrupteur et le modèle de CHAQUE
    étape) n'est pas un réglage de cette étape. Il y est porteur caché, à la valeur de l'élément, pour
    que la condition se juge comme sur la ⚙ entière — ni montré, ni écrit (2026-12-20, Fabien : « les
    modales de réglage des sous-process ne sont censées porter que les réglages relatifs au
    sous-process sélectionné »). `names` est la portée de l'étape (`AppPipeline.gear_settings`, son
    interrupteur compris). JUMEAU SERVEUR de la marque `carried` de `wama-params.js::scopedSchema`."""
    own = set(names or ())
    hidden = {_pget(p, 'name') for p in schema if _pget(p, 'type') == 'hidden'}
    return [name for name in scoped_names(schema, names) if name not in own and name not in hidden]


def settings_outside_nature(schema, values) -> set:
    """Les réglages postés qui n'appartiennent pas à la NATURE de l'élément (2026-11-19, le converter
    rejoint l'enregistrement commun du volet) : ceux dont la condition ne lit QUE des porteurs cachés
    (`type='hidden'` — `media_type` du converter), connus dans `values`, et n'est pas satisfaite.

    Une ⚙ et un volet rendent toutes les familles et cachent celles qui ne s'appliquent pas
    (`wama-params.js::_bindConditional`), mais leur lecture poste tout ce qui est rendu : le
    `gif_fps` d'une vidéo s'écrivait sur une image. Un réglage caché par un CHOIX visible (le modèle,
    un interrupteur) n'est PAS retiré — il reste celui de l'élément et revient avec ce choix ; seul
    ce qui sort de la nature, qui ne s'appliquera jamais à cet élément, l'est. Un porteur absent ou
    vide ne juge rien (une absence d'information ne retire rien, la règle du navigateur).
    Jumeau, pour un élément NAISSANT : `applicable_defaults`."""
    carriers = {_pget(p, 'name') for p in schema or () if _pget(p, 'type') == 'hidden'}
    outside = set()
    for p in schema or ():
        cond = _pget(p, 'show_if')
        fields = condition_fields(cond) if cond else []
        if not fields or not all(f in carriers and values.get(f) not in (None, '') for f in fields):
            continue
        if not _show_if_met(cond, values):
            outside.add(_pget(p, 'name'))
    return outside


def applicable_defaults(schema, values=None) -> dict:
    """Défauts APPLICABLES d'un schéma pour un élément NAISSANT : params de contexte 'item'
    dont `default` est renseigné et dont le `show_if` est satisfait par `values` (typiquement
    {nature_détectée}).

    Pourquoi le filtre show_if : appliquer TOUS les défauts poserait sur l'élément les champs
    d'une AUTRE famille de média (gif_fps=12 sur une image) — l'app réelle n'envoie que les
    champs VISIBLES de sa zone de composition, ce filtre en est l'équivalent serveur.
    C'est la première couche de la cascade du dépôt (défauts ← user_settings ← POST), celle
    qui donne ses valeurs à un élément frais — section RÉGLAGES de card vide sinon (constat
    Fabien 31/08 sur la jumelle converter_01). `schema` : Param ou dicts (accès _pget).
    """
    values = dict(values or {})
    out = {}
    for p in schema:
        if 'item' not in (_pget(p, 'contexts') or ()):
            continue
        default = _pget(p, 'default')
        if default is None:
            continue
        if not _show_if_met(_pget(p, 'show_if') or None, values):
            continue
        out[_pget(p, 'name')] = default
    return out


# ── Réglages UTILISATEUR du VOLET (brique `user_settings`) — dérivés du schéma ─────────────
# Portés de l'imager le 2026-09-26, quand le transcriber en a eu besoin : le volet EST la
# surface des défauts utilisateur, seuls ses params sont persistés, et la clé de STOCKAGE est
# une fonction du param — le `dom_id` du volet par défaut (la forme de l'imager, unique entre
# ses deux domaines) ; une app dont les clés stockées suivent une autre règle la DÉCLARE
# (`key=`), les clés déjà en base restant ce qu'elles sont (frontière des données).
# ✅ 2026-11-12, la BASCULE : LA règle est `<domaine>.<nom>` d'un réglage `remembered`
# (`domain_key`, posée le 2026-10-21), dérivée pour toute app par `setting_key` — que la brique
# `user_settings` applique seule. Les trois règles d'avant (ce `dom_id`, `panel_name_key`, les
# règles écrites des apps) ne sont plus lues que par `manage.py align_setting_keys`, qui range
# les lignes d'avant la bascule (plan, preuve, `--apply`, `--revert`), et par une surface hors
# `app_modes` (`dom_id`, le défaut ci-dessous).
def panel_dom_id(p):
    """dom_id du param sur la surface VOLET, ou None s'il n'y figure pas.

    Deux formes coexistent : un dict par surface (params d'app, IDs legacy différents selon la
    surface) ou une chaîne unique (params de brique, même id partout — la surface se lit alors
    dans `contexts`). Ignorer la 2ᵉ écartait silencieusement output_format/output_quality."""
    dom = _pget(p, 'dom_id')
    if isinstance(dom, dict):
        return dom.get('panel')
    if dom and 'panel' in (_pget(p, 'contexts') or ()):
        return dom
    return None


def panel_name_key(p):
    """Clé de stockage = le NOM du param, s'il figure au volet (None sinon). L'autre règle que
    `panel_dom_id`, celle des apps dont les réglages portent le nom de leur colonne (transcriber,
    anonymizer, 2026-09-27)."""
    return _pget(p, 'name') if 'panel' in (_pget(p, 'contexts') or ()) else None


def remembered(p) -> bool:
    """Le réglage se retient-il (préférence de l'utilisateur) ? Sa déclaration `remember`, sinon
    sa présence au volet — la surface des défauts de l'utilisateur."""
    declared = _pget(p, 'remember')
    if declared is not None:
        return bool(declared)
    return 'panel' in (_pget(p, 'contexts') or ())


def domain_key(domain: str):
    """LA règle de clé de stockage (2026-10-21, « une seule règle pour tous ») : `<domaine>.<nom>`
    d'un réglage retenu, None sinon. Le domaine est toujours nommé (`app_modes`), donc deux
    domaines d'une app ne se mêlent jamais (l'`audio.quality_intent` de l'enhancer n'est pas son
    `image_video.quality_intent`), et une app qui gagne un domaine ne déplace aucune clé. Le nom
    est celui du param : ce que lisent la cascade de naissance et le curseur au lancement.
    Rend une fonction de param, la forme du `key=` des fonctions du volet."""
    def key(p):
        name = _pget(p, 'name')
        return f'{domain}.{name}' if name and remembered(p) else None
    return key


def setting_key(app: str, params, domain: str = None):
    """La règle de clé des réglages RETENUS de `params` pour `app` — ce que la brique
    `user_settings` applique quand on ne lui en impose aucune (bascule du 2026-11-12 : plus
    aucune app ne déclare la sienne).

    `<domaine>.<nom>` (`domain_key`), le domaine étant : celui qu'on NOMME (`domain`) ; sinon le
    seul de l'app ; sinon, param par param, le seul domaine dont le schéma porte ce nom — et quand
    deux domaines portent le même nom (`model`, image et vidéo de l'imager), le seul dont le schéma
    porte TOUS les noms de `params` ; deux domaines sur un même schéma : le premier déclaré. Un nom
    que rien ne départage lève : on ne devine pas, l'appelant nomme son domaine. Une surface SANS domaine déclaré (hors `app_modes`) garde le `dom_id` du volet."""
    from wama.common.utils import app_modes
    ids = [d.get('id') for d in app_modes.get_domains(app)]
    if not ids:
        return panel_dom_id
    if domain or len(ids) == 1:
        return domain_key(domain or ids[0])
    schemas = {d: app_modes.domain_schema(app, d) for d in ids}
    names = {d: {_pget(p, 'name') for p in schemas[d]} for d in ids}
    asked = {_pget(p, 'name') for p in params or ()}
    covering = [d for d in ids if asked <= names[d]]

    def key(p):
        name = _pget(p, 'name')
        owners = [d for d in ids if name in names[d]]
        if len(owners) > 1:
            owners = [d for d in owners if d in covering]
            # Deux domaines sur UN MÊME schéma (une app née d'un manifeste qui ne les sépare pas
            # par leurs réglages — `translator_01`) ne se distinguent pas ici : le premier déclaré
            # porte la mémoire des deux.
            if len(owners) > 1 and all(schemas[d] == schemas[owners[0]] for d in owners):
                owners = owners[:1]
            if len(owners) != 1:
                raise ValueError(f'{app} : le réglage « {name} » existe dans plusieurs domaines '
                                 f'({", ".join(d for d in ids if name in names[d])}) — nommer le sien '
                                 '(`domain=`)')
        return domain_key(owners[0])(p) if owners else None
    return key


def panel_defaults(params, key=None) -> dict:
    """{clé de stockage: défaut} des params du volet."""
    key = key or panel_dom_id
    return {k: _pget(p, 'default') for p in params if (k := key(p))}


def panel_values_by_name(stored, params, key=None) -> dict:
    """Ré-indexe les réglages STOCKÉS vers ce que `WamaParams.render` attend (le `name` du
    param, `p.name in values` côté JS)."""
    key = key or panel_dom_id
    return {_pget(p, 'name'): stored[k] for p in params if (k := key(p)) and k in stored}


def panel_prefs_from_post(post, params, key=None) -> dict:
    """Chemin INVERSE de `panel_values_by_name` : les valeurs postées par NOM, re-clées pour le
    stockage. Ne retient que ce que le POST porte : une clé absente n'écrase pas un réglage."""
    key = key or panel_dom_id
    return {k: post.get(_pget(p, 'name')) for p in params
            if (k := key(p)) and _pget(p, 'name') in post}


#: Une valeur est POSÉE si elle n'est ni absente ni vide. `False` et `0` COMPTENT — un
#: interrupteur décoché et un « 0 = inchangé » sont des choix, pas des silences (même
#: convention que la vue d'upload du converter depuis toujours).
def _posee(v) -> bool:
    return v not in (None, '')


def given_values(values) -> dict:
    """`values` réduit à ce qui est POSÉ (`_posee`) : le « posté » qu'un appel hors formulaire passe
    à une naissance (`user_settings.new_element_settings`) — un créateur de `tool_api`, où ce qui
    est omis prend le réglage retenu de l'auteur, sinon le défaut du schéma (2026-10-29)."""
    return {name: value for name, value in (values or {}).items() if _posee(value)}


def effective_settings(schema, posees=None, preset=None, contexte=None) -> dict:
    """Valeurs EFFECTIVES d'un élément — **défauts (schéma) ← preset ← réglages POSÉS**.

    LA cascade, écrite une fois (formulation de Fabien, 2026-09-01 ; cf. `ROADMAP §23.2bis`).
    Elle remplace trois couches qui faisaient le même travail chacune dans son coin :
    `converter/utils/quality_presets.resolve_options` (preset ← posé, sans les défauts), les
    défauts en dur des backends (`options.get('gif_fps', 12)`) et `applicable_defaults` seule.

    ⚠ Ce qui rend un preset POSSIBLE : la base ne doit porter que ce que l'utilisateur a POSÉ
    (vide = « non réglé, le preset décide »). Un défaut stocké en base est indiscernable d'un
    choix délibéré — et un preset ne pourrait alors plus rien arbitrer. C'est la raison pour
    laquelle les presets du converter fonctionnent (son JSON ne contient que l'explicite) et
    pour laquelle les 8 autres apps devront passer par là AVANT d'avoir des profils (§23.2bis).

    Args:
        schema   : `Param` ou dicts (`schema_to_dicts`).
        posees   : ce que l'utilisateur a réglé — vide/absent = non réglé.
        preset   : valeurs du préréglage choisi (l'app le résout : elle seule connaît sa table).
        contexte : valeurs qui pilotent les `show_if` (ex. `{'media_type': 'image'}`) ; les
                   valeurs posées s'y ajoutent, comme dans le moteur JS.

    Returns: {nom: valeur} — les seules clés applicables à ce contexte.
    """
    posees = {k: v for k, v in (posees or {}).items() if _posee(v)}
    ctx = dict(contexte or {})
    ctx.update(posees)
    out = applicable_defaults(schema, ctx)
    out.update({k: v for k, v in (preset or {}).items() if _posee(v)})
    out.update(posees)
    return out


#: Les types de réglage NUMÉRIQUES — bornés par le schéma (`coerce_params`). `temperature` en est un
#: (2026-10-21), avec une valeur de plus : vide = celle du modèle (None, jamais le minimum). La
#: graine (`seed`, vide = un tirage neuf) et le `top_p` (vide = celui du modèle) aussi (2026-10-22).
NUMERIC_TYPES = ('range', 'number', 'intent', MODEL_RANGE) + SAMPLING_SETTINGS

#: Les réglages de TIRAGE pour qui VIDE est un CHOIX — « celle du modèle » (température, top_p),
#: « un tirage neuf » (graine) — rendu `None`, jamais le minimum ni le défaut (2026-10-22 : la
#: règle de la température étendue à ses deux voisins ; la graine de l'imager la tenait par une
#: exception locale, `SETTINGS_EMPTY_IS_VALUE`, et un `seed_cleared` écrit dans sa vue).
#: Une plage laissée au modèle (`model_range`, 2026-12-03) aussi.
EMPTY_IS_NONE_TYPES = SAMPLING_SETTINGS + (MODEL_RANGE,)   # un tirage porte le nom de son réglage


def empty_choice_label(p) -> str:
    """Ce que VIDE veut dire pour un réglage d'`EMPTY_IS_NONE_TYPES` — les mots de l'écran de réglage
    (`wama-params.js`)."""
    return _pget(p, 'empty_label') or ('Aléatoire' if _pget(p, 'type') == SEED else 'Du modèle')


def coerce_params(schema, data, caps=None):
    """Borne UNIQUE des paramètres numériques = le SCHÉMA (`params.py`). Source de vérité serveur.

    Remplace les clamps hardcodés `max(min_, min(max_, x))` disséminés dans les vues/tâches
    (≈28 sites, cf. PROJECT_STATUS §21bis) : la borne n'est plus copiée, elle est LUE du schéma
    déjà affiché côté client → plus de dérive possible entre le slider et la validation serveur.

    schema : itérable de `Param` (ou de dicts issus de `schema_to_dicts`).
    data   : mapping nom→valeur brute (ex. `request.POST`, ou un simple dict).
    caps   : optionnel {nom: max_dynamique} — plafonne DAVANTAGE la borne haute d'un range/number
             selon une capacité runtime (ex. `duration` ← `max_duration` du modèle choisi). Un cap
             ne peut que RESSERRER la borne du schéma, jamais l'élargir.

    Retourne {nom: valeur_coercée} pour chaque paramètre numérique (`range`/`number`) du schéma :
    valeur absente/illisible → `default` du schéma ; sinon clampée à [min, min(max, cap)].
    Les paramètres non numériques (select/toggle/text…) sont ignorés — le caller les valide à part.

    `intent` (le curseur rapide/qualité commun, chantier C 2026-09-20) est numérique lui aussi :
    borné à [0, 100], défaut 50, rendu en ENTIER — jusque-là il était ignoré ici et chaque vue
    rappelait `read_quality_intent` à la main (mesuré : `wama/views.py`, synthesizer, avatarizer).
    """
    caps = caps or {}
    out = {}
    for p in schema:
        ptype = _pget(p, 'type')
        if ptype not in NUMERIC_TYPES:
            continue
        name = _pget(p, 'name')
        lo = _pget(p, 'min')
        hi = _pget(p, 'max')
        if ptype == 'intent':
            lo = 0 if lo is None else lo
            hi = 100 if hi is None else hi
        cap = caps.get(name)
        if cap is not None:
            hi = cap if hi is None else min(hi, cap)
        raw = data.get(name) if hasattr(data, 'get') else None
        try:
            val = float(raw)
        except (TypeError, ValueError):
            if ptype in EMPTY_IS_NONE_TYPES:
                out[name] = None        # vide, absent ou illisible : celle du MODÈLE (graine : neuve)
                continue
            dflt = _pget(p, 'default')
            val = float(dflt) if dflt is not None else (float(lo) if lo is not None else 0.0)
        if lo is not None:
            val = max(float(lo), val)
        if hi is not None:
            val = min(float(hi), val)
        out[name] = int(round(val)) if ptype in ('intent', 'seed') else val
    return out


# ── Accès au schéma d'une app (accesseur UNIQUE, facette F3) ─────────────────
def schema_for_app(app_id: str) -> List[dict]:
    """
    Schéma de params d'une app, résolu depuis le REGISTRE (`wama/<app>/params.py`).

    Accesseur UNIQUE de la facette F3 — pendant de `app_capabilities()` (F2 capacités) et de
    `studio_node_ports()` (F2 ports). Consommateurs : runner studio, surface outils
    (`tool_api.sanitize_tool_args`). Évite que chaque consommateur recopie la résolution.

    Résolution : pointeur DÉCLARATIF `GENERIC_APPS[app_id]` (`params_module`/`params_attr`),
    sinon convention `wama.<app_id>.params.PARAMS_JSON`. Aucun nom de module en dur.

    Retourne [] si l'app n'en déclare pas — l'appelant ne doit pas s'en trouver bloqué.

    ⚠ Une app à plusieurs domaines (imager image/vidéo, enhancer média/audio) n'expose ici que
    son attribut PRINCIPAL (`params_attr`). Le schéma de CHAQUE domaine, le domaine le nomme
    (`app_modes`, `params_schema`, 2026-10-21) : il se lit par `app_modes.domain_schema`.
    """
    module_name, attr = _params_location(app_id)
    return _module_list(module_name, attr)


def _params_location(app_id: str):
    """(module, attribut) du schéma PRINCIPAL d'une app — la résolution que `schema_for_app` et
    `groups_for_app` partagent : pointeur DÉCLARATIF `GENERIC_APPS[app_id]`, sinon convention."""
    module_name = attr = None
    try:
        from wama.studio.services.generic_runner import GENERIC_APPS
        conf = GENERIC_APPS.get(app_id) or {}
        module_name, attr = conf.get('params_module'), conf.get('params_attr')
    except Exception:
        pass
    if not module_name:
        module_name, attr = f'wama.{app_id}.params', 'PARAMS_JSON'
    return module_name, attr or 'PARAMS_JSON'


def _module_list(module_name: str, attr: str) -> List[dict]:
    import importlib
    try:
        return list(getattr(importlib.import_module(module_name), attr, []) or [])
    except Exception:
        return []


def groups_for_app(app_id: str, schema_name: str = '') -> List[dict]:
    """Groupes d'affichage (`ParamGroup`) du schéma PRINCIPAL d'une app — le pendant de
    `schema_for_app`, pour qu'une surface qui rend le schéma ENTIER (le nœud du Studio,
    2026-10-12) le rende comme la modale de l'app : groupes, conditions de groupe, colonnes.

    Convention, comme les schémas : le groupe d'un schéma `<X>PARAMS_JSON` s'appelle
    `<X>GROUPS_JSON` (anonymizer, converter : `GROUPS_JSON` ; imager : `IMAGE_GROUPS_JSON`).
    [] quand l'app n'en déclare pas — le rendu est alors à plat, comme dans sa propre modale.

    `schema_name` : les groupes d'un AUTRE schéma de l'app, nommé — celui d'un domaine
    (`app_modes.domain_schema_name` : `VIDEO_PARAMS_JSON` → `VIDEO_GROUPS_JSON`), pour le nœud
    de ce domaine (2026-12-24). Sans lui, le principal."""
    module_name, attr = _params_location(app_id)
    attr = schema_name or attr
    if not attr.endswith('PARAMS_JSON'):
        return []
    return _module_list(module_name, attr[:-len('PARAMS_JSON')] + 'GROUPS_JSON')


def declared_param_schemas(app_id: str):
    """
    TOUS les schémas de params déclarés par le module de l'app — pas seulement l'attribut
    principal que rend `schema_for_app()`. Forme : {'primary': <attr du nœud studio>,
    'schemas': {attr: [param, …]}} ; None quand l'app n'en déclare pas.

    Domicile de la capacité « déclaration COMPLÈTE » (imager IMAGE+VIDEO, enhancer
    MEDIA+AUDIO — trou #10 du manifeste, résorbé 2026-08-11). Consommateur : extraction de
    manifeste (facette params). Même résolution déclarative que `schema_for_app`
    (GENERIC_APPS.params_module/params_attr, repli convention `wama.<app>.params`).
    """
    import importlib
    module_name, primary = _params_location(app_id)
    try:
        mod = importlib.import_module(module_name)
    except Exception:
        return None
    schemas = {}
    for attr in sorted(dir(mod)):
        if attr.endswith('PARAMS_JSON') and not attr.startswith('_'):
            val = getattr(mod, attr)
            if isinstance(val, list) and val:
                schemas[attr] = list(val)
    if not schemas:
        return None
    return {'primary': primary if primary in schemas else sorted(schemas)[0],
            'schemas': schemas}


def schema_model_kwargs(app_id: str, params: dict) -> dict:
    """
    Sous-ensemble de `params` qui est À LA FOIS déclaré au schéma de l'app ET un champ
    concret de son modèle — prêt à passer à `Model.objects.create(**…)`.

    Sert à ce qu'un outil `add_to_<app>` accepte TOUT ce que le schéma expose à l'UI, sans
    recopier la liste des champs dans sa signature (elle dériverait au prochain param ajouté).
    Le schéma étant lui-même dérivé du modèle (`derive_from_model`), la correspondance est la
    règle ; les params « transitoires UI » (déclarés par override, sans champ) sont écartés
    ici et restent à la charge de l'outil qui sait quoi en faire.

    Les valeurs sont coercées par le schéma (bornes + booléens) avant d'être rendues.
    """
    schema = schema_for_app(app_id)
    if not schema or not params:
        return {}
    try:
        from wama.common.utils.detail_registry import DetailRegistry
        entry = DetailRegistry.get(app_id)
        model = entry['model'] if entry else None
    except Exception:
        model = None
    if model is None:
        return {}
    concrete = {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}
    declared = {_pget(p, 'name') for p in schema}
    coerced = coerce_schema_values(schema, params)
    return {k: v for k, v in coerced.items() if k in declared and k in concrete}


def schema_extra_params(app_id: str, params: dict) -> dict:
    """
    Symétrique de `schema_model_kwargs` : les params DÉCLARÉS au schéma qui ne sont PAS des
    champs du modèle — les « réglages transitoires » que l'app range dans un champ JSON
    (`ConversionJob.options`, par ex.).

    Évite de re-lister ces clés à la main chez chaque appelant : la liste vit au schéma.
    """
    schema = schema_for_app(app_id)
    if not schema or not params:
        return {}
    model_keys = set(schema_model_kwargs(app_id, params))
    coerced = coerce_schema_values(schema, params)
    return {k: v for k, v in coerced.items() if k not in model_keys}


def choice_values(p) -> List[str]:
    """Valeurs VALIDES d'un select/radio : ses `choices` statiques. UNE fonction pour la porte
    (`invalid_choice_values`), l'annonce aux assistants (`tool_api` : enum JSON et ligne
    « choix ») et `schema_choice_values` : les trois ne peuvent plus diverger (garde
    `tests_mcp_server` : un enum n'est jamais plus strict que la porte). Un select tiré du
    CATALOGUE n'a pas de `choices` : rien à annoncer, rien à refuser (règle unique, 2026-10-07)."""
    return [str(c[0]) if isinstance(c, (list, tuple)) else str(c)
            for c in (_pget(p, 'choices') or [])]


def offered_values(p) -> List[str]:
    """Les valeurs qu'un select PROPOSE : ses `choices`, sinon celles de ses `option_groups`
    (`[(groupe, [(valeur, libellé)…])…]`), sans doublon — ce qu'un lecteur doit pouvoir dire, et la
    liste qui fait REFUSER (`invalid_choice_values`) ; `choice_values` reste ce qu'un outil annonce en enum."""
    values = choice_values(p)
    for _group, options in _pget(p, 'option_groups') or []:
        values += [str(o[0]) if isinstance(o, (list, tuple)) else str(o) for o in options]
    return list(dict.fromkeys(values))


def schema_union(labelled_schemas) -> List[dict]:
    """La RÉUNION de plusieurs schémas, en dicts et dans l'ordre — ce qu'annonce un geste qui sert
    plusieurs domaines, chacun avec son schéma (`tool_api.tool_param_schema` : l'outil d'ajout
    unique d'une app, 2026-11-25). Reçoit `[(libellé, schéma)]`, le libellé nommant le domaine.

    Un réglage que deux schémas déclarent différemment n'est jamais annoncé plus STRICT qu'aucun
    d'eux : ses `choices` se réunissent quand tous en ont, sinon il n'en annonce aucune ; une
    condition d'affichage propre à un domaine (`show_if`) tombe ; son aide dit, domaine par domaine,
    l'aide ou les valeurs de chacun (« Audio : mp3, wav… »). Le contrôle exact reste celui du
    domaine qui reçoit (`schema_refusals` sur son schéma)."""
    merged, order, versions = {}, [], {}
    for label, schema in labelled_schemas:
        for p in schema or []:
            entry = p.to_dict() if hasattr(p, 'to_dict') else dict(p)
            name = entry.get('name')
            versions.setdefault(name, []).append((label, entry))
            if name not in merged:
                merged[name] = dict(entry)
                order.append(name)
    for name, found in versions.items():
        if len(found) < 2 or all(entry == found[0][1] for _, entry in found):
            continue
        known = merged[name]
        if all(entry.get('choices') for _, entry in found):
            known['choices'] = list({choice_values({'choices': [c]})[0]: c
                                     for _, entry in found for c in entry['choices']}.values())
        else:
            known.pop('choices', None)
        known.pop('option_groups', None)
        if any(entry.get('show_if') != known.get('show_if') for _, entry in found):
            known.pop('show_if', None)
        helps = [entry.get('help') or '' for _, entry in found]
        parts = [helps[0]] if len(set(helps)) == 1 else \
            [f"{label} : {h}" for (label, _), h in zip(found, helps) if h]
        if len({tuple(offered_values(entry)) for _, entry in found}) > 1:
            parts += [f"{label} : {', '.join(offered_values(entry))}" for label, entry in found
                      if offered_values(entry)]
        known['help'] = ' — '.join(p for p in parts if p)
    return [merged[name] for name in order]


def catalog_options(p) -> List[Tuple[str, str]]:
    """[(valeur, libellé)] d'un select tiré du CATALOGUE (`options_source='catalog'`), lus sur le
    domaine qu'il DÉCLARE (`options_query`), « auto » en tête quand il l'offre (`options_auto`).

    LA lecture côté serveur d'un select de catalogue (2026-10-07, demande de Fabien : « une route
    unique ») — celle de l'endpoint des selects (`api_model_options` : `get_registry_models` sur
    le même domaine), donc les mêmes valeurs dans le même espace de clés que le select, la modale
    et le volet que le navigateur remplit. Elle remplace cinq lectures écrites à la main : le
    pré-rendu des volets (`tts_engine_choices`, enhancer), le nœud du studio, la validation à la
    création de l'avatarizer. Le select du navigateur garde l'endpoint (drapeaux d'UI : prévision,
    groupes, distants de l'utilisateur, mode) ; ici, la liste seule. [] hors catalogue, ou
    catalogue illisible — jamais une levée, jamais une vieille liste."""
    if _pget(p, 'options_source') != 'catalog':
        return []
    query = dict(_pget(p, 'options_query') or {})
    source = query.pop('source', None)
    try:
        from wama.model_manager.services import get_registry_models
        choices, _info = get_registry_models(source, **query)
    except Exception:
        choices = []
    from wama.common.utils.auto_model import AUTO, AUTO_LABEL
    head = [(AUTO, AUTO_LABEL)] if _pget(p, 'options_auto') else []
    return head + [(str(key), label) for key, label in choices]


def sole_means(options) -> Optional[Tuple[str, str]]:
    """`(valeur, libellé)` du SEUL moyen qu'un réglage propose, sinon None — LA règle « un seul
    moyen, aucun choix proposé » (Fabien, 2026-12-14, `ROUTE §10.6` 5.5) : un menu qui n'a qu'une
    entrée ne propose pas de choix, il DIT ce qui sera fait. La ligne du réglage reste, le contrôle
    change ; la valeur enregistrée ne bouge pas (« auto » reste « auto » : un second moyen arrivé
    rend le menu sans rien migrer).

    `options` : paires `(valeur, libellé)` ou options `{value, label, disabled}` — la forme des
    groupes de l'endpoint des selects. Un moyen est une option qu'on peut retenir : une option
    GRISÉE par le serveur (backend absent, défaut mesuré) n'en est pas un. Toute autre option en est
    un, « auto » d'une liste FIXE compris (la détection d'une langue est un choix, pas un tirage).
    L'« auto » d'un select de CATALOGUE n'est pas dans la liste jugée : l'endpoint tranche avant de
    l'ajouter, puis dit s'il mène à ce moyen (`held` — la prévision du tirage le désigne), car
    « auto » ne tire pas toujours dans la liste montrée (distants du choix manuel, revérification à
    neuf du 2026-12-14). Jumeau navigateur : `wama-params.js::soleMeans` (les choix FIXES d'un
    schéma) ; les choix du catalogue sont tranchés ICI, pour le compte qui demande
    (`api_model_options`, clé `sole`)."""
    means = []
    for option in options or ():
        if isinstance(option, dict):
            if option.get('disabled'):
                continue
            value, label = option.get('value'), option.get('label')
        else:
            value, label = option[0], option[1]
        means.append((str(value), str(label)))
    return means[0] if len(means) == 1 else None



def sole_payload(groups, also_held=()) -> Optional[dict]:
    """Ce qu'une SOURCE D'OPTIONS d'un select (un endpoint `{groups}` : catalogue, voix, avatars)
    dit de son moyen unique — `{value, label, held}`, sinon None. `held` : les valeurs tenues qui y
    mènent (lui-même, plus `also_held` — l'« auto » d'un catalogue que la prévision mène à ce
    moyen). UNE forme pour toutes les sources, lue par `wama-params.js` (`_wpSole`, `_soleHeld`) :
    une liste de voix ou d'avatars à une entrée gardait son menu (écart C2, `ROUTE §10.6` 5.5)."""
    sole = sole_means([o for g in groups or () for o in (g.get('options') or ())])
    if not sole:
        return None
    return {'value': sole[0], 'label': sole[1], 'held': [sole[0], *map(str, also_held)]}

def catalog_choice_keys(app_id: str, domain: str = None) -> List[Tuple[dict, List[str]]]:
    """[(champ, [clés de catalogue])] des selects de catalogue d'une app, dans l'ordre du schéma —
    les modèles que l'app PROPOSE, « auto » écarté. La valeur d'une option devient une clé par
    `model_keys.catalog_key` sur la source du domaine déclaré.

    Sortie le 2026-11-02 de `model_publications.app_models` (l'À-propos), dont la facette `models`
    du manifeste d'app a besoin à son tour : une seule lecture, deux lecteurs.

    `domain=None` : l'app ENTIÈRE — son schéma principal PUIS celui que chaque domaine nomme
    (`app_modes.app_schemas`), un champ partagé par deux schémas compté une fois. Le schéma
    principal seul taisait les modèles vidéo de l'imager et les moteurs audio de l'enhancer
    (2026-11-12). `domain='<id>'` : le seul schéma de ce domaine."""
    from wama.common.utils import app_modes
    from wama.common.utils.auto_model import is_auto
    from wama.common.utils.model_keys import catalog_key
    if domain is None:
        schemas = [schema for _domain, schema in app_modes.app_schemas(app_id)]
    else:
        schemas = [app_modes.domain_schema(app_id, domain)]
    out, seen = [], set()
    for schema in schemas:
        for field in schema or []:
            if id(field) in seen:                     # le même champ, lu par deux schémas
                continue
            seen.add(id(field))
            options = catalog_options(field)          # [] hors select de catalogue
            if not options:
                continue
            source = (_pget(field, 'options_query') or {}).get('source') or ''
            out.append((field, [catalog_key(value, source) if source else value
                                for value, _label in options if not is_auto(value)]))
    return out


def invalid_choice_values(schema, data) -> dict:
    """{nom: (valeurs_refusées, choices_valides_triés)} pour chaque valeur PRÉSENTE hors
    des valeurs que le réglage propose (`offered_values` : choix déclarés, GROUPÉS compris).

    Pendant de `coerce_params` pour les selects : la coercition borne les nombres, ceci
    borne les énumérations — au point d'exécution unique (`execute_tool`), pour que les
    43 outils soient couverts sans validation recopiée par app. `None` et `''` passent
    toujours (absence / « défaut ») ; les listes sont validées élément par élément."""
    out = {}
    for p in schema:
        name = _pget(p, 'name')
        if name not in data:
            continue
        valides = set(offered_values(p))      # les choix GROUPÉS compris (formats de sortie, 2026-12-04)
        if not valides:
            continue
        v = data[name]
        if v is None or v == '':
            continue
        elems = v if isinstance(v, (list, tuple)) else [v]
        refusees = [x for x in elems if str(x) not in valides]
        if refusees:
            out[name] = (refusees, sorted(x for x in valides if x))
    return out


def off_domain_models(schema, data) -> dict:
    """{nom: raison} pour chaque select de CATALOGUE dont la valeur PRÉSENTE est un modèle du
    catalogue HORS du domaine que le select déclare (`options_query`, la lecture du sélecteur :
    `model_selector.domain_q`) — sa TÂCHE, sa catégorie, sa source.

    Le pendant de `invalid_choice_values` pour un select dont la liste vient du catalogue
    (revérification du 2026-12-15) : `offered_values` y est vide, et une clé d'une autre tâche,
    reçue de la ⚙, du volet, d'un lot ou d'un nœud du Studio, passait jusqu'à la glu, qui la faisait
    installer par la route avant d'échouer. Les bornes DÉCLARÉES et non la liste : la liste du
    serveur (`catalog_options`) ignore les distants que le select propose au compte. Ce que
    l'endpoint des selects liste les respecte toutes (`get_registry_models` : tâche exigée par
    `matches_inputs`, catégorie, modalité — plus le téléchargement et la visibilité, que ce refus ne
    juge pas) : la porte ne refuse donc jamais un modèle que le select propose. Son repli aussi :
    un domaine que rien au catalogue ne remplit fait lister toute la catégorie, et ne refuse rien
    ici. Une clé INCONNUE du catalogue (un ancien choix, un modèle retiré) n'est pas jugée — le
    lancement la dit ; un catalogue illisible ne refuse rien."""
    from wama.common.utils.auto_model import is_auto, several_values
    from wama.common.utils.model_keys import catalog_key
    out = {}
    for p in schema:
        name = _pget(p, 'name')
        if name not in data or _pget(p, 'options_source') != 'catalog':
            continue
        query = dict(_pget(p, 'options_query') or {})
        source = query.get('source') or ''
        # PLUSIEURS valeurs (2026-12-21) : chacune se juge comme une valeur unique.
        for value in several_values(data[name]) or [data[name]]:
            if not isinstance(value, str) or is_auto(value) or value in set(offered_values(p)):
                continue
            key = catalog_key(value, source) if source else value.strip()
            try:
                from wama.model_manager.models import AIModel
                from wama.model_manager.services.model_selector import domain_q
                domain = domain_q(query)
                rows = AIModel.objects.filter(model_key=key)
                if (domain is None or not rows.exists() or rows.filter(domain).exists()
                        or not AIModel.objects.filter(domain).exists()):
                    continue
            except Exception:
                continue
            said = query.get('task') or query.get('model_type') or query.get('source')
            out[name] = f"{value!r} n'est pas un modèle de ce réglage (domaine : {said})"
            break
    return out


def applicable_value(p, value):
    """La valeur APPLICABLE la plus proche de `value` sur la grille du réglage `p` (`step` depuis
    `min`) — celle que `unapplicable_numeric_values` nomme quand il refuse. Pour une valeur CALCULÉE
    (2026-12-06 : celle qu'un réglage a à un instant de sa courbe, posée en image clé —
    `services/setting_tracks.edit_track`), jamais pour une valeur SAISIE : celle-là se refuse en le
    disant. Rend `value` telle quelle sans grille, ou quand ce n'est pas un nombre."""
    step = _pget(p, 'step')
    if not step or value is None or value == '' or isinstance(value, bool):
        return value
    try:
        number, step = float(value), float(step)
        start = float(_pget(p, 'min') or 0)
    except (TypeError, ValueError):
        return value
    if step <= 0:
        return value
    nearest = start + round((number - start) / step) * step
    return int(nearest) if float(nearest).is_integer() else round(nearest, 6)


def unapplicable_numeric_values(schema, data) -> dict:
    """{nom: (valeur_refusée, explication)} pour chaque nombre PRÉSENT que le schéma ne peut
    PAS appliquer — hors de la grille `step` déclarée depuis `min`.

    ⚠⚠ POURQUOI (mesuré le 2026-09-23). L'assistant a lancé une anonymisation avec
    `blur_ratio=2`, alors que le schéma déclare `min=1, step=2` (noyau gaussien, donc IMPAIR)
    et que la description remise au modèle dit « (impaire). [1–99] (défaut : 25) ». Personne
    ne l'a refusé : `normalize_blur_ratio` a réécrit 2 en 3, en silence. Un noyau de 3×3 ne
    floute rien — SAM3 avait pourtant trouvé les trois visages, et la photo est sortie
    IDENTIQUE, sans une erreur nulle part. *Une valeur corrigée en silence est une valeur
    qu'on n'a pas refusée.*

    Pendant de `invalid_choice_values` pour les nombres : celle-là borne les énumérations,
    celle-ci la GRILLE. Les bornes min/max, elles, restent CLAMPÉES par `coerce_params` — on
    ne refuse que ce qu'aucune coercition ne peut rendre applicable.

    L'explication nomme la grille ET le défaut, et invite à OMETTRE : un modèle qui ne sait
    pas quoi mettre ne doit pas deviner, il doit laisser l'app décider.
    """
    out = {}
    for p in schema:
        name, step = _pget(p, 'name'), _pget(p, 'step')
        if not step or name not in data:
            continue
        value = data[name]
        if value is None or value == '' or isinstance(value, bool):
            continue
        try:
            value, step = float(value), float(step)
            start = float(_pget(p, 'min') or 0)
        except (TypeError, ValueError):
            continue
        if step <= 0:
            continue
        # Sur la grille à un millionième de cran près : le jugement, sur la valeur NON arrondie.
        gap = abs((value - start) / step - round((value - start) / step))
        if gap <= 1e-6:
            continue
        nearest = applicable_value(p, data[name])        # la plus proche, ce qu'on propose
        default = _pget(p, 'default')
        out[name] = (data[name],
                     f"valeurs applicables de {_format_number(start)} en {_format_number(step)} "
                     f"(la plus proche : {_format_number(nearest)}"
                     + (f" ; défaut de l'app : {_format_number(default)}" if default is not None else '')
                     + ") — omettez ce paramètre pour laisser l'app décider")
    return out


def _format_number(v):
    """Affichage d'un nombre sans `.0` parasite (un noyau se lit « 25 », pas « 25.0 »)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return str(int(f)) if f.is_integer() else str(round(f, 6))


def schema_choice_values(app_id, name) -> set:
    """Valeurs valides d'un param à `choices`, DÉRIVÉES du schéma — jamais recopiées.

    C'est l'anti-« liste en dur » : la copie locale des styles describer avait oublié
    'meeting' (proposé par l'UI, refusé par l'outil), celle des modèles enhancer vivait
    dans tool_api. Ensemble vide si le param n'existe pas ou n'a pas de choices —
    l'appelant décide alors de ne pas valider (plutôt que de tout refuser)."""
    p = next((p for p in schema_for_app(app_id) if _pget(p, 'name') == name), None)
    return set(choice_values(p)) if p else set()


#: Ce qu'un formulaire poste pour « coché » — la règle d'un interrupteur du schéma, lue aussi par
#: un choix de dépôt hors schéma (la case « un seul document » du Reader, 2026-11-10).
TRUTHY = ('1', 'true', 'on', 'oui', 'yes')


#: Plafonds d'un réglage `mapping` : des noms, pas un document.
MAPPING_MAX_KEYS = 500
MAPPING_MAX_CHARS = 200


def _coerce_date(raw):
    """Une date `AAAA-MM-JJ` (objet `date`), None si vide ou illisible."""
    import datetime
    if isinstance(raw, datetime.date):
        return raw
    try:
        return datetime.date.fromisoformat(str(raw).strip()[:10]) if str(raw).strip() else None
    except ValueError:
        return None


def _coerce_mapping(raw, bounds=None):
    """`{clé: texte}` assaini — un objet, ou son JSON posté par un formulaire ; les valeurs vides
    sortent (une clé sans texte n'est pas nommée). None si rien ne reste.

    `bounds` (`(min, max)`, 2026-11-25 : les seuils PAR CLASSE du floutage de l'anonymizer) : une
    correspondance de NOMBRES — le réglage la déclare (`numeric_values`, bornes `min`/`max`) —,
    chaque valeur bornée,
    une valeur qui n'est pas un nombre retirée ; `{}` quand rien ne reste (« aucune valeur
    propre », une valeur à part entière)."""
    import json
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or '{}')
        except ValueError:
            return {} if bounds else None
    if not isinstance(raw, dict):
        return {} if bounds else None
    out = {}
    for key, value in list(raw.items())[:MAPPING_MAX_KEYS]:
        name = str(key).strip()[:MAPPING_MAX_CHARS]
        if not name:
            continue
        if bounds:
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            out[name] = round(max(float(bounds[0]), min(float(bounds[1]), number)), 3)
            continue
        text = str(value if value is not None else '').strip()[:MAPPING_MAX_CHARS]
        if text:
            out[name] = text
    return out if bounds else (out or None)


#: Plafonds d'un réglage `multiselect` : des choix, pas un document.
LIST_MAX_ITEMS = 500


def _coerce_list(raw):
    """Une liste de choix assainie — une liste, ou son JSON posté par un formulaire (le champ caché
    du rendu `multiselect`) ; doublons et vides retirés, l'ordre gardé. `[]` si rien ne reste
    (une liste vide est une valeur : « rien d'exclu »)."""
    import json
    if (isinstance(raw, (list, tuple)) and len(raw) == 1 and isinstance(raw[0], str)
            and raw[0].lstrip().startswith('[')):
        raw = raw[0]           # le champ caché d'une modale, posté seul : son JSON
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or '[]')
        except ValueError:
            raw = [raw]
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    for value in list(raw)[:LIST_MAX_ITEMS]:
        text = str(value if value is not None else '').strip()[:MAPPING_MAX_CHARS]
        if text and text not in out:
            out.append(text)
    return out


def _typed_value(p, raw):
    """UNE valeur d'un réglage qui en tient plusieurs, dans le TYPE de ce réglage — la règle de
    `coerce_schema_values` pour une valeur seule : un interrupteur en booléen, un nombre BORNÉ par le
    schéma (`coerce_params`, la borne unique), un choix tel quel."""
    ptype = _pget(p, 'type')
    if ptype == 'toggle':
        return raw if isinstance(raw, bool) else str(raw).strip().lower() in TRUTHY
    if ptype in NUMERIC_TYPES:
        name = _pget(p, 'name')
        val = coerce_params([p], {name: raw}).get(name)
        return int(val) if val is not None and float(val).is_integer() else val
    return raw


def posted_several(data, name, p=None):
    """Les valeurs d'un réglage à valeur UNIQUE posté avec PLUSIEURS valeurs (2026-12-21,
    `WAMA_QUALITE §10.12.1`) — une liste (appel d'outil, JSON), un champ répété (`QueryDict`) ou le
    JSON d'une liste ; None pour une valeur unique postée comme telle. Une liste d'UNE valeur est
    cette valeur — sauf « auto », qui y dit l'auto à PLUSIEURS modèles (`auto_model.draw_several`).

    `p` : le réglage (2026-12-26, plusieurs valeurs d'un interrupteur, d'un choix fixe, d'un nombre) —
    chaque valeur est alors rendue dans SON type (`_typed_value` : `[true, false]`, des nombres
    bornés), les doublons une fois typés retirés ; et « auto » ne dit l'auto à plusieurs modèles que
    pour un choix du CATALOGUE : ailleurs c'est une valeur comme une autre (le mode « auto » du VAD),
    et la liste d'une valeur est cette valeur. Sans `p` : des textes, la lecture d'un choix de modèle."""
    from wama.common.utils.auto_model import is_auto
    many = data.getlist(name) if hasattr(data, 'getlist') else None
    raw = many if many is not None and len(many) > 1 else (data.get(name) if hasattr(data, 'get') else None)
    if not (isinstance(raw, (list, tuple)) or (isinstance(raw, str) and raw.lstrip().startswith('['))):
        return None
    values = _coerce_list(raw)
    models = p is None or _pget(p, 'options_source') == 'catalog'
    if p is not None:
        values = list(dict.fromkeys(_typed_value(p, value) for value in values))
    if len(values) == 1 and not (models and is_auto(values[0])):
        return values[0]
    return values or None


def _coerce_interval(raw, bounds=(None, None), invertible: bool = False, *, variants=None,
                     unit: str = '', on_image: bool = False) -> dict:
    """Une PLAGE assainie (réglage `interval`, 2026-11-28) — un objet `{"low", "high"}`, ou son
    JSON posté par un formulaire (le champ caché du rendu) : les deux bornes ramenées dans
    `bounds` (`(min, max)` du réglage), remises dans l'ordre ; `"outside": True` gardé quand le
    réglage est `invertible` (ce qui est HORS de la plage). `{}` quand rien n'est borné : aucune
    borne lisible, ou une plage qui couvre toute l'étendue sans être inversée — « tout », une
    valeur à part entière.
    Un réglage à VARIANTES (`Param.variants`, 2026-12-01) porte son unité dans sa valeur : les
    bornes sont celles de la variante de cette unité (la déclaration de base sinon, `unit`), et
    l'unité est gardée — sans elle, une position de 0 à 100 se lirait en mètres.
    `on_image` (`Param.on_image`, 2026-12-05) : une plage BORNÉE garde le temps de l'image où elle a été
    réglée (`time`, secondes, positif) ; « tout » n'a pas d'image."""
    import json
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or '{}')
        except ValueError:
            return {}
    if not isinstance(raw, dict):
        return {}
    if on_image:
        out = _coerce_interval({k: v for k, v in raw.items() if k != 'time'}, bounds, invertible,
                               variants=variants, unit=unit)
        import math
        try:
            time = float(raw.get('time'))
        except (TypeError, ValueError):
            return out
        return {**out, 'time': round(time, 3)} if out and math.isfinite(time) and time >= 0 else out
    if variants:
        units = {(v or {}).get('unit', unit): v or {} for v in variants.values()}
        units.setdefault(unit, {})
        own = str(raw.get('unit') or unit)
        if own not in units:
            return {}                        # une unité que le réglage ne déclare pas : rien de borné
        variant = units[own]
        bounds = (variant.get('min', bounds[0]), variant.get('max', bounds[1]))
        out = _coerce_interval({k: v for k, v in raw.items() if k != 'unit'}, bounds, invertible)
        return {**out, 'unit': own} if out else {}
    lowest, highest = bounds
    if lowest is None or highest is None:
        return {}                 # une plage se déclare bornée : sans étendue, rien à borner
    # Chaque borne est un NOMBRE du schéma : la borne unique (`coerce_params`) — une borne absente
    # ou illisible vaut le bout de l'étendue.
    ends = coerce_params([{'name': 'low', 'type': 'number', 'min': lowest, 'max': highest,
                           'default': lowest},
                          {'name': 'high', 'type': 'number', 'min': lowest, 'max': highest,
                           'default': highest}], raw)
    low, high = (int(v) if float(v).is_integer() else round(v, 3)
                 for v in sorted((ends['low'], ends['high'])))
    lowest, highest = float(lowest), float(highest)
    outside = bool(invertible and raw.get('outside') in (True, 1, '1', 'true'))
    if not outside and low == lowest and high == highest:
        return {}
    return {'low': low, 'high': high, **({'outside': True} if outside else {})}


def coerce_schema_values(schema, data, only_present: bool = True) -> dict:
    """
    Coercition COMPLÈTE d'un mapping selon le schéma : types (booléens) + bornes (numériques).

    COMPLÈTE `coerce_params()` sans la ré-implémenter : les bornes restent calculées par elle
    (la « borne unique » du schéma), on n'ajoute ici que le typage des toggles et le passage
    des autres champs. Remplace le `_coerce()` local du runner studio, qui convertissait les
    types SANS appliquer les bornes — le studio échappait donc au clamp serveur.

    only_present=True (défaut) : ne retourne QUE les clés réellement fournies. C'est ce qu'il
    faut pour un appel d'outil, où une clé absente doit laisser jouer le défaut de la fonction
    Python — à l'inverse d'un POST de formulaire, où `coerce_params` réinjecte le défaut du
    schéma pour tous les numériques.
    """
    get = data.get if hasattr(data, 'get') else (lambda k, d=None: d)
    numeric = coerce_params(schema, data)
    out = {}
    for p in schema:
        name, ptype = _pget(p, 'name'), _pget(p, 'type')
        raw = get(name)
        if ptype == 'date' and raw is not None:
            out[name] = _coerce_date(raw)       # vide EFFACE la date (« pas de date »)
            continue
        if ptype == 'mapping' and raw is not None:
            out[name] = _coerce_mapping(raw, (_pget(p, 'min'), _pget(p, 'max'))
                                        if _pget(p, 'numeric_values') else None)
            continue
        if ptype == 'multiselect' and raw is not None:
            # Un formulaire (`QueryDict`) répète le champ : `get` n'en rend que la DERNIÈRE valeur.
            out[name] = _coerce_list(data.getlist(name) if hasattr(data, 'getlist') else raw)
            continue
        if raw is not None and _pget(p, 'several'):
            several = posted_several(data, name, p)
            if several is not None:
                # PLUSIEURS valeurs d'un réglage à valeur unique (2026-12-21, `WAMA_QUALITE §10.12.1`) :
                # encapsulées en liste au même endroit, chacune dans le type du réglage (2026-12-26) ;
                # la colonne qui la garde en juge à l'écriture.
                out[name] = several
                continue
        if ptype == 'interval' and raw is not None:
            out[name] = _coerce_interval(raw, (_pget(p, 'min'), _pget(p, 'max')),
                                         bool(_pget(p, 'invertible')),
                                         variants=_pget(p, 'variants'), unit=_pget(p, 'unit'),
                                         on_image=bool(_pget(p, 'on_image')))
            continue
        if ptype in EMPTY_IS_NONE_TYPES and raw == '':
            out[name] = None                    # vide = revenir à celle du MODÈLE (un choix)
            continue
        # `''` = champ de formulaire laissé vide = NON FOURNI. Sans ça, un `resize_w=''` posté
        # par un <input number> vide serait clampé au minimum du schéma (0) au lieu d'être
        # ignoré, et écraserait la valeur par défaut du traitement.
        if only_present and (raw is None or raw == ''):
            continue
        if ptype in NUMERIC_TYPES:     # `intent` : entier 0-100 (chantier C)
            val = numeric.get(name)
            if val is not None and float(val).is_integer():
                val = int(val)          # 3.0 → 3 : les champs entiers n'aiment pas les floats
            out[name] = val
        elif ptype == 'toggle':
            out[name] = raw if isinstance(raw, bool) else str(raw).strip().lower() in TRUTHY
        else:
            out[name] = raw
    return out


# ── Le VIDE et le NEUTRE (2026-11-25, décision de Fabien) ─────────────────────────────────────
# « Quand le choix du modèle est sur auto ou que la qualité de sortie est inchangée, c'est un
# choix… mais ce n'est pas vide. Ça ne devrait pas l'être. » Le choix qui ne change rien — « Aucun »,
# « Inchangée », « Auto » — a une VRAIE valeur, les mots que WAMA employait déjà : `auto`
# (`auto_model.AUTO`), `original` (`output_formats.ORIGINAL`) et `none`. Le vide reste ce qu'il est
# partout : « non fourni » — sauf là où le TYPE du réglage dit qu'il est une valeur
# (`emptied_values`). Plus aucune liste par app (`empty_is_value`, six apps, que les jumelles
# perdaient) : la règle se lit du schéma.

#: « Aucun » : aucune transformation (rotation, agrandissement…).
NONE = 'none'


def neutral_choices() -> tuple:
    """Les valeurs d'un choix NEUTRE — chacune lue chez son domicile, jamais recopiée."""
    from wama.common.utils.auto_model import AUTO
    from wama.common.utils.output_formats import ORIGINAL
    return (AUTO, ORIGINAL, NONE)


def is_neutral(value) -> bool:
    """Cette valeur ne demande-t-elle RIEN au moteur ? Le vide et `None` (non réglé, ou une donnée
    d'avant la valeur explicite) et les choix neutres. Pour un lecteur qui traduit des réglages en
    options de moteur (le converter : `-b:a`, `-ar`…) — un sélecteur de modèle, lui, résout `auto`."""
    return value is None or value == '' or (isinstance(value, str) and value in neutral_choices())


def without_neutral(values: dict) -> dict:
    """`values` sans ce qui ne demande rien au moteur (`is_neutral`) — ce qu'un moteur à options
    reçoit : il ne voit jamais `-b:a auto` ni une rotation `none`."""
    return {k: v for k, v in (values or {}).items() if not is_neutral(v)}


def emptied_values(schema, data) -> dict:
    """{nom: valeur} des réglages postés VIDES pour qui le vide EST une valeur — la règle par TYPE,
    lue du schéma, la même pour une card, un lot, le volet, une naissance, un outil :
      • un texte vidé est vidé (`text`, `textarea`) : un prompt négatif effacé, des paroles retirées ;
      • un nombre SANS défaut vidé n'est plus réglé (`None`) : la largeur, le CRF du converter ;
        un nombre à défaut reste « non fourni » — un champ vide n'y dit rien, sa colonne nulle se
        lit déjà comme le défaut (ou celui du modèle, que le défaut du schéma écraserait) ;
      • un réglage laissé au modèle (`EMPTY_IS_NONE_TYPES` : les tirages, une `model_range`) : `None`,
        celui du modèle (`coerce_schema_values`) ;
        le curseur rapide/qualité (`intent`) aussi : vidé, il n'est plus réglé sur l'élément et la
        cascade retombe sur celui de l'utilisateur (`auto_model.posted_quality_intent`) ;
      • un choix vide ne vaut que si le schéma PROPOSE le vide parmi ses choix — une jumelle générée
        avant la valeur explicite des choix neutres. Un choix dynamique (catalogue, formats) vide :
        rien n'était choisi, « non fourni » (la ⚙ d'un lot : « — inchangé — »).
    Tout autre vide reste « non fourni » (interrupteur, liste). Seules les clés PRÉSENTES et vides
    de `data` sont lues : une clé absente n'est jamais une valeur."""
    get = data.get if hasattr(data, 'get') else (lambda k, d=None: d)
    out = {}
    for p in schema or ():
        name, ptype = _pget(p, 'name'), _pget(p, 'type')
        if name is None or get(name) != '':
            continue
        if ptype in ('text', 'textarea'):
            out[name] = ''
        elif ptype in EMPTY_IS_NONE_TYPES or ptype == 'intent':
            out[name] = None
        elif ptype in NUMERIC_TYPES and _pget(p, 'default') is None:
            out[name] = None
        elif ptype in ('select', 'radio') and '' in choice_values(p):
            out[name] = ''
    return out


# ── La PORTE d'un réglage reçu : refuser ce qu'aucune coercition ne rend applicable ──────────
# `coerce_schema_values` TYPE et BORNE ; elle ne REFUSE rien. Ce qui ne se corrige pas sans mentir
# se refuse en nommant la valeur : un choix hors liste (`invalid_choice_values`), un nombre hors de
# sa grille (`unapplicable_numeric_values`), une valeur ILLISIBLE pour son type (`_unreadable`) —
# la coercition la remplacerait par le défaut, ou l'effacerait, en silence, alors que
# l'utilisateur a écrit autre chose.
# UNE composition, lue PARTOUT où un réglage arrive (2026-12-04, accord de Fabien : « on aligne
# partout ») : les outils (`tool_api.execute_tool`), le Studio, l'exécution d'une fonction, et les
# trois lectures communes des pages — la ⚙ d'une card et d'un lot (`batch_views.settings_from_values`),
# le volet et toute naissance (`user_settings.check_posted`). Une vue qui n'attrape pas le refus
# répond 400 en le disant (`middleware.SettingsRefusedMiddleware`).

class SettingsRefused(ValueError):
    """Des réglages reçus que le schéma ne peut pas appliquer — rien n'est écrit, rien n'est créé.
    Le texte nomme chaque réglage par son libellé quand le schéma est donné ; `refusals` garde
    `{nom: raison}`. Une `ValueError` : les vues qui rendent déjà 400 sur un refus d'app la rendent."""

    def __init__(self, refusals: dict, schema=None):
        self.refusals = dict(refusals)
        super().__init__(f"réglage(s) refusé(s) — {describe_refusals(self.refusals, schema)}")


#: Ce qu'un formulaire poste pour « décoché » — le pendant de `TRUTHY` ; tout autre texte n'est ni
#: l'un ni l'autre, et se refuse.
FALSY = ('', '0', 'false', 'off', 'non', 'no', 'none', 'null')


def _readable_number(raw) -> bool:
    """`raw` se lit-il comme un nombre FINI ? (`nan` et `inf` se convertissent, aucun réglage ne les
    applique.)"""
    import math
    try:
        return math.isfinite(float(raw))
    except (TypeError, ValueError, OverflowError):
        return False


def _json_object(raw):
    """L'objet d'un réglage composé — un dict, ou son JSON posté par un formulaire ; None sinon."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    return raw if isinstance(raw, dict) else None


def _unreadable(p, raw) -> str:
    """Pourquoi `raw` (ni absent, ni vide) ne se lit pas comme une valeur du TYPE de ce réglage —
    `''` quand il se lit."""
    ptype = _pget(p, 'type')
    if ptype in NUMERIC_TYPES:
        return '' if isinstance(raw, bool) or _readable_number(raw) else f"{raw!r} n'est pas un nombre"
    if ptype == 'toggle':
        known = isinstance(raw, bool) or str(raw).strip().lower() in TRUTHY + FALSY
        return '' if known else f"{raw!r} n'est ni oui ni non"
    if ptype == 'date':
        return ('' if not str(raw).strip() or _coerce_date(raw) is not None
                else f"{raw!r} n'est pas une date (AAAA-MM-JJ)")
    if ptype == 'mapping':
        entries = _json_object(raw)
        if entries is None:
            return f"{raw!r} n'est pas une correspondance (clé : valeur)"
        bad = [f'{key} : {value!r}' for key, value in entries.items()
               if _pget(p, 'numeric_values') and value not in (None, '') and not _readable_number(value)]
        return f"{', '.join(bad)} — un nombre est attendu" if bad else ''
    if ptype == 'interval':
        span = _json_object(raw)
        if span is None:
            return f"{raw!r} n'est pas une plage (low, high)"
        bad = [f'{end} : {span[end]!r}' for end in ('low', 'high')
               if span.get(end) not in (None, '') and not _readable_number(span[end])]
        if bad:
            return f"{', '.join(bad)} — un nombre est attendu"
        variants, unit = _pget(p, 'variants'), _pget(p, 'unit')
        units = {(v or {}).get('unit', unit) for v in (variants or {}).values()} | {unit}
        if variants and span and str(span.get('unit') or unit) not in units:
            return f"{span.get('unit')!r} n'est pas une unité de ce réglage ({', '.join(sorted(map(str, units)))})"
    return ''


def _same_value(p, posted, held) -> bool:
    """La valeur reçue est-elle celle que l'on tient déjà ? En texte, en nombre, ou une fois lue par
    le type du réglage (un formulaire poste `'282.157'`, un objet en JSON)."""
    if posted == held or str(posted) == str(held):
        return True
    if _readable_number(posted) and _readable_number(held):
        return abs(float(posted) - float(held)) < 1e-9
    if _pget(p, 'type') in ('mapping', 'interval'):
        return _json_object(posted) is not None and _json_object(posted) == _json_object(held)
    return False


def schema_refusals(schema, data, held=None) -> dict:
    """{nom: raison} de chaque valeur PRÉSENTE que le schéma refuse. Vide = tout est applicable.

    La grille se juge sur la valeur BORNÉE, comme la porte des outils l'a toujours fait : une
    valeur au-delà du maximum est ramenée au maximum (coercition), et c'est lui que la grille
    juge — seul ce qu'aucune coercition ne rend applicable est refusé.

    `held` : {nom: valeur déjà TENUE} (les réglages de la card, la préférence retenue, ce que le
    fichier propose). On juge ce que l'utilisateur CHANGE, jamais une valeur déjà là : la ⚙ et le
    volet postent tout ce qu'ils affichent, et 33 cards réelles portaient une valeur que le schéma
    refuserait (mesuré le 2026-12-03 : la durée exacte d'un morceau repris, un ancien choix) — leur
    ⚙ ne se serait plus enregistrée."""
    held = held or {}
    given, given_several_refused = {}, {}
    for p in schema:
        name = _pget(p, 'name')
        if name not in data:
            continue
        if _pget(p, 'type') == 'multiselect':
            # Un champ répété (`QueryDict`), ou le JSON du champ caché de la modale : la liste LUE.
            value = _coerce_list(data.getlist(name) if hasattr(data, 'getlist') else data[name])
            known = {str(v) for v in _coerce_list(held.get(name))} if held.get(name) else set()
            value = [v for v in value if v not in known]
        elif ((_pget(p, 'type') == 'select' or _pget(p, 'several'))
              and posted_several(data, name) is not None):
            # Plusieurs valeurs : chacune jugée, telle que REÇUE (en texte — la coercition les type
            # ensuite, et une valeur illisible n'y deviendrait pas le défaut du réglage en silence).
            value = posted_several(data, name)
            if not _pget(p, 'several') and isinstance(value, list):
                given_several_refused[name] = value
                continue
        else:
            value = data[name]
        if value is None or value == '' or (name in held and _same_value(p, value, held[name])):
            continue
        given[name] = value
    # Plusieurs valeurs pour un réglage qui n'en garde qu'une (2026-12-21) : refusées en le disant,
    # jamais réduites en silence à l'une d'elles.
    out = {name: f"{', '.join(map(repr, values))} : ce réglage ne prend qu'une valeur"
           for name, values in given_several_refused.items()}
    for name, (refused, valid) in invalid_choice_values(schema, given).items():
        out[name] = (f"{', '.join(map(repr, refused))} n'est pas un choix proposé "
                     f"(choix : {', '.join(valid)})")
    for name, why in off_domain_models(schema, given).items():
        out.setdefault(name, why)
    readable = []
    for p in schema:
        name = _pget(p, 'name')
        if name in out or name not in given:
            continue
        if _pget(p, 'several') and isinstance(given[name], list):
            # Plusieurs valeurs (2026-12-26) : chacune se lit dans le type du réglage, et un nombre
            # tombe sur sa grille — la première qui ne passe pas refuse la liste, en la nommant.
            for one in given[name]:
                why = _unreadable(p, one)
                if not why and _pget(p, 'type') in NUMERIC_TYPES:
                    off_grid = unapplicable_numeric_values([p], coerce_params([p], {name: one}))
                    why = '{!r} — {}'.format(*off_grid[name]) if name in off_grid else ''
                if why:
                    out[name] = why
                    break
            continue
        why = _unreadable(p, given[name])
        if why:
            out[name] = why
        elif _pget(p, 'type') in NUMERIC_TYPES and not isinstance(given[name], bool):
            readable.append(name)
    bounded = coerce_params(schema, given)
    for name, (value, why) in unapplicable_numeric_values(
            schema, {n: bounded[n] for n in readable if n in bounded}).items():
        out[name] = f"{value!r} — {why}"
    return out


def describe_refusals(refusals: dict, schema=None) -> str:
    """Une phrase par valeur refusée, dans l'ordre des noms — le texte d'une erreur montrée. Avec
    `schema`, le réglage se nomme par son libellé, ce que la page affiche ; un outil garde le nom."""
    labels = {_pget(p, 'name'): _pget(p, 'label') for p in schema or ()}
    return ' ; '.join(f"{labels.get(name) or name} : {why}" for name, why in sorted(refusals.items()))


def refuse_unreadable(schema, data, held=None) -> None:
    """Lève `SettingsRefused` si `data` porte une valeur que le schéma refuse (`schema_refusals`)."""
    refusals = schema_refusals(schema, data, held)
    if refusals:
        raise SettingsRefused(refusals, schema)


def checked_values(schema, data) -> dict:
    """Les valeurs FOURNIES, refusées si le schéma les refuse, sinon typées et bornées — la porte
    d'un réglage reçu (graphe du Studio, fonction). Lève `SettingsRefused` (une `ValueError`), qui
    nomme chaque refus par son nom de réglage."""
    refusals = schema_refusals(schema, data)
    if refusals:
        raise SettingsRefused(refusals)
    return coerce_schema_values(schema, data)


# ── Le PONT `ParamSpec` → `Param` (ROUTE §10.6 point 3.3bis, règle 2 — marche R1, 2026-10-12) ──
# Une fonction DÉCLARE ses réglages en `ParamSpec` (contrat sérialisé : kind `function`, clés des
# protocoles Data) ; toute surface les REND en `Param`. Le pont ne perd rien de ce que la
# déclaration dit — type, défaut, bornes, choix, unité, aide —, et n'invente rien de ce qu'elle
# ne dit pas : sans libellé court déclaré, le libellé est la CLÉ (la description, souvent une
# phrase entière, devient l'AIDE sous le champ). Il remplace deux projections qui perdaient les
# bornes et faisaient de chaque nombre un champ texte (`studio/views.function_node_params_specs`).
# Lecture par attributs (`key`, `type`…) : ce module ne dépend pas du catalogue.

#: Type de DÉCLARATION (`function_catalog.PARAM_TYPES`) → type de RENDU (`Param.type`).
SPEC_TYPE_TO_PARAM_TYPE = {
    'float': 'number', 'int': 'number', 'bool': 'toggle',
    'enum': 'select', 'str': 'text', 'json': 'textarea',
}


def param_from_spec(spec) -> Param:
    """Le `Param` d'un `ParamSpec`. Lève `ValueError` sur un type que le pont ne connaît pas —
    jamais un repli silencieux en champ texte (c'est ce qui rendait les nombres en texte)."""
    ptype = SPEC_TYPE_TO_PARAM_TYPE.get(spec.type)
    if ptype is None:
        raise ValueError(f"réglage `{spec.key}` : type « {spec.type} » inconnu du pont "
                         f"({', '.join(SPEC_TYPE_TO_PARAM_TYPE)})")
    task = getattr(spec, 'task', '')
    # Le nom DÉCLARÉ (`ParamSpec.label`, 2026-12-15) ; la clé à défaut.
    label = getattr(spec, 'label', '') or spec.key
    if task:
        # Un MODÈLE de cette tâche (2026-12-14, `ROUTE §10.6` 5.5) : le select de catalogue d'une
        # card — « auto » d'abord, la règle du moyen unique comprise (`sole_means`).
        return Param(name=spec.key, type='select', label=label, help=spec.description or '',
                     default=spec.default, options_source='catalog',
                     options_query={'task': task}, options_auto=True)
    choices = None
    if spec.type == 'enum':
        # `(valeur, nom)` comme les choix d'un `Param` (2026-12-15) ; une valeur seule, son propre nom.
        choices = [(str(c[0]), str(c[1])) if isinstance(c, (list, tuple)) else (str(c), str(c))
                   for c in (spec.choices or [])]
    step = 1 if spec.type == 'int' else ('any' if spec.type == 'float' else None)
    return Param(name=spec.key, type=ptype, label=label, help=spec.description or '',
                 default=spec.default, choices=choices, min=spec.min, max=spec.max,
                 step=step, unit=spec.unit or '')
