<!-- WAMA:GENERE(dev-registres) — généré par « python manage.py doc_facts » depuis le plan de wama/common/docs_catalog.py ; ne pas éditer -->
# Les registres de WAMA

> Doc développeur **générée** : chaque section vient de la doc de construction (source citée en pied) ou des registres eux-mêmes. Pour la corriger, corriger la SOURCE — ce fichier est réécrit par `python manage.py doc_facts`.

## Quand une chose mérite un registre

> **Registre** quand l'ajout apporte du **COMPORTEMENT** et que la liste doit pouvoir s'allonger
> **sans toucher le moteur**.
> **Table de vocabulaire** quand l'ajout n'apporte que des **MOTS** (libellé, icône, catégorie) et
> que la liste est **fermée par la nature du domaine**.

| question | oui → | non → |
|---|---|---|
| ① **L'ajout apporte-t-il du comportement ?** Un lecteur *sait lire*, un écrivain *sait écrire*. Un libellé + une icône ne savent rien faire | registre | vocabulaire |
| ② **Un TIERS doit-il pouvoir l'ajouter sans modifier le moteur ?** (une app, un autre monde, un plugin) | registre | vocabulaire |
| ③ **La liste est-elle fermée par la NATURE du domaine ?** `image/video/audio/document/archive/text/3d` n'est pas extensible « par ajout de capacité » — c'est une taxonomie | vocabulaire, **domicile unique** | registre |

Et une quatrième, qui décide non pas *registre ou pas* mais *registre des registres ou pas* :

| ④ **L'utilisateur doit-il en voir l'état et pouvoir le RAFRAÎCHIR ?** | alors il entre au **registre des registres** — et hérite du bouton, de l'endpoint, de la permission, du chronométrage et du compte-rendu, sans une ligne d'UI |

⚠ **`MEDIA_CATEGORIES` répond NON à ③ et reste donc une taxonomie** — et son domicile unique est
déjà déclaré et **gardé mécaniquement** (`check_redundancy.py` : « `app_registry.py` : LE domicile
des vocabulaires média »). Le monde Médias n'a rien à changer. C'est le contre-exemple utile :
la réponse n'est pas « tout en registre ».

> ✅ **COMPLÉTÉ le 2026-09-17 (Fabien) — ③ reste NON, mais ④ n'avait jamais été posée aux médias.**
> Constat de Fabien : la carte des registres affichait « Formats d'entrée » et « Formats de sortie »
> pour le monde Data et **rien** pour les médias, ce qui se lit comme « le monde Médias ne gouverne
> pas ses formats ». C'est faux, et c'est cette fausseté qui est corrigée — pas la nature du
> vocabulaire. Livré : le registre **`media_formats`** (DÉRIVÉ, aucun rafraîchisseur) + sa page
> `common:media_formats_catalog`, alimentés par l'accesseur `app_registry.media_extensions()`, qui
> lit la carte **à l'appel** (donc les extensions qu'un monde POUSSE au démarrage y sont).
>
> **Deux précisions de Fabien, qui sont la vraie réponse à « pourquoi pas un registre » :**
> 1. **Les natures média S'ALLONGENT** (`3d` n'existait pas au départ), et de nouveaux formats
>    arriveront. Ce n'est donc pas une liste figée — mais l'ajout n'apporte pas de COMPORTEMENT :
>    côté Médias on ajoute **la librairie** qui sait lire le format, puis on rattache son extension
>    à sa nature ; côté Data, un format exige **son propre lecteur**, c'est-à-dire du code qui sait
>    faire. C'est cette asymétrie — et elle seule — qui justifie registre d'un côté, taxonomie de
>    l'autre. *La réponse à ③ n'était pas « la liste est fermée », c'était « l'ajout est direct ».*
> 2. **Pas de distinction entrée/sortie côté médias** : un fichier a la même nature des deux côtés.
>    Ce que le converter sait ÉCRIRE est montré comme une facette de la nature, jamais comme un
>    second registre.
>
> ⚠ Reste ouvert, et non tranché ici : `SUPPORTED_CONVERSIONS` (converter) déclare des CAPACITÉS
> d'écriture et n'a jamais été passé au crible de ①②③ — il est absent du relevé des six ci-dessus.
> Deux NATURES MÉDIA sur sept n'ont d'ailleurs aucun format de sortie : `3d`, et `dataset`.
> ⚠ **Homonymie à ne pas télescoper** (relevée par Fabien le 2026-09-17) : `dataset` désigne ici
> la **nature média** des fichiers du monde Data (`.trip`, `.wdat`, `.rec` — entrée dans
> `MEDIA_CATEGORIES` le 30/08, extensions poussées par `wama_data`), et **non** le kind de
> manifeste `dataset`. Deux sens, deux registres, un seul mot.

