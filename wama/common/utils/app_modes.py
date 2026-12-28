"""
Schéma déclaratif DOMAINES → MODES des apps — clé de voûte UX (voir MODES_QUEUE_UX.md).

3 axes distincts :
  1. DOMAINE → ONGLET, conditionnel (si >1 domaine). Scope la file.
  2. MODE (dans un domaine) → switch (yolo/sam3, normal/temps-réel).
  3. WORKFLOW (pipeline/standalone) → la MÉTA-APP (PAS modélisé ici).

═══ CE QU'EST UN DOMAINE, ET CE QU'IL N'EST PAS (clarifié le 2026-08-23) ═══════════════

**Un domaine est un WORKFLOW distinct, PAS un type de fichier d'entrée.** C'est la règle qui
manquait, et son absence avait produit deux erreurs de modélisation opposées :

  • le converter déclarait **5 domaines** (image/video/audio/document/archive) — soit ses 5
    natures d'entrée. Or il ne rend AUCUN onglet et ne doit pas en rendre : l'utilisateur y
    dépose n'importe quel fichier, le type est DÉTECTÉ et les réglages s'adaptent. Cinq onglets
    obligeraient l'utilisateur à classer son fichier lui-même — un travail que la machine fait
    mieux. Un seul domaine, `conversion`, qui `accepts` les cinq natures ;
  • le describer, à l'inverse, ne déclarait AUCUN domaine alors qu'il en a bien un (« décrire »),
    simplement mono. Résultat : rien à nommer, rien à porter au DOM.

Le critère qui tranche : **le domaine se justifie quand la surface de RÉGLAGES et le workflow
divergent**, pas quand la nature du fichier diverge. Décrire une image, un PDF ou un audio se
règle pareil (style, langue, longueur) → un domaine. Produire une image ou une vidéo n'a ni les
mêmes réglages ni le même moteur → deux domaines.

**Un domaine qu'on peut CHOISIR dit ce qu'il fait** (`description`, 2026-11-12) : dès qu'une app en
a plusieurs, chacun déclare sa phrase — le menu du titre de la page, son sous-titre et son
À propos la lisent (`tests_domain_declaration`).

**Un domaine est TOUJOURS déclaré et NOMMÉ, même seul.** Jamais de `default` implicite : le jour
où une app en gagne un second, on se retrouverait avec `default` + `audio` + `document`, et le
nommage perdrait sa cohérence pour toujours. Une app mono-domaine nomme son workflow
(`conversion`, `description`, `lecture`) ; une app multi-domaines nomme l'axe qui les sépare —
le plus souvent les catégories média, jointes par `_` (`image_video`).

⚠ **`image_video` plutôt que `media` ou `visuel`** (arbitrage Fabien, 2026-08-23). `media`
englobe l'audio, donc désigner par lui le seul couple image+vidéo est faux ; `visuel` est tout
aussi faux (la 3D, les documents et le texte sont visuels). Les pistes sémiotiques (`iconique`,
`visuel_2d`) sont justes mais opaques dans du code. `image_video` gagne pour une raison
structurelle et non de goût : **il est composé des noms de la taxonomie elle-même**, donc le nom
EST la liste `accepts` — dérivable, vérifiable par un critère, et jamais à re-débattre.

═══ UN MODE EST UN SWITCH — donc `[]` quand il n'y a pas de variante ════════════════════

Un mode ne se déclare que si l'UTILISATEUR a un choix à faire. `wama-modes.js` l'applique déjà :
il ne rend le groupe de boutons que `if (modes.length > 1)`. Déclarer un mode unique n'affiche
donc rien — c'est de la taxonomie morte, et c'est ce qu'étaient `standalone` (avatarizer, résidu
de l'époque à deux modes TTS→audio→avatar / audio→avatar) et `convert` répété cinq fois.

⚠ **Ne PAS confondre mode d'UI et workflow de backend.** L'imager choisit txt2img / img2img /
style2img selon les entrées fournies et les réglages : c'est une décision de MOTEUR, prise sans
switch à l'écran. Un workflow backend n'a rien à faire ici.

═══ LES ENTRÉES SE DÉCLARENT AUSSI SANS SWITCH — `inputs` au niveau DOMAINE (2026-08-30) ═════

`inputs[]` ne se déclarait que sur un MODE, or 6 apps sur 10 ont `modes: []` (à raison — un mode
n'existe que si le comportement diverge). Leurs slots de card d'entrée n'étaient donc déclarables
NULLE PART : le typage par slot vivait en littéraux dans 2 gabarits sur 10 (`reference_accept` de
composer et imager), le générateur n'émettait qu'un slot unique, et la déclaration PLATE
(`input_extensions`) tranchait les slots de référence en sens inverse selon l'app (l'avatarizer
inclut son image, le composer excluait sa mélodie — d'où un « Envoyer vers… » qui ne proposera
jamais le composer pour un audio). Règle : **un domaine SANS switch porte ses `inputs`
lui-même ; un domaine À switch les laisse à ses modes** (c'est précisément ce que le switch fait
varier). `studio_node_ports` lit LES DEUX niveaux — les ports `reference` du studio, la facette
`ports` du manifeste, l'intake (`capabilities_for_path`) et l'appariement entrée⇄modèle en
dérivent sans une ligne par consommateur. Détail : `WAMA_APP_GENERATION_ROUTE.md` §S2bis.6 (b).

═══ UN MODE EST UN RÉGLAGE DE L'ÉLÉMENT — `mode_param` (2026-09-27) ═════════════════════════

Un switch de mode n'est pas qu'un affichage : il dit comment CET élément sera traité. Il se stocke
donc comme tout réglage — un param du schéma de l'app, dont les valeurs SONT les ids de mode —, et
le domaine le NOMME (`mode_param`). C'est ce qui manquait : l'anonymizer rendait son switch depuis
cette déclaration, mais le reliait à son booléen `use_sam3` par des radios cachées et un script
d'app ; l'inspecteur ne voyait donc jamais le mode d'une card (mesuré, relevé par Fabien).
Avec `mode_param`, le switch est un champ comme un autre pour l'inspecteur, la modale, la card
et les préférences — et le mode BORNE la liste de modèles : ses `inputs` disent ce que
l'élément fournira (`available_inputs`), et ce qui le DISTINGUE des autres modes du domaine,
ce que le modèle doit consommer (`consumes`) — vocabulaire de `model_selector.matches_inputs`,
rien d'inventé (`mode_model_filter`).

═══ UN DOMAINE NOMME SON SCHÉMA — `params_schema` (2026-10-21) ═════════════════════════════

Le critère du domaine est sa surface de RÉGLAGES (ci-dessus) : deux domaines d'une app ont donc
deux schémas, et le domaine NOMME le sien — le nom d'un `*PARAMS_JSON` du module `params` de
l'app, le vocabulaire de `params_attr` (`GENERIC_APPS`), des clés de la facette `params` du
manifeste et du `params_schema` de la spec de détail. Absent = le schéma principal de l'app
(`schema_for_app`), ce qui est le cas de toute app à un seul domaine.
Ce que le domaine ne déclare PAS, parce que c'est déjà déclaré ailleurs :
  • son ÉLÉMENT — la clé du domaine (`domain_surface` : `<app>.<domaine>`, `enhancer.audio`,
    pour un domaine qui déclare un `route_prefix`) est celle sous laquelle l'app enregistre son
    modèle d'élément (`register_app_detail_spec`) ; l'outil reste celui de l'APP
    (`start_enhancer`), le domaine en argument (D1 du 2026-12-14) ;
  • le domaine d'un élément quand deux domaines partagent un modèle (imager) — la spec de détail
    choisit déjà le schéma PAR ÉLÉMENT (`params_schema`), et un schéma désigne un domaine.
D'où `element_domain(élément)` et `domain_schema(app, domaine)`, sans une ligne par app.
Et, depuis le 2026-11-01, `domain_filter(app, domaine)` : la même déclaration retrouve les
éléments d'un domaine EN BASE — la spec désigne alors le domaine par la valeur d'un champ
(`{'field', 'map', 'default'}`, imager : `generation_mode`), ce que `when_any` (une propriété) ne
permettait pas. La file et la barre de chaque onglet s'en déduisent.

Hiérarchie : App → Domaine (son schéma) → Mode → {entrées typées}. Tout est métadonnée-driven :
l'UI (onglets, switch de mode, champs, sections) se GÉNÈRE depuis ce schéma (générateur JS `WamaModes`).
Les RÉGLAGES PROPRES À UN MODE ne se listent pas sur le mode : ce sont les params du schéma du
domaine dont le `show_if` porte sur `mode_param`, et une section de page propre à un mode se marque
`data-mode-section` (`wama-modes.js`). Les listes `settings` que portaient les modes (anonymizer
jusqu'au 2026-09-27, enhancer jusqu'au 2026-10-21) n'avaient aucun lecteur et avaient dérivé —
elles nommaient des COLONNES (`tile_size`, `denoising_strength`), pas des params : retirées.

Les ENTRÉES typées (prompt / work_file / reference_file / url) sont AUSSI les futurs
**ports de la méta-app** (typage par connexion : card batch → port travail ; card unitaire → port référence).

Dicts simples (JSON-sérialisables) → exposables tels quels à l'endpoint que `WamaModes` consomme.
"""

