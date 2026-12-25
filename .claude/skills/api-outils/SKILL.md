---
name: api-outils
description: Compléter l'API de l'assistant (`tool_api.TOOL_REGISTRY` — dont dérivent l'API REST v1, le serveur MCP et l'exécuteur du Studio) à CHAQUE ajout fonctionnel — app neuve (réelle, jumelle, née d'un manifeste), geste neuf d'une card ou d'un lot, route d'action, page, process. Utiliser dès qu'un livrable ajoute quelque chose qu'un utilisateur peut FAIRE dans WAMA, quand `tests_tool_api_coverage` rougit, quand l'assistant répond « je ne peux pas » sur un geste que l'interface offre, ou quand l'utilisateur dit « compléter l'API », « l'assistant n'a pas l'outil », « expose-le à l'assistant ».
---

# /api-outils — ce que l'interface sait faire, l'assistant le sait aussi

> ⚠ CANDIDAT (n=1, 2026-11-02 — décision de Fabien : *« l'API doit être complétée
> systématiquement à chaque ajout fonctionnel. Il faut ajouter les gardes et skills permettant de
> maintenir l'API à jour »*). Vécu le jour même : le fil Discord n° 43 demandait le Writer, qui
> n'avait aucun outil ; le Translator n'en avait pas non plus, et les gestes ⏹ et ⚙ de TOUTES les
> cards non plus. Aucun test ne le disait : les gardes nommaient les dix apps à la main.

**Le principe** : l'API est UNE, `wama/tool_api.py::TOOL_REGISTRY`. L'API REST v1
(`wama/api/v1/views.py`), le serveur MCP (`common/services/mcp_server.py`) et l'exécuteur du
Studio en DÉRIVENT — compléter le registre les complète tous. Un outil appelle la VUE ou la
FABRIQUE de l'app (le même geste que le bouton), jamais un second chemin.

## 1. Quel ajout → quel outil (lire la ligne, pas la deviner)

| ajout fonctionnel | l'outil | où il se déclare |
|---|---|---|
| **app réelle** neuve | triade `add_to_<app>` / `start_<app>` / `get_<app>_status` | `start`/`status` : entrée `TRIAD_SPECS` (construite à l'import) ; `add_to_<app>` : RIEN à écrire — DÉRIVÉ du dépôt de la card (`_card_creator`, 2026-11-26, `REMOVAL_LEDGER R250`) : un argument par port, `**params` du schéma, il POSTE la vue de dépôt et ne lance rien (`relay_next_step` le dit au modèle) |
| **jumelle** (`generated_from`) | rien à écrire | son créateur dérivé de SA card (`_register_twin_creators` → `_card_creator`) |
| app **née d'un manifeste** | rien à écrire dans `tool_api.py` | facette `tool_api.triad_spec` du manifeste (`manifests/app_drafts/<clé>.json`, chemins `wama.<clé>.…`), puis `app_sandbox substitute <label> params` qui relit le registre (`born_registry_facts`) ; le créateur se dérive de la vue de dépôt et des ports (`_card_creator`, ex-`_born_creator`) |
| **geste neuf** d'une card (`make_item_views`) | un verbe TRANSVERSE (`<geste>_item`) qui poste la vue par `_card_gesture` | `TOOL_REGISTRY` + ligne `GESTURE_TOOLS` de `tests_tool_api_coverage` |
| **geste neuf** d'un lot (`make_batch_views`) | un verbe TRANSVERSE (`<geste>_batch`) qui appelle la vue retenue par la fabrique (`_batch_view` ; une ÉCRITURE passe d'abord par `_batch_write_refusal`) — jamais un nom en `start_…`/`get_…_status`, pris pour une triade | idem |
| route d'action (un chemin `api/…`, d'une app OU d'une page : model manager, registres, médiathèque…) | un outil qui appelle le MÊME corps que la route (le sortir de la vue vers un service s'il y vit), ou un argument d'un outil existant ; une page dont la vue EST le geste appelle cette vue (`_page_view(user, '<espace>:<nom>', …)`, 2026-11-16 — `list_media_assets` lit ainsi la vue de la médiathèque, dans sa portée) ; le model manager POSTE la vue du bouton par la même brique (`_model_manager_view` : corps JSON, la garde de droit AVANT, car `user_passes_test` répond par une redirection que `_verdict` lirait comme un succès) | `TOOL_REGISTRY` (+ `TOOL_APP_OVERRIDE` si le nom ne suit pas la triade) + ligne `tool_api.ROUTE_TOOLS` (lue par `tests_tool_api_coverage`, la grille `tool_routes` et le bloc « Outils de l'assistant » de `/apps/`) (2026-11-08 : les routes de formats du model manager n'avaient aucun outil, et aucune garde ne regardait les routes ; 2026-11-09 : les 46 autres de la page, et `VIEW_CALLS` dit quel appel atteint quelle vue, avec la méthode qu'elle accepte) |
| ce qu'apporte un **MONDE** (Data, Lab) sans vue ni route du substrat | une fonction marquée `@tool_effect`, dans un module du monde (`wama_data/assistant_tools.py`) | `register_tool('module:fonction')` dans l'`apps.py:ready()` du monde (`common/utils/tool_declarations.py`, 2026-12-25) — jamais une ligne dans `tool_api.py`, qui ne nomme aucun monde ; une donnée expérimentale ne sort pas dans la réponse (`WAMA_DATA_WORLD §13.6`) |
| **page** neuve | rien, si elle est au registre de navigation | `open_page` la trouve (`navigation`) ; une page du compte qui se LIT a son `get_my_<page>` |
| process / étape d'un pipeline | rien | `start_<app>(…, process=…)` lit la fabrique (`process_views`) |
| réglage neuf au schéma | rien | `**params` du créateur et `update_item_settings` lisent le schéma |

