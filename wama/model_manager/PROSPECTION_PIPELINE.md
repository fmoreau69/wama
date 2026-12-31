# Pipeline cible : prospection → installation → app, piloté par l'assistant IA

> Vision énoncée par Fabien (2026-07-17) : l'utilisateur exprime un BESOIN à l'assistant ;
> la chaîne va jusqu'au modèle installé dans la bonne app — ou jusqu'à la génération de
> l'app manquante. Ce document fige la cible, l'état des briques et l'ordre de réalisation.
>
> **Mise à jour : 2026-08-04** — confrontation au réel après l'arrivée de la couche manifestes
> (voir « Mise en conformité » plus bas). L'état des briques et l'ordre ont été révisés.
>
> ⚠ **Identifiants renommés le 2026-08-29** (dette de nommage, `AGENTS.md` §nommage) — les blocs
> datés d'août les citent sous leur ANCIEN nom, qu'on ne réécrit pas. Correspondance, chaque nom
> actuel vérifié au code le 2026-10-31 (`def <nom>`) :
>
> | ancien | actuel |
> |---|---|
> | `installer_candidat` | `model_installer.install_candidate` |
> | `_modele_remplace` / `modele_remplace` | `model_installer.replaced_model` |
> | `_juger` | `prospect_agents._judge` |
> | `ecrire_candidat` | `prospect_ollama.write_candidate` |
> | `_cle_de_rang` | `model_selector._rank_key` |
> | `_ligne_benchmark` | `prospect_agents._benchmark_line` |
> | `_modele_local_resolu` | `prospect_agents._resolved_local_model` |
> | `_choisir_variante` / `_mots` | `benchmark_sync._choose_variant` / `_words` |
> | `meilleurs_installes` | `AIModel.best_installed` |
> | `ollama_registry.digest_distant` / `_manifeste_brut` / `taille_go` | `remote_digest` / `_raw_manifest` / `size_gb` |
> | `update_checker.digests_locaux` | `local_digests` |
> | `_contexte_hf` | `prospect_agents._hf_context` |
> | `prospector.variantes_quantisees` / `_attacher_variantes_quantisees` | `quantized_variants` / `prospect_agents._attach_quantized_variants` |
> | `_MOTIFS_BRUIT` / `_MOTIFS_QUANT` | `prospector._NOISE_MARKERS` / `_QUANT_MARKERS` |
> | `options_installation` / `spec_pour_choix` | `prospector.install_options` / `spec_for_choice` |
> | `prospector.analyse_licence` | `analyze_license` |
> | `yolo_asset_gb` | `model_installer._yolo_asset_gb` |
>
> Depuis, d'autres déplacements sont dits à leur place (ex. `views._enqueue_after_prospect` →
> `prospector.enqueue_after_prospection`, 2026-10-10).

## Le pipeline en 6 étapes

```
[1] Besoin utilisateur (assistant IA)
      « il me faut un modèle qui segmente les véhicules de nuit »
[2] Prospection : trouver les candidats + récupérer leurs CAPACITÉS
      (HF API : pipeline_tag, library_name, tailles ; releases Ultralytics ; Ollama)
[3] Identifier la LIBRAIRIE d'exécution (transformers, ultralytics, diffusers…)
      → dépendances pip éventuelles
[4] MATCHING besoin ↔ app existante (capacités déclarées dans APP_CATALOG)
      ├─ app trouvée → [5]
      └─ pas d'app  → [6]
[5] INSTALLATION par descripteur : install_from_spec({kind, ref, category,
      pip_dependencies, …}) → bon dossier + catalogue AIModel + backend prêt
[6] GÉNÉRATION d'app : manifeste (capacités, modes, UI schéma-driven) →
      routines de génération/auto-instanciation d'applications
```

## État des briques (2026-07-17)

| Étape | État | Brique |
|---|---|---|
| 1 | ✅ | AI-Assistant + `tool_api.py` — **un SEUL fichier central `wama/tool_api.py`** (`TOOL_REGISTRY`, `/api/v1/tools/`), pas un par app. ~~zéro outil model_manager~~ **LIVRÉS** : lectures `list_ai_models` / `get_ai_model` (2026-09-03), puis les **deux gestes du bouton** le 2026-09-19 — `search_models` (= `seed_hf_search`, écrit des PROPOSITIONS) et `install_model` (= `request_install`, garde d'espace comprise), gardés `model_manager` dans `TOOL_APP_OVERRIDE` *(depuis le 2026-10-14 : gardés `registries` — `wama/tool_api.py:4232-4233` —, le geste réservé aux développeurs dans le corps, `_registry_management_refusal` → `can_manage_registries` ; corrigé le 2026-10-31)*. ⚠ `prepare_install_spec` **n'a pas à exister** (décision du 19/09) : le spec est celui du CANDIDAT (`spec_for_choice`) — un outil qui fabriquerait un spec rouvrirait l'entrée nue qu'on vient de fermer |
| 2 | 🟡 | `services/prospector.py` (HF API : `pipeline_tag`, librairie, downloads, **`--search`, métrique `model-index`, licence, URL** depuis 2026-08-05) + `prospect_agents.py` (évaluation LLM des candidats) — chaîne Ollama-first opérationnelle ; **moitié « HF vision » de l'extension livrée** (cf. §2 bis), reste le beat releases Ultralytics |
| 3 | ✅ | **SUBSUMÉ par la couche manifestes** (2026-08-02) : le kind `library` (SPEC §7.4-3) porte dépôt/licence/version/`install.pip`, extrait mécaniquement par `extract_library()` ; la « passe LLM » est le rôle wama-dev-ai « librarian » (§7.4-4, `run_librarian.py`). Reste à **brancher** sur la prospection, plus à écrire |
| 4 | ~~🟡~~ 🔄 | Capacités d'apps déclarées (`APP_CATALOG`, `app_registry`) ; ~~le matching besoin↔capacité est à écrire~~ *(corrigé le 2026-10-31)* matching par le rôle `integrator` (`wama-dev-ai/run_integrator.py` : app existante ou génération, contexte `APP_CATALOG`, sortie `PENDING_HUMAN_VALIDATION`) et `run_app_manifest.py --need` ; la fonction PURE de matching reste à écrire |
| 5 | ✅ | `install_from_spec()` (descripteur déclaratif, ce commit) + drivers `pull_ollama_model` / `pull_hf_model` / `pull_yolo_weights` / `pip_install_packages` + `register_after_install` |
| 6 | 🔄 | = chantier « manifests → génération LLM » DÉJÀ priorisé (voir **`WAMA_APP_GENERATION_ROUTE.md`** — `UI_MECHANISMS_CONSOLIDATION.md` est archivé dans `docs/construction/archive/` — et `WAMA_MANIFEST_SPEC.md`) — la vision s'y branche, ne pas dupliquer. Avancé depuis : 7 kinds, enveloppe `requires`, ingest, corpus |

## Garde-fous (non négociables)

- **Validation humaine** pour toute dépendance pip (`spec.human_validated` requis) et pour
  la génération d'app. L'assistant PRÉPARE le spec ; l'humain valide l'exécution.
- **Sources fermées** : noms/refs officiels (Ollama, HF repo id, poids YOLO officiels) —
  jamais d'URL arbitraire dans le spec.
- **Path d'abord** (règle AGENTS.md) : chaque driver installe dans l'arborescence dédiée
  (`model_locations` / `vision/yolo/<task>/`), jamais dans le cache HF global.

## Mise en conformité avec la couche manifestes (2026-08-04)

> Ce document a été écrit le 2026-07-17, **avant** la couche manifestes (7 kinds : `app`,
> `dataset`, `function`, `library`, `model`, `pipeline`, `project`). Confrontation au code :

- **Un candidat de prospection EST DÉJÀ un manifeste `model`.** `common/manifests/builtin/model.py`
  extrait `provenance.is_proposed / proposal_kind / confidence / update_complexity`. Il ne faut donc
  PAS inventer un format de candidat parallèle.
- **Le « spec attaché » n'a pas de domicile.** `model.body` expose `identity` / `resources` /
  `formats` / `capabilities` / `provenance` / `extra_info` — **aucun bloc `install`**, alors que
  `library.body.install.pip` existe ET est validé (`install.pip manquant` = erreur de validation).
  → ~~**Décision : le descripteur `install_from_spec` devient `model.body.install`**
  (`{'kind': 'ollama'|'hf'|'yolo', 'ref': …, 'category'/'family'/'allow_patterns'}`), symétrique de
  `library.body.install`. PAS dans `extra_info['prospect']['spec']` : ce serait un champ surchargé,
  invisible du validateur et du round-trip.~~
  ⚠ **Décision REMPLACÉE le 2026-08-27, jamais appliquée entre-temps** : le besoin (quels fichiers
  tirer) est couvert autrement — l'anatomie vit dans **`body.composition`** (validée par le kind,
  consommée par l'install via `patterns_from_composition`), et le spec d'install reste porté par le
  candidat (`prospector.py` écrit `extra_info['prospect']['spec']` — le chemin que la décision
  refusait est celui que le code a pris ; assumé, le validateur couvre désormais `composition`).
- **Le kind `model` est « store+verify only »** (pas de `project`, cf. `kinds.py`) : un candidat
  validé ne s'écrit pas en base par la couche manifeste — l'installation reste
  `api_prospect_install` → `request_install` → tâche Celery → `install_from_spec`. Le manifeste
  DÉCRIT, l'endpoint EXÉCUTE. ⭐ Et depuis le 2026-09-19, un manifeste `model` de scout ENTRE
  par la même porte que tout le reste : `prospector.seed_candidate_from_manifest` en fait un
  CANDIDAT (proposition visible et rejetable), que le bouton installe — les capacités jugées ne
  meurent plus dans `wama-dev-ai/outputs/`.
- **Trous ouverts par cette confrontation — TOUS REFERMÉS depuis** (relevé 2026-08-27) :
  (a) ~~pas de `manifests/models/`~~ → **92 manifestes de modèles** dans `manifests/models/` ;
  (b) ~~aucun rôle « scout modèles »~~ → `wama-dev-ai/run_scout.py` + `run_integrator.py` livrés
  le 27/08 (§rôles plus bas) ; (c) ~~`api_prospect_install` refuse le non-Ollama~~ → le
  non-Ollama s'installe (candidat porteur d'un spec HF → `install_from_spec`).
  ⚠ **L'entrée `{'spec': …}` de l'endpoint est RETIRÉE le 2026-09-19** (alignement des routes) :
  elle installait en SYNCHRONE, sans candidat et **sans garde d'espace** — mesuré sans aucun
  appelant. Une installation part désormais d'une CLÉ (candidat ou ligne de catalogue) et passe
  par `model_installer.request_install` ; `install_from_spec` reste le pilote INTERNE des deux
  tâches Celery.

## Décision — pas de sauvegarde des modèles Ollama (2026-08-04, Fabien)

**Les modèles Ollama ne sont PAS sauvegardés vers `\\vrlescot\SAVES`, et c'est délibéré.**

- La sauvegarde sert la **restauration** ; `ollama pull <nom>:<tag>` la fournit déjà, sans coût.
- La **reproductibilité scientifique** n'exige pas d'archiver les poids mais de savoir quel build
  a tourné : c'est déjà le cas — `AIModel.extra_info['ollama_id']` stocke le **préfixe du digest**
  (vérifié : catalogue `4eb23ef187e2` ↔ API `4eb23ef187e2c5462566…`).
- Coût évité : **91 Go** sur un NAS de labo, pour du contenu librement re-téléchargeable.
- Risque accepté et nommé : un retrait ou un ré-étiquetage amont rendrait un digest
  irrécupérable. Jugé faible devant le coût certain.

**Le lien symbolique `AI-models/models/llm/ollama` → `D:\.ollama\models` est CRÉÉ** (2026-08-04).
J'avais d'abord conclu à son abandon en ne le jugeant que sur l'axe backup — **c'était trop
étroit** (recadrage Fabien) : sa raison d'être est la **centralisation**, que tous les poids se
lisent au même endroit (inventaire, comptabilité disque, navigation), indépendamment de la
sauvegarde.

Et les deux décisions s'accordent au lieu de se contredire : **`Path.rglob()` ne suit pas les
liens de dossier** (mesuré sur Python 3.12.3 — `rglob('*')` retourne le lien, jamais son contenu),
donc le lien centralise **sans** entraîner les 91 Go dans `remote_backup`. C'est exactement le
comportement voulu ici.

Vérifié après création : lien lisible depuis Windows ET WSL2 (`blobs`, `manifests`), `AI-models/`
est gitignoré donc aucun impact git, et `full_sync()` reste à **129 modèles, 0 ajout, 0 entrée
parasite** — le magasin d'objets d'Ollama ne pollue pas le catalogue. À noter : les modèles Ollama
remontaient DÉJÀ dans le model_manager via l'**API HTTP** (`/api/tags`), pas par le disque ; le
lien apporte l'unification du stockage, pas une nouvelle voie de découverte.

L'emplacement réel est déclaré une fois par machine dans `.env` (`OLLAMA_MODELS_DIR`) — source de
vérité pour vérifier/recréer le lien. Le contrôle d'espace disque, lui, n'en dépend pas :
`AI-models` et `D:\.ollama` sont sur le **même volume**, un `SystemMonitor.get_disk_info()` suffit.

## État livré — session du 2026-08-04

Le symptôme d'entrée était « la prospection ne propose plus que 2 modèles, tous deux anciens ».
Il avait **trois causes distinctes**, toutes corrigées, plus deux chantiers ouverts par la suite.

| Brique | Rôle |
|---|---|
| `common/utils/ollama_host.py` | Adressage Ollama : passerelle WSL2 + contournement du proxy. Deux pièges qui produisaient un `ReadTimeout` — « Ollama ne répond pas » alors qu'il tournait — et **déclenchaient la purge** des candidats |
| `model_manager/services/ollama_registry.py` | Découverte déterministe : recherche par capacité, tags, **vérification d'existence au manifeste** avant toute proposition ; successeur de famille (`qwen3.5 → qwen3.6`) avec fenêtre de taille **symétrique** |
| `prospect_ollama.py` (réécrit) | Seed de 2 modèles codés en dur **supprimé** → rôles déclaratifs ; purge **conditionnée au succès** de chaque source |
| `model_installer.disk_space_guard` + `replaced_model` (ex-`views._garde_espace_disque` / `_modele_remplace`, déménagés le 18/08 et le **19/09** — la garde est partagée par le bouton ET l'outil de l'assistant) | Refus en 507 si le volume saturerait ; séquence désinstallation → installation avec **rattrapage** ; recalage de la ligne remplacée |
| `services/model_quality.py` + `AIModel.quality_index` | Sélection par **qualité** sous contrainte VRAM, au lieu de « le plus gros qui tient » |

**Mesures de bout en bout (2026-08-04, cette machine)** — `qwen3.5:35b-a3b` → `qwen3.6:35b`
installé via la vue réelle : 27 candidats prospectés contre 2, garde disque validé
(23,7 + 23,0 libérés − 22,3 = OK), disque 23,7 → 36,6 Go libres, carte candidate consommée,
et les tiers `meeting`/`image` routent désormais vers `qwen3.6:35b`.

**Ce que les tests ont trouvé et qui n'aurait pas été vu autrement :**
- une **ligne fantôme** — le modèle remplacé restait `is_downloaded=True` alors qu'Ollama ne
  l'avait plus, donc `select_model()` pouvait désigner un modèle inexistant ;
- une **régression possible en prospection** — le garde-fou de taille n'existait que vers le
  haut, donc un successeur bien plus petit pouvait s'afficher comme « mise à jour » ;
- `/api/tags` et `/api/show` **déclaraient déjà** capacités, paramètres exacts, contexte et
  ratio d'experts d'un MoE — rien de tout cela n'était lu, et un commentaire du code affirmait
  même à tort que la multimodalité y était inconnaissable.

**Reste faible** : la découverte par requête libre manque de pertinence (`megadolphin` classé
« traduction »). Les filtres par capacité sont fiables, pas les requêtes textuelles — c'est le
tri qu'une passe de notation ferait mieux qu'une regex.

## §2 bis — État livré, session du 2026-08-05 : qualité déclarée et recoupement multi-plateformes

**Le tri par téléchargements est de la POPULARITÉ, pas de la qualité.** La prospection ne rendait
que ça. Trois manques comblés, tous mesurés :

1. **Recherche par mots-clés** (`--search`). Sans elle, `object-detection` trié par téléchargements
   ne remonte que des détecteurs COCO génériques : les spécialisés cherchés (visage, plaque) sont
   trop loin dans le classement. Mesure : `--search "license plate"` → 10 détecteurs dédiés, dont
   `morsetechlab/yolov11-license-plate-detection` (65 k) ; sans le mot-clé, zéro.
   ⚠ `search` matche aussi le **nom d'organisation** — `--search face` remonte `facebook/*`.
   Resserrer sur `face-detection` ou `yolo-face`.
2. **Métrique déclarée** (`model-index` de la carte HF), ramenée par `expand=['cardData']` dans la
   **même** requête — pas de N+1. Mesure : `keremberke/yolov5m-license-plate` mAP@0.5 = 0,988 et sa
   variante `n` = 0,978, évaluées sur le **même** jeu donc comparables *entre elles*. Les autres
   candidats ne déclarent rien — l'absence de métrique n'est pas une mauvaise note.
   ⚠ Valeur **auto-déclarée**, non vérifiée, sur le split de l'auteur : le jeu et le drapeau
   `verified` sont affichés avec elle. **Ça trie des candidats à essayer, ça ne conclut pas.**
3. **Licence et URL** remontées. La licence n'est pas un détail : le candidat le plus téléchargé est
   en AGPL-3.0. Cadrage Fabien (2026-08-05) : *ouvert pour la recherche suffit, même si ce n'est pas
   explicitement open source* — donc non bloquant, mais à consigner pour l'audit de licences WAMA.

### Recouper plusieurs référentiels, ne pas s'aligner sur un seul

Sondés le 2026-08-05. **Aucun ne couvre le champ, et ils ne décrivent même pas la même chose** :

| Plateforme | Ce qu'elle expose | Sans clé |
|---|---|---|
| HuggingFace | **une** tâche par modèle (47 tags, `/api/tasks`) | ✅ |
| Ultralytics | une tâche par fichier de poids (`detect/segment/classify/pose/obb`) | ✅ |
| Ollama | un **ensemble** de capacités (`/api/show`) : `completion, vision, audio, tools, thinking, embedding` | ✅ |
| Roboflow | tâches vision, **plus fines** (`Instance` vs `Semantic Segmentation`) | ✅ (doc) |
| Civitai | axe **artefact** : `Checkpoint, LORA, TextualInversion, Upscaler` | ✅ |
| OpenRouter | **modalités** E/S : entrée `audio, file, image, text, video` — sortie `audio, image, text` | ✅ |
| ModelScope · Replicate | JSON invalide · 401 | ❌ |

`tools` et `thinking` (Ollama) n'ont **aucun équivalent** ailleurs, et ce sont eux qui disent si un
modèle peut servir l'assistant. Le recoupement fait apparaître **quatre axes distincts** — artefact,
tâche, capacités, modalités E/S — que `ModelType` écrasait en un seul champ. D'où `ModelTask`,
`ModelAbility`, `TASK_TO_PLATFORM_TAGS` (projection **à sens unique, plusieurs-vers-un**) et le
contrôle `check_model_taxonomy`. Voir `WAMA_MANIFEST_SPEC.md §7.1 bis`.

### Accès Roboflow (question tranchée)

**L'export des poids est disponible** pour la famille YOLO (YOLO26, YOLO11, YOLOv12, YOLOv9, YOLOv5,
YOLOv7, RF-DETR), avec exécution locale via **Roboflow Inference, auto-hébergeable**. Une clé API
suffit, l'application n'est pas requise — le plan gratuit restrictif n'est donc pas bloquant.
**Refusé** pour SAM3/SAM2, Florence 2, Qwen3-VL et la plupart des modèles de fondation. Les licences
**suivent les projets amont**.

### Ce qui reste en travers

- **Licences non renseignées** : HF limite les requêtes non authentifiées — 2 réponses sur 21 avant
  `HfHubHTTPError`, alors que les `hf_id` sont valides. Il faut un jeton ou un backoff.
- **70 modèles sans origine établie** (`platform_ref` vide) : ceux que leur app **découvre par scan
  disque** au lieu de les déclarer. `backfill_platform_refs` les laisse VIDES à dessein — les
  rattacher demande de vérifier le dépôt d'origine, pas de l'inférer d'un nom de fichier.
- **Le drapeau « déjà dans WAMA » ment tant que `hf_id` est vide** :
  `morsetechlab/yolov11-license-plate-detection` est annoncé « ★ NOUVEAU » alors qu'il est installé
  sous le nom `license-plate-finetune-v1{n,s,m,l,x}.onnx`.

---

## Ordre de réalisation recommandé

> *(État au 2026-10-31, d'après ce document et le code — la liste ci-dessous est celle d'août.)*
> 1-3 sont faits ou remplacés ; 5 est 🔄 (rôle `integrator`). Voir chaque point.

1. ✅ `install_from_spec` (fait — point d'entrée unique, endpoint `{'spec': …}`).
   *(L'entrée `{'spec': …}` de l'endpoint est RETIRÉE le 2026-09-19 — cf. « Mise en conformité »
   plus haut ; `install_from_spec` reste le pilote interne des tâches.)*
2. ~~`model.body.install` (bloc + validation, sur le patron de `library`) puis levée de la
   restriction Ollama-only de `api_prospect_install` : c'est ce qui débloque 3.~~ *(Décision
   REMPLACÉE le 2026-08-27 par `body.composition` ; la restriction Ollama-only est levée — cf. plus
   haut.)*
3. ~~`tool_api.py` du model_manager : exposer `search_models` (prospector), `model_catalog`
   (AIModel), `prepare_install_spec` (retourne le spec SANS exécuter), `install_model`
   (exécute un spec validé) à l'assistant.~~ ✅ *(2026-09-03 / 09-19 : `search_models`,
   `install_model` à l'outil de l'assistant — `wama/tool_api.py:4102-4103` ; `list_ai_models` tient
   lieu de `model_catalog` ; `prepare_install_spec` écarté — cf. l'étape 1 du tableau d'état.)*
4. Beat de prospection vision : candidats `is_proposed` avec `body.install` renseigné (Ultralytics
   releases + HF `pipeline_tag` vision), même UI « Proposés par IA » qu'Ollama. Remplace le stub
   jamais exécutable `AI-models/weekly_model_discovery.py` (à supprimer alors).
5. Matching besoin↔app (capacités APP_CATALOG) — fonction pure, testable. 🔄 *(le rôle
   `integrator` le fait par LLM sous validation humaine ; la fonction pure reste à écrire.)*
6. Génération d'app : rejoindre le chantier manifeste existant (P0).

## État livré — session du 2026-08-18 : install asynchrone + confiance LLM des `new` + journal applicatif

Déclencheur : première installation RÉELLE via l'UI (qwen3.8:latest, 18 Go) supervisée de bout
en bout. La chaîne a abouti, mais en révélant trois trous, tous comblés dans la foulée :

1. **Install asynchrone (tâche Celery + avancement pollable).** Le pull synchrone dans la requête
   dépassait le timeout du proxy Apache : le navigateur recevait une page HTML d'erreur
   (« Unexpected token '<' ») pendant que le worker gunicorn continuait en aveugle, et un re-clic
   ouvrait une requête CONCURRENTE. Désormais :
   - la séquence longue vit dans `model_installer.installer_candidat()` (corps unique :
     retrait de l'ancien si successeur → pull → rollback éventuel → re-sync → recalage →
     suppression du candidat) ; `_modele_remplace` a déménagé de `views.py` vers
     `model_installer.modele_remplace` (la tâche en a besoin autant que la garde) ;
   - `tasks.install_proposed_task` publie l'avancement (statut du pull AVEC pourcentage —
     `pull_ollama_model` exploite maintenant `completed/total` du flux) dans le cache Redis
     (`INSTALL_CACHE_PREFIX + model_key`), même motif F5-proof que `BACKUP_ALL_CACHE_KEY` ;
   - la vue garde la GARDE D'ESPACE synchrone (le 507/forçage est un dialogue), répond
     immédiatement, et un re-clic REJOINT l'installation en cours (idempotence vérifiée
     auprès de Celery, motif `_mirror_job_start`) ; nouvelle vue
     `api_prospect_install_progress` + polling JS (`mmProspectPoll`).
     ⚠ *Constat corrigé le 2026-11-06* : ce suivi n'était PAS une barre — un voile modal et une
     phrase, une installation à la fois, perdue au F5 ; seul Ollama portait un pourcentage. Depuis :
     une mesure commune à tous les pilotes (`InstallMeter` : octets de `download_asset`, dossier
     `blobs/` mesuré pendant `snapshot_download`, `completed/total` d'Ollama), rapportée au poids
     de la garde d'espace (`install_weight_gb`) et publiée avec l'événement de l'installation
     (`install_id`) ; la card du modèle porte le bloc commun de progression (`WamaApp.paintProgress`),
     plusieurs installations à la fois, reprises à l'ouverture de la page (`?since=`, lignes de
     `install_history.install_rows`) — celles de l'assistant comprises. `mmProspectPoll` est retiré,
     avec la forme `?model_id=` de la route qu'il était seul à lire (`REMOVAL_LEDGER` R220).
     La fin est notifiée à qui l'a demandée (`install_history.notify_end`), et l'assistant suit
     l'installation sous sa réponse puis en raconte la fin (`ROADMAP §19.2`, 2026-11-06).

2. **Confiance des candidats `new` = confrontation LLM PERSISTÉE** (SUITE (a) du 2026-06-24,
   enfin câblée). `prospect_agents` : juge (`_juger`) et consolidation (`_consolider`) extraits
   et partagés avec la voie HF (CLI `assess_models`, inchangée) ; nouveau
   `assess_proposed_ollama()` évalue les candidats Ollama `kind='new'` sans confiance —
   contexte FACTUEL (rôle, taille via registre, installés comparables du même type comme
   référentiel « à surpasser ») — et PERSISTE : `AIModel.confidence` = probabilité consolidée
   que l'adoption vaille le coup (un avis « contre » à confiance c compte 1−c),
   `extra_info['prospect']['assess']` = consensus + avis (badge card + inspecteur, existants).
   ⚠ PÉRIMÉ le 2026-08-19 (crash hôte, cf. section suivante) : l'enfilage automatique à la
   fin de `api_prospect_ollama` est DÉSACTIVÉ (`PROSPECT_ASSESS_AUTO=False`) — la passe est
   déclenchée explicitement (bouton « Évaluer la confiance » / `assess_models --proposed`),
   incrémentale `max_assess=10` par passe. Fonction renommée `assess_proposed` (Ollama + HF). Agents : `settings.PROSPECT_ASSESS_AGENTS`
   (défaut `ollama:qwen3.5:9b` ; cloud = ajouter `,google:gemini-2.0-flash` + clé).
   `prospect_ollama._ecrire` PRÉSERVE désormais une évaluation persistée lors des
   re-prospections (sinon chaque clic « Prospecter » remettait tout à zéro).

3. **Journal applicatif `logs/wama.log`.** Les loggers `wama.*` n'avaient AUCUN handler
   (`settings.LOGGING` n'existe que dans la branche LDAP) : le `logger.exception` de l'install
   partait dans le vide. `common/apps.py ready()` attache maintenant `attach_dedicated_log('wama',
   'wama.log', propagate=True)` — propagate=True, à l'INVERSE de model-sync.log, pour ne pas
   priver les `celery-*.log` des traces de tâches. Ajouté à `RUNTIME_LOGS` (rotation démarrage).

Bonus (même session) : le sélecteur de modèle du chat assistant (home.html) affichait des
libellés FIGÉS (« Qwen3.5 35B-A3B (Dev) ») alors que la value (rôle) était résolue par le
catalogue — depuis le 2026-09-16, le sélecteur de l'assistant est le sélecteur COMMUN des apps
(schéma `wama/assistant/params.py`, source `catalog`), donc les libellés viennent du catalogue.

Leçon opératoire : un pull refusé par un démon Ollama trop ancien pour le modèle sort en
erreur générique — vérifier la version d'Ollama avant de diagnostiquer plus loin.

RESTE (inchangé) : beat hebdo, découverte large registre, HF/diffusers, matching besoin↔apps.

### Addendum audit anti-réinvention (même session, sur question de Fabien)

Trois écarts trouvés dans la livraison ci-dessus et corrigés dans la foulée :
1. `_AGENTS_DEFAUT`/CLI `assess_models` épinglaient `ollama:qwen3.5:9b` — remplacé par
   `'ollama'` seul : `llm_chat(model=None)` résout via `modele_par_defaut()` (catalogue),
   un nom figé aurait pourri au prochain remplacement (leçon déjà consignée dans llm_utils).
2. Le polling JS refaisait une boucle à la main — rebasé sur la brique commune
   `WamaApp.Poller` (wama-app-base.js). NB : `createMirrorBackupUI` (backups, antérieur)
   gardait sa boucle locale — ✅ rebasée le 2026-10-13 avec les autres boucles de la page
   (relevés mémoire, disque, modèles inactifs), `WAMA_APP_GENERATION_ROUTE §10.2` « `WamaApp.Poller` adopté partout ».
3. « publication cache + garde tâche vivante » se dupliquait entre `run_mirror_job` /
   `_mirror_job_start` et l'install → EXTRAIT en brique commune
   `common/utils/task_progress.py` (`publier_progression` + `progression_en_cours`),
   adoptée par les miroirs, l'install et l'assess ; entrée ajoutée au registre
   `mecanismes.py` (carte régénérée par `doc_facts --only mecanismes`).

## État livré — session du 2026-08-18 (suite) : prospection GÉNÉRATION image/vidéo + « remplace/concurrence » sur les cards

Demande Fabien : « que Wan3 sorte » + voir depuis la card d'un candidat ce qu'il pourrait
remplacer. ⚠ Constat factuel au passage : **Wan3 n'existe pas sur HF à ce jour** (dernières
sorties Wan-AI = Wan2.2-Animate-2 ; les dépôts « wan3 » sont des utilisateurs sans rapport) —
le mécanisme le fera sortir dès publication, via le tri TENDANCE.

1. **`prospector.seed_generation_candidates()`** — pendant HF de la découverte par rôles :
   balaye `GENERATION_TASKS` (text-to-image / text-to-video / image-to-video, déclaratif)
   avec DEUX tris complémentaires (`downloads` = l'éprouvé, `trendingScore` = ce qui monte —
   vérifié : seul ce tri fait sortir LTX-2.5-Diffusers à 3 747 dl), filtre de bruit
   déclaratif `_MOTIFS_BRUIT` (LoRA/GGUF/ComfyUI/quantifs — le trending était aux 3/4 des
   LoRA de particuliers), poids RÉEL par `model_info(files_metadata=True)` sur les seuls
   retenus (LTX-2 = 292,8 Go mesurés → la garde d'espace est sérieuse ici), et candidats
   écrits par le writer UNIQUE `ecrire_candidat` (généralisé : source/complexité/champs).
   Chaque candidat porte son **spec d'installation** (`install_from_spec`) — RESTE (3)
   du pipeline enfin comblé. Purge scopée par tâche ABOUTIE (règle prospect_ollama).
   Branché au MÊME clic « Prospecter » (échec HF ≠ échec Ollama). Le bruit résiduel
   (finetunes de particuliers dans le trending) est le travail de la confrontation LLM.
2. **Install HF asynchrone** : `installer_candidat` route les candidats porteurs d'un spec
   non-Ollama vers `install_from_spec` (RÉUTILISÉ : bon dossier + sync + provenance) ;
   garde d'espace généralisée (`besoin_gb` = poids relevé à la prospection, 0.0 = inconnu
   → refus prudent forçable) ; `assess_proposed` (ex-`assess_proposed_ollama`) évalue
   AUSSI les candidats HF — contexte = carte de modèle HF (même source que la CLI).
3. **Cards/inspecteur** : ligne « Remplace <ancien> » (candidat successeur — ce que
   l'installation RETIRE) ou « Concurrence : a, b, c » (candidat nouveau — les meilleurs
   installés du même type via `AIModel.meilleurs_installes`, persistés dans
   `prospect.concurrence` par les deux prospections). ⚠ Un candidat NOUVEAU ne déclenche
   JAMAIS de retrait automatique : la concurrence est un référentiel affiché, l'arbitrage
   réel reste la sélection (indices) puis l'humain.

RESTE (mis à jour) : beat hebdo (Ollama + génération) ; vision (YOLO) auto-proposée ;
~~`createMirrorBackupUI` à rebaser sur WamaApp.Poller~~ (fait le 2026-10-13) ; chargeur/backends
pour EXPLOITER un modèle diffusion fraîchement installé (installé+catalogué ≠ utilisable,
cf. note pull_hf_model).

## ÉTAT DES LIEUX DE LA COUVERTURE (mesuré le 2026-08-18 soir — ~~LA table de référence~~ table AU 2026-08-18)

> ⚠ *(Ajouté le 2026-10-31, mesuré)* — table du 18/08, dépassée sur trois points :
> `prospector.HF_TASKS` compte **12** tâches (`prospector.py:333-359` : + `image-text-to-video`,
> `text-to-audio-video`, `text-generation`) ; la découverte passe aussi par les **classements**
> (`seed_benchmark_candidates`, `:1524`) et les **successeurs déclarés** par l'auteur
> (`seed_hf_successors`, `:1664`, candidats `update`) depuis le 2026-10-10 — §« Session du
> 2026-10-10 (suite) » ; et par la recherche nommée (`seed_hf_search`, `:2181`).

Catalogue réel : 95 modèles installés (49 vision, 12 llm, 10 speech, 9 diffusion,
7 upscaling, 3 music, 2 ocr, 2 lipsync, 1 vlm).

| Type / domaine | Bibliothèque | Mécanisme (candidats UI) | Confiance LLM | Remplacement |
|---|---|---|---|---|
| llm / vlm / embedding / coder / translation | Ollama | rôles `ROLES` (`new`) + âge & successeurs de famille (`update`) | ✅ `assess_proposed` | ✅ auto pour `update` (origin+cible) |
| diffusion (t2i / t2v / i2v) | HF | `HF_TASKS` (2 tris + bruit + poids réel + spec) | ✅ | concurrence affichée (référentiel) |
| speech ASR + TTS | HF | `HF_TASKS` ✅ 18/08 soir | ✅ | concurrence |
| upscaling (enhancer) | HF | `HF_TASKS` ✅ 18/08 soir | ✅ | concurrence |
| vision détection | HF | `HF_TASKS` ✅ (⚠ top = génériques COCO/tables ; les SPÉCIALISÉS visage/plaque exigent `search` — pas d'auto) | ✅ | concurrence |
| music (composer) | HF | `HF_TASKS` ✅ 18/08 soir (⚠ licences NC fréquentes — relevées sur la card) | ✅ | concurrence |
| ocr (reader) | HF | `HF_TASKS` ✅ 18/08 soir | ✅ | concurrence |

**Trous restants (par ordre d'intérêt) :**
1. **MAJ des installés HF** : `check_updates(do_hf=True)` produit des signaux (CLI
   `check_model_updates`) mais AUCUN candidat UI `update` — le remplacement auto n'existe
   que côté Ollama. 🔄 *(2026-10-10 : successeurs DÉCLARÉS par l'auteur — champ `new_version` —
   proposés en candidats `update`, `seed_hf_successors` ; sans retrait automatique. Noté le
   2026-10-31.)*
2. **Vision spécialisée** (visage/plaque/YOLO) : install à la demande OK (`pull_yolo_weights`,
   spec `yolo`) mais pas de VEILLE auto (releases ultralytics + `search` HF ciblé).
3. **Beat hebdo** : aucune prospection périodique — tout est au clic.
4. **lipsync/avatars** : hors périmètre HF (pas de pipeline_tag) — chantier séparé
   (docs/construction/archive/PROSPECTION_AVATARS_2026-08-17.md, pilote TalkingHead).
5. ~~Candidats legacy `synthesizer:*` (SpeedySpeech/Tacotron2/VITS, seed 2026-06, conf 0.9
   figée)~~ — **SOLDÉ le 2026-08-28** (`REMOVAL_LEDGER` R32). Ils n'ont pas été « rejetés »
   comme candidats mais RETIRÉS de bout en bout (vocabulaire, catalogue, moteur, front, corpus)
   sur mesure : **0 usage sur 103 travaux**, jamais mis à jour depuis le seed, aucune capacité
   déclarée. ⚠ Ce qui les rendait invisibles n'était pas leur ancienneté mais leur STATUT :
   `is_proposed=True` les sortait de toutes les vues d'inventaire alors que le select de l'app
   les proposait comme moteurs exécutables — *un candidat de prospection ne doit jamais être
   simultanément une option d'exécution.*
6. `image-text-to-text` (VLM HF) : volontairement absent (doublon rôle Ollama `vlm`) —
   à rouvrir seulement si un backend VLM transformers existe côté describer.
   → *Corrigé le 2026-12-18 (session du jour) : absent du BALAYAGE, pas de la prospection. Ce
   choix de volume a été lu ensuite comme une règle d'exclusion de tout VLM, que Fabien n'avait
   jamais prise ; un VLM sans tag plus fin entre désormais en modèle de conversation qui voit.*

Session du 18/08 soir : `seed_generation_candidates` GÉNÉRALISÉ en `seed_hf_candidates`
(table `HF_TASKS` : 9 tâches, plancher de poids PAR TÂCHE — un YOLO légitime pèse 13 Mo —,
plafond par tâche, rôle `hf:<tâche>`, purge à double graphie pour la transition) ; motifs de
bruit enrichis (quantifs, CoreML/MLX). Test réel : 32 candidats / 9 tâches, licences relevées
(musicgen = cc-by-nc-4.0 visible), whisper-large-v3 installé correctement exclu (flag have).

## Session du 2026-08-19 : CRASH HÔTE → passe LLM GOUVERNÉE + benchmark exposé

**Incident** : la passe assess enfilée AUTO après la prospection a fait tomber Windows à
chaque clic (1er verdict 01:57:44 → hôte down, Ollama relancé 01:59:02) — pattern « Ollama
hôte enchaîné » déjà proscrit sur cette machine (instabilité SOUS l'OS, même à faible charge).

**Câblage correctif (tout par les briques EXISTANTES) :**
1. Enfilage auto DÉSACTIVÉ (`PROSPECT_ASSESS_AUTO=False`, settings) — la passe est une
   ACTION EXPLICITE : bouton « Évaluer la confiance » (mmProspectBar, suivi WamaApp.Poller
   + `api/prospect/assess[/progress]`) ou CLI `assess_models --proposed`.
2. **Gouverneur de ressources** (le mécanisme d'auto-adaptation existant, enfin consommé
   par la prospection) : garde `effective_free_gb()` (< besoin → passe REPORTÉE, candidats
   restent sans confiance) + `vram_reservation(f"model_manager.assess:{pid}", besoin)` pour
   la durée de la passe — même motif que MuseTalk/CodeFormer : la charge tourne dans
   l'OLLAMA HÔTE, invisible des process WAMA sans déclaration. Besoin = `_vram_agents()`
   (empreinte RÉELLE du plus gourmand des agents locaux, résolue par le catalogue).
3. **Parallélisme** : tâche routée file `gpu` `--pool=solo` palier `basse`
   (pseudo-app `_prospect_assess` dans APP_TIERS + route nommée dans settings) →
   sérialisée derrière tout traitement utilisateur, jamais en concurrence GPU.

**Benchmark tiers confronté (chantier de l'autre session, 017d237/44d3a28) — intégré :**
la sélection le consommait déjà (`_cle_de_rang` étage 2 ; qwen3.8 52.0 ≫ qwen3.6 32.1 —
la mesure tierce corrige l'a priori) et `sync_benchmarks` couvre les lignes `proposed:`.
Ce qui manquait et est branché : `to_dict` expose `benchmark_index`/`benchmark_meta` →
badge « bench X » sur les cards proposées + ligne « Benchmark tiers » à l'inspecteur ;
le CONTEXTE des agents d'évaluation inclut le benchmark du candidat (`_ligne_benchmark`)
et celui du référentiel installé (`_referentiel`). Vérifié en base : 16 modèles
benchmarkés, échelles par catégorie (Elo imager ~1369 ≠ AA llm 52) jamais mélangées.

⚠ La passe LLM RÉELLE n'a toujours pas été validée de bout en bout (elle plantait l'hôte
avant) : premier essai à faire par le bouton, hors traitement GPU, en surveillant wama.log.

### Suivi de résidence OLLAMA + lisibilité du benchmark (2026-08-19, questions Fabien)

**Q1 « le LLM est resté chargé mais je vois *No idle models detected* — a-t-on cassé le
tracking ? »** → Rien de cassé : TROU PRÉEXISTANT rendu visible. Le gouverneur ne connaissait
la résidence que par `BaseModelBackend` (in-process) et `vram_reservation` (sous-processus) ;
l'OLLAMA HÔTE, service séparé, n'y a JAMAIS eu de ligne. `AIModel.is_loaded` disait vrai (il
vient de `/api/ps`) mais `resident_models()`/`idle_models()` — donc la vue « modèles inactifs »
et le nettoyeur — étaient aveugles à plusieurs Go réellement occupés. Trois correctifs :
1. `ModelRegistry.refresh_ollama_residency()` : `/api/ps` → registre du gouverneur (owner
   `ollama-host#ollama:<nom>`, empreinte réelle), et RETRAIT immédiat des modèles qu'Ollama a
   déchargés (laisser expirer au TTL ferait croire le GPU occupé 1 h). Appelée dans
   `_overlay_residency()` — donc à chaque découverte/sync périodique. `_ollama_charges()` rend
   désormais `{nom: Go}` (le `in` de l'unique appelant est inchangé).
2. `MemoryManager.unload_model()` DÉCHARGE VRAIMENT un modèle Ollama (`keep_alive: 0` sur
   /api/generate) au lieu de retourner True sans rien faire — le même mensonge que les anciens
   unloaders, resté invisible tant qu'Ollama n'apparaissait pas dans `idle_models()`.
3. La passe assess rend la VRAM À LA FIN (un seul `unload_model`, puis refresh du registre).
   ⚠ Surtout PAS `keep_alive=0` par appel : ce serait un rechargement complet entre chaque
   candidat — un va-et-vient GPU bien pire sur un hôte fragile. Le modèle des agents locaux est
   RÉSOLU UNE FOIS par passe (`_modele_local_resolu`) : même nom pour réserver, juger, décharger.

**Q2 « je ne vois pas le benchmark sur les cards — est-il dans la confiance ? »** → NON, et
l'intuition est juste : ce sont deux étages distincts. **Confiance** = verdict d'un agent LLM
sur l'opportunité d'ADOPTER un candidat (0-100 %, prospection). **Benchmark tiers** =
PERFORMANCE mesurée par un banc externe (AA / Arena). Le badge n'était affiché que sur les
cards PROPOSÉES (or 5 candidats sur 64 ont un benchmark, contre 13 modèles installés) :
il est désormais sur TOUTES les cards, et l'inspecteur porte une section **Qualité** (visible
pour tout modèle) : benchmark + source, **nom tiers apparié**, échelle, indice a priori,
réserve de quantification.

⚠ **FAUX APPARIEMENT CONSTATÉ** (à traiter dans le chantier benchmark) :
`imager:qwen-image-2` est apparié à **« GPT Image 2 (high) »** (aa_slug `gpt-image-2`,
indice 1369) — deux modèles sans rapport, la famille « image 2 » a suffi. La ligne
« Apparié à » de l'inspecteur existe précisément pour rendre ce genre d'erreur visible à
l'œil humain. Tant qu'il n'est pas corrigé, l'indice de qwen-image-2 est FAUX et sert à la
sélection diffusion.

### Appariement benchmark CORRIGÉ + audit de non-régression (2026-08-19, fin de session)

**Deux erreurs d'appariement mesurées et corrigées** (`benchmark_sync.py`) — elles faussaient
la sélection, qui consomme `benchmark_index` :
1. **Famille = mot commun.** `qwen-image-2` et `GPT Image 2 (high)` donnaient tous deux la
   famille « image » → l'imager local héritait de l'indice 1369 de GPT Image 2. `_with_prefix`
   rattache désormais les segments introducteurs (« qwenimage » ≠ « gptimage »), en
   concaténant SANS séparateur pour que les graphies des sources convergent
   (`hunyuan-image-2.1` ↔ `HunyuanImage 2.1` — appariement correct PRÉSERVÉ).
   Effet réel : qwen-image-2 retrouve son vrai jumeau Arena `qwen-image-2512` (Elo 1125,8).
2. **`max(valeur)` sur les variantes.** On prenait la MIEUX NOTÉE d'une famille, jamais celle
   qui correspond : `flux-1-dev` recevait **FLUX.1 Kontext [max]** (1141) au lieu de
   **FLUX.1 [dev]** (1041) ; `qwen3-coder:30b` recevait 14,6 (« Qwen3 30B A3B 2507 Reasoning »)
   parmi **9** candidats compatibles au lieu de « Qwen3 Coder 30B A3B Instruct » (13,6).
   `_choisir_variante` départage par MOTS communs/étrangers (`_mots`, générique — une liste
   fermée de qualificatifs aurait raté « coder »), puis similarité, puis valeur la plus basse.
   Run réel appliqué : 17 appariés, flux-1-dev 1041, qwen3-coder 13,6, qwen-image-2 1125,8.

**Audit de non-régression de la session** (renommages, extraction `task_progress`, `set→dict`,
refactors) : **aucune régression** — tous les appelants vérifiés. Défauts latents corrigés dans
la foulée : passe 100 % cloud qui réclamait 8 Go de VRAM ; report éternel sur machine SANS GPU
(`effective_free_gb` rend 0.0 quand CUDA est absent — on ne reporte plus si aucun GPU) ;
`meilleurs_installes` triait par a priori alors que l'étage benchmark existe (même règle de lot
que `_cle_de_rang` désormais) ; commentaires et section de doc périmés.
RESTE (noté, non fait) : `benchmark_meta` est exposé à tout utilisateur authentifié (données
publiques, mais surface élargie non décidée) ; le déchargement post-passe est hors du bloc de
réservation (fenêtre courte, état final correct).

### Volet droit du model_manager (design, remarques Fabien)
- « Actions du modèle » restait affiché — titre compris — sous un volet sans sélection :
  nouvelle option COMMUNE `WamaInspector.showOnInspect` (symétrique de `hideOnInspect`,
  optionnelle donc sans effet sur les autres apps) + appel `toggleSections(false)` à l'init
  (l'état initial n'était jamais posé). model_manager déclare `showOnInspect: ['actions-section']`.
- Le texte d'accueil ne parlait que de mémoire : le volet est présenté comme le **poste de
  maintenance** du catalogue (prospection / mémoire & modèles chargés / sauvegardes), avec un
  titre de groupe « Mémoire & modèles chargés » devant le bloc système.
- `MM_HINT` dupliquait ce texte en JS (il écrasait le gabarit à la première désélection) :
  il est désormais CAPTURÉ depuis le DOM. `staticfiles/common/js/wama-inspector.js` resynchronisé.
Rendu vérifié par le client Django authentifié (10/10 contrôles) ; validation VISUELLE
navigateur encore à faire (la page exige une session — passer par le skill `/smoke`).

### « MAJ » qui ne met rien à jour — corrigé à la SOURCE (2026-08-19, remarque Fabien)

Symptôme : `qwen3.5:9b` proposé en « MAJ proposée … **Remplace qwen3.5:9b** » — un modèle
proposé en remplacement de lui-même. Deux défauts distincts, tous deux corrigés :

1. **À la source (le vrai problème).** Un candidat `update` sans successeur identifié était
   émis sur le SEUL critère de l'âge d'installation (> 120 j) : il proposait de re-tirer le
   même tag sans savoir si le distant avait changé. Le **digest** tranche — vérifié le
   2026-08-19 : le `digest` publié par `/api/tags` est exactement le sha256 du manifeste
   distant, les deux se comparent donc directement. Briques ajoutées :
   `ollama_registry.digest_distant()` (sha256 du manifeste, via le nouveau `_manifeste_brut`
   que `taille_go` partage désormais) et `update_checker.digests_locaux()`.
   Règle : digest identique ⇒ **aucun candidat** (et l'ancien est purgé, il n'est plus dans
   `vus_maj`) ; digests différents ⇒ candidat qualifié « nouvelle version publiée sous le
   même tag » (confiance 0,9, sur PREUVE et non sur l'âge) ; digest indéterminable (réseau)
   ⇒ comportement d'avant. Le résumé porte `identiques` pour expliquer l'écart de comptage.
   **Run réel : les 8 candidats « MAJ » existants étaient TOUS de faux positifs** (même
   digest des deux côtés) — purgés. La liste « ✨ Proposés par IA » perd 8 entrées de bruit.
2. **À l'affichage.** « Remplace X » n'a de sens que pour un SUCCESSEUR : la card et
   l'inspecteur se basent désormais sur `prospect.cible` (le successeur nommé), pas sur
   `origin_key` (qui, sur une MAJ d'âge, désigne le modèle lui-même). Les autres cas sont
   qualifiés honnêtement : « Nouvelle version du même tag » (republication prouvée) ou
   « Ancienneté d'installation ». Nouvelle ligne d'inspecteur « Nature de la MAJ »
   (`prospect.maj` = successeur | republication | age).

### Une évaluation LLM n'est JAMAIS purgée (2026-08-19, question « pas de réintroduction erronée ? »)

Vérification du cycle complet (2 prospections d'affilée) demandée avant clôture. Elle a
révélé un défaut réel, corrigé : **le tri « tendance » de HuggingFace bouge en continu**, donc
la liste retenue change presque entièrement d'un run à l'autre (mesuré : 32 créés / 31 purgés,
puis 31 / 32). La purge ciblée détruisait alors les candidats évalués — **13 évaluations LLM
perdues au test**, badges de confiance disparus, GPU dépensé pour rien.

Règle posée, aux trois purges (`prospect_ollama` update + new, `seed_hf_candidates`) : un
candidat porteur de `prospect.assess` **n'est jamais supprimé automatiquement** ; il reste
jusqu'à ce qu'un humain le rejette. C'est la même règle que `ecrire_candidat`, qui préservait
déjà l'évaluation à l'ÉCRITURE — elle manquait à la SUPPRESSION. Les résumés portent
`preserved`. Prouvé : un candidat évalué survit à deux cycles consécutifs (`preserved: 1`),
et aucune « MAJ âge seul » ne réapparaît (`identiques: 5→8`).

⚠ RESTE (comportement, non corrigé) : la liste HF non évaluée se renouvelle presque
intégralement à chaque prospection — c'est la nature du signal « tendance », mais l'affichage
ne le dit pas. Piste si ça gêne : afficher la provenance (téléchargements vs tendance) sur la
card, ou n'appliquer le trending qu'à une part fixe des places.

⚠ Piège évité au passage : `_manifeste_brut` avait été écrit avec `@lru_cache` (copié de
`taille_go`) — le digest distant aurait été figé pour la vie du process, rendant TOUTE
republication indétectable. Cache retiré là, conservé sur `taille_go` (une taille ne bouge pas).

### Chaînage automatique des lots d'évaluation (2026-08-19, décision Fabien)

Un lot de 10 imposait 6 clics pour ~56 candidats. **Fabien a raison sur la VRAM** : la passe
est séquentielle, un seul modèle chargé — tout enchaîner n'en consomme pas plus, le lot n'a
jamais protégé de ça. Le seul enjeu réel est la **file** : le worker `gpu` est en `--pool=solo`,
donc une tâche de 30 min immobilise le seul exécutant GPU et un traitement utilisateur (palier
supérieur) attend la fin.

D'où le choix : **ré-enfiler** la passe suivante (`apply_async`, countdown 5 s) plutôt que
boucler dans la tâche. Le worker se libère entre deux lots (la file reprend la main), la garde
de ressources est réévaluée à chaque lot, et un échec ne perd qu'un lot. Un seul clic traite
désormais toute la file. Arrêts — jamais de boucle folle : `remaining == 0` ; `assessed == 0`
(agents injoignables : ré-enfiler une passe qui n'avance pas serait une boucle) ; passe
REPORTÉE par le gouverneur (GPU occupé). L'état publié reste `RUNNING` pendant le chaînage
(sinon le poller annoncerait « terminé » au premier lot) et l'UI affiche l'avancement GLOBAL
(« Lot terminé (N évalué(s)) — M restant(s), suite en cours… »).

Vérifié sans GPU (agent cloud sans clé → échec immédiat) : aucun verdict ⇒ **pas de
ré-enfilement**, et les 4 combinaisons d'arrêt/poursuite se comportent comme spécifié.
SUITE possible (Fabien) : supprimer complètement les lots si le chaînage donne satisfaction.

## Session du 2026-08-26 : le juge voit les VARIANTES QUANTISÉES + budget VRAM dynamique

**Biais mesuré** (question Fabien sur MiniMax-Music3 à 10 %) : le contexte du juge
(`_contexte_hf`) ne portait que le poids des **poids pleins** (`disk_gb`, 53,4 Go) et le
prompt gravait « tient sur 24GB » en dur. Verdict inévitable : *recommend=false, confiance
0.9* → score 0.10 — et il l'aurait été pour **tout** gros modèle, même dominé par ses
repacks : le repack single-file de la famille pesait 551 k téléchargements, invisible du
juge. Le seeding, lui, **écarte exprès** ces dépôts (`_MOTIFS_BRUIT`) : ce qui est du bruit
pour la liste des canoniques est l'information du juge de confiance.

**Livré :**
- `prospector.variantes_quantisees(hf_id)` — dépôts dérivés quantisés (GGUF/FP8/4-8bit/AWQ/
  GPTQ + repacks Comfy), recherche LARGE (radical sans numéro de version : « MiniMax-Music »
  retrouve « MiniMax-Music-3 » du repackageur) / filtre STRICT (nom complet normalisé +
  marqueur), tri téléchargements, 2 requêtes réseau. `_MOTIFS_QUANT` inclut `comfy` : le
  repack le plus téléchargé n'a AUCUN marqueur de quantisation dans son id (mesuré).
- `_attacher_variantes_quantisees(cand)` — relève et PERSISTE une fois
  (`extra_info['prospect']['quant_variants']`, idempotent, à l'évaluation seulement, jamais
  au seeding) ; `_contexte_hf` ajoute le bloc « ⚠ le poids ci-dessus est celui des poids
  PLEINS… la faisabilité VRAM se juge sur les variantes ».
  *2026-11-05 (passe lancée par Fabien, « Échec de la passe : 429 … search=Drama-3-GGUF ») :*
  `list_models` rend un GÉNÉRATEUR, sa requête part à l'itération — hors du `try` : le 429
  arrêtait toute la passe d'évaluation. La recherche passe désormais par `_hub_call` (la reprise
  après `Retry-After` de `_hub_model_info`, extraite) sur une liste MATÉRIALISÉE ; un refus
  persistant rend `None` (« non lue », comme `_siblings`) au lieu d'une liste vide figée. Rien
  n'est persisté, et `assess_proposed` ne juge pas ce candidat sur ses seuls poids pleins : il
  repasse (`hub_unread` au résumé, dit sous la passe). Garde :
  `tests_prospection_sources.QuantizedVariantsRateLimitTest`.
- **Budget VRAM DYNAMIQUE** (remarque Fabien : « le rejet dépend de l'infrastructure
  derrière ») : `_vram_totale_gb()` (torch, repli 24.0) injecté dans le prompt système
  (`_system_agent()` remplace la constante `_AGENT_SYSTEM`) ET dans les critères de
  `_juger` — le passage à un autre hôte (R760xa) changera le budget sans retoucher les
  prompts. Le critère dit aussi au juge que la plateforme sait décharger les composants
  inactifs d'une pipeline en RAM système (offload, prix = vitesse).

**Re-jugement** : la passe ne traite que `confidence IS NULL` (idempotence) — pour re-juger
un candidat après enrichissement du signal, remettre sa confiance à NULL. Fait pour
MiniMax-Music3 (ancien verdict conservé dans `assess`, écrasé à la prochaine passe).
Testé réel (réseau, sans GPU ni passe LLM) : 6 variantes relevées pour MiniMax-Music3,
contre-épreuve vide sur un dépôt obscur, contexte du juge complet, `manage.py check` propre.

**Couverture par catégories (état au 26/08)** : la table du § « ÉTAT DES LIEUX » reste
juste — 9 tâches HF + rôles Ollama ; absents par CHOIX : VLM HF (doublon rôle Ollama),
lipsync/avatars (chantier séparé). **Trou à venir : 2D→3D** (chantier annoncé) — HF a les
pipeline_tags `image-to-3d`/`text-to-3d`, l'extension est déclarative (2 entrées `HF_TASKS`)
MAIS demande d'abord de trancher la catégorie d'installation (`ModelType` n'a pas de valeur
3D ; l'enum mélange déjà famille/modalité/tâche, cf. son commentaire — ne pas aggraver sans
décision).

### Passe relancée par Fabien (26/08 après-midi) : verdict Music3 INVERSÉ, crash hôte au 3ᵉ, audit

**Le signal a fait son travail** : MiniMax-Music3 est passé de 0.10 (« 53 Go > 24 Go ») à
**0.90, recommend=true, vram_fit=ok** — le juge cite explicitement les GGUF (« exécution
fluide sur 24 Go »). Wan2.1-T2V-1.3B jugé 3 s après (0.90), puis **crash hôte pendant le 3ᵉ
candidat** (Z-Image-Turbo) : verdict 13:35:08, plus aucune ligne applicative, gouverneur
réinitialisé au reboot 13:40 — signature « panne SOUS l'OS » identique au 19/08 et aux morts
au repos ; AUCUNE trace d'un problème applicatif.

**Audit du câblage à la demande de Fabien (« pas d'empilement ? bien branché au
gouverneur ? ») — VÉRIFIÉ SAIN, aucun empilement possible** :
garde `effective_free_gb` avant chaque lot (driver − réservations déclarées) → réservation
dimensionnée sur l'empreinte RÉELLE de l'agent (7.6 Go lus au catalogue, repli 8) → jugements
STRICTEMENT séquentiels (worker `gpu --pool=solo`, agents en boucle, Ollama NUM_PARALLEL=1)
→ décharge RÉELLE en fin de lot (`MemoryManager.unload_model` → `keep_alive: 0`, plus un
mensonge depuis le 19/08) + `refresh_ollama_residency` ; réservations orphelines d'un crash
purgées par TTL (constaté 12:45 le jour même). Le cycle décharge/recharge PAR LOT du
chaînage est le compromis DÉJÀ arbitré (garder le modèle résident entre deux lots serait de
la VRAM invisible du gouverneur — le trou des kernel panics du 29/07).

**Durcissements appliqués au passage (mes ajouts de la veille élargissaient la fenêtre)** :
- `_vram_totale_gb()` → `lru_cache` : UNE lecture driver par process (c'était 2 par
  jugement — geste GPU à minimiser sur cet hôte) ;
- **préparation des contextes HORS fenêtre GPU** : variantes quantisées + carte HF = du
  réseau (proxy, plusieurs secondes par candidat) qui se faisait DANS la réservation, juge
  résident. Désormais préparé AVANT `vram_reservation` : la fenêtre ne contient plus que
  les `llm_chat`. (Honnêteté : rien ne prouve un lien avec le crash — le pattern précède
  ces ajouts — mais raccourcir la fenêtre résidente est sain quoi qu'il en soit.)

## Session du 2026-08-27 : la chaîne d'installation se REFERME — catalogue, désinstallation, choix de variante

**Le cas d'école qui a tout révélé** : l'installation de MiniMax-Music3 lancée le 26/08 a
ABOUTI (54 Go téléchargés, tâche Celery en succès à 15:43 — le worker WSL2 a même survécu au
kill SentinelOne de 15:32 côté Windows)… et le modèle était INVISIBLE partout : plus en
prospection (candidat supprimé après succès — comportement normal), absent du catalogue
(la découverte est déclarative par app, aucune app ne le déclarait), donc invisible du
composer. `pull_hf_model` l'assumait déjà : « téléchargé + catalogué ≠ utilisable ». Trois
trous refermés (ordre décidé par Fabien) :

**1. Balayage générique des snapshots installés** (`_discover_installed_hf_snapshots`,
model_registry) — tout `models--org--nom` sous `AI-models/models/<cat>/<famille>/` est
catalogué (`huggingface:<hf_id>`, taille mesurée sur blobs, format, `.incomplete` ⇒ NON
téléchargé). Double dédup : par `hf_id` (l'entrée d'app fait autorité) ET par **famille
`MODEL_PATHS`** — transcriber/synthesizer/anonymizer ne posent pas de `hf_id` dans leur
découverte, sans ce 2ᵉ critère 16 doublons de fait apparaissaient (mesuré, purgés).
`MODEL_PATHS` est LA déclaration « ce dossier appartient à une app » (checklist étape 1) :
le balayage ne couvre que les familles qu'aucune déclaration ne revendique.
*→ Remplacé le 2026-11-05 (décision de Fabien : « universel et définitif », §Session du
2026-11-05) : une famille déclarée dit OÙ ranger, pas QUI découvre. La dédup est désormais par
dépôt et par EMPLACEMENT — un snapshot qu'une entrée découverte désigne (son `path`,
l'emplacement que lit `weights_dir_of`) ; sauter la famille entière cachait LocateAnything-3B
et BART, installés.* Un échec du
balayage alimente `discovery_errors` (règle SAM3 : découverte incomplète = réconciliation
suspendue). ⚠ Catalogué ≠ utilisable : `backend_ref` reste vide, l'usage par une app reste
conditionné à sa déclaration + un backend.

**2. Désinstallation** (`uninstall_model` + `api_model_uninstall` + action « Désinstaller »
de l'inspecteur) — retrait des POIDS seuls (Ollama via `/api/delete`, snapshot HF via
suppression du dossier + verrous `.locks`), **jamais du backend** (léger, réutilisable) ;
la ligne de catalogue est MARQUÉE (`is_downloaded=False`, `uninstalled_at`), jamais
supprimée — elle porte l'historique (stats runtime, ETA, identité/licence). Gardes :
modèle chargé → refus (décharger d'abord) ; candidat → refus (ça se rejette) ; chemin hors
de `models_root()` → refus (le rm -rf est BORNÉ, quoi que dise la base).

**2bis. Modèles d'APP et poids PARTAGÉS (2026-09-28, demande de Fabien : « désinstaller depuis
le model_manager, comme on y installe »).** Jusque-là seuls Ollama et les lignes dont
`local_path` nommait un `models--*` passaient : **tout modèle d'app était refusé** — l'imager
laisse `local_path` vide (il retrouve son snapshot dans sa propre découverte), bark pointe un
dossier de `.pt`, VibeVoice sa racine de famille. Mesuré sur les candidats au retrait du jour :
2 acceptés sur 6. Le dossier se résout désormais par `weights_dir_of`, **même lien que
`persist_weights`** (aucune règle de plus) : `local_path` s'il nomme un `models--*`, sinon
`model_locations.installed_snapshots()[hf_id]`, en dernier recours le dossier déclaré s'il est
au moins un cran SOUS une famille — **jamais une racine de catégorie ou de famille** (`speech/qwen_asr`
est déclaré par les deux tailles de Qwen3-ASR), jamais un poids-fichier (`.pt` YOLO : son app).
Le cache HF PARTAGÉ reste hors d'atteinte : il est hors de `models_root()`.
Garde NOUVELLE, `rows_depending_on` : deux lignes sur UN jeu de poids (LTX / LTX-fp8, même
dépôt) ou une ligne qui charge ce modèle comme dorsale (`extra_info['base_model']` : LoRA logo
→ FLUX.1-dev) → **refus qui les nomme** (`needs_confirmation`, HTTP 409), repris avec
`include_shared` après une seconde confirmation dans l'UI ; les lignes qui partagent les
fichiers sont marquées ensemble, les dépendantes restent installées et sont citées.
Vérifié sur le catalogue réel en simulation (LTX-fp8 → partage avec LTX ; FLUX.1-dev → LoRA
logo dépendante), 5 tests + contre-épreuve (3 mutations → 3 rouges).

**2ter. « Téléchargé » = des POIDS complets, UN seul jugement (2026-09-28).** Deux jugements
coexistaient et aucun ne regardait les poids : la découverte des apps
(`_check_hf_model_downloaded`, 13 appels) se contentait d'un dossier muni de `snapshots/` ou
`blobs/` ; le balayage générique ajoutait seulement « pas de blob `.incomplete` ». Cas mesuré :
**Qwen3-ASR-1.7B affiché « ready » avec sa seule config** (4 Mo, laissée par le chargement avorté
du 25/09) — donc invisible de `verify_models` et SANS l'annonce de `model_readiness` avant un
premier lancement de 4,7 Go. Prédicat commun `prospector.installed_weights_complete`, composé de
l'existant (règle `.incomplete`, `local_inventory`, `_WEIGHT_EXTS`) et appliqué par les DEUX
jugements ; exemption DÉCLARÉE pour la recette pyannote (`weights_required=False`).
`installed_snapshots` n'en tient pas compte : il dit OÙ, pas SI — la désinstallation doit trouver
un dossier incomplet. `.nemo` rejoint `_WEIGHT_EXTS` (canary, parakeet : sans lui, jugés « sans
poids » — l'erreur a d'abord été la MIENNE, au relevé). Mesuré sur le parc : un seul verdict
change, Qwen3-ASR ; 3 tests + contre-épreuve (2 mutations → 3 rouges). ⚠ Au passage :
`sync_models --source X` lance une synchro COMPLÈTE (journal `full`) — l'option ne filtre pas.

Premier usage de la désinstallation étendue : qwen-image-2
(53,7 Go), hunyuan-image-2.1 (49,5), bark (12,2), qwen3.6:35b (23) — poids conservés dans le
backup distant, backends conservés ; D: de 16 à 154 Go libres ; `verify_models` sans nouvel écart.

**3. Choix de variante AVANT installation** (`options_installation`/`spec_pour_choix` +
`api_prospect_install_options` + dialogue radio à la place du `confirm()`) — poids pleins
ET variantes quantisées, chacune avec Go disque / note VRAM / téléchargements. Le vice de
forme corrigé : le juge évalue la faisabilité VRAM sur les VARIANTES (verdict 0.90), mais
l'installation tirait TOUJOURS le dépôt canonique — 54 Go inexploitables sur 24 Go de VRAM.
Un dépôt GGUF descend AU FICHIER (`allow_patterns` — jamais le dépôt entier et ses N
niveaux de quantisation). Le choix validé est PERSISTÉ dans le spec du candidat (la tâche
Celery relit la base ⇒ la sélection est respectée de bout en bout) ; la garde d'espace se
calcule sur le poids du CHOIX.

**Remplacement réel exécuté dans la foulée** (test réel de la chaîne) : poids pleins
désinstallés (53,4 Go rendus), jeu GGUF **Q8_0 complet** installé depuis
`Serveurperso/MiniMax-Music3-GGUF` (~11,9 Go — language_model + transformer +
rvq_depth_decoder + vocoder + condition_encoder, regroupés sous la famille canonique
`music/MiniMax-Music3/`).

**Enseignement pour la suite (limite ASSUMÉE du choix par fichier)** : MiniMax-Music3 est
MULTI-COMPOSANTS — « un fichier GGUF » n'est pas un modèle complet, il en faut un JEU
cohérent (5 fichiers ici). Le dialogue propose aujourd'hui une ligne par fichier : correct
pour les dépôts mono-modèle (cas LLM typique), partiel pour les dépôts multi-composants
(installer les autres composants = repasser par l'installation, ou spec manuel). À
généraliser si le cas se représente — pas avant (YAGNI).

**Restes connus** : ① ~~backend composer pour MiniMax-Music3~~ **LIVRÉ le jour même, voir
ci-dessous** ; ② ~~les découvertes transcriber/synthesizer/anonymizer ne posent pas `hf_id`~~
**SOLDÉ le 2026-08-27 (session suivante)** : la provenance est DÉCLARÉE à la source
(`SYNTHESIZER_MODELS.hf_id`, `YOLO_WEIGHTS_HF_ID` + `SAM3_HF_REPO` côté anonymizer,
`hf_model_id` déjà déclaré côté transcriber) et les trois découvertes la posent sur
`ModelInfo.hf_id` — les valeurs coïncident avec celles posées en base par le `--poser` du
12/08 (vérifié ligne à ligne), qui deviennent ainsi STRUCTURELLES (elles survivent à une
réinstallation). ⚠ Le critère FAMILLE du balayage snapshots reste NÉCESSAIRE : le dépôt
déclaré n'est pas toujours celui du snapshot sur disque (déclaré `openai/whisper-large-v3`,
disque `Systran/faster-whisper-large-v3` — la dédup par hf_id ne les relie pas) ;
③ après une désinstallation, la prospection peut re-proposer le
modèle à sa prochaine passe (la ligne marquée `is_downloaded=False` n'est plus « have ») —
comportement à trancher si gênant.

### Suite du même jour : le BACKEND COMPOSÉ — l'anatomie se déclare, le moteur l'exécute

**Doctrine actée avec Fabien (design à 3 étages — « deux affirmations vraies à des étages
différents ne se contredisent pas »)** : ① l'anatomie d'UN modèle multi-composants vit dans
son manifeste `model` (`body.composition` : components + runtime, cf.
`WAMA_MANIFEST_SPEC.md §7.1`) — l'installation en dérive ses `allow_patterns`
(`patterns_from_composition`), le backend en dérive quoi charger ; ② la liaison
app ← modèle ← librairie = `requires` (existant) ; ③ le kind `pipeline` (canvas studio)
reste l'étage INTER-APPS — pas celui d'un backend. La porte « projet GitHub → app + libs +
modèles » = manifeste `project` + `requires`, chaque kind dispatché vers son driver
existant : rien de ce qui précède ne la bloque, Music3 en a éprouvé chaque maillon sauf la
génération d'app.

**Livré (Music3 = premier modèle intégré SANS backend spécifique)** :
- `AIModel.composition` (migration 0015) — fait DÉCLARÉ projeté par le manifeste, même
  nature que `license`/`prompt_contract` ; validation du kind (`_validate_composition`) ;
- `install_from_spec` accepte `spec.composition` → `allow_patterns` dérivés (testé réel :
  **14 fichiers** tirés du package officiel `audio-cpp/MiniMax-Music3-GGUF` — 5 GGUF Q8
  déclarés + `config/` + `tokenizer/`, ~12,6 Go — jamais le dépôt entier) ;
- **moteur audio.cpp** (Apache 2.0, github.com/0xShug0/audio.cpp) compilé CUDA sur l'hôte
  WSL2 (`~/tools/audio.cpp`, HORS dépôt — un moteur n'est pas du code WAMA ; binaire 330 Mo,
  RTX 4090 vue). Override par env `AUDIOCPP_BINARY` (motif FFMPEG_BINARY) ;
- `AudioCppBackend` (composer) — GÉNÉRIQUE : lit `composition` de la ligne d'app
  (`composer:<id>`), traduit rôle→`--session-option <famille>.<rôle>_gguf=<fichier>`,
  sous-processus sous `vram_reservation` (motif MuseTalk — charge hors process) ; paroles :
  le prompt se coupe au premier tag `[verse]`/`[chorus]` (sans tag → `[instrumental]`),
  contrat annoncé dans la description du modèle ;
- dispatch `tasks.py` par le discriminateur `backend: 'audiocpp'` de `COMPOSER_MODELS`
  (défaut AudioCraft inchangé) ; entrée `minimax-music3` déclarée (checklist complète :
  MODEL_PATHS + model_config + backend + découverte via COMPOSER_MODELS).

**⚠ Piège documenté au passage** : les GGUF de `Serveurperso/MiniMax-Music3-GGUF` (266 k
téléchargements) sont des fichiers NUS pour le port `minimaxmusic.cpp` de leur auteur —
audio.cpp exige un RÉPERTOIRE-package (`config/` + `tokenizer/` + composants). Un dépôt
quantisé se choisit donc AUSSI par son runtime cible, pas seulement par ses téléchargements.
Le set Serveurperso a été désinstallé via la chaîne (11,9 Go rendus) ; les lignes de
stockage `huggingface:*` redondantes purgées — **l'entrée d'app `composer:minimax-music3`
est l'autorité unique** (composition, licence `minimax-music3-community`, provenance).

**Licences vérifiées** : audio.cpp = Apache 2.0 (compatible AGPL-3.0) ; poids =
MiniMax-Music3 Community License — pas d'exclusion UE, commercial libre < 20 M$/an,
obligations : afficher « MiniMax-Music3 » dans l'UI (fait — le nom du modèle est affiché)
et divulguer le caractère généré du contenu diffusé. Détail : `LICENSING.md`.

### Install EXPLICITE des modèles du catalogue (même session, question Fabien sur musicgen-melody)

**Le trou** : un modèle d'app « Not downloaded » (musicgen-melody) s'affichait sans AUCUN
geste — l'affichage est VOULU (découvrabilité : un utilisateur sans accès au model_manager
doit savoir que le modèle existe ; le téléchargement au 1er usage reste le filet), mais
l'installation explicite n'existait que pour les candidats de prospection.

**Refermé** : la DÉCOUVERTE d'app déclare l'emplacement (`extra_info['install_dir']` —
posé par `_discover_composer_models`, généralisable aux autres apps en une ligne chacune) →
`spec_for_catalog_row` dérive le spec (category/family du chemin relatif à `models_root`,
`composition` embarquée si déclarée — un modèle composé tire son jeu cohérent) →
`install_catalog_task` (Celery, même cache de progression que les candidats → même suivi
UI) → bouton « Installer » à l'inspecteur pour tout modèle non téléchargé porteur de
`hf_id` + `install_dir`. Garde d'espace : poids du catalogue, sinon relevé HF, sinon refus
prudent forçable. Le registre n'invente JAMAIS d'emplacement : sans déclaration d'app, pas
de bouton — premier usage seulement.

**Skills officiels MiniMax** : `github.com/MiniMax-AI/MiniMax-Music3/tree/main/skills`
(`music-caption-rewriter` : SKILL.md + 18 familles de styles + 1000 templates) — notre
transposition assumée : la MÉTHODE dans `composer-music.md`, la SORTIE dans le
`prompt_contract` du manifeste (le skill complet est taillé pour un agent code, pas pour
l'enrichissement LLM local). Réf. croisée : `prompt_skills/README.md`.

### Rôles SCOUT et INTEGRATOR livrés (même session, plan validé Fabien) — étapes 2-4 de la route

Les deux frères du librarian existent (`wama-dev-ai/`), même discipline BORNÉE (squelette
mécanique → UN appel LLM → contrôles mécaniques → `outputs/` PENDING_HUMAN_VALIDATION,
jamais d'auto-application) :

- **`run_scout.py`** (+ `prompts/scout.txt`) — dépôt HF → manifeste `model` : identité/
  licence/tailles/inventaire des poids relevés MÉCANIQUEMENT (API HF, les faits re-priment
  sur la réponse LLM), le LLM juge `model_type` (taxonomie fermée), `capabilities`,
  `composition` (multi-composants : un fichier par rôle, q8 préféré ; runtime SEULEMENT si
  la carte le nomme) — et signale les dépôts de quantisation NON autoportants (leçon
  Serveurperso : un dépôt quantisé se choisit aussi par son runtime cible).
- **`run_integrator.py`** (+ `prompts/integrator.txt`) — manifeste `model` (+ besoin) →
  décision **app existante vs génération d'app** : contexte mécanique = `APP_CATALOG` réel
  (descriptions longues + entrées/sorties) + référentiel des modèles installés du type ;
  verdict JSON {decision, app, confidence, integration.needs, alternatives, concerns} ;
  contrôles : l'app recommandée doit exister au catalogue, `new_app` renvoie à
  `WAMA_APP_GENERATION_ROUTE.md` (validation humaine, jamais exécutée). ⚠ Le prompt
  `architect.txt` préexistant est un AUTRE rôle (conseil d'architecture de code) — d'où le
  nom `integrator`.
- **`role_utils.py`** — helpers communs extraits du librarian (ollama gateway, fetch,
  extract_json, write_output) ; le librarian les adopte (zéro duplication).
- **`--dry-run` sur les deux** : squelette/contexte SANS appel LLM — c'est le mode de test
  des sessions Claude (la passe LLM tourne sur l'Ollama HÔTE, le déclencheur de crash
  identifié : elle se lance sur décision humaine, comme la passe de confiance). Dry-runs
  VALIDÉS réels : scout sur `audio-cpp/MiniMax-Music3-GGUF` (squelette complet, licence
  `other` relevée, 54,1 Go, inventaire trié), integrator sur le manifeste corpus de
  minimax-music3 (catalogue d'apps complet — et l'exercice a révélé une description
  composer PÉRIMÉE, corrigée : elle ignorait Music3).

**Restes de la route après cette session** : ① ~~brancher scout/integrator sur la prospection
(un candidat retenu → scout → integrator → recommandation sur la card)~~ **SOLDÉ le 2026-09-19** :
`run_scout.py --seed-candidate` écrit le candidat (`seed_candidate_from_manifest`) et
`run_integrator.py --candidate <clé>` juge la LIGNE (manifeste extrait de la base, mesuré :
`proposed:hf:Lightricks/LTX-2.5` → kind `model`, `provenance.is_proposed=true`) au lieu d'un
fichier d'`outputs/` qui se périme dès le premier rafraîchissement du candidat ;
② ~~outils model_manager du `tool_api`~~ **SOLDÉ le 2026-09-19** (`search_models` +
`install_model` ; `prepare_install_spec` écarté — voir la table des étapes) ;
③ le MARCHEUR `project`→`requires`→drivers
(« installer un projet ») ; ④ ~~`hf_id` à DÉCLARER dans les model_config
transcriber/synthesizer/anonymizer~~ **SOLDÉ le 2026-08-27, session suivante** (voir
« Restes connus » ② ci-dessus : déclaration à la source + 3 découvertes qui posent
`ModelInfo.hf_id`, critère famille conservé, 4 tests `ProvenanceDeclareeTest`).

**Validation restante (HUMAINE — jamais de charge GPU lancée par une session sur cet
hôte)** : redémarrer les services puis générer depuis le composer avec `minimax-music3`,
ou en CLI :
`~/tools/audio.cpp/build/linux-cuda-release/bin/audiocpp_cli --task gen --family
minimax_music3 --model <snapshot> --backend cuda --text "..." --request-option
"lyrics=[verse] ..." --request-option duration_sec=20 --out /tmp/music3.wav`
(+ `--session-option minimax_music3.language_model_gguf=language_model_q8_0.gguf` etc. —
le backend WAMA construit exactement cette commande depuis la composition). L'ETA
(`gen_factor=6.0`, `overhead_s=120`) est PROVISOIRE, l'estimateur auto-apprenant affinera.

**2026-08-28 — 1ʳᵉ génération (Fabien) : défaut MOTEUR trouvé et contourné.** audio.cpp
ouvre ses composants PAR DÉFAUT en dur (`assets.cpp` : `language_model_q4_0.gguf`,
`transformer_q4_0.gguf`) AVANT d'appliquer les `--session-option` qui les remplacent
(`session.cpp`) → notre package Q8 échouait « missing MiniMax Music 3 component GGUF:
…language_model_q4_0.gguf » sans que l'override soit jamais lu. Contournement :
`audiocpp_backend.ensure_engine_default_aliases()` pose des liens symboliques
défaut→variante déclarée dans le snapshot (idempotent, jamais par-dessus un vrai fichier ;
`_ENGINE_EAGER_DEFAULTS`). À retirer si audio.cpp applique un jour ses overrides avant
d'ouvrir ses défauts. Leçon (sœur du « juge sur VARIANTES / installeur CANONIQUE ») : **la
composition déclarée ne suffit pas si le moteur a ses PROPRES noms câblés** — vérifier les
défauts du moteur au moment de choisir la variante à installer.

## Session du 2026-08-28 : le cas MiniMax-H3 — un canonique INVISIBLE de ses propres tâches

**Question Fabien** : les modèles vidéo sortent avec une confiance très basse — la détection
des variantes quantisées marche-t-elle, et rien n'est jouable sur 24 Go pour H3 ?

**Diagnostic (tout mesuré)** :
1. **Le mécanisme des variantes (26/08) est sain** — testé live : `variantes_quantisees`
   sur le canonique relève les bons dépôts (repack Comfy-Org 19 M dl, jeux GGUF/nvfp4
   descendant à ~11 Go). Les Wan jugés le 26/08 portent leurs variantes et sont à 0.90.
2. **Mais 12 verdicts dataient d'AVANT le correctif** (jugés 19/08, `quant_variants`
   absent, figés par l'idempotence `confidence IS NULL`) — dont les deux « H3 » de l'UI,
   qui étaient de surcroît des MERGES de particuliers (0 dl / NSFW 354 Go), pas le modèle.
   → Actions (validées Fabien) : les 2 merges REJETÉS ; les 12 verdicts remis à NULL,
   re-jugement à la prochaine passe MANUELLE (le déclenchement reste humain — historique
   de crashs hôte). ⚠ Un rejet = delete sans pierre tombale : le merge à 0 dl peut
   revenir par le tri tendance (limitation connue, sœur de « re-proposition après
   désinstallation »).
3. **Le vrai trou : le canonique `MiniMaxAI/MiniMax-H3` n'entrait JAMAIS au seeding** —
   son `pipeline_tag` HF est `image-text-to-video`, absent de `HF_TASKS` (qui balayait
   text-to-video / image-to-video). Seuls ses dérivés taggés text-to-video remontaient :
   filtrés comme bruit pour l'essentiel, et les deux merges passants récoltaient les 10 %.
   **Une famille de tags multimodaux grossit sur HF** (`text-to-audio-video`,
   `image-to-audio-video`…) — le balayage par pipeline_tag ne voit que ce qu'il nomme.

**Livré** : entrées `image-text-to-video` + `text-to-audio-video` dans `HF_TASKS` et
`_TASK_MODEL_TYPE` (sondé : le canonique sort en tête, dérivés écartés) ; `_MOTIFS_BRUIT`
complété de `quant`/`awq`/`gptq` (mesuré le jour même : « Hippotes/LTX-2.3-quants »
passait comme canonique).

**Jouable sur 24 Go pour H3 : OUI** — unet pruned nvfp4 11,7 Go / GGUF Q4_K 10,6 Go /
fp8 19,5 Go (+ text encoder qwen3vl-32B Q4 13,6 Go déchargeable après encodage, VAE
vidéo 4,9 Go, VAE audio 0,6 Go). ⚠ Avant install : H3 est MULTI-COMPOSANTS
(`body.composition` à déclarer) et *un dépôt quantisé se choisit AUSSI par son runtime
cible* (single-files écosystème Comfy vs canonique `library: minimax-h3` format
diffusers) — même leçon que Music3/audio.cpp.

### Suite 2026-08-29 — la relance de Fabien fait SORTIR le canonique… et sa licence l'ÉLIMINE

Le seeding corrigé fonctionne : MiniMax-H3 (4,8 M dl) sort en card `image-text-to-video`.
Mais la vérification AU TEXTE (réflexe Hunyuan, `LICENSING.md`) tranche : **la
« MiniMax H3 Community License » EXCLUT l'Union européenne** (« Excluded Territories
means the European Union, the United Kingdom, the Republic of Korea and the United
States of America » — l'accord se limite expressément à l'« Applicable Territory »).
**Toute la famille H3 est donc inutilisable au labo**, dérivés compris : les tags
`apache-2.0` (lightx2v/Minimax-h3-Turbo) et `mit` (Motion-Adapter) des repackageurs
sont des relicensings sans valeur — un « Model Derivative » reste soumis à l'accord
amont (licence à DOUBLE ÉTAGE, le piège déjà consigné sur LivePortrait/Hallo2).
NB : Music3 (audio) n'est PAS concerné — sa MiniMax Community License, vérifiée le
27/08, n'a pas de clause territoriale.

- Alternative vidéo du créneau, licence saine : **famille Wan (Apache 2.0)** —
  Wan2.2-TI2V-5B jugé 0.90 avec variantes int4/8bit relevées, format Diffusers natif.
- Trou de filtre refermé au passage (mesuré sur les cards du jour) : `controlnet` +
  `adapter` ajoutés à `_MOTIFS_BRUIT` (add-ons non autonomes, même famille que `lora`).
- **Garde « Excluded Territories » LIVRÉE le jour même** (arbitrage Fabien : on AFFICHE
  l'incompatibilité, on ne rejette JAMAIS — le choix reste à l'utilisateur) :
  `prospector.analyse_licence(hf_id, license_id)` — un SPDX permissif (`_LICENCES_SURES`)
  rend None ; sinon le TEXTE du LICENSE est lu (endpoint `raw`, zéro passage par le cache
  HF) et scanné (« excluded/restricted territories », « european union » en contexte
  d'exclusion). Verdict persisté au seeding (`prospect.license_flag`, mémoïsé par process),
  affiché sur la card (rouge « UE EXCLUE … le choix vous appartient » / discret « licence à
  vérifier ») et à l'inspecteur (ligne « Compatibilité de licence », section Prospection).
  Testé réel : H3 → `exclusion_ue` avec l'extrait exact de la clause ; Wan (apache-2.0) →
  rien ; LTX-2.5 (`other` sans fichier LICENSE) et stable-audio (`stabilityai-ai-community`)
  → « à vérifier » motivé. ⚠ Les candidats DÉJÀ en base ne portent le verdict qu'au
  prochain sweep (le seeding recrée les lignes) — et le restart est requis d'abord.
- **Wan3.0 (question Fabien 29/08) : sorti le 24/08, mais poids FERMÉS** — API payante
  Alibaba Cloud seulement ($0.05–0.20/s), « the open Wan line stops at Wan 2.2 ». La
  prospection HF ne peut pas le proposer ; le trending le sortira si des poids paraissent.

## Session du 2026-08-31 : recherche CIBLÉE + purge des faux « Nouveau » + conversion réparée

**Constat Fabien** (revue des cards speech) : ① un modèle prometteur repéré à la main
(`Audio8/Audio8-TTS-Preview-0.6b` — 0,6B, 11 langues dont FR, clonage zero-shot,
Apache-2.0, variante ONNX INT4 CPU-only) **ne peut mathématiquement pas sortir** du
balayage — 20 k dl/mois face au plafond top-3/tâche par téléchargements (chatterbox 1,8 M,
Kokoro-ONNX 1,7 M) ; ② `Qwen3-ASR-1.7B` s'affichait « Nouveau » alors qu'il est INSTALLÉ
(`transcriber:qwen3-asr-1.7b`) ; ③ le bouton de conversion ONNX de Kokoro était inactif.

**Livré (tout mesuré sur la base live)** :
1. **`prospector.seed_hf_search(query)`** — prospection CIBLÉE, pendant UI du `--search`
   de `prospect_models` (leçon 2026-08-04). Une requête `search=` SANS filtre de tâche
   (l'utilisateur ne connaît pas le `pipeline_tag` ; il est lu sur chaque résultat et doit
   figurer dans `HF_TASKS`) ; `_NOISE_MARKERS` non appliqués (une demande NOMMÉE n'est pas
   un listing subi) ; AUCUNE purge (la recherche AJOUTE). Exposée par
   `api_prospect_ollama` (corps `{"search": …}`) et par le champ « Rechercher un modèle
   précis » du volet prospection (`mmProspectSearch`, Entrée ou loupe). ⚠ Aucune trace git
   d'un champ antérieur (sondes `-S` sur l'historique du gabarit) : le geste n'existait
   qu'en CLI — c'est une CRÉATION, pas une restauration.
   Testé réel : `seed_hf_search('Audio8-TTS')` → 5 candidats créés (canonique 0.6b, 0.1b,
   ONNX INT4/INT8, repack mlx — ce dernier passe car les marqueurs de bruit sont
   volontairement débrayés ici).
2. **Purge des candidats DEVENUS installés** (`seed_hf_candidates`) : un candidat dont le
   `hf_id`/`platform_ref` correspond à une ligne NON proposée est purgé au sweep suivant,
   **même évalué** — la garde d'évaluation (2026-08-19) protège un travail encore utile,
   pas une proposition sans objet. Le résidu Qwen3-ASR-1.7B a été purgé à la main dans la
   foulée (1 ligne).
3. **Conversion de formats RÉPARÉE — 3 verrous empilés** (le bouton Kokoro n'était que le
   premier) : ① `can_convert_to` était CÂBLÉ par la découverte synthesizer (`[]` pour
   kokoro/higgs — bouton jamais rendu ; `['onnx','safetensors']` pour coqui/bark — promesse
   qui aurait toujours échoué) → recalé à l'HONNÊTE (`['safetensors']` pour les .pt/.pth ;
   l'ONNX d'un pipeline TTS ne se FABRIQUE pas par la route générique — `input_shape`
   jamais fourni, multi-composants — il s'INSTALLE : export officiel
   `onnx-community/Kokoro-82M-v1.0-ONNX` via la prospection) ; ② `api_convert_and_backup`
   traitait l'ID de catalogue (`synthesizer:kokoro`, envoyé par l'UI) comme un CHEMIN →
   « Source file not found » systématique pour tout modèle déclaré par app — nouvelle
   résolution `_resolve_weight_file` — `format_converter.resolve_weight_file` depuis le
   2026-11-08, partagée avec l'outil `convert_model_format` (ID → `AIModel.extra_info['path']` → registre ;
   dossier/snapshot HF → plus gros fichier de poids convertible) ; ③ la chaîne
   backup-avant-suppression (`_retire_source`, offload vérifié) était SAINE — rien touché.
4. **Installations via le pipeline existant** (`install_proposed_task` →
   `install_from_spec` → sync + provenance) : Kokoro-82M-v1.0-ONNX (1,3 Go),
   ResembleAI/chatterbox (12,9 Go), Audio8-TTS-Preview-0.6b — 87 Go libres vérifiés
   (garde d'espace de la vue court-circuitée par l'enfilage direct, contrôle fait à la
   main). ⚠ « téléchargé + catalogué » ≠ « moteur du synthesizer » : l'usage exige un
   backend (`chatterbox-tts`, `kokoro-onnx`, runtime Audio8) — chantier séparé, cf. la
   règle du balayage générique (« backend_ref reste vide : catalogué ≠ utilisable »).

### Suite du même jour — 3 installs CONCURRENTES croisent les identités (2 bugs provenance)

Les 3 manifestes `model` ont bien été écrits au corpus par la chaîne
(`record_after_install` → `set_identity` → `manifest_export`) — mais **avec l'identité de
Kokoro-ONNX posée sur les trois** (`hf_id`/`author`/`platform_ref` croisés, chatterbox
étiqueté `apache-2.0` au lieu de `mit`), plus **2 manifestes `proposed__*` orphelins**.
Deux causes, toutes deux dans `provenance.record_after_install` :

1. **`added_keys` liste ce que LE SYNC vient de créer, pas ce que CETTE installation a
   installé.** La première install finie (Kokoro-ONNX, 3 min 52) a synchronisé pendant que
   les deux autres téléchargeaient : son sync a découvert LEURS snapshots partiels
   (`incomplete: true` figé dans les manifestes), `added_keys` = les 3 lignes, et elle a
   posé SON identité sur les trois. → **Garde de concordance** : une ligne dont le `hf_id`
   (posé par la découverte) est étranger à l'identité du spec est écartée.
2. **Le repli par `platform_ref` attrapait la ligne CANDIDATE encore vivante** (elle n'est
   supprimée qu'après la provenance, et `write_candidate` pose le même `platform_ref`) →
   manifeste `proposed__*` exporté, orphelin dès `cand.delete()`. → filtre
   `is_proposed=False` au repli.

Réparé sur les 3 lignes + corpus ré-exporté (chatterbox `mit`/ResembleAI,
Audio8 `apache-2.0`/Audio8, vérifié AVANT/APRÈS) ; orphelins retirés. ⚠ La règle
« author ne s'écrase jamais » (27/08) a une conséquence en réparation : l'author FAUX doit
être vidé en base AVANT de re-poser l'identité. Leçon générale (sœur de « une garde se pose
avec ses jumeaux ») : **un pipeline idempotent par ligne ne l'est pas par LOT — ce qu'un
`full_sync` rapporte n'est pas attribuable à l'appelant qui l'a déclenché.**

### Suite du même jour — la JONCTION manifeste→pip + le MARCHEUR d'app (reste ③ refermé)

**Constat mesuré avant d'écrire** (question Fabien « l'installation de librairies n'était
pas déjà implémentée ? ») : l'EXÉCUTION existait (`pip_install_packages` derrière
`spec.pip_dependencies`+`human_validated`, `ensure_backend_deps` pour les
`REQUIRED_PACKAGES`), le registre `Library` existait (kind pilote, `is_allowed` humain) —
mais **rien ne les reliait** : zéro consommateur de `Library.pip_spec`/`is_allowed` côté
exécution, verrous §16.7 non appliqués dans `pip_install_packages` (toute chaîne passait à
pip), pas de rejeu des patches venv, pas de marcheur `requires`→drivers.

**Livré (`model_installer.py`, tests `tests_library_install.py` — 10 verts)** :
- **Verrous pip appliqués à TOUS les appelants** : `pip_spec_error` (PyPI par NOM seul,
  extras tolérés, **pin exact `==`** — URL/`git+`/`file:`/options/contraintes lâches
  refusées AVANT pip ; les builds locaux type `torch==2.9.1+cu128` passent) + kill switch
  env `WAMA_PIP_KILL_SWITCH`. ⚠ Conséquence assumée : `ensure_backend_deps` exige
  désormais des `pip_install_spec()` épinglés.
- **`install_library(key, apply=False)`** — le driver LIBRAIRIE : registre → plan
  (visible SANS allowlist — le verrou ne gate que l'exécution) → `is_allowed` obligatoire
  à l'apply → pip → **`patches/apply_patches.py` rejoué** (`_replay_patches`) → version
  CONSTATÉE (importlib) → `is_installed`/`installed_version` recalés. Venv de RÉFÉRENCE =
  `venv_linux` (arbitrage Fabien 31/08 : venv_win est HISTORIQUE/TEMPORAIRE, prod cible
  full-Linux — signalé dans chaque plan tant qu'il existe, plus une « règle des deux venvs »).
  Surface : `manage.py install_library <clé> [--allow] [--apply]` (`--allow` EST la
  décision humaine).
  ✅ *Ajouté le 2026-11-08* : deux surfaces de plus, sur le MÊME pilote — la page des
  librairies (fiche + « Simuler » / « Installer » / « Désinstaller », `WAMA_VOLETS §2` point 2)
  et les outils de l'assistant `install_library(simulate=…)` / `uninstall_library` /
  `get_library_action`. Un seul corps, `request_library_action` (pendant de `request_install`),
  dispatche `library_action_task`, qui appelle ce pilote et `uninstall_library` ; la demande d'un
  administrateur pose `is_allowed` (la décision que `--allow` porte), un développeur ne fait que
  simuler. Garde : `tests_library_actions`.
- **`install_requirements(app, apply=False)`** — le MARCHEUR (« application = modèles +
  librairies », cadrage Fabien) : lit les `requires` du manifeste d'app AU CORPUS et
  dispatche vers les drivers EXISTANTS — `library` → `install_library`, `model` → état
  catalogue + `install_catalog_task` si spec dérivable (sinon « premier usage », signalé).
  Le marcheur n'invente rien et n'ajoute aucune garde à lui : celles des drivers valent.
  ✅ *2026-12-04* : il lit aussi une app née d'un manifeste, et MÈNE la route de chaque modèle qui ne
  sert pas encore quand un compte le demande (« Session du 2026-12-04 »).
  Surface : `manage.py install_requires <app> [--apply]`. Dry-run RÉEL vérifié sur
  synthesizer : 9 librairies (versions constatées, `already_satisfied`), 4 modèles
  téléchargés.
  ✅ *(relevé du 2026-12-26 : tranché le 04/12 (`1eda5369b`), une app neuve prend d'abord les modèles
  déjà en place.)* *Relevé le 2026-11-02* : depuis que la facette `models` unit les lignes de l'app et
  ce
  que ses selects PROPOSENT (§« Session du 2026-10-29 », point 2), le marcheur demande aussi
  les modèles proposés, et plus seulement les lignes de l'app. Seul appelant : la commande, à
  la main (`install_requires.py:30`). *Mesuré le soir même* (plan `apply=False` des dix apps) :
  l'effet RÉEL de l'élargissement est UN modèle — `synthesizer:bark` (12,2 Go) entre au plan de
  l'avatarizer, alors que le synthesizer le demandait déjà. Le reste du plan préexistait : cinq
  modèles d'image et de vidéo de l'imager (FLUX.2 klein 4B, HunyuanImage 2.1, Mochi 1, Qwen-Image 2
  et Edit, lignes de l'app depuis toujours, `disk_gb` non renseigné) et `composer:musicgen-melody`.
  Le describer (15) est déjà entièrement installé ; la première formulation de cette question
  (« 15, dont les LLM d'Ollama ») surestimait l'effet. Question pour Fabien, inchangée sur le
  fond : le `--apply` installe-t-il TOUT ce que l'app sait employer, ou un modèle par select (le
  tirage, le défaut du schéma) plus ses étapes internes ?
  ✅ *Tranché le 2026-12-04* : ni l'un ni l'autre d'office, besoin par besoin (« Session du
  2026-12-04 », « Un modèle en place d'abord »).

**Chaîne complète désormais** : librarian/extraction → manifeste `library` → ingest →
registre `Library` → (`--allow` humain) → `install_requires <app> --apply` → pip verrouillé
+ patches rejoués. Restes CONNUS : venv_win manuel ; `requirements.txt` non tenu par
l'exécuteur (signalé, décision à prendre) ; l'ingest des manifestes du librarian n'a pas
encore de commande dédiée (`manifest_export --check`/écriture directe au corpus en
attendant).

### Suite (après le crash du 31/08 ~11:45) — scout/librarian SANS LLM : la matière est produite À LA MAIN

La passe scout LLM a TUÉ l'hôte au 1ᵉʳ chargement (qwen3.8 17,7 Go sur l'Ollama hôte —
détail : `INFRA §2026-08-31` ; règle durcie : plus aucune passe LLM hôte depuis une
session, même sur GO). La matière a donc été produite MÉCANIQUEMENT + à la main (le
précédent `dataset` : « écrire un manifeste à la main est un instrument de mesure ») :

- **3 manifestes `library` au corpus** : `onnxruntime-gpu` (extraction mécanique,
  `manifest_export --kind library`) ; **`kokoro-onnx` v0.6.1 (MIT)** et **`chatterbox-tts`
  v0.1.7 (MIT)** écrits à la main depuis les faits PyPI/GitHub (`source.type: manual`),
  validés (`ingest.validate`) et PROJETÉS → 2 lignes `Library` créées, `is_allowed=False`
  préservé (décision humaine). ⚠ Fait décisif porté par `constraints` : **chatterbox-tts
  épingle `torch==2.6.0`/`torchaudio==2.6.0`/`transformers==5.2.0`** — NON installable tel
  quel dans venv_linux (torch 2.9.1+cu128, transformers 4.57.6 patchée) sans rétrograder
  la pile GPU ; voies : `--no-deps` mesuré, pins amont plus laches, ou process dédié.
  kokoro-onnx, lui, est PROPRE : numpy 2.3.5 ✓, onnxruntime-gpu 1.23.2 ✓,
  espeakng-loader déjà présent — seul `phonemizer` manque.
- **`composition` MESURÉE sur disque posée aux 3 manifestes `model`** puis projetée
  (`write_back_model` → `AIModel.composition`) : Kokoro-ONNX = `onnx/model.onnx`
  (8 variantes présentes, la pleine précision déclarée) + `voices/*.bin`, runtime
  `kokoro-onnx` ; Audio8 = `model.safetensors` + `codec.pth`, runtime
  `transformers-remote-code` (code distant `modeling_arktts.py` — surface de confiance à
  valider) ; chatterbox = runtime `chatterbox-tts` seul (multi-variantes t3 v2/v3/23lang :
  le choix de composant reste un ARBITRAGE, non inventé).
- ⚠ **Discipline apprise en le faisant** : `capabilities` N'ENTRE PAS au corpus à la main —
  le champ appartient à la DÉCOUVERTE (réécrit à chaque sync) et `write_back_model` ne le
  projette pas : des capabilities manuscrites seraient signalées périmées puis écrasées au
  prochain export. Les langues/clonage relevés (Kokoro : 7 langues ; Audio8 : 10 + clonage
  zero-shot ; chatterbox : clonage) entreront par la déclaration du backend à l'intégration.

### Suite (même jour) — le 1ᵉʳ BACKEND DÉCLARÉ TTS : kokoro-onnx, smoke CPU réel vert

La boucle se referme sur le premier modèle (GO Fabien « on poursuit sur 3 ») :
1. **`install_library kokoro-onnx --allow --apply` = 1ᵉʳ apply RÉEL de la jonction**
   manifeste→pip : verrous passés, pip, **patches venv rejoués** (les 6 vérifiés), version
   constatée, **torch INTACT** (2.9.1+cu128), ligne `Library` recalée. La chaîne construite
   le matin tient en conditions réelles.
2. **`KokoroOnnxBackend`** (`synthesizer/backends/`, contrat `TTSBackend`, Django-free) —
   1ᵉʳ adaptateur du motif « backend déclaré » : composants lus sur `AIModel.composition`
   (projetée du manifeste, mesurée sur disque), repli disque aux MÊMES motifs pour le
   service TTS sans Django ; `voices-derived.npz` ASSEMBLÉ depuis les `voices/*.bin`
   déclarées (510×256 → (510,1,256) — `np.load` attend un npz clé→style ; artefact dérivé
   dans le dossier FAMILLE, jamais le snapshot, même motif que les alias audio.cpp) ;
   briques voix/WAV du jumeau .pt réutilisées. Enregistré (`ENGINE_BACKENDS['kokoro-onnx']`).
3. **Smoke CPU PUR vérifié** (session `CPUExecutionProvider` via `from_session` — aucune
   VRAM, règle post-crash) : déclaration lue, **54 voix**, synthèse fr réelle **3,14 s**
   (`ff_siwis`). Piège attrapé : **`np.savez` ajoute `.npz` à tout nom qui n'en finit pas**.
4. **Restes séquencés** : bascule assistant (`views.py:262` `'kokoro'`→`'kokoro-onnx'`)
   **APRÈS redémarrage du service TTS** — l'ancien `engine_for_model` en mémoire
   retomberait sur coqui ; `ONNX_PROVIDER` est honoré par `kokoro_onnx` si l'on veut
   fixer le provider du service ; la déclaration côté APP synthesizer (select, catalogue
   `synthesizer:`) = phase 2, avec la GÉNÉRALISATION du mécanisme existant de projection
   modèles→apps (`AIModel.source` + briques `ui_meta`/`WamaModelCaps`/`WamaParams` —
   cadrage Fabien : généraliser, ne pas réinventer ; la liste statique `TTS_MODEL_CHOICES`
   est le chemin parallèle à résorber) — en coordination avec l'instance « volet
   paramètres » qui tient les views/templates synthesizer.

### Le 3ᵉ indicateur gagne son DÉCLENCHEUR — il n'en avait aucun (2026-08-31)

Constat de Fabien : « je n'ai jamais pu compléter une recherche benchmark, le PC crashe ».
**Mesure : ce n'était pas la recherche benchmark.** L'écran n'avait QU'UN bouton — « Évaluer
la confiance » — qui déclenche le **jury LLM**, lequel charge un modèle sur l'Ollama hôte,
le déclencheur de crash connu. La **performance tierce**, elle, n'avait ni tâche, ni endpoint,
ni bouton : `sync_benchmarks` n'existait qu'en ligne de commande et le gabarit se contentait
d'AFFICHER le badge `bench`. Ce n'était donc pas une séparation de boutons, c'est une
**création**.

Les **trois indicateurs** sont distincts et aucun n'avait été perdu (doute levé) :
`confidence` (jury multi-agents — confiance dans SA recommandation) · `update_complexity`
(effort d'intégration) · `benchmark_index`/`quality_index` (performance TIERCE). Le jury
CONSOMME le benchmark dans son prompt, il ne le remplace pas.

Livré : `sync_benchmarks_task` (file `default` — **réseau SEUL** : Artificial Analysis + Arena,
aucun GPU), endpoints `api/benchmarks/{sync,progress}/`, bouton **« Mesurer la performance »**
avec des infobulles qui NOMMENT les indicateurs (1/3 et 3/3). `SourceUnavailable` rendu en
SUCCESS+skipped (même sémantique que le code retour 3 de la commande).
**Leçon** : *un libellé qui recouvre deux mécanismes finit par en faire accuser un pour
l'autre* — le badge était distingué à l'affichage depuis le 19/08, c'est le DÉCLENCHEUR qui
manquait, et son absence a fait porter le crash du jury sur le dos des benchmarks.
⚠ Effet attendu sur le tirage : le parc TTS n'ayant aucun indice, `_rank_key` retombe sur
`vram_gb` (« le plus gros qui tient » : `bark` 4 Go plutôt que `kokoro` 0,5 Go). Alimenter
l'étage benchmark corrige cela **sans risque de crash**.

### 🔚 Trou identifié — le SCOUT ne fait pas toute la chaîne de découverte (Fabien, 2026-08-31)

« À l'écriture du manifeste, le LLM doit aller tirer les infos depuis la source et faire
l'analyse benchmark — idéalement toute la chaîne que la prospection applique, mais sur
l'unique modèle. » **D'accord, avec une précision de doctrine** : tirer depuis la source et
apparier les benchmarks sont des gestes **MÉCANIQUES**, jamais délégués au LLM (`run_scout`
le dit déjà : « squelette mécanique d'abord, les faits ne passent pas par le LLM »). Le LLM
doit **recevoir** le benchmark comme entrée de jugement, sinon il l'invente.
Aujourd'hui le scout ne relève qu'identité / licence / tailles / inventaire. Il lui manque,
et ces briques EXISTENT côté prospection : `analyze_license` (texte de la licence, clauses
territoriales) · `quantized_variants` + `install_options` (variantes et poids) ·
`_repo_weight_gb` · le référentiel `concurrence` (`AIModel.best_installed`) · l'appariement
`sync_benchmarks` (qui inclut déjà les lignes `proposed:`). → **Le scout doit RÉUTILISER ces
briques**, pas en réimplémenter une part : un manifeste doit porter les mêmes faits qu'un
candidat prospecté.

**Dry-runs scout validés (même jour, aucun LLM)** sur les 3 dépôts TTS installés —
squelettes mécaniques complets, et déjà instructifs : `ResembleAI/chatterbox` est un dépôt
**MULTI-VARIANTES** (t3 en v2/v3/23lang + s3gen en double format .pt/.safetensors — la
`composition` devra CHOISIR, même leçon que Music3/audio.cpp) ; `Audio8-TTS-Preview-0.6b`
a **2 composants nets** (`codec.pth` 1,26 Go + `model.safetensors` 1,12 Go — candidat
idéal `body.composition`) ; `Kokoro-82M-v1.0-ONNX` embarque **40 voix `.bin`** à côté des
poids ONNX. Les passes LLM (scout sans `--dry-run` ; librarian, qui n'a PAS de dry-run) se
lancent sur DÉCISION HUMAINE (historique crash Ollama hôte) — commandes prêtes :
`python wama-dev-ai/run_scout.py --hf <dépôt>` ×3, puis
`python wama-dev-ai/run_librarian.py --repo thewh1teagle/kokoro-onnx` /
`--repo resemble-ai/chatterbox` (+ runtime Audio8 à identifier sur sa card).
⚠ Après redémarrage des services : `sync_models` recalera les `can_convert_to` des modèles
synthesizer (registre modifié ce jour) → re-passer `manifest_export --check`.

## Session du 2026-09-02 : le banc tiers s'étend — Arena `vision`/`document` + Open ASR (1ᵉʳ banc hors génération)

**Point de départ (question de Fabien : « d'autres plateformes pour compléter nos bancs ? »)** —
relevé des plateformes VÉRIFIÉ à la source (flux lisible par machine ? licence ?), confronté
aux trous du catalogue : 159 lignes examinées, **117 hors catégorie**, dominées par la vision
(48 detect/segment/pose), la parole (24) et l'upscaling (13). Verdicts :
- **AA ne donnera rien de plus** : son API de données publique n'expose que les 6 endpoints déjà
  consommés (pas d'ASR, pas de musique — ces arènes existent sur le site, pas dans l'API).
- **Arena** exposait `vision`, `document`, `video_edit` (22 configs, CC-BY-4.0) par le MÊME
  parquet que le chargeur lisait déjà — personne ne les demandait.
- **Open ASR Leaderboard** (HF `hf-audio`) : CSV publics, un fichier PAR LANGUE (français
  compris) — le seul banc tiers qui mesure ce que le transcriber fait ici.
- **Écartés, avec la raison** : détection/segmentation = plus AUCUN flux neutre (Papers with
  Code mort en juillet 2025, relance HF en reconstruction, Roboflow = éditeur de RF-DETR) → seul
  le 3ᵉ étage (mesure interne) reste ; OCR = OmniDocBench n'est qu'une table README, dataset
  non commercial ; upscaling/lipsync/musique = rapports de challenge ou arènes sans export ;
  MTEB (CC0, JSON brut, moyenne à recalculer) et Open VLM (JSON par URL) = candidats SUIVANTS ;
  OpenRouter = popularité, pas qualité (place : prospection).

**Livré** :
1. `CATEGORIES` gagne `vision` (arène multimodale) et `document` (lecture de documents) — Arena
   seul, `strict_size`. Métiers dérivés : VLM → `['vision', 'llm']` ; LLM Ollama à capacité
   `vision` → `vision` en SECONDAIRE de sa tâche. ⚠ **Faux appariement mesuré à la première
   lecture** : `gemma4:12b` prenait l'Elo de `gemma-4-31b` — la règle de taille stricte n'existait
   que pour `llm`, écrite `cat == 'llm'`. Elle est désormais DÉCLARÉE par catégorie.
   Résultat réel : `qwen3.8` (tag réel 27b) porte un 2ᵉ banc `arena_elo_vision` 1279 (79ᵉ
   centile / 125) ; gemma4:12b et les MiniCPM proposés restent « sans banc » (pas de 12B ni de
   v4.x dans l'arène) — null plutôt que plausible.
2. **3ᵉ source `open_asr`** (`load_open_asr`, forme des CSV SONDÉE : `avg` publié en anglais,
   moyenne des `* WER` calculée en français). Deux catégories pour une tâche
   (`TASK_TO_BENCH_CATEGORY` accepte un tuple) : `speech-to-text-fr` PRINCIPAL, `speech-to-text`
   secondaire. Résultat réel : `whisper` 6,24 % WER FR (population 17) / 5,78 % EN (29) ;
   `qwen3-asr-1.7b` 5,68 % FR / 4,31 % EN. `vibevoice-asr` et `whisper-base` : sans identité.
3. **Le SENS de l'échelle** (`direction='lower'` déclaré par la source, écrit dans le banc —
   clés en anglais depuis le 2026-09-19) : lu par
   `percentile_rank`, `_choose_variant` (dernier recours = la valeur la PIRE) et
   `orderable_value` — le SEUL point de lecture pour un tri, adopté par `_rank_key` et
   `best_installed`. *Un WER trié comme un Elo aurait mis le pire transcripteur en tête.*
4. Registre des sources externes : `open_asr` déclaré (kind `banc`), et un test qui exige que
   les bancs DÉCLARÉS (adresses) et les bancs LUS (`benchmark_sync.SOURCES`) soient les mêmes.

Dry-run après : **17 appariés · 11 sans banc · 16 sans identité · 115 hors catégorie** (somme
159 inchangée). Populations : arena vision=125, document=33 ; open_asr EN=29, FR=17.

### Suite (même jour) — lecture de la prospection relancée par Fabien : 3 défauts de l'INSTRUMENT

Question : « résidus de proposés déjà installés ? les plus intéressants à installer ? H3 dit
UE EXCLUE mais pas H3-Turbo — manque ou permission ? ». Relevé sur 65 proposés / 95 installés.

1. **Aucun doublon strict** (le `already` du seeding fait son travail). Les retours de
   Realistic Vision et du merge H3 par le tri tendance ne sont PAS des résidus — règle de
   Fabien : *le retrait vaut pour un modèle INSTALLÉ, jamais pour un proposé* (la liste
   « Supprimés » de `AGENTS.md` date du nettoyage disque du 2026-03-05, `0b1ac4e9` : des
   modèles déclarés dans `imager/model_config`, pas des propositions).
2. **Licence à double étage NON héritée** — le manque. `lightx2v/Minimax-h3-Turbo` se tagge
   `apache-2.0` : SPDX permissif → la garde rendait None, pendant que la card du modèle de
   base disait « UE EXCLUE ». Or sa carte DÉCLARE `base_model: MiniMaxAI/MiniMax-H3`, et un
   « Model Derivative » reste soumis à l'accord amont. `analyze_license(hf_id, licence,
   base_model)` hérite désormais du verdict territorial de la base, en le disant
   (`herite_de`, libellé « (modèle de base) »). Mesuré : H3-Turbo, FastH3, le merge ET
   `10Eros-Max` (qui ne disait rien) passent en `exclusion_ue` hérité. ⚠ Fait nouveau
   (FAQ MiniMax) : l'exclusion est présentée comme « pas encore », avec un **formulaire de
   demande de licence** pour les organisations UE/UK/US/Corée — examen au cas par cas, aucune
   exception recherche écrite. Hors licence obtenue, H3 et ses dérivés restent inutilisables.
3. **Taxonomie figée par tag de pipeline** — le « vrai souci ». `_TASK_MODEL_TYPE` rangeait
   `image-to-image` en `upscaling` et `image-to-text` en `ocr` : six modèles d'ÉDITION
   (Qwen-Image-Edit, FLUX.2-dev, Kontext…) s'affichaient en upscalers, BLIP-base en OCR, et
   **aucune ligne proposée ne portait de `capabilities.task`** — donc aucun banc possible
   (`check_model_taxonomy` le disait : « 66 modèles sans task »). `hf_task_to_wama(pipeline,
   tags)` : les TAGS de la carte départagent (`image-editing`, `super-resolution`,
   `image-captioning` — des données déclarées, jamais le nom), la tâche s'écrit sur la ligne
   au seeding, la catégorie du spec suit. Rattrapage des lignes existantes par script
   (proposés seulement, 45 lignes réécrites — le Hub répond 429 en rafale : 1 carte / 1,5 s).
   **Effet mesuré au dry-run des bancs** : appariés **17 → 31**, hors catégorie **115 → 79**
   (23 sans banc, 27 sans identité, 160 lignes examinées) — une douzaine de candidats ont désormais un score tiers AVANT
   installation : LTX-2/2.3/2.5 (AA i2v 1153-1187), Wan2.2 A14B/5B (AA t2v 1106/949),
   FLUX.1-schnell (AA 1000), FLUX.2-dev / klein-9B / Kontext (édition, Arena 1224 / AA 1015),
   Qwen-Image-Edit-2511-Lightning (Arena edit 1235), Qwen3-TTS (AA 924), whisper-turbo
   (WER FR 6,73). ⚠ Limite connue et visible : deux variantes de taille d'une même famille
   média prennent le même Elo quand le tiers n'en publie pas (Wan 5B/A14B, Qwen3-TTS
   0.6B/1.7B) — les modalités média n'exigent pas la taille, par décision.
   `check_model_taxonomy` : l'avertissement « 66 modèles sans task » a disparu.
   Deux correctifs de `benchmark_sync` sortis de cette mesure : **la version après un POINT**
   (`FLUX.1-schnell` n'avait aucune identité, `flux-1-dev` si — un tiret contre un point) et
   la garde **add-on** (`ADD_ONS` : lora / adapter / controlnet → hors catégorie par nature),
   parce que la LoRA logo, devenue lisible, prenait l'Elo de FLUX.1 (1083). ⚠ Cette garde lit
   les IDENTIFIANTS (clé, `hf_id`), pas `name` : à la première passe, SD 1.5 et SDXL sortaient
   du banc parce que leur libellé descriptif cite « LoRA ». *Un filtre sur un texte libre
   attrape ce que le texte raconte, pas ce que la ligne est.*
4. Au passage : **`glm-ocr:0.9b` n'existe plus sur le registre Ollama** (404 mesuré ; restent
   `latest` 2,2 Go et `q8_0` 1,6 Go). Le reader le déclarait comme `ollama_id` → un pull
   échouait. Corrigé en `glm-ocr:latest`. Le modèle n'est PAS tiré sur l'hôte aujourd'hui
   (7 tags Ollama, aucun glm-ocr) : réinstallation = `ollama pull glm-ocr`.

### Suite (même jour) — 5 installations PAR LE MÉCANISME, et ce que l'épreuve a révélé

Demande de Fabien : glm-ocr, PP-DocLayoutV3, table-transformer ×2, ACE-Step 1.5 — « on teste
les mécanismes d'abord, on vérifie ensuite, on corrige ». Chemin = celui du bouton
« Installer » : `install_proposed_task` → `install_candidate` → `install_from_spec` (HF vers
`AI-models/models/<catégorie>/<famille>/`, Ollama via `/api/pull`) → sync + provenance →
retrait du candidat. **Un modèle à la fois** (le 31/08, trois installs concurrentes avaient
croisé les identités). Résultat : **5/5 installés et catalogués** — table-transformer ×2 (15 s
chacun, 0,21 Go), PP-DocLayoutV3 (12 s, 0,12 Go), glm-ocr:latest (51 s, 2,2 Go, `reader:glm-ocr`
passe téléchargé/disponible), ACE-Step 1.5 (132 s, 9,4 Go, MIT). Manifestes `huggingface__*`
écrits par la provenance, corpus régénéré.

Trois choses vues en chemin :
1. ⚠⚠ **Deux Redis sur `127.0.0.1:6379`** — dispatchée depuis un shell Django Windows, la
   première tâche est partie dans un `redis-server.exe` Windows que les workers WSL2 ne
   lisent pas, sans erreur (600 s d'attente pour rien). Broker/cache n'ont pas le résolveur
   de la base. Détail, inventaire du Redis fantôme et voie de sortie : `INFRA_WSL_VS_WINDOWS
   §Deux Redis`. **Tout dispatch se fait depuis WSL2.**
2. **La ligne installée arrivait SANS tâche** (`table-transformer-detection` : `task=None`,
   candidat `detect`) — le balayage générique d'un snapshot HF ne sait pas ce qu'un modèle
   fait. Le spec porte désormais `task`, `record_after_install` la pose (jamais par-dessus une
   tâche établie). Les 4 lignes du jour rattrapées à la main (le worker tournait avec
   l'ancien code — *un worker sans autoreload est un second dépôt de code*, 3ᵉ fois).
3. Les deux formats de poids sont tirés quand le dépôt en publie deux (`pytorch_model.bin` +
   `model.safetensors`, 115 Mo ×2 pour table-transformer) : `allow_patterns` n'est dérivé
   que d'une `composition` déclarée. Assumé pour des dépôts de 0,2 Go ; à déclarer pour les gros.
   Et la ligne Ollama `ollama:glm-ocr:latest` est typée `llm` à capacité `vision` (règle de
   découverte : seul `embedding` est distingué) quand la prospection l'avait proposée en
   `vlm` — incohérence préexistante, notée, pas traitée.

**Aucun de ces modèles n'a été CHARGÉ** (règle : jamais de charge GPU par l'instance) : la
vérification est celle du catalogue, du disque et du corpus. Le premier usage réel (reader
avec glm-ocr, composer avec ACE-Step — qui n'a pas encore de backend) revient à Fabien.
↳ *(relevé du 2026-12-26 : ACE-Step a son backend depuis le 10/11 (`bdb487518`).)*

### Suite (soir, après relance) — 4ᵉ banc MTEB branché, Open VLM ÉCARTÉ (flux mort)

**Open VLM Leaderboard — écarté, avec la preuve.** L'URL que le Space lit
(`opencompass.openxlab.space/assets/OpenVLM.json`, dans son `meta_data.py`) rend une page HTML
derrière un **certificat expiré** ; en http, 404. Le dataset `VLMEval/OpenVLMRecords` (Apache) n'est
que les prédictions BRUTES par échantillon (13 246 fichiers xlsx/json, figés en avril 2025), pas une
table. *Une source dont le seul flux est une page web n'est pas une source.* L'arène `vision`
d'Arena reste le banc des VLM ; Open VLM reviendra si son JSON réapparaît.

**MTEB — branché sans le paquet `mteb`** (`load_mteb`, source `mteb`, catégorie `embedding`,
tâche `feature-extraction`). Trois décisions qui font sa forme :
1. **Le jeu est DÉCLARÉ** (`CATEGORIES['embedding']['mteb']`), et **la première version a été
   RÉFUTÉE PAR LA MESURE** : les 5 tâches du sous-ensemble « MTEB français » (Alloprof, BSARD,
   Syntec, Mintaka, XPQA) donnaient une population de 143… dont AUCUN de nos modèles (bge-m3 2/5,
   Qwen3-Embedding et nomic v2 0/5 — seuls les contributeurs anciens les ont exécutées). Le jeu
   retenu = les tâches MULTILINGUES que nos modèles partagent et qui portent un SOUS-ENSEMBLE
   français, déclarées en (tâche, split, hf_subset) : Belebele `fra_Latn-fra_Latn`, MIRACL
   hard-negatives `fr`, Statcan `french`, AlloprofReranking `default`. Échelle NOMMÉE
   `mteb_fr_retrieval` = moyenne des `main_score` ×100 (nDCG@10 / MAP — une moyenne à NOUS,
   pas la leur). Un modèle sans les quatre n'est pas noté, jamais moyenné sur moins.
   *Un jeu de tâches se choisit sur ce que le CATALOGUE a, pas sur ce que le banc propose.*
2. **`paths.json` est périmé** (333 modèles sur 685, sans Qwen3-Embedding) : il donne la POPULATION,
   l'API GitHub (quota anonyme 60/h) ne sert qu'à résoudre les modèles de NOTRE catalogue qu'il
   ignore (marqueurs tirés du catalogue, arbre récursif par modèle, ~10 appels). ⚠ **Chemin EXACT
   par (modèle, tâche)** : une tâche peut vivre sous une autre révision que les autres (Alloprof de
   bge-m3 → 404 sous la révision de son premier chemin).
3. **Cache disque** `logs/benchmarks/mteb_scores.json` : un score est immuable par (chemin, split,
   subset). ⚠ **Un échec PASSAGER ne se met jamais en cache** — la première passe cachait `None`
   sur une coupure de proxy et le lisait ensuite « absent » (Syntec : 200 à la relecture) ; un
   modèle non lu est sauté CETTE passe et compté dans les motifs (« relancer »). JSON lu par la
   stdlib : `mteb` écrit des `NaN` que simplejson (requests) refuse.
`bge-m3` s'apparie par **ALIAS** (`ollama:bge-m3:latest` → `BAAI/bge-m3`) : `_identity` rejette la
famille d'une lettre « m3 », le modèle du RAG n'aurait jamais eu de banc. Les embeddings PROPOSÉS
(type `embedding`, sans capacités) ont désormais la catégorie `embedding` — le matin ils n'en avaient
aucune, avant ils tombaient dans `llm`.

**Décision Fabien : `qwen3-embedding:4b` (installé par le mécanisme, 51 s), PAS le 8B** — sur le
jeu français le 4B est 1ᵉʳ (70,0) et le 8B 3ᵉ (69,4 : meilleur en recherche pure Belebele/MIRACL,
nettement moins bon sur le dialogue Statcan), écart sous le pouvoir de séparation du rang, pour
le double de disque et de VRAM. ⚠ Contrôle de FONCTIONNEMENT (un `/api/embed`) laissé à Fabien :
charger 4B côté hôte est le déclencheur des crashs du soir. Bascule du RAG = `embed.py`
(`EMBEDDING_MODEL`, empreinte VRAM remesurée, `OWNER`) + réindexation par `store.py`.

**Faits pour les recommandations** (vérifiés HF / bancs) : ACE-Step 1.5 (MIT, 10 Go) prend
un **audio de référence** (colonne « Refer audio » ✅ sur toutes les variantes DiT ; modes
cover, repaint, vocal→BGM ; 50+ langues ; <4 Go VRAM annoncés). Qwen3-TTS 1.7B (Apache,
4,5 Go, FR). FLUX.1-schnell (Apache, distillé 4 pas). FastWan2.2-TI2V-5B (Apache, distillé
3 pas). Banc FR : canary-1b-v2 4,79 % / parakeet-tdt-0.6b-v3 5,38 % (CC-BY, runtime NeMo)
devant qwen3-asr 5,68 % et whisper-large-v3 6,24 % ; whisper-turbo 6,73 % ; VibeVoice-ASR
14,04 % pour 16 Go — candidat au retrait. PP-DocLayoutV3 + table-transformer : rien
d'équivalent en place (docTR = boîtes de mots ; olmOCR/GLM = VLM qui restituent un markdown
sans coordonnées) → COMPLÉMENT (régions et structure de tableau à coordonnées), pas un
remplacement.


## Session du 2026-09-03 : la COMPLÉTUDE des installés — la dernière étape n'avait pas de contrôle

**Point de départ** — le 🔚 point d'entrée laissé par l'instance bancs le 02/09 : « vérifier
les informations de l'ENSEMBLE des modèles installés (tâche, licence, VRAM déclarée vs
mesurée, backend présent) pour lister les TROUS ». Le pipeline **prospection → installation
→ app** avait un contrôle par étape, sauf la dernière :

| étape | contrôle | ce qu'il atteste |
|---|---|---|
| installation | `verify_models` | catalogue ↔ disque — l'**existence** |
| catalogage | `check_model_taxonomy` | types/sources/tâches déclarés — le **vocabulaire** |
| renvois | `check_model_declarations` | tags écrits en dur ↔ catalogue — les **liens** |
| **usage** | **`check_model_completeness` (livré ici)** | **le modèle est-il UTILISABLE ?** |

*Un modèle peut être sur le disque, catalogué, de taxonomie juste — et rester inutilisable
faute de licence connue, de VRAM crédible ou de backend. Rien ne le disait.*

**Mesure sur les 60 installés hors YOLO** (venv_linux, le runtime qui fait foi) :

> ⚠ **60, pas 62.** Le handoff annonçait « 62 lignes » à un endroit et « 61 » à l'autre — il
> était déjà incohérent avec lui-même. Périmètre revérifié : **170 au catalogue, 107
> `is_downloaded`, dont 0 `is_proposed`, dont 47 YOLO → 60.** Aucun installé n'échappe au
> rapport ; les chiffres du handoff étaient des relevés à la main, dont c'est exactement le
> défaut (`/reprise` : *un chiffre vit à UN endroit*).

| axe | n | lecture |
|---|---|---|
| sans licence | 3 | `timm/resnet18`, `ollama:glm-ocr`, `ollama:qwen3-embedding:4b`. ⚠ **pas une propriété d'Ollama** : 7 des 9 lignes Ollama portent la leur (mit, apache-2.0, gemma-terms) — ces deux-là sont des cas isolés, à renseigner à la main |
| VRAM absente | 5 | 4 enhancer + `reader:doctr` — échappent à la sélection VRAM-aware |
| VRAM **estimée** | 13 | plancher depuis les poids, en attente d'un banc |
| backend **rouge** | 2 | Qwen3-TTS et chatterbox — moteur DÉCLARÉ, runtime pip absent : **état légitime**, le grisage fait son travail |
| backend **ANGLE MORT** | 16 | ni moteur ni `backend_ref` → **aucun verdict possible** |

### La colonne `backend_angle_mort` : ce qu'elle dit, et ce qu'elle NE dit PAS

> 🔴 **RECTIFICATION le 2026-09-03 même (recadrage Fabien : « normalement le grisage est
> effectif de bout en bout »). Il l'EST.** La première rédaction de cette section affirmait
> que « 16 modèles installés ne sont signalés nulle part » : **c'est faux**, et le mot
> « angle mort » laissait entendre un trou dans la chaîne de grisage. Vérification maillon
> par maillon — `backend_missing()` → `get_registry_models` (`model_selector.py:636` ; *au 2026-10-31 : `:1004-1008`, dans `get_registry_models` `:871`*) →
> `data-backend-missing` (`wama-params.js:524` ; *au 2026-10-31 : `common/static/common/js/wama-params.js:67-71`*) → respect du marqueur serveur
> (`wama-input-match.js:93` ; *au 2026-10-31 : `:188`*) → exclusion du tirage (`model_selector.py:326` ; *au 2026-10-31 : `:630-631`*) : **la chaîne
> est complète.** Ce qui reste vrai est beaucoup plus étroit, ci-dessous.

`backend_missing()` est **permissif par construction** : pas de moteur déclaré ⇒ pas de
verdict (décision écrite en toutes lettres dans `manager.py:32-35` — exclure sur une absence
d'information viderait des lots entiers). La colonne compte donc les modèles **hors du
périmètre du verdict**, ce qui n'est pas la même chose que des modèles cassés.

**Décomposition MESURÉE des 16 — aucun n'est cassé :**

| famille | n | statut réel |
|---|---|---|
| lignes `huggingface:*` non rattachées à une app | 10 | `get_registry_models` filtre par `source` (`model_selector.py:573` ; *au 2026-10-31 : `get_registry_models`, `:871` et suiv.*) → **elles n'apparaissent dans aucun select d'app**. Poids installés pas encore attachés = ce que la table du 02/09 liste déjà comme « backend à écrire ». *(relevé du 2026-12-26 : dépassé, une ligne `huggingface:*` servie par un backend apparaît dans les apps (VibeVoice-ASR-HF, MossFormer2_SE_48K).)* |
| `composer` ×3, `reader` ×3 | 6 | **fonctionnent** — leurs apps les routent par leur propre gestionnaire de backends (audiocraft, backends du reader), antérieur à l'inventaire commun. Rien ne manque, donc rien à griser. |

### Le risque RÉEL de la permissivité — reproduit, puis BORNÉ

La permissivité a bien une conséquence, et elle se reproduit :

```
select_model(model_type='speech', vram_budget_gb=8.0)
  -> huggingface:nvidia/canary-1b-v2   backend_ref='' engine='' verdict=None
```

Un modèle **sans aucun backend** (runtime NeMo absent) gagne le tirage et échouerait au
chargement — le verdict permissif ne l'exclut pas.

**MAIS ce chemin n'a aucun appelant en production.** `select_model` exige `source` **ou**
`model_type` (`model_selector.py:293` ; *au 2026-10-31 : `:590`*) ; or les deux seuls appels qui passent `model_type`
passent AUSSI une source — `assistant_engine.py:226` et `llm_utils.py:150` *(au 2026-10-31 :
`assistant_engine.py:478`, `llm_utils.py:196`)* disent tous deux
`select_model('ollama', model_type='llm', …)`. → **risque LATENT, pas actif.**

> 🔴 **PRÉCISION du 2026-09-03** (Fabien : « la vocalisation est en place. C'est un trou dans
> l'appel du modèle ? »). Ma formule « n'est câblé nulle part » était vraie des APPELANTS mais
> laissait croire que les surfaces n'existaient pas. **Elles existent et fonctionnent.**
>
> Chaîne tracée : `views.kokoro_tts` → `views._tts_via_service` →
> `common/tts/service_client.tts_via_service(text, ASSISTANT_TTS_ENGINE, …)` — où
> `ASSISTANT_TTS_ENGINE` (`common/tts/constants.py:25`) est une **constante déclarée**
> (`kokoro-onnx`, commutable par `WAMA_ASSISTANT_TTS_ENGINE`), avec repli en-process si le
> service est indisponible.
>
> **Donc : la vocalisation NE CONSULTE PAS le registre** — elle nomme son moteur. Or le mode
> `source=None` a été ajouté le **2026-08-31** en désignant « vocalisation de l'assistant »
> comme sa PREMIÈRE surface cible (`model_selector.py:286-289`) : le câblage n'a pas suivi.
> **C'est un portage non fait, pas une absence de surface** — exactement l'hypothèse de
> Fabien (« une mise à jour du fonctionnement qui n'a pas été portée partout »).
>
> ⚠ **Ce n'est pas un oubli à rattraper mécaniquement.** Le service TTS tient **UN modèle
> CHAUD** — c'est sa raison d'être (chargement ONNX mesuré 3,3 s contre 87,9 s pour le `.pt`).
> Un tirage par requête provoquerait des bascules de modèle et détruirait précisément la
> latence que ce service existe pour garantir. Ce qui pourrait légitimement venir du registre,
> c'est **le choix du moteur à garder chaud** (une fois, au démarrage du service), pas une
> sélection par appel. **Arbitrage Fabien, non tranché ici.**
>
> ✅ **Tranché le 2026-10-28** (`REMOVAL_LEDGER` R184 ; noté le 2026-10-31) : le moteur de la voix
> de l'assistant est un réglage DURABLE du compte (`assistant/params.py` : `voice_model`), « auto »
> tirant par le catalogue le plus rapide en temps réel dans la langue du profil
> (`common/tts/assistant_voice`) ; `ASSISTANT_TTS_ENGINE` et `WAMA_ASSISTANT_TTS_ENGINE` sont
> retirés (`common/tts/constants.py:17-20`).

### Le seul constat sans réserve : `table-transformer` n'est relié à rien

**`table-transformer` ×2 porte `backend_ref = ''` et `composition = {}`** alors que son
backend est écrit et testé sur les poids réels (B2 n°1, `0fcd6f3d`). Le chantier ⑤ du handoff
annonçait « `backend_ref` posé EN BASE — une réinstallation le perdrait » : **il n'y est
déjà plus.** La voie déclarative durable n'est pas un confort, c'est ce qui relierait le
modèle au backend qu'on vient de lui écrire.

Reste un cas d'une autre nature, `timm/resnet18` — ci-dessous.

### 🔴 `MODEL_SIZE_PRESETS` n'est NI un résidu NI un doublon — je m'étais trompé deux fois

> **RECTIFICATION n°2 du 2026-09-03** (Fabien : « c'est important, je pense que c'est un
> résidu. Il faut investiguer en profondeur… on ne suppose pas »). L'investigation **réfute
> mon propre constat précédent**, qui annonçait « deux sources du même chiffre » et « 1
> désaccord réel ». Les deux affirmations étaient fausses.

**Ce que la table EST**, lu au code (`memory_manager.py:64-143` ; *au 2026-10-31 : `MODEL_SIZE_PRESETS` `:108`* — fichier créé le 2026-01-29) :
un registre de **VRAM d'exécution MESURÉE** de pipelines diffusers, indexé par **FAMILLE**
(`'flux'`, `'mochi'`, `'cogvideox'`…), avec la provenance de chaque valeur en commentaire —
Qwen-Image 38 Go *mesurés au journal worker le 29/07*, CogVideoX « 20.34 GiB allocated by
PyTorch » relevé dans `logs/celery-gpu.log.3`. **Ce ne sont pas des valeurs supposées.**

**Elle est ACTIVEMENT consommée** — chemin porteur, pas dormant :
`imager/backends/*.py` → `MemoryManager.apply_strategy_for_model(model_type='mochi')` →
`get_strategy_for_model` → `MODEL_SIZE_PRESETS` → choix FULL_GPU / MODEL_OFFLOAD /
SEQUENTIAL. C'est la décision d'**offload**, pas la sélection de modèle.

**Ce n'est donc pas un doublon d'`AIModel.vram_gb`** — les deux répondent à des questions
différentes, et l'architecture le DIT explicitement
(`imager/utils/model_config.py:396-414`) :

| | rôle | granularité | autorité |
|---|---|---|---|
| `imager/utils/model_config.py` (manifeste, ingéré au catalogue par `_discover_imager_models`) | budget de sélection/UI | **par id de modèle** | 🔴 « **C'EST ICI QUE LE CHIFFRE FAIT FOI** » |
| `MODEL_SIZE_PRESETS` | stratégie d'offload au chargement | **par famille** | « heuristique de repli… ne peut donc PAS écraser le manifeste » |

**Et un garde de cohérence existe déjà** — `_check_vram_consistency()` compare les deux à
chaque import et journalise l'écart (seuil `> 4.0` Go, parce qu'une variante s'écarte
légitimement de sa famille). **Mesuré ce jour : `VRAM_DRIFT == {}`** — il ne signale rien.

**Mon « désaccord réel » n'en était pas un** : `ltx-video-13b-0.9.8-distilled` → manifeste 14,
preset 18. L'écart vaut **exactement 4,0** ; le seuil est `> 4.0` → non signalé, *par
construction*. Et c'est correct : le preset 18 décrit la **13B pleine**, le manifeste 14
décrit la **distillée** — le manifeste est plus précis, exactement comme documenté. La
variante fp8 tombe d'ailleurs pile (8 vs 8,0), grâce à la clé `'distilled-fp8'` ajoutée pour
ça. *J'avais confondu « les deux chiffres diffèrent » avec « ils se contredisent ».*

**Le SEUL résidu trouvé, et il est minuscule** : `fits_full_gpu()`
(`memory_manager.py:163` ; *au 2026-10-31 : `:401`, toujours sans consommateur*) n'a **aucun consommateur** — vérifié sur tout le dépôt, seule sa
définition existe. `preset_vram_gb()`, lui, n'est appelé que par le garde de cohérence.
*Ironie : ma première rédaction citait `fits_full_gpu` comme « le consommateur » de la table.
Il ne consomme rien.*

**Ce qui reste ouvert, et qui est une vraie question de conception** (pas un défaut) : la
décision d'offload passe par une clé de FAMILLE écrite dans le code plutôt que par le
catalogue. Rien n'oblige à ce qu'elle y reste — mais la converger suppose que le backend
sache retrouver sa ligne de catalogue au moment du chargement. **Arbitrage, non tranché ici.**

### Un modèle de la liste n'en est pas un : `timm/resnet18` est une DÉPENDANCE

Il sort dans trois axes à la fois (sans tâche, sans licence, angle mort) et ce n'était pas un
résidu, contrairement à ce que j'avais d'abord écrit. Son `extra_info` le dit :
`path = AI-models/models/vision/**table-transformer-detection**/models--timm--resnet18.a1_in1k`,
`family = table-transformer-detection`. C'est le **backbone** que le snapshot de
table-transformer tire avec lui — et la découverte le catalogue comme un modèle AUTONOME.

Il n'a donc ni tâche ni licence **parce qu'il n'est pas un modèle offert à l'utilisateur**.

#### La CAUSE, identifiée (rappel de convention par Fabien : « un modèle va dans la partie modèles, le backbone reste dans le cache HFHub »)

La convention énoncée est la bonne, et **elle est déjà écrite** — `ROADMAP §5b` (« Fix durable
systémique », design validé le 2026-06-17, toujours ✅ *(relevé du 2026-12-26 : soldé pour l'essentiel le
14/09, 0 mutation d'environnement et aucun snapshot étranger.)* ) distingue mot pour mot les **modèles
principaux** (catégorisés via `cache_dir=`) des **sous-dépendances transitoires** (« t5, bert,
tokenizers tirées en interne par un pipeline, PAS dans le catalogue, partagées ») qui doivent
aller dans le cache partagé. `resnet18` est exactement une sous-dépendance transitoire.

**Réponse à « y a-t-il une raison légitime ? » : NON — c'est une erreur de routage**, et elle
est mesurable : le fichier existe **AUX DEUX endroits**
(`AI-models/cache/huggingface/models--timm--resnet18.a1_in1k`, la place légitime, **et**
`AI-models/models/vision/table-transformer-detection/models--timm--resnet18.a1_in1k`).

**L'installeur n'est PAS en cause** : `model_installer.pull_hf_model` utilise
`snapshot_download(cache_dir=…)` « **SANS muter `HF_HUB_CACHE` global** » (sa docstring le dit,
et la dispersion est la raison invoquée) — et il ne tire qu'un dépôt.

Le coupable est le **chargement** : `common/backends/table_transformer_backend.py:90` *(ligne du
03/09 ; la mutation est retirée, commentaire du retrait `:101-106`)* fait
`os.environ['HF_HUB_CACHE'] = cache_det` avant l'import transformers. Table Transformer est un
DETR dont la config déclare un **backbone timm** ; celui-ci se résout par le hub, donc atterrit
dans `HF_HUB_CACHE` — c'est-à-dire dans le dossier du modèle principal. *La mutation d'env est
globale au processus : la dépendance suit le modèle dans son dossier.*

Ce n'est pas une faute du backend : il applique **à la lettre** la règle transitoire de
`AGENTS.md` (« path d'abord, env vars ensuite, import après »), dont la règle elle-même dit
qu'elle est TRANSITOIRE et que la cible est `cache_dir=` seul + `HF_HOME` posé **une fois au
démarrage**. `resnet18` est donc **une nouvelle occurrence d'un défaut connu, conçu et non
corrigé**, pas une découverte isolée.

⚠ **Ne PAS supprimer le dossier pour « nettoyer »** : le backend charge avec
`local_files_only=True` et `HF_HUB_CACHE` pointant là — le retirer sans corriger le routage
peut casser le chargement. L'ordre est : poser `HF_HOME` au démarrage et retirer la mutation
per-modèle (ROADMAP §5b), *puis* nettoyer, *puis* purger la ligne de catalogue.

✅ **Soldé** *(noté le 2026-10-31, mesuré)* : la mutation est retirée le 2026-09-03
(`table_transformer_backend.py:106` — « PAS de `os.environ['HF_HUB_CACHE'] = cache_det` ici » ;
`_cache_dir_for` `:37`) ; budget de mutations à 0 et aucun snapshot étranger au 2026-09-14
(`AGENTS.md` §« Ajout d'un nouveau modèle AI », `tests_hf_cache_routing`, `check_model_layout`).

**La ligne de catalogue est un SYMPTÔME, pas la maladie** : la découverte balaie
`AI-models/models/` et y trouve un snapshot ; elle a raison de le voir. Si le backbone était
resté au cache, aucune ligne n'aurait été créée — c'est bien le routage qu'il faut corriger,
pas la découverte. (C'est l'un des 2 « sans tâche » de `check_model_taxonomy`.)

### « Déclarée vs mesurée » : DEUX boucles, dont une seule est ouverte

> 🔴 **RECTIFICATION le 2026-09-03 même (question Fabien : « la boucle VRAM n'est pas déjà
> refermée ? »). SI — celle qui compte l'est.** Ma première rédaction parlait d'« une boucle
> ouverte » sans dire laquelle, ce qui laissait croire à un défaut du gouverneur. Il y a deux
> boucles distinctes :
>
> | boucle | état | chemin |
> |---|---|---|
> | **réservation (runtime)** | ✅ **FERMÉE** | `_wrap_load` mesure → `reserve_vram` → registre Redis → `get_free_vram_gb` borne le tirage → libération au déchargement |
> | **persistance au catalogue** | ouverte | la mesure n'est jamais réécrite dans `AIModel.vram_gb` |
>
> **RECADRAGE Fabien (2ᵉ passe) — et il tranche la question que je laissais ouverte** :
> « La persistance au catalogue n'est pas une boucle VRAM, c'est de l'**information sur la
> consommation VRAM**. Si l'info ne peut être tirée, une estimation se fait à partir de la
> taille des poids, sinon ça bloque le fonctionnement. **Idéalement, au chargement, on
> devrait constater la VRAM réelle et la consigner à la place de `vram_estimated`.** »
>
> C'est la bonne formulation, et elle rend ma présentation (« boucle ouverte ») doublement
> fausse : ce n'est pas une boucle, et l'estimation depuis les poids n'est pas un pis-aller
> subi mais **le comportement voulu en l'absence de mesure** (sans elle, `vram_gb=0` valait
> « inconnu » et le curseur de qualité traitait ces modèles au pire coût — cf.
> `model_selector.py:200`).
>
> **Réponse à « ce n'est pas le cas ? » : non, ce n'est pas fait.** La mesure au chargement
> EXISTE (`base.py::_wrap_load` → `_measured_vram_gb`) mais elle ne va qu'au gouverneur
> (`reserve_vram`, ligne Redis à TTL) ; **aucun chemin ne la réécrit dans `AIModel.vram_gb`
> ni n'efface `extra_info['vram_estimated']`** — vérifié sur les 275 occurrences de
> `vram_gb` du dépôt. ⚠ Et `model_sync.py:185` réécrirait `vram_gb` depuis la découverte à
> chaque synchro : la consignation devra donc soit passer par une clé « collante »
> d'`extra_info` (le mécanisme existe déjà, `model_sync.py:276`), soit être réappliquée
> après sync. **Le geste reste à faire ; il est désormais SPÉCIFIÉ.**
>
> 🔄 **2026-09-14 (soir) — CONSIGNATION FAITE, « à la place » PAS ENCORE.** La mesure au chargement
> est rendue au catalogue par la voie « clé collante » ci-dessus : `extra_info['vram_measured']`
> ({last_gb, max_gb, n, at} — et depuis le 2026-12-10 `recent`, les `MEASURE_WINDOW` = 5
> dernières mesures, dont `max_gb` est le maximum : un pic pollué par un chargement concurrent
> restait compté pour toujours, Whisper large-v3 à 15,29 Go pour 3,66 réels, lot #3871 en
> attente sans fin), via `resource_governor.record_measured_vram` →
> `model_manager.persist_measured_vram` (10 min) → `ModelSyncService.persist_measured_vram` ;
> `vram_gb` n'est pas écrit (la synchro le réécrirait). `check_model_completeness` sort un modèle
> mesuré de l'axe `vram_never_measured` et relève `vram_under_declared` (axes traduits en bloc le
> 2026-09-20). 🔄 *(relevé du 2026-12-26 : l'accès au coût mesuré passe par la cascade commune depuis le
> 13/11 (`40d75bdfa`) ; reste le filtre de budget du tirage, qui lit encore `vram_gb`.)* **Reste de
> l'intention** : que la
> mesure serve À LA PLACE de l'estimation là où `vram_gb` est LU (budget du tirage, coût du curseur,
> `model_selector.py`) — non branché, décision posée à Fabien le même soir.
>
> 🔄 **2026-09-19 (soir) — le POIDS PAR COMPOSANT rejoint la mesure, même voie.** Décision A de
> Fabien (16/09) : deux chiffres par modèle. Le premier — poids lus dans les FICHIERS, sans charger —
> est écrit en clé collante `extra_info['weights']` ({components, total_gb, largest_gb, source,
> variants/unresolved, signature, at}) par `ModelSyncService.persist_weights` (après chaque
> `full_sync`, beat `model_manager.persist_weights` 1 h) : `installed_snapshots()` → `local_inventory`
> → `components_for_spec` — le MÊME lecteur que l'installation, la composition déclarée tranchant les
> rôles. Provenance de `vram_gb` marquée (`vram_provenance`). Cascade « mesuré → source → estimé »
> au tirage : toujours ⏳ (détail `PROJECT_STATUS §PALIER 2026-09-19 (soir) « CHANTIER A »`).

Ce qui reste factuel :

La mesure EXISTE : `common/backends/base.py::_wrap_load` encadre chaque `load()` réussi et
calcule l'empreinte réelle (`_measured_vram_gb`). Mais elle part **au gouverneur de
ressources** — `reserve_vram(owner, gb)`, une ligne Redis **à TTL**, transitoire par
construction — et **rien ne la rend au catalogue** : aucun chemin n'écrit `AIModel.vram_gb`
depuis une mesure (les seules affectations trouvées sont des paramètres de smoke et la
`total_memory` de la carte, qui est la capacité du GPU, pas l'empreinte d'un modèle).

Conséquence : **`vram_estimated=True` ne se lève jamais tout seul.** Les 13 lignes estimées le
resteront, quel que soit le nombre de fois où ces modèles ont tourné. *L'information est
produite à chaque chargement puis jetée.* Refermer la boucle (le gouverneur rend l'empreinte
au catalogue, qui efface le marqueur) est le geste qui rendrait l'axe mesurable — **non fait
ici**, il touche `base.py` et `resource_governor`, hors périmètre de session.

### ⚠⚠ Le verdict de backend est VENV-DÉPENDANT (mesuré, pas déduit)

Depuis le raffinement `missing_packages()` de l'inventaire (`be6085da`, « l'inventaire
n'annonce que l'EXÉCUTABLE »), `known_engines()` ne rend que les moteurs dont le runtime pip
est présent **dans le venv courant**. Le même appel, sur le même catalogue, à la même
seconde, a rendu :

- depuis **venv_win** : `kokoro-onnx` MANQUANT → Kokoro-ONNX faussement rouge (3 rouges) ;
- depuis **venv_linux** : `kokoro-onnx` PRÉSENT → Kokoro-ONNX vert (2 rouges).

**venv_linux fait foi** (les workers y tournent). Le rapport nomme donc son venv en en-tête :
*un rapport de grisage sans son venv ne veut rien dire.* Même famille que
`manifest_export --check`, dont le corpus est extrait par `importlib.metadata`.

### Ce que le contrôle ne fait PAS, délibérément

- **Il ne re-contrôle pas la TÂCHE** : `check_model_taxonomy` en est propriétaire (il la
  confronte à l'énumération déclarée). Le rapport la rappelle en une ligne et renvoie —
  deux contrôles de la même chose finissent par se contredire.
- **Il ne garde rien (exit 0 toujours).** Aucun de ses constats n'est interdit : un backend
  écrit dont le runtime attend un GO humain est légitime, une VRAM estimée est un plancher
  honnête. *Un gate rouge en permanence se relit comme la normale* — le défaut que
  `/reprise` documente sur son attendu de suite de tests. C'est une CARTE DE DETTE.
- **Il replie les ~47 lignes YOLO** (même forme, déclarées en famille) : les déplier noierait
  les trous réels. `--yolo` les montre.

**Effet de bord utile** : `vram_estimated` était ÉCRIT par la découverte (`model_registry`)
et **relu par personne** — le marqueur « une vraie mesure la remplacera » ne désignait aucune
liste. Il en a une.

**Livré** : `check_model_completeness` (+ `--json`, `--yolo`) et 7 tests
(`tests_completeness.py`) — dont un qui protège la décision « ce contrôle ne garde rien » et
un qui sépare *rouge* (on sait qu'il manque un backend) d'*angle mort* (on ne sait rien) :
les fondre en un seul compte ferait disparaître le second, le plus coûteux.

## Session du 2026-09-19 : UNE seule route d'installation — la route de l'assistant est celle du bouton

**Demande de Fabien** : *« si la route de l'assistant existe mais ne suit pas la route de
prospection, peut-être quelque chose à aligner »*, puis validation du plan. Le principe tenu :
*l'assistant prend les mêmes verbes que le bouton*, et l'enrichissement se fait AVANT
l'installation, **sur le candidat**, comme le jugement de confiance.

### Ce que la mesure a trouvé (avant de toucher au code)

L'endpoint `api_prospect_install` avait **quatre** entrées, dont deux NUES :

| entrée | garde d'espace | candidat | exécution | appelants MESURÉS |
|---|---|---|---|---|
| `model_id` (bouton « Installer ») | ✅ | ✅ | Celery | `index.html` ×2 (dont le forçage) |
| `catalog_key` (modèle d'app non téléchargé) | ✅ | — (ligne du catalogue) | Celery | `index.html` ×1 |
| **`spec` (descripteur nu)** | ❌ | ❌ | **SYNCHRONE** | **aucun** |
| **`source: 'yolo'` (nom de poids)** | ❌ | ❌ | **SYNCHRONE** | **aucun** (1 test) |

Et la garde d'espace vivait **dans la vue** (`views._garde_espace_disque`) : le futur outil de
l'assistant ne l'aurait pas appelée. *Une garde qui vit dans une vue ne protège que cette vue.*

### Ce qui change

1. **`model_installer.request_install(model_key, force=…, variant_ref=…, variant_file=…)`** —
   corps UNIQUE du geste « Installer » : choix de variante persisté, garde d'espace,
   idempotence (un re-clic REJOINT l'installation en cours), dispatch Celery. La vue n'est plus
   qu'une traduction en HTTP (155 → 64 lignes), et `reason` → code : `not_found` 404,
   `already_downloaded`/`not_installable`/`unknown_variant`/`no_install_location` 400,
   `insufficient_storage` **507 forçable**.
2. **La garde déménage** : `views.MARGE_DISQUE_GO` / `_garde_espace_disque` →
   `model_installer.DISK_MARGIN_GB` / `disk_space_guard` (corps repris tel quel ; identifiants
   à l'anglais, clé de payload `raison` → `reason` — aucun consommateur JS ne la lisait, le 507
   ne lit que `error` et `force_possible`).
3. **L'entrée `spec` nue DISPARAÎT** (400 avec le motif). `install_from_spec` reste le pilote
   INTERNE des deux tâches Celery — il n'est plus une porte publique.
4. **Le raccourci YOLO devient une PROPOSITION** : `prospector.seed_yolo_candidate(name)` écrit
   un candidat (tâche déduite du suffixe par `yolo_task_of` — `-seg` → `segment`, *le
   sous-dossier d'installation et la tâche déclarée sont un seul fait*), poids relevé par un
   HEAD (`yolo_asset_gb`, sinon la garde refuserait « taille indéterminable » un fichier de
   20 Mo), validation du nom déléguée au driver (`pull_yolo_weights(dry_run=True)`). Puis la
   route commune.
5. **Les deux verbes de l'assistant** (`wama/tool_api.py`) : `search_models` = `seed_hf_search`
   (`seed_named_search`, Ollama compris, depuis le 2026-12-04 ; écrit des PROPOSITIONS), `install_model` = `request_install`. Gardés `model_manager` dans
   `TOOL_APP_OVERRIDE` — ce que son commentaire annonçait depuis le 11/09 (« une future action
   d'écriture serait gardée `model_manager` »). ⚠ `prepare_install_spec` **n'a pas à exister** :
   le spec est celui du candidat ; un outil qui en fabriquerait rouvrirait l'entrée nue.
6. **Le scout entre par la même porte** : `prospector.seed_candidate_from_manifest(manifest)` +
   `run_scout.py --seed-candidate`. Ses capacités JUGÉES (model_type, task, composition)
   mouraient dans `wama-dev-ai/outputs/` et l'installation les redécouvrait depuis la carte.
   Refus si le manifeste ne valide pas ou n'a pas de `model_type` : un candidat sans catégorie
   n'est pas installable.
7. **L'integrator juge la LIGNE** : `run_integrator.py --candidate <clé>` extrait le manifeste
   de la base (`extract_model`) au lieu de lire un fichier. Mesuré sans LLM :
   `proposed:hf:Lightricks/LTX-2.5` → kind `model`, `capabilities.task=image-to-video`,
   `provenance.is_proposed=true, proposal_kind=new`. *Un fichier déposé à côté se périme dès que
   le candidat est rafraîchi, réévalué ou rejeté ; la ligne est l'objet que le bouton installera.*
8. **La tâche du candidat Ollama voyage** jusqu'à la provenance (`record_provenance` reçoit
   `spec.task`) : seule la branche HF en bénéficiait, et la découverte générique d'un tag Ollama
   ne devine pas ce qu'un modèle FAIT.

**Tests** : 19 dans `RouteUniqueDInstallationTest` — le descripteur nu refusé sans appeler le
driver, la garde qui refuse AVANT d'engager le téléchargement, le 507 forçable, le nom YOLO qui
devient un candidat avec sa tâche puis part par la même route, un nom inventé refusé sans rien
écrire, la clé inconnue, le déjà-téléchargé, le re-clic qui rejoint, les deux verbes de
l'assistant (mêmes corps, chiffres du refus d'espace, gating `model_manager`), le manifeste de
scout devenu candidat installable (composition transportée), et le manifeste sans type refusé.

### Même jour — tâche → catégorie ne se dit plus qu'à UN endroit (point 4 du chantier)

**Mesure avant** : `prospector` portait DEUX tables (`_HF_TAG_TASK` tag→tâche, `_TASK_MODEL_TYPE`
tag→catégorie) que la **même brique** lisait en parallèle de celles du catalogue —
`select_model_id` par `_TASK_MODEL_TYPE` (dans `model_selector`), `get_registry_models` par
`models.model_type_for_task`. Confrontées avant de toucher à quoi que ce soit :

| | résultat |
|---|---|
| tags où les deux tables **s'accordent** | **9 / 12** |
| tags en **désaccord** | **0** |
| tags que seule la prospection connaissait | 3 (`image-text-to-text`→vlm, `image-text-to-video`, `text-to-audio-video`→diffusion) |
| **nos tâches que seule `model_type_for_task` connaissait** | **20 / 26** — pour elles, la borne par catégorie de `select_model` ne s'activait **pas** |

Et `_HF_TAG_TASK` déclarait déjà les rattachements exacts des 3 tags composites
(`image-text-to-text`→`captioning`, `image-text-to-video`→`image-to-video`,
`text-to-audio-video`→`text-to-video`). **Rien à inventer : un déménagement.**

**Livré** : `models.PLATFORM_TAG_ALIASES` (les 3 rattachements, avec leur justification et la
réserve écrite pour `text-to-audio-video` — WAMA ne nomme pas encore la sortie audio+vidéo
CONJOINTE), lu par `canonical_task` ; nouveau `models.wama_task(tag)` = la tâche NÔTRE ou
**None** (`canonical_task` rend l'entrée inchangée quand elle est inconnue — ce qu'il ne faut
pas écrire en base) ; les deux tables du prospector **supprimées**, `hf_task_to_wama` garde ses
seules branches utiles (les 3 tags HF plus GROSSIERS que nous : `image-to-image`,
`image-to-text`, `text-to-audio`, départagés par les tags de la carte) ; `model_selector` et
`apply_recommendations` lisent la table du catalogue.

**Au passage** : `capabilities['tasks']` (les métiers SECONDAIRES) entre au vocabulaire canonique.
Il était **écrit** par la découverte (13 lignes imager, les TI2V) et **lu** par
`benchmark_sync._local_categories` — qui donne un banc PAR métier — sans figurer dans
`CANONICAL_CAPABILITIES` : un audit de capacités ne le reconnaissait pas. `check_model_taxonomy`
le contrôle désormais comme `task` (même taxonomie) et signale un modèle multi-métiers dont les
tâches ne retombent **pas** sur la même catégorie — aucun cas aujourd'hui (3 modèles
multi-tâches, tous `diffusion`), la garde existe pour que le premier soit VU. Relevé vert :
*16 déclarations sur 4 tâches, catégories homogènes.*
⚠ Renommé au passage : `TACHES_CONNUES_NON_PORTEES` → `PLATFORM_TASKS_NOT_CARRIED` (identifiant
de code français préexistant).

**🔚 Décision qui reste à Fabien** : `zero-shot-object-detection` (détection en **vocabulaire
ouvert**) est listé dans `PLATFORM_TASKS_NOT_CARRIED`, donc `LocateAnything-3B` — installé et
catalogué — n'a **aucune** tâche, et sort de toute sélection comme de tout banc. Deux voies : le
ranger en `detect` (il détecte, mais on perd « le vocabulaire est ouvert », qui est justement son
intérêt pour le detector), ou déclarer la tâche. Rien n'est tranché ici.
✅ **Tranché le 2026-10-07** (décision de Fabien, route F4b ⑤ ; noté le 2026-10-31) : la tâche est
DÉCLARÉE — `ModelTask.ZERO_SHOT_OBJECT_DETECTION` (`model_manager/models.py:59-68`) ;
LocateAnything porte sa tâche.

### Même jour — les 22 lignes CLOUD n'entraient dans AUCUN banc (et rien ne le disait)

Reste consigné « relancer `sync_benchmarks` pour apparier les lignes cloud ». **Le relancer ne
suffisait pas** : mesuré après une passe complète, **0 des 22 lignes cloud** portait un
`benchmark_index`, et aucune n'apparaissait dans les trois listes du rapport (appariées /
non appariées / sans identité). Elles n'étaient pas *mal* classées : elles n'étaient pas
**examinées**.

**Cause** — `synchronize()` bornait son queryset à `is_downloaded=True | is_proposed=True`.
`is_downloaded` voulait dire « utilisable ici », ce qui était vrai tant que tout était local ;
depuis que le **cloud est une source de découverte du registre** (`8e73ac26`, ce chantier), un
modèle servi par une clé d'API est utilisable **sans aucun poids sur cette machine**. Leur
catégorie de banc, elle, était correcte depuis toujours (`_local_categories` rend `['llm']` pour
`anthropic:*` comme pour `albert:*`) — le filtre les écartait avant qu'on la calcule.
⭐ *Une ligne exclue du queryset ne disparaît pas d'un compteur : elle disparaît de la question.*
C'est le défaut que le garde-fou « les quatre issues sont EXHAUSTIVES » (01/09) visait, un cran
plus haut que là où il regardait.

**Corrigé** : `Q(is_downloaded=True) | Q(execution='cloud', is_available=True) | Q(is_proposed=True)`.
Une ligne cloud **retirée** (`is_available=False` — `retire_unlisted` la MARQUE pour garder son
historique) reste dehors : la noter reviendrait à classer un modèle qu'on ne peut plus appeler.

**Mesure après, sur le catalogue réel** : **34 → 48 appariés**, dont **14 lignes cloud** —
8 Claude (`arena_elo_text` : opus-4-6 à 1497,5, fable-5 à 1492,6, sonnet-4-6 à 1458,3…) et
6 Albert (`aa_intelligence_index` pour gemma-4-31b 15,4 et ministral-3-8b 5,5 ;
`mteb_fr_retrieval` 69,37 pour qwen3-vl-embedding ; `open_asr_wer_multilingual_fr` 6,237 pour
whisper-large-v3). Les 8 restantes sont attendues : 3 modèles **trop récents** pour les
leaderboards (fable-5-1, opus-5, sonnet-5), `claude_code:default` (le fournisseur choisit le
modèle — jamais appariable par nature), et 4 dont l'identité n'est pas lisible.
**Effet sur le tirage** : jusqu'ici la sélection d'un modèle cloud ne reposait que sur l'a priori
(`quality_index`) ; l'étage « banc tiers » de l'échelle des signaux lui répond enfin.

**Tests** : 2 dans `ComptageDesBancsTest` — un modèle cloud non téléchargé est examiné ET noté ;
un modèle cloud retiré reste hors de la passe.

## Session du 2026-09-23 : la chaîne COMPLÈTE derrière « Prospecter », et quatre défauts trouvés en la relisant

**Demande de Fabien** : les crashs hôte sont résolus (alimentation remplacée le 21/09,
`PROJECT_STATUS §NOTE 2026-09-21`) — remettre la chaîne entière sur le seul bouton
« Prospecter », puis vérifier pourquoi l'évaluation et la mesure ne s'appliquent pas à tous les
modèles (cas FastWan).

### Ce que font les trois boutons (relu au code)

| bouton | tâche | périmètre | ressource |
|---|---|---|---|
| **Prospecter** | `prospect_ollama` + `seed_hf_candidates` (synchrone), puis **`_enqueue_after_prospect`** *(devenu `prospector.enqueue_after_prospection` le 2026-10-10)* | écrit des candidats `proposed:` | réseau |
| **Mesurer la performance** | `sync_benchmarks_task` (indicateur 3, bancs TIERS) | installés + cloud + proposés | réseau, file `default` |
| **Évaluer la confiance** | `assess_proposed_task` (indicateur 1, jury LLM) | candidats `new` **sans** confiance | GPU (Ollama hôte), file `gpu` palier basse |

**Livré** : `views._enqueue_after_prospect` *(devenu `prospector.enqueue_after_prospection`, `services/prospector.py:1749`, le 2026-10-10 — noté le 2026-10-31)* — « Prospecter » enchaîne `sync_benchmarks_task.si() |
assess_proposed_task.si()` : le jury part **après** les bancs, parce qu'il les LIT
(`_benchmark_line`) ; deux `.delay()` côte à côte l'auraient fait juger des candidats encore
sans banc. Gardes : réglage `PROSPECT_ASSESS_AUTO` (**défaut 1** désormais, `=0` le détache),
jamais sous `WAMA_GPU_SAFE_MODE`, jamais sur une passe vivante. L'état TERMINÉ d'une passe
précédente est effacé du cache avant l'enfilage (le suivi d'écran le lisait comme la fin de la
nouvelle). L'écran suit le jury après « Prospecter » (`mmFollowAssess`, extrait de
`mmRunAssess`). 4 tests `ProspectChainTest`.

### « L'évaluation ne s'applique qu'aux prospectés » — c'est voulu

La confiance est celle d'une **proposition** (§F4b de la ROUTE, « les TROIS indicateurs ») : un
modèle installé n'est plus proposé, il n'a rien à juger. Ce qui s'applique à TOUS, c'est la
performance — et elle s'y applique : `synchronize()` examine installés, cloud et proposés. Ce
qui manque à un installé est ailleurs : la **mesure INTERNE** (étage 3 de l'échelle des signaux,
`services/bench.py`), qui n'a de protocole que pour `text-generation` et le légendage — rien
pour la vidéo — et aucun bouton.

### Cas FastWan : pourquoi aucun banc

- `imager:fastwan-2.2-ti2v-5b` : examiné, identité `('fastwan', (2,2), 5.0)`, **non apparié** —
  aucun leaderboard ne classe FastWan (AA et Arena classent « Wan 2.2 5B »). Normal : une
  distillation DMD n'a pas la qualité de sa base, lui prêter l'Elo de Wan serait une précision
  fausse.
- `huggingface:FastVideo/FastWan2.2-…` : **doublon** de la ligne imager (mêmes poids), sans
  capacités donc hors catégorie. Retiré à la main le 16/09, **revenu** : `sync_models` sans
  `--clean` ne retire jamais rien, et la ligne recréée par un worker encore sur l'ancien code
  est restée. **Corrigé à la source** : `ModelSyncService._drop_superseded_snapshots`, appelé
  à chaque `full_sync` sur découverte complète — une ligne du balayage générique
  (`extra_info.hf_snapshot`) absente de la découverte ET dont le `hf_id` est porté par une ligne
  découverte est RELEVÉE (supprimée). 3 tests `SupersededSnapshotTest` (dont les deux
  contre-épreuves : snapshot non réclamé gardé, découverte incomplète ne retire rien). Appliqué
  au catalogue réel depuis WSL2 : 1 ligne retirée.

### Deux défauts trouvés en chemin

1. **La « Concurrence » d'un candidat se calculait par CATÉGORIE** : `Wan2.2-TI2V-5B` (vidéo)
   affichait « Stable Diffusion XL, FLUX Logo Design LoRA, FLUX.1-dev », et le **jury le jugeait
   contre ce référentiel**. Le docstring de `best_installed` le disait depuis le 01/09 (« reste
   su et non corrigé »). → `best_installed(model_type, task=)` restreint au métier
   (`capabilities.task`/`tasks`, vocabulaire canonique ; lot vide = aucun concurrent, sans repli
   sur un autre métier) ; la prospection HF et le contexte du jury HF passent la tâche. Les
   candidats existants gardent leur ancien texte jusqu'au prochain balayage.
2. **Faux appariement Arena** : le candidat **5B** portait l'Elo d'arène de `wan-v2.2-a14b`
   (1131). `_identity` ne lisait pas « A14B » (taille ACTIVE seule publiée) → taille inconnue →
   compatible avec toute taille (règle média). → la taille active sert quand aucune taille totale
   n'est publiée (`35b-a3b` garde 35). Mesuré après : le 5B garde l'AA 950 et perd l'Elo d'arène
   du 14B ; le candidat A14B garde les deux.

### FastWan ou Wan 2.2 TI2V 5B ?

Même architecture (transformer 5 Md + encodeur UMT5 5,7 Md + VAE, `weights.total_gb` 22,5),
donc **même VRAM** : pic en déchargement ≈ 10,6 Go, pic plein ≈ 22,5 Go
(`memory_manager.model_footprint_gb`, mesuré ce jour sur la ligne imager : 10,58 / 22,52, provenance
`source` — la marge d'activations est hors du pic depuis `330c33af`). Les pics par composant et
par précision (`peaks_for_precision`) ne départagent donc pas les deux : ils changent la
faisabilité des gros modèles vidéo face à la carte, pas l'écart entre ces deux-là. La différence est
**vitesse contre fidélité** : 3 pas DMD contre ~50 pas. Le backend (`WanVideoBackend`) déclare
déjà les deux. ⏳ La première génération GPU de FastWan n'a JAMAIS été jouée
(`probe_fastwan --generate`, `§PALIER 2026-09-16`) : c'est elle qui dira s'il suffit, avant
d'installer 22 Go de plus.

⚠ Le jury ne reçoit pas ces pics : il juge sur le poids disque + les variantes quantisées + une
phrase générale sur le déchargement. Lui passer `model_footprint_gb` d'un candidat supposerait
son relevé de poids par composant (fait pour les installés, pas pour les candidats) — non fait.

### Même jour (suite) — une nouvelle mesure ÉCRASE le verdict, le juge voit les pics VRAM, et le tri

Décisions de Fabien : *« une nouvelle mesure écrase les verdicts déjà rendus »* ; *« ok pour
ajouter les pics VRAM d'un candidat depuis les sources »* ; tri des modèles.

- **Rejugement sur faits nouveaux** — `prospect_agents._signal_of` : empreinte des faits MESURÉS
  que le juge a sous les yeux (banc tiers + échelle, poids par composant, variantes quantisées,
  concurrents, VRAM de la carte), stockée avec le verdict (`assess['signal']`). La file prend les
  candidats sans verdict PUIS ceux dont l'empreinte a changé (`_is_due`) ; l'ancien verdict reste
  lisible un cran en arrière (`assess_previous`). La carte HF et la réponse du LLM n'y entrent pas
  (ce ne sont pas des mesures : les y mettre rejugerait sans fin). Mesuré après : **64 candidats
  `new`, 64 à rejuger** (aucun verdict antérieur ne portait d'empreinte) — ~7 lots au prochain jury.
- ⚠ **Défaut trouvé en l'écrivant** : `write_candidate` réécrivait `extra_info` EN ENTIER à chaque
  « Prospecter » — variantes quantisées et poids relevés étaient effacés, donc l'empreinte aurait
  changé à chaque clic et TOUT aurait été rejugé à chaque clic. Il garde désormais les clés hors
  `prospect` et, dans `prospect`, `assess`/`assess_previous`/`quant_variants`.
- **Pics VRAM d'un candidat depuis les sources** — `_attach_weights` (préparation du contexte,
  HORS fenêtre GPU) : `components_for_spec` sur le descripteur que l'installation tirera (le MÊME
  lecteur que les installés), écrit `extra_info['weights']` ; `prospector.remote_precision` lit les
  EN-TÊTES safetensors fichier par fichier (`parse_safetensors_file_metadata` —
  `get_safetensors_metadata` ne voit que la racine et ratait les sous-dossiers diffusers). Le juge
  reçoit les pics « tels que stockés » ET « chargés en bf16 ». Mesuré sur les 44 candidats HF (44
  pesés) : Wan2.2-TI2V-5B **31,8 / 18,6 Go tel que stocké** (encodeur UMT5 en F32), **21,2 / 10,6
  en bf16** — soit exactement FastWan (22,5 / 10,6) : même VRAM, confirmé par la mesure.
- **Tri** — `WamaFilterBar.sort` (brique COMMUNE de la barre de filtrage : `data-s-<clé>`, nombre
  ou texte, inconnu toujours en dernier, réordonné dans son parent ; déclarable dans une barre
  montée par `<select data-f-role="sort">`). Model manager : nom, VRAM exigée, performance (RANG
  centile — jamais `benchmark_index`, dont les échelles ne se comparent pas), confiance, disque ;
  choix retenu par navigateur. `AIModel.vram_footprint()` (to_dict) expose les deux pics de la
  cascade commune — tri et ligne « VRAM exigée » de l'inspecteur.
- Tests : `RejudgeOnNewFactsTest` (6) ; tri exercé sous V8 (nombres, absents en dernier dans les
  deux sens, accents).

### 2026-09-23 (nuit) — les paliers HÉBERGÉS ne s'apparient plus aux poids ouverts

`Lightricks/LTX-2.3` et `-2.5` portaient l'Elo de « LTX-2.3 **Pro** » / « LTX-2.5 **Pro** » —
les paliers de l'API de l'éditeur. `benchmark_sync.HOSTED_TIERS` (`pro`, `max`, `ultra`, `plus`,
`premium`, liste FERMÉE à dessein : des niveaux de service, pas des qualificatifs de variante) :
un palier que le nom local ne porte pas refuse l'appariement, dans TOUTES les catégories.
Mesuré au dry-run : 47 appariés avant et après, aucune perte ; LTX-2.3 → « LTX-2.3 Fast »
(1147), LTX-2.5 → « LTX-2.5 Fast » (1214) — toujours des versions hébergées (AA ne classe pas les
poids ouverts d'LTX-2), à lire comme un PLAFOND. `LTX Video v0.9.7 13B` (1030) est au classement ;
notre 0.9.8 ne s'y apparie pas (version différente) — par décision.

## Session du 2026-09-29 : intégrer un modèle SANS Claude — les trous de la chaîne, et ce qui les comble

**Demande de Fabien** : *« faire tout ça via les mécanismes de WAMA […] être autonome sans
forcément devoir utiliser Claude »* — le rôle LLM écrit le manifeste, WAMA l'ingère, le backend
s'écrit, par l'assistant ou l'installation du model manager. Cas réel : `Supra2-IMG`
(texte→image, 104 M paramètres, 256×256), installé depuis le model manager.

**Ce que la mesure a trouvé** (inventaire lu au code avant d'écrire) :
- l'installé était `huggingface:Bartholomheow/Supra2-IMG-ONNX`, un **reconditionnement tiers**
  (0 téléchargement, `base_model: SupraLabs/Supra2-IMG` sur sa carte) : l'officiel (0,4 Go) avait
  été ÉCARTÉ par le plancher de poids du texte→image (1 Go), et trois recherches par URL collée
  rendaient 0 résultat ;
- installé, il n'avait ni anatomie ni moteur (`composition={}`), donc aucun backend, donc absent de
  l'imager — mais **proposé** au select texte→image par la route F4b (permissivité de
  `backend_missing` sans moteur) ;
- la chaîne avait cinq trous : ① l'anatomie jugée par le scout se PERDAIT à l'installation ;
  ② aucun geste hors terminal ne validait une proposition de rôle (le magasin `Manifest` +
  `promote()` existaient, sans appelant) ; ③ aucun rôle n'écrivait de backend (marche B2, prévue
  au `ROUTE §10.3` depuis le 03/09) ; ④ l'imager ne lit pas le catalogue ; ⑤ la surface dev
  n'admettait pas `scout --seed-candidate` / `integrator --candidate`.

**Livré** (commits `a79088e5`, `598f4b9`, `0920978`, `837228e`, `feef9b7`) :
1. `prospector.named_repo` : une URL de page HF ou `org/nom` DÉSIGNE le dépôt (en tête des
   résultats), et un dépôt nommé passe le plancher de poids — `tests_named_search` ;
2. `provenance.record_after_install` transmet `spec.composition` à `set_identity` (ne comble
   qu'un vide) ;
3. `backend_missing` grise un modèle SANS moteur issu du balayage générique (décision Fabien :
   2 lignes sur tout le catalogue, les deux inexécutables — la permissivité ne tenait qu'au compte
   du 05/09, 159/174) ;
4. le geste **Valider** (`common/manifests/proposals.py`, section « Propositions à valider » du
   model manager) : bac à sable → plan (comblés, divergences NON appliquées) → application qui ne
   COMBLE que des vides (un manifeste brut effaçait la licence) → promotion + corpus ;
   `run_model_manifest.py` y dépose sa proposition ;
5. le rôle **`backend`** (`wama-dev-ai/run_backend.py` + `prompts/backend.txt`, le LLM de la
   marche B2) et `common/services/backend_proposals.py` : contrôles de forme, résolution SIMULÉE
   par l'inventaire, smoke CPU ; « Valider » ÉCRIT le module dans `wama/common/backends/` — la
   règle « l'agent n'écrit jamais dans `wama/` » est **levée pour ce geste** (Fabien) ; jamais
   par-dessus un module existant, rien n'est commité ;
6. briques extraites avant qu'un LLM ne les recopie : `utils/model_components.component_paths`
   (clé → fichiers des composants déclarés) et `onnx_utils.onnx_providers` (sortie d'`AIUpscaler`).

**Reste, dans l'ordre** : jouer la chaîne par qwen3.8 quand la carte est libre (rôle `model` →
Valider → rôle `backend` → Valider) ; ④ porter l'imager sur la route F4b (clés entières — un
chantier, comme le synthesizer) ; la provenance d'un reconditionnement (décision de schéma :
`base_model` désigne déjà la dorsale d'une LoRA) ; puis l'option (b), les poids officiels.
⚠ Relevé en passant : `Flux2KleinBackend.generate` lit `params.num_inference_steps`, absent de
`GenerationParams` (le champ est `steps`) — toute génération FLUX.2 Klein lève.
✅ *Corrigé* (noté le 2026-10-31) : le backend lit `params.steps` (`common/backends/flux2_klein_backend.py:184-187`).

## Session du 2026-09-30 : la chaîne ÉPROUVÉE par qwen3.8 sur les avatars — deux trous du scout

**Demande de Fabien** : ajouter des modèles à l'avatarizer (veille approfondie d'abord,
`docs/construction/archive/PROSPECTION_AVATARS_2026-09-30.md`), et *« éprouver l'existant avec
qwen3.8, sinon Albert »*. Premier maillon joué : le rôle `scout` (tirage par défaut du mécanisme
= `qwen3.8:latest` en local, ~5 min par dépôt) sur les trois têtes de liste —
`meituan-longcat/LongCat-Video-Avatar-1.5`, `MeiGen-AI/InfiniteTalk`,
`Soul-AILab/SoulX-FlashHead-1_3B`. Rien n'est installé ni semé en candidat : sorties dans
`wama-dev-ai/outputs/scout_*_2026-09-30_*.json`, `PENDING_HUMAN_VALIDATION`.

**Trou ① — le scout ne recevait AUCUN vocabulaire fermé hormis `model_type`.** `5331eaea` avait
servi `INPUT_TYPES` au seul rôle `model` ; le scout écrit le même manifeste. Mesuré : LongCat
(`inputs_required ['audio']`, `inputs_optional ['image']`) et InfiniteTalk (`['audio','video']`)
INVALIDES. Correctif : `role_utils.model_vocabularies()` (ex-`vocabulaires()` de
`run_model_manifest.py`, remonté et partagé) servi aux DEUX rôles. Après : SoulX et LongCat
VALIDES. Garde générique `tests_dev_ai_bridge.ModelVocabulariesServedToEveryRoleTest` (tout
`run_*.py` qui valide un manifeste sert les vocabulaires, sauf `run_librarian.py` déclaré) ;
contre-épreuve faite (appel retiré → rouge sur `run_scout.py`).

**Trou ② — `engine: diffusers` déclaré sans preuve.** LongCat et SoulX portent un
`model_index.json` et des `diffusion_pytorch_model.safetensors` ; qwen3.8 a écrit `diffusers`
alors que sa PROPRE remarque disait « pas un pipeline diffusers standard ». La consigne du scout
a été alignée sur celle du rôle `model` (`prompts/scout.txt` règle 7) — **le run suivant n'a RIEN
changé** : une consigne n'est pas un contrôle. Fait mécanique mesuré : le `_class_name` de
`model_index.json` est ABSENT (LongCat) ou `WanModelAudioProject` (SoulX), inconnu de
`diffusers` 0.37 — témoins `StableDiffusionXLPipeline`, `LTXPipeline` connus. Contrôle :
`role_utils.enforce_engine_facts` retire `engine: diffusers` non prouvé (le modèle reste GRISÉ
avec sa raison, comme voulu) et le dit dans `concerns` ; appliqué par les deux rôles. ⚠ Le 1ᵉʳ
critère envisagé (« pas de `model_index.json` ») était FAUX : les deux dépôts en ont un.
Rejoué sur les 5 sorties réelles : 4 retraits justes, `comfyui` d'InfiniteTalk intact. Garde
`DiffusersEngineMustBeProvenTest`, contre-épreuve faite. `dir(diffusers)` et non `hasattr` :
`hasattr` importe les sous-modules (TensorFlow, xformers — plusieurs minutes mesurées).

**Reste en travers — jugements sémantiques que le LLM rate encore** (ils relèvent du geste
**Valider**, c'est voulu) : `task` = `image-to-video`/`text-to-video` au lieu de `lip-sync`
(celle de MuseTalk et de l'avatarizer) ; photo en `reference_image` là où MuseTalk déclare
`work_image` ; `vram_gb` estimé (16/24 Go) sans source publiée.

**Limite STRUCTURELLE relevée — aucune route pour le CODE d'inférence.** Les trois candidats
s'exécutent par un dépôt GitHub d'amont (les trois `concerns` le disent), comme MuseTalk et
CodeFormer (`wama/common/backends/vendor/README.md`) : clone épinglé + sous-processus. Ce
clonage n'a pas de route WAMA — un script par moteur (`setup_avatarizer.sh`,
`tools/setup_triposr.sh`) —, et la route `library` le refuse PAR DÉCISION (verrous `git+`,
`ROADMAP §16.7`). La chaîne scout → install → rôle `backend` apporte donc manifeste et poids,
pas le moteur : **décision de Fabien** (une route « vendor » déclarée — dépôt + commit épinglé,
comme la table du README — ou le geste humain par moteur). Signalée, pas prise.
✅ **Prise et livrée le même jour** (`ROADMAP` D-a) : la route `library` a une voie **vendor**
(`install.vendor = {repo, commit, engine, patch?}`, `vendor_installer.py`), et MuseTalk,
CodeFormer, TripoSR y sont déclarés. Et le rôle `librarian --repo` propose désormais
`install.vendor` pour un dépôt qui n'est pas un paquet, au commit MESURÉ — contrôle mécanique
(`role_utils.enforce_install_channel`), pas une consigne : joué sur TripoSR, il a retrouvé le
commit épinglé au corpus. La chaîne scout → librarian → install peut donc apporter le moteur.

**Les cinq clients pressentis de la voie vendor, passés au rôle le même soir** (Albert, sorties
`wama-dev-ai/outputs/library_*_2026-09-30_*.json`, PENDING_HUMAN_VALIDATION — rien n'est au
corpus). Trois contrôles mécaniques ajoutés en chemin, chacun né d'un cas mesuré : un
`pyproject.toml` ne fait pas un paquet PUBLIÉ (YuE, ACE-Step : 404 — et `ace-step` existe sur
PyPI mais en 0.1.0 seulement, d'où une sonde à la VERSION, par `HEAD`, le proxy coupant le
JSON) ; les constantes de l'enveloppe se posent (le LLM omettait `name`/`world`/`visibility`) ;
les exigences du dépôt, lues AU COMMIT, sont confrontées au venv de référence en séparant une
épingle exacte d'amont (souvent prouvée inutile, cf. MuseTalk) d'un vrai conflit de borne.

| dépôt (commit mesuré) | licence du code | conflits de BORNE avec le venv | manquantes |
|---|---|---|---|
| `multimodal-art-projection/YuE` (`18a07bb628f0`) | Apache-2.0 (poids YuE2 CC BY-NC) | aucun | aucune (3 épingles d'amont) |
| `meituan-longcat/LongCat-Video` (`6b3f4b8582a8`) | MIT | aucun | `flash-attn` (compilé), `streamlit` (démo) |
| `MeiGen-AI/InfiniteTalk` (`50aa0a941843`) | Apache-2.0 | `numpy<2` (venv 2.3.5) | easydict, dashscope, xfuser, scenedetect |
| `Soul-AILab/SoulX-FlashHead` (`9bc03de06bb0`) | Apache-2.0 | `opencv-python>=4.12` (4.10), `accelerate>=1.8.1` (1.6.0) | easydict, xfuser |
| `ace-step/ACE-Step-1.5` (`ca1e85fe9430`) | MIT | `accelerate>=1.12` (1.6.0), `peft>=0.18` (0.17.1), `setuptools<72` (80.10) | 7, dont modelscope, flash-attn, nano-vllm |

Lecture : **YuE est le seul client sans décision de venv** ; `accelerate` 1.6.0 bloque trois des
cinq (une montée à décider, avec sa simulation). Aucun n'a de backend : les déclarer rend le
moteur installable, pas utilisable — le backend reste la marche suivante, par moteur.

## Session du 2026-10-01 : YuE2 de bout en bout PAR LES RÔLES — et sept trous de la chaîne

Décision de Fabien : *« déjà YuE alors […] Ok pour les manifestes et les backends, mais par les
mécanismes de wama en local ou Albert »*. Toute la chaîne a été jouée par ses gestes (rôles
wama-dev-ai sur Albert, « Valider » du model manager, route `library`, installateur), et chaque
trou rencontré a été comblé par un CONTRÔLE MÉCANIQUE, jamais par une consigne :

| étape | geste | trou rencontré → comblé |
|---|---|---|
| librairie | `librarian --repo` → proposition → Valider | le rôle n'écrivait que dans `outputs/` → `propose()` comme le rôle `model` ; l'export au corpus d'une 1ʳᵉ librairie vendorisée ne trouvait rien (« corpus écrit » faux) → `extract_library` relit le registre |
| code | `install_library yue --allow --apply` | — (voie vendor : `18a07bb628f0`, `yue2` s'importe dans le venv tel quel) |
| poids | `scout --hf m-a-p/YuE2-3B --seed-candidate` → `request_install` | — (6,8 Go en 299 s, `AI-models/models/music/YuE2-3B`) |
| anatomie | rôle `model` → Valider | la DÉRIVATION posait `transformers` sur un `config.json` à code distant (`auto_map`, `YuE2ForCausalLM` inconnue) → `_remote_only` ; le rôle rendait une composition VIDE → `enforce_vendor_engine` : moteur = la librairie vendorisée que le README CITE, composants = les dépôts que le `from_pretrained` vendorisé charge par défaut (`model`, `vae=m-a-p/YuE2-Vae`) |
| backend | rôle `backend` → revue → Valider | voisins hors sujet (profondeur, visages) → classement par TÂCHE (moteurs non partagés) ; code vendorisé absent de sa matière → `vendor_material` ; PAS de contrat `text-to-music` (signature du composer recopiée dans 2 backends) → `MusicGenerationBackend` + `TASK_CONTRACTS`, `split_caption_lyrics` remontée ; contrôles : `VENDORED`, `import_vendored` au nom de paquet complet, plafond de VRAM du processus rendu à `unload()`, `REQUIRED_PACKAGES` sans le paquet vendorisé, forme ANNOTÉE lue ; dépôt frère (VAE) → `component_repos` (id + `cache_dir` du modèle) |

**Revue humaine, au-delà des contrôles** (consignée dans la proposition `…_revue.json`) : 4
corrections, dont 2 que seule l'exécution aurait montrées — `progress=` transmis à `__call__`
(`TypeError` dans `SongRequest`) et le VAE passé comme dossier de cache. Le rôle a convergé en
TROIS passes (`05-05` → `05-26` → `05-40`), chacune avec moins de défauts que la précédente.

**Mesuré** : chargement seul 66 s (vérification d'intégrité), 0 Go de VRAM au chargement, VAE
téléchargé (506 Mo) À CÔTÉ du modèle, plafond de VRAM 0,917 → rendu 1,0. ⏳ **Pas encore** : la
génération sur GPU (le GPU servait une campagne d'évaluation du transcriber — la fausser n'était
pas une option) ; et l'emploi par le COMPOSER, qui appelle `composer:<modèle>` — un modèle venu
du catalogue (`huggingface:…`) n'y paraît qu'avec l'étape F4b du composer (sélecteur tiré du
catalogue par tâche, faite pour l'imager et le transcriber).
✅ *Fait le 2026-10-03* (noté le 2026-10-31) : génération GPU et emploi par le composer — cover #314, §« Session du 2026-10-03 : SheetSage2 » (rendu 145 s, YuE2 `cot=melody`).

## Session du 2026-10-01 (soir) : trois modèles de transcription par les rôles — le rôle `backend` sans essai écrit du code qui ÉCHOUE à chaque appel

LinTO FR (NeMo), FrWhisper et Kyutai STT 1B fr/en, installés par la prospection, ont été menés
par les rôles jusqu'au Valider (`backend` joué par l'assistant sur Albert). Trois familles de
trous, chacune comblée par un fait mécanique ou une brique, jamais par une consigne :

| étape | trou rencontré → comblé |
|---|---|
| rôle `model` | le LLM écrivait l'identité d'un AUTRE modèle (la fiche de Kyutai, partagée, cite `stt-2.6b-en`) → `enforce_identity` ; les langues lues ailleurs que dans la fiche → `card_languages`, qui délègue à `prospector.card_facts` (codes courts depuis ce jour) ; un `.nemo` sans moteur proposé → `FORMAT_ENGINES` ; aucune anatomie pour un modèle simple → `enforce_component_facts` (le rôle `backend` l'exige) |
| moteur au catalogue | LinTO posé en `transformers` (le `library_name` de la fiche, jamais confronté à la lib installée) → corrigé en `nemo` et servi par `NemoASRBackend` ; ⏳ l'installation devrait vérifier `library_name` contre la librairie réellement installée ✅ *(2026-11-17, Fluid Speech : la découverte ne tient plus pour prouvé un `transformers` dont la classe manque au venv — `model_registry.transformers_class_known` —, et le format qui prouve un moteur prend le relais ; §Session du 2026-11-17)* |
| rôle `backend` | « contrôles : OK », « résolution simulée : CE backend » — et **aucun essai** : `smoke: pas de smoke pour le contrat SpeechToTextBackend`. Joués à la main sur GPU, **les deux échouaient à chaque transcription** : Kyutai passait l'audio EN POSITION au processeur (lu comme une image → entrée vide) à 16 kHz au lieu de 24 ; FrWhisper passait par le `pipeline` transformers, qui importe torchcodec (cassé dans le venv) quelle que soit l'entrée. Le code du rôle est versionné TEL QUEL (563be488), les corrections à part (6a9e77f7, 11d77db4) : l'écart mesure ce que le rôle a raté |
| aval du Valider | un backend validé était introuvable par le transcriber (liste de moteurs écrite en dur) et ses mesures se rangeaient sous la clé du MOTEUR → le gestionnaire adopte la classe que le catalogue désigne, `catalogue_key_for` reçoit la demande de la card (1de69c22) |

⭐ **Ce que la revue a trouvé en plus, et qui valait pour tout le dépôt** : `audio_decode.decode_audio`
laisse un WAV à sa fréquence NATIVE. Trois consommateurs rééchantillonnaient chacun à leur façon,
les deux backends neufs l'avaient oublié — Kyutai a d'abord « entendu » un audio accéléré de moitié,
et rendait pourtant un texte lisible, ce qui l'aurait laissé passer. → `decode_audio_at`, fréquence
GARANTIE, cinq consommateurs (11d77db4).

**Mesuré sur GPU** (5 min de SUMM-RE 007a) : FrWhisper 24 segments en 77 s, horodatage grossier
(ce fine-tune émet rarement ses jetons de temps : souvent un segment par fenêtre de 30 s) ;
Kyutai 79 segments en 345 s, plus lent que le temps réel ; LinTO 60 s en 3,8 s.
✅ **Trou comblé le 2026-10-02 (`c380e77`)** — le rôle `backend` ESSAIE désormais un backend de
transcription : `backend_proposals.SMOKES` (un essai par contrat), sur CPU, un extrait de parole
réelle des corpus versés en médiathèque système, calé sur des segments ENTIERS de la référence ;
texte non vide, segments ordonnés et dans l'extrait, taux d'erreur ≤ 75 % (garde-fou contre
l'absurde). **Calibré sur les cas réels** : les deux backends tels que le rôle les a écrits
ÉCHOUENT ; Kyutai corrigé passe (34 %) ; FrWhisper corrigé (56 %). ⭐ **Et son premier essai a
trouvé deux défauts de plus dans FrWhisper déjà « corrigé »** : un segment au-delà de la fin de
l'audio, et surtout la transcription longue séquentielle de Whisper, qui EXIGE les jetons de temps
que ce fine-tune n'a pas appris — il s'arrêtait en cours de fenêtre (82 % → 56 % sans eux) →
fenêtres ≤ 30 s coupées dans une pause (`speech_activity.pause_windows`, brique neuve).
*Une forme vérifiée n'est pas une exécution, et une exécution sans référence n'est pas une mesure :
le smoke de parole fait les deux pour le prix d'un extrait.*
⏳ **Reste** : la campagne d'évaluation des trois (LinTO : seul SUMM-RE, qu'il n'a jamais vu, le
mesure sans biais — sa fiche et son journal d'entraînement citent CFPP2000 et FLEURS).

## Session du 2026-10-03 : SheetSage2 (audio → partition) par les rôles — une tâche, un contrat et un essai NEUFS

Décision de Fabien (« installer SheetSage2 via les mécanismes de WAMA ») : le maillon du COVER —
l'audio du morceau à reprendre devient une partition que YuE2 suit (`cot="melody"`, chaîne que
prescrit la doc du moteur, `wama/common/backends/vendor/yue/skills/yue2-music/references/models-and-setup.md`). Le
modèle n'entrait dans aucune case : il a fallu une TÂCHE (`audio-to-score`, `ModelTask`, propre à
WAMA — `check_model_taxonomy` la range parmi les tâches sans équivalent HF), un CONTRAT
(`ScoreExtractionBackend`, `TASK_CONTRACTS`) et un ESSAI (smoke), avant d'écrire le backend.

| étape | geste | trou rencontré → comblé |
|---|---|---|
| librairies | route `library` | `pretty_midi` 0.2.10, `mir_eval` 0.8.2 (dépendances du code embarqué) |
| poids | scout → `request_install` | le scout reprenait l'étiquette HF (`feature-extraction`) et rangeait le snapshot sous `embedding/` → reclassé à la source (`music/`, tâche `audio-to-score`) |
| rôle `model` | Albert → Valider | (1) `enforce_vendor_engine` posait `yue` sur une simple CITATION (la fiche cite le dépôt YuE, même labo) → le moteur vendorisé n'est posé que si son code CHARGE le dépôt ; (2) le code est DISTANT (`auto_map`) → `transformers` retiré à juste titre, mais aucun moteur ne restait : le dépôt prouve `transformers-remote-code` (moteur d'Audio8) ; (3) le dépôt n'est qu'un ADAPTATEUR → `enforce_adapter_parent` : le `base_model_name_or_path` du `config.json` devient le composant `base` (`m-a-p/MERT-v2-FullSong`, 2,5 Go). Le moteur `transformers` du catalogue, posé par le scout et réfuté, a été VIDÉ à la source (Valider ne comble que les vides) |
| contrat | — | `score_extraction_base.ScoreExtractionBackend.extract_score()` → texte ABC, lève avec sa raison (jamais une partition vide) ; état de chargement fourni comme les contrats parole/image. Nommé `extract_score` et non « transcribe » (Fabien, le jour même) : ce verbe désigne déjà le transcriber, la méthode des backends de parole et la tâche Whisper ; le process du composer portera le même nom |
| essai | — | `backend_proposals._smoke_score` : une gamme SYNTHÉTISÉE (notes connues, aucun fichier versé — la médiathèque système n'a pas de musique), ABC à en-tête `K:`, ≥ 75 % des notes retrouvées. ⚠ Une note collée à la toute fin de l'audio fait lever le moteur (grille de sous-temps) : 2 s de silence final |
| rôle `backend` | Albert → revue → Valider | le rôle a recopié le voisin Audio8 : chargement par le CHEMIN du snapshot. transformers 4.57.6 n'y recopie que les imports relatifs DIRECTS du code distant → `FileNotFoundError` (`chord_spelling_sheetsage2.py`), **attrapé par l'essai**. Revue (`…_10-06_revue.json`, 6 corrections) : id du dépôt + `cache_dir` + révision (`installed_snapshot`), `_loaded`, float32 mesuré au lieu d'un bf16 jamais essayé, `AutoProcessor` inutile, VRAM 0,3 → 2,7 Go, `abc_error` rendu. Clé de `SUPPORTED_MODELS` LITTÉRALE : c'est elle qui départage d'Audio8 |
| aval | inventaire | `transformers-remote-code` devenu PARTAGÉ → Audio8 déclare à son tour son `SUPPORTED_MODELS` (invariant `tests_backend_inventory`) |

**Mesuré** (RTX 4090, venv_linux) : parent MERT téléchargé au premier usage À CÔTÉ du modèle
(`music/SheetSage2/models--m-a-p--MERT-v2-FullSong`, `component_repos`) ; code distant sous
`AI-models/cache/huggingface/modules` (`HF_HOME`, settings) — rien dans `$HOME`. GPU : 2,7 Go, 7 s
pour une sortie du composer d'une minute (voix + instrument, tempo, tonalité, sections) ; chargement
90-180 s (lecture de 2,5 Go à travers `/mnt/d`). Essai CPU : 77 s de chargement, 76 s pour 18 s ;
sur la gamme, les 32 notes exactes + une parasite (98,5 %). Licence cc-by-nc-4.0 (même régime que
MusicGen, `LICENSING.md`).

✅ **Le jour même** : process `composer.extract_score` et YuE2 `cot="melody"` câblés, coordonnés avec
l'instance du pipeline (`ROUTE §10.6`).
🔧 **Un dépôt COMPOSANT n'est pas un modèle** (le soir même) : le balayage générique des snapshots
cataloguait `m-a-p/YuE2-Vae` et `m-a-p/MERT-v2-FullSong` comme des modèles — et le tirage « auto »
du composer retenait le VAE de YuE2 pour une musique au curseur rapide. Le formalisme le disait
déjà (`repo` : « sans existence propre pour l'usage ») ; la découverte et la synchro le lisent
désormais (`model_locations.declared_component_repos`, sauf un modèle qui se déclare lui-même) —
2 lignes retirées, poids intacts à côté de leur parent.
✅ **1ʳᵉ reprise RÉELLE sur GPU** (#314, compte de test, chaîne EN SERVICE : outil de l'assistant →
workers) : extraction 104 s (SheetSage2 chargé puis DÉCHARGÉ), rendu 145 s (YuE2, `cot=melody`
lu au journal du worker), 29,3 s d'audio stéréo non silencieux. **Fidélité MESURÉE** : la
partition ré-extraite du cover ressemble à celle de la source à 84 % (contre-épreuve aléatoire :
19 %), même tempo (♩=129), même tonalité, même mesure. A priori de qualité de la musique :
`WAMA_QUALITE.md` (étage a priori). ⏳ **Pas encore** : ~~la 1ʳᵉ reprise réelle sur GPU ;~~ *(faite, cf. ci-dessus — reste du brouillon, barré le 2026-10-31)*
rechargement des workers pour importer le backend et le process. ⚠ Relevé au passage, hors de ce périmètre : `$HOME/.cache/huggingface/hub` porte 13 Go de
dépôts déposés hors `AI-models` (Supra2-IMG, LinTO, MuseTalk, Higgs, Kokoro…).

## Session du 2026-10-06 : un agrandisseur (Swin2SR) par les rôles, SANS GPU — cinq faits mécaniques, un backend qui lit le registre, et l'enhancer passé aux clés

Demande de Fabien : *« intégrer [des agrandisseurs] via les mécanismes de WAMA pour éprouver et
corriger d'éventuels problèmes, et lancer via Albert pour ne pas charger le GPU »* (alimentation
du PC). Choix des modèles par un banc CPU (photo dégradée puis restaurée, PSNR/SSIM/LPIPS, et
images réelles de l'enhancer) : **GaterV3 restore** (débruitage, LPIPS 0,105 contre 0,17 pour
IRCNN), **SPAN NomosUni** (×4 rapide, meilleur que RealESR_Gx4 sur les trois mesures, 3× plus
rapide), **Swin2SR realworld** (×4 FIDÈLE : PSNR 31,5 contre 29,0 pour RealESRGANx4) ; RealESRGANx4
reste le meilleur ×4 perçu. Seul Swin2SR est en ONNX sur HuggingFace (`onnx-community/…`,
Apache-2.0) : il ouvre la marche, SPAN et GaterV3 attendent une voie « poids depuis une version
GitHub » (décision de Fabien : Swin2SR d'abord).

Toute la chaîne a tourné sans GPU : scout et rôle `model` sur Albert (`gpt-oss-120b`), installation
par `request_install` (file par défaut, téléchargement seul), « Valider » par `proposals.apply`
(autorisé par Fabien), essais par les portes de WAMA avec les fournisseurs ONNX forcés sur CPU.

| étape | trou rencontré → comblé (`d516e27`, `f0465de`, palier enhancer) |
|---|---|
| scout | tâche `image-to-image` (édition → l'imager) : l'étiquette HF mélange édition et agrandissement, et le dépôt ne porte pas le tag `super-resolution` → `role_utils.enforce_task_facts` : la classe `…SuperResolution` du `config.json` prouve `upscale`, la clé `upscale` donne `scale` ; scout ET rôle `model` |
| scout | `native_resolution: 64x64` = la fenêtre d'entraînement (il agrandit du 80×128, mesuré) → pas de taille native pour une tâche dont la sortie suit l'entrée (`SIZE_FOLLOWS_INPUT_TASKS`) |
| scout | aucun moteur, et l'installation tirait les 8 variantes d'un export Optimum (210 Mo pour 51) → `.onnx` prouve `onnxruntime` ; l'anatomie retient `onnx/model.onnx`. Table format → moteur à UN endroit : `prospector.WEIGHT_FORMAT_ENGINES` (lue par les rôles ET la dérivation) |
| installation | moteur `transformers` DÉRIVÉ du `config.json` recopié du modèle d'origine → la dérivation du balayage lit d'abord le FORMAT des poids. Le moteur faux, persisté, a été VIDÉ à la source avant Valider (précédent SheetSage2) |
| installation | `scale: 4` perdu : le `spec` du candidat portait tâche et anatomie, pas les capacités jugées → le `spec` les porte, `record_after_install` les reporte (vides seuls) |
| rôle `model` | le LLM a écrit l'identité du modèle d'ORIGINE (`caidas/…`) → corrigée par `enforce_identity` (contrôle existant, il a joué) |
| backend | `onnxruntime` est PARTAGÉ (Supra2-IMG) : sans entrée `SUPPORTED_MODELS`, résolution None — et l'agrandissement de SORTIE commun (`output_formats.upscale_output_image`, six apps) tire tout modèle `upscale` doté d'un `scale` → l'entrée NOMME le modèle et sa ligne (`model_key`, le champ de `pyannote_diarizer`) et RIEN d'autre : facteur, VRAM et fichier sont LUS au registre (`_catalogued_facts`, `component_paths`). Les 7 modèles embarqués gardent leurs faits dans le backend parce qu'ils tournent sans base (converter, repli d'aide) |
| enhancer | `source='enhancer'` au domaine du select écartait tout agrandisseur installé → route F4b étape ⑤ (`WAMA_APP_GENERATION_ROUTE §F4b`) |

⚠ **Deux chemins parallèles écrits puis RETIRÉS le jour même**, sur relecture demandée par Fabien
(« tu as recréé un chemin parallèle ») : (1) l'entrée `SUPPORTED_MODELS` de Swin2SR recopiait
`scale`, `vram_usage`, `description` — une seconde vérité du registre, sous un nom de champ neuf
(`catalog_key`) quand `model_key` existait ; (2) deux fonctions communes (`catalog_choices`,
`catalog_choice_values`) et un `options_domain` pour l'enhancer, avec adoption par le synthesizer
et le transcriber — alors que le précédent le plus proche, l'imager, n'a ni liste ni domaine de
porte : sans eux `invalid_choice_values` n'a rien à refuser (`param_schema.py:664`) et `save()`
normalise. *Le patron le plus proche se lit AVANT d'écrire une brique, pas après.*

**Mesuré sur CPU** : `backend_for_key` → AIUpscaler, 160×120 → 640×480 en 6 s ; route de l'enhancer
en clé entière, en clé embarquée et en identifiant nu ; la porte commune de sortie voit 5 candidats
×4 et le tirage auto (curseur par défaut) garde BSRGANx4. Enhancer 97/98 (inchangé, `triad_specs`
partiel préexistant).

🔚 **Restes nommés** :
- **SPAN et GaterV3** : aucune voie pour des POIDS publiés dans une version GitHub (la prospection
  ne lit que HF ; la voie `vendor` sert le CODE). À concevoir sur le modèle de la voie vendor
  (dépôt, version, empreinte) — et la prospection ne voit pas OpenModelDB, où vivent la plupart
  des agrandisseurs récents.
  ↳ *(relevé du 2026-12-26 : le pilote `github` existe depuis le 07/10.)*
- `prospector.APP_TASKS['enhancer'] = 'image-to-image'` seul : la vidéo n'est pas prospectée, et
  `video-to-video` n'est pas découpé comme `image-to-image` (ROADMAP §16.2, contrat D-c).
- ~~La description du balayage générique reste « en attente d'intégration » après
  l'intégration~~ — ✅ **soldé le même soir** : la découverte n'écrit plus que des FAITS
  (origine, catégorie, famille) ; qu'un backend serve le modèle se CALCULE (`backend_missing`).
  Garde `SnapshotsInstallesTest.test_the_generated_description_states_no_integration_state`.
  ⚠ Les 22 manifestes du corpus qui portent l'ancienne phrase se recaleront au prochain export.
- ~~Le rôle `backend` recopie `name`/`description`/`vram` dans `SUPPORTED_MODELS`~~ — ✅ **soldé**
  : la CAUSE était sa consigne (`prompts/backend.txt` règle 3 les EXIGEAIT) ; consigne corrigée,
  et `backend_proposals.supported_entry_errors` REFUSE toute valeur hors `model_key` (contrôle de
  forme, la consigne seule ne suffit pas). Les six backends concernés (Supra2-IMG, FrWhisper,
  SheetSage2, Kyutai, YuE2, Audio8) ramenés à `{'model_key': …}` ; garde sur tout le vivier
  (`CheckSourceTest.test_no_backend_of_the_pool_copies_catalogue_facts_for_an_installed_model`).
- ~~Le critère `model_options_catalog` était VERT avec un domaine par SOURCE~~ — ✅ **soldé** :
  il lit le domaine DÉCLARÉ (`declared_param_schemas`, tous les schémas) et passe PARTIEL un
  select borné par source, en le nommant. Effet mesuré : anonymizer `model_to_use`, avatarizer
  `animation_model`, enhancer `engine` (audio), reader `backend` — les quatre selects que la
  route F4b n'a pas encore portés. Garde `TheCriterionSeesTheDomainTest` (apps réelles).
  ↳ *(relevé du 2026-12-26 : ces quatre apps tirent leurs options du catalogue
  (`options_source="catalog"` dans leur `params.py`).)*
- **GPU** : rien n'a tourné sur la carte. Premier agrandissement réel par une card à faire au
  redémarrage (migration `enhancer/0018` appliquée par `start_wama_prod.sh`).

**Suite du 2026-10-07 — relecture de Fabien, « vérifie plus largement » puis « une route unique ».**
- `SUPPORTED_MODELS` : TROIS familles mesurées — paramètres d'EXÉCUTION lus par le backend
  (imager, NeMo, pyannote : gardés), repli SANS base (upscalers embarqués : gardé), valeurs lues
  par PERSONNE (six backends du rôle : retirées). La règle « `model_key` seul » du 06/10 était
  trop stricte : elle devient « une valeur que le module ne LIT pas est refusée »
  (`supported_entry_errors(…, code)`), contre-épreuve dans les deux sens.
- Incidences cherchées hors des seuls lecteurs directs : Lab et Data — aucune ; STUDIO — un nœud
  ne savait faire un select que depuis des `choices` : 7 nœuds sur 8 (dont l'enhancer depuis
  `2cf72a42`) avaient un champ TEXTE → ils héritent des options du catalogue (`9f06f0bd`) ;
  ASSISTANT — `add_to_enhancer` n'annonçait plus de liste.
- **Route UNIQUE** (décision de Fabien) : un select de catalogue n'annonce rien à l'outil et sa
  porte ne refuse rien, dans TOUTES les apps — `options_domain` (transcriber seul) retiré
  (REMOVAL_LEDGER R108), le lancement refuse ce que rien ne sert, l'assistant découvre par
  `list_ai_models`. Les lectures SERVEUR du domaine déclaré (cinq, écrites à la main : volets,
  studio, validation de l'avatarizer) passent par UNE brique, `param_schema.catalog_options`.
- La MODALE ⚙ (relevé par Fabien) se remplit par l'endpoint et resélectionne la valeur stockée
  seulement si elle est une option : contrat gardé (`CatalogueKeysTest.
  test_the_item_modal_finds_the_stored_model_among_its_options`, contre-épreuve rouge).

**Session du 2026-10-07 (suite) — POIDS D'UNE VERSION GITHUB : SPAN intégré par la chaîne, sans GPU.**
Demande de Fabien : « vérifier ce qui existe, ne rien réinventer, généraliser, rendre commun, faire
adopter sans risque ». Ce qui existait : `install_from_spec` (un point d'entrée, un pilote par
source) dont le pilote `yolo` téléchargeait DÉJÀ un fichier de version GitHub — verrouillé sur
`ultralytics/assets` et « latest » ; la voie VENDOR (code, commit épinglé) ; les sources déclarées
`github` / `github_api` (« Liste des releases — résolution de la version d'un poids », sans lecteur).
- **Pilote `github`** (reproduit `yolo`, adapté) : spec `{ref 'owner/repo:tag', asset, sha256,
  category, family?}`, verrou pur `github_spec_error` (règle `owner/name` de la voie vendor
  importée ; tag EXACT, jamais `latest` ; fichier sans chemin ; empreinte OBLIGATOIRE — elle tient
  le rôle du commit de la voie vendor : un tag déplacé servirait un autre fichier, refusé).
  Jumelles `weight_for_spec` / `components_for_spec` / `identity_for_spec`
  (`platform_ref github:owner/repo/releases/tag/<tag>`, page rendue par le gabarit existant).
- **Rendu commun** : `download_asset` (partiel `.part`, plancher de taille, empreinte, remplacement
  atomique) extrait de `pull_yolo_weights`, qui l'adopte (plancher 1 Mo inchangé — prouvé par un
  vrai téléchargement de `yolo11n`, chargé par ultralytics) ; `_asset_gb` (pesée par HEAD) idem.
- **Disposition calquée sur HF** (décision de Fabien) : `<catégorie>/<famille ou tag>/
  github--owner--repo/<tag>/<fichier>` ; clé `github:owner/repo:tag` — `@` refusé par le
  validateur des clés de manifeste, d'où le précédent Ollama `nom:tag`. Découverte = même passe
  que les snapshots HF (`_github_release_to_model`, faits seuls) ; `ModelSource.GITHUB` (migration
  de choix `model_manager/0022`, non versionnée, appliquée au redémarrage) ; `GENERIC_SCAN_SOURCES`.
- **Prospection** : `prospector.github_release` (API, jeton `GITHUB_TOKEN` facultatif),
  licence et facteur DÉCLARÉS par le texte de la version, empreinte lue (`digest`) ou MESURÉE —
  mesuré : 7 versions sur 100 de `Phhofm/models` seulement publient un `digest`, SPAN non ; le
  scout `--github owner/repo:tag --asset …` ; `seed_candidate_from_manifest` accepte la source.
- **Deux défauts révélés par la clé à trois segments**, soldés à la source : (1) l'identifiant
  transmis à un backend — `model_id` (espace de l'app) au lieu du dernier segment que compare
  `backend_for_model` ; la règle, écrite quatre fois en ligne, devient `model_keys.backend_model_id`
  (adoptée par la résolution, l'inventaire, `backend_proposals.model_id_of`, l'enhancer et
  l'agrandissement de sortie ; mesuré : identique sur les 260 clés du catalogue) ; (2) la
  catégorie jugée par le LLM n'était confrontée à la tâche que pour une architecture HF —
  `role_utils.enforce_category_facts` (scout ET rôle `model`).
- **Mesures, aucun GPU** : SPAN par la route de l'enhancer, 96×64 → 384×256 en 0,6 s (CPU) ;
  proposé au select de l'enhancer et au tirage ×4, absent de l'imager. Balayage HF : 17 snapshots
  sur 17 identiques aux anciennes formules.

✅ *(relevé du 2026-12-26 : tâche décidée (`denoise`) et téléchargeurs d'app portés sur la route
(`REMOVAL_LEDGER R221`).)* **Restes** : GaterV3 — sa TÂCHE est un jugement (Albert : `denoise` une fois,
`image-to-image` deux fois ; `spandrel` 0.4.1 ne le connaît pas, et y figurer ne dirait pas la
tâche) → décision de Fabien ; les téléchargeurs écrits par app (enhancer QualityScaler, 60 URL
de l'anonymizer, YOLOPv2 du Cam Analyzer, CodeFormer de `setup_avatarizer.sh`) → adoptions à
venir, une à une ; `WAMA_MECANISMES.md` à régénérer (registre complété, doc co-éditée).

## Session du 2026-10-10 : les PLAQUES d'immatriculation — une recherche hors chaîne, deux détecteurs entrés, et le premier banc de QUALITÉ des détecteurs

**Le constat** (demande de Fabien) : l'anonymizer laissait passer la plupart des plaques sur des
caméras de véhicule basse résolution (~400×248) — or *une plaque oubliée casse l'anonymisation*.
Le constat de 2026-08-14 (« le modèle PLAQUES est insuffisant ») n'avait jamais été chiffré.

**Le banc** (rappel par CONTENANT, sans vérité terrain des plaques) : 320 images de 4 caméras,
contenants = boîtes des véhicules suivis ; un véhicule PROCHE (≥ 45 px) est « trouvé » si le
centre d'une détection y tombe. Borne basse : un véhicule de profil n'a pas de plaque visible —
une planche des véhicules ratés par l'union le montre (≈ 9 plaques VISIBLES sur 10 trouvées,
estimation à l'œil). Entré dans WAMA : `bench --task detect-recall --record` (`WAMA_QUALITE §5 ⑥`).

| détecteur | licence | rappel | remarque |
|---|---|---|---|
| **EgoBlur gen1 plaques** (Meta) | Apache-2.0 | **59,7 %** | image agrandie à 600 px de côté court, seuil 0,1 ; gen2 ≤ 52 % (fait pour Aria Gen2) |
| SAM3 « license plate » | (au catalogue) | 41,7 % | 490 ms/image — trop lent pour une vidéo entière |
| **RT-DETR v2 plaques** (`justjuu/rtdetr-v2-license-plate-detection`) | Apache-2.0 | **40,1 %** | fausses alertes fixes (capot, logo) ; erreurs DIFFÉRENTES d'EgoBlur |
| open-image-models `yolo-v9-s-608` (end2end ONNX) | MIT | 31 % | non retenu : n'ajoute presque rien à l'union |
| les 14 YOLO plaques installés | — | 9,8–17,7 % | quelle que soit la taille d'entrée ou un recadrage agrandi |
| autres YOLOv8 du Hub | MIT/Apache | ≤ 12 % | écartés |
| **union EgoBlur + RT-DETR** (+ visages) | — | **65,0 %** | mesuré par `detect_media`, sélection auto au cran 50 |

**Ce qui est entré** — par la checklist d'ajout de modèle, pas par la prospection : les deux
sont DÉCLARÉS par l'app (`anonymizer/utils/model_config.FRAME_DETECTORS`, dossiers
`MODEL_PATHS['vision']['egoblur'|'object_detection']`, découverte
`model_registry._discover_anonymizer_frame_detectors`). RT-DETR s'installe par le geste commun
« Installer » (`install_dir` + `hf_id`, `spec_for_catalog_row`) — fait le 10/10 par
`request_install`. ⚠ **EgoBlur ne passe par AUCUNE route** : Meta distribue ses poids derrière un
formulaire (projectaria.com) — Fabien les a téléchargés ; ils se DÉPOSENT dans le dossier déclaré
et la découverte les voit. Une voie « poids remis à la main » n'existe pas ailleurs que par ce
dépôt ; ce n'est pas un trou à combler tant qu'un seul modèle est dans ce cas.
Backends : `egoblur_backend.EgoBlurBackend` (moteur `torchscript`, réglages MESURÉS dans
`SUPPORTED_MODELS`) et `hf_object_detection_backend.HFObjectDetectionBackend` (tout
`AutoModelForObjectDetection`, servi par déclaration), au contrat `FrameDetectionBackend`.

**Leçons** : (1) l'ONNX passe bien sur le GPU par `onnx_utils.onnx_providers()` — un script qui
ouvre une session sans lui retombe sur le processeur et fait croire à tort que l'ONNX GPU est
cassé ; (2) les `.pt` d'open-image-models sont au format YOLOv9 ORIGINAL, qu'ultralytics ne sait
pas charger — seule leur exportation end2end ONNX se lit ; (3) un modèle TorchScript tracé se
charge sur le processeur PUIS se déplace (`map_location='cpu'`, `.to('cuda')`), sinon des
constantes restent sur le processeur ; (4) un banc d'exploration hors WAMA a été REJOUÉ par le
chemin de l'app : mêmes chiffres à 0,2 point près — c'est ce qui autorise à ranger la mesure.

🔚 **Restes** : visages EgoBlur (poids fournis, non mesurés — aucune référence de visages) ;
RT-DETR à 390 ms/image dans le banc (chargement compris, prétraitement processeur) à mesurer seul ;
fausses alertes fixes du véhicule porteur (masque statique à étudier) ; page de correction
manuelle (chantier SURFACES) ; projection de la mesure dans le tri = **Q3 à confirmer**.

⏳ **Intention du 2026-12-19 (Fabien, chantier cam_analyzer) — les détecteurs DETR les plus récents
comme RÉFÉRENCE d'évaluation** : RF-DETR (Roboflow) et D-FINE, les meilleurs de la famille DETR à
cette date, à entrer par la route (ligne de catalogue, `FrameDetectionBackend` comme RT-DETR) pour
être comparés ou combinés aux YOLO dans le même ensemble (`detection_ensemble.DetectorSet`, un seul
document `detections`) et choisis seuls par le tirage automatique. Leur place première : un second
avis de famille DIFFÉRENTE dans les bancs de détection (`WAMA_QUALITE` Q9, deux YOLO ≠ un YOLO + un
DETR). Au portage du cam_analyzer, qui n'a pas encore l'ensemble de détecteurs. Rien d'installé.

## Session du 2026-10-10 (suite) : deux sources qui nomment un modèle par sa QUALITÉ ou par son AUTEUR

**Le constat, mesuré** (question de Fabien : « faut-il s'appuyer sur les benchmarks pour identifier
des modèles ? »). La prospection Hugging Face cherchait par ÉTIQUETTE et triait par POPULARITÉ.
Sur olmOCR-Bench, **6 des 7 premiers** OCR publient `image-text-to-text` — l'étiquette des VLM, que
le balayage OCR (`HF_TASKS['image-to-text']`) ne lit jamais — et le 3ᵉ a 386 téléchargements. Aucun
n'avait été proposé ; GLM-OCR n'était passé que parce qu'il porte `image-to-text`.

1. **Les CLASSEMENTS comme source de découverte** — `prospector.seed_benchmark_candidates`, sur
   `benchmark_sync.leaderboard_repos` (mêmes sources et même cache que la synchro des bancs). Pour
   chaque banc rattaché à une tâche (`category_task`, lecture inverse de `TASK_TO_BENCH_CATEGORY`),
   les 3 premiers dépôts non installés. **Le banc donne la tâche**, l'étiquette ne compte plus ; le
   rang et la valeur sont écrits sur le candidat (`prospect.leaderboard`). Seules les sources qui
   publient le DÉPÔT entrent (classements officiels du Hub, Open ASR, MTEB) : un nom commercial (AA,
   Arena) ne désigne aucun artefact installable. Un modèle dont même le Q4 dépasse la VRAM totale
   n'est pas proposé (`_q4_size_gb` : paramètres publiés × octets Q4 de `memory_manager.dtype_bytes`
   ; VRAM par `resource_governor.total_vram_gb` — corrigé à la revérification du même jour, la
   1ʳᵉ version recopiait les deux ; mesuré : MDPBench place un modèle de 180 milliards de
   paramètres dans son trio de tête). Une entrée Open ASR qui nomme un SERVICE
   (`microsoft/azure-speech-…`) n'a pas de dépôt : sautée.
2. **Les SUCCESSEURS déclarés par l'auteur** — `prospector.seed_hf_successors`, sur le champ
   standard `new_version` des cartes (`hf_successor` suit la chaîne). Exemple réel :
   `allenai/olmOCR-7B-0225-preview` → `…-0825` → `olmOCR-2-7B-1025`. Jusque-là un modèle Hugging
   Face n'avait AUCUNE mise à jour proposée (`update_checker` compare des dates : « republié »,
   jamais « remplacé par »). Le candidat est un `update` comme ceux d'Ollama (`origin_key`, `cible`,
   `maj: successeur`, confiance 0,9 sur preuve) mais **n'entraîne aucun retrait** : `replaced_model`
   ne vaut plus que pour un descripteur Ollama (sinon la garde de disque comptait un espace rendu
   qui ne l'est pas).
3. **L'étiquette elle-même** : `hf_task_to_wama('image-text-to-text', [… 'ocr' …])` rend
   désormais `ocr` (même règle que la détection ouverte : le tag de la carte départage).
4. **Une seule écriture des candidats Hugging Face** : `_write_hf_candidate` et
   `_purge_hf_candidates` remplacent les deux copies de `seed_hf_candidates` / `seed_hf_search`.

Câblage : le bouton « Prospecter » (`api_prospect_ollama`) enchaîne successeurs → balayage par
tâche → classements, chaque source dans son périmètre (une panne n'efface rien chez les autres).

**Mesure sur le catalogue réel** (transaction annulée, rien d'écrit) : 56 modèles Hugging Face
installés vérifiés, 1 successeur (olmOCR) ; 16 candidats de classement sur 6 bancs, tous à la
bonne tâche — OCR : Infinity-Parser2-Pro, LightOnOCR-3-4B, Chandra-OCR-2, dots.mocr,
PaddleOCR-VL-1.5/1.6, TeleOCR ; transcription : Hojo-ASR, Cohere Transcribe, Granite Speech,
Phi-4-multimodal, Voxtral-Small ; embeddings : Qwen3-Embedding 4B/8B, EmbeddingGemma.
Tests : `tests_prospection_sources` (18, deux contre-épreuves jouées).

✅ **Le verbe « Prospecter » pour l'assistant (même jour, GO de Fabien)** : outil
`prospect_models` (gardé `model_manager`, comme `search_models` / `install_model`). Le corps du
bouton est devenu un service, `prospector.run_prospection` (et `enqueue_after_prospection`, ex-
`views._enqueue_after_prospect`) : la vue et l'outil appellent le MÊME — câblage seul. Et
`list_ai_models` rend désormais la note de banc (`benchmark` : valeur, échelle, sens, source,
provenance) : sans elle, l'assistant ne pouvait comparer des candidats que par leur popularité.

🔚 **Restes** : un successeur installé n'est pas branché dans l'app de l'ancien (intégration par
les rôles) ; deux versions d'une même famille peuvent être proposées ensemble (PaddleOCR-VL 1.5
et 1.6).

**Suite du 2026-10-10 — GaterV3, première installation GitHub par Celery, première adoption.**
- **GaterV3** : tâche `denoise` par DÉCISION de Fabien (restauration 1×, comme IRCNN 1×) — le
  jugement d'Albert variait d'un passage à l'autre. Appliquée au manifeste du scout (écrit en
  attente de validation humaine pour cela), puis la garde de catégorie (`upscaling`) et le semis
  existant. Installé par `request_install` → worker `default` : **1ʳᵉ installation d'une version
  GitHub de bout en bout par Celery** (246 s, synchronisation comprise). Entrée `AIUpscaler`
  (`model_key` seule). CPU : sur une image bruitée de synthèse, erreur à l'image propre
  15,3 → 3,7 ; proposé au select de l'enhancer, ni au tirage ×4 ni à l'imager.
- **Adoption, un téléchargeur après l'autre** : YOLOPv2 du Cam Analyzer passe par
  `download_asset` (empreinte épinglée, mesurée de deux façons : téléchargement neuf et fichier
  installé concordent) — même dossier, même nom, même contrat ; la PRIMITIVE, pas le pilote de
  catalogue (le menu des profils liste son dossier). **CodeFormer écarté après mesure** (l'avais
  proposé à tort comme le moins risqué) : ses poids sont un ENSEMBLE de quatre dépôts dans une
  disposition fixe lue par le code vendorisé, la voie normale est son propre téléchargeur, et la
  branche de repli du script écrit `codeformer.pth` À PLAT là où la découverte le cherche sous
  `CodeFormer/`. **Anonymizer** reporté (édité par une autre instance), **QualityScaler** de
  l'enhancer reporté (ses modèles embarqués vivent dans un dossier que l'app balaie elle-même).
- `WAMA_MECANISMES.md` régénéré depuis un worktree de HEAD (`6e5c7493`).

**Complément du même jour — les VISAGES, sur deux images de Fabien** (`Faces_01` : passants
masqués, 6 visages dont 2 flous au fond ; `faces_02` : « le plus grand selfie du monde », Dhaka
2014, annoncé à au moins 1 151 participants, mais l'image est en 580×326 — le chiffre est un
plafond, pas la vérité du cliché). Deux défauts de l'anonymizer, aucun de modèle :
- **plafond de 300 détections** (`max_det` d'ultralytics jamais réglé) : le détecteur de visages
  s'arrêtait net à 300 boîtes sur la foule — les autres visages restaient nets, en silence ;
  EgoBlur visages plafonne lui aussi (100, figé dans son export) → non retenu ;
- **une image analysée à sa seule taille native** : 307 visages à 580 px, 517 agrandie à 1280 ;
  mais l'agrandissement PERD les deux visages flous du fond de `Faces_01`. Correctif : une image
  passe à ses DEUX échelles, réunies (`anonymize.IMAGE_MIN_INFERENCE_SIZE`, `MAX_DETECTIONS`).
Résultat par `detect_media`, sélection automatique au cran 50 : `Faces_01` 6/6 visages
distincts (4 avant) ; selfie 559 visages distincts (307 avant), foule couverte jusqu'au fond.

**Complément du 2026-10-11 — WIDER FACE val, le premier banc de visages sur VRAIES boîtes**
(`bench --task detect-boxes --benchmark faces_wider_val_v1 --record`, 3 226 images, 39 708 visages,
IoU 0,5, visages `invalid` ignorés, seuil 0,25, deux échelles comme l'anonymizer). Les 11
détecteurs de visages installés, rangés en `ResultEvaluation` (protocole `boxes_iou50_v1`) :

| modèle | rappel | précision | grands | moyens | petits | < 16 px | ms/image |
|---|---|---|---|---|---|---|---|
| `yolov9s-face-lindevs` | **77,5 %** | 85,7 % | 95,6 % | 92,5 % | 84,1 % | 59,6 % | 537 |
| `yolov9t-face-lindevs` | 74,2 % | 85,4 % | 94,8 % | 91,0 % | 80,7 % | 54,8 % | 427 |
| `yolo11l_face_plate_signs` | 7,1 % | 16,6 % | 33,2 % | 15,8 % | 2,2 % | 0,1 % | 225 |
| 8 × `yolov8*_face_plate_*` | 2,6 – 3,9 % | 7 – 10 % | ≤ 11 % | ≤ 8 % | ≤ 4 % | ≤ 1 % | 250 – 425 |

⚠ **Ce que ces chiffres ne disent PAS, mesuré sur un échantillon régulier de 200 images** :
- les modèles `face_plate` encadrent la TÊTE, WIDER le visage serré — à IoU 0,5 une boîte qui
  couvrirait le visage au floutage compte comme un oubli ET une fausse alerte. Au critère du
  floutage (une détection recouvre ≥ 80 % du visage sans dépasser 16 fois son aire),
  `yolo11l_face_plate_signs` couvre **31 %** des visages et **90 %** de ses détections tombent sur un
  visage : sa précision réelle est bonne, son rappel est réellement faible (il rate les foules et
  les petits visages). Les huit `yolov8*_face_plate_*` couvrent 18 – 29 %, utiles à 68 – 79 % ;
- ce critère seul est trop strict pour une boîte SERRÉE (lindevs : 57 % couverts contre 65 % à
  IoU 0,5 sur le même échantillon) — un critère de floutage juste serait l'UNION des deux ;
- les deux lindevs sont probablement entraînés sur WIDER train (non vérifié : ni le catalogue ni
  une recherche ne le disent) — leur score sur WIDER val serait alors optimiste.
  → **Vérifié le jour même** (relevé de Fabien : la ligne `platform_ref` du catalogue nommait le
  dépôt, il suffisait de l'ouvrir) : `github.com/lindevs/yolov9-face`, entraînés sur **WIDERFace**,
  licence **MIT** déclarée par l'auteur (le catalogue porte `agpl-3.0` pour s et t, hérité
  d'Ultralytics à la découverte — les deux se montrent, rien n'est tranché).
Le classement ne change sous aucun des trois critères. **Sélection automatique qui en découle**
(Q3, toujours provisoire) : cran 20 → lindevs-s ; cran 50 → + lindevs-t ; cran 90 →
+ `yolo11l_face_plate_signs`. *(Périmée le soir même, cf. le bloc suivant.)*

**Suite du 2026-10-11 — de meilleurs détecteurs de visages, mesurés sur le banc complet.**
Recadrage de Fabien : on n'avait que les PLUS PETITS lindevs (s, t), et EgoBlur avait été récupéré
justement pour mieux faire — compléter la collection, comparer, vérifier les données
d'entraînement, chercher les entraînements YOLO26.
- **Installés par la route commune** (candidat `github` à fichiers déclarés → `request_install` →
  `install_from_spec`), empreinte SHA-256 épinglée par fichier. Les versions GitHub ne publient pas
  de `digest` : téléchargées une fois à part, empreinte mesurée, taille égale à celle de l'API.
  | fichier | version | SHA-256 (début) | entraîné sur | licence |
  |---|---|---|---|---|
  | `yolov9m-face-lindevs.pt` | `lindevs/yolov9-face:1.0.0` | `bda08ea1…` | WIDERFace | MIT |
  | `yolov9c-face-lindevs.pt` | idem | `b97c52c4…` | WIDERFace | MIT |
  | `yolov9e-face-lindevs.pt` | idem | `8f3410c7…` | WIDERFace | MIT |
  | `yolo26n-face.pt`, `yolo26s-face.pt` | `akanametov/yolo-face:1.0.0` | `c6a54051…`, `6f1485ac…` | WIDERFace | GPL-3.0 |
  | `yolov11l-face.pt`, `yolov12l-face.pt` | idem | `ba0000a5…`, `e6c2424d…` | non dit (WIDER probable) | GPL-3.0 |
  Empreintes complètes : le `spec` des candidats et le journal d'installation.
- ⚠ **Constaté** : quatre installations interrompues APRÈS le téléchargement par un redémarrage
  des workers (~11 h 44), candidats restés `proposed`. Redemandées par `request_install`, qui est
  idempotent (fichier déjà à la bonne empreinte = gardé) ; les sept candidats sont soldés.
- ⚠ **Constaté** : la ligne de catalogue créée par la synchronisation après installation PERD la
  licence et le `platform_ref` du candidat pour les poids akanametov (`license` vide). Le rapport
  retombe sur une table de licences par famille ; la cause dans la synchro reste à chercher.
- **Autres YOLO26 visages repérés, non installés** : ammirosoh `yolo26n/s-face`,
  `theminji/yolo26n-face-detection`, poptoz. **YOLO-Face d'Ultralytics** (`yolo-face.ai`,
  détection + analyse de visages) est annoncé — Fabien : prévu pour **2027** ; il entrera au banc
  à sa sortie.
- **EgoBlur visages (gen1)** : poids distribués par Meta sur formulaire, déposés par Fabien puis
  rangés dans `MODEL_PATHS['vision']['egoblur']` ; déclaré dans `egoblur_backend.SUPPORTED_MODELS`
  et `FRAME_DETECTORS`. Réglé sur 200 images : rappel 39,9 % à 600 px de petit côté, 44,4 % à
  1000 (retenu), 45,4 % à 1400 ; seuil 0,1 (précision 85 %). Le modèle exporté rend **au plus 100
  boîtes par image** : une foule le sature. La gen2 (exige detectron2) n'est pas intégrée.
- **Banc complet** (même protocole que le bloc précédent, 3 226 images, 39 708 visages) :
  | modèle | rappel | précision | grands | moyens | petits | < 16 px |
  |---|---|---|---|---|---|---|
  | `yolov9e-face-lindevs` | **82,4 %** | 79,8 % | 96,6 % | 94,0 % | 87,7 % | **68,3 %** |
  | `yolov9c-face-lindevs` | 82,0 % | 79,2 % | 96,9 % | 94,1 % | 87,4 % | 67,4 % |
  | `yolov11l-face` | 81,5 % | 82,2 % | 96,9 % | 94,0 % | 87,4 % | 66,2 % |
  | `yolov12l-face` | 81,5 % | 82,5 % | 95,9 % | 93,6 % | 87,4 % | 66,6 % |
  | `yolov9m-face-lindevs` | 80,8 % | 82,9 % | 96,4 % | 93,7 % | 87,0 % | 65,0 % |
  | `yolov9s-face-lindevs` | 77,5 % | 85,7 % | 95,6 % | 92,5 % | 84,1 % | 59,6 % |
  | `yolo26s-face` | 76,6 % | 84,4 % | 95,4 % | 91,3 % | 81,8 % | 59,8 % |
  | `yolov9t-face-lindevs` | 74,2 % | 85,4 % | 94,8 % | 91,0 % | 80,7 % | 54,8 % |
  | `yolo26n-face` | 72,6 % | 83,1 % | 94,4 % | 90,0 % | 78,6 % | 53,0 % |
  | `egoblur-face-gen1` | 56,7 % | 87,0 % | 96,6 % | 87,2 % | 65,0 % | 23,6 % |
  Lecture : les gros modèles gagnent **5 points** sur lindevs-s, presque tout sur les petits
  visages, au prix de 6 points de précision. Les YOLO26 d'akanametov ne battent pas les YOLOv9 de
  même taille. EgoBlur trouve les grands visages aussi bien que les meilleurs mais s'effondre sous
  32 px (et sur les foules, plafond de 100 boîtes) : sur WIDER il ne remplace pas les YOLO ; son
  terrain (caméra embarquée) n'est pas celui de WIDER — c'est le banc sur nos images qui tranchera.
- ⚠ **Le temps par image du banc ne classe PAS les modèles** : 685 ms pour EgoBlur, premier de la
  campagne, puis 133 ms pour `yolov9e` contre 537 pour `yolov9s` mesuré la veille. Mesuré à part
  (`lindevs-s`) : lecture de l'image sur le partage ~168 ms, modèle seul 45 – 53 ms, le reste = les
  deux passes. Le cache du partage décide de l'ordre.
- **Sélection automatique, désormais sur la mesure** (toute la classe `face` est mesurée sur la
  même référence) : cran 20 → `yolov9e` ; cran 50 → + `yolov9c` ; cran 90 → + `yolov11l-face`.
  ⚠ Le cran **Rapide** prend ainsi le plus GROS modèle : la sélection classe sur le seul taux
  d'oubli. Faire entrer la vitesse dans ce cran est une question ouverte (non tranchée, non codée).
- **ONNX** (demande de Fabien) : l'ONNX publié par lindevs pour `s` est à taille FIXE (échec à
  1280 : « invalid dimensions ») et plus lent que le `.pt` (70 ms contre ~50) ; le chemin de
  l'Anonymizer ne lit d'ailleurs jamais de `.onnx` pour un détecteur `yolo`, et
  `onnx_utils.convert_anonymizer_models_to_onnx` pointe encore sur l'ancien dossier
  `AI-models/anonymizer/models--ultralytics--yolo`. TensorRT reste à mesurer ; le premier gain
  est ailleurs (lecture des images, deux passes).
- **Rapport généré** : `/reports/anonymizer/` (`scripts/reports/build_anonymizer_report.py` →
  `wama_rapport_anonymizer.html`), même enveloppe que le rapport du Transcriber, chiffres lus en
  base, sélection recalculée par `select_best_models_by_precision`.

**Suite du 2026-10-10 (soir) — CodeFormer : ses poids passent par la route du CATALOGUE.**
Demande de Fabien : corriger le repli de `setup_avatarizer.sh` en respectant tout le
fonctionnement de WAMA pour les poids (docs relues : AGENTS « ajout d'un modèle », poids hors
HuggingFace, ROADMAP §5b, README du vendor). Mesuré : les DEUX branches de l'étape 5 étaient
fausses — le script de CodeFormer écrit dans `./weights/` relatif au répertoire courant (la racine
du dépôt) et tire les poids d'entraînement ; le repli `basicsr` posait `codeformer.pth` à plat,
prenait la détection chez facexlib, omettait deux fichiers.
- **L'app DÉCLARE** les quatre fichiers que le code vendorisé lit (`CODEFORMER_RELEASE` : version
  `sczhou/CodeFormer:v0.1.0`, chemin, taille, empreinte — mesurées sur les fichiers installés,
  tailles égales à celles de la version) ; `CODEFORMER_WEIGHTS_SUBDIRS` en dérive (copie du
  backend tenue égale par un test).
- **La découverte** pose `install_dir` (`MODEL_PATHS`) et cette déclaration sur la ligne ;
  **`spec_for_catalog_row`** en dérive un descripteur `github` à fichiers déclarés, AVANT le
  `hf_id` (qui aurait tiré le dépôt HF) ; **le pilote `github`** gagne cette variante (mêmes
  verrous fichier par fichier, dossier sous la racine, fichier en place à une autre empreinte =
  arrêt AVANT tout téléchargement) ; **`pull_model <clé>`** = le jumeau CLI du bouton
  « Installer » (journal `cli`), une clé absente n'est plus prise pour un nom Ollama.
- `setup_avatarizer.sh` étape 5 : `sync_models` puis `pull_model avatarizer:codeformer`.
- Réel : variante éprouvée par un vrai téléchargement (`RealESRGAN_x2plus`, 67 Mo, dossier jetable
  sous la racine) ; en un processus, découverte neuve → `pull_model` : 4 fichiers GARDÉS, 0
  téléchargé, journal `cli SUCCESS`.
- ⚠ **Constaté** : une synchronisation lancée par un worker resté sur l'ancien code (relancé à
  17 h 08, déclaration modifiée à 18 h 47) a RÉÉCRIT la ligne sans `install_dir` — chaque
  `manage.py` déclenche une réconciliation au démarrage (`apps.ready()`). Tant que les workers ne
  sont pas relancés, la ligne perd sa déclaration au prochain passage.

**Suite du 2026-10-10 (nuit) — audit « rien de réinventé, aucun chemin parallèle » (demande de
Fabien) sur les commits `0ec1d92e` → `9073a06b`.** Chaque ajout confronté à l'existant ; trois
écarts de mon fait, soldés :
- **`pull_model <clé>` appelait `install_from_spec`** — le pilote INTERNE. Or `request_install`
  est « UNE SEULE ROUTE d'installation depuis l'extérieur » (sa docstring, 2026-09-19) : la clé
  sautait la garde d'espace disque, le refus « déjà téléchargé », la reprise d'une installation en
  cours et le suivi de la tâche. La commande fait désormais `request_install(clé, via='cli')`,
  comme la vue et l'assistant. Et le marcheur d'app `install_requires <app> --apply` existait
  déjà (2026-08-31) : il enfile `avatarizer:codeformer`, requis par le manifeste de l'app.
- **`_file_sha256`** recopiait `wama/common/utils/provenance.sha256_of`, la brique commune
  d'empreinte (voix, révisions, pipeline) : elle est appelée, sans son plafond de 512 Mo ; et
  `download_asset` rend l'empreinte calculée au fil du flux — la prospection ne relit plus le
  fichier qu'elle mesure.
- **Le pilote `yolo` écrivait `https://github.com/…` en dur** à côté du pilote `github`, qui
  dérive son adresse et son proxy de la source déclarée : les deux passent par `github`.
- Retiré : `avatarizer/model_config.CODEFORMER_WEIGHTS_SUBDIRS`, sans consommateur (le backend
  porte la sienne) ; la garde compare le backend à la déclaration des fichiers.
- Vérifié sans écart : `download_asset` (seul téléchargement contrôlé ; les autres sont propres
  aux apps), pas de poids dans la voie vendor, `github_folder_name` frère de `hf_folder_name`,
  `_estimated_vram`/`_dominant_format` EXTRAITS (aucun autre calcul), `enforce_category_facts`
  sur `models.model_type_for_task`, `backend_model_id` adopté (egoblur compris).
- ✅ *(relevé du 2026-12-26 : les trois points sont soldés depuis le 12/10 (ci-dessous).)* Signalés, non
  tranchés : le jeton `GITHUB_TOKEN` lu en direct par `benchmark_sync` et par
  `prospector.github_release` (copié du premier) — la source `github_api` ne déclare pas de clé
  (`external_sources.api_key`), et la déclarer change `is_configured` ; le marcheur
  `install_requirements` appelle `dispatch_install` sans la garde d'espace disque ; la carte du
  model manager écrit son lien vers HuggingFace depuis `hf_id` (gabarit), alors que
  `platform_url` sert déjà l'action « Voir sur la plateforme » ; l'étape 4 de
  `setup_avatarizer.sh` (MuseTalk) télécharge encore elle-même.
  → *Soldés plus bas (renvois ajoutés le 2026-10-31)* : jeton GitHub → ✅ 2026-10-12, clé facultative
  (`ExternalSource.api_key_optional`, `external_sources.py:783`) ; garde d'espace du marcheur → ✅
  2026-10-10, « Suite (nuit, 2) » ci-dessous ; MuseTalk → ✅ 2026-10-11, « Suite (après-midi) ».

**Suite du 2026-10-10 (nuit, 2) — UNE route d'installation, tenue par des tests (Fabien : « 1 seule
route, universelle » ; « la garde d'espace disque existe… il faut la remettre »).**
- **La garde d'espace disque n'a jamais été retirée** (`git log -G` : aucun commit de la session
  ne touche un appel ; elle est dans `request_install` depuis le 19/09, avant dans la vue). Elle
  manquait aux entrées LATÉRALES : le marcheur `install_requirements` enfilait la tâche lui-même
  depuis sa création (31/08) et l'unification du 19/09 ne l'a pas vu ; `pull_model <org/dépôt>`
  téléchargeait en direct (`pull_hf_model`). Le marcheur demande désormais par `request_install`
  (voie `app_requirements` ; un refus d'espace fait échouer la marche et se dit).
- `pull_model <org/dépôt>` : la ligne du catalogue qui porte ce `hf_id`, sinon sa proposition
  (recherche nommée `seed_hf_search`, celle de l'assistant), puis `request_install`.
  `--category`/`--family`/`--dry-run` retirés (ils ne servaient que le téléchargement nu).
- Profondeur (Lab) : `huggingface:depthpro` et `huggingface:zoedepth-kitti` déclarent leur
  `install_dir` — le dossier dérivé est celui que lit `depth_engine` ; Cam Analyzer renvoie au
  bouton / `pull_model huggingface:<clé>` au lieu d'un `pull_model apple/DepthPro-hf` nu.
- Page du model manager : le bouton « Installer » lit `installable` (= `spec_for_catalog_row`,
  propriété `AIModel.is_installable`) au lieu de recopier `hf_id` + `install_dir` en JavaScript ;
  le lien de la carte est `platform_url` (même règle que « Voir sur la plateforme » ; repli
  `hf_id` : les cartes HF inchangées) — les versions GitHub et les 10 modèles Ollama gagnent leur
  lien. Smoke sur serveur jetable : 131 liens, 0 erreur JS.
- **Tests qui tiennent la route** (`tests_install_history`) : seul `request_install` appelle
  `dispatch_install` ; les pilotes internes (`install_from_spec`, `install_candidate`, `pull_*`)
  n'ont pour appelants que la route — liste EXACTE, un appelant de plus fait échouer la suite ;
  le marcheur et `pull_model` passent par la demande ; les lignes de profondeur sont installables
  au bon dossier ; la page lit les règles du serveur. Contre-épreuve sur HEAD : les gardes
  relèvent `dispatch_install <- install_requirements` et les appels nus de `pull_model`.
- ⏳ **Décisions attendues (formulées pour Fabien)** :
  1. `pull_model <nom Ollama>` télécharge encore en direct (`pull_ollama_model`) — seul écart
     nommé dans la garde : aucune « proposition nommée » Ollama n'existe (la recherche nommée est
     HF). Soit on écrit ce semis (pendant de `seed_yolo_candidate`), soit on retire la branche.
     → ✅ 2026-10-11 : `prospector.seed_ollama_candidate` (« Suite du 2026-10-11 », 1A ;
     `pull_model.py:20-24`).
  2. Jeton GitHub : `GITHUB_TOKEN` lu dans l'environnement par deux lecteurs, hors de
     `external_sources` (qui gère les clés de toutes les autres sources) ; le déclarer ferait
     passer la source pour « non configurée » sans jeton (`is_configured`), alors qu'il est
     facultatif. Il faut un drapeau « clé facultative » — fichier en cours chez une autre instance.
     → ✅ 2026-10-12 : `ExternalSource.api_key_optional` (`external_sources.py:783`, « Suite du
     2026-10-12 — fin du chantier « fichiers déclarés » »).
  3. Téléchargeurs d'app hors route, sans garde : enhancer (QualityScaler, au démarrage de
     `runserver`), anonymizer (`.pt` YOLO au traitement — autre instance), face_analyzer
     (MediaPipe, dans le dossier de l'app, hors `AI-models`).
     → ✅ 2026-10-11 : pilote `files` (`model_installer.pull_declared_files`), enhancer et
     face_analyzer déclarés (« Suite du 2026-10-11 (après-midi) »).
  4. MuseTalk (`setup_avatarizer.sh` étape 4) : le script du dépôt tire plusieurs dépôts ;
     à déclarer comme CodeFormer après MESURE de ce que le code lit.
     → ✅ 2026-10-11 : onze fichiers déclarés (même « Suite (après-midi) »).

**Suite du 2026-10-10 (nuit, 3) — un GGUF du Hub installé PAR OLLAMA : la route existante, un
seul geste étendu.** Décision de Fabien : « ajouter les meilleurs » OCR des classements. Les
notes sont en base (olmOCR-Bench) :

| modèle | note |
|---|---|
| Infinity-Parser2-Pro | 87,6 — attend le disque de 4 To |
| LightOnOCR-3-4B | 86,3 |
| Chandra-2 | 85,8 |
| dots.mocr | 83,9 |
| LightOnOCR-2 (Albert) | 83,2 |
| GLM-OCR | 75,2 |

PaddleOCR-VL-1.6 a 78,9, mais sur MDPBench, un autre banc.

**Mesuré : leurs architectures manquent à notre transformers.** On est en 4.57 et `patches/` ne
porte aucun backport transformers 5. Mais ces modèles sont publiés en GGUF, et Ollama les exécute
sans venv, comme il exécutait Qwen 3.5/3.6 MoE.

Deux propositions de la session étaient des chemins parallèles, corrigées par Fabien :
- un backend Hugging Face générique écrit à la main ;
- une « installation hf.co » neuve.

**Ce qui manquait, relu au code :** la route avait toutes les pièces sauf une. Choisir une
variante GGUF d'une proposition Hugging Face téléchargeait le fichier seul (`allow_patterns`), et
rien ne le lisait.

- **`prospector.spec_for_choice`.** Un fichier `.gguf` dont la tâche est servie par un backend au
  moteur `ollama` devient `{'kind': 'ollama', 'ref': 'hf.co/<dépôt>:<quant>', 'task', 'base_model'}`
  (clé `base_hf_id` jusqu'au 2026-10-27, renommée au vocabulaire de la carte du Hub).
  - La tâche se résout par `backend_for_engine('ollama', '', task=…)`, la résolution commune, et non
    par une liste tenue dans le prospecteur.
  - La quantification est lue dans le nom du fichier (`_gguf_quant`, convention llama.cpp). Un dépôt
    à fichier unique n'a pas d'étiquette : Ollama prend alors le fichier par défaut.
- **`install_options`** marque ces lignes `driver: 'ollama'` (libellé « (par Ollama) »). Il ne
  propose plus les projecteurs de vision `mmproj` : trois apparaissaient comme des niveaux de
  quantification de PaddleOCR-VL. Ollama tire le projecteur lui-même.
- **`install_candidate`**, dans sa branche Ollama existante (garde de disque, remplacement,
  provenance), tire le nom du descripteur s'il en porte un, sinon celui du candidat, comme avant.
  La provenance transporte la tâche et le modèle canonique.
- **`provenance.identity_for_spec`**, pour une référence `hf.co/…`, rend :
  - `platform_ref` = le dépôt GGUF, d'où le modèle vient ;
  - ~~`hf_id`~~ **`base_model` + `base_model_relation: quantized`** (depuis le 2026-10-27) = le
    modèle canonique, c'est-à-dire ce qu'il est, par lequel le banc l'apparie — lu par
    `AIModel.quantized_base` ; voir §« Session du 2026-10-27 ».
- **`FAMILLES_OLLAMA`** déclare `paddleocr-vl`, `chandra-ocr`, `lightonocr` et `dots.mocr` (tâche
  `ocr`, réglage langue). La famille se lit sur le **nom du dépôt** (`_ollama_family`), parce que le
  publieur d'une quantification ne dit rien du modèle. Un GGUF non déclaré reste un modèle de chat,
  sans deviner.
- **`GlmOcrBackend`** était exécutable seulement si Ollama servait GLM-OCR. Il l'est désormais dès
  que le démon répond (`_MoteurOllama.missing_packages`, sonde commune) : il sert tout OCR tenu par
  Ollama, et le modèle arrive par sa clé. Retirés, sans appelant : `_MODEL_NAMES`,
  `_find_glm_ocr_model`, `ollama_serves_glm_ocr` et une copie de l'adresse de l'hôte.
- **L'assistant** : outil `get_install_options`. C'est le même corps que les options de la page, et
  il est gardé `model_manager` parce qu'il écrit le relevé des variantes et appelle le Hub. Sans
  lui, les paramètres `variant_ref` et `variant_file` d'`install_model` étaient impossibles à
  remplir. Une première version mettait ces options dans `get_ai_model` : c'est un outil de lecture
  ouvert à tous, qui aurait écrit en base. Retirée ; `get_ai_model` rend la note de banc.

Contre-épreuve : un GGUF d'une tâche qu'Ollama n'exécute pas reste un téléchargement du Hub, par
exemple MiniMax-Music3, lu par audio.cpp.

Tests : `tests_ollama_hub_gguf` (14), plus la garde des outils d'écriture de
`RouteUniqueDInstallationTest`.

Restes :
- 🔄 Éprouver par l'assistant `get_install_options` → `install_model` sur PaddleOCR-VL-1.6,
  Chandra-OCR-2 et LightOnOCR-3-1B, puis vérifier en base la tâche `ocr`, le select du reader et
  une exécution — installations LANCÉES par l'assistant le 11/10, cf. « Suite du 2026-10-11 (2) ».
- ✅ ~~L'OCR d'Albert (LightOnOCR-2) n'a pas de backend~~ — branché le 2026-12-05 (LightOnOCR-3-4B
  depuis le 01/12), cf. « Session du 2026-12-05 » plus bas.
- ⏳ Évaluation interne par profil d'entrée (manuscrit d'abord), sortie structurée du reader vers
  le Writer.

**Suite du 2026-10-11 — décisions de Fabien sur les quatre restes (« 1A, puis 4, puis 3 app par
app, puis la clé facultative »).**
- ✅ **1A** (`c75dd0d`) : `pull_model <nom Ollama>` passe par sa PROPOSITION
  (`prospector.seed_ollama_candidate`, pendant de `seed_yolo_candidate` : existence au manifeste
  du registre, poids par `weight_for_spec`) puis par `request_install`. La purge de
  `prospect_ollama` épargne une demande nommée (rôle `named`). La garde des appelants des pilotes
  n'a plus d'exception.
- 🔎 **4 — MuseTalk, MESURÉ** (code vendorisé au commit `0a89dec`, lancé `cwd=vendor/musetalk`) :
  l'inférence v1.5 lit `./models/…` — un lien `vendor/musetalk/models → AI-models/models/lipsync/
  musetalk` que RIEN ne crée (posé à la main en février ; la voie vendor l'ignore, `ignore:
  models`). Fichiers lus : `musetalkV15/{unet.pth,musetalk.json}` (TMElyralab/MuseTalk),
  `sd-vae/{config.json,diffusion_pytorch_model.bin}` (stabilityai/sd-vae-ft-mse),
  `whisper/{config.json,preprocessor_config.json,pytorch_model.bin}` (openai/whisper-tiny),
  `dwpose/dw-ll_ucoco_384.pth` (yzd-v/DWPose) — tailles du Hub = tailles sur disque ; hors Hub :
  `face-parse-bisent/79999_iter.pth` (Google Drive), `resnet18-5c106cde.pth`
  (download.pytorch.org), et `s3fd-619a316812.pth` (adrianbulat.com) tiré par `load_url` dans
  **`$HOME/.cache/torch`** — hors `AI-models`, ce que la règle « poids hors $HOME » interdit.
  `syncnet/latentsync_syncnet.pt` (1,5 Go) n'est lu que par l'ENTRAÎNEMENT. L'étape 4 de
  `setup_avatarizer.sh` appelle un `scripts/download_weights.py` qui n'existe pas (le dépôt a
  `download_weights.sh`), et son repli ne tire que `TMElyralab/MuseTalk`.
- 🔎 **3 — téléchargeurs d'app, MESURÉS** :
  - enhancer : la source « principale » (versions GitHub de QualityScaler) ne publie PLUS aucun
    fichier (10 dernières versions, 0 fichier) ; le repli `svjack/AI-onnx` (miroir tiers, sans
    licence déclarée, commit `be603874`) sert des fichiers aux empreintes IDENTIQUES aux 7 ONNX
    installés. Tailles déclarées fausses (22 Mo annoncés pour 2,4 Mo, 4 Mo pour 33 Mo, 30 Mo
    pour 0,4 Mo). La découverte ne crée de ligne que pour un fichier présent.
  - face_analyzer : `face_landmarker.task` (3,7 Mo) tiré de storage.googleapis.com (adresse
    versionnée `float16/1`), posé dans le dossier de l'APP ; aucune ligne de catalogue.
  - anonymizer : `.pt` YOLO v8/v11 d'`ultralytics/assets` — la voie `yolo` de la route les sert
    déjà (`seed_yolo_candidate`) ; autre instance sur l'app.
- ✅ *(relevé du 2026-12-26 : route étendue le 11/10, le pilote `files` tire de toute origine figée.)*
  **Décision attendue (extension de route)** : la variante « fichiers déclarés » ne sait tirer
  que d'une version GitHub. Enhancer, Face Analyzer et MuseTalk demandent qu'un fichier déclaré
  nomme SA source déclarée (`huggingface` à un commit, `github` à un tag, adresse fixe d'une
  source du registre), mêmes verrous (empreinte + taille, `download_asset`, refus d'un fichier
  différent en place, sous la racine des modèles).

**Suite du 2026-10-11 (2) — l'installation OCR éprouvée PAR L'ASSISTANT : sept défauts de la
chaîne, lus dans `tool_steps`.** Quatre tours réels sur Albert (fils web n° 38, 40, 41), outils
non bouchonnés, compte réel. *(Ces fils, et le n° 42, ont été effacés le jour même à la demande de
Fabien : créés sur son compte, invisibles de son chat, deux réponses fausses dedans. Ce bloc en
est la seule trace.)* Les deux premiers n'ont rien installé ; le quatrième a lancé les
quatre installations. Chaque défaut est corrigé à sa SOURCE, avec contre-épreuve
(`tests_ollama_hub_gguf`, `tests.FaitsDeLaCarteTest`) :

| fil | défaut mesuré | correctif |
|---|---|---|
| 38 | `list_ai_models(app='reader', include_proposed=True)` filtrait sur `source='reader'` : 2 lignes rendues, aucune des 16 propositions OCR (`source='huggingface'`) ni l'OCR d'Ollama | le filtre `app` = sa source **OU** le domaine que ses selects de modèle déclarent (`options_query`, `model_selector.domain_q`) — le domaine qui peuple déjà le select |
| 38 | `search_models` ne rendait que les dépôts qu'il ÉCRIT : Chandra-OCR-2, déjà proposé par un classement mais étiqueté hors périmètre par le Hub, comptait « skipped » sans clé | le résultat porte `catalog` (les clés du catalogue qui répondent), y compris quand le Hub refuse (429) ; un mot absent du catalogue (« … Ollama ») ne les éteint plus |
| 38 | une proposition qui EST un dépôt GGUF (`mradermacher/PaddleOCR-VL-1.6-GGUF`, écrite par la recherche) offrait ses « poids pleins » : le dépôt ENTIER par le Hub (4,1 Go, toutes quantifications) vers un dossier que rien ne lit — ses propres fichiers n'étaient pas proposés | si sa tâche est servie par Ollama : ses fichiers GGUF sont les options (`own_gguf`, relevé une fois), sans poids pleins ; sans variante, `request_install` refuse (`variant_required`) — ou prend le fichier unique |
| 40 | aucune proposition ne portait de modalités (`card_facts` ne posait que la tâche) : `modality='image'` les écartait toutes | `_task_capabilities` : modalités et entrées impliquées par la tâche (`default_inputs_for`, la dérivation de la découverte Ollama et des distants), redérivées quand un banc change la tâche ; la lecture déduit celles d'une ligne qui n'en déclare pas |
| 41 | une VARIANTE demandée comme clé (`proposed:hf:<dépôt variante>`) : refus muet | le refus nomme la proposition qui la porte et dit `variant_ref` (`variant_owner_keys`) |
| 41 | suivre l'installation : la proposition disparaît à l'installation, `get_ai_model` (renvoyé par la docstring) ne la lit plus ; le modèle a pris le `task_id` pour un job de dev | le résultat d'`install_model` porte `next_step` (rappeler `install_model` rend l'avancement) |
| 37→41 | gpt-oss : appel natif sans nom | outils déclarés nativement — `WAMA_LLM.md §2026-10-10` |
| 41 | le canonique d'un dépôt GGUF : la ligne installée portait le dépôt du publieur (`hf_id`), le banc (dépôt exact) ne l'appariait pas | la proposition garde le `base_model` de sa carte ; `spec_for_choice` en fait le `base_hf_id` (un seul : une fusion n'est le canonique d'aucune) |
| essai | **PaddleOCR-VL-1.6 et LightOnOCR-3-4B installés AVEUGLES** : leurs dépôts de quantification (mradermacher) n'ont pas de projecteur `mmproj` — Ollama : « image input is not supported », texte vide ; et le « auto » du Reader avait tiré LightOnOCR-3-4B | une tâche servie par Ollama qui LIT des images (`default_inputs_for`) n'offre et n'accepte un GGUF que d'un dépôt qui porte son `mmproj` (`_needs_projector`, `own_projector`) ; sinon refus `not_installable` qui le dit |

**Essai réel** (image typographiée générée, porte commune `backend_instance_for_key`, après
installation) : le select du Reader liste les 5 OCR d'Ollama ; **Chandra-OCR-2 lit** (HTML à
boîtes, son format natif), **GLM-OCR lit** (en se répétant) ; PaddleOCR-VL et LightOnOCR-3-4B
aveugles (ci-dessus) ; `lm-kit/lightonocr-3-1b-lmk` voit mais BOUCLE (« token repeat limit
reached »). Les trois ont été **désinstallés** par le corps du bouton (`uninstall_model`, voie
`claude-code` — l'assistant n'a pas d'outil de désinstallation) : 6 Go rendus, « auto » revenu à
`glm-ocr`.
→ *2026-12-04 : essai mené avec UNE consigne pour tous les OCR ; chacun reçoit depuis la sienne, et
LightOnOCR-3-4B est installé avec son projecteur (« Session du 2026-12-04 — LightOnOCR-3-4B »).*

⚠ **La ligne `huggingface:Mungert/PaddleOCR-VL-1.6-GGUF`** (0,36 Go, 2026-10-10 20:51) n'a AUCUN
événement d'installation (`InstallEvent`) : elle est arrivée HORS de la route (téléchargement à
la main), puis rangée par le balayage des installés. Rien ne la lit. Retrait à décider (Fabien).

⚠ **Le dépôt OFFICIEL `lightonai/lightonocr-3-1b` existe** : la prospection par classement l'a vu
le 10/10 mais le Hub l'a refusé (429). L'assistant a donc installé un reconditionnement tiers
(`lm-kit/lightonocr-3-1b-lmk`, F16). À reproposer l'officiel quand le Hub répond.

⚠ **Lenteur mesurée, pas un défaut de la route** : `sync_models` 1 555 s et 1 098 s, en
chevauchement (prospection lancée par l'assistant + une synchro par installation) — les
installations attendent leur enregistrement ; l'import d'un processus neuf a pris 3 min 54
(14 s de calcul).

**Suite du 2026-10-11 (après-midi) — extension de la route et téléchargeurs d'app, décisions de
Fabien** (« option A : si tu trouves une version officielle, autant passer par là ; ok pour le
miroir ; il faut aligner l'intégration des modèles d'où qu'ils viennent et garder toujours
l'info de leur provenance »).
- ✅ **Pilote `files`** (`model_installer.pull_declared_files`, remplace la variante
  `pull_github_files` du 10/10) : une app DÉCLARE ses fichiers, chacun avec son ORIGINE parmi les
  sources déclarées — `huggingface` figé à un COMMIT (une branche est refusée), `github` à un tag
  exact, ou une adresse fixe sous une source de la famille « Outillage et poids »
  (`external_sources`) ; taille ET empreinte épinglées ; chemin relatif sous le dossier de l'app,
  lui-même sous la racine des modèles ; `download_asset` commun ; proxy de la source du fichier.
  La provenance voyage : déclaration de l'app → `extra_info['declared_files']` de la ligne →
  résultat de l'installation fichier par fichier (adresse, empreinte, `kept`/`downloaded`), donc le
  journal. Aucune identité n'est déduite d'une origine : un miroir n'est pas un auteur. Deux
  sources ajoutées : `mediapipe_models` (Google), `face_alignment` (site de l'auteur de la lib).
- ✅ **Enhancer** : les sept ONNX déclarés (origine : miroir `svjack/AI-onnx` figé à `be603874`,
  empreintes identiques aux fichiers en service, sans licence déclarée — accepté) ; la découverte
  liste un modèle déclaré même ABSENT (installable) ; téléchargement au démarrage,
  `model_downloader.py` et `download_enhancer_models` RETIRÉS (`REMOVAL_LEDGER R111`) ; les
  `size_mb` faux remplacés par les tailles mesurées.
- ✅ **Face Analyzer** : `face_landmarker.task` (versionné dans le dossier de l'app, retéléchargé
  là sans contrôle) déplacé sous `MODEL_PATHS['vision']['mediapipe']`, déclaré à son adresse
  OFFICIELLE (`float16/1`, mêmes octets que la copie versionnée), ligne
  `face_analyzer:mediapipe-face-landmarker` ; l'app ne télécharge plus — un absent dit
  « Installer ». ⚠ La docstring de `model_config` disait MediaPipe « embarqué dans la roue » : vrai
  pour l'API legacy seule.
- ✅ **MuseTalk** : onze fichiers déclarés (quatre dépôts du Hub figés, `resnet18` sur
  download.pytorch.org, S3FD sur le site de l'auteur de face-alignment — pour ces deux-là le début
  de l'empreinte est DANS le nom, convention torch.hub, et concorde — et BiSeNet `79999_iter.pth`
  par un miroir du Hub, l'officiel n'étant que sur Google Drive) ; chaque origine téléchargée à
  blanc et vérifiée à l'empreinte le 11/10. Le backend crée le lien `vendor/musetalk/models`
  (`_ensure_models_link`) et pose `TORCH_HOME` dans l'environnement du SOUS-PROCESSUS : S3FD
  (89,8 Mo) déplacé de `$HOME/.cache/torch` vers `lipsync/musetalk/torch/hub/checkpoints/`.
  Présent = les onze fichiers. `setup_avatarizer.sh` étape 4 → `pull_model
  avatarizer:musetalk-v1.5`. Les `MUSETALK_DIR`/`CODEFORMER_DIR` périmés de `model_config`
  retirés (aucun lecteur).
- 🔎 **SyncNet** (`syncnet/latentsync_syncnet.pt`, 1,4 Go, ByteDance/LatentSync) : lu par
  l'entraînement SEUL (`train.py`, perte de synchronisation lèvres/audio) ; hors de la
  déclaration. Le garder ou le retirer : décision de Fabien (re-téléchargeable depuis le dépôt
  officiel).
- ✅ *(relevé du 2026-12-26 : tous soldés, la liste des dérives est vide depuis le 18/10
  (`tests_install_route.DRIFT_BUDGET`).)* Restent : l'anonymizer (voie `yolo` existante — autre instance
  sur l'app) ; la désinstallation
  d'une ligne à fichiers déclarés (le retrait ne sait viser qu'un dossier) ; les poids DeepFace
  (tirés par la lib à l'usage, dans `AI-models` grâce à `DEEPFACE_HOME`, mais non installables par
  la route) ; la clé facultative `GITHUB_TOKEN` (proposition faite).

**Suite du 2026-10-11 (3) — les quatre décisions OCR de Fabien (« ok pour les 4 »), et trois
défauts que leur exécution a trouvés.**
- ✅ Retirés par le corps du bouton (`uninstall_model`) : les poids pleins
  `PaddlePaddle/PaddleOCR-VL-1.6` (1,8 Go, tirés par l'assistant avant la règle du projecteur) et
  la ligne hors route `Mungert/PaddleOCR-VL-1.6-GGUF` (0,4 Go). Fils d'épreuve effacés (`d47e390e`).
- ✅ **Recherche nommée** (`seed_hf_search`) : un dépôt DÉSIGNÉ dont l'étiquette est hors balayage
  est jugé sur la tâche que SA carte déclare (`_rule_for_task`) — `lightonai/lightonocr-3-1b`
  (`image-text-to-text` + tag `ocr`) rendait 0 résultat. Le balayage subi, lui, ignore toujours
  `image-text-to-text` (contre-épreuves dans `tests_named_search`).
- ✅ **Un modèle désinstallé peut être reproposé** (`_installed_repos`) : sa ligne, gardée pour
  l'historique et marquée `uninstalled_at`, comptait comme « déjà chez nous » — LightOnOCR-3-4B
  et PaddleOCR-VL-1.6 rendaient « already » au lendemain de leur retrait.
- ✅ Proposés : `lightonai/LightOnOCR-3-1B` (options par Ollama : `prithivMLmods/…-GGUF`, avec
  projecteur) et `lightonai/LightOnOCR-3-4B` (`prithivMLmods` et `mradermacher` non-i1, avec
  projecteur). **Rien installé** — le choix de variante reste à faire.
- 🔚 **`PaddlePaddle/PaddleOCR-VL-1.6-GGUF` (l'officiel) ne se propose PAS mécaniquement** : sa
  carte ne déclare ni tâche, ni `base_model`, ni étiquette `ocr` — seul son NOM le relie à
  PaddleOCR-VL. Pas d'identité tirée d'un nom ; ⏳ `decision:paddleocr-gguf-officiel` le rattacher à la main, ou s'en passer (Fabien).
- ✅ **Tempête de synchros** — mesurée dans `celery-default.log` / `wama.log` / `gunicorn-error.log`.
  La synchro « de démarrage » (`apps._dispatch_startup_sync`) repartait à CHAQUE worker gunicorn
  recyclé (`max_requests = 1000`) dès que son verrou de 5 min avait expiré : une synchro toutes
  les 5 à 10 min depuis le 09/10 au moins, chacune de 7 à 36 min, jusqu'à quatre simultanées sur
  le worker default. Corrigé : `gunicorn_conf.post_fork` marque un worker né après la première
  fournée (`worker.age > num_workers`, `WAMA_RECYCLED_WORKER`) et il ne dispatche plus ; la tâche
  `sync_models` est à exemplaire unique (verrou `model_manager_sync_running`, 1 h). ⚠ La ligne
  « Lenteur mesurée, pas un défaut de la route » de la section (2) était donc fausse en partie :
  le chevauchement venait de là.
- ✅ **Écriture périmée sur une désinstallation** : une synchro dont le relevé précédait le retrait a
  remis les deux lignes « téléchargées » sept minutes après, fichiers absents, `uninstalled_at`
  effacé — et le retrait refusait ensuite (« dossier de poids introuvable »). `_sync_model` ne
  réécrit plus une ligne désinstallée après son relevé (`seen_at`) ; `uninstall_model` recale une
  ligne dont les poids sont déjà partis (`kind: already_absent`, 0 Go annoncé).
  Tests : `tests_sync_concurrency` (6), `DesinstallationTest`, `tests_named_search` (+4).
  🔴 Relancer gunicorn ET les workers pour que la tempête cesse.

**Suite du 2026-10-11 (4) — le corpus de manifestes SUIT la désinstallation (décision de Fabien).**
- Constat : la régénération du corpus (`ff290948`) y a fait entrer les cinq OCR désinstallés le
  jour même, dont deux GGUF sans projecteur — une composition fausse pour le few-shot, qui pioche
  dans `manifests/models/` (`role_utils.manifest_examples`). Le refresh des « déjà semés »
  réécrivait le manifeste d'une ligne désinstallée ; une clé sans ligne restait sur disque,
  signalée « extraction impossible » à chaque export (`reader:glm-ocr`, sorti par `78c20d85`, y
  était revenu).
- Question de Fabien : garder les manifestes et backends retirés dans un dossier d'ARCHIVE, comme
  exemples ? **Non retenu** : l'archive existe déjà — l'historique git garde chaque manifeste
  commité, daté et motivé ; la désinstallation ne touche jamais au backend (poids seuls) ; la ligne
  de catalogue reste avec son identité. Un dossier d'archive se FIGERAIT dans une forme que
  l'export ne régénère plus (la facette `data` a changé de forme le 07/10), et un modèle retiré
  est souvent un mauvais exemple par construction (hors route, aveugle).
- ✅ Règle : **le corpus des modèles reflète ce qui est installé**. `uninstalled_q()` (models.py)
  est LE prédicat, lu par la prospection et par l'export ; `manifest_export` retire le fichier
  d'une ligne désinstallée ou sans ligne (`_gone_model_keys`, y compris à la clé explicite ;
  `--check` le compte périmé) ; `uninstall_model` appelle `forget_in_corpus`, symétrique de
  l'écriture par `provenance` à l'installation. ⚠ Une ligne ÉCARTÉE (`is_available=False` +
  `exclusion`, le YOLO adetailer du 12/08) garde son manifeste : sa raison est une connaissance.
- Harnais : `WamaTestRunner` pose `MANIFEST_CORPUS_SYNC = False` — une base de test désinstalle
  des clés présentes au vrai corpus (`synthesizer:bark`), le fichier versionné aurait été effacé.
- Tests : `tests_corpus_follows_uninstall` (11).
- ✅ `ollama:llamacpp:96f38c…` au catalogue : empreinte de `qwen3.5:4b`, ligne fantôme de la
  découverte Ollama — corrigée le 2026-10-12, ci-dessous.

**Suite du 2026-10-12 — un manifeste INTERNE d'Ollama pris pour un modèle, et tiré.**
- Mesuré : Ollama 0.40 écrit, à côté d'un modèle tiré, `manifests/…/library/llamacpp/<sha256>`
  (`"runner": "llamacpp"`, couches `"from": "qwen3.5:4b"`), à la même seconde que le modèle
  (07/10 11:22:11). Ce jour-là `ollama list` l'a montré ; la découverte a créé
  `ollama:llamacpp:96f38c…` (même ID, même taille que qwen3.5:4b) — et le sélecteur l'a TIRÉ
  (`wama.log`, 11/10 22:34, `None → ollama:llamacpp:…`). Aujourd'hui `ollama list` ne le montre
  plus, donc la ligne n'était plus relue — et sans `--clean`, rien ne la recalait.
- ✅ `model_registry.is_ollama_runner_alias` : une étiquette qui est une empreinte sha256 complète
  n'est pas un modèle (le nom du moteur n'est pas lu) — appliquée aux DEUX découvertes
  (`ollama list` et le repli par dossier). ⚠ La clé `runner` ne distingue rien : le vrai
  manifeste de qwen3.5 porte `"runner": "ggml"`.
- ✅ `ModelSyncService._drop_ollama_runner_aliases`, à chaque synchro complète : une ligne que la
  découverte refuse par règle n'a jamais été un modèle — retirée sans attendre une découverte
  complète (ce n'est pas une disparition). Son manifeste de corpus sort au prochain export
  (plus de ligne → `_gone_model_keys`).
- Tests : `tests_ollama_runner_alias` (4).
- ✅ (même jour, demande de Fabien) **Un modèle retiré par `ollama rm` HORS de WAMA** gardait sa
  ligne « téléchargée », donc tirable, tant qu'une synchro `--clean` ne passait pas — et `--clean`
  marque indisponible TOUT ce qu'une découverte n'a pas vu, bien au-delà d'Ollama. Désormais :
  `ModelRegistry.ollama_listed` = les noms que le DÉMON a listés (`ollama list` sorti en 0, liste
  vide comprise), None s'il n'a pas répondu — délai, erreur et repli par dossier ne prouvent
  aucun retrait ; quand le démon a répondu « aucun modèle », le repli par dossier ne le contredit
  plus. `ModelSyncService._mark_ollama_removed_outside` marque alors désinstallée (même marque
  que `uninstall_model` : `uninstalled_at`, ligne gardée) toute ligne `ollama:` « téléchargée »
  absente du relevé — sauf une ligne touchée depuis le relevé (installation qui vient de finir) ;
  le retrait entre au journal des installations (`via='ollama rm'`) et le manifeste quitte le
  corpus (`forget_in_corpus`). Tests : `tests_ollama_removed_outside` (8).
- ✅ (même jour, demande de Fabien) **Une seule porte pour écrire le corpus à chaud** :
  `wama/common/manifests/corpus.follow`, empruntée par l'installation (`provenance`), la
  validation d'une proposition (`proposals.apply`) et la désinstallation (`forget_in_corpus`) ;
  le runner de tests la coupe — l'interrupteur ne protégeait jusque-là que la désinstallation.
  Règle consignée à son domicile : `WAMA_MANIFEST_ARCHITECTURE §6ter` règle 4. Tests :
  `tests_manifest_corpus` (6, dont « aucun écrivain hors de la porte » par AST).


**Suite du 2026-10-12 — fin du chantier « fichiers déclarés » (décisions de Fabien : « ok pour
retirer SyncNet, go pour la clé GITHUB_TOKEN », puis « on termine tout ça »).**
- ✅ Live après relance : les 10 lignes à fichiers déclarés rendent un spec `files` ; les 23
  fichiers relus à l'empreinte par le pilote, 0 téléchargé.
- ✅ **SyncNet retiré du disque** (`lipsync/musetalk/syncnet/`, 1,4 Go) — entraînement seul ; le
  déclarer dans `MUSETALK_FILES` le jour d'un affinage (origine officielle `ByteDance/LatentSync`).
- ✅ **Désinstaller une ligne à fichiers déclarés** (`model_installer.remove_declared_files`,
  branche de `uninstall_model`) : retire CES fichiers, jamais leur dossier — l'enhancer range ses
  sept modèles dans un seul, MuseTalk y gardait SyncNet. Un fichier qu'une autre ligne installée
  déclare aussi demande confirmation (`needs_confirmation`, même règle que les dossiers) ; les
  dossiers vidés partent, jamais celui de l'app. Avant : refus « aucun dossier de poids
  désinstallable » (sain, mais aucun geste). Tests : `UninstallingDeclaredFilesTest` (4).
- ✅ **Poids DeepFace par la route** : les trois `.h5` déclarés (origine
  `serengil/deepface_models:v1.0`, la version que la lib tire), un fichier par ligne ; GitHub ne
  publie pas d'empreinte pour cette version → les trois assets officiels lus EN FLUX le 12/10 :
  identiques aux fichiers en service. Tests : `face_analyzer/tests_deepface_weights` (dont « la
  version est celle que la lib installée tire »).
  ✅ *(relevé du 2026-12-26 : le backend vérifie la présence de son fichier déclaré avant de charger
  (`deepface_backend.py`) ; la librairie ne télécharge plus à sa place.)* La lib retélécharge encore
  d'elle-même un poids absent (dans `DEEPFACE_HOME`, donc au bon
  endroit, mais sans empreinte) : l'en empêcher demande que `common/backends/emotions.py` lise la
  déclaration d'une app du Lab — un monde nommé par le substrat. Le jour où l'app est portée
  (backend déclarant `ENGINE = 'deepface'`), la vérification ira dans son backend.
- ✅ **Clé facultative** : champ `ExternalSource.api_key_optional` ; `github_api` déclare
  `GITHUB_TOKEN` avec ce drapeau (`is_configured` reste vrai sans clé). Les deux lecteurs
  (`prospector.github_release`, `benchmark_sync._mteb_index`) lisent `api_key('github_api')` —
  donc la clé posée par un admin sur « Sources externes », puis le `.env`. La page dit « clé
  facultative » au lieu de « clé absente » et ne la range pas sous « À poser ». Le téléchargement
  des poids publiés (`github`) n'emploie pas de jeton. Garde : plus aucun `GITHUB_TOKEN` hors du
  registre (`tests_external_sources`).
- ✅ Lien de version des cartes `github` au model manager : déjà en place
  (`platform_url` → `…/releases/tag/<tag>`, vérifié sur SPAN et GaterV3) — le reste noté le 10/10
  était périmé.
- ✅ **Anonymizer** (soldé le 2026-11-06, `REMOVAL_LEDGER R221`) : un RÉSIDU, pas un
  téléchargeur actif (corrigé le jour même sur remarque de Fabien). Ses modèles se résolvent par
  le catalogue (`yolo_utils.model_path_for` → `AIModel.local_path`). *Constat corrigé le
  2026-11-06, mesuré : « s'installent par le pilote `yolo` » ne valait que pour une PROPOSITION
  nommée (`seed_yolo_candidate`) — une ligne du catalogue absente n'avait aucune spec
  (`spec_for_catalog_row` ne connaissait que le Hub et les fichiers déclarés), donc aucun geste
  « Installer », et la page de l'anonymizer chargeait `yolov8n.pt` à chaque ouverture pour ses
  classes, en le retéléchargeant s'il manquait.* Désormais : une ligne de poids officiel
  (`github:ultralytics/assets`) se dérive au pilote `yolo` ; le modèle désigné s'installe avant
  d'être lu (`ctx.ensure_model`) ; les classes se lisent au catalogue ; le repli
  `auto_download_model`, son module et `manage_models` sont retirés ; `tests_install_route` voit
  aussi un corps de réponse écrit dans un fichier, la forme qui lui échappait.
  ✅ Vu à la revérification, ramené le 2026-11-07 sur accord de Fabien (`REMOVAL_LEDGER R223`) :
  la tâche demandait si le modèle DÉSIGNÉ couvre la demande en ouvrant son fichier par YOLO
  (`model_selector.get_model_classes`) et en comparant les mots tels quels. Mesuré sur le
  catalogue : la case `plate` ne trouvait jamais `license_plate`, et EgoBlur (TorchScript) et
  RT-DETR (dossier du Hub) ne s'ouvrent pas par YOLO — les trois meilleurs détecteurs de plaques
  désignés étaient jugés aveugles et REMPLACÉS par la couverture, la card nommant un autre modèle.
  La question est désormais celle de la page et de la couverture : les classes du catalogue (lues
  dans les poids par la découverte de chaque moteur) et l'appariement commun
  (`model_coverage.classes_couvertes`). Le mode auto et les visages sont inchangés.

## Veille du 2026-10-16 : extraire la partition COMPLÈTE d'une chanson — moteurs possibles, rien d'installé

Question de Fabien (après la page d'édition de la partition du composer, `ROUTE §F3b`) : *« Est-on
contraint d'utiliser SheetSage2 ? Comme on fonctionne par process, on pourrait proposer plusieurs
moteurs d'extraction de partitions dans ce process ? Regarder en profondeur ce qui serait faisable
pour obtenir la partition complète. »* Étude seule : **aucun modèle ni librairie installé**, aucune
décision prise. Faits relevés le 2026-10-16 (dépôts, fiches, articles, PyPI) ; chaque chiffre
ci-dessous a été relu à la source, sauf mention ⚠ non vérifié.

### Ce que WAMA permet DÉJÀ (lu au code)

- **Pas de contrainte à SheetSage2.** Le process `composer.extract_score` tire son modèle par le
  sélecteur commun sur la TÂCHE `audio-to-score` (`composer/utils/model_choice.py:116`,
  `select_model_id(task=…)`), parmi les modèles installés ; le contrat est
  `ScoreExtractionBackend.extract_score() → texte ABC` (`common/backends/score_extraction_base.py`).
  Tout moteur qui remplit ce contrat entre au tirage — la route est celle de SheetSage2 (séance
  du 2026-10-03 ci-dessus : tâche, contrat, essai, rôles `model` puis `backend`).
- **Ce qui manque pour « plusieurs moteurs » au sens de l'utilisateur** : un CHOIX par process.
  Le motif existe — l'avatarizer : `tts_model`, select tiré du catalogue par tâche, « auto » +
  curseur de qualité, `stales=("speak",)` (`avatarizer/params.py:70-84`). Le composer aurait un
  champ `score_model` (« auto » par défaut, migration additive) qui ne périme que
  `extract_score`. La nature de la sortie (mélodie + accords / toutes les parties) se déclarerait
  en CAPACITÉ au catalogue, lue par le tirage (`select_model(requires=…)`), jamais en dur.
- **SheetSage2 plafonne au « lead sheet »** : deux mélodies (`Vocal`, `Ins`) + accords + temps /
  tonalité / structure — pas une partie par instrument (doc du moteur,
  `vendor/yue/skills/yue2-music/references/models-and-setup.md:220-232`). C'est la limite vue sur
  #754 (voix `Ins` presque vide).
- **Déjà dans `venv_linux`** (mesuré) : `demucs` (via audiocraft ; poids NON téléchargés),
  `pretty_midi`, `mido`, `mir_eval`, `librosa`, `onnxruntime`. Absents : `basic_pitch`, `music21`,
  `verovio`, `madmom`, `audio_separator`.
- **L'affichage n'est pas le verrou** : abcjs (vendorisé) lit `%%score` avec accolades (piano sur
  deux portées), `clef=perc` et `%%percmap` (batterie) — relu dans sa source.

### Les moteurs, relus à la source

| moteur | sortie | licence code / poids | intégrable ici ? |
|---|---|---|---|
| **MuScriptor** (Kyutai + Mirelo, 2026-07, arXiv 2607.08168) | MIDI multi-instrument (36 groupes, voix et batterie comprises), tempo / mesures / quantification ; `--format sheets` → MusicXML + PDF (exige MuseScore 4) | MIT / **CC BY-NC 4.0**, dépôts HF à accès à accepter (jeton HF au 1er téléchargement) | PyPI `muscriptor` 0.3.0, PyTorch ≥ 2.3, numpy ≥ 2 ✓ ; mais `fastapi>=0.136.3`, `uvicorn>=0.48`, `soundfile>=0.14` (venv : 0.115.14 / 0.38 / 0.13.1) — `fastapi` emporterait le `starlette==0.46.2` épinglé du serveur MCP. Ces trois paquets servent son interface web, pas l'inférence → installation sans dépendances + `beat-this`, par la route `library` (`constraints.no_deps`, en place depuis le 2026-10-01 — voir la correction plus bas) |
| **YourMT3+** (2024) | un MIDI multi-programmes, voix et batterie comprises | ⚠ GPL-3.0 (GitHub) contre Apache-2.0 (Space HF) : à éclaircir | code et poids seulement dans un Space HF ; épingle `transformers==4.45.1`, `numpy==1.26.4` (venv : 4.57.6 / 2.3.5) et des paquets `git+` (refusés par la route `library`) → vendorisation + venv dédié |
| MT3 / MR-MT3 | MIDI multi-instrument | Apache-2.0 / MIT | piles anciennes (JAX + TF ; transformers 4.18, TF 2.11) — dépassés en qualité |
| Basic Pitch (Spotify) | MIDI polyphonique SANS étiquette d'instrument, pas de batterie | Apache-2.0 | ONNX possible ; sur Python 3.12 la résolution pip passe par TF < 2.15.1 (⚠ déduit) → installation sans dépendances + onnxruntime |
| Piano haute résolution (ByteDance) | piano + pédale | poids CC BY 4.0, code ⚠ licence non trouvée | PyTorch, 172 Mo |
| ADTOF | batterie, 5 classes | **CC BY-NC-SA 4.0** | portage PyTorch existant, sans licence propre |
| Séparation : HTDemucs / BS- et Mel-RoFormer | pistes voix / batterie / basse / « autre » (6 pistes : + guitare, piano, ce dernier « beaucoup de fuites ») | MIT (code) ; poids : ⚠ licences non précisées | `demucs` déjà là ; `audio-separator` (MIT) ajoute les RoFormer |

**Qualité, telle que les auteurs la mesurent** : MuScriptor, Multi F1 48,2 sur son jeu réel
(YourMT3+ 21,9) et 25,6 sur RWC-Pop (19,1) ; YourMT3+ : *« for non-main instruments (excluding
piano, bass, vocals, and drums), our models performed below 10% »* sur de la pop commerciale.
Une partition complète extraite d'un mix dense reste un BROUILLON à corriger (octaves, instruments
secondaires manqués, notes attribuées au mauvais instrument) ; un tempo non métronomique dégrade
la quantification (README de MuScriptor).

**Notation** : du MIDI multi-pistes à une partition lisible, `music21` (BSD-3) écrit le MusicXML
mais pas l'ABC ; `midi2abc` (GPL-2) écrit de l'ABC ; `xml2abc` (LGPL) passe du MusicXML à l'ABC ;
Verovio (LGPL-3) rend MusicXML / MEI / ABC et donne la correspondance temps ↔ notes. Rester sur
abcjs suppose une conversion MIDI → ABC (brique commune à écrire sur `pretty_midi`, ou `midi2abc`).

### Trois architectures, dans l'ordre recommandé (à trancher)

*(relevé du 2026-12-26 : tranché le 16/10, architecture 1 construite avec MuScriptor
(`muscriptor_backend.py`).)*

1. **Un second process, à côté** : `extract_score` reste le « lead sheet » SheetSage2 que le rendu
   suit (YuE2 n'en joue que la mélodie, décision du 2026-10-16) ; un process OPTIONNEL « Partition
   complète » (case à cocher, `toggle`) produit un fichier à part — MuScriptor en tête —, calé sur
   la même grille de temps, montré sur la page comme une seconde partition (lecture et
   correction). Le rendu n'en dépend pas : rien ne casse les covers.
2. **Plusieurs moteurs DANS `extract_score`** (`score_model`, « auto » + manuel) : simple à
   déclarer, mais une partition à N parties donnée au rendu ferait jouer à YuE2 autre chose qu'une
   mélodie — il faudrait en extraire la voix chantée (convention de nom de voix), fragile.
3. **Séparation puis transcription par piste** (Demucs / RoFormer → Basic Pitch, piano ByteDance,
   batterie ADTOF, voix SheetSage2) : le plus modulaire et le moins cher en licences, le plus
   faible sur la piste « autre » (un bloc polyphonique sans étiquette).

**Décisions de Fabien (2026-10-16)** :
- (a) **architecture : le second process, à côté** (option 1 ci-dessus) — `extract_score` reste
  le lead sheet que le rendu suit ; « Partition complète » est un process OPTIONNEL à part ;
- (b) **licences non commerciales acceptées** (MuScriptor CC BY-NC 4.0 et sa clause « droits sur
  la musique » ; même régime que SheetSage2 et MusicGen, `docs/construction/exploitation/LICENSING.md`) ;
- (d) **la notation : les deux voies acceptées** — MuseScore 4 (GPL-3, binaire hôte : export
  MusicXML et PDF) ou une brique MIDI → ABC à nous ; le choix se fera à l'implémentation.
- ⚠ **Correction (relevée par Fabien le jour même : « tu n'as pas regardé ce qui est déjà en
  place »)** — les points (c) et (e) de la première version de cette veille n'étaient PAS des
  décisions à prendre, ils sont ACQUIS. La recherche n'avait balayé que les manifestes JSON
  (`manifests/libraries/*.json`), pas le code qui les lit :
  - (c) installer sans dépendances : `constraints.no_deps` du manifeste `library`, depuis le
    2026-10-01 (`wama/common/manifests/builtin/library.py:66-71`, appliqué par
    `model_installer.py:2265-2307`, tenu par `model_manager/tests/tests_library_install.py:135`) ;
    pendant côté backend : `PIP_NO_DEPS` (`common/backends/base.py:453`, NeMo et Qwen3-ASR) ;
  - (e) dépôt à accès contrôlé : jeton Hugging Face au domicile unique `.env`, promu en `HF_TOKEN`
    au démarrage (`common/backends/sam3_processor.py:28-41`), ou jeton personnel du profil
    (`accounts/api_keys.py:175`, `download_token`) ; le catalogue porte `gated` (SAM3, pyannote).
    Reste à faire, hors code : accepter la licence de MuScriptor sur Hugging Face avec le compte
    du jeton qui téléchargera.

## Session du 2026-10-16 : MuScriptor intégré — une tâche, un contrat et une notation NEUFS

Suite de la veille ci-dessus, décisions (a)(b)(d) appliquées ; licence acceptée par Fabien (poids
`large` seul). Le process et la page : `WAMA_APP_GENERATION_ROUTE §F3b` (« la PARTITION COMPLÈTE »).

- **librairies par la route** : `muscriptor` 0.3.0, `beat-this` 1.1.0, `rotary-embedding-torch`
  0.9.1, manifestes AUTORÉS `constraints.no_deps` (commit `de429f1b` ; versions du venv vérifiées
  inchangées). Le backend déclare le pendant (`PIP_PACKAGES` aux noms pip, `PIP_NO_DEPS`).
- **tâche neuve `audio-to-midi`** (`ModelTask.AUDIO_TO_MIDI`, type `music`, entrée `work_audio` ;
  propre à WAMA pour `check_model_taxonomy`), lue sur les cartes HF par `hf_task_to_wama` (tags
  `audio-to-midi`, `automatic-music-transcription`, `music-transcription`). Contrat
  `MidiExtractionBackend.extract_midi(...) -> bytes` (`common/backends/midi_extraction_base.py`),
  déclaré à `backend_inventory.TASK_CONTRACTS` — comme `audio-to-score` pour SheetSage2.
- **poids — par le pilote `files`** (forme corrigée le soir même, voir la fin de cette section) :
  trois fichiers DÉCLARÉS `{path, size, sha256, origin}` (`muscriptor_backend.MUSCRIPTOR_FILES`) —
  `model.safetensors` et `config.json` du Hub au commit `8809fdf…`, le point de contrôle de Beat
  This! depuis la source déclarée `external_sources['beat_this']` (serveur des auteurs, pas de
  dépôt sur le Hub). Ligne de catalogue posée par la découverte du model manager
  (`_discover_midi_extraction_models`, patron Depth Pro : backend commun, aucune app propriétaire),
  dossier `settings.MODEL_PATHS['music']['muscriptor']` ; `pull_model
  huggingface:MuScriptor/muscriptor-large` les installe, la désinstallation les retire. Le
  backend ne télécharge rien — jamais le `$HOME` où `torch.hub` et la librairie les auraient mis.
- **trois défauts communs trouvés en l'intégrant** :
  1. la grille de temps de la librairie refusait un tempo « non fixe » dès qu'un temps manquait au
     suivi (rangs décalés) : repli `robust_tempo` (re-numérotation, phase dominante, première
     droite Theil-Sen) — #754 accepté à 88,12 bpm, les rendus YuE2 qui changent de phase restent
     refusés et sont placés sur les temps joués ;
  2. `manifest_export` ré-extrayait une librairie PyPI depuis ses métadonnées et effaçait les
     contraintes AUTORÉES (`no_deps`) : un manifeste `source.type: authored` fait désormais foi,
     comme une librairie vendorisée (`builtin/library.authored_vendor_manifest`) ;
  3. le `requires` d'un manifeste de modèle (modèle → librairie) sortait VIDE pour tout moteur vu
     par le seul inventaire statique (`_DeclaredEngine`, sans classe, depuis le 2026-09-07 ; l'erreur
     tombait dans un `except`) : la classe se résout par `resolve_backend`. Effet mesuré : **68**
     manifestes de modèle retrouvent leur librairie (ultralytics, audiocraft, deepface,
     faster-whisper…) — le corpus des modèles, déjà périmé pour 276 manifestes sur les registres,
     se régénère à sa prochaine passe (`manifest_export`), pas dans ce commit.
- **mesures (#754, 210 s, RTX 4090)** : chargement 28 s, transcription 99-151 s, pic 9,77 Go ;
  6 parties (voix, piano, basse électrique, batterie, nappe de synthé, flûtes).
- ✅ **choix manuel du modèle du process (2026-10-19)** — le patron des modèles de rôle du
  describer (`asr_model`), rien de neuf : colonne `ComposerGeneration.parts_model` (« auto » par
  défaut, `db_default`, migration `0023` appliquée), réglage `parts_model` du schéma (select du
  CATALOGUE borné par la tâche `audio-to-midi`, « auto » et sa prévision, montré quand la case
  l'active comme le modèle de diarisation du transcriber, ne périme que `parts`). Au lancement,
  `model_choice.model_for_task(tâche, réglage, item=card)` passe par `resolve_model_choice` —
  le réglage tel quel, sinon le tirage POUR la card (son compte, son curseur : ce que lit la
  prévision du select), comme le modèle de rendu (`composer/utils/auto_model.py`). La glu demande
  le modèle à la route (`ctx.ensure_model`) : un modèle choisi mais absent s'installe pendant que
  la tâche attend. Même geste ramené dans `_extract_score`, qui ne le faisait pas (écart de
  `9684934e` : « toute glu » n'avait pas couvert les process secondaires du composer).
  ⚠ **Laissé tel quel, à trancher** : `available` du process reste « un modèle de la tâche est
  INSTALLÉ » (`ProcessSpec.available`, ROUTE §10.6) — un modèle choisi alors qu'aucun de la tâche
  n'est installé ne fait pas jouer le process (aujourd'hui sans effet : MuScriptor, seul modèle
  de la tâche, est installé).
- ⚠ **La case n'atteignait pas la card (relevé par Fabien sur #849, 2026-10-19)** : cochée, la
  partition complète ne s'affichait pas et la case revenait à « non ». Deux trous, aucun dans le
  process : (1) le dépôt du volet postait une liste de réglages ÉCRITE dans `index.js`, sans
  `extract_parts` — il poste désormais tout l'hôte du volet (`WamaApp.addToQueue`
  `paramsHostId`, lu du schéma) ; (2) la route ⚙ / l'inspecteur (`_apply_generation_settings`)
  écrivait chaque réglage à la main et ignorait la case — les colonnes du schéma sans règle
  propre passent désormais par `batch_views.apply_item_settings`. Le contrat commun
  `tests_item_settings_contract` ne mesurait que le PREMIER réglage inscriptible de chaque app :
  il les mesure tous (aucun autre oubli dans le parc). Gardes : `composer.tests_parts`
  (création, volet, case cochée après coup = seule la partition complète rejouée) ;
  contre-épreuves : 5 mutations, 5 rouges.
- ✅ **La partition complète ne ressortait pas complète (relevé par Fabien sur #880, 2026-10-22)**
  : la portée « Voix » presque vide (68 mesures vides sur 79) alors que la voix chante tout le
  morceau. Ni la notation ni la lecture MIDI : le MIDI BRUT du modèle n'avait que 61 notes de voix,
  sur 4 fenêtres de 10 s sur 22 (sonde jetable, MuScriptor seul sur le rendu). Le même modèle, à
  qui l'on NOMME les instruments présents (`transcribe(instruments=…)` — une condition du modèle,
  pas seulement un filtre), en écrit 436 sur 20 fenêtres ; basse et batterie inchangées. Le
  backend fait donc DEUX passages : une détection rapide (par lots de 4 tranches, sans prologue
  forcé), qui garde les instruments entendus dans au moins deux tranches de 5 s
  (`present_instruments` — une seule tranche est une fausse piste : la guitare saturée, 3 notes,
  en devenait 574), puis la transcription qui les nomme. Mesuré sur #880 (215 s, RTX 4090) : voix
  458 notes, 9 mesures vides sur 79 (étendue ré 3 – si 4) ; 518 s au total dont 97 s de détection ;
  pic GPU **13,34 Go** (9,77 avant) — le `vram_gb` de la ligne passe à 13,4 (prend effet au
  `sync_models`). Gardes : `tests_midi_score.InstrumentsAreNamedToTheModelTest` (2) ; contre-
  épreuve : détection neutralisée → 2 rouges. Les cards déjà produites gardent l'ancienne
  partition jusqu'à ce que le process « Partition complète » soit rejoué.
- ⚠ **Correction du soir (relevée par Fabien : « un fichier venu d'ailleurs doit passer par les
  mécanismes en place »)** — la première forme livrée faisait tirer le point de contrôle de Beat
  This! par le BACKEND au premier usage, et la revérification avait écrit ici qu'un « composant
  hors Hugging Face d'un modèle HF n'a pas de forme déclarée ». C'était FAUX : seule
  `composition.components` avait été lue, pas l'installeur. Le pilote `files`
  (`model_installer.py`, en-tête « Pilote `files` », 2026-10-11) déclare des fichiers de
  PLUSIEURS origines pour un même modèle — MuseTalk (quatre dépôts du Hub, un poids torchvision, le
  détecteur S3FD de son auteur) le fait depuis cinq jours. MuScriptor y est passé (ci-dessus) ;
  le seul manque RÉEL, mesuré, était dans la route : `download_asset` n'envoyait aucun jeton, et
  MuScriptor est à accès contrôlé — le jeton passe désormais d'`install_from_spec` au pilote, aux
  seules origines `huggingface`. Les 5,2 Go déjà là ont été DÉPLACÉS dans la disposition déclarée
  (empreintes vérifiées avant de retirer l'ancien snapshot), rien retéléchargé. Effet de bord
  heureux : la ligne de catalogue porte désormais le nom et la description DÉCLARÉS (le balayage
  générique ne l'écrase plus). Suite : la règle « librairies et modèles par la route, aucune
  dérive » d'`AGENTS.md` et son contrôle `tests_install_route`.

## Suite du 2026-10-18 : TOUT par la route — et un modèle absent s'installe au moment de la tâche

Fabien : *« Oui porte les sur la route. On aligne tout. »* — et sur le téléchargement au moment
du besoin : *« ce n'est pas une dérive. La dérive arrive si l'installation n'est pas complète. Mais
il faut bien prévenir l'utilisateur. La tâche attendra jusqu'à ce que l'installation soit
complètement faite, proprement et alignée sur la route. »*

- **Le geste au moment d'une tâche** : `model_readiness.ensure_installed` (mécanisme
  `model_readiness`). Un modèle du catalogue absent que la route sait installer passe par
  `request_install` (garde d'espace, journal, jeton : la même entrée que le bouton), l'utilisateur
  est prévenu, la tâche lève `ServiceNotReady` — elle REND son worker et revient, la card dit
  qu'elle attend (traitement existant du squelette, `task_skeleton`). Refus ou échec : la tâche
  échoue en le disant ; une installation échouée n'est pas relancée en boucle au retour d'une
  attente (état `FAILURE` de l'avancement d'installation), un nouveau lancement la retente.
  Branché : squelette (modèle de la card, DANS le `try` principal et hors du garde de durée),
  imager (modèle tiré, image et vidéo), studio `image_to_3d` et cam_analyzer (re-livraison
  Celery) ; `install_and_wait` pour une commande (le banc). L'ancienne annonce reste pour une ligne
  sans emplacement d'installation (levier de chargement de `hf_weights`).
- **Le geste au moment du CHOIX** (Fabien, 2026-12-26 : *« laisser l'utilisateur pouvoir sélectionner des
  modèles tirés non installés et proposer explicitement l'installation du modèle ou demande de
  sélectionner un autre modèle »*) — mécanisme `model_install_question`,
  `common/js/wama-model-install.js`, monté sur toute page. Une option absente que la route sait
  installer porte `install` (clé entière, nom, taille connue, droit du compte —
  `model_selector.install_offer`, posé par `api_model_options`) ; la choisir remet la valeur d'avant
  AVANT que la page ne l'entende (rien ne s'enregistre), puis demande : « Installer » ouvre LA modale
  du model manager (sortie de sa page, qui la consomme), « Choisir un autre modèle » ne fait rien.
  L'installation suit sous le réglage ; à la fin, le modèle est choisi si le réglage n'a pas bougé
  DEPUIS LE GESTE (une autre card inspectée, un choix plus récent, une valeur posée par une autre
  surface) et si la liste le propose encore ; sinon un message le dit. Menus simples et menus à cases, toutes apps, aucune ligne par app.
  - Une ligne du catalogue a ses poids DÉCLARÉS : la modale n'y propose pas de variantes, elle dit la
    taille (`model_installer.pull_estimate`, la même pour l'outil `get_install_options`) et la garde
    d'espace. Les variantes restent celles d'une proposition de la prospection.
  - Un compte sans droit d'installer : devant une card, il peut le garder (la tâche l'installe au
    lancement et attend, ci-dessus) ou en prendre un autre ; dans les réglages de l'assistant, où rien
    n'attend (`Param.options_install_first`), il en prend un autre.
  - Un modèle Ollama RETIRÉ ne revient que par sa proposition (`returns_by_proposal`) : le menu le dit,
    sans « Installer » qui échouerait. Mesuré le jour même : dix modèles locaux absents au catalogue,
    neuf que la route installe, un qui revient par sa proposition.
  - La bascule AUTOMATIQUE d'un menu (une entrée a exclu le modèle courant, `wama-input-match.js`)
    prend d'abord un modèle présent ; s'il ne reste qu'un absent, elle le pose sans question — la
    tâche l'installe et attend.
  - Une option sans emplacement d'installation garde l'ancien « (à télécharger) », sans question.
  - ✅ **Recharger la page pendant l'installation ne perd plus le choix** (2026-12-26 au soir, demande de
    Fabien ; la limite écrite ici l'après-midi). L'onglet retient le choix en attente, par compte ; au
    chargement suivant la card se rouvre, la barre revient sous le réglage, et le modèle est posé à la fin —
    même si l'installation a fini pendant le rechargement. Les mêmes règles valent avant et après : un choix
    plus récent (même revenu au modèle d'avant), une autre card l'emportent, et un message le dit ; la même
    card revue entre-temps garde son choix en attente, et deux cards peuvent attendre le même modèle ; une
    question refusée ne défait pas le choix d'avant, même si son installation finit pendant que la question est
    ouverte (elle attend la réponse, 2026-12-27). Une card déjà ouverte, dans n'importe quel volet de la page, ou qui va
    l'être, n'est jamais remplacée. Un
    réglage de l'assistant se reconnaît à son nom sur toute page et attend que son menu s'affiche ; ailleurs,
    sur la page du choix. Là où un même menu sert à plusieurs — la fenêtre ⚙ des cards, les nœuds du
    Studio —, rien ne dit de qui il parle : la fin se dit, rien n'est posé. Fermer l'onglet perd le choix.
  - Un modèle installé d'ailleurs depuis l'ouverture de la page (autre onglet, tâche, collègue) est choisi
    aussitôt, et la liste se relit (la demande répondait « déjà téléchargé », le choix restait impossible).
  - ⚠ Hors de ce chemin (relecture à neuf du 2026-12-26) : un domaine dont le SEUL modèle est absent se
    dit en une phrase (`sole_means`), sans menu donc sans question — la tâche l'installe et attend ;
    les modèles d'un profil du cam_analyzer et ceux des réglages d'utilisateur de l'anonymizer, dont
    les menus sont écrits à la main (⏳ au portage de ces pages, décision de Fabien du 2026-12-26) ; une installation dont le journal n'a pas pu s'ouvrir laisse la
    page interroger le suivi sans fin.
  - Gardes : `tests_model_options_catalog` (`AbsentModelOfferTest`, `AbsentModelQuestionTest`),
    `tests_install_recommendation`, `tests_voice_choice` ; gestes navigateur `common.absent_model.ui` et
    `common.absent_model_reload.ui`.
- **Les 5 dérives relevées par `tests_install_route`, portées** (budget à 0) :
  - TripoSR : `TRIPOSR_FILES` (empreinte de `model.ckpt` publiée par le Hub, celle de
    `config.yaml` — hors LFS — mesurée sur ce commit dans un dossier jetable) ;
  - LPIPS : ligne `custom:lpips-alexnet`, tâche neuve `quality-metric` (aucune sélection d'app ne
    la tire), fichier torchvision officiel (`pytorch_download`) ; le banc l'installe et attend ;
  - YOLOPv2 : ligne `github:CAIC-AD/YOLOPv2:V0.0.1`, tâche neuve `road-segmentation` (sortie de
    `segment` : le select de l'anonymizer se tire par `detect,segment`) ; le balayage YOLO de
    l'anonymizer ne le reprend plus ; vue et analyse du cam_analyzer par la route
    (`CAM_ANALYZER_CHANGELOG` 2026-10-18, `REMOVAL_LEDGER R149`) ;
  - le chargement diffusers « fichier unique » : mort (aucun déclarant), retiré (`R148`).
- ⚠ **Constat au catalogue réel, non de mon fait** : le 2026-10-18, une autre session écrit des
  champs de portée sur `AIModel` (`model_manager/models.py`) sans leur migration encore — toute
  requête ORM sur `AIModel` échoue en base vivante avec ce code (`scope_org_unit_id`), donc la
  synchro aussi : les lignes YOLOPv2 et LPIPS, et les fichiers déclarés de TripoSR, y entreront à
  la première synchro qui suivra sa migration. La base de TEST les éprouve. *(Soldé le jour même :
  synchro faite après cette migration — YOLOPv2 et LPIPS installés, TripoSR installable.)*

### Revérification du 2026-10-18 : toutes les glues demandent leur modèle à la route

Fabien : *« /reverif puis aligne »* — les apps qui ne déclaraient pas leur modèle au squelette.

- **Écart de la revérification, ramené** : studio et cam_analyzer recopiaient chacun
  `raise task.retry(...)` autour de `ServiceNotReady`, SANS la branche d'abandon du squelette —
  l'attente épuisée échouait sur « Can't retry <tâche> » (`MaxRetriesExceededError`), jamais sur
  le motif. Une brique : `task_skeleton.redeliver_later` (+ `ServiceNotReady.abandon_message`,
  que le squelette lit aussi).
- **Défaut trouvé en alignant** : un process OPTIONNEL dont la glu ATTEND (`ServiceNotReady`)
  était compté comme un process en échec — l'attente se perdait. La boucle des process la laisse
  passer, comme le dépassement de durée.
- **Le geste de la glu** : `ctx.ensure_model(clé)` (`TaskContext`), au moment où elle connaît la
  clé du modèle qu'elle va charger — l'utilisateur, la console et la re-livraison de la card y
  sont déjà. Posé dans : imager (ses deux glues, qui écrivaient l'appel à la main), reader
  (moteur de lecture), describer (transcription, vision désignée, modèle de rédaction désigné),
  synthesizer et avatarizer (moteur de voix tiré), avatarizer (animation, CodeFormer),
  anonymizer (chaque détecteur employé, SAM3), transcriber (pipeline de diarisation, aligneur —
  tiré `downloaded_only=False`, qui « téléchargeait au premier alignement »), et la glu générée
  de saveur MODÈLE (`tasks_gen`). Les extracteurs du composer sont tirés parmi les modèles
  INSTALLÉS : rien à demander. Un LLM Ollama retiré n'a pas d'emplacement : la route le refuse
  (`no_install_location`), l'appel ne fait qu'annoncer.
- **Mesuré au catalogue réel avant d'aligner** : parmi les modèles LOCAUX absents, deux seulement
  étaient installables par la route (`composer:musicgen-melody`, TripoSR) — cinq de l'imager et
  `synthesizer:bark` ne l'étaient pas (aucun emplacement déclaré : levier de chargement). Portés :
  - **imager** : la découverte déclare `install_dir` = le dossier que l'imager lit (`cache_dir=`) ;
    mesuré pour les 13 modèles, c'est celui où `pull_hf_model` installe ;
  - **Bark** : `BARK_FILES` (`common/backends/bark_backend.py`, les trois `_2.pt` que
    `preload_models()` lit, taille et empreinte publiées par le Hub au commit `70a8a7d3`), dans
    `suno/bark_v0` du dossier du moteur, pilote `files`. La découverte le disait téléchargé dès
    qu'UN des fichiers était là.
- ⚠ **Reste, consigné** : `bark_backend.load` pose `os.environ["XDG_CACHE_HOME"]` — une variable
  GÉNÉRIQUE (toute librairie qui suit XDG la lit), mutée dans un backend, contre la règle
  d'`AGENTS.md` (variable propre à une lib, posée UNE fois dans `settings.py`). Antérieur ;
  le corriger touche au service TTS (processus à part) : à décider. *(Soldé le 2026-10-19,
  section suivante.)*
- ⚠ **Reste, consigné** : sous « auto », la vision du describer est une cascade du backend (BLIP
  en dernier repli) et la LoRA logo de l'imager s'appuie sur sa dorsale FLUX.1-dev (un `hf_id`,
  pas une clé) : ni l'une ni l'autre ne se demande à la route avant le chargement. *(Soldé le
  2026-10-19, section suivante.)*

### Les trois restes portés sur la route (2026-10-19)

Fabien : *« Oui, porte aussi ces trois restes sur la route. Et ajoutes bien les tests
nécessaires. »*

- **Bark, plus aucune variable d'environnement** : `bark_backend.load` dit à la librairie où la
  route a installé ses poids par SES attributs (`bark.generation.CACHE_DIR`, `USE_SMALL_MODELS`),
  et charge le codec EnCodec depuis son fichier déclaré (`EncodecModel.encodec_model_24khz(
  repository=…)`, posé dans `generation.models['codec']` : `preload_models` ne le tire plus par
  torch.hub). Le codec devient le 4ᵉ fichier de `BARK_FILES` (93 Mo, empreinte mesurée sur le
  fichier présent, préfixe `d7cc33bc` = celui du nom), origine `external_sources['encodec']` — le
  serveur de ses auteurs ; la version du Hub (`facebook/encodec_24khz`) est au format
  transformers, pas celui que la librairie lit. Les chemins restent ceux d'avant
  (`suno/bark_v0/…`, `torch/hub/checkpoints/…` sous le dossier du moteur) : le codec déjà sur
  disque compte. Garde : `XDG_CACHE_HOME` entre dans les variables de `tests_hf_cache_routing`
  (budget 0, par AST).
- **Describer, la cascade de vision demandée entière** : `image_backend.vision_candidates`
  rend les modèles qu'une image PEUT charger, dans l'ordre où `describe_image` les essaie (le
  backend la lit aussi : un seul chemin) ; la glu les demande tous à la route — sous « auto »,
  le meilleur Ollama vision installé PUIS BLIP, son repli. Les images-clés sous « auto » sont
  BLIP : la glu le demande. Coût assumé : BLIP absent s'installe même si Ollama répondra — c'est
  le repli que « auto » promet.
- **Adaptateur → dorsale** : `model_readiness.ensure_installed` (et `install_and_wait`) demande
  la DORSALE d'un adaptateur avant lui, par `memory_manager.backbone_row` — la résolution que
  l'empreinte et la désinstallation emploient déjà. Vaut pour tout adaptateur, pas seulement la
  LoRA logo.
- ⚠ **Écart trouvé en le faisant, de ma main (`9684934e`)** : la LoRA logo déclarait
  `install_dir` = `diffusion/flux` (le dossier de sa dorsale, `get_model_info`), alors que le
  backend la lit sous `diffusion/logo` (`_apply_flux_lora`). Le test d'hier comparait le
  catalogue au `model_config`, jamais au backend. Corrigé (`get_model_info` : une LoRA logo vit
  sous `logo`), et le test lit désormais le `cache_dir=` que le backend passe. La LoRA SDXL se
  lit au même dossier (elle n'avait pas de `cache_dir=`). Deux copies identiques de la LoRA sont
  sur disque (37 Mo chacune, `flux/` du 2026-02-03, `logo/` du 2026-03-08) : celle de `flux/`
  n'est plus lue par personne — ✅ **retirée le 2026-10-19** (décision de Fabien, après
  vérification : même commit `3c09a22c` et même sha256 des deux côtés ; aucun lecteur — le repli
  `_LOGO_CACHE_DIR or _FLUX_CACHE_DIR` ne joue que si `MODEL_PATHS['diffusion']['logo']` manque,
  il est déclaré ; aucun fichier ouvert ; une seule ligne de catalogue, sans fantôme ;
  `check_model_layout` ne la citait pas). `diffusion/logo` est le domicile voulu : un dossier = son
  modèle (règle de `check_model_layout`), l'adaptateur a sa ligne, sa dorsale la sienne sous
  `flux/`. ⚠ Tant que les services tournent sur le code d'avant `44653045`, leur synchro réécrit
  `install_dir` = `flux` et marque la LoRA « non installée » — une tâche logo lancée d'ici là la
  ferait réinstaller sous `flux/` (copie orpheline revenue, sans autre dégât : le backend lit
  `logo/`). La relance puis `sync_models` le ramènent (vérifié sur le code de l'arbre : détectée
  sous `logo`, absente de `flux`).
- Tests : `tests_model_readiness.AnAdapterBringsItsBackboneTest` (5),
  `tests_glue_installs_its_model` (+3), `describer.tests_pipeline` (+2), `synthesizer.tests`
  (+2, dont les noms de fichiers lus dans les librairies INSTALLÉES), `imager.tests` (+1).
  Contre-épreuves : 9 mutations, 9 rouges.

## Veille du 2026-10-22 : jouer une partition COMPLÈTE, plus de CONTRÔLE sur le rendu musical, et AirLLM — rien d'installé

Question de Fabien, après la partition complète éditable (`ROUTE §F3b`) : YuE2 ne suit que la
partition RÉDUITE (la mélodie seule pour un cover, `melody_only_abc` ; mélodie et accords en mode
`full`) — existe-t-il un modèle qui JOUE une partition complète, ou qui se pilote plus finement ?
Et AirLLM, pour faire tourner des modèles trop gros pour la carte ? Recherche web du jour ;
chaque ligne dit sa source, ⚠ = source secondaire non confrontée au code.

**Jouer une partition multi-instrument : aucun moteur ouvert MÛR.**

| piste | ce qu'elle prend | état | pour WAMA |
|---|---|---|---|
| **P-MUSE** (arXiv 2608.01920, août 2026) | un MIDI cible (mélodie, rythme) + un audio de timbre ; édition locale | piano, guitare, basse, batterie ; **ni code ni poids annoncés** (page de démo seule) | la forme exacte du besoin — à surveiller |
| **JASCO** (Meta, AudioCraft) | texte + accords, batterie (audio), mélodie, avec leur minutage | poids 400M / 1B, **CC BY-NC 4.0** (régime déjà accepté) ; code MIT dans AudioCraft — ⚠ **le venv a `audiocraft` 1.3.0, sans module JASCO** (mesuré : `audiocraft/models/`) | la plus proche de notre partition RÉDUITE (accords + mélodie) ; extraits courts, sans voix — ⚠ durée à vérifier |
| **MuseControlLite** (ICML 2025) | mélodie, dynamique, rythme, audio (inpainting) sur Stable Audio Open | poids « mélodie » publiés (dépôt du 2026-01-02), licence non trouvée ; dorsale Stable Audio Open (licence propre) | contrôle fin d'un rendu instrumental |
| **ACE-Step 1.5** | paroles en script balisé, BPM / tonalité / métrique, repeindre une plage, reprise (« cover ») à force réglable, voix → accompagnement | ⚠ guides tiers ; **déjà au catalogue, installé, AUCUN backend** (`ROADMAP` « YuE2 / ACE-Step 1.5 ») | le contrôle par l'AUDIO (corriger une plage) plutôt que par la partition |
| LeVo 2 / SongGeneration 2 (Tencent), DiffRhythm 2, Muse (Fudan), SegTune | chansons entières, style et structure par segment | poids publiés (⚠ LeVo 2 : dépôt personnel, licence inconnue) | contrôle de STRUCTURE, pas de note |
| MIDI-GPT (OpenRAIL-M) | arrangement MIDI multi-pistes, remplissage d'une section | symbolique : écrit des parties, ne les joue pas | compléter une partition, pas la rendre |

Lecture : la chaîne « partition complète → audio » n'a pas de moteur ouvert aujourd'hui. Le plus
court pour ENTENDRE la complète reste un rendu par banque de sons (fidèle, synthétique — le reste
« écoute sans rendu » de la surface). Le plus prometteur pour PILOTER un rendu : JASCO (montée de
version d'`audiocraft` par la route `library`, à simuler : MusicGen et AudioGen en dépendent) et
le backend ACE-Step, en attente depuis le 2026-09-02.

**AirLLM** (Apache-2.0, v3.0 de 2026-06, entrée d'apprentissage 2026-09 au journal du dépôt) :
découpe un LLM en couches écrites sur disque, puis les charge UNE PAR UNE à chaque token — un
70B tient sous 4 Go de VRAM. Ce que ça coûte :
- **la vitesse** : aucune mesure reproductible publiée (relevé du jour) ; ordres de grandeur des
  essais tiers ⚠ — 0,5 à 3 tokens/s au mieux sur NVMe, plancher calculé ≈ 20 s/token pour un 70B
  (le modèle entier relu à chaque token), jusqu'à 292 s/token rapporté ;
- **le disque** : une copie découpée des poids (`delete_original=True` en garde une seule) ;
- **le périmètre** : des LLM du Hub par `AutoModel` (Llama, Qwen, DeepSeek, Mistral, Gemma…) —
  pas les moteurs musicaux vendorisés (YuE2 a son propre pipeline).
Pour WAMA : une rangée de plus dans la famille « réduire la RÉSIDENCE » du gouverneur (`ROADMAP`
« Gouvernance des ressources », d), APRÈS le déchargement CPU (`accelerate`), qui garde les poids
en RAM et va bien plus vite tant qu'elle suffit. ⚠ Nos poids sont sous `/mnt/d` (disque Windows lu
depuis WSL) : la relecture par couche y serait bien plus lente qu'un NVMe natif. Usage plausible :
une réponse COURTE d'un très gros LLM, hors temps réel ; impraticable pour un générateur musical
(des dizaines de milliers de jetons par morceau). Une mesure sur ce poste trancherait — elle
suppose d'installer `airllm` par la route `library` (dépendances à simuler) : décision de Fabien.

✅ **Mesuré le jour même (Fabien : « tu veux tester AirLLM ? »)** — `airllm` 4.0.0 installé par
la route (`manifests/libraries/airllm.json`, sans dépendances : simulation = `airllm-4.0.0`
seul) ; `Qwen/Qwen2.5-7B-Instruct` (15 Go bf16) installé par `pull_model`, rangé sous
`models/llm/`. Le MÊME modèle, la même consigne, RTX 4090, poids sous `/mnt/d` :

| | chargement | 1er jeton | débit | VRAM au pic |
|---|---|---|---|---|
| transformers, toute la carte | 188 s | 1,1 s | **31,7 jetons/s** | 14,2 Go |
| AirLLM (couches relues à chaque jeton) | 226 s (+ découpage, 15 Go réécrits) | 72,5 s | **69 s par jeton** (0,014 jeton/s) | **1,0 Go** |

Soit ≈ **2 200 fois** plus lent pour 14 fois moins de VRAM. Le chargement complet donne le débit
réel du disque des poids lu depuis WSL : ≈ 80 Mo/s (15 Go en 188 s) — c'est lui qui borne AirLLM.
Extrapolé (⚠ sans mesure) : un 70B en bf16 (140 Go, plus que la mémoire vive de 47 Go, donc
relu du disque à chaque jeton) se compterait en DIZAINES DE MINUTES par jeton ; la compression
4 bits annoncée « ×3 » le laisserait en minutes. **Verdict : impraticable sur ce poste**, pour la
musique comme pour le texte. Pour un LLM trop gros pour la carte, WAMA a déjà mieux : une version
QUANTIFIÉE (GGUF, Ollama — un 32B en 4 bits tient sur la carte), le déchargement CPU du gouverneur
tant que la mémoire vive suffit, ou un fournisseur souverain (Albert, ILaaS). Ce qui la ferait
revenir : un modèle sans aucune version quantifiée, des poids sur un NVMe natif de Linux, une
réponse de quelques jetons sans attente. Les couches découpées de l'essai (15 Go) ont été retirées ;
✅ `airllm` et Qwen2.5-7B **retirés le 2026-10-23** à la demande de Fabien (`REMOVAL_LEDGER R175`),
par la route : `uninstall_model`, et `uninstall_library` — le pendant d'`install_library`, qui
n'existait pas (plan sans effet, kill switch, journal daté, refus tant qu'un paquet installé ou un
manifeste du corpus la requiert, autorisation retirée) ; la désinstallation d'un candidat du Hub
retire aussi son dossier de cache devenu vide.

Deux trous de la ROUTE trouvés en l'installant, comblés dans la route :
- `HF_TASKS` n'avait pas `text-generation` : aucun LLM aux poids du Hub ne pouvait être proposé,
  donc installé — ajouté (catégorie `llm`, au plus 3 par balayage) ;
- une ligne servie par un FOURNISSEUR (`execution` cloud) porte le `hf_id` du modèle qu'elle sert
  (`openrouter:qwen/qwen-2.5-7b-instruct`) : `_installed_repos` la comptait comme installée
  (« already ») et `pull_model` la prenait pour la ligne à installer. Les deux l'écartent
  (`tests_prospection_sources`, contre-épreuve : l'ancienne règle → rouge). Au passage, la
  recherche nommée a proposé `Qwen/Qwen2.5-7B-Instruct-AWQ` (une proposition, rien d'installé).

Sources : [P-MUSE](https://arxiv.org/abs/2608.01920) ·
[JASCO, index OSAI](https://osai-index.eu/model/jasco) ·
[MuseControlLite](https://github.com/fundwotsai2001/MuseControlLite) ·
[ACE-Step 1.5, guide Olares](https://www.olares.com/docs/use-cases/ace-step-1.5) ·
[LeVo 2](https://arxiv.org/abs/2606.30642) · [DiffRhythm 2](https://arxiv.org/abs/2510.22950) ·
[Muse](https://arxiv.org/abs/2601.03973) · [MIDI-GPT](https://arxiv.org/abs/2501.17011) ·
[AirLLM](https://github.com/lyogavin/airllm) ·
[AirLLM, vitesse réelle](https://runaihome.com/blog/airllm-70b-4gb-vram-inference-guide-2026/).

## Session du 2026-10-27 : `platform_ref` seul — `hf_id` n'est plus lu, le canonique d'un GGUF a son nom

Décision de Fabien : *« si `hf_id` est un résidu historique, il faut aligner et ne garder que
`platform_ref` »* (étapes 1 à 3 maintenant, la 4ᵉ avec les manifestes).

**Mesuré avant d'écrire** (818 lignes du catalogue) : 397 portaient la même valeur des deux côtés,
aucune ne portait `hf_id` sans `platform_ref`, une seule différait — un GGUF du Hub tiré par Ollama
(`ollama:hf.co/mradermacher/LightOnOCR-3-4B-i1-GGUF:Q6_K`), où `hf_id` disait le modèle qu'il EST et
`platform_ref` le dépôt de ses poids. Dans les déclarations, le même fait vivait sous **trois
noms** : `hf_id` (imager, synthesizer, composer, avatarizer, anonymizer et les tables des moteurs),
`hf_model_id` (transcriber, reader) et `model_id` (describer).

1. **Un accesseur** : `external_sources.hf_repo(platform_ref)` / `hf_platform_ref(dépôt)`, et
   `AIModel.hf_repo`, `ModelInfo.hf_repo`. Relevé avant : 266 sites structurels (142 clés `'hf_id'`,
   69 filtres, 55 lectures d'attribut) ; les lecteurs (prospection, installation, banc, synchro,
   gouverneur, moteurs, outils de l'assistant, commandes, wama-dev-ai) passent par lui, les filtres
   `hf_id=` deviennent `platform_ref=hf_platform_ref(…)`.
2. **Le canonique d'un GGUF** prend le vocabulaire de la carte du Hub : `base_model` +
   `base_model_relation: quantized`, dans `extra_info` (clé collante PAR PAIRE, projetée par le
   manifeste comme les publications), lu par `AIModel.quantized_base` — par le banc
   (`_local_repos`, `_local_identities`) et par « déjà chez nous » (`prospector.catalogue_repos`,
   une règle pour les deux lectures qui recopiaient la même union). Une quantification n'a pas de
   dorsale (`memory_manager.backbone_row`, `rows_depending_on`) : le `base_model` d'une LoRA reste la
   sienne, sans relation. La clé de descripteur `base_hf_id` devient `base_model`.
3. **Les déclarations** disent `platform_ref` (`huggingface:org/nom`), checklist d'`AGENTS.md` §4
   comprise ; `ModelInfo.hf_id` devient `ModelInfo.platform_ref`, et la synchro écrit `platform_ref`
   quand la découverte le dit (jamais effacé par son silence). Les paramètres qui tiennent un dépôt
   s'appellent `repo_id`, le vocabulaire de `huggingface_hub` (`HF_ID` → `HF_REPO` dans trois
   moteurs). Les variantes quantisées d'un candidat sont clées `repo_id`.

Migration `model_manager/0029` (données, réversible) : la paire `base_model` posée sur le GGUF, la
clé des variantes de 62 candidats. ⚠ À appliquer AVEC la relance du parc (le code d'avant lit
`quant_variants[*]['hf_id']`).

✅ **Étape 4, le même jour, avec les manifestes** (Fabien : « terminer l'étape 4 ») : `identity.hf_id`
n'est plus extrait ni projeté et le validateur du kind le REFUSE (`builtin.model.RETIRED_IDENTITY_FIELDS`),
le scout et `model_manifest` ne l'écrivent plus (et ôtent celui qu'un LLM écrirait encore,
`role_utils.drop_retired_identity`, même liste), la copie `extra_info['hf_id']` de la
découverte est partie, les 624 occurrences du corpus aussi, puis la colonne et son index (migration
`model_manager/0031`, appliquée à la relance ; `REMOVAL_LEDGER` R181). Budget AST
`tests_platform_ref_only.HF_ID_BUDGET` : 15 sites → 1 (la liste des champs retirés, dans le kind). Doctrine :
`WAMA_MANIFEST_SPEC §7.1 bis`.

**Même jour — `custom` rangé** (Fabien : « il faut corriger le rangement ») : LPIPS et les gestes de
la main, modèles de briques communes, passent sous la source de leurs fichiers déclarés
(`pytorch_download:lpips-alexnet`, `mediapipe_models:gesture-recognizer`), le patron de YOLOPv2 ;
`custom` sort du vocabulaire, et les sources du balayage générique se dérivent du registre
(`generic_scan_sources`). Migration `model_manager/0030`, R180.

## Session du 2026-10-29 : l'installeur RECOMMANDE une fois pour tous, la désinstallation RETIRE des choix

Demande de Fabien après l'installation d'olmOCR-2 : *« L'installeur de wama propose normalement le
meilleur modèle installable relativement à la vram »* puis *« il faut régler le problème à
l'installation une seule fois pour tout le monde »*.

**Constat mesuré.** La recommandation n'existait que dans le JavaScript de la page
(`index.html`, « la première variante quantisée de 20 Go au plus »). Pour olmOCR-2 elle aurait
présélectionné `mlx-community/olmOCR-2-7B-1025-mlx-8bit`, un format Apple que rien ne lit ici ;
la variante FP8 exige `compressed-tensors`, absent du venv. L'outil `get_install_options` de
l'assistant ne recommandait rien.

1. ✅ **La recommandation est calculée par `install_options`** (`prospector`), donc lue par la page
   (présélection, badge « recommandé ») et par l'assistant (`recommended`, rappelé par le refus
   `variant_required`). Chaque option dit si elle TOURNE ici — `_runtime_gap`, verdict permissif
   comme `backend_missing` : seuls condamnent des poids d'un autre moteur
   (`model_installer._FOREIGN_ENGINE_MARKERS` : MLX, Core ML, OpenVINO…) et une quantification
   dont la librairie manque (`quantization_config.quant_method` du `config.json`, lu une fois et
   gardé, confronté à la table de transformers `AUTO_QUANTIZER_MAPPING[…].required_packages` —
   aucune seconde table). `recommended_option` prend la plus PRÉCISE (le plus gros poids) qui tient
   sur la carte (`model_registry._estimated_vram`, jugée par `resource_governor.fits_alone`), à défaut la plus légère
   qui tourne. *(2026-12-24, décision de Fabien « corriges la route » : à poids ÉGAL au gigaoctet
   près, le dépôt du candidat lui-même (`own`) passe devant la copie d'un tiers — mesuré sur Gemma 4
   31B QAT, où le dépôt officiel de Google, 16,4 Go, perdait devant une copie tierce de 16,1 Go ; une
   copie plus légère d'un gigaoctet entier l'emporte encore quand rien ne tient. Garde :
   `tests_install_recommendation.TheRecommendationIsTheMostPreciseThatFitsTest`.)* Une option qui
   ne tourne pas est grisée sur la page et refusée par `request_install`
   (`not_runnable`), avec sa raison. Mesuré sur les 87 propositions dont les variantes étaient
   relevées : **24 variantes MLX** grisées, aucune recommandée.
   ⚠ Deux limites connues : le poids des « poids pleins » est celui du DÉPÔT entier (un dépôt de
   diffusion qui porte deux jeux de poids paraît trop lourd — la variante mesurée l'emporte alors —
   *levée le 2026-11-11 : les poids pleins se pèsent par composant, §« Session du 2026-11-11 »*) ;
   un GGUF tiré par le Hub pour une tâche qu'aucun moteur GGUF ne sert reste jugé « tourne » (rien ne
   déclare quels moteurs lisent le GGUF : on ne devine pas).
2. ✅ **La désinstallation retire des choix des applications** — option COCHÉE par défaut sur la
   page (Fabien : *« si on a l'option à la désinstallation, cochée par défaut, on réduit le risque
   de traîner des modèles désinstallés dans les applications »*). Le tirage n'exige pas un modèle
   installé (`select_model` ne filtre que `is_available`), et la route réinstalle à la demande :
   olmOCR v1, désinstallé au profit de la v2, pouvait revenir seul. Le retrait RÉUTILISE la ligne
   écartée (`is_available=False` + `exclusion`, collante au sync, déjà lue par les listes et le
   tirage) avec l'origine `uninstall` (`models.withdrawn_q`, `model_installer.withdraw_from_choices`) ;
   la réinstallation la lève (`restore_withdrawn`, depuis `request_install` d'une ligne du catalogue
   et `provenance.record_after_install` pour la ligne qu'une installation atteint). Une exclusion
   HUMAINE garde sa raison et ne se lève jamais en silence. La ligne retirée reste visible au model
   manager (badge « retiré des choix ») : c'est là qu'on la réinstalle.
   Tests : `tests_install_recommendation`, `tests_uninstall_withdraws`.
   ✅ **2026-11-02 — la marque de désinstallation tient** (olmOCR v1 l'avait perdue : désinstallé
   pendant que le reader le déclarait, la synchro suivante a effacé `uninstalled_at` — règle
   `models.uninstalled_q` —, puis la déclaration est partie du code ; son manifeste est revenu au
   corpus et la route refusait de le redésinstaller, « pas de poids »). Deux gestes :
   la synchro GARDE la marque d'une ligne retirée des choix tant que ses poids manquent
   (`model_sync._sync_model`, garde `WithdrawnUninstallKeepsItsMarkTest`) ; la désinstallation
   d'une ligne sans poids ni marque POSE la marque sans rien supprimer, et garde la raison qu'elle
   porte (« remplacé par … ») — `uninstall_model`, garde
   `DesinstallationTest.test_a_row_without_weights_that_lost_its_mark_gets_it_back`. Contre-épreuves
   rouges contre le code d'avant. Appliqué par la route à `reader:olmocr` : marqué, manifeste sorti
   du corpus. ✅ **Le manifeste d'APP le citait encore** (`manifests/apps/reader.json`) : la facette
   `models` ne listait que les lignes dont la SOURCE est l'app (`builtin/app.py:_models`), alors que
   l'app tire aussi des modèles d'autres sources par sa tâche (olmOCR-2 est `huggingface:`). Retirer
   la v1 seule faisait tomber `torch` et `transformers` des librairies requises du reader — qui ne
   lui venaient que de la v1 (mesuré, export du 2026-11-02, annulé). **Soldé le même jour**
   (décision de Fabien : lister ce que l'app PROPOSE ; « c'est en double sens, une correction des
   applications doit être projetée dans le manifeste aussi ») :
   - la facette unit ses lignes (`source == app`) et ce que ses selects de catalogue proposent
     (`param_schema.catalog_choice_keys`, la lecture de l'À-propos, sortie en brique) ; une ligne
     DÉSINSTALLÉE n'est dans aucune des deux — la règle qui retire son manifeste du corpus
     (`_gone_model_keys`). ⚠ « Ce que l'app propose » SEUL aurait perdu de vraies dépendances
     (mesuré) : étapes internes (CodeFormer, pyannote, l'aligneur), branche audio de l'enhancer
     (DeepFilterNet, torchaudio), modèles vidéo de l'imager ;
   - le corpus SUIT : `corpus.follow` d'un modèle (installation, désinstallation, synchro,
     validation) réexporte en tâche de fond les apps qui le citent ou doivent le citer
     (`corpus.follow_apps`, `model_manager.follow_apps_in_corpus` — 8,7 s pour les trouver, trop
     pour la requête du bouton de désinstallation) ; la succession y passe aussi
     (`forget_in_corpus` après `withdraw_from_choices`). Le sens inverse n'écrit rien : la facette
     `models` est déclarée « code » (`projection.FACET_TARGETS`, hors `PROJECTED_FACETS`) ;
   - corpus régénéré par la route (`manifest_export <app>`) : le Reader ne requiert plus
     `reader:olmocr` et garde torch/transformers par olmOCR-2 ; avatarizer 3 → 11 modèles,
     describer 1 → 15, reader 2 → 9, synthesizer 4 → 8, transcriber 8 → 11, composer 5 → 8,
     enhancer 9 → 12, imager 13 → 15 ; anonymizer et converter inchangés. Gardes
     `AppManifestFollowsItsModelsTest` (5),
     `SupersedeTest.test_the_corpus_follows_the_withdrawn_row_and_its_dry_run_does_not` ;
     contre-épreuves rouges (facette et porte de HEAD, marque ignorée, corpus illisible).
3. ✅ **La SUCCESSION : une nouvelle version remplace l'ancienne partout où elle était choisie**
   (Fabien : *« quand on a une montée de version, il faudrait que le remplacement se fasse le plus
   naturellement possible à tous les endroits où le modèle plus ancien était »*). Le lien existait
   (`prospect.origin_key` d'une proposition `update`, Ollama comme Hub) ; seule la branche Ollama
   d'`install_candidate` en tirait le retrait de l'ancien, au catalogue seulement. Brique
   `services/succession.py`, appelée par les DEUX branches quand une mise à jour s'installe
   (`supersede_after_install`, une seule ligne atteinte — plusieurs, on ne devine pas) :
   - les endroits qui nomment un modèle se DÉRIVENT des déclarations (`model_reference_fields`) :
     les réglages « catalogue » de tous les schémas de l'app (`auto_model.catalog_fields`) qui sont
     des colonnes du modèle d'élément (`DetailRegistry`), les réglages mémorisés
     (`UserAppSetting`), les réglages de lot (`BatchSettings`) ; une valeur garde sa forme
     (identifiant nu ou clé). Une colonne d'HISTOIRE (`used_backend`) ne change pas ;
   - l'ancien sort des choix par la même ligne écartée, origine `superseded` + `superseded_by`
     (badge « remplacé par … ») ; ses poids RESTENT (retour possible, désinstallation en un clic) ;
   - `manage.py supersede_model <ancien> <nouveau> [--apply]` pour une succession constatée après
     coup (à blanc par défaut). Joué sur olmOCR v1 → olmOCR-2 : 0 card, 0 réglage, 0 lot à
     basculer (mesuré), la v1 retirée des choix — le select et l'« auto » du reader ne la
     proposent plus.
   ⏳ Non couverts : les graphes du Studio (un nœud qui nomme un modèle), et une valeur écrite
   APRÈS la succession par une surface qui ne normalise pas (l'assistant qui nommerait l'ancienne
   clé) — le reader la normalise (`RETIRED_IDS`), pas toutes les apps. Tests : `tests_succession`.
   - ✅ *2026-11-06 — le cas voisin, le MÊME modèle sous une autre clé* (Fabien : « renomme le
     fichier yolo11l pour l'aligner sur le dépôt ») : `succession.rekey`, `supersede_model …
     --same-weights`. Les mêmes choix suivent (corps commun `_follow_choices`), et avec eux ce qui
     était MESURÉ de ces poids (vitesse apprise `ModelRuntimeStat`, évaluations `ResultEvaluation`)
     et les faits déclarés de la ligne (fiche de l'ancienne superposée à la nouvelle, VIDES seuls
     comblés — `proposals.fill_empty` puis `write_back_model` : l'anatomie que la découverte vient
     d'écrire n'est jamais remplacée) ; l'ancienne, sans fichier, quitte le catalogue, le corpus
     suit les deux clés. Gardes : plus aucun poids présent sous l'ancienne (sinon deux copies → une
     succession), même provenance, même taille. Joué sur `anonymizer:yolo:yolo11l_face_plate_signs.pt`
     → `yolo11l_panoramax.pt` (sha256 confronté à celui que publie le Hub avant de renommer) : 0
     card, 0 réglage, 0 lot ; 1 mesure de vitesse, 2 évaluations, licence/auteur/régime d'accès
     suivis ; le rapport de l'anonymizer régénéré est identique, nom et date mis à part.
4. ✅ **olmOCR v1 retiré du code** (`REMOVAL_LEDGER` R190) : déclaration `READER_MODELS['olmocr']`,
   dossier `MODEL_PATHS['ocr']['olmocr']`, `DEFAULT_MODEL`/`get_model_info` morts du reader, entrée
   `olmocr` et repli sur la déclaration du backend (`olmocr_backend._weights` exige désormais la
   ligne confiée). ⚠ Corrigé le même jour : olmOCR-2 ne GRISE pas « mode » et « langue » — sa
   ligne, installée par la route, ne déclare pas `params`, et l'UI ne grise jamais sur une
   absence ; ⏳ faire remonter au catalogue ce que le backend sait de sa lecture.
5. ✅ **Les TABLEAUX OFFICIELS deviennent des sources de bancs** (Fabien : *« pour 2, les tableaux
   officiels »* ; *« compléter la mesure à priori depuis les sources externes du mieux que l'on peut
   pour débloquer la sélection auto »*). Relevé du jour : 111 modèles installés sans note, ~54
   couvrables par un tableau officiel (inventaire tâche par tâche, URL et correspondances vérifiées).
   Deux sources ajoutées à `benchmark_sync.SOURCES`, déclarées au registre `external_sources` :
   - `linagora_asr` (`load_linagora_asr`) : le classement français de Linagora, un harnais pour 34
     modèles, moyenne des WER (sans casse ni ponctuation) des SEPT jeux français — sans les sept,
     pas noté ; le meilleur décodeur d'un même dépôt ; INDÉPENDANT sauf les modèles de Linagora
     (auto-déclarés, donc sans rang centile). Catégorie `speech-to-text-fr-linagora`, rangée APRÈS
     Open ASR français et avant l'anglais : aucun index existant ne bouge. Elle nourrit aussi la
     découverte (dépôts exacts) ;
   - `published_tables` (`load_published_tables`, `PUBLISHED_TABLES`) : des tableaux DÉCLARÉS un
     par un, chacun FIGÉ à un commit — docs d'Ultralytics (YOLO11 : détection, segmentation,
     classification, pose, OBB ; YOLOv8n), README des auteurs de YOLOv12 (segmentation), fiche
     d'olmOCR-2 (sa valeur BF16, 82,3, sur l'échelle d'olmOCR-Bench déjà lue : comparable à
     Chandra). Valeurs d'auteur (jamais de rang centile), pas une source de découverte.
   L'appariement reste EXACT : un poids GitHub est `owner/repo/<fichier>` (`external_sources.
   github_repo` + le fichier que sert la ligne, `_local_repos`) — un affinage (visages, plaques)
   n'a pas l'identité d'une ligne COCO. Appliqué (`sync_benchmarks`) : **30 notes neuves** (27 YOLO,
   olmOCR-2, Kyutai 19,0, LinTO 13,0), aucun index d'un modèle installé déplacé (une proposition
   passe de l'Open ASR anglais au français de Linagora). Tirage mesuré ensuite : le reader suit le
   curseur (GLM-OCR → Chandra ; olmOCR-2 classé derrière Chandra, 82,3 contre 85,8, et plus lourd) ;
   le transcriber reste sur Whisper à tous les crans — c'est sa PRIORITÉ déclarée
   (`options_resolution`, mesure de Fabien sur les entretiens), pas un manque de note.
   ⏳ Écartés, et pourquoi : une note qui donnerait le SEUL modèle noté d'une tâche (il gagnerait à
   tous les crans — `WAMA_QUALITE §0`) ou d'une tâche sans tirage (diarisation pyannote, choix fixe ;
   SAM3, table-transformer, YOLOPv2) ; des protocoles différents (YOLO26 « e2e », Higgs par deux
   normaliseurs) ; les visages lindevs (vérifier l'empreinte publiée contre la nôtre d'abord) ;
   VibeVoice (Linagora note le portage `-HF`, un `ALIAS` vaudrait pour toutes les sources). Aucune
   source pour l'agrandissement, le débruitage, la profondeur, la vidéo, la synchro labiale.
   Tests : `tests_published_tables`.
6. ✅ **Les DESCRIPTIONS se gardent et se comblent** (Fabien : *« à l'installation des modèles on a
   pas forcément les descriptions courtes et longues »* ; *« l'exploration de sources externes (même
   web) peut permettre de combler les trous de description à minima »*). Mesuré sur 666 lignes :
   27 textes génériques du balayage (« Snapshot HF … », « Version GitHub … »), 68 très courts (54
   YOLO déclarés « YOLO detect », 14 « Ollama LLM (x Go) »), ~488 distants réduits à « <fournisseur>
   — modèle distant (<type>) » ; aucune vide. Une description FAUSSE n'a pas de mesure mécanique (la
   ligne v1 d'olmOCR se disait « olmOCR-2 ») : elle se refait en nommant la ligne (`--keys`).
   - la découverte MARQUE son texte de remplissage (`ModelInfo.description_placeholder` : balayages
     générique et GitHub, Ollama, distant sans description), et la synchronisation ne remplace plus
     une vraie description par lui — la règle des capacités (`model_sync._sync_model`) ; le
     remplissage s'écrit marqué (`DESCRIPTION_PLACEHOLDER_KEY`) ;
   - le FOURNISSEUR qui décrit ses modèles est lu (OpenRouter, `cloud_models.list_remote_models`) ;
   - `manage.py describe_models [--keys …] [--limit N] [--no-web] [--apply]` comble les lignes
     marquées (`services/model_descriptions.py`) : la FICHE du Hub (son dépôt, ou le modèle d'origine
     d'une quantification), sinon une recherche web (`search_engines`), résumée en anglais (langue source,
     corrigé le 2026-11-08 : la consigne disait « en français ») par le LLM local par défaut, « n'invente rien », la source tracée (`DESCRIPTION_SOURCE_KEY`, collante).
     La fiche se lit par LE lecteur d'un fichier de dépôt du Hub (`prospector.hub_raw_file`, rien
     dans le cache), que la licence et la configuration emploient aussi (revérification du 30/10 :
     trois lecteurs pour un geste) ;
     Essai à blanc juste sur olmOCR-2, Kyutai, FrWhisper (fiche) et gemma4:12b (web).
     ✅ **Appliqué le 2026-10-30** après la relance : `sync_models` → 476 lignes distantes portent
     la description de leur fournisseur (OpenRouter), 63 lignes restent marquées ; `describe_models
     --apply` les comble toutes (29 par la fiche, 34 par le web — Anthropic, ILaaS, Ollama).
     Relu : un GGUF sans fiche lisible était décrit par le web ; il l'est désormais par la fiche de
     son modèle d'origine (`card_repos`, chandra-ocr-2 refait). Toute ligne se refait par `--keys`.
   ⚠ Pas de résumé automatique à chaque installation : il charge un modèle sur l'Ollama de l'hôte,
   et la montée de VRAM a déjà fait tomber la machine (`tasks.sync_benchmarks_task`) — l'installation
   MARQUE, la commande comble, à la demande. Les candidats ne portent pas de vraie description à faire
   suivre (« [ocr] 386 téléchargements… ») : c'est la fiche qui décrit. Tests : `tests_model_descriptions`.
7. ✅ **L'indice d'AA est VERSIONNÉ** (2026-10-30, question de Fabien : *« malgré le curseur qualité
   au max, c'est Albert qui était proposé »* au lieu d'ILaaS qwen3.8). Mesuré : AA est passé à
   l'Intelligence Index **v5** (`intelligence_index_version: 5` dans la réponse) — 73 modèles notés,
   les ~500 autres à `null` ; la synchro du 30/10 a écrit 13 lignes sur cette population (surtout des
   modèles frontière) sous LE MÊME nom d'échelle que les 36 lignes v4 du 28/10 (population 570).
   qwen3.8 27B (variante « Low », 15,7) tombait au **11ᵉ centile** et se comparait à des valeurs v4.
   Remède : la version entre dans le nom (`benchmark_sync.aa_scale` → `aa_intelligence_index_v5`), et
   l'étage des sous-indices (`family_scores`) s'abstient quand ses couverts portent plusieurs échelles
   (`model_selector._quality_scalars`). Resynchronisé par la route (`sync_benchmarks`).
   ⚠ **Ce que le remède ne change PAS, mesuré après** : le tirage reste gemma-4-31b à tous les crans.
   Sur la seule échelle où les deux sont mesurés (Arena texte), gemma-4-31b = 1443, Qwen3.8-27B =
   1438 ; et le rang centile de qwen3.8 reste celui d'une population v5 de 73 modèles (ordinal,
   dépendant de sa population — la réserve écrite au rang centile). ⏳ Trois questions ouvertes,
   pour Fabien : (a) un étage « échelle commune » — classer sur l'Elo Arena que tout le lot PORTE en
   méta avant de descendre au rang centile ; (b) la variante AA retenue (« Low » faute de qualificatif
   — quel effort de raisonnement ILaaS sert-il ?) ; (c) l'égalité exacte `albert:gemma-4-31b-it` /
   `ilaas:gemma-4-31b` (même modèle), tranchée aujourd'hui par l'ordre du catalogue. Piste de source :
   **compar:IA** (comparia.beta.gouv.fr, Ministère de la Culture / DINUM) — arène FRANÇAISE, votes à
   l'aveugle, classement Bradley-Terry, jeux de données ouverts sur le Hub (`comparIA`) : une échelle
   en français pour le tirage de l'assistant, à confronter avant tout branchement (`SOURCES`).
   Tests : `TroisiemeBancEtSensTest.test_the_index_version_sent_by_the_source_names_the_scale`,
   `SubsetScaleTest.test_sub_scores_of_two_index_versions_are_not_compared` (contre-épreuves rouges).
   **Suite du 2026-10-31 — les trois questions, tranchées par Fabien** :
   - ✅ (a) **Étage « échelle commune »** : la synchro écrit TOUTES les échelles qui notent un modèle
     (`benchmark_meta['scales']`, liste ordonnée par priorité des sources, sens compris) ; la
     sélection classe sur la première que tout le sous-ensemble mesuré porte, avant le rang centile
     (`benchmark_sync.common_scale_values`, lu par `model_selector._quality_scalars` ET par son
     jumeau `AIModel.best_installed`). Resynchronisé. ⚠ Mesuré après : il ne joue PAS sur le lot de
     l'assistant — `ilaas:qwen-3.6-35b-instruct`, `ollama:gemma4:12b` et `ollama:gemma4:e4b` gardent
     une mesure v4 (AA v5 ne les note pas encore, l'Arena non plus) : le lot n'a aucune échelle
     commune. ✅ **Tranché le 2026-11-02** (Fabien : la garder, marquée) : une ligne qu'aucune
     source ne note PLUS garde sa dernière note, marquée `benchmark_meta['stale_since']`
     (`benchmark_sync.STALE_KEY`, date de la 1ʳᵉ synchro qui ne la confirme plus) — jamais quand
     une source qui la notait était injoignable ; une synchro qui la note à nouveau réécrit la méta,
     la marque part. Le rapport ne dit plus « reste NULL » (faux pour une ligne déjà notée) et nomme
     ces lignes ; la fiche du model manager l'écrit (« périmée : plus notée par sa source depuis
     le … »). Appliqué : **40 lignes** marquées, dont les trois du lot de l'assistant
     (`logs/benchmarks/sync_2026-11-02_stale.log`). Le tirage les lit toujours. Garde
     `StaleBenchmarkTest` (contre-épreuves rouges : code d'avant, règle de la source injoignable
     neutralisée).
   - ✅ (b) **La variante servie se SAIT, elle n'est pas dans les méta-infos** : la liste d'ILaaS ne
     dit rien (`{"id", "object", "owned_by"}`), et WAMA n'envoie aucun réglage de raisonnement à un
     distant (`think` est « Ollama only », `llm_utils.py:566`). Mesuré par trois appels : ILaaS
     raisonne par défaut (`reasoning_content`, `reasoning_tokens`), et refuse un effort inconnu en
     nommant le sien — *« Supported types are xhigh (default), medium, and low »*. La variante AA qui
     correspond est donc « Qwen3.8 27B (Xhigh) » = 20,1 (slug `qwen3-8-27b`), pas « Low » = 15,7, que
     `_choose_variant` retenait par similarité de chaîne. ✅ **Déclaré le 2026-10-31** (accord de
     Fabien) : `benchmark_sync.SERVED_VARIANT` (`ilaas:qwen-3.8-27b` → `xhigh`, la mesure en
     commentaire), lu au SEUL choix de variante — un `ALIAS` aurait apparié par égalité de slug dans
     toutes les sources, et qwen3.8 perdait son Arena (`Qwen3.8-27B`). Resynchronisé : 20,1 (AA v5),
     19,7ᵉ centile ; le tirage reste gemma-4-31b. Garde
     `TroisiemeBancEtSensTest.test_the_served_variant_picks_the_entry_and_keeps_the_other_boards`
     (contre-épreuve rouge, déclaration vidée). ⏳ Non déclarés faute de mesure :
     `openrouter:qwen/qwen3.8-27b` (le fournisseur sous-jacent varie) et `ollama:qwen3.8:latest`
     (Ollama règle `think`, pas un effort). ✅ Relevé à la revérification, **soldé le 2026-11-02** :
     la ligne `ilaas:qwen-3.8-27b` ne déclarait pas la capacité `thinking`
     (`model_capabilities.py:69`) alors qu'elle raisonne par défaut. Elle la porte désormais, tirée
     de la déclaration que l'appel lit : `ExternalSource.lowest_reasoning_effort` (l'effort qui
     coupe la réflexion quand un appel demande `think=False` — `none` chez ILaaS, `low` pour
     `albert:gpt-oss-120b`, mesurés), écrite par `cloud_models.model_info_for` ; détail et mesures
     `WAMA_LLM.md` §1bis levier 1. `SERVED_VARIANT` reste juste : sans `think=False`, rien
     n'est envoyé, ILaaS sert « xhigh ». ⚠ *Précisé le 2026-11-03* : depuis `0e839f4b3`,
     l'assistant envoie aussi `think=False` sous le cran Qualité de son curseur (décision de
     Fabien) — ILaaS qwen3.8 y répond sans réflexion, en dessous de la note « xhigh » sur laquelle
     le tirage le classe ; assumé, c'est le cran Qualité qui la rend (`WAMA_LLM.md` §1bis).
   - ✅ (c) **Égalité Albert / ILaaS sur le même modèle : rien à changer** (Fabien : *« on compte les
     requêtes pour ne pas atteindre la limite de quota, autant utiliser Albert, puis basculer sur
     ILaaS »*) — l'égalité donne Albert, la saturation notée le fait basculer (`source_quota`).
   Tests : `CommonScaleTest` (5, dont le référentiel installé),
   `TroisiemeBancEtSensTest.test_every_source_that_rates_the_model_is_recorded_in_priority_order`
   — contre-épreuves rouges (étage neutralisé, liste réduite au porteur).

## Session du 2026-11-05 : ACE-Step 1.5 par la chaîne, et ce que la vérification des installations a trouvé

Demande de Fabien : *« commence par Minimax et ACE-Step — ça ne demande pas de venv parallèle ? »*,
puis *« seul ACE-Step n'a pas son backend ; vérifie que tout est installé proprement par les
mécanismes de WAMA »*. La route suivie est celle de YuE2 (§Session du 2026-10-01, table) :

| étape | état au 2026-11-05 |
|---|---|
| venv | **pas de venv parallèle attendu** : le `pyproject` amont épingle `torch==2.10.0` sous Linux, mais 2.7.1 sous Windows, et le code d'inférence ne teste aucune version de torch ; transformers 4.57.6, diffusers 0.37.0, accelerate 1.12.0, torchao 0.16.0 sont dans ses bornes. Manquent seulement des imports PARESSEUX hors du chemin d'inférence (`nano-vllm`/`flash-attn` : le LM a le moteur `pt` ; `modelscope` : téléchargement ; `lycoris`/`peft>=0.18` : LoRA ; `pytorch_wavelets` : DCW). La preuve reste l'essai réel sur la carte |
| librairie | `librarian --repo ace-step/ACE-Step-1.5` (la proposition du 30/09 n'était jamais entrée au magasin) → **validée par Fabien** : `ace_step_1_5`, voie vendor, commit `ca1e85fe9430` (la tête amont n'a pas bougé depuis le 29/08) |
| code | ✅ `install_library ace_step_1_5 --allow --apply` (allowlist accordée par Fabien, distincte de la validation du manifeste) : cloné au commit `ca1e85fe9430`, état constaté conforme |
| poids | ✅ déjà installés par le pilote `hf` (9,4 Go : `acestep-v15-turbo`, `acestep-5Hz-lm-1.7B`, `vae`, `Qwen3-Embedding-0.6B`) |
| anatomie | rôle `model` → Valider : la ligne déclare `engine: transformers` (faux — `backend_unserved` de `check_model_completeness`) ; le moteur est la librairie vendorisée. **Trou de la chaîne trouvé au 1er passage** : la proposition n'avait AUCUN moteur — `enforce_vendor_engine` ne reconnaissait qu'une forme du « le code vendorisé charge ce dépôt » (le défaut d'un `from_pretrained`, l'idiome de YuE) ; ACE-Step nomme le sien par une constante de module (`MAIN_MODEL_REPO`). `role_utils.vendor_names_repo` lit cette seconde forme — mesuré sur les moteurs vendorisés installés : aucune constante ne nomme un autre modèle du catalogue (le piège SheetSage2 du 2026-10-03 reste fermé) ; une constante dit le dépôt, pas ses rôles : les composants restent à revoir (la 1ʳᵉ proposition omettait `Qwen3-Embedding-0.6B`, et ses langues n'étaient pas au vocabulaire). Garde : `tests_dev_ai_bridge.VendorEngineFromSourcesTest` (contre-épreuves rouges). ✅ **La source du `transformers` faux, corrigée le 2026-11-06** (Fabien : « corrige la source du moteur ») : ni la carte ni un rôle — la DÉRIVATION du disque du 2026-09-07 (`dc48305c4`), d'avant la preuve du code distant (`_remote_only`, 01/10) ; cette preuve ne corrigeait que les dérivations suivantes, et la valeur écrite passait pour une déclaration (`deja_declares`), qui barrait la proposition (`fill_empty` ne comble qu'un vide). La carte (`library_name: transformers`, `custom_code`) l'aurait reposée à toute réinstallation. Règle : un moteur que le snapshot RÉFUTE et qu'aucun backend de ce moteur ne SERT n'est pas un fait (`model_registry.refuted_engine`, une lecture du snapshot `snapshot_engine_verdict` pour la synchro et pour l'installation) — la synchro le RETIRE (`engine: None`, lu comme un retrait par `model_sync.merged_composition`), l'installation ne pose pas celui de la carte (`provenance._card_engine`). **Mesuré avant d'écrire** : une seule ligne change, ACE-Step ; LocateAnything-3B (code distant aussi, carte `transformers`) garde son moteur, `LocateAnythingBackend` le sert. Garde : `tests_engine_derivation.ARefutedEngineIsNoFactTest`. ✅ **Les langues, le 2026-11-06** (proposition rejetée par Fabien) : `languages: ["50+ languages"]` passait la validation, qui ne regardait que la FORME de la liste. Le vocabulaire est OUVERT (678 codes ISO 639 distincts au catalogue), sa FORME est fermée : un code de 2 ou 3 lettres, une région BCP 47 éventuelle (`zh-cn`), ou `*` — `model_capabilities.is_language_tag`, pour les trois clés de langue (`LANGUAGE_CAPABILITIES`), lue par le validateur du kind (`validate_model_body`, donc le plan et « Valider ») et SERVIE aux rôles qui écrivent un manifeste `model` (`role_utils.model_vocabularies`) ; ses deux jumeaux, ramenés à la revérification : le PRODUCTEUR des langues d'une fiche (`prospector.card_facts` ne garde que les codes — le `language: code` des modèles de programmation aurait rendu invalide le manifeste que le rôle complète par ce fait) et le contrôle du CATALOGUE (`check_model_taxonomy`, même lecture `model_capabilities.languages_outside_vocabulary` : une ligne écrite par une découverte ne passe pas par le validateur ; mesuré : toutes au vocabulaire). **Mesuré avant d'écrire** : aucune valeur refusée au catalogue (145 lignes), au corpus ni au magasin. Gardes : `tests_manifest_proposals.ManifestProposalTest.test_a_language_that_is_no_language_code_makes_the_proposal_invalid`, `tests_dev_ai_bridge…test_the_vocabularies_carry_the_language_rule`, `tests.FaitsDeLaCarteTest` (l'étiquette `code`), `tests_taxonomy_guards.TaxonomyCommandLanguagesTest` (contre-épreuves rouges). ✅ **Les composants, le 2026-11-06** (Fabien : « on ne laisse pas de trou ou de piège ») : l'anatomie DEVIENT ce qu'on tire, et rien ne vérifiait qu'elle était complète — la 1ʳᵉ proposition oubliait `Qwen3-Embedding-0.6B/` et `acestep-v15-turbo/silence_latent.pt`. ⚠ *Diagnostic corrigé deux fois* : un signal propre à ACE-Step (pansement), puis, à la revérification, « les règles de variantes existantes suffisent, aucun champ » — **faux à la mesure** : sur les 44 anatomies du catalogue, 25 laissaient des poids hors composants, et après les règles existantes (complétées des noms de quantisation GGUF et ONNX, des copies de pipeline, des conversions `transformers` d'un `.nemo` ou d'un `.pt`) il restait des AUTRES modèles du même dépôt (YOLO), un composant facultatif (`safety_checker`), un VAE alternatif, des voix lues mais non déclarées (Phonon) et des motifs qui ne désignaient rien (CodeFormer) — indiscernables d'un oubli par le nom. Règle (`model_installer.anatomy_gaps`) : chaque poids est réclamé, reconnu comme variante, ou ÉCARTÉ avec sa raison (`composition.excluded`, `WAMA_MANIFEST_SPEC §7`) ; trois lieux — l'installation refuse avant de tirer, « Valider » refuse ce que le plan montre (`ManifestKind.confront`), `check_model_completeness` nomme les lignes (`anatomy_incomplete`) ; le rôle `model` reçoit la règle (`prompts/model.txt` §9). Anatomies corrigées dans leur déclaration : YOLO (dérivées : les autres poids du dépôt écartés), SD 1.5 et SDXL (`imager/utils/model_config.py`), Phonon (voix), CodeFormer (motifs de fichiers). Restait **1** : `anonymizer:yolo:yolo11l_face_plate_signs.pt`, renommé à la main avant la chaîne (le dépôt porte `yolo11l_panoramax.pt`) — ✅ *renommé au nom publié le même jour (décision de Fabien), clé suivie par `succession.rekey`* ; et les deux versions GitHub (`Phhofm/models`) n'avaient aucun inventaire — ✅ celui d'une version est le dossier que le pilote `github` a posé. **46 anatomies sur 46 complètes.** Garde : `tests_anatomy` (contre-épreuves rouges). ✅ **ACE-Step : l'anatomie complète par le rôle, lancé PAR L'ASSISTANT, le 2026-11-07** (Fabien : « on passe par la route, on l'éprouve, on robustifie ») — six tours d'un fil de développement (ILaaS qwen-3.6-35b) ont mis au jour SIX trous, comblés dans la route : ① le rôle ne jugeait que la FORME et se disait « VALIDE » d'une anatomie que « Valider » refusait → il passe sa sortie au juge même de « Valider » (`proposals.judge`, la superposition et la liste de `plan`) et se reprend UNE fois sur le verdict ; ② refusé, le modèle a ÉCARTÉ l'encodeur de texte (« not used ») et `silence_latent.pt`, et « écarté » vingt configurations → une exclusion n'écarte qu'un POIDS, et un poids que le code VENDORISÉ du moteur nomme (`vendor_installer.vendored_code_names`, chaînes littérales du clone — `init_service_loader_components.py:90`, `init_service_loader.py:211`) ne s'écarte pas (`anatomy_gaps` : `excluded_but_read`) ; ③ repris, il n'a pas su corriger → ces deux faits sont MÉCANIQUES et le rôle les pose lui-même (`role_utils.enforce_engine_read_anatomy`, sur `model_installer.engine_read_weights`) ; ④ une réinstallation par anatomie laissait le code distant (le DiT est chargé en `trust_remote_code`), les `spiece.model`, les gabarits de chat — MESURÉ sur les 37 anatomies tirées du Hub : 8 lignes déjà touchées (Audio8, SheetSage2, MusicGen ×3, Supra2, Higgs, Qwen-Image-Edit) → fichiers de bord complétés (`_PATTERNS_DE_BORD` : `*.py`, `*.model`, `*.tiktoken`, `*.jinja`) ; ⑤ la surface « dev » relancée avec WAMA démarrait encore : le tour perdait ses outils en silence et répondait « Outil inconnu » → le tour le DIT (`mcp_client.dev_surface_unreachable`, au prompt et au résultat) ; ⑥ l'assistant a confié à Claude Code, en ÉCRITURE, la « correction » du fichier d'`outputs/`, puis lu le verdict périmé de ce fichier pour faire valider → une sortie de rôle ne se corrige pas à la main (`dev_claude_code` refuse), sa lecture porte le verdict de « Valider » À L'INSTANT (`dev_read_output` : `validate_now`), et l'outil de plan lit la file (`plan_model_integration` : `awaiting_decision`) et nomme le rôle `backend` au lieu de « écrire le backend ». **Mesuré avant d'écrire** : 48 anatomies sur 48 restent complètes ; une réinstallation de la proposition d'ACE-Step apporte 27 fichiers sur 28 (`.gitattributes` seul reste). Proposition au magasin, « Valider » : 0 refus (5 composants, moteur `ace_step_1_5`) — **la validation est à Fabien**. Gardes : `tests_dev_ai_bridge.ModelRoleTakesOneRepriseOnTheVerdictTest`, `…EngineReadAnatomyIsAFactTest`, `tests_anatomy` (`…vendored_engine_reads…`, `…exclusion_sets_a_weight_aside…`, `…brings_what_loaders_read…`), `tests_manifest_proposals` (`…verdict_validate_will_give…`, `…says_what_validate_says_now`), `tests_mcp_client…unreachable_dev_surface_is_said…`, `tests_dev_job_follow_up…never_corrected_by_hand`, `tests_model_loaded_by` (`…backend_role`, `…waiting_proposal…`, `…reads_the_queue_itself`) — contre-épreuves rouges |
| backend | ✅ rôle `backend` → revue → Valider. ⚠ Le code amont TÉLÉCHARGE un composant absent (`init_service_downloads._ensure_models_present`, Hub ou ModelScope) : le backend ne doit l'atteindre qu'avec un paquet complet, et le refuser plutôt que tirer (règle « par la route ») — 🔄 **2026-11-08, par l'assistant** (manifeste validé par Fabien la veille). 1ᵉʳ essai refusé par les contrôles : `SUPPORTED_MODELS` dans la classe, le clone nommé en paquet requis, et l'appel de `initialize_service`, qui mène au téléchargement (`_ensure_models_present` → `snapshot_download`) ET réécrit le code `.py` du snapshot installé (`_sync_model_code_if_needed` : `_check_code_mismatch` rend `configuration_acestep_v15.py`, `modeling_acestep_v15_turbo.py`). Comblé dans la route : la matière du rôle porte la doc d'inférence du clone, les fonctions qui téléchargent ou y mènent, et le code de l'entrée documentée (`run_backend.vendor_material`) ; les contrôles refusent un backend qui en appelle une (`check_source`, lecture commune `common/utils/download_calls.py`, sortie de `tests_install_route`) ; le rôle se reprend une fois sur leur verdict ; la file et la route disent le verdict du moment (`backend_proposals.refusals`) *(relevé du 2026-12-26 : fait le 10/11 (`bdb487518`).)* |

**La notification d'une tâche de développement mène à sa décision** : la fin du librarian disait
« Propositions écrites (en attente de validation) » sans bouton « Ouvrir ». `dev_tools.proposals_url`
pose l'adresse de la file du model manager (ancre `mmProposals`) quand une sortie de la tâche y
ATTEND — un manifeste au magasin, désigné par sa sortie d'`outputs/`, ou un backend proposé ; la
page descend à la file une fois chargée. Garde : `tests_dev_job_follow_up` (contre-épreuve rouge).

**Vérification des installations** (`check_model_layout`, `verify_models`,
`check_model_completeness`, plans `install_library`, `tests_install_route`) :
- ✅ aucun snapshot étranger ; vendors `musetalk`, `codeformer`, `yue` conformes à leur commit ;
  garde de la route verte (17 tests).
- ⚠ `triposr` : vendor ABSENT (le plan dit `clone`) — l'image→3D n'a pas son moteur sur disque.
- ⚠ `verify_models` signale deux « orphelins » — *corrigé le jour même (Fabien : « yolopv2 tourne
  déjà dans le cam analyzer ») : la première rédaction disait « sans poids sur disque », conclu du
  rapport sans regarder le disque.* Les deux poids SONT en place :
  - `anonymizer:yolo:yolopv2.pt` est l'ANCIENNE ligne du balayage YOLO de l'anonymizer ; YOLOPv2
    vit sous `github:CAIC-AD/YOLOPv2:V0.0.1` depuis le 2026-10-16 (`_discover_road_models`, même
    fichier, découvert et installé), et le balayage ne le reprend plus (`_declared_here`) : un
    doublon resté au catalogue — moteur `ultralytics`, tâche `segment`, donc TIRABLE par
    l'anonymizer comme détecteur, et sa désinstallation aurait effacé le fichier que lit le
    cam_analyzer. ✅ *Soldé le 2026-11-06 (Fabien : « corriger, sans rien casser dans le cam
    analyzer »)* : la synchro relève toute ligne qu'elle ne découvre plus dont l'emplacement de
    poids est DÉSIGNÉ par une ligne découverte — la règle de la découverte (`_designated`,
    `designated_locations`) étendue à la réconciliation
    (`ModelSyncService._drop_rows_superseded_by_location`, même garde que la relève par dépôt :
    une découverte complète) ; seule la LIGNE part, le corpus la suit (`forget_in_corpus`).
    **Mesuré avant d'écrire** : une ligne sur les 91 non découvertes ; aucune table ne la cite ; le
    cam_analyzer ne lit que `YOLOPV2_KEY` et le chemin de ses profils (4 profils, ce fichier).
    Gardes : `tests_component_repos.ARowWhoseWeightsAnotherDesignatesTest`,
    `tests.SupersededSnapshotTest`, `cam_analyzer.tests_road_model_download.TheOlderScanRowIsRelievedTest` ;
  - `huggingface:nvidia/LocateAnything-3B` (15,6 Go, complet) n'est plus DÉCOUVERT : sa famille est
    déclarée dans `MODEL_PATHS` (`locate_anything`), donc le balayage générique la saute
    (`_discover_installed_hf_snapshots`, « dédup par famille »), et aucune découverte d'app ne la
    porte — un trou de la découverte.
  ✅ **Soldé le jour même, la seconde voie (décision de Fabien : « universel et définitif »)**. Le
  trou est double : à l'INSTALLATION (LocateAnything vient du PoC du 27/07, BART d'avant la route,
  aucun n'est passé par les mécanismes) et dans la CHAÎNE (déclarer une famille — étape 1 de la
  checklist d'ajout — suffisait à retirer de la découverte tout snapshot qu'elle contient, sans
  que la synchro le dise ; un modèle installé par la route dans une famille déclarée sans app pour
  le découvrir y tombait pareillement). La règle : un dossier de poids installé n'est écarté du
  balayage que si une entrée découverte le DÉSIGNE — son dépôt (`platform_ref`, composant), sa
  clé (version GitHub) ou son emplacement (`extra_info['path']` = ce dossier ou dedans — celui
  que lit `weights_dir_of` ; `model_registry._designated`) ; le dossier de famille, et un
  `install_dir` qui le nomme, ne désignent rien. **Mesuré** sur le disque
  réel : des 31 snapshots des familles déclarées, 29 étaient déjà portés par leur dépôt ; la
  découverte passe de 586 à 588 clés — exactement LocateAnything-3B et `facebook/bart-large-cnn`
  (1,6 Go, `vlm/bart`), rien d'autre ne bouge. Gardes : `tests.SnapshotsInstallesTest`,
  `tests_github_install.GenericScanCataloguesAGithubReleaseTest`,
  `tests_wan_video_backend` (FastWan reste à l'imager par son dépôt). ✅ *(soldé ci-dessous, R219)* BART : une famille
  déclarée (`settings.py`, `bart`) qu'aucun code ne lit depuis son retrait du 2026-03-18 — ses
  poids sont désormais visibles et désinstallables ; la retirer, ou non, est une décision.
  *Précisé le 2026-11-06 (question de Fabien : « Bart est considéré vlm, j'ai un doute ») :*
  le type `vlm` est celui du DOSSIER où l'ancien describer l'avait rangé (`MODEL_PATHS['vlm']
  ['bart']`, que le balayage lit comme catégorie) — il est faux, `bart-large-cnn` résume du TEXTE,
  sans entrée image. La ligne n'a ni tâche ni capacités (snapshot sans `README.md` : aucune fiche
  à lire), et c'est la seule ligne du balayage dans ce cas (mesuré). La décision n'est pas « par
  quelle route installer » : les poids sont là, aucun code ne les lit. ✅ **Retiré le jour même
  (Fabien : « retire BART », `REMOVAL_LEDGER R219`)** — vérifié avant : le describer résume par un
  LLM, BART est anglais seul, de presse, borné à 1024 tokens ; poids désinstallés par la route,
  famille et restes du type « résumé » retirés du code.
- ⚠ `Minimax-h3-Turbo-SLA` (3,1 Go) est INSTALLÉ sans moteur ni base : c'est un LoRA de
  MiniMax-H3, dont la base (464 Go au catalogue) ne tient pas ici — à garder ou retirer, décision
  de Fabien. Ce n'est pas MiniMax-Music3 (composer, moteur audio.cpp, servi).
- ⚠ **le moteur audio.cpp n'est pas passé par la route** : binaire compilé à la main le
  2026-08-27 dans `~/tools/audio.cpp` (`LICENSING.md`), antérieur à la règle du 2026-10-16 ; ni
  manifeste `library`, ni commit épinglé. La voie vendor sait cloner au commit, pas COMPILER : un
  manque de la route, à combler dans la route (décision à prendre). Au passage, son sous-processus
  n'était pas atteint par ⏹ : porté sur `process_control.run_child` (`ROADMAP` gouvernance ⑦).
- ⚠ le 429 de la recherche de variantes arrêtait toute la passe d'évaluation : soldé (§variantes
  quantisées, note du 2026-11-05).

## Session du 2026-11-05 (suite) : l'EMPREINTE vérifiée quelle que soit la source — et Whisper installé comme tout dépôt du Hub

Question de Fabien sur Whisper : *« pourquoi l'empreinte n'est plus vérifiée fichier par fichier ?
Qu'est-ce que ça change si c'est la même version qui vient d'une autre source ? »*, puis : *« il faut
compléter la route — uniformité et universalité, du mieux possible quelle que soit la source »*.

**Ce qui était mesuré** : les pilotes `files` et `github` confrontaient chaque fichier à une
empreinte ÉPINGLÉE ; le pilote `hf` déléguait à `huggingface_hub` 0.36.2, qui ne contrôle que la
TAILLE reçue (« Consistency check failed: file should be of size… ») ; le pilote `yolo` un plancher
de 1 Mo, sur l'adresse « latest ». Le Hub publie pourtant l'empreinte de CHAQUE fichier d'une
révision (`model_info(files_metadata=True)` : `sha256` d'un fichier LFS, `blob_id` git des autres),
et l'API GitHub le `digest` de chaque asset (mesuré : les 313 assets d'`ultralytics/assets` v8.4.0).

**Ce qui est livré, dans la route** (`model_installer`, en-tête « L'empreinte de ce qu'on installe ») :

| pilote | contre quoi | où |
|---|---|---|
| `files`, `github` | l'empreinte ÉPINGLÉE dans la déclaration (`pinned`) | inchangé — le résultat le dit désormais |
| `hf` | ce que le Hub PUBLIE pour la révision tirée (`published`) — sha256 LFS, blob git ; un fichier qui diffère est retiré (lien et blob), une empreinte illisible refuse | `verify_hf_snapshot`, `git_blob_sha1` ; lecture unique des fichiers publiés : `prospector.hub_files` (`_siblings` en dérive) |
| `yolo` | le `digest` publié par l'API GitHub pour l'asset de la version COURANTE, dont le tag réel fige l'adresse ; un fichier en place y est confronté ; sans empreinte publiée, la taille publiée (`download_asset(size=…)`) | `pull_yolo_weights`, `github_release('…:latest')` |
| `ollama` | le démon vérifie chaque couche (« verifying sha256 digest ») — rien à refaire | `pull_ollama_model` le rapporte |

Chaque résultat porte `verified` (`{'against', 'count'}`), que le journal des installations garde
(`install_history._close`). Garde : `tests_install_fingerprints` (vérification réelle sur un
snapshot à la disposition de la librairie, liens compris ; contre-épreuves).

**Whisper aligné sur cette règle** (décision de Fabien : « on réaligne au réel ») : les lignes
`transcriber:whisper` et `huggingface:Systran/faster-whisper-tiny` nomment le dépôt que le moteur
LIT (`Systran/faster-whisper-*`, la conversion CTranslate2 publiée par l'auteur de faster-whisper —
OpenAI ne publie pas ce format) et portent le modèle d'origine (`base_model: openai/whisper-*`,
relation `quantized`, le mot du Hub pour un export de format : le banc l'apparie toujours, il ne
devient pas une dorsale). Licence `apache-2.0 AND mit` (les deux, décision de Fabien) : une
licence COMPOSÉE qui contient celle de la carte n'est plus réécrite par elle (`set_identity`), et
l'audit des licences qualifie une expression par ses termes (`license_audit.license_terms`).
Les fichiers déclarés un à un (R211) sont retirés (`REMOVAL_LEDGER R216`) : installés par `hf`
dans le dossier de famille, lus sans réseau (`local_files_only`).

**Après la relance (même jour)** — identité posée par la route manifeste (`extract → validate →
write_back → corpus`) ; les deux modèles installés par `pull_model` (le geste public
`request_install`, journalisé) : `verified` = 7 fichiers (large-v3) et 6 (tiny) contre les
empreintes publiées, aux mêmes révisions qu'avant (`edaa852`, `d90ca5fe`) ; la licence composée a
tenu contre la pose d'identité de l'installation (`mit` lu sur la carte). Vérification réelle,
réseau du Hub coupé (`HF_HUB_OFFLINE=1`) : la sonde des langues entend l'anglais (p = 0,998),
large-v3 se charge du snapshot et transcrit ; `/stt` du service de voix transcrit (25 s, chargement
compris). Les deux dossiers plats du 02/11 (3 Go) sont retirés (R216).
**Revérification (`/reverif`)** — trois écritures ramenées à leur brique : l'identifiant git d'un
fichier vit à côté de `sha256_of` (`common/utils/provenance.git_blob_sha1`, même cache) ; la
vérification lit le snapshot par `prospector.local_inventory` (son jumeau local) ; l'empreinte d'un
asset GitHub se lit par `prospector.published_asset`, que l'épinglage de la prospection partage
avec le pilote `yolo`. Le levier B d'`hf_weights` vérifie aussi ce qu'il télécharge, et l'assistant
dit ce qu'une installation a vérifié (`list_installations`, `install_history.verified_text`).

## Session du 2026-11-06 : les notes des modèles DISTANTS complétées — et ce que l'appariement refusait

Demande de Fabien : *« Complète au mieux les notes des modèles distants »* (suite du council du
04/11, `WAMA_HARNESS §7.4` : aucun plancher de modèle possible tant que la plupart des distants
n'ont pas de note). Synchro à blanc d'abord, chaque ligne distante sans note examinée contre les
entrées des sources (cache du jour) :

| ligne | ce que disaient les sources | sort |
|---|---|---|
| `albert:mistral-small-3-2-24b-instruct-2506` | Arena « Mistral Small 3.2 (2506) », sans taille | ✅ `ALIAS` — dépôt déclaré (`platform_ref`), seule publication de la série 3.2, même date « 2506 » : Arena 1 338 |
| `ilaas:mistral-small-4-119b` | AA « Mistral Small 4 (Reasoning) », sans taille | ✅ `ALIAS` — UNE entrée AA, aucune autre taille de la série : AA v5 4,3 |
| série Claude 5 (`anthropic:*`) | AA et Arena, chaque effort en entrée « (Max, Default Fallback) », « (High) »… | ✅ appariée — règle des parenthèses ci-dessous |
| `ilaas:mistral-medium-latest` | AA Medium 3.5, Arena 3, 3.1, 3.5 | ⏳ sans note : ILaaS ne dit pas quelle version sert l'alias (`/models` : `{"id","object","owned_by"}`) — rien n'est supposé |
| `albert:gpt-oss-120b` | aucune entrée, AUCUNE source, aucune catégorie | ⏳ sans banc (constat du 22/09 inchangé, `DEV_UNSCORED_ALLOWED` fait foi) |
| `albert:ministral-3-8b`, `ilaas:qwen-3.6-35b-instruct` | plus notés par AA v5 ni l'Arena | note v4 gardée, périmée (règle du 02/11) |

**Deux défauts de l'appariement, corrigés dans `benchmark_sync._compatible`** (sans taille des deux
côtés, ce sont les qualificatifs qui tranchent — `AppariementSansTailleTest`) :
- **les parenthèses qualifient la VARIANTE, pas le modèle** (`_core_name`) : l'effort de
  raisonnement, le mode, la date que AA et l'Arena y écrivent étaient lus comme des mots
  étrangers, et « Max » comme un palier commercial — toute la série Claude 5 restait sans banc ;
- **aucun mot étranger dans les DEUX sens** : seuls ceux du tiers étaient regardés ; une fois les
  parenthèses lues, « GLM 5.3 Prime », « FlashX », « FlashX Legal » d'OpenRouter prenaient la note
  du GLM 5.3 de base. Contre le tiers, notre nom entier (son préfixe d'éditeur couvre l'« Amazon »
  d'« Amazon Nova Lite ») ; contre le nôtre, ses mots de modèle (`_model_words` : sans
  parenthèses, ni préfixe d'éditeur ou de source, ni mots de tirage).
Et le choix de variante lit notre nom sans ses parenthèses : « GLM 5.3 » et « GLM 5.3 (batch) »
recevaient deux notes (23,1 et 31,7).

**Essayé et retiré** : préférer la variante « de référence » du banc (slug nu) quand l'effort servi
n'est pas déclaré. Elle rendait la série Claude 5 cohérente, mais supposait l'effort servi — ce que
la décision du 31/10 refuse (point 7 (b) : la variante servie se MESURE ;
`TroisiemeBancEtSensTest`, sa contre-épreuve sur `openrouter:qwen/qwen3.8-27b`, l'a dit en rouge).
Conséquence assumée : sans `SERVED_VARIANT`, un modèle prend sa PIRE variante — Claude Opus 5.5 à
34,8 (« Low »), sous Opus 5 à 44,2, qu'AA ne note qu'en « Max ». ⏳ Mesurer l'effort que l'API
d'Anthropic sert à WAMA (aucun réglage n'est envoyé) demande un appel facturé.

**Mesuré, état de départ contre état final (synchro à blanc)** : 213 → 224 appariements ; gagnés
justes : les deux Mistral, sept Claude, DeepSeek V4.1 Flash (×3), GLM 5.2, GLM 5.3 (×2) ; perdus
JUSTES, qui prenaient la note d'un autre modèle : « V4 Flash Vision Exp », « Qwen3.8 Max Prime »,
« GLM 5 Turbo », « Hy4 Preview » (leur ancienne note reste, marquée périmée — règle du 02/11) ;
porteur changé : DeepSeek V4 Pro (×2), de l'Arena à AA v5 (23,1), son entrée AA étant lue.
Écrit par la route (`sync_benchmarks`, toutes sources joignables ; rapport
`logs/benchmarks/sync_2026-11-06_remote.log`). Gardes : `tests_benchmark_variants` (7), cinq
mutations, cinq rouges ; `wama.model_manager` 1 033 tests OK.

⚠ **Effet sur le tirage de l'assistant, À DÉCIDER** : AA v5 note désormais « Gemma 4 31B
(Reasoning) » à 4,4 — 2,2ᵉ centile de sa population de 93, surtout frontière. Le lot de l'assistant
n'ayant pas d'échelle commune (qwen-3.6 et les gemma4 locaux n'ont qu'une note v4), le tirage passe
au rang centile et retient `albert:deepseek-v4-flash-0731` (72,2ᵉ centile de l'Arena) — alors que,
sur l'Arena qui note les deux, gemma-4-31b (1 443) bat deepseek (1 432). Ce n'est pas l'appariement
de ce jour (la synchro à blanc d'AVANT le montrait déjà, la synchro de nuit de 01:25 l'aurait
écrit) : c'est la réserve écrite au rang centile — deux populations différentes ne se comparent pas.
✅ **Revu le même soir (demande de Fabien)** : la synchro écrit le rang de chaque échelle, et l'étage
lit chacun dans la population la plus partagée du lot (`shared_percentile_values`, détail et mesure
`WAMA_QUALITE §0`, après « le rang centile est branché ») — Gemma 79,5 (Arena) devant DeepSeek 72,2,
le tirage revient à `albert:gemma-4-31b-it`. Synchro réelle : `logs/benchmarks/sync_2026-11-06_per_scale_rank.log`.

**La mesure de Claude 5 sur l'ABONNEMENT (même soir, demande de Fabien)** — par le chemin de WAMA
(`claude_code.prepare`, sans utilisateur ni surface MCP, CLI 2.1.319), sans `--effort`, que WAMA ne
passe pas :
| alias | modèle servi (`modelUsage`) | réflexion, défaut / high / low (max) |
|---|---|---|
| `opus`, `default` | `claude-opus-5-5` | 395 / 349 / 178 (2 131) |
| `sonnet` | `claude-sonnet-5-5` | 245 / 272 / 175 (énigme plus dure : la première ne départageait pas) |
| `fable` | `claude-fable-5-1` | 329 / 346 / 204 |
L'effort servi est celui des réglages que lit le CLI : `--debug` nomme le fichier
`C:\Users\fmoreau\.claude\settings.json` (le compte de la machine), qui porte `effortLevel: high` ;
la réflexion le corrobore. La sortie du CLI, elle, ne nomme jamais l'effort. D'où quatre `ALIAS`
mesurés (`claude_code:*` → l'entrée AA « (High) » : Opus et défaut 51,8, Fable 47,2, Sonnet 41,5) —
ces lignes n'avaient AUCUNE identité (alias sans version), donc aucune note. ⚠ Deux faits datés : un
alias suit le dernier modèle, l'effort suit ce fichier — à remesurer après une sortie ou un
changement de réglage. ⚠ **Ce que la mesure ne dit PAS** : l'effort par défaut de l'API (lignes
`anthropic:*`) — le CLI envoie toujours le sien ; ces lignes gardent leur pire variante tant que
l'API n'est pas mesurée (appel facturé).
Noter l'abonnement le ferait gagner le tirage de l'assistant (Opus 5.5 en tête) pour un compte qui
autorise le cloud commercial : décision de Fabien, *« il vaut mieux une demande explicite de
l'utilisateur pour passer par Claude »* — l'admission automatique l'écarte désormais
(`WAMA_LLM §2ter`, « L'abonnement Claude Code sert quand on le NOMME »). Synchro réelle :
228 lignes notées (`logs/benchmarks/sync_2026-11-06_subscription.log`).
⏳ **Deux décisions de Fabien en attente (consignées le 2026-11-10)** :
- **D2 — l'effort de l'abonnement** : il vient aujourd'hui du fichier de réglages PERSONNEL de la
  machine (`effortLevel: high`, ci-dessus), que WAMA ne voit ni ne fixe. (a) le garder ; (b) le
  fixer à l'appel (`--effort high`) ; (c) le relier au curseur rapide / qualité, comme la
  réflexion des modèles distants. Les `ALIAS` notés « (High) » ne sont justes qu'en (a) tant que
  ce fichier ne change pas, et en (b).
- **D3 — mesurer l'effort par défaut de l'API** (lignes `anthropic:*`) : une mesure FACTURÉE.
  Mesuré le 2026-11-07 : aucun profil n'autorise la dépense automatique (`cloud_metered_auto`),
  un seul compte porte une clé `anthropic` — ces lignes ne servent donc qu'au choix manuel.
⏳ Vu au passage, avant ce jour : les lignes Claude d'OpenRouter (`openrouter:anthropic/claude-*`)
restent sans note — leur identifiant colle l'éditeur à la famille (`anthropicclaudeopus`, contre
`claudeopus` au banc). 📏 **Remesuré le 2026-11-10** (lecture seule du catalogue) : 477 lignes
`openrouter:*`, 123 notées, **354 sans note** ; les 33 lignes `anthropic/claude*` toutes sans note.
Relevé du 2026-11-07 : 220 lignes sans note ont ce même défaut d'identité (éditeur collé), dont
~69 trouveraient leur note au banc — ⚠ avec un piège de dates (une version datée côté OpenRouter,
non datée au banc). Le travail ne dépend d'aucune clé (la liste vient de la clé d'instance) ; son
USAGE par un compte, si : OpenRouter est une clé personnelle non partageable (`WAMA_LLM`,
2026-10-10), d'où le lien avec les quotas d'essai des clés d'instance (`ROADMAP` Phase 3, point
4a, « Devenue INTENTION le 2026-11-07 »).
⏳ Non notés, remesuré le 2026-11-10 : `albert:gpt-oss-120b` ; ~~`mistral-medium-latest` n'a plus de
ligne à ce nom au catalogue~~ — **faux, corrigé le même jour** : la ligne est `ilaas:mistral-medium-latest`
(distante, sans note), à côté des lignes `openrouter:mistralai/mistral-medium-*`, sans note elles
aussi. Ce que le curseur fait de ces lignes : `WAMA_QUALITE §0`, « TROUS DE NOTATION ».

## Veille du 2026-11-06 : LIRE UNE PARTITION SCANNÉE (OMR) dans le Reader — moteurs possibles, rien d'installé

Question de Fabien : *« dans le Reader, pourrait-on gérer les partitions comme on gère le texte ?
L'utilisateur scanne une partition, la partition est rendue typographiée et éditable »*, puis :
*« lance la veille ; on installera ensuite par les mécanismes d'installation des librairies et
modèles en passant par l'assistant, puis la page d'édition texte / partition / autre à venir — de
façon universelle, sans rien réinventer »*. Étude seule : **aucun modèle ni librairie installé**,
aucune décision prise. Recherche externe déléguée à un sous-agent (sources ci-dessous), puis les
faits DÉCISIFS relus à la source par la session (marqués ✔) ; ⚠ = non relu.

### Ce que WAMA porte DÉJÀ (lu au code le 2026-11-06)

- **La partition, nature et page** : nature `score` (`app_registry.SCORE_EXTENSIONS`, l.64 :
  `.abc .mid .midi .musicxml .mxl`) ; brique `score_view` (`common/surfaces.py:987`) — gravure
  abcjs, notes jouées sur l'axe, édition au clavier et à la souris (hauteur, rythme, `ctx.edit`
  annulable), export ABC / MIDI / PDF, plusieurs versions dans une vue — servie aujourd'hui par la
  seule surface `composer.score` (`composer/surfaces.py:51`). **Tout y est en ABC** : l'édition
  (`WamaScore.retime`, `transposeAt`) agit sur le texte ABC.
- **Les briques de notation** : `common/utils/midi_score.midi_to_abc` (l.344) ; deux contrats de
  tâche musicaux — `audio-to-score` rend de l'ABC (`score_extraction_base.py:23`), `audio-to-midi`
  rend du MIDI que la brique commune note (`midi_extraction_base.py`). Patron de la tâche neuve :
  séance SheetSage2 du 2026-10-03 (tâche, contrat, essai, rôles `model` puis `backend`).
- **Aucune tâche « image → partition »** : `ModelTask` (`model_manager/models.py`) n'a que
  `audio-to-score` (l.133) et `audio-to-midi` (l.139) ; l'OCR est `ocr` (entrées `('image',
  'document')`, `work_file`, l.393).
- **Le Reader choisit son moteur par TÂCHE** : `OCR_SPEC = {'task': 'ocr'}`
  (`reader/utils/model_config.py:60`), lu par le select (`reader/params.py:51-52`) ET par le tirage
  « auto » (`reader/tasks.py:77-81`). Un domaine à PLUSIEURS tâches existe : l'enhancer,
  `MEDIA_SPEC = {'task': 'upscale,denoise'}` (`enhancer/utils/auto_model.py:31`). La tâche d'un
  modèle se lit sur sa fiche (`catalog_capabilities(clé)['task']`,
  `composer/utils/model_choice.py:41-43`) : un process peut donc l'EXIGER par `needs` (la règle du
  composer, `fe9f7e6cd`).
- **Le pipeline du Reader** (`reader/function_specs.py:95-106`) : `read` (sortie `text`, nature
  `document`) → `format` → `analyze`. Le réglage `mode` (`ReadingItem.Mode` : auto / imprimé /
  manuscrit) dit le TRACÉ, pas le CONTENU.
- **Le texte du Reader ne s'édite pas aujourd'hui** : ni surface (`reader/` n'a pas de
  `surfaces.py`), ni route d'écriture du texte (`reader/urls.py`). ⚠ Et une surface n'édite « en
  texte » que des champs FICHIER (`Surface.text_value`, `surfaces.py:508-519`) ; `result_text` est
  un `TextField` → sa page passera par une validation déclarée (`Surface.validate`, comme la
  correction du transcriber) ou par un fichier. Et une surface ne mêle pas des natures
  (`surfaces.py:510`) : une page par nature (texte, partition…), chacune ouverte selon ce que la
  card a produit (`Surface.available`).
- **Le scan à côté de la gravure** : briques existantes `image_boxes` (`surfaces.py:826`) et
  `media_viewer` (l.1156) — laquelle convient, à relire à la construction.
- **Installer** (route `AGENTS.md` « librairies et modèles par la route ») :
  - un **modèle** : l'assistant a `search_models` / `install_model` (`tool_api.py:4599-4600`,
    gardés `registries`) ; poids hors Hub : pilote `files` (Hub à un commit, version GitHub,
    fichier d'arbre GitHub, MEMBRE d'archive zip — DeepFilterNet, 2026-11-02) ;
  - une **librairie PyPI** : manifeste `library` (rôle `librarian`) → `install_library <clé>
    --allow --apply` ; l'assistant n'en donne que le PLAN (`plan_library_integration`,
    `tool_api.py:2572-2594`) — l'installation reste un geste humain ;
  - du **code hors PyPI** : la route `library` VENDORISÉE (`install.vendor` = dépôt + commit +
    correctif, clone sous `settings.BACKEND_VENDOR_DIR` ; YuE, TripoSR ; tenue par
    `model_manager/tests/tests_vendor_install.py`) ;
  - un **programme hôte** (paquet `.deb`, binaire Java) : **AUCUNE route**. `grep` de
    `apt-get|\.deb|binaire hôte|host_tool` dans `common/manifests`, `model_manager/services` et
    `docs/construction` : seuls des renvois historiques (ffmpeg, pgvector) et la mention
    « MuseScore 4, binaire hôte » de la veille du 16/10, jamais installé (`which mscore` vide).
- **venv_linux, mesuré** : torch 2.9.1+cu128, transformers 4.57.6, numpy 2.3.5, onnxruntime-gpu
  1.23.2, opencv-python(-headless) 4.10 / 4.13.0.92, pillow 11.3.0, scipy 1.16.2, timm 1.0.22,
  PyMuPDF 1.27.2.2, pdf2image 1.17.0, requests 2.32.5. **Absents** : music21, verovio, homr,
  oemer, rapidocr, musicxml. Hôte WSL : OpenJDK 21.0.11 présent (origine non relevée), `pdftoppm`
  (poppler) et MuseScore absents.

### Les moteurs, relus à la source

| moteur | sortie | licence code / poids | distribution et poids | intégrable par la route ? |
|---|---|---|---|---|
| **copisteria** (KobiMusic, oct. 2026) | MusicXML (une page → `<page>.musicxml`) | Apache-2.0 / Apache-2.0 ✔ | **pas sur PyPI** (`git clone` + `pip install -e .`) ✔ ; Python ≥ 3.12 ✔ ; dépendances non épinglées (torch, torchvision, opencv, numpy, scipy ⚠) — toutes au venv ; poids HF `kobimusic/copisteria` @ `faad5609…`, non gaté ✔ : `evidence-2m.pt`, `v7_obj-recall-30m_best.pt`, `v7_obj-recall_best.pt` ✔ (~131 Mo ⚠) ; PDF par poppler (absent — le Reader rasterise déjà par PyMuPDF) | ✅ code par la route **vendorisée**, poids par `files` (Hub à un commit) |
| **homr** (liebharc) | MusicXML | AGPL-3.0 ✔ ; poids « sous l'AGPL » mais entraînés en partie sur PrIMuS (CC BY-NC 4.0) ⚠ | PyPI `homr` 0.7.0 (2026-06-26) ✔, `requires_dist` ✔ : **`numpy>=2.4.2`** (venv 2.3.5), **`onnxruntime>=1.24.1` en dépendance DE BASE** (le piège du patch n°10 : version CPU masquant la GPU), `Pillow>=12.1.1` (venv 11.3.0), `rapidocr>=3.7`, `musicxml==1.4` → `constraints.no_deps` obligatoire + deux manifestes de plus ; poids = zips de la version GitHub `onnx_checkpoints`, tirés au 1er usage SANS empreinte ✔ et posés DANS le paquet (`script_location` / `workspace` = dossier du module, aucun argument pour un autre dossier ✔) ; modèles de `rapidocr` : origine ⚠ | 🟡 librairie `no_deps` + poids par `files` (membres d'archive) — mais il faut faire lire au moteur des poids hors de `site-packages` (attributs de module à repointer dans le backend : à éprouver) |
| **Transcoda** (NeurIPS 2026) | `**kern` (Humdrum), une page normalisée 1485 × 1050 | AGPL-3.0 (code) / **CC BY 4.0** (poids) ✔ | HF `btrkeks/transcoda-59M-zeroshot-v1` @ `b529f8aa…`, non gaté, **code distant** (`custom_code`, `trust_remote_code=True`) ✔ — le moteur `transformers-remote-code` de SheetSage2 ; tags de carte `omr`, `optical-music-recognition`, `image-to-text` ✔ ; entraîné sur du SYNTHÉTIQUE seul ✔ | 🟡 poids par `hf`, aucune librairie neuve pour l'inférence ✔ ; décodage contraint par grammaire = dépôt à cloner ✔ ; sortie kern → conversion (music21) |
| **Audiveris** | MusicXML 4.0 (`.mxl`) | AGPL-3.0 ⚠ | 5.11.0 (2026-07-11) ✔, `.deb` Ubuntu 22.04 / 24.04 (~78 Mo) ✔, JRE embarqué ⚠ ; CLI `-batch -transcribe -export` ⚠ | ❌ **aucune route** pour un paquet hôte (cf. ci-dessus) — la créer serait une décision |
| oemer | MusicXML | MIT ⚠ / poids : non dit ⚠ | PyPI 0.1.8 (2024-11) ⚠ ; poids 2021 tirés par `urllib` SANS empreinte ⚠ ; son README renvoie à homr ⚠ | ❌ abandonné |
| SMT / SMT++ (Ríos-Vila) | `**kern` | MIT / MIT ⚠ | pas sur PyPI ; épingle `verovio==5.0.0` ⚠ ; certains poids « gated: manual » ⚠ | 🟡 piano / quatuor ; dépassé au banc de Transcoda (ci-dessous) |
| **Legato** (ICLR 2026) | ABC | MIT / MIT, **mais l'encodeur est Llama 3.2 Vision** | décodeur seul sur le Hub ; encodeur `meta-llama/Llama-3.2-11B-Vision` ; épingle transformers 4.54.0, torch 2.6.0, numpy 1.26.4 ⚠ | ❌ **bloqué** : *« the European Union is not being granted the license rights to use multimodal models included in Llama 3.2 »* (billet Hugging Face sur Llama 3.2) ✔ |
| Manuscrit | — | — | aucun moteur mesuré de façon crédible (Clarity-OMR, CC BY-SA, auto-déclaré ⚠ ; MusiCorpus = un JEU de données ⚠) | ❌ hors de portée aujourd'hui |

**Qualité, telle que les AUTEURS la mesurent** (OMR-NED, plus bas = mieux ; ⚠ un banc d'auteur
n'est pas une mesure WAMA, `feedback` « benchmark tiers ≠ mesure WAMA ») — table de copisteria ✔ :

| système | quatuors scans | Lieder scans | piano polonais scans |
|---|---|---|---|
| copista-28m | 8,7 % | 17,7 % | 34,4 % |
| copista-2m | 11,2 % | 17,8 % | 38,7 % |
| homr 0.7 | piano seul | 42,3 % | 48,3 % |
| Transcoda | piano seul | 48,4 % | 55,1 % |
| Audiveris 5.11 | 66,9 % | 51,8 % | 62,6 % |
| Legato | 58,2 % | — | — |

Table de Transcoda ✔ (scans polonais) : Transcoda 63,97 %, SMT++ 80,16 %, Legato 86,73 %. Limites
dites : copisteria **n'écrit pas les paroles**, lit mal les triolets non marqués, imprimé seul ✔ ;
homr ne gère ni lignes d'octave, ni clés d'octave, ni ligatures ⚠.

### La notation : de la sortie du moteur à l'ABC de la page

Les moteurs rendent du **MusicXML** (copisteria, homr, Audiveris) ou du **kern** (Transcoda, SMT) ;
la page et le composer vivent en **ABC**.
- **music21** (PyPI 10.5.2, BSD-3, `requires_python >=3.11` ⚠) : convertisseurs relus dans
  le module `subConverters` de music21 (source citée en fin de section) ✔ — MusicXML en lecture ET écriture, MIDI en écriture,
  **ABC et kern en LECTURE SEULE** (aucune extension de sortie). Donc kern → MusicXML, jamais → ABC.
- **MusicXML → ABC** : `xml2abc` (Wim Vree, LGPL) — pas sur PyPI sous ce nom ⚠ ; `abc-xml-converter`
  1.0.1 (PyPI, LGPLv3) l'emballe mais épingle `setuptools~=69.5.1` (venv 80.10.2) → `no_deps` ⚠.
- **verovio** (PyPI 6.4.1, LGPL-3.0, roue abi3) lit MusicXML / kern / ABC ; ce qu'il ÉCRIT reste à
  relire ⚠. Le prendre pour GRAVER à la place d'abcjs ferait un second chemin : l'édition est
  écrite sur l'ABC (`wama-score.js`).
- Repli existant mais pauvre : MusicXML → MIDI (music21) → `midi_to_abc` — perd l'orthographe des
  notes, les liaisons et la mise en page.
→ Le chemin aligné : **le contrat rend le MusicXML** (l'échange standard, téléchargeable tel quel),
**une brique commune le note en ABC** — le patron d'`audio-to-midi` (le contrat rend le MIDI,
`midi_score` le note).

### Ce que l'intégration demanderait, mécanisme par mécanisme (pour décision)

1. **Tâche** `image-to-score` (nom `<source>-to-<cible>`, comme `audio-to-score`), entrées comme
   l'OCR (`('image','document')`, `work_file`), lue sur les cartes HF par les tags
   `optical-music-recognition` / `omr` (`hf_task_to_wama`, comme `audio-to-midi`) ;
   `check_model_taxonomy` la tient.
2. **Contrat** à `backend_inventory.TASK_CONTRACTS` + **essai** (`backend_proposals`) : une page
   gravée SYNTHÉTISÉE aux notes connues, comme la gamme de SheetSage2 — par verovio ou abcjs, à
   trancher.
3. **Le Reader** : domaine du moteur `{'task': 'ocr,image-to-score'}` (patron de l'enhancer) ; un
   process `read_score`, ALTERNATIF à `read`, chacun EXIGEANT la tâche de son moteur par `needs`
   (patron `plan` / `extract_score` du composer) ; sortie `score` dans un champ fichier (migration
   ADDITIVE, `db_default`) ; formats de téléchargement déclarés (MusicXML, ABC, MIDI, PDF).
4. **La page** : une surface « Éditer la partition » au Reader — `score_view`, la source ABC
   (`text_sections`), le scan à côté —, sans audio : ⚠ la brique SUIT l'audio d'un rôle ; écouter
   une partition lue demande un rendu sonore (abcjs synthétise : à éprouver sans `options.media`).
   Puis la page TEXTE (champ texte → validation déclarée) : les deux pages, une par nature, sur le
   même registre.
5. **Envoyer vers** le composer (port `reference_score`) : la partition lue, chantée par YuE2.
6. **API de l'assistant** dans le même livrable (`/api-outils`, `tests_tool_api_coverage`).

### À trancher (Fabien)

- (a) **Le moteur** — copisteria (meilleur au banc de son auteur, Apache-2.0, code vendorisé,
  pas de paroles), homr (PyPI mais AGPL, `no_deps` et poids à sortir du paquet), Transcoda
  (code distant HF, CC BY 4.0, sortie kern) — ou plusieurs, au même tirage. Recommandation :
  **copisteria, puis homr** pour départager SUR NOS scans (les paroles comptent-elles ?).
- (b) **Les licences** AGPL (homr, Audiveris, code de Transcoda) et le régime NC des données
  d'entraînement de homr — `LICENSING.md`, ta décision, jamais un filtre de la veille.
- (c) **Un programme hôte** (Audiveris) : créer une route d'installation de paquet hôte, ou s'en
  passer. Recommandation : s'en passer (le banc le place derrière copisteria et homr).
- (d) **Texte ou partition, qui décide ?** Le choix du moteur suffit-il (une card « partition »
  = un moteur de partition), ou faut-il un réglage du CONTENU, voire une détection ? `mode` dit le
  tracé (imprimé / manuscrit), pas le contenu.
- (e) **La conversion MusicXML → ABC** : `xml2abc` (LGPL, par la route) ou une brique à nous sur
  music21.

**Mesure à faire après le choix** : installer par la route (assistant pour le modèle, commande
humaine pour la librairie), essayer sur 3 à 4 VRAIES partitions scannées de Fabien (imprimées), et
noter les erreurs par page — une mesure WAMA, pas le banc d'un auteur.

**Décisions de Fabien (2026-11-06, le soir même)** :
- (a) **copisteria d'abord, homr ensuite** pour départager ; d'autres moteurs plus tard si besoin.
- (b) ⚠ **Ce n'était pas une question — corrigé** : WAMA est AGPL-3.0 (`LICENSING.md §1`), donc un
  code AGPL (homr, Audiveris, Transcoda) est COMPATIBLE ; le régime « non commercial » (données
  d'entraînement de homr) est déjà accepté (MusicGen, MuScriptor : `LICENSING.md` l.57-58). La veille
  l'avait listé à trancher sans relire `LICENSING.md`. Reste à faire à l'intégration : la ligne du
  moteur retenu dans `LICENSING.md` (copisteria : Apache-2.0, sans réserve).
  ↳ *(relevé du 2026-12-26 : la ligne de copisteria est dans `LICENSING.md`.)*
- (d) **Détection automatique, choix laissé à l'utilisateur** — c'est un mécanisme EXISTANT, pas
  un neuf : `Param.default_from` (le fichier PROPOSE la valeur d'un réglage, avec sa NOTE ; au
  dépôt dans le navigateur, `WamaParams.bindDefaultFrom`, et à la naissance sur le serveur,
  `user_settings.input_proposals` / `new_element_settings` ; l'utilisateur la change) lisant une
  propriété de la sonde commune (`media_probe.INPUT_PROPERTIES`, l.407-410 : `duration`,
  `needs_ocr`). Précédent exact : l'OCR des scans de l'anonymizer et du Translator
  (`anonymizer/params.py:240-248`, `default_from={"port": "work_file", "property": "needs_ocr"}` ;
  gardes `tests_input_proposals`, dont `TheSwitchFollowsTheInputTest`). À ÉCRIRE : une propriété
  « la page porte une partition » dans la sonde (méthode de détection à mesurer — rien de tel
  n'existe : `grep` de `staff|portée` dans `common/utils/media_probe.py` vide) et le réglage du
  Reader qui la lit.
- (e) **« N'a-t-on pas déjà ce qu'il faut ? » — non, mesuré** : WAMA écrit de l'ABC depuis le MIDI
  seulement (`midi_score.midi_to_abc`, l.344 ; le compilateur de YuE2 pour sa partition) ; aucune
  lecture MusicXML (`grep -i "musicxml|\.mxl|xml2abc"` sur `wama/**/*.py,js` : des extensions et
  des descriptions, aucun code de conversion). Et c'est DÉJÀ un trou : le composer accepte un
  `.musicxml` en partition de référence (`SCORE_EXTENSIONS`, port `reference_score`), que YuE2
  refuse en le disant (`yue2_3b_backend.py:274-277` : « la conversion … → ABC n'est pas
  disponible »). La brique MusicXML → ABC servira les deux. Candidat par la route : PyPI
  `abc-xml-converter` 1.0.1 ✔ (LGPL, emballe `xml2abc`/`abc2xml` de W. Vree, API
  `convert_xml2abc`, dépendances `setuptools~=69.5.1`, `pyparsing~=3.1.1` — venv 80.10.2 / 3.2.5 →
  `constraints.no_deps`) ; publié le 2024-06-27, version de `xml2abc` emballée non dite.

## Session du 2026-11-07 : copisteria intégré par la route — une tâche, un contrat, deux briques communes, et deux essais

Suite de la veille ci-dessus, décision (a) appliquée (« tu peux dérouler », Fabien). Tout par les
mécanismes : librairie vendorisée, poids déclarés posés par l'outil de l'assistant.

| étape | geste | ce qui a été trouvé / posé |
|---|---|---|
| code | manifeste `library` vendorisé (`manifests/libraries/copisteria.json`, dépôt `kobimusic/copisteria` @ `c685f28`) → `write_back_library` (ce SEUL manifeste : d'autres instances ont des manifestes non commités au corpus) → `install_library copisteria --allow --apply` | clone au commit, importable tel quel (torch, torchvision, scipy, opencv, PIL déjà au venv) ; `PIP_PACKAGES = []` |
| tâche | `ModelTask.IMAGE_TO_SCORE` (`image-to-score`, type `music`, entrées de l'OCR `('image','document')` / `work_file`, aucun équivalent de plateforme) ; cartes `optical-music-recognition` / `omr` → cette tâche (`prospector.hf_task_to_wama`, AVANT `image-to-text` : Transcoda serait entré en OCR) | `check_model_taxonomy` : 39 tâches, toutes ancrées |
| contrat | `ScoreReadingBackend.read_score(model_id, work_file, output_dir, progress_callback) -> MusicXML` (`common/backends/score_reading_base.py`), non liant comme les deux autres tâches de partition | la mise en ABC n'est pas du ressort du moteur (patron `audio-to-midi`) |
| moteur | `CopisteriaBackend` (`common/backends/copisteria_backend.py`, `ENGINE = "copisteria"`, `VENDORED`) | la librairie cherche ses poids dans le `models/` de son dépôt : le modèle d'évidence se passe par CHEMIN, le détecteur par la table `paths.DETECTORS` (attribut du module, jamais l'environnement) ; elle appelle poppler (absent) pour un PDF → pages rendues par la brique commune ; elle écrit ses caches À CÔTÉ de la page → chaque page copiée dans un `work_dir` |
| poids | `COPISTERIA_FILES` (évidence 8,1 Mo + détecteur copista-28m 115 Mo, Hub @ `faad5609`, tailles et `sha256` lus à l'API du Hub), dossier `MODEL_PATHS['music']['copisteria']`, découverte `_discover_score_reading_models` ; ligne synchronisée SEULE (`ModelSyncService._sync_model` : la découverte complète aurait exécuté le travail en cours d'une autre instance) | **installé par l'outil de l'assistant** `install_model` (compte de Fabien, `InstallEvent` n°70, `via='assistant'`) : SUCCESS en 2 min, `verified: 2 against pinned` |
| briques | `common/utils/pdf_pages.py` (les pages d'un PDF en images, dossier fourni) — deux copies privées portées (GLM-OCR, olmOCR) ; `common/utils/musicxml_score.py` (`merge_pages`, `read_musicxml` `.mxl` compris, `musicxml_to_abc`) | **aucune** conversion MusicXML → ABC n'existait : YuE2 refusait le MusicXML que le composer accepte en partition de référence — il passe désormais par la brique (`yue2_3b_backend._score_abc`) |
| conversion | librairie `abc-xml-converter` 1.0.1 (manifeste AUTORÉ, `constraints.no_deps` : le PyPI épingle `setuptools~=69.5.1`) → `install_library … --allow --apply` (plan : une roue, aucune rétrogradation) | la roue emballe `xml2abc` **version 147** ; son emballage `convert_xml2abc` relit `sys.argv` par `optparse` (« no such option: --keepdb » sous `manage.py test`, il lirait de même un worker) et écrit son option des pédales là où le lecteur ne la lit pas → la brique appelle `vertaal`, la conversion elle-même |

**Essais MESURÉS (RTX 4090, porte commune `backend_instance_for_key` → `run_contract`)** — pages
GRAVÉES par l'abcjs vendorisé de WAMA (Chromium), pas encore de vrais scans :
- une gamme d'ut (16 noires) : **16/16** hauteurs, toutes des noires ; 35,8 s chargement compris ;
  pic 0,3 Go. La barre finale (`|]`) est lue comme une REPRISE (`<repeat direction="backward">`) ;
  le titre n'est pas lu (pas d'OCR des textes de la page, `texts=None`) — xml2abc écrit « Title ».
- la voix chantée des 23 premières mesures de #754 (lead sheet SheetSage2 : doubles croches,
  liaisons, accords écrits, changement d'armure), 6 systèmes : **144/145** hauteurs alignées sur la
  source (passée en MusicXML par `abc2xml`), une note manquée (si4), aucune fausse ; 44 s ; pic
  **0,68 Go** → `vram_gb` 1,0 au catalogue.
⏳ **Reste la mesure qui compte** : 3 à 4 VRAIES partitions scannées (Fabien). Puis le Reader :
process « lire la partition » alternatif à « lire » (`needs` sur la tâche), proposition par le
fichier (`Param.default_from` + propriété de sonde « porte une partition », à écrire et mesurer),
page d'édition par nature (partition, texte), formats de téléchargement, outils de l'assistant.
✅ **Le Reader, le 2026-11-08** (« on fait déjà l'intégration au reader ? », Fabien) — rien de neuf
qu'une brique de mesure, tout par les patrons en service : la case `read_as_score` PROPOSÉE par le
fichier (`default_from`, propriété `has_staves`, `common/utils/score_page.py` ; patron de
l'OCR des scans de l'anonymizer), le process OPTIONNEL `read_score` et son modèle `score_model`
(patron de `parts_model` du composer — `model_for_task` / `task_installed` passés dans la brique
commune du tirage pour ce second consommateur), ALTERNATIF à la lecture du texte (`reads_text`,
patron de `plan` / `extract_score`) ; sorties `score_file` (ABC) et `score_musicxml` ; formats
`abc` / `musicxml` au ⬇ ; pages `reader.score` et `reader.text` (`ROUTE §F3b`) ; statut de
l'assistant. Plutôt qu'un sélecteur groupé par tâche (patron du composer, « pas de switch de
type »), une CASE : c'est le switch que Fabien demandait, et le modèle du process reste celui de
SA tâche. ⏳ Toujours : la mesure sur vrais scans.

**Sources** : pypi.org/pypi/homr/json ✔ · github.com/liebharc/homr (modules `main`,
`segmentation.config`, `transformer.configs`, branche `main`) ✔ · huggingface.co/kobimusic/copisteria (API +
README) ✔ · huggingface.co/btrkeks/transcoda-59M-zeroshot-v1 (API + README) ✔ ·
api.github.com/repos/Audiveris/audiveris/releases/latest ✔ ·
raw.githubusercontent.com/cuthbertLab/music21/master/music21/converter/subConverters.py ✔ ·
huggingface.co/blog/llama32 ✔ · ⚠ (sous-agent, non relus) : pypi.org/pypi/oemer/json,
github.com/BreezeWhite/oemer, github.com/antoniorv6/SMT, huggingface.co/guangyangmusic/legato,
arxiv.org/html/2506.19065, pypi.org/pypi/verovio/json, pypi.org/pypi/music21/10.5.2/json,
pypi.org/pypi/abc-xml-converter/json, wim.vree.org/svgParse/xml2abc.html,
huggingface.co/clquwu/Clarity-OMR, arxiv.org/abs/2605.18436.

## Session du 2026-11-08 : ACE-Step, du manifeste validé au backend — ce que la route ne disait pas

Le manifeste d'ACE-Step 1.5 validé par Fabien, l'intégration a continué PAR L'ASSISTANT ; chaque
défaut vu s'est comblé dans la route, aucun dans la proposition.

- **« Disponible » au model manager, grisé au Composer.** L'inspecteur lisait `is_available` (les
  choix d'app), jamais l'exécutabilité. `api_models_db` sert le verdict des selects
  (`backend_missing`, rabattu à la lecture) et l'inspecteur dit « backend absent », sa raison au
  survol. Garde : `tests_completeness.TheCatalogueSaysWhatTheSelectsSayTest`.
- **L'étape suivante voyage avec la donnée** (`plan_model_integration`, la seule qui la dise) :
  fin d'une tâche de rôle, son état, la lecture de sa sortie (`dev_tools.integration_step`) et la
  réponse de « Valider » (`views._integration_next_step`, dite au toast). Un backend proposé que
  les contrôles refusent n'est plus annoncé « à valider » : la route renvoie au rôle
  (`backend_proposals.refusals`, que `apply` lit aussi).
- **Le rôle `backend` sur un moteur vendorisé** : voir la ligne « backend » de la table d'ACE-Step
  (§Session du 2026-11-05) — doc d'inférence du clone, fonctions qui téléchargent, contrôle, reprise.
- **Le rôle `model` ne propose plus ce qu'il ne possède pas** : `resources` (la découverte les
  mesure) et la description courte (`model_descriptions`, depuis la fiche) sont retirées de sa
  proposition (`role_utils.enforce_owned_elsewhere`), et les modalités suivent la tâche
  (`enforce_modality_facts`, `TASK_DEFAULT_INPUTS`) — trois divergences de bruit par proposition.
  ⚠ Décision ouverte pour Fabien : l'enveloppe des manifestes déclare les chaînes lisibles en
  ANGLAIS (`manifests/envelope.py:8`, pivot i18n) ; le catalogue écrit ses descriptions en
  FRANÇAIS (`model_descriptions`, 63 au corpus).
  ✅ *Elle n'était pas ouverte (revérification du 2026-11-08) : tranchée le 2026-08-30 — « l'anglais
  est la langue de WAMA […] le français n'en est qu'une traduction » (`ROADMAP §10.A`,
  `WAMA_MANIFEST_SPEC §1`). La consigne de `model_descriptions.PROMPT` fait désormais écrire en
  anglais (garde `tests_model_descriptions.SummarizeTest`). Mesuré au corpus : 188 descriptions
  longues et 176 courtes en français sur 636 manifestes `model` — 63 écrites par ce résumé, 69
  DÉCLARÉES en français dans le code (`model_config` des apps, `common`, `model_manager`), 56
  textes de remplissage de la synchro (« Snapshot HuggingFace installé… », « … — modèle distant ») ;
  ⏳ les réécrire en anglais, à leur source.*
  ✅ *Réécrites le 2026-11-09 (accord de Fabien), chacune à sa source : les 63 résumés refaits
  (`describe_models --keys … --apply`, 63/63) ; les 70 textes DÉCLARÉS traduits dans le code
  (`model_config` des apps, moteurs de transcription, `model_registry`, `external_sources` —
  descriptions longues ET courtes, MuseTalk compris, que le relevé ne voyait pas) ; les gabarits de
  remplissage en anglais (`cloud_models.model_info_for`, balayages générique et GitHub). Les 74
  lignes distantes et le snapshot qui portaient l'ANCIEN remplissage ne le recevaient pas : écrites
  avant la marque du 29/10, elles passaient pour de vraies descriptions — décrites par la commande
  (73/74). Corpus régénéré : 189 manifestes, 188 descriptions. Restent : `openrouter:liquid/lfm-2.5-2.6b`
  (aucune clé ne l'ouvre plus, fiche sans résumé exploitable — marqué remplissage, il prendra le
  gabarit anglais si une clé l'ouvre de nouveau) ; Phonon n'est qu'un faux positif du relevé (les
  prénoms accentués de ses voix). Les noms d'affichage (« Whisper tiny (langue parlée) »…) ne
  faisaient pas partie des 188 : ⏳ à décider. Garde-fou de la synchro : la garde des pertes
  compare la provenance d'une description d'un bloc (`manifests/losses.WHOLE_FACTS`) — ses 68
  adresses remplacées n'étaient pas des pertes.*
  ⚠ *Revérification du même soir, sur la BASE relancée et non plus sur le corpus : **182** lignes
  encore en français, dont **179 propositions** — le relevé ne lisait que `manifests/models/`, où
  une proposition n'entre pas. Leurs textes d'attente venaient de DOUZE gabarits de la prospection,
  désormais en anglais — huit vus à la relecture (`prospector` : bibliothèque HF, classement,
  recherche ciblée, recommandation ; `prospect_ollama` : successeur, republication, mise à jour,
  bibliothèque), quatre trouvés par la garde seulement (`prospector` : rôle scout, successeur
  désigné par l'auteur, poids Ultralytics demandés par leur nom, modèle Ollama demandé par son nom) ; garde
  `tests_model_descriptions.ProspectionWritesItsStandInsInEnglishTest` (lecture AST de tout texte
  passé à `description=`, gabarit futur compris). Une proposition se réécrit à la prochaine passe
  qui la revoit ; celles sorties de la tendance gardent l'ancien texte : ⏳ à décider (réécriture
  en un geste, ou attendre). `reader:olmocr` est un reste en base d'un modèle RETIRÉ
  (`reader/utils/model_config.py:30`) : aucun code ne l'écrit plus.*
  ⚠ *Les workers relancés seulement font tenir la base : tant qu'ils tournent avec l'ancien code,
  chaque réconciliation qu'ils exécutent (au démarrage de tout processus Django, `apps.py`)
  réécrit les anciens textes en base — le corpus versionné, lui, est juste.*
  ✅ *Décidé et fait le 2026-11-10 (Fabien : « réécris-les en un geste, et traduis aussi les noms
  d'affichage »). Les **179** propositions réécrites en base, chacune depuis ses propres chiffres
  par le gabarit anglais d'aujourd'hui (sans LLM ni réseau ; essai à blanc 179/179, puis 179
  écrites) : bibliothèque HF 103, recherche ciblée 25, Ollama 31, classement 18, republication 2.
  L'essai à blanc a trouvé deux gabarits « anglais » qui restaient français par la DONNÉE qu'ils
  insèrent : le libellé du rôle Ollama (`prospect_ollama.ROLES[*]['label']`, ex-`libelle`,
  « LLM généraliste… ») et le nom du classement Linagora (`benchmark_sync.SOURCES`, avec les deux
  autres libellés français du même tuple). Les deux sont traduits, et une garde les tient :
  `ProspectionWritesItsStandInsInEnglishTest.test_the_labels_a_template_interpolates_are_english_too`
  — sa contre-épreuve l'a trouvée AVEUGLE à « Traduction (translator) » (ni accent ni mot-outil) :
  elle lit aussi le détecteur des identifiants (`check_identifier_language.is_french`), dont la
  liste noire gagne `traduction` (aucun identifiant ne le portait, budgets inchangés).
  Les noms d'affichage français (11) sont traduits à leur source (`anonymizer/utils/model_config.py`
  ×3, `model_registry` ×7, `external_sources` : l'abonnement Claude Code ; et le `display_name` du
  moteur `whisper_language`). Les libellés de l'enum des tâches (`models.Task`) restent : c'est le
  vocabulaire de l'interface (`ROADMAP §10.A`). ⏳ Les noms en base et le corpus suivent la relance
  des workers (la réconciliation de l'ancien code les réécrit, vu le jour même : synchro `9506`
  par-dessus la mienne). Restent en français : `openrouter:liquid/lfm-2.5-2.6b` (cf. plus haut) et
  `reader:olmocr`, ligne d'un modèle retiré.*
  ✅ *Après la relance du 2026-11-10 (Fabien) : les onze noms sont en base et au corpus (dix
  manifestes dont seul le nom change, plus GLiNER2). `claude_code:default` gardait son ancien nom :
  une ligne d'abonnement se réécrit quand sa liste DÉCLARÉE change (`refresh_key`, nocturne
  `refresh_all_keys`) — rafraîchie par ce geste. La ligne `reader:olmocr` est RETIRÉE (Fabien :
  « doit être retirée, déjà remplacée par la v2 » ; `REMOVAL_LEDGER R234`). Le remplissage de LFM
  réécrit au gabarit anglais d'aujourd'hui. La garde du CORPUS est posée
  (`tests_model_descriptions.TheCorpusSpeaksEnglishTest` : noms et descriptions que WAMA écrit —
  le nom et la description d'un fournisseur sont ses mots, lus seulement quand WAMA les a écrits) ;
  elle a trouvé quatre descriptions courtes du transcriber restées françaises
  (`transcriber/utils/model_config.py` : Canary, Parakeet, Qwen3-ASR ×2 — ni accent ni mot-outil),
  traduites à leur source. Sa contre-épreuve l'a trouvée aveugle à « EgoBlur plaques » puis à
  « (alignement) » : la liste noire des identifiants gagne cinq radicaux (`multilingue`,
  `alignement`, `rapide`, `francais`, `defaut`), budgets recalés dans le même geste (affûtage :
  code 2523 → 2556, classes 132 → 138, noms de tests 1286 → 1317) ; `plaque`, `visage` et
  `diarisation` (graphie britannique) restent dehors, anglais aussi.*
- **Le rôle d'une anatomie posée mécaniquement reste le nom que le code lit**
  (`Qwen3-Embedding-0.6B`, pas `text_encoder`) : essayé et ABANDONNÉ — le code lie ce fichier à
  `text_encoder_path` ET `text_path`, et `silence_latent.pt` à trois variables ; choisir entre
  elles serait une heuristique. Le nom que le code emploie pour TROUVER le fichier est le fait.
- **Sorties de rôle lisibles depuis Windows** : `write_output` nomme une clé comme le corpus
  (`:` → `__`, `/` → `~`, `manifest_export._nom_fichier`) ; les 41 anciennes gardent leur nom
  (les propositions les citent).
- **Hors du domaine, consignés à leur domicile** : un objet écrit en texte JSON par le modèle se
  décode à la porte des outils, et la signature d'un outil résout ses annotations (le schéma MCP
  de `dev_run_role` n'annonçait aucun type pour `args`) — `tool_api.decode_structured_args`,
  `_tool_signature` ; une date du calendrier n'est plus un numéro de téléphone pour la porte de
  confidentialité (`privacy/engine._is_calendar_date`).

## Session du 2026-11-09 : la page entière à l'assistant — et trois boutons qui échouaient en silence

Fabien : *« si les API existent, l'assistant doit pouvoir les utiliser »* — les 46 routes de la page
qui restaient sans outil (mémoire et carte, disque, nettoyeur, surveillance, sauvegardes, catalogue,
évaluations, propositions) en ont un.

- **Dix-neuf outils, chacun POSTE la vue du bouton** (`tool_api._model_manager_view`, corps JSON
  par `_call_view(json_body=True)`) : lectures `get_memory_state`, `get_disk_space`,
  `get_model_catalog_state`, `get_backup_state`, `get_model_evaluation_progress`,
  `list_model_proposals`, `list_model_choices` ; gestes `free_memory`, `free_gpu_for_item`,
  `control_memory_cleaner`, `control_model_watcher`, `start_backup`, `sync_model_catalog`,
  `assess_proposed_models`, `sync_model_benchmarks`, `reject_proposed_model`, `uninstall_model`,
  `set_model_task_limit` *(retiré le 2026-12-23, R315 : la durée max se calcule, page « Seuils et limites »)*, `decide_model_proposal` *(retiré le 2026-12-04, R284 : `decide_pending`, qui dit le refus avant l'accord comme lui)*. La garde de gestion des registres passe AVANT la
  vue (`user_passes_test` redirige, ce que `_verdict` lirait comme un succès) ; un geste que la page
  fait confirmer exige `confirm=true` ; valider ou rejeter une proposition reste une décision
  d'ADMINISTRATEUR, dite avant de demander l'accord (décision de Fabien : « validation avec
  confirmation admin »). Budget des routes sans outil : 208 → 162. Gardes :
  `tests_tool_api_coverage.ModelManagerToolsReachTheirViewTest` (chaque appel atteint SA vue, avec la
  méthode qu'elle accepte), `ModelManagerToolsOnTheRealViewsTest`.
- **« Backup selected » échouait toujours** : la page envoie la CLÉ du modèle en `source_path`, la vue
  la prenait pour un chemin — le défaut que `resolve_weight_file` a soldé pour « Convertir » le
  2026-08-31. Corps sorti vers `remote_backup.backup_model` (clé → son poids-FICHIER déclaré, sinon
  le dossier de ses poids par `weights_dir_of`), lu par la vue et par `start_backup`. *Corrigé à la
  revérification du même soir : le dossier DÉCLARÉ était pris tel quel, or une racine de famille porte
  d'autres modèles (`speech/qwen_asr`, les deux tailles) — la règle que `weights_dir_of` tient pour la
  désinstallation ; garde `test_a_declared_family_root_is_never_backed_up_whole`.*
- **« Clean Idle », « Aggressive » et « Clear GPU » ne déchargeaient rien depuis gunicorn** : le
  canal des tenants (`unload_resident`, 03/11) ne servait qu'à « Décharger ». Les gestes HUMAINS le
  prennent (`everywhere=True`), les appelants automatiques restent dans leur process (B1). Garde :
  `tests_backup_and_cleanup_gestures`.
- **Ce que le modèle lit d'un outil était coupé** : la première LIGNE de la docstring, repliée à 100
  colonnes — 44 outils sur 144, ici comme au serveur MCP. Désormais le premier paragraphe
  (`tool_api._doc_summary`), garde `EveryToolDescriptionIsAWholeSentenceTest`.
- **ACE-Step, rôle `backend` relancé deux fois** : Albert injoignable les deux fois. Le premier
  relais a tiré `ilaas:qwen-3.6-35b-instruct` — deux défauts du tirage de développement du 08/11,
  corrigés (`WAMA_QUALITE.md`, remarque du 2026-11-09) ; le second a bien tiré `ilaas:gemma-4-31b`.
  Les deux propositions butent sur le MÊME contrôle : le code appelle `initialize_service`, qui
  télécharge lui-même — deux modèles, un seul obstacle : c'est la matière que le rôle reçoit du
  moteur vendorisé qui ne dit pas quels chargeurs appeler sur les chemins installés. ⏳ Les deux
  propositions attendent la décision de Fabien (rejeter) ; la suite est sur la matière du rôle.
  ✅ *Rejetées par Fabien le 2026-11-10.* Lu le même jour, ce qui manque au rôle (mesuré, rien
  d'écrit) : (1) le refus nomme l'entrée qui télécharge, pas les chargeurs à appeler à sa place —
  `initialize_service` (`acestep/core/generation/handler/init_service_orchestrator.py:48`) ne
  télécharge que par `_ensure_models_present` et écrit dans le dossier des poids par
  `_sync_model_code_if_needed` ; ses chargeurs `_load_main_model_from_checkpoint`,
  `_load_vae_model`, `_load_text_encoder_and_tokenizer` n'atteignent aucun téléchargement
  (`download_calls.functions_reaching_download` ne les liste pas, `LLMHandler.initialize` non
  plus). Le refus de `check_source` (l.276-279) et la matière de `run_backend.vendor_material`
  pourraient les nommer, lus par AST (les appels de l'entrée moins ceux qui mènent au
  téléchargement) ; (2) **aucun essai réel pour un backend de musique** : `backend_proposals.SMOKES`
  n'a pas d'entrée `MusicGenerationBackend`, une proposition qui passerait les contrôles serait
  validée sans preuve qu'elle génère. ⏳ Décision de Fabien : combler (1) et (2) puis relancer le
  rôle sur un modèle plus fort, ou écrire le backend hors du rôle.
  ✅ *Décidé le 2026-11-10 (Fabien : « il faut réussir à construire le backend d'ACE-Step par la
  route de WAMA »). Comblé DANS la route, passage après passage — chaque passage du rôle a
  montré le manque suivant, aucun ne s'est corrigé dans le module proposé :*
  1. *le refus nomme ce qu'il faut appeler À LA PLACE de l'entrée qui télécharge
     (`backend_proposals.replacing_loaders`, sur `download_calls.entry_loaders`) : ses chargeurs
     qui ne téléchargent ni n'ÉCRIVENT — la lecture gagne les écritures de fichier
     (`is_write_site`, `functions_reaching_write` : `_sync_model_code_if_needed` réécrit le code du
     modèle dans le dossier des poids), suivies par les seuls appels qui se RÉSOLVENT vers le clone
     (par le nom seul, `torch.load` menait à une fonction `load` du clone et 307 fonctions
     « écrivaient ») —, avec la CLASSE de chacun et la classe à instancier en suivant l'héritage
     (`AceStepHandler` ← `InitServiceMixin` ← `InitServiceOrchestratorMixin`) ; la matière du rôle
     y joint leur code (`run_backend.entry_loaders_material`). Effet mesuré : 5 refus → 0 à la
     reprise, à chaque passage ;*
  2. *un ESSAI RÉEL pour la musique (`backend_proposals._smoke_music`) : 10 s d'instrumental sur CPU,
     le fichier à `output_path` et ce chemin rendu, lisible, d'une durée plausible, non
     silencieux, et une progression conforme au rappel du composer (un argument, un pourcentage) ;
     le morceau est gardé (`outputs/backend_smoke_<module>.wav`) pour être écouté ;*
  3. *une reprise sur le verdict de l'essai, comme sur celui des contrôles (passage 1 : rappel de
     progression à un argument, le moteur en passe deux) ;*
  4. *ce que `component_paths` rend SUR LA MACHINE, rôle par rôle, et l'expression qui remonte à la
     racine des poids (`run_backend.components_material` — passage 2 : `…/vae/vae`) ;*
  5. *les paramètres que le contrat interdit d'ignorer, DÉCLARÉS par lui
     (`MusicGenerationBackend.MUST_READ` : mélodie, partition), refusés par le contrôle s'ils ne
     sont jamais lus — le passage 4 générait (10,0 s, 48 kHz, niveau 0,128, 305 s sur CPU) en les
     ignorant tous deux et en passant au moteur le rappel du composer, que l'essai sans rappel ne
     voyait pas.*
  *Albert a été injoignable à chaque passage (relais commun vers `ilaas:gemma-4-31b`, le modèle des
  passages 2 à 5) ; au passage 5, ILaaS a coupé la reprise, au passage 6 ILaaS et Albert étaient
  injoignables dès le premier appel (aucune proposition). Les propositions des passages 1 à 5
  restent dans la file : les rejeter est le geste de Fabien — aucune ne passe les points 2 et 5
  (écrits après elles). ⏳ Relancer le rôle quand un fournisseur souverain répond
  (`dev_run_role(role="backend", args={"catalog": "huggingface:ACE-Step/Ace-Step1.5"})`) ; le
  modèle local de niveau développement (`ollama:qwen3.8`) occuperait la carte — décision de
  Fabien.*
  ✅ *Le soir même (Fabien a rejeté les propositions 1 à 5 ; « les tests locaux doivent passer »,
  « on ne réinvente rien ») — six manques de plus, chacun trouvé par un passage, comblé dans la
  route :*
  6. *l'essai musical ENREGISTRE la forme d'appel du moteur sur le rappel du composer et la nomme
     (`progress(0.51, desc=…)`), même quand le moteur avale l'erreur ; la progression se juge avant
     le 100 final (un module envoyait `int(0.51)` = 0 tout du long) ;*
  7. *le contrat commun servi au rôle porte TOUJOURS ses méthodes abstraites (`run_backend.base_excerpt`)
     — elles commencent au 22 293ᵉ caractère de `BaseModelBackend`, l'extrait s'arrêtait à 7 000 :
     trois modules ont écrit `load(...) -> None` ; l'essai dit ce que `load()` a rendu
     (`_load_refusal`, une fonction pour les onze essais) ;*
  8. *chaque chargeur a sa PART du budget de la matière (code entier, sinon signature, docstring et
     emplois de ses paramètres) — au profil compact, `_load_vae_model` n'était plus servi ;*
  9. *le profil compact (`--compact`, ~60 000 caractères au lieu de ~90 000) ;*
  10. *le délai et la fenêtre de l'appel, deux règles de WAMA, en options communes à tous les rôles
      (`--llm-timeout`, `--num-ctx`) ;*
  11. *la sonde de la limite d'entrée d'un fournisseur (`llm_gateway_check --input-sizes`).*
  *Résultats : `ilaas:qwen-3.8-27b`, matière COMPLÈTE — contrôles OK du premier coup, essai réel OK
  après une reprise (10 s, 48 kHz, 196 s sur CPU) ; relu : il passe tout, mais sa progression restait
  à 0 jusqu'à 100 (vu à la relecture, d'où le point 6) et un `tempfile.mkdtemp` n'est jamais effacé.
  `ollama:qwen3.8`, matière compacte, carte libérée : requête servie (1 h 17), essai ❌ sur
  `load() -> None` (d'où le point 7). Limites mesurées, local et distant : `WAMA_LLM.md` §« 2026-11-10 —
  LIMITES D'USAGE d'un rôle ». ⏳ Un passage du rôle sur la route complète (points 1 à 11), puis la
  relecture du module qui réussit, puis la validation de Fabien.*
  ✅ *Proposition ACCEPTABLE le 2026-11-10 à 22:04 (`outputs/backend_huggingface__ACE-Step~Ace-Step1.5_2026-11-10_22-04.json`)
  — `ollama:qwen3.8` en LOCAL, matière complète, fenêtre 65 536, carte libérée : contrôles OK du
  premier coup, essai ❌ (`torchaudio` → `libtorchcodec` cassé dans le venv), reprise ✅ (10,0 s, 48 kHz,
  niveau 0,106, 145 s sur CPU ; morceau à écouter : `outputs/backend_smoke_ace_step1_5_backend.wav`).
  Point 12, comblé juste avant : l'essai nomme TOUTES les formes d'appel de progression du moteur
  (ACE-Step en a deux — `(0.1, 'Phase 1…')` et `desc=`), le passage précédent n'en connaissait
  qu'une. Relu : chargeurs du moteur sur les chemins installés, `load -> True`, adaptateur des deux
  formes de progression, aucun dossier temporaire (`save_dir=None`, WAV écrit par `wave`), partition
  refusée, mélodie en audio de référence, plafond de VRAM rendu. ⚠ Un écart mineur : le tirage est lu
  dans le dictionnaire au lieu des aides communes (`sampling_temperature/_seed/_top_p`, `base.py`) —
  la graine n'est pas posée sur les générateurs (`seed_generators`) ; à corriger après validation.
  Les six propositions précédentes du soir : à rejeter (aucune ne passe l'essai d'aujourd'hui).
  ✅ *(relevé du 2026-12-26 : validé et écrit le 10/11 (`bdb487518`, `ace_step1_5_backend.py`).)*
  Validation de Fabien (« Valider » écrit le module ; relancer les workers pour que le composer
  l'emploie).*
- **Deux jumeaux laissés par la session (revérification du 2026-11-10)** : ⏳ `dev_docs.module_api`
  (l.80) résume une fonction par la première LIGNE de sa docstring, le défaut que
  `tool_api._doc_summary` a soldé pour les outils — corriger régénère presque tout
  `docs/dev/briques.md`, co-édité par d'autres sessions ; ⏳ le repli `AUDIO_ENGINE_HELP`
  (`enhancer/params.py:51`) recopie les descriptions des deux moteurs audio que le catalogue porte.
  Et un troisième, d'avant la session : les libellés de `benchmark_sync.SOURCES` recopient
  l'`attribution` de la source déclarée dans `external_sources` (MTEB mot pour mot) — deux
  domiciles pour un nom.

## Session du 2026-11-08 — Lire une partition en MIDI, garder ce que dit le MIDI, vers des pistes séparées (veille, demande de Fabien)

> Question de Fabien (une instance sœur prépare l'envoi des partitions scannées du reader vers le
> composer) : *« récupère-t-on bien toutes les informations MIDI nécessaires depuis un fichier midi
> ou une partition multi-instrument (pistes d'instruments et tempo principalement — en option les
> nuances) ? […] si l'on part d'une partition sans l'audio, il faudrait pouvoir sélectionner dans le
> player une version de lecture midi […] avec la meilleure restitution possible. A voir plus tard
> pour intégrer des instruments virtuels de meilleure qualité. […] A terme, un modèle générant chaque
> piste individuellement et un audio splitter, comme dans Suno. »*

### Mesuré dans le code (avant ce jour)

| information MIDI | lecture commune `midi_score.read_midi` | notation `midi_to_abc` | moteur YuE2 (`_midi_events`) |
|---|---|---|---|
| pistes × canaux, noms, batterie (canal 10) | ✅ | ✅ une voix par piste | réduit à la ligne CHANTÉE — voulu : YuE2 suit une mélodie |
| carte des tempos | ✅ | ❌ le 1ᵉʳ seulement | le 1ᵉʳ |
| mesure, tonalité | la 1ʳᵉ | 1ʳᵉ mesure ; `K:C` toujours (altérations écrites) | la 1ʳᵉ |
| instrument (program change GM) | ❌ | ❌ (abcjs jouait tout au piano) | — |
| vélocités (nuances) | ❌ | ❌ | — |
| contrôleurs (pédale CC64, expression), paroles MIDI | ❌ | ❌ | — |

✅ **Livré le jour même** (`midi_score`) : `MidiPart.program` (1ᵉʳ `program_change` du canal) et
`MidiPart.velocities` (alignées sur `notes`) ; l'ABC porte par voix son instrument
(`%%MIDI program N`, la batterie `%%MIDI channel 10`), les NUANCES quand elles changent (`!p!`…`!ff!`,
moyenne des vélocités de la mesure, `dynamic_of`) et les CHANGEMENTS de tempo à leur mesure
(`[Q:1/4=…]`, sur la grille du MIDI) — abcjs les grave ET les joue (source
`abc_midi_sequencer.js` : `%%MIDI program/channel/drum…`, `!pppp!`…`!ffff!` → vélocités). Garde :
`tests_midi_score.WhatTheMidiSaysIsKeptTest` (contre-épreuve : lecture de l'instrument neutralisée →
rouge). ⏳ Restent perdus : pédale et contrôleurs, paroles MIDI, changements de mesure et de
tonalité en cours de morceau (l'ABC standard n'exprime ni la vélocité note à note ni la pédale).
⭐ Recommandation de la veille, retenue comme règle : **le `.mid` reste la source de vérité de la
lecture** (lu et écrit par `mido`, sans perte au niveau message) ; l'ABC et le MusicXML sont des VUES
pour la gravure.

🔴 **Défaut relevé** (aucune card n'est concernée en base, mesuré) : la page « Éditer la partition »
du composer lit la partition FOURNIE (`reference_score`, ABC / MIDI / MusicXML acceptés) comme du
TEXTE brut (`surface_views._text`) — un `.mid` s'y afficherait en binaire, un MusicXML en XML, et
« Enregistrer » récrirait le fichier en texte (`_write_text`). ✅ Soldé le 2026-11-10 : voir la vue
ABC plus bas.

### La lecture MIDI dans le lecteur, sans générer d'audio — l'état de l'art (veille web)

- **Dans le navigateur** :
  - abcjs (vendorisé) a son synthétiseur (`CreateSynth`, déjà employé pour l'export MIDI) mais tire
    ses banques MIDI.js de `paulrosen.github.io` (externe : WAMA sert ses ressources en local) —
    FluidR3_GM (CC-BY 3.0, banque d'origine 148 Mo) ou MusyngKite (CC-BY-SA 3.0, ~1 Go, meilleure),
    hauteurs 27 à 87 seulement ;
  - **SpessaSynth** (Apache-2.0, v4.4.0 ; npm `spessasynth_lib` 4.0.19) : SF2 / SF3 / DLS, effets
    GS/XG, paroles, export WAV, livré avec GeneralUser GS — le meilleur rendu côté client trouvé, et
    il lit le MIDI qu'abcjs produit ;
  - js-synthesizer (FluidSynth en WASM, BSD-3 + LGPL-2.1) ; html-midi-player (BSD-2, peu actif
    depuis 2024) ; WebAudioFont (GPL-3, échantillons de licence floue — à écarter).
- **Côté serveur** (export WAV/MP3) : FluidSynth (LGPL-2.1, binaire SYSTÈME — hors PyPI, donc une
  décision d'installation) + pyfluidsynth 1.4.0 ; sfizz (BSD-2) **archivé le 2026-06-21**.
- **Banques** : GeneralUser GS 2.0 (licence maison permissive) ; MuseScore_General (MIT, sur
  FluidR3) ; Salamander Grand Piano SFZ (CC-BY 3.0) ; VSCO-2 Community Edition (CC0, SFZ/WAV).
- **Synthèse neuronale MIDI → audio** : rien de mûr, ouvert et multi-instrument en 2026 — MIDI-DDSP
  archivé (2024) ; Magenta RealTime 2 (Apache-2.0 / CC-BY 4.0) est un générateur guidé par le MIDI,
  pas un rendu fidèle ; P-MUSE, MIDI-VALLE, MIAO sans poids utilisables.
- ✅ *(relevé du 2026-12-26 : tranché le 08/11 (SpessaSynth et FluidSynth).)* **À trancher par Fabien** —
  (a) le moteur du lecteur : abcjs + une banque MIDI.js vendorisée
  (le plus simple, déjà là) ou SpessaSynth + GeneralUser GS / MuseScore_General en SF3 (le meilleur
  rendu) ; (b) la banque et sa licence (taille servie) ; (c) un export audio serveur (FluidSynth) ou
  non. La forme visée, universelle : une version « MIDI » de plus dans le TRANSPORT commun
  (`media_transport`, à côté des versions entrée / sortie), rendue depuis la partition affichée —
  le WAV produit dans la page (`synth.download()` d'abcjs, ou l'export de SpessaSynth) devient une
  source comme une autre, calée sur le même axe. Les banques s'installent par la ROUTE (fichiers
  déclarés, origine épinglée) ; SpessaSynth se vendorise à côté d'abcjs.
- ⏳ **Plus tard, « instruments virtuels de meilleure qualité »** : banques SFZ (Salamander, VSCO-2)
  par un moteur SFZ maintenu (sfizz étant archivé, à rechercher), puis un rendu neuronal quand des
  poids ouverts existeront.

### Vers des pistes séparées, « comme Suno » (intentions, rien de lancé)

- **Séparer un audio en pistes** (« audio splitter ») — utilisable dès maintenant sur 24 Go :
  `audio-separator[gpu]` (MIT, ~0.44–0.47) qui fait tourner MDX / VR / Demucs / RoFormer ; meilleurs
  modèles relevés (dépôt ZFTurbo, MIT ; licence par modèle NON donnée) : SCNet XL IHF 10,08 dB et
  BS-RoFormer 9,65 dB de SDR sur MUSDB18-HQ (4 pistes), BS-RoFormer SW en 6 pistes (guitare, piano,
  basse, batterie, voix, autre — chiffres MVSEP à confirmer), DrumSep (batterie en sous-pistes) ;
  Demucs v4 (`htdemucs`, 9,00 dB ; `htdemucs_6s`, piano faible) est déjà dans `venv_linux` (poids
  non téléchargés) mais l'auteur dit ses poids « usage recherche ». Chaîne visée : un process de
  séparation, puis la transcription PAR PISTE (l'architecture 3 de la veille du 2026-10-16).
- **Générer chaque piste** : ACE-Step 1.5 (MIT) — variantes `-base` / `-xl-base` : Extract, *Lego*
  (ajouter une piste d'instrument à un morceau), Complete ; XL ≥ 20 Go sans déchargement, tient sur
  la 4090. ⚠ Une instance sœur intègre ACE-Step le même jour : à rapprocher. Voie SYMBOLIQUE,
  cohérente avec la lecture MIDI : générer un MIDI multipiste (Anticipatory Music Transformer,
  poids Apache-2.0, accompagne une mélodie ; text2midi, Apache-2.0) puis le faire jouer par la
  banque de sons. Non vérifiés : pistes séparées de YuE, MusicGen-Stem (poids annoncés), Stemphonic.
- Sources principales : le synthétiseur et le séquenceur MIDI d'abcjs (dépôt paulrosen/abcjs,
  fichiers create-synth et abc_midi_sequencer) ; github.com/gleitz/midi-js-soundfonts ; github.com/spessasus/SpessaSynth ;
  github.com/FluidSynth/fluidsynth ; github.com/sfztools/sfizz ; mido.readthedocs.io ;
  manpages.debian.org (midi2abc) ; github.com/ACE-Step/ACE-Step-1.5 ;
  github.com/ZFTurbo/Music-Source-Separation-Training (docs/pretrained_models.md) ;
  github.com/nomadkaraoke/python-audio-separator ; github.com/facebookresearch/demucs ;
  huggingface.co/stanford-crfm/music-small-ar-800k ; huggingface.co/google/magenta-realtime-2. Les
  points marqués « à confirmer » ou « non vérifiés » n'ont pas pu l'être.

### Pistes séparées : veille, décisions, livraison (2026-11-12)

Demande de Fabien : *« dans le Composer, après avoir ajouté un audio qui devient une card unitaire,
pouvoir découper l'audio en stems et que ça devienne un lot contenant les stems séparés — pour
déchiffrer la partition d'un élément séparé »*, avec quatre pistes proposées (open-unmix,
spleeter, album-splitter, un article sur Spleeter).

**Relu (2026-11-12)** :
- **Spleeter** (Deezer) : TensorFlow, ~6 dB de SDR, plus suivi — incompatible avec le venv torch /
  py3.12. ❌
- **Open-Unmix** : déjà dans `venv_linux` (1.3.0, par demucs) mais ~5-6 dB, quatre pistes. ❌ dépassé.
- **album-splitter** : découpe un ALBUM en morceaux d'après une liste de minutages — pas une
  séparation de sources (ffmpeg le ferait). ❌ hors sujet.
- **Demucs v4** (`htdemucs_6s` six pistes, `htdemucs_ft` quatre pistes affinées ~9,2 dB) : DÉJÀ
  dans `venv_linux` (4.0.1, par audiocraft) ; licence MIT (le README ne nomme aucune licence à
  part pour les poids — la note « usage recherche » du 2026-11-08 ci-dessus n'a pas été retrouvée
  à la source) ; dépôt plus maintenu (l'auteur pointe un fork `adefossez/demucs`).
- **BS-RoFormer SW** (six pistes, le meilleur relevé) : code `audio-separator` 0.48 (MIT) qui
  épingle `rotary-embedding-torch<0.7` (venv 0.9.1), `beartype<0.19`, `samplerate==0.1.0`,
  `onnx-weekly` → installation sans dépendances seulement, et la librairie TÉLÉCHARGE ses poids
  elle-même (à neutraliser) ; licence des poids NON TRANCHÉE (CC-BY-NC-SA selon `Ryan5453/unblend`,
  MIT selon une conversion GGUF ; le compte d'origine `jarredou` supprimé, miroir
  `enerjazzer/BS-ROFO-SW-Fixed`).

**Décisions de Fabien (2026-11-12)** : (a) **Demucs d'abord** — `htdemucs_6s` + `htdemucs_ft`, sans
librairie neuve ; BS-RoFormer SW au même contrat quand la licence de ses poids sera éclaircie ;
(b) **la card DEVIENT le lot** : le mélange reste en tête, une card par piste le rejoint, chacune
avec ses réglages.

✅ **Livré** :
- tâche `audio-source-separation` (`ModelTask`, tags de carte lus par `hf_task_to_wama`), contrat
  LIANT `SourceSeparationBackend.separate_sources(...) -> {piste: chemin}`
  (`common/backends/source_separation_base.py`, vocabulaire des pistes `STEM_LABELS`) ;
- `DemucsBackend` (`common/backends/demucs_backend.py`) : poids DÉCLARÉS (`DEMUCS_FILES`, cinq
  `.th` mesurés — taille et sha256, préfixe égal au nom), source `demucs` au registre (serveur de
  Meta, famille « poids », patron d'EnCodec), dossier `MODEL_PATHS['music']['demucs']` ; chargés
  depuis ce dossier (`LocalRepo`), les sacs lus dans les `.yaml` EMBARQUÉS par la librairie — aucun
  accès réseau ; `torch.load` en `weights_only` avec les SEULS objets que les fichiers nomment
  (`checkpoint_globals`, relevés par `get_unsafe_globals_in_checkpoint`) ; progression comptée par
  tranche (`_CountingPool`) ;
- lignes `demucs:htdemucs_6s` / `demucs:htdemucs_ft` (`_discover_source_separation_models`,
  capacité `stems`), manifeste de librairie `demucs` (extrait des métadonnées installées) ;
- brique commune `common/utils/derived_cards.py` (mécanisme `derived_cards`) et mixin
  `DerivedCardMixin` ; process optionnel `separate` du composer (« Pistes séparées », réglages
  `separate_stems` / `separation_model`, sortie `stems_index`, migration 0032 additive).

**Mesuré** (RTX 4090, morceau ACE-Step de 30 s, moteur appelé directement, poids d'une copie
locale) : 6 pistes en 22 s chargement compris, pic 0,61 Go ; 4 pistes affinées en 9 s, 0,54 Go ;
la somme des pistes retrouve le mélange à 15 % / 8,6 % près (écart RMS relatif).

✅ **Installé par la route en service** (2026-11-13, workers relancés) : InstallEvent 91/92, fichiers
vérifiés contre les empreintes épinglées (1 et 4).

**Revérification du 2026-11-13** (`/reverif`, demande de Fabien : « parfaitement aligné, schéma-driven,
rien réinventé ») — quatre écarts de ma main, ramenés :
- la tâche manquait aux tables `TASK_TO_MODEL_TYPE` et `TASK_DEFAULT_INPUTS` : le tirage par tâche,
  borné par la catégorie, ne trouvait AUCUN séparateur — le process s'achevait en échec optionnel,
  la card en SUCCESS sans piste (vu au premier passage réel). Complété ; garde de la suite neuve
  (`EntreesParDefautDeLaTacheTest.test_every_task_has_its_category`), la sœur des entrées existait ;
- `derive_cards` se faisait repasser par la glu la liaison de lot et la remise à zéro : elles sont
  DÉCLARÉES à la fabrique (`batch_views.element_declaration`, celle que lit le geste ⧉) — lues ;
- une seconde table de libellés d'instruments (`STEM_LABELS`) à côté de `midi_score.INSTRUMENT_LABELS` :
  fondue dans celle-ci ;
- le raccourci Alt+L de la partition lisait sa touche à la main : `score_view` porte désormais ses
  ACTIONS (`SCORE_KEYS`, `names=` au registre), garde générique `EveryKeyTableFollowsTheRegistryTest`.

✅ **Passage RÉEL sur GPU** (2026-11-13, en service, compte de test, morceau ACE-Step de 30 s) : la
card « Pistes séparées + Partition complète » rend 4 pistes (`htdemucs_ft` tiré) et la partition
complète du MÉLANGE en 75 s — MuScriptor n'y entend que « Guitare acoustique » (138 notes) et
« Batterie » (61) ; sur la piste BASSE seule (35 s), il écrit « Basse électrique » (41 notes), que
le mélange avait manquée. La piste voix d'un morceau instrumental, quasi muette, fait échouer sa
partition (« rien transcrit ») : attendu, à dire peut-être à la naissance des cards (⏳ décision).
Le passage a montré qu'une card qui n'a QUE sa partition complète n'ouvrait pas la page :
corrigé dans la règle commune des surfaces (`Surface.target`, `also_edits`).

### Au-delà de 6 pistes, et l'orchestre (veille du 2026-11-13, question de Fabien)

*« Suno monte à 10 stems ; y a-t-il des modèles ouverts à 10 pistes ou plus ? Pour une partition
d'orchestre symphonique, comment se passe le découpage ? »*

- **Aucun modèle ouvert à liste FIXE de 10+ pistes** de qualité comparable n'a été trouvé. Les
  poids ouverts du dépôt ZFTurbo sont surtout à 4 pistes (MUSDB18) ; le « Mega 53-Stem » de MVSEP
  est un service, poids non publiés.
- **La voie ouverte au-delà de 6 : la séparation PAR REQUÊTE** — on demande l'instrument voulu.
  *Banquet* (`query-bandit`, ISMIR 2024, ~25 M de paramètres, poids sur Zenodo, entraîné sur
  MoisesDB : cordes, cuivres, anches, orgue, synthés… ; licence à vérifier) ; *SAM Audio* (Meta,
  2025-12, requête par texte, instant ou image, poids sous **SAM License** — la même famille que
  SAM3, déjà au catalogue en « communautaire qualifiée », accès contrôlé sur le Hub) ; *AudioSep*
  (texte, généraliste). Côté WAMA : le contrat `SourceSeparationBackend` et `derive_cards` prennent
  N pistes ; il faudrait une capacité `stems: open` et un réglage « pistes à extraire » (vocabulaire
  `INSTRUMENT_LABELS`) — à décider.
- **Cascade** : 6 pistes puis des séparateurs spécialisés (batterie en fût/caisse claire/charley…).
- **Orchestre** : la séparation y reste un problème de RECHERCHE. Benchmark *Spheres* (2025-11) :
  SDR ≈ −10 dB pour la plupart des sources par famille ; *SynthSOD* (synthétique) : > 2 dB pour les
  cordes ; *SCISSOR* (arXiv 2609.33265, 2026-09) : séparation conditionnée par la PARTITION alignée
  (la partition sert de requête image par image) — exactement la boucle partition ↔ audio de WAMA.
  Pour une partition d'orchestre, la voie réaliste aujourd'hui est la transcription
  multi-instrument DIRECTE (MuScriptor : 36 groupes, cordes, bois et cuivres compris), la
  séparation par familles en appoint quand elle progresse.
- Sources : arxiv.org/abs/2406.18747 (Banquet), github.com/kwatcharasupat/query-bandit,
  github.com/facebookresearch/sam-audio, arxiv.org/abs/2512.18099 (SAM Audio),
  arxiv.org/abs/2511.21247 (Spheres), arxiv.org/html/2409.10995v1 (SynthSOD),
  arxiv.org/abs/2609.33265 (SCISSOR), github.com/ZFTurbo/Music-Source-Separation-Training,
  mvsep.com/algorithms. Licences de Banquet et AudioSep NON vérifiées.

🔄 *(relevé du 2026-12-26 : SAM Audio livré le 14/11 (`3f442e125`) ; reste la licence des poids
BS-RoFormer SW.)* **Reste** : BS-RoFormer SW (licence) ; la séparation par requête (Banquet / SAM Audio)
— décision ;
la séparation pour le transcriber (voix isolée) et l'enhancer.

### SAM Audio : décision et terrain mesuré (2026-11-13)

✅ **Décision de Fabien** (2026-11-13) : *« ok pour intégrer SAM Audio »* — la séparation par
requête texte, licence SAM acceptée (même famille que SAM3, déjà au catalogue).

**Mesuré avant d'écrire une ligne** (lecture seule — Hub, PyPI, code du dépôt `facebookresearch/sam-audio`) :
- **Poids sous accès MANUEL** (`gated: "manual"`, validé par Meta) : `facebook/sam-audio-small`
  (`checkpoint.pt`, 5,1 Go), `-base`, `-large` (14,9 Go), variantes `-tv`, `sam-audio-judge`. Le jeton
  de WAMA (`HF_TOKEN`) **n'y a PAS accès** (`auth_check` : GatedRepoError ×3) ; il a accès à
  `facebook/pe-av-large` et `facebook/sam3`. ⇒ **demande d'accès à faire par Fabien** sur le Hub, avec
  le compte du jeton.
- **Code hors PyPI** (`sam-audio` : 404) ; ses dépendances tirent QUATRE dépôts git (`dacvae`,
  `ImageBind`, un fork de `CLAP`, `perception_models@unpin-deps`). **La route accepte un dépôt git**
  — par la voie VENDOR, pas par pip (relu dans le code, question de Fabien) : une librairie
  s'installe par pip OU se vendorise (`common/manifests/builtin/library.py:49-58`), un dépôt GitHub
  `owner/name` au SHA exact, correctif sous `patches/` (`vendor_spec_error`, l.107-137 ; exécuteur
  `model_manager/services/vendor_installer.py`) ; seul pip refuse `git+` (`model_installer.py:2936`).
  Le rôle `librarian --repo` pose ce canal par les faits du dépôt, commit mesuré par l'API GitHub
  (`role_utils.enforce_install_channel`, l.777) — ROADMAP D-a. UN dépôt par manifeste : SAM Audio et
  chacune de ses dépendances git = une librairie vendorisée chacune.
  **Deux trous de la route, mesurés** : ① `role_utils.requirements_verdict` SAUTE les lignes `git+`
  (l.725) — le verdict ne dirait rien des quatre dépendances git ; ② un moteur vendorisé n'importe
  que depuis SON clone (`BaseModelBackend.import_vendored`, `backends/base.py:730-739`) et rien ne lit
  le `requires` d'une librairie vers une autre (champ d'enveloppe commun, `WAMA_MANIFEST_SPEC` §
  composition ; aucune librairie du corpus n'en déclare, `install_library` ne le parcourt pas).
  PyPI manquant : `audiobox_aesthetics` (son `--dry-run` installerait `nvidia-nccl-cu12 2.27.5`, une
  dépendance de torch → `no_deps`) ; présents : `einops`, `pydub`, `torchdiffeq`, `transformers
  4.57.6` (≥ 4.54 exigé).
- **`torchcodec` est importé au chargement** (`sam_audio/processor.py`, `from torchcodec.decoders
  import …`) et ne se charge pas dans `venv_linux` (ABI de torch 2.9.1) ; `torchaudio.load`, qui lit
  les fichiers, passe par lui. ⇒ correctif vendorisé (import différé, celui du juge) et audio décodé
  par `common/utils/audio_decode`, rééchantillonné à 48 kHz (`DACVAEConfig.sample_rate`), passé en
  tenseur. Le modèle charge aussi `t5-base` (sous-dépendance : cache partagé) ; requête texte seule :
  ni ImageBind ni le juge ni la prédiction d'intervalles.

✅ **Les deux trous comblés dans la route** (2026-11-13, accès aux poids demandé par Fabien, en
attente) : le verdict nomme une dépendance `git+` (`role_utils.git_requirement` — dépôt, branche,
clé ; hors GitHub dit refusé) et `run_librarian` l'inscrit au `requires` avec la commande qui la
propose (`--branch` ajouté) ; une librairie vendorisée REQUIERT les librairies vendorisées qu'elle
importe — installées d'abord, posées sur le chemin d'import à leur `import_root`
(`library.required_vendor_roots`, `vendor_installer.install_required_libraries`, `import_vendored`,
`missing_packages`). Gardes : `VendorRequiresTest` (deux dépôts git locaux : plan, ordre, refus,
import, `requires` circulaire), `test_a_git_dependency_is_named_to_vendor_never_skipped` ;
contre-épreuve : trois neutralisations, six rouges.

✅ **Accès aux poids accordé** (2026-11-13, `auth_check` : `sam-audio-small/-base/-large` OK).
✅ **Trois manifestes proposés par la route** (rôle `librarian --repo`, Ollama local, file « Propositions
à valider ») — tous voie VENDOR, commit mesuré par l'API GitHub :
- `dacvae` @ `414c20785fc3` (Apache-2.0) ; dépendances toutes au venv (`audiotools`, `argbind`,
  `numba`…), seule « manquante » `jupyterlab`, que le code n'importe pas ;
- `perception_models` @ `e72b6810b113` (branche `unpin-deps`, lue par `--branch`) ; ses 8 « manquantes »
  (`lm-eval`, `rouge-score`, `datatrove`…) sont d'entraînement : la partie chargée
  (`core/audio_visual_encoder`, `core/vision_encoder`) n'importe que `torch`, `transformers`,
  `safetensors`, `timm`, `einops`, `ftfy`, `regex`, `torchvision` — tous au venv — et `torchcodec` ;
- `sam_audio` @ `bb4c6999d267` (SAM License) ; `requires` RÉDUIT à `dacvae` + `perception_models`
  (redéposé) : `laion_clap` s'importe dans des fonctions, `imagebind` dans un `try` — ils ne servent
  qu'au reclassement et à la requête visuelle. `audiobox_aesthetics` n'est importé que par `eval/`.
**Correctifs à exporter après clonage** (la règle du README vendor) : `torchcodec` importé au
chargement dans `sam_audio/processor.py`, `sam_audio/ranking/sound_activity.py` et
`core/audio_visual_encoder/transforms.py` → import différé. Poids : `from_pretrained(<dossier local>)`
lit `config.json` + `checkpoint.pt` (`torch.load(weights_only=True)`) — le dossier que le pilote `hf`
installe ; `t5-base` (encodeur de texte) au cache partagé, sous-dépendance.

✅ **Validées par Fabien et INSTALLÉES PAR LA ROUTE** (2026-11-13) : `install_library <clé> --allow
--apply`, requises d'abord — clones au commit, `vendor_state` CONFORME. La validation avait perdu le
`requires` de sam_audio (le magasin n'avait pas de place pour lui) : comblé dans la route
(`Manifest.requires`, `5ab036d40`), rétabli au manifeste autoré. **Import réel mesuré** : sans
correctif, `torchcodec` (ABI de torch, `libavutil.so.56` absente) arrête `import sam_audio` ;
correctifs exportés et déclarés — `patches/sam_audio_lazy_torchcodec.diff` (`processor.py`,
`ranking/sound_activity.py`), `patches/perception_models_lazy_torchcodec.diff`
(`core/audio_visual_encoder/transforms.py`) : `AudioDecoder`/`VideoDecoder`/`AudioEncoder` importés
à l'appel. Après : `SAMAudio`, `SAMAudioProcessor` s'importent, `missing_packages` vide, état
`conform` avec correctif. ⚠ ⏳ `decision:licence-sam-audio` **Licence à trancher (Fabien)** : le manifeste de `perception_models`
dit « FAIR Noncommercial Research License » ; mesuré, le code chargé (Perception Encoder, `core/`)
est Apache-2.0 (`LICENSE.PE`, README « Code License Apache 2.0 ») — la licence FAIR (`LICENSE.PLM`)
couvre PLM, non utilisé.

✅ **Correctifs `torchcodec` RETIRÉS le même jour** (question de Fabien : « ne faut-il pas faire
tourner torchcodec ? ») : la cause n'était pas FFmpeg (WSL a FFmpeg 6, `libtorchcodec_core6.so` le
trouve) mais l'ABI de torch — torchcodec 0.10.0 est fait pour torch 2.10, le venv porte 2.9.1. Réaligné
PAR LA ROUTE sur 0.9.1 (manifeste autoré `manifests/libraries/torchcodec.json`, `no_deps`, validé par
Fabien, `install_library`) après preuve de non-régression : huit usages réels (torchcodec, torchaudio
load/save, datasets Audio, pyannote, transformers, Coqui, Demucs) 3/8 → 8/8, 522/523 tests audio verts
(le rouge, la porte des voix des jumelles, est identique sans 0.9.1). Clones revenus à l'amont exact,
`vendor_state` conforme, `import sam_audio` vérifié sans correctif. ⚠ La route de validation n'applique
pas une VERSION proposée qui contredit la version installée (elle ne comble que des vides,
`proposals.py:23-29`) : une librairie PyPI dont on fixe la version passe par un manifeste AUTORÉ.
→ *Depuis le 2026-12-29, elle l'applique dans un environnement À PART (`ManifestKind.revise`) ; vrai encore pour le venv principal.*

✅ **SAM Audio INTÉGRÉ** (2026-11-14) : backend `common/backends/sam_audio_backend.py` (contrat
`SourceSeparationBackend`, élargi d'un paramètre `stems` — les sources DEMANDÉES, ignoré par un modèle
à pistes fixes), ligne de catalogue `huggingface:facebook/sam-audio-small` (fichiers déclarés au commit
`20b65f56`, pilote `files`, licence en colonne, capacité `stems_by_query`), installée par la route
(`pull_model` → tâche `install_catalog`, empreintes vérifiées). La configuration publiée est chargée
SANS ses reclasseurs ni son prédicteur d'intervalles (qui téléchargeaient `sam-audio-judge` et
`pe-a-frame-large`). **Mesuré sur GPU** (RTX 4090, « Keep Hope », lu seulement) : 30 s d'un tenant =
14,3 Go ; 60 s = CUDA out of memory (décodage du codec) ⇒ tranches de 20 s recouvertes d'1 s, raccordées
par fondu : morceau entier (223 s, quatre sources) en 96,9 s, pic **11,5 Go** (`vram_gb`), chargement
~170 s (5 Go lus sur `/mnt/d`). Composer : réglage « Pistes à extraire » (`separation_stems`, libellés
français du vocabulaire commun lus à l'envers par `midi_score.instrument_keys`), grisé sous Demucs
(`stems_by_query: False` déclaré). **Trou de la route comblé au passage** : le pilote `files` n'envoyait
aucun jeton à un dépôt à accès contrôlé quand l'installation n'a pas d'utilisateur (ligne de commande) —
`None` = le jeton de l'instance, la règle de `api_keys.download_token` (401 sur `config.json`).
✅ *(relevé du 2026-12-26 : SAM Audio a rendu des cards dans le Composer (relevé plus bas dans ce
document).)* L'essai de bout en bout dans le Composer (workers relancés le 2026-11-15 ; aucune card n'a
encore
demandé SAM Audio) ; `large` (14,9 Go) non servi.
✅ /reverif du 2026-11-15 : manifeste `app` du composer réexporté (réglage, modèle, `einops` requis) ; jumelle
`composer_01` régénérée (`substitute … params`, non versionnée) ; page servie : le réglage et sa borne
`stems_by_query` y arrivent. 🔄 *(relevé du 2026-12-26 : brique commune `per_window` livrée et adoptée
par la restauration audio le 16/12 (`6ba63bc6a`) ; reste SAM Audio.)* **Un second découpage fenêtré** :
`stitch`/`chunk_bounds` recousent en
fondu linéaire ce que `audio_enhancer.py` (DeepFilterNet, l.426-474) fait déjà en flux, écrit en ligne et
sans garde — une brique commune (`common/utils/`, raccord en flux) les servirait toutes deux ; non
ramenée (le chemin du rehausseur n'a aucun test qui le tienne).

✅ **REFUSION des pistes** (2026-11-16, `8b851d714`, demande de Fabien : « refusionner les stems pour
recréer un audio complet ou partiel […] le découpage puis la fusion dégradent la qualité ») : brique
commune `common/utils/stem_mix.py` — mélange = original + Σ (gain − 1) · piste : tout à 1 = l'original
EXACT, une piste à 0 retranchée, seuls ses défauts touchent le reste ; lecture stéréo
(`audio_decode.decode_stereo`). Composer : process optionnel `remix` après `separate`, « Refusion des
pistes » + « Pistes à retirer » (aussi dans la ⚙ du LOT), sortie `remix_audio` + une card du lot (rôle
`remix`, sa copie). ⚠ *Écart relevé le 2026-11-17 (Fabien : « dans wama, il n'y a pas de copie de
fichier ») : cette copie (`composer/tasks.py:602-606`, `shutil.copyfile`) contredit la règle du pointage
(`MEDIA_STORAGE_TIERING §8`, `media_paths.reference_or_copy` : un fichier déjà dans l'arbre de
l'utilisateur se POINTE), et son motif — « retirer l'une ne libère jamais le fichier de l'autre » — est
déjà tenu par le commun (`queue_duplication.release_card_file` : un fichier qu'une autre ligne désigne
n'est jamais libéré, `is_shared_elsewhere`). Les PISTES, elles, suivent la règle : un fichier chacune,
désigné par l'index et par sa card (mesuré sur le lot 904, chemins identiques). ✅ Soldé le même
soir avec la card elle-même (décision ci-dessous) : aucune refusion n'avait tourné sur la base.* ✅ **Le second accès, même jour** : sélectionner des cards de pistes, clic droit,
« Refusion des pistes (N) » — les pistes choisies restent, les autres partent. Générique : un process
DÉCLARE ce qu'il prend d'une sélection de cards dérivées de sa card (`ProcessSpec.from_selection`,
ici `composer.tasks:remix_from_selection`), la route commune `common:api_process_on_selection`
l'exécute (`process_views.start_on_selection` : réglages de ce SEUL lancement depuis le 2026-12-24,
`WAMA_DATA_WORLD §11.8bis` point 4 (b) — écrits par l'écrivain de la ⚙ avant —, puis le ▶ de
l'étape), le menu commun l'offre (`queue_dnd_attrs` → `data-selection-processes`), l'assistant par
`start_process_on_items` ; exporté au manifeste et rendu par le générateur (trou de glu). Refusé en le
disant : cards de deux morceaux, card qui n'est pas une piste, toutes les pistes choisies. Joué au
navigateur (POST intercepté) : l'entrée offerte sur deux pistes, leurs deux ids postés.
✅ Le MIXAGE EN TEMPS RÉEL (2026-11-17, **décision de Fabien du 2026-11-16 : dans la PAGE D'ÉDITION**
de la card d'origine — la card porte les process, le temps réel vit dans les pages d'édition) : brique
commune `stem_mixer` au volet de la page du composer, un curseur par piste (0–200 %) et un muet,
entendus aussitôt. Le son se fait dans la page (`common/js/wama-stem-mix.js`, WebAudio) avec LA règle
de la refusion — original + Σ (gain − 1) · piste —, toutes les sources parties au même échantillon : le
mixage est une VERSION de plus de l'audio lu (« Mixage des pistes »), un média que l'axe suit comme les
autres (le transport sait jouer une version « en direct »). Mesuré avant de choisir : Chromium décode
l'original MP3 ALIGNÉ sur ses pistes (décalage 0 sur les trois morceaux séparés de la base, résidu
identique au serveur, 9 à 11 %) ; tout décoder pèserait 550 à 940 Mo par morceau (six pistes, 4 à 6 min) —
d'où le décodage PARESSEUX (l'original, puis une piste seulement quand elle quitte 100 %, sous une borne
de 1,5 Go, dite). Les niveaux sont des réglages de la card (`remix_levels`, mapping ; les pistes à 0 dans
`remix_without`), lus par `tasks.remix_gains` : ce qu'on entend est ce que « Rendre le mixage » écrit
(le noyau lance l'étape en cochant sa case, `ctx.run`). Une card qui n'a que ses pistes ouvre la page
(`Surface.opens_with`) — 🔄 *(relevé du 2026-12-26 : le mixeur est dans l'aperçu depuis le 19/11
(`857a69706`) ; `opens_with` est toujours au code.)* *à retirer, décision de Fabien du 2026-11-17 : le
mixeur va dans l'onglet
« Pistes séparées » de l'APERÇU de la card originale (la face du process `separate`, qui sert
aujourd'hui l'index JSON brut — mesuré) ; la page d'édition reste aux cards qui ont une partition.*
Joué au navigateur (serveur jetable, lancement intercepté) : lecture continue
sur l'axe, une piste qui rejoint pendant la lecture, niveaux écrits sur la card. ⚠ Une vitesse autre que
×1 change aussi la hauteur du mixage (un tampon n'a pas l'étirement d'un `<audio>`). La séparation reste
à la demande (coût GPU). ✅ *Mesuré par 2a le 2026-11-17 : 440 Hz lus 439 Hz à ×0,5/×1/×2 par un
`<audio>`, 220/439/880 Hz par le mixage. **Décision de Fabien (même jour)** — Signalsmith Stretch
écarté, trois cas : aucune piste baissée ni retirée → l'ORIGINAL, à toute vitesse ; pistes touchées à ×1
→ le mixage exact (retrait) ; pistes touchées hors ×1 → l'ADDITION des pistes, un `<audio>` par piste
(hauteur gardée par le navigateur), suivis par l'axe comme plusieurs vidéos (tolérance 20 ms,
`wama-axis.js:87`). Le retrait ne survit pas à un étirement fait lecteur par lecteur (annulation de
phase) ; l'addition, si. Confié à 2a : mesure d'abord, code ensuite. L'audio à l'envers (option
`reverse` de l'axe) attend sa décision.*
✅ /reverif du 2026-11-17 (soir) : 577 tests verts (surfaces, pipeline, générateur, composer et les gardes
transverses) ; trois recopies ramenées — le marqueur d'étape de `ctx.run` est SERVI
(`config.process_slot`, plus écrit dans le JS), l'état « en cours » de `start_on_selection` lu de
`JOB_RUNNING`, et la fiche `stem_mix` du registre des mécanismes, qui annonçait encore le mixage au futur,
rattache `wama-stem-mix.js` et la brique. ⏳ Le noyau de la page (« Appliquer », `ctx.run`) n'a aucun banc
V8 : il n'est tenu que par les tests de sa configuration et la sonde navigateur. ~~Curseur borné à 200 %
quand la refusion accepte jusqu'à 400 % (`MAX_STEM_GAIN`) : un choix d'interface, pas un écart.~~
Corrigé le même soir (relevé par d5 : c'était bien un écart, la borne écrite deux fois) : elle se
DÉCLARE une fois, `min`/`max` du réglage `remix_levels` (`composer/params.py`), lue par la refusion
(`tasks.level_bounds`) et par le curseur (le schéma servi à la page). ×2 proposé — la valeur est à Fabien.
⚠ Trouvé APRÈS, par la session d5 (garde `transcriber.tests_editor_axis`, rouge depuis `84e311cc2`, que
cette revérification n'avait pas lancée) : le transport posait le mixage sur l'axe à CÔTÉ du lecteur
commun (`axis.attach(media`), hors de sa lecture exclusive — le mixage ne coupait pas les autres sons,
et eux ne le coupaient pas. ✅ Porté le soir même : `WamaAudioPlayer.followLive` inscrit un média sans
fichier au lecteur (exclusivité dans les deux sens, `isPlaying`) puis le suit par `follow`, qui transmet
le recalage demandé (`sync`) ; `attachLive` passe par lui. Garde `StemMixTest` sur le VRAI lecteur,
deux contre-épreuves rouges.
⏳ `decision:bs-roformer-licence` **BS-RoFormer SW** (six pistes, meilleur que Demucs en guitare et piano) : intégrable comme second
modèle du même contrat (`separate_sources`), Demucs restant le défaut ; coût : `audio-separator` sans
ses dépendances et ses poids par la route ; **bloqué par la licence de ses poids** (CC-BY-NC-SA ou MIT
selon la source) — décision de Fabien.
⏳ La jumelle `composer_01` ne reçoit pas le process (sa liste de fonctions est figée à sa création).

#### Cohérence des cards de pistes — questions, constats, concile, décisions (2026-11-17)

Session d5 (organisatrice, à la demande de Fabien), avec la session 2a (tâches bornées) et le concile
de WAMA. Fabien : *« il faudrait cartographier exactement tout ce que porte chaque card […] distinguer
ce qui est possible de ce qui est impossible pour établir un plan d'attaque pour un réalignement de
cohérence »*.

**Constats MESURÉS** (lecture seule, base réelle) :
- *#1632 « Pistes séparées » périmé* : la séparation a tourné le 14/11 à 20 h 48 avec
  `demucs:htdemucs_6s` choisi sur la card ; à 21 h 49, le ⚙ du lot 904 (`POST
  /composer/batch/904/update/` ×2, journal gunicorn) a écrit `separation_model = auto` sur les SEPT
  cards — réglage surveillé, d'où la péremption. Les lots 903 et 880 ont gardé le modèle. Le ⚙ de lot
  actuel montre bien la valeur enregistrée (lot témoin, rien enregistré) : un choix, pas une perte.
- *Relancer la séparation* : même lot ; une piste existante garde sa card, son fichier est remplacé
  (`derived_cards.py:98-107`) — aucun lot empilé. Trous : un modèle qui rend MOINS de pistes laisse les
  anciennes cards ; le nom de ligne garde le modèle d'avant (`…_htdemucs_6s_…`).
- *La refusion relance une séparation périmée* : `steps_to_run(only=…)` rejoue les amonts qui ne sont
  plus à jour (`process_pipeline.py:1227-1236`) — « Rendre le mixage » sur #1632 relancerait Demucs.
- *Reproductibilité* : NON au bit près — Demucs décale l'audio d'un temps ALÉATOIRE (≤ 0,5 s) à chaque
  passage, même à `SHIFTS = 1` (`demucs/apply.py:214`) ; effet non mesuré ici (sa doc : ~0,2 dB). Une
  mesure de reproductibilité reste à faire (Fabien : « pour plus tard »).
- *Une card piste propose séparation et refusion* : le pipeline les savait sans objet (`applies`
  faux), mais rien ne reliait l'applicabilité d'une étape à ses réglages ni aux écritures de lot.
- *Card ≠ volet* : la card lit les champs `chip=True` du schéma (`card_chips.chips_for`), le volet la
  liste `extra` de sa spec de détail (`detail_registry`) — card témoin #1754 : « 1:35 » en Réglages
  contre « Durée 95s » en Entrée, « MusicGen Small » contre la clé `composer:musicgen-small`, Sortie
  vide contre « Format original » ; sur 12 apps, aucun réglage commun chez l'anonymizer,
  l'avatarizer, le converter, le synthesizer et le composer. *(Précisé le 2026-11-19 : il s'agit du
  seul résumé en lecture seule ; les réglages modifiables de la modale et du volet ont une seule
  source, le schéma — bloc du 2026-11-19.)*
- *Le modèle de chaque étape* : connu par sa ligne d'exécution (`ProcessRun.model_key`), montré au
  seul survol de la bande, en clé brute.
- *La page d'édition sur une card sans partition* : proposée puis RETIRÉE (Fabien : « je ne vois pas
  pourquoi ») — la page s'ouvre déjà dès que des pistes existent (`opens_with`), parce que le mixeur y
  vivait ; il passe dans l'onglet « Pistes séparées » de l'aperçu (décision du 2026-11-17).

**Constats MESURÉS, seconde passe** (2026-11-17, lecture seule ; Fabien : « on ne suppose pas, on ne
devine pas ») — sondes `probe_lot_truth*.py` sur le lot 904 (« Plus d'eau ») :
- *Vocabulaire* : la **card mère** est la card du LOT (`CARD_DESIGN`, `MODES_QUEUE_UX §5ter`) ; la card
  ORIGINALE est sa première FILLE (ligne 0, #1632, sans rôle), les pistes les lignes 1 à 6 (rôles
  `drums`…`piano`, `derived_from=1632`). La séparation ne crée pas de card mère : elle enveloppe
  l'originale dans un lot s'il n'y en a pas (`derived_cards.py:94-97`, `wrap_in_batch` → ligne 0).
- *Qui porte quoi* : les réglages de séparation et de refusion sont des champs de l'ORIGINALE
  (`separate_stems=True`, `remix_without='Voix'`) ; la mère RETIENT une référence (`BatchSettings`) que
  sa ⚙ pose et que « ↓ réaligner » repose — celle du lot 904 porte le modèle, la durée, les partitions,
  `separation_model`, mais ni `separate_stems` ni aucun `remix_*`.
- *Défaut trouvé* : 2 des 3 références de lot de la base portent `csrfmiddlewaretoken` — quand le schéma
  de l'app est calculé par élément, la ⚙ de lot retient le formulaire BRUT (`batch_views.py:826`,
  `read_settings_payload(request)` sans schéma). ✅ *(relevé du 2026-12-26 : corrigé au commun le 17/11
  (`58fb87637`) ; les références déjà en base n'ont pas été vérifiées.)* À corriger au commun (ne
  retenir que les réglages).
- *L'aperçu de l'originale* : onglets « Pistes séparées », « Partition réduite », « Partition
  complète », « Paroles de l'entrée », « Paroles écrites ». L'onglet « Pistes séparées » sert
  l'index JSON (`application/json`) — un fichier interne montré à l'utilisateur. Celui d'une piste :
  « Partition réduite », « Paroles écrites » (les paroles héritées de l'originale par la copie de card).
- *Refusion* : AUCUNE n'a encore tourné sur la base (aucun `remix_audio`, aucune card `remix`) —
  l'onglet « Refusion des pistes » se DÉDUIT du code (`preview_utils._process_faces` : une face par
  étape qui a une sortie, `outputs=('remix_audio',)`), il n'a jamais été vu sur une card réelle.

**Concile** (un tour de l'assistant, Albert gemma-4-31b, délégation `review`) : identité « Piste : rôle »
en tête de card ; réglages impossibles retirés ; une seule card de refusion, remplacée ; péremption
explicite, mais jamais de rejeu SILENCIEUX d'un amont coûteux et non reproductible (le dire, demander) ;
cards de pistes disparues gardées, marquées « orphelines » ; partition réduite selon l'instrument
(percussions), complète par défaut ; card = vue réduite du volet, une source ; modèle de chaque étape
visible et cliquable. ⚠ Avis général, à confronter : il proposait que le ⚙ de lot écrive partout
(« best-effort ») — écarté, c'est ce qui a rendu #1632 ambigu.

✅ **Livré (2026-11-17)** :
- Les réglages d'une étape que l'ÉLÉMENT exclut quittent sa card (`process_pipeline.inapplicable_settings`,
  lu sur les lignes de sa bande, `excluded`) : sa ⚙ et le volet les retirent (`card_gear` →
  `data-inapplicable`, `WamaParams.setInapplicable`), son étape repliée n'a plus ni case ni ⚙, et la
  ⚙ du lot, promouvoir et réaligner ne les écrivent pas sur elle (`batch_views`). Un réglage qu'une
  autre étape lit reste ; une étape coupée garde les siens. Générique, mais seulement sur une card
  DÉRIVÉE (toute app qui en fait) : sa nature est fixée. Ailleurs, l'exclusion suit le CONTENU
  (entrée pas encore téléchargée, type de média), qui change — la 1ʳᵉ version, sur toute card, a fait
  rougir le contrat « le lot écrit ce qu'écrit la route d'un élément » chez trois apps.
- La refusion n'est plus « sans objet » sur une card pas encore séparée (`_remix_applies` : seule une
  card dérivée l'exclut) — séparer puis refusionner se demande d'un seul lancement ; sans
  séparation, elle est privée de son entrée (`starved`), dite, pas retirée.
- La bande écrit le modèle EMPLOYÉ par chaque étape, par son nom (`card_chips.catalog_name`, lecture
  commune mémoïsée, que `result_evaluation` emprunte désormais).
- Le mixeur d'une card dérivée dit où le mixage a lieu et y mène (`config.excluded` / `config.origin`
  de la page d'édition).

✅ **Confié à 2a, livré** : T1 le lot visible à la fin de la séparation sans F5 (`1d1a7d4d8` : la card
devenue lot revenait dans un lot REPLIÉ ; `WamaQueue.focusCard` le déplie — non revu au navigateur par
d5) ; T2 la partition complète par défaut (`a0b4d67eb`) ; T3 la borne de niveau déclarée une fois
(`01e397f67`). T4 (hauteur, envers) : mesuré, tranché pour la hauteur (ci-dessus), en cours chez 2a.
✅ **Décisions de Fabien (2026-11-17, soir)** : (1) le mixage en trois cas ci-dessus ; (2) le cover
peut reprendre l'original OU la refusion — une option de la card originale, la refusion devenant
alors un amont du rendu (✅ 2026-11-18 : « Le cover reprend la refusion », `cover_from_remix` —
l'interrupteur de LECTURE commun `upstream_switch` du rendu ET de la partition réduite que suit
YuE2, sur leur seul audio ; la refusion cochée d'office tant qu'il est coché, jamais quand le
cover reprend l'entrée ; sans objet sur une card piste ; sans pistes séparées, le rendu est privé
de son entrée et le dit. Partition complète et paroles de l'entrée restent sur l'original, qu'elles
documentent. Détail : `ROUTE §10.6` point 5) ; (3) le mixeur dans l'onglet « Pistes séparées » de l'aperçu, plus de page
d'édition sans partition.
✅ **Tranché (Fabien, 2026-11-17, soir)** : « si la card originale porte la refusion en sortie de
sous-process, pourquoi générer une nouvelle card ? » — plus de card « refusion » dans le lot, plus
de copie : la refusion est la SORTIE de l'étape (`remix_audio`), l'onglet « Refusion des pistes » de
l'aperçu (garde : `composer.tests_parts…test_a_remix_without_the_drums_is_the_original_minus_the_drums`,
qui lit enfin l'onglet servi). Piste de fond notée, non lancée : fondre la card originale dans la card
mère du lot (Fabien : « ça pourrait avoir sa logique […] une révision de la card mère ») — elle
changerait ce qu'est une card de lot pour toutes les apps.
✅ **Mode 3 du mixage (Fabien, même soir, après écoute des extraits de 2a)** : N lecteurs `<audio>` en
parallèle, un par piste — « les dégradations sont raisonnables […] c'est du monitoring, pas le résultat
final ». Mesuré par 2a (Chromium, axe réel) : à ×1 un décalage FIXE de 0 à 20 ms selon le départ
(tolérance de l'axe, `SYNC.tolerance`), à ×2 médiane 10 ms à l'écoute ; resserrer la tolérance
multiplie les rattrapages sans gain. ⚠ Contrainte : sans HTTP/2 (`httpd.conf:120`, module commenté),
le navigateur n'ouvre que 6 connexions par serveur — six pistes en flux les prenaient toutes et
FIGEAIENT la page (suivi, écriture des niveaux) ; chaque piste se télécharge donc une fois et se joue
depuis la mémoire de la page (Blob). ⏳ Gardée pour plus tard (Fabien : « on verra à l'usage ») : la
variante à UN lecteur — le mélange rendu dans la page (`OfflineAudioContext`, 386 ms pour 3:41) puis
étiré par un seul `<audio>` — qui supprime le décalage. Codé par 2a le même soir (`wama-stem-mix.js`,
`WamaStemMix.modeFor` ; chaque piste téléchargée une fois puis jouée en `blob:` — aucune connexion
tenue, mesuré : une requête de plus aboutit en 3 ms pendant la lecture ; addition à ×2, 5 lecteurs,
200 Mo, ≤ 27 ms entre lecteurs ; mélange exact 474 Mo ; garde `StemMixTest`, 7 contre-épreuves rouges).
⚠ **CONFIRMÉ (2a, même soir) — le positionnement d'un MP3 par Chromium est APPROXIMATIF** : après un
saut, le son entendu vient d'un endroit du fichier ANTÉRIEUR à `currentTime`, de 8 à 771 ms selon le
fichier et la position (« Plus D'eau » −182/−229/−380 ms à 5/60/150 s ; « Keep Hope » −771/−199/−8 ms ;
témoin WAV ≤ 1 ms ; référence : décodage ffmpeg). Ce n'est PAS propre au mixage : tout `<audio>` d'un
MP3 de WAMA est concerné (l'« Entrée » du transport, le calage d'une partition, la bascule original ↔
mélange exact). Mesuré ensuite par 2a (rien écrit) : la copie de lecture existante ne vise que les
vidéos (`preview_utils.py:1026`, `video_compat.py:331`), mais sa FORME supprime l'écart — copie AAC
en MP4 : ≤ 3 ms, 4,4 Mo contre 4,9 Mo. Par format (`<audio>` Chromium, 3 positions) : JUSTES (≤ 3 ms)
les conteneurs à index — M4A/AAC, Opus (Ogg, WebM), FLAC, WAV ; APPROXIMATIFS les flux sans index —
MP3 à débit constant (~25 ms, une trame), AAC brut `.aac` (~23 ms), Vorbis (jusqu'à 20 ms), MP3 à
débit variable (jusqu'à 771 ms). `media/` : 331 WAV, 45 MP3, 5 M4A, 2 WebM, aucun autre. ✅ **Décision
de Fabien (2026-11-18)** : « Ok pour AAC, tous les MP3, pas de pansement » — LA copie de lecture
existante s'étend aux audios non positionnables (copie AAC en M4A, tous les MP3), servie à tout lecteur
(aperçu, transport des surfaces, original du mixage) ; traitements et téléchargement gardent
l'original ; aucun correctif local au mixage. La règle « positionnable » reste un fait de banc
rejouable (sondes `probe_t4_mp3.py`, `probe_t4_copies.py` de 2a), pas une liste écrite à la main.
✅ *(relevé du 2026-12-26 : soldé le 19/11.)* Confié à 2a ; le rattrapage des 45 MP3 existants passe par
un compte à blanc avant toute écriture.
📏 **Volume** (Fabien : « la refusion un peu plus faible que l'audio d'origine ») — mesuré sur les
extraits : original −16,1 dBFS, toutes les pistes −16,6, sans la voix −17,2 (l'énergie de la voix
retirée : attendu). À fenêtre ÉGALE (2a, hors navigateur, mêmes échantillons) : la somme des pistes
Demucs est −0,24 dB sous l'original sur 60–80 s, −0,12 dB sur le morceau (gain au moindre carré
1,017) ; le reste de l'écart des extraits vient de leur fenêtre, décalée par le retard du MP3. Seul le
mode ADDITION est concerné : la refusion garde l'original et retranche. Rien à corriger ; une option
« même volume que l'original » reste possible si l'usage la demande.
⏳ **Partition d'une refusion** (Fabien : « composable par addition ou soustraction des pistes »,
ordonnée par l'ordre des cards filles — geste commun `reorder`, `set_batch_order`) : (a) ASSEMBLER les
partitions des pistes gardées — exact, chaque instrument transcrit seul ; (b) transcrire l'audio
refusionné, en repli. Alignée par construction sur la refusion (les pistes tiennent le temps de
l'originale à l'échantillon) ; le cover garde sa « partition jouée ». La grille de temps commune
EXISTE pour la partition complète : celle d'une piste prend les temps de l'ORIGINALE
(`composer/tasks.py:631-636` → `_full_score`, `beat_grid(pulse_abs)` l.689, depuis le 2026-11-15) —
les parties assemblées tombent sur les mêmes mesures. Non vérifié pour la partition réduite.
🔄 *(relevé du 2026-12-26 : décisions rendues, nom et péremption livrés (`194c5ea92`) ; les cards de
pistes disparues et les partitions par instrument ne sont pas vérifiées.)* **Décisions de Fabien** : nom
de l'originale et place de « Piste : … » ; péremption sur « auto » qui
tirerait le même modèle, et rejeu d'un amont coûteux (dire / demander) ; cards de pistes disparues ;
partition réduite sur une piste de percussions.
~~⏳ **Card = volet, une source** : chantier commun, toutes les apps (mesure ci-dessus).~~ Formulation
trop large, contestée par Fabien le 2026-11-19 (« la modale des paramètres et le volet tirent déjà
leurs informations d'une seule source ») — voir le bloc du 2026-11-19 ci-dessous.

📌 **Décisions et idées de Fabien du 2026-11-19, consignées avant toute écriture de code.** Ordre
donné : tout consigner, avancer ce qui est certain, puis revenir à l'organisation de la file.
- ✅ **Rattrapage des copies de lecture** — compte à blanc après la relance de WAMA
  (`playback_copies --audio-only --dry-run`) : 315 audios portés par des cards, 309 présents sur le
  disque, 41 non positionnables, **41 copies déjà à jour**, rien mis en file. Aucun original
  touché : la copie vit dans `.preview/` et suit l'original.
- ✅ **(1) Aperçu en écriture là où c'est justifié** (« pas d'objection de ma part ») — intention
  générale en vision §3.6 (édition légère dans l'aperçu, apps sans page d'édition à part entière).
  L'étape 4 est débloquée : le mixeur complet dans l'onglet « Pistes séparées », les gestes
  « enregistrer les réglages » et « lancer une étape » ouverts à l'onglet qui les déclare.
  ✅ **Livrée le même jour** — `BrickSlot.face='separate'` sur l'emplacement du mixeur (mécanisme
  commun : `ROUTE §F3b`, bloc du 2026-11-19). Les deux textes périmés de la brique (« une card de
  plus dans le lot ») corrigés : la refusion est une sortie de l'étape, sur la card.
- ⏳ **Mixage rapide depuis l'aperçu d'une partition**, avec des **potentiomètres** plutôt que des
  curseurs pour gagner de la place.
- 🐞 **Aperçu ouvert en modale : les sélections de l'aperçu de la card ne sont pas conservées**
  (relevé par Fabien) — à mesurer : lesquelles (onglet, pistes, position) et par quel chemin
  l'aperçu de la card et la modale s'ouvrent.
- 🐞 **Éditeur du composer : seul un accord ENTIER se sélectionne** ; impossible de déplacer une
  note d'un accord pour le modifier (Fabien : « peut-être déjà indiqué » — vérifier si c'est corrigé).
- ⏳ **Brique partition : un mode de défilement continu sur une ligne** (vidéos de cours, vision §6.4).
- ⏳ **Le mixeur gère aussi le MIDI** : le volume de chaque piste d'une partition jouée en MIDI
  (main droite / main gauche d'un piano), à côté des pistes audio séparées (vision §6.4).
- ⏳ **Vidéos de démonstration, de cours, de tutoriel** — caméra (un batteur) ou non, partition qui
  défile en bas avec le transport, briques vidéo / piano / partition composées par l'utilisateur ;
  dans le Composer ou une autre application, question ouverte (vision §6.4). Volet pédagogique
  (application « Teacher »), instruments 3D et méta-instrument, périphériques : vision §6.4, §6.5,
  §11.4.
- ~~❓~~ ✅ **(2) Nom d'une card piste** — Fabien « pas sûr », à rediscuter : touche au fonctionnement du
  lot → `MODES_QUEUE_UX §5quater`. *Tranché le 2026-11-19, livré le 2026-11-23 : rangée sous sa
  source, une piste se nomme par son instrument (`batch_common.card_label_of`,
  `ComposerGeneration.derived_label`) ; son nom de fichier ne change pas.*
- ✅ **(3) Oui aux deux** — « auto » qui tire le même modèle ne périme pas ; un amont coûteux est
  demandé, jamais rejoué en silence → `ROUTE §10.6`, causes de péremption.
- ✅ **(4) Garder les cards de pistes disparues, marquées orphelines** — à confronter à
  l'organisation de la file (§5quater).
- ✅ **(5) Les partitions applicables se déclarent par instrument** (pas de partition réduite d'une
  piste de percussions), « parfaitement aligné et schéma-driven ». ❓ Question de Fabien : fusionner
  les onglets « Partition réduite » et « Partition complète » de l'aperçu, puisque la brique
  partition de l'éditeur passe de l'une à l'autre — au risque de perdre « un onglet par process ».
- ✅ **(6) Le converter passe par l'envoi commun du volet** (Fabien, étonné de l'écart) — mission
  confiée à la session qui travaille sur le converter (« Réflexion sur l'amélioration de l'agent
  WAMA ») ; reste mesuré : `MODES_QUEUE_UX §5ter` (valeur vide = « non réglé », options filtrées
  par nature du média), liste `tests_cap_from_js.OWN_PANEL_SAVE`.
- ❓ **(7) Fondre l'originale dans la mère** : c'est la réflexion en cours (§5quater). **« Card =
  volet » précisé** : la modale ⚙ et le volet tirent bien leurs réglages MODIFIABLES d'une seule
  source, le schéma (`WamaParams`, `WamaInspector.initFromSchema`). L'écart mesuré le 17/11 ne porte
  que sur le RÉSUMÉ EN LECTURE SEULE : les puces de la card lisent les champs `chip=True` du schéma
  (`card_chips.chips_for`), la section détail du volet lit la liste `extra` de la spec de détail
  (`register_app_detail_spec`, `detail_registry.py:109` ; une entrée sans libellé prend déjà celui du
  schéma) — deux listes de champs à montrer, deux mises en forme d'une même valeur. Ampleur à
  mesurer avant d'en faire un chantier, et à part. *Soldé : la mise en forme le 2026-11-19
  (`card_chips.display_value`), la LISTE le 2026-11-23 — le volet liste les réglages posés du
  schéma pour toute app, et un modèle « auto » dit celui qui a été employé
  (`INSPECTOR_DETAIL_FIELDS`, « Temps 3 »). Et l'originale n'est pas fondue dans la mère : elle
  reste une card seule, ses pistes dans un lot rangé sous elle (`MODES_QUEUE_UX §5quater`).*

**Suite** : validation des trois propositions par Fabien (dacvae et perception_models d'abord, leurs
manifestes résolvent le `requires` de sam_audio), puis `install_library` (requises d'abord) ;
correctifs `torchcodec` exportés sous `patches/` et déclarés ; backend `SourceSeparationBackend` en sous-processus (le patron des moteurs vendorisés), capacité `stems: open`
(N pistes demandées) ; réglage « pistes à extraire » sur le process `separate`, vocabulaire de
`midi_score.INSTRUMENT_LABELS` ; lignes de catalogue `sam-audio-small` / `-large` par le pilote `hf`
(jeton passé, empreinte publiée par le Hub). Alternative si la voie vendor ne suffit pas : un
environnement à part (socle multi-venv du 2026-11-11).

### Lot 904, relu le 2026-12-24 (message de Fabien du 2026-11-19, laissé de côté depuis)

**Mesuré en base** (lecture seule, lignes `ProcessRun` de #1632 et #1859) :
- *Ce qui s'est passé le 19/11 sur #1632* : clic droit « Refusion » sur les cards Batterie et Basse →
  `remix_without = « Autres, Voix, Guitare, Piano »` (les quatre autres pistes de `htdemucs_6s`). La
  séparation était PÉRIMÉE (la ⚙ du lot avait écrit `separation_model = auto` le 14/11) :
  `steps_to_run(only='remix')` l'a rejouée, « auto » a tiré `sam-audio-small` au curseur 50 —
  456 s, 8 pistes, sans piste « Autres » (ligne 5913). La refusion a échoué 0,05 s plus tard
  (ligne 6966) : « Pistes à retirer inconnues : Autres ». Les pistes Demucs de #1632 ont été
  remplacées par celles de SAM Audio ; la card « Autres » (#1635, fichier `htdemucs_6s`) est restée,
  trois cards neuves (#1856–1858 : cordes, cuivres, synthé solo).
- ✅ **Corrigé le 2026-12-24** : une étape lancée depuis une SÉLECTION de cards reprend ces cards
  telles qu'elles sont, sans rejouer l'amont périmé qui les a rendues, et le dit dans la console
  (`ROUTE §10.6`, décision (b) du 19/11, tenue pour ce geste). Gardes :
  `tests_process_pipeline…test_a_launch_from_chosen_cards_takes_its_stale_upstream_as_it_is`,
  `tests_process_views…noted_for_its_task_until_any_other_launch`,
  `composer.tests_parts…test_remixing_chosen_stems_never_separates_again` (le cas de #1632).
- *Le curseur sert-il chaque étape ?* Oui par construction : chaque tirage d'étape passe la card
  (`model_choice.py:137,150,166,178` → `auto_model.model_for_task(item=)` →
  `quality_intent_of`, `auto_model.py:585-586`). Mesuré pour la séparation, sur #1859 :
  0 et 50 → `demucs:htdemucs_ft` ; 85 et 100 → `sam-audio-small`.
- *Pourquoi SAM Audio small à 100* : aucun des quatre séparateurs n'a de note en base
  (`benchmark_index` vide) — sans note, c'est la TAILLE qui départage, et SAM Audio est le plus
  gros (11,5 Go contre 1). Il n'est pas meilleur : MVSep note le SAM Audio LARGE à 2,10 / 6,47 /
  7,26 dB (voix, batterie, basse) contre 8,33 / 11,24 / 12,05 pour `htdemucs_ft` (bloc « MVSep »
  du 2026-12-23). Les notes MVSep sont codées (`603d4a61d`, 23 h 52) mais pas encore en base : les
  workers en service datent de 20 h 37. ⏳ Relancer, puis `sync_benchmarks` — d'après la mesure à
  blanc du 23/12, le tirage passe alors à `htdemucs_ft` aux curseurs 85 et 100 aussi.
- *De « meilleurs » SAM Audio* : seul `small` est au catalogue ; `large` (14,9 Go) n'a jamais été
  servi. Au vu des notes ci-dessus, il n'apporterait rien sur les pistes que Demucs sait rendre.

**Propositions de Fabien (même message), ✅ *(relevé du 2026-12-26 : idée confirmée le 24/12 au soir ; le
chantier s'ouvre après les installations de séparateurs.)* à trancher — rien d'écrit** :
- *Demucs par défaut, SAM Audio en complément* pour les seuls instruments que l'utilisateur nomme
  et que Demucs ne rend pas ; jamais deux fois le même instrument par deux modèles, sauf pour une
  évaluation comparative (c'est le plan d'essais, `WAMA_QUALITE §10.12`). Les mesures vont dans ce
  sens. C'est un chantier : une étape `separate` à deux modèles, et sur quel audio passe le
  complément (l'entrée, ou la piste « Autres » de Demucs).
- *Le champ « Pistes à extraire »* : toujours montré, ou seulement sous un modèle qui sépare sur
  demande ? Si le complément ci-dessus est retenu, le champ devient ce qui le DÉCLENCHE (vide :
  Demucs seul) et reste donc toujours montré.
- *Comparer Demucs et le meilleur SAM Audio* sur un même morceau : #1859 (`htdemucs_6s`) et #1632
  (`sam-audio-small`) portent déjà les deux séparations de « Plus d'eau ».

**Paroles de #1632 (et #1859, identiques)** — mesuré dans `…_lyrics_qwen3-asr-1.7b_1632.json` :
`language = 'en'` pour TOUT le morceau, alors que la chanson est en français ; ses 12 premiers mots
(0 → 28,65 s) sont du français entendu en anglais (« Soon our path, the earth cracks… »). Deux
effets : la première ligne est fausse, et « aucun aligneur pour la langue « en » » — les 250 mots
ont une heure ESTIMÉE, alors qu'un aligneur français est au catalogue. La ligne manque dans
« Paroles » ; cause probable, non mesurée : son heure estimée tombe dans une section où la
partition tait la voix (`lyrics.lyrics_from_segments`, `sings`).

⚠ **Corrigé le jour même — ce paragraphe finissait par une « piste » comme si rien n'était fait.**
Les HEURES étaient déjà réglées depuis le 2026-12-04 (`acoustic_alignment.language_to_align` :
l'aligneur se choisit sur la langue du TEXTE ; `ROADMAP`, paroles et sous-titres) : les fichiers
de #1632 (14/11) et #1859 (19/11) datent d'avant, leur étape « Paroles de l'entrée » n'a pas été
relancée. Restait la première ligne, et sa cause est mesurée : Qwen3-ASR redétecte la langue de
CHAQUE tranche de 30 s (l'écoute des paroles ne lui en donnait aucune), alors que la sonde du
transcriber, sur le même audio, n'entend que « fr » (14 fenêtres sûres sur 22, les fenêtres de
l'intro et de la fin sous 0,5).
✅ **Livré le 2026-12-24** : le plan des langues du transcriber se lit sans card
(`transcriber.workers.language_plan`, corps de `_language_plan` ; `language_options`), et l'écoute
commune l'emprunte pour un moteur qui transcrit par passages (`whisper_utils.transcribe_audio(ctx=)`,
passé par `composer.tasks._heard_lyrics`) — le modèle de la sonde est demandé à la route. Essai sur
processeur (carte prise), deux premières tranches de #1859 : en français imposé, texte français et
langue « fr » (« Sous nos pas, la terre craque, les puissants creusent, le ciel se déchire. ») ;
sans langue, la tranche est dite « en » — et, sur la carte le 19/11, écrite en anglais. Gardes :
`tests_language_model_route` (plan sans card, options), `describer.tests_pipeline.
TranscriptionBrickTest` (l'écoute commune), `composer.tests_lyrics` (la tâche passée à l'écoute).
⏳ Relancer « Paroles de l'entrée » sur #1632 et #1859 (geste de Fabien, workers relancés d'abord) :
c'est elle qui donnera la preuve sur la carte, et des heures au mot.
⏳ Limites relevées à la revérification du même jour (relecteur à contexte neuf), non corrigées :
une sonde qui entend DEUX langues laisse le plan en mode multilingue, que Qwen3-ASR ne lit pas (il
redétecte alors par tranche, comme avant) ; un moteur sans plafond de durée ne passe pas par le
plan ; le modèle de la sonde, sans card, est celui du transcriber par défaut et non le tirage de la
tâche ; la sonde est demandée après le chargement du moteur.

**Les deux décisions du 2026-11-19 nées de ce lot** — (a) « auto » qui tire le même modèle ne
périme pas, (b) un amont coûteux ne se rejoue pas sans le demander — sont livrées le 2026-12-24 :
`WAMA_APP_GENERATION_ROUTE §10.6`. Relevé du même soir, en lecture seule : les séparations de
#1632, #2192 et #2193 ont été rendues sous « auto » par `sam-audio-small` ; le tirage « auto » de
`separation_model` rend aujourd'hui `demucs:htdemucs_ft` pour ces trois cards (une photo « auto »
restée « auto » ne périme pas quand le tirage change : inchangé).

**Réponses de Fabien du 2026-12-24 (soir) aux quatre questions de la clôture** :
- *Demucs par défaut, SAM Audio en complément* : **l'idée est confirmée** (« oui, l'idée c'est SAM3
  en complément »), et elle attend : « avant, on termine d'installer tout ce qui peut permettre
  d'améliorer la qualité des séparations ». ⏳ Rien d'écrit ; le chantier (une étape `separate` à
  deux modèles, l'audio que lit le complément) s'ouvre après ces installations.
- *Une étape rendue sur un amont gardé* : tenue à jour, et *le ▶ d'étape d'un lot* : il pose la
  question, l'assistant la tient — livrés, `WAMA_APP_GENERATION_ROUTE §10.6` (« décisions (a) et
  (c) »).
- *Une card piste* : non coupée, elle suit sa source — même grille du temps, et la source
  d'écoute « Card d'origine » pour comparer (`ROUTE §F3b` et la note de la grille, même jour).
  ⏳ Les cards de pistes déjà écrites ne sont pas relancées.
- *L'onglet « Séparation des pistes » de la card* ne montrait rien (un lien vers l'index JSON) :
  le mixeur s'y monte, comme dans la visionneuse (`ROUTE §F3b`). ⏳ Souhait NEUF, à décider : y
  voir aussi la **forme d'onde de chaque piste** (le mixeur n'a que des curseurs de niveau ; aucune
  consignation ne la prévoyait). Restent consignés plus haut et non faits : le mixage rapide par
  potentiomètres depuis l'aperçu d'une partition, le mixeur pour le MIDI.
- *La page de la partition est longue à charger* : côté serveur, la route de données de #1859
  répond en 0,6 à 1,6 s à chaud (34 s d'imports sur un processus froid) ; le reste est dans la
  page (gravure, banques de sons, décodage) ou la charge du processeur — ⏳ non mesuré au navigateur.

### Décisions de Fabien et livraison (2026-11-08, suite de la session ci-dessus)

Décisions : *« SpessaSynth pour 2, FluidSynth oui. Pour 2, on pourrait tester les 2 pour voir ce qui
sonne le mieux et garder le local en fallback si l'accès extérieur est coupé par exemple. Ceinture
et bretelles… »* ; *« on ajoute bien les sources dans le registre des sources »*.

✅ **Livré** (mécanisme `midi_reading` au registre) :
- **Vendorisés par la route des ressources front** (`tools/update_vendors.sh`) : SpessaSynth 4.4.7
  (+ `spessasynth_core` 4.4.9, `fflate` 0.8.3, `stb-vorbis` 0.0.7 — les imports NOMMÉS réécrits vers
  les copies voisines : aucun nom de paquet à résoudre dans la page) ; les banques **GeneralUser GS**
  (épinglée au commit `97049183…` de son dépôt, 32 319 396 octets vérifiés) et **MuseScore_General**
  SF3 (39 900 972 octets) — gitignorées, leurs licences versionnées.
- **Registre des sources** : `jsdelivr` (d'où viennent toutes les ressources front vendorisées, que
  rien ne déclarait), `generaluser_gs` (servie avec l'en-tête CORS : chargeable EN LIGNE),
  `musescore_soundfonts` (sans CORS : locale seulement), `midi_js_soundfonts` (la banque d'abcjs).
- **Une déclaration** : `common/utils/sound_banks.py` (banques, moteur, pin tenu égal à celui du
  script par `tests_sound_banks`), lue par la page et par le serveur.
- **Dans la page** : `wama-midi-player.js` rend la partition MONTRÉE (piste choisie, paroles) en WAV,
  à la demande — SpessaSynth hors temps réel avec une banque (en ligne d'abord, copie locale en
  secours), ou abcjs et sa banque en ligne (repli sur SpessaSynth si l'accès est coupé) ; le rendu
  DIT d'où vient le son. Ce sont des VERSIONS du transport commun (`ctx.addSource`, nouveau geste
  du noyau des surfaces ; le transport reconstruit sa liste et rend une version à la demande) : une
  partition sans audio gagne ses lectures, sur le même axe.
- **Côté serveur** : `common/utils/midi_render.py` (FluidSynth, mêmes banques) et la route
  `…/surface/<app>/<clé>/<pk>/audio/` (lecture de la card exigée) — l'entrée « Audio WAV — <banque> »
  du menu « Exporter » de la partition. FluidSynth est un programme SYSTÈME : `install_wama.sh` le
  vérifie et dit la commande ; ABSENT sur l'hôte jusqu'au soir du 2026-11-08 (le rendu le disait,
  503 — installé ensuite, ci-dessous).
- Gardes : `tests_sound_banks` (déclaration ↔ script, sources, adresses en ligne, scripts de la
  page, rendu serveur, route, et en V8 les lectures proposées et le REPLI en ligne → local —
  contre-épreuve rouge).
- **Vu au navigateur le même soir** (témoin de la page « Éditer la partition », compte de test,
  accès extérieur coupé par la sonde) : les six lectures se rendent (1 à 3 s), GeneralUser GS dit
  « (en ligne) » puis « (copie locale) » une fois coupé, MuseScore « (copie locale) » ; l'export
  serveur répond 503 en le disant (FluidSynth absent). ✗ **Un défaut trouvé et corrigé** : coupé,
  abcjs rendait une lecture MUETTE annoncée « en ligne » — abcjs 6.4.4 avale l'échec d'un lot de
  notes, son `init` se résout `{loaded: [], cached: [], error: []}` ; aucune note obtenue (ou une
  note en `error`) envoie désormais au repli, qui le dit (« … — abcjs injoignable »). Et à la
  revérification, le MIDI d'une partition n'a plus qu'UNE écriture (`WamaMidiPlayer.midiBytes`,
  que l'export de la brique lisait en double). Gardes V8 dans `tests_sound_banks`, contre-épreuves
  rouges.
- **FluidSynth installé (2.3.4) et l'export joué au navigateur** (même soir, même témoin, par le
  menu « Exporter ») : « Audio WAV — GeneralUser GS » rend `partition-<pk>-reduite-generaluser_gs.wav`
  en 0,9 s, « … MuseScore General » en 10 s (banque `.sf3`, compressée, décodée au chargement) —
  stéréo, 44,1 kHz, 16 bits, ~11,2 s, non muets (RMS 1343 et 1103, crête ~8000), « Audio de la
  partition exporté. », aucune erreur console. ✗ **La commande donnée avait échoué** :
  `apt install fluidsynth` nu → 404 sur `libinput10`, `libpcre2-16-0` (index périmé), paquets
  qu'apportent les RECOMMANDÉS (Qt, 41 paquets) ; la commande dite par le rendu et par
  `install_wama.sh` est désormais `apt-get update` puis `install -y --no-install-recommends` (7
  paquets) — `midi_render.INSTALL_COMMAND`, gardée par `tests_sound_banks`.
- **Décision de Fabien (2026-11-09)**, après écoute de deux extraits de quelques notes de piano
  (MuseScore lui a semblé meilleur, insuffisant pour trancher) : *« garder les 2 et pouvoir
  sélectionner l'un et l'autre sur de vrais exemples dans le composer. Si l'un est vraiment
  meilleur, on pourra retirer l'autre. »* Le choix existe : le transport et le menu « Exporter » de
  la page « Éditer la partition » proposent les deux banques.
- **Mesuré sur une vraie partition** (card 880, partition complète, 5 voix, 3 min 33) : ✗ **les
  instruments n'arrivaient pas aux banques, pour deux raisons.** (1) `midi_score` n'écrit
  `%%MIDI program` que depuis `0e631c4cc` : aucune des 23 partitions existantes n'en porte, et la
  chaîne neuve les donne bien (`MuScriptor` écrit ses `program_change`, relu sur sa fonction
  d'écriture). (2) abcjs 6.4.4 écrit tout changement d'instrument sur le canal 0 en dur
  (`setInstrument` : `%C0`) : hors de son propre synthétiseur, la première voix prenait le son du
  dernier instrument et les autres celui du piano — lecture, WAV et `.mid` exporté compris.
  `midiBytes` (l'écriture unique) reporte chacun sur le canal des notes de sa piste
  (`programsOnTheirChannels`, garde V8 + contre-épreuve rouge). Après correction, avec les lignes
  d'instrument ajoutées EN MÉMOIRE (fichiers de la card intacts) : programmes 52, 24, 32, 30 sur
  les canaux 0, 1, 3, 4, batterie sur le 9. Rendus de la page : GeneralUser GS 11 s, MuseScore
  11 s, abcjs 4 s ; serveur : 4,5 s et 10 s. ⚠ abcjs sort environ trois fois plus fort (RMS 10241
  contre 3600), à compenser à l'oreille.
- **Relu à la revérification (2026-11-10)** : abcjs n'a qu'UN instrument par piste, posé en tête
  (`endTrack`), le dernier déclaré l'emporte ; une piste qui n'en déclare aucun hérite de celui de
  la précédente (`startTrack`). Reporter l'instrument sur le canal de la piste suffit donc.
  Écrêtage des rendus FluidSynth de la card 880 au gain 0,8 : GeneralUser GS aucun (crête 31 235),
  MuseScore General 72 échantillons au plafond sur 3 min 40, plus long plateau 7 échantillons :
  négligeable, le gain reste.
- **ABC → MIDI côté serveur (2026-11-10, Fabien : « dans tous les cas, il faut la conversion de
  l'ABC en midi »)** : `midi_render.abc_to_midi` exécute sous V8 (`mini-racer`, librairie déjà
  déclarée) les deux scripts que la brique partition déclare, abcjs et
  `WamaMidiPlayer.midiBytes` : aucune seconde écriture, aucune dépendance neuve. Mesuré sur les 23
  partitions réelles du composer plus la 880 avec ses instruments : 24 MIDI identiques à l'octet à
  ceux de la page, 2 à 3 s pour les 24. Garde `AbcToMidiOnTheServerTest`, cinq contre-épreuves
  rouges. Une partition sans notes est désormais refusée, page comprise : abcjs rendait un fichier
  muet. Aucun appelant encore : l'outil d'assistant attend le verdict sur les banques.
- **La vue ABC d'une partition fournie** (2026-11-10, demande de Fabien, `score_source.abc_view`) : la
  page d'édition lit un MIDI ou un MusicXML par `midi_to_abc` / `musicxml_to_abc`, le fichier fourni
  jamais réécrit ; une correction va dans un `.abc` que le champ désigne ensuite. Sur 22 partitions
  réelles passées en MIDI puis en vue ABC puis rejouées : 21 au même nombre de notes, la 880 complète
  5307 sur 5319, 0,24 s au pire.

⏳ **Reste** : relancer « Partition complète » sur une card pour que sa partition porte ses
instruments (les réduites, à deux voix sans instrument déclaré, restent au piano) ; l'écoute
COMPARÉE sur de vrais exemples, et retirer une banque seulement si l'une l'emporte nettement ; à
part, un chantier distinct (Fabien, 2026-11-09) : de meilleures librairies et instruments
virtuels ; l'outil d'assistant de l'export WAV, qui attend le verdict sur les banques (Fabien,
2026-11-10). *(Corrigé le 2026-11-10 : cette ligne citait aussi une lecture MIDI sur le Reader, jamais
demandée — le Reader reconnaît du texte et de l'écriture.)*

## Veille 2026-11-08 « OCR manuscrit à positions » (demande de Fabien : « veille puis proposition »)

> Besoin : les partitions photographiées portent un titre et des « x3 » ÉCRITS À LA MAIN ; la lecture
> de partition du Reader en tire le titre du lot et les reprises (`score_page.text_roles`), à partir
> d'un OCR qui rend la PLACE du texte (`OCRBackend.read_lines`, capacité `supports_text_positions`).
> Le seul installé, docTR, ne lit que l'imprimé (« Velcome lo Lhe >Row > Cody JoRnSan »). Veille web
> par un agent (sources primaires marquées V, secondaires S, inférences I) — **aucun chiffre n'est une
> mesure WAMA, rien n'est installé**.

| Candidat | Boîtes | Manuscrit | Poids | Licence code / poids | Branchement `read_lines` |
|---|---|---|---|---|---|
| **PaddleOCR-VL-1.6** (0,9 B) | ligne (quadrilatère, jetons `<LOC_n>`, S) ; pas de mot | non dit sur la carte (V) ; « repérage amélioré » en 1.6 (V) | `PaddlePaddle/PaddleOCR-VL-1.6` (+ GGUF) | Apache-2.0 / Apache-2.0 (V) | invite `Spotting:` + lecture des LOC ; ⚠ transformers ≥ 5 (V) contre l'épinglage `<5` (`requirements.txt:99`) ; voie Ollama (`glm_ocr_backend` sert déjà les GGUF) à mesurer : les jetons LOC survivent-ils au GGUF ? (I) |
| **PP-OCRv5 en ONNX (RapidOCR)** | ligne (polygone, V) et mot (`return_word_box`, S) | en retrait des multimodaux sur l'anglais manuscrit (V, rapport technique) | `PaddlePaddle/PP-OCRv5_server_det_onnx` / `…_rec_onnx` (~85 Mo, S) | Apache-2.0 (I pour les ONNX) | natif, forme de docTR ; onnxruntime-gpu déjà au venv (patch n°10) |
| Détecteur docTR + **TrOCR-large-handwritten** | lignes/mots de docTR (installé) | IAM ligne CER ≈ 2,9 (S) ; formulaires scannés, pas des photos | `microsoft/trocr-large-handwritten` (558 M) | MIT (S) | deux étages ; hallucine sur un recadrage sans texte (une portée) (I) |
| HunyuanOCR | ligne, en texte (S) | catégorie manuscrite à son banc (S) | `tencent/HunyuanOCR` | licence communautaire Tencent (V) — clause territoriale à lire | lecture du texte ; 1.5 exige vLLM ≥ 0.25.1 / CUDA 13 (V) |
| Qwen3-VL 4B/8B | ancrage relatif (V), pas de mode OCR à boîtes | lit l'écriture (I) | `Qwen/Qwen3-VL-8B-Instruct` | Apache-2.0 (V) | JSON à analyser ; ancrage faible mesuré sur la génération 2.5 (S) |
| Florence-2-large | quadrilatères (V) | aucune preuve (V) | `microsoft/Florence-2-large` | MIT (V) | natif, `trust_remote_code` |
| Surya 2.x, Kraken | lignes (V) | Surya : « mieux servi par l'API hébergée » (V) ; Kraken : manuscrits historiques (S) | Surya au Hub ; Kraken sur Zenodo (pas une origine de la route) | Apache / OpenRAIL-M ; Apache / CC-BY | moyen |

Écartés : Chandra-2 (boîtes non documentées, OpenRAIL-M), dots.ocr (boîtes par bloc), GutenOCR-7B
(cc-by-nc, pas de manuscrit annoncé) ; aucun modèle docTR de reconnaissance manuscrite au Hub.

**Proposition (à trancher par Fabien)** : (1) **PaddleOCR-VL-1.6 en mode `Spotting:`** — seul à réunir
une lecture VLM de l'écriture et des boîtes de ligne natives, Apache-2.0, 1 B, déjà cité par copisteria
comme l'OCR « qui écrit les mêmes boîtes » ; préalable : mesurer par la voie Ollama que ses boîtes
sortent (sinon la voie transformers est une décision de venv). (2) **PP-OCRv5 ONNX** en voie sûre :
boîtes ligne et mot natives, < 100 Mo, mais faible sur le cursif — utile pour les « x3 », pas pour un
titre manuscrit. Combinaison possible (I) : le détecteur donne les boîtes, PaddleOCR-VL relit chaque
recadrage. **Préalable commun : un banc sur les six photos de Fabien (`claude/tabs/`) avant tout choix.**

**Banc du 2026-11-09 (« oui pour le banc », Fabien)** — PaddleOCR-VL-1.6, le GGUF OFFICIEL
(`PaddlePaddle/PaddleOCR-VL-1.6-GGUF`, projecteur `mmproj` compris : le dépôt tiers essayé le 10/10 n'en
avait pas, d'où les modèles « aveugles »), installé PAR LA ROUTE (`install_model` sur la proposition,
variante désignée → ligne `ollama:hf.co/PaddlePaddle/PaddleOCR-VL-1.6-GGUF:latest`, 1,8 Go), servi par
Ollama 0.40.13, client commun `llm_chat`. Les six photos mises d'aplomb par la glu (`score_page.level_page`).
MESURES WAMA :
- **Texte manuscrit : net progrès.** Page 1 entière, invite `OCR:` : « Welcome to the show - Code Johnson »,
  « ×3 ×3 ×2 » (docTR : « Velcome lo Lhe >Row > Cody JoRnSan », un seul « XZ »). Page 2 manuscrite (un
  seul « ×3 ») : réponse VIDE, à trois tailles d'image.
- **Imprimé** : titre, compositeur, légende de batterie lus ; en `OCR:` une page part en boucle sur des
  numéros de mesure inventés (6 → 55) ; `Spotting:` ne boucle pas.
- **Aucune position** : `Spotting:` rend les lignes SANS leurs jetons `<LOC_n>` — Ollama les retire de la
  sortie. L'auteur documente le mode par llama.cpp (`llama-server` + métadonnée `image_max_pixels` posée
  dans le `mmproj`) ou transformers ≥ 5 : ni l'un ni l'autre n'est dans WAMA (`requirements.txt:99`).
- **docTR place, PaddleOCR-VL relit le recadrage** (proposition de la veille, mesurée) : titre manuscrit
  → « Welcome to the show, Cody Johnson » (1,5 s), « XZ » → « ×2 », « X3 » → « ×3 » (0,1 s chacun) ; un
  « ×3 » dont docTR coupe la boîte (« X ») reste perdu (« x. »). La relecture ne rattrape pas ce que
  docTR ne DÉTECTE pas (page 2 : aucune ligne).
- Durée : < 1 s par page entière une fois chargé (9,7 s au premier appel).

**Proposition (à trancher)** : ⏳ `decision:ocr-relecture-par-recadrage` (a) la relecture par recadrage — docTR garde la place, un OCR plus fort
(PaddleOCR-VL par Ollama, déjà installé) relit les lignes de TÊTE et les comptes de passages ; un mécanisme
de l'OCR à positions (`ocr_process`), pas du Reader. (b) Les positions natives de PaddleOCR-VL
(détection comprise, page 2) demandent un moteur llama.cpp ou transformers ≥ 5 : décision de venv/route.
La ligne installée reste au catalogue en attendant ; elle se retire par le bouton si (a) est écarté.
↳ *(relevé du 2026-12-26 : la voie (b) n'est plus bloquée par le venv depuis le 07/12 (`775f2ba5c`) ; le
choix (a) ou (b) reste à Fabien.)*

## Session du 2026-11-10 (nuit) : la prospection ne remonte pas toujours le MEILLEUR de la famille (constat mesuré, chantier ouvert)

Fabien, à propos d'ACE-Step : *« en refaisant la recherche telle que tu l'as faite, il a bien trouvé
le bon modèle : acestep-v15-sft. Donc […] si je ne précise pas suffisamment ma recherche, je
(l'utilisateur) risque d'installer un moins bon modèle que le meilleur qui pourrait tenir en vram.
Ce sera un chantier à consigner […] y aurait-il des leviers pour améliorer la prospection dans ce
sens ? »* Sa recherche « ACE-Step » a rendu `Comfy-Org/ACE-Step-1.5` (58,8 Go, 75,8 Go de VRAM
estimés — ne tient pas) en canonique, et des GGUF de `Serveurperso/ACE-Step-1.5-GGUF` en options ;
aucun des dépôts officiels `ACE-Step/acestep-v15-{sft,base,xl-sft,xl-base}`.

**Mesuré dans le code** :
- la recherche (`prospector.seed_hf_search`) : une requête plein texte, `sort='downloads'`,
  `limit=10`, et les 5 premiers retenus (`max_retenus`) qui passent la tâche installable, le
  « pas déjà installé » et le plancher de poids ;
- les options d'installation (`install_options`) : poids pleins + variantes QUANTISÉES du même
  modèle (`quantized_variants` : nom, puis marqueur de quantisation), recommandation = la plus
  précise qui tient sur la carte (`recommended_option`) ;
- les successeurs (`hf_successor`, nocturne) : le `new_version` que l'AUTEUR déclare.
Rien ne cherche la FAMILLE de l'auteur (ses variantes base / SFT / XL, dépôts frères et non
quantisations), et aucun signal de qualité n'ordonne les membres d'une famille : le tri par
téléchargements fait gagner les reconditionnements.

**Leviers proposés** (rien d'écrit — à décider), chacun sur une brique existante :
1. **Remonter à l'officiel** : un reconditionnement déclare souvent `base_model` sur sa carte —
   la chaîne qu'`analyze_license` suit déjà pour hériter d'une licence ; proposer l'original de
   l'auteur plutôt que le repack (⚠ à vérifier sur la carte de `Comfy-Org/ACE-Step-1.5`).
2. **Regrouper au lieu d'empiler** : les reconditionnements d'un même modèle (`names_the_same_model`)
   deviennent des OPTIONS de sa proposition, au lieu d'occuper chacun une des 5 places.
3. **La famille officielle dans les options** : les membres de la COLLECTION de l'auteur sur le Hub
   (ACE-Step : `ACE-Step/ace-step-15`, citée par chaque carte) entrent dans `install_options`, avec
   poids, VRAM et « tient / ne tient pas » ; la recommandation désigne le plus grand membre de
   l'auteur qui tient sur la carte — ce qui répond à une demande approximative.
4. **La limite (5)** ne se relève qu'après 2 et 3 : sans regroupement, plus de places = plus de
   reconditionnements.
5. **Savoir si l'on a atteint le meilleur** : la couverture de la collection de l'auteur (membres
   qui tiennent / membres proposés), et l'indice de qualité du catalogue là où un banc existe
   (`benchmark_sync`) ; la musique n'a pas de banc — l'auteur publie sa table de qualité sur ses
   cartes (« Model Zoo »), pas lisible par machine.

✅ *(relevé du 2026-12-26 : livré le 11/11 (`cc97e5852`, `seed_hf_family_upgrades`), « Prospecter »
propose le meilleur membre de la famille.)* **Chantier (Fabien)** : vérifier, pour chaque modèle
INSTALLÉ, si un membre de sa famille
officielle (collection, `new_version`) de meilleure qualité tient sur la carte, et le PROPOSER en
remplacement — décision humaine, remplacement par `succession.supersede`. Peu de cas attendus ;
ACE-Step en est un (turbo installé, SFT / XL-SFT plus fidèles).

**Question ouverte, liée — relier une VARIANTE à la ligne principale** : les variantes d'ACE-Step ne
portent que leur DiT ; VAE, encodeur et modèle de langage sont ceux de `ACE-Step/Ace-Step1.5`, déjà
installé. Deux mécanismes existent : la **dorsale** (`base_model`, né pour les LoRA : la dorsale
s'installe d'abord, sa désinstallation prévient — `model_readiness`, `rows_depending_on`) — rien en
double, mais la relation décrit aujourd'hui un adaptateur ; le **dépôt frère** (composant `repo`,
`component_repos`, né pour le VAE de YuE2) — tel quel, mais il rangerait le dépôt principal (9 Go)
à côté de chaque variante. ✅ *(relevé du 2026-12-26 : dorsale choisie dans la nuit du 10 au 11/11
(ci-dessous).)* Décision de Fabien. En attendant : `acestep-v15-sft` est INSTALLÉE
(par la route : `scout` → « Installer »), sa proposition d'anatomie (rôle `model`, 0 refus) reste en
file et n'est PAS validable — rôle du DiT nommé `dit` au lieu de `diffusion_transformer` (le rôle
n'aligne pas les noms sur une ligne existante du même moteur : manque de la route), composants du
dépôt principal absents ; le contrôle mécanique ne reconnaît pas un dépôt nommé dans une TABLE du
code vendorisé (`SUBMODEL_REGISTRY`), seulement dans une constante. Le `scout` de l'XL-SFT a buté sur
une limite du Hub (429, pendant le téléchargement de la SFT) : à relancer.

### Suite (nuit du 10 au 11/11) — la DORSALE tranchée, les leviers livrés, deux d'entre eux corrigés par la mesure

Fabien : *« Dorsale, et lance tous les leviers que tu proposes. »*

**La dorsale, de bout en bout** (✅) :
- rôle `model` — trois faits mécaniques neufs (`wama-dev-ai/role_utils.py`) : `vendor_names_repo` lit
  aussi les VALEURS d'une table de module (`SUBMODEL_REGISTRY[acestep-v15-sft]`) ;
  `enforce_backbone_from_siblings` aligne le nom de rôle d'un composant sur celui qu'une ligne
  INSTALLÉE du même moteur donne au même poids (même nom de fichier ET même `architectures` dans la
  `config.json` du dossier — le nom seul ne départage pas, trois composants d'ACE-Step s'appellent
  `model.safetensors` ; une correspondance non unique ne renomme rien), puis pose
  `identity.base_model` (relation `finetune`) quand UNE seule ligne du moteur couvre les rôles qui
  manquent. Branchés dans `run_model_manifest.enforce_facts`, après l'anatomie lue par le moteur.
  Mesuré avant d'écrire : sur tous les moteurs vendorisés, les tables ne nomment que des lignes
  d'ACE-Step dans son propre moteur (le piège SheetSage2 reste fermé).
- relancé sur la SFT (job `20261110-230127-ea0d0c`, Albert gemma-4-31b) : moteur `ace_step_1_5`
  posé par la table, `transformer` → `diffusion_transformer`, `latent` → `silence_latent`, dorsale
  `ACE-Step/Ace-Step1.5` (`finetune`), 0 erreur de validation. ⏳ Valider (Fabien) ; l'ANCIENNE
  proposition de la SFT (rôle `dit`, sans dorsale) est à rejeter.
- exécution — `model_components.component_paths(clé, with_backbone=True)` prend chez la dorsale les
  rôles que la variante ne porte pas, les siens primant ;
- empreinte — `memory_manager.replacing_weights` : une variante qui porte un rôle de sa dorsale le
  REMPLACE (son DiT, pas deux) ; `model_footprint_gb` et `resource_governor.chosen_precision` pèsent
  l'anatomie fusionnée (un adaptateur, sans rôle commun, s'ajoute toujours). Sans cela la SFT
  annonçait le DiT turbo ET le sien.

**Les leviers** :
1. ✅ **Remonter à l'original** — `prospector.repack_original` : un reconditionnement (autre auteur,
   portant le NOM complet de l'original — la relation `quantized` seule ne suffit pas, règle de
   `provenance.quantized_base_identity`) est remplacé par l'original que sa carte déclare ; un affinage, un adaptateur ou une fusion restent eux-mêmes ; un dépôt
   DÉSIGNÉ est gardé. Rapporté (`climbed`) par la page et par `search_models`.
2. ✅ **Regrouper** — un second reconditionnement d'un retenu ne prend pas de place (`grouped`) : il
   est l'une de ses options (`quantized_variants`, marqueur `comfy` compris).
3. 🔄 **La famille dans les options — corrigé par la mesure** : (a) la collection citée par les cartes
   (`ACE-Step/ace-step-15`) n'est pas lisible (401) et la seule collection de l'auteur ne porte que
   les XL ; la fiche de la SFT 2 Md cite base/SFT/principale, celle de la XL cite les XL et les
   modèles de langage. `family_members` prend donc ce que l'auteur RELIE (liens de sa fiche ∪ ses
   collections qui contiennent le modèle ou un dépôt cité), restreint à ses dépôts de la MÊME tâche,
   sans quantisations ni reconditionnements d'un membre (`…-xl-sft-diffusers`) — ce que l'auteur dit,
   pas un inventaire. (b) **La taille ne classe PAS les membres** : la SFT (DiT seul, 4,8 Go) pèse
   moins que la ligne turbo (9 Go, LM et VAE compris) — « le plus grand qui tient » aurait recommandé
   le turbo. Les membres sont des options `kind: 'family'`, montrées avec poids et « tient »,
   JAMAIS recommandées (`recommended_option`) ; installer l'un les range sous SON nom
   (`spec_for_choice`). Lus une fois, gardés (`prospect['family']`) ; `needs_variant_choice` et la
   garde d'installation ne les lisent pas (`with_family=False`).
4. ✅ **La limite** — 20 dépôts lus pour 5 modèles DISTINCTS retenus (page et `search_models`).
5. ✅ **La couverture** — `install_options()['family']` : `members`, `installed`, `offered`,
   `fitting`, `read` (faux = le Hub n'a pas répondu) ; exposée par `get_install_options`.

✅ **Le chantier de Fabien, en source de « Prospecter »** — `seed_hf_family_upgrades` (sœur de
`seed_hf_successors`, rôle `hf:family`) : pour chaque modèle INSTALLÉ, les membres de sa famille non
installés qui tiennent sur la carte deviennent des candidats `update` (confiance 0,5 contre 0,9 au
successeur : l'auteur les relie sans dire lequel remplace l'autre), UNE proposition par membre avec
toutes ses origines ; le jury de prospection, qui lit la fiche de l'auteur (son « Model Zoo »), juge
le meilleur ; installer = l'ancien sort des choix (`supersede_after_install`), ses poids restent.
Une lecture échouée ne retire rien (la garde l'a prouvé : une première version gardait UNE origine
et perdait la proposition d'un modèle non relu).

Gardes : `tests_dev_ai_bridge` (`VendorEngineFromSourcesTest`, `BackboneFromEngineSiblingsTest`),
`tests_vram_peaks.AdapterFootprintTest`, `tests_vram_wait.PrecisionChosenByTheGovernorTest`,
`tests_github_install`, `tests_named_search.ARepackClimbsToItsOriginalTest`,
`tests_install_recommendation` (famille offerte jamais recommandée, `family_members`),
`tests_prospection_sources.FamilyUpgradeCandidatesTest` — chacune prouvée par une mutation (rouge
exigé, obtenu).

**Deux manques de route comblés en chemin** :
- la XL-SFT (installée par la route, install n° 74, 18,6 Go) déclare la MÊME architecture que le DiT
  principal (mesuré : `config.json` → `AceStepConditionGenerationModel`) mais publie ses poids en
  quatre morceaux : l'alignement par nom de fichier ne la voyait pas. À défaut du même nom, même
  architecture ET même format suffisent — toujours à correspondance unique (un `Qwen3Model` ne
  bouge pas) ;
- le rôle `task` (corrections du backend, consigne `wama-dev-ai/outputs/task_spec_ace_step_backend.md`
  — la surface plafonne une consigne à 500 caractères sur une ligne, `dev_tools.MAX_VALUE_CHARS` :
  une consigne longue passe par un fichier que le rôle LIT sous `outputs/`, jamais écrit par lui) a
  rendu 9 édits tous refusés : le modèle recopiait la gouttière de numérotation (`    2| …`) dans
  `old`. `run_task.without_gutter` la retire quand TOUTES les lignes la portent et que le texte brut
  est introuvable (garde `tests_dev_ai_task_role`) ; rejoué, 8 édits sur 9 passaient, le 9ᵉ
  recopiait mal une docstring (refus légitime) ; relancé, 7 sur 9 (la même docstring, une
  gouttière à moitié recopiée). Le rôle `task` reçoit donc, comme `model` et `backend`, UNE reprise
  sur ses refus, gardée si elle est moins refusée (`run_task.reprise_on_checks`).

### Suite (même nuit) — le backend corrigé par la route, les exemples, le retrait sans piège

- ✅ Rôle `model` de la XL-SFT : moteur par la table, rôles alignés malgré ses poids en quatre
  morceaux, dorsale posée, 0 erreur ; les deux propositions VALIDÉES par Fabien. La tâche de la SFT
  corrigée en `text-to-music` par la voie prévue (extraction courante → `write_back`, garde de
  pertes NON forcée : elle refusait tant que le backend ne servait pas la SFT, ses `requires` se
  dérivant du backend qui la sert) ; corpus des deux régénéré (`corpus.follow`). Cause : la
  recherche ne demandait pas les tags au Hub (`SEARCH_EXPAND`, corrigé).
- ✅ Backend corrigé par le rôle `task` : 4 passages distants (gemma-4-31b, ILaaS/Albert) refusés
  par les contrôles — le modèle perdait chaque fois la guillemet fermante d'une docstring —, puis
  `ollama:qwen3.8` en local, verdict clean du premier coup. Deux défauts trouvés à la RELECTURE,
  que les contrôles ne voient pas, corrigés à la consigne puis repassés : les réglages de la card
  lus à plat (le composer les passe ainsi, les aides communes lisent `options` — idiome
  `audiocraft_backend.py:216`) et `model_id=None` (`KeyError`). Garde :
  `tests_seed_top_p.TheEngineUsesThemTest` (trois cas, trois mutations rouges).
- ✅ Précision déclarée (`load_precisions`, BF16 sur le DiT) : la XL-SFT publie son DiT en F32 et
  le moteur le charge en BF16 — le gouverneur la pesait 27,9 Go (fichiers), elle en demande 14,17.
- ✅ Exemples par le COMPOSER, depuis le compte de Fabien (outil `compose_music`, même prompt
  « warm acoustic guitar ballad… », 30 s) : turbo (card 1446) et SFT (card 1447) — 30,0 s stéréo
  48 kHz, signal présent ; le journal du worker montre la SFT chargée comme telle et ses 50 pas.
- ✅ Retrait d'un modèle, reprise de sa dorsale (Fabien : « il ne faut pas laisser de piège ») :
  désinstallée, la turbo REVENAIT dans les choix dès qu'une génération SFT réinstallait sa dorsale
  (`restore_withdrawn`, à la demande et en fin d'installation). Désormais la route la réinstalle
  par la voie `backbone` et la laisse retirée ; « Installer » sur la ligne présente l'y rend. Sans
  téléchargement, la SUCCESSION (`supersede_model`, commande seule aujourd'hui) retire un modèle
  des choix en gardant ses poids. Garde : `tests_uninstall_withdraws` (quatre branches, quatre
  mutations rouges).

✅ *(relevé du 2026-12-26 : workers relancés et XL-SFT jouée le 11/11 (`773b22a33`).)* **Attend la
relance des workers (geste de Fabien)** — ils tournent avec le code chargé à leur
démarrage (le 10/11 au soir) : l'ancien `memory_manager` additionne la dorsale (SFT pesée 13,8 Go
au lieu de 9,34, XL-SFT 27,9) et l'ancien backend n'a pas la précision BF16. Après la relance :
1. relancer la XL-SFT (`start_composer(generation_id=1448)`) ;
2. la PREUVE réelle du retrait : désinstaller la turbo (avec confirmation), lancer une génération
   SFT, vérifier que la ligne principale se réinstalle par la voie `backbone` et reste hors des
   choix, puis l'y rendre par « Installer » (≈ 9,4 Go retéléchargés).
⏳ Une incidence mesurée au passage : mon rôle `task` lancé en LOCAL pendant les générations a pris
la carte (`qwen3.8`, ~18 Go) et fait échouer la SFT une première fois — `local_llm_guard` n'a pas
attendu (« mode dépannage éteint : aucune attente »). Un rôle local ne devrait pas se lancer
pendant qu'une card génère : à confronter au gouverneur.
⏳ **Chantier (dette de ma main)** : la règle « UNE reprise, gardée si moins refusée » vit
désormais en TROIS copies — `run_backend.py:448-456`, `run_model_manifest.py:203-223`,
`run_task.reprise_on_checks` — : à ramener à une brique de `role_utils`, leurs gardes
(`ModelRoleTakesOneRepriseOnTheVerdictTest`, `BackendRoleTakesOneRepriseOnItsChecksTest`,
`tests_dev_ai_task_role`) faisant foi.
Assumés, déclarés : `_HUB_LINK` (tous les liens d'une fiche, collections comprises) à côté de
`named_repo` (une requête collée, ancrée au début) ; `role_utils._component_architecture` lit
l'`architectures` du dossier LOCAL d'un composant, les trois autres lecteurs la racine d'un dépôt
pour son moteur.

### Suite (11/11, après la relance) — la preuve du retrait jouée, deux défauts qu'elle a montrés

- ✅ **Preuve réelle, trois temps.** (A) la turbo `huggingface:ACE-Step/Ace-Step1.5` refuse d'abord
  sa désinstallation en nommant ses dépendants, puis part sur confirmation (événement 75, 9,4 Go
  libérés, `withdrawn`). (B) une génération SFT (card 1482, chantée, 45 s) réinstalle la dorsale
  par la voie `backbone` (24 fichiers vérifiés contre le Hub) : la ligne est installée,
  `is_available=False`, exclusion `backbone_only`, absente des choix, « Rendre aux choix »
  proposé ; la card sort un WAV de 45,0 s stéréo 48 kHz. (C) `install_model` sur la ligne la rend
  aux choix sans rien télécharger (`restored`). La XL-SFT (card 1448) est sortie avant.
- ✅ **Onze installations du même modèle en parallèle** — vu pendant B (événements 76 à 86). La
  tâche qui attend sa dorsale redemande l'installation à chaque tour (30 s) ; la garde « déjà en
  cours » de `request_install` ne lisait que l'avancement que la tâche publie en DÉMARRANT, donc
  rien tant qu'elle attendait un worker. Deux installations ont échoué sur les fichiers que les
  autres écrivaient, quatre n'ont jamais été prises. Corrigé au seul point d'envoi
  (`dispatch_install` publie « en attente d'un worker… » sous l'id de la tâche, que
  `progression_en_cours` tient pour vivante tant qu'elle est PENDING). Garde :
  `tests.RouteUniqueDInstallationTest.test_a_second_request_joins_an_install_still_waiting_for_a_worker`
  (mutation rouge).
- ✅ **La card réussie disait encore « Installation … en cours »** : le message d'une attente
  (`ServiceNotReady`) restait dans `error_message`. Le squelette le vide au succès (sauf si la glu
  l'a écrit), comme le report pour VRAM le faisait déjà. Garde :
  `tests_task_skeleton_contract.test_a_success_after_a_wait_keeps_no_trace_of_the_wait` (toutes
  les apps du squelette, mutation rouge sur 10).

## Veille 2026-11-11 « effets sonores de trottinettes pour une expérience sous Unreal » — discussion EXTERNE, avec avis

> **Origine** : une discussion de Fabien avec un autre assistant, collée en session le 2026-11-11
> pour être reprise à froid. Rien n'est lancé ; ce qui suit RÉSUME ses affirmations (non
> vérifiées ici), puis donne un avis critique. Les chiffres sont ceux du constructeur, relayés.

**Ce qu'elle affirme.** (1) Aucun modèle de texte vers audio ne donne le contrôle voulu (vitesse,
accélération, Doppler selon la trajectoire) : la dynamique est « cuite » dans le clip. (2) Mieux
qu'AudioGen, deux candidats : **Stable Audio 3** (Stability AI, mai 2026 ; Small-SFX, Small-Music et
Medium en poids ouverts, Large par API ; rapport technique arXiv 2605.17991 : Medium FAD 0,369 /
CLAP 0,369 contre 0,501 / 0,263 pour Stable Audio Open sur des clips BBC de 5 s ; licence
« Community », gratuite sous 1 M$ de revenus) et **MOSS-SoundEffect v2.0** (OpenMOSS, mai 2026 ;
48 kHz, jusqu'à 30 s, scènes urbaines, 1,3 Md de paramètres, Apache 2.0, aucun banc indépendant).
AudioGen et MMAudio sont sous CC-BY-NC 4.0. (3) Le contrôle temporel (PicoAudio2) place des
événements mais gère mal les chevauchements ; les modèles spatiaux à sources mobiles (SonicMotion,
Ambisonique, ~15° d'erreur ; PhysWave) sont de la recherche hors ligne ; la vidéo vers audio
(HunyuanVideo-Foley, MMAudio) synchronise bien mais contrôle peu. (4) Architecture recommandée :
générer des sources SÈCHES (fond de ville en boucle sans trottinettes ; par signature, moteur et
roulement à vitesse constante, de près, à plusieurs régimes), puis piloter la dynamique dans Unreal
par MetaSounds (vitesse → hauteur et niveau de roulement ; accélération → charge ; distance et
direction → atténuation, Doppler, binaural pour le piéton). Paquet « Simple Engine Sound »
(granulaire piloté par le régime) ; un vieux fil du forum Unreal dit le Doppler simple en Blueprint
et un mapping « truqué » souvent meilleur que la physique. Littérature : thèse de York sur
l'auralisation de passages de véhicules (synthèse roulement + propulsion). Elle proposait un
script d'A/B AudioGen / Stable Audio 3 / MOSS sur une dizaine de prompts.
Sources citées : arxiv.org/html/2605.17991v1 (Stable Audio 3), huggingface.co/OpenMOSS-Team/MOSS-SoundEffect-v2.0,
arxiv.org/html/2509.00683 (PicoAudio2), arxiv.org/html/2507.07318 (SonicMotion),
etheses.whiterose.ac.uk/28802 (thèse de York), forums.unrealengine.com/t/audio-engine-thread/87288/24,
plus trois blogs relais (MarkTechPost, Boppy, 8frame) et la fiche de Stable Audio Open (openlaboratory.com).

**Avis (Claude, 2026-11-11).**
- ✅ **L'architecture est la bonne** : la dynamique d'une expérience doit SUIVRE la trajectoire
  simulée et rester reproductible ; un clip généré ne le peut pas. Le Doppler est de la physique
  déterministe (ligne à retard variable, f' = f·c/(c − v·cosθ)) : aucun modèle n'y est utile.
- ⚠ **Le contexte de Fabien manque à la discussion.** C'est une expérience de RECHERCHE
  universitaire, sans exploitation commerciale : la licence CC-BY-NC d'AudioGen n'y est pas un
  défaut éliminatoire, contrairement à ce qu'elle laisse entendre. Le choix de licence reste celui
  de Fabien (`LICENSING.md`) ; à vérifier sur les fiches elles-mêmes, pas sur les blogs cités :
  la licence Community de Stability porte aussi des conditions (attribution, enregistrement), et
  une licence de code et une licence de poids peuvent différer (MOSS).
- ⚠ **Un chiffre suspect** : FAD 0,369 ET CLAP 0,369 pour le Medium — deux métriques différentes à
  la même valeur ressemblent à une erreur de recopie. À lire dans le rapport avant de citer. Et un
  banc du constructeur n'est pas une mesure WAMA.
- ⚠ **Une trottinette électrique n'a pas de « moteur » au sens thermique.** Sa signature est un
  sifflement TONAL du moteur électrique, de fréquence proportionnelle à la vitesse de roue, plus le
  roulement des petites roues dures sur le revêtement (souvent dominant) et des cliquetis.
  « Charge moteur » et « régimes » sont un vocabulaire de moteur thermique : à reformuler en
  vitesse de roue, courant (accélération → amplitude du sifflement) et revêtement. La question d'un
  son d'alerte (type AVAS) pour la perception du piéton n'est pas abordée.
- ⚠ **Ce qui manque pour une expérience perceptive** : calibrer le niveau de restitution (dB SPL),
  des sources bouclables sans couture, une fréquence d'échantillonnage unique (48 kHz), et surtout
  une RÉFÉRENCE RÉELLE : enregistrer quelques trottinettes donne à la fois la validité écologique et
  l'étalon contre lequel juger les sons générés (un A/B entre modèles ne dit pas lequel est vrai).
  La synthèse granulaire à partir d'enregistrements réels est une alternative sérieuse à la
  génération.
- ⚠ Le fil du forum Unreal est ancien (antérieur à MetaSounds) : à revérifier sur UE 5.x, qui
  porte peut-être déjà le Doppler dans ses réglages d'atténuation.

**Ce que WAMA en ferait, par sa route (rien de lancé — décisions de Fabien).**
1. **AudioGen est déjà au catalogue** (`composer:audiogen-medium`, `wama/composer/utils/model_config.py`) :
   c'est la référence de l'A/B. Les candidats entrent par la PROSPECTION (manifeste → backend au
   contrat par le rôle `backend` → validation), pas par un script à côté : l'A/B devient des cards
   du Composer au même prompt, un modèle par card, écoutées par Fabien.
2. **Les sources sèches à plusieurs vitesses sont un PLAN D'EXPÉRIENCE** (prompt × vitesse ×
   modèle) : le kind `dataset` porte `axes[]` (A1/A5 livrées, `WAMA_APPRENTISSAGE.md §3`).
3. **Idée inter-mondes, à confronter** : les TRAJECTOIRES mesurées par le Cam Analyzer (Lab)
   pourraient piloter une auralisation hors ligne (Doppler, atténuation, vitesse de roue) — une
   fonction déterministe du monde Data, pour des stimuli reproductibles hors Unreal. Le temps réel
   reste dans Unreal ; WAMA y livre les sources.

## Session du 2026-11-11 : la route ne proposait pas les poids d'origine de FLUX 3 — trois trous, éprouvés par l'assistant

Fabien : *« Est-ce que les poids installés GGUF de flux-3 correspondent à la meilleure version que
l'on peut faire tourner ici ? […] Peux-tu éprouver la route et voir s'il y a mieux ? »* Éprouvé par
les outils de l'assistant (`search_models` « flux-3-image-klein », puis `get_install_options` sur
chaque proposition). Installé : `unsloth/flux-3-image-klein-GGUF`, un fichier, le TRANSFORMEUR seul
en BF16 (aucune réduction, aucun encodeur, aucun VAE, aucun moteur déclaré). L'officiel
`black-forest-labs/flux-3-image-klein` (diffusers, accès sous licence) n'était jamais proposé, et
pour `…-klein-base` la recommandation retombait sur un GGUF de même précision.

1. ✅ **« Déjà chez nous » comptait un composant que rien n'exécute comme le modèle entier.** La
   règle « une quantification EST son modèle » (`AIModel.quantized_base`, 2026-10-27) a été écrite
   pour un GGUF tiré par Ollama, qui EST le modèle entier. Un GGUF tiré par le Hub peut n'en être
   qu'un composant. `prospector.catalogue_repos` ne compte plus le modèle d'origine d'une ligne
   POSITIVEMENT sans route d'exécution — le verdict de la plateforme, `backend_missing`. L'identité
   (`hub_repos`, lue par le banc et les fiches) ne change pas. Mesuré avant/après sur le catalogue :
   82 → 80 dépôts installés, exactement `black-forest-labs/flux-3-image-klein` et
   `Comfy-Org/Fibo-2.0` (un GGUF Fibo partiel), rien d'autre.
2. ✅ **La pesée ne reconnaissait pas un pipeline diffusers MODULAIRE.** `_split_pipeline` ne lisait
   que `model_index.json` ; l'officiel ne porte que `modular_model_index.json`
   (le `config_name` de `ModularPipeline` dans diffusers 0.37, lu dans le module installé).
   Sa copie monofichier de tête (11,1 Go) était pesée en composant de plus, et ses précisions
   publiées sous `variants/fp8r/` et `variants/nvfp4/` en un composant « variants ». Les deux index
   (`model_installer.DIFFUSERS_PIPELINE_INDEXES`) ; et la règle « diffusers ne lit que
   `<rôle>/<fichier>` », que l'anatomie appliquait déjà (`_set_aside_reason`, sous un composant
   réclamé seulement — sa propre docstring la disait générale), vaut maintenant pour les deux
   lecteurs. 40,0 Go → **18,9 Go** (encodeur 8,3, transformeur 10,3, VAE 0,3). Mesuré avant/après :
   aucune des 51 lignes installées ne change ; le « vae de 44 Go » de LTX, que la docstring disait
   non traité, retombe à 2,3 Go ; FLUX.2 et Mochi inchangés.
3. ✅ **La recommandation pesait les poids pleins au DÉPÔT** (limite connue depuis le 29/10, plus
   haut : « le poids des poids pleins est celui du DÉPÔT entier ») : 40,3 Go × 1,2 = 51,9 Go, « ne
   tient pas ». Les poids pleins se pèsent maintenant comme le lancement les pèsera : la cascade
   commune (`memory_manager.model_footprint_gb`) sur le poids PAR COMPOSANT, relevé une fois et
   gardé par le lecteur que le jury employait déjà (`prospect_agents._attach_weights` →
   `components_for_spec`) — le pic de la stratégie que son moteur sait appliquer (`OFFLOADS`, comme
   la garde `task_skeleton._vram_need`), la somme quand aucun backend ne le sert encore ; les fichiers
   ou une mesure seulement (un préréglage de famille ne dit rien d'un candidat). Faute de relevé, et
   pour une variante, l'estimation commune (poids × 1,2), dernier étage de la même cascade.
   ⚠ La MARGE n'a pas bougé : `fits_alone` juge sans elle, comme la garde (a) du squelette ;
   `chosen_precision` l'ajoute — la question « une seule marge » reste au `ROADMAP §Gouvernance` (b).

4. ✅ **Ramené à la revérification — la même décision écrite une seconde fois.** « Ce dépôt
   tient-il sur la carte ? » se prenait aussi pour les MEMBRES de la famille d'un modèle
   (`seed_hf_family_upgrades` : un membre jugé « ne tient pas » n'est jamais proposé, en silence ;
   les options `kind: 'family'` de la page), avec « dépôt × 1,2 ». Une règle, `_repo_vram_gb` :
   la somme des composants lus dans l'inventaire déjà relevé (`components_of_files`, aucune requête
   de plus — `_siblings` sert le poids ET la VRAM), l'estimation commune en dernier recours. Une
   famille lue avant ce jour ne porte pas ce chiffre et s'estime comme avant.

**Rejoué par l'assistant après correction** : `search_models` remonte du GGUF à l'officiel
(`climbed`), et `get_install_options` recommande les **poids pleins officiels** des deux dépôts
(18,9 Go, « tient »). ⚠ Un Hub muet n'écrit aucun relevé (vu une fois sur `…-klein-base`, rejoué :
relevé fait).

Gardes, chacune prouvée par une mutation (rouge exigé, obtenu, fichier restauré à l'empreinte) :
`tests_platform_ref_only.QuantizedBaseTest.test_a_quantized_component_nothing_runs_is_not_its_canonical_model`,
`tests_anatomy.AnatomyGapsTest.test_both_readers_of_a_pipeline_set_aside_its_root_copy_and_what_lies_deeper`
(trois mutations : index modulaire, pesée, anatomie), `tests_install_recommendation`
(`…weighed_by_their_components…`, `…peak_of_the_strategy…`, `…components_are_read_once…`,
`…member_is_shown_with_the_peak_of_its_components`), `tests_prospection_sources.FamilyUpgradeCandidatesTest.test_a_member_is_judged_on_its_components_not_on_its_repository`.

**Ce qui reste — décisions de Fabien** : (a) accepter la licence des deux dépôts officiels sur le
Hub (le jeton est présent ; ils répondent 403 tant qu'elle ne l'est pas), puis installer par la
route ; (b) FLUX 3 ne tourne qu'avec diffusers 0.42, dont la migration du venv partagé casse à
l'import Qwen3-ASR, Qwen3-TTS, VibeVoice et Coqui XTTS (sonde superposée au venv, mesurée le
2026-11-11, `ROADMAP §Gouvernance i`) ; (c) la découverte d'un pipeline modulaire installé
(`model_registry`, moteur dérivé de `model_index.json` seul) et son chargement sont du chantier
FLUX 3, pas de la prospection.

## Session du 2026-11-17 : Fluid Speech Pro par la route — un échec réseau, un moteur faux, une installation muette, un backend complété

Fabien a installé `FluidVoice-Labs/fluid-speech-pro` depuis le model manager (recherche ciblée). La
1ʳᵉ tentative a échoué, la 2ᵉ a réussi ; l'assistant, appelé à vérifier, est tombé en « Erreur
réseau ». Demande : *« vérifie tout ça […] la route d'installation des modèles doit être
opérationnelle. Tous les problèmes doivent y être corrigés »*. Ce que la lecture des journaux et du
code a établi, et ce qui a été comblé DANS la route :

| constat (la ligne qui le fonde) | comblé |
|---|---|
| 1ʳᵉ installation : `LocalEntryNotFoundError` en 0,9 s, avant tout fichier (`celery-default.log`, 20:41:40) — le Hub n'a pas répondu, la librairie a cherché une copie locale ; la même demande, 3 min plus tard, a tiré les 17 fichiers. Aucun pilote ne reprenait une panne passagère ; trois boucles de reprise vivaient ailleurs, chacune à sa façon | brique commune `common/utils/network_retry.py` (ce qui se reprend — connexion, `LocalEntryNotFoundError`, 408/425/429/5xx — et jamais 401/403/404 ; 10 s puis 30 s, ou le `Retry-After` plafonné) ; adoptée par CHAQUE pilote (`model_installer.retrying` : hf, `download_asset` pour github/yolo/files, ollama ; la mesure dit l'attente, une reprise ne recompte pas ses octets), par la lecture du Hub de la prospection (`_hub_call`, d'où la vérification d'empreinte) et de l'API GitHub (`github_release`), et par `asr_eval_corpus` |
| L'assistant (Albert) a appelé `dev_reload_web` sur « je relance gunicorn » : `pkill -HUP -f 'gunicorn wama.wsgi'` atteignait AUSSI les workers — les quatre morts du signal à 21:40:09 (`gunicorn-error.log`), la réponse coupée | `dev_reload_web` RETIRÉ (`7bac7b4c2` puis ce palier) : il doublait `control_service` (service `web`), contre la décision du 2026-11-11 (« uniquement pour l'admin ») et sans confirmation. Une seule voie de relance pour l'assistant ; garde : aucun code de WAMA ne signale un processus par son nom |
| Le moteur posé était `transformers` (`[engines] … dérivé du snapshot (ParakeetForTDT)`) : une classe de transformers 5.23 en développement, absente de la 4.57 installée. Le dépôt publie l'archive `.nemo` ET ce portage ; deux formats, donc aucune preuve par le format, et la signature `config.json` l'emportait. C'est le ⏳ du 2026-10-01 (« vérifier `library_name` contre la librairie réellement installée ») | `model_registry` : une classe que le transformers installé ne porte pas ne PROUVE plus `transformers` (comme le code distant depuis le 01/10) ; un format de poids qui prouve un moteur prend le relais ; un moteur réfuté au catalogue est REMPLACÉ par celui que le disque prouve. Mesuré sur les 120 lignes installées, ancienne règle contre nouvelle : 5 verdicts changent, 2 lignes bougent au catalogue — Fluid Speech (`nemo`) et PP-DocLayoutV3 (`transformers` retiré : aucun backend, sa classe absente du venv — il passe pour ce qu'il est, inexécutable) |
| L'installation s'est dite « terminée » sans qu'aucun moteur exécute le modèle ; l'étape suivante n'était dite qu'après un « Valider » (`views._integration_next_step`). Aucune tâche de génération de backend n'a été lancée : la route ne lance AUCUN rôle seule (`prospect_models` : « toute intégration reste soumise à acceptation admin ») | `model_installer.integration_steps` (← `plan_model_integration`, la seule qui dise l'étape) : la fin d'une installation la porte au journal (`InstallEvent.detail['integration']`), à la notification et au message de la page (`remaining`) ; « Valider » lit la même |
| Le backend NeMo ne servait pas ce modèle : `model_id_for` aurait chargé PARAKEET à sa place, et le chargement ordinaire refuse le bloc de plus (`encoder.fv_insert`) | `NemoASRBackend.SUPPORTED_MODELS` : l'entrée du modèle (clé de catalogue, comme LinTO) ; `_restore_fluid_speech` réécrit d'après le chargeur publié par l'auteur — jamais exécuté depuis le snapshot — : restauration sans ses clés, bloc posé après le sous-échantillonnage, chargement STRICT |
| Le MODE PROPRE (texte édité, sans répétitions ni mots de remplissage), adaptateur de rang faible dans le même point de contrôle, n'était déclaré nulle part | décision de Fabien : un réglage du transcriber. Capacité `supports_clean_mode` — fausse pour tout moteur de transcription (`SpeechToTextBackend`), vraie pour le modèle que le moteur nomme (`SUPPORTED_MODELS[…]['capabilities']`, lu par `apply_engine_flags`, nouvelle règle « par modèle » `MODEL_FLAGS`) ; champ `Transcript.clean_mode` (migration 0032, `db_default`), schéma `params.py` (grisé par `cap_from` hors de ce modèle, périme la transcription), configuration d'évaluation (`config_params`) ; le moteur pose ou retire l'adaptateur EN PLACE d'une card à l'autre |
| Sous le moteur `nemo`, la transcription a UN backend, qui ne sert que les modèles qu'il nomme (contrat liant) : un modèle `nemo` non nommé est refusé, et `plan_model_integration` aurait renvoyé au rôle `backend` — qui écrit un module NEUF, un second backend NeMo | `backend_inventory.engine_candidates` (le filtre des candidats, extrait de `resolve_entry`) ; le plan dit alors « déjà servi par NemoASRBackend : l'ajouter à son `SUPPORTED_MODELS` » quand ce backend est UNIQUE (entre plusieurs, le rôle reste le geste) ; le skill de l'assistant le dit aussi |
| La même question « transformers exécute-t-il cette classe ? » avait deux lectures : `role_utils.transformers_class_known` (`dir()`, sans import) et `hasattr` dans la découverte | une seule, `model_registry.transformers_class_known`, que le rôle emprunte |

**Éprouvé.** Le rôle `model` (Albert) a joué la route : `transformers` RETIRÉ (classes absentes), `nemo` PROPOSÉ, anatomie « un composant `model` = `fluid-speech-pro.nemo` », 0 refus — proposition n° 39 en attente du « Valider ». Le backend, sur le PROCESSEUR, sur l'extrait de parole de l'essai de la route (`backend_proposals.smoke_speech_clip`, SUMM-RE 004c, 26 s, référence verbatim) : chargé (250 s, lecture de 2,6 Go à travers `/mnt/d` ; Parakeet 143 s), segments ordonnés et dans l'extrait, **WER 31,7 %** ; mode propre **44,6 %** face à une référence verbatim — il retire aussi du contenu (« il va falloir aller vite ») et écrit « le plus sensibilité » ; une passe verbatim après lui rend le même texte qu'avant. Parakeet v3 sur le même extrait : parti en anglais, 93 %. **Fidélité** : le chargeur de l'auteur, exécuté à part (Python nu, hors de WAMA, comme oracle), rend des textes IDENTIQUES aux nôtres, verbatim et propre : le comportement du mode propre en français est celui du modèle (« le style des références de SPGISpeech », anglais). Un extrait n'est pas une mesure : la mesure est le banc ci-dessous.

⚠ **Code servi à moitié.** Un processus de worker a chargé le nouveau `model_sync` (import paresseux) avec l'ancien `model_capabilities` : « `apply_engine_flags() takes 2 positional arguments but 3 were given` », la synchro périodique saute les lignes (aucune donnée perdue) jusqu'à la relance de gunicorn et des workers — qui est de toute façon ce qui sert le modèle et le réglage.

⏳ **Reste** : le manifeste proposé par le rôle `model` attend le « Valider » d'un administrateur (anatomie : l'archive `.nemo` seule — le portage `model.safetensors`, 2,5 Go, est un doublon que le venv n'exécute pas) ; la mesure WAMA en français (`asr_eval_corpus`, workers relancés) ; les évaluations publiées du modèle (`.eval_results` : Open ASR anglais, moyenne 5,43, auto-déclarée) n'entrent dans aucune source de `benchmark_sync` — ni lui ni Parakeet v3 ne sont au classement agrégé du Hub.

## Session du 2026-12-02 : Voice Isolator par la card puis par l'assistant — la chaîne relue de bout en bout

> Demande de Fabien : « J'ai voulu installer un nouveau modèle depuis la page model manager en
> cliquant sur installer sur la card du modèle après prospection. L'installation ne suit pas la
> route. […] J'aimerais que tu analyses tous les problèmes, à la fois dans la chaîne d'installation
> et dans les capacités de l'assistant à régler les problèmes. […] dans la prospection, je dois
> indiquer précisément le nom du modèle avec les tirets aux bons endroits, sinon il ne trouve
> rien. » Modèle : `huggingface:inworld/voice-isolator` (moteur `inworld-voice-isolation`).
> Quatre relectures en lecture seule, chaque constat confronté au code ; l'état final mesuré dans
> un processus neuf.

### Ce qui s'est passé, mesuré

| moment | fait | trace |
|---|---|---|
| clic « Installer » | les poids se téléchargent, le candidat `proposed:hf:…` devient `huggingface:…` ; rien n'est dit AVANT le clic de ce qui restera (manifeste, backend, librairie, glu) | `wama/model_manager/views.py:1830-1888`, `model_installer.py:2008`, `:2251-2259` |
| fin d'installation | l'étape suivante est dite (`integration_steps`), UNE étape, en toast si la page suivait l'installation, au vocabulaire de l'assistant, sans bouton | `model_installer.py:2952-2977`, `install_history.py:64-70`, `index.html:1413-1421` |
| rôle `backend` lancé avec `proposed:hf:…` | « absent du catalogue » : la clé candidate n'existe plus après l'installation, et l'entrée d'un rôle ne résout aucune clé | `run_backend.py:370-372`, `dev_tools.py:552` |
| rôle `backend` avant `model` | refusé APRÈS lancement ; l'outil qui dit l'étape existe (`plan_model_integration`) mais aucune consigne de l'assistant ne le nomme | `run_backend.py:376-380`, `tool_api.py:2832`, `prompt_skills/assistant-dev.md:45-52` |
| rôle `backend`, relais | un fournisseur distant coupe → la SOURCE entière est notée en panne 180 s → repli en dur sur `ollama`, sans modèle local de niveau → refus dont le texte conseille d'« ouvrir Albert » à un compte qui l'a | `role_utils.py:1421-1446`, `:1376`, `source_quota.py:48`, `development_models.py:238-246` |
| « Valider » le backend | module écrit ; le moteur reste « sans backend installé » | deux causes, ci-dessous |
| `install_library` par l'assistant | `pip install inworld-voice-isolation==1.0.0` SANS `--no-deps` ni contrainte ; pip satisfait l'épingle de torch et RÉTROGRADE `nvidia-nccl-cu12` 2.30.4 → 2.27.5 (le piège consigné à `requirements_linux.txt:18-23`) ; `libnccl.so.2` réécrit sur place sous 16 processus qui le tenaient mappé → `ImportError: 5: cannot open shared object file` dans tout processus neuf | `model_installer.py:3099-3104`, `:3300-3312`, `logs/wama.log:8388`, `:8487` |
| redémarrage du service web | le verdict ne change pas | seconde cause ci-dessous |

**Pourquoi le moteur restait « sans backend installé » — deux causes empilées.**
1. Les moteurs déclarés étaient mémorisés pour la vie du processus (`backend_inventory._ENGINES_CACHE`),
   et la porte prévue pour les oublier (`manager.invalidate_engine_cache`) ne le faisait pas.
   ✅ Corrigé ce jour : `forget_declared_engines`, appelée par la porte, et un témoin partagé que
   les autres processus relisent au plus une fois par minute (garde `tests_file_cache`).
2. Le backend validé déclare `REQUIRED_PACKAGES = ["inworld-voice-isolation"]` — le nom de la
   DISTRIBUTION — alors que le paquet s'importe `inworld` : `find_spec` ne le trouve pas, le moteur
   est tenu pour non exécutable dans un processus neuf aussi (mesuré : `missing_packages()` =
   `['inworld-voice-isolation']`, `find_spec('inworld')` vrai). Le contrôle d'une proposition ne
   vérifie que la FORME de cette liste (`backend_proposals.py:301-302`). Et la route dit alors une
   étape FAUSSE : « ajouter le modèle au SUPPORTED_MODELS de InworldVoiceIsolatorBackend, qui ne
   nomme pas ce modèle » — il le nomme. ✅ *(relevé du 2026-12-26 : corrigé le 03/12 (`5060491b2`).)* non
   corrigé (voir « Reste »).

**Réparation du venv** (décision de Fabien, option 1) : `libnccl.so.2` a reçu un inode neuf, sur
place — copie dans le même dossier, empreinte vérifiée contre le `RECORD`, puis remplacement ; un
seul fichier, rien hors du venv ; `import torch` répond (2.9.1+cu128, GPU vu). ⚠ Le venv porte
désormais nccl **2.27.5**, la version que torch épingle, et non plus la 2.30.4 d'avant : ✅ gardée
le 2026-12-02 sur mesure (« NCCL 2.27.5 ou 2.30.4 — mesuré », plus bas ; relevé du 2026-12-26).

### Les trous de la chaîne, du plus grave au moins grave

1. **Une installation de librairie peut déplacer le socle sans le dire.** La simulation existe
   (`simuler_installation`, `pip --dry-run`, qui rend `retrogradations`) mais ne tourne que dans la
   branche PLAN ; l'installation réelle va droit à pip ; l'outil de l'assistant ne l'impose pas ;
   le rôle `librarian` classe « satisfaites » des dépendances dont il ne suit pas les épingles
   (`role_utils.py:768-776`) et ne pose donc pas `no_deps`. Douze manifestes portent `no_deps`,
   chacun posé à la main après une simulation.
2. **pip réécrit sur place des fichiers que les services tiennent en mémoire.** La doctrine « aucune
   écriture sur place » tient pour les patches (`apply_patches.write_replacing`), pas pour pip. Rien
   ne dit non plus qu'il faut relancer les workers après une installation.
3. **Aucune chaîne pour un modèle.** Chaque rôle attend un « continue » humain ; `repo_app` enchaîne
   pour une APP, rien d'équivalent pour un modèle (`dev_tools.ROLES`).
4. **La route s'arrête avant l'usage.** `plan_model_integration` rend UNE étape, ne connaît ni la
   glu ni l'app, et dit « rien à faire » dès que le moteur est servi. Son étape « librairie » d'un
   modèle à backend est un texte à trou (`ensure_backend_deps(<classe du backend>)`), hors de la
   route `install_library`.
5. **Un backend se valide sans avoir été exécuté** quand sa tâche n'a pas d'essai : `audio-enhance`
   n'est pas dans `TASK_CONTRACTS`, donc pas de smoke (`backend_proposals.py:394-396`).
6. **L'Enhancer ne route pas l'audio par la clé du modèle.** `run_audio_enhancement` choisit entre
   deux moteurs écrits en dur (`audio_enhancer.py:576-590`) : un troisième modèle `audio-enhance`
   choisi au select serait exécuté par Resemble. La branche média, elle, passe par `backend_for_key`.
7. **Rien au clic « Installer »**, et un message de fin fugace (ci-dessus).
8. **Le manifeste de la librairie n'est pas entré au corpus** : l'export a échoué sur un import
   tardif d'un nom qu'un fichier modifié à chaud venait de recevoir (`left_the_corpus_q`,
   `logs/wama.log:8281`) — un processus démarré avant une modification non commitée.

### Ce que l'assistant a bien fait, et ses faux pas

Bien : il a séparé le mesuré du déduit, demandé l'accord avant chaque écriture, trouvé seul le cache
des moteurs (constat juste). Faux pas, avec ce qui existait déjà :
- la clé `proposed:` réutilisée après l'installation — `plan_model_integration` accepte un dépôt nu
  et rend la clé ; `similar_model_keys` existe mais n'est pas branché sur les rôles ;
- `backend` avant `model` — l'outil de plan est exposé, aucune consigne ne le nomme ;
- la voie « vendor » affirmée sans lecture — la consigne lui dit qu'il n'a pas accès aux fichiers
  (`assistant-dev.md:25-27`) alors qu'un administrateur a `dev_read_code`, `dev_search_code`, `dev_git` ;
- `install_library` sans `simulate` d'abord — le docstring le conseille, rien ne l'impose ;
- « pas de ROUTES » attribué au backend — c'est une mention de l'app, pas du modèle ;
- le redémarrage présenté comme la solution — le verdict n'a pas été relu dans un processus neuf ;
- la limite de 8 appels par tour (`MAX_TOOL_ITERATIONS`) : les actions prévues et non lancées ne
  sont gardées nulle part.

### La recherche approximative — ✅ corrigée ce jour

Mesuré au journal : « voice isolator » rendait 20 dépôts du Hub, dont 8 reconditionnements de
`inworld/voice-isolator`, TOUS écartés ; « voice-isolator » créait 5 candidats. La désignation
d'un dépôt était une égalité au caractère près (`seed_hf_search._designated`). Elle compare
désormais les noms NUS (`prospector.bare_name`, la règle que `names_the_same_model` appliquait
déjà) : espaces, tirets, soulignés, casse, organisation tapée avec un espace. Un nom plus long que
la saisie reste une recherche, pas une désignation (les contre-épreuves existantes tiennent). Ce
que la recherche écarte est DIT avec sa raison (`left_out`), à la page et à l'assistant ; l'original
d'un lot de reconditionnements est lu une fois. Un point d'entrée unique : la page, l'assistant
(`search_models`) et `pull_model` y passent tous. ⏳ Non couvert : une faute de frappe ou un nom de
projet absent de l'identifiant quand le Hub ne rend rien (il faudrait rejouer la requête en
variantes — à mesurer, quota 429) ; le filtre du catalogue de la page (`index.html:2452`) et
`list_ai_models`, qui ne trouvent pas une écriture collée.

### Reste — dans l'ordre proposé, décisions de Fabien

1. **Garde à l'installation d'une librairie** : simuler dans la branche réelle et REFUSER quand un
   paquet déjà installé changerait de version (la librairie elle-même exceptée), en nommant le
   remède (`constraints.no_deps` ou `constraints.pip` au manifeste) ; la même simulation dans le
   rôle `librarian` ; le plan dans le résumé de l'accord demandé par l'assistant ; la sortie de pip
   au journal. ✅ *(relevé du 2026-12-26 : refus net, livré le 02/12 (`fe606c90b`) et étendu le 09/12 à
   toute exigence rompue (`bf622552a`).)* décision : refuser net, ou demander un accord explicite par
   paquet déplacé.
2. **Plus d'écriture sur place** d'un fichier que les services tiennent, et la relance dite après
   une installation. ⏳ à concevoir (pip n'offre pas de remplacement atomique : installer dans un
   environnement à part, ou arrêter les services le temps de l'installation).
3. **Le backend de Voice Isolator** : `REQUIRED_PACKAGES` au nom importable, sa docstring fausse,
   et un contrôle « nom importable » dans `backend_proposals.check_source` — À FAIRE AVEC le point
   6, sinon le modèle deviendrait proposable et serait exécuté par Resemble.
4. **Une chaîne `repo_model`** (le patron de `repo_app`) et une route qui rend TOUTES les étapes
   restantes, glu et app comprises ; l'étape lue AVANT le clic « Installer » et gardée sur la card.
5. **Un essai par tâche** avant de valider un backend (`audio-enhance` dans `TASK_CONTRACTS`, son
   smoke).
6. **La route audio de l'Enhancer par `backend_for_key`**, comme sa branche média.
7. **L'assistant** : nommer `plan_model_integration` dans ses consignes (avant tout rôle, après
   chaque Valider), résoudre la clé à l'entrée de `dev_run_role`, corriger la ligne « pas d'accès
   aux fichiers », `simulate` d'abord, dire au relais la vraie raison, garder ce qui restait à lancer.
8. **Le skill demandé par Fabien** : la check-list de la route (clé → plan → poids → manifeste →
   librairie simulée → backend → relance → app qui le tire → essai par une vraie card), lue par
   l'assistant ET jouée à la fin d'une installation depuis la card — une fois la route stabilisée.
9. Ré-exporter au corpus le manifeste `library` d'`inworld-voice-isolation`.

### Suite (même jour, soir) — la route réparée : garde du venv, moteur audio par le modèle, backend remplaçable

> Fabien : « Pour 2, la simulation existe déjà pour les librairies. Il faut juste le porter
> clairement dans la route d'installation d'une librairie. […] il ne doit pas y avoir de moteurs
> écrits en dur. Les modèles connaissent leurs moteurs et les apps tirent les modèles. […] on
> répare et on complète la route, puis on teste et on éprouve la route. Aucune correction manuelle. »

**NCCL 2.27.5 ou 2.30.4 — mesuré.** `libtorch_cuda.so` est le SEUL binaire du venv lié à libnccl,
et les 34 symboles NCCL qu'il attend sont tous fournis par la 2.27.5 (la version pour laquelle
torch 2.9.1+cu128 est construit, et qu'il épingle). La 2.30.4 venait de l'extra facultatif
`tensorflow[and-cuda]` (`>=2.27.7`) ; TensorFlow ne lie pas libnccl, il la charge à la demande
pour un calcul réparti sur plusieurs GPU (`GetNcclDsoHandle`) — la machine en a un, et aucun code
de WAMA n'appelle de calcul distribué (seuls des scripts d'entraînement de moteurs vendorisés en
parlent). Depuis la relance de 20:14, les 16 processus tiennent la 2.27.5 sans erreur au journal ;
deux chargements réels sur GPU passent (DeepFilterNet, le moteur de transcription). ⏳ un
traitement complet par une card reste à rejouer (le scénario a échoué sur le délai de sa page,
machine chargée). Conséquence qui PÈSE pour garder la 2.27.5 : l'écart 2.30.4 ↔ épingle de torch
était le piège consigné six fois (toute installation qui résolvait torch voulait rétrograder) ;
le venv aligné, la simulation de la même installation ne déplace plus rien. Revenir à 2.30.4
rouvrirait le piège, et réécrirait encore `libnccl.so.2` sous les services.

**✅ La garde du venv, dans l'exécuteur unique** (`model_installer.pip_install_packages`) : la
simulation (`simuler_installation`) est jouée AVANT pip, pour toute installation réelle ; ce qui
déplacerait un paquet déjà installé — la librairie demandée exceptée — est REFUSÉ, paquets et
remède nommés (`moved_refusal`). La page, l'assistant et `manage.py install_library` y passent.
Le journal garde ce que pip a réellement écrit. `ensure_backend_deps`, second chemin d'installation
sans appelant, est retiré (R275). Le rôle `librarian` CALCULE la contrainte par la même simulation
(`settle_library_constraints` : rien ; `no_deps` quand la librairie n'apporte aucun paquet neuf ;
sinon les versions figées ; sinon une décision humaine, dite) et marque alors le manifeste autoré.

**✅ Le verdict dit la bonne raison.** « moteur sans backend installé » confondait « aucun backend
ne déclare ce moteur » et « un backend le déclare, ses paquets ne s'importent pas »
(`manager.engine_missing_packages`) ; le plan d'intégration en tire l'étape LIBRAIRIE, par la
route (`_engine_library_gesture`), et ne renvoie plus à un backend qui existe.

**✅ Une proposition de backend se contrôle mieux, et se REMPLACE.** `REQUIRED_PACKAGES` doit
porter des noms d'IMPORT (`import_name`). Le rôle `backend` reçoit les faits de la librairie pip
du moteur (`pip_engine_material` : nom d'import mesuré sur le paquet installé, usage publié, code
de tête, fonctions qui téléchargent) — il n'avait que le snapshot des poids. Un backend que la
route a écrit se remplace par une nouvelle proposition validée (`route_written` : le module porte
encore le texte de la proposition appliquée ; l'ancienne passe `SUPERSEDED`) ; un module écrit ou
retouché à la main n'est jamais écrasé. La page le dit avant la décision.

**✅ La restauration audio passe par le modèle.** Contrat `audio-enhance`
(`audio_enhancement_base.AudioEnhancementBackend`, non liant tant que le catalogue n'est pas
mesuré), porte unique par la clé (`restore_audio` → `backend_instance_for_key` → `run_contract`),
les deux moteurs sur le contrat, leurs réglages aux noms du schéma. L'Enhancer, le prétraitement
du transcriber, le converter et le scénario nocturne l'empruntent ; « ce modèle a un réglage de
qualité » se lit sur la méthode de travail de son backend (`reads_quality`). Le contrat a son essai
(`_smoke_audio_enhancement` : un extrait de parole réelle, fichier rendu, audible, de la durée de
l'entrée). Deux noms de transition restent dans `audio_enhancer.py` jusqu'à la relance.

**Reste, dans l'ordre.**
1. Relancer WAMA (code neuf du web et des workers), retirer les deux noms de transition.
2. Voice Isolator PAR LA ROUTE : manifeste de sa librairie au corpus, rôle `backend` rejoué sur le
   contrat (sa proposition remplace le backend fautif), « Valider » par un administrateur,
   relance, essai par une vraie card de l'Enhancer.
3. Le plan d'intégration rend TOUTES les étapes restantes (glu et app comprises), lu au clic
   « Installer » et gardé sur la card ; chaîne `repo_model` ; l'installation d'une app neuve par
   la même route (`install_requirements` lit le corpus, pas le brouillon, et ne dit rien des backends).
4. Un essai refusé ou non joué pèse sur « Valider » ; essais manquants (TTS, OCR, `detect`,
   séparation, `audio-to-midi`, `image-to-score`).
5. Le contrat `audio-enhance` liant, après mesure ; `upscale_image_file` (image du converter),
   même nature de reste ; jumelle `enhancer_01` et manifeste d'app à régénérer.
6. Le critère de conformité `backend_routes` ne voit pas un moteur en dur derrière une route.
7. Consignes de l'assistant, puis le skill.

### Suite du 2026-12-03 — la route ÉPROUVÉE sur Voice Isolator, et ce qu'elle a fait corriger

> Règle tenue : aucune correction manuelle. Chaque échec du rôle `backend` a été lu, sa CAUSE
> corrigée dans la route, puis le rôle relancé — quatre passages. Le dernier a rendu une
> proposition dont l'essai passe (`backend_huggingface__inworld~voice-isolator_2026-12-03_02-56.json` :
> 6,0 s restituées pour 6,0 s d'entrée, 3,0 s sous la coupe de l'essai, 48 kHz, audible).
> **Elle attend « Valider »** (un administrateur) : elle remplacera le backend fautif.

| ce que le passage a montré | ce qui a été corrigé dans la route |
|---|---|
| Albert coupe la requête, le relais tombe sur le local et sert « ouvrez Albert dans votre profil » à un compte qui l'a ouvert | `role_utils._relay` dit ce qui s'est passé (fournisseur coupé, aucun autre du niveau) ; le rôle se lance en matière réduite (`--compact`) |
| le backend fautif servi au rôle comme voisin à imiter, puis compté comme RIVAL de la proposition qui le remplace | exclu des voisins (`run_backend`), et du vivier de `simulate_resolution` quand la route l'a écrit (`route_written`) |
| `load()` reçoit l'identifiant du modèle, le rôle y passait la clé de catalogue (« absent du catalogue ») ; un DOSSIER passé là où la classe veut le fichier du point de contrôle | la demande le dit en clair ; la librairie du moteur est servie par son API PUBLIQUE (`run_backend.public_api`, AST) : ce que son `__init__` réexporte d'abord, fonctions avant classes — par tranches de fichier, le constructeur de la classe à appeler (ligne 226) n'arrivait jamais |
| la proposition passait son essai et LEVAIT dès qu'une card était coupée (un argument inventé à la brique de coupe) | l'essai de restauration joue la coupe du contrat (`restored_under_cut`, deux plages, durée gardée attendue) ; le contrat cite la signature exacte de `decode_kept` et dit quoi faire sans coupe |
| « TypeError: 'NoneType' object is not iterable » ne désignait rien : la reprise du rôle changeait autre chose | l'erreur d'un essai dit la ligne du module proposé, son texte et la fonction qui a levé (`failure_text`, les 13 essais) — la reprise suivante a corrigé du premier coup |
| le rôle relancé laissait trois propositions du même module à la file | UNE proposition par module, la plus récente (`pending`) ; « Valider » sur une plus ancienne dit pourquoi (`refusals`) — la règle d'un manifeste redéposé |
| les deux moteurs historiques se chargent dans `enhance` ; un backend écrit au contrat (`load()` puis `enhance()`) aurait levé « non chargé » à la première card | la porte `restore_audio` charge le modèle (`load(<identifiant>)`, idempotent), comme l'essai |

**✅ Preuve en service (2026-12-03, 10 h 45, WAMA relancé à 01:01).** Trois scénarios réels sur
GPU passent sous NCCL 2.27.5 : `enhancer.deepfilternet_load`, `transcriber.asr_load`, et
`enhancer.audio.processing` — une card audio traitée de bout en bout par l'Enhancer, donc par la
porte du modèle (`restore_audio`). Le point laissé ouvert la veille est clos.

**✅ Le plan rend la route ENTIÈRE.** `tool_api.MODEL_ROUTE` : poids, manifeste (anatomie et
moteur), librairie du moteur, backend, essai du backend, app qui le propose. `plan_model_integration`
rend `route` (chaque étape : fait, pas fait, ou non mesurable — jamais « faux » sur la seule foi
des selects : mesuré sur les 152 modèles installés, 21 que leur moteur sert ne sont tirés par aucun
select, une brique les charge) et `remaining`. Dit au clic « Installer » (ce que le téléchargement
ne fait pas), à la fin d'une installation, après un « Valider », et par le marcheur d'app : chaque
modèle requis porte ce qui reste de SA route (`install_requirements`, `not_usable`). La chaîne
« dépôt → app » lit de même tout ce que son BROUILLON requiert (`requirements_left`), plus la seule
librairie de son dépôt. L'essai du backend validé est une étape : validé sans exécution, ou en
échec, il reste dû. Des paquets que le backend NOMME MAL (un nom de distribution dans
`REQUIRED_PACKAGES`) laissent le backend dû, pas la librairie : la route lit si la librairie du
moteur est installée avant de dire laquelle des deux étapes reste.

**Reste, dans l'ordre.**
1. « Valider » la proposition de Voice Isolator (administrateur), relancer WAMA, l'éprouver par une
   vraie card de l'Enhancer ; retirer alors les deux noms de transition d'`audio_enhancer.py`.
2. ~~⏳ Décision de Fabien : un essai en ÉCHEC doit-il REFUSER « Valider » ?~~ ✅ DÉCIDÉ ET
   CÂBLÉ le 2026-12-03 : un essai qui a tourné et échoué refuse « Valider » ; un essai qui n'a pas
   pu tourner laisse passer, dit sur la page ; un essai réussi mais d'AVANT ce que l'essai du
   contrat joue aujourd'hui ne vaut plus (`backend_proposals.trial_refusal`, `SMOKE_MARKS`). La
   route lit le même verdict : l'essai reste dû et le plan renvoie au rôle `backend`.
   **Vécu le jour même** : la page (code d'avant la relance) montrait cinq propositions du même
   module ; trois ont été validées de la plus récente à la plus ancienne, chacune remplaçant la
   précédente — celle de 02 h 49, essai en échec, a été écrite un instant, et celle de 02 h 43
   est restée en place (essai d'avant la coupe : elle lève sur une card coupée). Les deux règles
   (une proposition par module, l'essai qui barre) l'auraient empêché ; le rôle est relancé.
3. La suite gardée SUR LA CARD du modèle (aujourd'hui : dite à l'installation, à la validation et
   par le plan) ; chaîne `repo_model` (prospection → poids → manifeste → librairie → backend en
   une tâche, comme `repo_app`).
4. Essais manquants (TTS, OCR, `detect`, séparation, `audio-to-midi`, `image-to-score`) ; la coupe
   n'est jouée que par l'essai audio.
5. Le contrat `audio-enhance` liant — MESURÉ le 2026-12-03 : trois modèles de la tâche sont
   installés ; `enhancer:deepfilternet` et `enhancer:resemble` sont servis par une classe du
   contrat, `huggingface:inworld/voice-isolator` par le backend fautif, hors contrat
   (`BaseModelBackend`). Le contrat se rend liant APRÈS le « Valider » de sa proposition (qui est
   au contrat) : rien d'installé ne restera alors hors contrat. Puis `upscale_image_file` ;
   jumelle `enhancer_01` et manifeste d'app à régénérer ; critère `backend_routes` aveugle à un
   moteur en dur.
6. ~~Consignes de l'assistant, puis le skill de la route.~~ ✅ le même jour : les consignes
   `assistant-dev` et `assistant-models` font LIRE la route (`plan_model_integration`, toute la
   liste `remaining` dite à l'utilisateur, `install_library` simulé d'abord, la proposition et
   son essai lus par `dev_read_output`) ; un rôle lancé sur un modèle reçoit sa clé EXACTE ou
   n'est pas lancé (`dev_tools.catalog_argument`, candidates nommées) et rend ce qui reste de la
   route ; skill `/route-modele` (candidat), avec son script rejouable.
7. Les noms de transition d'`audio_enhancer.py` ne se retirent pas à la relance, contrairement à
   ce qu'écrivait la section du soir : les jumelles `enhancer_01` et `converter_01` (glu copiée à
   leur naissance) les appellent encore — à retirer quand elles sont régénérées. La tolérance de
   l'option `engine` dans la route audio de l'Enhancer, elle, est retirée (WAMA relancé à 01:01).
8. ✅ Supervision, « Sortie de rôle à appliquer » (question de Fabien, 2026-12-03 : « comment je
   sais ce que ça fait concrètement ? ») : chaque ligne dit ce que sa commande FERAIT — quoi, dans
   quel fichier, de quelle app, et la commande complète — par la lecture des gardes de la commande
   elle-même (`dev_tools.ROLES[…]['explains']` : `app_sandbox.glue_plan`, `dev_tools.task_output_plan`).
   Une sortie que sa commande refuserait n'est plus montrée. Mesuré : les trois lignes en attente
   étaient inapplicables (deux glus d'août écrites pour des apps réelles, une pour un trou de
   `translator_01` déjà rempli).
9. ✅ Trois passages du rôle en échec à l'essai, le 2026-12-03 vers midi, sur les MÊMES erreurs
   d'un passage à l'autre — retirées à la source plutôt que retentées :
   - `component_paths(model)` (l'identifiant passé pour la clé de catalogue) est refusé AU CONTRÔLE,
     sans rien exécuter (`backend_proposals.identifier_given_to_component_paths`) ;
   - le contrat audio fournit la lecture de l'entrée, coupe ou non, en un geste
     (`AudioEnhancementBackend.read_input` : mono, à la fréquence du moteur, tableau numpy) — le
     rôle appelait la brique de coupe sans coupe, ou prenait un tableau pour un tenseur ;
   - l'essai pose la clé sur l'instance avant de charger, comme la porte commune ;
   - le rôle reprend l'essai jusqu'à DEUX fois (`run_backend.TRIAL_REPRISES`), chaque reprise
     partant du dernier module et de SON erreur : une reprise qui échouait plus loin était jetée
     au profit d'un premier module qui ne s'importait même pas.
   Le passage suivant a réussi du premier coup, sans reprise
   (`backend_huggingface__inworld~voice-isolator_2026-12-03_12-17.json` : 6,0 s pour 6,0 s,
   3,0 s sous la coupe). C'est la seule proposition montrée ; elle attend « Valider ».
10. ✅ **Voice Isolator ÉPROUVÉ EN SERVICE (2026-12-03, 14 h 05).** La proposition de 12 h 17
    validée par Fabien (13 h 33), WAMA relancé : une card audio de l'Enhancer déposée et lancée
    par les outils de l'assistant (`add_to_enhancer`, `start_audio_enhancer`) pour le compte de
    test du nocturne, réglée sur `huggingface:inworld/voice-isolator`, traitée par le worker GPU —
    SUCCESS en 39 s, 302,0 s rendues pour 302,0 s d'entrée, 48 kHz. `plan_model_integration` :
    plus rien ne reste. Les trois fichiers que la route a écrits sont commités (le backend, le
    manifeste du modèle, celui de sa librairie).
    - La file ne propose plus une proposition plus ANCIENNE que celle validée en place (Fabien :
      la bonne validée, celle d'avant, à l'essai échoué, remontait à sa place) ; une correction
      proposée APRÈS la validation l'est toujours (`backend_proposals.pending`, `written_at`).
    - Le contrat `audio-enhance` est LIANT (`backend_inventory.TASK_CONTRACTS`) : mesuré avant et
      après, les trois modèles installés de la tâche gardent leur classe.
    Reste de cette route : régénérer les jumelles `enhancer_01` et `converter_01` puis retirer
    les deux noms de transition d'`audio_enhancer.py` ; chaîne `repo_model` ; essais manquants
    (TTS, OCR, `detect`, séparation, `audio-to-midi`, `image-to-score`) ; la suite de la route
    gardée sur la card du modèle ; `upscale_image_file` ; critère `backend_routes`.

### Suite du 2026-12-03, après-midi — le bouton « Appliquer », les jumelles, les restes

> Fabien : « Oui, je veux bien le bouton appliquer et on termine les restes. »

**✅ Une glu du bac à sable s'applique d'un bouton** (supervision, après inspection). Le rôle
DÉCLARE son geste (`dev_tools.ROLES['codegen']['decides']` → `app_sandbox.decide_glue`) ; la
supervision en fait une nature qui se tranche ici (`role_proposal`, bouton « Appliquer »), avec sa
page d'inspection (`common:role_output` : ce qui serait écrit, les avertissements des contrôles, la
commande équivalente). Un corps pour la commande et le bouton (`app_sandbox.apply_glue`) : app du
bac à sable seulement, jamais par-dessus une glu déjà écrite ; qui : un administrateur, ou un
développeur de l'app visée. Un rôle sans geste déclaré (`task`) reste au terminal.

**✅ Les jumelles suivent leur source pour leur glu COPIÉE** (`app_sandbox.COPIED_GLUE` :
`utils/`, `backends/`, scénarios nocturnes, commandes de gestion — un corps, `_resync_copied`).
`enhancer_01`, `converter_01` et `transcriber_01` appelaient encore l'ancien aiguillage audio ;
recopiées par la commande (`manage.py check` vert à chaque fois), leurs tests aussi. Les deux noms
de transition sont RETIRÉS (`REMOVAL_LEDGER R278`) ; la garde les cherche désormais dans les
jumelles aussi.

**✅ Un garde rouge depuis l'arrivée d'ACE-Step est réparé** : `NoParallelDownloaderTest` relevait
les 26 mentions du module `model_downloader` PROPRE au code vendorisé d'ACE-Step, homonyme du
téléchargeur retiré de l'Enhancer ; le code vendorisé d'un moteur tiers sort de ce relevé par nom.

**✅ Le côté IMAGE aligné de même.** La classe d'un agrandisseur vient du catalogue pour tout
appelant (`ai_upscaler.upscaler_for_key`, remontée de l'enhancer au commun) : le converter et
`upscale_image_file` sans fabrique construisaient `AIUpscaler` en direct. Le débruiteur de la passe
« débruitage » se déclare UNE fois, par sa clé (`ai_upscaler.DENOISER_KEY`). Même modèle qu'avant :
aucun résultat ne change. ~~⏳ Décision de Fabien : tirer ce débruiteur par sa tâche (`denoise`)~~
✅ décidé et fait le 2026-12-04 (« Session du 2026-12-04 » plus bas).

**✅ Garde générique : aucun moteur nommé dans un aiguillage**
(`tests_backend_contract_routing.NoEngineNamedInADispatchTest`, AST des trois mondes). Le critère
de conformité `backend_routes` ne peut pas voir ce qu'une route appelle ; cette garde lit le code.
Mesuré : cinq sites. Trois nomment un outil (le moteur PDF de pandoc). Quatre écarts déclarés hors
de cette session, liste qui ne peut que baisser : l'avatarizer choisit son rendu 3D par le NOM du
moteur (`workers.py`), l'imager lit les faits d'un modèle par un if/elif sur le moteur
(`utils/model_config.py`, deux branches), le transcriber étiquette « whisper » son moteur local
(`views.py`).

**✅ La route se lit sur la FICHE du modèle** au model manager (`api_model_route`, la lecture du
plan) : chaque étape et son état, ce qui reste, le geste suivant — ce n'était dit qu'à la fin d'une
installation et après un « Valider ».

**Deux doublons de la journée retirés** (Fabien : « attention à ne rien réinventer ») : le rôle
`backend` avait son propre lecteur AST de l'API publique d'une librairie à côté de celui de la
carte des briques — il compose désormais sur `dev_docs.module_api(detail=True)` et
`dev_docs.package_exports` ; l'horodatage d'une sortie de rôle était lu par deux expressions —
un lecteur, `backend_proposals.written_at`.

**✅ Essai du contrat de SÉPARATION de sources** (`_smoke_separation`, `separated_verdict`) : la
mélodie connue de l'essai de partition, séparée — une piste par source, dans le dossier demandé,
de la durée de l'entrée, l'ensemble pas silencieux. Éprouvé sur le backend Demucs existant, sur
CPU : six pistes, 43,5 s.

**Non fait, et pourquoi.**
- ~~**Chaîne « modèle » en une tâche**~~ : ✅ faite le 2026-12-04 sous une autre forme — pas une
  tâche unique, qui ne pouvait pas franchir les deux validations humaines, mais une route MENÉE que
  chaque validation fait repartir (« Session du 2026-12-04 » plus bas).
- **Essais encore absents** : synthèse vocale (`TTSBackend`), OCR, `detect`, `audio-to-midi`,
  `image-to-score`. Un backend proposé pour ces tâches se valide sans exécution, et la page le dit.

### Suite du 2026-12-03, soir — les moteurs nommés en dur : la carte, et le portage terminé

> Fabien : « il faut vérifier en profondeur ce qui est des restes de portage. On a normalement déjà
> tout porté partout et les modèles portent la connaissance de leurs moteurs. Je veux bien que tu
> cartographies tout ça pour être sûr et sinon, on termine le portage. »

La question posée à chaque endroit : *le code CHOISIT-il un moteur par son nom, alors que le modèle
tiré le porte déjà ?*

**✅ Porté ce soir** (`REMOVAL_LEDGER R280`)

| où | ce qui nommait un moteur | ce qui le remplace |
|---|---|---|
| imager, image | un registre propre à l'app (quatre classes, un ordre de repli) | la porte commune `backend_instance_for_key` |
| imager, vidéo | quatre familles aiguillées par le PRÉFIXE du nom du modèle, chacune avec ses règles d'images et de taille dans la tâche | la même porte ; le moteur DÉCLARE ses règles (`ImageGenerationBackend.video_params`) |
| imager, faits du modèle | un if/elif sur le moteur | `_engine_facts` lit les faits dans le module du moteur — dont le nom reste écrit sur la ligne du modèle |
| découverte du catalogue | transcriber (cinq branches sur le nom ou le moteur), describer, composer | `dir`, `name`, `format`, `inputs_optional`… déclarés par le modèle |
| transcriber | quatre classes importées, une liste de priorité par nom | les moteurs des modèles que l'app déclare, dans leur ordre |
| avatarizer | `engine == 'talkinghead'`, son propre cache d'instances | la NATURE de l'avatar fourni ; la porte commune |
| transcriber, langues | `backend.name == 'whisper'` / `'nemo'` (trouvés à la relecture du 04/12) | les deux arguments sont offerts à tout moteur, qui ignore ce qu'il ne lit pas ; la garde voit désormais `backend.name` |
| describer | un registre pour la seule instance de BLIP | la porte commune |

Défauts réels trouvés en portant, réparés dans le même geste : FLUX.2 Klein ne se disait jamais
chargé (aucun déchargement commun ne l'atteignait) ; `DiffusersBackend.unload()` ne libérait rien (le
pipeline restait dans un cache de module) ; le pipeline image→image d'un ancien modèle pouvait
resservir après un changement de modèle ; un modèle de l'imager que rien ne servait partait au moteur
« par défaut » au lieu de s'arrêter. Et une jumelle qui lisait les modèles déclarés par SON nom n'en
trouvait aucun (`transcriber_01`, sans moteur) : `model_declarations.declarations` lit désormais ceux de
sa source (`sandbox.declaring_app`), comme le catalogue.

**Légitime, laissé** : un outil nommé, pas un modèle (moteur PDF de pandoc, décodeur audio) ; le
service de voix (`common/tts/service.py`), qui HÉBERGE ses moteurs hors de Django et reçoit le moteur
de l'appelant ; les faits qu'une découverte lit dans le module d'un moteur (liste de fichiers, dépôts) ;
les sondes de mesure d'UN moteur (`probe_fastwan`).

**⏳ Reste, déclaré** (`NoEngineNamedInADispatchTest.DECLARED_GAPS`, qui ne peut que baisser)
- émotions du Face Analyzer (`emotions.py`, `fer` / `deepface`) : le choix vient d'un select écrit à la
  main dans ses pages ; il tombe avec le passage de ses réglages au schéma ;
- dictée en direct du transcriber (`views.py`) : le relevé étiquette « whisper » le moteur local ;
- anonymizer (`tasks.py`) : une NOTE qui regarde quel détecteur a écrit le document — pas un choix.

Hors de la garde, relevé à la relecture du 04/12 :
- **cam_analyzer** (`tasks.py`, trois sites : `'yolopv2' in <nom du fichier de poids>`) choisit son
  segmenteur de route au NOM DU FICHIER que porte le profil. Reste de portage réel, qui demande de
  ranger les deux segmenteurs sous un contrat et de stocker une clé de catalogue au profil : à faire
  avec le chantier du Cam Analyzer, sur une vraie session.
- **Qwen-Image** (non installé à ce jour) : déchargé vers la mémoire de la machine, il n'annonce rien
  au gouverneur et son instance est désormais partagée. À son retour, mesurer ce qu'il garde (38 Go
  déclarés pour 47 Go de mémoire) ; seul un autre lancement de l'imager le libère.
- **describer** (`image_backend._is_multilingual_vision`) : la langue du prompt se décide sur le NOM du
  modèle de vision — une capacité que le modèle devrait déclarer.

Hors de la garde (une clé de modèle, pas un moteur) : la card audio de l'enhancer affiche Force / NFE
pour la seule clé `enhancer:resemble` et « Rapide » pour tout le reste, Voice Isolator compris
(`_audio_card.html:43`) — à remplacer par une règle commune des puces : masquer un réglage que le
moteur ne lit pas (`cap_from` « reads », déjà déclaré au schéma).

✅ `imaginairy_backend.py`, sans appelant, est retiré avec sa librairie (2026-12-04, `REMOVAL_LEDGER R287`).

### Session du 2026-12-04 — LightOnOCR-3-4B installé par la route, les OCR remesurés sur du manuscrit

Parti de deux pages manuscrites de Fabien que « auto » faisait lire par glm-ocr, en échec.

- **Chaque OCR reçoit la consigne de SA fiche** (`model_registry`, entrée `reading` de la famille) :
  PaddleOCR-VL faisait 470 % d'erreurs par CARACTÈRE avec la consigne commune, 37 % avec la sienne
  (`OCR:`) — *unité corrigée le 2026-12-05 : la ligne disait « mots faux », `glm_ocr_backend.py:79`
  dit caractères.*
  Le verdict « BOUCLE » posé sur `lm-kit/lightonocr-3-1b-lmk` (plus haut) est donc à REFAIRE avant de
  servir : il avait reçu la consigne commune, la famille LightOnOCR exige une consigne vide.
- **Installé** : `lightonai/LightOnOCR-3-4B` par Ollama, depuis `richardyoung/LightOnOCR-3-4B-GGUF`
  (`Q8_0`, projecteur `mmproj` au dépôt ; 5,2 Go). `plan_model_integration` : rien ne reste dû.
  *Pourquoi pas le dépôt officiel* (question de Fabien) : `lightonai/LightOnOCR-3-4B` ne publie que ses poids
  d'origine (`safetensors`, 9,1 Go), qu'Ollama ne lit pas, et nos OCR de ce type passent par Ollama
  (`glm_ocr_backend`). Ce sont donc les poids de l'éditeur, convertis par un tiers et réduits à 8 bits.
  Prendre l'officiel demande un backend `transformers` ≥ 5.2 (le venv a la 4.57.6), donc un venv à part.
  ✅ **Mesuré le même jour contre Albert** (accord de Fabien), qui sert ce modèle sous l'alias
  `lightonai/LightOnOCR-3-4B` (sa précision de calcul n'est pas dite) : mêmes images, réglages de l'auteur,
  cinq lectures par page. Mots faux, médiane page 1 / page 2 : Albert 39 % / 45 %, conversion locale
  32 % / 43 % (36 % / 43 % par la chaîne de WAMA). La conversion ne perd rien de visible sur ces deux pages :
  installer l'officiel n'est pas justifié par cette mesure.
- **Défaut de la route trouvé en l'installant** : le choix d'une variante remplaçait `prospect.spec`, le
  descripteur dont les choix se tirent. La même demande répondait « choix inconnu » au lieu de « déjà en
  cours », un téléchargement raté ne se reprenait plus, et l'on ne revenait plus aux poids pleins.
  L'original est gardé (`prospector.hub_spec`) ; une demande répétée rejoint l'installation en cours
  avant de toucher au choix. Garde : `tests_ollama_hub_gguf`.

**Mesure, par la porte commune** (`backend_instance_for_key` + `run_contract`), en local. ⚠ DEUX pages
d'une seule écriture, comparées à une lecture faite par l'agent, que personne n'a validée : un ordre de
grandeur, pas un classement. D'un tirage à l'autre, LightOnOCR va de 27 à 43 % sur la page 1.

| lecteur | mots faux, page 1 / page 2 | temps par page, chargé |
|---|---|---|
| LightOnOCR-3-4B | 36 à 43 % / 41 à 53 % | 2 à 3 s |
| chandra-ocr-2 | 46 % / 45 % | 3 à 4 s |
| qwen3.5:4b | 52 % / 47 % | 3 s |
| gemma4:12b | 65 % / 52 % | 3 s |
| glm-ocr | 56 % / 72 % | variable (se bloque) |
| qwen3.8 | délai dépassé / 59 % | plus de 200 s, carte partagée |

**Deux lectures, si l'utilisateur choisit bien à chaque désaccord** (mots faux qui restent, nombre de
choix sur les deux pages) : LightOnOCR + chandra **30 à 37 %** (25 à 27 choix) ; chandra + qwen3.5:4b
39 % (23) ; LightOnOCR + qwen3.5:4b 41 % (21) ; avec gemma4:12b 42 % ; avec glm-ocr 44 %. D'où le
tirage du second lecteur du Reader : un AUTRE OCR d'abord, un modèle de langage qui voit à défaut. (Un
premier banc, hors de cette chaîne, donnait 28 % à chandra + qwen3.8 : non reproduit.)

⏳ Un corpus de pages manuscrites validées manque : sans lui, aucun classement d'OCR sur le manuscrit.

### Session du 2026-12-05 — les OCR distants tirés par le Reader

Fabien : « si le modèle est présent dans le model manager, pourquoi n'est-il pas tiré automatiquement
par le Reader ? Les modèles distants aussi sont censés être pris en compte. » Deux causes, mesurées :
`albert:lightonocr-3-4b` était au catalogue, mais (1) le select du Reader ne déclarait pas
`options_cloud`, donc `declared_cloud_keys('reader', …)` rendait `None` ; (2) aucun backend du contrat
`ocr` ne déclarait le moteur `albert` (seul `AlbertTranscriptionBackend` existait).

- **Un backend par fournisseur, une seule lecture** (`common/backends/remote_ocr_backend.py`) :
  `AlbertOcrBackend`, `IlaasOcrBackend`, `OpenRouterOcrBackend`, `AnthropicOcrBackend` héritent de
  `GlmOcrBackend` et ne changent que le moteur. La page part par `llm_chat` avec la clé de
  l'utilisateur et son compte de saturation ; la consigne reste celle de la famille (LightOnOCR : vide),
  et l'image est réduite à 2048 px de côté. Rien pour l'abonnement Claude Code : sa ligne de
  commande ne prend pas d'image par cet appel.
- **`llm_chat` ne transmettait AUCUNE image à un fournisseur distant** : WAMA écrit la forme d'Ollama
  (`images`), que LiteLLM ne traduit pas — l'appel partait sans erreur et sans la page.
  `llm_utils.with_image_parts` la réécrit en parties `image_url` (garde : `tests_llm_providers`).
- **`options_cloud` vaut aussi une TÂCHE** (`param_schema`, `auto_model.cloud_keys_for`) : le second
  lecteur propose des modèles de langage qui voient et les fait LIRE sous le contrat `ocr` ;
  `options_cloud="ocr"` n'y laisse que les distants dont la source a un backend OCR. Lu par
  l'endpoint d'options, le tirage, l'installeur et `wama-params.js`.
- **Le second lecteur n'est jamais le premier servi ailleurs** (`auto_model.same_model_keys`, l'identité
  `AIModel.hub_repos`) : LightOnOCR en GGUF chez Ollama et `albert:lightonocr-3-4b` sont le même lecteur.
- **Confidentialité** : une image ne se pseudonymise pas (la porte `privacy_gate` lit du texte). Un
  backend distant REFUSE donc d'envoyer une page quand le profil protège ce qui part chez ce
  fournisseur (`OCRBackend.sends_as_is`, posé par `manager.backend_instance`) ; par défaut, souverain
  (Albert, ILaaS) = envoyé, tiers (Anthropic, OpenRouter) = refusé tant que le profil ne dit pas
  « Envoyer tel quel ». ⚠ Relevé, non corrigé : `AlbertTranscriptionBackend` envoie l'audio sans
  cette vérification (souverain, donc envoyé par défaut — mais un profil plus strict n'est pas lu).

**Mesure par le chemin du Reader** (`backend_instance_for_key(user=…)` + `run_contract`), sur les deux
pages JPEG du lot #1882, Albert seul (accord de Fabien). Mots faux, chaque lecture, puis médiane :

| lecteur (Albert) | page 1 | page 2 | temps par page |
|---|---|---|---|
| lightonocr-3-4b | 33 · 37 · 36 → **36 %** | 38 · 40 · 41 → **40 %** | 1 à 2 s (65 s au 1ᵉʳ appel) |
| gemma-4-31b-it | 58 % (stable) | 41 % (stable) | 3 à 4 s |
| ministral-3-8b | 58 · 57 % | 81 · 72 % | 1 à 2 s |

Le même LightOnOCR rend chez Albert ce qu'il rend en local (36 / 40 % contre 36 / 43 %). Un modèle de
langage de 31 B ne lit pas mieux qu'un OCR de 4 B : la page 2 seule le rapproche. En SECOND lecteur
(mêmes lectures, l'utilisateur choisissant bien à chaque désaccord) : LightOnOCR + gemma-4-31b laisse
**33 %** (24 choix ; page 2 : 40 → 29 %), + ministral-3-8b **34 %** — l'ordre de LightOnOCR + chandra
en local (30 à 37 %). Lot #1882 vérifié en base : cards 3105 et 3106, les JPEG (le lot #1908 porte les
WebP passés par Discord, 355×768, non mesurés).

### Session du 2026-12-04 — la route MENÉE de bout en bout, le débruiteur d'image tiré par sa tâche

> Fabien : « ne peut-on pas avoir une route d'installation complète par trigger qui enchaîne les
> étapes ? Une validation lance l'étape suivante ? »

**La route menée.** Une demande (« Mener le modèle jusqu'à l'usage ») et WAMA joue chaque étape
machine : rôle `model`, librairie du moteur, rôle `backend`. Il s'arrête pour ce qu'un administrateur
doit Valider, et repart dès que c'est fait.

| où | ce qui s'y fait |
|---|---|
| `tool_api.plan_model_integration` | la seule lecture de la route ; elle rend maintenant `action`, le geste en DONNÉE à côté de la phrase : un rôle à lancer, une librairie à installer, une décision humaine, une modification de code, ou rien |
| `model_manager/services/route_run.py` | la DEMANDE (`follow`, `stop`, table `ModelRouteRun`) et la DÉCISION (`next_move` : lancer, attendre, s'arrêter, finir) |
| `common/services/dev_routes.py` | l'EXÉCUTION, dans la ronde du veilleur du serveur de développement — seul processus qui lance des rôles (`ROADMAP §16`) |

- **Il n'y a pas de déclencheur à poser.** La ronde relit le plan : une validation au model manager, en
  supervision ou par l'assistant, une installation finie, une librairie installée à la main font
  toutes repartir la route.
- **Ce qu'elle ne fait jamais** : valider, modifier du code, installer une librairie pour un compte qui
  n'est pas administrateur.
- **Elle ne tourne pas en rond** : une étape jouée qui n'a rien fait avancer n'est pas rejouée. Seule
  exception, un rôle que la route demande elle-même de relancer (« Valider » refuserait sa
  proposition) : une fois de plus. Redemander la route est le geste humain qui autorise à rejouer.
- **Une étape à la fois**, toutes routes confondues, et jamais pendant qu'un rôle lancé par quelqu'un
  d'autre tourne.
- **La fin est dite** à qui a demandé : elle sert (et il faut relancer les workers), ou elle s'est
  arrêtée, et pourquoi.
- **Où la demander** : la case du dialogue « Installer », le bouton de la fiche du modèle (et « Ne plus
  mener »), l'outil `follow_model_route` de l'assistant.

Défaut d'ordre trouvé en l'écrivant : pour un moteur qu'aucun backend ne porte, le plan renvoyait au rôle
`backend` même quand la librairie du moteur n'était pas installée. Elle passe avant
(`_engine_library_due`), dans le geste comme dans l'étape affichée.

Tenu par `model_manager/tests/tests_route_run.py` (la décision, la ronde entière avec ses attentes, les
trois surfaces) et `tests_model_loaded_by.py` (l'ordre librairie → backend). ✅ *(relevé du 2026-12-26 :
route menée jusqu'au service sur deux vrais modèles, VibeVoice-ASR-HF (`852f62c1a`) et
MossFormer2_SE_48K (`467001e2c`).)* Pas encore vu sur un vrai
modèle : il faut une relance complète (table `model_manager/0035`) et un modèle neuf à mener.

**Le débruiteur d'image est tiré par sa tâche** (`ai_upscaler.image_denoiser`), au curseur de la card,
par l'Enhancer et par le Converter ; l'ancien modèle écrit en dur n'est plus que le repli. Aucun des
trois n'avait de note : le banc a gagné la tâche (`bench --task denoise --benchmark
upscale_div2k_val_v1 --record`, bruit gaussien σ = 25 ajouté à une image nette, LPIPS contre l'original).

| modèle | LPIPS (100 images, plus bas = mieux) | par image | tiré au curseur |
|---|---|---|---|
| GaterV3 restore | 0,112 | 5,3 s | 75 et au-delà |
| IRCNN moyen | 0,215 | 0,23 s | 25 à 50, et par défaut |
| IRCNN fort | 0,279 | 0,25 s | 0 |

⚠ Un bruit gaussien d'intensité connue n'est pas une photo bruitée réelle : la mesure classe, elle ne
prédit pas le rendu d'une photo de nuit. La route vidéo n'a pas de passe de débruitage : pour une vidéo,
la bascule « Débruitage » de l'Enhancer est GRISÉE, raison dite (décision de Fabien, 2026-12-04 : « on ne
le cache pas, on le désactive » — `Param.applies_if`, `INPUT_MODEL_MATCHING §2`). Une image débruitée
apprend sa durée à part (clé d'ETA `…:denoise`).

**Revérification du même jour — ce qu'un relecteur neuf a trouvé, corrigé**

| constat | remède |
|---|---|
| une tâche morte se lisait « en cours » quand un autre processus portait son numéro (deux fiches réelles), et tenait toutes les routes | `dev_tools._job_alive` : la ligne de commande doit nommer la tâche ; une fiche illisible n'arrête plus la ronde |
| « Ne plus mener », demandé pendant que la ronde lisait le plan, était effacé par son écriture | `route_run.keep` : la ronde n'écrit que sur une route encore menée |
| redemander une route déjà menée changeait son demandeur et effaçait ce qu'elle avait joué | la demande la REJOINT (`already_followed`) |
| une librairie connue du seul corpus (`demucs`) : le plan disait « installer », la demande « absente du registre » | un administrateur qui la demande la projette au registre (`model_installer._register_from_corpus`) |
| une simulation en cours était prise pour l'installation | l'étape repart, elle ne compte pas comme jouée |
| la fin n'était pas racontée au fil de l'assistant, et disait « il sert » d'un modèle qu'aucune app ne propose | une route menée est une famille suivie (`job_families`, `model_route`) ; sa fin dit l'app, ou son absence |
| rien ne disait aux administrateurs qu'une librairie les attendait | prévenus une fois (`ask_administrators_to_install`) |
| « Installer » d'une ligne du catalogue n'offrait pas de mener la suite | même dialogue que pour un candidat ; ce qui restera dû est MESURÉ |

⚠ Une route menée pour un ADMINISTRATEUR installe la librairie du moteur en son nom : sa demande vaut
l'autorisation que donnerait le bouton de la page (décision du 2026-11-08).

**L'installation d'une app hérite de la route de ses modèles** (Fabien : « l'installation d'une
application qui demande des modèles doit aussi en hériter »). Le marcheur `install_requirements` prend ce
que l'app REQUIERT là où elle le déclare (`corpus.app_manifest` : le manifeste d'où elle est née, celui du
corpus — de sa source pour une jumelle —, sinon son extraction) et, demandé par un compte :

| ce qui est requis | ce qui se passe |
|---|---|
| une librairie absente | la demande de la page des librairies ; pour un développeur, les administrateurs sont prévenus |
| un modèle DÛ (tableau suivant) pas encore téléchargé, candidat compris | `request_install`, avec ses gardes (disque, doublon) |
| un modèle DÛ qui ne sert pas encore (manifeste, moteur, backend) | sa route est MENÉE (`route_run.follow`) |
| tout est là | rien |

Qui l'appelle : la naissance d'une app au bac à sable demandée par un compte (`app_sandbox create
--from-manifest … --owner`, donc `dev_sandbox` et la chaîne `repo_app`), l'outil `install_app_requirements` de
l'assistant, `manage.py install_requires <app> --user <compte> --apply`. `plan_app_integration` disait
« composition complète » d'une app dont rien n'était installé : il dit maintenant ce qui ne sert pas encore.
Mesuré sur les dix apps : toutes leurs librairies sont là ; restent `synthesizer:bark`,
`composer:musicgen-melody` et cinq modèles de l'imager non téléchargés, et un modèle installé sans moteur
(`huggingface:lightx2v/Minimax-h3-Turbo-SLA`).
Tenu par `tests_install_history.TheAppWalkerTakesTheRouteTest`.

**Un modèle en place d'abord** (décision de Fabien, 2026-12-04, qui tranche la question du 2026-11-02) :
*« Une nouvelle app peut hériter des modèles déjà en place dans le model manager de wama. Dans ce cas, l'app
doit tirer par elle-même tous les modèles en place en fonction de ses capacités déclarées. La question dépend
aussi du pipeline de process généré pour l'application. Si aucun modèle dans wama ne répond au besoin du
pipeline de l'app, ok pour ta proposition »* (un modèle par sélecteur). Le manifeste cite TOUT ce que l'app sait
employer : ce n'est pas une liste de courses. Le marcheur lit donc ses BESOINS (`model_installer.app_needs`) :
chaque select de catalogue de ses schémas (`options_query`, affiné par `options_resolution`), un par tâche quand
« auto » se tire par groupe.

| le besoin | ce qui s'installe |
|---|---|
| un modèle en place y répond (tirage « auto » du compte, distant autorisé compris, route finie) | rien ; l'app propose et tire elle-même tous les modèles de son domaine, qu'elle les cite ou non |
| rien n'y répond | UN modèle cité : le défaut du select, sinon celui que le sélecteur préfère pour la carte, sinon le premier cité ; sa route est menée |
| rien n'y répond et l'app n'en cite aucun | rien ; le besoin est DIT (« chercher un modèle de cette tâche »), WAMA ne devine pas |
| un modèle cité hors de tout select (une étape le demande par sa clé : CodeFormer, pyannote…) | lui, comme avant (`due_models`) |
| les autres modèles cités | « à la demande » : `model_readiness.ensure_installed` les installe quand quelqu'un les choisit |

La même lecture sert la naissance d'une app, l'outil, la commande, `plan_app_integration` et le rapport de la
chaîne « dépôt → app » (`requirements_left(manifeste)`). Le rôle `app` dit au juge du brouillon tout modèle cité
qu'aucun sélecteur n'atteint (`run_app_manifest.models_out_of_reach`). Mesuré, plan seul, sur les dix apps et les
deux apps nées d'un manifeste (Writer, Translator) : chaque besoin est servi, plus rien n'est dû ; les sept
modèles non téléchargés et le modèle sans moteur ne partent plus.
Trouvé en mesurant : « décrire une image » (describer, `captioning,text-generation`) n'était servi par RIEN. Ses
deux tâches tombent dans deux catégories, `select_model` exigeait une catégorie et levait, le tirage rendait
toujours son repli. Des candidats nommés bornent désormais autant qu'une catégorie.
Revérifié le 2026-12-05 (relecteur neuf) : sans catégorie (« décrire une image », ou une tâche inconnue d'un
brouillon), la liste de secours du listage ouvrait tout le parc au tirage — le tirage ne garde plus que les
modèles qui déclarent l'une des tâches (`select_model_id`). Un brouillon malformé ne fait plus rien tomber, un
modèle distant ou retiré n'est jamais « à installer ».
⏳ Le PIPELINE n'est lu que par ses selects : un process qui tire son modèle par sa tâche dans le code
(`model_for_task`, `ProcessSpec.available`) n'est pas un besoin déclaré, et les modèles cités pour lui restent
tous dus (prudent, jamais faux). Le lire demanderait que le process DÉCLARE sa tâche (une donnée du
`ProcessSpec`, pas du code) — chantier `ROUTE §10.6`.
Tenu par `tests_install_history.TheAppTakesTheModelsInPlaceTest` et `tests_auto_model.MultiTaskDomainDrawTest`.

**imaginairy, regardée avant d'y toucher** (Fabien : « vérifie ce qu'elle apporte à WAMA »). Version 15.0.0,
MIT. L'appel de notre backend (`from imaginairy import imagine`) ne s'importe plus, la colorisation et la
description d'image non plus ; le backend est `DEPRECATED`, sans appelant. Seule à exiger
`click-help-colors`, `click-shell`, `jaxtyping`, `kornia`, `open-clip-torch`, `optimum-quanto` et `spandrel`,
qu'aucun code de WAMA n'importe (`torchdiffeq`, cité ici d'abord, sert à SAM-Audio, qui le déclare).
Ce qu'elle fait et que WAMA fait déjà avec des modèles plus récents : image depuis un texte ou une image,
agrandissement, visages, description, masques par texte, profondeur, vidéo. Ce que WAMA n'a pas : la liste est
au `ROADMAP §34.2` (app Editor), à reprendre par Diffusers (déjà installé, ses pipelines de retouche et de
ControlNet compris), pas par elle. ✅ **Retirée le même jour, accord de Fabien** (`REMOVAL_LEDGER R287`) : le
backend, la librairie des deux environnements par `uninstall_library`, sa ligne au registre, son manifeste.
Les sept paquets qu'elle seule exigeait restent installés : la route ne retire que le paquet nommé.

### Session du 2026-12-04 — la recherche par nom lit Ollama ET Hugging Face

> Fabien, en cherchant Inkling 2 Mini : « La prospection devrait chercher au moins dans ollama et
> huggingface. Je pensais que c'était le cas. »

**Mesuré.** Le bouton « Prospecter » lisait déjà les deux. Le champ « Rechercher un modèle » et l'outil
`search_models` ne lisaient que le Hub (`seed_hf_search`). Or le Hub écarte à dessein les modèles image +
texte, « qui viennent d'Ollama » (`HF_TASKS`) : l'officiel `thinkingmachines/Inkling-2-Mini` était trouvé,
écarté, et seul sortait l'affinage d'un particulier spécialisé en scènes 3D.

**Livré.** `prospector.seed_named_search`, corps unique de la page et de l'assistant :

| ce qu'on tape | ce qui est lu |
|---|---|
| un nom, même approximatif | Ollama (`seed_ollama_search`) et le Hub (`seed_hf_search`) |
| `org/nom` ou l'adresse du dépôt | le dépôt sur le Hub, et le modèle de ce nom chez Ollama ; une taille dans le nom (`Qwen3.8-27B`) devient l'étiquette d'Ollama (`qwen3.8:27b`) |
| `nom:étiquette` ou l'adresse `ollama.com/library/…` | Ollama seul |
| le nom d'un éditeur | le Hub, puis Ollama sur les noms que le Hub a écartés |

- **Une source muette est dite** et ne tait pas l'autre (`sources`) ; « Prospecter » dit aussi quand la
  bibliothèque Ollama n'a pas répondu.
- **Ce que le Hub écarte et qu'Ollama sert** est rendu à part (`served`) : « l'officiel se prend par Ollama ».
- **« Déjà chez nous » se juge au contenu** : `qwen3.8:27b` et le `qwen3.8:latest` installé sont le même
  modèle au registre. Le contenu se compare aux modèles installés ET aux nouveautés déjà proposées : un même
  modèle n'est proposé qu'une fois.
- **Demander un modèle l'ajoute à côté, il ne remplace rien.** La proposition « successeur » d'un modèle
  installé DÉSINSTALLE celui-ci quand on l'accepte (`model_installer.replaced_model`) : une recherche par nom
  ne la reprend jamais, elle écrit la sienne. Remplacer reste un choix fait sur la proposition de remplacement.
  Un modèle DÉSINSTALLÉ, dont la ligne reste, se repropose (il était dit « déjà chez nous », et
  `request_install` renvoyait à la recherche : une boucle sans issue).
- **Une proposition demandée par son nom reste** : « Prospecter » ne la réécrit plus avec la tâche, plus
  pauvre, d'un rôle, et ne la retire plus, même si un rôle l'avait proposée d'abord.
- **Un dérivé n'est pas l'original** : `…-27B-Uncensored` ne désigne pas `qwen3.8:27b` (`sized_name`).
- **Le candidat porte les faits de sa future ligne** : sa tâche, lue sur les capacités affichées par la
  bibliothèque avec la règle de la découverte, et son moteur. Sa route n'annonce donc plus qu'une étape,
  ses poids.
- **Les réponses de la bibliothèque vivent dix minutes** (`ollama_registry._kept`). Elles vivaient autant que
  le processus, les échecs compris : une coupure du réseau rendait Ollama « injoignable » jusqu'à la
  relance de WAMA.

**Jusqu'au tirage** (essai annulé en base, rien d'installé) : une ligne `ollama:inkling-2-mini:latest`
reçoit son banc (Artificial Analysis 20,0, Arena 1344), sa route est complète (moteur et backend Ollama en
place) et le Describer et le Reader la proposent.

Tenu par `tests_named_search.EverySourceAnswersANamedSearchTest`.

⏳ **Autres sources, non construites** : les poids YOLO officiels ont leur propre champ
(`seed_yolo_candidate`) ; les versions GitHub et les projets restent au rôle `scout` (une version ne dit ni
la tâche ni la licence du modèle) ; les modèles distants viennent des clés des comptes. En ajouter une =
une ligne dans `seed_named_search`.
✅ ~~**Pour Fabien — une note périmée pèse encore au tirage.**~~ Tranché le 2026-12-05 : voir la session
ci-dessous.

## Session du 2026-12-05 — les notes RETIRÉES d'un classement : gardées à côté, écartées du tirage, historique, pont

**Décision de Fabien** (« on les garde à côté et on les écarte ? […] de nombreuses notes ont été retirées
d'un des sites de benchmark, ce qui ferait perdre leur note à beaucoup de modèles […] l'historique des
notes d'un modèle n'a-t-il pas aussi du sens ? »), sur la proposition de la session :

1. **Gardées** (règle du 2026-11-02 inchangée) : une note qu'aucune source ne donne plus reste, marquée
   (`STALE_KEY`) — que la version de l'indice ait été remplacée (AA v4 → v5) ou que le modèle soit
   sorti du classement. La fiche dit désormais « note retirée du classement », l'outil de l'assistant
   aussi (`retired_since`, et l'estimation pontée), et la synchro liste ses ponts.
2. **Un historique court** (`benchmark_meta['history']`, `benchmark_sync.remembered_notes`) : la DERNIÈRE
   note vue sur chaque échelle — une version de classement est une échelle (`aa_intelligence_index`,
   puis `aa_intelligence_index_v5`) —, sa date, la taille de sa population, son rang. Pas toutes les
   notes. La méta se réécrit à chaque synchro ; l'historique, lui, se prolonge. Affiché dans la fiche
   (« Historique des notes »).
3. **Écartées du tirage face à une note actuelle** (`benchmark_sync.current_notes`, lu par
   `model_selector._quality_ladder`) : dès que le
   lot porte une note actuelle, les étages qui mélangent les échelles (échelle commune, rang centile,
   échelle la plus partagée) ne lisent plus une note retirée — son modèle y est « sans note », et la
   règle des modèles sans note le juge (`unrated_verdicts`, Q10). Sur une seule échelle, deux notes de
   la même version se comparent toujours ; un lot sans aucune note actuelle garde ses notes retirées ;
   avec UNE seule note actuelle, rien ne se compare et les a priori déclarés rangent le lot (« un
   étage classe s'il compare »). Le niveau développement garde sa règle du 2026-11-08 : il ne compare
   pas deux modèles, il admet un rang au-dessus d'un plancher, et une note retirée y compte encore
   (`tests_development_models`).
4. **Le pont entre deux versions** (`bridge_for`, `bridge_retired_notes`, à la synchro) : quand au
   moins **8** modèles ont été notés des deux côtés (`BRIDGE_MIN_PAIRS`) — deux versions d'un même
   classement (`scale_lineage`), l'arrivée encore donnée par une source —, avec une corrélation d'au
   moins **0,8** (`BRIDGE_MIN_CORRELATION`, choix de la session : en dessous, la conversion inventerait
   une équivalence), la note retirée est convertie (droite des moindres carrés, sans extrapoler hors des
   paires), marquée ESTIMÉE (`benchmark_meta['bridged']`), et c'est par elle seule qu'elle entre au
   tirage. Une paire identique compte une fois (la ligne `proposed:` et sa jumelle). Posé à la synchro
   ENTIÈRE seulement : une synchro bornée à quelques lignes n'a pas lu les populations ; une source en
   panne laisse en place les ponts qu'elle fondait.

**Mesuré le jour même** :
- 35 notes retirées sur 282 notes ; parmi les modèles installés, trois : `qwen3.5:4b` (AA v4), SD 1.5 et
  SDXL (Elo texte→image, déjà en bas du classement).
- **Le pont v4 → v5 n'est pas mesurable** : aucune sauvegarde de la base n'est antérieure au 26/11 (dix
  dumps gardés, `backups/db/` comme le NAS), et la synchro écrasait l'ancienne note d'un modèle passé en
  v5 — aucun modèle ne porte les deux notes. L'historique rend le pont possible au PROCHAIN changement
  de version.
- **Effet sur le tirage**, ancienne règle contre nouvelle sur le vrai catalogue (lots par type et tâche ;
  tout, locaux seuls, sans OpenRouter ; budget libre, 16 et 8 Go ; curseur 0, 50, 100) : **648 tirages,
  8 différences**, toutes sur les modèles de conversation locaux — `qwen3.5:4b` ne passe plus devant :
  `qwen3.8` au curseur moyen et qualité, `gemma4:12b` au curseur rapide (et à 8 ou 16 Go au milieu).
  ⚠ Au curseur RAPIDE, ce n'est plus le plus léger qui sort : sans note actuelle, `qwen3.5:4b` ne peut
  gagner qu'avec un coût MESURÉ (règle Q10) ; quand la place manque, il reste le seul qui tienne et il
  est tiré.

Tenu par `tests_signal_scale_subset.RetiredNoteTest`, `tests_benchmark_chain.StaleBenchmarkTest`
(historique) et `BridgeBetweenVersionsTest` (pont).

## Session du 2026-12-05 — un banc pour le Reader : fr-bench-pdf2md, mesuré à un et deux lecteurs

Demande de Fabien : un jeu d'évaluation pour comparer ce qui est dans WAMA, ce que Claude ferait et ce
que d'autres modèles distants feraient. **Le jeu** (révision épinglée, 2167 fichiers vérifiés contre
l'empreinte du Hub, licence `MIT AND non-commercial`) entre par la route des jeux de données
(`WAMA_APPRENTISSAGE §8ter`, manifeste `manifests/datasets/fr_bench_pdf2md.json`) ; **son correcteur**
par la route `library`, voie vendor (`benchpdf2md` au commit du 2026-02-25, et `vlmparse` v0.1.8 que
son test de tableau importe à l'exécution ; Unidecode et html-to-markdown par PyPI). **Le protocole**
`bench --task ocr` (`model_manager/services/bench.py`, `_bench_ocr`) lit chaque page par le contrat
du Reader (`run_contract`, texte gardé par `ocr_markup.read_text`), la fait juger par le correcteur
publié et rend un taux par catégorie ; les modèles distants se mesurent pour un compte (`--user`).
Rien n'est rangé : le tirage est intact.

Résultats, tables et deux lecteurs : `WAMA_QUALITE §0` (entrée du 2026-12-05). En bref, sur les 77
pages manuscrites et formulaires : **LightOnOCR-3-4B en tête** (0,47, local Q8_0 comme Albert), devant
chandra-ocr-2 (0,37) ; GLM-OCR et PaddleOCR-VL loin derrière en manuscrit ; docTR ne lit pas l'écriture
manuscrite. Les modèles que le jeu publie retombent sur sa note. Une seconde lecture n'apporte
qu'en propositions relues (+5,5 points au mieux, pire si tout est accepté).

**Modèles distants gratuits** (relevé du 2026-12-05, sans crédit) : l'API Gemini a un quota gratuit
(Flash et Flash-Lite, Gemma 4 ; pas de Pro), réservé au développement en Europe ; OpenRouter `:free`
n'a pas de Gemini mais Gemma 4 (31B, 26B-A4B) et Nemotron VL qui voient l'image, 50 requêtes par jour
sans crédit ; Groq gratuit a un Qwen vision très bridé ; OpenAI, Mistral et l'inférence HF : pas
d'usage gratuit utile. Aucun n'est mesuré ici : ces pages publiques peuvent y passer, celles de Fabien
non sans son accord.

**Qwen4, relu le même soir** (fil de l'assistant où Fabien demandait de l'installer ; installation
remise par Fabien à l'arrivée d'un nouveau disque). Ce que le fil disait, confronté au code et au
registre Ollama : « ~20 Go en Q4 » — FAUX, `qwen4:latest` = Q4_K_M = **34,4 Go** (`ollama_registry.
size_gb`), que la garde aurait REFUSÉ (43,3 Go libres − 34,4 = 8,9 Go, sous la marge) ; la marge
est de **10 Go** (`model_installer.DISK_MARGIN_GB`), pas 5 ; « MoE léger » : rapide (3B actifs par
jeton, d'après son nom `35B-A3B`), mais tous ses poids se chargent — 34,4 Go dépassent les 24 Go de
la carte (déchargement sur le processeur), et sa version bf16 pèse 105,9 Go, soit ~53B paramètres
au poids (vision comprise, non instruit) ; Ollama le déclare `vision`, `tools`, `thinking` : il sert l'assistant ET la sonde
vision, l'écarter comme multimodal était faux (l'assistant s'est repris). « La route n'offre pas de
quantification pour un candidat Ollama » est VRAI dans le code (`prospector.install_options`, un
hub autre que `hf` ne rend aucune option) — c'est un MANQUE de la route : le registre publie
`q4_K_M`, `bf16` (105,9 Go) et `nvfp4` (cartes Blackwell seulement), et rien ne les montre. Pas de
Q5–Q8 chez Ollama : une quantification plus haute passerait par un dépôt GGUF du Hub avec son
projecteur (unsloth, ggml-org), que la prospection écarte pour une tâche `image-text-to-text` hors
OCR (`HF_TASKS`, les modèles qui voient venant de la bibliothèque Ollama). Et la ligne proposée dit
`text-generation` / `llm` pour un modèle qui voit.
→ *Corrigé le 2026-12-18 : l'écart n'était pas une décision (Fabien : « je n'ai jamais choisi
d'écarter un modèle qui lit les images »), et `text-generation` / `llm` + `vision` est la bonne
lecture — celle d'Ollama et des distants, que le Hub suit désormais (session du 2026-12-18).*
**Cause de la taille inventée, réparée** : `get_install_options` ne rendait que l'espace libre et la
marge. Il rend désormais `pulls` quand il n'y a rien à choisir — ce que l'installation tirera, son
poids, l'espace restant et le verdict de la garde, par le chemin même de `request_install`
(`install_weight_gb`, `replaced_model`, `disk_space_guard` — l'espace d'un modèle remplacé compte ;
corrigé le 2026-12-06 à la revérification : la première version relisait le descripteur et rejouait
la marge à côté de la garde) (`tests_install_recommendation`, contre-épreuve faite). ✅ Les étiquettes
Ollama en options d'installation (avec poids et « tourne ici ») : livré le 2026-12-24, session en fin
de fichier. ⏳ Reste, à décider : les dépôts GGUF + projecteur pour
un modèle qui voit hors OCR.

## Session du 2026-12-06 — un modèle que plus rien n'utilise est PROPOSÉ à la désinstallation

Demande de Fabien : *« un mécanisme qui vérifie si un modèle n'est plus utilisé nulle part dans wama
et propose de le désinstaller dans ce cas »* ; définition validée le jour même, avec *« la durée sans
usage […] une condition complémentaire »*. Brique `model_manager/services/unused_models.py`. Un modèle
LOCAL installé est proposé quand TOUT est vrai : aucun choix stocké ne le nomme (cards, réglages
mémorisés, réglages de lot — `succession.choices_naming`, les endroits que la succession dérive) ;
aucun modèle installé n'en a besoin (`model_installer.rows_depending_on`) ; le tirage « auto » ne le
retient jamais — chaque select `catalog` des apps réelles, chaque tâche de son lot, curseur 0/50/100,
budget 24/16/8/4 Go, pour le système et chaque propriétaire d'un modèle privé (`select_model_id`, sans
préférence au résident) — mais le COMPARE (un modèle qu'aucun select ne propose — assistant, rôles,
vecteurs, modèles secondaires d'un moteur — a un usage qui ne se mesure pas ici : jamais proposé, pas
plus qu'un modèle dont le tirage dépend de l'élément : besoin, voix, « auto » `silent`) ; aucun usage
depuis **60 jours**.
**Le signal d'usage n'existait pas** : `AIModel.last_used_at` était écrit par la seule voie
`is_loaded=True` de `update_loaded_status`, jamais empruntée — mesuré, 0 modèle local installé sur
153. Le gouverneur note désormais chaque détention (`reserve_vram` : backend, sous-processus, résidence
de l'Ollama hôte) et chaque usage (`mark_used`) dans un hash à part (`seen_models`, survit à la
libération), que `model_sync.persist_model_usage` (toutes les 10 min) rend au catalogue — même
résolution que la VRAM mesurée. Avant 60 jours de relevé (le 2027-02-04), RIEN n'est proposé : un
indice ancien (durée apprise, mesure) ne prouve pas l'absence d'usage depuis.
**La proposition** : `flag` (tâche nocturne `model_manager.flag_unused_models`, 02:10) marque
`extra_info['unused']` ; la supervision la montre (`unused_model`, après inspection : la page des
modèles filtrée « Inutilisés ») ; un ADMINISTRATEUR « Désinstalle » — contrôles qui se relisent sans
tirage REFAITS, puis la route `uninstall_model` (voie `unused_models` au journal), qui refuse un modèle
chargé ou des poids partagés — ou « Garde » (pas reproposé avant 60 jours). Rien sans lui.
**Mesuré sur la base réelle (lecture seule)** : simulation des tirages en 82 s ; sur 153 modèles
locaux installés, 80 comparés par un tirage, 23 tirés, 30 à tirage dépendant de l'élément, 49 hors de
tout select. Aujourd'hui : AUCUN proposé (relevé trop court). Rejoué au 61ᵉ jour sans nouvel usage :
35 proposés — dont 34 détecteurs de l'anonymizer, à tort (ci-dessous), et `fluid-speech-pro`.
Sans la règle du relevé entier, `reader:doctr` (dernier indice le 01/08) sortait le jour même : un
indice ancien ne dit rien des usages d'après. ⚠ **Trouvé en mesurant** :
l'anonymizer déclare `options_auto=True` alors que son « auto » est la COUVERTURE des classes
(`model_coverage.couvrir_classes`) : le tirage commun, joué sur son domaine, retient `LocateAnything-3B`
là où le lancement prend les détecteurs de visages et de plaques (curseur 50) — sans correction, ses
détecteurs seraient proposés à tort. ⚠ *Corrigé le jour même* : la phrase disait que « sa prévision
sous le select » annonçait ce modèle. Faux, mesuré à `api_model_options` : la prévision se TAISAIT
déjà, la liste réunissant plusieurs tâches sans les besoins de l'élément — c'est la SIMULATION qui ne
suivait pas cette règle. ✅ La règle vit une fois (`auto_model.forecast_is_silent`), lue par la
prévision ET par la simulation (`_draw_domains`) : une liste de plusieurs tâches compte comme un tirage
qui dépend de l'élément (l'anonymizer, l'imager), un « auto » par groupe tire dans chacune de ses tâches
(le composer, `resolve_model_choice`). Aucune déclaration `silent` à poser (elle aurait retiré l'entrée
« auto » de l'appariement, `select_match_meta`). L'anonymizer a reçu la prévision de son propre tirage
(`ROADMAP §17quater` A.4). **Remesuré après la correction** (revérification du 2026-12-06, lecture
seule, simulation en 136 s) : sur 153 modèles locaux installés, 27 comparés par un tirage, 14 tirés,
77 à tirage dépendant de l'élément, 49 hors de tout select ; aujourd'hui AUCUN proposé, au 61ᵉ jour
sans nouvel usage UN seul — `fluid-speech-pro`. Les 34 détecteurs de l'anonymizer n'en sont plus.
Un détenteur que le relevé ne sait pas rendre à une ligne (`avatarizer.musetalk:<pid>`, sans modèle)
est oublié au bout d'une semaine, comptée sur SA date (`persist_model_usage`) : l'expiration du hash
des usages, repoussée à chaque écriture, ne venait jamais tant que WAMA tournait.
Tenu par `tests_unused_models` (chaque condition, le tirage simulé, la marque, la décision),
`tests_vram_ledger.CycleDeVieTest` et `tests_vram_measured.ModelUsageIsHandedToTheCatalogueTest`
(le relevé), `tests_supervision` (la nature) — contre-épreuves faites.

## Session du 2026-12-08 — un même modèle proposé plusieurs fois (constat, rien de corrigé)

Relevé par Fabien sur la page des propositions : quatre cards « Nouveau » pour Drama-3
(`drama-3`, `drama-3-GGUF`, `Drama-3-GGUF`, `Drama-3-Windows-GGUF`) — *« Est-ce normal ou c'est que
le lien n'est pas géré dans la prospection ? »*. Mesuré en base le même jour : cinq propositions,
toutes écrites le 2026-10-23 par une recherche ciblée ; trois reconditionnements portent
`quantized_base = fishaudio/drama-3` (`Eng-Ahmd/Drama-3-Windows-GGUF`, `sakasegawa/drama-3-GGUF`,
`pentacoxian-dev/drama3-small-GGUF`), `Jmica/Drama-3-GGUF` aucun lien.
- **Le lien est géré à la RECHERCHE depuis le 2026-11-11** (`cc97e5852`) : un reconditionnement
  remonte à son original (`repack_original`), les variantes d'un retenu se regroupent
  (`seed_hf_search`, `prospector.py:2688-2712`). Les propositions du 23/10 lui sont antérieures et
  rien ne les a réécrites ; la PAGE, elle, ne regroupe pas ce qui est déjà proposé, alors que le
  lien est sur trois des quatre lignes.
- **Un trou d'ordre reste à la recherche** : le Hub rend les dépôts par téléchargements
  (`prospector.py:2644-2645`) ; un reconditionnement sans original déclaré qui passe AVANT son
  original (`Jmica/Drama-3-GGUF`, 269 530 téléchargements, contre 17 017 pour `fishaudio/drama-3`)
  est retenu seul, puis l'original l'est aussi — le regroupement ne compare un dépôt qu'aux retenus
  qui le PRÉCÈDENT, et seulement s'il porte lui-même un marqueur de quantification.
- Même lecture pour deux offres d'un modèle distant (GLM 5.2 et GLM 5.2 (TEE) sur OpenRouter, même
  `platform_ref`) : à MONTRER ensemble, pas à fusionner. La règle d'affichage — un CLASSEMENT par
  identité, montré comme un lot ; un finetune lu par parenté — vit au `CARD_DESIGN §4bis` (« Et le
  LOT dans un registre ? »).

✅ **Corrigé le même jour** (accord de Fabien : « regrouper les propositions déjà enregistrées et
combler le trou d'ordre » ; choix : à la LECTURE, rien d'effacé) :
- **Le nom se compare par MOTS entiers** (`names_the_same_model`, `_name_tokens`) — un numéro de
  version reste un mot : `comfyicu/LTX-2.5` n'est plus une variante de `Lightricks/LTX-2`. La règle
  sert aussi `quantized_variants` et la provenance.
- **Un reconditionnement reconnu au seul NOM** (`is_repack_name`) n'ajoute au nom de l'original que
  de l'emballage — un marqueur de quantification (`_QUANT_MARKERS`) ou une précision
  (`PRECISION_LABEL`, partagée avec `_GGUF_QUANT`) ; un même nom chez un reconditionneur connu
  (Comfy-Org). Le filtre lisait un marqueur jusque dans l'AUTEUR : `Comfy-Org/LongCat-Video-Avatar`
  passait pour une variante de `LongCat-Video`.
- **Le trou d'ordre** : `_originals_first` place chaque reconditionnement reconnu à son nom juste
  après son original quand le Hub rend les deux ; un original INSTALLÉ rend aussi « déjà chez nous »
  un reconditionnement que seul le nom relie.
- **Les propositions enregistrées** se regroupent à la lecture (`repack_proposals`) : l'original se
  lit à l'identité `quantized_base` (la relation `quantized` déclarée — le `base_model` seul aurait
  rangé l'affinage `TwIL-8B-ARA-Abliterated` sous `TwIL-8B`), sinon au nom ; parmi plusieurs copies
  du même nom, celle que d'autres DÉCLARENT pour original, puis la plus téléchargée. La page du
  catalogue (`api_models_db`), l'assistant (`list_ai_models`) et le compte de la supervision
  (`pending_candidates`) lisent la même règle ; l'original dit « Variantes proposées », et ses
  options d'installation offrent ses reconditionnements enregistrés (`proposed_repacks_of`).
  Mesuré en base : 231 propositions, **15 rangées** sous leur original (Drama-3 ×4,
  flux-3-image-klein ×3, LTX-2.5 ×2, parakeet-ultra ×2, Flux-2-Dev, Qwen-Image-2.1, Vdn-MiniMax-H3,
  LongCat-Video-Avatar). Gardes : `tests_named_search.ARepackIsGroupedUnderItsOriginalTest` (6,
  contre-épreuves rouges).
- ⏳ Restent à part : deux reconditionnements CoreML/MLX de parakeet-ultra (formats que rien ne
  charge ici, hors `_QUANT_MARKERS` par décision ; leur carte déclare l'original sans relation) ; un
  reconditionnement dont l'original est INSTALLÉ reste montré comme avant ; GLM 5.2 et GLM 5.2 (TEE),
  deux offres, attendent le classement montré en lot — l'esthétique de la mosaïque et des piles
  d'abord (Fabien, 2026-12-08).

## Session du 2026-12-09 — VibeVoice-ASR-HF : trois défauts de la route, vus en la menant

> Le modèle (`huggingface:microsoft/VibeVoice-ASR-HF`, 15,5 Go) doit remplacer la voie vendorisée
> `vibevoice` (Fabien : « Ok pour vibevoice »). Sa classe, `VibeVoiceAsrForConditionalGeneration`,
> n'existe que dans le transformers 5.22.2 de l'environnement « transformers » (4.57.6 dans « main »,
> import mesuré en échec). Menée par « Mener jusqu'à l'usage », la route s'est arrêtée trois fois,
> chaque fois sur un défaut de la ROUTE, jamais du modèle :

1. **Le plan envoyait au rôle `backend` un modèle sans anatomie**, que le rôle refuse
   (`run_backend.py` : `composition.components` + `runtime.engine` exigés, le backend lisant ses
   poids par `component_paths`). Le plan ne testait que le moteur. ✅ `913335804` : `anatomy_due`
   (`tool_api.plan_model_integration`) envoie au rôle `model` d'abord ; garde
   `tests_model_loaded_by.test_an_engine_without_backend_nor_anatomy_is_sent_to_the_model_role_first`.
2. **L'essai du backend proposé tournait dans l'environnement du RÔLE**, pas dans celui du modèle.
   L'environnement d'un modèle se dérive de la classe de son backend (`environment_runner
   .model_environments`) : avant la validation, aucun backend ne le sert, `model_environment` disait
   « ici ». ✅ `backend_proposals.trial_environment` dérive l'environnement de la classe PROPOSÉE
   (`model_environments(..., executor=)`) et `smoke` relance le même essai là-bas par le lanceur
   commun (`service_supervision.run_in_environment`, Django démarré dans l'environnement : 18 s
   mesurées), verdict relu sur la ligne `TRIAL_MARK`.
3. **Un `load()` qui rend False ne disait pas pourquoi** : le backend proposé attrapait l'`ImportError`
   et le journalisait, l'essai ne rendait que « a rendu False », et le rôle s'est repris deux fois à
   l'aveugle. ✅ `_load_refusal` recueille ce que le module du backend journalise en erreur pendant
   le chargement (`_ErrorCollector`) et le joint au verdict.

Gardes (`tests_backend_proposals` : `LoadRefusalTest`, `TrialEnvironmentTest`), contre-épreuves
rouges toutes quatre. Ces trois défauts sont la raison du chantier de supervision
(`WAMA_APP_GENERATION_ROUTE §10.8`) : deux lecteurs d'une même condition, un échec sans sa cause, un
service qui sert un code plus ancien que le disque.
⏳ Relancer le rôle `backend` (la proposition en attente a échoué pour la raison 2) ; puis comparer
l'ancien et le nouveau VibeVoice sur un même audio long à plusieurs locuteurs, avant de retirer la
voie vendorisée par la route.
✅ *2026-12-10/12* : rôle relancé, essai réussi dans l'environnement `transformers`, backend validé par
Fabien (« Valider » l'a écrit) puis commité à sa demande (`852f62c1a`) — route terminée, le modèle
sert le transcriber, le composer et le describer. « Valider » ne commitant rien, le module est resté
deux jours hors du dépôt : d'où l'intention d'un commit PROPOSÉ par l'assistant (`ROUTE §10.8.8`).
✅ *(relevé du 2026-12-26 : retrait fait le 16/12 (`70e8d1fc8`, `REMOVAL_LEDGER R304`), sans nouvelle
comparaison.)* Reste la comparaison sur un audio long, puis le retrait de `transcriber:vibevoice-asr` et
de la
librairie `vibevoice` — décision de Fabien.
🔄 *2026-12-16 — comparaison sur trois enregistrements SUMM-RE (19 à 20 min, 3-4 locuteurs), mesures
de WAMA (`ResultEvaluation`, même référence).* **L'ancienne voie n'est PAS encore mesurée** : ses
trois cards (#5865, #5867, #5869, WER 0,96-0,97) ne disent rien du modèle. Le backend vendorisé
générait au plus 512 jetons par morceau (défaut caché depuis `8061cfd96`, le worker n'en passant
aucun) : chaque morceau de 20 min s'arrêtait après ~54 s de parole, JSON coupé gardé brut —
1 822 caractères pour 29 474 attendus. Déjà vrai pour #48 (87 min, mars) ; les essais de 47 s (#141,
#157) restaient sous le plafond. ✅ `c8270a999` : plafond = celui que Microsoft publie pour ces poids
(32 768). ⏳ Rejouer les trois cards après la relance des workers GPU.
La voie HF (#5866, #5868, #5870), texte complet (27 807 / 16 599 / 18 646 caractères, segments
jusqu'à la fin, 4/3/4 locuteurs) — meilleur score de chaque enregistrement parmi les cards mesurées :

| enregistrement | VibeVoice-ASR-HF WER / CER | meilleur autre WER / CER (card) | cpWER HF / Whisper + pyannote | DER HF / Whisper + pyannote |
|---|---|---|---|---|
| 007a_ECRH | 0,263 / 0,205 | 0,279 / 0,225 (Whisper #752) | 0,250 / 0,341 | 0,319 / 0,341 |
| 012c_EBPZ | 0,258 / 0,190 | 0,266 / 0,191 (Whisper #1013) | 0,261 / 0,352 | **0,522** / 0,416 |
| 013c_EAPD | 0,278 / 0,215 | 0,305 (Whisper #938) / 0,240 (Qwen3-ASR #955) | 0,281 / 0,410 | 0,375 / 0,435 |

Temps : 1 033 s (chargement compris, 1ʳᵉ card), puis 376 et 389 s.

✅ *2026-12-16, suite — l'ancienne voie RETIRÉE sans être remesurée* (Fabien : « si le nouveau moteur
de vibevoice fonctionne bien, pas la peine de mesurer l'ancien. on le retire ») : `REMOVAL_LEDGER R304`.
Les autres moteurs de transcription relevés le même jour (Parakeet, Kyutai, …) relèvent du chantier
Transcriber : `docs/construction/ia/WAMA_QUALITE.md §9bis`, bloc du 2026-12-16.

## Veille 2026-12-13 — d'autres sources de bancs tiers, et le score unifié (proposition, rien de lancé)

> Demande de Fabien : *« benchLM et benchgecko ont des API […] On pourrait les ajouter comme sources de
> benchmarks pour améliorer la notation à priori des modèles. De plus, on pourrait regarder comment
> benchLM combine les scores »*, puis *« une recherche en profondeur des meilleures API benchmark […]
> y compris pour d'autres modalités »*. Recherche web du 2026-12-12/13 (quatre volets : texte, vision
> et documents ; audio et parole ; vision et autres modalités ; méthodes de combinaison), endpoints
> interrogés quand ils répondaient. **Une affirmation ici est une lecture d'un site tiers à cette
> date, pas une mesure de WAMA** — à refaire avant d'écrire un lecteur. La doctrine reste celle
> de `benchmark_sync.py` : une valeur par échelle, rang centile dans sa population, pont de versions
> seulement s'il est MESURÉ (≥ 8 paires, r ≥ 0,8) ; et un banc tiers surestime (mémoire
> « Benchmark tiers ≠ mesure WAMA », `WAMA_QUALITE`).

### Les deux sources demandées

- **BenchLM** (`data.benchlm.ai/v1`, MCP `mcp.benchlm.ai`) — 1 197 modèles, mis à jour chaque jour ;
  depuis le 2026-11-16 une recherche accepte un dépôt du Hub. ✗ **Pas comme source** : données
  CC BY-NC 4.0, gratuit à 1 000 lectures par mois, redistribution interdite sans licence (donc rien
  dans le dépôt public), affichage dans une app = offre « Commercial ». Son score unifié
  **BenchAlign v6.0** : un modèle de réponse à l'item à deux paramètres PAR CATÉGORIE (agentique,
  code, raisonnement…), calé sur un groupe FIGÉ de 92 modèles de référence ; un test manquant n'est
  jamais comblé (il élargit l'intervalle d'incertitude) ; aucun évaluateur au-delà de 40 % du poids ;
  rang « Supported » (plusieurs sources indépendantes) ou « Estimated ». Mais les FORMULES ne sont
  pas publiées (non reproductible), et 48 % de ses résultats sont publiés par les labos eux-mêmes,
  6 % seulement par des passages indépendants. La multimodalité pèse 0 % dans son score global,
  l'audio n'y est que suivi.
- **BenchGecko** (`benchgecko.ai/api/v1`, sans clé, MCP) — ✗ **inutile** : ses scores viennent
  d'autres classements, gardent la licence de leur éditeur, sans identifiant du Hub ; ses clés de
  bancs sont les noms de fichiers d'Epoch AI → aller à la source (ci-dessous).

### Sources proposées, dans l'ordre

1. **Les classements officiels du Hub, en entier** — le mécanisme que WAMA lit déjà pour l'OCR
   (`/api/datasets/<id>/leaderboard`, `modelId` = dépôt du Hub, sans clé ; aussi
   `/api/models/<dépôt>?expand[]=evalResults`). `?filter=benchmark:official` en liste **70** :
   documents (`datalab-to/omni_parse_bench`, `PaddlePaddle/Real5-OmniDocBench`,
   `llamaindex/ParseBench-2`, `llamaindex/ExtractBench`), vision (`MMMU/MMMU_Pro`, `Video-MME-v2`,
   `ScreenSpot-Pro`), texte (MMLU-Pro, GPQA, HLE), français (`facebook/multiloko`). ⚠ La plupart des
   valeurs sont déclarées par l'auteur du modèle (`verified:false`) — à dire à côté de la note ; sur
   omni_parse_bench le modèle du propriétaire du banc est premier. Licence des valeurs : non écrite.
2. **Epoch AI** (`epoch.ai/data/benchmark_data.zip`) — ~89 CSV + l'indice unifié ECI, **CC BY 4.0**
   (citer), lignes jusqu'au 2026-12-11. Noms de modèles = chaînes de version d'API (une table
   d'alias, `ALIAS`) ; pas d'OCR, pas de français. Son `benchmark_metadata.csv` dit l'échelle, la
   base aléatoire et le plafond de chaque banc.
3. **COLE** (Université Laval, `colebenchmark.org/api/leaderboard`, JSON sans clé, 132 entrées) —
   23 tâches de compréhension en français du Québec, noms = dépôts du Hub pour les modèles ouverts.
   Le meilleur signal pour le français écrit. Licence des résultats non écrite (code MIT) : demander
   aux auteurs ; l'API rend un champ `email`, à ne jamais lire.
4. **compar:IA** (ministère de la Culture, `ministere-culture/comparia-fr-arena`, Licence Ouverte
   Etalab 2.0, accès au Hub après acceptation) — les VOTES d'une arène en français ; leur page de
   classement est en panne, le classement se calculerait chez nous (Bradley–Terry, comme Arena).
5. **MTEB en français** — rien à télécharger : filtrer les résultats déjà lus (source `mteb`) sur les
   tâches françaises (Alloprof, Syntec… pour le reranking). Nom exact du banc à vérifier dans `mteb`.
6. **MVSep** (`www.mvsep.com/api/quality_checker/leaderboard`, JSON sans clé, 20 lignes par page) —
   la seule source vivante pour la séparation de pistes (SDR par piste, ~1 500 entrées). Noms libres
   (`algo_name`), jamais un dépôt ; licence non écrite ; sens des `dataset_type` à établir.
7. **LiveBench 2.0** — CSV statiques CC BY 4.0, chemins non documentés (`livebench.ai/data/<date>/
   table.csv`) ; Epoch en reprend la v1.
8. **WMT25 General MT** (`github.com/wmt-conference/wmt25-general-mt`, JSONL des jugements HUMAINS)
   — traduction ; noms d'affichage, licence non écrite, paire français↔anglais non confirmée.

À sonder (le Hub a limité les lectures) : `TTSDS2` (`ttsds/results`, 14 langues — le seul espoir
pour la voix en français), `3d-arena/3d-arena` (image → 3D), `UniGenBench` (image), Music Arena,
le classement ClonEval (clonage de voix). Pour mémoire : Open LLM Leaderboard (figé 2025-03-20) et
`le-leadboard` (français, figé 2025-08-01) ne valent qu'en historique ; HELM, l'Open VLM
Leaderboard (fichier en 404), OCRBench v2 (HTML), Aider, TTS Arena V2 (aucun export), VBench
(données privées) : périmés ou illisibles. **Bloqués par leur licence** : Scale SEAL (« tous droits
réservés »), Vals AI (aucune licence), KITTI (usage académique, HTML), les données CC BY-NC-SA.

**Sans aucune source lisible** : la voix en français, la diarisation (tableaux des cartes de modèles
seulement — pyannote, DiariZen), la détection de parole, le débruitage, le clonage de voix, la
synchro labiale, la profondeur, l'agrandissement d'image, les données personnelles en français. Pour
ceux-là, seule la mesure interne (`WAMA_QUALITE §10`) donnera une note.

### Le score unifié — ce que fait la littérature, et la proposition

- **Epoch (ECI)** : `score = σ(α_b (C_m − D_b))`, une capacité par modèle, une difficulté et une pente
  par banc, ajustées sur les cases OBSERVÉES (moindres carrés, régularisation 0,1) ; modèles à ≤ 3
  bancs écartés ; 179 modèles, 38 bancs ; code MIT (`epoch-research/benchmark-stitching`). Le plus
  proche de notre « pont », en reproductible.
- **Artificial Analysis** : moyenne à poids FIXES de bancs qu'il fait tourner LUI-MÊME (aucune case
  manquante par construction).
- **Arena** : Bradley–Terry avec intervalles, deux modèles à égalité si leurs intervalles de rang se
  chevauchent.
- **HELM** (taux de victoire moyen) : sans échelle commune, mais dépend du groupe comparé — ajouter
  un modèle faible a réordonné deux forts.
- **Compléter les cases manquantes** (BenchPress, rang 2) : par construction une équivalence
  inventée.
- Toutes ces méthodes ont été validées sur **84 à 179 grands modèles de langage**, jamais sur la voix,
  l'OCR ou l'audio (quelques dizaines de modèles), et **aucune ne documente un « plus bas est
  meilleur »** (WER). Sous ~10 modèles communs, l'accord entre deux bancs varie jusqu'à ±0,25
  (Perlitz, « benchmark agreement testing », arXiv 2407.13696) : un seuil fixe y est fragile.

**Proposition (à trancher par Fabien)** : (a) lire l'ECI d'Epoch comme UNE échelle mesurée de plus
pour les modèles de langage, plutôt que refaire ce calcul chez nous ; (b) garder « une échelle à la
fois » ailleurs, avec des égalités quand les intervalles se chevauchent ; (c) qu'un « plus bas est
meilleur » n'entre dans une combinaison que par une transformation DÉCLARÉE au
`benchmark_meta` ; (d) revoir le seuil fixe du pont (r ≥ 0,8) pour un accord jugé contre la
distribution des autres accords — décision de Fabien. Rapport complet (anglais, une URL par
affirmation) : rédigé dans un dossier temporaire de la session, non versionné — l'essentiel est ici.
↳ *(relevé du 2026-12-26 : absorbée par l'indice unifié (décisions du 19/12, `4bd1e4612`) ; reste
l'examen à fond de BenchLM, dont aucune trace n'a été trouvée.)*

## Session du 2026-12-14 — DeepSeek-OCR, prospecté par la route : les bancs publiés suffisent

Demande de Fabien : *« commence par faire une prospection via la route et les benchmarks. A voir si
la mesure interne est nécessaire »* (question de départ : Albert ou DeepSeek-OCR apportent-ils quelque
chose à l'OCR de WAMA ?).
- **La route** : l'outil `search_models` de l'assistant (compte de Fabien, avec son accord) —
  propositions seules, rien de téléchargé. Écrit : `proposed:hf:deepseek-ai/DeepSeek-OCR` (tâche
  `ocr`, 6,2 Go), `proposed:hf:unsloth/DeepSeek-OCR` (son reconditionnement, 6,2 Go, gardé à part :
  il ne déclare pas son original) et `proposed:ollama:deepseek-ocr:latest` (6,23 Go, rangé en
  `text-generation` — la tâche n'est pas lue depuis la bibliothèque d'Ollama). `DeepSeek-OCR-2` était
  écarté : sa carte publie `image-text-to-text` (l'ARCHITECTURE, un VLM) et tague `ocr` (la TÂCHE),
  et la recherche ne lisait la carte que d'un dépôt NOMMÉ exactement. ✅ Corrigé le même soir à la
  demande de Fabien (« il faut régler ça pour image-text-to-text ») : une carte hors balayage entre
  par la tâche qu'elle déclare, nommée ou non (`seed_hf_search`, garde `tests_named_search.
  DesignatedRepoOutsideTheSweepTest`) ; un VLM qui ne fait que décrire reste dehors (captioning,
  par Ollama). Un VLM sert déjà l'OCR dans WAMA, en SECONDE lecture (`reader/utils/model_config.
  VISION_SPEC`, 2026-12-04) : mesuré ce jour-là, un OCR + un VLM laissent plus d'erreurs que deux OCR.
  Les propositions sont sur la page du model manager, filtre « Proposés par IA » (237 ce soir) ;
  une recherche ne notifie pas, son résultat s'affiche sous son champ — lancée par script, elle
  ne s'est donc montrée nulle part.
- **Les bancs publiés** — les classements officiels que la chaîne des bancs charge déjà
  (`benchmark_sync.load_hf_benchmarks`, lus sans rien écrire ; valeurs DÉCLARÉES par les auteurs) :

  | banc | DeepSeek-OCR | DeepSeek-OCR-2 | le mieux classé déjà installé |
  |---|---|---|---|
  | olmOCR-Bench | 75,7 | 76,3 | LightOnOCR-3-4B 86,3 · chandra-ocr-2 85,8 |
  | MDPBench | 51,8 | — | chandra-ocr-2 79,7 · PaddleOCR-VL-1.6 78,9 |
  | Real5-OmniDocBench | 73,99 | 73,01 | PaddleOCR-VL-1.6 93,19 · GLM-OCR 90,32 |

- **Verdict** : sur les trois bancs, DeepSeek-OCR est sous ce que WAMA sert déjà, de 10 à 28 points
  — au niveau de GLM-OCR seulement sur olmOCR-Bench. La mesure interne (`bench --task ocr`,
  fr-bench-pdf2md) n'est pas nécessaire pour l'écarter : les valeurs comparées sont toutes déclarées
  par leurs auteurs, sur la même échelle par banc, et trois bancs différents donnent l'écart dans le
  même sens. Elle le deviendrait pour un candidat CLASSÉ au niveau de nos modèles. ⏳ Les trois propositions
  restent sur la page du model manager : les rejeter est la décision de Fabien.
- **Côté Albert** : `lightonocr-3-4b` est le même modèle que celui installé en local (Q8_0) ;
  `mistral-ocr-4-1-1` est réservé aux administrations partenaires (absent de la liste ouverte au
  compte). LightOnOCR-2 n'est plus servi nulle part dans WAMA. Au passage, un défaut de NOM trouvé et
  corrigé : Albert range le 2-1B parmi les alias du 3-4B (`WAMA_LLM.md`, « Revérifié le
  2026-12-14 ») — ligne relue après relance (alias `lightonai/LightOnOCR-3-4B` seul, provenance
  juste, fenêtre 262 144), manifestes de `lightonocr-3-4b` et `whisper-large-v3` réexportés en ne
  levant que leurs alias (`manifest_export --lifted body.extra_info.aliases`).

## Veille 2026-12-14 — amélioration audio : quels modèles gardent les propriétés de la source

Demande de Fabien, après la correction des canaux (`enhancer/README.md §Audio`) : *« il n'y a pas
des options des modèles qu'on aurait raté ? […] Il y a peut-être aussi de meilleurs modèles à
investiguer »* (liste fournie : ClearerVoice-Studio, Resemble Enhance, DeepFilterNet, AudioSR, SAM
Audio, SpeechBrain, NeMo). Recherche web en lecture seule (sous-agent), métadonnées tirées des API
GitHub, PyPI et du Hub le jour même ; le comportement fréquence/canaux LU dans le code officiel
quand c'est écrit. **Rien n'est proposé au catalogue ni installé ; les chiffres de qualité sont ceux
des auteurs ou de bancs tiers, jamais une mesure WAMA** (`feedback` : un banc tiers surestime).

**L'option ratée — la fréquence de la source, chez nos moteurs eux-mêmes :**
- **DeepFilterNet 3** : son outil officiel REMET la sortie à la fréquence d'entrée
  (`df/enhance.py:88-89` du site-packages, `resample(audio, df_sr, audio_sr)` puis `save_audio(..., sr=audio_sr)`,
  relu dans le venv) et traite les canaux comme un lot (`enhance()`, `bs = audio.shape[0]`). Notre
  backend écrit à 48 kHz (`audio_enhancer.py:431`, `:470`) : c'est notre intégration qui s'en
  écarte, pas le modèle.
- **Resemble Enhance** : sortie à 44,1 kHz par conception (`resemble_enhance/inference.py:128-140` du site-packages,
  tout est ramené à `hp.wav_rate`, rendu tel quel) — c'est un modèle qui ÉTEND la bande.
- **Inworld voice-isolator** : 48 kHz, mono (le contrat `read_input`).
- La quantification : tous nos moteurs écrivent du 16 bits (`audio_enhancer.py:282`, `:431` via
  `df/io.py:75` du site-packages, `:470` ; `sam_audio_backend.py`, `demucs_backend.py:244`), sauf l'isolateur
  (flottants, `voice_isolator_backend.py:150`).

**Candidats relevés** (détail des sources : rapport de la veille, non versionné ; à reprendre par la
route avant toute décision) :

| modèle | usage | fréquence rendue | canaux | licence code / poids |
|---|---|---|---|---|
| ClearerVoice-Studio MossFormer2_SE_48K | débruitage | **celle de la source** (outil officiel, `clearvoice/networks.py::write_audio`) | stéréo canal par canal | Apache / Apache |
| ClearerVoice MossFormer2_SR_48K | super-résolution vocale | 48 kHz (voulu) | stéréo | Apache / Apache |
| TF-GridNet (référence URGENT 2025) | restauration universelle | **celle de la source** (8–48 kHz natif) | non trouvé | ESPnet Apache / CC-BY-4.0 |
| UniPASE (2026) | restauration universelle | **celle de la source** par défaut | non géré | MIT / Apache |
| Sidon v0.1 | restauration multilingue | 48 kHz (article) | mono | MIT / MIT (variantes CC BY-NC) |
| LavaSR (2026) | extension de bande | 48 kHz (voulu) | non trouvé | Apache / Apache |
| AudioSR | super-résolution tout audio | 48 kHz | **canal 0 seul** | MIT / Apache (basic) |
| Apollo | restauration musicale (MP3) | 44,1 kHz imposé | stéréo gardée | CC BY-SA / CC BY-SA |
| SpeechBrain SepFormer / MetricGAN+ | débruitage 16 kHz | 16 kHz | 1ᵉʳ canal | Apache / Apache |
| NVIDIA NeMo (SB, flow matching) | débruitage, dérévérbération | 16 kHz | mono | Apache / **CC-BY-NC-SA** |
| VoiceFixer, Smule Renaissance, SonicMaster | restauration | 44,1 / 48 kHz | mono / mono / stéréo forcée | MIT ; SonicMaster dépend d'un VAE Stability à accès contrôlé |

**Effet sur la reconnaissance** (publications tierces, à rapprocher de `WAMA_QUALITE` : le
débruitage changeait peu Whisper et effaçait la parole lointaine sur deux enregistrements) : les
artefacts du débruitage dégradent l'ASR plus que le bruit résiduel (Iwamoto et al., Interspeech
2022, arXiv 2201.06685) ; SAM Audio avant Whisper augmente le WER dans toutes les configurations
testées (arXiv 2603.04710) ; MetricGAN+ dégrade dans 40 configurations médicales sur 40 (arXiv
2512.17562) ; au défi URGENT 2025, le meilleur système discriminatif améliore l'exactitude, un
génératif pur passe sous le signal brut et hallucine à faible rapport signal/bruit (arXiv
2505.23212).

🔄 *(relevé du 2026-12-26 : MossFormer2_SE_48K choisi et livré le 16/12 (`467001e2c`) ; TF-GridNet,
LavaSR et MossFormer2_SR_48K restent à décider.)* **Décision de Fabien** : quels candidats mener par la
route (`/route-modele`) puis mesurer au banc
de WAMA — en tête pour un débruitage fidèle, MossFormer2_SE_48K (rétablit fréquence et canaux,
Apache) et TF-GridNet URGENT 2025 (fréquence native, discriminatif) ; pour l'extension de bande,
LavaSR et MossFormer2_SR_48K.

### Seconde passe, même jour — les BANCS (demande de Fabien : « regardes les benchmarks »)

Fabien : *« ClearerVoice me semble un bon 1ᵉʳ choix à intégrer. Pour NeMo, on a déjà un moteur
NeMo dans wama. Et on n'a pas d'usage commercial. »* Recherche web en lecture seule (sous-agent),
chaque chiffre marqué [A] = des auteurs, [T] = banc tiers. Rapport complet et pièces téléchargées :
scratchpad de session, non versionnés.

**Deux faits qui changent la lecture de la première passe :**
- **Resemble Enhance, notre moteur, DÉTRUIT le contenu** sur un banc tiers (NVIDIA, sous-ensemble
  44,1 kHz du test URGENT 2025, ASR OWSM v3.1) : exactitude des caractères **83,65 → 47,22**,
  similarité du locuteur 0,80 → 0,57, SI-SDR −15 [T] (arXiv 2603.02641, tableau 2). Son mode
  génératif invente des aigus ET des phonèmes.
- **NVIDIA RE-USE** est le seul modèle publié qui améliore à la fois la qualité perçue et la
  reconnaissance sur tous les sous-ensembles (CAcc 91,05 contre 90,64 pour l'entrée à 48 kHz ;
  89,17 contre 81,29 sur l'ensemble) [A] — et il bat ClearVoice sur toutes les métriques du même
  banc (ClearVoice y est évalué par NVIDIA). Entrée 8–48 kHz, sortie à la MÊME fréquence, 9,6 M
  paramètres. Coût : dépendance à `mamba-ssm` (extension CUDA compilée, roue torch 2.9 / py3.12
  non vérifiée), pas de paquet pip. Licence NVIDIA non commerciale (une variante OpenMDW existe).

**Débruitage fidèle, chiffres :**

| modèle | PESQ VB-DMD 48 k | CAcc banc NVIDIA (entrée → sortie) | licence | intégration |
|---|---|---|---|---|
| MossFormer2_SE_48K (ClearerVoice) | 3,15 [A] | 90,64 → 89,92 [T] (quasi neutre) | Apache | paquet `clearvoice` 0.1.2 : `numpy<2` et épinglages ⇒ `no_deps` probable ; poids `.pt` 222 Mo ; tire ses poids au 1ᵉʳ usage dans `checkpoints/` RELATIF au dossier courant ⇒ à charger par `network_wrapper().load_args_se()` + `checkpoint_dir` déclaré (route, fichiers déclarés) ; choisit lui-même le GPU par `nvidia-smi` (`torch.cuda.set_device`, global) |
| DeepFilterNet 3 (en place) | 3,03 [A, tableau ClearerVoice] | non mesuré | MIT | — |
| Resemble Enhance (en place) | 2,84 [A, tableau ClearerVoice] | **83,65 → 47,22** [T] | MIT | — |
| RE-USE (NVIDIA) | — | 90,64 → 91,05 [A] | NVIDIA NC | `mamba-ssm` |
| TF-GridNet URGENT 2025 | — | neutre à légèrement positif [T] | CC-BY-4.0 | ESPnet |

**Restauration forte (enregistrements très dégradés)** : UniPASE (dWER sous l'entrée bruitée sur
DNS-2020 [A], CAcc 87,28 contre 81,29 [T] ; 2,6 Go, mémoire linéaire avec la durée ⇒ fenêtres ;
MIT/Apache) ; Sidon (multilingue, MIT pour v0.1 ; PESQ 1,73 [T]).

**NeMo** (licence CORRIGÉE : les trois modèles NVIDIA du Hub sont **CC-BY-NC-SA-4.0**, pas
Apache/CC-BY-NC — acceptable, WAMA n'a pas d'usage commercial) : `se_den_sb_16k_small`
(débruitage) et `se_der_sb_16k_small` (déréverbération), 25 M paramètres, 16 kHz mono, WER
12,18 → 4,13 [A] mais **mesurés seulement sur leur propre domaine** (25 h d'anglais lu,
WSJ0-CHiME3) ; `sr_ssl_flowmatching_16k_430m` est un modèle à AFFINER, il ne fait rien tel quel.

**Extension de bande** (reconstruire les aigus absents : un fichier rangé à 8 ou 16 kHz, un
enregistrement téléphonique) — se mesure par la distance spectrale (LSD) et ViSQOL, jamais par le
contenu : FLowHigh (meilleur ViSQOL d'un banc tiers réentraîné [T] ; licence des poids non
déclarée), LavaSR v2 (LSD au niveau d'AP-BWE [A], 50 Mo, Apache, `git+` ⇒ origine figée à un
commit), MossFormer2_SR_48K (aucun banc comparatif). AudioSR écarté (pire LSD des bancs tiers,
`numpy<=1.23.5`, incompatible py3.12).

**Avant la transcription** : toutes les études trouvées avec un ASR moderne (Whisper, Parakeet)
mesurent une BAISSE après débruitage, discriminatif compris (NCSN++M : 94,1 → 91,4 avec Whisper
turbo [T], arXiv 2605.12107). Rien n'a mesuré DeepFilterNet 3 avant Whisper.

🔄 *(relevé du 2026-12-26 : point 1 livré le 16/12 (`467001e2c`) ; points 2 à 5 toujours à décider.)*
**Proposition, décision de Fabien attendue :**
1. **Intégrer MossFormer2_SE_48K** par la route (choix de Fabien, confirmé par les bancs : meilleur
   que DeepFilterNet et Resemble en PESQ, neutre pour la reconnaissance, Apache). Points à régler à
   l'intégration : `no_deps`, poids en fichiers déclarés lus par chemin, choix du GPU global.
2. **Resemble Enhance : le restreindre à ce qu'il fait bien** — l'extension de bande d'un fichier
   rangé bas (téléphone) — et le retirer du débruitage par défaut, après une mesure WAMA de son
   effet sur nos propres transcriptions (le banc tiers dit 83,65 → 47,22).
3. **RE-USE en second**, si la roue `mamba-ssm` existe pour notre pile (à vérifier avant tout).
4. **NeMo `se_den_sb_16k_small`** : peu coûteux (NeMo est déjà là), mais 16 kHz et un domaine
   d'entraînement étroit — à mesurer, pas à mettre par défaut.
5. **Ne pas débruiter par défaut avant la transcription** (déjà la position du Transcriber, à
   garder).

### 2026-12-15 — MossFormer2_SE_48K sur la route, et trois manques de la route comblés

> Suite de la veille ci-dessus : le modèle retenu, mené par la route jusqu'à l'app. Les étapes
> datées suivent ; leurs restes sont regroupés en fin de chantier (« Restes du chantier »).

Décision de Fabien : *« installe ClearerVoice »*, puis, sur un « Valider » refusé : *« On ne fait rien à la
main pour les installations, on éprouve la route. »* Le premier essai avait lancé le rôle `model`
sur un dépôt hors catalogue (`--hf`) sans lire le plan ; une ligne de catalogue se DÉCOUVRE, elle
ne naît pas d'un manifeste — d'où le refus. Refait par le plan (`plan_model_integration`) :
- **poids** — la carte du Hub est muette (aucune tâche ni étiquette : `search_models` ne la trouve
  pas). Voie de la route : rôle `scout --hf … --seed_candidate`, puis `install_model` ; 212 Mo dans
  `AI-models/models/speech/MossFormer2_SE_48K/`, ligne `huggingface:alibabasglab/MossFormer2_SE_48K` ;
- **manifeste** — moteur « clearvoice ». Le rôle `model` (gemma-4 sur Albert) avait corrigé la clé et
  le `platform_ref` mais laissé `source.ref` et `extra_info.description_source` sur le dépôt
  ModelScope : `role_utils.enforce_identity` impose désormais la provenance `AIModel:<clé>` (576
  manifestes sur 576), et la description de la card est hors de la proposition (`OWNED_ELSEWHERE`) ;
- **librairie** — le rôle `librarian` concluait « ni installé ni lisible sur PyPI » : le proxy
  coupe la fiche JSON de `clearvoice` au même octet quand elle n'est pas compressée (11 024 sur
  19 508), et celle de `requests` une fois compressée. `role_utils.fetch` la demande compressée
  puis brute sur une coupure (garde `tests_dev_ai_bridge`). Proposition : `clearvoice==0.1.2`
  dans un environnement NEUF « clearvoice » (il déplacerait numpy 2.3.5 → 1.26.4, librosa,
  soundfile, rotary-embedding-torch ; ni `no_deps` ni un épinglage ne l'accueillent dans la
  référence), sa pile proposée à côté, et quatre dépendances absentes de la référence proposées
  par le même rôle : `python_speech_features`, `scenedetect`, `torchinfo`, `yamlargparse`.

**Le même jour, pas d'environnement à part** (Fabien : *« Fais d'abord un test de ClearerVoice sur
numpy 2.3.5. Je veux éviter de multiplier les venv si possible. »*). Mesuré hors du dépôt, paquets
posés sans dépendances, poids de la route, aucun téléchargement : MossFormer2_SE_48K tourne sur la
pile de référence (numpy 2.3.5, librosa 0.11, soundfile 0.13, rotary-embedding-torch 0.9.1, torch
2.9.1, GPU) — voix de synthèse noyée dans un bruit rose, SI-SNR 8,2 → 16,3 dB, 48 kHz stéréo, 43 s
pour 7 s au premier passage. Seul `np.int`, retiré de numpy 2, resterait à patcher, dans un AUTRE
modèle (`clearvoice/models/frcrn_se/conv_stft.py:80,153` du site-packages, FRCRN_SE_16K). Des quatre dépendances,
`yamlargparse` seule est importée pour le débruitage ; `venvs/transformers` porte aussi numpy 2.3.5.
- les quatre validées puis installées par `install_library` (simulation propre, rien ne bouge) ; la
  proposition « environnement clearvoice » et sa pile rejetées ;
- relancé, le rôle a posé `no_deps` (étape 2 de `settle_library_constraints` : plus aucun paquet
  neuf) — et l'installeur l'a REFUSÉ : depuis le 2026-12-08, une installation `no_deps` qui romprait
  les exigences propres de la librairie l'est (`library_index.new_ruptures`), et le rôle ne les
  regardait pas. Le venv principal en tenait déjà 66 de cette nature, posées avant la garde
  (deepfilternet et facenet-pytorch : `numpy<2` ; resemble-enhance : numpy 1.26.2, librosa 0.10.1,
  soundfile 0.12.1). Comblé (décision de Fabien, « Combler la route ») : `constraints.unmet_requirements`
  (`WAMA_MANIFEST_SPEC`) — le rôle nomme ces exigences, l'administrateur les accepte en validant,
  la garde des ruptures n'écarte qu'elles (garde `tests_library_install`, quatre contre-épreuves
  rouges) ;
- les manifestes des quatre n'étaient pas entrés au corpus à leur validation : l'export d'une
  librairie extraite lit le paquet INSTALLÉ, absent à ce moment ; réexportés après installation
  (`manifest_export <clé> --kind library`). ⏳ que l'installation réexporte d'elle-même (« Restes
  du chantier », 4).

Validée, `clearvoice` 0.1.2 s'installe par la route (simulation propre, numpy 2.3.5 intact). Un
second manque, au corpus : la proposition entre au magasin sous la source `proposal`, et « Valider »
RÉEXTRAYAIT le paquet (`extract_library` écrit `constraints: {}`) — `no_deps` et les épingles
acceptées n'atteignaient jamais `manifests/libraries`, seule clearvoice était dans ce cas (mesuré
sur tout le registre). `corpus.follow_measured_library` : une librairie validée qui porte des faits
mesurés (`constraints`, `install.environments`) suit son magasin, en manifeste AUTORÉ — l'export la
relit ensuite sans écart (`manifest_export clearvoice --kind library --check`). Garde
`tests_manifest_proposals`, contre-épreuve rouge.

Le rôle `backend` (albert indisponible, relais ILaaS qwen-3.8-27b) a rendu un module refusé à
l'essai — `network_wrapper.load_args_se()` sans `model_name` —, et l'une de ses reprises a
TÉLÉCHARGÉ les poids (212 Mo) dans `checkpoints/` à la racine du dépôt (retiré à la main) : le
constructeur `CLS_MossFormer2_SE_48K` appelle `self.load_model()`, qui tire le dépôt du Hub quand
le fichier repère `last_best_checkpoint` manque sous un chemin RELATIF. Deux manques de la route :
1. la lecture `download_calls._graph` rangeait les fonctions par leur nom nu — tous les `__init__`
   (et les `__call__`) d'un paquet n'en faisaient qu'un, situé au premier rencontré, et instancier
   une classe ne menait à rien. Le rôle avait lu « `__init__` », situé à la ligne 16 d'un
   `__init__.py` de clearvoice. Désormais un
   constructeur se nomme par sa CLASSE (une parente par `super().__init__`), l'appel d'une
   instance par `Classe.__call__` (et `self.<attribut>(…)` y mène) : clearvoice lit 10 entrées,
   dont les six `CLS_*`, `ClearVoice` et `network_wrapper.__call__` ;
2. `check_source` ne cherchait ces appels que dans le code d'un moteur VENDORISÉ : un moteur pip
   passait le contrôle, et l'essai exécutait le téléchargement. `engine_code_roots` lit le clone
   ou les paquets installés (`pip_engine_roots`, la même lecture que la matière du rôle) ; le
   refus dit quoi construire à la place (« `MossFormer2_SE_48K` (classe, …) — sans `load_model` »).
   Comme l'essai ne tourne que sur un module accepté par les contrôles, une variante qui télécharge
   n'est plus exécutée. Gardes `tests_backend_proposals` (VendoredEngineCheckTest, deux cas),
   contre-épreuves rouges. *(Retiré pour une librairie pip à la revérification du 2026-12-16 —
   elle refusait 27 des 35 backends en place : voir plus bas.)*

Relancé sur la route comblée (2026-12-15, soir) : contrôles verts, plus aucun poids tiré, mais
l'essai a buté trois fois de suite — chaque reprise corrigeait l'erreur rendue et rencontrait la
suivante (`model_name` non posé avant `load_args_se`, poids chargés dans l'enveloppe au lieu du
réseau, signal à une dimension au décodage) ; la série s'arrêtait à deux reprises. Décisions de
Fabien : *« fais continuer les reprises tant que chacune avance »*, et *« le modèle doit être
guidé pour le backend »*, *« il doit aussi pouvoir trouver les exemples les plus proches pour
s'inspirer »*. Comblements :
1. `TRIAL_REPRISES` devient un PLAFOND (5) : les reprises continuent tant que l'essai échoue sur
   une erreur JAMAIS rencontrée dans la série (`run_backend.trial_advanced`). Comparée à la seule
   précédente, une série qui oscillait entre deux erreurs « avançait » à chaque tour (vécu : cinq
   reprises pour rien) ; et une erreur s'identifie par l'exception et l'appel qui l'a levée, SANS la
   ligne du module proposé (`trial_error` — la même erreur aux lignes 248 puis 249 comptait pour
   un progrès) ;
2. la matière servait des NOMS (« n'en appeler aucune »). `documented_entries_material` sert
   désormais, pour l'entrée que cite l'usage publié (fiche pip, ou doc d'inférence d'un clone),
   le CODE de chaque pas jusqu'au téléchargement (`download_calls.download_chain`, la branche du
   modèle demandé d'abord — `ClearVoice` → `network_wrapper.__call__` → `CLS_MossFormer2_SE_48K` →
   `load_model`), les chargeurs que chaque pas appelle (`load_args_se`, `MossFormer2_SE_48K`,
   `_load_model`), le pas qui télécharge NOMMÉ sans son code, et ce que l'instance appelée fait
   pour traiter (`ClearVoice.__call__`). Budget partagé comme les chargeurs de l'entrée ; une
   classe trop longue est servie par son constructeur (`parameter_uses`), une méthode sans
   paramètre par ses lignes en `self.`, et le résumé garde les VARIABLES LOCALES qu'emploient les
   lignes retenues (sans elles, `load_args_se` perdait `parser = yamlargparse.ArgumentParser` et
   ses options : le rôle a pris l'argparse standard). `download_calls.key_source` lit le code d'une
   clé du graphe (fonction, constructeur, `Classe.__call__`) ; `_instance_calls` suit un attribut
   qui reçoit une instance (`self.wrapper = Wrapper()`) même nommé autrement que sa classe ;
3. une reprise reçoit le CODE de la fonction du moteur qui a levé, quand le verdict la nomme
   (`raised_material` : « levé par decode_one_audio_mossformer2_se_48k, decode_batch.py:422 », du site-packages),
   lue dans le FICHIER nommé — clearvoice définit ce nom dans deux fichiers.
Les « exemples les plus proches » : `neighbours` servait déjà les backends du vivier par tâche,
contrat puis moteur — ici `voice_isolator_backend.py` (même tâche, librairie pip, point de contrôle
par `component_paths`) ; ce qui manquait était l'exemple de la LIBRAIRIE, ce qu'elle exécute
elle-même. Gardes `tests_dev_ai_bridge` (étapes servies, reprise qui n'avance pas, oscillation,
code qui a levé, variables locales du résumé, plafond) ; contre-épreuves en processus rouges.

### 2026-12-16 — en service, la card a saturé la carte : la porte découpe, l'essai joue une minute

Backend validé par Fabien, WAMA relancé, première card audio de l'Enhancer (90 s) : `CUDA out of
memory`, les 24 Go de la carte pris. Cause lue dans la librairie : son chemin FICHIER
(`clearvoice/utils/decode.py`, site-packages) découpe seul au-delà de `one_time_decode_length` (20 s, par fenêtres
de 4 s — `config/inference/MossFormer2_SE_48K.yaml:14-15`) ; la variante PAR LOTS que le backend
appelle (`decode_batch.decode_one_audio_mossformer2_se_48k`) décode d'un seul bloc quelle que soit
la durée. L'essai de 6 s ne pouvait pas le voir. Décision de Fabien (choix A) : la PORTE découpe,
selon une durée DÉCLARÉE par le backend — pas chaque backend à sa façon. Comblements :
1. `AudioEnhancementBackend.WINDOW_SECONDS` (aucune par défaut) : la durée qu'un moteur prend d'un
   bloc. `audio_enhancement_base.windowed` écrit d'abord la coupe de la card, puis passe au moteur
   des fenêtres qui se recouvrent d'une seconde (`audio_decode.per_window`) et recompose UN son de
   la durée d'entrée, fondu linéaire sur les recouvrements, écrit au fil de l'eau ; sans fenêtre
   déclarée, le fichier entier, comme avant. La docstring d'`enhance` (seule consigne du rôle) dit
   de déclarer la fenêtre et de ne rien découper soi-même ;
2. l'essai joue une MINUTE par le chemin de la porte (`backend_proposals.restored_long`, sur
   processeur, mémoire bornée par `RLIMIT_AS` à 12 Go au-dessus de l'existant — un garde-fou, pas
   une mesure de la carte). Un moteur qui décode d'un bloc et sature est refusé, et le verdict dit
   quoi déclarer ; `long_seconds_out` entre dans `SMOKE_MARKS` : une proposition essayée avant ne
   se valide plus ;
3. « levé par » nommait un cadre de torch (`forward, linear.py:134`) : `failure_text` saute
   désormais les bibliothèques de calcul (torch, numpy) et nomme l'appel du MOTEUR qui a causé
   l'erreur ;
4. le worker GPU gardait 22 Go en cache après l'échec : le squelette rend la mémoire du cache CUDA
   à l'issue d'une tâche en échec (`resource_governor.release_cached_vram`, appelé dans le `finally`
   de `run_item_task` — sans importer torch là où il n'est pas chargé).
Mesuré sur le code du backend validé : sans fenêtre, refusé (« d'un seul bloc ») ; la même copie
avec `WINDOW_SECONDS = 20`, 60,0 s rendues, coupe 3,0 s. ⚠ Voice Isolator ne déclare aucune fenêtre :
valide, mais rien ne borne sa mémoire sur une entrée très longue — non touché. *(Corrigé le soir
même, à la lecture de la librairie : sa mémoire EST bornée — `inworld_voice_isolation` découpe
elle-même par blocs de 12 s, `model.py:748-797` ; aucune fenêtre n'est due.)* Gardes étendues :
`tests_backend_contract_routing` (fenêtres, coupe, recomposition, fondu, progression),
`tests_backend_proposals` (passe longue, marque, cadre du moteur), `tests_task_skeleton_contract`
(cache vidé à l'échec seul, jamais sans CUDA démarré) ; contre-épreuves en processus rouges.

### 2026-12-16, soir — éprouvé en service, puis revérification complète

Backend à fenêtre validé par
Fabien (`WINDOW_SECONDS = 20`), WAMA relancé : la card #1528 de l'Enhancer (90 s en stéréo) rend
90,0 s, deux canaux, 44,1 kHz, en 305 s (`467001e2c`). Mesuré HORS service, au même commit : une
fenêtre de 20 s de MossFormer2_SE_48K prend **6,1 Go** sur la carte (2,5 s : 1,1 Go ; 10 s :
3,2 Go), contre `vram_gb` 0,3 au catalogue, qui ne compte que les poids. *(Corrigé le soir même :
ce paragraphe disait « mesuré pendant ce passage ».)* Ce n'est pas un trou neuf : c'est le
`ROADMAP §Gouvernance des ressources` point **c** (« le pic d'EXÉCUTION n'est pas instrumenté » —
la mesure au chargement est une résidence, `memory_manager.py:425-428`), et la pratique en attendant
est de DÉCLARER un pic mesuré dans `vram_gb` (Demucs, `model_registry.py:2185-2188`). Le pic de
23 Go relevé sur la carte pendant la card n'est pas attribuable : WSL ne donne aucun chiffre par
processus, et un passage nocturne d'une autre instance tournait.

*Voice Isolator, en clair.* Il est au select audio de l'Enhancer (`options_source='catalog'`, tâche
`audio-enhance`) et se choisit à la main. « Automatique » ne le tire jamais : aucune note de qualité
au catalogue, le tirage s'arrête au palier `vram`, dont le score linéaire ne retient que les
extrêmes. Sa mémoire est bornée par la librairie (blocs de 12 s, ci-dessus) : rien à corriger de ce
côté. Son essai long de la passe de 60 s n'a rendu aucun verdict lisible (seul un avertissement de
torch) : non concluant, et la borne `RLIMIT_AS` mesure la mémoire du PROCESSEUR — un moteur sain
sur carte peut y être refusé à tort (⏳ à mesurer avant de s'y fier).

*Revérification (relecteur au contexte neuf, puis chaque écart confronté au code) :*
1. 🔴 **BLOQUANT — le contrôle du 2026-12-15 refusait le parc.** Lire le code d'une librairie PIP
   par les noms appelés : mesuré sur les backends EN PLACE, **27 refusés sur 35** — Voice Isolator,
   Whisper, Kokoro, tous ceux de diffusers et de transformers (`from_pretrained`, `load`, `resize`
   mènent au Hub ; transformers en donne 7 784 noms). Un nom ne dit pas si le chargeur reçoit un
   chemin installé. Corrigé : `check_source` ne lit plus que le CLONE d'un moteur vendorisé ; l'essai
   tourne dans un dossier courant VIDE (`_in_an_empty_folder`), et un fichier qui y apparaît le fait
   échouer en le nommant — ce que clearvoice faisait (212 Mo sous `checkpoints/`) se MESURE au lieu
   de se deviner. La matière « ce que la librairie télécharge » n'est plus servie d'emblée au rôle
   (7 784 noms « à ne pas appeler », dont le chargeur d'un chemin) : seulement à la reprise qui suit
   un essai ayant déposé des fichiers (`run_backend.self_download_material`).
2. Le son recomposé par fenêtres était RÉÉCRIT en 16 bits entre deux fenêtres : `write_kept` prend
   un `codec`, la porte écrit la coupe en `pcm_f32le` (garde : un signal à 2,5·10⁻⁵ revient à moins
   de 2·10⁻⁶, quand un pas de 16 bits vaut 3·10⁻⁵).
3. `per_window` bornait ses fenêtres par la durée SONDÉE : une durée illisible faisait passer le son
   entier d'un bloc au moteur — le défaut même que la fenêtre évite. Il lit désormais jusqu'à la fin
   RÉELLE du son (la durée ne sert qu'à la progression), refuse un moteur qui change de fréquence
   d'une fenêtre à l'autre, écrit en RF64 (au-delà de 4 Go), et ne rouvre pas de fenêtre quand le
   son s'arrête pile au bord de la précédente (elle n'aurait porté que le recouvrement — vu par une
   contre-épreuve restée verte, la garde ne passant jamais par ce bord).
4. DeepFilterNet découpait lui-même (au-delà de 10 min, fenêtres de 120 s : 81 lignes de
   `_enhance_windowed`) : il passe par la porte — un seul découpage dans WAMA. ⚠ Porté d'abord avec
   `WINDOW_SECONDS = 120`, il découpait dès 2 min ce qu'il rendait d'un bloc : mesuré sur 4 min de
   parole réelle (SUMM-RE), rendu identique au bit près hors des jointures, mais **18 à 27 dB** de
   rapport signal/écart pendant ~6 s après la jointure de 120 s (modèle récurrent reparti à froid)
   et **2,7 dB** sur la dernière fenêtre, réduite à 2 s. Corrigé avant tout commit : il déclare
   **600 s**, son ancien seuil (rien en deçà de 10 min n'est découpé, comme avant), et la porte
   donne des fenêtres ÉGALES quand la durée est connue (plus de reste de 2 s, pour tout moteur).
5. `media_probe.probe_audio_encoding` recopiait la liste des codecs sans perte d'`audio_decode` : il
   la lit (`LOSSLESS_CODECS`) et lit le flux par `probe_audio`.
6. Trois gestes du model manager vidaient le cache CUDA chacun à sa façon (`release_vram`,
   `clear_gpu_memory`, `clear_gpu_cache`) : tous passent par `release_cached_vram`, qui vide CHAQUE
   carte.
7. Une tâche coupée par sa limite de temps ne rendait pas le cache CUDA (`failed` non posé dans la
   branche `TaskTimeLimitExceeded` du squelette).
Gardes : `tests_backend_contract_routing` (signal faible en flottant, `per_window` avec ou sans
durée connue), `tests_task_skeleton_contract` (limite de temps, deux cartes, trois gestes délégués),
`tests_media_marks` (fenêtre de DeepFilterNet), `tests_backend_proposals` (dossier vide),
`tests_dev_ai_bridge` (matière servie après un dépôt seulement). Contre-épreuves en processus :
voir le commit.
Ce qui reste : « Restes du chantier », ci-dessous.

### 2026-12-16, soir — trois restes simples soldés (`bbd4662f2`)

La **durée 0,0 des cards audio** — le dépôt, la désignation et « Envoyer
vers » la lisaient par `get_media_info`, un lecteur VIDÉO qui échoue sur un son, l'erreur avalée ;
les huit cards audio de l'Enhancer portaient 0,0, chips et ETA compris. *(Corrigé à la
revérification du même soir : le dépôt par chemin, option A de la vue audio, ne la lisait pas du
tout.)* Elle se lit désormais par la sonde commune, `media_probe.learn_duration` (d'abord une
fonction de `enhancer.views`, importée par le gestionnaire de fichiers : ramenée au commun à la
revérification). Par URL, l'ingest commun la lit quand le modèle la déclare —
`WAMA_INGEST['duration_field']`, à côté de `size_field` et `title_field` ; les deux cards de
l'Enhancer, vidéo comprise, la déclarent. Jamais déduite de `MediaDurationMixin` : la `duration` du
Composer est la durée DEMANDÉE (`composer/models.py:39`). Les cards
existantes gardent leur 0,0 (aucune écriture sur la base réelle). Et la **normalisation des noms de
distribution** : `library_index._normalise` se disait PEP 503 mais remplaçait caractère par
caractère, quand `spec_distribution` réduisait les suites de `-_.` ; les deux passent par
`packaging.utils.canonicalize_name`, la lecture de `model_installer`. Et un trou de la veille,
vu en relançant les gardes des librairies : les quatre dépendances de clearvoice étaient entrées au
corpus **sans rôle** (`LibraryRoleTest` rouge), l'extraction ne lisant le rôle qu'au corpus alors
que le registre tenait celui du manifeste validé. Elle le reprend désormais du registre
(`library.registry_role`, la lecture déjà faite pour une librairie vendorisée,
`_vendor_manifest_from_registry`) — pour une librairie que le corpus ne connaît PAS encore
seulement (resserré à la revérification : un rôle retiré du corpus revenait du registre). Les
quatre au corpus : `engine`, le rôle de ce qui fait tourner un moteur et de ses dépendances
(`library.py:159-163`). Aucune n'est importée par le code de WAMA : `torchinfo` et `yamlargparse`
par clearvoice seul (`clearvoice/network_wrapper.py:3`, site-packages), `scenedetect` et
`python_speech_features` aussi (`clearvoice/utils/video_process.py`, site-packages) — ces deux-là
portaient `processing`, repris de la proposition, corrigé à la revérification. Le registre garde
l'ancien rôle de trois d'entre elles (`processing` ×2, vide pour `yamlargparse`) jusqu'à leur
prochaine projection.
Gardes : `tests_panel_memory.AudioPanelMemoryTest` (durée au dépôt et à l'envoi),
`tests_source_ingest.IngestFilledFieldsTest` (durée par URL, champs nommés existants),
`tests_library_install` (acceptation écrite `Shared__Lib`), `LibraryRoleTest` (rôle repris du
registre, le corpus d'abord, jamais quand le corpus connaît la librairie) ; contre-épreuves rouges.

### Restes du chantier (relevés et vérifiés au code le 2026-12-16)

Regroupés ici pour qu'une reprise de ce chantier les trouve tous ; chacun renvoie à son domicile
quand il en a un autre.
1. **Pic d'exécution de MossFormer2_SE_48K** (6,1 Go par fenêtre de 20 s, `vram_gb` 0,3) — relève
   du `ROADMAP §Gouvernance des ressources` point **c**, déjà consigné (instrument manquant :
   aucun `max_memory_allocated` dans `wama/`). En attendant, la pratique du dépôt : déclarer le pic
   mesuré dans `vram_gb` (Demucs, `model_registry.py:2185-2188`) — pour ce modèle, par la route
   (son manifeste), jamais à la main. ⏳ décision de Fabien.
2. **En-tête périmé et `import os` inutilisé** du backend
   (`common/backends/mossformer2_se_48k_backend.py:12`, `:26`) — écrit par la route : il se reprend
   par le rôle `backend`, jamais à la main.
3. **Une acceptation `unmet_requirements` vaut pour toute version et tout environnement**
   (`library_index.accepted_unmet`) — voulu « nommément » ; la borner à une version est une
   décision. ⏳ Fabien.
4. **L'installation d'une librairie ne réexporte pas son manifeste au corpus** : `install_library`
   n'appelle pas `corpus.follow` (relu ce jour) ; les quatre dépendances de clearvoice ont été
   réexportées à la main par `manifest_export <clé> --kind library`, deux fois (15/12, 16/12).
5. **Rôles au registre en retard sur le corpus** : `yamlargparse` (vide), `scenedetect` et
   `python_speech_features` (`processing`) — le corpus dit `engine` ; le registre suit à la
   prochaine projection (aucune écriture sur la base réelle sans accord).
5 bis. **La jumelle `enhancer_01` n'apprend aucune durée** : ses dépôts générés (`upload`,
   `audio_upload` de `enhancer_01/views.py`) n'appellent ni `learn_duration` ni l'analyse du média
   de l'app réelle (`_analyze_media` : largeur, hauteur, durée de la vidéo — écart antérieur), et
   `codegen/views_gen.py` ne lit aucune durée ; son ingest par URL n'aura `duration_field` qu'après
   réexport du manifeste `enhancer` et régénération (le manifeste porte ce jour le travail non
   commité d'une autre instance). Relève du chantier « portage des apps + codegen des jumelles »
   (`PROJECT_STATUS §PASSATION 2026-12-16`) : une lecture déclarée au manifeste, portée par le
   générateur, jamais écrite dans la jumelle.
6. **Cards audio existantes à 0,0 s** : 8 cards, dont 5 ont encore leur fichier (comptes 1 et 189) —
   les recalculer est une écriture sur la base réelle. ⏳ accord de Fabien.
7. **L'essai en dossier vide n'a pas été rejoué sur les backends pip déjà validés** (mesure à
   faire, lourde : chaque essai charge un modèle).
8. **Essai long de Voice Isolator non concluant** : la borne de l'essai long est celle de la mémoire
   du PROCESSEUR (`backend_proposals.bounded_memory`, l. 916-919 le disent) ; un moteur sain sur
   carte peut y être refusé à tort.
9. **DeepFilterNet au-delà de 10 min** : jointures entre fenêtres de 600 s (modèle récurrent
   reparti à froid) — comme avant le portage, qui découpait dès 10 min en fenêtres de 120 s.
10. **Voice Isolator jamais tiré par « Automatique »** : pas de notes de qualité — chantier de la
    cartographie des notes (§5 ci-dessous), pas de celui-ci.

## Cartographie des notes — 2026-12-16 : ce que les sources donnent, ce que WAMA garde, ce qu'il lit

> Demande de Fabien : *« il faut une cartographie complète de tous les indices et sous-indices qu'on
> récupère. S'ils sont correctement enregistrés et stockés relativement aux modèles et correctement
> utilisés »*, et *« un système qui réaligne les notes par comparaison entre benchmarks pour ajuster
> des notes devenues inexistantes »*. Tout ce qui suit est MESURÉ ce jour, en lecture seule : les
> caches des sources (`logs/benchmarks/source_*.json`, synchro de la veille), une réponse brute
> d'AA (`language/models/free`), le parquet `text` de l'Arena, et les 612 lignes du catalogue hors
> propositions. Rien n'a été écrit en base.

### 1. Ce que chaque source DONNE, et ce qui en est gardé

| source (provenance) | catégories et population | gardé sur la ligne | donné, mais pas lu |
|---|---|---|---|
| **AA** (indépendant) | LLM : 801 entrées, indice v5 non nul pour 189 (154 identifiables) ; médias : Elo T2I 73, édition 56, TTS 79, T2V 33, I2V 35, musique 13 + 16 | l'indice v5 (porteur de 65 lignes) ; six sous-indices de DOMAINE v5 (`family_scores` : finance, stratégie, droit, santé, ingénierie, économie — 80 lignes) | `pricing` (4 prix par million de jetons), `performance` (jetons/s, temps du 1ᵉʳ jeton, durée totale), coût de l'indice, date de sortie. Les champs `coding_index` et `agentic_index` existent encore… nuls pour les 801 |
| **Arena** (indépendant, VOTES) | 7 sous-ensembles (texte 310 identifiables, vision 140, document 44, image 74/54, vidéo 44/43) | l'Elo `overall` (porteur de 80 lignes, présent sur 121) | **28 catégories sur 29** (`benchmark_sync.py:776-777` ne garde que `overall`) : `coding` (422 modèles), `math`, `hard_prompts`, `instruction_following`, `multi_turn`, `longer_query`, `expert`, `french` (306)… ; l'intervalle `rating_lower`/`rating_upper` et la variance |
| **Open ASR** (indépendant) | FR 39, EN 60 | WER, RTFx, WER par jeu (7 lignes) | — |
| **MTEB** (indépendant) | 117 | score moyen et par tâche (4 lignes) | — |
| **Linagora** (indépendant sauf ses modèles) | 33 | WER sur 7 jeux (2 lignes porteuses) | — |
| **Classements officiels du Hub** (auto-déclaré) | OCR : olmOCR-Bench 25, MDPBench 19, Real5-OmniDocBench 23 ; ParseBench VIDE | valeur, provenance (5 + 1 lignes) | les ~66 autres classements officiels (veille du 2026-12-13) |
| **Tableaux d'auteurs** (auto-déclaré) | COCO, ImageNet, pose, DOTA, olmOCR-2 | 27 lignes | — |

⚠ `logs/benchmarks/source_published.json` (1 135 h) est un cache ORPHELIN d'une ancienne clé de source
(la clé est `published_tables`) : rien ne le lit.

### 2. Ce que porte une ligne du catalogue (`AIModel`)

- `quality_index` (a priori structurel, `model_quality.py`) : **18 lignes sur 612**.
- `benchmark_index` (la valeur du porteur, la source de plus haute priorité) : **219 lignes**.
- `benchmark_meta` : par porteur `scale`, `direction`, `population`, `percentile_rank` (219),
  `population_range` (188) ; **toutes les échelles qui notent la ligne** `scales[]` (192) ;
  `history` (213 — la dernière note vue par échelle, depuis le 2026-12-05) ; `family_scores` (82 :
  les six domaines v5, et `coding` 16 / `agentic` 14 hérités de la v4) ; `stale_since` (29 : AA v4
  ×20, Arena ×5, AA v5 ×2, Elo image ×2) ; `bridged` : **0**.

### 3. Ce que le tirage LIT (`model_selector._quality_ladder`, l.346-455)

Mesure interne → sous-indice de famille (`benchmark_family`, seul `coding` est demandé : le domaine
`dev` de l'assistant et le niveau développement) → échelle unique → échelle commune → échelle la plus
partagée → rang centile dans la population la plus partagée → a priori. Un étage ne classe que s'il
compare au moins deux modèles ; une note retirée n'entre aux étages inter-échelles que par son pont.
Le seuil d'admission (développement, assistant outillé) lit le rang dans la population la PLUS LARGE
(`admission_percentile_values`).

### 4. Ce qui n'est pas exploité, ou ne peut pas l'être

1. **Les six sous-indices de domaine d'AA v5 ne disent presque rien de plus que l'indice** : sur 124
   modèles, ingénierie contre indice général, r = **0,995**. Ils sont gardés, aucun tirage ne les
   demande — et il n'y a pas de quoi.
2. **Le sous-indice `coding` n'a plus aucune source** : AA le publie à `null` pour les 801 modèles,
   et les 16 valeurs v4 gardées n'ont aucune paire (aucune ligne n'a à la fois `coding` et une note
   Arena ou v5 dans son historique).
3. **Le pont (`bridge_for`) ne s'est jamais posé** : il ne relie que deux versions d'un même
   classement (`scale_lineage`, l.2083) et ne lit ses paires que dans l'historique du CATALOGUE —
   lequel n'a commencé qu'après le retrait de la v4. Aucune ligne n'a les deux notes : le pont v4 → v5
   ne sera jamais mesurable sur nos données.
4. **Un pont ENTRE classements, mesuré sur les POPULATIONS des sources** (entrées AA × Arena appariées
   sans ambiguïté par `_match`) :

   | catégorie | paires | corrélation | verdict au seuil actuel (≥ 8 paires, r ≥ 0,8) |
   |---|---|---|---|
   | LLM (indice v5 × Elo texte) | 100 | **0,41** | ✗ — les deux mesures ne rangent pas les modèles pareil |
   | LLM (chaque domaine v5 × Elo texte) | 98-100 | 0,41-0,49 | ✗ |
   | image (T2I) | 17 | **0,93** | ✓ |
   | édition d'image | 18 | **0,93** | ✓ |
   | vidéo (T2V / I2V) | 8 / 9 | 0,66 / 0,65 | ✗ |

   ⚠ L'appariement « sans ambiguïté » relie parfois deux variantes de raisonnement d'un même modèle
   (« Sonnet 5.5 (Medium) » à « (xHigh) ») : la corrélation LLM en est un peu sous-estimée, pas
   renversée. Sur les modèles de langage, une préférence humaine et une batterie d'épreuves
   mesurent deux choses différentes : une droite de l'une à l'autre inventerait l'équivalence.
5. **Les tirages ne se mesurent pas** : `sync_benchmarks --dry-run` dit les NOTES qui changeraient,
   rien ne dit quels TIRAGES changeraient. Aucune commande ne photographie « qui est tiré, pour quelle
   tâche, à quel cran du curseur, pour quel profil de compte » avant et après un changement de note.

### 5. Proposition (✅ décision de Fabien)

*(relevé du 2026-12-26 : photo des tirages (`0aa0125eb`), indice unifié (`4bd1e4612`) et banc du code
(`60622bbbc`) sont livrés, ce titre n'attend plus de décision.)*

Dans l'ordre, chaque marche mesurée par la précédente :
- **(i) La photo des tirages** — l'instrument des essais/erreurs : pour chaque tirage déclaré (tâche ×
  famille × cran du curseur × classe de compte : local seul, avec distants), le modèle tiré, calculé
  sur les notes en mémoire ; rejouée avant/après toute modification (synchro, pont, seuil, nouvelle
  source), elle rend la liste NOMINATIVE des tirages qui changent. Sans elle, aucune des marches
  suivantes ne peut prouver qu'elle ne régresse pas.
- **(ii) Lire ce qu'on télécharge déjà** : les catégories de l'Arena utiles à un métier (`french`,
  `instruction_following`, `multi_turn`… comme échelles à part, jamais mêlées à `overall`), et son
  intervalle de confiance (deux modèles dont les intervalles se chevauchent sont à égalité — veille du
  2026-12-13, (b)) ; la vitesse et le prix d'AA, pour l'axe coût des modèles distants.
- **(iii) Le pont ENTRE classements**, là où l'accord est MESURÉ (l'image aujourd'hui), paires lues
  dans les populations des sources ; pour les modèles de langage, où deux bancs ne s'accordent pas,
  une estimation à plusieurs bancs à la fois (l'ECI d'Epoch, veille du 2026-12-13 (a), à LIRE plutôt
  qu'à recalculer), jamais une droite.
- **(iv) Le code sans votes** : une source qui FAIT TOURNER des épreuves de code (les bancs d'Epoch AI,
  CC BY 4.0 — à vérifier à la lecture : lesquels sont passés par Epoch lui-même, sur quels modèles), à
  défaut les classements officiels du Hub (auto-déclarés, dits comme tels) ; et à terme la mesure
  interne des rôles de développement de WAMA, qui primera.

### 6. ✅ (i) La photo des tirages — livrée le 2026-12-16

Décision de Fabien, le jour même : *« commence par la photo des tirages, puis on déroule »*.
`manage.py draw_snapshot --save <nom>`, puis après tout ajustement `--compare <nom>` : la liste
NOMINATIVE des tirages qui changent (modèle tiré ou étage qui a classé). Domicile :
`services/draw_snapshot.py` ; garde `tests/tests_draw_snapshot.py`.
- **Ce qui est photographié, par les points d'entrée réels du tirage** (aucune copie de leur
  logique) : chaque select de modèle déclaré au schéma d'une app, et chaque tâche d'un select qui en
  réunit plusieurs (`resolve_model_choice`) ; le modèle d'un process par sa tâche ; le tour de
  l'assistant par famille d'épreuves (`resolve_turn_model`, qui reçoit pour cela `quality_intent` et
  `report`) ; les rôles de développement (`development_model(report=…)`). Pour chaque tirage : le
  modèle tiré, l'étage, la phrase qui le dit, les modèles CONSIDÉRÉS.
  ✅ **2026-12-20, famille `service`** (demande de Fabien : « ajoute le traducteur à la photo des
  tirages ») : le modèle qu'une BRIQUE commune tire pour un compte hors de tout select — le
  traducteur commun, par son entrée `translator.drawn_translator(user, report=…)`, sans curseur
  (aucune card ne porte le sien). C'est le troisième tirage de la tâche `translation`, distinct de
  `task|translation` (local seul) et du select de l'app Translator (curseur, `options_cloud`) ; il
  était le seul des trois que la photo ne voyait pas, alors qu'il sert les prompts de toutes les
  apps, la recherche de la médiathèque, le Describer et l'outil de l'assistant. Première photo
  (4 comptes × 3 états) : `gemma-4-31b` pour les comptes ouverts au distant, par la mesure interne
  au repos (les deux candidats comparés) et par le banc à 12 et 6 Go libres (translategemma, 8,1 Go
  plus la marge, n'y tient plus) ; translategemma pour un compte « 100 % local » au repos, et AUCUN
  candidat à 12 et 6 Go — le service retombe alors sur `LOCAL_MODEL` sans tirage, ce que la photo
  rend visible ; le système, toujours local sans tirage. Garde : `tests_draw_snapshot`
  (`test_the_common_translator_is_photographed_through_its_own_draw`), contre-épreuves rouges
  (famille retirée, rapport non transmis).
- **La machine est posée** (`machine_at`) : VRAM libre 24 / 12 / 6 Go, aucun résident, rien de
  saturé, aucune source en panne — sinon deux photos ne se comparent pas. ⚠ « Aucun résident » ne
  valait, jusqu'à la revérification du soir, que pour le registre partagé : la colonne `is_loaded`
  (Ollama) restait lue — le modèle Ollama chargé à la dernière synchro pouvait gagner sous le curseur
  de déchargement. Corrigé (chaque ligne lue y est remise à faux), garde étendue ; la photo de
  référence a été REPRISE après le correctif (l'ancienne : `…_before_rest_fix.json`). Mesuré :
  **180 tirages sur 6 765 changent, et les 180 avaient pour ancien choix une ligne marquée chargée**
  — `onnx-community/Kokoro-82M-v1.0-ONNX` et `microsoft/VibeVoice-ASR-HF`, pas des modèles Ollama (les
  tirages `transcription`, `text-to-speech`, `synthesizer.tts_model`, `avatarizer.tts_model`). ⚠ Le
  commentaire de `model_selector.py:1042` (« rien dans le dépôt n'écrit jamais `is_loaded=True` ») est
  donc faux aujourd'hui : qui l'écrit pour ces deux lignes, et si leur marque est périmée (elle fait
  gagner ces modèles sous le curseur de déchargement dans les VRAIS lancements), reste à établir.
- **Ce qu'elle ne voit pas** (même revérification ; détail dans la docstring du module) : un select
  `silent` y est tiré par la règle COMMUNE, pas par celle de son app ; un affinage qui dépend de
  l'élément y est vide ; « 0 en erreur » ne compte que ce qui lève — les sélecteurs rattrapent leurs
  erreurs (un échec se lit « sans modèle »). Restent lus tels quels :
  le catalogue, les comptes, les vitesses apprises, l'inventaire des backends.
- **Mesuré** : deux photos sans rien changer, 0 écart sur 1 804 tirages (état « repos »). Photo de
  référence `logs/draw_snapshots/baseline_2026-12-16.json` : **6 765 tirages** (47 selects d'app,
  41 tâches, 2 familles de l'assistant, les rôles de développement ; le système et les comptes
  administrateurs ; 3 états ; curseur 0/15/50/85/100), 0 en erreur, 225 sans modèle à tirer.
- **Ce qu'elle montre déjà** :
  1. au curseur 50, carte au repos, **190 tirages sur 450 se décident par la TAILLE seule** (étage
     `vram` : aucune note de qualité dans le lot) ; 79 par un banc, 50 par la mesure interne, 39 par
     l'échelle commune, 35 sans rien pour départager ;
  2. **le coding se décide au vote** : le tirage `coding` de l'assistant rend exactement celui de
     `general` (étage `benchmark`, jamais `family`), et les rôles de développement d'un compte qui
     ouvre Albert et ILaaS tirent `gemma-4-31b-it` à l'étage `common_scale` — l'échelle commune du
     lot y est l'Elo TEXTE de l'Arena, parce que `deepseek-v4-flash` n'a que lui (gemma 1 442,9 ;
     qwen-3.8 1 437,7 ; deepseek 1 431,8), alors qu'AA v5 met qwen-3.8 à 20 et gemma à 4.
- ⏳ **Revérification du 2026-12-16 — DEUX énumérations des sélecteurs d'app, à réunir** (écart de ma
  main, non ramené en fin de session parce qu'il change des propositions de désinstallation) :
  `unused_models._draw_domains` (par `auto_model.catalog_fields`, dédoublonné par NOM : il perd le
  sélecteur `model` VIDÉO de l'imager, mesuré — la vidéo n'y est jamais tirée ; découpe une liste de
  tâches seulement pour `options_auto == 'group'` ; écarte ce qui dépend de l'élément) et
  `draw_snapshot._app_draws` (par schéma, garde les deux sélecteurs de l'imager ; mais découpe TOUTE
  liste de tâches — tirages en trop, qu'aucun lancement ne fait). Cible : UNE énumération dans
  `auto_model`, dédoublonnée par (nom, domaine), lue par les deux ; mesurée par la photo ET par les
  propositions d'`unused_models` avant/après. Lié, préexistant : `named_catalog_field` désigne un
  sélecteur par son NOM — le `model` vidéo de l'imager y rend les affinages de l'image.

### 7. Les bancs de code — veille du 2026-12-16, et la place d'un indice multi-bancs

Veille par un agent, chiffres et URL dans son relevé ; **vérifié à la main** ce qui suit, le reste
est à confirmer à la lecture :
- AA publie `coding_index` NUL pour les 801 entrées (mesuré, §1) ; ses épreuves de code par banc
  (Terminal-Bench 2.1/4.1, FrontierCode-AA) ne sont servies que par l'API payante (relevé de
  l'agent, page de l'API injoignable à la vérification).
- **Epoch AI : CC BY 4.0, vérifié** (`README.md` de `benchmark_data.zip`). Couverture de NOS modèles
  mesurée sur l'archive : SciCode 6 (épreuve « en révision » chez AA), WeirdML 5, ALE-Bench 5 —
  aucun de nos petits locaux (gemma4:12b, gemma4:e4b, qwen3.5:4b).
- **L'indice de capacités d'Epoch (ECI, multi-bancs, intervalle de confiance publié)** couvre 7 de
  nos modèles de langage, dans un ordre que l'Elo de l'Arena ne donne pas : deepseek-v4-flash 154,3 ;
  qwen 3.8 27B 151,3 ≈ Qwen4-35B-A3B 151,2 ; gemma 4 31B 145,5 ; gpt-oss-120b 140,3 ≈ mistral
  medium 3.5 140,2 ; llama 3.1 8B 111,1 — c'est la marche (iii) pour les modèles de langage.
- **Qwen 4, vérifié** : `Qwen/Qwen4-35B-A3B` (Apache-2.0, 35B dont 3B actifs), `qwen4:latest` chez
  Ollama = 35b-a3b, 37 Go. Sur les bancs de code de l'agent, il devance qwen3.8 27B (Terminal-Bench
  4.1 chez AA 21,2 contre 5,6 ; LiveBench 77,8 contre 69,3 — à confirmer à la lecture).
- Bancs à écarter selon la veille : LiveCodeBench (désaccord avec les bancs agentiques), SWE-bench
  Verified (contaminé), Aider, BigCodeBench, EvalPlus (figés). Seule une mesure INTERNE couvrirait nos
  petits locaux (Terminal-Bench est Apache-2.0).
→ *2026-12-16, Fabien* : **pas de source payante** — le code se notera par des sources libres (Epoch,
LiveBench…) et la mesure interne. L'ECI comme échelle des modèles de langage : **non tranché** ; il
demande de « creuser encore les sources », BenchGecko compris, en confrontant leur ORDRE à celui des
bancs les plus sûrs — sites sans API compris, lus pour CONTRÔLER l'ordre, pas pour l'importer.

**Confrontation des ORDRES, 2026-12-16 soir** (agent ; vérifié à la main : méthode et notes de
BenchGecko à la source, son ρ recalculé). ⚠ BenchLM et BenchGecko avaient DÉJÀ été examinés, avec la
proposition de score unifié (a)-(d) : « Veille 2026-12-13 » plus haut — cette confrontation la
complète, elle ne la remplace pas. Lecture d'appui choisie avant de comparer (une lecture parmi
d'autres, PAS une source sûre — Fabien : « il n'y a aucune source fiable visiblement ») : les
épreuves de Terminal-Bench passées par AA (tiers, notées par exécution, tâches de 2026) — TB 2.1
pour le parc (10 de nos 11 modèles), TB 4.1 pour placer Qwen 4 ; pages publiques lues pour
contrôle, non importables (données réservées). Son ordre : Qwen4-35B-A3B > deepseek-v4-flash ≈ qwen3.8 27B
> mistral medium 3.5 ? gemma 4 31B > gemma 4 12B ≈ gpt-oss-120b ≈ qwen3.5 4B > mistral small 4 >
gemma 4 e4b ≈ llama 3.1 8B (≈ : dans une erreur type ; « ? » : paire contestée, six sources mettent
gemma devant).

| source (accord avec la référence, rang de Spearman) | n | lecture |
|---|---|---|
| bancs d'AA par épreuve (TB-Hard, SciCode, FrontierCode) | 7-8 | 0,87-0,93 — non importables |
| Vals (TB 2.1, SWE-V) | 3-4 | 1,00 — « tous droits réservés », tableaux archivés |
| LiveBench 2.0, code et agentique (CC BY 4.0) | 3 | 1,00 — Qwen 4, qwen3.8, gemma 31B seulement |
| Epoch ALE-Bench (CC BY 4.0) | 5 | 0,90 |
| **ECI d'Epoch** (indice GÉNÉRAL, CC BY 4.0) | 7 | **0,79** — met deepseek et qwen3.8 devant Qwen 4 (intervalles qui se chevauchent avec qwen3.8) |
| Epoch WeirdML | 5 | 0,70 |
| BenchLM, score de code (CC BY-NC 4.0) | 7 | 0,89 — IRT par catégorie (BenchAlign v6.0) sur AA, Vals et chiffres d'auteurs ; e4b devant 12b — ⚠ PAS investigué à fond ce soir-là |
| **BenchGecko**, score unique | 7 | **0,18** — 9 paires sur 21 à l'envers |
| Arena, Elo texte global (votes) | 3 | gemma devant deepseek et qwen3.8 : l'ordre inverse de la référence |

- **BenchGecko ne comble pas le trou** (sa page de méthode, lue le 16/12) : il AGRÈGE (Epoch, AA, LMArena,
  LiveBench, Aider, SWE-bench, SEAL…), ne fait passer aucune épreuve de code (ses « Gecko Tests » :
  identité, refus, date de coupure, coût du tokenizer…), et son score unique est la moyenne des bancs
  ramenés entre 0 et 100 sur la population — un indice général, sans index de code. Ses lignes de code
  pour nos modèles sont celles d'Epoch, d'AA et de LiveBench v1, déjà lisibles à la source.
- **Aucune source libre ne couvre nos petits locaux** (gemma 4 12B / e4b, qwen3.5 4B, llama 3.1 8B) :
  seuls les anciens bancs d'AA les notent. Et aucune ne mesure nos QUANTIFICATIONS Ollama. Seule une
  mesure interne (Terminal-Bench est Apache-2.0) les classera.

→ *2026-12-16, Fabien, sur ce relevé* : « tu tires des conclusions un peu rapides ». (1) **L'usage non
commercial de BenchLM n'est pas un problème** — ce qui compte est s'il CLASSE bien, et il est cité,
une référence nouvelle : à investiguer correctement (couverture de nos modèles, catégorie code,
« Supported » / « Estimated », intervalles, part des chiffres d'auteurs), pas à écarter. (2) Son
avis sur nos modèles : **gemma 4 31B est bon, peut-être devant deepseek-v4-flash, et bien meilleur
que mistral medium 3.5** — la lecture d'appui met mistral medium devant gemma : c'est elle qu'il faut
suspecter sur cette paire (six sources disent comme Fabien). (3) **« Aucune source fiable : on n'a pas
le choix que d'agréger, confronter, unifier proprement, comme BenchLM »** — c'est la proposition
(a)-(d) de la veille du 2026-12-13, qui reste à trancher et à construire.
⏳ Suite (chantier « notes, évaluations, bancs, route backend des modèles ») : investiguer BenchLM à
fond ; puis une unification PROPRE (une estimation à plusieurs bancs, intervalles compris, contrôlée
contre les ordres lus sur les sites sans API), chaque pas mesuré par `draw_snapshot --compare
baseline_2026-12-16`. Rien n'est changé dans le tirage à ce jour.
↳ *(relevé du 2026-12-26 : décidé le 19/12 et en service dans le tirage depuis le 20/12 (`4bd1e4612`,
`2a9c9af2c`, `5cc6c0cd1`) ; reste la vidéo, non servie.)*

## Session du 2026-12-18 — Qwen 4 par la route, et un modèle qui VOIT classé dans chaque tâche qu'il sait faire

**Qwen 4 installé par la route** (`ollama:qwen4:latest`, Q4_K_M, 36 Go sur disque ; la VRAM
consignée est le poids disque — un MoE dont tous les poids se chargent, déchargé en partie sur le
processeur). Le dépôt GGUF « Uncensored » proposé n'est pas installé (Fabien).

**Ce que la prospection disait, confronté au code.** Relancée sur `Qwen4-35B-A3B`, elle écartait
21 dépôts « tâche hors de ce que WAMA installe (image-text-to-text) ». Présenté d'abord comme une
règle — **faux** : Fabien n'a jamais décidé d'écarter un modèle qui lit les images (« un VLM
pourrait, s'il est bon, faire aussi de l'OCR »). L'écart venait d'un commentaire de `HF_TASKS`
(« doublon du rôle Ollama `vlm` », un choix de VOLUME du balayage) lu ensuite comme une exclusion,
et d'un alias `image-text-to-text` → `captioning` (le describer) que les distants contournaient déjà
(`cloud_models._CHAT_MULTIMODAL`). Commentaires corrigés et datés (`prospector.py`, ce fichier §6
de la session du 18/08 et la relecture Qwen4 du 2026-12-05).

**Décisions de Fabien (le jour même)** : un modèle est classé dans CHAQUE tâche qu'il sait faire
selon ses modalités ; la note est reliée à chaque tâche ; au tirage AUTOMATIQUE, une tâche exercée en
secondaire n'entre qu'avec une note pour elle — le choix manuel reste toujours permis ; le premier
lecteur du Reader s'ouvre aux modèles qui voient, la mesure interne de WAMA décidant du tirage.

**Marche 1 — livrée** (le seul domicile des règles est le code, cité ici) :
- **Taxonomie** (`models.py`) : `image-text-to-text` → `text-generation` + drapeau `vision`
  (`PLATFORM_TAG_ALIASES`, `PLATFORM_TAG_FLAGS`, la même lecture pour le Hub, Ollama et les
  distants) ; `MODALITY_TASKS` dit ce qu'une modalité OUVRE à une tâche principale — la vue ouvre
  `captioning` et `ocr` au seul `text-generation` (un modèle de plongement qui voit ne décrit pas) ;
  `capabilities['tasks']` = principale + ouvertes, écrit par `add_flagged_modalities` ; accesseurs
  `model_tasks`, `does_task`, `is_secondary_task`, `task_inputs`, `task_q`, `listed_task_q`,
  `capabilities_for_task` (que la prospection et l'installation empruntent — un VLM du Hub gardait
  sinon sa tâche et perdait sa vue à l'installation).
- **Sélecteur** (`model_selector.py`) : l'ancre de catégorie admet les modèles qui LISTENT la tâche
  (`_category_anchor`) ; `select_model(task=…)` passe le lot par `_secondary_task_readings` — un
  secondaire noté pour la tâche est vu PAR CETTE NOTE (`benchmark_sync.TaskNote`, `task_note`), un
  secondaire mesuré par WAMA sur les mêmes références qu'un spécialiste reste (`_measured_alongside`),
  les autres sortent du tirage automatique.
- **Bancs** (`bench.py`) : `--models` nommés joue aussi les secondaires ; le banc par défaut est
  inchangé. `check_model_taxonomy` ne compte plus une tâche ouverte comme une divergence.
- **Exécution sous le contrat de la tâche** : le premier lecteur du Reader (`reader/tasks.py`) et la
  saveur « modèle » du générateur de glu (`codegen/tasks_gen.py`) passent `task=` à
  `backend_instance_for_key` (le second lecteur le faisait depuis le 2026-12-04).
- **B — le GGUF d'un modèle de conversation s'installe par Ollama** (`prospector._ollama_runs_task`) :
  les tâches que le démon sert lui-même sont celles des rôles de `prospect_ollama.ROLES`
  (conversation, plongements) ; sans cela le GGUF de Qwen 4 partait au téléchargement du Hub, lu par
  rien. `_needs_projector` lit la VUE du candidat : un modèle de conversation qui voit exige son
  `mmproj` comme un OCR.
- Gardes étendues, chacune avec sa contre-épreuve faite (rouge à la brique neutralisée) :
  `tests_task_declared` (`SightOpensTasksTest`, `SecondaryTaskSelectAndDrawTest`),
  `tests_ollama_hub_gguf.VariantChoiceTest`, `tests_install_history`, `tests_named_search`,
  `tests_prospection_sources`, `tests_glue_installs_its_model`.

**Mesuré après `sync_models`** : 313 lignes `text-generation` + vision (306 distantes, 6 locales
installées, 1 proposée) ; 301 portent `tasks = [text-generation, captioning, ocr]`, les 12 autres à la
prochaine synchro de leur source (11 distantes, `proposed:ollama:deepseek-ocr`). Notes par tâche
parmi elles : captioning **1** (qwen3.8, `arena_elo_vision` 1273,6), OCR **0**.
`draw_snapshot --compare before_multitask_2026-12-18` : **72 tirages changent sur 5412**, tous le
`captioning` borné (`describer.vision_model[captioning]` et `task|captioning`) : `describer:blip` →
`ollama:qwen3.8:latest` aux crans 85 et 100, par sa note de vision ; aucun autre tirage ne bouge, le
Reader compris (aucune note OCR). Corpus régénéré : 439 manifestes `model`.

⏳ **À décider (Fabien)** :
1. Le select de vision du Describer déclare `captioning,text-generation` (`describer/params.py`) :
   au domaine ENTIER, un modèle de conversation y est tiré par sa note de TEXTE (gemma4:e4b à 50,
   qwen4 à 85-100 — inchangé ce jour). Depuis la marche 1, `captioning` seul les couvre et applique la
   règle de la note par tâche ; le changer déplace ces tirages (BLIP à 50, qwen3.8 à 85-100).
   → *Tranché par Fabien le 2026-12-19 : on GARDE ces domaines.* Une app qui demande « un modèle de
   langage qui voit » (le Describer, et la seconde lecture du Reader, `SECOND_READER_SPEC =
   ocr,text-generation` — le repli mesuré du 2026-12-04) le tire sur sa note de langage ; la règle
   de la note par tâche vaut quand on demande `captioning` ou `ocr` seuls.
2. À la prochaine `sync_benchmarks`, les modèles qui voient recevront les catégories `document`/`ocr`
   (`_local_categories` lit `tasks`) : une note de l'arène document les fera entrer aux tirages
   automatiques de l'OCR — c'est la règle accordée, à regarder à la photo des tirages.
3. Restes de B : le verdict « tourne ici » d'un GGUF à déchargement processeur, et la VRAM d'un MoE
   Ollama (consignée = disque).
   → *Soldé le même jour, après relance* : une option servie par Ollama qui ne tient pas sur la
   carte le DIT désormais à côté de sa note — « Ollama en versera une partie en mémoire vive, plus
   lente » — le verdict `fits` restant « ne tient pas » (la recommandation le lit,
   `recommended_option`) (`prospector.install_options`, garde
   `tests_install_recommendation`). Le sélecteur l'assumait déjà : au-delà du seuil de qualité le
   budget ne borne plus (`model_selector._best_by_vram`), d'où qwen4 tiré aux crans 85-100. La VRAM
   d'un MoE consignée égale au disque n'est PAS un défaut : la mesure d'un chargement Ollama ne
   consigne qu'un modèle tenu ENTIER sur la carte (`model_registry`, « couches versées en RAM ») ;
   36 Go sur 24 ne se mesurent pas, et le besoin réel d'un chargement partiel n'a pas de sens seul.
🔄 *(relevé du 2026-12-26 : marche 2 livrée pour le Describer et `look_at_image` ; reste la description
locale, sans tirage par la note.)* **Marches 2 et 3** (accordées, non commencées) : une brique commune «
voir » (adoptée par
`look_at_image`, le Describer image/vidéo, le second lecteur du Reader) ; la recherche multimodale
en ÉTENDANT la recherche sémantique des files (`common/vectors/media_index.py`).
→ *Précisé par Fabien le 2026-12-19.* **Marche 2** : la brique existe déjà —
`vision_probe.describe_image_ollama`, seul client de vision depuis le 2026-10-20 (Describer,
`look_at_image`, faces d'aperçu) — ; on lui ajoute (a) le CHOIX par la note, le modèle tiré par le
sélecteur commun (tâche `captioning`) au lieu du gabarit (`vision_model(tier)`, ≤ 16 Go), et (b)
les VLM DISTANTS (ex. relais DINUM) derrière la porte de confidentialité du compte, comme la couche
de conversation. → ✅ *2026-12-24, pour le Describer* : `vision_probe.describe_image` prend une clé de
catalogue, locale ou distante, et `describer/workers._see` la tire par le sélecteur (`ROADMAP §8d`) ;
✅ *2026-12-25* : `look_at_image` et les faces d'aperçu montrent l'image au modèle du tour quand il voit
(`tool_api.pictures_shown`) ; ⏳ leur description locale prend encore le gabarit, sans tirage par la note. **Marche 3** : avant d'étendre, VÉRIFIER la recherche existante — Fabien ne
retrouvait plus la voiture dans l'anonymizer. Mesuré et corrigé le jour même (résidence courte,
mot d'attente : `WAMA_MEMORY §7sexies.1`, « 2026-12-19 ») ; reste la question des langues, mesurée
au même endroit (✅ *(relevé du 2026-12-26 : requête traduite en anglais depuis le 19/12 (`186ff7b2c`).)*
traduction de la requête par la couche commune).

## Indice unifié des notes tierces — décisions du 2026-12-19

> Fabien, 2026-12-19 : *« ça ne va pas du tout si on compare les modèles sur des bancs différents »* ;
> pas d'achat ; *« il faut que les sources de notes soient modulaires (nombres, provenance, etc.) […]
> que l'algorithme de calcul s'auto-ajuste en fonction des sources disponibles »*. Les
> recommandations de la session ont été acceptées telles quelles, sans concile. Le système de MESURE
> interne, lui, vit à `WAMA_QUALITE §10.13`.

**Le cas qui l'a déclenché.** `ollama:qwen4` est classé 17,5ᵉ centile (indice Artificial Analysis
v5.1 = 24, population de 80 LLM, de 9 à 62) quand qwen3.8 est à 74,9 (Elo de l'Arena, population de
311) : deux populations, deux mesures, un rang qui ne dit rien. Il reste ainsi sous le plancher de
développement (55) et n'est jamais tiré pour le développement, ni comme arbitre du concile.

**Décisions :**
1. **Trois axes** (`WAMA_QUALITE §10.13`, décision 2) : une note se range par tâche, nature
   (capacité / préférence) et usage. Une capacité et une préférence ne se relient jamais.
2. **Les notes BRUTES, reliées par les modèles communs** — pas les centiles. Un centile dépend de la
   population de son banc (le cas ci-dessus) : il reste un affichage, jamais une entrée du calcul.
3. **Le calcul** (patron du « benchmark stitching » d'Epoch, code sous licence MIT) : chaque modèle a
   une CAPACITÉ, chaque banc une difficulté et une pente ; pour un score en pourcentage, la note
   attendue suit une courbe en S de (capacité − difficulté). Ajusté sur toutes les cases observées,
   par famille (tâche × nature). Chaque capacité porte son intervalle.
4. **Pas de plafond** : la capacité n'a pas de bornes (comme un Elo). Un meilleur modèle a une
   valeur plus haute, rien n'est recalé ; la courbe en S tient lieu d'échelle logarithmique (passer
   de 90 % à 95 % compte autant que de 50 % à 70 %). **Pas d'indice affiché sur 100** ; si un nombre
   sur 100 est voulu à l'écran, c'est la « probabilité de faire mieux que le modèle de référence »,
   nommée comme telle, jamais comparée.
5. **Un groupe d'ANCRAGE figé** fixe le zéro et l'unité de l'échelle (comme l'eau fixe 0 °C et
   100 °C) ; il ne fige pas les notes. Changer de méthode = une nouvelle VERSION de l'indice.
6. **La capacité d'un modèle ne bouge pas quand de meilleurs modèles arrivent** ; elle ne change
   que si on apprend du neuf sur lui (un banc de plus le mesure) ou si la difficulté d'un banc est
   mieux estimée (dérive petite, mesurée). Ce qui baisse, c'est son RANG, calculé à la lecture parmi
   les modèles disponibles — c'est lui qui dit « n'est plus compétitif ».
7. **Une source nouvelle ajoute des colonnes, sans refaire le mécanisme** : sa difficulté et sa
   pente s'estiment sur les modèles qu'elle partage avec les sources reliées ; ceux qu'elle est seule
   à noter reçoivent une capacité à intervalle large. Deux conditions : un RECOUVREMENT minimal (le
   seuil se MESURE — stabilité de l'ajustement quand on retire des modèles communs —, il ne
   s'invente pas ; en dessous, la source reste une échelle à part, comme aujourd'hui) et sa place
   déclarée (tâche, nature, usage) à la déclaration de la source (`benchmark_sync`). Un banc qui
   ne « colle » pas à sa famille se repère à ses écarts : signalé, jamais absorbé.
8. **La mesure interne prime** sur l'indice tiers (ordre de l'échelle, `model_selector._quality_ladder`) :
   l'indice remplace les étages « banc unique / échelle commune / centile partagé », pas la mesure.

**L'avis du concile du 2026-12-19 confronté** (agents ILaaS et Albert ; l'arbitre tiré, qwen3.8, n'a
pas répondu, la synthèse est celle du modèle du tour) : la normalisation min-max proposée est
écartée (elle fabrique une équivalence entre mesures, contraire à l'échelle des signaux) ;
BenchGecko est un agrégateur déjà écarté le 2026-12-16 (accord de 0,18 avec la lecture de
référence) ; TTS Arena V2 n'a aucun export (veille du 2026-12-13) ; Open ASR et Artificial Analysis
sont déjà des sources ; AgentBreaking reste à lire ; `lm-eval-harness` n'est pas une source de notes
mais un exécutant possible de la mesure interne des LLM (`WAMA_QUALITE §10.13`, décision 7).

✅ **Marche 1 construite le 2026-12-20 — l'ajustement et sa mesure, en lecture seule** (aucun
tirage ne le lit ; module `model_manager/services/unified_index.py`, relevé `manage.py
unified_index [--task] [--stability SEUIL]`, gardes `model_manager/tests/tests_unified_index.py`) :
- **La place déclarée par la source** (décision 7) : la NATURE à côté du sens, sur chaque source de
  `benchmark_sync.SOURCES` (`NATURE_CAPACITY` / `NATURE_PREFERENCE`, lue par `source_nature` ;
  Artificial Analysis : l'indice d'intelligence des LLM est une capacité, ses Elo de médias une
  préférence) ; la LANGUE par catégorie (`CATEGORIES[…]['language']`, `fr` / `en`, le mot des jeux
  déclarés). Une famille = tâche × nature × langue. ⚠ Pas « usage » : le mot nomme depuis M5 les
  combinaisons de conditions d'enregistrement (`dataset.USAGE_PROFILES`) — la première écriture
  l'employait pour la langue, corrigée à la revérification du 2026-12-20.
- **Les notes brutes à l'échelle logit** par leur nature, jamais par un min-max : un pourcentage par
  `logit(p)` (un taux d'erreur à l'envers), un Elo par `Elo · ln 10 / 400`. Les sous-notes publiées
  par jeu (FLEURS, AMI, MLS…) sont des bancs à part entière.
- **Le calcul** : `y = a_banc · θ_modèle + c_banc`, moindres carrés alternés, intervalle par modèle ;
  l'ANCRAGE (marche 1) se DÉRIVE — tous les modèles notés par le plus de bancs, jamais une coupe à
  égalité (cinq FLUX presque égaux pris par ordre alphabétique donnaient une unité minuscule et des
  capacités à 10,9).
- **Un modèle d'une source à l'autre** : son dépôt quand la source le publie, sinon son nom
  normalisé sans les parenthèses de réglage. L'identité de la synchro (`_identity`) est trop
  grossière ici (80 entrées LLM d'AA → 27 identités, 16 ambiguës ; texte→image : 3 modèles communs
  AA ↔ Arena par l'identité, 26 par le nom). Une clé portée par deux entrées d'un même banc (deux
  réglages d'un modèle) est écartée de ce banc.
- **Deux bancs se relient** à `BRIDGE_MIN_PAIRS` modèles communs et `BRIDGE_MIN_CORRELATION` (la
  règle du pont de versions, et sa droite des moindres carrés, `_linear_bridge`, une seule) ; un
  banc se JUGE sur l'ajustement des AUTRES, sans lui — jugé sur un ajustement qu'il avait tiré vers
  lui, un banc fautif faisait sortir des bancs sains à sa place. Après chaque banc sorti, la famille
  se RELIE à nouveau (il pouvait être le seul pont entre deux groupes : le plus grand reste, l'autre
  passe à part) ; un banc qui partage trop peu de modèles pour être jugé reste à part, jamais
  signalé. Une source indisponible est NOMMÉE par le relevé, jamais sautée en silence.

**Relevé du 2026-12-20 (sources en cache)** — 2 303 notes, 19 familles :

| famille | bancs reliés | signalés | modèles | stabilité (30 % des notes communes retirées, 12 tirages) : dérive médiane / pire, en unités d'ancrage |
|---|---|---|---|---|
| transcription · capacité · en | 12 | Voxpopuli (0,80) | 60 | 0,18 / 0,42 |
| transcription · capacité · fr | 7 | Linagora (moyenne 0,74, TEDx 0,58, YouTube 0,52) | 59 | 0,44 / 0,66 |
| texte→image · préférence | 2 (AA, Arena) | — | 107 | 0,14 / 0,32 |
| image→image · préférence | 2 | — | 80 | 0,21 / 0,38 |
| texte→musique · préférence | 2 | — | 19 | 0,19 / 0,26 |
| texte→vidéo · préférence | 2 (8 communs) | — | 64 | 0,39 / 1,32 |
| image→vidéo · préférence | 2 (8 communs) | — | 66 | 1,11 / ∞ (un retrait les délie) |
| OCR · capacité | 2 | — | 36 | 0,50 / ∞ |

Le rang se garde partout (ρ de Spearman médian ≥ 0,99) ; c'est la VALEUR qui dérive. Le nombre de
modèles communs exigé ne départage rien (3, 5, 8, 12 : mêmes résultats, les familles reliées en
partagent bien plus) — la stabilité, si. ⚠ **Le cas déclencheur n'est PAS résolu par l'indice** :
l'indice d'AA des LLM est une CAPACITÉ (18 notes une fois les réglages ambigus écartés), l'Elo de
l'Arena une PRÉFÉRENCE (231) — deux familles qui ne se relient jamais (décision 1). Il faut une
seconde source de CAPACITÉ des LLM, ou la mesure interne (M7). Les Linagora signalés : leurs
enregistrements (TEDx, YouTube) rangent les modèles autrement que les bancs de lecture — un usage à
part, pas une erreur, à déclarer comme tel.

✅ **Marche 2 construite le 2026-12-20 — l'indice SERT le tirage** (Fabien : « continue le plan :
M8 marche 2 » ; le seuil proposé à la marche 1 est donc retenu) :
- **L'ancrage FIGÉ et VERSIONNÉ** (décision 5) : `unified_index.ANCHORS`, relevé ce jour par
  `derived_anchor` pour les sept familles reliées, `INDEX_VERSION = 1` écrit avec chaque capacité ;
  le tirage ne lit que la version courante. Une famille sans ancrage figé, ou dont les sources ne
  notent plus `ANCHOR_SIZE` modèles et la moitié de l'ancrage, n'est pas servie (« version
  nouvelle ») ; le relevé `manage.py unified_index` propose l'ancrage à figer. → *Durci le
  2026-12-20 : l'ancrage figé ENTIER, sinon non servi (décisions tranchées, plus bas).*
- **Le seuil de STABILITÉ** : dérive médiane < 0,5 unité d'ancrage (`STABILITY_MAX_DRIFT`, 12
  tirages, 30 % des notes communes retirées). → *Complété le 2026-12-20 : aucun tirage délié et
  corrélation de rangs ≥ 0,98 (`stability_refusal`, plus bas).*
- **L'UNITÉ déclarée par source** (`benchmark_sync.UNITS`, `source_unit` : `percent`, `elo`) —
  `to_logit` lit l'unité, jamais la nature ; une catégorie sans unité est nommée et laissée hors de
  l'indice. **La PROVENANCE lue** : seules les notes indépendantes entrent
  (`benchmark_sync.entry_provenance`, la règle du rang centile du 2026-10-10, désormais écrite une
  fois pour les deux lectures inter-échelles).
- **Écrit par la synchro, lu par le tirage** : `synchronize` calcule l'indice servi sur les sources
  qu'elle vient de lire (≈ 5 s ; un échec est journalisé et n'ôte aucune note) et écrit dans chaque
  banc apparié `unified = [{family, capacity, se, range, version}, …]`, une capacité par famille
  qui note la catégorie, la plus précise d'abord ; `manage.py sync_benchmarks` dit les familles
  servies, écartées (avec leur raison) et les sources laissées hors de l'indice. L'étage `unified`
  de `model_selector._quality_ladder`, avant « banc unique / échelle commune / centile / échelle la
  plus partagée », classe le lot sur la famille qui en note le plus de modèles (`lot_capacities`,
  règle `benchmark_sync.most_covering`, partagée avec l'échelle la plus partagée : au moins deux,
  deux familles à égalité → il s'abstient) ; la prévision dit la famille (`QualityLadder.
  restriction`). Les étages remplacés restent pour les lots que l'indice ne couvre pas ; dans un lot
  qu'il couvre EN PARTIE, un modèle noté hors de la famille du lot (banc à part, note
  auto-déclarée, note retirée pontée) y est « sans note » et jugé par `unrated_verdicts` — la règle
  de l'échelle la plus partagée (effet mesuré nul le 2026-12-20).

**Mesuré le 2026-12-20** (synchro réelle, sources en cache, 264 lignes appariées) : servies
`transcription/capacity/en` (60 modèles, dérive 0,18), `transcription/capacity/fr` (57, 0,31 —
0,44 avec les deux notes auto-déclarées de Linagora), `text-to-image/preference` (107, 0,14),
`image-to-image/preference` (80, 0,21), `text-to-music/preference` (19, 0,19) ; écartées : la
vidéo (instable : dérive infinie sur l'ancrage figé, un retrait délie ses deux bancs — 0,39 à la
marche 1 pour texte→vidéo, sur l'ancrage dérivé et toutes notes), l'OCR (toutes ses notes sont
auto-déclarées), les LLM, le TTS, la vision,
l'embedding (un seul banc). 71 bancs du catalogue portent une capacité. **Photo des tirages**
(`draw_snapshot`, 5 472 tirages, même base, étage neutralisé puis actif) : **0 choix changé** ; 48
tirages de transcription passent de `percentile` à `unified`, avec le même modèle (lot du
Transcriber lu sur la famille française : canary-1b-v2 +0,68, parakeet-tdt-0.6b-v3 +0,36,
qwen3-asr-1.7b +0,34, whisper +0,05, VibeVoice-ASR −2,04, kyutai −2,68). La synchro elle-même ne
change aucun tirage (photo d'avant = photo à étage neutralisé). L'imager n'a qu'UN modèle installé
noté par l'indice (flux-1-dev) : l'étage ne compare rien et passe la main.

⏳ **Restes, consignés** (relevés par la revérification du 2026-12-20, non réglés à la marche 2) :
- **l'USAGE des sous-bancs** : AMI (réunions), Earnings22 (appels), TED-LIUM (conférences),
  Voxpopuli, les jeux de Linagora sont des usages au sens de M5 ; ils n'ont pas de manifeste
  `dataset` déclaré, donc `measures.dataset_of_reference` / `usage_of` ne les lisent pas. Dans
  l'indice ils restent des colonnes de leur famille (la capacité est générale) ; un tirage pour un
  usage déclaré lirait le sous-banc de cet usage — à faire en les déclarant (contraintes
  `USAGE_CONSTRAINTS`), comme la mesure interne ;
- **la LANGUE du lot** : le tirage ne la reçoit pas ; l'étage lit la famille qui note le plus de
  modèles (la française aujourd'hui pour le Transcriber, 8 contre 7). La langue déclarée d'une
  card la trancherait ; ✅ *réglé le 2026-12-20 (`select_model(language=)`, plus bas)* ;
- **les intervalles** sont optimistes : `sigma` d'un petit banc presque parfait tend vers zéro
  (`max(n - 2, 1)`, plancher 1e-6) et l'intervalle de ses modèles avec lui ; l'étage ne rend donc
  aucune égalité (`ties`, réservées à la mesure interne) ; → *l'étage rend ses égalités depuis le
  2026-12-20, la DÉRIVE de la famille servant de plancher à l'écart (`TIE_FACTOR`) ; l'optimisme de
  `sigma` reste ⏳* ;
- **les LLM** (cas déclencheur) : une seule famille de capacité, un seul banc (AA) — une seconde
  source de capacité ou la mesure interne (M7) ; **la vidéo** : 8 modèles communs, instable.
  → *✅ les LLM servis depuis la version 2 de l'indice (2026-12-21) : les deux versions de l'indice
  d'AA (v5 retenue, v5.1 publiée) se relient par 19 modèles communs et ancrent la famille
  `text-generation/capacity` (`unified_index.ANCHORS`) ; constat ajouté le 2026-12-24. La vidéo
  reste non servie.*

⏳ **Et relevés par le relecteur à contexte neuf de la même revérification** (confirmés au code ; les
écarts de forme sont réglés : une capacité par famille, règle d'égalité et note périmée lues à leur
domicile, place de l'étage gardée par un test, familles dites par `sync_benchmarks`, famille dite
par la prévision, provenance de `leaderboard_repos` par `entry_provenance`) :
- **la TÂCHE du lot** : `lot_capacities` lit les bancs de tous les métiers d'un modèle de tâche
  principale (seule la vue `TaskNote` d'une tâche secondaire est restreinte) ; `_quality_ladder` ne
  reçoit pas la tâche. Mesuré le 2026-12-20 : 14 modèles portent deux familles, toutes deux de
  transcription (en, fr) — c'est le reste « langue du lot » ; aucun ne mêle deux tâches. À régler
  avec lui : la tâche et la langue passées au tirage ;
- **l'ancrage figé à moitié présent** : la famille reste servie tant qu'elle note `ANCHOR_SIZE`
  modèles et la moitié de l'ancrage, mais l'ajustement se normalise sur les SEULS présents — le zéro
  et l'unité bougent sous la même `INDEX_VERSION`, alors qu'une capacité recopiée d'une nuit où sa
  source manquait garde l'ancienne. Mesurer le décalage (ajustement avec et sans les absents sur
  les présents communs) et le borner, ou servir sur l'ancrage COMPLET seulement : décision à prendre ;
  ✅ *tranché le 2026-12-20 : l'ancrage COMPLET seulement* ;
- **pas d'historique des capacités** (`HISTORY_KEY` ne garde que les échelles) : la décision 6
  (« une capacité ne bouge que si l'on apprend du neuf ») n'a pas de trace dans le temps ;
- l'unité « percent » de `hf_bench` et des tableaux d'auteurs est déclarée pour toute la source,
  sans vérification par banc (non lue aujourd'hui : leurs notes ne sont pas indépendantes).

**Avis du concile du 2026-12-20** (six chapeaux, cinq couloirs distants : Albert gemma-4-31b-it,
deepseek-v4-flash, gpt-oss-120b ; ILaaS gemma-4-31b, qwen-3.8-27b ; 521 s) sur quatre questions — le
critère de stabilité, l'ancrage figé à moitié présent, les égalités, la langue du lot. ⚠ **L'arbitre
local (ollama qwen3.8) n'a pas répondu en 3 min (GPU occupé) : aucune conclusion du concile** ; la
synthèse ci-dessous est celle de la session, faite des cinq avis, chacun relu contre le code.
- **Stabilité** — blanc et jaune : seuil défendable, toutes les familles servies sont loin dessous ;
  noir : la règle ne lit que la dérive MÉDIANE (vérifié, `served_index`, `drift = st['median_drift']`),
  jette la pire dérive et la corrélation de rangs que `stability` calcule déjà, et un seuil qui laisse
  passer une dérive six fois l'écart-type de l'ajustement est « un seuil de non-effondrement » ;
  vert : corrélation de rangs, part de paires inversées, test de permutation. **Mesuré par la
  session pour trancher** (12 tirages, ancrage figé) : corrélation de rangs médiane 0,995 à 0,999
  partout (l'ORDRE tient) ; pire dérive 0,32 (texte→image), 0,38 (édition), 0,42 (transcription en),
  **0,52 (transcription fr)**, **∞ (musique : un tirage sur 12 délie ses deux bancs)**. Un critère
  « pire cas < 0,5 » écarterait donc le français et la musique. (Un avis divisait la dérive par
  l'écart-type de l'ajustement — 0,31 / 0,05 = « 6,2 σ » : erreur d'unité, la dérive est déjà en
  écarts-types de l'ancrage.)
- **Ancrage à moitié présent** — blanc : ancrage strictement immuable (sinon non servi) ; jaune : le
  comportement tolère une panne de source et le test de stabilité freine la dérive ; noir : écrire la
  fraction présente (`18/22`) avec chaque capacité et en faire dépendre la version ; vert : version
  qui monte au premier retrait, ou repli DIT sur les étages des bancs. Mesuré : l'ancrage est complet
  dans les cinq familles servies (22/22, 26/26, 12/12, 26/26, 13/13) — latent.
- **Égalités** — unanimes pour en déclarer : jaune « |Δ| < 1,5 · √(se_a² + se_b²) », blanc « ≤ 2 se »,
  noir « |Δ| < k · max(se_a, se_b, dérive de la famille), k = 1 », et le bloc d'indiscernables se
  départage par la mesure interne puis un critère déclaré (vitesse, mémoire) — jamais au hasard ;
  vert : tirage pondéré (refusé ici : non reproductible). Exemple réel : parakeet +0,36 et
  qwen3-asr-1.7b +0,34 en français (écart 0,02, se 0,05, dérive 0,31).
- **Langue du lot** — tous : la langue DÉCLARÉE du lot (card, select) choisit la famille ; sans
  langue, noir : l'étage s'abstient (les étages des bancs prennent le relais) plutôt que la famille la
  plus nombreuse ; jaune : la langue détectée, repli sur la règle actuelle si la détection doute.
  Mesuré : les classements divergent (qwen3-asr-1.7b +0,90 en, +0,34 fr ; canary −0,26 en, +0,68 fr).

✅ **Tranchés par Fabien le 2026-12-20** (« ok pour tes recommandations » ; « le seuil à 0,5, mais
lui seul n'est pas suffisant comme l'a indiqué le concile » ; « c'est le modèle qui porte ses
langues […] la card n'a qu'à tirer les infos ») et **construits le jour même** :
- **Stabilité — trois conditions** (`unified_index.stability_refusal`, une écriture pour la synchro
  et le relevé) : dérive médiane < 0,5 ; AUCUN tirage où un retrait de ponts délie la famille
  (`stability()['unlinked']`) ; corrélation de rangs médiane ≥ 0,98
  (`STABILITY_MIN_RANK_CORRELATION`, mesurée de 0,995 à 0,999). La musique (1 tirage délié sur 12)
  cesse d'être servie : ses tirages reviennent aux étages des bancs. Le pire cas reste lu, pas exigé
  (il écarterait le français, 0,52).
- **Ancrage figé ENTIER, sinon non servi** (`served_index`) : un modèle d'ancrage absent déplacerait
  l'unité sous la même version ; la raison dit « `manage.py unified_index` propose le nouveau, à
  figer dans une version », et le relevé le propose. ⚠ **Un modèle NOUVEAU n'y touche jamais** :
  il n'est pas de l'ancrage, la famille reste servie (la crainte de Fabien, « un nouveau modèle […]
  ferait tomber toute la famille » : non, voir la cascade ci-dessous).
- **Égalités, k = 1** (`unified_index.TIE_FACTOR`, `LotCapacities.ties`) : deux capacités dont
  l'écart reste sous l'écart-type de leur DIFFÉRENCE, √(σa² + σb²), ou sous la dérive de leur
  famille (un plancher) ne se distinguent pas — *le plus grand des deux écarts-types jusqu'au
  2026-12-24, décision de Fabien ce jour-là : « si les écart-types se superposent, ils seraient
  considérés égaux […] la façon statistique me va bien » ; la règle est écrite une fois,
  `unified_index.noise_ties`, et vaut aussi aux étages d'un seul banc dont la source publie
  l'écart-type (l'Arena, WAMA_QUALITE §10.13)* ; la synchro écrit la dérive avec chaque capacité (`entry_capacity`, `drift`). Le
  tirage les départage comme à la mesure WAMA : le moins coûteux reste, l'autre s'efface
  (`model_selector._without_costlier_twins`, décision du 2026-12-01) — jamais au hasard.
- **La langue de la card** (`select_model(language=)`, affinage `language` d'`auto_model`
  (`RESOLUTION_KEYS`, champ de l'élément), `FIELD_REFINEMENTS` de `wama-params.js` pour la
  prévision) : le modèle porte une capacité par langue (une famille chacune), la card déclare son
  champ de langue au schéma (`options_resolution.language`, le Transcriber : `language`, la langue
  entendue, vide avant la première passe) et `lot_capacities(pool, language)` écarte les familles
  d'une autre langue. Sans langue, l'étage s'abstient toujours entre deux langues qui notent autant.
  ⏳ La jumelle `transcriber_01` ne porte ni `usage` (19/12) ni `language` : à régénérer.
- Gardes : `tests_unified_index` (`ServedIndexTest`, `LotCapacitiesTest` : langue, égalités),
  `tests_signal_scale_subset.UnifiedIndexStageTest` (le jumeau coûteux s'efface),
  `tests_auto_model.FamilyFieldRefinementTest` (la langue lue sur la card) ; contre-épreuve :
  `TIE_FACTOR` à 0, filtre de langue retiré, tirage délié ignoré → quatre rouges, vert restauré.

**La CASCADE — lecture de la demande de Fabien du 2026-12-20** (« à chaque niveau : l'ancrage qui
sert la famille et l'écart d'un modèle qui n'a rien à un niveau donné ; le modèle écarté pourrait
retomber dans le tirage s'il a une note au niveau inférieur »). Mesuré au code, l'essentiel y est :
- l'échelle (`model_selector._quality_ladder`) : mesure WAMA (famille, usage, entière) → indice
  unifié → banc unique → échelle commune → centile → échelle la plus partagée → indice a priori ;
  **le premier étage qui COMPARE au moins deux modèles du lot classe** (« un étage classe s'il
  compare », 2026-11-10) ; un étage qui ne compare rien passe la main à l'étage inférieur ;
- **un modèle sans note à l'étage retenu est écarté de CET étage, jamais la famille** : il est jugé
  par `unrated_verdicts` (Q10 — dominé / gagne / indéterminé, sur ce que les étages inférieurs
  disent de lui) ; indéterminé, la prudence garde le meilleur noté. Un modèle neuf sans aucune note
  ne prive donc jamais le lot de son tirage automatique ;
- **l'ancrage n'existe qu'à l'étage unifié** (les autres étages lisent des notes brutes d'une même
  échelle, sans zéro ni unité à fixer) : une famille non servie y tombe aux étages des bancs, jamais
  hors du tirage ;
- ✅ **complément DÉCIDÉ (Fabien, 2026-12-24) et construit le jour même** — décision relayée par la
  session « Lots d'évaluation du Transcriber » (`WAMA_QUALITE §10.12.1`) : *« Au lieu de laisser
  changer de niveau de cascade, on prend les modèles qui sont au niveau le plus élevé de la cascade
  et on complète si d'autres modèles ont des notes de comparaison a priori sur de nouveaux modèles
  qui n'ont pas d'évaluation interne […] C'est ce principe qui règle le problème »*, reformulé et
  confirmé : **un modèle sans mesure se place parmi les mesurés par l'étage inférieur où lui et eux
  sont notés ensemble**. Au code (`model_selector.py`) : les étages sont un générateur
  (`_ladder_stages`), `_quality_ladder(place=True)` garde l'étage retenu et lit la SUITE du même
  générateur (`_placed_by_lower_stages`) — pour chaque modèle non noté, le premier étage inférieur
  qui le note avec au moins un classé donne des BORNES sur l'échelle retenue (la valeur du meilleur
  classé qu'il dépasse, celle du moins bon qui le dépasse), jamais une valeur ; deux classés que
  l'étage ne distingue pas (`ties`) ne disent rien du sens ; un étage qui les ordonne en sens
  contraire autour de lui ne le place pas. Le verdict Q10 (`unrated_verdicts`) lit ces bornes au
  lieu de celles de l'étage (placé au-dessus d'un classé, il le dépasse strictement : à égalité de
  plancher il gagne, coût mesuré exigé comme avant) ; le rapport du tirage nomme l'étage qui l'a
  placé (`report['placed']`, base « placé par … »). `quality_order(pool)` rend l'ordre COMPLET d'un
  lot (classés, placés dans leur intervalle, les autres à la fin) — ⏳ la lecture que l'Anonymizer
  empruntera pour ses modèles non mesurés (`model_coverage`, session sœur ; aucun appelant au code
  le 2026-12-24, corrigé par le relecteur neuf : la ligne disait « emprunte »). Gardes :
  `tests_signal_scale_subset.LowerStagePlacementTest` (placé au-dessus → tiré et dit ; au-dessous →
  dominé ; étages discordants → rien ; ordre complet) ; contre-épreuve : placement neutralisé → 3
  rouges sur 4 (le cas discordant teste une absence).
  **Photo des tirages** (entrées figées, seul le levier change : `cascade_unplaced_1224` placement
  neutralisé, `cascade_placed_1224` avec — `logs/draw_snapshots/`) : **5 604 tirages, 12 changent**,
  tous `reader.second_model` au curseur 100 (4 comptes × 3 états) : chandra-ocr-2 (ou LightOnOCR-3
  chez les comptes qui l'ont en distant) → `ollama:gemma4:12b`, « placé par a priori déclaré, coût
  mesuré ». Lu au lot (sonde en lecture seule) : l'a priori déclaré note quatre des cinq OCR mesurés
  dans l'ORDRE EXACT de la mesure WAMA (chandra 32,1 > LightOn 30,7 > glm 11,4 > Paddle −1,0) et
  gemma4:12b à 42,7 — au-dessus de tous ; au curseur 100 il gagne, et le coût mesuré départage les
  généralistes placés au même rang (gemma-4-31B, qwen3.8, gemma4:e4b). olmOCR-2 est placé par
  l'échelle partagée entre glm-ocr et LightOn. Les familles assistant et développement, rejouées à
  part (une session sœur éditait les notifications pendant la photo complète) : 0 changement sur 132.
  ⚠ À regarder par Fabien : sur ce lot, l'a priori qui place est un indice GÉNÉRAL (`quality_index`)
  qui ordonne les OCR comme la mesure WAMA, mais dont rien ne dit qu'il mesure l'OCR d'un généraliste
  — c'est la mesure interne de gemma4:12b sur l'OCR qui tranchera (première évaluation à l'arrivée).
  ✅ **Corrigé le jour même (Fabien : « gemma-4-31b ne serait-il pas censé y entrer et surpasser
  gemma4:12b ? »)** — la phrase ci-dessus décrivait un DÉFAUT, pas une règle : deux modèles placés
  au-dessus du meilleur classé ont les MÊMES bornes, et le curseur à 100 ne compte plus le coût ;
  l'ordre du LOT les départageait. Ils gardent désormais l'ordre de l'étage qui les a placés
  (`model_selector._gap_order` : le plus haut dans la cascade, puis sa valeur), au tirage comme dans
  `quality_order`. Photo à entrées figées, rang neutralisé / actif (`gap_neutral_1224` /
  `gap_live_1224`, 5 604 tirages, 180 vides des deux côtés) : les MÊMES 12 tirages changent,
  `gemma4:12b` (a priori 42,7) → `qwen3.8` (54,7). Gemma 4 31B local (56,4) et qwen4 (69,2) restent
  « indéterminés » : leur VRAM n'est pas MESURÉE sur cette machine, et un coût seulement déclaré ne
  fait pas gagner un modèle sans note (garde du concile) — leur passage par « Mesurer… » la relève.
  Les DISTANTS entrent au tirage (compte de Fabien, curseurs 50 et 85 : `albert:lightonocr-3-4b`, par
  la mesure WAMA) ; `albert:gemma-4-31b-it` n'est pas placé : l'a priori structurel ne note que les
  locaux (`model_quality.structural_fiche`), et ses notes tierces (indice unifié, centile) ne
  portent aucun OCR mesuré. ⏳ `decision:fiche-structurelle-du-distant` Décision de Fabien : un distant hérite-t-il de la fiche structurelle
  de sa variante locale (mêmes poids) ? Et ⏳ la réserve ci-dessus vaut pour qwen3.8 comme pour
  gemma4:12b : un a priori de TAILLE place un généraliste au-dessus d'OCR spécialisés.
  Revérifié le soir (relecteur neuf, trois écarts ramenés) : deux classés de même valeur, l'un
  au-dessus, l'autre au-dessous, ne PLACENT plus un modèle (bornes égales = une égalité, pas un
  intervalle — placé (v, v), il gagnait à égalité de plancher) ; deux modèles placés dans le même
  intervalle que l'étage qui place ne distingue pas (`ties`) ont le même rang ; et à plancher et rang
  égaux, le MOINS COÛTEUX est tiré (un coût inconnu est le pire du lot), comme partout
  (`_without_costlier_twins`). Gardes : trois tests de plus dans `LowerStagePlacementTest`
  (contre-épreuve : les trois corrections retirées du module → trois rouges). Photo à entrées
  figées, corrections neutralisées / actives (`rev_neutral_1224` / `rev_live_1224`) : 5 604 tirages,
  180 vides des deux côtés, **0 changement** — elles ferment des cas que le parc ne présente pas
  aujourd'hui ; le Reader au curseur 100 reste `qwen3.8`.
  Remarque restée telle quelle : un modèle placé SANS borne basse (sous le moins bon qui le dépasse)
  passe, dans `quality_order`, devant les classés de valeur inférieure dont l'étage inférieur ne dit
  rien — c'est la règle écrite (« juste sous le moins bon qui le dépasse »), pas une valeur inventée.
  ⚠ `5cc6c0cd1` pris SEUL ne tourne pas (`git bisect`) : il a emporté un appel à `noise_ties` d'une
  session sœur, dont la nouvelle forme n'est arrivée qu'avec `40c94fdc1`, 82 s plus tard ; HEAD est
  sain.
- **Les sous-usages** (décision de Fabien, point 5) : la mesure WAMA seule les classe ; les
  sous-bancs tiers (AMI, Earnings22…) restent des colonnes de leur famille.

**Photo des tirages** : avant `cascade_before_1220`, après `cascade_after_1220`
(`logs/draw_snapshots/`) — différences ci-dessous.

✅ **Construit le 2026-12-20** (Fabien : « il faut corriger ça pour que ce soit complètement
schéma-driven […] On ne réinvente rien ») : la FICHE DE QUALITÉ d'un modèle est déclarée UNE fois,
`model_manager/services/quality_facts.py` (`QUALITY_FACTS` : clé, libellé, lecteur — dans l'ordre de
l'échelle : classé par, mesure WAMA avec les liens de ses rapports, indice unifié par famille, banc
tiers, rang centile, autres bancs, historique, appariement, provenance, échelle, indice a priori,
réserve, vitesse apprise, retrait proposé avec sa raison). Trois surfaces la LISENT : la liste
(`api_models_db`, champ `quality_facts`, rendu par la forme `facts` de `WamaDetails` — la section
« Qualité » écrite à la main dans le gabarit, 94 lignes, est retirée, et l'infobulle du badge lit les
mêmes lignes), l'assistant (`get_ai_model`, clé `quality`) et la constellation (section « Qualité » de
la fiche, coloration « Classé par » — `--wc-signal-*`). Lectures uniques ramenées : la mesure interne
et ses rapports (`internal_readings`, à la place de deux copies dans la vue et `tool_api`), les
capacités courantes (`unified_index.current_capacities`, la même lecture que le tirage), la vitesse
apprise par lot (`eta_estimator.learned_speeds`). Garde : `tests_internal_quality.
EachScaleLeadsToItsReportTest.test_the_three_surfaces_show_the_same_quality_sheet` (contre-épreuve :
la ligne « Indice unifié » retirée → rouge). ⚠ Coût : `reports_evaluating` coûte 11 s à froid
(0,01 s ensuite, en cache) — préexistant dans la liste, la constellation le paie désormais à son
premier appel par processus.

*Proposition d'origine, gardée pour la trace :* **lire ces informations depuis la gestion des
modèles et la constellation** (« peut-être est-ce déjà tiré vu que c'est schéma-driven ») : ce ne
l'est pas. Mesuré : TROIS lecteurs des mêmes faits, écrits chacun à la main — les lignes « Qualité »
du volet (`model_manager/templates/model_manager/index.html`, `MODEL_DETAIL_SCHEMA`, rangée par rangée
en JS), `tool_api._benchmark_summary` / `_internal_summary` pour l'assistant, et la fiche de la
constellation (`model_scene.py`, le seul indice a priori) ; aucun ne montre la capacité unifiée, la
vitesse apprise ni la dominance. Forme proposée : UNE lecture serveur des faits de qualité d'un modèle
(ordonnés, en clair), servie par l'API de la liste, rendue par la section `kv` de `WamaDetails`, par
une section de la fiche de la constellation et par `get_ai_model` — plus une coloration « mesuré
par » (étage qui le classe) dans la constellation, rien d'autre.

✅ **Indice v2 — la famille des LLM servie (2026-12-21)**. Question de Fabien : *« Pourquoi est-on au
niveau centile alors que ces modèles doivent avoir des notes de benchmark. C'est la note unifiée
calculée dans wama qui corrige ça »* (qwen3.8 tiré au rang centile, Qwen4 jamais tiré). **Le
diagnostic, mesuré** : la famille `text-generation/capacity` n'était pas servie parce qu'elle n'avait
que 18 notes vivantes — (a) `observations()` JETAIT toute entrée dont la clé de base était portée par
plusieurs réglages (« Claude Opus 5.5 (high) » / « (low) ») : 62 notes d'AA perdues ; (b) les notes de
la v5 d'AA, retirées à la v5.1, n'entraient nulle part, alors que la moitié des modèles du catalogue
(dont Qwen4-35B, qwen-3.8-27b d'ILaaS, gemma-4-31b) n'a de note qu'en v5. **Les trois changements**
(`INDEX_VERSION = 2`) :
- **les réglages gardés** : une entrée à réglage multiple prend la clé `nom (réglage)`
  (`_entry_key(with_setting=True)`) au lieu d'être jetée ; un vrai doublon l'est toujours ;
- **les notes RETENUES** (`remembered_observations`) : la dernière note d'une version retirée
  (`HISTORY_KEY`, l'historique de la ligne) devient une COLONNE de la famille de la version courante —
  même lignée (`scale_lineage`, qui lit désormais une version pointée `_v5.1`), clé de l'entrée
  courante quand le nom concorde, une seule note pour les variantes d'une ligne (et seulement si leurs
  valeurs concordent), rien pour une lignée présente dans deux familles. L'indice relie la colonne
  retirée à la courante par les modèles notés des deux (19 en commun, corrélation 0,992) ;
- **l'ancrage figé des LLM** (`ANCHORS['text-generation/capacity']`, 19 clés).
Mesuré : 80 notes vivantes + 44 retenues ; servie (107 modèles, dérive 0,10). Capacités :
Qwen4-35B-xhigh −0,94 ; ILaaS qwen-3.8-27b −1,54 ; ollama qwen3.8 −2,17 ; gemma-4-31b −5,68 (sa note
v5 = 4,0, suspecte — à relire à la source). **Photo des tirages** (`index_v2_before_1221`, version
forcée à 1, puis synchro réelle) : 5 484 tirages, **384 changés, 0 disparu**, tous des passages
VOULUS à l'étage `unified` — qwen3.8 (rang centile) → Qwen4 (indice unifié) sur 180 tirages, gemma-4-31b
(échelle commune / centile / banc) → qwen-3.8-27b d'ILaaS ou Qwen4 ; 60 tirages neufs sans rapport
(réglage `describer.translation_model` apparu entre-temps).
**Où s'écrit la capacité d'une note retenue** (revérification du 2026-12-21, relecteur à contexte
neuf) : la première écriture la posait DANS les bancs appariés — donc rien pour la ligne qu'aucune
source ne note plus, celle-là même que la note retenue sert d'abord (sa note est périmée, la branche
de la synchro sortait avant). Elle vit désormais à côté des bancs, `benchmark_meta[REMEMBERED_KEY]`
(`unified_remembered`, le patron de `BRIDGED_KEY`), écrite dans les deux branches (gardée telle quelle
quand l'indice n'a pas été calculé cette nuit), lue par `current_capacities` même pour une note
périmée, après les capacités des bancs ; la fiche de qualité dit « estimée de sa note <échelle>
retirée du classement ». Gardes : `tests_unified_index.RememberedNotesTest`,
`tests_benchmark_chain.StaleBenchmarkTest.test_a_row_no_source_rates_any_more_gets_its_remembered_capacity`.
La date de SORTIE publiée par AA est gardée au banc (`release_date`), lue par le banc du code (M7).
⏳ Restes : la provenance d'une note retenue n'est pas relue (celle de la version courante vaut pour
la lignée) ; une clé `nom (réglage)` pourrait rencontrer un nom de base identique d'un autre modèle
(non observé) ; la gemma-4-31b à relire.
⚠ **Relancer gunicorn et les workers** : l'indice v2 est écrit en base, le code en service lit la v1
— l'étage `unified` y est vide jusqu'à la relance.

## Session du 2026-12-21 — Muse Glimmer 1.5 par la route : le tag d'une quantification dynamique

**Demande de Fabien** : « installer Muse Glimmer 1.5, la meilleure version possible pour WAMA », par la
route complète. Sur les sept propositions de la recherche, `get_install_options` sur
`proposed:hf:meta-models/Muse-Glimmer-1.5-30B` recommandait `unsloth/Muse-Glimmer-1.5-30B-GGUF` /
`…-UD-Q5_K_M.gguf` (pilote ollama, 17,9 Gio, VRAM estimée 23,1 Go, `fits`). La proposition
`muse-glimmer-1.5:latest` de la bibliothèque Ollama n'était pas servie par l'hôte (`model not found`).

**Deux échecs, un défaut de la route.** L'installation a échoué deux fois sur « file does not exist »,
la première après 11 min 50 s : le poids principal (19,2 Go) puis le projecteur Q4_K_M étaient
téléchargés en entier. `prospector._gguf_quant` tirait le tag en retirant le préfixe `UD-` (les
quantifications dynamiques d'Unsloth) : `hf.co/…-GGUF:Q5_K_M`. Mesuré au registre du Hub, en-tête d'un
client Ollama : sous `:Q5_K_M`, le manifeste désigne le même poids, un autre projecteur et une couche
de configuration (`4c67476e…`) qui rend **404** ; sous `:UD-Q5_K_M`, toutes les couches sont servies.
Le préfixe `UD-` fait désormais partie de l'étiquette (`_GGUF_QUANT`) ; garde étendue
`tests_ollama_hub_gguf.GgufQuantTest` (la règle de HEAD rend `Q5_K_M`). Le tag se calcule dans le
processus qui demande l'installation et s'enregistre au candidat (`prospect['spec']`) : la relance a
pris le correctif sans relancer le worker.

**Résultat** : `ollama:hf.co/unsloth/Muse-Glimmer-1.5-30B-GGUF:UD-Q5_K_M`, 23 Go de VRAM déclarés
(projecteur BF16 de 3,85 Go compris), route entière « rien à faire » (proposé par composer, describer,
imager, reader, transcriber). ⚠ 23 Go déclarés (`vram_provenance: heuristic`, le poids disque)
quand la carte vidée de WAMA en offre au mieux 20,3 (`resource_governor.card_ceiling_gb`) : il ne
tient pas seul. L'assistant ne le tire que DÉJÀ chargé (`development_models.responsive_lot`, même
jour, `ROADMAP §8d`) ; une tâche de développement l'attend, comme qwen4 (décision de Fabien du même
jour : « ça me va comme pour Qwen4 en tâche de développement »). Mesuré à la revérification : sans
accord explicite de libérer la carte (`role_utils.local_llm_guard(release_reason=…)`, posé par
`run_audit --free-vram` seulement), rien n'était déchargé pour une tâche de développement — Ollama
débordait sur le processeur. → *Corrigé le 2026-12-22 (« oui, fais les trois corrections ») : toute
tâche de développement porte l'accord (`role_utils.DEVELOPMENT_RELEASE`, `R314`) ; la garde demande ce
que la carte libère au mieux (20,6 Go mesurés, `card_ceiling_gb`), attend que les services finissent
leur tâche (`--wait-max`), et Ollama passe le reste (~2,4 Go) au processeur. L'assistant, lui, ne
décharge rien pour un tour.* Et il n'est encore tiré par AUCUN tirage
(photo de 132 tirages, assistant et développement) : il n'a aucune note (`benchmark_meta` vide),
quand qwen4 et qwen3.8 en ont ; la synchro nocturne des bancs la lui apportera si une source le
classe, sa mesure interne sinon. Le projecteur Q4_K_M du premier essai (1,66 Go) reste dans les blobs d'Ollama sans
manifeste qui le désigne : Ollama retire ces blobs à son prochain démarrage.
⏳ L'estimation de VRAM d'`install_options` ne sait pas quel projecteur le Hub joindra au tag : elle
annonçait 23,1 Go avant de le savoir, et le tag `UD-` en sert un en BF16.

## Session du 2026-12-23 — le PII Masking Benchmark, 8ᵉ source : la détection de données personnelles notée

> Fabien : *« Ok pour tout le reste que tu indiques et tu pourras faire entrer les nouvelles sources de
> benchmark dans wama »* (`WAMA_QUALITE §10.13`, décisions du 2026-12-23). La veille du 2026-12-13
> (plus haut) disait « sans aucune source lisible : […] les données personnelles en français » ; une
> recherche du jour a trouvé ce banc, multilingue (dont le français), pas français seul.

- **La source** : `piimb/pii-masking-benchmark-results` (jeu de données du Hub, licence MIT), un
  harnais unique (`piimb_version` 0.3.0) pour **36 modèles** sur six jeux (ai4privacy en et multi,
  gretel, MAPA EUR-Lex, nemotron-pii, privy) ; un JSON par modèle et par jeu, `model_meta.json` porte
  le dépôt exact. Déclarée au registre `external_sources` (`piimb`, `PIIMB_RESULTS_REPO`) et à
  `benchmark_sync.SOURCES` (priorité 8, indépendante, capacité en pourcentage) ; catégorie et tâche
  `pii-detection`. Échelle `piimb_f2_6_datasets` : moyenne des `main_score` (F2 — le rappel pèse
  double, une donnée oubliée est une fuite) ×100 ; sans les six jeux, pas de note ; deux précisions
  d'un même dépôt, la meilleure (règle de Linagora). Révision FIGÉE (`PIIMB_REVISION`).
- **Lu en une fois** (`snapshot_download`) : fichier par fichier, deux passages ont lu 2 puis 20
  exécutions sur 36 (échecs passagers du Hub), et le centile de gliner2 passait de 83,3 à 75. À la
  révision figée les 36 sont complètes (mesuré) : un fichier absent ou illisible rend la source
  INDISPONIBLE, jamais une population tronquée.
- **Mesuré à blanc** (`sync_benchmarks --dry-run`, rien écrit) : 36 entrées ; **un** modèle installé
  noté, `fastino/gliner2-privacy-filter-PII-multi` (79,97, 83ᵉ centile). `bardsai/…-multilang-v3`
  ne l'est pas : le banc note la version d'avant, et l'appariement reste exact. L'indice unifié
  écarte `pii-detection/capacity` (ancrage non figé, une seule échelle). **Aucun tirage ne change** :
  un étage ne classe que s'il compare au moins deux modèles (`model_selector`, 2026-11-10).
- **Ce qu'elle change** : la note de gliner2 à la prochaine synchro nocturne, et la DÉCOUVERTE — la
  prospection proposera les premiers dépôts non installés du classement
  (`BENCH_CANDIDATES_PER_CATEGORY` = 3 : les filtres d'OpenMed en tête), un administrateur valide.
- Tests : `tests_published_tables.LoadPiimbTest` (moyenne, précision, jeu incomplet, téléchargement
  incomplet, appariement exact, contre-épreuve de la v3) et la découverte ; contre-épreuves rouges
  (tâche déliée, source retirée).
- ✅ **MVSep** (séparation de pistes) : branché le soir même, « oui, branche MVSep » (section
  suivante). **Aucune source** lisible par machine qui note les modèles
  installés de la synchro labiale, de l'agrandissement, de l'analyse de visage ni de la détection
  de visages ou de plaques (recherche du jour) ; VBench reste privé, et l'archive figée de Papers
  with Code n'offre que des valeurs d'auteurs (DeepFilterNet 3, HT Demucs).

## Session du 2026-12-23 (suite) — MVSep, 9ᵉ source : la séparation de pistes notée ; la DrumSep du Composer

> Fabien, le 2026-12-23 au soir : « oui, branche MVSep et consigne le besoin en ⏳ et regarde ce
> qu'on peut faire de tout ça » (un rapport de veille sur MVSep et DeFormer, collé dans la
> conversation), « On installe d'abord le plus utile par la route » — et, pour la DrumSep
> installée depuis l'assistant (`thepatch/mdx23c-drumsep-GGUF`) : « A terminer ».

### MVSep, lu par `benchmark_sync.load_mvsep`

- **La source** : `external_sources` « mvsep » (`kind='banc'`), l'API JSON du Quality Checker
  (`/api/quality_checker/leaderboard`, sans clé, vingt lignes par page — mesuré : `limit=50` en rend
  20). Douze jeux ; deux sont lus (`MVSEP_BENCHES`) : le **mélange en quatre pistes** (jeu 1, SDR moyen
  de voix, batterie, basse, autre — le standard MUSDB) et la **batterie pièce par pièce** (jeu 10 :
  grosse caisse, caisse claire, toms, charley, cymbales). Le site calcule lui-même le SDR des pistes
  qu'on lui soumet, sur les mêmes fichiers pour tous : provenance INDÉPENDANTE. La licence des
  données n'est écrite nulle part ; Fabien a choisi de brancher quand même.
- **La population d'une échelle** : les lignes d'UN algorithme (un ensemble n'est pas un modèle qu'on
  installe) qui ont un SDR pour chaque piste du jeu — `-1000` est la valeur d'absence du site. Mesuré :
  301 lignes sur 1 552 pour le mélange, 16 sur 29 pour la batterie. Chaque piste est gardée dans
  `family_scores` (lu par `select_model(benchmark_family=<piste>)`).
- **L'identité** : MVSep nomme les algorithmes librement, sans dépôt. Une ligne ne note un de nos
  modèles que si `MVSEP_ROWS` la DÉCLARE (numéro de ligne → nom exact, dépôt rendu par
  `_local_repos`), comme les `rows` d'un tableau publié ; une ligne renommée sur le site ne note plus
  rien, et la raison le dit. Déclarées : les deux Demucs (lignes de référence du site aux réglages
  par défaut, ceux de notre moteur : `shifts=1`, `overlap=0.25`) et la DrumSep installée (sa carte
  nomme le poids : MDX23C 6 pistes d'aufr33 et jarredou, `ep_141`, converti en F32).
- **L'unité** : un SDR en décibels n'a pas de borne — `UNIT_DECIBEL`, déclarée pour que la garde des
  unités tienne ; l'indice unifié ne la ramène pas à son échelle (`to_logit` rend None) et le dit.
  Aucune découverte : MVSep ne publie aucun dépôt.
- **Mesuré à blanc** (`sync_benchmarks --dry-run`) : `htdemucs_ft` 9,34 dB (48ᵉ centile sur 301),
  `htdemucs_6s` 8,21 dB (25ᵉ — sa piste « autre » perd guitare et piano, 2,64 dB : le mélange à
  quatre pistes le pénalise par construction, sa batterie reste à 10,59 contre 11,24), la DrumSep
  8,85 dB (37ᵉ sur 16). `facebook/sam-audio-small` n'est pas noté (le site ne note que le Large,
  sans piste « autre »).
- **Tirages** (`draw_snapshot`, notes posées dans une transaction ANNULÉE, rien d'écrit) :
  120 tirages changent sur 5 472 (familles app, tâche, service), TOUS de la séparation de pistes
  (`composer.separation_model` 60, tâche `audio-source-separation` 60). 64 gardent leur modèle,
  désormais tiré « banc tiers » au lieu de « taille seule, aucune note ». 56 changent de modèle :
  `sam-audio-small` → `htdemucs_ft` au curseur 85 et 100 (et 50 dans quatre états de la machine),
  où la taille seule faisait gagner le plus gros. Le changement est fondé : SAM Audio, sans note,
  est borné par l'étendue de l'échelle et ne gagne pas « même au pire » (règle Q10) ; et MVSep note
  le SAM Audio LARGE à 2,10 / 6,47 / 7,26 dB (voix, batterie, basse) contre 8,33 / 11,24 / 12,05
  pour `htdemucs_ft`.
- Tests : `tests_published_tables.LoadMvsepTest` (moyenne et pistes, pages suivies, ensemble écarté,
  piste manquante, page illisible = jeu indisponible, ligne renommée, appariement par jeu et
  contre-épreuve du 6 pistes) ; `tests_unified_index` (le décibel hors de l'indice, l'unité
  déclarée). Contre-épreuves rouges : tâche déliée, nom relu non confronté, unité retirée.

### Ce qu'on peut faire du rapport MVSep / DeFormer — et la DrumSep à terminer

**Mesuré** (lecture seule, le 2026-12-23) :
- La DrumSep installée par l'assistant est le **même poids** que la ligne MVSep 8195 (MDX23C 6 pistes,
  8,85 dB). Son moteur, `stems.cpp`, est un programme C++/ggml à compiler (CMake) : hors de la route
  `library` (PyPI par son nom, ou origine figée pour pip). C'est pourquoi le rôle `librarian` a
  échoué — et son message (« réseau/proxy ? ») attribuait mal la cause : ✅ *(relevé du 2026-12-26 :
  corrigé le 23/12 (`603d4a61d`), un nom absent de PyPI n'est plus dit panne réseau.)* défaut de la
  route à
  corriger (dire « le moteur n'est pas une distribution Python »).
- **Le même poids existe en PyTorch** (`MDX23C-DrumSep-aufr33-jarredou.ckpt` + `config_drumsep_mdx23c.yaml`),
  publié dans la version `model-configs` du dépôt GitHub `nomadkaraoke/python-audio-separator`, et
  son empreinte SHA-256 est publiée par la librairie elle-même (`model-checksums.json` de la roue :
  `d2a4aa53…`, `17d1649a…`) — une origine que le pilote `files` sait déjà épingler
  (`{'source': 'github', 'release': 'owner/repo:tag', 'file': …}`). Miroirs sur le Hub (Politrees,
  Eddycrack864, lainlives… : dépôts multi-modèles).
- **`audio-separator` 0.49.1** (PyPI, MIT, roue pure Python) fait tourner MDX23C, BS- et
  Mel-RoFormer, SCNet, Demucs et VR : un SEUL moteur ouvre l'essentiel du catalogue de MVSep (point 1
  du rapport). onnxruntime n'y est qu'une option (`[gpu]`, `[cpu]`) : pas de version processeur
  imposée (le piège du patch n°10). Dépendances à simuler : `beartype<0.19`, `samplerate==0.1.0`,
  `onnx-weekly`, `onnx2torch-py313`, `diffq`, `rotary-embedding-torch<0.7`, `numpy>=2`, `scipy<2`.
- **Mieux classés sur MVSep, mais sans poids publics à origine figée** : la MDX23C 5 pistes de
  jarredou (10,18 dB ; dépôt GitHub d'origine disparu, seule une conversion ONNX sous licence
  « other ») et la BS-RoFormer DrumSep « small » de jarredou (11,16 dB ; aucun poids trouvé).

**La route proposée** (⏳ décision de Fabien sur l'entrée au catalogue) :
1. une ligne de catalogue pour la DrumSep PyTorch, ses deux fichiers DÉCLARÉS (origine : la version
   GitHub de la librairie, empreintes publiées) — ⏳ par où elle entre : (a) la découverte du
   registre (`model_registry._discover_source_separation_models`, le précédent de Demucs le
   2026-11-12), ou (b) la route comblée : proposer au catalogue les modèles qu'une LIBRAIRIE de
   moteur publie avec leurs empreintes (`models.json` + `model-checksums.json` d'audio-separator),
   ce qui ferait entrer d'un geste les RoFormer de voix, de dé-réverbération, de débruitage… ;
   → *Corrigé le 2026-12-24 (Fabien : « on a fait 1 seule route d'installation des modèles ») : il
   n'y a pas deux portes. Une ligne entre au catalogue par la proposition d'un manifeste `model`
   (fichiers déclarés à origine figée, ici la version GitHub d'audio-separator), qu'un
   administrateur valide, puis le pilote `files` l'installe — (a) et (b) ne sont pas un choix.
   Reste à MESURER si la prospection sait proposer un modèle publié sur une version GitHub (⏳).*
2. ✅ la librairie `audio-separator` (2026-12-24) : 0.49.2 installée par la route avec ses quatre
   requises, correctif n°11 rejoué, moteur essayé sur poids figés (`WAMA_MANIFEST_SPEC §7.4`,
   « Une demande d'installation autorise ses librairies requises ») — ⏳ relancer les workers ;
3. le backend (contrat `SourceSeparationBackend`, pistes dans `capabilities.stems`) : rôle `backend`,
   un administrateur valide ;
4. la recette à deux étages du Composer (mélange → batterie Demucs → DrumSep), une DrumSep attendant
   une piste de batterie seule ;
5. la ligne GGUF : même poids, moteur que la route n'installe pas — à retirer quand la ligne PyTorch
   sert (`REMOVAL_LEDGER`), ⏳ décision.

Les questions du rapport restent à Fabien : des poids sans licence déclarée en usage interne de
recherche (la DrumSep : « Do not assume any license ») ; les modèles non commerciaux (DeFormer,
ADTOF, LarsNet) ; qui valide à l'UGE la GPL-3.0 et la CC BY-SA appliquées à des poids.

### Le même soir — ce qu'il y a de mieux à faire entrer, mesuré

> Fabien : « On installe ça […] DeFormer : pas de bac à sable. On installe tout par la route. Ok pour
> DrumSep Pytorch. On corrige la route. Composer doit tirer lui-même les models […] Faut-il vraiment
> que la batterie soit isolée préalablement ? on ne suppose pas on ne devine pas on confronte la doc
> au code […] On retire le GGUF après installation. Pour bandit V2, on vérifie d'abord l'usage […]
> Pour MDX23C 5 pistes, sa note en dB signifie qu'il est meilleur ? […] Et pourquoi pas RoFormer ? »

**Deux défauts corrigés.** (1) Le rôle `librarian --dist` disait « réseau/proxy ? » pour un nom que
PyPI ne publie pas (404) : `role_utils.unread_distribution_reason` distingue désormais « pas une
distribution Python » (un moteur C++ comme `stems.cpp` n'entre pas par la route `library`) de
« PyPI muet ». (2) `load_mvsep` comptait dans la population du mélange les pistes ORIGINALES du jeu
réencodées (lignes 8705, 8706, 8708, 8711, jusqu'à 115 dB) — aucun champ de l'API ne les distingue,
leur nom seul (`MVSEP_BENCHES[…]['references']`) ; il garde aussi, par piste, la **fuite**
(`bleedless`) et la **plénitude** (`fullness`) que MVSep publie à côté du SDR (`MVSEP_LISTENING`,
note `mvsep_listening`), sans les faire entrer dans la valeur.

**Le SDR, et ce qu'il ne dit pas.** Le SDR (dB) mesure l'énergie de l'erreur entre la piste rendue
et la piste d'origine : +1 dB ≈ 21 % d'erreur en moins, et il est comparable d'un modèle à l'autre
sur LE MÊME jeu seulement. Il ne sépare pas les deux défauts qu'on entend : ce qui FUIT d'une autre
source dans la piste (mesuré par `bleedless`) et ce que la piste PERD de la sienne, souvent sous forme
d'artefacts creux (mesuré par `fullness`). Deux modèles au même SDR peuvent arbitrer différemment
(les variantes « bleedless » d'unwa le font exprès). Aucune mesure publiée ne remplace l'écoute.

**Les classements (MVSep, modèles seuls, lignes de référence et ensembles écartés), joints aux poids
PUBLICS à origine figée** — `audio-separator` 0.49.1 (version GitHub `model-configs`, empreintes
publiées dans sa roue) et `bs-roformer-infer` (registre `checkpoints.toml`, url + sha256 + taille) :

| usage | modèle | SDR moyen | fuite / plénitude | poids, moteur | licence des poids |
|---|---|---|---|---|---|
| mélange → voix, batterie, basse, guitare, piano, autre | **BS-RoFormer SW** (jarredou), ligne 8374 | 12,19 (htdemucs_ft : 9,34) | 37,0 / 16,7 (voix) | 699 Mo, audio-separator | inconnue |
| voix / accompagnement | **MelBand-RoFormer big beta 5e** (unwa), ligne 7643 | 12,81 (jeu 0) | 39,5 / 25,9 | 1,48 Go, audio-separator | inconnue |
| voix / accompagnement, plus léger | BS-RoFormer viperx ep_317 | 12,56 à 12,69 (lignes « viperx » du site, poids exact non confirmé) | — | 639 Mo, audio-separator | inconnue |
| batterie (piste SEULE) → pièces | **MDX23C DrumSep** (aufr33, jarredou), ligne 8195 | 8,85 (jeu 10) | — | 438 Mo, audio-separator | « Do not assume any license » |
| mélange → 53 instruments | MVSep Mega 53 (ZFTurbo) | 10,96 (version du site) | — | 1,37 Go, ≥ 16 Go de VRAM, **bs-roformer-infer seul** | MIT (l'auteur, issue #245 de `ZFTurbo/Music-Source-Separation-Training`, 2026-09-25 ; il ne garantit pas les droits des données d'entraînement) |
| film → dialogue, musique, effets | Bandit v2 (multi), ligne 7430 | 10,73 (jeu 8) | 36,9 / 19,4 | dépôt propre (`kwatcharasupat/bandit-v2`) | CC BY-SA 4.0 (poids, Zenodo 12701995) ; Apache-2.0 (code) |

*Licences relues le 2026-12-24 aux sources primaires (API GitHub et Zenodo) pour Mega 53 et Bandit
v2 ; `KimberleyJSN/melbandroformer` (MelBand voix de Kim) porte `license: mit` sur sa page, historique
du champ non lisible. « Inconnue » = aucune licence publiée trouvée par une recherche (SW : dépôt
d'origine supprimé ; unwa, viperx : aucune) — le MIT d'`audio-separator` couvre son CODE, pas les
poids qu'il télécharge. Un poids sans licence ne s'installe qu'en décision de Fabien.*

- **MDX23C DrumSep 5 pistes** (10,18 dB contre 8,85) : oui, meilleur au SDR sur le même jeu, et sa
  plénitude est plus haute (22,0) ; mais aucun poids PyTorch à origine figée (ni dans
  `audio-separator`, ni dans `bs-roformer-infer`). Les meilleures DrumSep (BS-RoFormer 10 pistes,
  11,88 ; MelBand 6 pistes, 11,19 ; SCNet XL) sont celles de MVSep, non publiées.
- **Pourquoi RoFormer** : c'est l'architecture de tête sur tous les jeux lus (voix, mélange,
  batterie) ; `audio-separator` en fait tourner 84 (Mel- et BS-), dont SW.
- **Mega 53** n'est PAS dans `audio-separator` (mesuré dans son `models.json`) : il exige le second
  moteur, `bs-roformer-infer` (MIT, plus publié sur PyPI : origine GitHub à un commit,
  `c2bbac9…`), et ses pistes sont, de l'aveu de sa carte, plus faibles que celles des modèles
  spécialisés. Intérêt pour le Composer : une piste par instrument, donc une transcription MIDI par
  instrument. ⏳ second temps, décision de Fabien.
- **Bandit v2** : séparation de bandes-son de FILM (jeu DnR : dialogue, musique, effets), pas de
  musique en instruments — hors du Composer. Son usage serait d'isoler le dialogue d'un film avant
  la transcription (Transcriber) ou l'amélioration (Enhancer). ⏳ décision de Fabien.
- **Les jeux de MVSep** : seuls les MÉLANGES sont publics (`multisong_dataset.zip`,
  `drumsep5_mixtures.zip`…) ; les pistes d'origine restent sur leur serveur. WAMA ne peut pas
  calculer un SDR avec eux, seulement soumettre ses sorties au site — l'envoi d'un fichier à un
  service externe, ⏳ décision.

**La batterie doit-elle être isolée d'abord ? — oui, et le code l'interdit aujourd'hui.**
- Trois sources le disent, aucune ne dit le contraire : le jeu DrumSep de MVSep n'est fait que de
  pistes de batterie (150 morceaux, 18 batteries acoustiques et 60 électroniques) ; la carte du poids
  installé (« expects a drum stem ») ; `bs-roformer-infer` pour sa DrumSep (« Run it on drums-only
  audio »). Sur un mélange, rien n'est mesuré nulle part.
- Le pipeline du Composer ne permet PAS de séparer une piste : `composer/function_specs.py:99-105`
  (`_separate_applies`) refuse `separate` sur toute card dérivée (« séparer une piste de batterie en
  six n'a pas de sens, et rangerait des pistes de pistes dans le lot », 2026-11-12), et
  `derive_stem_cards` remet l'interrupteur à faux. La card de batterie porte bien ce qu'elle est
  (`derived_role='drums'`, `derived_cards.derive_cards`) ; le tirage (`model_for_task` →
  `launch_model_choice`), lui, ne lit aucune entrée de contenu : les jetons d'entrée sont des NATURES
  (`work_audio`), et `input_attributes` juge des attributs MESURÉS dans le fichier (`media_probe`),
  où « batterie » ne se mesure pas.
- ⏳ **Décision de Fabien** : (a) lever l'interdit pour un séparateur qui DÉCLARE la piste qu'il
  attend (une capacité canonique neuve, par ex. `input_stems: ['drums']`, au vocabulaire de
  `model_capabilities`), le tirage d'une card de piste ne retenant que les séparateurs qui la
  déclarent, celui d'un mélange que ceux qui n'en déclarent aucune ; les pistes de la batterie
  rejoignent alors la famille (imbrication, `ROUTE §10.7`) ; (b) garder l'interdit et faire de la
  DrumSep un modèle choisi à la main sur une card où l'on a versé une piste de batterie.

**Relu le 2026-12-24 — (a) est un pansement, les SOUS-TÂCHES existent.** Fabien : *« La card séparée
porte déjà le sous-process séparation des pistes mais "sans objet". C'est une déclaration qui le rend
sans objet ? […] j'ai plutôt l'impression que c'est un pansement. Le jour où je veux séparer main
droite/main gauche sur du piano, on retombe sur le même problème. […] on a aussi ajouté les
sous-tâches pour […] spécialiser une tâche lors de l'évaluation, de futurs entraînements […] Ne
serait-ce pas ce qu'il faudrait réutiliser ? »*
- **« Sans objet »** vient de `ProcessSpec('separate', …, applies=_separate_applies)`
  (`composer/function_specs.py:353`) : la bande le déclare, mais la RÈGLE est un prédicat écrit à la
  main dans l'app (`:99-105`, « `derived_role` posé → faux »), pas une donnée.
- **Le mécanisme qui existe** : les USAGES (sous-tâches) — `manifests/builtin/dataset.py`,
  `USAGE_CONSTRAINTS` (l.76-84 : son, locuteurs, chevauchement, fidélité) et `USAGE_PROFILES`
  (l.93-103 : réunion, entretien, cours, podcast, téléphone) ; un jeu déclare l'usage qu'il sert
  (`catalog/measures.usage_of`, `serves_usage`, `usage_datasets`, l.131-172) ; la card du Transcriber
  porte son usage (`transcriber/models.py:95`, choix `usage_choices`) ; le tirage le lit
  (`auto_model.RESOLUTION_KEYS`, l.314-324) et la mesure interne se restreint aux références des jeux
  qui le servent (`model_selector._internal_values`, décision 2 de M5). `input_stems` en aurait été un
  second vocabulaire.
- **Option (c), proposée** : la SOURCE à séparer comme contrainte d'usage (`source` : mélange,
  batterie, piano…) et des profils (`drum_kit`, `piano_hands`…) ; le jeu DrumSep de MVSep déclare
  `drums` ; la card reçoit son usage de son CONTENU (`derived_role`) par un détecteur déclaré, comme
  la famille de page du Reader (`FAMILY_DETECTORS`, `detected_by`, l.325-335) ; `_separate_applies`
  devient « un séparateur installé sert l'usage de cette card » ; la mesure et un futur entraînement
  se rangent par le même usage. Main droite / main gauche = un profil de plus, pas du code.
- **Ce que (c) exige — mesuré, deux trous** : (1) l'usage CLASSE seulement
  (`RANKING_RESOLUTION_KEYS`, l.324) ; l'éligibilité passe par `needs` ({capacité: valeur},
  `need_candidates`, l.482-494), qui rend le domaine ENTIER quand aucun modèle ne répond (règle de
  l'enhancer) — une card de batterie retomberait alors sur un séparateur de mélange : il faut une
  éligibilité par usage qui, elle, dit « aucun » ; (2) l'usage n'est un champ que du Transcriber — le
  Composer le recevrait (champ, migration additive) ou le dériverait sans champ.
- ⏳ **Décision de Fabien** entre (b) et (c) ; (a) retirée.

## Session du 2026-12-24 — « même modèle » : deux définitions qui divergent (constat, rien de corrigé)

Question de Fabien sur le point 8 (*« Pour 8, oui je suis d'accord. Comment fait-on ? Les alias ?
Sinon comment ? »*) : UNE définition de « même modèle ». Aujourd'hui il y en a deux.
- **Le relais** (`auto_model.same_model_keys`, « un modèle choisi reste le même » servi ailleurs)
  lit `AIModel.hub_repos()` : `hf_repo` et `quantized_base`, en minuscules — les dépôts du Hub
  DÉCLARÉS. 288 lignes ouvertes sur 604 en déclarent un.
- **Les bancs** (`benchmark_sync`) apparient par la même lecture des dépôts, PLUS une heuristique de
  nom (`_identity`) et des alias confirmés à la main (`ALIAS`, clé de catalogue → entrée de banc).
- **Mesuré (lecture seule)** : sur 28 entrées de banc qui réunissent plusieurs lignes, **11** sont
  séparées par le relais — Gemma 4 31B (QAT local, ILaaS, Albert, OpenRouter : le QAT déclare
  `…-qat-q4_0-gguf` / `…-qat-q4_0-unquantized`, les autres `google/gemma-4-31b-it`), Qwen3.8-27B
  (ILaaS et Ollama ne déclarent aucun dépôt), Qwen4 35B-A3B (Ollama sans dépôt), bge-m3 (Ollama par
  alias)… ; certaines à raison (Qwen2.5-VL 72B rangé sous Qwen2.5-72B, Qwen3-Coder et Qwen3-VL sous
  Qwen3-30B-A3B : l'heuristique de nom réunit des modèles DIFFÉRENTS). À l'inverse, **3** dépôts
  réunis par le relais sont séparés par les bancs (FLUX.1-dev et son GGUF, Mistral Small 4 et sa
  version `:batch`, Qwen3.6 27B et `:tee`).
- **Proposition (à trancher)** : ⏳ `decision:identite-unique-du-modele` UNE fonction d'identité sur `AIModel`, lue par le relais ET par
  l'appariement des bancs — la lignée DÉCLARÉE (`extra_info.base_model` /
  `base_model_relation`, aujourd'hui sur 17 lignes seulement ; `quantized_base`) remontée jusqu'au
  dépôt racine, les dépôts de `platform_ref`, et `ALIAS` repris comme identité DÉCLARÉE des lignes
  sans lignée (Ollama, ILaaS) ; l'heuristique de nom ne servirait plus qu'à TROUVER l'entrée de banc
  d'une identité, jamais à dire que deux lignes sont le même modèle. Les alias seuls ne suffisent
  pas : ils relient une ligne à un banc, pas deux lignes entre elles. Mesure avant/après : les
  tirages (`draw_snapshot`) et les appariements de bancs.
- *2026-12-27* : la note INTERNE partagée entre fournisseurs lit la définition du relais (`hub_repos`), entre
  distants seulement (`cloud_models.served_elsewhere`, `WAMA_QUALITE §10.13`) — pas de troisième définition ; la
  proposition ci-dessus reste à trancher.

## Session du 2026-12-24 — la QUANTIFICATION se choisit aussi pour une proposition Ollama

Demande de Fabien, devant Mistral 5 Nano : *« quand je veux installer un modèle via ollama, je n'ai pas
le choix de la quantification »*. Mesuré sur ses six propositions, avant d'écrire :
- **bibliothèque Ollama** : `install_options` ne lisait que le Hub — zéro option. Le registre publie
  pourtant tout avant téléchargement : le poids (manifeste) et, dans la couche de configuration, le
  format (`gguf` / `safetensors`) et la quantification ;
- **dépôts GGUF du Hub** : WAMA RECOMMANDAIT `imatrix.gguf` (0,5 Go, la matrice qui a servi à
  quantifier) dans l'un, et le SECOND MORCEAU d'un BF16 découpé (14,3 Go sur 55,8) dans un autre ; un
  dépôt sans projecteur ne le disait qu'après le clic.

**Livré** :
- `ollama_registry.every_tag` (page `/tags`, complète : 51 étiquettes de `gemma4` contre 13 par
  `tags()`, qui reste à `tag_equivalent`) et `tag_facts` ; `prospector._library_options` : les
  étiquettes du MÊME modèle (même taille ; `latest` tient la sienne de l'étiquette de même contenu), une
  option par contenu, la quantification, le poids, le verdict. Un autre mot dans l'étiquette
  (`-coding-mtp-`) = un autre modèle : montré « famille », jamais recommandé. Le choix se range en
  `prospect.library_tags` et passe par `spec_for_choice`, `request_install` et la garde de disque, comme
  une variante du Hub. Sans choix : l'étiquette proposée, comme avant ;
- **grisé avec sa raison** : une étiquette `safetensors` (`-mlx`, `-nvfp4`), que lit le moteur MLX
  d'Ollama, absent de l'installation de l'hôte (relevé de son dossier `lib/ollama` : llama.cpp
  seul) ; un GGUF DÉCOUPÉ, que le registre du Hub refuse de servir à Ollama (HTTP 400, « does not
  yet support pulling sharded GGUF ») — ses morceaux font UNE option, au poids de l'ensemble ;
- un dépôt sans rien d'installable le dit à l'ouverture (`refusal`), à la page et à l'assistant.

Relevé après : Mistral 5 Nano propose Q4_K_M (49,4 Go), BF16 (55,8 Go) et deux étiquettes MLX
grisées. **Aucune ne tient sur les 24 Go de la carte** : Ollama en laisserait la moitié en mémoire
centrale. Gardes : `tests_ollama_hub_gguf` (`WhatIsNotAModelFileTest`, `OllamaLibraryQuantisationTest`),
geste navigateur `model_manager.install_choice.ui`.

## Session du 2026-12-27 — TripoSR installé par la route, premier objet 3D depuis une photo

Demande de Fabien : *« installe TripoSR et lance le premier objet […] Tout se fait par la route de wama »*.

**Route** : manifestes `trimesh` 5.2.6 et `PyMCubes` 0.1.6 validés, `install_library --allow --apply` (rien de
rétrogradé), code au commit `107cefd` avec son correctif, poids par le pilote `files`. Trois trous de la route, comblés DANS
la route :
- un **correctif qui évolue** : la route lisait l'ancien, posé par elle, comme des modifications faites à la main, et
  refusait. Elle garde maintenant une copie de ce qu'elle pose (`.git/wama-patch.diff`) et le remplace (`patch_outdated`) ;
  une ligne écrite à la main bloque toujours ;
- **« Valider » disait « écrit »** au corpus pour une librairie pas encore installée, sans écrire de fichier
  (`corpus.follow`) ;
- le code de TripoSR **tirait du Hub** le `config.json` de `facebook/dino-vitb16` (454 octets) à chaque chargement :
  écrit dans le correctif.

**Ce que l'essai a montré, qu'aucun test ne disait** : l'objet sortait couché et ses faces retournées (volume signé
négatif). PyMCubes rend ses sommets en (x, y, z), torchmcubes en (z, y, x) : la permutation « reproduite » était en trop.

**Mesuré** : 3 à 4 s par objet une fois le modèle chargé, 2,5 Go de mémoire vidéo au plus ; à froid, 170 s, dont 129 s pour
le seul import de `transformers` (ViT) à travers `/mnt/d`. Détourage par SAM 3 : 3,8 Go, 313 s à froid.

**Premier objet réel**, une photo de rue de trois quarts : plaque masquée par l'Anonymizer (le flou laissait deviner la
forme des caractères ; une roue avait été prise pour un visage, laissée nette par « Ce qu'on floute »), voiture découpée
(3 voitures trouvées, la plus grande gardée), 106 480 faces, étanche, volume positif. Trop courte d'environ un tiers (boîte orientée ramenée à
4,20 m : 2,74 × 1,90 m, la vraie 1,73 × 1,51) et penchée de 7° : la mesure à refaire sur chaque candidat. ⏳ La fonction neuve n'a pas été jouée
par les workers en service (ils ne la connaissent qu'après une relance) : elle l'a été hors d'eux.

## Session du 2026-12-29 — Cohere Transcribe 2.0 par la route : six trous du rôle `backend`, comblés dans la route

Le premier backend proposé passait tous les contrôles et l'essai. Sa lecture en entier a trouvé ce que rien ne disait :
- il offrait le **mode propre** et l'ignorait : il lisait `transcript_mode`, le nom de la librairie, quand WAMA passe `clean_mode`. Le contrat
  de transcription dit maintenant quel réglage va avec quelle capacité (`READ_WHEN_DECLARED`), et le contrôle refuse une capacité
  déclarée dont le réglage n'est jamais lu (`backend_proposals.declared_unread`) ;
- le rôle n'avait **jamais lu la consigne** de `transcribe` : l'extrait du contrat est coupé à 9 000 caractères, avant elle, comme pour les
  images et l'OCR. Les méthodes à écrire sont servies en entier après la coupe (`run_backend.contract_excerpt`) ;
- il ne **bornait pas la durée**, « la librairie découpe elle-même » : vrai, mais elle donne tous les morceaux en un seul lot. Mesuré sur 26 min
  (48 morceaux) : 9,2 Go en un lot et 19 s ; 4,9 Go par huit, environ 50 s ; 4,2 Go un par un, environ 290 s (extrapolé de 33 tours).
  Rien ne s'accumule : 4,05 Go après chaque tour. La réponse est donc la borne commune (`max_audio_seconds`, découpe du
  worker), pas une boucle ; son absence est une erreur quand `generate()` est appelé hors de toute boucle (`unbounded_generation`) ;
- l'essai ne chargeait **qu'une fois**. Un worker garde le backend et rappelle `load()` à chaque card : recharger empile une copie du modèle
  (FrWhisper et Kyutai, 2026-10-02, rappelé par Fabien). Tout essai rappelle `load()` et refuse un modèle remplacé (`_reload_refusal`) ;
- la proposition suivante, sans erreur ni avertissement, **perdait tout après 35 s** : la librairie rend un texte par morceau, elle n'en gardait
  que le premier, et l'essai ne jouait que 30 s. Il rejoue un extrait de 75 s et refuse un texte ou des temps qui s'arrêtent avant la
  fin (`transcribed_long`) ; un moteur borné plus court n'est pas concerné, WAMA lui découpe l'audio ;
- le rôle lisait la librairie du **mauvais environnement** : l'API de transformers 4.57, sans la classe de Cohere, et sa version à épingler. Il lit
  celle de l'environnement où le modèle tournera (`trial_environment`, qui répondait toujours « ici » sans classe proposée), et, dans une
  librairie de centaines de modèles, le dossier de CELUI-CI (`run_backend.model_api`) : c'est là qu'est écrit comment recoller les morceaux.

⚠ La matière **compacte** retire l'usage publié par le modèle : relancé ainsi, avec un relais sur un autre modèle, le rôle a écrit un backend
que l'essai a refusé quatre fois. Le script du skill `route-modele` la forçait ; elle se demande désormais (`--compact`).

## Session du 2026-12-30 — Parakeet Ultra et Nemotron 3.5 ASR installés ; un Hub muet laissait un modèle sans tâche

Demande de Fabien (2026-12-29) : les installer par la route et les évaluer.
- **Parakeet Ultra** (`huggingface:moondream/parakeet-ultra`) est Parakeet TDT 0.6B v3 ré-entraîné : même
  architecture, mêmes 25 langues, licence CC-BY-4.0. Ses poids sont là, mais le plan disait « rien ne reste à faire »
  sur un modèle inutilisable. Cause : le Hub a répondu 429 à la dernière lecture de l'installation, et
  `provenance.record_after_install` jetait alors la TÂCHE du candidat avec l'identité manquante ; un modèle sans
  tâche ne doit rien à la route. ✅ Corrigé dans la route : l'identité se lit dans la fiche installée avec les poids
  (`provenance.installed_card_identity`), et la tâche s'écrit toujours sous NOTRE nom (`canonical_task`) : sous
  celui du Hub, aucun contrat ne la connaît. Garde : `tests_identity_route`, deux contre-épreuves rouges.
  ~~⏳ **Son manifeste en attente (30/12, 03:00) est à REJETER**~~ : deux passages du rôle `model`, deux moteurs faux —
  `photon`, le seul que la fiche nomme, puis `nemo`, qui lit une archive `.nemo` absente du dépôt. Il porte pourtant la classe `ParakeetForTDT`, présente dans l'environnement « transformers »
  EXISTANT (5.27.1) : même moteur que Nemotron, aucune librairie de plus.
  ✅ **Route corrigée le 2026-12-30 (`ba5b677c5`)** : un moteur que rien ne sert, ou dont le format manque au dépôt, cède
  à `transformers` quand un environnement d'exécution porte la classe du `config.json` (`role_utils._engine_from_config`).
  Rôle rejoué : `transformers`, un composant `model.safetensors`, « Valider » l'accepterait ; la proposition de 03:00 est
  remplacée. Le « fichiers illisibles sur le Hub » opposé à « Valider » était une panne passagère du Hub.
- **Nemotron 3.5 ASR** (`huggingface:nvidia/nemotron-3.5-asr-streaming-0.6b`) : installé, manifeste proposé
  (moteur `transformers`), ✅ validé ; ✅ backend écrit par le rôle, validé et commité (`a296edebc`). Sa classe demande un
  transformers récent : l'environnement « transformers » (5.27.1), pas le venv de référence (4.57.6).
  ✅ **Second trou de la route (2026-12-30, `b8b80a5ab`)** : rejoué, le rôle avait changé d'avis (`nemo`, le fichier `.nemo`)
  alors que le catalogue déclarait déjà `transformers`. « Valider » comble les vides et ne remplace rien : l'anatomie d'un
  moteur se serait posée sous un autre. Le moteur déclaré est désormais un fait posé AVANT l'anatomie, et ce qui était
  écrit pour un autre moteur tombe avec lui (`role_utils.enforce_established_composition`).
  ✅ **Troisième trou (même jour)** : le backend proposé donnait un CHEMIN au processeur, qui attend le son ; il attrapait
  l'exception et n'en rendait que le texte, sans ligne ni fonction. Deux passages du rôle ont buté sur la même phrase.
  L'essai joint désormais ce que le module journalise en erreur (`backend_proposals._journaled`), et le rôle reçoit le
  code de la fonction qui a levé.
  ✅ **Quatrième trou (même jour)** : la fiche du modèle, coupée par le bas à 16 000 caractères, perdait son exemple
  (au 17 020ᵉ pour Nemotron ; Parakeet v3, Canary 1B v2 et LocateAnything de même). Cinq reprises ont avancé d'une erreur
  chacune, la dernière transcrivait mais sans temps. `run_backend.card_excerpt` garde d'abord l'usage du moteur.
  ✅ **Cinquième trou (même jour)** : la mémoire de la machine, prise par d'autres calculs, a fait échouer deux essais ; le rôle
  corrigeait un module sain. L'essai se dit non joué et se rejoue (`backend_proposals._host_fault`, `HOST_REPLAYS`).
  ✅ **Sixième trou (même jour)** : la proposition de 19 h 01 PASSAIT l'essai avec un seul segment de 0 à la fin. ⛔ Ne pas la
  valider : la card n'aurait qu'un bloc de cinq minutes. L'essai refuse un segment de plus de 40 s, et le rôle reçoit ce que
  `generate` rend et le code de `decode` (`run_backend.returned_material`) : `decode(output.sequences,
  durations=output.durations)` rend l'instant de chaque morceau de mot, mesuré sur l'extrait de l'essai.
  ✅ **Septième trou (même jour)** : la proposition de 19 h 25 a de vrais temps, mais prend ces morceaux pour des mots. ⛔ Ne pas
  la valider : ses segments s'écrivent « la person ne en », et `unload()` lève quand rien n'est chargé. L'essai compare le texte
  des segments au texte rendu (`backend_proposals.garbled_segments`) et décharge deux fois ; le recollage, qui vivait dans le
  seul backend de Kyutai, est au contrat (`speech_to_text_base.words_from_pieces`).
  ✅ **Proposition de 19 h 53 validée** à 22 h 35 : le module écrit est le même au caractère près. Relue en entier. Essai passé, cinq segments aux mots entiers ; rejouée à part sur
  50 s de réunion, sur le processeur : langue détectée (« fr »), aucune étiquette `<fr-FR>` dans le texte ni les segments.
  ✅ Évalué à plusieurs longueurs de passage le 2026-12-31 (plus bas). `supports_streaming` y est vrai pour le modèle ; WAMA ne lui envoie que des fichiers.
- ✅ **Huitième trou (2026-12-30, Parakeet Ultra, manifeste validé)** : deux passages du rôle butent sur « Can't load feature
  extractor ». Son type `parakeet_tdt` est rangé dans `models/parakeet`, que le rôle ne trouvait pas (`run_backend.model_folder`) ;
  et son dépôt ne publie ni processeur ni réglages de génération (`unpublished_material`). Ils se lisent chez un modèle installé
  dont le `config.json` est identique à l'octet, ici Parakeet v3 (`same_model_settings`). Construit ainsi, sur le processeur :
  26 s de réunion transcrites en 7 s, l'instant de chaque morceau de mot rendu.
- ✅ **Neuvième trou (2026-12-31, même modèle)** : la proposition de 23 h 54 passait l'essai et n'aurait transcrit AUCUNE card.
  Jouée à part sur la carte : poids en demi-précision, entrées en pleine précision ; et tout fichier hors de 16 kHz refusé, alors
  que le worker découpe un fichier à SA fréquence. L'essai, sur le processeur et à 16 kHz, ne voyait ni l'un ni l'autre : il joue
  un extrait à 44,1 kHz, puis deux secondes en demi-précision (`backend_proposals.half_precision_refusal`). Un réglage déclaré
  mais seulement journalisé (`supports_vad_filter`) est refusé aussi (`_working_statements`). Nemotron, validé la veille, a été
  joué sur la carte aux deux fréquences : juste.
- ✅ **Dixième trou (2026-12-31, même modèle)** : la proposition de 0 h 38 laissait « <blank> » dans chaque phrase. L'essai la refusait
  sans dire pourquoi ; il nomme désormais tout jeton du modèle resté dans le texte (`SPEECH_MODEL_TOKEN`). La reprise avait reçu une
  réponse vide du fournisseur : elle se redemande une fois.
- ✅ **Nemotron 3.5 ASR à plusieurs longueurs de passage** (2026-12-31, quatre premières minutes de six enregistrements français,
  trois réunions et trois entretiens, sur la carte, WER moyen) : **39,2 % à 300 s**, sa déclaration ; 42,0 % à 30 s ; 41,6 % à 10 s ;
  avec 0,25 s de silence, 41,6 % et 41,0 %. Rien à changer. ✅ Entré le même jour dans les 19 lots d'évaluation
  (`measure_models --enroll`), 19 cards réussies : au niveau de Parakeet v3 (`WAMA_QUALITE §9bis`, « Chiffres en service »). L'une
  avait été arrêtée comme bloquée (15 min 33 s pour 3 min 53 s prévues) : rejouée carte libre, elle passe en 6 min, chargement
  compris ; sa génération est bornée, c'est la carte partagée avec un autre calcul qui l'avait ralentie.
- ✅ **Onzième trou (2026-12-31, Parakeet Ultra)** : une réponse vide au PREMIER appel arrêtait le rôle, qui ne redemandait qu'aux
  reprises (`d2f8dc7d6`) ; et la route montrait le code de l'extracteur sans dire d'où l'importer : le rôle l'a réécrit à la main,
  faux trois fois. Chaque classe montrée vient avec sa ligne d'import, et l'interdiction de la réécrire (`435ff579c`).
- ✅ **Douzième trou (2026-12-31, même modèle)** : la proposition de 4 h 13 passait l'essai avec des TEMPS faux — la librairie rend
  des secondes, le module les reconvertissait comme des trames, 26 s de parole tenaient en 2. La règle des temps n'était jouée que
  sur l'extrait long, dont une borne de 30 s dispense : elle vaut aussi pour l'extrait court (`90781f3b1`). La proposition de
  4 h 28 est juste.
- ✅ **La proposition de 4 h 28, relue en entier et jouée sur la carte** (16 et 44,1 kHz : 0,6 s pour 26 s de parole, pic 1,35 Go,
  passages bien placés), validée par Fabien le 2026-12-31 à 12 h 34, commitée telle quelle (`29ced5e1c`). Dix-neuf cards
  d'évaluation réussies (`measure_models --enroll`), sans relance de WAMA : **le meilleur moteur mesuré sur les phrases lues
  (6,6 %), au niveau de Whisper et de Fluid Speech en réunion** (`WAMA_QUALITE §9bis`, « Chiffres en service »).
- ⚠ **À lire dans la proposition de backend de Parakeet Ultra** : sa fiche ne publie d'usage que par Photon (librairie
  `moondream`), et son dépôt ne porte que `config.json`, `model.safetensors` et `tokenizer.json`, sans réglage du
  processeur audio. Son `config.json` dit bien `ParakeetForTDT`, que Transformers porte : ✅ cela suffit (2026-12-31), les réglages
  du processeur et de la génération étant ceux du modèle de base, que la route montre au rôle.
- ✅ Parakeet Ultra mesuré à PLUSIEURS longueurs de passage avant d'être jugé (2026-12-31, les six extraits de quatre minutes de
  Nemotron, `WAMA_QUALITE §9bis`, « Longueur des passages et silence »), erreurs verbatim moyennes : 30 s avec 0,25 s de silence
  (déclarées) 31,8 %, 30 s sans silence 31,4 %, 10 s 32,1 % avec ou sans, **60 s et 120 s 30,6 %** (Nemotron, mêmes extraits :
  39,2 %). Le rôle a repris la borne de Photon, 30 s ; 60 s fait un point de mieux en moyenne sur ces extraits.
  ✅ Close le 2026-12-31, sans nouvelle proposition ni « Valider » : la borne écrite par le rôle n'est plus qu'un POINT DE DÉPART,
  WAMA mesure la sienne pour chaque moteur (`model_manager/services/engine_tuning.py`, demande de Fabien : « un mécanisme
  universel et uniforme pour le déterminer automatiquement »). Pour Ultra : 60 s sans silence. Règle et chiffres :
  `WAMA_QUALITE §9bis`, « La longueur des passages se mesure toute seule ».