# ── Types d'entrée canoniques (= ports de la méta-app) ───────────────────────
INPUT_TYPES = {
    # ⚠ `prompt` a le port `prompt`, PAS `travail` (corrigé le 2026-09-10). Il portait
    # `travail`, et c'était le SEUL endroit du dépôt à le dire : `studio_node_ports` lui donne
    # un groupe `prompt` distinct depuis toujours, la card v4 l'exclut des onglets pour le
    # rendre en cellule primaire (§11.9 C), et la règle de preview d'entrée écrit
    # `group ∈ {travail, prompt}` — donc DEUX choses. Le vocabulaire était en retard sur ses
    # deux consommateurs, et c'est cette ligne qui a fait conclure, à tort, que le studio
    # « inventait » un groupe. Elle devient déterminante pour l'accesseur d'union (§6.3 de
    # INPUT_MODEL_MATCHING) : c'est ici qu'il lira le groupe d'un jeton.
    'prompt':          {'label': 'Prompt', 'kind': 'text', 'multi': False, 'port': 'prompt',
                        'description': "La consigne écrite. C'est elle que le modèle exécute."},
    'work_file':       {'label': 'Fichier de travail', 'kind': 'file', 'multi': True, 'port': 'travail',
                        'description': "Le fichier que l'app TRAITE : c'est de lui que part le résultat (transformé, décrit, lu…)."},
    'work_image':      {'label': 'Image de travail', 'kind': 'file', 'accept': 'image', 'multi': True, 'port': 'travail',
                        'description': "L'image à ÉDITER, à animer ou à mettre en volume : le modèle part d'elle (img2img, in/outpainting, image-to-video, image-to-3d)."},
    'work_audio':      {'label': 'Audio de travail', 'kind': 'file', 'accept': 'audio', 'multi': True, 'port': 'travail',
                        'description': "L'audio que l'app TRAITE : c'est de lui que part le résultat (transcrit, amélioré, animé, repris en cover…)."},
    # Objets 3D (2026-09-30, décision de Fabien) : le vocabulaire des rôles suit les NATURES de
    # média (`MEDIA_CATEGORIES`, dont `3d`), jamais un usage d'app — pas de jeton « avatar ».
    # 1ᵉʳ consommateur : le moteur `talkinghead` de l'avatarizer (un avatar riggé est un objet 3D
    # qui porte certains attributs, exigés par l'`AssetSpec` du moteur) ; le studio en produit
    # déjà (TripoSR, port de sortie `3d`).
    'work_object3d':   {'label': 'Objet 3D de travail', 'kind': 'file', 'accept': '3d', 'multi': True, 'port': 'travail',
                        'description': "L'objet 3D que l'app TRAITE : c'est de lui que part le résultat (animé, rendu, converti…)."},
    # Rôle « travail » × nature `score` (2026-10-03, décision de Fabien) — remplace
    # `reference_score` (2026-10-01). Dans un COVER, la partition n'est pas un guide : c'est le
    # morceau que le modèle REND, dans le style de la consigne (YuE2 : mélodie, accords, structure).
    # Même correction que pour la mélodie de MusicGen Melody, passée de `reference_melody` à
    # `work_audio` : la règle des rôles le dit — le résultat PART de ce fichier.
    # `multi` (2026-11-18, Fabien : « je dois pouvoir glisser plusieurs partitions, plusieurs fichiers
    # MIDI ») : comme tout fichier de travail, plusieurs d'un coup font un lot, un élément chacun —
    # sur la card (`input multiple`, `WamaApp.addToQueue`) comme par l'outil d'ajout
    # (`generic_runner.work_arguments`).
    'work_score':      {'label': 'Partition de travail', 'kind': 'file', 'accept': 'score', 'multi': True, 'port': 'travail',
                        'description': "La partition (ABC, MIDI ou MusicXML) du morceau à REPRENDRE : le modèle en "
                                       "rend la mélodie, les accords et la structure dans le style de la consigne (cover)."},
    # Rôle « travail » × natures `video`, `document`, `archive` (2026-11-25, décision de Fabien :
    # « faire coïncider le vocabulaire » des process et des cards). Ce sont les noms que les PROCESS
    # d'une app donnaient déjà, hors vocabulaire, à l'entrée de la card qu'ils traitent selon sa
    # nature (describer : `work_video` pour la transcription, `work_document` pour la description ;
    # reader ; converter) : un process qui reçoit le fichier de travail sous plusieurs natures en
    # garde un port par nature. Déclarés, le moteur les reconnaît comme des entrées de la card
    # (`process_pipeline.starved`), et la traduction d'un fichier en son jeton les rend
    # (`input_match.work_token_for`). Les MODÈLES et les CARDS gardent `work_file` (le fichier de
    # travail quelle que soit sa nature) : ces jetons ne réécrivent aucune déclaration de modèle.
    'work_video':      {'label': 'Vidéo de travail', 'kind': 'file', 'accept': 'video', 'multi': True, 'port': 'travail',
                        'description': "La vidéo que l'app TRAITE : c'est d'elle que part le résultat (transcrite, décrite, convertie…)."},
    'work_document':   {'label': 'Document de travail', 'kind': 'file', 'accept': 'document', 'multi': True, 'port': 'travail',
                        'description': "Le document que l'app TRAITE : c'est de lui que part le résultat (lu, décrit, converti…)."},
    'work_archive':    {'label': 'Archive de travail', 'kind': 'file', 'accept': 'archive', 'multi': True, 'port': 'travail',
                        'description': "L'archive que l'app TRAITE : c'est d'elle que part le résultat (dépliée, convertie…)."},
    # Le TEXTE de travail (2026-11-26, décision de Fabien, `INPUT_MODEL_MATCHING §6.13`) : le CONTENU
    # que l'app traite (texte à dire, à traduire, paroles) — rôle `travail`, l'autre sorte de texte
    # saisi que la CONSIGNE (`prompt`, rôle `prompt`, qui reste en base). Saisi dans la card, il
    # devient un document `.txt` à l'ajout ; versé, le document est gardé tel quel. `kind: 'text'` :
    # il se SAISIT (`media_paths.posted_text(role='travail')` le lit) ; `accept: 'document'` : il se
    # VERSE aussi. Placé APRÈS `work_document`, qui reste le jeton qu'un document déposé désigne
    # (`input_match.work_token_for` rend le premier jeton de travail de sa nature). `multi` : comme
    # tout fichier de travail, plusieurs documents versés d'un coup font un LOT, un élément chacun
    # (le fichier de travail du synthesizer le faisait) ; un texte saisi reste un seul élément.
    'work_text':       {'label': 'Texte de travail', 'kind': 'text', 'accept': 'document', 'multi': True, 'port': 'travail',
                        'description': "Le TEXTE que l'app traite (à dire, à traduire, des paroles…) : saisi dans la card, "
                                       "il devient un document texte (.txt) ; versé, le document est gardé tel quel."},
    'reference_image': {'label': 'Image de référence (style)', 'kind': 'file', 'accept': 'image', 'multi': False, 'port': 'reference',
                        'description': "Une image qui GUIDE le rendu (style, apparence) sans être transformée."},
    'reference_file':  {'label': 'Fichier de référence', 'kind': 'file', 'multi': False, 'port': 'reference',
                        'description': "Un fichier qui CONDITIONNE le traitement sans être transformé."},
    'reference_voice': {'label': 'Voix de référence', 'kind': 'file', 'accept': 'audio', 'multi': False, 'port': 'reference',
                        'description': "Un extrait de voix à IMITER. La voix produite lui ressemblera ; l'extrait n'est pas modifié."},
    # Rôle « référence » × nature `document` (2026-10-01) — même règle que `work_object3d` : le
    # vocabulaire des rôles suit les NATURES. `reference_file` ne convenait pas à une app « consigne
    # d'abord » (le Writer) : sans `accept`, il prend les natures de l'APP, que la dérivation de
    # repli range aussi en port de TRAVAIL (`app_registry.studio_node_ports`) — deux onglets pour un
    # seul document. Premier consommateur : le Writer (ROADMAP §21.5).
    'reference_document': {'label': 'Document de référence', 'kind': 'file', 'accept': 'document', 'multi': False, 'port': 'reference',
                           'description': "Un document qui NOURRIT le contenu (faits, chiffres, termes) sans être recopié ni transformé."},
    # Même nature (`document`), autre RÔLE (2026-10-01, demande de Fabien) — le précédent est
    # voix / mélodie, deux références audio aux usages distincts, donc deux jetons. On en reprend
    # la FORME, jamais le contenu : sa cible de prompt la lit en `reference_reading: 'form'`.
    # Premier consommateur : le Writer, pour garder un style d'un document à l'autre d'une série.
    'reference_layout': {'label': 'Modèle de mise en page', 'kind': 'file', 'accept': 'document', 'multi': False, 'port': 'reference',
                         'description': "Un document dont on reprend la FORME (mise en page, styles, structure) — jamais le contenu."},
    # Le CONTEXTE d'une card (2026-12-02, décision de Fabien : « ajouter des fichiers contextuels
    # directement dans la card sans pour autant les ajouter à son RAG », `WAMA_MEMORY` 4ᵉ surface,
    # le port « Contexte » réservé depuis le 2026-09-30). Rôle référence × `document`, comme
    # `reference_document` — mais pas lui : celui-là NOURRIT le contenu d'une génération (le Writer
    # rédige depuis lui), un seul fichier, dans une colonne ; le contexte est lu par les process
    # qui ANALYSENT (résumé, cohérence : noms, sigles, faits), PLUSIEURS documents, et il suit la
    # card sans entrer au RAG. `context` le marque pour les lecteurs communs : la lecture
    # (`card_context`), la case « garder aussi dans mon RAG » et la tuile « Depuis mon RAG » de la
    # card (`input_slots`). Une app l'offre en le nommant dans les entrées de son domaine.
    'context_document': {'label': 'Contexte', 'kind': 'file', 'accept': 'document', 'multi': True, 'port': 'reference',
                         'context': True,
                         'description': "Des documents lus pour CETTE card (noms, sigles, faits du projet) : "
                                        "ils la suivent et n'entrent pas dans votre RAG."},
    # ── Entrées consommées par l'APP, jamais par un modèle (2026-09-23) ─────────────────
    # Les jetons ci-dessus sont lus par un MODÈLE (ils arrivent par ses `inputs_required`/
    # `inputs_optional`). Ces deux-là sont lus par l'app AUTOUR du modèle : aucun moteur ne les
    # déclarera jamais, et c'est pourquoi ils n'ont pas d'`accept` — leur nature est celle de la
    # SORTIE de l'app (une transcription pour le transcriber, une image pour un upscaler).
    # Ils sont offerts par une CAPACITÉ d'app (`has_reference_result`, `has_result_import`),
    # jamais par un modèle : `app_registry.app_result_ports`.
    'reference_result': {'label': 'Résultat de référence', 'kind': 'file', 'multi': False, 'port': 'reference',
                         'description': "Le résultat ATTENDU, produit ailleurs (souvent corrigé à la main). "
                                        "La sortie lui est comparée pour mesurer la qualité ; il n'est ni "
                                        "transformé ni transmis au modèle."},
    'work_result':      {'label': 'Résultat existant', 'kind': 'file', 'multi': False, 'port': 'travail',
                         'description': "Un résultat déjà produit ailleurs (autre outil, version antérieure). "
                                        "Il tient lieu de traitement et devient le résultat de l'élément, "
                                        "à corriger ou à comparer."},
}