## 2. Les règles d'un outil (chacune a sa garde)

- **Effet déclaré** : `@tool_effect(READ|WRITE|DESTROY)` — `tests_tool_effects`.
- **Garde d'app** : un outil nommé `…_<app>` est gardé par `tool_accessible` ; un verbe
  TRANSVERSE (`delete_item`, `stop_item`…) ne l'est PAS — `_refus_app(user, app)` en tête du corps
  est obligatoire (`_card_gesture` le fait).
- **Bac à sable** (décisions de Fabien du 2026-11-02) : UNE règle, celle de `accessible()` — un
  administrateur toutes les apps, un développeur les siennes et celles qu'on lui ouvre
  (`accounts.AccessGrant`), un utilisateur simple aucune. Un outil ne décide jamais à part : il
  passe par `tool_accessible` (outil nommé d'après l'app) ou `_refus_app` (verbe transverse).
- **Docstring en anglais** — son PREMIER PARAGRAPHE devient la description vue par le modèle
  (`tool_descriptions`, prompt et serveur MCP) : une ou deux phrases ENTIÈRES qui disent le geste,
  ses choix et qui y a droit ; le détail va dans les paragraphes suivants (2026-11-09 : la
  dérivation prenait la première LIGNE, 44 outils sur 144 montraient une phrase coupée —
  `EveryToolDescriptionIsAWholeSentenceTest`). Arguments typés (ils deviennent le schéma MCP :
  `tool_input_schema`) ; identifiants en anglais (`check_identifier_language`).
