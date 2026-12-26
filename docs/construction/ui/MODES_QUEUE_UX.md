# MODES_QUEUE_UX.md — Vision unificatrice : file unique pilotée par MODES (générée par description)

> **Décision (Fabien, 2026-06).** Unifier et épurer l'UX de file de WAMA autour de **deux idées** :
> (1) **une seule surface** = la file, terminée par une **card « nouveau » persistante** ;
> (2) **le MODE comme norme applicative** (couche d'abstraction) → l'UI se **génère depuis la
> description des modes**. **On ne réinvente rien** : on réutilise tout l'existant + on ajoute la couche MODE.
>
> Complète : `CARD_DESIGN.md` (formalisme de card), `WAMA_APP_CONVENTIONS.md §22` (inspecteur volet droit
> GLOBAL), `WAMA_APP_GENERATION_ROUTE.md` (axes — ex-GENERALIZATION_PLAN, archivé). Philosophie : `AGENTS.md §Philosophie` (métadonnée-driven).

## 1. Une seule surface : la file + card « nouveau » persistante
- Plus de 3 surfaces (temps-réel + import-card + card-orange-config). **UNE file**, terminée par une
  **card « nouveau »** (pointillés, **contour gris = en attente d'entrée**) suivant la **géométrie
  courante** (ligne/mosaïque, cf. CARD_DESIGN §4).
- Point d'entrée unique : **glisser des fichiers** dessus OU **cliquer** pour configurer. La card
  « nouveau » EST l'import + la config.
- « File d'attente » + **compteur d'éléments** → **à côté du titre d'onglet** (visible même en
  console/à-propos/aide). Zéro répétition du label.

## 2. Code couleur « feux tricolores » → source unique : `CARD_DESIGN.md §8.5`

> **Table supprimée le 2026-08-27** — trois copies du tricolore avaient divergé entre les deux
> docs. La source unique est **`CARD_DESIGN.md §8.5`** : gris=brouillon · orange=en cours ·
> vert=fini · rouge=échec, **pas d'état « config » distinct** (ce qui tranche aussi le « à
> affiner » qui vivait ici). Spécificité conservée d'ici : la card « nouveau » vide se dessine en
> **gris pointillés**, et le pulse d'opacité marque le process.

## 2bis. DEUX niveaux : Domaine (onglet) → Mode (switch) — ne pas confondre les axes

Question (Fabien) : faut-il un niveau au-DESSUS des modes, en **onglets** ? **Oui — mais c'est un axe
distinct.** Il y a **deux axes** à ne pas mélanger :

1. **Domaine** = un **WORKFLOW distinct**. → **vrai niveau utilisateur = ONGLET**.

   ⚠⚠ **CORRIGÉ LE 2026-08-23 — ce n'est PAS « le type d'entrée/sortie ».** Cette formulation
   initiale a produit deux erreurs de modélisation opposées, mesurées le même jour :
   - le **converter** déclarait **5 domaines** = ses 5 natures d'entrée, et ne rendait AUCUN
     onglet (aucun `WamaModes` dans son gabarit). Il ne doit pas en rendre : l'utilisateur y
     dépose n'importe quel fichier, le type est **détecté**, les réglages s'adaptent. Cinq
     onglets lui feraient classer son fichier à la main — un travail que la machine fait mieux ;
   - le **describer** ne déclarait AUCUN domaine alors qu'il en a bien un (« décrire »),
     simplement mono — donc rien à nommer, rien à porter au DOM.

   **Le critère qui tranche : le domaine se justifie quand la surface de RÉGLAGES et le workflow
   divergent, pas quand la nature du fichier diverge.** Décrire une image, un PDF ou un audio se
   règle pareil (style, langue, longueur) → **un** domaine. Produire une image ou une vidéo n'a
   ni les mêmes réglages ni le même moteur → **deux** domaines.

   Deux faits mesurés le confirment : le **transcriber** a un domaine `audio` qui accepte aussi
   la **vidéo** (source audio), et les domaines `image`/`video` de l'**imager** acceptent tous
   deux `text`+`image` — leur nom dit la **SORTIE**, pas l'entrée.

   **Corollaires actés (arbitrages Fabien, 2026-08-23) :**
   - **Toujours déclaré et NOMMÉ, même seul** — jamais de `default` implicite : le jour d'un
     second domaine on aurait `default` + `audio` + `document`, et le nommage perdrait sa
     cohérence pour toujours.
   - **Nommage** : mono-domaine → le workflow (`conversion`, `description`, `lecture`) ;
     multi-domaines → l'axe qui les sépare, le plus souvent les catégories média jointes par `_`.
     **`image_video`** et non `media` (qui englobe l'audio) ni `visuel` (la 3D, les documents et
     le texte le sont aussi). Raison structurelle : le nom est **composé de la taxonomie**, donc
     il EST la liste `accepts` — dérivable, vérifiable, jamais à re-débattre.
   - **`accepts`** déclare les catégories média (`MEDIA_CATEGORIES`) que le domaine prend en
     ENTRÉE. C'est la base du **routage automatique** d'un fichier déposé vers le bon domaine
     (`domain_for_category()`), que chaque app refait aujourd'hui à la main.
2. **Mode** = la façon de produire **dans** un domaine (texte→image, image→image, yolo/sam3). Vit **dans**
   le domaine.

→ Hiérarchie : **App → Domaine (onglet) → Mode (switch) → Entrées + Réglages (générés)**.

- **Métadonnée-driven** : l'app déclare `domains=[…]`, chaque domaine a ses `modes`. Onglets générés depuis
  `domains`, switch depuis `domain.modes`. Zéro code par app.
- **Niveau domaine CONDITIONNEL** : onglets seulement si **>1 domaine**. Mono-domaine (transcriber,
  synthesizer, reader, describer, composer) → pas d'onglet, directement les modes.
- La **file est scopée par le domaine actif** (cf. enhancer : file image/vidéo + file audio déjà en onglets).
- **⚠️ Piège avatarizer** : `pipeline / standalone` n'est **PAS un domaine** — c'est un axe **WORKFLOW** →
  se résout par la **méta-app** (pipeline = chaînage ; standalone = mode normal). NE PAS le modéliser en
  onglet-domaine. → ✅ **SOLDÉ le 2026-08-23** : le mode `standalone` a été PURGÉ (résidu de l'époque à
  deux modes TTS→audio→avatar ; le TTS relève du synthesizer depuis le 2026-07-15). Avatarizer est
  mono-domaine `avatar`, `modes: []`.

- **⚠️ UN MODE EST UN SWITCH — donc `[]` quand il n'y a pas de variante.** Un mode ne se déclare que si
  l'UTILISATEUR a un choix à faire ; `wama-modes.js` ne rend le groupe de boutons que
  `if (modes.length > 1)`. Déclarer un mode unique n'affiche donc **rien** : c'est de la taxonomie morte.
  Purgés le 2026-08-23 : `standalone` (avatarizer), `convert` répété 5 fois (converter), et **les 7 modes
  de l'imager**.

- **⚠️⚠️ NE PAS CONFONDRE MODE D'UI ET WORKFLOW DE BACKEND.** L'imager choisit txt2img / img2img /
  style2img d'après les entrées fournies et les réglages : c'est une décision de **moteur**, prise sans
  switch à l'écran (une seule card d'entrée par domaine + appariement bidirectionnel `WamaInputMatch`).
  Ces 7 « modes » sont restés déclarés longtemps après le retrait des switches, et le JS qui les rendait
  visait **quatre ancres DOM supprimées** — 36 lignes mortes, sans erreur ni trace. Leçon :
  **ce qui ne plante pas ne se signale pas.**
  **2ᵉ application (2026-08-28, validation Fabien) : le pipeline TTS→avatar de l'avatarizer.**
  Rejeté comme MODE en 2026-07-11 (« le pipeline = composition studio »), il revient en WORKFLOW
  DÉRIVÉ : la card accepte audio, URL ou texte à dire, et le serveur dérive — règle UNIQUE aux
  trois points d'écriture (`create`, ligne de batch, tool_api) : **l'audio (matériau explicite)
  prime, sinon le texte déclenche TTS→animation**. Zéro switch ; l'étape TTS est EMPRUNTÉE
  (brique `common/tts/service_client.py` + voix `resolve_speaker_wav` du synthesizer), l'audio
  généré est PERSISTÉ dans `audio_input` (artefact vérifiable, ré-exécutable) ; la composition
  studio Synthesizer→Avatarizer reste valable pour l'orchestration visible.

- **État au 2026-08-23** : seules **3 apps ont de vrais modes** — anonymizer (yolo/sam3), synthesizer et
  transcriber (normal/temps réel) — et toutes trois les rendent **depuis la déclaration**. Anonymizer a
  été la dernière branchée : elle déclarait ses modes ET les rendait à la main (deux sources non reliées).

## 2ter. OÙ se choisit le domaine — au-dessus de la page, le titre en sélecteur (question du 2026-11-10, décidée et livrée le 2026-11-12) 🔄

> Rien n'est décidé ni implémenté : cette section consigne la question, le constat mesuré, l'état
> de l'art et les options, pour une session neuve. Venue des restes du domaine `document` de
> l'anonymizer côté générateur (`ROUTE §11 #42`, message de la session Anonymizer Docs du 10/11).

**La question de Fabien.** Le domaine doit-il englober File d'attente, Console, À propos et Aide ?
Sinon la Console, l'À propos et l'Aide mélangent des domaines dont les modèles n'ont rien en commun.
Le sous-titre, l'À propos et l'Aide ne parlent aujourd'hui que de l'anonymizer image/vidéo.
**Direction pressentie par Fabien** : pérenniser et finir d'universaliser les domaines — un domaine
EXPLICITE partout, aligné entre les mondes et la génération d'apps. **Écartée par lui** : des apps
séparées par nature (« Anonymizer Image / Vidéo » + « Anonymizer Documents »), qui empileraient des
apps pour un même usage et reviendraient sur `app_modes`.