*Source : [docs/construction/mondes/WAMA_DATA_WORLD.md — 9quinquies.2 LE CRITÈRE — trois questions, dans cet ordre](../construction/mondes/WAMA_DATA_WORLD.md#9quinquies2-le-critère--trois-questions-dans-cet-ordre)*

## Les natures d'actualisation

| nature | ce qu'elle déclare | où tourne l'actualisation |
|---|---|---|
| `scan` | Scan d'une source externe vers un registre persistant | Tâche Celery (non bloquante) |
| `mesure` | Calcul qui produit un rapport écrit | Tâche Celery (non bloquante) |
| `redeclaration` | Registre en mémoire, peuplé par import | Dans le processus web |
| `derive` | Dérivé à chaque affichage — toujours à jour | rien à actualiser |

## Les registres, un par un

**33 registres**, par ordre alphabétique de libellé.

### Agencements de page

- **Clé** : `page_layouts` — Dérivé à chaque affichage — toujours à jour
- **Source** : La disposition déclarée par le code de chaque page (`common/surfaces.py`, `utils/volet.py`) ; les agencements validés sur les lignes `PageLayout`
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `common.PageLayout`
- **Page dans WAMA** : `/common/page-layouts/`
- **Doc** : [docs/construction/ui/WAMA_VOLETS.md §3-ter](../construction/ui/WAMA_VOLETS.md)
- **Citable dans une doc** : `WAMA:FAIT(page_layouts/<clé>/<champ>)`

L'agencement d'une page — ses briques, leurs places et tailles. Le défaut est celui que le code déclare, sauf si un agencement proposé par un compte a été validé par un administrateur : il devient le défaut de la page pour tous ceux qui ne l'ont pas agencée eux-mêmes.

### Applications

- **Clé** : `apps` — Calcul qui produit un rapport écrit
- **Source** : `APP_CATALOG` (déclaré en code) + grille de conformité MESURÉE depuis le code réel
- **Provenance des éléments** : À porter — éléments d'utilisateurs prévus, porteur à construire (ROADMAP §29) ; famille d'accès `app`
- **Page dans WAMA** : `/common/apps/`
- **Doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Kind de manifeste** : `app`
- **Citable dans une doc** : `WAMA:FAIT(apps/<clé>/<champ>)`

Le catalogue lui-même est déclaré en code — rien à y actualiser. Ce qui s'actualise est la GRILLE : ses critères re-mesurés par analyse du code.

### Applications publiées

- **Clé** : `published_apps` — Dérivé à chaque affichage — toujours à jour
- **Source** : Lignes `PublishedApp` : l'app, l'adresse, les agencements et le thème relevés à la publication
- **Provenance des éléments** : À son auteur — propriétaire et portée sur chaque élément — portée par `common.PublishedApp`
- **Page dans WAMA** : `/common/published/`
- **Doc** : [docs/construction/ui/WAMA_VOLETS.md §3-ter](../construction/ui/WAMA_VOLETS.md)
- **Citable dans une doc** : `WAMA:FAIT(published_apps/<clé>/<champ>)`

Une application finalisée, seule à sa propre adresse, sans les menus de WAMA : son agencement et son thème sont figés pour ses utilisateurs, son auteur les déverrouille. La partager donne le droit de l'utiliser, quel que soit le profil de qui la reçoit.

### Backends

- **Clé** : `backends` — Dérivé à chaque affichage — toujours à jour
- **Source** : Déclarations des paquets `wama/<app>/backends/` (ROUTES/RESULT/NATURE_FIELD + classes BaseModelBackend : ENGINE, REQUIRED_PACKAGES, VRAM) recoupées au catalogue `AIModel` (source, backend_ref, composition.runtime.engine)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/backends/`
- **Doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

Le VIVIER des BACKENDS — la méthode qui appelle un moteur, jamais le moteur lui-même : le MODÈLE porte son moteur, le backend s'en DÉRIVE, et un moteur est une LIBRAIRIE. On y lit ce que chaque app sait exécuter, la nature d'entrée qui y mène, la SAVEUR de sortie (fichier/texte), les paquets requis, la VRAM et les modèles servis. Les paquets se MESURENT dans chaque environnement d'exécution : l'environnement d'un modèle se dérive de ce qu'il exige, il ne se déclare pas sur un backend (2026-12-07). Deux usages : la vision d'ensemble, et le voisinage dont le LLM de la marche B a besoin pour s'inspirer du backend le plus approchant. Dérivé à chaque affichage — un backend ajouté y apparaît sans qu'on déclare rien ici.

### Briques UI

- **Clé** : `ui_bricks` — Dérivé à chaque affichage — toujours à jour
- **Source** : `common/surfaces.py` — briques déclarées (ce qu'elles consomment, émettent, leur script) ; les surfaces des apps les composent, ou une page d'app les monte (card d'entrée, inspecteur, visionneuse)
- **Provenance des éléments** : À porter — éléments d'utilisateurs prévus, porteur à construire (ROADMAP §29)
- **Page dans WAMA** : `/common/ui-bricks/`
- **Doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Citable dans une doc** : `WAMA:FAIT(ui_bricks/<clé>/<champ>)`

Les briques dont une page se COMPOSE — une surface d'édition (déplaçables, redimensionnables) ou la page d'une app —, communes à tous les mondes. Déclarées par le code : la liste ne peut pas être périmée, il n'y a rien à actualiser.

### Classeurs

- **Clé** : `binders` — Dérivé à chaque affichage — toujours à jour
- **Source** : Lignes `common.Binder` (un auteur) et leurs liens d'appartenance (`common.BinderEntry`)
- **Provenance des éléments** : À son auteur — propriétaire et portée sur chaque élément — portée par `common.Binder`
- **Page dans WAMA** : `/common/binders/`
- **Doc** : [docs/construction/exploitation/WAMA_COLLABORATION.md](../construction/exploitation/WAMA_COLLABORATION.md)

Vos classeurs : ranger des cards, des lots et des éléments de toute famille — jeux de données, fonctions, discussions — sans les déplacer. Un élément peut être dans plusieurs classeurs ; l'en retirer, ou supprimer le classeur, ne le supprime jamais. Partager un classeur partage ce qu'il contient et qui est à vous.

### Discussions

- **Clé** : `discussions` — Dérivé à chaque affichage — toujours à jour
- **Source** : Lignes `common.Conversation` nées au navigateur ou en message privé d'un canal (un auteur et une portée) — celles du menu du chat
- **Provenance des éléments** : À son auteur — propriétaire et portée sur chaque élément — portée par `common.Conversation`
- **Page dans WAMA** : `/common/discussions/`
- **Doc** : [docs/construction/suivi/ROADMAP.md](../construction/suivi/ROADMAP.md)

Vos discussions avec l'assistant, celles que le menu du chat reprend d'un lieu à l'autre : les renommer, les supprimer, les reprendre, et les partager en lecture — à une unité, un projet, tous, ou une personne, qui les lit sans y écrire.

### Documentation

- **Clé** : `docs` — Dérivé à chaque affichage — toujours à jour
- **Source** : Déclaration `common/docs_catalog.py` (docs de référence d'AGENTS.md), lus sur le disque à chaque affichage
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/docs/`
- **Doc** : [AGENTS.md](../../AGENTS.md)
- **Citable dans une doc** : `WAMA:FAIT(docs/<clé>/<champ>)`

La doc de WAMA en lecture seule. Chaque doc déclare son AUDIENCE : la doc de CONSTRUCTION (doctrine, décisions, vision, chantiers) est écrite à la main ; la doc DÉVELOPPEUR en DÉRIVE, avec les faits des registres, écrite en `.md` par `doc_facts` — jamais rédigée en parallèle. `check_docs` dérive sa liste de la même déclaration : un doc ajouté ici est contrôlé sans rien toucher d'autre.

### Entrées des cards

- **Clé** : `input_ports` — Dérivé à chaque affichage — toujours à jour
- **Source** : `app_modes.INPUT_TYPES` — les jetons d'entrée (un RÔLE × une NATURE de média), et leurs rôles (`catalog/function_catalog.INPUT_GROUPS`)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/input-ports/`
- **Doc** : [docs/construction/ui/INPUT_MODEL_MATCHING.md](../construction/ui/INPUT_MODEL_MATCHING.md)
- **Citable dans une doc** : `WAMA:FAIT(input_ports/<clé>/<champ>)`

Ce qu'une card peut RECEVOIR : chaque entrée dit son rôle (ce que le fichier FAIT — travail, référence, consigne) et sa nature (ce qu'il EST). Une app offre les entrées que ses modèles déclarent, plus celles qu'une de ses capacités ouvre. La page dérive du code à chaque affichage ; le vocabulaire reste fermé, à domicile unique — une entrée neuve se déclare dans le code, sur décision.

