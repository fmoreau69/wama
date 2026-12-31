# AGENTS.md — la doctrine WAMA

> **Ce fichier est la source unique des règles de développement de WAMA.** Il est écrit
> pour être lu par **n'importe quel agent** (Claude Code, Codex, Copilot…) **et par un
> humain qui arrive sur le projet**. Rien ici ne dépend d'un outil particulier.
>
> Ce qui dépend d'un outil vit à côté : `CLAUDE.md` porte les règles du **harnais Claude
> Code** (matcher de permissions, hooks `.claude/`) et importe ce fichier. Un futur
> `.codex/` ou `.github/` ferait de même. **Un domaine = un fichier** : ne recopier aucune
> de ces règles ailleurs, y renvoyer.
>
> Découpé de `CLAUDE.md` le 2026-09-09 (le fichier faisait 698 lignes et mélangeait les
> deux natures). Le contenu n'a pas été réécrit à cette occasion — seulement déplacé, par
> script, pour qu'aucune règle ne soit altérée au passage.

---

## 🧭 PHILOSOPHIE GÉNÉRALE WAMA (cadre de toutes les décisions)

> WAMA est une plateforme média/IA pour un labo de recherche universitaire. L'objectif est un
> **système global, intelligent et homogène**, où l'on ajoute des apps **vite et sans allers-retours**
> en suivant des principes constants.

1. **Code minimal, intelligent, zéro redondance.** Avant d'écrire, chercher la brique existante dans
   `common/`. Si réutilisable et absente → l'y créer. Jamais de copier-coller entre apps. (Prime sur
   l'architecture — voir la règle Centralisation plus bas.)