- **Ce que le dépôt prend, l'outil le prend** (2026-11-16) : le créateur dérivé lit chaque port
  par `_port_file` — une adresse http(s) téléchargée au mode du port (`_local_input`,
  `source_ingest.port_mode`), un chemin aux gardes de la désignation (`check_designation`), sinon
  le NOM d'un asset de la médiathèque — sauf l'adresse sur le port PRINCIPAL d'une card qui la
  garde (`_card_address`, 2026-12-15 — il LIT la card, `input_slots`, sans recalculer sa règle) :
  l'élément naît avec elle comme sur la card (lot d'une ligne ou champ déclaré), téléchargée hors
  du tour ; une nature inconnue sans domaine nommé, sur une app à plusieurs cards, passe par le
  sas — puis la VUE de dépôt reçoit (`media_paths.received_work`
  → `designate` : pointé ou copié, dossier connecté copié). `designate` n'est appelé nulle part
  dans `tool_api` (`_receive` retiré, R250). Vécu le 14/11 : onze modèles déclaraient
  `WAMA_INGEST`, tous les créateurs rendaient « Fichier introuvable : <url> », et l'assistant en
  concluait que WAMA ne télécharge pas — `EveryCreatorTakesAnAddressTest`. (L'écart « l'outil
  télécharge pendant l'appel », noté le 2026-12-15 au matin, est soldé le soir même : `MEDIA_STORAGE_TIERING §8`.)
- **Contrat de retour** : une création rend `item_id` (`tests_tool_item_contract`) ; une erreur
  rend `{'error': …}` lisible — jamais une exception (`execute_tool` ne lève pas). Le créateur
  dérivé rend ce que RÉPOND la vue de dépôt : une valeur de l'élément s'y nomme comme son CHAMP
  (2026-12-15, Fabien : le converter répondait `output_fmt` pour `output_format`, un nom que
  l'ancien outil n'employait pas) — `EveryDepositAnswersAFieldByItsNameTest`.
- **Confirmation** : un geste que la PAGE fait confirmer (`confirm(…)` du gabarit) exige
  `confirm=true` dans l'outil (`_unconfirmed`), comme un destructif ou un geste de masse ; une
  décision réservée (valider une proposition) dit le droit AVANT de demander l'accord. Un outil
  SANS `confirm` qui détruit ou écrit durablement (installer, partager, donner un droit) déclare
  le geste montré à l'utilisateur : `@tool_effect(WRITE, approval='Installer la librairie')`, et
  `when=lambda args, user: …` si cela dépend de l'appel — un défaut du COMPTE compris : la condition
  rend alors les arguments qu'il remplirait, ils sont montrés (`_shares_in_rag`). Une écriture qui reste directe s'inscrit, avec sa raison,
  dans `tests_tool_effects.DIRECT_WRITES` — la garde rougit sinon.

## 3. Vérifier

1. `manage.py test wama.common.tests.tests_tool_api_coverage` — chaque app du catalogue a sa
   triade, chaque geste des fabriques a son outil, chaque route d'action a le sien
   (`ROUTE_TOOLS`), et les deux budgets — gestes et routes sans outil — sont EXACTS (ils ne
   peuvent que descendre : les baisser dans le commit qui ajoute l'outil). ⚠ Une route sans
   outil se TRIE, par la lecture de ses appelants (gabarits, JS servi, `staticfiles/`, chemins
   composés) — décisions de Fabien du 2026-12-16 :
   - un GESTE que la page offre → son outil manque (le consommateur manquant est l'assistant) ;
   - une adresse que seul le script d'une page appelle et qui n'intéresse pas l'assistant (les
     données d'un écran, un retour de connexion, un envoi d'octets) → `tool_api.PAGE_ONLY_ROUTES`,
     avec sa raison, hors du compte ; idem pour ce qui ne doit JAMAIS passer par une conversation
     (une clé de service) ;
   - AUCUN appelant → elle se RETIRE, avec sa ligne au `REMOVAL_LEDGER` (R302, R306, R307).
   La garde vérifie que chaque entrée de `PAGE_ONLY_ROUTES` existe et n'a pas d'outil ; qu'une page
   l'appelle encore se lit, elle ne le voit pas.
2. Le périmètre : `tests_tool_effects`, `tests_tool_api_lectures`, `tests_mcp_server`,
   `tests_tool_item_contract`, `tests_identifier_language`.
3. `/contre-epreuve` sur la garde neuve (outil retiré du registre → ROUGE).
4. **Par l'assistant** (`feedback_eprouver_la_chaine_par_l_assistant`) : `execute_tool(<outil>,
   {…}, user)` sur un vrai élément, puis la conversation réelle ; un « je ne peux pas » se lit avec
   `/diagnostic-assistant` (l'outil existe-t-il dans `build_tools_list()` ?).
5. ⚠ Les processus chargent le registre AU DÉMARRAGE : relancer gunicorn, les workers, la
   passerelle Discord et le serveur MCP pour que l'outil soit servi.

## 4. Consigner

La ligne du livrable dans `WAMA_APP_GENERATION_ROUTE.md §11` (ou la section qui porte l'app) dit
quel outil l'expose ; `docs/dev/briques.md` se régénère (`doc_facts`) ; un geste laissé sans outil
reste dans le budget de `tests_tool_api_coverage`, avec sa ligne ⏳ — jamais tu.

**L'état du chantier vit en UN endroit** (Fabien, 2026-12-16 : « regroupe tout ce qui touche à
l'API ») : `docs/construction/ia/WAMA_HARNESS.md §9`, « Chantier API — les outils de
l'assistant » — principe, état mesuré, décisions, reste par famille, reprise. Un outil ajouté y
met à jour la ligne de sa famille et le budget ; un historique de livraison s'y ajoute sous
« Historique », pas dans un bloc de fil de `WAMA_LLM`.
