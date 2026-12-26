---
name: reprise
description: Rituel de début de session WAMA — recharger le contexte réel (docs de statut, handoff, commits récents, migrations) avant de toucher au code. Utiliser en début de session, ou quand l'utilisateur dit « reprise », « où en est-on », « continue le chantier ».
---

# /reprise — Rituel de début de session WAMA

Objectif : repartir de l'état RÉEL du projet, pas d'un souvenir. À dérouler dans l'ordre, sans rien modifier.

## 1. État git
- `git log --oneline -15` + `git status` — identifier ce qui a bougé depuis la dernière session.
- Si la branche n'est pas `dev`, le signaler avant toute chose.

## 2. Handoff & statut
- **Les handoffs vivent en FIN de `docs/construction/suivi/PROJECT_STATUS.md`** (corrigé le
  2026-09-14, après le déménagement de la doc) : un bloc par session ou par palier, en
  **append-only**, titré `## §REPRISE | §CLÔTURE | §PALIER — <date>, « PÉRIMÈTRE » — état — 🔚 …`.
  Lire **tous les 🔚 du jour** (plusieurs instances = plusieurs blocs), en partant de la fin :
  `grep -n "^## §" docs/construction/suivi/PROJECT_STATUS.md | tail -8`.
  ⚠ Ne plus chercher de `REPRISE_<date>.md` : il n'en existe plus (le dernier est archivé sous
  `docs/construction/archive/`), et un `.md` nouveau doit être déclaré à `wama/common/docs_catalog.py`
  — `PROJECT_STATUS` y est déclaré `journal` : *ce qui y est écrit était vrai à sa date*.
- **Le fichier est COURT depuis le 2026-12-26** (`ROADMAP §25.1bis`) : il garde les derniers jours
  travaillés, l'index du journal, et c'est tout. Un bloc plus ancien vit, mot pour mot, dans le journal du
  mois de sa date : `grep -n "<ancre>" docs/construction/suivi/journal/*.md`. Un renvoi
  « `PROJECT_STATUS §PALIER 2026-09-19` » se suit de la même façon.
- L'ordre de reprise vit dans les 🔚 des derniers blocs et dans `ROADMAP §24` ; l'état présent ne se lit
  PAS dans un bloc daté : `/supervision`, `/apps/`, les registres. Les fichiers du journal dépassent
  souvent 5 000 lignes (relevé du 2026-12-26) : `grep -n` puis lecture par `offset`/`limit`, jamais en entier.
- Pour un chantier UI/apps : relire la section correspondante de `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md` (facettes F1–F8) avant de coder.

## 3. Confrontation au réel (obligatoire)

### 3a. Contrôles MÉCANIQUES — lancer les 6, ne pas les paraphraser
> Un statut lu dans un `.md` est une intention ; seules ces commandes disent le réel. Elles sont
> rapides et ne modifient rien. **Reporter leurs chiffres tels quels, ne jamais les déduire.**

```bash
python manage.py check_docs                 # références doc→code
python manage.py manifest_export --check    # corpus de manifestes périmé ? (⚠ depuis WSL2)
python manage.py manifest_roundtrip --all   # régénération : facettes projetables, fidélité
python manage.py check_app_conformity       # grille F1-F8 (le compte vit dans logs/conformity_report.json)
python manage.py doc_facts --check          # blocs GÉNÉRÉS des .md (dont la carte WAMA_MECANISMES)
python manage.py test                       # SUITE COMPLÈTE (~15 min) — ajoutée le 2026-08-25
```

🔴 **Et le DÉCROCHAGE de la doc** (2026-10-26) — la date d'en-tête de la ROADMAP et de la vision,
contre les commits depuis : `grep -n -m2 -i "mise à jour\|confrontation" docs/construction/suivi/ROADMAP.md
docs/construction/mondes/WAMA_VISION_COMPLET.md`, puis `git log --since=<cette date> --oneline | wc -l`.
Des centaines de commits depuis = la doc a décroché : le DIRE à l'ouverture et proposer
`/doc-sync §2` (passe longue) — mesuré ce jour-là : 3 025 commits depuis l'en-tête de la ROADMAP.

