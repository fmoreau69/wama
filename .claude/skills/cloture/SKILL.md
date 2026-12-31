---
name: cloture
description: Rituel de FIN de session WAMA — miroir de /reprise. Balayage « rien laissé de côté », contrôles mécaniques si les registres ont bougé, handoff §REPRISE avec point d'entrée 🔚, mémoire persistante, liste explicite des pendings. Utiliser quand l'utilisateur dit « on clôt la session », « consigne tout », « fermeture », ou avant de repartir à neuf.
---

# /cloture — Rituel de fin de session WAMA

Objectif : qu'une session se ferme comme /reprise l'ouvre — depuis l'état RÉEL, sans rien
perdre. La question à laquelle tout répond : *« si la prochaine session démarre à froid,
retrouve-t-elle TOUT ? »*

> 🔴 **On ne clôt pas un travail inachevé** (`AGENTS.md` § UNE DEMANDE SE TERMINE, 2026-12-30, sans condition). Ce que ce
> rituel retrouve — promesse à moitié tenue, limite, garde manquante, rouge à soi — se FAIT avant de clore ; ce qui demande
> un choix devient une question à Fabien. « Pendings » n'y désigne plus que ses gestes à lui (relancer WAMA) et les questions
> posées ; un handoff décrit l'état, il ne lègue pas une liste.

## 0. Périmètre multi-instances (avant tout)
- `git status` : identifier ce qui est à TOI vs à l'autre instance (voir partition du handoff).
  Ne JAMAIS commiter les fichiers de l'autre ; si un commit de l'autre a absorbé ta
  consignation partagée (PROJECT_STATUS), vérifier qu'elle est dans HEAD (`git show HEAD:…`).
- ⚠⚠ **LA RÈGLE DES CHEMINS EXPLICITES NE PROTÈGE PAS D'UN FICHIER CO-ÉDITÉ.**
  `git commit <chemin>` prend l'état **COMPLET** du fichier dans l'arbre, pas seulement tes
  modifications — `docs/construction/suivi/PROJECT_STATUS.md`, `docs/construction/mondes/WAMA_DATA_WORLD.md`, `MEMORY.md` sont co-écrits en
  permanence. **Seule discipline qui tienne : relire `git diff <fichier>` JUSTE AVANT de
  commiter, et vérifier que tout ce qu'on y voit est de soi.** Un `git status` dit que le
  fichier est modifié, **pas PAR QUI**.
  Si le diff contient du travail d'autrui : soit on l'annonce **dans le message**, soit on
  attend — jamais en silence. (Vécu 23/08 : 2 lignes emportées. Vécu 26/08 : 14 lignes
  emportées dans `mecanismes.py`, découvertes APRÈS le commit.)
  ✅ **Ou l'on ne commite que SES hunks : `/commit-partiel`** (né le 2026-09-19 après cinq
  résolutions en une session) — index construit hunk par hunk, vérifié, puis commité.
- 🔴 **UN RESTE EST VIEUX, UN WIP EST CHAUD — le critère est la DATE, pas l'apparence du
  `git status`** (ajouté le 2026-09-12). Cas vécu : demande de « remettre l'arbre au propre,
  toutes les autres instances ont commité ». Le `git status` montrait 11 fichiers modifiés, tous
  d'allure identique. **Les mtime les ont séparés en deux populations** : trois dataient de 3 à
  5 jours (des restes orphelins, personne ne revenait les chercher) et **huit avaient 17 minutes**
  — un chantier EN COURS, `AGENTS.md` et `common/views.py` compris.
  Les commiter aurait été le balayage d'index que la règle des chemins explicites interdit, *au
  moment même où l'on croit rendre service*.
  ✅ **Le geste** : `date -r <fichier>` sur chaque ligne du `git status` AVANT de décider ; ne
  toucher que ce qui est nettement antérieur à la session, et **vérifier après coup que la 1ʳᵉ
  colonne du `git status` est restée à espace** sur les fichiers d'autrui (rien passé dans
  l'index par le geste). Et si un reste orphelin est un fichier NON SUIVI, vérifier qu'il
  DEVRAIT l'être (ses jumeaux le sont-ils ?) avant de le versionner — un artefact de passage et
  un trou de versionnement ont la même tête dans un `git status`.

## 1. Palier final
- Dérouler `/palier` sur le travail restant : validations empiriques, consignation dans les
  docs de référence, commits par chemins explicites. Rien ne doit rester en working tree
  DANS TON périmètre.
- 🔴 **« Rien ne reste » se MESURE, après le DERNIER commit** (repris de `/reverif §4`, que ce
  skill disait inclure sans le faire — ajouté le 2026-10-16) : `git show --stat HEAD` = mes seuls
  fichiers ; aucune ligne d'attribution ; et le diff de l'arbre contre HEAD ne porte plus AUCUNE
  de mes lignes — `git diff -U0 HEAD | grep '^+' | grep -E "<mes symboles>|<mon R<n>>|<l'ancre
  de mon bloc>"` doit être vide. Le `git status`, lui, liste les fichiers modifiés par d'autres
  sans dire si les miens y sont encore : c'est cette mesure qui répond à « commite ce qui
  t'appartient ».
- 🔴 **Et mes lignes des JOURS PASSÉS ? Le motif ci-dessus ne cherche que les symboles dont on se souvient** (vécu le
  2026-12-04). Une correction écrite le 24/11, documentée « corrigé », servie depuis dix jours, n'avait jamais été
  commitée : perdue parmi une centaine de fichiers modifiés par d'autres, et ses symboles oubliés de tous. ✅ Sur une
  session longue, confronter CHAQUE ligne ajoutée de `git diff -U0 HEAD` (et des fichiers non suivis) à ce que la
  transcription de la session a réellement ÉCRIT (`~/.claude/projects/<projet>/<session>.jsonl`, blocs `tool_use` :
  `new_string`, `content`, `command`), et aux autres transcriptions pour écarter les lignes banales (imports). Un
  script de trente lignes, une minute : 103 fichiers, un seul morceau à moi.
- 🔴 **Un sha se cite depuis une sortie LUE, jamais de mémoire** (vécu le 2026-10-27) : le contrôle
  `git show --stat --format='%h' HEAD | tail -5` avait COUPÉ la ligne du sha ; j'ai annoncé à
  Fabien un sha qui n'existait pas, rattrapé à la clôture suivante seulement. ✅ Le relire à part,
  `git log -1 --format=%h`, avant de l'écrire dans un message ou un handoff.
- 🔴 **Relire HEAD APRÈS le dernier geste, pas seulement après SON commit** (vécu le 2026-11-10).
  Trois minutes après mon commit, une autre session a commité un `PROJECT_STATUS` construit sur une
  version antérieure : mon bloc a disparu de HEAD, sans qu'aucun contrôle de mon commit ne puisse le
  voir, et `git log -1` rendait SON sha. ✅ À la toute fin, compter l'ancre du bloc dans
  `git show HEAD:<fichier>` écrit dans un fichier, et retrouver son sha par le message
  (`git log --grep`). Un bloc retiré se rétablit par un commit neuf sur HEAD, sans réécrire celui d'autrui.

