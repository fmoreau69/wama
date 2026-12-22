# WAMA Dev AI

Agent de développement **local** (Ollama, `localhost:11434`) au service de WAMA : audits
read-only, génération de code bornée, et rôles producteurs de manifestes. Doctrine
(`AGENTS.md §Collaboration wama-dev-ai`) : **Claude réfléchit, wama-dev-ai exécute, l'humain
valide** — jamais d'auto-application.

> ⚠ Réécrit le 2026-08-27 — l'ancien README décrivait l'outil de janvier 2026 : il faisait
> télécharger ~100 Go de modèles retirés du parc (`qwen2.5-coder`, `deepseek-coder-v2`,
> `llama3.1:70b`, `nomic-embed-text`…) et ignorait les rôles. **Règle : le parc de modèles, les
> rôles et les workflows se lisent dans `config.py` (source unique) — ne jamais les recopier ici.**

## Démarrage

1. **Ollama** installé et servi (sur cet hôte : voir `OLLAMA_HOST` — passerelle, pas 127.0.0.1) ;
2. les modèles du parc se lisent dans `config.py::MODELS` (sélection RAM-aware avec chaînes de
   repli via `select_model_for_role()`) — au 2026-08-27, l'agent fiable du parc 24 Go partagé est
   `gemma4:e4b` (non-thinking) et les embeddings sont `bge-m3` ;
3. `pip install -r wama-dev-ai/requirements.txt` ;
4. lancer **par chemin de script** (pas de `python -m` : le dossier a un tiret et `config.py` vit
   au-dessus du paquet) :

```bash
python wama-dev-ai/run.py                 # mode interactif (commandes : voir cli.py)
python wama-dev-ai/run.py -t "…"          # tâche unique
python wama-dev-ai/run_audit.py …         # rôle audit (read-only)
python wama-dev-ai/run_codegen.py …       # rôle codegen (code proposé, jamais appliqué)
python wama-dev-ai/run_librarian.py …     # manifestes de librairies (--repo, ou --dist : installée, sinon publiée sur PyPI)
python wama-dev-ai/run_model_manifest.py … # manifestes de MODÈLES (identité, capacités, moteur)
python wama-dev-ai/run_scout.py …         # prospection de modèles (fiches candidates)
python wama-dev-ai/run_integrator.py …    # propositions d'intégration
python wama-dev-ai/run_backend.py …       # backend PROPOSÉ (porte « Valider » du model manager)
python wama-dev-ai/run_task.py …          # tâche de développement bornée (cf. rôle `task`)
python wama-dev-ai/run_app_manifest.py …  # brouillon du manifeste `app` (cf. rôles `app`/`repo_app`)
python wama-dev-ai/run_repo_app.py …      # dépôt → app née au bac à sable
```

*(Liste complétée le 2026-10-31 : `run_backend.py`, `run_task.py`, `run_app_manifest.py`,
`run_repo_app.py` existent dans le dossier et n'y figuraient pas.)*

**Modèle des rôles — tiré par WAMA, pour le COMPTE (2026-10-13)** : lancé depuis l'assistant ou
un client MCP (surface de développement, `dev_tools.dev_run_role`), un rôle reçoit le modèle que
la surface a TIRÉ pour le compte qui le lance — `development_models.development_model`, au-dessus
du sélecteur commun `select_model` : niveau développement (plancher sur le score coding du banc,
curseur 100), modèles locaux installés ET distants que son profil et ses clés ouvrent (Albert,
ILaaS…). Le rôle ne retire pas ; le compte le suit dans son process (`ROLE_USER_ENV`), si bien que
l'appel distant part avec SA clé et sous la garde cloud commune. Détail : `WAMA_LLM.md`
§« 2026-10-13 — wama-dev-ai sur la route commune ».

**Lancé à la main** (`python wama-dev-ai/run_*.py`) : `--provider` (défaut `ollama`, ou
`WAMA_DEV_AI_PROVIDER`) et `--model`. Sans `--model`, un rôle local prend le modèle de niveau
développement (2026-09-22) et **s'arrête en le disant** s'il n'y en a pas — la chaîne de
`config.py` ne sert plus qu'au cas « catalogue injoignable » (`WAMA_LLM.md §1ter`). ⚠ Un
fournisseur distant nommé sans `--model` prend encore son modèle par défaut.

**Les réglages d'appel** (tous les rôles, 2026-11-10) : `--llm-timeout <s>` relève le délai
d'attente de la réponse (600 s par défaut, 900 `task`/`app`, 1800 `backend` ; `0` = aucune limite)
et `--num-ctx <jetons>` la fenêtre d'un modèle LOCAL (16 384, ou 32 768 pour les rôles qui écrivent
long) — deux règles de WAMA, pas des limites du modèle. Le rôle `backend` admet `--compact` (matière
réduite). Limites mesurées et sonde des fournisseurs : `WAMA_LLM.md` §« 2026-11-10 — LIMITES
D'USAGE d'un rôle ».

