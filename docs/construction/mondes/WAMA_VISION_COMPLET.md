# WAMA — Web App for Multimodal Automation

*Vision, architecture et trajectoire — document de référence unique*

**Août 2026** — confronté au code le 2026-10-26

> ---
> ### 🧭 À propos de ce document
>
> Ce document **remplace** la vision v1 (juillet 2026), sa v2 annotée, l'analyse critique et
> l'état des lieux vision ↔ code — tous archivés : `docs/construction/archive/WAMA_Vision_Complet.md`,
> `docs/construction/archive/WAMA_Vision_Complet_v2.md`, `docs/construction/archive/VISION_CRITIQUE.md`,
> `docs/construction/archive/VISION_STATUS.md`. Les 13 correctifs de l'analyse critique, tissés en annotations
> dans la v2, sont ici fondus dans le texte de premier rang. La confrontation au réel, qui vivait
> dans l'ex-VISION_STATUS, vit désormais **dans le corps du document** sous forme de marquage par
> section.
>
> **Convention de lecture (discipline verbale)** : le **présent de l'indicatif décrit ce qui
> existe** ; le futur et le conditionnel décrivent ce qui est visé. Chaque partie porte un
> marquage d'état — **✅ acquis** · **🔄 en chantier** · **⏳ visé** · **📜 doctrine** (acté, pas du
> code) — daté de la dernière confrontation au code (2026-08-27 pour cette édition ; confrontation complète
> reprise les 2026-10-26 et 2026-11-10, chaque correction y porte sa date). Le marquage
> de maturité `[ÉTAGÈRE]` (intégration d'outils existants) / `[INGÉNIERIE]` (construction
> maîtrisée) / `[RECHERCHE]` (problème ouvert, axe de collaboration scientifique) qualifie les
> ambitions.
>
> **Ce que ce document n'est pas** : le suivi opérationnel des chantiers (→ `PROJECT_STATUS.md` +
> `ROADMAP.md`), ni la spécification des mécanismes (→ les docs de référence par domaine listés
> dans `CLAUDE.md`). Il donne le POURQUOI et le VERS QUOI ; les docs de domaine donnent le COMMENT.
> ---

---

# Sommaire

- **Résumé exécutif**
- **Partie 1 — Philosophie** : capitaliser plutôt que reproduire · métadonnée-driven ·
  sobriété numérique · reproductibilité et provenance
- **Partie 2 — Les quatre mondes** : Médias, Data, Lab, Transversal · la glu inter-mondes ·
  accès et appartenance organisationnelle · question ouverte : traçabilité des mondes
- **Partie 3 — Architecture fondatrice : les manifestes** : le manifeste comme contrat ·
  les 7 kinds · composition et anatomie · prospection et rôles LLM · auto-instanciation gatée ·
  export d'une application hors de WAMA (prospectif)
- **Partie 4 — Le Studio et l'orchestration**
- **Partie 5 — IA transverse** : rôle et skills · pipeline de prompts · traduction ·
  mémoire et RAG · adaptateurs de format · l'assistant comme interface
- **Partie 6 — Création multimédia** : apps génératives · médiathèque créative ·
  chaîne narrative (gatée) · pédagogie, enseignement et entraînement (volet ouvert le 2026-11-19) ·
  instruments virtuels et méta-instrument
- **Partie 7 — Le monde Lab** : Cam Analyzer, Face Analyzer, décomposition en capacités
- **Partie 8 — Le monde Data et l'apprentissage** : socle temporel · plan d'expérience ·
  Data Comprehender · garde-fous méthodologiques · modèles appris et boucle de simulation
- **Partie 9 — Médiathèque institutionnelle et système d'information** : conformité et confiance
- **Partie 10 — Opérations** : batch · auto-maintenance et vérification · veille et
  évaluation continue
- **Partie 11 — Infrastructure et modèle de réalisation** : périphériques et contrôleurs
  externes (visé, 2026-11-19)
- **Partie 12 — Interconnexion conversationnelle et routage des modèles**
- **Partie 13 — Non-objectifs, séquencement et parcours d'adoption**
- **Conclusion**

---

# Résumé exécutif

WAMA (**Web App for Multimodal Automation**) est une plateforme web d'intelligence artificielle
développée dans un laboratoire de recherche en sciences cognitives appliquées aux mobilités
(Université Gustave Eiffel). Née de besoins concrets — anonymisation RGPD de corpus vidéo,
transcription d'entretiens, préparation de stimuli expérimentaux, analyse de comportements — elle
est aujourd'hui **opérationnelle** : une douzaine d'applications en service (dix génériques, deux
métier), accessibles depuis un navigateur, exécutées sur GPU en interne. Chaque compte est **100 % local par défaut** : aucune donnée de
recherche ne quitte l'établissement sans un choix explicite du profil (cloud souverain, puis
commercial, plafonné — *précisé le 2026-10-26*, `accounts/models.py` `cloud_policy` /
`cloud_hosting_max`).

WAMA n'est pas un catalogue d'outils juxtaposés : c'est un environnement unifié où chaque
application déclare ses capacités (entrées, sorties, paramètres, modèles) dans un format commun —
le **manifeste** — qui permet de les enchaîner en pipelines reproductibles, de les piloter par un
assistant IA et de partager entre elles les ressources GPU et les modèles. Cette conception fait
de WAMA un **cadre d'accueil** : chaque nouveau modèle IA, chaque nouvelle application devient une
capacité supplémentaire de l'écosystème, immédiatement combinable avec les autres.

> **Une donnée brute → une analyse → une application → une connaissance exploitable.**

L'objectif n'est pas de remplacer les développeurs ou les chercheurs par une génération massive de
code : cette approche montre vite ses limites dès qu'il s'agit de systèmes complexes, maintenables
et cohérents. L'objectif est une **capitalisation** :

- les modèles deviennent des composants ;
- les applications deviennent des capacités ;
- les workflows deviennent des objets reproductibles ;
- les données deviennent intelligibles ;
- les connaissances deviennent accessibles.

---

# Partie 1 — Philosophie

## 1.1 Capitaliser plutôt que reproduire 📜

L'arrivée massive de nouveaux modèles d'IA crée un paradoxe bien connu des laboratoires : les
capacités progressent très vite, mais leur intégration opérationnelle reste longue et répétitive.
Chaque équipe recommence les mêmes tâches — installation de modèles, création d'interfaces,
gestion des paramètres, adaptation des formats, scripts jetables — et ce travail est rarement
mutualisé.

WAMA prend le contre-pied de cette dispersion. Sa philosophie tient en quatre temps :

1. **développer une fois** une capacité complexe ;
2. **la documenter** par un manifeste ;
3. **l'exposer** dans l'écosystème ;
4. **la réutiliser** dans de nouveaux contextes.

Le code devient une infrastructure stable, les applications des assemblages de capacités, les
workflows des objets reproductibles. Cette philosophie est appliquée dans le dépôt lui-même
(règle « zéro duplication, tout ce qui sert deux apps vit dans `common/` », briques communes
réutilisées par 4 à 12 applications) : la thèse n'est pas un vœu, elle est validée par la
pratique quotidienne du projet.

## 1.2 Métadonnée-driven : l'UI s'auto-génère ✅

L'interface ne s'écrit pas à la main application par application : elle **se génère à partir des
descriptions** des éléments (application, modèle, paramètre, item). Le volet de détail se remplit
depuis les métadonnées ; les modales de paramètres se rendent depuis un schéma déclaré ; le
descriptif d'un moteur vient de son catalogue ; les champs-prompt déclarent leur pipeline de
traitement. **Soigner les métadonnées à la source est ce qui remplit l'UI** — et c'est la même
source qui nourrit les manifestes, l'assistant et le Studio.

Corollaire : l'homogénéité est un objectif de design, pas un effet de bord. L'utilisateur
retrouve partout les mêmes gestes (mêmes boutons, même volet droit, même file d'attente) ; les
spécificités légitimes d'une application se **déclarent** (capacités, schémas) au lieu de se
coder en dur.
*Constaté le 2026-10-26* : l'apparence elle-même se déclare — thèmes déclarés (`common/themes.py` :
sombre, clair, chartes UGE et La Suite, thème personnel ou tiré d'une charte graphique en PDF),
plus aucune couleur écrite en dur (2026-10-18/20) ; et les mêmes gestes valent au doigt (brique
commune de gestes, tablette — ROADMAP §27).
*Constaté le 2026-10-29* : une page se COMPOSE de briques UI déclarées au registre — sections du
volet, centre des pages d'apps, pages d'édition — que chacun dispose à sa main (gardé par compte et
par page, épinglé, empilé, ouvert dans une autre fenêtre) ; chaque brique déclare ses raccourcis
clavier (une touche, un propriétaire), que l'aide de la page, les infobulles et l'assistant lisent
de la même source ; le cadenas et l'aide vivent dans l'en-tête de toute page (`WAMA_VOLETS §3-ter`).
*Constaté le 2026-12-20* : chaque brique déclare sa NATURE de hauteur (à son contenu, qui remplit sa
place, ou qui défile) ; deux briques jointes partagent la frontière qu'on déplace (Maj la décolle) ;
une brique ramenée sous sa taille minimale ne montre plus que son titre, à la verticale quand elle
est trop étroite ; la grille du centre compte 48 colonnes (`WAMA_VOLETS §3-ter`, marches ① et ②).
*Constaté le 2026-12-24* : **l'interface est un LEGO** (Fabien, 2026-12-19 : *« dans OBS, c'est comme un
légo »*). Une page d'application est faite de trois briques MÈRES — la zone centrale et ses deux volets, que
l'on pose contre le bord que l'on veut —, chacune faite de briques, qui peuvent en contenir d'autres sans
limite de profondeur. Un seul jeu de gestes à tous les étages : poser au bord place à côté, poser au centre
imbrique, poser sur le titre superpose en onglets, tirer une frontière partage la place, replier ne laisse
que le titre. *« Ce qu'on peut faire sur des briques UI hors composition, on peut aussi le faire dans une
composition »* (Fabien, 2026-12-23) — à la souris, au clavier et par l'assistant (`WAMA_VOLETS §3-ter`,
marche 4). Une page DÉCLARE aussi le cadre que WAMA met autour d'elle (en-tête, explorateur, pied) et peut s'en
passer : c'est le gabarit d'une app montrée seule (marche 5). ✅ La card composée de briques (2026-12-24 : ses parts s'arrangent comme celles d'une page, sur une card
pour toutes). ⏳ La publication
d'une app à son adresse, les pages du monde Lab, et le centre des catalogues et des pages à part (registres,
médiathèque, model manager, accueil… : relevé du 2026-12-26, `WAMA_VOLETS §3-ter`, « Cartographie »).

## 1.3 L'IA est dans la chaîne, pas à côté 📜

Traduction et enrichissement de prompts, correction assistée, sélection de modèle consciente de
la VRAM, auto-maintenance, prospection de modèles : l'IA n'est pas une application parmi
d'autres, elle est une **couche transverse** que toutes les applications traversent. Chaque
application expose en retour ses actions à l'assistant (API d'outils) : l'écosystème est
pilotable en langage naturel parce que chaque brique se décrit.

## 1.4 Sobriété numérique : le juste dimensionnement comme principe d'architecture 📜→🔄

L'usage courant de l'IA générative s'est installé sur un réflexe coûteux : adresser chaque
requête, même triviale, à de très grands modèles généralistes hébergés dans le cloud. Or une
grande partie des tâches réelles d'un laboratoire — transcrire un entretien, flouter une vidéo,
décrire une image, extraire un tableau — est accomplie aussi bien, et parfois mieux, par des
modèles spécialisés de taille dix à cent fois inférieure.

WAMA fait de ce constat un principe d'architecture, porté par des mécanismes concrets :

- **le juste dimensionnement par routage** — la couche de sélection oriente chaque requête vers
  le plus petit modèle capable de la traiter correctement (sélection VRAM-aware et par tiers,
  ✅ en place). Le recours à un modèle cloud reste possible mais devient un **choix explicite**,
  réservé aux tâches qui le justifient et aux données qui l'autorisent — jamais un défaut ;
- **des modèles résidents plutôt que rechargés** — maintien en mémoire GPU et partage entre
  applications (`keep_loaded`, ✅), au lieu de cycles de chargement/déchargement qui consomment
  sans produire ;