### Fonctions de traitement

- **Clé** : `functions` — Registre en mémoire, peuplé par import
- **Source** : `apps.py:ready()` de chaque monde — `wama_data`, `wama_lab.cam_analyzer`…
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `common.UserFunction` ; famille d'accès `function`
- **Page dans WAMA** : `/model-manager/functions/`
- **Doc** : [docs/construction/mondes/WAMA_DATA_FUNCTION_CARDS.md](../construction/mondes/WAMA_DATA_FUNCTION_CARDS.md)
- **Kind de manifeste** : `function`
- **Citable dans une doc** : `WAMA:FAIT(functions/<clé>/<champ>)`

Recharge les modules qui déclarent des `FunctionSpec`. Rend visibles les fonctions ajoutées pendant que le serveur tourne, sans redémarrage.

### Formats d'entrée (WAMA Data)

- **Clé** : `data_readers` — Registre en mémoire, peuplé par import
- **Source** : `wama_data/sources/` — un lecteur par format, inscrit à l'import
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/data/formats/`
- **Doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §6.6, §9quinquies](../construction/mondes/WAMA_DATA_WORLD.md)
- **Citable dans une doc** : `WAMA:FAIT(data_readers/<clé>/<champ>)`

Recharge les lecteurs de sources. Ajouter un format d'import ou de connexion = déposer un lecteur, jamais éditer le moteur — l'Importer et le Connector partagent ce registre.

### Formats de sortie (WAMA Data)

- **Clé** : `data_export_formats` — Registre en mémoire, peuplé par import
- **Source** : `wama_data/core/export.py` — `register_format()`, plus les écrivains fournis par les adaptateurs
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/data/formats/`
- **Doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §9ter.6 C, §9quinquies](../construction/mondes/WAMA_DATA_WORLD.md)
- **Citable dans une doc** : `WAMA:FAIT(data_export_formats/<clé>/<champ>)`

