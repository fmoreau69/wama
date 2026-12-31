# WAMA_VOLETS.md — Volets gauche et droit : référence unique du domaine

> **Statut : état des lieux MESURÉ au 2026-08-22 ; les TROIS défauts du §4 sont CORRIGÉS le
> même jour** (brique + 2 apps, 2 scénarios nocturnes vérifiés rouges sur le code d'avant),
> **et le chantier de fond — la DÉCLARATION des sections (§8 n°2) — est LIVRÉ** : les 17 pages
> déclarent, les 51 cadres vides sont retirés, 13 tests versionnés couvrent le mécanisme
> (`wama/common/tests/tests_volet.py`). Voir **§3-bis** pour le contrat.
>
> ⚠ Deux diagnostics du §4 étaient FAUX et la confrontation au code les a redressés : le ✕
> cassé n'appelait pas un bandeau à rajouter (§4①) et l'import d'avatarizer n'était pas perdu
> « au premier clic » mais dès le chargement (§4③). Un défaut se mesure au bon maillon.
>
> Ce document
> existe parce qu'aucun ne couvrait le sujet : ni le filemanager (volet gauche), ni
> l'inspecteur (volet droit) n'avaient de référence — seul `INSPECTOR_DETAIL_FIELDS.md`
> traitait du *schéma des champs de détail*, pas de la structure des panneaux.
>
> **UN document pour les DEUX volets**, et non deux : les questions qui décident — masquage
> en mode simplifié, repli à la volée, largeur utile, déclaration par page, place dans
> `base.html` — leur sont **communes**. Deux documents auraient dupliqué ces sections, donc
> divergé. Leurs contenus diffèrent (arborescence de fichiers / inspecteur contextuel) : ce
> sont deux parties, pas deux domaines.

---

## 1. L'ossature — `wama/templates/base.html`

| Élément | Lignes | Fait |
|---|---|---|
| Volet **gauche** | `:221` | `include` de `filemanager/sidebar.html` — arborescence de fichiers |
| Volet **droit** `<aside id="wama-right-panel">` | `:238-328` | ~~Rendu pour **TOUTE** page étendant `base.html`~~ → rendu **si `volet.actif`** (§3-bis, 22/08) ; chaque section est conditionnée par sa clé |
| `right_panel_top` | `:265` | Bloc libre, **vide et sans cadre** — « ni un média, ni un paramètre, ni une action ». Sur une page qui monte l'inspecteur, il porte ce qui appartient à la FILE (processus d'Exploitation, catalogue du gestionnaire de modèles) et **cède la place à l'élément sélectionné** : masqué pendant une sélection, rendu à la désélection (règle de Fabien du 2026-12-09, commune : *« on affiche le contexte si on clique sur un élément, sinon ce qui appartient à la file »* — `wama-inspector.js`, ajouté d'office à `hideOnInspect` ; la fiche d'un registre, elle, ne s'affiche que pendant une sélection quand ce bloc est rempli). Garde : `tests_preview_navigation.SelectionAcrossAppsTest` |
| `#media-section` | `:274` | Défaut : placeholder « Sélectionnez un fichier pour l'aperçu » |
| `#info-section` | `:292` | **Seule section née masquée**, hôte `#inspectorInfo`, aucun bloc surchargeable |
| `#settings-section` | `:302` | Défaut : « Aucun paramètre disponible » |
| `#actions-section` | `:316-325` | Corps **vide** — mais titre et cadre rendus quand même |
| Pont apps | `common/app_modern_base.html:273-295` | Redéclare les blocs et ouvre `app_right_panel_*` |
| ~~Masquage global~~ | — | ~~`body.wama-simple #wama-right-panel { display:none }`~~ — **retiré le 2026-10-27 avec le mode simplifié** (§7) ; le bouton de l'en-tête replie les deux volets par `WamaPanels.setAll` |
| **Repli par la frontière** (2026-10-10) | `common/js/wama-panel-toggle.js` + `common/css/wama-panel-toggle.css` | `WamaPanels` : un clic sur la frontière d'un volet le replie / le rouvre, sur toute page — voir §9 ② |
| **Place des volets** (2026-10-10) | `wama-panel-toggle.css` | marges dérivées `--wama-left-gutter` / `--wama-right-gutter` (largeur du volet, sa bande replié — 2026-12-24 —, 0 sur écran étroit ou sans volet) : SEULE source que lisent le corps, l'en-tête et les barres fixes — jamais plus `--fm-*-width` (`tests_panel_toggle`) |
| **Contextes de largeur** (2026-10-12) | `base.html` (amorce `WamaPanelsContext`) + `wama-panel-toggle.js` | sous le `lg` de Bootstrap : classe `wama-narrow`, volets repliés d'office, un seul ouvert, mémoire `wama_panel_<côté>_narrow` — voir §9 ⑤ |
| **Barre du haut et pied** (2026-10-12) | `includes/header.html`, `base.html`, `filemanager.css` | grilles `1fr auto 1fr` ; la barre est un CONTENEUR (`wama-header`) dont les libellés `.wama-header-label` s'effacent derrière leur icône — §9 ⑤ |
| Scripts inspecteur | `base.html:423-424` | `wama-inspector.js` + `-autofill.js` chargés **globalement** depuis le 2026-08-20 |

⚠ **Le CSS de structure du volet droit vit chez le filemanager** (`filemanager.css` :
`#wama-right-panel` l.291, `.right-panel-section` l.313, `.right-panel-preview*` l.329), chargé globalement par
`base.html:79` *(lignes de ce § recalées le 2026-10-31)*. Erreur de conception connue et **non souhaitée** (Fabien) ; aucun bug
aujourd'hui puisque le CSS est chargé partout, mais un refactoring est prévu.

---

## 2. État des lieux — 35 pages mesurées

| Mesure | Avant (22/08 matin) | Après (22/08 soir) |
|---|---|---|
| Pages rendant le volet droit | **35** (15 via `app_modern_base`, 20 en extension directe) | 18 — les 17 autres n'en rendent plus |
| Pages **déclarant** au moins un bloc `right_panel_*` | 17 / 35 | inchangé |
| Pages au volet **totalement vide de sens** (3 cadres, 0 déclaration, 0 inspecteur) | **17 / 35** | **0** |
| **Cadres vides cumulés** sur ces pages | **51** | **0** |
| Pages appelant l'inspecteur | 14 (**16 instances**) | inchangé |
| Pages **sans aucun** cadre inutile | **2 / 35** | **35 / 35** |

> ⚠ L'accueil comptait EN PLUS 3 cadres sous son avatar (§5) : il déclare désormais `tete=True`
> et garde son volet pour le seul avatar. Il n'était pas dans les 17 — c'est donc **54** cadres
> retirés au total, pas 51.

**Les 17 pages au volet vide** : licences · Mon RAG · **Registres** · médiathèque ·
catalogue de fonctions · catalogue de librairies · profil · préférences (×2) · gestion des
utilisateurs · matrice d'accès · connexion (×2) · validation d'inscription ·
**face_analyzer (×3)**.

> ⚠ **Constat daté du 22/08, qui a bougé depuis.** Le 2026-09-09, licences, Mon RAG et Registres
> ont RÉCUPÉRÉ un volet pour l'inspecteur de détail. Le 2026-09-15, le **profil** aussi
> (consigne de Fabien) : `volet(medias=False, actions=False)`, et sa section Paramètres porte
> tout ce qui touche aux clés — jeton d'API, clés des fournisseurs LLM, connecteurs de la
> médiathèque. L'invariant gardé par `tests_volet.py` reste le même : aucun cadre VIDE.
>
> ⚠ **2026-10-18 — le journal et le calendrier** (relevé par Fabien sur le calendrier : « Médias /
> Sélectionnez un fichier / Aucun paramètre disponible / Actions » vides). Les deux pages montrent
> la card cliquée par l'inspecteur commun (aperçu + fiche) et déclarent ce qu'elles remplissent :
> journal `volet(parametres=False, actions=False)`, calendrier `volet(parametres=False)` (son action
> « Ouvrir dans <app> » vit au volet, faute de card sur la page). Médias garde une invite PROPRE à
> la page (bloc `right_panel_media_hint` de `base.html`, `keepMediaSection: true`). L'invariant de
> `tests_volet` a été affûté le même jour : Médias se reconnaît à l'invite par défaut, son
> conteneur d'aperçu étant aussi l'hôte de l'inspecteur ; les deux pages y sont mesurées.

> ⚠ **2026-11-07 — REMESURÉ (59 gabarits de page, chacun ouvert) : TROIS formes de volet sur les
> pages de registre**, à la demande de Fabien (« la page du registre des librairies ne se comporte
> pas comme celle des modèles »).
>
> | forme | ce que le volet montre | pages |
> |---|---|---|
> | **A** — inspecteur complet, schéma écrit par la page en JS (`DETAIL_SCHEMA`/`byId`) | fiche + actions de l'élément ; sans sélection, poste de maintenance | model manager (+ « Propositions à valider »), apps, sources externes |
> | **B** — inspecteur de registre (`_inspector_registre.html` + `data-wama-inspecte`, 2026-09-09) | fiche DÉRIVÉE des colonnes ou des facettes `data-f-*`, sans actions | licences, backends, docs, registres, Mon RAG, souvenirs, prononciations, partages, skills, briques UI — et, ce jour, **librairies et fonctions** |
> | **C** — aucun volet (`VOLET_AUCUN`) | — | médiathèque, gestion des utilisateurs, matrice d'accès |
>
> ✅ Fait le jour même (sans décision) : librairies et fonctions passent en B (elles déclaraient
> `VOLET_AUCUN` depuis le 22/08, la campagne du 09-09 ne les avait pas reprises ; les cards des
> fonctions, rendues en JS, portent `data-id` et leurs facettes) ; **Mes souvenirs** gagne le
> conteneur que son hôte attendait depuis le 09-09 (un souvenir cliqué ne montrait rien) ; la garde
> `tests_inspecteur_registre` devient GÉNÉRIQUE (toute page des trois mondes qui inclut l'hôte
> déclare conteneur et `data-id`, et l'inverse) et mesure la PAGE servie.
> ⚠ La clé d'une facette `data-f-*` EST le libellé affiché (`_libelleDeCle`) : d'où des clés
> françaises sans accent (« Installee », « Categorie »). Un libellé déclaré relève de la brique
> ci-dessous.
>
> **Décisions de Fabien (2026-11-07)**, ⏳ dans cet ordre :
> 1. une brique commune UNIVERSELLE de volet de registre, schéma-driven : chaque page TIRE ce que
>    son inspecteur contextuel affiche ; la file des propositions de manifeste devient une brique
>    filtrée par kind, et une proposition se valide sur la page de SON registre (modèles et
>    backends au model manager, librairies aux librairies, apps aux apps) ;
> 2. les librairies reçoivent le fonctionnement des modèles (fiche + actions : plan, installer,
>    désinstaller — gestes d'administrateur, gardés côté serveur) ;
> 3. apps : la proposition de manifeste se valide au volet → la card entre au catalogue des apps →
>    l'installer au bac à sable / la désinstaller (la supprimer) → la PROMOUVOIR (modale de choix
>    des rôles qui y accèdent) → « Exporter (Linux/Windows) », bouton inactif en attendant
>    `ROADMAP §18.3`. ⚠ Rejoint le reste n°1 d'une revue de sécurité (instance sœur, même jour) :
>    la chaîne ci-dessus fait de la naissance, de l'essai et de la mise en service des gestes
>    humains distincts ;
> 4. médiathèque : le détail d'un média avec l'APERÇU commun, comme une card de file d'app ;
> 5. utilisateurs : des cards par compte (détail, droits, accès au profil pour ajuster les accès
>    par app — un compte sans rôle autorisé sur une seule app), le tableau devenant un récapitulatif
>    qui se compacte avec la largeur ; matrice d'accès : plus tard ;
> 6. converger les pages de forme A vers une fiche déclarée, APRÈS l'alignement.
>
> 🔄 **2026-11-08 — point 1, la FILE** : brique commune `common/_proposals_queue.html` +
> `wama-proposals.js` (sortie de `mmLoadProposals` du model manager : plan, Valider/Rejeter réservés
> à un administrateur, backends sur demande), montée sur la page des LIBRAIRIES (`kind=library`,
> propositions du rôle `librarian`) ; garde `tests_proposals_queue` (page servie, filtre par
> famille avec sa contre-épreuve, rendu V8 du fichier servi). ✅ *Le même jour* : le model
> manager passe sur la brique (`kind=model` + backends ; `mmLoadProposals`, ~95 lignes, retiré ;
> une décision relit la grille par l'événement `wama:proposals-decided`), et l'ancre d'une fin de
> tâche qui a proposé désigne la page du REGISTRE de sa famille (`dev_tools.proposals_page` :
> `Registry.manifest_kind` → `url_name`), sur l'id par défaut de la brique (`wamaProposals`) — la
> fin du librarian ouvre la page des librairies.
> ⏳ La page des APPS attend le point 3 : aucun rôle n'y DÉPOSE de proposition (le rôle `app`
> écrit un fichier, d'où l'app naît au bac à sable), et « Valider » tel quel projetterait au
> catalogue une app sans code — le geste est à définir avec son cycle de vie.
> ⏳ *Relevé du 2026-12-04* : PROMOUVOIR une app n'est toujours pas construit — ce qui existe, ce qui manque et
> l'ordre : `ROADMAP §29`, étape 5.
> ⏳ La FICHE schéma-driven du volet (l'autre moitié du point 1) vient avec le point 2 : c'est la
> fiche des librairies, avec leurs actions, qui la demande.
> ✅ *(relevé du 2026-12-26 : livré les 09/11 (`4e3e2607c`, `list_model_proposals`) et 02/12
> (`6aec18288`, `decide_pending`).)* L'assistant n'a pas d'outil pour lire ou trancher la file
> (`tool_api`) — manque antérieur.
>
> 🔄 **2026-11-08 — point 2, les LIBRAIRIES** : la page sert la FICHE de chaque librairie (champs du
> registre + version installée MESURÉE, dérive, route pip ou vendorisée, contraintes) que
> `WamaDetails` rend d'après le schéma déclaré de `model_manager/js/library-catalog.js` — la forme
> de la fiche d'un modèle ; ses pastilles sont celles de la tuile cliquée, leurs libellés ne vivent
> que dans le gabarit (ramené à la revérification) — et ses GESTES : « Simuler l'installation » (développeur), « Installer »,
> « Aligner sur la version déclarée », « Désinstaller » (administrateur). Un seul corps,
> `model_installer.request_library_action`, appelé par la vue ET par les outils de l'assistant
> (`install_library`, `uninstall_library`, `get_library_action`) ; il dispatche une tâche
> (`library_action_task`) qui exécute les pilotes de la ligne de commande — la simulation pip
> dure jusqu'à 300 s, un processus web est coupé à 120 s. La demande d'un administrateur EST la
> décision d'allowlist (« pourquoi devrais-je confirmer ? ») ; la projection d'un manifeste ne la
> pose toujours jamais. La page suit la tâche par le `Poller` commun et la reprend à la sélection
> (un F5 n'efface rien). Garde `tests_library_actions` (13, dont le rendu V8 du fichier servi),
> six contre-épreuves en processus, toutes rouges.
> ⏳ Une installation de librairie n'est pas encore un ÉLÉMENT suivi par l'échange de l'assistant
> (`job_families`, famille `model_manager` : `job_row` ne lit que les installations de modèles, et
> `install_library` ouvre son événement lui-même, au moment où pip part) — l'assistant relit l'état
> par `get_library_action` et le journal par `list_installations(kind='library')`.
> ⏳ La fiche reste écrite PAR PAGE (le schéma de la page) : la brique universelle du point 1
> (chaque page TIRE son schéma d'un registre) n'est pas construite ; les librairies sont sa
> deuxième fiche déclarée après celle des modèles.
>
> ✅ **2026-12-08 — la fiche dit l'ORIGINE et la MISE À JOUR, un cinquième geste** (multi-venv,
> étape 4 ; accord de Fabien) : la fiche gagne « Installée hors index » (l'origine mesurée par
> `library_index.distribution_origin` : dépôt git, dossier, archive, version locale `+cu128`) et une
> section « Mise à jour proposée » (version, verdict par environnement, contraintes cherchées), lues
> de la marque que `library_updates.check` pose chaque semaine. Le geste « Chercher les contraintes
> (librarian) » (administrateur, sur une mise à jour qui DÉPLACERAIT des paquets) passe par le même
> corps (`request_library_action`, geste `settle`) et la même tâche : la mesure du rôle `librarian`
> (`settle_library_constraints`), rejouée avec les contraintes déjà déclarées ; si la version entre
> alors seule, la ligne de supervision devient applicable et « Mettre à jour » écrira ces contraintes
> au manifeste. Outil de l'assistant : `settle_library_update`. Le lien « Inspecter » de la
> supervision (`?library=<clé>`) ouvre la fiche de la librairie, par le clic de la tuile.

### Le mécanisme existe, c'est l'ADOPTION qui manque

| Option de `WamaInspector` | Adoption |
|---|---|
| `hideOnInspect` | 4 / 16 |
| `onDeselect` | 2 / 16 |
| `keepMediaSection` | **2 / 16** (model_manager ; + avatarizer le 22/08, cf. §4③) — + journal et calendrier le 2026-10-18. ⚠ *Au 2026-10-31 (mesuré)* : il ne reste que model_manager (`'no-selection'`, `model_manager/index.html`) — avatarizer retiré le 2026-09-29 (`avatarizer/index.html`), journal et calendrier le 2026-10-28 (§3, `journal.html`) |
| `showOnInspect` · `settingsTitleInspect` | **1 / 16** chacune — `showOnInspect` + calendrier le 2026-10-18 |

> Chiffres du 22/08, non remesurés depuis : seuls les ajouts du 2026-10-18 sont comptés à la main.

**Une seule page exploite les quatre leviers : `model_manager/index.html`.** C'est donc
**lui la référence à généraliser**, pas les apps média — elles consomment le socle sans le
contextualiser. Constat qui corrige une intuition naturelle (« aligner sur les apps »).

*2026-11-10 (demande de Fabien) : son volet sans sélection, mesuré à 3 100 px pour un écran de 1 060,
est resserré. Une ligne par ressource, un interrupteur « Auto » pour le nettoyeur, les sauvegardes
sorties de la mémoire, une section « Services » ; règles CSS limitées aux emplacements du volet.
Mise en page validée par Fabien le jour même, sur le WAMA relancé : « ça me convient, c'est beaucoup
plus concis ».*

---

## 3. Les quatre états contextuels — `common/static/common/js/wama-inspector.js`

| État | Déclencheur | Effet | Lignes |
|---|---|---|---|
| **① File entière** (aucune sélection) | `init()`, `deselect()`, `media:processed` | Médias **masquée** ; Infos = agrégat de file lu de `WamaQueueStats` | 585 (`showQueueInfo`), 927 (`media:processed`) |
| **② Item (card)** | clic délégué, ↑/↓ | params reflétés · actions · aperçu · `fillDetail` → `/common/detail/<app>/<pk>/` · Infos visible | 765-780 (`selectItem` ; `fillDetail` l.439) |
| **③ Batch** | clic sur `.batch-group`, ↑/↓ (le lot est un arrêt de la file depuis le 2026-10-14, `queueStops`) | réglages du **1ᵉʳ item** · agrégat `data-batch-*` · **aucun aperçu** | 782-796 (`selectBatch` ; `showBatchInfo` l.594) |
| **④ Désélection** | croix, **Échap**, clic hors card | restaure les défauts, vide les actions, `onDeselect()` | 797-812 (`deselect`) — *lignes recalées le 2026-10-31* |

⚠ **Ne rien casser ici** : ce comportement file/batch/card est éprouvé et s'accroche aux
**identifiants** (`#media-section`, `#inspectorActions`, `#inspectorInfo`) et aux options de
`init`. Toute évolution doit laisser ids, blocs et JS intacts.

**« Médias » devient « Aperçu » — ✅ 2026-10-28** (Fabien : *« la section Médias n'a plus de
sens […] c'est la preview qui a pris sa place […] une section qui ne charge rien »*). Mesuré
avant d'y toucher — 118 pages sans argument rendues dans la base de test, puis 16 dans le
navigateur sans sélection : dans les 10 apps la section n'était PAS inerte, c'est l'hôte de
l'aperçu de l'inspecteur, déjà masquée hors sélection (état ①) ; trois cadres l'étaient :
- le **journal** et le **calendrier** la gardaient visible sans sélection (`keepMediaSection:
  true`) : 258 px pour une invite. Retiré — l'aperçu s'y montre au clic, comme dans les apps
  (vu à l'écran : masquée avant, l'aperçu du témoin après le clic) ;
- **« Modifier mon compte »** (`accounts:user-edit`) rendait les TROIS cadres vides de
  `base.html` : sa déclaration `VOLET_AUCUN` (2026-10-20) vivait dans une seconde
  `get_context_data` que la suivante remplaçait. Fusionnées ; le défaut (une méthode définie deux
  fois, la première perdue en silence) n'existait nulle part ailleurs — garde générique
  `tests_unbound_names.MethodDefinedTwiceTest`, la page ajoutée à `PagesDeclarantesTest.PAGES`.

Le titre par défaut dit ce qu'est la section : **Aperçu** (`base.html`), identifiants inchangés.
Restent DÉCLARÉS, parce qu'ils y logent un contenu PERMANENT : le cam_analyzer (« Carte &
passages ») et le model manager (ressources système hors sélection, `'no-selection'`). Garde :
`test_the_preview_section_shows_only_what_is_selected` (aucun `keepMediaSection: true` ;
contre-épreuve rouge par un fichier fautif jetable). ⏳ Deux restes dans `wama-inspector.js`, à
solder quand ce fichier, en cours ailleurs, sera libre (relevés à la revérification du même
jour) : la branche `keepMediaSection === true` n'a plus d'appelant ; et le libellé « Aperçu » y est
écrit une seconde fois (`fillPreview(card, 'Aperçu')`, l. 775 — recalée le 2026-10-31, le reste toujours vrai : branche `cfg.keepMediaSection` l.582) — le titre par défaut de la
section le porte déjà (`base.html`), que `_setPreviewTitle(null)` sait reprendre. ⚠ La clé de
déclaration reste `volet(medias=…)` : un identifiant français de l'API du volet (`SECTIONS`), qui
se renommera avec ses ~20 appelants, pas au détour d'un libellé.

---

## 3-bis. Le volet est DÉCLARATIF — contrat (livré 2026-08-22)

**Référence unique du mécanisme : `wama/common/utils/volet.py`** (le pourquoi y est écrit ; ne
pas le recopier ici). Patron suivi : celui de `_filter_bar.html` — une variable de contexte
déclarée côté vue, consommée par des `{% if %}`, contrat documenté à la source.

```python
from wama.common.utils.volet import volet, VOLET_AUCUN

context['volet'] = VOLET_AUCUN                    # aucun volet (17 pages transversales)
context['volet'] = volet(medias=False)            # retrait CIBLÉ : garde Paramètres + Actions
context['volet'] = volet(tete=True, medias=False, parametres=False, actions=False)   # accueil
```

| Clé | Effet |
|---|---|
| `medias` | section Médias **et** son satellite `#info-section` (hôte de l'inspecteur) |
| `parametres` · `actions` | les sections homonymes |
| `tete` | ne rend rien de plus — **garde le volet ouvert** pour une page qui n'a que `right_panel_top` |
| `actif` | **dérivée** : si fausse, pas d'`<aside>` du tout **et** `<body class="wama-sans-volet">` |

**Trois décisions, et leur raison :**

1. **Le défaut est « les trois sections ».** Les apps ne déclarent RIEN et ne changent pas d'un
   pixel — contrainte n°1 du chantier. C'est le context processor `volet_defaut` qui garantit
   un dict complet ; sans lui, `{% if volet.medias %}` sur une variable absente vaudrait faux
   et masquerait TOUT.
   ⚠ **Sauf pour une page du COMPTE, depuis le 2026-10-20** (Fabien : *« on met les champs en
   fonction du contenu de la page, pas de champ par défaut »*). Une page déclarée au registre
   des pages du compte (`app_registry.register_account_page`) n'a AUCUNE section sans
   déclaration : elle déclare ce qu'elle remplit. Mesuré le jour même : Partages,
   Notifications, Formats médias et Apps rendaient encore « Médias / Sélectionnez un fichier »,
   « Aucun paramètre disponible » et un cadre Actions vide. Apps déclare ses deux sections
   remplies ; Studio (hors compte) la sienne ; Backends ne déclare plus d'Actions vides. Garde :
   `tests_volet.AccountPagesHaveNoDefaultTest`, sur TOUTES les pages du registre — elle a trouvé
   Backends le jour de son écriture, qu'aucune liste ne citait.
   ⚠ **Et l'autre moitié, apprise le même soir** : le MODEL MANAGER est une page du compte
   (« Modèles ») qui REMPLIT ses trois sections sans les déclarer — il a perdu tout son volet
   (ressources, propositions à valider, actions) une fois le serveur relancé. Il déclare
   désormais `volet(medias=can_manage)`, et le garde vérifie aussi qu'une section qu'un gabarit
   de page du compte remplit est RENDUE (`test_a_section_the_page_fills_is_rendered`). *Retirer
   un défaut, c'est aussi retirer ce que des pages tenaient de lui sans le dire.*
2. **Une déclaration est toujours COMPLÈTE.** Un dict partiel masquerait les clés non citées
   (même cause). `volet()` remplit les quatre. L'alternative — un filtre maison
   `volet|section:'medias'` — a été écartée pour la raison que `_filter_bar.html` donne déjà :
   « un mécanisme de plus à connaître » pour un seul usage.
3. **Retirer l'`<aside>` ne suffit pas.** `body > .container-fluid` porte
   `margin-right: var(--fm-right-panel-width) !important` : sans la classe `wama-sans-volet`,
   on aurait laissé 360 px de bande morte — le décor déplacé, pas supprimé. **Mesuré** :
   corps 860 px → **1220 px** sur `registres`, 860 px inchangé sur `transcriber`.

⚠ **`cam_analyzer` DÉCLARE ses trois sections** au lieu d'en hériter (§5). Le rendu est le même
aujourd'hui ; la déclaration est ce qui garantit qu'un futur changement de défaut ne détruira
pas sa mini-carte Leaflet.

### Preuves — `wama/common/tests/tests_volet.py`

> *(Compte « 13 tests » retiré du titre le 2026-10-31 : le fichier en porte 44, en 9 classes —
> mesuré ; un compte recopié ici dérive. Les trois dernières lignes du tableau ont été ajoutées
> le même jour.)*

| Classe | Ce qu'elle garde |
|---|---|
| `ContratTest` | dict toujours complet · `actif` dérivée · le défaut EST l'historique |
| `DefautTest` | sans déclaration : les trois sections + `#info-section`, pas de classe |
| `DeclarationTest` | retrait ciblé · retrait total (aside ET classe) · `tete` seule |
| `PagesDAppTest` | **les 11 apps du catalogue** rendues à l'identique (pages réelles) |
| `PagesDeclarantesTest` | 10 pages transversales + connexion en visiteur + accueil + cam_analyzer |
| `AccountPagesHaveNoDefaultTest` | (2026-10-20) TOUTES les pages du registre des pages du compte : aucune section rendue avec le contenu par défaut ; une page du compte sans déclaration n'a aucune section |
| `PanelBricksTest` | (2026-10-28) les sections du volet en panneaux de la disposition commune, gardée par compte et par page (§3-ter ②) |
| `CentreBricksTest` | (2026-10-28) le centre d'une page d'app en briques — card d'entrée, progression, barre de file, file (§3-ter ④) |
| `PageControlsTest` | (2026-10-29) les contrôles de PAGE dans l'en-tête — cadenas de la disposition, aide « ? » — jamais dans une brique |

⚠ Le périmètre de `PagesDAppTest` est `APP_CATALOG`, **pas** `discoverable_apps()` : la
médiathèque expose un index mais est une surface transversale qui DÉCLARE. Les confondre
ferait échouer le test au moment même où le chantier avance.

## 3-ter. Le volet devient une ZONE DE BRIQUES — ✅ étape 1 (les surfaces), 2026-10-21

> Décision de Fabien, le 2026-10-21 : *« on passe tout WAMA progressivement en briques UI »* — le
> volet droit aussi, avec le même fonctionnement que la grille d'une surface : la mise en page
> d'origine **verrouillée par défaut**, le cadenas la rend modifiable, on replace, on relocke.
> Le volet est une **COLONNE**, pas une seconde grille libre (on y réordonne et on y règle la
> hauteur ; il a sa largeur à lui et se replie, `WamaPanels`). Les réglages en **deux colonnes**
> restent : c'est l'intérieur de la brique (`ParamGroup(columns=2)`), que déplacer ou
> redimensionner ne touche pas — et c'est désormais la LARGEUR DE LA BRIQUE qui fait passer à une
> colonne (requête de conteneur, `wama-surface.css`), plus celle de la fenêtre. Pas de repli
> automatique d'une brique au centre en mode Simplifié : la modale règle une card sans le volet,
> l'aperçu est dans la card, chaque volet se replie seul — l'agencement du mode Simplifié viendra
> plus tard (§7).

**Étape 1, livrée : le volet d'une SURFACE.** La page d'une surface déclare `volet(tete=True,
medias=False, parametres=False, actions=False)` (`surface_views.surface_page`) : l'assistant en
tête, puis la colonne `.wama-surface-panel` (`common/surface.html`, bloc `right_panel_top`). Ses
sections par défaut n'y montraient rien. Un emplacement déclare sa zone (`BrickSlot.zone`,
`grid` | `panel`) ; le noyau monte deux grilles gridstack (`acceptWidgets`), une brique glissée de
l'une à l'autre garde son élément — elle n'est jamais remontée — et la disposition gardée par
compte porte la zone de chaque place (`surfaces.clean_layout`). Une surface jamais disposée
s'ouvre **figée pour tous** (`surface_views._layout_of` ; seul le mode Simplifié l'était). Le
transcriber y retrouve son volet : actions, document, intervenants ; le centre au texte et au
temps. Gardes : `tests_surfaces.SurfaceLayoutTest`, scénario `common.surface_layout` (passage
d'un panneau dans la colonne, retour par « Disposition par défaut »).

**2026-12-21 — les VERSIONS et l'HISTORIQUE de la card au volet des pages d'application.** Deux
sections de plus (`volet.PANEL_SLOTS`, `versions` et `history`), qui portent les briques des pages
d'édition (`card_versions`, `card_history` — `revision_history` et `surface_actions` avant leur
renommage du même jour, `WAMA_COLLABORATION §7.0bis`) montées pour la card regardée (`volet.card_bricks`,
`WamaSurface.view`) ; contextuelles, retirables, remises par la palette. Domicile de la décision :
`WAMA_COLLABORATION §7.0bis`, « Décision 6 terminée ». Ce qui décide qu'une brique s'AJOUTE à une page
(question de Fabien du 2026-12-20) : sur une page d'application, rien ne s'ajoute — ses briques sont
celles qu'elle déclare, on les retire et on les remet (`volet._why_not`) ; sur une page d'édition, ce
dont la brique a besoin (`UIBrick.fits_*`, jugé par `Surface.fit`). ⏳ **Intention de Fabien (même jour),
rien de construit** : un sous-process AJOUTÉ par l'utilisateur au pipeline d'une app doit offrir à la
palette la brique d'interface qui lui correspond.

**Épingler un panneau en haut ou en bas de la fenêtre — ✅ 2026-10-26** (Fabien : *« locker le
transport en bas ou en haut de page pour qu'il ne défile pas avec la page »*). Le geste est au
noyau (`wama-surface.js`, bouton `.wama-brick-dock`), la brique le DÉCLARE (`dockable` ; à son
`registerBrick` jusqu'au 2026-12-24, au registre `UIBrick` depuis — le transport, `media_transport`, est la première). Le choix se garde avec la
disposition du compte (`docked: {emplacement: 'top' | 'bottom'}` — quatre bords le soir même,
ci-dessous —, validé par
`surfaces.clean_layout` : emplacements déclarés seuls, un bord hors `DOCK_EDGES` refusé). Le
panneau épinglé est fixé entre les gouttières des volets (`--wama-left-gutter` /
`--wama-right-gutter`, posées par `wama-panel-toggle.css`) et la page se décale de sa hauteur.
Garde : `tests_surfaces.SurfaceLayoutTest.test_a_docked_panel_is_kept_with_the_layout_of_the_account`.
⚠ Calé à `top: 0`, il passait SOUS l'en-tête fixe (relevé par Fabien le jour même, `95018c69`) :
il se cale entre l'en-tête et le pied, par les hauteurs que lisent déjà les volets
(`--fm-header-height` / `--fm-footer-height`).

**EMPILER des briques en un panneau, ÉPINGLER à QUATRE bords — ✅ 2026-10-26, le soir** (Fabien :
*« tout ce qui est lié au temps et à la lecture devrait pouvoir s'assembler en un module […] la
dissociation doit être dans le code, pas dans la présentation »* ; *« empiler/imbriquer des
briques pour les compacter en une seule, uniquement en affichage »* ; *« pour les zones fixes
latérales, on a qu'à le faire »*). Le noyau seul (`wama-surface.js`), aucune brique touchée :
- **Empiler** : chaque brique apporte une SECTION (titre + corps) ; « Empiler dans ce panneau »
  (icône calques, menu commun `WamaCardMenu`) fait passer un autre panneau — brique ou pile —
  SOUS celui-ci ; chaque section garde son titre, sa part de la hauteur et son état (le même
  élément : rien n'est remonté) ; flèches pour monter / descendre, « Détacher » pour sortir. La
  tête de la pile donne au panneau sa place et son épinglage. Gardé avec la disposition
  (`stacks : {tête: [{id, h}]}`, validé par `surfaces._clean_stacks` : une brique dans un seul
  panneau, un emplacement retiré oublié). Un geste de DISPOSITION : disposition modifiable
  seulement, défait par « Disposition par défaut » (qui garde, elle, l'épinglage : une
  préférence de lecture).
- **Épingler** à un bord : un menu de cinq choix (haut, bas, gauche, droite, « Dans la page »)
  au lieu du bouton qui faisait défiler deux bords — on choisit un BORD, jamais « sur place » au
  milieu de la page. Haut et bas : une bande qui garde sa hauteur dans la grille (≤ 45 % de la
  fenêtre) ; gauche et droite : une COLONNE fixe entre les bandes, sa largeur dans la grille
  (≤ 40 % de la zone centrale) ; deux panneaux sur un même bord se rangent l'un après l'autre.
  Le panneau épinglé QUITTE la grille — la page se referme derrière lui — et y retrouve sa place
  désépinglé (elle reste gardée dans la disposition). Une colonne n'a pas sa place sur une
  fenêtre de téléphone : le panneau y reste dans la page. Tout panneau s'épingle disposition
  modifiable ; figée, l'épingle ne reste que pour une brique qui la DÉCLARE (`dockable` : le
  transport) ou un panneau déjà épinglé — le rendu fini ne se couvre pas d'épingles.
- Ce qui ne change pas : la grille magnétique, la colonne du volet (`zone='panel'`), le centre qui
  défile, la disposition figée par défaut, le repli des volets.
- Gardes : `tests_surfaces` (piles et quatre bords au serveur, poids d'une pile en V8, calage
  sous l'en-tête et au-dessus du pied sur le CSS servi) ; scénario nocturne
  **`common.surface_stack`** (9 gestes sur la page servie : empiler les MÊMES briques, épingler en
  bas puis à gauche mesurés à l'écran, la page qui se referme, rechargement, tête descendue qui
  garde l'épinglage, détacher, désépingler), à côté de `common.surface_layout` (9/9, rien n'a
  reculé) ; trois contre-épreuves rouges (empilement neutralisé, panneau laissé dans la grille,
  colonne calée à 0).
- Revérifié sur le live relancé le 2026-10-27 : le noyau lit ses bornes de la surface
  (`Surface.to_dict` : `max_rows`, `dock_edges` — il recopiait `400` et la liste des bords,
  `test_the_kernel_reads_the_bounds_the_server_applies`) ; `common.surface_stack` passe à
  **12 gestes** — FIGÉE, la pile épinglée reste à son bord sans ses outils d'atelier et
  l'épingle quitte les panneaux ordinaires ; **« Disposition par défaut » défait les piles et
  GARDE l'épinglage** (une préférence de LECTURE, comme figée) ; sur un téléphone la colonne
  reste dans la page sans rien réécrire —, trois contre-épreuves de plus, rouges, jouées dans le
  navigateur du scénario (noyau et feuille réécrits par `page_hook`, rien sur le disque).
- **Le CADRE des bords — ✅ 2026-10-27** (Fabien : *« quand je clique sur un bouton pour
  désempiler, les briques UI fixes se retrouvent de nouveau masquées derrière le pied de page.
  Il faudrait mettre une garde permanente […] trouver une solution universelle »*). Reproduit sur
  le live (correction du transcriber, ligne de temps + transport + écriture épinglés en bas) :
  après « Détacher », et à tout rechargement, la bande retombait à **46 px** collée au pied — sa
  hauteur était MESURÉE (`offsetHeight`) sur un panneau reconstruit à l'instant, qui n'avait encore
  que la hauteur d'une cellule. Deux corrections, au noyau seul :
  1. **un seul élément fixe**, `.wama-dock-frame`, borné par l'en-tête, le pied et les deux volets
     (`--fm-header-height`, `--fm-footer-height`, `--wama-left-gutter`, `--wama-right-gutter` — les
     marges que lit la frontière des volets) ; quatre RÉGIONS (haut, bas, gauche, droite), où un
     panneau épinglé est DÉPLACÉ comme il passe de la grille à la colonne du volet. Recouvrir
     l'en-tête, le pied ou un volet ouvert n'est plus une erreur à éviter : la place n'existe pas.
     Le calcul de décalage panneau par panneau (`--wama-dock-offset`) est retiré ; la page s'écarte
     de la taille des régions (`ResizeObserver`) ;
  2. **la taille se LIT dans la place de grille** (rangées × cellule, colonnes × largeur de
     colonne), jamais mesurée sur l'élément.
  Gardes : la **garde permanente** du scénario `common.surface_stack` mesure la zone sûre sur les
  ÉLÉMENTS RÉELS (l'en-tête, le pied, chaque volet affiché — jamais les variables que le cadre
  lit) après CHAQUE geste et chaque ouverture, et qu'aucune brique épinglée n'est écrasée sous son
  titre ; un geste de plus rejoue le défaut (empiler un 3ᵉ panneau dans une pile épinglée, le
  détacher, recharger) — **14/14** sur le live ; `test_a_docked_panel_stops_at_the_header_and_the_footer`
  (le cadre est le SEUL `position: fixed` de la feuille, la taille lue et non mesurée). Sept
  contre-épreuves rouges : taille remesurée, cadre calé au bas de la fenêtre, cadre calé sous le
  volet (dans le navigateur) ; second élément fixe, cadre non borné, taille mesurée, panneau hors
  de sa région (texte lu muté en mémoire).
- **Des LIGNES de panneaux côte à côte — ✅ 2026-10-27** (Fabien : un petit élément « se placerait
  à côté, collé au transport » ; l'écriture à la lecture reste un OUTIL à part, posée à côté du
  transport — les « quatre niveaux » de `common/surfaces.py`). `docked` devient
  `{bord: [[panneau, …], …]}` (`surfaces._clean_docked`) : en haut et en bas des lignes ordonnées
  de panneaux côte à côte, à gauche et à droite des colonnes — une LISTE, le stockage (jsonb) ne
  gardant pas l'ordre des clés. L'ancienne forme `{id: bord}` est relue côté serveur
  (`_layout_of` passe par `clean_layout`) ; la relecture côté page, tenue le temps de la relance
  du live, est retirée à la revérification du même soir — un seul chemin. Une ligne prend la hauteur de son plus grand panneau,
  lue dans la grille ; une brique DÉCLARE sa largeur de ligne (`rowWidth` à son
  `registerBrick` — l'écriture à la lecture : `17rem`), prise quand elle PARTAGE sa ligne, seule
  elle la remplit. Geste : le menu de l'épingle propose « À côté de « X » » pour chaque panneau
  déjà épinglé (« Dans la colonne de » à gauche et à droite). Gardes :
  `test_pinned_rows_put_a_panel_beside_another` (V8 sur le noyau servi), la forme et l'ancienne
  forme au serveur ; `common.surface_stack` **15/15** (geste « à côté » : même ligne, collé à
  droite, gardé comme une ligne) et `surface_layout` 9/9 sur un serveur jetable (le live sert
  l'ancien Python jusqu'à sa relance) ; deux contre-épreuves rouges de plus (« à côté » ignoré,
  taille remesurée). Vu à l'écran sur la correction du transcriber : ligne de temps, puis transport
  + écriture sur une ligne, au-dessus du pied, rendus tels quels au rechargement.
- **Le GLISSER-DÉPOSER vers les bords — ✅ 2026-10-27** (Fabien : *« par simple drag&drop aux
  extrémités de la zone centrale (haut/bas/gauche/droite), on visualise directement si l'élément
  va se fixer […] et de même pour l'empilement, avec la possibilité d'empiler aussi
  latéralement »*). Pendant qu'on glisse un panneau — de la page (le glisser de gridstack,
  inchangé) ou déjà épinglé (par son titre) —, les bandes des bords s'éclairent (celle qui
  épinglerait plus fort), au-dessus d'un panneau épinglé son CENTRE empile et ses CÔTÉS posent à
  côté (avant ou après lui ; dessus et dessous dans une colonne), et une pastille DIT ce que fera
  le lâcher (« Épingler en bas de la fenêtre », « À côté de « Transport » », « Empiler dans… »,
  « Remettre dans la page »). Lâché ailleurs, un panneau épinglé revient dans la page ; relâché
  sur lui-même, il reste. Le lâcher passe par les MÊMES gestes que les menus (`Docks.put`,
  `join`) ; le pointeur est suivi par la brique commune `WamaGestures.track` (souris, stylet,
  doigt) — l'événement `drag` de gridstack ne part qu'aux changements de cellule, mesuré arrêté à
  200 px du bord visé. Repères et pastille vivent DANS le cadre : ils ne passent pas plus sous
  l'en-tête qu'un panneau. Disposition figée : rien ne se glisse. Dans la page, la grille
  magnétique garde la main. Gardes : `test_dragging_a_panel_to_an_edge_goes_through_the_common_gestures`
  et le « avant » au V8 ; `common.surface_stack` **19/19** — quatre glisser réels à la souris
  (au bord du haut, à côté, rendu à la page, empilé), chacun vérifié sur ce que la page MONTRAIT
  avant le lâcher puis sur ce qui est gardé ; deux contre-épreuves rouges (lâcher ignoré, pointeur
  non suivi). Vu à l'écran sur la correction du transcriber.
- **Une ligne épinglée se retaille sur place, et prend la taille de son PREMIER panneau — ✅
  2026-10-28** (Fabien : « règle les limites 1 et 3 »). La taille du plus GRAND laissait un vide
  sous le transport quand l'écriture à la lecture, plus haute, se posait à côté : ce qu'on pose
  « à côté » s'aligne désormais sur ce qui était là. Une POIGNÉE au bord intérieur de chaque ligne
  (côté page) la retaille : la taille suit le pointeur, s'aligne au lâcher sur la grille (rangées
  pour une bande, colonnes pour une colonne) et se garde dans la place du premier panneau — la
  même source que sa taille, celle qu'il retrouve rendu à la page. Absente d'une disposition
  figée. Code : `wama-brick-layout.js` (`resizeRow`), la brique commune de la disposition depuis
  `4a96042b`. Gardes : `test_a_pinned_row_takes_its_first_panel_size_and_resizes_in_place` ;
  `common.surface_stack` **21/21** sur le live (retailler par la poignée ; à côté d'un panneau plus
  bas) ; deux contre-épreuves rouges dans le navigateur (taille du plus grand, poignée qui ne
  garde rien).
- **Empiler DANS LA PAGE par le titre — ✅ 2026-10-28** (Fabien : « créer un empilement de briques
  UI […] au lieu de figer puis empiler ») : glisser le titre d'un panneau sur celui d'un autre les
  empile dans la page, à la place qu'avait la cible au début du geste ; la pile s'épingle ensuite
  d'un seul geste (vers un bord). Le TITRE et non le corps : la grille écarte le panneau qu'on
  survole. La cible se trouve là où est le titre OU là où il était au début du geste, et reste
  saisie à quelques pixels près (`pageTitleUnder`, `TARGET_HOLD`). Ailleurs, la grille garde son
  magnétisme et ses espaces (la limite « à côté seulement dans une bande » est un comportement
  voulu, décision du même jour). Gardes : assertions du noyau (`tests_surfaces`) ;
  `common.surface_stack` **22/22**, cinq passages verts d'affilée ; contre-épreuve rouge (titre
  neutralisé). ⚠ La première version ne visait que le titre à sa position du moment : rouge un
  passage sur deux, la grille poussant la cible avant que le pointeur ne l'atteigne.
- ✅ **Le mode simplifié RETIRÉ — 2026-10-27** : bouton des volets dans l'en-tête, « Joindre »
  dans le chat, accueil à largeur de téléphone mesuré (§7).
- ⏳ **Suite décidée le 2026-10-27** (Fabien) : ④ les boutons d'atelier remplacés par UN menu « ⋯ »
  (gardé pour la disposition figée, le clavier, le tactile et les scénarios) — **après** que Fabien
  a essayé le glisser-déposer : « si on arrive à gérer tout ça en drag&drop, es-tu ok pour retirer
  les boutons qui feraient doublon ? ».
- ✅ Reste de `WAMA_DATA_WORLD §8.2 ⑤` (« layout dockable + détachement en vraie fenêtre ») : un
  panneau DANS UNE AUTRE FENÊTRE — fait le 2026-10-28, voir plus bas.
- **Étape ②, 1ᵉʳ geste — la DISPOSITION devient une brique commune ✅ 2026-10-28.** Les pages
  d'apps ne sont pas des surfaces (on n'y édite pas un élément) mais leur volet doit prendre les
  mêmes gestes : grille et colonne du volet, figer, empiler, épingler, glisser vers les bords,
  disposition gardée par compte. Ce code vivait dans le noyau des surfaces, mêlé à l'édition
  (`wama-surface.js`, 1 374 lignes : l'édition jusqu'à la ligne 500, la disposition ensuite) ; il
  en sort **tel quel** dans `common/js/wama-brick-layout.js` (`WamaBrickLayout.create`, `docks`,
  `scaleWeights`) — seuls changent les noms de ce qu'on lui passe (la surface déclarée devient
  `slots`, `columns`, `maxRows`, `dockEdges`, la route `url`), relevé par un diff du code déplacé.
  Le noyau (511 lignes) lui passe ce que la surface déclare et monte chaque brique dans le cadre
  qu'elle pose (`mount(rec)`) ; la disposition ne connaît ni `ctx`, ni la valeur éditée, ni
  l'enregistrement. Gardes : `test_the_layout_is_a_common_brick_the_kernel_mounts` (une seule
  maison : aucun code de grille dans le noyau, rien de la surface dans la disposition, chargée
  avant le noyau), les gardes existantes repointées sur le nouveau fichier (V8 sur la copie
  servie). Mesuré avant ET après sur un serveur jetable : `common.surface_layout` 9/9,
  `common.surface_stack` 19/19, parité de l'éditeur 71/71. ⚠ À froid, le premier scénario peut
  échouer à l'attente de 20 s (le serveur jetable met ~45 s à servir sa première adresse) :
  rejoué à chaud, il passe — un artefact de démarrage, pas une régression.
- **Étape ②, 2ᵉ geste — les SECTIONS DU VOLET des pages deviennent des panneaux ✅ 2026-10-28**
  (Fabien : « tu peux poursuivre les sections du volet »). L'assistant, le bloc de tête, Aperçu,
  Infos, Paramètres et Actions sont chacun un panneau de la disposition commune : on les réordonne,
  on les retaille, on les empile, on les épingle à un bord de la zone centrale (Paramètres en bas,
  sur toute la largeur, par exemple), et la disposition se garde par compte et PAR PAGE (la clé de
  page était l'espace de noms de sa route, `common` pour le journal et le calendrier ; depuis le
  2026-12-30, une clé par page : `common-journal`, `volet.page_key_of`).
  - **Le rendu par défaut ne change pas** : tant que le compte n'a rien disposé, le volet reste
    celui d'avant et la grille n'est même pas chargée. Le cadenas du titre du volet (« Modifier la
    disposition du volet ») la monte ; figée sans geste, la disposition redevient au rechargement
    le volet d'avant. Une page disposée reçoit la grille tout de suite, pour ne pas sauter au
    chargement.
  - **La section est DÉPLACÉE telle quelle** dans son panneau : mêmes éléments, mêmes
    identifiants. L'inspecteur et les apps qui la remplissent n'en savent rien
    (`wama-inspector.js` n'est pas touché). Figée, la colonne garde l'allure du volet d'avant : ni
    fond ni cadre, le titre de la section.
  - **Hauteurs** : ~~chaque section a une hauteur par défaut déclarée ; son contenu défile dans le
    panneau, et l'utilisateur le retaille~~ — **depuis le 2026-10-30, chaque section est à la
    HAUTEUR DE SON CONTENU** (`PanelSlot.fit`, le mécanisme des briques du centre, `refit` de
    `wama-brick-layout.js`) et la colonne défile d'un seul tenant (`#right-panel-content`). Demande
    de Fabien : *« sinon on se retrouve avec du scroll dans toutes les briques. C'est ingérable pour
    l'utilisateur »*. Mesuré avant, sans card : réglages 446 px montrés sur 1 158 (anonymizer),
    1 871 (transcriber), 1 231 (imager) ; assistant 400 sur 531, en plus du défilement de sa
    conversation. Après : chaque corps = son contenu (transcriber 1 872/1 872), la dernière brique
    atteinte en faisant défiler le volet. Le module monte la section dans une ENVELOPPE
    (`.wama-panel-body`) : c'est elle que gridstack mesure, marges comprises — le corps nu
    oubliait les siennes. Seule la conversation de l'assistant garde son défilement (un fil).
    Gardes : `tests_volet.…test_every_section_of_the_panel_follows_its_content_height`, et un
    geste de `common.panel_layout` (contenu +300 px → le panneau suit sans défiler, puis revient) ;
    contre-épreuves rouges (déclaration sans `fit`, section sans enveloppe, observateur retiré au
    navigateur → 279 px cachés).
    **Étendu le 2026-10-31 aux briques du volet des PAGES D'ÉDITION** (Fabien : *« avoir un scroll
    dans une section d'un volet qui scrolle, ce n'est pas une bonne idée »*). Mesuré sur témoins :
    correction du transcriber, « document » 216/258 → 262/262 ; partition du composer,
    « versions » 276 px fixes → 92. Limite connue : la hauteur se compte en rangées de 46 px, une
    brique garde jusqu'à une rangée de vide sous son contenu (changer la rangée casserait les
    dispositions gardées).
    ⚠ **Corrigé à la revérification du même jour** — la première écriture posait la règle TROIS
    fois (`PanelSlot.fit` en dur, `BrickSlot.fit` dérivé de la zone DÉCLARÉE, une enveloppe
    `.wama-fit-body` dans le noyau des surfaces) et la figeait sur la zone déclarée : une brique de
    la grille glissée dans le volet y gardait sa hauteur et défilait (le cas même que Fabien
    écartait), une brique du volet glissée au centre continuait de suivre son contenu. **La règle
    vit désormais UNE fois, dans la disposition commune** (`wama-brick-layout.js`,
    `followsContent`) : déclarée (`slot.fit`, les briques du centre) OU posée dans la colonne du
    volet, selon la zone où elle EST — recalée au montage, quand son contenu change, quand elle
    change de zone, quand la disposition se fige. La MESURE couvre tous les enfants du corps
    (`contentHeight`) : `resizeToContent` de gridstack ne lit que le premier, et une enveloppe
    universelle aurait retiré leur défilement à la partition et aux segments (`body.scrollTop`).
    Gardes : `tests_surfaces.RegistryTest.test_a_brick_of_the_panel_follows_its_content_height`,
    `tests_volet` (centre, volet) et un geste de `common.surface_layout` (la brique Actions glissée
    de la grille au volet y suit son contenu) ; contre-épreuves au navigateur ROUGES (règle de zone
    retirée : les deux scénarios ; mesure du seul premier enfant : la surface, 33 px cachés).
  - **Une section que la page masque retire son panneau** sans laisser de trou (l'aperçu et les
    infos, tant que rien n'est sélectionné), et il revient à son RANG, quel que soit l'ordre où la
    page montre ses sections (`setShown`). Retiré, il reste dans le document : l'inspecteur le
    retrouve par son identifiant.
  - **Une page qui a sa propre disposition ne reçoit pas celle-ci** : une surface (sa colonne est
    déjà une zone de sa grille) et le cam_analyzer (étape ③, « il déclare, il n'hérite pas »)
    déclarent `volet(…, arrangeable=False)`.
  - **Code** : `common/utils/volet.py` (`PANEL_SLOTS`, `page_key`, `layout_of`, `layout_config`),
    route `common:panel_layout` (`common/panel_views.py`, validée par `surfaces.clean_layout`, la
    règle des surfaces), `common/js/wama-panel-layout.js`. Le module de disposition gagne trois
    choses, sans changer les surfaces : une page SANS grille au centre (la colonne seule), l'endroit
    du cadre des bords (`frameHost`) et `setShown`.
  - **Gardes** : `tests_volet.PanelBricksTest` (11 tests : sections déclarées une fois au serveur,
    défaut sans grille, disposition par compte et par page, validation par la règle des surfaces,
    clé de page, pages exclues, V8), cinq contre-épreuves rouges ; scénario nocturne
    **`common.panel_layout`** (13 gestes sur le journal : ouvert tel qu'avant, colonne de panneaux,
    aperçu et infos retirés puis remis dans l'ordre, card cliquée, épinglé en bas entre le pied et
    le volet, gardé au rechargement et par « Disposition par défaut », rendu à la colonne, figé →
    le volet d'avant), quatre contre-épreuves rouges dans le navigateur (panneau détaché du
    document, rang ignoré, brique qui ne suit plus sa section, grille montée d'office). Non-recul
    des surfaces mesuré après : `common.surface_layout` 9/9, `common.surface_stack` 22/22, parité de
    l'éditeur 71/71.
  - ⚠ **Défauts trouvés en le faisant**, tous deux corrigés avant le commit : un panneau retiré
    sortait du document, et l'inspecteur ne retrouvait plus l'aperçu pour le remontrer ; et les
    infos revenaient AU-DESSUS de l'aperçu (l'inspecteur montre l'un puis l'autre, la grille posait
    le second sous le premier arrivé).
  - **Revérification du même jour** : le module chargeait la grille par son propre `loadScript`,
    la TROISIÈME copie privée du geste (après le chat de l'assistant et l'ajout à la
    médiathèque), et sa feuille comme la main virtuelle. Réunis dans la plomberie commune,
    `WamaApp.loadScript` / `WamaApp.loadStyle` (`wama-app-base.js`), les quatre appelants passés
    par eux, vérifiés au navigateur (le ⚙ du chat sur le journal, l'import de la médiathèque, la
    grille du volet) ; garde `tests_script_loader` (aucun JS de WAMA ne crée sa balise `<script>`
    ou `<link>`), contre-épreuve rouge par un fichier jetable.
  - ~~**Pas fait** : replier une section~~ ✅ 2026-12-23, le chevron de tout titre (§3-ter, « REPLIER une
    brique à son titre »). L'avatar garde son propre repli (`avatar_collapsed`). ~~Ouvrir un panneau dans une autre
    fenêtre (`WAMA_DATA_WORLD §8.2 ⑤`, la suite prévue)~~ ✅ 2026-10-28, ci-dessous.

- **Un panneau DANS UNE AUTRE FENÊTRE ✅ 2026-10-28** (`WAMA_DATA_WORLD §8.2 ⑤` ; Fabien : « on
  passe à l'ouverture d'un panneau dans une autre fenêtre ») — un second écran porte le transport,
  l'aperçu ou une vue pendant que la page reste sur le premier. Menu de l'épingle, « Dans une autre
  fenêtre » (pas sur un téléphone), pour tout panneau : d'une surface comme du volet.
  - **Le panneau est DÉPLACÉ, pas recréé** : la brique garde son code, son état et l'axe partagé ;
    rien n'est à synchroniser, d'où aucun canal entre fenêtres (le `BroadcastChannel` qu'envisageait
    `WAMA_DATA_WORLD §8.1` n°11 n'a pas servi). La fenêtre reprend le thème et les feuilles de la
    page, une barre la nomme et porte « Remettre dans la page ».
  - **Deux relais** : un geste fait dans la fenêtre (pointeur, clavier) est rejoué sur la page, où
    les briques l'écoutent — sauf une frappe que garde l'élément qui a le focus (un champ, un bouton
    qu'on active d'Espace : la règle du clavier commun, `WamaKeys.focusKeeps`, depuis le 2026-12-05 ;
    seul un champ la gardait avant) ; et la page retrouve
    par son identifiant un élément parti dans la fenêtre (l'inspecteur remplit l'aperçu du volet).
  - **Le retour** : fermer la fenêtre, ou « Remettre dans la page », rend le panneau à sa place —
    son rang dans la colonne, son bord s'il était épinglé ; « Disposition par défaut » rappelle
    toutes les fenêtres ; quitter la page les ferme. **Rien ne se garde** : un navigateur n'ouvre une
    fenêtre qu'au geste de l'utilisateur, une fenêtre ne peut donc pas se rouvrir au rechargement.
  - **Code** : depuis le 2026-12-15 (sixième marche de l'interface d'agencement, plus bas), dans
    l'interface commune `wama-layout.js` : `WamaLayout.windows` (ouvrir, garder, rendre à sa place)
    et le trajet `WamaLayout.popup` — fenêtre, `carry` qui y déplace l'élément, `relay`, retour à
    la fermeture ; la palette des briques, brique comme les autres depuis le 2026-12-25, en hérite ; le moteur ne
    fournit que `lift` / `bringBack`. `wama-surface.css` (`body.wama-panel-window`). *(Corrigé le
    2026-12-16 : la ligne citait `wama-brick-layout.js` et `WamaBrickLayout.popup`.)*
  - **Vu au navigateur** : le transport de l'éditeur du transcriber dans une fenêtre — Espace frappé
    dans la fenêtre lance la lecture (horloge 0:01 / 1:00), il revient à la fermeture ; l'aperçu du
    volet du journal dans une fenêtre suit la card cliquée dans la page (un fichier puis l'autre),
    disparaît quand rien n'est sélectionné, revient à son rang (assistant, aperçu, infos).
  - **Gardes** : `PanelBricksTest.test_a_panel_opens_in_another_window_and_keeps_working` ;
    `common.panel_layout` **16/16** (fenêtre ouverte et panneau retrouvé, touche relayée mais pas
    une frappe de champ, retour au rang) ; trois contre-épreuves rouges dans le navigateur (relais
    retiré, identifiant non retrouvé, panneau non rendu). Non-recul : surfaces 9/9 et 22/22, parité
    de l'éditeur intacte.
  - ⚠ **Limites, connues** : un menu ouvert depuis la fenêtre (vitesse, choix d'une brique)
    s'ouvrirait dans la page — les outils de disposition y sont masqués, les menus propres d'une
    brique non ; une brique qui regarde où est le FOCUS dans la page (la liste des segments au
    clavier) ne suit pas le clavier de la fenêtre ; les animations de la fenêtre battent au rythme
    de la page — page réduite ou cachée, le navigateur les ralentit ; sur un écran d'une autre
    densité de pixels, un canevas dessiné pour la page peut paraître flou.

- **Étape ④ — le CENTRE des pages d'apps en briques ✅ 2026-10-28** (Fabien : « lance ④ », et
  « la barre de tri/filtrage/recherche/disposition » distinguée de la file : c'est déjà une brique
  commune). Quatre briques, dans la MÊME disposition que le volet — une grille au centre, la
  colonne à droite, une brique passe de l'une à l'autre en la glissant, comme sur une surface :
  la **card d'entrée**, la **progression globale**, la **barre de la file**, la **file**.
  - **Trouvées par leur pièce commune, sans rien écrire par app** : `_new_item_card_v4.html`,
    `_global_progress.html`, `_toolbar.html` (enveloppe « file », posée par `_queue.html`) et
    `_queue.html` posent `data-wama-brick` (et `data-wama-brick-domain`). Les jumelles générées
    les ont donc aussi. Pas la card que le Studio rend dans un nœud (`compose_only`), ni une barre
    montrée hors d'une file (le catalogue des briques UI).
  - **Déclarées au serveur** (`volet.centre_slots`, `CENTRE_BRICKS`) : un jeu par DOMAINE pour une
    app à onglets (imager, enhancer : `queue-image`, `queue-video`…), lu de `app_modes` ; une seule
    disposition par page et par compte (`volet.declaration` = sections du volet + briques du
    centre), donc la même route `common:panel_layout` et la même règle `clean_layout`. Une
    disposition gardée avant ce jour reste valable : les briques du centre y prennent leur place
    déclarée. Chaque brique est nommée par sa clé au REGISTRE des briques (`surfaces.BRICKS`) —
    `entry_card`, `global_progress`, `toolbar`, `queue` —, d'où vient aussi le titre de son
    panneau ; la barre d'outils et la progression y sont entrées ce jour-là comme briques de page
    (revérification : la première version recopiait leurs titres à côté du registre, et la barre,
    commune aux files et aux registres, n'y figurait pas).
  - **Sur la page** (`wama-panel-layout.js`) : la grille se pose à la place de la première brique,
    ou sous les onglets ; chaque brique y est DÉPLACÉE telle quelle (mêmes identifiants, le JS des
    apps n'en sait rien), dans l'ordre de LA page (l'avatarizer montre la progression avant la
    card). Un onglet de domaine masqué retire ses briques, son retour les rend à leur rang
    (`setShown`). Un titre posé juste avant une brique (« File d'attente images ») part avec elle.
    La barre de la file, séparée de sa file, garde SA file (sa portée « frère suivant » est nommée
    avant de les séparer) ; la visionneuse navigue dans la file de la card, plus dans son onglet
    (`media-preview.js`).
  - **À la hauteur du contenu** : la card, la progression et la barre suivent ce qu'elles montrent
    (`PanelSlot.fit`, `wama-brick-layout.js` : `refit` par `resizeToContent` de gridstack, au
    montage, quand le contenu change — une card dépliée — et quand la disposition se fige) ; on les
    déplace et on règle leur largeur. La file garde une hauteur qu'on règle. Figée, la grille du
    centre perd marges et cadres : la page a l'allure d'avant (mesuré : la marge de gridstack et le
    cadre coûtaient 14 px, la barre de la file passait sur deux rangées de 46 px).
  - **Le cadenas** du titre du volet dit désormais « Modifier la disposition de la page » là où il
    y a un centre.
  - **Gardes** : `tests_volet.CentreBricksTest` (5 tests : déclaration par domaine, marques posées
    par les pages d'apps et toutes déclarées, ni le Studio ni une barre hors file, places gardées
    et validées, montage) ; contre-épreuve rouge (`centre_slots` inerte → 2 rouges) ; scénario
    nocturne **`common.centre_layout`** (26 gestes sur une app d'un domaine et une app à onglets :
    ouvert tel qu'avant, panneaux dans l'ordre de la page, titres partis avec leur bloc, hauteurs
    au contenu — modifiable et figée —, la barre garde sa file, la file en tête gardée et
    rechargée, une section du volet au centre, l'autre onglet, « Disposition par défaut », figée →
    la page d'avant) ; sept contre-épreuves rouges dans le navigateur (portée de la barre, onglet
    suivi, ce que mesure `fit`, `refit`, titre, une retouche de hauteur comptée comme geste,
    briques collées). Non-recul : `common.panel_layout` 16/16, surfaces 9/9 et 22/22, parité de
    l'éditeur intacte.
  - ⚠ **Défauts trouvés en le faisant**, corrigés avant le commit : la retouche de hauteur d'une
    brique `fit` était gardée comme un geste (« Disposition par défaut » ne revenait plus au
    déclaré) ; des briques déclarées collées se chevauchaient en grandissant et gridstack les
    permutait (d'où des places espacées, que la grille remonte) ; l'option `sizeToContent` de
    gridstack, d'abord posée, n'ajoutait rien à `refit` (sa contre-épreuve restait verte) : retirée.
  - ⚠ **Limites, connues** : ~~la progression AUDIO de l'enhancer est écrite à la main dans sa page
    (pas `_global_progress.html`) : elle n'est pas une brique et reste au-dessus de la grille sous
    son onglet~~ — soldée le 2026-11-01 (`ROUTE §11 #42` ②, `REMOVAL_LEDGER R196`) : la barre de
    chaque domaine est la pièce commune, marquée de son domaine (`data-wama-brick-domain`), à
    l'enhancer (audio) comme à l'imager (vidéo, qui avait la même limite sans qu'elle soit notée). La jumelle
    `translator_01` (bac à sable, non versionnée) rend encore sa file à la main : régénérée, elle
    prend `_queue.html`. Une page sans volet n'a pas de cadenas, donc pas de centre à disposer.
- ✅ **Les RACCOURCIS CLAVIER attachés aux briques — étapes 0 et 1, 2026-10-29** (demande de Fabien
  du 28/10, « en gardant intacts ceux d'aujourd'hui » ; l'éditeur du transcriber sert de modèle,
  « le transport doit être toujours actif avec les touches JKL par défaut »).
  - **Inventaire (28/10)** : aucun registre ; une vingtaine de modules écoutent le clavier chacun
    de son côté ; l'aide d'une surface se recollait de phrases écrites dans chaque brique (`help`).
    `WAMA_DATA_WORLD §4.4` laissait ouverte la question « qui possède une touche » et écartait le
    modèle de BIND (« tout le monde réagit »).
  - **La règle décidée (29/10)**, de la portée la plus étroite à la plus large : un **champ** où
    l'on écrit garde ses touches ; la **brique qui a la main** (dernier clic ou frappe chez elle)
    les siennes ; une brique **prioritaire** — le transport — reçoit les siennes partout ailleurs
    sur la page ; une touche que nul ne déclare ne fait rien.
  - **Étape 0** (`TRANSCRIBER_CORRECTION` 2h) : le transport prioritaire au clavier — un bouton
    cliqué ne lui prend plus Espace, J/K/L, Début/Fin (régression du 20/10 mesurée au navigateur) ;
    atteint au clavier, il garde Espace ; **Ctrl+Espace** joue même en saisie.
  - **Étape 1 — déclarés au registre** : `UIBrick.shortcuts` (`Shortcut` : les touches, l'action,
    la portée `field` / `brick` / `page`, l'option d'emplacement qui le conditionne, le module qui
    le traite quand ce n'est pas un script de la brique). Huit briques de surface déclarent : le
    transport, la ligne de temps (outil Bornes), les segments, l'écriture à la lecture, la
    partition, l'image et ses zones, les actions (annuler / rétablir de l'historique commun). La
    **brique Actions** liste ces déclarations, une ligne par raccourci et brique par brique
    (`ctx.shortcuts()`), puis les gestes de souris que chaque brique décrit encore (`help`, d'où les
    touches sont retirées) ; le **catalogue des briques** les montre sur la card de chacune.
    Les portées DISENT ce qui est : la Navigation des segments écoute toute la page aujourd'hui,
    elle est donc déclarée `page`.
  - **Gardes** : `tests_surfaces.BrickShortcutsTest` — chaque touche déclarée est testée par le code
    de sa brique (présence ; le comportement, c'est la parité), portées connues, deux briques
    prioritaires d'une même surface ne réclament jamais la même touche (contre-épreuve interne), la
    surface sert les déclarations ; contre-épreuve : une touche déclarée que le code ignore → rouge.
    `tests_ui_bricks_page` : la card du catalogue. Parité de l'éditeur **75/75** au navigateur, la
    liste vue rendue dans la brique Actions (cinq groupes, aucun débordement).
  - **Écart doc ↔ code corrigé** : `CARD_DESIGN.md` annonçait ←/→ dans la file ; seul ↑/↓ y est géré.
  - ✅ **Étape 2 — le module unique, 2026-10-29** : `wama-keys.js` (monté par `base.html`, juste
    après `wama-app-base.js`) reçoit les frappes et applique la règle : une touche déjà prise plus
    près du focus (`defaultPrevented` : un champ, le panneau des notifications, une brique en
    capture) ou frappée sous une COUCHE ouverte (modale, panneau en dialogue — relevé en capture,
    Bootstrap fermant la modale avant que la frappe ne remonte) n'est pas redistribuée ; une saisie
    ne passe que les touches déclarées `typing` (Ctrl+Espace) ; un contrôle garde les siennes (la
    règle de l'étape 0 y a déménagé) ; puis la brique qui a la main (`scope: 'brick'`), puis les
    prioritaires (`'page'`). Le premier qui prend arrête la frappe ; un **observateur** suit sans
    prendre. Inscrits : le **transport** (prioritaire), l'**inspecteur** (↑/↓, Entrée/Espace,
    Échap), la **file** — Ctrl+A à elle ; la **pile** SUIT la card choisie (elle réagissait de son
    côté à ↑/↓ : désormais elle prend la card de l'inspecteur, les deux ne peuvent plus diverger) ;
    la sélection multiple se relâche avec l'abandon de l'inspecteur (Échap).
    - **Mesuré au navigateur AVANT** (file du transcriber, compte de test) : ↓ dans le panneau des
      notifications déplaçait aussi la card (2795 → 2794) ; Échap qui le fermait désélectionnait
      la card ET vidait la sélection multiple ; Échap qui fermait une modale vidait la sélection
      (2 → 0). Pile + inspecteur : deux réactions à ↓, mais d'accord (pas d'écart visible).
      **APRÈS** : les trois défauts partis, la pile suit toujours.
    - **Déclarées au registre** aussi les briques de PAGE : la file (Ctrl+A ; Échap et ↑/↓ en
      `follows`), l'inspecteur, la visionneuse (une couche : elle garde son clavier). La garde
      « deux prioritaires ne réclament pas la même touche » vaut désormais aussi pour les briques
      de page, qui partagent toute page d'app (un `follows` ne réclame rien).
    - **Gardes** : `KeyDispatcherTest` (V8 : premier preneur seul, observateur informé ; touche
      prise plus près ou sous une couche jamais distribuée ; saisie ; la main avant les
      prioritaires) ; scénario nocturne **`common.keyboard_owners`** (5 gestes) — contre-épreuve
      rouge en servant au seul navigateur un module qui ignore couche et touche prise (mutation
      posée une fois, les trois défauts reviennent). Non-recul : sélection de la file
      (`transcriber.queue_dnd`, `anonymizer.queue_dnd`), visionneuse (`common.preview_navigation`,
      35 gestes), inspecteurs coexistants, parité de l'éditeur 75/75.
    - ⚠ **Pas encore inscrits** (ils gardent leur propre écoute, sans conflit mesuré) : les
      ~~segments, la ligne de temps, l'écriture à la lecture~~, ~~la partition~~ (étape 3), ~~l'image et ses zones~~ (étape 3),
      ~~l'historique~~ (étape 3), ~~le menu de card~~ (étape 3), ~~la visionneuse~~ (étape 3), ~~le cam_analyzer~~ (étape 3) (`WamaShuttle.bindKeys`). Le
      module les respecte : ceux qui écoutent en capture ou sur leur élément passent avant lui.
      ⚠ **Jumeau déclaré** (revérification du 29/10) : ces briques testent la saisie par
      `WamaApp.isTyping` (l'élément qui a le focus, une liste comprise), le module par
      `WamaKeys.typing` et sa règle des contrôles (une liste cliquée ne garde pas J/K/L). Les
      fusionner changerait leur comportement sans parité qui le voie : `isTyping` se retire quand
      la dernière s'inscrit au module. ✅ **Retiré le 2026-10-29** (étape 3), avec la règle
      recopiée qui restait dans l'image et ses zones ; `tests_editor_axis` exige l'inscription au
      module et l'absence du jumeau.
  - 🔄 **Étape 3 — les briques restantes inscrites une par une, 2026-10-29** (demande de Fabien).
    Garde **`PageKeyListenersTest`** : chaque écoute du clavier de TOUTE la page qui reste est
    comptée, avec sa raison, et le compte ne peut que descendre (contre-épreuve : un fichier jetable
    qui écoute la page → rouge). Restent hors du module, parce qu'ils n'agissent sur aucune touche :
    le 1er geste qui déverrouille le son, celui qui reprend le micro suspendu, le relâché d'Espace du
    transport (le module ne distribue que l'appui) et la présentation (page autonome).
    - ✅ **La partition** (`score_view`, brique qui a la main) — et le défaut relevé par Fabien le
      même jour : « à chaque fois que je modifiais la hauteur d'une note ou sa position rythmique,
      la sélection s'interrompait ». **Mesuré** : après le clic, le focus était sur la NOTE gravée
      (abcjs la focalise après nous avoir prévenus) ; le 1ᵉʳ geste regravait la partition, la note
      disparaissait et le focus tombait sur la page — les touches suivantes n'arrivaient plus.
      Présent depuis le clavier de la partition (22/10). La brique reprend le focus après abcjs ;
      le clavier propre à la note (↑ ↓ au relâché) n'est donc plus sur le chemin. Scénario nocturne
      **`common.score_keys`** (6 gestes : ↑ ×3 sans perdre la note, − puis → sans que le transport
      prenne →, Échap, puis → rendu au transport) ; contre-épreuve : la reprise du focus retirée au
      seul navigateur → rouge dès le 1ᵉʳ ↑.
    - ✅ **L'historique** (Ctrl+Z, Ctrl+Maj+Z, Ctrl+Y — surfaces et studio), prioritaire de la
      page. Il lit le CARACTÈRE produit (`e.key` : Ctrl+Z est `KeyW` en AZERTY) : le module accepte
      désormais un `typing` qui est une FONCTION de la frappe, en plus d'une liste de noms. Il
      annule dans un `contenteditable` édité, laisse Ctrl+Z à un champ de formulaire (sa pile
      native). Test V8 (AZERTY, saisie, champ, rétablir) ; contre-épreuve : `typing` vidé → rouge.
      Parité de l'éditeur 75/75, `check_history_studio` vert. Et **l'Échap du studio** (abandonner
      le lien en cours, même en saisie comme avant ; sans lien, la touche n'est pas prise) : geste
      ajouté à `common.gestures.mouse` (studio 8/8), contre-épreuve au navigateur → rouge.
    - ✅ **La constellation** (scènes 3D : utilisateurs, licences, modèles) : Échap rend la
      sélection, recherche comprise comme avant ; sans sélection, la touche n'est pas prise.
      Scénarios `check_constellation` et `common.scene.{licenses,models}.ui` verts ; contre-épreuve
      au navigateur (Échap retiré de la saisie) → rouge.
    - ✅ **L'image et ses zones** (`image_boxes`, brique qui a la main, root = le canvas) : N, Échap,
      Suppr / Retour arrière, R, F. Aucun scénario ne rejouait ces touches : **`common.image_keys`**
      (9 gestes, joué AVANT le changement pour la référence, puis après) ; contre-épreuve au
      navigateur (la main donnée à la barre d'outils) → rouge. ⚠ Le commentaire de la brique disait
      que gridstack retient le mousedown et que le canvas ne prend jamais le focus : **remesuré
      le 29/10, faux** — le canvas se focalise au clic, disposition figée comme modifiable ; seul
      un clic sur une poignée de redimensionnement (hors de l'image) le laisse ailleurs. Une
      retouche de la règle de la main (« le dernier clic prime sur le focus »), écrite sur la foi
      de ce commentaire, a donc été RETIRÉE avant commit : rien ne la justifiait à la mesure.
    - ✅ **Le champ « aller à » du transport** : Échap y rend le clavier par le module (le
      transport, brique qui a la main quand le focus est chez lui) — `WamaApp.isTyping` n'y est
      plus lu. Dans l'éditeur, la liste des segments prend Échap avant lui (en capture, tant
      qu'elle n'est pas inscrite) : la parité n'en mesurait pas l'effet (le scénario relâchait le
      focus juste après). Contrôle ajouté : **parité 76/76** (Transport 10/10). Preuve au
      navigateur : l'Échap des segments neutralisé, celui du transport tient seul (seul l'abandon
      d'une édition de segment rougit) ; les deux neutralisés → « Échap dans « aller à » » rouge.
    - ✅ **La ligne de temps** (outil Bornes : C, Échap pour en sortir), prioritaire de la page ;
      `WamaApp.isTyping` n'y est plus lu. ⚠ Un écart VOULU : une liste qui a le focus ne garde
      plus C (comme elle ne garde déjà plus J/K/L, règle des contrôles de l'étape 0) — elle garde
      ses flèches, Début/Fin, et Espace/Entrée atteinte au clavier. Parité 76/76 (Bornes, Bascules) ;
      contre-épreuve au navigateur (Échap qui ne sort plus de l'outil) → deux rouges.
    - ✅ **L'écriture à la lecture** : Échap rend le clavier quand il est à une saisie de la brique
      (son choix de mode compris, comme avant), R (Touch / Latch) prioritaire de la page ;
      `WamaApp.isTyping` n'y est plus lu. Le RELÂCHÉ de R (Touch : il ferme la plage) reste écouté
      par la brique — le module ne distribue que l'appui (compté comme tel dans la garde). Même
      écart voulu que la ligne de temps : une liste qui a le focus ne garde plus R. Contrôle
      ajouté (Échap sur le choix du mode) : **parité 77/77** ; contre-épreuves au navigateur
      (Échap sans effet ; R sans effet) → rouges.
    - ✅ **La liste des segments** — la plus délicate : elle écoutait en CAPTURE, avant tout le
      monde, pour prendre Échap avant la ligne de temps. Prioritaire de la page, corps inchangé
      (chaque `preventDefault` devenu « je prends la touche ») ; sa règle des champs reproduite
      EXACTEMENT par un `typing` en fonction : dans un texte de segment toute touche lui arrive
      (Tab, fusion, coupe, Alt+↑/↓), dans un champ seulement Ctrl / Alt / Échap. Aucun recouvrement
      avec le transport (il ignore toute frappe à Ctrl/Alt, sauf Ctrl+Espace). Ce qui change, voulu :
      un bouton ATTEINT AU CLAVIER garde Entrée (avant, la capture l'ouvrait en édition de segment
      ET empêchait le bouton) ; sous une modale, les segments ne réagissent plus. **Parité 77/77**,
      `common.gestures.mouse` (éditeur 3/3), `common.keyboard_owners` 5/5 ; contre-épreuves au
      navigateur : la règle des champs neutralisée → Échap et les fusions rougissent ; ↓ retiré →
      sept rouges.
    - ✅ **La visionneuse** — une COUCHE : le module ne distribuait rien sous elle, elle gardait
      donc sa propre écoute. Il gagne la portée **`layer`** : une couche inscrite déclare `open()` ;
      ouverte (sa modale, ou sa surcouche d'image même hors d'une modale), elle SEULE reçoit les
      frappes, avec les mêmes règles de saisie et de contrôles ; fermée, elle n'est pas consultée.
      Test V8 ; contre-épreuve (une couche inscrite traitée comme une modale ordinaire) → rouge.
      ⚠ **Trouvé en route** : ouverte d'un double-clic dans l'arbre du gestionnaire de fichiers, la
      visionneuse laissait le focus à l'arbre (Bootstrap ne le met dans la modale qu'après son
      animation) ; jsTree prenait la flèche, et l'ancienne écoute naviguait QUAND MÊME — deux
      réactions, l'arbre bougeant derrière la modale. Le module, qui respecte une touche prise plus
      près, l'a rendu visible (`common.preview_navigation` : 4 rouges). La visionneuse rend
      désormais le focus de ce qui est derrière elle à l'ouverture ; contrôle ajouté au scénario
      (l'arbre ne garde pas le focus derrière elle). 35/35 ; contre-épreuve au navigateur (sans ce
      geste) → rouge. `common.keyboard_owners` 5/5.
      ✅ **2026-11-05 — et le MAGNÉTO** (Fabien : « les touches jkl ne s'appliquent pas à la
      preview ») : ce que la couche ne prend pas (←/→/↑/↓/Échap restent à la navigation) passe à
      l'axe de la vidéo montrée — Espace, Ctrl+Espace, J/K/L, Début/Fin, par `WamaAxis.keys` (le
      magnéto des surfaces, sans inscription) ; un lecteur natif qui a le focus garde Espace.
      DÉCLARÉ au registre (`media_viewer.shortcuts`, `requires` l'axe et le shuttle) ; tenu par
      `tests_preview_navigation.ViewerTransportKeysTest` (vrai répartiteur, vrai axe ; contre-épreuve
      → rouge) et au navigateur par `common.preview_sync`. Détail : `ROUTE §F3b`, palier du 05/11.
      ✅ **2026-12-31 — la bande de lecture et les outils du temps tiennent dans leur volet** (Fabien : « le transport dans la
      brique UI du volet droit dépasse largement […] Les undo/redo aussi. A vérifier un peu partout ») : ils passent à la ligne
      au lieu de déborder, partout où ils sont montés (règle commune, `wama-transport.css`, `wama-surface.css`,
      `wama-timeline.css`) ; la zone des pistes réserve sa hauteur, rien ne bouge sous le pointeur. Mesuré de 460 à 230 px, sans
      débordement ; gardé par `common.preview_speed_modes` (`ui_smoke_layout.JS_PAST_ITS_HOST`, outil commun aux scénarios).
      ✅ **2026-12-07 — et tout aperçu POSÉ DANS LA PAGE** (Fabien : « les raccourcis de lecture ne
      fonctionnent pas dans la preview (jkl) […] tous les raccourcis du transport utilisables dans
      n'importe quelle preview temporelle ») : la bande fine monte le transport SANS ses touches
      (dix cards se les disputeraient à la page) ; l'afficheur de faces (`faceViewer` — card, volet,
      échange de l'assistant) inscrit le magnéto de l'axe qu'il montre au clavier commun en
      `scope: 'brick'`, racine = son hôte : seul l'aperçu qui a la main (focus ou dernier clic)
      répond, avec la table du transport et ses surcharges ; ↑/↓ restent à la file. Tenu par
      `tests_preview_navigation.ViewerTransportKeysTest` (vrai répartiteur, vrai axe ; contre-épreuve
      → rouge) ; mesuré au navigateur sur deux cards (L, K, →, J, Espace sur la card touchée, rien
      sur l'autre ; rien sans le branchement).
      Le même soir, une règle du clavier commun (accord avec la session des pistes) : de deux
      briques IMBRIQUÉES qui ont la main, l'INTÉRIEURE passe d'abord, et ce qu'elle laisse va à
      celle qui la contient (`wama-keys.js`, `nearer`) — la zone temporelle montée dans l'aperçu
      prend ses ←/→ et laisse J/K/L au magnéto ; l'ordre d'inscription décidait. Tenu par
      `tests_surfaces.KeyDispatcherTest` (contre-épreuve → rouge).
      🔄 **La règle de priorité, mise en discussion par Fabien le même soir** (« la règle au plus
      près de ce que fait l'utilisateur […] par niveaux de proximité : les touches que la zone la
      plus proche n'utilise pas sont à l'élément suivant le plus proche, de proche en proche ; le
      transport prend forcément les touches libres […] on a choisi UIO et JKL exactement pour
      ça »). Cartographie mesurée (25 inscriptions) : une seule imbrication réelle (partition dans
      l'aperçu, `media-preview.js:736-738`) ; huit propriétaires hors registre (menu de card,
      constellation, Studio, shuttle et lecteurs du Lab, réglage des touches) ; le magnéto des
      aperçus non déclaré (`item_preview`, `surfaces.py:1798-1804`) ; la visionneuse prend Maj+L,
      Maj+M et Ctrl+←/→ sans les déclarer ; `key_conflicts` ne voit que la portée `page`
      (`surfaces.py:328`) ; Espace disputé entre l'aperçu d'une card et l'inspecteur
      (`wama-inspector.js:899-900`) ; la zone temporelle prévoit ←/→, Suppr, Ctrl+A, Ctrl+Z/Y.
      **Avis du concile du 2026-12-07** (six chapeaux, cinq modèles distants Albert et ILaaS, arbitre
      local qui n'a pas siégé, 377 s ; ⚠ le chapeau BLANC — faits — n'a rien rendu) : unanimes sur
      la cascade de proche en proche ; unanimes aussi sur DEUX MOMENTS, un passage : la
      DÉCLARATION au registre est le contrat (aide, contrôle de conflits — toute touche prise doit
      y être), le `handle` l'arbitrage à la frappe (« une note est-elle choisie ? ») ; unanimes
      pour étendre le contrôle aux briques imbriquées et aux couches. Divergence : le chapeau rouge
      voit le transport d'une surface comme un PLANCHER que l'aperçu ne prendrait que s'il est
      actif (délai de « rétractation » de la main, 2 s) — repris par l'arbitre, sans chiffre
      argumenté ; les autres restent à la proximité pure. Relu contre le code : le chapeau vert dit
      qu'`item_preview` déclare Espace (faux) ; l'arbitre fait du J/K/L de l'aperçu un « usage
      distinct » à déclarer, alors que c'est le même transport sur un autre axe.
      ✅ **Décision de Fabien, 2026-12-08** : *« l'aperçu n'a pas de particularité. Il hérite de ce
      qu'il contient. Donc les raccourcis appartiennent bien aux briques fondamentales. Oui, on
      garde la cascade, tout doit être déclaré […] les raccourcis d'annulation sont à la brique de
      l'historique. Pour j/k/l, ils serviraient si l'utilisateur interagit avec la preview, sinon,
      c'est le transport de la page. »* Donc : (1) la CASCADE de proche en proche, sans délai
      d'expiration — la main (focus ou dernier clic) dit qui est le plus proche, le transport de la
      page prend ce qui reste ; (2) une brique COMPOSÉE ne déclare pas de touches à elle pour ce
      qu'elle contient : elle les HÉRITE des briques fondamentales qu'elle monte, à la portée de la
      main ; (3) toute touche prise est déclarée, propriétaires hors registre compris ; (4) le
      contrôle des conflits voit aussi les briques imbriquées et les couches — une touche déclarée
      à deux niveaux est une priorité VOULUE, listée et dite dans l'aide ; (5) l'annulation d'une
      zone passe par l'historique commun de la page, jamais un second ; (6) un repère visuel dit
      quelle brique a la main.
      ✅ **Mis en œuvre le même jour** (coordonné avec la session de la zone temporelle, dont la
      brique composée prend le même champ) :
      - `UIBrick.contains` (ORDONNÉ — aussi l'ordre d'empilement d'une composée), `walk` /
        `contained` (en profondeur, sans doublon ni cycle), `part_keys` (le préréglage que la
        composée donne à ce qu'elle contient). `item_preview` et `media_viewer` CONTIENNENT le
        transport ; la visionneuse ne recopie plus ses touches (la copie avait oublié Maj+L, Maj+M
        et Ctrl+←/→, qu'elle prenait), son saut sur ←/→ est un `part_keys`.
      - `keys_of` : les touches d'une brique, héritées comprises, à la portée de la main, `part`
        = la brique fondamentale ; le réglage d'un COMPTE va à celle-ci et la suit partout — la
        visionneuse lit désormais le magnéto sous le nom du transport (`media-preview.js`), et ce
        que le transport ne prend plus revient à sa navigation. L'aide de la page, celle d'une
        surface, le catalogue des briques et l'assistant (`page_bricks`) lisent `keys_of`.
      - `key_priorities` : une touche que deux niveaux déclarent est une priorité voulue, dite
        dans l'aide (« lecture / pause (sinon Espace : déplier / replier la card choisie —
        Inspecteur) », `shortcut_rows`) ; `key_conflicts` reste le contrôle des conflits d'un même
        niveau.
      - Le repère de la main : `wama-keys.js` pose `data-wama-keys-hand` sur la racine de chaque
        brique qui a la main ; un liseré discret sur la plus proche (`app_modern.css`).
      - Tout propriétaire inscrit au clavier est déclaré : `EveryKeyOwnerIsDeclaredTest` lit
        chaque `WamaKeys.register({ owner: … })` des trois mondes. Les sept écarts du matin sont
        ✅ **soldés le soir même** (liste VIDE) :
        - le **menu de card** est une brique de page (chargée partout, `card_menu`) dont les
          touches sont une COUCHE (portée `layer`, « quand elle est ouverte ») ; elles passent
          par une table nommée (`CARD_MENU_KEYS`, `WamaKeys.action`), donc se règlent par compte
          — Échap de l'encart « lecture seule » suit la même action « refermer » ;
        - la **constellation**, le **réglage des touches** (une couche), le **canevas du Studio**
          (`wama/studio/surfaces.py`) et les **lecteurs du Lab** (`cam_analyzer/surfaces.py`,
          `face_analyzer/surfaces.py`) sont des briques qui ont LEUR page : `UIBrick.found_by`
          dit comment la page les trouve, et `volet.page_groups` les met avec les seules briques
          de toutes les pages — la règle que lisent le contrôle des conflits, le réglage d'un
          compte et les priorités de l'aide (Espace du Studio ou d'un lecteur du Lab n'est pas
          comparé à celui de l'aperçu d'une page d'app, qu'il ne croise jamais) ;
        - le **shuttle** devient une PIÈCE qui ne prend aucune touche (`bindKeys` retiré) : ses
          gestes sont ceux de la brique qui le porte — le transport, ou le lecteur du
          cam_analyzer, qui lit J/K/L dans sa propre table ;
        - le lecteur du face_analyzer quitte son script en ligne pour `player-keys.js`, qui porte
          sa table (une garde ne lit une table que dans un `.js` servi).
      Tenu par `tests_surfaces.BrickCompositionTest`, `EveryKeyOwnerIsDeclaredTest`,
      `KeyDispatcherTest` (repère) et `tests_preview_navigation.ViewerTransportKeysTest`
      (contre-épreuve : la visionneuse sous son ancien nom → rouge).
      ⏳ L'aide « ? » rend le « sinon » par le texte de l'action ; une présentation à part
      (`priorities`) attend le module de l'aide, en cours d'édition par une autre session.
      🔁 **Revérification du soir (relecteur au contexte neuf), quatre écarts ramenés** :
        - le réglage d'un compte pour le TRANSPORT n'arrivait pas au clavier des pages d'app (seules
          les briques de page étaient envoyées) alors que l'aide le disait : `page_controls_config`
          envoie aussi les briques CONTENUES (`contained()`) — garde
          `test_an_account_setting_of_a_contained_brick_reaches_the_keyboard_of_the_page`,
          contre-épreuve rouge ;
        - dans une composée, la touche qu'elle partage avec une brique contenue était dite « gardée »
          par la composée — l'inverse de l'exécution : la règle suit maintenant la CASCADE comme le
          clavier (la contenue d'abord, la composée sinon). Visionneuse : « ← : reculer d'un saut
          (sinon ← : fichier précédent — Visionneuse) » ; son propre libellé ne recopie plus le saut ;
        - les outils `get_page_bricks` / `set_brick_keys` disent `part` et `priorities` ;
        - les tests de contrat ne nomment plus d'app (la liste des briques à page propre se lit au
          registre).
      ✅ **Les restes, soldés le 2026-12-12 (accord de Fabien : « ok pour les 4 petites
      corrections ») :**
        - **portée inscrite = portée déclarée**, garde neuve
          (`EveryKeyOwnerIsDeclaredTest.test_each_owner_registers_at_the_scope_of_its_registry_entry`) : une
          couche s'inscrit en couche et ne déclare que des touches de couche ; une inscription
          « page » prend des touches déclarées pour la page. Deux écarts ramenés : la visionneuse
          déclare ses touches en `layer` (« quand elle est ouverte » — et celles qu'elle hérite du
          transport aussi, `_composed` : une composée COUCHE donne sa portée à ce qu'elle
          hérite) ; l'encart « lecture seule » devient une **couche NON BLOQUANTE** du clavier
          commun (`modal: false`, `wama-keys.js`) — affiché, il prend Échap avant l'inspecteur et
          laisse à la page ce qu'il ne prend pas (une couche ordinaire aurait avalé ↑/↓) ;
        - **l'assistant voit les briques qui ont leur page** : `volet.own_page` (devenu `own_pages` le
          2026-12-30 : les routes que la brique déclare, `UIBrick.routes` ; c'était le dossier de
          leur gabarit, la clé de page de l'app qui la sert) ; `page_bricks` les liste sur cette
          page seule, marquées `own_page`, avec les priorités de LEUR groupe (`page_groups`) ;
        - **la page des briques dit le NOM** de la brique d'où vient une touche héritée
          (`Shortcut.to_dict()['part_name']`), plus sa clé ;
        - **ménage** : le préréglage de la visionneuse n'est plus recopié dans `media-preview.js`
          (`VIEWER_TRANSPORT_PRESET` retiré) — la page le sert (`page_controls_config['part_keys']`,
          lu du registre) et la visionneuse le lit à l'ouverture ; l'option `owner` de
          `WamaAxis.keys`, que plus rien ne passait, est retirée ; un commentaire périmé de
          `wama-keys.js` (la feuille du repère de la main est `app_modern.css`).
      ✅ (c) *Clos le 2026-12-13 (Fabien : « un faux problème »)* : un préréglage de transport d'une
      SURFACE atteint aussi la visionneuse ouverte sur cette page — c'est la cascade qui le veut, et
      c'est elle qui garde ce qu'un compte a réglé là où il s'en sert. ⏳ Reste une QUESTION, pas un
      défaut : entre deux briques PRIORITAIRES (`scope: 'page'`) qui veulent la même touche, l'ordre
      est celui de leur inscription (`wama-keys.js`, étape 4) — implicite. Mesuré ce jour-là : aucune
      page ne les réunit (les 7 surfaces qui montent le transport de page n'ont pas de file). À
      déclarer au registre, le temporel d'abord (piste de Fabien), quand la première page les réunira
      (la page « Direct » en construction : l'aperçu du travail en cours).
      ✅ (e) **Les flèches dans la GRILLE** (Fabien, 2026-12-13 : « flèche droite, on va sur la card
      suivante à droite ; flèche bas, sur la card juste en dessous » ; « en ligne, utiliser à la fois
      haut/bas et gauche/droite », comme la visionneuse). Dans une file comme dans un registre
      (`gridStop`, pure, gardée en V8) : en MOSAÏQUE, ←/→ suivent l'ordre de la file (à droite, puis
      la rangée suivante ; un lot replié s'ouvre quand on atteint sa première fille, sans geste —
      Fabien : « les lots s'atteignent et se déplient sans geste particulier, comme actuellement »),
      ↑/↓ vont à la card de la rangée voisine la plus proche de la colonne de départ ; **Ctrl : cinq
      cases dans le sens de la flèche**, sans quitter la rangée (sur une rangée de trois, la
      dernière) ni dépasser la dernière rangée. EN LIGNE (et en pile) : les quatre flèches suivent
      la file, ← et ↑ en arrière, → et ↓ en avant. La mosaïque se lit à l'ÉCRAN (deux cards côte à
      côte, `getBoundingClientRect`), pas à une classe : la file (`.wama-queue-grid`) et les
      registres (`.wama-cat-grid`) n'ont pas la même. Pas de conflit mesuré : sur une page de file,
      ←/→ ne vont au magnéto que si l'aperçu a la main (`scope: 'brick'`, il passe avant) ; la pile
      suit la sélection (`wama-queue.js`), et plus une frappe prise par une autre brique. Le
      gestionnaire de fichiers est un ARBRE (jstree), qui garde ses propres flèches. Noms de ↑/↓
      gardés (`previous_card`/`next_card`, réglages des comptes) ; quatre actions neuves déclarées
      (`card_left`, `card_right`, `five_cards_left`, `five_cards_right`). Gardes :
      `QueueKeyboardStopsTest` (mosaïque, Ctrl et bords, ligne = ↑/↓, sélection cachée ;
      contre-épreuves : la grille neutralisée → 2 rouges, la mosaïque forcée → 1 rouge),
      `EveryKeyTableFollowsTheRegistryTest`. ⏳ Vu au navigateur : pas encore (navigateur tenu par
      une autre session le 13/12).
      🔄 (f) **La première page qui réunit un transport de page et une sélection de cards : les
      résultats du cam_analyzer** (2026-12-16, Fabien : « balayer les cards comme dans les
      registres, avec les flèches et les combos »). Le lecteur des caméras (`cam_analyzer_player`,
      portée `page`) prend ←/→ et Espace ; la liste des résultats (tuiles de registre) prend les
      flèches de la SÉLECTION par `WamaInspector.bindCardKeys` — une liste dont le volet n'est pas
      un inspecteur (§5) : mêmes touches (`INSPECTOR_KEYS`, sorties au niveau du module, un réglage
      du compte vaut pour les deux), même grille (`gridStop`), une tuile filtrée n'est pas un arrêt.
      Elle s'inscrit en **brique qui a la main** (`scope: 'brick'`, racine = la liste) : après un
      clic dans la liste, les flèches balaient les tuiles ; après un clic sur le lecteur, ←/→ font de
      nouveau l'image par image ; Espace reste lecture / pause (la liste ne le prend pas). C'est le
      « temporel d'abord » de la question ⏳ (c) ci-dessus quand rien n'a la main. Mesuré au
      navigateur sur le serveur servi (→ 0→1, ↓ 1→3, Ctrl+↓ 3→13, Ctrl+Fin, Ctrl+Début, Échap) ;
      garde `QueueKeyboardStopsTest` (2 tests V8 avec le vrai clavier, contre-épreuve rouge).
      ⏳ **Ce qui n'est PAS encore déclaré** (revérification du 2026-12-16, relecteur neuf + lecture) :
        - l'inscription se fait sous `inspector_panel`, dont le registre déclare les touches en
          `page` (`surfaces.py`, `inspector_panel.shortcuts`) : **portée inscrite ≠ portée
          déclarée**, et la garde (`test_each_owner_registers_at_the_scope_of_its_registry_entry`)
          ne contrôle que `layer` et `page` — elle ne le voit pas ;
        - l'aide de la page n'en dit rien de juste : l'inspecteur y est réputé présent par
          `#actions-section` (le volet du cam_analyzer le rend, `volet(actions=True)`), donc ses
          flèches s'annoncent « partout sur la page » à côté de celles du lecteur, sans le « sinon »
          (`key_priorities`) — c'était déjà le cas avant, quand elles n'étaient pas branchées ;
        - la route existe : une brique COMPOSÉE des résultats, déclarée côté Lab, qui contient
          `inspector_panel` (comme `item_preview` contient le transport) — `_composed` ramène les
          touches héritées à la portée de la main, `part_keys` tait Entrée/Espace — ; mais
          `utils/volet.page_groups` met chaque brique « à sa page » (`found_by`) dans un groupe à
          elle : il faudrait y réunir les briques d'une même page pour que la priorité se calcule et
          se dise. Question de Fabien (c'est le « à déclarer au registre » de (c)), pas un correctif ;
        - `bindCardKeys` recopie une partie de la boucle de sélection d'`init` (arrêts filtrés,
          boîtes, Échap) : un `init` sans volet, avec portée et racine, serait un seul chemin — à
          faire avec le point précédent, pas avant (l'inspecteur sert toutes les files).
      ✅ **Tranché par Fabien le 2026-12-17 — le comportement des FILES, par la cascade, pas par un
      cas particulier** : *« le comportement est déjà prévu par la cascade. Le geste de l'utilisateur
      définit la brique qui tient les raccourcis clavier. C'est pour ça que j'ai prévu jkl et uio
      pour tenir toujours la lecture vidéo […]. Le souci ici, c'est que le transport ne respecte pas
      la cascade. Si je sélectionne les cards, je suis sur la brique UI des cards (file), les
      raccourcis sont à cette brique. Si je remonte sur la vidéo, je dois pouvoir continuer à
      balayer les cards […]. L'idée n'est pas de faire des pansements, c'est de commencer le
      portage sans rien casser. »* Donc : la sélection des tuiles comme dans une file ; la lecture
      par les touches du transport qui ne servent qu'à elle (J/K/L, U/I/O ; le pas d'image est déjà
      `,` `.` au transport commun) ; et le correctif n'est pas une inscription retouchée, c'est le
      PORTAGE du lecteur sur les briques du registre (`video_view`, `media_transport`, marche ⑦ de
      `ROUTE §F3b`, cartographie du 2026-11-12). ⏳ Ce que le portage doit encore trancher, lu au
      code le même jour : le transport commun déclare lui aussi ←/→ et leurs combinaisons pour la
      PAGE (`surfaces.py`, `media_transport.shortcuts` : `nudge_back`, `jump_back_short`,
      `jump_back`, `jump_back_far`), comme la sélection (`inspector_panel`) — c'est la question
      ⏳ (c) ci-dessus (deux briques prioritaires, une même touche), que cette page pose la
      première.
      ✅ **Les ÉVÉNEMENTS d'une même card** (t0, t1, t2… — Fabien, même jour : « un combo, ou un
      balayage continu qui traverse à la fois les cards et les événements ? »), **décidé le jour
      même : un combo**, celui qui existe pour la même nature — Tab / Maj+Tab, comme « aller au
      début du segment suivant / précédent » de la liste des segments (`segment_list`) : un repère
      est un temps, la card une sélection. Déclaré sur `inspector_panel` sous l'option `marks`
      (`next_mark`, `previous_mark`, dans la table `INSPECTOR_KEYS`) ; `bindCardKeys({marks,
      onMark})` les parcourt dans la card choisie (repère en cours : `.inspector-mark-current` ; un
      clic sur une puce la choisit avec sa tuile — la brique écoute le clic en capture, la page en
      arrêtant la propagation), une card sans repère laisse Tab à la tabulation (au cam_analyzer :
      un segment hors intersection, une insertion sans t0/t1/t2 ; un dépassement EN A — début, à
      hauteur, rabattement), le volet des files ne s'en sert pas. Au dernier repère Tab reste pris :
      Échap rend la tabulation. Et la règle « un raccourci lié à une option absente n'existe pas »,
      que seuls les conflits et les priorités appliquaient, est une fonction (`surfaces.offered`)
      lue aussi par l'aide des pages, celle des surfaces (`Surface.shortcuts_of` — la
      revérification a trouvé cinq surfaces qui annonçaient « Entrée : aller au temps tapé » pour
      un transport sans champ `goto`) et l'assistant — sans quoi Tab se serait annoncé sur toutes
      les pages d'application. Gardes : `tests_preview_navigation.QueueKeyboardStopsTest` (V8 :
      repères, bord, autre tuile, contre-épreuve sans l'option) ; `tests_surfaces`
      (`…_absent_option_is_said_nowhere…` : aide des pages et des surfaces, conflit sur Tab à côté
      de `segment_list` seulement avec l'option).
      ⚠ Les deux écarts du ⏳ ci-dessus valent pour Tab aussi (revérification du 2026-12-17) : il est
      déclaré `page` et inscrit `brick` ; et les repères ne vivent que dans `bindCardKeys`, ce qui
      ÉLARGIT la recopie d'`init` — à réunir au même geste (un `init` sans volet), pas avant.
      ⏳ **Et la cible de cette liste** (décision de Fabien du 2026-12-17) : les tuiles sont une LECTURE
      des pistes de la session, l'autre étant la zone temporelle — même navigation, abonnées à l'axe,
      la tuile de la tête de lecture surlignée et suivie : `ROUTE §10.7.16` (la double lecture des
      segments) ; les marches du cam : `CAM_ANALYZER_CHAINE_TRAITEMENT`, « Repris le 2026-12-17 ».
      ✅ (d) Dans le menu ouvert, Alt+← n'est plus avalé (le navigateur revient en arrière : il
      l'était par accident, l'ancien code lisait `ev.key` sans ses modificateurs) — gardé, utile
      sans souris (Fabien). Et Ctrl+↑/↓, qui ne déplacent plus dans le menu, servent la SÉLECTION
      (accord de Fabien, 2026-12-12) : dans une file comme dans un registre (l'inspecteur sert
      les deux, `autoInitRegistres`), **Ctrl+↑/↓ sautent de 5 cards** — la dernière atteignable si
      la file finit avant — et **Ctrl+Début/Fin choisissent la première / la dernière** (Début/Fin
      seuls restent au transport). L'inspecteur lit désormais une frappe AVEC ses modificateurs :
      Alt+↑/↓ ne déplacent plus (ils le faisaient par accident), Maj+↑/↓ restent ↑/↓. Déclarés au
      registre (`inspector_panel`), donc dits par l'aide de la page et réglables par un compte ;
      `nextStop(stops, current, dir, count)` compte les arrêts (une card mère sans id n'en est
      pas un). Les arrêts sont les cards AFFICHÉES (`stopEntries`, hors filtre) : sur une liste
      paginée, Ctrl+Fin va à la dernière de la page, pas de toute la liste. Gardes :
      `QueueKeyboardStopsTest` (sauts, bords, sens et nombre de chaque action — `CARD_MOVES` —,
      Ctrl/Alt/Maj lus par le clavier commun) et la garde générique
      `EveryKeyTableFollowsTheRegistryTest` (table JS = registre).
    - ✅ **Le menu de card** — une COUCHE aussi (ouvert ET le focus dedans) : il écoutait en
      capture sur `window` et arrêtait la propagation pour que l'inspecteur ne rejoue pas ↓
      derrière lui (audit du 14/09) ; la portée `layer` dit la même chose. Ce qui change : une
      entrée qui a le focus garde Entrée et Espace (règle des contrôles), son clic NATIF a le même
      `detail` 0 et fait entrer le focus dans un sous-menu, comme avant ; contrôle ajouté à
      `check_tree_menu_keyboard` (Entrée sur « Envoyer vers » ouvre le sous-menu et y entre) : 7/7.
      **L'encart « lecture seule »** : Échap le referme, prioritaire de la page inscrite au
      chargement (avant l'inspecteur, initialisé au `DOMContentLoaded` des apps) — il ne
      désélectionne donc plus la card en même temps (une touche, un geste). Assertion ajoutée à
      `check_received_card_readonly_and_request` (l'encart est refermé) ; sonde côté navigateur
      (enveloppe de card reçue injectée, rien écrit) : refermé, et resté ouvert sous contre-épreuve.
      ⚠ `check_tree_item_menu` échoue (« le menu s'ouvre tout de suite, sur « Recherche… » ») avec
      le menu de HEAD servi au navigateur comme avec le nouveau : antérieur, hors de ce chantier.
    - ✅ **Le lecteur du cam_analyzer** : Espace, ←/→ (Maj ×10), R, prioritaires de la page ; J/K/L
      par `WamaShuttle.bindKeys`, lui-même inscrit (le transport commun, lui, passe par l'axe).
      *(Le 2026-12-08 : J/K/L passent dans la table du lecteur, `bindKeys` est retiré — voir
      « Tout propriétaire inscrit au clavier est déclaré » plus haut.)*
      Plus aucun raccourci à Ctrl/Alt/Méta, comme le transport : **Ctrl+R recharge la page** (il
      basculait la lecture arrière). Aucun scénario ne jouait ce lecteur : sonde au navigateur
      (contrôles forcés visibles, écritures refusées), avant / après — Espace, L, K identiques,
      Ctrl+L n'est plus pris ; R, J et ←/→ sans effet visible sans vidéo : ⚠ à juger sur une
      session réelle. Consigné au `CAM_ANALYZER_CHANGELOG`.
    - ✅ **Le lecteur vidéo du face_analyzer** (revérification du 29/10 — F plein écran, Espace
      lecture, écrits EN LIGNE dans `face_analyzer/video.html`, donc invisibles d'une garde qui ne
      lisait que les `.js`) : prioritaire de la page, sans Ctrl/Alt/Méta. Sonde au navigateur (les
      deux actions espionnées), avant → après : F, Maj+F, Espace identiques, en saisie rien des
      deux côtés ; **Ctrl+F** ne bascule plus le plein écran en plus de la recherche du navigateur,
      et **F sous une modale** ne le bascule plus. Contre-épreuve servie au navigateur → F muet.
    - **Bilan** : plus AUCUNE brique n'écoute le clavier de la page elle-même ; `PageKeyListenersTest`
      ne compte plus que ce qui n'agit jamais sur l'appui d'une touche (le 1ᵉʳ geste qui déverrouille
      le son, celui qui reprend le micro, le relâché d'Espace du transport et de R de l'écriture, la
      présentation autonome et sa navigation d'archive) et le sous-menu « Bac à sable » de l'en-tête
      (il n'agit que le focus DEDANS, en capture sur `window` pour passer avant Bootstrap —
      `tests_queue_dnd` le tient ; ✅ sorti de la liste le 2026-12-30, avec la recherche des menus qui en avait
      ajouté une seconde : les deux s'inscrivent par `WamaKeys.ahead(menu, fn)`, UNE écoute en capture pour toute la
      page, qui ne demande que le menu où est le focus). ⚠ La garde ne lisait que les `.js` : depuis la revérification du
      29/10 elle lit aussi les scripts EN LIGNE des gabarits (c'est elle qui a trouvé le
      face_analyzer). Le **jumeau `WamaApp.isTyping`** n'avait plus de lecteur : retiré (voir plus haut).
    - **Les apps du BAC À SABLE en héritent sans régénération ni portage** : tout le clavier vit
      dans `common/` (module, briques, scénarios), qu'une jumelle RÉFÉRENCE au lieu de le copier
      (`app_sandbox`, en-tête) ; leurs `surfaces.py` sont identiques à ceux des sources (à la
      suffixation près), et le générateur (`manifests/codegen/`) n'écrit aucune écoute clavier.
      Sonde au navigateur du 29/10 (`WamaKeys.register` enveloppé à l'ouverture de la page) : les
      pages de transcriber/composer/anonymizer/synthesizer et de leurs jumelles inscrivent les
      MÊMES propriétaires, writer_01 et translator_01 (nées d'un manifeste seul) aussi ;
      contre-épreuve (une brique refusée à la jumelle) → l'écart se voit.
- ✅ **Les CONTRÔLES DE PAGE — 2026-10-29** (Fabien : « faut-il laisser les actions locker la
  disposition, la liste des raccourcis… dans la brique Actions ? […] que l'utilisateur comprenne
  le fonctionnement sans avoir à le deviner » ; choix : une barre de page, et les quatre aides).
  - **Le constat** : le verrou de disposition vivait à DEUX endroits (cadenas du titre du volet sur
    une page d'app, boutons de la brique Actions sur une surface), une page sans volet n'en avait
    pas ; la liste des raccourcis n'existait que sur une surface ; une brique se déplace, s'empile,
    part dans une autre fenêtre — le bouton qui défait une mauvaise disposition pouvait s'y perdre.
  - **La forme** : `common/js/wama-page-controls.js` (mécanisme `page_controls`), monté par la page
    de base ; deux contrôles dans l'EN-TÊTE. Le **cadenas**, montré quand la page offre une
    disposition (`offerLayout` : le volet des pages d'apps, une surface) ; ouvert, son bandeau
    prend la PLACE DU LOGO — « Par défaut », « Figer » — et les gestes (`LAYOUT_HELP` de la
    disposition commune, rendu plus parlant) s'affichent dessous, sans prendre le pointeur, et
    s'effacent. L'**aide** (et la touche `?`, inscrite au clavier commun) : les raccourcis des
    briques de CETTE page — celles de page viennent du serveur, chacune avec ce qui dit qu'elle est
    là (`volet.page_controls_config` : marque du centre, élément de la section du volet qui la
    porte — `PanelSlot.brick` —, ou chargée partout), celles d'une surface de `ctx.shortcuts()` —,
    la disposition et les gestes. La brique Actions ne garde que ses gestes sur la donnée et un lien.
  - **Choix assumé** : « raccourcis » et « aide » font UN bouton (raccourcis en tête) — chaque icône
    de la barre se paie en largeur (seuils de `filemanager.css`) ; sur une barre de téléphone
    (≤ 480 px), les contrôles s'effacent (une colonne, pas de clavier).
  - **Trouvé en route** : un élément de la barre posé `hidden` restait visible (`display:flex
    !important` de `filemanager.css`) — l'icône des MAINS se montrait sur toute page au lieu des
    seules scènes qui la demandent ; corrigé, le seuil des libellés de droite recalé (650 → 720 px,
    mesuré : 674 px de barre en tablette paysage pour 688 demandés). Et le premier bandeau, posé
    SOUS l'en-tête, masquait les titres qu'on glisse (scénario `common.surface_stack`) : il est
    passé dans l'en-tête.
  - **Gardes** : `tests_volet.PageControlsTest` (toute brique de page à raccourcis dit comment on la
    trouve ; l'en-tête et la page de base servent les contrôles, dans l'ordre ; le volet et la surface
    s'y déclarent, plus de cadenas dans le titre du volet ; copies servies), deux assertions de
    `tests_surfaces` repointées ; scénario nocturne **`common.page_controls`** (8 gestes : « ? »
    ouvre l'aide de la file, de l'inspecteur et de la visionneuse, pas tapé dans un champ ; bandeau
    dans l'en-tête, gestes sans pointeur ; « Figer » gardé ; page sans disposition sans cadenas, et
    l'aide ne liste que ses briques). Contre-épreuves rouges : « ? » inerte et présence ignorée
    (servis au navigateur), l'inspecteur sans section (fichier). Repointés et verts :
    `common.surface_layout` 9/9, `common.surface_stack` 22/22, `common.panel_layout` 16/16,
    `common.centre_layout` 26/26, parité de l'éditeur, `common.layout.screens` (224 mesures) et
    la tablette.
  - **Revue esthétique, le même jour** (Fabien : « vérifier que l'apparence en figé reste
    conforme »), par captures AVANT (serveur jetable sur `0a904455`) / APRÈS de la surface, d'une
    page d'app et du journal : le centre et le volet figés sont identiques ; l'en-tête ne l'était
    pas — deux boutons ENCADRÉS à droite alourdissaient la barre et décalaient le logo de ~30 px.
    Les contrôles sont devenus des icônes seules (comme la cloche) et sont passés À GAUCHE, après
    « Applications » : le logo est revenu au centre. Ouvert, le bandeau ne montre plus que « Par
    défaut » et « Figer » (son libellé « Disposition modifiable », réservé au lecteur d'écran, faisait
    chevaucher le nom du compte sur le volet). Au passage, relevé par Fabien : la pastille des
    notifications était coupée par le haut de la fenêtre (`translate-middle` la remontait de sa
    demi-hauteur) — décalée en largeur seulement. Rejoués verts : `common.page_controls`, les quatre
    scénarios de disposition, `common.layout.screens` (224) et la tablette.
  - ✅ **La découverte, le même jour** (les quatre aides choisies par Fabien) :
    - **La bulle du premier passage** : sous le cadenas, UNE fois par compte (réglage
      `page_controls_hint_seen`, route `common:page_hint` ; montrée vaut vue). « Me montrer » ouvre
      la disposition, « Compris » la ferme ; son texte laisse passer le pointeur (seuls ses boutons
      le prennent) et elle part au premier clic ou frappe ailleurs, ou après 15 s — posée sur le haut
      de la page, elle masquait les outils de l'image (vu au scénario `common.image_keys`). La frappe
      est suivie par le clavier commun, en observateur : une première écoute de toute la page, posée
      à côté, a été refusée par `PageKeyListenersTest`.
    - **Les touches dans les infobulles** : `Shortcut.targets` dit, touche par touche, le contrôle
      qu'elle actionne ; l'infobulle de ce bouton l'affiche, lue au registre au survol ou au focus.
      Les touches écrites À LA MAIN dans les titres sont retirées : transport (Début, ←, Espace, →),
      image et zones (Échap, N, F — ses outils ont gagné une classe, `wama-image-tools`, posés dans le
      titre du panneau hors du corps de la brique), Actions (Ctrl+Z, Ctrl+Maj+Z), segments (Alt+L),
      Bornes (C, Échap), visionneuse (←, →, ↑, ↓, Échap). Le transport n'est monté que sur une
      surface (`brick-media-transport.js`), là où ses touches agissent.
    - **Les textes de la disposition au serveur** : `surfaces.LAYOUT_HELP` (les gestes) et
      `LAYOUT_CONTROLS` (le cadenas), servis à la barre (`page_controls_config`) — ils vivaient dans le
      JS de la disposition, hors de portée de l'assistant.
    - **L'assistant informé** : `get_page_interface` et `reset_page_layout` (`WAMA_LLM`, surfaces
      de l'assistant, point 5).
    - **Gardes** : `PageControlsTest` (+4 : textes au serveur, bulle une fois par compte, cible au
      registre et aucune touche écrite à la main dans les briques — toute chaîne du code,
      commentaires exclus —, l'assistant) ; scénarios `common.page_controls` (10 gestes : la bulle,
      vue une fois) et `common.image_keys` (10 : l'infobulle de l'outil dit « (N) »).
      Contre-épreuves rouges : annotation retirée et bulle jamais proposée (servies au navigateur),
      touche réécrite à la main, assistant sans briques, bulle non gardée (fichiers). Rejoués verts :
      parité de l'éditeur, `common.preview_navigation` 35/35, `common.preview_layout`,
      `common.surface_layout`.
- ✅ **Les SECTIONS du volet en briques du registre — 2026-10-29** (Fabien : « on a pas terminé la
  mise en briques UI de tous les éléments, notamment de l'inspecteur »). Les sections étaient des
  panneaux de la disposition depuis le 28/10, mais le registre n'en connaissait qu'UNE brique
  (`inspector_panel`) pour quatre panneaux, et pas l'assistant : le catalogue, l'aide de la page et
  l'assistant ne pouvaient pas les nommer.
  - **Quatre briques de PAGE** (`surfaces.py`) : `item_preview` (Aperçu de l'élément, lit
    `app.inspector` et le `pipeline`), `item_details` (Infos, `app.inspector`), `settings_panel`
    (Paramètres du volet, `app.params`) — toutes montées par le script qui les REMPLIT,
    `wama-inspector.js` —, et `assistant_panel` (son gabarit `_assistant_avatar.html`, lit
    `app.tool_api`). L'inspecteur (`inspector_panel`) garde la sélection, ses touches et les
    ACTIONS. Le bloc de tête n'est pas une brique : son contenu est propre à chaque page.
  - **Chaque section porte sa brique** (`volet.PANEL_SLOTS`, `PanelSlot.brick`) ; le TITRE du
    panneau reste celui que la page donne (une app renomme « Paramètres » par son bloc).
  - **Aucun fichier de l'inspecteur touché** (`wama-inspector.js` porte le travail en cours d'une
    autre session, #1532) : les sections gardent leurs identifiants.
  - ⏳ `decision:volet-panneaux-de-reglages` **Décision ouverte, pour Fabien** : « Paramètres du volet » et « Réglages de l'élément »
    (brique de SURFACE) sont de même nature — une seule brique montée de deux façons demanderait de
    lever l'invariant du 19/10 (une brique de page lit ce que l'app DÉCLARE, une brique de surface
    ce qui CIRCULE ; `PageBrickTest`) et de rapprocher deux codes de rendu (`wama-inspector.js`,
    `brick-item-settings.js`). Non fait sans décision.
  - **Gardes** : `PageControlsTest.test_every_section_of_the_panel_is_a_page_brick_of_the_registry`
    (contre-épreuve : une section sans brique → rouge) ; `PageBrickTest` (les quatre déclarent ce
    qu'elles lisent, leur montage est un fichier qu'une page nomme).
- **Revérification du 29/10 (soir)** — deux écarts de ma main, ramenés :
  - la touche de l'AIDE (« ? ») s'écrivait en quatre lieux — la phrase du cadenas, la liste de
    l'aide, la bulle, le test de la touche — quand les touches des briques sont déclarées au
    registre : elle l'est aussi (`surfaces.PAGE_HELP_SHORTCUT`, servi par `page_controls_config`,
    lu par l'assistant) ; garde : le module ne l'écrit plus (contre-épreuve : « ? » réécrit en dur →
    rouge) ;
  - le scénario COMMUN `common.page_controls` citait une page du monde Lab (le face_analyzer) comme
    « page sans disposition » : c'est désormais une page du compte (les notifications).
- **Le face_analyzer, 29→30/10 — les premières BRIQUES D'INTERFACE du monde Data** (domicile :
  `WAMA_DATA_WORLD §8.4` « ÉCRIT ») : deux briques universelles, `timeseries_chart` (courbes
  d'une donnée `timeseries`, uPlot vendorisé) et `video_view` (la vidéo, horloge de l'axe) ; le
  transport posé SANS son média (`options.media: false`). Le noyau des surfaces gagne trois
  formes génériques : la surface EN LECTURE SEULE (`Surface.edits=None` — elle montre, l'écriture
  répond 405), la clé UUID (mêmes noms de routes, `<uuid:pk>`), les FEUILLES de style qu'une
  brique demande (`UIBrick.requires` en `.css` → `<link>` en tête, jamais un `<script>`) ; le
  retour à l'app lit son identité (`app_identity`, une app du Lab est sous `wama_lab:`). Le
  témoin des vignettes sait poser une vidéo (`ui_smoke._witness_video`, 2 s par ffmpeg). Gardes :
  `tests_surfaces.DataPluginBricksTest` + `wama_lab/face_analyzer/tests_surfaces.py`, dix
  contre-épreuves rouges ; sonde au navigateur (6 graphes, trait de l'axe, clic → lecture,
  retaille). ⏳ Le face_analyzer passe ensuite à la FILE COMMUNE (décision de Fabien, 29/10).

- 🔄 *(relevé du 2026-12-26 : livré du 12 au 15/11 (`7bec1d20e`, `a118750b0`,
  `common/utils/user_keys.py`) ; restent la disposition du clavier et les préréglages d'un logiciel au
  profil, et le préréglage d'une application.)* **Les RACCOURCIS SURCHARGEABLES — décidé le 2026-11-12,
  rien n'est écrit** (Fabien, pendant la
  cartographie du transport : `ROUTE §F3b`, bloc du même jour).
  - **Ce qui existe** (étapes 0 à 3 ci-dessus) : chaque brique PORTE ses raccourcis
    (`UIBrick.shortcuts`), une page en fait l'UNION (celles de page par `volet.page_controls_config`,
    celles d'une surface par `ctx.shortcuts()`), et l'aide « ? » se construit de ces déclarations.
  - **La discussion d'origine, du 2026-10-27, jamais consignée** (retrouvée le 12/11 dans la
    transcription de la session « Briques UI », 14:07 → 21:31). Fabien : une page du PROFIL pour
    gérer les raccourcis de WAMA ; des PRÉRÉGLAGES de logiciels en plus du jeu par défaut de WAMA
    (cités dans la réponse : Premiere, DaVinci, Audacity, Reaper), ou des touches personnalisées
    par utilisateur ; et, « l'un n'empêche pas l'autre », un sélecteur de préréglage dans chaque
    application, hérité par toutes, en accordéon replié — il suit le profil par défaut, on le
    change pour cette application seulement. Puis, le soir : *« Ok pour lier les raccourcis
    clavier aux briques UI […] comme on le fait pour les modèles, les choix de presets seraient
    l'union des capacités des briques UI qui composent la page d'application. Mais toute brique
    UI n'a pas forcément de raccourcis clavier. Et surtout, il faudra bien faire attention à ne
    rien casser des raccourcis clavier existant. »* Ordre retenu alors : le registre d'actions
    d'abord (fait, étapes 0 à 3), les préréglages en données ensuite (une table « action →
    touche » chacun, conflits détectés), puis les deux endroits où choisir.
    ⚠ À accorder : le 27/10 plaçait la personnalisation sur une page du profil ; le 12/11 la
    place sur la page des briques UI, brique par brique, le profil regroupant.
  - **Ce qui manque** : aucune surcharge dans le code (`shortcut|raccourci` : rien dans
    `wama/accounts`). Et chaque touche est écrite DEUX fois — déclarée au registre, puis en dur dans
    le code de la brique (`e.code === 'KeyL'`) : une surcharge ne peut agir que si le clavier
    commun résout « touche → action » depuis la déclaration et ne passe à la brique que l'action.
    ↳ *(relevé du 2026-12-26 : dépassé le 15/11 (`common/utils/user_keys.py`, réglage des touches par compte).)*
  - **Décidé** : un utilisateur personnalise ses raccourcis, PAR BRIQUE, depuis la page des
    briques UI ; un PROFIL regroupe ces réglages — l'union des raccourcis des briques présentes ;
    il y a aussi des profils PAR APPLICATION, qui gardent le comportement d'aujourd'hui d'une page
    (le transcriber : ←/→ sautent de 5 s) et laissent converger à l'usage. Tout reste déclaré :
    l'aide « ? » montre les touches RÉSOLUES, jamais une liste écrite.
  - **Défauts du transport, validés le 12/11** (lecture de Fabien : Alt = le plus large, Maj =
    intermédiaire, Ctrl = le plus fin, les flèches seules = le plus petit pas). Les flèches et
    leurs combinaisons restent en TEMPS, uniformes dans tout WAMA, parce que la ligne de temps est
    maîtresse : ←/→ un pas de l'axe (`DEFAULT_STEP`, 1/30 s) ; Ctrl+←/→ 1 s ; Maj+←/→ 5 s ;
    Alt+←/→ 30 s ; Espace, J/K/L, Début / Fin inchangés. Le profil d'une application garde ses
    touches d'aujourd'hui (le transcriber : ←/→ = 5 s).
    ⏳ **Ouvert, consigné pour ne pas le redécouvrir** — le pas PROPRE À UNE SOURCE : une vidéo se
    lit image par image, une courbe échantillon par échantillon, mais un son à 44,1 kHz ne donne
    rien d'utile à l'échantillon, et une page du monde Data mêle des cadences sans commune mesure
    (GPS 1 Hz, vidéo 25 i/s, conduite et simulateur 60 Hz, ECG / EEG 1 000 à 2 000 Hz, son
    44,1 kHz) : un pas qui s'adapterait « aux sources » y deviendrait illisible. Piste (Fabien) :
    `,` et `.` pour le pas d'une source. ⚠ Aucune source n'a « la main » : l'axe est maître et
    porte la consigne de temps dans tout WAMA (`WAMA_DATA_WORLD §2`, §8.4) ; on parle de
    PRIORITÉ, déclarée — dans une app d'image et de vidéo elle va à la vidéo, dans une app de son
    au son ; une source sans pas utile (un son à l'échantillon) retombe sur le pas commun.
    ✅ *En musique, décidé et construit le 2026-12-06 (`ROUTE §10.7`, consigne de tempo) : `,` / `.`
    vont d'un TEMPS dès qu'une vue a posé ceux de ce qu'on joue, Alt+`,` / Alt+`.` d'une mesure, les
    parties restent à Alt+↑/↓ — la vue qui pose ses temps porte la priorité ; une priorité DÉCLARÉE
    par l'app pour les autres médias reste ouverte. Le pas est deux TOUCHES voisines sans Maj
    (Fabien, le même jour : « je parle des touches pas des symboles ») : `;` avance comme `.`, donc
    `,` `;` en AZERTY — où le point demandait Maj depuis le 12/11 — et Alt+`,` / Alt+`;`.* ⚠ `axis.stepSize()` rend
    aujourd'hui la période de la cadence la PLUS FINE déclarée (1 ms dès qu'une courbe à 1 000 Hz
    est posée) : à revoir avec cette règle ; ~~`step` n'a encore aucun appelant~~ *(périmé : `,` / `.`
    l'appellent depuis le 12/11 — ci-dessous —, et les boutons « Pas » du transport,
    `wama-transport.js:272-273` ; corrigé le 2026-12-06)*. ⚠ Relevé du jour (pages lues,
    non officielles) : les logiciels de montage donnent l'image aux flèches et un pas plus grand à
    Maj (5 images ou 1 s) ; VLC ordonne Maj 3 s, Alt 10 s, Ctrl 1 min — l'ordre de Ctrl et d'Alt
    n'a pas de norme. ⚠ Alt+←/→ est « page précédente / suivante » du navigateur : la touche doit
    être PRISE à chaque fois ; Alt+↑/↓ sont aux segments.
  - **Validé le 12/11** : le préréglage d'une page se DÉCLARE (la surface, comme une option
    d'emplacement, « action → touches ») ; ordre de résolution : défaut de la brique, puis
    préréglage de l'application, puis réglage de l'utilisateur.
  - **Où chaque chose se règle** (Fabien, 12/11 — une page par objet, aucune page de plus) :
    | quoi | où |
    |---|---|
    | la DISPOSITION DU CLAVIER (azerty, qwerty…) et le choix d'un préréglage de logiciel | le profil de l'utilisateur, avec la langue et les unités |
    | les touches d'une BRIQUE | la page des briques UI (le catalogue), brique par brique |
    | le préréglage d'une APPLICATION | la page des applications |
    ⚠ Ce que ce dernier point met en lumière : la page des applications ne dit aujourd'hui ni
    les DOMAINES d'une app, ni ses PAGES D'ÉDITION (les futurs onglets, `WAMA_DATA_WORLD §11.8`) —
    à compléter sur la page existante, de façon claire, plutôt que par une page de plus.
  - 🔄 **Premier pas, 2026-11-12 — le TRANSPORT lit une action, plus une touche.**
    `wama-keys.js` gagne `WamaKeys.action(frappe, propriétaire, défauts)` et `WamaKeys.remap` : une
    touche se dit par sa position (`KeyJ`, `Shift+ArrowLeft`) ou par le caractère qu'elle produit
    (`,` — où que la disposition du clavier la mette) ; une surcharge redonne ses touches à une
    action par son NOM, les autres gardent les leurs. ⚠ Rien n'appelle encore `remap` hors de
    sa garde : c'est le préréglage d'une page qui le fera (un premier lecteur d'un `keymap` servi
    par la page a été retiré à la revérification — il n'avait pas d'écrivain et refaisait la
    lecture de `wama-page-controls.js`). `Shortcut.names` nomme l'action de chaque
    touche. Le magnéto (`WamaAxis.keys`, donc les surfaces et la visionneuse) demande l'action à sa
    table `TRANSPORT_KEYS` ; aucune touche existante ne change. NEUF : `,` et `.` reculent et
    avancent d'un pas, la lecture arrêtée — premier appelant de `axis.step` ; ⚠ le pas reste celui
    de la cadence la plus fine déclarée (point ouvert ci-dessus). Gardes : `BrickShortcutsTest`
    (la table du transport ET le registre disent la même chose, touche par touche et nom par nom —
    contre-épreuve : un nom changé dans le code → rouge ; résolution et surcharge jouées en V8).
    Au navigateur : `common.preview_sync` 18/18 (touches de la visionneuse). ⚠ Non rejoué :
    `transcriber.editor_parity` (75 gestes, demande un serveur).
    ✅ **Le RELÂCHÉ d'une touche, même jour** : le clavier commun le donne à celui qui a PRIS
    l'appui (`up(e)` d'une inscription), et à personne d'autre — une frappe que nul n'a prise n'a
    pas de relâché. Le Touch de l'écriture à la lecture (R maintenu) et le transport (Espace
    relâché sur un bouton cliqué) n'écoutent plus le `keyup` de la page de leur côté ; la
    visionneuse, couche qui garde le clavier, le passe au magnéto comme l'appui. Le compte des
    écoutes directes (`PageKeyListenersTest.REMAINING`) perd ses deux dernières entrées de
    briques. Garde : `BrickShortcutsTest.test_the_release_of_a_key_goes_to_the_one_who_took_its_press`.
    ✅ **Les deux outils du temps, même jour** : l'outil Bornes de la ligne de temps (C,
    `TIMELINE_KEYS`) et l'enregistrement de l'écriture à la lecture (R, `WRITING_KEYS`) lisent
    leur action au clavier commun ; Échap ne se redonne pas. Une touche se lit désormais par sa
    POSITION, comme le registre la déclare (`KeyC`, `KeyR` — les trois briques lisaient le
    caractère) : identique en azerty et en qwerty ; une autre disposition passera par le
    préréglage de clavier du profil. La règle « Maj seule ne retire pas une touche que la table
    ne distingue pas » est au clavier commun, une fois. La garde de présence compte le clavier
    commun parmi les sources d'une brique qui lui demande ses actions (les modificateurs s'y
    lisent).
    ✅ **La liste de segments, 2026-11-13** : sa Navigation lit ses actions à `SEGMENT_KEYS`
    (↑/↓, Tab / Maj+Tab, Entrée, Ctrl+Entrée, Alt+↑/↓, Alt+L). Une même action vaut dans les deux
    modes : « segment suivant » déplace la lecture en Navigation et change de champ en Édition.
    Les touches de l'Édition qui dépendent de la place du curseur (scinder, fusionner en bout de
    texte) et Échap restent lues dans le champ. **Aucune régression admise** (Fabien, 13/11) :
    les frappes que l'ancien code acceptait sans les dire sont DÉCLARÉES — Ctrl+↑/↓ choisit un
    segment comme ↑/↓, Alt+Entrée édite comme Entrée — et MAJ ne retire jamais une touche que
    la table ne distingue pas (Alt+Maj+L, Ctrl+Maj+Entrée ; règle du clavier commun, Ctrl et Alt
    faisant toujours une autre touche ; Ctrl+Maj+Espace reste hors du magnéto, comme avant).
    Ctrl+Alt+Entrée (couper) et Ctrl+Alt+↑/↓ (segment précédent / suivant), que l'ancien code
    acceptait parce qu'il ne regardait qu'un modificateur à la fois, sont déclarées aussi
    (2026-11-14) : plus aucune frappe de l'ancien éditeur n'est perdue.
    La partition (`SCORE_KEYS`) est portée le même jour par la session du composer, qui ajoute la
    garde GÉNÉRIQUE `EveryKeyTableFollowsTheRegistryTest` (toute brique qui appelle littéralement
    `WamaKeys.action(e, '<brique>', TABLE)` a sa table égale au registre) ; la table du
    transport, lue sous un autre nom, garde sa vérification propre.
    ✅ **Les zones de détection, 2026-11-13** (`BOXES_KEYS` : Suppr / ⌫, R, N, F ; Échap lu à
    part) — même ensemble de frappes qu'avant (Ctrl et Alt refusés, Maj sans effet). ⚠ Aucun
    scénario ne joue ces touches au navigateur : `common.ui_bricks_capture` n'atteste que
    l'ouverture de la page sans erreur de script.
    ✅ **La file, 2026-11-13** (`QUEUE_KEYS` : Ctrl+A) — première touche dite par son
    CARACTÈRE avec un modificateur (`Ctrl+a`) : en azerty, A n'est pas à la place de `KeyA`. Le
    registre la déclare ainsi, `key_label` l'affiche en majuscule, et une lettre se lit en
    minuscule au clavier commun (Maj et le verrouillage des majuscules ne la changent pas).
    Ctrl+Maj+A reste hors de la file, comme avant.
    ✅ **La navigation de la visionneuse et la RÈGLE DES FLÈCHES, 2026-11-14** (`VIEWER_KEYS`,
    dans `media-preview.js`) — premier pas qui CHANGE un comportement (décision de Fabien du
    12/11) : à l'arrêt les quatre flèches naviguent, comme avant ; PENDANT LA LECTURE, ←/→ vont
    au transport (un saut dans le média) et ↑/↓ restent à la navigation ; Espace, J/K/L, `,` `.`,
    Début / Fin toujours au transport. « Transport en cours d'utilisation » est lu comme « le
    média joue » (`axis.playing()`) : aucun état à retenir, aucune touche pour en sortir — la
    pause rend les flèches. La navigation se lit sans ses modificateurs, qu'elle a toujours
    ignorés. Gardes : `ViewerTransportKeysTest` (V8, vrai clavier et vrai axe), et trois mesures
    neuves au scénario `common.preview_sync` (« . » fait un pas, → saute pendant la lecture,
    → navigue à l'arrêt).
    ⚠ **Régression de la veille trouvée et corrigée** : une touche NOMMÉE n'était lue qu'à sa
    place — l'Entrée et les flèches du pavé numérique (`NumpadEnter`, `Numpad4`) ne répondaient
    plus sur les briques portées, qui lisaient avant ce que la touche produit. `WamaKeys.action`
    lit les deux.
    ✅ **Annuler / rétablir, 2026-11-14** (`HISTORY_KEYS`, dans `wama-history.js`, pour la
    brique « Actions de la surface », `card_history` « Historique » depuis le 2026-12-21) — Ctrl+Z, Ctrl+Maj+Z, Ctrl+Y, dites par leur CARACTÈRE
    (`Ctrl+z`, `Ctrl+Shift+z`, `Ctrl+y` : en azerty, Z est à la place de `KeyW`) ; le registre,
    qui les déclarait par leur place (`Ctrl+KeyZ`), dit maintenant ce que le code lit. Une lettre
    dite par son caractère peut donc nommer Maj : `WamaKeys.action` cherche d'abord `Shift+` et
    la lettre, puis la lettre seule (Ctrl+Maj+Y rétablit, comme avant). Même ensemble de frappes
    qu'avant (Alt refusé, ⌘ lu comme Ctrl, champ de formulaire laissé à sa pile native). Joué au
    navigateur : `common.history.studio`, `transcriber.editor_parity`.
    ✅ **L'inspecteur, 2026-11-14** (`INSPECTOR_KEYS` : ↑/↓ card précédente / suivante, Entrée
    et Espace déplier / replier ; Échap lu à part) — lu SANS ses modificateurs, que la sélection
    a toujours ignorés (même choix que la navigation de la visionneuse). C'était la dernière
    brique : la liste `NOT_YET_NAMED` de la garde générique est VIDE, toute brique qui teste
    encore ses touches à la main est désormais un écart neuf.
    ✅ **Le PRÉRÉGLAGE DÉCLARÉ d'une page, 2026-11-14** — une option d'emplacement, `keys`
    (`surfaces.KEYS_OPTION`) : « action → touches », les actions étant celles que la brique de
    l'emplacement nomme. `Surface.keymap()` le rassemble par brique, `keymap_problems()` le refuse
    à l'enregistrement de la surface (action inconnue de la brique, touche donnée à deux actions,
    deux emplacements d'une même brique qui se contredisent). Le noyau (`wama-surface.js`) le
    donne au clavier commun (`WamaKeys.remap`) AVANT de monter les briques ; le serveur résout les
    raccourcis servis par la même règle (`resolve_shortcuts` : une action surchargée prend ses
    touches de la surcharge, une touche donnée quitte l'action qui l'avait) — l'aide « ? » et les
    infobulles disent donc les touches de CETTE page. Option d'emplacement : le manifeste de
    l'app la porte et le générateur la rend sans une ligne de plus.
    Premier préréglage : la page de correction du transcriber garde ←/→ = 5 s et Maj+←/→ = 30 s
    (`transcriber/surfaces.py`, emplacement `transport`) ; il dit aujourd'hui ce que disent les
    défauts, rien ne bouge — il tiendra la page quand les défauts changeront.
    La visionneuse lit désormais ses actions sous SON nom (`media_viewer`, plus celui du
    transport) : le préréglage d'une page ne change pas ses touches, dont l'aide montre les siennes.
    Gardes : `BrickShortcutsTest` (serveur et clavier commun résolvent pareil, touche par touche,
    en V8 — contre-épreuve : la règle « une touche donnée quitte son action » retirée → rouge ;
    un préréglage qui donne au transport une touche de la ligne de temps est un conflit),
    `ViewerTransportKeysTest`, et au navigateur `common.ui_bricks_capture` : sur chaque surface
    ouverte, chaque touche du préréglage répond par son action au clavier commun de la page
    (contre-épreuve : préréglage non transmis → échec). ⚠ La jumelle `transcriber_01` n'est pas
    régénérée (sa recréation est à la session des domaines).
    ✅ **Les DÉFAUTS du transport, 2026-11-15** (validés le 12/11) — les flèches sont en temps, du
    plus fin au plus large : ←/→ seules un pas de l'axe (`DEFAULT_STEP`, 1/30 s — la lecture
    s'arrête, comme pour `,` `.`), Ctrl+←/→ 1 s, Maj+←/→ un saut (5 s, celui des boutons), Alt+←/→
    six sauts (30 s). Quatre actions de plus à la table (`nudge_back/forward`,
    `jump_back_short/forward_short`) ; `,` `.` gardent le pas de la cadence la plus fine (le pas
    d'une source PRIORITAIRE reste ouvert, plus haut). Chaque page garde l'usage qui lui va PAR SON
    PRÉRÉGLAGE, jamais par un cas dans le code (Fabien, 15/11 : « le code est identique, seul le
    réglage est adaptatif ») :
    la page de correction du transcriber garde ←/→ = 5 s et Maj = 30 s (le pas y reste à `,` `.`,
    Ctrl = 1 s lui vient des défauts, Alt n'y est donné à rien) ; la VISIONNEUSE, qui n'est sur
    aucun emplacement, donne le même préréglage au magnéto qu'elle porte
    (`VIEWER_TRANSPORT_PRESET`, `axis.keys({preset})`) : pendant la lecture ←/→ y sautent de 5 s —
    un pas de 1/30 s n'y servirait à rien. La règle d'une surcharge est écrite une fois au clavier
    commun (`WamaKeys.resolve`, que `tableOf` emprunte). ⚠ Régression de la veille corrigée : le
    test du transcriber qui compare les options du transport ne connaissait pas le préréglage
    (`tests_editor_axis`, rouge depuis `59354ff37`, non lancé ce jour-là).
    Gardes : `BrickShortcutsTest` (les quatre défauts, ce que garde la page de correction, le
    préréglage de la visionneuse égal à celui de la page), la mesure V8 des quatre pas et du
    préréglage sur un vrai axe, `ViewerTransportKeysTest` ; au navigateur `transcriber.editor_parity`
    (→ = +5 s) et `common.preview_sync` (→ saute pendant la lecture, navigue à l'arrêt).
    ✅ **Le RÉGLAGE PAR COMPTE, première page — 2026-11-15** : troisième étage de la résolution
    (défaut de la brique, préréglage de la page, réglage du compte). Une surcharge par brique,
    `{action: [touches]}` — la forme du préréglage d'une page, validée par la même règle
    (`surfaces.override_problems`, que `keymap_problems` emprunte) ; gardée en UN réglage de
    compte (`utils/user_keys.py`, `UserAppSetting` `common` / `keys`), seul ce qui est posé étant
    écrit. Le compte passe APRÈS la page : `merge_overrides` (une touche que le compte donne
    quitte l'action à qui la page la donnait), et la page sert UNE table fusionnée
    (`Surface.keymap_for`, `to_dict(account_keys)`) que le noyau donne au clavier commun comme
    avant ; les briques de PAGE (file, inspecteur, visionneuse) reçoivent les leurs par les
    contrôles de page (`page_controls_config` → `keys`, `wama-page-controls.js`). L'aide « ? »
    et les infobulles disent les touches résolues pour ce compte.
    Où cela se règle : la page des briques UI, brique par brique (décision du 12/11) — chaque
    touche d'une action nommée y est cliquable pour un compte connecté (`wama-key-settings.js` :
    un clic, puis la frappe, prise par une COUCHE du clavier commun ; Échap annule ; « Rétablir
    les touches par défaut » retire le réglage de la brique). Route `common:brick_keys`.
    Gardes : `tests_ui_bricks_page.AccountKeysTest` (gardé pour le compte seul, refus de ce qui
    ne s'applique pas, compte après préréglage et même résolution par le clavier commun en V8,
    le module de page joué en V8 avec le vrai clavier, une entrée périmée jamais servie) ;
    contre-épreuves : validation neutralisée → rouge, touches non servies à la page → rouge.
    ✅ **Les CONFLITS détectés et corrigeables, 2026-11-15** (Fabien : « il faut détecter les
    conflits de raccourcis et permettre de les corriger ») — la règle « une touche de portée page
    n'a qu'une brique par page » n'était écrite que dans un test : elle est au registre
    (`surfaces.key_conflicts`, que `BrickShortcutsTest` emprunte pour chaque surface déclarée).
    Le réglage d'un compte y passe (`user_keys.account_conflicts`) sur chaque surface déclarée et
    sur les briques de page ; un conflit n'est PAS refusé (il n'existe que là où les deux briques
    sont ensemble), il est DIT : sur la page des briques, la touche est cernée sur les DEUX
    briques, avec la brique en face et la page (« aussi prise par « Ligne de temps » sur
    Transcriber · Correction »), et se corrige comme elle se règle — un clic, une autre frappe,
    sur l'une ou l'autre. Garde : `AccountKeysTest` (contre-épreuve : réglage non passé à la
    règle → rouge).
    ✅ **Joué au NAVIGATEUR, 2026-11-15** — scénario `common.brick_keys` (7 gestes : touche
    cliquable, clic puis frappe gardée et montrée, Échap, conflit dit sur les deux briques, levé
    par une autre frappe, « Rétablir », aucune erreur de script).
    ✅ **Ce qu'il a MESURÉ, et tranché le jour même (Fabien : ouvrir la page des briques à tout
    compte connecté)** : la page se lisait sous le droit des Registres, que la politique EN BASE
    de l'instance réserve au rôle `ingenierie` — un compte ordinaire était renvoyé à l'accueil.
    Le registre des briques déclare maintenant que sa page est aussi celle d'un compte
    (`Registry.account_page`) : tout compte connecté la lit, le visiteur jamais ; le scénario
    est joué par le compte de test STANDARD. Détail et ce qui reste à trancher (la page des
    applications est fermée de la même façon) : `PROFILES_PERMISSIONS §1.5`.
    ✅ **La FICHE d'une app sur la page des applications, 2026-11-15** (décisions de Fabien :
    la file et ses domaines, puis les pages d'édition ; le préréglage de touches se montre PAR
    PAGE d'édition, pas par app — corrige « le préréglage d'une application » du 12/11 ; la
    fiche MONTRE, les touches se règlent sur la page des briques ; la visionneuse n'y figure pas,
    c'est une brique de toutes les pages) : `volet.app_pages(app)` lit les domaines
    (`app_modes`) et les surfaces de l'app — ce à quoi chacune se réserve (`Surface.only`), ses
    briques, et les raccourcis que son préréglage déplace, tels que la page les lit. Le détail
    du volet gagne une forme générique, `rowsFrom` (des lignes calculées d'une liste des
    données, `wama-inspector-autofill.js`). Garde : `tests_volet.AppPagesTest` (toute app du
    catalogue, toute surface déclarée). ⚠ Une app du Lab (hors catalogue) n'a pas de fiche.
    ✅ **Revérification du 2026-11-15, quatre écarts ramenés** : (a) l'ASSISTANT listait les
    touches par défaut (`volet.page_interface`) — faux sur une page qui garde les siennes par
    préréglage (la page de correction : ←/→ un saut) et aveugle au réglage du compte ; il lit
    désormais les touches RÉSOLUES pour le compte qui demande, et chaque raccourci dit le nom de
    ses actions (`names`) ; (b) le geste de la page des briques n'avait pas son outil
    (`AGENTS.md`, philosophie point 5) : `tool_api.set_brick_keys` — une action, ses touches ;
    sans action, la brique est rétablie ; mêmes validation et signalement de conflit ; (c) le nom
    donné à une frappe qu'on enregistre se décidait dans le module de la page : il est au
    clavier commun (`WamaKeys.nameOf`), à côté de `action` ; (d) la carte des mécanismes
    rattache `utils/user_keys.py` et `wama-key-settings.js` au clavier des briques. Garde :
    `tests_volet` (l'assistant dit le préréglage de la page, règle une touche, voit le conflit,
    rétablit).
    ⚠ Limites dites : (1) la fiche d'app n'est vérifiée qu'au serveur et en V8, pas au
    navigateur ; (2) un conflit n'est cherché qu'entre touches de portée « page » — une
    touche de portée « brique » (qui n'agit que le focus dans sa brique) n'y entre pas ; (3) la
    visionneuse lit deux tables sous un même nom (navigation, magnéto), et son registre ne nomme
    pas les sauts : ils ne se règlent pas encore par compte ; (4) une action tue ne se rétablit
    que par « Rétablir » de toute la brique ; (5) l'aide « ? » d'une page ne signale pas encore
    un conflit, seule la page des briques le fait.
    ⏳ Restent : sur le PROFIL, la disposition du clavier et le choix d'un préréglage de logiciel
    (aucun préréglage de logiciel n'existe en données) ; sur la page des APPLICATIONS, le
    préréglage d'une application. → Chantier des PRESETS (raccourcis et agencements portés sur la
    famille à auteur commune, presets système et utilisateur) : `WAMA_COLLABORATION §4.8`
    (2026-12-09).
- ⏳ **VISION, à ne pas oublier (Fabien, 2026-11-12) — composer une page D'ÉDITION DE ZÉRO.** On a
  le catalogue des briques et des pages dont on arrange les briques ; rien ne permet de partir
  d'une page vierge, d'y tirer des briques du catalogue et de les disposer pour créer une
  nouvelle page (à la façon de KNIME). Le besoin viendra aussi du monde Data : composer des pages
  de visualisation pour les rapports statistiques. Elle compléterait la création de pages
  depuis le Studio, si celle-ci reste pertinente — une discussion a eu lieu, son issue n'a pas
  été retrouvée le 12/11 (à chercher avant d'ouvrir le sujet). Proche des points confiés au monde
  Data (`WAMA_DATA_WORLD §8.4`, point 4 : le montage à chaud d'une vue). Rien n'est décidé.
  **Redemandé le 2026-11-18 (Fabien, à propos des briques Partition du composer)** : *« Ce qu'il
  manque encore, c'est de pouvoir ajouter une brique UI à la volée et de pouvoir fabriquer une page
  d'édition par assemblage de briques UI. Mais ce sera à faire dans une session dédiée aux briques
  UI. »* — deux gestes : AJOUTER une brique du catalogue à une page existante (aujourd'hui une page
  n'arrange que les briques que sa surface déclare), puis PARTIR d'une page vierge.
  **Précisé le 2026-12-01 (Fabien)** : *« une fenêtre qui contient toutes les briques, détachée ;
  on drag&drop une brique UI depuis la fenêtre pour l'ajouter dans une page de WAMA. Il faudra
  aussi prévoir la gestion des briques UI pour chaque utilisateur : il peut déplacer et
  redimensionner, il faut qu'il puisse en supprimer et en rajouter »* ; puis *« on a déjà le
  registre des briques UI, il faut s'appuyer dessus »*. ✅ **DÉCIDÉ ce jour-là** (question posée,
  option recommandée retenue) : la **palette est FLOTTANTE, ouverte par « Modifier la
  disposition »** (les contrôles de page, `wama-page-controls.js`) — un panneau qu'on déplace, qu'un
  bouton DÉTACHE dans sa propre fenêtre (le geste « autre fenêtre » de la disposition commune,
  `wama-brick-layout.js` `openWindow`) ; hors du mode disposition, elle n'occupe aucune place.
  Écartés : un tiroir du menu gauche, la page du catalogue ouverte en fenêtre permanente.
  **Ce qui existe et que la palette LIT, sans seconde liste** : le registre `surfaces.BRICKS`
  (nom, description, `consumes`, `declarations`, `mount` ou `script`) — celui que lisent déjà la
  page du catalogue (`ui_bricks.html`) et l'assistant (`volet.page_interface`), et que l'en-tête de
  `surfaces.py` désigne comme « la palette » depuis le 2026-10-10. La disposition est déjà gardée
  PAR COMPTE et par page (`volet.layout_of`, réglage `panel_layout`, `clean_layout`).
  **Ce qui manque, mesuré** : `clean_layout` OUBLIE toute case que la page ne déclare pas
  (`surfaces.py`, `if slot_id not in declared: continue`) — rien ne peut donc être AJOUTÉ ; aucun
  geste ne RETIRE une brique (le « masqué » de `wama-brick-layout.js` `syncShown` suit le contenu de
  la section, pas l'utilisateur) ; une brique de PAGE se monte par un gabarit rendu au serveur
  (`mount`), donc une brique déposée à chaud demande une route qui la rend avec le contexte de la
  page ; et la palette doit dire quelle brique PEUT aller sur quelle page (ce qu'elle lit —
  `consumes` / `declarations` — contre ce que la page porte), une brique incompatible grisée avec
  sa raison.
  ✅ **Marche ① — RETIRER une brique, le 2026-12-01.** Disposition modifiable, la croix du titre
  d'un panneau (`wama-brick-layout.js`, `removeBrick`, parmi les outils de pile : masquée une fois
  figée) retire la brique de la page pour ce compte. Le retrait est GARDÉ avec la disposition
  (`removed`, une liste d'emplacements déclarés, `surfaces._clean_removed` dans `clean_layout` —
  la règle du volet, du centre et des surfaces, donc des trois à la fois) ; la brique reste
  MONTÉE, garée hors des zones par le geste qui gare déjà un panneau vide (`shownOf`, `syncShown`) :
  la page la retrouve par ses identifiants, rien ne se démonte. Un panneau retiré seul quitte son
  bord ; dans une pile, la brique se masque et la pile reste. « Par défaut » ramène tout ; une
  disposition qui ne porte qu'un retrait compte comme disposée (`volet.is_arranged` : seule la
  grille sait garer). L'assistant fait le même geste (`tool_api.remove_page_brick` →
  `volet.remove_brick`, une brique du registre ou un emplacement, page ou surface) et dit ce qui
  est retiré (`get_page_interface`, `removed`) ; « Par défaut » reste `reset_page_layout`. Direct
  le dit quand c'est sa card d'entrée qui est retirée (`data-direct-removed`, lu de la disposition
  du compte). Gardes : `tests_volet.PanelBricksTest.test_a_removed_brick_is_kept_with_the_layout_and_comes_back_by_default`
  (contre-épreuve : la liste neutralisée → rouge) ; scénario **`common.panel_layout`** étendu
  (croix, garé dans la page, gardé au serveur, retiré au rechargement, ramené par « Par défaut »).
  ✅ **Marches ② et ③ — la PALETTE, REMETTRE et AJOUTER, le 2026-12-05** (Fabien : *« il faut
  commencer par la palette des briques tirées depuis le registre des briques »*).
  · **La palette** (`wama-brick-palette.js`, chargée au premier besoin par `wama-page-controls.js`) s'ouvre avec la
    disposition et se ferme avec elle ; le bandeau a un bouton « Briques » pour la montrer. Depuis le 2026-12-25 elle
    est une BRIQUE, en onglet du volet gauche derrière l'explorateur (« La palette est une brique », plus bas) ; un
    bouton de son titre la fait flotter, un autre la range. Pas sur un téléphone. *(Du 2026-12-05 au 2026-12-24 elle
    prenait la place du volet gauche, puis son bas : `REMOVAL_LEDGER R326`.)*
    Elle ne tient aucune liste : le serveur rend le registre vu de la page (`volet.palette`, route
    `common:brick_palette`), la disposition ce que la page porte (`layout.bricks()`). Quatre groupes : retirées de la
    page, à ajouter, sur la page, pas sur cette page (avec la raison du serveur).
  · **Remettre** une brique retirée : un clic, ou un glisser aux repères des panneaux de la page — un bord, une pile,
    à côté d'un panneau épinglé, et une repère de plus, la CASE visée d'une zone (`dragIn`, `cellTarget`) ; le lâcher
    passe par le même geste que celui d'un panneau (`settleDrop`).
  · **Ajouter** une brique que la page ne déclare pas : sur une page d'ÉDITION seulement (une page d'app tire ses
    briques de son gabarit). La règle est UNE fonction, `Surface.fit` : brique connue, pas déjà là, ce qu'elle
    affiche lu par la page — `fits_reads`, les natures de média qu'elle montre avec la seule option `role` (Document
    source : une image ; Ligne de temps : un son), ou `fits_edits`, une page qui édite (Versions, Actions). Ses
    options viennent de la déclaration seule, jamais du client. Gardée par sa CLÉ avec la disposition (`added`,
    `_clean_added` dans `clean_layout`), posée sous les briques déclarées (`Surface.with_added`) avec ses scripts et
    ses touches ; sa croix la retire et elle n'est plus « ajoutée » ; « Par défaut » la retire. Mesuré le jour même :
    la revue de l'anonymizer peut recevoir « Document source », la correction du transcriber « Versions », la
    partition du composer « Ligne de temps ». La vidéo n'est pas proposée (deux lectures), le transport non plus.
  · **L'assistant** fait le même geste : `add_page_brick` (`volet.add_brick`), et `get_page_interface` dit ce qui
    peut s'ajouter (`addable`).
  · **Pas encore** : une seconde copie d'une brique déjà sur la page ; ajouter sur une page d'app.
  Gardes : `tests_volet.PanelBricksTest.test_the_palette_shows_the_whole_registry_and_places_what_the_page_can_carry`
  (toutes les surfaces, tout le registre ; contre-épreuve : `Surface.fit` neutralisée → rouge, `_clean_added`
  neutralisée → rouge) et `…test_the_palette_sorts_the_bricks_from_the_registry_and_the_page` (V8) ; scénarios
  **`common.panel_layout`** étendu (remettre d'un clic, puis d'un glisser) et **`common.surface_palette`** (ajouter
  d'un clic, rechargé, retirée puis reposée d'un glisser, « Par défaut ») — joués sur un serveur jetable : 7/7, et
  `common.surface_layout` 10/10, `common.surface_stack` 22/22, `common.page_controls` 10/10 inchangés.
  **Revérifié le 2026-12-05 au soir** (relecteur neuf, puis WAMA relancé : `common.surface_palette`,
  `surface_layout`, `surface_stack`, `page_controls` 4/4 en service ; `panel_layout` 23/24, le rouge d'avant sur la
  hauteur du panneau « assistant »). Ramené : « Versions » ne se propose plus sur une page qui ne garde pas les
  versions de ce qu'elle édite (`UIBrick.fits_kept`, `Surface.keeps_revisions`, la règle que lisait seule la liste
  des versions) ; « toujours là » lu d'une règle (`volet.always_there` : une brique de page montée par un script),
  plus une clé écrite deux fois ; les touches des briques ajoutées confrontées entre elles (`fit(beside=)`) ; le
  retrait d'une brique ajoutée rend son emplacement et ne promet plus que « Par défaut » la ramène ; le seuil de
  largeur lu de la grille (`WamaBrickLayout.narrow`) au lieu de trois recopies ; le test de contrat sans nom
  d'app. ✅ *(relevé du 2026-12-26 : soldé le 05/12 (`84ec743a2`).)* Reste : une touche que le compte
  règle APRÈS avoir ajouté une brique n'est confrontée qu'aux pages
  déclarées (`user_keys.account_conflicts`) — à prendre avec la marche ⑤.
  ✅ **Marche ④ (2026-12-05, le soir)** : la palette s'ouvre dans SA fenêtre (bouton de son titre ; depuis le
  2026-12-25 l'épingle, « Dans une autre fenêtre », comme toute brique), à poser à
  côté de la page, qui reprend sa largeur. Un clic y pose toujours une brique ; on la GLISSE d'une fenêtre à
  l'autre par le glisser natif du navigateur, seul à traverser les fenêtres, qui arrive sur les mêmes repères
  (`layout.dragIn`) ; « Remettre dans la page » ou la fenêtre fermée la ramène, rangée. Rien ne se garde (un
  navigateur n'ouvre une fenêtre qu'au geste). La fenêtre est celle des panneaux décrochables (2026-10-28,
  plus bas), et tout son trajet avec elle : `WamaLayout.popup` (dans le moteur jusqu'au 2026-12-15) ouvre la fenêtre et `carry` y DÉPLACE
  l'élément, rejoue ses gestes sur la page (`relay` : les raccourcis de la page marchent depuis la palette)
  et le reprend à la fermeture — un seul geste, que `openWindow` et la palette empruntent (Fabien, le soir
  même : *« à bien réutiliser l'existant, on avait déjà fait les fenêtres décrochables »*). Sur la page, le
  glisser se tient à la capture : une zone de dépôt de fichiers ne s'allume ni ne prend la brique, et une
  page qui ne peut pas la recevoir (disposition figée ou étroite) ne l'accepte pas. Relu par un relecteur
  neuf : six défauts corrigés le jour même (une écoute de la page par fenêtre ouverte, une frappe sur un
  bouton de la palette qui partait aussi à la page, le glisser accepté puis ignoré, deux redimensionnements
  à la fermeture, et un scénario qui pouvait passer sans glisser). Scénario `common.surface_palette` étendu (11/11 ;
  contre-épreuve : glisser natif neutralisé → rouge sur ce geste), `common.surface_stack` 22/22 inchangé —
  joués depuis un arbre de HEAD, le modèle de l'anonymizer de l'arbre portant une migration non jouée d'une
  autre session.
  ✅ **Marche ⑤ — la gestion par compte (2026-12-05, la nuit)**. La page des briques, où chacun règle déjà
  ses touches, dit aussi **« Mes pages disposées »** : chaque page dont le compte garde une disposition,
  volet d'une page ou page d'édition, avec ce qu'il y a ajouté (+) et retiré (−), « Rétablir » (le geste de
  « Par défaut ») et **« Tout rétablir »** (route `common:brick_layouts_reset`, un formulaire). La liste se
  lit où les dispositions se gardent (`volet.arranged_pages`, par `user_settings.posed_settings` et
  `layout_home`), jamais d'une seconde liste ; les touches ne bougent pas. L'assistant fait de même :
  `list_page_layouts`, `reset_all_page_layouts` (sur accord : rien ne se défait). Et le reste de la
  revérification : l'AJOUT d'une brique juge les touches du compte (`Surface.fit(keys=)`, la palette et
  `add_page_brick`), et une touche réglée APRÈS l'ajout se dit en conflit sur la page où la brique est
  ajoutée (`user_keys.account_conflicts(user=)`, `volet.added_bricks`). Mesuré : aucune brique que
  reçoit une page ne prend aujourd'hui de touche de page (celle de la ligne de temps suit une option qu'un
  emplacement ajouté n'a pas) — le test s'appuie sur une brique-sonde inscrite le temps du test. Gardes :
  `PanelBricksTest.test_an_account_lists_the_pages_it_arranged_and_puts_them_back` et
  `…test_the_keys_of_an_account_are_judged_with_the_bricks_it_added` (contre-épreuves : touches du compte
  ôtées de `fit`, briques ajoutées ôtées des conflits, rétablissement neutralisé → trois rouges).
  ✅ **Déplacée dans Mon espace le 2026-12-06 (Fabien)** : *« WAMA est ce qui est commun à tous. Mon espace
  ce qui est propre à l'utilisateur. Mon atelier, ce qui est personnalisable mais peut-être partagé au
  commun. »* La liste quitte le registre des briques pour une page à elle, **« Mes pages »**
  (`common:my_pages`, entrée `my_pages` du menu du compte), en tuiles avec la fiche au volet comme « Mes
  partages ». Une page n'y figure que si sa disposition CHANGE quelque chose (`volet.layout_changes`) —
  mesuré le jour même : six des treize dispositions gardées d'un compte ne changeaient rien (cadenas
  rouvert puis refermé). Chaque tuile dit ce qui a changé, brique par brique : ajoutées, retirées,
  déplacées (l'ORDRE dans sa zone a changé — une brique remontée parce qu'une autre est partie ne l'est
  pas), redimensionnées, passées au volet ou au centre, épinglées, empilées, cadenas laissé ouvert. Deux
  pages d'édition de même nom se distinguent par leur nature de média (`Surface.only`). La page des
  briques garde le réglage des touches et dit, dans sa présentation, les deux sortes de pages que les
  briques composent. Garde : `…test_a_page_is_listed_by_what_its_layout_changes` (contre-épreuve :
  `layout_changes` remplacé par une constante → rouge).
  ⏳ **Ensuite** : la page vierge.
- 💡 **PRÉRÉGLAGES DE PAGE PAR NIVEAUX — question de Fabien, 2026-12-04, rien n'est décidé.** *« Même si chaque
  utilisateur peut ajuster son interface, on peut imaginer beaucoup de templates possibles […] ce qui manque
  ce n'est pas justement un système de presets de template qui suive les niveaux. Un niveau système + unité,
  permettrait d'avoir des presets de templates communs, par exemple un preset par instrument dans le domaine
  musique »* (à propos du prompteur, `WAMA_VISION_COMPLET §6.6.1`).
  **Ce qui existe** : UNE disposition par compte et par page, sans nom, non partageable (`volet.layout_of`,
  `clean_layout`) ; les niveaux de partage et la promotion validée par un administrateur (`ScopedVisibility`,
  `ROADMAP §29`), déjà portés par une personnalisation, le thème (`UserTheme`) ; les profils de réglages NOMMÉS,
  décidés et non construits — gérés dans l'app, ceux du système déclarés dans le code (`ROADMAP §22.5`).
  **Avis du concile** (même jour, deux passes) : partagé sur l'objet — un modèle de page neuf, plusieurs
  dispositions nommées, ou UN objet qui porte réglages et disposition ; les deux arbitres ne disent pas la même
  chose. D'accord sur le reste : un préréglage partagé n'écrase JAMAIS ce que quelqu'un a ajusté ; la liste ne
  montre que ceux de la page et du domaine ouverts ; un instrument est une DONNÉE que lisent les briques.
  **Recommandation de la session** : un seul objet, le profil nommé de `§22.5`, dont la disposition de la page
  devient une partie facultative. Un préréglage « Violon » est fait des deux (les briques montrées ET leurs
  réglages) ; deux objets feraient deux listes à choisir pour un même geste, la multiplication que Fabien
  craint (`ROADMAP §31.7`). Qui n'a rien ajusté suit le préréglage quand il change ; qui a ajusté garde sa page,
  et on lui propose de reprendre le nouveau. ~~⏳ Décision de Fabien.~~
  ✅ **DÉCIDÉ le 2026-12-05 (Fabien) : DEUX objets, pas un — la recommandation ci-dessus est écartée.** *« On ne
  peut pas mélanger des presets de formats de sortie, de conversion et des presets de templates »* ; *« On charge
  un preset de template pour accéder au template de l'app. Et dans ce template, on peut changer le profil de
  réglages. Si on mélange les 2, comment ça se passe si le template est le même dans 2 presets qui ont des réglages
  différents ? »* ; *« ces 2 presets ne se choisissent pas au même endroit »*.
  (a) les **profils de réglages** (`ROADMAP §22.5`) : comment un élément est traité, choisis DANS la page ;
  (b) un objet d'**interface** qui définit toute la page, et sans doute toute l'APP : quelles briques, leur place et
  leur taille, onglets ou non, volets latéraux masqués ou non, son esthétique. *« Ça permettrait d'aligner le
  fonctionnement avec les app publiées avec leur propre url et leur propre esthétique […] un professeur pourrait
  accéder directement à une app […] sans devoir passer par WAMA. Pareil pour un chercheur. »* Une app publiée
  correspondrait à l'un de ces objets, qui porte son adresse (Fabien, 2026-12-04, session des comptes).
  ⏳ **Restent ouverts** : le NOM (*« peut-être que preset n'est pas le bon terme »* — proposé par la session :
  « interface », la « disposition » restant le mot d'UNE page) ; le niveau, page ou app (proposé : l'app, qui
  porte les dispositions de ses pages) ; si une interface peut DÉSIGNER un profil de réglages par défaut (une
  référence, jamais une copie). Les niveaux (système, unité, compte) et la promotion par un administrateur restent
  ceux de `ScopedVisibility`, comme le thème ; une page qu'un compte a ajustée n'est jamais écrasée.
  ✅ **DÉCIDÉ le 2026-12-06 (Fabien), à propos de promouvoir une disposition en défaut système** : le NOM est
  **« interface »** ; son niveau est la **PAGE** (*« pour avoir un niveau de granularité fin »*) ; elle est une
  DONNÉE avec un auteur et une portée (option B), pas une réécriture de la déclaration du code (option A : un
  geste de développement, hors de la route des droits, `ROADMAP §29` point 3). Elle suit la route commune des
  droits : elle naît privée, **tout compte propose** sa promotion, un **administrateur** valide le niveau système
  (`access_requests.request_promotion` / `answer_promotion`, décision b). Le niveau **unité** : pour le moment,
  validé lui aussi par l'administrateur de WAMA ; un **responsable d'unité** qui aurait ce droit est souhaitable,
  *« encore faut-il qu'un responsable d'unité soit concerné et utilise wama »* — rôle à créer le jour venu,
  aucun n'existe dans `accounts/permissions.py`. Qui n'a rien modifié suit l'interface par défaut ; une page
  qu'un compte a modifiée n'est jamais écrasée. Reste ouvert : l'interface de toute une APP (qui regrouperait
  celles de ses pages) et la référence à un profil de réglages.
  ✅ **Construit le même jour (première marche)**. La table `common.PageInterface` (une page, une
  disposition sous la forme de `clean_layout`, un auteur facultatif, une portée — `ScopedVisibility`, comme
  `UserTheme`) ; la famille `page_interfaces` au registre (`registries_builtin`, `owner_model`,
  `owner_key='page'`, module de gestes `services/page_interfaces.py`) : partage, retrait et « rendre système »
  sont donc ceux de toute famille à auteur, et l'assistant les a par `manage_registry_entry`. Le geste propre
  à l'interface : **« Proposer par défaut »** sur la tuile de « Mes pages » (`common:interface_propose`,
  outil `propose_page_interface`) — la disposition que le compte a donnée à la page devient son interface
  privée, et sa promotion est demandée par la route commune (`access_requests.request_promotion`, les
  administrateurs prévenus, la page de la demande pour valider). La lecture : `volet.default_layout`,
  l'interface système la plus récemment validée de la page, relue par `clean_layout` contre la déclaration
  du jour, sinon la déclarée — appelée là où un compte n'a rien disposé (`volet.layout_of`,
  `surface_views._layout_of`) — « Par défaut » du bandeau y mène depuis la revérification du jour (ci-dessous) ;
  « Mes pages » compare chaque disposition à
  CE défaut (`layout_changes(base=)` : une brique « remise », une « désépinglée » se disent aussi).
  Lue dans un point de sauvegarde : avant la migration (`common 0054`), la page garde sa déclaration au lieu
  d'échouer. Garde : `PanelBricksTest.test_a_proposed_interface_becomes_the_default_once_an_administrator_validates_it`
  (contre-épreuves : défaut ramené à la déclaration, comparaison sans le défaut, ordre commun neutralisé →
  rouges).
  ✅ **Deuxième marche, le même jour** (vérifiée en service sous le compte de Fabien : proposition, notification
  des trois administrateurs, page de la demande). (1) Les interfaces ont leur page dans **Mon atelier ›
  Interfaces** (`common:interfaces_catalog`, page du registre — la première marche la faisait pointer sur
  « Mes pages », où un administrateur ne voyait pas ce qu'on lui demandait de valider) : tuiles des interfaces
  qu'on voit (`page_interfaces.cards`), ce que chacune change à la page déclarée (`volet.interface_changes`),
  gestes de toute famille à auteur (`_owned_row_gestures.html`, `common:registry_gestures`, la vue des gestes d'auteur lue au registre). (2) **« Proposer »
  dans le bandeau du cadenas** (`wama-page-controls.js`, `propose: {url, page}` servi par `layout_config` et
  par la config d'une surface) : la même route, qui répond en JSON. (3) **Les comptes concernés sont
  prévenus** à la validation : crochet facultatif d'une famille, `after_promotion(row, by)` de son module de
  gestes, appelé par `ownership.promote_element` — l'interface prévient ceux dont la disposition de la page
  passe devant le nouveau défaut et en diffère (`volet.arrangers_of`, `changes_to_default`, la lecture de
  « Mes pages »). (4) **Une disposition qui ne change rien laisse passer le défaut validé**
  (`volet.kept_or_default`, lu par `layout_of` et `_layout_of`) : un cadenas ouvert puis refermé garde une
  disposition (six des treize d'un compte, mesuré) qui aurait masqué l'interface sans que « Mes pages » la
  liste. Garde : `test_the_interfaces_page_shows_what_is_validated_and_warns_who_arranged_the_page`
  (contre-épreuves rouges : `kept_or_default`, le crochet, le filtre des comptes prévenus,
  `interface_changes`, la réponse JSON).
  **Revérification du même jour** (relecteur au contexte neuf) — six écarts confirmés, ramenés : (a) la
  promotion n'écrivait pas `updated_at` (un `.update()` ne pose pas `auto_now`), et « la plus récemment
  validée » se lisait sur la date de PROPOSITION — `ownership.promote_owned_row` pose les dates `auto_now`,
  `volet.system_layouts` trie sur elles ; (b) « Par défaut » du bandeau remettait la DÉCLARÉE même quand le
  défaut est une interface — la config porte `reset_to` (`volet.reset_to`) et le bandeau appelle alors la
  remise de « Mes pages » (`reset_layout`, en JSON), puis recharge ; (c) on pouvait proposer le défaut
  lui-même (le cadenas ouvert comptait) — `page_interfaces.propose` le refuse une fois la disposition figée ;
  (d) la page « Interfaces » était fermée aux comptes sans droit aux Registres — le registre est une page
  de compte (`account_page=True`, comme « Mes souvenirs ») ; (e) un crochet `after_promotion` en échec
  rendait une erreur pour une validation faite — journalisé ; (f) un enregistrement qui ne change rien au
  défaut n'est plus GARDÉ (`volet.kept_unless_default`, lu par les deux routes d'enregistrement) : sans
  quoi la copie d'une interface validée masquait la suivante. `kept_or_default` reste comparé à la
  seule déclaration : comparer aux interfaces plus anciennes aurait masqué celle de leur AUTEUR. Et deux
  recopies ramenées : le choix JSON / page (`accounts.middleware.wants_json`, rendu public) et les comptes
  qui ont posé un réglage (`user_settings.setting_holders`). « Proposer » et « Par défaut » attendent le
  dernier geste enregistré (`saved()` de la grille). ✅ *(relevé du 2026-12-26 : portés le 07/12
  (`d45e69374`, `OwnedGestures`).)* Prononciations, skills et jeux de données gardent
  leur vue de gestes écrite à la main : à porter sur `registry_gestures` (`ROADMAP §29` 4quater).
  ⏳ **Le niveau unité** — décidé (validé par l'administrateur de WAMA pour le moment) mais sans mécanisme :
  WAMA n'a ni promotion vers une unité (`ObjectGrant` ne connaît que `system`), ni rôle de responsable d'unité
  (une intention de `PROFILES_PERMISSIONS §8.3`). Une interface partagée à une unité y est VISIBLE, elle n'en
  devient pas le défaut. La forme est à trancher par Fabien avant tout code — pour toutes les familles à
  la fois. ✅ Tranché le 2026-12-07 (`WAMA_COLLABORATION §4.8`, D2 et D3) : la validation existe à
  chaque niveau de référence (projet, unité, système), sur l'échelle commune *mon choix → validé à un
  niveau → système → code*, sans rien imposer à qui a disposé sa page ; ordre et valideurs : Q1 à Q3.
  ✅ **Fusion et nom, le soir du même jour** (revérification demandée par Fabien : *« On a déjà une page
  "Mes pages" dans Mon espace. Tu viens d'ajouter une page "Interface". Je pense que les 2 doivent être
  fusionnées […] Interfaces est ambigu. Mais tu n'as pas regardé ce qui existait déjà »*). Mesuré : deux pages
  sur la même chose, sous deux lectures — « Mes pages » comparait au défaut du moment
  (`changes_to_default`), « Interfaces » à la déclaration (`interface_changes`) — et trois écritures de la
  même règle d'enregistrement (`panel_layout`, `surface_layout`, `_keep_bricks`). Le mot « interface »
  désignait déjà, dans WAMA, l'interface d'une APPLICATION (troisième objet, ci-dessous, et le texte des
  profils) : le garder pour une page aurait fait un double sens. **Décisions de Fabien** : tout renommer ;
  le nom **« agencement »**, après l'avis du concile ; **une seule page**, **Mon atelier › Agencements**
  (*« WAMA est ce qui est commun à tous. Mon espace ce qui est propre à l'utilisateur. Mon atelier, ce qui
  est personnalisable mais peut-être partagé au commun »*) ; un geste **« Adopter »**.
  **Avis du concile du 2026-12-06** (skill `/concile`, deux tours, dossiers au scratchpad de la session) :
  tour 1 en six chapeaux — le blanc (faits) en échec, le vert (idées) hors sujet ; rouge, jaune et noir
  retiennent « agencement », « plan de page » second ; tour 2 (idées, faits, design) — aucun mot neuf ne
  le dépasse (aménagement, dispositif, scène, décor, salle), faits et design proposent « organisation ».
  Six avis exploitables sur huit. ⚠ « Organisation » heurte l'ARBRE des organisations (université → labo →
  équipe) qui gouverne le partage — mon dossier ne le disait pas ; mesuré dans `wama/` : « agencement » 0
  fichier, « organisation » 31 (l'arbre). Le concile a éclairé, Fabien a tranché.
  **Ce qui est construit** : la table devient `common.PageLayout` (migrations `common 0057` RenameModel,
  `0058` nom inverse, `0059` données : la demande de promotion qui nomme le modèle en texte,
  `ObjectGrant.object_type`, et les codes de permission `*_pageinterface`) — rien n'est perdu, la table est
  RENOMMÉE (`ALTER TABLE … RENAME TO`). Une écriture (`volet.keep_layout`, appelée par les deux routes du
  cadenas, l'ajout de brique et « Adopter ») ; une base de comparaison pour toutes les tuiles, la page
  d'ORIGINE (`volet.origin_changes`). La famille `page_layouts` (`services/page_layouts.py`,
  `registries_builtin`) ; la page `common:page_layouts_catalog` (`page_layouts.html`, tuiles rangées par
  provenance `ownership.PROVENANCE_GROUPS` : ma page agencée, un agencement partagé avec moi, un validé —
  « Par défaut » ou « Remplacé ») ; une ligne ne naît que quand l'agencement quitte le compte (partager,
  proposer), tirée de ce que la page montre, et se dit « a changé depuis » sinon. Routes
  `page_layout_propose` / `page_layout_share` / `page_layout_adopt` ; outils `get_page_bricks` (ex-
  `get_page_interface`), `propose_page_layout` (ex-`propose_page_interface`), `share_page_layout`,
  `adopt_page_layout` ; notification `page_layout_validated`. Retirés : les pages `my_pages` et
  `interfaces_catalog`, la route `interface_propose`. Gardes : `PanelBricksTest` (les tests des
  agencements, renommés ; adoption, partage, « Remplacé », anciennes routes absentes) et
  `tests_account_pages` (le menu).
  **Revérification, après relance** (migrations jouées sur la base réelle : table renommée, sa ligne
  gardée, la demande 1182 et les quatre permissions suivent ; page servie au compte de test, 0 erreur
  de console). Un relecteur au contexte neuf et le navigateur ont relevé, ramenés le jour même : les
  facettes de l'app (« Mes pages ») et de la portée (« Interfaces ») perdues à la fusion, rendues aux
  tuiles ; « Adopter » offert sur le défaut d'une page que le compte n'a pas agencée, où il ne fait
  rien ; les faits d'une page agencée sans ligne écrits à la main à côté de `ownership.provenance_of`,
  qui les dit désormais ; l'outil `share_page_layout` sans demande d'accord (`manage_registry_entry`
  la demande) ; le mot `agencement` en identifiant de l'API (`layout`) ; les routes des gestes sans la
  garde d'accès de `registry_gestures` ; et deux textes de la base restés à l'ancien nom — le nom de la
  ligne validée, « Interface de … », et le libellé des permissions — que la migration `common 0060`
  réécrit — jouée à la relance du 2026-12-07 (mesuré en base : la ligne s'appelle « Agencement de
  Transcriber · Corriger la transcription », les quatre permissions « Agencement d'une page », aucun
  texte resté à « Interface »).
  ✅ **Précisé par Fabien le 2026-12-08 — plusieurs agencements, l'app PUBLIÉE, Direct.**
  - **Plusieurs agencements nommés d'une même page** : *« si un professeur souhaite créer plusieurs
    agencements différents d'une même application, il faut que ça suive la même route »* — copie
    nommée par la modale de renommage commune, lien `copied_from`, puis partage et validation par
    niveau (`WAMA_COLLABORATION §4.8`, décisions du 2026-12-08). « Adopter » s'y remplace par le
    CHOIX commun, comme celui d'un thème. `PageLayout.name` existe ; aujourd'hui une ligne ne naît
    que tirée de LA page du compte.
    → ✅ **2026-12-08, le choix** : « Choisir » (ex-« Adopter », même route `page_layout_adopt` et
    même outil `adopt_page_layout`) pose le pk de la ligne (`volet.choose_layout`, réglage
    `layout_choice.<page>`, à part des dispositions gardées) ; la page le RELIT à chaque affichage
    (`volet.chosen_layout`, appelé par `layout_of` et `surface_views._layout_of` à défaut d'une page
    disposée) : modifiée, la source change pour lui ; retirée ou plus partagée, la page reprend son
    défaut. Disposer sa page ou « Rétablir » quitte le choix. Garde : `tests_volet.PanelBricksTest`
    (`test_the_layouts_page_shows_what_is_validated_and_warns_who_arranged_the_page`, contre-épreuve
    faite). ⏳ Les agencements NOMMÉS d'une même page (une ligne qui ne naît pas de LA page du compte).
    → Chantier des PRESETS, `WAMA_COLLABORATION §4.8` (2026-12-09).
  - **L'app publiée** : *« une application finalisée (un peu comme une application standalone, on
    ne verrait pas l'environnement de wama, seulement l'application et éventuellement un rappel en
    pied de page que l'application a été développée dans WAMA) via une url particulière (l'url peut
    porter la racine de wama, seule la présentation ne doit contenir que ce que permet
    l'application) […] c'était l'idée qui m'a mené à lancer les pages Direct »*. Donc : l'onglet
    **Direct** (`CARD_DESIGN §11.8`, ses briques déclarées `volet.DIRECT_BRICKS`) est la forme dans
    WAMA de l'app finalisée ; **publiée**, elle s'affiche SEULE à sa propre adresse — sans menu ni
    volets de WAMA, seulement les briques que déclare son interface d'application (l'objet (b)
    ci-dessus, du 2026-12-05), au plus un pied de page « développée dans WAMA ».
  - **L'accès suit les niveaux de partage** (Fabien, 2026-12-08 : « Oui pour les niveaux de
    partage ») : publique, elle s'ouvre sans compte ; partagée à une unité, un projet ou des
    personnes, elle demande la connexion. Aucune règle d'accès propre. *(Depuis : « aucune app accessible sans compte », Fabien, 2026-12-27.
    Même publique, elle demande donc la connexion.)*
  - **Les cas qui la fondent** : **Teacher** publié — un avatar de discussion, des thèmes, des
    langues, des programmes d'études, et d'autres briques au besoin (un instrument pour la
    musique) ; le **Prompteur** de texte — une entrée document et le texte qui défile à
    l'horizontale, comme la partition sur une ligne (`score_view`, `options.line`)
    (`WAMA_VISION_COMPLET §6.6`).
  - **Figée pour ses utilisateurs** (Fabien, 2026-12-30) : *« uniquement dans des cas précis, comme une app finalisée et publiée
    (page web dédiée à une app figée) et uniquement pour les utilisateurs. Le développeur peut déverrouiller et remodifier
    l'agencement »*, et le thème qui suit cet agencement est figé avec lui. Ailleurs, ni un thème ni un agencement ne se
    verrouille. ✅ 2026-12-30, avec la publication (ci-dessous).
  - **Complément** : dans l'app générale, une card peut porter les fichiers et l'adresse de l'app
    simplifiée qu'elle sert.
  - ✅ **Construite le 2026-12-30** (`common/services/published_apps.py`, modèle `PublishedApp`, page « Applications publiées » de Mon atelier) :
    - à l'adresse `/app/<nom>/`, la page de l'app ELLE-MÊME, sans la barre du haut ni l'explorateur ; au pied, « développée dans WAMA » ;
    - elle porte, relevés à la publication, les agencements que son auteur donne à ses pages, ses cards et son thème : figés pour ses
      utilisateurs, dont les réglages dans WAMA ne la touchent pas ;
    - « Modifier » (`?edit=1`), pour son auteur et un administrateur : le cadre de WAMA revient, le cadenas range la PUBLICATION, le thème se
      choisit sur place ; « Reprendre les miens » lui redonne ceux d'aujourd'hui ;
    - publie qui peut partager l'app ; elle naît privée et se partage par la modale commune. Qui n'a l'app que publiée est mené à cette
      adresse ; l'auteur ne peut plus partager l'app, l'adresse se ferme ;
    - l'assistant a les mêmes gestes (`manage_published_app`, `manage_registry_entry`).
  Le **troisième objet**, ce qu'un lecteur montre par-dessus l'image (paragraphe suivant), Fabien propose de le
  traiter dans la session « Anonymizer : édition vidéo et audio » (accord de la session des briques UI, même jour).
  Sa recette, écrite avant cette décision, le range dans le profil nommé : elle est à revoir à la lumière des deux
  objets.
  ✅ **Précisé le 2026-12-05 au soir (Fabien) : TROIS objets.** *« Les calques d'overlay, c'est un 3ème profil. Il y
  a les réglages, les calques d'overlay et les interfaces d'applications. »* Donc (a) les **réglages** (`ROADMAP
  §22.5`), (b) les **calques d'overlay** — ce qu'une brique d'image ou de vidéo dessine par-dessus le média —,
  (c) les **interfaces d'applications**. Le « Pas de troisième sorte de préréglage » du paragraphe suivant est
  écarté par cette phrase ; la session « Anonymizer : édition vidéo et audio » reprend la recette des calques.
  ⚠ Ne pas confondre avec les **calques d'une composition** (`ROUTE §10.7`, décisions du 2026-12-01) : là, un
  calque est une CARD d'un lot composé (média ou effet), pas un affichage.
  ✅ **Les deux mots, décidés le même soir (Fabien : « Ok pour calque et surcouche »)** — le critère : *cela
  change-t-il le fichier exporté ?* Oui → un **calque** (une card d'une composition : média, partie d'image,
  effet ; il entre dans le résultat). Non → une **surcouche** (ce qu'un lecteur dessine par-dessus le média pour
  le regarder : zones, libellés, confiance, pistes, mesures ; jamais dans le résultat). Des boîtes INCRUSTÉES
  dans la vidéo exportée sont un effet, donc un calque. Le troisième objet se dit donc **profil de
  surcouches** ; « calques d'overlay », ci-dessus, est le mot de la décision, gardé tel quel.
- 💡 **CE QU'UN LECTEUR MONTRE par-dessus l'image — idée de Fabien, 2026-12-05 (couches construites le 2026-12-19, ci-dessous).** *« Il serait bien
  de pouvoir configurer un overlay sur les players image/vidéo […] ça crée un 3ème type de presets […] ça doit être un
  preset lié aux briques UI qui affiche de l'image. »*
  **Ce qui existe** (lu au code), trois dessins séparés des mêmes détections :
  · l'aperçu (`wama-preview-overlay.js`) : trois bascules — boîtes, libellés, confiance — écrites dans le JS
    (`DISPLAY`), gardées par NAVIGATEUR, les mêmes pour toutes les surcouches ;
  · la page d'édition (`brick-image-boxes.js`) : son propre dessin, qui ne lit aucune de ces bascules ;
  · le cam_analyzer (`drawDetections`) : le plus riche (couleur par classe, piste, distance, vitesse, classes et
    confiance minimale montrées, voie projetée), ses boutons gardés par navigateur, un par un. Deux bonnes idées à
    reprendre : des bascules DÉCLARÉES au serveur (`common/utils/feature_flags.py`, `features.py`) et rangées par effet
    (« affichage — immédiat » à part de « à recalculer »).
  **Recette proposée** : UN dessin commun, fait de COUCHES (zones, contours, libellés, confiance, piste, mesures, zone
  choisie…) que la brique d'image DÉCLARE au registre, comme elle déclare ses raccourcis ; une couche n'est proposée que
  si le document en porte la donnée, et une app peut ajouter la sienne (la voie projetée). Le choix se résout comme les
  touches, dont c'est déjà le mécanisme (`utils/user_keys.py`, `surfaces.merge_overrides`) : défaut de la brique, puis
  ce que déclare la page, puis le réglage du COMPTE. **Pas de troisième sorte de préréglage** : le profil nommé du
  paragraphe précédent y gagne une partie facultative de plus (réglages, disposition, couches montrées). L'affichage ne
  change JAMAIS le résultat : ce qui choisit les objets à traiter reste un réglage de la card.
  **Ordre** : réunir l'aperçu et la page d'édition sur un dessin ; les couches déclarées et gardées par compte ; puis le
  cam_analyzer, élément par élément (étape ③ ci-dessous). ✅ *(relevé du 2026-12-26 : décidé et construit
  le 19/12 (`4a191c099`).)* Décision de Fabien.
  ✅ **Une première couche commune, le 2026-12-06 : la ZONE de l'image** (`ROADMAP §17bis`). Un seul dessin,
  `WamaPreviewOverlay.drawZone`, appelé par l'aperçu ET par la page d'édition (`brick-image-boxes.js`) ;
  la donnée vient d'une DÉCLARATION (`Param.image_axis`), servie avec la surcouche (`item_zone`) ou lue des
  réglages de la page. Elle n'a pas encore de bascule : elle entrera dans le profil de surcouches.
  ✅ **Les COUCHES construites le 2026-12-19** (Fabien, session cam_analyzer : *« universel, uniforme,
  schéma-driven et commun à tout WAMA, y compris le monde Data et le Lab, dont le face analyzer […] il ne sert
  pas seulement la vidéo, aussi la vue de dessus, et à terme le monitoring en réalité augmentée et d'autres
  briques synchronisées comme des courbes »*). Mécanisme `overlay_layers` (carte des mécanismes) :
  · une couche se DÉCLARE une fois (`common/utils/overlay_layers.py`, `OverlayLayer` : clé, libellé, icône,
    famille Détection / Mesures / Vue, champs qui la portent `needs`, défaut) — les communes (boîtes,
    contours, libellés, confiance, n° de piste, zone) ; une app ajoute les siennes depuis son module de
    briques (`register_layers`, le cam_analyzer : n° global, garé, voie de la navette, distance, vitesse
    relative, TTC). Une clé veut dire la même chose partout : une seconde déclaration différente est refusée ;
  · une brique qui dessine DÉCLARE celles qu'elle sait dessiner (`UIBrick.layers`) — l'aperçu, la
    visionneuse, la page d'édition (la zone seule : ses boîtes, elle les ÉDITE), le lecteur des caméras ;
    une garde exige que chacune soit LUE par un script de la brique (`RegistryTest`) ;
  · le choix est celui du COMPTE, `{couche: bool}` (ce qui diffère du défaut), servi avec les contrôles de
    page (clé `overlay`), posé par la barre commune (`WamaOverlayLayers.bar` : un bouton par couche que le
    document PORTE, puis « tout » / « rien »), par la route `common:overlay_layers` et par l'assistant
    (`set_overlay_layers`) ; tout dessin abonné se redessine. Les trois bascules par navigateur de l'aperçu
    sont remplacées ; un choix qui y restait est repris une fois au compte, puis oublié.
  Écart à la recette, dit : le choix est UN réglage par compte, pas un par brique — une couche éteinte
  l'est sur toutes les surcouches de toutes les pages. Le N° de piste est éteint par défaut (l'aperçu ne
  le montrait pas) : le lecteur des caméras, qui montrait le #N par caméra, ne le montre plus sans geste,
  le n° global G·N reste. ⏳ Le préréglage d'une page et le profil nommé (`WAMA_COLLABORATION §4.8`) ;
  le face_analyzer, à son portage ; les contours gardés par le cam_analyzer (`object_contours`), pas
  encore servis à sa page ; les courbes et la vue de monitoring.
  ✅ **Les FAMILLES d'objets et le panneau « Affichage » — 2026-12-26** (Fabien, session cam_analyzer :
  *« les familles d'objets ont du sens pour tout ce qui touche à la computer vision (anonymizer, Detector,
  etc). L'accordéon existe déjà dans wama, mais à l'intérieur d'une brique »*) :
  · les familles se déclarent UNE fois, avec le vocabulaire des classes (`model_coverage.OBJECT_FAMILIES` :
    véhicules, deux-roues, personnes, animaux, visages, plaques ; `object_family(nom)` lit toutes les graphies
    par `canonical_class`). Le tracking 360° en tire les siennes (`multicam_tracker.CLASS_FAMILY`, la même table
    qu'avant, clé pour clé — gardé par `tests_class_family_gate`) ;
  · une famille peut montrer une couche AUTREMENT que tous les objets : un écart au compte, à part
    (`overlay_families`, `{famille: {couche: bool}}`, seulement ce qui diffère du choix de la couche ; `null`
    le rend), posé par la même route (`family`) et par l'assistant (`set_overlay_layers(family=…)`), servi avec
    la table qui range une étiquette dans sa famille (`class_family`). Tout dessin le suit (`WamaOverlayLayers.on(
    couche, famille)` ; l'aperçu commun par détection, `WamaPreviewOverlay`) ;
  · le panneau commun `WamaOverlayLayers.panel` (geste de `WamaFeatureFlags.panel`) : une section repliable par
    groupe (Détection, Mesures, Vue), une ligne par couche, une colonne « Tous » puis une par famille que le
    document PORTE ; les cases maîtresses (ligne, colonne, section) sont DÉRIVÉES, jamais gardées ; « Tous »
    remet le choix de la couche et efface les écarts des familles ; une section « Filtre » montre la confiance
    minimale que la PAGE fournit (gardée par elle) ;
  · les envois au compte partent UN PAR UN : deux envois du même instant s'écrasaient au serveur (lecture,
    fusion, écriture — vécu le 2026-12-24).
  Le lecteur des caméras le monte au bouton « Affichage », à la place de sa barre et de son curseur ; son
  curseur part du seuil de confiance du profil tant que le navigateur n'en a pas gardé un. Gardes :
  `tests_cap_from_js.PreviewOverlayTest` (V8), `tests_volet` (compte, route, outil), geste navigateur
  `cam_analyzer.display_panel` (joué vert le 2026-12-26, sur une session témoin qu'il crée et retire : voiture,
  personne, marquage).
  ✅ **Les marquages au sol, et le panneau dans l'aperçu des cards — le soir même** :
  · `road_marking` (« Marquages au sol ») est une famille comme les autres (`model_coverage.OBJECT_FAMILIES`) ;
    au lecteur des caméras, tout polygone SAM3 la suit, et la couche « Contours » règle les tracés (marquages,
    route) ;
  · la barre de surcouches gagne un bouton qui ouvre le même panneau (`WamaOverlayLayers.bar`,
    `data-overlay-panel`), seulement si le document porte une famille : l'aperçu des cards et l'anonymizer
    l'ont donc sans une ligne à eux. Le panneau est UNIQUE par page et vit dans la modale, pas dans l'aperçu —
    reconstruit à chaque résultat partiel d'un traitement en cours, celui-ci refermait le panneau ;
  · les colonnes sont étroites (icône, nom, case) et une section trop large défile : la quatrième colonne
    sortait du volet. Geste navigateur de l'aperçu : `common.preview_during`.
  ↳ *(relevé du 2026-12-26 : la bascule « Zone » existe depuis le 19/12 (`4a191c099`,
  `overlay_layers.py`) ; reste le profil de surcouches nommé.)*

**À venir, dans cet ordre (le plus sûr d'abord)** : ~~② les sections du volet des PAGES D'APPS~~
(✅ ci-dessus) ; ③ le cam_analyzer, élément par élément, chacun en brique UNIVERSELLE (§5 : il
déclare, il n'hérite pas) ; ~~④ le centre des pages d'apps (card d'entrée, file) sur la même
grille~~ (✅ ci-dessus) ; ~~ouvrir un panneau dans une autre fenêtre~~ (✅ ci-dessus) ; les
raccourcis clavier attachés aux briques (étapes 0, 1, 2 et 3 ✅ ci-dessus — toutes les briques
inscrites au module, une par une, parité rejouée, le 2026-10-29).

**Demande de Fabien du 2026-12-13 (nuit) — des briques qui se RÉDUISENT EN ONGLET, se SUPERPOSENT, sans
espace vide ; les volets en briques** (suite de `CARD_DESIGN §11.8`, la card composée). *« Comme dans
Ableton Live, une brique UI trop réduite devient une sorte d'onglet qui porte juste son titre. […] On peut
avoir la même chose dans la largeur et dans la hauteur. Dans la largeur, le nom de la brique s'affiche à la
verticale, dans la hauteur, à l'horizontale. Dans OBS Studio […] je trouve aussi l'interface très intuitive.
Les volets aussi pourraient prendre ce fonctionnement. Pour le moment, les volets sont figés, juste
repliables. D'ailleurs le petit bouton pour les replier n'est pas pratique du tout, car s'il chevauche une
file qui défile, on ne peut plus défiler à la souris, on replie le volet. […] Réduire une brique UI étend
celle directement à côté […]. Ajouter une brique UI sur la frontière entre 2 briques UI l'ajoute entre les
2 existantes. Est-il utile de conserver la possibilité de garder des espaces vides ? Dans OBS, c'est comme
un légo […]. On pourrait alors placer le volet droit en dessous de la zone centrale, dans la largeur, comme
dans Ableton Live. Si les sections (réglage d'un sous-process) sont des briques UI à part entière, on peut
les réduire jusqu'à la bande fine avec le titre : un accordéon, sans accordéon, universel. Faut-il garder
le cadenas ? […] Il faut le garder pour permettre une application finalisée sans redimensionnement. Les
onglets de sous-process eux-mêmes devraient être une brique UI indépendante […]. Comme dans les logiciels
Adobe (Premiere) : si on place une brique UI sur une autre, elles se superposent avec des onglets. […] Je
propose de commencer par généraliser et compléter le fonctionnement des briques UI, en commençant par les
volets. […] Je me pose la question sur empiler, superposer, imbriquer, composer. […] Comment distingue-t-on
le geste d'empiler (superposer) 2 briques, de composer une brique en lui ajoutant d'autres briques, et de
placer une brique à côté d'une autre sans signifier la composer ? »* — et, pour la file au volet : une
densité de plus, des cards fines sur une seule ligne, valable partout ; les sections d'une card en briques
(entrée, réglages, sortie, état, actions), réordonnables, de largeur ajustable, repliées faute de place.
**Mesuré le même soir — ce qui existe :**
- deux ZONES, la grille du centre et la colonne du volet, une brique passe de l'une à l'autre
  (`wama-brick-layout.js:161-193`) ; ÉPINGLER un panneau à un bord de la zone centrale, et au glisser
  au-dessus d'un panneau épinglé « son centre EMPILE, ses côtés posent À CÔTÉ » (`:998-1031`) — les zones
  de dépôt d'un logiciel de montage, pour les seuls panneaux épinglés ;
- EMPILER aujourd'hui = plusieurs briques dans UN panneau, l'une SOUS l'autre, qui partagent sa hauteur
  (`:331-344`, 2026-10-26) — pas des onglets ; retirer une brique (`:339-343`) ; un panneau dans une autre
  fenêtre ; la disposition gardée par compte et par page, l'agencement (`PageLayout`) ; le CADENAS
  « Modifier la disposition » / « Figer » (`wama-page-controls.js:85-86`) ;
- la grille est gridstack, `float: false` (`:168,175`) : aucun trou en HAUTEUR (les briques remontent),
  mais des trous en LARGEUR restent possibles (une brique de 6 colonnes sur 12) ;
- les VOLETS eux-mêmes ne sont pas des briques : deux éléments fixes (`#filemanager-sidebar`,
  `#wama-right-panel`), seules leurs SECTIONS sont des briques ; ils se replient par leur frontière ;
  ✅ *(relevé du 2026-12-26 : livré le 24/12 (`d7d0b900f`, `volet.left_slots`) ; restaient la médiathèque,
  livrée le 2026-12-28, et les projets.)* **précisé par Fabien le 2026-12-17 pour le volet GAUCHE** (la généralisation était
  décidée, le
  gestionnaire de fichiers jamais nommé) : chaque SECTION du gestionnaire de fichiers devient une brique
  à part entière (mes fichiers, médiathèque, dossiers montés, et la section « Projets », abandonnée le 2026-12-29 —
  `WAMA_COLLABORATION §4.9`), et le volet gauche une brique COMPOSÉE de ces briques (`UIBrick.contains`,
  « composer », ci-dessous) — rangeable, réductible, placée comme les autres ;
- le défaut du repli, expliqué : la frontière cliquable était une bande de 10 px sur toute la hauteur, posée
  côté ZONE CENTRALE — pour le volet droit, exactement où passe la barre de défilement du centre : on
  saisissait la barre, on repliait le volet. ✅ **Corrigé le 2026-12-23** : à droite, la bande est DANS le
  volet (`--edge-in`, `wama-panel-toggle.css`), à la souris ; au doigt, où il n'y a pas de barre à saisir,
  elle garde sa place ;
- une brique a déjà sa barre de titre (la poignée du glisser, `:205-210`) : l'onglet d'identification
  existe ;
- la densité Compact est déjà « une ligne par élément » (`toolbar/_densite.html:25-26`, ~62 px avec ses
  pastilles) : la densité demandée est plus fine encore (l'essentiel seul).
**Proposition (2026-12-13, nuit)** — le VOCABULAIRE, chaque mot un geste et un seul :
- **placer à côté** : lâcher sur un BORD d'une brique, ou sur la FRONTIÈRE entre deux — la place se
  partage, rien n'est composé ;
- **superposer** : lâcher au CENTRE d'une brique — un groupe à ONGLETS, une seule visible (le geste
  d'Adobe et d'OBS). Il remplace l'actuel « empiler », qui n'est plus qu'un « placer à côté » en hauteur ;
- **réduire** : une brique trop petite devient sa BANDE DE TITRE (verticale dans la largeur, horizontale
  dans la hauteur) ; la place va à la voisine ; on l'élargit, elle se rouvre ;
- **composer** : fabriquer une NOUVELLE brique, nommée et réutilisable (`UIBrick.contains`), à partir de
  briques choisies — pas un glisser dans la page : « choisir des briques → Composer » (clic droit, comme
  « former un lot », §4 de `CARD_DESIGN`), parce qu'une composition crée un objet du catalogue, là où un
  glisser n'arrange qu'une page ; « imbriquer » = composer une composée dans une autre, même mot ;
- **figer** : le cadenas, gardé (application finalisée) ;
- ⚠ « pile » reste le réglage de la FILE (les cards autour de la choisie) — un autre objet, à ne plus
  confondre avec les briques.
**La question de modèle à trancher d'abord** : « pas d'espace vide, réduire l'une étend la voisine, poser
sur une frontière insère » est la logique d'un ARBRE DE PARTAGES (lignes et colonnes qui remplissent
toujours la place — OBS, Premiere, Ableton), pas d'une grille libre comme gridstack. Deux voies : étendre
notre moteur (remplir en largeur, réduire en bande, onglets) ; ou poser la disposition sur un arbre de
partages, écrit chez nous ou tiré d'une librairie vendorisée par la route — à mesurer, avec ce que la
page perd : aujourd'hui le centre DÉFILE d'un bloc, dans un arbre chaque brique défile en elle-même.
**Ordre proposé** : (0) le repli du volet droit hors de la barre de défilement (bande posée côté volet) ;
(1) trancher le modèle ; (2) les VOLETS deviennent des régions de la même disposition — déplaçables
(dessous, comme Ableton), réduits en bande au lieu du repli ; (3) réduire en bande et superposer en
onglets, pour toute brique, et l'insertion sur une frontière ; (4) les onglets de l'aperçu et des pages
d'édition = des briques superposées, la barre des étapes une brique à part ; (5) les sections de la card
en briques et la densité fine ; (6) « Composer ». **Décision de Fabien attendue.**
**Suite de Fabien, 2026-12-14** : *« imbriquer et composer est la même chose, sauf que composer est
connoté composition musicale […]. Pour la card, il y a la partie avec les sections, la brique UI de
pipeline dont j'aimerais qu'on révise l'esthétique : quelque chose de stylisé comme dans le studio,
avec des lignes de liaison et une sorte de vague qui schématise là où on en est des sous-process, la
zone de preview, la zone temporelle, elles-mêmes des briques imbriquées. Pour 4, […] c'est
l'empilement des briques de sous-process qui porte leur onglet, pas de brique à construire. Le seul
intérêt serait de superposer les onglets dans la hauteur […] : un menu vertical des sous-process sur
la gauche dans une application finalisée. Faut-il quand même le faire ? […] Une brique réduite
n'affiche que son onglet : on peut alors organiser les briques comme on veut sur la card elle-même,
toutes superposées, en sortir une pour la placer dessous […]. L'agencement des briques sur la card
serait dynamique, chaque brique s'adaptant au statut de la card. La notion de densité pourrait
rejoindre la notion de PRESET D'AGENCEMENT. La file porterait des presets d'agencement et on pourrait
enregistrer un preset de card personnalisé. […] Les presets d'agencement, généralisés, pourraient
accompagner toute brique UI composée ? La file étant elle-même une brique UI composée. »*
**Relu le même jour** :
↳ *(relevé du 2026-12-26 : tranché, gridstack est gardé et la brique composée est livrée (`c22c1d6c3`).)*
↳ *(relevé du 2026-12-26 : ordre validé le 19/12 ; restent la card composée, le Lab et « Composer » une
page de zéro.)*
- « composer » nomme aussi une APP de WAMA (`wama/composer/`, la musique) : l'assistant et l'aide
  liraient « composer une brique » à côté de « le Composer » ;
- un préréglage porté par une composée pour ce qu'elle contient existe déjà, pour les TOUCHES
  (`part_keys`, `surfaces.py`, 2026-12-08, ci-dessus) ; l'agencement d'une page est une ligne de
  `PageLayout` (`common/models.py`) dont la clé `page` désigne déjà « le volet d'une page
  ou une SURFACE » — une clé de brique composée y entrerait sans table neuve, avec la même voie
  privé → proposé → validé par un administrateur ;
- la bande des process de la card est une liste de LIGNES (`_card_processes.html`, rendue à partir de
  deux process) ; le Studio dessine déjà des liaisons courbes (`wama-studio.js:126-130`, `pathD`) et un
  point qui CIRCULE sur un câble tant que le nœud cible tourne (`:1337-1349`, 2026-07-17) — dans le
  JS du Studio, donc à ramener au commun avant qu'une card l'emprunte ;
- la densité d'aujourd'hui est du CSS sur UN DOM (`toolbar/_densite.html`), commune à toutes les
  cards d'une file.
**Proposition (2026-12-14)** :
- le geste « composer » s'appelle **imbriquer** (une brique EN CONTIENT d'autres) — il se distingue
  mieux de « placer à côté » qu'« assembler », et ne croise aucun nom d'app ; le code garde
  `contains` ;
- **pas de brique d'onglets à part** : l'orientation des onglets est une propriété du GROUPE
  superposé — dans une colonne haute et étroite, ses onglets se rangent à la verticale, comme une
  brique réduite y montre son titre à la verticale. Le menu vertical des sous-process d'une
  application finalisée = le groupe des process superposé, posé à gauche, figé ;
- **la brique pipeline** redessinée : les process en nœuds reliés comme au Studio, la progression
  qui coule le long des liaisons — le dessin du Studio ramené au commun, le Studio et la card le
  lisant ; un clic sur un nœud choisit la face de ce process, le MÊME geste que son onglet (un
  événement, deux briques qui l'offrent) ;
- **densité = préréglage d'agencement de la card** : Détaillé, Affiné, Compact deviennent trois
  préréglages SYSTÈME de l'agencement de la brique « card », le sélecteur de la barre de la file
  choisit parmi eux et ceux du compte ; un préréglage peut dire une variante PAR ÉTAT (brouillon :
  l'Entrée sur toute la largeur ; en cours : l'état en avant) ;
- **⚠ la contrainte** : un agencement de card s'applique à TOUTES les cards d'une file, rendu en CSS
  (zones de grille, requêtes de conteneur) — jamais une disposition calculée card par card en JS,
  qu'une file de cinquante cards ne supporterait pas ; réorganiser se fait sur UNE card, et la file
  entière suit ;
- **généralisé** : tout agencement est le préréglage d'une brique composée — une page en est une, la
  file aussi, la card aussi — rangé dans `PageLayout` sous la clé de la brique.
**Décision de Fabien attendue**, puis le concile.
**Réponse de Fabien, 2026-12-14** : d'accord pour le reste, la contrainte comprise ; mais *« pour les
onglets à la verticale, tu fais un gros raccourci qui englobe plein de cas de figure différents. Je
parle d'une app finalisée, qui aurait ses pages complètes sur toute la longueur/largeur et un menu à
gauche avec les titres des onglets superposés à la verticale, mais le titre écrit à l'horizontale. Ça
n'a rien à voir avec une brique repliée qui affiche son titre comme une bande écrit à la verticale.
[…] Il faut aussi faire attention au fait que des briques UI peuvent avoir un défilement qui les
garde sur une hauteur raisonnable pour un contenu profond. »* Et pour la brique pipeline : *« ça
donne une continuité entre les mondes, ça se rapproche de n8n qui ouvre la face du nœud quand on
clique dessus, et ça pourrait simplifier la card d'entrée dans le Studio : on place la card d'entrée
complète, on clique dessus, la face s'ouvre […]. Est-ce une modale qui contient la face, ou la face
dans une brique détachée ? On veut accéder depuis une étape à deux choses : les réglages et
l'édition. L'entrée en cliquant sur l'entrée du nœud, les réglages sur son centre, l'édition et la
preview de sortie sur sa sortie ? Des zones de clic, ou la face d'un sous-process donne-t-elle accès
aux réglages directement ? »*
**Relu le même jour** : au Studio, un clic sur un nœud le SÉLECTIONNE et ses réglages s'affichent au
volet droit (`wama-studio.js:529-535`, inspecteur `WamaDetails`) ; un clic sur un PORT sert déjà à
LIER (`:408`, `onDot`) ; dans une app, choisir une card met ses réglages au volet, et l'aperçu
l'ouvre par faces — Entrée, une par process, Sortie (`preview_utils._process_faces:997-1039`) ; le
⚙ d'un process ouvre ses SEULS réglages (`ProcessSpec.watched`, `_card_processes.html:24-28`).
**Seconde passe (2026-12-14)** :
- **trois choses distinctes, pas une** : (1) la brique RÉDUITE — un geste d'agencement, temporaire,
  pour gagner de la place : sa bande de titre, verticale dans une colonne ; (2) le GROUPE SUPERPOSÉ —
  ses onglets, titres à l'horizontale, une seule brique visible ; (3) le MENU d'une application
  finalisée — une NAVIGATION entre des pages ou des faces pleines. (3) est le (2) dont la barre
  d'onglets est posée À GAUCHE, titres toujours horizontaux : une OPTION du groupe (barre d'onglets en
  haut, à gauche…), fixée par l'agencement et figée par le cadenas — jamais la bande de (1), et pas une
  brique de plus ;
- **la hauteur d'une brique** : elle déclare sa nature — à hauteur de son contenu (un formulaire),
  qui REMPLIT sa place (une scène, une ligne de temps, une visionneuse), ou qui DÉFILE au-delà d'une
  hauteur raisonnable (une file, un journal). Deux seuils à ne pas confondre : sous sa taille
  MINIMALE elle se réduit en bande ; au-delà de sa taille UTILE, son contenu DÉFILE en elle. Et un
  défilement dans un défilement ne doit pas capturer la molette (le défaut de la frontière du volet
  était déjà de cette famille) ;
- **cliquer un nœud = cliquer une card** : un clic CHOISIT (réglages au volet — ce que fait déjà le
  Studio), ouvrir (double-clic ou ⤢) ouvre sa FACE ; pas de zones de clic sur le nœud : des cibles
  invisibles, petites au doigt, et le port sert déjà à lier ;
- **la face d'un process = Entrée | Réglages | Sortie**, comme le panneau d'un nœud de n8n (entrée à
  gauche, paramètres au centre, sortie à droite) : une brique IMBRIQUÉE dont c'est le préréglage par
  défaut ; ses Réglages sont la MÊME brique que le volet, bornée aux réglages du process (`watched`) ;
  sa Sortie porte l'aperçu et l'édition (`BrickSlot.face`). Volet visible ou non, rien n'est déclaré
  deux fois ; l'agencement choisit ;
- **modale ou détachée** : ni l'une ni l'autre comme objet à part — la face est une brique, et son
  CONTENANT dit où elle s'ouvre : dans une région de la page (au Studio, sous la scène, qui reste
  visible), AGRANDIE (un geste commun à toute brique, qui remplace la modale — la visionneuse
  comprise) ou dans une autre fenêtre (déjà là, ci-dessus) ;
- **la card d'entrée au Studio** : un nœud source qui EST la card en brouillon ; l'ouvrir montre sa
  face Entrée, la même qu'en app.
**Décision de Fabien attendue**, puis le concile.
**Fabien, 2026-12-14, en lançant le concile** : *« L'édition se trouverait dans l'onglet de sortie d'un
nœud s'il existe, sinon la preview de sortie. Il faudra rationaliser : plus on avance, plus la preview
est éditable depuis la card ou la preview modale, une édition simplifiée par rapport à la page
d'édition. Il y a un peu d'overlap. Peut-être que la page d'édition devrait être l'édition AVANCÉE ?
Et la preview d'un sous-process porte l'icône d'accès à la page d'édition dès qu'une page d'édition
existe pour ce sous-process. […] Tout ça s'aligne et s'universalise de plus en plus. »* Mesuré : ce
lien face → page d'édition n'existe que pour la PARTITION (`preview_utils.py:799-857`, `edit_url` ;
`media-preview.js:2777-2780`).
**Avis du concile du 2026-12-14, 4ᵉ tour** (six chapeaux, 218 s ; Albert deepseek-v4-flash /
gemma-4-31b-it / gpt-oss-120b, ILaaS qwen-3.8-27b / gemma-4-31b ; arbitre local qwen3.8, qui n'a pas
siégé ; cinq chapeaux sur cinq, mais l'avis des FAITS est coupé au milieu de Q5 et la conclusion de
l'arbitre s'arrête au début de Q4 — Q5 et Q6 sont donc lus dans les cinq avis, pas dans sa synthèse) :
- **Modèle (unanime)** : l'ARBRE DE PARTAGES — seul à tenir « aucun trou, réduire l'une étend la
  voisine » ; la grille étendue serait un « presque Ableton » plus frustrant que l'absence
  (intuition). Divergence sur la matière : librairie vendorisée (bénéfices ; Golden Layout cité par
  la critique) contre un arbre RENDU EN CSS — grilles imbriquées, proportions relatives — dont seuls
  les gestes sont en JS (faits ; retenu par l'arbitre). Risques : MIGRER les agencements existants
  (`PageLayout` et ceux des comptes) sans jeter le travail des utilisateurs ; une brique « à hauteur
  de contenu » dans une cellule fixe. Il manque le coût chiffré des deux voies.
- **Gestes (unanime)** : le vocabulaire tient, « imbriquer » est le bon mot, au clic droit parce
  qu'il crée un objet. Exigence retenue : TROIS retours visuels distincts avant le lâcher (un trait =
  insérer, un liseré = à côté, des onglets en halo = superposer). Non tranché : la priorité des zones
  quand elles se chevauchent.
- **Hauteur et onglets (unanime)** : justes et nécessaires ; la molette qui ne se laisse pas capturer
  est « non négociable » ; les trois formes d'onglets = trois rendus d'UN groupe ; il manque des
  maquettes. Risques : titres verticaux illisibles dans une bande trop étroite, trop de bandes à la
  fois.
- **Densité = préréglage (unanime)** : oui, préréglages système comme seuls défauts ; l'arbitre
  écarte la proposition des idées (une densité propre à une card) : elle romprait « toute la file en
  CSS ». Il manque la règle de priorité entre un préréglage du compte et un nouveau défaut validé.
- **Édition simple / avancée (unanime, dans les cinq avis)** : la page d'édition = la face AGRANDIE,
  plus de briques, UNE déclaration et deux profondeurs ; l'icône « avancé » de la face agrandit. Les
  faits : marquer les briques de la surface « de base » ou « avancées » ; l'intuition : la face et la
  page lisent les mêmes réglages du process (`watched`), la page n'ajoute que des briques, jamais une
  autre logique.
- **Ordre (partagé)** : le correctif du volet d'abord (intuition, critique, idées) ; puis le modèle
  (bénéfices, critique) ; la brique pipeline AVANT les sections de la card (intuition) ou à la fin
  (bénéfices, critique) ; la densité vers la fin.
Défauts : les idées affirment à tort que le groupe à onglets existe déjà pour les panneaux épinglés
(F3 : ils s'empilent l'un SOUS l'autre), que le seul lien vers une page d'édition est celui du
mixeur (c'est la partition), et proposent un profilage GPU sans objet pour un rendu de page ; deux
chapeaux n'ont pas pu lire le code (chemins refusés).
*Relu après le concile* : (1) « une déclaration, deux profondeurs » n'a pas besoin d'un marquage
neuf — l'emplacement d'une surface qui dit sa FACE (`BrickSlot.face`) est déjà la brique « de base »,
posée dans la face du process ; la surface entière est l'édition avancée ; (2) « imbriquer » par un
compte crée un objet qui n'a AUJOURD'HUI aucune table — les composées sont déclarées dans le code
(`surfaces.py`), une brique ajoutée par un compte n'est qu'une clé (`Surface.with_added`) : il faudra
une ligne gardée par compte, à la voie privé → proposé → validé de `PageLayout` ; (3) « rendre en
CSS » le modèle de disposition n'est pas une extension de la contrainte de la file (qui porte sur les
CARDS) : c'est un choix à part — un seul rendu, le navigateur fait la mise en page, le JS ne porte que
les gestes —, à mesurer contre une librairie.
**Décision de Fabien attendue.**
**Fabien, 2026-12-14, après le concile** : *« les onglets de preview sont des briques UI imbriquées à
partir des briques UI de preview de chaque sous-process (on l'avait déjà dit) »* — ✅ acté : chaque
process a sa brique d'aperçu ; l'aperçu de la card est leur groupe superposé. *« On utilise déjà une
librairie pour l'agencement : regarde ce qu'elle fait »* (ci-dessous). Le repli du volet par sa
frontière n'est PAS corrigé : il disparaîtra avec les volets en briques redimensionnables. La brique
pipeline naît de l'existant (la bande des process en lignes) ; le dessin « Studio » sera un SECOND
AFFICHAGE de la même brique, plus tard — rien ne l'attend.
**Mesuré — gridstack 13.3.0** (`wama/static/vendors/gridstack-13.3.0/`), ce que WAMA en emploie et ce
qu'elle offre en plus :
- employé : glisser et retailler ; passer d'une grille à l'autre (`acceptWidgets`, centre ↔ volet —
  la colonne du volet est DÉJÀ une grille d'une colonne, `wama-brick-layout.js:175-177`) ; figer
  (`staticGrid`, le cadenas) ; une colonne sous 768 px (`columnOpts`) ; 12 colonnes (48 depuis le 2026-12-20), rangée de 46 px
  (`:67,156`) ;
- offert, non employé : les grilles IMBRIQUÉES (`subGridOpts`, et `subGridDynamic` qui en crée une
  quand on lâche une brique SUR une autre) ; la hauteur au contenu (`sizeToContent` — écarté le
  2026-10 : elle ne mesure que le premier enfant, `:283`) ; tailles min/max par brique ;
  `compact()` ;
- ce qu'elle n'a PAS, et que demande le « légo » : la largeur qui se REMPLIT (réduire une brique
  n'agrandit pas sa voisine ; une rangée garde ses trous) ; l'insertion sur une frontière VERTICALE
  (au lâcher, elle pousse les briques vers le bas, jamais de côté) ; une bande étroite dans la
  LARGEUR (la plus petite largeur est une colonne, un douzième de la zone) ; les onglets.
**Lecture** : la moitié se fait SUR la librairie — SUPERPOSER = la pile existante (plusieurs briques
dans UN panneau, `:331-344`) rendue en onglets au lieu de l'une sous l'autre ; la bande dans la
HAUTEUR = une brique à une rangée qui ne montre que son titre ; la molette ; les min/max. L'autre
moitié — remplir la largeur, l'insertion de côté, la bande verticale — contredit son modèle (une
grille libre de colonnes) : l'essayer d'abord comme une passe après chaque changement (élargir la
voisine dans la même rangée), et ne passer à l'arbre de partages que si elle se montre fragile
(rangées de hauteurs mêlées).
**Les réponses coupées du concile — mesuré** : chaque appel d'un agent est plafonné à 4 096 jetons,
RÉFLEXION COMPRISE (`assistant_engine.py:600`, Ollama ; `:888`, fournisseurs déclarés) ; une seule
SUITE est demandée à une réponse coupée (`:3201-3211`, 2026-11-04), puis le tour le dit
(`_CUT_NOTICE`). L'arbitre n'a qu'UN tour (`_synthesise`, `max_iterations=1`, `:2305`) : sa suite ne
peut pas se jouer dans la boucle, et sa coupure de ce 4ᵉ tour n'a PAS été dite (la conclusion
s'arrête au milieu d'une phrase, sans l'avertissement). Pistes : un plafond plus haut pour les avis et
l'arbitre du concile (pas d'annulation — le plafond borne un modèle qui s'emballe) ; plus d'une
suite ; deux tours à l'arbitre, ou sa suite hors boucle.
✅ *Fait le 2026-12-14 (Fabien : « remonte les limites du concile, ajoute le réglage sur la page des
limites »)* : la limite `council_reply_tokens` (`accounts/limits.py`, règle générale
`WAMA_COUNCIL_REPLY_TOKENS` = 16 384, 0 = sans plafond, une limite qui n'EFFACE rien — `erases` — et
vaut donc aussitôt, sans préavis) ; trois suites pour un avis ou l'arbitre (`COUNCIL_CONTINUATIONS`),
un tour par suite à l'arbitre ; une suite demandée au dernier tour n'est plus noyée sous la consigne
de fin (`run_assistant_turn`).
**Fabien, 2026-12-14** : *« Pour la librairie, regarde ce qui existe par ailleurs, s'il y aurait
quelque chose de mieux adapté. Celle-ci me semble bien. Sinon, on modifie la librairie par options,
notamment pour la largeur, et on fait une pull request aux auteurs ? »*
**Relevé du même jour** (recherche sur le web, pages citées ; non mesuré ici) :
- **dockview** (MIT, sans framework, très actif — versions de fin novembre et début décembre 2026) :
  natifs — la place toujours remplie en vues partagées, le dépôt sur un bord, entre deux ou en
  onglets, des groupes flottants ou dans une autre fenêtre, la barre d'onglets en haut, en bas, à
  gauche ou à droite PAR GROUPE, le verrou par groupe ou global, la sérialisation, le tactile ; à
  construire — la bande de titre d'une brique réduite (le « masquage auto » des bords est réservé à
  sa version commerciale) ;
- **dock-spawn-ts** (MIT, sans framework) : le seul à replier un panneau en onglet sur son bord ;
  petite communauté ;
- **Lumino** (BSD, le socle de JupyterLab) : solide, mais un modèle de widgets lourd à adopter ;
- **Golden Layout** (arrêté depuis 2022), FlexLayout, rc-dock et Allotment (React obligatoire),
  wcDocker (jQuery) : écartés ;
- **gridstack** : une version 14 existe (septembre 2026 — modes de reflux, des rangées qui se
  partagent la HAUTEUR, une sous-grille repliée qui se comporte en dossier) ; rien sur la largeur qui
  se remplit, les onglets ou le partage — son mainteneur, seul, a répondu « non » à des séparateurs à
  la Golden Layout et hésite à tout mode de plus : une option « largeur » proposée en amont a peu de
  chances, et une version modifiée se maintiendrait seule.
**Lecture** : dockview couvre nativement ce que gridstack contredit (remplir, insérer, onglets, barre
à gauche) ; la bande de titre reste à écrire dans les deux cas. Piste à mesurer : dockview pour la
DISPOSITION des briques (centre, volets, groupes), gridstack gardé là où une grille libre de cartes a
du sens — ou retiré. Ce que coûte le passage : la migration des agencements gardés (`PageLayout`, ceux
des comptes), les gestes déjà en place (épingler, empiler, retirer, autre fenêtre), le clavier des
briques. **Décision de Fabien attendue** avant d'écrire les onglets : sur dockview ils sont natifs,
sur gridstack ils s'écriraient sur la pile existante.
**Fabien, 2026-12-14** : *« Ok, fais la maquette dockview sur une page. Est-ce qu'on garde la même
esthétique ? C'est uniquement le fonctionnel qui change ? »*
🔄 **Maquette du même jour** — dockview **8.11.1** vendorisé par la route (`tools/update_vendors.sh`,
section `dockview` ; bundle IIFE qui injecte sa feuille), une brique `common/js/wama-dock-layout.js`
au MÊME contrat que `wama-brick-layout.js` (`create(opts)` → `build`, `frozen`, `setFrozen`,
`reset`, `setShown`, `bricks`, `putBack`, `add`, `dragIn`, `elementOf`) : le noyau des surfaces ne
change que d'une ligne (le moteur choisi), aucune brique ne change. Toute surface s'ouvre ainsi par
`?layout=dock` (`surface_views.surface_page`, `config.layout_engine`) ; sans ce paramètre, rien ne
bouge. Le thème « wama » de dockview (`common/css/wama-dock-layout.css`) branche ses variables
`--dv-*` sur celles de `wama-theme.css` : **l'esthétique reste celle de WAMA** — le cadre d'une brique
(`.wama-brick-section`, ses outils de titre, son corps) est le même élément ; seuls l'entourage
(onglets, séparateurs, repères de dépôt) et donc le fonctionnel changent, et chaque thème de WAMA
l'habille.
**Mesuré au navigateur** (serveur jetable, compte de test, témoin de `transcriber.correct`, 8
briques) : la page tient dans la fenêtre sans défilement ; la disposition déclarée se pose en ARBRE
de découpes (lignes, colonnes, `WamaDockLayout.treeOf`, éprouvé sous V8) ; la pile déclarée
(Ligne de temps + Transport) s'ouvre en ONGLETS ; FIGÉE, ni croix ni geste de disposition ;
modifiable, un onglet glissé au centre d'un groupe SUPERPOSE les briques ; un groupe de bord replie
un panneau en BANDE verticale (35 px) ; aucune erreur de page.
⚠ **Retiré le jour même (Fabien : « Pourquoi un bouton "réduire au bord droit" ? Le geste se fait en
drag & drop »)** : ce bouton de groupe n'était qu'un instrument de la sonde, pour savoir si la bande
se formait — un geste isolé, que rien ne déclarait. La réduction se fera par le GESTE (glisser vers un
bord), comme le reste de la disposition. ~~⚠ Et la pile de la maquette n'est PAS celle de WAMA :
une pile de WAMA, ce sont des briques l'une SOUS l'autre avec des poids (`scaleWeights`, monter,
descendre, détacher), pas des onglets — la maquette en change le sens.~~ *Corrigé le 2026-12-15,
deux fois. Fabien : « Il y a les onglets quand on empile deux pages, comme pour la preview et les
pages d'édition, et il y a les briques UI imbriquées. Ce n'est pas la même chose. Une brique UI
imbriquée est composée d'autres briques UI. C'est la même chose que des briques empilées, mais avec
un fonctionnement universel et commun. »* ⇒ deux objets, jamais confondus : **SUPERPOSER** = des
onglets, une seule brique visible (les faces de l'aperçu, les pages d'édition) ; **IMBRIQUER** = une
brique COMPOSÉE d'autres briques (`UIBrick.contains`), toutes visibles, qui se place et se déplace
d'un bloc. La pile d'aujourd'hui (`stacks`) EST une brique imbriquée faite par un geste de
disposition : elle se convertit en brique imbriquée — même rendu, même déplacement d'un bloc, aucune
régression —, jamais en onglets ni en briques simplement posées l'une sous l'autre (la première
correction de ce jour le disait, à tort).*
L'ÉCART entre les briques est une option libre du thème de dockview (`theme.gap`, marge entre
groupes) : 6 px, celui de la grille. dockview n'a pas, en revanche, de grille libre avec des cases
VIDES : l'espace est toujours rempli (le modèle décidé plus haut, « sans espace vide »).
⚠ **Le relevé ci-dessus se corrige sur un point, mesuré dans le bundle 8.11.1** : les groupes de
BORD repliables (`addEdgeGroup`, `collapse`/`expand`, `revealEdgeGroupWithData`) sont dans les
modules LIBRES chargés par défaut (`EdgeGroup`, avec `FloatingGroup`, `PopoutWindow`…) — la bande
de titre d'une brique réduite n'est donc PAS à écrire. Seuls `AutoHideEdgeGroup`, `PinnedTabs`,
`KeyboardNavigation`, `KeyboardDocking`, `LayoutHistory` et `MultiRowTabs` sont dans
`dockview-enterprise` (payant) ; le clavier de WAMA reste le nôtre.
→ *Précisé le même jour, à la table des options du paquet lui-même* : les options réservées sont
`smartGuides`, `layoutHistory`, `pinnedTabs`, `overflow` (multi-rangées, recherche, récents),
`autoHideEdgeGroups` (la bande qui se déploie PAR-DESSUS au survol), `dockToEdgeGroups` (des bords
vides qui apparaissent pendant un glisser), `dndCompass`, `keyboardNavigation`. Le clavier,
l'historique et le verrou, WAMA les a déjà ; « glisser vers un bord » se construit avec les groupes de
bord gratuits (créés cachés, montrés pendant un glisser).
🔄 **Cartographie complète demandée par Fabien avant de trancher** (même jour) : 73 fonctionnalités
relevées dans le code avec leur garde et leur dépendance à gridstack, 24 souhaits décidés non
construits, 36 librairies examinées ; avis du concile.
⏳ **Ce que la maquette ne fait pas encore** : la garde PAR COMPTE (la disposition dockview ne vit que
dans le navigateur — `<layout_key>.dock`) ; la hauteur « au contenu » d'une brique (le cas de
« Écriture à la lecture » ; une contrainte `maximumHeight` par groupe y suffirait) ; le glisser
depuis la palette (le « + » pose) ; l'autre fenêtre ; sous 768 px ; le volet droit et les pages
d'app (`wama-panel-layout.js`) ; le texte d'aide du cadenas, qui décrit encore les gestes de la
grille. **Décision de Fabien attendue** après l'essai.

---

#### Cartographie avant de trancher le moteur (Fabien, 2026-12-14)

*« Je veux une cartographie complète des fonctionnalités pour être sûr de la décision que l'on prend, y compris un relevé exhaustif des librairies concurrentes […] et consultation du concile. En privilégiant open-source et gratuit. »* — et : *« L'idée est de ne pas introduire de régression, de casse ou de perte. »*

Relevé en lecture seule, chaque ligne avec les lignes de code lues. Chaque ligne donne les lignes réellement lues. Les chemins sont abrégés ainsi :

- `BL` = `wama/common/static/common/js/wama-brick-layout.js`
- `PL` = `wama/common/static/common/js/wama-panel-layout.js`
- `PC` = `wama/common/static/common/js/wama-page-controls.js`
- `PAL` = `wama/common/static/common/js/wama-brick-palette.js`
- `DL` = `wama/common/static/common/js/wama-dock-layout.js` (la maquette dockview)
- `SURF` = `wama/common/static/common/js/surfaces/wama-surface.js`
- `CSS` = `wama/common/static/common/css/wama-surface.css`
- `S` = `wama/common/surfaces.py`
- `SV` = `wama/common/surface_views.py`
- `V` = `wama/common/utils/volet.py`
- `PLS` = `wama/common/services/page_layouts.py`
- `TA` = `wama/tool_api.py`
- `UIS` = `wama/common/services/ui_smoke_surfaces.py` (les scénarios nocturnes)
- `TS` = `wama/common/tests/tests_surfaces.py`
- `TV` = `wama/common/tests/tests_volet.py`
- `DOC` = `docs/construction/ui/WAMA_VOLETS.md`

Ce que veulent dire les valeurs de la colonne « persistance » :

- « compte » = réglage `UserAppSetting` du compte :
  - `panel_layout` pour une page d'app ;
  - `surface_layout.<clé>` pour une page d'édition ;
  - `layout_choice.<page>` pour l'agencement choisi.
- « PageLayout » = une ligne de la table `common.PageLayout`.
- « navigateur » = `localStorage`.

##### Table A : fonctionnalités qui existent aujourd'hui (73 lignes)

| # | fonctionnalité | où | persistance | garde | dépend de gridstack ? | maquette dockview |
|---|---|---|---|---|---|---|
| A1 | Grille du centre : 12 colonnes (48 depuis le 2026-12-20, §3-ter), rangées de 46 px, marge 6, `float:false` (aucun trou en hauteur, les briques remontent) | BL:67, BL:167-173 ; S:80 | compte (`slots` x/y/w/h) | TS `test_the_kernel_reads_the_bounds_the_server_applies` (745) ; nocturne `common.surface_layout` | oui | partiel : un arbre de découpes, pas de grille de 12 colonnes (DL:47-72) |
| A2 | Colonne du volet : une grille d'une colonne, `minRow` 2, poignée de retaille au sud seulement | BL:174-178 ; S:84-86 | compte (`zone: panel`) | TS `test_a_place_in_the_panel_column_is_kept_with_its_zone` (698) et `test_the_panel_of_a_surface_is_its_column_under_the_assistant` (922) | oui | partiel : le volet est masqué, ses briques forment une colonne à droite (DL:96-98) |
| A3 | Faire passer une brique du centre au volet et l'inverse (`acceptWidgets`) ; largeur remise à l'arrivée au centre (`FROM_PANEL_W`) | BL:167-173, BL:187-195, BL:1202-1220, BL:1529-1542 | compte (`zone`) | `common.surface_layout` (geste « vers le volet ») ; TV `test_a_centre_brick_and_a_panel_section_in_the_grid_are_kept` (1339) ; nocturne `common.centre_layout` | oui (`removeWidget` / `makeWidget` dans `_TO_PANEL_JS`, UIS:326-335) | non : la notion de zone n'existe pas dans la maquette |
| A4 | Déplacer une brique en la saisissant par sa barre de titre (`handle: '.wama-brick-head'`, barre fabriquée avant `makeWidget`) | BL:205-244, BL:247-252 | compte | `common.surface_layout`, `common.centre_layout`, `common.panel_layout` | oui | oui : on glisse l'onglet |
| A5 | Retailler une brique (poignées e, se, s, sw, w) | BL:167-173 | compte (w/h) | `common.surface_layout` (geste « agrandir gardé ») | oui (`.ui-resizable-handle` lu par UIS:279-313) | oui : par les séparateurs, dans un autre modèle |
| A6 | Cadenas « Modifier la disposition / Figer » (`staticGrid` / `setStatic`) | BL:180-184, BL:1480-1489 ; PC:78-102 ; SURF:596-599 | compte (`frozen`) | TS `test_the_layout_freezes_both_zones_and_the_actions_offer_it` (933) ; `common.page_controls` ; `common.surface_layout` | oui (`.grid-stack-static` lu par UIS) | oui : `locked` / `disableDnd` (DL:141-150, DL:270-275) |
| A7 | Tout compte ouvre une surface FIGÉE tant qu'il n'a rien décidé | S:1254-1306 (`clean_layout`) ; SV:132-160 | compte | TS `test_every_account_opens_frozen_until_it_decides` (693) ; `common.surface_layout` (« s'ouvre figée ») | non | à vérifier : l'état figé de la maquette vit dans le navigateur |
| A8 | Une fois figée, la page a l'allure d'avant (ni marges ni cadres) | CSS:37-48, CSS:171-195 ; DOC:668-670 | aucune | TV `test_the_centre_is_mounted_by_the_panel_module_on_the_common_engine` (1361 ; sélecteur CSS figé vérifié en 1384) | partiel (classes `.grid-stack-static`, `.grid-stack-item-content`) | non vérifié |
| A9 | Une seule colonne sous 768 px (`columnOpts`, disposition `list`) | BL:69, BL:167-173 | aucune | `common.surface_layout` (téléphone à 600 px = 1 colonne) ; `common.surface_stack` (téléphone) | oui (`getColumn()` lu par UIS) | non : rien sous 768 px (en-tête de DL ; DOC:2148) |
| A10 | Seuil d'étroitesse lu de la grille (`WamaBrickLayout.narrow`) ; palette cachée sur un écran étroit | PC:41-54 ; BL:1545-1573 ; DOC:1546 | aucune | TV `test_the_palette_sorts_the_bricks_from_the_registry_and_the_page` (1132) | partiel | non |
| A11 | Hauteur qui suit le contenu (`PanelSlot.fit`, `refit`, `contentHeight` mesuré sur TOUS les enfants, `ResizeObserver` + `MutationObserver`) | BL:272-329 ; V:78-109 | déclarée, pas gardée | TS `test_a_brick_of_the_panel_follows_its_content_height` (236 ; vérifie l'absence de `resizeToContent`) ; TV `test_every_section_of_the_panel_follows_its_content_height` (510) ; `check_panel_fit` ; `_fit_gesture` (UIS:1442) | oui (`grid.update`, `getCellHeight`) | non : manque noté en DOC:2146-2147 |
| A12 | Plafond de hauteur d'une brique au volet (`PANEL_FIT_SHARE` 0.5 ; depuis le 2026-12-19 : par NATURE, `WamaLayout.fitLimit` — une `content` sans borne, voir le bloc du 2026-12-19) | BL:72, BL:312-314 | aucune | `check_panel_fit` (`PANEL_HEIGHT_LIMIT` 4000, UIS:2856) | oui | non |
| A13 | Hauteur retouchée à la main (`sized`) : la brique ne suit plus son contenu ; poignées `e,w` tant qu'elle le suit ; une retouche automatique n'est pas comptée comme un geste | BL:202-203, BL:277-281, BL:1512-1526 ; DOC:684-686 | compte (`sized`) | `common.centre_layout` ; `common.panel_layout` | oui (`gs-resize-handles`, `resizestart` / `resizestop`) | non |
| A14 | La disposition est gardée par compte et par page (POST, enregistrement 300 ms après le dernier geste, repli sur le navigateur si le serveur refuse) | BL:1394-1419 ; SV:163-176 ; V:193, V:213-242, V:315-331 | compte | TS `test_a_frozen_layout_is_kept_for_this_account_only` (655) ; TV `test_an_arranged_panel_is_kept_for_this_account_and_this_page` (544) ; `common.surface_layout` (rechargement) | partiel (format x/y/w/h) | non : navigateur seulement, `<layout_key>.dock` (DL:224-227) ; `saved()` répond tout de suite (DL:321) |
| A15 | Migration unique de l'ancienne disposition du navigateur vers le serveur | BL:74-82, BL:197-198, BL:1420 | navigateur, puis compte | aucune garde dédiée relevée | non | non |
| A16 | Règle du serveur `clean_layout` : bornes, zones, `MAX_LAYOUT_ROWS` 400, emplacements non déclarés écartés, zone hors déclaration refusée | S:80-102, S:1254-1314, S:1464-1471 | — | TS `test_undeclared_panels_are_dropped_and_a_place_outside_the_grid_is_refused` (680) et `test_a_slot_declared_outside_its_zone_is_refused` (913) ; TV `test_the_rule_of_the_surfaces_validates_the_panel` (569) | partiel (le modèle de grille est inscrit dans la règle) | non : la maquette ne passe pas par le serveur |
| A17 | Tant que le compte n'a rien disposé, la page reste celle de la déclaration ; figée sans geste, c'est la page d'avant (`is_arranged`) | V:351-356, V:359-375 | — | TV `test_the_default_panel_is_unchanged_until_the_account_arranges_it` (535) et `test_a_frozen_panel_without_gesture_is_the_panel_of_before` (563) | non | non |
| A18 | « Par défaut » ramène la disposition déclarée, ou l'agencement validé (`reset_to`), puis recharge | BL:1430-1476 ; PC:135-144 ; V:334-343, V:587-597 | compte | TS `test_back_to_the_declared_layout_keeps_following_the_surface` (673) ; TV `test_the_layout_validated_last_serves_and_the_padlock_banner_reaches_it` (1032) ; `common.surface_layout` | partiel | partiel : `reset` existe (DL:277-286), sans ce que sert le serveur |
| A19 | Épingler un panneau à un bord (haut, bas, gauche, droite) par le menu de l'épingle | BL:519-527, BL:583-621, BL:868-927 ; S:90-92, S:1351-1391 | compte (`docked {bord: [[ids]]}`, ancienne forme `{id: bord}` encore acceptée) | TS `test_a_docked_panel_is_kept_with_the_layout_of_the_account` (713) ; `common.surface_stack` (épingler en bas et à gauche, recharger) | partiel (`removeWidget` / `makeWidget`) | non : aucun mécanisme d'épingle (le bouton « Réduire au bord droit » de la sonde a été retiré) |
| A20 | Cadre d'épingle `.wama-dock-frame` : quatre régions ; la page s'écarte (variables `--wama-dock-*`) ; le cadre s'arrête à l'en-tête et au pied | BL:538-554, BL:945-952 ; CSS:63-113, CSS:134-136 | — | TS `test_a_docked_panel_stops_at_the_header_and_the_footer` (760) ; `_SAFE_AREA_JS` dans `common.surface_stack` | partiel (`!important` sur `.grid-stack-item` dans les rangées, CSS:94-98, CSS:111-113) | non |
| A21 | Rangées épinglées : mettre un panneau « À côté de » ou « Dans la colonne de » un autre | BL:98-147 (fonctions pures `Docks`), BL:589-621 | compte (`docked`) | TS `test_pinned_rows_put_a_panel_beside_another` (782) ; `common.surface_stack` (« à côté ») | partiel | non |
| A22 | Une rangée prend la taille de son premier panneau, avec une poignée pour la retailler sur place (`.wama-dock-resize`) | BL:848-861, BL:959-996 ; CSS:102-108 | compte (dérivée de w/h) | TS `test_a_pinned_row_takes_its_first_panel_size_and_resizes_in_place` (859) ; `common.surface_stack` (poignée de rangée, taille du premier panneau) | oui (`cellWidth`, `CELL_HEIGHT`) | non |
| A23 | Largeur propre déclarée par une brique épinglée (`rowWidth`, par exemple 17rem pour `playback_writing`) | BL:855-861 ; SURF:739-743 ; `brick-playback-writing.js:212` | déclarée | aucune relevée | non | non |
| A24 | Une brique peut refuser l'épingle (`dockable:false`) ou ne proposer que certains bords (`dockEdges`) | BL:519-527, BL:572-581 ; `brick-media-transport.js:249` | déclarée | aucune relevée | non | non |
| A25 | Bords latéraux grisés quand l'écran est étroit | BL:589-621 | — | `common.surface_stack` (téléphone) | partiel | non |
| A26 | Glisser un panneau vers un bord : zones de dépôt (`EDGE_ZONE` 56, `EDGE_FIRST` 16), repère, puce de bord — retiré par la marche 3 puis **RÉTABLI le soir même** (2026-12-21, Fabien : « il faut garder les zones et les afficher comme c'était déjà le cas » ; placer dans la zone d'un bord = imbriquer de ce côté, à l'intérieur de la zone centrale) ; le centre d'un panneau épinglé l'IMBRIQUE | BL:1008-1023, BL:1113-1179, BL:1262-1274 ; CSS:118-133 | compte | TS `test_dragging_a_panel_goes_through_the_common_gestures` (ex-`…_to_an_edge_…`) ; `_DROP_SHOWN_JS` ; `common.surface_stack` (vers le bord du haut) | oui (`dragstart` / `dragstop`, classe `ui-draggable-dragging` en BL:1088, pointeur suivi par `WamaGestures.track`) | partiel : repères natifs de dockview, mais pas les bords de la PAGE |
| A27 | Cible de dépôt calculée : bord, rester, empiler, à côté, et empiler sur un titre de la page (`TARGET_HOLD` 24) — **changé le 2026-12-21** : superposer sur un titre ou un onglet (trait d'insertion), frontière jointe, à côté ; le centre ne fait rien, un bord de la page n'épingle plus (`WamaLayout.edges`, `dropTarget`) | BL:1033-1112 | compte | `common.surface_stack` (superposer par le titre, ouvrir un onglet, sortir, bord de la page, centre) | oui | partiel : glisser au centre d'un groupe = superposer en onglets |
| A28 | Glisser un panneau épinglé par son titre pour le ramener dans la page | BL:1276-1295 | compte | `common.surface_stack` (« vers la page ») | partiel | non |
| A29 | « Dans la page » : désépingler un panneau, ou tous (`undock`, `undockAll`) | BL:929-942 | compte | `common.surface_stack` (« Dans la page ») | oui (`makeWidget`) | non |
| A30 | Empiler : plusieurs briques dans UN panneau, l'une SOUS l'autre, qui se partagent sa hauteur (par le menu) | BL:346-448, BL:623-630 ; S:1394-1432 | compte (`stacks {tête: [{id, h}]}`) | TS `test_stacked_panels_are_kept_as_one_panel` (878) ; `_NEST_STATE_JS` ; `common.surface_stack` (empiler par le menu) | partiel (le panneau est un élément de gridstack ; `getRow()` lu par UIS) | partiel : la pile devient des ONGLETS (DL:180-222), ce qui change le comportement |
| A31 | La part de chaque brique dans une pile suit la hauteur du panneau (`scaleWeights`) | BL:87-92 | compte (`h` de chaque entrée) | TS `test_the_weights_of_a_stack_follow_the_height_of_its_panel` (899) | partiel | non : rien ne correspond dans des onglets |
| A32 | Monter ou descendre une brique dans la pile, l'en détacher, défaire toutes les piles | BL:452-509 | compte | `common.surface_stack` (descendre la tête, détacher, pile figée, pile épinglée retouchée, « Par défaut » garde l'épingle) | partiel | non |
| A33 | Boutons de titre (monter, descendre, détacher, empiler, épingler, croix) ; `is-optional` caché une fois figé ; `has-tools` | BL:556-581, BL:780-812 ; SURF:788-800 ; CSS:138-141 | — | `_TOOLS_SHOWN_JS` dans `common.surface_stack` ; TS 933 | partiel | partiel : seule la croix d'onglet de dockview existe |
| A34 | Retirer une brique (croix) : elle est garée hors des zones, jamais démontée ; un panneau retiré quitte son bord | BL:638-671, BL:699-711 ; S:1337-1348 | compte (`removed`) | TV `test_a_removed_brick_is_kept_with_the_layout_and_comes_back_by_default` (583) ; `common.panel_layout` (`_remove_gestures`, UIS:1354) | partiel | partiel : fermer un onglet retire la brique (DL:233-238) ; garage dans la page non vérifié |
| A35 | Masquer ou montrer une brique selon son contenu ou l'onglet de domaine (`setShown`, `syncShown`), avec retour à son rang (`rankOf`, `backAt`) | BL:633-777 ; PL:128-200 | aucune (calculé) | TV `test_a_withdrawn_panel_stays_in_the_document_and_comes_back_at_its_rank` (1197) ; `common.centre_layout` (l'autre onglet) | partiel | partiel : le groupe n'est caché que si la brique y est seule (DL:290-296) |
| A36 | Remettre une brique retirée, d'un clic ou d'un glisser (`putBack`, `bringBack`) | BL:675-682, BL:759-768 | compte | `common.panel_layout` (remettre d'un clic, puis d'un glisser) | partiel | partiel : `putBack` existe (DL:298-314), pas le glisser |
| A37 | Ajouter une brique que la page ne déclare pas (pages d'édition seulement, grille pleine seulement, posée à `y = getRow()`) ; la retirer lui rend son emplacement | BL:647-656, BL:685-705 ; S:686, S:1317-1334 ; V:899-942 | compte (`added`, emplacement `added-<clé>`) | TV `test_the_palette_shows_the_whole_registry_and_places_what_the_page_can_carry` (641) ; `common.surface_palette` | oui (`getRow`) | partiel : `add` existe, pas le glisser |
| A38 | Les touches d'une brique ajoutée sont confrontées à celles du compte (`Surface.fit(keys=)`) | V:899-927 ; DOC:1573-1575 | compte | TV `test_the_keys_of_an_account_are_judged_with_the_bricks_it_added` (1095) | non | non concerné (côté serveur) |
| A39 | Glisser une brique depuis la palette vers une case visée (`dragIn`, `cellTarget`, `bricksOnPage`) | BL:1186-1255 | compte | `common.panel_layout` (remettre en glissant) ; `common.surface_palette` | oui | non : `dragIn` rend `null` (DL:333) |
| A40 | Palette : quatre groupes (retirées, à ajouter, sur la page, pas sur cette page avec la raison) ; brique en onglet du volet gauche (2026-12-25), ou flottante ; déplaçable par son titre ; animation à la pose | PAL ; V:945-980 ; PC:151-206 (bouton « Briques ») | navigateur (`wama.palette`) | TV 1132 et 641 ; `common.surface_palette` (`_surface_palette_gestures`, UIS:476-545) | oui (`pin`, `showTab`) | partiel : la palette s'ouvre, le « + » pose |
| A41 | Palette dans sa propre fenêtre ; glisser natif d'une fenêtre à l'autre (`carry`), retour à la fermeture | PAL:291-368 | aucune | `common.surface_palette` (`_windowed_palette_gestures` + `_CARRY_JS`, UIS:580-640) | partiel (`dragIn`) | non |
| A42 | Ouvrir un panneau dans une autre fenêtre (`openWindow`, `closeWindow`, `popup`, `carry`) | BL:1334-1389, BL:1599-1644 ; CSS:158-169 | aucune | TV `test_a_panel_opens_in_another_window_and_keeps_working` (1211) ; `common.panel_layout` (`_window_gestures`, UIS:1460) | non | non (DOC:2148) |
| A43 | Les identifiants restent trouvables dans la fenêtre détachée (`findInWindows` remplace `document.getElementById`) | BL:1334-1347 | — | TV 1211 | non | non |
| A44 | Les raccourcis de la page marchent depuis une fenêtre détachée (`relay`, `WamaKeys.focusKeeps`) | BL:1576-1591 ; `wama-keys.js:299` | — | TV 1211 ; `common.surface_palette` | non | non |
| A45 | Le dessin des briques est recalculé quand la disposition change (événements `layout` et `resize`, puis `refresh`) | BL:1480-1509, BL:1543 ; SURF:802-803, SURF:853 | — | aucune garde dédiée relevée | oui (`change`, `added`, `removed`) | à vérifier |
| A46 | Événement `wama:bricks` : la palette se redessine quand la page change | BL:638-645 ; PAL:82-114 | — | TV 1132 (V8) | non | partiel : `bricks()` existe |
| A47 | Volet des pages d'app disposé : ses sections sont des briques ; la section `top` n'y entre que si elle est remplie ; gridstack est chargé seulement au besoin | PL:45-62, PL:128-200, PL:228-230 ; V:64-75, V:124-131 ; `base.html:502-510` | compte (`panel_layout`, par clé de page) | TV `test_every_declared_section_is_an_element_the_panel_renders` (492) et `test_the_sections_are_declared_once_on_the_server` (524) ; `common.panel_layout` (UIS:1161 et 1257-1351) | oui (`loadGrid` de gridstack) | non (DOC:2149) |
| A48 | Centre des pages d'app : briques par domaine ; un titre part avec sa brique ; la barre garde sa file (`pinToolbarScope`) | PL:73-126 ; V:139-179 | compte | TV `CentreBricksTest` (1281, 1302, 1326, 1339, 1361) ; `common.centre_layout` (26 gestes, UIS:1682 et 2139-2215) | oui (`gridstackNode` et `WamaBrickLayout.cellHeight` lus par `_CENTRE_STATE_JS`) | non |
| A49 | Briques collées dans la déclaration : décalées de `STACK_STEP` 20 pour que gridstack ne les permute pas | PL:112-117 ; DOC:685-687 | — | `common.centre_layout` | oui | non |
| A50 | Les briques d'une page d'app sont déplacées telles quelles : même DOM, mêmes identifiants, le JS des apps n'en sait rien | PL:128-200 ; DOC:657-660 | — | `common.centre_layout` | partiel (enveloppes `.wama-panel-body` / `.wama-centre-body`) | oui sur une surface (la section est déplacée, DL:124-139) ; non pour les pages d'app |
| A51 | Briques de la page Direct (`DIRECT_BRICKS`) ; Direct dit quand sa card d'entrée a été retirée | V:151 ; DOC:1504-1505 | compte | aucune garde dédiée relevée | oui (par le volet disposé) | non |
| A52 | Bandeau du cadenas dans l'en-tête, à la place du logo : Briques, Par défaut, Proposer, Figer, et une aide qui s'efface | PC:151-206 | — | `check_page_controls` (UIS:1795) | non | partiel : le texte d'aide décrit encore la grille (DOC:2149) |
| A53 | Aide « ? » avec « Modifier la disposition » ; bulle de première visite, une fois par compte, fermée seule après 15 s ; touche dans les infobulles | PC:240-414 ; S:184-193, S:517 | compte (bulle vue) | TV `PageControlsTest` (1408-1579, dont 1469 pour la bulle) ; `check_page_controls` | non | oui (inchangé) |
| A54 | Proposer sa disposition comme agencement (attend que le dernier geste soit enregistré, `saved()`) | PC:107-129 ; PLS:97 | PageLayout | TV `test_a_proposed_layout_becomes_the_default_once_an_administrator_validates_it` (848) | non | non : rien n'est enregistré au serveur |
| A55 | Agencement validé par un administrateur : il devient le défaut ; les comptes concernés sont prévenus ; une disposition qui ne change rien laisse passer le défaut | V:288-312, V:793-828 ; PLS:150 | PageLayout | TV 848, 903, 1032 | partiel (format) | non |
| A56 | Choisir (« Adopter ») un agencement partagé ou validé, relu à chaque affichage | V:245-278 ; PLS:131 | compte (`layout_choice.<page>`) + PageLayout | TV `test_the_layouts_page_shows_what_is_validated_and_warns_who_arranged_the_page` (903) | partiel (format) | non |
| A57 | Partager un agencement (avec accord) | PLS:109-122 | PageLayout | TV `PanelBricksTest` (partage) | non | non |
| A58 | Page Mon atelier › Agencements : tuiles par provenance et ce que chaque agencement change (ajoutée, retirée, déplacée selon l'ORDRE, retaillée, volet/centre, épinglée, empilée, cadenas ouvert) | V:711-790 ; PLS:172-264 | — | TV `test_a_page_is_listed_by_what_its_layout_changes` (804) | partiel (compare x/y/w/h et l'ordre) | non |
| A59 | Rétablir une page, ou toutes | V:587-597, V:854-859 | compte | TV `test_an_account_lists_the_pages_it_arranged_and_puts_them_back` (749) | non | non |
| A60 | Liste des pages disposées par un compte (`arranged_pages`, `layout_home`) | V:600-627, V:983-1007 | compte | TV 749 | non | non |
| A61 | Outils de l'assistant : `get_page_bricks`, `set_brick_keys`, `reset_page_layout`, `list_page_layouts`, `reset_all_page_layouts`, `propose_page_layout`, `share_page_layout`, `adopt_page_layout`, `remove_page_brick`, `add_page_brick`, `arrange_page_brick` (2026-12-23) | TA:809-1071 ; V:496-555, V:862-927 | compte / PageLayout | TV 1514, 583, 641 | non (format) | non : la maquette ne lit pas ce que le serveur écrit |
| A62 | Ce que la page envoie au navigateur : `layout_key`, `layout`, `layout_url`, `layout_engine`, `palette_url`, `propose`, `reset_to` ; la surface envoie aussi `columns`, `max_rows`, `dock_edges` | SV:226-237 ; S:1238-1240 ; V:359-375, V:416-479 | — | TS 745 | partiel (colonnes, rangées) | partiel : la maquette lit `layout_engine` |
| A63 | Choix du moteur par `?layout=dock` (une ligne dans le noyau) | SURF:730-746 ; SV:226-237 ; `common/surface.html:14-48` | — | aucune (aucun test ne cite DL ni `treeOf`) | — | oui |
| A64 | Contrat commun du moteur : `create(opts)` donne `build`, `frozen`, `setFrozen`, `reset`, `saved`, `setShown`, `bricks`, `putBack`, `add`, `dragIn`, `elementOf` | BL:1545-1573 ; DL:249-333 | — | TS `test_the_layout_is_a_common_brick_the_kernel_mounts` (944 ; vérifie que `GridStack.init(` est ABSENT du noyau) ; TS `test_no_function_of_the_kernel_is_declared_twice` (971) | — | partiel : `dragIn` ne fait rien, `saved` répond tout de suite |
| A65 | Une brique est montée dans son panneau (`mountBrick`) ; styles, scripts et touches chargés pour une brique ajoutée (`prepareBrick`) | SURF:776-800 ; BL:247-252 | — | `common.surface_palette` | partiel | oui (DL:124-139) |
| A66 | Réglages sur deux colonnes selon la largeur de la brique (container query) | CSS:30 | — | TS `test_two_column_settings_follow_the_width_of_their_brick` (961) | non | à vérifier : dépend de la largeur du conteneur |
| A67 | Le clavier sait quelle brique « a la main » en regardant ce que contient la racine de la brique (`data-wama-keys-hand`, avec un liseré) | `wama-keys.js:71-74`, `wama-keys.js:119-121`, `wama-keys.js:159-171` | — | TS `KeyDispatcherTest` | non (le DOM, si) | à vérifier : les fenêtres et groupes flottants de dockview déplacent les racines |
| A68 | Ancrage du contenu dans gridstack (`.grid-stack-item-content` habillé) ; contour du volet | CSS:14-18, CSS:33-35 | — | TS 848 (ligne CSS vérifiée mot pour mot) | oui | non |
| A69 | Corps de page élargi d'une marge quand le volet est disposé (`body.wama-panel-arranged`) | CSS:197-200 ; PL:128-200 | — | `common.panel_layout` | partiel | non |
| A70 | Sections cachées (`hidden`) et piles dessinées | CSS:143-156 | — | `common.surface_stack` | partiel | non |
| A71 | La page tient dans la fenêtre sans défiler (centre en un bloc qui défile, briques dimensionnées à la grille) | BL:297-310 ; DOC:1893 | — | `common.centre_layout` | oui | autre modèle : la maquette ajuste la page à la fenêtre et chaque brique défile en elle-même (DL:153-159) |
| A72 | Gabarits : gridstack chargé seulement au besoin dans `base.html` ; grilles `.wama-surface-panel` et `.wama-surface-grid` qui portent la classe `grid-stack` | `base.html:502-510` ; `common/surface.html:14`, `16`, `23`, `34`, `44`, `48` | — | TV `GRID_JS` (464) et TS 498 (chemin `gridstack-13.3.0` vérifié) ; TV `test_the_panel_module_and_the_layout_parse_under_v8` (1188, ligne `global.GridStack.init(` vérifiée en 1208) | oui | partiel (CSS et JS chargés seulement si `layout_engine == 'dock'`) |
| A73 | Esthétique de WAMA : le cadre d'une brique (`.wama-brick-section`, outils de titre, corps) est le même élément dans les deux moteurs | CSS:12-200 ; `wama-dock-layout.css:36` ; DOC:2128-2132 | — | aucune garde visuelle | partiel | oui (thème dont les variables `--dv-*` reprennent celles de WAMA) |

##### Table B : ce qui est voulu ou décidé, sans être construit (24 lignes)

| # | souhait ou décision | source |
|---|---|---|
| B1 | Un seul menu « ⋯ » à la place des boutons d'atelier, après l'essai du glisser par Fabien | DOC:488-491 |
| B2 | ~~Replier une section~~ ✅ 2026-12-23 | DOC:596-598 |
| B3 | Limites connues de l'autre fenêtre : les menus s'ouvrent dans la page ; des briques reposent sur le focus ; animations ralenties ; flou selon la densité de pixels | DOC:630-635 |
| B4 | Agencement en mode Simplifié (plus tard, §7) | DOC:330-332 |
| B5 | Partir d'une page VIERGE et y composer une page d'édition à partir du catalogue (façon KNIME) | DOC:1457-1469, DOC:1594 |
| B6 | Deuxième exemplaire d'une brique déjà sur la page ; ajouter une brique sur une page d'APP | DOC:1532 |
| B7 | Plusieurs agencements NOMMÉS d'une même page (une ligne qui ne naît pas de LA page du compte) | DOC:1747-1761 |
| B8 | App PUBLIÉE à sa propre adresse : sans cadre WAMA, seulement les briques de son interface d'application | DOC:1762-1782 |
| B9 | Niveau unité ou projet pour un agencement, et ses valideurs (Q1 à Q3) | DOC:1692-1698 |
| B10 | Interface de toute une APP, qui regroupe les agencements de ses pages, et qui renvoie à un profil de réglages (une référence, jamais une copie) | DOC:1638-1639 |
| B11 | Profil de surcouches : les couches dessinées par-dessus l'image, déclarées et gardées par compte | DOC:1787-1823 |
| B12 | Vocabulaire des gestes : placer à côté (sur un bord ou une frontière), superposer (au centre, en onglets, qui remplace « empiler »), réduire (en bande de titre), figer — **révisé le 2026-12-21** (grammaire unique de Fabien, alignée sur Adobe Premiere, bloc « Marche 3 » de §3-ter) : on superpose en visant le TITRE (l'onglet), plus le centre ; le centre d'une brique simple ne fait rien, celui d'une brique composée rejoue les mêmes gestes un niveau plus bas (marche 4) ; un bord de la page n'épingle plus — ✅ superposer livré le 2026-12-21 | DOC:1874-1887 |
| B13 | Modèle sans espace vide : réduire une brique élargit sa voisine, lâcher sur une frontière insère entre deux, c'est-à-dire un ARBRE DE PARTAGES (avis unanime du concile) | DOC:1888-1893, DOC:2011-2017 |
| B14 | Les VOLETS deviennent des régions de la même disposition : déplaçables (en dessous, comme Ableton), réduits en bande ; le repli par la frontière disparaît avec eux | DOC:1894-1897, DOC:2054-2055 |
| B15 | Trois retours visuels distincts avant le lâcher : un trait pour insérer, un liseré pour « à côté », des onglets en halo pour superposer | DOC:2018-2021 |
| B16 | Trois formes à ne pas confondre : la brique réduite (bande à titre vertical), le groupe superposé (onglets à titres horizontaux), le menu d'une app finalisée (barre d'onglets à gauche, une OPTION du groupe, figée par le cadenas) | DOC:1971-1977 |
| B17 | La brique déclare sa hauteur : au contenu, qui remplit sa place, ou qui défile ; deux seuils (minimum → bande, utile → défilement) ; une molette jamais capturée par un défilement imbriqué — ✅ déclarée au registre et appliquée au VOLET le 2026-12-19 (`UIBrick.height`) ; ✅ au centre le même jour, voie 1 (`WamaLayout.follows` : la hauteur que donne la page tient) — la molette n'a plus rien à capturer (un seul défilement) ; ✅ le seuil minimum → bande, en hauteur, le même jour (`WamaLayout.reduces`) ; ✅ en largeur le 2026-12-20, sur la grille de 48 colonnes (`WamaLayout.narrows`, titre à la verticale, §3-ter) | DOC:1978-1983, DOC:2022 |
| B18 | Onglets de l'aperçu = briques d'aperçu de chaque process, superposées (acté) ; la barre des étapes est une brique à part | DOC:1897-1898, DOC:2051-2053 |
| B19 | Densité = préréglage d'agencement de la brique « card » (Détaillé, Affiné, Compact comme préréglages système, des variantes par état), rendu en CSS pour toute la file, jamais calculé card par card en JS | DOC:1940-1947, DOC:2026-2028 |
| B20 | Généraliser : tout agencement est le préréglage d'une brique composée (page, file, card), rangé dans `PageLayout` sous la clé de la brique | DOC:1948-1949 |
| B21 | Imbriquer (« composer ») : créer une brique nommée par un clic droit ; il faudra une ligne par compte, suivant la voie privé → proposé → validé | DOC:1881-1884, DOC:1929-1931, DOC:2044-2046 |
| B22 | Face d'un process = Entrée \| Réglages \| Sortie, une brique imbriquée ; l'ouvrir dans une région, AGRANDIE (geste commun qui remplace la modale) ou dans une autre fenêtre ; la page d'édition devient l'édition avancée | DOC:1984-1997, DOC:2029-2033, DOC:2041-2043 |
| B23 | Brique pipeline : un second affichage dessiné comme le Studio, plus tard | DOC:1936-1939, DOC:2055-2057 |
| B24 | Ce qui manque encore à la maquette dockview : garde PAR COMPTE, hauteur au contenu (`maximumHeight`), glisser depuis la palette, autre fenêtre, sous 768 px, volet droit et pages d'app, texte d'aide du cadenas ; décision de Fabien attendue après l'essai | DOC:2145-2150 |

##### Points de vigilance (ce qui rend risqué un changement de librairie)

1. **Les gardes lisent l'intérieur de gridstack.**
   - Les scénarios nocturnes lisent `el.gridstackNode` et `root.gridstack`, et appellent `update`, `removeWidget`, `makeWidget`, `getColumn` et `getRow`.
   - Ils lisent aussi les classes `.grid-stack-static`, `.grid-stack-item` et `.ui-resizable-handle` (UIS:279-350, 1161, 1682, 2856).
   - Des tests unitaires vérifient la chaîne `GridStack.init(` (TV:1208) et le chemin `gridstack-13.3.0` (TV:464, TS:498).
   - Conséquence : changer de librairie rend ces gardes rouges ou aveugles. Il faut les réécrire en lisant l'état de WAMA, et non celui de la librairie, AVANT le changement. Sinon plus rien ne prouve l'absence de régression.
2. **Le format enregistré est celui d'une grille.**
   - Une disposition est faite d'entiers x/y/w/h sur 12 colonnes (48 depuis le 2026-12-20, l'unité dite par `columns`), de rangées de 46 px, de `MAX_LAYOUT_ROWS` 400, d'un volet d'une colonne, et des clés `docked`, `stacks`, `removed`, `added`, `sized`.
   - Ce format est vérifié par `clean_layout`, comparé par `layout_changes` (selon l'ordre), et rangé dans `UserAppSetting` et dans `PageLayout` (agencements validés, partagés, choisis).
   - dockview enregistre un arbre (`toJSON`) qu'aucune de ces règles ne connaît. Il faut une conversion dans les deux sens, ou migrer les dispositions de tous les comptes et toutes les lignes de `PageLayout` sans rien perdre.
3. **L'épingle aux bords est entièrement écrite sur gridstack.**
   - Cadre `.wama-dock-frame`, rangées, poignée de rangée, zones de dépôt sur les bords, `rowWidth`, `dockable`, `dockEdges`.
   - Ces éléments reposent sur `removeWidget` / `makeWidget`, `cellWidth`, les événements `dragstart` / `dragstop`, la classe `ui-draggable-dragging`, et des `!important` sur `.grid-stack-item`.
   - La maquette n'en a rien, et le relevé de la doc (« Réduire au bord droit ») ne se retrouve pas dans son code.
4. **La pile change de sens.**
   - Aujourd'hui, des briques l'une SOUS l'autre, qui se partagent la hauteur selon des poids (`scaleWeights`) ; dans la maquette, des ONGLETS.
   - Les gestes monter, descendre et détacher, et la garde des poids (TS:899), n'ont pas d'équivalent.
   - Une pile qu'un compte a enregistrée s'ouvrirait autrement.
5. **La hauteur au contenu et son plafond dépendent de rangées de gridstack** : `refit`, `getCellHeight`, `grid.update`, `PANEL_FIT_SHARE`, `sized`, poignées `e,w`. Ils sont absents de la maquette (DOC:2146).
6. **Écran étroit, palette, autre fenêtre** :
   - `columnOpts` sous 768 px, `dragIn` et `cellTarget` depuis la palette, `openWindow`, `findInWindows` et `relay` sont tous absents de la maquette (`dragIn` rend `null`).
   - Le clavier (« qui a la main ») suppose que la racine d'une brique contient l'élément qui a le focus : à revérifier dès qu'un groupe flotte ou sort de la fenêtre.
7. **Les pages d'app ne sont pas couvertes** :
   - `wama-panel-layout.js` (volet et centre de chaque app, chargement de gridstack seulement au besoin, `STACK_STEP`, titre qui suit sa brique, `pinToolbarScope`) ne connaît que gridstack.
   - La maquette ne vaut que pour les surfaces, alors que le centre et le volet de toutes les apps passent par ce module.
8. **La disposition est enregistrée au serveur, la maquette ne le fait pas.**
   - Le moteur actuel envoie la disposition au serveur 300 ms après le dernier geste, avec repli sur le navigateur et migration unique.
   - « Proposer » et « Par défaut » attendent `saved()`.
   - La maquette n'enregistre que dans le navigateur, et son `saved()` répond tout de suite : un agencement proposé avec elle serait vide.
9. **Le modèle de défilement change.** Aujourd'hui le centre défile d'un bloc. Dans un arbre, chaque brique défile en elle-même et la page tient dans la fenêtre (DOC:1893). C'est un changement visible pour tout utilisateur, et les scénarios qui mesurent des hauteurs (`check_panel_fit`, `common.centre_layout`) devront être revus.
10. **Aucune garde ne tient la maquette** : aucun test ne cite `wama-dock-layout.js` ni `treeOf`. La parité entre les deux moteurs n'est mesurée nulle part ; c'est la première garde à écrire, avant toute bascule.

##### Les librairies (36 examinées le 2026-12-14, chaque point avec sa source ; NV = non vérifié)

Critères : C1 la place se remplit (séparateurs) · C2 grille libre avec écarts et cases vides · C3 placer
à côté, à toute profondeur · C4 superposer en onglets · C5 réduire en bande de bord · C6 figer ·
C7 enregistrer en JSON · C8 autre fenêtre et flottants · C9 API et événements · C10 clavier, tactile ·
C11 téléphone · C12 thème par variables CSS · C13 onglet caché gardé dans le DOM · C14 un fichier sans
framework · C15 licence, maintenance.

| librairie | C1 | C2 | C3 | C4 | C5 | C6 | C7 | C8 | C11 | C12 | C13 | C14 | C15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **dockview 8.11.1** (cœur MIT) | oui | non (écart `theme.gap` seulement) | oui | oui, barre d'onglets de chaque côté | groupes de bord repliables gratuits ; bande « au survol » et bords « au glisser » payants | oui (`locked`, `disableDnd`) | oui | oui (popout + flottants, gratuits) | partiel | oui `--dv-*` | oui | 562 Ko | MIT + paquet payant depuis 08/2026 ; un mainteneur (≈ 94 %) ; ≈ 4,5 M/mois |
| **gridstack 14.1.1** (13.3.0 en service) | partiel (`cellHeight:'fill'`, pas de séparateurs) | oui | partiel (sous-grilles) | non | non | oui | oui | non | oui | partiel | oui | ≈ 70 Ko | MIT ; un mainteneur ; ≈ 4 M/mois ; pas de clavier |
| **dock-spawn-ts 4.5.5** | oui | non | oui | oui | **oui, gratuit** | oui | oui | flottants ; fenêtre sans retour | non | NV | oui | 133 Ko | MIT ; 148 étoiles ; ≈ 1 200/mois |
| **Lumino DockPanel 2.11** (Jupyter) | oui | non | oui | oui | non | partiel | à mapper | non | non | partiel | oui | ≈ 10 paquets | BSD-3 ; plusieurs mainteneurs |
| **Golden Layout 2.6.0** | oui | non | oui | oui | non | partiel | oui | popout | non | partiel | NV | NV | MIT ; dernière version 2022-09-26 |
| **Dockyard 0.2.0** | oui | non | oui | oui | oui | NV | oui | oui | NV | NV | oui | NV | MIT ; créé 09/2026, 11 étoiles |

Écartées : FlexLayout, rc-dock, react-mosaic, Allotment, react-grid-layout (React seulement — FlexLayout
a pourtant la bande gratuite) ; Smart UI, Ignite UI, Kendo, Syncfusion, DevExtreme, jQWidgets
(commerciales ou incompatibles AGPL) ; Split.js, split-panel de Web Awesome (séparateurs seuls) ;
jsPanel, WinBox (fenêtres flottantes) ; w2ui (six zones fixes) ; Muuri, Packery (grilles d'empilage) ;
PhosphorJS (archivé, devenu Lumino), wcDocker (jQuery, sans licence), Theia (un IDE entier), les forks
de Golden Layout et de dockview. Le concile a proposé `tui-dock` : **le paquet n'existe pas** (npm 404,
mesuré) — une invention, écartée.
« Glisser vers un bord → bande repliable » avec les seules API gratuites : intégré dans dock-spawn-ts ;
à construire dans dockview (groupes de bord créés cachés, montrés pendant un glisser) ; à la main
ailleurs.

##### Avis du concile du 2026-12-14 (six chapeaux, cinq agents : Albert ×3, ILaaS ×2 ; arbitre local en échec)

Les cinq chapeaux qui ont parlé choisissent **B** (le cœur gratuit de dockview pour toutes les pages,
avec une couche WAMA), aucun pour A, C, D, E ou F. ⚠ L'arbitre (`qwen3.8`, local) n'a pas répondu en
3 min : la synthèse ci-dessous est la mienne, faite des avis. ⚠ *L'unanimité n'est pas une mesure* :
le chapeau noir n'a pas contredit (il tient une pile pour des onglets et la migration pour
« triviale ») ; le chapeau vert a décrit une couche avec des API qui n'existent pas (`setSingleColumn`,
`allowedEdges`, `tab.weight`) — écartées.
Ce qui en reste, et qui tient : (1) **les gardes d'abord** — réécrire les lectures de `gridstackNode`
pour lire l'état de WAMA, quelle que soit l'option (tous les chapeaux) ; (2) un convertisseur
format WAMA ↔ arbre, essayé sur les dispositions réelles (13 réglages de 2 comptes, 3 avec épingles ou
piles, 1 agencement) ; (3) la parité fonctionnalité par fonctionnalité (table A), puis la bascule
réversible (`?layout=dock`) ; (4) deux questions de PRODUIT avant tout : garde-t-on une grille libre
à cases vides quelque part (sinon l'hybride C n'a pas de raison d'être), et le défilement par brique
convient-il (un essai de 30 min proposé, page longue, les deux moteurs côte à côte). ~~Et un point
à trancher : la pile de WAMA devient-elle des onglets, ou reste-t-elle une forme à part.~~ (déjà
tranché le 13-14/12, voir la correction plus haut).
**Décision de Fabien attendue.**

⚠ **Rouges du moteur ACTUEL relevés pendant la mesure** (en service, gridstack, sans la maquette ; les
mêmes ce matin à 9 h 13, trois depuis le 10/12) : `common.surface_layout` 8/10 (ouverture verrouillée,
« Par défaut »), `common.panel_layout` 22/24 (hauteur au contenu de l'assistant ; figé puis rechargé),
`common.centre_layout` 25/26 (l'autre onglet de l'anonymizer), `common.page_controls` 9/10 (« Figer »
referme le bandeau). Ils ne sont pas à ce chantier ; ils disent que la parité se mesurera contre une
base qui n'est pas toute verte.

**Fabien, 2026-12-15** : *« As-tu installé la librairie par la route de WAMA ? Ne peut-on pas faire une
interface de connexion entre ce que fait WAMA et les librairies ? […] si on doit à nouveau changer de
librairie plus tard, le problème va se reposer. […] un nouveau geste pourrait être ajouté au niveau de
l'interface et non de la librairie, nécessitant uniquement le câblage de la librairie à l'interface ? »*
— sur la pile : déjà décidée (ci-dessus) ; sur le défilement : *« sur une page de registre ou de file
d'attente, seule la zone des cards défilerait ? […] il faudrait scroller pour évacuer le titre et la
description de la page, puis scroller sur les cards dans leur propre conteneur. […] une page est une
brique UI imbriquée. Je n'ai jamais dit que je voulais que toutes les briques soient compactées dans
la page et qu'on doive scroller dans chaque brique. […] Je veux conserver le comportement et l'UI/UX
que l'on a aujourd'hui. Je ne veux aucune régression. »*
**Relu et acté** :
- **la route** : dockview est vendorisé par `tools/update_vendors.sh`, domicile des librairies du
  FRONT (gridstack, FullCalendar, abcjs y sont), version épinglée, licence jointe, consignée dans
  `LICENSING.md`. La route `library` (manifeste, `install_library`, `vendor_installer`) couvre pip et
  les dépôts des moteurs, aucune librairie du front : c'est la même route qu'eux, pas une dérive ;
- **le défilement — la référence est l'existant** : le centre défile d'UN bloc, chaque brique à la
  hauteur de son contenu ; une brique ne borne sa hauteur que si elle le DÉCLARE (seconde passe du
  14/12, « la hauteur d'une brique »). La maquette, qui pose toute la page dans la fenêtre (« sans
  défilement », mesuré plus haut), est une RÉGRESSION, pas un acquis. ⇒ **condition préalable à toute
  bascule** : prouver sur la maquette une disposition plus haute que la fenêtre, qui défile d'un bloc,
  briques à hauteur de contenu, la molette jamais capturée. Sans cette preuve, dockview n'est pas
  retenu ;
- **l'interface** : c'est la couche WAMA des avis du concile, et elle existe à moitié — les deux
  moteurs offrent déjà le même contrat (`create(opts)` → `build`, `frozen`, `putBack`, `add`…, le
  noyau des surfaces ne change que d'une ligne). Ce qui manque pour qu'un moteur ne soit qu'un
  CÂBLAGE : (1) un format gardé dans le vocabulaire de WAMA (placer à côté, superposer, imbriquer,
  réduire, épingler, retirer, ajouter, hauteur déclarée) au lieu des coordonnées de gridstack
  (`x/y/w/h`) ;
  (2) les gestes composés — clavier, historique, verrou, palette, « Par défaut », autre fenêtre —
  écrits UNE fois dans l'interface, sur quelques primitives que chaque moteur fournit (poser,
  déplacer, partager, superposer, réduire, dimensionner, lire l'arbre, figer) ; (3) les gardes qui
  lisent l'interface (les 16 lectures de `gridstackNode` à réécrire). Ce n'est pas un surcoût : c'est
  le travail que la bascule exige de toute façon (étapes 1 et 2 du concile), rangé au bon endroit. Et
  c'est la preuve de non-régression : les mêmes scénarios rejoués sur les deux moteurs. ⚠ Une limite
  : un geste qui demande une primitive que la librairie n'a pas (la bande d'une brique réduite)
  s'écrit encore côté moteur.
**Fabien, 2026-12-15, suite** : *« Ok pour ce que tu proposes. Mais si on fait l'interface, on a les 2
librairies utilisables. »* — ✅ acté : derrière l'interface, gridstack et dockview restent TOUS DEUX
des moteurs possibles, choisis par la déclaration de la page (la grille libre là où elle a du sens,
l'arbre de partages ailleurs) ; aucun geste ne s'écrit deux fois, seules les primitives de chaque
moteur. Prochain geste : l'essai du défilement d'un bloc sur la maquette dockview (condition
ci-dessus).
🔄 **Essai du 2026-12-15** (serveur jetable, compte de test, `transcriber.correct`, fenêtre 1400×800,
moteur actuel puis maquette ; `wama-dock-layout.js`, `fitPage`) — la disposition prend la hauteur
de ses briques (une colonne additionne, une ligne prend la plus haute ; hauteur déclarée, ou celle
du contenu pour `fit` et pour la colonne du volet, bornée à la moitié de la fenêtre comme la grille) :
- ⚠ **mesuré d'abord** : aujourd'hui ce n'est pas la FENÊTRE qui défile mais le CADRE du centre
  (`div.container`, 954 px de contenu pour 710 visibles) ; aucune brique n'a de défilement propre ;
- ✅ **la maquette défile de la même façon** : le même cadre (1 272 px pour 710), la molette posée
  sur une brique fait défiler le cadre (400 px), elle n'est pas capturée ;
- ❌ **restent** : (1) deux briques du volet montrent une barre de défilement pour 3-4 px (arrondis
  de l'en-tête et de l'écart) ; (2) tirer le bas d'une brique ne la règle pas encore (la frontière
  reprend sa place) ; (3) les hauteurs bougent de quelques px d'une mesure à l'autre — une boucle
  contenu → disposition à surveiller ; (4) hors défilement, deux écarts de la maquette déjà connus :
  les briques du volet posées en colonne étroite DANS le centre (182 px) au lieu du volet, et la pile
  rendue en onglets au lieu d'une brique imbriquée.
**Lecture** : le défilement d'un bloc ne bloque pas dockview — la librairie accepte une hauteur
plus grande que la fenêtre, et c'est notre couche qui la calcule. Les quatre restes sont du travail
de l'interface, pas des limites de la librairie.
✅ **Restes (1) à (3) corrigés le 2026-12-15** (Fabien : « Oui, vas-y » ; même essai rejoué, plus une
seconde mesure 2 s après, un rechargement, et une mesure 2,5 s après lui) :
- (1) **aucune brique ne déborde**, au chargement, après le geste et après rechargement. La place
  du titre et des bordures se MESURE (hauteur du groupe moins celle du corps) au lieu d'être
  devinée ; il faut 1 px de plus, parce que le corps a une hauteur fractionnaire (358,5 px). Un
  débordement qui reste une fois posé reçoit ses px : cette marge ne fait que croître et s'arrête
  à 12 px, donc rien n'oscille. Le contrôle passe après chaque calage, même quand la mesure n'a pas
  changé : un contenu chargé plus tard (les champs du document) débordait sans changer la mesure ;
- (2) **une hauteur tirée à la main tient** : on tire la frontière sous `actions` de 120 px, et la
  brique grandit de 119 px. Les briques au-dessous gardent leur hauteur et descendent, la page
  s'allonge d'autant, comme dans la grille. La brique réglée est celle dont le BAS touche la
  frontière au moment de la saisir : plus de devinette sur « le groupe qui a le plus bougé ».
  L'écart mesuré pendant le geste s'ajoute à la hauteur posée ; il est gardé avec la disposition
  et relu au rechargement ;
- (3) **les hauteurs ne dérivent plus** : deux mesures à 2-2,5 s d'écart sont identiques. Un calage
  égal au dernier posé, à 1 px près, n'est pas reposé, et le suivi du contenu ignore un écart
  ≤ 1 px : la boucle contenu → disposition est coupée ;
- en passant : après un rechargement, l'onglet caché de la pile (`transport`) se rangeait sous la
  disposition et allongeait le défilement de 84 px. Rien ne dépasse plus de la disposition
  (`overflow: clip`, `wama-dock-layout.css`) : le contenu qui défile vaut la disposition plus son
  en-tête (1 414 = 1 288 + 126).
⚠ **Écart qui reste** : au PREMIER chargement, le contenu arrive en plusieurs fois, et la marge
peut monter jusqu'à quelques px de vide sous une brique (365 contre 359 après rechargement).
⏳ **Reste (4)**, le travail de l'interface : les briques du volet dans le volet, et la pile en
brique imbriquée.
🔄 **L'interface, première marche : LIRE (2026-12-15)**. Ordre suivi : celui du concile, les gardes
d'abord.
- **Le module** : `wama-layout.js` (`WamaLayout`), chargé avant le moteur. Sur une surface, c'est
  `surface.html`. Sur une page d'app, c'est `base.html`, ou le chargement à la demande de
  `wama-panel-layout.js` (`data-interface-js`).
- **Le vocabulaire** porte les mots décidés :
  - `{brick}` : une brique ;
  - `{rows}` : des briques l'une sous l'autre ;
  - `{columns}` : des briques côte à côte ;
  - `{tabs, active}` : des briques superposées, une seule visible ;
  - `{nest}` : une brique imbriquée, toutes visibles, qui bouge d'un bloc ; c'est l'ancienne pile.
- **Les fonctions** sont pures :
  - `fromPlaces` et `fromDock` traduisent une grille et un arbre de dockview ;
  - `normalize` donne une forme unique ;
  - `prune` tire une zone d'un arbre ;
  - `same` et `show` comparent et affichent.
  - L'arbre de découpes d'une grille (`treeOf`) a quitté la maquette pour ce module : il n'a qu'un
    domicile.
- **La primitive « lire »** : chaque moteur se décrit par `describe()`, soit
  `{engine, frozen, zones: {centre, panel}, edges, away}`. La page se trouve par
  `WamaLayout.page()`, où chaque moteur s'enregistre (`adopt`).
  - Pour gridstack, la lecture part des places, des piles (`nest`) et des bords d'épinglage.
  - Pour dockview, elle part de son arbre ; la colonne du volet en est tirée.
- **Garde** : `tests_surfaces.LayoutInterfaceTest`, sous V8. Une grille et un arbre de dockview
  disposés pareil disent la même chose. Superposer n'est pas imbriquer. Les deux moteurs se décrivent
  et l'interface se charge avant eux. Contre-épreuves comprises : une brique déplacée, des onglets
  contre une brique imbriquée.
- **Mesure de parité** sur le témoin `transcriber.correct`, compte de test, même page, deux
  moteurs, sur un serveur jetable :

  | zone | grille | maquette |
  |---|---|---|
  | centre | `segments` | `rows(segments,tabs(timeline,transport),writing)` |
  | volet | `rows(writing,actions,document,speakers,proposals)` | `rows(actions,document,speakers,proposals)` |
  | bord bas | `nest(timeline,transport)` | — |

  Les écarts sont ceux du reste (4), nommés par la garde au lieu d'être vus à l'œil : la maquette
  ignore la disposition GARDÉE du compte (`writing` passé au volet, la pile épinglée en bas), elle
  rend la pile en onglets, et elle n'a pas de bords.
- **Prochaine marche** : le FORMAT. Les deux moteurs liront et écriront la disposition gardée par le
  vocabulaire ; le moteur dockview réalisera un `nest` et les bords. Ensuite, les lectures de
  `gridstackNode` des scénarios passeront à `describe()`. La parité deviendra alors un scénario
  nocturne : tant que la maquette n'est pas en service, il serait rouge par construction.
- **Rien de cassé**, mesuré sur un serveur jetable :
  - les scénarios de disposition du moteur en service donnent les mêmes résultats avant et après
    (`surface_layout` 8/10, `panel_layout` 22/24, `centre_layout` 25/26, `page_controls` 9/10),
    avec les mêmes gestes en échec ;
  - `SurfaceLayoutTest` était rouge depuis la maquette (`27f133bf6` : le noyau choisit son moteur) ;
    il est réaligné.

🔄 **L'interface d'agencement, deuxième marche : le FORMAT (2026-12-15)**. Fabien : « on termine
l'interface de bout en bout », puis gridstack sans aucune régression, puis dockview. **Le nom**
(Fabien, même jour : « le terme est plutôt agencement dans WAMA ») : l'**interface d'agencement**
(`WamaLayout`, `wama-layout.js` ; *layout* en anglais, la langue du code). Gridstack et dockview
en sont les **moteurs d'agencement**. Elle porte les deux natures que WAMA distingue déjà : la
disposition d'un compte et l'agencement nommé qu'on adopte (« Mon atelier › Agencements »).
- **Constat qui tranche le format** : la disposition gardée par compte (`surfaces.clean_layout` :
  places sur 12 colonnes — 48 depuis le 2026-12-20 —, `stacks`, `docked`, `removed`, `added`, `frozen`, `sized`) est DÉJÀ la
  forme de WAMA, pas celle de gridstack. Elle est lue par tout le serveur : agencements,
  « Par défaut », pages disposées (`volet.arranged_pages`), retrait et ajout de briques. Elle reste
  donc LA forme gardée. Aucune migration, aucun changement côté serveur.
- **Ce que le contrat ajoute** :
  - `fromStored(gardée, emplacements, zones)` rend la description de ce que le moteur montre à
    l'ouverture. Elle suit les règles du moteur : une pile reformée sur ses briques encore
    déclarées, une brique retirée absente, une place sans zone dans la grille ;
  - `toStored(description, tailles, gardée d'avant)` fait le chemin inverse, pour un moteur qui
    pense en arbre. Les colonnes se partagent les 12 au prorata des largeurs. Ce que le format ne
    sait pas garder est DIT (`flattened`) : des briques côte à côte dans la colonne du volet, une
    superposition ;
  - `fromColumn` : la colonne du volet se lit toujours l'une sous l'autre. Deux places gardées sur
    la même rangée, que la grille tasse, se lisaient « côte à côte ». C'est l'aller-retour sur les
    dispositions réelles qui l'a montré ;
  - le moteur gridstack rend ce qu'il garde (`kept()`). Sa description n'inclut plus les briques
    retirées, qui y figuraient : leur panneau caché gardait sa place.
- **Mesures** :
  - aller-retour `fromStored → toStored → fromStored` sur TOUTES les dispositions gardées en base,
    en lecture seule : 12 sur 12 inchangées, et 12 sur 12 acceptées par `clean_layout` ;
  - garde : `tests_surfaces.LayoutInterfaceTest`. Chaque règle a été neutralisée tour à tour (piles
    reformées, colonne du volet, retraits) : la lecture change à chaque fois ;
  - **passage sur toutes les pages**, compte de test, serveur jetable : les 328 routes nommées sans
    paramètre, 122 pages distinctes une fois les redirections comptées. Sur chacune, le moteur en
    service est monté sans rien enregistrer (`WamaPanelLayout.arrange()`). Puis la sonde compare
    ce qu'il montre (`describe`) à la lecture commune de ce qu'il garde (`fromStored(kept())`).
    Le premier passage a trouvé un écart sur les dix pages d'apps et sur « Mes partages » : une
    brique VIDE cachée garde sa place, et la brique du dessous est remontée sur la même rangée.
    Aucune découpe ne les séparait, et la lecture rendait « côte à côte ». Corrigé : de telles
    places se lisent l'une sous l'autre (`treeOf`), et les panneaux cachés passent en premier à
    rangée égale. Après correction, les 15 pages repassées, dont les dix apps, sont toutes à
    parité ;
  - ⚠ **hors disposition**, vu par le même passage : `/converter/`, le journal et le calendrier
    rendent 500. La colonne `converter_conversionjob.strip_metadata` (commit `73eaf2136`, autre
    session) n'est pas encore en base : la migration se joue à la relance ;
  - ⏳ **pas encore couvertes** : les pages d'administration (la constellation des utilisateurs),
    où le compte de test est renvoyé à l'accueil, et les pages qui prennent un paramètre (les
    scènes, les surfaces d'édition). Les surfaces ont leurs scénarios (`common.surface_layout`).
    Les pages du Lab (Cam Analyzer, Face Analyzer) ne chargent pas le module du volet : rien n'y
    est disposable aujourd'hui.
- ⚠ **À décider : la SUPERPOSITION n'a pas de forme gardée.** Gridstack ne sait pas montrer des
  onglets. Tant que rien n'est décidé, des onglets se gardent imbriqués, et `flattened` le dit.
  ↳ *(relevé du 2026-12-26 : décidé et livré le 21/12 (`3743f927d`, superposer en onglets).)*
- ✅ **Troisième marche, même jour : les GESTES par leur nom, et les scénarios par l'interface.**
  - Le CONTRAT d'un moteur est écrit (`WamaLayout.CONTRACT`) : monter, lire (`describe` ; `kept`,
    ce qu'il garde ; `places`, les places montrées), figer, revenir au défaut, la palette, et les
    gestes `move` (placer, changer de zone, retailler), `nest` / `unnest`, `pin`, `remove`. Ce
    sont les fonctions mêmes que le glisser et les menus des titres appellent (aucun chemin à
    part). `missing(moteur)` dit ce qu'il manque : la garde exige tout du moteur gridstack, et
    liste les manques de la maquette dockview (`DOCK_GAPS`, ne peut que baisser).
  - Les scénarios ne lisent PLUS gridstack (`ui_smoke_surfaces`) : places, ordre de la colonne,
    rangées de la grille, hauteurs, gestes passent par l'interface ; les captures repèrent un
    panneau par `data-panel` (posé par WAMA). Le scénario de disposition exige en plus la PARITÉ
    (`describe` = `fromStored(kept)`) à l'ouverture, au rechargement et après « Par défaut ».
  - **Mesure, aucune régression** : les 13 scénarios des surfaces, version de HEAD puis version
    réécrite, sur le même serveur jetable — verdicts identiques un à un (le suivi de l'axe, 80/81
    puis 81/81, un geste de temps du média sans rapport). Les rouges présents des deux côtés
    l'étaient déjà dans les passages nocturnes du 14/12 et du 15/12 au matin : `surface_layout`
    (ouverture et « Par défaut » contre la disposition déclarée), `panel_layout` (le cadenas
    introuvable au lancement isolé ; la nuit : hauteur de l'assistant), `centre_layout` (l'autre
    onglet de domaine), `page_controls` (« Figer » referme le bandeau), `direct_tab` (la
    migration du converter non jouée). Ils sont le premier travail de la campagne gridstack.
  - ✅ **Campagne gridstack, premier passage (même jour)** : trois de ces rouges étaient des
    SCÉNARIOS en retard sur WAMA, pas des défauts de page — la brique « versions » (historique de
    la card) se retire faute de contenu sur le témoin, et l'ouverture la cherchait encore (comparée
    désormais aux seuls panneaux montrés, la parité tenant les places des cachés) ; une
    disposition égale au défaut n'est plus gardée depuis le 2026-12-06 (`volet.keep_layout`), et
    « Figer » attendait une disposition gardée ; le domaine se choisit au-dessus de la page depuis
    le 2026-11-12 (une adresse par domaine, `navigation.domain_links`), et le centre cherchait
    encore des onglets (le domaine retenu du compte est rendu en sortie). Mesure : 11 scénarios
    sur 13 verts ; `panel_layout` et `direct_tab` attendent la relance de WAMA (le journal et
    l'onglet Direct répondent 500 tant que la migration du converter n'est pas jouée).
  - ✅ **Après la relance (même soir) : 13 sur 13.** `direct_tab` vert ; `panel_layout` 24/24
    après deux réalignements de plus : une brique du volet suit son contenu JUSQU'À la moitié de la
    fenêtre depuis le 2026-11-18 (`PANEL_FIT_SHARE`, exposé par le moteur), l'assistant du journal
    y est déjà et y reste en grandissant — le geste vérifie désormais aussi cette limite, que rien
    ne gardait ; « figé puis rechargé » suit la règle du défaut non gardé.
  - **Pages admin et scènes** (passage en administrateur, le niveau prêté au compte de test puis
    rendu) : 330 adresses, 89 pages disposables, PARITÉ sur toutes, aucune erreur de page. La
    constellation des utilisateurs, celles des licences et des modèles sont des pages pleine
    fenêtre sans briques disposables : rien à y perdre. Scènes des licences et des modèles vertes.
    ⚠ Hors agencement, déjà rouge la nuit du 15/12 : `accounts.constellation.ui` — la scène
    affiche 12 personnes quand ses données en portent 36 (comptes de test : 23 pour 47).
  - Restent écrits pour gridstack, à reprendre avec dockview : quelques constats VISUELS du
    scénario de disposition (poignées `.ui-resizable-handle`, classe `grid-stack-static`).
    ⚠ *Complété le 2026-12-16 (relecteur neuf de la revérification) : ce n'est pas tout.*
    `ui_smoke_surfaces.py` porte encore **25** sélecteurs `.grid-stack…` — un panneau visé par
    `.grid-stack-item[data-panel=…]` (le `data-panel` est de WAMA, la classe de gridstack), une
    zone par `.grid-stack` — et `_fit_gesture` lit `WamaBrickLayout.cellHeight` et
    `panelFitShare` pour recalculer la borne de `panelFitRows`. Les lectures de PLACES passent
    bien par l'interface ; le CIBLAGE des éléments, non. À ramener à `[data-panel]` et à une
    lecture de l'interface avant dockview. De même `NARROW` (`WamaBrickLayout.narrow`, lu par la
    palette et `wama-page-controls.js`) et `PANEL_FIT_SHARE` vivent encore dans le moteur (la
    maquette dockview a sa propre copie, antérieure).
    ✅ *Soldé pour `PANEL_FIT_SHARE` le 2026-12-19* : la borne vit dans l'interface
    (`WamaLayout.fitLimit`, `USEFUL_SHARE`) et suit la nature de hauteur de la brique (bloc
    « 2026-12-19 » en fin de section) ; les deux moteurs la lisent, `_fit_gesture` aussi
    (`WamaLayout.page().bricks()`). Restent `NARROW` et le ciblage `.grid-stack…`.
- **Proposé par Fabien le même jour, à faire après la campagne gridstack** : deux réglages
  déclarés par brique, `removable` (peut être retirée) et `movable` (peut être réagencée), « oui »
  par défaut, que l'interface fait respecter quel que soit le moteur — à côté de `dockable`, qui
  existe. Pour le CADRE de la page (en-tête, volets, centre, pied — pas des briques aujourd'hui),
  proposition plus directe qu'en faire des briques verrouillées : un réglage de cadre déclaré par
  la page ou l'app (quelles zones fixes elle garde ; toutes par défaut), « aucune » pour une app
  publiée (`ROADMAP §18.3`), dont les briques des volets se placent alors dans son agencement. À
  rediscuter.
- ✅ **Les BORDS d'épinglage dans le commun (2026-12-15, quatrième marche, accord de Fabien :
  « commence par les bords et déroule »)** : le cadre fixe, les lignes de panneaux de chaque bord,
  la poignée qui retaille une ligne, le menu de l'épingle et les fonctions `Docks` vivent dans
  l'interface (`WamaLayout.edges(host)`, `WamaLayout.docks`), et la lecture des bords en
  vocabulaire est UNE (`edgeNodes`, prise par `fromStored` et par `describe` du moteur). Un moteur
  ne fournit que : sortir un panneau de sa zone (`lift`), l'y remettre (`land`), la taille d'une
  case et ses bornes (`span`), « plusieurs colonnes ? » (`wide`). Le glisser vers les bords reste
  au moteur pour l'instant : il vise aussi le titre d'un panneau de la page (empiler), il partira
  avec le cadre de la brique imbriquée. Mesuré : tests des surfaces et du volet, 302 verts et les
  trois mêmes rouges étrangers ; scénarios de disposition, `surface_stack` 22/22 (épingler, à
  côté, retailler une ligne, désépingler).
- ✅ **Le GLISSER vers les bords et la brique IMBRIQUÉE dans le commun (2026-12-15, cinquième
  marche)** : les repères (bandes des bords, rectangle visé, étiquette), la cible visée (un bord,
  empiler au centre d'un panneau épinglé ou sur le titre d'un panneau de la page, à côté sur ses
  bords), le lâcher, le glisser d'un panneau épinglé et celui d'une brique de la palette
  (`dragIn`) vivent dans `WamaLayout.edges` ; la liste d'une pile, son ordre, ses poids
  (`scaleWeights`), sa tête que l'épinglage suit, empiler, monter, détacher, tout défaire, dans
  `WamaLayout.nests(host)` — avec `groupOf` (la pile d'une brique, que dockview lit aussi, sa
  boucle propre retirée) et `cleanStacks` (les piles gardées ramenées aux briques de la page).
  Le moteur gridstack ne fournit plus que : les titres de ses panneaux, la case sous le pointeur,
  poser à une case, retirer un panneau de sa zone (`take`), y poser une brique seule (`putSolo`)
  ou une pile (`buildShell`) ; il mène son propre glisser et le passe aux bords
  (`startDrop`/`moveDrop`/`endDrop`). Une garde joue la pile sur un faux moteur en V8
  (`LayoutInterfaceTest.test_a_nest_is_made_by_the_interface_and_put_down_by_the_engine`),
  contre-épreuve faite (épinglage qui ne suit pas la tête, poids non ramenés, pile qui bouge
  figée : rouge chacun). Mesuré : tests des surfaces et du volet, 306, les trois mêmes rouges
  étrangers ; scénarios de disposition sur serveur jetable, machine chargée (charge ~38) :
  les 13 scénarios verts (`surface_stack` 22/22, `panel_layout` 24/24, `centre_layout` 26/26,
  `axis_follow` 81/81, `panel_fit` 13/13…) ; sous la charge, des rouges passagers qui changeaient
  de geste d'un passage à l'autre, rejoués seuls jusqu'au vert.
- ✅ **Les AUTRES FENÊTRES dans le commun (2026-12-15, sixième marche)** : ouvrir un panneau
  dans une autre fenêtre, l'y garder (les gestes rejoués sur la page, l'élément retrouvé par son
  identifiant), le rendre à sa place à la fermeture — `WamaLayout.windows(host)` —, et la fenêtre
  elle-même (`WamaLayout.popup`, que la palette des briques prend aussi). Le moteur ne fournit que
  sortir le panneau de sa zone (`lift`) et l'y remettre (`bringBack`). Avec cette marche, tout ce
  qui ne dépend pas de la grille est dans l'interface : un second moteur n'écrit que son
  placement.
- ✅ **Les réglages RETIRABLE et DÉPLAÇABLE par brique (2026-12-16, septième marche)** : déclarés
  au registre (`surfaces.UIBrick.removable`, `movable`), oui par défaut ; un emplacement envoyé à
  la page porte ce que sa brique REFUSE (`surfaces.brick_limits`, pris par `BrickSlot` et
  `volet.PanelSlot`). La règle des gestes est UNE, dans l'interface (`WamaLayout.GATES`,
  `allows`) : retirer demande `removable` ; placer, retailler, imbriquer (la brique comme le
  panneau qui la reçoit), désimbriquer, épingler, ouvrir dans une autre fenêtre demandent
  `movable`. `adopt` fait passer les gestes nommés de tout moteur par elle ; le moteur gridstack
  la lit pour ce qu'il MONTRE (la croix, les outils de pile, l'épingle, `noMove`/`noResize`, les
  titres où l'on imbrique). La disposition gardée s'y plie aussi (`clean_layout` : une brique fixe
  garde sa place déclarée, n'entre dans aucune pile, ne s'épingle pas ; non retirable, elle reste).
  Aucune brique ne refuse quoi que ce soit aujourd'hui : en-tête, volets, centre et pied gardent
  les deux, comme décidé. Gardes : `LayoutInterfaceTest` (faux moteur en V8, et la disposition
  gardée), contre-épreuve faite (règle retirée d'`adopt`, `brick_limits` muet, places gardées :
  rouge chacun). Restait ouvert `dockable`, dans le module JS de la brique : ✅ au registre depuis le
  2026-12-24. Reste : une brique fixe peut encore
  être écartée par la grille quand on pose un autre panneau à sa place (`noMove` ne l'ancre pas,
  `locked` le ferait) — à trancher avec le « cadre ».
  - **Revérification du même jour (relecteur au contexte neuf)**, quatre écarts de ma main,
    ramenés : le menu « Empiler » proposait TOUT panneau montré, y compris une brique fixe, et
    une brique fixe dans une pile gardait monter / descendre / détacher (deux chemins pour un
    même geste, l'un gardé, l'autre non) ; la liste de la maquette dockview ne portait pas les
    deux réglages, donc la règle n'y voyait rien — chaque moteur les recopiait, ils s'écrivent
    désormais une fois (`WamaLayout.limitsOf`) ; `fromStored` recopiait la règle des piles de
    `cleanStacks` et l'appelle ; une brique AJOUTÉE non retirable sortait quand même
    (`surfaces._clean_added`). Le test de la disposition gardée ne nomme plus d'app (il prend
    une surface du registre). Et `quietly`, trois fois écrit dans le moteur, une fois.
- ⏳ **Ce qui reste pour un contrat complet** :
  - le « cadre » d'une app publiée (à rediscuter), puis dockview sous les mêmes scénarios
    (`DOCK_GAPS` à vider ; ses gestes nommés passent déjà par la règle des briques, que sa liste
    nourrit par `limitsOf`) — avant lui, ramener le CIBLAGE des scénarios et `NARROW` /
    `PANEL_FIT_SHARE` hors du moteur (troisième marche, « Restent écrits pour gridstack ») ;
    ↳ *(relevé du 2026-12-26 : le cadre déclaré par la page est livré le 24/12 (`62865be53`).)*
  - les pages admin et à paramètre dans le passage, en scénario nocturne ;
  - le mot « agencement » sert deux fois (l'interface d'agencement d'une page, la « loi
    d'agencement » des cards, `WAMA_CONCEPTS`), comme « imbriquée » / « imbrication » : une
    ligne à `WAMA_CONCEPTS` lèverait l'ambiguïté (remarque du relecteur, non faite) ;
  - ⏳ **une disposition qui dit une GÉOMÉTRIE PHYSIQUE — à poser AVANT de choisir dockview**
    (réflexion de Fabien, 2026-12-17, sur le cam_analyzer). Les quatre vidéos du cam_analyzer
    sont rangées en croix autour de la navette, selon le point de vue de chaque caméra
    (avant en haut, gauche et droite sur les côtés, arrière en bas — grille CSS figée,
    `cam_analyzer/index.html`, `camera-grid-wrapper`). Pour un autre montage de caméras, cette
    liberté de placer chaque fenêtre là où était sa caméra doit rester. Dans gridstack, c'est une
    place `x/y/w/h` par emplacement (`BrickSlot`), déplaçable et gardée par compte. Dockview ne
    range que par découpes et onglets imbriqués : la croix s'y écrit (une rangée « gauche |
    colonne avant/centre/arrière | droite »), mais un placement libre non. Sa maquette n'offre
    pas encore `places` ni `move` (`DOCK_GAPS`). Ce cas est à mettre au banc des scénarios du
    passage. Il suppose aussi que le lecteur du cam_analyzer devienne la brique vidéo commune
    (`video_view`) avec des OPTIONS (calque de dessin de l'app, dépôt par caméra, plein écran
    — ce qu'a le lecteur du face_analyzer). Les quatre vues suivraient l'axe partagé, la seule
    horloge. Aujourd'hui il y a trois lecteurs : `video_view`, `face_analyzer_player`,
    `cam_analyzer_player`.
- ⏳ **La FILE de cards — restes rattachés ici le 2026-12-16** (Fabien : *« ce qui reste doit
  rejoindre les consignations liées à l'interface d'agencement »*). Le détail vit à
  `CARD_DESIGN §4` (mosaïque × lot) et `§11.5` (loi de la pile), livrés le 2026-12-10
  (`5ca46d97a`, revérifié `90487a044`) ; restent :
  - **pile × mosaïque** — l'idée de Fabien : un nombre maximal de cards dans la largeur, qui
    définit le chevauchement autour de la card en focus ; d'ici là la pile s'applique en mosaïque
    et y rend mal (tuiles coupées, le décalage des cards d'un lot ouvert y garde son espace) ;
  - **le rendu de la pile en ligne à faire juger par Fabien** sur ses cards (vu seulement sur les
    cards témoins du transcriber) : les ratios `--wama-pile-share` .35 / `--wama-pile-decay` .6,
    et moins de voisines lisibles que choisi sur un écran trop bas pour leurs noms ;
  - **Maj+M hors musique** (question à Fabien) : le bouton du métronome se masque hors musique
    (`WamaMetronome.offered`), le raccourci le lance sur tout axe — mais une brique « Métronome »
    posée sur une page reste visible hors musique, et le raccourci y sert ;
  - les **agencements nommés** (presets) : chantier ouvert en `WAMA_COLLABORATION §4.8`.
- **Combiner deux librairies** (question de Fabien) : pas geste par geste sur une même zone. Deux
  librairies tiendraient chacune leur propre modèle des mêmes éléments du DOM et se
  contrediraient. Une par zone serait possible techniquement, puisque le contrat décrit chaque
  zone à part. Mais passer une brique d'une zone à l'autre traverserait deux librairies : il
  faudrait l'écrire nous-mêmes. Deux comportements cohabiteraient sur une page, contre
  l'homogénéité (philosophie, point 2), pour deux poids chargés. La combinaison saine est celle
  du contrat : la librairie place, WAMA fait le reste (bords, imbrication, fenêtres, palette),
  une fois pour tous les moteurs. Un moteur par page.

**2026-12-19 — décisions de Fabien, et la HAUTEUR PAR NATURE livrée (B17).**
- **gridstack gardé, dockview en attente (pas retiré)**. Le cam_analyzer a besoin d'une grille libre
  pour ses vues caméra (ci-dessus, « géométrie physique »). Ce qui manquait à gridstack s'y
  AJOUTE par l'interface : le **magnétisme**. Deux briques juxtaposées suivent la frontière qu'on
  déplace ; s'il y a un espace entre elles, seul le bord tiré bouge. Il remplace « aucun espace
  vide » (B13) par des frontières JOINTES : réduire une brique étend sa voisine jointe, lâcher sur
  une frontière jointe insère entre les deux.
- **Ordre du chantier** (validé) :
  1. la hauteur par nature (ci-dessous) ;
  2. les frontières jointes et la réduction en bande ;
  3. superposer en onglets (✅ 2026-12-21, bloc « Marche 3 » en fin de section) ;
  4. les volets en briques composées, épinglables à tout bord par le cadre existant (sous le
     centre, leurs sections côte à côte, comme Ableton) ; la bande remplace le repli ;
  5. le cadre d'une app publiée (en-tête et pied masqués, déclaré par la page — la page entière
     n'est pas une brique) — ✅ 2026-12-24, bloc « Marche 5 » en fin de section ;
  6. la card composée (après les décisions attendues de `CARD_DESIGN §11.8`) et les restes de la
     file ;
  7. le Lab : Face Analyzer, puis Cam Analyzer (vues caméra = `video_view`, qui remplit sa place).

  **Fabien y tient** : une brique trop étroite se réduit à son seul onglet, comme le volet des
  plugins d'Ableton.
- **Les briques imbriquées, confrontées au code** (question de Fabien) :
  - **au registre**, l'imbrication est faite et sans limite de profondeur. `UIBrick.contains` est
    ordonné ; `walk` / `contained` (`surfaces.py`) parcourent en profondeur, sans doublon ni
    cycle. Deux briques composées l'emploient aujourd'hui (`item_preview`, `media_viewer`, qui
    contiennent `media_transport`) ;
  - **à l'agencement**, la brique imbriquée faite par un geste (l'ancienne « pile »,
    `WamaLayout.nests`) n'a qu'UN niveau. `cleanStacks` met une brique dans une seule pile, et
    `join` CONCATÈNE deux piles au lieu d'en mettre une dans l'autre (`wama-layout.js`). Le
    vocabulaire de l'interface (`{nest: [id…]}`) ne contient que des briques.
  - **Reste** : une brique composée dans une autre par un geste, à poser avec les volets en
    briques composées (marche 4 de l'ordre ci-dessus).
- **✅ La hauteur par nature (B17) — livrée le 2026-12-19.** Deux défauts relevés par Fabien :
  - les réglages de l'assistant (accueil) défilaient dans leur brique au lieu du volet ;
  - après « Modifier » puis « Figer », il fallait recharger la page pour retrouver les hauteurs.

  Reproduits au navigateur, ils avaient une seule cause : la borne du 2026-11-18
  (`PANEL_FIT_SHARE`, la moitié de la fenêtre) valait pour TOUTE brique du volet. Mesuré figé
  sur `/transcriber/` : réglages 446 px pour 677 de contenu, assistant 446 pour 568.
  - **Ce qui change** :
    - chaque brique DÉCLARE sa nature au registre, `UIBrick.height` (`surfaces.BRICK_HEIGHTS`) :
      - `content` (défaut) : à la hauteur de son contenu, sans borne ;
      - `fill` : remplit sa place — `image_boxes`, `html_preview`, `source_view`,
        `media_timeline`, `video_view`, `timeseries_chart`, `item_preview`, `media_viewer`,
        `constellation` ;
      - `scroll` : suit son contenu jusqu'à sa taille utile, puis défile — `object_list`,
        `text_sections`, `card_versions` et `card_history` (ex-`revision_history` et
        ex-`surface_actions`, renommées le 2026-12-21), `segment_list`, `score_view`, `text_proposals`,
        `queue` ;
    - l'emplacement porte cette nature (`brick_height`, dans `BrickSlot` et `PanelSlot`) ;
    - la règle vit dans l'INTERFACE (`WamaLayout.fitLimit`, `heightOf`, `USEFUL_SHARE`) : dans le
      volet, une `content` s'y déroule entière, une `fill` ou une `scroll` s'arrête à sa taille
      utile (la borne du 18/11, désormais par nature) ;
    - les deux moteurs la lisent, et `limitsOf` dit la nature dans la liste de chaque moteur ;
    - au centre d'une page d'app, `PanelSlot.fit` se lit de la nature : `CENTRE_BRICKS` ne la
      déclare plus une seconde fois.
  - **Ce qui ne change pas encore** : au centre d'une SURFACE, une brique garde sa hauteur
    déclarée quelle que soit sa nature. Faire suivre la nature au centre (`fill` qui remplit,
    deux seuils, molette jamais capturée) est la suite de B17, à mesurer avant.
    ↳ *(relevé du 2026-12-26 : au centre, la hauteur déclarée est un PLANCHER depuis le 20/12
    (`8d51f718e`, `2638e639a`, `WamaLayout.floorOf`).)*
  - ✅ **« Paramètres de l'assistant » défile toujours en elle-même** (Fabien, 2026-12-23) : la règle
    tient sur l'accueil (compte de test : 1 610 px, rien de masqué) ; la brique de son compte porte
    une hauteur RÉGLÉE À LA MAIN, gardée la veille de cette livraison (`sized`), et une hauteur choisie
    l'emporte sur la nature. Il manquait le geste qui la rend : un **double-clic sur la poignée** du
    panneau, disposition modifiable (`releaseHeight` ; `resize(id, {h: 'content'})`). Mesuré sur
    l'accueil : réglée à 230 px, 1 376 px masqués ; après le double-clic, 1 610 px, rien de masqué. La
    disposition gardée du compte n'a pas été touchée.
  - **Mesuré** :
    - sur `/transcriber/` et `/` (compte de test), plus aucun corps de brique du volet ne
      défile, ouvert ou figé ; seul le fil de l'assistant garde son propre défilement, comme
      avant le cadenas ;
    - `panel_layout` 25/25, avec un geste neuf `_freeze_gesture` (modifier puis figer = les
      hauteurs de l'ouverture) ; `centre_layout` 26/26 ; `panel_fit` 13/13 (aucun panneau qui
      s'emballe) ;
    - contre-épreuves ROUGES : l'ancienne borne fait rougir le geste (« défilent
      ['assistant'] ») et le cas V8 de `fitLimit` ; un emplacement sans nature fait rougir la
      garde du registre.
- **✅ Les frontières jointes — le MAGNÉTISME (marche 2, première moitié) — livré le 2026-12-19.**
  - **La règle** vit dans l'INTERFACE, pure : `WamaLayout.joints(places, id, avant, après, opts)`
    et `joinedBy`. Une voisine JOINTE au bord tiré (bout à bout, et se recouvrant sur l'autre axe)
    le suit, et son bord opposé ne bouge pas. Une voisine séparée par un espace ne bouge pas. Une
    voisine garde au moins une colonne ; une brique que l'interface dit fixe (`allows(…, 'move')`)
    ne se retaille pas, et le bord tiré s'arrête contre elle (s'en éloigner reste libre).
  - **Le moteur gridstack l'applique pendant le geste** : sur les places prises au début du
    retaillage (`resizestart`), dans la LARGEUR seulement (bords e/w). En hauteur, gridstack fait
    déjà descendre et remonter les briques (`float: false`), et une brique qui suit son contenu
    n'a pas de hauteur à partager. dockview n'en a pas besoin : ses frontières sont jointes par
    construction.
  - **Mesuré au navigateur** (anonymizer, file et card d'entrée côte à côte, bord tiré à la
    souris) : élargie de 2 colonnes, la card passe de x=6 w=6 à x=8 w=4 ; rétrécie de 3, à x=5 w=7 ;
    écartées d'une colonne, seule la file bouge. **Contre-épreuve, moteur de HEAD** : élargie, la
    card est poussée SOUS la file (y=8) ; rétrécie, un trou reste.
  - **Gardes** : cas V8 `LayoutInterfaceTest.test_a_joined_neighbour_follows_the_border_one_drags_and_a_gap_keeps_it_still`
    (suivre, s'arrêter à une colonne, l'espace, la brique fixe, le bord gauche, les bords bornés,
    l'appel du moteur) ; geste `_joint_gesture` du scénario `centre_layout`, 32/32 (anonymizer,
    avatarizer). Contre-épreuves ROUGES : sans le suivi, le cas V8 ; avec le moteur de HEAD, les
    deux gestes de frontière jointe dans les deux apps (28/32).
  - **Reste de la marche 2** : la réduction en bande (la hauteur d'abord — ✅ le soir même,
    ci-dessous), puis lâcher sur une frontière jointe insère entre les deux.
- **Avis du concile du 2026-12-19 sur la HAUTEUR des briques** (forme `review`, 4 agents : dev,
  critique, ideas, methodology ; couloirs `albert:gemma-4-31b-it`, `ilaas:gemma-4-31b`,
  `ilaas:qwen-3.8-27b`, `albert:deepseek-v4-flash-0731` ; arbitre `albert:gpt-oss-120b`, qui n'a
  pas siégé ; aucun agent en échec. Deux avis coupés en fin de réponse : ideas, methodology).
  Question : le classement des 33 briques, et les règles du centre (A la nature telle quelle,
  B au centre une `scroll` suit son contenu et la page défile, C la nature lue du contenant).
  - **Le centre : C, unanimité des deux avis les mieux classés.** ideas (classé 1ᵉʳ par tous les
    relecteurs) et methodology : *la nature est une déclaration lue face au CONTENANT*. Dans un
    contenant BORNÉ (volet, panneau épinglé, pile, brique parente, hauteur réglée à la main), une
    `scroll` s'arrête à sa taille utile et défile. Dans un contenant qui défile lui-même (la page,
    la grille du centre), elle suit son contenu, et c'est la page qui défile. B est le cas
    particulier de C pour la page simple ; dev et critique ont choisi B, l'arbitre retient C. Les
    deux seuils : minimum → bande partout ; utile → défilement seulement dans un contenant borné.
    La molette : au centre il n'y a plus qu'un niveau de défilement, donc rien à capturer.
    Confronté au code : C généralise exactement ce que fait déjà `fitLimit` (borne au volet
    seul, `zone !== 'panel'` → `Infinity`) — le moteur dit la borne, la brique ne la connaît pas.
  - **Le classement** : l'arbitre ne retient qu'un déplacement, `assistant_panel` → `scroll`
    (dev, ideas, methodology). **Réfuté par la mesure** : cette brique est l'avatar et le
    mini-chat (`surfaces.py:2180`), dont le FIL défile déjà en lui-même (180 px). Classée
    `scroll`, elle serait bornée à la moitié de la fenêtre dans le volet, et son corps défilerait —
    le défaut relevé par Fabien, que la contre-épreuve du jour a fait rougir (« défilent
    ['assistant'] »). Un élément qui défile PAR CONCEPTION dans une brique (fil, partition qui
    suit la lecture) n'est pas la nature de la brique. Le reste du classement tient (nombres
    vérifiés : 9 `fill`, 7 `scroll`).
  - **Réserves à tenir** : la liste FERMÉE de ce qui borne un contenant ; une hauteur de repli pour
    une `fill` posée dans un contenant illimité ; une file très longue qui allonge la page (aucune
    mesure du coût de rendu). L'arbitre propose un drapeau `owns_scroll` : rien ne l'exige
    aujourd'hui (le défilement propre d'un fil vit DANS la brique, pas à sa place).
  - ~~Décision de Fabien attendue~~ → **décidé le 2026-12-19** : C pour le centre, dans la VOIE 1
    ci-dessous ; `assistant_panel` reste en `content`.
- **✅ B17 au centre, voie 1 — livré le 2026-12-19.** Mesuré d'abord : 57 briques au centre des
  surfaces, dont 25 `scroll` ; appliquée à la lettre, C en ferait suivre leur contenu à 15 qui ont
  quelque chose dessous — la liste des segments du transcriber au-dessus de la frise et du
  transport, les deux partitions du composer de part et d'autre du transport, les listes de
  l'anonymizer, la partition du reader, le texte du writer. **Décision de Fabien** (voie 1) : la
  hauteur que la PAGE donne à une brique est une hauteur CHOISIE, qui tient comme une hauteur réglée
  à la main.
  - **La règle** vit dans l'interface, pure : `WamaLayout.follows(slot, zone, choisie)` — `choisie`
    vaut `hand`, `page` ou rien. Réglée à la main : tient partout. Au volet : suit son contenu
    (bornée par `fitLimit`). Au centre :
    - une `fill` remplit sa place ;
    - ce que la page déclare à la hauteur de son contenu le suit (`fit` : la card, la progression,
      la barre d'une page d'app) ;
    - la hauteur que la page donne à toute autre tient : une `scroll` y défile en elle ;
    - sans hauteur choisie (ajoutée depuis la palette, venue du volet), une `content` ou une
      `scroll` suit son contenu, et c'est la page qui défile.
  - **Le moteur gridstack** demande la règle (`followsContent` → `Layout.follows`), et sa seule
    borne au centre est la hauteur d'une disposition (`maxRows`, que le serveur valide). Une
    hauteur réglée à la main se garde désormais au centre aussi (`sized`, `clean_layout`) : la
    poignée, si la HAUTEUR a changé (élargir ne fige rien), et un geste qui donne une hauteur.
  - **Le magnétisme au choix** (décision de Fabien) : Maj tenue pendant le retaillage décolle la
    frontière (`WamaLayout.DETACH_KEY`) ; une voisine qui suivait déjà reprend sa place.
  - **Défaut trouvé et corrigé** : gridstack ne garde qu'UN gestionnaire par événement de geste
    (`resizestart`, `resize`, `resizestop`, `drag*` ; gridstack 13.3, `_gsEventHandler[nom] =
    rappel`). Un second `on` remplaçait le premier sans rien dire : le magnétisme du matin avait
    retiré à la grille l'annonce de fin de retaillage aux briques (`emit('resize')`), et le volet
    l'avait perdue depuis le 2026-11-18. Tout geste passe maintenant par une liste qui les appelle
    tous (`onGesture`).
  - **Mesuré** (5 surfaces témoins, moteur de HEAD contre le neuf, figé puis ouvert) : aucune
    brique `scroll` ne change de hauteur. Scénarios : `centre_layout` 34/34, avec deux gestes neufs
    (Maj tenue, dans l'anonymizer et l'avatarizer) ; `surface_layout` 10/10 ; `surface_stack`,
    `panel_layout` 25/25, `panel_fit` 13/13.
  - **Contre-épreuves** : avec le moteur de HEAD, les deux gestes Maj rougissent (la card suit
    quand même). Une première écriture faisait suivre leur contenu à TOUTES les `content` du
    centre : la brique Actions passait de 5 à 4 rangées, puis, épinglée, donnait sa hauteur à la
    rangée (184 px au lieu de 230) et écrasait la pile voisine à 48 px (`surface_stack` rouge,
    mesuré). Ce n'était pas la voie 1 : retirée.
  - **Gardes** : V8 `test_in_the_centre_a_scroll_brick_holds_the_height_someone_chose_and_follows_its_content_otherwise`
    (la table de la règle) ; `test_a_joined_neighbour_follows…` étendu (Maj, liste des gestes) ;
    `test_a_place_in_the_panel_column_is_kept_with_its_zone` (`sized` au centre).
  - **Restes** :
    - une rangée ÉPINGLÉE garde la règle d'avant (`slot.fit`). Elle prend la hauteur de son
      premier panneau, et une pile posée à côté d'un panneau bas y est écrasée : à 60 px avec
      HEAD, juste au-dessus du seuil. C'est le seuil minimum → bande (marche 2) qui le tiendra
      (✅ le soir même, ci-dessous : la brique écrasée y montre son titre) ;
    - le transport du composer déclare 3 rangées et en cache 24 à 29 px (mesuré, inchangé). Une
      page ne peut pas encore déclarer qu'une brique de SURFACE suit son contenu : la déclaration
      d'emplacement passerait par le générateur des jumelles (`surfaces_gen._slot`) ;
    - le moteur dockview (en attente) lit encore `slot.fit || zone === 'panel'`.
- **✅ RÉDUIRE EN BANDE, la hauteur (marche 2) — livré le 2026-12-19.** Ordre gardé par Fabien
  (« on garde l'ordre prévu, déroule la bande »), la hauteur d'abord comme prévu ci-dessus.
  - **Mesuré d'abord** : sur les 8 surfaces témoins, ouvertes et figées, aucune brique déclarée
    n'a moins d'un corps de rangée (le transport, à deux rangées : 46 px de corps, le plus bas).
    Dans `check_surface_nests`, la pile posée à côté d'un panneau épinglé bas gardait 16 à 28 px de
    corps illisible (48 et 61 px de brique).
  - **La règle** vit dans l'interface, pure : `WamaLayout.reduces(hauteur, rangée, suit)` et
    `bandsOf(pile, hauteur, rangée, suit)`. Le minimum (`BAND_BELOW`, une rangée et demie) passe
    entre une place d'UNE rangée (la place du titre seul) et une place de DEUX (le titre et une
    rangée de corps). Une brique qui suit son contenu n'est jamais réduite : sa hauteur est son
    contenu (la barre d'une file tient sur une rangée). Dans une pile, chaque brique est jugée sur
    la part que son poids RECEVRAIT, jamais sur sa taille du moment, que la réduction change.
  - **Réduite**, une brique ne montre que sa barre de titre, figée comme modifiable (sans elle,
    plus rien ne la nommerait) — sans ses outils PROPRES depuis le 2026-12-23 : sur un titre étroit
    ils passaient sur plusieurs lignes et poussaient la brique voisine ; restent le nom, les outils
    de disposition et l'épingle ; dans une pile elle rend sa place aux autres ; agrandie, elle se
    rouvre. Rien de plus ne se garde : la réduction se LIT de la taille, que la disposition garde
    déjà. La liste de la disposition le dit (`bricks()`, `reduced`).
  - **Le moteur gridstack** suit la taille de chaque panneau (`ResizeObserver`, `syncBands`) et
    masque le corps par CSS (`is-reduced`, `wama-surface.css`).
  - **Mesuré après** : les mêmes 8 surfaces, ouvertes et figées, identiques à la photo d'avant
    (hauteur, corps, ce qu'il cache : 0 différence). Scénarios : `centre_layout` 40/40, avec un
    geste neuf `_band_gesture` (la file ramenée à une rangée, réduite à son titre, figée, puis
    rouverte ; anonymizer, avatarizer) ; `surface_stack` 24/24 (la pile trop basse : la brique
    sous le minimum réduite, l'autre garde son corps ; la ligne défaite, elle se rouvre) ;
    `surface_layout` 10/10. `panel_layout` et `panel_fit` rouges, à l'identique avec le moteur de
    HEAD : le modèle du transcriber porte une colonne `usage` non migrée (travail en cours d'une
    autre session).
  - **Contre-épreuves ROUGES** : la règle neutralisée, le cas V8 ; le moteur de HEAD,
    `centre_layout` 36/40 et `surface_stack` 23/24.
  - **Garde** : V8 `test_under_its_minimum_a_brick_shows_its_title_only_and_a_pile_judges_each_by_its_share`
    (le minimum, la brique qui suit, la pile jugée par part, l'appel du moteur, le CSS).
  - **Reste de la marche 2** :
    - la bande dans la LARGEUR (le titre à la verticale). ⚠ Mesuré : une colonne de la grille
      (12 colonnes) fait 51 px de large dans une fenêtre de 1280 px, 70 à 1500 et 105 à 1920, quand
      une barre de titre fait 27 à 32 px de haut. Une bande d'une colonne serait deux à quatre fois
      plus large qu'un onglet d'Ableton. Une grille plus fine (48 colonnes : 13 à 26 px) changerait
      toutes les places déclarées (`surfaces.py`, le générateur des jumelles) et gardées
      (`PageLayout`, les réglages des comptes). ~~Décision de Fabien attendue~~ → **décidé le
      2026-12-20** (« Ok pour la grille de 48 colonnes, déroule […] il nous faut de la finesse »,
      puis « n'introduire aucune régression nulle part ») : la grille est passée à 48, ci-dessous ;
      la bande en largeur elle-même ✅ livrée le même jour (ci-dessous) ;
    - lâcher sur une frontière jointe insère entre les deux ;
    - le moteur dockview (en attente) n'applique pas encore la règle.

- ✅ **LA GRILLE DU CENTRE PASSE DE 12 À 48 COLONNES — livré le 2026-12-20** (décision de Fabien
  du jour, préalable de la bande en largeur ; « n'introduire aucune régression nulle part »).
  - **Pourquoi 48** : une frontière ne tombe que sur une ligne de colonne. À 12, une colonne faisait
    51 à 105 px (de 1 280 à 1 920 px de fenêtre) et bornait à 12 les briques côte à côte ; à 48,
    13 à 26 px, l'épaisseur d'une barre de titre couchée (27 à 32 px) en une ou deux colonnes.
    24 aurait laissé 26 à 52 px, trop large dès 1 500 px.
  - **La règle, une seule** (`surfaces.grid_factor`, `LEGACY_GRID_COLUMNS`) : une place de la
    grille qui ne dit pas son unité est en DOUZIÈMES et se lit à la même place (×4). Elle vaut
    pour les dispositions gardées par les comptes (`clean_layout`, à la lecture comme à
    l'écriture), les agencements validés (`PageLayout`), une page ouverte avant le changement, les
    manifestes d'app (`surfaces_gen`, un brouillon comme `app_drafts/writer.json`) et une
    disposition gardée par un navigateur (`WamaLayout.inColumns`). **Rien n'est réécrit en
    base** : la conversion se fait à la lecture, la disposition dit désormais son unité
    (`columns: 48`, rendue par `clean_layout` et `declared_layout`, envoyée par le moteur, gardée
    par le navigateur en `{columns, slots}`). Une unité qui ne divise pas la grille est refusée,
    jamais devinée. La colonne du volet n'a pas d'unité.
  - **Converti à la source** : les places de toutes les surfaces déclarées (×4 par l'AST, 114
    valeurs dans 11 fichiers, jumelles locales comprises), la taille d'ajout des briques
    (`UIBrick.size`, défaut `(24, 6)`), le partage des colonnes de `WamaLayout.toStored`, le moteur
    dockview (le volet = un quart), la largeur de repli d'un panneau sans place (un tiers), la
    section `surfaces` des cinq manifestes d'app du corpus (avec `columns`), les gestes des
    scénarios (`_joint_gesture`, `_band_gesture`, une section posée au centre).
  - **Deux pièges relevés en route** : gridstack prend `columnOpts.columnMax` au-dessus de son
    dernier seuil, 12 s'il n'est pas dit — à 12 colonnes la coïncidence le cachait ; sans lui,
    toutes les briques rognées à 12 et empilées (vu à la photo, 78 rectangles faux). Et
    `volet._keep_bricks` recopiait la disposition clé par clé sans `columns` : ses places, déjà
    converties, auraient été relues en douzièmes (l'outil `add_page_brick` refusait).
  - **Mesuré** : photo AVANT sur le code de HEAD (fichiers échangés puis rendus, vérifiés octet par
    octet) et APRÈS, 8 surfaces témoins et 3 pages d'apps à 1 500 × 1 000, disposition déclarée
    figée et ouverte, puis une disposition gardée en douzièmes : **160 rectangles, 0 différence**.
    La disposition gardée reste en douzièmes en base après l'ouverture de la page. Le générateur
    rend `writer_01` à l'identique depuis son brouillon en douzièmes.
  - **Scénarios** : `centre_layout` 40/40 (deux passages ; un troisième, le premier à froid de la
    série, a vu « Disposition par défaut » de l'avatarizer rendre un autre ordre — 39/40, non
    reproduit, à surveiller), `surface_layout` 10/10, `surface_stack` 24/24, `surface_palette`
    12/12, `brick_keys` 7/7, `panel_layout` 25/25, `panel_fit` 13/13.
  - **Gardes** : `SurfaceLayoutTest.test_a_place_that_does_not_say_its_unit_is_read_in_twelfths`
    (base, route, contre-épreuve sans multiplication) et
    `test_every_declared_surface_spans_the_whole_grid` — devenue `test_every_declared_surface_is_written_in_the_grid_of_the_day` à la revérification (une surface restée en douzièmes) ; le test
    V8 du format (`toStored` sur 48, `inColumns`, `COLUMNS` du serveur, `columnMax`). **Contre-épreuves
    ROUGES** : `grid_factor` qui rend 1, une surface laissée en douzièmes, `columnMax` retiré,
    `inColumns` neutralisé.
  - ⚠ La garde de bord ne voit pas UN emplacement oublié dans une surface convertie (le bord est
    tenu par un autre) — la photo l'a établi pour ce changement-ci.

- ✅ **RÉDUIRE EN BANDE, la LARGEUR (marche 2) — livré le 2026-12-20**, juste après la grille de
  48 colonnes (Fabien : « Ok, tu peux poursuivre » ; décision du 2026-12-13, « une brique UI trop
  étroite se ferme et seul son onglet subsiste », la bande d'Ableton).
  - **Mesuré d'abord** : la brique la plus étroite des 8 surfaces témoins et des 3 pages d'apps
    fait 139 px (une disposition gardée en douzièmes, à 1 500 px de fenêtre) ; déclarée, 209 px.
  - **La règle** vit dans l'interface, pure : `WamaLayout.narrows(largeur, rangée)`, le MÊME
    minimum que la hauteur (`BAND_BELOW`, 69 px) — une brique a une taille minimale quel que soit
    le sens. Une pile partage la largeur de son panneau : elle se réduit entière. La bande dans la
    largeur l'emporte sur celle de la hauteur (une brique n'est jamais les deux).
  - **Réduite**, la brique ne montre que son titre, écrit à la VERTICALE sur toute sa hauteur
    (`is-narrow`, `wama-surface.css`, `writing-mode: vertical-rl`) ; ses outils de titre se
    retirent (rien n'y tiendrait), le titre reste la poignée, figé comme modifiable. Elle ne suit
    plus son contenu le temps de l'être (son corps est masqué : le suivre l'écraserait à la hauteur
    de sa barre) et le suit de nouveau une fois élargie (`syncBands` la recale). La liste de la
    disposition le dit (`bricks()`, `narrow`). Rien ne se garde : la réduction se lit de la taille.
  - **Mesuré après** : la photo des 8 surfaces et des 3 pages ne montre aucune brique réduite, et
    les mêmes rectangles que le code du commit d'avant photographié le même jour — sauf la
    disposition gardée de l'avatarizer, qui diffère d'une photo à l'autre sur le code d'avant
    aussi : la passe précédente de la sonde, dans le même onglet, ouvre le cadenas et la page
    envoie sa disposition par défaut par-dessus celle que la sonde vient d'écrire en base. Sondé
    seul (trois ouvertures, avatarizer et anonymizer), la disposition gardée tient et s'applique.
    Artefact de la sonde, pas un défaut de WAMA. Vu au navigateur (capture) : la file à deux
    colonnes porte son titre à la verticale, ouverte comme figée.
  - **Scénarios** : `centre_layout` 46/46 (`_band_gesture` étendu : la file ramenée à deux
    colonnes, titre vertical, figée, puis rendue à toute la largeur, rouverte ; anonymizer,
    avatarizer), `surface_layout` 10/10, `surface_stack` 24/24, `surface_palette` 12/12,
    `brick_keys` 7/7, `panel_layout` 25/25, `panel_fit` 13/13.
  - **Garde** : V8 `test_too_narrow_a_brick_shows_its_title_written_vertically_and_stops_following_its_content`.
    **Contre-épreuves ROUGES** : `narrows` neutralisée ; la brique réduite qui suit encore son
    contenu ; le moteur du commit d'avant, `centre_layout` 42/46 (les quatre gestes de largeur).
  - **Restes de la marche 2** : lâcher sur une frontière jointe insère entre les deux (✅ le
    2026-12-20, bloc ci-dessous) ; la hauteur d'une pile ; le moteur dockview (en attente)
    n'applique aucune des deux bandes.
- ✅ **REVÉRIFICATION des marches ① et ② — 2026-12-20** (demande de Fabien : « une /reverif
  complète de tout ce qui a été fait jusque là ») sur `793cb0d0a`, `40d26f8f3`, `7c07e1f78`,
  `22a151d80`, `c3a8ad6e3`, `bf0dcbfa9` ; relecteur au contexte neuf, puis lecture confrontée au code.
  - **Aucun écart bloquant.** Aucun chemin ne lit une place de 48 colonnes en douzièmes ni
    l'inverse, aucun ne perd `columns` avant validation (relu : `clean_layout` et tous ses lecteurs,
    `_keep_bricks`, les deux vues POST, le générateur, l'extraction, le navigateur).
  - **Corrigés le jour même** :
    - un manifeste d'app portait par emplacement ce que le REGISTRE déclare (`height`, et les refus
      `removable` / `movable`) : `BrickSlot.to_dict()` le donne à la page, l'extraction le
      recopiait (41 clés dans cinq manifestes), et le gabarit l'ignorait sans rien dire — un
      `"height"` écrit à la main n'aurait rien changé. Désormais `surfaces.SLOT_FIELDS` (les champs
      de `BrickSlot`) : l'extraction n'écrit qu'eux, `surfaces_gen._check` refuse les autres ;
    - la carte des mécanismes (`mecanismes.py`, entrée `surfaces`) ne disait rien de la hauteur par
      nature, du magnétisme, des bandes ni de l'unité de la grille ;
    - la touche Maj était suivie par TROIS écouteurs ajoutés à la fenêtre à chaque moteur créé,
      jamais retirés : suivie une fois par l'interface (`WamaLayout.detaching`) ;
    - la hauteur d'une rangée écrite deux fois dans les règles pures : `WamaLayout.ROW_HEIGHT` ;
    - la garde des 48 colonnes exigeait que toute surface touche le bord droit — une convention du
      jour, pas une règle : elle exige désormais d'être écrite dans la grille du jour (au-delà de
      la 12ᵉ colonne) ; un test de contrat qui nommait une app (`centre_slots('describer')`) lit
      les briques du centre sans app.
    Gardes et contre-épreuves ROUGES : `SurfacesGeneratorTest` (cas `height`, `movable`),
    `TheSurfacesOfAnExistingAppAreExtractedTest` (aucune clé hors `SLOT_FIELDS`), V8 `detaching`,
    la garde de grille (une surface laissée en douzièmes). Scénarios rejoués après : les sept verts
    (`centre_layout` 46/46, Maj compris).
  - **Confirmés, laissés — à leur domicile ici** :
    - les gardes du MOTEUR lisent des lignes de source (`assertIn`) : elles tiennent l'écriture,
      pas le comportement, que seuls les scénarios nocturnes exercent (gridstack ne tourne pas sous
      V8). Les règles, elles, sont testées par leur comportement ;
    - les deux moteurs déclarent chacun `CELL_HEIGHT = 46` (d'avant ce chantier ; l'interface porte
      désormais `ROW_HEIGHT`, que les moteurs pourraient lire) ;
    - réduite dans la largeur, une brique perd ses outils de titre, la croix comprise : on l'élargit
      pour la retirer (voulu, rien n'y tiendrait — à juger par Fabien) → *tranché le jour même : elle
      garde sa croix (bloc « La bande dans la largeur garde sa CROIX » ci-dessous)* ;
    - trois briques de PAGE restent `content` alors qu'elles remplissent leur place
      (`cam_analyzer_player`, `face_analyzer_player`, `studio_canvas`) : montées par leurs propres
      gabarits, sans effet aujourd'hui — à classer à la marche 7 (Lab) ;
    - `PanelSlot.fit` redit au centre ce que `height` porte (dérivé, donc cohérent) ;
    - `grid_factor` accepte `columns: 1` ou `True` (facteur 48) et lit `0` comme des douzièmes ;
    - une disposition validée d'un compte (`page_layouts._publish`) gardée en douzièmes se réécrit
      une fois en 48 à sa publication suivante.
  - **Infirmé** : « le moteur dockview ne convertit pas une disposition rendue en douzièmes » — il
    ne lit aucune place gardée (`DOCK_GAPS` : `kept`, `places`), rien à convertir aujourd'hui ; et
    `toStored`, hors des tests, n'a pas encore de moteur qui l'appelle (le format gardé de la
    maquette dockview, `9ad9f1ca3`) : à brancher avec elle.
  - **Hors de ce chantier, relevé** : les trois rouges d'avant (`PageControlsTest` — une touche
    écrite à la main dans `brick-segment-list.js`, `c76b98804` ; `PagesDeclarantesTest` — l'aside
    d'une page sans section ; `TrackLanesTest` — les gestes `earlier`/`later`, `02e87df5e`) ;
    `tests_mecanismes_scan.OneFileOneOwnerTest` rouge par l'entrée `overlay_layers`
    (`4a191c099`, qui annexe `surfaces.py`, `volet.py` et `wama-preview-overlay.js`, déjà
    comptés ailleurs — ✅ retirées de ses annexes le 2026-12-26, comme `tests_translator.py`, que se
    partageaient `translator` et `instruction_process`) ; une référence périmée de `check_docs` (`PROJECT_STATUS.md:34369` →
    `user_datasets.py` l. 134, citation soldée par `4c907bd68`).
- ✅ **Marche 2 — LÂCHER SUR UNE FRONTIÈRE JOINTE INSÈRE ENTRE LES DEUX — 2026-12-20** (Fabien :
  « poursuis avec l'insertion sur frontière »). gridstack, au lâcher, pose une brique par-dessus et
  pousse vers le BAS ; la règle est dans l'interface, pure :
  - `WamaLayout.seams(places, skip)` — les frontières VERTICALES jointes d'une zone (deux briques
    bout à bout, qui se recouvrent en hauteur ; `joinedBy`, celle du magnétisme) ;
    `WamaLayout.insertAt(places, seam, own, opts)` — la brique prend sa largeur, au plus un TIERS
    de celle des deux voisines, chacune cédant au prorata de la sienne et gardant une colonne ; sa
    hauteur, celle qu'elles partagent ; une voisine fixe, ou la place qui manque, et rien n'est
    inséré (null).
  - La cible de dépôt `seam` de `WamaLayout.edges` (à côté de `edge`, `stack`, `beside`, `cell`) :
    frontières prises au DÉBUT du geste (le moteur bouge les briques pendant le survol), bande de
    12 px de part et d'autre, la place dessinée et « Insérer entre « A » et « B » » dit ; le geste
    vient d'un panneau de la page, du volet ou de la palette. Le moteur gridstack donne les
    frontières en pixels (`seamTargets`, grille pleine seulement) et applique le plan (`insertAt`).
  - Garde V8 dans `test_a_joined_neighbour_follows_the_border_one_drags_and_a_gap_keeps_it_still`
    (une frontière, pleine largeur → un tiers, sa largeur quand elle tient, prorata, place qui
    manque, voisine fixe) ; geste navigateur `_insert_gesture` de `centre_layout` (la barre lâchée
    sur la frontière file | card : 16 | 16 | 16, la frontière dite). **Contre-épreuves ROUGES** : le
    prorata retiré (V8) ; le moteur sans la cible `seam` (`centre_layout` 47/52 : gridstack seul
    pose la barre par-dessus, `[0, 48]`, dans les deux apps). `centre_layout` **52/52**.
- ✅ **La bande dans la largeur garde sa CROIX — 2026-12-20** (Fabien : « ne laisser que la croix
  pour pouvoir fermer l'onglet. C'est généralement ce qui est fait ») — l'écart « la croix
  comprise » ci-dessus est tranché : une brique réduite dans la largeur garde le seul bouton
  « Retirer de la page » (`.wama-brick-remove`, en bas de la bande), modifiable seulement — figée,
  les outils de titre restent masqués. Garde V8 (règle CSS et classe posée par le moteur), contre-
  épreuve ROUGE ; geste `_band_gesture` (« ne garde que sa croix », aucune croix figée).
  ⏳ Le panneau des briques UI (palette, `/common/ui-bricks/`) à reprendre plus tard (« rien d'urgent »).
- 🔎 **Le transport qui coupe son contenu n'est PAS propre au composer — 2026-12-20** (question de
  Fabien : « c'est du commun, pas du spécifique »). Mesuré (pixels cachés par brique, figée /
  modifiable) : `anonymizer.review_video` transport 18 / 23 px, `composer.score` transport 24 / 29
  px et `source` 8 / 40 px, `reader.score` `source` 8 / 40 px, `anonymizer.review` réglages 6 px
  ouverts ; le transport du transcriber (deux rangées) rien. Cause commune : une brique `content`
  au centre dont la PAGE déclare la hauteur garde cette hauteur (voie 1, `7c07e1f78`) — un contenu
  plus haut (un transport à plus de contrôles) est coupé. Proposition : au centre, la hauteur
  déclarée d'une brique `content` devient un PLANCHER — elle grandit à son contenu, ne descend
  jamais sous la hauteur déclarée (l'essai « tout `content` suit » du 19/12 réduisait les Actions
  5 → 4 rangées et écrasait la rangée épinglée ; le plancher l'évite). ~~⏳ décision de Fabien~~ →
  ✅ **décidé et livré le jour même** (Fabien : « Ok pour le plancher du transport ») :
  - règle pure `WamaLayout.floorOf(slot, zone, chosen)` — au centre, pour une `content` que la page
    déclare (`chosen === 'page'`, hors `slot.fit`), sa hauteur déclarée en rangées ; 0 ailleurs.
    `follows` rend vrai pour elle ; une `scroll` tient toujours la sienne (la partition, la liste des
    segments, la `source` ABC — qui défile en elle, voulu). Le moteur : `refit` prend
    `max(contenu, plancher)`, bornée par `MAX_ROWS`. Une hauteur réglée à la main tient toujours.
  - **Mesuré avant / après** (sonde des rectangles et des pixels cachés, 9 surfaces et 2 pages
    d'app, figées, ouvertes, disposition gardée en douzièmes ; 187 rectangles) : transport
    `anonymizer.review_video` 92 → 138 px, `composer.score` 138 → 184 px, plus rien de caché ; les
    briques dessous descendent d'une rangée ; rien d'autre ne bouge (une différence au volet du
    transcriber était le bruit de la sonde : une seconde photo après la rend à sa valeur d'avant).
  - Garde V8 étendue (`test_in_the_centre_a_scroll_brick_holds_the_height_someone_chose_and_follows_its_content_otherwise` :
    table de `follows`, neuf cas de `floorOf`, la ligne du moteur) ; contre-épreuve ROUGE (plancher
    à 0). Scénarios : les sept verts (`surface_stack` 24/24 : rien d'écrasé).
  - ⚠ **Régression de l'insertion (`f50f0de59`) trouvée par les sept scénarios rejoués ici** :
    sans grille du centre (le volet du journal), `onFullGrid` lit la fenêtre, et `seamTargets`
    lisait `grid.el` d'une grille nulle — la palette du volet levait « reading 'el' »
    (`panel_layout` 23/26). Corrigée (`if (!grid || !onFullGrid())`), 25/25. L'insertion n'avait
    été rejouée que sur `centre_layout` : *un geste neuf de l'interface commune se rejoue sur les
    sept scénarios, pas sur celui qu'il vise.*
  - ⚠ **Relu le 2026-12-21 avec Fabien** (« je n'ai jamais rien vu de caché sur les transports […]
    je ne vois aucune différence avec avant […] un espace vide dans la brique du transport qui est
    inutile ») — mesuré, lecture seule :
    - la disposition GARDÉE de son compte donne au transport de `composer.score` **4 rangées**
      (184 px) : il n'a jamais vu la coupure, mesurée sur la disposition DÉCLARÉE (3 rangées) des
      pages témoins. Le plancher ne change rien pour un compte qui a retaillé la brique ; il change
      la disposition par défaut (3 → 4 rangées, la hauteur que Fabien avait choisie) ;
    - **l'espace vide est la RANGÉE de la grille**, pas le plancher : le transport du composer veut
      155 px (titre 34, onde 75, barre 26, marges), la grille ne donne que des rangées entières de
      46 px → 184, 29 px vides ; celui de `anonymizer.review_video`, 103 px → 138, 35 px vides
      (sonde `probe_transport`, figée). Toute brique qui suit son contenu le paie, au centre comme au
      volet : jusqu'à 45 px vides. Même nature que la colonne de 12 (une frontière ne tombe que sur
      une ligne de la grille) ; même remède possible, une rangée plus fine, au même prix (hauteurs
      déclarées et gardées à convertir, comme `grid_factor`). ✅ *(relevé du 2026-12-26 : livré le 21/12
      (`e387e508e`, rangées de 46 à 11,5 px).)* décision de Fabien ;
    - **le transport n'est pas porté** (Fabien : « le Transport ne doit comporter que ce qui lui
      appartient. La forme d'onde est à la preview ») : `media_transport` porte encore, en plus des
      commandes, l'onde de la source lue (une VUE, `options.wave`) et le choix de la version
      écoutée (générique, `Surface.sources_of`, `surfaces.py:1111` — l'original, les sorties du même
      type, l'entrée de la card), et la ligne de temps porte un titre fixe (« Ligne de temps »,
      `brick-media-timeline.js:54`) qui ne dit pas ce qu'elle montre. Le découpage du 2026-10-21
      (axe / transport / vues / outils) l'avait prévu ; il reste à le faire au portage, présenté
      d'un bloc (une brique composée, un seul titre). 🔄 *(relevé du 2026-12-26 : forme décidée le 21/12
      (`e0735fc59`) et brique composée livrée (`c22c1d6c3`) ; reste le portage du transport
      (`brick-media-transport.js`).)* la forme, à trancher par Fabien. *Corriger
      une brique ni portée ni alignée ne sert à rien : la mesure d'un livrable commun se fait sur une
      brique portée, ou le dit.*
- 🗳 **Avis du concile du 2026-12-20 — le cadre, fixe / verrouillé, les réglages en colonnes**
  (six chapeaux, compte de Fabien ; 1ᵉʳ tour arbitre `qwen3.8` local en échec — corrigé le jour
  même, `WAMA_HARNESS` « la place de l'arbitre se RÉSERVE » — ; 2ᵉ tour : avis ILaaS `gemma-4-31b`,
  Albert `deepseek-v4-flash`, ILaaS `qwen-3.8-27b`, Albert `gpt-oss-120b`, local `qwen3.8`, arbitre
  Albert `gemma-4-31b-it`, cinq avis rendus, dossier : neuf faits mesurés, trois questions).
  - **Q1, le cadre** — les deux tours divergent : au 1ᵉʳ, faits et intuition « A, trancher à la
    marche 4 », bénéfices et idées « B (+ C), maintenant », critique « C en principe maintenant, le
    reste à la marche 4 » ; au 2ᵉ, l'arbitre retient **B + C** (trois zones imposées,
    redimensionnables, repliables en bande ; le cadre déclaré par la page pour une app publiée ;
    l'assistant hors du volet droit, ancré en haut à droite par défaut ; en-tête et pied hors
    briques) et « trancher maintenant », pour ne pas construire la marche 4 sur un cadre à défaire.
    Le chapeau vert propose aussi « le cadre est la topologie de la grille » (zones nommées qu'on
    ne supprime pas, l'app déclare celles qu'elle active) et « il faut d'abord livrer la marche 2 ».
  - **Q2, fixe / verrouillé** — unanime aux deux tours sauf un avis : **une seule notion à
    options** — un verrou avec sa SOURCE (système, page, utilisateur ; le plus fort l'emporte, le
    verrou système ne se lève pas) et ses AXES (déplacer, retailler, retirer, ÊTRE POUSSÉ —
    `locked` de gridstack, inutilisé aujourd'hui) ; le cadenas de page devient le verrou de toute la
    page et domine ; un verrou par brique, discret. Le contradicteur du 2ᵉ tour craint la charge
    d'un verrou par brique.
  - **Q3, colonnes** — l'arbitre retient **B par défaut + un bouton (1 / auto / max)**, l'app
    déclarant seulement qu'un groupe PEUT passer en colonnes. ⚠ **Fait 9 du dossier faux** — relevé
    par le chapeau jaune du 1ᵉʳ tour, vérifié : DANS une brique, la largeur de la brique décide
    déjà (`wama-surface.css:26-30`, `container: wama-brick`, une colonne sous 280 px) ; la requête
    sur la fenêtre (`wama-params.css:78`) ne vaut qu'hors des briques. « Corrige un défaut majeur »
    (arbitre) et « aucun code actuel » (contradicteur du 2ᵉ tour) reposent sur ce fait faux. Ce qui
    manque réellement : l'automatique hors agencement, au-delà de deux colonnes (un volet en bas,
    pleine largeur, reste à deux), et tout choix de l'utilisateur.
  - **dockable** (hors dossier, mesuré) : modifiable, toute brique s'épingle ; `dockable: true`,
    déclaré par le seul transport dans son module JS (`brick-media-transport.js`), veut dire
    « épinglable même figée » ; `dockable: false` refuse l'épingle, aucune brique ne le déclare. À
    porter au registre (`UIBrick`) sous un nom qui dit ce qu'il fait. → ✅ Au registre le 2026-12-24, sous le
    même nom (`UIBrick.dockable`).
  - ✅ *(relevé du 2026-12-26 : rendue le 21/12 (`e0735fc59`) ; restent les verrous « système » et «
    utilisateur ».)* **décision de Fabien attendue** sur les trois questions (le plancher du transport :
    ✅ décidé et
    livré le 2026-12-20, ci-dessus).

- ✅ **Décisions de Fabien du 2026-12-21** (sur six questions posées le jour même, après le transport relu) :
  - **Une seule brique imbriquée, la brique COMPOSÉE** (« une brique UI qui contient d'autres briques UI
    repositionnables à volonté par l'utilisateur à l'intérieur d'elle-même […] La preview qui contient le
    transport est exactement une brique imbriquée/composée. Pourquoi en avoir 2 qui font la même chose ? »).
    Constat du code : il en existe encore DEUX — la composée par DÉCLARATION (`UIBrick.contains`,
    `item_preview`, `media_viewer` : ses sous-briques sont placées par son propre code, l'utilisateur ne les
    déplace pas) et l'imbriquée par GESTE (`WamaLayout.nests`, `stacks`) qui n'est que l'ancienne pile
    renommée (l'une sous l'autre, poids, un niveau). La cible est UNE brique composée : une disposition
    INTÉRIEURE où ses sous-briques se placent librement, faite par déclaration ou par geste, sans limite
    de profondeur — le cœur de la marche 4. « La hauteur d'une pile » n'est donc plus un reste de la
    marche 2 : la règle proposée (la composée prend la nature de ses briques — toutes `content` : la
    somme ; une `fill` : elle remplit ; sinon `scroll` ; un seul seuil, celui du premier contenant borné)
    est ACCEPTÉE pour la brique composée, à la marche 4. On ne retouche pas l'ancienne pile.
    → *Précisé le 2026-12-23 : « une `fill` : elle remplit » vaut dans un contenant BORNÉ (une rangée
    épinglée, une hauteur réglée). Au centre et au volet, qui défilent d'un seul tenant, il n'y a rien à
    remplir : la composition grandit (« QUI DÉFILE », marche 4).*
  - **2. Des rangées plus fines**, comme la largeur (« il faut affiner comme on a fait pour la largeur »)
    — la rangée de 46 px laisse jusqu'à 45 px vides sous une brique qui suit son contenu (bloc
    « Relu le 2026-12-21 » ci-dessus). Dernier livrable de la marche 2.
  - **3. A** : le transport porté = trois briques dans le code (les commandes ; la vue et son onde,
    titrée par ce qu'elle montre ; le choix de la version dans le titre de la vue), présentées d'un
    bloc par la brique composée. Au portage, après la marche 4.
  - **4. A + C** : la flexibilité d'abord (les volets deviennent des briques composées, marche 4), le
    cadre déclaré par la page (marche 5) ; imposer des zones deviendra un verrou SYSTÈME posé sur elles
    (décision 5), sans rien reconstruire. Fabien : « suit le principe de LEGO de WAMA » — WAMA comme
    un LEGO de capacités (pipelines, modèles, librairies, apps, briques UI, plugins, effets, fonctions,
    contrôleurs).
  - **5. B** : un seul verrou à options — sa SOURCE (système, page, utilisateur ; le plus fort
    l'emporte) et ses AXES (déplacer, retailler, retirer, être poussé, épingler). Il vit DANS la
    disposition : il suit donc l'échelle de validation des agencements (mon choix → projet / unité →
    système → code, `WAMA_COLLABORATION §4.8`) sans mécanisme de plus. `dockable` (seul le transport
    le déclare, dans son JS : son épingle reste offerte page figée) en devient une option, déclarée au
    registre. → ✅ `dockable` au registre et les NIVEAUX de la page (rien, redimensionner, déplacer, tout)
    livrés le 2026-12-24, plus bas ; les sources « système » et « utilisateur » restent à construire.
  - **6. B** : les réglages en colonnes automatiques sur la largeur de la BRIQUE, sans plafond de deux ;
    l'app dit seulement si un groupe peut passer en colonnes. Le bouton (D) plus tard, si le besoin se
    fait sentir.
  - Question ouverte de Fabien, à reprendre avec la marche 4 : deux TYPES d'agencement pour toute
    brique composée — avec espaces possibles (gridstack) ou jointe / en onglets (dockview) —, chaque
    disposition intérieure tirant sa librairie.

- ✅ **DES RANGÉES PLUS FINES — 46 → 11,5 px, livré le 2026-12-21** (décision 2 ci-dessus ; dernier
  livrable de la marche 2). Pourquoi 46 au départ : rien ne le fonde dans le code ni la doc — la
  valeur d'origine de la grille, jamais revue ; gridstack prend toute hauteur (`cellHeight`), un
  nombre à virgule compris.
  - **La règle, une seule, sur le modèle des colonnes** (`surfaces.row_factor`, `ROW_HEIGHT`,
    `LEGACY_ROW_HEIGHT` ; `WamaLayout.inRows`) : un rang ou une hauteur qui ne dit pas sa rangée est
    en rangées de 46 px et se lit à la même hauteur (×4), dans les deux zones et pour les poids d'une
    brique imbriquée. Une rangée qui n'est pas un multiple entier de celle du jour est refusée. Rien
    n'est réécrit en base ; la disposition dit son unité (`row_height`, rendue par `clean_layout` et
    `declared_layout`, envoyée par le moteur, gardée par le navigateur, passée aux moteurs par la page).
  - **Converti à la source (×4)** : toutes les surfaces déclarées (AST, jumelles locales comprises),
    les sections du volet (`PANEL_SLOTS`), les briques du centre d'une page d'app (`CENTRE_BRICKS`),
    la taille d'ajout (`UIBrick.size`), `MAX_LAYOUT_ROWS` (400 → 1 600), la section `surfaces` des
    cinq manifestes d'app (avec `row_height` ; composer, reader et transcriber convertis à part :
    l'export y PERDRAIT un modèle du catalogue, sans rapport — vérifié identique à ce que l'export
    écrirait), le générateur (`surfaces_gen`, `row_factor` du manifeste), les gestes des scénarios.
  - **Ce qui est une taille de LECTURE, pas une unité, reste en px** : le minimum de la bande
    (`MIN_SIZE` = 69 px, ex-`BAND_BELOW` 1,5 rangée — `reduces`/`bandsOf`/`narrows` ne prennent plus
    de rangée), la plus petite hauteur d'un panneau qu'on règle (`LEAST` = 92 px, ex-`minRow: 2`), la
    ligne épinglée qu'on retaille (au moins 46 px), les minimums du moteur dockview (`LINE`).
  - **Un défaut que la rangée de 46 px cachait** : la mesure du contenu ignorait la marge basse qui
    TRAVERSE le dernier enfant (marges qui fusionnent) — les réglages de l'anonymizer en cachaient
    16 px une fois les rangées affinées. Compté désormais (`marginBelow`, `wama-brick-layout.js`).
  - **Mesuré** (photo AVANT sur le code de HEAD — fichiers échangés puis rendus —, APRÈS ; 8 surfaces
    témoins et 2 pages d'apps, 1 500 × 1 000, déclarée figée et ouverte, disposition gardée d'avant) :
    aucune brique ne cache plus rien (une cachait 6 px AVANT, ouverte) ; aucune ne change de place
    ni de largeur ; ce qui suit son contenu raccourcit au plus près (le transport du composer
    184 → 173 px, celui de l'anonymizer 138 → 115 px) ; une brique bornée s'approche de sa taille
    utile (les propositions du reader 460 → 495 px). Non mesurables ce jour-là : `transcriber`
    (page d'app) — et, AVANT, `describer.text` et `transcriber.correct`, faute des migrations d'une
    autre session alors non jouées.
  - **Un aléa du scénario `check_centre_layout`, rendu plus fréquent** : il relisait l'état gardé
    900 ms après un geste, alors que l'envoi attend 300 ms sans autre changement sur une page dont le
    fil est chargé (tâches longues continues, mesurées des deux côtés) — envoi de « Par défaut » à
    1,1 s du clic mesuré sur HEAD aussi ; rouge 3 fois sur 6 après l'affinage, jamais sur HEAD (6
    passages). Le scénario attend désormais ce que le serveur a REÇU (`WamaLayout.page().saved()`,
    le geste du produit pour « Proposer ») : 4 sur 4, et une remise à zéro qui garderait les places
    le rend toujours rouge (contre-épreuve).
  - ⏳ Le moteur dockview (en attente) ne lit pas la disposition gardée ; ses hauteurs déclarées
    suivent la rangée du jour.

- ✅ **MARCHE 3 — UNE SEULE GRAMMAIRE DE GLISSER-DÉPOSER, ET SUPERPOSER EN ONGLETS — livré le
  2026-12-21.** Demande de Fabien, avant d'écrire la marche : *« je vois une divergence et je propose
  d'unifier le fonctionnement drag&drop […] Le geste doit être universel et logique partout […] C'est
  le fonctionnement d'agencement d'Adobe Premiere […] On ne réinvente rien, on aligne sur un geste
  logique et universel d'agencement »* ; la grammaire ci-dessous lui a été présentée, puis il a lancé
  l'implémentation (prise comme validée, et dit comme tel).
  - **La divergence de départ** (mesurée dans `WamaLayout.edges`) : le même lâcher sur un titre
    EMPILAIT (une brique sous l'autre), le centre d'un panneau épinglé empilait aussi, et un bord de
    la page ÉPINGLAIT (bandes de 56 px). Trois gestes implicites, dont deux sans rapport avec les
    onglets que B12 annonçait.
  - **La comparaison avec Adobe** (Premiere Pro, After Effects, Bridge, Encore, Premiere Elements :
    la même mécanique de panneaux ; pages d'aide d'Adobe refusées aux lectures automatiques — points
    tirés de leurs extraits de recherche, recoupés entre produits) :
    - déposer sur l'onglet ou la barre d'onglets d'un groupe l'y ajoute (« zone de dépôt » au
      centre ou sur la barre selon la version) ; un trait montre où l'onglet s'insère ;
    - déposer sur un bord INTÉRIEUR d'un panneau en crée un nouveau à côté (le groupe se partage) ;
    - la barre de séparation entre deux groupes les redimensionne (chez nous : la frontière jointe,
      marche 2) ;
    - tirer un onglet par son nom le sort du groupe ; tirer l'espace vide de la barre (la
      « poignée » du groupe) déplace le groupe entier ;
    - un panneau ne se FIXE pas d'un glisser : flotter / ancrer est un choix explicite du menu du
      panneau ;
    - un groupe peut s'afficher en onglets ou empilé en accordéon (« Panel Group Settings › Stacked
      Panel Group », After Effects et Premiere) — une OPTION d'affichage, pas un autre geste.
    dockview (la maquette en attente) suit la même grammaire (onglet, barre, quatre bords et centre
    d'un groupe).
  - **La grammaire de WAMA** (révise B12) :
    1. **onglet sur onglet = superposer** : à la place que montre le TRAIT d'insertion (moitié gauche
       d'un onglet : avant lui ; droite : après), et la brique lâchée passe au premier plan ;
    2. **bord intérieur d'une brique = imbriquer** dans une nouvelle brique parente, du côté visé —
       c'est la brique composée, **marche 4** (pas livré) ;
    3. **frontière jointe = interposer** (✅ marche 2, `seam`) ;
    4. **près d'un bord libre = magnétisme** (✅ marche 2) ;
    5. **figer = sur les bords de la brique parente**, par un geste explicite de l'utilisateur ou par
       le défaut que la page déclare : la ZONE DE BORD de la zone centrale (le cadre des bords) y
       place la brique, l'épingle du titre fait de même par un menu (permise figée) ;
    6. **le centre d'une brique, hors de ses bords, l'IMBRIQUE** : la brique lâchée entre à
       l'intérieur de celle visée, qui devient sa parente.
    ⚠ **Corrigé le soir même (2026-12-21, Fabien)** : la marche 3 avait d'abord RETIRÉ les zones de
    bord (« un bord de la page ne fige plus », `R312`) et rendu le centre d'une brique inerte
    (« Visez son titre… »). Ce n'était pas la demande : *« il faut garder les zones et les afficher
    comme c'était déjà le cas […] Déposer à l'intérieur d'une brique UI hors des bords, place la
    brique à l'intérieur de celle sur laquelle on dépose […] La pile n'existe plus, elle est
    remplacée par l'imbrication »*. Les zones sont rétablies, à l'identique (`EDGE_ZONE` 56,
    `EDGE_FIRST` 16, `.wama-dock-zone`), le centre d'un panneau épinglé imbrique (`kind: 'nest'`,
    `host.nest`) — premier pas de la **marche 4**, qui généralise l'imbrication à toute brique.
    Et de Premiere : l'espace vide de la barre d'onglets déplace le groupe entier ; un groupe
    s'affiche en onglets en haut (défaut), plus tard en onglets à gauche (le menu d'une app, B16) ou
    en accordéon — options d'affichage, ⏳.
  - **Superposer en onglets, ce qui est livré** :
    - forme gardée **`tabs`** `{tête: {ids: [id, …], active: id}}`, à côté de `stacks` et jamais
      mêlée (Fabien, 2026-12-15 : une pile ne devient jamais un groupe d'onglets) ; le serveur la
      nettoie (`surfaces._clean_tabs` : brique non déclarée oubliée, groupe d'une brique défait,
      onglet ouvert inconnu → le premier ; refus 400 d'une brique dans deux groupes, ou dans une pile
      ET un groupe, d'une tête incohérente) ; `declared_layout`, `is_arranged`, `layout_changes`
      (« Superposées ») et `_keep_bricks` la portent ;
    - la règle vit dans l'INTERFACE, commune à tout moteur (`WamaLayout.superposing` :
      `superpose`, `show`, `reorder`, `leave`, `dissolveAll` ; fonctions pures `insertTabs`,
      `cleanTabs`, `tabGroupOf`) ; l'épinglage suit la TÊTE du groupe (`Docks.renamed`) ; l'onglet
      ouvert est une préférence de LECTURE, choisie figée aussi ; le vocabulaire (`{tabs, active}`,
      `fromStored` / `toStored`) garde désormais une superposition au lieu de l'aplatir ;
    - le moteur gridstack pose le groupe (`buildTabs` : une barre d'onglets qui est la poignée du
      groupe, une seule section montrée) ; la hauteur du panneau suit la nature de la brique MONTRÉE
      (`shownTab`, `refit`, bandes) ; un onglet se tire hors du groupe (`dragTabs`, le chemin du
      glisser de la palette) ou s'y replace ; l'outil « Sortir cet onglet du groupe » ; « Par
      défaut » défait les groupes ; gestes nommés `superpose` et `showTab` (`CONTRACT`, porte
      `movable`) ;
    - l'aide du cadenas (`surfaces.LAYOUT_HELP`) dit la grammaire.
  - **Prouvé** : V8 `LayoutInterfaceTest.test_a_tab_group_is_made_by_the_interface_and_put_down_by_the_engine`,
    le format gardé (aller-retour avec l'onglet ouvert), serveur
    `SurfaceLayoutTest.test_superposed_panels_are_kept_with_their_open_tab`, la grammaire
    `test_dragging_a_panel_goes_through_the_common_gestures` (aucune cible `stack` ; `edge` et `nest`
    depuis la correction du soir), le
    contrat des moteurs (`DOCK_GAPS` += `superpose`, `showTab`). **Contre-épreuves ROUGES** (mutation
    en processus, rien d'écrit) : une brique admise dans une pile ET un groupe ; le serveur qui oublie
    les groupes ; la brique lâchée qui ne passe pas au premier plan ; l'onglet ouvert perdu au format
    gardé ; la place d'insertion lue sans retirer la brique déjà dans le groupe. Scénarios, sur un
    worktree de HEAD + ces seuls fichiers (l'arbre portait la migration non jouée d'une autre session,
    `anonymizer` 0055, qui fait échouer tout témoin) : **les sept verts** — `surface_stack` **26/26**
    (superposer par le titre, cliquer un onglet, « Sortir », un bord de la page qui n'épingle pas, le
    centre d'un panneau épinglé qui ne fait rien — ces deux gestes RÉÉCRITS par la correction du
    soir : la zone du haut s'éclaire, visible, et y place le panneau ; le centre l'imbrique),
    `centre_layout` 52/52, `surface_layout` 10/10, `surface_palette` 12/12, `brick_keys` 7/7,
    `panel_layout` 25/25, `panel_fit` 8/8.
  - **La correction du soir, prouvée** : la grammaire (`test_dragging_a_panel_goes_through_the_common_gestures`)
    — quatre contre-épreuves ROUGES en processus (le lâcher au bord qui ne fait rien, la zone jamais
    éclairée, le centre inerte, l'imbrication admise dans un groupe d'onglets) ; au navigateur, les
    sept scénarios verts (`surface_stack` 26/26) sur un worktree de HEAD + ces fichiers et une COPIE
    de la base (`32c0c3b5f`, d'une autre session, porte les migrations `anonymizer` 0055-0056, non
    jouées sur la base réelle : appliquées dans la copie seule) ; trois contre-épreuves AU NAVIGATEUR
    (`page.route`, posées 4/4), ROUGES sur leurs gestes : le code de dépôt de HEAD, les zones cachées
    (leur règle d'affichage retirée — le scénario exige désormais la zone VISIBLE), le centre inerte.
  - **Restes** :
    - ⏳ non joués au navigateur : replacer un onglet dans son groupe PAR LE GLISSER, tirer le groupe
      par l'espace vide de sa barre (tirer un onglet hors du groupe l'est depuis le 2026-12-22) ;
    - ✅ une composition entre dans un groupe d'onglets depuis le 2026-12-22 (marche 4 ci-dessous) ;
    - ⏳ les options d'affichage d'un groupe (onglets à gauche, accordéon, et depuis le 2026-12-26 un
      **menu déroulant** des briques superposées — Fabien : *« pouvoir choisir entre les 2 présentations
      onglets ou menu déroulant »*, « dans certains cas ») ;
    - ⏳ le moteur dockview (en attente) n'offre ni `superpose` ni `showTab` (`DOCK_GAPS`), et ne lit
      pas `tabs` ;
    - ✅ *(relevé du 2026-12-26 : livré le 23/12 (`705f613ff`, `arrange_page_brick`).)* l'assistant DIT
      la grammaire (`tool_api.get_page_bricks` lit `LAYOUT_HELP`) et garde les
      groupes quand il ajoute ou retire une brique (`volet._keep_bricks` porte `tabs`), mais n'a aucun
      outil pour les gestes eux-mêmes — déplacer, épingler, imbriquer, superposer, ouvrir un onglet ;
      ses outils d'agencement sont la lecture, les touches, ajouter / retirer une brique, remettre à
      zéro, proposer / partager / adopter (`tool_api.py`, `*_page_layout*`) : à verser au chantier API
      (`WAMA_HARNESS §9`).

- ✅ **MARCHE 4 — 4.1 et 4.2 livrées le 2026-12-21** (mandat de Fabien, le soir même : *« Déposer à
  l'intérieur d'une brique UI hors des bords, place la brique à l'intérieur de celle sur laquelle on
  dépose. […] La pile n'existe plus, elle est remplacée par l'imbrication. »* ; les zones de bord se
  GARDENT et s'affichent comme avant ; les briques mères sont les volets et la zone centrale, aux
  mêmes dimensions par défaut, déplaçables et redimensionnables).
  - **4.1** (`15411aa53`) : les zones de bord rétablies et affichées, le centre d'un panneau épinglé
    imbrique (bloc « Corrigé le soir même » ci-dessus).
  - **4.2 — la brique COMPOSÉE remplace la pile** : une seule forme, gardée **`nests`**
    `{tête: composition}` — un ARBRE `{rows|columns: [part, …]}` dont chaque part est une brique
    `{brick, size}` ou une composition avec son `size`, sans limite de niveaux ; `size` est un poids
    RELATIF à ses sœurs (sa part de la hauteur dans `rows`, de la largeur dans `columns`) ; la tête
    est la première brique (place et épinglage). Une forme UNIQUE : une part dans le sens de sa mère
    s'y fond, une composition d'une part EST cette part. Le serveur la nettoie et la refuse
    (`surfaces._clean_nests` : brique non déclarée oubliée ; refus 400 d'une brique dans deux
    panneaux, d'une tête incohérente, d'un poids hors de `0 < size ≤ 10 000`, d'une profondeur au-delà
    de 64 ; un poids jamais nul, `NEST_WEIGHT_MIN`) ; l'interface porte la même FORME (`WamaLayout.nestTidy`,
    `cleanNests`, même fonte, même plancher des poids) en lecture TOLÉRANTE — ce que le serveur refuse à
    l'écriture (brique en double, poids illisible, forme illisible), elle l'écarte en lisant, sans arrêter
    la page — et les gestes
    communs à tout moteur (`WamaLayout.nests` : `nest(own, other, target, side, at)`, `join`, `move`,
    `detach`, `dissolveAll` ; fonctions pures `nestPut`, `nestMove`, `nestShare`, `nestPlace`) ; le
    moteur gridstack la dessine (`fillNest` : des conteneurs flex `.wama-brick-nest.is-rows|is-columns`,
    une bordure entre les parts) ; bandes et rétrécissement jugent chaque brique sur SA part
    (`bandsOf`, `narrowsOf`).
  - **L'ancienne pile se LIT, ne s'écrit plus** : `stacks` `{tête: [{id, h}]}` relue en `rows` (ses
    poids dans l'unité du jour, `row_factor`), par le serveur (`_legacy_nests`) comme par l'interface
    (`cleanNests(…, legacy)`, ses `h` tels quels : mêmes proportions) ; le serveur n'écrit que `nests`. Mesuré en lecture seule le 2026-12-21 :
    **deux** piles gardées en base (un réglage de compte, une page disposée), les deux « timeline »
    sur « transport » (hauteurs 3 et 2) — relues dans les mêmes proportions (poids 12 et 8 dans l'unité
    du jour, `test_the_piles_kept_in_the_base_are_read_as_composed_bricks`).
  - **La grammaire, points 2 et 6** : lâchée DANS une brique de la page, une brique s'y imbrique —
    sur son bord intérieur (le quart de chaque côté, `NEST_BORDER`), de ce côté (droite / gauche :
    côte à côte ; haut / bas : l'une sous l'autre), ailleurs (le centre) dessous ; une brique SEULE
    visée (ou son centre) : chacune garde sa hauteur et le panneau prend leur somme, comme au centre
    d'un panneau épinglé et au menu — dans une composée, la part visée se partage (règle unifiée à la
    revérification du 2026-12-21 : le centre d'une brique de la page partageait sa hauteur, celui d'un
    panneau épinglé l'additionnait) ; la pastille le dit
    (« Imbriquer à droite de « … » », « Imbriquer dans « … » »), le repère montre la moitié visée
    (`WamaLayout.edges` → `sectionTarget`, après les titres et la zone d'un bord ; le moteur donne les
    sections, `pageSections`). La même règle vaut pour une brique tirée de la PALETTE. Le menu du titre
    « Imbriquer dans ce panneau » (ex-« Empiler ») ; les flèches d'un panneau composé déplacent une
    brique parmi ses sœurs, dans le sens de sa mère ; « Imbriquées » dans la page « Agencements »
    (`volet.layout_changes`). Retrait : `REMOVAL_LEDGER R313`.
  - **Prouvé** : serveur `SurfaceLayoutTest.test_composed_panels_are_kept_as_one_panel` (forme, fonte,
    refus), `test_the_piles_kept_in_the_base_are_read_as_composed_bricks` ; V8
    `test_a_composed_brick_is_one_tree_whatever_the_gesture` (fonctions pures),
    `LayoutInterfaceTest.test_a_nest_is_made_by_the_interface_and_put_down_by_the_engine` (moteur fictif,
    côte à côte compris), l'aller-retour du format gardé ; `tests_surfaces` + `tests_volet` : 324 tests,
    trois rouges, tous d'AVANT cette marche (`PageControlsTest…registry_not_from_its_brick`,
    `PagesDeclarantesTest…rend_sa_largeur`, `TrackLanesTest…chosen_segments`). **Dix contre-épreuves
    ROUGES** en processus (`mutate_in_process`, rien d'écrit) : fonte retirée, part unique gardée, garde
    de profondeur, ancienne pile ignorée, brique en double admise, tête non vérifiée (serveur) ; fonte,
    partage des poids, part de la hauteur, côté du bord ignoré (interface). Au navigateur, sur un
    worktree de HEAD + ces fichiers et la copie de la base : **les sept scénarios verts** —
    `surface_stack` **29/29** (deux gestes neufs : lâchée sur le bord droit d'une brique de la page, les
    deux côte à côte ; en son centre, dessous), `centre_layout` 52/52, `surface_layout` 10/10,
    `surface_palette` 12/12 (la brique de la palette lâchée sur une brique s'y imbrique : elle compte
    comme montée), `brick_keys` 7/7, `panel_layout` 25/25, `panel_fit` 8/8 ; **trois contre-épreuves
    AU NAVIGATEUR** (`page.route`, posées), ROUGES : le lâcher dans une brique inerte, le côté ignoré,
    une composition côte à côte dessinée l'une sous l'autre.
  - ✅ **Corrigé à la revérification du 2026-12-21** (relecteur à contexte neuf, chaque écart confronté
    au code) : une forme changée seule (côte à côte ↔ l'une sous l'autre, poids) face à un défaut qui
    compose les mêmes briques était muette, et `keep_layout` effaçait la disposition — `volet.layout_changes`
    compare désormais la FORME et dit « Séparées » une composée du défaut défaite ; le centre unifié
    (ci-dessus) ; un poids jamais nul ; une forme illisible écartée sans arrêter la page ; l'aide du
    cadenas (`LAYOUT_HELP`, lue par l'assistant) dit l'imbrication dans une brique. Et un défaut d'AVANT
    la marche 4, de la marche 2 : une brique réduite en bande dans une composition gardait sa part,
    vide sous son titre — le poids posé en ligne (`flexGrow`) passait devant la règle `flex: 0 0 auto`
    de la feuille ; il passe par une variable (`--wama-nest-weight`) et la brique ne garde que son
    titre (mesuré au navigateur : 84 px → 32 px). La garde permanente « aucune brique écrasée » du
    scénario, antérieure aux bandes, l'admet quand une autre brique du panneau garde son corps.
  - **Restes de la marche 4** :
    - ✅ **4.2b** la NATURE d'une brique composée — livrée le 2026-12-23, bloc « La hauteur par
      nature DANS une composition » plus bas ;
    - 🔄 la composée par DÉCLARATION (`UIBrick.contains` : `item_preview`, `media_viewer`) : son rendu
      existe depuis le 2026-12-23 (`UIBrick.composition`, « Une composition DÉCLARÉE » plus bas), ces
      deux-là dessinent encore le leur ;
    - 🔄 **4.3 / 4.4 / 4.5** le volet droit, le volet gauche, la zone centrale en briques MÈRES —
      ✅ 4.3 : la LARGEUR des deux volets (2026-12-23), leur BANDE au lieu du repli et leur BORD
      (2026-12-24), blocs plus bas ; ✅ 4.4 les sections du volet gauche (2026-12-24, bloc plus bas ;
      la médiathèque et les projets, sections à construire) ; ✅ 4.5 la zone centrale et les trois briques
      mères au registre (2026-12-24, bloc plus bas) ;
      ✅ **4.6** le principe LEGO dans la vision (`WAMA_VISION_COMPLET §1.2`, 2026-12-24) ;
    - ✅ **QUI DÉFILE quand la zone centrale est une brique mère** (question de Fabien, 2026-12-23, sur la
      page d'édition du Composer : « la page défile ; si la zone centrale devient une brique UI
      composée, il faut qu'elle défile ») — une seule règle, sans rien à écrire par app : **le
      défilement appartient à la brique mère RACINE** (la zone centrale, chaque volet), la seule que la
      fenêtre borne, entre l'en-tête et le pied, qui ne défilent jamais. Une composition posée DEDANS
      grandit avec ses briques ; un contenu ne défile en lui-même que sous une hauteur CHOISIE (réglée
      à la main, déclarée par la page, une rangée épinglée). « La mère ne défile jamais », écrit plus
      bas, vaut donc pour une composition dans la page, pas pour la racine. Mesuré sur `composer.score`
      (fenêtre de 1 000 px) : tel quel, le cadre du centre défile (910 px visibles sur 1 771) ; tout le
      centre en UNE brique composée, lui seul encore (910 sur 1 736).
      **Un trou trouvé en écrivant la garde, comblé le jour même** : une composition qui contient une
      brique `fill` (une scène, une image) gardait sa hauteur, et le contenu long de ses SŒURS défilait
      en elles. Une `fill` y demande désormais la hauteur choisie pour elle, sinon sa taille utile
      (`askOf`), la composition grandit comme les autres (`nestFollows`), et avec assez de place chacune
      a d'abord son contenu entier (`sharesOf`). Garde : le geste « tout le centre en une brique
      composée » de `common.surface_stack`, sur la surface témoin, aucune app nommée ;
    - ⏳ le moteur dockview (maquette en attente) lit `nests` mais n'en dessine pas l'arbre : une
      brique composée y devient un groupe à onglets (`wama-dock-layout.js:352-354`, comme la pile
      avant elle) ;
    - ✅ l'assistant a les gestes : `arrange_page_brick` (2026-12-23, plus bas) ;
    - ✅ **La palette suit la même grammaire** (décision de Fabien du 2026-12-22 : « depuis la palette,
      le comportement est le même : on peut placer une brique sur un bord, à côté, au centre, etc.
      Toujours les mêmes gestes universels et uniformes dans tout wama ») — c'était déjà le code : le
      glisser de la palette passe par le même `dropTarget` (`wama-layout.js`, `dragIn`), la case visée
      d'une zone ne servant qu'en dernier. Prouvé au navigateur le jour même : `common.surface_palette`
      **16/16** (trois gestes neufs : bord intérieur droit d'une brique → côte à côte ; son centre →
      dessous ; zone du bord haut → épinglée), et la contre-épreuve (la palette réduite à la case
      visée, `page.route`) ROUGE sur les trois.
    - ✅ **Q2 et Q3 TRANCHÉES par Fabien le 2026-12-22, livrées le jour même** — trois règles :
      - **(B) la bande d'un bord commun se PARTAGE par niveau** (sa proposition 1 : « la zone de dépôt
        de la fille serait déportée de la zone de dépôt de la mère, scindée en deux ») : là où se
        rejoignent sur un même bord le cadre (sa zone de 56 px), une brique mère, la brique sous le
        pointeur — et, dans un panneau épinglé, sa ligne —, la bande (le quart de la brique, au moins
        16 px par niveau, jamais plus de la moitié) se coupe en parts égales, la plus EXTÉRIEURE au
        bord (`levelAt`, `levelsOf`, `nestLevels` de `wama-layout.js`) ; la brique mère se vise par
        son chemin dans la composition (`fillNest` écrit `data-nest-path`, `nestAt` y pose la
        brique). Au-dessus d'une brique, la zone du cadre n'est plus qu'un niveau ; dans le vide, elle
        garde ses 56 px. Pas de modale (Fabien) : seule la cible active s'allume, et la pastille
        nomme la brique qui reçoit (« Imbriquer en dessous de « A + B » »).
      - **(A) côte à côte, chacune garde sa largeur s'il y a la place à côté** (« une limite de
        largeur, mais seulement s'il n'y a plus de place à côté, sinon la brique pourrait simplement
        s'élargir ») : la brique composée prend les colonnes libres du côté visé (`room` du moteur,
        `nests().nest`), les poids suivant les largeurs ; sans place, elles se partagent la largeur,
        et sous la taille minimale d'une brique (`MIN_SIZE`, 69 px) le côté n'est pas offert
        (`fitsBeside`). Au panneau entier seulement : plus profond dans une composition, la part se
        partage. Un panneau épinglé garde la largeur de sa ligne.
      - **(C) un panneau épinglé offre la même grammaire** : ses briques entrent dans les cibles
        (`pageSections` ne les écarte plus, `docked` dit leur bord) ; la part extérieure du bord, dans
        le sens de sa ligne, pose À CÔTÉ ; à l'intérieur, bords et centre de chaque brique. ⚠ Ce
        qui a changé pour deux gestes prouvés : « à côté » se vise dans la part extérieure (un
        huitième de la largeur sur une brique composée épinglée, 30 % avant) ; le centre d'un panneau
        épinglé composé imbrique dans la brique visée, non plus sous tout le panneau.
      Prouvé : `tests_surfaces.SurfaceLayoutTest` 23/23 (`nestAt`, `levelAt` en V8) ; au navigateur,
      `common.surface_stack` **32/32** (largeur gardée, poids `[36, 12]` ; à côté d'une ligne
      épinglée par sa part extérieure ; bord intérieur d'une brique épinglée ; centre d'une brique
      épinglée) et `common.surface_palette` **18/18** (bande partagée : tout au bord, sous la brique
      composée ; plus haut, sous la brique fille seule).
    - ✅ **Une brique fille se déplace d'un niveau** (décision de Fabien du 2026-12-22, « ça me
      semble nécessaire ») : le titre d'une brique FILLE d'une composition (pas la tête) la sort de
      sa composition et la pose où on la lâche, avec la grammaire de tout lâcher — au centre ou au
      bord intérieur d'une sœur, elle DESCEND d'un niveau ; dans la bande de sa mère, elle REMONTE
      (`dragMembers` du moteur, `is-member` sur son titre, que la grille ignore ; le titre de la
      tête tire toujours tout le panneau). La brique mère visée se retrouve par ses briques
      (`nestFind`) : la fille sortie avant le lâcher a pu changer les chemins. Prouvé :
      `common.surface_palette` (descend dans une sœur, remonte sous sa mère) ; contre-épreuve, le
      titre d'une fille rendu au panneau entier → rouge.
    - ✅ **Une sous-composition dont toutes les briques sont réduites se replie à leurs titres**,
      toujours visibles (« il faut toujours laisser les onglets de ses filles repliées visibles ») :
      `collapsedOf` (pur) donne ses chemins, le moteur la marque `is-reduced`, elle ne garde que la
      hauteur de ses titres et rend le reste à ses sœurs. Côte à côte, une brique réduite en hauteur
      garde sa part de la LARGEUR — elle ne rend sa place que dans le sens où elle est réduite
      (avant : réduite, elle se rétrécissait à la largeur de son titre, 25 px mesurés au lieu de
      300). Prouvé : V8 (`collapsedOf`) et `common.surface_palette` (repli réel ; largeur gardée,
      vérifiée aussi à titres courts) ; contre-épreuves, marquage retiré → rouge, règle de largeur
      retirée → rouge.
      ⚠ Relevé, non traité : le titre de la brique « Image et zones » (anonymizer) mesure 122 px
      de haut à 306 px de large — ses outils passent sur plusieurs lignes.
    - ✅ **Un onglet porte une composition** (décision de Fabien du 2026-12-22 : « une brique d'onglet
      doit pouvoir comporter des sous-briques, sinon ça ne sert à rien » — pensé pour les pages
      d'édition et de preview par sous-process), livré le jour même :
      - **deux étages, un seul langage** : une brique se résout en sa composition, puis en l'onglet
        qui la porte (`panelOf`, `leafOf`, `contentOf` de `wama-layout.js`). La forme gardée ne
        change pas : `nests` porte l'arbre, `tabs` le groupe, et un onglet composé y est nommé par la
        TÊTE de sa composition ; une autre brique de cette composition n'est jamais un onglet
        (`_clean_tabs` côté serveur le refuse ; `cleanTabs`, dans la page, n'est qu'un filet : il
        l'ignore sans rien dire — *corrigé le 2026-12-22, cette ligne disait « même règle »*). Superposer et imbriquer restent deux
        gestes distincts ;
      - **la même grammaire** : lâchée dans le corps de l'onglet ouvert, une brique s'y imbrique (au
        bord, de ce côté ; au centre, dessous), et l'onglet passe au premier plan ; une brique
        composée lâchée sur un titre devient UN onglet ; tiré par son onglet, l'onglet sort ENTIER ;
        tirée par son titre, une de ses briques sort seule, la tête comprise (la barre d'onglets tire
        le panneau). L'onglet dit toutes ses briques (« Objets + Suivi d'objet ») ;
      - **deux sorties, deux outils** : « Détacher du panneau » sort une brique d'UN niveau ;
        « Sortir cet onglet du groupe » (`leaveTab`, geste nommé de l'interface) sort l'onglet et sa
        composition ;
      - ~~**reste refusé** : un GROUPE d'onglets entier imbriqué dans une brique~~ — levé le 2026-12-23
        (« Une composition porte des onglets », plus bas) ;
      - ⚠ **défaut trouvé par le geste navigateur, plus ancien** : un onglet ou une brique fille
        lâchés dans le VIDE de la page n'y allaient pas — le suivi du pointeur que la grille garde
        pour ses propres glissers effaçait la case visée. Un glisser mené par son appelant (`dragIn`)
        n'est plus celui du moteur (`dropping.led`).
      Prouvé : V8 (`test_a_tab_may_carry_a_composition_and_every_gesture_works_in_it` : les neuf
      gestes, l'épinglage qui suit la tête, l'aller-retour du format gardé), serveur, et au navigateur
      `common.surface_stack` **40/40** (huit gestes neufs) ; contre-épreuves toutes rouges.
    - ✅ **L'INTERFACE DES GESTES, complète et alignée** (revérification du 2026-12-22, demande de
      Fabien : « que l'interface des gestes est parfaitement alignée et complète sur tout ce qu'on a
      fait »). Chaque geste de la souris a son geste NOMMÉ, sa permission, sa garde et son geste
      navigateur :

      | à l'écran | geste nommé (`WamaLayout.CONTRACT`) |
      |---|---|
      | glisser un panneau à une case | `move` |
      | tirer un bord ou un coin ; la ligne d'un panneau épinglé | `resize` (neuf ; `alone` = Maj) |
      | lâcher sur une frontière jointe | `insert` (neuf) |
      | lâcher sur un bord intérieur ou au centre d'une brique ; dans la bande de sa mère | `nest` (une LISTE de briques vise la mère — neuf) |
      | tirer la frontière de deux sœurs ; double-clic dessus, ou sur la poignée d'un panneau | `resizePart`, `resize` (`h: 'content'` — neufs, 2026-12-23) |
      | tirer une sous-composition par la poignée de son premier titre | `unnest` (une LISTE de briques — neuf, 2026-12-23), puis le geste de la pose |
      | flèches d'un titre | `shift` (neuf) |
      | « Détacher », tirer une brique fille par son titre | `unnest`, puis le geste de la pose |
      | lâcher sur un titre ou un onglet ; ouvrir un onglet ; l'en sortir ; le replacer | `superpose`, `showTab`, `leaveTab`, `reorderTab` (neuf) |
      | épingle, zone de bord | `pin` (`before` : avant son voisin — neuf) |
      | croix, palette | `remove`, `putBack`, `add` |
      | « Dans une autre fenêtre » | `openWindow`, `closeWindow` (se nomment par n'importe quelle brique du panneau, rendent vrai ou faux) |

      `GATES` porte la permission de chacun, `UNGATED` (dans le test) les quelques-uns qui n'en ont pas
      et pourquoi ; un geste ajouté au contrat sans permission ni raison fait rougir
      `tests_surfaces.LayoutInterfaceTest`. Dockview déclare ceux qu'il n'a pas (`DOCK_GAPS`).
      **Défauts trouvés et corrigés** (relecteur au contexte neuf : quinze écarts, quatorze
      confirmés, un infirmé comme défaut — l'écart serveur / page ci-dessus, un commentaire ; et trois
      trouvés par les gestes navigateur ou à la relecture) :
      - un panneau ÉPINGLÉ lâché sur une frontière jointe n'y allait pas, et lâché dans le vide
        reprenait son ancienne place : il va où on le lâche ;
      - retirer une brique AJOUTÉE qui portait un panneau faisait perdre au reste sa place, son onglet
        et son épinglage au rechargement (`clean_layout` : la première brique qui reste en hérite) ;
      - tirer de la palette une brique retirée emmenait tout son panneau : elle va seule ;
      - « Imbriquer dans cet onglet » visait l'onglet gardé, pas celui qu'on voit ;
      - un onglet ou une brique fille à peine bougés quittaient leur panneau : relâchés sur place, ils
        y restent ;
      - la hauteur réglée d'un groupe d'onglets se perdait au rechargement, celle d'un panneau épinglé
        aussi ;
      - une brique du volet imbriquée à droite d'une brique du centre n'y recevait qu'une colonne ; et
        la place libre se mesurait APRÈS avoir retiré les panneaux : celui du dessous y remontait ;
      - la barre d'onglets d'un groupe ouvert dans une autre fenêtre se tirait encore ;
      - sur une colonne (téléphone), les titres gardaient des outils que l'interface refuse ; ils
        partent, et reviennent quand la page redevient large.
      Prouvé : `tests_surfaces` (`SurfaceLayoutTest`, `LayoutInterfaceTest`) ; au navigateur,
      `common.surface_stack` **54/54** et `common.surface_palette` **24/24** ; contre-épreuves,
      sept en processus et treize dans la page, toutes rouges.
      ✅ **Décidé par Fabien le 2026-12-23** (« ce qu'on peut faire sur des briques UI hors
      composition, on peut aussi le faire dans une composition ») et livré le jour même : retailler deux
      SŒURS par leur frontière, tirer d'un bloc une sous-composition INTÉRIEURE (bloc suivant).
      ✅ Un chemin au CLAVIER pour les mêmes gestes : livré le 2026-12-23, plus bas. ⏳ Pas pour RETAILLER
      (constat du 2026-12-24) : la frontière entre deux panneaux, ou entre deux sœurs, ne se tire qu'à la souris
      ou au doigt ; seules les parts d'une card ont « Plus large » et « Moins large » dans leur menu.
      ✅ Un groupe d'onglets réduit à une bande verticale (`is-narrow`), regardé à l'écran le 2026-12-24 : il
      ne montrait AUCUN nom (la barre d'onglets restait couchée, coupée ; le titre, masqué). Ses onglets
      s'écrivent désormais à la verticale, la croix en bas (`wama-surface.css` ; geste de `surface_nests`).
    - ✅ **La hauteur par nature DANS une composition (4.2b), et les mêmes gestes dedans que dehors**
      — livré le 2026-12-23 :
      - **la règle** (`natureOf`, `askOf`, `nestAsk`, `sharesOf` de `wama-layout.js`, pures) : une
        composition prend la hauteur de ses briques (d'abord les seules toutes `content` ; toutes, une
        `fill` comprise, depuis « QUI DÉFILE » plus haut) ; bornée, elle sert d'abord les
        contenus courts, entiers, et seul le contenu long défile, EN LUI-MÊME ; côte à côte, la rangée
        a la hauteur du plus long. Dans la page, la mère ne défile jamais. Le minimum d'une brique tient compte de la
        hauteur réelle de son titre (`reduces(…, head)`) ;
      - **la frontière de deux sœurs se tire** (`dragBorders`, `resizePart`) : l'une sous l'autre, la
        brique du dessus prend la hauteur tirée, gardée par compte (`h` d'une part, en rangées,
        `_clean_nest_node`) ; côte à côte, elles se partagent la largeur, le panneau garde la sienne ;
        un double-clic rend aux deux la hauteur de leur contenu ;
      - **une sous-composition se tire d'un bloc** par la poignée du titre de sa première brique
        (`.wama-nest-block`, `nestSplit`) : elle garde sa disposition intérieure ; un simple clic la
        détache. Une liste de briques qui ne forme pas une part est refusée ;
      - figée, ni poignée ni frontière.
      Prouvé : `LayoutInterfaceTest` et `SurfaceLayoutTest` ; au navigateur `common.surface_stack`
      **63/63** (neuf gestes neufs), `surface_palette` 24/24, `surface_layout` 10/10, `panel_fit` 8/8,
      `panel_layout` 25/25, `centre_layout` 53/53, `brick_keys` 7/7 ; contre-épreuves toutes rouges, six
      en processus et six dans la page. ⚠ `panel_fit` a rougi UNE fois sur `reader.text` (hauteurs
      instables), verte aux deux passages suivants, même code : cause non établie.
    - ✅ **PLACER AU CLAVIER** (proposition acceptée par Fabien, livrée le 2026-12-23) — aucun raccourci
      de page de plus : disposition modifiable, chaque titre porte un bouton « Placer au clavier »
      atteint par Tab. Entrée prend la brique ; quand le titre porte plusieurs choses, un menu demande
      laquelle (la brique, son bloc, l'onglet, le panneau entier). Les flèches sautent d'une cible à la
      suivante, la pastille les nomme ; Entrée pose, Échap annule, comme le focus parti ailleurs.
      - **aucune seconde grammaire** : une cible est un point de l'écran que le lâcher commun a nommé
        (`dropTarget`), et une flèche y mène le MÊME glisser (`place`, `aims`, `aimOn` de
        `wama-layout.js`). La souris et le clavier prennent une part par les deux mêmes fonctions
        (`pullTab`, `pullPart`) ;
      - **la règle d'une flèche** (`nextAim`, pure) : la cible la plus proche de ce côté, un écart de
        travers comptant double ; haut et bas restent dans leur colonne (le centre, un volet) et la font
        défiler quand il ne reste rien à l'écran ; gauche et droite en changent. Mesuré : toutes les
        cibles à l'écran sont atteignables depuis chaque titre (21 à 35 selon la disposition) ;
      - **une COUCHE du clavier commun** (`layout_placing` au registre) tient seule les frappes le temps du
        geste : aucune touche de page ni de compte ne change ;
      - un onglet se prend par le titre de sa brique de tête quand il est ouvert, pas par la barre
        d'onglets (un bouton dans un onglet n'est pas un HTML valide) ;
      - les outils d'un titre, refaits après chaque geste, rendent le focus à celui qui l'avait
        (`syncLayoutTools`) : une flèche « Monter » se presse deux fois de suite.
      Prouvé, avec « QUI DÉFILE » : `LayoutInterfaceTest` 21, `SurfaceLayoutTest` 24 ; au navigateur
      `common.surface_stack` **71/71** (huit gestes neufs), `surface_palette` 25/25 (un neuf : une brique
      `fill` ajoutée demande la hauteur qu'elle aurait seule), `surface_layout` 10/10, `panel_fit` 8/8,
      `panel_layout` 25/25, `centre_layout` 52/52, `brick_keys` 7/7 ; contre-épreuves toutes rouges,
      quatre en processus et onze dans la page. ⚠ `centre_layout` saute « la recherche filtre la file »
      quand la file du compte témoin est vide (le cas ce jour-là, d'où 52 et non 53) : le geste n'est
      alors pas joué, et le scénario ne le dit pas.
    - ✅ **Les noms d'avant ont suivi** (2026-12-23, `/renommage-api`, accord de Fabien) : `stacking` →
      `nesting`, `restacked` → `renested`, `openStackMenu` → `openNestMenu`, `.wama-brick-stack-shell` →
      `.wama-brick-shell` (elle porte aussi les onglets), `.wama-brick-stack-tools` →
      `.wama-brick-layout-tools`, `check_surface_stack` → `check_surface_nests`. Restent, voulus : l'id
      `common.surface_stack` (écrit dans les rapports nocturnes : une DONNÉE, son historique le suit), la
      forme gardée `stacks` (relue des anciennes dispositions), `stackCentre` (il empile vraiment).
    - ✅ **Les gestes donnés à l'assistant** (2026-12-23, accord de Fabien du 2026-12-22) : UN outil,
      `arrange_page_brick(page, gesture, brick, …)`, pour treize gestes du contrat (`move`, `insert`,
      `nest`, `unnest`, `shift`, `superpose`, `showTab`, `leaveTab`, `reorderTab`, `pin`, `resize`,
      `collapse`, `expand`),
      sur toute page d'app, le journal et les surfaces ; retirer et ajouter gardent les leurs
      (`remove_page_brick`, `add_page_brick`), une autre fenêtre demande un geste du navigateur.
      `get_page_bricks` dit les panneaux (`panels`) et comment ils sont disposés (`arrangement`).
      - **Une seule écriture des gestes** : ceux qui ne dépendent d'aucun moteur ont quitté la grille
        pour l'interface (`WamaLayout.arranging`) ; la page et un moteur sans écran
        (`wama-layout-headless.js`, places tenues par `GridStack.Engine`) les jouent tous deux. Le
        serveur joue ce dernier sous V8 (`common/utils/layout_engine.py`), et la disposition passe par
        l'écriture commune (`volet.arrange_brick` → `keep_layout`). Le cadenas reste comme il était.
      - **Ce que le moteur sans écran ne sait pas** : la hauteur d'un contenu ; elle se recale à
        l'ouverture de la page. Et l'ordre du centre d'une page jamais disposée est celui de ses
        emplacements déclarés : sur l'avatarizer et le converter, le gabarit rend la progression AVANT
        la card d'entrée (mesuré), un premier geste au centre les échange.
      - **Un défaut de la page trouvé par là** : une composition ou un groupe d'onglets se posait APRÈS
        les briques seules, que la grille avait déjà remontées ; une brique absente de la page
        au-dessus d'eux (`top`, dans le volet) les envoyait en bas. Tout se pose désormais d'un bloc
        (`buildAll`, `batchUpdate`).
      - Gardes : `tests_volet` (chaque page, chaque geste), le contrat dans `tests_surfaces` ; dans la
        page, `centre_layout` : ce que l'assistant a dit est ce que montre la page rechargée.
    - ✅ **Une COMPOSITION porte des ONGLETS** (2026-12-23 — « ce qu'on peut faire sur des briques UI
      hors composition, on peut aussi le faire dans une composition » ; premier des trois préalables de
      la card universelle, décidés par Fabien avant le volet et 4.3-4.5) :
      - **une troisième direction de l'arbre, pas une seconde forme** : une part d'une composition est
        une brique, des lignes, des colonnes, ou des onglets (`{tabs: […], active}` dans `nests`). Un
        groupe qui reste seul dans son panneau EST le groupe d'onglets du panneau (`tabs`), un onglet
        qui reste seul est une brique, des onglets dans des onglets se fondent ; les dispositions déjà
        gardées se lisent telles quelles (`clean_layout`, `cleanNests`) ;
      - **les mêmes gestes** : lâcher sur le TITRE d'une brique imbriquée l'y superpose, dans la
        composition ; ouvrir, replacer, tirer un onglet ; tirer le groupe par le vide de sa barre ; un
        groupe d'onglets s'imbrique comme une brique. L'onglet ouvert compte seul dans la hauteur ;
      - ⚠ **ce qui change pour la main** : le titre de la PREMIÈRE brique d'une composition désigne deux
        choses, partagées par niveau comme un bord commun (`titleLevels`) — en haut le panneau entier, en
        bas cette brique seule ; et lâcher sur le titre d'une brique fille SUPERPOSE là où il imbriquait
        (son corps et ses bords imbriquent toujours) ;
      - l'assistant : `superpose` accepte une brique imbriquée, et plusieurs briques à la fois.
      Gardes : `LayoutInterfaceTest.test_a_composition_may_carry_tabs_and_every_gesture_works_in_them`,
      `SurfaceLayoutTest` (l'aller-retour au serveur) ; au navigateur, `common.surface_stack`
      (`_inner_tab_gestures`, neuf verdicts).
    - ✅ **REPLIER une brique à son titre** (2026-12-23 ; deuxième des trois préalables de la card
      universelle, et « B2 Replier une section » du volet) — un triangle après le nom, le même partout :
      seule, en onglet, dans une composition, épinglée, au volet ; à la souris comme au clavier (c'est un
      bouton : aucun raccourci de plus) :
      - **un choix, pas une taille** : la brique que sa TAILLE réduit (`reduces`) se rouvre quand on
        l'agrandit ; celle-ci est repliée jusqu'à ce qu'on la rouvre. Même allure, un seul rendu
        (`is-reduced`), et le triangle n'apparaît que sur la seconde. Tirer son bord la rouvre aussi ;
      - **déclaré** : `BrickSlot.collapsed` et `PanelSlot.collapsed` (le mot des groupes de réglages) —
        vrai, repliée au départ ; faux, dépliée avec son triangle ; absent, la page n'en dit rien.
        Figée, le triangle ne reste que sur une brique qui le déclare, ou déjà repliée ;
      - **gardé** : `collapsed: {emplacement: bool}`, seulement ce qui s'écarte de la page ; la hauteur
        dépliée à part (`slots[…].open`), la place gardée étant celle du titre : la page se remonte à
        l'identique. Une disposition d'avant n'a aucune des deux clés et se lit telle quelle ;
      - **dans une composition** : elle demande son titre, ses sœurs gardent leur hauteur et le panneau
        suit ; dans un panneau à hauteur tenue, ce qu'elle rend va à une sœur ouverte (`sharesOf`) ; une
        hauteur réglée à la main l'attend. Côte à côte, elle garde sa largeur ;
      - contrat : `collapse`, `expand` (une LISTE : toutes, leurs titres restant visibles), dits par
        l'assistant (`arrange_page_brick`, et `get_page_bricks` dit lesquelles le sont).
      Gardes : `SurfaceLayoutTest` et `LayoutInterfaceTest` (`test_a_folded_brick_…`), `tests_volet`
      (chaque page), `tests_codegen_agreement` (l'emplacement généré) ; au navigateur,
      `common.surface_stack` (`_collapse_gestures`, douze verdicts). Aucune page ne déclare encore
      `collapsed` : rien ne change à l'ouverture, figée.
    - ✅ **Une composition DÉCLARÉE se rend sans moteur de grille** (2026-12-23 ; dernier des trois
      préalables de la card universelle) — `WamaLayout.composed(host, {tree, parts, state, onState})` :
      une brique faite de briques dont la page ne range pas les parts (une card dans une file, le contenu
      d'une fenêtre) :
      - **le même arbre, les mêmes titres, onglets et triangles** que la page, par les mêmes fonctions
        (`fillNest`, `paintTabs`, `folds`, et `brickSection`, `headButton`, `foldButton`, `paintFold`,
        sorties de la grille pour servir aux deux) ;
      - **la hauteur est celle du contenu**, jamais bornée : la page défile, pas la card. Côte à côte, des
        parts trop étroites passent l'une sous l'autre, d'après la largeur de la BRIQUE — au centre comme
        dans le volet, aucune zone n'est nommée ;
      - **déclaré** : `UIBrick.composition`, l'arbre du format gardé (`nests`), une feuille pouvant naître
        repliée (`collapsed`). `register_brick` le refuse s'il ne range pas exactement `contains` ;
      - **gardé par l'appelant** : `state()` ne dit que ce qui s'écarte de la déclaration
        (`{collapsed, active}`), `onState` à chaque choix ; une part retirée faute de contenu
        (`setShown`) n'en est pas un ;
      - ce qui ne se montre pas ne se MONTE pas (repliée, onglet fermé) : une file a mille cards ;
      - la page range la brique qui la porte, jamais ses parts (`ownAll`, `is-member`).
      Aucune brique ne déclare encore de `composition` : rien ne change à l'écran. Pour la session de la
      card : seules `item_preview` et `media_viewer` portent `contains` (le transport), aucune card ne le
      porte encore ; le repli de la card d'entrée est un `collapse` de Bootstrap (`wama-new-item-card.js`), qui s'ouvre aussi au
      focus et au survol d'un fichier — à reprendre, pas à doubler.
      Gardes : `BrickCompositionTest`, `LayoutInterfaceTest` ; au navigateur, `common.surface_stack`
      (`_composed_brick_gestures`, neuf verdicts), montée dans une brique FILLE de la page témoin.
    - ⏳ **Décidé par Fabien le 2026-12-22, à faire** :
      - dockview : après ce chantier, mené sur gridstack (« on verra si l'on veut les deux »).
    - ✅ **Du volet vers le centre, les mêmes gestes** (2026-12-23 ; relevé le 2026-12-22) : une brique du
      volet lâchée sur le bord ou le titre d'une brique du centre se posait à la case la plus proche, la
      cible ignorée. gridstack n'annonce pas `dragstop` quand un panneau change de grille, mais `dropped`
      sur celle d'arrivée ; le lâcher commun (`endDrop`) l'écoute. Geste navigateur dans `centre_layout`
      (jouée depuis le même jour sur chaque page, `<page>.layout`).
    - ✅ **Le VOLET reçoit les mêmes dépôts que le centre** (2026-12-23, décision de Fabien : « une règle
      universelle dépendant de la largeur de la brique me semble suffire ») :
      - **la règle de largeur était déjà universelle** (`fitsBeside`, `narrows` : une brique se partage
        côte à côte si la MOITIÉ de sa largeur porte encore un titre et sa croix, 69 px) — elle ne nomme
        aucune zone. Ce qui ne l'était pas, c'est la CIBLE : `dropTarget` ne rendait rien hors du cadre
        central. À sa largeur d'aujourd'hui (360 px), le volet partage déjà une brique en deux ; ce qui
        est plus étroit offre dessous, dedans, en onglet, et le côte à côte revient en l'élargissant ;
      - **entre deux briques l'une sous l'autre** (`seams`, `insertAt`), un trait d'insertion, au centre
        comme au volet, et aux deux bouts d'une colonne : le corps d'une brique imbriquant, c'est là que
        l'on passe avant ou après elle. Personne ne cède de place, ce qui est plus bas descend ;
      - seule différence, voulue : un volet n'a pas de bord de fenêtre, on n'y ÉPINGLE pas ;
      - l'assistant : `insert` entre deux briques superposées, dans les deux zones.
      - **deux défauts d'avant, trouvés en jouant ces gestes sur toutes les pages** : un titre EN CHEMIN
        (la grille fait glisser ce qu'on survole) prenait la place de la brique visée quand il passait
        sous le pointeur — un geste sur vingt (`inMotion`) ; et une brique dont le contenu grandit
        pendant qu'on la tient (l'Assistant reçoit sa réponse) cassait la fin du geste dans gridstack —
        elle attend désormais le lâcher (`heldRefit`).
      Gardes : `LayoutInterfaceTest` (`seams`, `insertAt`, `putAll`), `tests_volet` (l'insertion par
      l'assistant, dans chaque zone de chaque page) ; au navigateur, **`<page>.layout`**
      (`check_page_layout`) : les mêmes gestes au centre, au volet et de l'un à l'autre, à la souris et au
      clavier, sur CHAQUE page que découvrent les URL — une app neuve y entre seule, une page sans
      cadenas se saute en le disant ; dans `centre_layout`, la largeur qui refuse le côte à côte, le titre
      en chemin, la brique qui grandit sous la main.
    - ✅ **La LARGEUR d'un volet se règle** (2026-12-23 ; Fabien : « les volets étant étroits par défaut,
      mais ajustables à volonté ») — premier pas de 4.3, les deux volets du même geste, sur toute page :
      - **le geste** : disposition déverrouillée, on TIRE la frontière du volet ; un simple clic le replie
        toujours. Au clavier, ← et → sur la frontière. Près de la largeur de la page, il la reprend
        (`SNAP`). Figée, la frontière ne se tire plus : le cadenas vaut pour les volets aussi ;
      - **les bornes** : 200 px au moins, 40 % de la fenêtre au plus, et 360 px laissés au centre. Sous
        992 px (contexte étroit), la largeur de la feuille, réglage ignoré ;
      - **gardé avec la disposition** de la page et du compte : `side_panels: {left_panel|right_panel:
        {width}}` (`surfaces.SIDE_PANELS`, `SIDE_PANEL_WIDTHS`), effacé par « Par défaut », dit dans
        « Mes agencements » (« Largeur des volets »). Seule, elle ne monte pas la grille à l'ouverture ;
      - **sans saut** : le serveur la pose avant le premier rendu (`_side_panels.html`) ; tout ce qui se
        cale sur un volet lit déjà ses gouttières (§1), rien d'autre n'a changé ;
      - **le même `resize`** que toute brique au contrat, un volet désigné par son nom et en pixels, donc
        l'assistant aussi (`arrange_page_brick`, `get_page_bricks` → `side_panels`) ;
      - ⚠ une largeur par PAGE, comme le reste de l'agencement : élargir l'explorateur sur une page ne
        l'élargit pas sur les autres ;
      - un défaut d'avant, trouvé en jouant le geste : volet gauche replié et palette rangée, la palette
        recouvrait la frontière et le volet ne se rouvrait plus (`wama-page-controls.css`).
      Gardes : `SurfaceLayoutTest` et `LayoutInterfaceTest` (la forme gardée, les bornes, l'accord des deux
      moteurs), `tests_volet` (l'assistant) ; au navigateur, `_side_panel_gestures` dans chaque
      `<page>.layout`, et dans `centre_layout` la largeur au rechargement et la frontière d'une page figée.
    - ✅ **La BANDE d'un volet replié** (2026-12-24, B14 : « réduits en bande ») — replié, un volet ne
      disparaît plus : il se réduit à une bande de 28 px qui porte son nom à la verticale, comme une brique
      trop étroite :
      - **c'est la frontière elle-même, élargie** : le clic, le clavier, le bouton de l'en-tête et la
        mémoire par navigateur sont ceux d'avant. Disposition déverrouillée, tirer la frontière en deçà de
        120 px réduit le volet à sa bande ; tirer la bande le rouvre à la largeur où on la lâche ;
      - ⚠ **B14 disait aussi « le repli par la frontière disparaît »** : le CLIC est gardé. Figée, la
        frontière est le seul geste qui replie un volet ; le retirer aurait enlevé un usage ;
      - **sur un écran étroit** (sous 992 px), pas de bande : deux prendraient 56 px des 390 d'un
        téléphone ; la trace fine reste ;
      - le volet gauche replié, la palette rangée en tient la place : il n'a pas de bande tant qu'elle y est ;
      - la marge commune vaut la bande (`--wama-panel-band`) : le centre, l'en-tête, les briques épinglées
        et la page 3D suivent sans une ligne.
      Gardes : `tests_panel_toggle` (les marges, par contexte) ; au navigateur, `_side_panel_gestures`
      dans chaque `<page>.layout`.
    - ✅ **Un VOLET va à tout bord** (2026-12-24 ; B14 : « déplaçables (en dessous, comme Ableton) ») —
      fin de 4.3, les deux volets des mêmes gestes, sur toute page qui se range :
      - **les gestes d'une brique** : le volet se tire par son TITRE jusqu'à la zone d'un bord (la même
        zone, la même pastille « Épingler en bas de la fenêtre ») ; l'ÉPINGLE de son titre en ouvre le
        menu, au clavier aussi. Figée, la page ne les offre pas ;
      - **en haut ou en bas, il devient une bande** : la zone centrale reprend toute la largeur ; les
        sections du volet droit s'y rangent CÔTE À CÔTE et s'y retaillent, comme au centre ; sa frontière
        règle sa HAUTEUR (120 px au moins, 40 % de la fenêtre au plus, 240 px laissés au centre) ; replié,
        il se réduit à une bande de 28 px couchée ;
      - ~~un seul volet par bord : posé sur le bord de l'autre, ils échangent leurs places~~ — un choix fait
        ici, retiré le 2026-12-25 (`R328`) : « Les volets sont des briques comme les autres », plus bas ;
      - **les sections que la page masque** (l'aperçu, les infos, tant qu'aucune card n'est choisie) ne
        prennent pas de part de la bande ; celle qui se montre prend la sienne à son rang, et la rend en
        se retirant (`WamaLayout.joinRow`, `leaveRow`) — au colonne près : les parts arrondies dérivaient
        d'un cran à chaque card regardée, la rangée se souvient désormais de ce qu'elle était
        (`rowMemory`, trouvé par la série des 32 pages) ; de retour en colonne, l'ordre d'avant ;
      - **gardé avec la disposition** : `side_panels: {left_panel|right_panel: {width, height, edge}}`
        (`surfaces.SIDE_PANEL_EDGES`) ; posé avant le premier rendu
        (`WamaPanelsContext.edges`), donc sans saut ; dit dans « Mes agencements » ;
      - **`pin` au contrat**, avec un volet pour objet : l'assistant l'a donc aussi
        (`arrange_page_brick`, `get_page_bricks` → `side_panels[].edge`) ;
      - **ce qui se cale sur un volet lit une gouttière par BORD** (`--wama-left-gutter`,
        `--wama-right-gutter`, `--wama-top-gutter`, `--wama-bottom-gutter`) : le centre, les briques
        épinglées, la palette et la page 3D suivent ;
      - la card d'entrée dit où est le volet (« Réglages : volet du bas », `data-wama-panel-where`) ;
      - **sous 992 px**, chaque volet est à son propre bord : l'écran n'a pas la place d'une bande.
      Gardes : `SurfaceLayoutTest`, `LayoutInterfaceTest` (bornes, échange, rang des sections masquées,
      accord des deux moteurs), `tests_panel_toggle` (les gouttières), `tests_volet` (l'assistant, sur
      chaque page) ; au navigateur, `_side_edge_gestures` (11 gestes) dans chaque `<page>.layout`.
    - ✅ **4.4, les sections du volet GAUCHE en briques** (décision de Fabien du 2026-12-17, plus haut),
      en trois pas prouvés séparément :
      - ✅ **(a) un arbre par section** (2026-12-24) — l'explorateur était UN arbre jsTree : une section n'en
        était qu'un nœud, qu'aucune disposition ne pouvait prendre. Chaque racine que rend le serveur
        (`filemanager/views.py::build_file_tree`) a le sien, dans le conteneur que le gabarit lui donne
        (`[data-fm-section]`) : « Mes fichiers », « Dossiers connectés » (jusque-là rangés dans « Mes
        fichiers »), « Applications ». `FileManager.tree` répond pour tous sous les noms de jsTree. L'usage
        ne change pas : un seul appel pour le squelette, une seule sélection (Ctrl en garde plusieurs,
        d'une section à l'autre ; Maj reste dans la sienne), la recherche retire une section qui ne trouve
        rien quand une autre trouve, rien ne se glisse d'une section à l'autre, l'état plié gardé par le
        navigateur est repris. Gestes de nuit : `check_tree_send_to_menus` (`_section_verdicts`) ;
      - ✅ **(b) une ZONE par volet** (2026-12-24) — l'agencement connaissait le centre (`grid`) et un seul
        volet (`panel`, le droit : ce nom reste, des dispositions gardées le portent). Il en connaît un
        par volet (`WamaLayout.SIDE_ZONES`, `surfaces.SIDE_ZONES` : `panel` → `right_panel`, `left` →
        `left_panel`), aux MÊMES règles — une colonne contre un bord vertical, 48 quand SON volet est
        une bande, rang des masquées, hauteur par nature, dépôts, frontières — dans la page, dans le
        moteur sans écran et au serveur. Une page sans brique à gauche ne change en rien : photo du
        moteur avant / après sur 27 dispositions et 3 857 gestes, zéro différence. Garde : un MIROIR
        (`test_the_two_side_panels_carry_their_bricks_under_the_same_rules`) — les mêmes gestes, volets
        échangés, donnent la même disposition ;
      - ✅ **(c) les sections en BRIQUES** (2026-12-24) — « Mes fichiers » (la zone de dépôt et l'adresse
        comprises), « Classeurs », « Dossiers connectés » (son bouton compris), « Applications » : quatre
        briques du registre, et le volet la brique COMPOSÉE qui les contient (`surfaces.EXPLORER_BRICK`,
        `contains`). Une section neuve = une brique dans cette liste et sa marque dans
        `filemanager/sidebar.html` (`data-wama-brick`) ; ses emplacements s'en déduisent
        (`volet.left_slots`), sur toute page qui se range :
        · tous les gestes, sans une ligne de plus : ranger, imbriquer, superposer, replier, retirer, passer
          au centre et en revenir ; volet en haut ou en bas, les sections côte à côte ;
        · ce qui défile est le volet, jamais une section ; la recherche et le titre restent en tête ;
        · les sections ne quittent pas `#filemanager-tree` : menus, sélection, recherche et glisser sont ceux
          d'avant (rejoués sur une page disposée, en colonne et en bande) ;
        · l'assistant : `arrange_page_brick(…, zone='left')` ;
        · ⚠ **la palette rangée recouvrait tout le volet gauche**, donc ses briques : elle en prend le BAS
          (45 %), l'explorateur garde le haut ; volet replié, elle en tient toute la place, comme avant ;
        · une page JAMAIS disposée ne change pas *(plus vrai depuis le 2026-12-26 : les deux se lisent pareil,
          « UNE SEULE ALLURE » plus bas)*. Disposée, l'explorateur y suit l'ordre des briques : la zone
          de dépôt défile avec « Mes fichiers » au lieu de rester en tête.
        Gardes : `test_the_left_panel_is_the_explorer_brick_and_every_piece_is_in_one_of_its_bricks`, le geste
        de l'assistant dans les trois zones ; au navigateur, dans chaque `<page>.layout`, les gestes communs
        joués sur la troisième zone et `_explorer_gestures` (contre-épreuves : la palette remise sur tout le
        volet, la recherche que la brique ne suit plus, une marque retirée → rouges).
        ✅ **Corrigé le même jour, vu en rejouant TOUTES les pages** : dans une brique étroite, le titre passe sur
        deux lignes et la brique ne se recalait pas — elle défilait de 3 px en elle-même. Le titre se guette
        comme le contenu (`watchContent`), dans toute zone ;
      - ✅ les pages d'ÉDITION et les pages sans volet droit l'ont depuis la marche 5 (2026-12-24, ci-dessous) ;
      - ✅ *(livrée le 2026-12-28, « Mes classeurs, puis Mes fichiers » plus bas)* la section « **médiathèque** », citée par la décision, n'existait PAS dans l'explorateur
        (constat du 2026-12-24 : `build_file_tree` rend trois racines, aucune médiathèque) : elle est à
        construire, comme « Projets » (`WAMA_COLLABORATION §4.9`). Les « Classeurs » s'y sont ajoutés le
        2026-12-24.
    - ✅ **4.5, les trois briques MÈRES d'une page** (2026-12-24 ; décision de Fabien du 2026-12-21 : « les briques
      mères sont les volets et la zone centrale, aux mêmes dimensions par défaut, déplaçables et
      redimensionnables ») — « Zone centrale », « Panneau » et « Explorateur » sont au registre, une par zone de
      la disposition (`surfaces.MOTHER_BRICKS`), et chacune CONTIENT ce que sa zone porte : lu des emplacements
      (`volet.CENTRE_BRICKS`, `PANEL_SLOTS`, `left_slots`), jamais écrit deux fois. Ce que la décision demande :
      · *redimensionnable* : la frontière d'un volet est celle du centre (4.3) ; la tirer retaille les deux ;
      · *déplaçable* : le centre est ce que les volets laissent ; passer un volet d'un bord à l'autre le déplace ;
      · *mêmes dimensions par défaut* : une page jamais disposée ne change pas ;
      · *qui défile* : la mère, seule (règle du 2026-12-23 plus haut) ;
      · *toujours là* : une mère ne se retire ni ne s'ajoute ; la palette le dit. Ses touches sont celles de ses
        filles, chacune à sa ligne : l'aide des pages ne change pas.
      Garde : `test_every_zone_of_a_page_is_a_mother_brick_that_contains_what_it_carries`.
    - ✅ **Corrigé le 2026-12-24, relevé la veille** : une brique du volet qui n'a rien à montrer (l'aperçu, les
      versions, l'historique, sans card choisie) garde la rangée qu'elle avait en se retirant, alors
      que les autres remontent ; `describe` et `layoutNow` la rangent donc trop bas (avatarizer :
      `actions` avant `versions`). La page montrée est juste (`rankOf` lit la disposition gardée), mais
      un geste fait à ce moment garderait ce rang-là. Une masquée garde désormais son RANG, à une place
      que rien n'occupe (`WamaLayout.holdHidden`), dans ce que la page dit comme dans ce qu'elle garde.
- ✅ **Marche 5, le CADRE déclaré par la page** (2026-12-24) :
    - **une page dit ce que WAMA met autour d'elle** : `volet(header=…, left=…, footer=…)`, dans la déclaration
      qui portait déjà le volet droit — aucune seconde. Une partie masquée n'est pas rendue et rend sa place
      (`body[data-hides~=…]`, `wama-panel-toggle.css`) ; une page qui ne dit rien garde le cadre entier. Premier
      emploi : les constellations (sans pied ; intégrées à la présentation, sans aucun cadre), qui le masquaient
      par leurs propres règles de style. La copie du bloc d'en-tête d'`app_modern_base.html` est retirée ;
    - **l'explorateur est en briques sur TOUTE page** qui se dispose : les pages sans volet droit (médiathèque,
      pages de compte…) et les pages d'édition, par la même brique (`WamaLayout.explorerBricks`). Une surface
      ne le déclare pas : ce qui dispose lit `surfaces.page_slots`. Jamais disposée, une page d'édition garde
      son explorateur tel quel, place pour place ; il entre dans ses briques au premier « Modifier ».
      `arrangeable=False` reste le seul refus (Cam Analyzer, marche 7) ;
    - ✅ **perte corrigée en route** : plusieurs pages partagent une disposition sans montrer les mêmes briques, et
      un geste sur l'une effaçait les places, compositions et onglets des briques qu'elle ne porte pas. Ils
      repartent tels quels (`WamaLayout.elsewhere`). Limite : une composition qui mêle une brique absente et des
      présentes perd l'absente, qui garde sa place propre ;
    - ✅ **corrigé dans le moteur** : une brique revenue à l'écran plus basse que son titre se mesurait trop court
      d'une rangée et défilait en elle-même (`refit`).
    Gardes : `PageFrameTest`, `test_every_page_with_the_explorer_arranges_it…`,
    `test_what_a_page_does_not_carry_stays_in_the_layout_it_shares` ; au navigateur `check_surface_layout`,
    `<page>.layout` (la médiathèque n'est plus sautée ; `_absent_panel_kept`), `accounts.constellation.ui` (dont le
    compte, faux depuis que les pré-inscrits sont masqués, est réparé).
- ✅ **Marche 6, la card composée** (2026-12-24) — décisions du 2026-12-10 et du 2026-12-14 :
    - **les mêmes gestes que sur une page**, sur les parts d'une card : glisser une part par son nom vers un côté
      d'une autre — ou de la brique mère dont c'est aussi le bord (`WamaLayout.levelAt`) —, replier, retirer,
      remettre, tirer une frontière ; sans glisser, le menu de la part. Côte à côte, une part garde sa largeur.
      Les prises se montrent par « Organiser les cards » (menu des densités) ou quand le cadenas de la page est
      ouvert ; une frontière se tire toujours (niveau « redimensionner ») ;
    - **une seule disposition, un seul chemin** : la card est une « page » de clé `card` (`card_layout.CARD_PAGE`)
      au même format que les autres. Garder, « Par défaut », partager, proposer, valider et l'outil de
      l'assistant (`arrange_page_brick(page='card')`) sont ceux de toute page ;
    - **rendue en CSS par le serveur** (`card_layout.card_css`) : une grille dont les colonnes sont les
      frontières de l'arbre, les mêmes pour toutes les cards. Une card de 760 px ou moins garde ses paliers :
      ce qui est retiré ou replié s'y applique, et sous 430 px les parts s'empilent dans l'ordre de
      l'agencement, aperçu compris (`card_layout.NARROW_BELOW`, le seuil de `wama-card-v3.css`) ;
    - **corrigé dans le commun, en route** : sans écran, `nest` refusait une brique déjà dans la composition
      visée (`wama-layout-headless.js`) ; `remove_brick` annonçait retirée une brique qui ne se retire pas.
    Limites écrites : seules les LARGEURS se règlent dans une card ; ni onglets ni épinglage de ses parts ; un
    agencement parti de « Compact » montre ses étiquettes et son en-tête. ⏳ Une variante par état (décision du
    2026-12-14 : « peut dire »), l'aperçu en onglets par process, le dessin « Studio » de la bande. Les points
    « Décision de Fabien attendue » de `CARD_DESIGN §11.8` ne sont pas construits.
    Gardes : `CardArrangementTest`, `PageBrickTest` ; au navigateur `<page>.card_layout`, un par page à cards.
- **Ce qui reste du chantier après la marche 5** (constat du 2026-12-24) :
  - ✅ **marche 6** : la card composée, d'abord prévue dans une session DÉDIÉE (2026-12-23), faite dans la suite
    de ce chantier (Fabien, 2026-12-24 ; point ci-dessus) ; ce qu'elle demandait au moteur est livré (`WamaLayout.composed`, onglets et repli dans une composition) ;
  - **marche 7, les apps du Lab** : portage dans une session FRAÎCHE (Fabien, 2026-12-24). **Face Analyzer** : ses résultats sont déjà en briques (surface `face_analyzer.analysis`). Ses trois
    pages écrites à la main (accueil, vidéo, temps réel) ne se découpent pas en briques telles quelles : elles
    passent à la file commune et à la page Direct (décisions du 2026-10-29 et du 2026-11-25). C'est un PORTAGE
    D'APP (`/port-app` : modèle, schéma, file, routes), pas un travail d'agencement ;
  - **marche 7, Cam Analyzer** : même nature, bien plus gros, et l'app est en cours de modification par une autre
    session ; `arrangeable=False` jusque-là.
- ⏳ **QUESTIONS OUVERTES, à reprendre avec Fabien à la FIN du chantier** (2026-12-24 : *« On reviendra sur
  toutes les questions à la fin du chantier. On les note bien. C'est à tester à l'usage. »*). Rien ne se
  construit dessus d'ici là :
  1. ✅ **un seul volet par bord** : tranchée le 2026-12-25 et livrée dans la foulée. Fabien : *« je ne comprends pas,
     ce sont des briques UI comme les autres qui doivent avoir les comportements des briques UI. Pourquoi c'est
     différent ? »*, puis son GO — « Les volets sont des briques comme les autres », plus bas ;
  2. **la taille et le bord d'un volet sont gardés par page ET par compte** (4.3), pas une fois pour toutes
     (Fabien, 2026-12-25 : « je ne suis pas sûr encore ») ; ✅ **décidé le 2026-12-27 : par PAGE**, « pour garder la
     flexibilité » — c'est ce qui est construit. Reste ce que « page » veut dire pour celles qui partagent une clé
     (`/common/…`, `accounts`, model manager, Studio) : le blocage 1 de la cartographie du portage, plus bas ;
  3. ✅ **la forme de la palette rangée** : tranchée le 2026-12-25, la proposition ci-dessous acceptée et livrée le
     jour même (« La palette est une brique », plus bas). Elle était SOUS l'explorateur (45 % du volet, sans onglet) ;
     avant le 2026-12-24 elle le recouvrait entier. Fabien : *« j'ai peur que ce ne soit pas esthétique […]
     Est-ce une imbrication superposée à onglets (filemanager + palette) ou une brique UI l'une au-dessus de
     l'autre ? […] Comment faire ça au mieux ? »* Le partage était un correctif : recouvert, l'explorateur
     cachait ses briques au moment de les déplacer. Proposé : la palette devient une vraie brique du volet
     gauche, en ONGLET avec l'explorateur par défaut, que les gestes communs mettent dessous, ailleurs ou en
     flottant (la flottante reste la décision du 2026-12-01). À régler alors : l'onglet survolé s'ouvre pendant
     un glisser ;
  4. ✅ **les niveaux de manipulation** : tranchés le soir même (*« Ok pour les quatre niveaux et le
     redimensionnement libre »*) et livrés — le point suivant. Reste à JUGER À L'USAGE : le positionnement
     libre, cadenas fermé (les déplacements accidentels). L'essayer se fait en un mot, `surfaces.LOCKED_LEVEL`
     (et son jumeau de l'interface, `ARRANGING`, que la garde compare) ;
  **Retour en arrière**, vérifié le 2026-12-24 à sa demande : les sept commits des volets et du centre en briques
  (`5a2f5fdf1` à `1b514fe24`) s'annulent sans conflit sur le HEAD du jour, et le code d'avant relit une
  disposition gardée par celui d'aujourd'hui (les briques qu'il connaît ; il ignore le volet gauche, les bords et
  les tailles). Son verdict à l'essai : *« c'est du bon boulot. ça me plaît dans le fonctionnement. »*
- ✅ **L'AIDE DU CADENAS EST COURTE** (2026-12-25, accord de Fabien) : à l'ouverture, la page n'affiche plus le texte
  entier des gestes (une vingtaine de lignes, qui la couvraient neuf secondes) mais `surfaces.LAYOUT_HINT`, deux
  phrases : tirer par le titre, retailler par le bord, le reste dans l'aide de la page. `LAYOUT_HELP` reste le texte
  complet, montré par l'aide (« ? ») et dit par l'assistant. Gardes : `tests_volet`, `common.page_controls` (deux
  lignes au plus à l'écran, l'aide garde tous les gestes) ;
- ✅ **LA PALETTE EST UNE BRIQUE, EN ONGLET D'UN VOLET** (2026-12-25, accord de Fabien) — et avec elle un geste que
  toute brique gagne :
    - **un volet a des ONGLETS** : un panneau lâché sur le TITRE d'un volet s'y superpose (« Superposer à
      « Explorateur » »), comme sur le titre d'une brique. L'onglet ouvert prend toute la place sous le titre ; le volet
      garde ses briques derrière lui. Mêmes voies que partout : le glisser, l'épingle (« En onglet du volet gauche »,
      « … droit »), le clavier, l'assistant (`pin` avec `side='left_panel'`, `showTab`) ;
    - **un onglet fermé s'ouvre quand un glisser s'y attarde** (0,6 s) : ce qu'il montre se vise ensuite. C'est ce qui
      laisse glisser une brique de la palette vers l'explorateur ;
    - **ce qui est gardé** : `docked` sous le nom du volet (une seule rangée), et `side_panels.<volet>.front`, l'onglet
      ouvert — un état de LECTURE, hors de la marque de la disposition (`volet.layout_mark`). La place de départ se
      DÉCLARE (`PanelSlot.dock`, lue par `WamaLayout.homeDocks`) : gardée seulement quand le compte en change ;
    - **la palette** (`brick_palette` au registre, `volet.left_slots`) n'existe qu'avec la disposition modifiable : figée,
      son onglet se retire, les autres se lisent encore. Une brique de volet n'a ni hauteur à tirer ni repli ;
    - **la flottante reste** (décision du 2026-12-01), par un bouton de son titre ; sa fenêtre à elle est celle de toute
      brique, par l'épingle. « Par défaut » la remet derrière l'explorateur.
    Gardes : `CentreBricksTest.test_a_brick_is_a_tab_of_a_side_panel_and_the_palette_starts_there` (quatre
    contre-épreuves rouges), `Docks.put` et `homeDocks` sous V8 (`tests_surfaces`) ; au navigateur
    `_side_tab_gestures` (`common.panel_layout` 33/33 ; contre-épreuves : l'attente neutralisée, l'onglet qui ne passe
    plus devant → rouges) et `_windowed_palette_gestures` (`common.surface_palette` 25/25).
- ✅ **LES VOLETS SONT DES BRIQUES COMME LES AUTRES** (2026-12-25, GO de Fabien) — ils se placent par les gestes d'une
  brique épinglée, au lieu d'échanger leurs places :
    - **au même bord, l'un CONTRE l'autre** : lâché sur la moitié du volet visé, avant ou après lui (« À côté de
      « Explorateur » ») ; tiré au bord déjà pris, du côté du centre. Le centre commence à la somme des deux ; chacun
      garde sa frontière, qui se tire et se replie sans toucher l'autre — il glisse avec elle ;
    - **en ONGLET l'un de l'autre, dans les deux sens** : lâché sur le titre, il rejoint la barre d'onglets, où l'on
      passe de l'un à l'autre (et à la palette). Tiré par son onglet, il en ressort. Ce qui rouvre un volet (un bouton,
      l'assistant) met son onglet devant ;
    - **dans une AUTRE FENÊTRE**, par le menu de l'épingle : ses sections et ses onglets avec lui ; la page reprend la
      place, « Remettre dans la page » le rend à son bord ;
    - **ce qu'un volet ne montre pas n'offre rien** : derrière l'autre onglet ou dans une autre fenêtre, ses sections ne
      se visent pas (`inSight`) ; l'onglet où l'on s'attarde s'ouvre d'abord ;
    - **mêmes voies que partout** : le glisser, le menu, le clavier, l'assistant (`pin`, avec `target` et `index: 0`
      pour « avant » ; `superpose` ; il ne peut pas ouvrir de fenêtre, il faut un navigateur) ;
    - **ce qui est gardé**, dans les mots déjà là : `side_panels.<volet>.edge`, `inner` (celui des deux qui est du côté
      du centre), et `docked` sous le nom du volet qui le porte. Posé avant le premier rendu (`data-panels-inner`,
      `data-left-tab`…), donc sans saut ; la fenêtre ouverte n'est pas gardée, comme pour une brique.
    **Deux exceptions gardées**, dites à Fabien avant son GO : un volet se REPLIE et ne se retire pas de la page ; sous
    992 px, chacun est à son propre bord et un seul s'ouvre à la fois. Aucune brique ne FLOTTE aujourd'hui hors la
    palette (décision du 2026-12-01) : un volet non plus.
    Gardes : `tests_surfaces` (moteur commun sous V8), `tests_panel_toggle` (place posée, marges, bascule),
    `tests_volet.test_the_assistant_arranges_any_page_by_the_gestures_of_the_page` ; au navigateur, sur toute page qui a
    ses deux volets, `_side_edge_gestures` et `_side_places_gestures` (scénarios `<page>.layout` : describer et
    transcriber 77/77, model manager et Studio 66/66). Neuf contre-épreuves rouges, dont deux au navigateur. Trouvé
    en route : la pose des volets annonçait un `resize` même quand aucun ne bougeait, ce qui fermait le menu qu'on
    venait d'ouvrir (`common.surface_palette`) ; `WamaPanels.place` n'annonce plus que ce qui a changé.
- ✅ **LES QUATRE NIVEAUX DE MANIPULATION** (2026-12-24, décision de Fabien : *« Différents niveaux de
  manipulation des briques UI », « pas seulement tout ou rien »*) — le premier usage du seul verrou à options
  (décision 5 du 2026-12-21) :
    - **une échelle** : rien, redimensionner, déplacer, tout (`surfaces.ARRANGE_LEVELS`) ; chaque niveau permet
      aussi les précédents, et seul le dernier fait entrer ou sortir une brique de la page ;
    - **la PAGE déclare le sien** : `Surface.arranging`, ou `arranging` dans l'entrée de l'app (`APP_CATALOG`),
      tous deux portés par le manifeste ; sans rien dire, « tout ». « Rien » est pour une application finie : ni
      cadenas, ni poignée, la disposition par défaut pour tous ;
    - **cadenas fermé, on redimensionne quand même** (`surfaces.LOCKED_LEVEL`) : bords des briques, frontières
      d'une composition, lignes épinglées, volets. Déplacer, superposer, épingler, retirer, ajouter demandent le
      cadenas ouvert ;
    - **une page JAMAIS disposée se redimensionne aussi**, sans rien changer tant qu'on n'a pas tiré : une poignée
      se montre au survol d'un bord (`wama-edge-grip.js`) ; au premier bord tiré, la page passe en briques à cette
      taille, figée. Au doigt, qui fait défiler, on ouvre d'abord le cadenas ;
    - **une seule règle** : `WamaLayout.NEEDS` dit le niveau que chaque geste demande, `may(layout, geste)` répond
      pour la grille, la maquette dockview et le moteur sans écran ; au serveur, `volet.lets_arrange` tient les
      écritures (page, assistant, retrait, ajout, palette), et `volet.beyond_level` la LECTURE : une disposition
      gardée qui dépasse le niveau de la page (il a baissé depuis) n'est pas servie, la déclarée l'est. Les cards
      d'une page suivent son niveau (`card_state(user, page)`) ;
    - **les réglages d'une BRIQUE sont quatre** : `removable`, `movable`, `resizable` (sorti de `movable`),
      `dockable` (déclaré par le script du transport jusque-là, au registre désormais). ⏳ L'axe « être poussé »
      n'a aucun besoin réel à ce jour : il n'est pas construit. ⏳ Le verrou SYSTÈME et celui de l'utilisateur
      brique par brique non plus : la source d'aujourd'hui est la page.
    Gardes : `test_a_page_says_what_it_lets_be_arranged_frozen_and_open`,
    `test_a_page_lets_its_bricks_be_arranged_up_to_the_level_it_says` ; au navigateur, sur toute page
    (`<page>.layout`) et sur les pages d'édition (`check_surface_layout`) : la première poignée, le cadenas fermé, la
    page fermée.
- ✅ **CE QUE LA REVÉRIFICATION À NEUF A TROUVÉ** (2026-12-24, deux passes d'un relecteur qui n'avait pas vu le
  chantier : 31 points, aucun bloquant). Corrigé, chaque point avec sa garde :
    - **une page ouverte n'écrase plus ce qui a été rangé AILLEURS** (un autre onglet, l'assistant). Une page envoie
      sa disposition ENTIÈRE : son geste suivant effaçait l'autre rangement sans un mot. Elle renvoie désormais la
      MARQUE de ce qu'elle a lu (`volet.layout_mark`) ; si ce n'est plus ce qui est gardé, `volet.keep_sent` n'écrit
      rien et la page dit de recharger. Pages d'app, d'édition et cards : la même fonction. L'onglet montré et le
      cadenas n'entrent pas dans la marque ;
    - **un geste s'enregistre, ou dit pourquoi** : les envois se suivent dans l'ordre, une page quittée aussitôt
      envoie son dernier geste, un refus ou un serveur injoignable s'affiche. ✅ **2026-12-31, deux gestes rapprochés** : la page
      quittée entre les deux perdait le SECOND (4 fois sur 4) — envoyé avec la marque d'avant le premier, il était pris pour un
      rangement fait ailleurs. Chaque envoi porte son rang (`settings_order.in_order` sur les trois routes), le serveur reconnaît
      ce que CETTE page vient d'écrire (`volet.arranged_elsewhere`), et le départ vide la file (`sendLine().leave`) ;
    - **Échap pendant un glisser l'annule** (il jouait quand même le lâcher) ;
    - une sœur qui n'a rien à montrer ne compte plus au clavier ; sur un écran étroit, le glisser d'un panneau
      n'est plus proposé ; l'assistant retaille une brique épinglée dans les bornes de l'écran ;
    - **la card** : un geste parti d'une densité part de la card qu'elle MONTRE ; deux gestes rapprochés tiennent
      tous les deux ; derrière une densité, le cadenas ne range pas un agencement qu'on ne voit pas.
    Gardes : `test_an_open_page_never_overwrites_what_was_arranged_elsewhere`, `CardArrangementTest` ; au navigateur,
    `_saving_gestures` et Échap sur toute page (`<page>.layout`), et `<page>.card_layout`.
    ⏳ Relevé, non corrigé :
      - une disposition gardée ILLISIBLE ne bloque plus la page, mais elle retombe en silence sur la déclarée ; ce
        qui y restait lisible (épinglées, retirées, ajoutées, repliées, volets) est perdu ;
      - `pins.apply()` rattache les panneaux épinglés à chaque changement de taille de la fenêtre : un champ en cours
        de saisie y perd le curseur ;
      - les prises d'une card suivent sa place à chaque image (`follow`, `wama-card-layout.js`) tant qu'elles sont
        montrées : coût non mesuré sur une longue file.
- ✅ **Une page DISPOSÉE à plusieurs domaines ne savait plus quel domaine lire** (2026-12-24, mesuré sur
  l'anonymizer) : en briques, la barre d'outils, la progression et la file quittent leur onglet, et deux briques
  communes cherchaient leur domaine PAR l'onglet. Le résumé de la file alternait entre les deux domaines
  (`wama-global-progress.js`), et « Lancer / Effacer la file » lisait les cards des deux (`queue-actions.js`,
  `domainOf` : l'aperçu des fichiers libérés, les cards d'un classeur). Elles lisent désormais la marque de brique
  (`data-wama-brick-domain`). Gardes : `test_an_arranged_page_still_counts_its_shown_domain`,
  `test_a_button_of_an_arranged_page_only_reads_the_queue_of_its_domain`. Les scénarios nocturnes, eux,
  supposent une page jamais disposée : celles qu'un geste coupé a laissées au compte de test sont effacées à
  l'ouverture du suivant (`ui_smoke._drop_left_layouts`).
- ✅ **SIX DÉFAUTS RELEVÉS PAR FABIEN À L'USAGE** (2026-12-25), chacun corrigé au commun et gardé :
    - **un menu déroulant ne fait plus défiler sa brique.** Rogné par la boîte qui défile, il l'agrandissait. UN
      réglage, `wama-app-base.js` : tout menu Bootstrap se place par rapport à la FENÊTRE, dans la couche du
      dessus du navigateur, borné à sa hauteur. Les trois briques qui se donnaient leur propre placement le
      perdent. Gardes : au navigateur, CHAQUE menu de CHAQUE page (`<page>.layout`, `_menus_open_whole`), page
      ouverte puis rangée ; à la source, un placement écrit ailleurs rougit
      (`test_every_menu_is_placed_by_the_one_common_setting`) ;
    - **l'ordre des sections du volet ne change plus au rafraîchissement.** Une section masquée (l'aperçu, les
      infos), absente de la disposition gardée, y revenait à sa rangée DÉCLARÉE, sans rapport avec les hauteurs
      gardées des autres. Elle se range par ses VOISINES déclarées (`WamaLayout.slotRank`, `beforeRank`), et se
      montre d'emblée à sa place. Garde : `_unknown_sections_gesture` (`<page>.layout`) ;
    - **la brique des classeurs est un accordéon** comme les autres sections de l'explorateur
      (`wama-binders.js`) ;
    - **la recherche du volet cherche partout** : classeurs, dossiers repliés et dossiers connectés compris.
      Avant, elle ne filtrait que ce que l'arbre avait déjà chargé, jamais les classeurs. La page filtre ce
      qu'elle montre (`WamaSearch`, ex-`WamaApp.nameAnswers`, §10) et demande le reste au serveur (`filemanager:api_search`, la
      recherche de l'assistant `find_user_files`), qui dit ce qu'il n'a pas pu lire à temps. Garde :
      `_explorer_search_verdicts` ;
    - **« Ajouter à la file » et « Lancer » attendent une entrée** (consigne ou fichier, selon ce que l'app
      exige), dans toutes les apps : `INPUT_MODEL_MATCHING §2`, invariant 4 ;
    - **le temps de chargement** : une page posait des centaines de fois les mêmes questions au catalogue et au
      disque. Elles se posent une fois par page (`common/utils/request_memo.py`, ouverte pour les seules
      lectures) et l'index des modèles ne relit plus chaque ligne. Mesuré sur un compte réel, même page rendue à
      l'octet : composer 5,39 → 3,39 s (2 019 → 397 requêtes), anonymizer 2,77 → 2,08, reader 0,82 → 0,58.
      ✅ *(relevé du 2026-12-26 : livré le 25/12 (`2b7bc07cf`, 12 cards entières puis des coquilles
      complétées) ; reste la lecture d'état des cards.)* Ce qui reste est le RENDU d'une longue file,
      toutes cards d'un coup (88 au composer) : les charger au
      fur et à mesure est proposé à Fabien, pas construit.
- ✅ **VOLETS ET BRIQUES, RELUS À NEUF** (2026-12-26, demande de Fabien : « que tout soit cohérent, parfaitement aligné ») —
  neuf écarts rendus par un relecteur neuf, chacun confronté au code (un infirmé : le seuil de 768 px n'a qu'une
  source, `WamaBrickLayout.narrow`), puis dix par un second, sur la correction elle-même — deux de code, le reste dans la
  cartographie ci-dessous, réécrite. **Corrigés au commun** :
    - **entre 768 et 992 px, un volet s'ouvrait vide.** Deux seuils répondaient à la même question : la grille passe sur
      une colonne à 768 px, les volets passent en étroit à 992. Un volet en onglet se croyait couvert alors que chacun
      était revenu à son bord. UNE réponse pour les volets : `sidesWide` (`wama-brick-layout.js`) ;
    - **« Par défaut » laissait la palette dans le mauvais volet** quand l'explorateur, parti en onglet, l'y avait
      emmenée : tout emplacement qui déclare sa place de départ (`PanelSlot.dock`) y revient ;
    - **ce qui montre un volet le met devant l'onglet qui le couvre** : `WamaPanels.reveal`, que l'avatar de l'assistant
      appelle au lieu de refaire la moitié du geste ;
    - **le menu de l'épingle d'un volet offre « Avant » ou « Après » l'autre** : deux volets du même bord s'inversent au
      clavier, pas seulement à la souris ; l'aide de la page le dit ;
    - **un volet logé chez l'autre ne s'offre plus à rien** (`lodgedIn`) : entre 768 et 992 px, revenu à son bord, il
      proposait à l'épingle d'une brique « En onglet du volet gauche », et la brique partait à droite, chez son hôte ;
    - le refus de retailler un volet en onglet dit pourquoi à l'assistant ; un commentaire disait autre chose que le code.
    **L'explorateur** (relevés de Fabien) :
    - **un dossier replié le reste au rechargement.** Le serveur ouvre « Temporaires », et jsTree rouvre ce qui l'était
      mais ne replie jamais rien : l'état gardé par le navigateur passe devant (`asKept`, `filemanager.js`), l'ouverture
      du serveur ne vaut plus qu'à la première visite. Les SOUS-DOSSIERS de « Temporaires » gardent leur état aussi (la
      liste de ce qui se restaure ne les comptait pas, `isRestored`) ;
    - **deux actualisations rapprochées ne replient plus rien** : la seconde attend la fin de la première, et des dossiers
      qui se chargent encore (`reread`) — un arbre vidé pendant qu'il se lit oubliait ce qui était ouvert ;
    - **les traits entre les zones sont revenus.** Cadenas fermé sur une page déjà disposée, les cadres de briques sont
      transparents (voulu : `is-frozen`) et deux traits étaient partis avec leur ancien conteneur : on ne voyait plus où
      finit une zone. Chaque brique porte le sien (`filemanager.css`).
    Gardes, au navigateur : `_side_places_gestures` (`<page>.layout`, describer 82/82), `_explorer_gestures`,
    `_folded_folder_verdict` (`check_tree_send_to_menus`) ; neuf contre-épreuves rouges, chacune sur son geste.
    ⏳ **Relevé, non corrigé** :
      - l'assistant ne replie pas UN volet : `fold_side_panels` agit sur les deux (`arrange_brick` n'admet pour un volet
        que `resize`, `pin`, `showTab`, `superpose`) ;
      - `arrangement` (`volet.py`) nomme les deux volets même sur une page qui n'en rend qu'un ; aucune page touchée
        connue ;
      - « Disposition par défaut » garde l'épinglage d'une brique, sauf pour ce qui déclare sa place de départ : la palette
        posée exprès à un bord revient dans son volet. L'exception est voulue, la règle générale ne la disait pas ;
      - six commits d'avant l'alignement des volets (`6b172f539`, `c45429fba`, `2b7bc07cf`, `935ebb3e0`, `cf3d5690e`,
        `3527f4603`) n'ont été relus à neuf qu'en partie.
    ✅ **Tranché par Fabien le 2026-12-26** : un cadre LÉGER autour des briques, cadenas fermé, sur toute page, avec un
    réglage — livré le même jour, ci-dessous.
  - ✅ **UNE SEULE ALLURE, CADENAS FERMÉ** (2026-12-26, Fabien : « quand je charge la page, j'ai l'impression que tu as
    remis l'esthétique d'avant […] quand je délock/relock le cadenas, je retrouve le retrait augmenté »). Ce n'était pas
    le cache du navigateur : une page jamais agencée ne monte pas la grille ; ouvrir puis fermer le cadenas la laissait
    montée, avec les marges de l'atelier (6 px de gridstack, 1 px de cadre, 9,6 px d'enveloppe), jusqu'au rechargement.
    Mesuré : 11 px de chaque côté dans les volets, 3 px au centre. Les deux états ont désormais UNE définition :
      - `wama-brick-rest.css` : le cadre et le fond (`--wama-brick-edge`, `--wama-brick-ground`), dessinés dans la marge que
        la page avait déjà. Montée ou non, une brique a le même cadre, à la même place, et la même largeur utile ; cadenas
        ouvert, il reste 5 px de plus, ceux des poignées. Les HAUTEURS diffèrent encore de quelques pixels par brique (la
        grille compte en rangées de 11,5 px) : 17 px de décalage au plus sur le Describer, 37 px au bas du Converter ;
      - dans l'explorateur, les pièces d'une brique sont réunies dès le gabarit (`.wama-brick-part`, `sidebar.html`) : la
        zone de dépôt et l'adresse avec les fichiers, le geste qui connecte un dossier avec les dossiers connectés. La zone de
        dépôt défile donc avec l'arbre sur toute page, comme elle le faisait déjà une fois la page agencée ;
      - **l'opacité se règle** (`volet.brick_opacity`, 0 à 100 %, 35 % par défaut) : au Profil, « Apparence », et sur la
        page Agencements, la même pièce (`_brick_opacity.html`) ; elle se voit pendant qu'on la glisse. ~~UNE valeur pour le
        compte, ni par page ni par brique~~ *(remplacé par Fabien le 2026-12-31 : le réglage du compte reste, une brique peut
        avoir le sien — « L'ALLURE D'AVANT… » ci-dessous)*. L'assistant l'a (`set_brick_opacity`) ;
      - **les noms des sections** : « Fichiers », « Classeurs », « Dossiers connectés », « Applications » — ce qu'elles
        rangent, sans possessif (un classeur peut avoir été reçu). Le titre affiché est le nom de la brique au registre.
        Le lien « Mes classeurs », qui se lisait comme un sous-titre, dit « Ouvrir la page des classeurs » (devenu une icône du titre le 2026-12-27).
    Gardes : `test_the_look_of_a_brick_while_locked_is_one_setting_of_the_account`, l'ordre et les noms dans
    `test_the_left_panel_is_the_explorer_brick_and_every_piece_is_in_one_of_its_bricks` ; au navigateur,
    `common.page_controls` (l'allure avant et après le cadenas, `_opacity_gestures`).
    ⚠ Une page à domaines (Imager, Anonymizer) garde le titre « File d'attente images » entre deux cadres tant qu'elle
    n'est pas montée ; montée, il est dans celui de sa barre.
  - ✅ **LES QUATRE SECTIONS DE L'EXPLORATEUR SE LISENT PAREIL** (2026-12-27, Fabien : « L'esthétique de Classeur n'est pas
    tout à fait consistante […] vérifie bien tout ce qui diverge »). Mesuré avant : les Classeurs avaient une flèche de
    18 × 11 px (24 × 24 ailleurs), un titre 24 px plus à gauche, des lignes plus petites et plus serrées ; trois couleurs
    d'icône ; trois façons d'ajouter, une seule section qui menait à sa page, un seul titre qui se repliait d'un clic.
      - **un titre, une géométrie** : les Classeurs prennent les formes de jsTree (`jstree-ocl`, `jstree-anchor`,
        `jstree-no-dots`), dans tous les thèmes ; une ligne de classeur se tient comme une feuille d'arbre, 24 px par
        niveau ; l'icône d'un titre a la couleur que le MENU donne à sa page (Fabien, le même jour : « alignées avec leur
        couleur dans les menus »), lue là où le menu la déclare (`UIBrick.color`) ;
      - **ce qu'un titre offre est DÉCLARÉ par sa brique** (`UIBrick.adds`, `UIBrick.page`, rendus par
        `{% brick_title_actions %}`) : un petit « + », puis l'icône qui ouvre la page de gestion, sur la ligne du titre —
        la médiathèque, les classeurs, les connexions (ouvertes sur la famille des dossiers), les applications. Les lignes « Connecter un
        dossier… » et « Ouvrir la page des classeurs » sont parties ; sans dossier connecté, la section le dit ;
      - **un clic sur un titre replie sa section**, partout ; un titre ne se choisit plus ;
  - ✅ **« MES CLASSEURS », PUIS « MES FICHIERS »** (2026-12-28 ; l'idée de Fabien du 27, décidée le lendemain, qui referme
    `brique-fichiers-imbriquee`) : *« que les briques mères portent "Mes classeurs", "Mes fichiers" […] comme les pages sur ce
    qui appartient à l'utilisateur ; les sous-briques, elles, ne portent que leur intitulé »*.
      - **une brique MÈRE nommée**, dans le volet comme en briques : « Mes fichiers » (`surfaces.FILES_BRICK`) contient
        « Temporaires » (`my_files`), « Dossiers connectés », « Applications » et « Médiathèque » (`media_files`, neuve). Son
        titre replie ou déplie ses filles ; en briques, il la TIRE d'un bloc, et une fille en sort seule par le sien. Dans la
        disposition gardée, une composition de rangées peut porter un `name`, la clé de sa mère : elle le garde tant que
        deux de ses filles sont ensemble. Les CLÉS n'ont pas changé : une disposition gardée reste lisible ;
      - **la page repart de cette composition** (`volet.side_nests`, `served_layout`), et cela seul n'est pas un agencement.
        ⚠ Un compte qui avait déjà rangé ces briques garde SA disposition : elles y restent séparées jusqu'à « Disposition
        par défaut » ;
      - **« Temporaires »** : le niveau de trop de l'arbre a disparu ; son « + » ouvre le dépôt en fenêtre (zone et adresse),
        et lâcher un fichier sur la section dépose toujours directement ;
      - **« Médiathèque »** : une branche par nature, cherchée avec le reste, chaque fichier se glisse vers une card ou une
        app. Rien ne s'y renomme ni ne s'y supprime : c'est la page qui le fait. Son « + » et un fichier lâché dessus
        ouvrent la MÊME card d'ajout, dans la fenêtre de la médiathèque, sans changer de page ;
      - **« Applications »** : son « + » demande un métier ou une app qu'on n'a pas (`accounts/access_options.py`,
        `wama-access.js`), et n'est là que s'il en reste à demander. Le niveau « Bac à sable » montre les apps qu'on peut y
        utiliser ; qui développe y a un « + » pour créer une app (`sandbox.creation_choices`, l'outil `dev_sandbox`), le même
        au sous-menu de l'en-tête. ⚠ Une app créée n'apparaît qu'après une relance de WAMA ;
      - le menu des applications a pris l'icône de la brique (`fa-th-large`, Fabien : *« l'icône du menu rappelle celle de
        Modeler »*) ; « Temporaires », qui n'a pas de page, déclare sa teinte (`UIBrick.tone`) ;
      - lire et modifier sont deux droits : l'explorateur lit ce que la personne peut désigner
        (`filemanager.is_path_readable`), il ne modifie que ses fichiers (`is_path_allowed`) ;
      - trouvé par le geste du navigateur : le titre de la mère était un `button`, que la grille refuse de tirer ;
      - **relu à neuf le soir même**, corrigé avant toute mise en service : le droit de LIRE se jugeait sur un chemin et en
        ouvrait un autre (un administrateur lisait hors de `media/` ; « Envoyer vers » l'avait avant) ; l'arbre insérait les
        noms en HTML (`force_text`, qui vaut pour toutes les sections) ; « Ajouter au RAG » refusait un fichier de sa
        médiathèque ; un fichier à la fois sortie d'app et média gardé se retrouve de nouveau dans ses deux sections. Gardes :
        `test_no_account_reads_outside_the_media_tree`, et trois gestes de `media_library.explorer` ;
      - ✅ la card du **Composer** ne déborde pas (constat corrigé le 2026-12-29) : la ligne de ses process défile de côté, exprès
        (décision du 2026-12-10, `wama-card-v3.css`). C'est `common.layout.screens` qui ne le savait pas. Un défilement voulu se
        DÉCLARE désormais dans son gabarit (`data-scrolls-aside`), et le contrôle exige que son cadre, lui, tienne dans l'écran.
  - ✅ **UN GROUPE FAIT À LA MAIN PEUT PORTER UN NOM** (2026-12-29 ; Fabien : *« l'imbrication […] juxtapose les briques les unes en
    dessous des autres, mais n'a pas créé de brique mère portant un onglet de nom »*) :
      - **pourquoi « Mes fichiers » manquait chez lui** : une disposition gardée nomme CHAQUE brique ; la sienne datait d'avant la
        composition, elle l'emportait. Sa ligne en base n'est pas touchée : c'est la LECTURE qui répare. Les filles d'une mère
        réunies dans un même groupe le lui rendent, titre compris, même faites à la main (`surfaces._name_nest`) ; une disposition
        gardée avant que la mère existe la reçoit (`_before_nest`) ;
      - **à la main** : cadenas ouvert, déposer une brique sur le BORD d'une autre les imbrique ; l'étiquette « Nommer ce groupe » du
        premier titre lui donne une barre à son nom, par où on le tire ; le crayon la renomme, un nom vide l'enlève. Le nom est un
        `title` de la composition (40 caractères), gardé avec la disposition, à côté du `name` d'une mère du registre ;
      - un groupe sans nom reste sans barre : ceux qui existent ne changent pas d'allure ;
      - ⏳ deux bords connus : un groupe nommé remis en onglets ou côte à côte perd son nom (seule une pile de rangées en porte
        un) ; et ajouter une brique à une mère du registre regroupera chez les comptes qui avaient séparé ses filles sans en
        changer l'ordre (`_before_nest` lit « une brique manque » comme « disposition d'avant ») ;
      - geste `rename` au contrat (`WamaLayout.CONTRACT`), donc à l'assistant (`arrange_page_brick(..., title=…)`).
    Gardes : `test_a_group_made_by_hand_has_a_title_of_its_own`,
    `test_a_layout_kept_before_the_mother_brick_still_receives_it` ; au
    navigateur, `_group_name_gestures` (`common.surface_layout`).
    Gardes : `test_the_left_panel_is_the_explorer_brick_and_every_piece_is_in_one_of_its_bricks`,
    `test_a_mother_brick_keeps_its_name_while_two_of_its_daughters_are_together`,
    `test_the_media_library_is_a_section_read_and_never_changed_from_here`, `test_one_window_says_all_that_is_left_to_ask`,
    `test_the_sandbox_has_its_own_level_in_the_explorer` ; au navigateur, `common.page_controls`, `common.surface_layout`
    (`_mother_block_gestures`), `media_library.explorer`, `common.access_windows`.
  - 🧭 **CARTOGRAPHIE : TOUT CE QU'ON PEUT FAIRE ENTRER DANS WAMA** (2026-12-28, demande de Fabien ; lue dans le code, page par
    page, avant le concile du bloc suivant) :

    | ce qui entre | où, aujourd'hui | fenêtre appelable d'ailleurs ? | qui |
    |---|---|---|---|
    | fichiers, dossier, adresse | « Temporaires », et la card d'entrée de chaque app | ✅ | compte |
    | classeur, projet | « Mes classeurs » | ✅ | compte |
    | dossier connecté (réseau, nuage) | « Dossiers connectés », « Mes connexions » | ✅ | compte (un dossier du serveur : administrateur) |
    | fichier de médiathèque, voix au micro | « Médiathèque » | ✅ | compte |
    | accès à un métier, à une app | « Applications », « Mon profil », la page des apps | ✅ | compte |
    | app au bac à sable | « Bac à sable », sous-menu de l'en-tête | ✅ | développeur |
    | document au RAG | « Mon RAG », le menu d'une card ou d'un fichier | ✅ (2026-12-29) | compte |
    | jeu de données (manifeste) | « Jeux de données » | ✅ (2026-12-29) | compte |
    | skill, style ; prononciation | leurs pages | ✅ (2026-12-29) | compte |
    | thème tiré d'une charte | « Mon profil » (« Thèmes » y mène) | ✅ (2026-12-29) | compte |
    | clé d'API, canal de discussion | « Mes connexions » | ✅ mène à la page | compte |
    | pipeline | le Studio : il se dessine | sans objet | métiers communication, ingénierie |
    | média d'une banque ; mot-clé de prompt | la médiathèque | ❌ | compte |
    | modèle, librairie | leurs pages | ❌ | développeur (installer une librairie : administrateur) |
    | serveur MCP, clé d'une source, compte | leurs pages | ❌ | administrateur |
    | session, vidéos, enregistrements du Lab | la page de l'app | ❌ | métiers recherche, ingénierie |
    | périphérique, contrôleur | RIEN : le micro, la caméra et l'écran s'ouvrent dans l'app qui s'en sert | — | — (`WAMA_VISION_COMPLET §11.4`, `ROADMAP §32.8`) |

    Un registre dont les lignes viennent du CODE n'a rien à ajouter : formats, entrées des cards, langues, briques, licences,
    backends, documentation. ✅ Un MEMBRE s'ajoute à un projet depuis le 2026-12-29 (`WAMA_COLLABORATION §4.9`). **Vu en route,
    non corrigé** : une fonction n'a pas de création à l'écran ; un skill et une prononciation se
    créent dans leur page, sans outil de l'assistant pour les créer.
  - ✅ **UN TROISIÈME MENU : CE QU'ON PEUT FAIRE ENTRER** (idée de Fabien, 2026-12-28 : *« le menu des apps et le menu du profil
    […] 3 menus cohérents et complémentaires […] peut-être pas tout, ce qui est le plus courant et le plus pratique »*). Construit
    le 2026-12-29, après l'accord de Fabien.
      - **Avis du concile du 2026-12-28** (six chapeaux, sous le compte de Fabien ; `gemma-4-31b` trois fois, le couloir Albert de
        l'intuition étant indisponible, `gpt-oss-120b`, `qwen4` local ; arbitre `qwen-3.8-27b`). Quatre avis sur cinq, et
        l'arbitre : un bouton « + » dans l'EN-TÊTE, à côté d'« Applications » et du compte, plutôt qu'une brique du volet —
        cinq sections y tiennent déjà toute la hauteur, et le volet sert à retrouver, pas à ajouter. Le cinquième
        (bénéfices) : une brique courte du volet. Unanime : le menu est une VUE de gestes déclarés, jamais une liste tenue à la
        main. L'arbitre laisse dehors ce qui est réservé (modèles, librairies, serveurs MCP, comptes) et les périphériques tant
        qu'aucun registre n'existe ; les bénéfices gardaient modèles et périphériques, l'intuition les serveurs MCP. ⚠ Le chapeau des bénéfices cite une « étude interne » et des pourcentages inventés : écartés.
      - **Confronté au code** : la condition n'est pas remplie. Le geste d'ajout n'est déclaré que par les cinq sections du volet
        (`UIBrick.adds`) ; aucun registre ne dit le sien, et huit des ajouts courants n'ont pas de fenêtre qu'on puisse ouvrir
        d'ailleurs (cartographie ci-dessus). Donc d'abord : un registre DÉCLARE ce qu'on y ajoute, son droit, et sa fenêtre ou
        sa page ; sa page gagne le même « + » sur son titre ; le menu n'est ensuite qu'une lecture de plus.
      - ✅ `decision:menu-faire-entrer` (Fabien, 2026-12-29 : *« ok pour le menu + et les projets […] ajouter déjà les gestes d'ajout aux
        registres […] parfaitement aligné et schéma-driven »*). **Un ajout se déclare une fois** (`common/additions.py` : nom,
        icône, page, groupe, condition). Un registre (`Registry.adds`), une brique (`UIBrick.adds`), une page du compte sans registre
        (« Mes connexions ») n'en écrivent que la CLÉ. Le lisent : le « + » du titre des sections de l'explorateur et des pages, le
        « + » de l'en-tête à côté d'« Applications » (ceux qui ont un groupe : fichiers, classeurs et projets, connaissances —
        RAG et jeux de données —, connexions, atelier), et `open_page` de l'assistant (`add-<clé>`). Plusieurs ajouts : le « + »
        ouvre le menu commun. Un seul geste ouvre (`wama-additions.js`) : le script qui l'a pris, le formulaire marqué
        `data-addition-form`, sinon la page qui l'a, à l'adresse `#add=<clé>`. Ouvrir n'ajoute rien, c'est à remplir ;
      - un compte ne voit que ce qu'il peut faire (droit de la page, puis la condition de l'ajout) ; un visiteur, rien ;
      - un registre d'éléments de compte qui n'offre pas d'ajout le JUSTIFIE (`tests_additions.WITHOUT_ADDITION`, qui ne peut que
        baisser) : modèles (réservés), fonctions, pipelines, discussions, mots-clés, agencements, souvenirs ;
      - la barre à 1024 px, deux volets ouverts, débordait déjà de 30 px : « Applications » y cède derrière son icône ;
      - ✅ `decision:place-des-projets` (même jour) : un projet reste un TYPE de classeur ; le « + » de « Mes classeurs » offre
        « Nouveau classeur » et « Nouveau projet ». La section « Projets » attendue depuis le 2026-12-17 ne se fera pas.
      - ✅ `decision:explorateur-lien-vers-l-app` (accord de Fabien, 2026-12-29) : un bouton « ouvrir » au bout de chaque ligne
        d'« Applications » mène à la page de l'app, sur le dernier domaine utilisé, comme le menu Applications ; une app à
        plusieurs domaines y ajoute la petite flèche, qui les liste (`navigation.domain_links`, posés par
        `filemanager.views._with_pages`). Un clic sur la ligne la déplie toujours ; le clic droit offre les mêmes entrées, et c'est
        la voie du clavier. Une app fermée au compte n'a pas de bouton. Gardes : `filemanager.tests`
        (`test_each_app_row_opens_the_page_the_menu_opens`) ; au navigateur, `media_library.explorer`.
    Gardes : `tests_additions` ; au navigateur, `common.additions` (le menu, chaque ajout ouvert à son adresse, un projet, ses membres,
    son nom et son historique — `WAMA_COLLABORATION §4.9`).
  - ✅ **LE MENU D'AFFICHAGE du bouton des volets** (2026-12-27, demande de Fabien) : le clic replie toujours les volets, la
    petite flèche à côté ouvre (`wama-page-controls.js`, `data-page-display`) :
      - **« Plein écran »** : la zone centrale seule, sans en-tête, volets ni pied de page, et le plein écran du navigateur
        s'il l'accorde ; Échap ou le bouton du coin en sortent, rien n'est gardé. L'assistant l'a (`show_full_screen`) ;
      - **« Disposition par défaut »** sans passer par le cadenas : les volets se déploient, et la disposition gardée, s'il y
        en a une, s'oublie après question. Le moteur la refusait cadenas fermé : elle demande désormais le niveau
        « retailler » (`WamaLayout.NEEDS.reset`), puisqu'elle ne range rien. L'assistant l'avait (`reset_page_layout`) ;
      - sur un écran de téléphone la flèche s'efface, faute de place dans l'en-tête ;
      - la barre elle-même, cadenas laissé OUVERT, débordait de 66 px sur une tablette et de 250 sur un téléphone (vu par
        `common.layout.screens`) : les mots du bandeau s'effacent sous 900 px de barre, « Applications » sous 640, la
        palette ne se propose plus au téléphone ; et la barre d'onglets d'un volet cède au lieu de pousser l'épingle
        dehors. Tenus par `_banner_fits` (six largeurs) et par les onglets de `common.panel_layout` (`fits`) ;
      - ⏳ `decision:menu-affichage-suite` : ce que ce menu pourrait offrir d'autre (un seul volet, la densité des cards, le
        thème, l'opacité du cadre, la page Agencements).
    Gardes : `test_the_left_panel_is_the_explorer_brick_and_every_piece_is_in_one_of_its_bricks` (gestes déclarés),
    `test_the_default_layout_is_asked_only_when_the_account_keeps_one_and_needs_no_padlock` ; au navigateur,
    `common.page_controls` (`_explorer_titles`, `_title_gestures`, `_display_gestures`).
- 🧭 **CARTOGRAPHIE : CE QUI N'EST PAS ENCORE EN BRIQUES** (2026-12-26, demande de Fabien ; chaque page ouverte au
  navigateur, cadenas ouvert, ses briques comptées) — **le point d'entrée d'une session neuve sur le portage** :

  | famille | pages | volets | centre | ce qui manque |
  |---|---|---|---|---|
  | **files d'app** | les 10 apps, chaque domaine | ✅ | ✅ 4 briques par domaine (`CENTRE_BRICKS`) | rien ; Console, À propos et Aide sont des onglets de page, hors briques |
  | **pages d'édition** | 8 surfaces (anonymizer ×2, composer, describer, reader ×2, transcriber, face_analyzer en lecture) | ✅ | ✅ | rien |
  | **catalogues** | 22 gabarits : discussions, classeurs, jeux de données, licences, backends, sources (+ MCP), registres, skills, thèmes, prononciations, langues, entrées, formats, partages, documentation, agencements, briques UI, opérations, librairies, fonctions, pipelines, connexions | ✅ (langues, entrées, formats : le gauche seul) | ✅ | ✅ (2026-12-30, étape ②) les pages à UNE grille, 17 du menu : discussions, agencements, thèmes, documentation, backends, formats de médias, langues, briques UI, nœuds de pipeline, outils de l'assistant, pistes, mesures, registres, sources, serveurs MCP, projets, pipelines ; ✅ (2026-12-30, étape ③) celles à plusieurs parties : classeurs, jeux de données, licences, skills, prononciations, entrées, formats de données, partages, opérations, librairies, fonctions, connexions |
  | **catalogues à leur façon** | model manager, applications, médiathèque, Mon RAG (sa card de dépôt seule est une brique), souvenirs, journal | ✅ | ✅ | ✅ (2026-12-30, étape ③) écrites par la page commune, plus rien à leur façon |
  | **pages uniques** | accueil (la discussion), calendrier, profil, lecture d'un document, d'une discussion, de la sortie d'un rôle ; et, avec le volet GAUCHE seul : notifications, préférences, comptes, droits, limites, demande d'accès, scènes 3D, connexion et inscription | ✅ | ✅ | ✅ (2026-12-30, étape ④) la page commune, une brique propre là où il en fallait une ; le cadre seul pour les scènes 3D (elles couvrent la fenêtre), la connexion et l'inscription (aucun compte, rien à ranger) |
  | **Studio** | le canevas | ✅ | ❌ | `studio_canvas` est au registre pour ses touches, pas rangeable ; la bande des process reste à dessiner (« Studio », non décidé) |
  | **Lab — face_analyzer** | accueil, direct, vidéo | gauche seul (`VOLET_AUCUN`) | ❌ | deux pages écrites à la main ; sa surface d'analyse existe et n'est pas encore sa page |
  | **Lab — cam_analyzer** | une | ❌ fermé (`arrangeable=False`) | ❌ | la grille des caméras, le lecteur, la vue de dessus, les tuiles ; panneau « Affichage » déjà commun |
  | **monde Data** | aucune page | — | — | naît en briques (la page du Data Analyzer, `WAMA_DATA_WORLD`) |
  | hors sujet | présentations, rapports, architecture, fiches | — | — | pages autonomes, sans le cadre de WAMA |

  Les jumelles du bac à sable n'ont pas été ouvertes (le compte de test n'y a pas droit) : elles montent les mêmes
  gabarits communs que leur app, et `surfaces_gen` écrit leurs surfaces. Les fenêtres modales (une quinzaine
  écrites en gabarit) ne sont pas dans ce relevé : rien n'est décidé pour elles.

  **Ce qui bloquait, réglé AVANT de marquer une seule pièce** (✅ étape ①, 2026-12-30, sans effet visible) :
    1. ✅ **la clé d'une page.** `page_key` rendait l'espace de noms de la route : toutes les pages `/common/…`
       partageaient UNE disposition, celles d'`accounts` aussi, comme les trois pages du model manager et les deux du
       Studio. Une clé par page (`volet.page_key_of`) : la page `index` d'un espace de noms en garde le nom (les apps, le
       Studio, le Lab : leurs dispositions restent les leurs), toute autre y ajoute sa route (`common-licenses_catalog`).
       L'ancienne clé partagée n'est PAS relue (décision de Fabien, 2026-12-30 ; aucune disposition n'était gardée sous
       elle). `page_named` accepte aussi le nom que l'assistant connaît d'une page (`licenses`, `scene:licenses`) et ne
       garde rien pour une page qui n'existe pas ;
    2. ✅ **ce que la brique mère « Zone centrale » CONTIENT, la page le déclare** (`volet.centre_kinds`) — `centre_slots`
       donnait à toute page les quatre briques d'une file. Une app du catalogue : sa file, un jeu par domaine
       (`QUEUE_BRICKS`) ; une page du menu : son entrée (`register_account_page(centre=…)`, « Mon RAG » et sa card
       d'entrée) ; une autre : rien. Jamais dans le gabarit : chaque page du menu, ouverte, ne marque que ce qu'elle
       déclare, et le marque tout entier (`test_the_centre_of_a_page_contains_what_the_page_says`) ;
    3. ✅ **la nature de hauteur** (inscrite avec la brique `catalog_grid`) de la grille d'un catalogue : `content`, celle de la card d'entrée — elle suit son contenu
       et la page défile. PAS celle de la file, qui est `scroll` avec une hauteur qu'on règle : la copier donnerait un
       défilement dans le défilement ;
    4. **une page n'est pas trois pièces.** `wama-panel-layout.js` ne prend que le PREMIER élément d'un même type et d'un
       même domaine, et pose la grille de briques devant lui : ce qui n'est pas marqué passe DESSOUS. Or les classeurs,
       les opérations, les skills et les prononciations ont plusieurs grilles, les licences et d'autres un bandeau et des
       compteurs entre l'en-tête et le filtre, et le registre des licences est un tableau. Il faut dire ce que devient
       chaque partie AVANT de marquer. ✅ **Décidé par Fabien le 2026-12-26 : UNE BRIQUE PAR PARTIE** (un domaine
       chacune), les mêmes gestes partout ; pas de brique « contenu ». ✅ Écrit pour les pages à une grille (étape ②,
       ci-dessous) ; ✅ plusieurs grilles, un tableau (2026-12-30) : UNE grille par page, ce qui était en sections devient une
       facette (étape ③, ci-dessous).

  **Le filtre est déjà une brique** : `_filter_bar.html` n'est qu'une façade de `_toolbar.html`, inscrite sous `toolbar` et
  décrite comme « celle des registres et des catalogues ». Sa marque est dans la pièce depuis l'étape ②.
  Quatre catalogues n'ont pas ce filtre : classeurs, entrées, formats de médias, fonctions (celle-ci a sa recherche à elle). Donc
  DEUX briques à inscrire : l'en-tête et la grille. ✅ **Inscrites le 2026-12-30** : `catalog_header` et `catalog_grid`.
  La pièce commune de la grille est `common/_catalog_grid.html` : les attributs de son conteneur, posés DANS la balise que
  la page ouvre (un `include` n'enveloppe pas de contenu).

  ✅ **Étape ② (2026-12-30) : dix-sept catalogues se rangent.** Ce que la brique mère « Zone centrale » contient sur ces
  pages, dans l'ordre de chacune (`volet.CATALOG_BRICKS` ; un seul ordre depuis l'étape ③) :
  l'en-tête `catalog_header`, les compteurs `catalog_stats`, la présentation `catalog_intro`, le filtre `toolbar`, la grille
  `catalog_grid` ; et, là où la page en a une : le formulaire d'ajout `catalog_addition` (sources et serveurs MCP, un
  administrateur seulement : `brick_access` de l'entrée du menu ; la page se lit pour LE compte,
  `declaration(page, user)`, et l'assistant n'en dit ni n'en range rien aux autres) et le réglage `brick_opacity` (agencements).
    - **Une pièce commune par partie, et la marque dans la pièce** : `_catalog_stats.html`, `_catalog_intro.html`,
      `_catalog_addition.html`, à côté de l'en-tête et de la grille ; toute page du catalogue écrit sa grille par la pièce,
      portée ou non (`test_the_grid_of_a_catalogue_is_written_once`). ✅ Les en-têtes, compteurs et présentations des pages
      de l'étape ③ aussi, depuis le même jour.
    - **La marque suit la déclaration** (`_brick_mark.html`) : une pièce ne se marque que si l'entrée du menu dit que la page
      contient cette brique (`page_contains`, `context_processors.volet_defaut`). Porter une page = lui écrire `centre=`, et
      c'est tout ; une page qui ne le dit pas garde le rendu d'avant, et une pièce montée ailleurs (le réglage d'opacité au
      Profil) n'y devient pas une brique.
    - **Rien ne reste dehors** : ce qu'une page dessine à côté de ses briques passerait sous leur grille. La garde refuse
      tout élément sans marque dans une page de catalogue, et compare l'ordre déclaré à celui de la page (le moteur sans
      écran empile dans l'ordre déclaré). Les lignes « rien à montrer » sont entrées dans la grille.
    - **Le plafond d'une disposition est passé de 1 600 à 16 000 rangées** (`surfaces.MAX_LAYOUT_ROWS`) : mesurée, la page
      des outils fait 31 700 px (42 700 en liste), au-delà des 18 400 px permis ; la disposition y était refusée en entier.
    - **Au navigateur** : `common.catalog_layout` mesure les dix-sept (une brique par partie, chacune entière, gardée au
      rechargement, le filtre et l'inspecteur dedans quand la page en a — il nomme ce qu'il n'a pas joué —, « Par défaut ») ;
      les gestes complets se jouent sur UN catalogue et sur les autres sortes de centre (`common.<entrée>.layout`).
    - Appris : au bout d'une colonne, on insère au-delà de la dernière brique, pas sur son bord (décision du 2026-12-22) —
      un volet de deux briques l'a montré, le scénario visait le bord ; et deux scénarios qui prêtent le niveau
      administrateur au même compte se le retirent.

  ✅ **Étape ③ (2026-12-30) : toute page de liste ou de registre a UNE forme.** Fabien : *« on aligne, je ne veux pas de
  spécificités sauf raison explicite et particulière. Les pages de listes et registres doivent suivre la même forme. Seule la source
  de donnée peut changer quand c'est légitime. »* Trente-quatre pages, dont les six « à leur façon ».
    - **Un gabarit, `common/catalog_page.html`** : en-tête, compteurs, présentation, ajout, relevés, barre, grille, dans cet ordre. Une page
      dit ses tuiles et ses facettes ; la source varie (`list_mode` : `client`, tout est dans la page ; `server`, une page à la fois,
      le journal ; `remote`, chargée par son script, la médiathèque). Une page qui n'a que des LIGNES à montrer n'écrit pas de gabarit
      (`registry_pages`, `registry_entries.html`) : « Périphériques », née le même jour dans une autre session, en a hérité sans rien écrire.
    - **Une grille par page** : les sections, onglets et tableaux sont devenus des facettes (provenance d'un skill, nature d'un média,
      état d'un souvenir, niveau d'un document du RAG…). `apart` : une valeur qui ne se montre que demandée (les modèles
      écartés). Tri par nom ou dans l'ordre servi sans rien déclarer ; le tri choisi se retient par page.
    - **Les modèles, les applications, la médiathèque, « Mon RAG », les souvenirs et le journal** n'ont plus ni barre, ni grille, ni
      feuille de style, ni onglets à eux. L'élément choisi reste choisi quand la page relit sa liste (`uniqueIds`).
    - **Le « + » du titre** suit le formulaire d'ajout : une page d'app le déclare aussi (`register_surface(adds=)`), et le formulaire que la
      page porte passe avant la fenêtre commune.
    - **Ce qui reste propre à une page, et pourquoi** : le réglage d'opacité (agencements : il règle ce que la page montre) ; les gestes
      en masse d'une revue de compte ; la brique « Relevés » des applications (décision du 2026-11-16) ; les cinq sections de la
      card du journal et sa lecture par pages (`WAMA_MEMORY §9bis`) ; les niveaux de rappel du RAG et les processus de
      l'exploitation, en tête du volet droit ; les réglages du volet des connexions et des sources, le volet des
      librairies, des modèles et des applications (ils montrent plus qu'une tuile).
    - **Gardes** : `tests_volet` (toute page à grille rend le gabarit commun, chaque partie marquée, dans l'ordre), `tests_additions` (le
      « + »), `tests_filter_bar_live`, `tests_inspector_apply_select` ; au navigateur `common.catalog_layout`, 34 pages, 285 constats sur 285.
    - Trouvé en route et corrigé : un fichier glissé de l'explorateur vers la médiathèque était refusé (« cette page ne déclare pas
      d'application ») ; l'explorateur lit désormais la voie d'import de la page (`WamaImport.receives`).

  ✅ **Étape ④ (2026-12-30) : les pages uniques.** Même consigne : la page commune d'abord, une brique propre quand ce que la page
  montre n'est pas une liste.
    - **Une page qu'aucun menu ne liste se déclare aussi** (`app_registry.register_opened_page` : son nom, son icône, ce que sa vue exige (`access`), la page d'où on l'ouvre,
      ce que contient sa zone centrale) : l'accueil, un document, une discussion, la sortie d'un rôle, un projet, une demande d'accès, un
      classeur ouvert, la fiche d'un compte, « Modifier mon profil », la revue d'un compte. L'en-tête dit d'où l'on vient (`page_heading`,
      `trail`), ce que plusieurs pages écrivaient chacune à leur façon.
    - **`catalog_page.html` a un bloc de plus, `list_part`** : la barre ET la grille. Une page qui n'est pas une liste y met sa brique.
    - **Briques neuves** : `reading` (un texte à lire), `record_sheet` (une fiche, un formulaire), `settings_table` (accès aux applications,
      seuils et limites), `calendar`, `bulk_actions` (les gestes d'ensemble : comptes, revue d'un compte) ; à l'accueil `discussion`,
      `app_launcher`, `about_wama` ; au Profil une brique par section (`profile_*`).
    - **Gestion des comptes** : les deux tableaux (personnes, comptes de test) sont une liste de tuiles comme les autres, les personnes
      d'abord, une facette « Comptes » pour n'avoir que les uns ou les autres. Notifications : pareil. Les deux tableaux de réglages restent
      des tableaux (une case par rôle et par réglage), filtrés par la barre commune.
    - **Le cadre seul, et pourquoi** : une scène 3D couvre la fenêtre, ses panneaux par-dessus ; la connexion et l'inscription n'ont pas de
      compte à qui garder une disposition.
    - **Rien à inspecter, pas de section vide** : ces pages écrivent un bloc `right_panel_settings` vide ; le volet reste quand il porte
      l'assistant.
    - Trouvé en route et corrigé : à l'ouverture du cadenas, deux briques hautes se suivant s'ouvraient à l'envers (`stackCentre` les espaçait
      d'un pas fixe) — l'accueil et le Profil l'ont montré.
    - **Gardes** : `tests_volet` (`CentreBricksTest` : toute page déclarée, du menu ou non, marque ses briques, toutes, dans l'ordre),
      `tests_catalog_heading` (le titre et le chemin) ; au navigateur `common.catalog_layout`, qui ouvre chacune par le lien de la page d'où
      elle s'ouvre et NOMME celles que le compte de test n'a pas (aucun classeur, aucune discussion).
    - **Corrigé le 2026-12-31** : ces pages se déclaraient sans leur accès, et l'enregistrement des scénarios de la nuit s'arrêtait là
      (`WAMA_VERIFICATION §12.15`). Une page par composition a maintenant son scénario de gestes (`common.home.layout`,
      `common.user-edit.layout`, `common.doc_read.layout`, `common.role_output.layout`) ; `tests_volet` confronte l'accès déclaré à ce que
      la vue répond à un visiteur et à un membre.

  🔎 **Relecture à neuf des étapes ③ et ④ (2026-12-31, deux relecteurs)** — rendu :
    - **Un filtre qui ne trouve rien le dit** (« Aucun résultat. »), sur toute page de liste : le gabarit commun le porte.
    - **Un élément se cherche par ce qu'il MONTRE** : d'une liste de choix, le choix fait seul (chercher « admin » gardait tous les comptes) ;
      le code et les notes d'une ligne de registre se cherchent aussi.
    - **Une banque de médias ne cherche que ce qu'on lui demande** (Entrée, « Rechercher ») : la barre lui envoyait les mots à moitié tapés,
      à un service tiers et sur la clé de la personne. Changer de banque garde la demande ; effacer ou quitter la liste l'oublie.
    - Tuiles d'un modèle : licence, référentiel et nom échappés. Licences d'une app : toutes montrées, sans coupe à douze.
    - Un fichier amené sur un ajout replié l'ouvre ; un niveau du RAG refusé par le serveur revient à ce qui est gardé.
    - Classeur partagé : ce que le partage implique se lit à l'écran, plus dans une infobulle. Activer plusieurs comptes dit combien sont de test.
    - ⏳ `decision:actualiser-les-modeles` Un développeur peut-il actualiser le catalogue des modèles depuis sa page ? Le registre le réserve à
      l'administration (une entrée sans fichier est supprimée), la route et l'assistant l'ouvrent aux développeurs ; l'ancien bouton de la page
      suivait la route, l'en-tête commun suit le registre.
    - Constat, sans fuite de donnée : l'assistant décrit les briques d'une page (`get_page_bricks`) sans dire qu'elle est fermée au compte ;
      vrai des pages d’administration du menu comme des pages ouvertes déclarées à l'étape ④ (la vue, elle, refuse).
    - ✅ L'option neutre d'une liste (« Tous ») ne compte plus comme un choix fait quand une tuile se cherche par son texte (2026-12-31).
    - ⏳ `decision:envoi-apres-session` Un envoi de réglages reçu après la fin de la session est lu comme accepté (`WamaApp.postSettings`
      prend la page de connexion pour une réponse vide) : le dire à l'écran ? Antérieur au portage, commun à toutes les pages.

  🎛 **L'ALLURE D'AVANT, L'OPACITÉ PAR BRIQUE, LES SECTIONS QUI SE RANGENT** (2026-12-31, Fabien : « retrouver l'esthétique
  d'avant pour les pages en gardant l'alignement parfait des briques ») — livré :
    - **L'opacité d'une brique se lit dans cet ordre** : ce que l'agencement de la page lui donne (l'outil ◐ de son titre), sinon
      ce que la brique DÉCLARE (`UIBrick.opacity`), sinon le réglage du compte. Une brique mère la donne à ses filles. Déclarée à 0 : les
      briques des pages de liste, celles du Profil, « Nouvel élément » — leur contenu a déjà ses cadres. L'agencement ne garde que ce qui
      s'écarte de la déclaration (`layout.opacity`) ; « Par défaut » la rend. Remplace la décision du 26/12 (« ni par page ni par brique »).
    - **Les pages de liste retrouvent leur allure** : compteurs à trait fin, barre de filtre sur des lignes régulières, trois tuiles de
      front, la liste plus haut. Mesuré contre les captures d'avant le portage.
    - **« Détail de l'élément » ne nomme que la fiche de l'élément choisi.** Ce qui gère la page a sa brique et son nom, après elle,
      déclaré à l'entrée du menu (`panel=`, `volet.PANEL_TOOLS`) : aux modèles, « Gestion des modèles » et ses six briques.
    - **Une SECTION se range** : une brique déclare qu'elle est faite de sections (`UIBrick.sections` : les paramètres du volet, les infos
      de l'élément, les réglages de l'élément) ; chaque section porte sa clé (`data-wama-section`), posée par les rendus communs — un groupe titré et une
      étape (`WamaParams`), une part de fiche (`WamaDetails.section`), l'entrée, les réglages et la sortie d'une card. Cadenas ouvert,
      une poignée la tire, les flèches haut et bas la déplacent. L'agencement ne garde que l'ORDRE, par brique (`layout.sections`) : une clé que la page
      ne montre pas en ce moment est gardée, une section neuve apparaît à sa place. L'assistant range aussi (`arrange_page_brick`,
      `orderSections`).
    - **Pourquoi pas une brique du registre par section** : une section naît de la donnée montrée (les réglages d'un modèle, les faits d'une
      source) ; la page la rend à neuf à chaque élément choisi, et l'ordre doit tenir pour le suivant. Elle se range donc DANS sa brique et n'en
      sort pas.
    - **Le titre d'une section la replie**, au volet d'une app comme dans une fiche ; une fiche repliée le reste pour l'élément suivant (ce
      navigateur, cette page).
    - **Gardes** : `tests_volet` (l'opacité et les sections, de la page à l'assistant), `tests_surfaces` (le contrat des moteurs) ; au
      navigateur `common.brick_sections` (deux apps, une page de liste) et `common.catalog_layout`, contre-épreuves rouges.

  📍 **LE POINT DU PORTAGE** (mesuré le 2026-12-31 sur les 68 adresses de page que WAMA sert, avec un compte administrateur) :
    - **en briques, volet et centre** : les dix apps, la médiathèque, l'accueil, le Profil, les pages de liste et de registre, les
      pages d'administration, et les pages ouvertes depuis une autre ;
    - **le volet seul** : le Studio (son canevas n'est pas une brique, ⑥) et le Lab (cinq pages, ⑤) ;
    - **ni l'un ni l'autre, voulu** : la connexion et l'inscription (aucun compte à qui garder une disposition), les scènes et la
      présentation, qui couvrent la fenêtre, et la page de démonstration des modes.

  **Ordre proposé** : ① ✅ les quatre points ci-dessus, sans effet visible (2026-12-30) ; ② ✅ la pièce commune de la grille sur
  les autres catalogues, puis la marque (et `centre=` à leur entrée du menu) sur les pages à une grille, un seul scénario
  (2026-12-30) ; ③ ✅ les catalogues à plusieurs parties, puis les six à leur façon (2026-12-30) ; ④ ✅ les pages uniques (2026-12-30) ; ⑤ 🔚 le Lab, session à part (Fabien), le face_analyzer d'abord —
  « ce n'est pas seulement passer en agencement, c'est aussi passer en cards sur le schéma du monde data+media » (2026-12-31) ;
  ⑥ le Studio.

  **La méthode qui a tenu** : une brique se marque dans la PIÈCE COMMUNE (`data-wama-brick`), jamais page par page ; elle
  s'inscrit au registre (`surfaces.register_brick`) avec sa nature de hauteur ; les gestes ne s'écrivent pas, ils
  viennent de la disposition commune ; le scénario `<page>.layout` découvre la page de lui-même (`check_page_layout`).
  **Les pièges** : copier un script dans `staticfiles/` le sert aussitôt, un gabarit seulement après la relance — un
  script neuf doit tolérer un gabarit d'avant ; une page rangée sort ses pièces de leur ancien conteneur, et tout ce qui
  se lit PAR ce conteneur casse (un trait, un domaine, un `closest`) : chercher la marque de brique ; deux scénarios sur la même page
  et le même compte se gênent ; une surcharge de la machine se lit comme un échec.

## 4. ⚠ Trois défauts MESURÉS — ✅ CORRIGÉS le 2026-08-22

> Les trois énoncés d'origine sont conservés **barrés** quand la confrontation au code les a
> démentis : c'est le diagnostic, pas le symptôme, qui était faux. Chaque correctif est couvert
> par un scénario nocturne dont on a vérifié qu'il **échoue** sur le code d'avant (§4.4).

**① Le ✕ d'un batch ne désélectionne pas — ✅ corrigé (1 ligne dans la brique).**
Symptôme confirmé, ~~cause~~ **corrigée** : ce n'est PAS un bandeau manquant.

- ~~« `#inspectorBanner` n'existe que sur 5 pages, il faut l'inclure sur les 8 autres »~~
  **FAUX, et le rajouter aurait été une régression.** Son retrait est une décision ACTÉE :
  le 2026-07-08, la mini-card « Réglages de l'élément #N » a été **retirée** des apps portées
  au détail parce qu'elle redoublait l'identité déjà portée par la section Infos, et le ✕ des
  Infos est passé à l'appel direct de `deselect` (`suivi/journal/2026-07.md §21.3`, point 6). Le
  code le dit aussi, en commentaire, dans `wama-inspector.js` (chemin ITEM).
- **La vraie cause** : ce jour-là le chemin ITEM (`fillDetail`) a été migré, le chemin **BATCH**
  (`showBatchInfo`) a été **oublié** — il proxifiait encore par `$(ids.deselect).click()`. Sans
  bandeau dans la page, `od` vaut `null` : le clic tombait dans le vide. Le proxy n'avait
  d'ailleurs aucune vertu propre (sur les pages AVEC bandeau il déclenchait ce même `deselect`),
  et `showBatchInfo` **masque** le bandeau deux lignes plus haut.
- **Portée réelle : 7 pages, pas 8** — anonymizer, composer, converter, describer, enhancer,
  reader, transcriber. ~~journal~~ n'était **pas** concerné : sa file n'a aucun `.batch-group`
  (vérifié), donc `showBatchInfo` ne s'y exécute jamais.
- Le commentaire mensonger de `transcriber/index.html` (« brique COMMUNE » sans include en
  dessous) est **remplacé** par la raison du retrait — pour que le prochain lecteur ne « répare »
  pas un choix délibéré.

**② Deux instances d'inspecteur sur hôtes partagés — ✅ corrigé (registre inerte).**
Confirmé : `enhancer` (image + audio) et `imager` (image + vidéo) câblent deux instances sur une
page dont les hôtes (`#inspectorInfo`, `#inspectorActions`, `#media-section`…) sont **uniques**
et lus par id fixe. Symptôme précisé par la mesure : ce n'est pas « la seconde réinitialise la
première » mais **deux sélections vivantes à la fois** — volet peuplé par l'une, card de l'autre
toujours surlignée. Correctif : une sélection **chasse** les autres instances de la page
(`_cederLaMain`). **Inerte par construction** là où le défaut n'existe pas : sur une page à
instance unique le registre ne contient que l'instance courante, que la boucle saute — les
14 autres instances ne changent pas de comportement.

**③ Chez `avatarizer`, la zone d'import d'avatar — ✅ corrigé (`keepMediaSection: true`).**
~~« disparaît au premier clic »~~ **Pire que ça, et mesuré** : `#media-section` est
`display:none` **dès le chargement** (`init` → `showQueueInfo` → `setMediaSection(false)`), donc
la zone d'import n'apparaissait **jamais** — elle était dans le DOM, invisible. Le levier de
déclaration existait depuis le 19/08 et une seule page l'utilisait. Avatarizer n'ayant **pas**
de `#preview-container`, sa section Médias ne porte que du contenu permanent : `true` (jamais
masquée) et non `'no-selection'`.

### 4.4 Preuves — scénarios nocturnes versionnés

| Scénario | Ce qu'il exerce | Vérifié **rouge** sur le code d'avant |
|---|---|---|
| `common.volet.deselection` | file **synthétique** (1 batch, 2 cards) injectée dans une page réelle **sans bandeau** ; `selectBatch` puis clic sur le ✕ | oui — « batch 999999 → 999999, surbrillance toujours là » |
| `common.volet.instances` | **deux** files synthétiques, deux instances ; sélection dans l'une puis dans l'autre | oui — « 2 card(s) surlignée(s) au lieu d'une » |

Files **synthétiques** délibérément : le test porte sur la BRIQUE, pas sur les données. Il
tourne donc toutes les nuits sur une file vide, sans rien créer ni supprimer — une variante
« cliquer un vrai batch » aurait SKIPPÉ la plupart des nuits.

### 4.5 ⚠ Angle mort découvert en validant : `<app>.ui` ne s'authentifie pas

`check_app_page` ne pose aucun cookie de session (contrairement à `<app>.import`). Playwright
suit alors la redirection et lit le **200 de l'accueil** : le scénario passe au vert sans avoir
jamais vu l'app. Mesuré le 2026-08-22 sur les 14 apps découvertes :

- **12 pages sont réellement atteintes** sans cookie — le vert y est mérité (c'est ce qui rend
  la non-régression de ce palier valide : transcriber, avatarizer, enhancer, imager en font partie) ;
- **`model_manager` est détourné dans les DEUX cas** (`/?next=/model-manager/`) : `model_manager.ui`
  n'a jamais mesuré cette page. Le compte de test nocturne n'a pas le droit ;
- **`studio`** est détourné sans cookie, atteint avec : `studio.ui` mesure l'accueil ;
- **`converter_01`** est l'inverse — atteint sans cookie, détourné **avec** le compte de test.

> Que 12 index répondent 200 à un visiteur non identifié n'est PAS une découverte : c'est le
> trou de droits déjà consigné (`PROFILES_PERMISSIONS §1.5`, « index non gardés »). Les deux
> constats se recoupent, ils ne se contredisent pas.

**Conséquence pour ce palier** : la modification de `model_manager/index.html` (absorption du
bandeau) est prouvée par **rendu direct du gabarit** (égalité structurelle attributs + texte
avec le markup retiré) et par le bout-en-bout de `/common/apps/`, qui applique le même motif de
paramètres — **pas** par un passage navigateur sur la page elle-même, faute de droits. Corriger
l'angle mort demande de trancher ce qu'on veut mesurer (santé en visiteur ? en utilisateur ?) et
rendrait `model_manager.ui` **rouge** : à décider, pas à glisser dans un palier de volets.

---

## 5. Cas particuliers à NE PAS casser

**`cam_analyzer`** — ce n'est **pas un inspecteur** mais un **panneau de travail permanent** :
les trois sections sont détournées (« Carte & passages » porte une mini-carte Leaflet de
320 px, « Profil actif », « Exports »), pilotées par le JS métier, jamais par `WamaInspector`.
L'unité de sélection est une **session/un passage**, pas une card. ⚠ Lui appliquer un
masquage automatique **détruirait la carte**. Il devra **déclarer**, jamais hériter.

**`face_analyzer`** — à l'inverse, ne déclarait rien : **9 cadres vides** sur ses trois pages.
✅ Ses trois vues déclarent `VOLET_AUCUN` depuis le 2026-08-22 (webcam, graphiques et sessions
occupent toute la largeur).

**`home.html`** — ~~l'avatar vit en `right_panel_top` (`:14-25`), posé `display:none`, chargé
par **import dynamique au clic** (~6 Mo, une seule fois). ⚠ **Il n'est PAS persistant** :
son conteneur n'existe que dans `home.html` (`base.html` ne référence `wama-avatar` nulle
part), donc il **disparaît dès qu'on quitte l'accueil**. Ce qui persiste est son *état*, pas
sa présence.~~ ✅ **LIVRÉ le 2026-09-22 (demande de Fabien)** : le conteneur est dans
**`base.html`** (`common/_assistant_avatar.html`, en tête de **tout** volet, pour tout compte
connecté), la préférence est **DURABLE** (`assistant/params.py` : `avatar` — **actif par
défaut** — et `avatar_collapsed`, persistés par la route commune `ai_chat_settings` → brique
`user_settings`, lus sur chaque page par le context processor `assistant_avatar`), et le
comportement est la brique **`wama-avatar-panel.js`** : chargement à la demande **après** le
rendu de la page (`requestIdleCallback`), **repliable** par le chevron (replié = rien n'est
chargé), masquable par le bouton de l'assistant. `home.html` ne garde que la voix (`speakText`)
et ce bouton. L'importmap three.js est devenue globale du même geste (une par document).
Tenu par `tests_assistant_surfaces.AvatarPersistantTest`. ~~⚠ Il **parle** toujours depuis la
seule surface qui a un texte à dire (l'accueil) : ailleurs il est présent et silencieux.~~
✅ **Le soir même (22/09, demande de Fabien) : l'assistant SE PARLE depuis toute page.**
L'accordéon « Assistant » (le chevron replie **tout** d'un coup — préférence `avatar_collapsed`)
contient l'avatar et, hors accueil, un **mini-chat** (`wama-assistant-chat.js`) : même fil `web`
que l'accueil (`views.ai_chat_thread`, chargé à la demande ; depuis le 2026-12-04, la discussion que le
compte tient ouverte, et son menu au-dessus du fil — `ROADMAP §19.5`), champ d'une ligne qui grandit
jusqu'à quatre puis défile, fil borné à 180 px, et un **bouton voix unique** 🔊/🔇/⏹ (brique
commune `wama-assistant-voice.js`, aussi câblé sur l'accueil) : pendant une lecture il
l'**arrête**, sinon il coupe/rétablit la voix — préférence durable `voice`. **Aucun réglage
dans le volet** : modèle, curseur et voix choisie se règlent sur l'accueil et valent partout
(durables) ; le volet n'affiche qu'un rappel en lecture seule de l'étiquette du dernier tour.
Sur l'accueil le partial ne rend que l'avatar (le chat complet est là). Cadrage mesuré : vue
buste, caméra rapprochée et relevée, 200 px. Smoke Playwright 8/8 (envoi réel compris).
Reste (§9 ①) : un seul chat — l'accueil devrait devenir la même brique en mode « complet ».
~~Et il s'ajoute au volet sans rien remplacer : les trois cadres inutiles restent
sous lui.~~ ✅ **Corrigé le 22/08** : l'accueil déclare `tete=True` + les trois sections à
`False` — le volet reste ouvert pour le seul avatar. C'est le cas d'usage qui a rendu la clé
`tete` nécessaire (un gabarit ne peut pas dire si son bloc libre est vide).
✅ **2026-10-18 (décision de Fabien) — les RÉGLAGES de l'assistant passent au volet, comme ceux
d'une app.** Ils encombraient la carte du chat de l'accueil (modèle, curseur, puis les deux pauses
de la voix). L'accueil déclare `parametres=True` : la section « Paramètres de l'assistant » rend
le schéma `assistant/params.py` (contexte `panel`, pauses repliées dans le groupe « Voix »,
`ParamGroup`). Et le mode SIMPLIFIÉ, où le volet est masqué, garde son chemin comme dans toute
app : la ⚙ du chat ouvre la modale COMMUNE (`WamaParams.settingsModal`, contexte `item`), servie
par la route de réglages (GET : schéma, groupes, valeurs ; POST : formulaire). La même ⚙ est sur
le mini-chat du volet, qui n'avait AUCUN accès aux réglages — la phrase « aucun réglage dans le
volet » ci-dessus disait vrai jusqu'à ce jour. Un identifiant par contexte : volet et modale
peuvent être rendus ensemble. Gardes : `tests_assistant_deposit_settings`, `tests_volet`.

**`filemanager`** — n'a **aucune** page étendant `base.html` ; il fournit la sidebar gauche
et, par accident d'histoire, le CSS du volet droit. ~~Son « aperçu global » annoncé en
commentaire (`base.html:156`) **n'est câblé nulle part** : il utilise sa propre modale.~~ *(Retiré
le 2026-10-20 avec `#preview-media`, R31 — §6 ; `base.html` ne le contient plus, vérifié le
2026-10-31.)*

---

## 6. Code mort identifié

| Élément | Chemin | Constat |
|---|---|---|
| ~~`window.WAMA_RIGHT_PANEL`~~ | `base.html:203-256` | API complète (`showPreview`/`updateSettings`/…) — **0 appelant** · ✅ **retirée le 2026-10-20** avec son hôte `#preview-media` (`REMOVAL_LEDGER R31`) |
| ~~Copie de l'`<aside>`~~ | `filemanager/templates/filemanager/right_panel.html` (118 l.) | **jamais incluse** · ✅ **supprimée le 2026-10-20** (R31) |
| Gabarits intermédiaires | `common/app_base.html`, `accounts/base_form.html` | **rien ne les étend** — ✅ le second supprimé le 2026-12-30 (R338) |

---

## 7. Le mode simplifié — la tension non résolue (✅ résolue : mode retiré le 2026-10-27, R182)

> ✅ **2026-10-10 (décision de Fabien) — le mode s'applique SUR PLACE.** Il renvoyait à l'accueil
> depuis toute autre page (`wamaToggleMode`, sans raison consignée — introduit dans un commit de
> mars sur un autre sujet), comportement implicite. Il masque désormais les volets là où l'on est
> (l'éditeur du transcriber s'en servait déjà comme « plein écran ») ; l'accueil simplifié reste
> à un clic par le logo WAMA, ce que dit l'infobulle du bouton. Les deux gestes coexistent sans
> se recouvrir : le **repli par la frontière** (§9 ②) est local à un volet et à un navigateur ;
> le **mode simplifié** est une préférence du profil qui change aussi l'accueil (chatbot).

~~`body.wama-simple` **masque les deux volets**. Or l'intention d'origine était d'obtenir un
**chatbot** — donc précisément le mode où l'assistant devrait être au centre. Contradiction à
résoudre avant de câbler un assistant persistant.~~ *(État d'avant le 2026-10-27 — mode retiré,
voir plus bas « ✅ 2026-10-27 — RETIRÉ » ; aucune trace de `wama-simple` dans les `.css/.js/.html`
de `wama/`, vérifié le 2026-10-31.)*

Différence observée avec un chatbot web du marché (Claude) : celui-ci met **conversations,
projets et skills dans son volet gauche**, là où WAMA les place dans le **menu déroulant
utilisateur**. Deux organisations pour des objets comparables.

**Piste (Fabien, 2026-08-22 — à réfléchir, PAS un plan d'attaque)** : le mode simplifié
garderait ses volets, **repliables** comme les chatbots modernes, mais avec un autre usage —
volet gauche = les entrées du menu utilisateur en accès direct (**sans** le filemanager),
volet droit = **l'AI Assistant seul**. La partie centrale ne changerait pas : dans les apps
tout est déjà **redondant** (les paramètres restent atteignables par la modale).

⚠ **La limite identifiée, et elle est réelle** : cette redondance **n'existe pas pour les
pages de catalogue** — ce qui vit dans leur volet droit n'est accessible **que** par lui.
Aucune solution ne satisfait tous les cas ; et puisque le mode simplifié vise un chatbot sans
navigation, **il n'a peut-être pas à les satisfaire**. Question laissée ouverte, non
prioritaire.

⏳ **2026-10-26 — le RETIRER ? (question de Fabien, décision à prendre)** : *« le mode simplifié
masque les volets gauche et droit de façon stricte et ne permet pas de rouvrir un des deux à la
volée — il n'est pas aligné sur le repli des volets […] Je me demande même si à terme, le mode
simplifié ne devrait pas être retiré : il n'apporte plus grand-chose à part masquer les deux
volets d'un coup ; l'assistant permet déjà de glisser des fichiers. »* Constat au code :
`body.wama-simple` met les deux gouttières à 0 (`wama-panel-toggle.css:23`) sans passer par le
repli par la frontière (§9 ②), qui, lui, se rouvre d'un clic. Deux voies : (a) le RETIRER — le
repli des deux volets en tient lieu, l'accueil chatbot devient un choix d'accueil à part ; (b)
l'ALIGNER — « Simplifié » = replier les deux volets par le même mécanisme, chacun se rouvrant à
la volée. Un retrait passe par `REMOVAL_LEDGER` (trois surfaces : code, préférence du profil,
docs). Rien n'est touché avant la décision.

✅ **2026-10-27 — RETIRÉ (décision de Fabien, voie (a) avec ce que (b) gardait)** : *« on remplace
le bouton "Simplifié" par un switch qui masque les volets de chaque côté, juste avec une icône
représentative, aligné sur le fonctionnement de repli des volets latéraux permettant de les
rouvrir et fermer 1 par 1 […] et on ajoute dans l'assistant un bouton permettant d'ajouter des
documents directement […] Comme ça on conserve bien tout le fonctionnement en place, on réduit
l'occupation dans le header, on a plus 2 interfaces concurrentes sur la page d'accueil. »* Ce que
le mode faisait, et où cela vit désormais :
- **masquer les volets** → le bouton de l'en-tête (`[data-wama-panels-switch]`, une icône) :
  `WamaPanels.setAll` replie les deux, chacun se rouvre seul par sa frontière, le bouton reprend
  sa forme quand les deux sont rouverts ; en largeur étroite (un seul ouvert), il rouvre le volet
  droit, celui de l'assistant. L'assistant y passe aussi (`fold_side_panels`, qui remplace
  `switch_ui_mode`). Rien au profil : c'est le repli par navigateur, comme la frontière ;
- **les trois zones de dépôt de l'accueil** → « Joindre » (trombone) dans les DEUX chats : le
  sélecteur du système (galerie et appareil photo sur un téléphone), puis le dépôt commun du
  glisser — l'assistant demande quoi en faire et sait ranger en Médiathèque
  (`tool_api.add_to_media_library`) ou lancer le Reader. C'était le seul geste que le mode
  rendait indispensable : sur un téléphone, ni glisser ni explorateur ;
- **l'usage sur un téléphone** → le contexte étroit (volets repliés d'office, §9 ⑤) : mesuré par
  le scénario nocturne `common.layout.phone` (390 px : saisie utilisable, « Joindre » par le vrai
  sélecteur, envoi intercepté, bouton des volets) ;
- **la préférence** → un navigateur qui l'avait choisie retrouve une fois ses volets repliés
  (amorce de `base.html`, `wama_ui_mode` traduit puis oublié).
Retraits : `REMOVAL_LEDGER R182`. Gardes : `tests_panel_toggle` (`SimplifiedModeRetiredTest` —
aucune trace du mode dans le code —, le bouton et la reprise du mode joués en V8),
`tests_assistant_reach.SidePanelsFromTheAssistantTest` (l'outil, l'action du chat, « Joindre »
en V8), `common.layout.phone` ; huit contre-épreuves rouges. La colonne `ui_mode` est partie en
deux temps : hors du modèle par `accounts/0030` (défaut en base, le serveur en service la lisait
encore), puis supprimée par `accounts/0031` après la relance.

---

## 8. Suites possibles — ordre conseillé, rien d'engagé

| # | Chantier | Pourquoi cet ordre |
|---|---|---|
| 1 | ~~**Bandeau manquant** sur 8 pages~~ → **✅ FAIT autrement (22/08)** | Le diagnostic était faux : pas un `include` à ajouter mais **un chemin oublié** dans la brique. Voir §4① — l'`include` aurait REVERTÉ le retrait décidé le 07/08 |
| 2 | ~~**Déclaration des sections**~~ → **✅ LIVRÉ (22/08)** | Défaut inchangé ⇒ zéro régression pour les apps ; **17 pages et 54 cadres** retirés (§3-bis) |
| 3 | ~~Double instance `enhancer`/`imager`~~ → **✅ FAIT (22/08)** | Traité avec ① : même brique, même passe de validation (§4②) |
| 4 | **Portage depuis `model_manager`** vers la brique | Bandeau paramétrable · restauration du hint · `detailSchema`/`actionsSchema` · `ids.actionButtons` |
| 5 | ~~**Assistant dans le volet** (conteneur en `base.html`, préférence au profil)~~ → **✅ LIVRÉ pour l'AVATAR (22/09)** : conteneur en `base.html`, préférence durable dans les réglages de l'assistant (pas au profil : même chemin que le modèle et le curseur), actif par défaut, repliable — voir §5 `home.html` | Rend l'avatar réellement persistant. ⚠ ~~Ce qui reste : la **conversation** transversale (le chat vit encore dans `home.html` seul), et la tension du mode simplifié (§7)~~ *(corrigé le 2026-10-31 : le mini-chat est sur toute page depuis le 2026-09-22, §5 ; le mode simplifié est retiré le 2026-10-27, §7)* — ce qui reste : un seul chat (l'accueil en mode « complet » de la même brique, §9 ①) |
| 6 | Hygiène : CSS du volet vers `common/`, retrait du code mort (§6) | Mécanique, sans risque, mais sans valeur d'usage |
| 7 | **Explorateur : regrouper les apps par MONDE** (`media` / `lab` / `data`) + **changer d'app en cliquant son dossier** | Décidé 2026-08-25 avec l'UI du monde Data (`WAMA_DATA_WORLD.md §11.8 ⑦`) ; la catégorie `media` attend que les UI lab/data existent |
| 8 | **Tri / filtrage / recherche dans l'explorateur** | Inexistant aujourd'hui ; ⭐ pour le monde Data c'est un filtrage par **AXES du plan d'expérience** (`WAMA_DATA_WORLD.md §13`) — une seule brique pour les deux mondes, pas deux tris |

⚠ **NE PAS réécrire `wama-inspector.js`.** `suivi/journal/2026-07.md §25` et `§25bis` documentent deux
correctifs de ce fichier **entièrement revertés** — c'est la brique la plus consommée du
dépôt (14 pages), toute modification y est transverse par construction.

---

## 9. Questions ouvertes

1. **Assistant vs inspecteur dans le même volet** — le double usage peut dégrader l'UI/UX.
   Piste de Fabien : n'y garder que **l'avatar en tête** (discussion naturelle + guidage),
   avec une capacité nouvelle — **amener l'utilisateur sur la page qui convient** à sa
   demande. À réfléchir.
2. ~~**Repli élégant des volets à la volée** — souhaité, sans le « gros bouton » déjà essayé
   puis retiré parce qu'il polluait l'UI.~~ ✅ **LIVRÉ le 2026-10-10 (demande de Fabien)** —
   brique `WamaPanels`, montée par `base.html`, aucune app ne l'appelle. **Le geste est la
   frontière elle-même** : au repos rien de plus que le liseré ; au survol (après 0,12 s, pour
   qu'un pointeur qui passe ne fasse rien clignoter) une ligne et une pastille à chevron qui
   suit le pointeur ; clic = repli animé (0,22 s), la zone centrale et l'en-tête prennent la
   place. Volet replié : une trace fine au bord de la fenêtre le rouvre. Bouton accessible
   (clavier, `aria-expanded`). Au **doigt**, la pastille reste visible (mesure tablette du
   même jour : un geste qui n'existe qu'au survol n'existe pas au doigt). État par
   **navigateur** (localStorage — replier sur la tablette ne replie pas le poste de bureau),
   appliqué avant le premier rendu. Après chaque bascule, `resize` + `wama:panels` : cards v3,
   liens du studio et carte Leaflet se recalent sans rien connaître de la brique. Volet droit
   replié : l'avatar ne se charge pas, et l'indication « Réglages » de la card d'entrée devient
   « Réglages : afficher le volet », qui le rouvre. **Mesuré au navigateur** : zone centrale
   860 → 1500 px (1500 × 1000), canvas du studio 624 → 1264 px, liens à 0,08 px de leurs ports,
   tablette portrait 394 → 834 px. Gardes : `wama/common/tests/tests_panel_toggle.py`.
3. **Mode simplifié** — cf. §7.
4. **Trois états plutôt que deux** pour l'assistant (toujours visible / replié quand le
   contexte prime / jamais) — évite de choisir entre « perdu partout » et « encombrant ».
5. **Les volets à largeur de tablette** — partie mise en page du chantier tablette
   (`ROADMAP §27`, relevé du 2026-10-10, iPad Pro 11 émulé). **Mesuré, volets ouverts** : zone
   centrale 346 à 394 px sur 834 en portrait selon la page, 626 sur 1194 en paysage ; canvas du
   studio 158 px en portrait (438 en paysage), inutilisable. En portrait, la barre du haut se
   chevauche (« WAMA » sur « Simplifié », « Panneau » sur le nom du compte).
   ✅ Le **repli manuel** (question 2) rend 834 px au centre.
   ✅ **LIVRÉ le 2026-10-12** (`ROADMAP §27` étape 2) — le repli d'office et les deux barres :
   - **Deux contextes de largeur.** Sous le point de rupture `lg` de Bootstrap (992 px, lu dans
     sa feuille, `--bs-breakpoint-lg` — pas un nombre à nous) : volets **repliés d'office**,
     **un seul ouvert** (en ouvrir un replie l'autre), **mémoire à part**
     (`wama_panel_<côté>_narrow`). Le choix fait en grand n'est jamais écrit depuis le contexte
     étroit : il revient tel quel à la rotation en paysage, et l'étroit retrouve le sien au
     retour. Une seule écriture de la règle : `WamaPanelsContext`, posé par l'amorce de
     `base.html` avant le premier rendu, que la brique relit quand la largeur change.
     ⚠ La LARGEUR, pas le pointeur : une fenêtre étroite à la souris a le même problème de place
     qu'une tablette ; le pointeur décide de la taille des cibles (`wama-touch.css`), la largeur
     décide de la place des volets.
   - **Pousser, pas recouvrir — décision prise à la conception.** La note d'origine disait
     « volets en tiroir ». Un tiroir recouvre le centre ; or deux gestes centraux exigent un
     centre VIVANT pendant que le volet est ouvert : glisser de l'explorateur vers l'app
     (`filemanager.js:261`), et cliquer une card pour remplir l'inspecteur. Le volet ouvert
     pousse donc la zone centrale, comme en grand, et l'exclusivité garde au centre 594 à 634 px
     (portrait). Aucun voile, aucune fermeture « au clic dehors » : elle aurait refermé le
     panneau à chaque card cliquée.
   - **La barre du haut** était trois blocs, le logo posé en ABSOLU au centre : rien ne
     l'empêchait de recouvrir ses voisins, et il les recouvrait **dès 1 280 px de bureau**
     volets ouverts (« WAMA » sur « Simplifié », 71 px), pas seulement en tablette (la droite y
     débordait de 97 px sur le volet). Désormais une grille `1fr auto 1fr` : le logo reste au
     centre tant que les côtés y tiennent, se décale sinon, ne recouvre jamais. La barre est un
     **conteneur** (sa largeur n'est pas celle de la fenêtre : elle se loge entre les volets) et
     ses libellés s'effacent derrière leur icône, du moins utile au plus utile — le mode
     (720 px), le nom du compte (580), « Applications » (440) —, masqués à l'œil seulement (forme
     `.visually-hidden` de Bootstrap : le lecteur d'écran les lit toujours). Nom du compte borné
     à 16 caractères.
   - **Le pied**, même défaut, même remède : les ressources système, posées en absolu, couvraient
     le titre centré dès 834 px ; grille `1fr minmax(0, auto) 1fr`, le titre s'abrège au besoin.
   **Mesuré**, 6 pages × 6 profils (iPad Pro 11 portrait et paysage, iPad mini portrait,
   bureau 1 280 / 1 024 / 900) : **0 chevauchement** dans la barre (avant : 33 combinaisons sur 36 — seule la médiathèque, sans
   volet droit, y échappait en grand), **0
   recouvrement** au pied, 0 défilement horizontal, 0 erreur console ; centre en portrait **394
   → 834 px** (studio : canvas pleine largeur, il en avait 158). Barre seule balayée de 320 à
   820 px, nom réel puis nom en lettres larges : aucun chevauchement. Gardes :
   `tests_panel_toggle` (l'amorce PUIS la brique, jouées dans V8 sur la même mémoire) et le
   scénario nocturne **`common.layout.tablet`** (`ui_smoke_layout.py` : portrait → paysage →
   portrait, puis bureau), vérifié **rouge** sur l'ancienne mise en page réinjectée (barre 77 px,
   pied 170 px).
   ⏳ Ce qui reste hors de cette étape : un téléphone (sous ~600 px, un volet ouvert laisse peu
   au centre — hors du périmètre tablette), et les gestes (`ROADMAP §27` étape 3).
   ✅ *2026-10-28* : le téléphone et les grands écrans sont mesurés chaque nuit —
   **`common.layout.screens`** (`ui_smoke_layout.py`, 8 écrans de 3 440 px en 21:9 à 390 px ×
   l'accueil, le journal, le calendrier et chaque app découverte), les mesures de
   `common.layout.tablet` plus tout élément VISIBLE hors de l'écran. Au téléphone, le pied ne
   garde que les pourcentages des ressources (son titre laisse sa place). Relevé, défauts trouvés
   et corrigés : `ROADMAP §27`.
   ✅ *2026-10-28* : le CENTRE d'une page d'app en briques est rejoué chaque nuit —
   **`common.centre_layout`** (`ui_smoke_surfaces.py`, §3-ter étape ④).

## 10. Une seule recherche partout — ✅ 2026-12-29 (demande de Fabien)

> *« J'aimerais un seul moteur de recherche commun partout dans wama qui s'adapte au contenu de la brique UI qui porte la
> recherche »*, branché sur la traduction, et *« la recherche dans les menus app et profile […] n'avoir qu'à cliquer dessus »*.

**Avant** : une barre commune (une trentaine de pages et les files), mais huit recherches écrites à part, quatre règles de comparaison en
JavaScript, et la traduction pour le seul contenu des images des files.

**La règle, une fois** — `common/utils/search_terms.py` et son jumeau `wama-search.js` (`WamaSearch`), tenus égaux par un test :
1. ce qui est **tapé** répond par morceaux, sans casse ni accents, mots dans n'importe quel ordre ;
2. sa **traduction** (français et anglais, par `TranslatorService`, langue du compte comme langue d'origine) s'y AJOUTE, par mots entiers —
   sans quoi « cat » répondrait à « catalogue » — et se dit : « aussi : tree ». Elle ne retire jamais une réponse, et une traduction qui
   échoue ou tarde laisse la recherche d'avant (un service muet n'est pas « rien à ajouter » : la page redemandera) ;
3. une page à liste filtrée par le serveur reçoit la traduction dans l'adresse (`?also=`) ; un visiteur sans compte n'en a pas.

| la brique | ce qu'elle cherche |
|---|---|
| barre de filtrage (registres, files, journal, « Mon RAG », médiathèque) | ses lignes ou ses cards ; les files gardent en plus le contenu des images (`WAMA_MEMORY §7sexies`) |
| modèles, fonctions | leur catalogue, sans perdre leurs facettes |
| explorateur, classeurs, sélecteur de médias, listes de choix, constellations | noms de fichiers, d'éléments, d'options |
| banques de médias | la banque est interrogée avec le mot tapé PUIS sa traduction, sans doublon (« banc » : 0 chez Freesound, « bench » : 311) |
| menus Applications et Profil | les pages que le compte peut ouvrir (`navigation.searched_pages`, la même règle que `open_page`) : taper, Entrée ou un clic |

**Deux menus, une recherche** (décision de Fabien, 2026-12-29, après discussion : *« on garde ce que tu as fait, on précise juste à quel menu
appartiennent les résultats »*). Applications dit où travailler, Profil ce qui est à moi et ce qu'est la plateforme : on les garde séparés pour
PARCOURIR ; pour CHERCHER, chacun trouve tout. Les réponses du menu ouvert viennent d'abord, les autres sous « Ailleurs dans WAMA » avec le nom de leur
menu (`navigation.NAV_MENUS`, dit par le serveur) ; « Ailleurs » ne passe devant que s'il porte le nom exact, ou un nom là où ce menu n'a
qu'une description. Une app masquée de son menu le dit (« masquée du menu »).
Pages d'aucun des deux menus, qu'on atteint donc aussi par là : celles de l'accueil (« Présentations & annexes » : présentations, rapports,
archives), les constellations (ouvertes depuis leur registre), les notifications (la cloche), « Accès aux applications » (depuis la gestion des
utilisateurs).

**Ne part pas à la traduction, volontairement** : une liste de PERSONNES (comptes, limites, partages, projets — `data-f-translate="0"`, exigé de
toute barre dont l'invite parle de personnes), la complétion d'une personne à qui partager (règle du moteur, sans accents, côté serveur :
`card_transfer.suggest_recipients`), les noms de modèles cherchés chez leurs fournisseurs, les lieux du cam_analyzer (sa liste de résultats, elle,
se traduit).

⏳ **Relevé à la relecture à neuf du 2026-12-29, non corrigé** : les recherches de l'ASSISTANT (`find_user_files`, `list_my_rag`, `list_my_items`,
la médiathèque) suivent la règle sans la traduction, le modèle choisissant lui-même ses mots ; un mot traduit fait parcourir deux fois les fichiers
à l'explorateur ; une file demande la même traduction par deux routes ; aux banques, « Charger plus » attend la traduction ; « ß » ne se compare pas
pareil des deux côtés.

**L'aperçu rapide d'une card de la médiathèque** : le bouton de lecture joue le son, la vidéo ou l'objet 3D DANS la card
(`WamaMediaPreview.quickPreview`, le même rendu que la modale) ; un seul à la fois, et la modale reste au clic sur l'image.

Gardes : `tests_search_engine` (dont « aucune recherche à côté du moteur ») ; gestes `common.nav_search`, barre et banques de la médiathèque,
explorateur.

## Voir aussi
- `WAMA_DATA_WORLD.md §11.8` — l'UI du monde Data hérite de la file Médias ; les évolutions ⑦ du
  volet gauche (regroupement par monde, clic-pour-changer-d'app) sont décidées là et tracées §8.
- `INSPECTOR_DETAIL_FIELDS.md` — schéma canonique des champs de détail (contenu, pas structure).
- `WAMA_LLM.md §1` — contrat de surface de l'assistant (le tour ne porte jamais d'audio).
- `CARD_DESIGN.md` — anatomie des cards, source de la sélection qui nourrit l'inspecteur.