## 2. Contrôles mécaniques

> Ces contrôles, plus une passe d'ALIGNEMENT (route, mondes, un seul chemin, schéma-driven), se jouent aussi
> EN COURS de session, sans handoff : `/reverif` (2026-10-12) — il renvoie ici, il ne recopie pas.

### 2a. 🔴 LES TESTS DE TON PÉRIMÈTRE — inconditionnel, jamais « si la session l'a rendu nécessaire »

> **Aucune régression admise — on ne perd rien, on ne casse rien** (Fabien, 2026-11-25) : le
> critère et ses trois preuves (code, données, comportement) vivent dans `/reverif §2`, qu'on
> applique ici tel quel.

```bash
python manage.py test <tes modules>      # ciblé, quelques secondes
```

> **Pourquoi c'est en tête et non dans la liste conditionnelle** : `/reprise` a dû ajouter la
> suite complète le 2026-08-25 après qu'un test soit resté **rouge deux jours** sans qu'aucun
> rituel ne puisse le voir. Une clôture qui ne lance rien referme exactement le même trou, par
> l'autre bout — on peut fermer une session sur du rouge et le léguer.
>
> 🔴🔴 **ET SI UNE SECTION SUIVANTE MODIFIE DU CODE, REVENIR ICI.** Vécu le 2026-09-07 : les
> tests ont été lancés au §2a (665 OK), puis le §2c a fait resserrer un seuil
> (`CIBLES_ASSUMEES` 1 → 0, geste que ce skill PRESCRIT au §4) — **et ce changement cassait
> deux tests**, découverts par une AUTRE instance qui les réparait pendant que je rédigeais le
> handoff. La clôture attestait « 665 OK » sur un état qui n'existait plus.
> *Un chiffre de tests ne vaut que pour l'arbre au moment où il a été mesuré ; toute écriture
> postérieure le périme.* Le §2c (seuils), le §3 (correctifs de balayage) et le §5 (fiches
> mémoire, si du code y est touché) sont concernés — **relancer le ciblé après la DERNIÈRE
> écriture**, pas après la première.
>
> ⚠ **Les modules ciblés se TROUVENT, ils ne se devinent pas** (vécu deux fois le 2026-10-14 :
> `tests_resource_governor` n'existe pas, les gardes du gouverneur vivent dans
> `tests_vram_governance`, `tests_vram_ledger`, `tests_process_governance`…). Un module inventé
> sort en `ImportError` compté dans `errors=` : il pollue le chiffre et ne teste rien. Partir des
> SYMBOLES livrés : `grep -rl "<symbole>" --include="tests*.py" wama wama_lab wama_data`
> (⚠ sans `--` devant le motif : il fait lire `--include` comme un chemin).
> Récidive le 2026-11-10 (`tests_mecanismes`, ajouté de mémoire à une liste de modules : 1 erreur
> sur 1785 tests). ✅ Avant d'envoyer une liste de modules : `ls` de chaque fichier nommé.
> 🔴 **Un livrable qui agit sur TOUT un geste (un signal `post_delete`, une règle du retrait) ne se cherche pas par
> son symbole** (vécu le 2026-12-27) : aucun test ne nommait `follow_deletions`, et cinq gardes d'orphelins étaient
> rouges ou passaient à VIDE dans des modules jamais joués. ✅ Greper le GESTE (`.delete()`, le nom du geste), puis
> `comm -13` contre les modules déjà vus dans les journaux de la session.
>
> 🔴 **Un commit qui touche `wama/<app>/` se joue sur la suite ENTIÈRE de l'app** (`manage.py test wama.<app>`, vécu le 2026-12-28) : une
> règle de durée changée dans `transcriber/workers.py`, jouée sur les seuls `tests_editor` et `tests_source_ingest`, avait rougi une
> trentaine de tests de `tests_pipeline` (un faux moteur en `MagicMock`, sans l'attribut que la règle lit). Vus quatre commits plus tard.
>
> Ciblé suffit ici (`/reprise` lance la suite complète à l'ouverture) ; ce qui compte est que
> **le chiffre reporté au §4 soit MESURÉ dans cette session**, pas recopié du handoff précédent.
> ⚠ Et lire les **NOMS** des rouges, jamais le seul compte — un total identique peut recouvrir
> un échec qui en remplace un autre.
> 🔴 **Une sortie de suite ne se TRONQUE pas** (vécu le 2026-10-27) : `… | grep … | head -150` a
> coupé un run de 21 minutes AVANT sa ligne `Ran N` et la moitié de ses rouges — il a fallu le
> refaire. ✅ La sortie ENTIÈRE dans un fichier (`> <scratchpad>/suite.txt 2>&1`), puis les
> `grep` dessus. Et pour départager « à moi / à autrui » : la suite sur un worktree de HEAD + ses
> seuls fichiers, puis les rouges rejoués sur HEAD nu — ce qui rougit des deux côtés préexiste.
> ⚠ **La plateforme de référence est WSL (`venv_linux`)** (vécu le 2026-10-28) : deux tests de
> `tests_surfaces` rouges sous `venv_win`, verts sous WSL, sans aucun code changé — le test écrit
> son fichier par `write_text`, que Windows passe en `\r\n`. Une sonde a coûté vingt minutes pour
> le voir. ✅ Un rouge vu sous Windows se rejoue d'abord sous WSL ; rouge des deux côtés seulement,
> il se départage par les gestes ci-dessous.
>
> ⚠⚠ **Si la commande demande « Type 'yes' to delete » puis meurt en `EOFError` : NE PAS
> répondre par `--noinput`.** La base de test est PARTAGÉE entre instances, et `--noinput`
> la DÉTRUIT — y compris sous une autre instance en plein run. Vécu le 2026-08-30 : une
> transaction ouverte (`idle in transaction`, INSERT `common_orgunit`) tenait
> `test_wama_db` au moment même de la clôture.
> **Le geste** : (1) constater qui l'occupe —
> `SELECT pid, state, query_start, left(query,60) FROM pg_stat_activity WHERE datname = 'test_wama_db'`
> (script encapsulé, cf. règle « une commande commence par un exécutable ») ; (2) s'en donner
> une À SOI plutôt que d'attendre — un module de settings jetable dans le scratchpad qui fait
> `from wama.settings import *` puis `DATABASES['default']['TEST']['NAME'] = 'test_…_<session>'`,
> lancé via `PYTHONPATH=<scratchpad> manage.py test … --settings=<module> --noinput`.
> Le `--noinput` est alors sans danger : il ne porte plus que sur SA base, qui se détruit
> normalement en fin de run. *Une base de test ne se partage pas entre instances — c'est le
> même principe que le worktree par instance.*
>
> 🔴 **Jamais de `TransactionTestCase` sur la base partagée** (vécu le 2026-10-18). Il COMMITE
> sa mise en place, puis vide TOUTES les tables à la fin : le vidage a échoué (« cannot truncate a
> table referenced in a foreign key constraint ») et a laissé un compte, une liaison Discord et un
> curseur dans `test_wama_db` — onze tests d'appariement d'une autre classe sont passés au rouge
> (« identité déjà reliée »). Et s'il réussissait, ce serait pire : `available_apps` autorise un
> TRUNCATE EN CASCADE sur la base où d'autres instances tournent. ✅ Une course entre deux
> connexions se garde par ce qui la ferme (le geste verrouillé est-il emprunté des deux côtés ?
> les deux ordres d'arrivée ?), pas en la rejouant ; et si une trace a fui : la relever par une
> requête datée, ne retirer que SES lignes (heure de création = heure du run), relancer.
>
> 🔴 **Un rouge ne se clôt PAS en silence.** Deux issues, jamais une troisième : il est **corrigé**,
> ou il est **DÉCLARÉ dans le handoff par son NOM**, avec ce qu'on en sait et à qui il appartient.
> Une clôture qui reporte « N tests OK » en ayant écarté les rouges du décompte est pire qu'une
> clôture sans tests : elle produit une preuve fausse.
>
> 🔴 **ET « À QUI IL APPARTIENT » S'ÉTABLIT, ça ne se devine pas** (ajouté le 2026-09-12, geste
> déroulé TROIS fois en une session — `tests_media_paths`, `CorpusReelTest`,
> `common.tool_api.inventaire` : **les trois étaient à d'autres**, et deux préexistaient à la
> session). Dans un dépôt à quatre instances, « ce n'est pas moi » est une hypothèse, pas un fait.
> **Quatre gestes, du moins cher au plus cher — s'arrêter dès que l'un tranche :**
> 1. **rejouer le test EN ISOLÉ.** Vert isolé + rouge en suite = dépendance d'ORDRE ou course,
>    pas un défaut du code testé — ou deux COMPTEURS de clés primaires qui coïncident ce jour-là (vécu le
>    2026-12-27 : `kept_<pk>.md` partagé par deux modèles d'une app) : les aligner par `setval` sur une base de test
>    À SOI le prouve en un passage ;
> 2. **rejouer le contrôle sur HEAD sans ses propres modifications** — `git stash push <mes seuls
>    fichiers>`, mesurer, `git stash pop`. S'il échoue pareil, il **préexiste** : c'est la preuve,
>    pas l'intuition ;
> 3. **comparer les mtime** du code et des données que le test lit. Un fichier déplacé pendant
>    le run explique un rouge qu'aucun diff ne montre (vécu : corpus migré à 13:05, run
>    12:47→13:26 — l'import voyait l'ancien chemin, l'exécution non) ;
> 4. **`git log -1 -- <fichier du test>`** : qui l'a écrit, et dans quel chantier.
>    ⚠ **Un rouge de BUDGET (langue, thème…) se départage par la LISTE qu'il imprime, nom par nom**
>    (vécu le 2026-10-27) : « 133 > 132 classes » attribué à un fichier non suivi d'autrui parce
>    qu'il contenait des noms en « refuses » — c'était MA classe, `TheGuardRefusesBeforeDeletingTest`,
>    signalée par une autre session. `check_identifier_language --test-names` nomme chaque fichier :
>    la ressemblance n'attribue rien, la liste si.
>
> 5. **rejouer les modules rouges sur une base de test NEUVE** (un nom de base jamais utilisé, cf.
>    le module de settings jetable ci-dessus) quand les rouges touchent des JUMELLES de bac à sable.
>    Vécu le 2026-10-07 : la suite sur une base GARDÉE (`--keepdb`) rendait **140** rouges ; une
>    autre instance avait retiré une jumelle et en avait créé une autre PENDANT l'exécution, et la
>    base gardée n'avait plus leurs tables. Sur une base neuve : **32**, aucun de la session. *Une
>    base de test gardée ne suit pas les jumelles qui naissent et meurent* — `ProgrammingError
>    … column … of relation "<jumelle>_…" does not exist` en est la signature.
>    ⚠ **Une jumelle se remesure JUSTE avant d'écrire son état, et le bloc date sa mesure** (vécu le 2026-11-10) : « tables présentes, module vert », mesuré à 17:46 et consigné à 17:53, était déjà faux : une autre session l'avait recréée à 17:49. ✅ Dans le script qui écrit le bloc : `app_sandbox list` et la date de ses fichiers générés.
>
> ⚠⚠ **Un test qui SKIPPE après une migration est plus grave qu'un rouge.** Même session :
> `CorpusReelTest` ne cherche plus son corpus au bon endroit, donc il passe en `skipped` — *un
> vert qui a cessé de tester quelque chose*. Un rouge se voit ; un skip nouveau, non. Après toute
> migration de chemins, **compter les skips** et non seulement les échecs.

### 2a bis. 🔴 LES TESTS QUE TU AS **AJOUTÉS** — lancer n'est pas garder

> **Ajouté le 2026-09-10, demande de Fabien : « les tests nécessaires ajoutés ? »** Le §2a
> ci-dessus fait LANCER les tests ; il ne demande nulle part d'en avoir ÉCRIT. Une clôture
> pouvait donc cocher « ✓ tests, N OK » sur du code neuf **entièrement non gardé** — et c'est
> exactement ce qui s'est passé ce jour-là : trois livrables sur neuf n'avaient aucune garde
> (l'adoption de `llm_chat` par les aides de `llm_utils`, le pont wama-dev-ai, `check_skills`),
> découverts **seulement parce que Fabien a posé la question**.

**Le geste — un tableau, une ligne par livrable de la session :**

```bash
# 1. Ce que la session a livré (fichiers de CODE touchés par TES commits)
git diff --name-only <premier sha>..HEAD | grep -E '\.py$|\.js$' | grep -v '^.*tests'
# 2. Pour CHAQUE symbole neuf ou porté, son grep dans les tests — NOMMÉMENT
grep -rl "<symbole>" --include="tests*.py" wama/ wama_lab/
```

Chaque livrable est **gardé**, ou **déclaré non gardé dans le handoff avec sa raison**. Pas de
troisième état. ⚠ « Les tests existants passent » n'est PAS une réponse : ils passaient déjà
avant que le code existe.

🔴 **Garder n'est pas EMPILER** (règle d'`AGENTS.md`, « un test est générique par défaut »,
2026-11-10 — 499 fichiers de tests ajoutés en deux mois, la suite du commun sans verdict
hebdomadaire). Ce paragraphe faisait écrire une garde par livrable sans jamais demander où elle
vit ni laquelle elle double. Pour chaque garde neuve, une colonne de plus au tableau :
**contrat** (au commun, sur les déclarations, aucun nom d'app) ou **spécifique** (dans l'app) ;
et **le module existant qui garde déjà ce symbole** (le `grep` ci-dessus) — s'il existe, la
garde s'y AJOUTE au lieu d'ouvrir un fichier, et une garde d'app qu'un générique double se retire
dans le même commit. Un fichier de tests neuf se justifie dans le message du commit.

🔴 **Priorité absolue au défaut QUI NE SE VOIT PAS À L'EXÉCUTION LOCALE.** C'est le critère qui
trie, et il est plus utile que « couverture » :
- un défaut qui **lève** se trouve à l'usage → garde utile mais pas urgente ;
- un défaut qui rend un résultat **plausible et faux**, ou qui ne se manifeste que **chez un
  tiers** (fournisseur cloud, autre venv, autre machine), **ne se trouvera jamais autrement**.
  Vécu : `model=''` produit le modèle `"openai/"` — erreur DISTANTE, invisible en local ;
  un rôle sans posture rend une sortie crédible et fausse.

🔴 **Un livrable d'INTERFACE se garde par COMPORTEMENT, pas par symbole** (vécu le 2026-10-27,
question de Fabien « a-t-on ajouté tous les tests nécessaires ? » après relance). Le noyau des
surfaces avait ses tests et un scénario 9/9 ; trois branches ÉCRITES n'étaient jouées nulle part
— disposition figée, « Disposition par défaut » (qui gardait l'épinglage sans que la doc le
dise), largeur de téléphone — et le clic « Relancer avec » de la garde (b), qui enchaîne deux
requêtes, n'avait qu'un test du HTML. ✅ Énumérer les BRANCHES du code écrit (un `if` d'état, une
réinitialisation, un seuil de largeur, un clic qui en déclenche un autre) et nommer pour chacune
le geste de scénario qui la joue ; jouer les scénarios contre le serveur EN SERVICE une fois
relancé (base par défaut, compte de test), un lancement réel INTERCEPTÉ (`page.route`).

⚠ **Un smoke lancé à la main n'est pas une garde.** Vécu le 09/09 : le pont wama-dev-ai avait
été validé par un script du scratchpad — donc rien ne le protégeait, alors qu'il venait de
passer 14 mois à ne pas exister pendant que trois documents l'affirmaient. Si le code n'est pas
atteignable par la découverte (paquet en tiret-case…), le charger **par chemin depuis un test
côté WAMA** est la voie — pas renoncer.

⚠ **Écrire la garde APRÈS coup révèle souvent le vrai contrat.** Les 4 gardes de l'adoption
`llm_chat` ont été écrites en fin de session : la 4ᵉ (« un modèle EXPLICITE est transmis tel
quel ») est une CONTRE-ÉPREUVE qu'aucune des trois autres n'imposait — sans elle, un `model=None`
en dur les satisfaisait toutes en cassant la sélection par catalogue.

🔴 **UNE GARDE SE PROUVE PAR UNE MUTATION — verte sur le code sain ne suffit pas** (ajouté le
2026-10-03). Vécu : la garde « la lecture groupée des droits décide comme `accessible()` » était
verte… et le restait quand on cassait la lecture groupée (propriétaires de jumelles oubliés) : la
jumelle du test n'avait aucune politique, donc tout le monde y entrait, créateur ou non. Elle ne
testait RIEN. ✅ Le geste, pour toute garde d'une décision qui ne se voit pas à l'usage (accès,
mesure, routage) : casser volontairement le code gardé (`sed` sur un fichier PROPRE, puis
`git checkout -- <fichier>`), relancer la garde, exiger le ROUGE, restaurer, vérifier
`git status`. Une garde qui reste verte sur la mutation se corrige avant le commit.

### 2a ter. 🔴 `check_redundancy` — A-T-ON RÉINVENTÉ ? (inconditionnel dès que la session écrit du code)

> **Ajouté le 2026-09-26, au prix d'une mesure.** Session assistant/passerelle/sélection :
> **quatre réinventions de ma propre main** — une 3ᵉ liste de surfaces à côté de deux registres
> qui l'avaient déjà, une liste d'états écrite à la main quand `JOB_STATUS_NOT_STARTED` existe,
> une préférence cachée pour le local dans un score alors que `cloud_policy` tranche à
> l'admission, et un prédicat neuf laissé sans son 2ᵉ appelant à côté d'une comparaison inline
> identique. **TROIS ont été trouvées par les questions de Fabien** (« n'a-t-on rien
> réinventé ? »), **une seule par le gardien**, déroulé parce qu'il l'avait demandé.
> *Un contrôle qui dépend de ce que l'utilisateur pense à demander n'est pas un contrôle.*
>
> Et c'est la famille de défaut que l'auteur ne peut PAS voir : on ne réinvente que ce qu'on
> ignore. Aucune relecture de son propre diff ne la trouve — d'où sa place ici, à côté de
> « lancer n'est pas garder », et non dans la liste conditionnelle du §2b.

```bash
python manage.py check_redundancy          # compter AVANT/APRÈS ses propres commits
```

- **Le chiffre global ne dit rien** (le dépôt en porte des dizaines, pré-existantes) : ce qui
  compte est **une trouvaille dans TES fichiers de session**. La filtrer par leurs noms.
- **Une trouvaille chez soi = une brique à adopter**, pas une ligne de handoff. Le cas mesuré :
  `is_cloud` venait d'être écrit et une comparaison de champ identique vivait dans un autre
  module → second appelant branché, domicile unique (c'est la leçon de `subscription_allowed`,
  « trois copies auraient dérivé »).
- ⚠ **Le gardien rapproche aussi par le NOM, donc il produit des faux positifs** : une aide de
  test `_model()` a été signalée contre `lang_routing.model_languages`. **Débruiter le sien**
  (renommer) plutôt que s'habituer au bruit — *un contrôle bruyant se contourne*. Compter :
  la trouvaille doit disparaître après le geste.
  🔴 **Un renommage « de débruitage » reste un renommage** (vécu le 2026-11-04) : `_label` d'un
  module renommé par regex dans CE module, alors qu'une vue l'importait DANS SA FONCTION
  (`from .app_access import _label`) — `ImportError` à la première requête, vu seulement par le
  test de la page. ✅ Avant : `grep -rn "import.*\b<nom>\b\|\.<nom>\b"` sur tout le dépôt (imports
  différés compris) ; un nom importé ailleurs n'est pas privé — le rendre PUBLIC en le renommant ;
  après : relancer les tests des modules IMPORTEURS, pas seulement ceux du fichier renommé.
- 🔴 **Et il produit des faux NÉGATIFS — « rien chez moi » ne clôt pas la question** (ajouté le
  2026-10-06). Session anonymizer/aperçu : le gardien ne relevait RIEN dans mes fichiers, la
  relecture a trouvé **quatre** recopies — une sonde `probe_video` homonyme de celle de
  `media_probe`, l'écriture ffmpeg par temporaire déjà dans `ensure_h264` **du même module**, la
  lecture d'URL média déjà dans `_local_media_path` **du même module**, boîte/échelle/masque de
  `detections` et `Bounds` refaits dans `blur_utils`. Aucune ne portait le nom de son domicile.
  ✅ **Le geste qui les a trouvées** : pour chaque fonction neuve de la session, lire les
  fonctions VOISINES de son module, puis `ls` + `grep "^def "` des briques du même domaine
  (vidéo : `media_probe`, `video_utils`, `ffmpeg_utils` ; géométrie : `detections`, `bounds`) —
  le doublon le plus fréquent est à quelques lignes, pas dans un autre monde.

### 2a quater. 🔴 ALIGNÉ — route, mondes, un seul chemin, schéma-driven (inconditionnel dès que la session écrit du code)

> **Ajouté le 2026-10-16.** La description de `/reverif` dit que la clôture « inclut ce passage »
> — elle ne l'incluait pas : seul un renvoi en tête du §2 le nommait, et la table de coche du §6
> n'avait aucune ligne pour lui. Une étape sans ligne dans la table se saute.

Dérouler **`/reverif §1`** sur chaque livrable — ne pas le recopier ici : la section de ROUTE qui
le porte, la règle des mondes, et les deux questions qui ont trouvé ce que le gardien du §2a ter
ne voit pas (*quelle lecture de même NATURE existe déjà ?* et *qui déclare DÉJÀ chaque DONNÉE
que le livrable déclare ?*), et sa question 4 (2026-11-13, Fabien : « parfaitement schéma-driven »)
— ce qui varie d'une app à l'autre est DÉCLARÉ et lu par le commun, le générateur suit, la
jumelle est régénérée puis mesurée. Si `/reverif` a été déroulé dans la session APRÈS le dernier
commit de code, citer son verdict ; sinon le refaire.

### 2b. Les autres — seulement ceux que la session a rendus nécessaires
- Un ajout FONCTIONNEL de la session (app, geste, route d'action) a-t-il son outil ? →
  `/api-outils` §3 (`tests_tool_api_coverage`, décision de Fabien du 2026-11-02).
- Un REGISTRE a bougé (APP_CATALOG, params, capacités, tool_api, mecanismes.py…) →
  `manifest_export --check` (⚠ depuis WSL2 — venv_win = faux périmés sur les libraries) ;
  régénérer si périmé. `doc_facts --check` si un fait généré a pu bouger.
  ⚠ **Un corpus périmé n'appartient pas forcément à ta session** : vérifier QUOI est périmé
  (le kind, les clés) avant de régénérer — régénérer figerait le WIP non commité d'une autre
  instance. Vécu 26/08 : 91 manifestes `model` périmés attribués au monde Data, alors qu'ils
  venaient du chantier « contrat de prompt » d'une autre instance.
  ✅ **Pour une doc GÉNÉRÉE périmée par autrui, vérifier SA part sans rien écrire** (vécu le
  2026-10-14 : `doc_facts --check` rendait trois blocs périmés, tous par le WIP d'autres
  sessions). Appeler la fonction du fait (`doc_facts._fait_<nom>()`) dans un script, extraire SES
  lignes (ici les deux mécanismes du palier) et les comparer à `git show HEAD:<doc>` : identiques
  = rien à faire de son côté, et c'est la preuve à citer. Régénérer le fichier aurait écrit le
  travail d'autrui dans l'arbre.
  🔴 **Et dans l'autre sens : un fichier régénéré PAR AUTRUI a pu figer TON WIP** (vécu le
  2026-10-16). Une autre session a régénéré ses manifestes pendant que ma première version
  ajoutait `output_keep_size` à `OUTPUT_PARAM_NAMES` (surveillé par la Sortie de toutes les
  apps) ; je l'ai retiré en revérification, mais SON `manifests/pipelines/composer.json` le
  portait encore — seul `tests_process_pipeline` (« le manifeste exporté est celui du corpus »)
  l'a montré. ✅ Après avoir RETIRÉ ou renommé un symbole de son WIP, le chercher dans les
  fichiers GÉNÉRÉS modifiés de l'arbre (`grep -l <symbole>` sur manifestes et docs dérivées) ;
  ce qui y reste de soi se retire dans LEUR fichier (la ligne seule, non commitée) et se dit au
  handoff.
- La grille a pu bouger → `check_app_conformity` (rapport global, pas `--app`).
- Une entrée de `CELERY_BEAT_SCHEDULE` a été ajoutée ou déplacée → `tests_calendar` (plage
  RÉSERVÉE des tests nocturnes, tâche connue de Celery). ⚠ Vécu 03→04/10 : une purge horaire
  posée en `crontab(minute=20)` est restée rouge deux jours sans être vue — le contrôle
  existait, la suite n'avait pas été lancée. Un battement fréquent se déclare en INTERVALLE.
  🔴 **Un TYPE de rendez-vous neuf se prouve par l'ordonnanceur, pas par son `is_due`** (vécu le 2026-12-28) : une étape
  « après une autre » rendait « pas due, revoir dans 3600 s » ; au bout d'une heure elle passait en tête de la liste de `beat`
  et arrêtait TOUT le planning, 201 tests verts. ✅ Faire tourner le vrai `Scheduler.tick()` sur le vrai planning, heure simulée
  sur plus d'un jour ; et relire à neuf AVANT de demander la relance, pas après.
- Un REGISTRE NUMÉROTÉ partagé a reçu des entrées (décisions `D<n>` de `WAMA_DATA_WORLD`,
  trous, `R<n>` de `REMOVAL_LEDGER`) → **vérifier l'unicité des numéros** :
  `grep -o "^| ~*D[0-9]*~*" <fichier> | sort | uniq -d` doit être vide.
  ⚠ Vécu 26/08 : deux instances ont ouvert **D27 et D28 le même jour sur quatre sujets
  différents** — chaque numéro désignait deux décisions et **rien n'a sonné**. Résolution :
  renuméroter les SIENNES (les autres sont citées par du WIP) + **table de renvoi**, car les
  messages de commit gardent l'ancienne numérotation. Garde mécanique ouvert en **D34**.

### 2c. `check_docs` — et le piège qui a récidivé QUATRE fois
- 🔴 **Passe courte `/doc-sync §1`** (2026-10-26, Fabien : « pas seulement à la clôture ») : le doc du domaine, le STATUT de la section de `ROADMAP` qui planifiait le livrable (⏳ → 🔄/✅, daté, sha) et la MARQUE de la section de vision qui en porte l'intention — rien ne les faisait suivre.
- 🔴 **Ce que la session a SOLDÉ ailleurs** (2026-12-26) : `python manage.py check_docs --closes
  <mes shas> --limit 10` (pas une plage : elle prendrait les commits des sessions sœurs) — ouvrir les lignes du même sujet, refermer SUR la ligne qui posait
  la question (`/doc-sync §1`, question 4).
- Des RÉFÉRENCES doc ont bougé → `check_docs` (Windows OU WSL2, rendu identique).
  ⚠ Sortie envoyée dans un fichier sous Windows : `env PYTHONUTF8=1 ./venv_win/Scripts/python.exe manage.py check_docs`, sinon il
  s'arrête sur une `UnicodeEncodeError` sans rendre de chiffre. Et `doc_facts --check` met plus de six minutes sur une machine
  chargée : un `timeout` plus court le coupe SANS verdict, et un fichier presque vide se lit comme un vert (vécu le 2026-12-29).
  ⚠ Un RETRAIT de code compte aussi : il raccourcit le fichier et périme les renvois
  `fichier:ligne` des traces datées (`/reverif §3`, vécu le 2026-10-12).
- 🔴 **Le nombre de CASSÉ n'est PAS un seuil** — `check_docs` compte des **références**, pas des
  **cibles manquantes** : le compte monte tout seul dès qu'un `.md` recite la même cible.
  **Le critère est le nombre de CIBLES DISTINCTES** (voir `/reprise §3a`, qui porte la valeur
  attendue). Une cible distincte de plus = vraie dérive ; une référence de plus vers la même
  cible = du bruit.
- ⚠⚠ **NE JAMAIS RÉÉCRIRE UN CHEMIN CASSÉ POUR LE DÉCRIRE** — pas même dans le bloc
  « Contrôles attendus » qui rend compte du contrôle. `check_docs` le compte comme une
  référence de plus. **Rencontré les 14/08, 22/08, puis le 24/08 — où c'est le bloc de
  contrôle lui-même qui a fait passer le compte de 4 à 5 — et évité de justesse le 26/08.**
  ✅ **Le geste** : nommer la cible en clair (« le partial d'onglets de résultat jamais créé »)
  **sans écrire de chemin résolvable**, et dire POURQUOI, sinon le suivant le rétablira par
  souci de précision.
- ⚠⚠ **VARIANTE, découverte le 30/08 : un nom de fichier INVENTÉ compte pareil.** Ce n'était pas
  un chemin cassé qu'on décrit, c'était un **exemple pédagogique** — trois noms illustrant des
  extensions de texte, dont un en `.md`, entre accents graves. `check_docs` lit tout nom suivi
  de l'extension Markdown comme une RÉFÉRENCE DE DOCUMENT : **une 2ᵉ CIBLE DISTINCTE ouverte
  sans qu'aucune doc n'ait bougé**, donc le seuil du `/reprise` franchi pour rien.
  ⚠ Et **ma première rédaction de l'avertissement l'a refait**, en citant le motif entre accents
  graves pour l'expliquer. *Un avertissement qui cite son propre déclencheur le déclenche.*
  ✅ **Le geste** : dans un EXEMPLE, écrire l'extension SEULE (« un `.md` de protocole »), jamais
  un nom de fichier collé devant elle. Et **relancer `check_docs` après avoir écrit
  l'avertissement**, pas seulement après la correction — ici il a fallu TROIS passes, la 2ᵉ et
  la 3ᵉ n'ayant corrigé que le texte de la garde elle-même.
- ⚠⚠ **VARIANTE 2, le 2026-08-31 (5ᵉ récidive) : le piège vient du §3 de ce skill.** Ce n'était
  ni un chemin cassé décrit, ni un exemple inventé — c'était l'artefact de session que le §3
  demande explicitement de tracer (un script du scratchpad), écrit par son chemin. Hors du
  dépôt, il compte comme cible manquante : **2ᵉ cible distincte, seuil franchi, par la ligne
  même qui rendait compte du contrôle.** La garde est désormais posée AU §3, là où l'instruction
  se lit — la poser seulement ici ne l'aurait pas atteinte.
  ⭐ *Un rituel qui déclenche son propre contrôle ne se corrige pas là où le contrôle échoue,
  mais là où l'instruction fautive est écrite.*
- ⚠⚠ **VARIANTE 3, le 2026-09-26 (6ᵉ récidive) : un chemin PRÉVU, pas un chemin cassé.** Ni une
  description de l'existant, ni un exemple : le **plan** d'un livrable à venir, dont le nom de
  fichier a été écrit comme on nomme une cible (« le rôle X — `<dossier>/<nom>.py`, patron … »).
  Un fichier qui n'existe **pas encore** est exactement aussi cassé qu'un fichier disparu, et la
  cible a survécu **quatre jours**, recopiée entre-temps par une autre instance qui la signalait.
  ✅ **Le geste** : dans un plan, décrire le livrable par sa NATURE et son DOSSIER (« un pilote de
  plus sous `wama-dev-ai/`, sur le patron de son rôle `codegen` »), jamais par un nom de fichier
  collé à son extension. Le nom se fixera en le créant.
  ⭐ *Le contrôle ne distingue pas « ce qui a disparu » de « ce qui n'est pas encore né » — donc
  écrire l'avenir au présent coûte une dérive, et elle essaime.*

## 3. Balayage « rien laissé de côté » — chercher, pas se souvenir

> ⚠ **« Se rappeler des ⚠ posés » n'est PAS chercher.** Le balayage doit avoir une source
> MÉCANIQUE, sinon il contredit son propre titre et ne retrouve que ce qu'on avait déjà en tête.

- **Les `⚠` de la session** — les relire là où ils sont ÉCRITS, pas là où on croit s'en souvenir :
  ```bash
  git log --format='%H' --author="$(git config user.name)" -20   # les commits de la session
  git show -s --format=%B <sha> | grep -n -i -E "⚠|TODO|à trancher|restes?\b|non fait|pas encore|⏳"
  git diff HEAD~<n> -- '*.md' | grep "^+" | grep "⚠\|⇒ \*\*D[0-9]"
  ```
  Chacun est soit **RÉGLÉ** — maintenant s'il ne l'est pas —, soit une QUESTION posée à Fabien. **Aucun troisième état.**
  ⚠ **Le MESSAGE de commit est une source à part entière, et le motif doit être LARGE** (vécu le
  2026-10-04) : `3624a1f2` écrivait « ⚠ Restes : le repli de durée à 10 s… » — le motif d'alors
  (`reste à`, sensible à la casse) ne l'attrapait pas, et le reste a attendu une journée, soldé
  seulement parce qu'un balayage élargi l'a trouvé. *Un reste annoncé dans un commit se solde à
  la clôture — jamais il ne vit seul dans `git log`.*
- **Les promesses tenues à moitié** — chercher ce qu'on a annoncé « à faire maintenant » puis
  laissé : `grep -n "gratuit maintenant\|à faire maintenant\|quick win\|⏳" <docs touchées>`.
  ⚠ Vécu 26/08 : `A2`/`A3`/`A4` annoncés « gratuits maintenant, irrattrapables ensuite » dans un
  document écrit LE JOUR MÊME, et non faits — invisible sans cette passe.
- **Les décisions ouvertes** du périmètre : les compter et les lister dans le handoff, une par
  ligne. Une décision ouverte qui n'apparaît pas dans le handoff est une décision perdue.
- 🔴 **UNE LEÇON SUR LE RITUEL SE MET DANS LE RITUEL, PAS DANS LE HANDOFF** (ajouté le
  2026-09-26, relevé de Fabien : « tu as modifié le skill en conséquence ? » — je ne l'avais
  pas fait). Le §3 le disait déjà pour une étape qui n'a pas tenu ; le piège est plus large et
  plus sournois : la leçon peut être VRAIE, bien écrite, consignée **trois fois** (handoff,
  fiche mémoire, message final) et n'atteindre **jamais** l'endroit où elle changerait quelque
  chose. Un handoff se lit une fois ; un skill se déroule à chaque session.
  ✅ Le geste : avant d'écrire « il faudrait que la clôture… » ou « X mériterait d'être… »
  **où que ce soit**, ouvrir le skill concerné et l'y écrire — puis seulement citer la décision
  ailleurs. ⭐ *Écrire une leçon là où on la relit n'est pas l'écrire là où elle agit.*
- **Le geste répétable de la session** — la session a-t-elle résolu un geste qui se
  REPRODUIRA (rituel, diagnostic, nettoyage, recette) non couvert par `.claude/skills/` ?
  → dérouler `/skill-forge` (distiller à la clôture est LE moment-écrivain ; à n=1 le skill
  naît CANDIDAT, une 2ᵉ demande proche le promeut). Si un skill EXISTANT a été déroulé et
  qu'une étape n'a pas tenu → le corriger maintenant, pas le consigner ailleurs.
  - ⚠ **Lancer `python manage.py check_skills`** (ajouté le 2026-09-09) — cette étape a déjà
    été SAUTÉE (un handoff de septembre 2026 : « `/skill-forge` NON déroulé, clôture tardive »), et
    une étape de rituel qui dépend de la diligence finit toujours par l'être. La commande
    rend l'état MESURÉ : candidats `n=1` et leur âge (un dormant > 60 j est candidat à la
    fusion ou au retrait — **le signaler, jamais le supprimer seul**), déclencheur absent
    d'une `description`, frontmatter incomplet. Elle n'écrit rien et ne distille rien.
- Données/artefacts de session à tracer : comptes et items de test semés (compte smoke,
  jobs), scripts utilitaires laissés hors git (scratchpad, logs/), sorties
  PENDING_HUMAN_VALIDATION (wama-dev-ai/outputs). Les CONSIGNER (où, pourquoi, jetable ?).
- **L'ARTEFACT de suivi de session** (page claude.ai publiée) : s'il en existe un, il doit
  refléter l'état de FIN de session — ou son état est déclaré au handoff (« périmé depuis
  X »). ⚠ Vécu 02/09 : deux URLs périmées d'un même document ont coexisté avec la vivante ;
  seule la clôture qui les NOMME permet à l'utilisateur de les supprimer.
- **Les EFFETS DE BORD d'infra de la session** — ce que TA session a fait au terrain partagé
  et qui survit à ta fermeture : worker recyclé (dans quel état ?), flag d'environnement posé
  ou relu (`WAMA_GPU_SAFE_MODE`…), messages laissés dans une queue, base/compte de test
  modifiés. Chacun : remis en état, ou DÉCLARÉ au handoff §pendings système. ⚠ Vécu 02/09 :
  deux recyclages du worker default ont produit des zombies et laissé 2 messages en file —
  sans déclaration, la session suivante aurait cherché un bug de code.
  - 🔴 **SANS ÉCRIRE LEUR CHEMIN.** Cette ligne-ci mène droit dans le piège du §2c : un script
    de scratchpad n'existe pas pour `check_docs`, donc le tracer par son chemin ouvre une
    **2ᵉ cible distincte** — c'est-à-dire franchit le seuil de dérive, au moment même où l'on
    rend compte des contrôles. **Vécu le 2026-08-31, 5ᵉ récidive de la famille** et la
    première où c'est *l'instruction du skill lui-même* qui y conduisait.
    ✅ Le geste : décrire l'artefact (« le script de mesure du coût, 3 appels A/B/C ») et dire
    où il vit **en toutes lettres** (« dans le scratchpad de session »), jamais en chemin.
- `git stash list` vide, pas de worktree oublié (`git worktree list`).

## 4. Handoff
- **D'abord ranger** (2026-12-26, `ROADMAP §25.1bis`) : `python manage.py roll_status --dry-run`, puis sans
  l'option. Les blocs antérieurs aux deux derniers jours travaillés partent, mot pour mot, au journal de
  leur mois. Rejouable, les blocs des sessions du jour ne bougent pas ; commiter ensemble
  `PROJECT_STATUS.md` et les fichiers du journal touchés. Un 🔚 encore vivant qui partirait se RECOPIE en
  une ligne dans son propre bloc du jour, avec le renvoi au journal.
- Compléter le §REPRISE du jour dans PROJECT_STATUS avec un bloc final :
  **l'état de fin** (ce qui sert, ce qui est prouvé), les **gestes de Fabien** attendus (relancer web, workers), les
  **questions** sans réponse. Un **🔚** ne s'y écrit que si Fabien a lui-même demandé une suite, dans ses mots.
- **Multi-sessions (plusieurs clôtures le même jour) : APPEND-only.** Chaque session ajoute
  SON bloc « SUITE … » (ou son §REPRISE) avec son périmètre — on n'édite JAMAIS le bloc
  d'une autre session, on ne « fusionne » pas les 🔚 : /reprise lit TOUS les 🔚 du jour.
  Mécanique éprouvée (13/08, 2 instances) : petits blocs + relire avant chaque édition
  (le fichier bouge sous tes pieds) + si le commit de l'autre instance a absorbé ton bloc,
  vérifier `git show HEAD:docs/construction/suivi/PROJECT_STATUS.md | grep <ton ancre>` — contenu > attribution.
- 🔴 **JAMAIS de `REPRISE_<date>.md` séparé** (aligné sur `/palier §4` le 2026-09-14 — cette
  ligne l'autorisait encore « si le volume le justifie »). Le bloc s'écrit en FIN de
  `docs/construction/suivi/PROJECT_STATUS.md` (`## §REPRISE | §CLÔTURE | §PALIER — <date>, « PÉRIMÈTRE » — état — 🔚 …`),
  et tout `.md` nouveau doit être déclaré à `wama/common/docs_catalog.py` (`tests_docs_catalog`
  échoue sinon) — un handoff séparé serait donc à la fois un doublon et un test rouge.
  `PROJECT_STATUS` y est déclaré `journal` : une trace DATÉE, jamais une mesure.
- 🔴 **Un état PASSAGER se date à l'heure et ne s'écrit qu'ici** (2026-12-26) — « à relancer », « non
  poussé », « WSL ne lit plus le disque » : recopiés dans la fiche mémoire et l'index, ils y étaient
  encore des jours après être devenus faux. Le handoff dit la commande qui donne l'état présent.
- 🔴 **Un rouge laissé derrière soi se nomme** : test, date, cause lue, propriétaire — « rouges
  d'autres sessions » sans nom n'est repris par personne (56 rouges sans propriétaire le 2026-12-26).
- « Contrôles attendus au prochain /reprise » : donner les CHIFFRES (corpus N, check_docs
  — **cibles distinctes** et références —, tests de ton périmètre, roundtrip, scores de grille).
  C'est ce bloc que /reprise confronte.
  - 🔴 **Chaque chiffre doit avoir été MESURÉ dans cette session.** Recopier celui du handoff
    précédent produit un contrôle qui ne contrôle plus rien, et il survit des semaines.
  - ⚠ **Le NOMBRE DE COMMITS se périme pendant qu'on rédige** (vécu 26/09) : le bloc annonçait
    « 10 commits », et la clôture elle-même en a produit cinq de plus — le commit du handoff, la
    garde manquante trouvée au §2a bis, le skill distillé au §3, deux correctifs de langue. Soit
    l'écrire en dernier, soit le dire relatif (« N à ce point, plus ce que la clôture ajoutera »).
    *Un rituel qui produit des commits ne peut pas les compter au milieu de lui-même.*
  - 🔴 **Si une CIBLE DISTINCTE a été créée ou abandonnée, mettre à jour `/reprise` DANS LE MÊME
    COMMIT** — même règle que « créer un `.md` de référence = ajouter sa ligne à la table de
    AGENTS.md dans le même commit ». Un critère périmé fait passer une vraie dérive pour du
    normal (vécu 10/08), et le rattrapage différé n'arrive jamais.
- **Un point dont le domaine est porté par une AUTRE session vivante se TRANSMET** (geste vécu le
  2026-10-14, à la demande de Fabien : les restes du gouverneur au grain du process confiés à la
  session du routage des modèles cloud, qui en a livré un dans l'heure).
  1. Trouver la session par son dernier commit, jamais par son nom (les noms sont dérivés) :
     `grep -l "<sujet du commit>"` dans les transcriptions du projet (`~/.claude/projects/<projet>/*.jsonl`
     — celle qui le cite le plus est l'auteure), puis son `sessionId` dans
     `~/.claude/sessions/<pid>.json`, dont le champ `name` est l'adresse de `SendMessage`
     (`ListAgents` pour confirmer qu'elle vit).
  2. Un message AUTONOME : la décision prise, les shas, le domicile des restes, les lignes de code
     (`fichier:ligne`), les gardes à faire évoluer, les pièges mesurés — elle ne lira pas ma
     session.
  3. La passation s'écrit aussi dans le journal (`## §PASSATION — <date>, « … » → <session>`) et
     dans la fiche mémoire : un message entre sessions ne survit pas à leur fermeture.
  4. Ce qu'elle rapporte se VÉRIFIE (`git show --stat <sha>`) avant d'être relayé à
     l'utilisateur, et se reporte dans la fiche mémoire du chantier.

## 5. Mémoire persistante
- Mettre à jour les fichiers mémoire des chantiers touchés (pas de nouveau fichier si un
  existant couvre le sujet) ; n'y mettre que le NON-DÉRIVABLE du code/des docs : décisions,
  pourquoi, pièges vécus, récidives. Dates ABSOLUES.
- Mettre à jour la ligne de handoff de `MEMORY.md` (pointer le §REPRISE du jour).
- Une leçon de MÉTHODE (récidive, correction de Fabien) → l'ajouter au fichier feedback_*
  concerné, pas à un fichier projet.
- ⚠ **`MEMORY.md` a une taille utile bornée** (le harnais alerte vers 20 Ko, plafond de lecture
  ~24 Ko). Une ligne de handoff par session le fait grossir mécaniquement. **Compacter en même
  temps qu'on ajoute** : une session CLOSE se réduit à *pointeur + leçon seule*, son détail
  vivant dans son §REPRISE et sa fiche mémoire. ⚠ Réduire = **raccourcir les lignes**, jamais
  supprimer une entrée d'index sans le dire — c'est un index partagé entre instances.

## 6. Sortie
- Message final : ce qui est fait et vérifié, puis ce qui ATTEND l'utilisateur (relancer ? une question ?) — RIEN
  d'autre à retenir de tête, aucune suite proposée. Ne JAMAIS écrire « tout est consigné » sans avoir déroulé le §3.
- 🔴 **LA TABLE DE COCHE — la preuve que la séquence est EXHAUSTIVE** (ajoutée le 02/09,
  demande Fabien : « parfois la clôture ne suffit pas à faire la séquence de façon
  exhaustive »). Le message final PORTE une ligne par section de ce skill :

  | § | fait ? | preuve (une donnée, pas « oui ») |
  |---|---|---|
  | 0 périmètre | ✓/✗ | ce que `git status` disait, à qui étaient les fichiers |
  | 1 palier | ✓/✗ | derniers commits (shas) |
  | 2a tests | ✓/✗ | le chiffre MESURÉ + les noms des rouges s'il y en a |
  | 2a bis gardes AJOUTÉES | ✓/✗ | **une ligne PAR livrable** : son symbole → le fichier de test qui le nomme, ou « non gardé, parce que… ». ⚠ Un chiffre global ne coche PAS cette case — c'est celle du §2a |
  | 2a ter réinvention | ✓/✗ | `check_redundancy` : le total, **et** le nombre de trouvailles dans TES fichiers (attendu : zéro, ou la brique adoptée). ⚠ « je n'ai rien réinventé » ne coche pas cette case — on ne réinvente que ce qu'on ignore |
  | 2a quater aligné | ✓/✗ | par livrable : la section de ROUTE qui le porte, sa déclaration lue par le commun (et la jumelle régénérée si le générateur a bougé), et ce que `/reverif §1` a trouvé (écart ramené / consigné / aucun, avec la lecture qui l'établit) |
  | 2b/2c contrôles | ✓/–/N-A | chiffres (corpus N, cibles distinctes N) OU « aucun registre n'a bougé » |
  | 3 balayage | ✓/✗ | nb de ⚠ balayés → réglés / questions posées ; artefacts+effets de bord déclarés |
  | 4 handoff | ✓/✗ | l'ancre du bloc écrit |
  | 5 mémoire | ✓/✗ | fichiers touchés + taille de MEMORY.md |
  | skill | ✓/– | une étape n'a pas tenu ? corrigée ICI (pas consignée ailleurs) |

  **Une case sans preuve n'est pas cochée** — elle se fait maintenant. C'est cette table qui rend le « rien laissé de côté » vérifiable par
  l'utilisateur au lieu d'être affirmé.
- **Ce qui a été *annoncé puis non fait* se fait avant ce message.** S'il n'a pas pu l'être (un échec, une réponse
  attendue), il se dit en tête, avec sa cause : une clôture qui n'énonce que le livré laisse croire que tout l'est.
  ⚠ **Et dire À QUI chaque reste appartient** (vécu le 2026-10-14 : Fabien a pris les restes du
  palier pour « des restes d'autres sessions »). Deux familles, jamais mêlées : les LIMITES de ce
  que la session a construit (elles sont à elle, avec leur domicile) et les pendings HÉRITÉS
  (relances, poussées, décisions d'autres chantiers). Une limite non étiquetée se lit comme un
  héritage, donc comme le problème de quelqu'un d'autre.
- ⚠ **Un arbitrage BLOQUANT se signale comme tel, séparément des autres décisions** : la
  prochaine session doit savoir en une ligne ce qu'elle ne peut pas commencer sans réponse.
