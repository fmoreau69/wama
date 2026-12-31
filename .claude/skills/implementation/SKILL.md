---
name: implementation
description: La discipline de TOUT travail de développement dans WAMA, du premier geste au commit — chercher ce qui existe (code ET doc, confrontés), suivre la route (installation, manifestes, schéma, générateur), mesurer avant/après, étendre les gardes existantes, ne rien casser ni perdre, consigner — pour que Fabien n'ait plus à le répéter et que /reverif reste la passe à neuf, pas le filet de chaque livrable. Utiliser dès qu'on commence à implémenter, corriger, porter ou retirer du code : « déroule », « tu peux y aller », « implémente », « corrige », « fais-le », « on y va », ou quand une proposition acceptée passe à l'écriture. Les skills de domaine (/brique, /port-app, /route-modele, /api-outils, /manifeste, /renommage-api) se déroulent DANS ce cadre.
---

# /implementation — le cadre de tout développement WAMA

> Né candidat le 2026-12-18 — distillé de la demande de Fabien du 2026-12-18 (« ce que je
> t'indique là, je dois sans arrêt le répéter ») : les mêmes exigences revenaient à chaque
> implémentation — rien réinventer, ne pas deviner, confronter la doc au code, suivre la route,
> schéma-driven, ne rien casser ni perdre. Elles sont écrites ailleurs ; ce skill les ORDONNE dans
> le temps du travail et renvoie à leur domicile, sans les recopier.
> PROMU (n=2 : 2026-12-25, déroulé de bout en bout sur le banc de traduction et le tirage par paire
> de langues — photos avant/après des tirages et des paires mesurées (§2), gardes étendues plutôt
> qu'un fichier neuf (§3), puis deux relecteurs neufs, dont le second a encore trouvé une garde qui
> ne tenait qu'un lieu sur quatre : leçon portée à `/contre-epreuve §1`).

**Ce que ce skill n'est pas** : une seconde doctrine. La doctrine est `AGENTS.md` ; la passe de
revérification est `/reverif`. Ici, seulement QUAND chaque exigence s'applique, et la preuve à
produire à ce moment-là.

> 🔴 **On termine** (`AGENTS.md` § UNE DEMANDE SE TERMINE, 2026-12-30, sans condition) : la demande se déroule jusqu'à sa
> fin, d'une traite. Aucun reste écrit, aucune suite proposée ; seule une question arrête, quand le doute est réel.

## 0. Avant la première ligne — ce qui existe

Pour chaque livrable de la demande (une ligne chacun, dite à Fabien avant d'écrire) :

1. **Le domaine et son doc-domicile** — table « Fichiers de référence par domaine » d'`AGENTS.md`.
   L'ouvrir et y chercher la décision AVANT la solution (`grep -n "décid\|acté\|validé"`,
   `/reprise §3a bis`). Une décision écrite s'EXÉCUTE, elle ne se reconçoit pas.
2. **Les quatre sources d'autorité** d'`AGENTS.md` (§ VÉRIFIER LA ROUTE) : la carte des mécanismes
   (`docs/construction/architecture/WAMA_MECANISMES.md`), `ROUTE §S` et `§10.5`
   (`docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md`), `registries.overview()`, la
   règle des mondes. Les quatre endroits regardés se NOMMENT.
3. **L'existant de même NATURE**, pas de même nom — les trois questions de `/reverif §1` posées
   AVANT d'écrire, pas après : *qui déclare déjà cette DONNÉE ?* *où WAMA prend-il déjà cette
   DÉCISION ?* *existe-t-il une lecture du même genre ?* Greper le symbole ET ses accesseurs, puis
   OUVRIR ce que le motif désigne (un relevé par motif ne conclut rien — `AGENTS.md`, DURCISSEMENT).
4. **La doc confrontée au code, ligne citée** : un CONSTAT qui contredit le code a tort par défaut
   (corriger la doc, dater) ; une INTENTION (⏳) se garde. Un nom neuf se cherche aussi dans
   `docs/construction/` : une intention peut l'avoir réservé (`/reverif §1`, vécu du 2026-10-16).
5. **Une affirmation = une ligne.** « Je ne l'ai pas trouvé » dit le motif cherché et pourquoi il
   couvre le cas. Ce qu'on ne sait pas se MESURE (script en lecture seule au scratchpad, lancé sous
   WSL) ; jamais deviné, jamais supposé.

## 1. La route — choisir le chemin que WAMA a déjà tracé

| le livrable touche… | la route | skill |
|---|---|---|
| un modèle, une librairie | `AGENTS.md` § LIBRAIRIES ET MODÈLES PAR LA ROUTE ; aucun téléchargement ni `pip` à côté | `/route-modele` |
| un registre, un catalogue, un manifeste | le manifeste est la source, le registre une projection ; corpus `manage.py manifest_export --check` (WSL) | `/manifeste` |
| une app, un geste, un réglage | schéma-driven : la DÉCLARATION (schéma, `APP_CATALOG`, `ProcessSpec`, registres) lue par une brique commune ; le générateur (`common/manifests/codegen/`) et les jumelles suivent (`/reverif §1` question 4) | `/port-app` |
| du code qui se répète entre apps | `common/` | `/brique` |
| ce qu'un utilisateur peut FAIRE | l'outil de l'assistant dans le même livrable | `/api-outils` |
| un renommage | tokenisé, jumeaux par chaîne | `/renommage-api` |

Une frontière voulue de la route se lit comme une réponse, jamais comme un trou à combler
(`AGENTS.md`, DURCISSEMENT, dernier ⚠).

## 2. Mesurer AVANT d'écrire — ce qui pourrait bouger

- **Une décision partagée** (sélecteur, tirage, taxonomie, règle commune) : une photo AVANT sur
  toutes ses entrées réelles, la même APRÈS, et la liste des seules différences (`/reverif §2`,
  « une DÉCISION partagée qui change… »). Pour les tirages de modèles :
  `manage.py draw_snapshot` puis `draw_snapshot --compare <photo>`.
- **Des lignes en base** qu'une règle va réécrire : les compter avant, en lecture seule, et dire
  lesquelles changeront.
- **La base n'empire pas** (`/reverif §2`, `tests_marks.DatabaseDoesNotDriftTest`).
- **RELANCER une passe ou un calcul sur des données réelles, c'est aussi « ce qui pourrait bouger »**
  (Fabien, 2026-12-23 : *« Attention à toujours faire les comparaisons avant/après pour être sûr de ne
  rien casser, ne rien perdre et ne pas introduire de régression »*). Vécu le jour même : tracking 360°
  et indicateurs relancés sur une session réelle sans photo — leur résumé précédent était écrasé, la
  comparaison impossible après coup. Avant chaque relance : (1) COPIE de ce que la passe va effacer ou
  réécrire (lignes en base, fichier de sortie) ; (2) PHOTO de ses grandeurs de sortie ; après : la
  même photo, et la liste des différences. Rattrapage d'une photo oubliée : rejouer l'état d'avant dans
  une transaction ANNULÉE (gardes : `close_old_connections` neutralisé, transaction vérifiée à chaque
  étape, empreinte des lignes touchées identique avant/après, aucun fichier ni message hors du
  scratchpad).
  🔴 **Une transaction annulée VERROUILLE ce qu'elle réécrit jusqu'à l'annulation** (vécu le
  2026-12-24) : une synchro des bancs rejouée dans une transaction, suivie de deux photos de tirage,
  a fait attendre deux processus de WAMA en service huit minutes (un `UPDATE last_used_at`, un
  `SELECT … FOR UPDATE` sur les modèles). Ne garder dans la transaction que le temps du geste ;
  surveiller `pg_stat_activity` (`wait_event_type = 'Lock'`) pendant qu'elle dure ; et quand la route
  écrira de toute façon la même chose (une synchro planifiée), mesurer EN LECTURE SEULE avant et après
  son passage plutôt que de la rejouer.