# ⚠ `description` (2026-09-10, demande Fabien) : « il faut peut-être ajouter un petit texte
# expliquant à quoi va servir chaque entrée en fonction des capacités du modèle ». C'est ce que
# dit un jeton NOMMÉ, là où une catégorie travail/référence ne le dit pas — un utilisateur qui
# voit deux onglets « Image » doit savoir lequel sera édité et lequel guidera.
# La case existait DÉJÀ dans le contrat de port : `portEl()` de `wama-studio.js` prend une
# description en 6ᵉ argument et les nœuds sources en portent une. Ajout purement ADDITIF —
# les consommateurs qui ne la lisent pas encore ne changent pas de comportement.
#
# ⚠ `url` et `negative_prompt` ONT ÉTÉ RETIRÉS de ce vocabulaire le 2026-09-10 — même
# correction d'AXE que `prompt_file` la veille (cf. bloc ci-dessous) :
#   • `url` n'est pas une ENTRÉE, c'est une MODALITÉ — une façon d'alimenter un port, au même
#     titre que le dépôt de fichier ou la médiathèque. `input_slots` la sert déjà comme telle
#     (`mods = ['import', 'library', 'url']`), et la card v4 rend un champ URL PAR VOLET DE
#     PORT : c'est ce qui lève l'ambiguïté « cette URL, est-ce un travail ou une référence ? »
#     sans recourir à la chronologie de saisie. En faire aussi un jeton créait un port pour
#     une modalité, donc un doublon inclassable ;
#   • `negative_prompt` est un RÉGLAGE (son `port` valait déjà `None`, c'est-à-dire « aucun ») —
#     il vit dans le schéma de paramètres de l'app, pas dans ses entrées.
# Les DEUX étaient inertes, mesuré avant retrait : aucune app ne les déclare dans ses `inputs`,
# aucun modèle du catalogue ne les cite dans `inputs_required`/`inputs_optional`.

# ⚠ `prompt_file` A ÉTÉ RETIRÉ de ce vocabulaire le 2026-09-10, et c'est une correction d'AXE.
# Il y figurait sous le libellé « Fichier de prompts (batch) » — c'est-à-dire qu'il décrivait
# un LOT, pas une entrée. Or le lot n'est pas un port : décision Fabien du 2026-09-05, « le LOT
# n'a pas de port, c'est le GESTE qui le crée ». Il est porté par la brique commune (barre de
# détection + `batch_parsers` + `WamaBatchImport`), pas par un slot de card.
#
# Sa présence ici était par ailleurs INERTE, et c'est ce qui l'avait rendue invisible : mesuré
# avant retrait, `studio_node_ports` ne retient des `inputs` d'une app que les jetons dont le
# `port` vaut `reference` — un jeton `travail` déclaré là était donc silencieusement ignoré.
# imager et composer le déclaraient tous deux ; aucun des deux n'obtenait de port ni de slot.
# *Une déclaration que personne ne lit ne se signale jamais : elle se mesure.*
#
# ⚠ Le CHAMP de modèle `ImageGeneration.prompt_file` n'était pas concerné — c'était de la donnée
# (frontière des DONNÉES) ; plus jamais rempli, il est retiré le 2026-12-16 (décision de Fabien,
# REMOVAL_LEDGER R305). Ce qui avait changé le 2026-09-10 est la VOIE :
# « Envoyer vers Imager » d'un fichier de prompts crée désormais un vrai lot par le cœur commun
# `creer_lot_de_prompts`, au lieu d'un item placeholder qui portait ce champ.


# RÈGLE D'APPARIEMENT (INPUT_MODEL_MATCHING.md) : les slots de la card d'entrée d'une app =
# ses inputs déclarés ci-dessous (niveau APP : communs à tous les modèles, ex. `prompt`)
# ∪ l'union des `inputs_required/optional` de ses MODÈLES (capabilities catalogue, ex.
# work_audio porté par musicgen-melody seul). La brique `wama-input-match.js` lie les deux :
# entrée fournie → modèles incompatibles DÉSACTIVÉS avec raison (jamais cachés) ; modèle choisi →
# slots attendus mis en évidence. Réversible par retrait de la chip.