🔴 **Et les VERDICTS ABSENTS des derniers rapports nocturnes** (2026-11-10) — un rouge se voit,
une mesure qui n'a pas eu lieu non : la suite du commun dépassait son plafond (« dépassé 2400 s
sans rendre son verdict ») trois dimanches de suite sans qu'aucune ouverture ne le relève. Lire
le dernier rapport quotidien ET le dernier hebdomadaire (`logs/nightly_tests/nightly_*.json`, les
plus gros) : scénarios `ok: false`, et parmi eux ceux dont le détail dit « sans rendre son
verdict » ou « dépassé » — à dire à l'ouverture, avec la durée totale (`duration_s` sommé) comparée
à la précédente du même rythme (`WAMA_VERIFICATION §11`).
⚠ **Lire la PHRASE de l'en-tête, pas la seule ligne que le motif rend** (vécu le 2026-11-10) : pour la
vision, le motif s'arrêtait sur « (2026-08-27 pour cette édition ; confrontation complète », et la date
qui compte, 2026-10-26, ouvrait la ligne suivante. Fabien a reçu un décrochage cinq fois trop grand. Ouvrir
l'en-tête (`Read`) avant de compter, et dire qu'un compte de commits est un MAXIMUM : il ne dit pas combien
de sections sont périmées.

> 🔴 **La suite se lance DEPUIS WSL2 (`venv_linux`) — c'est le runtime réel** (ajouté le
> 2026-09-05). Mesuré ce jour : **4 tests étaient verts depuis venv_win et n'avaient JAMAIS pu
> passer sous Linux** depuis leur création (littéral `'/dossier'` = `D:\dossier` créé sur le
> disque réel sous Windows, racine système interdite sous Linux ; et un roster de moteurs figé
> sur l'état d'installation d'un venv). Ils étaient rapportés comme « périmètre terminé ».
> **Un vert sur une seule plateforme n'atteste que cette plateforme.** Un chantier qui touche
> aux fichiers ou aux runtimes se valide des DEUX côtés avant d'être dit clos.

#### ⚠ Pourquoi la suite de tests est entrée dans ce rituel (2026-08-25)

> Les 5 contrôles ci-dessus ne lancent **aucun test Django**. Résultat mesuré ce jour :
> `test_conventions_completes_et_typees` était **rouge depuis le 23/08 14:03** — deux jours —
> et aucun `/reprise` ne pouvait le voir. Il n'a été découvert que parce qu'un portage d'app
> a fait lancer la suite pour d'autres raisons.
>
> 🔴 **ET NE PAS LIRE LE SEUL NOMBRE D'ÉCHECS — LIRE LES MESSAGES, TOUS.** Le même jour, en
> ne lisant que le DERNIER message imprimé, j'ai rapporté « un défaut dans les 11 apps »
> là où il y avait **un seul défaut, dans le test** : il exemptait `export_binding` en dur
> et ignorait `export_formats`, sa clé jumelle ajoutée après lui. Les apps étaient justes.
> Un compte d'échecs ne dit pas COMBIEN de causes il y a — les relever toutes :
> `manage.py test > /tmp/suite.log 2>&1` puis
> `grep -E "^(FAIL|ERROR): test|^AssertionError|^Ran |^OK|^FAILED" /tmp/suite.log`.
> ⚠ **Le motif `^(FAIL|ERROR):` seul attrape aussi les lignes de JOURNAL** (`ERROR:django.request:…`,
> émises par des tests sains) : le 2026-10-05, elles ont rempli un `head -80` et coupé le verdict
> — une suite de 43 minutes à relancer. Le ` test` après les deux-points distingue l'en-tête
> d'un test d'une ligne de journal ; la sortie complète dans un fichier laisse relire sans relancer.

**État attendu au 2026-08-29** (mesuré ce jour ; c'était **852** le 25/08, **911** le 26/08 et
**1145** le 28/08 — le total grossit à chaque test ajouté, **ne pas en faire un critère** : les
**+9** du 29/08 sont les invariants de langue TTS de `dacf8f7d`) : **1154 tests**, **`OK`**,
plus la ligne `Découverte : 2 module(s) ignoré(s) hors périmètre (wama-dev-ai.core, wama-dev-ai.ui)`.
**Le SEUL attendu est `OK`.** La suite est verte : tout échec est désormais une dérive, il n'y a
plus de cause « connue » à excuser.

> ⚠ **Cet attendu a été FAUX du 27/08 au 28/08** et c'est la leçon à retenir de lui : il annonçait
> `FAILED (failures=8, errors=2)` « STABLE, deux causes connues » alors que les deux étaient
> **soldées**. Un attendu rouge qui décrit du vert est aussi nocif qu'un seuil périmé (cf. le 🔴
> plus haut) : il fait accueillir une vraie régression comme « la normale ». **Réécrire ce bloc
> dans le commit qui change l'état de la suite**, jamais plus tard.
>
> ⚠⚠ **Et le total lui-même a été faux le jour même où je l'ai réécrit** : j'ai inscrit « 1147 »
> le matin du 28/08, puis **deux exécutions du même arbre** (venv_win 127 s, venv_linux 506 s —
> aucun fichier de test modifié entretemps, vérifié au `git show --name-only`) ont rendu **1145**
> l'une comme l'autre. La découverte de tests n'a rien de dynamique (aucun `load_tests`, aucun
> `setattr(… test_…)` dans le dépôt) : c'était une **erreur de recopie**, pas une dérive.
> *Recopier un nombre d'une sortie longue est un geste faillible — c'est exactement pourquoi ce
> total n'est pas un critère.* Ne jamais s'alarmer d'un écart de ±quelques unités ; ne jamais
> tolérer autre chose que `OK`.