- **la mutualisation du matériel** — une infrastructure commune à bon taux de charge plutôt que
  des stations individuelles sous-utilisées ; les traitements massifs regroupés en lots et
  planifiés hors des pics (🔄 files batch en place ; ✅ *2026-09-28* : une card, une sélection ou un
  lot se programme, et une tâche longue part d'elle-même dans les heures creuses mesurées sur
  l'activité réelle — `common/services/scheduled_actions.py`) ;
- **la mesure comme condition du pilotage** — suivi de la consommation par utilisateur et par
  application (🔄 statistiques d'exécution par modèle en place ; rapport de sobriété ⏳) ;
- **la proximité des données** — les corpus volumineux sont traités sur le réseau local : aucun
  aller-retour massif vers des infrastructures distantes.

Ce positionnement se veut rigoureux plutôt que militant : l'argument porte sur ce qui dépend
réellement de la plateforme — dimensionner le modèle à la tâche, éviter le gaspillage de cycles,
mutualiser, mesurer — et il converge avec les arguments de souveraineté et de coût.

## 1.5 Reproductibilité et provenance : garantie de premier rang 📜→🔄

Une tension traversait les premières versions de cette vision : « l'utilisateur n'a pas à savoir
quel modèle tourne » contre « les workflows sont reproductibles ». Elle est tranchée : le confort
d'abstraction vaut pour l'USAGE, jamais pour la PREUVE. **L'orchestration choisit librement le
modèle, mais chaque exécution journalise modèle, version, paramètres et données d'entrée**, et
tout résultat doit pouvoir être restitué en « fiche de méthode » citable — un matériel et
méthodes prêt pour publication. Les germes existent (états de run du Studio, statistiques
d'exécution par modèle, `extra_info` des items — enrichis depuis : provenance de l'entrée de chaque
card, empreinte comprise, `InputProvenance`, 2026-09-11 ; réglages de tirage communs — température,
graine, top_p — déclarés par moteur, 2026-10-22) ; l'érection en garantie exportable de premier
rang est en chantier. Pour une plateforme de recherche, c'est la provenance qui est l'objet
scientifique — l'abstraction devient un argument au lieu d'une contradiction.
⏳ *Visé (2026-11-12, idée de Fabien)* : la reproductibilité vaut aussi pour les MODÈLES. Chaque
modèle porterait deux notes mesurées, au sens de la métrologie — sa **répétabilité** (mêmes
conditions : déterminisme à graine fixée, dispersion à graine libre) et sa **reproductibilité**
(une condition change : quantification, moteur, environnement, machine) —, avec la courbe de sa
dispersion en fonction des réglages de tirage. Ce ne sont pas des notes de qualité : elles disent
ce qu'une fiche de méthode peut promettre (`WAMA_QUALITE` M9).

## 1.6 Accessibilité : se servir de WAMA sans voir, sans entendre, sans lire aisément 📜→🔄

📜 *Orientation donnée par Fabien le 2026-12-08* : *« J'aimerais que WAMA soit orienté
accessibilité aux personnes présentant un handicap, mal voyant, dyslexie, sourd ou mal-entendant
(assistant signant plus tard). »* Comme l'homogénéité (point 2 de la philosophie), c'est un
objectif de CONCEPTION, pas un effet de bord : une brique commune qui l'offre l'offre partout, et
c'est par les briques communes qu'on l'étend — jamais page par page.
- ✅ **Écouter le texte d'une page** : la lecture DÉCLARÉE de la voix commune (`data-wama-listen`,
  `wama-assistant-voice.js`) — l'« À propos » et l'« Aide » des apps, la doc lue dans WAMA (une
  section par titre), les notifications, les souvenirs, les descriptions du volet droit, et depuis
  le 2026-12-08 la fenêtre d'aide de la page (raccourcis clavier, disposition, gestes).
- ✅ **Tout au clavier** : les raccourcis de chaque brique sont déclarés au registre, dits par l'aide
  de la page et l'infobulle des boutons, et se redonnent à d'autres touches (`WamaKeys.remap`).
- ✅ **L'assistant à la voix** (dictée et réponse dite) ; **les sous-titres** d'un son ou d'une
  vidéo (Transcriber, `.srt` / `.vtt`).
- ⏳ **Les touches DITES en mots** : la voix lit aujourd'hui « ? », « ↑ / ↓ », « J / K / L » tels
  quels ; une touche devrait se dire par son nom (« point d'interrogation », « flèche haut »).
- ⏳ **Malvoyance et dyslexie** : un réglage de compte pour la taille du texte, l'espacement, une
  police adaptée et un contraste renforcé — aucun n'existe (relevé le 2026-12-08).
- ⏳ **Surdité** : que tout ce qui SONNE ait un équivalent VU (le métronome, une alerte sonore, la
  voix de l'assistant écrite à côté) ; **plus tard, un assistant qui signe** (avatar en langue des
  signes).

---

# Partie 2 — Les quatre mondes

> 📜 Doctrine actée le 2026-07-20, traduite en arborescence le 2026-08-22 (trois racines de code).
> C'est l'ossature de la plateforme : **WAMA s'organise en mondes qui communiquent** et
> convergent en deux lieux de rencontre — le **Studio** (chaînage) et la **médiathèque**
> (partage).

## 2.1 Les mondes et leur nature

| Monde | Contenu | Entrées/sorties | État (2026-08-27) |
|---|---|---|---|
| **Médias** | les applications génériques de traitement de médias | média → média | ✅ dix apps en service |
| **Data** | le moteur de données scientifiques (`wama_data/`) : référentiel temporel, lecteurs, fonctions typées, sessions | données → tri/traitement → données | 🔄 socle réel (moteur sans UI ; premières entrées/sorties Data au Studio, 2026-10-11) |
| **Lab** | les applications métier de recherche (`wama_lab/`) | domaine-spécifique | 🔄 Cam Analyzer avancé ; Face Analyzer : analyse vidéo en service, temps réel et file commune à porter |
| **Transversal** | le substrat commun : assistant IA, model manager, mémoire/RAG, pipeline de prompts, Studio, médiathèque, comptes | services partagés | 🔄 riche et vivant |

**Monde Médias — les dix applications génériques ✅** : Anonymizer (floutage visages/plaques,
conformité RGPD), Transcriber (transcription multi-moteurs, diarisation, éditeur de correction
assisté), Synthesizer (synthèse vocale, clonage de voix), Describer (description IA de médias par
LLM multimodaux locaux), Reader (OCR typographié et manuscrit ; partitions imprimées rendues
gravées et éditables — décision de Fabien du 2026-11-06, 🔄 *08/11* : moteur copisteria installé
par la route, lecture de partition intégrée au Reader avec sa page d'édition, ⏳ mesurée sur de
vrais scans, `PROSPECTION_PIPELINE §Session du 2026-11-07`), Imager (génération d'images et de
vidéos), Composer (génération musicale et effets sonores), Avatarizer (avatars parlants,
synchronisation labiale), Enhancer (super-résolution, débruitage), Converter (conversion
universelle de formats).

**Monde Data 🔄** : il porte l'exploitation des données expérimentales hétérogènes — signaux
physiologiques, oculométrie, comportement, trajectoires, données véhicule. Son socle est réel
(voir Partie 8) : couche temporelle universelle, lecteurs de formats d'acquisition, catalogue de
fonctions typées, manifeste de dataset exécutable. Son UI et son application généraliste
(Data Analyzer) restent à construire. *Précisé le 2026-09-15* : le Data Analyzer est l'**app-file du
monde Data** (même file que les apps Médias, `WAMA_DATA_WORLD §11.8`) et **entre dans `APP_CATALOG`
sous le monde `data`** — ses cards portent des pipelines composés de modules
(`WAMA_APP_GENERATION_ROUTE.md §10.6` point 6.3).
🔄 *Relevé du 2026-11-10* : les deux premières briques d'interface du monde Data (courbes dans le temps, vidéo horloge de l'axe) existent, communes (`wama/common/surfaces.py:1017`), employées d'abord par le Face Analyzer ; ⏳ le Data Analyzer.

**Monde Lab 🔄** : les applications scientifiques spécifiques, là où se concentre l'expertise
difficilement automatisable (voir Partie 7). Sa trajectoire est la décomposition progressive en
capacités réutilisables.

**Monde Transversal 🔄** : le substrat — il est en réalité plus un substrat qu'un monde-pair,
mais le traiter comme un monde reste cohérent pour l'UX (une porte d'entrée par monde).

## 2.2 La glu inter-mondes : capacités et ports typés 📜✅

Un monde est un **regroupement et un palier d'accès, pas un silo**. Le sens de l'architecture est
que les mondes **communiquent** : le Studio chaîne une app Médias → une fonction Data → une
analyse Lab. Ce qui rend l'inter-mondes sûr et guidé, c'est le **système de capacités et de ports
typés** (catalogue d'applications + catalogue de fonctions + taxonomie de types de données) : la
glu vit dans le substrat (`wama/common/catalog/`), jamais dans un monde — et le registre ne
connaît jamais ses producteurs (chaque monde déclare ses fonctions dans son propre démarrage
d'application). La réutilisation inter-mondes existe et se mesure : le monde Lab consomme
aujourd'hui les briques communes du substrat (console, utilitaires vidéo, socle JS, pipeline de
prompts…).

Le monde classe la **finalité** d'une brique ; sa capacité vit dans ses ports et ses kinds. Une
classification de monde discutable est cosmétique, jamais structurelle.

✅ **Répondu par Fabien le 2026-12-29** (ex-question « dossiers-de-code-par-nature » : des apps deviennent inter-mondes, ranger le
code par monde a-t-il encore un sens ?) : *« je propose de ne rien déplacer pour le moment et de le faire si besoin plus tard, mais
sans décision figée à ce sujet »*. Rien ne change donc, ni ici ni dans `AGENTS.md`. Ce que la relecture a établi :
- **le monde est une étiquette, et c'était écrit** : le paragraphe au-dessus, et `WAMA_MANIFEST_SPEC` depuis le 2026-07-21
  (« cosmétique (navigation), jamais structurelle »). Il se lit d'une DÉCLARATION (`app_registry.app_world`), jamais du dossier ;
- **`wama_data/` garde son intérêt même si toutes les apps restent dans `wama/`** : il n'en contient aucune. La proposition d'origine
  (`ROADMAP §18`, 2026-07-27, faite le 2026-08-22) était de sortir du commun ce qui n'est pas de la plateforme : le moteur de
  données (lecteurs, bases écrites, axe des temps, fonctions). C'est une bibliothèque, et elle grandit ;
- **`wama_lab/`** (Fabien) : ces apps avaient été isolées pour leurs bibliothèques spécifiques, leurs venvs dédiés, et *« ne pas
  être figé dans le formalisme du tronc commun »* ; *« les choses ont beaucoup évolué et le but est un alignement parfait »*. ⏳ Elles
  ne sont pas portées ; leur place se rediscutera, s'il le faut, quand elles le seront.

## 2.3 Accès : tier × rôles × appartenance organisationnelle ✅ (socle) 🔄 (gating par monde)

L'accès réutilise le modèle de profils et permissions existant, sur trois axes :

1. **tier** (niveau de compte) ;
2. **rôles métier cumulatifs** (déclarés par application) ;
3. **appartenance organisationnelle** — chaque utilisateur appartient à un arbre d'unités
   *université → département → labo/service → équipe → utilisateur*.

Cet arbre (`OrgUnit`, ✅ livré, alimenté par LDAP/SUPANN au login) est **la colonne vertébrale
partagée de trois usages — un seul modèle, ne jamais dupliquer** : (a) l'héritage de la mémoire
et du RAG ; (b) les **scopes de partage** (« avec mon équipe / mon labo / mon université », mixin
`ScopedVisibility` appliqué à la médiathèque, aux fonctions utilisateur et à la mémoire — et, au
relevé du 2026-10-26, aux cards et lots des dix apps, aux pipelines du Studio, aux modèles, skills
et thèmes ; 🔄 chantier PROVENANCE, ROADMAP §29, ouvert le 2026-10-18 : tout élément est
« Système » ou a un auteur et une portée, une promotion se valide par un administrateur) ; (c) le
gating d'accès. S'y ajoute la couche **Projet** (✅), transverse à l'arbre : un projet traverse
les organisations (partenaires d'autres laboratoires ou universités) et constitue un quatrième
scope de visibilité. L'accès à un MONDE est un gate grossier au-dessus des rôles par app
(ex. *chercheur* → Lab + Data + Transversal ; *utilisateur* de base → Médias) — ce gate reste ⏳,
verrouillé par la question ci-dessous.

## 2.4 Question ouverte : la traçabilité des mondes 🔄

Fait mesuré : `world` n'est aujourd'hui **ni déclaré ni fiable** — il est dérivé du groupe de
navigation de l'UI, ce qui contredit la doctrine (un renommage d'étiquette déplacerait une app de
monde en silence). **Préalable n°1 : déclarer le monde (catalogue/manifeste) au lieu de
l'inférer.** Piste proposée (non actée) : deux champs — `origine` (le monde où la brique est née,
fait immuable) et `portee` (les mondes où sa réutilisation est reconnue, déclaratif) ; l'écart
entre les deux est le seul signal utile, et il est mécaniquement mesurable. Sans cette
traçabilité, rien ne plante — le coût est en réponses fausses silencieuses : collision de
vocabulaire (déjà survenue autour de « librairie »), taxonomies de types qui divergent,
hypothèses média cachées réutilisées en data, gate d'accès par monde impossible, grille de
conformité média appliquée à tort à une app data. ⚠ Ne jamais faire du monde une **frontière**
de réutilisation : il manque une traçabilité, pas une autorisation.