Formats que l'Exporter sait NOMMER, et parmi eux ceux qu'il sait ÉCRIRE — l'écart entre les deux est la dette, et elle est mesurée.

### Formats médias

- **Clé** : `media_formats` — Dérivé à chaque affichage — toujours à jour
- **Source** : `app_registry` — natures (`MEDIA_CATEGORIES`) et extensions, y compris celles qu'un MONDE pousse au démarrage (`register_category_extensions`)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/media-formats/`
- **Doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §9quinquies](../construction/mondes/WAMA_DATA_WORLD.md)
- **Citable dans une doc** : `WAMA:FAIT(media_formats/<clé>/<champ>)`

Ce que WAMA sait RECONNAÎTRE, en entrée comme en sortie — la distinction n'aurait pas de sens : un fichier a la même nature des deux côtés. La page dérive du code à chaque affichage, donc elle ne peut pas être périmée ; elle rend CONSULTABLE un vocabulaire qui reste une taxonomie, sans changer son domicile.

### Jeux de données

- **Clé** : `datasets` — Dérivé à chaque affichage — toujours à jour
- **Source** : `manifests/datasets/` (système, un manifeste `dataset` par jeu, écrit à la main) et manifestes `dataset` en base (`common.Manifest` : un auteur et une portée ; au corpus une fois promus) ; les jeux eux-mêmes restent où ils sont (partage du labo, dépôts publics)
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `common.Manifest`
- **Page dans WAMA** : `/common/datasets/`
- **Doc** : [docs/construction/ia/WAMA_APPRENTISSAGE.md §8quater](../construction/ia/WAMA_APPRENTISSAGE.md)
- **Kind de manifeste** : `dataset`
- **Citable dans une doc** : `WAMA:FAIT(datasets/<clé>/<champ>)`

Ce que WAMA sait NOMMER comme jeu de données : d'où il vient, sa licence, à quoi sert chaque découpage, ce dont il est fait, les modèles qui l'ont vu à l'entraînement. Les manifestes du dépôt sont le système ; un compte dépose les siens, privés à leur naissance, les partage, et un administrateur les rend système. WAMA n'en stocke aucune donnée.

### Langues

- **Clé** : `languages` — Dérivé à chaque affichage — toujours à jour
- **Source** : Le catalogue des modèles (`capabilities['languages']`, par tâche), les selects de langue des schémas d'app, et les paires notées par le banc de traduction (`ResultEvaluation`)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/languages/`
- **Doc** : [docs/construction/ia/WAMA_QUALITE.md §10.13](../construction/ia/WAMA_QUALITE.md)
- **Citable dans une doc** : `WAMA:FAIT(languages/<clé>/<champ>)`