Les deux ex-causes, pour lire les références antérieures qui annoncent « 10 échecs » :

| # | ce que c'était | comment c'est SOLDÉ |
|---|---|---|
| **8** | `wama.synthesizer.tests.ViewsTest` + `IntegrationTest` — tous `302 != 200` : user créé **sans droit sur l'app**, `AppAccessMiddleware` redirigeait vers `/` | une fabrique locale (`wama/synthesizer/tests.py:43-48`) **accorde le rôle `communication`**, comme `nightly_tests.get_test_user()`. ⚠ La voie `is_superuser=True` a été **explicitement écartée** : neutraliser le portier rend les tests aveugles à une régression du gating. Un test de vues doit **franchir** le portier, pas le contourner |
| **2** | `ERROR: wama-dev-ai.core` / `.ui` (`ModuleNotFoundError`) : la découverte entrait dans un dossier **tiret-case volontairement non importable** | `wama/common/runners.py:81` — `RACINES_HORS_DECOUVERTE = ('wama-dev-ai',)`, élagage annoncé à l'écran (donc jamais silencieux) |

⚠ **Comparer les NOMS des tests en échec, jamais leur nombre** — un compte identique peut
recouvrir un échec qui remplace un autre :
`manage.py test wama.synthesizer 2>&1 | grep '^FAIL:' | sed 's/^FAIL: //;s/ (.*//' | sort`.