✅ **DÉCIDÉ le 2026-09-15 (Fabien) : chaque app DÉCLARE son monde** ; menus, accueil, pages d'app et
catalogues en dérivent (`WAMA_APP_GENERATION_ROUTE.md §10.6` point 6.1). 🔄 **Déclaration livrée le
2026-10-02** pour les dix apps du catalogue (`world` dans `APP_CATALOG`, accesseur
`app_registry.app_world()`) : la déduction par le groupe de la matrice d'accès est retirée, et
transcriber, reader, describer et converter, qu'elle rangeait `data` ou `transverse`, sont en
`media` dans `manifests/apps/`. ✅ *Même jour* : les surfaces hors catalogue (Lab, Studio,
médiathèque, model manager) se déclarent par `register_surface(…, world=…)`, et le monde d'une
fonction se dérive de l'app qui la porte (`manifests/builtin/function.py` `_spec_world`) —
*constaté le 2026-10-26*. ~~⏳ Restent les surfaces dérivées (menu, accueil et `/apps/` groupés par
monde — même point 6.1) et le gate d'accès par monde.~~ ✅ *Constaté le 2026-10-31* : menu, accueil
et `/apps/` sont groupés par monde, en une lecture (`app_registry.get_app_groups`, lue par
`common/services/navigation.py`) ; ⏳ reste le gate d'accès par monde (`accounts/permissions.py` ne
fait que TRIER par monde). La piste `origine`/`portee` ci-dessus reste une
proposition non actée.

---

# Partie 3 — Architecture fondatrice : les manifestes

![Vue d'ensemble de l'architecture WAMA — de l'interface utilisateur aux données et connaissances](../../arch.png)

## 3.1 Le manifeste comme contrat ✅ (formalisme) 🔄 (write-back)

Le manifeste est le concept fondamental de WAMA. **Il ne génère pas de code : il décrit une
capacité existante.** *(Précisé le 2026-10-31 : il n'EST pas du code — des générateurs,
`common/manifests/codegen/`, en DÉRIVENT le code d'une app, au bac à sable et sous revue humaine,
§3.5.)* Il constitue un contrat entre une application, des modèles, des données,
un utilisateur et des ressources matérielles : capacités (verbe, modalités), entrées/sorties
typées, paramètres (schéma), contraintes (VRAM, dépendances, licences).

Le formalisme est **livré** (2026-07 → 2026-08) : enveloppe commune, registre de **7 kinds**
(`app`, `model`, `function`, `library`, `dataset`, `pipeline`, `project`), ingestion
*validate → sandbox → promote* idempotente, transactionnelle et réversible, composition par
`requires`, corpus versionné dans `manifests/`. Le manifeste est la **source unique** ; les
registres en sont des projections — jamais l'inverse. Ce qui reste en chantier est le
**write-back code-gen** des facettes d'application (le manifeste régénérant l'app), gaté par
l'uniformisation des dix apps génériques.

Réf. : `WAMA_MANIFEST_SPEC.md` (formalisme) · `WAMA_MANIFEST_ARCHITECTURE.md` (flux).

## 3.2 Composition et anatomie des modèles ✅

Deux mécanismes récents (2026-08) étendent le contrat au **corps des modèles** :

- la **composition** (`requires`) relie une app à ses modèles et librairies : le manifeste d'une
  app déclare ce qu'elle consomme, l'ingestion résout la chaîne ;
- l'**anatomie déclarée** (`body.composition`) décrit une fois les constituants d'un modèle
  composite (tokenizer, encodeurs, poids par rôle) — et cette déclaration unique est consommée
  **à la fois** par l'installation (quels fichiers tirer) et par le backend générique qui le
  charge. Premier cas réel : le backend audio composé du Composer. La leçon est générale :
  *l'anatomie d'un modèle se déclare une fois ; l'install et l'exécution la lisent.*

## 3.3 Gestion intelligente des modèles ✅ (le pan le plus mûr)

WAMA traite les modèles comme des ressources dynamiques : catalogue unique (`AIModel`),
découverte, installation depuis spec (variantes quantisées choisies AVANT install et persistées),
désinstallation, sélection VRAM-aware et par tiers, singleton `keep_loaded`, statistiques
d'exécution, ETA auto-apprenant, sauvegarde miroir — et un gouverneur de ressources qui sait ce qui tourne,
demande la libération à son détenteur et ne l'obtient que par accord explicite (2026-09-20), au
grain du process (2026-10-14), et choisit la précision de chargement qu'un moteur déclare savoir
appliquer, sur ce que la carte peut libérer (✅ FLUX, 2026-11-05 — et des poids réduits publiés à
part, installés par la route : le GGUF Q8_0 de FLUX.1-dev, 2026-11-06 ; ⏳ le choix du déchargement et
l'affichage ✅/⚙/⛔ à l'installation, `ROADMAP §Gouvernance` point 5). L'objectif n'est pas d'exécuter un modèle,
mais de **gérer un écosystème de modèles actifs** sur un budget de VRAM contraint.

## 3.4 Veille et prospection : des rôles LLM gouvernés 🔄

La chaîne de prospection est opérationnelle : découverte de modèles candidats → fiches
d'évaluation → jugement (VRAM, licence, intérêt par application) → installation ou rejet motivé.
Elle est **gouvernée** : passes LLM déclenchées explicitement, jamais en tâche de fond
silencieuse ; l'humain valide. Elle se structure en **rôles** spécialisés (bibliothécaire pour
les manifestes de librairies ; éclaireur et intégrateur pour la prospection — premiers runs au
2026-08-27 ; première intégration complète par la chaîne des rôles, YuE2, le 2026-10-01 ; une
librairie se désinstalle aussi par la route depuis le 2026-10-26). Deux issues par candidat : **intégration directe** (le modèle améliore une
capacité existante — manifeste, configuration, tests) ou **nouvelle capacité** (le modèle ouvre
un domaine — proposition d'application, gatée comme ci-dessous).

Réf. : `wama/model_manager/PROSPECTION_PIPELINE.md`.

## 3.5 Auto-instanciation d'applications ⏳→🔄 `[RECHERCHE→INGÉNIERIE]` — gatée

Le manifeste permet à terme l'instanciation automatique d'applications généralistes : un nouveau
modèle apparaît, WAMA analyse ses capacités, crée ou complète son manifeste, l'intègre comme
capacité combinable. Cette perspective est l'**aboutissement** de la route manifeste, pas son
point de départ. Séquence verrouillée : uniformisation des apps → manifeste formel → conformité
exécutable → scaffold EN DERNIER, toujours avec revue humaine. L'écart mesuré entre « une IA
analyse un dépôt » et un résultat fiable (campagnes d'audit locales : affirmations d'absence
fausses dans 4 rapports sur 6) justifie ce gating : on ne promet pas une trajectoire naturelle,
on décrit un pari dont chaque maillon doit être validé.

🔄 *Constaté le 2026-10-26* : les premières apps sont NÉES d'un manifeste au bac à sable
(`app_sandbox create --from-manifest`) — Writer (2026-10-01), Translator (2026-10-16, brouillon
produit par le rôle `app` de wama-dev-ai), deux jumelles entièrement régénérées (2026-10-20) —,
privées à leur auteur, revues par un humain, jamais promues d'office.
🔄 *Relevé du 2026-11-10* : depuis les 1ᵉʳ et 2 novembre, une app née d'un manifeste reçoit ses outils et son nœud du Studio par dérivation de sa déclaration, et son créateur ou un administrateur peut l'ouvrir à d'autres développeurs (`request_app_access`, `grant_app_access`) ; elle n'est jamais promue pour autant.

## 3.6 Exporter une application hors de WAMA ⏳ `[INGÉNIERIE]` — prospectif

Une application construite dans WAMA — née d'un manifeste, éditée et améliorée au bac à sable par
l'assistant — doit pouvoir **sortir de WAMA** : un exécutable autonome (Windows d'abord), une app
installable à part. L'export est **déterministe**, comme la génération : il lit le manifeste, le
code généré et les moteurs déclarés, sans modèle de langage. Il ne vaut que pour une application
**complète et fonctionnelle par génération** : c'est le manifeste qui fait foi, pas une copie
retouchée.

La forme visée n'est pas d'empaqueter la plateforme entière, mais **deux étages** : un **cœur**
(file, cards, paramètres, tâches, installation et gouvernance des modèles, interface commune) qui
ne connaît aucune application ni aucun service de plateforme, et les **applications**, posées
dessus. Les services de plateforme (assistant, partage, mémoire, studio) deviennent des
extensions, présentes quand elles sont installées. Ce découpage est aussi celui que vise la
réorganisation en mondes : il servirait WAMA lui-même (apps à la carte, déploiement partiel).

Une application à modèles IA emporte sa route d'installation, son catalogue et son gouverneur, qui
doit alors savoir arbitrer sur n'importe quel poste — processeur seul compris — et plus seulement
sur la carte NVIDIA du serveur. *Mesure, piste et prérequis (2026-11-06) : `ROADMAP §18.3` et
§Gouvernance des ressources point 6.*

⏳ **L'application COMPLÈTE — précisé par Fabien le 2026-11-10.** Dans tous les mondes, une app
pourra recevoir des **pages d'édition par process qui en ont besoin**, ouvertes depuis le bouton ✎
de la card, **un onglet par process** (mécanisme commun) : l'app devient alors l'interface d'un
pipeline complet. Des interfaces avancées de projets GitHub pourront y entrer sous forme de pages
d'édition suivant le pipeline — **réexprimées en briques UI**, jamais embarquées telles quelles
(`WAMA_DATA_WORLD §11.8 ①`, règle des bibliothèques). C'est ce qui rend l'export utile et ouvre une
seconde forme : **un site web simplifié**, sans la complexité de WAMA, où la file d'attente devient
un **back-end invisible** qui gère le travail **par projet** — au monde Data, les lots se forment
déjà par les axes du plan d'expérience (§13 de `WAMA_DATA_WORLD`). ⚠ Ce n'est pas le « mode
simplifié » retiré le 2026-10-27 (`WAMA_VOLETS §7`, R182), qui masquait seulement les volets.

⏳ **L'édition LÉGÈRE dans l'aperçu — précisé par Fabien le 2026-11-19.** L'aperçu d'une card (la
visionneuse) est en lecture seule par principe, mais il porte déjà un onglet par process qui a une
sortie : *« on peut voir arriver des cas d'usage d'édition légère dans la preview et pas uniquement
dans la page d'édition. Peut-être que certaines applications pourraient avoir leur édition
directement dans la preview, sans forcément nécessiter de page d'édition à part entière »* — le
pendant des onglets d'édition par process de la page d'édition ci-dessus, *« un alignement
intéressant d'un point de vue UI/UX »*. Décision du même jour : **ouvrir l'aperçu en écriture là où
c'est justifié**, c'est-à-dire là où un onglet le DÉCLARE ; premier cas, le mixeur des pistes
séparées du Composer (régler les niveaux, lancer la refusion), puis un mixage rapide depuis l'aperçu
d'une partition (des potentiomètres plutôt que des curseurs, pour la place).

---

# Partie 4 — Le Studio et l'orchestration

## 4.1 Le Studio ✅ (V1 réelle) 🔄 (couverture)

Le Studio est l'environnement central d'orchestration : construction de chaînes de traitement
par programmation graphique — graphes, nœuds, connexions, paramètres, workflows sauvegardés.
L'inspiration ComfyUI s'arrête au principe : là où ComfyUI orchestre des pipelines de génération
visuelle, WAMA orchestre **l'IA, les données, les applications métier, les médias et les
workflows scientifiques**.
*Précisé le 2026-09-15 → `WAMA_APP_GENERATION_ROUTE.md §10.6`* : le Studio est l'**éditeur en graphe
des pipelines** — le même objet que porte chaque card de file ; l'**exécution est commune** à toutes
les files (un moteur, une ligne par process), pas propre au Studio.
*Constaté le 2026-10-31* : chaque app Médias DÉCLARE les process de sa card
(`common/services/process_pipeline.py` — `ProcessSpec`, `register_app_pipeline`, appelé par les
`function_specs.py` des 10 apps ; `manifests/pipelines/<app>.json`) ; ce moteur commun dit ce qu'un
lancement rejoue, ce qui est périmé (`STALE`) et l'état de la card. *(Corrigé le 2026-11-02 : la
ligne disait « ⏳ le Studio n'exécute pas encore ces pipelines comme un nœud ».)* Le Studio les
exécute par le nœud APP — il crée une card, qui joue tout le pipeline déclaré de son app
(`studio/tasks.py`). ✅ Le type de nœud `pipeline` (codé le 2026-11-02, ROUTE §10.6 3.1) pose, lui,
les pipelines ENREGISTRÉS du Studio, qu'aucune app ne porte ; ✅ depuis le 2026-11-06, le nœud
SURCHARGE les réglages de ses nœuds internes, à la manière des valeurs propres d'une fille de lot
(ROUTE §10.6 3.1, marche 3).