**Constat mesuré le 2026-11-10** :
- la ligne File d'attente / Console / À propos / Aide est au niveau de la PAGE
  (`common/templates/common/app_modern_base.html:120-143`) ; les onglets de domaine sont DANS la file
  (`_domain_tabs.html`, inclus par `anonymizer/index.html` ; `wama-modes.js:135-148`) — d'où
  « File d'attente [50] » puis « Image/Vidéo [50] » « Document [2] » : deux lignes d'onglets, un
  compte redit (et `#queueCount` en double sur la page de l'anonymizer, `app_modern_base.html` et
  `anonymizer/index.html` — relevé du 2026-12-26 : il n'y est plus qu'une fois, dans le socle) ;
- l'À propos et l'Aide sont PAR APP (`/common/about/<app>/`, `/common/help/<app>/`) :
  `common/app_about.py` n'a aucune notion de domaine (le mot n'y figure qu'en prose, l.330) ; la
  Console filtre par nom d'app seulement (`console.js:99-103`, aucune notion de domaine) ;
- seuls le volet droit (`[data-domain-settings]`) et la file suivent le domaine ;
- le titre et le sous-titre sont rendus au serveur, sans domaine ; neuf apps réécrivent le bloc
  `app_description` à la main malgré `app_modern_base.html:114` (huit `base.html` et l'avatarizer
  dans son `index.html` ; le générateur l'écrit aussi, `codegen/templates_gen.py`) — celui de l'anonymizer
  (« visages et plaques ») contredit `APP_CATALOG` (`app_registry.py`, qui cite les documents) ;
  ✅ *relevé du 2026-12-26 : plus vrai — le bloc vient du catalogue (`current_app_spec.description`, dans le socle), aucune
  app Médias ni le générateur ne le réécrit ; restent deux apps du Lab (cam_analyzer, face_analyzer)* ;
- le domaine choisi se retient en `localStorage` (`wama-app-base.js:572-581`), donc par navigateur,
  pas par compte, et ne vit pas dans l'URL ;
- le menu Apps du header sait déjà rendre un SOUS-MENU en cascade (groupe « Bac à sable » :
  `accounts/context_processors.py:165-172`, `includes/header.html:24-46`, clavier ← → ↑ ↓).

**Les idées de Fabien** (à évaluer, aucune retenue) : un sous-menu par domaine dans le menu Apps du
header (arriver directement au bon domaine) ; un sous-titre généralisé qui nomme les domaines
(« Anonymisez automatiquement images, vidéos, audios et documents pour la conformité RGPD »), homogène
avec les autres apps ; les files des domaines sur la même ligne que Console / À propos / Aide, l'À
propos commun avec ses spécificités en sous-onglets ou accordéons, la Console filtrable par domaine
(viable mais mélange les domaines) ; **la forme qu'il préfère : choisir le domaine AU-DESSUS de la
page, sans seconde ligne d'onglets — une fois le domaine choisi, la page est IDENTIQUE à celle d'une
app d'un seul domaine** ; pour le sélecteur : une ligne de boutons pleine largeur sous le titre (comme
le switch de modes), un menu déroulant ou des boutons resserrés à gauche de l'intitulé, des flèches de
part et d'autre du titre, et à terme une page en objet 3D à facettes, une face par domaine, basculée au
changement (cf. `WAMA_SCENES_3D.md §3.7`).