> **Une 3ᵉ cause a existé jusqu'au 2026-08-25 et a été SUPPRIMÉE** — la garder en tête, car
> elle explique les références plus anciennes qui annoncent « 9 échecs ».
> `test_filename_property` était **INSTABLE** : la suite écrivait dans le `MEDIA_ROOT` RÉEL
> (**1069 fichiers** relevés, jusque dans les dossiers d'utilisateurs réels — les ids d'une
> base de test entrent en collision avec les vrais), et Django renommait `test.txt` en
> `test_c5e24b5d.txt` sur collision, faisant tomber `assertIn('test.txt', …)`. Le compte
> oscillait **8↔9 sans qu'une ligne de code ne change**. Réglé par
> `wama/common/runners.py` (`TEST_RUNNER`) : chaque exécution reçoit son propre dossier
> jetable sous `media_tests/`. **Ne jamais rétablir de test qui écrit dans `media/`.**
- ⚠ `check_docs` : lancer depuis **Windows** (`./venv_win/Scripts/python.exe`) — il parcourt
  l'arborescence, et `/mnt/d` depuis WSL2 met plusieurs minutes.
  Depuis le **2026-08-27** il couvre AUSSI **les skills** (`.claude/skills/*/SKILL.md`) et les
  renvois `.md` entre docs — d'où un corpus qui a bondi (540 → 741 → **1103** au 28/08, 34 docs
  et 13 skills). `--skills` les isole. ⚠ **Ce total n'est PAS un critère** : il monte avec chaque
  doc et chaque skill ajouté. Le seul critère est le nombre de CIBLES distinctes (🔴 ci-dessous).
  ⚠ **Il vérifie que les RÉFÉRENCES existent, pas que les CHIFFRES disent vrai** : le pire défaut
  de l'audit du 26/08 (`/port-app` annonçant « F6/F7/F8 : ZÉRO critère ») serait passé au travers.
- ⚠ `manifest_export --check` : lancer depuis **WSL2** (`venv_linux`) — les manifestes `library`
  sont extraits par `importlib.metadata`, donc VENV-DÉPENDANTS ; depuis venv_win le contrôle
  déclare de faux « périmés » (mesuré 13/08 : torch/transformers/vibevoice, les wheels Windows
  ne déclarent pas les dépendances nvidia-*/triton du wheel Linux). Le corpus reflète
  venv_linux = le runtime réel.
- Comparer les chiffres au bloc « Contrôles attendus au prochain /reprise » du **dernier
  §REPRISE** de `docs/construction/suivi/PROJECT_STATUS.md` (corpus N manifestes, roundtrip, scores de grille) — c'est
  lui qui porte les valeurs à jour, pas ce skill.
- 🔴 **LE CRITÈRE EST LE NOMBRE DE CIBLES DISTINCTES — attendu = 0** (resserré le 2026-09-07 :
  la dernière cible due a été créée). Toute cible distincte est désormais une dérive.
  Comparer les **fichiers cités**, jamais le nombre de références.