État réel : canvas, persistance et **exécution réelle** (moteur d'exécution topologique via l'API
d'outils, suivi par nœud, cards d'entrée/sortie reliées à la médiathèque) sont livrés ;
~~la couverture des runners par application est partielle~~ (corrigé le 2026-09-15 : les 10 apps
génériques passent par le runner générique, et les fonctions du catalogue sont des nœuds exécutables
depuis le 2026-09-09) ; ~~le batch orchestré et le fan-out parallèle restent à faire~~ ✅ *le lot
orchestré est livré le 2026-10-20* (plusieurs fichiers ou un fichier de lot → le pipeline tourne
une fois par élément, cards rangées en un lot, ZIP du run — `studio/tasks.py` `_execute_lot`),
avec les cards d'entrée médias et les lignes d'exécution communes (`ProcessRun`, 2026-10-03) ;
⏳ reste le fan-out **parallèle** (les éléments s'exécutent l'un après l'autre).

## 4.2 Le graphe de capacités ✅🔄

Un nœud n'est pas seulement un appel de modèle : il peut représenter une application complète,
une analyse scientifique, un traitement data, une source de données — et un **pipeline enregistré**
(type de nœud ✅ codé le 2026-11-02, `bc490607d`, ROUTE §10.6 point 3.1 — *corrigé le 2026-11-10*). Les **ports typés** sont
dérivés des déclarations du catalogue (pas d'adaptateurs écrits à la main côté Studio — c'est le
**contrat uniforme** : quand une app ne s'y conforme pas, on finit le port de l'app, on n'écrit
pas d'adaptateur). Les types scientifiques (DataFrame, signaux, embeddings) rejoindront le typage
avec la connexion du monde Data (*2026-10-26* : `timeseries` et `signal` sont déjà dans la
taxonomie, `common/catalog/data_types.py`) — la règle de compatibilité entre un port `audio` (média) et un
port `signal` (data) est une décision à trancher explicitement, pas en silence (cf. §2.4).

---

# Partie 5 — IA transverse

Un modèle n'a de valeur opérationnelle que dans un environnement qui lui fournit le bon contexte,
les bonnes connaissances et les bonnes interfaces. WAMA intègre ces couches une fois, pour toutes
les applications.

## 5.1 Rôle et skills : deux niveaux d'enrichissement ✅ (skills, rôles de l'assistant) ⏳ (skills institutionnels)

- **Rôle** — identité macro, stable : définit *qui répond* (assistant recherche, assistant
  développement…). Un seul rôle actif à la fois.
- **Skill** — procédure micro, dynamique et composable : définit *comment traiter* la tâche
  précise. Plusieurs skills se cumulent, déclenchés selon l'intention.

Les skills de prompt par application sont livrés (résolution par app et domaine, endpoint commun
✨). Les familles visées restent : skills spécialisés modèle, skills domaine, skills développeur,
skills institutionnels (couplés au RAG organisationnel, ⏳), skills utilisateur.
*Constaté le 2026-10-26* : ✅ les rôles de l'assistant existent — cinq domaines déclarés
(général, scientifique, graphisme, développement, investigation), un seul actif à la fois
(`common/utils/assistant_skills.py`, 2026-08-21 ; *+ le 2026-10-29, deux postures de réflexion non
annoncées, Contradicteur et Méthodologie, chargées par l'assistant ou un sous-agent — §5.7 ; + le 2026-11-16, quatre postures des six chapeaux de De Bono*) ; 🔄 un skill utilisateur a un auteur et une
portée, et se promeut par un administrateur (2026-10-20).
*+ le 2026-10-30, un domaine « Modèles » (`wama/common/utils/assistant_skills.py:75`) — relevé du 2026-11-10.*

## 5.2 La chaîne unifiée du prompt au modèle ✅ (socle) 🔄 (RAG branché, QC)

`Prompt utilisateur → rôle → skills → mémoire/RAG → sélection du modèle → traduction linguistique → adaptateur de format → dispatch`

Le socle est opérationnel (`process_prompt` : traduction → skill → enrichissement → émission,
transparence en console). Les champs-prompt se **déclarent** dans les métadonnées d'application ;
la traduction et l'enrichissement ne se patchent jamais par app. ~~Restent à câbler le branchement
mémoire/RAG dans l'étape d'enrichissement~~ *Corrigé le 2026-10-26* : le branchement RAG existe
(Hook B, opt-in `rag=True`, `prompt_pipeline.py`, 2026-08-21) et sert les domaines de l'assistant
qui le déclarent ; aucune app ne l'active encore. Le contrôle qualité post-génération a son premier
germe : des mesures sans référence, déclarées par process (`result_evaluation.register_check`,
2026-10-22).

Réf. : `WAMA_LLM.md` (document de référence de toute la couche LLM).

## 5.3 Traduction linguistique entrée/sortie ✅ (entrée) ⏳ (sortie, i18n)

*(relevé du 2026-12-26 : la sortie est EN PARTIE faite, un process commun « Traduction » depuis le
21/12, le Describer d'abord ; l'i18n de l'interface reste à faire.)*

La traduction décorrèle la langue de l'utilisateur, celle des données et celle du modèle. En
**entrée** : identification de la langue, estimation de la capacité du modèle cible, pivot
anglais si nécessaire — livré, transparent (🌐 en console). En **sortie** : la brique existe mais
n'est pas câblée au dernier relevé ; l'i18n statique de l'interface reste à faire. Règle : on
câble la **langue**, jamais la **traduction** en dur.
↳ *(relevé du 2026-12-26 : l'ancienne brique jamais appelée (`translate_output`) est retirée le 23/12
(`92f0c9d17`) ; la sortie se traduit par le process commun ; restent les autres apps qui rendent un
texte, et l'i18n.)*

## 5.4 Traduction consciente de la structure documentaire ⏳→🔄 `[INGÉNIERIE]`

La difficulté d'une traduction ou d'une analyse de document n'est pas linguistique mais
structurelle : texte courant, figures, images contenant du texte. WAMA vise une brique commune —
un **parseur structurel de document** partagé (Describer, Translator — né au bac à sable le 2026-10-16 —, toute app manipulant
des documents composites) : `document → parseur (texte / figures / images-texte) → traitement
ciblé → réassemblage, mise en page conservée`. Le texte intégré aux images suit OCR → traduction
→ réinsertion.

🔄 *2026-10-28* : premier maillon décidé — et construit le jour même (`common/utils/document_text.py`,
mécanisme `document_text` ; précisé le 2026-10-31) — la **couche texte** d'un document (extraire les passages
avec leur emplacement, les réécrire sur place), commune à l'Anonymizer (domaine document : occulter
en conservant exactement la forme) et au Translator (`ROADMAP §16.4bis`). Le Writer reste le geste
de qui veut REVOIR la mise en forme, par chaînage, jamais celui qui la conserve.

🔄 *2026-10-29/30* : le Translator traduit un DOCX ou un PDF en gardant sa forme — style de chaque
bloc, mots en gras ou en exposant, tableaux cellule par cellule, étiquettes des figures
VECTORIELLES (`document_text`, `ROADMAP §10.B`). Le texte d'une image entre par l'OCR qui rend la
PLACE de ce qu'il lit (contrat `read_lines`, docTR) : une page SCANNÉE se lit, se traduit et se
réécrit à sa place, pixels effacés dessous — étape optionnelle du Translator, dont l'interrupteur
se propose d'après le fichier déposé ; la même couche servira au domaine document de l'Anonymizer
et au Reader. 🔄 *30/10* : le texte dessiné DANS les images d'un PDF natif suit la même voie (lu
dans les pixels de l'image, effacé, réécrit à sa place) ; deux passages mis en forme que la
traduction inverse gardent chacun leur style. ⏳ Reste le jugement sur un vrai scan.

🔄 *2026-11-02* : **l'Anonymizer occulte un document** — son domaine `document` (PDF, DOCX) détecte
les données personnelles du texte, lignes de l'OCR comprises, et les remplace par leur libellé dans
le fichier même ; un passage lu sur un scan s'efface dans ses boîtes de mots, le reste du scan
intact (`ROADMAP §16.4bis`). ⏳ La correction humaine par passage, et la mesure sur un vrai jeu.

## 5.5 Mémoire et RAG : livrés sur Postgres + pgvector, extension par l'usage ✅🔄

> ⚠ Cette section remplace le plan antérieur (« ChromaDB, zéro code ») : la brique a été
> construite ailleurs et autrement. `WAMA_MEMORY.md` fait foi.

La brique **mémoire + RAG + journal utilisateur** est livrée (2026-08) : un seul mécanisme sur
**Postgres + pgvector**, dont le scoping **hérite** de la visibilité par unités
(`ScopedVisibility` — le même arbre organisationnel que l'accès, cf. §2.3), avec un journal
utilisateur consultable. Principe structurant : **l'entrée au RAG est un GESTE** (un dépôt
explicite), pas une aspiration silencieuse.

La trajectoire reste incrémentale, dans l'ordre imposé par l'ex-critique : (1) niveau utilisateur
utile — livré ; (2) **mesure d'usage réelle** ; (3) extension aux niveaux équipe/labo/université
**si et seulement si** la valeur du niveau de base est démontrée. La hiérarchie de gouvernance
est une conséquence de l'usage, pas un préalable d'architecture.

*Constaté le 2026-10-26* : un service de vectorisation commun, un espace par nature de média
(2026-10-20), un embedder passé à `qwen3-embedding:4b` avec réindexation complète (2026-10-19), un
lot nocturne et un bouton « Vectoriser maintenant » (2026-10-16).

*Constaté le 2026-12-01* : un document du RAG se partage par le geste des cards (décision de
Fabien : « le même geste, la même modale ») — le niveau **projet** et le partage à une personne
sont livrés (`WAMA_MEMORY §7ter`). La modale commune offre aussi toute unité qui couvre le compte
(université comprise) et le public : pour un document du RAG, son registre les ferme (l'unité
principale et le projet seuls), parce que la règle 2 du §12 réserve l'extension hiérarchique à
après la mesure d'usage — **décidé par Fabien le même jour** : *« on peut les laisser fermés tant
qu'on n'a pas encore l'usage. Labo + utilisateur suffit actuellement »*, le projet gardé. À une
personne, un document se PROPOSE et n'entre dans son rappel qu'après son accord.

## 5.6 Adaptateurs de modèle : compilation de format ✅🔄

À ne pas confondre avec la traduction linguistique : certains modèles imposent un schéma de
requête strict (une liste d'objets pour un modèle de segmentation, pas des phrases). Cette
adaptation est une **compilation déterministe** exécutée juste avant l'appel — la séparer du
raisonnement du LLM évite de polluer son contexte avec du formatage.

## 5.7 L'assistant IA comme interface de l'écosystème ✅ (socle) 🔄 (boucle agentique riche)

L'assistant n'est pas le cœur du système : c'est une **interface naturelle** vers les capacités
existantes. Chaque application expose ses actions via l'API d'outils commune (une cinquantaine
d'outils au 2026-08-27, **86** au 2026-10-26, **127** au 2026-11-10 — source : `wama/tool_api.py`, `TOOL_REGISTRY`) : comprendre une demande, trouver
l'application, construire le traitement, le lancer, synthétiser. C'est le même pivot que le
Studio utilise pour exécuter ses nœuds — **un cerveau, N surfaces**. *(2026-10-26 : la boucle
enchaîne jusqu'à huit appels d'outils par tour, `assistant_engine.MAX_TOOL_ITERATIONS`, avec
investigation web, lecture d'images et retour des tâches terminées dans le fil.)*

**N cerveaux, les mêmes outils ✅ (2026-10-23).** Le modèle qui converse se choisit — local,
cloud souverain (Albert, ILaaS), cloud commercial (OpenRouter, Anthropic, l'abonnement Claude
Code) — et chacun atteint les MÊMES outils par la MÊME porte (`execute_tool`), avec les droits
du compte : la boucle de l'assistant pour les uns, le serveur MCP de WAMA pour l'abonnement Claude
Code, qui tourne sa propre boucle. Ce que le profil autorise en matière d'exposition des données
(« 100 % local », jusqu'au souverain, jusqu'au commercial) est jugé AVANT que le moindre outil
soit offert. Qu'un modèle sache vraiment appeler un outil se MESURE avant de le déclarer
(`llm_gateway_check --tools`) ✅ *(relevé du 2026-12-26 : mesuré le 26/10 ; reste
`mistral-medium-latest`.)* — ILaaS, le principal cloud souverain, à mesurer sur ses six
modèles à la sortie de sa maintenance.
✅ *Relevé du 2026-11-10* : ILaaS mesuré le 2026-10-26 à sa sortie de maintenance, cinq modèles sur six déclarés `native_tools` (`2c1fcacdb`) ; ⏳ `mistral-medium-latest` à rejouer (saturé).

**Plusieurs agents pour une demande, une réflexion de RECHERCHE 🔄 (Fabien, 2026-10-29).** Au-delà
de l'assistant de laboratoire : mener ensemble plusieurs travaux (un audit, une recherche sur le web,
un diagnostic, un plan d'implémentation), réfléchir en profondeur à une question de recherche — un
**council** de plusieurs modèles —, jusqu'à la bibliographie. ✅ le socle : un sous-agent est un tour
de la même boucle, borné et en lecture seule (`WAMA_HARNESS §7.4`, étape 1). ✅ la délégation par
l'assistant (étapes 2-3, 2026-10-29) : un réglage « Sous-agents » (« Auto » : proposés quand le curseur
est sur Qualité, et c'est le modèle qui juge, selon la tâche, s'il en a besoin), au plus six
sous-agents par tour, **en même temps, un par serveur** (local, Albert, ILaaS — mesuré : 4,9 s au
lieu de 11,1 s pour trois appels). ✅ le council, comme une COMPOSITION et non un mode figé : des
agents spécialisés déclarés en rôles (contradicteur, méthodologie…), de un à cinq sur la même
question, conclus par un vote, par un décideur, ou par une relecture croisée où chacun classe les
avis anonymes des autres avant le décideur (le « LLM Council » de Karpathy) ; l'arbitre se choisit,
Claude par l'abonnement compris, qui juge alors sans aucun outil. 🔄 *(relevé du 2026-12-26 : depuis le
01/12, `search_publications` (lignes suivantes).)* une source SAVANTE parmi
les outils — aujourd'hui seuls le web et les documents de WAMA (bibliographie en pipeline :
`ROADMAP §21.5`). 🔄 *2026-12-01* : la source savante existe — OpenAlex, Crossref, HAL et arXiv
interrogés ensemble par l'outil `search_publications`, que l'agent bibliographe du concile reçoit
(`WAMA_HARNESS §7.4`) ; clé de chacun au profil. ⏳ l'app d'exploration en constellation, le
Bibliographer (`ROADMAP §33`, marches M2 à M7).

---

# Partie 6 — Création multimédia

> 📜 Ancrage : les capacités créatives se justifient par des cas d'usage laboratoire nommés —
> vidéos de restitution d'expérimentations, supports pédagogiques et MOOC, capsules de
> vulgarisation, illustrations de publications et de réponses à appels à projets, consignes
> expérimentales standardisées (voix clonée), stimuli contrôlés. Chaque brique de cette partie
> doit pouvoir citer son client interne ; à défaut, elle relève de l'exploration opportuniste et
> passe après les non-objectifs (Partie 13).

## 6.1 Les applications génératives ✅

L'Imager (génération d'images et vidéos : fichiers de référence, mots-clés imposés, enrichissement
de prompts, catalogue de modèles actifs), le Composer (génération musicale — dont le premier
**backend composé** générique chargeant un modèle par son anatomie déclarée, cf. §3.2), le
Synthesizer (TTS multi-moteurs, clonage), l'Avatarizer (synchronisation labiale) constituent la
chaîne générative. ~~La chaîne `texte → TTS → avatar` **est** déjà une composition Studio.~~
**Corrigé le 2026-09-15** : la chaîne `texte → TTS → avatar` existe **dans l'Avatarizer** (TTS
optionnel, dérivé du texte fourni, depuis le 2026-08-28 — `MODES_QUEUE_UX.md §2bis`) et reste
composable au Studio.

L'objectif n'est jamais « générer une image » mais une **création contrôlée et reproductible** :
références, contraintes, provenance conservée. Cohérence de personnages inter-scènes et direction
artistique persistante : entre `[INGÉNIERIE]` et `[RECHERCHE]` — prototyper avant de promettre.
*(2026-10-26 : image → objet 3D écrit, non exécuté, 2026-09-13 ; l'avatar 3D de l'assistant est en
médiathèque, 2026-10-21.)* *(⏳ 2026-12-27 : la place de la 3D dans WAMA — modeler, animer, imprimer, rejouer une situation, jouer un avatar : `ROADMAP §17ter.1`.)*

## 6.2 Médiathèque créative ✅ (socle) 🔄 (sémantique)

La médiathèque gère les actifs partagés (voix, images, documents), l'apport Creative Commons
(fournisseurs libres intégrés), licence et origine portées par chaque média, la promotion par
scope (privé / unité / projet / public). Un média n'est pas un fichier : c'est un objet porteur
de son auteur, sa licence, son origine, ses tags — et à terme son embedding et ses relations
(recherche sémantique : avec l'extension du RAG). 🔄 *Constaté le 2026-10-26* : la recherche par
le contenu des images existe dans les files des apps (espace `media`, `MediaVector`, 2026-10-20) ;
la médiathèque ne l'emploie pas encore.

## 6.3 La chaîne narrative : Story Director, storyboard, montage ⏳ — gatée

L'horizon reste une chaîne complète `idée → scénario → storyboard → plans → vidéo → son →
montage` où le storyboard est un objet structuré (durée, cadrage, personnages, références) envoyé
aux moteurs. **Gatée** par un Studio complet (runners pour toutes les apps, sorties gérées,
batch orchestré) et par un cas d'usage laboratoire nommé — voir non-objectifs.

> 📜 **Intention de Fabien (2026-11-24) — un seul temps et une seule imbrication pour tout WAMA** ⏳.
> Un film est une card qui porte le lot de ses séquences, chaque séquence une card qui porte le lot
> de ses plans ; l'ordre des cards est l'ordre du montage ; film et séquence ont une page de
> montage simplifiée (réordonner, poignées de début et de fin, transitions). Et au-delà du film :
> *« aligner tout le fonctionnement temporel de WAMA »* — la ligne de temps, les marqueurs
> (événements, segments), le découpage phrases/mots du Transcriber, les situations du monde Data —
> pour qu'un **Segmenter universel** serve les mondes Médias, Data et Lab, avec annotation manuelle
> ou par IA. Ce que cela viserait, et que n'offre aucun outil comparé : le même segment annotable,
> calculable, traitable, montable, et dérivable en card. Réflexion, comparaison aux outils
> existants, avis du concile et décisions (D1 à D14, validées le jour même) :
> `WAMA_APP_GENERATION_ROUTE.md §10.7`. ✅ Livré
> ce jour, son préalable : le rangement des cards dérivées à toute profondeur
> (`MODES_QUEUE_UX §5quater`). 🔄 Au 2026-11-29 (`§10.7.14`) : ✅ le lecteur commun des marques et
> les pistes déclarées (Transcriber, cam_analyzer, Describer, fichiers de données), les pistes
> AUTOMATIQUES d'un média (plans d'une vidéo, structure d'un morceau), la boucle sur les segments
> choisis, la zone temporelle sous l'aperçu de chaque card, les gestes d'une card (masquer,
> scinder, fusionner, nommer, défaire) rangés dans son emploi du fichier et posés À L'ÉCRAN, et
> la COUPE qu'ils font : sautée par l'aperçu, reçue par le traitement qui le déclare (la
> conversion du Converter, la première) ; ✅ *(relevé du 2026-12-26 : reçue par l'Anonymizer, l'Enhancer,
> le Transcriber, le Describer et l'Avatarizer le 01/12 (`ce603c79d`, `ca0b96e69`), par le Composer le
> 21/12 (`1aa207410`) ; reste la préparation du Transcriber.)* la coupe reçue par les autres traitements
> (ceux dont
> le résultat se date sur la source recevront les plages gardées), retailler / réordonner /
> extraire à l'écran, le film en séquences et plans, le Segmenter universel.
> ↳ *(relevé du 2026-12-26 : extraire (10/12, `316ffa53f`) et réordonner (14/12, `02e87df5e`) sont
> livrés ; restent le film en séquences et plans et le Segmenter universel.)*

## 6.4 Pédagogie, enseignement et entraînement ⏳ — volet ouvert le 2026-11-19 `[INGÉNIERIE]`

> 📜 **Intention de Fabien (2026-11-19)**, première consignation de ce volet : *« ces éléments
> touchent à la pédagogie et à l'enseignement, un volet que j'aimerais ouvrir et qui n'est pas
> encore commencé »* ; *« un bon complément pédagogique pour les professeurs »*. Rien n'est
> construit pour ce volet en tant que tel ; il s'appuie sur des briques qui, elles, existent.

**Une application d'enseignement (« Teacher », nom de travail)** — *« un peu dans l'esprit de
l'application Replika, mais beaucoup plus diversifiée, flexible et modulaire »* : enseigner à un
élève, le faire s'entraîner, l'évaluer.
- **Langues** : un avatar avec qui l'on converse dans différentes langues.
- **Matières** (histoire, géographie, mathématiques, musique…) enseignées dans différentes langues —
  et la COMBINAISON des deux : apprendre une langue et une matière en même temps, avec les termes et
  les spécificités du domaine.
- **Musique** : une lecture à « notes qui tombent » (*falling notes*) ; baisser le volume de la main
  droite ou gauche d'un piano ; régler le volume de CHAQUE piste d'une partition jouée en MIDI —
  le mixeur, qui sert aujourd'hui les pistes audio séparées (Composer), gérera aussi le MIDI ; le
  contrôle fin de la vitesse de lecture.
- **Évaluation « dans le bon sens du terme »** : un rapport de l'élève en sortie — le relevé de ses
  réussites et de ses erreurs (prononciation, notes jouées, réponses justes ou fausses), un
  compte rendu et une synthèse des points à travailler et à approfondir.
- **Interfaces construites par ASSEMBLAGE DE BRIQUES**, comme les pages d'édition aujourd'hui (§1.2) :
  on ajoute les briques nécessaires au fur et à mesure ; la synchronisation de l'ensemble est celle
  qui existe — l'axe de temps et le transport communs.

**Vidéos de démonstration, de cours, d'entraînement, de tutoriel** (Fabien, même jour, à placer
dans le Composer ou dans une autre application — question ouverte) : une caméra qui filme un batteur,
par exemple, la partition qui défile en bas de la page avec le transport ; ou sans caméra. Sous forme
de briques que l'utilisateur compose : une brique vidéo, une brique piano, une brique partition.
Ce que cela demande à la brique partition : un mode de **défilement continu sur une ligne** — ✅ construit le
2026-12-05 (interrupteur ⇆ de `score_view`, `options.line` d'un emplacement : une portée à sa taille, la tête de
lecture tenue au tiers de la largeur ; premier usage : la comparaison de deux versions, `WAMA_COLLABORATION §7.0`).
Références visuelles fournies par Fabien (captures de vidéos en ligne, `claude/Teacher_Screenshots/`,
douze images) : le musicien filmé au-dessus d'une partition qui défile sur une ligne avec sa tête de
lecture ; un instrument dessiné qui montre le geste (positions de coulisse numérotées d'un trombone,
touches enfoncées d'un clavier de piano, accords sur le cycle des quintes).

*Deux familles à ne pas confondre (Fabien, 2026-12-26) : « les vidéos pour illustrer, présenter et
démontrer WAMA et celles dédiées à l'enseignement et la pédagogie » — la même forme, deux usages. Ce
paragraphe porte la SECONDE : enseigner dans WAMA, par l'application Teacher ; la question de son domicile
reste ouverte. La première, qui montre WAMA lui-même, vit avec la page de présentation : §10.4 et
`ROADMAP §30.5`.*

**Ce qui existe et sur quoi ce volet s'appuierait** (✅, à vérifier au moment de construire) : l'axe de
temps et le transport communs, la brique partition et la lecture MIDI d'une partition, le mixeur des
pistes séparées du Composer, la composition de pages par briques déclarées (surfaces), l'avatar et
la voix de l'assistant, l'assistant multilingue, la mesure d'une sortie contre une référence
(`WAMA_QUALITE`). **Ce qui manque** (⏳) : l'application elle-même, une brique « clavier » et une
lecture à notes qui tombent, le volume par piste MIDI (le défilement sur une ligne : ✅ 2026-12-05), l'évaluation d'un
ÉLÈVE (et non d'un modèle), l'entrée d'instruments réels (§11.4).

## 6.5 Instruments virtuels et méta-instrument ⏳ `[RECHERCHE→INGÉNIERIE]`

> 📜 **Intention de Fabien (2026-11-19)** — un chantier qui accompagne §6.4 et §11.4 ; *« je ne sais
> pas encore où il faudrait mettre ça. Une nouvelle application dédiée à la musique ? »*

- **Récupérer et générer des modèles d'instruments 3D visuels et jouables** : voir les touches
  s'enfoncer sur l'instrument virtuel quand on joue sur son contrôleur MIDI ou son contrôleur
  corporel.
- **Finalité : un méta-instrument VIRTUEL** — contrôler plusieurs instruments et visuels par les
  mouvements du corps, des mains, des yeux (oculométrie), de la tête… utilisable avec un casque de
  réalité virtuelle ou en projection, diffusé sur un écran.
- Question ouverte : son domicile (une app musicale dédiée, le Composer, le Studio). À relier à
  l'objet 3D et à l'avatar 3D existants (§6.1) et au mode « main » des scènes 3D (les mains qui
  manipulent la scène, `common/scenes.py`, `navigation.scene_pages`).

## 6.6 Prompteur intelligent ⏳ `[INGÉNIERIE→RECHERCHE]`

> 📜 **Intention de Fabien (2026-12-04)** : *« j'imagine un prompteur intelligent. En général, un prompteur a
> un rythme défini à l'avance que l'on peut éventuellement faire évoluer en modifiant la vitesse de
> défilement. J'imagine un prompteur multimodal, sous forme d'une app dédiée qui se synchronise
> automatiquement. »* Rien n'est construit, aucun ordre n'est décidé.

Trois façons de mener le défilement :
- **Le média mène** : *« si le défilement doit suivre une chanson, une vidéo, etc, le défilement suit le
  media »*.
- **L'utilisateur mène**, en option. Musique : *« on suit les notes jouées par l'utilisateur (clavier midi
  par exemple, audio analysé en temps réel, etc) »*. Texte : *« on pourrait synchroniser le prompteur aux
  mouvements de bouche + parole analysée, pour se synchroniser au rythme de l'utilisateur »*.
- **La main**, toujours possible : *« réguler manuellement la vitesse de défilement avec un contrôleur,
  quand le registre des contrôleurs sera construit et les contrôleurs ajoutés »* (§11.4).

**Du commun réutilisable** — *« ça pourra servir dans l'application Teacher multidomaines pour s'adapter au
rythme de l'élève »* (§6.4) : ce qui suit l'utilisateur est une brique, l'app de prompteur en est un
premier emploi.

**Ce sur quoi il s'appuierait** (✅, à vérifier au moment de construire) : l'axe de temps commun, seule
horloge (`ROUTE §10.7`) — suivre un média, c'est le lire ; suivre l'utilisateur, c'est le PILOTER ; les
lignes datées d'un texte (`common/utils/subtitles.py`, `word_anchoring` qui retrouve un texte dans ce qu'on
entend) ; la brique partition et ses repères de mesure ; les points du visage (Face Landmarker, au contrat
commun) ; depuis le 2026-12-05, le défilement continu sur une ligne (§6.4). **Ce qui manque** (⏳) : l'app ; le suivi EN DIRECT d'une
voix ou d'un jeu contre un texte ou une partition connus ; l'entrée d'un clavier MIDI et des contrôleurs
(§11.4) ; un temps réel du visage (§7.2).

### 6.6.1 La frontière avec l'app d'enseignement, et ce que le prompteur montre — réflexion ouverte

> 📜 **Fabien, 2026-12-04** : *« ça pourrait être un bon 1er test de création d'app à partir de briques UI via
> la future page de création d'app »* ; *« j'imagine un domaine texte et un domaine musiques »* ; *« pouvoir non
> seulement faire défiler la partition et les paroles, mais aussi d'avoir une acquisition vidéo temps réel
> durant le défilement, la génération d'un avatar 3d jouant sur un instrument 3d »* ; *« il faut aussi faire
> attention, car l'application Teacher aura aussi ce genre d'application »* ; *« peut-être que la réponse, c'est
> le temps réel avec captation dans le prompteur et ce qui nécessite de la génération, plus long et se prépare
> dans l'app Teacher »*. Ses préréglages de page par niveaux : `WAMA_VOLETS §3-ter`.

**Avis du concile du 2026-12-04** (six chapeaux, modèles ILaaS et Albert ; le chapeau vert, tiré sur un petit
modèle, approuvait tout : rejoué avec un agent design, donc deux arbitres) :
- **Frontière : par le BUT**, cinq avis sur sept et les deux arbitres. Le Prompteur aide à dire, à jouer, à se
  filmer, sans juger ; l'enseignement fait apprendre, suit une progression, évalue. Contre le seul critère du
  temps : l'enseignement suivra lui aussi l'élève EN DIRECT (§6.4, §6.6), les deux apps auraient donc le même
  code. Formule retenue du chapeau vert : *ce qui sort en MÉDIA est au prompteur, ce qui sort en PROGRESSION est
  à l'enseignement*.
- **La captation pendant le défilement : au prompteur. L'avatar jouant d'un instrument : préparé** par
  l'enseignement ou un pipeline, et le prompteur le MONTRE comme une vidéo. L'idée de Fabien (le direct d'un
  côté, le préparé de l'autre) décrit donc bien où va chaque chose ; elle ne suffit pas à séparer les deux apps.
- **Premier essai de création d'app : oui, mais petit** — domaine texte, vitesse à la main ou média qui mène,
  caméra ; ni MIDI, ni suivi de la voix, ni 3D. Et APRÈS la palette et l'ajout d'une brique : on n'éprouve pas
  une page de composition qui n'existe pas.

**Relu contre le code** : le concile tenait la caméra pour une brique prête. Elle est une capture commune
(`common/js/wama-capture.js`) mais pas une brique du registre (`surfaces.BRICKS`) : à inscrire. La liste de
segments suit déjà la lecture (`segment_list`, `wama-follow.js`). L'indicateur « est-ce Teacher ? » proposé par
un arbitre est écarté : une app déclare ses briques, une brique ne connaît pas son app.

~~⏳ Attendu de Fabien : la frontière par le but ; le périmètre du premier essai.~~
✅ **DÉCIDÉ le 2026-12-05 (Fabien)** : la **frontière par le BUT** (*« Pour 1 ok »*) ; le **premier Prompteur** =
le domaine texte, la vitesse à la main ou menée par un média, la caméra — *« avec la vitesse réglée aussi sur les
mouvements de la bouche »*, à quoi la session des briques UI répond oui, avec une nuance : la bouche dit le RYTHME
(on parle ou non, à quelle allure), pas l'endroit du texte où l'on est — ça, il faut la parole reconnue (plus tard).
**Ce qui existe, lu au code** : la librairie MediaPipe de vision est déjà vendorisée
(`wama/static/vendors/mediapipe-tasks-vision-1.1.1/`) et sert aux gestes de la main (`wama-hands.js`, chargée à la
demande) ; elle porte aussi le repérage des points du visage, dont le modèle s'installera par la route ; la caméra
est une capture commune (`wama-capture.js`) à inscrire comme brique. Et l'ordre tient : la palette et l'ajout d'une
brique (`WAMA_VOLETS §3-ter`, marches ② et ③) sont livrés le même jour, avant l'essai. Le préréglage qui définit
toute l'interface d'une app (et l'adresse d'une app publiée) est un objet À PART du profil de réglages : décision
du même jour, `WAMA_VOLETS §3-ter`.

---

# Partie 7 — Le monde Lab

Une force de WAMA est de ne pas opposer applications généralistes et spécialisées : les
applications métier concentrent une expertise scientifique difficilement automatisable, et leur
trajectoire est la **décomposition progressive en capacités réutilisables**.

`Application métier (aujourd'hui) → code spécifique`
`Application métier (demain) → import → prétraitement → extraction → modèles → analyse → visualisation → export`

## 7.1 Cam Analyzer 🔄 avancé

Analyse des enregistrements caméra de navettes autonomes : détection des insertions de véhicules
en intersection par suivi (détection + tracking) croisé avec le GPS ; projection au sol, vue de
dessus, map-matching, indicateurs d'interaction. Pipeline quasi complet ; restent la calibration
des vitesses et les mesures absolues. Application adossée à un projet de recherche déposé.

Réf. : `wama_lab/cam_analyzer/CAM_ANALYZER_CHAINE_TRAITEMENT.md`.

## 7.2 Face Analyzer 🔄 analyse vidéo en service ; temps réel et file commune à porter

Analyse faciale en vidéo expérimentale : expressions, indicateurs physiologiques et
oculométriques, variables comportementales croisables avec les autres données. L'application
existe hors catalogue ; son intégration UI/file suit le standard des apps génériques.
🔄 *Relevé du 2026-11-10* : surface d'analyse en lecture seule (vidéo, six graphes sur l'axe commun), Face Landmarker au contrat commun, DeepFace et FER dans le service TensorFlow (`d6c9fc31a`) ; ⏳ passage à la file commune.

## 7.3 Vers le Studio ⏳→🔄

L'objectif n'est pas de posséder une application spécialisée mais de rendre ses capacités
accessibles : `nouvelle campagne vidéo → Cam Analyzer → extraction d'événements → analyse Data →
rapport automatique`, pipeline reproductible. Règle actée : **contrat uniforme** — jamais
d'adaptateurs côté Studio ; on finit le port de l'app.
🔄 *2026-09-29* : les passes du Cam Analyzer sont des pipelines déclarés (`manifests/pipelines/`),
ouverts au Studio en diagramme, et elles écrivent les lignes d'exécution communes (2026-10-04) ;
⏳ leur exécution depuis le Studio attend l'alignement des apps du Lab (décision n°8, ROUTE §10.6
6.1) — le type de nœud `pipeline` existe depuis le 2026-11-02, mais pour les seuls pipelines
enregistrés du Studio.

---

# Partie 8 — Le monde Data et l'apprentissage

## 8.1 Le socle Data : réel et testé ✅🔄

> ⚠ L'état « rien, zéro pandas » des premières confrontations (2026-07) est périmé : le monde
> Data a une racine de code dédiée et un socle mesuré (plusieurs centaines de tests au
> 2026-08-25). `WAMA_DATA_WORLD.md` fait foi.

Le moteur (`wama_data/core/`, sans dépendance au framework web) fournit : **référentiel temporel
universel** (synchronisation de flux multi-fréquences par horodatage — héritée des outils
existants du laboratoire), segmentation, conditions, codage, calcul, export ; des **lecteurs**
par format d'acquisition (fichiers de campagne, enregistrements RTMaps, tabulaire, format natif
`.wdat`) ; un **catalogue de fonctions typées** (déclarées par capacités d'entrée/sortie, glu
commune cf. §2.2) ; et le **manifeste de dataset exécutable** — un corpus se décrit, et cette
description s'exécute. Restent ~~le Calculator,~~ l'UI des modules et l'application généraliste
(Data Analyzer : exploration, DataFrames, statistiques, visualisations, rapports). *(Corrigé le
2026-09-15 : le moteur du Calculator est écrit et testé, `wama_data/modules.py:163-171` — reste son
emploi sur un corpus réel. Précisé le même jour : le Data Analyzer est l'app-file du monde Data,
entrant dans `APP_CATALOG`, ROUTE §10.6 point 6.3.)*