# ── Schéma par app : domaines → modes ────────────────────────────────────────
# domaine = {id, label, icon, variant?, accepts, params_schema?, route_prefix?, mode_param?,
#            inputs?, library_natures?, extension_natures?, one_card?, keeps_files?, modes:[…]}
#           `one_card: True` : plusieurs fichiers déposés d'un coup font d'office UNE card — le défaut de
#           l'interrupteur de la zone de dépôt (`gathered_files`) ; sans lui, une card par fichier.
#           `keeps_files: ('<port>', …)` : les ports de travail dont le traitement lit TOUS les fichiers ;
#           la card les garde alors côte à côte, au lieu de les réunir en un seul.
# mode    = {id, label, icon, variant?, realtime?, inputs:[input_type_id]}
APP_MODES = {
    # ── IMAGER (app de référence — le plus de modes) ─────────────────────────
    # ── IMAGER — 2 domaines (Image, Vidéo), AUCUN mode ────────────────────────
    # Déclarait 5 modes `image` (txt2img/img2img/style2img/file2img/describe2img) et 2 `video`
    # (txt2vid/img2vid) — soit 7 switches. Ils ont RÉELLEMENT existé, puis ont été retirés au
    # profit d'UNE card d'entrée par domaine offrant toutes les entrées possibles, avec
    # appariement bidirectionnel entrée ⇄ modèle (WamaInputMatch). L'utilisateur n'a plus à
    # choisir un mode : le moteur le DÉRIVE de ce qu'on lui donne.
    #
    # La déclaration, elle, n'avait pas suivi — et le JS non plus : `driveRadios` visait
    # `#wamaImageModes`/`#imageModeRadios`, quatre ancres qui n'existent PLUS dans le DOM (elles
    # ne subsistaient que comme chaînes dans l'appel lui-même). Trois étages morts en silence :
    # déclaration → API → JS. Vérifié le 2026-08-23, pas déduit.
    #
    # ⚠ txt2img/img2vid restent des WORKFLOWS DE BACKEND, choisis d'après les entrées et les
    # réglages. Un workflow de backend n'est pas un mode d'UI : il n'a rien à faire ici.
    'imager': {
        'domains': [
            {'id': 'image', 'label': 'Image', 'icon': 'fa-image', 'variant': 'primary',
             'description': "Créer ou retoucher une image à partir d'un texte ou d'une image.",
             # accepts = ce que le DOMAINE prend en ENTRÉE (le prompt est du `text`) ; son NOM
             # dit la SORTIE. Les deux domaines acceptent la même chose et diffèrent par ce
             # qu'ils produisent — la preuve qu'un domaine n'est pas une nature de fichier.
             'accepts': ('prompt', 'image'), 'params_schema': 'IMAGE_PARAMS_JSON',
             # La consigne et l'image d'où part le rendu (`work_image`, le jeton de ses modèles et
             # de sa card — 2026-11-25 ; la ligne disait `reference_image`, relevé d'une card v3).
             'inputs': ['prompt', 'work_image'], 'modes': []},
            {'id': 'video', 'label': 'Vidéo', 'icon': 'fa-film', 'variant': 'success',
             'description': "Générer une vidéo à partir d'un texte ou d'une image de départ.",
             'accepts': ('prompt', 'image'), 'params_schema': 'VIDEO_PARAMS_JSON',
             # La consigne et l'image de DÉPART (image → vidéo) : `work_image` (2026-11-25).
             'inputs': ['prompt', 'work_image'], 'modes': []},
        ],
    },

    # ── ENHANCER (MULTI-DOMAINE : image/vidéo + audio → 2 onglets domaine) ────
    # Deux sous-modèles (Enhancement image/vidéo, AudioEnhancement) unifiés sous les onglets WamaModes ;
    # l'onglet domaine scope la file + les réglages + la dropzone. Chaque domaine a sa clé
    # (`enhancer`, `enhancer.audio`), donc son modèle d'élément.
    'enhancer': {
        'domains': [
            {'id': 'image_video', 'label': 'Image / Vidéo', 'icon': 'fa-photo-film',
             'description': "Agrandir et restaurer une image ou une vidéo.",
             'variant': 'primary', 'accepts': ('image', 'video'),
             'params_schema': 'MEDIA_PARAMS_JSON',
             # Un GIF est une IMAGE pour la taxonomie, ANIMÉE : il passe par la route vidéo, qui
             # agrandit toutes ses images — la route image n'en lirait que la première
             # (`README.md` « Vidéos : … `.gif` », aide de l'app). Trois portes le disaient par
             # leur liste d'extensions, trois autres le rangeaient en image (`file_nature`).
             'extension_natures': {'gif': 'video'},
             'modes': [
                {'id': 'enhance', 'label': 'Amélioration', 'icon': 'fa-wand-magic-sparkles',
                 'inputs': ['work_file']},
            ]},
            # `route_prefix` — le SEUL cas du dépôt où un domaine a ses PROPRES routes
            # (`audio_batch_delete`, `audio_delete`… face à `batch_delete`, `delete`). Il est
            # DÉCLARÉ et non déduit de l'ordre des domaines : une règle « le premier n'a pas de
            # préfixe » se casserait au premier réordonnancement, et rien ne l'aurait signalé.
            # Absent = pas de préfixe, ce qui est le cas de tous les autres domaines.
            {'id': 'audio', 'label': 'Audio', 'icon': 'fa-volume-high', 'variant': 'success',
             'description': "Débruiter et restaurer un enregistrement sonore.",
             'accepts': ('audio',), 'route_prefix': 'audio', 'params_schema': 'AUDIO_PARAMS_JSON',
             'modes': [
                {'id': 'enhance_audio', 'label': 'Débruitage / Restauration', 'icon': 'fa-wave-square',
                 'inputs': ['work_audio']},
            ]},
        ],
    },

    # ── SYNTHESIZER (mono-domaine audio) ──────────────────────────────────────
    # ⚠ Le mode `realtime` est PARTI le 2026-08-30 (tranché Fabien, 2ᵉ confirmation — la 1ʳᵉ
    # était le 2026-07-25, MODES_QUEUE_UX §5) : « pas de mode temps réel, mais une modalité
    # dans la card d'entrée gérée via la PREVIEW ». Les deux modes déclarés ici étaient
    # IDENTIQUES (mêmes inputs, mêmes settings — la définition même de ce qui n'est pas un
    # mode) et AUCUNE UI ne les consommait (0 WamaModes dans l'app, mesuré). La tension
    # MODES_QUEUE_UX §5bis est close. L'affordance temps réel est « Écouter » dans la zone du
    # résultat de la card d'entrée depuis le 2026-12-01 (capacité `instant_preview`, route
    # `instant`, le texte en flux par la chaîne de la synthèse) ; l'aperçu de voix `voice-preview/`
    # qui la tenait est retiré (R266), comme avant lui le flux SSE à part (R79).
    'synthesizer': {
        'domains': [
            {'id': 'audio', 'label': 'Audio', 'icon': 'fa-volume-high',
             # `work_text` (2026-11-26, `INPUT_MODEL_MATCHING §6.13`) : le texte à dire est un
             # CONTENU, saisi ou versé sous le même port — la forme que ses moteurs déclarent.
             'accepts': ('prompt',), 'inputs': ['work_text', 'reference_voice'], 'modes': []},
        ],
    },

    # ── AVATARIZER (mono-domaine, mono-mode → AUCUN onglet/switch rendu ; décision route F2 :
    # rapide/qualité = simple paramètre (quality_mode/use_enhancer), PAS un mode. L'entrée vaut
    # surtout pour les PORTS : cas double-entrée du catalogue, image + (audio OU texte).) ──
    'avatarizer': {
        'domains': [
            # `modes: []` TOUJOURS — le pipeline texte→TTS→avatar est REVENU le 2026-08-28,
            # mais comme WORKFLOW DE BACKEND dérivé des entrées (audio/URL → animation seule,
            # texte → TTS puis animation), pas comme switch : précédent imager txt2img/img2vid,
            # §2bis. `text` dans accepts = le prompt est une entrée de plein droit.
            {'id': 'avatar', 'label': 'Avatar parlant', 'icon': 'fa-user-astronaut',
             'accepts': ('image', '3d', 'audio', 'prompt'),   # 3d : avatar TalkingHead (2026-09-30)
             # Card réelle (index.html:140) : prompt (texte à dire) + voix (input fichier,
             # politique VOICE_SAMPLE_EXTENSIONS). ⚠ `work_audio`, PAS `reference_voice` :
             # l'audio EST l'entrée de travail (il pilote l'animation), déjà porté par le port
             # TRAVAIL via input_types — un slot `reference` créerait un port audio EN DOUBLE.
             # L'AVATAR (image) est le port de TRAVAIL `work_image` (déclaré par les modèles
             # MuseTalk) ; la galerie d'avatars est sa modalité MÉDIATHÈQUE, ouverte sur la
             # nature « avatar » (décision du 2026-09-28 : une modalité n'est jamais un port).
             # ⚠ Elle passait par `extra_zone_template` avant le passage de l'app en card v4.
             # `work_text` (2026-11-29, `INPUT_MODEL_MATCHING §6.13`) : le texte à dire est un
             # CONTENU, comme celui du synthesizer — saisi, il devient un `.txt` de la card. L'app
             # ne déclare aucun format de document : il ne se VERSE pas ici, il se saisit
             # (`app_registry.typed_only`) ; son moteur 3D le déclare sous ce même jeton.
             'inputs': ['work_text', 'work_audio'], 'modes': [],
             # La NATURE de médiathèque sur laquelle s'ouvre la fenêtre de sélection, par port —
             # une spécificité DÉCLARÉE (`library_nature_for`), lue par la card v4.
             # `work_object3d` (2026-09-30) : l'avatar 3D du moteur TalkingHead s'ouvre sur les
             # objets 3D — la compatibilité fine (riggé, visage ARKit) est jugée par les ATTRIBUTS
             # que le modèle exige (`input_attributes`), pas par une nature « avatar 3D ».
             'library_natures': {'work_image': 'avatar', 'work_object3d': 'object3d'}},
        ],
    },

    # ── TRANSCRIBER (mono-domaine ; Speak = PORT de la card, pas un mode) ──
    # ⚠ Le mode `realtime` est PARTI le 2026-08-30 (même décision que le synthesizer
    # ci-dessus) : Speak est le PORT « en direct » de la card d'entrée, DÉCLARÉ au catalogue
    # (`has_live_input`, 2026-09-28 — ex-littéral `show_live`), la session
    # live s'affiche via la preview « during » de la card créée — cf. CARD_DESIGN §11.8
    # exigence 6. Aucune UI ne consommait ces modes (0 WamaModes dans l'app, mesuré).
    'transcriber': {
        'domains': [
            {'id': 'audio', 'label': 'Transcription', 'icon': 'fa-microphone-lines', 'variant': 'info',
             # la VIDÉO est acceptée : elle est une source audio ici. C'est bien la preuve qu'un
             # domaine n'est pas une nature de fichier — son nom dit le workflow, `accepts` dit
             # ce qu'on peut y déposer.
             'accepts': ('audio', 'video'), 'inputs': ['work_file'], 'modes': [],
             # Card v4 (2026-09-30) : le port prend audio ET vidéo, donc la médiathèque ne se filtre
             # pas sur une seule nature — elle s'OUVRE sur l'audio, comme la card v3 la filtrait.
             'library_natures': {'work_audio': 'audio'}},
        ],
    },

    # ── CONVERTER — UN domaine, toutes ses natures acceptées ────────────────────────
    # Déclarait 5 domaines = ses 5 natures d'entrée, et n'a JAMAIS rendu d'onglet (aucun
    # WamaModes dans son gabarit — mesuré 2026-08-23). La déclaration décrivait donc une UI qui
    # n'existait pas, et qu'on ne veut pas : l'utilisateur dépose n'importe quel fichier, le type
    # est détecté, les réglages s'adaptent (`show_if` par media_type dans params.py). Les cinq
    # natures deviennent `accepts` — la donnée est conservée, sa NATURE est corrigée.
    'converter': {
        'domains': [
            {'id': 'conversion', 'label': 'Conversion', 'icon': 'fa-right-left', 'variant': 'info',
             'accepts': ('image', 'video', 'audio', 'document', 'archive', '3d'),
             'inputs': ['work_file'], 'modes': []},
        ],
    },

    # ── ANONYMIZER — le mode dit COMMENT on désigne ce qu'il faut flouter ──
    # ⚠ Les modes s'appelaient `yolo`/`sam3` (noms d'une FAMILLE de modèles) jusqu'au
    # 2026-09-27 : ils confondaient deux choix indépendants — la désignation (une liste de
    # classes / une description en texte) et le résultat (boîte / contour, que le curseur
    # rapide ↔ qualité tranche). Une description qui rend des boîtes (LocateAnything) n'y avait
    # pas de place. Leurs listes `settings` citaient `model` et `classes`, absents du schéma, et
    # personne ne les lisait : retirées.
    'anonymizer': {
        'domains': [
            {'id': 'image_video', 'label': 'Image / Vidéo', 'icon': 'fa-photo-film',
             'description': "Flouter les visages, les plaques et ce que l'on décrit dans une image "
                            "ou une vidéo.",
             'accepts': ('image', 'video'), 'params_schema': 'PARAMS_JSON',
             # Le réglage du schéma qui PORTE le mode (valeurs = ids ci-dessous).
             'mode_param': 'target_mode',
             'modes': [
                # variant par mode (couleurs de l'UI existante : classes=bleu, description=cyan).
                # La DESCRIPTION en premier, les classes en AVANCÉ (2026-11-24, décision de Fabien,
                # `ROADMAP §17quater` (1)) : le premier mode est celui qu'on retient quand aucun
                # n'est rangé (`wama-modes.js`), comme le défaut de la colonne.
                {'id': 'description', 'label': 'Description', 'icon': 'fa-comment-dots',
                 'variant': 'info', 'inputs': ['work_file', 'prompt']},
                {'id': 'classes', 'label': 'Classes (avancé)', 'icon': 'fa-list-check',
                 'variant': 'primary', 'inputs': ['work_file']},
            ]},
            # Domaine DOCUMENT (2026-11-02, ROADMAP §16.4bis) : les données personnelles d'un
            # document, occultées dans le fichier même, sa forme gardée. Même élément (`Media`,
            # sa nature le range ici : la spec de détail le dit), son schéma à lui.
            {'id': 'document', 'label': 'Document', 'icon': 'fa-file-shield',
             'description': "Occulter les données personnelles d'un document, sa mise en forme gardée.",
             'accepts': ('document',), 'params_schema': 'DOCUMENT_PARAMS_JSON',
             'inputs': ['work_file']},
            # futur : {'id':'audio',…}
        ],
    },

    # ── ABSENCES DÉCLARÉES (≠ non traité) — même pattern que PROMPT_TARGETS['synthesizer']=[].
    # Un MODE n'existe que si le COMPORTEMENT diverge (entrées/réglages différents — doctrine
    # common/README §Modes) ; déclarer un mode unique factice serait de la taxonomie. Si le
    # comportement diverge un jour, remplir `domains` ici — l'UI (onglets/switch) se génère.
    # composer : prompt-primaire, un seul geste « composer » (cf. composer/index.html:31 — la
    #   mélodie Melody est un SLOT optionnel, pas un mode).
    'composer': {'domains': [
        {'id': 'composition', 'label': 'Composition', 'icon': 'fa-music',
         'accepts': ('prompt',),
         # La consigne seule au niveau APP (2026-10-03) : le morceau à reprendre (cover) vient des
         # MODÈLES qui le déclarent — `work_audio` (MusicGen Melody), `work_score` (YuE2) —, comme
         # tout port (`app_registry.app_input_ports`). Il était déclaré ici en `reference_melody`.
         # Ses PAROLES (2026-12-01) : un contenu (`work_text`) à côté de la consigne, la description.
         'inputs': ['prompt', 'work_text'], 'modes': []},
    ]},
    # reader : un seul geste « lire » ; backend/mode/langue sont des PARAMS, pas des modes.
    'reader': {'domains': [
        {'id': 'lecture', 'label': 'Lecture', 'icon': 'fa-file-lines',
         'accepts': ('document', 'image'), 'inputs': ['work_file'], 'modes': []},
    ]},
    # describer : mêmes réglages pour image et vidéo (aucune divergence par nature — le
    #   groupement de file par nature est de l'ORGANISATION, pas un mode).
    'describer': {'domains': [
        {'id': 'description', 'label': 'Description', 'icon': 'fa-comment-dots',
         'accepts': ('image', 'video', 'audio', 'document'), 'inputs': ['work_file', 'context_document'],
         'modes': []},
    ]},
}