⚠ **Garde GPU commune** (`role_utils.local_llm_guard`, ~~les six rôles~~ tous les rôles — huit au
2026-10-31 : task, backend, integrator, codegen, scout, librarian, app, model — et l'audit, depuis le
2026-10-13 — elle vivait dans le seul `run_model_manifest.py`) : le mode dépannage
(`WAMA_GPU_SAFE_MODE`) réduit la SUPERPOSITION de charges, il n'interdit pas de charger. La garde
attend donc la VRAM que le CATALOGUE dit nécessaire (`wait_for_free_vram`, pas d'empilement) et
pose `keep_alive='0'` (déchargement sitôt la réponse rendue). `--force` saute l'attente, jamais
le keep_alive ; `--wait-max` la borne, et le mode dépannage n'attend jamais plus que ce que la carte
vidée peut offrir (`card_ceiling_gb`). Hors mode dépannage, la garde ne mesure que pour libérer la
carte (ci-dessous). Un fournisseur distant ne charge rien sur ce GPU : aucune garde. Un refus en bloc rendrait l'agent
inutilisable pendant tout le mode dépannage, et l'ignorer a crashé l'hôte deux fois le 2026-09-02.

**Une tâche de développement porte l'accord de libérer la carte** (`role_utils.DEVELOPMENT_RELEASE`,
décision de Fabien du 2026-12-22 : « ça me va comme pour Qwen4 en tâche de développement »). Quand
le modèle local tiré ne tient pas dans le libre, la garde attend d'abord, au plus `--wait-max`, que
les tâches des autres process finissent (`gpu_is_busy`, sans rien demander : une demande vivante rend
l'assistant muet), puis demande aux services de se décharger par le canal du gouverneur
(`obtain_vram`, close dès que chacun a répondu) — la règle de l'accord d'une card ; un modèle que la carte vidée ne tiendrait pas (qwen4, Muse Glimmer 1.5) demande ce qui se
libère au mieux, et Ollama passe le reste au processeur. Un modèle qu'Ollama tient déjà ne fait rien
décharger. Jusque-là seul l'audit libérait la carte, sur l'option `--free-vram` (retirée,
`REMOVAL_LEDGER R314`) ; l'assistant, lui, ne décharge jamais rien pour un tour (il tire un modèle
qui tient ou déjà chargé, `development_models.responsive_lot`).

**L'audit** (`run_audit.py`) passe par la même garde et ne décharge plus que SON modèle en fin
de run.

## Les rôles (le cœur actuel de l'outil)

Chaque rôle est un **pilote borné** construit sur `role_utils.py` : un squelette mécanique
prépare le contexte, **un seul appel LLM** (~~Ollama~~ Ollama local par défaut, ou le fournisseur
que le compte ouvre — `role_utils.call_llm`, `--provider` ci-dessus ; corrigé le 2026-10-31) produit
la proposition, des contrôles la valident,
et la sortie atterrit dans `outputs/` en `PENDING_HUMAN_VALIDATION`. Les prompts vivent dans
`prompts/*.txt` (un par rôle). Détail de la chaîne prospection (scout/integrator) :
`wama/model_manager/PROSPECTION_PIPELINE.md §rôles`.

**Ce que wama-dev-ai ne fait JAMAIS** : commiter, appliquer quoi que ce soit sans validation
humaine.

**Le rôle `task` (2026-10-15, levée progressive décidée par Fabien — `AGENTS.md §Collaboration
wama-dev-ai`)** : une tâche de développement en clair, bornée à des fichiers nommés
(`--files` : chemins du dépôt séparés par des virgules, `chemin:début-fin` pour une tranche,
8 au plus). Sans `--write`, une réponse citée ligne par ligne ; avec,
des édits PROPOSÉS et contrôlés (`old` unique, fichier lisible après, diff ; la gouttière `NN| `
recopiée du contexte numéroté est retirée, et des édits refusés reçoivent UNE reprise, gardée si
moins refusée — 2026-11-11). Une consigne de plus de 500 caractères (`dev_tools.MAX_VALUE_CHARS`)
s'écrit dans un fichier sous `outputs/`, que la tâche nomme dans `--files`. `--apply <sortie>`
applique une proposition validée en refaisant les contrôles — geste du superviseur, que la surface
de développement n'expose pas. Lecture des lenteurs : skill `/audit-lenteurs`.

**Les rôles `app` et `repo_app` (2026-10-15, même décision — `WAMA_APP_GENERATION_ROUTE.md
§10.5`)** : `run_app_manifest.py` rédige le BROUILLON du manifeste `app` d'une app nouvelle
(`--key`, `--need`, `--like`, `--requires library:<clé>`), enveloppe imposée et `ingest.validate` ;
il écrit le rapport et `*.manifest.json`, la forme que lit `app_sandbox create --from-manifest`.
`run_repo_app.py` mène un dépôt jusqu'à l'app née au bac à sable en UNE tâche (`librarian` →
`app` → naissance → rechargement), parce qu'une fin de tâche annoncée ne relance pas l'assistant.
Valider et installer la librairie, juger l'app et la promouvoir restent humains.