Les langues que WAMA sert : pour chacune, son nom (en français et dans la langue elle-même), les modèles qui la déclarent et leurs tâches — ici ceux de tous (système et publics), la page et l'outil y ajoutant ceux du compte, jamais le modèle privé d'un autre —, les réglages des apps qui l'offrent, le choix offert au compte, et les paires de traduction déjà notées. Une langue qu'une app offre sans paire notée est à mesurer : c'est ce tableau qui dit où l'évaluation de la traduction doit aller. Les modèles qui lisent ou écrivent du texte sans déclarer de langue n'y paraissent pas : leur nombre, par tâche, se lit à part (`catalog.languages.undeclared`) — un modèle qui ne touche pas au texte (détection, agrandissement…) n'a pas de langue à déclarer.

### Librairies externes

- **Clé** : `libraries` — Dérivé à chaque affichage — toujours à jour
- **Source** : Registre `Library` (projeté par les manifestes) + mesure live `importlib.metadata`
- **Provenance des éléments** : À porter — éléments d'utilisateurs prévus, porteur à construire (ROADMAP §29) ; famille d'accès `library`
- **Page dans WAMA** : `/model-manager/libraries/`
- **Doc** : [docs/construction/exploitation/LICENSING.md](../construction/exploitation/LICENSING.md)
- **Kind de manifeste** : `library`

La page mesure l'installation réelle à CHAQUE affichage et compare au déclaré : l'écart affiché ne peut pas être périmé. Le registre lui-même s'alimente par la projection des manifestes, pas par un scan — le RÔLE d'une librairie (socle, moteur, app, brique) compris : déclaré au manifeste, jamais calculé.

### Licences

- **Clé** : `licenses` — Dérivé à chaque affichage — toujours à jour
- **Source** : Agrégation de `AIModel`, `Library`, médias, des conditions d'usage des services distants (`external_sources`), des distributions installées hors registre et des `requires` des manifestes d'app
- **Provenance des éléments** : Agrégat — lit d'autres registres
- **Page dans WAMA** : `/common/licenses/`
- **Doc** : [docs/construction/exploitation/LICENSING.md](../construction/exploitation/LICENSING.md)

Vue transversale sans registre propre — « une page qui DÉRIVE ne peut pas diverger de ses sources ». Un bouton d'actualisation y serait un mensonge : actualiser les licences, c'est actualiser modèles et librairies.

### Mes souvenirs

- **Clé** : `memories` — Dérivé à chaque affichage — toujours à jour
- **Source** : `MemoryItem` (`common/memory/`, Postgres + pgvector) — le jumeau du fragment RAG
- **Provenance des éléments** : À son auteur — propriétaire et portée sur chaque élément — portée par `common.MemoryItem`
- **Page dans WAMA** : `/common/memories/`
- **Doc** : [docs/construction/ia/WAMA_MEMORY.md](../construction/ia/WAMA_MEMORY.md)

Ce que WAMA retient : faits, événements, procédures. Lu en base à chaque affichage — rien à actualiser. La liste ACTIVE est exactement ce que `recall()` peut rendre (même requête, jamais une seconde vérité) ; la FILE DE REVUE des souvenirs non approuvés est celle du compte (`store.review_queue`) : ses souvenirs privés, qu'il valide lui-même ; en plus, pour un administrateur, ce qui est partagé ou porté au commun — jamais le souvenir privé d'un autre compte.

### Mesures internes