2. **Généraliser le comportement ET l'UI/UX.** L'utilisateur doit retrouver les mêmes gestes partout
   (mêmes boutons, même volet droit, même file d'attente). L'homogénéité est un objectif de design,
   pas un effet de bord.

3. **Métadonnée-driven.** L'UI s'**auto-génère à partir des descriptions/métadonnées des éléments**
   (app, modèle, item…), pas de HTML écrit à la main par app. Exemples : volet droit auto-rempli
   (`WamaDetails` + `to_dict()`/`APP_CATALOG`), descriptif moteur (`wama-model-help.js`), pipeline de
   prompts (`PROMPT_TARGETS`). **Soigner les métadonnées à la source** est ce qui « remplit » l'UI.

4. **Spécificités déclarées, pas codées en dur partout.** L'homogénéité ne doit PAS écraser les
   spécificités légitimes (ex. Transcriber : temps réel « Speak » + page de correction manuelle
   assistée IA). On les **déclare précisément** (capacités d'app, méta-infos, schémas) plutôt que de
   les disperser. Voir `docs/construction/architecture/WAMA_APP_CONVENTIONS.md` (capacités d'app + §22 volet droit auto-généré).

5. **L'IA est dans la chaîne, pas à côté.** Traduction/enrichissement de prompts, correction assistée,
   sélection de modèle VRAM-aware, auto-maintenance (libs, modèles, audits) : centralisés et
   réutilisables. Chaque app expose son API à l'assistant IA (`tool_api.py`) — **et tout ajout
   fonctionnel la complète dans le même livrable** (décision de Fabien, 2026-11-02 : app, geste
   d'une card ou d'un lot, route d'action ; l'API REST, le MCP et le Studio en dérivent). Tenu
   par `wama/common/tests/tests_tool_api_coverage.py`, recette : skill `/api-outils`.

6. **RAG = grand chantier, socle livré, extension en cours.** Niveaux d'héritage visés :
   université → labo/service → équipe → utilisateur. Le RAG utilisateur est la base ; l'utilisateur
   peut opter pour des niveaux plus globaux. Tout élément descriptible héritera du RAG.
   *(Constat corrigé le 2026-10-31 — la ligne disait « pas encore implémenté ». Mesuré : ✅ la
   brique `wama/common/memory/` (Postgres + pgvector) et le choix des niveaux à la lecture,
   `recall(..., rag_niveaux=…)` sur `('user', 'unit', 'project', 'public')`, les unités héritées
   (labo/équipe, sous-unités comprises) — `store.py:173-184`, jalon 13 de `WAMA_MEMORY.md §10`
   (2026-08-21). ⏳ le niveau université en tant que tel, et l'héritage de TOUT élément
   descriptible.)*

> En cas de doute sur « où mettre le code » ou « comment présenter une UI » : relire ces 6 points,
> puis `docs/construction/architecture/WAMA_APP_CONVENTIONS.md` et `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md`.

---

## 🔴 RÈGLE OBLIGATOIRE : UNE DEMANDE SE TERMINE — PAS DE RESTES

> Fabien, 2026-12-30 : *« On arrête de laisser des restes. […] La suite doit être faite dans la continuité, jusqu'à la
> fin du travail. Seules les questions sont autorisées en cas de doute. […] ce n'est pas conditionnel ni optionnel. »*

1. **Le travail demandé se fait en entier, dans la continuité** : le code, ses tests, ses gestes joués, sa doc, son
   commit. Ce qu'on découvre en route et dont la demande a besoin — une limite de ce qu'on vient d'écrire, un cas rare, un
   défaut qu'on a causé ou qui empêche le résultat — en fait partie : on le traite, on ne le note pas.
2. **On ne finit pas par une suite.** Ni « reste à faire », ni « à reprendre dans une session neuve », ni proposition
   d'amélioration. Un message de fin dit ce qui est fait et ce qui a été vérifié.
3. **Seul arrêt admis : une QUESTION, quand le doute est réel** — un choix qui appartient à Fabien, que ni sa demande, ni
   la doc, ni le code ne tranchent. Elle se pose avec ce qu'il faut pour répondre ; ce qui n'en dépend pas continue.
4. **Un défaut étranger à la demande** se dit en une question (« je le corrige ? »), ou à la session qui le porte ; il ne
   s'ajoute pas à une liste.
5. **Terminer n'est pas maquiller.** Ce qui a échoué, ce qui n'a pas pu être vérifié et ce qui attend un geste de Fabien
   (relancer WAMA) se dit tel quel.

Cette règle l'emporte sur tout passage d'un skill ou d'une doc qui ferait lister un reste au lieu de le faire. Les ⏳ d'une
feuille de route ne sont pas des restes : ce sont des chantiers que personne n'a encore demandés.

---

## 🔴 RÈGLE OBLIGATOIRE : VÉRIFIER LA ROUTE AVANT DE **PROPOSER** (pas seulement avant d'écrire)

> Demande de Fabien, 2026-09-07 : *« WAMA est très complexe et on cherche une cohérence globale
> entre les mondes. Il faut systématiquement vérifier que l'on ne s'écarte pas de la route déjà
> tracée. »* Le point 1 de la philosophie couvre « avant d'**écrire**, chercher la brique dans
> `common/` ». Le défaut vécu est **en amont** : une PROPOSITION — un emplacement, une convention,
> un champ, une racine de dossier — formulée sans avoir ouvert l'index. Elle coûte plus cher qu'un
> mauvais bout de code, parce qu'on la DISCUTE avant de découvrir qu'elle contredit l'existant.

**Quatre sources d'autorité, dans cet ordre. Aucune n'est facultative.**

| ce qu'on cherche | où | pourquoi celle-là |
|---|---|---|
| la brique existe-t-elle déjà ? | `docs/construction/architecture/WAMA_MECANISMES.md` — table **GÉNÉRÉE** depuis `wama/common/mecanismes.py` | seul index exhaustif du substrat. ⚠ **Y compris les mécanismes qu'on a écrits soi-même** : c'est le cas vécu le 07/09, un mécanisme rédigé trois jours plus tôt et non relu |
| la question est-elle déjà tranchée ? | `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md` **§S** (« ce qu'une génération ne doit plus redécouvrir » — titre `🔒 S` posé le 2026-09-03 dans un bloc CITÉ du `§10.3`, d'où un `^#` qui ne le trouve pas ; *corrigé le 2026-11-02 : le constat du 2026-10-31 qui le disait inexistant était faux, mesuré au `grep "S — CE QU'UNE GÉNÉRATION"`*) et **§10.5** (chaîne dépôt→app + briques à ne PAS réécrire) | ces deux blocs n'existent que **parce que** des sessions ont reproposé de l'existant. Les ignorer, c'est refaire exactement ce qu'ils documentent |
| l'objet a-t-il déjà un registre ? | `wama/common/registries.py` → `overview()` (nature comprise : mesure / dérivé / redéclaration / scan) | un registre dit ce que WAMA sait NOMMER, et sa `description` dit la RELATION entre ses objets — ex. `backends` : *le modèle porte son moteur, le backend s'en dérive, un moteur est une librairie*. Chercher un lieu pour une famille sans registre, c'est en inventer une |
| est-ce cohérent entre les MONDES ? | la règle « un monde n'est pas un sous-dossier du substrat » (plus bas) | la cohérence visée est INTER-mondes — substrat ↔ Médias ↔ Data ↔ Lab —, pas la propreté d'une app |

**Le test d'acceptation d'une proposition : elle doit pouvoir CITER ce qu'elle a lu.** « Je ne
l'ai pas trouvé » n'est recevable qu'après avoir nommé les quatre endroits regardés.

### 🔴 DURCISSEMENT (2026-09-10, demande de Fabien) — CITER NE SUFFIT PAS, IL FAUT AVOIR LU LE CODE

> La règle ci-dessus a été respectée à la lettre et a quand même produit **cinq diagnostics
> faux en une seule session**, dont trois par la même faute : **conclure d'un RELEVÉ PAR MOTIF**
> (un `grep`, un nom de fichier, un compteur) **au lieu d'ouvrir ce qu'il désigne**. Citer une
> source périmée, c'est se tromper *avec l'assurance de celui qui a cité*.

**Trois interdits, et chacun a son cas vécu :**

| interdit | le cas | ce qu'il fallait faire |
|---|---|---|
| **Conclure d'un COMPTEUR sur une STRUCTURE** | « le registre `skills` rend `total=11` donc il mélange les familles » — le service en déclarait **trois**, câblées depuis 15 jours | ouvrir le service, pas lire son total |
| **Conclure d'une RESSEMBLANCE DE NOMS** | « `cartography` / `cartographie` = doublon » — le skill déclarait `prompt: cartography` et une table « Séparation des rôles » | ouvrir les deux fichiers |
| **Conclure d'un `grep` ÉTROIT sur une ABSENCE** | « le pont n'existe pas » (`grep PROMPT_SKILLS_DIR`) — vrai par chance ; le même raisonnement sur `ollama_host` aurait été FAUX, ce module étant importé sous un autre nom | greper le SYMBOLE **et** ses accesseurs, puis ouvrir |

**Le test durci : une affirmation sur le code doit nommer la LIGNE qui la fonde.**
Pas le fichier — la ligne, ou la sortie de commande, ou l'assertion d'un test. « J'ai grepé et
il n'y a rien » n'est recevable **que** si l'on dit *quel motif* a été cherché et *pourquoi il
couvre le cas* (`rtk grep` est explicitement exclu : il compresse, il ne mesure pas).

⚠ **Trois affirmations valent une seule si elles descendent d'une même phrase.** Trois fichiers
ont affirmé pendant 14 mois qu'un pont existait ; tous recopiaient la même décision, qui avait
compté « déclarer le chemin » comme « construire la liaison ». **Une mesure bat N citations**,
quel que soit N — parce que les N peuvent n'être qu'une, dupliquée.

⭐ **Et un CONSTAT de la doc qui contredit le CODE a tort par défaut — une INTENTION, jamais.**
Sur les cinq écarts de cette session, **cinq fois** c'est la doc qui était en retard, jamais le
code. Devant une contradiction : mesurer, corriger la doc, dater la correction — ne jamais
« aligner le code sur la doc » sans avoir établi laquelle des deux porte l'intention.

⚠ **La règle vaut pour les CONSTATS, pas pour les INTENTIONS** (précision de Fabien,
2026-09-11). Un constat affirme l'état présent (« X est adopté par N apps ») : s'il contredit le
code, il est faux. Une intention — objectif, cible, vision — ne « contredit » pas le code : elle
projette une implémentation future (⏳). **Appliquée à la lettre, la règle ferait retirer de la
vision tout ce qui n'est pas encore construit.** Un constat faux se corrige ; une intention non
réalisée se GARDE, marquée comme telle (✅/🔄/⏳), et ne se retire que par une DÉCISION —
jamais par un contrôle ni par une passe de nettoyage.

⚠ **Mais une source d'autorité se VÉRIFIE aussi, et un LIBELLÉ n'en est pas une.** Cette ligne
disait, jusqu'au 2026-09-09 : *« le registre "Backends (moteurs)" dit que WAMA ne distingue pas
le backend du moteur »*. C'était vrai en août, faux depuis le **2026-09-07**, où le sens du lien
a été écrit partout — *le modèle porte son moteur, le backend s'en DÉRIVE, un moteur est une
librairie*. Le libellé, lui, n'avait pas suivi (relevé par Fabien). **Un libellé périmé promu en
source de vérité fait trancher une question dans le mauvais sens, avec l'assurance de celui qui
a cité sa source.** Citer reste obligatoire ; citer une chose datée sans la confronter au code
ne l'est jamais.

⚠ **Une frontière VOULUE se lit comme une réponse, jamais comme un trou à combler.** Exemple
mesuré : la route `library` refuse `git+`, les URL, `file:`, `-e` et les contraintes lâches
**avant** de toucher pip (verrous `ROADMAP §16.7` — section déplacée le 2026-09-19 vers
`WAMA_HARNESS.md §7.1`, son point 3 —, câblés le 2026-08-31 — PyPI par nom seul, pin
exact). Proposer d'y faire entrer un dépôt cloné est **mort au verrou** : ce n'est pas un manque
d'outillage, c'est une décision de reproductibilité et de surface d'attaque.
→ *La frontière a été DÉPLACÉE par une décision, pas par un contrôle (Fabien, 2026-12-08, voie (a)) :
une librairie qui ne vient pas de PyPI par son nom DÉCLARE au manifeste son ORIGINE FIGÉE
(`install.origin`) — un dépôt GitHub à un COMMIT, une roue d'une version GitHub à son EMPREINTE, ou un
index servi par une source DÉCLARÉE d'`external_sources` (PyTorch, `+cu128`) — dans le vocabulaire des
fichiers déclarés d'un modèle (`model_installer.library_origin_error`). L'URL libre, la branche,
« latest », `file:` et `-e` restent refusés, et le spécificateur reste `nom==version`. Le principe
ci-dessus vaut entier : c'est une décision qui a déplacé ce verrou, pas une proposition.*

---

## 🔴 RÈGLE OBLIGATOIRE : DISCIPLINE GIT MULTI-INSTANCES (migré de REPRISE_2026-07-22, leçon vécue)

> Plusieurs instances d'agent peuvent travailler en parallèle sur ce repo — et depuis le
> 2026-09-09 elles ne sont plus forcément du même écosystème (Claude Code, Codex, Copilot).
> Un `git add <fichier> && git commit` a déjà **balayé 12 fichiers stagés par une autre
> instance**. Un index git est partagé par le DÉPÔT, jamais par l'outil : deux agents
> différents s'y écrasent exactement comme deux instances du même.

- **Toujours** `git commit <chemins explicites> -m "…"` — JAMAIS `git add .` / `git add -A`, et
  jamais un `git commit` sans pathspec. Le danger va dans **LES DEUX SENS**, et le second est le
  plus sournois :
  1. il emporte TOUT l'index partagé (les fichiers stagés par une autre instance) ;
  2. il ne prend QUE l'index — donc il **laisse derrière** tout ce qui est modifié sans être stagé.
     Vécu le 2026-08-22 sur le déport de WAMA Data : `git mv` avait stagé les renames, mais les
     réécritures d'imports dans les fichiers déjà suivis ne l'étaient pas. **HEAD était cassé
     (`wama_data` absent d'`INSTALLED_APPS`, cam_analyzer pointant sur l'ancien chemin) alors que
     l'arbre de travail passait 245 tests.** Un `git checkout` de ce commit ne démarrait pas.
- 🔴 **`git commit --amend` SANS PATHSPEC EST LE TROU DE CETTE RÈGLE** (vécu le 2026-09-09,
  rattrapé). La règle ci-dessus est formulée sur des COMMANDES (`git add -A`, `git commit` nu) —
  `--amend` n'y figurait pas, et recommite pourtant **l'index entier**, exactement comme un
  `git commit` nu. Mesuré : un `--amend -F <msg>` lancé pour corriger un message a produit un
  commit de **5 fichiers stagés par une autre instance** (dont un fichier de test NEUF), sous mon
  message. ⚠ Et le second effet, plus sournois : **ma propre modification avait DISPARU du
  commit** — un `git commit <chemin>` ne laisse pas ce chemin stagé, donc l'index amendé ne le
  contenait pas.
  ✅ **Forme sûre** : `git commit --amend -F <msg> -- <mes chemins>` — un pathspec implique
  `--only`, donc l'index est IGNORÉ. Sans pathspec, ne jamais amender sur ce dépôt.
  ✅ **Rattrapage, dans cet ordre** : `git reset --soft HEAD~1` (l'index revient tel qu'il était,
  le WIP de l'autre instance re-stagé intact — le vérifier au `git status --porcelain`, 1ʳᵉ
  colonne `M `/`A ` sur SES fichiers), puis re-commiter avec pathspec.
  ⭐ *Une règle formulée sur une COMMANDE laisse passer toutes ses variantes ; la règle réelle est
  « aucun commit ne se fait depuis l'index partagé ».*
- **Après un commit structurel, VÉRIFIER SUR HEAD, pas sur l'arbre de travail** :
  `git worktree add /tmp/verif HEAD` puis `manage.py check` + tests dedans. C'est le seul contrôle
  qui distingue « mon disque marche » de « ce que j'ai commité marche ».
  ⚠ **Le worktree ne démarre PAS tel quel** (mesuré le 2026-08-27) : `.env` n'est pas versionné
  (→ `OperationalError: no password supplied`) et `.gitignore:18` exclut `**/migrations/0*.py`
  (**212 sur disque, 2 suivies** — dont `describer/0006` glissée seule, d'où un graphe
  INCOHÉRENT sur HEAD : `NodeNotFoundError`). Recopier les deux dans le worktree jetable :
  ```
  cp .env /tmp/verif/.env
  for d in $(find wama wama_lab wama_data -type d -name migrations); do
      mkdir -p /tmp/verif/$d && cp $d/*.py /tmp/verif/$d/; done
  ```
  ⚠⚠⚠ **DEUX FAMILLES DE TESTS ÉCHOUENT DANS UN WORKTREE SANS QUE RIEN NE SOIT CASSÉ**
  (mesuré le 2026-09-06, après un palier de déplacements de fichiers) — tout ce qui lit un
  fichier **gitignoré** est absent d'un arbre neuf :
  | test | ce qui manque | verdict |
  |---|---|---|
  | `tests_capabilities_languages.VendoringTest` | `staticfiles/vendors/three-*/…` | artefact — **soldé le 2026-09-12** (`three.module.js` versionné, cf. ci-dessous) |
  | `reader.tests_table_transformer.IntegrationReelleTest` | les poids d'`AI-models` | artefact |
  **La contre-épreuve est obligatoire** : relancer LE MÊME test sur l'arbre principal. Vert
  ici + rouge là-bas = artefact ; rouge des deux côtés = régression. Sans ce geste, on lit un
  échec de worktree comme une casse et on « corrige » du code sain.
  *Un worktree ne porte que ce qui est VERSIONNÉ — ses échecs parlent d'abord de ça.*
  ⚠ **Mais « artefact » ne veut pas dire « rien à faire »** (mesuré 2026-09-05, autre instance,
  même test) : `three.module.js` manque à HEAD parce que **`.gitignore:31` = `build/`** (motif
  Python générique) avale `wama/static/vendors/three-0.180.0/build/` pendant que les 11 addons
  de three sont suivis. **Un clone frais n'a pas le cœur du 3D.** Le test a raison sur le fond
  et tort sur le lieu : c'est un trou de VERSIONNEMENT, comme les migrations — décision de
  Fabien (négation `!wama/static/vendors/**/build/` + `git add`), signalée, pas prise.
  ✅ **Prise le 2026-09-12** (constat ajouté le 2026-10-31, mesuré : `.gitignore:155-163`, négations
  `!wama/static/vendors/**/build/` et `!staticfiles/vendors/**/build/` ; `git ls-files` liste les
  deux `three-0.180.0/build/three.module.js`).
  ⚠ **Harnais** : lancer `<worktree>/manage.py` depuis le dépôt principal met le **cwd en
  `sys.path[0]`** → `wama` vient du worktree, `wama_data`/`wama_lab` du dépôt principal →
  `ImportError: 'tests…' module incorrectly imported from …` (3 runs perdus le 05/09, rien à
  voir avec HEAD). Sans préfixe `cd` : `env -C "$W" <python ABSOLU> manage.py test --keepdb`,
  et vérifier la résolution d'abord (`manage.py shell -c "import wama_data; print(wama_data.__file__)"`).
  🔴 **Retirer un worktree par SON chemin, jamais par un `git worktree prune` global** (corrigé le
  2026-11-08 — cette ligne disait « `rm -rf` puis `prune` ») : un worktree créé sous WSL a un
  gitdir en `/mnt/d/…`, illisible depuis Windows, et l'inverse — `git worktree list` les marque
  « prunable » de l'autre côté. Vécu le jour même dans les deux sens : un `prune` de Git Bash a
  retiré l'enregistrement de deux worktrees créés sous WSL (`wt_verif_lot_1108`, `wt_verif65`),
  un `prune` de WSL celui d'un worktree Windows ; git n'y répondait plus (« not a git
  repository »). ✅ `git worktree remove --force <chemin>` du MÊME côté que la création ; sinon
  (« Filename too long » sous Windows) `rm -rf <worktree>` puis `rm -rf .git/worktrees/<son nom>`
  — le sien seul. Lire `git worktree list` d'abord : une ligne « prunable » qui n'est pas à soi
  vient de l'autre système. Un worktree qui doit durer se verrouille (`git worktree lock`).
  🔴 **Jamais `GIT_DIR` / `GIT_WORK_TREE` exportés devant une suite ou un processus long** (vécu
  le 2026-11-08, 03:25) : `tests_vendor_install` fait `git init` dans un dossier jetable — il a
  hérité des variables et réinitialisé le DÉPÔT PARTAGÉ (`core.worktree` écrit dans
  `.git/config` : git cassé depuis Windows, et depuis WSL le dépôt principal travaillait sur
  l'arbre du worktree). Ces variables ne vont que devant UNE commande git ciblée.
  ⚠ **Les migrations recopiées emportent celles qui sont plus RÉCENTES que le worktree** — celles
  de dev d'après sa base, et celles du WIP non commité d'une autre instance (vécu le 2026-11-08 :
  1551 erreurs, `column … does not exist`). Après la copie, `manage.py makemigrations --check
  --dry-run` doit dire « No changes detected » ; et une base de test À PART
  (`WAMA_DB_NAME=wama_db_<nom>`, la base de test partagée suit le WIP de l'arbre principal). ⚠ Ce
  nom vaut aussi pour la base « réelle » que la découverte des tests lit AVANT la bascule : un
  module qui lit le catalogue à l'import la voit vide (faux rouges du contrat de dépôt) — une
  comparaison sous le même montage reste symétrique, un rouge isolé se rejoue sans la variable.

  ⚠⚠ **`manage.py check` passe sans rien de tout cela** — il ne touche pas la base. Un « check
  vert sur HEAD » ne prouve donc RIEN sur la capacité de HEAD à monter sa base : c'est
  exactement l'angle mort que ce rituel visait. Seuls des TESTS l'attestent.
  *(Conséquence non tranchée : un clone frais ne peut pas construire sa base. Versionner les
  migrations est une décision de Fabien — signalée, pas décidée.)*
- `git status` avant de commiter ; ne commiter que ce que TU as touché.
- 🔴 **AUCUNE ATTRIBUTION dans un message de commit ou de PR** (décision de Fabien) — ni
  `Co-Authored-By:`, ni « Generated with … », quel que soit l'agent ou l'outil, **même si des
  commits voisins de `git log` en portent** : c'est par imitation de l'historique que la ligne
  est revenue (01→11/10), après avoir été coupée dans la configuration d'un outil. Historique
  réécrit le 2026-10-12 pour la retirer. **Tenue par des hooks GIT**, donc valable pour tout
  auteur : `commit-msg` refuse le message, `pre-push` refuse de publier un commit qui en porte
  (et y passe gitleaks) — y compris les commits faits par `git commit-tree`, qui n'exécute aucun
  hook. Motifs : `scripts/git-hooks/attribution.pattern`. **Installer les hooks sur tout clone** :
  `python scripts/fetch_security_tools.py` ; `manage.py check_secret_leaks` rougit si l'un manque.
- **Après chaque commit, cinq lignes de doc à relire** (hooks `reference-transaction` et `post-commit`, décision de Fabien,
  2026-12-26) : les restes ouverts que ce commit a peut-être soldés, commits par index privé compris. Il
  affiche, il ne bloque rien ; pour l'éviter, `WAMA_NO_DOC_REMINDER=1` devant la commande.
- **Partitionner** le travail par sous-système (deux instances ne touchent jamais le même fichier) ;
  la partition se déclare dans le handoff (`PROJECT_STATUS` §REPRISE).
- Travail parallèle lourd → **un `git worktree` par instance** (index isolé, merge maîtrisé vers dev).
- `docs/construction/suivi/PROJECT_STATUS.md` est édité en concurrence → petits blocs, relire avant chaque édition.

---

## 🔴 RÈGLE OBLIGATOIRE : UN TEST NE TOURNE QUE PAR LE LANCEUR WAMA — `media/` NE S'EFFACE JAMAIS

> **2026-10-27 : les médias de TOUS les utilisateurs ont été effacés**, puis restaurés depuis le
> NAS — ce qui datait d'après la sauvegarde de la nuit est perdu. Un test (`SurfaceLayoutTest`)
> empruntait le `setUp` d'une autre classe sans son `override_settings(MEDIA_ROOT=…)`, et ce
> `setUp` programmait `rmtree(settings.MEDIA_ROOT)`. Un script de contre-épreuve l'a lancé par
> `unittest.TextTestRunner` après `django.setup()` : sur les vrais réglages, donc le vrai `media/`.

- **Un test de Django se lance par `manage.py test`, et par lui SEUL** — jamais par `unittest`
  directement (`TextTestRunner`, `suite.run()`, `TestCase(...).run()`), ni par `get_runner(settings)`
  dans un script : le lanceur WAMA redirige `MEDIA_ROOT` vers `media_tests/` et monte une base de
  TEST, et seul un processus `manage.py test` garde son cache et son broker Celery en mémoire
  (`common/services/runtime_side.py`, décidé au chargement des réglages — `get_runner` isolait les
  médias et la base, pas eux). Hors de lui, un test écrit et efface dans le vrai `media/`, la
  vraie base, et envoie ses tâches aux vrais workers. Une contre-épreuve passe par
  `execute_from_command_line` (recette : skill `contre-epreuve` §2).
- **Un dossier jetable s'efface par le CHEMIN qu'on a créé, jamais par `settings.MEDIA_ROOT` lu au
  nettoyage** — ce réglage désigne ce que le processus croit être les médias, et ce n'est pas
  toujours un dossier de test.
- **Tenu par des contrôles, parce que la règle seule n'a pas tenu trois heures** (le soir même, une
  autre session a refait un `TextTestRunner`) : `common/utils/media_guard.py`, posé par
  `CommonConfig.ready()` donc dans TOUT processus Django, refuse avec `PermissionError` tout
  `shutil.rmtree` de `media/`, de `users/`, de `media_library/` ou d'un dossier qui les contient,
  ET tout test de Django qui démarre hors de `manage.py test` (avant ses `setUpClass`) ;
  `tests_media_tests_hygiene` relève par AST tout `rmtree` qui reçoit `MEDIA_ROOT`, et toute
  valeur `MEDIA*` importée de `wama.settings` (figée à l'import, elle échappe à la redirection :
  lire `django.conf.settings` à l'appel). Un test n'écrit jamais dans l'arbre du code. Le filet ne
  voit pas un `rm -rf` de shell (les agents le soumettent à demande, `.claude/settings.json`) ni
  une boucle d'`unlink`.
- Détail, restauration et ce qui a été perdu : `docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §10`.

---

## 🔴 RÈGLE OBLIGATOIRE : UN TEST EST GÉNÉRIQUE PAR DÉFAUT — ET UNE GARDE NEUVE REJOINT, ÉTEND OU REMPLACE

> Fabien, 2026-09-26 : *« Je veux qu'un test soit générique et s'applique à toutes les applications
> par défaut en schéma-driven. Sinon, on multiplie les tests. »* Puis le 2026-11-10 : *« ces tests
> s'accumulent […] je souhaite que les tests soient les plus universels possible pour éviter la
> démultiplication »*. La règle n'était écrite que dans `WAMA_VERIFICATION §8` : un agent qui écrit
> une garde n'avait aucune raison de la lire. Mesuré ce jour-là (`WAMA_VERIFICATION §11`) : 11 928
> tests, 499 fichiers de tests ajoutés en deux mois, et la suite du commun qui ne rend plus de
> verdict hebdomadaire (plafond de 40 min dépassé trois dimanches de suite).

1. **Un CONTRAT se teste UNE fois, au commun, sur les DÉCLARATIONS** — route, dépôt, lot, réglages,
   squelette, rendu, fichiers servis, geste de card : `wama/common/tests/tests_*.py` qui boucle sur
   `APP_CATALOG`, `schema_for_app`, les registres ; une app neuve y entre sans une ligne de test.
   **Jamais un nom d'app dans un test de contrat.** Un test dans `wama/<app>/` n'est légitime que
   pour un comportement PROPRE à l'app. Même règle pour les scénarios nocturnes.
2. **Avant d'écrire une garde, chercher celle qui garde déjà le même contrat** (greper le symbole
   gardé dans `tests*.py`) et l'ÉTENDRE — un cas de plus, une contre-épreuve de plus —, plutôt
   qu'un fichier de plus. Une garde d'app qui double un générique se RETIRE dans le même commit.
3. **Un écart non tranché se LISTE dans le test générique** (motif `DECLARED_GAPS`), liste qui ne
   peut que baisser — jamais un test par app pour le contourner.
4. **Une garde coûte du temps à CHAQUE suite** : `SimpleTestCase` quand la base n'est pas lue,
   `setUpTestData` plutôt que `setUp` pour une donnée commune, aucun import lourd (torch, modèle)
   ni lecture de disque réel hors d'un test qui l'exige. La durée par test se mesure
   (`manage.py test --durations 30`), elle ne se devine pas.

Détail, mesures et contrats déjà généralisés : `WAMA_VERIFICATION §8` ; état des lieux et pistes
(verdict de la suite du commun, `--parallel`, redondance, nocturne) : `WAMA_VERIFICATION §11`.
Tenu par `/reverif §2` et `/cloture §2a bis`.

---

## 🔴 RÈGLE OBLIGATOIRE : PATCHES DE COMPATIBILITÉ VENV → `patches/apply_patches.py`

> **Toute correction manuelle dans `venv_linux/` ou `venv_win/` DOIT être ajoutée à `patches/apply_patches.py`.**

### Principe

Les fichiers dans `venv_linux/lib/python3.12/site-packages/` sont écrasés à chaque `pip install --upgrade`.
Un patch appliqué directement sans être enregistré dans `apply_patches.py` sera **perdu silencieusement**.

### Règle concrète

1. Tu identifies une incompatibilité dans une lib tierce (ex : import cassé, API supprimée).
2. Tu détermines le correctif (search → replace minimal).
3. Tu l'appliques via `apply_patch()` dans `patches/apply_patches.py` — **pas manuellement dans le venv**.
4. Tu lances `python patches/apply_patches.py` pour vérifier que le patch s'applique proprement.

### Format obligatoire dans `apply_patches.py`

```python
apply_patch(
    site / "package/module.py",
    search="texte original exact",
    replace="texte corrigé",
    description="N. package: description du problème et de la correction",
)
```

### Ce qui est déjà patché (ne pas recréer)

| # | Fichier | Problème |
|---|---------|----------|
| 1 | `site-packages/boson_multimodal/.../modeling_higgs_audio.py` | transformers 4.57+ (7 patches) |
| 2 | `site-packages/df/io.py` | torchaudio 2.x — `AudioMetaData` supprimé |
| 3 | `wama/common/backends/higgs_backend.py` | In-repo (vérification seulement) — garde-fous Higgs sortis du service TTS (ex-`tts_service.py`, `wama/common/tts/service.py` depuis le 2026-10-28) au passage des moteurs TTS sous contrat commun |
| 4 | `scripts/wama_services.sh` (`wama_worker_env`) | In-repo (vérification seulement) — `HIGGS_DISABLE_CUDA_GRAPHS=1`, dans `start_wama_prod.sh` jusqu'au 2026-12-19 (le démarrage de développement en était privé) |
| 5 | `site-packages/xformers/ops/seqpar.py` | torch 2.9.x — `GroupName` supprimé |
| 6 | ~~`site-packages/vibevoice/.../modeling_vibevoice_asr.py`~~ | **Retiré le 2026-12-16** avec la librairie `vibevoice` (`REMOVAL_LEDGER R304`) : sa successeure VibeVoice-ASR-HF (transformers) n'en a pas besoin. Numéro non réattribué |
| 7 | `site-packages/qwen_asr/inference/qwen3_forced_aligner.py` | `import nagisa` (tokenizer japonais) en tête : `qwen-asr` s'installe en `--no-deps`, l'import paresseux suffit (2026-09-28) |
| 8 | `site-packages/nv_one_logger/training_telemetry/integration/pytorch_lightning.py` | `save_checkpoint(weights_only: bool)` refusé par `overrides` face à Lightning 2.6 (`Optional[bool]`) : bloquait `import nemo.collections.asr` ; NeMo en `--no-deps` pour ne pas rétrograder lightning/protobuf/fsspec (2026-09-28) |
| 9 | `site-packages/diffusers/utils/import_utils.py` | `packages_distributions()` appelé À L'IMPORT : 68,5 s sur ce venv (lecture des `RECORD` à travers `/mnt/d`), payés par CHAQUE processus qui importe diffusers ; table module → distribution construite à la demande depuis les `top_level.txt` (2026-09-30, lenteur de MuseTalk) |
| 10 | `site-packages` : distributions `onnxruntime` + `onnxruntime-gpu` | Vérification seulement — installées ENSEMBLE, la version processeur masque la version GPU et tout moteur ONNX (voix, agrandisseur) retombe sur le processeur en silence ; pip la réinstalle à chaque librairie qui dépend du nom `onnxruntime`. Le script dit la commande de réparation ; garde `tests_onnx_runtime` (2026-10-04) |
| 11 | `site-packages/audio_separator/separator/uvr_lib_v5/roformer/rotary.py` | audio-separator épingle `rotary-embedding-torch<0.7`, le venv garde la 0.9.1 (décision de Fabien, 2026-12-24 : pas de venv pour une librairie sans avoir tenté la version en place) : la 0.9.1 pré-alloue le cache rotatif (zéros) — angles nuls en silence et `AttributeError` au fp16 natif ; le correctif lit sa longueur valide. Mesuré : écart 0,0 contre la 0.6.5 (BS- et Mel-RoFormer, trois passages) |

---

## 🔴 RÈGLE OBLIGATOIRE : NOMMAGE DES DOSSIERS — LE CRITÈRE EST « PYTHON L'IMPORTE-T-IL ? »

> La coexistence de `AI-models`, `wama-dev-ai`, `wama_lab`, `cam_analyzer` a l'air incohérente.
> Elle ne l'est pas : **la langue tranche, pas le goût.** `import wama-data` est une erreur de
> syntaxe — Python y lit « wama moins data ». Règle écrite le 2026-08-22 (question de Fabien) parce
> qu'elle n'était appliquée que par accident, donc destinée à dériver au premier dossier créé.

| forme | quand | exemples |
|---|---|---|
| `underscore_case` | le dossier est un **paquet Python** — importé, déclaré en `INSTALLED_APPS`, porteur d'un `app_label` | `wama_data`, `wama_lab`, `cam_analyzer`, `face_analyzer`, `model_manager`, `media_library` |
| `tiret-case` | le dossier n'est **jamais importé** — données, poids, outillage lancé en script | `AI-models`, `wama-dev-ai` |

- **Créer un dossier de code = underscore, sans exception.** Un tiret y est irrattrapable sans
  renommage, et un renommage de paquet Django touche `app_label`, les migrations et les tables.
- **Ne PAS « uniformiser » l'existant** : `AI-models` est câblé dans `settings.py`, tous les
  `MODEL_PATHS` et des centaines de Go sur disque ; `wama-dev-ai` n'est importé nulle part
  (vérifié 2026-08-22 : 0 import depuis WAMA). Renommer coûterait sans rien gagner.

### Le même critère tranche la LANGUE des identifiants (écrit le 2026-08-22, question de Fabien)

> 🧭 **Doctrine (Fabien, 2026-08-30) — le cadre au-dessus du critère ci-dessous :**
> **l'anglais est la langue de référence dans tout WAMA, a minima pour tout le CODE.**
> **Les docs en français ne posent pas de problème tant qu'elles servent le suivi du développement.**
> Le critère « qui doit le lire ? » ci-dessous ne fait qu'appliquer cette doctrine cas par cas — il
> ne l'assouplit pas. Les exceptions listées (noms de tests, drapeaux CLI) sont des surfaces de
> LECTURE humaine, pas des dérogations au principe.

> La question revenait par fichier — « ce test, je le nomme en anglais ? ». Elle a déjà sa réponse :
> **c'est le même critère, « Python l'importe-t-il ? »**, appliqué un cran plus bas.

| identifiant | importé ? | langue | pourquoi |
|---|---|---|---|
| module, classe, fonction, champ de modèle | **oui** — il se lit dans un `import`, une signature, un gabarit | **anglais** | c'est une API ; 97 % du dépôt l'est déjà |
| méthode `test_*` | **jamais** | ~~français~~ → **anglais depuis le 2026-09-19** | l'argument « elle se lit dans un rapport d'échec » défendait en réalité le **STYLE** (une phrase qui énonce un COMPORTEMENT, pas un nom de cible) — et ce style se garde en anglais : `test_refreshing_twice_changes_nothing_the_second_time`. Décision de Fabien : « on bascule tout le code y compris les tests en anglais ». ⚠ Les noms français restants (1296 le 19/09, 1289 au 2026-10-31 — `BUDGET_TEST_NAMES`) se soldent app par app, **en dernier** (aucun appelant, donc aucun risque — mais un diff qui noierait tout le reste) |
| **fichier `.js` / global `window.Wama*`** | **oui** — il se lit dans un `<script src>` et dans les gabarits | **anglais** | même nature qu'un module importé (ajouté le 2026-08-29) |
| **identifiant privé d'un IIFE `.js`** | non, au sens strict | **anglais quand même** | voir ci-dessous |

- **Un nom de test énonce un COMPORTEMENT, pas un sujet.** C'est ce qui sépare réellement les deux
  familles mesurées le 2026-08-22 (253 méthodes sur 369 en français) : les anglaises nomment la
  cible (`test_create_synthesis`, `test_filename_property`), les françaises disent ce qui doit
  arriver (`test_actualiser_deux_fois_ne_change_rien_la_seconde`). Le second style est celui qu'on
  garde — traduire la phrase ne l'améliore pas, et aucun appelant n'en dépend.
- **Dette SOLDÉE le 2026-08-29 (session coordonnée, GO Fabien)** : `registries.py` (ex-pending #2
  du 22/08 — `rafraichir`/`lancer`/`etat` → `refresh`/`launch`/`overview`…) ET la couche
  prospection/provenance du model_manager (~45 identifiants — `poser_identite`→`set_identity`,
  `variantes_quantisees`→`quantized_variants`…) sont renommés, tests complets + vérif sur HEAD
  en worktree ; bilan = `PROJECT_STATUS §PENDING 2026-08-29 « DETTE DE NOMMAGE »` (soldé, restes
  assumés listés). **Règles pérennes issues de la session** :
  1. **anglais OBLIGATOIRE pour tout identifiant importé, MÊME dans une couche encore française**
     — l'idiome local ne prime jamais sur ce critère (c'est l'imitation de l'idiome local qui a
     créé la dette) ;
  2. ~~drapeaux/sous-commandes CLI = surface opérateur → français toléré~~ — **RETIRÉ le
     2026-09-14 (décision Fabien) : les options de ligne de commande sont du code, donc en
     anglais.** La règle vaut désormais pour **tout identifiant de code** (fonctions, variables,
     classes, clés d'objets formant une API entre briques JS, noms de fichiers, options CLI),
     ~~sauf les noms de tests pour le moment~~ — **PLUS D'EXCEPTION depuis le 2026-09-19**
     (décision de Fabien ; cf. la table ci-dessus et le contrôle ci-dessous). Les
     **commentaires, docstrings et textes affichés restent en français**. Déclenché par une API JS créée en IMITANT l'idiome
     français d'une brique (`WamaSendTo.entreesPourDossier`) — la faute que la règle 1 nomme ;
  3. frontière des DONNÉES : **ce qui est stocké/déclaré reste** (clés `extra_info`, valeurs de
     vocabulaire), **ce qui est calculé se renomme** (payloads éphémères) ;
  4. un renommage se fait TOKENISÉ avec grep exhaustif des consommateurs — y compris les
     jumeaux PAR CHAÎNE (routes Celery de `settings.py`, noms de tâches) et le DOMICILE
     lui-même (`py_compile` ne voit pas un import cassé).

### ⭐ ET DEPUIS LE 2026-09-19, UN CONTRÔLE LA TIENT — `manage.py check_identifier_language`

> Question de Fabien, le jour même, après avoir relevé `banc` et `lus` **à l'œil** dans un diff :
> *« Encore des termes en français... Comment arrêter ça ? »* La règle ci-dessus existait depuis le
> 2026-08-22 et avait été durcie le 14/09. Elle a dérivé quand même — **relevé : 2653 identifiants
> français dans 358 fichiers** —, et deux fois dans la seule journée du 19/09 du code NEUF en a
> introduit, chaque fois vu par Fabien APRÈS l'écriture.
> **Le défaut n'était pas la règle, c'est qu'aucun contrôle ne la tenait :** elle demandait de
> s'en souvenir. *Une règle qui demande de se souvenir n'est pas un contrôle.*

- **`manage.py check_identifier_language`** relève par **AST** les identifiants DÉFINIS (classes,
  fonctions, arguments, variables assignées, alias d'import) et les confronte à une liste NOIRE de
  radicaux français ; un accent est un signal certain. `--detail` donne fichier:ligne, `--json`
  la sortie machine, `--strict-classes` compte aussi les noms de classes de test.
- **TROIS BUDGETS QUI NE PEUVENT QUE DESCENDRE** (motif de `tests_hf_cache_routing`, qui a fini à
  zéro), tous appliqués depuis la décision du 19/09 — valeurs du 19/09 : code 2653, noms de
  classes de test 132, noms de méthodes de test 1296, soit 4081 ; **mesuré le 2026-10-31 : code
  2626, classes 132, méthodes 1289** (`check_identifier_language.py:117,129,130`, total
  `BUDGET_TOTAL` l.139). ⚠ La valeur vivante est dans la commande, que le test importe
  (`tests_identifier_language.py:26`) : ne pas la recopier ailleurs. Ils n'exigent **aucun** chantier de
  renommage : ils rendent l'**ajout** impossible. Tenus par
  `wama/common/tests/tests_identifier_language.py`, donc ils tournent dans la suite.
  ↳ *(relevé du 2026-12-26 : code 2523, classes 135, méthodes 1300 ; les deux derniers ont monté par
  affûtage de la liste (10/11).)*
- **Où porter les passes, dans cet ordre** — `--by-root` le dit : la dette de code est
  CONCENTRÉE (141 radicaux, 605 noms distincts ; les 20 premiers radicaux = **56 %**). D'abord
  `cle`→`key` (176), `chemin`→`path` (153), `modele`→`model` (102), `cible`→`target` (88),
  `ligne(s)`→`line(s)` (174) : ~26 % en cinq passes tokenisées (`/renommage-api`). Les noms de
  tests viennent **en dernier**, app par app.
- 🔴 **Ne JAMAIS relever `BUDGET` pour faire passer un ajout** : le remède est de nommer
  l'identifiant en anglais. Le **baisser** après une passe de renommage est le geste normal, et le
  test l'EXIGE (il échoue aussi quand le budget garde de la marge — *une marge est une
  autorisation d'en ajouter*).
  ⭐ **Une seule exception : AFFÛTER l'instrument** (Fabien, 2026-09-21 — *« si le budget
  augmente car on améliore la détection, je ne vois pas le souci »*). Inscrire un mot de plus à
  la liste noire rend VISIBLE une dette qui existait déjà : le budget se recale à la mesure
  **dans le même commit que l'extension de la liste**, jamais séparément (2608 → 2750 ce
  jour-là, six mots). La liste s'étend de chaque mot français qu'on trouve à l'œil — une liste
  noire qui ne grandit pas laisse revenir les mêmes mots.
- **Ce que le contrôle ne couvre pas, délibérément** : les mots ambigus anglais/français
  (`source`, `type`, `mode`, `page`, `total`, `format`, `instance`, `table`) — les compter ferait
  un budget bruyant, et un budget bruyant se contourne ; le **JS** (pas d'AST JS ici, cf. §JS
  ci-dessous) ; les chaînes, commentaires et docstrings, qui restent en français par doctrine.
- ⭐ **La zone grise est TRANCHÉE (Fabien, 2026-09-19)** : les noms de classes de test comme
  ceux des méthodes entrent dans un budget. `check_identifier_language` n'a donc plus de drapeau
  d'attente — `--detail` et `--test-names` listent, `--by-root` pilote. *Le premier fichier de
  tests écrit après la bascule (`tests_identifier_language.py`) est en anglais, et les budgets
  ont baissé de 3 dans le même geste.*

> ⚠ **Cette règle ne dit RIEN des chaînes AFFICHÉES.** Un identifiant anglais affiche un libellé
> français — c'est la cible, pas une incohérence. La langue de l'interface est un autre chantier,
> consigné en **`docs/construction/suivi/ROADMAP.md §10.A`** (état mesuré ; la langue des `msgid` y est
> tranchée depuis le 2026-08-30 : l'anglais). Ne pas renommer du code au motif d'une question de traduction, ni l'inverse.

### Le JS aussi (ajouté le 2026-08-29 — le trou que la lettre de la règle laissait)

> « Python l'importe-t-il ? » répond **non** pour un identifiant privé d'IIFE JavaScript. Deux
> briques COMMUNES en avaient profité : `queue-actions.js` (**99** identifiants français) et
> `wama-abonnement.js` (~20, **nom de fichier compris**). Elles étaient conformes à la LETTRE.
> Le critère réel derrière la lettre est « **qui doit le lire ?** » — et le commun que 10 apps
> montent se lit dans chaque revue, chaque diff, chaque erreur de console.

- **Identifiants JS → anglais**, y compris privés. **Nom de fichier `.js` → anglais** : il se lit
  dans un `<script src>`, c'est une API au même titre qu'un import.
- **Ce qui NE se renomme PAS** : les attributs `data-*` du DOM et les clés de payload serveur —
  c'est la frontière des DONNÉES (règle 3 ci-dessus). Un demi-vocabulaire est pire que l'ancien :
  `data-abo-*` et `data-f-<facette>` (6 gabarits, 2 JS) se traiteront **ensemble ou pas du tout**.
- **Un `.js` ne casse jamais à la compilation, il casse dans le navigateur** — il lui faut donc
  une attestation À PART, que ni `py_compile` ni les tests Python ne donnent.
  ⚠⚠ **Cette ligne a dit jusqu'au 2026-09-17 qu'« aucun vérificateur de syntaxe JS n'est installé
  (ni `node` Windows, ni WSL) » et que « la SEULE attestation est un smoke navigateur ». Le
  premier point reste vrai — `node` est bien absent des deux côtés, revérifié — mais la
  conclusion était FAUSSE : le venv porte `esprima` (parseur JS) et `py_mini_racer` (V8
  embarqué).** Un constat périmé promu en consigne fait *renoncer à une preuve qui était à
  portée — et le navigateur Playwright, lui, est parfois tenu par une autre instance.*
  ✅ **Attestation, sans navigateur** : lire le fichier dans `staticfiles/` (le dossier SERVI) et
  le parser avec **MiniRacer** — `ctx.eval('(function(){' + src + '})')` parse **sans exécuter**,
  ce qui vaut donc même pour un module qui touche au DOM. Si la brique n'y touche pas, l'exécuter
  ensuite avec un faux `window` et appeler ses fonctions : parse + global créé + comportement.
  Y joindre une **contre-épreuve** (un cas voisin qui ne doit PAS changer).
  ⚠⚠ **`esprima` NE SUFFIT PAS** — corrigé le 2026-09-18, le LENDEMAIN de la ligne ci-dessus qui
  en faisait le parseur de référence. Il s'arrête à ES2017 et échoue sur notre syntaxe réelle :
  mesuré sur `wama/composer/static/composer/js/index.js:8` (chaînage optionnel `?.`), qui échoue
  **aussi sur HEAD** — la contre-épreuve l'a établi, donc l'outil est en cause, pas le fichier.
  *Un constat trop large est un constat faux : il aurait fait déclarer « cassé » un fichier sain.*
  **V8 fait foi** ; `esprima` ne vaut que pour un fichier qu'il accepte. Recette détaillée :
  skill `renommage-api` §4bis.
  ⚠ **Ce que cela ne remplace pas** : ce qui touche au DOM (un module qui lit `document` au
  chargement ne s'exécute qu'en navigateur — on se limite alors au parse) et la vérification
  qu'un ANCIEN chemin sort en **404**, qui reste une requête HTTP.
- **Resynchroniser `staticfiles/`** dans le même geste (copie ET suppression de l'ancien nom) :
  c'est ce dossier qui est servi.

---

## 🔴 RÈGLE OBLIGATOIRE : UN MONDE N'EST PAS UN SOUS-DOSSIER DU SUBSTRAT

> Doctrine des MONDES actée le 2026-07-20 (`docs/construction/mondes/WAMA_VISION_COMPLET.md §Les quatre mondes`), traduite
> en arborescence le 2026-08-22. WAMA Data avait grandi sous `wama/common/data/` jusqu'à devenir une
> chaîne de traitement de 10 modules — c'est-à-dire un monde logé dans le substrat.

**Trois racines, trois natures :**

| racine | contenu |
|---|---|
| `wama/` | apps du monde **Médias** + le **substrat transversal** (`common/`, studio, model_manager, médiathèque…) |
| `wama_data/` | le monde **Data** — `core/` (moteur sans Django), `sources/`, `functions/`, `modules.py` |
| `wama_lab/` | le monde **Lab** — apps métier de recherche (cam_analyzer, face_analyzer) |

**Ce qui reste dans `wama/common/catalog/` et pourquoi** — la taxonomie de types (`data_types.py`)
et le registre de fonctions (`function_catalog.py`) sont **la glu INTER-mondes**, pas une pièce du
monde Data : `wama_lab/cam_analyzer/function_specs.py` y déclare des fonctions du Lab, et les
manifestes `function`/`dataset` du substrat en dépendent. Les loger dans `wama_data` ferait dépendre
le Lab et le substrat du monde Data.

**Corollaire — le registre ne connaît JAMAIS ses producteurs.** Chaque monde déclare ses fonctions
dans son propre `apps.py:ready()` ; `load_all()` parcourt les apps installées et importe leur module
déclarant (`functions` ou `function_specs`) s'il existe. Citer un monde en dur dans le substrat est
le défaut qui a rendu ce déport risqué — ne pas le réintroduire.

---

## 🔴 RÈGLE OBLIGATOIRE : PAS DE NOUVEAU `.md` CONCURRENT — COMPLÉTER L'EXISTANT

> **Trop de fichiers `.md` coexistent avec des redondances et des dérives de mise à jour** (la même
> route tracée dans 4 fichiers qui divergent). C'est la même maladie que la duplication de code.

### Règle concrète

1. **Avant de créer un `.md`** — chercher le fichier existant qui couvre le sujet et le
   **COMPLÉTER / METTRE À JOUR**. Ne JAMAIS créer un second fichier « bis » sur un domaine déjà tracé.
2. **Créer un nouveau `.md` est l'EXCEPTION** — uniquement si aucun existant ne couvre le domaine. Dans
   ce cas, l'ajouter à l'index (`docs/construction/suivi/PROJECT_STATUS.md`) et le déclarer comme LA référence du domaine.
3. **Confronter au RÉEL avant de consigner** — pas de recopie d'intentions périmées ; vérifier contre le
   code (la grille de conformité et les statuts SURESTIMENT souvent l'avancement — ce sont des cibles).
4. **Un domaine = un fichier de référence.** Si deux fichiers tracent le même sujet, les **fusionner**
   (en les confrontant au code) plutôt que d'en maintenir deux.
5. **Un reste ou une question se referme SUR SA LIGNE** (2026-12-26) — un livrable consigné ailleurs, une
   décision rendue dans un autre document laissent la ligne d'origine ouverte, et le suivant la reprend :
   environ 440 de ces lignes ont été refermées ce jour-là, sans qu'aucune référence ne soit cassée.
   À chaque livrable, `manage.py check_docs --closes <commit>` rend les lignes ouvertes de toute la doc
   qui lui ressemblent ; comment écrire un reste pour qu'il se referme : `/doc-sync §1 bis`.

### Fichiers de référence par domaine (un seul par sujet — ne pas dupliquer)

| Domaine | Fichier de référence unique |
|---|---|
| **Doctrine de développement** (philosophie, règles obligatoires, conventions) — lue par tout agent ET par un humain | **`AGENTS.md`** — ce fichier. ⚠ Le **harnais Claude Code** (matcher de permissions, hooks `.claude/`) vit à part dans `CLAUDE.md`, qui importe celui-ci : ce n'est PAS un second fichier concurrent, c'est la même règle « un domaine = un fichier » appliquée à deux domaines distincts (la doctrine / l'outil). Ne jamais recopier une règle de doctrine dans `CLAUDE.md` |
| **Carte des mécanismes transversaux** (où vit quoi, qui l'utilise, qu'ai-je oublié) | **`docs/construction/architecture/WAMA_MECANISMES.md`** — INDEX, jamais de prose dupliquée. Sa table est **générée** depuis le registre déclaratif `wama/common/mecanismes.py` (`doc_facts`, fait `mecanismes`) : **ajouter un mécanisme = ajouter une entrée au registre**, pas une ligne au `.md`. Signale les briques sans consommateur et les modules `common/` non rattachés. |
| **Dictionnaire des concepts clés** (aligné, universel, uniforme, schéma-driven, card, lot, imbrication, axe, segment, piste…) | **`docs/construction/architecture/WAMA_CONCEPTS.md`** — créé le 2026-11-24 (demande de Fabien) : un INDEX, deux lignes par mot et le DOMICILE de sa définition, qui seule fait foi. Un mot s'y ajoute quand il sert dans deux mondes |
| Route complète vers l'auto-génération d'apps (mécanismes) | **`docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md`** (consolide UI_MECHANISMS_CONSOLIDATION / COMMON_REFACTORING / GENERALIZATION_PLAN / BACKEND_CARTOGRAPHY, tous archivés dans `docs/construction/archive/`) — dont **§10.6 = le modèle PIPELINE commun à tous les mondes** (vocabulaire process / pipeline / nœud / card, états communs dont `STALE`, moteur commun, mondes déclarés ; acté 2026-09-15) : domicile unique, les docs Studio/Data/UI y renvoient — et **§10.7 = le TEMPS et l'IMBRICATION communs à tous les mondes** (axe, événement, segment, piste, famille de cards, cible PostgreSQL ; décisions D1 à D14 validées le 2026-11-24, 🔄 marche 1) : même règle de domicile unique |
| Manifestes — formalisme | `docs/construction/architecture/WAMA_MANIFEST_SPEC.md` |
| Manifestes — flux/schéma | `docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md` |
| Avancement des chantiers | `docs/construction/suivi/PROJECT_STATUS.md` + `docs/construction/suivi/ROADMAP.md` |
| Conventions d'app | `docs/construction/architecture/WAMA_APP_CONVENTIONS.md` |
| Cam Analyzer | `wama_lab/cam_analyzer/CAM_ANALYZER_CHAINE_TRAITEMENT.md` (chaîne+conception) + `CAM_ANALYZER_CHANGELOG.md` (historique) + `README.md` (carte) — l'ancien `CAM_ANALYZER_TOPDOWN_STATUS.md` est archivé (`wama_lab/cam_analyzer/archive/`) |
| **Couche LLM** — prompts, skills, traduction/enrichissement, RAG, mémoire, routage de modèle, surfaces de l'assistant | **`docs/construction/ia/WAMA_LLM.md`** — ⚠ renommé le 2026-08-25 (ex-`WAMA_IA_TRANSVERSE.md`, ex-`PROMPT_PIPELINE.md`) : « IA transverse » était devenu ambigu, les modèles APPRIS l'étant aussi. **Ne couvre PAS** l'apprentissage → `docs/construction/ia/WAMA_APPRENTISSAGE.md` |
| **Apprentissage** — modèles APPRIS (ML/DL), couche statistique, connecteur MLflow, boucle de simulation, complémentarité DAR | **`docs/construction/ia/WAMA_APPRENTISSAGE.md`** — ⚠ **cadre, PAS un chantier ouvert** ; de son §3, A1/A5 sont LIVRÉES (plan d'expérience `axes[]` au kind `dataset`, 26/08), restent A2/A3/A4. Règle : **WAMA n'entraîne pas, il DÉCLARE / DÉCLENCHE / RÉINGÈRE** |
| **Qualité des modèles et des résultats** — méthodes de confrontation par tâche, mesure interne (3ᵉ étage de l'échelle des signaux), auto-amélioration des leviers (skills, contrats, paramètres, RAG), déclencheur de finetuning | **`docs/construction/ia/WAMA_QUALITE.md`** — créé le 2026-09-16 (demande Fabien) : **cartographie et démarche, rien de lancé** ; relie `ROUTE §F4b` (plan acté), `ROADMAP §16.5/§16.7` (garde-fous, ordre), `TRANSCRIBER_CORRECTION §8` (divergence) sans les recopier. Les bancs TIERS restent dans `PROSPECTION_PIPELINE.md` |
| **Harnais d'agents** — état de l'art externe (Codex, Cursor, Claude Code, Hermes, deepagents, Cline, Aider, OpenHands, Goose, frameworks, standards MCP/AGENTS.md) et **écarts de capacité de WAMA**, axe par axe | **`docs/construction/ia/WAMA_HARNESS.md`** — créé le 2026-09-19 (demande de Fabien) : doc de **VEILLE**, pas un chantier. ⚠ Ne dit PAS comment marche notre couche LLM (→ `WAMA_LLM.md`), ni comment on trouve un modèle (→ `PROSPECTION_PIPELINE.md`), ni quels COMPOSANTS tiers on adopte (→ `ROADMAP §16.2`). A absorbé `ROADMAP §16.7` (Hermes, déplacé **mot pour mot**, renvoi laissé en place) et consigné pour la 1ʳᵉ fois la décision Cordis/DeepSeek Harness du 2026-08-20. ⚠ Son **§9** porte aussi le PLAN du chantier « l'assistant en agent » (depuis le 2026-11-18) et, depuis le 2026-12-16, le **chantier API** — les outils de l'assistant (`tool_api`), état mesuré et reste par famille (décision de Fabien : regrouper le chantier) |
| **Mémoire & RAG** + **journal utilisateur** (mémoire agent + mémoire de travail + RAG = UN mécanisme) | **`docs/construction/ia/WAMA_MEMORY.md`** — jalons 1 à 14 LIVRÉS (brique `wama/common/memory/` sur **Postgres + pgvector**, scoping **hérité** de `ScopedVisibility`, journal `/common/journal/`, surfaces RAG par GESTE) — le jalon 12, lecture générique de l'assistant (`tool_api.list_my_items` / `get_item_detail`), le 2026-09-11 (corrigé le 2026-10-31, mesuré : `WAMA_MEMORY.md §10` l.1148, `tool_api.py:2979,3055`) ; reste la dépréciation des ~10 `get_<app>_status`. Le plan ChromaDB est MORT ; `docs/construction/mondes/WAMA_VISION_COMPLET.md §5.5` reflète le substrat réel. |
| Transcriber — correction assistée | `wama/transcriber/TRANSCRIBER_CORRECTION.md` |
| Enhancer (upscaling image/vidéo + branche audio) | `wama/enhancer/README.md` — promu référence du domaine le 2026-08-27 (a absorbé les ex-docs/ENHANCER_APP et ENHANCER_AUTO_DOWNLOAD, archivés — l'Enhancer était le seul domaine sans ligne ici, et 4 docs divergents avaient poussé dans le trou) |
| Formalisme de card (anatomie, 3 densités v1/v2/v3, batchs) | `docs/construction/ui/CARD_DESIGN.md` |
| UX de la file / modes applicatifs | `docs/construction/ui/MODES_QUEUE_UX.md` |
| Inspecteur — champs de détail (schéma canonique) | `docs/construction/ui/INSPECTOR_DETAIL_FIELDS.md` |
| **Volets gauche et droit** (ossature, états contextuels, mode simplifié, repli) | `docs/construction/ui/WAMA_VOLETS.md` — état des lieux MESURÉ des 35 pages ; `docs/construction/ui/INSPECTOR_DETAIL_FIELDS.md` reste le schéma des CHAMPS, pas la structure |
| **Vérification — « comment sait-on que ça marche »** (grille d'ADOPTION vs grille FONCTIONNELLE, catalogue des gestes, couverture) | `docs/construction/architecture/WAMA_VERIFICATION.md` — **un critère de grille atteste une ADOPTION, jamais un FONCTIONNEMENT** ; les compteurs de couverture vivent dans son §3 (la copie du 22/08 ici avait déjà divergé au 27/08 — un chiffre ne vit qu'à UN endroit) |
| Studio & production AV | `docs/construction/mondes/STUDIO_VISION.md` |
| Monde Data (périmètre, cartographie de corpus) | `docs/construction/mondes/WAMA_DATA_WORLD.md` + `docs/construction/mondes/WAMA_DATA_FUNCTION_CARDS.md` (catalogue) |
| Vision produit d'ensemble | `docs/construction/mondes/WAMA_VISION_COMPLET.md` — document UNIQUE depuis le 2026-08-27 (remplace Vision_Complet v1/v2, VISION_CRITIQUE et VISION_STATUS, archivés `docs/construction/archive/`) ; la confrontation au réel vit DANS le doc (marquage ✅/🔄/⏳ daté par section) |
| Prospection & veille de modèles | `wama/model_manager/PROSPECTION_PIPELINE.md` |
| Profils, permissions d'accès aux apps, rétention | `docs/construction/exploitation/PROFILES_PERMISSIONS.md` |
| **Collaboration** — partage de TOUT élément, notifications, suivi des modifications de chacun, versions et variantes | **`docs/construction/exploitation/WAMA_COLLABORATION.md`** — créé le 2026-09-17 (décision de Fabien) ; les ex-§2 (notifications) et ex-§7 (partage d'objets) de `PROFILES_PERMISSIONS` y ont été DÉPLACÉS mot pour mot (correspondance au §10) ; principe directeur : une finesse élevée, un usage simple |
| Infra WSL2 ↔ Windows | `docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md` |
| Appariement entrée ↔ modèle | `docs/construction/ui/INPUT_MODEL_MATCHING.md` |
| **Vues 3D des données** — scènes de proximité (constellations), ce qui gagnerait à une scène 3D, brique commune de scène | `docs/construction/ui/WAMA_SCENES_3D.md` — créé le 2026-10-21 (demande de Fabien) : cartographie et démarche ; ✅ la brique commune (`common/scenes.py` + `common/js/wama-constellation.js`) le soir même, scènes des utilisateurs, des licences et des modèles — ⏳ le reste de la cartographie. ⚠ Ne couvre PAS les médias 3D (avatar, `.glb`, rendu 3D→2D) |
| **Médias : stockage, tiering, ce que `media/` contient, intégrité, et VOIES D'IMPORT** (matrice voie × app, copie vs pointeur, dédup) | `docs/construction/exploitation/MEDIA_STORAGE_TIERING.md` — §8 depuis le 2026-09-05 (le titre du fichier est historique ; le domaine s'est élargi au cycle de vie des fichiers d'entrée). `docs/construction/ui/BATCH_FORMAT.md` = le FORMAT de lot seul ; `WAMA_VERIFICATION §3` = les GESTES exécutables |
| Format des fichiers batch | `docs/construction/ui/BATCH_FORMAT.md` |
| Retraits / dette soldée (registre) | `docs/construction/suivi/REMOVAL_LEDGER.md` |
| **Licences & dépôt officiel** (licence du dépôt, politique, code vendorisé, dépôt APP/HAL/marque) | `docs/construction/exploitation/LICENSING.md` — la vue MESURÉE reste `/common/licenses/` (`license_audit.py`) |
| Briques communes — carte d'entrée du dossier | `wama/common/README.md` |

> ⚠ Cette table n'est **PAS** générée — contrairement à celle de `docs/construction/architecture/WAMA_MECANISMES.md`. Elle dérive
> donc si on ne l'entretient pas : elle ne couvrait que 10 domaines pour ~25 documents de référence
> réels au 2026-08-20 (relevé à la demande de Fabien). **Créer un `.md` de référence = ajouter sa
> ligne ici dans le même commit**, sinon le suivant ne le trouvera pas et en écrira un concurrent —
> ce que la règle ci-dessus interdit précisément.
>
> **Et sa déclaration dans `wama/common/docs_catalog.py`** (depuis le 2026-09-11) : c'est la liste
> que lisent la page `/common/docs/` et `check_docs`. `tests_docs_catalog` échoue si cette table
> cite un doc que le catalogue ne déclare pas — l'oubli ne peut plus être muet.

### Trois docs, trois publics (Fabien, 2026-08-12 — acté le 2026-09-11)
<!-- WAMA:SECTION(audience=developpeur; type=explication; nature=constat; etat=✅) -->

> Posé le 12/08, resté sans trace hors d'une transcription de session pendant un mois — d'où
> cette section. *« La doc actuelle n'est ni une doc développeur, ni une doc utilisateur, mais
> une doc de construction de WAMA qui vit et évolue au fur et à mesure des idées et des
> développements. »*

| audience | ce que c'est | état |
|---|---|---|
| **construction** | les `.md` de la table ci-dessus : trace, doctrine, décisions, vision — vivants | ✅ existe ; lisible depuis WAMA (`/common/docs/`, admins) |
| **développeur** | comment ÉTENDRE WAMA — **DÉRIVÉE** de la doc de construction, faits tirés des registres | 🔄 amorcée : 3 docs **dérivées en `.md`** dans `docs/dev/` (parcours d'entrée, registres, API des briques), écrites par `doc_facts` depuis leur plan (`docs/construction/suivi/ROADMAP.md §25`) |
| **utilisateur** | comment se SERVIR de WAMA — **DÉRIVÉE** de la doc de construction ; un fragment n'y entre que si le registre confirme ce qu'il décrit | 🔄 germe : onglets À-propos/Aide (`AppAboutView`/`AppHelpView`, auto-remplis d'`APP_CATALOG`) ; 1ʳᵉ doc dérivée le 2026-09-14 (`docs/utilisateur/transcriber-correction.md`), filtrée par la **porte registre** (`docs/construction/suivi/ROADMAP.md §25.1`) ; **lisible par tout compte connecté** (Fabien, 2026-09-14 — la construction et le développeur restent aux admins) |

**La règle (recadrée par Fabien le 2026-09-11)** : une seule source de vérité, qui tient par
trois appuis — les **registres** (la vérité tenue à jour de ce qu'utilise WAMA, mais pas
exhaustive), la **doc de construction à jour** (intentions, décisions, pourquoi, pièges) et la
**confrontation au code** (`check_docs`, `doc_facts`). Les docs développeur et utilisateur
**DÉRIVENT de la doc de construction** et y **injectent les faits des registres** par balise
(`WAMA:FAIT(registre/clé/champ)`, `wama/common/fact_tags.py`) : jamais générées des registres
seuls — un registre dit ce qui existe, pas pourquoi ni comment s'en servir — et jamais rédigées
en parallèle. **Toutes sont des `.md`**, lisibles depuis le dépôt ET depuis WAMA
(`/common/docs/`), rangées par audience puis par sous-catégorie. Mécanique et ordre de
construction : `docs/construction/suivi/ROADMAP.md §25`.
*(Cette règle disait le matin même « une doc destinée à un public est une PROJECTION générée des
registres » : trop court, et c'est Fabien qui l'a relevé.)*

⚠ **Un statut écrit dans une doc de construction est une trace DATÉE, pas une mesure** — sur
l'état présent, la grille de conformité et les registres font foi. C'est pourquoi la page de
lecture l'affiche en toutes lettres, et pourquoi on n'exposera pas cette doc comme un manuel.

---

## 🔴 RÈGLE FONDAMENTALE : CENTRALISATION DANS `common/` — ZÉRO DUPLICATION

> **Cette règle prime sur toutes les autres décisions d'architecture.**

### Principe

Tout code utilisé par **plus d'une application** DOIT aller dans `wama/common/`.
Il est **interdit** de copier-coller du code d'une app vers une autre.
Si deux apps ont besoin de la même logique, elle va dans `common/` et les deux apps l'importent.

### S'applique à

| Couche | Exemples à centraliser dans `common/` |
|--------|---------------------------------------|
| **Python — utilitaires** | sélection backend VRAM-aware, singleton keep_loaded, safe_delete, duplication |
| **Python — tasks** | pattern batch (start, status, cancel), polling helpers |
| **Templates HTML** | modals paramètres (item + batch), cartes de file d'attente, barres de progression |
| **JavaScript** | csrfFetch, urlFor, polling loop, bindBatchActions, initSettingsModal |
| **CSS** | classes de composants partagés (cards, badges, progress bars) |

### Règles concrètes

1. **Avant d'écrire du code dans `wama/<app>/`** — chercher si la logique existe déjà dans `common/`.
   Si oui : importer. Si non et si réutilisable : créer dans `common/`.

2. **Jamais copier-coller entre apps** — si tu te retrouves à reproduire du code existant,
   c'est le signal qu'il faut d'abord extraire vers `common/`.

3. **Les modals "Paramètres item" et "Paramètres batch" sont structurellement identiques**
   entre toutes les apps génériques. Ils doivent à terme partager un composant commun.
   En attendant le refactoring : ne pas créer de nouveau modal sans vérifier `common/`.

4. **Le pattern singleton + keep_loaded + sélection VRAM-aware** doit venir de
   `wama/model_manager/services/model_selector.py::select_model()` — brique EXISTANTE et complète
   (vérifié 2026-07-20 ; l'ancien plan `common/utils/backend_selector.py` est REMPLACÉ par elle).
   Ne pas le ré-implémenter par app ; le chantier restant est l'ADOPTION — **composer**
   (1er adopteur 2026-07-21, `utils/auto_model.py`), **transcriber** (2e, 2026-07-24,
   `backends/manager.py` via `priority` whisper-first) et **imager** (vérifié 2026-08-06 :
   `imager/utils/auto_model.py::resolve_auto_model` délègue à `select_model_id()`, appelé AU
   LANCEMENT dans `tasks.py:231/590`) ; reste describer + anonymizer.
   *(Constat corrigé le 2026-10-31, mesuré : l'adoption passe désormais par la brique
   d'auto-sélection `common/utils/auto_model.py::resolve_model_choice`, qui délègue à
   `select_model_id()` (l.398-399) — imager (`imager/utils/auto_model.py:55`), **describer** (`describer/workers.py:86-88`), reader
   (`reader/tasks.py:75-77`), enhancer (`enhancer/utils/auto_model.py:57`) ; l'**anonymizer** par la
   brique de COUVERTURE `common/services/model_coverage.py`, seul sélecteur depuis R117
   (`conformity_checker.py:2244-2248`). Plus aucun reste : la mesure vivante est le critère
   `select_model` de `check_app_conformity`.)* *(Relevé du 2026-12-26 : dans un process, la porte est
   `launch_model_choice` — le modèle retenu au lancement, sinon `resolve_model_choice`.)*

5. **Le JS de base** (polling, csrfFetch, urlFor, actions batch, toast) vient de
   `wama/common/static/common/js/wama-app-base.js` (**existant**, monté global dans `base.html`) :
   l'importer ; toute nouvelle brique JS inter-apps s'y ajoute au lieu d'être dupliquée.

### Ce qui existe déjà dans `common/` (à utiliser, ne pas recréer)

- `queue_duplication.py` : `duplicate_instance()`, `release_card_files()` (retirer une card LIBÈRE tout ce qu'elle porte — champs fichier et listes de chemins déclarées —, jamais d'effacement silencieux — `MEDIA_STORAGE_TIERING` D34/D35 ; `release_card_file()` = le même geste pour UN champ), `safe_delete_file()` (relance seule : remplacer l'ancien résultat)
- `batch_parsers.py` : parsing fichiers batch (txt/csv/pdf/docx)
- `batch-import.js` : UI import batch avec détection automatique
- `wama-queue.js` : batch collapse + persistance localStorage
- `console_utils.py` : logs Redis structurés
- `media_paths.py` : helpers `upload_to_user_input/output`

### Roadmap refactoring (à faire, dans l'ordre)

> **Document de référence : [`docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md`](docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md)** — route
> complète (mécanismes réels par facette F1–F8, adoption, trous), consolide l'ancien `COMMON_REFACTORING.md`
> (archivé `docs/construction/archive/`). **À lire avant de créer/modifier une app.** Historique : `memory/project_refactoring_common.md`.

1. ~~`common/utils/backend_selector.py`~~ — REMPLACÉ : `select_model()` (model_manager) existe et
   couvre VRAM + singleton (vérifié 2026-07-20) ; reste = adoption par les apps (étape 3, PROJECT_STATUS §2)
2. `common/static/common/js/wama-app-base.js` — JS de base inter-apps ✅ (fait)
3. ~~`common/templates/common/_settings_modal.html` — modal paramètres générique~~ **LIVRÉ AUTREMENT
   (2026-08-06)** : la modale est **générée**, pas déclarée en HTML → `WamaParams.settingsModal()`
   orchestre le cycle complet (charger → rendre du schéma → pied commun → lire → enregistrer),
   les spécificités d'app restant des hooks. Le gabarit HTML prévu ici datait du 1ᵉʳ avril 2026,
   AVANT l'existence de `WamaParams` : à l'époque les modales étaient 100 % manuelles, donc les
   factoriser voulait dire un partial. Adoptée par anonymizer + imager, puis enhancer (21/09), reader,
   synthesizer, composer, describer, avatarizer et converter (24/09) — **9/10 mesuré**
   (`settings_modal_cycle`) ; reste le transcriber (`ROUTE §F3`). → **10/10 depuis le
   2026-09-26** (le transcriber porté le 25/09 — `transcriber/static/transcriber/js/index.js:430`
   `WamaParams.settingsModal({` ; remesure citée plus bas, « Remesuré le 2026-09-26 » ; constat
   ajouté le 2026-10-31).

### Pipeline de prompts commune

> **Document de référence : [`docs/construction/ia/WAMA_LLM.md`](docs/construction/ia/WAMA_LLM.md)** — traitement centralisé
> métadonnée-driven des prompts (traduction/enrichissement/fichiers de référence ; RAG à venir).
> Déclarer les champs-prompt dans `common/utils/app_metadata.py::PROMPT_TARGETS` — ne JAMAIS patcher
> la traduction/l'enrichissement par app.

### Point d'étape des chantiers

> **[`docs/construction/suivi/PROJECT_STATUS.md`](docs/construction/suivi/PROJECT_STATUS.md)** — le point de reprise : les blocs des
> derniers jours travaillés et l'index du **journal**. À lire en début de session ; chaque session y AJOUTE son
> bloc en fin de fichier. Depuis le 2026-12-26 (`ROADMAP §25.1bis`), les blocs plus anciens vivent, mot pour
> mot, dans `docs/construction/suivi/journal/`, un fichier par mois : un renvoi « `PROJECT_STATUS §PALIER
> <date>` » s'y lit au mois de sa date. `manage.py roll_status` les range, à la clôture.

---

## 🔴 RÈGLE OBLIGATOIRE : LIBRAIRIES ET MODÈLES S'INSTALLENT PAR LA ROUTE — AUCUNE DÉRIVE

> Décision de Fabien, 2026-10-16 : *« Il faut ajouter une règle systématique pour utiliser la
> route en place pour installer des librairies et des modèles. Aucune dérive acceptée, sauf si je
> le demande explicitement. »* Vécu le jour même : le backend de MuScriptor téléchargeait LUI-MÊME
> le point de contrôle de Beat This! au premier usage, puis une revérification en a conclu que
> « rien ne permet de déclarer un fichier venu d'ailleurs » — alors que le pilote `files` le fait
> depuis le 2026-10-11 (MuseTalk : quatre dépôts du Hub, un poids torchvision, un détecteur publié
> par son auteur). Le fichier n'était ni installé par le catalogue, ni retiré à la désinstallation.

| ce qu'on installe | LA route | jamais |
|---|---|---|
| une **librairie** | manifeste `library` → `write_back` → `manage.py install_library <clé> --apply` (allowlist, pin exact, `constraints.pip` / `no_deps`, origine figée `install.origin` hors PyPI, simulation : rien ne bouge ni ne se rompt, modules compilés sondés, journal, patches rejoués). **Où** : l'environnement principal, sinon l'environnement à part EXISTANT le plus proche de ses exigences, essayé pour de vrai dans un dossier jetable ; un neuf en dernier recours, la raison dite (Fabien, 2026-12-29 : « je ne veux pas multiplier les venv » ; `model_installer.environment_answer`, `INFRA_WSL_VS_WINDOWS` « L'environnement existant d'abord ») | `pip install` à la main, un `pip` en sous-processus, `pip_install_packages` hors de l'installeur |
| un **modèle** | une ligne de catalogue → `install_from_spec` (bouton, `pull_model`, assistant) et ses pilotes `hf` / `github` / `files` / `yolo` / `ollama` | un téléchargement écrit dans un backend, une app, une commande |
| un **fichier hors du Hub** (point de contrôle, poids publié par un auteur, miroir) | DÉCLARÉ `{path, size, sha256, origin}` sur la ligne (`extra_info['declared_files']` + `install_dir`), origine FIGÉE : Hub à un commit, version GitHub, fichier de l'ARBRE d'un dépôt GitHub à un commit, ou source « poids » d'`external_sources` — et, quand l'officiel n'existe qu'en archive, un MEMBRE d'archive zip (archive et membre épinglés, 2026-11-02, DeepFilterNet 3) — pilote `files`, qui installe, vérifie et désinstalle | une URL en dur, un « tiré au premier usage » |
| un modèle **absent au moment d'une tâche** | `model_readiness.ensure_installed` : la route l'installe (`request_install`, la même que le bouton), l'utilisateur est PRÉVENU, la tâche ATTEND sans tenir son worker (`ServiceNotReady`, re-livraison) puis reprend ; un refus ou un échec fait échouer la tâche EN LE DISANT. Appelé par le squelette (modèle de la card), par TOUTE glu au moment où elle connaît la clé du modèle qu'elle va charger (`ctx.ensure_model(clé)` — un process d'un pipeline, un modèle tiré au lancement, un secondaire ; une attente n'est jamais l'échec d'un process optionnel ; une cascade, chacun de ses modèles, son repli compris ; un adaptateur, sa dorsale d'abord ; un modèle, les modèles facultatifs que le contrat de son backend déclare — `OPTIONAL_MODELS`, un refus dit sans arrêter la tâche), et hors squelette par une re-livraison Celery (`redeliver_later` : studio, cam_analyzer) ; `install_and_wait` pour une commande | un téléchargement « au premier usage » écrit dans le backend |
| le **chargement** d'un modèle installé | les leviers A–D de `common/utils/hf_weights.py` (`cache_dir=`, `poids_locaux`, variable de la lib posée dans `settings.py`, `hf_cache_scope` déclaré) — seuls admis à télécharger au chargement, pour une ligne que la route ne sait pas installer (aucun emplacement déclaré : l'annonce `warn_if_weights_missing` le dit) | — |

> **Le besoin au moment d'une tâche n'est pas une dérive** (Fabien, 2026-10-16) : *« La dérive
> arrive si l'installation n'est pas complète. Mais il faut bien prévenir l'utilisateur. La tâche
> attendra jusqu'à ce que l'installation soit complètement faite, proprement et alignée sur la
> route. »* — d'où la ligne ci-dessus : installer par la route, prévenir, attendre.

- **Un manque de la route se comble DANS la route**, jamais à côté. Exemple du 2026-10-16 : le
  pilote `files` n'envoyait pas le jeton d'un dépôt du Hub à accès contrôlé — le jeton passe
  désormais d'`install_from_spec` au pilote, aux seules origines `huggingface`.
- **Ce qu'un pilote pose est vérifié contre l'empreinte la plus forte que sa SOURCE donne, quelle
  qu'elle soit** (Fabien, 2026-11-05 : « uniformité et universalité ») : épinglée pour `files` et
  `github`, publiée par le Hub pour `hf` (`verify_hf_snapshot`, que le levier B d'`hf_weights`
  emprunte aussi quand il télécharge), par l'API GitHub pour `yolo`, vérifiée par le démon pour
  `ollama` — et le résultat le DIT (`verified`, gardé au journal, dit par l'assistant). Un
  moteur qui lit un dépôt du Hub tel que la librairie le range (snapshot) s'installe donc par
  `hf`, comme les autres (Whisper depuis le 2026-11-05) ; la déclaration fichier par fichier
  (`files`) reste aux poids assemblés de plusieurs sources, publiés hors du Hub, ou lus dans une
  disposition FIXE (Coqui, docTR). Contrôle : `model_manager.tests.tests_install_fingerprints`.
- **Avant d'écrire « aucun mécanisme ne permet… »**, lire l'installeur
  (`model_manager/services/model_installer.py`, en-têtes des pilotes), `common/external_sources.py`
  et la checklist ci-dessous ; nommer la ligne qui fonde l'affirmation (§ VÉRIFIER LA ROUTE).
- **Seule exception : une demande EXPLICITE de Fabien**, citée dans le code et dans le commit.
- **Tenue par un contrôle** : `wama/common/tests/tests_install_route.py` relève par AST tout
  téléchargement de poids et tout `pip` hors de la route, dans `wama/`, `wama_lab/`, `wama_data/`
  — les appels nommés, et depuis le 2026-11-06 tout corps de réponse HTTP écrit dans un fichier
  (la forme par laquelle l'anonymizer tirait ses poids YOLO, `REMOVAL_LEDGER R221`).
  Trois listes DÉCLARÉES : `ROUTE`, `DATA` (corpus, tables de bancs, voix de référence, médias et
  pages importés par URL, audio du service de voix local — ni modèle ni librairie, chacune avec
  sa raison) et `DRIFT_BUDGET`, les dérives qui existaient le
  jour de la règle, qui **ne peut que descendre** — **VIDE depuis le 2026-10-18** : les 5 sites
  relevés sont portés (YOLOPv2 du cam_analyzer et l'AlexNet de LPIPS du banc : des lignes
  DÉCLARÉES que la route installe ; TripoSR : fichiers déclarés ; le chargement « fichier
  unique » de `memory_manager`, mort, retiré — `REMOVAL_LEDGER R148/R149`). Toute entrée y est
  désormais une dérive nouvelle.

## ⚠️ RÈGLE OBLIGATOIRE : AJOUT D'UN NOUVEAU MODÈLE AI

**Cette règle s'applique à TOUS les modèles téléchargés via HuggingFace Hub,
transformers, diffusers, ou tout autre système de modèles.**

### Checklist obligatoire (dans cet ordre) :

#### 1. `wama/settings.py` — Ajouter le path dédié
```python
MODEL_PATHS = {
    'diffusion': {
        ...
        'mon_modele': AI_MODELS_DIR / "models" / "diffusion" / "mon-modele",
    },
    # ou 'speech', 'vision', etc. selon le domaine
}
```

#### 2. `wama/<app>/utils/model_config.py` — Déclarer la constante DIR
```python
MON_MODELE_DIR = MODEL_PATHS.get('<domaine>', {}).get('mon_modele',
    settings.AI_MODELS_DIR / "models" / "<domaine>" / "mon-modele")
Path(MON_MODELE_DIR).mkdir(parents=True, exist_ok=True)
```

#### 3. Backend `wama/<app>/backends/<nom>_backend.py` — Pattern obligatoire
```python
def load(self, ...):
    cache_dir = str(MON_MODELE_DIR)  # récupérer depuis model_config

    from transformers import AutoModel  # ou diffusers, etc.

    model = AutoModel.from_pretrained(
        model_id,
        cache_dir=cache_dir,   # TOUJOURS passer cache_dir — c'est la SEULE chose à faire
        ...
    )
```

> 🔴 **NE JAMAIS MUTER `HF_HUB_CACHE` / `HUGGINGFACE_HUB_CACHE` / `HF_HOME` DANS UN BACKEND.**
> Ces variables sont posées **UNE FOIS au démarrage** (`settings.py`, vers le cache PARTAGÉ) —
> il n'y a rien à faire de plus, et surtout rien à écraser.
>
> **Cette règle imposait le contraire jusqu'au 2026-09-03, et c'est elle qui produisait le
> défaut.** `os.environ[...] = ...` est **global au processus** : il n'oriente pas seulement
> le modèle demandé, il emporte **tout ce que la lib télécharge ensuite** — les
> sous-dépendances comprises — dans le dossier de CE modèle.
>
> **Mesuré des deux côtés** (2026-09-03, `table-transformer`) : le modèle PRINCIPAL se résout
> par `cache_dir=`, la **sous-dépendance** (backbone timm) se résout par `HF_HUB_CACHE`. D'où
> `models--timm--resnet18` déposé dans le dossier de table-transformer, et une ligne de
> catalogue fantôme pour un simple backbone.
>
> **Dégâts constatés sur le disque** : **5** snapshots étrangers encore présents (`t5-large`
> dans audiogen, `t5-base` + `t5-large` dans musicgen, `Qwen2.5-1.5B` dans vibevoice,
> `resnet18` dans table-transformer — 8 au relevé brut, moins les 3 composants légitimes une
> fois DÉCLARÉS : pipeline pyannote et `hubert_base`) et des verrous orphelins
> qui datent les contaminations passées — **11 rien que dans `speech/kokoro`** (Qwen3-ASR,
> olmOCR, musicgen, pyannote ×4, t5 ×2). C'est ce que racontent déjà `wama/views.py:653`, le
> `--workers 1` **structurant** de `start_wama_prod.sh:283`, et la commande `dedup_models`,
> née comme « séquelle de la course `os.environ['HF_HUB_CACHE']` ».
>
> **⚠⚠ Deux backends mutent DÈS L'IMPORT** — `wan_video_backend.py:41` et
> `hunyuan_video_backend.py:38`, au niveau module : **importer le fichier suffit** à rediriger
> le cache de tout le process, et le dernier importé gagne. C'est la « course » qui justifie le
> `--workers 1` du service TTS. *Preuve vécue le 03/09 : le test qui vérifie le socle passait
> en isolé et échouait dans la suite, `HF_HUB_CACHE` pointant sur `diffusion/wan`.*
>
> **Contrôles qui tiennent cette règle** (elle ne repose plus sur la mémoire de personne) :
> `wama/common/tests/tests_hf_cache_routing.py` (budget de mutations, **ne peut que descendre**) et
> `manage.py check_model_layout` (aucun snapshot ÉTRANGER dans un dossier de famille).
>
> Le portage des sites restants suit le `ROADMAP §5b`.
>
> ✅ **État MESURÉ le 2026-09-14** (les trois paragraphes ci-dessus sont l'état du 03/09) :
> budget de mutations **0** (`tests_hf_cache_routing`, par AST) ; importer `wan_video_backend`
> et `hunyuan_video_backend` ne redirige plus le cache (même test, en sous-processus) ;
> `check_model_layout` : **aucun snapshot étranger**. ⚠ Soldé ≠ mort : les FAMILLES Wan et
> Hunyuan sont vivantes (FastWan 2.2 au catalogue, 23 Go ; HunyuanImage 2.1, 50 Go) — seules
> les classes VIDÉO `WanVideoBackend`/`HunyuanVideoBackend` sont déclarées `DEPRECATED`.
> → *Périmé dès le lendemain (constat ajouté le 2026-10-31, mesuré) : seule `HunyuanVideoBackend`
> reste `DEPRECATED` (`hunyuan_video_backend.py:132`) ; celui de `WanVideoBackend` est RETIRÉ
> depuis le 2026-09-15, la classe servant FastWan 2.2 (`wan_video_backend.py:170-172`).*
> → *Remesuré le 2026-11-03 : `check_model_layout` signalait **4** étrangers, et aucun n'était
> une contamination — le VAE de YuE2 et le parent MERT de SheetSage2, composants dont la
> déclaration avait été EFFACÉE par la synchro (`model_sync.merged_composition`, 10 lignes
> réparées depuis les manifestes de HEAD), et les deux Qwen3-ASR de `speech/qwen_asr`, faux
> positifs du nom de dossier (le contrôle lit désormais le catalogue,
> `model_locations.expected_snapshots`). Retour à **0**, et il voit aussi les `datasets--`
> déposés dans un dossier de modèle (trois retirés). Le trou restant était ailleurs : une lib
> qui tire un fichier par son NOM (les voix de Kokoro, au cache partagé) — aucun contrôle de
> disposition ne le voit, `tests_engines_read_declared_files` le tient par moteur.*

#### 4. `wama/<app>/utils/model_config.py` — Ajouter le modèle
```python
MON_APP_MODELS = {
    'mon-modele': {
        'model_id': 'mon-modele',
        'platform_ref': 'huggingface:org/model-name',
        'type': 'image|video|speech|...',
        'vram_gb': X,
        'description': '...',
    }
}
```
> La provenance se déclare par `platform_ref` (`<plateforme>:<identifiant>`, la même clé pour le
> Hub, GitHub, Ollama…) ; le moteur en tire le dépôt du Hub par `external_sources.hf_repo`. Cette
> ligne prescrivait `hf_id` jusqu'au 2026-10-27 — le même fait sous un second nom, et un troisième
> chez le transcriber et le reader (`hf_model_id`) : décision de Fabien, « ne garder que
> `platform_ref` ».

#### 5. `wama/model_manager/services/model_registry.py` — Mettre à jour la découverte
Ajouter le nouveau modèle dans la fonction `_discover_*_models()` correspondante.

---

### ❌ Ce qui est INTERDIT :
- **Muter `HF_HUB_CACHE` / `HUGGINGFACE_HUB_CACHE` / `HF_HOME` dans un backend** (cf. ci-dessus)
- Oublier de passer `cache_dir` à `from_pretrained()` — c'est ce qui range le modèle PRINCIPAL
- Ne pas ajouter le path dans `settings.py MODEL_PATHS`
- Créer un modèle sans l'enregistrer dans `model_registry.py`
- **Laisser une librairie tierce déposer ses poids dans le `$HOME` de l'utilisateur.**
  ⚠ Toutes les libs ne passent pas par HuggingFace, et **aucune garde HF ne les voit**. Mesuré
  le 2026-09-05 : **1,1 Go de poids DeepFace dormaient dans `$HOME/.deepface`** (age 514 Mo,
  gender 512 Mo, expression 5,7 Mo) — hors d'`AI-models`, hors catalogue, invisibles de toute
  page WAMA, et jamais comptés dans le disque des modèles.
  **Le réflexe** : quand une lib télécharge des poids, chercher **sa** variable d'aiguillage
  (`DEEPFACE_HOME`, `TTS_HOME`, `TORCH_HOME`…) et la poser **UNE FOIS dans
  `settings.py`** — jamais dans un backend, exactement comme le socle HF. Une variable propre à
  UNE lib n'a pas les effets de bord de `HF_HUB_CACHE` (qui, lui, emporte tout ce que le
  processus télécharge ensuite) : c'est le 4ᵉ idiome d'aiguillage légitime, à côté de
  `cache_dir=`, de `poids_locaux()` et de l'environnement d'un sous-processus.
  Tenu par `wama_lab/face_analyzer/tests.py::PoidsDeepFaceRangesTest`, et pour Coqui (`TTS_HOME`,
  sorti de `coqui_backend.load` le 2026-10-31, R193) par
  `wama/common/tests/tests_hf_cache_routing.py::CoquiWeightsHomeTest` — un processus sans Django
  (le service de voix) la pose dans son AMORCE, pas dans un backend.
  ✅ *Soldé le 2026-11-02 (`REMOVAL_LEDGER R204`, constat du 2026-10-31) : `AUDIOCRAFT_CACHE_DIR`, cité ici en
  exemple, était posé DANS le backend, à chaque chargement et par modèle. Une variable de processus
  ne servait pas deux familles (musicgen, audiogen) ; audiocraft acceptant un CHEMIN local, c'est le
  levier B qui la remplace (`hf_weights.poids_locaux` → `get_pretrained(<snapshot>)`), et la garde
  `tests_hf_cache_routing` compte désormais cette variable (`AudioCraftLocalWeightsTest`).*

> ⚠ « Laisser un modèle se télécharger dans `AI-models/cache/huggingface/` » figurait ici comme
> INTERDIT. **Retiré le 2026-09-03 : c'était faux pour les SOUS-DÉPENDANCES**, et cette
> confusion est ce qui justifiait la mutation d'environnement. La distinction est celle du
> `ROADMAP §5b` : le **modèle principal** est catégorisé (`cache_dir=`), ses **sous-dépendances
> partagées** (t5, bert, tokenizers, backbones timm…) vont au **cache partagé** — c'est leur
> place, pas une dérive.

### ✅ Règle mnémotechnique :
> **« Le modèle par `cache_dir=`, ses dépendances par le cache partagé — et rien dans l'env. »**
> `settings.py` (une fois, au démarrage) → `model_config.py` → `from_pretrained(cache_dir=…)`
>
> *L'ancienne formule « path d'abord, env vars ensuite, import après » est ABANDONNÉE : c'est
> elle qui prescrivait la mutation. Elle se disait déjà transitoire — elle a surtout survécu à
> plusieurs passes de nettoyage, parce qu'on nettoyait le symptôme sans retirer la consigne.*

---

## ⚠️ CONVENTIONS UI & ARCHITECTURE — TOUTES LES APPLICATIONS

> **Document de référence complet : [`docs/construction/architecture/WAMA_APP_CONVENTIONS.md`](docs/construction/architecture/WAMA_APP_CONVENTIONS.md)**
> Ce fichier contient les conventions détaillées, les patterns de code, la checklist
> de création d'app, et la table de conformité par application.
> **Le lire avant de créer ou modifier une application.**

### Résumé des règles critiques

**Boutons d'action — ordre obligatoire :**
`[⚙ Paramètres]  [▶ Start/Restart]  [⬇ Télécharger]  [⧉ Dupliquer]  [🗑 Supprimer]`

**Composants obligatoires de chaque file d'attente :**

| Composant | Implémentation |
|-----------|---------------|
| Bouton Paramètres (pos.1) | Modale avec tous les paramètres de l'item |
| Bouton Dupliquer (pos.4) | `duplicate_instance()` de `wama/common/utils/queue_duplication.py` |
| Bouton Supprimer (pos.5) | vue `delete()` + `release_card_files()` — la card part, ses fichiers sont LIBÉRÉS et l'utilisateur prévenu (`common/services/released_files.py`) |
| Bouton Démarrer individuel | sauf si traitement automatique au dépôt |
| Bouton "Démarrer tout" | vue `start_all()` |
| Bouton "Tout effacer" | vue `clear_all()` |
| Téléchargement résultat | vue `download()` |
| Barre de progression | `%` + statut + ETA (individuel, batch, queue) |
| Aperçu du résultat | Texte tronqué ou miniature, clic pour développer |
| Drag & drop zone | Toutes les apps acceptant des fichiers |

**❌ Non-conformités connues à corriger — SOURCE LIVE = `/apps/` (`get_conformity_summary()`),
ne plus recopier de listes figées ici (elles dérivent — la ligne « Composer : Dupliquer/Download All
manquants » était périmée, les deux existent, vérifié 2026-07-03).**

> ⚠ Depuis 2026-07-25 la grille est **MESURÉE** : `python manage.py check_app_conformity`
> (**96 critères** couvrant les 8 facettes — F1:4 F2:12 F3:21 F4:10 F5:36 F6:6 F7:5 F8:2, **relevé
> le 2026-09-18 depuis `logs/conformity_report.json`** ; elle valait 40 critères le 2026-07-30 —
> F1–F5 seules — puis 72, puis 82 au 26/08, 87 au 03/09, 89 au 07/09 ; les 4 du 03/09 mesurent la
> CHAÎNE DE GÉNÉRATION côté app : `backend_routes`, `task_skeleton`, `detail_spec`, `triad_specs` ;
> les 2 du 07/09 sont `result_tabs` (F3, R18) et `import_front` (F2, adoption de `WamaImport`) —
> par analyse du code réel, `common/services/conformity_checker.py`) écrit
> `logs/conformity_report.json` qui **écrase les booléens déclarés** de `_conv(...)`. Ne plus
> éditer ces booléens à la main pour les critères mesurés ; re-lancer la commande après un palier
> de portage (skill `/conformite`).
> ⚠ **Compté dans le code le 2026-10-31 : 113 critères** — F1:4 F2:12 F3:24 F4:11 F5:49 F6:6
> F7:5 F8:2 (les entrées `Criterion('<clé>', 'F<n>', …` de la liste `CRITERIA`,
> `conformity_checker.py:2430-2834`, comptées par facette). `result_tabs` n'en fait plus partie
> (retiré le 2026-10-13, `conformity_checker.py:2556`). La chaîne datée ci-dessous (96 → 100
> critères) est historique ; le nombre vivant est `len(CRITERIA)`, à ne plus recopier ici.
> ⚠ **Ce paragraphe annonçait 89 critères et « 72–88 » jusqu'au 2026-09-18** — périmé, corrigé à la
> mesure lors d'une revérification de session. Les 7 critères gagnés depuis le 07/09 sont en **F3
> (+2)** et **F5 (+5)** ; ils ne sont pas nommés ici, faute d'avoir la liste du 07/09 sous la main
> — inventer les noms aurait été une précision fausse. *Un chiffre daté qu'on ne remesure pas
> devient un constat faux, et il se cite avec l'assurance de celui qui a lu la doc.*
> Le dénominateur varie par app (**80–95**, mesuré 2026-09-18 : converter 80, anonymizer et imager
> 95) : un critère peut être **non applicable** (état `None`) et sortir du calcul — ex. le F4
> enveloppé `_f4` pour le converter (ffmpeg/pandoc, aucun modèle IA — mais
> `backend_routes`/`task_skeleton`, hors enveloppe, s'y appliquent : c'est le pilote).
> ⚠ Mesuré le 18/09 : **aucun critère n'est non applicable aujourd'hui**, converter compris
> (80/80). Le mécanisme `None` existe toujours — ce relevé dit seulement que rien ne l'emprunte à
> cette date. **Total mesuré : 863/906.**
> ⚠ **97 critères au 2026-09-20** (+1 en F4, `quality_intent` : le curseur rapide/qualité
> déclaré au schéma ET passé dans l'appel de la brique — chantier C) : **846/913**, converter /
> describer / enhancer non applicables sur ce critère (rien à arbitrer automatiquement). C'est le
> premier critère qui distingue « appelle la brique » de « lui passe l'intention » ; `select_model`
> seul rendait vert imager, composer, reader et transcriber sans qu'aucun ne la passe.
> ⚠ **Remesuré le 2026-09-21 : 856/916** — `quality_intent` VRAI pour 8 apps (converter, imager,
> composer et enhancer ralliés dans la journée), FAUX pour transcriber, non applicable au seul
> describer ; enhancer 98 % (90/92) après son portage (ROUTES, squelette, modales au cycle commun).
> ⚠ **98 critères au 2026-09-22 : 865/926** — `card_refresh_common` passé VRAI 10/10 (portage du
> matin), et +1 en F5, `batch_read_common` (les éléments d'un lot lus par la brique
> `batch_elements`, ordre des lignes garanti) : rouge 10/10 le jour de son écriture — c'est le
> reste de portage des vues de lot, écrites à la main dans chaque app (`ROUTE §11 #36`).
> Puis **99 critères : 865/936** — +1 en F5, `batch_views_common` (les six vues de lot par la
> fabrique commune `make_batch_views`, livrée le soir même et consommée par le générateur) :
> rouge 10/10 tant que les apps réelles gardent leurs `def batch_*` à la main.
> ⚠ **Remesuré le 2026-09-23 : 876/935** — les dix apps sont sur `make_batch_views` ;
> `batch_read_common` VRAI 9/10 et NON APPLICABLE à l'avatarizer (plus aucune lecture de lot
> dans ses vues : tout passe par la fabrique — d'où 935 et non 936), `batch_views_common` VRAI
> pour synthesizer et avatarizer,
> PARTIEL pour les huit autres par une vue restée locale et ASSUMÉE (`batch_download`
> multi-format §9.10, ou `batch_update` à logique propre) — un partiel n'est plus un reste de
> portage, c'est une spécificité déclarée (`ROUTE §11 #36`).
> ⚠ **Remesuré le 2026-09-24 : 882/933** — `settings_modal_cycle` 9/10 (reader, synthesizer,
> composer, describer, avatarizer, converter ralliés ; reste transcriber) et `recursive_import`
> NON APPLICABLE aux cards en mode ATTACHE (`depot_cree=False` : avatarizer, imager, comme le
> composer par ses `input_types`) — suivre l'ancien partiel à la lettre faisait passer le geste
> `avatarizer.folder_import` de SKIP à ÉCHEC sur une affordance MORTE (933 et non 935).
> ⚠ **100 critères le soir du 2026-09-24 : 889/943** — +1 en F5, `settings_route` (la route de
> réglages d'un élément suit `WAMA_APP_CONVENTIONS §3.1`, `settings/<int:pk>/` nommée
> `update_settings`) : VRAI pour 7 apps, PARTIEL pour l'imager (chemin `save/` déclaré, sa
> route de lecture occupe `settings/<id>/`), FAUX pour transcriber et anonymizer — écarts
> DÉCLARÉS avec leur raison dans `tests_endpoints.ItemEditRouteConventionTest`.
> ⚠ **Remesuré le 2026-09-26 : 892/943** — `settings_route` VRAI pour **8 apps** (le transcriber
> s'est aligné, `7a9a4dbb`, et a retiré son exemption du test — la garde « exemption devenue
> inutile » a joué), reste l'anonymizer (FAUX) et l'imager (PARTIEL) ; `settings_modal_cycle`
> **10/10**.
> ⚠ **Remesuré le 2026-10-02 : 910/939** (100 critères) — `batch_views_common` **VRAI 10/10** :
> les vues de lot « restées locales et ASSUMÉES » de la note du 23/09 n'étaient pas des
> spécificités (décision de Fabien). Le ZIP multi-format lit les formats déclarés et le rendu
> enregistré ; les réglages de lot appellent la fonction de réglage de l'app, celle de sa route
> d'élément (`make_batch_views(apply_settings=…)`, `ROUTE §11 #36`). ⚠ Le synthesizer était
> compté VRAI avec une vue locale nommée `batch_update_settings`, que le motif ne voyait pas —
> *un critère par motif laisse passer les graphies qu'il ne connaît pas*. `release_card_file`
> (ex-`safe_delete`) VRAI 10/10 ; `task_skeleton` VRAI pour 6 apps (composer rallié) ; converter
> et describer à 100 %.
> Puis **912/939** le soir : `model_caps_ui` VRAI pour les 8 apps à sélecteur de moteur — le
> critère ne reconnaissait que `WamaModelCaps` appelé à la main et tenait pour ROUGE l'imager,
> borné par `cap_from` (la forme déclarative, la cible) depuis le 23/09 ; le composer y déclare
> sa durée (`INPUT_MODEL_MATCHING §7`). *Un critère en retard d'un mécanisme fait porter une
> app vers l'ancienne forme pour le verdir.*
> ⚠ **Remesuré le 2026-10-03 : 917/939** — `detail_spec` VRAI pour 9 apps : cinq adapters code
> (anonymizer, avatarizer, composer, synthesizer, transcriber) ne faisaient que nommer des
> champs ; la spec a gagné quatre formes génériques et les remplace (`INSPECTOR_DETAIL_FIELDS
> §Le langage de la spec`). Reste l'imager, en adapter code DÉCLARÉ (collection de résultats,
> schéma par élément).
> ↳ *(relevé du 2026-12-26 : 115 critères (F5:50, F6:7) ; rapport du 25/12, 1075/1082, restent
> avatarizer, describer, imager et synthesizer. Nombre vivant : `len(CRITERIA)`.)*
- ⚠ **Les chiffres d'adoption ne se recopient PAS ici** — la ligne qui vivait à cette place
  (« import dossier récursif non implémenté : `recursive_import` 0/10 ») était FAUSSE au 28/08 :
  le rapport mesuré dit **9/10** (composer non applicable), `url_ingest` **10/10**,
  `filemanager_import` **10/10**. Elle datait d'avant la brique commune et n'a jamais suivi.
  La source vivante est `logs/conformity_report.json` / `/apps/` — et un vert d'ADOPTION ne dit
  toujours rien du FONCTIONNEMENT : `filemanager_import` était vert **10/10** pendant que le menu
  « Envoyer vers… » proposait trois apps que le serveur refusait (`WAMA_VERIFICATION §Geste 14`).
- Checklist de fin d'app : `docs/construction/architecture/TRANSCRIBER_REFERENCE_AUDIT.md §6` (le compte vit là-bas — « 18 points » recopié ici était devenu faux, 19 lignes mesurées le 27/08)

**✅ Vérifier systématiquement** à chaque création d'une nouvelle application.

### Démarrage d'une tâche (anti-race-condition) — par la fabrique, jamais à la main

Le motif (verrou `select_for_update`, refus d'un élément déjà en cours, révocation de l'ancienne
tâche, « en cours » posé avant l'envoi, `task_id` retenu) vit UNE fois : `begin_processing`
(`common/utils/process_control.py`), appelé par les fabriques de vues — ▶ d'un élément,
« tout lancer », « tout effacer » par `common/utils/item_views.make_item_views` (2026-10-29,
`ROUTE §11 #39`), ▶ de lot par `make_batch_views`, ▶ d'un process par `make_process_start_view`.
Usage : `WAMA_APP_CONVENTIONS.md §3.2`. Ce paragraphe recopiait le motif complet, à écrire dans
chaque app : il y en avait trente copies, et l'outil `start_<app>` de l'assistant avait la sienne.

---

## Collaboration wama-dev-ai (agent Ollama local)

wama-dev-ai est un agent de développement local (`localhost:11434`) avec accès direct
au codebase WAMA. Il travaille en complément de Claude (Anthropic).

### Principe : Claude réfléchit, wama-dev-ai exécute, l'humain valide.

### Quand déléguer à wama-dev-ai (règle scopée — PAS de délégation systématique)

> **Ne PAS déléguer les requêtes simples.** Pour un lookup exact/rapide, les outils natifs de Claude
> (Grep/Read/Glob) sont **déterministes, instantanés, zéro-GPU, sans hallucination** — strictement
> meilleurs. Déléguer un « trouve X » à un modèle Ollama (chargement VRAM + boucle multi-tours) est
> plus lent, plus coûteux et faillible.

**Déléguer à wama-dev-ai (de préférence en tâche de fond) UNIQUEMENT quand :**
- la tâche est **read-only** ET **volumineuse** (audit multi-fichiers, exploration sémantique large) ;
- l'offload **préserve le contexte/quota** de la session principale (le vrai gain) ;
- un modèle stable est disponible (sur cet hôte 24 Go partagé : **`gemma4:e4b` non-thinking** est le
  choix fiable ; `qwen3-coder:30b` — jugé trop lourd pour l'agentique — a été RETIRÉ du parc le
  2026-08-26 avec 4 autres, cf. `docs/construction/suivi/REMOVAL_LEDGER.md` ; voir `wama-dev-ai/run_audit.py`).

**Toujours :** tâches **étroites et ciblées** (les tâches larges le font dériver) ; **valider** la
sortie (hallucination possible) ; **jamais d'auto-application**. Règle **suggérée, pas obligatoire**
tant que la fiabilité n'est pas éprouvée sur plus de runs.

### Phase 1 (actuelle) — Audit read-only

**wama-dev-ai PEUT :**
- Lire le codebase (tous les fichiers)
- Effectuer des recherches sémantiques (RAG + embeddings)
- Écrire des rapports dans `wama-dev-ai/outputs/`
- Appeler l'API WAMA en lecture seule (Phase 2 prochainement)

**wama-dev-ai NE PEUT PAS :**
- Écrire ou modifier des fichiers de production
- Faire des commits git
- Appliquer des changements sans validation humaine

> 🔓 **Levée ciblée, décision de Fabien le 2026-09-29 — l'INTÉGRATION DE MODÈLES, et elle
> seule.** *« Il faut lever la règle. On va devoir progressivement s'appuyer sur le cœur IA de
> WAMA pour les tâches courantes, mais il ne faut pas se précipiter. »* Le geste **Valider** du
> model manager (section « Propositions à valider ») APPLIQUE ce qu'un rôle a proposé : un
> manifeste `model` (projeté au catalogue, `common/manifests/proposals.py`) et un **backend**
> (écrit dans `wama/common/backends/`, `common/services/backend_proposals.py`). Ce qui reste :
> un HUMAIN décide — un **administrateur** seul depuis le 2026-10-20 (*« les devs proposent, les
> admins valident, les utilisateurs utilisent »*, `ROADMAP §29` décision b ; un développeur voit
> la file sans pouvoir la trancher) —, les contrôles sont REFAITS à l'écriture, aucun module
> existant n'est écrasé, **rien n'est commité**. Hors de ce périmètre (apps média, code d'app,
> glu `codegen`), la règle ci-dessus vaut entière. Chaîne et trous : `PROSPECTION_PIPELINE.md
> §Session du 2026-09-29`.

> 🔓 **Seconde levée, PROGRESSIVE — décision de Fabien le 2026-10-15** : *« La règle tenait tant
> que je n'avais pas branché des modèles souverains. Avec ILaaS qwen3.8, on peut commencer à la
> lever progressivement. »* Le rôle **`task`** (`wama-dev-ai/run_task.py`, surface de
> développement `dev_run_role(role="task")`, donc aussi l'assistant et Discord) prend une tâche de
> DÉVELOPPEMENT en clair, bornée à des fichiers NOMMÉS — l'autre voie, à côté des rôles de
> génération et d'intégration, qu'on ne mélange pas :
> 1. **lecture seule** : une réponse dont chaque affirmation cite sa ligne (citations contrôlées) ;
> 2. **petits ajustements** (`write=true`) : des édits PROPOSÉS, contrôlés (`old` unique, fichier
>    qui se compile ou se parse, diff) ; jamais une migration, `staticfiles/`, un secret, un venv.
>
> **Appliquer reste un geste du superviseur** (`run_task.py --apply <sortie>`, contrôles refaits sur
> le fichier du moment) : la surface ne l'expose pas. Rien n'est commité par le rôle. Chaque palier
> suivant (plus de fichiers, application directe, commit) est une DÉCISION, pas une dérive.
> → **Palier franchi le 2026-12-25 par décision de Fabien** (*« les propositions de révision de code en
> dev dans wama, que j'aimerais que l'on débloque […] tenter le debug et le dev léger depuis
> l'assistant sans passer par Claude »*) : un ADMINISTRATEUR applique une proposition du rôle `task`
> depuis la supervision ou l'assistant, après son « oui » (`dev_tools.decide_task_output`, qui lance
> `run_task.py --apply` lui-même : mêmes contrôles refaits). L'assistant mène la boucle — lire le
> code, proposer, appliquer après accord, lancer les tests ciblés (`dev_run_operation`) — et la
> consigne le dit (`prompt_skills/assistant-dev.md`). Le commit reste humain.
> → **Par PALIERS depuis le 2026-12-26 (décision de Fabien)** : *« commencer par ne permettre du dev depuis
> l'assistant qu'en bac à sable, diagnostique + debug, dev prévu dans la route (app, lib, models) […] Pas
> du dev profond de WAMA […] Pour git, l'assistant ne sait que consulter […] Pas de relecture systématique
> de Claude »*, puis *« permettre le débug par wama […] sur proposition et après explications »*. Palier 1 :
> une ZONE par fichier (`common/services/dev_write_rules.py`) — généré, route (ce qu'un rôle écrit :
> manifestes, backends) et dev profond (gardes, harnais, doctrine) refusés ; jumelle du bac à sable et
> correctif écrits après l'explication et le « oui » ; chaque modification de code vient avec son test, lancé
> après l'application, et s'annule (`dev_undo_task`) ; Claude relit à la demande seulement ; git en lecture
> pour l'assistant et pour Claude Code lancé par WAMA (`WAMA_HARNESS §9`).
>
> Même jour, même décision : le **manifeste `app` de départ** d'une app nouvelle n'est plus
> « écrit à la main » (`ROUTE §10.5`) — le rôle **`app`** le PROPOSE, la chaîne **`repo_app`**
> mène un dépôt jusqu'à l'app née au bac à sable ; valider la librairie, juger l'app et la
> promouvoir restent humains.

### Format des rapports
Voir `wama-dev-ai/README.md` §Format des sorties — objet plat `{status, role, **payload}`, statut
toujours `PENDING_HUMAN_VALIDATION` (l'ex-`AUDIT_FORMAT.md`, jamais conforme au code, est archivé).

### Lecture des rapports par Claude
Au début de chaque session collaborative, lire les rapports récents dans `wama-dev-ai/outputs/`.
~~Le champ `claude_review_notes` contient les questions spécifiques à analyser.~~ *(Constat
corrigé le 2026-10-31, mesuré : ce champ n'existe que dans le format archivé
`docs/construction/archive/WAMA_DEV_AI_AUDIT_FORMAT.md:50` ; une sortie réelle est l'objet plat
`{'status': 'PENDING_HUMAN_VALIDATION', 'role': role, **payload}` (`wama-dev-ai/role_utils.py:1186`)
— lire le `payload` du rôle.)*

### Sélection de modèles — wama-dev-ai vs WAMA

> ⚠ **Corrigé le 2026-10-13 sur mesure** — ce paragraphe disait « exposer `config.py` via MCP »
> et « garder les deux systèmes découplés jusqu'à Phase 4 ». Le sens a été tranché par Fabien le
> 15/09 (`ROADMAP §8d` : c'est wama-dev-ai qui ADOPTE la brique commune, MCP = outils) et
> confirmé le 13/10 : *« automatiser au maximum à partir du model manager et des registres pour
> ne pas créer de chemin parallèle »*.

- **Les rôles** (« six » le 13/10 ; neuf entrées de `wama/common/services/dev_tools.py::ROLES`
  au 2026-10-31 — la liste vivante est là, pas ici) tirent leur modèle par le sélecteur commun (`select_model`, niveau
  développement), et depuis le 13/10 la surface de développement le tire POUR LE COMPTE qui les
  lance (local ou distant selon son profil) ; la VRAM passe par le gouverneur
  (`role_utils.local_llm_guard`). Détail : `docs/construction/ia/WAMA_LLM.md` §« 2026-10-13 ».
- **Reste parallèle** : `config.py` (`MODELS`, chaînes de repli, `WORKFLOWS`), lu par l'agent
  interactif `cli.py` et par l'audit — à retirer APRÈS avoir porté au catalogue ce que ses chaînes
  résument de MESURÉ. Une étape de workflow DÉCLARE ce que la tâche exige ; elle ne nomme jamais
  un modèle.

---

## Architecture WAMA — Points clés

- **Django** + **Celery** (Redis) pour les tâches async
- **Modèles AI** : `AI-models/` à la racine du projet, organisé par `models/<domaine>/<famille>/`
- **Cache HuggingFace PARTAGÉ** : `AI-models/cache/huggingface/` — place des sous-dépendances
  (t5, tokenizers, backbones…), le modèle principal allant dans son dossier de famille par
  `cache_dir=` (corrigé le 2026-10-31 : la ligne disait « fallback uniquement », contre la règle
  « Le modèle par `cache_dir=`, ses dépendances par le cache partagé » plus haut ;
  `settings.py:208-209` `MODEL_PATHS['cache']['huggingface']`)
- **Static files** : dupliquer `wama/<app>/static/` → `staticfiles/<app>/` pour les fichiers JS/CSS modifiés
- **Gestion centralisée** : `wama/model_manager/` + `model_registry.py` pour la découverte

## Modèles imager actifs (RTX 4090 24GB)

Tirés de `imager/utils/model_config.py` ; la VRAM déclarée est une SOMME de composants, pas le jeu de
travail en déchargement.

<!-- WAMA:FAITS(imager_models) — généré par « python manage.py doc_facts », ne pas éditer -->
| Modèle | Produit | VRAM déclarée | Provenance |
|---|---|---|---|
| flux-1-dev | image | 24 Go | `huggingface:black-forest-labs/FLUX.1-dev` |
| flux-lora-logo-design | image | 24 Go | `huggingface:Shakker-Labs/FLUX.1-dev-LoRA-Logo-Design` |
| flux2-klein-4b | image | 13 Go | `huggingface:black-forest-labs/FLUX.2-klein-4B` |
| hunyuan-image-2.1 | image | 16 Go | `huggingface:hunyuanvideo-community/HunyuanImage-2.1-Diffusers` |
| qwen-image-2 | image | 38 Go | `huggingface:Qwen/Qwen-Image-2512` |
| qwen-image-edit | image | 38 Go | `huggingface:Qwen/Qwen-Image-Edit-2511` |
| stable-diffusion-v1-5 | image | 4 Go | `huggingface:stable-diffusion-v1-5/stable-diffusion-v1-5` |
| stable-diffusion-xl | image | 10 Go | `huggingface:stabilityai/stable-diffusion-xl-base-1.0` |
| cogvideox-5b-i2v | video | 21 Go | `huggingface:THUDM/CogVideoX-5b-I2V` |
| fastwan-2.2-ti2v-5b | video | 23 Go | `huggingface:FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers` |
| ltx-video-13b-0.9.8-distilled | video | 14 Go | `huggingface:Lightricks/LTX-Video-0.9.8-13B-distilled` |
| ltx-video-13b-0.9.8-distilled-fp8 | video | 8 Go | `huggingface:Lightricks/LTX-Video-0.9.8-13B-distilled` |
| mochi-1-preview | video | 22 Go | `huggingface:genmo/mochi-1-preview` |
<!-- /WAMA:FAITS(imager_models) -->

- `cogvideox-5b-i2v` : ~11 Go de jeu de travail en déchargement.
- `fastwan-2.2-ti2v-5b` : texte → vidéo ET image → vidéo depuis le 2026-09-16, DMD 3 pas, déchargement CPU ;
  ⏳ reste une génération validée sur la carte.
- `flux-lora-logo-design` : guidance 3.5, 24 pas, 768×768 au plus.

### Supprimés (obsolètes/redondants)
- OpenJourney v4 (obsolète 2022)
- Realistic Vision V5 (redondant avec Hunyuan)
- CogVideoX 2B (8fps saccadé)
- HunyuanVideo 1.5 (redondant avec Mochi)
- Wan 2.2 (remplacé par CogVideoX 5B I2V)
- logo-redmond-v2 (SDXL 2023, obsolète)
- amazing-logos-v2 (SD 1.5 2023, obsolète)
- stable-diffusion-2-1, dreamshaper-8, anything-v5 (retirés le 2026-07-28, `imager/utils/model_config.py:434`)
