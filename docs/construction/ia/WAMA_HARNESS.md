# WAMA_HARNESS.md — les harnais d'agents : état de l'art et écarts de WAMA

> **Domaine de ce fichier** : ce que font les autres harnais d'agents, et **ce qui manque à WAMA**
> en regard. C'est un document de **veille** et de **cartographie d'écarts** — pas un chantier, pas
> une liste de courses, et surtout pas un plan d'intégration.
>
> Créé le **2026-09-19** (demande de Fabien : *« une cartographie complète des différents produits
> et de leurs apports potentiels à WAMA, y compris Cursor […] je ne parle pas de les intégrer, je
> parle de compléter les capacités de WAMA »*). Motif mesuré de sa création au §1.

## 0. Ce que ce document n'est PAS — table de renvoi

La règle « un domaine = un fichier » (`AGENTS.md`) s'applique d'abord à ce document, qui touche à
beaucoup de sujets déjà domiciliés. **Il cite, il ne recopie pas.**

| si la question est… | elle vit dans | ce fichier n'en dit que… |
|---|---|---|
| comment marche NOTRE couche LLM (prompts, skills, RAG, mémoire, routage, surfaces) | `docs/construction/ia/WAMA_LLM.md` | ce que l'état de l'art fait **autrement**, avec la ligne WAMA citée |
| comment on trouve et installe un MODÈLE | `wama/model_manager/PROSPECTION_PIPELINE.md` | rien — un harnais n'est pas un modèle |
| comment on mesure la QUALITÉ d'un modèle ou d'un résultat | `docs/construction/ia/WAMA_QUALITE.md` | un seul fait, au §1 : le harnais pèse plus qu'un changement de modèle, et nos bancs ne le mesurent pas |
| quels COMPOSANTS tiers on adopte ou rejette (Presidio, Docling, pgvector, Langfuse, LocalAI…) | `ROADMAP §16.2` | rien — un composant n'est pas un harnais |
| la grappe IA de DEV et l'orchestrateur cloud/local | `ROADMAP §16` | ses décisions sont **citées** au §6, jamais recopiées |
| mémoire, RAG, journal | `docs/construction/ia/WAMA_MEMORY.md` | l'axe « mémoire procédurale », où WAMA est en avance |
| permissions, profils, partage | `PROFILES_PERMISSIONS.md`, `WAMA_COLLABORATION.md` | la distinction **autorisation ≠ approbation** (§5, écart 1) |
| serveur MCP de WAMA (chantier) | `ROADMAP §8d Phase 3` | l'écart de surface (outils seuls) mesuré au §4 |

---

## 1. Pourquoi ce document existe, et pourquoi maintenant

**Trois constats mesurés le 2026-09-19, avant d'écrire une ligne :**

1. **La matière était éclatée sur quatre domiciles, dont un hors du dépôt.** `ROADMAP §16`
   (décisions d'architecture), `§16.2` (liste d'outils tiers), `§16.7` (Hermes, 195 lignes) — et
   la décision **DeepSeek Harness / Cordis du 2026-08-20 ne vivait QUE dans la mémoire d'agent** :
   `grep -rni "cordis|deepseek harness"` sur le dépôt rend **2 mentions de passage** dans
   `WAMA_DATA_WORLD.md` (l. 231, 1746), aucune évaluation. Une décision hors du dépôt n'est pas
   une décision : la session suivante la reprend de zéro.
2. **Toute la famille des agents de code était absente.** `grep -rni` sur `docs/` et `AGENTS.md` :
   **0 occurrence** pour Codex CLI *en tant que harnais*, Cursor, Cline, Aider, OpenHands, Goose,
   deepagents. (⚠ Le premier relevé semblait en trouver : c'étaient `décliner`, `deviner`,
   `déclare` qui matchaient `cline`/`devin` — *un relevé par motif ne conclut pas*, il a fallu
   ouvrir les lignes.)
3. **La veille promise n'a jamais eu lieu.** La décision Cordis énonçait : *« étendre
   `PROSPECTION_PIPELINE` aux frameworks, en passe trimestrielle et non réactive — ce qui ferait
   perdre n'est pas de rater un lancement, c'est d'arrêter de livrer pour l'évaluer »*. Mesure :
   `grep -i "framework|trimestr"` sur `PROSPECTION_PIPELINE.md` → **0 hit**. Treize mois après, la
   veille est arrivée exactement comme la règle l'interdisait : **en réaction**, parce qu'on nous a
   mis deux analyses externes sous les yeux. Le §8 rend la passe exécutable.

**Et un fait externe qui justifie l'effort** — sur SWE-bench Pro, **changer de harnais à modèle
constant déplace le `pass@1` plus qu'un changement de modèle** : 23 % → 52 % sur un même modèle,
15 % → 36 % sur un autre, selon le harnais. *Conséquence directe pour nous : `WAMA_QUALITE.md`
mesure des MODÈLES (bancs, juges, débit) et ne mesure **jamais** le harnais — or c'est peut-être la
variable dominante. Ce n'est pas une critique de nos bancs, c'est un axe qui leur manque.*

⚠ **Statut épistémique de ce document.** Tout ce qui concerne **WAMA** est mesuré, ligne citée,
daté du 2026-09-19. Tout ce qui concerne les **produits externes** vient de leur documentation
publique et de relevés web du même jour : c'est de la **documentation d'éditeur**, pas une lecture
de leur code. Un fait externe utilisé pour décider chez nous devra être revérifié à ce
moment-là — le §3 marque ⚠ ceux qui portent une décision.

---

## 2. Le cadre d'analyse — trois couches, quatorze axes

Plutôt qu'une liste de produits (qui vieillit en trois mois), on classe par **capacité**. Le cadre
retenu est celui d'une taxonomie académique de **13 harnais open source lus dans leur code source**
(arXiv 2604.03515, « Inside the Scaffold: A Source-Code Taxonomy of Coding Agent Architectures ») —
trois couches : **Contrôle**, **Interface outils/environnement**, **Gestion des ressources**.

Ses quatre résultats qui nous concernent :

- **11 harnais sur 13 COMPOSENT plusieurs primitives de contrôle** au lieu d'en suivre une seule.
  Les cinq primitives recensées : boucle ReAct, générer-tester-réparer, planifier-exécuter, reprise
  sur échec (*retry*), recherche arborescente.
- **Le nombre d'outils va de 0 à 37.** (WAMA en a **71**, mesuré aujourd'hui — voir §4, axe 7 : ce
  n'est pas un retard, c'est une autre nature, mais ça a un coût.)
- **Sept stratégies distinctes de gestion du contexte** coexistent — c'est le point de **divergence
  maximale** entre harnais.
- **Les harnais CONVERGENT** sur les capacités d'outils et l'**isolation d'exécution**, et
  **DIVERGENT** sur la compaction de contexte et la gestion d'état.

On y ajoute le vocabulaire aujourd'hui standard de l'ingénierie de contexte — **écrire / choisir /
compresser / isoler** (*write, select, compress, isolate*), décliné en cinq mécanismes :
déchargement (*offloading*), isolation, récupération, compaction, cache.

**Les quatorze axes retenus pour WAMA** (détail mesuré au §4) :

| couche | axes |
|---|---|
| **Contrôle** | 1 boucle · 2 approbation humaine · 3 planification · 4 sous-agents |
| **Outils / environnement** | 5 surface d'outils · 6 registre de fournisseurs · 7 isolation d'exécution · 8 standards (MCP, AGENTS.md) · 9 index du domaine |
| **Ressources** | 10 contexte · 11 persistance de session · 12 observabilité · 13 économie (cache) · 14 mémoire procédurale |

---

## 3. La carte des produits

> ⚠ Licences et faits relevés le 2026-09-19 depuis la documentation publique. **Aucun de ces dépôts
> n'a été lu dans son code** — sauf, depuis le 2026-10-28, **Codex et OpenCode** (§7.4). Les lignes ⚠ portent un fait sur lequel une décision WAMA pourrait
> s'appuyer : à revérifier avant de décider.

### 3.1 Harnais OUVERTS

| produit | licence / langue | nature | apport ORIGINAL (ce qu'il fait que les autres ne font pas) | pour WAMA |
|---|---|---|---|---|
| **Codex CLI** (OpenAI) | Apache-2.0, Rust | agent de code CLI + IDE + desktop, un cœur, N surfaces | **politique d'approbation ET bac à sable déclarés en configuration**, séparés du code des outils ; providers déclaratifs (`model_providers`) ; config en **3 couches** (drapeaux CLI > profil > config de projet, cette dernière chargée **seulement si le projet est approuvé**) | le motif « 1 cerveau / N surfaces » est **déjà le nôtre** ; l'apport net = **§5 écart 1** (approbation) et le **verrou de confiance par projet**. ⚠ Lu dans son code le 2026-10-28 (§7.4) : la valeur `untrusted` d'`approval_policy` est **retirée** (remplacée par `projects.<path>.trust_level`) ; décision d'approbation en trois états hors de l'outil, publiée en annotation MCP ; sous-agents = de simples outils (`spawn_agent`/`wait`) |
| **deepagents** (LangChain) | MIT, Python + JS | « harnais tout compris » sur LangGraph | **déchargement du contexte vers un système de fichiers virtuel** : gros résultats d'outils écrits sur disque, et au-delà d'un seuil les anciens arguments d'écriture sont déchargés à leur tour ; **sous-agents à fenêtre isolée** ; interruptions humaines | **écart 2 et écart 3**. ⚠ Le runtime est LangGraph — `ROADMAP §16` a déjà tranché : *« n'introduire LangGraph/CrewAI que si réel besoin »*. On prend le **motif**, pas la pile |
| **Hermes Agent** (Nous Research) | MIT, Python | agent personnel persistant | **skills générés depuis l'expérience** ; **`pre_tool_call` → `block` / `approve`** (veto ou escalade humaine) câblé dans le runtime ; 4 verrous d'auto-installation de dépendances ; ~6 passerelles de messagerie | **déjà évalué en profondeur — §7.1.** L'idée des skills est **livrée** (`/skill-forge`) ; le `pre_tool_call` reste le meilleur modèle connu pour **écart 1** |
| **DeepSeek Harness / Cordis** | ouvert (noyau Koishi, ~4 ans) | noyau de plugins à effets réversibles | **modification à chaud d'un process vivant** : plugins montés/démontés en session, effets enregistrés donc annulables | **§7.2 — rien à intégrer**, et c'est une décision, pas un renoncement : WAMA a *choisi* de ne pas avoir ce problème |
| **Aider** | ouverte, Python | agent de code en terminal, l'humain regarde chaque diff | **carte de dépôt** (*repo map*) construite mécaniquement, pas par plongement vectoriel ; formats d'édition explicites (entier / diff) ; **un commit git par changement** | l'idée « **l'index est DÉCLARÉ, pas deviné** » est déjà la nôtre (§4, axe 9). Le *commit par changement* = un modèle pour **écart 7** (annulation) |
| **Cline** | Apache-2.0, TypeScript | extension d'éditeur | **modes Plan / Act séparés** (stratégie ≠ exécution) ; flux d'approbation à chaque action ; l'agent **écrit ses propres règles persistantes** (`new_rule` → fichier versionné, rechargé dans les prompts suivants) | **écart 1** (approbation) et **axe 3** (planification). L'écriture de règles par l'agent = la moitié runtime de ce que `/skill-forge` fait côté dev |
| **OpenHands** | ouverte, Python | agent autonome qu'on lance et qu'on surveille | **architecture à flux d'événements** : à chaque tour l'agent raisonne → émet une **action** → l'environnement exécute → renvoie une **observation**. ⚠ Il **écarte délibérément** MCP, sous-agents, mode plan et fenêtres d'approbation, qui arrivent par extensions | le **flux d'événements action/observation** est un modèle direct pour **écart 6** (traces) : la trace n'est pas un journal, c'est le format d'exécution lui-même |
| **Goose** (Block) | Apache-2.0, Rust | agent d'automatisation général (pas que du code) | **70+ extensions via MCP** ; « recettes » (*recipes*) rejouables ; sous-agents ; mode bac à sable ; contrôles de permission | le seul de la liste dont le **domaine dépasse le code** — donc le plus proche de la nature de WAMA. Les *recettes* ≈ nos **pipelines Studio** |
| **OpenCode** | MIT, TypeScript — dépôt `anomalyco/opencode` (ex-`sst`), v2.2.0 | ⚠ **corrigé le 2026-10-28, lu dans son code (§7.4)** : un **serveur HTTP** dont le terminal, le web, le bureau et ACP sont des clients — « un cerveau, N surfaces », comme nous | **agents déclarés en données** (Plan et Build sont deux agents, pas deux modes ; Plan n'interdit QUE l'écriture de fichiers, le shell reste libre — ce n'est pas une lecture seule) ; **sous-agents en sessions enfants** (profondeur 1, retour du seul texte final, mode de fond annoncé à la fin) ; règles `allow/ask/deny` avec refus **motivé** renvoyé au modèle ; borne à la source avec pointeur vers l'intégral ; compaction à gabarit | **écart 1, écart 2, écart 3** — le plus proche de nos besoins pour les sous-agents (§7.4) |
| **Qwen Code** | ouverte, TypeScript | CLI | **multi-protocole** natif (OpenAI, Anthropic, Gemini, Qwen) | confirme notre champ `protocol` d'`external_sources` (§4, axe 6) |
| **Kilo Code** | ouverte, TypeScript | extension d'éditeur (fork de Roo) | ⚠ documente explicitement **l'absence de cache de prompt** comme un défaut coûteux | rappel pour **écart 9** |
| **Pi** | ouverte, TypeScript | CLI minimaliste | **4 outils seulement** (lire, écrire, éditer, bash), **pas de MCP** | la borne basse de l'axe 5 : 4 outils contre nos 71. À garder en tête quand on ajoutera le 72ᵉ |

### 3.2 Harnais FERMÉS (on ne peut lire que le comportement et la doc)

| produit | apport ORIGINAL | pour WAMA |
|---|---|---|
| **Cursor** | **points de reprise** (*checkpoints*) : chaque application de modifications en crée un, on revient à cet état d'un clic depuis l'historique · **règles par portée** dans `.cursor/rules/`, chargées **seulement si elles matchent le contexte courant** · **mémoire latérale** : un modèle observateur regarde les sessions et fait remonter le contexte utile plus tard · **index vectoriel** du dépôt (découpage sémantique → plongements) | les **points de reprise** = le meilleur modèle connu pour **écart 7** · les **règles par portée** valident notre `prompt_skills` résolu par le CODE (WAMA_LLM §0bis) · ⚠ l'**index vectoriel** est justement ce qu'on n'a pas besoin de copier : nos registres déclarent au lieu de deviner (§4, axe 9) |
| **Claude Code** | **compaction automatique** au-delà de ~95 % de la fenêtre (résumé de toute la trajectoire) · **sous-agents** à contexte isolé · **mode plan** · **crochets** (*hooks*) déclenchés par événement · **skills** choisis par description · reprise (`/rewind`) | **écart 2** (compaction), **écart 3** (sous-agents), **écart 7**. ⚠ C'est le harnais qu'on utilise pour DÉVELOPPER WAMA : on connaît ses gestes de l'intérieur, ce qui rend la transposition tentante — rappel que WAMA n'est **pas** un agent de code (§6) |
| **Devin / Windsurf (Devin Desktop)** | **Codemaps** (structure du dépôt visualisable et interrogeable) · **mémoires** persistantes · approche par **graphe de connaissance** du dépôt avant d'agir · délégation d'une tâche locale vers une machine distante d'un clic | le **graphe de connaissance avant d'agir** ≈ ce que nos registres + `WAMA_MECANISMES` font déjà, en déclaratif. La **délégation locale → distante** est un motif pour la grappe de dev (`ROADMAP §16`), pas pour la prod |
| **GitHub Copilot** | consignes de projet (un fichier *copilot-instructions* à la racine) · mode agent conservateur, positionné « sûreté et échelle » | confirme la convergence sur **un fichier de consignes versionné** — que nous avons déjà, et mieux : `AGENTS.md` (doctrine) + `CLAUDE.md` (harnais), séparés |

### 3.3 Frameworks d'orchestration (pas des harnais : des bibliothèques pour en écrire)

| produit | primitives | pour WAMA |
|---|---|---|
| **OpenAI Agents SDK** | agents · **passations** (*handoffs*) · **garde-fous** (*guardrails*, contrôles d'entrée ET de sortie) · **sessions** · **traçage intégré** (générations, appels d'outils, passations, garde-fous, événements maison) | les **garde-fous de sortie** et le **traçage comme primitive** (pas comme journal) sont les deux motifs à retenir → **écart 6** |
| **LangGraph** | graphe explicite · **point de contrôle** (*checkpointer*) → reprise après plantage · **voyage dans le temps** (rejouer depuis un état) | notre équivalent existe déjà, ailleurs et autrement : **Celery + statut en base** pour la reprise, `StudioPipeline` pour le graphe. À citer quand on discutera écart 7, pas à importer |
| **CrewAI / AutoGen / smolagents** | rôles, équipes, conversation multi-agents | rien de net pour un assistant **produit** ; le besoin « plusieurs cerveaux » chez nous s'exprime comme **écart 3** (isolation de contexte), pas comme une équipe d'agents |

### 3.4 Standards — ce qui compte le plus, et le piège du jour

| standard | état 2026-09 | WAMA |
|---|---|---|
| **MCP** | spécification **2026-07-28** : cœur sans état, requêtes multi-allers-retours, routage par en-têtes (`Mcp-Method`, `Mcp-Name`), **résultats de liste cachables** (`ttlMs`, `cacheScope`). Un **serveur** expose `resources`, `prompts`, `tools` ; un **client** expose `sampling`, `roots`, `elicitation` | serveur ✅ **mais outils SEULS** (`list_tools`/`call_tool`, `mcp_server.py:213,221`) — ni `resources` ni `prompts`. Client ~~⏳~~ 🔄 (`ROADMAP §8d Ph3 étape 5`) : client MCP INTERNE de l'assistant vers la surface `wama-dev` depuis le 2026-09-22 (`common/services/mcp_client.py`, appelé par la boucle `assistant_engine.py:2332-2334`, `:2612`) ; consommer un serveur MCP TIERS ⏳ (corrigé le 2026-10-31) → **écart 10** *(relevé du 2026-12-26 : l'assistant consomme aussi des serveurs MCP TIERS depuis le 24/12 (`696dddf6b`, `14f4b21ad`, Blender le premier) ; côté serveur, `resources` et `prompts` restent à exposer.)* |
| ⚠ **MCP `sampling`** | **DÉPRÉCIÉ** au 2026-07-28 (SEP-2577) : *les nouvelles implémentations NE DEVRAIENT PAS l'adopter*, les existantes devraient migrer vers un appel direct au fournisseur | **piège évité de justesse** : « le serveur MCP demande une complétion au client » est le genre d'idée qu'on aurait proposée comme moderne. Elle est morte trois semaines avant cette cartographie. *Un fait externe non daté est un fait faux en puissance* |
| **AGENTS.md** | convention devenue commune à plusieurs harnais (Codex, Copilot, autres) | ✅ **déjà en place, et mieux découpé** : `AGENTS.md` = doctrine lisible par tout agent ; `CLAUDE.md` = le harnais Claude Code seul. Rien à faire |
| **Agent Skills / règles** | convergence générale : un dossier de consignes versionnées, chargées par description ou par portée | ✅ **en avance** : deux natures distinctes et assumées (`common/prompt_skills/` résolu par le CODE pour un modèle qui ne sait pas choisir ; `.claude/skills/` choisi par l'agent d'après sa description) + un écrivain (`/skill-forge`) + un contrôle (`check_skills`) |

---

## 4. WAMA axe par axe — état MESURÉ le 2026-09-19

> ⚠ **Une table DATÉE, pas l'état présent** (ajouté le 2026-11-18). L'assistant la lit par
> `search_docs` et l'a prise pour son état du jour (tour 894 : « ~90 outils ») ; les cases ont été
> complétées à leurs dates, pas remesurées ensemble. Pour l'état présent : les REGISTRES
> (`list_registries` — dont « Outils de l'assistant »), et le plan du 2026-11-18 au §9.

> ⚠ **Précision de vocabulaire (Fabien, 2026-09-20)** : **l'assistant est COMMUN et inter-mondes**
> — son moteur vit dans `wama/common/services/assistant_engine.py` et sert **quatre** surfaces
> (web, API v1, canaux, et le registre d'outils côté MCP). `home.html` n'est **pas** son domicile,
> c'est la surface où il s'AFFICHE aujourd'hui. Quand une case ci-dessous cite `home.html`, elle
> parle donc d'un **défaut de la surface web**, jamais de l'assistant lui-même — et le corriger
> dans `home.html` ne le corrige pas pour Discord.

> Chaque case « WAMA » cite la ligne qui la fonde. Une case sans citation est une case non mesurée :
> il n'y en a pas dans cette table.

| # | axe | ce que fait l'état de l'art | WAMA, mesuré | écart |
|---|---|---|---|---|
| 1 | **boucle de contrôle** | 11/13 composent plusieurs primitives (ReAct, plan-exécute, générer-tester-réparer, reprise, arbre) | ReAct simple, ~~5 tours max (`assistant_engine.py:694`)~~ **8 appels d'outils puis un dernier appel sans outil pour répondre** (`MAX_TOOL_ITERATIONS`, depuis le 2026-10-05 — remesuré le 28/10), pas de reprise sur échec d'outil : un outil qui rend une erreur repart tel quel au modèle (`:726-734`) | **une seule primitive** |
| 2 | **approbation humaine** | déclarée hors du code de l'outil : `approval_policy` (Codex), Plan/Act (Cline), interruptions (deepagents), `pre_tool_call` → `block`/`approve` (Hermes) | **autorisation ✅, approbation ✗** — et il faut séparer deux cas (mesuré 2026-09-20). **Ajouter une capacité** est déjà fermé : ~~`install_model` est gardé `model_manager`, dont `AppAccessPolicy.min_tier` vaut **`developpeur`**~~ *(corrigé le 2026-10-31, mesuré : depuis le 2026-10-14, `a44b890a`, les outils de gestion des modèles relèvent de `registries` — `tool_api.py:4232-4236` — et le geste est refusé DANS LE CORPS hors développeur : `_registry_management_refusal` `tool_api.py:2247` → `can_manage_registries` `accounts/permissions.py:326`, décidé par le niveau du PROFIL)*. **Agir sur ses propres données** ne l'est pas : `_refus_app()` répond « peut-il agir dans cette app » (`tool_api.py:3389`), puis l'exécution est immédiate (`assistant_engine.py:726`) ; `grep -c confirm` sur `home.html` → **0** | **écart 1** (recadré) |
| 3 | **planification** | mode plan séparé de l'exécution (Claude Code, Cline, OpenCode) | aucun côté assistant. Le plan EXISTE ailleurs, sous forme déclarative : `StudioPipeline` (nœuds typés, exécution topologique) | l'assistant ne sait pas **proposer** un plan |
| 4 | **sous-agents** | délégation à fenêtre de contexte **isolée** (deepagents, Goose, Claude Code) | **0 occurrence** de « sous-agent » dans `ROADMAP.md` + `WAMA_LLM.md` *(état du 19/09)*. ✅ **2026-10-29** — délégation en lecture seule : verbe `delegate` de la boucle (`DELEGATE_TOOL`, `assistant_engine.py:1384` ; `_delegate` `:1893`), contexte neuf, profondeur 1 (`MAX_AGENT_DEPTH`), couloirs par serveur, council — §7.4 (remesuré le 2026-10-31). Présélection d'outils / `tool_search` toujours ouverts | **écart 3** 🔄 |
| 5 | **surface d'outils** | 0 à 37 outils ; Pi en expose 4 | **71** (`len(TOOL_REGISTRY)`, mesuré le 19/09 ; la doc disait 69 au 12/09, +2 le 19/09) — **90 au 2026-10-28** (§9, « sous-agents ») — 168 à l'exécution le 2026-11-18, dont 36 du bac à sable ; **le compte vivant n'est plus recopié** : registre « Outils de l'assistant » (`tools`) et fait `outils` (`ROUTE §F6`) | pas un retard — une **nature** (surface métier). Mais 71 descriptions par prompt système |
| 6 | **registre de fournisseurs** | entrée déclarative par fournisseur : adresse, clé, protocole, **reprises et délais** | ✅ `external_sources.ExternalSource` porte `base`/`setting`/`env`/`api_key_env`/`hosting`/`cost_tier` **et `protocol`** (= le `wire_api` de Codex) `external_sources.py:91-127`. ✗ mais **deux tables coexistent** : `CLOUD_DEFAULT_MODELS` (9 fournisseurs, dont **8 sans entrée** au registre) et `OPENAI_COMPATIBLE_PROVIDERS = {'albert': 'albert'}` — **dérivable** de `protocol == 'openai'` (`llm_utils.py:256-270`). ✗ aucun délai ni reprise par fournisseur (`timeout=180.0` en signature, `llm_utils.py:291`) *(état du 19/09)*. ✅ **Refermé le 2026-10-11** (chantier 5, R113) : les deux tables n'existent plus dans `wama/` — `llm_utils.declared_llm_source` / `openai_compatible_source` / `default_cloud_model` (`llm_utils.py:324-360`) les dérivent du registre (remesuré le 2026-10-31) | **écart 5** ✅ |
| 7 | **isolation d'exécution** | point de **convergence** de tous les harnais : bac à sable OS, conteneur, VM | WAMA n'exécute **pas** de code arbitraire pour l'utilisateur : les outils sont des **verbes métier** fermés. Le seul chemin d'exécution large est `ask_claude_code`, gardé développeur **dans son corps** et en lecture seule par défaut (`claude_code.py:102-237`) | **rien à faire — frontière voulue** (§6) |
| 8 | **standards** | MCP serveur (resources/prompts/tools) + client | serveur = **outils seuls** (`mcp_server.py:213,221`) ; client 🔄 (interne, surface `wama-dev`, 2026-09-22 — `mcp_client.py` ; serveurs MCP tiers ✅ 2026-12-24, `mcp_external.py`, `ROADMAP §8d`) ; `AGENTS.md` ✅ | **écart 10** |
| 9 | **index du domaine** | plongements vectoriels du dépôt (Cursor), carte mécanique (Aider), graphe (Windsurf) | **15 registres** (`registries.py::overview`), `WAMA_MECANISMES` généré depuis `mecanismes.py`, `doc_facts`, `docs_catalog` — un index **déclaré**, jamais deviné | **en avance conceptuellement** ; l'assistant n'y accède que par `list_registries` |
| 10 | **contexte** | écrire / choisir / **compresser** / **isoler** ; compaction auto à ~95 % ; déchargement des gros résultats d'outils vers un FS | troncature fixe `[-20:]` (`assistant_engine.py:661`) + **escalade de modèle** `_route_model_by_context` (`:258`) — mais appelée **une seule fois, AVANT la boucle** (`:670`) et **seulement sur le chemin local**, pendant que chaque résultat d'outil est réinjecté **brut** par `json.dumps` (`:733`) *(lignes du 19/09)*. ✅ **Refermé le 2026-10-28** (`61e3e947`, chantier 1) : résultat borné à `TOOL_RESULT_CHARS = 24_000` en le disant (`assistant_engine.py:1943`, injection `:2644`) et bascule rejugée après chaque résultat (`:2660`) — remesuré le 2026-10-31 | **écart 2** ✅ |
| 11 | **persistance de session** | format unique repris par toutes les surfaces | ✅ **les trois surfaces partagent le store serveur** (mesuré 2026-09-20) : `views.py:326` (et `:562` pour le flux), `api/v1/views.py:133`, `gateway/core.py:245` appellent tous `conversation_turn` ; l'historique `localStorage` est mort et effacé (`home.html:53-54`) *(lignes remesurées le 2026-10-31)*. MCP n'en a pas — il n'exécute aucun tour | **écart 4 REFERMÉ** ⚠ ma 1ʳᵉ version citait la doc, pas le code |
| 12 | **observabilité** | traçage comme **primitive** (Agents SDK) ; flux action/observation (OpenHands) | `tool_steps` persisté par tour (`common/models.py:2062`, écriture `conversation_store.py:92`) sur les trois surfaces (cf. axe 11) — mais **rien n'en fait une mesure** : aucune vue, aucun agrégat ; `cost_usd` accumulé (`assistant_engine.py:2449`) *(lignes remesurées le 2026-10-31)*. Aucune latence, aucun taux d'échec par outil, aucune vue. ✅ *2026-11-16 : verdict et durée par étape, agrégat par outil, commande et vue (`tool_trace`, chantier 3)* | **écart 6** |
| 13 | **économie / cache** | cache de prompt côté fournisseur ; listes MCP cachables (`ttlMs`) | **0 occurrence** de `cache_control` dans `wama/` ; le prompt système (outils + contexte + skills) est renvoyé entier à chaque tour | **écart 9** |
| 14 | **mémoire procédurale** | skills par description, règles par portée, règles écrites par l'agent | ✅ **deux natures assumées** (`prompt_skills/` résolu par le code ; `.claude/skills/` choisi par l'agent), **11 skills de prompt** (12 fichiers moins le README), un écrivain (`/skill-forge`) et un contrôle (`check_skills`) | **en avance** — rien à prendre |

**Lecture d'ensemble.** Sur 14 axes : **3 où WAMA est en avance** (9 index déclaré, 14 mémoire
procédurale, 8 en partie via `AGENTS.md`), **1 sans objet par décision** (7 isolation), **4 déjà
routés** (6, 11, et les deux faces MCP), **6 écarts réels**. L'intuition de départ — *« la majeure
partie de ces outils est déjà en place dans WAMA »* — est **confirmée par la mesure**, avec une
nuance : ce qui manque n'est pas de la fonctionnalité, c'est presque toujours une **couche de
contrôle sur ce qui existe déjà**.

---

## 5. Les écarts, triés

> Tri par **conséquence si on ne fait rien**, pas par difficulté. Chaque écart nomme la brique WAMA
> qui existe déjà et qu'il suffirait d'adopter — c'est presque toujours le cas.

### Écart 1 — Autorisation OUI, approbation NON : deux questions à ne pas confondre

> ⚠ **Recadré le 2026-09-20 par Fabien, et il avait raison sur les deux points.** La version du
> 19/09 disait « l'assistant DÉTRUIT sans approbation, le plus grave » et **mélangeait deux
> questions de gravités très différentes**. Le relevé ci-dessous les sépare, et **mesure** ce que
> la première version supposait.

**Deux questions, pas une :**

| | **(a) AJOUTER une capacité** (modèle, librairie, app) | **(b) AGIR sur SES PROPRES données** (`delete_item`, `duplicate_item`, `clear_my_queue`) |
|---|---|---|
| état **mesuré** le 2026-09-20 | **déjà fermé** : `search_models` et `install_model` sont gardés sur l'app `model_manager` (`tool_api.py:3345-3346`), et `AppAccessPolicy` donne à `model_manager` **`min_tier='developpeur'`** — relevé en base : c'est l'une des **4 apps** sur 19 à porter ce palier (avec les jumelles de bac à sable `*_01`). ⚠ **Périmé depuis le 2026-10-14** (`a44b890a`, corrigé le 2026-10-31) : `search_models`, `install_model`, `prospect_models`, `get_install_options` relèvent de `registries` (`tool_api.py:4232-4236`, la LECTURE) et le geste est refusé dans le corps hors développeur (`_registry_management_refusal`, `tool_api.py:2247` → `can_manage_registries`, `accounts/permissions.py:326` = `is_developer` : le PROFIL décide) | **ouvert** : le modèle émet l'appel, `execute_tool` s'exécute **immédiatement** (`assistant_engine.py:2614`), la vue réelle de l'app est POSTée par requête synthétique (`_poster_vue`, `tool_api.py:3409`) ; **0 occurrence** de `confirm` dans `home.html` *(lignes remesurées le 2026-10-31)* |
| gravité réelle | **faible aujourd'hui** — un utilisateur ordinaire ne peut pas faire entrer une capacité dans WAMA | **moyenne** — destructif, mais borné à ce que l'utilisateur possède déjà et pourrait supprimer d'un bouton |
| ce qui reste à faire | **rien tant que c'est dev-only** ; tout le jour où on ouvre (voir ci-dessous) | une confirmation avant exécution |

**⚠ Ce qui garde (a) aujourd'hui est une LIGNE EN BASE, pas une règle de code.** `min_tier` est un
champ d'`AppAccessPolicy`, **éditable depuis l'admin** : le jour où quelqu'un descend ce palier
pour dépanner un collègue, l'entrée de capacités s'ouvre **en silence**, sans qu'aucune approbation
ne prenne le relais. C'est exactement le défaut déjà nommé pour la médiathèque dans
`WAMA_LLM.md` — *une garde qui dépend d'une politique modifiable ne protège pas ce qu'elle a l'air
de protéger, elle le rend fragile.* **Le besoin d'approbation n'est donc pas hypothétique : il est
à un clic d'admin.**

> ⚠ **Corrigé le 2026-10-31 (mesuré)** — le paragraphe ci-dessus est l'état du 20/09. Depuis le
> 2026-10-14 (`a44b890a`), ce qui garde (a) n'est plus une politique d'app en base mais une
> **règle de code** : `_registry_management_refusal` (`tool_api.py:2247`), appelée dans le corps
> des outils de gestion, refuse hors `can_manage_registries` (`accounts/permissions.py:326`), donc
> le **niveau du profil**. Le constat de fond tient à moitié : ce niveau est lui aussi modifiable
> par un admin — passer un compte en développeur ouvre l'ajout de capacité sans approbation.

⭐ **Position de Fabien (2026-09-20), à tenir comme cadre** : *« le jour où on permet à un
utilisateur d'ajouter des capacités dans WAMA, il faut une approbation »*. Donc l'approbation de
(a) est une **condition d'ouverture**, pas un chantier isolé : elle se construit **avec** la
première surface qui ouvrira l'ajout de capacité à un non-développeur, jamais après.

**Et (b) vaut aussi depuis Discord**, où une phrase mal interprétée coûte la même chose qu'au
clavier — sans même le réflexe visuel d'une page.

**Ce que fait l'état de l'art** : Codex sépare `approval_policy` du code de l'outil ; Hermes
donne au runtime un `pre_tool_call` qui rend `block` (veto) ou `approve` (escalade humaine) ;
Cline sépare Plan et Act ; deepagents interrompt.

**⭐ La brique existe déjà chez nous, trois fois, et jamais sur les outils** :
`MemoryItem.approved=False` par défaut, un souvenir non approuvé étant **invisible au rappel**
(`memory/store.py:108`) · `AIModel.is_proposed` — *« un candidat est une PROPOSITION, visible sur
la page et rejetable d'un clic »* (`prospector.py:1834`) · `dry_run` dans **12 modules**
(`purge_media`, `restore_backup`, `rotate_secrets`, `sync_memory`, `mirror_sync`…).
**La doctrine « l'agent propose, l'humain valide » est écrite partout et câblée nulle part sur le
chemin de l'assistant.**

**Ce que ça débloque** : la même couche sert ensuite à tout ce que l'assistant apprendra à faire
(installer un modèle, lancer un traitement lourd, partager un objet). Sans elle, chaque nouveau
verbe rouvre la question.

### Écart 2 — Le contexte n'est pas géré DANS la boucle

**Mesuré** : `_route_model_by_context` (`:258`) est appelé **ligne 670**, avant la boucle qui
commence **ligne 696**, et seulement si `local`. Les résultats d'outils sont ajoutés à `messages`
lignes 730-734, **sans borne**, par `json.dumps(tool_result)`. Donc après cinq appels à
`list_my_items` / `list_registries` / `get_item_detail`, le contexte peut dépasser la fenêtre du
modèle **sans qu'aucune bascule ne soit réévaluée**. L'escalade protège l'historique de
l'utilisateur ; elle ne protège pas de ce que la boucle fabrique elle-même.

**Ce que fait l'état de l'art** : deepagents décharge les gros résultats d'outils vers un système
de fichiers et remplace l'argument par une référence ; Claude Code compacte au-delà d'un seuil.
Les deux se combinent avec l'escalade, ils ne la remplacent pas.

**Coût chez nous** : borner le résultat d'outil + réévaluer la bascule dans la boucle ≈ 15 lignes.
Le déchargement vers un fichier est un cran au-dessus et supposerait un espace de travail par
conversation — à ne pas ouvrir sans écart 4.

✅ **Refermé le 2026-10-28 (`61e3e947`)** — chantier 1 du §9, état en tête de ce chantier. Les
lignes citées ci-dessus sont celles du 19/09 : l'injection vit aujourd'hui dans la boucle de
`run_assistant_turn`, après l'étape diffusée.

### Écart 3 — Pas de sous-agents : 71 outils dans un seul contexte

> 🔄 **2026-10-29 — sous-agents en lecture seule LIVRÉS** (§7.4 étapes 0 à 5 : `delegate`,
> couloirs par serveur, council, « Auto » au cran Qualité). Reste : la présélection d'outils par
> requête (ci-dessous) et l'approbation avant d'ouvrir l'écriture à un sous-agent (chantier 2).
> Les chiffres ci-dessous sont ceux du 19/09 — 90 outils au 2026-10-28 (§9). *(Ajouté le 2026-10-31.)*

**Mesuré** : 0 occurrence de la notion dans nos documents ; 71 outils exposés au même prompt.
Les harnais de l'état de l'art tiennent entre 4 et 37 outils et **isolent** dès que ça dépasse.

**La forme WAMA de cette idée existe déjà à moitié** : le **domaine** est choisi par l'assistant
(`assistant_skills.py`), et les skills sont chargés par `charger_competence`. Un « sous-agent »
chez nous ne serait pas une équipe d'agents mais **une délégation par domaine, avec sa propre
fenêtre et son propre sous-ensemble d'outils** — ce qui répond aussi à écart 2 (un outil coûteux rend un
résumé au lieu de son JSON). ⚠ Et ça n'exige **pas** LangGraph : la boucle existante suffit.

**Une marche plus basse, avant le sous-agent** (relevé le 2026-09-30, veille AnythingLLM —
`ROADMAP §16.2`) : **présélectionner les outils par requête** au lieu d'annoncer les 71. L'éditeur
annonce jusqu'à −80 % de jetons — chiffre **d'éditeur, non mesuré**. Chez nous les pièces existent :
`TOOL_REGISTRY` (les descriptions), `bge-m3` et le rappel hybride de `wama/common/memory/` (le
classement). ⚠ Le risque est l'inverse du gain : un outil écarté à tort est un outil que le modèle
**ne peut plus appeler** — donc un domaine forcé (celui choisi par `assistant_skills.py`) plutôt
qu'une similarité seule, et une mesure (tours où l'outil utile manquait) avant toute bascule.

### Écart 4 — ~~L'historique diverge par surface~~ **REFERMÉ, et il l'était déjà quand je l'ai écrit**

> ⚠⚠ **Corrigé le 2026-09-20. C'est une erreur de méthode, pas un détail** : le 19/09 j'ai écrit
> « web = `localStorage`, API = fourni par le client, Discord = base » en **citant la table §A de
> `WAMA_LLM.md` (datée du 15/09)** au lieu d'ouvrir le code. La règle du dépôt dit exactement
> l'inverse — *un constat de la doc qui contredit le code a tort par défaut*. Deuxième fois dans
> la même passe qu'une source datée me fait écrire un constat faux (l'autre : `wire_api`).

**Mesuré le 2026-09-20 — les trois surfaces partagent déjà le même store serveur :**

| surface | appel | ligne |
|---|---|---|
| web | `conversation_turn(user, message, surface='web', …)` | `wama/views.py:326` (flux : `:562`) |
| API v1 | `conversation_turn(request.user, message, surface='api', …)` | `wama/api/v1/views.py:133` |
| canaux (Discord) | `conversation_turn(user, invite, surface=msg.channel, …)` | `wama/gateway/core.py:245` |

*(Lignes remesurées le 2026-10-31 ; le 20/09 : `views.py:166`, `api/v1/views.py:132`, `gateway/core.py:208`.)*

Et l'historique navigateur est **mort et nettoyé**, pas seulement inutilisé :
`home.html:101-102` — *« localStorage n'a plus de lecteur — elle est effacée »* + un
`removeItem` de l'ancienne clé. ~~Ce qui reste en `localStorage` est le **seul réglage de voix**
(`:107,188`), qui est bien une préférence propre au navigateur.~~ *(Corrigé le 2026-10-31,
mesuré : plus rien en `localStorage` — la voix est une préférence DURABLE depuis le 2026-09-22,
`assistant/params.py` `voice`, et son ancienne clé est effacée elle aussi, `home.html:58-61` ;
l'historique, `home.html:51-54`.)*

**Reste, et c'est tout** : MCP n'a pas d'historique — mais MCP **n'exécute pas de tour
d'assistant** (il expose des outils, `mcp_server.py:213,221`), donc ce n'est pas une divergence,
c'est une absence d'objet. **Cet écart est refermé** ; le chantier `ROADMAP §8d Phase 3` garde les
autres divergences de la table §A (choix du modèle, fichiers, commandes, voix), pas celle-ci.

⭐ *Ce que ça dit des deux analyses externes : leur premier grief était le plus juste sur le
principe et le plus périmé sur les faits. Une analyse qui lit nos docs sans lire notre code hérite
de nos propres retards de doc.*

### Écart 5 — Deux tables de fournisseurs coexistent

> ✅ **Refermé le 2026-10-11** (chantier 5 du §9, `REMOVAL_LEDGER` R113) — les lignes ci-dessous
> sont celles du 19/09. `CLOUD_DEFAULT_MODELS` et `OPENAI_COMPATIBLE_PROVIDERS` n'existent plus
> dans `wama/` ; `llm_utils.declared_llm_source` / `openai_compatible_source` /
> `default_cloud_model` (`llm_utils.py:324-360`) les dérivent du registre. *(Ajouté le 2026-10-31.)*

**Mesuré** : `external_sources` déclare 3 fournisseurs LLM avec leur `protocol` ;
`CLOUD_DEFAULT_MODELS` en liste **9**, dont **8 n'ont aucune entrée au registre**
(`llm_utils.py:256-266`). Conséquence déjà nommée ailleurs : *un fournisseur sans source déclarée
(`openai`, `mistral`…) n'a ni garde ni clé personnelle, atteignable par l'API v1 et un POST forgé*
(`WAMA_LLM.md:782`). Et `OPENAI_COMPATIBLE_PROVIDERS` est une **dérivation pure** de
`protocol == 'openai'` — exactement le geste fait le 2026-09-19 sur les doublons de format
(`10485654`).

**Les deux tables ne se contredisent pas ; c'est leur COEXISTENCE qui est le défaut.**
Seul apport net de l'état de l'art ici : **délai et reprises déclarés par fournisseur** (un modèle
local et une API souveraine n'ont pas le même profil ; aujourd'hui les deux ont 180 s).
⚠ Et un fait qui invalide une recommandation reçue : chez Codex, `wire_api` **n'a plus qu'une seule
valeur** (`responses`) — le « `chat` ou `responses` » qu'on nous citait est périmé.

### Écart 6 — Aucune trace exploitable de ce que l'assistant a fait

**Mesuré (corrigé le 2026-09-20)** : `tool_steps` **est** persisté par tour, et sur les trois
surfaces depuis que toutes passent par `conversation_turn` (cf. écart 4) — `common/models.py:2062`,
écriture `conversation_store.py:92` *(lignes remesurées le 2026-10-31)*. **La matière première existe donc déjà.** Ce qui manque n'est
pas l'écriture, c'est **tout ce qui en ferait une mesure** : le pas de temps (aucune durée par
appel d'outil), le verdict (aucun champ ne dit si l'appel a abouti — l'échec est **dans le corps** du résultat,
donc illisible sans réinterpréter chaque outil : `assistant_engine.py:727`), et le
lecteur (aucune vue, aucun agrégat, aucun test). *Un journal qu'on n'interroge pas n'est pas une
trace — c'est un dépôt.*

**⭐ C'est le même trou que celui identifié en juillet sur l'auto-amélioration** — la brique
`RunOutcome` / `ResultFeedback`, dont il était déjà écrit que *« toutes les boucles
d'auto-amélioration visées sont bloquées sur son absence, et aucun framework ne récupérera le
signal rétroactivement »*. **La question « comment WAMA s'auto-améliore » et la question « quel
harnais nous manque » ont donc la même réponse, et elle n'est ni chez Hermes ni chez deepagents :
c'est une trace de résultats que nous seuls pouvons écrire.** Le motif à copier est celui
d'OpenHands (action → observation comme **format d'exécution**, pas comme journal) et du traçage du
SDK d'OpenAI (primitive, pas greffon).

### Écart 7 — Rien n'est annulable

Ni point de reprise (Cursor en crée un à chaque application de modifications), ni voyage dans le
temps (LangGraph), ni commit par changement (Aider). Chez nous, une suppression par l'assistant est
définitive. **Couplé à écart 1** : tant qu'il n'y a pas d'approbation, l'absence d'annulation est un
risque ; avec l'approbation, ça redevient un confort.

### Écart 8 — Aucun retour en direct

> ✅ **Refermé pour le web — 2026-09-26 (local) / 2026-10-04 (distant déclaré)** : flux SSE des
> fragments ET des étapes (`views.py:513` `ai_chat_stream`, `StreamingHttpResponse` en
> `text/event-stream` `:586` ; chaque étape publiée dès qu'elle est jouée,
> `on_event({'type': 'step', …})` `assistant_engine.py:2639` ; chemin distant par
> `chat_with_source(on_delta=…)` `:871`) — `WAMA_LLM.md` §1bis leviers 5 et ③. Reste : l'abonnement
> Claude Code (synchrone), l'API v1 et Discord (sans écouteur), et les étapes des sous-agents à
> l'écran (§7.4 étape 4). Le paragraphe ci-dessous est l'état du 19/09 ; « 5 tours » vaut **8**
> depuis le 2026-10-05 (`MAX_TOOL_ITERATIONS`, `:1365`). *(Ajouté le 2026-10-31.)*

**Mesuré** : aucune réponse en flux côté assistant (aucun `StreamingHttpResponse` ni
`text/event-stream` dans `wama/` hors la sonde MCP) ; les étapes d'outils sont affichées **après**
le tour (`home.html`, alors). Avec un modèle local et jusqu'à 5 tours d'outils, l'utilisateur
attend sans rien voir. Tous les harnais de la carte streament tokens **et** étapes.
C'est l'écart le moins profond et le plus visible.

### Écart 9 — Aucun cache de prompt

**Mesuré** : 0 occurrence de `cache_control`. Le prompt système (71 descriptions d'outils +
contexte + skills) repart entier à chaque tour, y compris sur les chemins facturés.
⚠ À ne pas confondre avec le cache du modèle local (`keep_alive`), qui est autre chose.

### Écart 10 — Le serveur MCP n'expose que des outils

**Mesuré** : `list_tools` / `call_tool` seulement (`mcp_server.py:213,221`, remesuré le 2026-10-31). La spécification
2026-07-28 prévoit aussi `resources` et `prompts` côté serveur. Nos **15 registres** et nos docs
(`docs_catalog`) sont exactement ce qu'on appelle des *resources* : un client tiers pourrait les
lire sans qu'on écrive un outil par registre. ⚠ En revanche **`sampling` est déprécié** depuis
cette même version : ne rien bâtir dessus.

---

## 6. Ce qu'on ne reprend PAS — et pourquoi ce sont des réponses, pas des trous

> *Une frontière VOULUE se lit comme une réponse, jamais comme un trou à combler* (`AGENTS.md`).
> Les décisions ci-dessous sont **citées**, pas recopiées : leur domicile reste indiqué.

| ce qu'on ne prend pas | pourquoi | domicile de la décision |
|---|---|---|
| **un runtime d'agent concurrent** (Hermes, deepagents/LangGraph, CrewAI) | WAMA a déjà Django + Celery + `resource_governor` comme domicile **unique** du GPU. Un second ordonnanceur lançant de la charge à côté du gouverneur est un corps étranger | §7.1 ; `ROADMAP §16` |
| **le bac à sable OS** (Seatbelt, landlock, seccomp) | il isole l'exécution de **code arbitraire** sur un poste de développeur. WAMA n'exécute pas de code utilisateur : ses outils sont des verbes métier fermés (§4, axe 7) | ce document |
| **la mutation à chaud** (Cordis/dsh) | WAMA a **choisi de ne pas avoir** ce problème : son déterminisme vient du refus de la mutation runtime | §7.2 |
| **le registre éphémère reconstruit au démarrage** (Hermes) | viole la propriété de sûreté de nos manifestes (rien ne lit le manifeste en direct ; l'ingest est le seul pont) | §7.1, dernier bloc |
| **`sampling` MCP** | **déprécié** au 2026-07-28 (SEP-2577) | §3.4 |
| **l'index vectoriel du code** (Cursor) | nos registres **déclarent** ce que WAMA sait nommer ; un index deviné à côté d'un index déclaré, c'est deux vérités | §4, axe 9 |
| **le domaine d'usage** (agent de code) | Codex, Cursor, Aider, Cline, OpenHands résolvent « éditer un dépôt ». WAMA résout « piloter des apps média/IA pour un labo ». Les axes se transposent, **les gestes non** | ce document |

---

## 7. Évaluations consignées

### 7.1 Hermes Agent (Nous Research) — évaluation + décision (2026-07-29)

*(intitulé d'origine de `ROADMAP §16.7`, repris tel quel ; seule la ligne de titre est restée
là-bas pour porter le renvoi — le corps ci-dessous est celui de la roadmap, inchangé.)*

> **Déplacement du 2026-09-19** (décision de Fabien : *« déplacer mot pour mot + pointeur »*).
> Le texte ci-dessous est **inchangé** — aucune reformulation n'a été faite au passage, exactement
> comme lors du déplacement des ex-§2/§7 de `PROFILES_PERMISSIONS` vers `WAMA_COLLABORATION`.
> `ROADMAP §16.7` porte désormais un renvoi vers ici.
>
> ⚠ **Résidu signalé, pas découpé** : environ **60 lignes** de ce bloc (« Manifeste ≠ registre »,
> « Registres — état réel », la couche capacités des librairies, « Boucle ») ne parlent **pas
> d'Hermes** — c'est l'état du chantier registres/manifestes de WAMA, qui appartient à la ROADMAP.
> Les découper à la main aurait été **réécrire un déplacement**. Elles voyagent donc telles quelles
> et **doivent être re-domiciliées** à la prochaine passe (§9, décision 6). *Signalé plutôt que corrigé en
> silence : un déplacement qui trie n'est plus un déplacement.*

**Existence vérifiée** (recherche web) : MIT, sorti fév. 2026, ~46k stars, v0.18.2 en juillet.
Runtime d'agent auto-hébergé, sans télémétrie, mémoire persistante inter-sessions, **skills générés
depuis l'expérience** dans `~/.hermes/skills/`, plugins découverts via `entry_points`/`~/.hermes/plugins/`,
LLM-agnostique (tout endpoint compatible OpenAI). Le « MCP natif » annoncé par certaines sources
**n'a pas pu être confirmé** — à vérifier avant de s'appuyer dessus.

**Ce qui est retenu / ce qui est écarté** — il faut séparer deux objets :

| Couche Hermes | Verdict | Pourquoi |
|---|---|---|
| **Runtime** (boucle, backends d'exécution Docker/SSH/Modal, ~20 passerelles de messagerie) | **ÉCARTÉ en prod** | WAMA a déjà Django+Celery+`resource_governor` (domicile UNIQUE GPU/CPU/RAM). Un 2e ordonnanceur lançant de la charge GPU à côté du gouverneur = corps étranger (cf. 4 kernel panics WSL2 du 29/07). Les passerelles de messagerie sont hors sujet. |
| **Mémoire procédurale** (distiller une tâche résolue en skill réutilisable) | **IDÉE RETENUE — et LIVRÉE** | C'est le seul apport réel. ⚠ **Deux affirmations de cette ligne sont périmées, corrigées le 2026-09-09.** (1) « il manque l'écrivain » : l'écrivain EXISTE, c'est le skill `/skill-forge`. (2) « `common/prompt_skills/` est déjà le format de stockage » : **non** — il écrit dans `.claude/skills/` (dossier + fichier SKILL.md à frontmatter), et c'est le bon domicile, car une consigne de dev est **choisie par un agent d'après sa description**, là où `prompt_skills/` est résolu par le CODE pour un modèle qui ne sait pas choisir (`WAMA_LLM §0bis 🔒`). ⚠⚠ (3) **« Ce qui manque est le DÉCLENCHEUR » — écrit le matin du 2026-09-09, corrigé le soir même : c'était imprécis.** Le déclencheur EXISTE : `/cloture` déroule `/skill-forge` (« distiller à la clôture est LE moment-écrivain »). Le défaut réel est qu'une étape de rituel dépend de la DILIGENCE — et il est mesuré dans le dépôt : `suivi/journal/2026-09.md` note « `/skill-forge` NON déroulé (clôture tardive) ». D'où **`manage.py check_skills`** (2026-09-09), même médecine que `check_docs` : candidats `n=1` et leur âge (§3/§4), déclencheur absent d'une `description` (§5.2), frontmatter incomplet. ⚠ Il ne mesure PAS « ce geste s'est répété » : cette inférence exige une trace des gestes de DEV que le dépôt n'a pas (`/skill-forge §4` — « l'équivalent `RunOutcome` du runtime n'existe pas encore »). **C'est LÀ, et seulement là, que se joue le reste de l'auto-amélioration de Hermes.** |

**Point LiteLLM** — LiteLLM est documenté comme provider de référence côté Hermes (proxy
OpenAI-compatible, ~100 fournisseurs, load balancing, fallback, contrôle budgétaire). Câblage :

```yaml
model:
  default: <nom-du-modele>
  provider: custom
  base_url: http://localhost:4000/v1
  api_key: <clé-ou-vide-en-local>
```
Bascule en cours de session à 3 niveaux : `/model custom:local:qwen-2.5`,
`/model custom:work:llama3-70b` → le routage LiteLLM local+cloud existant (§8d) reste inchangé, on
change juste de modèle selon la tâche.

⚠ **DEUX RÉSERVES — ne pas répéter la formule « un seul catalogue à maintenir », elle est fausse
aujourd'hui :**
1. **Bug ouvert sur ce couplage précis** : Hermes + endpoint OpenAI-compatible custom via LiteLLM sur
   `localhost:4000` ⇒ **les requêtes du gateway n'atteignent pas l'endpoint**. Reproductible par
   config CLI, fichier de config, ou `HERMES_INFERENCE_PROVIDER=custom`. Signalé sur v2026.4.3
   (peut-être corrigé sur `main`). Le chemin de code affecté semble être le **gateway
   (mode messagerie/API)** — **pas** le mode **CLI/TUI**. ⇒ **tester en TUI d'abord**, gateway
   seulement après vérification.
2. **Pas d'auto-découverte** : le sélecteur `/model` n'affiche que les modèles **listés manuellement**
   dans le `config.yaml` d'Hermes. Ajouter/retirer un modèle côté LiteLLM ⇒ **mise à jour manuelle**
   de la config Hermes. L'objection « énième config modèles à tenir à jour » n'est donc **PAS levée** —
   elle est seulement *réductible*, en générant ce `config.yaml` depuis le catalogue `AIModel`.

**Découverte de plugins Hermes — 4 sources** (vérifié sur la doc du dépôt, 2026-07-30) : **bundled**,
`~/.hermes/plugins/` (user), `.hermes/plugins/` (projet), et les **`entry_points` pip**. C'est la 3e qui est le vrai point d'accroche : le registre WAMA peut
**piloter la génération des `entry_points` exposés à Hermes**, avec correspondance directe
`fonctions_exposées` → outils découverts par Hermes. (Il ne s'agit donc pas d'un symlink de
manifestes mais d'une génération de points d'entrée.)

**Débat capacités** (recadrage utilisateur, retenu) : la philosophie WAMA **est** l'agrégation de
capacités, et le mécanisme de plugins d'Hermes relève de la même logique — l'objection initiale
« corps étranger » ne vaut que pour le runtime, pas pour l'agrégation. **Convergence** : le registre
WAMA reste **source unique** ; les manifestes de plugins Hermes sont **générés depuis lui**, jamais
saisis en double. Deux consommateurs (UI WAMA + Hermes), un seul inventaire.

**Manifeste ≠ registre — articulation WAMA** (corrige une inversion commise en séance) : le
**manifeste est le point d'entrée** de toute nouvelle capacité (1 manifeste = 1 unité : une lib, un
modèle, une app) ; les **registres** (`model_manager`, `app_registry`, `TOOL_REGISTRY`) maintiennent
la connaissance en base et servent les pages de gestion. Les deux coexistent — le kind ne remplace
pas le registre, il en décrit l'unité. ~~Il manque donc **les deux** côté librairies~~ **FAIT
(2026-08)** : le registre `common.models.Library` (né de la projection `write_back_library`,
migration 0004) ET le kind `library` existent (1er lien transcriber→faster-whisper).

**Registres — état réel (mis à jour 2026-08-11, deux « fonctions » à NE PAS confondre)** :
modèles (`AIModel`/`model_registry.py`) ✅ · apps (`app_registry.py`/`APP_CATALOG`) ✅ ·
**outils assistant** (`TOOL_REGISTRY`/`tool_api.py` — surface de PILOTAGE des apps, facette F6) ✅ ·
**fonctions DATA** (fonctions-cartes appliquées aux données, ex. cam_analyzer :
`common/catalog/function_catalog.py::FUNCTION_CATALOG` + `UserFunction` DB scopée — kind `function`
les EXTRAIT, page `/model-manager/functions/`) ✅ ·
bibliothèques (`common.models.Library` + kind `library`) ✅.
~~⚠ Trou write-back côté fonctions data~~ **FERMÉ (2026-08-11 soir)** : `write_back_function`
projette un manifeste `function` `binding=user` vers `UserFunction` (idempotent, owner résolu,
tag `_manifest-gen` bornant la révocation — une fonction autorée en UI n'est jamais retirée) ;
les fonctions `pure`/`app` du catalogue code restent du code-gen.
~~Ce qui manquait côté librairies : la PAGE~~ **PAGE LIVRÉE (2026-08-11 soir, signalée le
matin)** : `/model-manager/libraries/` (patron `function_catalog` — cards du registre +
installation MESURÉE live `importlib.metadata`, dérive vs `pip_spec` signalée, `is_allowed`
lisible) + entrée « Librairies » au menu utilisateur. La page LIT le registre ; `is_allowed`
se décide dans l'admin (allowlist hors write-back, verrou n°2 Hermes) ; le bouton
d'installation viendra avec le provisionneur (plan → validation humaine →
`apply_patches.py` en post-étape).

Besoin réel : savoir **quelle app dépend de quelle librairie** (`opencv`, `ffmpeg-python`…), ce qui
casse si on met à jour, et **quel environnement a quelle version** (dev/prod, machines différentes —
un `pip freeze` ne répond qu'à la 3e question, sur une seule machine).

**Deux couches à ne pas confondre :**

| Couche | Contenu | Maintenance |
|---|---|---|
| **1. Inventaire technique** | version installée par environnement, dérive entre machines | **AUTOMATISABLE** — `importlib.metadata.distributions()` + cron de détection de dérive |
| **2. Couche capacités** | à quoi sert la lib, qui en dépend, ce qu'elle expose | **MANUELLE — c'est celle qui a de la valeur** |

Schéma d'entrée (couche 2) :
```yaml
- nom: opencv-python
  version_min: "4.9"
  catégorie: vision
  apps_dépendantes: [cam_analyzer, anonymizer, avatarizer]
  fonctions_exposées: [lecture_video, détection_contours]
  criticité: haute
  dernier_audit: 2026-07-29
  licence: Apache-2.0        # ex. pandas → BSD-3 ; utile pour un labo public
```

Justification WAMA-spécifique en plus de « qui dépend de quoi » : les champs `version_min` +
`criticité` + un patch associé serviraient directement `patches/apply_patches.py` (patches venv
perdus silencieusement au `pip install --upgrade`), les pins connus (`setuptools<81`, torchcodec
cassé, xformers/torch 2.9) et la charpente de tests nocturnes.

**Boucle** : c'est le manifeste — pas Hermes — qui est la source. Une fois `apps_dépendantes` et
`fonctions_exposées` remplis, ils alimentent à la fois l'UI WAMA et la génération des `entry_points`
consommés par Hermes. Sans eux, un agent qui « auto-maintient les libs » travaille à l'aveugle.

#### Confrontation Hermes ↔ WAMA (vérifiée sur code + doc du dépôt, 2026-07-30)

**Convergence de formalisme** : Hermes impose lui aussi un **manifeste par plugin** (YAML, « Step 2:
Write the manifest », « Manifest declares what the plugin is ») avec un champ **`kind`** discriminant
(`kind: platform` pour un adaptateur de gateway ; `kind: exclusive` auto-détecté pour un fournisseur
de mémoire, routé via `memory.provider` au lieu de `plugins.enabled`). Deux équipes ont convergé vers
l'union discriminée. Découverte par **scan** des 4 sources, registre peuplé à l'exécution par
`ctx.register_tool()` (collisions refusées sauf `override=True`).

**Renversement source/dérivé — le point structurant :**

| | Source de vérité | Dérivé |
|---|---|---|
| **WAMA** | le **manifeste** (cible architecturale) ; **en pratique le registre** pour 5 kinds/6 | manifeste via `extract` |
| **Hermes** | le **manifeste** (fichier disque) | le **registre**, reconstruit par scan à chaque démarrage |

⚠ **État réel de la projection WAMA (vérifié dans `builtin/*.py`, pas seulement dans la doc)** :
`app` = seul kind avec `project`/`un_project` ; `function` a `project=None` ; `model`, `pipeline`,
`project`, `dataset` n'ont **aucune** projection. Soit **1 kind sur 6**, et côté `app` une seule
facette (`access` → `AppAccessPolicy`) en **dry-run par défaut** (`apply=False`). Autrement dit : le
formalisme, l'enveloppe et l'ingest sont là, **c'est la projection qui manque** — un manifeste de
modèle ne crée aujourd'hui aucun `AIModel`.

**Pourquoi c'est plus dur chez nous que chez eux** : le registre d'Hermes est **éphémère** (rebâti par
scan au démarrage) ⇒ rien à écrire en retour, ni idempotence ni réversibilité à garantir. Nos
registres sont des modèles Django **persistés et vivants** qui servent les pages de gestion ⇒ la
projection doit être idempotente **et** réversible. **Notre difficulté est la contrepartie de notre
persistance**, pas un retard de travail.

**Modèles — Hermes ne le fait PAS.** Son plugin modèle est `register_provider(ProviderProfile(...))`
(+ `auth_type`) : il ajoute un **fournisseur**, pas un catalogue ; et `/model` n'affiche que ce qui est
écrit à la main dans son `config.yaml`. ⇒ **`AIModel`/`model_registry.py` est en AVANCE sur Hermes.**
Ne pas aller y chercher une solution qui n'existe pas.

**Librairies — Hermes le fait réellement**, via `tools.lazy_deps.ensure(...)` (install à la première
utilisation), avec **4 verrous superposés à transposer** :
1. **Kill switch global** `security.allow_lazy_installs: false` ⇒ `FeatureUnavailable` + indice de
   remédiation, et le plugin doit **se dégrader proprement** (erreur retournée, pas de crash de la
   boucle d'outils) ;
2. **Allowlist `LAZY_DEPS` en dur dans l'arbre** — motif cité : *« prevents a malicious config from
   coaxing Hermes into installing arbitrary packages — only specs Hermes itself ships are eligible »*
   (la config utilisateur ne peut pas élargir le périmètre) ;
3. **PyPI par nom uniquement** — ni `--index-url`, ni `git+https://`, ni `file:` ;
   *(transposé ainsi chez WAMA le 2026-08-31 ; ASSOUPLI le 2026-12-08 par décision de Fabien : une
   ORIGINE FIGÉE se DÉCLARE au manifeste de la librairie — dépôt GitHub à un commit, roue d'une
   version GitHub à son empreinte, index d'une source déclarée —, jamais une adresse libre :
   `install.origin`, `model_installer.library_origin_error`, `AGENTS.md` § VÉRIFIER LA ROUTE.)*
4. **Pin PEP 440 dans l'entrée d'allowlist** (`"my-sdk>=1.2,<2"`).
Les plugins **tiers** sont volontairement **exclus** de l'auto-install (extras
`[project.optional-dependencies]`) ; le lazy-install ne sert qu'aux plugins *bundled*.

⚠ **Transposer les VERROUS, pas le CYCLE DE VIE.** Hermes installe *à la première utilisation*,
capacité jetable, optimisé pour « ne jamais être bloqué par une dépendance manquante » — modèle
d'assistant personnel. WAMA est un **outil de labo** : l'ingestion est **progressive et cumulative**,
une capacité ingérée **reste intégrée**. On n'installe/désinstalle pas au fil de l'eau. Le moment de
l'installation est donc **l'ingestion du manifeste** (une fois, sous validation), pas l'appel d'outil.
Raison de fond : **reproductibilité scientifique** — un résultat de recherche doit rester
re-productible des mois plus tard, ce qu'un parc de dépendances volatil rend impossible. C'est ce qui
justifie `version_min`, les pins et `dernier_audit` : traçabilité de l'état d'environnement, pas
seulement hygiène.

**Trois protections supplémentaires à voler** : (a) **`requires_env`** dans le manifeste — conditionne
le chargement à des variables d'env, **demandées interactivement** à l'installation et écrites dans
`.env`, avec description + URL d'inscription (utile vu l'externalisation des secrets) ; (b)
**`pre_tool_call`** peut retourner `{"action": "block"}` (veto) ou `{"action": "approve"}` (**escalade
vers validation humaine**) = notre doctrine « l'agent propose, l'humain valide » câblée dans le
runtime ; (c) **aucune porte dérobée** — `ctx.dispatch_tool()` passe par *« the normal approval,
redaction, and budget pipelines — not a shortcut around them »* ⇒ toute capacité ajoutée par
manifeste doit passer par le `resource_governor` et le chemin de permission normal, sans exception
privilégiée.

**Recommandation — `library` = kind PILOTE du manifeste-first**, parce qu'il n'a **aucun registre
hérité à réconcilier** : son registre naîtrait *de* la projection au lieu de la précéder. C'est un
terrain vierge pour prouver la chaîne manifeste → ingest → registre → capacité → studio, avant
d'attaquer la projection des 5 kinds hérités.

⚠ **NE PAS importer le régime Hermes ici** — le registre éphémère « recalculé à la lecture » viole la
**propriété de sûreté `WAMA_MANIFEST_SPEC.md` §2.1** (*rien ne lit le manifeste en direct ; ingest =
seul pont gaté ; état committé = les registres ; un manifeste corrompu ou supprimé ne corrompt pas
l'aval*). Hermes peut se le permettre parce qu'un plugin absent ne casse qu'une capacité optionnelle ;
chez nous un registre volatil casserait les pages de gestion. ⇒ `library` obtient un **vrai registre
persisté, écrit par l'ingest** comme les autres kinds. L'avantage du terrain vierge subsiste (rien à
rattraper), la garantie de sûreté aussi.

⚠ Non vérifié : nom de fichier exact et liste complète des champs du manifeste de plugin Hermes, et
nom du groupe d'`entry_points` (le site coupe la connexion ; lu via le dépôt uniquement).

### 7.2 DeepSeek Harness (`dsh`) / noyau Cordis — première consignation dans le dépôt

> ⚠ **Cette évaluation datait du 2026-08-20 et n'avait JAMAIS été écrite dans le dépôt** : elle ne
> vivait que dans la mémoire d'agent. Elle est consignée ici telle qu'elle a été décidée, avec sa
> date d'origine. *Une décision hors du dépôt se re-prend de zéro à la session suivante.*

**Contexte** : analyse demandée par Fabien sur DeepSeek Harness et son noyau **Cordis**, avec un
avis critique sur ce qu'il y aurait à en prendre.

**Décision (2026-08-20) : ne rien intégrer.** La raison de fond est plus nette que
« pile incompatible » : dsh résout la **modification à chaud d'un process vivant** (plugins montés
et démontés en session), problème que **WAMA a choisi de ne pas avoir** — son déterminisme vient du
refus de la mutation runtime.

**À savoir si le sujet revient :**

- Cordis n'est **pas nouveau** : c'est le noyau de Koishi, ~4 ans, 4000+ plugins. Le papier
  (PKU + DeepSeek-AI) formalise **après coup** un noyau éprouvé — ce n'est pas de la spéculation
  d'architecte, et c'est ce qui le rendait digne d'examen.
- Sa garantie a une **limite structurelle** : il ne peut rien prouver sur les effets **non
  enregistrés** auprès de son contexte. Une garantie « par construction » qui dépend de la rigueur
  de l'auteur du plugin est une **convention outillée**, pas une garantie.
- WAMA tient déjà l'équivalent des **effets réversibles** au niveau manifeste :
  `write_back` / `un_write_back` sur `ManifestKind`.

**La seule chose reprise — et elle était DÉJÀ prescrite en interne** : remplacer une cascade
`if type === …` par un **registre keyé**. Appliqué le 2026-08-20 à `wama-params.js` (7 renderers +
`registerRenderer`, A/B du HTML identique octet par octet). ⚠ Ce n'était **pas** un emprunt : la
condition était écrite dans `wama/common/mecanismes.py` — *« `audio_player` deviendra un rendu le
jour où l'aiguillage par mime de `renderInlinePreview` sera un registre et non une cascade de
`if` »*. **Cible suivante encore ouverte** : cette cascade mime, présente en **deux exemplaires**
(`wama-inspector.js` et `media-preview.js`).

**⭐ La règle durable qui en sort — elle vaut pour TOUTE cette cartographie** :

> garder les **coutures à la frontière** — backends de modèles, fournisseurs LLM, renderers d'UI,
> moteurs 3D. Tout ce qui bouge vite doit être un **provider remplaçable**, jamais quelque chose
> qu'on réécrit. **Le jour où un harnais d'agent devient incontournable, on le branche comme
> provider ; on ne migre pas WAMA dessus.**

### 7.3 Ce qui n'est PAS un harnais et reste ailleurs

- **Twenty** (CRM métadonnée-driven) → `ROADMAP §16.8`. C'est une confrontation de **formalisme**
  (manifeste, objets, permissions), pas de harnais.
- **LiteLLM, pgvector, Headroom, Presidio, Docling, Langfuse, LocalAI, Bifrost…** → `ROADMAP §16.2`.
  Ce sont des **composants**. ⚠ Deux d'entre eux touchent quand même des axes d'ici : **Langfuse**
  (observabilité, écart 6) et **Headroom** (compression, écart 2, aujourd'hui réservé au dev) — les citer
  depuis écart 6/écart 9 le moment venu, ne pas les rapatrier.
- **AnythingLLM** (2026-09-30) → `ROADMAP §16.2` : un produit chat + RAG, rejeté comme LibreChat ;
  son seul apport d'ici est la présélection d'outils (écart 3).
- **llmfit**, **YuE2 / ACE-Step** → `ROADMAP §16.2` également, mais ce sont respectivement un
  outil de mesure et un **modèle** : ils n'ont rien à faire dans une cartographie de harnais.
  *(Leur présence en §16.2 est le signe que cette section est devenue un fourre-tout ; ce n'est pas
  à ce document de le corriger.)*

### 7.4 Codex et OpenCode lus dans leur code, et le plan multi-agents (2026-10-28)

> **Pourquoi ce bloc.** Le 28/10, Fabien a lancé depuis l'assistant cinq tâches de recherche
> (12,95 $) pour préparer les sous-agents, puis le council. Leurs rapports vivent dans
> `logs/dev_jobs/20261028-*.log`, que **`.gitignore:15` exclut du dépôt** : ce bloc en est la
> seule trace versionnée. Chaque ancrage WAMA a été relu dans le code le jour même ; ce qui est
> marqué *non vérifié* ne l'a pas été dans le dépôt tiers.

**Lu dans le code** : `openai/codex` (`main`, `core/src/session/turn.rs`, `tools/parallel.rs`,
`tools/orchestrator.rs`, `context_manager/history.rs`, `handlers/multi_agents/*`,
`handlers/tool_search.rs`, `models.json`) et `anomalyco/opencode` (commit `d1bd20f`, v2.2.0,
`packages/core/src/`). **Pas lus dans leur code** : Hermes, deepagents, DeepSeek/Cordis — leurs
colonnes restent celles de §3 et §7.1/§7.2. Cordis n'est pas à creuser : ni délégation, ni bornage
(§7.2), et l'étape 0 n'en dépend pas.

| question | Codex | OpenCode | retenu pour WAMA |
|---|---|---|---|
| **fin de boucle** | aucun plafond de tours ; bornée par les jetons (compaction en cours de tour) | aucun plafond par défaut (`steps` par agent) ; à la limite, dernier tour **sans outil mais avec la liste d'outils** (le cache du fournisseur sert encore) | garder un plafond (petits modèles locaux, pas de compaction) : 8 pour le parent, moins pour un sous-agent, même dernier appel sans outil (`_TOOL_LIMIT_PROMPT`). ⏳ garder `native_kwargs` au dernier appel, comme OpenCode |
| **bornage** | à l'écriture dans l'historique ; budget **par modèle** au catalogue (10 000 jetons, +20 % JSON) ; en-tête « taille d'origine » ; coupe **au milieu** ; l'intégral reste dans le journal | à la source : 2 000 lignes / 50 Kio, l'intégral écrit dans un fichier relu par `read`/`grep` | ✅ fait (§9 chantier 1) : en-tête, début + fin, intégral dans `tool_steps`. ✗ pas de fichier : notre modèle n'a pas d'outil de lecture de fichier, et l'intégral est déjà en base |
| **sous-agent** | un outil (`spawn_agent`, `wait`) ; contexte **neuf** par défaut (`fork_context=false`) ; hérite fournisseur, approbation, bac à sable ; profondeur bornée (« Agent depth limit reached. Solve the task yourself. ») | outil `subagent` : **session enfant**, profondeur 1 par défaut, le parent ne reçoit que le **texte final** ; un agent interdit est **retiré de la description** de l'outil ; mode de fond annoncé à la fin, sans relance du parent | sous-agent = un tour de **notre** boucle, contexte neuf, outils restreints, mêmes droits que l'utilisateur, profondeur 1 fixée dans le code, retour borné. Le mode de fond existe déjà côté dev (`dev_run_role` → `job_follow_ups`) : ne pas en écrire un second |
| **approbation** | trois états hors de l'outil (`Skip` / `NeedsApproval` / `Forbidden`) ; un outil MCP marqué destructif demande toujours l'approbation ; la source de la décision est journalisée | règles `allow/ask/deny`, la dernière qui correspond l'emporte ; un `deny` passe avant les « toujours » enregistrés ; un refus **avec motif** est rendu au modèle, qui continue | la marque d'écriture **sur la fonction** (chantier 2), publiée aussi en annotation MCP (`readOnlyHint`/`destructiveHint`) — une déclaration, deux consommateurs. ⚠ `clear_my_queue(confirm=…)` n'est pas une approbation : c'est le modèle qui remplit l'argument. L'action en attente reste **dans le cache** (chantier 2), pas en base comme le suggérait la lecture d'OpenCode |
| **trop d'outils** | `tool_search` : outils différés, trouvés par le modèle (BM25) | « code mode » : ~2 000 jetons d'outils annoncés, le reste trouvé par `search()` | lève le risque de l'écart 3 (« un outil écarté à tort ne peut plus être appelé ») : c'est le **modèle** qui cherche. Piste après les sous-agents, à côté de `charger_competence`. ⚠ Mesuré le 28/10 : la liste d'outils fait **18 206 des 24 676** caractères fixes du prompt — c'est elle, le poste dominant |
| **trace** | `tool_result` avec durée et succès ; `tool_decision` avec sa source | événements typés, coût avec lectures/écritures de cache | chantier 3 : `ok`, `duration_ms`, plus tard `decision_source` ; l'usage d'un sous-agent s'ajoute à celui du parent |

**Ce que les deux disent de nos agents « en données ».** Ils existent déjà chez nous : les domaines
(`assistant_skills.DOMAINES`) et leurs skills de rôle (registre `skills`). Un sous-agent prendra un
domaine, **pas** un nouveau registre d'agents. Et le **council** a déjà son précédent :
`model_manager/services/prospect_agents.py`, un jury de N avis LLM **consolidé de façon
déterministe** (consensus, confiance moyenne, accord), sans juge LLM.

**À quoi ça doit servir (Fabien, 2026-10-29)** : au-delà de l'assistant de laboratoire, mener
plusieurs travaux pour une même demande (un audit, une recherche sur le web, un diagnostic, un plan
d'implémentation), et **réfléchir en profondeur à une question de recherche** — council compris —
jusqu'à la **bibliographie**. Ce que le code offre aujourd'hui à un sous-agent, mesuré le jour même :
`search_web` et `read_web_page` (lectures, donc permises), `search_docs`, `memory_recall`. ✅ *(relevé du
2026-12-26 : `search_publications` interroge les bases de publications depuis le 01/12 (`55e1bd89a`).)*
Il n'a
**aucune source savante** : ni OpenAlex, ni HAL, ni arXiv, ni Crossref (`model_publications.py` ne
fait que des liens). La bibliographie avancée est déjà une intention de `ROADMAP §21.5` (décision 5 :
la recherche, le dédoublonnage et les citations en **pipeline déclaré**) — l'outil de lecture d'une
source savante s'y rattachera, pas à côté. ⚠ Deux limites voulues : un sous-agent ne **lance** pas
de tâche applicative (écriture, approbation due, chantier 2) — le parent le fait ; et un **audit de
code** passe par les rôles de développement en tâche de fond (`dev_run_role`, suivi par
`job_follow_ups`), qu'un sous-agent ne reçoit pas.

**Le plan, dans l'ordre (décisions de Fabien du 28/10 en gras)** :

| étape | contenu | état |
|---|---|---|
| 0 | chantier 1 : borne **24 000** + bascule réévaluée dans la boucle | ✅ `61e3e947` |
| 0 bis | la **marque d'écriture seule**, sur la fonction (`tool_api.py`) : `@tool_effect(READ / WRITE / DESTROY)`, tout outil marqué (test), filet AST, publiée en annotation MCP ; `sub_agent_tools()` en DÉRIVE (lectures, moins `ask_claude_code`, `open_page`, `fold_side_panels`, chacun avec sa raison ; l'outil de délégation s'y ajoutera). ⚠ `look_at_image` n'est **pas** exclu : la raison avancée (« hors gouverneur ») vaut pour tout appel local de l'assistant (`measured_load`, `vision_probe.py:28`) | ✅ voir §9 chantier 2 |
| 1 | socle : `run_assistant_turn` gagne outils autorisés, nombre d'itérations, échéance, profondeur — **défauts qui laissent le comportement actuel inchangé** ; propagés au jumeau `_invented_turn` ; aucun outil `dev_*` ; exécution **synchrone et séquentielle** d'abord (le parent attend de toute façon ; un seul GPU ; broker `memory://` hors côté autorisé) | ✅ 2026-10-29 : `allowed_tools` (liste du prompt **et** déclaration native réduites — `build_tools_list(names)` coupe la liste déjà construite, sans recalcul ; un outil hors bornes est refusé **avant** `execute_tool`, le refus entre à la trace ; pas d'annonce des compétences sans `charger_competence`), `max_iterations`, `deadline` (horloge monotone, lue seulement si une échéance est posée ; passée, dernier appel sans outil avec `_DEADLINE_PROMPT`), `depth` (`MAX_AGENT_DEPTH = 1` ; au-delà de 0, les outils sont **ramenés** à `sub_agent_tools()` quoi que l'appelant demande — la lecture seule tient dans le moteur, pas chez l'appelant). Garde `tests_turn_bounds` (13 tests, 10 contre-épreuves rouges) |
| 2 | l'outil de délégation. ⚠ Tout ce qui entre dans `TOOL_REGISTRY` est aussi servi par MCP et `/api/v1/tools/` : l'appel doit être **impossible** hors d'un tour d'assistant — de préférence par construction (un verbe de la boucle, aiguillé par son nom comme les `dev_*`), sinon par une garde de contexte du tour | ✅ 2026-10-29 : `delegate(task, domain)` est un verbe de la boucle (`DELEGATE_TOOL`, hors `TOOL_REGISTRY` — garde `tests_delegation`), annoncé et accepté seulement si `run_assistant_turn(can_delegate=True)` et hors abonnement. Jamais à un sous-agent, **par construction** : ses outils sont des lectures du registre, où `delegate` n'est pas (une condition de profondeur écrite en plus s'est révélée MORTE à la contre-épreuve, et a été retirée). Le sous-agent (`_delegate`) : tour de la même boucle, contexte neuf, profondeur 1 donc lecture seule, `SUB_AGENT_MAX_ITERATIONS = 5`, échéance `SUB_AGENT_SECONDS = 300` bornée par celle du parent (des choix de départ, non mesurés), même fournisseur et même modèle, domaine du registre hors développement. Le parent ne lit que le **rapport** ; les étapes du sous-agent vont à la trace (`sub_agents`, depuis l'étape 2 bis), l'usage s'additionne. ⚠ Trou de l'étape 1 fermé au passage : sur l'**abonnement**, Claude Code tourne sa propre boucle avec tous les outils du compte par MCP (`_claude_code_call`) — un tour borné y aurait écrit ; il est désormais refusé avant tout appel |
| 2 bis | le **parallèle**, par serveur (décision de Fabien du 29/10, ci-dessous) : les sous-agents d'un même appel partent ensemble, chacun vers son serveur — le local et les clouds souverains disponibles (Albert, ILaaS) —, et le tour attend le plus lent, non la somme. Le profil d'exposition se juge par sous-agent, les limites de débit déclarées (`rate_limit_wait_s`) s'appliquent | ✅ 2026-10-29 : `delegate(tasks=[…])` lance une **vague** ; chaque tâche prend un **couloir** — un serveur, donc une source du catalogue (`_sub_agent_lanes`) : le premier est le modèle du tour, les suivants le **tirage commun rejoué** en écartant les sources prises (même lot `agent_candidates`, même admission `allowed_cloud_keys` : c'est le profil qui dit jusqu'où une requête sort, aucune règle « souverain » écrite à côté), abonnement exclu. Les couloirs tournent en même temps (un fil chacun, connexions refermées), les tâches d'un même couloir l'une après l'autre ; un profil « 100 % local » n'a qu'un couloir et la vague redevient séquentielle. La panne d'un sous-agent devient son rapport, le tour continue. **Mesuré le jour même** (`fabien.moreau` — `fmoreau` est en « 100 % local » —, messages uniques : la première passe était servie par un cache de réponses, 0,2 s par appel) : 3 modèles d'Albert en simultané, **aucun refus** (6,0 s contre 8,7 s en série) ; un appel par serveur (local `gemma4:e4b`, Albert `gpt-oss-120b`, ILaaS `qwen-3.8-27b`) **4,9 s en simultané contre 11,1 s en série**. Une passe, forte variance (ILaaS 7,1 s puis 2,7 s) : un ordre de grandeur, pas un banc. Garde `tests_delegation.ParallelWaveTest` (la simultanéité prouvée par une barrière : en série, elle casse) |
| 3 | garde-fous : interrupteur déclaré (l'outil n'est alors pas annoncé), qui peut déléguer, plafond d'**appels au modèle** (un coût en dollars n'est pas mesurable : le chemin cloud ne rapporte pas de coût), journal par sous-agent | ✅ 2026-10-29 : l'**interrupteur** est un réglage de l'assistant (`sub_agents`, `assistant/params.py`, panneau et modale ⚙), **éteint par défaut** — *devenu le menu « Auto · Toujours · Jamais » à l'étape 5, « Auto » suivant le curseur* ; `conversation_turn` le lit pour les trois surfaces (web, API, Discord). **Qui peut déléguer** : tout compte qui a l'assistant ~~et allume le réglage~~ — *depuis l'étape 5 : « Auto » (défaut, `assistant/params.py:76-77`) au cran Qualité du curseur, « Toujours », ou « Jamais » (`delegation_wanted`, `assistant_engine.py:519` ; corrigé le 2026-10-31)* — un visiteur anonyme reste aux défauts. Le **plafond** passe par le nombre de sous-agents d'un tour (`MAX_DELEGATIONS_PER_TURN = 3`, **porté à 6 à l'étape 4**, compté en sous-agents, pas en appels de `delegate`) : avec leurs bornes, au plus 6 × 7 appels de sous-agents en plus de ceux du parent (choix non mesuré). Le **journal** : la trace porte `sub_agents` — par sous-agent, sa tâche, son modèle, ses étapes, sa durée —, et une ligne `[ai_chat] sous-agent` au journal du serveur. ⚠ Non mesuré : un tour long en **API v1** (sans flux) reste exposé au délai d'Apache sur connexion muette (130 s) |
| 4 | le council : N couples (modèle, compétence), relecture anonymisée, synthèse — sur le motif de `prospect_agents` ; séquentiel en local | ✅ 2026-10-29 — **une COMPOSITION, pas un mode** (Fabien : « je ne veux pas juste un mode council figé » — multiplier les skills, ou des agents spécialisés appelables de 1 à n). Les **agents** sont des rôles du registre (`assistant_skills.DOMAINES` + `prompt_skills/assistant-<rôle>.md`) : en ajouter un = une entrée et un fichier. Deux premiers agents de réflexion : `critique` (contradicteur) et `methodology` ; déclarés `announced=False` — l'outil `delegate` les nomme, l'annonce du tour principal ne grossit pas (borne de 600 caractères, `tests_assistant_skills`), `charger_competence` les charge quand même. La **même question à 1..n agents** : `delegate(task, agents=[…])` (un domaine répété donne plusieurs modèles). La **façon de conclure** : `decide="vote"` sur `options` — décompte DÉTERMINISTE des lignes `VERDICT:` (`_tally`, le principe de `prospect_agents._consolider` : majorité stricte des voix exprimées, accord, abstentions ; une égalité se DIT) — ou `decide="synthesis"` — un **décideur** (`_synthesise`) sans aucun outil, qui lit les rapports ANONYMES et MÉLANGÉS, cite l'avis qui fonde chaque point et garde les désaccords visibles ; tiré au curseur « Qualité » HORS des modèles qui ont donné un avis (`_decider_lane`), la correspondance lettre → agent dans la trace — ou `decide="review"` : le **LLM Council de Karpathy** (`karpathy/llm-council`, référence donnée par Fabien, **lu dans son code** le 29/10 : le module `council` de son backend) — avant le décideur, chaque agent **classe** les avis anonymes sur son propre couloir, sans outil (`_peer_review`, format `CLASSEMENT FINAL:` comme son `FINAL RANKING:`), et le classement s'agrège en **rang moyen** (`_aggregate_rankings`, comme son `calculate_aggregate_rankings`). Trois écarts VOULUS : le rang qu'un agent donne à **sa** réponse ne compte pas (chez Karpathy, il compte) ; la lecture du classement retire doublons et lettres inconnues (là-bas, gardés) ; le décideur reçoit le **classement agrégé** et reste **anonyme** (là-bas, il lit les noms des modèles et pas l'agrégat). Une relecture est un appel sans outil, pas un sous-agent : elle ne compte pas dans le plafond. Le décideur compte dans le plafond, porté à **6** (cinq agents et lui). Au-delà des serveurs, les couloirs prennent un **autre modèle d'un serveur distant** (jamais un second local). Les sous-agents et le décideur appellent **en flux** : une requête muette est coupée vers 165-175 s chez ILaaS (mesuré, `WAMA_LLM` § ILaaS) — c'était la « limite temporelle » d'ILaaS. Garde `tests_delegation.CouncilTest`. **Éprouvé par l'assistant le jour même** (compte `fabien.moreau`, parent Albert `gpt-oss-120b`, tour sans persistance) : le modèle a composé seul `delegate(task, agents=[science, critique, methodology], decide="synthesis")` ; trois couloirs en même temps — Albert `gpt-oss-120b` 47,9 s, ILaaS `gemma-4-31b` 30,5 s, local `qwen3.8` **444,1 s** — ; décideur Albert `gemma-4-31b-it` (hors participants) 19 s ; réponse appuyée sur la décision. Rejoué en `decide="review"` : agents 25,9 s (Albert), 34,2 s (ILaaS), **738,8 s (local)** ; relectures 10,7 s, 2,7 s, **303,9 s (local)** ; décideur 40,4 s ; décision qui cite les avis (« [A, B, C] ») ; **tour de 1 176 s**. ⚠ **Tour de 550 s, puis de 1 176 s : le couloir LOCAL fait la durée du council.** L'échéance d'un sous-agent (300 s) arrête ses outils, pas l'appel en cours ni son dernier appel (180 s chacun). ✅ **Tranché par Fabien le jour même : le local sort du council quand les distants suffisent.** Un council (`agents`, ou une `decide`) tire ses couloirs parmi les modèles DISTANTS ; UN couloir local ne complète que s'ils manquent (celui du tour s'il est local). Le décideur aussi est tiré distant quand il y en a. Local ou distant se lit au **catalogue** (`cloud_models.is_cloud_key`, `AIModel.execution`) — le cas particulier `ollama` écrit à l'étape 4 (« jamais un second couloir local ») est retiré du même geste. ⚠ Jumeau relevé à la revérification, hors de ce chantier : le transcriber juge « distant » par la SOURCE déclarée (`transcriber/backends/manager.py`, `_is_remote_key`), pas par `AIModel.execution` — deux lectures d'une même nature, à réunir par ses auteurs. Des tâches indépendantes gardent leur couloir local. ✅ **2026-11-16 — les six chapeaux de De Bono** (décision de Fabien) : quatre postures de plus au registre — `facts` (blanc), `intuition` (rouge), `benefits` (jaune), `ideas` (vert) ; le noir est `critique`, le bleu le décideur (`decide`). La description de `delegate` nomme la composition (cinq agents + `decide="synthesis"`, dans le plafond de 6) ; l'annonce du tour passe de 733 à 776 caractères (borne portée à 800). Garde `tests_delegation` (`test_a_six_hats_council_is_a_composition_the_tool_names`). ⚠ Non éprouvé par un vrai modèle : le fil web n° 46 avait lancé UN agent chargé de jouer les six. ⏳ Faire remonter les étapes des sous-agents à l'écran (`§9` chantier 4) — l'utilisateur attend aujourd'hui sans rien voir |
| 5 | **déclenchement automatique** selon la complexité de la tâche (question de Fabien, 29/10, « comme le fait Claude ou ChatGPT ») | ✅ ① et ② **le soir même** (Fabien : « pars sur les points 1 et 2 ») : la description de `delegate` porte les règles d'**effort proportionné** (« SCALE THE EFFORT TO THE REQUEST ») ; le réglage « Sous-agents » devient le menu `Auto (selon le curseur) · Toujours proposés · Jamais`, « Auto » par défaut, sur la forme de la voix du composer (`composer/utils/vocals.py`) ; « Auto » propose les sous-agents au cran **Qualité** du curseur, celui de la réflexion (`delegation_wanted`, `DELEGATION_PRESET = THINKING_PRESET`). L'ancien interrupteur se lit sans migration : allumé = « toujours », éteint (son défaut) = « auto ». La route de réglage de l'assistant borne désormais tout menu à choix DÉCLARÉS (`invalid_choice_values`, la règle de `user_settings`) — elle n'en avait aucun jusque-là. Garde `tests_delegation.GuardrailsTest`. ③ **MESURÉ le soir même** (compte `fabien.moreau`, sous-agents proposés, sans persistance ; trois
questions : simple / trois sous-questions indépendantes / recherche ouverte). Avec les règles dans
la seule description de `delegate`, Albert `gpt-oss-120b` : ✅ / ❌ (cinq appels faits seul) / ❌. D'où
`_DELEGATION_RULE`, la consigne jointe aux RÈGLES du prompt quand les sous-agents sont proposés
(garde `test_the_delegation_rule_joins_the_rules_only_when_offered`, contre-épreuve rouge). Avec
elle : `gpt-oss-120b` ✅ / ❌ / ❌ ; ILaaS `qwen-3.8-27b` ✅ / **✅ un `delegate` à trois tâches**
(ILaaS 60 s, Albert 12 s, local 264 s) / ❌. **Constat** : le dosage DÉPEND DU MODÈLE ; aucun des deux
ne réunit de lui-même un council — comme chez Claude et ChatGPT, où la recherche approfondie reste
un mode que l'utilisateur demande. Le council se déclenche donc, en pratique, quand on le DEMANDE
(« réunis un council »). ⏳ Deux pistes, non tranchées : le couloir local ralentit aussi les tâches
INDÉPENDANTES (264 s contre 12-60 s) — la règle « distants d'abord » ne vaut aujourd'hui que pour un
council ; et suivre le dosage sur les fils réels (`sub_agents` de la trace). La proposition, telle
qu'écrite avant la décision : ① la décision de déléguer reste au **modèle** (c'est déjà le cas une fois l'interrupteur allumé, et c'est la règle de `charger_competence` : « le choix appartient à l'assistant ») — on lui donne des règles d'**effort proportionné** dans la description de `delegate` (une question simple : aucun sous-agent ; des sous-questions indépendantes : un par sous-question ; une question de recherche ouverte : un council `review`) ; ② l'interrupteur devient le **geste commun « auto + curseur + manuel »** : « auto » DÉRIVE la délégation du curseur Rapide ↔ Qualité, comme la réflexion du modèle (`thinking_wanted`) — un levier d'effort de plus, pas un réglage de plus ; ③ **mesurer** avant d'ouvrir par défaut : nombre de sous-agents par tour et durée, lus dans la trace (`sub_agents`) des fils réels |

**Le concile se DEMANDE par une commande (2026-11-06, Fabien : « gère-t-on bien les commandes qui
permettent d'expliciter l'usage des skills ou fonctionnalités de l'assistant comme le concile ? »).**
Le constat de l'étape 5 ③ — le council se déclenche quand on le demande — a son geste : `/concile
<question>` (ou `!concile`, sur toute surface) ouvre `delegate` pour CE message, quel que soit le
réglage « Sous-agents » (le manuel du triptyque), et dit l'intention en clair au modèle
(`assistant_commands.COUNCIL_REQUEST`). Le modèle **compose** toujours ses agents — la décision « pas
un council figé » tient. S'il répond seul (l'abonnement n'en réunit pas, ou il passe outre), la
réponse le DIT. Les autres commandes de l'assistant et leur domicile : `WAMA_LLM §A` (« Commandes de
l'assistant »). Garde `tests_assistant_commands`.

**Le BIBLIOGRAPHE, un agent du concile (2026-11-26, demande de Fabien : « aller au-delà d'une
simple recherche web et pouvoir explorer des publications scientifiques directement depuis le
concile, en réutilisant si nécessaire la future application Bibliographer »).** Un rôle de plus au
registre, comme les chapeaux : `bibliography` (`assistant_skills.DOMAINES`, `announced=False`,
`rag=False` comme `investigation` — son substrat est externe) et sa consigne
`prompt_skills/assistant-bibliography.md` : facettes de recherche FR ↔ EN, sources savantes
visées, chaque travail identifié par son DOI (sinon arXiv ou HAL), prépublication et version
publiée réunies, fondateurs / revues / récents, ce que l'ensemble ne couvre pas ; **jamais une
référence ni un DOI inventés** (une référence plausible qui n'existe pas est la faute type d'un
modèle de langue) ; ni Google Scholar ni ResearchGate (conditions d'usage). Le concile le compose
comme les autres : `delegate(task, agents=[…, "bibliography"], …)`, ou `/concile`. Garde : le test
des rôles déclarés (`tests_delegation.test_the_specialised_agents_are_declared_roles`).
✅ Ce qu'il a aujourd'hui : `search_web` et `read_web_page` (mesuré le 26/11 : `read_web_page` ne
lit que le HTML et le texte brut, `web_search.py:97` — pas le JSON des API d'OpenAlex ou de HAL, ni
l'Atom d'arXiv ; il lit donc les pages de résumé, `arxiv.org/abs/…`, les notices HAL, `doi.org`).
✅ *2026-12-01* : il l'a reçu **sans câblage**, comme prévu — l'outil `search_publications`
(`ROADMAP §33`, marche M1 : OpenAlex, Crossref, HAL et arXiv interrogés ensemble, notices fusionnées
par DOI) est marqué lecture, donc dans `tool_api.sub_agent_tools` (garde
`tests_publication_sources.ToolTest`) ; sa consigne le NOMME désormais, demande une recherche par
combinaison de facettes et de rapporter une base en défaut comme un trou, pas comme un résultat
vide. ⏳ L'éprouver par un vrai `/concile`. ⏳ Pour cartographier un champ entier (des dizaines de travaux, proximités, groupes), il
recommande une EXPLORATION du Bibliographer, que l'assistant lance — un sous-agent ne lance aucune
tâche (§7.4, « deux limites voulues »). ⚠ Non éprouvé par un vrai modèle à cette date.

**La réflexion des agents suit le curseur, distants compris (2026-11-02).** Agents, relecteurs et
décideur sont des tours de la même boucle (`_delegate`, `_peer_review`, `_synthesise` →
`run_assistant_turn`) : depuis que le curseur règle aussi la réflexion d'un modèle distant
(`WAMA_LLM §1bis` levier 1, décision de Fabien), ils réfléchissent au cran Qualité et la coupent en
dessous — là où la source déclare l'effort qui la coupe (ILaaS `qwen-3.8-27b`, Albert
`gpt-oss-120b`), rien ailleurs. En « Auto », les sous-agents ne sont proposés qu'au cran Qualité :
rien n'y change ; un council obtenu au cran par défaut (« Toujours proposés », ou demandé) tourne
désormais SANS réflexion sur ces deux modèles. ⏳ Question pour Fabien : le décideur est TIRÉ au
cran Qualité (`_decider_lane`, `quality_intent=100`), mais sa réflexion suit le curseur de
l'utilisateur — faut-il la lui imposer ?

**Le council mis à l'épreuve sur une vraie question (2026-11-04, demande de Fabien).** Question
soumise : les pipelines imbriqués du Studio (`ROUTE §10.6` 3.1) — bonne idée, bon chemin ? Dossier
de 6 000 caractères (décision, ce qui est codé, variantes écartées, restes, sept questions), par
l'assistant (`fabien.moreau`, tour sans persistance), `agents=[critique, methodology, science,
general, critique]`, `decide="review"`. Albert indisponible : cinq couloirs ILaaS. Le parent a
recopié le dossier presque mot pour mot (trois retouches). **Résultat : aucun avis exploitable,
verdict « POURSUIVRE » sans matière** — et cinq défauts, chacun ramené le jour même :
1. **le lecteur de doc s'arrêtait à la §10.5 de la route** — un bloc de code ouvert par du code EN
   LIGNE en tête de ligne (l.4658), jamais fermé : 33 sections sur ~8 000 lignes. Règle de
   Markdown posée une fois, `doc_sections.code_fence`, lue par ses trois jumelles et la brique JS
   (`9ea761023`) ;
2. **les agents cherchaient au lieu de juger** — la consigne de sous-agent demande un rapport de
   recherche ; deux agents ont passé leurs cinq actions à chercher la §10.6 puis rendu « je n'ai pas
   pu vérifier ». Un agent de council reçoit désormais la consigne d'un AVIS
   (`_COUNCIL_AGENT_BRIEF`) : ses outils vérifient un point, ils ne remplacent pas l'avis ;
3. **une réponse vide relue comme un avis** — l'avertissement « le modèle n'a rédigé aucune
   réponse » de `llama-3.1-8b` est devenu l'avis « C », relu et classé. Un tour sans réponse rédigée
   le dit en DONNÉE (`unanswered`), et `_delegate` en fait un échec ;
4. **deux agents perdus, aucun remplacé** (ILaaS `gemma-4-31b` connexion coupée, `mistral-medium`
   « busy ») : un agent en échec est remplacé UNE fois (`_replacement_lane`) par le tirage commun
   rejoué au moment de la panne — après la note de saturation —, parmi les DISTANTS que la vague
   n'a pas pris, jamais un local ; sa relecture suit le remplaçant, le décideur est tiré hors de
   lui. Le tirage, écrit deux fois (couloirs, décideur), est extrait (`_draw_key`, `_lane_of`) ;
5. **le décideur a conclu sans matière** (cinq questions « indéterminées » sur sept, puis
   « POURSUIVRE, le projet est acté ») : sa consigne dit qu'un point qu'aucun avis n'argumente reste
   ouvert, et qu'un groupe sans matière le dit au lieu de conclure.
Gardes : `tests_delegation.CouncilUnderTrialTest` (7). ⏳ **Relevé, non tranché** — un PLANCHER de
modèle pour un agent n'a pas été posé : l'échelle de qualité du lot ne le permet pas (mesuré :
`qwen-3.8-27b` 19,3 sous `gemma4:e4b` 33,3 dans `_quality_scalars` ; `gpt-oss-120b` et les trois
Mistral sans aucune note ; la note coding d'`AGENT_CODING_FLOOR` n'est portée que par un distant sur
onze). → *Posé depuis, le 2026-12-07 : un concile tire au plancher de niveau DÉVELOPPEMENT (entrée
du 2026-12-07 plus bas). ⚠ 2026-12-14, mesuré : AA v5 ne publiant plus de sous-indice « coding »,
aucune note coding n'est fraîche — ce plancher retombe sur le rang centile (6 modèles admis pour le
compte de Fabien) et le plancher OUTILLÉ n'écarte plus que les 16 lignes à note retirée (12 admis,
`gemma4:e4b` et `translategemma:12b` compris). Relevé par une session sœur, à trancher par Fabien.*
C'est l'appariement des bancs du catalogue qu'il faut compléter, pas le council à borner —
🔄 *complété le 2026-11-06* (`PROSPECTION_PIPELINE.md §Session du 2026-11-06` : Mistral Small 3.2
et 4, série Claude 5 ; restent `gpt-oss-120b`, absent de toute source, et `mistral-medium-latest`,
version servie inconnue ; le rang centile, lui, compare encore deux populations). Et
la note de saturation est posée par SOURCE (`source_quota.note_saturation`, clé
`<source>:<portée>`, sans le modèle) : un « busy » d'un seul modèle d'ILaaS écarte tout ILaaS du
tirage suivant — l'explication la plus probable du décideur tiré sur le local `gemma4:12b`, non
prouvée (le journal du tour n'a pas été gardé).
**Rejouée le jour même, corrections en place.** Par l'assistant d'abord : le parent (ILaaS
`gemma-4-31b`, Albert indisponible) a écrit son appel `delegate` en TEXTE, mal formé (accolade
finale manquante, `decide` en double) — refusé à juste titre par la boucle, puis AFFICHÉ brut à
l'utilisateur ; ✅ *(relevé du 2026-12-26 : depuis le 04/11 un appel d'outil mal formé est rendu au
modèle pour qu'il le refasse (`ee553a419`), lu au code et non rejoué.)* défaut du parent, distinct du
council, non traité (recopier un dossier de 6 000
caractères dans un argument JSON reste fragile pour ce modèle). Puis la vague elle-même
(`_delegate_wave`, dossier mot pour mot, `agents=[critique, methodology, science, investigation,
general]`, `review`) : **1 026 s, cinq rapports, aucune panne** (le remplacement n'a donc pas été
exercé en réel), quatre avis de fond qui JUGENT — chacun une position par question et un verdict —,
classement unanime de l'avis d'Albert `deepseek-v4-flash` (920 s à lui seul), décideur Albert
`qwen3-coder-30b` (7 s) qui cite les avis et garde les divergences ; verdict **AJUSTER**.
⏳ Deux rapports COUPÉS non détectés : `deepseek-v4-flash` au milieu d'un mot après 14 000
caractères, `qwen-3.8-27b` après 236 — un rapport tronqué passe pour un avis (la donnée
`unanswered` ne voit que le vide). Et l'avis le mieux classé porte une erreur de FAIT (« le run ne
stocke pas le corps » — il le fige, `studio/services/launch.py:239`, `StudioRun.graph`) que ni les
relecteurs ni le décideur n'ont relevée : sans outil, ils jugent la cohérence, pas l'exactitude.
✅ **Les trois défauts restants, corrigés le soir même (demande de Fabien : « corrige les défauts
constatés »)** :
- **rapports coupés** — la cause était NOTRE plafond : `_llm_call` envoie `num_predict=4096` à tout
  distant, réflexion comprise (14 000 caractères ≈ 4 096 jetons ; `qwen-3.8` au cran Qualité avait
  réfléchi presque tout son budget). Le fournisseur le dit (`finish_reason == 'length'`) ;
  `llm_chat(outcome=…)` le remonte sans toucher au contrat (texte, erreur), par `chat_with_source`
  jusqu'à `_llm_call` (`cut`). Le tour demande alors UNE suite, sans réflexion, et recolle les deux
  parts — un appel d'outil coupé redevient un appel ; encore coupée, la réponse le dit
  (`_CUT_NOTICE`, donnée `cut`), et un avis coupé arrive marqué « COUPÉ » à ses relecteurs et au
  décideur. La consigne d'un agent de council demande 800 mots au plus ;
- **appel mal formé affiché brut** — un `{"tool": "<outil annoncé>"` que le décodeur ne lit pas
  (`_malformed_call`) fait demander UN renvoi au modèle, rien n'est deviné ni réparé ; un nom
  inconnu reste du texte (un exemple cité) — les outils des programmes externes (`mcp_…`) sont du
  nombre des connus depuis le 2026-12-24 ; depuis le 2026-12-14, le même renvoi quand c'est
  l'ANALYSEUR d'Ollama qui refuse l'appel natif du modèle (`expected 'call:' prefix`, `expected
  '{' in tool call` — `gemma4:12b`, tours 1116, 1118, 1126 du 09/12, qui finissaient en erreur
  500 : `_ollama_error` le marque `malformed_call`), et une erreur arrivée EN COURS de flux n'est
  plus sautée (le texte partiel revenait comme une réponse complète) ;
- **erreur de fait passée la relecture** — écart VOULU au LLM Council : le relecteur VÉRIFIE les
  affirmations de fait, contre la question d'abord, puis avec les outils de lecture d'un sous-agent
  (`REVIEW_MAX_ITERATIONS = 3`) ; le décideur reste sans outil.
Gardes : `CouncilUnderTrialTest` (15), `tests_llm_providers.CutResponseTest`. ✅ *(relevé du 2026-12-26 :
tranché le 19/12 (`09dabc980`), une panne se note par MODÈLE ; seule une connexion impossible vaut pour
toute la source.)* **Non corrigé, à
décider** : la note de saturation par SOURCE — un statut 503 ou une connexion coupée valent pour
toute la source (`llm_utils.provider_saturation`, portée `all`), parce que l'échec se lit au statut,
jamais au texte, et qu'un 503 ne dit pas si UN modèle ou la passerelle est tombé. La rendre par
modèle changerait la bascule entre clouds de toutes les apps (`ROADMAP §8d`).

**REA et Ghidra pour générer une app « depuis un projet GitHub ou une interface existante »
(2026-10-29, question de Fabien) — évalués, rien d'installé.** Ghidra (NSA, Apache-2.0) décompile
des BINAIRES : pour un dépôt GitHub, on a le source, et la chaîne « dépôt → app » (`ROUTE §10.5`,
rôles `librarian` → `app` → bac à sable) le lit directement — hors du besoin. REA (`morluto/rea`,
MIT, TypeScript, serveur MCP + CLI ; README lu le 29/10) fait de la rétro-ingénierie pour un
agent : binaires via Ghidra/IDA/Hopper, APK, Electron, et **sites web** par automatisation de
navigateur et captures HAR — c'est cette dernière partie qui toucherait « une interface web
existante ». Quatre réserves : ① **l'outillage de rétro-ingénierie est de la famille qui déclenche
SentinelOne sur ce poste** (vécu le 11/10 avec impacket) — rien à installer sans accord de la DSI ;
② la rétro-ingénierie d'un logiciel tiers pose une question de **droit et de conditions d'usage** ;
③ son API GitHub dit 405 869 étoiles pour un dépôt né le 14/04/2026, avec 1 535 abonnés (0,4 %,
contre 1 à 3 % pour un grand dépôt) — un indice d'étoiles gonflées, pas une preuve ; ④ il entrerait
comme **serveur MCP consommé** (le client MCP de `ROADMAP §8d` Ph3 étape 5), jamais comme une
librairie. ⭐ Pour OBSERVER une interface web existante, WAMA a déjà **Playwright** (smoke,
gestes filmés) : c'est par lui qu'on commencerait.

**Claude et JEV dans le council (questions de Fabien, 2026-10-29) — évalués, rien de construit.**
*Claude par l'abonnement* : le CLI reçoit toute la surface MCP de WAMA (`claude_code.prepare` :
`--mcp-config` et `--allowedTools … mcp__wama`) et tourne sa propre boucle — d'où le refus d'un tour
borné sur ce chemin (étape 2). Trois rôles, trois réponses : ① **arbitre (décideur) ou relecteur** —
aucun outil n'y sert : faisable par un appel du CLI SANS la surface MCP (`prepare` prend déjà
`outils` ; il manque l'option sans MCP) — le premier à faire ; ② **agent** — `--allowedTools`
nomme les outils un à un (`mcp__wama__<outil>`) : n'y lister que `sub_agent_tools()` donnerait un
agent Claude en lecture seule — ✅ MESURÉ le 2026-12-26, et c'était FAUX : un outil non listé passe
dès que le dépôt l'autorise ; la borne est `--tools` (§9, neuvième relecture) ; ③ **superviseur** (le tour sur l'abonnement qui lance le council) —
non : `delegate` est un verbe de la boucle, que MCP ne sert pas, par construction. Et *Claude par
l'API* (source `anthropic`) passe déjà par NOTRE boucle et ses bornes : il peut être agent d'un
council dès que le profil l'admet au tirage (facturé : consentement `cloud_metered_auto`).
✅ **Décision de Fabien (29/10) : Claude par l'ABONNEMENT, en arbitre (décideur) ou relecteur** — pas
d'API (aucun crédit). ✅ **Livré le soir même, en ARBITRE** : le tirage au cran Qualité ne retient
jamais l'abonnement (mesuré : Albert `gemma-4-31b-it`, abonnement admis ou non) — l'arbitre est donc
un CHOIX, le geste commun du sélecteur de modèle : réglage « Arbitre du council »
(`council_decider`, « Automatique » ou un modèle du catalogue que les clés du compte ouvrent ; la
route de réglage valide désormais TOUT menu de modèles à distants, `options_cloud`, par une seule
règle). Un arbitre choisi arbitre toujours (`_decider_lane`). Sur l'abonnement, le tour de l'arbitre
est SANS AUCUN OUTIL : le verrou de l'abonnement ne refuse plus qu'un tour borné qui a des outils,
et un tour sans outil appelle le CLI sans la surface MCP de WAMA ni `--allowedTools`
(`claude_code.prepare(mcp=False)`, `_llm_call(wama_tools=False)`) — seules les lectures que le CLI
s'accorde sans permission restent possibles. *Relecteur* : dans le mode `review`, les relecteurs
sont les agents qui ont répondu (règle du LLM Council) ; un relecteur Claude « en plus » serait une
extension, non faite. **Éprouvé par l'assistant le soir même** (`fabien.moreau`, choix d'arbitre
simulé pour l'essai, rien de persisté) : Albert indisponible (503) pour le parent, rejoué avec ILaaS
`qwen-3.8-27b` ; trois agents sur trois modèles d'ILaaS (Albert noté saturé, écarté par le tirage) ;
**arbitre `claude-abo` (sonnet → `claude-sonnet-5-5`) en 29,9 s, sans outil**, qui cite les avis,
écarte un avis vide et dit la divergence ; tour de 215 s. ⚠ Relevé : un agent (`gemma-4-31b`) a
épuisé ses actions sans rendre de rapport — à suivre avec le dosage. ⚠ Et ce qui ne doit pas bouger : Fabien emploie déjà l'abonnement
depuis l'assistant pour SUPERVISER (génération d'apps : `ask_claude_code`, `dev_claude_code`) —
vérifié intact le 29/10 (`ask_claude_code` reste offert au tour principal, le relais dev à tout
tour non borné ; `tests_claude_subscription` 28/28, `tests_mcp_dev_tools`, `tests_mcp_client`).
✅ **2026-12-07 — les modèles du concile, précisés par Fabien** (*« le Concile peut utiliser un
modèle local en plus des modèles distants. Ce qu'il ne faut pas c'est utiliser uniquement des
modèles locaux […] la priorité est toujours au plus rapide, donc au distant souverain. Mais
n'utiliser que du distant souverain, c'est s'exposer à atteindre la limite des quotas plus
rapidement. D'où la combinaison habituelle (2 à 3 Albert, 2 à 3 ILaaS, 1 local si besoin) »* ;
*« on ne veut pas de petit modèle pour le concile »* ; l'arbitre n'est jamais un modèle qui a donné
un avis, *« le principe de base du Concile »*). Mesuré avant : sous un profil « 100 % local », un
concile tournait sur UN couloir (`gemma4:12b`, cinq agents à la file) sans le dire ; sous un profil
qui admet les distants, le 5ᵉ couloir tombait sur `ilaas:llama-3.1-8b` (gpt-oss-120b et
mistral-medium, sans banc, « indéterminés » au sélecteur, passaient derrière le 8B) ; sans autre
candidat, l'arbitre retombait sur le modèle du tour, qui avait siégé. **Fait, dans le mécanisme
commun** (`assistant_engine`) : un concile tire au plancher de niveau développement
(`_sub_agent_candidates(council=True)` → `development_models.development_candidates`, distants
`dev_cloud_keys`) ; le modèle du tour n'y siège que s'il en fait partie ; l'arbitre choisi ne siège
pas ; `_decider_lane` ne rend jamais un modèle qui a donné un avis (sans autre candidat, la
décision le dit, `_NO_ARBITER`) ; un concile qui n'obtient qu'un modèle ne se réunit pas et le dit
(`_COUNCIL_NEEDS_MODELS`). La composition (distants d'abord, un serveur par couloir, un local pour
compléter) reste celle de `_sub_agent_lanes`. Mesuré après, sous le compte de Fabien : couloirs
Albert `deepseek-v4-flash`, ILaaS `qwen-3.8-27b`, Albert `gemma-4-31b-it`, ILaaS `gemma-4-31b`,
Albert `gpt-oss-120b` ; arbitre `qwen3.8` local. Accès : le concile suit l'assistant — ouvert aux 3
administrateurs et aux 6 développeurs (16 comptes actifs sur 18). Gardes `tests_delegation`
(`test_a_council_draws_from_the_development_floor_not_the_agent_lot`,
`test_the_decider_is_never_a_model_that_gave_an_opinion`,
`test_a_council_with_a_single_model_says_so_instead_of_running`…), contre-épreuve : 5 rouges.
⏳ Le nombre de couloirs locaux reste fixé à un (`_sub_agent_lanes`), pas lu au gouverneur.
✅ **2026-12-09 — l'arbitre a un remplaçant** (défauts relevés le 08/12 par une session de
développement, trace d'un concile `review` à quatre agents). Mesuré : Albert `deepseek-v4-flash`
a rendu une réponse vide, `gpt-oss-120b` l'a remplacé (il était l'arbitre annoncé) ; le couloir
vide restait EXCLU de l'arbitrage, plus aucun distant n'était libre, l'arbitre est tombé sur
`qwen3.8` local, GPU occupé, sans réponse en 3 min et sans remplaçant ; dans l'assistant, le
modèle du tour concluait alors sans le dire. **Fait** : seul un modèle qui a DONNÉ un avis est
exclu de l'arbitrage (un couloir remplacé n'en a pas donné) ; l'arbitre en échec — réponse vide
comprise — est remplacé UNE fois, hors des arbitres déjà tentés, arbitre choisi compris
(`DECIDER_ATTEMPTS`, `_decider_lane(failed=…)`) ; sans arbitre, la décision demande au modèle du
tour de DIRE que la conclusion est la sienne (`_NO_ARBITER`, `_ARBITER_FAILED`). Garde
`test_a_failed_arbiter_is_replaced_once_and_the_turn_says_when_it_concludes_itself`, contre-épreuve
rouge. ⏳ La réponse vide de `deepseek-v4-flash` chez Albert reste à signaler au fournisseur.
→ *2026-12-14 :* deepseek n'était pas déclaré pour les outils NATIFS
(`ExternalSource.native_tools`) : ses réponses vides du concile sont venues par la liste du prompt.
En natif, l'aller-retour entier (`llm_gateway_check --tools`, qui joue désormais la réponse au
résultat de l'outil) est mesuré 3/3, comme pour gemma-4-31b-it — tous deux déclarés
(`WAMA_LLM.md`, « Revérifié le 2026-12-14 »). ⏳ Le prochain concile dira si les réponses vides
cessent : ce qui est mesuré, c'est la voie native, pas la cause de l'échec par le prompt. Même jour : **un agent en panne a un remplaçant
LOCAL quand plus aucun distant n'est libre** (`_replacement_lane`), à la règle même des couloirs —
un seul couloir local par vague. Mesuré le 2026-12-13 : le lot du concile du compte de Fabien
comptait autant de distants que de chapeaux, et un avis perdu n'était pas remplacé.
✅ **2026-12-20 — la place de l'arbitre se RÉSERVE avant les couloirs** (Fabien : « on règle le
problème de l'arbitre qui ne passe plus »). Mesuré sous son compte, concile du cadre (six
chapeaux) : lot de six — cinq distants, `qwen3.8` local ; les cinq chapeaux prenaient les cinq
distants, l'arbitre tiré APRÈS les avis ne trouvait que le local, carte à 23,6 Go sur 24 : « Ollama :
aucune réponse depuis 3 min », sans remplaçant possible — la même panne que le 14/12 et le 08/12.
Un agent perdu coûte un avis sur cinq, l'arbitre perdu la conclusion. **Fait**
(`assistant_engine._reserved_arbiter`, appelé par `_delegate_wave`) : une vague qui CONCLUT
(`synthesis`, `review`) tire d'abord son arbitre parmi les distants du lot, au curseur « Qualité »,
et le passe comme un arbitre nommé (`decider`) : il sort du lot des avis, arbitre en premier, et
son remplaçant se tire comme avant ; le local complète les avis. Rien n'est réservé quand un
arbitre est déjà choisi (demande, `council_decider`), sans distant, ou quand il ne resterait pas
deux modèles pour les avis. `run_council.py` annonce les couloirs et l'arbitre par le même chemin.
Garde `test_the_drawn_arbiter_has_its_seat_reserved_before_the_lanes`, contre-épreuve rouge
(`('albert', 'a') != ('ollama', 'q')`). Rejoué sur le même dossier : arbitre Albert
`gemma-4-31b-it`, couloirs ILaaS `gemma-4-31b`, Albert `deepseek-v4-flash`, ILaaS `qwen-3.8-27b`,
Albert `gpt-oss-120b`, local `qwen3.8` — cinq avis, décision rendue, 605 s.
*JEV* (TypeSafe AI) : un modèle de DÉCISION qui ne génère pas de texte — il rend une option parmi
celles qu'on lui donne, avec ses probabilités ; rapide et peu cher, pensé comme premier étage d'une
cascade (on accepte ses verdicts sûrs, on escalade les autres vers un LLM) ; plus faible quand le
verdict se DÉRIVE (calcul, code, logique). Sources lues le 29/10 : arXiv 2609.29769 (Rao,
Callison-Burch) et des billets dont l'un d'OpenRouter, partie prenante — non vérifiées sur nos cas.
Sa place chez nous : le mode `vote` (question fermée, `options`) — JEV tranche quand sa probabilité
dépasse un seuil, sinon le council ou le décideur. ⏳ L'intégrer passe par la route (source ou
catalogue, et un adaptateur : sa réponse n'est pas un texte de conversation), en cloud commercial
donc sous le plafond du profil — mesurer d'abord sur nos questions fermées. **Décision de Fabien
(29/10) : en NOTE seulement** — il faudrait qu'un utilisateur paie une clé et la pose sur son
profil, et WAMA privilégie le local et le distant souverain. Piste LOCALE relevée le même jour :
`pplx-decider` v1.1 de Perplexity, la reproduction ouverte que l'article compare à JEV — 27 B,
Apache-2.0, affiné de Qwen3.8-27B ; mais ~49 Gio de poids (quantification obligatoire sur 24 Go),
une attention NON CAUSALE requise pour ses résultats (prise en charge par nos moteurs locaux
inconnue), et un dépôt dit privé par une source, public par d'autres. Si on la suit : par la route
de prospection des modèles (`PROSPECTION_PIPELINE.md`), jamais à côté.

**Le parallèle, et comment se passe l'inférence (2026-10-29, question de Fabien).** Un modèle n'a
pas de mémoire d'un appel à l'autre : un sous-agent est une CONVERSATION de plus, envoyée à un
serveur qui garde les poids chargés — Claude Code ou Codex font ainsi N requêtes, le plus souvent au
même modèle. Un même serveur en sert plusieurs à la fois (traitement par lots) : les poids sont
chargés une fois, chaque conversation a son cache KV. D'où deux cas, à ne pas confondre :
- **plusieurs modèles locaux DIFFÉRENTS en même temps** : chacun ses poids sur les 24 Go — c'est ce
  qui coûte ;
- **plusieurs conversations sur le MÊME modèle local** : possible, au prix de la VRAM du cache KV
  (fenêtre × conversations). Côté WAMA rien ne les sérialise (`measured_load` ne prend aucun verrou,
  `model_registry.py:2776`) ; c'est le serveur Ollama qui décide, et l'hôte ne pose aucun
  `OLLAMA_NUM_PARALLEL` (relevé le 29/10 : seule `OLLAMA_MODELS` est posée) — son défaut, non
  mesuré.
⭐ Le parallèle le plus naturel est donc **un sous-agent par serveur** (local + souverains) : aucune
concurrence pour la carte, et pour le council des avis plus INDÉPENDANTS que N copies du même modèle.

**Ce qu'on ne prend pas, et pourquoi** : un runtime d'agent (§6) ; ~~des sous-agents locaux en
parallèle (un GPU, `resource_governor`)~~ — *trop large, corrigé le 29/10 : seuls des modèles
locaux différents en même temps coûtent, cf. ci-dessus* ; le résumé du rapport d'un sous-agent par un LLM (on
borne et on structure, on ne résume pas — vérification déterministe) ; Celery pour lancer un
sous-agent tant que le parent attend dans le même tour ; MCP `sampling` (déprécié).

**Mesuré avant l'étape 2 (2026-10-29) — le `timeout = 120` de gunicorn ne coupe pas un tour long.**
Un gunicorn jetable avec la configuration de production (`gunicorn_conf.py` exécuté tel quel ;
seuls le port, le démon, les journaux et le préchauffage neutralisés ; gunicorn 23.0.0) a servi
deux requêtes de 150 s — l'une **muette** jusqu'à la fin, l'autre écrivant toutes les 15 s comme le
flux SSE — : **200 toutes deux, aucun `WORKER TIMEOUT`**. En `gthread`, le délai porte sur le
battement du worker, que son fil principal tient pendant que la requête attend. *Contre-épreuve* :
la même requête muette avec un worker `sync` finit en `WORKER TIMEOUT` à 120 s (HTTP 500) — l'essai
voit donc une coupure quand il y en a une. ⚠ Avec `threads > 1`, gunicorn remplace `sync` par
`gthread` de lui-même : la contre-épreuve exige `threads = 1`.
Ce qui reste, et n'est **pas** mesuré :
- **Apache** (`C:/Apache24/conf/extra/wama-common.conf:23`, `ProxyPass … timeout=130`, et
  `ProxyTimeout 120` ligne 7) coupe une connexion restée **sans octet** ce temps-là. Le chat web
  en flux n'y est pas exposé (un commentaire SSE toutes les 15 s, `views.py:578-580`) ; le chat
  sans flux (repli, `views.py:326`) et l'API v1 (`api/v1/views.py:133`) le sont. La passerelle
  Discord appelle le moteur dans son processus (`gateway/core.py:245`), sans Apache ni gunicorn.
- **Les places** : 4 workers × 2 fils = 8 requêtes à la fois ; un tour avec sous-agents en tient
  une tout du long.

### 7.5 Superpowers (obra) — un déroulé de développement IMPOSÉ par des skills (2026-11-28)

> **Origine** : demande de Fabien (« regarder pour reproduire ce que fait ça », section *The
> Basic Workflow* du README). **Lu le 2026-11-28** : le README, les neuf skills du déroulé
> (`using-superpowers`, `brainstorming`, `using-git-worktrees`, `writing-plans`,
> `subagent-driven-development`, `executing-plans`, `test-driven-development`,
> `requesting-code-review`, `finishing-a-development-branch`) et le hook de démarrage
> (`hooks/hooks.json`, `hooks/session-start`). Licence MIT. **Rien n'est installé ni écrit** :
> ce paragraphe est la confrontation, la suite est une décision de Fabien.

**Ce que c'est** : une bibliothèque de skills pour agents de code, et surtout DEUX mécanismes
qui en font un déroulé plutôt qu'une boîte à outils :
1. **l'amorce** — un hook `SessionStart` (démarrage, `/clear`, compaction) injecte le skill
   `using-superpowers` : *chercher le skill qui s'applique AVANT toute réponse ou action*, dès
   « 1 % de chance » qu'il serve ; les consignes de l'utilisateur (CLAUDE.md, AGENTS.md)
   priment sur les skills, qui priment sur le comportement par défaut ;
2. **des portes** — chaque skill nomme la SEULE étape suivante et ce qui est interdit avant
   (rien ne se construit avant un document de conception approuvé ; aucun code de production
   sans un test vu en échec).

**Le déroulé, confronté à WAMA** (colonne WAMA : ce qui existe, mesuré dans `.claude/skills/` —
22 skills — et `AGENTS.md`) :

| # | étape chez eux | ce qu'elle impose | chez WAMA aujourd'hui | écart |
|---|---|---|---|---|
| 1 | `brainstorming` | des questions une à une, les approches exposées, un document de conception, **rien construit avant accord** | la règle « vérifier la route avant de PROPOSER » (`AGENTS.md`), les décisions numérotées soumises à Fabien dans `ROADMAP`, `/cartographie` pour un corpus tiers | **la règle existe, pas le skill qui la déroule** : rien n'oblige à poser les questions ni à attendre l'accord |
| 2 | `using-git-worktrees` | un arbre de travail isolé par chantier, base de tests verte avant de commencer | arbre partagé + index privé (`/commit-partiel`) ; le worktree sert à vérifier HEAD | **choix différent, à garder** : migrations et `.env` non versionnés, worktrees WSL/Windows qui se « prunent » l'un l'autre (`AGENTS.md` § discipline git) |
| 3 | `writing-plans` | un plan en tâches de 2 à 5 minutes : fichiers exacts, code, vérification | les marches d'une section de `ROADMAP`, sans forme fixe | **pas de forme de plan exécutable par un autre agent** |
| 4 | `subagent-driven-development` / `executing-plans` | un sous-agent NEUF par tâche, relu après chaque tâche ; ou tout dans la session, relu une fois à la fin | rien côté sessions de développement ; côté WAMA, le rôle `task` de wama-dev-ai (fichiers nommés, édits proposés) | **l'exécution par tâches déléguées n'existe pas** — et c'est la forme qui servirait le plus les modèles souverains |
| 5 | `test-driven-development` | le test d'abord, VU en échec, puis le code minimal | `/contre-epreuve` : la garde est prouvée rouge APRÈS coup ; « un test est générique par défaut » | même preuve, ordre inverse. ⚠ Un lancement de test coûte ici 1 à 2 minutes de démarrage : le cycle court de leur règle ne se transpose pas tel quel |
| 6 | `requesting-code-review` | un relecteur au contexte NEUF entre deux tâches, écarts classés par gravité | `/reverif` (la session se relit elle-même), `/code-review` du harnais, le concile `review` de l'assistant | **la relecture par un contexte neuf manque** — `/reverif` consigne lui-même qu'une première passe ne suffit pas |
| 7 | `finishing-a-development-branch` | tests verts, puis fusion / PR / garder / jeter | `/palier`, `/cloture`, `/commit-partiel` | équivalent, adapté (pas de branche par chantier) |
| — | l'amorce (`SessionStart`) | les skills se déclenchent seuls | `/reprise` à la main ; trois hooks `PreToolUse`, aucun `SessionStart` | **aucun rappel automatique du déroulé** |

**Ce qu'on ne reprendrait PAS tel quel**, et pourquoi : installer le plugin (ses documents vont
dans `docs/superpowers/specs|plans/`, des `.md` concurrents des docs-domiciles) ; le worktree
par défaut (ligne 2) ; « le code écrit avant son test est effacé » (contraire à « on ne perd
rien »).

**Ce qui se reproduirait, dans nos formes** (🔄 *(relevé du 2026-12-26 : le point c (relecteur au
contexte neuf) est dans `/reverif` depuis le 01/12 ; a, b et d restent des propositions.)* rien de fait
— proposition) :
- **a. `/cadrage`** — l'étape 1 : questions, les quatre sources d'autorité LUES, la proposition
  écrite dans le doc-domicile, porte = l'accord de Fabien ;
- **b. une forme de plan + son exécution par tâches** — étapes 3 et 4 : un plan dont chaque
  tâche nomme ses fichiers, sa garde et sa vérification, exécutable par un sous-agent ou par
  le rôle `task` (même forme des deux côtés) ;
- **c. un relecteur au contexte neuf dans `/reverif`** — étape 6 : il reçoit le diff et les
  règles, jamais les conclusions de la session ;
- **d. l'amorce** — un hook `SessionStart` qui rappelle le déroulé ; à peser : il s'applique à
  TOUTES les sessions du dépôt.

**Seconde lecture possible, côté produit** : le même déroulé (cadrer → planifier → exécuter par
tâches → relire) est celui que le plan du 2026-11-18 vise pour l'assistant (D2 : il PROPOSE un
pipeline ; C2 : concile déclenché ; `§7.4` : sous-agents). Si c'est ce que Fabien veut
reproduire, b et c se construisent d'abord dans WAMA (rôles, concile), pas dans `.claude/`.

**Décisions de Fabien (29/11 → 01/12)** : ne pas installer le plugin, s'en inspirer — et
**l'assistant doit accéder à TOUS les skills** (objectif : qu'il se diagnostique et s'améliore
lui-même). ⚠ *Ma première réponse disait qu'il n'y accédait pas : faux, relevé par Fabien.* Mesuré
le 2026-12-01 : un administrateur lit la base (ses propres tours compris), les journaux et le code
(`dev_inspect.py:1-3`, `.claude/` n'y est pas refusé, l.56) ; un développeur délègue à Claude Code,
lancé à la racine du dépôt (`claude_code.py:331`), qui atteint les skills **même en lecture
seule** (`--allowedTools Read Grep Glob`, joué le 01/12 : titre de `contre-epreuve` rendu, aucun
refus). Le manque réel était l'**alignement** :
- ✅ **2026-12-01 — le registre `skills` porte les CINQ familles** (il ne comptait que les skills de
  prompt, quand sa page en montrait cinq) : fiches par nom (`skills_catalog.entries`, une lecture,
  celle de la page), un nom unique d'une famille à l'autre (garde) ;
- ✅ **2026-12-01 — l'assistant d'un développeur liste et lit tout skill par son nom**
  (`dev_tools.dev_read_skill`, par `skills_catalog.read_skill`) ; sa compétence `assistant-dev` lui
  dit de lire le skill qui s'applique AVANT d'agir et d'en suivre la méthode avec ses outils ;
- ✅ **2026-12-01 — c. le relecteur au contexte neuf** est le `§0 bis` de `/reverif` (un agent neuf,
  lancé dès l'inventaire, qui reçoit le diff, la demande de Fabien et les règles — jamais les
  conclusions de la session —, et dont chaque écart se confronte au code). **Première passe, le
  jour même, sur ce livrable et E2** : aucun blocage, cinq écarts confirmés au code et corrigés
  avant le commit — dont l'absence de tout geste pour REJETER une proposition de souvenir, que ma
  propre relecture n'avait pas vue (détail : `WAMA_MEMORY §6`). ⏳ le même comme mode du concile ;
- ⏳ les portes déclarées dans nos skills, l'exécution par tâches (avec D2), et une mesure « à la
  EvoSkill » (sentient-agi, Apache 2.0 : un skill n'est gardé que s'il améliore un score sur des
  cas mis de côté — chez nous, les tours réels rejoués comme pour B2).

---

## 8. La méthode de veille — pour que ce document ne redevienne pas réactif

La promesse du 2026-08-20 (*passe trimestrielle et non réactive*) est restée lettre morte treize
mois, faute d'être écrite quelque part d'exécutable (§1, constat 3). Elle est écrite ici.

**Passe trimestrielle, trois gestes, une demi-journée :**

1. **Re-mesurer WAMA, pas relire ce document.** La table du §4 se refait avec les mêmes commandes
   (les lignes citées bougent) ; une case qu'on ne remesure pas devient un constat faux qu'on cite
   avec l'assurance de celui qui a lu la doc.
2. **Ne regarder que les axes, pas les produits.** Un produit nouveau n'entre au §3 que s'il apporte
   une capacité **qu'aucune ligne du §4 ne couvre**. Sinon il va au §3 en une ligne, ou nulle part.
3. **Dater et marquer.** Tout fait externe reçoit sa date ; un fait externe non daté est un fait
   faux en puissance (cas vécu : `wire_api`, et `sampling` déprécié trois semaines avant cette
   passe).

**Critère d'entrée d'une capacité dans les écarts (§5)** — les trois à la fois :
elle est **mesurable chez nous** (une ligne de code la contredit ou l'atteste) · elle sert le
**produit** (un labo qui pilote des apps média/IA), pas l'agent de code · elle **n'a pas déjà sa
brique** dans `common/` en attente d'adoption — auquel cas ce n'est pas un écart de harnais, c'est
un portage.

⚠ **Ce que la veille ne fait pas** : lire le code des produits. Le skill `/cartographie` est fait
pour ça et suppose un corpus **local** déclaré dans `wama-dev-ai/corpus.py` ; aucun de ces produits
n'en a un, et quatre sont fermés. Si un jour une décision dépend du **code** d'un harnais (et non
de sa doc), c'est une passe `/cartographie` à part entière, avec son corpus déclaré.

---

## 9. Le plan — cinq chantiers, dans cet ordre

> ⚠ **Réécrit le 2026-09-20** : la version du 19/09 était une table de six questions, jugée
> *« encore vaporeuse »* — à raison. Chaque chantier dit maintenant **quoi**, **où** (le fichier),
> **quel contrat**, **ce qui l'atteste**, et **de quoi il dépend**. ~~Aucun n'est commencé : cette
> page reste un document de veille, pas un journal de travaux.~~
>
> **État au 2026-10-29 (corrigé le 2026-10-31, d'après les blocs d'état de chaque chantier
> ci-dessous)** : chantier 1 ✅ (`61e3e947`) · 2 🔄 (la marque `@tool_effect` livrée,
> l'approbation non) · 3 ✅ *(relevé du 2026-12-26 : l'approbation est livrée depuis le 01/12
> (`services/pending_actions.py`) et le chantier 3 depuis le 16/11 ; restent les suites écrites dans
> leurs blocs.)* · 4 ✅ pour le web (flux SSE des étapes, écart 8) · 5 ✅ SOLDÉ
> (2026-10-11).
>
> **Le fil qui les ordonne** : on rend la boucle **correcte** (1), puis **sûre** (2), puis
> **mesurable** (3), puis **lisible** (4) ; la dette de configuration (5) n'attend personne.

### Chantier 1 — Borner le résultat d'outil, et réévaluer la bascule DANS la boucle *(écart 2)*

> ✅ **LIVRÉ le 2026-10-28 (`61e3e947`)** — premier palier du chantier « multi-agents » (§7.4).
> - **Budget : 24 000 caractères** (`TOOL_RESULT_CHARS`, décision de Fabien le 28/10), et non les
>   8 000 recommandés ci-dessous : 8 000 aurait coupé à chaque appel `read_web_page` (8 000 +
>   l'enveloppe), `read_doc` et `get_item_result` (20 000), qui se bornent déjà eux-mêmes, et
>   mieux. 24 000 = 20 000 + 20 % pour le JSON, la marge de Codex. Ce qui est coupé aujourd'hui :
>   `get_item_detail` d'une longue transcription et `list_user_files`, sans plafond.
> - **Forme** : un en-tête qui donne la taille d'origine, puis le début et les 4 000 derniers
>   caractères (`get_item_result` range `truncated`/`total_chars` en fin de dict). L'historique
>   garde sa coupe brute à 600.
> - **Où** : la seule ligne qui envoie un résultat au modèle, dans la boucle. **Pas** dans
>   `execute_tool` : l'API v1, MCP, le Studio, les actions programmées et le récit des fins de
>   tâche en ont besoin entier. La trace et l'étape diffusée gardent l'intégral.
> - **Bascule** : jugée après chaque résultat d'outil, seul ajout qui grossit le contexte. Coût
>   d'une itération ordinaire : une somme de longueurs ; la fenêtre est lue une fois par modèle
>   et par tour, la sélection ne tourne qu'au dépassement. Jamais vers une fenêtre plus petite.
> - **Atteste** : `tests_tool_result_budget` (9), contre-épreuves faites (borne retirée → 3
>   rouges ; coupe du seul début → 1 rouge).
> - **Après un REFUS aussi (2026-12-25, fil 79)** : la bascule ne compte que la conversation ; les outils
>   déclarés à côté pèsent davantage (256 outils natifs : 282 931 caractères, contre 122 063 pour le prompt
>   système, qui en porte déjà la liste en texte — environ 127 000 jetons par tour avant le premier mot). Gemma
>   (128 000 chez ILaaS) refusait donc CHAQUE tour, par un HTTP 400 vide en flux, et le fil gardait son modèle.
>   Un modèle TIRÉ qui refuse un tour trop long passe au relais, outils comptés (`_refused_too_long`) ; un
>   refus muet ne compte que si la taille réelle dépasse la fenêtre connue. Les fenêtres d'ILaaS, qu'il ne
>   publie pas, sont mesurées et DÉCLARÉES aux manifestes (`context_length` : gemma-4-31b 128 000, qwen-3.8-27b
>   262 144, llama-3.1-8b 131 072, mistral-small-4-119b 65 536 ; mistral-medium-latest non donnée).
>   Le jugement d'avant l'appel ne change pas : y compter les outils écarterait d'un coup tous les modèles à
>   131 000 jetons de tous les tours — à décider avec la piste ci-dessous, photo des tirages à l'appui.
>   🔄 *(relevé du 2026-12-26 : le texte ne porte plus que l'index et la déclaration native que les noms,
> rien n'est déclaré pour les modèles de `tools_from_index` (`46a6b254e`) ; reste à mesurer
> llama-3.1-8b.)* **À trancher par Fabien** : ⏳ `decision:assistant-liste-outils-une-fois` ne plus envoyer la liste d'outils DEUX fois (texte et
> déclaration native) à
>   un modèle qui reçoit la déclaration.
> - **Le POIDS d'un envoi (même jour)** : ILaaS accepte 2 052 Ko et refuse 3 929 Ko (« 413 »), Albert accepte
>   les deux. Déclaré par la source (`max_request_bytes`) ; au-delà, les images sont réécrites en JPEG, puis
>   les plus anciennes retirées, en le disant à leur place (`llm_utils._pictures_within`).
>   *Corrigé le soir même* : ILaaS a plusieurs serveurs d'entrée et l'un est plus strict (1 881 Ko refusés
>   2 fois sur 10 ; 942 Ko, jamais). Une seule mesure par taille ne le voyait pas : la limite passe de 2 Mo à
>   960 000 octets. Un tour de six regards sur Blender y était refusé.
> - **Reste** : la coupe intelligente À L'OUTIL de `get_item_detail` (second commit prévu
>   ci-dessous) ; un budget par modèle tiré du catalogue, comme Codex (plus tard).

| | |
|---|---|
| **quoi** | deux corrections au même endroit : (a) tout résultat d'outil est **borné** avant d'être réinjecté, et la troncature est **dite au modèle** (« 47 éléments, 5 montrés — rappelle l'outil avec un filtre ») plutôt que silencieuse ; (b) `_route_model_by_context` est appelé **à chaque itération**, pas une fois avant la boucle |
| **où** | `wama/common/services/assistant_engine.py` — l'injection `:730-734`, l'appel de bascule `:670`, la boucle `:696` *(lignes du 20/09 ; au 2026-10-31 : injection `:2644`, bascule `:2660`)* |
| **contrat** | un budget de caractères **unique et déclaré** (pas un par appelant) ; la bordure produit un texte qui reste **actionnable** par le modèle ; la bascule ne redescend jamais de modèle en cours de tour (sinon le tour change de voix au milieu) |
| **atteste** | un test avec un faux outil rendant 200 ko : le message injecté tient dans le budget, contient la mention de troncature, et la fonction de bascule a été appelée **autant de fois que d'itérations** |
| **dépend de** | rien. C'est le seul chantier qui peut commencer aujourd'hui |
| **ne pas faire** | le déchargement vers fichier façon *deepagents* : il suppose un espace de travail par conversation, donc une décision de stockage. **Borner d'abord, décharger peut-être jamais** |

**Mesures du 2026-09-22 (base réelle, compte admin, lecture seule) — elles RÉDUISENT la justification
de départ, et c'est à savoir avant de commencer :**

- **Le débordement n'est PAS un problème aujourd'hui.** Fenêtres du parc installé : 262 144 jetons
  (`qwen3.6:35b`, `qwen3.8`, `qwen3.5:4b`, `gemma4:12b`) → budget calculé `context_length × 4 × 0,6`
  = **629 145 caractères** ; 131 072 pour `gemma4:e4b`. C'est un bug LATENT (petite fenêtre : cloud,
  futur modèle local), pas un incident.
- **Le coût réel est ailleurs** : `messages` s'accumule et **chaque itération renvoie tout le passé**
  (`_llm_call(messages…)` dans la boucle, ajouts juste après). Tailles mesurées d'un résultat
  d'outil : `get_item_detail` sur une transcription **61 642** et 26 442 caractères (médiane de tous
  les détails : **480**) ; `list_my_items` 14 429 ; `list_ai_models` 14 099 ; `list_registries` 5 980.
- **Cible précise** : les outils de LISTE se bornent déjà (`list_my_items` a `limite` 1-100 et rend
  `total`/`returned` ; `list_ai_models` a `limit=50`). Le non borné est le **détail d'un item**.

**Cinq choix — dont DEUX tranchés par Fabien le 2026-09-23** (*« on peut déjà faire appliqué au
local et au cloud, la trace d'audit garde le résultat complet »*) ; les trois autres restent
recommandés et attendent sa réponse :

| choix | recommandation | pourquoi |
|---|---|---|
| valeur et domicile du budget | **8 000 caractères**, une constante nommée dans `assistant_engine` | s'aligne sur la famille existante (`llm_utils` tronque à 8000 ×2, `read_web_page(max_chars=8000)`, `web_search.DEFAULT_MAX_CHARS=12_000`) |
| local seul ou cloud aussi | ✅ **TRANCHÉ 23/09 : les deux** | le cloud a de grandes fenêtres mais se paie au jeton — c'est là que la borne rapporte le plus |
| la trace garde-t-elle le résultat complet | ✅ **TRANCHÉ 23/09 : oui** — on borne ce qui part au MODÈLE, jamais `tool_steps` | c'est la trace d'audit et la matière du chantier 3 ; contrepartie : un tour peut stocker ~60 ko de JSON |
| borner aussi à l'outil | **oui, mais séparément** (deux commits) | la borne de boucle est un FILET pour tout outil futur ; `get_item_detail` mériterait une coupe intelligente (début + fin d'une transcription) |
| dernière itération | ne pas y toucher dans ce chantier — mais la fin de boucle rend `messages[-2]` (le texte du modèle, pas une réponse construite) : comportement surprenant, signalé | hors périmètre |

Tests prévus (dans `wama/common/tests/tests_assistant_surfaces.py`, qui a déjà l'idiome `mock.patch`) :
faux outil de 200 ko → le message injecté tient dans le budget ET dit qu'il est tronqué ; un résultat
de 480 caractères passe **octet pour octet** (contre-épreuve) ; sur un tour à 3 appels d'outil, la
bascule est appelée **3 fois**, en local et sur un chemin cloud. Ampleur : ~40 lignes, un fichier,
aucune migration, aucun changement de contrat de surface.

> ⚠ **Relevé le 2026-12-14 (Fabien : « il me semblait qu'on avait géré ça »)** : le choix
> « les deux » n'avait été tenu qu'à moitié. La BORNE valait en local et sur le cloud ; la BASCULE
> restait sous `if local` (`run_assistant_turn`), donc un distant qui débordait rendait l'erreur du
> fournisseur (`llm_utils.provider_error_text`), et le relais sur panne (`_failover_target`) ne
> s'en saisit pas, ce n'est pas une saturation. ✅ **Livrée le jour même** : la fenêtre se lit au
> catalogue pour tout modèle (`_window_chars`, `context_length` que les listes des fournisseurs
> publient) ; un distant TIRÉ qui ne la tient plus, au départ ou après un résultat d'outil, passe au
> relais du tirage rejoué parmi les fenêtres qui tiennent (`_wider_model`, relais dit à
> l'écran) ; un modèle CHOISI ne bascule pas seul (même règle que la panne). Garde
> `tests_tool_result_budget.RemoteWindowRelayTest`. ⏳ Pas de résumé des tours anciens (compaction),
> historique borné en tours et non en caractères, pas de `num_ctx` envoyé à Ollama
> (`WAMA_LLM.md`, même date).

### Chantier 2 — La marque d'ÉCRITURE, et l'approbation qu'elle déclenche *(écart 1b)*

> ✅ **Le MODE AUTO des accords, le 2026-12-25** (Fabien : *« Je demande d'ajouter un objet en 3d dans
> Blender et à chaque nouvelle proposition, je dois valider […] un système de mode auto comme dans
> Claude, qui identifie certains risques pour les limiter et ne demande de validation que dans les cas
> qui le nécessitent (installation d'app, de librairies, de modèles, génération de manifestes […]) »*).
> Mesuré avant : 73 des 254 outils de WAMA demandent l'accord, et ce sont déjà les gestes durables de
> la règle du 01/12 (installer, retirer, partager, droits, valider) ; ce qui fatiguait était l'autre
> porte, les programmes EXTERNES, où TOUT outil qui écrit demandait (12 appels de Blender dans le fil du
> 24/12, dont 6 attendaient encore). Livré :
> - le réglage **« Accords »** de l'assistant (`assistant/params.py`, `approvals` : « Auto » par défaut,
>   ou « Toujours demander ») ;
> - en auto, un appel externe se LIT avant de partir (`mcp_external.approval_reasons`) : une lecture
>   part ; un outil déclaré à demander (`mcp_ask_first`) ou qui écrit sans lecture déclarée attend ;
>   un outil qui exécute du CODE (déclaré par la source : `mcp_code_args`) part si l'arbre du code
>   (`code_risks`, AST, jamais exécuté) n'y relève rien. ⚠ **Corrigé le jour même, relecture à neuf** :
>   la première lecture était une LISTE NOIRE (`open`, `exec`, `getattr`… et les noms risqués de la
>   source) — le relecteur a fait passer sans accord `__builtins__['__import__']('os').system(…)`, un
>   `from bpy.ops import wm`, un `**{'filepath': …}`, `bpy.ops._op_call`, `bpy.ops.render.render(…)`
>   et une vingtaine d'autres. Elle est devenue une **LISTE BLANCHE**, la nature de
>   `manifests/codegen/source_safety.expression_error` : un nom libre doit être DÉFINI par le code, un
>   module déclaré (`mcp_code_modules`, `bpy` fourni sans import) ou une fonction intégrée pure
>   (`SAFE_BUILTINS`) ; tout attribut `_…` et tout `**` demandent ; les espaces d'appels se déclarent
>   par membres admis (`mcp_code_gates` : `bpy.ops.mesh`, `object`, `transform`… — `render`, `image`,
>   `text`, `sound`, `wm`, `ed`, `extensions` demandent), et le module qui les porte ne se manie qu'en
>   accès direct ; restent les noms risqués de la source (`mcp_code_risky_names` : fichiers —
>   `filepath*`, `base_path`, `save*` —, code programmé — `driver_add`, `expression`, `handlers` —,
>   presse-papiers, retrait — `remove`, `*_remove`, `clear*`, `join`…), sauf le retrait d'un DÉPLACEMENT
>   déclaré (`mcp_code_moves` : `unlink` puis `link` de la même valeur). L'accord montre POURQUOI
>   (« accord demandé : touche .remove ») ; `call_tool` refait le même jugement ; un réglage illisible
>   rend « toujours demander » ;
> - une action partie seule est suivie de la VUE du programme dans son résultat
>   (`mcp_external.view_after`), comme après un accord (`look_after`) ;
> - les outils de WAMA gardent leur marque : le mode ne change rien à installer, retirer, partager,
>   écrire un manifeste ou le code de WAMA. Rejoué sur les 12 codes réels : 8 partent seuls (dont 4 qui
>   DÉPLACENT un objet neuf dans la collection de WAMA), 4 attendent (ils retirent des objets) ; et
>   39 sondes (les contournements du relecteur compris) attendent toutes.
> - **les RETRAITS, après une copie (même jour)** — Fabien : *« Wama me demande sans arrêt mon accord. Ce
>   n'est pas gérable »*. Relevé au fil 79 : trois demandes sur trois pour le seul `.remove`, le modèle
>   vidant sa propre collection avant de la refaire. WAMA prend une COPIE de la scène avant la première
>   action qui écrit d'une demande, puis avant chaque code qui retire après une écriture
>   (`mcp_external.saved_before`, `mcp_backup` de la source : `save_as_mainfile(copy=True)`, les vingt
>   dernières et la première du jour de chaque fichier dans `wama_backups` du dossier de données de
>   Blender). Un code dont les SEULS risques sont des retraits que cette copie rend
>   réversibles (`mcp_code_restorable`) part alors seul ; copie manquée (image peinte non enregistrée
>   comprise), ou tout autre risque, l'accord est demandé. Rejoué sur les 11 codes réels en base : 6
>   accords avant, 1 après (une erreur de syntaxe). ⏳ Revenir à une copie se fait dans Blender
>   (Fichier > Ouvrir) : pas de geste dans WAMA ;
> Gardes : `tests_mcp_client.ExternalProgramsTest` (lecture du code, contournements, déplacement, mode
> auto et sa vue, « toujours demander », raison montrée), geste navigateur
> `common.assistant_approvals.ui` (le réglage rendu, enregistré, relu, lu par la règle). ⏳ Un modèle de
> la mesure du risque (classifieur appris) : non décidé. ⚠ Remarques de la relecture, non tranchées :
> le réglage est montré à tous les comptes alors qu'il ne change rien hors administrateur (le schéma
> n'a pas de réglage réservé par niveau) ; « Auto » est le défaut pour tous ; une action partie seule
> coûte une vue, décrite par le modèle de vision local quand le modèle du tour ne voit pas les images.
> ⚠ **Seconde relecture à neuf, sur la correction elle-même (`f4e816d70`)** : la liste blanche des NOMS
> ne suffisait pas — un `open = None` jamais exécuté, un paramètre `open`, `except … as __import__`
> rendaient la fonction « définie » ; `(x for x in [0]).gi_frame.f_builtins['open']` atteignait les
> intégrées sans un nom privé ; `from random import _os`, et un `match` dont les motifs lisent des
> attributs par des CHAÎNES (`clipboard=cb`) — quatre contournements prouvés à l'exécution. Corrigé :
> la liste blanche des TYPES de nœuds (`_CODE_NODES`, le cœur de `expression_error` étendu aux
> instructions : `match`, `class`, `global`, `del`, `async`, `yield` demandent), aucune liaison d'une
> intégrée non pure ni d'un `__…`, aucun import d'un nom privé, les attributs d'introspection
> (`gi_`, `f_`, `tb_`, `co_`…) refusés ; la suite d'attributs se lit par `source_safety._chain` (plus
> de recopie). Côté Blender, les opérateurs qui retirent ou écrivent dans un membre admis
> (`objects_remove_all`, `delete_loose`, `ocean_bake`, `text_paste`, `copybuffer`) : noms CONTENUS
> (`*remove*`, `*delete*`, `*clear*`, `*bake*`…), plus `texts`/`use_module`, `props`, `bpy.path`. Le
> déplacement n'excuse plus le retrait que si le `link` le SUIT sans condition, sur une collection
> nommée sans appel. Rejoué : 8 codes réels sur 12 partent toujours seuls ; des 65 sondes du relecteur,
> restent sans accord le vidage d'un maillage existant par `bmesh.to_mesh` (l'idiome de construction
> d'un maillage NEUF — la lecture ne sait pas lequel), et une boucle sans fin, qui gèle Blender.
> ⚠ Restes non tranchés : un `link` vers une collection nommée mais orpheline (`t = …new(); t.objects.link(o)`)
> sort l'objet de la scène ; les faux positifs (`nodes.clear()` d'un matériau neuf, `', '.join`,
> `list.remove`) demandent l'accord — la lecture ne suit pas d'où vient une valeur ; un administrateur
> qui accepte une proposition du rôle `task` peut encore réécrire `tool_api.py`, où vivent les marques
> d'accord des outils de WAMA (bloquer ce fichier fermerait l'essentiel du dev léger) ; le verrou d'une
> décision tient par Redis, côté WSL seulement (un processus Windows a un cache local). Une proposition
> interrompue est close (`APPLY_INTERRUPTED`) : rejouée, une insertion passerait deux fois. Les chemins
> d'une proposition se jugent CANONIQUES et sans casse (`run_task.guarded`), et `NEVER_WRITE` couvre ce
> qui déclare la garde (`external_sources.py`, `assistant/params.py`, `settings.py`, `role_utils.py`).
> ⚠ **Troisième relecture à neuf, sur `f0915c7bd`** — deux contournements de plus, sondés : un
> `import bmesh as bpy` jamais exécuté (dans un `if False:` ou une fonction) rendait `bpy.ops.render`
> et `bpy.ops.extensions` illisibles ; `bpy.ops.node.add_node(settings=[{'value': "…"}])` ÉVALUE une
> chaîne Python (le `node.py` des opérateurs de Blender, `bl_operators`, fait `eval(setting.value)`). Et le déplacement excusait un retrait
> que rien ne garantissait de suivre (`1/0`, `return`, `break` entre les deux, collection lue par un
> indice qui lève), des chemins passés EN POSITION (`strips.new_movie('m', 'C:/x.mp4', …)`),
> `exporter_export`, `cache_directory`, les préréglages (`*_preset_add` écrit un `.py`). Corrigé : un
> nom lié à un module ne se lie à rien d'autre (`_bound_names`) ; `bpy.ops.node` sort des membres admis ;
> un CHEMIN écrit dans une chaîne demande l'accord (`_ABSOLUTE_PATH`, règle commune) ; `export*`,
> `*directory*`, `*preset*` ; le déplacement réduit à la forme des codes réels (`moved` : le retrait
> seul, au besoin dans un `for` sur une suite d'attributs, suivi IMMÉDIATEMENT du `link` sur un nom).
> Côté dev léger : une proposition est marquée `APPLYING` avant sa première écriture, et close
> (`APPLY_INTERRUPTED`) si la commande meurt en route, pas seulement après le délai ; `NEVER_WRITE`
> couvre ce dont la garde DÉPEND (`source_safety.py`, `development_models.py`, `accounts/limits.py`) ;
> un fichier nommé sous deux casses n'a qu'une graphie. Rejoué : les 12 codes réels inchangés (8 seuls,
> 4 attendent pour `.remove`). ⚠ Restes, consignés : la collection orpheline (inchangé) ; ce qui MODIFIE
> l'existant sans le retirer part seul — `bmesh.to_mesh`, `obj.data = <neuf>`, `mesh.merge`,
> `edge_collapse`, `convert(keep_original=False)` ; une boucle sans fin et une allocation géante
> (`[0] * 10**12`) gèlent Blender ; faux positifs (`', '.join`, `nodes.clear()`, `list.remove`,
> `list.pop`) ; un `col` lié seulement dans une branche morte lève au `link` après le retrait ;
> `_chain` reste un nom privé emprunté à `source_safety`, et `_CODE_NODES` recopie le cœur de
> `_EXPRESSION_NODES` au lieu de le composer.
> ⚠ **Quatrième relecture à neuf, sur `ba51cce24` et `af4a72b68` (la copie avant retrait)** — sondé :
> `'{0._os.environ}'.format(random)` (et `format_map`, `{0.__globals__}`) lisait l'environnement du
> processus SANS accord — les champs d'un gabarit lisent des attributs que la lecture des nœuds ne voit
> pas ; `bpy.ops.object.simulation_nodes_cache_delete` partait seul après copie (motif `*delete*`) alors
> qu'il efface les dossiers de calcul sur le DISQUE, que la copie du `.blend` ne contient pas ; un chemin
> CONSTRUIT (`'C' + ':/x.mp4'`, `chr(47) + …`) passait en position à `strips.new_movie` ; dans une même
> demande, « vider, refaire, vider » ne prenait qu'UNE copie (le cache la rendait au même code) ; une
> vingtaine de copies suffisaient à effacer le point de retour ; deux annonces (description de la
> source, consigne aux modèles `tools_block`) disaient encore qu'un retrait attend. Corrigé : un gabarit
> `.format`/`.format_map` doit être une chaîne écrite et ses champs se jugent comme des attributs
> (`_template_fields`) ; une méthode d'une chaîne écrite (`', '.join`) n'est plus un nom risqué ni une
> copie ; `*cache*`, `new_movie`, `new_sound`, `new_image` aux noms risqués, jamais « restaurables » ;
> une écriture partie marque la copie périmée (`_changed`), le retrait suivant en reprend une AVANT de
> partir, et son résultat le dit (`copy_made_before`) ; la rotation garde les vingt dernières ET la
> première du jour de chaque fichier ; `NEVER_WRITE` couvre ce qui FABRIQUE ce que la garde lit
> (`mcp_client`, `mcp_server`, `backend_proposals`, `supervision_builtin`, `assistant-dev.md`) et les
> deux fichiers de tests qui la tiennent. Rejoué : les 12 codes réels inchangés. ⚠ Restes, consignés :
> un état HORS du `.blend` part seul sans copie possible (`bpy.types.VIEW3D_HT_header.draw = …`,
> `.append(…)` sur une classe d'interface, `bpy.app.translations.unregister`) ; `run_task.py --apply` lancé au terminal ne prend pas le verrou de
> `decide_task_output` (deux applications simultanées possibles) ; `'//note'` demande l'accord (le `//`
> relatif de Blender) ; `assistant_engine.py` et `tool_api.py` restent écrivables par une proposition
> alors que toutes les actions de l'assistant y passent par la garde (un `approved=True` ajouté
> supprimerait les accords) — **décision de Fabien attendue** : les garder ouverts au dev léger, ou les
> fermer et perdre l'essentiel de ce qu'il peut corriger.
> ✅ **Un accord ne se demande plus que pour un RISQUE (même jour)** — Fabien : *« il faut vraiment retirer
> les demandes de confirmation […] uniquement en cas de geste risqué »*. Des 18 accords de son fil 79, 13
> tombaient déjà avec la copie avant retrait (son serveur web n'avait pas été relancé) ; les 5 autres
> n'avaient rien de risqué : une faute de syntaxe, un code de plus de 6 000 caractères, un `getattr`, deux
> `__import__('math')`. `mcp_external._read_code` sépare désormais ce qui est RISQUÉ (l'accord) de ce qui ne
> se LIT pas (rendu au modèle, qui récrit dans le même tour — rien d'exécuté, `REWRITE`) ; un code long se
> lit comme un autre (60 000 caractères), sa longueur ne compte que s'il faut le montrer ; une image non
> enregistrée ne fait plus refuser la copie : elle y est nommée, et seul un code qui touche aux images
> attend (cinquième relecture : qui RETIRE en pouvant atteindre une image). Rejoué sur les 44 codes réels du fil : 0 accord, 4 à récrire. « Toujours demander » reste le mode
> manuel, inchangé.
> ⚠ **Cinquième relecture à neuf, sur `991b264e5` et `789ae301c`** — sondé : `functools`, admis le jour même,
> ouvrait l'exécution sans accord (`update_wrapper(…, updated=('__globals__',))` verse les globales d'un
> module dans celles du code, et un `_os` lié dans une branche morte devenait « défini » : `_os.getcwd()` a
> rendu le dossier de WAMA) ; `bpy.context.path_resolve('preferences.filepaths')` atteignait la
> configuration (l'exécution automatique des scripts) et le presse-papiers par une CHAÎNE ; un retrait
> ACCORDÉ (« toujours demander ») après une écriture ne reprenait pas sa copie ; la rotation ne gardait que
> la première demande du jour, et une copie qu'elle ne pouvait effacer faisait croire la nouvelle ratée ;
> une image peinte non enregistrée s'atteignait sans le mot `images` (`node.image` + `batch_remove`) ; un
> accord pour un risque lisible taisait ce qui ne se lit pas dans le même code (« touche .filepath » seul,
> avec un `__import__('os')` à côté) ; `ffmpeg.format = 'MPEG4'` était lu comme un gabarit. Corrigé :
> `functools` aux modules à éviter (`_NEEDLESS_MODULES`, rendu au modèle) ; aucun nom privé ne se lie
> (`_` seul reste libre) ; `path_resolve` aux noms risqués ; `call_tool` reprend la copie de tout code qui
> retire (`_removes`), accord ou non ; la rotation garde aussi toutes les copies des trois dernières
> heures et ignore ce qu'elle ne peut effacer ; une image non enregistrée fait demander tout retrait qui
> peut l'atteindre (`_REACHES_IMAGES` : `image`, `batch_remove`, `user_`) ; l'accord montre aussi ce qui
> ne se lit pas (« ne se lit pas : … ») — le choix de demander l'accord pour un code à la fois risqué et
> illisible est gardé ; un `.format` ÉCRIT est un réglage ; `NEVER_WRITE` couvre ce qui POSE ou PORTE la
> garde (`common/apps.py`, `common/runners.py`, `accounts/models.py`, les `__init__` des paquets gardés,
> `AGENTS.md`, `CLAUDE.md`). ⚠ Restes, consignés : `*cache*` demande l'accord pour un réglage de cache
> ordinaire (`point_cache.frame_end`) ; `*remove*` prend une copie inutile pour `o.name.removeprefix(…)` ;
> `bpy.data.images['x'].scale(…)` écrase des pixels non enregistrés sans rien retirer (la famille « modifie
> l'existant ») ; `NEVER_WRITE` reste une liste NOIRE — **décision de Fabien attendue** : lister plutôt ce
> qu'une proposition du dev léger PEUT écrire.
> ✅ **Tranché le même jour — deux listes qui s'échangent, et Claude dans les cas de doute** (Fabien : *« Le
> dev léger, c'est du dev qui a besoin de tous les outils […] élargir progressivement les capacités de WAMA à
> s'auto-maintenir puis s'auto-améliorer. Pourquoi proposes-tu de restreindre ? […] deux listes dont le
> contenu pourrait s'échanger […] une règle universelle et qui ne restreint pas trop. On peut ajouter une
> garde de vérification et d'accompagnement systématique de Claude dans les cas de doute »*). La question
> posée (fermer `assistant_engine.py` et `tool_api.py`) partait d'une lecture fausse du dev léger : un dev
> BORNÉ. Elle tombe. `NEVER_WRITE` est remplacée par UNE règle, `wama/common/services/dev_write_rules.py` :
> le GÉNÉRÉ est refusé (migrations, `staticfiles/`, sorties des rôles, `.git`, venvs, `media/`, `AI-models/`
> — une frontière de la route, pas une méfiance) ; le RELU (`REVIEWED` : ce qui pose, porte ou déclare une garde, la doctrine,
> le harnais, cette déclaration) et le LIBRE (`WRITABLE`, et tout ce qu'aucun motif ne nomme) se précisent
> l'un l'autre — le motif le plus précis l'emporte, une égalité va à la relecture (`.claude/**` relu,
> `.claude/skills/*/SKILL.md` libre : WAMA améliore ses propres procédures). Le DOUTE vient aussi du
> contenu : une ligne changée qui nomme une garde (`GUARD_NAMES` : `approved`, `confirm`, `is_admin_tier`,
> `rmtree`, `subprocess`…), où qu'elle soit — c'est ce qui laisse `assistant_engine.py` et `tool_api.py`
> libres. Une proposition en doute s'applique sur le « oui » de l'administrateur PUIS le verdict de Claude
> Code, en lecture, sur CE diff (`dev_tools._claude_review`, empreinte du diff contrôlée par
> `run_task.apply_output`, y compris au terminal) ; le « oui » vaut pour la suite : la ronde du veilleur
> applique ce que Claude approuve et prévient une fois (`advance_claude_reviews`), ou close la proposition
> avec sa raison, que le rôle reprend. Échanger une ligne d'une liste à l'autre, c'est écrire ce fichier :
> relu, donc. Une application à la fois, d'où qu'elle vienne (fichier `.lock` exclusif — le reste « le
> terminal ne prend pas le verrou » est soldé). Garde : `tests_dev_ai_task_role` (règle, verdict,
> application sur le verdict de CE diff, relecture puis application sans redemander), huit contre-épreuves.
> ✅ **Restes Blender soldés (même jour)** : `*cache*` remplacé par les seuls caches du DISQUE (`ptcache`,
> `simulation_nodes_cache_*`, `free_*`, `cachefile_*`) — `point_cache.frame_end` part seul ; une méthode de
> `str` qu'un MOTIF atteint (`o.name.removeprefix`) n'est plus un retrait, un nom risqué exact (`join`) le
> reste (`_TEXT_METHODS`) ; ce qui change le PROGRAMME hors du fichier demande l'accord, jamais rendu par une
> copie — un membre écrit ou une fonction accrochée à une classe de `bpy.types` (déclaré :
> `mcp_code_classes`), `bpy.types` ou une de ses classes rangée sous un autre nom (rendu au modèle),
> `translations` ; et les PIXELS d'une image peinte non enregistrée sont copiés à côté du `.blend`
> (`Image.save(save_copy=True)`, éprouvé sur un Blender 5.3 séparé, dossier de données redirigé : scène
> inchangée, pixels relus égaux, la rotation les emporte avec leur copie) — retoucher une image
> (`scale`, `pixels`) n'en perd plus rien, et seule une image dont la copie échoue fait encore demander un
> retrait qui peut l'atteindre. `'//note'` reste demandé : `//` est le chemin RELATIF de Blender, il écrit à
> côté du fichier ouvert — un choix, pas un faux positif.
> ✅ **Sixième relecture à neuf (même jour, sur `58d945943`), corrigée** — trois bloquants, dix à corriger,
> confirmés à la ligne :
> - **Le doute par les noms ne voyait pas la porte des accords** : `assistant_engine.py:3596` importe
>   `gate as approval_gate` ; retirer l'appel `approval_gate(…)` ne nommait aucun mot listé. Les noms gardés
>   sont désormais aussi DÉRIVÉS de `REVIEWED` : tout nom qu'un fichier importe d'un module relu, sous son
>   alias, et le module relu lui-même (`guard_names_of`) — déclarer un fichier relu suffit. `GUARD_NAMES`
>   gagne les portes nommées hors des fichiers relus (`tool_accessible`, `tool_effect`, `held_args`,
>   `model_call`, `privacy_gate`…) et les exécutions (`exec`, `eval`, `importlib`, `os.popen`, `sys.modules`) ;
>   un `_` ne coupe plus un nom (`create_subprocess_exec`), les espaces autour de `=` non plus
>   (`shell = True`) ; les lignes changées se lisent des textes avant/après, plus du diff (une ligne
>   retirée `-- confirm` passait pour un en-tête) ; l'en-tête d'un `.md` (`allowed-tools`, `hooks`) est un doute.
> - **Un module libre chargé par `django.setup()` pouvait remplacer la règle avant qu'elle juge** :
>   `run_task.py --apply` (et `--plan`) ne charge plus ni Django ni aucun module du dépôt hors de lui-même et
>   de la règle, chargée seule par son fichier. ⚠ **Ce que la règle ne peut pas** : rendre inoffensif un
>   fichier Python LIBRE — tout code chargé par WAMA s'exécute avec ses droits, et un détour écrit pour ne
>   nommer aucune garde n'est vu que par l'administrateur qui lit le diff (rien n'est commité). Elle attrape
>   l'affaiblissement par MÉGARDE ; faire relire par Claude TOUTE proposition de code exécutable est
>   l'autre lecture — **décision de Fabien attendue**. → *Tranchée le 2026-12-26 : aucune relecture
>   systématique, Claude relit à la demande ; `--plan` et la relecture automatique sont retirés
>   (« PALIER 1 » ci-dessous, `46b57206c`).*
> - **Ce qui fabrique le verdict n'était pas relu** : `claude_code.py` entre au relu, avec
>   `program_scripts/**` (exécuté dans Blender comme lecture, sans accord — `c2b99da05`), la confidentialité,
>   l'accès (`middleware`, `api_keys`, `tool_declarations`), les secrets (`.gitleaks.toml`,
>   `check_secret_leaks`), l'isolation des tests et les tests-gardes (route d'installation, médias, cache,
>   langue).
> - **La relecture porte sur ce qui sera écrit** : `run_task.py --plan` rend contrôles, doutes, diff et
>   empreinte À CET INSTANT ; `dev_tools` fait relire CE diff (`_task_plan`) — un fichier qui bouge après le
>   verdict fait relancer la relecture d'elle-même (une impasse avant). Le relecteur est un JUGE : lecture
>   seule, SANS les outils de WAMA (`mcp=False`, comme l'arbitre d'un concile) ; tâche et diff lui sont
>   donnés comme DONNÉES, dans une clôture plus longue que tout ce qu'ils portent ; seul compte un verdict
>   sur la DERNIÈRE ligne, sans condition. Un texte pseudonymisé par la porte de confidentialité est noté
>   (`pseudonymised`) — l'empreinte reste celle de l'original.
> - **Le veilleur** ne notifie plus à chaque ronde une attente passagère (écriture de Claude Code en cours,
>   décision en cours : `retry`) ; le « oui » d'un compte qui n'administre plus s'arrête, dit une fois.
> - **Une application à la fois par ARBRE**, quelle que soit la proposition (deux propositions sur un même
>   fichier s'écrasaient) ; un verrou laissé par une application tuée se reprend après 120 s.
> - **L'arbre jetable du banc (M7)** s'applique sans relecture : décision du 2026-12-21, « les édits s'y
>   appliquent sans geste humain » — le banc comptait le refus comme une faute du modèle.
> - **Un fichier en CRLF le reste** (il était réécrit entier en LF, sans que le diff relu le montre).
> - **Blender** : une accroche rangée ou passée (`hook = bpy.types.X.append`, `map(…append, …)`) est rendue
>   au modèle ; `use_disk_cache`/`use_external` demandent l'accord ; une réécriture de pixels (`.scale(`,
>   `.pixels`, `foreach_set`) prend une copie neuve après une écriture de la même demande ; la copie des
>   pixels est SANS PERTE (PNG, OpenEXR pour une image flottante — elle reprenait le format de l'image, un
>   JPEG) et numérotée (`Tex.001` et `Tex 001` s'écrasaient) — éprouvé sur un Blender 5.3 séparé : JPEG
>   repeint, image flottante, noms jumeaux, état de la scène inchangé, pixels relus égaux.
> - Restés tels quels : `translations` met aussi en doute `pgettext_iface` (faux positif sans gravité) ;
>   `free_*`/`cachefile_*` ne s'atteignent aujourd'hui que par `bpy.ops`, déjà gardé.
>
> 🔴 **DÉCISION DE FABIEN DU 2026-12-26 — le dev depuis l'assistant avance PAR PALIERS** (après la
> septième relecture à neuf) : *« Rien n'est commité automatiquement […] il faut soit que le code soit
> correct et ne casse rien, soit que l'on puisse se rendre compte d'erreurs ajoutées involontairement et
> donc ajouter systématiquement les tests nécessaires […] Ce que j'imagine, c'est avancer par paliers.
> Par exemple, commencer par ne permettre du dev depuis l'assistant qu'en bac à sable, diagnostique +
> debug, dev prévu dans la route (app, lib, models). Donc du dev plutôt d'intégration, d'ajouts et de
> debug. Pas du dev profond de WAMA comme on fait ici. Pour git, l'assistant ne sait que consulter, pas
> commiter ni pusher. Pas de relecture systématique de Claude. Je le demanderai explicitement en cas de
> doute. Mais il faut vraiment que WAMA commence à être éprouvé sur le code […] améliorer ses
> compétences, capacités, son guidage lors de tâches de dev […] reprendre la supervision de Claude pour
> lancer des tâches de dev depuis l'assistant au lieu de les faire lui-même. »*
> Elle RENVERSE le défaut de `dev_write_rules` (tout ce qui n'est pas listé était libre : ce sera
> refusé, le PALIER déclarant ce qui s'écrit) et retire la relecture AUTOMATIQUE de Claude (le doute
> redevient une information montrée à l'administrateur). Ce qui en reste à écrire est le plan du
> palier 1, ci-dessous — ⏳, aucune ligne écrite à cette date. → *Le défaut n'est PAS renversé dans le
> code (constat du 2026-12-26, huitième relecture) : un fichier que rien ne liste est un « correctif », écrit
> après le « oui ». C'est la précision de Fabien, juste en dessous, qui le fonde — déboguer WAMA suppose
> de pouvoir en corriger les fichiers ; la zone profonde, elle, se liste.*
> Précisé par Fabien le même jour : *« pour les bugs, c'est déjà le cas […] Je voulais au contraire
> permettre le débug par wama sans forcément passer par Claude […] On améliore la route de diagnostic de
> l'assistant, mais on lui permet de faire les modifications lui-même sur proposition et après
> explications »* ; deux recommandations retenues : l'assistant passe par les RÔLES de la route (le rôle
> `task` n'écrit ni `manifests/` ni `wama/common/backends/`), et le débogage de WAMA par WAMA est un
> correctif comme un autre.
>
> 🔄 **PALIER 1 — écrit le 2026-12-26 (`46b57206c`)** :
> - **Une ZONE par fichier** (`dev_write_rules.rule_for`) — *généré* (migrations, `staticfiles/`, sorties des
>   rôles, venvs, `media/`, poids, `wama/sandbox_apps.json`) refusé ; *route* (`ROUTE` : `manifests/**`,
>   `wama/common/backends/**`) refusé, le refus NOMME le rôle qui l'écrit ; *profond* (`DEEP`, l'ancienne
>   liste `REVIEWED` + `dev_inspect`, `operations`, `sandbox`, `prompts/task.txt`, les hooks de lecture)
>   refusé au palier 1 ; *bac à sable* — une jumelle DÉCLARÉE au registre de l'arbre — écrit ; *correctif*
>   — tout le reste — écrit après l'explication et le « oui ». `.claude/**` est profond : WAMA n'améliore
>   plus ses skills de Claude à ce palier. `WRITABLE` (vide) sort nommément un fichier d'une zone refusée.
> - **Le doute devient une INFORMATION** (`guard_notes`, ex-`doubts`) lue avant le « oui » ; plus de
>   relecture automatique (`_claude_review`, `advance_claude_reviews`, `--plan`, `read_verdict`,
>   `review_request` retirés) — Claude relit à la demande (`dev_claude_code` en lecture).
> - **Une écriture se PROUVE** : une modification de code (`.py`, `.js`) vient avec un fichier de tests
>   modifié dans la même proposition et ses labels (`proof_problems` ; un label sous un paquet qui n'en
>   est pas un module n'existe pas) ; après l'application, WAMA lance ces tests en tâche de fond par le
>   lanceur de WAMA (`_verify_applied`, opération `tests` ; le lanceur joue aussi les contrôles système,
>   `manage.py check` seul coûtant 64 s mesurées) ; `dev_undo_task` (administrateur, accord) rend le texte
>   d'avant, à l'octet, tant qu'aucun fichier n'a bougé ; l'application exige que ce qui s'écrit soit le
>   diff ACCEPTÉ (empreinte sans les numéros de `@@`).
> - **Git en LECTURE pour l'assistant et pour Claude Code lancé par WAMA** (la ligne disait « pour tout ce
>   que WAMA lance » : trop large — le banc de code crée ses worktrees, `app_regen_check` fait un `checkout`
>   sur une branche de régénération, l'installeur de dépôts tiers aussi) : le CLI de Claude Code reçoit `--disallowedTools` sur
>   les verbes qui écrivent (`claude_code.GIT_WRITE_RULES`), et git lui-même refuse de déplacer une
>   référence ou de pousser (`GIT_READ_ONLY_ENV` : `core.hooksPath` = `scripts/git-hooks-read-only`, hooks
>   `reference-transaction` et `pre-push` — éprouvés sous git 2.43 WSL et 2.45 Windows).
> - **Les écarts de la septième relecture** : verrou du NOYAU (`flock`/`msvcrt`, rendu à la mort du
>   détenteur, même nom vu de WSL et de Windows — ⚠ un processus Windows et un WSL ne se voient pas :
>   l'assistant et la supervision appliquent depuis WSL) ; `--apply=x` et les abréviations ne chargent
>   plus Django (`writes_only`, `allow_abbrev=False`) ; fins de ligne gardées ligne par ligne ;
>   `GUARD_NAMES` gagne `unlink`, `os.remove`, `rmdir`, `delete` et ne note plus `model.eval()` ;
>   `assistant-dev.md` ne confie plus de commit à Claude Code ; une RÉÉCRITURE DE PIXELS dont la copie
>   échoue (ou qui atteint une image peinte que la copie n'emporte pas) demande l'accord
>   (`mcp_external.approval_reasons`). ⏳ restent : `cursor.execute` et l'alias court `r` (bruit) ;
>   `BLENDER_BACKUP` change encore `file_format` de l'image originale (voie envisagée : une image
>   TEMPORAIRE), UDIM non traité ; trois listes « jamais touché » (`NEVER_READ`, `DENIED_PARTS`,
>   `GENERATED`) ; la lecture AST des imports à déclarer à côté de `download_calls` / `library_index`.
> - **La route de DIAGNOSTIC de l'assistant** (`prompt_skills/assistant-dev.md`) : du symptôme à la ligne
>   (`get_supervision_state`, `dev_read_log`, `tool_usage`, `dev_search_code`/`dev_read_code`, `dev_git`,
>   `dev_db_query`, un test qui reproduit), ce qui est MESURÉ distingué de ce qui est INFÉRÉ ; puis
>   expliquer (cause, correctif, test, zone), proposer (rôle `task`, fichier de tests compris), montrer
>   diff et notes, appliquer au « oui », lire les tests, annuler ou relancer le service.
> - Garde : `tests_dev_ai_task_role` (zones, preuve, notes, diff accepté, annulation, verrou du noyau,
>   Django non chargé, fins de ligne, explication, tests lancés, git en lecture) et `tests_mcp_client`
>   (pixels). ✅ **l'essai réel** : joué deux fois le 2026-12-26, ci-dessous.
>
> ✅ **Essai réel (2026-12-26) — deux défauts débogués par l'assistant de bout en bout**, modèle
> `ilaas:qwen-3.8-27b`, l'utilisateur ne donnant que le symptôme et les « oui » :
> - *bac à sable*, `writer_01` : un document de référence illisible, sans consigne, donnait un document
>   INVENTÉ (`tasks.py`, une condition). Diagnostic juste dès la première réponse ; vingt tours pour arriver au
>   vert, la plupart à cause des OUTILS, puis un test que le rôle a écrit faux deux fois. La jumelle n'est pas
>   versionnée : la correction se perd à sa régénération ;
> - *correctif*, Reader : deux tests rouges depuis `place_model`. Sept tours, une seule proposition, 7 tests
>   verts. L'assistant a d'abord annoncé une erreur DÉDUITE du code, fausse ; mis devant le journal, il l'a dit
>   et a corrigé.
> - Ce qu'il fait bien : il distingue le mesuré de l'inféré quand il y pense, il refuse d'appliquer une
>   proposition qu'il juge mauvaise (une fois, pour trois raisons exactes), il n'annonce pas vert avant le
>   verdict. Ce qui reste faible : l'ordre qu'il donne au rôle n'est pas toujours confronté à la signature
>   réelle, et il lit la dernière erreur d'un test plutôt que tout son chemin.
> - Ce que l'essai a fait corriger dans les outils : la tâche d'un rôle bornée à 500 caractères (4 000) ; le mode
>   (lecture ou écriture) rendu au lancement ; une citation qui ne diffère du fichier que par la typographie ;
>   la signature au-dessus d'une tranche ; une proposition qui CRÉE un fichier de tests, perdue après la réponse
>   du modèle ; l'annonce de tests rouges, qui donnait leur compte et pas leur erreur (`failed_tests`) ;
>   `dev_search_code` sur un seul fichier, et de 145 s à 24 s sur tout le dépôt ; plusieurs labels en une suite ;
>   l'accord redit en entier au-dessus de la réponse (`pending_actions.report`).
> - ⏳ non éprouvé : un correctif sur du code en service (les deux essais touchent une jumelle et un double de
>   test), et la même boucle sur Discord — l'essai appelait le tour de conversation directement, l'outil de
>   développement dans le même processus. Dans la page web : le diagnostic, ci-dessous ; pas le correctif.
>
> 🔄 **Premier essai dans la page (Fabien, 2026-12-26, « choisis un échec et trouve sa cause », `gemma-4-31b`)**
> — un seul outil appelé, trois causes supposées, et le défaut choisi était corrigé depuis cinq heures. Lu dans
> le fil : la consigne `dev` ne se charge qu'au premier outil `dev_*`, que le modèle n'a pas appelé, et rien
> dans l'état des lieux ne disait que l'échec était dépassé. La consigne seule n'a pas suffi (rejeu : deux
> modèles expliquent encore le défaut corrigé, l'un propose de le corriger). Ce qui a tenu est dans la DONNÉE
> (`process_supervision.failures`, `get_supervision_state`) :
> - `overtaken` : un échec dont le même élément a réussi depuis, dont les mêmes tests sont repassés au vert, ou
>   dont le code a changé et la même tâche a abouti, sort des échecs OUVERTS, sa raison dite (5 sur 7 ce jour) ;
> - `changed_since` et `code_now` (administrateur) : les fichiers cités qui ont changé, la ligne telle qu'elle est ;
> - `job_id`, et `next_step` (administrateur) : les outils à appeler avant de répondre ;
> - `dev_job_status` nomme son journal (`log`) et dit un délai dépassé (code 124) au lieu de « n'a rien
>   renvoyé » ; `dev_read_log` accepte un nom donné avec son dossier.
> Rejeu de la même question avec ces données, six tirages, deux modèles : les six ouvrent la tâche avant de
> répondre, cinq nomment le délai dépassé. ⚠ Le sixième a changé d'échec en route et conclu à côté de ce qu'il
> avait lu ; un traitement arrêté sans exception (Composer) reste sans cause trouvée, faute d'un journal qui la
> dise.
>
> 🔄 **Neuvième relecture à neuf (2026-12-26, sur `1585c0db9` et `4aa907361`)** — aucun bloquant dans ces deux
> commits ; écarts confirmés à la ligne et corrigés, chacun gardé et contre-éprouvé :
> - ⚠ **plus ancien qu'eux, et le plus sérieux : une tâche Claude Code « en lecture seule » pouvait ÉCRIRE.**
>   `--allowedTools` ne fait qu'ajouter des autorisations à celles du dépôt, et `.claude/settings.json` accorde
>   `Edit`, `Write` et `Bash(python:*)`. Mesuré avec le CLI : fichier créé avec notre commande d'avant, outil
>   absent avec `--tools Read,Grep,Glob` ; les outils MCP de WAMA restent servis. Valait pour
>   `ask_claude_code`, `dev_claude_code` sans écriture, le fournisseur « abonnement » et l'arbitre d'un
>   concile, qui n'a désormais aucun outil (`claude_code.prepare`) ;
> - **la preuve pouvait être fausse** : `a.tests b.tests` dont seul `a` échoue comptait `b` rouge — les tests
>   rouges se lisent par leur NOM dans le journal (`red_labels`) ; un test retiré ou vidé comptait comme un test
>   qui change (`_adds_test`), et se dit maintenant à l'administrateur (`lost_tests`) ; une méthode absente ou
>   un module qui n'est pas un test passaient (`_label_exists`) ;
> - **l'annonce pouvait être fausse** : « VERTS » pour une suite de zéro test, « ROUGES » pour une base de tests
>   occupée (`test_verdict` : rouge, vert ou NON JOUÉ) ; l'erreur d'ORIGINE d'une trace chaînée donnée pour
>   celle du test ; un verdict rendu sur une modification annulée entre-temps ; une coupure non dite ;
> - une écriture coupée au milieu d'un fichier le laissait tronqué, et toute l'annulation refusée : chaque
>   fichier se pose d'un seul geste (`run_task._put`) ; arrêtée avant toute écriture, une application se
>   réessaie au lieu d'être close ;
> - la page Exploitation refusait plusieurs labels que la commande accepte ; un accord coupé au milieu d'un
>   bloc de code laissait la suite d'un fil Discord en code (`pending_actions._brief`) ; un fichier de tests
>   vide se remplit ; un fichier absent se refuse en lecture avant d'interroger le modèle ;
> - zones : `logs/` (les fiches y font preuve) n'est plus écrit, les `requirements` de tout dossier relèvent de
>   la route, les tests qui tiennent la zone profonde y entrent ; la barrière git refuse aussi `xargs`, `gh`,
>   `git remote` et les relais de `rtk`, et ses hooks passent bien de WSL à Windows à WSL (mesuré).
>
> 🔄 **Huitième relecture à neuf (2026-12-26, sur `46b57206c` et `8f36a95d4`)** — aucun bloquant, douze
> écarts confirmés à la ligne et corrigés :
> - l'accord demandé dans le fil coupait l'explication à 300 caractères (120 propositions réelles sur 135 y
>   perdaient les gardes touchées ou les tests) : ce que l'OUTIL calcule se montre en entier
>   (`pending_actions._computed`), les gardes en tête ; ce que le modèle écrit reste borné ;
> - un correctif dont le test est DÉJÀ rouge était refusé, un commentaire dans un test suffisait, une classe
>   inexistante passait : la preuve est un test qui change vraiment, ou un test existant que l'opération
>   `tests` a vu rouge depuis 24 h (`dev_write_rules.red_labels`, lu des fiches de tâche) ;
> - un correctif de JS ou de CSS n'était jamais servi : l'application recopie vers `staticfiles/`
>   (`run_task.refresh_served_copy`), l'annulation aussi ; un gabarit se compile avant d'être proposé ;
> - un fichier de tests ABSENT se crée (deux jumelles sur douze n'en ont pas) — aucun autre ;
> - une application coupée en route s'annule (`UNDOABLE`) ; l'annulation prend le verrou de la décision et
>   dit qui (`undone_by`) ;
> - la fin des tests nomme la proposition et son annulation (`proves`), une tâche interrompue s'annonce, et
>   des tests non partis ne se lisent plus « Fait » (note, page de la proposition, supervision) ;
> - `dev_claude_code` et `ask_claude_code` ne disent plus de confier un correctif à Claude Code ;
> - la barrière git couvre les deux shells du CLI et `rtk`. ⚠ Elle reste une liste par PRÉFIXE : un script
>   lancé par une tâche EN ÉCRITURE peut encore remplacer un fichier (`git checkout -- f`) ou pousser en
>   retirant les hooks ; un commit ordinaire, lui, reste refusé par git ;
> - zone profonde complétée (registre des décisions, accès aux apps, demandes de rôle, services, routes
>   menées, bac à sable, installeur, démarrage) — la garde exige que chaque entrée EXISTE ; `requirements*`
>   relève de la route des librairies ;
> - ⏳ restent, non corrigés : les tests d'une application partent du serveur web quand la supervision
>   l'applique (les autres tâches appartiennent au serveur de développement) ; deux suites lancées
>   ensemble partagent la base de test ; un `.sh` ne passe par aucun contrôle de syntaxe ;
>   `scripts/git-hooks-read-only` est lu relativement au dépôt, absent d'un worktree plus ancien.
>
> 🔄 **Septième relecture à neuf (2026-12-26, sur `9b169e56b`), écarts confirmés à la ligne** — leur sort : « PALIER 1 » ci-dessus
> — ceux que la décision ci-dessus rend sans objet en retirant la relecture automatique sont marqués (∅) :
> - (∅) un diff de plus de 12 000 caractères était relu dans la sortie STOCKÉE (`dev_write_rules.review_request`),
>   pas dans le diff du plan ; le veilleur notifiait encore à chaque ronde un plan en échec ou une relecture
>   relancée (`dev_tools._claude_review`) ; budget de temps « sous 120 s » faux (`_task_plan` + `--apply`) ;
>   `pseudonymised` écrit, jamais lu.
> - `mcp_external.call_tool` : une RÉÉCRITURE DE PIXELS part sans copie et sans accord quand la copie échoue
>   (`no_copy_made`) — `_OVERWRITES_PIXELS` est aussi une lecture par motif dans un module qui lit par AST.
> - `run_task._take_lock` : deux reprises d'un verrou périmé se croisent (le second `unlink` retire celui du
>   premier), un verrou libéré entre `exists()` et `stat()` lève, et le `finally` retire le verrou d'un autre ;
>   le nom hache le chemin, différent sous WSL et sous Windows pour le même arbre.
> - `run_task.main` : « sans Django » se décide sur `'--apply' not in sys.argv` — `--apply=x` ou une abréviation
>   (`--appl`) charge Django ; aucun test ne l'atteste.
> - `run_task.write_text` : un fichier aux fins de ligne MÉLANGÉES est réécrit entier en CRLF.
> - `BLENDER_BACKUP` : changer `image.file_format` remet les options d'enregistrement de l'image à celles du
>   format (qualité JPEG, profondeur) — à vérifier sur Blender ; une image UDIM n'est pas traitée. Voie
>   envisagée : copier les pixels dans une image TEMPORAIRE, sans toucher l'originale.
> - `GUARD_NAMES` attrape trop (`model.eval()`, un alias court `r` contre `r'…'`) et pas assez (`unlink`,
>   `os.remove`, `.delete()`, `cursor.execute`) ; sans `root`, `from wama.common import X` lie toute `X` —
>   la branche de production (`root` donné) n'est pas testée.
> - Les tests des accroches Blender rangées ne distinguent pas « rendue au modèle » de « demande l'accord ».
> - `assistant-dev.md:48` confie encore « un commit » à Claude Code, et rien n'empêche `dev_claude_code(write)`
>   de commiter — contraire à « l'assistant ne sait que consulter » git.
> - Trois listes disent ce qu'un agent ne touche jamais (`run_task.NEVER_READ`, `dev_inspect.DENIED_PARTS`,
>   `dev_write_rules.GENERATED`) ; la lecture AST des imports rejoint celles de `download_calls` et
>   `library_index` (écart justifié — la règle se charge seule — mais à déclarer).
>
> ✅ **Même jour — le DEV LÉGER depuis l'assistant** (« jusque-là, l'assistant ne peut que diagnostiquer
> puis demander à Claude de faire les corrections ») : la proposition du rôle `task` (édits contrôlés,
> 8 fichiers au plus) déclare son geste (`ROLES['task']['decides']` → `dev_tools.decide_task_output`,
> administrateur seul, qui lance `run_task.py --apply`) ; l'assistant l'applique par `decide_pending`
> (`role_proposal`) après le « oui », puis lance les tests ciblés (`dev_run_operation`, opération
> `tests`). La boucle est écrite dans `prompt_skills/assistant-dev.md` ; le commit reste humain
> (`AGENTS.md`, seconde levée). Corrigé à la relecture à neuf : UNE décision à la fois par proposition
> (verrou du cache — deux « Appliquer » rapprochés appliquaient deux fois une insertion), aucune pendant
> qu'une tâche Claude Code écrit (`running_write_job`), un délai sous celui d'une requête web (90 s,
> `gunicorn_conf.py` : 120), et une proposition n'écrit jamais ce qui garde la boucle (`run_task.py`,
> `permissions.py`, `pending_actions`, `mcp_external`, `dev_tools`, `media_guard`, `.claude/`,
> `scripts/git-hooks/` — `run_task.NEVER_WRITE`, devenue `dev_write_rules.DEEP` le 26/12). Garde : `tests_dev_ai_task_role` (décider = la
> commande du terminal, administrateur seul, une à la fois), `tests_supervision`,
> `tests_mcp_dev_tools` (un visiteur ou un appel sans compte ne voit ni ne lance rien). ⚠ « Sans
> compte » désigne le SYSTÈME (une tâche planifiée, un rôle lancé en ligne de commande, le banc de code
> de nuit), jamais un utilisateur : un visiteur n'atteint aucun outil de développement. ⏳ Mesurer la
> boucle sur des corrections réelles.

> ✅ **L'APPROBATION est livrée le 2026-12-01** (décisions de Fabien : *« destructions + écritures
> durables »* ; sur un canal sans bouton, *« répondre oui / non »*) — `common/services/pending_actions.py` :
> - la MARQUE dit l'accord : `tool_effect(..., approval=True)`, toute DESTRUCTION par défaut, une
>   écriture durable le déclare (installer un modèle ou une librairie, ouvrir ou retirer un accès,
>   enregistrer un pipeline, activer ou préinscrire des comptes, valider une proposition, lancer une
>   sauvegarde) ; une lecture jamais. Elle part aussi en `destructiveHint` aux clients MCP ;
> - la BOUCLE retire `confirm` des arguments du modèle — il ne s'approuve plus lui-même ; elle
>   GARDE l'action d'un outil marqué qui ne sait pas dire « à confirmer », et celle d'un outil qui
>   le dit lui-même (`_unconfirmed`, marque `awaiting_confirmation` — sa règle, parfois selon ses
>   arguments : `free_memory(action='gc')` n'en demande pas), relais de développement compris ;
> - l'action attend dans le CACHE (aucune migration), une par compte et par fil, 15 min, jeton à
>   usage unique ; le modèle reçoit `awaiting_user_approval` et demande « oui » ou « non » ;
> - `conversation_turn` lit la réponse AVANT le modèle, dans une liste FERMÉE : « oui » exécute
>   par la même porte (avec `confirm=True` pour l'outil qui le prend), « non » annule, toute autre
>   demande annule et suit son cours ; le web montre deux boutons qui envoient ces mots ;
> - hors de la boucle, rien ne change : l'API REST et un client MCP passent `confirm=true` sur
>   l'accord de LEUR utilisateur. ~~L'abonnement Claude Code s'appuie sur `destructiveHint` et ses
>   propres réglages d'approbation.~~ *(Faux, corrigé le 2026-12-03 ci-dessous.)*
> Gardes : `tests_tool_effects.ApprovalMarkTest`, `ApprovalInTheLoopTest`.
>
> ✅ **REFONDU le 2026-12-03** (revérification de la session : relecteur au contexte neuf, et premiers
> usages réels de Fabien lus dans le fil). L'accord fonctionnait en service, mais :
> - **l'abonnement Claude Code passait à côté** : `claude_code.prepare` autorise `mcp__wama` en
>   entier et personne ne répond à une demande en non-interactif. La configuration MCP porte
>   désormais le TOUR qui a lancé le CLI (en-tête `X-WAMA-Turn`), et la surface applique la MÊME
>   porte que la boucle — `pending_actions.gate`, la seule ; sans tour (tâche détachée, API sans fil,
>   sous-agent) l'action est refusée en le disant, jamais gardée dans le chat web du compte ;
> - **un « oui » pouvait exécuter autre chose que ce qui s'affichait** (vieux bouton, second onglet,
>   tour interrompu ou en échec, « Effacer ») : les actions d'un tour vont à un brouillon, armé
>   seulement avec la réponse qui les MONTRE ; le bouton porte le jeton de SON groupe ; la prise est
>   atomique ; tout message la consomme, une commande aussi, et l'annulation se dit ;
> - **toutes les actions d'un tour** sont gardées (au plus 10), un seul « oui » les couvre — la
>   dernière écrasait les autres ;
> - **ce que l'utilisateur approuve nomme la CIBLE** : le geste (`approval='Supprimer la card'`) puis
>   les arguments exacts qui partiront, écrits par WAMA et non par le modèle ;
> - **après « oui », le modèle CONTINUE** avec les résultats (`run_assistant_turn(prior_steps=…)`) ;
>   il s'arrêtait à « Fait : install_library({…}) », d'une installation seulement lancée. WAMA ne dit
>   plus « fait » mais « avec votre accord », ou le refus (`{'done': False}` compris) ;
> - **sept outils rejoignent la règle** : répondre à une demande de rôle, partager un document du RAG
>   (et l'y ajouter déjà partagé), effacer des données de son profil, convertir un modèle en retirant
>   sa source, retirer ou annuler une jumelle du bac à sable. L'accord peut dépendre des ARGUMENTS
>   (`when=`) : simuler une installation n'en demande plus. Une garde générique refuse désormais toute
>   écriture qui n'est ni gardée ni dans la liste des écritures directes (`DIRECT_WRITES`).
> ✅ 2026-12-04 : `answer_share_offer` attend l'accord, comme `decide_pending` (Fabien : *« oui
> l'accord partout, on aligne parfaitement »*, `ROADMAP §29` 6c) — puis retiré le même jour avec les trois
> autres outils de domaine : un seul outil TRANCHE, `decide_pending` (`REMOVAL_LEDGER R284`).
> ✅ Tranché le 2026-12-04 (Fabien) : `sync_model_catalog`, qui retire du catalogue les lignes dont les
> poids ont disparu du disque, reste SANS accord — comme le bouton de la page.
> ✅ **VU EN SERVICE et relu à neuf le 2026-12-04.** Essai réel au navigateur (trois cards fabriquées,
> « supprime les deux premières ») : deux actions montrées, un clic « Confirmer », les deux cards
> supprimées et pas la troisième, le modèle conclut. Le relecteur a trouvé, et c'est corrigé :
> - 🔴 **un ajout au RAG pouvait être partagé au labo sans accord** : la condition lisait « niveau vide =
>   privé », alors qu'un niveau vide est celui du PROFIL, qui peut être l'unité. `when` reçoit
>   désormais le compte, et peut rendre les arguments qu'un défaut remplirait : montrés, puis exécutés
>   tels quels (`tool_api.held_args`) ;
> - un booléen écrit en texte (« false ») valait vrai pour l'outil et faux pour la porte : une seule
>   lecture, pour tous les outils (`decode_structured_args`) ;
> - la cible CALCULÉE par l'outil (quels comptes, combien) est montrée, plus seulement ses arguments ;
> - un « oui » qui arrive après 15 minutes se l'entend dire, et la demande dit son délai ; un bouton déjà
>   répondu ne dit plus « rien n'a été exécuté » ; l'annulation se dit même quand le tour échoue, et un
>   tour qui s'effondre après « oui » garde la trace de ce qui a été fait ;
> - une action GARDÉE n'est plus comptée « exécutée » ni « réussie » (texte et icône ⏳), un échec
>   accordé ne se dit plus deux fois ; les boutons reviennent au rechargement de la page ; l'API prend
>   `approval`.
>
> ✅ **2026-12-24, relu sur un usage réel (Blender piloté par l'assistant)** : un modèle RECOPIE les avis de
> WAMA qu'il relit dans le fil — la demande d'accord s'affichait deux fois, et une copie sans action
> derrière aurait fait attendre un accord que rien n'attend. Ces avis ne sont écrits que par WAMA :
> `pending_actions.without_notices` les retire du texte du modèle (`conversation_turn`) ; s'il ne reste
> rien et qu'aucune action n'est gardée, la réponse le dit (`NOTHING_BEHIND`).
>
> ⏳ Restent : un geste réservé aux administrateurs demandé par un autre compte attend un accord qui
> sera refusé ensuite (le refus est dit) ; le geste par l'abonnement Claude n'a pas encore été vu en
> service.
>
> 🔄 **LA MARQUE est livrée le 2026-10-28** (étape 0 bis du §7.4) ; **l'approbation ne l'est pas.**
> *(État du 2026-10-28 — l'approbation est livrée depuis, ci-dessus.)*
> - Chaque outil déclare son **effet** sur sa fonction : `@tool_effect(READ | WRITE | DESTROY)`
>   (`tool_api.py`, bloc « EFFET d'un outil »). Trois effets et non un booléen « écrit » : c'est la
>   distinction que Codex calcule hors de l'outil et que MCP publie (`readOnlyHint`,
>   `destructiveHint`). Relevé du jour, à la lecture des corps : **2 destructions**
>   (`delete_item`, `clear_my_queue`), les ajouts, lancements, rangements et propositions en
>   écriture (`start_<app>` compris : une relance remplace un résultat, l'élément reste), le reste
>   en lecture.
> - **Le contrôle n'est pas l'AST seul** : un relevé du jour a montré que la moitié des écritures
>   passent par un autre module (`synthesize_text`, `run_studio_pipeline`, `add_file_to_rag`,
>   `search_models`…), invisibles à une analyse du corps. Donc `tests_tool_effects` refuse
>   **tout outil non marqué**, et l'AST n'est qu'un filet : une « lecture » qui écrit dans son
>   corps (ou dans une fonction du même fichier), ou qui POSTe la vue d'une app, rougit.
>   Contre-épreuve faite (marque retirée → l'outil est nommé ; `delete_item` déclaré lecture → rouge).
> - **Ce qu'elle porte déjà** : `sub_agent_tools()` (les lectures, moins trois exclusions dites :
>   `ask_claude_code`, `open_page`, `fold_side_panels`) et les annotations du serveur MCP.
> - **Reste** : l'action en attente et sa confirmation (le tableau ci-dessous, inchangé), et
>   `clear_my_queue(confirm)`, qui n'est pas une approbation (c'est le modèle qui remplit l'argument).

| | |
|---|---|
| **quoi** | un outil qui écrit le **déclare sur lui-même** ; la boucle, voyant la marque, **n'exécute pas** : elle rend une action *en attente* que la surface fait confirmer |
| **où** | déclaration : `wama/tool_api.py` (sur les fonctions `delete_item`, `duplicate_item`, `clear_my_queue`, `add_item_to_media_library`, `search_models`, `install_model`) · effet : la boucle d'`assistant_engine.py:707-734` *(au 2026-10-31 : boucle de `run_assistant_turn` → exécution `:2614`)* · surfaces : `wama/views.py` (web) puis `gateway/` |
| **contrat** | ⚠ **surtout pas une table `TOOL_APPROVAL` à côté de `TOOL_APP_OVERRIDE`** — ce serait exactement la coexistence dénoncée à l'écart 5. La marque vit **sur la fonction** (un petit décorateur posant un attribut), donc un outil ne peut pas exister sans dire sa nature. L'action en attente vit dans le **cache** avec un jeton à usage unique et un TTL — même brique que la progression de file (`common/utils/task_progress.py`), donc **aucune migration** |
| **atteste** | ① un test qui appelle un verbe destructeur par la boucle et vérifie que **rien n'a bougé en base** tant que la confirmation n'est pas venue ; ② le jeton est **à usage unique** et refusé pour un autre utilisateur ; ③ un test **par AST** — sur le modèle de `tests_hf_cache_routing` — qui échoue si une fonction de `TOOL_REGISTRY` appelle `_poster_vue`/`_refus_app` **sans porter la marque**. C'est ce troisième qui empêche l'oubli : *une règle qui demande de s'en souvenir n'est pas un contrôle* |
| **dépend de** | rien techniquement, mais **passe après le chantier 1** : confirmer une action dans une boucle dont le contexte déborde, c'est faire approuver une décision prise à l'aveugle |
| **portée** | ⚠ ce chantier ne traite **que** le cas (b) — agir sur ses propres données. Le cas (a), ajouter une capacité, est **fermé aujourd'hui** par ~~`min_tier='developpeur'`~~ `can_manage_registries` dans le corps des outils de gestion (depuis le 2026-10-14, `tool_api.py:2247` ; corrigé le 2026-10-31) : voir la décision de gouvernance ci-dessous |

### Chantier 3 — Faire de la trace une MESURE *(écart 6 — et la graine de `RunOutcome`)*

| | |
|---|---|
| **quoi** | chaque étape d'outil gagne **deux champs** : a-t-elle abouti, et en combien de temps. Puis **un lecteur** : une commande qui agrège par outil (nombre d'appels, taux d'échec, durée médiane) |
| **où** | écriture `assistant_engine.py:727` et `common/services/conversation_store.py:79` *(au 2026-10-31 : `assistant_engine.py:2633`, `conversation_store.py:92`)* · le champ `ConversationTurn.tool_steps` est un **JSON** (`common/models.py:2062`) donc **aucune migration** · lecteur : une commande de gestion, à côté de `check_docs`/`check_skills` |
| **contrat** | l'échec se lit **dans un champ**, jamais en réinterprétant le corps du résultat outil par outil. La trace est **par tour**, déjà scopée à l'utilisateur par la conversation — donc pas un nouveau stockage, pas une nouvelle question de rétention |
| **atteste** | un outil qui échoue produit une étape marquée comme telle ; la commande d'agrégat la compte ; un tour sans outil ne produit aucune étape |
| **dépend de** | rien. ⚠ Mais **c'est le chantier à ne pas repousser** : le signal non écrit ne se rattrape pas, et c'est la même brique (`RunOutcome`) qui bloque l'auto-amélioration depuis juillet **et** qui permettrait de mesurer le harnais lui-même (§1) |
| **frontière** | ce chantier s'arrête à l'assistant. Généraliser à toutes les apps est une **autre** décision (`RunOutcome` au sens large), à ne pas faire passer en contrebande |
| **état (2026-11-16) — ✅ livré** | demande de Fabien : « améliorer l'auto-diagnostic de WAMA […] voir là où ça bloque […] avoir un suivi de tout ça, notamment les capacités de dev de l'assistant ». `common/services/tool_trace.py` : UN constructeur d'étape (`step` — `ok`, `seconds`) pour les six écrivains (boucle, compétence chargée par la boucle, relances de fin de tâche, familles suivies), UNE règle d'échec (`result_error`, que `_refusals_notice` lit aussi), et le lecteur (`usage`). Une étape d'avant le champ se lit par la même règle ; sans durée, elle ne compte pas dans la médiane (`timed`). Lecteurs : `manage.py tool_usage` (opération « Outils de l'assistant », que l'assistant lance par `dev_run_operation`) et la page `/apps/` (comptes seuls — un message d'erreur peut citer le fichier d'un autre compte). **Premier relevé** (fils réels, lecture seule) : 473 appels depuis le 2026-09-28, 60 en échec ; détail et défauts trouvés : `WAMA_LLM.md` « fil web n° 46 », point 8. **Exploité le 2026-11-17** : chaque échec relu avec sa date et confronté au code — cinq causes déjà corrigées depuis, six corrigées ce jour-là (outils de code, de base, rôle `integrator`, délai de Claude Code, consigne du composer, modèle distant) ; ⏳ rejouer le relevé après la relance des services |

### Chantier 4 — Les étapes en DIRECT *(écart 8)*

| | |
|---|---|
| **quoi** | pendant un tour, la surface montre ce qui se passe — « j'interroge la file », « je lis l'élément 12 » — au lieu d'un écran figé jusqu'à la réponse complète |
| **où** | publication depuis `assistant_engine.py` (à chaque étape) · lecture côté web dans le gabarit qui affiche le chat |
| **contrat** | ⚠ **pas de SSE inventé pour l'occasion** : WAMA a déjà une brique de progression que toutes les files utilisent (`publier_progression`/`progression_en_cours`, `common/utils/task_progress.py`) et un front qui sait l'interroger. Un tour d'assistant est une tâche comme une autre — **réutiliser**, sinon on aura deux mécaniques de progression, et c'est la faute que ce document reproche aux autres |
| **atteste** | un tour avec deux appels d'outil publie deux étapes **avant** la réponse finale ; la clé expire toute seule ; un tour sans outil ne publie rien |
| **dépend de** | le chantier 3 (les étapes portent déjà leur verdict et leur durée : autant les publier une fois enrichies) |
| **question ouverte** | le flux **token par token** est un autre sujet, plus coûteux (il change le contrat de réponse de toutes les surfaces). Les étapes suffisent probablement : ce qui est pénible n'est pas d'attendre, c'est d'attendre **sans savoir** |
| **état (2026-12-25)** | ✅ **ce que le tour FAIT, pendant qu'il le fait** (web) : événement `progress` (`assistant_engine._turn_voice`) — l'outil qui part, puis une vague de sous-agents avis par avis — écrit par la page à la place du mot d'attente, et gardé sur la marque du tour (`conversation_store.note_running`) pour la page rechargée et le tour suivant. Détail et limites : « Relevé du 2026-12-25 » plus bas. ⏳ inchangé : les étapes des sous-agents elles-mêmes, la passerelle et l'API v1 |
| **état (ajouté le 2026-10-31)** | ✅ **web, 2026-09-26**, câblé AUTREMENT que le contrat ci-dessus : les étapes sont publiées par `on_event({'type': 'step', …})` (`assistant_engine.py:2639`) et portées par le flux SSE du levier 5 (`views.py:513` `ai_chat_stream`, `WAMA_LLM.md` §1bis) avec les fragments de texte — le contrat « pas de SSE, réutiliser `task_progress` » a été écarté au profit du flux de jetons. ⏳ les étapes des SOUS-AGENTS à l'écran (§7.4 étape 4) ; API v1 et Discord sans flux |

### Chantier 5 — Une seule table de fournisseurs, et des délais déclarés *(écart 5)*

| | |
|---|---|
| **quoi** | ① `OPENAI_COMPATIBLE_PROVIDERS` **disparaît** au profit d'une dérivation (`protocol == 'openai'` sur `external_sources`) ; ② `CLOUD_DEFAULT_MODELS` devient un **champ du registre** (`default_model`) — ou, pour les 8 fournisseurs sans entrée, la reconnaissance qu'ils ne sont **pas joignables** ; ③ `timeout` et reprises deviennent **déclarés par fournisseur** |
| **où** | `wama/common/external_sources.py` (les champs) · `wama/common/utils/llm_utils.py:256-291` (les deux tables et la signature) |
| **contrat** | un fournisseur **existe** s'il est au registre, point. C'est ce qui referme au passage le trou nommé dans `WAMA_LLM.md:782` (un fournisseur non déclaré n'a **ni garde ni clé personnelle**, et reste atteignable par l'API v1) |
| **atteste** | `tests_llm_providers` gagne une assertion : **tout** fournisseur accepté par `llm_chat` a une entrée `external_sources`. Le test échoue aujourd'hui — c'est le but |
| **dépend de** | rien, mais **croise** `ROADMAP §8d Phase 3 étape 4` (registre des fournisseurs) : à faire **dans** ce chantier-là, pas à côté |
| **état (2026-10-07)** | ① ✅ fait (`llm_utils.openai_compatible_source`, garde `tests_llm_providers.OpenAICompatibleProvidersAreDerivedTest`) · ② 🔄 pour les fournisseurs DÉCLARÉS (`ExternalSource.default_model` : Albert, ILaaS, API Anthropic) — les 7 sans source restent dans `CLOUD_DEFAULT_MODELS` · ③ ⏳. Fait à l'arrivée d'ILaaS, 2ᵉ fournisseur OpenAI-compatible (`WAMA_LLM.md`) |
| **état (2026-10-11) — ✅ SOLDÉ** | ② ✅ les fournisseurs sans source sont RETIRÉS (`REMOVAL_LEDGER` R113) : `llm_chat` refuse tout nom hors registre avant l'appel (`llm_utils.declared_llm_source`) — c'est l'assertion « atteste » ci-dessus, `tests_llm_providers.ProvidersMustBeDeclaredTest`. Aucun n'était joignable : aucune clé configurée, ni `.env` ni `.env.example`. Au passage, la clé d'instance posée sur la page « Sources externes » sert désormais à TOUTE source déclarée sans utilisateur (l'API Anthropic l'ignorait). ③ ✅ en partie, et **par décision** pour le reste : la REPRISE sur limite de débit est déclarée par fournisseur quand elle est mesurée (`ExternalSource.rate_limit_wait_s`, Albert 60 s, garde `DeclaredRateLimitWaitTest`) ; le **DÉLAI reste celui de l'APPELANT** — un tour interactif borne à 180 s, une tâche n'en pose aucun et s'en remet à la durée max de son squelette (mesure du 2026-10-01 : la 1ʳᵉ génération réelle de l'Editor est tombée sur un délai recopié, cf. `chat_with_catalog_model`). Un délai par fournisseur contredirait cette règle sans qu'aucune mesure ne le demande. Le reste de la reprise (`Retry-After`) est déjà dit par le fournisseur à chaque réponse |

### Ce qui n'est PAS un chantier — quatre questions et leur déclencheur

| question | on l'ouvre quand… |
|---|---|
| **sous-agents** *(écart 3)* | le prompt système devient le poste de coût dominant, **ou** un domaine a besoin d'outils que les autres ne doivent pas voir. Pas avant les chantiers 1 et 2 : un sous-agent qui peut détruire sans confirmation aggrave le problème au lieu de le borner. ⭐ **OUVERT le 2026-10-28** (Fabien) — socle du **council** et des autres fonctionnements multi-agents. ⚠ **Et le premier déclencheur est ATTEINT, mesuré le jour même** (203 tours réels, lecture seule) : le prompt système FIXE pèse **24 676 caractères (~6 200 jetons, 90 outils)**, contre ~11 700 pour un historique de 10 échanges médians, ~400 pour les résultats d'outils d'un tour médian (1 outil, 363 car.) et 73 pour le message — **environ les deux tiers de chaque appel**, renvoyés à chaque itération. Ce qui a été traité le 22/09 est son CALCUL en local (le fixe en tête, réutilisé par le cache KV d'Ollama), pas son POIDS : il occupe la fenêtre, et sur le cloud il se paie entier à chaque appel (aucun `cache_control`, écart 9). *J'avais d'abord écrit « sans attendre le déclencheur » sans l'avoir mesuré — Fabien a demandé de confronter au code.* Condition retenue : chantier 1 ✅ + la **marque** d'écriture du chantier 2 (sa moitié déclarative), avec des sous-agents en **lecture seule** ; l'approbation reste due avant d'ouvrir l'écriture à un sous-agent. Plan : §7.4 |
| **annulation** *(écart 7)* | le chantier 2 est livré et une confirmation se révèle insuffisante en usage réel. Tant qu'on confirme avant, annuler après est un confort |
| **cache de prompt** *(écart 9)* | l'usage cloud devient régulier (aujourd'hui il est explicite et rare). Chiffrer d'abord, câbler ensuite |
| **MCP `resources`** *(écart 10)* | après le client MCP (`§8d Ph3 étape 5`) : on saura ce qu'on consomme avant de décider ce qu'on offre. ⚠ Et ne rien bâtir sur `sampling`, **déprécié** |

### Deux décisions qui ne sont pas des chantiers

- **Gouvernance de l'ajout de capacité** *(écart 1a — position de Fabien, 2026-09-20)* : l'entrée
  d'un modèle, d'une librairie ou d'une app est aujourd'hui réservée aux développeurs par
  ~~`min_tier`, **en base**~~ le niveau du PROFIL, vérifié dans le corps des outils de gestion
  (`_registry_management_refusal` → `can_manage_registries`, depuis le 2026-10-14 ; corrigé le
  2026-10-31). La règle posée : *le jour où on l'ouvre à un utilisateur, il faut une
  approbation.* Donc l'approbation n'est pas un projet à planifier — c'est une **condition
  d'ouverture**, à construire **dans** la première surface qui ouvrira, et une raison de plus de
  livrer le chantier 2 avant d'en avoir besoin. ⚠ À écrire aussi là où la décision d'ouvrir se
  prendra : `PROFILES_PERMISSIONS.md`, pas seulement ici.
  ↳ *(relevé du 2026-12-26 : l'approbation existe depuis le 01/12 (`pending_actions.gate`) ; reste la
  décision d'ouvrir l'ajout de capacité à un utilisateur.)*
- **Résidu du déplacement** *(§7.1)* : re-domicilier les ~60 lignes de l'ex-`ROADMAP §16.7` qui
  parlent des registres et des librairies de WAMA, non d'Hermes. Passe dédiée, jamais en même
  temps qu'autre chose — *un déplacement qui trie n'est plus un déplacement.*

### Plan du 2026-11-18 — l'assistant en agent : quatre axes, confrontés au code puis au concile

> **Origine** : Fabien a demandé à l'assistant (fil Discord, tour 894) comment il se situe sur
> quatre axes d'agent — auto-correction, mémoire longue, planification, routage d'outils. Il s'est
> décrit avec « ~90 outils » et a proposé un tour de critique, une consolidation de mémoire « sans
> intervention humaine », un graphe de tâches et un classifieur d'intention. **Mesuré** : un seul
> outil appelé, `search_docs`, qui lui a rendu la table §4 ci-dessus (datée du 19/09) et
> `WAMA_LLM.md` §1 (« 90 outils au 2026-10-28 ») — le registre en compte 168 à l'exécution. *Sa
> description était fausse parce que la DOC qu'il lit recopie des chiffres datés.* Un premier
> plan (le mien) a été revérifié contre le code à la demande de Fabien : il proposait cinq choses
> qui existent (un contrôle d'échec d'écriture, une critique outillée, un verbe de plan avec ses
> états, un rappel automatique de mémoire, un routage « par app courante » qu'aucun signal ne
> permet). Le plan ci-dessous est l'amendé, soumis au concile (`review`, cinq agents Albert/ILaaS,
> 767 s) puis confronté au code une seconde fois.

**Ce qui existe — à ne PAS reconstruire** (lu le 2026-11-18) :

| axe | brique | où |
|---|---|---|
| auto-correction | liens sans source, tour inventé (reprise ou aveu), faits non sourcés dans les arguments d'une écriture, outil dont AUCUN appel n'a réussi (lecture ou écriture) | `assistant_engine._strip_unsourced_urls`, `_invented_turn`, `_unsourced_write_facts`, `_refusals_notice` |
| critique outillée | concile `review` dont les relecteurs VÉRIFIENT avec les outils de lecture (depuis le 04/11), à la main par `/concile` | `_peer_review`, `_REVIEW_BRIEF`, `assistant_commands.COMMANDS` |
| planification | vocabulaire d'états COMMUN (+ `STALE`), lignes d'exécution par process, pipeline porteur universel exécuté par le moteur commun, run du Studio suivi comme une card, calendrier des tâches (`ScheduledAction` = un outil + ses arguments, placement auto / dès que possible / heures creuses / date, récurrence) | `common/models.py` (`JOB_*`, `PROCESS_STATUS_CHOICES`), `process_runs`, `ROUTE §10.6`, `job_families`, `scheduled_actions` |
| mémoire | `remember_fact` (non approuvé), `memory_recall`, rappel AUTOMATIQUE des souvenirs approuvés et du RAG pour les domaines `rag=True` (le général exclu à dessein), `merge()` qui propose | `tool_api.py`, `assistant_skills.laboratory_context`, `WAMA_MEMORY §6` |
| routage | levier 3 « réduire le prompt d'outils » (✅) et piste `tool_search` (§7.4) ; la porte refuse déjà ce que le compte ne peut pas exécuter | `WAMA_LLM §1bis`, `accounts.permissions.tool_accessible` / `accessible_apps` *(relevé du 2026-12-26 : livré autrement le 26/12 (`46a6b254e`), le prompt ne porte qu'un index et `describe_tools` donne le mode d'emploi ; `tool_search` n'est pas construit.)* |

**Le plan, dans l'ordre** (✅ fait · 🔄 en cours · ⏳ à faire · ❓ décision de Fabien) :

| # | quoi | pourquoi / contrat |
|---|---|---|
| **A** ✅ 2026-11-18 | Les outils, nommés par un registre DÉRIVÉ (`tools` : effet, famille, ORIGINE de l'app qui le garde — WAMA, jumelle, née d'un manifeste, surface hors catalogue, transverse — lue dans `APP_CATALOG` et `app_identity`) ; le fait généré `outils` (`doc_facts`, `ROUTE §F6`) en tire son décompte par origine ; les docs que lit l'assistant renvoient à ces deux sources au lieu de recopier un chiffre | la cause mesurée du tour 894. Le bac à sable (10 jumelles, 2 apps nées d'un manifeste : writer, translator) reste hors du fait VERSIONNÉ — gitignoré, il ne vaut pas sur un clone (règle du 2026-10-12, `doc_facts._fait_outils`) — mais le registre le compte à l'exécution |
| **D1** ✅ 2026-11-18 | Programmer, déplacer, annuler par l'assistant (le geste « Programmer… » de la card) : trois outils sur `scheduled_actions`, arguments `when`/`at` lus du schéma qui les déclare déjà (`schedule_params`), `get_my_calendar` rend l'identifiant de la programmation ; la garde de couverture de l'API étendue au MENU de la card (`queue_dnd_attrs`), budget exact | philosophie point 5. Mesuré : l'assistant ne faisait que LIRE le calendrier, et la garde ne voyait que les routes `api/` (« Programmer… » passe par `schedule/`) |
| **B0** ✅ 2026-11-18 | N'annoncer au tour que les outils que le compte peut exécuter — la MÊME décision que la porte, jamais une règle recopiée : `permissions.accessible_tools` (la décision de `tool_accessible`, les apps lues une fois par `accessible_apps`), LA lecture de tout ce qui annonce — le tour de l'assistant, le serveur MCP et `/api/v1/tools/`, qui filtraient chacun par leur boucle, la liste texte du prompt ne filtrant rien alors que sa déclaration native l'était déjà (`mcp_server.tools_for`). Un tour borné annonce l'intersection, comme sa déclaration native | aucun outil exécutable ne peut être écarté. Mesuré sur les 19 comptes actifs (172 outils, 48 112 caractères) : 4 comptes gardent tout — les administrateurs ont tout —, 7 passent à 75 %, 3 à 55 %, 2 à 49 %, 1 à 40 %, 2 à 28 %. Gardes `tests_tool_api_coverage.EveryAnnouncedToolCanRunTest`, contre-épreuves faites |
| **C1** ✅ 2026-11-28 | `_refusals_notice` juge par APPEL, plus par outil : un outil qui échoue APRÈS son dernier succès se dit aussi — d'une SECONDE phrase (« après un appel réussi du même outil — le dernier appel n'a pas abouti »), parce que « rien n'a été fait » serait faux : ce qui a réussi reste fait | mesuré : 3 tours sur 332 (`ask_claude_code`), 2 sans avis. Remesuré à la livraison, ancienne règle contre nouvelle sur les 236 tours à outils du fil (754 tours lus) : l'avis change sur 3 tours, les mêmes (`ask_claude_code`), et tout avis d'avant est gardé mot pour mot (17 avis → 18). Garde `tests_unsourced_links.RefusalsNoticeTest`, contre-épreuve rouge |
| ~~**B1** ❓~~ | ~~Le tour principal d'un administrateur annonce-t-il les outils des apps du bac à sable ?~~ | **Pas une décision** (Fabien, 2026-11-18 : *« l'admin a le droit à tout dans wama. Donc la liste reste entière […] Si tu alignes simplement, le comportement sera ok »*) : c'est la conséquence de B0 — la question n'avait de sens que si l'annonce suivait une autre règle que la porte |
| **E1** ✅ décidé 2026-11-25, livré 2026-11-28 | Le propriétaire approuve son souvenir PRIVÉ ; le staff garde l'approbation des souvenirs partagés (`WAMA_MEMORY §6`, question ouverte depuis le 2026-10-11). Une règle, `store.review_queue` : la file d'un compte est ce qu'il peut valider (page, adresse, `approve()`, compte rendu par `list_my_memories`) | Fabien : « Oui pour E1 », sur la recommandation du concile (unanime) |
| **S** ✅ décidé 2026-11-25, livré 2026-11-28 | Le tour reçoit la page / l'app où se trouve l'utilisateur ; l'assistant s'en sert pour choisir la bonne compétence et adapter ses réponses et ses aides à l'app en cours — **sans brider** : une question sans rapport avec la page reste une question entière. Le chat poste son adresse (`turnBody`), les vues web et l'API v1 la passent au tour (`conversation_turn(page=)`), et le prompt reçoit EN QUEUE (dynamique) une ligne `WHERE THE USER IS` : la page DÉCLARÉE que l'adresse désigne — libellé, clé, domaine courant, ce qu'elle fait — résolue par la brique des pages avec le droit du compte (`navigation.page_at`, l'inverse de `find_page`). L'adresse postée n'entre jamais au prompt ; le choix de la compétence reste à l'assistant (arbitrage du 2026-08-21) ; un sous-agent ne reçoit pas la page. Sans page (canal, accueil, page fermée au compte) : rien. **Complété le 2026-12-15** (Fabien : « que l'assistant sache sur quelle page l'utilisateur est et puisse afficher une page sur demande ») : mesuré ce jour-là, 51 adresses de WAMA n'étaient reconnues d'aucune page et 28 seulement par leur page d'app. Les présentations, rapports et archives du menu de l'accueil, écrits à la main dans `home.html`, viennent d'une déclaration (`common/reports.published_pages`) que lisent le menu ET la navigation (`navigation.published_entries`) ; les droits d'accès aux apps et les limites des comptes sont déclarés (pages d'administration hors menu) ; et l'ÉLÉMENT qu'une adresse désigne est dit — route déclarée et identifiant entier (`navigation._element_at` : « la transcription n° 12 ouverte en correction »), avec `get_item_detail` pour le lire. ⏳ Restent hors navigation les pages paramétrées par une app (`common/about/<app>/`, `help/<app>/`) et les pages d'un objet (`surface/…`, `detail/…`). → *Soldé le 2026-12-16, mesuré : `about/` et `help/` ne sont pas des pages mais les fragments que chargent les ONGLETS « À propos » et « Aide » de la page d'app (`app_modern_base.html:243,263`) — l'onglet montré est dit et ouvert, déclaré UNE fois (`navigation.APP_PAGE_TABS`, rendu par le gabarit, `open_page(tab=)`) ; la page d'ÉDITION d'une card (`surface/<app>/<clé>/<pk>/`) est dite comme la page de l'app qu'elle nomme et s'ouvre par `open_page(item=)` à la règle du ✎ de la card (`navigation.element_pages`) ; le DOCUMENT lu (`/common/docs/…`) est dit et s'ouvre par son nom ; `detail/…` est la lecture JSON du volet droit, pas une page.* | Fabien : « L'assistant doit toujours savoir sur quelle page l'utilisateur est pour appliquer le bon skill et adapter ses réponses et ses aides à l'application en cours […] il faut préciser les réponses, mais ne pas brider ». Absent jusqu'au 2026-11-28 (le chat n'envoyait aucun chemin). Gardes : `tests_account_pages.WhereTheUserIsTest`, `tests_assistant_surfaces.TheTurnKnowsThePageTest`, `tests_assistant_stream` (V8) |
| **B2** ✅ 1ʳᵉ mesure 2026-11-28, rien de construit | Recherche d'outils par le modèle (`tool_search`), réglage Auto / Tous | rejouer d'abord les tours réels ; bascule si l'outil réellement appelé est dans les 5 proposés pour ≥ 95 % des tours, le top 20 toujours trouvé, la liste réduite d'au moins 40 % ; la latence mesurée. Sinon « Tous » par défaut. **Mesuré le 2026-11-28** (lecture seule ; recherche LEXICALE BM25 sur nom + description + arguments, interrogée avec le MESSAGE de l'utilisateur — substitut : dans B2 c'est le modèle qui écrit la requête) : 183 outils, liste de 51 417 caractères ; 121 tours rejouables, 228 appels, 46 outils distincts (218 appels du fil visent des outils disparus depuis, non rejoués). La recherche SEULE couvre 21 % des tours à 5 proposés (27 % des appels), 31 % à 20. Avec une liste de base des 20 outils les plus appelés (apprise sur les 72 premiers tours, jugée sur les 49 suivants) : 61 % des tours à 5 proposés, 67 % à 20 ; base de 30 : 71 %. La liste annoncée tombe alors à 5 045 caractères (−90 %). ⇒ le critère de taille est tenu très largement, celui des 95 % NON, de loin, avec ce substitut — une requête en français contre des descriptions en anglais. ⏳ Deux mesures restent avant de trancher : la même par le sens (l'embedding multilingue de la mémoire, GPU libre), et une liste de base qui suit la PAGE de l'utilisateur (S, livré le même jour : les outils de l'app où il se trouve — non rejouable, le fil ne gardait pas la page). Les outils manqués sont d'abord des créations (`add_to_composer`, `add_to_imager`) et des lectures du compte. D'ici là : « Tous » *(relevé du 2026-12-26 : livré autrement le 26/12 (`46a6b254e`, index des outils et `describe_tools`).)* |
| **B2 — 2ᵉ mesure** 🔄 2026-12-01 | Rejeu réécrit (le script du 28/11 avait disparu), même corpus — 121 tours, 72 appris, 49 jugés, 218 appels hors registre, 46 outils —, registre de 185 outils (51 155 car.) | Lexical, base 20, 5 proposés : **57 %** (61 % le 28/11, les descriptions ont changé). **Par le sens** (embedder de la mémoire, GPU libre, déchargé après) : base 20 + 20 proposés **71 %** ; lexical et sens mêlés, base 30 + 20 : **82 %** (liste −76 %). **Les 80 outils TRANSVERSES toujours annoncés** (famille du registre `tools`), puis la recherche mêlée, base 20 + 20 : **91,8 %** (45/49), liste **−49 %** — critère de taille tenu, 95 % pas encore (2 tours de plus sur 49). Les manqués sont d'abord des outils transverses (compétences, recherche web, lecture de ses éléments, mémoire) : le gain vient d'une RÈGLE D'ANNONCE, pas d'un texte. Le « skill des outils » (idée de Fabien) porterait la méthode quand l'outil manque ; son effet propre ne se mesure qu'avec un modèle qui écrit la requête (prototype de B2). Reste non rejouable : la base qui suit la page (S ne garde pas la page au fil). D'ici là : « Tous » |
| **B2 — 3ᵉ mesure** 🔄 2026-12-06 | La requête ÉCRITE PAR UN MODÈLE, comme `tool_search` la recevrait : pour chaque tour jugé, `qwen3.8` LOCAL (rien ne sort de la machine, `llm_utils.chat_with_catalog_model`) écrit quelques mots-clés anglais depuis le message ; comparée, sur le même découpage, au message brut. Corpus grandi : 158 tours rejouables, 94 appris, 64 jugés, 306 appels hors registre ; registre de 228 outils (66 442 car.), 116 transverses toujours annoncés | **Le modèle ne fait pas mieux que le message** : meilleur résultat, message brut par le sens, base 30 + 20 proposés **85,9 %** (55/64, liste −40 %) ; requête écrite, même réglage, **82,8 %**. Base 20 + 20 mêlés : 81,2 % (message) contre 78,1 % (écrite) — la configuration qui donnait 91,8 % le 01/12 sur 49 tours. Le modèle résume la demande en action générique (« check route validation status ») et perd les noms propres qui désignent l'outil. Les manqués viennent des tours ajoutés depuis — intégrations de modèles : `get_install_options`, `install_library`, `list_model_proposals`, statuts et lancement du composer et du reader. Et la famille transverse a grandi (80 → 116) : la liste ne réduit plus que de 40 à 52 %. ⇒ ni le critère des 95 % ni l'idée d'une requête écrite ne tiennent ; « Tous » reste le défaut. Script : rejeu en lecture seule (scratchpad de la session, non versionné). Reste non rejouable : la base qui suit la PAGE (le tour garde depuis ce jour son LIEU — `ConversationTurn.place`, `ROADMAP §19.5` —, pas sa page) |
| **B2 — l'index, pas la recherche** ✅ code et gardes 2026-12-25, vu en service le 2026-12-26 (`conversation_turn`, qwen et gemma : le bon outil, la bonne réponse) | Demande de Fabien : ne fournir que ce qui fait connaître l'EXISTENCE des outils et ce qui permet d'en CONSULTER le mode d'emploi. `tool_api.build_tools_index` (une ligne par outil, tous annoncés : rien à deviner, donc pas le critère des 95 %), `describe_tools` (plusieurs outils par appel, trois consultations hors du plafond des 8), mode d'emploi joint au refus d'un appel mal formé | Cause : avec 259 outils, la liste texte ET la liste déclarée partaient ensemble ; gemma-4-31b recevait 132 402 jetons pour une fenêtre de 131 072, et ILaaS rend ce refus en HTTP 200 (lu « aucune réponse »). **Tours réels rejoués, premier pas, avant → index seul** (jetons, durée médiane) : qwen-3.8-27b (18 tours) 120 526 → 22 996 à 26 223, 18,6 s → 3,7 à 4,2 s ; gemma-4-31b (18) 115 625 → 24 442 à 27 308, 37,5 s → 4,9 à 7,0 s. Même outil que le tour d'origine : 7 → 5 et 7 (qwen), 6 → 7 et 5 (gemma), indicateur bruité, sans écart net. mistral-small et deepseek (12 tours chacun) : index + NOMS déclarés, 36 503 et 31 979 jetons. Choix par modèle : `ExternalSource.tools_from_index`. Consultations : 0 à 17 % de requêtes en plus au premier pas. gpt-oss-120b (6 demandes réelles, 2026-12-26) : 21 156 à 22 859 jetons, 1 à 6,6 s, aucune consultation préalable, 4 appels d'outil et 2 réponses en texte. ⏳ llama-3.1-8b non mesuré. **Relecture à neuf du 2026-12-26** : lire un mode d'emploi n'est pas agir (`_nothing_done` : un résultat inventé derrière `describe_tools` échappait au contrôle) ; `delegate` se consulte comme les autres. **Quotas** : Albert annonce ses limites PAR MODÈLE, en requêtes et en jetons (`source_quota.announced_limits`) ; un refus ne ferme plus toute la source, ni le modèle pour des heures quand seule la minute est pleine ; le jour annoncé par le service fait foi, sa remise à zéro comprise (`_spent`) ; les jetons d'un flux se comptent (`stream_options`) ; un banc, transcription comprise, laisse 20 % du plafond aux échanges (`in_background`). |
| **D2** ✅ livré 2026-12-01 (comblement T1, ci-dessous) | L'assistant PROPOSE un pipeline (`ROUTE §10.6` point 3 ②, « généré par l'assistant ») : d'abord une ÉBAUCHE de manifeste montrée dans le fil (une lecture) ; l'ENREGISTRER attend l'approbation du chantier 2 | concile unanime : enregistrer est une écriture durable. « Si A échoue, ne lance pas B » est natif (un run s'arrête au nœud en échec, `studio/tasks.py:638-639`) ; « si A échoue, lance C » reste au tour. **Fabien (01/12)** : *« l'assistant fait déjà ce que je lui demande avec les outils de WAMA, il y a peut-être seulement des trous à combler »* — d'où un RELEVÉ des trous dans les fils réels (lecture seule) avant de construire ; mesuré dans le code : aucun outil ne compose ni n'enregistre un pipeline (`tool_api.py:914-979` : lister, lancer, suivre) |
| **C2** ⏳ | Un déclenchement automatique du concile | seulement sur une MESURE de faute que les contrôles ne voient pas (1 tour inventé sur 332 aujourd'hui). **Fabien (29/11)** : on attend |
| **E2** ✅ livré 2026-12-01 (`7d674e2e2`), allumé par défaut (Fabien : coût minime, le plus souvent local ou souverain) | Propositions de souvenirs en fin de fil, non approuvées | nouveau producteur (pas une redite de `merge()`, qui fusionne des souvenirs EXISTANTS — affirmation du concile, fausse). Jamais de consolidation autonome (§6). Origine : l'assistant lui-même (tour 894), pas Hermes. **Fabien (01/12)** : oui, *« si ce n'est pas trop énervant à l'usage et pas trop sollicitant »* — rien dans le fil, au plus deux ou trois propositions et souvent aucune, rangées « À valider » dans « Mes souvenirs », un réglage du compte pour couper. Les souvenirs validés restent au seul compte (*« on reste comme ça pour le moment »*) |

> **Relevé des TROUS dans les fils réels — 2026-12-01** (accord de Fabien : « combler les trous »
> plutôt que construire ; LECTURE SEULE par les lecteurs communs de la trace, `tool_trace._walk`,
> `step_ok`, `family`, comptes de test exclus) : 370 tours de l'assistant, 544 appels, **0 outil
> inventé**, 64 appels sans succès, 26 réponses « je ne peux pas » — chacun confronté au code du
> jour. **Fermés depuis** (rien à faire) : suivre une installation (sa fin s'annonce dans le fil),
> verser au RAG (`add_item_to_rag`), lire la base (`dev_db_query`), une adresse de vidéo comme
> entrée d'une card (le créateur dérivé télécharge les adresses depuis le 26/11), un objet écrit en
> texte JSON (`decode_structured_args`, 07/11). **Ouverts** :
> - **T1** composer / enregistrer un pipeline : aucun outil (`tool_api.py:914-979`) — c'est D2 ;
> - **T2** 7 gestes du menu de la card sans outil (`CARD_MENU_TOOLS` : réordonner, déplacer dans
>   / hors d'un lot, fusionner, résultat de référence, résultat existant) et 144 routes sans outil
>   (`ROUTES_WITHOUT_TOOL_BUDGET`) ;
> - **T3** un sous-agent (concile compris) ne reçoit AUCUN outil de développement
>   (`assistant_engine.py:2650` : « le relais dev n'est pas une lecture ») : un concile sur un rapport
>   de `wama-dev-ai/outputs/` ne peut pas le lire (tour 770, 06/11) — ouvrir les LECTURES de
>   développement aux sous-agents d'un développeur est une décision ;
> - **T4** les erreurs du NAVIGATEUR sont invisibles à l'assistant (tour 940, 25/11 : l'avatar ne
>   chargeait plus) — aucune remontée d'erreur côté page ;
> - **T5** frictions d'arguments : `remember_fact` reçoit un genre inventé (×2 — la liste fermée
>   n'est pas au schéma), `dev_search_code` mélange `glob` et `path` (×4), `read_doc` cherché par
>   le titre entier d'une section ;
> - **T6** traduire les paroles du composer (28/11) — déjà au plan (`INPUT_MODEL_MATCHING §6.13`) ;
> - hors de l'assistant : DuckDuckGo répond par un défi anti-robot (×4, 31/10), le site de
>   l'université injoignable par le proxy (×3, 14/10).
> Ce relevé se REJOUE (lecture seule) avant chaque comblement : il dit aussi ce qui est fermé.
>
> ✅ **Comblés le 2026-12-01** (Fabien : *« oui pour T3, puis 4 en entier. Il faut tout aligner et
> compléter tout ce qu'il manque »*) :
> - **T1 / D2** — composer un pipeline : `list_studio_nodes` (la palette du compte,
>   `palette.palette_nodes`, ports typés et réglages), `check_studio_pipeline` (l'ÉBAUCHE, une
>   lecture : la validation du lancement sans rien lancer — `launch.check_graph`, extraite de
>   `launch_graph`, qui l'appelle —, le diagnostic des liens, le graphe mis à la forme du canvas par
>   l'aller-retour du manifeste), `get_studio_pipeline` (enregistré ou déclaré),
>   `save_studio_pipeline` et `delete_studio_pipeline` (la vue du Studio, sur l'accord EXPLICITE de
>   l'utilisateur : `confirm`, la forme de WAMA d'un geste à confirmer — dans l'assistant, son
>   « oui » depuis le chantier 2, livré le soir même) ; `list_studio_pipelines` rend aussi les
>   pipelines déclarés.
>   « Si A échoue, ne lance pas B » reste natif au run.
> - **T2** — les 7 gestes du menu de la card ont leur outil (`CARD_MENU_WITHOUT_TOOL_BUDGET` 7 → 0) :
>   `reorder_batch_items`, `reorder_my_queue`, `move_item_to_batch`, `remove_item_from_batch`,
>   `merge_items_into_batch` (les vues de `queue_manipulation`, leur refus dit — `_verdict` lit
>   désormais aussi leur `reason`), `set_item_result_file` (les deux ports du résultat, élément ou lot
>   pour la référence, par la route que le créateur empruntait déjà, `_result_gesture`). Routes sans
>   outil : 145 → 138 (les deux du résultat, cinq du Studio). Les 138 restantes sont surtout le Lab
>   (cam_analyzer, face_analyzer), le gestionnaire de fichiers et la médiathèque : un chantier par
>   surface, pas un trou de l'assistant.
> - **T3** — un sous-agent d'un DÉVELOPPEUR reçoit les LECTURES de la surface de développement :
>   chaque outil `dev_*` porte la marque d'effet du registre (`tool_effect`), la surface la publie
>   (annotations MCP, et `_meta` `wama/sub_agent` — le moteur de prod ne peut pas importer ces
>   outils, §16), le moteur l'ajoute aux outils d'un tour borné (`_sub_agent_dev_tools`) ; un
>   lancement (rôle, bac à sable, Claude Code, opération) reste refusé, même nommé.
> - **T4** — ce que le navigateur voit ÉCHOUER (un script qui lève, une ressource non chargée, une
>   promesse rejetée, un `console.error`) est posté par `wama-page-errors.js` (monté en tête de
>   `base.html`), gardé 24 h en cache, borné (`page_errors`), lu par `get_my_page_errors` ; le tour
>   dit, en queue de prompt, le NOMBRE d'erreurs récentes de la page courante — jamais leur texte.
> - **T5** — le genre d'un souvenir est un choix FERMÉ du schéma de `remember_fact` (enum, porte) ;
>   `read_doc` trouve une section par son NUMÉRO quand le reste du titre est écrit de mémoire
>   (`doc_sections.section_number`). ⚠ *Corrigé* : « `dev_search_code` mélange `glob` et `path` »
>   était FERMÉ depuis le 2026-11-17 (`da150a583`) — les quatre échecs relevés datent du 14/11 ; le
>   relevé du matin les a comptés ouverts sans confronter leur date au code.
>
> **Ce que la relecture au contexte neuf (`/reverif §0 bis`) a fait corriger avant le commit** —
> six écarts, tous confirmés au code : une requête DELETE posée dans la vue commune des outils
> (`_call_view`) faisait passer pour des écritures dix-sept LECTURES au filet AST de
> `tests_tool_effects` (elle vit désormais dans le seul outil destructeur) ; trois lectures du
> Studio gardées par la garde d'ÉCRITURE (`_refus_app`) ; une ébauche CYCLIQUE faisait tomber
> l'outil au lieu de dire le cycle ; la ligne du prompt demandait `get_my_page_errors(page)` alors
> que le modèle ne reçoit jamais l'adresse ; les outils de la file prennent des identifiants de
> lot que `list_my_items` promettait sans les rendre (il rend désormais `batch_id`, par
> `batch_common.batch_of`) ; un numéro de section qui revient dans plusieurs chapitres ouvrait la
> première (il est refusé, candidates listées). Et la règle des secrets dans un texte
> (`console_utils.redact_secrets`) sert désormais les journaux de développement et les erreurs du
> navigateur — elle vivait dans `dev_inspect` seul.
>
> **Décisions de Fabien du 2026-12-01 (soir)** :
> - ⏸ **`dev_db_query` garde l'accès d'un administrateur à `common.MemoryItem`** (*« on laisse
>   l'accès à l'admin pour le moment »*) — ses sous-agents compris depuis T3. Les souvenirs privés
>   des autres comptes restent donc LISIBLES par cette voie de diagnostic, alors que la file de
>   validation ne les montre plus (`WAMA_MEMORY §6`). **À rouvrir si on revient sur ce choix** : le
>   geste serait d'ajouter `common.memoryitem` à `DENIED_MODELS` (`dev_inspect.py`), ou d'y borner
>   les lignes au compte qui interroge.
> - ✅ **`dev_git`, la lecture de git** (*« on construit avec des gardes suffisantes pour ne pas
>   prendre de risque »*) : `status`, `log`, `diff`, `show`, `blame` — rien qui écrive ; réservé aux
>   administrateurs comme `dev_read_code`, ouvert à leurs sous-agents (une lecture) ; une référence
>   ne passe jamais d'option ni de `:` (qui lirait un fichier en contournant les refus de chemin) ;
>   `path` porte les refus de `dev_read_code` ; aucun pilote de diff ni conversion de texte ; git
>   lancé sans les `GIT_*` du processus ; depuis le 2026-12-03, sans verrou d'index (`status`
>   rafraîchissait l'index partagé) et les fichiers refusés écartés de TOUT diff, même sans
>   `path` ; sortie bornée, secrets masqués
>   (`console_utils.redact_secrets`). Écrire avec git (commit, push) reste hors de portée de
>   l'assistant (`AGENTS.md` § Collaboration wama-dev-ai). Garde `tests_dev_inspect.GitReadingTest`.

> **A et D1 livrés le 2026-11-18 — ce que la livraison a fait de plus, et pourquoi.**
> - **L'origine d'une app est UNE règle** (`sandbox.app_origin`) : `non_sandbox_apps`, `born_apps`
>   et `app_about.origin` l'écrivaient chacun (et `mecanismes_scan._scored_apps` recopiait
>   `non_sandbox_apps`, ramené à la revérification). Le registre `tools` la lit, et lit l'identité
>   des apps hors catalogue dans son domicile (`app_identity`) ; le fait `outils` lit le registre
>   (mesuré à la livraison : 135 outils versionnés — 63 transverses, dont les trois de la
>   programmation et `start_process_on_items`, 40 des apps de WAMA, 32 des surfaces hors catalogue,
>   registres, Studio, médiathèque ; 36 de plus à l'exécution, 30 des jumelles et 6 des apps nées
>   d'un manifeste. Le compte vivant est le fait `outils`, pas cette ligne). ⚠ *Ma première version classait ces surfaces par la table des politiques
>   d'accès (`DEFAULT_APP_ACCESS`) et les appelait « pages du substrat » : une seconde lecture de
>   « qu'est-ce que cette app ? » à côté d'`app_identity`, trouvée à la revérification.*
> - **Le schéma des arguments d'un outil a UN accesseur** (`tool_api.tool_param_schema`) : la
>   description, le schéma JSON, la coercition et la porte des choix relisaient chacun
>   `schema_for_app(app_id)`, et la garde MCP (`tests_mcp_server`) une cinquième fois. Un outil
>   transverse déclare le sien sur sa fonction (`tool_schema`, comme `tool_effect`) — la
>   programmation lit ainsi `schedule_params`, le schéma de la fenêtre et du fichier batch.
> - **Un instant déclaré n'est pas un fait de document** (`_unsourced_write_facts`) : « 2026-11-19
>   22:00 » était lu comme une année ET comme un téléphone non sourcés (`source_facts`), et la
>   programmation aurait été refusée à chaque appel. La règle lit le type `datetime` du schéma.
> - **Défaut d'autrui relevé par le registre** : `start_process_on_items` (2026-11-16), verbe
>   transverse à nom de triade, était gardé par une app « process_on_items » qu'aucune politique ne
>   déclare — déclaré transverse (`TOOL_APP_OVERRIDE`), une garde refuse désormais toute famille
>   que rien ne nomme. Son RÔLE de triade est gardé, comme celui d'`add_to_media_library` : le fil
>   le lit comme « l'utilisateur se sert de WAMA » (`conversation_store`).
> - **Garde du menu de la card** (`tests_tool_api_coverage`, `CARD_MENU_TOOLS`) : 7 gestes sans
>   outil, budget qui ne peut que baisser — réordonner, déplacer dans / retirer d'un lot, fusionner,
>   résultat de référence, résultat existant.
>
> ⚠ *Relu après le concile* : un avis l'a rejoint (« E2 réinvente `merge()` ») et l'arbitre l'a
> retenu — c'était faux, lu dans `store.merge` (`memory/store.py:540-547`). *Un concile se
> confronte au code comme une veille : l'unanimité n'est pas une mesure.*

### Chantier API — les outils de l'assistant (regroupé le 2026-12-16)

> **Regroupé ici à la demande de Fabien** (2026-12-16 : *« Pour ce qui est des outils, ça doit
> aller dans le chantier API. Regroupe tout ce qui touche à l'API. Ça faisait partie de notre
> chantier initial : Réflexion sur l'amélioration de l'agent WAMA »*). Les points 5 à 8 du bloc
> « 2026-11-16 — fil web n° 46 » de `WAMA_LLM.md` (la grille, le tri des routes, les extensions,
> l'auto-diagnostic) sont DÉPLACÉS ci-dessous mot pour mot ; un renvoi reste à leur place. Le
> reste de ce bloc (écoute, dépôt d'une card, Claude Code, chapeaux) n'est pas de l'API et y reste.
> Autres traces, datées, laissées où elles sont : `ROUTE §11 #44` (l'origine de la règle, le
> 2026-11-02), `ROADMAP §24.4` ① (septembre), les paliers de `PROJECT_STATUS`, et les lignes T2 et
> « Comblés le 2026-12-01 » du plan ci-dessus.

**Le principe** (décision de Fabien du 2026-11-02, `AGENTS.md`, philosophie point 5) : l'API est
UNE, `tool_api.TOOL_REGISTRY` ; l'API REST v1, le serveur MCP et l'exécuteur du Studio en
dérivent. Tout ajout fonctionnel la complète dans le même livrable. Un outil appelle la vue ou la
brique du bouton, jamais un second chemin. Recette : skill `/api-outils`. Garde :
`wama/common/tests/tests_tool_api_coverage.py`, dont les budgets sont EXACTS et ne peuvent que
baisser.

**État mesuré le 2026-12-16** (`manage.py shell`, lecture de `tool_api`) :

| mesure | valeur | qui la lit |
|---|---|---|
| outils au registre, à l'exécution (jumelles et apps nées d'un manifeste comprises) | 240 ; **244** remesuré le 2026-12-22 | registre `tools`, fait `outils` de `doc_facts` |
| adresses d'action (`action_routes`) | 230, dont 133 servies par un outil (`ROUTE_TOOLS`) ; **231 dont 135** remesuré le 2026-12-22 ; **250 dont 158** le 2026-12-29 | `route_coverage` : bloc « Outils de l'assistant » de `/apps/`, critère `tool_routes` |
| adresses sans outil | **94** (`ROUTES_WITHOUT_TOOL_BUDGET`) — 162 le 2026-11-16 ; **96** le 2026-12-22 (`share_item`) ; **95** le 2026-12-23 (`api_grant_revoke` → `share_item`) ; **94** le 2026-12-25 (`rag_retirer` → `remove_from_rag`, offert quand un retrait emporte ce dont un document du RAG est tiré) ; **92** le 2026-12-29 (nom d'un lot, réglages propres de ses cards) | la garde |
| adresses de coulisse, hors du compte | 15 (`PAGE_ONLY_ROUTES`, chacune avec sa raison) | la garde refuse une entrée périmée ou servie par un outil |
| gestes des fabriques / du menu de la card sans outil | 0 / 0 | la garde |

**Les décisions qui bornent le chantier** :
- 2026-11-16 — la grille vit dans `/apps/`, sans page neuve ; **ni le Lab ni le Studio** tant
  qu'ils ne sont pas portés et alignés ; n'ajouter que des fonctions déjà portées.
- 2026-11-18 — ce qui est annoncé au tour est ce que la porte laisse passer (B0,
  `permissions.accessible_tools`) ; un administrateur a tout.
- 2026-12-16 — une adresse qui n'intéresse que la page sort du compte (`PAGE_ONLY_ROUTES`) ; une
  adresse sans appelant se retire (`REMOVAL_LEDGER R302` `api_remount_shares`, `R306`
  `api_search`, `R307` le catalogue des apps et le parcours de dossiers du serveur) ; un geste
  qu'on peut vouloir demander passe par la MÊME porte que son bouton — remonter les dossiers
  connectés de tous les comptes : `dev_run_operation('remount_shares')`, réservé aux
  administrateurs, comme le bouton de la page « Exploitation ». Pour un compte, un dossier
  distant tombé se remonte quand on le lit, par la page ou par l'assistant
  (`user_files.live_mount_path`).

**Ce qui reste — les 97 adresses sans outil, par famille** (mesuré le 2026-12-16) :

| famille | n | adresses | statut |
|---|---|---|---|
| Lab | 56 | cam_analyzer, face_analyzer | hors chantier (décision du 2026-11-16), après leur portage |
| dossiers connectés | 5 | connecter (`filemanager:api_mounts`), retirer (`api_mount_delete`), connexion par le navigateur (`api_mount_login_flow`) et OAuth (`api_mount_oauth`), importer un dossier entier (`api_import`, outil à étendre) | ⏳ **suite proposée à Fabien le 2026-12-16** |
| partage, transfert, accès | 7 → 5 | ~~`common:api_partage`~~ (✅ 2026-12-22, `share_item` : portée ou personne, élément ou lot, copie des fichiers de dossier connecté, consentement — accord de Fabien), `api_transfer`, `api_access`, `api_access_request`, ~~`api_grant_revoke`~~ (✅ 2026-12-23, `share_item(unshare='grant:<id>')` qui POSTE cette route — la ligne lue dans `list_my_shares`, seule voie vers un partage transmis ; la demande d'accord du retrait, `share_removal.request_unshare_of_grant`), `api_replace_grant`, `api_people` ; hors route, `set_account_managed_units` (2026-12-23, responsables de niveau, M3) | ⏳ tenu par la session du partage (`WAMA_COLLABORATION`) |
| envoyer vers | 5 | `common:api_envoyer_vers`, `api_envoyer_vers_chemins`, `api_send_rendered`, `api_send_batch_rendered`, `api_send_batch_to` | ⏳ |
| réception d'une card | 3 | `common:api_reception`, `api_reception_hidden`, `api_reception_show_all` | ⏳ |
| RAG et souvenirs | 4 | `common:rag_preference`, `rag_retirer`, `memories_approve`, `memories_reject` | 🔄 *(relevé du 2026-12-26 : `rag_retirer` a son outil depuis le 25/12 (`a5c29b961`, `remove_from_rag`) ; valider un souvenir reste VOLONTAIREMENT à l'humain ; reste `rag_preference`.)* |
| notifications | 2 | `common:api_notification_act`, `api_notifications_read_all` | ⏳ |
| lot | 2 → 0 | ~~`common:api_batch_label`~~ (`rename_batch`), ~~`api_batch_own_settings`~~ (dit par `get_batch_state`) | ✅ 2026-12-29 |
| registres | 2 | `common:registre_refresh`, `registre_tache` | ⏳ |
| écriture assistée | 2 | `common:enrich_prompt`, `write_lyrics` | ⏳ |
| état de la machine | 2 | `common:system_stats`, `system_stats_full` | ⏳ |
| divers | 6 | `common:api_voices`, `api_media_probe`, `api_queue_content_search`, `console`, `api_subscription`, `api_promotion_request` | ⏳ |
| Studio | 1 | `studio:api_run_download` (télécharger les résultats d'un run) | ⏳ |

**Reprendre ce chantier** : (1) remesurer — `set(action_routes()) - set(ROUTE_TOOLS)` dans
`manage.py shell` ; ce tableau est une photo datée ; (2) charger `/api-outils` ; (3) commencer par
les dossiers connectés, la suite proposée ; (4) baisser le budget dans le commit qui ajoute
l'outil ; (5) relancer gunicorn, les workers, la passerelle Discord et le serveur MCP — ils
chargent le registre au démarrage.

**Livré le 2026-12-23 — les gestes d'agencement** (accord de Fabien du 2026-12-22) :
`arrange_page_brick`, un outil pour onze gestes de la disposition d'une page ; `get_page_bricks` dit en
plus les panneaux et leur disposition. Aucune adresse n'est concernée : la page garde sa disposition par
une seule route, déjà servie. Détail et limites : `WAMA_VOLETS §3-ter`.

**Livré le 2026-12-29 — les lots d'évaluation** (demande de Fabien) : `get_batch_state` dit ce que dit la
ligne « Évaluation » de la card mère (`batch_common.lot_measures`, une lecture pour la file et l'outil) :
le tableau contre la référence, sinon l'accord entre moteurs, vingt entrées au plus et leur total ; et les
réglages que des cards gardent pour elles. Un réglage `Param.several` s'annonce enfin comme une valeur OU
une liste (`_several_text`, `_json_property`) : la porte prenait la liste depuis le 21/12, aucune annonce
ne le disait. `rename_batch` nomme un lot. La conversation du visiteur (`visitor_chat`) est un canal de
l'assistant (`ASSISTANT_CHANNEL_ROUTES`) : elle faisait rougir le budget. Essayé en lecture sur le lot
réel 499 : 17 configurations rendues, 4 s. ⏳ servi après relance.

**Livré le 2026-12-25 — un MONDE apporte ses outils** : `common/utils/tool_declarations.py` porte la marque
d'effet (`tool_effect`, descendue de `tool_api`, qui la réexporte) et `register_tool('module:fonction', app=…)`,
appelé par le monde dans son `apps.py:ready()`. `tool_api._register_world_tools` les prend après les siens : un
nom déjà pris ou un module cassé écarte l'outil et le journal le dit, l'assistant ne tombe pas. API REST, MCP,
sous-agents et page des registres en dérivent sans une ligne. Premier usage : `describe_databases` du monde Data
(`WAMA_DATA_WORLD §13.20`). Garde : `tests_tool_effects.ToolsOfTheWorldsTest`.

**Remarques de la revérification du 2026-12-16, non tranchées** (relecteur à contexte neuf ;
chacune confrontée au code, aucune n'est un défaut qui casse un geste aujourd'hui) :
- le remontage à la demande passe par `dev_run_operation`, donc par le serveur de développement :
  s'il est arrêté, ni le bouton ni l'assistant ne remontent (le démarrage, lui, le fait) ;
- `open_page` (argument `demo` depuis le 2026-12-27 : une démonstration rejouée, `ROADMAP §30.5`) : `tab` et `item` donnés ensemble, `item` l'emporte sans le dire ; et `item` est un
  entier, alors que la surface `analysis` du face_analyzer a des clés UUID ;
- `PAGE_ONLY_ROUTES` mêle deux natures : les adresses que seul un écran appelle, et une exclusion de
  SÉCURITÉ (les clés de service, qui ne passent jamais par une conversation) — à séparer si une
  troisième nature apparaît ;
- `inspect_user_file` rend la card d'un fichier (`output_of`) sous une clé nommée `app` qui porte
  une SURFACE (`tool_api.py`, `result['output_of'] = {'app': owner['surface'], …}`) ;
- la description de `dev_run_operation` est en français, quand `/api-outils §2` demande l'anglais
  aux outils ;
- l'onglet d'une page d'app se dit par `?tab=` à l'assistant et par l'ancre `#<id>-pane` dans la
  page — deux graphies d'une même déclaration (`navigation.APP_PAGE_TABS`), lues toutes deux à
  elle.

**Historique** — déplacé mot pour mot de `WAMA_LLM.md`, bloc « ⭐ 2026-11-16 — fil web n° 46
(14/11) », points 5 à 8 :

5. **La GRILLE de l'API, dans `/apps/`** (décision de Fabien : sans page neuve). UNE mesure,
   `tool_api.route_coverage` — la déclaration route → outil (`tool_api.ROUTE_TOOLS`) et son
   lecteur (`action_routes`) ont quitté le test pour le registre —, trois lecteurs : le budget de
   `tests_tool_api_coverage` (162 routes sans outil sur 226), le critère `tool_routes` de la
   grille de conformité (par app ; non applicable sans route d'action hors des fabriques) et le
   bloc « Outils de l'assistant » de la page, montré aux développeurs, page par page. Mesuré le
   jour même : trois apps rouges sur ce critère — imager (2 routes : résolutions), avatarizer
   (galerie d'avatars), converter (préréglages).

6. **Le TRI des 162 routes sans outil** (même jour, demande de Fabien). Chaque route lue, son
   corps confronté à celui de l'outil candidat. Budget **162 → 152**.

   **Dix avaient déjà leur outil** (même brique des deux côtés), il leur manquait la ligne dans
   `ROUTE_TOOLS` : la liste et le suivi des notifications (`list_my_notifications`), l'ajout au
   RAG (`add_item_to_rag`, `add_file_to_rag` par chemin), l'état des registres
   (`list_registries`), « Re-mesurer » la conformité (`dev_run_operation`), la recherche de
   fichiers (`find_user_files`), ranger un résultat ou un fichier en médiathèque
   (`add_item_to_media_library`, `add_to_media_library`), lancer et suivre un pipeline du Studio
   (`run_studio_pipeline`, `get_studio_run_status`).

   **Les 152 qui restent**, en quatre familles :

   | famille | routes | ce que c'est |
   |---|---|---|
   | outil à ÉTENDRE | 6 | l'outil existe et fait moins que la route |
   | outil à ÉCRIRE | 71 | un geste que la page offre, sans outil |
   | Lab | 56 | cam_analyzer (48) et face_analyzer (8) n'ont aucun outil — ni triade, ni session |
   | propre à l'écran | 19 | ✅ décision de Fabien : les sortir de la mesure, ou non *(relevé du 2026-12-26 : tranché le 16/12 (`1988d46d8`, `tool_api.PAGE_ONLY_ROUTES`, chacune avec sa raison).)* |

   *À étendre (6)* — `media_library:api_list` et `api_system_list` (`list_media_assets` ne lit
   que les assets du compte : ni ceux qu'on lui partage, ni ceux du système — voix, galerie
   d'avatars) ; `filemanager:api_tree` et `api_children` (`list_user_files` connaît six
   dossiers, l'arbre tous) ; `filemanager:api_import` (les créateurs prennent un fichier, pas un
   dossier entier) ; `studio:api_pipelines` (lister oui, enregistrer non).

   *À écrire (71), par geste* — common (42) : partage, transfert, accès à une card reçue,
   demande de promotion (7) ; fichiers libérés (6) ; « Envoyer vers » d'une card ou d'un lot
   (5) ; ranger une card reçue (3) ; RAG — retirer, préférences — et valider un souvenir (3) ;
   notifications — marquer lue, tout lire (2) ; nommer un lot, lire ses valeurs propres (2) ;
   résultat existant et résultat de référence (2) ; actualiser un registre et son suivi (2) ;
   enrichir un prompt, écrire des paroles (2) ; état de la machine pour tout compte (2) ; voix
   offertes, propriétés d'un média, recherche par le contenu d'une file, console, abonnement,
   accord d'arrêt-relance (6). Gestionnaire de fichiers (11) : supprimer, vider, créer un
   dossier, déplacer, renommer, informations (6) ; dossiers connectés (5). Médiathèque (9) :
   modifier et supprimer un asset (2), mots-clés de prompt (4), banques externes (3). Studio
   (5) : nœuds, pipelines déclarés, détail d'un pipeline, ZIP d'un run. Apps (4) : résolutions
   de l'imager (2), galerie de l'avatarizer, préréglages du converter.

   *Propre à l'écran (19)* — ce qui n'a pas de sens hors d'une page : sélecteur de dossier du
   serveur, retours et suivis de connexion à un nuage, envoi d'octets par le navigateur, aperçu
   (gestionnaire de fichiers, 7) ; catalogue et modes lus par le JS, verrou doux d'une modale
   ouverte, menu de l'arbre (common, 4) ; card d'entrée rendue, contexte d'un nœud, nœuds
   indisponibles, compte d'un lot (Studio, 4) ; compteurs, estimation avant ajout, clés des
   banques — une clé ne passe pas par une conversation (médiathèque, 4).

   Relevé au passage : `filemanager:api_search` garde SA liste de dossiers écrite à la main
   (`filemanager/views.py:491-517`, ni jumelles ni dossiers connectés) à côté de la brique
   commune que lit l'outil (`common/services/user_files.find_user_files`) — deux périmètres pour
   une recherche ; `api_remount_shares` dit dans sa docstring qu'aucune adresse ne l'ouvre plus.
   → *2026-12-16 : `api_search` n'avait aucun appelant — retirée (`REMOVAL_LEDGER R306`) ;
   `find_user_files` est la seule recherche par nom.* → *2026-12-25 : elle sert aussi la recherche du volet,
   par une `api_search` réécrite sur elle.*
   → *2026-12-16 : « adresse » y voulait dire adresse IP (l'exemption `127.0.0.1` retirée le
   2026-11-06), pas « route non branchée ». Le vrai constat : la route n'avait plus d'appelant (le
   démarrage lance `manage.py remount_shares`, aucune page ne l'appelait). Décision de Fabien : un
   bouton sur une page d'administration — l'opération `remount_shares` de la page « Exploitation »
   (`common/operations.py`), que l'assistant lance par `dev_run_operation` ; la route est retirée
   (`REMOVAL_LEDGER R302`), budget des routes sans outil 117 → 116. C'est la SEULE porte : le
   bouton de la page (`common:api_operations_run`) et l'assistant passent tous deux par
   `dev_run_operation` (administrateurs), qui nomme désormais ce geste dans sa description ;
   un dossier DISTANT d'un compte se remonte aussi de lui-même quand on l'ouvre
   (`filemanager.api_children`, `remote_mounts.ensure_mounted`). Même jour : la card dont un
   fichier est le résultat (le « menu de l'arbre ») est dite par `inspect_user_file`
   (`output_of`, vue `common:api_item_for_path`) — 116 → 115.*
   → *2026-12-16, décision de Fabien sur les « propres à l'écran » : « si elles n'ont d'intérêt
   qu'en coulisse, on les retire des adresses sans outil ». Les 18 restantes (le menu de l'arbre
   ayant reçu son outil) sont DÉCLARÉES, chacune avec sa raison, dans
   `tool_api.PAGE_ONLY_ROUTES`, que `action_routes` écarte — donc aussi la page du catalogue et
   le critère `tool_routes` ; la garde refuse une entrée périmée ou servie par un outil
   (`tests_tool_api_coverage…test_a_route_only_the_page_calls_exists_says_why_and_has_no_tool`).
   Budget 115 → 97. Le ZIP d'un run du Studio (`studio:api_run_download`) reste compté : c'est
   un geste.*
   → *Revérification du même soir (relecteur à contexte neuf) : trois des 18 n'avaient AUCUN
   appelant — le catalogue des apps (`common:api_apps`, appelant retiré du Studio le 2026-10-03),
   le parcours et la recherche de dossiers du serveur (`filemanager:api_browse_fs`,
   `api_find_folder`) — : retirées (`REMOVAL_LEDGER R307`), **15** restent. La garde ne lit pas
   les appelants ; le tri se fait à la lecture (`/api-outils §3`). Et le remontage d'un dossier
   distant tombé n'avait lieu qu'à l'ouverture dans la PAGE : l'assistant lisait le dossier comme
   VIDE et « complet ». La règle vit désormais dans la brique (`user_files.live_mount_path`), lue
   par l'arbre de la page, les outils (`list_user_files`, `find_user_files`, la désignation) et le
   placement des sorties — elle était recopiée deux fois.*

7. **Premières extensions** (même jour ; décision de Fabien : ni le Lab ni le Studio pour le
   moment — ils se portent et s'alignent d'abord). Budget **152 → 148**.
   - `list_media_assets` appelle LA vue de la page (`media_library:api_list`, par
     `tool_api._page_view`) dans la portée de la page : les assets du compte, ceux qu'on lui
     partage et ceux du système, chacun avec son `origin` et son `path`. La règle qui liste est
     celle qui laisse désigner (`media_paths.readable_by`). Avant : la table relue à part, assets
     du compte seuls — une voix ou un avatar du système n'existait pas pour l'assistant.
   - `list_user_files` lit l'ARBRE du gestionnaire à sa déclaration, par la brique de
     `find_user_files` (`user_files.list_folder`, `locations`) : `folder=''` nomme les dossiers,
     tout dossier de l'arbre se lit, dossiers connectés compris, parcours borné. Les six dossiers
     écrits à la main sont retirés (`REMOVAL_LEDGER R239`).
   - `tool_api._page_view` : l'outil appelle la vue que `ROUTE_TOOLS` nomme — la forme du model
     manager (`_model_manager_view`, qui s'y ramène), ouverte à toute page.
   - La page `/apps/` dit ce que son tableau ne compte pas : les gestes communs (déposer, lancer,
     suivre) sont mesurés à côté (`tool_api.triad_coverage`, lue aussi par le test). Une app à
     « 0 / 1 » se lisait comme une app sans outil.

   ~~⏳ Non étendu, à décider : `filemanager:api_import`. L'envoi vers une app a DEUX chemins de
   naissance […]~~ — **constat FAUX, corrigé le 2026-11-17 (relevé par Fabien : « il n'y a qu'un
   importer commun […] seule la façon de l'utiliser diffère »)**. Chaque app a UNE fonction de
   naissance, appelée par le dépôt de sa card, par son importeur et par son outil de création
   (`WAMA_APP_CONVENTIONS §8.3`, commit `18925bb0b` : `new_media_settings`,
   `new_transcript_settings`, `services.create_synthesis`…) ; l'import du gestionnaire n'en est
   qu'une ENTRÉE, qui ajoute ses gardes, la provenance, le domaine et le regroupement à l'arrivée
   (`filemanager/views.py:1326-1412`). Rien à décider. Ce qui restait vrai : **l'assistant, app
   sans page, n'était pas une destination d'« Envoyer vers »** (aucun importeur) — fermé le jour
   même : `register_pageless_tool(receives_designations=True)`, destination dérivée par
   `send_to.designation_receivers` (déclaration + accès + `check_designation`), livrée par la page
   à la cible déclarée `data-fm-designate="assistant"` par l'événement du glisser ; le volet se
   dévoile (`WamaAvatarPanel.reveal`). Le tour web reçoit les chemins par la même règle
   (`views._turn_message` → `send_to.designable` : la sortie d'une card REÇUE en partage était
   jetée par la garde de l'arbre seule). Gardes : `tests_send_to.DesignationReceiversTest`,
   `DesignationDeliveryUnderV8Test`, `AssistantSectionRevealsWhatItReceivesUnderV8Test`,
   `tests_assistant_deposit_settings.WebTurnTakesDepositedFilesTest`.
   ~~⚠ Écart mesuré le même jour, non soldé : les créateurs des 11 apps réelles prennent UN fichier
   par appel […] quand le créateur d'une app née d'un manifeste prend une LISTE par port […]~~ —
   **soldé le soir même (décision de Fabien : « aligne les créateurs »), et le constat était à
   moitié faux** : UN élément par fichier est l'unité de WAMA partout (la card poste un dépôt par
   fichier puis `consolidate` — `wama-import.js:441` ; l'import appelle son importeur par fichier
   puis `consolidate_arrival` — `filemanager/views.py:1378-1409` ; le Studio de même —
   `studio/tasks._consolidate_lot_cards`). Le créateur d'une app née d'un manifeste ne faisait PAS
   mieux : il postait la liste, et la vue de dépôt générée n'en garde que le premier
   (`views_gen.py` `received[0]`) — les suivants étaient perdus sans un mot. Ce qui manquait à
   l'assistant était le REGROUPEMENT à l'arrivée. Désormais, au point d'exécution unique
   (`execute_tool`) : un argument où arrive un fichier de TRAVAIL de la card
   (`tool_api.arrival_arguments`, lu au contrat port → argument du Studio,
   `generic_runner.work_arguments` — aucune liste écrite) prend une liste ; chaque fichier passe
   l'appel ordinaire (droits, porte du schéma, naissance de l'app), puis `consolidate_arrival` sur
   le modèle de la triade ; un fichier refusé est nommé, les autres sont créés (comme l'import).
   Annoncé au modèle dans le schéma JSON et la liste texte (`ARRIVAL_NOTE`) ; `items_of_step`,
   `relay_quality_intent` et `relay_next_step` lisent `item_ids` (le rappel nomme `launch_batch`).
   Le créateur d'une app née refuse plusieurs fichiers sur un port. **Recadré le 2026-11-18
   (Fabien : « je dois pouvoir glisser plusieurs partitions, plusieurs fichiers MIDI » ; « pour les
   apps nées d'un manifeste, il n'y a pas de raison que leur fonctionnement diffère »)** : la
   déclaration est celle du JETON de port (`multi`, `app_modes.INPUT_TYPES`), que la card lit pour
   son `input multiple` et l'outil pour ses arguments — `work_arguments` (port de travail `multi`,
   la partition comprise désormais) et `single_file_arguments` (référence, résultat existant) ;
   `_arrival` refuse une liste sur un port à un fichier pour TOUTE app (la voix de référence du
   synthesizer comme les références du Writer), avant l'outil ; deux ports chargés chacun de
   plusieurs fichiers sont refusés sur la card comme par l'outil (`CARD_DESIGN §11.11 G`). Le
   contrôle propre au créateur d'une app née ne vaut plus que pour une consigne en liste.
   ~~Reste, déclaré : `add_to_audio_enhancer` hors du Studio~~ — **faux cadrage, relevé par Fabien
   le 2026-11-21** : ce n'est pas un écart déclaré, c'est un RESTE DE PORTAGE (`ROUTE §11 #42` ⑥,
   « l'assistant (`audio_enhancer` en dur) ») — l'ajout d'une app est UN outil, `add_to_enhancer`,
   le domaine lu à la nature du fichier comme l'import (③, `arrival_domain`). Le portage relève de
   la table commune des entrées (`INPUT_MODEL_MATCHING §6.13`), en cours dans une autre session ;
   ce qu'il touche est consigné à `PROJECT_STATUS §PALIER 2026-11-24, « LES CRÉATEURS DE
   L'ASSISTANT »`. Gardes : `tests_arrival_consolidation.ArrivalThroughTheAssistantTest`,
   `ArrivalArgumentsComeFromTheWorkPortsTest` (renommée le 2026-12-01), `tests_card_lot_from_files`, `tests_score_input`,
   `tests_born_app_tools` (une consigne en liste).
   ✅ **Porté le 2026-11-25** (la session de la table des entrées l'a rendu : il ne touche pas
   ses tables ; `REMOVAL_LEDGER R246`). `add_to_enhancer` est le seul créateur de l'enhancer :
   le domaine qui reçoit est celui que l'appel nomme (`domain`, pour l'audio d'une plateforme
   vidéo), sinon celui de la nature du fichier (`app_modes.arrival_domain`) ; l'élément naît sur le
   modèle de la SURFACE du domaine (`DetailRegistry`), par la fonction de naissance de sa card, et
   le résultat rend cette surface (`surface`). L'outil d'ajout d'une app annonce la RÉUNION des
   schémas des domaines où arrive un fichier (`app_modes.arrival_domains`,
   `param_schema.schema_union` : jamais plus stricte qu'aucun d'eux, l'aide d'un réglage qui
   diffère nomme les valeurs de chaque domaine) ; le schéma du domaine qui reçoit s'applique une
   fois le fichier reçu (`tool_api._domain_settings` : un réglage de l'autre domaine est refusé,
   jamais jeté). Le suivi lit la surface rendue (`created_surface` : `items_of_step`, les relais
   du curseur et de l'étape suivante — `start_audio_enhancer` —, le regroupement à l'arrivée, un
   lot par surface). La jumelle `enhancer_01`, qui n'avait AUCUN créateur audio, a son ajout
   re-ciblé et la triade de sa surface audio (`sandbox.surface_pairs`, lu aussi par la copie
   d'une jumelle). Mesuré avant / après sur les 175 outils : quatre annonces changent —
   l'enhancer et sa jumelle (le domaine, les réglages audio), l'anonymizer et sa jumelle
   (`ocr_scanned_pages`, le réglage du domaine document qu'il traitait sans l'annoncer). Reste
   au Studio : le nœud de l'enhancer ne sert que l'image / vidéo — un nœud PAR DOMAINE, décidé le
   2026-11-14 (`ROUTE §11 #42` ⑥), n'est pas construit ; le port `work_audio` garde sa ligne de
   `UNWIRED_PORTS_BUDGET`. Gardes : `tests_tool_item_contract.OneCreatorForEveryDomainTest` et
   ses deux contrats génériques (une surface servie a son détail, son lancement, son suivi ;
   aucune surface n'a de créateur à elle), `tests_arrival_consolidation` (deux domaines, un lot
   par surface), `tests_mcp_server` (la réunion), `tests_tool_api_coverage` (ce qu'annonce un
   créateur), `tests_sandbox_coherence` (les surfaces d'une jumelle) — dix contre-épreuves rouges.

   ~~⏳ Les routes d'app ne sont pas toutes des gestes […] un outil « les choix d'un réglage » les
   ferait toutes~~ — **sans objet, mesuré le 2026-11-17** : `list_media_assets` rend les voix et
   les avatars du système depuis le 16/11 (la vue de la médiathèque, `tool_api.py:1285`),
   `synthesize_text` dit la forme d'une voix (`'sa_<id>'`, `'ua_<id>'`, `tool_api.py:680`),
   `add_to_avatarizer` prend `avatar_gallery_name`, `list_model_choices` le catalogue *(2026-11-26 :
   les outils d'ajout sont DÉRIVÉS de la card, `REMOVAL_LEDGER R250` — la forme d'une voix est dite
   par l'aide du réglage `voice_preset` du schéma, l'avatar se NOMME sur le port `work_image`, comme
   tout asset de la médiathèque sur un port fichier)*. ~~Reste un
   portage, pas une décision : la conversion rapide du gestionnaire lit encore la table des
   préréglages~~ — **soldé le 2026-11-19** (Fabien : « l'aligner sur le fonctionnement commun ») :
   la modale rend le curseur du schéma par `WamaParams` (servi par `converter:api_presets` avec sa
   position de naissance, l'effet réel de la position et ses libellés du schéma) ; `quick_convert`
   applique le geste par les fonctions de la ⚙ (`_apply_quality_gesture`, `_quality_spread`), sans
   plus forcer « Équilibré ». Deux défauts anciens de la même modale corrigés au passage : elle
   suivait `data.job_id` (la vue rend `id` depuis le 2026-08-22) et attendait `DONE`/`ERROR`
   (retirés le 2026-09-18) — une conversion réussie ne se terminait plus à l'écran. La
   revérification du même jour a retiré une troisième recopie : la table extension → nature du
   menu (« mirrors format_router.py »), servie désormais par la page
   (`converter_input_extensions_json`, `SUPPORTED_CONVERSIONS`, lu aussi par `detect_media_type`). Garde :
   `converter.tests.QuickConvertTakesTheCommonSliderTest`, `tests_status_ui` (aucun script ne
   compare un état à un mot retiré). À la NAISSANCE d'un élément (dépôt, import, lot, outil), le
   curseur est une trace sans effet sur l'encodage (`apply_birth_settings`, garde
   `test_l_element_nait_COMPLET…` : qualité 85 du schéma) ; l'y appliquer change l'encodage de tous
   les dépôts (mesuré : image 85 → 90, vidéo CRF d'ffmpeg → 20 `slow`, audio Auto → 224k).
   ✅ **Décidé par Fabien le 2026-11-25, ✅ fait le même jour** : le curseur S'APPLIQUE à la
   naissance, et l'utilisateur est TOUJOURS informé des réglages posés automatiquement, pour lancer
   en connaissance de cause ; un réglage qui ne lui convient pas se SURCHARGE par son geste, dans
   l'accordéon avancé (`ROADMAP §31.7`, premier point) — « un comportement universel et uniforme,
   et l'utilisateur sait toujours ce qu'il est en train de faire ». Fait ainsi :
   - **la naissance** (`converter.views.apply_birth_settings`, toutes les voies : dépôt, lot, outil,
     import, conversion rapide, jumelle) : la position de naissance — postée, sinon retenue, sinon
     celle du schéma — s'étale en réglages d'encodage dans la couche PRÉRÉGLAGE de la cascade
     commune (`new_element_settings(preset=…)`), sous ce que l'auteur a posé ; ses traces
     (`quality_intent`, `quality_preset`) comme le geste de la ⚙. Une ligne d'URL dont la nature
     n'arrive qu'avec le fichier les reçoit à l'arrivée (`tasks._derive_media_type`,
     `nature_arrived` : seuls les réglages qui dépendent de la nature). Ce que le curseur a écrit
     n'est pas retenu au volet comme un geste (`_remembered_drop`) ;
   - **l'information** : `Param.effect_source` déclare qu'un curseur ÉCRIT des réglages, et où lire
     ce qu'une position pose (`converter:api_presets`, `values_for_intent` — l'interpolation ne vit
     qu'au serveur). `WamaParams` le DIT sous le curseur, sur toute surface (⚙ d'une card et d'un
     lot, volet, conversion rapide du gestionnaire de fichiers, qui perd sa ligne d'effet à elle),
     chaque réglage par le libellé du schéma, un réglage retouché dit « retouché » ; un geste du
     curseur l'ÉCRIT dans les champs, et le volet de création l'écrit dès son rendu — ce qu'il
     montre est ce qu'il poste ;
   - **la surcharge** : chaque réglage qu'écrit le curseur est rangé dans l'« Avancé » de son étape,
     par une règle lue dans sa table (`params.SLIDER_WRITES`), jamais par une liste.
   Trouvé en le câblant (`REMOVAL_LEDGER R249`) : la vitesse x264 (`preset`) et `optimize` étaient
   écrits sans être déclarés — `preset`, sans colonne, se perdait sur tout job de la file. La vitesse
   est devenue le réglage `encoder_preset` (colonne, `converter/0017`) ; `optimize`, que rien ne
   lisait, est retiré. Mesuré : aucune préférence d'encodage retenue en base, 24 jobs (5 en attente,
   qui gardent leurs colonnes). Gardes : `converter.tests.TheSliderAppliesAtBirthTest`,
   `…test_every_notch_of_the_slider_lands_on_a_choice_of_the_schema` (chaque clé écrite : déclarée,
   avancée, avec sa colonne), `tests_cap_from_js.TheSliderSaysWhatItSetsTest`. ✅ Le même jour, les débits
   160k et 224k entrent aux choix du schéma, et toute valeur interpolée prend le choix le plus
   proche (`quality_presets._on_schema_choices`, garde
   `converter.tests…test_every_notch_of_the_slider_lands_on_a_choice_of_the_schema`).

   ✅ **2026-12-07 — les gestes du gestionnaire sur un fichier** (suite du tri du point 6, « à
   écrire », gestionnaire de fichiers). Budget **138 → 132**. `manage_user_file` poste la VUE de la
   page (`_page_view`) pour renommer, déplacer, créer un dossier, supprimer un fichier et vider un
   dossier — les règles de la page viennent avec : dossier temporaire seul pour déplacer et créer,
   cards qui SUIVENT un fichier renommé ou déplacé (`file_references.repoint`), et un fichier
   qu'une card utilise qui répond d'abord `in_use` (D20) avant `even_if_used=true`. Supprimer et
   vider attendent l'accord de l'utilisateur (`approval` + `when`), les trois autres non : la page
   ne les fait pas confirmer. La fenêtre « Informations » (`filemanager:api_info`, propriétés du
   média et usage du fichier) ÉTEND `inspect_user_file`, sans outil de plus. Garde :
   `tests_tool_api_lectures.ManageUserFileTest`. Reste à écrire dans la famille : les dossiers
   connectés (5) ; propres à l'écran : sélecteur de dossier du serveur, retours de connexion,
   envoi d'octets, aperçu.
   ✅ **Même jour — la médiathèque** (« à écrire », 9). Budget **132 → 123**. Chaque outil lit ou
   poste la vue de la page, sous la garde de l'app `media_library` : `manage_media_asset`
   (modifier, supprimer — un asset À SOI, le partage restant en lecture seule par
   `owned_by`), `list_prompt_keywords` / `manage_prompt_keyword` (ajouter, copier et demander la
   promotion sont directs ; partager et retirer attendent l'accord, rendre système aussi pour un
   administrateur — un autre compte est refusé tout de suite), `search_media_banks` (la liste des banques par nature, puis la recherche avec la clé
   de l'utilisateur, côté serveur ; l'adresse du fichier rendue sous `download_url`) et
   `import_from_media_bank` (le bouton « Importer », domaines déclarés par le connecteur, licence et
   auteur gardés ; direct comme `add_item_to_media_library` : la page ne le fait pas confirmer,
   l'asset est privé et se retire). Garde : `tests_tool_api_lectures.MediaLibraryGesturesTest`.
   *Le 2026-12-25 (essai avec l'assistant, fil 79)* : une requête sans banque les interroge TOUTES en un appel
   (essayées une à une, sans clé pour certaines, elles épuisaient les huit actions du tour) et dit celles qui
   ont refusé (`banks_that_failed`) ; l'import n'a plus besoin que de la banque et du numéro, WAMA retient le
   reste une heure (`_bank_result_key` : le modèle recopiait mal une adresse signée). Deux défauts des banques
   corrigés : `pixabay.com` manquait à `download_domains` ; Wikimedia dit ses refus en HTTP 200.
   Restent propres à l'écran : compteurs, estimation avant ajout, clés des banques (une clé ne
   passe pas par une conversation).
   ✅ *(relevé du 2026-12-26 : fait le 07/12 (`d45e69374`, gestes déclarés au registre) ;
   `manage_prompt_keyword` demeure pour ajouter et copier.)* **Les mots-clés rejoindront
   `manage_registry_entry`** (l'outil des gestes d'auteur de toutes
   les familles) quand leur registre déclarera ses gestes : c'est l'écart 3 de
   `WAMA_COLLABORATION §4.8`, que la garde `ModalSharedFamiliesTest` lie au partage par la modale
   commune (D1, même jour, une autre session) — le déclarer seul ferait rougir cette garde et
   laisserait deux sélecteurs de partage sur la page. D'ici là, l'outil poste les vues de la page.
   ⚠ **Revérification du même jour (relecteur neuf)** : un fichier utilisé par des cards
   (`in_use`) se disait FAIT après l'accord — il rend désormais `done: false` et sa raison
   (`tool_trace.result_error`) ; `mkdir` prend le dossier parent tel que `list_user_files` le
   nomme (préfixe `users/<id>/temp/` retiré, comme la page) ; `manage_user_file` passe la garde
   d'app du gestionnaire de fichiers (`TOOL_APP_OVERRIDE`) ; la recherche dans une banque rend
   `download_url` (le connecteur le range sous `_download_url`) ; un refus 403 d'une vue garde son
   motif dans `detail` (`_verdict`, « Domaine non autorisé : … ») ; « demander la promotion »
   d'un mot-clé, qui manquait, passe par la route commune `api_promotion_request`.
   ✅ **2026-12-15 — les fichiers inutilisés** (« à écrire », famille commune, 6). Budget
   **123 → 117**. Trois outils TRANSVERSES, comme leurs routes (`common:api_released_files_*`,
   compte connecté seul), chacun par la vue de la page : `list_unused_files` (l'onglet
   « Inutilisés » de la médiathèque : taille, ancienneté, origine lisible, date de suppression quand
   la rétention est finie — lire ne marque rien ; le relevé de la page qui ANNONCE les fichiers
   neufs, et les marque annoncés, reste à l'écran, l'outil lisant la liste entière qui les
   contient), `preview_freed_files` (ce que retirer un élément, un lot ou toute la file libérerait —
   la question de la confirmation de suppression ; sous la garde de l'app visée, comme
   `delete_item`) et `manage_unused_files` (supprimer, garder, renouveler une rétention finie ; seul
   « supprimer » attend l'accord, chaque fichier étant revérifié juste avant). `delete_item` le dit
   désormais : ce qu'il libère reste sur le disque. Garde : `tests_released_files.AssistantToolsTest`
   (contre-épreuve : chacun des trois corps neutralisé → rouge). Relevé sur la base : le compte de
   test nocturne porte **780 fichiers inutilisés** (28 Mo), rétention infinie — rien ne les retire.

8. **L'AUTO-DIAGNOSTIC : la trace des outils devient une mesure** (même jour, demande de Fabien :
   « améliorer l'auto-diagnostic de WAMA […] qu'il sache débuguer lui-même sous la supervision de
   Claude […] voir là où ça bloque […] un suivi de tout ça, notamment les capacités de dev de
   l'assistant »). C'est le chantier 3 de `WAMA_HARNESS §9` (écart 6), tracé et jamais fait :
   `common/services/tool_trace.py` donne à chaque étape son verdict et sa durée, et le lit
   (`manage.py tool_usage`, opération « Outils de l'assistant » de la page Exploitation,
   bloc sous la grille de `/apps/`).

   **Premier relevé**, sur les fils réels (lecture seule, 2026-09-28 → 2026-11-16) : 217 tours
   à outils, 473 appels, **60 en échec**. Les outils de développement portent l'essentiel de
   l'usage (135 appels sur 301 les trente derniers jours) et 27 des 60 échecs. 125 outils
   déclarés n'ont jamais été appelés. Les échecs relevés, avec ce que dit l'erreur :

   | outil | échecs / appels | ce que dit l'erreur |
   |---|---|---|
   | `dev_run_role` | 11 / 42 | `args` passé en chaîne au lieu d'un objet (2) ; valeur refusée pour `task` (2) |
   | `ask_claude_code` | 6 / 14 | « une modification se fait en tâche de fond : appelle `dev_claude_code` avec write=true » (3) ; pas de réponse en 60 ou 120 s (2) |
   | `dev_search_code` | 4 / 7 | « `glob` porte sur le nom du fichier, `path` sur le dossier » — le modèle passe `**/*.py` |
   | `search_web` | 4 / 13 | DuckDuckGo répond par un défi anti-robot |
   | `install_model` | 4 / 13 | emplacement non déclaré, clé inconnue, taille indéterminable |
   | `dev_db_query` | 3 / 3 | table inconnue (`wama.Model`, `wama.ModelItem`) ; forme `app.Model` attendue |
   | `read_web_page` | 3 / 13 | sites de l'université injoignables (réseau) |
   | `dev_read_log` | 2 / 3 | « journal introuvable dans logs/ : 'gunicorn.log' » |
   | `remember_fact` | 2 / 4 | `kind` inconnu (`context`, `procedure`) — l'erreur liste les valeurs |
   | `add_to_transcriber` | 2 / 5 | moteur hors schéma — l'erreur liste les valeurs |
   | `add_to_composer` | 2 / 2 | `prompt` exigé ; une adresse YouTube refusée (traitée le 16/11 : `_receive`) |

   ✅ **Ce que le relevé demandait, fait le 2026-11-17** (demande de Fabien : « corrige les outils
   désignés par le relevé ») : chaque échec relu avec sa date et ses arguments, puis confronté au
   code du jour. Cinq causes étaient déjà corrigées APRÈS l'échec, rejouées sans effet de bord :
   `args` d'un rôle en texte JSON (décodé depuis le 07/11, `decode_structured_args`), « Outil
   inconnu » d'un outil `dev_*` quand la surface ne répond pas (dit depuis le 07/11,
   `UNREACHABLE_REFUSAL`), `gunicorn.log` (noms proches depuis le 12/11), le moteur
   `qwen3-asr-1.7b` (accepté), l'adresse YouTube du composer (16/11). Six corrigées ce jour :

   | outil | ce qui échouait | correction |
   |---|---|---|
   | `dev_search_code` | motif à « / » refusé (`**/*.py`) | UNE lecture du motif pour lister et chercher (`dev_inspect._pattern_hit`, que `dev_list_code` faisait déjà) ; aucun fichier lu se dit (`note`) |
   | `dev_db_query` / `dev_db_schema` | nom de table deviné | le refus cite les tables proches (`wama.Model` → `model_manager.AIModel`) ; `dev_db_schema` sans `table` les liste, comme `dev_read_log` sans `path` |
   | `dev_run_role` (`integrator`) | `need` refusé | l'option s'appelait `--besoin` (anglais, comme `app` et `repo_app`) ; une garde lit par AST que chaque argument admis est une option du script |
   | `ask_claude_code` | délai de 60 ou 120 s | le refus attribuait l'échec au jeton OAuth (qui cède après 10 à 15 min) : il dit le délai de l'appel, et l'outil la voie (`dev_claude_code`, write=false) |
   | `add_to_composer` | séparer des pistes sans consigne | `prompt` restait obligatoire dans la SIGNATURE alors que le corps l'acceptait vide (07/11) |
   | `install_model` | modèle distant (`ilaas:…`) | « se téléchargera au premier usage » était faux : servi par son fournisseur, rien à télécharger (`model_selector.is_cloud`) |

   Laissés tels quels, parce que l'erreur dit déjà la voie et que le modèle l'a suivie au coup
   suivant : `ask_claude_code(write=true)` (renvoi vers `dev_claude_code`), `remember_fact` (les
   valeurs de `kind`), un `args` écrit en `clé=valeur` (l'exemple d'objet), une valeur de rôle
   au-delà de 500 caractères (la longueur dite). `install_model` sur une clé inconnue ou un
   manifeste illisible : refus justes. Les deux lignes « réseau » ne relèvent pas de l'assistant.
   ⏳ Rejouer le relevé sur les jours qui suivent la relance des services
   (`manage.py tool_usage --days N`) : il dit si l'échec a disparu.

⏳ Restes relevés dans ce fil, non traités : la parité des PROCESS (chaque process déclaré lançable sans argument
étranger) ; les 152 routes triées au point 6 (étendre 6 outils, en écrire, décider du Lab et de
ce qui est propre à l'écran) ; la ligne « outils » de la fiche d'app et un registre des outils ; une
vidéo de l'échange par l'assistant.

### Relevé du 2026-12-25 — un concile vu de l'utilisateur (discussion n° 52)

Demande de Fabien, sur un fil réel d'un compte de WAMA : *« améliorer le comportement de l'assistant
à partir des défauts relevés dans cette conversation […] plus agile, explique mieux ce qu'il fait
plutôt que de rester muet, guide mieux et puisse renvoyer un document de sortie »*. Le fil est lu
dans ses ÉTAPES (`/diagnostic-assistant` : outils appelés, verdicts, durées) — son contenu est une
affaire privée, rien n'en est recopié ici. Ce que la trace mesure : neuf vagues de sous-agents
(`delegate`) de 430 à 820 s, plusieurs en même temps, sans un signe à l'écran ; le lot du concile
de ce compte tenait en un couloir distant, un arbitre distant réservé et un modèle local à charger
sur une carte occupée, dont chaque tâche se perdait après environ 180 s.

| défaut mesuré | cause | ce qui change | garde |
|---|---|---|---|
| rien à l'écran pendant une vague (jusqu'à 14 min) | le flux ne portait que les étapes FINIES et les fragments de réponse | le tour DIT ce qu'il fait (`assistant_engine._turn_voice`) : l'outil qui part, le concile réuni et ses modèles, chaque avis reçu ou en échec avec sa durée, l'arbitre. Deux lecteurs d'une même phrase : l'événement `progress` du flux (la page l'écrit à la place du mot d'attente, `showProgress`) et la marque du tour (`conversation_store.note_running`), relue par une page rechargée (`doing`, « depuis 4 min — Avis 3/5 reçu ») | `tests_delegation` (le tour parle, un sous-agent se tait), `tests_assistant_stream`, `tests_assistant_voice_js` ; geste navigateur `common.discussions_page` |
| un message envoyé pendant la réponse relançait la même demande à côté | le second tour effaçait la marque du premier, puis l'emportait à sa fin : plus rien ne disait que la première réponse arrivait, elle ne se montrait qu'au rechargement | les tours d'une discussion se RANGENT (`turn_running` : une marque par tour, chacun retire la sienne) ; le tour suivant le SAIT dès son ouverture (`_EARLIER_TURN_NOTE`) ; une seconde vague ne part pas tant qu'une première court dans la discussion, et reçoit son état (`_WAVE_ALREADY_RUNNING`) ; la réponse dit qu'un tour d'avant court encore (`running`) et la page le SUIT jusqu'à sa réponse (`followRunning` — seul le dernier message envoyé suit) | `tests_assistant_surfaces` (marques par tour, note d'ouverture, `running` de la réponse), `tests_delegation` (seconde vague), V8 du chat |
| des avis perdus à chaque vague | un couloir dont le modèle ne répond pas recevait quand même ses tâches suivantes | un couloir MUET n'est interrogé qu'une fois (`_LANE_SILENT`) ; sa tâche va à un modèle neuf, sinon à un couloir distant de la vague qui répond encore — et le résultat DIT quand tous les avis viennent d'un seul modèle (`one_model`) | `tests_delegation` (couloir muet, reprise) |
| « Claude en arbitre » jamais obtenu | (1) la clé nommée n'était jamais exacte, et le refus ne se lisait qu'APRÈS la vague ; (2) `claude.exe: Invalid argument` — l'invite, passée en ARGUMENT de commande, dépassait ce que la ligne de commande accepte ; (3) seule la dernière erreur d'arbitre était gardée | (1) un arbitre nommé refusé arrête la vague AVANT son départ, une fois par tour, avec le motif et les clés proches ouvertes au compte (`_DECIDER_REFUSED_FIRST`, `_named_like`) ; (2) une invite de plus de 20 000 caractères part par l'entrée standard (`claude_code.prepare(by_stdin=True)`, `PROMPT_ARG_CHARS`) ; (3) chaque arbitre essayé garde son erreur (`errors`, `replaced_errors`) | `tests_delegation`, `tests_claude_subscription` |
| quatre appels rendus « `task` est requis » | arguments arrivés sous une enveloppe répétée (`{"args": …}`) ou illisibles (`_raw`) | l'enveloppe se déplie, le JSON relisible se relit, sinon le refus le DIT (`_readable_args`, `_UNREADABLE_ARGS`) ; une tâche vide est refusée avant tout tirage | `tests_delegation` |
| les rapports « perdus » au tour suivant, donc le concile relancé | un résultat passé est coupé à 600 caractères dans l'historique servi, d'un « … » nu | la coupe d'une vague dit sa taille et la voie (`_HISTORY_WAVE_CUT` : `make_document(source='reports')`) — les autres outils gardent la coupe brute, décision inchangée | `tests_tool_result_budget` |
| aucun moyen de rendre un texte long, ni un fichier | pas d'outil | **`make_document`** : un FICHIER dans les fichiers du compte (`filemanager`), en Markdown, texte, PDF ou Word (`document_export.render_text_document`, le rendu de tout texte que WAMA assemble) — le texte que le modèle écrit, ou une SOURCE recopiée (mot pour mot en Markdown ; les formats nus en retirent les marques) : les rapports entiers de la dernière vague (`reports`, du tour en cours — `tool_trace.during_turn` — ou du fil), sa dernière réponse (`last_answer`), une discussion entière (`discussion`). Le chat montre le lien, la passerelle le joint (`output_url`, `gateway.core._produced_files`). Écriture DIRECTE (un fichier privé de plus, que le compte supprime) | `tests_assistant_surfaces.DiscussionsTest`, `tests_downloads`, `tests_tool_effects` |

**L'export d'une discussion entière** (même demande) vit avec la famille des discussions :
`ROADMAP §19.5`.

Chaque garde est prouvée par sa contre-épreuve (29 mutations en mémoire, toutes rouges ; trois
gardes d'abord aveugles — un sous-agent qui écrit sur la marque du tour, le refus d'un document
vide, le suivi d'un tour dit par la seule réponse du serveur — renforcées puis rejouées). En
route, deux tests de `tests_claude_subscription` allégés : la porte de confidentialité y tournait
EN PROCESS sous un `subprocess.run` remplacé pour tout le processus — un rouge qui préexistait
(le délai lu était celui de la détection) et plusieurs minutes par test.

**Revérification à neuf du même jour** (deux relecteurs sans le raisonnement de la session, sur
`5d419502f` ; chaque écart confronté au code avant d'être corrigé) :

| écart confirmé | ce qui change | garde |
|---|---|---|
| un tour tué sans sa fin (serveur relancé en pleine réponse) laissait sa marque, que chaque tour suivant de la discussion PROLONGEAIT : « un tour d'avant court encore » à chaque message, discussion impossible à supprimer | une marque n'est crue que tant que SON tour donne signe de vie (`conversation_store._stored` : l'entrée du tour, posée à son départ, prolongée par ses seuls `note_running`, retirée à sa fin) ; un seul écrivain à la fois sur la liste (`_one_writer`) | `tests_assistant_surfaces` (tour mort non cru, liste nettoyée ; contre-cas : signe vivant cru) |
| la marque d'un tour n'était posée que par les deux vues web : Discord et l'API (fil tenu côté serveur) ne savaient pas qu'un tour courait, la même vague y repartait | le MOTEUR la pose, pour toute surface qui ouvre un tour (`assistant_engine._marked_running` sur `conversation_turn` — web, passerelle, API ; le MCP n'ouvre pas de tour, il appelle des outils) ; les vues web n'en posent plus | `tests_assistant_surfaces` (discord, api, web) |
| la note d'ouverture citait aussi un tour qui ne faisait qu'écrire sa réponse — celui que le nouveau message venait d'interrompre | seul un tour qui FAIT quelque chose (`doing`) est dit au suivant | `tests_assistant_surfaces` |
| une vague trop longue pour le tour disait « rappelle l'outil avec un filtre » : le concile relancé | le résultat coupé d'une vague nomme le document (`_BOUNDED_WAVE_REST`) ; les autres outils gardent leur phrase | `tests_delegation` |
| un couloir qui rendait UN rapport vide était tenu pour muet, ses tâches suivantes lui étaient retirées | « sans rapport » se dit en donnée (`unanswered`) et n'écarte pas le couloir | `tests_delegation` |
| le motif d'un arbitre refusé vivait à côté de la porte commune, la liste des clés proches relisait le catalogue à sa façon, et la boucle reconnaissait le refus à sa PHRASE | le motif précis est celui de `check_chat_model` (réglages, API et `!modele` le lisent aussi) ; les clés proches viennent du lot lançable du compte (`development_models.launchable`) ; le refus porte une donnée (`DECIDER_RETRY`) | `tests_delegation` |
| un tour SUIVI à l'écran, abandonné par un nouvel envoi, ne revenait qu'au rechargement | il reste dû (`owed`) et rejoint l'écran à la fin du nouveau tour | V8 du chat |
| le lien du fichier rendu n'existait que si le modèle l'écrivait | le chat le montre sous l'étape de tout outil qui rend un `output_url` (`toolSteps`) ; la passerelle le joint déjà — gardé sur le résultat RÉEL de l'outil | V8 du chat, `tests_assistant_surfaces` |
| « recopié mot pour mot » était faux hors Markdown | dit tel que c'est : `md` garde le texte exactement ; texte, PDF et Word sont du texte nu (`strip_markdown` : titres, code et tableaux perdent leurs marques, jamais leurs mots) | `tests_assistant_surfaces` |
| dans un salon lu par d'autres, `make_document(source='discussion', discussion_id=…)` y joignait une AUTRE discussion du compte | refusé (`_SHARED_PLACE`, la règle des outils des discussions) ; ce qui se dit dans le salon s'y rend | `tests_assistant_surfaces` |

Chaque garde rougit sur sa mutation (17 mutations en deux jeux, défaites une à une). ⚠ **Écrit,
pas joué en service** : ces corrections attendent une relance (web, workers, passerelle) ;
les gestes navigateur de la page des discussions et des cards nées se rejouent après elle.

**Seconde relecture à neuf, sur la correction elle-même** (`9a5c05950`, aucun bloquant) — ce
qu'elle a ramené et qui est corrigé : (1) UN seul avis rendu sur plusieurs demandés gardait
arbitre et vote, quand deux avis d'un même modèle les perdaient : la borne est celle du départ
(plus d'une tâche demandée), un avis seul n'est pas davantage un concile ; (2) un vote écarté
pour cette raison s'exportait « aucune voix » : la cause d'une décision se lit avant son mode
(`user_discussions.wave_sections`), et elle est dite au LECTEUR (`_ONE_MODEL_NO_DECISION`), pas
recopiée de la consigne adressée au modèle ; (3) retirer la marque d'un tour pouvait faire perdre
sa réponse quand le cache tombait pendant le tour : jamais une raison d'échouer, au départ comme
à la fin, et le journal le dit en avertissement ; (4) le verrou d'écriture des marques ne se
retire que par celui qui le tient (jeton) et une écriture sans lui se journalise — la règle de
`task_skeleton.change_launch` ; (5) une entrée sans lot posée en place prend le numéro de lot que
le serveur lui donne désormais. ⚖ **Deux lectures opposées, la plus sûre retenue** : la première
relecture demandait UNE liste des formats de texte (`TEXT_JOINS` et `TEXT_DOCUMENT_FORMATS`
portent les mêmes quatre valeurs), la seconde les sépare — l'une dit ce que le rendu d'un
document sait écrire, l'autre ce qu'un lot sait réunir, et un format de plus au rendu serait
devenu un format de réunion rendu faux. Elles restent deux déclarations, la raison écrite à côté
de `export_formats.TEXT_JOINS`. Six mutations de plus, toutes rouges ; cette correction-ci
n'a pas été relue à neuf (la chaîne s'arrête ici : trois relectures, la dernière sans bloquant).

**Joué en service le 2026-12-26, après la relance** (supervision : neuf services, aucun en retard
sur le dépôt) : `composer.family_gestures` et `transcriber.family_gestures` verts ;
`common.discussions_page` 13/13 après correction de SON geste d'export — la première correction
comparait le NOMBRE de liens au nombre de formats déclarés, or le bouton principal porte lui
aussi un format (un lien de plus) : le geste compare désormais les formats offerts aux formats
déclarés, par leurs valeurs. Contre-épreuve : un format déclaré que la page n'offre pas → ce
geste seul rougit (12/13). Leçon gardée : une assertion de scénario écrite sans pouvoir être
jouée (carte graphique prise) a été commitée fausse — « écrit, pas joué » vaut aussi pour elle.

⚠ **Limites, dites** *(état du 2026-12-26 au matin — les points (1), (3), (5) et (6) sont soldés
par le bloc « Trois décisions prises » qui suit ; (2) et (4) restent)* : (1) ce que le tour dit faire ne s'AFFICHE qu'aux surfaces qui écoutent le
flux — le web ; la marque du tour, elle, est posée sur toute surface, donc un second message y
sait qu'un tour court et une seconde vague n'y part plus, mais la passerelle (Discord) ne montre
toujours que « écrit… » pendant un tour ; (2) les étapes des SOUS-AGENTS ne sont toujours pas à
l'écran (§7.4 étape 4) — seule la vague dit où elle en est ; (3) des avis venus d'UN seul modèle
(reprise d'un couloir muet par le seul couloir qui répond) ne sont pas un concile : ils sont
gardés et dits (`one_model`), sans relectures croisées, ni arbitre, ni vote — la règle du
2026-12-07 appliquée à ce que la vague a RENDU, pas seulement à son départ ; (4) les formats nus
(texte, PDF, Word) d'un document perdent la mise en forme Markdown — un tableau y devient des
lignes ; le Converter, lui, la rend ; (5) relevés non corrigés : un appel aux arguments illisibles
n'a pas de borne de reprises dans le tour (`_UNREADABLE_ARGS`) ; deux tours partis au même instant
peuvent chacun lire « aucune vague en cours » avant que l'autre pose la sienne ; un rôle lancé
détaché par la surface de développement ne porte pas de marque de tour ; l'export d'une
discussion n'a pas de borne de taille ; `read_discussion` ne regarde pas si le lieu est partagé
(plus ancien que `make_document`, même question) ; (6) relevés de la seconde relecture, non
corrigés : la marque d'un tour est rangée par LIEU (surface, fil) quand l'accord en attente l'est
par fil — un fil du web repris en message privé a deux clés, un tour de l'un n'est pas vu de
l'autre (seul `answering` parcourt les surfaces) ; `doing` n'est pas vidé après un outil : un tour
qui a joué un outil puis écrit sa réponse reste annoncé au suivant ; un tour vivant mais muet plus
d'un quart d'heure perd sa marque si un autre tour réécrit la liste entre-temps (son signe
revient à sa phrase suivante, pas sa marque) ; la porte d'un modèle (`check_chat_model`) admet
plus que la liste des clés proches (`development_models.launchable` : visible du compte, non
proposé, installé) ; le chat lit `output_url` au premier niveau du résultat, la passerelle six
clés en profondeur (`gateway.core._OUTPUT_KEYS`) ; un tour dû (`owed`) n'est pas oublié au
changement de discussion ; une entrée sans lot dont le compte dérivé retombe à zéro ne lève pas
sa marque « une fois » ; et le verrou d'écriture d'une entrée de cache existe en DEUX copies de
même règle (`task_skeleton.change_launch`, `conversation_store._one_writer`) — une brique commune
à extraire (`/brique`), pas faite ici : elle touche la mémoire de lancement de l'ordonnanceur.

**Trois décisions prises par Fabien le 2026-12-26 (« Ok pour tes trois avis »), et les relevés
(5) et (6) soldés un par un** — 🔄 les deux gestes navigateur de ce bloc sont écrits, pas encore
joués sur une page servie :

- **(d) Des avis d'un seul modèle : l'arbitre CHOISI conclut quand même.** Quand la vague n'a
  rendu les avis que d'un modèle et que l'arbitre a été choisi par l'utilisateur (nommé dans la
  demande, ou réglage `council_decider`) et qu'il est d'un AUTRE modèle, il conclut — seul : ni
  relectures croisées (elles ne confronteraient qu'un modèle à lui-même), ni arbitre tiré à sa
  place s'il échoue. La conclusion le dit (`_ONE_MODEL_ARBITER`, `_ONE_MODEL_DECIDED`), et l'export
  d'une discussion le rappelle en tête de la conclusion (`user_discussions.wave_sections`). Sans
  arbitre choisi, ou si l'arbitre est le modèle des avis : inchangé, la conclusion revient au tour.
  S'il échoue ou n'a pas de couloir, rien ne dit qu'il a conclu (`_ONE_MODEL_ARBITER_FAILED` au
  modèle du tour, `_ONE_MODEL_UNDECIDED` au lecteur, au-dessus de « Sans conclusion »).
- **(e) Discord : un message d'étape, mis à jour sur place.** Pendant un tour, la passerelle
  relit toutes les 2,5 s ce que le tour dit faire — la phrase de sa MARQUE
  (`gateway.core.turn_progress`), celle que le web affiche, sans second écouteur — et tient UN
  message : posté à la première phrase, édité quand elle change, retiré quand la réponse est
  postée (`discord_bot._await_turn`, `_drop_step`). Seules les marques posées sur CE canal sont
  lues ; une édition qui échoue se journalise et ne coûte jamais la réponse.
- **(f) `read_discussion` refuse dans un lieu partagé**, avant de chercher la discussion : le
  refus ne dit pas non plus si elle existe (la règle de `make_document` et des outils voisins).
- **Arguments illisibles** : deux appels illisibles DE SUITE et le tour conclut par une réponse
  (`UNREADABLE_CALLS_MAX`, `_UNREADABLE_STOP_PROMPT`), qui dit ce qui a été refusé ; un appel
  lisible entre deux remet le compte à zéro.
- **Deux tours au même instant** : « aucune autre vague » se lit et la sienne se marque en UN
  geste, sous le verrou des marques (`conversation_store.claim_wave`, que le moteur emprunte).
- **Un rôle de développement lancé détaché : reclassé, ce n'était pas un écart.** Ce n'est pas un
  tour mais une TÂCHE (`dev_tools.start_job` : fiche, processus, code de sortie, journal), le tour
  qui la lance porte sa marque, et sa fin est écrite au fil (`dev_tools.notify_finished_jobs`).
- **Export d'une discussion** : mis en page (PDF, Word), un texte de plus de 2 000 000 caractères
  est refusé, la raison dite (`document_export.LAID_OUT_CHARS` ; 413 pour la page, une erreur
  lisible pour `make_document`) ; texte et Markdown se rendent toujours entiers. Mesuré sur la
  base réelle : la plus longue discussion fait 598 454 caractères (PDF 6,9 s, Word 1,0 s) ; dix
  fois plus : 54 s et 8,8 s, moins d'une demi-seconde en texte.
- **La marque d'un tour est rangée au FIL** (`_running_key` par `conversation_store.identity`) :
  un fil du web repris ailleurs par son numéro n'a plus deux clés. **Après un outil, le tour dit
  « Je lis le résultat de … »** au lieu de rester annoncé sur l'outil déjà joué. **Un tour vivant
  mais muet garde sa marque** quand un autre réécrit la liste (`_alive`, la preuve par le
  processus) ; elle se montre de nouveau à sa phrase suivante.
- **La porte d'un modèle est la liste** : `check_chat_model` admet ce que
  `development_models.launchable` tient, dans la catégorie que le schéma de l'assistant déclare
  (`CHAT_MODEL_TYPE`, confrontée à `catalog_domain('assistant')` par la garde). Mesuré avant : sur
  605 lignes disponibles, 162 d'une AUTRE catégorie passaient la porte sans figurer dans la liste
  (vision 73, voix 29, diffusion 17, musique 16, agrandissement 10, OCR 7, plongement 4, texte 3,
  lèvres 2, image-texte 1) ; aucun modèle de conversation n'était hors liste, et aucun réglage
  enregistré n'est refusé par la règle unique.
- **Fichiers rendus : UNE déclaration** (`tool_trace.OUTPUT_KEYS` / `output_urls`) — l'étape porte
  ses `files`, l'échange du web les lit, la passerelle y prend ses pièces jointes
  (`gateway.core._OUTPUT_KEYS` retiré).
- **Un tour dû est oublié au changement de discussion** (`takeThread` — le correctif est parti dans
  le commit `45f4adaba` d'une session sœur, qui éditait la même fonction ; ce bloc n'en ajoute que la
  garde), **une entrée sans lot dont
  le compte dérivé retombe à zéro lève sa marque « une fois »** (`queue-actions.js`), et **le
  verrou d'écriture d'une entrée de cache est une brique** (`common/utils/cache_entry.one_writer`),
  empruntée par la mémoire d'un lancement et par les marques — clés, attentes et durées inchangées.

Gardes : `tests_delegation`, `tests_assistant_surfaces`, `tests_assistant_job_progress`,
`tests_assistant_voice_js`, `tests_queue_delete_contract`, `tests_process_governance` et les tests
de la passerelle — chacune éprouvée par une mutation de la ligne qu'elle garde.

**Relecture à neuf de ce bloc (2026-12-26, un relecteur sans le contexte de la session)** — aucun
résultat faux, quatre points à corriger, tous confrontés au code :

- ✅ corrigés : l'arbitre choisi EN ÉCHEC était dit avoir conclu (deux phrases, dont celle du
  document exporté) ; la ligne d'une tâche de l'audio de l'enhancer n'avait aucun téléchargement
  (`download_links` composait `<clé>:download` — il lit désormais `download_address`, par surface,
  et la garde boucle sur toutes les familles suivies au lieu de n'en jouer qu'une) ; le lien de la
  ligne ouvrait la file en haut de page (il emprunte `WamaQueue.openCard`) ; la phrase de la borne
  des arguments illisibles écrivait « Deux » à côté de sa constante ; la contre-épreuve du geste
  `common.preview_chat_job` ne disait pas quand sa règle n'est plus dans la brique.
- **Porte et sélecteur ne lisent pas la même liste** — le sélecteur de l'assistant offre un modèle
  local non installé (« à télécharger », comme tout select de catalogue), la porte le refuse en
  disant de l'installer. Mesuré : 7 modèles de conversation locaux, 0 non installé — aucun cas
  aujourd'hui. ✅ Tranché et livré le 2026-12-26 : les deux disent la même chose, (g) ci-dessous.
- Limites qui restent, à ce bloc : (1) le drapeau de vague d'un tour muet plus longtemps que son
  signe (15 min) ne se voit plus de `claim_wave`, et la phrase suivante le repose à « pas de
  vague » — possible sur un arbitre très long, les avis étant bornés à 300 s ; (2) une marque dont
  le retrait final a échoué reste tant que son worker vit (`_alive`), puis se dit « relancé
  pendant cette réponse » si le tour n'a rien écrit au fil ; (3) Discord : deux messages de la même
  personne dans le même salon montrent la phrase du DERNIER tour, la fin d'une vague sans
  sous-agent laisse « Je tire… » jusqu'à la phrase suivante, et en message privé un tour qui change
  de discussion n'est plus suivi ; (4) dans l'échange du web, une question de statut montre le
  fichier du job le plus récent (la descente « premier élément d'une liste », celle de la
  passerelle), sans dédoublonnage entre étapes, et un résultat en erreur ne rend plus ses
  sorties ; (5) quand l'arbitre conclut seul, `decision.mode` garde `review` alors qu'aucune
  relecture n'a tourné ; (6) « un autre modèle » se compare par CLÉ — le même modèle servi par une
  autre source passe pour un autre ; (7) le débordement de la poignée de Comparer n'est mesuré que
  dans la visionneuse (`knob_out`), sans contre-épreuve navigateur ; (8) l'effet de
  `autocomplete="new-password"` sur le remplissage de la recherche d'Exploitation n'est pas
  prouvable par un geste (un navigateur de test n'a pas de gestionnaire de mots de passe).

Tranchés par Fabien le 2026-12-26 (suite) : (g) ✅ `decision:assistant-modele-local-absent` — un modèle NON
installé reste choisissable, dans l'assistant ET dans les apps ; au choix, WAMA propose
explicitement de l'installer (la modale du model manager) ou d'en prendre un autre, et le modèle
précédent sert pendant l'installation et si elle échoue. Livré le jour même, mécanisme
`model_install_question` — détail : `PROSPECTION_PIPELINE`, « Le geste au moment du CHOIX ». Derrière
les menus de l'assistant aucune tâche n'attend : `Param.options_install_first` ; sans modale
(`!modele` sur Discord, l'API), la porte dit les deux mêmes sorties en une phrase
(`assistant_engine.not_installed_reason`), et l'outil `get_install_options` répond aussi pour un modèle
du catalogue. (a) ✅ `decision:assistant-message-pendant-un-tour` — gardé tel quel : un message envoyé
pendant qu'un tour court part en parallèle, sait que le premier court, et la page suit les deux ; des
améliorations se chercheront plus tard, à l'usage. *(d), (e) et (f) sont tranchés : bloc ci-dessus.*

Tranchés par Fabien le 2026-12-26 : (b) ✅ `decision:assistant-seconde-vague` — gardé tel quel, une seule
vague de sous-agents à la fois par discussion (deux en parallèle chargeraient WAMA) ;
(c) ✅ `decision:assistant-accord-document` — `make_document` reste direct : un document demandé n'attend pas
d'accord, et le fichier déposé dans l'espace du compte n'en remplace aucun.

✅ **Relecture à neuf de quatre commits de l'échange (2026-12-26, après-midi)** — corrigés : deux tours
dans une même discussion mêlaient à l'écran le texte de l'un à la question de l'autre (l'entrée
`running` dit désormais LEQUEL court, `turn`, et la page relit le fil quand il change) ; un tour fini
pendant la lecture de la discussion n'y figurait ni en cours ni écrit, et la page cessait de le suivre
(le tour en cours se lit AVANT le fil) ; un concile dont le budget du tour n'avait gardé qu'UN avis
sur plusieurs demandés se concluait sans le dire (la borne est ce qui a été demandé). Limites
restantes : un serveur relancé en pleine réponse rend la question et la note, pas le texte déjà lu
(encore en cache quinze minutes) ; `keep_shown` réécrit toutes les étapes, résultats entiers, jusqu'à
deux fois par seconde ; « Effacer » pendant une réponse laisse son texte en cache, hors d'atteinte ;
la ligne d'un LOT ouvre encore sa file en haut de page, quand celle d'un élément mène à sa card ; le
retrait d'un verrou de cache lit puis efface en deux temps.

**Essai de Fabien sur Discord (2026-12-26, fil n° 43)** — discuter des idées neuves, les faire relire par un
concile et par Claude Code à la fois. Ce qui a tenu : la doc réellement lue avant de proposer, rien d'écrit
sans accord, les deux avis rendus sans s'influencer. Ce que l'essai a montré :
- ✅ le rapport de Claude Code coupé partout (`WAMA_LLM`, point 7 « Rapport de Claude Code coupé en silence ») ;
- 🔄 *« je vous ferai la confrontation des deux avis »* : une promesse que rien ne pouvait tenir, la fin d'une
  tâche publiant son rapport sans rappeler le modèle. Le résultat d'un lancement le lui dit désormais
  (`dev_tools.JOB_STARTED_NOTICE`) : inviter l'utilisateur à le demander — pas encore vu en service ;
- ⏳ `decision:assistant-suite-d-une-tache` faut-il qu'une fin de tâche RAPPELLE le modèle quand l'utilisateur a
  demandé une suite (« confronte », « puis résume ») ? Un tour de plus sans personne devant, à borner : une
  seule fois, lecture seule, et seulement si la suite a été demandée ;
- les deux relectures : le concile (653 s) a validé les quatre emplacements et nuancé trois formulations ;
  Claude Code, qui a ouvert le code, a corrigé deux emplacements et trois prémisses (une modale d'accueil
  existe déjà, l'accueil est déjà public, l'app publiée n'est pas la page Direct). L'accord entre avis n'est
  pas une mesure.

✅ **Une discussion rouverte pendant une réponse remontre ce qui était déjà écrit (2026-12-26)** : le
détail vit dans `WAMA_LLM`, « Le texte survit aussi à un changement de page ».

## 10. Journal

| date | ce qui a été fait |
|---|---|
| **2026-12-26** (soir) | **Un rapport entier dans le fil** (§9, « Essai de Fabien sur Discord ») : la notification le porte, la cloche et les canaux le bornent en disant où lire la suite ; l'assistant ne promet plus une suite que rien ne déclenche. |
| **2026-12-26** (après-midi) | **Une réponse mise en forme, un échec dépassé** : le chat et la page « Lire » d'une discussion rendent tableaux, titres, listes, citations et code (`WAMA_LLM`, « La réponse mise en forme ») ; l'état des lieux distingue les échecs ouverts de ceux qu'une réussite a dépassés (§9, « Premier essai dans la page »). |
| **2026-12-26** (après-midi) | **Un modèle non installé : la question au moment du choix** (§9, (g) et (a) tranchés) ; les réglages de l'assistant au volet de l'accueil ne s'enregistrent plus qu'au GESTE — le remplissage des menus les envoyait quatre fois au chargement, avec des valeurs pas encore posées. |
| **2026-12-26** | **Trois décisions et les relevés soldés** (§9, « Trois décisions prises ») : l'arbitre choisi conclut quand un seul modèle a rendu les avis ; Discord tient un message d'étape mis à jour sur place ; `read_discussion` refuse dans un lieu partagé ; porte d'un modèle = liste (mesurée), marque d'un tour rangée au fil, vague prise en un geste, bornes des arguments illisibles et de l'export, fichiers rendus lus d'une déclaration, verrou d'une entrée de cache en brique commune ; la ligne d'une tâche dans l'échange mène à sa card et offre ses téléchargements (`ROUTE`, l'échange de l'assistant). |
| **2026-12-25** | **Un concile vu de l'utilisateur** (§9, « Relevé du 2026-12-25 ») : sept défauts lus dans les étapes d'un fil réel et corrigés — le tour dit ce qu'il fait (événement `progress`, marque du tour), les tours d'une discussion se rangent et la seconde vague ne part pas, un couloir muet n'est interrogé qu'une fois, l'arbitre nommé est refusé avant la vague, l'invite longue de Claude Code part par l'entrée standard, les arguments illisibles se disent, et l'outil `make_document` rend un fichier (texte du modèle, rapports entiers d'une vague, dernière réponse, discussion). Revérifié à neuf le soir : dix écarts confirmés et corrigés (marque d'un tour mort, marque posée par le moteur sur toute surface, avis d'un seul modèle sans arbitre, lien du fichier dans le chat, discussion privée dans un salon partagé…). |
| **2026-12-16** (soir) | **Chantier API regroupé ici** (§9, « Chantier API ») : principe, état mesuré (240 outils, 97 adresses sans outil, 15 de coulisse), décisions, reste par famille, reprise ; les points 5 à 8 du bloc « fil web n° 46 » de `WAMA_LLM` déplacés mot pour mot. Le même jour : le remontage des dossiers connectés passe par `dev_run_operation`, les adresses de coulisse sortent du compte, `api_remount_shares` et `api_search` retirées (R302, R306). |
| **2026-12-16** | **S, revérifié à neuf** : l'élément que l'adresse désigne se lit sur la surface de détail de son DOMAINE, clé entière ou UUID (`navigation._element_at`, `app_modes.domain_surface`) — l'assistant ne propose `get_item_detail` que sur une surface que le registre de détail connaît ; les présentations n'ont plus qu'UNE déclaration (`reports.PRESENTATIONS` : gabarit et forme ; `views.PDF_PAGES` et les routes pdf en dérivent), une page publiée sans route sort du menu au lieu de faire tomber l'accueil (`f6f01d076`). |
| **2026-12-15** | **S complété** (§9, ligne S) : l'assistant connaît et ouvre les présentations, rapports et archives de l'accueil (menu généré de leur déclaration), les deux pages d'administration hors menu, et sait quel élément l'adresse désigne. |
| **2026-12-04** | **L'accord vu en service, puis relu à neuf** (§9, chantier 2 : constats et corrections) ; « Mon RAG » ouverte à tout compte, `sync_model_catalog` sans accord (Fabien) ; **plusieurs fils de discussion, repris partout** : étudié et proposé, rien de construit (`ROADMAP §19.5`, quatre questions à Fabien) |
| **2026-12-03** | **L'accord de l'utilisateur refondu** (§9, chantier 2) après relecture à neuf et lecture des premiers usages réels : une seule porte (`pending_actions.gate`), l'abonnement Claude compris, un « oui » qui couvre tout ce qui est montré et rien d'autre, et le modèle qui continue ensuite. `dev_git` n'écrit plus l'index et écarte les fichiers refusés de tout diff. Les propositions de souvenirs (E2) n'avaient RIEN produit en deux jours : réparées (`WAMA_MEMORY §6`). |
| **2026-12-01** (soir) | **Chantier 2 livré — l'accord de l'utilisateur** : les destructions et les écritures durables attendent son « oui » (boucle, magasin en cache, boutons du web, réponse sur un canal). Et `dev_git`, la lecture de git (commit `127f5abb3`) ; l'accès d'un administrateur aux souvenirs par `dev_db_query` gardé et consigné. |
| **2026-12-01** (après-midi) | **Les trous comblés** (§9, « Comblés le 2026-12-01 ») : T1/D2 composer un pipeline, T2 les 7 gestes du menu de la card, T3 les lectures de développement d'un sous-agent, T4 les erreurs du navigateur, T5 le genre d'un souvenir et la section d'une doc par son numéro. Et la file d'un administrateur ne montre plus le souvenir privé d'autrui (`WAMA_MEMORY §6`). |
| **2026-12-01** | **Skills alignés et relecteur neuf** (décisions de Fabien du 29/11 au 01/12, `§7.5`) : le registre `skills` porte les cinq familles ; l'assistant d'un développeur liste et lit tout skill par son nom (`dev_read_skill`) ; Claude Code délégué atteint les skills en lecture seule (mesuré) ; `/reverif §0 bis`, un relecteur au contexte neuf. Plan du 18/11 : D2 et E2 décidés, C2 attend, B2 garde ses deux mesures (Fabien : peut-être un skill des outils, mesuré au rejeu). |
| **2026-11-28** | **Plan du 18/11, quatre lignes avancées** : **E1** livré (`af808f8ee` — le propriétaire valide son souvenir privé, règle `memory/store.review_queue`), **S** livré (`bb51b6fba` — le tour reçoit la page de l'utilisateur, résolue par `navigation.page_at`, en queue de prompt, sans rien restreindre), **C1** livré (`fb6f49511` — l'avis d'échec jugé par appel ; remesuré : les 3 tours visés, rien d'autre ne bouge), **B2** mesuré une première fois (recherche lexicale sur le message : 61 % des tours avec une base de 20 outils, loin des 95 % — rien de construit). Et **Superpowers** (obra) lu et confronté à nos skills (`§7.5`, `f3e678e51`) : quatre manques nommés, la suite est une décision de Fabien. |
| **2026-11-18** | **Plan « l'assistant en agent »** (§9, « Plan du 2026-11-18 ») : l'auto-description fausse de l'assistant tracée jusqu'à la doc qu'il lit ; mon premier plan revérifié contre le code (cinq propositions recréaient l'existant : contrôle d'échec, critique outillée, verbe de plan et ses états, rappel de mémoire, routage par app courante) ; concile `review` sur le plan amendé, ses affirmations confrontées au code (une fausse, retirée ; un trou d'échec partiel mesuré, 3 tours sur 332). Ordre : A → D1 → B0 → C1, décisions B1 / E1 / S, puis B2, D2, C2, E2. **Livrés le jour même** : A et D1 (`ec5b43bdc`, revérifiés : origine des surfaces lue par `app_identity`, schéma de l'outil lu au DOMAINE de sa surface, R243), B0 (`0b3295118` : une lecture des outils annoncés pour le tour, MCP et l'API v1). B1 retiré — pas une décision (Fabien : « l'admin a le droit à tout »). |
| **2026-10-29** | **Étape 1 du §7.4 livrée — le socle des sous-agents** : un sous-agent est un tour de LA boucle avec des bornes (outils permis, itérations, échéance, profondeur), défauts inchangés, lecture seule tenue par le moteur dès la profondeur 1. Usage visé par Fabien consigné au §7.4 (travaux menés ensemble, réflexion de recherche, bibliographie) avec son manque mesuré : aucune source savante parmi les outils. Puis le parallèle par serveur décidé (étape 2 bis), le `timeout` de gunicorn **mesuré** inoffensif en `gthread`, et les **étapes 2 et 3** livrées (le verbe `delegate`, l'interrupteur « Sous-agents ») — avec un trou de l'étape 1 fermé : un tour borné passait par l'abonnement, dont la boucle MCP ignore les bornes. Puis l'**étape 2 bis** : la vague parallèle, un couloir par serveur, mesurée sur Albert, ILaaS et le local. Puis l'**étape 4**, le council comme COMPOSITION (agents du registre de 1 à n, vote, décideur, ou relecture croisée puis décideur — le LLM Council de Karpathy, lu dans son code) ; REA et Ghidra évalués, rien d'installé ; la « limite temporelle » d'ILaaS mesurée : une requête muette coupée vers 165-175 s, un flux tient — les sous-agents appellent donc en flux. |
| **2026-10-28** | **Multi-agents ouvert par Fabien** (socle du council) — et le déclencheur « prompt système = poste de coût dominant » **mesuré atteint** le même jour (24 676 car. fixes, 90 outils, ~2/3 de chaque appel ; détail au §9). Cinq recherches lancées depuis l'assistant (Codex et OpenCode **lus dans leur code**, synthèse) consignées en **§7.4** — leurs journaux ne sont pas versionnés. **Chantier 1 livré** (`61e3e947`) : borne à 24 000 (et non 8 000, qui coupait les outils déjà bornés), bascule jugée après chaque résultat. Constats périmés corrigés : « 5 tours » (8 depuis le 05/10), ligne OpenCode de §3.1 (serveur HTTP, sous-agents, Plan n'est pas une lecture seule), `untrusted` retiré chez Codex. ⚠ *Les deux rapports de veille proposaient l'un une table d'approbation en base, l'autre Celery pour les sous-agents : le §9 avait déjà tranché le premier (cache, sans migration), et la mesure écarte le second (le parent attend, un seul GPU). Un rapport de veille se confronte à la route comme le reste.* |
| **2026-09-30** | **AnythingLLM évalué** (demande de Fabien) : rejeté comme composant et comme UI (`ROADMAP §16.2`), compatible comme client MCP de WAMA sans rien écrire ; une piste ajoutée à l'écart 3 (présélection d'outils). ⚠ Ma première réponse confondait le niveau `project` du RAG avec un « sac de documents » : `Project` est le **projet de recherche** inter-établissements (`common/models.py:353`), et le « sac » n'ajoutait rien au RAG par niveaux — corrigé avant consignation. |
| **2026-09-20** | **Deux constats de la veille CORRIGÉS par la mesure, tous deux relevés par Fabien.** ① *« l'assistant détruit sans approbation »* mélangeait deux questions : **ajouter une capacité** est **déjà fermé** (`install_model` gardé `model_manager`, `AppAccessPolicy.min_tier='developpeur'`, relevé en base — 4 apps sur 19 portent ce palier), seul **agir sur ses propres données** reste sans confirmation. La règle posée en échange : *le jour où on ouvre l'ajout de capacité à un utilisateur, il faut une approbation* — et ce qui garde aujourd'hui est **une ligne en base**, donc à un clic d'admin. ② L'écart « historique » était **déjà refermé** : les trois surfaces passent par `conversation_turn` et le `localStorage` est effacé — je l'avais écrit en citant la **table §A de `WAMA_LLM` (15/09)** au lieu d'ouvrir le code, ce que la doctrine interdit explicitement. ③ Précision de vocabulaire : **l'assistant est commun et inter-mondes**, `home.html` n'est qu'une surface. ④ Les codes `E1`/`D1` deviennent **Écart N / Décision N** (illisibles autrement). ⑤ Le §9, jugé *« vaporeux »*, devient **cinq chantiers explicites** (quoi / où / contrat / ce qui l'atteste / dépendances) + quatre questions avec leur déclencheur. ⚠ *Deuxième fois dans la même passe qu'une source datée me fait écrire un constat faux : une passe de veille doit ouvrir le code, même quand une doc récente semble répondre.* |
| **2026-09-19** | **Création.** Cartographie de 20+ produits (12 ouverts, 4 fermés, 5 frameworks, 4 standards) sur **14 axes** issus d'une taxonomie de 13 harnais lus dans leur code. État WAMA **mesuré ligne à ligne** le jour même (71 outils, 15 registres, 11 skills de prompt). **6 écarts réels** retenus (écart 1, écart 2, écart 3, écart 5, écart 6, écart 8-écart 10), **3 axes où WAMA est en avance**, **7 frontières voulues** consignées comme réponses. Hermes **déplacé mot pour mot** depuis `ROADMAP §16.7` ; **Cordis consigné pour la première fois** (décision du 2026-08-20 qui ne vivait qu'en mémoire d'agent). Deux affirmations externes reçues **corrigées par la mesure** : `wire_api` n'a plus qu'une valeur, et `sampling` MCP est **déprécié**. 6 décisions ouvertes (décision 1-décision 6). |