# ── Accesseurs ───────────────────────────────────────────────────────────────
def get_app_modes(app: str) -> dict:
    """Schéma {domains:[…]} d'une app, ou {} si non déclaré.

    ⚠ Repli JUMELLE (2026-09-04) — `APP_MODES` est indexé par NOM D'APP, donc une jumelle
    `<app>_NN` n'y figure jamais et perdait SILENCIEUSEMENT les `inputs[]` de sa source.
    Mesuré à la création de `composer_01` : 1 port rendu au lieu de 2, le port
    `reference_melody` évaporé — donc une jumelle incapable de tester ce que sa source
    déclare. `inject_sandbox_catalog` clone déjà `APP_CATALOG` pour exactement cette
    raison ; ce repli est son équivalent ici (cf. `sandbox.twin_source`).

    ⚠ Le silence était le vrai défaut : rien ne distinguait « cette app n'a pas de domaine »
    (converter, legitimement) de « cette jumelle a perdu les siens ».
    """
    if app in APP_MODES:
        return APP_MODES[app]
    from wama.common.sandbox import born_declaration, twin_source   # module PUR — aucun cycle
    src = twin_source(app)
    if src:
        return APP_MODES.get(src, {})
    # App créée DE ZÉRO depuis un manifeste (2026-10-01) : ses modes sont ceux qu'il déclarait.
    return born_declaration(app, 'modes') or {}


def get_domains(app: str) -> list:
    return get_app_modes(app).get('domains', [])


def has_domain_tabs(app: str) -> bool:
    """True si l'app a PLUSIEURS domaines : sa page se choisit par domaine — le titre du socle en
    est le sélecteur depuis le 2026-11-12 (`navigation.page_domain`), il n'y a plus d'onglets ;
    le nom de la fonction est resté. Sinon : modes directs."""
    return len(get_domains(app)) > 1