- **Clé** : `measures` — Dérivé à chaque affichage — toujours à jour
- **Source** : Les mesures rangées (`ResultEvaluation`) : lots d'évaluation du compte d'évaluation et bancs du model manager, chacun relié à la tâche des modèles qu'il a mesurés
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/measures/`
- **Doc** : [docs/construction/ia/WAMA_QUALITE.md §10.13](../construction/ia/WAMA_QUALITE.md)
- **Citable dans une doc** : `WAMA:FAIT(measures/<clé>/<champ>)`

Ce que WAMA mesure elle-même, par tâche : chaque lot d'évaluation et chaque banc déjà passés, et les modèles installés qui n'y sont pas encore. Un modèle installé y entre de lui-même : une card de plus dans les lots, un passage de plus des bancs.

### Modèles IA

- **Clé** : `models` — Scan d'une source externe vers un registre persistant
- **Source** : Fichiers de `AI-models/` + déclarations `model_config` des apps
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `model_manager.AIModel` ; famille d'accès `model`
- **Page dans WAMA** : `/model-manager/`
- **Kind de manifeste** : `model`

Réconcilie le catalogue avec ce qui est réellement présent sur le disque. Une entrée dont les fichiers ont disparu est supprimée — d'où la réserve staff.

### Mon RAG

- **Clé** : `rag` — Dérivé à chaque affichage — toujours à jour
- **Source** : Ce que l'utilisateur a confié au RAG (`common/memory/`, Postgres + pgvector)
- **Provenance des éléments** : À son auteur — propriétaire et portée sur chaque élément — portée par `common.RagDocument` ; famille d'accès `rag_scope`
- **Page dans WAMA** : `/common/rag/`
- **Doc** : [docs/construction/ia/WAMA_MEMORY.md](../construction/ia/WAMA_MEMORY.md)

Liste ce que CE compte a ajouté, lu en base à chaque affichage. L'entrée au RAG est un geste explicite : rien ne s'y ajoute par balayage, donc rien à réconcilier.

### Mots-clés de prompt

- **Clé** : `prompt_keywords` — Dérivé à chaque affichage — toujours à jour
- **Source** : Lignes `media_library.PromptKeyword` : le tronc commun (système, `seed_prompt_keywords`) et les mots-clés d'auteur (une portée ; système une fois promus)
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `media_library.PromptKeyword`
- **Page dans WAMA** : `/media-library/`
- **Doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)

Les mots-clés cliquables sous un champ-prompt (palette `WamaPromptChips`), gardés VERBATIM à l'enrichissement. Le tronc commun est système ; un mot-clé d'auteur naît privé, se partage, se copie, et un administrateur le rend système.

### Nœuds intégrés du pipeline

- **Clé** : `pipeline_nodes` — Registre en mémoire, peuplé par import
- **Source** : le module déclarant de chaque monde — le Studio (texte, médiathèque, jeu de données, sortie), `wama_data` (base connectée, export)…
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/pipeline-nodes/`
- **Doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Kind de manifeste** : `pipeline`
- **Citable dans une doc** : `WAMA:FAIT(pipeline_nodes/<clé>/<champ>)`