Principe de manifeste : **il déclare ce que le corpus EST, jamais ce qu'une analyse en fera.**

## 8.2 Le plan d'expérience comme donnée de première classe 📜 ✅ (formalisme)

Un corpus de recherche n'est pas un tas de fichiers : il porte un **plan** — unités
d'observation, regroupements comparés, conditions manipulées et croisées, covariables. Cette
structure est aujourd'hui encodée dans des arborescences de dossiers qui changent d'une
expérimentation à l'autre. WAMA modélise **le plan, pas l'arborescence** : un vocabulaire de
rôles fermé — `observation` (le grain), `factor`, `attribute` (critère SDMX) — à libellés ouverts,
avec nidification et croisement déclarés. C'est ce qui rend la taxonomie universelle — les mêmes trois rôles
décrivent une passation de conduite, une série d'essais mécaniques ou une campagne de comptage —
et ce qui permet à la couche statistique de **proposer le traitement licite** au lieu de le
demander. L'exploration assistée par IA d'une arborescence mal rangée reste un accélérateur,
jamais un passage obligé — et quand une IA propose un plan, elle propose une **structure
vérifiable mécaniquement** : la contre-épreuve est le corpus lui-même, pas un second avis.
*(Corrigé le 2026-10-26 : le plan est dans le kind `dataset` depuis le 2026-08-26,
`manifests/builtin/dataset.py` `AXIS_ROLES` ; covariable et bloc ont été écartés — ils nomment un
rôle dans un modèle statistique, pas un fait de corpus.)*