def library_nature_for(app: str, port_id: str) -> str:
    """La nature de médiathèque sur laquelle s'ouvre la sélection pour ce PORT ('' si aucune).

    Déclarée par le domaine (`library_natures`, 2026-09-29) : l'image de travail de l'avatarizer
    s'ouvre sur « avatar », sa galerie. Une app qui ne déclare rien garde le filtre du port."""
    for d in get_domains(app):
        nature = (d.get('library_natures') or {}).get(port_id)
        if nature:
            return nature
    return ''


def get_domain(app: str, domain_id: str) -> dict:
    for d in get_domains(app):
        if d.get('id') == domain_id:
            return d
    return {}


def get_mode(app: str, domain_id: str, mode_id: str) -> dict:
    for m in get_domain(app, domain_id).get('modes', []):
        if m.get('id') == mode_id:
            return m
    return {}


def route_prefix(app: str, domain_id: str) -> str:
    """Préfixe des routes de ce domaine (`audio` → `audio_batch_delete`), '' par défaut.

    DÉCLARÉ, jamais déduit de la position : c'est ce qui permet à une app d'avoir plusieurs
    familles de routes sans qu'aucune brique n'ait à connaître son nom.
    """
    return get_domain(app, domain_id).get('route_prefix') or ''


#: Le séparateur du NOM d'un domaine : `<app>.<domaine>` (`enhancer.audio`) — la forme des
#: adresses de page (`?domain=`), des réglages (`<domaine>.<nom>`) et des scénarios nocturnes.
DOMAIN_SEPARATOR = '.'


def surface_name(app: str, prefix: str = '') -> str:
    """La clé de la famille de routes `prefix` de l'app : `<app>.<domaine>` du domaine qui DÉCLARE
    ce préfixe (`enhancer` + `audio` → `enhancer.audio`), l'app sans préfixe. Une règle, lue ici.

    Depuis le 2026-12-14 (décision de Fabien, `ROUTE §10.6 4.5`, D1-D2) : c'était
    `<préfixe>_<app>` (`audio_enhancer`), un nom FABRIQUÉ à côté de `app.domaine`, qui rangeait
    le même domaine sous deux clés en base et sur disque."""
    if not prefix:
        return app
    domain = next((d.get('id') for d in get_domains(app) if d.get('route_prefix') == prefix), None)
    return f'{app}{DOMAIN_SEPARATOR}{domain or prefix}'


def domain_surface(app: str, domain_id: str) -> str:
    """La clé de ce domaine au registre de détail : `<app>.<domaine>` pour un domaine qui a son
    propre modèle d'élément (il DÉCLARE alors ses routes, `route_prefix`), l'app sinon — les
    domaines qui partagent le modèle de l'app (imager, anonymizer) s'y rangent."""
    return f'{app}{DOMAIN_SEPARATOR}{domain_id}' if route_prefix(app, domain_id) else app


def domain_names(app: str) -> list:
    """Les NOMS sous lesquels une app se présente là où le domaine se choisit AVANT l'élément : un
    par domaine quand elle en a plusieurs (`<app>.<domaine>`, le premier compris), l'app seule
    sinon. La règle des ids de scénarios nocturnes (`ui_smoke.discoverable_pages`, D4 du 2026-12-15)
    et des nœuds du Studio (« un nœud par domaine », décision de Fabien du 2026-11-14 —
    `ROUTE §10.6 4.5`, étape ⑦). Un nom se relit par `surface_app` / `surface_domain`."""
    if not has_domain_tabs(app):
        return [app]
    return [f'{app}{DOMAIN_SEPARATOR}{d.get("id")}' for d in get_domains(app)]


def surface_app(surface: str) -> str:
    """L'app qui PORTE cette clé — la lecture inverse de `domain_surface` : `enhancer.audio` →
    `enhancer`. Une clé qui est une app, ou que rien ne déclare, se rend elle-même. Lu au NOM,
    jamais en balayant le catalogue (balayer coûtait ~60 s à la liste des modèles sous gunicorn,
    2026-11-18).

    L'ancienne forme `<préfixe>_<app>` (`audio_enhancer`) ne se lit PLUS depuis le 2026-12-24
    (étape ⑧ de D1-D6, `REMOVAL_LEDGER R323`) : plus rien ne l'écrit depuis le 14/12, et la base
    réelle n'en porte plus aucune (mesuré avant le retrait)."""
    surface = surface or ''
    return surface.split(DOMAIN_SEPARATOR, 1)[0] if DOMAIN_SEPARATOR in surface else surface


def surface_domain(surface: str) -> str | None:
    """Le domaine que NOMME cette clé (`enhancer.audio` → `audio`), None pour une app."""
    surface = surface or ''
    return surface.split(DOMAIN_SEPARATOR, 1)[1] if DOMAIN_SEPARATOR in surface else None


def surface_routes(surface: str) -> tuple:
    """`(app, préfixe)` sous lesquels une clé sert ses routes : `enhancer.audio` →
    `('enhancer', 'audio_')` (`enhancer:audio_delete`), une app → `(app, '')`. Ce que les gestes
    d'une card ou d'un lot passent à `urls_gen.served_route` — un élément du domaine audio de
    l'enhancer ne trouvait pas la route de sa suppression (2026-11-27)."""
    app, domain = surface_app(surface), surface_domain(surface)
    prefix = route_prefix(app, domain) if domain else ''
    return app, (f'{prefix}_' if prefix else '')


def route_prefixes() -> list:
    """Les préfixes de routes que des domaines DÉCLARENT, tous confondus, triés (`['audio']`) —
    ce qu'un lecteur de code doit reconnaître devant un nom de vue (`audio_delete`)."""
    return sorted({d['route_prefix'] for decl in APP_MODES.values()
                   for d in decl.get('domains', []) if d.get('route_prefix')})


def surface_domains(app: str, surface: str) -> list:
    """Les domaines de l'app que cette surface sert — un seul, sauf quand deux domaines
    partagent un modèle d'élément (imager : image et vidéo, surface `imager`)."""
    return [d.get('id') for d in get_domains(app) if domain_surface(app, d.get('id')) == surface]


def domain_schema_name(app: str, domain_id: str) -> str:
    """Le nom du schéma de réglages de ce domaine (`*PARAMS_JSON` du module `params` de l'app),
    '' quand il ne le déclare pas — c'est alors le schéma principal (`schema_for_app`)."""
    return get_domain(app, domain_id).get('params_schema') or ''


def domain_schema(app: str, domain_id: str) -> list:
    """Le schéma de réglages de ce domaine : celui qu'il nomme, sinon le principal de l'app."""
    from wama.common.utils.param_schema import declared_param_schemas, schema_for_app
    name = domain_schema_name(app, domain_id)
    if not name:
        return schema_for_app(app) or []
    return list(((declared_param_schemas(app) or {}).get('schemas') or {}).get(name) or [])


def home_domain(app: str) -> str | None:
    """Le domaine qui porte le schéma PRINCIPAL de l'app — celui d'un réglage du volet HORS schéma
    (`classes2blur` de l'anonymizer, lu et gardé avec l'image / vidéo) : le seul domaine d'une app
    qui n'en a qu'un, sinon le seul dont le schéma est le principal. `None` quand la question n'a
    pas de réponse (aucun domaine, ou plusieurs sur le schéma principal) — on ne devine pas."""
    from wama.common.utils.param_schema import schema_for_app
    ids = [d.get('id') for d in get_domains(app)]
    if len(ids) > 1:
        principal = schema_for_app(app) or []
        ids = [d for d in ids if domain_schema(app, d) == principal]
    return ids[0] if len(ids) == 1 else None


def app_schemas(app: str) -> list:
    """`[(domaine | None, schéma)]` — TOUS les schémas de réglages de l'app : le principal
    (`None`), puis celui de chaque domaine qui en NOMME un. Un domaine sans `params_schema` lit le
    principal, déjà rendu.

    Pour qui doit parler de l'app ENTIÈRE (l'À-propos, la facette `models` du manifeste) : lire
    `schema_for_app` seul ne rend que le schéma principal, et laissait hors de l'À-propos les
    modèles vidéo de l'imager et les moteurs audio de l'enhancer (mesuré le 2026-11-12)."""
    from wama.common.utils.param_schema import schema_for_app
    out = [(None, schema_for_app(app) or [])]
    for d in get_domains(app):
        if domain_schema_name(app, d.get('id')):
            out.append((d.get('id'), domain_schema(app, d.get('id'))))
    return out