Les cards d'ENTRÉE et de SORTIE d'un pipeline (ni l'une ni l'autre n'est un process), chacune déclarée UNE fois par son monde : rôle, libellé, ports, réglages `Param` et exécuteur. La palette du Studio, son inspecteur, la validation au lancement et l'exécuteur les lisent ici (ROUTE §10.6 3.3bis, R2).

### Outils de l'assistant

- **Clé** : `tools` — Dérivé à chaque affichage — toujours à jour
- **Source** : `tool_api.TOOL_REGISTRY` (l'effet que chaque outil déclare) et `APP_CATALOG` (l'origine de l'app qui le garde)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/tools/`
- **Doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Citable dans une doc** : `WAMA:FAIT(tools/<clé>/<champ>)`

L'API de l'assistant — la même pour l'API REST, le serveur MCP et le Studio. Chaque outil dit son effet (lecture, écriture, destruction) et son origine : transverse, app de WAMA, jumelle du bac à sable, app née d'un manifeste (en construction), ou surface hors catalogue (Studio, médiathèque, registres…), programme externe piloté par MCP (Blender… — dans l'assistant d'un administrateur seulement, ni l'API REST ni le Studio). Les outils du bac à sable n'existent que là où il est installé. Hors de cette liste : les outils de développement (surface à part) et la délégation à des sous-agents (un verbe de la boucle).

### Pipelines

- **Clé** : `pipelines` — Dérivé à chaque affichage — toujours à jour
- **Source** : les pipelines que chaque monde déclare en code (`register_pipeline_source` : système) et ceux qu'un compte enregistre au Studio (`studio.StudioPipeline` : un auteur et une portée)
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `studio.StudioPipeline`
- **Page dans WAMA** : `/studio/pipelines/`
- **Doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Citable dans une doc** : `WAMA:FAIT(pipelines/<clé>/<champ>)`

Les chaînes de traitement de WAMA, tous mondes confondus : celles que les apps déclarent (système, ouvertes au Studio pour être vues) et celles qu'un compte enregistre au Studio, privées à leur naissance, qu'il partage ou retire. Une app fermée au compte ferme le pipeline qui la fait tourner.

### Pistes de marques

- **Clé** : `tracks` — Dérivé à chaque affichage — toujours à jour
- **Source** : Déclarations `register_tracks` des apps (`common/catalog/marks.py`), portées par la facette `inspector.tracks` de leur manifeste ; producteurs inscrits par les apps (`common/utils/media_marks.register_producer`)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/tracks/`
- **Doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Citable dans une doc** : `WAMA:FAIT(tracks/<clé>/<champ>)`

Les événements et les segments qu'une card porte sur son axe (les phrases et les mots d'une transcription, les fenêtres et les conflits d'une analyse), tous lus sous les mêmes noms par un seul lecteur. Une piste dit son axe, sa famille (segments ou événements), sa piste parente et ce que ses marques lui doivent ; et, pour l'écran, si elle est la piste principale de la card, ce qui colore ses marques et les gestes qu'elle permet. Les pistes d'un fichier de données sont dites par le fichier, pas ici. Une piste AUTOMATIQUE (les plans d'une vidéo, les parties d'un morceau) est remplie par un producteur et portée par un fichier média, quelle que soit la card qui l'emploie : elle dit les natures qu'elle analyse, sa fonction du catalogue, la passe qu'elle partage avec d'autres pistes et si elle n'est analysée que sur demande (un modèle).

### Prompts déclarés

- **Clé** : `prompts` — Dérivé à chaque affichage — toujours à jour
- **Source** : `PROMPT_TARGETS` (`common/utils/app_metadata.py`) — un champ-prompt déclaré par app, avec son KIND, son modèle cible et son domaine
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/skills/`
- **Doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)

La DÉCLARATION que la pipeline de prompts consomme : quel champ est un prompt, de quel KIND, vers quel modèle. Figé dans le code, donc toujours à jour. Partage sa page avec les skills : c'est le même écran qui montre la déclaration, la consigne, et le lien calculé entre les deux.

### Prononciations

- **Clé** : `pronunciations` — Dérivé à chaque affichage — toujours à jour
- **Source** : Fichier `wama/common/tts/pronunciations.json` (système) et lignes `common.Pronunciation` (un auteur et une portée ; système une fois promues)
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `common.Pronunciation`
- **Page dans WAMA** : `/common/pronunciations/`
- **Doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Citable dans une doc** : `WAMA:FAIT(pronunciations/<clé>/<champ>)`

Comment la voix dit un terme : une orthographe à dire (tout moteur), ou des phonèmes (Kokoro). Le texte affiché n'est jamais touché. Le fichier du dépôt est le lexique système ; l'entrée d'un compte passe devant pour lui, se partage, se copie, et un administrateur la rend système.

### Périphériques et contrôleurs

- **Clé** : `devices` — Dérivé à chaque affichage — toujours à jour
- **Source** : `common/devices.py` (ce qu'un navigateur tient) et les appareils qu'un MONDE pousse au démarrage (`register_way`, `register_device`)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/devices/`
- **Doc** : [docs/construction/mondes/WAMA_VISION_COMPLET.md §11.4](../construction/mondes/WAMA_VISION_COMPLET.md)
- **Citable dans une doc** : `WAMA:FAIT(devices/<clé>/<champ>)`

Ce que WAMA enregistre ou laisse commander, et par quelle voie ses données arrivent. Le pilote d'un appareil s'installe sur le PC où il est branché, jamais dans WAMA : un appareil de plus est une ligne, une voie de plus est du code.

### Schémas de conteneur (WAMA Data)

- **Clé** : `data_containers` — Registre en mémoire, peuplé par import
- **Source** : `wama_data/containers/` — un schéma par format de sortie, inscrit à l'import
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/data/formats/`
- **Doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.2 (D3), §9quinquies](../construction/mondes/WAMA_DATA_WORLD.md)
- **Citable dans une doc** : `WAMA:FAIT(data_containers/<clé>/<champ>)`

Conteneurs que WAMA Data sait ÉCRIRE : `.wdat` natif et `.trip` pour la compatibilité BIND. Un moteur, N schémas — ajouter un format = déposer un module, jamais éditer le moteur (G1).

### Skills

- **Clé** : `skills` — Registre en mémoire, peuplé par import
- **Source** : Fichiers `wama/common/prompt_skills/*.md` (skills de prompt et compétences de l'assistant, système) et lignes `common.PromptSkill` (un auteur et une portée ; système une fois promues), consignes des rôles `wama-dev-ai/prompts/*.txt`, skills de développement `.claude/skills/*/SKILL.md`
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `common.PromptSkill` ; famille d'accès `skill`
- **Page dans WAMA** : `/common/skills/`
- **Doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Citable dans une doc** : `WAMA:FAIT(skills/<clé>/<champ>)`

Les consignes données aux modèles, en cinq familles selon QUI les choisit : le code de WAMA (enrichissement d'un prompt, compétence de l'assistant, repli, rôle de wama-dev-ai) ou un agent sur leur description (skills de développement, que Claude Code et l'assistant d'un développeur lisent par leur nom). Actualiser vide le cache de lecture : un `.md` modifié à chaud est repris sans redémarrage. Sans effet de bord partagé, donc ouvert aux développeurs.

### Sources externes

- **Clé** : `external_sources` — Calcul qui produit un rapport écrit
- **Source** : Registre déclaratif `common/external_sources.py` + sonde réseau (clé, joignabilité)
- **Provenance des éléments** : Système — déclaré par WAMA, sans auteur
- **Page dans WAMA** : `/common/sources/`
- **Doc** : [docs/construction/architecture/WAMA_MECANISMES.md](../construction/architecture/WAMA_MECANISMES.md)
- **Citable dans une doc** : `WAMA:FAIT(external_sources/<clé>/<champ>)`

Sonde chaque source déclarée : clé d'API de l'instance posée ? adresse joignable (proxy UGE compris) ? Une clé de CHAQUE utilisateur (fournisseurs LLM, banques de médias) se pose sur « Mes connexions », pas ici. La déclaration, elle, ne s'actualise pas — elle vit en code, sauf un serveur MCP, qu'un administrateur peut ajouter sur la page. Réservé au staff : la sonde émet des requêtes sortantes et écrit un rapport.

### Thèmes

- **Clé** : `themes` — Dérivé à chaque affichage — toujours à jour
- **Source** : `common/themes.py` — les thèmes déclarés ; leurs valeurs dans `common/css/wama-theme.css`
- **Provenance des éléments** : Système et auteurs — des éléments système et des éléments d'utilisateurs — portée par `common.UserTheme`
- **Page dans WAMA** : `/common/themes/`
- **Doc** : [docs/construction/suivi/ROADMAP.md §28](../construction/suivi/ROADMAP.md)
- **Citable dans une doc** : `WAMA:FAIT(themes/<clé>/<champ>)`

Les thèmes que WAMA sait poser sur une page. Un thème est un jeu de TOKENS (un composant lit `var(--wama-…)`, il n'écrit plus de couleur) et le mode de Bootstrap qu'il prend pour base. Le scénario de contraste mesure chaque thème de cette liste. Un thème de CHARTE (lue au Profil) n'en garde que les graines, sur sa ligne.

## Kinds de manifeste

| kind | description | écrit dans les registres |
|---|---|---|
| `app` | Application généraliste WAMA (8 facettes). Extract complet ; PROJECTION partielle (PROJECTED_FACETS) : `access`→AppAccessPolicy (DB) + `identity`→APP_CATALOG (code, blocs marqués réversibles), le reste = code-gen. | oui (`write_back`) |
| `dataset` | Jeu de données brut typé (généralisation d'un modèle tiers) : source-agnostique + signals typés sur data_types + reference_tables (enums) + records + AXES (plan d'expérience : observation/factor/attribute, contains/crosses, manipulated — WAMA_DATA_WORLD §13). L'un des trois suffit, `signals`, `axes` ou `subjects` : un corpus de questionnaires n'a aucun flux temporel, un jeu d'images n'a pas de plan. FICHE du jeu (2026-12-04) : licence obligatoire ('' = non établie, 'inherited' = celle de ses sources), découpages et leur rôle, tâches, sujets, classes, dérivation, modèles qui l'ont vu, limites — lue par le registre des jeux et par la page des licences. Validate+store : un dataset est un ACCÈS (source.ref = arborescence serveur), pas un objet à instancier — aucun registre où écrire. Chantier ultérieur = un reader source-agnostique. | non — stocké et diffable |
| `function` | Fonction-carte WAMA Data (extrait de FUNCTION_CATALOG ou UserFunction) : E/S typées sur data_types + params + binding (pure\|app\|user). PROJECTION binding=user → UserFunction (tag _manifest-gen, réversible) ; pure/app = catalogue code (code-gen). | oui (`write_back`) |
| `library` | Brique logicielle externe (dépôt/licence/version/install/entry points). Extraite des métadonnées du paquet installé ; les contraintes fines relèvent du rôle wama-dev-ai (SPEC §7.4-4). PROJECTION → registre `Library` (hors allowlist `is_allowed` et hors état runtime, volontairement). | oui (`write_back`) |
| `model` | Modèle IA (extrait d'AIModel) : identité/besoins/formats/capacités déclaratifs. Exclut l'état runtime (loaded/available/downloaded/local_path/timestamps). | oui (`write_back`) |
| `pipeline` | Pipeline (extrait de StudioPipeline.graph OU d'un registre de code inscrit par register_pipeline_source) : nodes (source\|sink\|app\|function — D13) + links typés (to_port = id de port), séparé de la présentation (layout x/y). | non — stocké et diffable |
| `project` | Projet cross-org (extrait de Project) : owner_org + lead + membres explicites (rôle + org d'origine, potentiellement partenaire d'un autre établissement). | non — stocké et diffable |