- **État MESURÉ au 2026-09-07** : `check_docs` = **0 cassée / 0 périmée sur 1469** —
  **ZÉRO cible distincte**. Le partial d'onglets de résultat, seule cible due depuis des
  semaines, a été CRÉÉ ce jour-là ; le seuil est descendu de 1 à 0 dans la foulée
  (`nightly_scenarios.CIBLES_ASSUMEES`), parce qu'un seuil qui survit à la cible qu'il
  couvrait laisse passer la suivante sans rien dire.
  ⚠ Le total de RÉFÉRENCES enfle mécaniquement (518 → 1103 le 28/08 → **1469** le 07/09) sans
  qu'aucune dérive n'existe : chaque §REPRISE ajoute des citations. **Seul le nombre de cibles
  distinctes est le critère** ; ce total ne sert qu'à dater la mesure.
  ⚠⚠ **Ne lire aucun de ces nombres comme un seuil** — voir le 🔴 ci-dessus. Le 26/08, la
  ligne d'état périmée (« 4 / 518 ») a été lue à la place de la règle, deux lignes plus bas.
  *Un chiffre périmé posé à côté de la bonne règle se fait lire à sa place.*
  - ⚠ `wama/common/middleware.py` a QUITTÉ cette liste le 20/08 : le fichier EXISTE désormais
    (`RunOutcomeCaptureMiddleware`) — mais `UserLanguageMiddleware` (tableau i18n du `ROADMAP`)
    n'y est toujours PAS écrit : la référence résout, l'intention i18n reste due.

  🔴 **NE PAS LIRE CE NOMBRE COMME UN SEUIL.** Le contrat automatique, lui, compte désormais juste :
  `nightly_scenarios.CIBLES_ASSUMEES = 1` compare des **CIBLES DISTINCTES** (✅ **corrigé le
  2026-08-27** ; le pending du 23/08 est SOLDÉ — il s'appelait `CASSE_ASSUMES` et comparait des
  **RÉFÉRENCES**, un nombre qui monte **tout seul** dès qu'un §REPRISE recite la même cible :
  c'est ce qui l'avait fait passer de 2 à 4 en une journée **sans aucune dérive réelle**, et le
  scénario nocturne `common.consistency.docs` était **rouge pour cette seule raison**, vérifié en
  le lançant). Un seuil qui bouge sans raison finit par être relevé machinalement, donc à ne plus
  protéger.
  **Le critère à appliquer reste le même à la main : compter les CIBLES DISTINCTES — attendu = 0**
  depuis le 2026-09-07 (la seule cible due, le partial d'onglets de résultat, a été créée ce
  jour-là — puis supprimée avec son mécanisme le 2026-10-13, `REMOVAL_LEDGER R127`, ses
  citations datées marquées comme telles). Une cible distincte = vraie dérive. Comparer les fichiers cités,
  jamais le seul nombre. Le gate ajoute une **tolérance zéro aux défauts francs** (frontmatter de
  skill), qui ne sont jamais « assumés ».

  > ⚠ Ce seuil était à « 3 attendus / une 4ᵉ = dérive » jusqu'au 10/08 et **il était devenu faux** :
  > `_settings_modal.html` a été **livré autrement** le 06/08 (la modale est GÉNÉRÉE par
  > `WamaParams.settingsModal()`, le partial n'a donc jamais été créé) et sa référence a été retirée
  > des docs. Un seuil périmé est pire qu'absent : il fait passer une vraie dérive pour du normal.
  > **Réajuster ce compte à chaque fois qu'une cible est créée ou abandonnée.**
- `manifest_export --check` doit dire « corpus à jour ». Sinon un registre a bougé sans que le
  corpus soit régénéré (`python manage.py manifest_export`).

### 3a bis. 🔴 LE DOCUMENT DE DOMAINE DU CHANTIER — avant de toucher au code

> **Ajouté le 2026-09-03 après un cas vécu coûteux.** Une session a passé une journée sur le
> cache HuggingFace en *proposant* un mécanisme, puis en découvrant qu'il existait, puis en
> corrigeant trois de ses propres affirmations — sans jamais ouvrir `ROADMAP §5b`, qui portait
> le **design validé depuis le 2026-06-17**, l'état MESURÉ, le garde et le détecteur. Elle
> avait pourtant fait ce rituel correctement : **le rituel ne le demandait pas.**
>
> Les 6 contrôles ci-dessus disent l'état de la PLATEFORME ; ils ne disent rien de ce qui est
> **déjà décidé** sur le sujet du jour. Une décision écrite qu'on ne lit pas se re-prend — plus
> mal, et en tournant en rond.

1. **Nommer le domaine du chantier**, puis ouvrir SON document de référence — la table
   « Fichiers de référence par domaine » de `AGENTS.md` est l'index (`/port-app` porte la même
   discipline pour les facettes d'app). Exemples de correspondance :

   | chantier | à lire AVANT |
   |---|---|
   | cache HF, emplacement/catégories des modèles | **`ROADMAP §5b`** (+ la règle « nouveau modèle » de `AGENTS.md`) |
   | modèles, capacités, tirage, entrées acceptées | `docs/construction/ui/INPUT_MODEL_MATCHING.md` + `WAMA_APP_GENERATION_ROUTE §F4b` |
   | génération d'app, jumelle, gabarits | `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md` (dont **§S 🔒**) |
   | manifestes | `docs/construction/architecture/WAMA_MANIFEST_SPEC.md` + `docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md` |
   | prompts, assistant, RAG | `docs/construction/ia/WAMA_LLM.md` · mémoire : `docs/construction/ia/WAMA_MEMORY.md` |
   | registres/catalogues | `common/registries.py` + `docs/dev/registres.md` |

2. **Chercher la décision AVANT la solution** : `grep -n "décid\|acté\|validé" <doc>` — si le
   design est déjà tranché, le travail est de l'EXÉCUTER, pas de le reconcevoir.
3. **Chercher la brique avant d'en proposer une** (`ls wama/common/utils`, `grep` du verbe) :
   proposer puis découvrir qu'elle existe coûte un tour complet à chaque fois.

### 3b. Confrontation ciblée
- Les statuts des `.md` SURESTIMENT souvent l'avancement : vérifier par Grep/Read les 2-3 affirmations dont dépend le travail du jour.
- Vérifier les migrations : `wsl.exe -e bash -lc 'cd /mnt/d/WAMA/web-app-for-media-automation && venv_linux/bin/python manage.py migrate --check'` (base WSL2 = la vraie ; la base Windows est une copie dev — si on touche aux modèles, appliquer DES DEUX côtés).

## 4. Périmètre de session
- Énoncer en 2-3 phrases le périmètre retenu (fichiers/apps touchés) et le point de sortie visé (= le palier où l'on committera).
- Si une autre instance Claude travaille en parallèle (voir REPRISE/handoff), respecter la partition des fichiers déclarée ; ne JAMAIS toucher un périmètre réservé à l'autre instance.

## Rappels permanents
- Jamais de `cd` en préfixe de commande shell.
- Commits par chemins explicites (jamais `git add -A`), au palier ; push = demander.
- Pas de tests destructifs (`delete()` en masse) ; user id=1 = compte réel.
- **Avant toute nouvelle brique** : lire la facette F concernée dans `docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md`
  puis `ls wama/common/{utils,services}` et les JS communs (cf. `/brique §1`). Sauté le 31/07 →
  briques de batch ratées et câblage à refaire.
- **Une seule base de données depuis le 2026-07-31** : `settings._resolve_db_host()` fait pointer
  le Django lancé depuis Windows sur le Postgres de WSL2. UN seul `migrate` suffit désormais (la
  base Postgres de Windows est orpheline). Les migrations sont **gitignorées** (`.gitignore:8`) :
  ne pas tenter de les commiter.
- **Vérifier empiriquement, ne jamais deviner** un sélecteur, une URL (`reverse()`), un nom de
  champ de modèle ou une commande : chaque supposition de la session du 31/07 a coûté un
  aller-retour (`main`, `Project(slug=…)`, URLs enhancer, `BatchEnhancement(name=…)`).
- **Lire la FORME d'un retour, ne jamais la deviner** (02/08, deux fois) : `facet_report` expose
  déjà `runtime_projectable`/`codegen_required` ; `studio_redundancy` rend `diffs` en LISTE — un
  `isinstance(dict)` masquait le verdict d'un round-trip existant depuis 2026-07-21.
- **Chercher l'accesseur AVANT de déduire une règle** (02/08) : un motif dans les données est la
  TRACE d'un mécanisme, pas une règle. Le lien app↔modèles est `AIModel.source` ; ma déduction
  donnait « 31/42 + 11 trous », le réel est **91/91**.
- **`manage.py check` ne voit PAS les imports paresseux** : il est passé au vert sur un
  `ImportError` introduit dans un import local. Relancer la suite complète après tout déplacement
  de symbole.
- ⚠⚠ **`rtk` compresse une SORTIE, il ne MESURE pas.** Mesuré le 26/08 : `rtk grep "attributes"`
  a rendu **1 correspondance sur 4** réelles (vérifié à l'outil natif) — et j'avais commencé à
  conclure sur ce relevé. Il reste bon pour ce qu'il vise (`git status`, `git diff`, logs,
  builds). **Dès qu'une recherche sert à AFFIRMER** (« il n'y a qu'un consommateur », « ce nom
  n'est pris nulle part », « N occurrences ») → **outil natif `Grep`**, qui ne filtre rien.
  Même famille que le biais de `consommateurs()` dans `WAMA_MECANISMES` : un instrument qui rate
  des correspondances est **pire qu'aucun instrument**, parce qu'il rend un chiffre.
- ⚠ **Un diagnostic reçu d'une autre instance se vérifie comme n'importe quelle affirmation**
  (26/08 : « les 91 manifestes périmés viennent du monde Data » — c'étaient des manifestes
  `model` issus d'un autre chantier). Un pending mal attribué est un pending que personne ne prend.