def element_domain(element) -> str | None:
    """Le domaine d'un ÉLÉMENT, dérivé de ce qui est déjà déclaré : la surface de son modèle
    (`DetailRegistry.surface_of`) désigne le domaine qu'elle sert ; quand elle en sert deux, le
    schéma que la spec de détail choisit pour CET élément (`params_schema`) désigne le sien.
    None si rien ne le désigne (app sans domaine déclaré, élément hors du registre)."""
    from wama.common.utils.detail_registry import DetailRegistry, spec_value
    model = type(element)
    app = getattr(getattr(model, '_meta', None), 'app_label', None)
    surface = DetailRegistry.surface_of(model)
    if not app or not surface:
        return None
    served = surface_domains(app, surface)
    if len(served) <= 1:
        return served[0] if served else None
    chosen = spec_value(element, ((DetailRegistry.get(surface) or {}).get('spec') or {})
                        .get('params_schema'))
    named = [d for d in served if chosen and domain_schema_name(app, d) == chosen]
    return named[0] if len(named) == 1 else None


def element_domain_or_first(element) -> str | None:
    """Le domaine d'un élément (`element_domain`), sinon le PREMIER que son app déclare — celui
    où sa card s'affiche ; None pour une app sans domaine. Une règle (2026-11-02) : l'imager
    l'écrivait pour ses lots et ses cards, la fabrique de la card rendue seule la récrivait."""
    found = element_domain(element)
    if found:
        return found
    app = getattr(getattr(type(element), '_meta', None), 'app_label', None)
    domains = get_domains(app) if app else []
    return domains[0]['id'] if domains else None


def element_schema_name(element) -> str:
    """Le nom du schéma de réglages du domaine d'un élément (`element_domain_or_first`), '' : le
    schéma principal de son app (`domain_schema_name`)."""
    app = getattr(getattr(type(element), '_meta', None), 'app_label', None)
    return domain_schema_name(app, element_domain_or_first(element)) if app else ''


def element_schema(element) -> list:
    """Le schéma de réglages d'un ÉLÉMENT — celui du domaine où il se range, de son app (une
    jumelle comprise, par son `app_label`). Une lecture (2026-11-02, relevé par l'instance du
    domaine document) : l'imager et l'anonymizer l'écrivaient en cinq endroits, sous deux formes
    (`element_domain` seul, ou avec le repli — le même schéma aujourd'hui, le premier domaine de
    chaque app portant son schéma principal). Vaut pour un élément pas encore sauvé (un dépôt)."""
    app = getattr(getattr(type(element), '_meta', None), 'app_label', None)
    return domain_schema(app, element_domain_or_first(element)) if app else []


def domain_filter(app: str, domain_id: str):
    """Les éléments de ce domaine EN BASE : `callable(queryset) -> queryset`, ou None quand le
    domaine a sa card à lui (aucun tri à faire : tous les éléments de son modèle sont à lui).

    Dérivé de la MÊME déclaration que `element_domain` (2026-11-01) : quand deux domaines
    partagent un modèle, la spec de détail choisit le schéma par la valeur d'un CHAMP
    (`{'field', 'map', 'default'}`) — les clés de la table qui donnent le schéma de ce domaine
    sont ses valeurs ; le domaine du `default` prend tout le reste. L'imager l'écrivait à la main
    (`generation_mode__in=VIDEO_MODES`, en double de sa propriété `is_video_generation`).
    Lève `ValueError` si la spec désigne le domaine par une forme qui ne se cherche pas en base
    (`when_any` lit des propriétés) : c'est une déclaration à porter, pas un cas à deviner."""
    from wama.common.utils.detail_registry import DetailRegistry
    surface = domain_surface(app, domain_id)
    if len(surface_domains(app, surface)) <= 1:
        return None
    form = ((DetailRegistry.get(surface) or {}).get('spec') or {}).get('params_schema')
    if not (isinstance(form, dict) and form.get('field') and 'map' in form):
        raise ValueError(f'{surface}: la spec ne désigne pas le domaine par un champ ({form!r})')
    name = domain_schema_name(app, domain_id)
    table = form.get('map') or {}
    if form.get('default') == name:
        others = [k for k, v in table.items() if v != name]
        return lambda qs: qs.exclude(**{f"{form['field']}__in": others})
    mine = [k for k, v in table.items() if v == name]
    return lambda qs: qs.filter(**{f"{form['field']}__in": mine})


def domain_birth_field(app: str, domain_id: str) -> tuple | None:
    """`(champ, valeur)` à poser sur un élément NAISSANT pour qu'il soit de ce domaine — la lecture
    inverse de `domain_filter`, sur la MÊME déclaration (`params_schema` de la spec de détail :
    `{field, map, default}`) : la première valeur de la table qui mène au schéma du domaine. None
    quand rien n'est à poser : domaine qui a son modèle à lui, domaine par DÉFAUT (il prend tout ce
    que la table ne nomme pas), ou spec sans champ. L'imager réel le fait à la main (`handle_file2img`
    : `domain='video'` → `txt2vid`) ; une page générée le lit ici (2026-11-19 : une URL ou un lot
    posés sur la card vidéo d'`imager_01` naissaient image)."""
    from wama.common.utils.detail_registry import DetailRegistry
    surface = domain_surface(app, domain_id)
    if len(surface_domains(app, surface)) <= 1:
        return None
    form = ((DetailRegistry.get(surface) or {}).get('spec') or {}).get('params_schema')
    if not (isinstance(form, dict) and form.get('field') and 'map' in form):
        return None
    name = domain_schema_name(app, domain_id)
    if form.get('default') == name:
        return None
    value = next((k for k, v in (form.get('map') or {}).items() if v == name), None)
    return (form['field'], value) if value is not None else None


def domain_filters(app: str, surface: str) -> dict:
    """`{domaine: filtre}` des domaines qui PARTAGENT la surface `surface` ({} quand elle n'en sert
    qu'un) — ce que la fabrique de progression attend pour une barre par domaine.

    {} aussi quand la spec ne désigne le domaine d'AUCUNE façon (pas de `params_schema`) : ses
    éléments ne se distinguent pas, la file est une (la jumelle `translator_01`, née d'un
    manifeste à deux domaines sur un modèle — le générateur ignore encore les domaines,
    `ROUTE §11 #42` ⑦). Une spec qui les désigne par une forme qu'on ne cherche pas en base lève,
    elle (`domain_filter`)."""
    from wama.common.utils.detail_registry import DetailRegistry
    served = surface_domains(app, surface)
    if len(served) <= 1:
        return {}
    if ((DetailRegistry.get(surface) or {}).get('spec') or {}).get('params_schema') is None:
        return {}
    return {d: domain_filter(app, d) for d in served}


def accepts(app: str, domain_id: str) -> tuple:
    """Catégories média (MEDIA_CATEGORIES) que ce domaine prend en ENTRÉE."""
    return tuple(get_domain(app, domain_id).get('accepts') or ())


def domain_for_category(app: str, categorie: str) -> str | None:
    """Domaine d'une app capable d'accueillir cette catégorie média — base du ROUTAGE d'un
    fichier déposé vers le bon onglet. Le PREMIER qui accepte gagne : une app qui voudrait
    trancher autrement doit ordonner ses domaines, ce qui se lit dans la déclaration."""
    for d in get_domains(app):
        if categorie in (d.get('accepts') or ()):
            return d.get('id')
    return None


def file_nature(app: str, domain_id: str, path) -> str | None:
    """La nature d'un fichier DANS ce domaine — la clé que ses routes de backend lisent
    (`backends.ROUTES`) —, ou None quand le domaine ne le prend pas.

    Trois lectures, toutes déclarées ailleurs : l'extension que l'app accepte (`accepts_file`,
    la liste que la zone de dépôt et « Envoyer vers » proposent), la nature commune du fichier
    (`category_of_path`), et ce que le domaine accepte (`accepts`). Le domaine peut LIRE une
    extension autrement que la taxonomie (`extension_natures` : le GIF animé de l'enhancer passe
    par sa route vidéo) — une spécificité déclarée, jamais une liste d'extensions de plus."""
    import os

    from wama.common.app_registry import accepts_file
    if not accepts_file(app, os.path.basename(str(path or ''))):
        return None
    return domain_nature(app, domain_id, path)


def domain_nature(app: str, domain_id: str, path) -> str | None:
    """La nature d'un fichier DÉJÀ REÇU, lue par ce domaine — `file_nature` sans la porte : un
    fichier téléchargé depuis une URL, ou nommé par une ligne de lot, n'est pas passé par la zone
    de dépôt (le describer garde une page web en `.html`, et range sa nature avant de l'avoir).
    None quand le domaine ne prend pas cette nature."""
    import os

    from wama.common.app_registry import category_of_path
    if category_of_path(path) not in accepts(app, domain_id):
        return None
    ext = os.path.splitext(str(path or ''))[1].lstrip('.').lower()
    return (get_domain(app, domain_id).get('extension_natures') or {}).get(ext) \
        or category_of_path(path)