## 8.3 Data Comprehender : comprendre avant d'exploiter ⏳

L'évolution visée n'est pas un outil d'analyse de plus, mais un système capable de répondre à :
*« Qu'est-ce que cette donnée ? Comment peut-elle être exploitée ? Quelles autres données sont
pertinentes ? »* — sur les modalités du laboratoire : signaux physiologiques (EEG, fNIRS, ECG,
EDA), comportement, oculométrie, trajectoires, capteurs. Trois niveaux : identification
automatique (formats, structures, fréquences), indexation intelligente (métadonnées, embeddings,
relations, provenance), auto-labellisation par les modèles existants
(`vidéos brutes → objets → situations → événements → dataset exploitable`). La recherche devient
une intention : *« trouve les situations où la charge cognitive semble augmenter lors d'une
interaction complexe »*. Dépend du socle Data et de l'extension du RAG.

## 8.4 Garde-fous méthodologiques 📜 (s'appliquent à toute la partie)

Une exploration automatisée de données scientifiques sans cadre statistique est une machine à
artefacts (comparaisons multiples, corrélations fortuites, HARKing à l'échelle). Exigences :
**(1)** distinction explicite exploratoire vs confirmatoire — toute « découverte » du système est
étiquetée exploratoire tant qu'elle n'a pas été testée sur données indépendantes ; **(2)**
correction des comparaisons multiples et tailles d'effet systématiques ; **(3)** l'hypothèse
proposée par l'IA est validée par un chercheur AVANT d'entrer dans un pipeline confirmatoire ;
**(4)** journal des analyses lancées, y compris infructueuses, pour rendre le taux de fausses
découvertes estimable. C'est la condition de crédibilité de la « boucle de découverte » (§8.6)
auprès du public visé. `[RECHERCHE]` pour la boucle ; `[INGÉNIERIE]` pour l'indexation.

## 8.5 Modèles appris : WAMA déclare, déclenche, réingère 📜

Le maillon qui transforme des données en **modèle** — motifs récurrents, situations, profils
(p. ex. des profils de conduite croisés avec l'âge ou l'expérience) — obéit à trois bornes :

- **la détection des traces n'est pas de l'apprentissage** — un clignotant, une rotation de
  volant se calculent ; y mettre un réseau de neurones serait une erreur de niveau ;
- **WAMA n'entraîne pas.** Il **déclare, déclenche et réingère**. Le calcul lourd vit sur une
  infrastructure dédiée ; ce qui revient dans WAMA est la **provenance** du modèle (jeu de
  données, chaîne, métriques) — dans un contexte de recherche, c'est la provenance qui est
  l'objet scientifique, pas le fichier de poids ;
- **l'outillage du cycle de vie ML existe ailleurs** et ne sera pas réécrit : WAMA s'y relie.

Réf. : `WAMA_APPRENTISSAGE.md` (cadre — pas un chantier ouvert).

## 8.6 La boucle de simulation et la boucle de découverte ⏳ `[RECHERCHE]`

Un profil de conduite n'est pas qu'une description : c'est un **modèle comportemental
exécutable**. Rejoué en simulateur, il permet d'évaluer le réalisme de la reproduction, puis —
réalisme confirmé — de générer des données là où l'expérimentation coûte cher ou expose des
personnes. La boucle se referme : `données réelles → modèle → simulation → données synthétiques →
corpus`. Deux exigences non négociables : la nature synthétique d'une donnée est une **propriété
déclarée et propagée**, jamais devinée ; et on n'entraîne jamais un modèle sur des données
produites par le modèle qu'on évalue. Le réalisme se mesure (distributions comparées, classifieur
qui ne distingue plus le réel du simulé), il ne se juge pas à l'œil.

