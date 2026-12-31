# WAMA — Vérification : grilles d'ADOPTION, FONCTIONNELLE et des DROITS

> **Référence unique du domaine « comment on sait que ça marche ».** Décidé avec Fabien le
> 2026-08-22. Ne PAS créer de document concurrent : les critères de la grille de conformité
> vivent dans `conformity_checker.CRITERIA` (`wama/common/services/conformity_checker.py:2430`,
> rendus sur `/apps/`) et les conventions qu'ils mesurent dans `WAMA_APP_CONVENTIONS.md`
> (corrigé le 2026-10-31 : ce doc-là ne liste pas les critères), la charpente nocturne dans `PROJECT_STATUS.md §Tests
> fonctionnels nocturnes` (son runner) — **ce fichier-ci tient la DOCTRINE** : qui prouve quoi,
> ce qui reste non prouvé, et dans quel ordre on comble.

---

## 1. Le constat qui a déclenché ce document

Le 2026-08-22, deux défauts ont été trouvés **le même jour**, tous deux invisibles à la grille :

| Défaut | Ce que la grille en disait | Ce que le clic a dit |
|---|---|---|
| **anonymizer** — `paramName` absent : le fichier n'arrivait jamais, **400 pour tous les utilisateurs** | verte sur ses critères d'import : le markup était là, la brique était là | scénario `.import` ROUGE — rien n'était créé |
| **converter_01** — bloc `app_scripts` non émis : aucun JS chargé, aucun écouteur | verte (et de toute façon **jamais notée** : les jumelles bac à sable sont exclues du run global) | 0 card créable par 5 voies, **zéro erreur console** |

**La grille n'avait pas tort — elle mesurait autre chose.** Elle atteste que l'app a *adopté* la
brique commune. C'est une propriété réelle et utile (l'homogénéité est un objectif de design,
philosophie §2), mais ce n'est **pas** une preuve de fonctionnement. Confondre les deux, c'est
lire « vert » là où l'utilisateur voit un écran mort.

> ⚠ Corollaire opérationnel, appris le même jour : **la grille ne note jamais une app de bac à
> sable** dans un run global (`non_sandbox_apps`). Un critère écrit pour attraper le défaut de
> converter_01 ne pouvait donc structurellement pas l'attraper. On peut la noter explicitement —
> `check_app_conformity --app converter_01` fonctionne (mesuré : 39✅/3🔶/21❌ sur 63 → 64 %) —
> mais il faut le vouloir.

### 1bis. Noter une JUMELLE : ce que la grille lui reprochait à tort (2026-09-26)

> Question de Fabien : *« il faut faire rentrer les app bac à sable dans les mesures de
> conformité — à la fin du portage, elles serviront à ce qu'un utilisateur teste une app avant
> validation d'un modérateur. On le fait maintenant ou à la fin ? »*

Mesure d'entrée : **`describer_01` 66✅/4🔶/20❌ sur 90 → 75 %**, contre **99 %** pour sa source
`describer`. Les 20 rouges, **ouverts un par un** (pas déduits de leur nom), se rangent en trois
familles — et la distinction qui compte n'est pas « jumelle ou pas », c'est **ce que le contrôle
lit** :

| famille | critères | verdict |
|---|---|---|
| le bac à sable **injecte au runtime**, le contrôle lit une source STATIQUE | `catalog_entry`, `filemanager_import` (texte d'`app_registry.py`), `access_policy` (le **seed** de `permissions.py`), `modes` (le dict brut `APP_MODES` au lieu de l'accesseur `get_app_modes`, qui porte le repli jumelle depuis le 04/09) | **rouge FAUX** — corrigé le 26/09 (`_declaring_app`) : 75 % → **80 %** |
| le bac à sable **n'injecte pas** | `tool_api`, `tool_api_item_id`, `triad_specs` (`TOOL_REGISTRY`/`TRIAD_SPECS`) · `studio_runnable`, `studio_params_module` (`GENERIC_APPS`) · `model_discovery`, `model_caps_canonical` (`_discover_<app>_models`) | **rouge MÉRITÉ** — la jumelle n'expose réellement rien. ~~⏳ 3 décisions : faut-il injecter ?~~ ✅ **TRANCHÉ le 2026-10-06 (Fabien : « oui »)** — voir ci-dessous |
| le contrôle lit le **code de la jumelle** | `new_item_card`, `settings_modal_footer`, `select_model`, `quality_intent`, `hf_cache_isolation`, `reconcile_orphans`, `card_refresh_common`, `app_access_view` (remplacé le 2026-11-05 par `access_guard_routes`, R215), `scoped_reads` | **mesure honnête du GÉNÉRATEUR** — c'est le sujet de `ROUTE §11` |

⚠⚠ **Le repli `_declaring_app` ne vaut QUE pour la première famille**, et une contre-épreuve de
périmètre le tient (`tests_sandbox_coherence`) : l'étendre aux registres non injectés ferait dire
à la grille qu'une jumelle expose ce qu'elle n'expose pas — exactement le mensonge qu'on vient de
retirer, dans l'autre sens. *Un contrôle doit lire ce que le runtime expose, ni plus ni moins.*

✅ **Les trois injections, tranchées le 2026-10-06** (Fabien : *« oui… il faut aller au bout du
portage et de la régénération »*). Règle : **une jumelle expose ce que sa source expose — mais
seulement ce que l'exécution peut réellement faire tourner.** Une brique,
`sandbox.inject_sandbox_registry` : la déclaration de la source, chemins `wama.<source>.…`
re-ciblés sur le paquet de la jumelle (`workers` → `tasks` quand le `tasks.py` généré l'a
remplacé). Appliquée à :
- la **triade** de l'assistant (`TRIAD_SPECS`, lancer/suivre) — réelle pour les jumelles dont la
  source la déclare (converter, describer, reader ; vérifié à l'exécution : modèle et tâche se
  résolvent dans le paquet de la jumelle). Les sept apps à triade écrite à la main n'ont rien à
  transmettre : leur jumelle reste rouge tant que la triade n'est pas portée (`triad_specs`) ;
  ✅ **portées le 2026-10-12** (`ROUTE` palier A4) — et l'injection vérifie désormais que chaque
  chemin RE-CIBLÉ se résout dans le paquet de la jumelle (`sandbox.resolves`, sur disque) : la
  triade nomme des fonctions des VUES (`_task_for`, la remise à zéro du ▶), qu'une jumelle aux
  vues régénérées peut ne pas avoir ;
- le **nœud studio** (`GENERIC_APPS`) — SEULEMENT si l'outil de création `add_to_<jumelle>`
  existe : sans lui le nœud ne pourrait pas tourner. Aucune jumelle ne l'a aujourd'hui (la création
  est de la glu écrite à la main, `tool_api.py`) : le manque est celui du GÉNÉRATEUR, il reste
  rouge et le dit (`studio_runnable`) ;
- le **catalogue des modèles** — une jumelle LIT les modèles de sa source
  (`sandbox.declaring_app`, aux sept sites qui filtrent le catalogue par l'app qui demande), elle
  n'en duplique aucune ligne ; la découverte est donc héritée (`model_discovery`,
  `model_caps_canonical`, message « hérité de »).
Les critères lisent l'EXÉCUTION (`TOOL_REGISTRY`, `TRIAD_SPECS`, `GENERIC_APPS` réels) ; le
périmètre du repli est tenu par `tests_sandbox_coherence` (`SANS_REPLI`,
`TwinRegistriesInjectedTest`, quatre mutations tuées). Mesure du jour : converter_01 −18,
describer_01 −16, composer_01 −20, imager_01 −21 (jumelles régénérées en septembre — à
régénérer avec le générateur du jour).

**Réponse à la question du calendrier : maintenant pour la mesure, jamais pour la photo globale.**
La grille sait déjà noter une jumelle par app ; ce qu'il fallait, c'était qu'elle ne mente pas. Le
run global, lui, garde `non_sandbox_apps` : le registre des jumelles est *gitignoré* et jetable,
un total qui bouge parce que quelqu'un a créé une jumelle n'est plus une mesure. **La cible de
portage n'est pas un pourcentage mais un invariant** : *l'écart jumelle ↔ source doit être
explicable, et nul pour une jumelle fraîchement générée*. Le jour où il vaut zéro, la grille du
modérateur est fiable par construction — sans rien ajouter.