**Le rôle `backend` et le geste « Valider » (2026-09-29, levée ciblée — `AGENTS.md §Collaboration
wama-dev-ai`)** *(ajouté le 2026-10-31)* : `run_backend.py` (consigne `prompts/backend.txt`) écrit
un backend PROPOSÉ (`write_output('backend', …)`) ; `run_model_manifest.py` et `run_librarian.py`
déposent leurs manifestes aux propositions (`propose()`). La section « Propositions à valider » du
model manager les APPLIQUE après décision d'un administrateur : manifestes par
`wama/common/manifests/proposals.py`, backends par `wama/common/services/backend_proposals.py`
(contrôles refaits, écriture dans `wama/common/backends/`, jamais par-dessus un module existant,
rien commité). Chaîne et trous : `wama/model_manager/PROSPECTION_PIPELINE.md §Session du 2026-09-29`.

## Workflows et commandes

Les workflows (13 au 2026-08-27) sont déclarés dans `config.py::WORKFLOWS` ; les commandes
interactives dans `cli.py`. Ces deux listes ont déjà divergé du README par le passé — elles ne
sont plus recopiées ici.

## Prompt skills WAMA (source partagée)

Les skills de prompt de WAMA (`wama/common/prompt_skills/*.md`) sont lisibles par wama-dev-ai via
**`role_utils.skill_wama(app, domain, kind)`** et **`role_utils.catalogue_skills()`**, qui
délèguent aux accesseurs officiels `wama/common/utils/prompt_skills.py` (`resolve_skill`,
`skills_catalog`). Voir `wama/common/prompt_skills/README.md`.

> ⚠ **Cette section a annoncé un pont INEXISTANT du 2026-07-08 au 2026-09-09.** Elle renvoyait à
> `config.py::PROMPT_SKILLS_DIR`, une constante qui n'a jamais été lue par personne — vérifié au
> code, pas à la doc. Elle a été retirée en même temps que le vrai pont a été posé. La leçon
> vaut au-delà d'ici : *déclarer un chemin n'est pas construire une liaison, et trois documents
> qui recopient la même intention ne font pas trois vérifications.*

Les consignes des RÔLES de wama-dev-ai (`prompts/*.txt`) se chargent par
**`role_utils.consigne_role('<nom>')`** — accesseur unique depuis le 2026-09-09, qui a remplacé
quatre lectures du même dossier (`cli.py`, `run_audit.py`, un chemin en dur dans `run_codegen.py`,
et une constante morte). Il LÈVE si la consigne manque, en listant les connues : un rôle sans
posture rend une sortie plausible et fausse.

## Format des sorties des rôles (remplace l'ex-`AUDIT_FORMAT.md`, archivé 2026-08-27)

> L'ancien `AUDIT_FORMAT.md` décrivait une enveloppe `wama_report` et une nomenclature
> (`audit_YYYY-MM-DD.json`, `model_watch_*`…) que **le code n'a jamais émises** — archivé
> (`docs/construction/archive/WAMA_DEV_AI_AUDIT_FORMAT.md`). Le réel, produit par `role_utils.py::write_output` :

- **Nommage** : `outputs/{role}_{slug}_{AAAA-MM-JJ_HH-MM}.json` (rôles émetteurs : ~~audit,
  codegen, librarian/library, scout, integrator~~ codegen, scout, integrator, model, backend, task,
  app, repo_app ; le librarian écrit son propre fichier puis le dépose aux propositions, l'audit a
  son format — appelants de `write_output` relevés le 2026-10-31) ; les autosaves d'audit sont en `.md`.
- **Schéma** : objet **plat** `{"status": "PENDING_HUMAN_VALIDATION", "role": "...", **payload}` —
  pas d'enveloppe.
- **La seule règle non négociable** : le statut est **toujours** `PENDING_HUMAN_VALIDATION`
  (mécanisé dans `role_utils.py`).

## Dépannage

- **« Connection refused »** : Ollama n'est pas servi, ou `OLLAMA_HOST` pointe 127.0.0.1 au lieu
  de la passerelle (mémoire `reference_ollama_host_windows`).
- **Modèle absent** : `ollama pull <nom lu dans config.py>` — jamais un nom lu dans un doc.
- **Lenteur** : préférer les petits modèles du parc ; vérifier `nvidia-smi` ; ⚠ ne pas lancer de
  passe LLM lourde sans gouvernance (les passes auto ont déjà déclenché des crashs hôte —
  `INFRA_WSL_VS_WINDOWS.md`).

## License

Part of the WAMA project.