**L'état de l'art** (recherche du 2026-11-10 ; sources lues, les autres marquées) :
- une seule ligne d'onglets, ordre stable — NN/g (relayé : https://www.nngroup.com/videos/tabs-used-right/) ;
  Apple : le segmented control pour des sous-vues PROCHES, la tab bar pour des sections séparées,
  « avoid overflow tabs » (https://developer.apple.com/design/human-interface-guidelines/segmented-controls,
  …/tab-bars) ; Primer : pas de segmented control qui change l'URL, repli en menu quand l'espace manque
  (https://primer.style/product/components/segmented-control/guidelines) ; Fluent 2 : une tablist ne
  passe pas à la ligne, repli en menu ou accordéon sur petit écran ;
- le SÉLECTEUR DE PORTÉE dans le titre ou le fil d'Ariane — Vercel (« without losing context »,
  https://vercel.com/changelog/improved-experience-for-moving-between-your-teams-and-projects), Notion,
  Linear (équipes et sous-équipes) ; la palette de commandes scopée — GitHub
  (https://docs.github.com/en/get-started/accessibility/github-command-palette) ;
- Adobe Firefly (refonte d'avril 2025, relayé) : un accueil, puis des espaces Image, Vidéo et Audio
  séparés — le cas le plus proche du nôtre ;
- carrousels, swipe et flèches : peu découvrables, ordre artificiel, ambiguïté du swipe (NN/g, relayé,
  https://www.nngroup.com/articles/mobile-carousels/) ; un geste sur un trajet exige une alternative en
  un seul pointeur (WCAG 2.5.1, relayé) ;
- accessibilité : un sélecteur qui CHANGE D'URL relève de `<nav>` + liens + `aria-current`, pas de
  `tablist` (WAI-ARIA APG Tabs et Menu Button, https://www.w3.org/WAI/ARIA/apg/patterns/tabs/).

**Recommandation de la session (Claude, 2026-11-10), à confronter au concile** :
1. **Le domaine monte AU-DESSUS de la page, et devient une ADRESSE.** Une URL par domaine (favoris,
   partage, Retour, liens de l'assistant et d'« Envoyer vers »), le domaine retenu par COMPTE ; le
   socle commun (`app_modern_base.html`) rend la page d'un domaine exactement comme celle d'une app
   mono-domaine — plus de seconde ligne d'onglets, le compte de la file redevient UN.
2. **Le sélecteur = le TITRE** (« Anonymizer · Document ▾ ») : un menu à liens sous le titre (icône et
   une phrase par domaine), une feuille du bas sur téléphone, une grande cible sur casque ; les MÊMES
   liens, tirés de la même déclaration (`app_modes`), dans le sous-menu du menu Apps (déjà possible :
   le cas « Bac à sable ») et dans la palette de commandes le jour où elle existe. Le sous-titre nomme
   l'app entière à l'arrivée (une phrase homogène, tirée d'`APP_CATALOG` — plus de réécriture par app),
   puis le domaine choisi.
3. En seconde option, si la visibilité permanente des domaines prime : un segmented control de LIENS
   sous le titre (au plus 3-4 domaines), replié en sélecteur sous ~600 px — à condition que le switch
   de MODES ne forme pas une seconde ligne.
4. Flèches, swipe, cube 3D : jamais comme accès principal ; une TRANSITION entre domaines au plus
   (bascule 3D en CSS sur le DOM réel, fondu si `prefers-reduced-motion`) — `WAMA_SCENES_3D.md §3.7`.

**Ce que la direction entraîne, à mesurer avant d'écrire** :
- **l'À propos et l'Aide par domaine** : une partie commune (ce que fait l'app), une partie du
  domaine (ses modèles, ses fonctions, ses limites) ; ⚠ le RATTACHEMENT d'un modèle à un domaine
  n'est déclaré nulle part — par `accepts`, par la tâche du modèle, par la couverture
  (`model_coverage`) ? C'est la question de fond derrière « ne pas mélanger des modèles qui n'ont
  rien en commun » : à mesurer d'abord ;
- **la Console par domaine** : une ligne de journal ne sait pas de quel domaine elle vient
  (`console.js` ne filtre que par app) — à mesurer côté `console_utils` ;
- **la génération** : si le domaine se choisit dans le SOCLE, les jumelles et les apps nées en
  héritent par construction, et le point ② des restes de l'anonymizer_01 (pas d'onglets de domaine
  dans la page générée, `ROUTE §11 #42`) disparaît au lieu d'être recopié ; le point ① (un process
  réservé à son domaine) relève de la même direction : le nœud du pipeline déclare son domaine ;
- **les mondes** : un domaine explicite partout vaut aussi pour le Studio, l'assistant (`tool_api`,
  les surfaces `domain_surface`) et WAMA Data.

**À trancher (Fabien, puis concile)** : la disposition (domaine au-dessus de la page — recommandée —
ou une variante) ; la forme du sélecteur ; le domaine par URL et par compte ; le rattachement
modèle ↔ domaine (mesurer d'abord) ; l'ordre : socle → À propos/Aide → Console → générateur.
Outils de la session : le plugin `frontend-design` (déjà prescrit pour la direction visuelle,
`ROADMAP`), le skill `/smoke` pour juger sur la page servie.

### ✅ Décidé par Fabien et livré le 2026-11-12 — le socle

**Décisions** : le domaine se choisit AU-DESSUS de la page ; le sélecteur est le TITRE (« le titre me
convient ») ; la 3D est mise de côté — aucun bouton pour elle, elle doit seulement rester possible
sans gros changement (idée de Fabien, encore floue : une page qui contient de la 3D allume l'icône
main de l'en-tête, qui suffit à la manipuler) ; toute app a un domaine nommé, même seule, pour
pouvoir lui en adjoindre un autre à la demande (aucune route « créer un domaine » n'existe encore).

**Constat corrigé** : le rattachement d'un modèle à un domaine n'est pas « déclaré nulle part », il se
DÉRIVE — domaine → son schéma (`params_schema`) → ses selects de catalogue
(`param_schema.catalog_choice_keys(app, domain)`). L'À propos montre depuis les modèles de tous les
domaines, groupés par domaine.

**Livré** :
- `navigation.page_domain(request, app)` : le domaine de la page — celui que l'ADRESSE nomme
  (`?domain=<id>` : une adresse par domaine, sans une route de plus dans aucune app ni dans le
  générateur), sinon celui que le COMPTE a retenu (`UserAppSetting`, réglage `domain`), sinon le
  premier déclaré ; une adresse qui en nomme un le retient. Posé au contexte de toute page
  (`page_domain`), `None` pour une app d'un seul domaine ;
- `common/_page_domain.html`, inclus par le socle (`app_modern_base.html`) dans le titre : « App /
  Domaine ▾ », un `<nav>` de LIENS avec `aria-current`, le compte de chaque domaine posé par sa barre
  de progression ;
- `wama-modes.js` : la page MONTRE le domaine choisi par le socle et ne rend plus d'onglets (une page
  servie par un serveur pas encore relancé garde les siens, le temps de la relance) ;
- « Envoyer vers » dit au serveur quel domaine a reçu le fichier (`common:api_page_domain`) : le
  `localStorage` n'est plus lu.

**Livré ensuite, le même soir** : chaque domaine d'une app qui en a plusieurs DÉCLARE ce qu'il fait
(`description`, `app_modes` — six phrases ; garde `tests_domain_declaration`) ; le socle l'affiche sous
le sous-titre de l'app et dans le menu du titre ; l'À propos de la page est celui de SON domaine
(`app_about.about_facts(domain=…)`, `model_publications.app_models(domain=…)` : libellé, phrase,
entrées acceptées, modèles de ce seul domaine). L'Aide n'a rien de propre à un domaine aujourd'hui.

**La Console par domaine, livrée le même soir** : une ligne de journal porte le domaine de l'élément
traité — le squelette de tâche le pose à l'ouverture de chaque tâche (`console_utils.set_line_domain`),
donc toutes les lignes de la tâche le portent, y compris celles que la glu d'une app pousse par son
propre raccourci ; la page d'un domaine ne demande que ses lignes et celles de l'app entière
(`get_console_lines(domain=…)`, `console.js`). Une ligne d'avant ce jour n'a pas de domaine : elle
reste montrée partout. *Corrigé le 2026-12-14 (revérification, question de Fabien « c'est
nom_app.domaine ») : la tâche d'un domaine à routes propres écrivait ses lignes sous sa SURFACE
(`audio_enhancer`), sans domaine — aucune page ne les montrait. Une ligne s'adresse désormais à
l'app et au domaine de sa card (`console_utils.line_address` : `surface_app`, `element_domain`),
pour le squelette, le lot répété et l'ingestion d'une source. De même, les réglages qu'une version
garde sont ceux du schéma du domaine de la card (`revisions.settings_snapshot` lit
`app_modes.element_schema`).*

**Le menu Applications** offre les domaines d'une app qui en a plusieurs, en sous-menu : les liens du
titre, de la même lecture (`navigation.domain_links`) ; le clic sur l'app garde son sens.

**Le compte de l'onglet « File d'attente »** est celui du domaine de la page (`wama:domain-stats`,
`wama-modes.js`) ; le second `#queueCount` de la page de l'anonymizer reste à retirer.

**Retour de Fabien à l'écran, le 2026-11-14 — le sélecteur change de forme** : le titre « App / Domaine ▾ »
était trop long, et il fallait DEUX clics pour changer de domaine. Les domaines sont désormais des
LIENS directs sous le titre (un clic, `_page_domain.html` : un `<nav>`, `aria-current`, ce que fait
chacun au survol), et le titre ne dit plus que l'app. Même jour : le titre, l'icône et le sous-titre
d'une page sont ceux que l'app DÉCLARE (`APP_CATALOG`, lus par le socle) — dix pages les réécrivaient
à la main, plus longs (« Media Anonymizer », « AI Image & Video Generation », « Speech-to-Text
Transcriber ») ; le générateur ne les écrit plus. Décision du même jour : le Studio aura UN NŒUD PAR
DOMAINE (« sinon on complexifie »).

**Reste, dans l'ordre** : ⑥ puis ⑦ de `ROUTE §11 #42` — le nœud du Studio, l'outil de l'assistant et
la grille (`audio_enhancer` en dur), puis le générateur, qui hérite du sélecteur par le socle mais
dont la page générée doit ranger ses volets par domaine. À juger à l'écran par Fabien : la mise en
forme du sélecteur et des sous-menus.

## 3. Le MODE = norme applicative (LA couche d'abstraction ajoutée)
- Chaque app **déclare ses modes** en métadonnée :
  `modes = [{id, label, icône, temps_réel?, entrées:[prompt|fichiers|références|url], sections_réglages:[…], capacités}]`.
- Exemples (d'origine, périmés) : Anonymizer `[yolo, sam3]` · Imager `[prompt, edit, style, (2D→3D)]` ·
  Transcriber/Synthesizer `[normal, temps_réel]`. *(Au 2026-10-31, mesuré dans `app_modes.py` :
  l'anonymizer est la seule app à switch de mode, `[classes, description]` (l.374-380, renommés le
  2026-09-27) ; imager, synthesizer, transcriber, avatarizer déclarent `'modes': []`.)*
- **L'UI se génère depuis ces descriptions** (sélecteur de mode + champs d'entrée + sections de réglages),
  comme `WamaDetails` génère l'inspecteur. **Zéro spécificité hardcodée** au-delà de la description.
- ✅ **Les « sections de réglages » sont tenues — mais pas par une liste sur le mode** (confronté au code le
  2026-10-21, demande de Fabien). Le DOMAINE nomme son schéma (`app_modes`, `params_schema` — absent = le
  schéma principal de l'app) ; le mode est un réglage de ce schéma (`mode_param`, 2026-09-27) ; un réglage
  propre à un mode le dit par son `show_if` sur `mode_param`, et une section de page propre à un mode se
  marque `data-mode-section` (`wama-modes.js`, adopté par l'anonymizer). Les listes `sections_réglages`
  écrites `settings:[…]` sur les modes n'avaient AUCUN lecteur (JS, Python, manifeste, API, tests —
  mesuré) et avaient dérivé : celles de l'enhancer nommaient des COLONNES (`tile_size`,
  `denoising_strength`), pas des params. Retirées (anonymizer le 2026-09-27, enhancer le 2026-10-21,
  `REMOVAL_LEDGER`). Ce qu'un process LIT hors schéma a, lui, son domicile : `ProcessSpec.watched`.
- ✅ **Le domaine est la charnière élément ↔ réglages** (2026-10-21) : sa clé (`app.domaine` —
  `enhancer.audio`, pour un domaine qui déclare un `route_prefix` ; c'était l'app préfixée par ce
  `route_prefix`, `audio_enhancer`, jusqu'au 2026-12-14 — décision D1-D2 de Fabien, `ROUTE §10.6 4.5` :
  le `route_prefix` ne nomme plus que la famille de routes) est la clé de son modèle d'élément au
  registre de détail ; ce qui est STOCKÉ porte l'app, le domaine se lit sur la card ; et le
  domaine d'un élément se DÉRIVE (`element_domain`) : la surface de son modèle, ou — deux domaines sur un
  même modèle, l'imager — le schéma que la spec de détail choisit pour lui. Aucune déclaration par app.
  Depuis le 2026-11-01, la même déclaration retrouve les éléments d'un domaine EN BASE
  (`domain_filter`) : la spec désigne le domaine par la valeur d'un champ (imager :
  `generation_mode`), et les barres de file par onglet s'en déduisent.
- ✅ **La PAGE d'un domaine est faite des pièces communes** (2026-11-01, `ROUTE §11 #42` ②). Les onglets
  viennent de `common/_domain_tabs.html` (`WamaModes.domainTabs`, sans switch de mode : celui d'un domaine
  garde sa propre instance) — un onglet par domaine déclaré, le nombre de ses éléments, le domaine retenu
  par app (`<app>Domain`). Chaque onglet montre ce que la page a rangé sous lui : `.tab-pane[data-domain]`
  (card d'entrée, barre, file) et `[data-domain-settings]` au volet droit ; la bascule émet
  `wama:domain-change`. La barre de progression (`_global_progress.html` avec `app`, `domain`,
  `queue_id`) lit son adresse et sa clé de la déclaration (`queue_context`) et démarre seule : imager et
  enhancer n'ont plus ni onglets ni barre écrits à la main (`REMOVAL_LEDGER R196`).
- ✅ **Un fichier arrivé HORS de sa card rejoint le domaine de sa nature** (2026-11-01, `ROUTE §11 #42` ③) —
  « Envoyer vers », importeurs du gestionnaire de fichiers, outils de l'assistant : `app_modes.arrival_domain`
  (l'extension que l'app déclare, sa nature commune, le premier domaine déclaré qui l'accepte). Un domaine qui
  lit une extension autrement le DÉCLARE (`extension_natures` : le GIF de l'enhancer passe par sa route vidéo).
  La réponse de l'import dit le domaine qui a reçu, et la page de l'app s'ouvre sur lui (« Envoyer vers » le
  retient, `WamaApp.rememberDomain` — la même clé que les onglets). Un envoi qui en remplit plusieurs laisse le
  choix de l'utilisateur intact (`REMOVAL_LEDGER R198`).
  ✅ **Un fichier de LOT envoyé suit la même règle, prolongée** (2026-12-15, `ROUTE §10.6 4.5`) :
  `app_modes.sent_file_domain` — la nature d'abord (`arrival_domain`) ; un format de lot
  (`batch_parsers.batch_file_refusal`) qu'aucun domaine ne prend en fichier est un lot de SAISIES, qui
  naît dans le premier domaine prenant une saisie (un fichier de prompts envoyé à l'imager : domaine
  image). La réponse de l'import l'annonce quand l'importeur ne dit pas lui-même le domaine qu'il a
  créé, et les gestes nocturnes « Envoyer vers » choisissent leur témoin par elle.
  ✅ **C'est la CARD du domaine qui dit où va le fichier** (2026-12-15, relevé à la revérification) :
  `arrival_domain` lisait l'`accepts` du domaine, une seconde déclaration ; elle lit désormais les ports
  de travail de sa card (`app_registry.card_work_natures`, sur `card_input_ports` — la lecture que la
  card elle-même rend). Le document que prennent le `work_text` du synthesizer et celui du composer (le
  texte à dire, les paroles) n'était pas dans leur `accepts` : un texte envoyé y est désormais le texte
  d'UNE card, et l'importeur du synthesizer ne devine plus de lot par le contenu (`REMOVAL_LEDGER R297`).
- **Sources d'une entrée fichier = upload OU MÉDIATHÈQUE (déjà en place, composé auto)** : brique commune
  **`MediaPicker`** (`common/js/media-picker.js` + endpoint `media_library:api_list`) ouvre une modale
  filtrée par `asset_type` et renvoie un **`File`** (drop-in de l'upload). Déjà consommée par imager/
  synthesizer/composer/avatarizer. `WamaModes` ajoute **automatiquement** un bouton « médiathèque » sur
  tout champ fichier (filtré par son `accept`). Zéro code par app. (3ᵉ source : `url`.) Ex. style
  transfert : image de référence = upload **ou** médiathèque.
- **Faire évoluer une app = décrire un mode** (ex. Imager 2D→3D) sans code UI neuf. (2D→3D : mode si la
  sortie 3D peut être décrite + un visualiseur 3D ; sinon nouvelle app — à trancher, cf. `MEDIA`/3D.)

## 4. Clic sur la card « nouveau » → modale + inspecteur EN SYNC
- Clic → card **orange** (config) ; **modale** + **inspecteur** (volet droit GLOBAL) affichent **les mêmes
  infos** (mode **simple/avancé cohérent**).
- Contenu **généré depuis le mode** : switch de mode + entrées (prompt/fichiers/références/url selon le
  mode) + réglages (modèle, options, format de sortie) en **sections distinctes**. Modale = config
  focalisée (mobile-friendly) ; inspecteur = miroir desktop ; les deux **éditent, synchronisés**.

## 5. Temps réel = un MODE (pas un onglet)

> ⚠ **SUPERSEDED — tranché AUTREMENT dans le code commun (confirmé Fabien 2026-07-25)** : le temps
> réel n'est PAS un mode ; c'est une **affordance de la card d'entrée** (`show_live` de
> `_new_item_card`, Speak transcriber). *(Corrigé le 2026-10-31 : c'est le port « En direct » de la
> card d'entrée v4, déclaré par la capacité d'app `has_live_input` depuis le 2026-09-28 —
> `app_registry.app_has_live_input`, ex-`show_live`, retiré.)* Cf. `REMOVAL_LEDGER F6` + `TRANSCRIBER_REFERENCE_AUDIT §1`.
> Le P4 du plan ci-dessous est donc caduc. Section conservée comme historique du raisonnement.
- Devient le **mode « temps réel »** d'une app qui le déclare → intégré au switch, **généré par
  description**, homogène. Card **unitaire**.
- Flux : `entrée (prompt / bouton Speak) → réglages ↔ preview live → [Ajouter à la file]`.
  Sous-états : **test** (preview seul, pour régler) → **ajout file** (devient card normale).
- Synthesizer (prompt→réglages↔preview→file) · Transcriber (Speak→preview→file).

## Ce qu'on RÉUTILISE (on ne réinvente rien)
Card formalism (`CARD_DESIGN.md`) · inspecteur **global** (§22) · `WamaDetails` (description→UI) ·
capacités d'app · **switches de mode existants** (anonymizer yolo/sam3, imager — *au 2026-10-31 :
anonymizer `[classes, description]` seul*) · **temps réel existant**
(Speak) · batch + manipulation directe · contrat backend. **Ajout unique = la couche MODE** (schéma
déclaratif + générateur d'UI `WamaModes`).

## Plan d'implémentation (importance × déblocage × difficulté)

| Phase | Quoi | Ordre / pourquoi | Difficulté |
|-------|------|------------------|------------|
| **0** ✅ | Fondations (CARD_DESIGN, inspecteur global, WamaDetails, capacités, contrat backend) | posées | — |
| **P1** ✅ | Schéma `app_metadata.modes` (`common/utils/app_modes.py`) + générateur commun `WamaModes` (`wama-modes.js`, étend WamaDetails) — **fait et câblé** (imager, composer, studio, endpoint `/common/api/app-modes/<app>/`) ; vérifié 2026-07-09, corrige le retard de ce doc sur le code | **débloque P2-P6** ; déclaratif | moyenne, risque faible |
| **P2** ✅ | File unique + card « nouveau » persistante + code couleur — **fait et généralisé** : briques `common/_new_item_card.html` + `common/_queue_entry.html`, **10 files sur 10** (relevé 2026-09-09 — le converter, dernier hors brique, l'a adoptée ce jour. ⚠ Le « 9 sur 9 » du 27/08 n'était pas faux, il était MAL DÉNOMBRÉ : le converter était exclu du parc par une exemption du critère `queue_entry`, retirée le 09/09 — un dénominateur qui écarte le seul cas non conforme affiche toujours 100 %). Reste le **compteur sur l'onglet** — 🔄 *au 2026-10-31 : posé par `app_modern_base.html:124` (`#queueCount`) quand la vue passe `queue_count`, 7/10 (manquent converter, imager, avatarizer)*. ⚠ *Depuis le 2026-09-30, la card d'entrée des 10 apps est `common/_new_item_card_v4.html` ; la v3 (`_new_item_card.html`) ne sert plus que la médiathèque (`_new_item_card_library.html`)* | gain UX immédiat | — |
| **P3 — cœur** | Config générée par mode (modale ↔ inspecteur en sync, sections distinctes, simple/avancé) — 🔄 *au 2026-10-31 (mesuré) : la modale ⚙ est générée du schéma dans les 10 apps (`WamaParams.settingsModal`, un appel dans le JS de chacune), le mode est un réglage de ce schéma (`app_modes.mode_param`) ; la synchronisation modale ↔ volet n'a pas été vérifiée au navigateur, la section Entrée de la modale reste ⏳ (`CARD_DESIGN §11.10`, exigence 4)* | file pilotée par description | moyenne-haute |
| **P4** | Temps réel = mode (migrer Speak transcriber/synthesizer) | homogénéise, -1 surface | moyenne |
| **P5** | Détails card (concis↔étendu, drag/batch, filtre/tri, mosaïque) — cf. CARD_DESIGN | confort, incrémental | variable |
| **P6 — payoff** | Évolutivité par description (prouver : ajouter un mode, ex. Imager 2D→3D) | la promesse réalisée | faible une fois P1-3 |

**Prérequis transverse (tôt, P1-P2)** : **séparer le volet droit du filemanager** (roadmap) → l'inspecteur
vit dans le volet droit GLOBAL, pas embarqué dans le filemanager.

## 7. Horizon : une app = un MANIFESTE (auto-génération sur description)

Culmination de toutes les briques métadonnée-driven : **déclarer une app = remplir des schémas**, la couche
commune **génère** l'UI, la file, l'inspecteur, l'API outil, les tests.

| Préoccupation | Déclaratif via | Génère |
|---|---|---|
| Domaines / modes / entrées | `app_modes.py` (P1) | onglets + switch + champs (WamaModes) |
| Réglages par mode | `param_schema.py` (à brancher) | inspecteur + modale |
| Inspecteur | `WamaDetails` | volet droit |
| Backend (cycle de vie + deps) | `BaseModelBackend` | load/unload + install libs |
| Card / file | CARD_DESIGN → brique commune | queue + cards |
| Exposition assistant | `tool_api` | outil chat |
| Tests | charpente nocturne | scénarios |

→ **Code app-spécifique restant = `process()` (l'inférence)** + (voir ci-dessous) les **pages d'édition
dédiées**. L'assistant IA pourra **générer le manifeste depuis une description** (« app qui fait X »),
la prospection trouve le modèle → l'app **se génère** (auto-génération sur description, sans hardcoding).

### ⚠️ Garde-fou (Fabien) : les PAGES D'ÉDITION dédiées ne se réduisent PAS au manifeste
Certaines apps ont une **surface de « deep work »** app-spécifique, qui s'ajoutera progressivement :
- Transcriber : **correction manuelle assistée IA** (fait). Anonymizer/Imager : dessin de masque / inpaint.
  Avatarizer : timeline lip-sync. 3D (futur) : visualiseur/éditeur.
- **Mais bâties sur briques communes** (le transcriber a extrait `WamaInspector`, lecteur audio, onde,
  garde clavier, timecode) → seule la **logique d'édition vraiment spécifique** est bespoke.
- **Intégrées au manifeste comme CAPACITÉ** : `capabilities.edit_page = {route, label, icon}` → la couche
  commune affiche un **bouton « Éditer » générique** (card/inspecteur) quand déclaré. Le manifeste déclare
  l'EXISTENCE + le point d'entrée ; l'app fournit la page.

→ **Modèle affiné** : *code app-spécifique = `process()` + pages d'édition dédiées (déclarées en capacité,
sur briques communes)* ; tout le reste se génère.

## 5bis. Cartographie domaines → modes → SOURCE VIVANTE : `wama/common/utils/app_modes.py`

> **Table supprimée le 2026-08-27** — elle contredisait le §2bis du même document : les modes
> qu'elle prêtait à imager/avatarizer/reader/composer ont été **purgés** le 2026-08-23
> (`app_modes.py` les déclare `'modes': []`, avec le pourquoi commenté ligne à ligne — « quatre
> ancres qui n'existent plus dans le DOM », « backend/langue sont des PARAMS, pas des modes »).
> **Lire la déclaration, pas une copie.** Seule information sans source machine, conservée :
> l'axe *Workflow → méta-app* — synthesizer/transcriber sont pipeline-ready ; ~~le pipeline de
> l'avatarizer (TTS→lip-sync) **est** la méta-app (studio), pas un mode.~~ **Corrigé le 2026-09-15** :
> cette phrase contredisait §2bis (lignes 93-100, validé par Fabien le 2026-08-28) — TTS→lip-sync est
> un WORKFLOW DÉRIVÉ dans l'avatarizer (pas un mode, pas une composition studio obligatoire).
>
> ⚠ Tension ouverte (relevée 27/08, non tranchée) : `app_modes.py` déclare encore un mode
> `realtime` pour synthesizer/transcriber alors que §5 le requalifie en **affordance
> `show_live`** de la card d'entrée — deux sections ne peuvent pas avoir raison ensemble ;
> à trancher avec Fabien avant tout code qui s'appuierait sur l'un ou l'autre.
> ✅ **TRANCHÉ le 2026-08-30 (Fabien, 2ᵉ confirmation — cohérente avec sa décision du 25/07)** :
> pas de mode temps réel ; **modalité de la card d'entrée, gérée via la PREVIEW « during »**
> (on active, on parle, le résultat défile dans la preview de la card — zone un peu plus haute,
> quelques infos de contexte ; zéro surface dédiée). Détail = `CARD_DESIGN.md §11.8` exigence 6.
> Les modes `realtime` de synthesizer/transcriber (identiques à leurs `normal`, consommés par
> AUCUNE UI — mesuré) sont RETIRÉS d'`app_modes.py` le même jour, leurs `inputs` remontés au
> domaine. Cette tension n'existe plus : la déclaration et §5 disent désormais la même chose.

**Lecture** : axe **domaine (onglet)** = Imager/Enhancer/Anonymizer (multi-domaine) uniquement ; axe
**temps réel** ~~(mode) = Synthesizer/Transcriber/Avatarizer~~ = un PORT de la card (transcriber,
`has_live_input`), pas un mode *(corrigé le 2026-10-31 — cf. le ✅ du 2026-08-30 ci-dessus)* ; axe **pipeline/standalone** = transversal
(via tool_api) = le **workflow méta-app**, à NE PAS modéliser en domaine. → valide les **3 axes distincts**
(domaine / mode / workflow).
*Précisé le 2026-09-15 → `WAMA_APP_GENERATION_ROUTE.md §10.6`* : le « workflow » = les process
`optional` du **pipeline porté par la card** (ex. diarisation/résumé/cohérence du transcriber, TTS de
l'avatarizer) — toujours pas un domaine ni un mode.

## 5ter. Promotion fille ↔ mère des réglages (décidé 2026-08-25 — venu du monde Data, bénéfice COMMUN) ✅ Médias (2026-10-03) · ⏳ Data

> Origine : l'UI du monde Data (`WAMA_DATA_WORLD.md §11.8 ③`) — transposer le « trip de référence »
> de BIND_GUI **sans créer de card marquée**. Le mécanisme vaut pour TOUTES les files, Médias compris
> (régler une card, puis appliquer au batch).

> ✅ **CONSTRUIT le 2026-10-03 (chantier pipeline, P5 — 5.3)** : la mère RETIENT une référence
> (`BatchSettings`, `common/services/batch_settings.py` — sa ⚙ la pose, une promotion la
> remplace), **↓** sur la card mère (`batch_realign`, désactivé et parlant tant qu'il n'y a pas de
> référence), **« Promouvoir ses réglages au lot »** dans le menu « … » d'une fille
> (`batch_promote`). Les trois gestes écrivent par le chemin de la ⚙ de lot. Charge utile
> déclarée (`make_batch_views(promote_payload=)`, défaut = le schéma de l'app) : le cas Data et
> son garde-fou restent à déclarer. Détail et restes : `ROUTE §10.6` point 5, bloc 5.3.

> ✅ **Corrigé le 2026-12-09 — depuis la ⚙ d'une ÉTAPE, le geste se borne à ses réglages** (Fabien :
> *« c'est uniquement les réglages du sous-process qui doivent être réalignés sur tout le lot »*). Le
> bloc « Alignement du lot » de la modale d'une étape (`processFocus`) ne postait que sa portée :
> « faire de ses réglages la référence » et « réaligner » reposaient TOUS les réglages de la card. Il
> poste désormais `only` = les réglages de l'étape (`wama-params.js` `batchAlignment`) ; `batch_promote`
> et `batch_realign` n'écrivent qu'eux, et la référence du lot garde le reste
> (`batch_views._only`). Gardes : `tests_batch_views.OwnValuesOfTheChildrenTest`,
> `tests_cap_from_js.TheBatchSaysWhatEachChildKeepsTest`. ⚠ Le lot n'a pas de ⚙ par étape (sa bande
> « Étapes du lot » n'offre que ▶) : le geste d'étape vit sur la ⚙ d'étape d'une FILLE.

> ⏳ **L'ordre dans lequel le ▶ du lot joue ses cards** (décidé par Fabien le 2026-12-13) :
> l'ORDONNANCEUR DE LOT, `WAMA_APP_GENERATION_ROUTE §10.6` 4.5. Côté file : le choix séquentiel /
> optimisé (« auto » par défaut, l'optimisé appliqué d'office au-delà du seuil, défait en un clic,
> grisé quand aucun modèle n'est partagé) et le résumé du plan à côté du ▶ du lot, dans la bande et
> le volet ; un message dans l'état de chaque card et du lot (« En attente dans le lot : cycle de
> lot 2 sur 3 — Whisper, cards 2 à 5 ») ; l'aperçu rafraîchi à chaque fin d'étape. Le choix est un
> geste de lancement, pas un réglage : il ne va pas dans la ⚙ du lot.
> ✅ *Construit le 2026-12-24 (marche 6 de l'ordonnanceur, `ROUTE §10.6` 4.5, blocs « Marche (6) »
> et « Reste de la marche 6 ») : la ligne d'ordre sous la card mère et sa bascule, le menu accolé au
> ▶ du lot, le même ordre et la même bascule redits dans le VOLET du lot sélectionné, et l'aperçu
> d'une card qui avance à chaque fin d'étape. Le ⏳ de tête vaut encore pour le « grisé quand aucun
> modèle n'est partagé » : le menu offre toujours ses trois modes (`batch_plan.mode_choices` ne
> rend aucun choix grisé).*

- **Existant (rappel)** : les paramètres de la card mère s'appliquent à toutes les filles, SAUF si
  un paramètre a été modifié individuellement sur une fille (l'override la détache).
  ⚠ **Trou MESURÉ le 2026-10-18 (portage du front du synthesizer)** : la modale de lot COMMUNE
  (`WamaParams.settingsModal`, `context: 'batch'`) reposte TOUTES ses valeurs. Elle se pré-remplit
  de ce que les filles PARTAGENT (`WamaInspector.sharedGearValues`) ; un réglage où elles
  DIVERGENT s'y affiche donc à son défaut — et l'enregistrement l'écrase sur toutes. « — inchangé
  — », que la docstring de `sharedGearValues` annonce, n'existe que pour le format de sortie du
  converter (son résolveur d'options, `wama-params.js:934-953`). ⏳ Chantier commun : rendre
  « inchangé » tout réglage absent de l'intersection, et ne pas le poster — vaut pour toutes les
  apps et le générateur ; c'est ce qui permettra d'ouvrir au contexte `batch` un réglage qui
  diverge souvent (les pauses `sentence_pause` / `clause_pause` du synthesizer).
  ✅ **Livré le 2026-11-03** (vécu par Fabien : changer la qualité d'un lot de 12 morceaux a remis la
  durée du premier sur les douze). `WamaParams.fillFromBatch` à l'ouverture des dix modales et dans
  le générateur : ce que les filles partagent s'affiche ; le reste est TENU (`holdField`) — une note
  le dit, `read` ne le rend pas — jusqu'à un GESTE sur sa ligne (`isGesture`), qui vaut alors pour
  tout le lot. Un profil ou « ↺ Par défaut » (`apply`) le rend aussi : les gestes globaux écrasent
  toujours (`ROADMAP §23.2quater`), seul change ce qui n'était le geste de personne. Le volet qui
  inspecte une card mère fait de même (`panel.holdDivergences`) : y toucher un curseur reposait tout
  le volet sur les filles. La référence du lot s'AJOUTE à chaque ⚙ (`batch_update`) : un réglage où
  les filles divergent reste hors d'elle, « réaligner » ne l'écrase pas. La même marque sert au port
  qui tient plusieurs fichiers (`default_from`, `CARD_DESIGN §11.11 G`). Gardes :
  `tests_batch_modal_divergence`, `tests_batch_views`, `tests_item_settings_contract`.
  ⏳ Non joué au navigateur (tâches GPU de Fabien en cours). ⏳ Reste : ouvrir les pauses du
  synthesizer au contexte `batch`, décision à part.
  ✅ **2026-11-05 — les VALEURS PROPRES d'une fille** (Fabien : « il faut faire en sorte que d'autres
  réglages issus de caractéristiques ne soient pas écrasés par le report des réglages de la card
  mère », et « appliquer un prompt depuis la card mère »). Mesuré avant : la ⚙ tenait les lignes
  divergentes, mais « réaligner » et la promotion reposaient tout — la durée qu'une fille tire de
  son cover écrasée par celle de sa sœur. Une fille garde ce qui lui est PROPRE, sans rien
  estampiller en base (`batch_settings.own_settings`, relu à chaque geste) :
  - **liée à son ENTRÉE** — tirée de son fichier (`Param.default_from` : la durée d'un cover, les
    pages sans texte d'un PDF ; la fille le confirme en portant l'entrée qui propose la valeur,
    `batch_identity.entry_file` → `inputs_by_port` → `input_proposals`, la lecture de la naissance),
    ou entrée elle-même (son port de consigne, `input_settings` : le prompt du composer, ouvert au
    contexte `batch` ce jour-là) ;
  - **réglée à la main** — sa valeur diffère de la référence du lot.
  **Le choix se fait LIGNE PAR LIGNE** (décision de Fabien, plutôt qu'un menu global à trois modes
  qui ne sait pas « appliquer le prompt, garder les durées ») : sous une ligne concernée, la ⚙ du
  lot et le volet d'une mère disent « S'appliquera à N cards · M gardent leur valeur (… liées à leur
  entrée, … réglées à la main) — **Remplacer aussi** » (`WamaParams.bindBatchOwn`, lecture
  `common:api_batch_own_settings`) ; le choix voyage avec les réglages (`replace_own`, lu par
  `make_batch_views._gesture`). Par défaut la ⚙ garde tout ce qui est propre.
  **« Réaligner » et « Faire de ses réglages la référence » vivent à CÔTÉ DES RÉGLAGES** (Fabien :
  « ne pas disperser les choses ») — un bloc « Alignement du lot » dans la ⚙ et le volet de la mère
  (réaligner) et d'une fille (promouvoir), `WamaParams.batchAlignment` ; ils quittent le menu « … ».
  Leur PORTÉE se choisit : garder les valeurs propres / **remplacer celles faites à la main, garder
  celles liées à l'entrée (défaut)** / tout remplacer (`batch_settings.SCOPES`). Gardes :
  `tests_batch_views.OwnValuesOfTheChildrenTest` (vrai lot du composer : deux covers et une
  chanson, ⚙, ligne « remplacer aussi », prompt appliqué, trois portées de « réaligner »,
  promotion, lecture de la page), `tests_cap_from_js.TheBatchSaysWhatEachChildKeepsTest` (V8 : la
  note, `read` qui porte le choix, le bloc d'alignement et sa contre-épreuve sans route).
  ⏳ Non joué au navigateur. ⏳ Les réglages ÉCRITS par un process (les paroles écoutées du
  composer, `process_runs.settle_setting`) sont au seul contexte de l'élément : le jour où l'un
  entre au lot, il est à ranger parmi les valeurs liées à l'entrée.
  ⚠ **Trou MESURÉ le 2026-11-17** (Fabien : « on avait fait un chantier pour gérer ça et
  permettre d'aligner les cards filles par ligne de réglage mais je ne le vois pas dans le
  composer […] le fonctionnement n'est pas complètement aligné »). Joué au navigateur sur un lot
  témoin du composer (compte de test) : la ⚙ du lot DIT bien « 1 garde sa valeur (réglée à la
  main) · Remplacer aussi » et porte le bloc d'alignement ; la route répond juste sur le lot réel
  904 (la durée, liée à l'entrée des 7 cards). Mais deux choses le rendaient invisible ou inopérant :
  (1) une note n'apparaît que sous une ligne où une fille garde une valeur propre, et ces lignes
  vivent souvent dans une section de process REPLIÉE — rien sur son en-tête ne le signale ⏳ ;
  (2) **l'ENREGISTREMENT du volet était écrit par chaque app** (dix versions) — celles du composer
  et de l'avatarizer postaient TOUT le schéma (`postPanel`) : « Remplacer aussi » choisi au volet
  de la mère était ignoré, une ligne où les filles divergent partait avec la valeur affichée.
  Les pièces étaient au commun, le CHEMIN ne l'était pas. ✅ **Porté le 2026-11-17** : l'envoi d'un
  élément et d'un lot est COMMUN (`WamaInspector.initFromSchema` : `saveItem` / `saveBatch` par
  défaut, exposés sur l'API) — la lecture du volet (`panel.read` : lignes tenues hors de l'envoi,
  `replace_own`) vers les routes que la file DÉCLARE (`data-settings-url` de l'entrée de file,
  `_queue_entry.html`, et de son jumeau `queue-actions.js::unwrapBatch` ; `data-batch-update-url`
  de la card mère, `_batch_card.html`) ; l'élément est redessiné (`WamaApp.fetchCard`), le lot
  recharge la page. Composer et avatarizer n'écrivent plus rien ; les jumelles générées, qui ne
  passaient AUCUN envoi (volet sans enregistrement), en héritent. ✅ **2026-11-18, sept apps de plus
  ramenées** (anonymizer, describer, enhancer, imager, reader, synthesizer, transcriber) — mesuré en
  les lisant : l'enhancer attendait un FormData que l'inspecteur ne passe jamais (requête VIDE, rien
  enregistré) et aucun de ses deux domaines n'enregistrait un lot ; le synthesizer non plus. Le
  lot n'est plus rechargé : ses filles sont redemandées au serveur (le transcriber enregistre au
  geste — `autoSave` — et l'aurait rechargé à chaque réglage). L'adresse d'un élément est lue de
  `queue_context` (`served_route('update')`, toutes les orthographes derrière le préfixe du domaine :
  `audio_update` de l'enhancer, que la dérivation `update_settings` manquait) ; garde générique
  `tests_queue_delete_contract…test_every_queue_says_where_an_element_is_saved`. ✅ **2026-11-19,
  le converter, dernier** (Fabien : « le converter doit passer par le commun ») : son volet ET sa ⚙
  postent la lecture commune à plat. Mesuré avant le portage, sur la voie à plat : un choix vide,
  un nombre vidé ne s'enregistraient pas, et la ⚙ de LOT écrivait le `gif_fps` d'une vidéo sur des
  images ; le blob `options_json` de l'ancien envoi, lui, écartait TOUTE valeur vide (rotation
  « Aucune », miroir décoché : jamais enregistrés). Deux règles portées : ce qui sort de la NATURE
  de l'élément n'est pas écrit (`param_schema.settings_outside_nature`, lu par
  `read_settings_payload` — une condition qui ne lit que des porteurs cachés ; un réglage caché par
  un CHOIX visible reste à l'élément), et « vide » est un choix là où l'app le déclare (le
  mécanisme existant, `empty_is_value` : toutes les colonnes de réglage du converter). Le curseur
  de qualité n'est plus défait par les champs repostés inchangés (un réglage CHANGÉ prime). Gardes :
  `converter.tests.PanelSavesTheFlatSettingsTest`, `tests_batch_views.SettingsPayloadTest`.
  ✅ **2026-12-12, le DÉCLENCHEUR aussi** (Fabien : « quand je règle la qualité […] dans le volet
  droit d'une card sélectionnée ou du lot, quand je recharge la page, le réglage est perdu »).
  L'envoi était commun, son déclencheur restait une OPTION (`autoSave`) que seuls le transcriber
  et l'anonymizer passaient : mesuré au navigateur sur le reader (card #69 du compte de test), le
  curseur bougeait et AUCUN POST ne partait — huit apps et leurs jumelles montraient un volet
  modifiable qui n'enregistrait rien. `initFromSchema` enregistre désormais au geste PAR DÉFAUT
  (`autoSave: false` pour s'en dispenser ; gestes réels seulement, `isTrusted`, inchangé). Rejoué
  au navigateur : transcriber #214 et reader #69, 100 en base et au volet après rechargement.
  Au transcriber et au reader, la qualité n'était de plus pas une colonne de la card (`c8889337c`,
  2026-12-10 ; ce que la route en écrit est MESURÉ depuis le 12/12, `ItemSettingsRouteContractTest`). Garde : `tests_cap_from_js.InspectorSavesThroughTheCommonPathTest
  .test_a_real_gesture_on_the_panel_saves_without_the_app_asking` (contre-épreuve : rouge quand
  l'enregistrement redevient optionnel). ⏳ Non rejoué au navigateur : le volet d'un LOT (même
  déclencheur, envoi `saveBatch` déjà gardé).
  ⏳ **Trou du GÉNÉRATEUR, relevé à la revérification du même jour** (Fabien : « il faut s'occuper
  du générateur pour ne pas laisser de piège ou trou ») : une jumelle perd TOUTE la lecture des
  réglages postés que sa source déclare en ARGUMENT de ses fabriques — `empty_is_value` (reader,
  enhancer, anonymizer, converter), `item_empty_is_value` (transcriber, composer, converter),
  `list_settings` (anonymizer). Une première réparation (le manifeste les porte, `views_gen` les
  réémet en arguments) a été RETIRÉE avant commit : elle recopiait des noms de réglages dans le
  module généré, ce que la route interdit (`tests_codegen_lot.CheminDeLotTest.
  test_setting_names_are_read_never_copied` — une liste figée dérive au premier réglage ajouté).
  La forme qui la respecte : la propriété se DÉCLARE au schéma (le `Param`), que la jumelle reçoit
  par son `params.py` et que les fabriques lisent à l'exécution — à proposer à Fabien (six apps à
  porter pour le vide). ✅ **Soldé le 2026-11-25 autrement, sans rien déclarer** (décision de
  Fabien : « quand le choix est sur auto ou que la qualité est inchangée, c'est un choix… mais ce
  n'est pas vide ») : mesurées, les listes mélangeaient trois cas. Un choix qui ne change rien a sa
  vraie valeur, comme dans les huit autres apps (`none` / `original` / `auto`,
  `param_schema.neutral_choices` : six choix du converter, l'agrandissement commun de l'imager,
  le format « Automatique ») ; un texte vidé est vidé et un nombre sans défaut n'est plus réglé, par
  le TYPE (`param_schema.emptied_values`, lu par `read_settings_payload`, le volet et la
  naissance). Les six listes sont retirées (`R248`) : la jumelle n'a plus rien à porter. Un vide
  qui n'est pas une valeur reste « ne pas toucher » (un choix dynamique, la ⚙ d'un lot). Gardes :
  `tests_item_settings_contract.EmptyAndNeutralSettingsTest`, `tests_batch_views.SettingsPayloadTest`.
  `list_settings`, lui, est retiré le 2026-12-03 (`R277`) : les classes à flouter sont au schéma, leur
  type `multiselect` le dit (`read_settings_payload`). La règle de nature, au commun, vaut déjà pour les jumelles. La liste, qui ne peut que baisser (vide depuis), est
  `tests_cap_from_js.OWN_PANEL_SAVE` ; une jumelle de bac à sable n'y est pas jugée (copie figée,
  hors dépôt, régénérée à part — `app_sandbox substitute`). Gardes : `tests_cap_from_js.InspectorSavesThroughTheCommonPathTest` (V8),
  `…EveryPanelSavesThroughTheCommonPathTest`,
  `tests_queue_delete_contract.EnrobageUnitaireJumeauTest`, `tests_batch_views.BatchCardReferenceRenderTest`.
  ✅ Même jour : le jeton du formulaire n'entre plus dans la référence du lot (2 lignes sur 3 le
  portaient — `batch_views.TRANSPORT_FIELDS`, `58fb87637`).
  ↔ **La même forme sert la SURCHARGE d'un pipeline imbriqué du Studio** (2026-11-06) : le
  pipeline référencé est la référence, le nœud `pipeline` la fille — il ne garde que ses valeurs
  propres, reprises ligne par ligne ou toutes (`ROUTE §10.6` 3.1, marche 3).
- **À ajouter — deux gestes symétriques** :
  - **↑ promouvoir** : depuis une card fille, faire remonter SES réglages à la mère, qui les
    applique à tout le batch ;
  - **↓ réaligner** : depuis la mère, réaligner toutes les filles (effacer les overrides).
  - ✅ Livrés le 2026-10-03 (`batch_promote` / `batch_realign`). **Où ils vivent depuis le
    2026-11-02** (décision de Fabien : « la gestion de l'alignement des réglages devrait se gérer
    dans la modale des paramètres ou dans le menu complémentaire "…" ») : dans le menu « … » — « Faire
    de ses réglages la référence du lot » sur une fille, « Réaligner toutes les cards sur la
    référence » sur la mère, qui dit quoi faire quand le lot n'a pas de référence. Le bouton ↓ de la
    barre d'actions de la mère est retiré (grisé sans référence, il prenait la place d'un geste
    fréquent) ; la ⚙ du lot règle toutes ses cards et devient la référence. L'assistant les fait
    par `update_batch_settings` (`settings` / `promote_from` / `realign`).
- **Conséquences** : n'importe quelle card peut servir de référence ; on peut régler PLUSIEURS
  filles en parallèle (comparaison A/B) puis promouvoir la gagnante.
- ⚠ **Charge utile DÉCLARÉE, pas codée en dur** : monde Médias = le dict de paramètres ; monde
  Data = le **protocole** accumulé sur la card (`WAMA_DATA_WORLD §9undecies`), qui subsume les
  paramètres. Même geste, deux payloads — une capacité d'app, pas deux mécanismes.
  *Précisé le 2026-09-15 → ROUTE §10.6 point 5.3* : la charge utile promue EST le pipeline de la card
  (Médias : ses réglages ; Data : son protocole) — les deux payloads sont deux cas du même objet.
- ⚠ **Garde-fou à la promotion (Data)** : promouvoir exige que chaque fille porte les données
  requises (entrées typées de la fonction ⊆ ∩ des catalogues des filles) — et le refus **dit
  quelle fille manque de quoi**, jamais un grisage muet.

## 5quater. Organiser la file au-delà d'un lot — la FAMILLE d'une card (question du 2026-11-19, décidée, livrée le 2026-11-23) ✅

> Née des cards de pistes séparées du composer (`PROSPECTION_PIPELINE §Cohérence des cards de
> pistes`) : la séparation enveloppe l'originale dans un lot (ligne 0) et y ajoute une card par
> piste (lignes 1 à N, `derived_from`). Rien n'est décidé ; à rediscuter avec Fabien, puis au
> concile de WAMA. Les points 2 (nom d'une card piste) et 4 (cards de pistes disparues) des
> décisions du même jour en dépendent.

**Le parallèle avec le Transcriber** (Fabien) : on y pose un audio et son verbatim, puis on lance
tous les modèles dessus — pour l'accord entre modèles et pour l'évaluation. Le composer retrouve une
situation voisine : séparer un audio d'entrée, c'est vouloir que quelque chose porte cet audio
COMPLET, avec son aperçu et son pipeline, au-dessus de ses pistes.

**Ce que Fabien en dit** :
- la card mère portant l'audio d'entrée et tout son pipeline deviendrait-elle incohérente avec les
  « Étapes du lot » (le ▶ d'une étape sur toutes les filles, livré le 2026-11-18, `fdfaac171`) ?
- il préfère que la **card mère garde son apparence actuelle, SANS aperçu** : plus facilement
  identifiable, elle doit se distinguer pour ne pas rendre les choses confuses ;
- la **card de référence** à la BIND (un trip de référence dans une sélection) : en l'écrivant, il
  constate que WAMA la gère déjà de façon universelle — un fichier source unique vers lequel des
  cards pointent sans recopie. ↔ Déjà tranché en ce sens : §5ter transpose le « trip de référence »
  de BIND_GUI *sans créer de card marquée* ;
- **deux pistes à explorer ou à rejeter**, qui compliquent l'imbrication mais offrent de la
  flexibilité :
  1. des **dossiers dans les files** (comme un chutier en audiovisuel), regroupant cards et lots,
     éventuellement imbriqués — *« est-ce réellement utile, nécessaire ? »* ;
  2. une **card fille porteuse de sous-cards filles** — la card #1632 (l'audio source) porterait les
     cards de ses pistes séparées.

**Suite du même jour.** Proposé, et accepté dans son principe par Fabien : AFFICHER les cards
dérivées rangées sous leur card source, repliables, sans changer le comportement d'un lot. Son
objection : un morceau seul séparé montrerait UN lot à UNE fille visible qui porte ses pistes —
*« une légère incohérence »* ; ne serait-ce pas à la card source d'appliquer une étape à SES pistes
(depuis la mère : toutes les cards ; depuis la source : ses pistes) ? Mesuré : la cause unique est
l'ENVELOPPEMENT d'une source seule dans un lot neuf (`derived_cards.py:94-97`, `wrap_in_batch`) ;
la card mère montre l'UNION des étapes qui ont lieu sur au moins une fille
(`wama_actions.batch_process_rows`) et son ▶ joue le ▶ de chaque fille (`process_views.start_on_batch`,
qui prend déjà une LISTE d'éléments).

**Avis du concile (2026-11-19, quatre agents, une décision en relecture croisée)** — trois sur
quatre pour **B** : la FAMILLE (source + dérivées) est une VUE calculée sur `derived_from`, pas une
entité ; la séparation n'enveloppe plus une source SEULE dans un lot (une source déjà dans un lot de
l'utilisateur y range ses pistes comme aujourd'hui) ; le ▶ de la source porte sur ses seules
dérivées, celui de la mère sur tout le lot. Ordre proposé : (1) ne plus envelopper une source seule,
après un audit de ce qui suppose qu'une dérivée est toujours dans un lot ; (2) l'affichage imbriqué ;
(3) le ▶ de portée famille (`start_on_batch` sur les dérivées) ; (4) référence de réglages,
« Réaligner » et export ZIP pour une famille hors lot. Le quatrième agent préfère **A** (garder
l'enveloppement) : B redéfinit quatre mécanismes pour une gêne visuelle. Deux réserves à garder
quelle que soit l'option : les deux ▶ voisins doivent se DISTINGUER (icône, libellé « ▶ pistes » /
« ▶ lot »), et l'affichage s'arrête à deux niveaux (une dérivée de dérivée se compte, ne s'imbrique
pas). **Dossiers / chutiers (C) : rejetés à l'unanimité** — un besoin de rangement se traiterait en
VUE de la file (filtre, onglet), pas en structure. ~~⏳ Décision de Fabien.~~

✅ **Décidé par Fabien le 2026-11-19, livré le 2026-11-23 — l'option B.** *« OK, la proposition me
semble bien. Pour 1, ok, mais je pense qu'il faut garder la possibilité de relancer les sous-process
depuis la card d'origine pour la génération des partitions par exemple. Dans le même temps, ça
simplifie le nommage des pistes séparées pour les identifier par instrument. »*

**Ce que l'audit demandé par le concile a répondu** (« ce qui suppose qu'une dérivée est toujours
dans un lot ») : TOUTE card est dans un lot — une card seule est un lot d'un
(`batch_common.auto_wrap_orphans`, appelé par chaque file), et l'entrée de file EST le lot
(`_queue_entry.html`). Une piste hors lot aurait été enveloppée seule au premier affichage. Le point
(1) tel qu'écrit (« ne plus envelopper ») ne suffisait donc pas : il fallait dire où vivent les
pistes. Réponse : **dans un lot à elles**.

- **La donnée** — `derived_cards.family_lot` : une card dérivée neuve va où sont ses sœurs ; sinon
  dans le lot des cards dérivées de cette source, que la première ouvre. La source seule reste une
  card seule. *(Jusqu'au 2026-11-24, une source fille d'un VRAI lot y accueillait ses pistes à
  plat ; elles ont désormais leur lot dans tous les cas — « La profondeur », plus bas.)*
- **L'affichage** — `batch_common.nest_derived_lots` (un seul lieu, les dix apps et les jumelles
  passent par `build_batches_list`) : le lot dont toutes les cards dérivent d'une même card montrée
  seule quitte le niveau supérieur et se rend SOUS elle, en retrait, replié
  (`common/_queue_entry.html`, `.wama-derived`, dans l'enrobage de l'entrée : la famille se déplace
  d'un bloc). C'est un lot comme un autre : sa card mère porte ▶, ⚙, ↓ réaligner, ZIP et les
  « Étapes du lot » — **sur les pistes et sur elles seules**. Les points (3) et (4) du concile
  n'ont donc demandé aucune ligne : le « ▶ pistes » est le ▶ de ce lot, distinct par sa place du ▶
  de la card source, et la référence de réglages, « Réaligner » et le ZIP sont ceux de tout lot.
  La card d'origine garde sa bande d'étapes et son ▶ (les partitions du morceau entier).
- **Le nom** — `batch_common.card_label_of` : loin de sa source, une card dérivée se nomme par ce
  qu'elle en est (`DerivedCardMixin.derived_label` ; le composer : « Piano », « Batterie ») ; son
  nom de fichier ne change pas. La card redemandée au serveur lit la même règle.
- **Le suivi** — la réponse de suivi d'une card dit combien de cards dérivent d'elle hors de son
  lot (`derived`, `progress_views`) : la file s'y compare et se remet en forme quand des pistes naissent
  (`queue-actions.js`, `ownCards` — les cards d'une entrée, sans celles du lot rangé dessous).
- **Les familles d'avant** (la source et ses pistes dans un même lot) restent des lots tant que
  `manage.py split_family_lots --apply` n'est pas passé : il déplace les lignes des pistes dans un
  lot à elles, sans toucher un fichier (sans `--apply`, il compte).

**La profondeur** (question de Fabien du 2026-11-23, « jusqu'où permettre la sous-imbrication » —
un film, ses séquences, leurs plans) : la relation n'en a pas. `derived_from` pointe une card, qui
peut dériver d'une autre, et chaque étage est « une card et le lot de ce qui en dérive » : le lot
des plans d'une séquence se range sous la séquence, qui est elle-même une card du lot des séquences
du film. ✅ **Rendu à toute profondeur depuis le 2026-11-24** : le lot des dérivées se range sous
sa source, qu'elle soit seule, la fille d'un lot, ou elle-même une card dérivée
(`nest_derived_lots` ; `_queue_entry.html` le rend aussi sous une fille ; gardes
`test_the_relation_has_no_depth`, `test_a_daughter_of_a_lot_carries_the_lot_of_its_derived_cards`).
Ce qui l'a permis :
- les dérivées d'une fille de lot naissent dans LEUR lot (`family_lot`) — à plat dans le lot de leur
  source, les gestes de ce lot (▶, ZIP, compte) portaient sur des cards que l'utilisateur n'y avait
  pas mises ;
- tout ce qui lit « les filles d'un lot » dans les scripts passe par UN lecteur,
  `WamaQueueActions.ownCards(lot, sélecteur)`, qui laisse les cards des lots rangés dessous :
  compteurs de la card mère, « Programmer le lot », réglages communs et rafraîchissement du volet,
  ordre après un glisser ;
- ouvrir un lot rangé ne referme pas le lot qui le contient, et ne lui fait pas retenir un état
  qui n'est pas le sien (`WamaQueue.pilesToClose`, `wama-queue.js`) ;
- une boucle de dérivation (donnée abîmée) laisse ses lignes au niveau supérieur ;
- le suivi d'une card dit ses dérivées HORS de son lot (`derived`), seule ou fille d'un lot.
Les gestes d'un lot ne portent PAS sur les lots rangés sous ses filles : chacun a les siens.
✅ **Joué au navigateur le 2026-11-27** (demande de Fabien : « revérifier que tous les gestes sont
fonctionnels […] pour un lot sous une card d'origine et une imbrication multiple ») — scénario
nocturne `<app>.family_gestures` (`common/services/ui_smoke_family.py`, toute app dont le modèle
porte `DerivedCardMixin`, aucune nommée) : une famille montée par la brique de naissance
(`derive_cards`) sur le témoin d'une surface, DEUX niveaux (le lot des pistes sous sa source, et le
lot dérivé d'une piste sous elle, dans le lot). 14 constats verts sur le composer, serveur jetable
au code de l'arbre : rangement aux deux niveaux ; chaque lot lit SES cards (`ownCards`) ; ⬇ du lot
montré avec « Tout » et « Les entrées », l'archive servie (ZIP, 200) ; ouvrir le lot rangé dans le
lot rangé ne replie pas son parent ; ⚙ du lot rangé et ⚙ d'une de ses cards ouvrent leur modale ;
⧉ du lot rangé ajoute un lot SOUS LA SOURCE, 🗑 du doublon le retire, source et lot restent ;
0 erreur de console, 0 POST en échec ; montage retiré en sortie (lignes, lots, fichiers, traces de
provenance). ⏳ Non joués : ▶ du lot et ses étapes (présents, jamais cliqués — un traitement tiendrait
le GPU), le retrait d'UNE card d'un lot rangé, le glisser-déposer d'une fille qui porte un lot rangé. ✅ Au-delà de deux étages, l'affichage en
retrait cède à « entrer dans une card » depuis le 2026-12-24 (`CARD_DESIGN §11.2`, « Profondeur en
mosaïque ») — décision D9 de `ROUTE §10.7`, qui porte toute la
réflexion sur le temps et l'imbrication (film, séquences, plans, pistes de marques, fragment).

**Ce qui n'est PAS un rapprochement** (Fabien, même jour, et d'accord) : le lot du Transcriber qui
porte un audio et son verbatim, lancé sur N modèles. Ses filles sont des transcriptions COMPLÈTES
du même fichier, des PAIRES qui se comparent ; aucune n'est une partie d'une autre. Une piste est
une PARTIE de la card source. Deux relations, deux mécanismes : la variation est un LOT (ce que
ses filles partagent — l'entrée, la référence — se lit sur le lot, §5ter) ; la composition est le
lien `derived_from` (ce qui est partagé se lit sur la card source). Elles se croisent sans se
confondre : le lot des pistes d'un morceau est un lot, donc on peut y lancer N modèles de partition.

Gardes : `tests_queue_piece.FamilyOfACardTest` (rangement, ce qui n'est pas une famille, profondeur,
rendu, nom) ; `tests_queue_delete_contract.APollSaysTheLotOfItsElementTest` (le compte `derived`, les
cards d'une famille non comptées avec leur source — V8) et `FamiliesBornBeforeTest` ; composer,
`tests_parts.StemSeparationTest`.

---

## 6. Unification avec la MÉTA-APP (chaînage graphique) — anticiper dès maintenant

> ⚠ **PRÉCISÉ LE 2026-09-15 — lire d'abord `WAMA_APP_GENERATION_ROUTE.md §10.6`.** Cette section
> reste la trace de l'intuition (card = composant universel, un seul composant pour la file et le
> canvas) ; son vocabulaire est remplacé :
> - **card = l'UI d'une instance de pipeline** (entrées + 0..N process + sorties), dans tous les
>   mondes — et non « la file = une méta-app à UNE app » ;
> - **file** = la liste des cards d'une app ; **lot** = N instances du MÊME pipeline ;
> - **nœud** = une card posée sur le canvas du studio, de TOUT type (entrée, sortie, app, fonction,
>   pipeline) — pas seulement « nœud-app » ;
> - le **rôle** d'une entrée vient du PORT où elle se branche ; unitaire/lot est une propriété de
>   l'instance, pas un rôle (la règle « card batch → travail ; card unitaire → référence » ci-dessous
>   est donc une heuristique d'époque, pas une règle).

> **Insight magique** : **la card est un composant universel ; la FILE = une méta-app à UNE app, rendue
> en liste.** On construit la card (unitaire ↔ batch-empilé, concis↔étendu, feux tricolores, actions) +
> la file **une fois** ; la méta-app **réutilise le même composant**, en ajoutant canvas + connecteurs +
> nœuds-app. Les deux chantiers **convergent** → ne pas réinventer.

- **File** = N cards d'entrée alimentant **UNE app implicite** (l'app courante), en liste. Référence =
  param au niveau batch ou card (héritage §9.9, cf. CARD_DESIGN §3ter).
- **Méta-app** = les **mêmes** cards sur un **canvas**, avec **connecteurs** (ports), alimentant des
  **nœuds-app explicites**. Un nœud-app = un nœud card-like avec **ports d'entrée typés**
  (travail / référence / prompt / url) + un port de sortie (→ nœud suivant).
- **Typage par CONNEXION (on retire la notion de « type de card »)** : le rôle d'une card = le **port
  auquel elle est connectée**. Card **batch** → port « travail » (multi) ; card **unitaire** → port
  « référence » (mono). La référence s'applique batch-level ou card-level — **comme dans la file**.
- **Le batch empilé se désempile au clic** dans le canvas aussi (même composant, Solution 1).

**Stratégie de validation (Fabien)** : **aller au bout sur 1 app + lancer la méta-app AVANT de
généraliser** → valide le **composant card** ET le **modèle de connecteurs** sur du réel (comme on a
validé le contrat backend sur 1 app avant le rollout). Ensuite seulement, propager à toutes les apps.

**App de référence = IMAGER** (Fabien) : le plus de **modes** (prompt/edit/style…, appelée à en gagner
dont 2D→3D), et **point dur d'harmonisation** de longue date → si on la résout avec la méta-app + le
**Synthesizer** (mode temps réel), on tient la méthode pour **finir l'harmonisation des apps généralistes**.
Cible de fin d'harmonisation : **Imager (réf) + méta-app + Synthesizer (temps réel)**.