À plus long terme, la « boucle de découverte » (recherche de motifs, anomalies, hypothèses)
reste un horizon `[RECHERCHE]`, subordonné aux garde-fous de §8.4 — une étape essentielle en est
le problème ouvert de l'alignement multimodal : relier vidéo, EEG, trajectoires et événements
dans un même espace de représentations est un sujet de recherche, pas une brique planifiée — à
traiter comme axe de collaboration scientifique (thèse, projet).

---

# Partie 9 — Médiathèque institutionnelle et système d'information

## 9.1 Conformité et confiance : condition d'existence 📜

Passer d'un outil de laboratoire à une infrastructure institutionnelle change la nature du
projet ; la barrière d'adoption sera **réglementaire avant d'être technique**. Prérequis non
négociables : **RGPD** (base légale par traitement, registre, DPO associé dès la conception, DPIA
pour les médias impliquant des personnes) ; **droit à l'image et consentement** — en particulier
pour tout enregistrement ou transcription de réunions (information préalable, droits des
instances représentatives) ; **anonymisation** non plus comme app optionnelle mais comme porte
obligatoire avant tout partage élargi ou tout envoi cloud ; **authentification institutionnelle**
et traçabilité des accès (✅ LDAP, journal d'accès, modération de première connexion) ;
**rétention** paramétrée par profil (✅ implémentée — à ériger en garantie affichée) ; **droit à
l'effacement** d'un élément partagé (✅ 2026-12-24 : son propriétaire l'efface partout, un
administrateur valide dans le mois, `WAMA_COLLABORATION §4.8`). Cette
partie se présente comme une **offre de service** avec coût d'exploitation et engagements, pas
comme une extension logicielle.

## 9.2 Médiathèque institutionnelle intelligente ⏳ (socle ✅, premier maillon sémantique 🔄)

L'objectif est double : une infrastructure interne maîtrisant la gestion des ressources
numériques (photographies, vidéos, supports pédagogiques, captations, médias de communication —
souvent dispersés et sous-exploités), et sa transformation en base de connaissances multimédia :
`dépôt → analyse IA → métadonnées automatiques → indexation → recherche par le sens`. Le socle
existe (médiathèque, scopes, providers) ; l'analyse automatique à l'ingestion et l'indexation
sémantique suivent l'extension du RAG. *(2026-10-26 : le service de vectorisation commun et son
espace `media` texte + image existent et servent les files ; l'indexation à l'ingestion de la
médiathèque reste ⏳.)*

## 9.3 Système d'information laboratoire et réunions basées sur les faits ⏳

Au-delà de la médiathèque : rassembler projets, expérimentations, résultats, décisions et comptes
rendus en une mémoire organisationnelle interrogeable. L'assistant devient capable d'aider
concrètement : *« quels projets ont travaillé sur cette problématique ? »*, *« retrouve les
données de cette expérimentation »*, *« prépare les éléments factuels pour la réunion »*. La
discussion devient moins basée sur la reconstruction du passé, davantage sur l'analyse des
éléments disponibles. Non démarré ; matière première déjà solide (transcription + diarisation).

---

# Partie 10 — Opérations

## 10.1 Batch généralisé ✅🔄

Import batch unifié multi-formats, file d'attente commune, suivi par lot (total auto-réparé,
progression, ETA). Visé : le batch **orchestré** depuis le Studio
(`1000 vidéos → Cam Analyzer → extraction d'événements → analyse → rapport`).
✅ *2026-10-20* : un lot lancé depuis le Studio exécute le pipeline une fois par élément ; un lot se
programme, heures creuses comprises (2026-09-28) ; ⏳ exécution parallèle des éléments.
*Précisé le 2026-09-15 → ROUTE §10.6* : un lot = **N instances du même pipeline** sur des entrées
différentes, lançable depuis n'importe quelle file (le Studio compose le pipeline, il n'est pas le
seul lieu d'où le lancer).

## 10.2 Auto-maintenance et vérification 🔄

WAMA participe à sa propre maintenance : tests nocturnes gouvernés par un registre (runner
VRAM-aware), patches de compatibilité systématisés et rejouables, contrôles mécaniques des docs
et des gabarits, grille de conformité **mesurée** (82 critères au 2026-08-26, **112** sur 8 facettes au 2026-10-26, **114** au 2026-11-10,
rapport écrit par la commande — les booléens déclarés sont écrasés par la mesure).

Doctrine de vérification (`WAMA_VERIFICATION.md`) : **un critère de grille atteste une ADOPTION,
jamais un FONCTIONNEMENT** — seuls des gestes utilisateur exercés (clics réels, fichiers déposés)
prouvent qu'une chaîne marche. Le catalogue des gestes et leur couverture sont mesurés, et la
couverture progresse geste par geste. Corollaire pour les audits assistés par LLM : les
affirmations d'absence se revérifient toujours mécaniquement.

## 10.3 Veille, prospection et évaluation continue 🔄 (chaîne) 🔄 (évaluation)