- **Une écriture en base ne se rattache pas à son script sans lire l'ordonnanceur** (même jour) : les
  282 lignes de bancs portant le champ neuf venaient de la synchro PLANIFIÉE de la nuit (`celery-beat`,
  `benchmarks-refresh` à 01:25), dont le worker avait importé le module MODIFIÉ et non commité — pas du
  script, dont l'annulation avait tenu. Avant de conclure « mon script a écrit », lire `logs/celery-*.log`
  à l'heure des lignes (`synced_at`, `updated_at`) ; et avant de modifier un module qu'une tâche planifiée
  importe, savoir qu'il servira dès son prochain passage.
- **Avant de relancer « ce qu'un correctif rend juste », rejouer l'ancienne et la nouvelle règle sur
  CHAQUE entrée réelle, en lecture seule — et confronter chaque card à ses cards LIÉES** (vécu le
  2026-12-24, grille des temps d'une partition) : des douze partitions écrites, deux seulement
  changeaient ; et la règle neuve, juste pour le morceau, aurait placé la mesure 1 d'une de ses
  pistes séparées (la voix seule) sur un autre temps que son origine. La comparaison card par card
  ne le montrait pas ; celle de la piste à son origine, si. Ce qui s'écarte de sa card liée ne se
  relance pas : il se consigne, avec la mesure.
- **Un calcul qui relit sa propre sortie ne se compare JAMAIS à son passage précédent** (même jour :
  le tracking applique l'inclinaison mesurée au calcul d'avant, deux calculs de suite différaient
  plus que la bascule étudiée). L'A/B se fait à entrées FIGÉES — deux rejeux annulés, seul le levier
  change — et le BRUIT se mesure (rejeu à l'identique) avant de lire un écart comme un effet.
- **Un changement qui a un INTERRUPTEUR se photographie levier neutralisé, sur l'arbre** (vécu le
  2026-12-24, complément de la cascade) : le module de HEAD chargé à côté de celui de l'arbre a rendu
  972 tirages VIDES sur 1 038 écarts, et `draw_snapshot` comptait « 0 en erreur » — l'instrument
  mentait sans le dire. Le même levier neutralisé (`mock.patch.object(<module>, '<fonction>', …)`,
  le reste de l'arbre identique) a isolé l'effet : 12 tirages. Avant de lire une différence de photo,
  compter les tirages VIDES des deux côtés ; un vide inattendu dénonce l'instrument, pas le code.
  Et une session sœur qui édite un module que les tirages traversent fausse aussi la photo : rejouer
  à part les familles touchées (`--family`) avant de conclure.

## 3. Pendant — petits pas, chacun prouvé

- **Un contrat se garde au commun, sur les déclarations** ; avant d'écrire un test, greper le
  symbole gardé dans `tests*.py` et ÉTENDRE la garde existante (`AGENTS.md` § UN TEST EST
  GÉNÉRIQUE PAR DÉFAUT). Un test qui fige l'ancien comportement se MET À JOUR dans le même geste,
  avec la raison dans sa docstring.
- **Chaque garde neuve : `/contre-epreuve`** (la brique neutralisée → ROUGE exigé, puis restaurée).
- **Identifiants en anglais** dès l'écriture, noms de tests compris
  (`manage.py check_identifier_language --detail --test-names`, filtré sur ses fichiers).
- **Tests par `manage.py test` seul**, sous WSL (`venv_linux`), `--keepdb` ; jamais un autre lanceur
  (`AGENTS.md` § UN TEST NE TOURNE QUE PAR LE LANCEUR WAMA).
- 🔴 **Un livrable de plus d'une heure sur des modules SERVIS s'écrit dans un worktree** (vécu le 2026-12-28 : un arrêt du
  service en pleine nuit, des fichiers à moitié écrits dans l'arbre que les processus relisent à la demande). Worktree créé sous
  WSL ; il n'atteint l'arbre principal que testé, fusionné à trois voies sur la branche du moment, commité ; puis relance.
  ⚠ **La branche a avancé entre-temps : `git rebase` y refuse** (« You have unstaged changes », vécu le 2026-12-29) — les
  migrations recopiées comptent trois fichiers SUIVIS, en CRLF. ✅ Tout commité, dans SON worktree seulement :
  `git reset -q --hard dev`, `git cherry-pick <mon sha>`, recopier les migrations, rejouer les tests. Un bloc GÉNÉRÉ que
  l'arbre principal porte déjà périmé se remplace par le blob neuf, il ne se fusionne pas.
  ✅ **L'arrivée sur `dev`** (2026-12-30, 32 fichiers à côté de quarante fichiers d'autrui en cours) : la branche rejouée sur `dev`,
  testée, puis depuis l'arbre principal, index vide : `git merge --ff-only <branche>`. Git refuse de lui-même si `dev` a bougé ou si un
  de ces fichiers est en cours d'édition ; aucun index à construire, aucun travail d'autrui emporté.
- **Patch de venv** → `patches/apply_patches.py` ; **migration** → additive, le code en service la
  lit sans casser.
- **Un geste ou un rendu NEUF de l'interface a son geste NAVIGATEUR, dans le même livrable** —
  écrit dans le scénario nocturne qui exerce sa brique (`wama/common/services/ui_smoke*.py`), avec
  sa contre-épreuve (le moteur de HEAD, ou la règle neutralisée dans la page : `/contre-epreuve`
  §4, `page.route`). Les tests V8 et `assertIn` tiennent la règle et l'écriture, jamais le geste
  (gridstack ne tourne pas sous V8). *Ajouté le 2026-12-21 (Fabien : « il faut bien sûr ajouter
  tous les tests nécessaires, y compris les tests navigateur — c'est bien demandé dans le skill ?
  J'ai un doute ») : le skill ne demandait que de REJOUER les scénarios existants, pas d'en écrire.*
  🔴 **Écrit n'est pas JOUÉ** (vécu le 2026-12-25, cards nées posées en place) : le geste était
  écrit, la carte graphique prise toute la nuit, et la doc disait déjà ✅ — relevé par le relecteur
  neuf. Tant que le geste n'a pas rendu son premier vert sur une vraie page, le statut écrit au
  domicile est 🔄, « écrit, pas joué » se dit par son nom dans le message de fin, et le scénario
  se vérifie d'abord sur ce qui le SAUTE (ici : un témoin sans lot rendait le geste muet).
- **Une brique COMMUNE se rejoue sur TOUS les scénarios qui l'exercent**, pas sur celui que vise
  le livrable (vécu le 2026-12-20, `f50f0de59` : l'insertion sur frontière, vérifiée sur
  `centre_layout` seul, cassait la palette du volet du journal — `panel_layout` — vue au livrable
  SUIVANT, qui rejouait les sept). Le contexte que le livrable ne vise pas (page sans grille,
  téléphone, figé) est celui qu'il casse.
- Ce qu'on découvre en route : la demande en a besoin (une limite de ce qu'on écrit, un cas rare, un défaut qu'on
  cause) → on le fait, dans le même travail. Il lui est étranger → une question à Fabien, sans élargir en silence.

## 4. À la fin de CHAQUE livrable — la revérification courte, intégrée

Pas une passe à part : une table dans le message de fin, chaque case une DONNÉE.

| question | preuve |
|---|---|
| existant | ce qui a été trouvé et réutilisé (symbole:ligne) ; ce qui a été écrit parce que rien n'existait, et les motifs cherchés |
| aligné | les quatre questions de `/reverif §1`, une ligne chacune |
| rien cassé | rouges AVANT/APRÈS, par NOM (périmètre + gardes transverses de `/reverif §2`) ; photo avant/après si décision partagée |
| rien perdu | ce qui est remplacé : le neuf fait-il tout ce que faisait l'ancien ? (comparer, `/reverif §1` vécu du 2026-11-06) |
| prouvé | gardes → tests ; chaque geste ou rendu neuf → son geste navigateur (scénario nommé, N/N) ; contre-épreuves rouges |
| consigné | passe courte `/doc-sync §1` (doc-domicile, statut ROADMAP, marque de vision, `check_docs --closes` : les lignes ouvertes refermées, `doc:ligne`) |
| terminé | chaque point de la demande → fait et prouvé, ou la QUESTION posée ; aucun « reste » dans le message ni dans la doc |
| commité | par chemins explicites (`/commit-partiel` si fichier co-édité), sans ligne d'attribution |

`/reverif` reste la passe APPROFONDIE (relecteur à contexte neuf, `/reverif §0 bis`) : à la fin
d'un chantier ou à la demande — plus le filet de chaque livrable.

## 5. Consigner ce skill lui-même

Ce qui n'a pas tenu pendant un déroulé (étape manquante, ordre faux, renvoi périmé) se corrige ICI
dans la foulée (`/skill-forge §4`) — c'est ce qui le promeut.