def arrival_domain(app: str, path) -> str | None:
    """Le domaine qui REÇOIT un FICHIER arrivé hors de sa card, par sa NATURE — importeurs du
    gestionnaire de fichiers, outils de l'assistant (`ROUTE §11 #42` ③) : l'extension que l'app
    déclare, puis le premier domaine, dans l'ordre déclaré, dont la CARD prend sa nature en fichier
    de travail (`app_registry.card_work_natures`) — l'élément y naît, le fichier sur ce port. None :
    aucune card ne le prend EN FICHIER. Ce qu'« Envoyer vers » annonce est `sent_file_domain`, qui
    part de celle-ci et y ajoute le fichier de LOT. L'enhancer le décidait par trois listes
    d'extensions écrites à la main, qui refusaient ce que le menu offrait (`.m4v`, `.avif`, `.aiff`…).
    ⚠ Jusqu'au 2026-12-15 elle lisait l'`accepts` du domaine (`domain_for_category`), une seconde
    déclaration : le document que la card du synthesizer et celle du composer prennent sur leur
    `work_text` (le texte à dire, les paroles) n'y figure pas, et un fichier texte envoyé y était
    annoncé comme un lot."""
    import os

    from wama.common.app_registry import accepts_file, card_work_natures, category_of_path
    if not accepts_file(app, os.path.basename(str(path or ''))):
        return None
    nature = category_of_path(path)
    return next((d.get('id') for d in get_domains(app)
                 if nature in card_work_natures(app, d.get('id'))), None)


def sent_file_domain(app: str, path) -> str | None:
    """Le domaine où arrive un fichier ENVOYÉ à l'app (« Envoyer vers », importeurs du gestionnaire
    de fichiers), qu'il y arrive en FICHIER ou en LOT : d'abord celui dont la CARD le prend
    (`arrival_domain` — un document envoyé au synthesizer est le texte à dire d'UNE card) ; sinon un
    fichier d'un format de lot (`batch_parsers.batch_file_refusal`, la porte des lots) que l'app
    accepte est un LOT dont chaque ligne est une SAISIE (les consignes de l'imager, dont aucune card
    ne prend un document) : il va au premier domaine qui prend une saisie
    (`domain_for_category(app, 'prompt')`). None : l'app ne le prend pas.

    Écrit le 2026-12-15 (`ROUTE §10.6 4.5`, étape ⑥, écart relevé) : un fichier de prompts envoyé à
    l'imager faisait naître son lot dans le domaine image (`creer_lot_de_prompts`) pendant que la
    réponse de l'import n'annonçait AUCUN domaine (`arrival_domain` : un `.txt` est un document, que
    l'imager ne prend pas en fichier), et que les gestes nocturnes l'écartaient de la page image.
    `arrival_domain` reste la règle d'un FICHIER (un `.pdf` n'est jamais une image de référence)."""
    import os

    domain = arrival_domain(app, path)
    if domain:
        return domain
    from wama.common.app_registry import accepts_file
    from wama.common.utils.batch_parsers import batch_file_refusal
    name = os.path.basename(str(path or ''))
    if batch_file_refusal(name) or not accepts_file(app, name):
        return None
    return domain_for_category(app, 'prompt')


def arrival_domains(app: str) -> list:
    """Les domaines qui REÇOIVENT un fichier arrivé hors de leur card (`arrival_domain`), dans
    l'ordre déclaré : ceux qu'au moins une extension DÉCLARÉE par l'app (`input_extensions`)
    rejoint. Ce que sert l'outil d'ajout unique de l'app (`tool_api.tool_param_schema`, 2026-11-25 :
    l'enhancer en avait deux, l'audio à part). Une app qui ne déclare aucune extension n'en a
    aucun ; un domaine qu'aucun fichier ne désigne n'y est pas (la vidéo de l'imager se désigne
    par son mode : une image arrivée va au domaine image). Un fichier par NATURE suffit : la règle
    ne lit que la nature, et chaque lecture de la card lit le catalogue (2026-12-15)."""
    from wama.common.app_registry import APP_CATALOG, category_of_path
    one_per_nature = {}
    for e in (APP_CATALOG.get(app) or {}).get('input_extensions') or ():
        name = f"x.{str(e).lstrip('.')}"
        one_per_nature.setdefault(category_of_path(name), name)
    found = {arrival_domain(app, name) for name in one_per_nature.values()}
    return [d.get('id') for d in get_domains(app) if d.get('id') in found]


def surface_file_nature(app: str, surface: str, path) -> str | None:
    """La nature d'un fichier qui entre par une SURFACE (la vue d'upload d'une famille de routes,
    l'outil `add_to_<surface>`) : celle du premier des domaines qu'elle sert à le prendre, None
    sinon — le refus de la porte, lu à la même déclaration que le domaine d'arrivée."""
    for d in surface_domains(app, surface):
        nature = file_nature(app, d, path)
        if nature:
            return nature
    return None


def surface_source_nature(app: str, surface: str, source) -> str | None:
    """La nature d'une SOURCE (une URL, la ligne d'un lot) qui entre par une surface, AVANT que son
    fichier n'arrive : une adresse qui NOMME son fichier passe la porte du dépôt
    (`surface_file_nature`, None = refus) ; sinon ce que l'adresse dit d'avance
    (`url_ingest.url_nature` : une plateforme média) — None quand aucun domaine de la surface ne
    prend cette nature —, '' quand seul le téléchargement le dira : le `derive` de l'app la pose
    alors. Le chemin se lit sans sa requête (`photo.jpg?w=1` est une image). Écrit le 2026-11-10 :
    l'enhancer le faisait en ligne, l'anonymizer faisait naître un PDF reçu par URL en vidéo, avec
    les réglages de l'image. ⚠ Jusqu'au 2026-11-14, la nature d'une plateforme était rendue SANS
    être confrontée à la surface : une adresse de vidéo naissait « vidéo » dans une app qui n'en
    prend pas (mesuré sur le parc avant d'y brancher les vues générées)."""
    import os
    from urllib.parse import unquote, urlparse
    from wama.common.utils.url_ingest import url_nature
    path = unquote(urlparse(str(source or '')).path)
    if os.path.splitext(path)[1]:
        return surface_file_nature(app, surface, path)
    nature = url_nature(source)
    if not nature:
        return ''
    taken = {t for d in surface_domains(app, surface) for t in accepts(app, d)}
    return nature if nature in taken else None


def mode_param(app: str, domain_id: str) -> str:
    """Le param du schéma qui porte le mode de ce domaine ('' si le domaine n'en déclare pas)."""
    return get_domain(app, domain_id).get('mode_param') or ''


def options_mode_for(app: str, domain_id: str) -> dict:
    """La déclaration `Param.options_mode` d'un select de modèle borné par le mode de ce
    domaine — le nom du champ est LU ici, jamais recopié dans `params.py`."""
    field = mode_param(app, domain_id)
    return {'app': app, 'domain': domain_id, 'field': field} if field else None


def mode_model_filter(app: str, domain_id: str, mode_id: str) -> dict:
    """Ce que le mode impose au MODÈLE, dans le vocabulaire de `model_selector.matches_inputs` :

      • `available_inputs` — les entrées que l'élément fournira dans ce mode (celles du mode) ;
      • `consumes`         — celles qui DISTINGUENT ce mode des autres modes du domaine : un
                             modèle qui les ignorerait ne servirait pas ce mode. L'entrée commune
                             à tous les modes (le fichier de travail) n'en fait pas partie.

    Dérivé de la déclaration, jamais écrit à la main : ajouter un mode suffit. {} pour un mode
    inconnu — l'appelant ne restreint alors rien."""
    modes = get_domain(app, domain_id).get('modes') or []
    mode = next((m for m in modes if m.get('id') == mode_id), None)
    if not mode:
        return {}
    shared = set.intersection(*(set(m.get('inputs') or ()) for m in modes)) if modes else set()
    return {'available_inputs': list(mode.get('inputs') or []),
            'consumes': [i for i in (mode.get('inputs') or []) if i not in shared]}


def resolve_inputs(porteur: dict) -> list:
    """Détaille les entrées d'un MODE ou d'un DOMAINE (définitions `INPUT_TYPES`).

    Le porteur est quiconque déclare `inputs[]` : un mode (apps à switch) ou, depuis le
    2026-08-30, un domaine sans switch (cf. l'encadré du module).
    """
    out = []
    for key in porteur.get('inputs', []):
        spec = INPUT_TYPES.get(key, {'label': key, 'kind': 'text'})
        out.append({'id': key, **spec})
    return out