La chaîne de veille est décrite en §3.4. Son maillon manquant est l'**évaluation continue** en
couche de premier rang : « modèles interchangeables » n'est vrai que si l'on sait **mesurer** un
remplacement. Exigences : chaque capacité déclarée référence son jeu de test interne (fixtures du
laboratoire) et ses métriques ; la veille ne propose un remplacement qu'avec un **delta mesuré**
sur ces jeux — jamais sur la seule réputation du modèle ; les tests nocturnes tirent ces jeux.
Sans cette couche, l'interchangeabilité est un slogan.
🔄 *Constaté le 2026-10-26* : la mesure contre une référence existe (brique `result_evaluation`,
déclarée par app — le transcriber d'abord, banc ASR sur corpus réels, 2026-09-29) ; ⏳ restent le
jeu de test par capacité déclarée et le delta mesuré exigé par la veille.
🔄 *Constaté le 2026-10-29* : un remplacement ACCEPTÉ se propage seul — la nouvelle version installée
succède à l'ancienne dans les cards, les réglages et le tirage (`succession.py`) ; la décision de
remplacer reste humaine et le delta mesuré reste ⏳.
📜 *Précisé le 2026-11-12 (question Q10, `WAMA_QUALITE §0`)* : un modèle sans note n'est ni
« mauvais » ni écarté d'office. Le tirage borne ce qu'il ignore (l'inconnu est supposé dans
l'étendue de la population mesurée sur la même échelle), dit sur quelle échelle il a choisi et ce
qu'il n'a pas pu comparer, et en cas de doute garde le modèle mesuré ; le trou de notation devient
un état daté, comblé dans l'ordre où une mesure changerait une décision. Avis du concile de WAMA :
« correct avec corrections », lu dans `WAMA_QUALITE §0`. Rien d'implémenté.
↳ *(relevé du 2026-12-26 : plus vrai, le tirage borne ce qu'il ignore et dit son échelle depuis le
12/11, l'échelle principale par tâche date du 20/12 (`1a46012ec`) et la mesure d'un modèle installé du
19/12 ; reste la publication des évaluations.)*
↳ *(relevé du 2026-12-26 : depuis le 19/12 (`538efe98b`) un modèle neuf passe les ensembles déjà mesurés
de sa tâche et un modèle dominé est proposé au retrait ; restent un jeu de test pour CHAQUE capacité et
le delta exigé par la veille.)*

## 10.4 Publier ce que WAMA apprend ⏳ `[INGÉNIERIE]` — visé, après la notation

Intention de Fabien (2026-11-12) : quand le système de notation sera complet, éprouvé et disponible
sur suffisamment de modèles, **publier les résultats et les rapports d'évaluation** — et, plus
largement, **un site web de WAMA** qui présente la plateforme et porte, compile, les
connaissances qu'elle a acquises et apprises : évaluations des modèles par tâche et par catégorie
d'entrée, protocoles, répétabilité et reproductibilité, décisions et leurs raisons.

Ce que la doctrine en dit déjà, et qui borne l'intention :
- **une publication est DÉRIVÉE, jamais rédigée en parallèle** — c'est la règle des docs
  développeur et utilisateur (« trois docs, trois publics », `ROADMAP §25`) prolongée à un
  quatrième public, extérieur : faits tirés des registres et des mesures (`ResultEvaluation`,
  rapports d'évaluation déjà GÉNÉRÉS, `WAMA_QUALITE §9bis`), pourquoi tiré de la doc de construction ;
- **une note publiée garde son échelle, sa population, son protocole et sa date** — une mesure
  WAMA n'est pas un banc universel, et elle se périme quand le modèle ou le corpus change ;
- **rien de ce qui transite ne se publie** : ni média, ni donnée d'utilisateur, ni corpus dont la
  licence ne le permet pas (§9.1) ; ce qui sort, ce sont des mesures et des méthodes ;
- **un site public est une surface séparée de l'instance** : il ne l'expose pas, il en reçoit un
  export (même règle que l'export d'application, §3.6).

C'est la suite naturelle de la garantie §1.5 (fiche de méthode citable) et de §10.3 (évaluation
continue) : ce que le laboratoire mesure pour choisir ses modèles devient une connaissance
partageable. Plan et ordre : `ROADMAP §30`.

**La présentation n'attend pas la notation** (intention de Fabien, 2026-12-26, à confronter au réel) :
une page d'accueil et de présentation — une card stylisée par application, avec son illustration, des
vidéos de démonstration et des tutoriels, et l'accès aux applications — filmée et montée par WAMA
lui-même. Contenu, limites et questions ouvertes : `ROADMAP §30.5`.

---

# Partie 11 — Infrastructure et modèle de réalisation

## 11.1 État actuel et trajectoire matérielle 🔄

Aujourd'hui : un hôte unique (station de développement, GPU 24 Go, exécution WSL2), qui sert
développement ET production — avec les limites mesurées : chargements/déchargements faute de
VRAM, pas de parallélisme multi-modèles, pas d'isolation d'utilisateurs externes.

La trajectoire visée n'est plus une suite d'« étapes » abstraites : c'est une **infrastructure de
production à paliers emboîtés** (socle mono-serveur → plateforme bi-serveur → plateforme
mutualisée multi-laboratoires), chaque palier étant un sous-ensemble strict du suivant, avec
serving multi-modèles résident, files GPU-aware interactif/batch, partitionnement matériel par
laboratoire et monitoring de la consommation. La spécification détaillée (paliers, allocation
GPU, gouvernance de la mutualisation en trois cercles) vit dans les documents d'infrastructure
tenus hors dépôt ; la migration du serving applicatif (Windows/Apache → Linux/Nginx) reste un
préalable consigné.

## 11.2 Modèle de réalisation et pérennité 📜

Cette vision est dimensionnée pour plusieurs équipes-années ; elle est portée par un
développement assisté par IA autour d'un développeur principal (bus factor ≈ 1). Conséquences
assumées : **(1)** la capitalisation par briques communes n'est pas une élégance d'architecture,
c'est LA stratégie de survie (moins de surface à maintenir) ; **(2)** chaque phase a un périmètre
dimensionné à l'équipe réelle et des critères d'arrêt ; **(3)** la documentation vivante
(conventions, manifestes, mémoire de projet, registres générés) est ce qui rend le système
reprenable par un tiers — elle fait partie du produit ; **(4)** toute dépendance opérationnelle
critique (serveur, sauvegardes, modèles) doit être actionnable par au moins une seconde personne
du laboratoire.

## 11.3 Positionnement 📜

Le positionnement se distingue de trois familles : les services IA cloud génériques (dépendance,
données hors périmètre, coûts récurrents), les outils de pipeline visuel type ComfyUI (puissants
mais cantonnés à la génération), les développements ad hoc de laboratoire (internes mais
jetables). La combinaison portée par WAMA — registre de capacités structuré + gestion partagée
des ressources GPU + applications métier exécutables dans le même environnement — n'existe, à
notre connaissance, dans aucun système disponible. S'y ajoutent trois garanties
institutionnelles : souveraineté (hébergement interne par défaut ; cloud souverain puis commercial seulement par choix
explicite du profil, plafonné — précisé le 2026-10-26), ouverture (open source,
auditabilité), gouvernance des accès (profils, quotas, journalisation).

`Modèles IA → capacités → applications → Studio → données → connaissances → découverte scientifique`

![Trajectoire WAMA en quatre phases cumulatives](../../traj.png)

## 11.4 Périphériques et contrôleurs externes 🔄 `[INGÉNIERIE]` — visé le 2026-11-19

> 📜 **Intention de Fabien (2026-11-19)** — un chantier parallèle à §6.4 et §6.5 : *« un gestionnaire
> de contrôleurs et périphériques externes, un peu dans l'esprit des sources externes, mais pour le
> hardware »*.

- **Ajouter progressivement des équipements connectables à WAMA depuis le PC de l'utilisateur** :
  clavier, souris, contrôleur MIDI d'instrument de musique, carte son, caméras, microphones,
  contrôleurs 3D, « contrôleurs corporels » (la détection des membres du corps, comme les mains qui
  manipulent une scène 3D).
- **Le pilote s'installe sur le PC de l'utilisateur** ; WAMA reçoit en flux les données du capteur ou
  du contrôleur distant — un système de communication est à concevoir.
- **Deux voies, complémentaires — orientation de Fabien** : une voie **simple et directe** pour la
  plupart des équipements, comme WAMA le fait déjà pour la webcam, le microphone, le clavier et la
  souris (par le navigateur) ; et **LSL** (Lab Streaming Layer) comme une possibilité de flux parmi
  d'autres, au même titre que RTMaps, pour les capteurs. *« Sinon, ça imposerait à tout utilisateur
  d'installer LSL sur sa machine. »*
- Domicile probable : un registre des périphériques à côté des sources externes
  (`common/external_sources.py`) — à vérifier contre les registres (`registries.overview()`) au
  moment de concevoir, comme toute famille neuve.
- **Capture, régie et direct** (OBS Studio, serveur de flux) : étude du 2026-12-27 en `ROADMAP §32.8` ;
  l'app est le **Recorder**, média et données (Fabien, 2026-12-28), et la voie directe du navigateur sait
  enregistrer plusieurs sources à la fois. ✅ Née au bac à sable le même jour : une prise = une card, un média en sortie ;
  flux de mesure et `.wdat` le 2026-12-29 (`75e337fe5`), LSL et RTMaps branchés (`1caf7b03f`) ; LSL écouté à l'adresse du PC,
  sans rien y installer, et chaque poste suivi à l'écran le 2026-12-30 ; ⏳ essai avec un vrai appareil, serveur de flux, OBS.
- **Un registre des contrôleurs ET des périphériques, ou un de chaque** : ✅ UN SEUL, avec tri, filtre et recherche comme les
  autres pages de registre (Fabien, 2026-12-28 ; il disait *« je ne suis pas encore sûr »* le 2026-12-07) ; ✅ 2026-12-30 (`common/devices.py`) : un appareil
  est une ligne, une voie (navigateur, LSL, RTMaps, petit programme, fichier) du code écrit une fois ; ⏳ MIDI, manettes, contrôleurs 3D. Un même appareil peut être les deux (un clavier MIDI s'enregistre et commande une vitesse).

---

# Partie 12 — Interconnexion conversationnelle et routage des modèles

## 12.1 Routage des modèles ✅ (socle) 🔄 (politique complète)

Une couche d'abstraction (LiteLLM, ✅ câblée, routage local-d'abord vers Ollama) unifie modèles
locaux et cloud. La politique de sélection croise besoin, confidentialité, coût et ressources :
données sensibles → local uniquement ; tâche complexe ponctuelle → cloud si le contexte
l'autorise ; traitement massif → local optimisé. La **porte de confidentialité avant-cloud**
(détection et masquage d'informations personnelles avant tout envoi externe) ~~est décidée et non
construite~~ — elle est le prérequis du routage cloud sûr. ✅ *Construite le 2026-10-28* (voir
ci-dessous).

🔄 *Constaté le 2026-10-26* : la politique côté utilisateur est en place — 100 % local par défaut,
puis « cloud si saturé » ou « cloud autorisé », plafond d'hébergement (souverain par défaut : Albert,
ILaaS ; commercial : OpenRouter, Anthropic), modèle facturé jamais tiré d'office
(`accounts/models.py`, refus commun `cloud_models.cloud_refusal`). ~~⚠ La porte de confidentialité
avant-cloud reste NON construite dans le code versionné : le routage cloud existe donc sans elle,
sous le seul consentement du profil.~~ Ce report était une décision de Fabien du 2026-10-26 (« on
fera plus tard »), levée le 2026-10-28 (paragraphe suivant).

🔄 *Repris le 2026-10-28* (Fabien : « un objectif ») : la même brique sert le domaine document de
l'Anonymizer et cette porte — union de détecteurs multilingues orchestrée par Presidio,
occultation par libellé entre crochets, forme d'origine conservée ; décisions et ordre au
`ROADMAP §16.4bis`. ✅ *Constaté le 2026-10-31* : **la porte existe** (`common/privacy/gate.py`,
commit `f8ff1641` du 2026-10-28) — par niveau d'hébergement, le geste choisi au profil
(`UserProfile.cloud_privacy` : pseudonymisation réversible par défaut chez un cloud commercial,
rien chez un souverain ou un privé) ; détection impossible ⇒ rien ne part ; branchée sur
`llm_utils.chat_with_source` (`llm_utils.py:892-896`, *ligne relevée le 2026-11-10*) et l'abonnement Claude Code
(`services/claude_code.py:320-322`). Hors de sa portée (consigné dans `gate.py`) : ~~les images
jointes, et~~ les résultats d'outils que le CLI Claude Code obtient par MCP. ✅ *2026-11-02* : le
domaine document de l'Anonymizer, sur la même brique (`ROADMAP §16.4bis`). ✅ *2026-12-29* : un fichier envoyé ENTIER (image,
son) ne part que vers un hébergement réglé sur « envoyer tel quel ». ⏳ Le domaine audio de l'Anonymizer (même section).

## 12.2 Priorité aux solutions ouvertes ✅

Appliqué de fait : modèles locaux d'abord, actifs front vendorés (pas de CDN), hébergement
interne. Les plateformes externes restent utilisables lorsque c'est pertinent — un choix
contrôlé, pas une dépendance.

## 12.3 L'assistant dans les environnements de travail 🔄 — gaté par le modèle de menace 📜

L'objectif : interagir avec WAMA depuis les canaux existants (messageries collaboratives,
institutionnelles — Tchap/Matrix, Discord…) plutôt que d'exiger une nouvelle habitude. ~~Aucun
connecteur n'existe.~~ *Corrigé le 2026-10-26* : un connecteur existe — Discord, en service depuis
le 2026-08-22 (ROADMAP §19), sur un cœur sans protocole prêt pour Tchap/Matrix (⏳) ; tenus :
identité forte par appariement (`gateway.ChannelLink`), droits = ceux du compte (`execute_tool`),
journal des outils exécutés par tour ; ⏳ quotas par canal. **Prérequis avant tout connecteur** : identité forte par canal (liaison
compte WAMA ↔ compte messagerie, pas de commande anonyme) ; allowlist d'actions par rôle — le
canal n'obtient jamais plus de droits que l'utilisateur authentifié ; confirmation explicite pour
toute action destructive, coûteuse en GPU ou touchant aux données d'autrui ; résistance à
l'injection — tout contenu tiers est traité comme donnée, jamais comme instruction ; journal
d'audit des actions déclenchées par conversation ; quotas par utilisateur et par canal.

## 12.4 Gouvernance des IA ⏳

À terme, chaque application déclare ses besoins, son niveau de confidentialité et ses préférences
de modèle ; l'utilisateur exprime un besoin, WAMA orchestre contexte, données, applications,
modèles et ressources. L'abstraction reste bornée par la garantie de provenance (§1.5) : le
confort d'ignorer le modèle ne s'étend jamais à la preuve.

---

# Partie 13 — Non-objectifs, séquencement et parcours d'adoption

## 13.1 Non-objectifs et séquencement 📜

Ce que WAMA **ne fait pas (ou pas encore)** protège la vision contre son risque n°1, documenté
par l'histoire du projet : la dispersion. Règles d'engagement :

1. **Pas de nouveau chantier tant que le socle n'est pas fini** : uniformisation schéma-driven
   des dix apps génériques d'abord (le goulot qui gate manifestes, génération d'apps et
   prospection de nouvelles capacités).
2. **Pas d'extension hiérarchique du RAG avant la démonstration d'usage du niveau livré** (§5.5).
3. **Pas de Story Director / storyboard / montage-mixage avant un Studio complet** et sans cas
   d'usage laboratoire nommé.
4. **Pas de SI laboratoire ni de médiathèque institutionnelle avant l'adoption interne** de la
   médiathèque par l'équipe — et jamais sans le chapitre conformité (§9.1).
5. **Pas de connecteurs conversationnels externes avant un assistant interne robuste** doté d'un
   modèle de menace (§12.3).
6. **Pas d'auto-instanciation d'apps sans revue humaine**, et seulement en dernier maillon de la
   route manifeste (§3.5).
7. **Le Data Comprehender attend le socle Data et l'extension du RAG** ; la boucle de découverte
   attend en plus ses garde-fous méthodologiques (§8.4).
8. **Pas d'export d'application hors de WAMA avant que l'application soit complète par
   génération et que le substrat soit étagé** — un cœur qui ne connaît aucune application ;
   pour une application à modèles IA, pas avant un gouverneur qui arbitre aussi sans carte NVIDIA
   ni Redis (§3.6, `ROADMAP §18.3`).

Toute exception à ces règles est une décision explicite, consignée — pas une dérive.
*Exception consignée* : la règle 5 a été levée par arbitrage du 2026-08-20 (ROADMAP §19) — le
connecteur Discord est en service depuis le 2026-08-22.

## 13.2 Parcours d'adoption : le point de vue du chercheur 📜

La vision est écrite du point de vue du système ; l'adoption se joue du point de vue d'un
chercheur non-technicien. Engagements de conception :

- **5 minutes, zéro formation** : déposer un fichier → obtenir un résultat utile (transcription,
  description, anonymisation). C'était le contrat du mode simplifié ; depuis son retrait
  (2026-10-27, `WAMA_VOLETS §7`) il est porté par le chat de l'accueil — un fichier joint ou
  glissé, l'assistant propose quoi en faire —, au cœur de l'UX.
- **Pente douce** : du dépôt simple → aux paramètres → aux batchs → au Studio. Chaque marche est
  optionnelle ; personne n'a besoin du canvas pour bénéficier de WAMA.
- **Rencontrer les usagers là où ils sont** plutôt que d'exiger une nouvelle habitude.
  *(2026-10-26 : Discord, la tablette, les thèmes, l'abonnement Claude Code qui voit les outils de
  WAMA par MCP ; et des scènes 3D — utilisateurs, licences, modèles — pilotables au doigt ou à la
  webcam, `common/scenes.py`, `WAMA_SCENES_3D.md`.)*
- Chaque capacité livrée doit répondre : *« qu'est-ce que ça change pour un collègue qui
  n'ouvrira jamais le Studio ? »*

---

# Conclusion

WAMA propose un environnement IA complet, local, ouvert et évolutif : un pont entre
l'intelligence artificielle, les données scientifiques, la création multimédia, les systèmes
d'information et les connaissances humaines. En s'appuyant sur les manifestes, les quatre mondes,
le Studio, la mémoire organisationnelle et l'assistant, WAMA transforme des masses de données
difficiles à exploiter en ressources actives — au service des chercheurs, des ingénieurs, des
créateurs et des institutions.

La plateforme existe et fonctionne ; la vision n'est pas un projet à créer mais une trajectoire à
poursuivre, bornée par ses non-objectifs, mesurée par ses grilles et ses gestes, et gouvernée par
une exigence simple :

> **Organiser les données, comprendre les informations, découvrir des connaissances et accélérer
> l'innovation — à l'échelle d'un laboratoire ou d'une université, sans que les données quittent
> la maison.**
