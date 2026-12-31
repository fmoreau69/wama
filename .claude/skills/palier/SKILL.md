---
name: palier
description: Clôturer proprement UN PALIER de chantier WAMA — tests du périmètre, consignation dans les docs de référence, commit local par chemins explicites. Utiliser en fin d'étape de travail, ou quand l'utilisateur dit « palier », « consigne ». Pour la fin de SESSION entière, c'est /cloture (plus large : registres, promesses à moitié tenues, handoff).
---

# /palier — Clôture d'un palier de chantier

Objectif : ne jamais laisser un palier non consigné ni non validé. À dérouler dans l'ordre.

> 🔴 Un palier n'est pas une occasion de s'arrêter : le suivant de la même demande s'enchaîne, jusqu'à la fin
> (`AGENTS.md` § UNE DEMANDE SE TERMINE, 2026-12-30). On n'y écrit pas de restes ; ce qui arrête est une question.

## 1. Validation empirique (avant toute consignation)
- 🔴 **LES TESTS DU PÉRIMÈTRE TOUCHÉ, SANS CONDITION.** `manage.py check` ne prouve que
  l'import ; il passe sur du code faux. Lancer les tests des modules touchés (`manage.py test
  <module>`), et **un rouge ne se clôt PAS en silence** : il est *corrigé*, ou *DÉCLARÉ dans le
  handoff par son NOM*. Un palier qui reporte « N tests OK » en ayant écarté les rouges du
  décompte produit une preuve fausse — pire que pas de tests du tout. (Même trou que `/cloture`
  a bouché le 2026-08-26 ; il était ici aussi.)
- `wsl.exe -e bash -lc 'cd /mnt/d/WAMA/web-app-for-media-automation && venv_linux/bin/python manage.py check'`
- Si des modèles ont changé : `manage.py makemigrations --check --dry-run` puis `migrate` DES DEUX côtés (WSL2 = live, Windows = copie dev).
  🔴 **Et la base n'EMPIRE pas** (Fabien, 2026-12-06) : une marque dans le temps se dit en piste, une
  partie d'une card attend le lien de composition commun (`ROUTE §10.7.11`) — `manage.py test
  wama.common.tests.tests_marks.DatabaseDoesNotDriftTest` vert, ses listes inchangées ou plus
  courtes (`/reverif §2`, « LA BASE N'EMPIRE PAS »).
- Si du JS/CSS d'app a changé : copier `wama/<app>/static/` → `staticfiles/<app>/`.
- Si du Python runtime a changé : noter que le restart du process WSL2 est requis (le signaler à l'utilisateur, ne pas restarter soi-même sans demande).
- Smoke test réel quand c'est transverse (charger la page, appeler l'endpoint) — pas seulement `check`.
- 🔴 **Schéma-driven** (`/reverif §1`, question 4 — 2026-11-13, demande de Fabien) : ce que le palier
  fait varier d'une app à l'autre est-il DÉCLARÉ (schéma, catalogue, pipeline, surfaces, registres,
  manifeste) et lu par le commun ? Un gabarit, une vue ou un JS d'app touché → le générateur
  (`common/manifests/codegen/*_gen.py`) porte le même changement, la jumelle se régénère
  (`app_sandbox substitute <app>_NN <cible>`) et ses tests se rejouent APRÈS.

## 2. Consignation (exhaustive, pas lossy)
- `docs/construction/suivi/PROJECT_STATUS.md` : AJOUTER son bloc en fin de fichier, sans toucher aux autres (✅/🔄, date, ce qui est prouvé et comment ; un geste qui attend une relance de WAMA se dit par son nom, et se joue après elle).
- Le doc de référence du domaine (cf. table AGENTS.md) : consigner décision + pourquoi + implications + ce que ça remplace.
- 🔴 **Passe courte `/doc-sync §1`** (2026-10-26, Fabien : « pas seulement à la clôture ») : le doc du domaine, le STATUT de la section de `ROADMAP` qui planifiait le livrable (⏳ → 🔄/✅, daté, sha) et la MARQUE de la section de vision qui en porte l'intention — rien ne les faisait suivre.
- 🔴 **Ce que le palier SOLDE ailleurs** (2026-12-26) : `python manage.py check_docs --closes <sha>` (ou le
  fichier du message, avant le commit) rend les lignes OUVERTES de toute la doc les plus proches du
  livrable — ouvrir celles du même sujet et les refermer SUR leur ligne (`/doc-sync §1`, question 4).
- Mécanisme transversal créé/déplacé/supprimé → entrée du registre `wama/common/mecanismes.py` puis `python manage.py doc_facts` (la table de `docs/construction/architecture/WAMA_MECANISMES.md` est GÉNÉRÉE, ne jamais l'éditer à la main).
- Un registre déclaratif a bougé (params, capacités, tool_api, modèles…) → `python manage.py manifest_export` puis `manifest_export --check` **depuis WSL2** (la vue venv_win donne de faux « périmés » sur les libraries — dépendances de wheel différentes).
- 🔴 **Un ajout FONCTIONNEL (app, geste d'une card ou d'un lot, route d'action) → `/api-outils`**
  (décision de Fabien, 2026-11-02 : « l'API doit être complétée systématiquement ») : l'assistant
  doit pouvoir le faire, et `tests_tool_api_coverage` le tient.
- Cam Analyzer : entrée `CAM_ANALYZER_CHANGELOG.md` obligatoire si le comportement a changé.
- Mémoire persistante : seulement le non-dérivable du code (décisions, pièges, feedback).

## 3. Commit local (autonome), push (demander)
- 🔴 **`git commit <chemins explicites> -m "…"` — en UN geste.** JAMAIS `git add -A`, jamais
  `git add .`, et **jamais un `git commit` sans pathspec**, même après un `add` ciblé. ⚠ Ce
  skill a prescrit `git add <explicites>` puis commit jusqu'au 2026-08-26 : c'est **exactement**
  le geste que AGENTS.md interdit depuis le 22/08, et il rate dans les deux sens — il emporte
  tout l'index d'une autre instance, ET il laisse derrière ce qui est modifié sans être stagé
  (HEAD cassé le 22/08 alors que l'arbre de travail passait 245 tests).
- 🔴 **Relire `git diff <fichier>` AVANT de commiter un fichier co-édité** (`docs/construction/suivi/PROJECT_STATUS.md`,
  `mecanismes.py`, `manifests/**`). Si le diff contient des lignes que tu n'as pas écrites,
  **soit tu l'annonces dans ton message, soit tu attends — jamais en silence.** Vécu deux fois :
  12 fichiers balayés, puis 14 lignes de `mecanismes.py` le 2026-08-26.
  ✅ **Troisième voie depuis le 2026-09-19 : `/commit-partiel`** — l'index se construit avec MES
  seuls hunks du fichier co-édité, se vérifie, puis se commite ; le WIP d'autrui reste dans
  l'arbre. **CHARGER le skill, ne pas refaire son geste de mémoire** : ce paragraphe disait
  « patch `-U0` + `git apply --cached` » jusqu'au 2026-10-12 — c'est le geste FAUTIF (une insertion
  se pose d'après le numéro NOUVEAU, décalée par les hunks d'autrui laissés), trois fois vécu
  (26/09, 30/09, 12/10 `ac46fb72` → `91513a99`). La voie sûre est le blob recomposé
  (`stage_by_oldlines.py`, ou contenu cible vérifié + `hash-object` + `update-index --cacheinfo`).
- Un commit par palier logique, message conventionnel français (`feat(app): …`, `fix: …`, `docs: …`).
- ⚠ **Message long → `-F <fichier>`, jamais `-m`** : les backticks d'un `-m` sont interprétés par
  le shell et des fragments s'évaporent en silence (récidivé 23/08 puis 26/08).
- Ne JAMAIS pousser sans demande explicite de l'utilisateur.

## 4. Handoff si la session s'arrête là
- Validations en attente (navigateur, restart WSL2) → section **`§REPRISE <date>` de
  `docs/construction/suivi/PROJECT_STATUS.md`**, qui est LE domicile des handoffs.
  ⚠ **Ne plus créer de `REPRISE_<date>.md`** : un seul subsiste (`docs/construction/archive/REPRISE_2026-08-06.md`,
  historique), et les suivants ont tous été absorbés dans `PROJECT_STATUS`. En créer un nouveau
  rouvre la règle « un domaine = un fichier » qu'ils avaient justement fini par enfreindre.
- Session entière qui se termine → skill `/cloture` (plus complet : tests, registres, balayage
  des promesses à moitié tenues).