**Affichée depuis le 2026-09-29** (constat : « les apps bac à sable n'affichent pas leur score »).
La mesure par app existait, mais le run complet et `/apps/` disaient encore « jamais notée ». Le
run complet note désormais chaque jumelle dans une clé À PART du rapport (`sandbox_apps`), avec
sa source et l'ÉCART en points (`app_registry.sandbox_conformity`) ; `/apps/` l'affiche, marquée
« bac à sable · hors du total ». La clé `apps` — celle que lisent le total, les faits générés et
les manifestes — ne reçoit toujours que les apps réelles (garde `tests_sandbox_conformity`, dont
la contre-épreuve). Mesure du jour : `composer_01` −18 pt, `converter_01` −19, `describer_01` −18,
`imager_01` −15 — l'écart est celui du GÉNÉRATEUR (`ROUTE §11`), c'est lui qui doit tendre vers 0.

---

## 2. TROIS grilles, trois prétentions — à ne jamais confondre

| | **Grille d'ADOPTION** (existante) | **Grille FONCTIONNELLE** (rendue le 01/09) | **Grille des DROITS** (28/08) |
|---|---|---|---|
| Question | « cette app utilise-t-elle la brique commune ? » | « ce geste utilisateur produit-il l'effet attendu ? » | « ce qui est OCTROYÉ est-il ce qui est APPLIQUÉ ? » |
| Instrument | `check_app_conformity` — analyse statique du code | scénarios nocturnes — Playwright, clics réels | `rights_matrix` — décision calculée **vs** requêtes HTTP réelles |
| Coût | secondes, aucun service requis | minutes, exige serveur + base (+ parfois GPU) | ~20 s, exige serveur + base, **aucun navigateur** |
| Source | `common/services/conformity_checker.py` | `common/services/nightly_tests.py` + `ui_smoke.py` | `common/services/rights_matrix.py` |
| Sortie | `logs/conformity_report.json` → `/apps/` | `logs/nightly_tests/nightly_*.json` → **`/apps/` aussi (01/09, `functional_grid`)** | idem nocturne → **section propre sur `/apps/` (01/09)** |
| Prouve | l'homogénéité | le fonctionnement | l'**application** de la politique |
| Ne prouve PAS | que ça marche | que le code est homogène | que la politique soit la bonne |

**Règle de lecture, à appliquer partout :** *un critère de grille atteste une ADOPTION, jamais un
FONCTIONNEMENT ; seul un scénario qui exécute le geste le prouve.* Quand on annonce un résultat,
préciser laquelle des trois on cite.

> ⚠ La troisième est **orthogonale aux deux autres**, pas un sous-cas : un geste peut marcher
> parfaitement **pour quelqu'un qui n'aurait pas dû l'atteindre**, et aucune des deux premières
> grilles ne le verrait. Détail en **§3ter**.

### ⭐ 2026-09-19 — la SUITE DJANGO entre dans la grille fonctionnelle (stage `suite`)

> Question de Fabien : *« faut-il ajouter une page dans WAMA pour accéder aux tests (registre des
> tests, ou simplement un mécanisme ?) »*, puis sa propre réponse : *« une page présentant les
> tests de façon exhaustive ne serait sûrement pas pertinente. C'est le résultat des tests qui
> importe. »* **Exactement** — et c'est ce que la mesure a confirmé.

**Ce qui manquait n'était pas un inventaire, c'était un ÉTAT.** Relevé du 19/09 :

| | mesuré |
|---|---|
| scénarios nocturnes déclarés | **300** (270 `ui`, 15 `output`, 10 `consistency`, 5 `wired`) — grille fonctionnelle **déjà** servie sur `/apps/` |
| suite Django | **2769 méthodes, 680 classes, 149 fichiers** — **aucun** scénario ne la lançait |
| registres déclarés | 13 — **aucun `tests`**, et il n'en faut pas |

*Une liste des 2769 tests n'apprendrait rien à personne et se périmerait à chaque commit* : ce
serait une carte qui ment. Le coût réel de l'absence était ailleurs, et il a été payé le jour même —
deux échecs PRÉEXISTANTS (`AddItemToMediaLibraryTest`, `tests_doc_plans`) qu'il a fallu élucider un
par un et expliquer à la main dans un handoff, alors qu'un tableau les aurait datés et attribués.

**Livré : un stage, pas un mécanisme de plus.** `common/nightly_suite.py` déclare **un scénario par
app ayant des tests** (18, DÉRIVÉS des apps installées — les tierces sont écartées par
`site-packages`, pas par la racine : les venvs vivent DANS le dépôt, et 4 suites Django étaient
entrées au premier essai). Le verdict rejoint le même rapport JSON que les autres scénarios, donc
**`functional_grid()` et la page `/apps/` l'affichent sans une ligne de front à écrire**.

⚠⚠ **Le verdict se lit dans la SORTIE, jamais au code retour** — `manage.py test` sort en **0 sans
avoir rien lancé**. Un scénario qui se fierait au code retour serait VERT sur une base occupée : un
vert qui n'a rien exécuté éteint la surveillance en silence. Aucun « Ran N tests » ⇒ `SkipScenario`.
Mesure contraire à l'attente : un **label erroné** n'est PAS silencieux (Django fabrique un
`_FailedTest`) — le scénario rougit et nomme le module, ce qui est mieux qu'un skip.
Les rouges sont **NOMMÉS** dans le détail (mesuré : `wama.common.tests.tests_doc_plans : 16 tests en
1.468s → FAILED (failures=1) — test_chaque_fichier_derive_est_ce_que_son_plan_produit`) : sans les
noms, il faudrait relancer la suite à la main pour savoir quoi regarder.

Lancement : `manage.py run_nightly_tests --stage suite` (CPU pur, aucun GPU — mais long : ~500 s
pour `wama.common` seule, d'où un stage à part pour que `--stage ui` reste instantané).
Tenu par `common/tests/tests_nightly_suite.py` (9 tests : vert, rouge nommé, code retour 0 qui ne fait
pas un succès, rien-lancé skippé, verdict illisible, timeout, tierces écartées, substrat séparé).

#### ⚠ Le SUBSTRAT n'est pas une app — et une page dédiée reste une décision DIFFÉRÉE

Remarque de Fabien, le jour même : *« si on généralise les tests à l'existant qui ne traitait que
les apps, ne vaut-il pas mieux afficher ça sur une autre page dédiée ? »* **La mesure lui donne
raison sur le fond** : des 18 labels, **10 sont hors du catalogue d'apps** (`wama.common`,
`wama_data`, `accounts`, `gateway`, `filemanager`, `model_manager`, `studio`, `media_library`, et
les deux du Lab). Les afficher dans une table dont la première colonne s'intitule « Application »
ferait **mentir la page** — et le signe que `/apps/` était déjà à l'étroit était visible avant :
la vue traitait DÉJÀ `common` par exception, pour en extraire les scénarios de droits.

**Fait le 19/09 (minimum juste)** : la vue sépare en **deux tables** sur la même page — « Grille
fonctionnelle » (les 8 apps) et « Substrat & mondes (hors apps) ». Même motif que l'extraction des
droits, aucune page créée. Tenu par `FunctionalGridSeparatesSubstrateFromAppsTest` : un label
transverse ajouté demain ne peut plus se ranger tout seul parmi les apps.

**Critère pour ouvrir une page dédiée** (pas encore atteint) — *une page se justifie quand elle
répond à une question que l'existante ne pose pas, avec de quoi la remplir* :
1. la grille du substrat dépasse ce qu'une section peut porter (> ~25 lignes), **ou**
2. on veut l'HISTORIQUE (rouge depuis quand, à cause de quel commit) et non le dernier verdict —
   c'est un autre objet, que `nightly_*.json` sait déjà alimenter, **ou**
3. la page devient un point d'entrée pour des non-développeurs.
Aujourd'hui : 10 lignes, dernier verdict seulement, lecteurs = admins. *Une page de plus ne
répondrait à aucune question nouvelle.* ⚠ Et ce que Fabien a écarté lui-même reste écarté : « une
page présentant les tests de façon exhaustive ne serait sûrement pas pertinente. C'est le résultat
des tests qui importe. »

---

## 3. Catalogue des gestes — il existe déjà, il n'est pas exécutable

Le catalogue n'est **pas à inventer** : c'est la table des composants obligatoires de
`AGENTS.md` (§Conventions UI) + les voies d'import. Il faut le rendre *exécutable*.

| # | Geste utilisateur | Scénario aujourd'hui | Traitement requis |
|---|---|---|---|
| 1 | Déposer un fichier → une card apparaît | ✅ `<app>.import` | non |
| 2 | Ouvrir les paramètres d'un item, modifier, enregistrer, relire | ✅ **ENTIER** (06/09) — `<app>.settings` ouvre, MODIFIE un contrôle réel (select ou case à cocher), enregistre par le `.btn-primary` du pied commun, RECHARGE la page, rouvre et RELIT : **9 OK / 0 échec / 8 skips** (files vides). Champs réellement éprouvés : `output_format`, `output_style`, `backend`, `tts_model`, `ai_model`, `model_to_use`. La valeur d'origine est rétablie — un scénario ne laisse pas de trace. **Étendu le 2026-09-24** (dans CE geste, pas un scénario de plus — demande de Fabien : génériques, rien de réinventé), avec le passage des modales d'item sur le cycle commun `WamaParams.settingsModal` qui les détruit et recrée à chaque ouverture : **fidélité** (chaque champ montre la valeur que porte le ⚙ de la card), **réouverture** sur la même page (mêmes champs, mêmes valeurs), **actions d'app** de la zone gauche du pied (« Par défaut », « Sauver comme profil »…) : un effet visible — modale, champs remis ou toast — sur un formulaire PERTURBÉ. Premier passage : **a trouvé une régression** (avatarizer : moteur TTS enregistré affiché « auto » — la brique ne restaurait au remplissage asynchrone que la valeur courante ; corrigé à la brique) et le défaut de générateur de `describer_01` (aucun ouvreur émis : sa route d'édition `update_options` n'était pas un alias connu — **corrigé le jour même au générateur**, jumelle régénérée, geste vert ; `ROUTE §S`). **Étendu le 2026-10-21** (constat de Fabien : card #1532 de l'avatarizer, sélecteur de modèle TTS VIDE après la tâche, revenu au F5) : **l'autre élément** — le ⚙ d'une SECONDE card, ouvert après le premier, doit être aussi fidèle et sans select vidé ; s'il n'y a qu'une card, un doublon est monté par le ⧉ commun et retiré par le 🗑. La « destruction à chaque ouverture » ne valait que pour la MÊME card : la modale fermée d'une autre restait dans la page avec les mêmes ids de champs, qui captaient les sources d'options. Contre-épreuve sur le JS de HEAD : **rouge** sur `synthesizer_01` (`tts_model`, `voice_preset` vides) et sur le transcriber (`backend` vide) — le défaut touchait toutes les modales générées ; corrigé à la brique (`settingsModal` retire la modale à sa fermeture). Le même contrôle a fait sortir un second défaut commun : `WamaApp.Poller` ne reconnaissait pas `stop('1769')` pour un suivi lancé par `start(1769)` — une card supprimée du Reader restait interrogée en 404 (garde `tests_poller_js`) | non |
| 2b | Régler, sur la page d'édition, ce qui se lit sur la **SORTIE** de l'élément (libellés, seuils par classe, couleurs, tailles, plage de profondeur) | ✅ `common.surface_output_settings` (2026-12-02, `ui_smoke_surfaces.py`) — toute surface à témoin dont un réglage déclare `options_from` ou `variants_from` : chacun montre ses choix et reçoit un GESTE (case, curseur, poignée), la réponse de la route des réglages est attendue et la base relue doit porter ce que la page a posté ; la sortie changée, une plage à variantes passe à l'autre unité. **12 gestes** sur les pages image et vidéo de l'anonymizer. **Contre-épreuves rouges** : sortie non qualifiée, geste perdu avant l'enregistrement. ⚠ Sa première version (le matin) était un faux vert — un seul geste joué, sauté en silence si la piste changeait, et un témoin qui donnait le MÊME document aux deux étapes du pipeline (`Surface.witness` a depuis `detections:qualified`) : relevé par un relecteur au contexte neuf | non |
| 3 | Dupliquer un **élément** (`.duplicate-btn`) | ✅ `<app>.duplicate_delete` | non |
| 3b | Dupliquer un **lot** (`.batch-duplicate-btn`) | ✅ `<app>.batch_actions` (23-24/08) | non |
| 4 | Supprimer un **élément** (`.delete-btn`) | ✅ `<app>.duplicate_delete` | non |
| 4b | Supprimer un **lot** (`.batch-delete-btn`) | ✅ `<app>.batch_actions` (23-24/08) | non |
| 4c | Supprimer les cards d'un **lot** une à une — card mère à jour, lot redevenu card simple, **sans rechargement de la page** | ✅ `<app>.delete_from_batch` (15/09 ; mesuré converter, imager, composer, avatarizer). 2026-11-21 : rouge intermittent sur l'enhancer, une COURSE — une réponse du suivi d'une card partie AVANT le retrait compte encore la card retirée, et la remise en forme d'un lot (`wama:poll-data`, 13/11) rechargeait la page ; le Poller date chaque requête à son départ, la file ignore une réponse partie avant le dernier retrait appliqué (`queue-actions.js`, garde V8 `tests_queue_delete_contract`) | non |
| 5 | Tout effacer | ✅ `<app>.clear_all` (28/08) — **10 OK / 4 skips**, borné au compte de TEST ; mesure l'écran juste après le clic **et** le serveur après rechargement, **plus la base** (le lot vidé ne rend aucune card) | non |
| 6 | Sélectionner une card → l'inspecteur se remplit | ✅ **ENTIER** — `<app>.inspector_actions` (28/08) : remplissage du volet Actions **et** refermeture par le ✕, sur les deux portées (card **et** card mère de lot), **20 chemins / 20** sur 10 apps. **Moitié RÉGLAGES** (2026-10-11, `<app>.panel_reflect`, `ui_smoke_panel.py`) : la card sélectionnée montre ses réglages dans les champs GÉNÉRÉS du volet (comparés à son ⚙, lecteur `gearValues`), le ✕ remet ceux de la FILE. Né du portage des volets générés (avatarizer, synthesizer, enhancer), où une liste du catalogue liée deux fois retombait sur « auto » sans erreur. Sur le live le jour même : **OK** avatarizer, composer, converter, describer, imager, synthesizer, transcriber et 9 jumelles ; **skips** nommés : volet écrit à la main (media_library, studio), page jamais au repos réseau sur le live (enhancer, reader, anonymizer — interrogations périodiques ; l'enhancer mesuré OK au serveur de dev), model_manager fermé au compte de test. Il ne modifie AUCUN réglage (préférences du compte de test) : il atteste qu'une valeur est appliquée et rendue, pas qu'elle diffère de la file | non |
| 7 | **Créer par le bouton primaire** (toute card d'entrée à bouton primaire : imager, avatarizer, composer, synthesizer, apps générées) | ✅ `<app>.add` (2026-10-01) — consigne saisie + autres ports REQUIS remplis de témoins → une requête acceptée, **UN** élément en base, **EN ATTENTE** (un élément lancé à la création est un ÉCHEC : règle des deux temps), 0 erreur JS ; supprimé en sortie. **6 OK** (avatarizer, composer, imager, imager_01, synthesizer, writer_01), les autres apps sans bouton primaire en skip nommé. Contre-épreuve : bouton tué (clone sans écouteur) → ÉCHEC « aucune requête émise », jamais un SKIP. Écrit le jour où ces apps sont passées sur la brique `WamaApp.addToQueue` | **non** — ~~mesuré 27/08 : composer et avatarizer lançaient à la création~~, soldé par la règle des deux temps (2026-09-29) |
| 8 | Démarrer un item → RUNNING → SUCCESS | ✅ **JOUÉ** sur le converter · **ÉCRIT et ÉCARTÉ** sur les 16 autres — `<app>.processing` (06/09), étage `output`. C'est le premier scénario du harnais à atteindre le RÉSULTAT sur une app de file | non |
| 9 | Arrêter / relancer (bouton de cycle) | ✅ même scénario — le bouton passe à ⏹ pendant le traitement puis à ↻ après succès (contrat `_cycle_button.html`) | non |
| 10 | Progression : % et ETA visibles et qui avancent | ⚠️ **MOITIÉ** (lot compris : deux conversions de 0,3 s ne laissent pas voir de palier intermédiaire — il faudra une entrée assez longue, ou un lot assez large) — la barre est LUE à chaque tour, mais une conversion témoin dure 0,2 s : une seule valeur (100 %) est échantillonnée. Le scénario le DIT (« ⚠ progression figée à 100% ») au lieu de compter un vert. Mesurer l'avancement demande une entrée assez longue — à traiter avec le geste 13 | **oui** |
| 11 | Aperçu du résultat (clic → visionneuse) | ✅ **JOUÉ** sur le converter · **ÉCRIT et ÉCARTÉ** ailleurs — même scénario `<app>.processing` : double-clic sur `.wama-card-preview` → visionneuse ouverte, et le verdict DIT laquelle (overlay commun, ou modale propre à l'app quand elle intercepte `wama:card-expand` — deux issues légitimes au contrat) | non |
| 11b | **Aperçu d'une card, entrée ET sortie, sans traitement** : le NOM d'entrée ouvre l'entrée, la visionneuse bascule sur sa face Sortie, l'aperçu de la card ouvre la sortie | ✅ `<app>.preview` (2026-10-12, `ui_smoke_preview.py`) — élément monté par le dépôt ordinaire, résultat POSÉ en base (le champ que la spec de détail déclare, témoin de la nature que l'app déclare produire — comme `worker_death` pose un état), puis les trois gestes ; une visionneuse vide, une erreur d'aperçu (le toast de `media-preview.js`, sondé) ou une card sans accès à une entrée que sa spec déclare sont des ÉCHECS. Né de deux défauts relevés par Fabien que le geste 11, joué sur le seul converter, ne voyait pas : Describer « No media URL available » (la modale lisait `text_content`, le serveur sert `content`) et entrée du Reader inerte. **Contre-épreuves rouges** : ancienne règle de la modale → describer en ÉCHEC (« sortie : erreur d'aperçu ») ; ancien nom inerte → reader en ÉCHEC (« aucun accès à son entrée »). **Durci le même jour** (Fabien : filles de lot de l'enhancer sans aperçu ; le double-clic du Reader ne montrait que le texte de sortie) : une card FILLE de lot sans aperçu est un ÉCHEC (plus un ⚠), et le double-clic doit ouvrir la visionneuse AVEC sa face Entrée quand l'entrée s'ouvre — contre-épreuve navigateur : l'ancienne interception du reader → ÉCHEC (« la visionneuse s'ouvre SANS sa face Entrée ») ; la modale propre du transcriber est dite en ⚠. ⚠ L'instrument referme la visionneuse par l'API Bootstrap et attend la fin du fondu : son fond interceptait le geste suivant. **Durci le 2026-10-13** (Fabien, Describer) : le NOM d'entrée doit ouvrir la face **Entrée** — cinq cards (anonymizer, transcriber, enhancer ×2, describer) ne demandaient pas `?side=input` et un élément terminé s'ouvrait sur sa Sortie, ce que le geste ne regardait pas (tenu aussi par `tests_preview_entry`, qui l'exige de chaque card et du générateur) ; et la card sélectionnée, le **bouton d'agrandissement de l'aperçu du VOLET** reçoit le clic, n'est pas posé sur l'aperçu et ouvre la visionneuse (`panel_expand_fault`) — c'était une icône décorative en `pointer-events:none`, posée sur l'ascenseur d'un texte long. Contre-épreuves sur l'arbre de HEAD rouges | non |
| 11c | **Naviguer dans la visionneuse** : ←/→ (et ‹ ›) parcourent les fichiers d'un élément puis passent à la card voisine, ↑/↓ sautent de card en card, la face regardée est gardée ; refermée sur une autre card, le volet la sélectionne ; idem dans un dossier du gestionnaire de fichiers et dans une galerie (surcouche plein écran comprise) | ✅ `common.preview_navigation` (2026-10-13, 35 gestes : cards FICTIVES servies par la page — une sortie de trois fichiers, une d'un seul, une de deux —, Entrée et Comparer gardés, Comparer fichier par fichier et titré par ses deux fichiers, tout l'écran, vignette ouverte sur SON fichier, vrai dossier du gestionnaire, galerie) et chaque `<app>.preview` passe d'une card RÉELLE à l'autre, face gardée, volet resynchronisé, puis ↑/↓ du volet refont son aperçu (9 apps, avatarizer écarté : sortie vidéo seule). Né de la demande de Fabien (« les flèches ne mettent pas la preview à jour ») : la visionneuse d'une card n'avait AUCUNE séquence, l'imager n'y montrait qu'une image sur N, et le gestionnaire détournait les flèches. **Contre-épreuves sur le JS de HEAD rouges** | non |
| 11d | **La face PENDANT suivie en direct** : la CARD en cours montre déjà ce qui se construit, sans geste (depuis le 2026-10-20 soir — hôte d'attente `data-card-during`, suiveur `followCard` ; contre-épreuve rouge : la brique servie avec `followCard` neutralisé) ; un élément EN COURS s'ouvre sur sa face Pendant, chaque nouveau partiel s'y affiche sans geste, l'élément terminé la visionneuse passe d'elle-même à sa Sortie | ✅ `common.preview_during` (2026-10-20, `ui_smoke_preview.py`) — élément FICTIF servi par la page (un partiel neuf à chaque tour, puis la Sortie), aucun traitement. Né de la demande de Fabien (« dans Composer, la preview est censée se charger au fur et à mesure ») : aucun geste ne jouait la face Pendant dans un navigateur. Ce qu'il ne tient PAS : le volet (il ne sélectionne que les cards de la vraie file — la remise de l'hôte au suiveur commun est tenue en V8, `tests_cap_from_js`), la reprise de lecture d'un partiel au suivant (V8 : `/media/` servi en 200 par gunicorn direct ne se positionne pas) et l'ÉMISSION d'une app (glu : `composer.tests_pipeline`, moteur : `tests_partial_audio` ; une génération RÉELLE vérifiée en ligne le 2026-10-20 : MusicGen small, cinq partiels de 1,9 à 9,1 s servis pendant le calcul). **Contre-épreuves rouges** : un seul partiel servi (l'ancien composer), suiveur arrêté | non |
| 12 | Télécharger le résultat | ✅ même scénario — le TRANSFERT est mesuré : 200 + **octets non nuls** (un 200 rendant 0 octet est un faux succès). Ce qui bloquait était exact et est levé : le compte de test possède désormais un élément qu'il a lui-même traité | non |
| 12b | Un **worker meurt** pendant un traitement → la card passe en **échec relançable**, **sans rechargement de la page** | ✅ `<app>.worker_death` (24/09) — **10 apps sur 10**, aucun GPU : l'état de crash est posé en base (tâche `STARTED` par un processus disparu, nom de worker FICTIF pour que la réconciliation au chargement ne le solde pas), puis la brique du worker relancé (`reconcile_dead_worker_tasks`) le solde. ⚠⚠ **A trouvé deux défauts RÉELS** : describer et synthesizer reprenaient leur suivi sur la classe `.processing`, retirée des cards le 18/09 — une card en cours à l'ouverture de la page n'était plus jamais suivie | non |
| 13 | Démarrer tout / télécharger tout (lot) | ✅ **JOUÉ** sur le converter · **ÉCRIT et ÉCARTÉ** sur les 16 autres — `<app>.batch_processing` (07/09) : « Démarrer tout » → paliers → « Télécharger tout » avec ZIP **vérifié** (signature `PK` + octets non nuls, un 200 rendant une page d'erreur n'étant pas une archive). ⚠⚠ **Ce scénario a trouvé un défaut RÉEL et visible** — voir l'encadré plus bas. ⚠⚠ **Et un second, COMMUN, le 2026-09-24** (joué au GPU sur describer et describer_01) : la card MÈRE gardait les compteurs de son dernier rendu serveur pendant tout le traitement (« 0 réussi » jusqu'au rechargement), et son ZIP n'apparaissait qu'au rechargement — le converter ne passait que parce que ses jobs finissent AVANT le rechargement de « Démarrer tout ». Corrigé dans `queue-actions.js` (compteurs relus sur le `data-status` des filles) et `_batch_card.html` (ZIP rendu, masqué sans sortie) ; la sonde visait le 1ᵉʳ lien du groupe, celui d'une fille | non |
| 15 | **Sélection multiple** d'une file (clic / Ctrl / Maj / Ctrl+A / Échap) | ✅ `<app>.queue_dnd` (06/09) — **12 OK / 4 skips / 1 échec**, l'échec étant RÉEL (jumelle périmée) | non |
| 16 | **Glisser-déposer** : entrer dans un lot · en former un · en sortir · ordonner | ⚠️ **MOITIÉ** — `<app>.queue_dnd` mesure la **décision** de dépôt (le seuil : tiers médian = appartenance, tiers haut/bas = ordre) et le nettoyage du retour visuel. Le **dépôt lui-même** n'est pas joué au navigateur (il recomposerait des lots sur le compte de test) ; sa moitié SERVEUR est tenue par `wama.common.tests.tests_queue_dnd` (14 tests, dont le refus de fusion entre natures exercé en base) | non |
| 17 | **Annuler / rétablir** (page de correction transcriber, canvas studio) | ✅ `common.history.studio` (06/09) — les DEUX moitiés : le CÂBLAGE du consommateur (ajouter, annuler, rétablir, Ctrl+Z, « vider » en UN cran donc annulable) **et** la SÉMANTIQUE de la brique sur un modèle jetable (plafond, abandon de la branche redo, `silence`, référence recalée). ⚠ Un seul consommateur est jouable : la page de correction AUTO-ENREGISTRE (`markDirty` → save 800 ms), y annuler écrirait sur une transcription réelle ; le studio ne persiste qu'en `localStorage`. Le câblage transcriber reste donc dû — ✅ **depuis le 2026-10-20/21** (relevé le 2026-10-31) : `transcriber.editor_parity` (`wama/common/services/ui_smoke_editor.py`) rejoue Ctrl+Z / rétablir sur la surface de correction (l.301-421), toute écriture étant INTERCEPTÉE dans la page (`BLOCK_WRITES`, docstring l.22-25) — la crainte de l'auto-enregistrement est levée ainsi ; 66/66 le 2026-10-21 selon la docstring, dernier verdict nocturne non relu | non |
| 18 | Une **consigne en langage naturel** est comprise (« le visage de la personne la plus proche », « la voiture rouge ») | ⚠️ **MOITIÉ** — `common.prompt_understanding` (2026-12-02, `nightly_scenarios.py`, étage `output`, hebdomadaire) : les phrases que chaque champ de consigne DÉCLARE (`PROMPT_TARGETS[…]['examples']`) passent par le chemin du lancement avec le VRAI modèle de langage, sans cache, et doivent donner les concepts annoncés. Aucune app nommée : déclarer des exemples suffit. Ce qu'il ne tient pas : le résultat sur une image (détection, rang par la profondeur, floutage), joué à la main le 2026-12-02 (`ROADMAP §17quater`) | **oui** (modèle de langage) |
| 14 | Import dossier récursif · URL · **fichier de lot** · **« Envoyer vers »** | ✅ **ENTIER** (28/08) — `<app>.batch_import` (27/08) le **fichier de lot** ; `<app>.send_to` **« Envoyer vers »** (**8 OK / 6 skips**, dont 3 qui NOMMENT une dette : pas d'importeur) ; `<app>.url_import` l'**URL** (**2 OK / 12 skips** — la garde SSRF rend « témoin local » et « l'app télécharge » exclusifs par construction) ; `<app>.folder_import` le **DOSSIER récursif** (**7 OK / 7 skips** — traversée sur le code de production + vrai dossier imbriqué, la BASE comptant les éléments) | non |

**Couverture mesurée le 2026-08-22 : 1 geste sur 16.** Les deux seuls scénarios par app sont
`<app>.ui` (santé de la page : 200 + zéro erreur console — aucun geste) et `<app>.import`.
**Au 2026-08-23 : 3 gestes et demi sur 16** (import ; dupliquer + supprimer ; ouverture des
paramètres). Chaque ajout se paie en minutes de passage nocturne, pas en lignes de code par app :
les trois scénarios partagent le même montage de fixture et le même filet ORM de nettoyage.
**Au 2026-08-27 : 6 gestes et demi sur 16** — les actions de LOT (3b/4b, `<app>.batch_actions`)
et la SÉLECTION (6, `<app>.inspector_actions`) s'y ajoutent. La table ci-dessus portait encore
❌ sur 3/3b/4/4b alors que le paragraphe juste en dessous les comptait : une table et sa prose
qui divergent dans le MÊME fichier, c'est le mode de dérive que ce document est censé traquer.
**Au 2026-08-27 (soir) : 6 gestes trois quarts sur 16** — le FICHIER DE LOT (quart du geste 14,
`<app>.batch_import`) s'ajoute. Fraction assumée : trois des quatre voies d'import du geste 14
restent dues, et les annoncer couvertes serait le faux vert que ce document traque.
**Au 2026-08-28 : 7 gestes trois quarts sur 16** — TOUT EFFACER (5, `<app>.clear_all`), détaillé
plus bas : le seul geste destructeur du catalogue, et le seul dont la mesure regarde la BASE.
**Au 2026-08-28 (suite) : 8 gestes sur 16** — « ENVOYER VERS » (seconde moitié du geste 14,
`<app>.send_to`) : le seul import qui ne PART PAS de l'app, et le premier scénario dont la
mesure a fait bouger du code de PRODUCTION le jour même — voir plus bas.
**Au 2026-08-28 (fin) : 8 gestes un quart sur 16** — l'URL (`<app>.url_import`) : le seul geste
qui fait SORTIR le serveur, donc le seul dont la mesure rencontre la garde SSRF. Il n'a rapporté
que **2 OK**, et ce chiffre est le bon : les 12 skips nomment chacun leur famille au lieu de
gonfler un vert. ⚠⚠ C'est en l'écrivant qu'a été trouvé le **défaut d'instrument le plus large
du harnais** — le contrôle `status != 200` ne voyait pas les redirections, et une app entière
(`converter_01`) était mesurée **sur l'accueil** depuis le début. Détail au geste 14 (« URL »).
**Au 2026-08-28 (clôture du geste 14) : 8 gestes et demi sur 16** — l'import de DOSSIER
(`<app>.folder_import`) ferme le quatrième quart : **le geste 14 est ENTIER**. Et c'est en
l'écrivant qu'a été trouvé le **second défaut d'instrument le plus large** : `<app>.ui`, le plus
ANCIEN scénario du harnais, naviguait **en visiteur ANONYME** — donc mesurait de chaque app sa
variante la plus VIDE. Détail au geste 14 (« URL »), encadré « second défaut ».
⚠ Complété le 2026-11-03 : `<app>.attach_lot` — plusieurs fichiers déposés sur une card qui JOINT font
un lot, jugé en base. Ni `.import` ni `.batch_actions` ne le voyaient : sur ces cards, ils montent par
le fichier de lot.

**Au 2026-09-06 : 10 gestes sur 19** — et le dénominateur a changé, ce qui est le point. Trois
gestes sont ENTRÉS au catalogue (15 sélection multiple, 16 glisser-déposer, 17 annuler/rétablir) :
ils ont été livrés les 04-06/09 et **le catalogue ne les connaissait pas**, donc la couverture
d'avant était flatteuse par omission. `<app>.queue_dnd` ferme le 15 et la moitié du 16.
*Un catalogue qui ne suit pas les livraisons mesure un produit qui n'existe plus.*

**Au 2026-09-06 (suite) : 11 gestes sur 19** — `common.history.studio` ferme le 17.

**Au 2026-09-06 (fin) : 12 gestes sur 19** — le geste 2 devient ENTIER (modifier → enregistrer →
recharger → relire → rétablir), et ce qui le bloquait était **une mise en garde non mesurée**,
pas une contrainte : voir l'encadré ⚠⚠ ci-dessous. Les gestes restants sont **8-13** (traitement
réel) et le câblage transcriber du 17 — c'est-à-dire, à une exception près, exactement le lot que
le GPU commande.

**Au 2026-09-06 (soir) : 15,5 gestes sur 19** — `<app>.processing` ferme les gestes **8, 9 et
12** et la moitié du **10**. Le harnais atteint pour la première fois l'étage `output` sur une
app de file : déposer → démarrer → RUNNING → SUCCESS → télécharger un fichier non vide.

> 🔴 **CE VERT NE COUVRE QU'UNE APP, ET IL FAUT LE LIRE AINSI.** Le scénario est ÉCRIT et
> ENREGISTRÉ pour les 17 apps, mais **joué sur le seul converter** : sa VRAM est dérivée du
> ROUTAGE CELERY (`wama.converter.tasks.*` → file `default`, tout le reste → `gpu`), donc le
> mode sans GPU écarte les 16 autres *(précisé le 2026-10-14 : la route dit où la card commence ;
> chaque process se joue désormais sur sa file, et le post-traitement IA du converter passe sur
> `gpu` — le scénario n'en demande pas)*. C'est la doctrine du §4.0 — *un scénario écrit et non joué
> attend ; un scénario qu'on n'écrit pas n'existera jamais.* Compter ces gestes « couverts
> partout » serait exactement le faux vert que ce document traque.
>
> ⚠ Le geste 10 reste à MOITIÉ pour une raison d'échantillonnage, pas de câblage : une
> conversion témoin dure 0,2 s, une seule valeur de progression (100 %) est donc observée. Le
> scénario l'écrit dans son verdict plutôt que de compter un vert.

**Au 2026-09-07 : 17,5 gestes sur 19** — `<app>.batch_processing` ferme le geste 13, et le
geste 11 tombe dans la foulée. **Restent le geste 10 entier** (une conversion de 0,3 s ne laisse
voir aucun palier : il faudra une entrée plus longue) **et le câblage transcriber du 17**.

> ⚠⚠ **LE GESTE 11 N'A JAMAIS ÉTÉ EN DÉFAUT — c'était ma sonde, et il a fallu quatre mesures
> pour l'admettre.** Le scénario a rapporté « aucune visionneuse » pendant trois exécutions.
> Élucidé au navigateur, en reproduisant à la main : le double-clic ouvre parfaitement l'overlay.
>
> La cause, une fois trouvée, est humiliante de simplicité : mon `except` englobait une
> évaluation JS dont l'échappement était faux (`'modale propre à l'app'` — après les
> échappements Python, le moteur JS recevait une chaîne mal fermée). Elle levait une
> `SyntaxError` **pendant que la visionneuse était ouverte**, et le `except` la rapportait comme
> un défaut de l'app.
>
> Deux fausses pistes traversées avant : le `ElementHandle` périmé (vrai piège, corrigé au
> passage — la card est re-rendue au moment même où elle passe à SUCCESS, et
> `check_app_settings` documentait déjà le remède : un **Locator**, qui re-résout au clic) et un
> délai trop court (porté à 20 s : la modale n'est pas dans le gabarit, `media-preview.js` la
> CONSTRUIT après avoir fetché l'aperçu).
>
> **La leçon, et elle vaut pour tout ce document : un `try/except` large autour d'une mesure
> transforme n'importe quelle erreur d'instrument en défaut d'application.** Le harnais avait
> déjà attrapé trois de mes instruments cette semaine ; celui-ci s'est caché derrière son propre
> filet. *Ce qu'on entoure d'un `except` doit être exactement le geste mesuré, jamais la sonde
> qui l'observe.*

> 🔴🔴 **LE DÉFAUT LE PLUS COÛTEUX TROUVÉ PAR CE HARNAIS, ET IL ÉTAIT VISIBLE PAR
> L'UTILISATEUR.** Un lot de deux conversions de 0,3 s finissait en **« Traitement interrompu
> (worker arrêté) »** — deux cards ROUGES — alors que le journal du worker écrivait
> **« ✓ Terminé »** pour les deux et que les fichiers convertis étaient là, à côté.
>
> La cause tient en une ligne : **`is_task_dead()` répond `True` pour l'état Celery `SUCCESS`**.
> Son nom dit « terminal », pas « morte », et sa docstring PRÉVENAIT — *« à utiliser avec un
> délai de grâce côté appelant »*. `reconcile_orphaned_running` l'appelait **sans aucun délai**
> et basculait l'item en ÉCHEC.
>
> La course : la tâche publie son état au broker **et** écrit le statut de son item — deux
> écritures, deux instants. Un rechargement de page tombé entre les deux — et « Démarrer tout »
> RECHARGE, par contrat de `queue-actions.js` — lisait l'item encore `RUNNING` et la tâche déjà
> terminée, puis **écrasait le succès en échec**.
>
> Deux gardes posées dans la brique commune, et aucune n'est de trop : ① l'état `SUCCESS` ne
> justifie jamais un échec (le travail a été fait ; seuls `FAILURE`/`REVOKED` et l'orphelinat
> PROUVÉ le justifient) ; ② on **relit la ligne** avant d'écrire — c'est cette fenêtre qui
> laissait un `FAILURE` écraser un `SUCCESS` écrit une fraction de seconde plus tôt. Tenu par
> `wama/common/tests/tests_reconcile.py` (4 tests), parce qu'un défaut pareil ne se retrouve qu'en le
> cherchant.
>
> **Le même geste en a trouvé un autre le 2026-12-26** (lot de l'app Modeler, workers chargés) : une card
> VIVANTE déclarée « worker arrêté » 7 s après son départ. La photo de la flotte
> (`process_control.collect_worker_snapshot`) pose deux questions, chacune avec son délai ; un worker qui ne
> répondait qu'à la seconde passait pour témoin fiable d'une tâche qu'il exécutait. Seul compte désormais celui
> qui a répondu aux DEUX, et la file se demande avant les tâches en cours
> (`FleetPhotoTrustsOnlyWhoAnsweredBothTest`). Même effet sur la relance d'un worker occupé, qui pouvait ne plus
> demander le mot de passe. Et une app SANS ENTRÉE monte ici son lot par le tableur de réglages qu'elle publie,
> au lieu d'être sautée.
>
> ⚠ Et il a fallu **trois** corrections d'instrument avant d'y arriver — le scénario visait le
> premier lot de la page au lieu du sien, ne laissait pas la page se recharger, et montait son
> lot par le gabarit à URL fictive. *Chacune accusait l'app à la place du harnais ; c'est le
> pire service qu'un filet puisse rendre, et c'est le prix à payer pour qu'il en rende un bon.*

> ⚠⚠ **ET IL A TROUVÉ, EN UNE EXÉCUTION, UN DÉFAUT DU HARNAIS LUI-MÊME : le fichier témoin
> n'était pas décodable.** `_fichier_temoin` écrivait un PNG 1×1 recopié en hexadécimal —
> 71 octets, `OSError: broken data stream when reading image file`. Il servait de témoin à TOUT
> le nocturne depuis l'origine. Personne ne l'avait vu parce qu'**aucun scénario ne DÉCODAIT le
> fichier** : import, réglages, dupliquer/supprimer, « Envoyer vers » se contentent qu'il soit
> ACCEPTÉ — c'est-à-dire que son extension passe. Le premier scénario à demander un vrai
> traitement l'a fait tomber immédiatement. *Un témoin qu'on ne consomme jamais ne prouve rien
> sur lui-même, et il finit par être le défaut qu'on cherche ailleurs.* Remplacé par un PNG
> **calculé** (zlib + CRC, vérifiable) et, pour `.jpg`/`.webp`, par une vraie image du format
> annoncé : l'ancien écrivait des octets PNG sous un nom `.jpg`, toléré tant qu'on n'ouvre pas
> le fichier, indéfendable dans un harnais dont le rôle est de dire la vérité.
>
> ⚠ **Récidive le 2026-11-06, à l'étage du CHOIX de l'extension.** `_fichier_temoin` prenait la
> PREMIÈRE extension déclarée par la zone de dépôt : `.mp3` chez le transcriber, et donc 19 octets
> de texte nommés `.mp3`, que Whisper refusait. `transcriber.processing` et `batch_processing`
> concluaient depuis le 11/10 « chaîne cassée » sur une app saine. Le témoin se choisit désormais
> parmi les extensions acceptées qui ont un ÉCRIVAIN, et ces écrivains sont ceux des surfaces
> (`ui_smoke.WITNESS_WRITERS`, une table lue aussi par `witness_sample` et par le contrat d'import
> `tests_import_contract._WITNESSES`, qui écrivaient chacun le leur). Une famille MIME (`video/*`)
> se traduit par sa nature au registre (`app_registry.media_extensions`) au lieu d'une table
> recopiée : une zone `video/*` reçoit une vraie mire, plus du texte nommé `.mp4`. Garde :
> `tests_import_contract.HarnessWitnessIsValidTest`.
> ⏳ Reste : une extension sans écrivain (`.pdf`, `.docx`, `.mp3` seule) reçoit encore du texte.
> Mesuré par port de card d'entrée : plus aucun port ne tombe dans ce cas depuis l'écrivain `.glb`
> (`witness_glb`, l'objet 3D de l'avatarizer).
>
> ⚠⚠ **Même jour, la médiathèque : `media_library.import` et `.folder_import` ROUGES depuis au
> moins le 10/10 — jamais verts —, l'app était saine.** Rejoué au navigateur comme un humain : un
> fichier, puis un dossier de deux, font trois éléments. Le scénario se trompait trois fois :
> il ne comptait que les RÉPONSES reçues en 4,5 s (l'écoute d'une voix — langue, genre — a pris
> 42,7 s à froid : « AUCUNE requête émise ») ; il ignorait le geste « Ajouter » de la card qui
> PROPOSE avant d'ajouter (`_library_add_extra.html`) ; il comptait des `.wama-card` sur une page
> qui n'en montre pas. Désormais : les POST se comptent à l'ÉMISSION et s'attendent
> (`_settle_posts`), « Ajouter » est cliqué (`_confirm_proposals`), la BASE compte quand le
> modèle d'élément est connu, et un « rien ne l'écoute » cite ce que l'app a affiché.
> Le même rejeu a trouvé un vrai défaut, sans rapport avec le scénario : la proposition restait à
> l'écran après l'ajout, boutons morts. `d-flex` pose `display: flex !important` et l'emporte sur
> `hidden`. `check_templates` signale désormais tout élément `hidden` porteur d'une classe
> d'affichage. Il en a trouvé deux, ceux de cette card. Contre-épreuve : sans « Ajouter », le
> scénario rougit.

> ⚠ **UN scénario, pas dix-sept — et c'est la réponse à une question de Fabien du même jour :**
> *« les tests sont créés individuellement pour chaque application ou déclinés automatiquement
> sur un mécanisme global ? l'uniformisation peut servir à ne pas dupliquer les tests. »*
> Mesuré : **12 boucles d'enregistrement `for label, path in discoverable_apps()`, ZÉRO branche
> `app == '…'` dans tout `ui_smoke.py`**, et 2 seuls noms d'app écrits en dur (deux scénarios
> `common.*` transverses qui prennent une page représentative). Une fonction de contrôle par
> GESTE, déclinée sur les apps découvertes **des URLs** — aucune liste à tenir. Preuve
> involontaire : `composer_01` et `imager_01`, créées par une autre instance, ont hérité des 17
> `queue_dnd` sans qu'une ligne soit écrite pour elles.
>
> ⭐ **2026-11-17 — une boucle par PAGE, donc par DOMAINE** (demande de Fabien : *« on balaye les
> apps, on balaye les domaines »*). Les boucles parcourent `discoverable_pages()` : une page par
> app à une file, UNE PAR DOMAINE pour une app qui en a plusieurs, ouverte sur ce domaine par
> l'ADRESSE (`?domain=`) ; chaque domaine préfixe ses ids (`enhancer.audio.import`) — le premier
> aussi depuis le 2026-12-15 (`enhancer.image_video.import`, `ROUTE §10.6 4.5` D4 ; il gardait
> `enhancer.import`), l'historique des rapports le suivant par correspondance
> (`nightly_tests.former_scenario_id`, lu par la grille fonctionnelle). Le lanceur lit le domaine
> d'un scénario, le premier compris (`nightly_tests.scenario_domain`) ; les instruments mesurent
> l'ÉLÉMENT de ce domaine (`ui_smoke._element_model`, sa surface) dans le VOLET montré
> (`_page_scope`, `PAGE_ROOT_JS`), et ce qui y ARRIVE par la règle du serveur : par la card, ce que
> le domaine prend (`app_modes.domain_nature`) ; envoyé à l'app, le domaine que l'import annonce
> (`app_modes.sent_file_domain` — un fichier de consignes va au domaine qui prend une saisie) ; un
> lot monté, des sources de sa nature. La capture d'une page et sa référence portent le nom de la
> PAGE (`check_app_page(page=…)`, `<app>.<domaine>.png`). *(De l'étape ⑥ au soir du 2026-12-15, la
> page du premier domaine se mesurait comme celle de l'app, `measured_domain`, retiré : sa page
> image montait un lot audio sur l'enhancer.)*
> Avant, une page à plusieurs domaines s'ouvrait sur celui que le compte de test avait RETENU au
> passage précédent : les gestes mesuraient un domaine imprévisible, jamais tous, et la page
> audio de l'enhancer comptait des éléments image — un FAUX VERT, vu au premier balayage par
> domaine. Les pages des seconds domaines, jamais mesurées jusque-là, montrent des écarts que le
> palier du 2026-11-18 (`PROJECT_STATUS`) nomme un par un. Garde : `tests_domain_page.
> TheNightlyGesturesSweepEveryDomainTest`.
>
> Le geste 17 est l'exception qui confirme la règle : `wama-history.js` n'a que DEUX
> consommateurs, pas une surface par app. Le décliner produirait **15 skips permanents** — le
> bruit exact que le harnais évite ailleurs. *On décline sur ce qui EST uniforme, on nomme ce
> qui ne l'est pas ; les spécificités se découvrent à l'exécution (`SkipScenario` motivé), elles
> ne s'encodent pas par app dans le substrat.*

> ⚠⚠ **CE SCÉNARIO A TROUVÉ UN VRAI DÉFAUT LE JOUR DE SON ÉCRITURE — dans une brique livrée
> deux jours plus tôt et « vérifiée à la main ».** La sélection ne survivait pas au **polling** :
> quatre apps (transcriber, enhancer, imager, reader) remplacent le nœud entier d'une card à
> chaque tour, et la classe `wama-dnd-selected` partait avec lui. La sélection s'évanouissait
> seule, en une seconde, **sans la moindre erreur console** — invisible sur une file au repos,
> systématique dès qu'un traitement tourne, c'est-à-dire exactement quand on manipule sa file.
> Le smoke manuel du 04/09 ne pouvait pas le voir : il portait sur des cards FICTIVES injectées,
> que rien ne pollait. Corrigé en faisant du jeu d'IDs la source de vérité et de la classe sa
> projection (`stateOf`/`reproject`) — ce que `wama-queue.js::_pileFor` avait déjà dû faire pour
> le focus de pile, sans que je le transpose. **C'est l'argument entier de ce document** : une
> vérification manuelle atteste un écran, un scénario atteste un COMPORTEMENT.
>
> ⚠ Et il a fallu DEUX corrections d'instrument avant d'y arriver, toutes deux du même défaut :
> ① le scénario marquait ses cibles par un attribut posé sur le nœud — effacé par le même
> polling, donc le clic n'avait jamais lieu et **`_clic` rendait `False` que personne ne lisait**
> (l'app était accusée d'un « 0 sélectionnée » que l'instrument avait produit) ; ② faute de
> montage, le premier passage rendait **16 skips sur 17**, un filet qui ne mesure rien. On vise
> désormais par `data-id`, seule prise que le rendu serveur reconstitue à l'identique, et un
> clic perdu est un SKIP nommé, jamais un échec attribué à l'app.

> ⚠ **Ce compteur ne bouge PAS avec les scénarios de DROITS** (28/08, `common.rights_matrix` et
> `common.rights_anonymous`, §3ter). Les droits ne sont pas un 17ᵉ geste : ils traversent les 16.
> Les ajouter ici gonflerait un chiffre qui ne mesure qu'une chose — combien de gestes du
> catalogue sont exécutables. Un chiffre vit à UN endroit et ne mesure qu'UNE prétention.

> ⚠⚠ **CE PARAGRAPHE DISAIT LE CONTRAIRE, ET C'ÉTAIT UNE SUPPOSITION — corrigé le 2026-09-06.**
> Il annonçait depuis le 23/08 : « enregistrer déclenche **selon les apps** une relance de
> traitement, donc du GPU — ce qui range la seconde moitié avec les gestes 8-13 ». **Aucune app
> n'était nommée**, et la mise en garde a gelé la moitié d'un geste pendant six semaines.
>
> Mesuré : ① **aucune** des cinq vues d'enregistrement par élément ne dispatche de tâche (les
> deux `.delay(` repérés à proximité appartenaient aux fonctions VOISINES — `reader.analyze`,
> et le corps suivant chez l'anonymizer) ; ② surtout, le **pied de modale COMMUN sépare les deux
> gestes par contrat** — `_settings_modal_footer.html` rend `.btn-primary` « Enregistrer » et
> `.btn-success` « Enregistrer & démarrer », ce dernier OPTIONNEL. C'est **la même séparation que
> la barre de lot** (« Ajouter » vs « Démarrer »), celle qui autorise déjà le geste 14 à tourner
> de jour sur un GPU partagé.
>
> Le scénario ne clique donc jamais `.btn-success` — et il **le vérifie au lieu de s'y fier** :
> si une card passe à `RUNNING` après « Enregistrer », c'est un échec qui nomme la rupture du
> contrat. *Une prudence non mesurée coûte autant qu'une imprudence : elle éteint la question
> qu'elle prétend poser.*

> ⚠ **Élément et lot sont DEUX gestes, pas un** (précision de Fabien, 22/08 — la première version
> de cette table les confondait). Ils n'ont pas la même difficulté, et c'est ce qui les rend
> tous deux intéressants :
> - le **lot** est uniforme *par construction* — ses boutons vivent dans le partial commun
>   `_batch_card.html` (`.batch-duplicate-btn`, `.batch-delete-btn`, `data-batch-id`) ;
> - l'**élément** repose sur une **convention de nommage tenue par discipline** — `.duplicate-btn`
>   et `.delete-btn` sont réécrits dans le gabarit de card de CHAQUE app (`anonymizer/_media_card.html`,
>   `transcriber/_transcript_card.html`, `converter/_job_card.html`…). Vérifié identique sur ces
>   trois, mais rien ne le garantit : c'est exactement l'homogénéité qu'aucune analyse statique
>   ne prouve et qu'un clic mesure.
>
> **À ne pas confondre avec le geste n°7.** Le « bouton primaire » (`primary_btn_id`, déclaré dans
> l'include de la card d'entrée — `btn-generate` avatarizer, `generateBtn` composer,
> `imgGenerateBtn`/`vidGenerateBtn` imager) sert à **créer** un élément quand le dépôt ne suffit
> pas. Dupliquer et supprimer agissent sur un élément **déjà créé**. Trois gestes indépendants.

> Illustration prise sur le vif le même soir : la normalisation `job_id`→`id` de l'**avatarizer**
> n'a **pas pu être prouvée**, parce que `avatarizer.import` SKIPPE (son dépôt joint le fichier,
> c'est le bouton primaire qui crée — geste n°7) et que `avatarizer.ui` n'atteste que la page.
> Le correctif est sûr, il n'est pas *mesuré*. C'est le geste n°7 qui manque, pas le correctif.

### Geste 6 — la SÉLECTION, angle mort du nocturne jusqu'au 2026-08-27

> **Six scénarios coexistaient sans qu'aucun n'emprunte le chemin de la sélection.** `batch_actions`
> clique les **boutons** de la card ; or ce sont `selectItem` / `selectBatch` qui appellent
> `renderItemActions` / `renderBatchActions` et remplissent le volet. Deux défauts sont donc passés
> au travers, **tous deux MUETS** :
> - le contrat **inversé** de `renderBatchActions` — `TypeError` au clic sur une card mère, dans
>   4 apps, **atteint sur le compte de Fabien** (26/08) ;
> - l'**imager** ne déclarait AUCUN des deux rappels : `fillActions` fait `if (renderFn)`, donc le
>   volet restait **vide sans erreur ni journal**.
>
> **Un volet vide ne plante pas** — ce qui ne plante pas ne se signale pas : ni erreur, ni journal,
> ni page rouge. Seule une assertion peut le voir.

**Ce que `<app>.inspector_actions` mesure** — sélectionner une card, puis une card **mère de lot**,
et exiger que `#inspectorActions` porte **au moins un bouton**. Les deux portées sont mesurées
séparément et rapportées séparément : un chemin non mesurable est écrit « NON MESURÉ — *raison* »
et n'emporte jamais l'autre.

**Couverture mesurée le 2026-08-27** (14 apps) : **7 mesurées** (anonymizer, converter, describer,
enhancer, reader, synthesizer, transcriber) ; **3 non mesurables** (avatarizer, composer, imager —
file vide pour le compte de test **et** l'app ne sait pas grouper : c'est le geste n°7 qui manque
là aussi) ; **4 hors périmètre** (converter_01, media_library, model_manager, studio — pas de volet
`#inspectorActions`, apps non portées ou non-files).

**Contre-mesure APRÈS commit** (`--id .inspector_actions,.batch_actions`, 28 scénarios →
**12 OK / 0 échec / 16 skips**, rapport `logs/nightly_tests/nightly_20260827_171014.json`) :
`batch_actions` est mesuré sur **5** apps (anonymizer, converter, describer, reader, synthesizer),
**non mesurable** sur **6** (les 3 ci-dessus + enhancer, transcriber, converter_01) et **hors
périmètre** sur 3.

**Reprise du même relevé le 2026-08-27 au soir, une fois le montage de fixture passé par la voie
de LOT** (§ geste 14 ci-dessous) : **17 OK / 3 échecs / 8 skips** sur les mêmes 28 scénarios —
`.inspector_actions` **10 OK / 0 échec / 4 skips** (`nightly_20260827_190935.json`),
`.batch_actions` **7 OK / 3 échecs / 4 skips** (`nightly_20260827_190507.json`). Les skips sont
**divisés par deux** (16 → 8) et les 8 restants ne disent plus que « surface absente ».
⚠ **Les 3 échecs sont un GAIN, pas une régression** : avatarizer, enhancer et imager n'émettent
pas `['del','dup','start']` sur leur card mère — `actions_communes=True` n'y est pas adopté.
C'était déjà vrai ; c'était seulement **invisible**, caché derrière un skip. Un skip qui devient
un échec est la mesure qui progresse, pas l'app qui recule.

**Les 3 échecs sont SOLDÉS le 2026-08-27 (nuit)** — `actions_communes=True` adopté sur les trois :
`.batch_actions` **10 OK / 0 échec / 4 skips** (`nightly_20260827_235842.json`) et `.batch_import`
inchangé à **9 / 0 / 5** (`nightly_20260827_235409.json`). Les 4 skips restants sont **structurels**
(converter_01, media_library, model_manager, studio — aucune surface de lot), pas des trous d'app.
Le portage a été atomique par app : la card mère émet `data-batch-{delete,duplicate,start}-url`
et les handlers locaux disparaissent dans le MÊME geste, faute de quoi chaque clic postait deux fois.

> ⚠⚠ **Une correction de portage a produit un message d'erreur qui désignait le mauvais maillon.**
> `enhancer.batch_import`, vert une heure plus tôt, est tombé sur
> « *Unexpected token '<', "<!DOCTYPE "... is not valid JSON* ». Le message accuse un **endpoint**
> qui rendrait du HTML — 302 de login, page 500. La cause était **trois lignes de commentaire** :
> `{# … #}` posé sur **deux lignes**. Le lexer de Django n'est pas en DOTALL, donc ce n'est pas un
> commentaire : le texte est **émis littéralement**, ici au milieu de `window.ENHANCER_APP = {…}`
> → `SyntaxError` → l'objet de config n'existe jamais → `fetch(undefined)` retombe sur la page
> courante, qui répond du HTML. Aucun endpoint n'était en cause. **Un message d'erreur nomme le
> lieu où le symptôme SORT, jamais le lieu où la cause ENTRE** — et un défaut de gabarit peut
> ressortir en erreur réseau.
>
> C'est la **8ᵉ récidive** du commentaire multi-ligne. La contre-mesure du jour a fonctionné :
> `manage.py check_templates` a nommé les 3 défauts, fichier et ligne, en une commande — là où les
> sept précédentes se sont payées en heures de diagnostic. Une règle qui demande de se souvenir
> n'est pas un contrôle ; celle-ci l'est devenue.

> ⚠ **Zéro échec ne veut pas dire couvert : 16 des 28 scénarios SAUTENT.** C'est précisément ce
> que ce document appelle prendre une adoption pour un fonctionnement — sauf qu'ici le skip est
> **explicite** : il nomme le maillon manquant (« deux dépôts n'ont créé aucun LOT », « aucune en
> file ») et renvoie à `<app>.import`. Un skip qui dit pourquoi est une **liste de travail** ;
> un skip muet serait un faux vert.

> ⚠ **Le chemin « card mère » n'existe pas sans lot multi-éléments**, et le compte de test n'en
> possédait presque aucun (relevé : **4 lots multi sur 10 apps, tous comptes confondus**). Premier
> passage : 3 OK / 7 « file vide » — le chemin qui portait le contrat inversé restait **non mesuré
> dans un scénario écrit pour lui**. Le scénario monte donc son lot quand il manque, sous une garde
> qui retire en sortie **ce qu'il a créé et rien d'autre** (différence d'ids). Un scénario vert sur
> un chemin non emprunté est exactement ce que ce document appelle une adoption prise pour un
> fonctionnement.

> ⚠ **Cinq défauts d'INSTRUMENT ont été trouvés avant d'accuser une seule app** — trois sur
> `batch_actions` (URLs cherchées sur la mère et non sur les boutons…), deux sur celui-ci :
> les cards filles vivent dans un `.collapse` **replié** (taille nulle → « aucune card en file »
> sur des apps qui en avaient) ; et sur le **reader**, la file **se re-rend seule** (~1 requête/s
> tant qu'un élément est PENDING — 19 requêtes en 4 s au relevé), ce qui **efface le marqueur** posé
> sur la cible et fait reparaître le nœud en pleine animation `wama-fan-in` : Playwright, qui exige
> un élément « stable », tournait jusqu'à expiration. Le scénario tente donc le **clic réel**
> d'abord et, à défaut, un **clic DOM** qui bouillonne jusqu'à la délégation — en le **disant dans
> son détail** (`[clic DOM — …]`). Une mesure faible qui se présente comme forte serait pire que
> pas de mesure.

**La seconde moitié du geste 6 — la DÉSÉLECTION — est mesurée depuis le 2026-08-28** :
**10 OK / 0 échec / 4 skips**, **20 chemins sur 20** (10 apps × card + card mère),
`nightly_20260828_010227.json`. Elle est **greffée** sur `<app>.inspector_actions` et non écrite en
scénario jumeau : le coût d'un scénario de file est le **montage du lot** (10–25 s), jamais les
clics. Ce qui est exigé après le ✕ : volet Actions **vidé** ET surbrillance **retirée** — les deux,
car un seul des deux nettoyages suffit à laisser une **sélection fantôme** (défaut du 22/08), où les
actions du volet désignent un élément que l'utilisateur ne voit plus sélectionné.

> ⚠⚠ **Deux défauts d'instrument de plus — 7 en tout dans cette famille, et toujours avant
> d'accuser une app.**
> - **6ᵉ — un clic réel atterrit au CENTRE de l'élément marqué, pas sur l'élément marqué.** La
>   cible « lot » pouvait être un **conteneur** dont le centre est occupé par un enfant que la
>   délégation IGNORE (bouton, aperçu) : le clic part, rien ne se passe, et l'instrument écrivait
>   « le volet reste VIDE — callback absent » sur le **converter**, seule app à écrire son propre
>   emballage `.batch-group` autour de l'en-tête ET du repli des filles (partout ailleurs,
>   `.batch-group` **est** la card mère). L'app n'avait rien : un clic sur son en-tête remplissait
>   le volet, console vide. `CIBLE` vérifie désormais par `elementFromPoint` que le point de clic
>   résout bien l'hôte visé — on mesure le contrat au lieu de le supposer.
> - **7ᵉ — chercher le ✕ juste après le clic mesure la LATENCE de la requête de détail.** Le ✕ de
>   l'item n'est pas rendu par le clic mais par `fillDetail`, à l'arrivée de
>   `/common/detail/<app>/<pk>/`. On attend son apparition, bornée à 4 s ; l'absence reste un vrai
>   constat.
>
> **Et un vrai défaut d'app, que ces deux-là masquaient** : sur le **transcriber**, un élément créé
> par **fichier de lot** naît `audio=''` (`batch_create`, `transcriber/views.py:1083` au 2026-11-02 — le fichier n'est téléchargé qu'au
> lancement), or sa card ne portait `data-preview-url` que `{% if elem.audio %}`. Sans cette URL,
> `fillDetail` abandonne **avant même d'émettre la requête** : ni volet Infos, ni ✕. Ces éléments
> étaient **sélectionnables et non inspectables**, dans l'app de référence. L'URL est désormais
> portée par la card elle-même. ⚠ **Indexer le DÉTAIL sur une affordance d'APERÇU le rend absent
> partout où il n'y a pas encore de fichier** — c'est la brique commune qui le décide
> (`wama-inspector.js:571`), donc le piège attend chaque app qui diffère son téléchargement.

### Geste 14 (fichier de lot) — il a pris la place du geste 7, qui s'est révélé être un geste GPU

> *(Historique du 27/08 — **soldé le 2026-09-29** par la règle des deux temps : la création ne
> lance plus — `avatarizer/js/index.js:210-211`, « L'élément naît en attente » — et le geste 7 est
> ✅ `<app>.add` au §3. Les numéros de ligne ci-dessous désignent un code qui n'existe plus.
> Relevé le 2026-10-31.)*
>
> **Le plan annonçait le geste n°7.** Il devait débloquer d'un coup `batch_actions` et
> `inspector_actions` sur les trois apps à file vide (avatarizer, composer, imager). En le
> préparant, on a mesuré qu'il **déclenche un traitement** : le composer expédie la tâche DANS sa
> vue de création (`composer/views.py:235`) et l'avatarizer enchaîne `createJob()` puis
> `startJob()` (`avatarizer/js/index.js:253-254`). Seul l'imager crée sans lancer. Le geste 7
> rejoint donc la famille 8-13 — **jamais exécutée par une session** (§4) — et c'est le **fichier
> de lot** qui atteint le même but par la seule voie dont le CONTRAT sépare créer et démarrer :
> `#batchCreateOnlyBtn` crée des éléments PENDING, `#batchCreateAndStartBtn` est l'autre bouton et
> n'est jamais cliqué. ⚠ **Un substitut ne vaut que si son CONTRAT, et pas seulement son effet
> observé, exclut le traitement.**

**Ce que `<app>.batch_import` mesure** — télécharger le gabarit que l'app **publie**, le déposer,
cliquer « Ajouter », et exiger qu'un lot apparaisse en file sans qu'aucun démarrage soit émis. Le
gabarit n'est jamais fabriqué par le scénario : un fichier inventé mesurerait *notre* lecture du
formalisme — trois syntaxes coexistent (balises CLI, tableur à en-têtes, positionnel `|`) — au lieu
de ce que l'app propose réellement à ses utilisateurs.

**Couverture mesurée le 2026-08-27** (14 apps, `nightly_20260827_190038.json`) : **9 OK / 0 échec /
5 skips**. Les 9 apps qui exposent la surface passent (anonymizer, avatarizer, composer, converter,
describer, enhancer, imager, reader, transcriber) ; les 5 skips nomment l'absence de surface —
`show_batch_bar` non déclaré (converter_01, media_library, model_manager, studio), pas de
`batch_template_url` publié (synthesizer).

> ⚠ **Six défauts ont été trouvés en exerçant ce SEUL geste, et aucun n'était visible par lecture :
> tous étaient MUETS à l'écran.**
> 1. **La brique commune ne s'initialisait pas** quand une app l'instancie depuis son propre
>    `DOMContentLoaded` — l'événement était déjà émis et ne repasse jamais. « Ajouter » et
>    « Démarrer » étaient **morts sans une seule erreur console**, sur toutes les apps de cette
>    forme. Corrigé dans la brique (garde `readyState`), jamais dans les apps.
> 2. **La brique jetait le diagnostic du serveur** : un lot refusé ligne à ligne répond
>    `success: true, count: 0, warnings[]` — la page se rechargeait à l'identique, sans un mot.
> 3. **avatarizer** appelait `/avatarizer/undefinedpreview/` (404) et déclarait `batchExts` là où
>    la brique lit `batchExtensions`.
> 4. **anonymizer** routait le `.txt` de lot vers son téléverseur de médias, qui répondait 200 avec
>    une erreur par ligne — dans un `console.warn`.
> 5. **converter** publiait un gabarit dont les cinq lignes d'exemple étaient **commentées** :
>    inerte par construction.
> 6. **`build_batch_template`** posait une ligne d'en-têtes même à UN seul champ — or
>    `_parse_media_lines` ABANDONNE le fichier entier à la première ligne non conforme, et
>    l'en-tête est la première.

> ⚠ **Et trois défauts de l'INSTRUMENT, chacun accusant une app à tort** — les compter à part n'est
> pas une coquetterie : c'est ce qui sépare « l'app est cassée » de « ma mesure est cassée ».
> - La card d'entrée est servie **repliée** par 6 apps sur 9 (`[data-nic-toggle]`) : bouton
>   invisible → lu comme « l'app refuse le lot ».
> - `get_test_user()` appelé sous `sync_playwright` lève `SynchronousOnlyOperation` (la boucle
>   d'événements est installée dans le thread courant) : le montage retombait **en silence** sur le
>   placeholder du gabarit. L'ORM est donc lu depuis un thread ordinaire.
> - La garde « source nue » prenait la syntaxe **à balises** de l'avatarizer pour une colonne unique
>   et détruisait sa ligne d'exemple. Tester les seuls délimiteurs ne suffit pas ; un chemin ne
>   porte jamais de jeton commençant par `-`.

> ⭐ **Une source d'exemple est un PLACEHOLDER, et un placeholder ne mesure qu'à moitié.**
> `https://example.com/photo.png` n'existe pas : les apps qui se contentent de **stocker** la source
> créent quand même l'élément, celles qui la **résolvent à la création** n'en créent aucun (le
> converter télécharge et récolte un 404). Le maillon « un lot apparaît en file » n'y était donc pas
> mesuré — et le verdict aveugle « aucun lot nouveau » ne distinguait pas cette chaîne **saine**
> d'une chaîne cassée. Le montage dépose donc de vrais médias dans le domicile déclaré des entrées
> de l'app, et **des sources DISTINCTES** : deux lignes identiques ne rendent qu'un élément
> (l'aperçu déduplique) — donc un lot unitaire, donc **pas de card mère**, donc l'app accusée à tort.

> ⚠ **Le nettoyage doit retirer les FICHIERS avant les lignes.** `QuerySet.delete()` ne touche aucun
> `FileField` : l'app copie la source dans son dossier d'entrée et cette copie **survit à l'objet**
> — 6 `.wav` retrouvés dans `media/converter/…` avant correction. Un harnais qui laisse des déchets
> dans `media/` finit par mesurer ses propres résidus.

---

### Geste 5 (tout effacer) — le seul geste DESTRUCTEUR, et la seule mesure qui regarde la BASE

**Couverture mesurée le 2026-08-28** (14 apps) : `nightly_20260828_013057.json` donne **8 OK /
2 échecs / 4 skips**, `nightly_20260828_014813.json` après correctifs **10 OK / 0 échec /
4 skips**. Les skips nomment l'absence de surface de file (converter_01, media_library,
model_manager, studio) ; les 2 échecs étaient deux VRAIS défauts d'app, tous deux corrigés
**dans le commun** (voir plus bas).

> ⚠⚠ **Il n'existe pas de version « qui ne touche que ce que le passage a créé ».** Ce n'est pas
> une raison de ne pas mesurer le geste, c'en est une de le BORNER. Deux bornes, et la seconde
> compte plus que la première : il ne s'exerce que sous le **compte de test**
> (`_test_session_key`, ex-`_session_compte_de_test` renommé par `48af0b91`, `ui_smoke.py:888`, ne
> forge jamais de compte — sans lui, **skip**, jamais de repli sur
> un compte réel) ; et **les dix vues `clear_all` filtrent sur `user=`, relevé AVANT le premier
> clic** (10/10). La portée du geste est close par le CODE, pas par la prudence de l'instrument —
> une prudence d'instrument se contourne au premier scénario pressé.

> ⚠⚠ **Il mesure TROIS vérités que rien n'obligeait à coïncider**, et deux d'entre elles ont pris
> une app en défaut :
> 1. **l'écran juste après le clic** — les apps retirent les cards à la main, avec leur propre
>    sélecteur : *l'enhancer ne visait que `[data-id]`, donc la card MÈRE du lot restait affichée
>    jusqu'au rechargement.* Une file qui affiche un lot sans membre MENT ;
> 2. **l'écran après rechargement** — ce que le serveur a réellement supprimé ;
> 3. **la BASE, que nul écran ne montre** — *le converter y laissait son lot vidé.* Sans cette
>    troisième mesure le défaut serait resté vert pour toujours : **un lot sans membre ne rend
>    aucune card, donc rien ne le trahit.** Et ce n'est pas une assertion qui l'a vu d'abord,
>    c'est la **garde de nettoyage** du harnais — celle qui retire en sortie ce que le passage a
>    créé. Après « Tout effacer », elle ne devrait avoir plus rien à retirer : ce compte EST
>    l'assertion, il suffisait de le lire.

> ⭐ **Les deux correctifs sont remontés d'un cran ; aucun n'est resté dans l'app.**
> - Le retrait client est devenu **`WamaQueue.clearCards`** : trois apps avaient trois façons
>   d'avoir raison à moitié — rechargement complet (describer), sélecteur d'app (transcriber,
>   `.synthesis-card`), `[data-id]` (enhancer). Une file contient DEUX natures de cards, celle de
>   l'élément et celle du lot ; un sélecteur qui n'en vise qu'une en laisse une à l'écran.
> - Le lot survivant n'était pas un oubli du converter. **`register_batch_sync` porte l'invariant
>   « un lot sans membre n'existe pas »** pour les dix apps — mais les dix appels ne citaient que
>   des modèles de **LIAISON**, si bien que la forme à **FK DIRECTE** (converter, seul de son
>   espèce) restait *structurellement* hors de portée. Rien dans la fonction ne l'exigeait :
>   **seul l'USAGE s'était restreint.** Le signe était là depuis longtemps — sa jumelle GÉNÉRÉE
>   (`converter_01`) avait reçu la rustine à la main dans sa propre vue. ⚠⚠ **Une app générée qui
>   corrige localement ce que le substrat devrait porter est un aveu de trou dans le substrat.**

> ⚠ **Et généraliser une brique a son propre effet de bord : `register_batch_sync` alimente
> `SYNCED`, un registre de MESURE que le manifeste publie tel quel** (`processing.batch_link_model`,
> relu par le gabarit `apps_gen`). Y faire entrer un modèle d'ÉLÉMENT n'aurait rien cassé à
> l'exécution — ça aurait rendu FAUX ce que l'app déclare d'elle-même, et régénéré un appel erroné.
> D'où `direct_fk=True` : la forme est **déclarée**, pas devinée, et elle en tire ses deux
> conséquences (hors registre de liaison, `post_delete` seul — un élément est ré-enregistré à chaque
> tick de progression, or seule une suppression peut vider un lot).
> ✅ *(relevé du 2026-12-26 : le générateur écrit la forme directe (`apps_gen.py`, `direct_fk=True`,
> garde `tests_codegen_lot`).)* **Reste dû** : le manifeste ne sait pas encore déclarer la forme
> directe, donc une app générée
> sur ce patron ne rebranchera pas l'invariant toute seule — le trou de `converter_01` est comblé
> pour l'app existante, pas pour la prochaine.

---

## 3bis. Matrice des ACTIONS DE CARD — relevé exhaustif (2026-08-23)

> Demandée par Fabien après une soirée de découvertes au coup par coup : « établir la liste
> exhaustive de toutes les actions communes ou proposables au commun ». Elle remplace
> l'archéologie — un bouton, un test rouge, une enquête — par **une passe unique**. Hors
> périmètre pour l'instant, à sa demande : modales de réglages et inspecteur.

| Action | Nature | Brique commune | Graphies relevées | Uniformité |
|---|---|---|---|---|
| **⧉ Dupliquer** | POST via JS | ✅ `queue-actions.js` | `.duplicate-btn[data-duplicate-url]` | **12/12** |
| **🗑 Supprimer** | POST via JS | ✅ *depuis le 2026-08-22* | `delete-btn` (6) · `job-delete-btn` (converter ×2) · `btn-delete-job` (avatarizer) · `js-audio-delete` + `js-delete-enhancement` (enhancer) · `video-delete-btn` (imager vidéo) · `data-action="delete"` (reader) | **6/11 porté** (23/08 : converter, synthesizer, transcriber, enhancer ×2, reader) |
| **▶ Cycle** | POST via JS | ✅ `wama-cycle-button.js` | `.wama-cycle-btn` | **12/12** — re-mesuré le 2026-08-23 |
| **⚙ Paramètres** | ouvre une modale | ✅ *depuis le 2026-08-23* — `queue-actions.js` tient le bouton et la délégation, l'app déclare son ouvreur (`onSettings`) | `.settings-btn[data-id]` | **11/11 porté** (+ le jumeau bac à sable) |
| **⬇ Télécharger** | lien, **ou split ▾ si N formats** | ✅ *depuis le 2026-08-23* — `common/_download_button.html` + tag `download_button` (ex-`bouton_telecharger`, renommé le 2026-08-30 — `wama_actions.py:18`, relevé le 2026-10-31) ; la FORME se déduit de `export_formats` déclaré au catalogue | `.download-btn` dans le partial commun | **12/12** |
| **✏ Éditer** | ouvre une page/vue | ~~❌ *aucune* — **1 seule implémentation**~~ ✅ *depuis le 2026-10-10* — tag `surface_button` (`wama_actions.py:484`), déduit de la surface déclarée (`<app>/surfaces.py`) — relevé le 2026-10-31 | `.edit-btn` (anonymizer, composer, transcriber) | ~~1/12 — à généraliser~~ 3 apps (celles qui déclarent une surface d'édition) |

> ⚠⚠ **2026-11-02 — un bouton uniforme ne dit rien de son EFFET** (question de Fabien : *« comment
> c'est possible qu'on ait des divergences de comportement sur un code qui a déjà été porté et qui
> est censé être commun ? »*). La ligne ⧉ dit « 12/12 » : vrai pour le BOUTON et sa brique JS.
> Côté serveur, chaque app écrivait sa vue autour de la brique `duplicate_instance` — la brique
> copiait, la VUE décidait où ranger la copie : quatre règles pour dix apps (sœur dans tout lot,
> dans un vrai lot seulement, jamais, aucun lot). Les trois grilles étaient vertes : le critère
> `duplicate_instance` cherchait le MOT dans `views.py`, et `<app>.duplicate_delete` ne comptait que
> « la file grandit d'une card » — il DÉPLIAIT même le lot de deux né d'une card seule, l'accommodant
> au lieu de le dire. Soldé : les gestes d'une card par la fabrique (`ROUTE §11 #42` ④, R200/R201),
> le critère `element_views_common` qui exige la vue de la fabrique, et le scénario qui juge où la
> copie atterrit (`_copy_placement_verdict`). ⭐ *« Porté » voulait dire « appelle la brique » ; le
> geste n'est commun que si la VUE l'est.* Les 34 critères qui ne cherchent qu'un mot sont passés
> au même crible le jour même (`ROUTE §11 #45`) : 21 désignent un gabarit ou une déclaration inclus
> tels quels, 13 une brique appelée depuis une vue de l'app — quatre recopiaient la page d'une
> file (card rendue seule, gabarit de lot, orphelins, file du converter), portées (R207), et leurs
> critères mesurent désormais l'APPEL.
>
> ⚠⚠ **CE TABLEAU S'EST TROMPÉ QUATRE FOIS, TOUJOURS DANS LE MÊME SENS — il SOUS-ESTIME.**
> ⚙ : avatarizer donné pour « rien » alors qu'il avait `btn-settings-job`, et enhancer absent de
> la table avec ses DEUX graphies. ▶ Cycle : annoncé **2/10**, mesuré **12/12** — les douze cards
> incluent le partial commun ET appellent `WamaCycleButton`. La cause est commune aux quatre :
> **un relevé par motif de texte hérite des angles morts du motif choisi**, et un chiffre bas
> n'attire pas la contradiction alors qu'un chiffre haut l'attirerait. Corollaire de méthode :
> **ne jamais planifier depuis cette table sans re-mesurer la ligne qu'on s'apprête à traiter** —
> c'est ce qui a failli faire porter une brique de cycle déjà adoptée partout.
>
> ⚠ **La ligne ⚙ a été RÉÉCRITE le 2026-08-23, et son relevé initial était FAUX sur
> deux points** — les deux dans le même sens, celui qui sous-estime la divergence :
> - **avatarizer n'avait pas « rien »** : il avait `btn-settings-job`, seule graphie des six à
>   inverser l'ordre des mots (`btn-settings-*` au lieu de `*-settings-btn`). Un relevé qui
>   cherche un suffixe ne la voit pas — et c'est ainsi qu'elle a été classée « absence ».
> - **enhancer manquait entièrement de la table** : ses DEUX familles de cards portaient
>   `js-open-settings` et `js-audio-settings`.
>
> Total réel : **six graphies pour dix apps** — exactement le compte de la suppression, pour
> exactement la même raison. La leçon n'est pas « le relevé était bâclé » : c'est qu'**un relevé
> par motif de texte hérite des angles morts du motif choisi**. Ce qui a corrigé la table n'est
> pas une relecture, c'est le scénario `<app>.settings` qui ÉNUMÈRE les classes réellement
> présentes dans la page et les rapporte à chaque passage.

**Le motif est sans exception, et c'est le résultat principal de ce relevé :**

| état de la brique | conséquence observée |
|---|---|
| brique **et** adoptée | **uniformité totale** (dupliquer, paramètres, supprimer, télécharger : 12/12 le 23/08) |
| brique mais **non adoptée** | l'adoption est le chantier, le nommage tient (cycle, 2/10) |
| **pas de brique** | **divergence** (supprimer et paramètres : 6 graphies chacun, avant leur brique) |
| l'action est un **lien** | aucune brique n'est requise — un `<a href>` n'a rien à déléguer |

> **La divergence n'est jamais une négligence de style : c'est la trace d'une brique absente.**
> Corollaire pratique — on ne « corrige pas un nommage », on crée la brique qui le rend inutile
> à discuter.

### Ce que la brique ⚙ a coûté au commun AVANT d'exister (mesuré le 2026-08-23)

La divergence ne reste pas dans les apps : **elle est facturée au substrat**. Le `cardSettings`
par défaut de `wama-inspector.js` devait porter en dur l'UNION des graphies —

```js
card.querySelector('.settings-btn, [data-action="settings"], .btn-settings-job, .job-settings-btn')
```

— une **liste de noms d'apps écrite dans une brique commune**, qu'il fallait allonger à chaque
app qui inventait la sienne (et qui, de fait, était déjà incomplète : `video-settings-btn` et
`js-audio-settings` n'y figuraient pas). Après portage elle se lit `.settings-btn,
[data-action="settings"]`. **C'est le meilleur indicateur qu'une brique manque** : quand le
commun se met à énumérer des apps, il compense une brique absente.

### Ce que la brique ⚙ partage, et ce qu'elle ne partage pas

⚙ n'est **pas** un POST : dupliquer et supprimer SONT l'action (une URL, un POST), ⚙ ne fait
qu'ouvrir une modale dont le contenu appartient à l'app. La brique prend donc exactement ce qui
divergeait — **la graphie du bouton et la délégation du clic** — et l'app déclare son ouvreur en
une ligne, comme `wama-cycle-button.js` le fait déjà pour ▶. Deux hooks déclarés couvrent les
spécificités légitimes sans une seule condition d'app dans la brique :

| hook | pourquoi il existe |
|---|---|
| `onSettings(fn, {within})` | `within` scope l'ouvreur à un type de card — c'est ce qui permet aux **deux familles de cards de l'enhancer** (audio / amélioration) de partager `.settings-btn` sans se marcher dessus |
| `onDeleted(fn)` | suite après suppression **au lieu du rechargement** — sans lui, porter le transcriber aurait été une RÉGRESSION (il retire la card sans recharger, désélectionne l'inspecteur, arrête le polling) |

### Nommage canonique retenu

`.<action>-btn` + `data-<action>-url` pour l'élément, `.batch-<action>-btn` pour le lot — c'est
déjà ce que fait le couple `duplicate-btn`/`batch-duplicate-btn`, seul modèle qui ait produit de
l'homogénéité. On généralise le précédent qui marche, on n'invente pas une convention de plus.

⚠ **Une tension à trancher** : le bouton de cycle s'appelle `.wama-cycle-btn`, préfixé du nom de
sa brique, là où la famille dit `.<action>-btn`. Le renommer touche une brique **déjà adoptée**
par 2 apps ; ne pas le renommer laisse une exception dans la convention. À décider — ne pas
laisser dériver par défaut.

---

### Geste 14 (« Envoyer vers ») — le seul import qui ne PART PAS de l'app

**Couverture mesurée le 2026-08-28** (14 apps) : `nightly_20260828_113239.json` donne **8 OK /
3 échecs / 3 skips** ; après correctif, `nightly_20260828_114102.json` donne **8 OK / 0 échec /
6 skips**. Les 3 skips nouveaux ne sont PAS une disparition du problème — ils le **nomment** :
trois apps n'ont pas d'importeur, et le scénario le dit en toutes lettres après l'avoir vérifié
à l'écran.

**Ce que le scénario mesure** — le geste complet, et pas son point d'arrivée : déposer un témoin
dans le dossier temporaire du compte de test, ouvrir la page de l'app (le gestionnaire de fichiers
**n'a pas de page à lui**, c'est un volet gauche que `base.html` inclut partout), déplier l'arbre,
**clic droit** sur le témoin, survoler « Envoyer vers… », cliquer le libellé de l'app — puis exiger
qu'un élément apparaisse. Le fichier importé est retiré avec la ligne. *(Depuis le pointage du
2026-09-23, un témoin déjà dans l'arbre de l'utilisateur n'est plus COPIÉ mais désigné —
`MEDIA_STORAGE_TIERING §Cible` ; le geste et sa mesure sont inchangés.)*

> ✅ **`transcriber.send_to` sautait chaque nuit — CAUSE TROUVÉE ET CORRIGÉE le 2026-09-26.**
> L'inventaire des moteurs du transcriber prenait **38,5 s à froid** (0 s ensuite, ce qui le rendait
> invisible) : `QwenASRBackend.is_available()` appelait `find_spec('transformers.models.qwen3_asr')`,
> et **`find_spec` d'un nom POINTÉ importe ses paquets parents** — transformers en entier, **34,1 s
> mesurées**, alors que le commentaire du code promettait « sans importer transformers ». La page
> demande cet inventaire au chargement : sa réponse restait en vol ~40 s à chaque expiration du
> cache d'une heure, donc la navigation n'atteignait jamais le repos réseau. Sonde refaite sans
> aucun import (`find_spec` sur la RACINE + existence du dossier de l'architecture sur le disque) :
> **38,5 s → 0,04 s**, mêmes verdicts, transformers absent de `sys.modules`. Scénario rejoué avec
> le cache VIDÉ : **OK en 7,7 s**. Gardes dans `tests_backend_inventory` — une de FORME sur tout le
> parc (aucune sonde de disponibilité n'interroge un nom pointé, contre-éprouvée avec un moteur
> fautif jetable) et une de COMPORTEMENT en sous-processus (transformers non importé, sonde sous
> budget). ⚠ Le budget de la seconde a d'abord mesuré le `django.setup()` du sous-processus (46 s) :
> *un budget de temps doit chronométrer le geste, pas son décor.*
>
> **Le motif du skip, lui, était faux** — et c'est la seconde leçon : il disait « navigateur/serveur
> indisponible » alors que le serveur répondait. Les **7 sites** qui le recopiaient passent par une
> brique, `_motif_skip`, qui distingue un **délai de navigation** (« la page a répondu mais n'a
> jamais atteint le repos réseau : `<url>` — une requête reste EN VOL ») d'une indisponibilité.
> *Deux fois, ce motif a détourné le regard du coupable : 14 faux « serveurs indisponibles » le
> 22/08, et ce saut nocturne pendant des semaines.*
>
> <details><summary>Le relevé qui a mené à la cause (conservé : c'est la démarche, pas l'anecdote)</summary>
>
> Mesuré le 2026-09-26 sur le live après relance, **deux fois sur deux**. Le skip dit « navigateur/serveur
> indisponible » ; la cause est ailleurs : `page.goto('/transcriber/', wait_until='networkidle')`
> dépasse 45 s, et **une seule requête est en vol au moment du dépassement — `/transcriber/backends/`,
> depuis 42,4 s**. La même navigation sur `/converter/` atteint le repos en **3,1 s**. ⚠ Et ce n'est
> **pas** la lenteur de la vue : cette adresse répond en **2 ms** à `curl`, à froid comme à chaud
> (`views.get_backends` met en cache une heure) ; en `wait_until='domcontentloaded'` puis 20 s
> d'attente, aucune requête ne reste en vol et le repos EST atteint. Les trois pages comparées
> émettent le même volume de sondages. La question ouverte est donc : pourquoi cette requête n'est
> jamais close CÔTÉ NAVIGATEUR alors que le serveur a répondu. *Un skip nomme ce qu'on a vu : ici,
> il nommait ce qu'on avait supposé.*
>
> La suite du relevé a tranché : la **PREMIÈRE** requête après expiration du cache pendait, les
> suivantes répondaient en 2 ms — mes deux premiers `curl` mesuraient un cache que mon propre
> navigateur venait de remplir. *Une mesure « à froid » qui suit une mesure « à chaud » n'est pas
> froide.* Chronométrage par moteur ensuite : whisper 0,0 s, vibevoice 0,0 s, **qwen_asr 34,6 s pour
> répondre NON** — puis, dans la sonde, `missing_packages()` 0,0 s contre `find_spec` du nom pointé
> **34,1 s**. Le coupable était nommé, et la page ne l'avait jamais dit.
>
> </details>

> ⚠⚠ **Le geste a DEUX moitiés, et elles étaient bâties sur des sources différentes.** Le MENU se
> construit chez le client depuis `WAMA_APP_CATALOG.input_extensions` — la déclaration de l'app,
> injectée pour les **13** entrées du catalogue. La RÉCEPTION se validait chez le serveur contre un
> `valid_apps = [...]` **écrit à la main** dans `api_import_to_app` (**10** apps), puis dispatchait
> par une chaîne `if/elif` — une TROISIÈME liste. Rien n'obligeait les trois à coïncider, et
> l'écart ne produisait qu'un **toast rouge** : `avatarizer`, `composer` et `converter_01` étaient
> **offerts puis refusés** (`400 {"error": "Invalid app: …"}`). Aucune erreur console, aucun log,
> aucune trace dans la grille d'adoption — le critère `filemanager_import` est vert **10/10**.

> ⚠⚠ **Un test qui aurait posté sur l'endpoint ne l'aurait JAMAIS vu.** Il faut passer par le
> menu, c'est-à-dire par le geste : le défaut ne vit dans aucune des deux moitiés, il vit dans
> leur **désaccord**. C'est la forme de défaut qu'aucune lecture de code app par app ne trouve.

**Le correctif est remonté d'un cran, comme au geste 5** — `filemanager.views.IMPORTERS` est
désormais **le dispatch lui-même** (app → fonction) : on ne peut plus déclarer une app recevable
sans lui donner son importeur, ni écrire un importeur qui ne soit pas atteint. Et
`receivable_apps()` alimentait le menu (`sidebar.html` → `window.WAMA_FILEMANAGER_IMPORTERS`), que
`filemanager.js` croisait avec le catalogue : **le menu ne peut plus proposer ce que le serveur
refuse.** Les trois listes n'en font plus qu'une.

> ⭐ **2026-09-14 — la dérivation elle-même passe au SERVEUR.** Le croisement vivait chez le client
> pour l'arbre et chez le serveur pour les cards (`common/services/send_to.py`, 08/09) : deux
> dérivations des mêmes conditions, et celle du client ne vérifiait pas l'**accès** à l'app. L'arbre
> interroge désormais le même résolveur (`common:api_envoyer_vers_chemins`) ; la liste publiée par
> `sidebar.html` et sa balise sont retirées. Une sélection mêlée est rendue en **partiel annoncé**
> (« Converter (2/3 fichiers) ») ; la sortie d'une card reste en tout-ou-rien.

> ⭐ **Fermer une divergence, c'est aussi la garder fermée.** Le scénario ne se contente pas de
> sauter les apps sans importeur : il ouvre quand même le menu et vérifie qu'elles en sont
> **ABSENTES** — un échec si l'une réapparaît. Sans ce contrôle inverse, le correctif tenait
> jusqu'au prochain ajout d'app, et rien ne l'aurait dit.

> ✅ **2026-12-26 (`aed13b7e7`)** : avatarizer et composer n'ont toujours pas d'importeur — un fichier seul n'y
> crée rien —, mais ils sont OFFERTS pour le joindre à leur card (`send_to.attaching_apps`) ; `<app>.send_to` suit
> l'envoi jusqu'au port au lieu de se sauter. ⏳ Une card qui rend son fichier à la demande
> (`format_destinations` : le Transcriber) et un dossier ne proposent pas encore ces deux apps. ✅ Le même jour,
> les sorties d'une card partent DÉCODÉES (`sorties_de`) : un résultat au nom accentué ou à espace n'était
> trouvé par aucune app.
>
> **État au 2026-10-31 (mesuré)** : avatarizer et composer restent sans importeur (contrat
> d'import PAR RÔLE, `CARD_DESIGN §11.8` ; absents d'`IMPORTERS`, `filemanager/views.py:1888-1899`) ;
> ✅ `converter_01` fermé le **2026-08-30** — l'importeur d'une jumelle est DÉRIVÉ de sa source
> (`importer_for`, l.1902-1919). Le paragraphe ci-dessous est l'état du 28/08.

✅ *(soldée, cf. la note ci-dessus)* **Dette nommée par les 3 skips** : `avatarizer`, `composer` et `converter_01` ne
mentent plus, mais n'ont toujours pas d'importeur. Les deux premières sont **prompt-primaires**
(le fichier y est une RÉFÉRENCE — voix à cloner, mélodie), et la troisième est une app **GÉNÉRÉE**
dont l'importeur devrait venir du gabarit, pas d'une ligne écrite à la main — **même trou de
substrat que la rustine `clear_all` de `converter_01`** (geste 5).

---

### Geste 14 (« URL ») — le seul geste qui fait SORTIR le serveur, et la sortie est GARDÉE

**Couverture mesurée le 2026-08-28** (14 apps) : `nightly_20260828_122226.json` donne **2 OK /
0 échec / 12 skips**. Le chiffre est maigre et il est **honnête** : la contrainte n'est pas
contournable, et c'est elle qui fait tout l'intérêt du scénario.

> ⚠⚠ **« Témoin local » et « l'app télécharge » s'excluent PAR CONSTRUCTION.** `url_guard`
> (posé le 2026-08-22) refuse toute cible de bouclage, privée, lien-locale ou réservée. Un
> nocturne ne peut donc pas à la fois rester hors réseau et voir une app remplir un élément
> depuis une URL. Le scénario **ne contourne pas** la garde — `WAMA_URL_GUARD_ALLOW_PRIVATE`
> reste non posé, et cet hôte EST le serveur vivant. Il publie son témoin sous `MEDIA_URL`
> (`/media/users/<id>/temp/…`, servi sans authentification, mesuré) et **lit ce que chaque app
> en fait**. La garde cesse d'être une gêne : elle devient la propriété mesurée.

**Trois familles, lisibles dans les résultats** — et elles ne se déduisent pas du code, elles se
constatent au clic :

| famille | apps | ce que le scénario voit |
|---|---|---|
| **URL différée** (l'URL entre au pipeline de lot, le téléchargement a lieu au démarrage) | `transcriber`, `describer` | ✅ un élément apparaît, **sans aucune sortie réseau** |
| **URL résolue à l'import** (le serveur télécharge tout de suite) | `anonymizer`, `converter`, `enhancer` | ⊘ la garde REFUSE le témoin de bouclage — **skip qui atteste que la garde est ARMÉE sur ce chemin** |
| **champ sans bouton** (l'URL part avec le bouton primaire, geste GPU) | `composer`, `imager`, `avatarizer` | ⊘ skip nommé — hors session |

> ⚠ **Constat corrigé le 2026-10-13 (mesuré au code, `MEDIA_STORAGE_TIERING §8.2` note 7)** —
> la table ci-dessus est l'état du jour où le scénario a été écrit. Déjà avant ce 13/10, le code
> ne la suivait plus : `anonymizer` et `enhancer` passaient par le pipeline de lot (URL différée,
> régime « au lancement »), seul le `converter` téléchargeait dans la requête. **Depuis le 13/10,
> les dix apps ont un seul fonctionnement** : l'élément est créé avec sa source, et le
> téléchargement part AUSSITÔT, hors requête (`common.ingest_source`, file `default`). Pour le
> scénario : le maillon « un élément apparaît » est mesurable pour TOUTES les apps à bouton
> (converter compris) ; le témoin de bouclage est refusé par la garde **dans la tâche de fond**
> — l'Entrée de la card dit « Échec du téléchargement : Cible interdite (adresse de bouclage) ».
> ⚠ Le contrôle anti-SSRF « un fichier s'est-il rempli ? » lit désormais un téléchargement
> ASYNCHRONE : lu trop tôt, il conclurait « rien » sur une app qui contournerait la garde. Toutes
> les voies passent aujourd'hui par `ensure_local_input` (garde commune, redirections comprises) ;
> durcir le scénario (attendre la fin de la tâche avant la mesure) reste à faire.

> ⚠⚠ **Le cas qui justifie le scénario à lui seul : une app qui RÉUSSIT.** Si un `FileField` se
> remplit depuis `127.0.0.1`, l'app n'appelle pas la garde commune — c'est une **SSRF**, et c'est
> un **ÉCHEC**, pas un succès du geste. Le scénario ne le déduit pas du code : après fermeture du
> navigateur et avant le nettoyage, il compare la **taille sur disque** des fichiers des objets
> neufs à celle du témoin. Aucune app ne l'a fait ce jour-là — mais rien d'autre ne le verrait.

> ⭐ **MUET et MOTIVÉ ne sont pas la même chose, et l'écart est tout le verdict.** Premier jet :
> l'avatarizer était compté en ÉCHEC parce que son clic n'émet aucune requête. Lecture faite, son
> bouton URL **proxie** vers le bouton primaire et affiche « URL prise en compte — choisissez
> aussi l'avatar » : la chaîne a tourné jusqu'à un refus **délibéré**. Un bouton qui ne dit RIEN
> reste un défaut (la brique commune l'a rendu, rien ne l'écoute) ; un bouton qui explique est un
> skip. C'était l'instrument qui confondait « rien ne se passe » et « on m'a expliqué pourquoi ».

#### ⚠⚠ Le défaut d'instrument qui ne se voit QU'EN CHARGE : ce scénario a accusé l'anonymizer d'un « défaut muet » qui n'existe pas

Trouvé le 2026-08-28 à la **première passe COMPLÈTE** depuis la livraison du geste 14
(`nightly_20260828_17…`) : `anonymizer.url_import` rendait **ÉCHEC** — « le bouton est offert, le
clic n'émet AUCUNE requête, l'app ne dit RIEN : rien ne les écoute ». Le **même scénario joué seul**
trouve l'app parfaitement câblée (le POST part, la garde SSRF le refuse). Le dépôt n'avait pas
bougé entre les deux : c'est la **mesure** qui mentait — et elle mentait en **nommant un défaut
précis dans une app précise**, ce qui aurait envoyé quelqu'un chercher un bug inexistant.

> ⚠⚠ **`networkidle` dit que le RÉSEAU s'est tu, pas que le JS a fini.** Le scénario cliquait après
> `wait_until='networkidle'` + un délai **fixe** de 1,2 s. Sous la passe complète — 158 scénarios
> sérialisés, Chromium relancé à chaque fois — le clic tombait **avant** que l'app n'ait lié son
> écouteur : l'élément existe, le clic réussit, rien ne part. C'est le pendant exact du « une
> mesure faible qui se dit forte est pire que pas de mesure » (27/08), à ceci près qu'ici la
> faiblesse ne se voyait qu'**en charge**.

> ⭐ **On ne rallonge pas le délai — on prend un signal DÉTERMINISTE.** Allonger un délai fixe ne
> corrige rien, ça **déplace** la panne vers une machine plus chargée. La brique commune
> (`initUrlImport`, `wama-app-base.js`) désactive le bouton et y met un spinner **dès l'entrée dans
> `submit()`**, avant tout POST : un bouton qui **bouge** a une chaîne, un bouton **inerte** n'a
> rien qui l'écoute. Le verdict négatif s'appuie désormais là-dessus, plus une **seconde tentative
> espacée** — c'est la deuxième absence de réaction qui accuse, jamais la première.

> ⚠ **L'erreur faite en chemin, gardée parce qu'elle EST la leçon.** Le premier correctif ne
> regardait que les mutations d'un `MutationObserver`. Il a manqué la réaction et a voulu
> recliquer : Playwright a **expiré** parce que le bouton était **désactivé** — c'est-à-dire en
> pleine réaction. L'instrument prenait la preuve du succès pour une preuve d'échec. D'où une
> détection **non exclusive** (mutation **ou** `disabled` **ou** spinner **ou** bouton disparu) et
> une reprise **conditionnée** à un bouton encore actif.

Troisième issue, qui n'existait pas avant : « le bouton **réagit** mais rien n'est observable »
devient un **skip motivé**, pas un échec. Confondre « rien ne se passe » et « la chaîne est partie
sans laisser de trace mesurable ici » était la faute d'origine — la même que le cas avatarizer
ci-dessus, un cran plus bas.

**Ce que la preuve exige** : le run isolé n'a jamais échoué, il n'aurait donc rien prouvé. Seule la
**repasse complète** l'atteste — **92/158 OK, 2 échecs → 92/158 OK, 1 échec** (`rights_anonymous`
seul), `anonymizer.url_import` revenu à son skip de garde SSRF.

#### ⚠⚠ Le défaut d'instrument le plus large trouvé jusqu'ici : le harnais mesurait la page où il ATTERRISSAIT

`page.goto` **suit les redirections** et rapporte le statut de la page d'**arrivée**. Le contrôle
`if resp.status != 200` — écrit **onze fois** dans `ui_smoke.py` — laissait donc passer un `302`
vers l'accueil en le lisant « HTTP 200 ». Or `accounts.middleware.AppAccessMiddleware` redirige
vers l'accueil toute app hors des droits du compte, et **`converter_01` n'est pas dans les droits
du compte de test** (`model_manager` non plus).

Conséquence mesurée : **les 7 scénarios de `converter_01` ont rendu 7 raisons FAUSSES**, toutes
affirmatives sur une surface jamais atteinte — « `show_url` non déclaré », « aucune card d'entrée
sur cette surface », « pas de volet `#inspectorActions` », « aucune barre de détection de lot »…
— et `converter_01.ui` concluait **« page OK (HTTP 200, 0 erreur JS, 4 onglets parcourus) »**.

> ⭐ **Une app entière était invisible au nocturne, qui la déclarait saine.** C'est pire qu'un
> trou de couverture : un trou se voit dans un compteur, celui-ci se **déguisait en mesure**.

Correctif : `_verdict_d_arrivee()` compare le chemin **atteint** au chemin **demandé**, une seule
fois, pour les douze points d'entrée (les onze `page.goto` de scénario **et** `_exercise_page`, qui
referme son navigateur avant de rendre la main — d'où la séparation du verdict et de la page
vivante). Il distingue deux natures que rien n'obligeait à se ressembler : un refus de **DROITS**
est un **skip nommé** (le compte de test n'a pas accès à l'app — ce n'est pas un défaut de l'app),
une redirection **sans motif de droits** est un **ÉCHEC** (la page devrait s'ouvrir).

#### ⚠⚠ Le second défaut d'instrument le plus large : `<app>.ui` naviguait en VISITEUR ANONYME

Le scénario le plus ANCIEN du harnais — celui qui ouvre chaque app, compte ses erreurs JS et
parcourt ses onglets — appelait `browser.new_page()` : aucun contexte, aucun cookie, donc **aucune
session**. Il mesurait 14 apps **sans être connecté**, depuis toujours.

Personne ne l'avait remarqué, et la raison est instructive : **11 apps sur 14 rendent exactement
la même page à un visiteur anonyme**. Le scénario « marchait » — en mesurant de chaque app la
variante la plus VIDE : ni file, ni données d'utilisateur, ni session. Les trois autres disent ce
que la mesure anonyme coûtait :

| app | ce que voyait le harnais anonyme | ce qu'il voit connecté |
|---|---|---|
| `studio` | la page de **login** (comptée « page OK ») | la page de l'app |
| `model_manager` | la page de **login** | ⊘ skip : l'app n'est pas dans les droits du compte de test |
| `converter_01` | la page de l'app, **ouverte** | ⊘ skip : **fermée** une fois connecté |

> ⚠⚠ **`converter_01` s'ouvre en ANONYME et se ferme une fois CONNECTÉ.**
> `AppAccessMiddleware` ne garde **que les utilisateurs authentifiés** : un visiteur sans session
> n'est jamais confronté à `accessible(user, …)`. **Se connecter y fait donc PERDRE l'accès à une
> page que le visiteur voit.** Aucune mesure anonyme ne pouvait rencontrer ça — c'est le
> renversement exact de ce qu'une garde de droits est censée produire.

Correctif : `_exercise_page` prend un `jeton` de session et navigue en `new_context()` + cookie,
comme les scénarios récents. Sans compte de test disponible, il **skippe** — une page mesurée en
visiteur n'est pas la page de l'app.

**Second effet, invisible avant la connexion** : la console du navigateur dit
« Failed to load resource: … 403 » et **ne nomme jamais l'URL**. Sept apps échouaient sur ce
message opaque. En enregistrant nous-mêmes les `response`, la cause est unique et nommable :
**`/model-manager/api/models/db/` refusé 403 SEPT FOIS** — le compte de test n'a pas
`model_manager`, et sept pages d'app appellent cette API. Le harnais distingue donc désormais
deux natures que rien n'obligeait à se ressembler : un refus sur les URLs **d'une autre app** est
une propriété du COMPTE (caveat nommé dans le détail, pas un échec), un refus sur les URLs de
**l'app mesurée** est un défaut.

> ⭐ **La surface d'une app dépend des droits qu'on a sur une AUTRE.** Sept apps sont
> silencieusement DÉGRADÉES pour tout compte sans `model_manager`, et rien à l'écran ne le dit.

État après correctif (`nightly_20260828_130723.json`) : **12/14 OK, 0 échec, 2 skips** — les deux
skips étant `converter_01` et `model_manager`, chacun nommant sa raison de droits.

---

### Geste 14 (import de DOSSIER) — le dernier quart, et le seul geste dont une part est hors d'atteinte de TOUT harnais

**Couverture mesurée le 2026-08-28** (14 apps) : `nightly_20260828_132522.json` donne **7 OK /
0 échec / 7 skips**. Avec lui, **le geste 14 est ENTIER** : fichier de lot, URL, « Envoyer vers »,
dossier.

Le geste réel — cliquer « importer un dossier », choisir un dossier dans le sélecteur du
**système**, laisser le navigateur l'aplatir — traverse une surface qu'aucun harnais ne pilote :
la **boîte de dialogue native**. Ce qui reste se scinde en deux moitiés, mesurées **séparément
parce qu'elles cassent séparément** :

| moitié | ce qui est exercé | verdict |
|---|---|---|
| **A. la traversée** | `WamaFolderImport.collect` — le code de PRODUCTION — sur un arbre synthétique de 4 fichiers sur 3 niveaux, servi en **deux lots** (`readEntries` rend par paquets, et la boucle jusqu'au lot vide est la seule partie non triviale de la brique) + le **repli plat** d'un navigateur sans `webkitGetAsEntry` | 7/7 |
| **B. le câblage de l'app** | un **vrai dossier imbriqué** posé sur l'`<input webkitdirectory>` — un témoin à la racine, un dans un sous-dossier — et c'est la **BASE** qui compte les éléments, jamais les cards | 7/7 : **2 fichiers → 2 éléments** partout |

> ⚠⚠ **Une limite d'instrument s'ÉPROUVE — écrite de tête, elle affaiblit le scénario par
> avance.** Ce document et le code portaient tous deux la réserve « Playwright ne renseigne pas
> `webkitRelativePath` », qui condamnait la moitié B à ne jamais voir d'arborescence. **Elle est
> FAUSSE.** Le premier run l'a dit en une ligne, et l'inverse : sur un input `webkitdirectory`,
> `set_input_files` **refuse une liste de fichiers et exige UN DOSSIER**, qu'il traverse lui-même
> — `webkitRelativePath` compris (vérifié : `racine/a.txt`, `racine/sous/b.txt`,
> `racine/sous/profond/c.txt`). C'est la faute du 27/08 prise à l'envers : au lieu d'une mesure
> faible qui se dit forte, une mesure forte qu'on s'était interdite.

> ⭐ **Le témoin du fond du dossier est ce qui sépare deux gestes différents.** Poser deux
> fichiers côte à côte ne distingue pas « l'app lit un input multiple » de « l'app reçoit un
> DOSSIER ». Un des deux témoins vit donc dans un **sous-dossier** : un câblage qui ne prendrait
> que le premier niveau rendrait `1 élément pour 2 fichiers`, et c'est un ÉCHEC.

**Les 7 skips nomment la dette, ils ne l'excusent pas** — la brique est montée globalement dans
`base.html` ; il manque **une ligne** (`folder_input_id=`) sur la card d'entrée commune de
`avatarizer`, `composer`, `imager`, `media_library`, `studio`. C'est exactement ce que la grille
appelle `recursive_import`. (Les deux derniers skips sont `converter_01` et `model_manager`,
fermés au compte de test.)

> ⭐ **Le vert qui aurait menti, et la ligne qui l'empêche.** L'`<input webkitdirectory>` est
> `display:none` : le scénario le pilote très bien même si **aucun geste humain** ne peut
> l'atteindre. Avant de mesurer quoi que ce soit, le scénario exige donc que le lien
> `#<id>Btn` existe **et** ouvre cet input — sans quoi c'est un ÉCHEC, affordance présente dans
> le DOM et inatteignable au clic.

> ⚠ Un skip « non mesuré » disait auparavant **« navigateur/serveur indisponible »**, comme ses
> huit jumeaux du fichier. Il a coûté un diagnostic : un run a rapporté **14 serveurs
> indisponibles** alors que le serveur tournait et que la faute était l'appel Playwright.
> Un skip nomme ce qu'on a **vu**, pas ce qu'on suppose.

### Geste 14 (« glisser depuis l'ARBRE ») — `<app>.tree_drop`, né de la revérification du 2026-09-30

La card v4 a PLUSIEURS tuiles de dépôt (travail, port de référence ou secondaire, Lot), et le
glisser depuis l'explorateur choisit sa voie d'après la tuile sous le pointeur
(`filemanager.js`, `dnd_stop.vakata`). Aucun geste ne le mesurait : trois défauts y ont vécu du
29 au 30/09 (`MEDIA_STORAGE_TIERING §8.6` D29-D31). Le scénario rejoue les événements jstree
(`dnd_move/dnd_stop.vakata`) — ce sont les écouteurs du gestionnaire qui décident, pas lui —, avec
deux sources : le dossier TEMPORAIRE du compte de test (fichier désigné) et un dossier CONNECTÉ
jetable (`MountedFolder`, retiré en sortie). Les attendus se lisent sur la DÉCLARATION de la card
(`data-wama-depot`, tuiles présentes, `accept` de chaque port), jamais sur un nom d'app : tuile de
travail → élément créé (card « crée ») ou fichier joint (« attache ») ; tuile de port → fichier
admis désigné, fichier hors `accept` refusé ET dit ; tuile Lot → barre de lot ouverte, et un
fichier qui n'est pas un lot refusé et dit — rien de créé. Card v3 : non applicable (zone unique,
mesurée par `<app>.import`). Contre-épreuve : avec le `filemanager.js` de HEAD, rouge sur le
composer (`.txt` désigné comme mélodie, lot ignoré) et l'anonymizer (lot ignoré, 1 élément créé
par un non-lot).
⚠ **Étendu le même jour** (portage imager/enhancer) : le geste mesure **chaque** card v4 de la
page, en affichant son onglet de domaine (Bootstrap ou `WamaModes`), et compte/nettoie sur
**tous** les modèles de l'app qui appartiennent au compte de test — la garde du harnais ne voit que
le modèle principal, et les éléments de la card audio de l'enhancer lui échappaient. Le témoin
« non-lot » est une IMAGE : pour une app qui part d'un prompt, une ligne de texte posée sur « Lot »
EST un lot d'un prompt. Deux défauts préexistants trouvés ainsi (`MEDIA_STORAGE_TIERING §8.6`
D32, D33).

### Geste 14 bis (« glisser sur le CHAT de l'assistant ») — `common.assistant.chat_drop`, 2026-10-18

Le chat de l'assistant reçoit des fichiers comme Discord (pastille, puis envoi). Fabien a trouvé
le jour de sa livraison ce qu'aucun geste ne voyait : en mode NORMAL, un fichier glissé depuis
l'ARBRE n'arrivait pas (`MEDIA_STORAGE_TIERING §8` D36). Le scénario joue, sur l'accueil (chat
central) et sur une page d'app (chat du volet, la même brique), mode normal forcé : le fichier du
POSTE (drop natif — il doit arriver en pastille, déposé dans l'espace temporaire du compte de
test) ; le fichier de l'ARBRE, rejoué par les événements jstree comme le geste 14 (il doit arriver
en pastille SOUS SON CHEMIN, sans nouveau dépôt) ; puis l'ENVOI, dont la requête est interceptée
avant tout tour d'assistant (elle doit porter le chemin) — aucun modèle n'est appelé, les dépôts
du geste sont retirés en sortie. Mesuré : 6 gestes conformes ; contre-épreuve : le chat qui ne se
déclare plus cible de l'arbre (copie servie mutée) → échec.

### Geste de SUPPRESSION depuis le gestionnaire (2026-09-26) — le premier geste dont le succès est un REFUS

Posé par la décision D20 de Fabien (`MEDIA_STORAGE_TIERING §8.6`) : *supprimer un fichier qu'une
card utilise doit PRÉVENIR et demander confirmation ; confirmée, la card reste et il faut lui
redonner un fichier.* Scénario **`common.tree_delete_in_use`** (`ui_smoke_menus.py`), **7/7** au
premier run complet — il joue les deux issues, parce qu'elles cassent séparément :

| moitié | ce qui est exercé | attendu |
|---|---|---|
| **A. le refus** | clic droit sur le fichier → Supprimer → la 1ʳᵉ confirmation est acceptée, la SECONDE (« N card(s) utilisent ce fichier ») est REFUSÉE | le fichier est **toujours sur le disque** |
| **B. la confirmation** | le même geste, les deux dialogues acceptés | fichier parti, **ligne de card SURVIVANTE**, son entrée VIDÉE (détachée) |

> ⭐ **Ce scénario a trouvé un défaut que 23 contrats Python ne pouvaient pas voir** : la réponse
> « fichier utilisé » partait en **HTTP 409**, et le navigateur écrit alors « Failed to load
> resource » dans la console — que le nocturne surveille précisément comme un signal. Le geste
> était juste, son statut mentait sur sa nature. Corrigé en **200 + `in_use`** : *un statut
> d'erreur pour un cas PRÉVU rend le contrôle aveugle à ce qui n'est pas prévu.*

> ⚠ **Ce scénario a sa propre politique de dialogue.** La brique commune `_ouvrir` accepte TOUTES
> les confirmations — ce qui rendrait la moitié A inobservable (on ne peut pas mesurer un refus
> avec un harnais qui accepte tout). Il enregistre donc les messages et décide sur leur contenu.

### Geste de RETRAIT d'une card (2026-10-01) — le fichier reste, l'utilisateur est PRÉVENU

L'autre bout de la même question, posé par la décision de Fabien du 2026-09-30
(`MEDIA_STORAGE_TIERING §8.6` D34) : *retirer une card ne supprime plus ses fichiers ; on prévient,
c'est l'utilisateur qui supprime.* Scénario **`common.released_files`** (`ui_smoke_menus.py`),
**7/7** au premier run (serveur éphémère 8011, compte de test, page du converter) :

| étape | ce qui est exercé | attendu |
|---|---|---|
| ① | 🗑 d'une card qui POSSÈDE son entrée (`queue-actions.js`, chaîne servie) | l'annonce (`released-files.js`) nomme le fichier ; le fichier est **toujours sur le disque** |
| ② | « Supprimer » dans l'annonce | fichier parti — le geste explicite |
| ③ | second témoin : « Garder », puis `FileManager.showInfo(chemin)` | fichier gardé ; ses informations disent « utilisé par aucune card » **en rouge** |
| ④ | rechargement de la page | **aucune** ré-annonce (une fois par fichier) |

Les contrats Python tiennent la RÈGLE sur tout le parc (`tests_queue_delete_contract`,
`tests_retention`, `tests_released_files`) ; ce geste tient la CHAÎNE servie. Sur l'ancien code il
ne peut qu'être rouge : le fichier serait parti avant que l'annonce existe.

⚠ **Réécrit le même jour, 11/11** — la confirmation DEMANDE désormais d'avance (décision de
Fabien, case « Supprimer aussi le fichier » décochée). Quatre témoins : ① case cochée → fichier
supprimé, rien d'annoncé ; ② case décochée → gardé, pas ré-annoncé, rouge dans ses informations ;
③ card qui ne fait que DÉSIGNER un fichier du temp → aucune case proposée ; ④ retrait hors
confirmation (POST direct, comme l'assistant) → annonce → « Supprimer ».
⚠ **Le harnais répond à la confirmation commune** comme à un `confirm` natif :
`ui_smoke.accept_dialogs(page, delete_files=True)` (case COCHÉE par défaut pour le harnais — les
témoins sont des fichiers du compte de test, les garder les accumulerait nuit après nuit) ;
`set_delete_files(page, …)` change la réponse en cours de geste. Les cinq gestes qui acceptaient
les `confirm` natifs (`duplicate_delete`, `settings`, `batch_actions`, `delete_from_batch`,
`clear_all`) l'emploient ; les quatre qui retirent, rejoués sur converter et describer, **8/8 verts** (le ⚠ « 1 objet subsistait en base » de
`duplicate_delete` est antérieur — présent aux rapports nocturnes depuis le 26/09).

⚠ **13/13 depuis l'après-midi du 2026-10-01** : le témoin ② (gardé à la confirmation) est ensuite
retrouvé dans l'onglet **« Inutilisés »** de la médiathèque et supprimé par son bouton de ligne.

### « Dupliquer » une card REÇUE (2026-10-01)

Scénario **`common.received_card_duplicate`** (`ui_smoke_menus.py`), **6/6** au premier run complet
(8011) : une card du compte de test DÉVELOPPEUR, rangée dans son lot et partagée en public par le
service commun (`partager`), apparaît dans la file du describer du compte de test ; ⧉ y crée une
card À LUI, privée, dont le fichier est une copie dans son dossier ; le fichier du propriétaire est
intact. Joué sur le describer. ~~La file du converter et celle de l'imager ne montrent pas encore
les cards reçues~~ — faux pour l'imager, corrigé pour le converter le 2026-10-02 (geste suivant).
⚠ Le premier montage du témoin (card sans lot, puis lot non partagé) donnait un faux rouge : la
file du describer se construit à partir des LOTS.

### La PROTECTION d'un élément (2026-12-29)

Scénario **`common.card_protection`** (`ui_smoke_menus.py`, serveur jetable) : « Protection ▸ » du menu d'une card
— la pastille paraît sans recharger la page, tient au rechargement, le volet droit la dit, « Aucune » la retire —,
d'un lot (ses cards prennent sa pastille et leur menu dit d'où elle vient) et d'une discussion. Contre-épreuve
`neutralize='chip'` : rouge. Le reste se garde sans navigateur, `tests_protection.py` : ce qui protège quoi, jusqu'où va un
modèle, ce que lit chaque outil, ce qui sort. Domicile : `ROADMAP §16.4bis`.
Scénario **`common.protection_request`** (2026-12-29, deux comptes) : la copie d'une card protégée par un autre propose « Demander
à la lever », la demande arrive à qui la tient, son « oui » lève la pastille de cette copie seule. ✅ 11/11 sur serveur d'essai le 2026-12-29, contre-épreuve
`neutralize='ask'` rouge ; à rejouer en service après relance.

### La COLLABORATION de bout en bout (2026-10-03)

Scénario **`common.own_version_cycle`** (`ui_smoke_menus.py`, 2026-12-28), **19/19** en service pour l'étape 2, **26/26** sur serveur jetable avec
l'étape 3 : un lot partagé en
« Modification », sa version née d'un réglage et par le menu, sans rechargement, dans la file filtrée par un classeur ;
puis le propriétaire change deux réglages : l'un descend, celui de la personne reste, sa page ouverte d'avant n'écrase rien
(volet et ⚙), « Filiation » le dit, une page restée ouverte le montre sans être rechargée ; enfin, chez le propriétaire, la
version est listée, regardée, comparée, reprise. Contre-épreuves `neutralize='page'`, `'follow'`, `'moved'`, `'people'` : rouges.

Scénario **`common.collaboration_cycle`** (`ui_smoke_menus.py`), **9/9 sur le LIVE** après la
relance (le 8011 tombait en 500 sur un champ d'une autre instance non migré). Destinataire :
« Mon accès » → « Demander : Collaboration » (la demande vise le LOT) ; propriétaire (compte
développeur) : la notification surgit en bas à droite, « Ouvrir » → « Accepter » ; destinataire :
pastille « Collaboration », ⚙ s'ouvre EN ÉDITION, 🗑 garde l'encart « Suppression réservée » ;
propriétaire : « Mes partages » → « retirer » ; destinataire : de nouveau « Lecture seule ». Les six
gestes du partage, rejoués dans la même passe sur le live, restent verts. Domicile :
`WAMA_COLLABORATION §3bis.2`.
Rejoué **9/9** le 2026-10-06 (8011, code neuf) : « Mes partages » marque désormais chaque
personne `data-person` (ex-`data-collaborator`), le geste suit.

### Les treize gestes du partage rejoués sur le LIVE relancé (2026-10-09)

Après redémarrage de WSL et relance de WAMA : onze verts du premier coup, deux rouges, tous deux
compris puis verts. ① `correction_conflict` a trouvé un VRAI défaut de la marche 1 du conflit : la
page de correction ne sérialisait pas ses enregistrements, le second partait avant la réponse du
premier avec l'ancienne empreinte et la page se refusait elle-même (409) — corrigé (un seul
enregistrement en vol) ; le geste retarde désormais l'envoi pour provoquer ce cas à coup sûr, et
attend l'ÉDITEUR prêt plutôt que le réseau au repos (après un geste qui charge l'avatar 3D de
l'assistant, `networkidle` dépassait 60 s). ② `notification_open_marks_read` : le panneau avatar
journalisait en erreur le chargement annulé en quittant la page — même défaut que `console.js`,
corrigé. Rejoués sur le live, à la suite : 5/5 et 7/7 ; les onze autres verts dans la même passe.

### « Transférer à… » en 500 sur le LIVE : une lecture tolérée qui empoisonnait la transaction (2026-10-07)

Rejoués sur le live après relance, `card_transfer`, `batch_transfer` et
`received_card_readonly_request` (dont l'acceptation cède la card) tombaient : `/common/api/transfer/`
répondait **500** (« current transaction is aborted »). Cause, trouvée par une sonde SQL sur la base
réelle : `file_references.referenced_outside` lit TOUS les modèles qui portent des fichiers, jumelles
de bac à sable comprises, et tolérait l'échec d'une lecture par `try/except` — or la table de
`composer_01` ne suivait plus son modèle (travail en cours d'une autre instance), et sous PostgreSQL
une requête en échec EMPOISONNE la transaction du transfert : la requête suivante, sans rapport,
tombait. Corrigé dans la brique : les six lectures tolérées de `file_references` passent par un
POINT DE SAUVEGARDE (`_tolerated`) ; garde `ToleratedReadInsideATransactionTest` (contre-épreuve :
sans le point de sauvegarde, rouge). Les trois gestes : 12/12, 5/5, 6/6 (8011, code neuf).
⚠ **Effet de bord des échecs** : un déplacement de fichier ne s'annule pas avec la transaction, et
`card_transfer` / `batch_transfer` faisaient leur ménage APRÈS leur bloc `try` — interrompus, ils
laissaient leur card témoin en base (4 restes, comptes de test 22 et 189), qui désignait encore le
fichier témoin : le passage suivant le COPIAIT au lieu de le déplacer. Restes retirés ; le ménage des
deux gestes est désormais dans leur `finally`.

### La complétion des personnes dans « Partager… » (2026-10-07)

Scénario **`common.people_completion`** (`ui_smoke_menus.py`), **4/4** (8011, code neuf) : compte
développeur, clic droit → « Partager… » ; le champ « Avec une personne » porte une liste ; la saisie
de l'identifiant d'une personne réelle la propose ; un début d'adresse e-mail ne propose rien.
Lecture seule. Rejoués dans la même passe : `person_share_cycle` 12/12, `card_transfer` 5/5,
`batch_transfer` 6/6 (« Transférer à… » passe désormais par le point d'accroche de `WamaApp.ask`).

### Une fille de lot partagée arrive SEULE ; « Ouvrir » marque lu (2026-10-07)

Scénario **`common.received_child_alone`** (`ui_smoke_menus.py`), **6/6 sur le LIVE** : un lot de
deux cards du compte développeur, une seule partagée ; chez le destinataire, elle est en card
SEULE, la sœur privée absente, l'état du lot ne liste qu'elle ; « Mes partages » dit « depuis le … »
pour la portée. Scénario **`common.notification_open_marks_read`**, **5/5 sur le LIVE** : « Ouvrir »
depuis la fenêtre en bas à droite et depuis la page mène à l'élément et marque lu. Il a relevé une
vraie imperfection : le panneau console journalisait comme une ERREUR l'interrogation que le
navigateur annule quand on quitte la page (`console.js`, corrigé). Domicile : `WAMA_COLLABORATION`
§3bis.2 et §2.3.
Même passe sur le LIVE (gunicorn relancé par Fabien), douze gestes du partage verts :
`received_child_alone` 6/6, `notification_open_marks_read` 5/5, `correction_conflict` 7/7,
`person_share_cycle` 12/12, `collaboration_cycle` 9/9, `received_card_visible` 7/7,
`received_entry_arrangement` 8/8, `received_card_readonly_request` 12/12, `received_card_duplicate`
6/6, `card_transfer` 5/5, `batch_transfer` 6/6, `media_library.share_consent` 7/7.
⚠ **`media_library.share_consent` était ROUGE chaque nuit** (rapports du 05 et du 06/10, détail
vide) : il lisait la base pendant que Playwright tournait (`SynchronousOnlyOperation`, que le
lanceur nocturne, qui exécute dans le même fil, ne contourne pas). Il lit désormais la portée par la
route du partage, depuis le navigateur, et compte les traces de consentement après.

### Deux personnes corrigent la MÊME transcription (2026-10-07)

Scénario **`common.correction_conflict`** (`ui_smoke_menus.py`), **7/7** (8011, code neuf), deux
navigateurs ouverts en même temps. Propriétaire (compte développeur) et collaborateur (compte de
test) ouvrent la page de correction ; le collaborateur voit « X corrige cette transcription ». Le
propriétaire corrige : HTTP 200. Le collaborateur, dont la page date d'avant, corrige : HTTP 409,
bandeau « Recharger » ; en base, la correction du propriétaire est intacte. Domicile :
`WAMA_COLLABORATION §2.4`. `common.collaboration_cycle` rejoué 9/9 le même jour (le verrou de la
fenêtre des réglages passe désormais par `WamaCardMenu.holdEditLock`).

### PARTAGER À UNE PERSONNE de bout en bout (2026-10-06)

Scénario **`common.person_share_cycle`** (`ui_smoke_menus.py`), **12/12** (8011, code neuf).
Propriétaire (compte développeur) : clic droit sur une card PRIVÉE → « Partager… » → « Avec une
personne » : identifiant, « Partager » — la personne s'inscrit dans la modale ; en base, une ligne
accordée sur la card ET son lot. Destinataire : la notification `share_received` surgit en bas à
droite (N1), la card est dans SA file, pastille « Reçue de … ». Propriétaire : « Mes partages »
dit la personne et « depuis le … », « retirer » ; destinataire : la card a quitté sa file, lot
compris. Domicile : `WAMA_COLLABORATION §3bis.2`.

### Card reçue en LECTURE SEULE, puis demande de PROPRIÉTÉ (2026-10-03)

Scénario **`common.received_card_readonly_request`** (`ui_smoke_menus.py`), **12/12** (8011, code
neuf). Destinataire (compte de test, describer) : pastille « … Lecture seule » ; ▶ puis 🗑 ouvrent
l'encart au lieu d'agir (▶ n'a rien lancé, vérifié en base) ; ⚙ s'ouvre avec le bandeau de
consultation et sans bouton d'enregistrement ; « Mon accès » coche la lecture et grise les modes à
venir ; « Demander à en devenir propriétaire » enregistre la demande. Propriétaire (compte
développeur, pages communes) : la notification surgit en bas à droite, « Ouvrir » mène à la
demande, « Accepter » cède la card au demandeur. Les cinq gestes du partage, rejoués dans la même
passe, restent verts (8/8, 7/7, 6/6, 5/5, 6/6).
⭐ **Le premier run a trouvé un défaut** que les tests ne voyaient pas : après « Accepter », la page
de la demande répondait 404 à celui qui venait d'accepter (la card ne lui appartenait plus) — corrigé
(celui qui a répondu la voit encore), garde `test_the_former_owner_still_sees_the_request_he_accepted`.
⚠ Un second piège, dans le geste lui-même : Échap ne fermait pas la modale ⚙ et le geste levait avant
son ménage, laissant un témoin en base — fermeture par le bouton, ménage dans un `finally`.

### RANGER une card reçue dans SA file (2026-10-02)

Scénario **`common.received_entry_arrangement`** (`ui_smoke_menus.py`), **8/8** au premier run
(8011, code neuf), sur le describer (file commune) : la card reçue est marquée « Reçue de … »
(pseudo-élément lu par `getComputedStyle`) ; clic droit → le menu offre « Retirer de ma file » et
ni « Partager » ni « Transférer » ; retirée, elle quitte la file SANS rechargement ; au retour sur
la page elle n'y est plus et la ligne « Réafficher » est là ; un clic la remet ; l'élément du
propriétaire et son fichier sont intacts. Joués dans la même passe et inchangés :
`received_card_visible` 7/7, `received_card_duplicate` 6/6, `card_transfer` 5/5,
`batch_transfer` 6/6 (le menu « … » a changé). Domicile : `WAMA_COLLABORATION §3bis.2`.

### Une card REÇUE dans la file du converter (2026-10-02)

Scénario **`common.received_card_visible`** (`ui_smoke_menus.py`), **7/7** (8011, code neuf) :
une card TERMINÉE du compte de test DÉVELOPPEUR, partagée en public, est dans la file du converter
du compte de test ; son fragment se rafraîchit (200), son résultat se télécharge (200), sa
suppression lui est refusée (403) ; repassée privée, elle sort de sa file ; la card du propriétaire
est intacte. Demande de Fabien (« fais la vérification réelle sur le converter »), après
`15252d11` — dont les tests Django étaient verts.
⭐ **Joué d'abord sur le serveur LIVE, il a trouvé deux défauts que ces tests ne pouvaient pas
voir**, parce que leur témoin était toujours rangé DANS un lot et sans vrai fichier :
1. **500 sur toute la file du destinataire** : le témoin est une card SANS LOT (le converter ne
   range dans un lot qu'à la visite de son PROPRIÉTAIRE, `_auto_wrap_orphans(user)`) et le tri
   commun (`queue_view.apply_queue_sort_filter`) supposait un lot. Une seule card reçue faisait
   tomber la page. Corrigé dans la brique : sans lot, l'entrée se trie sur sa card.
2. **403 sur l'aperçu du résultat** : `PreviewRegistry.check_permission` n'admettait que le
   propriétaire ou le staff — la vignette d'une card reçue ne s'affichait pas (relevé comme erreur
   de console, puis l'URL identifiée par une sonde des réponses). Corrigé : un modèle partageable
   est lisible par qui peut le LISTER (`scoping.listable_by`, compte anonyme exclu) ; l'assistant
   (`tool_api` lit le même contrôle) en hérite.
Gardes Django posées dans le même geste, contre-épreuve faite (rouges sur HEAD) :
`tests_queue_sort` (entrée sans lot, tous tris × filtres), `ReceivedCardsAppearInTheQueueTest`
(card reçue SANS lot : file à 200 sur tout le parc ; aperçu non refusé, et refusé une fois la card
repassée privée).
⚠ Le refus de suppression attendu (403) est lui-même journalisé comme erreur de console : le geste
relève la console AVANT cette sonde.

### « Transférer à… » (2026-10-01)

Scénario **`common.card_transfer`** (`ui_smoke_menus.py`), **5/5** au premier run (8011), par le
VRAI chemin : clic droit sur une card du describer → « Transférer à… » → saisie du destinataire
(compte de test développeur) → la card quitte la file SANS rechargement ; en base elle est au
destinataire, privée, son fichier DÉPLACÉ chez lui. ⚠ Ce geste n'emploie pas `accept_dialogs` :
la réponse automatique validerait la boîte avant la saisie.

Et **`common.batch_transfer`**, **6/6** le même soir : « Transférer le lot à… » sur la card MÈRE
d'un lot de deux cards du describer → le groupe quitte la file sans rechargement ; en base, le lot
et ses deux cards sont au destinataire, le lot les garde, leurs fichiers sont déplacés.

### Barre COMMUNE de la médiathèque (2026-10-01)

Scénario **`media_library.filter_bar`** (`ui_smoke_matching.py`), **8/8** au premier run, sur les
voix SYSTÈME (rien n'est créé) : barre montée en mode `remote` ; filtres d'attributs de la voix
montrés sur son onglet, retirés sur l'onglet Avatars ; « Origine : Système » → seules des cards
système ; tri par nom transmis ; compteur rempli par la page ; recherche d'un nom → trouvé ; aucune
erreur JS.

### Les DÉMONSTRATIONS rejouées — `<app>.demo.<id>` (2026-12-27)

Une démonstration déclarée par une app (`ROADMAP §30.5`) est aussi un scénario de la nuit, sans une
ligne de plus (`ui_smoke_demo.py`) : la page porte les cards préparées, le scénario va au bout, chaque
cible et chaque effet annoncé est à l'écran, revenir au début remet la page à son départ, aucune
écriture ne part, aucune erreur JS. **`converter.demo.convert_image`, 7/7** (12 étapes), clavier et boutons compris (lecture, pause, étape, quitter). Contre-épreuves
dans le navigateur : un bouton retiré, une écriture qui s'échappe — rouges toutes les deux. Vitesse :
`WAMA_DEMO_SPEED` (6 la nuit, 1 pour filmer). ⚠ Juste après une relance, la première réponse d'une vue
peut prendre près d'une minute (54 s mesurées, machine chargée) : le lecteur attend 90 s l'EFFET d'un
geste, et la page dit qu'elle prépare la suite.

---

## 3ter. Les DROITS — une TROISIÈME grille, qui ne mesure ni une adoption ni un geste

> Demande de Fabien (2026-08-28) : *« que les tests nocturnes fassent des tests utilisateurs avec
> des droits variés pour détecter si les accès et restrictions sont bien appliqués en fonction de
> ce qui est octroyé à chaque utilisateur »*. Le modèle d'accès à deux axes venait d'être refait
> (S2, `PROFILES_PERMISSIONS.md §8`) : **il était déclaré, il n'était pas mesuré.**
> Livré le 2026-08-28 — `wama/common/services/rights_matrix.py`, deux scénarios.

Ce n'est ni la grille d'ADOPTION (le code contient-il la brique ?) ni la grille FONCTIONNELLE
(le geste marche-t-il ?). C'est une troisième prétention : **ce qui est OCTROYÉ est-il ce qui est
APPLIQUÉ ?** Un geste peut marcher parfaitement pour quelqu'un qui n'aurait pas dû l'atteindre.

### ⚠⚠ Ce qu'on ne mesure surtout pas : une matrice d'attendus écrite à la main

Recopier « imager → communication » dans le test ne ferait que **redire `DEFAULT_APP_ACCESS` dans
un second fichier**. Vert par construction, faux le jour où la politique change en base (elle est
DB-backed, `AppAccessPolicy`), et n'apprenant rien entre-temps. C'est la faute déjà payée deux fois
ce mois-ci — une grille qui atteste une ADOPTION en se croyant fonctionnelle (05→25/08), un menu et
un serveur bâtis sur deux sources qui finissent par diverger (geste 14, 28/08).

On confronte donc **deux moitiés que rien n'oblige à coïncider**, et **le défaut vit dans leur
DÉSACCORD**, jamais dans l'une des deux :

| moitié | source |
|---|---|
| **ATTENDU** | `accessible(user, 'app', app_id)` — la décision telle qu'elle est **calculée**, politique de base comprise |
| **OBSERVÉ** | une **vraie requête HTTP** sur le serveur vivant, cookie de session du compte, **redirections NON suivies** (200 = accès ; 302/403 = refus) |

Un désaccord dit soit qu'un **point d'application manque** (on entre là où la décision refuse),
soit qu'il **en fait trop** (fermé à qui y a droit).

> ⚠ « Redirections non suivies » n'est pas un détail d'implémentation : c'est exactement la faute
> qui a rendu `<app>.ui` faux pendant des mois (`page.goto` rapporte le statut de la page
> d'**arrivée** — le harnais mesurait la page de login en la comptant OK). Ici la redirection **est**
> le résultat.

### Les comptes sont des FIXTURES déclaratives — jamais un coup de base à la main

Quatre profils, créés/alignés à chaque passage (`ensure_rights_profiles`), sans mot de passe
utilisable (leur session est forgée côté serveur ; personne ne peut s'y connecter). Même principe
que `get_test_user()` : reproductible sur n'importe quelle base — poste neuf, worktree de
vérification, réinstallation.

| profil | tier | rôles | ce qu'il éprouve |
|---|---|---|---|
| `commun` | utilisateur | — | le **plancher** : n'ouvre que les apps à `roles` vide. C'est lui qui prouve qu'une garde ferme vraiment quelque chose |
| `communication` | utilisateur | communication | la production (imager, composer, synthesizer, avatarizer, enhancer) |
| `recherche` | utilisateur | recherche | l'analyse (transcriber, describer, reader) + le Lab |
| `developpeur` | developpeur | — | le **BYPASS** : doit tout ouvrir, `model_manager` et jumelles de bac à sable comprises (`min_tier: developpeur`) |

Pas de compte `admin` : `_app_accessible` traite `admin` et `developpeur` par le **même** bypass
(`BYPASS_TIERS`) — un second compte mesurerait la même branche.

`groups.set()` est volontaire : un rôle **retiré** de la déclaration doit disparaître du compte,
sinon la fixture dérive et le compte « recherche » finit par tout ouvrir.

### ⭐ La mesure dit sa propre FORCE, au lieu de la supposer

Trois garde-fous, tous nés de la leçon du 27/08 (*une mesure faible qui se dit forte est pire que
pas de mesure*) :

- **Discrimination.** Une colonne où tous les profils sont attendus passants serait verte *même si
  la garde était débranchée*. Le scénario compte les apps qui portent **les deux** verdicts, et
  **skippe** s'il n'y en a aucune. Mesuré : **14/16 discriminantes** — les deux autres
  (`converter`, `media_library`) sont des apps **communes** (`roles` vide), donc uniformes **par
  politique**, et elles sont **nommées** pour que le ratio ne se lise pas comme un défaut.
- **Branche JSON exercée.** `_deny` a deux sorties : 403 JSON pour `/api/` et XHR, redirection pour
  le reste. Une surface d'API que tous les profils traverseraient laisserait la première non
  mesurée : le détail dit **combien de refus d'API ont bien été des 403-JSON** (mesuré : 3/3).
- **Cellules qui n'arbitrent rien.** Un 404 ou un 500 n'est **pas** un refus. Les compter comme
  tels donnerait un vert obtenu par une panne : ils sortent du calcul et sont nommés.

### Résultat du 2026-08-28

| scénario | verdict | ce qu'il dit |
|---|---|---|
| `common.rights_matrix` | ✅ **68 couples** (4 comptes × 17 surfaces), **accord complet** décision↔serveur | le travail S2 tient pour les comptes **authentifiés** |
| `common.rights_anonymous` | ❌ **12 surfaces gardées sur 17 s'ouvrent à un visiteur sans session** | un trou réel, désormais assertion permanente |

### ⚠⚠ L'anonyme n'est pas une ligne de plus de la matrice — c'est une AUTRE COUCHE

`AppAccessMiddleware` ne confronte à `accessible()` **que les requêtes authentifiées** ; sa propre
docstring renvoie l'anonyme au *« `login_required` des vues »*. C'est une **hypothèse
d'architecture, pas un fait** — et rien ne la vérifiait. Mesuré : elle tient sur **2 vues sur 14**.
`/anonymizer/ /avatarizer/ /composer/ /converter/ /converter_01/ /describer/ /enhancer/ /imager/
/media-library/ /reader/ /synthesizer/ /transcriber/` rendent **200** à un visiteur.

Deux conséquences qu'aucune des deux moitiés ne montrait seule :

- `PROFILES_PERMISSIONS §8` écrit que *« le compte anonyme ne doit rien pouvoir faire »*. Le
  serveur dit l'inverse sur 12 surfaces. **Une décision écrite ne garde rien tant qu'elle n'est pas
  APPLIQUÉE** — même leçon que les deux défauts de droits du 27/08.
- ⚠⚠ **`converter_01` s'ouvre en ANONYME et se FERME une fois connecté** : se connecter y fait
  **perdre** l'accès à une page que le visiteur voit. Le renversement exact de ce qu'une garde
  produit.

> Les deux scénarios se **valident l'un l'autre** : `rights_anonymous` échoue par le chemin
> « accès non dû » (observé=oui, attendu=non), c'est-à-dire **le détecteur même** dont
> `rights_matrix` a besoin pour être crédible quand il est vert. Un harnais vert dont on n'a jamais
> vu la sortie rouge ne prouve rien — deux harnais ont déjà annoncé « 0 FAIL » sur du **vide**.

> ~~🔚 Arbitrage attendu (Fabien).~~ ✅ **TRANCHÉ le 2026-08-30 — et la décision RETOURNE
> l'attendu du scénario.** Le plan de Fabien : l'anonyme est un VISITEUR GUIDÉ — il arrive sur
> l'accueil où l'avatar de l'AI-Assistant se présente (phrases d'introduction déjà discutées),
> il peut **naviguer sur toutes les applications** (l'avatar le suit dans le volet), mais **n'y
> peut rien FAIRE** — tenter d'ajouter un fichier déclenche le rappel « connectez-vous » de
> l'avatar — **à l'exception du CONVERTER**, app d'essai proposée par l'avatar (aucune ressource
> GPU). Conséquences :
> 1. les **12 pages ouvertes ne sont plus un trou** : la NAVIGATION anonyme est l'état VOULU ;
> 2. ce que le scénario doit mesurer, ce sont les **ACTIONS** (POST mutants : upload, start,
>    delete…) — attendu : refusées PARTOUT sauf converter. Le scénario `rights_anonymous` est à
>    RE-CIBLER sur ce contrat (aujourd'hui il compare des PAGES à l'ancienne doctrine « ne doit
>    rien pouvoir faire », qui confondait voir et faire) → **fait le 02/09** (V3, §7bis ;
>    `rights_matrix.py:485-508`, relevé le 2026-10-31) ;
> 3. ⚠ le garde-fou reste SERVEUR : l'avatar est la couche de COURTOISIE, jamais la garde — un
>    POST anonyme forgé doit être refusé par la vue/le middleware, pas par un message ;
> 4. l'anomalie `converter_01` (ouvert en anonyme, FERMÉ connecté) reste un vrai défaut à part.
> `PROFILES_PERMISSIONS §8` est à amender dans le même geste (« rien pouvoir faire » → « rien
> pouvoir FAIRE, tout pouvoir VOIR, converter en bac d'essai »). Exécution : avec le chantier
> avatar/accueil, APRÈS le portage (priorité posée par Fabien le même jour).

> ⚠ **Défaut d'instrument, attrapé avant d'accuser le code mesuré.** Le premier passage a rapporté
> **19 « REFUS INDUS »** sur des apps parfaitement ouvertes : `urllib` lit `http_proxy` dans
> l'environnement et envoyait la requête de **bouclage** au proxy de l'établissement, qui répond
> 403 (page « HAVP - Unknown Request »). D'où `ProxyHandler({})` — un proxy n'a rien à faire sur
> `127.0.0.1`, et le même aveuglement produirait aussi bien des **faux verts** le jour où il
> répondrait 200. (Sixième défaut d'instrument trouvé avant d'accuser une app.)

> ⚠ Second, plus discret : `reverse('cam_analyzer:index')` **ne résout pas** — les apps du Lab sont
> montées sous un namespace parent (`wama_lab:cam_analyzer:index`). Le premier passage les rangeait
> donc en « app gardée sans index joignable », un constat de l'**instrument** présenté comme un
> constat sur le dépôt. Écrire `wama_lab:` en dur aurait refait la faute à l'envers (le substrat
> citant un monde) : l'arborescence est demandée au **resolver**.

---

## 3quater. L'instrument LAISSE DES TRACES — et le filet qui les rattrapait ne les voyait pas

> Demande de Fabien (28/08) : « gérer la suppression automatique des fichiers tmp générés durant les
> tests ». Ce qu'on trouve en la traitant vaut plus que la demande.

Les scénarios ont **déjà** un filet : la garde de montage retire ce qu'ils ont créé, mesurée en
**différence d'ids** (c'est le geste 5 qui l'a durcie). Elle est bonne — et elle est **aveugle à la
moitié du problème**, parce qu'elle raisonne sur des **objets**.

> ⚠ **L'autre moitié, vue le 2026-11-10 : la garde ne recense que le modèle qu'elle connaît.** Elle
> le lisait au registre d'aperçus, où le Face Analyzer n'est pas : son témoin de surface gardait sa
> ligne à chaque passage, le fichier balayé (38 lignes retirées ce jour-là). Un témoin de surface
> passe désormais par `witness_guard`, qui lit le modèle DE LA SURFACE, et une garde sans modèle
> le dit au lieu de ne rien faire. Tenu par `tests_surface_witness.WitnessCleanupTest`, sur toutes
> les surfaces déclarées.

> 🔴 **Et la différence d'ids se prend sur TOUS les comptes (vu le 2026-12-24).** « Ce qui est né pendant le
> passage » comprend la card qu'un utilisateur RÉEL crée dans la même app pendant qu'un scénario y tourne :
> deux cards de l'Anonymizer demandées par Discord (#6854, #6855) ont disparu avec leurs tâches en file, sans
> requête au serveur, sans tâche de worker, sans fichier libéré ni notification — les journaux des services
> ne portent aucune trace, et le passage fautif n'a pas pu être nommé. Les scénarios ne se jouent plus
> seulement la nuit : les sessions de développement les lancent de jour, par dizaines. La purge commune
> (`ui_smoke._purge_created`) n'efface plus que les éléments d'un compte de TEST
> (`nightly_tests.tester_ids`, la borne du balayage des fichiers ci-dessous) et DIT ce qu'elle laisse. Mesuré :
> les 44 modèles d'élément et de lot que les scénarios purgent nomment tous leur propriétaire (`owner_id_of`).
> ⚠ **Cette ligne disait la purge « le seul point par où passent les six nettoyages » : c'était faux**, et un
> relecteur à contexte neuf l'a établi le soir même — le scénario `<app>.add` (joué pour CHAQUE app, Anonymizer
> compris : le coupable le plus probable des deux cards) et celui des couleurs d'état effaçaient la différence
> entière par `QuerySet.delete()`, sans la purge ; un troisième bornait par le préfixe `wama_`. La borne est
> désormais prise À LA DIFFÉRENCE elle-même : `ui_smoke._born_since(modèle, photo)` rend les seuls éléments nés
> sous un compte de test — ce qu'un scénario COMPTE (un décompte « 1 élément créé pour un clic » ne rougit plus
> quand une personne crée une card au même moment) et ce qu'il efface. Gardes : `tests_port_fields`, et par AST
> `tests_nightly_modes.ScenarioCleanupTest` (aucune différence prise à la main, aucun `exclude(id__in=…)` sur
> tous les comptes, dans aucun `ui_smoke*.py`).
> ⚠ **Ce que cette garde AST ne voit pas** (second relecteur neuf, sur `7afb1da65`) : elle reconnaît les formes
> écrites ce jour-là, pas toute façon de prendre une différence — une différence en deux lignes, une boucle
> `for … exclude(id__in=…)` suivie d'un `delete()`, un `.all().exclude(…)`, une compréhension, ou un plancher
> (`pk__gt=`) lui échappent. Elle tient donc « les sites connus ne reviennent pas », pas « aucun nettoyage hors
> borne n'est possible » : un nettoyage neuf se relit. Deux sites hors borne restent, à faible portée, non
> corrigés : le scénario de la famille d'une card efface les traces de provenance (`InputProvenance`) nées
> depuis son plancher et dont la card n'existe plus, tous comptes confondus (la trace d'une card qu'une
> personne efface pendant le passage part avec) ; celui des limites des comptes écrit une valeur d'essai sur
> deux règles de TOUS les comptes (`limits.EVERYONE`) puis rétablit la précédente — le temps du passage, la
> limite de l'instance n'est pas celle que l'administrateur a posée.

> ⚠⚠ **Un filet ORM ne rattrape que ce qui a une LIGNE en base.** Un fichier que l'app a copié dans
> `media/<app>/<uid>/input/` sans qu'un élément survive — import refusé, scénario interrompu,
> `delete()` d'une vue qui ne débranche pas le `FileField` — ne lui apparaît **jamais**. Mesuré le
> 2026-08-28 : **146 fichiers témoins** accumulés sous **7 apps**, tous sur le compte de test,
> invisibles de **toute** mesure existante (ni la garde ORM, ni le rapport nocturne, ni la grille de
> conformité). D'où un **second filet, qui travaille sur le DISQUE** :
> `nightly_tests.sweep_test_witnesses()`, appelé en **sortie** de `run_all`, qui rend son compte
> dans le rapport (`witness_files_swept`).

> ⭐ **Un témoin doit se reconnaître à son NOM** — c'est la condition qui rendait le balayage
> possible, et elle manquait. Avec le `tmp` par défaut de `tempfile`, un témoin était
> **indistinguable de n'importe quel temporaire**, donc impossible à effacer sans risquer d'effacer
> autre chose. `_fichier_temoin` préfixe désormais `wama_temoin_`. Le motif accepte aussi
> l'ancienne forme **exacte** de `NamedTemporaryFile` (`tmp` + 8 caractères) pour résorber
> l'arriéré — **pas** un `tmp` au sens large : un `tmp_export.csv` nommé par quelqu'un n'est pas à
> nous et survit (vérifié sur échantillon avant le premier passage).

**Quatre bornes cumulatives** — c'est ce qui rend un effacement *automatique* acceptable :
1. uniquement les dossiers média des **comptes de test** (liste explicite, les 4 comptes de droits compris) ;
2. uniquement des fichiers dont le **nom** est celui d'un témoin ;
3. **jamais un dossier supprimé**, et la récursion ne sort **jamais** de `media/<app>/<uid>/` ;
4. **jamais un fichier qu'une LIGNE porte encore** (2026-12-25) : le balayage laissait des cards
   pointant sur rien, et pouvait retirer le témoin d'un scénario joué au même moment par une autre session.

Un fichier du compte réel ne peut donc pas être atteint, même par accident.

> ⚠ **La récursion n'est pas du zèle — elle vient d'une erreur mesurée.** Premier passage à
> profondeur **fixe** (`*/<uid>/*/*`) : 130 effacés, **16 restés**. L'enhancer range les siens dans
> `input/media/`, un niveau plus bas. **Supposer l'arborescence des apps identique, c'est laisser le
> balayage mentir sur ce qu'il balaie** : il aurait annoncé un travail complet en laissant un
> dossier entier. Corrigé en `rglob` borné au dossier de l'utilisateur → 16/16, puis **0 résiduel**
> sur tout `media/`.

**Les LIGNES en base** (question de Fabien, 2026-12-25 : « on supprime dès la fin d'un test, ou à la fin
d'une campagne ? Il faut tracer les éléments concernés ? Surtout ne pas prendre de risque ») :

| quand | qui | ce qui part |
|---|---|---|
| à la fin de CHAQUE scénario | la garde de montage (`ui_smoke`, dans un `finally`) | ce que ce scénario a créé, par ses identifiants |
| à la fin de la CAMPAGNE | `remove_proven_witnesses` | les lignes laissées par un processus tué, PROUVÉES témoins, par la purge commune (`retention.purge_element`) — nommées au rapport (`witness_rows_removed`) |
| puis | `sweep_test_witnesses` | les fichiers témoins que plus aucune ligne ne porte |
| enfin | `witness_leftovers` | **rien** : il LISTE au rapport (`witness_leftovers`) ce qui reste, à juger par une personne |

La TRACE est le NOM du fichier, pas un registre : il survit au processus tué, un registre non. Une ligne
n'est dite *témoin* que si TOUTES les preuves sont réunies — compte de test déclaré, plus de 24 h, au
moins un fichier (ceux de ses ports compris), CHACUN nommé `wama_temoin_…`, ni elle ni son lot partagés,
pas un lot, rien d'un autre nom ni d'un autre compte emporté en CASCADE, aucune ligne restante qui la
désigne. Chaque ligne est relue et rejugée au moment de partir. Le reste est « à juger par une
personne » : **appartenir au compte de test ne prouve rien** — une session du Cam Analyzer, copie de
travail d'une mesure A/B, lui appartient. Relevé du 2026-12-25 : 12 lignes nommées, vérifiées une à une
et retirées avec l'accord de Fabien ; il restait 0 témoin prouvé et 62 lignes à juger (juillet à novembre) ; 65 au relevé suivant, **42** depuis que
les 23 lots VIDES du Reader sont retirés (accord de Fabien, 2026-12-25 : aucune card, aucun fichier).
La purge à seuil de durée (`retention.purge_expired_media`) ne remplace pas ce relevé : elle suit l'âge et
le compte, pas la preuve — et mesurée ce jour-là, elle n'efface rien : aucun compte n'a de durée finie
(`retention_days_by_user()` vide), les huit comptes de test compris. ✅ L'effacement d'office des
seules lignes prouvées est DÉCIDÉ (Fabien, 2026-12-25 : « Ok pour l'effacement des témoins prouvés »).
Gardes : `tests_media_tests_hygiene.LesTemoinsSeReconnaissentAuNomTest`.

---

## 4. Contrainte qui dicte l'ordre : le GPU

### 4.0 Le mode « sans GPU » est RÉEL depuis le 2026-09-06 — il ne l'était pas avant

> Question de Fabien : *« on a normalement des modes dans les tests nocturnes pour n'effectuer
> que des parties des tests, notamment pour écarter les tests mettant en œuvre le GPU. On est
> ok ? »* — mesuré : **non, pas vraiment.**

`Scenario.vram_gb` était déclaré sur **chaque** scénario depuis l'origine, commenté « info de
planification »… et **lu par personne**. Aucun filtre ne s'en servait. L'exclusion du GPU
reposait entièrement sur le fait de SAVOIR que `model_loaded` et `output` sont les étages GPU,
et sur la discipline de passer `--stage`. *Un champ qui a l'air d'une garde sans en être une est
pire qu'un champ absent : il fait croire que la protection existe.*

| commutateur | effet |
|---|---|
| *(défaut)* | **écarte tout scénario déclarant `vram_gb > 0`** — le passage nocturne est sans GPU |
| `--with-gpu` | les réintègre |
| `--max-vram N` | plafond intermédiaire, pour rouvrir le GPU **progressivement** plutôt qu'en tout-ou-rien |

**L'exclusion n'est jamais silencieuse** : le runner NOMME les scénarios écartés, leur VRAM, et
dit comment les rejouer — une exclusion muette se lit comme une couverture. Mesuré au
branchement : **225 scénarios sans GPU, 227 avec** (`enhancer.deepfilternet_load` 1 Go,
`transcriber.asr_load` 10 Go).

**Conséquence directe, et c'est la doctrine retenue (Fabien, 06/09)** : les scénarios GPU
s'ÉCRIVENT et s'ENREGISTRENT — ils sont simplement écartés du passage. *Un scénario qu'on
n'écrit pas n'existera jamais ; un scénario écrit et non joué attend.*

⚠ Le filtre porte sur ce qui est **DÉCLARÉ**. Il ne peut pas deviner qu'un scénario à `0`
touche le GPU par un chemin détourné — le triage VLM d'une batterie UI a provoqué deux crashs
hôte le 02/09 en étant parfaitement « sans VRAM déclarée ». La déclaration engage son auteur ;
`wama/common/tests/tests_nightly_modes.py` (6 tests) vérifie que le filtre agit, qu'il le dit, et
qu'aucun scénario d'étage `model_loaded` ne part à `0`. ⚠ L'étage `output` n'est PAS soumis à
la même exigence : `studio.pipeline.converter` va au résultat en ffmpeg pur — **c'est la CHARGE
qui décide, pas la profondeur**.

Les gestes 8–13 exigent un **traitement réel**. Or la règle est absolue ici : **jamais de charge
GPU en WSL2 déclenchée par l'assistant, ni de job GPU nocturne** (crashs hôte répétés,
`reference_wsl_gpu_windows_update_regression`). Deux issues, aucune n'est un détail :

1. **Commencer par les apps sans GPU** — le **converter** tourne sur ffmpeg/pandoc, en CPU. Il
   sert de patron pour toute la famille « avec traitement ».
2. **Traitement-jouet** pour les autres (entrée minuscule, modèle le plus léger), à n'activer que
   sur décision explicite de Fabien.

### 4bis. La pyramide des niveaux est DÉSÉQUILIBRÉE — et c'est une DÉCISION, pas un trou

> Relevé mesuré le 2026-08-25 (`nightly_tests.REGISTRY`, 89 scénarios, 0 désactivé). Écrit ici
> **parce qu'un prochain relevé lirait ces chiffres comme un défaut** et « corrigerait » une
> priorité que Fabien a délibérément posée ailleurs.

Les niveaux prévus existent tous — `STAGES = ("wired", "ui", "consistency", "model_loaded", "output")`,
soit exactement la gradation « sans GPU → chargement de modèle → génération ». Leur occupation :

| niveau | scénarios | qui |
|---|---|---|
| `ui` | **72** (81 %) | les 15 apps |
| `consistency` | 9 | `common` seul |
| `wired` | 5 | common, synthesizer, transcriber |
| `model_loaded` | **2** | enhancer, transcriber |
| `output` | **1** | studio |

**Pourquoi c'est ainsi (Fabien, 2026-08-25) — deux raisons, aucune n'est un oubli :**
1. **Les crashs hôte interdisent de laisser tourner une charge GPU** (1 à 2 arrêts non prévus par
   jour, cf. §4 ci-dessus). Les étages `model_loaded` et `output` sont donc *bloqués par l'infra*,
   pas par un manque d'écriture de tests. ✅ *Levé le 2026-09-28 : instabilité déclarée résolue
   (alimentation remplacée le 21/09) — la raison 1 ne tient plus, la raison 2 reste.*
2. **Les tests servent aujourd'hui à TERMINER LE PORTAGE des apps** — éprouver la chaîne
   d'auto-génération et clore cette marche est la priorité en cours. Or c'est précisément ce que
   le niveau `ui` mesure. Le déséquilibre est donc l'image fidèle de l'objectif du moment.

**Ce qui est acté** : alimenter les étages hauts se fera **progressivement, sans priorité**, une
fois le portage clos et l'infra stabilisée. ⚠ Ne pas en faire un critère ni une alerte : un
indicateur qu'on « corrige » par réflexe déplacerait l'effort hors de la priorité réelle.

⚠ Et l'idée de scénarios pilotés par des **tâches types données à l'AI-Assistant** n'est pas à
créer : elle existe déjà partiellement — `common/nightly_scenarios.py` exerce `tool_api`
(`_run_tool_api_inventaire`, `_run_tool_api_lectures`). C'est le point d'accroche à réutiliser le
jour où on montera d'un étage, pas un chantier neuf.

### 4ter — OÙ PASSENT RÉELLEMENT LES HEURES, et ce que la cadence par type de modèle coûterait

Demande de Fabien, 2026-09-27 : *« décomposer les tests nocturnes pour la partie GPU en
sous-catégories par types de modèles, pour ne pas encombrer des heures chaque nuit avec des tests
qui ne sont pas nécessaires quotidiennement, mais plutôt hebdomadaires ou mensuels. »*

**Ventilation MESURÉE** du dernier passage complet (`logs/nightly_tests/nightly_20260926_233909.json`,
359 scénarios, 8 182 s = 2 h 16) — `duration_s` est déjà porté par scénario (`ScenarioResult`),
il n'y a rien à instrumenter, seulement à lire :

| stage | n | cumul | part |
|---|---|---|---|
| `ui` | 287 | 4 320 s | **52,8 %** |
| `suite` | 19 | 3 402 s | **41,6 %** (dont `wama.common.suite` seul : 1 822 s) |
| `consistency` | 11 | 373 s | 4,6 % |
| `output` | 35 | 44 s | 0,5 % |
| `model_loaded` | **2** | **42 s** | **0,5 %** |

⭐ **Aujourd'hui la partie GPU ne coûte rien** — et c'est le symptôme de ce qui n'existe pas
encore : le `model_loaded` générique, dont §8 dit depuis longtemps qu'il attend une décision de
Fabien (« quels modèles, à quelle fréquence »). **La demande EST cette décision.** Conséquence
pratique : on ne décompose pas un existant lourd, **on pose la cadence avant de construire** — ce
qui coûte infiniment moins. Et si l'objectif est de RACCOURCIR la nuit, la cadence devrait porter
d'abord sur `ui` et `suite`, qui pèsent 94 % à eux deux.

⚠⚠ **Ce qui N'EST PAS un trou, contrairement à ce que j'ai d'abord écrit** : la campagne nocturne
est **déclarée DANS le gouverneur** — `resource_governor.py` : pseudo-app `"_nightly_tests":
"basse"`, avec le commentaire *« Charge des modèles, donc file GPU, mais ne doit JAMAIS passer
devant un traitement demandé par un utilisateur »*. Et tout chargement de modèle est enregistré au
gouverneur **par construction** : `common/backends/base.py` enveloppe `load`/`unload`/`process` par
`__init_subclass__` à n'importe quelle profondeur d'héritage (« sans ce module, le gouverneur ne
verrait rien »), registre Redis **cross-process**.
`--with-gpu` / `--max-vram` est un choix d'**ORDONNANCEMENT** (quels scénarios jouer), pas le
mécanisme de sécurité ; et le gate `NIGHTLY_TESTS_ENABLED` répondait à l'**instabilité hôte**.
*Preuve empirique que la campagne GPU n'a jamais tourné ici : le fichier d'état du
`PersistentScheduler` ne porte que 9 entrées, et `nightly-functional-tests` n'en fait pas partie.*
✅ **2026-09-28 — instabilité déclarée RÉSOLUE par Fabien** (alimentation remplacée le 21/09,
`INFRA_WSL_VS_WINDOWS §ÉTAT AU 2026-09-28`) : la suite fonctionnelle est planifiée **par défaut**
(`NIGHTLY_TESTS_ENABLED=0` la retire), dans une **plage réservée** placée après toute la
maintenance — cohérence 04:15, fonctionnelle 04:30, durée réservée MESURÉE sur les rapports
(`common/services/calendar.py::BEAT_WINDOWS`) ; `tests_calendar` rougit si une autre entrée
planifiée y entre. Effectif au prochain redémarrage de beat.

✅ **DÉCIDÉ ET LIVRÉ le 2026-10-13** (Fabien : *« distinguer les tests qui doivent tourner chaque
nuit et qui sont courts, des tests qui peuvent tourner moins souvent, de façon hebdomadaire, la nuit
le week-end »*) — sous une forme plus courte que celle proposée ci-dessous : deux cadences
(`daily` / `weekly`, pas de mensuelle), et une cadence **DÉRIVÉE** de ce que chaque scénario déclare
déjà (`nightly_tests.scenario_cadence` : suite Django, VRAM déclarée ou jumelle ⇒ hebdomadaire), le
champ `Scenario.cadence` ne servant qu'à s'écarter de la règle. Filtre, tâche, commande
(`--cadence`) et entrées beat dans le même commit, par `select_scenarios`, leçon de `vram_gb` tenue.
Mesuré sur la campagne complète du 13/10 (6 h 13) : quotidiens **116 min** (lundi → samedi, 04:30),
hebdomadaires **248 min** (dimanche 04:30) ; la cohérence garde son entrée de 04:15 et sort des deux
campagnes (elle était jouée deux fois). Le lien vers le TYPE de modèle reste à faire (ci-dessous).

**Forme proposée le 28/09** (historique) : un champ déclaratif `cadence`
(`daily`/`weekly`/`monthly`) sur `Scenario` — qui n'en porte aucun aujourd'hui —, son filtre posé
**dans la tâche Celery** et non seulement dans la commande, et trois entrées beat (`crontab` sait
faire `day_of_week` et `day_of_month`). ⚠ **Avec sa leçon** : `vram_gb` a été *déclaré depuis
l'origine et lu par personne* — un champ sans son filtre ET son entrée beat dans le même commit ne
vaut rien. Le lien vers le TYPE de modèle n'a aucun registre aujourd'hui (motif
`ModelTask|model_type` dans les modules nocturnes → 0), mais `ModelTask` existe (27 valeurs, et sa
docstring dit *« c'est l'axe qui compte pour ÉVALUER un modèle »*) et `backend_inventory` déclare
déjà backend → modèles → VRAM : le `model_loaded` générique se **dérive**, il ne s'écrit pas
modèle par modèle.

🔚 C'est aussi là que se brancheraient les **corpus open data d'évaluation ASR** — décision de
Fabien du même jour, consignée en `docs/construction/ia/WAMA_QUALITE.md §9bis` : les jeux open data
tournent au nocturne, les audios personnels passent par la card.

---

## 5. Le second chantier : la grille d'adoption ne couvre pas tous les mécanismes

Demande de Fabien (2026-08-22) : « mettre à jour la grille de conformité pour qu'elle reflète
tous les mécanismes ». Ce n'est pas à estimer — **c'est mesuré** par
`mecanismes_scan.mechanisms_without_criterion()`, qui exploite le champ `mechanism` des critères
(ex-`mecanismes_sans_critere()` / `mecanisme`, identifiants passés en anglais le 2026-09-15).

**Relevé du 2026-08-22 : 20 mécanismes ne sont vérifiés par AUCUN critère**, et 0 critère
orphelin (aucune liaison morte — le point positif).

| Mécanisme | Apps consommatrices | Mécanisme | Apps |
|---|---|---|---|
| `media_paths` | 10 | `output_formats` | 5 |
| `rag_gesture` (ex-`rag_geste`) | 10 | `video_utils` | 5 |
| `gateway_identity` | 10 | `audio_decode` | 4 |
| `manifests` | 8 | `document_export` | 3 |
| `notifications` | 8 | `llm` | 3 |
| `ffmpeg` | 5 | `audio_player` · `media_picker` · `media_probe` · `nightly_tests` · `task_skeleton` | 2 chacun |
| | | `model_coverage` · `provenance` · `resource_governor` · `run_outcome` | 1 chacun |

**Priorité par cardinalité** : un mécanisme adopté par 10 apps et vérifié par rien est le plus
coûteux à laisser dériver. `media_paths`, `rag_gesture` (ex-`rag_geste`, clé renommée —
`common/mecanismes.py:940`, relevé le 2026-10-31), `gateway_identity`, `manifests`,
`notifications` d'abord.

### ⚠ Le scan a une MAILLE TROP GROSSIÈRE (constat de Fabien, 2026-08-23)

Question posée : « si les mécanismes de suppression/duplication sont au registre, comment
peut-on être vert partout alors que les noms diffèrent ? ».

Réponse vérifiée : **la grille n'est pas GÉNÉRÉE depuis le registre.** Le champ `mecanisme` d'un
critère est un simple *lien*, servant à repérer les mécanismes que rien ne vérifie. Or ce scan
travaille à la maille du **mécanisme**, alors qu'un mécanisme héberge **plusieurs comportements**.

Cas mesuré : `queue_front` héberge `queue-actions.js` (dupliquer **et** supprimer), le collapse
de lot, le focus de card et les `data-wama-*`. Il porte **deux** critères — il n'a donc JAMAIS
été signalé comme non couvert, pendant que **personne ne vérifiait la suppression**. Un mécanisme
à cinq comportements avec un seul critère compte comme « couvert » ; les quatre autres sont
invisibles.

**Ce n'est pas un défaut de génération, c'est un défaut de granularité.** La correction est la
matrice du §3bis : elle énumère des **actions**, pas des mécanismes — et une action se vérifie
ou ne se vérifie pas, sans moyenne possible.

**Application concrète (2026-08-23)** : `queue_front` porte désormais **trois** critères —
`duplicate_wiring`, `delete_wiring`, `settings_wiring` — un par ACTION, jamais un pour le
mécanisme. C'est la forme que doit prendre la réponse au relevé ci-dessus : découper par
comportement là où le mécanisme en héberge plusieurs, et non ajouter un critère par ligne du
tableau des 20.

> ⚠ **Et un critère par action ne suffit toujours pas.** `settings_wiring` est passé **vert sur
> 10/10 le jour de son écriture** — parce qu'il mesure ce qu'il peut mesurer : deux présences
> dans le code (le bouton au contrat, l'ouvreur déclaré). Il ne voit pas un ouvreur qui lève, une
> modale qui s'ouvre vide, un second handler qui la referme. **Le vert d'un critère neuf n'est
> pas une bonne nouvelle, c'est le moment où il faut aller cliquer** — c'est exactement pourquoi
> `<app>.settings` a été écrit dans la même passe, et non « plus tard quand on aura le temps ».

⚠ Ne PAS écrire un critère par mécanisme mécaniquement : certains (`resource_governor`,
`provenance`) sont des briques de niveau **système**, pas d'app — un critère par app n'y aurait
pas de sens. Le scan signale un manque de couverture, il ne dicte pas la réponse.

---

## 6. Ordre d'exécution retenu

> **État remis à jour le 2026-10-31** sur le §3 du même document (la colonne « État » d'origine
> est gardée, barrée, quand elle disait l'état du 28/08) : phase 1 ✅, phase 3 ✅ sur le
> converter (reste l'extension), phase 4 🔄, phase 5 ✅.

| Phase | Contenu | GPU | État |
|---|---|---|---|
| **1** | Gestes **2 à 6** + geste 14 — paramètres, dupliquer, supprimer, tout effacer, inspecteur, fichier de lot. Purement UI + base. ⚠ Le geste 7 (création par le bouton primaire) a été **requalifié geste GPU** le 27/08 (§3) : hors session, remplacé en phase 1 par le geste 14 | non | ✅ (relevé le 2026-10-31, §3) — geste 2 **ENTIER** (06/09), gestes 3-4 (22/08), geste 6 ENTIER (28/08), geste 5 (28/08), geste 14 **ENTIER** (28/08, `<app>.folder_import` compris), geste 7 ✅ `<app>.add` (2026-10-01, plus GPU depuis la règle des deux temps). ~~🔄 **geste 2 à moitié (23/08)**, … geste 14 aux TROIS QUARTS … ; **reste la 2ᵉ moitié du geste 2 et la voie d'import récursive** (+ 7 côté Fabien, GPU)~~ |
| **2** | Câbler les résultats nocturnes en **grille fonctionnelle** : `nightly_*.json` → agrégat geste × app, rendu comme `/apps/` le fait pour l'adoption | non | ✅ **LIVRÉE le 2026-09-01** — `nightly_tests.functional_grid()` : dernier verdict de CHAQUE scénario (jamais « le dernier run », souvent partiel), scénarios jamais exécutés VISIBLES (`∅ jamais` — ne montrer que ce qui a tourné surestimerait la couverture), rendue sous la grille d'adoption sur `/common/apps/` avec le détail des non-verts (motif + date). Vérifiée au navigateur (2 grilles distinctes, 0 erreur console) |
| **3** | Gestes **8 à 13** sur le **converter** (CPU) comme patron, puis extension | CPU d'abord | ✅ converter (relevé le 2026-10-31, §3 : `<app>.processing` 06/09, `<app>.batch_processing` 07/09, `<app>.worker_death` 10/10) — ⏳ extension GPU aux autres apps (« écrit et écarté ») ; ~~⏳~~ |
| **4** | Critères pour les **20 mécanismes non couverts**, par cardinalité décroissante | non | 🔄 (relevé le 2026-10-31) — `media_paths` et `task_skeleton` ont désormais un critère (`conformity_checker.py:2756`, `:2605`) ; ~~le reste non remesuré~~ **remesuré le 2026-11-01 : 57 mécanismes de niveau app sans critère** (`mechanisms_without_criterion()` — le registre a grandi depuis le relevé des « 20 ») ; en tête, adoptés par ≥ 5 apps : `export_formats` (9), `model_keys` (7), `output_formats` (7), `during_preview_variants` (6), `process_runs` (5) ; ~~⏳~~ |
| **5** | Voie d'import restante (geste 14) : le **récursif** — URL livrée le 28/08 (`<app>.url_import`), « Envoyer vers » le 28/08 (`<app>.send_to`), fichier de lot le 27/08 | non | ✅ **4 sur 4** — récursif `<app>.folder_import` (28/08, §3 geste 14 ; relevé le 2026-10-31) ; ~~🔄 3 sur 4~~ |

---

## Voir aussi

- `WAMA_APP_CONVENTIONS.md` — les conventions que mesure la grille d'adoption + la table des
  composants obligatoires (= le catalogue des gestes, sous sa forme non exécutable) ; les
  critères eux-mêmes : `conformity_checker.CRITERIA` et `/apps/` (corrigé le 2026-10-31).
- `WAMA_MECANISMES.md` — index généré des mécanismes transversaux ; c'est lui qui alimente le
  scan de couverture du §5.
- `WAMA_APP_GENERATION_ROUTE.md §11` — les trous de la route ; #26 y est reclassé : il demandait
  un critère de grille pour un défaut que la grille ne peut pas voir (§1).
- `suivi/journal/2026-06.md` « Tests fonctionnels nocturnes » — le runner, le registre, la sérialisation
  VRAM-aware.


---

## 7. La grille des DROITS : BRANCHÉE le 2026-09-01 — et son premier verdict

L'instrument était **complet et débranché** : `rights_matrix.py` contenait les deux runners
ET leur registreur `register_rights_scenarios()` — qu'aucun appelant ne nommait. La 3ᵉ
grille n'avait donc jamais tourné (0 trace dans les `nightly_*.json`). Le motif « brique
sans consommateur », sur une garde de SÉCURITÉ. Branchée par UNE ligne
(`nightly_scenarios.register_scenarios()` appelle le registreur du domicile) ; rendue sur
`/common/apps/` en **section propre** (orthogonale — pas fondue dans la fonctionnelle, les
scénarios `common.rights_*` en sont extraits pour ne pas compter deux fois).

**Premier verdict (2026-09-01), deux DÉSACCORDS — c'est la grille qui paie :**

| Scénario | Verdict | Nature |
|---|---|---|
| `common.rights_matrix` | ✅ (02/09) **accord complet décision↔serveur** — 68 couples, 14/16 apps discriminantes | le « 3 ACCÈS NON DÛS » initial accusait la VUE d'un défaut de l'ATTENDU : `api_models_db` porte `@login_required` DÉLIBÉRÉMENT (sept pages d'apps consomment ce catalogue pour leurs selects — le droit du model_manager viderait leurs selects). La surface déclare désormais son contrat propre (`Surface.attendu_commun` : « authentifié suffit »), jamais retiré de la mesure en silence — sa colonne rejoint les « non discriminantes » NOMMÉES. ⚠ Limite assumée : la branche JSON de `_deny` n'est plus exercée par aucune surface de la matrice (le verdict le dit à chaque run) — à réarmer le jour où une API à refus attendu existe |
| `common.rights_anonymous` | ❌ (V3, re-ciblé le 02/09) **7 apps où un visiteur POURRAIT AGIR** + **le converter — l'app d'essai de la décision — est la SEULE à refuser** (`@login_required` sur son upload, `views.py:216`) : la politique « refus partout sauf converter » est inversée DANS LES DEUX SENS | rouge ASSUMÉ tant que la garde serveur n'est pas construite (chantier avatar/accueil, après portage) — mais l'anomalie converter est un fait à part, même famille que « converter_01 ouvert en anonyme, fermé connecté » (30/08) |

> ✅ **Depuis (relevé le 2026-10-31)** : la garde serveur est posée le **2026-10-03**
> (`wama/accounts/middleware.py:9-28`, `AppAccessMiddleware` : le visiteur sans session voit les
> pages et ne peut rien faire, sauf sur une app `public`) et le **converter est ouvert** au
> visiteur le **2026-10-04** (identité éphémère de session, `accounts/visitors.py`). Le scénario
> `common.rights_anonymous` rend le contrat TENU dans les deux sens — « 9 refus, converter seul
> ouvert » (`wama/common/services/rights_matrix.py:504-508`, verdict l.588 ; mesure citée par la
> docstring, non rejouée ici). Le rouge « assumé » de la table ci-dessus est une trace du 02/09.
> → *2026-12-27 : le contrat est « refus partout », converter compris (`PROFILES_PERMISSIONS §1.4`).*

⚠ Ne pas « corriger » le rouge `anonymous` en ouvrant `accessible()` à l'anonyme ni en
vérouillant les index : la décision est le visiteur GUIDÉ, c'est le SCÉNARIO qui se recale.
*(Décision du 02/09, renversée le 2026-12-27 : les index sont fermés sans compte.)*


### §7bis. Le re-ciblage de `rights_anonymous` — trois versions en une journée, et pourquoi

| V | Mesure | Sort |
|---|---|---|
| V1 (d'origine) | GET anonyme sur les INDEX | rouge sur la POLITIQUE même (« visiteur guidé » : les pages se voient) — accusait la décision |
| V2 (02/09, matin) | GET anonyme sur les routes `@require_POST` (405 = « vue atteinte ») | **RÉFUTÉE à sa première contre-vérification** : `@require_POST` est posé DEVANT la garde d'accès — son 405 répond à tout GET, gardé ou pas. *Un verdict d'instrument se contre-vérifie sur UNE vue réelle avant d'accuser 34.* |
| V3 (02/09, retenue) | **POST anonyme À VIDE** sur `upload`, jeton CSRF réel (sans lui le 403 CSRF tombe AVANT les gardes et ne prouve rien), ceinture ORM (aucun objet ne doit naître — vérifié, supprimé et DIT sinon) | verdict au contrat de la décision, dans les DEUX sens (le converter gardé est aussi un écart) |


## 8. Les tests PYTHON : génériques par défaut, par app seulement pour le spécifique (2026-09-26)

> Question de Fabien : *« Les tests sont censés être génériques et se faire dans toutes les
> app, pas app par app […] Je me rends compte que la plupart des app ont leurs propres tests y
> compris scénarios nocturnes dans l'app elle-même. Est-ce normal ? […] Oui je veux qu'un test
> soit générique et s'applique à toutes les applications par défaut en schéma-driven. Sinon, on
> multiplie les tests. »* Déclenché par un défaut réel : le filtre de parole du transcriber
> n'était que dans la modale ⚙, et AUCUN test ne compare les deux surfaces — l'app le montrait,
> personne ne le mesurait.

**La règle** : un CONTRAT transverse (route de réglages, dépôt, lot, squelette de tâche,
réglages utilisateur, surfaces, rendu de card, fichiers servis…) se teste UNE fois dans
`wama/common/tests_*.py`, en bouclant sur les DÉCLARATIONS (`APP_CATALOG`, `schema_for_app`,
`declared_param_schemas`, registres) — une app neuve y entre sans une ligne de test. Un test
dans `wama/<app>/` n'est légitime que pour un comportement PROPRE à l'app. Même règle pour les
scénarios nocturnes (`<app>/nightly_scenarios.py`). Un test d'ADOPTION écrit dans l'app qui
adopte est le symptôme à éviter : j'en ai écrit un le jour même (`transcriber/tests_panel_settings`).

**Mesure du 2026-09-26** (lecture des corps de test, 8 apps médias ; describer et avatarizer
n'ont aucun test propre) — méthodes de test par catégorie :

| | spécifique (A) | déjà couvert par un générique (B) | contrat transverse testé dans UNE app (C) |
|---|---|---|---|
| total | **146** | **7** | **31** |

La duplication pure (B) est faible ; le vrai trou est **C** : 31 contrats transverses gardés
dans une seule app, donc NON gardés dans les neuf autres. Les génériques qui bouclent déjà sur
les apps : `tests_endpoints`, `tests_queue_delete_contract`, `tests_import_contract`,
`tests_queue_dnd`, `tests_intent_vision`, `tests_result_evaluation`, `tests_backend_inventory`,
`tests_catalogues`, `tests_media_paths`, `tests_send_to`, `tests_volet`… et les gestes
navigateur `ui_smoke*.register_*_scenarios`.

**Livré le jour même** : `tests_settings_surfaces` — pour TOUTES les apps, la modale ⚙ et le
volet offrent les mêmes réglages, lus du schéma. Il a mesuré **9 écarts** dans 4 apps
(avatarizer ×5, composer `prompt`, enhancer audio `output_format`/`output_quality`, reader
`quality_intent` au volet seul) : listés, non tranchés, la liste ne peut que BAISSER.

**✅ *(relevé du 2026-12-26 : les cinq contrats sont posés le 26/09 (§8.1) ; ne restent que ses « Restes
».)* Les contrats à généraliser, dans l'ordre** (chacun remplace des tests d'app) :
1. **Route de réglages d'un élément** (`update_settings`) : FormData ET JSON écrivent les champs
   du schéma, vide = effacé/auto, hors choix = ignoré — aujourd'hui dans reader, enhancer,
   transcriber, converter ; `ItemEditRouteConventionTest` ne vérifie que le nom et le chemin.
2. **Propriété et cycle par les vues** : l'élément d'un AUTRE utilisateur → 404/403 sur toute
   route à identifiant (étendre `EveryEndpointAnswersTest` d'un témoin d'autrui) ; ▶ tâche
   doublée → RUNNING + `task_id` ; progression lisible ; extension refusée (synthesizer seul).
3. **Volet ↔ réglages utilisateur ↔ dépôt** : tout param `panel` est un réglage utilisateur, un
   dépôt garde ce qu'il poste, un dépôt vide prend les défauts (transcriber, converter).
4. **Issue par le squelette** (`run_item_task`, backend doublé) : succès → SUCCESS, 100 %,
   `finished_at` ; échec → FAILURE avec son message (transcriber, enhancer).
5. **Fichiers servis et rendus** : `staticfiles/` = source pour tout JS d'app, scripts inline
   parsés par V8, `card_html` rend une card réelle, le ZIP de lot contient les sorties.

**Corrections annexes** : les listes d'apps ÉCRITES À LA MAIN de `tests_import_contract`
(`PORTEES`, 7 apps : composer, imager, avatarizer absents) et de `tests_model_anatomy`
(`SOURCES`) doivent se dériver du registre ; les tests du backend audio.cpp (commun) vivent dans
le fichier de tests du composer, et `tests_intent_vision` porte des classes propres à une app — à ranger.

**Scénarios nocturnes par app** : `transcriber.asr_load` et `enhancer.deepfilternet_load` sont
le MÊME geste écrit deux fois (charger un backend du contrat commun, vérifier, décharger). Sa
forme générique existe à portée — l'inventaire `backend_inventory` déclare chaque backend, sa
VRAM et ses paquets — mais charger chaque nuit TOUS les modèles présents (plusieurs dizaines
de Go pour l'image) est une **décision de Fabien** (lesquels, à quelle fréquence).
`studio.pipeline.converter` est légitime : c'est le monde studio.

### §8.1 ✅ Les cinq contrats POSÉS le 2026-09-26 (même journée, demande de Fabien : « commence par 1 et 3, puis enchaîne les autres »)

| contrat | module commun | apps mesurées | ce qu'il a TROUVÉ à son premier passage (corrigé le jour même) |
|---|---|---|---|
| 1 — route de réglages d'un élément | `tests_item_settings_contract` | les 9 apps à route par élément | JSON de l'inspecteur **jamais écrit** : synthesizer, avatarizer, enhancer, composer, imager (vues lisant `request.POST` seul) ; converter n'écrivait qu'un blob `options_json` ; valeur hors choix → **500** (transcriber, describer_01) ou **écrite** (describer) ; avatarizer remettait `use_enhancer` à faux s'il n'était pas posté ; composer **relançait** la génération par défaut à tout enregistrement sans `restart` |
| 2 — propriété et cycle | `tests_endpoints.AnotherUsersElementTest`, `tests_item_lifecycle_contract` | toute route à identifiant (GET+POST) ; ▶ de 10 apps, progression de 8 | rien : aucune route ne sert ni ne change l'élément d'autrui (contre-épreuve : le parcours voit bien des 200 sur ses propres éléments) |
| 3 — volet ↔ réglages utilisateur ↔ dépôt | `tests_panel_user_settings`, `tests_import_contract` | 2 apps dérivées + 8 listées à la baisse ; dépôt : 5 apps | l'enhancer créait l'élément avec ses défauts stockés en ignorant le volet ; transcriber et describer acceptaient un `.xyz` (élément créé), le reader répondait 200 vide |
| 4 — issue par le squelette | `tests_task_skeleton_contract` | les 5 adoptants du critère `task_skeleton` | rien |
| 5 — fichiers servis et rendus | `tests_served_assets_contract`, `tests_queue_delete_contract` (card rendue) | 82 JS/CSS, les pages index de toutes les apps, `card_html` de 11 surfaces | rien |

**Au commun, pour que les apps adoptent au lieu de recopier** : `apply_item_settings` ignore une
valeur hors des `choices` du modèle (le reader le faisait à la main) ; `app_registry.accepts_file`
(les extensions DÉCLARÉES, jamais une liste de vue — celle du reader est retirée) ;
`model_declarations.declarations(app)` ; `param_schema.panel_*` (portés de l'imager le matin même).

**Listes écrites à la main → DÉRIVÉES** : `tests_import_contract.PORTEES` (critère `import_front`,
hors mode attache, rôles de la politique d'accès, témoin par NATURE déclarée ; seules restent
déclarées les deux particularités qu'aucune déclaration ne porte, `UPLOAD_QUIRKS`) ;
`tests_model_anatomy.SOURCES` (toutes les apps par la convention).

**Tests d'app retirés parce que tenus par un générique** : reader (2), synthesizer (`ViewsTest` ×7,
`PerformanceTest` ×2 — il testait l'ORM de Django), transcriber (2), converter (1), imager (2) ;
les tests du backend COMMUN audio.cpp quittent le fichier de tests du composer pour `common/tests/tests_audiocpp_backend.py`.
Chaque fichier d'app garde son SPÉCIFIQUE et le dit en tête.

**⏳ Restes** : le ZIP de lot contient les sorties (converter seul — il faut de vraies sorties) ;
les classes propres à une app dans `tests_intent_vision` ; les 7 apps aux réglages utilisateur
écrits à la main (`NOT_YET_DERIVED` ; l'anonymizer en est sorti le 2026-09-27 — brique commune
`user_settings.*_panel_*`, dont le contrat `PanelSettingsBrickTest` vaut pour toute app dérivée ;
describer, reader, composer, avatarizer, synthesizer et enhancer le 2026-10-18, avec la NAISSANCE
de leurs éléments par la cascade commune `new_element_settings` — critère `birth_settings_common`,
garde `tests_birth_settings` ; le converter le 2026-10-19 — `NOT_YET_DERIVED` est vide)
et les 9 écarts modale/volet (`DECLARED_GAPS`) — décisions et
portages, pas des tests ; le `model_loaded` nocturne générique (décision de Fabien : quels modèles,
quelle fréquence). Côté UI (consigne du même jour) : le moins de rechargement de page possible —
`refreshCard` plutôt que `location.reload()` (l'enregistrement du volet de lot en fait encore un
dans anonymizer, imager, enhancer).

---

## 9. Les rouges de la grille FONCTIONNELLE des apps portées : TEST ou BUG ? (2026-10-13)

> Question de Fabien : *« Je vois qu'il y a des erreurs dans la grille fonctionnelle pour les
> applications portées. Est-ce que ce sont des problèmes des tests eux-mêmes ou de vrais bugs ? »*
> Sources : le passage complet de la nuit (`nightly_20261013_105541`, GPU compris), puis trois
> rejeux de jour, sans GPU, sur le code de l'arbre. Chaque rouge a été rejoué ou sondé avant
> d'être classé. Aucun n'a été classé d'après son seul message.

**La majorité venait de l'instrument ou de l'environnement, mais quatre vrais bugs se cachaient
dessous.** Un rouge d'instrument masque un défaut réel : tant que le scénario tombe avant le
geste, il ne mesure pas l'app.

| rouge | cause MESURÉE | nature | ce qui a été fait |
|---|---|---|---|
| `<app>.processing` / `batch_processing` (6 apps) | la campagne nocturne tourne ELLE-MÊME comme tâche sur le worker `gpu` (`--pool=solo`, `settings.py` : `common.run_nightly_tests` → file `gpu`, 5 h 30 le 12/10). Ses scénarios lancent des tâches sur la même file, qui attendent qu'elle finisse. Journal du 12/10 : les tâches démarrent à 11:29:18, juste après la campagne, sur des éléments déjà effacés (« introuvable »). C'est le blocage déjà décrit pour le Studio (`settings.py`, orchestrateur sur une file dédiée) | **infrastructure du nocturne** | ✅ **décidé par Fabien le jour même** : file DÉDIÉE `nightly` et son worker (`scripts/wama_services.sh`, solo) ; les deux `model_loaded` passent en tête de la campagne hebdomadaire, avant que ses traitements occupent la carte ; garde `tests_worker_watchdog.test_every_routed_queue_has_its_worker` |
| anonymizer : 5 gestes sur `Page.goto … networkidle` | `GET /anonymizer/sam3/status/` (pastille du volet, à CHAQUE page) faisait **`import sam3` : 57 s** (torch compris), contre 5 ms pour `find_spec`. Un worker gunicorn neuf restait bloqué dessus, et la découverte des modèles payait la même chose | **bug** | `sam3_manager.check_sam3_installed` passe par `find_spec`, la version par les métadonnées ; garde `anonymizer.tests_task.Sam3StatusWithoutImportTest` (contre-épreuve rouge) |
| `reader.batch_actions` | ⧉ de lot : **deux POST par clic**. `reader.js` branchait encore ▶ ⧉ 🗑 sur la card mère, alors que la brique commune les tient déjà ⇒ deux copies du lot, ▶ lancé deux fois | **bug** | R121 ; garde `tests_queue_delete_contract.BatchActionsOwnedByTheBrickTest` (rejoué vert) |
| `reader.queue_dnd` | `scroll_into_view_if_needed` sur un HANDLE obtenu avant les clics de sélection : une card re-rendue entre-temps laisse un nœud mort. Sonde : aucune card n'est re-rendue sur une page au repos (reader, converter) | **instrument** | un locator, qui se résout à nouveau (leçon déjà écrite pour `settings` et l'aperçu) ; rejoué vert sur reader, converter, enhancer |
| composer / synthesizer : référence refusée | une désignation REFUSÉE (fichier d'un autre) était ignorée en silence : la card naissait sans le morceau ou la voix, sans un mot. Trouvé par la contre-épreuve d'un test AVEUGLE (`test_a_port_rejects_someone_elses_file` restait vert garde neutralisée : un fichier pris par COPIE ne laisse aucune référence au chemin d'autrui) | **bug** | refus 400 avec motif, AVANT toute création (comme l'imager et l'avatarizer) ; le test exige le refus dit (contre-épreuve : 4 rouges) |
| ajout générique : `warning` | les vues générées répondent `warning` (réserve d'un ajout), que ni `WamaApp.addToQueue` ni `WamaImport` ne lisaient | **bug** (jumelles) | toast « warning » dans les deux briques |
| `enhancer.settings` / `clear_all` | deux cards AUDIO laissées le 04/10 dans l'onglet masqué : le scénario comptait toute la page, alors que chaque onglet de domaine a sa file, son ⚙ et son « Tout effacer » | **instrument** | `ui_smoke.IN_SHOWN_PANE_JS` / `IDS_SHOWN_CARDS_JS` : l'onglet affiché seul (rejoués verts) |
| `composer.batch_processing` | deux fichiers posés sur un champ à fichier UNIQUE : Playwright refuse | **instrument** | non applicable, avec sa raison |
| `common.released_files` | lecture ORM DANS le contexte Playwright (`SynchronousOnlyOperation`) | **instrument** | brique existante `_in_plain_thread` (rejoué vert) |
| `processing` de jour, `Page.goto` de jour (reader, transcriber, describer) | serveur relancé PENDANT le passage (`ERR_CONNECTION_REFUSED` : 135 scénarios sur 206 au premier rejeu), charge de la campagne et des suites d'autres instances | **environnement** | rejoués verts ; aucune requête bloquée à la sonde |

**Tests Django rouges dans la même grille** (suites `wama.common`, `accounts`, `model_manager`,
`media_library` du 12/10) : `accounts` verte sur le code du jour ; **cinq tests en retard sur un
changement VOULU** — le port du composer renommé `work_audio` le 03/10 (`tests_port_designation`),
les options rangées par ORIGINE depuis le 05/10 (`tests_taxonomie_ollama`), le type MIME du
système (`audio/x-wav` sous WSL, `tests_picker_list`), une recopie du vocabulaire au lieu de
`known_types()` (`tests_surfaces`), une jumelle comptée comme app réelle
(`tests_result_evaluation`) ; et **un défaut du générateur** (`ItemEditRouteAliasTest`) : une vue
de réglages dont le nom n'est pas celui de sa route (l'imager, depuis le 29/09) recevait un
bouchon 501 (`views_gen`, `d['view_routes']`).

**Soldés le jour même (décisions de Fabien)** : la file dédiée et les deux cadences (§4ter) ;
`studio.pipeline.converter` — le scénario écrivait la CATÉGORIE `audio`, que la porte commune des
réglages de nœud (`f1c3d4e1`) refuse ; aucun graphe enregistré n'en porte (mesuré : 2 pipelines
`video`). Le scénario écrit une nature, et les choix du nœud « Sortie » se lisent aux natures
déclarées (`media_library.models.ASSET_TYPES`) — la liste écrite à la main en offrait 6 sur 10.

**🔚 Restes nommés, hors des 10 apps** : `media_library` (dépôt, dossier, « Tout effacer »,
recherche) et `studio.queue_search` — surfaces non portées sur la file commune ;
`wama.common.suite` dépasse son budget de 2400 s ; le ⚙ de lot de l'enhancer, de l'imager et de
l'avatarizer est ouvert par l'app SANS ouvreur déclaré à la brique (un avertissement console,
pas de double geste) ; contrôles de cohérence (corpus de manifestes, `doc_facts`, redondances,
intégrité des médias, vulnérabilités) — maintenance, pas des gestes.

## 10. Le CONTRASTE du texte — une mesure de RENDU, pas un geste (2026-10-16)

> Demande de Fabien : *« parfois le texte est écrit de la même couleur que le fond et est
> illisible »* — un défaut RÉCURRENT (gris sur le thème sombre, `text-dark` posé sur un fond
> sombre) qu'aucune des trois grilles ne voyait : ce n'est ni une adoption, ni un geste, ni un
> droit, c'est un RENDU.

**Deux moitiés, parce qu'aucune ne voit ce que voit l'autre :**
- **le navigateur mesure les couleurs RÉELLES** — `common.contrast` (`ui_smoke_contrast.py`) sur
  la page de chaque app réelle et chaque page du menu du compte, et la même mesure dans
  `<app>.preview`, sur les états qu'une file HABITÉE seule montre (cards, volet de la card
  sélectionnée, visionneuse ouverte). Le moteur est la règle `color-contrast` d'**axe-core** (la
  référence du domaine, v4.12.1, MPL-2.0), embarqué par `axe-playwright-python`, entré par la
  route `library` (manifeste, registre `Library`, page Licences) — jamais servi aux pages ;
- **le code refuse au commit** l'erreur qui n'a pas besoin d'un navigateur pour se voir : une
  classe de texte sombre (`text-dark`, `text-black`, `link-dark`, `btn-outline-dark`) sur un
  élément sans fond clair (`tests_contrast.DarkTextNeedsALightBackgroundTest`). Deux exceptions
  DÉCLARÉES, avec leur raison — le fond clair vient d'un PARENT, qu'une ligne ne montre pas ; une
  exception qui ne correspond plus à rien échoue aussi. ⚠ Une couleur RÉELLE ne se juge pas dans
  une source (classes, variables du thème, styles posés par le JS, fond hérité) : la moitié
  « code » ne prétend qu'à cette erreur-là.

**Le verdict** : rapport < 1,5 (le texte a presque la couleur du fond) → ÉCHEC ; sous le seuil
WCAG (4,5, ou 3 pour un grand texte) → listé par COMPOSANT (balise + première classe), sans échec —
un rouge permanent ne se lit plus, et un compte par nœud varierait avec les données.

**Mesuré le 2026-10-16** (site réel, compte de test) : aucun texte illisible sur 30 pages ; deux
composants communs sous 3:1, corrigés à leur domicile le jour même — le compteur de la barre de
filtres (`#6c757d` sur `#2b3035`, 2,83 → `#adb5bd`, 6,4 ; présent sur TOUTES les pages catalogue)
et la ligne méta des cards de la médiathèque (`#666`, 2,98 → `#a0a8b0`, 7,1).
🔚 **Restent faibles** (entre 3 et 4,5, listés chaque nuit) : des `span` sans classe (Mes
souvenirs), `ext-type-label` et `conformity-label` (Apps), `p.hint` (Mon RAG), un `btn-outline-secondary`
(Apps) et deux liens `#0d6efd` (Profil, Mon RAG) — tous écrits en `#6c757d` / bleu Bootstrap clair
DANS leur page ; ils se porteront sur les tokens avec elle (`ROADMAP §28`).
✅ **2026-10-17 — les libellés de la card commune sont remontés** (décision de Fabien) : `wcv3-lbl`
(`#7a838c`, 4,0:1), `wcv3-head` (`#6c757d`, 3,3:1) et le nom d'un process désactivé (opacité .45,
3,8:1) lisent le token `--wama-text-label` (`#9aa3ab`, 6,0:1 ; 5,2:1 au survol) ; le process
désactivé s'estompe par sa couleur, plus par l'opacité. Mesuré sur le serveur éphémère :
`common.contrast` vert, plus aucun `wcv3-*` faible ; `transcriber.preview` et `anonymizer.preview`
verts sans aucun faible dans la file, le volet ni la visionneuse.
✅ **2026-10-18 — les styles des PAGES sont portés sur les tokens** (`ROADMAP §28`, étape 3) : les
gris écrits dans la page passent à `--wama-text-label`. Mesuré sur le serveur éphémère :
`common.contrast` vert, et les faibles tombent de 57 à **4** — plus aucun `span` de Mes souvenirs,
`ext-type-label`, `conformity-label` ni `p.hint`. Restent, et ce ne sont plus des couleurs écrites
dans WAMA : deux `btn-outline-secondary` d'Apps (3,6:1) et un `btn-outline-primary` du Profil
(`#0d6efd` sur `#212529`, 3,4:1) — composants Bootstrap, à remonter par une règle commune des
boutons « outline » sur fond sombre (décision de charte) ; l'heure d'un événement du calendrier,
blanc sur la couleur de l'événement (`#bf70e1`, 3,2:1), couleur portée par la DONNÉE.

✅ *(relevé du 2026-12-26 : WAMA a sept thèmes et le contrôle les couvre depuis le 18/10 (étape 4, plus
bas).)* **Quand WAMA aura plusieurs THÈMES** (sombre / clair / UGE… — intention `ROADMAP` « Voies
alignées » : `data-bs-theme` de Bootstrap 5.3 + tokens CSS dans `common/`, `CARD_DESIGN §9.3`) :
- la moitié **navigateur** vaut pour tout thème par construction — axe mesure les couleurs RENDUES,
  d'où qu'elles viennent — mais elle ne mesure que le thème que la page affiche : le scénario devra
  jouer chaque page UNE FOIS PAR THÈME, en lisant la liste des thèmes là où elle sera DÉCLARÉE
  (jamais une liste écrite dans le scénario), et en posant le thème par le même geste que
  l'utilisateur (préférence du profil ou attribut de la page) ;
- la moitié **code** est propre au thème sombre : `text-dark` sans fond clair y est une faute, mais
  il est JUSTE sur un thème clair, où la faute inverse (`text-light`, `text-white(-50)` sans fond
  sombre — des centaines d'usages aujourd'hui) apparaît. Sa forme multi-thème : un ton de texte
  FIXE exige un fond FIXE sur le même élément, dans les deux sens — et partout ailleurs, des
  tokens qui suivent le thème (`text-body`, `text-body-secondary`, variables `--bs-*`, ou celles
  d'un composant comme `--wv-*` de la visionneuse).
⚠ Mesuré le 2026-10-17 : **aucun mécanisme de thème n'existe encore** (seuls les rapports exportés
lisent `prefers-color-scheme`), et les feuilles communes portent des couleurs EN DUR
(`app_modern.css` : 122 valeurs hexadécimales). Le chantier des thèmes sera d'abord celui des
tokens ; ce scénario en sera le filet, thème par thème.
✅ **Le même jour, le chantier est OUVERT (`ROADMAP §28`) et la moitié navigateur est prête** :
`check_contrast` joue chaque thème de `common/themes.py` (`THEMES`), posé par les deux attributs
de `<html>` que `base.html` pose (`_APPLY_THEME`) — avec un seul thème déclaré, le scénario mesure
ce qui est servi. ✅ *(relevé du 2026-12-26 : forme symétrique gardée depuis le 18/10.)* La moitié code
reste propre au sombre : sa forme symétrique viendra avec le
second thème, qui la rendra mesurable.
✅ **Étape 2 (même jour) : le sombre repose sur le mode NATIF de Bootstrap** (`ROADMAP §28`). La
bascule a été mesurée AVANT, sur les états que les pages cachent (menus ouverts, chaque modale) —
une méthode qui vaut pour tout changement de thème : comparer les styles CALCULÉS de chaque élément
entre les deux états, pas seulement les contrastes. Un défaut trouvé (les alertes, 1,88:1), corrigé
et gardé ; l'exception `btn-outline-dark` de la garde de code est tombée avec lui.
✅ **Étape 3 (2026-10-18) : un REFACTOR de CSS se prouve SANS rendu changé** — la même comparaison
de styles calculés, entre les feuilles de HEAD et les feuilles portées servies par interception
réseau ; quand les données d'une page bougent entre deux passages (le DOM n'a plus le même nombre
d'éléments, rien n'est comparable), les feuilles se PERMUTENT EN PLACE dans un seul chargement.
Et un second étage, statique : chaque remplacement est résolu et comparé à la valeur remplacée.
207 états, un seul écart — volontaire (`ROADMAP §28`, étape 3).
✅ **Étape 4 (2026-10-18) : un second thème, le CLAIR — les deux moitiés jouent les deux thèmes.**
La moitié navigateur mesure 60 pages (30 × Sombre, Clair) : aucun texte illisible ; en clair, il
restait deux familles faibles (un lien Bootstrap sur un encart teinté, la couleur d'une app lue
comme texte), corrigées à leur domicile, et seuls restent les événements du calendrier, couleur de
DONNÉE déjà faible en sombre. La moitié code a pris sa forme symétrique, annoncée plus haut :
`tests_contrast.LightTextNeedsADarkBackgroundTest` — un texte clair fixe (`text-white(-50)`,
`text-light`, `link-light`, `btn-outline-light`) exige un fond sombre fixe dans sa liste de
classes, et aucun fond sombre ne s'écrit plus dans une classe (`bg-dark`, `table-dark`,
`dropdown-menu-dark`, `btn-close-white`, `navbar-dark`) ; trois exemptions, fond venu d'un parent.
Et une troisième moitié, propre aux thèmes : `tests_theme.LightThemeIsTheMirrorTest` — chaque token
clair est le miroir de luminance du sombre, qui CONSERVE chaque rapport de contraste
(`theme_mirror.py`) ; un contraste vérifié en sombre l'est donc en clair par construction, sauf
pour ce que `themes.py` déclare autrement.

---

## 11. La MASSE des tests — universalité, redondance, durée (état des lieux du 2026-11-10, session dédiée à venir)

> Fabien, 2026-11-10 : *« les tests sont générés au fur et à mesure des développements et ajoutés
> aux tests nocturnes et week-end. Ces tests s'accumulent. […] je souhaite que les tests soient les
> plus universels possible pour éviter la démultiplication […] Je n'ai encore jamais fait de passe
> de vérification complète de tous les tests […] les tests prennent de plus en plus de temps […]
> L'idée est de consigner cette réflexion avec tes avis et compléments de mesures pour attaquer le
> sujet dans une session dédiée. »* Rien n'est changé ici : un état des lieux MESURÉ (lecture des
> rapports nocturnes de `logs/nightly_tests/` et des fichiers de tests, aucun test lancé pour lui).

### 11.1 Ce qui est mesuré

| mesure | valeur | source |
|---|---|---|
| méthodes `test_*` (Python) | **11 928** dans **652** fichiers | `grep "^    def test_"` sous `wama/`, `wama_data/`, `wama_lab/` (vendor exclu) |
| dont le COMMUN (`wama/common`) | **6 668** (56 %), **342** fichiers | idem |
| apps médias (transcriber → avatarizer, 10 apps) | **990** au total, 40 à 218 par app | idem |
| fichiers de tests AJOUTÉS depuis le 2026-09-10 | **499** | `git log --diff-filter=A` |
| suite `wama.common` au nocturne hebdomadaire | 3 437 tests le 12/10 (35 min) → **plus de verdict depuis le 26/10** : « dépassé 2400 s sans rendre son verdict », trois dimanches de suite (26/10, 01/11, 08/11) | `nightly_*.json`, scénario `wama.common.suite` |
| suite `wama.model_manager` | 653 tests, 4 min (12/10) → **1 103 tests, 12,5 min** (08/11) | idem |
| campagne quotidienne (lun.→sam.) | **367 scénarios, 147 min** ; `ui` = 99 % | `nightly_20261110_070450` |
| campagne hebdomadaire (dim.) | **340 scénarios, 247 min** : `suite` 113 min, `ui` 107 min (dont **jumelles 10 × 11–17 min**), `output` 27 min | `nightly_20261108_084450` |
| scénarios les plus longs (quotidien) | `common.contrast` **16,6 min**, `common.layout.screens` **8,4 min**, puis chaque `<app>.ui` 1–2 min | idem |
| leviers non employés | Django **5.2.6** : `manage.py test --durations N` (durée PAR test, jamais relevée) et `--parallel` (le lanceur WAMA ne l'emploie pas — `common/runners.py`) ; aucun `TransactionTestCase` ni `LiveServerTestCase` | |

### 11.2 Avis — l'étendue des dégâts

- **Pas de chaos dans la répartition** : la règle du §8 (générique par défaut) est largement
  suivie — 56 % des tests sont au commun, les apps médias n'en portent que 990, et les gestes
  navigateur bouclent déjà sur les apps (`ui_smoke*.register_*_scenarios`).
- **Le vrai défaut est l'ACCRÉTION au commun** : un livrable = une garde (`/cloture §2a bis`,
  `/contre-epreuve`), écrite dans le module du livrable. Ça garde bien le défaut qui ne se voit pas
  à l'usage — mais rien ne demande jamais de RETIRER ou de FUSIONNER. 499 fichiers neufs en deux
  mois ; la redondance probable est INTERNE au commun (plusieurs gardes d'un même contrat, écrites
  par des sessions différentes), pas entre apps. Non mesurée : c'est l'objet de la passe dédiée.
- **Le dégât le plus grave, et il est déjà là** : la suite du commun n'a plus de verdict
  hebdomadaire depuis deux semaines. Ce n'est pas un rouge qu'on voit, c'est une ABSENCE de
  mesure — la famille « ce qui ne plante pas ne se signale pas ».
- **La règle n'est écrite qu'ici** (§8, 2026-09-26) et dans la mémoire d'un agent : ni `AGENTS.md`,
  ni `/reverif`, ni `/cloture` ne la portent. Un agent qui écrit une garde n'a aucune raison de la lire.

### 11.3 Pistes pour la session dédiée (dans l'ordre proposé)

1. **Rendre son verdict à la suite du commun** (urgent, avant tout) : la scinder par sous-paquet
   au nocturne, ou relever le plafond À LA MESURE — et mesurer `--durations 50` pour savoir qui
   coûte.
   🔄 *2026-11-28 — la suite se joue en TRANCHES* (Fabien : aucune session dédiée aux tests n'est
   ouverte, celle-ci le prend). `wama.common` comptait **7 311** méthodes de test (3 437 le 12/10) :
   à 0,6–0,8 s par test, ~75 min d'un seul tenant pour un plafond de 40. Toute suite au-delà de
   `nightly_suite.SLICE_MAX_TESTS` (1 500 méthodes ≈ 20 min) se coupe en tranches de modules
   CONTIGUËS, équilibrées sur le nombre de méthodes. Chaque tranche est un scénario
   `<label>.suite.<i>`, avec son plafond et son verdict. Les modules se lisent sur le DISQUE par
   les règles de `unittest` (`nightly_suite.test_modules`, aucun import), et la découverte du
   scénario `wama_data` passe désormais par la même lecture. Mesuré ce jour-là : `wama.common` en
   **5 tranches** (1 423 à 1 506 méthodes, 348 modules, chacun dans une seule tranche) ; toutes
   les autres suites restent entières (`model_manager` : 1 200). Gardes :
   `tests_nightly_suite.NightlySuiteSlicesTest` (contre-épreuve : plafond neutralisé → rouge).
   Le temps total de la campagne ne baisse pas : la suite du commun y prend ~75 min au lieu des
   40 où elle était coupée. Le `--durations` reste à faire.
   ✅ *Éprouvé le jour même par le lanceur de campagne* (`run_nightly_tests --id
   wama.common.suite.5`) : **un verdict rendu**, 1 460 tests en 1 080 s (0,74 s par test ; 1 168 s
   pour le scénario, démarrage compris), soit la moitié du plafond. Verdict ROUGE (19 échecs,
   3 erreurs), et ce rouge n'est pas dû au découpage : les mêmes échecs reviennent quand on lance
   seuls leurs modules (`tests_tool_api_twins`, `tests_turn_bounds`, `tests_voice_refs`,
   `tests_touch`, `tests_wama_params_options`). Ils viennent du travail non commité d'autres
   instances dans l'arbre de ce jour-là : JS/CSS du commun et leurs copies servies, outils de
   création de l'assistant. Non attribués plus avant ici.
   ✅ *Et par la campagne HEBDOMADAIRE du 2026-11-29* (`logs/nightly_tests/nightly_20261129_103439.json`,
   revérification du jour) : les **5 tranches ont chacune rendu leur verdict** — 1 514, 1 454,
   1 456, 1 522 et 1 454 tests, soit 7 400, en 824 à 1 027 s chacune (scénarios de 930 à
   1 104 s, plafond 2 400). Première fois depuis le 26/10 que toute la suite du commun parle.
   Rouge : 18 échecs et 2 erreurs en tout, nommés dans le détail de chaque tranche, non
   attribués ici. La campagne totalise 84 rouges sur 446 scénarios, dont les suites des
   jumelles `_01` (anonymizer, avatarizer, composer, converter, describer, enhancer, imager,
   reader, synthesizer, transcriber) — hors du découpage.
2. **`--parallel`** : le levier le plus gros à portée (16 cœurs). ⚠ La base de test est PARTAGÉE
   entre instances (`/cloture §2a`) : Django clone la base par processus (`test_<nom>_1…N`) —
   compatible si chaque lanceur garde son nom de base ; à éprouver sur une base à part.
3. **Durée par test** : `--durations` sur une suite complète, puis traiter les plus lents (une
   donnée lourde en `setUp` au lieu de `setUpTestData`, un import de torch, une lecture de
   `/mnt/d`…).
4. **Nocturne** : `common.contrast` (16,6 min) et `layout.screens` (8,4 min) — échantillonner ou
   passer en hebdomadaire ; les JUMELLES rejouent chaque geste (10 × ~12 min) alors qu'elles
   naissent des mêmes gabarits — une jumelle par génération de gabarit suffirait peut-être.
5. **Redondance et péremption** : regrouper les tests par ce qu'ils EXERCENT (couverture par
   contexte de test, `coverage --contexts`), repérer les gardes incluses dans une autre ; les gardes
   « exige son absence » d'un retrait (`REMOVAL_LEDGER`) pourraient vivre dans UN registre lu par
   un seul test.
6. ✅ **Règle écrite là où elle se lit** (Fabien, le jour même : « porte la règle maintenant ») :
   `AGENTS.md`, « UN TEST EST GÉNÉRIQUE PAR DÉFAUT — ET UNE GARDE NEUVE REJOINT, ÉTEND OU
   REMPLACE » ; `/reverif §2` (où vit chaque garde neuve, fichiers de tests neufs comptés) ;
   `/cloture §2a bis` (« garder n'est pas empiler ») ; `/reprise §3a` (les verdicts ABSENTS des
   rapports nocturnes) ; `/contre-epreuve §3` (un faux qui échoue pour une autre raison).
7. **Serveur Linux** : supprime le coût d'E/S de WSL2 sur `/mnt/d` (`reference_page_perf_debug`,
   `ROADMAP` déploiement) — un levier, pas une excuse pour 1 à 6.

### 11.4 Cas relevés par les revérifications, à verser à la passe dédiée

- *2026-11-10, revérification du portage du 09/11 (deux gardes écrites la veille de la règle)* :
  ① `tests_batch_views.DeclaredProgressColumnTest` garde un CONTRAT de la fabrique
  (`make_batch_views(progress_field=…)`) en nommant l'anonymizer (`Media.blur_progress`) — la
  colonne de progression n'est déclarée dans aucun registre (l'app la passe à la fabrique dans
  `anonymizer/views.py`, le générateur la lit au manifeste) : la forme générique bouclerait sur les
  apps qui la déclarent, une fois le lieu de déclaration choisi. ② La brique d'appariement
  (`wama-input-match.js`) a TROIS modules V8 par sujet — `tests_input_match_capability`,
  `tests_input_match_modality`, `tests_input_match_card_match` (ajouté le 09/11) —, chacun avec sa
  copie de `_v8` : un module de la brique, une fixture commune.
- *2026-11-26, les deux PRÉALABLES du système de mesure (`WAMA_QUALITE §10.9`), remesurés sur les
  rapports de novembre (lecture seule, aucun test lancé)* :
  ① **Le délai d'un scénario n'est toujours pas appliqué** (`nightly_tests.run_one`, docstring
  « timeout dur = TODO prod », `nightly_tests.py:430`) : un scénario se joue DANS le processus de
  la campagne, et rien ne sait interrompre proprement un navigateur, une requête de base ou un
  modèle en cours. Mesuré : **un seul** scénario dépasse son délai déclaré, chaque jour —
  `common.contrast`, 600 s déclarées (`ui_smoke_contrast.py:195`), **810 à 990 s** mesurées du 20
  au 25/11. `common.layout.screens` (444 à 518 s) tient dans ses 1 200 s
  (`ui_smoke_layout.py:1785`). Les suites Django, elles, tournent en sous-processus et leur délai
  est appliqué (`nightly_suite.TIMEOUT_S = 2400`, `nightly_suite.py:45`). Le préalable est donc
  surtout un écart entre délai déclaré et durée réelle. Une forme possible, à décider : dire le
  dépassement au rapport (un scénario hors délai est signalé, sans être tué), plutôt qu'une
  interruption dure.
  ✅ **Tranché et livré le 2026-11-28** (Fabien : *« Signaler le dépassement, sans tuer »*,
  `e8bf73348`) : `run_one` pose `over_time_s` (secondes au-delà de `timeout_s`, 0 dans le délai)
  et `timeout_s` sur chaque résultat, le verdict restant celui du scénario ; le rapport compte
  `summary.over_time`, `recent_reports` aussi, et la page « Exploitation » affiche « N hors
  délai ». Garde : `tests_operations.NightlyReportsTest` (dépassement signalé et scénario vert,
  contre-épreuve dans le délai). Les suites du stage `suite` gardent leur délai de
  sous-processus, qui les arrête (rien à couper proprement dans un `manage.py test` détaché).
  Ce que le signal montrera, rejoué sur les rapports réels (délais du registre contre durées
  mesurées, revérification du 2026-11-29) : 2 scénarios hors délai le 26/11 (`common.contrast`
  1 036 s pour 600 ; `composer.ui` 120,5 s pour 120), 1 le 28/11 (`common.contrast`, 928 s), 1 à
  l'hebdomadaire du 29/11 (`translator_01.ui`, 172 s pour 120). Contre-épreuve : calcul neutralisé
  → la garde rougit (`(15.0, 10) != (0.0, 10)`).
  ② **La suite du commun n'a rendu aucun verdict de novembre** : « dépassé 2400 s » les 1ᵉʳ, 8,
  15 et 22/11 — c'est le point 1 de 11.3, toujours ouvert. Le 22/11, la campagne hebdomadaire a
  aussi eu **406 échecs sur 442** (surtout des erreurs 500 sur les pages des jumelles) ; le
  quotidien du 24/11 en compte 24. Non attribué ici.
- *2026-12-27, un test qui remplace `celery.result.AsyncResult` AVANT le premier usage de Celery casse
  tout son processus* (`RouteUniqueDInstallationTest.test_a_second_request…`, `tests.py` du model
  manager, depuis le 2026-11-11) : la finalisation de l'application Celery lève sur le bouchon
  (`AttributeError: __name__`), mais Celery se dit déjà finalisé — les tâches suivantes sont
  `NotRegistered`. Rouge selon l'ORDRE : 6 des 19 tests de cette classe jouée seule, 13 de `tests_measures`
  placés après elle ; aucun quand un test d'avant a déjà touché une tâche. Prouvé en finalisant Celery avant
  la suite : les 13 disparaissent. ✅ Corrigé le jour même : le lanceur de tests commun finalise Celery avant
  le premier test (`runners.finalize_task_registry`) — il couvre les neuf autres endroits qui posent ce
  bouchon ; garde `tests_runtime_side.TaskRegistryTest`, deux contre-épreuves rouges.

⚠ Les limites mesurées ici évoluent : chaque chiffre est daté et se REMESURE à l'ouverture de la
session dédiée (les rapports nocturnes le permettent sans rien relancer).

## 12. Le PLACEMENT des tests — chaque test à sa place, dans le budget d'une nuit (plan du 2026-12-15, validé le jour même ; 🔄 T1 livré)

> Fabien, 2026-12-15 : *« On ne peut pas bloquer autant de plage temporelle pour les tests. Je pense
> que le maximum admissible est 2h-8h par nuit. […] Il va falloir mettre en place un système de
> priorité/criticité/durée des tests. Un mécanisme universel, autonome et commun à tous les tests.
> […] L'objectif serait de placer chaque test au moment où il doit l'être, en ajustant les
> périodicités à l'intérieur d'une semaine, à l'intérieur du mois […]. La priorité est aussi à
> gérer entre une tâche demandée par un utilisateur ou par l'assistant de wama et les tests lancés
> automatiquement. […] Je pense que ça s'inscrit dans le cadre de la supervision globale de
> wama. »* Rien n'est construit : ce paragraphe est le plan, ses décisions sont au 12.9.

### 12.1 Le constat — mesuré sur les rapports du 13 au 15/12 (lecture seule)

| campagne | scénarios | durée | dont |
|---|---|---|---|
| cohérence, chaque nuit à 04:15 | 14 | **21 min** | contrôles déclaratifs, sécurité |
| quotidienne (lun.→sam., 04:30) | 444 | **266 à 271 min** (fin vers 09:00) | gestes des apps 370 = 189 min ; gestes du commun 62 = 78 min, dont `common.contrast` **28 min** et `common.layout.screens` 11,8 min |
| hebdomadaire (dim., 04:30) | 449 | **490 min (8 h 10)** | gestes des jumelles 353 = 191 min ; suites du commun (6 tranches) 132 min ; suites des apps 81 min ; traitements réels 58 min |

Conséquences :
- **deux gardes de `tests_calendar` sont rouges**, et elles ont raison. La réservation de la nuit
  hebdomadaire vaut 490 × 1,25 = **615 min**, au-delà des 360 min du délai de redélivrance de Redis
  (`BrokerTransportOptionsTest`). Une campagne relivrée en cours tournerait deux fois, comme le
  2026-10-13 (mémoire `reference_tache_longue_redelivree`). La cohérence de 04:15, elle, chevauche
  désormais la quotidienne de 04:30 (`ReservedNightlyWindowTest`) ;
- la quotidienne déborde sur la matinée : elle fait servir des pages par le gunicorn de production
  jusque vers 09:00, quand les utilisateurs arrivent.

**La cause est dans la règle, pas dans un test.** La cadence est binaire (`daily` / `weekly`,
`nightly_tests.scenario_cadence`), et la plage réservée SUIT la campagne (`calendar.window_minutes` :
médiane mesurée × `MEASURE_MARGIN`) au lieu de la BORNER. Chaque test ajouté allonge la nuit,
sans limite. C'est le mur annoncé au §11.

### 12.2 Ce qui existe déjà — et sur quoi tout se construit

| besoin | brique existante |
|---|---|
| l'unité qu'on place | `Scenario` (`nightly_tests.py:75`) : un geste, une tranche de suite Django (`nightly_suite`, ≈ 1 500 méthodes ≈ 20 min), un contrôle de cohérence, un chargement, un traitement. Les ~12 000 tests Python y entrent PAR leur tranche |
| la durée | `duration_s` de chaque scénario dans chaque rapport `nightly_*.json` ; délai déclaré `timeout_s` ; dépassement signalé `over_time_s` (§11.4) ; médiane des campagnes complètes `calendar.measured_nightly_minutes` |
| une propriété DÉRIVÉE de ce que le scénario déclare déjà, déclarée seulement pour s'en écarter | `scenario_cadence` (suite, VRAM, jumelle → hebdomadaire) — le patron à étendre |
| les plages et ce qu'elles réservent | `calendar.BEAT_WINDOWS`, `reserved_windows`, `reserved_window_conflicts`, gardes `tests_calendar` |
| les heures creuses, MESURÉES | `scheduled_actions.quiet_hours()` : gestes (`RunOutcome`) et dépôts des 60 derniers jours, comptes de test exclus, repli déclaré 22 h → 7 h |
| placer hors d'une plage | `scheduled_actions.place` / `_fit` |
| les priorités des files | `resource_governor.APP_TIERS` (paliers nommés, `celery_priority_for`) ; orchestrateur sur sa file `nightly`, palier `basse` |
| ce qui attend et tourne sur la carte | `global_queue.snapshot`, `free_at` |
| les verdicts | `functional_grid`, `recent_reports`, page Exploitation |
| qui demande | `is_test_account` (`nightly_tests.py:364`) |

### 12.3 Le principe : la nuit a un BUDGET, les tests se le partagent

1. **La plage des tests est BORNÉE, pas mesurée** : elle est déclarée (au plus 02:00 → 08:00, borne de
   Fabien), ~~et limitée aux heures creuses mesurées (`quiet_hours`)~~ *(retiré le 2026-12-26, §12.12)*. Le week-end peut avoir une
   plage plus large (12.9, décision 1). La réservation du calendrier vaut cette borne. Les deux
   gardes rouges du 12.1 deviennent vraies **par construction** : la campagne ne dépasse jamais sa
   plage, et la plage reste sous les 6 h de redélivrance.
2. **Chaque scénario porte ses facteurs** (12.4), presque tous dérivés.
3. **Un planificateur commun** choisit chaque nuit ce qui entre dans le budget (12.5). Les
   périodicités ne sont plus câblées (quotidien / hebdomadaire) : elles **découlent** des facteurs.
   Un test critique passe chaque nuit ; un test bas peut passer une fois par mois.

### 12.4 Les facteurs d'un test — dérivés par défaut, déclarés seulement pour s'en écarter

| facteur | d'où il vient | règle par défaut (proposée) |
|---|---|---|
| **criticité** — ce que coûte un défaut non vu | DÉRIVÉE, comme `scenario_cadence` ; un champ `criticality` sur `Scenario` seulement pour s'écarter, avec sa raison | **critique** : sécurité, droits, garde des médias, cohérence (stage `consistency`), suites qui gardent ces contrats ; **haute** : gestes des apps servies ; **normale** : gestes du commun, rendu (contraste, captures d'écran), suites Django ; **basse** : jumelles du bac à sable (elles mesurent le générateur, §1bis) |
| **intervalle maximal** — combien de temps on accepte sans verdict | UNE table, par criticité | critique 1 nuit · haute 2 nuits · normale 7 jours · basse 30 jours (12.9, décision 3) |
| **durée** | MESURÉE : médiane de ses derniers passages, lue dans les rapports ; repli `timeout_s` | — |
| **ressources** | DÉRIVÉES : `vram_gb` déjà déclaré → carte graphique ; un geste → pages du serveur web ; une suite → processeur | — |
| **risque du jour** | DÉRIVÉ : le code qu'il exerce (son app, ses modules) a changé depuis son dernier passage ; il était rouge et son code a changé (la réparation se vérifie) | — |

La **priorité** n'est pas un facteur déclaré : elle se CALCULE chaque nuit à partir des autres (12.5).
Un test Python ne porte pas ses facteurs un par un (12 000 déclarations) : sa tranche les porte. Le
découpage des suites (`nightly_suite`), aujourd'hui par modules CONTIGUS, se ferait d'abord par
criticité, pour qu'une tranche critique (sécurité, droits, médias) passe chaque nuit sans entraîner
les autres.

### 12.5 Le planificateur — une passe au début de la nuit

- **Urgence** d'un scénario = temps écoulé depuis son dernier verdict ÷ son intervalle maximal,
  relevée par le risque du jour.
- **Remplissage** : les critiques d'abord, puis par urgence décroissante, tant que la somme des
  durées mesurées tient dans le budget ; à urgence égale, le plus court d'abord (plus de verdicts
  par minute). Les scénarios qui chargent un modèle restent groupés en tête (comme aujourd'hui dans
  `select_scenarios`), pour ne vider la carte qu'une fois.
- **Report** : ce qui n'entre pas attend la nuit suivante, avec une urgence plus haute. Un test qui
  DÉPASSE son intervalle maximal est signalé : c'est le signe que le budget ne suffit plus. Le geste
  revient alors à Fabien : élargir la plage, abaisser une criticité, alléger un test (§11.3).
- **Le plan se voit avant de tourner** : le calendrier dessine déjà les plages prévues
  (`maintenance_windows`, nature « prévu ») ; il dessinerait le plan des nuits suivantes. Une
  commande `run_nightly_tests --plan` l'imprimerait sans rien lancer.

Estimation sur les mesures du 12.1, à refaire avec la vraie règle : une semaine joue aujourd'hui
≈ 6 × 271 + 490 ≈ 2 100 min. Avec la table proposée, une nuit moyenne porterait ≈ 95 min de gestes
des apps (tous les 2 jours), ≈ 30 min de suites (une fois par semaine, réparties), ≈ 10 min de
jumelles (une fois par mois), plus la cohérence et le commun. Soit **environ 2 h 30 par nuit**,
dans une plage de 6 h.

### 12.6 L'exécution tient la plage

- **Une seule entrée planifiée** remplace les trois d'aujourd'hui (`nightly-consistency`,
  `nightly-functional-tests`, `nightly-weekly-tests`). Le runner nocturne reste le seul ordonnanceur
  des tests (§16.9, en tête de `nightly_tests.py`).
- **Un scénario ne part que si sa durée mesurée tient avant l'heure de fin.** Rien n'est tué en
  cours de route : c'est la règle « signaler, sans tuer » du 2026-11-28 (§11.4). Ce qui n'est pas
  parti est reporté et dit au rapport (« reportés »).
- **Le travail qu'un scénario met en file se PLACE comme un test** (`Scenario.queued_work`,
  `nightly_plan.Work`, 2026-12-22, Fabien : « la plage de temps des tests d'évaluation doit être
  gérée automatiquement par le gestionnaire de l'ensemble des tests — universel, uniforme ») : chaque
  unité déclare sa durée MESURÉE (sinon la médiane des mesurées, sinon le plafond du scénario), la
  date depuis laquelle elle est due, et si elle REPREND d'une nuit à l'autre. Le planificateur la
  range avec les tests, par urgence, sous la criticité du scénario ; les unités qui reprennent (le
  banc du code) prennent ce qui reste, en dernier ; le reste passe aux nuits suivantes, dit au plan
  (« travail en file », `--plan`). La campagne garde aux scénarios suivants le temps de leur travail
  placé, et le scénario ne joue QUE les unités que le plan lui a données (`ctx['work']`). Une nuit
  sans travail dû n'en réserve aucun. Le seul déclarant est le rattrapage des mesures
  (`WAMA_QUALITE §10.13`, C8) — la nuit du 22, reporté puis sans minute restante, il n'avait rien
  mesuré. Il remplace la part FIXE de 20 min posée le matin même (`reserved_minutes`, retirée).
  Gardes : `tests_nightly_modes.PlacementTest`, `tests_measures` (entrées déclarées, nuit planifiée,
  reprise du banc).
- **La maintenance et les tests ne se chevauchent pas** : la garde `ReservedNightlyWindowTest` reste.
  Les sauvegardes (01:30 → ≈ 03:50) et la purge (04:00) tombent aujourd'hui dans 02:00 → 08:00. Il
  faut soit les avancer avant 02:00, soit faire commencer les tests après elles (12.9, décision 2).

### 12.7 La priorité : l'utilisateur et l'assistant d'abord, les tests après

Ce qui est en place :
- l'**assistant** passe par les mêmes outils que l'interface (`tool_api`). Ses demandes partent donc
  au palier de l'app, comme un geste de l'utilisateur : utilisateur et assistant sont déjà à égalité ;
- l'**orchestrateur** des tests est sur sa propre file (`nightly`), au palier `basse`
  (`resource_governor.APP_TIERS['_nightly_tests']`).

Ce qui ne l'est pas :
- ⚠ **un traitement lancé par un geste de test part au palier de son APP**, le même que celui d'un
  utilisateur. La route d'une tâche ne lit que l'app (`settings.CELERY_TASK_ROUTES`, `_prio(<app>)`).
  La relivraison du squelette fait pareil (`task_skeleton.py:839`). Le compte qui demande n'est lu
  nulle part ;
- la priorité RÉORDONNE la file, elle ne préempte pas (`resource_governor.task_routes`). Un
  traitement de test en cours n'est pas interrompu ;
- les gestes d'interface sont servis par le serveur web de production.

Proposé :
- **(a) le palier dépend aussi du DEMANDEUR** : une tâche d'un compte de test (`is_test_account`) part
  au palier `basse`, quelle que soit son app. Décidé à un seul endroit, là où le palier se calcule ;
  ✅ **construit le 2026-12-22**, précisé par Fabien le jour même : *« on parle bien uniquement des
  évaluations de modèles hors tâches. Un lot de comparaison dans le Transcriber sur plusieurs modèles
  est une tâche qui ne doit pas être reléguée »* — le compte d'ÉVALUATION des modèles
  (`catalog.measures.EVALUATION_USERNAME`, à qui appartiennent les lots où un modèle entre) y est
  donc avec les comptes de test ; une personne, un visiteur compris, garde le palier de son app.
  Le compte lu est celui de la CARD (le même à chaque relivraison). Domicile :
  `resource_governor.requester_tier` (lu par `celery_priority_for(app, compte)` et
  `requester_options`) ; posé à chaque départ d'une card (▶ et « tout lancer », `item_views._launch` ;
  lot, `batch_views` ; étape, `process_views`) et aux deux relivraisons qui recalculent la priorité
  (`task_skeleton._hand_over_to`, `batch_plan.yield_card`) — les autres gardent celle du message
  (`celery Task.signature_from_request`). Garde : `tests_process_governance.RequesterTierTest`.
  Les passages de banc l'étaient déjà (`_measure_replay`, `basse`) ;
- **(b) céder la place entre deux scénarios** : avant chaque scénario, le planificateur lit
  `global_queue.snapshot`. Si un utilisateur a un traitement en attente ou en cours sur la ressource
  que le scénario exige, il attend, avec une borne, puis reporte le scénario. Rien n'est tué ;
  ✅ **construit le 2026-12-26** (`nightly_plan.held_by`, §12.12), le développement en cours compris ;
- **ordre qui en découle** : utilisateur = assistant, puis actions programmées par un utilisateur,
  puis maintenance, puis tests.

### 12.8 Où il s'inscrit : la supervision (`WAMA_APP_GENERATION_ROUTE §10.8`)

La campagne nocturne est l'une des familles qui n'écrivent pas encore de fin commune (reste de S1,
`ROUTE §10.8.8` ; ligne « tests nocturnes » du tableau 10.8.3). Elle y entre avec :
- ce qui tourne (le scénario en cours, le plan de la nuit) ;
- ses rouges, avec leur classe ;
- ses **reports** et ses tests **en retard sur leur intervalle maximal**, qui sont des décisions de la
  supervision (`PendingKind`, sans table) : le budget ne suffit plus, à Fabien de trancher.

### 12.9 Paliers et décisions

| palier | contenu | risque |
|---|---|---|
| **T1** | durée mesurée par scénario, facteurs dérivés, `run_nightly_tests --plan` : ce que chaque nuit de la semaine jouerait. On regarde le résultat avant de changer quoi que ce soit | aucun (lecture) |
| **T2** | le planificateur remplace les trois entrées ; plage bornée, départ seulement si la durée tient, reports ; tranches de suites par criticité ; gardes `tests_calendar` réécrites sur le budget | la planification change |
| **T3** | palier du demandeur (a) ; céder la place (b) | l'ordre des files change |
| **T4** | la campagne dans la supervision (reports, retards) ; le plan au calendrier | — |
| **T5** | alléger la masse : les leviers du §11.3 (`--parallel`, `--durations`, jumelles par génération de gabarit, contraste échantillonné) | — |

Décisions de Fabien, le 2026-12-15 (*« ok pour toutes tes propositions »*) :
1. **La plage** : *« 2h-8h par nuit »* au plus ; *« le week-end peut être plus large […], disons 2 à
   10h. Mais l'idée si possible est plutôt de raccourcir les plages de tests »*. La plage est une
   BORNE : le planificateur n'en prend que ce que les tests dus demandent. *« Si on peut faire passer
   une tâche en priorité sur des tests, les plages max pourront éventuellement être allongées au
   besoin »* — T3 d'abord.
2. **La maintenance** : les tests commencent APRÈS celle qui tombe dans la plage (lue au
   calendrier, `nightly_plan.maintenance_between` : 04:10 aujourd'hui, après la purge) ; avancer la
   maintenance leur rendrait la place d'elle-même, sans rien changer au planificateur.
   → *Depuis le 2026-12-28 la fin de la purge LANCE les tests (§12.14).*
3. **Les intervalles** : critique 1 nuit, haute 2, normale 7, basse 30.
4. **La criticité** : la table du 12.4. Déclarées pour s'en écarter : les deux matrices de droits
   (`rights_matrix.register_rights_scenarios`) et la suite des comptes
   (`AccountsConfig.nightly_criticality`).
5. **La priorité** : (a) et (b).
6. **Les réglages** : *« ajouter ces réglages dans la page seuils et limites […] globalement, je
   propose que tous les réglages passent par la page seuils et limites uniquement accessible aux
   admins »*. La plage (début, fin en semaine, fin le week-end) et les quatre intervalles y sont des
   **réglages d'instance** (`accounts.limits`, `Limit.instance` : une seule règle, celle de tout le
   monde, dans son bloc de la page ; défauts dans `settings.py`, `WAMA_TESTS_*`). *« Le monitoring
   nous permettra d'ajuster les plages ensuite à l'usage. »*

### 12.10 T1 livré le 2026-12-15 — le plan se calcule et se lit

`common/services/nightly_plan.py` : `scenario_criticality` (dérivée, déclarée pour s'écarter —
`Scenario.criticality`), `interval_nights` (réglage d'instance), `night_window` (plage réglée,
week-end compris, après la maintenance ; « avant la première heure non creuse » jusqu'au 2026-12-26), `measured_minutes`
(médiane des 5 derniers passages, 400 derniers rapports), `last_nights` (grille fonctionnelle),
`plan_nights`. Commande : `run_nightly_tests --plan [--nights N] [-v 2]` — rien n'est lancé.
Gardes : `tests_nightly_modes.PlacementTest`, `tests_limits.InstanceSettingTest`.

Premier plan, sur le registre réel (907 scénarios, tous mesurés) : critique 17 scénarios (27 min
par passage), haute 379 (179 min), normale 116 (271 min), basse 395 (169 min). La charge moyenne
qu'exigent les intervalles est de **161 min par nuit** (27 + 179/2 + 271/7 + 169/30) ; sur 14 nuits,
chaque nuit porte 160 à 172 min, dans une plage de 230 min en semaine (04:10 → 08:00) et de 350 min
le week-end, sans aucun report. Une passe complète de tout le registre fait 646 min (10 h 46).

Sans l'avance (3ᵉ temps de `plan_nights`), tous les tests d'une criticité revenaient la même nuit :
335 scénarios une nuit, 83 la suivante. Restent pour T2 : le facteur « risque du jour » (§12.4,
code changé depuis le dernier passage), la mesure du coût du registre (181 s de chargement pour
le seul plan — c'est aussi celui de chaque campagne), et les traitements GPU, que le plan répartit
sur les nuits de semaine alors que la campagne d'aujourd'hui les garde au dimanche.

### 12.11 T2 livré le 2026-12-15 — la campagne joue le plan, dans sa plage

- **Une seule entrée planifiée**, `nightly-tests` (`settings.py`), remplace `nightly-consistency`,
  `nightly-functional-tests` et `nightly-weekly-tests` (`REMOVAL_LEDGER R301`). Ce n'est plus une
  heure : c'est un BATTEMENT toutes les 10 minutes (`common.start_planned_tests`, file `default`), qui
  lit la plage de la nuit — réglée sur « Seuils et limites », gardée 30 min — et démarre la campagne
  UNE fois quand elle s'ouvre (`nightly_plan.start_if_due`, marque `cache.add` par nuit). La plage
  commence après la maintenance qui tombe dans ses bornes (04:10 aujourd'hui, après la purge) : un
  réglage changé ou une maintenance déplacée la déplacent d'eux-mêmes.
- **La campagne joue le plan** (`run_planned_night`) : les scénarios de `plan_nights(1)` dans leur
  ordre (chargements de modèles en tête, puis la carte, puis le reste). Un scénario ne PART que si sa
  durée mesurée finit avant `campaign_deadline` = la fin de la plage, et jamais plus de 5 h 45 après
  le départ (délai de redélivrance de 6 h moins 15 min : une plage du week-end plus large ne fait plus
  rejouer une campagne). Les critiques partent quand même. Rien n'est tué en cours de route. Le
  rapport porte `planned` : plage, échéance, minutes prévues, reportés au plan, reportés à
  l'exécution, critiques hors plage ; sa cadence est `planned` (filtre de la page « Exploitation »).
- **Le calendrier** dessine et RÉSERVE la plage de chaque nuit (`planned_windows`, entrée `planned`
  de `BEAT_WINDOWS`) ; les actions programmées s'en écartent comme avant. Les mesures de durée des
  anciennes campagnes (`measured_nightly_minutes`) sont retirées : la plage est réglée, la durée de
  chaque scénario est mesurée par le planificateur.
- **Gardes** : `tests_nightly_modes.PlacementTest` (le battement démarre une fois, dans la plage ; un
  test qui finirait après l'échéance ne part pas, un critique part), `tests_calendar.ReservedNightlyWindowTest`
  réécrite (une plage par nuit, deux du week-end ; une maintenance déplacée dans la plage la repousse —
  contre-épreuve), `BrokerTransportOptionsTest.test_a_planned_campaign_never_outlasts_the_timeout`.
  Les deux rouges du §12.1 sont verts par construction.
- **L'échéance passe aux scénarios** (2026-12-21, décision C8 de `WAMA_QUALITE §10.13` M7) : le
  contexte d'un scénario porte `deadline` (`run_all`). Celui qui MET EN FILE un travail — le rattrapage
  des mesures, `common.measures.catch_up` — le borne : un passage de banc ne part pas après elle, le
  banc du code s'arrête avant elle et reprend la nuit suivante. Garde : `PlacementTest` (l'échéance
  atteint le contexte), `tests_measures.BenchEntryTest`.
- **Les évaluations de modèles prennent le TEMPS qui reste** (2026-12-21, décision de Fabien —
  `WAMA_QUALITE §10.13`, « Évaluer dans la durée ») : un seul planificateur place le travail de la
  nuit. Le rattrapage des mesures ferme la campagne (`Scenario.last`). L'installation, elle, fait
  entrer le modèle aussitôt (décision du 2026-12-19, rétablie le 2026-12-21 au soir après un écart de
  session) : la nuit ne rattrape que ce qui manque encore.
  ⚠ Corrigé deux fois le 2026-12-22 (la nuit du 22 n'a rien mesuré : les autres scénarios avaient pris
  tout le temps). Le matin, une part FIXE de 20 min réservée chaque nuit, sous une criticité
  « critique » qui ne servait qu'à le placer — retirée le soir même : chaque entrée due est une unité
  de travail que le planificateur place comme un test (§12.6, `model_evaluation.queued_work`), le
  rattrapage est de criticité HAUTE (ce qu'il garde : la note des modèles servis), et il ne pose que
  les entrées que le plan lui a données (`catch_up(work=…)`). Mesuré au `--plan` réel du soir :
  ~98 entrées dues, écoulées en cinq nuits par urgence (25, 28, 17, 23 puis 5 unités), aucune minute
  réservée les nuits suivantes ; les passages du banc du code, qui reprennent, viennent après.
  ⏳ la campagne et ce qui reste à mesurer dans la supervision (T4).
- **Reste de T2** : le facteur « risque du jour » (code changé depuis le dernier passage) ; le
  découpage de la suite du commun par criticité ; le coût du registre au départ de la campagne
  (181 s de chargement). Les traitements GPU sont répartis sur les nuits de semaine par le plan —
  à surveiller sur les premiers rapports (`planned`).

### 12.12 Relevé du 2026-12-26 — la plage s'est refermée, les tests sont reportés d'une nuit à l'autre

✅ **Corrigé le même jour** (décision de Fabien, plus bas). Mesuré sur les sept rapports de campagne planifiée (`logs/nightly_tests/`, champ `planned`) :

| nuit | plage | joués | reportés au plan |
|---|---|---|---|
| 17/12 | 04:10-08:00 | 281 | 0 |
| 19/12 | 04:10-10:00 | 396 | 0 |
| 20/12 | 04:10-10:00 | 112 | 0 |
| 21/12 | 04:10-05:00 | 84 | 232 |
| 22/12 | 04:10-05:00 | 79 | 234 |
| 23/12 | 04:10-05:00 | 18 | 420 |
| 25/12 | 07:20-08:00 | 47 | 504 |

Deux causes, lues dans `nightly_plan.night_window` :
- **le début** : `notification-digests` (`8a4aa6c37`, 24/12, `crontab(minute=5)`) passe à CHAQUE heure. Une entrée de beat
  hors de `BEAT_WINDOWS` compte pour 15 min de maintenance, et la plage s'ouvre après la dernière : 07:20. Sans elle, 04:10.
  La docstring de `calendar.maintenance_windows` écarte les battements « toutes les heures », mais le code ne reconnaît
  qu'un `schedule` à intervalle, pas un `crontab` horaire. Correctif proposé : l'y écarter aussi, avec sa garde. Les huit
  tests de placement rouges (`PROJECT_STATUS §REPRISE 2026-12-26`, fin de nuit) disent ce défaut ;
- **la fin** : 05:00 du 21 au 23/12, parce que l'activité mesurée ne tenait plus cette heure pour creuse
  (`scheduled_actions.quiet_hours`, qui ne tenait plus pour creuses, le 26/12, que 2, 6, 8, 9, 11 et 15 h).

**Décision de Fabien, 2026-12-26** : une durée minimale imposée bloquerait le développement les nuits où il se poursuit ;
la plage reste celle qui est réglée (2 h-8 h en semaine), et les tests jouent ce qu'ils peuvent une fois le développement
fini. Construit :
- **la plage va jusqu'à la fin réglée** : ni un battement horaire ni la statistique d'activité ne la raccourcissent plus.
  De 40 min, elle repasse à 230 min en semaine et 350 min le week-end ;
- **la campagne cède la place à ce qui tourne vraiment** (T3 b du §12.7, `nightly_plan.held_by`, lu par
  `nightly_tests.run_all` avant chaque scénario) : le développement retient tous les tests (un commit récent, ou une tâche
  de `dev_tools`), la card d'une personne retient ceux qui chargent un modèle ; les autres passent devant. Les critiques
  partent au plus tard à temps pour finir avant l'échéance. Le rapport dit les minutes attendues et pourquoi : avant le départ (`planned.waited`),
  puis entre deux tests (`planned.held`) ;
- **une campagne retenue par le développement ne PART pas** (`start_if_due`, relecture à neuf du même jour) : le battement
  regarde à nouveau toutes les dix minutes, et la lance au plus tard une heure avant la fin de la plage (17 critiques, 24 min
  mesurées). Partie dès l'ouverture, elle attendait dans son worker, et une relance de WAMA la perdait pour la nuit ;
- **un réglage** sur « Seuils et limites » : « calme attendu après un commit », 60 min (`tests_calm_minutes` ; 0 = ne pas
  attendre). Un commit fait dans un `git worktree` compte aussi ; une copie de travail qu'on ouvre ou qu'on réaligne (avance rapide comprise), non
  (2026-12-30 : lue à la date du fichier de git, elle a retenu la campagne une heure). Sans dépôt git ni commit, comme en production, rien n'attend.
  30 min d'abord, trop court : du 21 au 26/12, entre 2 h et 8 h, treize écarts de 30 à 96 min entre deux commits, dont trois
  au-delà de l'heure (`git log`, date de commit, recompté le même jour) : 60 min en laisse donc encore passer.

⚠ Ce que ça ne garantit pas : une nuit de développement jusqu'au matin ne joue que les tests critiques. Un travail qui ne
commite rien pendant une heure n'est pas vu.

✅ **Une campagne partie puis COUPÉE par une relance repart** (2026-12-26), au battement suivant, deux fois au plus par
nuit. La preuve est celle des cards (`process_control.is_task_on_dead_process`) : sa tâche a démarré dans un processus qui
n'existe plus, même si son numéro a resservi après un redémarrage de la machine (`process_identity`) ; un worker qui finit sa campagne avant de s'arrêter n'est donc pas doublé. Le rapport d'une campagne planifiée
s'écrit au fil de l'eau, avant et après chaque scénario : les verdicts d'avant la coupure restent, la reprise ne les rejoue
pas, et elle joue après TOUS les autres le scénario où elle s'était arrêtée (`cut_scenarios`), pour qu'un test qui tue son
worker ne prive pas la nuit des autres, rattrapage des mesures compris. La page Exploitation dit « en cours ou coupée », sans distinguer les deux.
✅ **Un départ tardif se planifie sur ce qu'il RESTE de la plage**, et un test qui ne laisserait plus aux critiques le temps
de finir passe après eux (relecture à neuf du même jour : le plan comptait la plage entière, et le temps donné aux mesures
pouvait faire reporter tous les autres).
⚠ Laissé tel quel : une relance ordinaire (`start_wama_prod.sh`) n'interrompt pas la campagne, le worker la finit sur le code
d'avant pendant que le reste de WAMA redémarre ; un geste joué à ce moment peut sortir rouge, et compte comme joué.
⚠ Laissés aussi (seconde relecture à neuf, 2026-12-26) : une campagne arrêtée par une EXCEPTION ne repart pas (sa tâche est en
échec, pas coupée) ; si la marque de la nuit est posée et que l'envoi de la tâche échoue juste après, la nuit est tenue pour
jouée ; l'écriture du rapport d'un seul geste (`write_report`) n'a pas de garde à elle.
✅ Vérifié sur la nuit du 27/12 (premier rapport d'une vraie nuit) : `planned.waited` y dit 70 min d'attente (« développement en
cours »). ⏳ `planned.held` et `unfinished` n'ont pas encore eu d'occasion de s'écrire.

### 12.13 Relevé du 2026-12-27 — une nuit finie avant sa plage la complète

Mesuré : départ à 05:26 pour une plage 04:10-10:00, 273 min prévues, **155 jouées** (113 tests), fin à 08:04, 528 tests et
mesures reportés. Un test jamais mesuré compte pour son délai déclaré (40 min pour une suite), bien plus que ce qu'il dure.
✅ Quand les tests du plan sont finis et que la plage ne l'est pas, la campagne refait un plan sur le temps restant
(`run_all(refill=…)`, donné par `run_planned_night`) : les tests en attente et les mesures dues y concourent ensemble, sans
avancer ce qui n'est pas dû (`plan_nights(pull_forward=False)`), à une minute de la fin près (`REFILL_MARGIN`). Elle recommence jusqu'à ce que plus rien n'entre, et avant le
scénario qui ferme la nuit, joué une seule fois avec le travail replacé. Le rapport dit ce qui s'est ajouté (`planned.added`).
Essai sur le registre réel, 90 min de libres : 3 tests et 72 mesures y entrent (jamais jouées, donc les plus urgentes).
✅ Vérifié sur la nuit du 28/12 : 59 scénarios ajoutés (`planned.added`), campagne finie d'elle-même à 07:58. ✅ La charge dépassait la plage : elle finit à 10 h
en semaine aussi depuis le 2026-12-28 (`WAMA_QUALITE §10.14`, reste 1).

### 12.14 Les étapes de la nuit s'enchaînent, et leurs durées s'apprennent (2026-12-28)

Demande de Fabien : *« sauvegarder → trigger → purges → trigger → tests »*, et *« un ajustement automatique en apprenant et
en lissant la plage réelle de travail […] avec toujours une marge de fonctionnement »*. Mesuré du 24 au 28/12 : les quatre
étapes de 02:20 à 04:10 travaillaient 10 à 25 min ; leurs heures et leurs durées étaient écrites à la main.

- **La déclaration** est dans le planning (`settings.CELERY_BEAT_SCHEDULE`) : `'schedule': after('<entrée>')`. Seule la première
  étape garde une heure (01:30) : modèles → configuration → médias → base → relance des incomplètes → purge → tests.
- **Le déclencheur** (`common/services/beat_chain.py`, branché par `wama/celery.py`) : la fin d'une étape, réussie ou non, lance la
  suivante, une fois par passage. Une étape lancée par le planning porte son nom dans son message ; le même travail lancé
  par un bouton n'enchaîne rien.
- **Rien ne bloque** : une étape morte avec son worker, ou plus longue que son plafond (sa durée déclarée dans
  `calendar.BEAT_WINDOWS`, ou l'apprise si elle la dépasse), laisse partir la suivante (`resume`, toutes les dix minutes).
- **Les durées s'apprennent** par la moyenne mobile des ETA (`eta_estimator`, clé `beat:<entrée>`), plus la moitié en marge,
  arrondies à 5 min ; un passage en échec ou incomplet n'apprend rien. Elles servent à PRÉVOIR — calendrier, plan des nuits,
  actions programmées — pour toute étape planifiée ; le départ réel suit la fin réelle.
- **La plage des tests reste**, pour trois choses qu'un déclencheur ne dit pas : l'heure où ils doivent avoir fini, le temps
  que le plan se partage, et ce que le calendrier réserve. Elle s'ouvre à l'heure réglée au plus tôt.

Lu sur la base réelle avant tout apprentissage : enchaînement fini, les tests partent à 02:25 (après « modèles inutilisés »,
02:10) au lieu de 04:10. Gardes : `tests_calendar.NightChainTest`, onze contre-épreuves rouges.
✅ **Une sauvegarde qui n'a pas abouti se refait avant la purge** (2026-12-28, Fabien : *« relancer automatiquement les
sauvegardes manquantes en cas d'échec avant la purge […] en suivant les systèmes de relance déjà en place »*). L'étape
`retry-backups-daily`, entre la base et la purge, lit ce que chaque sauvegarde du passage a laissé (`beat_chain.shortfall` :
en échec, incomplète, morte avec son worker) et refait les seules incomplètes par la règle commune (`network_retry.retry_rounds`) :
le réglage « nombre de relances » (3), 1, 2 puis 3 min d'attente. Un miroir ne recopie que ce qui manque ; un dump de la base
déjà fait se recopie sans être refait (`backup_db --dump`). Une copie distante manquée de la base ou de la configuration, dite jusque-là au seul
journal, compte désormais comme incomplète. Ce qui manque encore est notifié aux administrateurs (`backup_incomplete`).
Gardes : `NightChainTest`, `tests_mirror_sync.DatabaseCopyTest`.
Les 11 copies en échec du 28/12 : les noms que garde le journal sont des témoins de tests, effacés pendant la copie.
✅ **Et s'il en manque encore APRÈS ses relances, la purge est reportée à la nuit suivante** (2026-12-28, Fabien : *« Oui, reporte
la purge à la nuit suivante dans ce cas »*). La purge exige la PREUVE que la sauvegarde des médias et celle de la base ont abouti dans son
passage (`beat_chain.unproven`, `tasks.PURGE_NEEDS`) : en échec, interrompue, encore en cours ou sans trace, elle est reportée. Les
préavis partent, rien n'est supprimé ni cédé — éléments expirés, dossiers temporaires, fichiers libérés —, et les tests suivent sans
retard. Une copie de modèles ou de configuration incomplète ne la retient pas ; une purge lancée à la main non plus. C'est la purge
qui prévient les administrateurs, chaque nuit où elle est reportée. Garde : `NightChainTest`, contre-épreuves.
✅ Le calendrier de l'utilisateur suit (2026-12-28) : un élément encore là après son passage est posé au prochain
(`calendar.expiry_events`), quel que soit le nombre de nuits reportées. Garde : `tests_calendar`, purge reportée une et deux nuits.
🔴 **Le planning entier s'arrêtait une heure après le départ de `beat`** (trouvé par une relecture à neuf, le jour même ; `eec6fb7e3`
servi de 13:26 à la relance suivante). `beat` ne lit que la TÊTE de sa liste (`celery/beat.py`, `tick`) : une étape enchaînée y
arrivait au bout de son délai de 3 600 s, répondait « pas due », et plus rien ne passait derrière. ✅ Son rendez-vous est à dix ans
(`beat_chain.NEVER_S`). Garde : `test_a_chained_step_never_stops_the_clock_behind_it` fait tourner le vrai ordonnanceur sur le vrai
planning pendant 26 h simulées ; l'ancienne ne lisait qu'`is_due`. *Une entrée de planning se prouve par l'horloge qui la lit.*
✅ *Un planning qui vit sans rien lancer se voit et repart* (2026-12-28 : `worker_seen.beat` était encore rafraîchi à 14:30, planning
arrêté). `beat` pose lui-même `logs/beat_sent` à chaque envoi, au moins un par minute ; muet dix minutes, il est dit « arrêté »
(`service_supervision.beat_is_silent`) et la surveillance le remplace, avec son rapport de mort — l'ancien processus part d'abord : deux
plannings lanceraient tout en double. Gardes : `tests_service_control` (page, script de surveillance, signaux de Celery).
✅ L'état « enchaînement fini », qui vit 12 h, ne vaut que pour SA nuit (`nightly_plan._chain_standing(morning)`).
✅ Première nuit enchaînée, lue au journal (`[chain]`, 2026-12-29) : départ 01:30:00, modèles et configuration finis à 01:34:57, médias à
01:40:41, base à 01:42:45, aucune sauvegarde à refaire, purge finie à 01:42:49. Les tests, appelés aussitôt, attendent 02:25 comme prévu : « modèles
inutilisés » est réservé à 02:10.

### 12.15 Un enregistreur qui échoue se voit (2026-12-31)

> Constat : depuis `5a6bed448` (le même matin), une clé absente d'une déclaration de page faisait lever un enregistreur, et **tous ceux qui
> le suivaient étaient perdus avec lui** : 292 scénarios sur 1 188 (imports, « envoyer vers », « tout effacer »…). Une ligne au journal de
> mise au point, rien d'autre : un scénario jamais inscrit n'est pas rouge, il manque.

- **Chacun est isolé** (`nightly_tests._run_registrar`) : un échec n'emporte que ses propres scénarios. Un enregistreur neuf s'écrit
  `_run_registrar(register_x_scenarios)` dans `_register_builtin`, ou se déclare par `add_registrar`.
- **L'échec prend la place de ce qui manque** : un scénario `common.registrar_failed.<nom>`, rouge et critique, donc au rapport et à la grille.
- **Gardes** : `tests_boot_cost.NightlyRegistryIsWholeTest` (aucun échec sur le registre réel ; un échec n'en prive aucun autre ; tout
  `register_…_scenarios` écrit est joué).
- Deux scénarios de gestes mesuraient à côté, trouvés en les rejouant : un titre visé dans la bande du haut de la fenêtre, où lâcher
  épingle (`_page_drag`) ; des cards lues pendant que leurs colonnes glissaient (`_open_cards`, `_CARDS_AT_REST_JS`).
