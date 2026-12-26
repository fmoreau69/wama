<!-- WAMA:GENERE(dev-briques) — généré par « python manage.py doc_facts » depuis le plan de wama/common/docs_catalog.py ; ne pas éditer -->
# Briques communes — API

> Doc développeur **générée** : chaque section vient de la doc de construction (source citée en pied) ou des registres eux-mêmes. Pour la corriger, corriger la SOURCE — ce fichier est réécrit par `python manage.py doc_facts`.

**292 mécanismes** en 9 domaines. Ce qu'une brique FAIT est sa ligne de registre (`wama/common/mecanismes.py`) ; comment l'APPELER est ce que son module expose, lu dans le code par AST. Qui l'utilise, et ce qui manque : la [carte des mécanismes](../construction/architecture/WAMA_MECANISMES.md).

## Ressources & exécution

### Cache par empreinte de fichier

Garde une valeur calculée depuis un fichier (lecture AST, rendu markdown, compte de lignes) tant que son empreinte — date de modification, taille — n'a pas changé : un fichier modifié est relu, jamais servi périmé. Extrait le 2026-09-14 : le catalogue des docs portait le geste en dur, et l'inventaire des backends relisait 6 237 fois des fichiers pour UNE extraction de manifeste (48 résolutions d'un même vivier). ⚠ Ne convient qu'à ce qui ne dépend QUE du fichier

- **Domicile** : `wama/common/file_cache.py`
- **Module** : Cache par EMPREINTE de fichier — une valeur calculée depuis un fichier, gardée tant que le fichier n'a pas changé.
- **API publique** (2) :
  - `file_stamp(path) -> Optional[tuple]` — `(mtime_ns, taille)` du fichier (ou du dossier), `None` s'il est illisible.
  - `class FileCache` — `get(chemin, calcul)` : `calcul(chemin)` n'est rappelé que si l'empreinte a changé.

### Choisir un modèle non installé : l'installer ou en prendre un autre

DEPUIS LE 2026-12-26 (décision de Fabien) : dans TOUT menu de modèles du catalogue, une option absente reste choisissable ; la choisir n'enregistre rien et pose la question — « Installer » (LA modale du model manager : variantes, taille, garde d'espace, suivi) ou « Choisir un autre modèle ». Le modèle d'avant reste pendant l'installation et si elle échoue. L'option porte ce que le serveur en sait (`data-install`, `model_selector.install_offer`), jamais lu dans un libellé ; seul un GESTE la pose, une card inspectée ne demande rien. Le choix en attente survit au rechargement de la page (retenu par l'onglet, par compte). Un menu de plus y entre sans une ligne ; `Param.options_install_first` dit qu'aucune tâche n'attend derrière le réglage

- **Domicile** : `wama/common/static/common/js/wama-model-install.js` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)

### Client du service TTS

L'appel POST /tts UNIQUE vers le microservice TTS (payload contractuel, 503 « loading » → TTSServiceLoadingError, WAV temporaire ou bytes) ; les POLITIQUES (retry Celery, chunking, replis) restent aux appelants — extrait 2026-08-28 : 4 exemplaires vivaient dans le dépôt, un seul détectait le 503. Depuis le 2026-10-10 le service ÉCOUTE aussi : `stt_via_service` (POST /stt, Whisper chaud, conversation vocale de l'assistant) partage le même appel et la même traduction d'erreurs (`_post`). Le service lui-même (uvicorn :8001) vit à côté du client depuis le 2026-10-28 (`service.py`, ex-`tts_service.py` à la racine). Et la voix AU FIL DE L'EAU (2026-10-28) : `tts_stream_via_service` → POST /tts/stream (PCM 16 bits, `TTSBackend.synthesize_stream`), joué par le canal commun (`WamaApp.Speech.stream`) ou l'avatar (`WamaAvatar.streamPlayer`) ; UNE réponse en flux vers le navigateur (`streaming.speech_stream_response`, 2026-12-01) pour la voix de l'assistant et « Écouter » d'une app de synthèse — vitesse et hauteur par la fréquence de lecture

- **Domicile** : `wama/common/tts/service_client.py` · **doc** : [docs/construction/ui/MODES_QUEUE_UX.md §2bis](../construction/ui/MODES_QUEUE_UX.md)
- **Module** : Client COMMUN du microservice TTS (`common/tts/service.py`, FastAPI, uvicorn :8001).
- **API publique** (8) :
  - `class TTSServiceLoadingError(Exception)` — Le service TTS répond 503 « loading » (démarrage/chargement d'un moteur) —
  - `service_url() -> str` — URL du service TTS : settings Django si disponibles, sinon env, sinon défaut.
  - `tts_eta_key_size(text, model)` — (clé, taille, unité) de l'ETA d'une synthèse par le service : durée ∝ longueur du texte,
  - `tts_via_service(text, model, *, language='fr', voice_preset='default', speaker_wav=None, multi_speaker=False, scene_description='', options=None, read_timeout=…` — Synthétise `text` via le microservice TTS et renvoie le chemin d'un WAV TEMPORAIRE
  - `tts_stream_via_service(text, model, *, language='fr', voice_preset='default', speaker_wav=None, options=None, read_timeout=30, user=None, multi_speaker=False,…` — La même demande AU FIL DE L'EAU (2026-10-28, voix de l'assistant) : rend `(rate, morceaux)`,
  - `stt_via_service(audio, *, content_type='audio/wav', language='', model=None, read_timeout=90)` — Transcrit un extrait COURT (octets audio) par le même service — la conversation vocale de
  - `speech_only_via_service(audio, *, content_type='audio/wav', read_timeout=90)` — Les seuls passages PARLÉS d'un extrait (WAV 16 kHz mono), b'' s'il n'y en a aucun — le
  - `end_of_turn_via_service(audio, *, read_timeout=1.5)` — Probabilité que la personne ait FINI sa phrase (0 à 1), d'après les 8 dernières

### Contrat de backend

Cycle de vie commun des porteurs de modèle — ALIMENTATION du gouverneur (enveloppe load/unload/process à toute profondeur d'héritage) et CAPACITÉS déclarées par le moteur (supports_*), lues par le catalogue

- **Domicile** : `wama/common/backends/base.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Contrat de backend de modèle COMMUN à WAMA — extrait de l'app de référence (Transcriber).
- **API publique** (7) :
  - `class LoadPrecision` — Une précision de CHARGEMENT qu'un moteur sait appliquer à un modèle (`ROADMAP §Gouvernance`,
  - `unload_live_backends(model_key: Optional[str]=None, exclude_sources=None, *, contract=None, keep=None) -> int` — Décharge les backends résidents de CE process ; rend le nombre d'instances déchargées.
  - `refresh_live_reservations() -> int` — Rafraîchit le TTL de la ligne de registre de chaque backend résident de CE process.
  - `start_reservation_heartbeat() -> bool` — Lance, UNE fois par process, le battement qui garde vivantes les lignes des résidents.
  - `weights_loading(instance=None, *, model=None, keys=None)` — Un chargement de poids fait PENDANT le travail, hors de `load()` (MusicGen à chaque génération,
  - `class BaseModelBackend(ABC)` — Backend de modèle local (chargement/déchargement + traitement).
  - `seed_generators(seed: int) -> None` — Pose `seed` sur les générateurs que les moteurs tirent (2026-10-22) : `random`, numpy, torch

### Côté d'exécution (qui met une tâche en file)

Tout passe côté WSL, rien côté Windows, sauf les tests à la demande (règle de Fabien, 2026-09-29) : sous tests et hors WSL le broker est EN MÉMOIRE, l'envoi Windows est écrit au journal, la synchro de démarrage n'est pas dispatchée. Une décision, lue par `settings`, `wama/celery.py` et `model_manager`

- **Domicile** : `wama/common/services/runtime_side.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : QUEL PROCESSUS a le droit de mettre une tâche Celery en file — une décision, un seul endroit. Doc : `INFRA_WSL_VS_WINDOWS.md §Deux Redis`.
- **API publique** (2) :
  - `running_tests(argv=None) -> bool` — Le processus est-il une suite de tests (`manage.py test …`) ?
  - `tasks_dispatched(argv=None, os_name=None) -> bool` — Ce processus met-il ses tâches dans le VRAI broker ? Seulement côté WSL, hors tests.

### Dossiers connectés distants (rclone)

Monte un stockage distant comme un dossier du filemanager : nuage WebDAV, partage réseau SMB, Google Drive, OneDrive — chacun DÉCLARÉ comme type de stockage (champs saisis, connexion par le navigateur), la nature de ses options lue dans rclone. Secret chiffré passé par l'environnement, proxy de la source, accès vérifié avant montage, remontage au redémarrage, révocation au retrait (2026-10-10/11). Le montage du noyau (cifs) ne reste que le repli sans rclone

- **Domicile** : `wama/filemanager/remote_mounts.py` · **doc** : [docs/construction/suivi/ROADMAP.md](../construction/suivi/ROADMAP.md)
- **Module** : remote_mounts — dossiers DISTANTS montés par rclone sous le « dossier connecté » du filemanager : nuage de fichiers (WebDAV, Nextcloud), partage réseau (SMB), Google Drive, OneDrive.
- **API publique** (30) :
  - `class Field` — Un champ de la fenêtre « Connecter un dossier ».
  - `class StorageType`
  - `storage_type(key: str) -> StorageType | None`
  - `rclone_binary() -> str | None` — Le binaire rclone : réglage `WAMA_RCLONE_BIN`, puis le PATH, puis `~/.local/bin` (où il
  - `rclone_providers() -> dict` — {stockage: {option: métadonnée}} décrits par le rclone INSTALLÉ, ou {} sans rclone.
  - `backend_available(backend: str) -> bool` — Le rclone installé connaît-il ce stockage ?
  - `storage_form(key: str, values: dict | None=None) -> dict` — Ce que la fenêtre « Connecter un dossier » affiche pour un type : ses champs (libellé
  - `oauth_types_offered() -> list[dict]` — Les stockages à connexion OAuth que l'instance PROPOSE : client OAuth posé, stockage
  - `is_remote_url(text: str) -> bool` — Le chemin saisi désigne-t-il un dossier DISTANT (adresse web) plutôt qu'un chemin ?
  - `webdav_config(url: str, username: str='') -> dict` — La configuration d'un montage WebDAV, tirée de l'adresse SAISIE.
  - `smb_config(server: str, host: str, share: str, subpath: str='', username: str='', domain: str='') -> dict` — La configuration d'un partage réseau. `server` est le nom SAISI (il nomme le point de
  - `display_name(config: dict) -> str` — Nom d'affichage proposé : le dernier dossier de l'adresse, sinon le serveur.
  - `mount_point_name(config: dict) -> str` — Nom du point de montage : stable pour un même compte sur un même serveur et chemin.
  - `make_mount_point(name: str)` — `(Path | None, erreurs)` — crée le point de montage `name`.
  - `rclone_target(config: dict) -> str` — Le chemin rclone du dossier : un stockage « à la volée » (`:smb:`), configuré par
  - `target_refusal(config: dict) -> str` — Pourquoi le serveur ne doit PAS contacter la cible de ce dossier — '' si elle est admise.
  - `check_access(config: dict, password: str)` — `(ok, erreur)` — les identifiants ouvrent-ils le dossier ? Liste un niveau, sans monter.
  - `is_mounted(path) -> bool` — Le dossier DISTANT de ce chemin répond-il ? Un point de montage VIVANT : quand rclone tombe
  - `declared_point(path)` — Le point de montage que `/etc/fstab` déclare pour ce chemin (le plus profond qui le couvre),
  - `unmount(path) -> bool` — Démonte un montage FUSE (paresseusement s'il est occupé ou mort).
  - `mount(config: dict, password: str)` — `(ok, chemin, erreur)` — monte le dossier distant et rend son chemin local.
  - `ensure_mounted(mounted_folder) -> bool` — Remonte un dossier distant dont le montage est tombé (redémarrage de WSL). Vrai si le
  - `release_credentials(config: dict, secret: str) -> bool` — Un dossier retiré (ou un montage qui a échoué) ne laisse pas d'accès ouvert : le mot de
  - `server_root(url: str) -> str` — La racine du serveur Nextcloud d'une adresse saisie (`https://nuage.fr`, ou
  - `login_flow_start(url: str)` — `(flux | None, erreur)` — ouvre un flux ; `flux['login']` est la page à ouvrir dans le
  - `login_flow_poll(flow: dict)` — `('pending' | 'granted' | 'error', données)` — l'utilisateur a-t-il accordé l'accès ?
  - `nextcloud_user_id(server: str, login: str, password: str) -> str` — L'identifiant qui figure dans l'adresse WebDAV. Il peut différer du nom de connexion
  - `revoke_app_password(config: dict, password: str) -> bool` — Révoque le mot de passe d'application que WAMA a obtenu par le navigateur : un dossier
  - `oauth_access(key: str) -> OAuthAccess | None` — L'accès que demande un type de stockage — None s'il ne se connecte pas par OAuth.
  - `oauth_account(key: str, token: str) -> dict` — Ce que la configuration doit savoir du compte connecté : son nom (le point de montage et

### ETA auto-apprenante

Estimation de durée par a-priori puis moyenne mobile, rangée par LIEU DE CALCUL (le matériel, ou la source d'un modèle distant : `compute_place`, 2026-10-26) ; un modèle CHAUD — distant, ou résident selon le gouverneur (`is_warm`) — ne paie pas de chargement, et quand l'appelant ne sait pas, c'est le gouverneur qui tranche (`pays_load`, 2026-10-27 : il était supposé chargé) ; sous la clé de catalogue d'un modèle, c'est aussi sa VITESSE D'INFÉRENCE, que le banc calibre et que le curseur rapide/qualité de toutes les apps compare (`comparable_speeds` → `model_selector.intent_choice`, 2026-10-11)

- **Domicile** : `wama/model_manager/services/eta_estimator.py` · **doc** : [docs/construction/suivi/journal/2026-07.md §10](../construction/suivi/journal/2026-07.md)
- **Module** : Estimateur d'ETA WAMA — *seeding* auto-apprenant et hardware-aware. ================================================================================
- **API publique** (15) :
  - `hardware_fingerprint() -> str` — Identifiant court du matériel de calcul (GPU + VRAM en Go décimaux) ; 'cpu' à défaut.
  - `compute_place(model_key: str) -> str` — OÙ tourne le calcul mesuré sous cette clé — la valeur sous laquelle l'ETA le range
  - `is_warm(model_key: str) -> bool` — Le modèle derrière cette clé est-il CHAUD — aucun chargement à payer avant de calculer ?
  - `names_catalogue_model(model_key: str) -> bool` — La clé d'ETA nomme-t-elle un modèle du CATALOGUE (elle-même ou après un préfixe d'usage) —
  - `pays_load(model_key: str, model_loaded: Optional[bool]=None) -> bool` — Le chargement du modèle entre-t-il dans l'estimation ? (2026-10-27, Fabien : « le gouverneur
  - `make_key(source: str, model_id: str) -> str` — Construit le model_key du registre : '{source}:{model_id}'.
  - `learned_speeds(model_keys) -> dict` — `{model_key: (unité, secondes par unité, échantillons)}` APPRIS pour chaque modèle à son lieu
  - `learned_speed(model_key: str) -> Optional[Tuple[str, float, int]]` — (unité, secondes par unité, échantillons) APPRIS pour ce modèle à son lieu de calcul, ou
  - `comparable_speeds(model_keys) -> dict` — `{model_key: secondes par unité}` APPRISES sur ce matériel pour TOUT le lot, ou {} s'il
  - `estimate(model_key: str, size: float=1.0, unit: str='item', model_loaded: Optional[bool]=False, fallback_seconds: Optional[float]=None) -> float` — Estimation (secondes) du temps TOTAL de traitement d'un item.
  - `record_run(model_key: str, size: float, unit: str='item', process_seconds: float=0.0, load_seconds: Optional[float]=None, user=None, catalogue_key: Optional[st…` — Enregistre une exécution RÉELLE pour affiner l'estimation (EMA, par hardware).
  - `record_load(model_key: str, seconds: Optional[float]) -> None` — Un chargement RÉEL de `model_key` qui a pris `seconds` — ignoré sous `COLD_LOAD_FLOOR_S`.
  - `record_unload(model_key: str, seconds: Optional[float]) -> None` — Un déchargement de `model_key` qui a pris `seconds` (rendre la mémoire, vider le cache).
  - `switch_seconds(model_key: str, unit: str='item', measured_only: bool=False) -> Tuple[float, float]` — (chargement, déchargement) de `model_key`, en secondes — ce que coûte de l'amener, puis de le
  - `relearn_lines_from_runs(apply: bool=False) -> dict` — Amorce la droite (`_line`) des clés de PROCESS qui n'en ont pas encore, depuis les lignes

### Gardes de process

Anti-boucle-de-crash (redélivrance) et réconciliation des tâches orphelines ; solde des tâches d'un worker MORT (preuve : processus disparu) au démarrage du worker relancé (`worker_ready`) et par la surveillance des workers (`scripts/worker_watchdog.sh` → `manage.py worker_died`) ; relance d'un élément EN COURS sur accord confirmé (`grant_replace`, `api/replace-grant/` — et, par la même route, l'accord « ne pas rejouer les amonts » du ▶ d'une étape, `grant_kept_upstreams`, que le lanceur d'étape consomme), la tâche remplacée ou arrêtée se retirant d'elle-même (`task_skeleton.LaunchSuperseded`) ; un SOUS-PROCESSUS de calcul que l'arrêt atteint (`run_child` : groupe de processus, battement par la progression de la glu, groupe entier arrêté sur ⏹, délai ou limite de durée — 2026-11-04). Un élément qui DÉCLARE sa clôture (`close_interrupted`) se clôt par elle — un journal daté, `InstallEvent` ; un modèle sans propriétaire se réconcilie en entier à l'ouverture de sa page (`reconcile_queue_of`, 2026-11-06)

- **Domicile** : `wama/common/utils/process_control.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : Contrôle de process COMMUN — brique transversale (cf. memory project_process_button_lifecycle).
- **API publique** (29) :
  - `grant_replace(model, pk, user) -> None` — L'utilisateur a CONFIRMÉ qu'il arrête le traitement en cours de cet élément pour le
  - `passes_asked(value) -> int` — Le nombre de passages que demande `value` (un champ de formulaire) ; 1 sans demande. `ValueError`, et
  - `pass_note(item) -> dict` — La NOTE du passage en vol de `item` (`{id, number, total, user, keep, mode}`), posée par son
  - `pass_notes(cards) -> dict` — `{pk: note}` des cards de `cards` dont un passage est en vol — une lecture du cache pour toutes.
  - `passes_of(item, app_id: str='') -> dict` — `{id, number, total, user, keep, mode}` — le passage où en est `item` dans une répétition ; `{}` hors
  - `launch_settings_of(item, process: str) -> dict` — Les réglages du seul lancement en cours de l'étape `process` de `item` ; {} sans. Lue par la
  - `grant_kept_upstreams(model, pk, user, process: str) -> None` — L'utilisateur a RÉPONDU, avant de lancer l'étape `process`, qu'il ne rejoue pas ses amonts
  - `take_keep_grant(model, pk, user, process: str) -> bool` — Consomme l'accord « ne pas rejouer les amonts » — il ne vaut que pour CET utilisateur et
  - `keeps_upstreams(item, process: str) -> bool` — Le lancement en cours de `item` reprend-il les amonts périmés de l'étape `process` ? Lue par
  - `end_passes(item, *, durable: bool=True) -> None` — Met fin à la répétition de `item`, s'il y en a une : arrêt, échec, version reprise. La note du
  - `withdraw_release_grant(item) -> None` — Retire l'accord « libérer la carte pour cette card » (`resource_governor.grant_release`) : la
  - `hold_between_passes(item) -> None` — La card va être dite réussie : la note de son passage ne couvre plus que l'instant qui la sépare de
  - `settle_pass(item) -> None` — L'ordonnanceur a pris l'issue RÉUSSIE de `item` (son passage gardé en version) : sa note le dit
  - `launch_refusal(err) -> tuple` — Le refus de `begin_processing` en `(statut HTTP, message)` — la même traduction pour tous les
  - `begin_processing(model, pk, *, user=None, reset=None, status_field: str='status', task_field: str='task_id', running_value: str='RUNNING', passes: dict | None=…` — Démarrage ANTI-RACE d'un item (pattern obligatoire AGENTS.md — généralise describer
  - `stop_instance(instance, *, status_field: str='status', task_field: str='task_id', to_status: str='FAILURE', error_field: str | None=None, error_message: str="I…` — Stoppe le traitement d'un item : révoque la tâche Celery (SIGTERM) et le remet dans un état
  - `is_task_dead(task_id: str) -> bool` — True si la tâche Celery est dans un état terminal (finie/échouée/révoquée). NE classe PAS PENDING
  - `reconcile_if_stuck(instance, *, status_field: str='status', task_field: str='task_id', running_value: str='RUNNING', to_status: str='FAILURE', error_field: str…` — Si l'item est RUNNING mais que sa tâche Celery est dans un état TERMINAL
  - `collect_worker_snapshot(timeout: float=2.0)` — Photo de la flotte Celery en UNE interrogation :
  - `task_owner(task_id: str) -> str | None` — Nom du worker qui exécute la tâche (ex. ``'gpu@fbro-20-026'``), ou None si inconnu.
  - `is_task_orphaned(task_id: str, snapshot) -> bool` — True SEULEMENT si l'on a une PREUVE POSITIVE que la tâche est morte : elle a démarré
  - `is_task_lost(task_id: str, snapshot) -> bool` — True SEULEMENT si la tâche n'est PLUS NULLE PART : état Celery `PENDING`, aucun message
  - `reconcile_orphaned_running(instances, *, snapshot=None, status_field: str='status', task_field: str='task_id', running_value: str='RUNNING', to_status: str='FA…` — Réconcilie une liste d'items RUNNING dont la tâche Celery est TERMINÉE (is_task_dead)
  - `reconcile_queue_of(work_model, user) -> None` — La réconciliation des éléments RUNNING orphelins de la file de `user` — ce que la page
  - `run_child(cmd, *, cwd=None, env=None, timeout=None, heartbeat=None, poll_s: float=CHILD_POLL_S)` — Lance un SOUS-PROCESSUS de calcul (moteur vendorisé : MuseTalk, CodeFormer) que l'arrêt de
  - `is_task_on_dead_process(task_id: str, hostname: str, born: str='') -> bool` — PREUVE POSITIVE de mort (2026-09-24) : la tâche a démarré (`STARTED`) sur le worker
  - `work_models()` — Les modèles qu'un worker Celery peut traiter : ceux des apps WAMA qui portent la paire
  - `reconcile_dead_worker_tasks(hostname: str, *, error_message: str="Traitement interrompu : le worker s'est arrêté. Relancer l'élément.") -> list` — Bascule en échec RELANÇABLE chaque élément RUNNING dont la tâche a démarré sur le worker
  - `refuse_crash_redelivery(task, instance, *, status_field: str='status', task_field: str='task_id', to_status: str='FAILURE', error_field: str | None=None, error…` — Garde ANTI-BOUCLE-DE-CRASH pour les tâches lourdes (GPU) — à appeler EN TÊTE

### Gouverneur de ressources

Arbitre la VRAM entre process : réservation, résidence, attente, libération ; priorités de file ; places CPU, bornées par la mémoire vive. Il choisit la PRÉCISION de chargement parmi celles qu'un moteur déclare (`chosen_precision`, 2026-11-05), juge sur ce que la carte peut libérer (`card_ceiling_gb`) et compte un modèle résident là où il est SERVI (`served_resident_gb`) ; il ne choisit ni le modèle (`model_selector`) ni le déchargement (`memory_manager`). Une ligne de réservation ou de tâche dont le process écrivain est MORT (même espace de pid) sort sans attendre son TTL (29/09 : 4 lignes sur 8 après une relance, ~24 Go fantômes retranchés du tirage). Une ligne « tâche en cours » vaut pour UN process GPU de la card depuis le 2026-10-14 ; `resident_here_gb` dit ce que CE process tient déjà d'un modèle (un rechargement idempotent n'est pas un besoin). Le libre d'une décision se lit à la CARTE (`card_free_gb`, 2026-11-04) : sous WSL2 `mem_get_info` ne voit que son process. Vider le cache de l'allocateur CUDA d'un process est UN geste, `release_cached_vram` (2026-12-16 : le squelette l'appelle à l'issue d'une tâche en échec ou arrêtée à sa durée max ; la libération après déchargement, le bouton « Clear GPU » et le nettoyeur du model manager y passent). PLACES CPU depuis le 2026-12-20 (`cpu_place`, décision de Fabien) : un calcul qui déclare `cost={'cpu_bound': True}` prend une place partagée (Redis) avant de tourner et attend sans place libre — par la porte des fonctions du catalogue (`function_process.run_pure_function`) ; places = `WAMA_CPU_PLACES`, sinon les cœurs moins `CPU_RESERVED_CORES`. Une place est un champ numéroté pris par `HSETNX` (deux candidats ne prennent jamais la même) ; un détenteur au pid mort la rend sans attendre le TTL (`_dead_in_space`, la règle du registre VRAM). Mémoire vive haute (`ram_is_high`, 2026-12-25) : un seul calcul à la fois, jamais zéro

- **Domicile** : `wama/common/services/resource_governor.py` · **doc** : [docs/construction/suivi/journal/2026-07.md §0](../construction/suivi/journal/2026-07.md)
- **Module** : Gouvernance des ressources WAMA (GPU / CPU / RAM) — POINT D'ENTRÉE UNIQUE.
- **API publique** (80) :
  - `configure_cuda_process() -> bool` — Plafonne l'allocateur CUDA de CE process à `ALLOCATOR_CAP_FRACTION` de la
  - `configure_cuda_process_when_torch_loads() -> None` — Le plafond CUDA du processus, posé au PREMIER IMPORT de torch plutôt qu'au démarrage
  - `capped_child_env(env: dict | None=None) -> dict` — L'environnement d'un SOUS-PROCESSUS Python qui charge torch, avec le plafond CUDA du
  - `restore_cuda_cap() -> bool` — Rend au processus le plafond du GOUVERNEUR, après qu'un moteur l'a changé (2026-12-22).
  - `process_cap_bytes() -> int | None` — La même fraction de la carte, en OCTETS, pour les allocateurs qui ne sont pas celui de PyTorch
  - `card_name() -> str` — Le NOM de la carte (« NVIDIA GeForce RTX 4090 »), '' sans GPU — lu par la même mesure que sa
  - `total_vram_gb() -> float` — VRAM physique de la carte, 0.0 si pas de GPU — la SEULE mesure de WAMA (2026-10-10).
  - `owner_pid(owner: str) -> int | None` — Pid porté par une clé d'owner (`<module>.<Classe>:<pid>#…`, `composer.audiocpp:<pid>`),
  - `reserve_vram(owner: str, gb: float, *, allocated: bool | str=False, expires_in_s: float | None=None) -> bool` — Déclare que `owner` détient `gb` de VRAM. Écrase la ligne existante du même
  - `release_reservation(owner: str) -> bool` — Libère la RÉSERVATION de `owner` dans le registre Redis. Sans effet s'il n'en avait pas.
  - `vram_reservation(owner: str, gb: float)` — Réserve `gb` pour la DURÉE d'un bloc, puis libère — y compris si le bloc lève.
  - `cpu_places() -> int` — Le nombre de calculs CPU admis en même temps : `WAMA_CPU_PLACES`, sinon les cœurs du
  - `ram_ceiling_percent() -> float` — La part de mémoire vive occupée au-delà de laquelle un seul calcul tourne à la fois :
  - `ram_is_high() -> bool` — La mémoire vive de la machine où tourne ce processus (sous WSL, la VM : c'est elle qui le borne)
  - `cpu_holders() -> dict[str, float]` — Les places TENUES : `{détenteur: instant d'admission}`, les lignes mortes retirées.
  - `cpu_place(label: str, on_wait=None)` — Tient une place CPU le temps d'un bloc — attend qu'une se libère, la rend même si le bloc
  - `reservations(exclude: str | None=None) -> dict[str, float]` — Réservations VIVANTES (Go par owner). Les lignes plus vieilles que
  - `reserved_gb(exclude: str | None=None) -> float` — Total BRUT réservé, tous détenteurs et process confondus (sauf `exclude`).
  - `line_age_s(owner: str) -> float | None` — Secondes depuis le PREMIER dépôt de la ligne de `owner` (`_LOADED_KEY` : son chargement,
  - `resident_models() -> dict[str, float]` — Modèles actuellement RÉSIDENTS en VRAM — `AIModel.model_key` → Go — tous process
  - `model_keys_of(owner: str) -> list[str]` — Clés catalogue du modèle porté par une clé d'owner — [] s'il n'en porte pas, ou si le
  - `model_key_of(owner: str) -> str | None` — Première clé de `model_keys_of` — pour un appelant qui n'en attend qu'une.
  - `resident_here_gb(model_key: str) -> float` — Go que CE process tient déjà pour `model_key` (ses backends résidents) — 0.0 sinon.
  - `ollama_host_owner(name: str) -> str` — Clé d'owner de la résidence du modèle Ollama `name` — UNE ligne par modèle résident.
  - `tenant_pid(name: str) -> int | None` — Pid du process qui sert le tenant `name` (`_TENANTS_KEY`), None s'il ne s'est pas déclaré.
  - `served_resident_gb(model_key: str, served_by: str='') -> float` — Go déjà résidents pour `model_key` DANS LE PROCESS QUI LE SERVIRA — 0.0 sinon.
  - `unseen_reserved_gb(probe: str='card', exclude: str | None=None, *, card_used_gb=None) -> float` — VRAM réservée que la SONDE `probe` ne voit pas encore — la seule part à lui retrancher.
  - `mark_used(owner: str) -> bool` — Horodate le dernier USAGE de `owner` (appelé à chaque `process()` d'un backend).
  - `record_measured_vram(owner: str, gb: float) -> bool` — Consigne une empreinte MESURÉE au chargement de `owner` — jamais une valeur déclarée.
  - `measured_vram() -> dict[str, tuple[float, float]]` — Mesures en attente de persistance : owner → (Go, horodatage). Lignes illisibles ignorées.
  - `forget_measured_vram(rendues: dict) -> int` — Oublie les mesures RENDUES au catalogue — `rendues` : owner → horodatage lu.
  - `seen_models() -> dict[str, float]` — Usages en attente d'être rendus au catalogue : owner → horodatage. Lignes illisibles ignorées.
  - `forget_seen(rendered: dict) -> int` — Oublie les usages RENDUS au catalogue (`owner → horodatage lu`) ; un usage plus récent, noté
  - `idle_models(idle_threshold_s: int=300) -> list[dict]` — Modèles RÉSIDENTS inactifs depuis plus de `idle_threshold_s`, tous process confondus.
  - `card_free_gb() -> float | None` — VRAM libre de la CARTE (nvidia-smi), tous occupants confondus : les process de WAMA, ses
  - `card_used_gb() -> float | None` — Mémoire OCCUPÉE de la carte (nvidia-smi), tous occupants confondus ; None si elle ne se lit
  - `card_ceiling_gb() -> float | None` — Ce que la carte peut libérer AU MIEUX : son libre, plus ce que les détenteurs du registre y
  - `effective_free_gb(exclude: str | None=None) -> float` — VRAM réellement disponible = ce que la CARTE a de libre, MOINS ce que des process ont
  - `gpu_safe_mode() -> bool` — Vrai si le mode dépannage GPU est actif (settings/env `WAMA_GPU_SAFE_MODE`).
  - `pipeline_keep_alive() -> str | None` — `keep_alive` à passer aux appels Ollama de la pipeline de prompts : '0' en mode
  - `wait_for_free_vram(needed_gb: float, *, timeout_s: float=180.0, poll_s: float=5.0, exclude: str | None=None, console=None) -> tuple[bool, float]` — Attend que `effective_free_gb()` atteigne `needed_gb`, puis rend (True, mesure).
  - `tenant_id() -> str` — Identité d'un TENANT = un process (le worker gpu, le service TTS, gunicorn…). Les clés
  - `tenant_of_owner(owner: str) -> str | None` — Tenant (pid) d'une clé d'owner du contrat, None pour une ligne sans process (Ollama hôte).
  - `fits_alone(needed_gb: float) -> bool | None` — `needed_gb` tiendrait-il sur la carte vidée de WAMA (`card_ceiling_gb`) ? None sans GPU (on
  - `class PrecisionChoice` — La précision de chargement retenue par le gouverneur (`chosen_precision`).
  - `chosen_precision(model_key: str, backend=None, *, fits_now: bool=False)` — La précision dans laquelle `model_key` se chargera — décidée ICI, pas par le moteur
  - `task_started(app_id: str, item_id, needed_gb: float=0.0, *, max_s: float | None=None, process: str='') -> str` — Déclare une tâche GPU EN COURS ; rend son jeton. Posé par le squelette commun autour de
  - `task_finished(token: str) -> None`
  - `task_extend(token: str, seconds: float) -> bool` — Prolonge de `seconds` la ligne « tâche en cours » de `token` : un modèle s'est chargé
  - `release_cached_vram() -> bool` — Rend à la carte ce que l'allocateur CUDA de CE process garde en cache sans s'en servir —
  - `running_tasks() -> list[dict]` — Tâches GPU en cours, tous process confondus — lignes expirées purgées, ET lignes dont le
  - `mark_busy(tenant: str | None=None) -> bool` — Un tenant se déclare OCCUPÉ (le service TTS quand son verrou de synthèse est pris).
  - `clear_busy(tenant: str | None=None) -> None`
  - `busy_tenants(window_s: float=BUSY_WINDOW_S) -> set[str]` — Tenants occupés : déclarés depuis moins de `window_s`, ou dont un résident a SERVI depuis
  - `gpu_is_busy(window_s: float=BUSY_WINDOW_S, *, exclude_tenant: str | None=None) -> bool` — Une tâche tourne, ou un tenant sert — hors `exclude_tenant` (le requérant lui-même).
  - `grant_release(app_id: str, item_id, user_id=None) -> bool` — L'utilisateur ACCEPTE que toute la carte soit libérée pour CET item (bouton de la card en
  - `revoke_grant(app_id: str, item_id) -> None`
  - `release_granted(app_id: str, item_id) -> dict | None` — L'accord vivant pour cet item (`{'ts', 'user'}`), ou None. C'est le squelette — qui connaît
  - `request_release(needed_gb: float, requester: str, reason: str='', *, models=None) -> str | None` — Écrit une DEMANDE : « libérez ce que vous tenez, il me faut `needed_gb` ». Rend son id.
  - `pending_release_requests() -> dict[str, dict]` — Demandes vivantes (id → ligne) ; les périmées sont purgées avec leurs acquittements.
  - `acknowledge_release(request_id: str, tenant: str, *, freed: int=0, busy: bool=False) -> bool` — Un tenant dit ce qu'il a fait pour cette demande : `freed` instances déchargées, ou
  - `release_acks(request_id: str) -> dict`
  - `close_release_request(request_id: str) -> None` — Le requérant a ce qu'il voulait (ou renonce) : la demande disparaît, et les tenants qui
  - `release_ollama_host() -> int` — Décharge les modèles de l'Ollama HÔTE que le registre tient résidents (`keep_alive: 0`,
  - `obtain_vram(needed_gb: float, requester: str, *, reason: str='', timeout_s: float=120.0, poll_s: float=2.0, console=None, stop_once_answered: bool=False) -> tu…` — Demande la libération, puis ATTEND que la SONDE rende `needed_gb` (bornée : le pilote
  - `release_in_progress() -> bool` — Une libération est en cours (au moins une demande vivante). L'assistant le lit pour rester
  - `unload_resident(model_key: str, *, timeout_s: float=15.0, poll_s: float=0.5) -> tuple[bool, str]` — Décharge un modèle RÉSIDENT, où qu'il vive → `(déchargé, ce qu'il faut dire à l'utilisateur)`.
  - `holders_summary(limit: int=4) -> str` — Une phrase pour l'utilisateur : QUI tient QUOI — modèles résidents (Go) et tâches en cours.
  - `other_holders() -> dict[str, float]` — Ce qui tient de la VRAM SANS être un modèle du catalogue — nom lisible → Go : un
  - `class TaskTimeRule` — La règle de la durée max d'une étape, lue une fois par lancement (`task_time_rule`).
  - `task_time_rule(rules=None) -> TaskTimeRule` — La règle EN VIGUEUR, telle que la page « Seuils et limites » la pose (sinon les réglages
  - `class Tenant` — Ce qu'un process qui tient de la VRAM DÉCLARE au gouverneur : son nom, comment savoir
  - `serve_release_requests(tenant: Tenant) -> int` — UN passage : sert les demandes que ce tenant n'a pas encore servies, restaure après
  - `start_release_listener(tenant: Tenant, poll_s: float=RELEASE_POLL_S) -> bool` — Lance, une fois par process, le thread démon qui sert les demandes de libération pour
  - `contract_tenant(name: str, *, restore=None, is_busy=None) -> Tenant` — Le tenant par défaut d'un process qui héberge des modèles : décharge par
  - `tier_for(app_label: str) -> str` — Palier déclaré d'une app (nom lisible).
  - `requester_tier(account) -> str` — Le palier qu'impose le DEMANDEUR, quelle que soit l'app — '' quand c'est l'app qui décide.
  - `celery_priority_for(app_label: str, account=None) -> int` — Valeur `priority` à passer à Celery pour cette app, dans la convention du
  - `requester_options(item) -> dict` — Les options d'ENVOI de la tâche d'une card : `{'priority': …}` quand son compte impose un
  - `task_routes() -> dict` — Complète les routes Celery avec la priorité de chaque app.

### Hôte Blender (extensions exécutées sans écran)

Lance un script dans le Blender que WAMA installe pour lui (librairie `blender`, archive officielle à son empreinte), jamais dans celui d'une personne. Une EXTENSION est une librairie vendorisée qui requiert cet hôte : elle est extraite de son clone, au commit posé, dans un dossier de réglages JETABLE, donc deux passages ne partagent rien. Le script reçoit un JSON et rend un JSON ; un échec rend la fin de ce que Blender a dit. 1ᵉʳ consommateur : `mpfb_backend`, les personnages 3D (2026-12-26)

- **Domicile** : `wama/common/utils/blender_host.py` · **doc** : [docs/construction/suivi/ROADMAP.md §17ter](../construction/suivi/ROADMAP.md)
- **Module** : Le Blender de WAMA — l'HÔTE qui exécute un script et ses extensions, sans écran.
- **API publique** (6) :
  - `class BlenderError(RuntimeError)` — Le passage a échoué ; le message porte la fin de ce que Blender a dit.
  - `extension_folder(engine: str) -> Path` — Le dossier de l'extension que porte la librairie vendorisée `engine` : celui, sous son
  - `extension_id(folder: Path) -> str`
  - `unpack_extension(source: Path, target: Path) -> None` — Pose l'extension `source` (un dossier de son clone) dans `target`, telle que son commit la porte.
  - `class BlenderSession` — Un passage : le dossier jetable, les extensions extraites, puis `run`.
  - `blender_session(extensions=())` — Un passage dans le Blender de WAMA, ses réglages effacés à la sortie. `extensions` : les

### Import « Envoyer vers » (registre + dérivation jumelles)

Le registre `IMPORTERS` EST le dispatch ET la source du résolveur SERVEUR « Envoyer vers » (`common/services/send_to.py` — cards ET arbre de fichiers depuis le 2026-09-14, qui calculait avant ses destinations chez le client ; une seule liste — plus d'app offerte-puis-refusée) ; une JUMELLE de bac à sable n'y écrit jamais sa ligne : son importeur est DÉRIVÉ de sa source (`importer_for`, via `generated_from` + paramètre `app_label` — re-ciblé sur SES tables, jamais celles de la source), et la CONSOLIDATION en lots de l'import groupé suit la même voie (2026-08-30/31, constats Fabien : jumelle absente du menu, puis cards unitaires). ⏳ avatarizer/composer sans importeur : leur fichier est une RÉFÉRENCE — attend le contrat d'import PAR RÔLE (CARD_DESIGN §11.8)

- **Domicile** : `wama/filemanager/views.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §S2bis](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : FileManager views - API for file browsing and management.
- **API publique** (47) :
  - `get_user(request)` — Get current user or anonymous user.
  - `local_folder_allowed(user) -> bool` — Connecter un dossier LOCAL du serveur — en parcourir l'arbre, en lire les fichiers — est
  - `user_temp_path(user, rel_path: str)` — Le chemin ABSOLU et RÉSOLU d'un chemin relatif à `MEDIA_ROOT` qui doit vivre dans le dossier
  - `get_user_media_root(user)` — Get the media root path for a specific user.
  - `build_file_tree(user)` — Build a file tree structure for jstree with three collapsible sections, each shown by its own
  - `build_folder_node(config, media_root, user_id)` — Build a folder node with its children.
  - `scan_folder_files(folder_path, relative_path, user_id)` — Scan a folder for files and subfolders, returning jstree nodes recursively.
  - `resolve_mount_path(rel_path, user)` — Resolve a virtual 'mounts/<id>[/subpath]' to an absolute Path.
  - `scan_mount_folder(abs_folder, virtual_prefix)` — Scan a mounted folder and return jstree nodes with virtual paths.
  - `api_children(request)` — Lazy-load children of a specific folder node (called by jstree when expanding).
  - `api_search(request)` — La recherche du volet dans ce qu'il n'a pas encore lu : la brique commune, celle de l'assistant
  - `api_tree(request)` — Get file tree for jstree.
  - `api_fetch_url(request)` — Une ADRESSE déposée dans le sas (Temp), sans créer de card — téléchargée HORS de la requête,
  - `api_upload(request)` — Upload file(s) to user's temp folder, preserving folder structure if provided.
  - `sanitize_relative_path(path)` — Sanitize a relative path to prevent directory traversal attacks.
  - `api_delete(request)` — Delete a file.
  - `api_delete_all(request)` — Delete all files in a folder and its subfolders.
  - `api_rename(request)` — Rename a file.
  - `api_move(request)` — Move a file or folder to a different location (only within temp folder).
  - `api_mkdir(request)` — Create a new subfolder in the user's temp directory.
  - `api_download(request, path)` — Download a file.
  - `api_info(request)` — Get file information.
  - `api_preview(request)` — Get file preview URL or thumbnail.
  - `is_path_allowed(path, user)` — Check if a path is allowed for the given user.
  - `api_import_to_app(request)` — Import one or more files from FileManager to an app's input folder.
  - `import_to_describer(source_path, user, app_label='describer')` — Import a file to Describer app.
  - `import_to_enhancer(source_path, user, app_label='enhancer')` — Import a file to Enhancer app (image, video, or audio).
  - `import_to_imager(source_path, user, app_label='imager')` — Import a file to Imager app.
  - `import_to_anonymizer(source_path, user, app_label='anonymizer')` — Import a file to Anonymizer app. `app_label` re-cible une jumelle (importer_for).
  - `import_to_synthesizer(source_path, user, app_label='synthesizer')` — Import a text file to Synthesizer app. `app_label` re-cible une jumelle (importer_for).
  - `import_to_reader(source_path, user, app_label='reader')` — Import a document/image file to Reader (OCR) app. `app_label` re-cible une jumelle.
  - `import_to_converter(source_path, user, app_label='converter')` — Import a file to the Converter queue.
  - `import_to_transcriber(source_path, user, app_label='transcriber')` — Import a file to Transcriber app. `app_label` re-cible une jumelle (importer_for).
  - `import_to_face_analyzer(source_path, user, app_label='face_analyzer')` — Import a video file to Face Analyzer app. `app_label` re-cible une jumelle.
  - `import_to_cam_analyzer(source_path, user, app_label='cam_analyzer')` — Import a video file to Cam Analyzer app (copies to input folder).
  - `importer_for(target_app)` — L'importeur d'une app — ou celui DÉRIVÉ de sa source pour une jumelle de bac à sable.
  - `receivable_apps(user=None)` — Les apps que le gestionnaire de fichiers sait REMPLIR, dans l'ordre alphabétique.
  - `api_validate_path(request)` — Validate and resolve a user-provided path (Windows/UNC/Linux).
  - `api_mounts(request)` — GET: list user's mounted folders. POST: add a new mount.
  - `api_mount_login_flow(request)` — Démarre la connexion à un nuage PAR LE NAVIGATEUR (Nextcloud Login Flow v2) et rend la
  - `api_mount_oauth(request)` — Démarre la connexion à un stockage OAuth (Google Drive, OneDrive) : rend la page du
  - `storage_granted(request, key, token, name)` — L'accès à un stockage est accordé : `(corps, statut)` du dossier monté puis enregistré
  - `api_mount_login_flow_poll(request, flow_id)` — Interroge une connexion par le navigateur : `pending` tant que l'accès n'est pas accordé ;
  - `remount_shares() -> dict` — Remonte les dossiers connectés au démarrage : partages réseau INVITÉS (CIFS) et dossiers
  - `api_mount_delete(request, pk)` — Remove a mounted folder.
  - `api_mount_place_outputs(request, pk)` — Déposer ou non les sorties des cards AUPRÈS des fichiers de ce dossier connecté (2026-12-02,
  - `api_mount_serve(request, pk, path)` — Serve a file from a mounted folder inline (for preview).

### Lignes d'exécution des process

UNE ligne par (élément, nœud du pipeline, clé d'instance) : état du process sur les six états communs, photo des réglages surveillés, modèle EMPLOYÉ (lisible pendant un « auto »), sortie, durée. Dit ce qui est périmé (`stale_nodes` : réglage surveillé changé, puis cascade) et déduit l'état d'une card de ses process (`aggregate`). L'élément reste la vérité lue par l'interface tant qu'il porte `status` ; l'arrêt et la réconciliation referment les lignes ouvertes. Le lancement y écrit son PLAN (`plan` : ses process `PENDING`, avec sa tâche) ; l'ETA d'un process (`step_eta_seconds`, règle des passes du cam_analyzer) et celle d'une card, la somme de ce que joue son lancement (`launch_eta`, 2026-10-05). 2026-10-27 : une sortie PERDUE (fichier désigné, absent du disque, `output_lost`) ne périme pas son aval — seule une empreinte DIFFÉRENTE périme — : elle se dit (bande des process, résultats du studio) et se rejoue. 2026-10-28 : une ligne dont l'élément a disparu sans passer par son retrait (cascade, témoins du nocturne, jumelle retirée) se balaie chaque nuit (`forget_orphans`)

- **Domicile** : `wama/common/services/process_runs.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Lignes d'exécution des process — la pièce du MOTEUR COMMUN de pipeline qui dit « tel process, pour telle card, dans tel état ». Doc : `WAMA_APP_GENERATION_ROUTE.md §10.6` points 4.1 à 4.5 (marche P3).
- **API publique** (34) :
  - `address(item) -> dict` — Adresse d'un élément : `{app, object_type, object_id}` — dérivée de l'élément SEUL, pour
  - `lines(item)` — Les lignes d'exécution d'un élément (une requête, ordonnée par nœud).
  - `lines_by_item(items) -> dict` — `{pk (texte): [lignes]}` des éléments d'UN même modèle — UNE requête pour toute une page
  - `stale_ids(model, object_ids) -> set` — Les éléments (pk en texte, parmi `object_ids`) dont une ligne de process est PÉRIMÉE —
  - `line(item, node_id: str=MAIN_NODE, instance_key: str='')` — La ligne d'un nœud, ou None s'il n'a jamais été lancé.
  - `snapshot(settings, watched) -> dict` — Photo des réglages SURVEILLÉS : `{clé: valeur}` pour chaque clé de `watched`, lue d'un
  - `settle_setting(item, nodes, name: str, value) -> int` — Un réglage qu'un process AVAL écrit depuis le résultat de ses amonts (les paroles écoutées
  - `plan(item, steps, *, task_id: str='') -> int` — Le lancement ANNONCE les process qu'il va jouer : leurs lignes passent `PENDING` — « son
  - `rendered_before(row, task_id: str='') -> bool` — La photo de réglages de `row` est-elle celle d'un RENDU (un succès, ou un succès devenu
  - `start(item, node_id: str=MAIN_NODE, *, process_key: str='', kind: str='app', version: str='', instance_key: str='', settings_snapshot: dict | None=None, model_…` — Le process PART : la ligne passe `RUNNING`, sa photo de réglages est prise, l'erreur et
  - `await_resources(item, node_id: str=MAIN_NODE, *, process_key: str='', instance_key: str='', task_id: str='')` — Le tour du process est venu, la VRAM libre ne suffit pas : la ligne le dit, sans effacer
  - `succeed(item, node_id: str=MAIN_NODE, *, instance_key: str='', output_ref: str='', output_summary: dict | None=None, model_key: str | None=None, process_key: s…` — Le process a RENDU son résultat : `SUCCESS`, durée mesurée depuis `start`.
  - `output_lost(row) -> bool` — La ligne désigne une sortie FICHIER (`output_ref`, relatif à `MEDIA_ROOT`) que le disque ne
  - `found_summary(output_type: str, output_ref: str)` — `{FOUND_KEY: {libellé: objets}, FOUND_CONF_KEY: {libellé: {cran: objets}}}` d'une sortie
  - `found_by_label(output_type: str, output_ref: str)` — `{libellé: nombre d'objets}` d'une sortie de détections (`found_summary`), ou None.
  - `typed_output(output_type: str, output_ref: str)` — Le DOCUMENT d'une sortie d'un type déclaré (`TYPED_OUTPUTS`), relative à `MEDIA_ROOT` — None
  - `output_property(output_type: str, output_ref: str, prop: str)` — La propriété `prop` de la sortie `output_ref` (relative à `MEDIA_ROOT`) d'un type déclaré —
  - `found_rows(summary, thresholds=None) -> list` — Ce que la bande d'une card écrit de `summary[FOUND_KEY]` : `[{label, count}]`, les plus
  - `annotate(item, node_id: str=MAIN_NODE, *, instance_key: str='', **values)` — Ajoute `values` à ce que la ligne retient de sa sortie (`output_summary`), sans toucher à
  - `fail(item, node_id: str=MAIN_NODE, message: str='', *, instance_key: str='', process_key: str='')` — Le process a ÉCHOUÉ — le message est gardé sur la ligne ; la sortie précédente, elle,
  - `close_open(item, to_status: str=JOB_FAILURE, message: str='') -> int` — Referme les lignes OUVERTES d'un élément qu'on arrête ou qu'on réconcilie : une tâche
  - `forget(item) -> int` — Retire les lignes d'un élément qu'on SUPPRIME (une ligne sans élément ne se lit plus
  - `forget_orphans(*, dry_run: bool=False, chunk: int=5000) -> dict` — Retire les lignes dont l'ÉLÉMENT n'existe plus (2026-10-28 : 1 366 mesurées ; Fabien : « si
  - `safely(writer, *args, **kwargs)` — Appelle un écrivain de ce module SANS jamais lever : le cycle de vie d'un traitement ne
  - `row_eta_seconds(size, last_duration, last_size, learned_seconds)` — Durée estimée d'un process : sa DERNIÈRE durée sur cet élément (le meilleur prédicteur
  - `last_duration(row, work_only: bool=False) -> tuple` — `(durée, taille)` de la dernière exécution connue d'une ligne : sa durée mesurée, sinon
  - `process_eta(spec, item)` — L'ETA DÉCLARÉE d'un process pour cet élément (`ProcessSpec.eta`) : `(clé, taille, unité,
  - `step_eta_seconds(spec, item, row, model_loaded=None, measured_only: bool=False) -> float | None` — Durée estimée d'UN process de la card : la règle de `row_eta_seconds` (sa dernière durée
  - `step_load_seconds(spec, item) -> float | None` — Ce que dure, APPRIS, un chargement du modèle d'un process (`eta_estimator.switch_seconds`,
  - `launch_steps(pipeline, item, rows) -> list` — Les process que joue le lancement EN COURS d'une card, dans l'ordre : ceux que `plan` a
  - `launch_eta(item) -> float | None` — Durée TOTALE estimée du lancement d'une card à process : la somme de ses process — ceux
  - `stale_nodes(states: dict, depends_on: dict, snapshots: dict | None=None, current: dict | None=None, kept: dict | None=None) -> set` — Nœuds à passer `STALE`, parmi ceux qui sont en `SUCCESS`.
  - `mark_stale(item, node_ids) -> int` — Passe `STALE` les lignes `SUCCESS` des nœuds donnés. Rend le nombre de lignes changées.
  - `aggregate(processes) -> str` — État d'une CARD déduit de ses process — la règle du point 4.4, validée telle quelle le

### Modèle installé par la route au moment du besoin

DEPUIS LE 2026-10-16 (décision de Fabien : « la dérive arrive si l'installation n'est pas complète ; prévenir l'utilisateur ; la tâche attendra ») : un modèle du catalogue ABSENT qu'une tâche demande est installé PAR LA ROUTE (`ensure_installed` → `request_install` : garde d'espace, journal, jeton), l'utilisateur est prévenu, la tâche rend son worker et revient (`ServiceNotReady`) ; refus ou échec = la tâche échoue en le disant, une installation échouée n'est pas relancée en boucle. Appelée par le squelette (modèle de la card), par toute glu qui charge un modèle (`ctx.ensure_model`, 2026-10-18 : imager, reader, describer, synthesizer, avatarizer, anonymizer, diarisation et alignement du transcriber, glu générée ; 2026-10-19 : process secondaires du composer, partition extraite et partition complète — dont le modèle se CHOISIT sur la card), par le studio et le cam_analyzer (re-livraison Celery, `redeliver_later`) ; `install_and_wait` pour une commande (le banc). Un adaptateur amène sa dorsale (2026-10-19) ; un modèle amène les modèles FACULTATIFS que le contrat de son backend déclare (`OPTIONAL_MODELS`, 2026-11-10 : le classifieur d'orientation de tout OCR — une jumelle générée le reçoit sans glu), un refus dit sans arrêter la tâche. L'annonce d'origine (`warn_if_weights_missing`) reste pour la seule ligne que la route ne sait pas installer — sauf un Ollama RETIRÉ, qui ne revient que par sa proposition (`model_installer.returns_by_proposal`, 2026-12-13) : la tâche échoue alors en disant le refus de la route, au lieu d'annoncer un téléchargement qui n'a pas lieu. — Historique : un modèle jamais utilisé télécharge ses poids À LA PREMIÈRE EXÉCUTION (37 appels `from_pretrained`/`snapshot_download` dans les backends) — et RIEN ne le disait : ni le squelette, ni les backends, ni la card. Mesuré le 2026-09-08, 4 modèles catalogués sont dans ce cas (mochi-1-preview, qwen-image-edit, flux2-klein-4b, musicgen-melody) : les lancer donnait une tâche figée, sans un mot, le temps de récupérer des dizaines de Go. *Une attente qu'on n'explique pas se lit comme une panne.* La brique ANNONCE et rien d'autre — elle ne télécharge pas (c'est le backend, au chargement), ne bloque pas, ne décide pas ; best-effort intégral. Adressée par la CLÉ DE CATALOGUE, la même qui résout le backend : l'annonce et l'exécution parlent du même modèle. Le squelette la déclare par `model_key` (OPTIONNEL, comme `vram_needed`). ⚠ Elle ne parle QUE si `is_downloaded=False`, et n'annonce la taille que si `disk_gb` la connaît : un avertissement permanent n'avertit plus de rien (celui de l'imager vidéo, en dur et à chaque lancement avec un volume inventé, a été retiré ce jour-là)

- **Domicile** : `wama/common/utils/model_readiness.py` · **doc** : [docs/construction/suivi/PROJECT_STATUS.md](../construction/suivi/PROJECT_STATUS.md)
- **Module** : Un modèle s'INSTALLE par la route avant de servir — et l'utilisateur le sait.
- **API publique** (5) :
  - `warn_if_weights_missing(model_key: str, console=None) -> bool` — Prévient (console) si les poids de `model_key` sont ABSENTS. Rend True si prévenu.
  - `class ModelInstallRefused(RuntimeError)` — La route n'a pas installé le modèle (refus ou échec) : la tâche échoue en le DISANT.
  - `contract_optional_models(model_key: str) -> tuple` — Les modèles FACULTATIFS que le contrat du backend de `model_key` emploie à côté de lui
  - `ensure_installed(model_key: str, *, user=None, console=None, redelivered: bool=False, via: str='task') -> bool` — Pour une TÂCHE : rend True quand le modèle est prêt à servir (ou que rien ne le concerne).
  - `install_and_wait(model_key: str, *, user=None, console=None, via: str='command', poll_s: float=5, timeout_s: float=None) -> bool` — Le même geste pour un appelant SYNCHRONE (une commande, jamais un worker) : installe par la

### Moniteur système

Mesure unifiée CPU/RAM/GPU/disque (WSL + hôte Windows) — barre de ressources, model manager

- **Domicile** : `wama/common/services/system_monitor.py`
- **Module** : System Monitor - Centralized system resource monitoring service.
- **API publique** (1) :
  - `class SystemMonitor` — Centralized system resource monitor.

### Mémoire d'une page

Une lecture répétée à l'identique pendant une requête GET n'est faite qu'une fois : `@memo_per_page` sur le LECTEUR, à son domicile, aucun appelant ne change ; `file_exists` pour un fichier vu. Ouverte et fermée avec la requête (`RequestMemoMiddleware`), jamais par une écriture ni une tâche : rien à invalider. Ce n'est PAS un cache (2026-12-25, une file repose les mêmes questions card par card)

- **Domicile** : `wama/common/utils/request_memo.py` · **doc** : [docs/construction/ui/WAMA_VOLETS.md](../construction/ui/WAMA_VOLETS.md)
- **Module** : Mémoire d'UNE PAGE : une lecture répétée à l'identique pendant une requête GET n'est faite qu'une fois.
- **API publique** (3) :
  - `page_memo()` — Ouvre la mémoire d'une page ; une page dans la page garde la première.
  - `memo_per_page(read)` — La réponse de `read`, gardée le temps de la page pour les mêmes arguments. Une exception ne se
  - `file_exists(path, check=os.path.exists) -> bool` — Le fichier `path` est-il sur le disque ? Une file le demande plusieurs fois par card (sa sortie, son

### Mémoire GPU

Choisit la stratégie de chargement (plein GPU, déchargement) sur la vue de SON process, garantit la VRAM avant un chargement, la reprend sur les autres modèles, et réessaie après libération sur erreur CUDA

- **Domicile** : `wama/model_manager/services/memory_manager.py` · **doc** : [docs/construction/suivi/journal/2026-07.md §0](../construction/suivi/journal/2026-07.md)
- **Module** : Memory Manager - GPU/RAM memory utilities for model management.
- **API publique** (14) :
  - `peaks_from_weights(weights: dict) -> dict` — Les DEUX pics d'un modèle, dérivés du poids par composant — `{}` si on ne sait pas.
  - `class MemoryStrategy(Enum)` — Memory loading strategies for AI models.
  - `preset_vram_gb(model_key: str) -> Optional[float]` — Empreinte VRAM d'exécution d'un modèle, depuis `MODEL_SIZE_PRESETS`.
  - `dtype_bytes(label: str)` — Octets par paramètre d'une précision — None si le nom est inconnu (on ne devine pas).
  - `peaks_for_precision(weights: dict, label: str) -> dict` — Les deux pics RECALCULÉS pour une précision de chargement — `{}` si on ne peut pas.
  - `reduced_peak_gb(weights: dict, precision, *, offload: bool, reduced_gb: Optional[float]=None) -> Optional[float]` — Le pic d'un modèle chargé dans une précision que son moteur DÉCLARE (`backends.base.
  - `backbone_row(row)` — La ligne de catalogue de la DORSALE d'un adaptateur, ou None si ce n'en est pas un.
  - `replacing_weights(row, backbone) -> Optional[dict]` — Le relevé de poids d'une VARIANTE qui REMPLACE des composants de sa dorsale — ou None.
  - `measured_vram_gb(row) -> Optional[float]` — La VRAM MESURÉE au chargement (`extra_info['vram_measured']['max_gb']`, rendue au catalogue
  - `model_footprint_gb(row, *, offload: bool=True, count_backbone: bool=True) -> tuple` — `(Go, provenance)` que ce modèle EXIGE — ou `(None, 'unknown')` si personne ne sait.
  - `fits_full_gpu(model_key: str, total_vram_gb: float, headroom_gb: float=4.0) -> Optional[bool]` — Ce modèle peut-il tenir ENTIÈREMENT sur la carte (donc tourner en FULL_GPU, sans offload) ?
  - `register_vram_unloader(name: str, fn) -> None` — Déclare un callable qui libère la VRAM d'une app (idempotent par `name`).
  - `unregister_vram_unloader(name: str) -> None`
  - `class MemoryManager` — Manages GPU and system memory for AI models.

### Pipeline déclaré d'une app (plusieurs process)

Une app DÉCLARE les process de sa card (`ProcessSpec` : amonts, réglages surveillés, degré, condition d'application) comme le cam_analyzer déclare ses passes ; le registre devient un manifeste `pipeline` à nœuds `function` (`register_app_pipeline`). Dit ce qu'un lancement JOUE (`steps_to_run` : ce qui n'est plus à jour et son aval ; une card à jour relancée rejoue tout ; `keep_upstreams` : le ▶ d'une étape reprend ses amonts périmés déjà rendus, et `upstream_question` dit quand le DEMANDER avant — un amont coûteux), ce qui est PÉRIMÉ (`refresh` : réglage changé, sortie d'amont remplacée, cascade) et l'état déduit de la card (`card_state`). L'exécution reste au squelette de tâche (`run_item_task(pipeline=…, processes=…)`), une ligne d'exécution par process. Une VUE lit dans une fenêtre (`preload` … `release`) : lignes lues une fois, réponses de `applies` retenues par (process, modèle) — un `applies` peut résoudre le backend du modèle (0,56 s l'appel, mesuré le 2026-10-05). 2026-10-21 : une ligne ne COMPTE que tant que l'élément demande son process (`still_counts` — un amont qui n'a plus lieu ne laisse plus son aval périmé à jamais) ; un aval LIT la sortie de son amont par un geste (`output_of`, `upstream_output` : le plus proche amont qui rend ce type) ; un process DÉTACHÉ de son aval (`split_from`) garde valables les lignes rendues avant le détachement ; ce que les process ont ÉCRIT (`produced_fields`), dont une copie repart sans. 2026-10-22 : une relance COMPLÈTE libère ce qui ne compte plus (`release_absent`) ; un process peut ne pas LIRE ses amonts (`upstream_switch`, `read_upstreams`). 2026-11-05 : ce qu'un process EXIGE du modèle de la card est une DONNÉE (`needs`, grammaire `show_if` sur la fiche du catalogue, `model_serves`), posée dans `WAMA_APP_PROCESSES` : l'écran cache les réglages d'un process que le modèle choisi ne sert pas. 2026-11-18 : une étape peut être IMPOSÉE par une autre étape activée qui la lit (`required_by_steps`, `imposing_step`) comme par le modèle (`required_by`) — sa case cochée, verrouillée, et la raison dite (`imposed_by`). Même jour : la FORME de la face d'une sortie qui n'est pas un média (un fichier de DONNÉES) se déclare aussi (`result_format` lu dans le fichier, `FILE_FORMATS` : `timed_words`, des mots horodatés en lignes datées — les paroles du composer disaient « Preview not available »)

- **Domicile** : `wama/common/services/process_pipeline.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Pipeline DÉCLARÉ d'une app — la pièce du moteur commun qui dit « cette card porte PLUSIEURS process, dans cet ordre, et voici lesquels sont à (re)jouer ». Doc : `WAMA_APP_GENERATION_ROUTE.md §10.6` points 3.2, 4.3 à 4.5 (marche P3, palier B) et décision n°11.
- **API publique** (26) :
  - `words_segments(words, gap: float=1.2, longest: int=14) -> list` — Des MOTS HORODATÉS (`[{word, start, end}]`, les paroles d'une chanson, un alignement) en
  - `segments_text(segments) -> str` — Des SEGMENTS de parole (`result_format='segments'` : `[{speaker, time_range, text}]`) en
  - `preload(items) -> None` — Lit en UNE requête les lignes d'exécution de tous ces éléments (même modèle) et les pose
  - `receives_cut(item, port: str) -> bool` — Un process du pipeline de cet élément reçoit-il l'entrée du port `port` telle que la card
  - `release(item) -> None` — Referme la fenêtre de `preload` sur cet élément : une instance gardée par l'appelant (un
  - `class ProcessSpec` — Un process d'un pipeline d'app — les champs de `pass_tracking.Pass` qui ne sont pas
  - `output_fingerprint(ref: str) -> str` — Empreinte de la sortie d'un process (chemin relatif à MEDIA_ROOT) : celle de la brique
  - `declared_stales(app: str) -> dict` — `{process: [réglages]}` — ce que chaque réglage du schéma de `app` déclare périmer
  - `declared_thresholds(app: str)` — `(réglage des seuils par classe, réglage du seuil commun, seuils mesurés)` que le schéma de
  - `item_thresholds(app: str, item)` — `(seuil commun, {classe: seuil})` de l'élément, d'après `declared_thresholds` : ses seuils
  - `declared_zone(app: str) -> dict` — `{axe: nom du réglage}` des plages d'une ZONE de l'image que le schéma de `app` DÉCLARE
  - `item_zone(app: str, item) -> dict` — La ZONE de l'élément telle que la surcouche la dessine (`WamaPreviewOverlay.drawZone`) :
  - `class AppPipeline` — Le pipeline déclaré d'une app : ses `ProcessSpec`, et ce qui s'en dérive.
  - `register_app_pipeline(app: str, specs, *, label: str, description: str='', source_ref: str='', model_of=None) -> AppPipeline` — Déclare le pipeline d'une app et l'inscrit comme source de manifeste `pipeline` sous la
  - `process_of_function(function_key: str)` — `(pipeline, ProcessSpec)` de l'ÉTAPE de card qu'est la fonction `function_key` — le process
  - `pipeline_of(item) -> AppPipeline | None` — Le pipeline de CETTE card : celui que son app déclare, ÉTENDU de ce que la card lui ajoute
  - `inapplicable_settings(item, rows=None, pipeline=None) -> tuple` — Les réglages SANS OBJET pour cette card (2026-11-17, Fabien : « une card de piste séparée
  - `unread_settings(item, pipeline=None) -> tuple` — Les réglages que RIEN ne lit sur cette card telle qu'elle est réglée : ceux que ne lisent
  - `employed_models(item, setting: str, pipeline=None) -> list` — Les modèles EMPLOYÉS sous le réglage `setting` (le sélecteur de modèle de la card) : ceux
  - `applied_settings(spec, item, pipeline, models=(), said=None) -> dict` — `{réglage: valeur}` de ce que l'étape `spec` a APPLIQUÉ là où la card laisse le choix au modèle
  - `employed_settings(item, pipeline=None) -> dict` — `{réglage: valeur}` que les étapes de `item` ont retenu avoir appliqué (`applied_settings`), dans
  - `app_pipeline(app: str) -> AppPipeline | None` — Le pipeline déclaré par l'app `app`, ou None — même lecture que `pipeline_of`, quand on
  - `card_view(item, model_key=DECLARED, preloaded: bool=False)` — Ce que la card et la vue de progression montrent du PIPELINE d'un élément (`§10.6` 5.1) :
  - `item_schema_choices(schema, item) -> list` — Le schéma servi pour UN élément, ses `options_from` RÉSOLUS (2026-11-19) : un réglage qui
  - `decorate(item, model_key=DECLARED, preloaded: bool=False)` — Pose `processes`, `shown_state`, `shown_state_label` sur l'élément — ce que lisent les
  - `decorate_cards(items, each=None) -> list` — Les cards d'une PAGE : leurs lignes d'exécution lues en UNE requête (`preload`), puis

### Progression de tâche longue

Avancement d'une tâche Celery HORS file d'items publié dans le cache (F5-proof) + garde « déjà en cours » vérifiée auprès de Celery ; pendant navigateur = WamaApp.Poller

- **Domicile** : `wama/common/utils/task_progress.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : Avancement d'une tâche Celery LONGUE publié dans le cache Redis — brique COMMUNE.
- **API publique** (2) :
  - `publier_progression(cache_key: str, task_id, state: str, payload: dict, ttl: int=TTL_DEFAUT) -> None` — Publie l'avancement d'une tâche dans le cache. `state`/`task_id` en DERNIER :
  - `progression_en_cours(cache_key: str)` — La progression publiée SI la tâche est encore vivante, sinon None.

### Retrouver un fichier de l'utilisateur, dossiers connectés compris

Recherche PAR NOM (casse et accents ignorés) dans ce que l'arbre du gestionnaire montre — temporaires, entrées et sorties de chaque app LUES à `_app_folders_config`, dossiers connectés résolus par `resolve_mount_path` : aucune liste de dossiers. Bornée par racine (temps, entrées) et une racine tronquée est DITE (`incomplete`). Porte aussi `mounted_file` : `designate` et les outils acceptent `mounts/…`, COPIÉ à l'entrée d'une app, jamais déplacé (2026-10-11, outil `find_user_files`). Le MÊME périmètre se LIT : `locations` nomme les dossiers de l'arbre, `list_folder` en lit un par le même parcours borné (2026-11-16, outil `list_user_files`). L'ancienne route de recherche du gestionnaire (`api_search`, 25 dossiers écrits à la main, sans les dossiers connectés), sans appelant — la page filtre son arbre —, est retirée le 2026-12-16 (R306) ; le nom sert de nouveau depuis le 2026-12-25, sur ce mécanisme : la recherche du volet y demande ce que l'arbre n'a pas ouvert

- **Domicile** : `wama/common/services/user_files.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Retrouver un fichier de l'utilisateur PAR SON NOM, partout où le gestionnaire de fichiers le montre — dossier temporaire, entrées et sorties de chaque app, dossiers CONNECTÉS (locaux, réseau, nuage).
- **API publique** (10) :
  - `is_mount_path(path) -> bool` — Ce chemin désigne-t-il un dossier CONNECTÉ (`mounts/<id>/…`) ?
  - `mount_alive(mount, root) -> bool` — Le dossier connecté `mount` (sa racine `root`) RÉPOND-il ? Distant : monté
  - `live_mount_path(path, user, remount=True)` — `(chemin disque, montage)` d'un chemin `mounts/<id>/…` de CET utilisateur — `(None, None)`
  - `mounted_file(path, user)` — Le chemin DISQUE d'un fichier `mounts/<id>/…` de CET utilisateur, ou None.
  - `mount_address(path, user_id)` — `(adresse mounts/<id>/…, dossier connecté)` du fichier disque `path` quand il vit dans un dossier
  - `search_roots(user, *, remount: bool=False) -> list` — Les racines de recherche de cet utilisateur, dans l'ordre de l'arbre du gestionnaire :
  - `locations(user) -> list` — Les dossiers de l'arbre de cet utilisateur, tels qu'on les DÉSIGNE :
  - `folder_root(user, folder: str)` — Le dossier `folder` de l'arbre de `user`, sous la forme d'une racine de parcours
  - `list_folder(user, folder: str, *, limit: int=200) -> dict` — Les fichiers d'UN dossier de l'arbre (sous-dossiers compris), les plus récents d'abord :
  - `find_user_files(user, query: str, *, limit: int=20) -> dict` — Les fichiers de `user` dont le NOM contient tous les mots de `query` (casse et accents

### Squelette de tâche

Enchaînement commun des tâches Celery d'item : gardes, progress, statuts, ETA. Depuis le 2026-10-14 le gouverneur y est au grain du PROCESS : avant chaque process GPU (`ProcessSpec.gpu`), attente de VRAM (besoin déclaré, sinon celui du modèle de la card, moins ce que le worker tient) et déclaration « en cours » ; chaque process se joue sur SA file (GPU ou par défaut), la tâche se re-livrant à l'autre entre deux process (`queue_of`, barre et durées du lancement reportées). 2026-10-21 : la MÉMOIRE DU LANCEMENT (`ctx.remember`/`recall`, le modèle retenu gardé d'une livraison à l'autre) et la PLACE d'un fichier de sortie (`ctx.output_place` : dossier de sortie de l'app au domicile de l'utilisateur, nom commun) ; 2026-10-22 : adoptée par toutes les glues (sous-dossier par nature, série, famille FICHIER sans identifiant), l'arrêt COOPÉRATIF d'un lancement remplacé. 2026-12-12 : le modèle d'un select se tire AVANT la file (`ctx.setting_model`, `auto_model.launch_key`, une fois par lancement) et un process dont tous les selects surveillés (`AppPipeline.model_settings`) désignent un distant quitte la file GPU (`_plays_remote`). 2026-12-13 : un tirage retenu par lancement (`launch_fact`), et la mémoire du lancement lue par `launch_facts`, modifiée par `change_launch` — une modification à la fois par card : l'ordonnanceur de lot y écrit aussi. 2026-12-23 : la DURÉE MAX d'une étape est CALCULÉE (décision de Fabien du 2026-12-22, un détecteur de tâche morte) — le travail MESURÉ de l'étape, modèle chargé, fois le facteur de la page « Seuils et limites » (`TaskTimeRule`), jamais sous le plancher, la durée de repli pour l'inconnu ; le chargement n'est pas compté : fait ICI (dans `load()`, ou PENDANT le travail sous `weights_loading`) il suspend l'horloge de son fil et se juge sur SA durée apprise, fait AILLEURS (Ollama, un service, un environnement) il recule l'échéance une fois mesuré ; chaque étape compte le chargement qu'elle a VÉCU (une fenêtre, `model_loads`), l'apprend à part et relit sa dernière durée sans lui (`last_duration(work_only)`)

- **Domicile** : `wama/common/utils/task_skeleton.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Squelette COMMUN des tâches Celery d'item (brique F5 — marche A2 de la route §10.3).
- **API publique** (16) :
  - `class LaunchSuperseded(BaseException)` — Le lancement n'est plus celui de l'élément : l'utilisateur l'a ARRÊTÉ (⏹ — l'élément n'est
  - `set_console_domain(app_id: str, item) -> None` — Les lignes de console de la tâche en cours portent le domaine de son élément ('' pour une app
  - `class TaskContext` — Poignées offertes à la glu : progress + console. `progress_fn` permet à une app de
  - `class TaskTimeLimitExceeded(BaseException)` — Une étape a dépassé sa durée max (`resource_governor.TaskTimeRule`) : elle semble bloquée.
  - `class ServiceNotReady(Exception)` — Ce dont le traitement DÉPEND n'est pas encore prêt — un service qui charge (le service TTS
  - `redeliver_later(task, wait: ServiceNotReady)` — HORS squelette (une tâche Celery qui n'est pas celle d'une card : nœud du studio, analyse du
  - `launch_facts(app_id: str, item_id, launch: str) -> dict` — Les faits que le lancement `launch` (l'id de sa tâche) d'un élément a gardés — {} sans
  - `open_launch(app_id: str, item_id) -> tuple` — `(lancement, faits)` de la mémoire OUVERTE d'un élément, quel que soit ce lancement —
  - `prolong_launch(app_id: str, item_id) -> None` — La mémoire du lancement d'un élément vit `LAUNCH_TTL_S` de plus — l'ordonnanceur la
  - `change_launch(app_id: str, item_id, launch: str, change)` — Modifie les faits du lancement `launch` d'un élément : `change(faits)` les change EN PLACE
  - `launch_model_key(model_key, card, app_id: str='')` — La clé que le résolveur DÉCLARÉ par l'app (`run_item_task(model_key=…)` : une chaîne, ou un
  - `launch_fact(app_id: str, card, name: str, draw, launch: str=None)` — Ce que le lancement OUVERT de `card` a retenu sous `name` ; sinon `draw()`, retenu pour lui
  - `queue_of(spec, gpu: bool=None) -> str | None` — La FILE Celery où se joue ce process : la file GPU pour un process qui sollicite la carte
  - `send_options(item, process: str='') -> dict` — Les options d'ENVOI de la tâche d'une card (▶, lot, étape) : le palier de son compte
  - `model_vram_need(model_key)` — Le besoin VRAM que le squelette retiendra pour `model_key` (`_vram_need`, sans élément ni
  - `run_item_task(task, *, app_id: str, model, item_id: int, process=None, vram_needed=None, model_key=None, error_field: str='error_message', notify_label: str=No…` — Exécute la glu `process` dans le squelette conventionnel. Voir le contrat en tête de

### Tests nocturnes

Registre déclaratif de scénarios + runner sérialisé VRAM-aware (wired/ui/consistency/suite/model_loaded/output). Le stage `suite` (2026-09-19) fait entrer LA SUITE DJANGO dans la grille fonctionnelle : un scénario par app ayant des tests, DÉRIVÉ des apps installées ; verdict lu dans la SORTIE de `manage.py test` (jamais au code retour, qui sort en 0 sans rien lancer) et rouges NOMMÉS. DEUX comptes de test déclaratifs : le standard (rôles métier, SANS tier dev — c'est LUI que la matrice de droits mesure) et `get_test_dev_user` pour les surfaces dev-gated (jumelles de bac à sable), routé par `ui_smoke._test_session_key(app)` — sans lui les 11 scénarios d'une jumelle skippent (mesuré 2026-08-30). Le registre se REMPLIT AU PREMIER USAGE (2026-10-20) : une app déclare son enregistreur dans son `ready()` (`add_registrar`, chemin `module:fonction`) au lieu de l'exécuter — l'enregistrement chargeait toute la configuration d'URL (et torch) dans chaque processus Django

- **Domicile** : `wama/common/services/nightly_tests.py` · **doc** : [docs/construction/suivi/journal/2026-06.md §Tests fonctionnels nocturnes](../construction/suivi/journal/2026-06.md)
- **Module** : Charpente des tests fonctionnels nocturnes de WAMA. ============================================================================
- **API publique** (25) :
  - `class SkipScenario(Exception)` — Levée par un `run` quand une dépendance est absente (modèle/lib non installé) :
  - `class Scenario` — Un test fonctionnel déclaratif. `run(ctx) -> (ok: bool, detail: str)` ; peut lever.
  - `class ScenarioResult`
  - `register(**kwargs) -> Scenario` — Enregistre un scénario. Doublon d'id → remplace (réimport sûr). Écrit le registre SUR
  - `add_registrar(registrar) -> None` — Déclare un ENREGISTREUR de scénarios — une fonction sans argument qui appelle `register`,
  - `load_scenarios() -> None` — Joue une fois les enregistreurs déclarés. `_loading` : False avant, True pendant (un
  - `scenario_cadence(sc: Scenario, sandbox_apps=None) -> str` — `daily` ou `weekly`. La DÉCLARATION prime ; sinon la règle, tirée de ce que le scénario
  - `select_scenarios(app=None, stage=None, cadence=None, scenarios=None) -> List[Scenario]` — Les scénarios ACTIFS d'une campagne lancée à la main (commande, tâche avec `app`/`stage`/
  - `get_test_user()` — Utilisateur de test DÉDIÉ (jamais le compte réel). Créé si absent.
  - `get_test_dev_user()` — Compte de test DÉVELOPPEUR, dédié aux surfaces dev-gated (jumelles de bac à sable).
  - `is_test_account(user) -> bool` — Un compte de TEST déclaré (`TEST_USERNAMES`) : ce qu'il exécute ne MESURE pas la machine.
  - `tester_ids() -> set` — Les clés des comptes de TEST déclarés (`TEST_USERNAMES`) — la borne de tout nettoyage automatique :
  - `sweep_test_witnesses() -> int` — Efface les FICHIERS témoins restés dans les dossiers média des comptes de TEST.
  - `witness_leftovers(now=None) -> dict` — Ce que des scénarios INTERROMPUS ont laissé en base — un RELEVÉ, qui n'efface rien (2026-12-25,
  - `free_vram() -> None` — Téardown VRAM best-effort entre scénarios (réutilise le cleaner du model_manager).
  - `scenario_domain(sc: Scenario) -> str` — Le domaine que nomme l'id d'un scénario (`enhancer.audio.preview` → `audio`,
  - `former_scenario_id(sc: Scenario) -> str` — L'id qu'un scénario portait avant l'étape ⑥ (`ROUTE §10.6 4.5` D4, 2026-12-15) : la page du
  - `run_one(sc: Scenario, ctx: dict) -> ScenarioResult` — Exécute UN scénario (timing + capture d'exception).
  - `run_all(scenarios: Optional[List[Scenario]]=None, write: bool=True, cadence: Optional[str]=None, deadline=None, costs: Optional[dict]=None, always=(), planned:…` — Joue les scénarios EN SÉRIE, téardown VRAM avant/après chacun. Retourne le rapport.
  - `build_report(results: List[ScenarioResult]) -> dict`
  - `reports_dir() -> Path` — Le dossier des rapports nocturnes — LE chemin, pour qui les écrit et qui les relit.
  - `write_report(report: dict, path: Optional[Path]=None) -> Path` — Écrit un rapport, daté de maintenant ; `path` : réécrit celui d'une campagne en cours.
  - `recent_reports(limit: int=6) -> list` — Les derniers rapports nocturnes, le plus récent d'abord : `[{'file', 'generated_at',
  - `functional_grid() -> dict` — La grille FONCTIONNELLE (2ᵉ grille de `WAMA_VERIFICATION §2`, décidée le 22/08 et
  - `register_examples() -> None`

### Une écriture à la fois d'une entrée de cache

Une entrée de cache que plusieurs écrivains RELISENT puis RÉÉCRIVENT entière (la mémoire d'un lancement, les marques des tours d'une discussion) : `one_writer(clé)` les range — attente bornée (un verrou qui ne vient pas n'arrête jamais l'appelant : l'écriture se fait sans lui et le journal le dit), verrou à durée, retiré par celui qui le tient (jeton). Ce n'est PAS un « une seule fois » (`cache.add` d'un drapeau) : ici tous écrivent, l'un après l'autre (2026-12-26, la règle existait en deux copies)

- **Domicile** : `wama/common/utils/cache_entry.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : UNE écriture à la fois d'une entrée de cache qu'on RELIT puis RÉÉCRIT entière.
- **API publique** (1) :
  - `one_writer(key: str, *, lock: str='', wait_s: float=WAIT_S, hold_s: float=HOLD_S, what: str='')` — Le temps du bloc, l'appelant est le seul à modifier l'entrée `key` — rend True s'il tient le

### Vocabulaire TTS partagé

Le JEU DE CHOIX unique de la parole synthétique — moteurs, langues, presets de voix, cartes moteur↔langue — et sa résolution (voix pour une langue, langue d'une voix). Distinct du client de service : celui-ci TRANSPORTE, celui-là NOMME. Les deux apps TTS, `accounts` (langue de profil) et l'assistant y puisent les mêmes libellés

- **Domicile** : `wama/common/tts/constants.py`
- **Module** : WAMA Common TTS Constants ========================= Source unique des constantes TTS partagées entre : - wama.avatarizer (AvatarJob) - wama.synthesizer (VoiceSynthesis) - common/tts/service.py (service FastAPI)
- **API publique** (1) :
  - `tts_catalog_key(name: str) -> str` — Nom de moteur saisi (`coqui-xtts`, fichier batch, outil de l'assistant) → CLÉ DE CATALOGUE.

## Modèles

### Auto-sélection (« auto » au select)

Valeur « auto » d'un select de modèle : résolution AU LANCEMENT sur le domaine que le schéma déclare pour ses options (options_query), prévision affichée sous le select (options_auto) + curseur de QUALITÉ continu 0-100 (intent_param, poids dans le score de select_model) ; `candidates_with` = le BESOIN qui filtre avant le classement (capacité = valeur, ex. `scale`=4) ; `play_drawn_model` = quand le modèle TIRÉ échoue, WAMA joue le suivant et le dit (2026-12-04 ; jamais pour un modèle que l'utilisateur a choisi) ; `launch_family` = la famille du lancement, déclarée par l'élément ou trouvée par le détecteur que le schéma nomme (`detected_by`, 2026-12-07), et `field=` = le select NOMMÉ dont le tirage lit domaine, affinages et distants (la glu générée)

- **Domicile** : `wama/common/utils/auto_model.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Auto-sélection de modèle — brique COMMUNE (valeur « auto » d'un select de modèle).
- **API publique** (42) :
  - `read_quality_intent(value) -> int` — Valeur 0-100 SÛRE depuis un POST/JSON : bornée, défaut équilibré, ne lève jamais.
  - `posted_quality_intent(source)` — Curseur POSTÉ (POST ou dict JSON) → entier borné, ou **None** s'il n'est pas posté ou
  - `preset_key_for_intent(intent) -> str` — La POSITION NOMMÉE la plus proche d'une valeur de curseur (`QUALITY_PRESETS` du sélecteur :
  - `intent_param(**overrides) -> dict` — Surcouche STANDARD du curseur de qualité pour un schéma d'app (`derive_from_model`).
  - `is_auto(value) -> bool` — Cette valeur demande-t-elle le tirage automatique ? (vide compris, et l'« auto » borné à
  - `candidates_with(capability: str, value, q=None, **filters) -> list` — Clés catalogue des modèles du domaine `filters` (champs d'`AIModel` ou `capabilities__…`,
  - `catalog_domain(app_id: str)` — DOMAINE déclaré au schéma de l'app pour son select de modèle, ou None.
  - `catalog_field(app_id: str, domain: str=None)` — Le paramètre `options_source='catalog'` du schéma de l'app (le premier), ou None — le
  - `catalog_fields(app_id: str) -> list` — TOUS les paramètres `options_source='catalog'` de l'app — ceux de chacun de ses schémas
  - `cloud_keys_for(opening, user, *, automatic: bool, when_saturated: bool=False)` — Les modèles DISTANTS qu'un select de modèle ouvre à `user`, ou None — `opening` est son
  - `declared_cloud_keys(app_id: str, user, name: str=None, when_saturated: bool=False)` — Les modèles DISTANTS que le tirage AUTOMATIQUE de `app_id` peut retenir pour `user`, ou
  - `opens_remote(app_id: str, user, name: str=None) -> bool` — « auto » peut-il retenir un DISTANT pour `user` à ce select — d'emblée, ou quand WAMA est saturé ?
  - `named_catalog_field(app_id: str, name: str=None)` — Le select de catalogue `name` de l'app (`catalog_fields`), ou son premier sans nom
  - `launch_key(item, app_id: str, field: str, relieve: bool=True) -> str` — La clé que le select de catalogue `field` d'un élément vaut AU LANCEMENT, avant qu'un process
  - `declared_detector(app_id: str, name: str=None) -> str` — Le détecteur de famille DÉCLARÉ au schéma de `app_id` (`options_resolution.detected_by`) — du
  - `detected_family(app_id: str, item, ctx, name: str=None) -> str` — La famille que le DÉTECTEUR déclaré reconnaît sur l'élément — à distance quand le modèle qui suivra
  - `choice_before_detection(app_id: str, name: str, item, ctx) -> str` — Le modèle que « auto » vaut pour le select `name` TANT QUE son détecteur n'a rien dit : le tirage
  - `launch_family(app_id: str, item, ctx, detect: bool=True, name: str=None) -> str` — La famille de CE lancement : celle que l'élément déclare (le champ de `benchmark_family`),
  - `awaits_detection(app_id: str, name: str, item) -> bool` — « auto » attend-il un DÉTECTEUR (`detected_by`) pour ce select — la famille de l'élément est
  - `declared_resolution(app_id: str, name: str=None) -> dict` — Les affinages du tirage « auto » DÉCLARÉS au schéma de `app_id` (`options_resolution`),
  - `forecast_is_silent(auto, task, needs=None, family=None) -> bool` — La prévision sous le select se TAIT-elle ? Elle doit dire vrai ou se taire : elle se tait pour
  - `read_needs(text: str) -> dict` — `needs` tel que le navigateur le transmet (`scale:4,autre:x`) → `{capacité: valeur}`.
  - `read_refinement(key: str, text: str)` — Un affinage du tirage tel que le navigateur le transmet à la prévision : `needs` en paires,
  - `field_family(value) -> str` — La famille que la valeur d'un champ demande au tirage (`benchmark_family`) : '' pour « auto »
  - `narrow_by_voice(domain: dict, voice: str, fallback=None)` — Applique au domaine du tirage ce que la voix choisie impose (`voice_draw_constraint`) et rend
  - `need_candidates(needs: dict, domain: dict)` — Les clés du DOMAINE qui satisfont TOUS les besoins `{capacité: valeur}` — None quand aucun
  - `intent_field_for(app_id: str)` — Nom du champ « curseur » déclaré au schéma de l'app (`type='intent'`), ou None.
  - `quality_intent_of(item=None, app_id=None, user=None) -> int` — La valeur du curseur qui vaut pour CE lancement, en UN endroit (chantier C, 2026-09-20).
  - `resolve_model_choice(requested, *, app_id=None, spec=None, fallback=None, item=None, user=None, ctx=None, field=None, **overrides)` — Valeur finale du modèle pour un lancement : `requested` explicite, sinon tirage.
  - `group_fallback_said(group: str, report: dict) -> str` — La phrase qui dit qu'un tirage demandé sur le groupe `group` (la paire `en-pl`) a été classé
  - `relieved_by_cloud(key, saturation, domain: dict, ctx=None, item=None, app_id=None)` — Le niveau « cloud si WAMA est saturé » (décision de Fabien du 2026-10-14, `ROADMAP §8d`
  - `several_values(value)` — Les valeurs d'un réglage qui en tient PLUSIEURS (une liste à la place de la valeur unique),
  - `single_value(value)` — La valeur UNIQUE d'un réglage — None quand il en tient plusieurs (`several_values`) : un
  - `several_count(found: int, quality_intent) -> int` — Combien de modèles l'auto à plusieurs modèles retient parmi `found` éligibles (Q1, décision de
  - `draw_several(values, *, app_id=None, field=None, item=None, user=None, **overrides) -> list` — Les clés de modèle des VARIATIONS que `values` demande (`several_values`), dans l'ordre : les
  - `play_drawn_model(draw, play, console=None, missing='')` — Joue un process dont le modèle est TIRÉ, et passe au modèle SUIVANT quand il échoue.
  - `play_model_choice(requested, play, *, console=None, missing='', **draw)` — Joue un process avec le modèle de son select : un modèle CHOISI se joue tel quel (il échoue en
  - `launch_model_choice(requested, **draw)` — Le modèle d'un select DANS un process : sous « auto », celui que le lancement a retenu pour ce
  - `same_model_keys(model_key: str) -> list` — Les clés de catalogue qui SONT le modèle de `model_key` servi ailleurs — même dépôt du Hub,
  - `chosen_model_relays(model_key: str, user=None) -> list` — Les clés par lesquelles un modèle CHOISI se joue, dans l'ordre : `model_key`, puis le MÊME
  - `play_chosen_model(model_key: str, play, *, user=None, console=None)` — Joue un modèle CHOISI, et le MÊME modèle servi ailleurs quand il échoue
  - `model_for_task(task: str, requested=None, item=None, ctx=None, field=None, **refinements) -> str` — Clé de catalogue du modèle d'un process qui n'emploie PAS le modèle de la card : celui que
  - `task_installed(task: str) -> bool` — Un modèle de `task` est-il INSTALLÉ ? Requête simple, sans tirage : la disponibilité
  - `predict_model_choice(spec)` — PRÉVISION : le modèle qui serait retenu MAINTENANT pour ce domaine, ou None.
  - `vram_needed_gb(model_key: str, *, offload: bool=False)` — Besoin VRAM du modèle RÉSOLU, pour la garde du squelette de tâche

### Banc de comparaison

Mesures comparables par TÂCHE sur un échantillon (latence, sorties, saturation) ; `text-generation` mesure le DÉBIT d'un LLM Ollama (jetons/s, prefill, chargement) et nourrit la boucle d'ETA (`ModelRuntimeStat`, unité token) — des coûts, jamais une qualité. Sauf contre une RÉFÉRENCE sous la racine des jeux (`benchmarks/`, `dataset_formats`) : vraies boîtes (rappel, précision), agrandissement par construction (LPIPS), ordre en profondeur, et depuis le 2026-12-01 les MÈTRES contre une profondeur mesurée (`depth-metric`, lecteurs `DEPTH_READERS` : DIODE, KITTI, DDAD), et depuis le 2026-12-05 la LECTURE de documents contre les tests publiés d'un banc par page (`ocr`, lecteurs `OCR_READERS` : fr-bench-pdf2md ; correcteur publié vendorisé, modèles distants mesurés par compte), et depuis le 2026-12-20 la TRADUCTION contre les phrases publiées d'un jeu aligné (`translation`, lecteurs `TRANSLATION_READERS` : FLORES+ ; chrF par `sacrebleu`, le traducteur commun, paires déclarées par la référence), et depuis le 2026-12-21 le CODE (`code-fix`, `code_bench` : correctifs de l'historique rejoués dans un arbre jetable, le rôle `task` de wama-dev-ai propose et applique, la garde du correctif juge ; référence par `build_code_bench`) — rangés (`--record`, items compris), ils sont la mesure interne que lit le tirage

- **Domicile** : `wama/model_manager/services/bench.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.2](../construction/suivi/ROADMAP.md)
- **Module** : Banc de comparaison de modeles, indexe sur la TACHE et non sur l'app.
- **API publique** (43) :
  - `models_for_task(task: str, *, installed_only: bool=True, secondary: bool=False)` — Modeles du catalogue qui declarent cette tache. Le catalogue est la seule source.
  - `beside_reference(sample: str, path: str) -> str` — Un chemin d'une référence de banc : RELATIF au fichier de référence (la règle des références
  - `keep_other_set(entry, object_type: str, metric: str, set_name: str) -> None` — Refuse de RANGER une mesure qui effacerait celle d'un AUTRE jeu (2026-12-02, l'arrivée de KITTI
  - `read_recall_reference(sample: str) -> dict` — La reference d'un banc de rappel (JSON) : `media` (chemin, relatif au fichier ou
  - `containment_counts(doc: dict, ref: dict) -> dict` — Les comptes du rappel par contenant — sans interpretation (cf. en-tete du protocole).
  - `benchmark_reference(name: str) -> str` — Le fichier de reference du banc `name`, sous la racine des jeux de donnees — resolue par la
  - `read_boxes_reference(sample: str) -> dict` — Une reference « vraies boites » : `class`, `format`, `images` (dossier), `annotations`
  - `sweep_grid(conf: float, sweep: bool) -> list` — Les seuils lus : `conf` seul, ou `conf` et la grille du balayage.
  - `at_thresholds(doc: dict, grid) -> dict` — Le document à chaque seuil de `grid` — la règle du seuil de floutage, une copie par
  - `sweep_rows(totals: dict, floor=None) -> dict` — Les comptes d'un balayage, cran par cran ({seuil: comptes}), en rappel / précision /
  - `merged(found, iou: float=0.5) -> list` — Les detections d'UNE image sans leurs DOUBLONS : un meme objet vu a deux echelles (une
  - `match_boxes(found, truth, ignore, iou: float=0.5) -> dict` — Comptes d'UNE image : `found` = [(box, conf)], `truth`/`ignore` = [box]. Les doublons de
  - `read_image_reference(sample: str) -> dict` — Une référence « dossier d'images nettes » : `images` (dossier, relatif au fichier de
  - `lpips_folder() -> Path`
  - `noisy(image, name: str, sigma: int=DENOISE_SIGMA)` — `image` avec un bruit gaussien d'écart-type `sigma` (sur 255), le même à chaque appel pour
  - `depth_order_pairs(boxes, *, min_height: float=DEPTH_ORDER_MIN_HEIGHT, ratio: float=DEPTH_ORDER_RATIO) -> list` — Les paires JUGEABLES d'une image — `[(proche, lointain)]` d'indices dans `boxes` : deux
  - `misordered(depths: dict, pairs) -> tuple` — `(mal classées, jugées)` : une paire dont l'un des deux n'a pas de profondeur n'est pas
  - `depth_order_candidates(sample: str) -> list` — Les modèles de profondeur installés — l'échantillon ne choisit pas les candidats.
  - `read_depth_reference(sample: str) -> dict` — Une référence « profondeur mesurée » : `format` (`dataset_formats.DEPTH_READERS`), `root`
  - `depth_errors(predicted, truth, valid, *, bands=DEPTH_BANDS_M, delta=DEPTH_DELTA) -> dict` — Les erreurs d'UNE carte contre la vérité, sur les pixels valides : par bande de distance
  - `median_scaled(predicted, truth, valid)` — La carte mise à l'échelle médiane de la vérité (la FORME seule) — ce qu'on peut attendre
  - `ocr_scorer()` — Le module du correcteur publié — absent tant que sa librairie n'est pas installée par la route.
  - `read_ocr_reference(sample: str) -> dict` — Une référence « tests par page » : `format` (`dataset_formats.OCR_READERS`), `root` (le dossier
  - `score_page(scorer, tests: list, text: str) -> list` — `[(test, réussi)]` d'une page : ses tests, plus le test de page non vide que le banc ajoute à
  - `ocr_scores(judged: list) -> dict` — Les parts de tests réussis : `all` (hors page non vide, la note du banc), par catégorie de
  - `page_families(ref: dict, entries: list) -> dict` — `{famille: [chemins des pages]}` des pages mesurées dont la catégorie appartient à une famille
  - `runnable_for_task(task: str, *, secondary: bool=False) -> list` — Les modèles de `task` que le banc peut faire tourner : installés en local, et ceux servis par
  - `ocr_candidates(sample: str) -> list` — Les modèles d'OCR du catalogue que le banc peut faire tourner (`runnable_for_task`).
  - `read_translation_reference(sample: str) -> dict` — Une référence de traduction : `format` (`dataset_formats.TRANSLATION_READERS`), `root` (le
  - `pair_group(source, target) -> str` — Le nom d'une paire de la référence : celui que le tirage d'une traduction demande
  - `sampled_by_pair(entries: list, pairs: list, limit: int) -> list` — L'échantillon régulier (`_sampled`) pris DANS chaque paire, `limit` étant le total : autant de
  - `translation_candidates(sample: str) -> list` — Les modèles dont la TÂCHE est la traduction : installés, ou servis par un fournisseur. Un modèle
  - `translation_judge(ref: dict, chrf) -> str` — Le JUGE des phrases d'une référence de traduction : son format, la librairie qui note et la
  - `translation_item_space(reference_name: str, judge: str) -> str` — L'espace d'items que la note de traduction DÉCLARE (`internal_quality.ITEM_SPACE_KEY`) : le
  - `boxes_candidates(sample: str) -> list` — Detecteurs installes qui cherchent la classe d'une reference « vraies boites ».
  - `recall_candidates(sample: str) -> list` — Les modeles a mesurer pour une reference : detecteurs installes qui cherchent sa classe.
  - `protocol_task(protocol: str) -> str` — La tâche de modèle que mesure le protocole `protocol`, '' quand il n'en nomme pas une (une
  - `recorded_protocol(entry, object_type: str)` — Le protocole sous lequel le banc RANGERA la mesure de `entry` pour ce rangement, None quand il
  - `replay_options(protocol: str, reference: str, details: list) -> tuple` — `(échantillon, seuil, refus)` pour rejouer `protocol` sur `reference` COMME les mesures déjà
  - `replay(protocol: str, benchmark: str, model_key: str, *, limit: int=0, threshold: Optional[float]=None, deadline=None) -> list` — Rejoue UN protocole rangé pour UN modèle, avec les options de la commande `bench` (le même
  - `translation_pairs_in_common(benchmark: str) -> list` — Les paires de langues que TOUTES les notes rangées sur `benchmark` couvrent — celles qu'un
  - `available_tasks() -> list` — Taches pour lesquelles un protocole existe — les autres restent a ecrire.
  - `run_bench(task: str, sample: str, *, models: Optional[list]=None, **options) -> list` — Passe chaque modele de `tache` sur `echantillon` et rend des mesures comparables.

### Benchmark tiers confronté

Étage 2 qualité (a priori < benchmark < mesure) : AA + Elo Arena (texte, image, vidéo, VISION, document) + Open ASR (WER, sens 'bas') + MTEB (embeddings, jeu FRANÇAIS déclaré) appariés au catalogue, prospection incluse. Depuis le 10/10 : la MUSIQUE d'AA (chansons, instrumental) et les CLASSEMENTS des jeux de référence officiels du Hub (olmOCR-Bench, MDPBench, Real5-OmniDocBench, ParseBench — valeurs déclarées, `provenance` par entrée) ; appariement par DÉPÔT exact avant la famille + version ; `provenance` (indépendant / vérifié / auto-déclaré) et `matched_by` écrits avec chaque banc, rang centile réservé aux bancs indépendants ; banc mis en file À L'INSTALLATION (`queue_benchmarks`), synchro chaque nuit, cache disque des sources. Depuis le 2026-12-20 (M8) : la NATURE et l'UNITÉ déclarées par source, et l'INDICE UNIFIÉ (`unified_index` : notes brutes INDÉPENDANTES reliées par les modèles communs, capacité par modèle sur un ancrage figé et versionné, bancs qui ne collent pas signalés, familles instables écartées), écrit par la synchro dans chaque banc apparié et lu par l'étage `unified` du tirage

- **Domicile** : `wama/model_manager/services/benchmark_sync.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : Signal qualité « BENCHMARK TIERS CONFRONTÉ » — 2e étage de l'échelle des signaux.
- **API publique** (41) :
  - `class SourceUnavailable(Exception)` — Réseau/clé/format absents — la source est SKIPPÉE, jamais un score partiel inventé.
  - `name_params(text: str) -> tuple` — `(totaux, actifs)` en milliards que le NOM d'un modèle publie — « Qwen3-VL-235B-A22B » →
  - `aa_scale(spec: dict, version=None) -> str` — L'échelle d'une catégorie AA, VERSIONNÉE quand la réponse déclare la version de son indice.
  - `load_aa()` — {'categorie': [{'nom','slug','valeur','echelle','identite'}]} ; motifs par catégorie.
  - `load_arena()` — {'categorie': [{'nom','elo','votes','identite'}]} depuis le dataset HF officiel
  - `load_open_asr()` — {'categorie': [{'nom','slug','wer','identite','rtfx','licence','taille_b','jeux'}]}
  - `load_hf_benchmarks()` — {'catégorie': [entrées]} depuis le CLASSEMENT des jeux de référence OFFICIELS du Hub
  - `load_linagora_asr()` — {'speech-to-text-fr-linagora': [entrées]} — moyenne des WER (sans casse ni ponctuation)
  - `load_piimb()` — {'pii-detection': [entrées]} — moyenne des `main_score` (F2, ×100) des six jeux de chaque
  - `load_mvsep()` — {catégorie: [entrées]} des jeux de `MVSEP_BENCHES`. La population d'une échelle : les lignes
  - `table_rows(text: str, spec: dict) -> list` — `[(nom de la ligne, valeur)]` du tableau que `spec` désigne dans `text` — le PREMIER tableau
  - `load_published_tables()` — {catégorie: [entrées]} des tableaux DÉCLARÉS (`PUBLISHED_TABLES`). Une entrée porte son
  - `load_mteb()` — {'embedding': [{'nom','slug','score','identite','taches','revision'}]} depuis le dépôt
  - `benchmarks_comparable(pool) -> bool` — Vrai si les `benchmark_index` du lot peuvent être ORDONNÉS entre eux.
  - `most_shared_scale(pool) -> tuple` — `(échelle, valeurs ordonnables)` de l'échelle qui note le PLUS de modèles du lot — au moins
  - `most_covering(groups: dict)` — La clé du groupe `{clé: {id(m): valeur}}` qui couvre le PLUS de modèles du lot — au moins
  - `common_scale_values(pool) -> dict` — `{id(m): valeur ordonnable}` sur la première échelle (priorité des sources) que TOUT le lot
  - `common_scale(pool) -> tuple` — `(échelle, sens, valeurs)` de `common_scale_values` — l'échelle retenue dite avec ses valeurs,
  - `scale_population_bounds(pool, scale=None)` — Bornes ORDONNABLES (plus haut = meilleur) de la population d'une échelle, lues sur le lot :
  - `admission_percentile_values(pool) -> dict` — `{id(m): rang centile}` pour un SEUIL d'admission (le niveau développement,
  - `shared_percentile_values(pool) -> dict` — `{id(m): rang centile}` sur les modèles du lot qui en portent un, chacun lu dans la
  - `orderable_value(m)` — La valeur d'un `benchmark_index` telle qu'on peut la TRIER (plus grand = meilleur), ou
  - `source_nature(source: dict, cat: str) -> str` — La nature (`NATURES`) des notes d'une source pour une catégorie — déclarée sur la source.
  - `source_unit(source: dict, cat: str)` — L'unité (`UNITS`) des notes d'une source pour une catégorie — déclarée sur la source, None
  - `entry_provenance(source: dict, entry: dict) -> str` — QUI a produit la note d'une entrée (`PROVENANCES`) : l'entrée le précise, sinon la source le
  - `category_task(cat: str)` — La tâche du catalogue qu'un banc mesure — lecture INVERSE de `TASK_TO_BENCH_CATEGORY`,
  - `leaderboard_repos(cache: str='read')` — Les CLASSEMENTS comme source de DÉCOUVERTE (2026-10-10, demande de Fabien) :
  - `percentile_rank(value, population, key, direction: str='higher')` — Position de `valeur` dans la population de SON banc, en centiles (0-100), ou None.
  - `value_range(population, key)` — `[min, max]` des valeurs BRUTES d'une population (telles que la source les publie, sans
  - `remembered_notes(old_meta, old_index, current: dict) -> dict` — L'historique d'une ligne après une synchro : l'ancien, prolongé des notes de l'ancienne méta
  - `scale_lineage(scale: str) -> str` — Le CLASSEMENT d'une échelle, sans sa version : `aa_intelligence_index_v5` et
  - `bridge_for(scale: str, value: float, direction: str, histories, populations=None, current=None)` — La note `value` d'une échelle RETIRÉE (`scale`) convertie vers une autre échelle, ESTIMÉE —
  - `bridge_retired_notes(rows, populations, dry_run: bool=False, keep: bool=False) -> list` — Pose (ou retire) le PONT de chaque ligne de `rows` qui garde une note retirée — `[(clé,
  - `is_retired(m) -> bool` — La note de ce modèle est-elle RETIRÉE du classement — plus aucune source ne la donne, que la
  - `benches_of_task(task: str) -> tuple` — Les catégories de banc d'une tâche (`TASK_TO_BENCH_CATEGORY`), toujours en tuple.
  - `class TaskNote` — Un modèle vu par sa note pour UNE tâche qu'il exerce en SECONDAIRE (2026-12-18, décision de
  - `scale_se(model, scale: str)` — L'écart-type de la note de `model` sur l'échelle `scale` (`entry['se']`, écrit par la synchro
  - `task_note(model, task: str)` — Le banc de `model` dans la catégorie de `task` (`benches_of_task`), le premier qui porte une
  - `current_notes(pool) -> list` — `[(lecture, modèle)]` : ce que les étages INTER-ÉCHELLES du tirage comparent (2026-12-05,
  - `current_note_views(pool) -> tuple` — `(lectures, ramener)` de `current_notes` : les lectures que comparent les étages inter-échelles,
  - `synchronize(dry_run: bool=False, include_proposed: bool=True, keys=None, cache: str='off')` — Apparie le catalogue (téléchargés + candidats de prospection `proposed:`) aux deux

### Cache HF scopé — dernier recours

Bascule TEMPORAIRE du cache HuggingFace, restaurée en sortie : le levier D de `hf_weights`, réservé à une lib qui n'offre ni `cache_dir=`, ni chemin local, ni variable propre. ⚠ Restaure l'environnement, JAMAIS les fichiers. Aucun emploi aujourd'hui (`RECOURS_ASSUMES` vide, tenu par `tests_hf_cache_routing`)

- **Domicile** : `wama/common/utils/hf_cache.py` · **doc** : [docs/construction/suivi/ROADMAP.md §5b](../construction/suivi/ROADMAP.md)
- **Module** : Bascule SCOPÉE du cache HuggingFace — LA brique anti-fuite (extraite le 2026-08-12).
- **API publique** (1) :
  - `hf_cache_scope(cache_dir)` — Pose env + constantes huggingface_hub sur `cache_dir` LE TEMPS du bloc, puis

### Clé de catalogue ↔ identifiant

UNE lecture de `<source>:<identifiant>` pour tout WAMA : seul le PREMIER segment est la source, reconnue au vocabulaire `ModelSource` (`ollama:qwen3:4b` → `qwen3:4b`, là où un `rsplit` rendait `4b`). `catalog_key` est la tolérance d'ENTRÉE d'une app passée aux clés entières (valeur nue → sa source, `auto` intact). Née au portage F4b de l'imager (2026-09-29) ; consommée par l'imager, l'ETA (`make_key`) et `declaration_for`. ⚠ Une douzaine de conversions à la main vivent encore dans le dépôt (relevé du 29/09) — elles s'y rallient au fil des portages, pas en passe aveugle. `backend_model_id` (2026-10-07) est l'AUTRE lecture : l'identifiant qu'un backend déclare dans `SUPPORTED_MODELS` (dernier segment, règle de `backend_for_model`, écrite quatre fois en ligne jusque-là) — elle seule sépare de `model_id` une clé à trois segments (`github:owner/repo:tag`). `resolve_catalog_key` (2026-11-02) ramène une PROVENANCE à la clé de sa ligne (`huggingface:black-forest-labs/FLUX.1-dev` → `imager:flux-1-dev`) : l'assistant avait écrit l'une pour l'autre (génération #1163, « aucun backend résolu »)

- **Domicile** : `wama/common/utils/model_keys.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F4b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Clé de CATALOGUE d'un modèle ↔ identifiant dans sa source — UNE sémantique pour tout WAMA.
- **API publique** (7) :
  - `auto_default() -> str` — « auto » comme DÉFAUT d'une colonne JSON de modèle — celle qui garde plusieurs valeurs
  - `auto_task(value) -> str` — La tâche d'un « auto » borné (`auto:text-to-music` → `text-to-music`), sinon ''.
  - `split_key(value: str) -> tuple` — `(source, identifiant)` — source vide quand la valeur n'est pas une clé de catalogue.
  - `model_id(value: str) -> str` — L'identifiant DANS sa source : `imager:hunyuan-image-2.1` → `hunyuan-image-2.1`. Une
  - `backend_model_id(value: str) -> str` — L'identifiant qu'un backend DÉCLARE dans son `SUPPORTED_MODELS` : le DERNIER segment de la
  - `catalog_key(value: str, default_source: str) -> str` — La clé de catalogue d'une valeur de modèle : une clé est rendue telle quelle, un
  - `resolve_catalog_key(value: str, default_source: str) -> str` — `catalog_key`, plus la PROVENANCE : une valeur qui n'est la clé d'aucune ligne mais la

### Confidentialité — détecter puis OCCULTER les données personnelles

La brique commune (2026-10-28, ROADMAP §16.4bis) : Presidio ORCHESTRE une union de détecteurs — ses motifs à chiffre de contrôle, les identifiants français (NIR clé 97, SIREN/SIRET Luhn) et chaque modèle `pii-detection` INSTALLÉ qui couvre la langue du texte, par son backend (adaptateur `BackendRecognizer`, porte commune) ; moteur de langue SANS modèle (`spacy.blank`), adresses validées hors ligne. Rend un document `detections` en forme TEXTE (`span`), corrigeable par l'humain ; occulte par libellé entre crochets dans la langue du texte. Un détecteur qui ne se charge pas est NOMMÉ (`unavailable`). Service uvicorn 127.0.0.1:8003 dans le paquet, client qui retombe sur le moteur en process service éteint et REFUSE sur délai (jamais « rien trouvé »). PRÉCHAUFFÉ à son démarrage (2026-11-02 : 3 min à froid, au-delà du délai du client) — « loading » et 503 jusque-là (`PrivacyServiceLoading`) : une tâche ATTEND (`ServiceNotReady`), la porte refuse ; un détecteur se charge une fois (`PIIDetectionBackend.ensure_loaded`), `USE_TF=0` à l'amorce. LA PORTE avant un modèle distant (`gate`, 2026-10-28) : par niveau d'hébergement, le geste choisi au profil (`cloud_privacy`) — pseudonymiser de façon réversible par défaut chez un cloud commercial, valeurs remises dans la réponse et dans le flux ; détection impossible ⇒ rien ne part. Branchée sur `chat_with_source` et l'abonnement Claude Code. Domaine document de l'Anonymizer (2026-11-02) : `detect_file` / `occult_file` sur la couche texte, lignes de l'étape OCR comprises (`ocr=`, le même aux deux). Consommateur prévu : la mémoire

- **Domicile** : `wama/common/privacy/engine.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.4bis](../construction/suivi/ROADMAP.md)
- **Module** : L'ORCHESTRATION — détecter les données personnelles d'un texte, puis les occulter (2026-10-28).
- **API publique** (7) :
  - `installed_detectors() -> list` — `[(clé, langues)]` des modèles `pii-detection` INSTALLÉS — lu au catalogue, jamais écrit ici.
  - `detect_segments(segments: List[str], language: str='', *, entities=None, detectors=None, threshold: Optional[float]=None) -> dict` — Le document de détections de segments de texte (un segment = une « frame »).
  - `detect(text: str, language: str='', **kwargs) -> dict` — Le document de détections d'un texte (un seul segment).
  - `occult_segment(text: str, spans: list, language: str=DEFAULT_LANGUAGE) -> str` — Le texte d'UN segment, chaque passage remplacé par son libellé entre crochets — par
  - `detect_file(path, language: str='', ocr=None, **kwargs) -> dict` — Le document de détections d'un FICHIER (PDF, DOCX, TXT) : ses segments lus par la couche
  - `occult_file(path, out_path, doc: dict, language: str='', ocr=None) -> dict` — Le fichier réécrit SUR PLACE, chaque passage du document (corrigé ou non) remplacé par son
  - `occult(text: str, doc: dict, language: str='', segment: int=0) -> str` — Le texte occulté d'après le document (corrigé ou non) : les passages de son segment.

### Contrat LONG d'un service — soumettre, sonder, arrêter

Multi-venv (2026-12-06, avis du concile du 2026-11-11) : un traitement de minutes dans le service d'un autre environnement n'est jamais une requête qui dure. Côté service, `JobBoard.mount` pose `POST /jobs`, `GET /jobs/<id>`, `DELETE /jobs/<id>` ; les travaux passent un à la fois, dans l'ordre, et `job.progress` lève `JobCancelled` après ⏹. Côté worker, `run_job` est `run_child` à travers le réseau : la sonde appelle la progression de la glu, et toute sortie anticipée (⏹, délai, limite de durée) arrête le travail côté service ; service éteint → demandé à la surveillance, la tâche attend (`ServiceNotReady`) ; service tombé pendant le travail → `JobLost`. Charge utile et résultat en JSON, les fichiers par leur chemin. Premier occupant : l'exécuteur multi-venv (`environment_runner`, 2026-12-07)

- **Domicile** : `wama/common/services/service_jobs.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : Le CONTRAT LONG d'un service : un travail se SOUMET, son état se SONDE, ⏹ passe par un canal à part.
- **API publique** (6) :
  - `class JobCancelled(Exception)` — ⏹ est arrivé : levée par `Job.progress` dans le traitement, qui s'arrête là.
  - `class JobFailed(RuntimeError)` — Le service a terminé le travail en ÉCHEC (ou l'a arrêté) : son message dit pourquoi.
  - `class JobLost(RuntimeError)` — Le service ne connaît plus le travail — il est tombé ou a été relancé pendant le traitement.
  - `class Job` — Un travail soumis : ce que le traitement reçoit (`progress`, `cancelled`) et ce que la sonde lit.
  - `class JobBoard` — Les travaux d'UN service : soumis, exécutés un à la fois dans l'ordre, sondés, arrêtés.
  - `run_job(service: str, kind: str, payload: dict, *, heartbeat=None, poll_s: float=JOB_POLL_S, timeout: float=None, stuck=None, loaded=None)` — Soumet le travail `kind` au service `service`, le suit jusqu'à sa fin et rend son résultat.

### Couche TEXTE d'un document — lire, réécrire sur place

Lire les passages d'un document (segments : page d'un PDF natif, paragraphe `w:p` d'un DOCX — corps, tableaux, zones de texte, en-têtes, pieds, commentaires, notes —, TXT entier) puis les RÉÉCRIRE SUR PLACE en conservant tout le reste (2026-10-28) : PDF par caviardage réel (`apply_redactions`, texte supprimé, métadonnées effacées, fichier réécrit en entier), DOCX au niveau du XML (premier morceau touché, suppressions du suivi des modifications retirées), TXT dans son encodage. Commune à l'occultation de `privacy` (Anonymizer, domaine document) et au Translator (traduire en gardant la forme). Unité `block` (2026-10-29) : un PDF par blocs, chacun réécrit dans le style qui y domine (famille, gras, italique, taille, couleur, interlignage, alignement, sens d'écriture), agrandi dans la place libre avant d'être réduit ; un tableau, cellule par cellule ; une figure (zone `picture` de `pymupdf-layout`), étiquette par étiquette. `markup=True` : des balises `<tN>` rendent à chaque passage d'un paragraphe ou d'un bloc SA mise en forme. Page SANS couche texte (2026-10-29) : `pages_without_text` la dit (test commun, aussi celui du Reader), `read_pages_without_text` la fait lire par un OCR qui rend la place du texte (`OCRBackend.read_lines`, passé en argument) ; `ocr=` en fait des paragraphes réécrits comme les autres, pixels du scan effacés dessous. Images BITMAP d'une page native (2026-10-30) : `raster_figures`, `native_figures` (celles à lire, page par page — la lecture commune de la sonde et de l'étape OCR), `read_figure_text` (les pixels de l'image, étiquettes par leurs mots, le dessin écarté) → `figure_lines`, réécrites de même. Par PAGE aussi (2026-11-02, l'unité qui anonymise) : les lignes de l'OCR suivent le texte natif de leur page (`OCR_JOIN`), un passage qui s'y trouve est caviardé dans ses boîtes de MOTS, pixels effacés — le reste du scan intact. Deux passages balisés que la traduction inverse : un CLONE du morceau d'origine (DOCX). LECTURE ENTIÈRE (2026-12-01) : `read_text`, le SEUL lecteur du texte d'un document versé (synthesizer, avatarizer, describer, fichiers de lot, RAG et références, aperçu, charte du Profil, transcription externe — quatre lecteurs le faisaient, deux par PyPDF2 ; et depuis le 2026-12-15 le document déposé sur la cellule de SAISIE de toute card, consigne ou contenu pris en saisie seule, par `common:document_text` — ex-`avatarizer:extract_text`, R300) : formats `READABLE_EXTS` (la couche, CSV brut, HTML par `url_ingest`), DOCX = son CONTENU (corps, tableaux et zones de texte — lues une fois — compris, notes, tabulations et sauts de ligne ; ni en-têtes, ni pieds, ni commentaires), PDF = texte natif par page, titres en lettres espacées recollés (`_rejoin_spaced`, borné aux lignes qui portent leurs propres espaces), sans toucher aux segments ; `read_pdf_pages`, la même lecture page par page (extraction directe du reader, PDF → texte du converter). Le Writer reste le geste de qui veut REVOIR la mise en forme — ROADMAP §10.B, §16.4bis, vision §5.4, INPUT_MODEL_MATCHING §6.13

- **Domicile** : `wama/common/utils/document_text.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.4bis](../construction/suivi/ROADMAP.md)
- **Module** : La COUCHE TEXTE d'un document — lire ses passages, puis les réécrire SUR PLACE en conservant tout le reste (2026-10-28, ROADMAP §16.4bis, vision §5.4).
- **API publique** (10) :
  - `strip_markup(text: str) -> str` — Le texte sans ses balises de mise en forme.
  - `pages_without_text(path) -> list` — Les pages (à partir de 0) d'un PDF qui n'ont pas de couche texte mais PORTENT quelque chose
  - `read_pages_without_text(path, read_lines) -> dict` — Les LIGNES des pages sans couche texte (`pages_without_text`), lues par `read_lines` — la
  - `raster_figures(page) -> list` — Les images BITMAP d'une page native assez grandes pour porter du texte (`FIGURE_MIN_SIDE`) :
  - `native_figures(path, scanned=None) -> dict` — Les images bitmap à lire d'un PDF, page par page : `{page: raster_figures(page)}` pour les
  - `read_figure_text(path, read_lines) -> dict` — Les LIGNES écrites DANS les images bitmap des pages natives (une figure exportée en PNG :
  - `read_segments(path, unit: str='', markup: bool=False, ocr=None) -> list` — Le texte de chaque segment du document (voir l'en-tête pour ce qu'est un segment ;
  - `write_replacements(path, out_path, replacements: dict, unit: str='', markup: bool=False, ocr=None) -> str` — Le document `path` réécrit dans `out_path`, chaque passage remplacé SUR PLACE — les index
  - `read_pdf_pages(path) -> list` — Le texte natif de chaque page d'un PDF, dans l'ordre, sans OCR (une page scannée rend ''),
  - `read_text(path) -> str` — Le texte ENTIER d'un document de `READABLE_EXTS`, à lire (le dire, le résumer, l'indexer,

### Couverture multi-modèles

Choisit un ENSEMBLE de modèles couvrant des classes (couverture ou spécialisation) ; depuis le 10/10, `models_per_class` en ajoute plusieurs par classe (rappel d'abord) et les départage par leur taux manqué MESURÉ quand le lot entier l'est

- **Domicile** : `wama/common/services/model_coverage.py`
- **Module** : Couverture multi-modèles : quelle COMBINAISON de modèles couvre un ensemble de classes.
- **API publique** (18) :
  - `normaliser_classe(nom: str) -> str` — 'License_Plate' → 'license plate' · 'FACE' → 'face'.
  - `formes_equivalentes(nom: str) -> set` — Toutes les écritures normalisées équivalentes à `nom` (lui-même si aucun alias connu).
  - `canonical_class(name: str) -> str` — Le nom COMMUN d'une classe, quelle que soit son écriture : celui de son groupe d'alias
  - `class_label(name: str) -> str` — Le nom AFFICHÉ d'une classe (`CLASS_LABELS`), quelle que soit son écriture (`License_Plate`,
  - `canonical_names() -> dict` — `{écriture normalisée: nom commun}` de chaque groupe d'alias — la table que lit un dessin
  - `class ObjectFamily` — Une FAMILLE d'objets : des classes de détection rangées sous un même nom (« Véhicules »).
  - `object_family(name: str)` — La clé de la FAMILLE d'une classe, quelle que soit son écriture (`License_Plate` →
  - `object_family_forms() -> dict` — `{écriture normalisée: famille}` — chaque classe d'une famille et ses alias, la table que lit
  - `reads_prompt(m) -> bool` — Le modèle LIT-IL une description (`inputs_required` porte `prompt` : SAM3, LocateAnything) ?
  - `classes_couvertes(m, voulues) -> set` — Accès PUBLIC à l'appariement d'alias : sous-ensemble de `voulues` (vocabulaire de
  - `size_of_name(name: str) -> str` — Accès PUBLIC à la lecture de taille (chantier C, 2026-09-20) : un appelant qui affiche ou
  - `size_for_intent(intent) -> str` — Curseur 0-100 → taille préférée ('n' ≤ 20, 's' ≤ 40, 'm' ≤ 60, 'l' ≤ 80, sinon 'x').
  - `segmentation_for_intent(intent) -> bool` — Curseur 0-100 → préférer la segmentation (≥ `SEGMENTATION_THRESHOLD`).
  - `miss_metric(cls: str) -> str` — La métrique de taux manqué pour `cls` — `plate` et `license_plate` en partagent une.
  - `class_family(cls: str) -> str` — La FAMILLE d'items sous laquelle se range la mesure d'une classe : son nom commun
  - `class_measure_detail(cls: str, item: str, errors, length) -> dict` — Ce qu'une mesure de détection range pour être lue PAR CLASSE (2026-12-23) : ses items et leurs
  - `measured_recalls(candidates, cls: str) -> dict` — `{model_key: rappel}` des candidats que la mesure WAMA CLASSE pour `cls` — l'étage « mesure
  - `couvrir_classes(classes, *, source: str='', model_type: str='vision', budget_vram_gb: float | None=None, taches_admises=(), preferer_segmentation: bool=False,…` — Ensemble MINIMAL de modèles couvrant `classes`, par recouvrement glouton.

### Découverte de modèles

Découverte unifiée des modèles (apps + sources externes), synchronisée vers le catalogue AIModel. Ollama (2026-10-12) : un manifeste INTERNE du démon (étiquette = empreinte sha256, `is_ollama_runner_alias`) n'est pas un modèle ; seul un relevé du DÉMON (`ollama_listed`) prouve un retrait fait hors de WAMA — la ligne reçoit alors la marque d'une désinstallation (`uninstalled_q`). Une DESCRIPTION que la découverte ne connaît pas (texte de remplissage marqué) n'efface jamais une vraie ; les lignes marquées se comblent depuis la fiche du modèle ou le web, résumées en français, la source tracée (`describe_models`, 2026-10-29)

- **Domicile** : `wama/model_manager/services/model_registry.py`
- **Module** : Model Registry - Unified model discovery across all WAMA apps and external sources.
- **API publique** (12) :
  - `ollama_declaration(name: str) -> dict` — Ce que `FAMILLES_OLLAMA` déclare du modèle `name`, {} hors de toute famille déclarée.
  - `ollama_languages(infos: dict, name: str='') -> list` — Les langues d'un modèle servi par Ollama, d'après les métadonnées de son GGUF (`model_info`
  - `transformers_class_known(class_name) -> bool` — Vrai si `class_name` est exporté par le `transformers` d'un ENVIRONNEMENT D'EXÉCUTION —
  - `snapshot_classes(path) -> tuple` — `(librairie, [classes])` que nomme le snapshot pour son exécution — `diffusers` et le
  - `snapshot_engine_verdict(path) -> Optional[tuple]` — Ce que le SNAPSHOT d'un modèle dit de son moteur : `(prouvé, classe lue, réfuté)`, ou None
  - `installed_transformers_gap(path) -> str` — Pourquoi AUCUN moteur n'exécute ce snapshot, quand la cause est la VERSION de transformers,
  - `refuted_engine(path, model_key: str, engine: str, task: str='') -> str` — La RAISON pour laquelle `engine` n'est PAS un fait pour ce modèle, ou '' s'il en est un.
  - `is_ollama_runner_alias(name: str) -> bool` — Ce nom Ollama désigne-t-il un manifeste INTERNE du démon plutôt qu'un modèle ?
  - `yolopv2_folder() -> Path` — Le dossier de YOLOPv2 — celui que le profil du cam_analyzer lit depuis toujours
  - `class ModelInfo` — Unified model information structure.
  - `designated_locations(infos) -> set` — Les emplacements (résolus) que des entrées découvertes déclarent pour leurs poids :
  - `class ModelRegistry` — Central registry for all WAMA models.

### Détection des DONNÉES PERSONNELLES d'un texte (contrat)

Le contrat de la tâche `pii-detection` (2026-10-28) — `detect_entities(text, language)` rend des passages {start, end, entity, score} au VOCABULAIRE COMMUN (`privacy.entities` : clés de Presidio + identifiants français, libellé d'occultation entre crochets dans la langue du texte). Écrit AVANT les détecteurs ; LIANT dans `TASK_CONTRACTS` ; essayé par le smoke `PIIDetectionBackend`. Chaque détecteur entre dans l'union que Presidio orchestre (`common/privacy`) par un adaptateur — ROADMAP §16.4bis

- **Domicile** : `wama/common/backends/pii_detection_base.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.4bis](../construction/suivi/ROADMAP.md)
- **Module** : Contrat de la tâche `pii-detection` — les DONNÉES PERSONNELLES d'un texte, par passage.
- **API publique** (1) :
  - `class PIIDetectionBackend(BaseModelBackend)` — Repère les données personnelles d'un texte — un modèle `pii-detection` du catalogue.

### Détection par un ensemble de modèles

L'UNION des documents `detections` de plusieurs détecteurs, quelle que soit leur famille (2026-10-10) : les modèles ultralytics ensemble par `Anonymize`, chacun des autres par SON backend (porte `backend_instance_for_key`). Un détecteur image par image n'écrit que `detect_frames` : la boucle sur le média est commune (`FrameDetectionBackend` — SAM3, EgoBlur, RT-DETR). Consommé par l'anonymizer et par le banc de rappel (`bench --task detect-recall`), qui mesure par le MÊME chemin. L'union (`union_of_versions`, suivi commun compris) est la sous-fonction de FUSION du type « détections » (2026-12-21, inscrite par `common/apps.py`) : l'ensemble la tire du registre, comme l'étape « Meilleure version » pour les variations d'un média

- **Domicile** : `wama/common/services/detection_ensemble.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : Détection par un ENSEMBLE de modèles — l'union de leurs documents `detections` (2026-10-10).
- **API publique** (5) :
  - `engine_of(model_key: str) -> str` — Le moteur DÉCLARÉ au catalogue — la lecture commune (`backends.manager.engine_of`).
  - `class DetectorSet` — Les détecteurs d'un ensemble, CHARGÉS UNE FOIS puis appliqués média par média
  - `union_of_versions(versions: dict, order) -> dict` — La sous-fonction de FUSION du type « détections » (`fusion_process.register_fusion`, inscrite par
  - `route_concepts(concepts, *, cover, open_model_key: str='') -> dict` — Le ROUTEUR de concepts (2026-11-24, `ROADMAP §17quater` A.2, décision de Fabien : « ce sont
  - `detect_with_models(models, *, user=None, source_dir=None, destination_dir=None, **kwargs) -> dict` — Le document `detections` de l'ENSEMBLE `models` sur UN média — `DetectorSet` à usage

### Exploitation — relancer, contrôler, depuis WAMA

La page « Exploitation » (`common:operations`, administrateurs) rassemble ce qui fait TOURNER WAMA et ce qui le CONTRÔLE (2026-11-14, `ROADMAP §31.1`) : les processus à relancer (`service_supervision.processes_overview`, brique `wama-processes.js` — sortis de la page des modèles), les OPÉRATIONS déclarées (`OPERATIONS` : une commande de `manage.py` aux arguments FIGÉS, au plus un argument libre borné par une expression régulière — contrôles de la doc, des manifestes, de la conformité, test ciblé, et gestes d'exploitation comme le remontage des dossiers connectés de tous les comptes, `remount_shares`, 2026-12-16) et les derniers rapports nocturnes (`nightly_tests.recent_reports`). La page n'exécute rien : une opération est une tâche de fond du serveur de développement (`dev_run_operation`, que l'assistant appelle aussi), relayée par `mcp_client` — le serveur web n'importe jamais les outils de développement

- **Domicile** : `wama/common/operations.py` · **doc** : [docs/construction/suivi/ROADMAP.md §31.1](../construction/suivi/ROADMAP.md)
- **Module** : Les OPÉRATIONS d'exploitation de WAMA — ce qu'un administrateur lance depuis la page « Exploitation » (`common:operations`) ou par l'assistant (`dev_run_operation`), au lieu d'ouvrir un terminal (2026-11-14, `ROADMAP §31.1`, demande de Fabien : « certaines fonctions pourraient être intéressantes à exécuter depuis WAMA, comme les tests, check_docs »).
- **API publique** (3) :
  - `job_row(job: dict, prefix: str) -> dict` — La tâche d'une opération telle que la page la montre : le LIBELLÉ de son opération (sa clé
  - `operations() -> list` — Les opérations, dans l'ordre déclaré : `[{'key', 'label', 'icon', 'description', 'argument'}]`
  - `command(key: str, argument: str='') -> list` — Les arguments de `manage.py` pour l'opération `key` — `ValueError` (lisible) pour une

### Exécuteur multi-venv — la glu dans le service de l'environnement de son modèle

Multi-venv, marche 7 (2026-12-07). L'environnement d'un modèle se DÉRIVE (`model_environments` : le premier environnement d'exécution, la référence d'abord, qui porte les `REQUIRED_PACKAGES` de son backend et, quand son moteur est la librairie dont son snapshot nomme les classes, l'une d'elles — aligné sur les modèles, rien ne se déclare sur un backend) ; les modèles d'un environnement (`environment_models`) font sa pile et la sonde de sa construction ; un modèle que rien ne porte encore va dans l'environnement déclaré, pas encore construit, qui porte une librairie de son backend (`awaited_environment`) : il y attend la construction en cours, sinon échoue en le disant et les ADMINISTRATEURS sont prévenus, notification et e-mail (`_announce_unbuilt`, décision de Fabien du 2026-12-08 : construire reste leur geste). Quand ce n'est pas celui du processus (`model_environment`), le squelette des tâches garde tout ce qui ORDONNANCE (file, attente de la carte, tâche déclarée au gouverneur, lignes, re-livraison, durée max — un chargement fait là-bas lui est relayé, `Job.load_s`) et envoie seulement la GLU du process qui emploie le modèle de la card au service de cet environnement (`run_glue`, par le contrat long), avec son contexte reconstruit (lancement, photo, mémoire) ; sa progression est rejouée par le worker (part de barre, écriture de l'app) ; ⏹ et la relance de l'élément l'arrêtent, une attente là-bas (ou un environnement en construction) est une attente ici. Conditions d'une app : passer `model_key` au squelette, ne rien garder du lancement dans la mémoire du processus (`ctx.remember`). Le service (`common/environment_service/service.py`, un module pour tous) fait `django.setup()` : même base, même cache, même gouverneur ; il est tenant de ses modèles et sert leur `SERVED_BY` dérivé. Sa clé, son port et sa source se dérivent de `WAMA_ENVIRONMENTS` (bash et Python, aucune liste de plus). La porte commune refuse d'instancier le backend d'un modèle hors d'un environnement qui le porte (`IsolatedElsewhere`)

- **Domicile** : `wama/common/services/environment_runner.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : L'EXÉCUTEUR multi-venv (marche 7) : la glu d'un process dont le modèle s'exécute dans un AUTRE environnement s'exécute dans le service de cet environnement.
- **API publique** (7) :
  - `class IsolatedElsewhere(RuntimeError)` — Le modèle s'exécute dans un autre environnement : son backend ne s'instancie pas ici.
  - `model_environments(row, entries=None, environments=None, executor=None) -> list` — Les environnements d'exécution (`service_supervision.executing_environments`, la référence
  - `environment_models(environment: str, environments=None) -> list` — `[(ligne de catalogue, classe de backend)]` des modèles qui s'exécutent dans `environment` —
  - `awaited_environment(row, entries=None) -> str` — L'environnement qu'ATTEND le modèle de `row` ('' : aucun) — un environnement secondaire qui a
  - `model_environment(model_key: str) -> str` — L'environnement AUTRE où s'exécute le modèle `model_key` — le premier de `model_environments`
  - `run_glue(environment: str, glue, item, ctx) -> dict` — Exécute `glue(item, ctx)` dans le service de `environment` et rend son retour — l'appel du
  - `glue_handler(payload: dict, job) -> dict` — Le traitement `glue` du service d'un environnement : l'élément relu, la glu importée, appelée

### Indice de qualité a priori

Ordonne les modèles autrement que par la taille (params totaux — un MoE vaut ses totaux, MESURÉ par le calibrage sur les notes sourcées, `characteristics_calibration`, 2026-12-23 —, contexte, quantif.) ; la FICHE STRUCTURELLE d'un modèle se lit par `structural_fiche`. DÉFAUTS MESURÉS (2026-10-28) : une mesure sans référence qui prend un modèle en défaut (même entrée, mêmes réglages qu'un autre modèle) le PROPOSE (`propose_defect`), un administrateur valide, le défaut vit sur la ligne du catalogue (manifeste `model`, `quality.defect`) — GRISÉ au select avec sa raison et sorti du tirage automatique, comme un modèle sans backend

- **Domicile** : `wama/model_manager/services/model_quality.py`
- **Module** : Indice de qualité A PRIORI d'un modèle — pour choisir autrement que « le plus gros qui tient ».
- **API publique** (9) :
  - `params_in_billions(label: str) -> float | None` — '36.0B' → 36.0 · '8.0B' → 8.0 · '' → None. Tolère 'M' (millions).
  - `apriori_quality_index(*, params_b: float | None, context_length: int | None=None, quantization: str='', params_active_b: float | None=None) -> float | None` — Indice a priori, croissant avec la capacité. None si le signal principal manque.
  - `declared_prior(model_key: str) -> float | None` — L'indice a priori DÉCLARÉ pour ce modèle (`DECLARED_PRIORS`), None sinon.
  - `declared_defect(model) -> tuple[str, str] | None` — (libellé court, raison) du défaut MESURÉ et VALIDÉ que la ligne du catalogue porte
  - `defect_evidence(model_key: str) -> list` — Les cas où une mesure sans référence prend `model_key` en défaut : sur le MÊME audio (son
  - `propose_defect(model_key: str)` — PROPOSE à un administrateur le défaut que les mesures établissent pour `model_key` — un
  - `active_params_b(params_b: float | None, total_experts, active_experts) -> float | None` — Paramètres réellement activés par jeton, en milliards — axe de COÛT, pas de qualité.
  - `structural_fiche(model) -> dict` — La fiche structurelle d'un modèle : `{params_total_b, params_active_b, experts_total,
  - `characteristics_calibration(obs) -> list` — Par (famille, échelle) assez peuplée : `{family, scale, models, moe, slope, r2: {k: R²},

### Installation de modèles

Pipeline accept→download→register : télécharge au bon endroit puis enregistre au catalogue. UNE route depuis l'extérieur, `request_install` (bouton, assistant, `pull_model <clé|org/dépôt|nom Ollama>` — un nom se PROPOSE d'abord (`seed_hf_search`, `seed_ollama_candidate` ; la recherche par nom de la page et de l'assistant lit les deux, `seed_named_search`, 2026-12-04) —, marcheur d'app `install_requirements` ; garde d'espace disque, tâche Celery, journal — seule à appeler `dispatch_install`) ; `AIModel.is_installable` en dit la règle à la page. Un pilote INTERNE (`install_from_spec`), un par source : ollama, hf, yolo, github (poids d'une VERSION GitHub, tag exact + empreinte épinglée, disposition calquée sur HF, 2026-10-07), files (les fichiers qu'une app DÉCLARE, chacun avec son ORIGINE parmi les sources déclarées — dépôt du Hub figé au commit, version GitHub, adresse fixe d'une source « poids » — taille et empreinte épinglées, 2026-10-11 : CodeFormer, MuseTalk, enhancer, Face Analyzer, DeepFace le 12/10, MuScriptor le 16/10 — le jeton d'un dépôt du Hub à accès contrôlé n'est envoyé qu'aux origines `huggingface` ; la désinstallation retire ces fichiers-là seulement, `remove_declared_files`) ; `download_asset` = le téléchargement contrôlé commun aux pilotes à fichier (empreinte d'un fichier en place : `provenance.sha256_of`). L'EMPREINTE de ce qu'un pilote pose se vérifie QUELLE QUE SOIT LA SOURCE (2026-11-05) : épinglée (files, github), publiée par le Hub pour la révision tirée (hf, `verify_hf_snapshot` — sha256 d'un fichier LFS, blob git des autres ; la librairie ne contrôlait que la taille), publiée par l'API GitHub pour l'asset de la version (yolo, `prospector.published_asset`), vérifiée par le démon (ollama) — et le levier B d'`hf_weights` quand il télécharge ; le résultat le dit (`verified`), le journal des installations le garde et l'assistant le dit (`install_history.verified_text`). Dépôt à ACCÈS CONTRÔLÉ (`AIModel.gated`) : le jeton est celui du compte qui lance (`api_keys.download_token`), sinon celui de l'instance (`HF_TOKEN`, `.env`). Route `library` (`install_library`) : PyPI par nom, pin exact — refuse URL, `git+`, `file:`, `-e` et contrainte lâche, sauf ORIGINE FIGÉE déclarée (`install.origin`, 2026-12-08 : dépôt GitHub à un commit, roue d'une version GitHub à son empreinte, index d'une source déclarée — `library_origin_error`, vérifiée après pip par `origin_mismatch`) ; `constraints.pip` (pins passés par `-c`) et `constraints.no_deps` (installer SANS les dépendances quand leur résolution déplacerait le venv, 2026-10-01 ; pendant backend : `PIP_NO_DEPS`) ; voie VENDOR pour un dépôt épinglé au commit ; depuis la page des librairies et l'assistant, un seul corps (`request_library_action`, 2026-11-08) dispatche les mêmes pilotes en tâche — simuler, installer (la demande d'un administrateur pose l'allowlist), retirer. LE VENV NE SE DÉPLACE PAS PAR RICOCHET (2026-12-02) : l'exécuteur unique (`pip_install_packages`) SIMULE avant d'installer et refuse ce qui déplacerait un paquet déjà installé, en nommant le remède (`moved_refusal`), ou romprait une exigence qui tient (`rupture_refusal`, 2026-12-08) ; après pip, les modules COMPILÉS de la distribution s'importent dans l'environnement (`probe_compiled`, 2026-12-09) ; « réinstaller » réécrit la version déclarée, seule, reconstruite sans le cache de pip (`build_options`, et `constraints.build_isolation` pour une source construite contre l'environnement) ; le rôle `librarian` pose `no_deps` ou les versions figées d'après la même simulation (`settle_library_constraints`) — et, pour une librairie qui APPORTE des paquets, les versions installées gardées avant tout environnement neuf (`settle_brought_first`, 2026-12-24) : ce qu'elle apporte au `requires` de son enveloppe, installé d'abord (`install_required_libraries`), sauf un paquet dont les modules sont déjà fournis sous un autre nom (`published_modules`, `library_index.module_present`). PAR ENVIRONNEMENT (2026-12-06) : chaque pilote nomme son venv (`environment=`, la référence par défaut, jamais celui du processus), agit avec SON Python et lit SES distributions (`library_index.environment_version`, sans lancer son Python — un venv Windows se lit, ne s'écrit jamais : `environment_action_refusal`) ; une librairie que la référence ne peut pas accueillir se déclare dans un environnement à part (`install.environments`, `environment_answer` MESURÉ), que « Valider » ajoute à `WAMA_ENVIRONMENTS` ; le registre garde une ligne et la version par environnement (`Library.environment_specs` / `installed_versions`, et l'environnement où elle vit, `home_environment`, que visent installer, retirer et la page) ; installer dans un environnement pas encore construit le CONSTRUIT (`environment_builder` : photo du principal par liens durs, scripts réécrits, pile figée `local_build_pins`, librairies déclarées avec leurs consignes `library_pip_options` et sous les verrous de la route, une construction à la fois, patches, sonde `probe_environment`). AUCUNE DÉRIVE (`AGENTS.md`, 2026-10-16) : rien ne télécharge un poids ni ne lance pip à côté — contrôle `tests_install_route` (appels nommés, pip, et depuis le 2026-11-06 tout corps de réponse écrit dans un fichier), budget des dérives existantes qui ne peut que descendre. Une ligne de poids YOLO OFFICIEL (origine `github:ultralytics/assets`) se dérive au pilote `yolo` (`spec_for_catalog_row`, 2026-11-06 : les lignes de l'anonymizer n'avaient aucun geste « Installer »). L'ANATOMIE est complète ou refusée (2026-11-06) : chaque poids de ce que l'installation apporte est réclamé par un composant, reconnu comme variante, ou écarté avec sa raison (`composition.excluded`) — `anatomy_gaps`, joué avant de tirer, au « Valider » d'une proposition (`ManifestKind.confront`) et par `check_model_completeness`. Les options d'installation disent ce qui TOURNE ici et la recommandation (la plus précise qui tient sur la carte), pour la page et l'assistant ; une désinstallation retire des choix des apps (option cochée), une MISE À JOUR installée succède à l'ancienne version partout où elle était choisie (`succession.py`, 2026-10-29) ; le MÊME modèle sous une autre clé (un poids renommé, 2026-11-06) y emporte aussi ses mesures et ses faits déclarés (`rekey`). L'AVANCEMENT (2026-11-06) : une mesure pour tous les pilotes (`InstallMeter`) — octets comptés par `download_asset`, dossier `blobs/` mesuré pendant `snapshot_download`, `completed/total` d'Ollama —, rapportés au poids de la garde d'espace (`install_weight_gb`), publiés avec l'événement de l'installation. La REPRISE d'une panne passagère de la source (2026-11-17, `network_retry`) dans chaque pilote ; et la FIN d'une installation dit ce qui reste à faire pour que le modèle serve (`integration_steps` ← `tool_api.plan_model_integration`) — au journal, à la notification et au message de la page. LA ROUTE ENTIÈRE d'un modèle (2026-12-03, `tool_api.MODEL_ROUTE`) : poids, manifeste, librairie du moteur, backend, essai du backend, app — le plan rend chaque étape avec son état (`route`) et ce qui reste dû (`remaining`), dit AVANT le clic « Installer », à la fin d'une installation, après un « Valider », par le marcheur d'app (`not_usable`) et par la chaîne « dépôt → app » sur son brouillon (`requirements_left`) ; un rôle lancé sur un modèle reçoit sa clé exacte (`dev_tools.catalog_argument`). Les BESOINS d'une app (2026-12-04, `app_needs`) : chaque sélecteur de modèle qu'elle déclare, et le modèle EN PLACE qui y répond — un modèle ne s'installe pour une app que là où rien ne répond, un par sélecteur

- **Domicile** : `wama/model_manager/services/model_installer.py`
- **Module** : Pipeline accept→download→register — installation de modèles dans WAMA.
- **API publique** (94) :
  - `pull_ollama_model(name: str, timeout: int=1800, progress=None)` — Télécharge un modèle Ollama via le démon LOCAL (`POST /api/pull`, stream).
  - `delete_ollama_model(name: str, timeout: int=60) -> dict` — Désinstalle un modèle Ollama (`DELETE /api/delete`) — libère sa place sur le volume.
  - `retrying(call, label: str, meter=None)` — `call()` repris après une panne PASSAGÈRE de la source (`network_retry.with_retries` : deux
  - `pull_hf_model(repo_id: str, category: str, family: str | None=None, dry_run: bool=False, allow_patterns=None, meter=None, token=None)` — Télécharge un modèle HuggingFace DANS LE BON DOSSIER (catégorie WAMA) via l'API officielle
  - `verify_hf_snapshot(repo_id: str, snapshot, *, token=None) -> dict` — Chaque fichier d'un snapshot du Hub confronté à ce que le Hub PUBLIE pour cette révision :
  - `published_mismatches(root, files, published) -> tuple` — `([(chemin, raison)], [fichiers inconnus])` : chaque fichier reçu `(chemin relatif, taille)`
  - `duplicate_weight_files(files) -> list` — Fichiers de poids à NE PAS tirer parce que leur jumeau `.safetensors` existe — même
  - `format_duplicates(repo_id: str) -> list` — Les jumeaux de format d'un dépôt HF — un appel HTTP, la règle vient de
  - `weight_for_spec(spec: dict)` — Poids en Go de ce qu'un descripteur d'installation va TIRER, ou None si indéterminable.
  - `components_of_files(files, *, composition=None, allow_patterns=None) -> dict` — Poids PAR COMPOSANT d'un inventaire de fichiers — dérivation PURE, aucun réseau.
  - `anatomy_gaps(files, composition) -> dict` — Ce que l'anatomie DÉCLARÉE laisse de côté d'un inventaire — dérivation PURE, aucun réseau.
  - `engine_read_weights(files, composition) -> dict` — `{poids: (nom lu, 'fichier:ligne')}` — les poids de l'inventaire qu'aucun composant ne
  - `anatomy_error(gaps) -> str` — Le refus que disent les trous d'une anatomie (`anatomy_gaps`) — '' si elle est complète.
  - `anatomy_inventory(model)` — Les fichiers que l'anatomie d'une ligne doit décrire : ceux que son installation APPORTE —
  - `components_for_spec(spec: dict, *, files=None) -> dict` — Poids par composant de ce qu'un descripteur désigne — `{}` si indéterminable.
  - `yolo_task_of(name: str) -> str` — Tâche (`ModelTask`) d'un poids YOLO, déduite du suffixe de son nom — `detect` par défaut.
  - `pull_yolo_weights(name: str, timeout: int=600, dry_run: bool=False, meter=None)` — Télécharge des poids YOLO OFFICIELS (assets GitHub Ultralytics, URL stable
  - `github_release_error(ref) -> str | None` — Motif de refus d'une version désignée `owner/repo:tag`, ou None (pur, aucune I/O).
  - `github_spec_error(spec: dict)` — Motif de refus d'un descripteur `github`, ou None — pendant de `vendor_spec_error`.
  - `github_asset_url(spec: dict) -> str` — Adresse de téléchargement de l'asset, dérivée de la source déclarée `github` (comme
  - `github_release_dir(spec: dict) -> str` — Dossier du modèle : `<catégorie>/<famille ou tag>/github--owner--repo/<tag>`.
  - `pull_github_asset(spec: dict, timeout: int=600, dry_run: bool=False, meter=None) -> dict` — Télécharge l'asset d'une version GitHub DANS LE BON DOSSIER (cf. l'en-tête du pilote).
  - `declared_origin_error(origin) -> str | None` — Motif de refus de l'ORIGINE d'un fichier déclaré, ou None (pur, aucune I/O).
  - `declared_files_error(spec: dict) -> str | None` — Motif de refus d'un descripteur `files`, ou None — pur : l'installation et la pesée
  - `declared_file_url(origin: dict) -> str` — Adresse d'un fichier déclaré, DÉRIVÉE de sa source déclarée — jamais écrite en dur.
  - `library_origin_error(origin) -> str | None` — Motif de refus de l'ORIGINE déclarée d'une librairie pip (`install.origin`), ou None — vide
  - `origin_requirement(spec: str, origin) -> tuple` — `(exigence, options)` que pip reçoit pour installer `spec` depuis son ORIGINE déclarée —
  - `origin_mismatch(dist, origin) -> str` — '' quand la distribution INSTALLÉE (objet `importlib.metadata`) vient de l'origine déclarée
  - `probe_compiled(dist: str, environment: str='') -> str` — '' quand les modules COMPILÉS de la distribution installée s'importent dans `environment`
  - `declared_files_present(install_dir, files) -> bool` — Tous les fichiers déclarés sont-ils à leur place ? (présence, sans relire l'empreinte —
  - `remove_declared_files(model, include_shared: bool=False) -> dict` — Le pendant de `pull_declared_files` pour la désinstallation : retire EXACTEMENT les
  - `pull_declared_files(spec: dict, timeout: int=600, dry_run: bool=False, token: str | None=None, meter=None) -> dict` — Les fichiers qu'une app DÉCLARE, posés SOUS son dossier (`target_dir`), chacun tiré de
  - `class InstallMeter` — L'AVANCEMENT d'une installation : ce qui est reçu, rapporté au poids attendu (2026-11-06).
  - `download_asset(url: str, target: str, *, timeout: int=600, min_bytes: int=0, sha256: str='', size: int=0, proxies=None, headers=None, meter: InstallMeter=None)…` — Télécharge UN fichier publié (asset de version GitHub…) vers `target`, sans jamais laisser
  - `register_after_install()` — Re-synchronise le catalogue `AIModel` pour que le modèle fraîchement installé apparaisse.
  - `replaced_model(cand)` — (nom Ollama de l'ancien modèle, espace qu'il rendra en Go) pour un candidat successeur,
  - `disk_space_guard(ref: str, *, reclaim_gb: float=0.0, force: bool=False, needed_gb: float | None=None)` — Refuse une installation qui saturerait le volume. Retourne None si l'installation peut
  - `similar_model_keys(key: str, limit: int=3) -> list[str]` — Les clés du catalogue (propositions comprises) qui désignent le MÊME dépôt ou le même nom
  - `variant_owner_keys(repo: str) -> list[str]` — Les propositions dont `repo` est une VARIANTE quantisée (`prospect.quant_variants`) — la clé
  - `install_weight_gb(row)` — Le poids en Go de ce que l'installation de `row` va TIRER, ou None — un seul calcul pour la
  - `request_install(model_key: str, *, force: bool=False, variant_ref: str='', variant_file: str='', user=None, via: str='') -> dict` — DEMANDE d'installation par CLÉ — corps unique du geste « Installer » : choix de variante,
  - `dispatch_install(task, row, *, user_id=None, via='')` — SEUL point de dispatch des deux tâches d'installation : ouvre l'événement DATÉ du journal,
  - `install_candidate(cand, meter=None, token=None, owner=None) -> dict` — Séquence d'installation d'un CANDIDAT de prospection Ollama — corps unique, appelé par
  - `weights_dir_of(model, index: dict | None=None) -> Path | None` — Dossier des POIDS d'une ligne de catalogue installée, ou None s'il ne se désigne pas.
  - `rows_depending_on(model, target: Path, index: dict | None=None) -> tuple[list, list]` — Les AUTRES lignes installées que retirer `target` toucherait — `(sharing, dependents)`.
  - `withdraw_from_choices(rows, stamp: str, *, by: str='', superseded_by: str='') -> list` — Retire ces lignes des CHOIX des applications : `is_available=False` + `exclusion` datée,
  - `keep_out_of_choices(keys) -> list` — Les lignes RETIRÉES DES CHOIX que la route réinstalle comme DORSALE d'un autre modèle le
  - `restore_withdrawn(keys, *, explicit: bool=False) -> list` — Rend aux choix des applications les lignes qu'une DÉSINSTALLATION en avait retirées — appelé
  - `uninstall_model(model_key: str, include_shared: bool=False, via: str='', withdraw: bool=True) -> dict` — DÉSINSTALLE un modèle du catalogue : retrait des POIDS uniquement, jamais du backend
  - `forget_in_corpus(model_keys, lifted: tuple=()) -> None` — Le corpus de manifestes SUIT la désinstallation, comme il suit l'installation
  - `returns_by_proposal(model) -> bool` — Cette ligne ABSENTE ne revient-elle que par sa PROPOSITION ? — une ligne Ollama retirée, que
  - `spec_for_catalog_row(model) -> dict | None` — Spec d'installation DÉRIVÉ d'une ligne de catalogue non téléchargée — le geste « Installer »
  - `patterns_from_composition(composition) -> list | None` — `allow_patterns` DÉRIVÉS d'une `composition` déclarée (manifeste `model`,
  - `install_owner(user_id)` — À qui revient un modèle que l'installation fait NAÎTRE (`ROADMAP §29` étape 3, décision de
  - `install_from_spec(spec: dict, token=None, owner=None, meter=None) -> dict` — Point d'entrée UNIQUE d'installation — DESCRIPTEUR déclaratif au lieu de mécanismes
  - `record_provenance(spec: dict, res: dict, owner=None) -> dict` — Après un téléchargement réussi : sync du catalogue, puis provenance des lignes apparues.
  - `integration_steps(keys) -> list` — Ce qui reste à faire pour que chaque modèle installé SERVE, dit à qui l'a installé
  - `queue_benchmarks(res: dict, appeared_keys) -> None` — Met en file le BANC TIERS des modèles qu'on vient d'installer (2026-10-10).
  - `pip_spec_error(spec: str)` — Motif de refus d'un spécificateur pip, ou None s'il passe les verrous syntaxiques.
  - `pip_constraint_errors(constraints) -> list` — Motifs de refus des contraintes pip — mêmes verrous qu'un spécificateur.
  - `pip_install_packages(packages, timeout: int=1800, no_deps: bool=False, constraints=None, environment: str='', origin=None, reinstall: bool=False, build_isolati…` — Installe des paquets pip dans l'ENVIRONNEMENT `environment` (celui de référence par défaut —
  - `run_pip_install(python, pkgs, *, no_deps: bool=False, constraints=None, timeout: int=1800, options=()) -> dict` — LE `pip install` de la route, avec le Python `python` : `{ok, written, error}`. Les verrous
  - `simuler_installation(spec, timeout: int=300, constraints=None, no_deps: bool=False, environment: str='', floors=None, origin=None, reinstall: bool=False, build…` — Ce qu'une installation ENTRAÎNERAIT — `pip install --dry-run`, LECTURE SEULE.
  - `release_defines(dist: str, version: str, names, timeout: int=900) -> dict | None` — `{classe: bool}` — la roue PUBLIÉE de `dist==version` DÉFINIT-elle chacune des classes `names`
  - `archive_modules(archive) -> frozenset` — Les modules de TÊTE qu'une archive publiée installerait : une roue, par son `top_level.txt`,
  - `published_modules(dist: str, version: str, timeout: int=900)` — Les modules de tête que `dist==version` installerait (`archive_modules` de son archive
  - `moved_packages(simulation: dict, spec: str='') -> list` — Les paquets DÉJÀ installés qu'une installation simulée DÉPLACERAIT (`retrogradations` de
  - `moved_refusal(simulation: dict, spec: str='') -> str` — Le REFUS d'une installation d'après sa simulation, ou '' : la simulation a échoué (pip ne
  - `simulated_ruptures(simulation: dict, environment: str='', measured=None, accepted=None) -> list` — Les exigences que l'installation simulée ROMPRAIT et que `environment` ne rompait pas déjà
  - `supplied_ruptures_excepted(ruptures, spec: str, required_keys) -> list` — `ruptures` (`simulated_ruptures`) moins les exigences de la librairie de `spec` ELLE-MÊME que
  - `rupture_refusal(ruptures) -> str` — Le REFUS d'une installation qui romprait des exigences (`simulated_ruptures`), ou ''.
  - `new_environment_name(spec: str) -> str` — Le nom d'un environnement neuf pour la librairie de `spec` (sa distribution, en
  - `environment_needs(environment: str) -> list` — Les distributions qui DOIVENT fonctionner dans `environment` parce que des MODÈLES y
  - `settle_environment_stack(specs, needed=(), environment: str='') -> dict` — La PILE d'un environnement : tout ce que sa construction écrira, MESURÉ — jamais deviné
  - `environment_answer(spec: str, reference_simulation: dict) -> dict` — L'ENVIRONNEMENT à part pour une librairie que celui de référence ne peut pas accueillir sans
  - `shadowed_brought(first: dict, brings: list, environment: str) -> dict | None` — Les paquets que la librairie APPORTE (`brings`, la ligne « Would install ») dont TOUS les
  - `settle_brought_first(spec: str, first: dict, brings: list, environment: str, said: str, shadowed: dict | None=None) -> dict` — La librairie APPORTE des paquets neufs ET en déplacerait d'installés : garder les installés,
  - `settle_library_constraints(spec: str, environment: str='') -> dict` — Les contraintes qu'il FAUT à une librairie pour s'installer sans déplacer le venv —
  - `build_options(reinstall: bool=False, build_isolation: bool=True) -> list` — Les options de CONSTRUCTION que pip reçoit — les seules que la route sait passer, jamais une
  - `library_build_isolation(lib) -> bool` — `constraints.build_isolation` d'une librairie du registre (vrai par défaut — cf.
  - `library_pip_options(lib) -> tuple` — `(constraints, no_deps)` d'une librairie du registre, tels que `pip install` les reçoit —
  - `install_library(key: str, apply: bool=False, via: str='', environment: str='', progress=None, reinstall: bool=False) -> dict` — Installe UNE librairie depuis son registre (`common.models.Library`) — la JONCTION
  - `library_requirers(key: str, dist_name: str='', environment: str='') -> dict` — Qui a encore BESOIN de la librairie `key` (distribution `dist_name`, la clé par défaut) :
  - `uninstall_library(key: str, apply: bool=False, via: str='', environment: str='') -> dict` — DÉSINSTALLE une librairie du registre — le pendant d'`install_library` (2026-10-23, demande de
  - `library_action_running(key: str)` — L'avancement du geste EN COURS sur la librairie `key` (None : aucun) — la garde qui fait
  - `busy_reason(key: str) -> str` — Pourquoi une DÉCISION sur la librairie `key` doit attendre ('' : rien) : un geste en cours
  - `request_library_action(key: str, action: str, *, user=None, via: str='', environment: str='') -> dict` — DEMANDE d'un geste sur une librairie du registre — corps UNIQUE du bouton de la page des
  - `library_action_state(key: str) -> dict` — Où en est le dernier geste sur la librairie `key` : l'état que sa tâche a publié (`state`
  - `app_needs(manifest, user=None) -> list` — Les BESOINS de modèle d'une app et ce qui y répond DÉJÀ (2026-12-04).
  - `due_models(manifest, needs) -> list` — Les modèles que l'app attend POUR FONCTIONNER, dans l'ordre de son manifeste : un par besoin que
  - `requirements_left(manifest, user=None, needs=None) -> list` — Ce qui reste à faire pour que ce qu'une app REQUIERT serve — une entrée par chose DUE
  - `ask_administrators_to_install(key: str, why: str, like=None) -> int` — Prévient les administrateurs qu'une LIBRAIRIE attend leur geste : celui qui en a besoin n'a pas
  - `install_requirements(app_key: str, apply: bool=False, *, manifest=None, user=None) -> dict` — Le MARCHEUR d'app (« application = modèles + librairies ») : lit ce que l'app REQUIERT
  - `requirements_said(res: dict) -> list` — Une ligne par chose que le marcheur vient de demander ou qui reste due, en clair — la commande,

### Journal des installations

Date chaque installation et désinstallation (modèle, librairie) avec son issue et sa VOIE (model manager, assistant, marcheur d'app, ligne de commande), aux points uniques de la route ; couche « Installations » du calendrier, inscrite par `register_instance_layer` — une installation en cours y a sa fin PRÉVUE par le débit observé. Depuis le 2026-11-06, l'événement est l'ÉLÉMENT suivi d'une installation : sa ligne (`progress_row` — la card du model manager, l'échange de l'assistant, famille `model_manager` de `job_families`) et sa fin notifiée à qui l'a demandée (`notify_end` → `notify_job_end`). L'événement porte sa tâche dès l'envoi (`set_task`) et DÉCLARE sa clôture (`InstallEvent.close_interrupted`) : une installation dont le worker meurt est soldée par la réconciliation commune, sa fin et son motif écrits par le journal. Best-effort : n'échoue jamais une installation

- **Domicile** : `wama/model_manager/services/install_history.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md](../construction/ia/WAMA_MEMORY.md)
- **Module** : Journal DATÉ des installations — l'écriture (`opened`/`record`) et la couche du calendrier.
- **API publique** (19) :
  - `verified_text(detail) -> str` — Ce que dit `detail['verified']`, en une phrase — '' quand rien n'a été vérifié ou que la
  - `integration_text(detail) -> str` — Ce qui reste à faire pour qu'un modèle installé SERVE (`detail['integration']`,
  - `opened(kind, key, *, name='', action='install', via='')` — Ouvre un événement `RUNNING` ; le bloc remplit `outcome` avec le résultat du driver.
  - `record(kind, key, *, name='', action='install', via='', result=None, started_at=None)` — Un événement déjà TERMINÉ (désinstallation : un geste court et synchrone).
  - `class Outcome(dict)` — Le résultat que le bloc d'une installation remplit (`opened`, `resumed`), et l'événement
  - `open_event(kind, key)` — L'événement OUVERT le plus récent de cette clé (une demande que la tâche reprendra, ou une
  - `queued(kind, key, *, name='', via='')` — Ouvre l'événement AU DISPATCH, avec sa voie — la tâche le reprendra (`resumed`).
  - `set_task(event_id, task_id) -> None` — La tâche Celery qui exécutera l'événement, posée à l'ENVOI (2026-11-06) — la paire
  - `close_interrupted(event_id, message: str) -> None` — Clôt en échec une installation que sa tâche ne finira pas (worker mort) — la clôture que
  - `resumed(kind, key, *, name='')` — Reprend, dans la tâche, l'événement ouvert au dispatch (ou en ouvre un sans voie).
  - `title(row) -> str` — « Installation : <nom> » — l'intitulé d'un événement, au calendrier comme dans l'échange de
  - `live_state(row) -> dict` — L'avancement publié par la tâche de CET événement, {} sinon (pas encore pris en charge,
  - `progress_row(row, now=None) -> dict` — La ligne de suivi d'UNE installation, au contrat de `tool_api.job_progress` (la ligne d'une
  - `running_rows(user) -> list` — Les installations OUVERTES — en cours ou en attente — que `user` voit (`job_families`,
  - `job_row(user, pk)` — L'installation n° `pk` pour `user` — None hors de son droit de voir le model manager (la
  - `install_rows(since=None, now=None) -> list` — Les installations de modèles EN COURS ou en attente, et celles FINIES depuis `since` — ce
  - `notify_end(user_id, event_id, name: str, result: dict) -> None` — La fin d'une installation, à QUI L'A DEMANDÉE — par LA fin commune des traitements
  - `effective_state(row, now)` — `(statut, erreur, abandonnée)` d'un événement tel qu'il se DIT — au calendrier et à
  - `calendar_events(start, end)` — Les installations de `[start, end)` — couche de l'INSTANCE (inscrite par `apps.ready`).

### Librairies inutilisées — proposées au retrait ; environnements sans modèle — signalés

Le pendant des modèles inutilisés pour les librairies (multi-venv, étape 5 — accord de Fabien du 2026-12-08) : une librairie INSTALLÉE dans un environnement qui exécute (mesuré dans le venv ; un venv Windows est lu, jamais écrit), ni vendorisée ni du socle, installée depuis un index (une installation git, d'un dossier ou en version locale, la route ne saurait pas la remettre), qu'aucun fichier du code n'importe (`scan_imports`), qu'aucun modèle de cet environnement n'exige par son backend (`environment_models`) et dont aucune distribution installée ni aucun manifeste n'a besoin (`library_requirers`). Marquée chaque semaine (`Library.extra_info['unused']`, par environnement), montrée à la supervision, retirée par la route (`request_library_action` « uninstall ») seulement si un administrateur le valide ; « Garder » la tient hors des propositions 60 jours. Un environnement secondaire dont plus aucun modèle ne fait son premier environnement est SIGNALÉ, sans geste : son retrait toucherait la connaissance de ce qui a fait tourner un pipeline

- **Domicile** : `wama/model_manager/services/unused_libraries.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : LIBRAIRIES INUTILISÉES — celles que plus rien n'exige dans un environnement, PROPOSÉES au retrait ; ENVIRONNEMENTS dont plus aucun modèle n'a besoin, SIGNALÉS (multi-venv, étape 5 — accord de Fabien du 2026-12-08). Le pendant, pour les librairies, des modèles inutilisés (`unused_models`) : la même marque, la même file de supervision, la même décision d'un administrateur.
- **API publique** (12) :
  - `item_id(key: str, environment: str) -> str`
  - `split_item_id(value: str) -> tuple`
  - `update_info(lib_pk, change) -> dict | None` — Réécrit `Library.extra_info` RELU SOUS VERROU : `change(info)` modifie le dictionnaire relu,
  - `put_marks(info: dict, key: str, marks: dict) -> None` — `info[key] = marks`, la clé retirée quand `marks` est vide.
  - `imported_modules() -> frozenset` — Les modules de tête que le code de WAMA importe — résolus ou non vers une distribution du
  - `model_needs(environment: str) -> dict` — `{distribution normalisée: [modèles]}` qu'exigent les backends des modèles dont
  - `evaluate(now=None) -> list` — Le verdict de CHAQUE librairie du registre installée dans chaque environnement où WAMA
  - `blockers_of(lib, environment: str, dist: str='', *, imports=None, needs=None, now=None, platform=None, origin=None) -> list` — Ce qui empêche de proposer le retrait de `lib` de `environment` ([] : rien) — les
  - `unused_environments() -> list` — Les environnements SECONDAIRES construits dont plus aucun modèle ne fait son premier
  - `flag(now=None) -> dict` — MARQUE les librairies proposées au retrait (`extra_info['unused'][environnement]`), retire la
  - `flagged() -> list` — `[(librairie, environnement, marque)]` des propositions en cours.
  - `decide(value: str, accept: bool, user=None, now=None) -> dict` — RETIRE (`accept`) ou GARDE une librairie proposée, `value` = `<librairie>@<environnement>`.

### Mesure interne des modèles

Étage 3 qualité : ce que WAMA a MESURÉ elle-même contre une référence humaine (`ResultEvaluation`), agrégé par modèle — taux de CORPUS, échelle nommée `internal_<métrique>_<protocole>`, sens, rang parmi les modèles mesurés sur les MÊMES références, accumulation dite. RABATTUE À LA LECTURE (jamais écrite au catalogue, `sync_benchmarks` ne peut pas l'effacer) ; premier étage du tri depuis Q3 (2026-10-14, `model_selector._internal_values`). Depuis le 2026-12-01, deux modèles se comparent ITEM par ITEM (`indistinguishable_pairs`, bootstrap apparié de `wama_data.functions.uncertainty`) : de deux modèles indiscernables, le moins coûteux est tiré (`model_selector._without_costlier_twins`). Une mesure dit la capacité qu'elle départage (`requirement`, 2026-12-01) : de plusieurs mesures d'un lot, celle de l'EXIGENCE du tirage compte (les mètres d'une profondeur, l'ordre sinon)

- **Domicile** : `wama/model_manager/services/internal_quality.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : Étage 3 de l'échelle des signaux — la MESURE INTERNE d'un modèle (`WAMA_QUALITE.md §4.1`, ⑧).
- **API publique** (14) :
  - `scale_name(metric: str, protocol: str) -> str`
  - `fold_failed_attempts(kept: dict, attempts: dict, failures, measured: dict, kept_items: dict=None) -> dict` — Le `FAILED_ATTEMPTS_KEY` d'une note après une mesure : celui que la note portait (`kept`, la
  - `evaluation_failures(model_keys=None) -> Dict[str, dict]` — `{model_key: {'items', 'failed_items', 'attempts', 'recovered'}}` — ce que les notes de banc
  - `group_family(family: str, group: str) -> str` — La part de `family` restreinte au groupe `group` (`GROUP_SEP`), '' sans l'une ou l'autre.
  - `sole_family(detail: dict) -> str` — La famille qui range TOUS les items d'une ligne, quand elle est la seule — '' sinon.
  - `usage_tag(usage: str) -> str`
  - `measured_families(min_models: int=2) -> set` — Les familles qu'au moins `min_models` modèles portent dans leur mesure (`FAMILIES_KEY`) —
  - `group_carriers(family: str) -> Dict[str, set]` — `{groupe: {model_key, …}}` — les GROUPES d'items de `family` (`GROUP_SEP` : les paires de
  - `measured_groups(family: str, min_models: int=2) -> list` — Les groupes de `family` (`group_carriers`) qu'au moins `min_models` modèles portent — ceux sur
  - `common_items(members: Dict[str, dict], anchors=()) -> tuple` — `(modèles retenus, noms d'items communs)` d'un ensemble de modèles mesurés dans un même espace
  - `internal_scores(model_keys: Optional[Iterable[str]]=None, family: str='', usage: str='', common: bool=False, anchors=(), group: str='') -> Dict[str, List[dict]]` — Les échelles internes de chaque modèle mesuré : `{model_key: [échelle, …]}`.
  - `item_measures(model_keys: Iterable[str], metric: str, protocol: str, direction: str, family: str='', common: bool=False) -> Dict[str, Dict[tuple, List[float]]]` — Les mesures d'une échelle, ITEM par ITEM : `{model_key: {item: [erreurs, longueur]}}`.
  - `dominance(model_keys: Iterable[str], cost) -> Dict[str, dict]` — Les modèles DOMINÉS du lot — `{clé: {'by', 'measures': [{metric, protocol, items, low,
  - `indistinguishable_pairs(model_keys: Iterable[str], metric: str, protocol: str, direction: str, family: str='', common: bool=False) -> set` — Les paires de modèles que l'échelle ne DISTINGUE pas — `{frozenset({clé_a, clé_b})}`.

### Mise en forme AJUSTÉE d'un document (fond en sections)

Le fond Markdown découpé en sections (règle de la brique `text_sections`, tenue sous V8), un PLAN d'après la part de mots changés par section (`text_metrics`) : un bout de phrase se remplace dans la forme sans modèle, une section très modifiée se remet en forme seule, une structure qui change refait tout. Base = les fichiers de révision GARDÉS + la photo de ce que le process surveille (`ctx.previous_snapshot`) ; repères `data-wama-section` ; réponse de modèle sans « ```html », avec son charset. Montrée au rôle `codegen` pour le process qu'une surface rejoue (2026-10-13)

- **Domicile** : `wama/common/utils/document_sections.py` · **doc** : [docs/construction/suivi/ROADMAP.md §21.5](../construction/suivi/ROADMAP.md)
- **Module** : Le FOND en sections et sa FORME qui en garde les repères — la mise en forme AJUSTÉE d'un document (2026-10-13, `ROADMAP §21.5`). Décision de Fabien : *« remise en forme par section si la section est complètement modifiée, forme réutilisée si seulement un bout de phrase est modifié — la quantité de modifications définit le process d'ajustement »*.
- **API publique** (17) :
  - `split_sections(text: str) -> list` — Les sections d'un texte, sans rien perdre : leur concaténation EST le texte. Jumelle de
  - `plain_text(line: str) -> str` — Le texte LU d'une ligne Markdown, sans sa syntaxe : ce qu'un rendu HTML en affiche.
  - `class SectionChange`
  - `class LayoutPlan`
  - `anchored_sections(soup) -> dict` — `{rang: élément}` des sections repérées d'un HTML déjà analysé (BeautifulSoup).
  - `plan_layout_update(previous_text: str, text: str, previous_html: str, *, ceiling: float=PATCH_CEILING, language: str | None=None) -> LayoutPlan` — Ce que demande le passage de `previous_text` à `text`, quand `previous_html` est la forme
  - `patch_section(tag, old: str, new: str) -> bool` — Reporte dans l'élément `tag` (une section rendue) les changements de TEXTE de `old` à `new`,
  - `section_relayout_messages(index: int, new_text: str, current_html: str, *, style: str='', language: str='') -> list` — Les messages qui demandent au modèle de remettre en forme UNE section, en reprenant la
  - `apply_plan(previous_html: str, plan: LayoutPlan, ask, *, style: str='', language: str='', console=None) -> str | None` — Le HTML ajusté selon `plan` (mode `adjust`), à partir de `previous_html`.
  - `adjust_layout(basis, text: str, ask, *, style: str='', language: str='', console=None) -> str | None` — LE geste d'une glu de mise en forme : le HTML de `text`, AJUSTÉ depuis la dernière mise
  - `full_layout_instruction(text: str) -> str` — La règle à ajouter à la consigne d'une mise en forme COMPLÈTE : les repères de sections
  - `full_layout_messages(text: str, *, style: str='', language: str='', kind: str='') -> list` — Les messages d'une mise en forme COMPLÈTE — le jumeau de `section_relayout_messages` :
  - `finish_document(reply: str, text: str, console=None) -> str` — Le document rendu par le modèle, prêt à écrire : sans le raisonnement ni la clôture de code
  - `extract_document(reply: str) -> str` — Le document d'une réponse de modèle : sans bloc de raisonnement (`<think>`), et sans la
  - `with_charset(html: str) -> str` — `html` déclarant `<meta charset="utf-8">` : un document servi sans jeu de caractères
  - `class LayoutBasis`
  - `adjustment_basis(app_id: str, item, ctx, *, source_field: str, output_field: str) -> LayoutBasis | None` — Le fond et le rendu de la DERNIÈRE mise en forme, pris dans les fichiers de révision gardés

### Mises à jour des librairies — simulées chaque semaine, proposées

La version que PyPI publie (`library_index.published_release`, la lecture que le rôle `librarian` partage) relevée chaque semaine (nuit du vendredi au samedi) pour chaque librairie installée à la version qu'elle déclare dans un environnement qui exécute (non vendorisée ; le SOCLE est simulé, jamais appliqué — `simulation_only`, 2026-12-08), installée depuis un index sous une version publique (`library_index.distribution_origin` : un commit git, un dossier, une archive ou une version locale `+cu128` ne sont pas la suite de ce que PyPI publie), puis SIMULÉE là, avec ses contraintes (`simuler_installation`) : elle entre seule, elle déplacerait des paquets, elle romprait une exigence sans rien déplacer (`library_index.new_ruptures` — sous `no_deps` ou par ce qu'une autre distribution exige d'elle, ce que pip ne relit pas), ou pip ne la résout pas (multi-venv, étape 4 — accord de Fabien du 2026-12-08). Marquée par environnement (`Library.extra_info['update']`), montrée à la supervision et sur la page de son registre — pastille de la tuile, facette « Mise à jour » (`state_label`), gestes de la fiche par la décision de la supervision (2026-12-09) ; « Chercher les contraintes (librarian) » (un administrateur, version qui déplacerait des paquets) y joue la mesure du rôle `librarian` (`settle_library_constraints`) et, si des contraintes la font entrer seule, la rend applicable ; « Mettre à jour » (un administrateur, version qui entre seule) écrit la version et ces contraintes au manifeste, le projette au registre (`ingest.write_back`), l'écrit au corpus (`corpus.write_library`) et l'installe par la route ; « Ignorer cette version » (toute version proposée) la tient hors des propositions jusqu'à la suivante. Une décision attend qu'un geste en cours sur la librairie finisse (`model_installer.busy_reason`). La ROUTE D'UN MODÈLE dont aucun environnement ne porte les classes relève la mise à jour sans attendre samedi (`update_for_classes`, 2026-12-09) : la roue publiée est MESURÉE (`model_installer.release_defines`, `pip download`, gardé par version) dans une TÂCHE DE FOND (`measure_release_classes`, une à la fois par librairie — le plan de la route se lit dans une requête web, il ne fait que lire `classes_update_known` et attendre), et si elle définit une des classes, la même marque, la même ligne, la même décision — la route l'attend

- **Domicile** : `wama/model_manager/services/library_updates.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : MISES À JOUR DES LIBRAIRIES — la version que PyPI publie, SIMULÉE dans chaque environnement où la librairie se déclare, puis PROPOSÉE à un administrateur (multi-venv, étape 4 — accord de Fabien du 2026-12-08 : « ligne mise à jour » de la supervision, « Appliquer » écrit la version au registre et au corpus puis installe par la route).
- **API publique** (17) :
  - `applicable(mark: dict) -> bool` — « Mettre à jour » s'offre-t-il ? — la règle de `decide`, lue par la supervision et la fiche.
  - `state_label(mark: dict) -> str` — Le mot de `UPDATE_STATE_LABELS` d'une marque ; le socle se dit simulé, quel que soit son verdict.
  - `mark_note(mark: dict) -> str` — Ce que dit une marque de mise à jour, à la supervision comme sur la fiche : son verdict, et
  - `item_id(key: str, environment: str) -> str`
  - `split_item_id(value: str) -> tuple`
  - `targets(lib, executing=None) -> list` — `[(environnement, distribution, version déclarée)]` où `lib` pourrait monter — les conditions 1,
  - `verdict_of(lib, distribution: str, version: str, environment: str, measured=None) -> dict` — La route d'installation jouée d'avance pour `distribution==version` dans `environment` :
  - `check(now=None, budget_s: float=SIMULATION_BUDGET_S, release_of=None, keys=None) -> dict` — Le relevé de nuit : MARQUE chaque mise à jour (`extra_info['update'][environnement]`), retire la
  - `classes_update_known(key: str, names) -> dict` — Ce que la base SAIT déjà de la mise à jour de `key` qui porterait les classes `names` — LECTURE
  - `request_classes_measure(key: str, names) -> bool` — Demande la mesure `update_for_classes(key, names)` à une tâche de fond — une seule à la fois par
  - `update_for_classes(key: str, names, now=None, release_of=None) -> dict` — La MISE À JOUR de la librairie `key` qui apporterait des classes qu'aucun environnement
  - `unignored(info: dict, marks: dict) -> dict` — `marks` moins celles qu'un administrateur a IGNORÉES dans `info` (relu sous verrou) : une
  - `pending() -> list` — `[(librairie, environnement, marque)]` des mises à jour relevées.
  - `settle_target(lib, environment: str='') -> tuple` — `(environnement, refus)` de « Chercher les contraintes » sur `lib` : la mise à jour relevée dans
  - `settle(key: str, environment: str='', user=None, now=None) -> dict` — « CHERCHER LES CONTRAINTES (librarian) » d'une mise à jour qui déplacerait des paquets : la
  - `updated_manifest(lib, environment: str, mark: dict) -> dict | None` — Le manifeste de `lib` à la version de `mark` dans `environment` — celui du corpus, sinon son
  - `decide(value: str, accept: bool, user=None, now=None) -> dict` — MET À JOUR (`accept`) ou IGNORE la version proposée, `value` = `<librairie>@<environnement>`.

### Modèles inutilisés — proposés à la désinstallation

Un modèle LOCAL installé que plus rien n'utilise (2026-12-06, demande de Fabien) : aucun choix stocké ne le nomme (`succession.choices_naming`), aucun modèle n'en a besoin (`rows_depending_on`), le tirage « auto » de chaque select d'app le compare sans jamais le retenir (curseurs × budgets simulés, `select_model_id`), aucun usage depuis 60 jours (`AIModel.last_used_at`, relevé par le gouverneur — `seen_models` → `persist_model_usage`). Second motif (2026-12-19) : DOMINÉ — un autre modèle installé de sa tâche fait mieux sur chaque mesure interne partagée, intervalles disjoints (`internal_quality.dominance`), sans coûter plus ; sa raison est dite. Marqué la nuit, montré à la supervision, désinstallé par la route seulement si un administrateur le valide

- **Domicile** : `wama/model_manager/services/unused_models.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : MODÈLES INUTILISÉS — ceux que plus rien n'utilise dans WAMA, PROPOSÉS à la désinstallation (2026-12-06, demande de Fabien : « un mécanisme qui vérifie si un modèle n'est plus utilisé nulle part dans wama et propose de le désinstaller dans ce cas » ; définition validée le même jour).
- **API publique** (10) :
  - `installed_local_models()` — Les modèles LOCAUX installés que la désinstallation peut retirer.
  - `last_usage(model)` — Le dernier USAGE relevé de `model`, ou None : le relevé du gouverneur (`last_used_at`), une
  - `draw_coverage(users=None) -> dict` — `{'pooled', 'drawn', 'dependent', 'drawn_by'}` : les modèles qu'au moins un tirage compare,
  - `no_costlier(x_key: str, y_key: str) -> bool` — Y ne coûte-t-il pas plus que X ? La règle de coût du tirage (`model_selector.select_model`) :
  - `dominated_models(models=None) -> dict` — `{clé: {'by', 'measures'}}` des modèles locaux installés que la mesure dit DOMINÉS dans leur
  - `dominated_reason(verdict: dict, names: dict) -> str` — La RAISON d'un modèle dominé, en clair : par qui, sur quelles mesures, sur combien d'éléments.
  - `evaluate(now=None, coverage=None, dominated=None) -> list` — Le verdict de CHAQUE modèle local installé : `[{model_key, name, disk_gb, last_used,
  - `flag(now=None) -> dict` — MARQUE les modèles proposés à la désinstallation (`extra_info['unused']`) et retire la marque
  - `flagged()` — Les modèles marqués « proposés à la désinstallation », encore installés.
  - `decide(model_key: str, accept: bool, user=None, now=None) -> dict` — DÉSINSTALLE (`accept`) ou GARDE un modèle proposé. Les conditions qui se relisent sans

### Prospection de modèles

Veille déterministe HuggingFace/Ollama + évaluation multi-agents (dry-run) ; versions GitHub lues sur `github_api` (fichiers, licence et facteur DÉCLARÉS, empreinte lue ou MESURÉE) pour le scout (`--github owner/repo:tag`, 2026-10-07) ; les CLASSEMENTS des bancs (tâche et rang, `seed_benchmark_candidates`) et les SUCCESSEURS déclarés par l'auteur (`new_version`, `seed_hf_successors`) sont des sources de candidats (2026-10-10) ; la FAMILLE que l'auteur relie (`family_members` : liens de sa fiche et ses collections) en est une aussi (`seed_hf_family_upgrades`), et des options d'installation jamais recommandées par le poids ; un reconditionnement remonte à son original (`repack_original`, 2026-11-10)

- **Domicile** : `wama/model_manager/services/prospector.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : Prospection de modèles — version DÉTERMINISTE (sans LLM, sans scraping).
- **API publique** (56) :
  - `hf_task_to_wama(pipeline_tag: str, tags=())` — (tâche NÔTRE, model_type) d'un dépôt HF, d'après son tag de pipeline ET les tags de sa
  - `card_facts(pipeline_tag: str, tags=(), card_data=None, library_name: str='') -> dict` — Ce que la CARTE HuggingFace dit d'un modèle, traduit en faits WAMA — MÉCANIQUEMENT, jamais
  - `declared_languages(language) -> list` — Les langues qu'un ÉDITEUR déclare (`language` de la carte du Hub, `general.languages` des
  - `prospect_hf(task: str, limit: int=15, library: str | None=None, min_downloads: int=0, search: str | None=None, sort: str='downloads')` — Top modèles HF d'une `task` (par téléchargements), avec flag « déjà dans WAMA ».
  - `hub_files(repo_id: str, revision: str=None, token=None, repo_type: str='model')` — Les fichiers d'un dépôt TELS QUE LE HUB LES PUBLIE (`RepoSibling` : nom, taille, blob git,
  - `local_revision(snapshot_root)` — Le dossier dont les chemins de `local_inventory` sont RELATIFS : la révision la plus
  - `local_inventory(snapshot_root)` — `[(chemin relatif, taille)]` d'un modèle INSTALLÉ — le jumeau LOCAL de `_siblings`
  - `installed_weights_complete(snapshot_root) -> bool` — Un modèle installé porte-t-il des POIDS complets ? — LE jugement « téléchargé » (2026-09-28).
  - `safetensors_facts(path)` — `{'params': nombre de paramètres, 'dtypes': [...]}` lus dans l'EN-TÊTE seul d'un
  - `precision_of_files(revision, files_by_role) -> dict` — `{rôle: {'params', 'dtypes'}}` — la PRÉCISION de chaque composant, lue dans les en-têtes
  - `remote_precision(repo_id: str, files_by_role) -> dict` — JUMEAU DISTANT de `precision_of_files`, même forme `{rôle: {params, dtypes,
  - `bare_name(text) -> str` — Un nom de dépôt ou une saisie réduits à leurs lettres et chiffres, sans casse — « Voice
  - `names_the_same_model(base_repo: str, variant_repo: str) -> bool` — Le dépôt `variant_repo` porte-t-il le NOM COMPLET du modèle `base_repo` (alphanumérique, sans
  - `is_repack_name(original: str, repo_id: str) -> bool` — `repo_id` reconditionne-t-il `original` d'après son seul NOM — quand sa carte ne le déclare
  - `quantized_variants(repo_id: str, limit: int=5) -> list[dict]` — Dépôts HF dérivés QUANTISÉS d'un modèle (GGUF/FP8/4-8bit/AWQ…), triés par téléchargements.
  - `family_members(repo_id: str, api=None, memo: dict | None=None)` — Les membres de la FAMILLE OFFICIELLE d'un modèle — les autres modèles que son AUTEUR relie à
  - `analyze_license(repo_id: str, license_id: str='', base_model=None, _profondeur: int=0)` — Verdict de COMPATIBILITÉ de licence d'un candidat, pour AFFICHAGE sur la card —
  - `repack_proposals(rows) -> dict` — `{clé d'une proposition: clé de la proposition qu'elle reconditionne}` parmi `rows`.
  - `fold_repacks(rows) -> tuple` — Le regroupement à la LECTURE d'un ensemble montré : (les lignes sans les reconditionnements
  - `proposed_repacks_of(cand) -> list` — Les propositions qui reconditionnent la proposition `cand` (`repack_proposals`).
  - `install_options(cand, with_family: bool=True) -> dict` — Options d'installation EXPLICITES d'un candidat HF : poids pleins + variantes quantisées,
  - `no_option_reason(cand) -> str` — Pourquoi un dépôt GGUF n'offre RIEN à installer. Dit avec les options (2026-12-24) : la page
  - `hub_raw_file(repo_id: str, filename: str, timeout=(5, 20))` — La réponse HTTP d'UN fichier d'un dépôt du Hub, lu par son adresse `raw` (`hf_hub_url`) —
  - `recommended_option(options) -> int | None` — L'option que WAMA RECOMMANDE, par son indice : parmi celles qui tournent ici et dont le
  - `needs_variant_choice(cand) -> bool` — Le candidat n'a-t-il AUCUN choix par défaut ? — vrai quand ses options ne portent pas de
  - `hub_spec(prospect: dict) -> dict` — Le descripteur du Hub d'AVANT tout choix de variante. Un choix remplace `spec` (la tâche
  - `spec_for_choice(cand, variant_ref: str, variant_file: str | None) -> dict | None` — Le SPEC d'installation qui respecte le choix validé par l'utilisateur, ou None si le choix
  - `catalogue_repos(rows) -> set` — Dépôts du Hub que des lignes de catalogue PORTENT, en minuscules : celui d'où viennent
  - `seed_hf_candidates(limit: int=12, min_downloads: int=1000, tasks=None) -> dict` — Candidats `is_proposed` depuis la bibliothèque HuggingFace — pendant HF de la découverte
  - `class HubRateLimited(Exception)` — Le Hub refuse encore (429) après l'attente qu'il demande : la passe s'arrête, et ce qu'elle
  - `seed_benchmark_candidates(per_category: int=BENCH_CANDIDATES_PER_CATEGORY, tasks=None, cache: str='read') -> dict` — Candidats `is_proposed` tirés des CLASSEMENTS (2026-10-10, demande de Fabien) : pour chaque
  - `hf_successor(repo: str, max_depth: int=5, api=None)` — `(chaîne, info du dernier)` des NOUVELLES VERSIONS qu'un auteur déclare sur la carte de son
  - `seed_hf_successors(workers: int=8) -> dict` — Candidats de MISE À JOUR des modèles Hugging Face installés, désignés par leur auteur
  - `seed_hf_family_upgrades(workers: int=4) -> dict` — Candidats de REMPLACEMENT des modèles Hugging Face installés, pris dans la FAMILLE de leur
  - `enqueue_after_prospection() -> dict` — La suite de « Prospecter » : bancs tiers PUIS jury LLM, dans cet ordre (ex-
  - `run_prospection() -> dict` — Le verbe « Prospecter » — corps UNIQUE du bouton du model manager et de l'outil
  - `seed_candidate_from_manifest(manifest: dict) -> dict` — Écrit/rafraîchit un CANDIDAT de prospection depuis un manifeste `model` — le chemin du
  - `seed_yolo_candidate(name: str) -> dict` — Candidat de prospection pour des poids YOLO OFFICIELS demandés PAR LEUR NOM.
  - `asked_by_name(prospect: dict) -> bool` — Ce candidat Ollama a-t-il été DEMANDÉ par son nom (né de la demande, ou proposé par un rôle puis
  - `seed_ollama_candidate(name: str, asked: bool=True) -> dict` — Candidat de prospection pour un modèle Ollama demandé PAR SON NOM — le pendant de
  - `github_release(ref: str)` — La version `owner/repo:tag` telle que l'API GitHub la publie (dict), `{}` si elle
  - `github_release_license(release: dict) -> str` — Licence DITE par le texte de la version (« License: CC BY 4.0 »), sinon '' — jamais
  - `github_release_scale(release: dict)` — Facteur que le texte de la version DÉCLARE (« Scale: 4 »), sinon None — jamais déduit du
  - `published_asset(release: dict, asset: str)` — `{'asset', 'size', 'sha256'}` d'un asset TEL QUE la version le publie (`sha256` vide quand
  - `pinned_github_asset(ref: str, asset: str, release: dict=None) -> dict` — {'asset', 'size', 'sha256', 'measured'} de l'asset d'une version, ou {'error'}.
  - `github_spec_from_manifest(manifest: dict) -> dict` — Descripteur `github` d'un manifeste `model` de source `github`, empreinte ÉPINGLÉE —
  - `named_repo(query: str)` — Le dépôt HF qu'une requête DÉSIGNE — URL de page (`https://huggingface.co/org/nom`, avec ou
  - `repack_original(repo_id: str, card: dict)` — L'ORIGINAL d'un reconditionnement, d'après la carte du reconditionnement — ou None.
  - `seed_hf_search(query: str, limit: int=20, max_retenus: int=5) -> dict` — Prospection CIBLÉE : cherche `query` dans les noms de dépôts HF (toutes tâches de
  - `ollama_name(query: str) -> tuple` — `(nom, tag, désigné)` : ce qu'une saisie demande à la bibliothèque Ollama.
  - `sized_name(name: str) -> tuple` — `(famille, taille)` d'un nom du Hub qui porte la TAILLE du modèle, `('', '')` sinon.
  - `size_tags(name: str) -> tuple` — Les tags sous lesquels la bibliothèque Ollama peut publier la taille d'un nom du Hub : la taille
  - `library_size_tag(model: str, name: str) -> str | None` — Le tag de taille de `name` que la bibliothèque publie RÉELLEMENT pour `model` (`size_tags`,
  - `seed_ollama_search(query: str, max_retenus: int=5) -> dict` — Prospection CIBLÉE dans la bibliothèque Ollama — le pendant de `seed_hf_search`, même forme de
  - `seed_named_search(query: str, limit: int=20, max_retenus: int=5) -> dict` — LA recherche d'un modèle par son nom, TOUTES sources — corps unique du champ « Rechercher un
  - `apply_recommendations(candidates, source: str, task: str)` — Crée/maj des entrées `recommended` dans le catalogue pour les candidats NOUVEAUX (pas déjà

### Provenance de modèle

Identité chez l'éditeur (licence, auteur, plateforme, publications arXiv de la carte), posée VIA le manifeste ; les publications s'affichent dans l'onglet « À propos » de chaque app (modèles de ses selects de catalogue, 2026-10-10)

- **Domicile** : `wama/model_manager/services/provenance.py`
- **Module** : Identité d'un modèle chez son éditeur — et pose de cette identité PAR LE MANIFESTE.
- **API publique** (11) :
  - `huggingface_identity(repo_id: str) -> Optional[dict]` — `{license, author, platform_ref, gated}` lu sur la carte du dépôt, ou None si injoignable.
  - `card_languages(repo_id: str) -> list` — Les langues que la carte du dépôt `repo_id` DÉCLARE (`declared_languages`), `[]` quand elle
  - `identity_languages(ident: dict, _seen: tuple=()) -> list` — Les langues d'une identité lue sur le Hub (`huggingface_identity`) : celles que sa carte
  - `published_languages(model_key: str, platform_ref: str='') -> list` — Les langues que l'éditeur de la famille du modèle PUBLIE (`PUBLISHED_LANGUAGES`), `[]` hors de
  - `quantized_base_identity(tags, repo_id: str='') -> dict` — `{base_model, base_model_relation: 'quantized'}` quand le dépôt se DÉCLARE la quantification
  - `arxiv_ids(tags) -> list` — Les identifiants arXiv qu'une carte Hugging Face rattache au modèle, dans son ordre.
  - `ollama_identity(name: str) -> Optional[dict]` — Identité d'un modèle Ollama. La plateforme n'expose ni licence ni auteur exploitables par
  - `cloud_identity(item: dict) -> Optional[dict]` — Identité d'un modèle DISTANT : le dépôt HuggingFace que le fournisseur sert, quand il le
  - `identity_for_spec(spec: dict) -> Optional[dict]` — Identité déductible du descripteur d'installation (`install_from_spec`).
  - `set_identity(model_key: str, identity: dict, *, capabilities: dict=None, engine: str=None, composition: dict=None, apply: bool=True, export: bool=True) -> dict` — Pose l'identité — et les capacités DÉCLARÉES — sur un modèle DU CATALOGUE, en passant
  - `record_after_install(spec: dict, appeared_keys, owner=None) -> dict` — Après installation + sync : pose l'identité sur les modèles qui viennent d'APPARAÎTRE.

### Route d'un modèle menée de bout en bout

Une demande, et WAMA enchaîne les étapes machine de la route d'un modèle (rôle `model`, librairie du moteur, rôle `backend`) jusqu'à ce qu'il serve ; un « Valider », d'où qu'il vienne, fait partir la suivante (2026-12-04). Le plan rend le geste en donnée (`plan_model_integration` → `action`), ce module garde la demande et décide (`next_move` : lancer, attendre, s'arrêter, finir), la ronde du serveur de développement exécute (`dev_routes.advance_model_routes`). Jamais une validation, jamais une étape rejouée sans effet, une étape à la fois. L'installation d'une APP en hérite : le marcheur `install_requirements`, demandé par un compte, la demande pour chaque modèle requis qui ne sert pas encore

- **Domicile** : `wama/model_manager/services/route_run.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : La route d'un modèle MENÉE de bout en bout : la demande, et la décision de l'étape suivante.
- **API publique** (13) :
  - `follow(model_key: str, user, via: str='') -> dict` — Demande de MENER la route de `model_key` jusqu'à ce que le modèle serve. Déjà menée, la demande
  - `stop(model_key: str, user) -> dict` — Arrête de mener la route. Le rôle déjà lancé finit : ce qu'il propose reste à décider.
  - `keep(run, **fields) -> bool` — Écrit ce que la ronde a fait de `run`, tant qu'elle est encore MENÉE — faux si son demandeur l'a
  - `call_administrators(run, action: dict, text: str) -> None` — Prévient les administrateurs que la route attend d'EUX l'installation d'une librairie : son
  - `job_row(user, pk)` — La ligne de suivi de la route n° `pk` pour `user` (`job_families`) — None hors du droit de voir
  - `running_rows(user) -> list` — Les routes MENÉES en ce moment que `user` voit (`job_families`, déclaration `running`) — la
  - `as_dict(run) -> dict` — Ce que la fiche du modèle et l'assistant montrent d'une route menée.
  - `state_of(model_key: str)` — La route menée de ce modèle, ou None. Annexe d'une lecture : elle ne la fait pas tomber.
  - `active() -> list`
  - `settle_key(run) -> tuple` — Suit l'INSTALLATION d'un candidat : `(WAIT | STOP | DONE | '', texte)`, '' quand la route peut
  - `signature(action: dict) -> str` — Ce qui fait que deux étapes sont LA MÊME : le geste, et ce sur quoi il porte (le rôle
  - `label_of(action: dict) -> str`
  - `next_move(run, plan: dict) -> tuple` — `(LAUNCH | WAIT | STOP | DONE, texte)` : ce que la route menée fait du plan qu'on vient de

### Service TensorFlow — les modèles TensorFlow, seuls sur la carte

Délimité par son MOTEUR (2026-11-09, décisions de Fabien, `WAMA_MANIFEST_SPEC §7.1`) : TensorFlow ne rend sa mémoire de carte qu'à la fin de son processus et ne cohabite pas avec PyTorch. Service uvicorn 127.0.0.1:8004 (`--workers 1`), aucun PyTorch dedans, seul lieu où TensorFlow voit la carte (`runtime` : préchargement du nvJitLink de la roue, `use_the_card`). LIBÉRER, C'EST S'ARRÊTER : son `Tenant` rend ses lignes au registre et sort quand le gouverneur demande la carte ; la surveillance des workers, ÉTENDUE aux services (`worker_watchdog.sh`, `supervise_one`), le relance à la demande du premier appelant (`service_supervision`, drapeaux dans `logs/`) et hors budget. REPLI, service éteint, en démarrage ou sans place : le même moteur chez l'appelant, TensorFlow tenu HORS de la carte (`service_client`). Préchauffe l'expression seule. Premiers occupants, contrat `face-analysis` SANS ÉTAT : DeepFace (une classe par poids), FER (poids dans sa roue, `BUNDLED_WEIGHTS`) ; le lissage du flux reste à `EmotionRecognizer`. Mesure à la carte (`NO_TORCH_IN_PROCESS`), jamais par l'allocateur de torch. Frontière tenue par AST : seules trois portes importent une librairie TensorFlow

- **Domicile** : `wama/common/tensorflow_service/service.py` · **doc** : [docs/construction/architecture/WAMA_MANIFEST_SPEC.md §7.1](../construction/architecture/WAMA_MANIFEST_SPEC.md)
- **Module** : WAMA — service TENSORFLOW (FastAPI) : les modèles TensorFlow, sur la carte, dans un seul processus.
- **API publique** (2) :
  - `health()`
  - `run(params: str=Query(...), body: bytes=Body(..., media_type='application/octet-stream'))` — Une demande : `params` en JSON (`task`, `engine`, `models`, `options`), l'image en `.npy`.

### Services uvicorn — voir, lancer, arrêter

Le volet droit du model manager et l'outil `control_service` montrent l'état des services (leur `/health`, leurs drapeaux) et déposent un ORDRE dans `logs/` ; le serveur web ne touche à aucun processus. La surveillance (`supervise_one`) l'exécute avec les fonctions et l'environnement du démarrage, hors budget et sans rapport. Arrêté à la main, un service le reste jusqu'à un « Lancer » ou au prochain démarrage de WAMA. La section `WAMA_SERVICES_AT_START` des scripts `start_wama` décide (décision de Fabien, 2026-11-10) : dans la liste, il démarre avec WAMA et il est relancé s'il tombe ; hors de la liste, il démarre au premier appelant qui le trouve éteint. Sans surveillance vivante (signe de vie dans `logs/`), aucun ordre n'est accepté. RELANCER (2026-11-11, administrateur seul) : un worker Celery à chaud, le serveur web (`HUP` à gunicorn), WAMA entier (`WAMA_START_SCRIPT`) — ce qui coupe un travail demande le mot de passe WAMA (`needs_password`, fenêtre de session), jamais le mot de passe système. Depuis le 2026-11-14 ces relances (et celles de tous les workers, de la passerelle et des serveurs MCP, `WAMA_COMPANIONS`) se font à la page « Exploitation » (`operations`) ; la page des modèles ne garde que les services

- **Domicile** : `wama/common/utils/service_supervision.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : Ce qu'un processus Python dit à la surveillance des services (`scripts/worker_watchdog.sh`), et ce qu'il lit de leur état.
- **API publique** (27) :
  - `ask_for_service(service: str) -> None` — Le service est éteint et quelqu'un en a besoin : la surveillance le relancera.
  - `note_stopped_on_purpose(service: str) -> None` — Le service s'arrête parce qu'on le lui demande, pas parce qu'il est tombé.
  - `declared_services() -> list` — Les services que la surveillance connaît : la liste du script qui les lance, seule déclaration,
  - `declared_environments() -> dict` — Les ENVIRONNEMENTS d'exécution `{nom: dossier du venv}`, dans l'ordre déclaré — le premier est
  - `reference_environment() -> str` — L'environnement de référence : celui des workers, du serveur web et des services sans autre.
  - `service_environment(service: str) -> str` — L'environnement dans lequel la surveillance lance `service` : celui dont il est le service
  - `environment_services() -> dict` — `{clé du service: environnement}` des environnements SECONDAIRES qui ont un service : tous
  - `environment_service(environment: str) -> str` — La clé du service de `environment` ('' : il n'en a pas — la référence, un venv Windows, un
  - `environment_service_port(environment: str) -> int` — Le port du service de `environment` : le port de base plus son rang déclaré. ValueError
  - `environment_platform(environment: str) -> str` — `windows` pour un venv à la disposition Windows, `linux` sinon (le défaut d'un venv à
  - `environment_python(environment: str) -> Path` — Le Python d'un environnement déclaré (`<venv>/bin/python`, `<venv>/Scripts/python.exe` pour
  - `environment_built(environment: str) -> bool` — Le venv de l'environnement existe (son Python est là) et sa construction est achevée — un
  - `environment_site_packages(environment: str)` — Le dossier `site-packages` de l'environnement, où se lisent ses distributions installées
  - `process_environment() -> str` — L'environnement déclaré dans lequel tourne CE processus ('' s'il n'en est aucun).
  - `executing_environments() -> list` — Les environnements où un modèle peut S'EXÉCUTER, dans l'ordre où la dérivation les essaie
  - `run_in_environment(environment: str, code: str, args=(), timeout: int=900)` — Lance `code` (`python -c`) avec le Python de `environment`, comme la surveillance lance un
  - `environment_action_refusal(environment: str) -> str` — Pourquoi la route ne peut pas AGIR dans `environment` depuis ce processus — y lancer pip,
  - `add_environment(name: str, folder: str='') -> bool` — AJOUTE l'environnement `name` à `WAMA_ENVIRONMENTS` (son venv : `folder`, sinon
  - `services_at_start() -> list` — Ceux qui démarrent avec WAMA : la section des scripts `start_wama`, héritée de leur environnement.
  - `watchdog_state() -> str` — `running`, `paused` ou `absent`, d'après le signe de vie que la surveillance écrit à chaque passage.
  - `services_overview() -> dict` — L'état de chaque service, et de la surveillance qui exécute les ordres.
  - `declared_companions() -> list` — La passerelle et les serveurs MCP que la surveillance sait relancer : la liste du script.
  - `declared_workers() -> list` — Les processus Celery que la surveillance connaît : la liste du script qui les lance.
  - `needs_password(key: str, action: str) -> bool` — Le geste COUPE-t-il un travail en cours ? Alors l'administrateur redonne son mot de passe
  - `processes_overview() -> list` — Les workers (un par un, et tous d'un geste), la passerelle et les serveurs MCP, le serveur
  - `control_process(key: str, action: str) -> tuple` — Dépose l'ordre de relancer un worker, le serveur web ou WAMA entier → (accepté ?, message).
  - `control_service(service: str, action: str) -> tuple` — Dépose l'ordre `start`, `stop` ou `restart` → (accepté ?, message à montrer).

### Services — squelette serveur et appel client COMMUNS

Demande de Fabien, 2026-12-19 : « que tous les services aient un fonctionnement le plus proche et commun possible ». Côté SERVICE, `ServiceState` porte ce que six services recopiaient : journal, amorce Django (`setup_django`), état prêt / en chargement / état propre (`stopping`, `misplaced`), `/health` de forme commune, 503 commun (`{status, message}`), « occupé » compté ET dit au gouverneur (`mark_busy`), démarrage (préchauffage en tâche de fond, puis tenant écouté et réservations gardées vivantes — confidentialité et TensorFlow, qui tiennent des poids, les laissaient expirer au bout d'une heure). Un service n'écrit plus que le sien : son préchauffage, son tenant (aucun pour des poids à l'Ollama hôte, que le gouverneur décharge lui-même ; celui du contrat ; ou le sien : la voix restaure, TensorFlow s'arrête). Côté CLIENT, `call_service` : adresse et proxy du registre des sources, service éteint DEMANDÉ à la surveillance, une famille d'issues (`ServiceAbsent`, `ServiceLoading`, `ServiceTimeout`, `ServiceFailed`), et AUCUN service atteint depuis un processus de tests (`simulated_services` pour un test qui les simule). La politique de chaque client reste la sienne, déclarée chez lui : moteur sur place, erreur, tâche qui attend. Tenu par `TheDeclarationsHoldTogetherTest`, dérivé des services déclarés

- **Domicile** : `wama/common/services/service_app.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : Le SQUELETTE commun d'un service WAMA (FastAPI sous uvicorn, boucle locale, `--workers 1`).
- **API publique** (4) :
  - `service_logger(tag: str, name: str) -> logging.Logger` — Le journal d'un service : `<date> [TAG] NIVEAU message`, la forme que lisent les journaux de
  - `setup_django(**environ) -> None` — Initialise Django sur les réglages de WAMA (même base, même Redis, même gouverneur), après les
  - `relay_model_loads(app) -> None` — Chaque réponse du service dit les secondes de chargement de modèle VÉCUES pendant elle
  - `class ServiceState` — L'état d'un service — prêt, en préchauffage, au travail — et ce qu'il en DIT : à `/health`, par

### Sonde vision

Décrit une image via un modèle multimodal — Ollama local, ou DISTANT par sa clé de catalogue (`describe_image`, 2026-12-24 : pour le compte, si son profil laisse partir l'image) — le SEUL client de vision depuis le 2026-10-20 : le Describer (images, images-clés de vidéo) y passe, avec le banc, le smoke UI, les fichiers de référence et les outils de l'assistant ; son chargement se mesure à la carte (`ollama_host.measured_load`). Par l'appel COMMUN `ollama_chat` depuis le 2026-10-21, à la TEMPÉRATURE de la card (vide = celle du modèle)

- **Domicile** : `wama/model_manager/services/vision_probe.py`
- **Module** : Sonde vision — décrire une image avec un modèle multimodal : local par Ollama (gemma4:12b, e4b…), ou distant par sa clé de catalogue (`describe_image`, 2026-12-24). Sert au bench (d) : comparer des modèles candidats sur de vraies images WAMA, en français.
- **API publique** (4) :
  - `vision_model(tier: str='default') -> str` — Le modèle de vision LOCAL d'un tier (`default` : ≤16 Go, triage et description ; `fast` :
  - `remote_vision_model(user) -> str` — La clé d'un modèle de vision DISTANT pour une question courte posée au nom de `user`, '' quand son
  - `describe_image_ollama(image_path: str, model: str='', prompt: str | None=None, timeout: int=180, keep_alive: str | None=None, num_predict: int | None=None, tem…` — Décrit une image via un modèle vision Ollama LOCAL. Retourne {'ok', 'description'|'error'}.
  - `describe_image(image_path: str, model_key: str, prompt: str | None=None, *, user=None, timeout: int=180, num_predict: int | None=None, temperature: float | Non…` — Décrit une image avec le modèle d'une CLÉ DE CATALOGUE — local (`ollama:<nom>` :

### Supervision — ce qui attend une décision, lu en un endroit

Registre DÉCLARATIF, sans table (décision de Fabien, 2026-12-02, `ROADMAP §29` 6c) : chaque domaine déclare une fois ce qui attend chez lui (`PendingKind` : comment le lire, à quelle VITESSE il se tranche, par quel geste EXISTANT) depuis son `ready()` — le substrat (`supervision_builtin` : promotion, demande d'accès, partage proposé, souvenirs, sorties de rôle), la gestion des modèles, les comptes ; le registre n'en nomme aucun. `waiting(user)` relit les magasins, `decide` délègue au geste du domaine. Quatre vitesses : d'un mot, après inspection (ligne non décidable sans lien d'inspection), sur sa page, au terminal (vue avec sa commande, jamais appliquée). Lu par la section « Supervision » de la page Exploitation (`_supervision.html`, `wama-supervision.js`) et par l'assistant (`list_pending_decisions`, `decide_pending`). À côté de `_proposals_queue.html`, la file d'UN registre avec son plan déplié. Depuis le 2026-12-10 (`ROUTE §10.8`, S1), l'ÉTAT DES LIEUX des process l'englobe (`process_supervision.overview`, sans magasin) : les fins en échec notifiées, CLASSÉES (passagère par la règle de `network_retry`, étape refusée, à lire) avec le geste proposé ; ce qui tourne (familles suivies qui déclarent `running`, lignes `ProcessRun`, tâches de développement) ; le CODE SERVI (chaque processus Django note son démarrage, un commit de code depuis le désigne à relancer). Lu par la même section et par l'outil `get_supervision_state`

- **Domicile** : `wama/common/supervision.py` · **doc** : [docs/construction/suivi/ROADMAP.md §29](../construction/suivi/ROADMAP.md)
- **Module** : CE QUI ATTEND UNE DÉCISION — le registre DÉCLARATIF de la supervision (décision de Fabien, 2026-12-02, après le concile du jour ; `ROADMAP §29` 6c).
- **API publique** (5) :
  - `class PendingKind` — Une NATURE de décision en attente, déclarée par son domaine.
  - `register(kind: PendingKind) -> PendingKind` — Déclare une nature. Refuse une clé déjà prise, une vitesse inconnue, une nature décidable
  - `waiting(user, kind: str='') -> list` — Tout ce qui attend une décision et que `user` VOIT, nature par nature, dans l'ordre des
  - `decidable_row(user, kind_key: str, item_id, accept: bool) -> tuple` — `(la ligne que `user` peut trancher, '')` ou `(None, pourquoi il ne le peut pas)` — sans rien
  - `decide(user, kind_key: str, item_id, accept: bool) -> dict` — TRANCHE un élément en attente par le geste que son domaine déclare ; refuse, en le disant, ce que

### Surfaces — pages d'édition composées de briques

Une page d'édition DÉCLARÉE par l'app (emplacements, champs lus, champ écrit et sa validation, process que l'écriture périme), servie par des vues COMMUNES et composée de briques UI universelles — déplaçables, redimensionnables (gridstack), historique commun. 1ʳᵉ surface : la correction des détections de l'anonymizer (2026-10-10). Registre `ui_bricks` = le catalogue des briques. 2ᵉ (2026-10-13) : le fond du Writer — un champ FICHIER s'édite comme texte (règles communes), la surface se déclare au manifeste (facette `surfaces`) et se génère ; refus 409 sur état périmé et verrou doux pour toutes les surfaces ; la VERSION écoutée d'un média lu gardée sur la card (`sources_setting`, 2026-10-22) ; brique « Versions » : reprendre le texte d'une révision GARDÉE, un geste d'édition annulable. 3ᵉ (2026-10-15) : la partition du composer — champs ALTERNATIFS (sortie de l'un de deux process), briques `score_view` (gravure abcjs, notes jouées colorées, glisser = transposer) et `media_transport`, sur l'AXE partagé de la surface (`ctx.axis()`). 2026-10-18 : chaque surface DÉCLARE son élément témoin (`witness`), sur lequel le nocturne l'ouvre et capture ses briques — les vignettes du catalogue (`thumbnail`), qui montre aussi les composants SYSTÈME (domaine `UI_DOMAIN`). 2026-10-21 : disposition par compte, FIGÉE par défaut pour tous ; deux ZONES (`BrickSlot.zone`) — la grille et la COLONNE du volet droit, une brique passant de l'une à l'autre. 2026-10-26 : des briques EMPILÉES en un panneau (affichage seul — le transport, la ligne de temps et l'écriture fixés ensemble ; depuis le 2026-12-21 une brique COMPOSÉE, `nests` : un arbre de briques l'une sous l'autre ou côte à côte, sans limite de niveaux, l'ancienne pile `stacks` relue) et un panneau ÉPINGLÉ à un bord de la fenêtre (haut, bas, gauche, droite : la page se referme derrière lui), gardés avec la disposition — `WAMA_VOLETS §3-ter`, scénario `common.surface_stack` ; depuis le 2026-12-21, des briques SUPERPOSÉES en onglets (`tabs`, l'onglet ouvert gardé), un lâcher sur un titre les y range à la place que montre le trait. 2026-10-28 : la DISPOSITION sort du noyau en brique commune (`wama-brick-layout.js`), pour que les pages d'apps la montent sans le noyau d'édition ; tout panneau s'ouvre DANS UNE AUTRE FENÊTRE (déplacé, pas recréé ; gestes relayés à la page). 2026-11-10 : la facette `surfaces` d'une app EXISTANTE est EXTRAITE (`builtin/app._surfaces`), ses crochets `available`/`validate` par CHEMIN POINTÉ — le gabarit importe ceux du commun et pose un trou de glu pour ceux de l'app ; une disponibilité illisible ferme la page en le disant, jamais la card (`Surface.can_open`) ; une surface à glu EN ATTENTE (`Surface.glue_pending`, lu sur le marqueur du trou) est écartée des passages qui ouvrent les témoins, et dite (`ui_smoke_surfaces.witness_surfaces`). 2026-11-15 : la page d'édition suit la NATURE de l'élément — une surface se RÉSERVE aux éléments dont un champ a telle valeur (`Surface.only`, une donnée), la card ne montre que le ✎ de la sienne (`surface_button`) ; l'anonymizer corrige ainsi les détections d'une VIDÉO (`review_video`) par la brique des zones posée sur l'axe partagé, qui montre les zones de l'image PRÉSENTÉE (`WamaPreviewOverlay.follow`, la règle de la visionneuse) — scénario `common.axis_follow` ; retirer ou rétablir un objet DÉTECTÉ y vaut d'office pour TOUTE LA SÉQUENCE : l'objet est demandé à la route commune `?only=chain` (`detections.object_chain`, les maillons de l'interpolation), un retrait par image dans la même couche de corrections, UN cran d'annulation. 2026-11-16 : un objet NON détecté se DÉSIGNE d'un clic (brique `object_tracking` ; la brique des zones rend le point et dessine les zones proposées — bus `pick`, `overlay`) : suivi par la boucle `playhead_follow`, proposé, accepté en un cran ou refusé ; et la brique « Versions » reprend une correction enregistrée. Même jour : des briques se montent aussi HORS d'une page (`WamaSurface.view`, le contexte de LECTURE de la page et son montage protégé) — la face « Partition » de la visionneuse monte la partition et le transport de la page d'édition, plus une copie. 2026-11-18 : dans la colonne du VOLET, une brique suit son contenu jusqu'à la moitié de la fenêtre, puis défile ; une hauteur réglée à la main y tient (`sized`, gardée par compte) — Fabien : « seules les briques succinctes s'auto-ajustent ». 2026-11-19 (décision de Fabien du 18/11 : une brique Partition générique, deux gardées pour comparer) : des versions qui déclarent `origin` et `form` donnent à `score_view` les choix « Origine » puis « Forme » ; deux vues d'une page partagent sa valeur éditée — une version qui édite un champ se corrige quand la page l'édite et se lit sinon (`data/?field=`), la choisir le reprend ; la page sait quel champ PRINCIPAL l'élément remplit (`data.main`, `ctx.main()`) et ne le montre pas deux fois ; des outils trop larges passent à la ligne. 2026-12-05 (`WAMA_VOLETS §3-ter` marches ② et ③) : la PALETTE des briques, ouverte avec la disposition, tirée du registre — une brique retirée y revient, une brique que la page ne déclare pas s'y AJOUTE quand la page a ce qu'il lui faut (`Surface.fit` : la nature d'un média lu, `fits_reads`, ou une page qui édite, `fits_edits`), gardée par sa CLÉ avec la disposition (`added`), d'un clic ou d'un glisser aux repères de la page ; l'assistant fait le même geste (`add_page_brick`). 2026-12-15 (`WAMA_VOLETS §3-ter`, Fabien : « si on fait l'interface, on a les 2 librairies utilisables ») : l'INTERFACE des moteurs de disposition (`wama-layout.js`) — gridstack et dockview (maquette, `?layout=dock`) derrière le même contrat ; chacun se DÉCRIT dans le vocabulaire de WAMA (`describe` : côte à côte, l'un sous l'autre, superposé, imbriqué), qu'une garde lit au lieu de l'intérieur d'une librairie ; puis tout ce qui ne dépend pas de la grille y passe (15→16/12) — les bords d'épinglage (`edges`), le glisser et la brique imbriquée (`nests`), les autres fenêtres (`windows`, `popup`) — et la règle des gestes par brique (`GATES`, `allows`, `limitsOf` : `UIBrick.removable` / `movable`, `brick_limits`), ainsi que `resizable` et `dockable` depuis le 2026-12-24, et ce que la PAGE laisse faire (rien, redimensionner, déplacer, tout : `ARRANGE_LEVELS`, `NEEDS`, `may` ; cadenas fermé, on redimensionne, `wama-edge-grip.js` sur une page jamais disposée) : un moteur n'écrit plus que son placement. 2026-12-19→20 (`WAMA_VOLETS §3-ter`, marches ① et ②, décisions de Fabien) : la HAUTEUR par nature (`UIBrick.height` content / fill / scroll, `brick_height` ; `follows`, `fitLimit` : au centre, la hauteur que donne la page tient pour une `scroll` et sert de PLANCHER à une `content`, `floorOf`), le MAGNÉTISME des frontières jointes (`joints`, Maj décolle : `DETACH_KEY`), l'INSERTION d'une brique lâchée sur une frontière jointe (`seams`, `insertAt`, cible de dépôt `seam`), la RÉDUCTION EN BANDE sous la taille minimale (`reduces` / `bandsOf` en hauteur, `narrows` en largeur, titre à la verticale, la croix gardée), et la grille du centre en 48 colonnes : une place qui ne dit pas son unité est en douzièmes (`grid_factor`, `LEGACY_GRID_COLUMNS`, `inColumns`), en rangées de 11,5 px : une place qui ne dit pas sa rangée est en rangées de 46 px (`row_factor`, `ROW_HEIGHT`, `inRows`), le minimum de la bande en px (`MIN_SIZE`) ; un manifeste ne porte que ce que l'emplacement déclare (`SLOT_FIELDS`). 2026-12-23 : les gestes qui ne dépendent d'aucun moteur vivent dans l'interface (`WamaLayout.arranging`) ; l'assistant les joue sans ouvrir la page (`arrange_page_brick` → `volet.arrange_brick`), par un moteur sans écran lu sous V8 (`wama-layout-headless.js`, `common/utils/layout_engine.py`)

- **Domicile** : `wama/common/surfaces.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : SURFACES et BRIQUES UI — le registre (2026-10-10, ouverture du chantier SURFACES).
- **API publique** (37) :
  - `grid_factor(columns) -> int` — Le facteur qui porte une place de la GRILLE écrite sur `columns` colonnes dans l'unité du jour
  - `row_factor(row_height) -> int` — Le facteur qui porte un rang ou une hauteur écrits en rangées de `row_height` px dans l'unité
  - `thumbnail_path(key: str)` — Le fichier de la vignette d'une brique (qu'il existe ou non).
  - `thumbnail(key: str) -> Optional[dict]` — La vignette d'une brique — `{'url', 'taken_at'}`, ou None tant qu'aucune capture n'existe
  - `validate_text(value) -> str` — Le texte d'un champ fichier édité, assaini : une chaîne, fins de ligne `\n`, plafonnée.
  - `source_file(path: str) -> Optional[str]` — Le fichier SOURCE d'un chemin nommé comme une page le nomme — un gabarit comme
  - `arranging(declared) -> dict` — Ce que la page `declared` (une `Surface`, une page d'app) laisse faire de ses briques :
  - `key_label(key: str) -> str` — `Shift+ArrowLeft` → `Maj+←`, `KeyJ` → `J`, `Ctrl+Space` → `Ctrl+Espace`, `Ctrl+a` → `Ctrl+A`
  - `class Shortcut` — Un raccourci clavier DÉCLARÉ par une brique — la source unique de la liste que montrent la
  - `resolve_shortcuts(shortcuts, override) -> tuple` — Les raccourcis d'une brique, une SURCHARGE appliquée (`{action: [touches]}`) — la règle
  - `override_problems(brick: str, override) -> list` — Ce qui rend inapplicable une surcharge `{action: [touches]}` des touches de `brick` — []
  - `merge_overrides(lower, upper) -> dict` — Deux surcharges d'une même brique en UNE, `upper` l'emportant (le réglage d'un compte sur
  - `offered(shortcuts, options=None) -> tuple` — Les raccourcis qui EXISTENT là où la brique reçoit `options` : un raccourci lié à une option
  - `key_conflicts(slots, account_keys=None) -> list` — Les CONFLITS de touches entre les briques d'une même page : `[(touche, brique, autre
  - `keys_of(brick, keymap=None) -> tuple` — LES raccourcis d'une brique tels qu'une page les lit : les siens et ceux qu'elle hérite des
  - `shortcut_rows(brick: str, shortcuts, priorities) -> list` — Les raccourcis de `brick` tels que l'AIDE les dit (`Shortcut.to_dict`), chacun avec les
  - `key_priorities(slots, account_keys=None) -> list` — Les PRIORITÉS VOULUES entre les briques d'une page (2026-12-08, décision de Fabien : la
  - `tempo_shortcuts(scope: str='brick', tap_target: str='') -> tuple` — Les touches de la CONSIGNE DE TEMPO (2026-12-05, Fabien : « l'équivalent [de J/K/L] pour le
  - `class UIBrick`
  - `brick_limits(key: str) -> dict` — Ce que la brique `key` du registre REFUSE (`{'movable': False}`…) — rien pour une brique
  - `brick_height(key: str) -> str` — La nature de hauteur de la brique `key` du registre (`UIBrick.height`) ; `content` pour une
  - `class BrickSlot` — Une brique placée sur une surface : position et taille PAR DÉFAUT (l'utilisateur les
  - `class Surface`
  - `page_slots(declared) -> tuple` — Tous les emplacements que porte la page de `declared` : les siens, et sur une page d'ÉDITION ceux du
  - `clean_layout(surface: Surface, payload) -> dict` — La DISPOSITION d'un utilisateur pour une surface, validée (2026-10-21, demande de Fabien :
  - `declared_layout() -> dict` — La disposition d'un compte qui n'a rien disposé : la DÉCLARÉE, FIGÉE (décision de Fabien du
  - `side_panel_edge(side_panels: dict, panel: str) -> str` — Le bord où est épinglé le volet `panel` : celui que le compte a choisi, sinon le sien.
  - `panel_columns(side_panels: dict, zone: str='panel') -> int` — Les colonnes de la zone `zone` d'un volet (celle du droit à défaut) : une, à gauche ou à droite ;
  - `nest_ids(node: dict) -> list` — Les briques d'une composition, dans l'ordre de lecture.
  - `nest_shape(node: dict) -> dict` — La composition sans l'onglet OUVERT de ses groupes : un état de lecture, pas une disposition.
  - `nest_label(node: dict, title) -> str` — Les briques d'une composition en une ligne, `title(id)` leur nom : « a + b », et « a | b » pour des
  - `register_brick(brick: UIBrick) -> UIBrick`
  - `register_surface(surface: Surface) -> Surface`
  - `surface(app: str, key: str) -> Optional[Surface]`
  - `surfaces_of(app: str) -> list`
  - `text_fields(app: str) -> set` — Les champs fichier qu'une surface de l'app MONTRE COMME TEXTE (`Surface.texts` → `reads`) :
  - `load_all() -> dict` — Importe les déclarations de surfaces des apps installées (une fois par processus).

### Sélection de modèle

Choisit UN modèle : capacités, entrées, priorités, budget VRAM, qualité — parmi ceux que le compte voit (`user=`, `ROADMAP §29` : sans compte, le système seul)

- **Domicile** : `wama/model_manager/services/model_selector.py` · **doc** : [docs/construction/ui/INPUT_MODEL_MATCHING.md](../construction/ui/INPUT_MODEL_MATCHING.md)
- **Module** : Sélection intelligente de modèles — centralisée pour toutes les apps WAMA.
- **API publique** (17) :
  - `get_free_vram_gb() -> Optional[float]` — VRAM libre (Go) du GPU le plus libre, MOINS ce que d'autres process ont réservé.
  - `is_cloud(model) -> bool` — Ce modèle s'exécute-t-il CHEZ UN TIERS ? Lit le champ DÉCLARÉ (`AIModel.execution`),
  - `resident_keys() -> set` — Les clés de catalogue RÉSIDENTES sur la carte, lues une fois au registre VRAM partagé
  - `is_loaded(model, residents: set) -> bool` — Ce modèle est-il DÉJÀ chargé ? Résident au registre (`resident_keys`) ou `AIModel.is_loaded`.
  - `class QualityLadder(NamedTuple)` — Ce que l'échelle des signaux rend pour UN lot (2026-11-12, Q10 — `WAMA_QUALITE §0`).
  - `quality_order(pool, family=None, requires=None, usage=None, language='') -> list` — Le lot `pool` dans l'ORDRE de la cascade, du meilleur au moins bon — la lecture commune d'un
  - `abilities_of(model) -> list` — Libellés des aptitudes déclarées par `model`, lus dans `ModelAbility` (la spécialité affichée à
  - `domain_q(domain: dict)` — Le filtre (`Q`) d'un DOMAINE déclaré au schéma d'une app (`options_query` : `task`, une ou
  - `unrated_verdicts(pool, ladder: QualityLadder, costs: dict, speeds_known: bool, quality_intent) -> dict` — `{id(m): (verdict, plancher)}` des modèles du lot que l'étage retenu ne note pas — {} quand
  - `intent_choice(candidates, quality: dict, cost: dict, quality_intent, key=id)` — Le candidat que le CURSEUR rapide/qualité désigne — la règle de TOUTES les apps :
  - `select_model(source: Optional[str]=None, *, model_type: Optional[str]=None, requires: Optional[List[str]]=None, classes: Optional[List[str]]=None, prefer_loade…` — Choisit le meilleur `AIModel` pour `source` (valeur ModelSource), ou None.
  - `list_models(source: str, downloaded_only: bool=True, user=None) -> List[dict]` — Liste des modèles d'une source (dicts to_dict — description courte/longue + vram), ceux
  - `matches_inputs(model, available_inputs=None, task: Optional[str]=None, consumes=None) -> bool` — Ce modèle est-il utilisable avec les entrées dont on dispose ? (appariement entrée↔modèle)
  - `full_gpu_budget_gb(headroom_gb: float=4.0) -> Optional[float]` — Budget VRAM au-delà duquel un modèle imposerait de l'offload CPU.
  - `select_model_id(source: Optional[str]=None, requires=None, requested: Optional[str]=None, fallback: Optional[str]=None, avoid_offload: bool=True, modality: Opt…` — Tirage d'un modèle pour une app, rendu comme un `model_id` nu (sans le préfixe "source:").
  - `get_registry_models(source: Optional[str]=None, allowed_ids=None, downloaded_only: bool=False, requires=None, modality: Optional[str]=None, task: Optional[str]…` — (choices, info) pour le <select> d'une app, PILOTÉ par le registre AIModel (verrou n°1).
  - `describe_model(model_key: str, tier: str='short') -> str` — Description d'un modèle. tier='short' → une ligne (fallback long) ; 'long' → paragraphe.

### Type des pages d'un document

Le TYPE des pages (manuscrit, tableau, graphique…) demandé page par page à un petit modèle de vision LOCAL (la sonde vision, tier rapide), celui du document par la majorité ; un long document sur un échantillon régulier. L'appelant donne ses types, la brique ne connaît aucune app. Né le 2026-12-06 (décision de Fabien : « adapter la sélection automatique du modèle en fonction de ce qu'il fait le mieux ») : le type est la FAMILLE sur laquelle le tirage classe (`select_model(benchmark_family=…)`, la mesure WAMA restreinte aux pages de ce type que le banc de lecture range). Depuis le 2026-12-07, un DÉTECTEUR que le schéma nomme (`options_resolution.detected_by`, `auto_model.FAMILY_DETECTORS` → `card_kind`) : le tirage commun le joue au lancement quand le champ de famille est laissé à « auto » (`resolve_model_choice(ctx=…)`, `auto_model.launch_family`) — le Reader le déclare, aucune glu ne détecte elle-même

- **Domicile** : `wama/common/services/page_kind.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : Le TYPE des pages d'un document — manuscrit, tableau, graphique… — demandé à un petit modèle de vision, page par page, et celui du document par la majorité de ses pages.
- **API publique** (6) :
  - `asked_pages(count: int, limit: int=MAX_ASKED_PAGES) -> List[int]` — Les numéros de page (0…) à interroger parmi `count` : toutes jusqu'à `limit`, sinon un
  - `kind_question(kinds: Dict[str, str]) -> str` — La question posée pour chaque page : un seul mot parmi les valeurs de `kinds`.
  - `read_answer(answer: str, kinds) -> Optional[str]` — La valeur de `kinds` que la réponse nomme en premier, None si elle n'en nomme aucune.
  - `majority(answers: List[Optional[str]], kinds) -> Optional[str]` — Le type le plus fréquent des pages reconnues ; à égalité, le premier dans l'ordre de `kinds`
  - `document_kind(path: str, kinds: Dict[str, str], work_folder: str, *, model: str='', progress=None, remote: str='', user=None) -> dict` — Le type du document `path` (un PDF, ou une image : une page) parmi `kinds`.
  - `card_kind(item, kinds: Dict[str, str], ctx, remote: bool=False) -> str` — Le détecteur `page_kind` qu'un schéma nomme (`options_resolution.detected_by`,

## Qualité & auto-amélioration

### Actions programmées (le QUAND)

Programmer le lancement d'une card, d'une sélection ou d'un lot — menu commun, pastille sur la card, fichier batch (`--when`/`--at`) — depuis UN schéma (`schedule_params`). L'heure venue, `execute_tool` au nom de l'utilisateur (même porte que l'assistant) ; placement hors plages RÉSERVÉES ; le ▶ annule sans confirmation ; jamais de relance d'un élément lancé à la main entre-temps

- **Domicile** : `wama/common/services/scheduled_actions.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Actions PROGRAMMÉES — le QUAND du calendrier, étape 3 (2026-09-28). Doc : `WAMA_APP_GENERATION_ROUTE.md §10.6` point 13 ; la vue : `WAMA_MEMORY.md §9bis.1`.
- **API publique** (18) :
  - `class ScheduleError(ValueError)` — Une programmation refusée — le message est montré à l'utilisateur.
  - `schedule_params()` — Le schéma de programmation (liste de `Param`).
  - `parse_moment(value)` — Instant demandé → aware, ou None. Formes acceptées : ISO 8601 (avec ou sans fuseau), la
  - `read_schedule(data)` — `(placement, instant demandé)` depuis des valeurs NOMMÉES PAR LE SCHÉMA (`when`, `at`).
  - `reserved_window_at(moment)` — La plage réservée qui CONTIENT `moment`, ou None.
  - `overlapping_window(start, end)` — La première plage réservée qui CHEVAUCHE `[start, end)`, ou None.
  - `quiet_hours(*, refresh=False)` — `(heures creuses, 'measured' | 'declared')` — heures LOCALES 0-23.
  - `hours_label(hours)` — « 05 h – 11 h » : les tranches contiguës d'un ensemble d'heures (le tour de minuit compris).
  - `place(placement, requested, now, *, seconds=0, queue_free=None)` — `(instant, plage en conflit)` d'une programmation d'une tâche de `seconds` secondes.
  - `start_tool_for(app, prefix='')` — Outil `start_*` d'une FILE, ou None : celui de son APP (`start_enhancer` sert ses deux files,
  - `target_of(tool, key='')` — `(clé, modèle, argument d'identifiant)` d'un outil `start_<app>` sur la file `key`.
  - `schedule_items(user, tool, ids, placement, requested=None, *, key='', domain='', now=None)` — Programme le lancement des éléments `ids` par `tool`. Rend `{actions, conflict}`.
  - `reschedule(user, action_id, placement, requested=None, *, now=None)` — Déplace une programmation. Même règle de placement ; un conflit ne change rien.
  - `schedule_from_batch(user, app, route_name, batch_id, *, now=None) -> dict | None` — Programme les lignes d'un FICHIER BATCH qui portent `when` / `at` (`BATCH_FORMAT.md`).
  - `cancel(user, action_id) -> bool`
  - `cancel_for_item(app, object_id, object_type='') -> int` — Le ▶ a lancé l'élément : sa programmation n'a plus d'objet (décision de Fabien : sans
  - `active_for(user)`
  - `dispatch_due(now=None) -> dict` — Lance ce qui est dû. Rend `{dispatched, skipped, failed}`.

### Ajout au RAG (geste explicite)

Entrée « Ajouter au RAG » du menu « … » (card, sélection, arbre de fichiers) + page « Mon RAG » ; texte pris au schéma canonique, aucune ligne par app. Pas de balayage : l'entrée au RAG est un geste, par décision. Surfaces : menu « … » des cards, arbre de fichiers et assistant (outils `add_item_to_rag` / `add_file_to_rag`) — le bouton de l'INSPECTEUR, doublon du menu, est retiré le 2026-11-01 (décision de Fabien). UN endpoint, deux gestes de la brique (`memory.index.add_item_to_rag` / `add_file_to_rag`, 2026-10-14) : un élément par son texte canonique, un FICHIER remonté à l'élément dont il est la sortie, sinon lu s'il porte déjà du texte (`reference_comprehension.read_document_text`) et refusé, en le disant, s'il n'en porte pas. Depuis le 2026-11-26, une PAGE WEB par son adresse (`add_url_to_rag`, outil de l'assistant), lue par la lecture gardée de `web_search.read_web_page`. Depuis le 2026-12-02, « Mon RAG » s'alimente par la card d'entrée v4 COMMUNE, aux ports du nœud « Ajouter au RAG » (`BuiltinNode.card_ports`) : texte saisi, document du poste ou de la médiathèque (`add_upload_to_rag`, `add_file_to_rag`), adresse d'une page ; le résultat se dit dans la card. « Depuis mon RAG » (`wama-rag-pick.js`, route `rag_documents`, outil `read_rag_document`) joint le texte d'un document lisible au port de CONTEXTE d'une card, sans le retirer du RAG. Le NIVEAU d'un document se change après coup (`set_rag_level`, outil `set_rag_document_level`) ; depuis le 2026-12-01 il se PARTAGE par la modale des cards, sur son ancre `RagDocument` : unité principale, projet, personnes (ni le public ni une unité ancêtre, registre `rag`) — à une personne il est PROPOSÉ, et n'entre dans son rappel qu'après son accord (`ObjectGrant` `offered`, `access_requests.answer_offer`) ; le rappel suit, un redécoupage ne perd rien, le destinataire le voit sur sa page et l'en retire (`reception.hide`). Depuis le 2026-12-01, le nœud de SORTIE « Ajouter au RAG » du Studio (`rag_output`, texte seul) : la sortie d'un élément entre comme l'élément, un texte par `add_text_to_rag`, un fichier par `add_file_to_rag` — par l'aiguillage UNIQUE des sources (`memory.index.add_sources_to_rag`, 2026-12-03 : la card et le nœud tenaient chacun le leur), où un refus n'arrête pas les autres

- **Domicile** : `wama/common/static/common/js/wama-card-menu.js` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §7ter](../construction/ia/WAMA_MEMORY.md)

### Ancrage d'un texte sans temps sur des mots horodatés

Étage A de l'alignement forcé, SANS modèle : un texte fait ailleurs (export Sonal, texte) retrouve l'heure de chacun de ses mots parmi ceux d'une sortie ASR de la même audio — plus longue sous-suite commune des mots (RapidFuzz `Indel`, jamais Levenshtein, qui substitue aux ex-aequo et décale la suite). Chaque mot dit la qualité de son temps : `exact`, `estimated` (dans la durée réelle des mots corrigés), `interpolated` (rien en face). Étage B (`refine_turns`) : un aligneur ACOUSTIQUE (contrat `ForcedAlignmentBackend`, choisi au catalogue par sa tâche `alignment` et sa langue) reprend les seuls mots estimés, par fenêtres que tiennent leurs voisins sûrs, coupées entre deux mots au-delà de sa capacité ; ils deviennent `aligned`. Le module ne charge aucun modèle : il reçoit le geste d'alignement — le CHARGEMENT (choix au catalogue, installation par la route, fenêtres d'audio) est la brique `acoustic_alignment`, commune au transcriber et à l'avatar 3D, qui met aussi en doute un mot daté à cheval sur une pause de la voix (2026-11-03) et, dans une langue sans aligneur, prend les heures d'une seconde écoute (2026-12-04). Bornes (`move_boundary`, `split_turn`) : déplacer la jonction de deux tours ou couper un tour, toujours ENTRE deux mots et sans en perdre un — un texte corrigé se réancre d'abord sur la référence ASR. Plage (`replace_span`) : une plage retranscrite remplace les mots qui s'y disaient, ou remplit un blanc d'un tour neuf

- **Domicile** : `wama/common/services/word_anchoring.py` · **doc** : [wama/transcriber/TRANSCRIBER_CORRECTION.md §10.5](../../wama/transcriber/TRANSCRIBER_CORRECTION.md)
- **Module** : Ancrage d'un texte SANS TEMPS sur des mots HORODATÉS — l'étage A de l'alignement forcé.
- **API publique** (8) :
  - `timed_tokens(words: List[dict]) -> List[Tuple[str, float, float]]` — Mots horodatés (`{word, start, end}`, forme Whisper) → jetons comparables horodatés.
  - `anchor_turns(turns: List[dict], words: List[dict]) -> Optional[Tuple[List[dict], dict]]` — Donne des temps aux tours de parole `turns` (`{text, …}`) à partir des mots horodatés `words`.
  - `refine_turns(turns: List[dict], align_window, max_seconds: float, *, audio_end: Optional[float]=None) -> Tuple[List[dict], dict]` — ÉTAGE B : reprend à l'oreille les mots `estimated`/`interpolated` de tours ANCRÉS.
  - `spoken_text(words: List[dict]) -> str` — Le texte que portent des mots au format Whisper (`''.join` des mots, sans bord blanc).
  - `turn_words(turn: dict, reference: Optional[List[dict]]=None) -> Optional[List[dict]]` — Les mots horodatés d'un tour, COHÉRENTS avec son texte — ou None si le tour n'a pas de temps.
  - `move_boundary(left: dict, right: dict, at: float, reference: Optional[List[dict]]=None) -> Optional[Tuple[dict, dict]]` — Déplace la jonction entre deux tours CONSÉCUTIFS vers `at` : les mots passent d'un côté à
  - `split_turn(turn: dict, at: float, reference: Optional[List[dict]]=None) -> Optional[Tuple[dict, dict]]` — Coupe un tour en deux à `at`, entre deux mots : les mots d'avant restent, ceux d'après
  - `replace_span(turns: List[dict], start: float, end: float, words: List[dict], reference: Optional[List[dict]]=None, new_turn: Optional[dict]=None) -> List[dict]` — Remplace les mots de `turns` dont le MILIEU tombe dans [start, end] par `words` (horodatés).

### Calendrier de l'utilisateur et plages réservées

Le journal sur l'axe du TEMPS — mêmes sources (Médias, Lab, Studio), intervalle d'exécution reconstruit de RunOutcome + processing_seconds ou des champs de fin du modèle, création des lots ; PRÉVU : fin des traitements en cours (débit observé, début lu au gouverneur) et passages de purge ; plus la maintenance planifiée (beat) et ses plages RÉSERVÉES à durée mesurée (tests nocturnes). Projette, n'écrit rien

- **Domicile** : `wama/common/services/calendar.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §9bis.1](../construction/ia/WAMA_MEMORY.md)
- **Module** : Calendrier — l'activité de WAMA posée sur l'axe du TEMPS. Doc : `WAMA_MEMORY.md §9bis.1` (la vue) ; plan d'ensemble — trois natures de temps, actions programmées, placement — : `WAMA_APP_GENERATION_ROUTE.md §10.6` point 13 (« le QUAND »).
- **API publique** (18) :
  - `class CalendarEvent` — Un événement du calendrier. Volontairement MINCE, comme l'entrée du journal : le détail
  - `predicted_end(started_at, progress, now) -> datetime | None` — Fin prévue par le DÉBIT OBSERVÉ — la même règle que `wama-eta.js` côté navigateur :
  - `observed_events(user, start, end, *, now=None, queue=None) -> list[CalendarEvent]` — Items de l'utilisateur dont le dépôt, l'exécution ou la fin tombe dans `[start, end)`, plus
  - `batch_events(user, start, end) -> list[CalendarEvent]` — La création des LOTS de l'utilisateur dans `[start, end)`.
  - `expiry_events(user, start, end) -> list[CalendarEvent]` — Les purges de rétention qui toucheront l'utilisateur dans `[start, end)`.
  - `window_minutes(entry_name) -> tuple[int, str]` — Durée réservée pour une entrée beat : `(minutes, 'measured' | 'declared')`. Celle de la
  - `maintenance_windows(start, end, entry_name=None, *, planned=True) -> list[CalendarEvent]` — Occurrences des entrées beat À HORAIRE (`crontab`) dans `[start, end)` — de la seule
  - `next_occurrence(entry_name, now=None)` — Le prochain passage de l'entrée beat `entry_name` (à horaire), ou None si elle n'est pas
  - `reserved_windows(start, end, resource=None) -> list[CalendarEvent]` — Fenêtres qui RÉSERVENT une ressource (`gpu`, `cpu`), ou toutes si `resource` est `None`.
  - `reserved_window_conflicts(start, end) -> list[tuple[CalendarEvent, CalendarEvent]]` — Paires `(fenêtre réservée, autre entrée planifiée qui la chevauche)` dans `[start, end)`.
  - `declared_events(user, start, end) -> list[CalendarEvent]` — Les programmations ACTIVES que l'utilisateur voit (`ScheduledAction`, étape 3) — nature
  - `queue_events(user, start, end, entries) -> list[CalendarEvent]` — Les traitements des AUTRES dans la file GPU — couche de l'instance, ANONYME (étape 4).
  - `register_instance_layer(key, *, label, app, events)` — Inscrit `events(start, end) -> list[CalendarEvent]` comme couche de l'instance.
  - `nature_labels() -> dict` — Valeurs de la facette « Nature » : les natures de temps, la maintenance, puis les couches.
  - `instance_layer_events(user, start, end) -> list[CalendarEvent]`
  - `calendar_window(start=None, end=None, *, days_back=31, days_ahead=31, max_days=400)` — Fenêtre `[start, end)` d'une lecture du calendrier, depuis deux bornes ISO 8601 (date ou
  - `events_for(user, start, end, *, with_maintenance=True) -> list[CalendarEvent]`
  - `to_ics(events, *, host='wama', now=None) -> str` — Les événements au format iCalendar. `host` qualifie les UID (uniques et STABLES : un

### Captation générique des gestes

Middleware : telecharge/supprime/relance lus de resolver_match — zéro ligne par app

- **Domicile** : `wama/common/middleware.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §7bis](../construction/ia/WAMA_MEMORY.md)
- **Module** : Captation GÉNÉRIQUE des gestes utilisateur vers `RunOutcome`. Doc : `WAMA_MEMORY.md §7bis`.
- **API publique** (5) :
  - `app_of(match) -> str` — L'app d'une route résolue, sous le nom que connaissent les registres (`DetailRegistry`).
  - `class RequestMemoMiddleware` — Une page qui se LIT ne pose pas deux fois la même question à la base (`utils/request_memo`,
  - `class SecureCookiesOnHttpsMiddleware` — Tout cookie émis pour une requête venue en https ne repartira qu'en https.
  - `class SettingsRefusedMiddleware` — Des réglages que le schéma ne peut pas appliquer (`param_schema.SettingsRefused`) : 400, avec
  - `class RunOutcomeCaptureMiddleware` — Enregistre telecharge / supprime / relance depuis les routes de file, sans code par app.

### Catalogue & lecteur de docs

Déclare les docs de référence (famille, AUDIENCE, journal) et les rend lisibles depuis WAMA en lecture seule (page `docs`, admins) ; `check_docs` en dérive sa liste, et un test refuse que la table d'AGENTS.md cite un doc non déclaré. Sert aussi la doc DÉVELOPPEUR : ses faits (`dev_docs.py` : parcours, registres, API des briques lue par AST), écrits en `.md` par les plans. Le JOURNAL y entre seul, un fichier par mois : `manage.py roll_status` y range, mot pour mot, les blocs anciens du point d'étape

- **Domicile** : `wama/common/docs_catalog.py` · **doc** : [AGENTS.md §Trois docs, trois publics](../../AGENTS.md)
- **Module** : Catalogue des DOCS — les documents de WAMA, déclarés UNE fois, lisibles depuis WAMA.
- **API publique** (12) :
  - `class Excerpt` — Une section de la doc de construction, marquée pour le public de la doc dérivée.
  - `class Facts` — Un bloc calculé depuis les registres : `module:fonction` qui rend du markdown.
  - `class Doc`
  - `get(key: str) -> Optional[Doc]`
  - `visible_to(doc: Doc, admin: bool) -> bool` — Un compte connecté lit la doc utilisateur ; un administrateur lit tout.
  - `checked_paths() -> List[str]` — Les cibles de `check_docs` : les docs ÉCRITS À LA MAIN, dans l'ordre de déclaration.
  - `journal_paths() -> set`
  - `file_of(doc: Doc) -> Path`
  - `entry(doc: Doc) -> dict` — La fiche d'un doc pour sa card : déclaration + ce que le disque dit de lui.
  - `entries() -> List[dict]`
  - `render_doc(doc: Doc, admin: bool=True) -> dict` — `{'html', 'toc'}` du doc, tel que le lit un administrateur ou non — les liens vers une doc
  - `render_markdown(text: str, source_path: str='', visible=None) -> dict` — Markdown → `{'html', 'toc'}`. `source_path` sert à résoudre les liens relatifs ;

### Certificat https servi

Lit le certificat présenté par une vraie poignée de main avec le frontal et rougit à moins de 30 jours de son expiration : le port 80 redirige vers https, il n'y a plus de voie de secours en clair

- **Domicile** : `wama/common/management/commands/check_tls_certificate.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : check_tls_certificate — combien de jours reste-t-il au certificat que WAMA SERT ?
- **API publique** (2) :
  - `served_certificate(host: str, port: int) -> x509.Certificate` — Le certificat que présente le frontal, tel quel.
  - `class Command(BaseCommand)`

### Chiffrement RÉVERSIBLE des secrets d'utilisateur

Les clés d'API de fournisseurs cloud sont chiffrées en base, pas hachées : WAMA doit les RELIRE pour appeler le fournisseur à la place de l'utilisateur. Clé DÉRIVÉE de `SECRET_KEY` par HKDF avec une étiquette d'usage (décision Fabien : pas de clé de plus dans `.env`) — on ne chiffre pas avec la valeur qui signe les sessions. ⚠ La rotation de `SECRET_KEY` est le piège : le déchiffrement essaie la courante puis les `SECRET_KEY_FALLBACKS`, dont `rotate_secrets` ne garde que TROIS. Depuis le 2026-11-25 la même clé chiffre aussi des DONNÉES PERSONNELLES du profil (`EncryptedPersonalField` : établissement, qualité — jamais un champ que WAMA cherche en SQL) ; une valeur d'avant le chiffrement se lit telle quelle

- **Domicile** : `wama/common/utils/secret_crypto.py` · **doc** : [docs/construction/suivi/ROADMAP.md §8d](../construction/suivi/ROADMAP.md)
- **Module** : Chiffrement RÉVERSIBLE des secrets d'utilisateur stockés en base — clés d'API de fournisseurs cloud (ROADMAP §8d Phase 3, étape 4 ; décisions de Fabien du 2026-09-15).
- **API publique** (10) :
  - `class SecretStorageUnavailable(RuntimeError)` — Chiffrement refusé : aucune clé sûre (placeholder de développement). Message pour l'humain.
  - `class SecretUnreadable(ValueError)` — Déchiffrement impossible : ni la clé courante ni les fallbacks ne le lisent.
  - `storage_available() -> bool` — Peut-on enregistrer un secret maintenant ? (clé courante sûre)
  - `encrypt(plaintext: str) -> str` — Chiffre avec la clé COURANTE. Lève `SecretStorageUnavailable` sur une clé non sûre.
  - `decrypt(token: str) -> str` — Déchiffre par la clé courante, puis par les `SECRET_KEY_FALLBACKS`.
  - `reencrypt(token: str, new_secret: str, old_secrets) -> str` — Rechiffre `token` avec la clé dérivée de `new_secret`, en le lisant par `new_secret` ou
  - `class EncryptedTextField(models.TextField)` — Champ texte CHIFFRÉ au repos : l'ORM lit et écrit le CLAIR, la base ne voit que le jeton.
  - `class EncryptedPersonalField(EncryptedTextField)` — Une DONNÉE PERSONNELLE chiffrée au repos, par la même clé tournante que les secrets
  - `encrypted_columns() -> list` — (modèle, champ) de chaque `EncryptedTextField` des modèles installés. La rotation les trouve
  - `reencrypt_stored_secrets(new_secret: str, old_secrets, using: str='default') -> dict` — Rechiffre en base chaque secret stocké vers la clé dérivée de `new_secret`.

### Contrôle qualité de sortie

Note une sortie par un validateur LLM INDÉPENDANT ; signal relatif, escalade humaine

- **Domicile** : `wama/common/utils/qc.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.5](../construction/suivi/ROADMAP.md)
- **Module** : Contrôle qualité (QC) générique — primitive réutilisable, indépendante des apps.
- **API publique** (1) :
  - `assess_output_quality(task: str, input_summary: str, output: str, validator_provider: str='ollama', validator_model: str | None=None, review_threshold: float=0…` — Note la qualité d'une `output` (texte) pour une `task`, via un validateur LLM indépendant.

### Corpus système — la doc de WAMA pour l'assistant

Projette la doc DÉCLARÉE (`docs_catalog`) en fragments rappelables, découpés par section ; qui lit quoi = le prédicat du lecteur de docs ; hors du RAG des utilisateurs par construction ; outils `search_docs` / `read_doc`

- **Domicile** : `wama/common/memory/docs_corpus.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §7quinquies](../construction/ia/WAMA_MEMORY.md)
- **Module** : Corpus SYSTÈME — la doc de WAMA rendue rappelable par l'assistant. Doc : `WAMA_MEMORY.md §7quinquies`.
- **API publique** (9) :
  - `source_id_of(key: str) -> str`
  - `indexed_docs()` — Les docs qui ENTRENT au corpus : déclarés, et pas des journaux datés.
  - `visible_keys(user) -> list` — Clés des docs que `user` peut lire — le prédicat du lecteur, pas une copie.
  - `visible_chunks(user)` — Fragments de doc rappelables par `user` — la base que `recall(include_docs=True)` classe.
  - `fragments_of(doc, text: str) -> list` — `[(contenu, source_ref)]` d'un doc, dans l'ordre du texte.
  - `index_docs(*, dry_run: bool=False) -> dict` — Projette la doc déclarée vers le corpus. Rend `{'docs', 'written', 'unchanged',
  - `corpus_state() -> dict` — `{'fragments', 'vectorized', 'docs'}` — ce que le corpus contient, pour le dire.
  - `describe_hit(chunk) -> dict` — Ce qu'un fragment retrouvé dit de sa provenance : doc, section, audience, lien, date.
  - `read(user, key: str, section: str='') -> dict` — Lit UN doc déclaré : son sommaire, ou une section avec ses sous-sections.

### Divergence inter-systèmes

Désaccord entre deux sorties du même travail — signal objectif, sans avis de modèle

- **Domicile** : `wama/common/services/divergence.py` · **doc** : [wama/transcriber/TRANSCRIBER_CORRECTION.md §8.3](../../wama/transcriber/TRANSCRIBER_CORRECTION.md)
- **Module** : Divergence inter-systèmes — un signal de qualité qui est un FAIT, pas un avis.
- **API publique** (3) :
  - `divergence_texte(a: str, b: str) -> float` — Désaccord entre deux transcriptions d'un même passage : 0.0 = identiques, 1.0 = tout diffère.
  - `divergence_segments(reference, comparaison) -> dict` — Compare deux découpages en segments du même média et rend le désaccord PAR SEGMENT.
  - `zones_a_verifier(resultat: dict, niveau_minimal: str='attention') -> list` — Les segments à montrer à l'humain en priorité — c'est l'usage final du signal.

### Docs dérivées par plan

Un PLAN déclaré dans le catalogue des docs (extraits de sections marquées + faits de registre) produit un `.md` versionné, écrit par `doc_facts` ; `--check` refuse un fichier qui n'est plus ce que son plan produit — la confrontation doc → doc, gratuite parce que la dérivation est mécanique. Pour l'UTILISATEUR, une PORTE registre retient les intentions et ce que le registre ne confirme pas

- **Domicile** : `wama/common/doc_plans.py` · **doc** : [docs/construction/suivi/ROADMAP.md §25](../construction/suivi/ROADMAP.md)
- **Module** : Les docs DÉRIVÉES, construites par PLAN (ROADMAP.md §25.1 ③).
- **API publique** (5) :
  - `class PlanError(ValueError)` — Un plan qui ne se construit pas — cassé, jamais approximé.
  - `gate_unverifiable(chemin: str) -> Optional[str]` — Pourquoi une porte ne peut pas être VÉRIFIÉE (registre inconnu, ou sans fiches) ; `None`
  - `gate_closed(chemin: str) -> Optional[str]` — Pourquoi le registre ne confirme PAS ce que la porte désigne ; `None` si elle est ouverte.
  - `excerpt_markdown(texte: str, section: str, audience: str, source_path: str, target_path: str, title: str='', gate: Optional[Callable[[str], Optional[str]]]=Non…` — Les lignes markdown d'UN extrait : la section (et ses sous-sections destinées au même
  - `build(doc) -> str` — Le `.md` complet d'une doc dérivée, tel que son plan le produit AUJOURD'HUI.

### Envoyer vers (chaînage progressif, hors studio)

La SORTIE d'une card devient l'ENTRÉE d'une autre app, sans passer par le studio. RÉSOLVEUR en lecture seule : il rend les chemins de sortie (clé canonique `result_file`/`result_files` du schéma de détail), les apps ÉLIGIBLES et l'URL de l'endpoint. L'envoi lui-même passe par `filemanager:api_import` — celui qui sert déjà « Envoyer vers… » — donc aucun second dispatch et aucune garde de chemin recopiée. ⚠ Les destinations sont DÉRIVÉES de trois conditions (importeur, extension déclarée, accès) et jamais listées : c'est la leçon du Geste 14, où le menu offrait trois apps que le serveur refusait. Une app qui ne prendrait qu'une PARTIE des fichiers n'est pas offerte — un envoi partiel silencieux ferait croire le résultat entier transmis. Une app SANS PAGE qui déclare recevoir des fichiers DÉSIGNÉS (`register_pageless_tool(receives_designations=True)` — l'assistant, 2026-11-17) est offerte par déclaration, accès et règle de la désignation (`check_designation`) : la page lui livre les chemins par l'événement du glisser (`filemanager:designate`), rien n'est importé. Une app qu'un fichier seul ne lance pas, mais dont la card le PREND (`attaching_apps`, 2026-12-26 — l'Avatarizer attend un son, le Composer une consigne), est offerte pour le JOINDRE : sa page s'ouvre, le fichier désigné sur le port de sa nature (`WamaImport.arrive`), rien n'est copié ni créé. Porte aussi l'INVERSE (2026-09-18) : `item_for_output_path` — de quel élément un chemin de `media/` est la SORTIE (candidats par requête, CONFIRMATION par l'adapter), route `api/element-pour-chemin/` — ce qui donne à l'arbre les gestes d'élément

- **Domicile** : `wama/common/services/send_to.py` · **doc** : [docs/construction/architecture/WAMA_VERIFICATION.md](../construction/architecture/WAMA_VERIFICATION.md)
- **Module** : ENVOYER VERS — la sortie d'une card devient l'entrée d'une autre app.
- **API publique** (12) :
  - `sorties_de(surface: str, instance) -> list` — Chemins RELATIFS à `media/` des sorties DÉCLARÉES de cet élément.
  - `result_paths(surface: str, instance) -> list` — Les sorties DÉCLARÉES de cet élément (`sorties_de`), en chemins ABSOLUS de fichiers présents
  - `batch_outputs(surface: str, batch, viewer=None) -> tuple` — Les sorties DÉCLARÉES de tous les éléments d'un LOT — `(chemins, éléments, sans_sortie)`.
  - `rendered_formats(surface: str, instance) -> list` — `[{format, label, icon}]` — les formats que cette card late-binding sait RENDRE, dans
  - `format_destinations(user, formats) -> list` — Chaque format, avec les apps qui reçoivent son extension (`destinations` : les trois
  - `render_for_sending(surface: str, elements, formats, user) -> list` — Rend chaque format de chaque élément, et range le fichier dans les sorties de l'app de
  - `item_for_output_path(user, chemin: str, *, visible: bool=False, carried: bool=False)` — L'élément dont `chemin` (relatif à `media/`) est une SORTIE déclarée — `(surface,
  - `attaching_apps(user, paths) -> list` — `[(app, chemins)]` des apps qui ne CRÉENT rien d'un fichier seul mais dont la card d'entrée le
  - `designation_receivers(user) -> list` — Les apps SANS PAGE qui reçoivent des fichiers DÉSIGNÉS (`register_pageless_tool(
  - `designable(user, path) -> bool` — Ce chemin passe-t-il LA règle d'une désignation (`media_paths.check_designation` :
  - `destinations(user, chemins, partiel: bool=False) -> list` — Apps qui savent RECEVOIR ces fichiers. Trois conditions, toutes nécessaires.
  - `destinations_dossier(user, folder: str='') -> list` — Apps qui savent recevoir un DOSSIER entier : importeur + accès (`_apps_receveuses`).

### Faits en ligne (balises de registre)

Une balise `WAMA:FAIT(registre/clé/champ)` dans un .md va chercher sa valeur dans le registre (`Registry.entries`) ; `doc_facts` la régénère, `--check` la confronte, et une balise qui ne se résout pas est CASSÉE. Généralise les blocs `WAMA:FAITS` (une fonction par fait) à n'importe quel champ de registre

- **Domicile** : `wama/common/fact_tags.py` · **doc** : [docs/construction/suivi/ROADMAP.md §25](../construction/suivi/ROADMAP.md)
- **Module** : Faits EN LIGNE dans les `.md` — une balise qui va chercher sa valeur dans un registre.
- **API publique** (5) :
  - `class FactError(ValueError)` — Une balise qui ne se résout pas — cassée, pas approximée.
  - `entries(registre: str) -> Dict[str, dict]` — Les fiches d'un registre, par clé.
  - `render_value(valeur) -> str` — Une VALEUR en texte d'une ligne. Une structure (dict) est refusée : une balise cite une
  - `resolve(chemin: str) -> str` — La valeur ACTUELLE que désigne un chemin de balise.
  - `refresh_text(texte: str) -> Tuple[str, int, List[Tuple[str, str]]]` — Régénère toutes les balises d'un texte : `(texte neuf, nombre de balises, erreurs)`.

### Faits vérifiables sans source (année, courriel, téléphone)

Ce qu'un texte écrit par un modèle affirme de vérifiable sans modèle — une année, une adresse électronique, un numéro de téléphone — confronté aux SOURCES qu'il avait sous la main ; rend ce qu'aucune ne porte. La boucle de l'assistant refuse ainsi, AVANT l'outil, un appel qui ÉCRIT une donnée inventée (`assistant_engine._unsourced_write_facts`) : contrôle, pas consigne

- **Domicile** : `wama/common/utils/source_facts.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : Les FAITS VÉRIFIABLES d'un texte, et ceux qu'aucune source ne porte (2026-11-05).
- **API publique** (2) :
  - `checkable_facts(text: str) -> list` — Les faits vérifiables de `text`, dans leur ordre d'apparition, sans doublon :
  - `unsourced_facts(text: str, sources) -> list` — Les faits vérifiables de `text` qu'AUCUNE source ne porte (`sources` : un texte ou une

### File globale GPU (où en est chaque tâche)

Lue, jamais devinée : ce qui tourne au gouverneur, ce que le worker GPU TIENT au broker (`unacked` : tâche en cours non déclarée, orphelin écarté, différé à son échéance), ce qui attend dans les listes dans l'ordre de consommation. Heures prévues = somme de durées MESURÉES (file sérielle) ; place et durée des traitements des autres, jamais leur titre (une tâche système se nomme). Nourrit le placement `auto`, la pastille « En file », le calendrier et l'API de l'assistant (`place_of`)

- **Domicile** : `wama/common/services/global_queue.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : La FILE GLOBALE de WAMA — où en est chaque traitement GPU, pour tous (calendrier, étape 4). Doc : `WAMA_APP_GENERATION_ROUTE.md §10.6` point 13.8 ; la vue : `WAMA_MEMORY.md §9bis.1`.
- **API publique** (12) :
  - `class QueueEntry`
  - `broker_messages(queue=GPU_QUEUE, client=None) -> list[dict]` — Messages en ATTENTE sur `queue`, dans l'ordre où le worker les prendra.
  - `held_messages(queue=GPU_QUEUE, client=None, *, keys=('unacked', 'unacked_index')) -> list[dict]` — Messages DÉLIVRÉS à un worker de `queue` et pas encore confirmés — la table `unacked`.
  - `note_consumer_ready(queues, at=None) -> None` — Note l'instant où un worker consommant `queues` est PRÊT (`wama/celery.py`, `worker_ready`).
  - `consumer_ready_at(queue=GPU_QUEUE)` — Instant de démarrage du worker de `queue`, ou None s'il n'est pas connu (cache perdu,
  - `typical_seconds(model, _cache=None) -> tuple[float, str]` — Durée TYPIQUE d'un traitement de `model` : `(secondes, 'measured' | 'declared')`.
  - `snapshot(now=None, *, running=None, queued=None, held=None, ready_at=None) -> list[QueueEntry]` — La file GPU telle qu'elle s'exécutera : en cours, puis en attente, avec des heures PRÉVUES.
  - `free_at(now=None, entries=None)` — Instant où la file GPU sera VIDE, d'après l'instantané.
  - `visible_items(viewer, keys) -> set` — `{(model_label, str(id))}` des éléments que `viewer` peut VOIR parmi `keys`
  - `start_unknown(entry, entries) -> bool` — Le début de `entry` ne se prévoit pas : elle ATTEND derrière une tâche qui a dépassé sa durée typique
  - `for_user(user, now=None, entries=None) -> list[dict]` — Les éléments de `user` dans la file, avec leur place et le nombre de tâches devant eux.
  - `place_of(obj, viewer, entries=None, seen=None) -> dict | None` — Où en est l'élément `obj` dans la file GPU, vu par `viewer` — None s'il n'y est pas.

### Fuites de secrets

gitleaks sur l'historique git COMPLET, aucune ligne d'attribution dans les messages, et vérifie que les hooks git versionnés (pre-commit, commit-msg, pre-push — ce dernier voit aussi les commits faits par commit-tree) sont en place et non dérivés : un hook mort est une garde silencieusement absente, donc rouge et pas warning

- **Domicile** : `wama/common/management/commands/check_secret_leaks.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.10](../construction/suivi/ROADMAP.md)
- **Module** : check_secret_leaks — fuites de secrets dans l'HISTORIQUE GIT COMPLET (gitleaks), lignes d'attribution dans les messages, et présence des hooks git qui empêchent d'en créer.
- **API publique** (2) :
  - `binaire_gitleaks() -> Path`
  - `class Command(BaseCommand)`

### Intégrité des gabarits

Attrape la famille de fautes qui a récidivé SEPT fois : le commentaire `{# … #}` MULTI-LIGNE, que le lexer de Django (pas de re.DOTALL) rend en TEXTE littéral — et le nom de balise avaleuse écrit dans un commentaire. Un scan de 5 s contre des diagnostics qui ont coûté des sessions. Depuis le 01/09, signale AUSSI tout `{% load %}` vers une bibliothèque de balises absente (garde posée le jour où un retrait de templatetag a laissé son load — page reader en TemplateSyntaxError)

- **Domicile** : `wama/common/management/commands/check_templates.py` · **doc** : [AGENTS.md](../../AGENTS.md)
- **Module** : Intégrité des gabarits Django — le piège du commentaire `{# … #}` MULTI-LIGNE.
- **API publique** (2) :
  - `scanner(base=None)` — Renvoie la liste des défauts : [{fichier, ligne, genre, extrait}].
  - `class Command(BaseCommand)`

### Intégrité doc → code

Vérifie que chaque chemin, ligne et renvoi .md cité par la doc ET par les skills existe encore ; gate nocturne sur les CIBLES distinctes, pas sur les références. `--closes <commit>` (ou une plage, ou un message) classe les lignes OUVERTES de toute la doc par ressemblance avec un livrable : celles qu'il vient peut-être de solder

- **Domicile** : `wama/common/management/commands/check_docs.py` · **doc** : [AGENTS.md §Fichiers de référence](../../AGENTS.md)
- **Module** : Vérifie MÉCANIQUEMENT que les docs de référence disent vrai sur le code.
- **API publique** (1) :
  - `class Command(BaseCommand)`

### Journal transversal de l'utilisateur

Tout ce qu'il a lancé, toutes apps — DÉRIVÉ de detail_registry, aucune ligne par app

- **Domicile** : `wama/common/services/journal.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §9bis](../construction/ia/WAMA_MEMORY.md)
- **Module** : Journal de l'utilisateur — agrégat transversal de ce qu'il a lancé dans WAMA. Doc : `WAMA_MEMORY.md §9bis`.
- **API publique** (9) :
  - `class SourceJournal` — Un modèle dont les items entrent au journal.
  - `app_queue_url(app)` — Page de file d'une app, `''` si elle n'en déclare pas.
  - `family_queue_url(family, model=None)` — La page de file où vit un élément de la FAMILLE `family` (clé du `DetailRegistry`), `model`
  - `enregistrer_source(app, model, *, champ_date=None, champ_user='user')` — Ajoute une source hors `detail_registry` — point d'extension des mondes lab/data/transverse.
  - `sources()` — Toutes les sources du journal. Dérivées de `detail_registry` + les inscriptions explicites.
  - `class Entree` — Un item au journal. Volontairement MINCE — le détail vient des endpoints transversaux.
  - `entrees(user, *, mondes=None, apps=None, depuis=None, jusqu_a=None, limite=50, offset=0, avec_gestes=True, tri='recent', statut='all', q='')` — Rend `(liste d'Entree triée, total)`.
  - `compter_par_app(user, **kwargs)` — Répartition par app — alimente les filtres de la page sans requête supplémentaire côté vue.
  - `count_by_app_per_user()` — `compter_par_app` pour TOUS les comptes d'un coup : `{user_id: [rows]}`, une requête

### L'assistant, CLIENT MCP de la surface de développement

Le moteur de l'assistant RELAIE les outils `dev_*` (rôles wama-dev-ai, bac à sable) à la surface « wama-dev » par le protocole — process séparé, §16 tenu : rien n'est importé, la porte (droits à chaque appel, arguments admis) reste celle du serveur. Annoncés aux seuls développeurs/admins ; serveur absent = aucun outil, l'assistant répond quand même. Étape 5 de §8d, moitié dev (2026-09-22). Il porte l'adresse et le jeton de TOUTE surface (`surface_url`, `api_key`), lus aussi par l'abonnement Claude Code et la mesure (2026-10-23)

- **Domicile** : `wama/common/services/mcp_client.py` · **doc** : [docs/construction/suivi/ROADMAP.md §8d](../construction/suivi/ROADMAP.md)
- **Module** : Client MCP du moteur de l'assistant — la surface « wama-dev » vue DEPUIS l'assistant (ROADMAP §8d Phase 3, étape 5, moitié « outils de dev » ; demande de Fabien du 2026-09-22 : « améliorer WAMA depuis l'assistant, sans forcément passer par Claude, uniquement pour les rôles admin et dev »).
- **API publique** (10) :
  - `is_dev_tool(name: str) -> bool`
  - `surface_url(surface: str) -> str` — Adresse de l'endpoint MCP d'une surface (`mcp_server.SURFACE_WAMA` / `SURFACE_DEV`) — le
  - `dev_surface_url() -> str` — Adresse de l'endpoint MCP de la surface dev.
  - `api_key(user) -> str` — Le jeton d'API WAMA du compte — l'identité de tout client MCP (`mcp_server.user_for_token`),
  - `dev_tools_for(user) -> list` — Outils de développement que l'assistant peut ANNONCER à `user` :
  - `dev_surface_unreachable(user) -> bool` — Le compte est développeur et la surface n'a pas répondu à sa dernière lecture
  - `tools_block(tools: list, unreachable: bool=False) -> str` — Bloc de prompt des outils de dev — MÊME forme que `tool_api.build_tools_list`
  - `call_dev_tool(user, name: str, arguments) -> dict` — Relaie UN appel d'outil de dev à la surface, et rend son résultat comme `execute_tool`
  - `result_dict(result) -> dict` — Un résultat d'appel MCP comme `execute_tool` le rend. Une image ou un son n'entre pas au
  - `surface_tool_names(user, surface: str) -> list` — Les noms des outils qu'une surface du serveur ANNONCE à `user`, lus par le protocole MCP

### L'assistant, client MCP de programmes EXTERNES (Blender…)

Un serveur MCP écrit par un tiers : DÉCLARÉ au registre des sources externes (famille `mcp`, commande stdio ou adresse) ou AJOUTÉ par un administrateur sur « Serveurs MCP », par son adresse. Une session par tour (`one_session_per_turn`), sa clé d'instance en en-tête, sa liste lue en entier. Réservé aux administrateurs ; tout outil dont on ne SAIT pas qu'il ne fait que lire attend l'accord, montré l'appel ENTIER et sa raison (`pending_actions`, relais « external ») — pour un serveur ajouté, seul ce qu'un administrateur a validé, tant que le serveur ne change pas l'outil ; aucune variable de WAMA ne part chez le tiers (2026-12-24). MODE AUTO des accords (réglage « Accords », 2026-12-25) : un outil dont la source déclare l'argument de code (`mcp_code_args`) part seul quand `code_risks` — lecture AST par LISTE BLANCHE, comme `source_safety` — n'y relève rien : constructions et noms en liste blanche (types de nœuds, intégrées pures, aucune liaison d'une intégrée ni d'attribut d'introspection), modules et espaces d'appels déclarés (`mcp_code_gates`), aucun nom risqué hors d'un déplacement déclaré ou d'un retrait qu'une COPIE prise avant l'action rend réversible (`saved_before`, `mcp_backup`). LE REGARD (`mcp_inspect`, 2026-12-25) : un script de WAMA exécuté dans le programme, qui rend des vues et des défauts MESURÉS après chaque action, et à la demande (`mcp_<source>_inspect`)

- **Domicile** : `wama/common/services/mcp_external.py` · **doc** : [docs/construction/suivi/ROADMAP.md §8d](../construction/suivi/ROADMAP.md)
- **Module** : L'assistant, client MCP de programmes EXTERNES (Blender…) — `ROADMAP §8d` Phase 3 étape 5, l'autre moitié ; demande de Fabien du 2026-12-24 : « que WAMA puisse se connecter à des outils via MCP ».
- **API publique** (24) :
  - `servers() -> list` — Les serveurs MCP externes, déclarés ou ajoutés, CONFIGURÉS sur cette instance.
  - `is_external_tool(name: str) -> bool`
  - `allowed(user) -> bool`
  - `tool_name(source: str, name: str) -> str` — Le nom sous lequel l'assistant connaît l'outil. Un nom raccourci ou nettoyé porte une marque du
  - `turn_sessions()` — Le temps d'un tour : les sessions qui s'y ouvrent servent à tous ses appels, et se ferment à la
  - `one_session_per_turn(turn)` — Décorateur du moteur : tout le tour sous `turn_sessions`.
  - `list_tools(source: str, refresh: bool=False) -> tuple` — `(outils, erreur)` d'un serveur : ce qu'en dit `_described`, plus `read_only`. La liste est gardée
  - `tools_for(user) -> tuple` — `(outils, serveurs injoignables)` que l'assistant peut ANNONCER à `user` — vide pour qui n'est
  - `tools_block(tools: list, down: list=()) -> str` — Le bloc du prompt, même forme que `tool_api.build_tools_list`.
  - `program_of(name: str) -> str` — La clé du programme dont `name` est un outil, '' sinon.
  - `code_risks(source, code) -> list` — Ce que le code Python `code`, envoyé au programme `source`, ferait de RISQUÉ — [] : rien, il peut
  - `approvals_mode(user) -> str` — Le réglage « Accords » de l'assistant (`assistant.params`, 2026-12-25) : 'auto' ou 'always'. Un
  - `approval_reasons(user, name: str, arguments=None) -> list` — POURQUOI cet appel attend l'accord de l'utilisateur — [] : il part sans. LE MODE AUTO des accords
  - `needs_approval(user, name: str, arguments=None) -> bool` — L'utilisateur doit-il donner son accord ? (`approval_reasons`) Un outil inconnu ou interdit au
  - `look_after(user, steps: list, pictures_for=lambda: None) -> list` — Les VUES prises après les actions accordées de `steps` : une par programme touché dont la source
  - `view_after(user, name: str, result: dict, pictures: list | None) -> dict` — Le résultat d'une action partie SANS accord (mode auto, `approval_reasons`) complété de la vue de son
  - `call_tool(user, name: str, arguments, approved: bool=False, pictures: list | None=None) -> dict` — Appelle UN outil externe et rend son résultat comme `execute_tool` (un dict ; une erreur porte
  - `probe(source: str) -> dict` — La sonde de la page « Sources externes » : le serveur s'ouvre-t-il, et quels outils annonce-t-il ?
  - `reported_tools(source, report: dict | None) -> list` — Les outils de `source` d'après le dernier relevé de la page (`external_sources.last_report`), avec
  - `add_server(user, label: str, address: str, api_key: str='') -> dict` — Ajoute un serveur joint par une ADRESSE, puis lit ses outils : tous demandent l'accord tant que
  - `validate_reads(source: str, names: list) -> dict` — Les outils que l'administrateur déclare de simples lectures — la liste ENTIÈRE, elle remplace la
  - `remove_server(source: str) -> bool` — Retire un serveur ajouté, avec son adresse et sa clé.

### L'entrée d'une card déposée, relue dans le dossier connecté

Les résultats déposés à côté de la source, WAMA efface SA copie de travail de l'entrée (2026-12-04, décision de Fabien) — si la source est là, identique octet pour octet, et qu'aucune autre card ni aucun traitement ne tient la copie. Le champ fichier ne change pas : `read_path` (et `media_paths.resolve_media_file`, qui sert `/media/`) lit le fichier du dossier connecté à cette adresse ; `restore` le recopie avant un traitement (squelette commun) ou un transfert ; `unreadable` dit pourquoi il ne se lit plus. Le fichier de l'utilisateur n'est jamais écrit. L'état vit en table (`LightenedInput`, tant que la copie n'est pas revenue) et garde son NOM pris, jusque dans le stockage des fichiers (`common/utils/media_storage.py`) ; rien n'est déclaré par app. Depuis le 2026-12-21 (décision de Fabien), un fichier de dossier connecté n'est même plus copié : POINTÉ par un lien enregistré à l'adresse de la card (`point`, appelé par `media_paths.reference_or_copy`), que seule la frontière de `media/` accepte (`registered_pointer`), que la sauvegarde ne suit pas et que son tirage garde (`mirror_sync` n'écrit jamais à travers un lien), qu'un retrait ou le gestionnaire de fichiers ôte seul (`drop_pointer`) et qu'un transfert matérialise (`materialize`) ; une card partagée n'est plus allégée (`sharing.is_shared`) ; un plafond réglable fait copier les petits (`accounts.limits`, `mount_copy_mb`). Au PARTAGE (2026-12-22), la modale (et l'outil `share_item` de l'assistant) propose de copier dans WAMA ce que l'élément ne lit que dans un dossier connecté (`held_in_folder`, `require_readable` avant de partager, puis `bring_into_wama` en tâche de fond `common.copy_connected_inputs`, lus par `sharing`) ; la médiathèque, qui garde ses fichiers en local, COPIE un tel fichier (`add_file_to_library`)

- **Domicile** : `wama/common/services/light_inputs.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Une card déposée ne garde pas de seconde copie de son ENTRÉE (2026-12-04, décision de Fabien).
- **API publique** (21) :
  - `class InputUnreachable(RuntimeError)` — L'entrée d'une card allégée ne peut pas être relue ; le message est pour l'utilisateur.
  - `point(source, dest: Path, *, user, ref: str, folder: str) -> None` — Pose à `dest` (sous MEDIA_ROOT, nom libre choisi par l'appelant) le LIEN vers `source`, fichier du
  - `registered_pointer(rel: str)` — Le fichier où mène le lien de `rel`, s'il est un lien que WAMA a posé et qui mène TOUJOURS dans le
  - `is_pointer(rel: str) -> bool` — `rel` est-il une entrée POINTÉE (un lien enregistré) — vivant ou rompu ?
  - `drop_pointer(rel: str) -> bool` — Plus aucune card ne désigne cette entrée pointée : le LIEN part (jamais le fichier où il mène) avec
  - `materialize(card) -> list` — COPIE dans WAMA, à leur adresse, les entrées POINTÉES de `card` — un transfert (le nouveau
  - `bring_into_wama(card) -> list` — Ce que `card` ne lit que dans un dossier connecté revient DANS WAMA : l'entrée allégée est recopiée
  - `held_in_folder(cards) -> dict` — Les entrées que ces cards ne lisent que dans un dossier connecté — allégées ou pointées : leur
  - `name_taken(rel: str) -> bool` — Ce chemin (relatif à MEDIA_ROOT) est-il celui d'une entrée allégée ? Il n'est pas libre, même si
  - `in_folder_only(rel: str) -> bool` — Une card désigne-t-elle encore cette entrée allégée ? Ses fichiers dérivés (copie de lecture, onde)
  - `lightened_paths(folder: str='') -> set` — Les entrées qui ne sont que dans un dossier connecté (sous `folder` s'il est dit) — pour l'audit des
  - `follow(old: str, new: str, *, folder: bool=False) -> None` — Le dossier (ou le nom) a changé dans WAMA : l'adresse suit, avec celle des cards
  - `forget(rel: str) -> None` — Plus aucune card ne désigne cette entrée : son adresse redevient libre.
  - `only_in_folder(card) -> bool` — La card a-t-elle une entrée que WAMA ne garde pas — allégée, ou pointée ?
  - `read_path(rel: str) -> str` — Le fichier disque à LIRE pour un chemin relatif à MEDIA_ROOT : celui de WAMA, sinon celui du
  - `is_linked(rel: str) -> bool` — `rel` est-il un lien enregistré par WAMA ? Le disque d'abord (`lstat`, sans requête) : la plupart
  - `unreadable(rel: str) -> str` — Pourquoi l'entrée allégée (ou pointée) `rel` ne se lit pas, en une phrase ; '' quand elle se lit,
  - `require_readable(card) -> None` — Lève `InputUnreachable` si une entrée allégée de `card` ne se lit pas.
  - `designation(rel: str, user) -> str` — L'adresse `mounts/…` d'une entrée allégée pour SON propriétaire : ce qu'il désigne en la renvoyant
  - `lighten(card) -> list` — Efface la copie de travail des entrées de `card`, dont les résultats viennent d'être déposés, et de
  - `restore(card) -> list` — Remet dans WAMA les entrées allégées que `card` va lire — avant un traitement, un transfert — et

### La filiation : ce qui est issu de quoi

UNE table (`LineageLink`, décision de Fabien du 2026-12-26, `ROUTE §10.7.17`) : un lien va d'une SOURCE — un élément à l'adresse commune (`process_runs.address`), un fichier ou une adresse (`source_path`), ou les deux — vers ce qui en est ISSU, écrit au geste qui le produit (`record`) et lu par une brique (`issued_from`, `origins`, `still_issued` : un issu ne perd sa source qu'avec la DERNIÈRE origine vivante). Marche ① : les documents du RAG — l'élément versé, le fichier, la page, le texte saisi ou téléversé, le texte gardé au dépôt d'une card (`memory.index.kept_text_origin`) ; l'effacement RGPD, la confirmation d'une suppression (`others`) et « source disparue » le lisent, une cession ne le coupe plus. Marche ② : l'entrée d'une card (`provenance.sync_input_lineage`), l'asset rangé, le fichier libéré (issu-fichier, `derived_path`), ce qui est tiré d'un média pour son aperçu (`video_compat.note_derived`) ; `repoint` fait suivre les liens (`follow`) ; la vue « Vient de / En sont issus » de la fenêtre « Informations » (`of_file`). ⏳ Marche ③ (cards, ⧉, Studio, la composition de D12)

- **Domicile** : `wama/common/services/lineage.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7.17](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : La FILIATION — ce qui est issu de quoi, une lecture pour tout WAMA (`ROUTE §10.7.17`).
- **API publique** (12) :
  - `address(obj) -> dict` — L'adresse d'un élément — celle de `process_runs.address`, la convention commune
  - `record(derived, *, relation, source=None, path='', derived_path='', gesture='', user=None)` — Écrit « `derived` (un élément) ou `derived_path` (un fichier) est issu de `source` (un
  - `replace_sources(derived, relation, wanted, *, user=None) -> None` — Les liens `relation` de `derived` deviennent EXACTEMENT `wanted` (`{(chemin, geste)}`) : une
  - `issued_from(instances=(), paths=(), *, model=None)` — Les liens dont la SOURCE est l'un de ces éléments ou l'un de ces fichiers — ce qui en est
  - `origins(derived_model, ids)` — `{id de l'issu (texte): [liens]}` — d'où vient chacun de ces éléments, en une requête.
  - `source_alive(link) -> bool` — La source de ce lien vit-elle encore ? Un élément se cherche ; une origine sans élément (un
  - `still_issued(links, leaving=()) -> list` — Parmi `links` (les origines d'UN issu), celles qui le portent encore quand les liens
  - `forget(derived) -> int` — L'issu `derived` n'existe plus : ses liens partent (ce qui le désignait ne désigne plus rien).
  - `forget_files(paths) -> int` — Ces fichiers tirés d'un média n'existent plus (`video_compat`) : leurs liens partent.
  - `follow(old, new, *, folder=False) -> int` — Le fichier (ou le dossier) `old` est devenu `new` : les liens qui le désignent — comme source
  - `connect_signals()` — Un issu qui part emporte ses liens (`CommonConfig.ready`) : un document du RAG — par son
  - `of_file(path, user) -> dict` — La VUE DE FILIATION de `path` (relatif à `media/`, ou `mounts/<id>/…`), pour `user` :

### Langue des identifiants (budget)

Relève par AST les identifiants de code FRANÇAIS (classes, fonctions, arguments, variables, alias d'import ; accents = signal certain) et les borne par un BUDGET QUI NE PEUT QUE DESCENDRE : aucun chantier de renommage exigé, mais l'AJOUT devient impossible. Les méthodes `test_*` sont la seule exemption de doctrine ; les noms de classes de test le sont par défaut (zone grise, `--strict-classes` en donne le chiffre). Le test refuse aussi un budget qui garde de la MARGE — une marge est une autorisation d'en ajouter

- **Domicile** : `wama/common/management/commands/check_identifier_language.py` · **doc** : [AGENTS.md §Langue des identifiants](../../AGENTS.md)
- **Module** : Confronte la LANGUE des identifiants de code a la doctrine (AGENTS.md : « tout identifiant de code en ANGLAIS — les tests COMPRIS depuis le 2026-09-19 ; commentaires, docstrings et textes affiches restent en francais »).
- **API publique** (8) :
  - `is_french(name: str) -> bool`
  - `is_test_class(kind: str, name: str) -> bool`
  - `python_files(base: Path)` — Les `.py` du périmètre. Les jumelles bac à sable (`wama/<app>_NN/`, forme
  - `scan_test_names(base: Path)` — (francais, total) parmi les methodes `test_*` — la dette que le budget n'attrape PAS.
  - `roots_of(by_file)` — Radical francais -> nombre d'identifiants qui le portent. C'est l'outil de PILOTAGE :
  - `scan(base: Path, with_test_classes: bool=False)` — (total, par fichier, compteur de noms) — le relevé complet, sans rien écrire.
  - `counts(base: Path) -> dict` — Les TROIS comptes, additifs — c'est la seule lecture dont la commande et le test ont
  - `class Command(BaseCommand)`

### Les résultats déposés à côté de leur source (dossier connecté)

Une card née d'un fichier d'un dossier CONNECTÉ laisse une copie de ses résultats à côté de lui, et les fichiers de ses étapes dans `<source>_<app><id>/` (2026-12-02, demande de Fabien ; décision du 2026-08-25 : une copie, jamais un déplacement). Option du dossier (`MountedFolder.place_outputs`), demandée par le squelette commun pour toutes les apps, exécutée à part (`common.place_outputs`). La source se lit dans la provenance, les fichiers par l'écrivain du ⬇ ; le journal `RunOutcome` (`depose`) dit ce que la card a déposé : une relance remplace cela, jamais un fichier de l'utilisateur ; un échec le prévient, la card reste réussie

- **Domicile** : `wama/common/services/output_placement.py` · **doc** : [docs/construction/ui/BATCH_FORMAT.md](../construction/ui/BATCH_FORMAT.md)
- **Module** : Déposer les sorties d'une card AUPRÈS de son fichier d'entrée, dans le dossier CONNECTÉ d'où il vient (2026-12-02, demande de Fabien : « placer les fichiers intermédiaires et de sorties à côté des fichiers d'entrée pointés […] retrouver directement ses fichiers dans son dossier local ou distant sans avoir à tout télécharger puis réorganiser »).
- **API publique** (6) :
  - `destination_of(item)` — `(dossier absolu, chemin virtuel de la source, dossier connecté)` où déposer les sorties, ou None :
  - `place(item) -> dict | None` — Dépose les sorties de la card auprès de sa source : les résultats à côté d'elle, les fichiers des
  - `without_placed(paths: list, user) -> list` — Les fichiers d'un dossier connecté RENVOYÉ en entier, sans les résultats que WAMA y a déposés :
  - `request_placement(item) -> bool` — Demande le dépôt des sorties d'une card qui vient d'aboutir — appelé par le squelette commun.
  - `placed_by(item) -> dict | None` — Le dernier dépôt de la card (`{'folder', 'files', 'error'}`), ou None — ce que dit l'assistant ;
  - `set_placement(user, folder: str, enabled: bool)` — Pose l'option sur un dossier connecté de `user`, désigné par `mounts/<id>` (ou un chemin dedans)

### Marquage des sections de doc

Une balise `WAMA:SECTION(audience=…; type=…; nature=…; etat=…)` sous un titre dit à qui la section parle (développeur, utilisateur), quel genre de texte elle est (tutoriel, guide, référence, explication) et si elle CONSTATE ou VISE ; une sous-section hérite. `check_docs` contrôle le vocabulaire et la double vérification (constat ⇒ ✅, intention ⇒ 🔄/⏳) ; `extract` sert les docs dérivées

- **Domicile** : `wama/common/doc_sections.py` · **doc** : [docs/construction/suivi/ROADMAP.md §25](../construction/suivi/ROADMAP.md)
- **Module** : Marquage des SECTIONS de la doc de construction — à qui elles parlent, quel genre de texte elles sont, et si elles CONSTATENT ou VISENT (ROADMAP.md §25.1 ②).
- **API publique** (6) :
  - `section_number(title: str) -> str` — Le numéro qui ouvre un titre de section (« 10.6 » pour « §10.6 — LE PIPELINE… »), en
  - `code_fence(line: str, opened: str='') -> Tuple[bool, str]` — La règle des blocs de code de Markdown (CommonMark §4.5), UNE fois pour tous les lecteurs
  - `class Section`
  - `parse_attrs(raw: str) -> Tuple[Dict[str, object], List[str]]` — `audience=…; type=…` → attributs + erreurs (vocabulaire ET double vérification).
  - `sections(texte: str) -> Tuple[List[Section], List[Tuple[int, str]]]` — Les sections d'un `.md` avec leurs attributs (propres ou hérités) + les erreurs de
  - `extract(texte: str, audience: str, type_: Optional[str]=None) -> List[Section]` — Les sections destinées à un public (et à un type, si précisé), dans l'ordre du texte.

### Modèles de NIVEAU DÉVELOPPEMENT (bridage « qualité max »)

UN domicile pour « quel modèle a le droit de travailler sur le code » : plancher sur le score coding du banc tiers (≥ 40) + déclaration explicite pour le seul distant non mesuré (albert:gpt-oss-120b), curseur imposé à 100 (réflexion), distants SOUVERAINS admis dès « cloud si saturé », et REFUS lisible plutôt qu'un petit modèle en repli. Lu par la surface de développement et par les rôles wama-dev-ai (`role_utils.resolve_model`) ; l'assistant ne BASCULE plus de modèle (bridage levé le 2026-10-12), mais un outil dev_* appelé sans la compétence dev la charge (2026-10-30, `assistant_engine._load_dev_competence`, par `is_development_step`), et le fil s'en souvient — décision Fabien 22/09 après un tour réel où qwen3.5:4b inventait des jumelles. SECOND PLANCHER au même domicile (29/09) : `AGENT_CODING_FLOOR` (30) borne le tirage AUTOMATIQUE de tout tour d'assistant OUTILLÉ, et `escalation_model` choisit le modèle qui REPREND un tour inventé (`assistant_engine._invented_turn`). Le lot de l'assistant RÉPOND sans attendre (`responsive_lot`, 2026-12-21) : distants admis et locaux déjà chargés d'abord, sinon les locaux qui tiennent seuls sur la carte (`fits_alone`)

- **Domicile** : `wama/common/services/development_models.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : Modèles de NIVEAU DÉVELOPPEMENT — le bridage « qualité max » du travail sur le code (2026-09-22).
- **API publique** (15) :
  - `role_measures() -> bool` — Ce process de rôle mesure-t-il le modèle nommé (`ROLE_MEASURES_ENV`) ?
  - `role_user()` — Le compte pour lequel ce process de rôle travaille (`ROLE_USER_ENV`), ou None.
  - `coding_score(model, fresh: bool=False) -> float | None` — Sous-indice coding du banc tiers, ou None s'il n'est pas mesuré. `fresh` : None aussi
  - `rank_floor(user, key: str) -> float` — Le seuil de niveau `key` (`accounts.limits` : `ASSISTANT_RANK_FLOOR`,
  - `is_development_grade(model, rank: float | None=None, floor: float | None=None) -> bool` — Ce modèle a-t-il le niveau développement ? Un score coding FRAIS d'abord, sinon son rang
  - `dev_cloud_keys(user, available_only: bool=True) -> set` — Modèles distants admis au tirage de DÉVELOPPEMENT pour `user` : la règle commune
  - `launchable(cloud: set, user=None) -> list` — Les modèles de conversation lançables (locaux installés, distants de `cloud`) — le lot
  - `development_candidates(user, source: str='') -> list` — `model_key` des modèles de conversation de niveau dev que `user` peut lancer : locaux
  - `development_model(user, requested: str=None, source: str='', report: dict=None) -> str | None` — Le modèle de niveau dev pour ce travail — `model_key` complet (`ollama:…`, `albert:…`), ou
  - `development_refusal(user=None, source: str='', requested: str='') -> str` — La raison, lisible, quand aucun modèle de niveau dev n'est disponible — ou quand le modèle
  - `is_agent_grade(model, rank: float | None=None, floor: float=0.0) -> bool` — Ce modèle peut-il servir un tour outillé ? Une note coding SOUS `AGENT_CODING_FLOOR`
  - `agent_candidates(user, cloud_keys=None) -> list` — `model_key` des modèles au plancher de l'assistant outillé que `user` peut lancer, à SON
  - `agent_draw(user) -> tuple` — (lot, distants admis, distants « si saturé ») d'un tirage de l'assistant outillé — UNE
  - `responsive_lot(lot, cloud, saturation=()) -> list` — Le lot de l'assistant borné à ce qui RÉPOND sans attendre — décision de Fabien du 2026-10-14
  - `escalation_model(user, current_key: str=None) -> str | None` — Le modèle vers lequel REPRENDRE un tour inventé : au plancher, plus fort au banc que
  - `is_development_step(step: dict) -> bool` — Une étape d'outil qui fait ENTRER la conversation dans le travail sur le code : la

### Modèles DISTANTS au catalogue

Un modèle servi par une clé d'API entre au catalogue comme les autres (ligne `<source>:<id>`, `execution='cloud'`, le modèle porte son moteur et le fournisseur s'en DÉRIVE) : découverte par la clé de CHAQUE utilisateur (`GET /models` à l'enregistrement), le catalogue porte l'UNION, et `retire_unlisted` MARQUE ce que la source ne liste plus au lieu de le supprimer — une clé qui ne voit plus un modèle ne prouve pas qu'il a disparu. Ces lignes n'entrent au tirage que par `select_model(cloud_keys=…)`. Depuis le 2026-12-02 : après une LECTURE de la liste du fournisseur, la ligne qu'aucune clé n'ouvre reçoit la marque `unlisted_at` et son manifeste SORT du corpus (`models.unlisted_q`, comme une désinstallation) — le retrait d'une clé par son compte ne marque rien ; et un fournisseur qui répond « modèle inconnu » (404) fait relire ses clés tout de suite (`note_unknown_model`, une fois par dix minutes, une fois par jour pour le même modèle) — sans attendre la sonde nocturne. Depuis le 2026-12-14, le niveau « cloud si WAMA est saturé » ouvre ses distants au tirage QUAND le modèle local tiré l'est (`local_is_saturated` : il ne tient pas en VRAM et la carte ne se libère pas dans le délai du compte) — la bascule vit dans le tirage commun (`auto_model.relieved_by_cloud`)

- **Domicile** : `wama/model_manager/services/cloud_models.py` · **doc** : [docs/construction/suivi/ROADMAP.md §8d](../construction/suivi/ROADMAP.md)
- **Module** : Modèles DISTANTS au catalogue — découverte par la clé d'un UTILISATEUR (ROADMAP §8d Phase 3, 4b).
- **API publique** (31) :
  - `abilities_for(task: str, remote_type: str='') -> dict` — Drapeaux `ModelAbility` qu'une TÂCHE distante garantit — ceux que `select_model(requires=…)`
  - `declared_family(model_key: str) -> dict` — Déclaration de la famille de `model_key` (`FAMILLES_DISTANTES`), ou {}.
  - `served_identity(model_key: str, item: dict)` — L'identité d'un modèle distant : le dépôt que sa liste NOMME (`provenance.cloud_identity`),
  - `class CloudDiscoveryError(RuntimeError)` — Découverte impossible — message lisible par l'utilisateur, jamais la clé.
  - `task_and_type(remote_type: str)` — (tâche NÔTRE, model_type) d'un type annoncé par le fournisseur, ou (None, None).
  - `type_from_modalities(architecture: dict) -> str` — Type (tag HuggingFace) d'un modèle décrit par ses MODALITÉS — la forme d'OpenRouter
  - `list_remote_models(source: str, api_key: str, timeout: float=20.0) -> list` — Modèles ouverts à `api_key` chez `source` :
  - `declared_abilities(m: dict) -> dict` — Les drapeaux de capacité (`tools`, `thinking`, `vision` — le vocabulaire que la découverte
  - `names_this_model(alias: str, model_id: str) -> bool` — `alias` est-il un NOM du modèle `model_id` — le même nom, à la casse et à l'organisation
  - `declared_listing(source: str) -> list` — Liste DÉCLARÉE d'un fournisseur sans liste de modèles (abonnement Claude Code : le CLI
  - `model_info_for(source: str, item: dict)` — `ModelInfo` d'un modèle distant rangeable, ou None si aucun vocabulaire ne sait le ranger.
  - `cloud_model_infos() -> dict` — `{model_key: ModelInfo}` de TOUS les modèles distants qu'une clé posée ouvre — la
  - `keys_for(source: str, listing: list) -> list` — Clés de catalogue des modèles rangeables d'une liste — ce que `UserApiKey.open_models` garde.
  - `retire_unlisted(source: str, listing_read: bool=False) -> int` — Marque indisponibles les lignes distantes de `source` qu'AUCUNE clé n'ouvre plus, et remet
  - `drop_renamed(source: str) -> list` — SUPPRIME les lignes retirées de `source` qui ne sont qu'un ANCIEN NOM d'une ligne vivante —
  - `refresh_key(row, background: bool=False) -> tuple` — Relit chez le fournisseur les modèles ouverts à la clé `row` (`accounts.UserApiKey`), puis
  - `refresh_all_keys(source: str='') -> dict` — Relit chez CHAQUE fournisseur les modèles ouverts à CHAQUE clé posée — la sonde nocturne.
  - `note_unknown_model(source: str, model: str='') -> bool` — Un fournisseur vient de répondre « modèle inconnu » (404) à un appel : sa liste a peut-être
  - `register_open_models(row) -> None` — Le CATALOGUE suit la liste gardée sur la clé `row` : la partie LONGUE de `refresh_key`
  - `served_card_capabilities(key: str, identity: dict) -> dict` — Ce que la carte du dépôt qu'un fournisseur SERT dit du modèle `key` et que sa liste ne dit
  - `hosting_ceiling(user) -> str` — PLAFOND d'hébergement du profil (`UserProfile.cloud_hosting_max`), sur l'échelle
  - `data_reuse_accepted(user) -> bool` — `user` accepte-t-il qu'un hébergeur garde ou réutilise ses requêtes ? Le dernier cran de
  - `cloud_refusal(user, source: str='') -> str` — Motif de refus d'un appel distant pour `user`, sinon ''. Sans utilisateur : ''.
  - `allowed_cloud_keys(user, automatic: bool=True, available_only: bool=True, when_saturated: bool=False) -> set` — `model_key` des modèles distants que `user` autorise — à passer à `select_model(cloud_keys=…)`.
  - `saturation_wait_s(user) -> float` — L'attente que `user` accepte avant que ses données sortent (`cloud_saturation_wait_min`),
  - `saturation_cloud_keys(user, available_only: bool=True) -> set` — Les distants que le niveau « cloud si WAMA est saturé » de `user` admet au tirage automatique
  - `local_is_saturated(model_key, wait_s: float=SATURATION_WAIT_S, own=None) -> bool` — WAMA est-il SATURÉ pour le modèle LOCAL `model_key` ? La définition de Fabien (2026-10-14,
  - `drop_unavailable(user, keys, personal_sources=None) -> set` — `keys` moins les modèles qu'un TIRAGE ne peut pas retenir maintenant : une source notée
  - `is_cloud_key(model_key) -> bool` — La clé de catalogue `model_key` désigne-t-elle un modèle servi par un FOURNISSEUR
  - `class CloudAccessRefused(RuntimeError)` — Appel distant refusé — message lisible par l'utilisateur ; `status` = code HTTP à rendre.
  - `cloud_access(user, source: str, model_id: str='') -> str` — La CLÉ avec laquelle `user` appelle `source` (et le modèle `model_id` s'il est nommé), ou

### Mémoire & RAG

Souvenirs + fragments sur pgvector, scope hérité de ScopedVisibility ; 5 opérations. Un souvenir qui attend sa validation PRÉVIENT ceux qui peuvent le valider (`announce_review`, notification groupée) ; la portée qu'un administrateur lui donne en le validant passe par le partage commun (`sharing.moderate_scope`, 2026-12-02)

- **Domicile** : `wama/common/memory/store.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md](../construction/ia/WAMA_MEMORY.md)
- **Module** : Les cinq opérations de la mémoire. Doc : `WAMA_MEMORY.md §5-6`.
- **API publique** (13) :
  - `class Hit` — Un résultat de rappel. `obj` est un `MemoryItem` ou un `RagChunk`.
  - `content_hash(text: str) -> str` — SHA-256 du contenu NORMALISÉ (espaces repliés, casse pliée).
  - `remember(content, *, kind, provenance, user=None, subject='', source_app='', source_object_type='', source_object_id=None, confidence=None, visibility=None, sc…` — Écrit un souvenir. Rend le `MemoryItem` (créé ou déjà existant), ou `None` en cas d'échec.
  - `announce_review(item, *, born: bool=True) -> int` — Prévient ceux qui peuvent VALIDER ce souvenir qu'il attend (décision de Fabien, 2026-12-02 :
  - `recall(query, *, user, kinds=None, subject=None, k=8, include_rag=True, include_memory=True, semantic=True, resident=True, rag_niveaux=None, include_docs=False)` — Retrouve les `k` meilleurs éléments visibles par `user`.
  - `reindex(*, lot=64, limite=None, modeles_obsoletes=False, dry_run=False, user=None)` — Calcule les vecteurs manquants, PAR LOT. Rend un résumé `{...}`.
  - `forget(item, *, reason='', hard=False, at=None)` — Invalide un souvenir — `valid_to = maintenant`. Il cesse d'être rappelé, sans disparaître.
  - `merge(items, *, seuil=0.92)` — PROPOSE de fusionner des souvenirs proches. N'ÉCRIT RIEN.
  - `apply_fusion(proposition, *, par_utilisateur)` — Applique UNE proposition de `merge()`. Réservé à un geste humain explicite.
  - `expire(*, jours_non_approuve=90, dry_run=True)` — Applique les politiques de rétention. Rend un résumé `{...}`.
  - `approve(item, *, par, visibility=None, scope_org_unit=None, scope_project=None)` — LE GESTE DE VALIDATION HUMAINE — ajouté le 2026-09-09, et son absence était le trou.
  - `review_queue(user)` — Les souvenirs que CE compte peut VALIDER — la règle, lue par la page, l'adresse de
  - `list_memories(user, *, en_attente=False)` — Les souvenirs à AFFICHER — matière de la page « Mes souvenirs » (jumelle de « Mon RAG »).

### Métriques de diarisation à vérité terrain (cpWER / DER)

cpWER : un WER où le mot prêté au mauvais locuteur compte (appariement optimal des locuteurs) ; DER : parole manquée + fausse alarme + confusion sur le temps (pyannote.metrics). Une mesure sans objet (sortie non diarisée, pas de temps) rend None, jamais zéro

- **Domicile** : `wama/common/services/diarization_metrics.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : Métriques de DIARISATION à vérité terrain — cpWER et DER (`WAMA_QUALITE.md` M3, 2026-09-30).
- **API publique** (5) :
  - `is_diarized(segments: Optional[Sequence[dict]]) -> bool` — Au moins un segment porte un locuteur nommé — sinon il n'y a pas de diarisation à mesurer.
  - `class SpeakerAttributedRate` — Le compte d'un cpWER : un WER où le locuteur fait partie du mot.
  - `cp_word_error_rate(reference_segments: Sequence[dict], hypothesis_segments: Sequence[dict], language: Optional[str]=None) -> Optional[SpeakerAttributedRate]` — cpWER de `hypothesis_segments` contre `reference_segments` (dicts `speaker_id`, `text`,
  - `class DiarizationRate` — Le compte d'un DER, en SECONDES.
  - `diarization_error_rate(reference_segments: Sequence[dict], hypothesis_segments: Sequence[dict], language: Optional[str]=None, collar: float=0.0) -> Optional[Di…` — DER de `hypothesis_segments` contre `reference_segments`, par `pyannote.metrics`.

### Métriques à vérité terrain (WER / CER)

Distance d'une sortie texte à sa RÉFÉRENCE (port `reference_result`) : substitutions, suppressions, insertions rapportées à la longueur de la référence. Ne normalise que la casse et la ponctuation — les hésitations restent des données (verbatim) ; une référence vide rend un taux INDÉFINI, jamais zéro

- **Domicile** : `wama/common/services/text_metrics.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : Métriques de texte À VÉRITÉ TERRAIN — WER et CER (`WAMA_QUALITE.md` M3).
- **API publique** (4) :
  - `comparable_words(text: str, language: Optional[str]=None) -> list` — Mots comparables : minuscules, sans ponctuation, **apostrophe et soulignement traités en
  - `class ErrorRate` — Le compte d'une comparaison sortie ↔ référence, et son taux.
  - `word_error_rate(reference: str, hypothesis: str, language: Optional[str]=None) -> ErrorRate` — WER — taux d'erreur par MOT de `hypothesis` (la sortie) contre `reference`.
  - `character_error_rate(reference: str, hypothesis: str, language: Optional[str]=None) -> ErrorRate` — CER — taux d'erreur par CARACTÈRE, sur le même texte normalisé que le WER (mots séparés

### Outils de DÉVELOPPEMENT (surface MCP « wama-dev »)

Rôles wama-dev-ai (librarian, model, scout, integrator, codegen) et bac à sable d'apps, exposés à un client MCP. ⚠ JAMAIS chargé dans le process de PRODUCTION (ROADMAP §16 : défense en profondeur > scope de jeton) — ni dans `TOOL_REGISTRY` ni importé par `tool_api` ; seul `run_mcp_server --surface dev` l'importe, et `tests_mcp_dev_tools` le garde. Les rôles écrivent une PROPOSITION dans `wama-dev-ai/outputs/` et n'appliquent rien. Outils d'INSPECTION réservés aux administrateurs (`dev_inspect` : base en lecture, logs, code ; colonnes sensibles jamais rendues). Depuis le 2026-12-26 (palier 1), ce qu'une proposition du rôle `task` ÉCRIT se lit à la ZONE de son fichier (`dev_write_rules` : généré, route et dev profond refusés, jumelle du bac à sable et correctif écrits après l'explication et le « oui » d'un administrateur), se prouve par un test lancé après l'application, s'annule (`dev_undo_task`) ; git en lecture pour l'assistant et Claude Code lancé par WAMA

- **Domicile** : `wama/common/services/dev_tools.py` · **doc** : [docs/construction/suivi/ROADMAP.md §8d](../construction/suivi/ROADMAP.md)
- **Module** : Outils de DÉVELOPPEMENT de WAMA — la surface du serveur MCP « wama-dev » (ROADMAP §8d Phase 3, étape 3).
- **API publique** (36) :
  - `class DevToolError(ValueError)` — Refus LISIBLE — rendu comme `{'error': …}`, jamais comme une trace.
  - `base_dir() -> Path`
  - `jobs_dir() -> Path`
  - `outputs_dir() -> Path`
  - `role_command(role: str, args=None, provider: str='', model: str='') -> list`
  - `role_model(user, provider: str='', model: str='') -> dict` — Le modèle d'un rôle, TIRÉ pour le compte qui le lance : `{'key', 'provider', 'model'}` —
  - `sandbox_manifest(path: str) -> str` — Le manifeste d'où une app naît DE ZÉRO — un brouillon du corpus (`manifests/app_drafts/`)
  - `sandbox_command(action: str, app: str='', target: str='', owner: str='', manifest: str='') -> list`
  - `regen_check_command(app: str) -> list` — `--force` n'est JAMAIS ajouté : la garde du harnais (refus sur dev/main) reste entière.
  - `start_job(user, tool: str, argv: list, env: dict=None, shown: list=None) -> dict` — Lance `argv` détaché ; le journal et le code de retour sont écrits à côté de la fiche.
  - `job_state(job_id: str, with_log: bool=True) -> dict`
  - `cut_with_notice(text: str, limit: int, job_id: str) -> str` — `text` borné à `limit`, la coupure DITE avec le geste qui donne la suite (2026-10-30, fil
  - `failed_tests(log: str) -> list` — Les tests ROUGES d'un journal, chacun avec sa ligne et son erreur — « <test> — <fichier:ligne> :
  - `log_lines(state: dict, count: int) -> list` — Les `count` dernières lignes UTILES du journal d'une tâche (`job_state(with_log=True)`) —
  - `proposals_page(manifest_kind: str) -> str` — La page où se décide une proposition de ce kind — celle du registre qui le DÉCLARE
  - `proposals_url(outputs) -> str` — La page où se DÉCIDE ce qu'une tâche a proposé — la file de la page de son registre, ancrée
  - `job_open_url(outputs) -> str` — Ce que « Ouvrir » montre de la fin d'une tâche de développement : la page où se DÉCIDE ce
  - `notify_finished_jobs() -> int` — Annonce, une fois, chaque tâche de développement TERMINÉE : une notification DANS WAMA
  - `start_job_watcher() -> None` — Le veilleur des fins de tâche, dans le process du serveur de développement — celui qui
  - `dev_run_role(user, role: str, args: dict=None, provider: str='', model: str='') -> dict` — Lance un rôle wama-dev-ai en tâche de fond ; il écrit une PROPOSITION en attente de validation, n'applique rien.
  - `task_output_plan(data: dict) -> dict` — Ce que `run_task.py --apply` ferait de la sortie `data` du rôle `task` — l'EXPLICATION que
  - `decide_task_output(user, name: str, accept: bool) -> dict` — Le geste de la supervision sur une proposition du rôle `task` (`ROLES['task']['decides']`) :
  - `dev_undo_task(user, output: str, confirm: bool=False) -> dict` — ANNULE une proposition du rôle `task` déjà APPLIQUÉE, ou dont l'application a été interrompue : rend à chaque fichier le texte d'avant, si aucun n'a bougé depuis l'application (sinon rien n'est rendu, et la raison le dit). ADMIN. À propose…
  - `catalog_argument(value: str) -> dict` — La clé de catalogue qu'un rôle reçoit, EXACTE : `{key, note?, remaining?}`, ou un refus
  - `dev_sandbox(user, action: str, app: str='', target: str='', manifest: str='', confirm: bool=False) -> dict` — Bac à sable d'apps en tâche de fond : create, substitute, revert, remove, list — l'app d'origine n'est jamais modifiée.
  - `dev_regen_check(user, app: str) -> dict` — Harnais de régénération d'une app (app_regen_check) en tâche de fond — refusé sur dev/main par sa propre garde.
  - `running_jobs() -> list` — Les fiches des tâches EN COURS, tous développeurs confondus, les plus récentes d'abord — LA
  - `running_write_job()` — La tâche Claude Code EN ÉCRITURE qui tourne en ce moment (sa fiche), ou None — le dépôt est
  - `dev_claude_code(user, task: str, write: bool=False, model: str='', confirm: bool=False) -> dict` — Confie une tâche de développement à Claude Code (abonnement du demandeur) en TÂCHE DE FOND : audit, explication, ou modification du dépôt avec write=true. Réponds aussitôt à l'utilisateur ; la réponse de Claude Code arrive dans le fil à la…
  - `dev_job_status(user, job_id: str) -> dict` — État d'une tâche de développement : en cours, terminée, échouée ou interrompue ; fin du journal et propositions écrites.
  - `dev_read_report(user, job_id: str, offset: int=0) -> dict` — Le RAPPORT ENTIER d'une tâche de développement terminée (la réponse de Claude Code), par tranches : `offset` = où reprendre, `next_offset` = la tranche suivante (null à la fin). À appeler quand un rapport est dit « tronqué » — ne jamais en…
  - `dev_list_jobs(user, limit: int=20) -> dict` — Dernières tâches de développement lancées (tous développeurs), la plus récente d'abord.
  - `dev_read_output(user, path: str) -> dict` — Lit une proposition écrite par un rôle (fichier JSON de wama-dev-ai/outputs/) — lecture seule.
  - `dev_read_skill(user, name: str='') -> dict` — Les SKILLS de WAMA — ses procédures (diagnostiquer une réponse fausse : `diagnostic-assistant` ; revérifier : `reverif` ; prouver une garde : `contre-epreuve`…), ses compétences, ses consignes de rôle. Sans `name` : la LISTE (nom, famille,…
  - `integration_step(outputs) -> dict` — `{clé du modèle: {next_step, human_gesture}}` — l'étape suivante de la route d'intégration
  - `tools_for(user) -> list` — Outils de développement visibles par `user` — aucun pour un non-développeur.
  - `call(user, name: str, arguments) -> dict` — Un appel d'outil de développement — droits vérifiés ICI, à chaque appel.

### Partage d'un élément ou d'un lot (1ʳᵉ interface)

LE GESTE qui manquait au mécanisme de visibilité : `PROFILES_PERMISSIONS §7.5` disait « il n'existe AUCUNE interface de partage » (il fallait l'admin Django). Écrit `visibility` + son scope sur l'élément ET son lot — ou sur le lot ET ses éléments : les DEUX sens sont exigés, le filtre de lecture s'appliquant aux deux niveaux (un lot partagé aux éléments privés s'affiche VIDE chez le destinataire). Portées OFFRABLES dérivées de l'utilisateur (unités qui le couvrent, projets dont il est membre) : une portée sans cible réelle n'est pas proposée. Lecture seule par construction — l'écriture est le jalon S3 `AccessGrant`, et la modale le DIT. Depuis le 2026-10-01 : « Dupliquer » une card reçue (`scoping.duplicable_or_404`) et « Transférer à… » (`card_transfer` : possédés déplacés, désignés copiés). Depuis le 2026-10-02 : le RANGEMENT chez le destinataire (`reception`, §3bis.2) — « Retirer de ma file » ≠ supprimer, « Réafficher », SON ordre manuel ; une ligne par destinataire et par ENTRÉE de file (`ReceivedEntry`), qui ne porte aucun droit. Depuis le 2026-10-03 : la card reçue en LECTURE SEULE (pastille des deux côtés, ▶ 🗑 → encart, ⚙ en consultation), les MODES déclarés (`SHARE_MODES`, deux grisés) et les DEMANDES d'accès (`ObjectGrant` : la demande et le droit sont la même ligne ; la propriété s'accorde, elle cède la card). Puis la COLLABORATION (E1-E5) : `scoping.editable_or_404` / `can_edit` (lancement, réglages, arrêt, correction — jamais la suppression), fin notifiée aux deux, verrou doux (`edit_lock`), réglages tracés au journal, retrait depuis « Mes partages ». Depuis le 2026-10-06 : le partage À UNE PERSONNE (`share_with_person` — une ligne `ObjectGrant` accordée, lue par `scoped_visible_q(…, model=)` en extension des portées ; mode lecture ou collaboration) et le destinataire PRÉVENU (N1 : `share_received` ; membres d'un projet aussi, unité et public non) ; chaque partage par portée DATÉ par une ligne `ObjectGrant` sans bénéficiaire (mémoire, jamais lue pour décider qui voit). Depuis le 2026-10-07 : une fille partagée arrive SEULE (`batch_common.visible_members`) ; l'enregistrement préparé sur un état PÉRIMÉ est refusé (`edit_lock.state_token` / `stale_edit`, 409) et le verrou doux tient aussi la page de correction (`WamaCardMenu.holdEditLock`). Depuis le 2026-12-01 : une famille hors des files se partage par la même modale quand son REGISTRE le déclare (`share_modes`, `share_scopes` ; `sharing.instance_registries`) — le document du RAG (registre `rag`, ligne `RagDocument`), « Mes partages » compris. Depuis le 2026-12-05 : la portée d'une ligne sous ses DEUX formes, lue par `models.scope_ids` et écrite par `models.scope_values` — des clés sur une ligne `ScopedVisibility`, des CODES sur un manifeste (`Manifest`) ; et une famille portée par le magasin des manifestes n'en lit que son kind (`registries.family_rows`). Depuis le 2026-12-07 (D1, `WAMA_COLLABORATION §4.8`) : UN geste de partage — toute famille portée dont l'auteur partage se partage par la modale (skills, prononciations, jeux de données, agencements, mots-clés, thèmes), personne comprise ; le propriétaire `user` ou `owner` se lit au modèle (`models.owner_field_of` / `owner_id_of`), et le bouton « Partager… » d'une ligne est délégué (`[data-wama-share]`, qui émet `wama:share-closed` à la fermeture). Retirer une ligne ferme ce qui la visait (`access_requests.close_all` : partages révoqués, offres et demandes closes, personnes nommées prévenues)

- **Domicile** : `wama/common/services/sharing.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : PARTAGE d'un élément de file — la première INTERFACE du mécanisme de visibilité.
- **API publique** (42) :
  - `share_mode(key: str) -> dict` — La déclaration d'un mode (`SHARE_MODES`), ou celle de la lecture si la clé est inconnue.
  - `instance_registries() -> dict` — `{surface: registre}` des familles qui se partagent par la modale sans être des cards :
  - `instance_models() -> dict` — `{surface: modèle}` des familles d'`instance_registries`.
  - `instance_registry(obj)` — Le registre d'un élément (ou d'un modèle) partageable hors des files, sinon None.
  - `element_family(obj)` — La famille de registre d'un élément hors des files — celle de la modale
  - `instance_page(obj) -> str` — La page d'un élément partageable hors des files (`url_name` de son registre), sinon ''.
  - `main_unit_ids(user) -> set` — Les ids de l'unité PRINCIPALE du compte (`profile_org_codes`, l'unité locale), vide sans
  - `offered_scopes(user, model) -> list` — Les portées que `user` peut offrir à un élément de `model` (un modèle, ou l'élément lui-même :
  - `offered_modes(model) -> list` — Les modes de partage (`SHARE_MODES`) d'un élément de `model` : ceux que son registre déclare
  - `content_of(obj)` — Le module qui sait ce que le partage de `obj` EMPORTE d'autre que lui — un classeur, son contenu
  - `content_subjects(obj) -> list` — Ce que le contenu emporté par `obj` porte d'une personne — demandé avec `consent_subject`.
  - `follow_content(obj, person=None) -> dict` — Le partage de `obj` vient de changer (pour `person`, ou sa portée) : ce qu'il emporte suit.
  - `shareable_model(surface: str)` — Le modèle d'ÉLÉMENT que vise une surface de partage : une surface de file
  - `shares_overview(user, limit: int=200) -> dict` — Ce que montre la page « Partages » (`WAMA_COLLABORATION §5.3`, 2026-10-03) : ce que `user` a
  - `pending_requests(user) -> tuple` — `(entrantes, sortantes)` — les demandes d'accès et les PROPOSITIONS de partage qui attendent,
  - `scope_label(element) -> str` — La portée d'un élément partagé, dite par sa CIBLE (« LESCOT », « Projet X », « Public ») —
  - `scope_choices(user, model=None) -> list` — Les portées que `user` peut offrir, à plat : `[{value, label}]` (`portees_offrables`) — à un
  - `flat_scopes(offers) -> list` — `[{value, label}]` d'une offre de portées (`offered_scopes`, `portees_offrables`) : LA mise à plat,
  - `scope_value(element) -> str` — La portée COURANTE d'un élément dans la forme de `scope_choices`.
  - `scope_parts(scope: str) -> tuple` — `(visibilité, cible)` d'une portée écrite dans la forme de `scope_choices` (`unit:<id>`,
  - `share_scope(user, element, scope: str, consent: bool=False) -> dict` — Pose la portée `scope` (forme de `scope_choices`) par `partager`.
  - `catalogue_owned_rows()` — Les familles du CATALOGUE dont une ligne a un auteur (`owner`) : `[(registre, modèle)]`,
  - `class RefusDePartage(Exception)` — Refus MOTIVÉ : le motif est destiné à l'utilisateur, pas au journal.
  - `class ConsentRequired(RefusDePartage)` — Le partage d'un élément personnel attend le consentement de celui qui partage.
  - `consent_subject(element) -> str` — Ce que l'élément porte d'une personne (« la voix d'une personne »), ou '' — DÉCLARÉ par
  - `portees_offrables(user) -> list` — Ce que CET utilisateur peut offrir, avec les cibles réelles de chaque portée.
  - `scope_since(obj)` — Depuis quand `obj` est partagé à sa portée COURANTE, ou None (privé, ou partagé avant que
  - `partager(user, element, visibility, org_unit_id=None, project_id=None, consent: bool=False) -> dict` — Applique la portée à l'élément ET à son lot. Rend un compte-rendu.
  - `moderate_scope(admin, element, visibility, org_unit_id=None, project_id=None) -> dict` — La portée qu'un ADMINISTRATEUR pose en ARBITRE sur un élément qui n'est pas le sien — un
  - `partager_lot(user, lot, modele_element, visibility, org_unit_id=None, project_id=None, consent: bool=False) -> dict` — Partage un LOT ENTIER : le lot et TOUS ses éléments.
  - `share_with_person(user, target, element_model, recipient, level: str='read', *, nature: str='element', surface: str='', consent: bool=False, until=None) -> dict` — Partage `target` (un élément, ou un lot si `nature='lot'`) avec UNE personne, dans un mode
  - `share_until(day)` — L'échéance saisie d'un partage (« AAAA-MM-JJ », le champ date de la modale ou l'outil de
  - `expire_shares(now=None) -> dict` — Chaque nuit (`card_transfer.answer_deadlines`) : un partage à une personne arrivé à son
  - `persons_of(obj) -> list` — Les personnes à qui `obj` est partagé EN PERSONNE : `[{grant, user_id, name, mode, since,
  - `forget(element) -> int` — Ses PARTAGES se CLOSENT quand on SUPPRIME l'élément : les accords, propositions et demandes
  - `is_shared(element) -> bool` — L'élément est-il partagé — une portée au-delà du privé, ou une personne (accordée ou proposée) ?
  - `connected_inputs(target, element_model, nature: str) -> dict` — Ce que le partage laisserait dans les dossiers connectés du propriétaire — nombre et poids des
  - `copy_connected_inputs(target, element_model, nature: str) -> int` — COPIER DANS WAMA ce que les cards d'un partage ne lisent que dans un dossier connecté du
  - `check_connected_copy(target, element_model, nature: str) -> int` — AVANT de partager, la copie demandée est-elle possible ? Chaque fichier à copier doit se lire
  - `launch_connected_copy(user, surface: str, nature: str, pk) -> None` — Met en file la copie dans WAMA des fichiers de dossier connecté d'un élément ou d'un lot partagé
  - `copy_in_background(surface: str, nature: str, pk, user_id) -> dict` — Le corps de la tâche `common.copy_connected_inputs` : copie, puis PRÉVIENT le propriétaire —
  - `etat(element) -> dict` — La portée COURANTE d'un élément, telle que l'UI doit la pré-sélectionner — et, s'il porte

### Projection des faits en souvenirs

RunOutcome → MemoryItem par OBJET (mécanique, sans modèle, idempotente)

- **Domicile** : `wama/common/memory/project.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §7](../construction/ia/WAMA_MEMORY.md)
- **Module** : Projection des faits WAMA vers la mémoire. Doc : `WAMA_MEMORY.md §7` (jalon 4).
- **API publique** (2) :
  - `project_run_outcomes(*, depuis=None, limite=None, dry_run=False, user=None)` — Projette les gestes de `RunOutcome` en souvenirs épisodiques. Rend un résumé `{...}`.
  - `project_object(app, otype, oid, uid, *, dry_run=False)` — Projette UN objet : 'crees' | 'reecrits' | 'inchanges', None s'il n'a aucun signal. Le pas de la

### Propositions sur un texte, passage par passage

Une proposition = un passage EXACT, ce qui le remplacerait (ou rien : un simple signalement) et pourquoi (2026-12-04). Cinq producteurs : le contrôle de cohérence (tout le texte, par tronçons), une seconde lecture indépendante (`changes`, ses désaccords triés par le modèle de langage de la card — `judged` sur `llm_utils.judge_readings`, juge indépendant du second lecteur, 2026-12-05), une consigne donnée dans la page (« raccourcis cette section »), la PROPAGATION d'une correction enregistrée là où le mot revient, dans le texte et dans les cards du lot que son auteur peut corriger (`propagate`, 2026-12-05), et ce que d'autres VARIATIONS d'un plan d'essais ont entendu là où la meilleure version garde autre chose (source `variation`, 2026-12-21). La brique `text_proposals` d'une page d'édition les montre à côté du texte : accepter est un geste d'édition — annulable, enregistré dans la version corrigée, jamais dans le texte d'origine. Retrouvée par son passage quand le texte bouge (jumelle JS tenue égale par les tests) ; texte simple ou segments datés. Trois outils pour l'assistant, par les routes de la page

- **Domicile** : `wama/common/services/text_proposals.py` · **doc** : [wama/transcriber/TRANSCRIBER_CORRECTION.md §8.6](../../wama/transcriber/TRANSCRIBER_CORRECTION.md)
- **Module** : PROPOSITIONS DE MODIFICATION d'un texte, passage par passage — la brique commune (2026-12-04).
- **API publique** (30) :
  - `find(text: str, passage: str, at: float=0)` — `(début, fin)` de l'occurrence de `passage` la plus proche de `at` ; None si elle n'y est pas.
  - `locate(value, proposal: dict)` — Où se trouve une proposition dans la valeur éditée : `(None, début, fin)` d'un texte,
  - `pending(value, proposal: dict)` — La place d'une proposition qui reste À DÉCIDER dans `value`, ou None : son passage n'y est plus,
  - `widened(text: str, start: int, end: int, low: int=0, high=None, *, whole: bool=False) -> tuple` — `(début, fin)` élargi mot à mot, dans sa ligne, jusqu'à ce que le passage soit le seul de son
  - `proposal(at, passage: str, replacement: str='', reason: str='', severity: str='warn') -> dict` — UNE proposition, sous la seule forme que lit le reste. Un remplacement identique au passage
  - `from_remark(text: str, remark: dict, base: int=0, rewording: bool=True)` — La remarque d'un modèle `{passage, replacement, severity, reason}` sur `text`, devenue une
  - `changes(first: str, second: str, *, reason: str='', join: int=2) -> list` — Les désaccords entre deux versions d'un même texte, en propositions sur la PREMIÈRE — ce que
  - `applied(text: str, proposals) -> str` — Le texte avec toutes les propositions qui remplacent — de la fin vers le début, et jamais
  - `judged(item, text: str, found: list, *, model: str='', provider=None, sampling=None, reader_key: str='', source: str='source') -> tuple` — Les désaccords de deux lectures (`changes`) passés au JUGE (2026-12-05, piste C de Fabien,
  - `corrections(before: str, after: str) -> list` — `[(ancien, nouveau)]` : les mots qu'un enregistrement a REMPLACÉS dans un texte (2026-12-05,
  - `propagated(text: str, fixes, reason: str='') -> list` — Les propositions que les corrections `fixes` `[(ancien, nouveau)]` font sur `text` : une par
  - `propagate(items_and_texts, fixes) -> int` — Propose les corrections `fixes` sur chaque `(élément, texte)` — la card corrigée elle-même
  - `segments_as_text(segments) -> tuple` — `(texte, débuts)` : les segments, un par ligne, et la place de chacun dans ce texte.
  - `on_segments(proposals, segments, starts) -> list` — Les propositions faites sur `segments_as_text`, ramenées au TEMPS du segment qui les porte.
  - `segment_marks(proposals, segments) -> dict` — `{rang: {'severity', 'note'}}` des segments que des propositions concernent — ce que la bande
  - `replace(item, source: str, proposals, *, model_key: str='') -> int` — Les propositions de `source` pour cet élément : remplacent celles du même producteur encore
  - `add(item, source: str, proposals, *, model_key: str='') -> int` — AJOUTE des propositions sans retirer les ouvertes : deux demandes faites sur deux sections se
  - `rows(item) -> list` — Les propositions de l'élément telles que la page et l'assistant les lisent, dans l'ordre du
  - `open_rows(item, value) -> list` — Celles qui restent à décider dans la valeur éditée `value`.
  - `reject(item, ids, user=None) -> int` — ÉCARTE des propositions : elles ne se montrent plus, même après un nouveau contrôle.
  - `reopen(item, ids) -> int` — Remet à décider des propositions écartées.
  - `reconcile(item, value, user=None) -> int` — À l'enregistrement : une proposition ouverte dont le passage a laissé place à son remplacement
  - `accept(item, value, ids)` — La valeur éditée avec les propositions `ids` appliquées, et les rangs de celles qui l'ont été
  - `units_of(value, start=None, end=None) -> list` — `[(at, texte)]` des unités de la valeur éditée que couvre la plage `[start, end)` : les
  - `propose(value, instruction: str, *, start=None, end=None, context: str='', on_part=None) -> list` — Les propositions qu'une CONSIGNE donne sur la valeur éditée — une par paragraphe ou segment
  - `request_state(item) -> dict` — Où en est la dernière demande : `{}` (aucune), `{'state': 'running', 'done', 'total'}`, ou
  - `note_request(item, **state) -> None`
  - `ask(item, surface_id: str, field: str, instruction: str, *, start=None, end=None) -> dict` — Met une demande en file (`common.propose_text_edits`) et rend son état. UNE à la fois par
  - `run_request(surface_id: str, pk, field: str, instruction: str, start=None, end=None) -> int` — Le corps de la tâche : lit la valeur éditée telle qu'ENREGISTRÉE, demande, range les
  - `forget(item) -> int` — Une card supprimée emporte ses propositions : elles citent son contenu.

### Provenance d'une entrée (source ⟷ copie de travail)

D'OÙ vient le fichier qu'une card consomme. La frontière était déjà tracée par le code — la SOURCE de vérité (médiathèque, temp, montage, URL) reste où elle est, l'ENTRÉE d'une card est une copie de travail jetable — mais rien ne reliait les deux. Quatre gestes en dépendaient, tous demandés et tous impossibles : la DÉDUP par provenance (mesuré le 11/09 : chaîner describer → imager → enhancer par « Envoyer vers » produit TROIS copies des mêmes octets), le retour app → médiathèque sans re-copie, savoir qu'une source a BOUGÉ au lieu de le découvrir au lancement, et surtout l'INDEX INVERSE — « qui référence ce fichier ? », la question que le gestionnaire de fichiers doit poser AVANT de supprimer. C'est lui qui lève la seule objection restée debout contre le pointage : on ne bloque pas la suppression, on la rend INFORMÉE (la card survit, l'utilisateur sait que sa source a disparu). ⚠ PAS de `GenericForeignKey` malgré la lettre de la décision du 07/09 : `RunOutcome` avait déjà tranché l'inverse avec sa raison écrite, on suit SA convention (`app`+`object_type`+`object_id`, plus `field` — un élément peut avoir plusieurs entrées). ⚠ ÉCRITE PAR LES BRIQUES SEULES : `copy_into_app_input` enregistre quand on lui donne l'élément, `record_import` est sa moitié pour le motif « copier PUIS créer ». Aucune app n'écrit sa provenance. ⭐ CÂBLÉE le 2026-09-22 (elle ne l'était qu'à UN site sur onze) : le répartiteur « Envoyer vers » enregistre pour tous les importeurs et leurs jumelles (`record_origin`, qui retrouve les cards par le chemin de leur copie), `ensure_local_input` pour une URL, les deux lots `-i` qui copient une ligne serveur ; nouveau `kind` `app` — « Envoyer vers » part aussi de l'entrée ou de la sortie d'une autre card. Depuis le 2026-12-15, un fichier du sas venu d'une ADRESSE la garde (`kind` `url`, écrit par `download_to_user`) et la card qui le désigne en hérite (`designated_origin`)

- **Domicile** : `wama/common/utils/provenance.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : PROVENANCE D'UNE ENTRÉE — d'où vient le fichier qu'une card consomme.
- **API publique** (15) :
  - `sha256_of(chemin, *, limite=SEUIL_EMPREINTE_OCTETS)` — Empreinte d'un fichier, ou `''` s'il est trop gros / illisible. Ne lève jamais. Un
  - `fresh_sha256(path) -> str` — Empreinte relue sur le disque, sans cache ni seuil : pour le geste qu'on ne défait pas (effacer
  - `git_blob_sha1(path) -> str` — Identifiant git d'un fichier — `sha1("blob <taille>\0" + contenu)`, l'empreinte que le Hub
  - `record_provenance(instance, field, *, kind, ref='', original_name='', source_path=None, user=None)` — Enregistre d'où vient `instance.<field>`. Remplace la trace existante, ne l'empile pas.
  - `forget_provenance(instance, field, *, ranks: bool=False) -> int` — Oublie la trace de `instance.<field>` : son entrée est REMPLACÉE par un fichier sans source
  - `sync_input_lineage(instance, user=None) -> None` — La FILIATION des entrées (`ROUTE §10.7.17`, marche ② — 2026-12-26) : les liens « entrée » de
  - `ref_for(source_path)` — Adresse d'une source : son chemin relatif à `MEDIA_ROOT` s'il y vit, sinon son chemin brut.
  - `record_import(instance, field, source_path, *, kind='temp')` — La moitié complémentaire de `copy_into_app_input`, pour le motif « copier PUIS créer ».
  - `record_origin(copy_path, *, kind, ref, source_path=None)` — La provenance de TOUTES les cards qui portent cette copie, retrouvées par son chemin.
  - `kind_of(media_path) -> str` — La nature d'une source désignée par son chemin dans le gestionnaire de fichiers.
  - `designated_origin(media_path)` — `(kind, ref, original_name)` de l'origine d'un fichier DÉSIGNÉ par son chemin : là où il vit
  - `provenance_of(instance, field)` — La provenance d'une entrée, ou `None`. Ne lève jamais.
  - `copy_provenance(source, copy)` — La copie d'une card partage les fichiers de la première : elle en garde l'origine, champ par
  - `referenced_by(kind, ref)` — L'INDEX INVERSE — quelles entrées de cards désignent cette source ?
  - `same_source(kind, ref, user)` — Une copie de cette même source existe-t-elle déjà pour cet utilisateur ?

### Qui désigne ce fichier ? (déplacer, supprimer sans casser)

L'index des cards qui DÉSIGNENT un chemin, et les deux gestes qui le tiennent à jour — `repoint` quand le fichier bouge, `detach` quand il disparaît. Décision de Fabien du 2026-09-22 (`MEDIA_STORAGE_TIERING §8.6` D20) : déplacer ou renommer met à jour le lien des cards SANS rien demander ; supprimer un fichier qu'une card utilise demande d'abord une confirmation qui dit COMBIEN de cards il touche, puis laisse les cards en place, détachées. Avant, le gestionnaire renommait, déplaçait et supprimait sans jamais regarder les cards : c'est ce geste qui fabrique les « référencés mais absents » comptés par `check_media_integrity`. ⚠ DEUX façons de désigner, une seule met la card en péril : par un `FileField` (elle perd son fichier) ou par sa PROVENANCE (elle a sa copie — information, jamais un blocage). Une entrée d'une LISTE DE CHEMINS déclarée (`path_list_fields`, les images d'une génération de l'imager) désigne au même titre qu'un `FileField` : chaque question et chaque geste lit les deux formes (D35, 2026-10-02). 2026-10-28 : un déplacement fait aussi suivre les LIGNES D'EXÉCUTION (`ProcessRun.output_ref`, tous les mondes), qui ne comptent pas comme des cards qui utilisent le fichier — et, depuis le 2026-12-15, les VERSIONS d'une card (`ItemRevision.outputs`), au même titre ; `referenced_paths` est LA lecture de tout ce que la base désigne (audit des médias, tirage borné). ⚠ `filemanager.UserFile` est exclu : c'est l'index du gestionnaire lui-même

- **Domicile** : `wama/common/utils/file_references.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : QUI DÉSIGNE CE FICHIER ? — l'index des cards qui utilisent un chemin, et les deux gestes qui le tiennent à jour quand le fichier bouge ou disparaît.
- **API publique** (14) :
  - `file_field_models()` — `[(modèle, [FileField…])]` pour tout le dépôt — UNE énumération, plusieurs lecteurs
  - `path_list_fields()` — (modèle, champ) portant une LISTE de chemins (JSON) hors `FileField` — lus dans la
  - `relative_to_media(path) -> str` — Chemin relatif à MEDIA_ROOT (la forme que `owns_file` compare) ; '' s'il est HORS de
  - `listed_paths(instance) -> list` — `[(champ, chemin relatif à MEDIA_ROOT)]` pour chaque entrée des listes de chemins DÉCLARÉES
  - `card_files(instance) -> list` — `[(champ, chemin relatif à MEDIA_ROOT)]` de TOUT ce que la card porte : ses champs fichier
  - `referenced_paths(*, lists: bool=True, excluded=EXCLUDED_MODELS, detail: bool=False) -> dict` — `{chemin relatif → 'app.Modèle.champ #pk'}` de TOUT ce que la base désigne : les champs
  - `relocated_list(value, mapping) -> list` — La liste `value` dont chaque entrée désignant un chemin de `mapping` (relatif → nouveau
  - `direct_references(path, *, folder=False) -> list` — Les cards dont un `FileField` — ou une entrée d'une liste de chemins déclarée — porte ce
  - `is_referenced_elsewhere(path, *, label='', pk=None, field='') -> bool` — Une AUTRE ligne, DE N'IMPORTE QUEL MODÈLE, désigne-t-elle ce fichier ?
  - `referenced_outside(paths, inside) -> set` — Parmi `paths`, ceux qu'une ligne HORS de `inside` (ensemble de `(label, pk)`) désigne.
  - `source_references(path, *, folder=False) -> list` — Les provenances dont la SOURCE est ce chemin (ou un chemin sous ce dossier).
  - `usage(path, *, folder=False) -> dict` — Ce que le gestionnaire de fichiers doit savoir AVANT de supprimer.
  - `repoint(old_path, new_path, *, folder=False) -> dict` — Le fichier (ou le dossier) a bougé : chaque lien suit, directs, sources et lignes
  - `detach(path, *, folder=False) -> int` — Le fichier a été supprimé (après confirmation) : les cards qui le désignaient restent,

### Quotas des services externes

UNE brique pour tout service externe qui limite son débit : la NOTE de saturation (un refus récent ou une panne écarte la source du tirage automatique), le COMPTE de chaque appel servi par (source, portée de la clé, modèle) sur une fenêtre glissante, et les PLAFONDS — déclarés au registre des sources (`ExternalSource.quotas`, par source ou par groupe de modèles) ou APPRIS (annoncés dans les en-têtes de réponse, sinon au premier refus réel). Un modèle dont le quota est atteint sort du tirage AVANT le refus. Portée = la CLÉ (personnelle, ou d'instance partagée par tous). Le RALENTISSEUR (2026-12-01, `wait_for_room`) : pour une source qui impose un rythme (arXiv, une requête toutes les trois secondes), chaque appel réserve son créneau dans le cache partagé, d'un processus à l'autre. La note vaut aussi pour l'Ollama LOCAL depuis le 2026-12-21 (`llm_utils.note_provider_failure`) : un modèle qui se tait sort du lot de l'assistant

- **Domicile** : `wama/common/services/source_quota.py` · **doc** : [docs/construction/suivi/ROADMAP.md §8d](../construction/suivi/ROADMAP.md)
- **Module** : Quotas des SERVICES EXTERNES — une seule brique pour tous (`ROADMAP §8d` étape 3, 2026-10-14).
- **API publique** (12) :
  - `saturation_scope(user, source: str) -> str` — Portée de la limite de `source` pour `user` — elle tient à la CLÉ : la sienne s'il l'a
  - `note_saturation(source: str, *, scope: str, seconds: float, reason: str, model: str='') -> None` — Note `source` saturée pour la portée `scope` (`saturation_scope`, ou `ALL_KEYS` pour une
  - `saturated_sources(scopes: dict) -> dict` — {source: motif} des sources notées saturées — `scopes` : {source: portée de la clé}. Une
  - `saturated_models(keys, scopes: dict) -> dict` — {clé de catalogue: motif} des MODÈLES notés en panne parmi `keys` (`<source>:<modèle>`) —
  - `saturation_reason(user, source: str, model: str='') -> str` — Le motif de saturation de `source` pour `user` (« limite de débit », « indisponible »), ou '' —
  - `record(source: str, scope: str, model: str='', *, tokens: int=0, now: float=None) -> None` — Compte UN appel servi par `source` (et ses `tokens`, s'ils sont connus).
  - `used(source: str, scope: str, bucket: str, unit: str, window_s: int, now: float=None) -> int` — Ce qui a été servi sur les `window_s` DERNIÈRES secondes — estimation glissante : la
  - `learn_from_refusal(source: str, scope: str, model: str='', *, retry_after_s: float=0.0, now: float=None) -> int` — Un refus de débit RÉEL : ce qui a été servi sur la fenêtre devient le plafond de cette
  - `exhausted(source: str, scope: str, model: str='', now: float=None) -> str` — '' si `source` peut encore servir `model` à cette clé ; sinon le motif — le plafond (déclaré
  - `pace_interval(source: str) -> float` — L'écart minimal entre deux appels que les plafonds DÉCLARÉS de `source` imposent, en
  - `wait_for_room(source: str, scope: str, model: str='', *, max_wait_s: float=10.0, sleep=time.sleep, clock=time.time) -> bool` — Attend que `source` puisse recevoir un appel de cette clé, au plus `max_wait_s` secondes.
  - `unavailable_keys(keys, scope_of) -> dict` — {model_key: motif} des clés de catalogue `<source>:<modèle>` que le tirage automatique doit

### Recherche de la file par contenu

« voiture » retrouve l'élément dont l'IMAGE montre une voiture, sans que son nom le dise : les images de chaque élément de file (`file_references.card_files`, surfaces de `DetailRegistry`) vectorisées dans l'espace `media` (table `MediaVector`), par une tâche de la file GPU au palier bas (`common.index_media`) — lancée par le GESTE de chercher dans une file et par le lot de nuit, jamais par un battement. La barre de file commune demande au serveur les cards dont une image répond (écart à une requête neutre, mesuré), droits de lecture appliqués, et les montre en plus du filtre par le nom (2026-10-19)

- **Domicile** : `wama/common/vectors/media_index.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §7sexies](../construction/ia/WAMA_MEMORY.md)
- **Module** : L'index des médias de la file par CONTENU — `WAMA_MEMORY.md §7sexies`.
- **API publique** (7) :
  - `surfaces() -> dict` — `{surface: modèle d'élément}` — les surfaces de détail déclarées (`DetailRegistry`).
  - `element_images(instance, limit: int=MAX_IMAGES_PER_ELEMENT) -> list` — `[(champ, chemin relatif)]` des images que l'élément porte et qui existent sur le disque —
  - `pending(addresses=None, limit: int=None) -> list` — Les images à (re)vectoriser : absentes de l'index, vectorisées par un autre modèle, ou
  - `index(addresses=None, *, limit: int=512) -> dict` — Vectorise ce qui attend (`pending`), par lots. Rend un résumé.
  - `purge() -> int` — Retire les vecteurs dont l'élément n'existe plus, ou dont le fichier a disparu. Rend le
  - `english_query(query: str, user=None) -> str` — `query` dans la langue de la recherche (`SEARCH_LANGUAGE`), par le service de traduction
  - `search(user, query: str, addresses) -> dict` — Les éléments, parmi `addresses` (les cards que la page montre), dont une image répond à

### Reprise après une panne passagère d'une source

UNE règle pour reprendre un appel à une source externe : ce qui se reprend (connexion impossible, coupée ou trop lente ; `LocalEntryNotFoundError` du Hub ; HTTP 408, 425, 429, 5xx) et ce qui ne se reprend JAMAIS (401, 403, 404, une faute de la demande) ; des pauses courtes et croissantes (10 s puis 30 s) ou l'attente que la source demande (`Retry-After`, plafonnée) ; la dernière erreur remonte telle quelle. Adoptée par chaque pilote de la route d'installation (`model_installer.retrying`, qui dit l'attente à la mesure), la lecture du Hub de la prospection (une reprise) et la préparation des corpus d'évaluation. Depuis le 2026-12-25 (décision de Fabien) : la REPRISE D'UNE PASSE en fin de passe (`retry_rounds`, tours espacés, au plus le réglage « Échecs passagers : relances automatiques » de la page « Seuils et limites », défaut 3), adoptée par les bancs de traduction et de lecture (OCR) et par l'ordonnanceur de lot (`batch_plan.retake_failures`, échec lu par lancement) ; les échecs gardés se cumulent (`internal_quality.fold_failed_attempts`) ; et ce que le MODÈLE a répondu n'est jamais une panne, même en HTTP 500 (la boucle coupée par Ollama, `MODEL_ANSWER_SIGNATURES`)

- **Domicile** : `wama/common/utils/network_retry.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : Reprendre un appel à une source externe après une panne PASSAGÈRE — une règle, tous les appelants.
- **API publique** (10) :
  - `status_of(exc)` — Le statut HTTP que porte l'erreur (ou celle qu'elle enveloppe), sinon None.
  - `model_answer(text: str) -> bool` — L'échec que dit `text` est-il ce que le MODÈLE a rendu (`MODEL_ANSWER_SIGNATURES`) ?
  - `transient_reason(exc) -> str` — Pourquoi l'échec est PASSAGER (« HTTP 503 », « ConnectTimeout »), ou '' s'il ne l'est pas.
  - `transient_text_reason(text: str) -> str` — Pourquoi l'échec que DIT `text` est passager, ou '' — la même règle que `transient_reason`, lue
  - `held_back(text: str) -> bool` — L'échec que dit `text` est-il un refus de WAMA LUI-MÊME — la part du plafond de la clé qu'il garde
  - `source_refused(text: str) -> bool` — L'échec que dit `text` est-il un REFUS du fournisseur qui ne tient pas au modèle — la clé refusée,
  - `failed_retries() -> int` — Combien de fois un échec PASSAGER se relance à la fin d'une passe — le réglage d'instance
  - `retry_rounds(keys, attempt, failure_of, *, label: str='', rounds=None, waits=RATE_LIMIT_WAITS_S, on_round=None) -> dict` — Refaire, à la FIN d'une passe, les éléments d'un ensemble — phrases d'un banc, pages, problèmes,
  - `asked_wait_s(exc)` — L'attente que la source DEMANDE (`Retry-After`, en secondes), plafonnée — None si elle ne dit rien.
  - `with_retries(call, label: str, *, waits=RETRY_WAITS_S, on_retry=None, retry_if=None, max_wait_s: float=MAX_WAIT_S)` — `call()`, repris après chaque attente de `waits` tant que l'échec est PASSAGER ; la dernière

### Révisions d'un élément (historique DANS la card)

Chaque résultat produit donne à l'élément une révision numérotée — réglages dérivés du schéma, fichiers et leur empreinte, instruction — rattachée au fait `produit` de `RunOutcome` (un journal, pas deux) ; une VERSION est une révision dont le contenu est gardé. Capture posée une fois dans le squelette de tâche : zéro ligne par app, la file ne voit rien. ⭐ 2026-12-03, règle ferme de Fabien : un passage ne laisse que sa TRACE ; garder le CONTENU est un choix EXPLICITE (`keep_version` : menu « … », case de la modale de réglages, outil `keep_item_version`), fichiers et sorties intermédiaires compris, pour toute card. `item_at` rend la card telle qu'elle était : l'aperçu, les infos et la mesure communs la lisent à `?version=N`, sans rendu à part ; section « Versions » du volet, absente quand la card n'en a pas (`version_views.py`). Une app qui le DÉCLARE (`keep_outputs`, le Writer d'abord, 2026-10-13) garde en plus la copie de travail de son DERNIER état. Les versions vivent autant que leur card (2026-12-02, décisions de Fabien) ; un contenu INCHANGÉ n'est pas recopié, la version pointe celui que la card garde déjà ; combien en garder est une limite du COMPTE (`account_limits`), au-delà la révision dit « fichier purgé » ; une card supprimée emporte ses versions (`forget`) (`KeptOutputsMixin`, liste déclarée à la rétention). Un champ de DONNÉE (la couche de corrections des détections) garde sa VALEUR dans la version elle-même (`keep_values`, `kept_value` ; sans déclaration d'app) : la brique « Versions » la reprend comme un fichier gardé. 2026-12-13 (Fabien, décision (a) et (b)) : un enregistrement de page n'est plus une révision mais un geste de l'historique de la card (les anciennes révisions « corrigé à la main » portées en lignes « état enregistré », `card_history.adopt_saved_states`, migration `common/0068`) ; les versions d'une card s'ACTIVENT et se désactivent (`versions_enabled`, `revisions.versions_on` / `set_versions`, « Versions ▸ Activer » du menu, outil `set_item_versions`) — désactivées, rien ne s'efface, le volet et la brique se taisent. La révision note le RÉSULTAT : les champs que la spec de détail nomme résultat, les champs CONTENU que la glu a écrits (jamais une date ni un nombre), et l'empreinte que chaque process déclare de sa sortie (`result_fields`, `fingerprint_references`). 2026-12-04 : une version se REPREND en résultat présent (`restore_version`), se télécharge (`?version=N` de la route ⬇), se garde pour chaque card d'un lot (`keep_versions`) ; elle POINTE les fichiers que sa sortie désigne sans les posséder (`link_files` : les pistes séparées) ; chaque passage garde sa MESURE et ses conditions (`pass_conditions`), d'où la dispersion d'un modèle sur la ligne du lot ; une version dit ce qui change depuis la précédente et se COMPARE à une autre (`version_compare`, deux Sorties dans la visionneuse commune) ; un lot mesuré se répète (menu « … ») : depuis le 2026-12-14 le passage est une unité DU LOT (`batch_plan.repetition_issue`), chacun gardé en version sur demande, son compte écrit dans le fait `produit` auquel la révision se rattache

- **Domicile** : `wama/common/services/revisions.py` · **doc** : [docs/construction/exploitation/WAMA_COLLABORATION.md §7.1](../construction/exploitation/WAMA_COLLABORATION.md)
- **Module** : Révisions et versions d'un élément — la brique de la marche 8a (`WAMA_COLLABORATION.md §7.1`).
- **API publique** (53) :
  - `json_safe(value)` — Une valeur de réglage telle qu'un JSONField la gardera (Decimal, date… → chaîne ; un
  - `settings_snapshot(app_id: str, item) -> dict` — Réglages de `item` à cet instant, dérivés du schéma de SON DOMAINE (`app_modes.element_schema`).
  - `text_fingerprint(value) -> str` — Empreinte d'une sortie qui est un TEXTE (pas un fichier) — celle des révisions, et celle
  - `output_references(item, fields=None) -> list` — `[{field, path, sha256}]` des SORTIES de `item`.
  - `result_fields(app_id: str, item, written=None) -> list` — Les champs qui portent le RÉSULTAT que `item` vient de recevoir — ce qu'une révision note
  - `result_values(item, fields) -> dict` — `{champ: valeur}` des résultats de `fields` qui ne sont PAS des fichiers — ce que la révision
  - `fingerprint_references(fingerprints) -> list` — `[{process, path: '', sha256}]` des empreintes `{clé du process: empreinte}` que les process
  - `record_revision(app_id: str, item, *, origin: str='process', user=None, outcome=None, model_keys=None, instruction: str='', output_fields=None, values=None, fi…` — Donne à `item` sa révision suivante. Rend la ligne créée, ou None si rien n'a pu
  - `note_measures(app_id: str, item, measures) -> None` — Pose `measures` (`result_evaluation.measured`) sur le passage dont le résultat PRÉSENT est l'état : une
  - `linked_rows(model) -> list` — Les relations dont les LIGNES font partie du résultat d'une card : celles qui n'existent que pour elle, en nombre, et partent avec elle (les tours de parole
  - `keep_version(app_id: str, item, *, user=None)` — GARDE l'état présent de `item` comme une VERSION — le choix explicite de l'utilisateur, avant une
  - `keep_versions(app_id: str, items, *, user=None) -> dict` — `keep_version` pour chacune de `items` (les cards d'un lot) : `{kept: {pk: numéro}, left: {pk: raison}}`.
  - `keep_values(references: list, values, limit=MAX_KEPT_VALUE_CHARS) -> list` — Les références de sortie, celles des champs de `values` portant leur VALEUR (`VALUE_KEY`).
  - `share_values(app_id: str, item, references: list, before=None) -> list` — Les références, une valeur INCHANGÉE remplacée par un renvoi (`VALUE_FROM`) à la révision qui
  - `kept_value(app_id: str, item, number: int, field: str) -> tuple` — `(gardée, valeur)` du champ de donnée `field` à la révision `number` — `(False, None)`
  - `keeps_value(revision, field: str) -> bool` — La révision garde-t-elle la valeur du champ de donnée `field` (chez elle, ou par renvoi) ?
  - `prune_values(app_id: str, item, keep: int=0) -> int` — Ne garde que les VALEURS que la limite compte (`_counted`) ; au-delà la valeur part, la révision
  - `kept_versions_limit(owner) -> int` — La limite de versions gardées qui s'applique aux cards de `owner` (0 : sans limite) — celle
  - `apply_limit(app_id: str, item) -> None` — Applique à `item` la limite de versions de son PROPRIÉTAIRE (`accounts.limits`) — son choix
  - `forget(item) -> int` — Une card supprimée emporte ses VERSIONS (2026-12-02) : elles portent le contenu de ses
  - `keep_outputs(app_id: str, fields=None, *, keep=None) -> None` — Déclare que `app_id` garde la copie de ses sorties SANS QU'ON LE DEMANDE : celle du dernier état
  - `keeps_outputs(app_id: str) -> bool` — `app_id` garde-t-il les fichiers de ses révisions ?
  - `kept_declaration(app_id: str)` — La déclaration de `app_id` telle que le manifeste la porte (`processing.revisions`) : `{}`
  - `keeps_field(app_id: str, field: str) -> bool` — La copie de la sortie `field` se garde-t-elle pour `app_id` ?
  - `link_files(app_id: str, field: str, *, files: str, restored: str='') -> None` — Déclare que la sortie `field` de `app_id` nomme des fichiers qui vivent AILLEURS que dans son résultat :
  - `linked_declaration(app_id: str) -> dict` — Les sorties qui en désignent d'autres, telles que le manifeste les porte (`processing.linked_files`).
  - `points_at(item, rel: str) -> bool` — Une version de `item` désigne-t-elle le fichier `rel` lui-même, et non une copie ?
  - `kept_path(path: str, number: int) -> str` — Où vivait la copie de `path` pour la révision `number`, jusqu'au 2026-12-21 (une version POINTE
  - `original_path(kept: str) -> str` — Le chemin dont `kept_path` a fait la copie : `…/drafts/revisions/7_draft.r3.md` → `…/drafts/7_draft.md`.
  - `keep_files(app_id: str, item, revision, *, working=False) -> list` — Garde les fichiers de sortie de `revision` que l'app DÉCLARE (`keep_outputs`) : une correction à la
  - `prune_kept(app_id: str, item, keep: int=0) -> list` — Ne garde que les fichiers que la limite compte (`_counted` ; 0 : tous).
  - `kept_file(app_id: str, item, number: int, field: str) -> str` — Le fichier GARDÉ du champ `field` à la révision `number` (chemin relatif à MEDIA_ROOT), ''
  - `revisions_of(app_id: str, item)` — Toutes les révisions de `item`, la plus récente d'abord.
  - `current_revision(app_id: str, item)` — La dernière révision de `item`, ou None s'il n'a encore rien produit.
  - `current_revisions(app_id: str, items, *, only=()) -> list` — La dernière révision de chacune des cards `items` (d'un même modèle), avec le fait du journal
  - `published_revision(app_id: str, item)` — La dernière révision PUBLIÉE — celle qu'un hébergement montre. None si aucune.
  - `version_numbers(app_id: str, item) -> set` — Les numéros des VERSIONS de `item` : les révisions que l'utilisateur a gardées.
  - `carries_versions(model) -> bool` — Les cards de `model` portent-elles l'interrupteur de versions (`KeptOutputsMixin`) ?
  - `versions_on(app_id: str, item) -> bool` — Les versions de la card sont-elles ACTIVÉES (`WAMA_COLLABORATION §7.0bis`, décision 3, forme du
  - `versions_on_ids(app_id: str, items) -> set` — Les identifiants (texte) des cards de `items` dont les versions sont activées — UNE requête pour
  - `set_versions(app_id: str, item, on: bool, *, by: str='user') -> dict` — ACTIVE ou DÉSACTIVE les versions de la card — par un geste (`by='user'` : « Versions ▸ Activer »,
  - `relaunch_rewrites(item, process: str='', results=None) -> bool` — La relance de `item` RÉÉCRIT-elle un résultat (le DESTRUCTIF de la décision 8, déduit des
  - `keep_before_relaunch(app_id: str, item, *, user=None, process: str='') -> str` — Décision 3 du 2026-12-08 (`WAMA_COLLABORATION §7.0bis`) : versions ACTIVÉES, la relance d'un
  - `versions_of(app_id: str, item) -> list` — Les versions de `item`, la plus récente d'abord. Vide pour une card qui n'en a pas.
  - `item_at(app_id: str, item, number: int)` — `item` tel qu'il était à la VERSION `number` : un élément à part, jamais enregistrable, portant le
  - `revision_rows(revisions) -> list` — Des révisions telles qu'on les LISTE — le volet d'une card, la page d'édition, l'assistant : numéro,
  - `version_rows(app_id: str, item) -> list` — Les versions de `item` (`revision_rows`), chacune disant si le résultat présent de la card est le
  - `delete_version(app_id: str, item, number: int) -> None` — Supprime la VERSION `number` : ce qu'elle gardait part, sauf ce qu'une autre pointe encore ; la trace
  - `restore_version(app_id: str, item, number: int, *, user=None, keep_present: bool=False)` — REPREND la version `number` : son contenu, ses réglages et sa consigne redeviennent ceux de la card,
  - `get_revision(app_id: str, item, number: int)` — La révision `number` de `item`. Lève `LookupError` si elle n'existe pas.
  - `outputs_changed_since(revision, item=None) -> list` — Les champs dont le fichier a changé (ou disparu) depuis `revision` — ce qui rend
  - `publish(app_id: str, item, number: int, *, user, note: str='')` — Publie la révision `number` : c'est elle qu'un hébergement montre. Republier la même révision
  - `unpublish(app_id: str, item, number: int)` — Retire la révision `number` des publiées (elle reste dans l'historique).

### Serveur MCP (adaptateur mince sur tool_api)

Un seul contrat d'outils pour TOUS les cerveaux (Ollama, Claude Code, Albert, un IDE) : `tools/list` = le registre filtré par `tool_accessible`, `tools/call` = `execute_tool` — LA porte unique. Adaptateur MINCE : aucun protocole maison, `tool_descriptions()` dérive déjà nom/description/schéma. DEUX surfaces, DEUX process : `wama` (prod) et `wama-dev`, jamais chargés ensemble. Client de la surface `wama` : l'abonnement Claude Code (2026-10-23) ; les deux process sont ARRÊTÉS à chaque relance (`start_wama_prod.sh`, ils survivaient avec du code périmé) ; la mesure d'accès : `llm_gateway_check --provider claude_code`

- **Domicile** : `wama/common/services/mcp_server.py` · **doc** : [docs/construction/suivi/ROADMAP.md §8d](../construction/suivi/ROADMAP.md)
- **Module** : Serveur MCP de WAMA — l'adaptateur MINCE au-dessus de `tool_api`.
- **API publique** (8) :
  - `user_for_token(key: str)` — Compte ACTIF porteur de ce jeton d'API, ou None.
  - `class WamaTokenVerifier` — `TokenVerifier` du SDK adossé au jeton d'API WAMA — aucune seconde gestion de jetons.
  - `tools_for(user) -> list` — Outils MCP visibles par `user` — le registre filtré par ses droits, comme `/api/v1/tools/`.
  - `call(user, name: str, arguments, turn: str=None) -> dict` — Un appel d'outil = `execute_tool`. Rien de plus — sauf quand c'est l'ASSISTANT qui a lancé ce
  - `build_server(fixed_user=None, surface: str=SURFACE_WAMA)` — Serveur MCP d'une surface (`wama` ou `wama-dev`).
  - `serve_stdio(user, surface: str=SURFACE_WAMA) -> None` — Transport stdio : un process par client, compte fixé au lancement.
  - `http_address(host: str='', port: int=0, surface: str=SURFACE_WAMA) -> tuple` — (hôte, port) d'écoute — le registre des sources externes par défaut.
  - `build_http_app(host: str, port: int, surface: str=SURFACE_WAMA)` — Application ASGI : HTTP streamable, authentifiée par jeton, protégée du DNS rebinding.

### Service de vectorisation

Un ESPACE de vecteurs par nature de média — `text` (qwen3-embedding, celui du RAG) et `media` (EmbeddingGemma-2, texte ET image : une requête écrite retrouve une image) —, un moteur UNIQUE (préparation des entrées, appel au fournisseur, contrôle des dimensions) exécuté par un service uvicorn 127.0.0.1:8002 (`service.py`, dans son paquet comme le service TTS depuis le 2026-10-28 — ex-`vector_service.py` à la racine) et son client ; service éteint, le même moteur tourne dans le process appelant. Deux espaces ne se comparent jamais ; un fournisseur distant n'entre que s'il sert le MÊME espace ; le modèle local manquant s'installe par la route (`model_key`) ; la VRAM se demande au gouverneur sur la ligne de RÉSIDENCE du modèle à l'Ollama hôte (`ollama_host_owner`, une par modèle), pour le besoin que porte sa ligne de catalogue — un chargement observé se MESURE à la carte et y est rendu (`ollama_host.measured_load`, 2026-10-20, qui mesure aussi les conversations)

- **Domicile** : `wama/common/vectors/service_client.py` · **doc** : [docs/construction/ia/WAMA_MEMORY.md §7sexies](../construction/ia/WAMA_MEMORY.md)
- **Module** : Client COMMUN du service de vectorisation (`common/vectors/service.py`, FastAPI, uvicorn 127.0.0.1:8002). Doc : `WAMA_MEMORY.md §7sexies`. Même patron que `common/tts/service_client.py` : tout le monde vectorise par ici — le RAG (`memory/embed.py`), l'indexation des médias, le Describer.
- **API publique** (9) :
  - `embed(space_key: str, items, *, query: bool=False, timeout: float=TIMEOUT_S, keep_alive: str | None=None) -> list` — Les vecteurs de `items` dans l'espace `space_key` (même ordre), ou `[]` si indisponible.
  - `owner(space: VectorSpace) -> str` — Détenteur déclaré au gouverneur : la ligne de RÉSIDENCE de l'Ollama hôte pour ce modèle
  - `need_gb(space: VectorSpace) -> float | None` — L'empreinte VRAM du modèle de l'espace, lue au CATALOGUE par la cascade commune
  - `residency_allowed(space_key: str) -> tuple[bool, str]` — Demande au GOUVERNEUR s'il y a de la place pour garder le modèle de l'espace chargé.
  - `reserve(space_key: str, *, expires_in_s: float=None) -> bool` — Déclare la résidence au gouverneur, pour que les AUTRES process la voient. `expires_in_s` :
  - `interactive_keep_alive(space_key: str, seconds: int=INTERACTIVE_RESIDENCE_S) -> str | None` — La résidence à passer à `embed` pour une requête interactive : `'<n>m'` quand le gouverneur
  - `release(space_key: str) -> bool` — Retire la réservation. ⚠ COMPTABILITÉ SEULEMENT — toujours avec `unload` : libérer sans
  - `unload(space_key: str) -> bool` — Décharge le modèle de l'espace tout de suite (`engine.unload`).
  - `available(space_key: str) -> bool` — Le modèle de l'espace est-il installé chez un fournisseur — sans le charger.

### Signaux d'exécution

Journal append-only des FAITS observés sur un résultat (produit/corrigé/relancé…)

- **Domicile** : `wama/common/services/run_outcome.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.7](../construction/suivi/ROADMAP.md)
- **Module** : Capture des signaux d'exécution — la brique `RunOutcome` de la ROADMAP §16.7.
- **API publique** (6) :
  - `record(app: str, item, signal: str, *, model_keys=None, detail=None, user=None)` — Consigne un signal sur `item`. Retourne la ligne créée, ou None si rien n'a pu être écrit.
  - `correction_magnitude(before, after) -> dict` — Mesure une correction humaine sans l'interpréter : combien de segments, quelle distance.
  - `is_real_correction(measure: dict) -> bool` — La correction a-t-elle CHANGÉ quelque chose ? Garde-fou du signal `corrige`.
  - `count_signals(app: str='', since=None) -> dict` — Répartition brute des signaux, éventuellement filtrée. Sans interprétation.
  - `by_model(signal: str='', app: str='', single_model: bool=True) -> dict` — `{model_key: {signal: n}}` — de quoi ORDONNER des modèles quand le volume le permettra.
  - `failure_counts(model_keys=None) -> dict` — `{model_key: {'runs', 'failed', 'transient', 'elsewhere'}}` — les exécutions de cards où le modèle

### Sortie d’app → médiathèque

Range le RÉSULTAT d'un élément comme asset, lu au schéma canonique du détail : toute app qui déclare son adapter a le geste sans une ligne. Le RÔLE est FOURNI (un .mp3 peut être voix/musique/bruitage) ; une seule route pour les 10 apps. ⚠ NE CONSTRUIT AUCUN CHEMIN — `upload_to` décide du domicile, donc le geste suit la refonte des dossiers utilisateur (chiffrement) au lieu de la figer. Les 2 copies manuelles (composer + sa jumelle) DÉLÈGUENT depuis le 2026-09-12, et un gardien AST refuse qu'une vue d'app recopie le geste. Surfaces : le menu « … » / clic droit des cards, le MÊME menu dans l'arbre de fichiers sur un fichier de SORTIE (2026-09-18), l'outil d'assistant. Le bouton dédié du composer et sa route d'app (seconde porte du même geste) sont RETIRÉS le 2026-09-18 (R64, R65) : le RÔLE se DÉCLARE au commun par l'app (`result_role` du détail canonique) et `admissible_roles` filtre — extension, puis rôle déclaré, pour les 10 apps ; non déclaré = l'utilisateur choisit. DEUX archétypes (§6.4), un geste : early-binding = le fichier déjà rendu, le choix est le rôle ; late-binding (transcriber, describer, reader) = le master texte est RENDU au format choisi par le builder du ⬇ (`register_export_builder`), asset `document`, coche et retrait par format (`export_choices`). ⚠ `synthesizer` n'était PAS une copie : son écriture d'asset est l'UPLOAD d'une voix, un autre geste. ⭐ Depuis le 2026-09-27 le geste DÉPLACE au lieu de copier (décision de Fabien : « un fichier ajouté à la médiathèque doit aller dans la médiathèque ») et `file_references.repoint` fait SUIVRE tous ses porteurs — la card d'origine comprise, sinon ranger un résultat le ferait disparaître de sa card. Le RETRAIT est l'inverse exact : le fichier retourne à l'endroit noté par l'ajout (`attributes.moved_from`) tant qu'un porteur le désigne, et ne part avec l'asset que s'il n'en a plus. Même brique (`move_into_library`) pour la seconde porte, l'ajout d'un fichier du dossier temporaire (`tool_api.add_to_media_library`). Le PARTAGE n'a rien à suivre : il sert le chemin RÉEL de la ligne.

- **Domicile** : `wama/media_library/services.py` · **doc** : [docs/construction/ui/CARD_DESIGN.md §2bis](../construction/ui/CARD_DESIGN.md)
- **Module** : Le GESTE « ranger une sortie d'app dans ma médiathèque » — brique COMMUNE.
- **API publique** (25) :
  - `enrich_asset_from_file(asset) -> None` — Ce que le FICHIER dit de l'asset — MIME, taille, et les `attributes` que la sonde commune
  - `candidate_asset_types(nom_fichier: str) -> list` — Rôles d'asset admissibles pour cette extension, dans l'ordre de `ASSET_TYPES`.
  - `class LibraryAddRefused(ValueError)` — Ajout refusé (nature inconnue, format non admis, nom déjà pris, déplacement impossible) —
  - `estimate_attributes(asset_type: str, path) -> dict` — Ce qu'on peut PROPOSER des attributs demandés à l'ajout (`on_add` + `estimate`) en écoutant
  - `checked_source_url(source_url) -> str` — La page d'origine d'un extrait, validée : http(s) seulement — l'audit des licences
  - `class LibraryAddQueued` — Ce que rend `add_file_to_library` quand la copie part en TÂCHE DE FOND (un fichier de dossier
  - `add_file_to_library(user, asset_type: str, *, uploaded=None, source=None, name: str='', description: str='', tags: str='', attributes=None, license: str='', au…` — Ajoute UN fichier à la médiathèque de `user`, comme asset de la nature `asset_type`.
  - `add_connected_in_background(user_id, asset_type: str, source: str, fields: dict) -> dict` — Le corps de la tâche `media_library.add_connected_file` (2026-12-23) : COPIE le fichier de
  - `admissible_roles(detail: dict, nom_fichier: str) -> list` — Les rôles que le geste PROPOSE pour cette sortie — et donc les seuls qu'il accepte.
  - `export_choices(app: str, detail: dict) -> list` — Les CHOIX que le geste propose pour cette sortie — `[{key, label, asset_type, format}]`.
  - `export_item_to_library(user, app: str, pk: int, asset_type: str='', name: str='', output_format: str='') -> dict` — Range le RÉSULTAT d'un élément d'app dans la médiathèque de son propriétaire.
  - `move_into_library(asset, source, nom_fichier: str)` — DÉPLACE `source` dans le domicile de la médiathèque et fait SUIVRE tous ses porteurs.
  - `assets_of_item(user, app: str, pk: int)` — Les assets de `user` rangés depuis l'élément `app#pk` — par la PROVENANCE, jamais par le nom
  - `freed_file(asset) -> str` — Le fichier (relatif à `MEDIA_ROOT`) que `delete_asset` SUPPRIMERA avec `asset` — '' quand il
  - `delete_asset(asset) -> None` — Supprime un asset ET son fichier, puis libère le drapeau d'app si plus rien n'en provient.
  - `in_library_by_choice(user, app: str, pk: int) -> dict` — Ce qui est DÉJÀ rangé depuis `app#pk`, indexé par la CLÉ de choix du menu — le rôle
  - `remove_item_from_library(user, app: str, pk: int, asset_type: str='', output_format: str='') -> dict` — Retire de la médiathèque ce qui a été rangé depuis `app#pk` (un rôle, un format, ou tout).
  - `gallery_assets()` — Les avatars de la galerie partagée, actifs, dans l'ordre d'affichage.
  - `gallery_entries() -> list` — `[{'name', 'url'}]` — ce dont les gabarits ont besoin, sans composer d'URL.
  - `gallery_path(name: str)` — Chemin ABSOLU de l'avatar nommé, ou `None` s'il n'existe pas (le worker en a besoin).
  - `resolve_visible_asset(user, asset_type: str, name: str) -> str` — Chemin (relatif à MEDIA_ROOT) de l'asset `name` de cette nature que `user` voit, ou ''.
  - `visible_asset_names(user, asset_type: str, attributes: dict | None=None) -> list` — Les NOMS des assets de cette nature que `user` voit (siens, partagés, système), sans doublon
  - `class SystemAssetStillNamed(RuntimeError)` — Un AUTRE utilisateur cite encore l'asset par son nom : le rendre à un seul casserait ses
  - `register_system_asset_name_holder(asset_type: str, holder) -> None` — Déclare une référence PAR NOM à un asset système d'une nature donnée.
  - `return_system_asset(asset, user, *, apply: bool=False) -> dict` — Rend l'asset système `asset` à `user` : un `UserAsset` privé, fichier déplacé chez lui.

### Vulnérabilités des dépendances

CVE des paquets INSTALLÉS du venv courant via l'API OSV.dev (pas les requirements, qui sont des bornes basses). Contrat-cliquet : la dette connue vit dans une baseline versionnée par venv, toute vulnérabilité nouvelle est rouge

- **Domicile** : `wama/common/management/commands/check_dep_vulns.py` · **doc** : [docs/construction/suivi/ROADMAP.md §16.10](../construction/suivi/ROADMAP.md)
- **Module** : check_dep_vulns — vulnérabilités connues (CVE) des dépendances Python INSTALLÉES, via l'API OSV.dev (la même base d'avis que pip-audit, Dependabot ou Aikido).
- **API publique** (4) :
  - `label_venv() -> str` — Nom du venv qui exécute (venv_win / venv_linux) = clé de section de la baseline.
  - `inventaire() -> list[tuple[str, str]]` — (nom, version) des distributions installées dans CET interpréteur.
  - `interroger_osv(paquets: list[tuple[str, str]]) -> dict[str, list[str]]` — {"nom==version": [ids OSV]} — lève si l'API est injoignable.
  - `class Command(BaseCommand)`

### Évaluation d'un résultat contre sa référence

Une app DÉCLARE son évaluation (`register_evaluation` : champ de la référence, lecture du résultat et de la référence, modèle, métriques) et la brique fait le reste : pose la référence sur un élément OU un lot (un seul fichier, partagé), mesure, conserve la mesure par élément (`ResultEvaluation` — modèle, échelle, sens, identité de la référence : ce que l'indice interne des modèles agrégera) et compare les modèles d'un lot (taux de CORPUS, et dit quand les références diffèrent). SANS référence, l'accord entre moteurs d'une même entrée (M1 deux à deux, médiane M6, jamais de « meilleur »). Va avec la capacité `has_reference_result` — un test refuse l'une sans l'autre. 2026-10-22 : les MESURES SANS RÉFÉRENCE d'une sortie (`register_check`), déclarées par process (`ProcessSpec.checks`), jouées par le squelette, gardées sur la ligne du process et montrées par la bande des process et la face « Évaluation » — la part de la parole qu'une transcription couvre, avec « Relancer avec » le modèle local. 2026-12-22 : le PLAN D'ESSAIS — une référence vaut pour toute la famille (`reference_family`), la meilleure version n'a aucun producteur (`best_versions` : clé vide, texte et locuteurs), se nomme « Meilleure version » et se compare à ses variations dans la ligne du lot (`with_family_source`)

- **Domicile** : `wama/common/services/result_evaluation.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : Évaluation d'un résultat contre sa RÉFÉRENCE — la brique commune que chaque app adopte par une DÉCLARATION (`register_evaluation`), jamais par du code d'évaluation à elle.
- **API publique** (27) :
  - `metric_label(metric: str) -> str` — Le nom affiché d'une métrique, sa clé si elle n'est plus connue.
  - `class EvaluationSpec` — Ce qu'une surface déclare pour être évaluable. Voir l'en-tête du module.
  - `register_evaluation(spec: EvaluationSpec) -> None` — Appelé depuis le `apps.py:ready()` de l'app — le registre ne connaît jamais ses apps.
  - `evaluation_spec(surface: str) -> Optional[EvaluationSpec]`
  - `evaluable_surfaces() -> List[str]`
  - `evaluable_surface_of(element_model) -> Optional[str]` — La surface ÉVALUABLE dont `element_model` est le modèle d'élément, None sinon.
  - `clear(surface: str, item) -> None` — Retire la mesure d'un élément (référence retirée, résultat disparu).
  - `evaluate(surface: str, item) -> List` — Mesure le résultat COURANT de `item` contre sa référence ; rend les lignes écrites.
  - `measured(rows) -> dict` — Les lignes qu'`evaluate` vient d'écrire, sous la forme que garde le PASSAGE (`ItemRevision.measures`) :
  - `version_evaluation(surface: str, version) -> Optional[dict]` — La mesure d'une VERSION (`revisions.item_at`) contre la référence que la card porte aujourd'hui,
  - `has_reference(surface: str, item) -> bool` — La card porte-t-elle une référence contre laquelle la mesurer ?
  - `best_versions(items) -> set` — Les pk des éléments qui portent la MEILLEURE VERSION de leurs variations (`WAMA_QUALITE
  - `item_evaluation(surface: str, item) -> Optional[dict]` — La mesure d'un élément, prête pour l'onglet « Évaluation » ; None s'il n'y en a pas.
  - `evaluation_text(measure: dict) -> str` — La mesure d'`item_evaluation` en TEXTE — ce que Copier emporte de la face « Évaluation »
  - `class Check` — Une mesure sans référence de la sortie d'un process. `measure(app_id, item, pipeline,
  - `register_check(check: Check) -> None` — Inscrit une mesure ; un process la DÉCLARE par sa clé (`ProcessSpec.checks`).
  - `run_checks(app_id: str, item, task_id: str='') -> list` — Joue les mesures DÉCLARÉES des process que ce lancement a rendus (ligne `SUCCESS` de la
  - `item_checks(item) -> list` — Les mesures sans référence gardées sur les lignes de l'élément, dans l'ordre du pipeline,
  - `batch_evaluation(surface: str, items: Iterable) -> Optional[dict]` — Comparaison des modèles d'un lot — le résumé de la ligne de la card mère.
  - `batch_agreement(surface: str, items: Iterable) -> Optional[dict]` — Le désaccord entre les moteurs d'un lot, SANS référence (`WAMA_QUALITE` M1, M6).
  - `class ReferenceRefused(ValueError)` — La référence ne peut pas être posée — le motif est DIT à l'utilisateur.
  - `with_family_source(items) -> list` — Les éléments d'un lot, plus leur SOURCE quand ce lot est celui des VARIATIONS d'une card (`WAMA_QUALITE
  - `reference_family(targets) -> list` — `targets` et, pour toute card d'un PLAN D'ESSAIS, sa famille entière : sa source et toutes ses
  - `attach_reference(surface: str, targets: List, uploaded) -> dict` — Pose UNE référence sur un ou plusieurs éléments (une card, ou toutes celles d'un lot) — et sur
  - `attach_result(surface: str, item, uploaded) -> dict` — Pose un RÉSULTAT EXISTANT sur un élément (port `work_result`) : il tient lieu de traitement.
  - `detach_result(surface: str, item) -> int` — Retire le fichier du résultat existant. Le RÉSULTAT de l'élément reste tel quel jusqu'à
  - `detach_reference(surface: str, targets: List) -> int` — Retire la référence d'éléments — et de la famille de chacun quand il est d'un plan d'essais

## Contenu & prompts

### Accès LLM

Route unique vers les LLM (tiers déclaratifs, sélection catalogue, Ollama local). `chat_with_catalog_model` (2026-09-30) : un appel désigné par une CLÉ DE CATALOGUE (`auto`, `ollama:…`, `albert:…`, `anthropic:…`), lue par `model_keys.split_key` — ce qu'appelle une app dont le réglage « Modèle » est tiré du catalogue (route F4b). `chat_with_source` (2026-10-01) : l'appel à un fournisseur DÉCLARÉ avec la clé de l'UTILISATEUR (garde commune `cloud_access`, refus levé avec son statut) — partagé par l'assistant et les apps, il vivait en privé dans l'assistant. `auto` y est REFUSÉ : il se tire AVANT l'appel — `auto_model.resolve_model_choice` dans une app (le chemin de la prévision « Prévu : … »), `modele_par_defaut` hors app (2026-10-01 : un repli interne faisait annoncer un modèle et en lancer un autre). La TEMPÉRATURE (2026-10-21) : `None` = celle du MODÈLE, rien n'est envoyé, en local comme en distant ; une tâche sans réglage passe `STEADY_TEMPERATURE` par son nom. La GRAINE et le TOP P (2026-10-22) : `seed`, `top_p` explicites, rien d'envoyé sans réglage, à une source distante compatible OpenAI seulement. POUR LE COMPTE d'une card (2026-12-10) : `drawn_llm` tire sous « auto » — sous un select déclaré, le tirage COMMUN du select, local ou distant (aligné le 2026-12-12, celui de la prévision et de la glu générée) ; sans select, le distant que le profil ouvre au tirage automatique ; `card_llm_key` / `card_llm` donnent la clé puis `(nom, fournisseur)` d'un select de modèle de langage, `card_llm_choice` (2026-12-13) les enchaîne pour une card — clé du LANCEMENT dans un process (`ctx.setting_model`), le modèle nommé à la route de la tâche — un Ollama sans attendre sa place sur la carte (`ensure_model(room=False)`) ; `chat_for_user` appelle les aides (résumé, cohérence, juge, mise en forme) — un distant par `chat_with_catalog_model` avec le compte, le reste par `llm_chat`

- **Domicile** : `wama/common/utils/llm_utils.py`
- **Module** : WAMA Common — LLM utilities Shared Ollama client for use in Celery workers (transcriber, describer, ...).
- **API publique** (36) :
  - `get_describer_model(content_type: str, output_style: str) -> str` — Return the Ollama model name to use for a given (content_type, output_style) pair.
  - `designated_local_model(key: str, role: str='langage', owner: str='Cette application') -> str` — Le nom Ollama d'une clé `ollama:<nom>` ; `ValueError` pour toute autre source.
  - `card_llm(key: str, auto=None, owner: str='Cette application', *, app_id: str=None, field: str='llm_model')` — `(nom, fournisseur)` du modèle de langage qu'une card demande : sous « auto », `auto()`
  - `card_llm_key(key: str, *, app_id: str, item=None, user=None, field: str='llm_model', relieve: bool=True) -> str` — La clé que le select de modèle de langage `field` d'une card vaut AU LANCEMENT : une clé
  - `card_llm_choice(item, *, app_id: str, ctx=None, user=None, field: str='llm_model', owner: str='Cette application', auto=None, requested=None) -> tuple` — `(clé, nom, fournisseur)` du modèle de langage d'une card — UNE lecture pour toutes les apps
  - `drawn_llm(user, *, app_id: str=None, field: str='llm_model', item=None, task: str='', report: dict=None, exclude=(), relieve: bool=True, item_group: str='') ->…` — La clé de catalogue du modèle de langage qu'un process tire sous « auto » POUR `user` — le
  - `llm_catalog_key(model: str, provider) -> str` — La clé de catalogue d'un modèle de langage appelé — ce que la ligne d'exécution du process
  - `llm_of_key(key: str) -> tuple` — `(nom, fournisseur)` d'une clé de catalogue de modèle de langage — `('', None)` pour une clé
  - `chat_for_user(messages: list, *, model=None, provider=None, user=None, num_predict: Optional[int]=None, think: Optional[bool]=None, timeout: Optional[float]=No…` — L'appel des aides de haut niveau (résumé, compte-rendu, cohérence, juge des lectures) et
  - `ollama_catalog_key(name: str) -> str` — La clé de catalogue d'un modèle Ollama nommé — ce qu'une ligne d'exécution retient.
  - `modele_par_defaut() -> str` — Modèle LLM à utiliser quand l'appelant n'en impose aucun — résolu, jamais figé.
  - `modele_par_tier(tier: str='default', exige=None, priority=None, prefer_loaded: bool=True) -> str` — Résolution PUBLIQUE d'un tier (`heavy`/`default`/`fast`) — même mécanique que
  - `ollama_chat(messages: list, model: str='', num_predict: int=2048, num_ctx: Optional[int]=None, think: bool=True, timeout: float=180.0, keep_alive: Optional[str…` — Send a chat request to the local Ollama server.
  - `declared_llm_source(provider: str)` — La source `external_sources` d'un fournisseur DISTANT que `llm_chat` sait appeler, ou None.
  - `openai_compatible_source(provider: str) -> str` — La source `external_sources` d'un fournisseur qui parle le protocole OpenAI depuis une
  - `default_cloud_model(provider: str) -> str` — Modèle par défaut d'un fournisseur cloud : réglage déclaré, sinon celui de sa source
  - `provider_saturation(exc, wait_s: float=RATE_LIMIT_WAIT_S)` — (portée, durée, motif) quand l'échec dit que le FOURNISSEUR est saturé ou en panne — None
  - `provider_error_text(label: str, model: str, exc) -> str` — L'échec d'un fournisseur distant DIT à l'utilisateur : qui, quoi, que faire (2026-10-30,
  - `note_provider_failure(provider: str, exc, wait_s: float, scope, model: str='') -> None` — Note le fournisseur saturé quand l'échec le dit (`provider_saturation`) — le tirage
  - `llm_chat(messages: list, model: str=None, provider: str=None, num_predict: int=2048, num_ctx: Optional[int]=None, think: bool=True, timeout: float=180.0, api_k…` — Unified LLM chat function — provider-agnostic entry point.
  - `image_to_b64(image_path: str, max_side: int=0) -> str` — Une image du disque, encodée en base64 pour un appel de modèle. `max_side` : son plus grand
  - `with_image_parts(messages: list) -> list` — Les messages au format d'un fournisseur DISTANT : les images d'un message (`images`, la clé
  - `tool_call_text(name: str, arguments) -> str` — Un appel d'outil NATIF (nom + arguments JSON du fournisseur) rendu dans la forme texte de
  - `chat_with_catalog_model(catalog_key: str, messages: list, *, user=None, num_predict: Optional[int]=None, think: Optional[bool]=None, timeout: Optional[float]=N…` — Un appel LLM désigné par une CLÉ DE CATALOGUE (`ollama:qwen3.8:latest`,
  - `chat_with_source(source: str, model_id: Optional[str], messages: list, *, user=None, num_predict: Optional[int]=None, think: Optional[bool]=None, timeout: Opti…` — Un appel à un fournisseur LLM DÉCLARÉ (`external_sources`, type `llm` : Albert, API
  - `extract_json_from_llm(text: str) -> Optional[dict]` — Extract the first valid JSON object from an LLM response.
  - `with_context(messages: list, context: str) -> list` — Les `messages` d'un appel, avec le CONTEXTE de la card (`common/utils/card_context`,
  - `generate_meeting_summary(text: str, language: str='fr', speakers: Optional[list]=None, model: str='', provider: Optional[str]=None, temperature: Optional[float…` — Generate a structured meeting summary (compte-rendu de réunion).
  - `review_chunks(text: str, size: int=REVIEW_CHUNK) -> list` — `[(place, morceau)]` : le texte entier, coupé entre deux lignes — une ligne plus longue que
  - `verify_text_coherence(text: str, content_hint: str='transcription', language: str='fr', model: str='', provider: Optional[str]=None, temperature: Optional[floa…` — Relit un texte ENTIER et propose des corrections PASSAGE PAR PASSAGE.
  - `build_coherence_report(score, notes, suggestion, original) -> Optional[dict]` — Le rapport de `verify_text_coherence` tel qu'un élément l'a GARDÉ, sous la forme que
  - `coherence_report_text(report: dict) -> str` — Le rapport en TEXTE — ce que Copier emporte et ce qui identifie la face.
  - `propose_edits(units: list, instruction: str, model: str='', provider: Optional[str]=None, temperature: Optional[float]=STEADY_TEMPERATURE, seed: Optional[int]=…` — Applique une CONSIGNE à un texte découpé en `units` (paragraphes ou segments), et ne rend que
  - `judge_readings(text: str, proposals: list, model: str='', provider: Optional[str]=None, temperature: Optional[float]=STEADY_TEMPERATURE, seed: Optional[int]=No…` — Le JUGE des désaccords entre deux lectures indépendantes d'une même source (2026-12-05,
  - `suggest_speaker_names(segments: list, language: str='fr', model: str='', provider: Optional[str]=None, temperature: Optional[float]=STEADY_TEMPERATURE, seed: O…` — Propose des noms d'intervenants à partir des présentations dans la transcription.
  - `generate_structured_summary(text: str, content_hint: str='transcription', language: str='fr', model: str='', provider: Optional[str]=None, temperature: Optiona…` — Generate a structured summary (summary, key_points, action_items).

### Appariement d'identité de canal

Relie une identité Matrix/Discord à un compte WAMA par code prouvé hors canal — la garde que tout adaptateur appelle avant d'agir

- **Domicile** : `wama/gateway/services.py` · **doc** : [docs/construction/suivi/ROADMAP.md §19](../construction/suivi/ROADMAP.md)
- **Module** : Passerelle de canaux — appariement d'identité et résolution du compte.
- **API publique** (7) :
  - `class PairingError(Exception)` — Refus d'appariement — le message est destiné à l'utilisateur final.
  - `request_link(channel: str, external_id: str, external_label: str='') -> ChannelLink` — Enregistre (ou renouvelle) une demande de liaison et rend la ligne portant le code.
  - `pairing_url(code: str) -> str` — URL que le QR d'appariement encode : la page « Mes connexions », code prérempli.
  - `confirm_link(user, code: str) -> ChannelLink` — Scelle la liaison au profit de `user` — appelé DEPUIS WAMA, session authentifiée.
  - `account_for(channel: str, external_id: str)` — Compte WAMA d'une identité de canal, ou None.
  - `linked_identity(user, channel: str)` — L'identité CONFIRMÉE de ce compte sur ce canal (`external_id`), ou None. L'inverse de
  - `unlink(user, channel: str, external_id: str) -> bool` — Supprime une liaison — uniquement une des SIENNES. Rend True si quelque chose a sauté.

### Claude Code sur abonnement

Délègue une tâche de développement au CLI Claude Code en headless — lecture seule par défaut, environnement construit sans la clé API. Pour un compte, le CLI reçoit la surface MCP `wama` (`--mcp-config` seule lue, jeton d'API par l'environnement, outils `mcp__wama`) : il voit les outils de WAMA, par la porte `execute_tool` (2026-10-23). Binaire Windows : ses secrets passent par `WSLENV`, sans quoi l'interop les perdait — le jeton personnel compris

- **Domicile** : `wama/common/services/claude_code.py` · **doc** : [docs/construction/suivi/ROADMAP.md §19.3](../construction/suivi/ROADMAP.md)
- **Module** : Appel de Claude Code en mode headless, SUR L'ABONNEMENT du titulaire.
- **API publique** (8) :
  - `class ClaudeCodeIndisponible(RuntimeError)` — Le CLI est absent ou inexploitable — message destiné à l'utilisateur.
  - `subscription_allowed(user) -> bool` — Qui a le droit de consommer l'abonnement du titulaire — DOMICILE UNIQUE de la règle.
  - `chemin_cli() -> str` — Chemin du CLI Claude Code, ou lève une erreur explicite.
  - `declared_model_ids() -> tuple` — Identifiants de modèle que l'abonnement DÉCLARE (`ExternalSource.declared_models` de la
  - `wama_mcp_config(user) -> tuple` — `(config JSON, {variable: jeton})` de la surface `wama` du serveur MCP pour `user` — ou
  - `prepare(prompt: str, *, outils=OUTILS_LECTURE, ecriture: bool=False, user=None, model: str='', mcp: bool=True) -> dict` — La commande du CLI et son environnement, GARDES COMPRISES — `{'argv', 'env'}` ou
  - `read_output(raw: str) -> dict` — Le résultat d'une sortie `--output-format json` déjà écrite — celle d'une tâche détachée,
  - `demander(prompt: str, *, cwd: str | None=None, delai: int=DELAI_DEFAUT, outils=OUTILS_LECTURE, ecriture: bool=False, user=None, model: str='', mcp: bool=True)…` — Soumet UNE tâche à Claude Code et rend son résultat.

### Comparer ce qu'une personne tape

Casse et accents repliés, bords retirés (`fold`) : la recherche de fichiers (`user_files`), celle des pages (`navigation`) et les commandes de l'assistant (`assistant_commands`) comparent ce qui est tapé par la même règle

- **Domicile** : `wama/common/utils/text_fold.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : Un mot ou un texte COMPARABLE à ce qu'une personne tape : casse et accents repliés, bords retirés — « mediatheque » trouve « Médiathèque », « resume.pdf » trouve « Résumé.PDF », `!Modèle` vaut `!modele`.
- **API publique** (1) :
  - `fold(text) -> str`

### Export document

Génère PDF (fpdf2) / DOCX (python-docx) depuis les résultats d'app

- **Domicile** : `wama/common/utils/document_export.py`
- **Module** : WAMA — Document Export Utilities Génération de fichiers PDF (fpdf2) et DOCX (python-docx) à partir des résultats des applications Describer et Transcriber.
- **API publique** (9) :
  - `strip_markdown(text: str) -> str` — Le texte SANS sa mise en forme Markdown, paragraphes gardés — pour le PDF, le DOCX et, depuis
  - `generate_description_pdf(description) -> bytes` — Generate a PDF from a Description instance.
  - `generate_description_docx(description) -> bytes` — Generate a DOCX from a Description instance. Returns raw bytes.
  - `generate_transcript_txt(transcript) -> bytes` — Génère un .txt mis en forme : avant-propos (titre/date/intervenants) + blocs
  - `generate_transcript_pdf(transcript) -> bytes` — Generate a PDF from a Transcript instance. Returns raw PDF bytes.
  - `generate_reader_pdf(item) -> bytes` — Generate a PDF from a ReadingItem instance. Returns raw PDF bytes.
  - `generate_reader_docx(item) -> bytes` — Generate a DOCX from a ReadingItem instance. Returns raw bytes.
  - `join_docx(documents) -> bytes` — UN DOCX fait de `documents` (octets), dans l'ordre, chacun à partir d'une nouvelle page — le
  - `generate_transcript_docx(transcript) -> bytes` — Generate a DOCX from a Transcript instance. Returns raw bytes.

### Familles suivies hors des files

Un élément qui n'est pas une card — une installation de modèle (`InstallEvent`), une exécution du Studio (`StudioRun`) — suivi comme une card par l'assistant et le calendrier (2026-11-06) : l'app qui POSSÈDE son modèle inscrit sa famille dans son `ready()` (modèle, outils qui le désignent par `item_id`, ligne de suivi au contrat de `job_progress`, geste « statut » rejoué à sa fin). Lu par `tool_api.job_progress` et `items_of_step`, `job_follow_ups` (origine, statut) et le calendrier (début et avancement d'un élément en cours). La ligne s'écrit UNE fois, card comprise (`line` : statut normalisé, terminal/ok, progression bornée, 100 à la réussite). Une famille déclare aussi, si elle le sait, ses éléments EN COURS (`running`, 2026-12-10) : l'état des lieux de la supervision les lit (`ROUTE §10.8`)

- **Domicile** : `wama/common/services/job_families.py` · **doc** : [docs/construction/suivi/ROADMAP.md §19.2](../construction/suivi/ROADMAP.md)
- **Module** : Les FAMILLES SUIVIES hors des files d'app — ce que l'échange de l'assistant suit et raconte, et que le calendrier date, pour un élément qui n'est pas une card (2026-11-06).
- **API publique** (6) :
  - `class JobFamily`
  - `line(family: str, pk, *, label: str, status, progress, preview_url: str='', **extra) -> dict` — La ligne de suivi au contrat de `tool_api.job_progress` — UNE écriture pour la card d'app
  - `register(family: JobFamily) -> None` — Inscrit une famille — idempotent (un `ready()` peut être rejoué).
  - `get(key)` — La famille `key`, ou None (une card d'app n'en est pas une : elle est à `TRIAD_SPECS`).
  - `for_tool(tool_name)` — La famille dont `tool_name` crée ou lance les éléments, ou None.
  - `families() -> list`

### Fin de tâche racontée dans le fil d'origine

La fin d'un traitement (notification `job_done`/`job_failed`, qui DÉSIGNE l'élément) racontée dans le fil de l'assistant d'où la tâche a été demandée : origine LUE dans les étapes d'outils persistées (`tool_api.items_of_step`), geste « statut » RÉELLEMENT joué, sorties déclarées, enregistrement au fil — une fois, sous verrou, AVANT publication (`tell`). Commun aux surfaces : la passerelle la relève par un curseur de canal, joint les fichiers, et republie au retour du canal ce que le fil a raconté (`told_since`) et que le salon ne montre pas ; le fil WEB par la relève de la cloche (`wama:notifications`), le chat la DIT. Une fin arrivée PENDANT le tour qui l'a lancée part avec sa réponse (`notices_of_turn`, joint par `conversation_turn` ; `tell` raconte une seule fois). Et l'entre-deux (2026-10-20) : les éléments lancés suivis SOUS la réponse, dans l'état de leur card (`turn_jobs` → `tool_api.job_progress`, `api/ai-chat/jobs/`), leur fin demandant la relève ; depuis le 2026-11-04, déjà finis aussi (ouverts sur leur Sortie, au tour comme au rechargement du fil) ; depuis le 2026-11-05, un LOT lancé y est UNE ligne — l'état de sa card mère (`tool_api.batch_progress`), un seul aperçu qui suit la dernière fille finie — et UNE fin racontée quand plus rien n'y bouge (`_tell_batch`), au-delà de 20 éléments seuls « + N autres » vers leur file ; depuis le 2026-11-06, un élément qui n'est pas une card aussi (`job_families`)

- **Domicile** : `wama/common/services/job_follow_ups.py` · **doc** : [docs/construction/suivi/ROADMAP.md §19.2](../construction/suivi/ROADMAP.md)
- **Module** : La FIN D'UNE TÂCHE racontée dans le fil d'où elle a été demandée — brique commune à toute surface de l'assistant (canaux de la passerelle, fil web).
- **API publique** (21) :
  - `notice_text(note) -> str` — Le texte d'une fin de tâche : son titre (« … terminé » / « … a échoué ») et son détail — et,
  - `family_model(family)` — Le modèle des éléments d'une FAMILLE : celui de son adapter de détail (une card d'app), ou
  - `origin_turn(note, surface: str)` — Le TOUR de cette surface où l'élément de la notification a été créé ou lancé — lu dans les
  - `origin_conversation(note, surface: str)` — Le fil de cette surface où l'élément de la notification a été créé ou lancé (`origin_turn`).
  - `dev_origin_turn(note, surface: str)` — Le tour de CETTE surface dont une étape `dev_*` a rendu le `job_id` de la notification — la
  - `dev_origin_conversation(note, surface: str)` — Le fil de ce tour (`dev_origin_turn`).
  - `status_step(note, user) -> dict` — Le geste « statut », RÉELLEMENT joué : c'est l'étape que l'échange enregistre au fil. Une
  - `declared_output_urls(note) -> list` — Les sorties DÉCLARÉES de l'élément d'une fin RÉUSSIE, en URL `/media/…` décodées
  - `already_told(conversation, note, title: str=None, since=None) -> bool` — Cette fin a-t-elle déjà été racontée dans ce fil ? Une notification se relève par chaque
  - `record(conversation, note, response: str, step: dict, title: str=None, place: str='') -> None` — Enregistre au fil la fin de tâche — un échange comme un autre
  - `outputs_to_join(note, step) -> list` — Les sorties qu'une surface JOINT à une fin racontée (pièces jointes d'un canal) : celles de
  - `turn_batches(steps) -> set` — Les LOTS qu'un tour a lancés : `{(surface, id du lot)}` (`tool_api.batch_of_step`).
  - `launched_batch(note, turn)` — `(surface, id du lot)` si l'élément de la notification est une card fille d'un lot que
  - `batch_end_title(state) -> str` — Le titre de la fin d'un lot — le libellé de son app (`app_identity`) et le titre du lot, dans
  - `batch_end_text(state, step) -> str` — La fin d'un LOT dans le fil : son titre, ses comptes, ses échecs NOMMÉS (le premier geste qui
  - `told_since(surface: str, since) -> list` — Les fins RACONTÉES sur cette surface depuis `since`, relues du fil tel que `record` l'écrit :
  - `turn_designations(steps) -> tuple` — Ce qu'un tour a désigné : `({(famille, id)}, {job_id})` — les éléments d'app lus par
  - `turn_jobs(user, steps) -> list` — Les éléments qu'un tour a créés ou lancés, chacun dans l'état de sa card (`tool_api.
  - `notices_of_turn(user, steps, since) -> list` — Les fins de tâche ARRIVÉES PENDANT un tour, pour ce qu'il a désigné — ids de notification.
  - `tell(note, surface: str, compose)` — Raconte UNE fin de tâche dans son fil d'origine sur cette surface, une seule fois :
  - `web_follow_ups(user, notification_ids, absolute=lambda url: url, thread_key: str='') -> list` — Les fins de tâche à raconter dans les fils WEB de `user`, pour les notifications que sa cloche

### Garde des URL sortantes

Valide toute cible de téléchargement pilotée par une saisie : schéma, identifiants, et adresses privées/bouclage/lien-local — anti-SSRF ; chaque redirection jugée avant l'envoi, sans emporter les identifiants chez un autre hôte ; mode réseau privé admis (`allow_private`, `check_host`) pour une cible interne par nature — les dossiers distants du gestionnaire

- **Domicile** : `wama/common/utils/url_guard.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Garde des URL SORTANTES — WAMA ne doit pas devenir une sonde vers son propre réseau.
- **API publique** (4) :
  - `class UrlRefusee(ValueError)` — URL rejetée par la garde de sortie. Message destiné à l'utilisateur.
  - `check_host(host: str, *, allow_private: bool=False) -> None` — Juge un HÔTE sortant (nom ou adresse) ; lève `UrlRefusee`. La moitié « réseau » de
  - `verifier_url(url: str, *, allow_private: bool=False) -> str` — Valide une URL sortante. Rend l'URL normalisée, ou lève `UrlRefusee`.
  - `guarded_request(method: str, url: str, *, allow_private: bool=False, **kwargs)` — Une requête `requests` dont CHAQUE saut est jugé AVANT d'être envoyé (2026-11-06, audit de

### Générateur de QR codes

Encode un texte/URL en PNG/SVG (segno, déterministe) — QR d'appariement de la passerelle aujourd'hui ; enrôlement TOTP et domaine Imager demain

- **Domicile** : `wama/common/utils/qr.py` · **doc** : [docs/construction/suivi/ROADMAP.md §19](../construction/suivi/ROADMAP.md)
- **Module** : Générateur de QR codes — brique COMMUNE (aucune logique d'app ici).
- **API publique** (2) :
  - `qr_png(data: str, *, scale: int=6, border: int=4) -> bytes` — Le QR en PNG (octets, en mémoire) — la forme qui se JOINT (message Discord, mail).
  - `qr_svg(data: str, *, scale: int=6, border: int=4) -> str` — Le QR en SVG (texte) — la forme qui s'EMBARQUE dans une page (enrôlement TOTP à

### Historique de conversation (serveur)

L'historique de l'assistant côté SERVEUR — remplace le localStorage web et le dict en mémoire de la passerelle (perdus au changement de navigateur / au redémarrage). COUCHE AU-DESSUS du moteur, jamais une dépendance : run_assistant_turn continue d'accepter un history explicite (moteur sans état, testable sans base). Consommé par la vue web ET la passerelle de canaux (gateway/core, discord_bot) — cf. ROADMAP §19.5. Depuis le 2026-12-04, PLUSIEURS discussions au web : le menu du chat (`ai_chat_threads`) et l'outil de l'assistant jouent `act_on_thread` ; le compte retient celle qui est ouverte (`open_key`). Depuis le 2026-12-06, le MÊME fil partout : un message privé Discord reprend un fil du web par son numéro (`find`, `key_in`), et l'inverse ; chaque tour garde OÙ il a été dit (`place_of`, `said_on`, `address_of`) ; un fil de salon (`shared`) ne se liste ni ne se reprend ; les commandes `/discussions`, `/nouvelle`, `/reprendre`. Depuis le 2026-12-23, une FAMILLE À AUTEUR (registre `discussions`, `user_discussions`) : la page « Mes discussions » sur les briques communes (tuiles, filtre, volet, menu « … »), le partage EN LECTURE par la modale commune (`ScopedVisibility`) — lue, jamais reprise par qui la reçoit (`read_discussion`)

- **Domicile** : `wama/common/services/conversation_store.py` · **doc** : [docs/construction/suivi/ROADMAP.md §19.5](../construction/suivi/ROADMAP.md)
- **Module** : Store de conversation — l'historique de l'assistant, côté SERVEUR.
- **API publique** (32) :
  - `thread(user, surface: str='web', thread_key: str='', shared: bool=False) -> Conversation` — Le fil de cet utilisateur pour cette surface — créé au besoin. Une clé `#<numéro>` (`ref_of`)
  - `ref_of(conversation) -> str`
  - `find(user, surface: str='web', thread_key: str='')` — Le fil que cette clé désigne pour cette surface, sans le créer, sinon None : le sien, ou — par
  - `identity(user, surface: str='web', thread_key: str='') -> tuple` — `(surface, clé)` du fil que la clé désigne — ce qui range un accord en attente
  - `place_of(surface: str, address: str='') -> str` — OÙ un tour est dit : la surface, et pour un canal l'adresse où poster (`discord:<id>`).
  - `said_on(surface: str)` — Les tours DITS sur cette surface (filtre de `ConversationTurn`) — ceux d'avant la marque
  - `address_of(turn) -> str` — Où poster ce qui répond à ce tour sur son canal : l'adresse de son lieu, sinon la clé du fil
  - `discussion_surfaces() -> tuple` — Les surfaces où une PERSONNE converse et peut reprendre ses fils : le web et les canaux
  - `discussion_rows()` — Les fils qu'on reprend d'un lieu à l'autre, de TOUS les comptes : nés au web ou en message
  - `listed(rows)` — Sans les fils encore vierges (pas de titre) : ce que montrent le menu, la page et le registre.
  - `discussions_of(user) -> list` — Les discussions du compte, reprises partout ; la plus récemment active d'abord, sans les
  - `discussion(user, number)` — La discussion du compte que ce numéro désigne (`#43` ou `43`, celui de `discussions_of`),
  - `key_in(conversation, surface: str, user=None) -> str` — La clé qui désigne ce fil DANS cette surface, pour `user` : la sienne, ou son numéro s'il est
  - `place_label(conversation, surface: str) -> str` — D'où vient un fil né ailleurs (« Discord »), '' pour un fil de la surface.
  - `answering(user, conversation) -> bool` — L'assistant y répond EN CE MOMENT, pour `user`, dans un lieu : la supprimer perdrait sa réponse
  - `in_use(user, conversation) -> bool` — Ouvert dans un lieu, ou l'assistant y répond (`answering`) : l'effacer depuis l'assistant
  - `speaking(surface: str, thread_key: str='', shared: bool=False)`
  - `speaking_place(user) -> tuple` — `(surface, clé du fil, partagé)` du tour en cours — hors d'un tour, la discussion ouverte au web.
  - `history(conversation, limite: int=MAX_TOURS) -> list` — Les derniers tours du fil, au format attendu par `run_assistant_turn`.
  - `record_exchange(conversation, message: str, resultat: dict, place: str='') -> None` — Enregistre le tour utilisateur ET la réponse de l'assistant, en une transaction.
  - `last_loaded_domain(conversation, limite: int=MAX_TOURS) -> str` — Domaine chargé au cours du fil (`charger_competence`, du plus récent au plus ancien), ou ''.
  - `display_entries(conversation, limite: int=60) -> list` — Les derniers tours du fil au format d'AFFICHAGE d'une surface : les étapes d'outils
  - `open_key(user, surface: str='web') -> str` — La clé du fil OUVERT de ce compte sur cette surface ('' = le fil d'origine).
  - `remember_open(user, thread_key: str, surface: str='web') -> str` — Retient le fil ouvert — celui qu'on choisit, et celui où l'on vient d'écrire.
  - `title_of(user, thread_key: str='', surface: str='web') -> str`
  - `running_message(user, thread_key: str='', surface: str='web') -> str | None` — La question à laquelle l'assistant répond EN CE MOMENT dans cette discussion, sinon None.
  - `turn_running(user, thread_key: str, message: str, surface: str='web')` — Le temps d'un tour, la discussion dit qu'il COURT (2026-12-04) : quittée ou rechargée en pleine
  - `act_on_thread(user, action: str, thread_key: str='', title: str='', surface: str='web') -> str` — Joue un geste sur une discussion de `user` et rend la clé du fil ensuite OUVERT.
  - `rename(conversation, title: str) -> str` — Donne ce titre à la discussion — le menu du chat, l'assistant et la page des discussions
  - `clear(user, conversation_id: int) -> bool` — Supprime UN fil — uniquement l'un des SIENS.
  - `clear_thread(user, surface: str='web', thread_key: str='') -> bool` — Supprime le fil NOMMÉ `(user, surface, thread_key)` — le geste « Effacer » du chat web et
  - `forget_side_state(conversation)` — Ce qui vit À CÔTÉ d'une discussion pour son auteur, dans chaque lieu où elle s'ouvre : l'accord

### Ingest de source

Télécharge une source distante vers le FileField, déclaré par WAMA_INGEST. ⭐ Depuis le 2026-10-13 (décision de Fabien) : DÈS LA CRÉATION, hors requête — récepteur `post_save` sur tout modèle à WAMA_INGEST → tâche `common.ingest_source` (file default) ; le lancement rattrape un échec et attend un téléchargement en cours (verrou partagé). `derive` (chemin pointé) DÉCLARÉ dans la spec ; une page web gardée en `.html` ; nature d'une URL AVANT téléchargement : `url_ingest.url_nature` (même table que la décision page/média). Depuis le 2026-10-20 : `download_to_user`, l'URL d'une entrée qui n'est pas encore une card (card d'entrée du Studio) — mêmes primitives, déposée dans l'espace du compte comme un fichier du gestionnaire ; `declared_mode`, le mode que l'app destinataire DÉCLARE dans son `WAMA_INGEST` ; `domain_ingest` / `port_url_source` (2026-11-23), la déclaration du domaine d'une card et le port qui offre l'URL. Depuis le 2026-12-15, une adresse se dépose au SAS sans card, hors requête (`queue_sas_download` → tâche `common.download_to_sas`, l'utilisateur prévenu) — même entrée pour le gestionnaire de fichiers et l'assistant

- **Domicile** : `wama/common/utils/source_ingest.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : source_ingest — Ingest média DÉCLARATIF et COMMUN (hors common/manifests/**).
- **API publique** (14) :
  - `is_remote(ref) -> bool` — Cette entrée est-elle une URL à télécharger (http, https) plutôt qu'un chemin ?
  - `declared_mode(model) -> str` — Le mode (`audio` | `smart` | `media`) qu'un modèle d'élément DÉCLARE pour son entrée
  - `app_mode(app_id) -> str` — Le mode d'une URL destinée à l'app `app_id` : celui que son modèle d'élément déclare
  - `domain_ingest(app_id, domain_id=None) -> dict | None` — La déclaration `WAMA_INGEST` du modèle d'élément d'une CARD — celui de la surface de son
  - `port_url_source(app_id, domain_id, types) -> str` — Le champ qui GARDE l'URL du port de travail d'une card ('' : ce port n'offre pas l'import par
  - `port_mode(app_id, domain_id, types) -> str` — Le mode de téléchargement d'une URL donnée à un PORT (`types` : ses natures) — le mode qui ne
  - `download_to_user(user, url, mode='media') -> str` — Télécharge `url` dans l'espace temporaire de `user` et rend son chemin (relatif à
  - `queue_sas_download(user, url) -> str` — Met en file le téléchargement d'une ADRESSE dans le sas de `user`, sans créer de card — le
  - `download_to_sas_now(user_id, url)` — Le corps de `common.download_to_sas` : télécharge au sas, puis PRÉVIENT — l'arrivée (le nom
  - `ensure_local_input(instance, *, console=None, derive=None)` — Si `instance` déclare `WAMA_INGEST` et a une URL dans son champ source mais
  - `ingest_state(instance)` — Ce que l'Entrée d'une card peut dire de sa SOURCE distante tant que le fichier manque :
  - `ingest_now(instance)` — Le téléchargement DE CRÉATION (tâche `common.ingest_source`) : `ensure_local_input`, avec
  - `schedule_ingest(instance) -> bool` — Met en file le téléchargement de l'entrée d'une card dont la source est une URL http(s)
  - `register_source_ingest_receivers()` — Branche le récepteur sur tout modèle qui DÉCLARE `WAMA_INGEST` — aucune app n'écrit rien.

### Intake universel de fichiers

Que peut faire WAMA de ce fichier ? — ports d'app + lot + manifeste + médiathèque + sondes des mondes (outil assistant inspect_user_file)

- **Domicile** : `wama/common/utils/intake.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : intake — « Que peut faire WAMA de ce fichier ? » : l'index inverse type → capacités (COMMUN).
- **API publique** (2) :
  - `register_intake_probe(key: str, fn) -> None` — Un monde déclare sa sonde d'intake (appelé depuis son `apps.py:ready()`).
  - `capabilities_for_path(path, user=None) -> dict` — Chemin de fichier → cibles typées AVEC leur rôle, composées des déclarations — pour `user`

### La trace des outils de l'assistant, devenue une mesure

Chaque étape d'outil porte son verdict (`ok`) et sa durée (`seconds`), écrits par UN constructeur (`step`) pour tous ses écrivains — la boucle, les relances de fin de tâche, les familles suivies — sous UNE règle d'échec (`result_error`, celle des refus du tour). Le lecteur (`usage`) agrège par outil : appels, échecs, durée médiane, erreurs les plus fréquentes, sous-agents compris ; lu par `manage.py tool_usage` (opération « Outils de l'assistant ») et par la page des apps (comptes seuls). L'AUTO-DIAGNOSTIC de l'assistant (2026-11-16, `WAMA_HARNESS §9` chantier 3)

- **Domicile** : `wama/common/services/tool_trace.py` · **doc** : [docs/construction/ia/WAMA_HARNESS.md](../construction/ia/WAMA_HARNESS.md)
- **Module** : La TRACE des outils de l'assistant devenue une MESURE — `WAMA_HARNESS §9`, chantier 3 (écart 6).
- **API publique** (7) :
  - `result_error(result) -> str` — L'erreur que porte le résultat d'un outil, '' s'il a abouti — LA règle (contrat des outils :
  - `step_held(entry: dict) -> bool` — L'étape attend-elle l'accord de l'utilisateur (`pending_actions.hold`) ? Ni faite, ni refusée.
  - `step(tool: str, args, result, *, started: float | None=None, **extra) -> dict` — Une étape d'outil telle que la trace la garde : `{tool, args, result, ok[, seconds]}` et ce
  - `step_ok(entry: dict) -> bool` — L'étape a-t-elle abouti ? Son champ `ok` ; pour une étape écrite avant lui, la même règle.
  - `family(tool: str) -> str` — La famille d'un outil : `development` (surface de développement, `dev_*`), `external` (un
  - `callable_tools() -> set` — Les outils que l'assistant peut appeler : le registre, la surface de développement, et le
  - `usage(days: int | None=None) -> dict` — Ce que les fils persistés disent des outils, sur les `days` derniers jours (tout, sinon).

### Le champ qui garde la valeur d'un port

Où se range la valeur d'un port d'entrée sur un élément : `register_port_fields` au `ready()` de l'app, rejoué dans celui des jumelles par `apps_gen` (les seuls écarts hérités, liste qui ne doit que baisser), sinon le champ HOMONYME du port (les apps nées d'un manifeste), sinon aucun. `port_value` : un champ partagé par deux ports (l'avatar, photo OU objet 3D) rend le fichier au port que sa nature désigne (`input_match.work_token_for`). Un consommateur ne nomme plus de colonne. Un port SANS colonne garde ses fichiers dans la table commune des entrées (`ElementInput`, 2026-11-25 : un rang par fichier, `store_port_inputs` / `port_files`), libérés au retrait, recopiés à la duplication, suivis au transfert ; une app y DÉCLARE ses ports (`table=`) et lit en repli l'ancienne colonne d'un port qui l'a quittée (`legacy=`, vidée à l'écriture) ; `store_by_nature` range une entrée que plusieurs ports se disputent sur celui de sa nature (l'avatar : photo OU objet 3D), les autres vidés. `element_value` : un NOM de déclaration (spec du volet, aperçu, réglages surveillés) désigne un champ OU un port (`watched_value` : d'un port à plusieurs fichiers, chacun compte). Une vue d'ajout, écrite à la main ou générée, range ce qu'elle reçoit par `store_received_ports`. Une ligne de la table est l'EMPLOI d'un port (2026-11-29, décision de Fabien du 28/11) : son fichier et ce que la card en fait — `edits`, les gestes posés sur les pistes de ce fichier, chaque liste sous le nom de sa piste (`store_port_edits` / `port_edits`, périmés quand le fichier change) ; un port que garde une colonne a alors une ligne SANS fichier, que tout lecteur d'un fichier ignore, et le jour où sa colonne rejoint la table son fichier entre dans cette ligne (`adopt_file`). Le CONTENU texte SAISI (2026-11-29, décision de Fabien du 26/11 : la consigne reste une valeur, le contenu saisi devient un fichier) : `store_typed_content` en fait le `.txt` du port de contenu que l'app déclare (`media_paths.typed_content`), à l'ajout — la vue générée comprise ; `follow_typed_content` réécrit ce fichier quand le champ texte qui en est le cache est écrit (`source_text` de la spec, ou le cache DÉCLARÉ, `caches=`, d'une app qui a une consigne à côté — les paroles du composer). Deux écrivains : une SAISIE de l'utilisateur dans un réglage (`typed=True`, `batch_views.settings_saved`) prend le chemin d'un texte tapé à la card ou d'un fichier versé — elle devient TOUJOURS le fichier, celui qu'elle remplace est libéré (2026-12-02) ; un PROCESS (`task_skeleton._follow_written_content`) ne fait suivre le fichier que pour un contenu en saisie seule (`app_registry.typed_only`) ou un port encore sans fichier — un fichier présent se garde, le cache pouvant en être dérivé

- **Domicile** : `wama/common/utils/port_fields.py` · **doc** : [docs/construction/ui/INPUT_MODEL_MATCHING.md](../construction/ui/INPUT_MODEL_MATCHING.md)
- **Module** : OÙ SE RANGE LA VALEUR D'UN PORT — le lecteur commun des entrées d'un élément (2026-11-24).
- **API publique** (36) :
  - `register_port_fields(model, mapping: dict, *, table=(), legacy: dict=None, aliases: dict=None, caches: dict=None) -> None` — Déclare, pour le modèle d'élément `model` (classe, instance ou `'app.Modèle'`), le champ des
  - `registered_caches() -> dict` — Les caches texte déclarés des contenus, par étiquette de modèle (`_CACHES`).
  - `registered_aliases() -> dict` — Les anciens noms des ports renommés, par étiquette de modèle (`_ALIASES`).
  - `canonical_port(model, port: str) -> str` — Le port que désigne `port` — lui-même, ou le port dont il est l'ancien nom (`aliases`).
  - `table_ports(model) -> tuple` — Les ports que le modèle déclare vivre dans la table commune des entrées (`table` / `legacy`).
  - `registered_table() -> dict` — Les ports déclarés « dans la table », par étiquette de modèle (`_TABLE`).
  - `registered() -> dict` — Toutes les déclarations, par étiquette de modèle — ce que lisent l'extracteur et la garde.
  - `registered_legacy() -> dict` — Les anciennes colonnes des ports passés dans la table, par étiquette de modèle (`_LEGACY`).
  - `legacy_field(model, port: str) -> str` — L'ancienne colonne de `port` si elle existe encore sur le modèle, sinon ''.
  - `element_value(element, name: str)` — La valeur que désigne `name` sur un élément : son ATTRIBUT (champ, propriété) — ou, quand
  - `watched_value(element, name: str)` — La valeur qu'un process SURVEILLE sous `name` (`process_runs.snapshot`) : celle
  - `port_field_map(model) -> dict` — `{port: champ}` que le modèle d'élément déclare (`register_port_fields`), ou {}.
  - `port_field(model, port: str) -> str` — Le champ du modèle d'élément `model` (classe ou instance) qui porte la valeur de `port` —
  - `ports_sharing(model, field: str) -> list` — Les ports que le modèle range dans le MÊME champ `field` (déclarés), dans l'ordre déclaré.
  - `port_value(element, port: str)` — La valeur de `port` sur `element` : le fichier (`FieldFile`) ou le texte du champ qui le
  - `input_rows(element, port=None) -> list` — Les lignes de la table commune des entrées de cette card (d'un port, ou de tous), par port
  - `port_files(element, port: str) -> list` — Les fichiers de `port` sur `element` : celui de sa colonne quand il en a une (0 ou 1 fichier,
  - `instruction_fields(model) -> dict` — `{port: champ}` des CONSIGNES que le modèle d'élément garde en base : les ports de rôle
  - `holds_table_input(element) -> bool` — Une ligne de la table commune des entrées porte-t-elle un FICHIER pour cette card ? UNE
  - `card_inputs(element) -> list` — Ce que la card a REÇU, port par port : `[(port, valeur)]` — un fichier par rang pour un port
  - `store_port_inputs(element, port: str, received) -> int` — Range sur `element` (déjà créé) ce qu'il a REÇU sur `port` — des `ReceivedInput`
  - `store_received_ports(request, user, element, app_name: str, ports=None) -> str` — Range sur `element` (déjà créé) ce que la requête de dépôt a reçu sur chacun des ports que
  - `store_by_nature(element, ports, received) -> str` — UNE entrée que plusieurs ports se disputent (l'avatar : photo OU objet 3D) : `received`
  - `release_inputs(element, port=None) -> int` — La card part (ou un port est remplacé) : ses lignes de la table s'oublient, et chacun de
  - `port_provenance_field(port: str, rank: int) -> str` — L'adresse, dans la provenance (`InputProvenance.field`), d'une entrée de la TABLE des ports —
  - `forget_port_provenance(element, port) -> int` — Oublie les traces de provenance des entrées du port `port` de `element` (tous rangs) : elles
  - `copy_inputs(source, target, *, own_files: bool=False) -> int` — La copie d'une card (`duplicate_instance`) porte les mêmes entrées : chaque ligne recopiée sur
  - `typed_content_port(model) -> str` — Le port de CONTENU texte (jeton de `kind: 'text'`, rôle `travail` — `app_modes.INPUT_TYPES`)
  - `typed_content_cache(model) -> str` — Le champ TEXTE où l'élément garde le texte de son contenu — un CACHE dérivé de son fichier :
  - `typed_content_text(element)` — Le texte que DIT le fichier du port de contenu de `element` (lu en UTF-8, blancs de bord
  - `store_typed_content(element, text, *, title: str='') -> bool` — Le contenu SAISI de `element` (déjà créé) devient le `.txt` de son port de contenu
  - `content_file_text(element)` — Le texte que DIT le fichier du port de contenu, quel que soit son format : un `.txt` lu tel
  - `follow_typed_content(element, touched=None, *, typed: bool=False) -> bool` — Le CACHE texte d'un contenu vient d'être ÉCRIT : le fichier de son port le SUIT — un `.txt`
  - `port_edits(element, port: str, rank: int=0) -> dict` — Les GESTES que la card a posés sur les pistes du fichier de `port` (rang `rank`) :
  - `store_port_edits(element, port: str, track: str, edits, rank: int=0) -> dict` — Range la liste `edits` des gestes de la piste `track` du fichier de `port` (rang `rank`) —
  - `adopt_file(rows, address: dict, port: str, name: str, *, user_id, original_name: str='') -> bool` — Un port QUITTE sa colonne pour la table : son fichier entre dans la ligne d'emploi qui

### Moteur de l'assistant IA

Boucle agentique multi-surface (prompts, outils tool_api, local/cloud) — la vue web et /api/v1/assistant/chat/ en sont des clients. Porte aussi les SOUS-AGENTS et le COUNCIL (2026-10-29, `WAMA_HARNESS §7.4`) : bornes d'un tour, verbe `delegate` (vagues parallèles par serveur, agents du registre de 1 à n, vote / décideur / relecture croisée), réglage « Sous-agents » auto + curseur. Et ses COMMANDES (2026-11-06, `assistant_commands`) : `/concile`, `/competence`, `/effort`, `/modele`, `/oublier`, `/code`, `/aide` — déclarées une fois, jouées par `conversation_turn` pour toutes les surfaces, chacune un geste existant rendu explicite

- **Domicile** : `wama/common/services/assistant_engine.py`
- **Module** : Moteur de l'assistant IA — boucle agentique multi-surface (chantier « passerelle de canaux », étape 0).
- **API publique** (20) :
  - `web_voice_prompt(user, surface: str) -> str` — La consigne de voix et d'avatar de la surface web, avec l'état de CET utilisateur —
  - `surface_attaches_files(surface: str) -> bool` — La réponse de cette surface est-elle publiée par un ADAPTATEUR qui joint les fichiers ?
  - `turn_model_key(provider, llm_model) -> str` — Clé de CATALOGUE du modèle d'un tour (`albert:…`, `ollama:…`) — '' sans modèle nommé.
  - `expected_wait(model_key: str) -> float` — Attente APPRISE avant le premier texte d'un tour par ce modèle, en secondes — 0 tant
  - `assistant_settings(user) -> dict` — Réglages DURABLES de l'assistant pour `user` (brique commune `user_settings`, app
  - `check_chat_model(user, model_key: str) -> tuple` — Un modèle de conversation est-il CHOISISSABLE par `user` ? `(None, 0)` si oui, sinon
  - `set_chat_model(user, model_key: str) -> dict` — Change le modèle de conversation de `user` — le réglage durable `assistant.model`.
  - `kept_turn_model(key: str) -> str` — Le modèle que l'assistant a tiré sous `key` (cache PARTAGÉ : web, API, canaux, workers),
  - `keep_turn_model(key: str, model_key: str) -> None` — Retient `model_key` comme le modèle tiré sous `key`, pour `KEPT_TURN_MODEL_SECONDS`.
  - `resolve_turn_model(user, provider=None, model=None, domain=None, quality_intent=None, report=None) -> tuple` — (fournisseur, modèle) d'un tour — le fournisseur SE DÉRIVE du modèle, comme partout
  - `thinking_wanted(quality_intent) -> bool` — La réflexion du modèle est-elle demandée pour ce réglage de curseur ?
  - `delegation_wanted(settings: dict) -> bool` — Les sous-agents sont-ils proposés au modèle ? Le geste commun « auto + curseur + manuel » :
  - `native_tool_list(user, dev_tools: list=(), names=None) -> list` — La liste des outils au format standard (`tools=`) que reçoit un modèle déclaré
  - `turn_modules() -> list` — Les modules de WAMA que le code d'un tour (`_TURN_CODE`) importe À LA DEMANDE (dans une fonction),
  - `warm_up_in_background(log=logger, who: str='', only=None) -> None` — `warm_up` dans un fil démon, dit au journal — pour un processus qui sert tout de suite (bot
  - `warm_up(only=None) -> dict` — Remplit les caches de processus du tour d'assistant — `{étape: secondes | 'erreur : …'}`.
  - `message_with_deposits(text: str, paths) -> str` — Le message d'un tour qui DÉPOSE des fichiers dans l'espace de l'utilisateur — UNE graphie
  - `split_deposits(message: str) -> tuple` — `(en-tête, texte)` d'un message écrit par `message_with_deposits` — `('', message)` sans
  - `conversation_turn(user, message: str, *, surface: str='web', thread_key: str='', provider: str=None, model: str=None, domain: str=None, on_event=None, page: st…` — UN tour, avec historique PERSISTÉ côté serveur — la voie normale pour une surface.
  - `run_assistant_turn(user, message: str, provider: str=None, model: str=None, history: list=None, domain: str=None, surface: str='web', on_event=None, escalated_…` — UN tour de conversation avec l'assistant WAMA — cœur SANS ÉTAT, commun à toutes les

### Pages qu'un utilisateur peut ouvrir (« emmène-moi sur… »)

Les pages du menu Applications — apps du catalogue et surfaces déclarées, lues par `get_app_groups` — filtrées par le DROIT du menu (`accessible_apps`) mais pas par la préférence d'affichage, qui ne retire aucun droit. Sert l'outil `open_page` ; le chat web suit la page une fois la réponse dite (`applyActions`, 2026-10-11). Et depuis le 2026-10-14 les pages du COMPTE (profil, journal, calendrier, catalogues…), DÉCLARÉES par l'app qui les porte (`register_account_page`) : le menu du compte en est GÉNÉRÉ, et leur droit est celui de la requête réelle (`can_open_page` : fermeture au visiteur, politique du chemin, décorateur de la vue) — une garde de PARITÉ confronte chaque déclaration à la réponse de sa vue. L'INVERSE depuis le 2026-11-28 : `page_at` rend la page où SE TROUVE le compte, lue de l'adresse que le chat poste avec un tour (mêmes pages, même droit, domaine courant compris) — l'assistant s'en sert pour préciser sa réponse, jamais pour la restreindre (`assistant_engine._page_line`, `WAMA_HARNESS §9` S). Depuis le 2026-12-15, les pages PUBLIÉES de l'accueil (présentations, rapports, archives — `common/reports.published_pages`, qui GÉNÈRE aussi le menu de l'accueil) y entrent au droit de leur chemin (`published_entries`), et `page_at` dit l'ÉLÉMENT que l'adresse désigne (`_element_at` : route déclarée + identifiant entier). Les pages À PARAMÈTRE depuis le 2026-12-16 : l'ONGLET montré d'une page d'app (« À propos », « Aide »… — `APP_PAGE_TABS`, la déclaration que la page rend), le DOCUMENT lu, la page d'ÉDITION d'une card (`/common/surface/…`, la page de l'app qu'elle nomme) ; `open_page` ouvre chacune (`tab`, un document par son nom, `item` par la règle du ✎ de la card — `element_pages`)

- **Domicile** : `wama/common/services/navigation.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : Les PAGES qu'un utilisateur peut ouvrir — ce que l'assistant propose quand on lui demande « emmène-moi sur… » (outil `open_page`, 2026-10-11), et le menu du compte (2026-10-14).
- **API publique** (17) :
  - `account_pages_for(user, allowed_apps=None) -> list` — Les pages du COMPTE que `user` peut ouvrir, dans l'ordre du menu : `[{'key', 'label',
  - `account_menu(user, allowed_apps=None) -> list` — Le menu du COMPTE de `user` : `[{'key', 'label', 'icon', 'submenu', 'pages': […]}]`, une
  - `remember_page_domain(user, app: str, domain: str) -> bool` — Retient `domain` comme celui de `user` pour `app` — s'il est DÉCLARÉ par l'app. Rend False
  - `domain_links(app: str, url: str) -> list` — Un LIEN par domaine d'une app qui en a plusieurs : `[{'id', 'label', 'icon', 'description',
  - `page_domain(request, app: str)` — Le DOMAINE de la page d'app que sert `request` (`MODES_QUEUE_UX §2ter`, décision de Fabien
  - `landing_tab(request) -> str` — L'onglet sur lequel s'ouvre une page d'app : celui que l'ADRESSE nomme (`?tab=`), sinon celui
  - `has_app_tabs(key) -> bool` — La page de `key` porte-t-elle les onglets `APP_PAGE_TABS` ? Celle d'une app du catalogue, et
  - `page_tab(name) -> dict | None` — L'onglet déclaré que `name` désigne — son id (`help`), son volet (`help-pane`) ou son
  - `tab_url(url: str, tab: dict) -> str` — L'adresse d'une page d'app ouverte sur l'onglet `tab` : son ancre de volet.
  - `set_landing_tab(user, tab: str) -> bool` — Règle l'onglet d'arrivée de `user` ; False (rien d'écrit) pour un onglet inconnu ou un
  - `navigable_pages(user) -> list` — Les pages que `user` a le DROIT d'ouvrir : `[{'key', 'label', 'url', 'world',
  - `published_entries(user, allowed_apps=None) -> list` — Les pages PUBLIÉES de l'accueil que `user` peut ouvrir — présentations, rapports, archives
  - `scene_pages(user, allowed_apps=None) -> list` — Les SCÈNES 3D que `user` peut ouvrir (`common/scenes.py`, 2026-10-30 — demande de Fabien :
  - `find_page(user, page: str)` — La page que `page` désigne (clé, libellé ou alias, casse et accents ignorés) parmi celles
  - `page_at(user, address) -> dict | None` — La page où SE TROUVE `user`, lue de l'adresse que son navigateur poste avec un tour de
  - `element_pages(user, app: str, pk) -> dict` — Les pages d'ÉDITION de l'élément `pk` de `app` que `user` peut lire (2026-12-16, outil
  - `absolute_url(path: str) -> str` — L'adresse COMPLÈTE d'une page, pour une surface hors navigateur (un canal) — '' si

### Pipeline de prompts

Traduction/enrichissement centralisés, déclarés par PROMPT_TARGETS ; fichiers de référence compris et repliés (`reference_field`), lus pour leur CONTENU ou leur FORME (`reference_reading`, 05/10 — le modèle de mise en page du Writer). Le CONTEXTE d'une card (port `context_document`, 2026-12-02 : fichiers joints ou choisis « Depuis mon RAG ») se lit par la même compréhension (`card_context`) et se donne aux process qui rédigent (`llm_utils.with_context` — images-clés, description, résumé et cohérence du Describer ; `CONTEXT_RULE`, la règle qu'une consigne suit aussi) ; `reference_field` nomme un champ, un PORT ou une liste des deux (2026-12-03 : le document de référence ET le contexte du Writer). Une section `[[when <connecteur>]]` d'un skill n'est envoyée qu'à la phrase qui dit ce mot logique (`prompt_skills.applicable`, `natural_logic.WORDS`, 2026-12-03). Un STYLE choisi sur la card (`style_field`, skill `style-<slug>`, 2026-12-25) s'ajoute au skill de l'app, enrichissement coupé compris (`prompt_enrichment.restyle`)

- **Domicile** : `wama/common/utils/prompt_enrichment.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : Enrichissement de prompt génératif (ROADMAP §16.6, hook « A » de la PromptPipeline).
- **API publique** (6) :
  - `enrichment_enabled(user=None) -> bool` — L'enrichissement automatique est-il actif pour cet utilisateur ?
  - `build_system(skill_text: str=None, *, language: str='en', contract: str=None, style: str=None) -> str` — System prompt d'enrichissement : skill d'app (ou `_SYSTEM` générique) + clause de langue
  - `enrich_generative(prompt: str, *, language: str='en', model: str=None, provider: str='ollama', glossary=None, console=None, timeout: int=60, skill_name: str=No…` — Étoffe un prompt génératif. Retourne l'enrichi, ou `prompt` inchangé si rien à faire / erreur.
  - `restyle(prompt: str, style: dict, *, language: str='en', glossary=None, timeout: int=60, contract: str=None) -> str` — Met au `style` (`prompt_skills.load_style`) une consigne DÉJÀ étoffée, ou trop détaillée pour
  - `with_style_line(prompt: str, style: dict) -> str` — La consigne précédée de la description courte du style — le style s'applique même quand aucun
  - `enrich_on_demand(prompt: str, *, app: str=None, domain: str=None, language: str='en', model: str=None, glossary=None, timeout: int=60, keep_alive: str=_KEEP_AL…` — Enrichissement EXPLICITE (bouton ✨) : le clic vaut demande → pas d'interrupteur maître.

### Recherche & lecture web

Recherche internet + page → texte plafonné (octets ET caractères) pour l'investigation de l'assistant (outils search_web/read_web_page). La lecture bornée en flux (`read_bounded`, 2026-12-01) est aussi celle d'une page enregistrée par une card (`url_ingest.fetch_html_page`) : une borne, une lecture

- **Domicile** : `wama/common/utils/web_search.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : web_search — Recherche internet + lecture de page en CHAÎNE (COMMUN).
- **API publique** (3) :
  - `search_web(query: str, max_results: int=5, user=None) -> list` — Recherche web → [{'title', 'url', 'snippet'}], au plus `max_results` (borné 1-10).
  - `read_bounded(resp, max_bytes: int=DEFAULT_MAX_BYTES) -> tuple` — Le corps d'une réponse lue EN FLUX, borné : `(octets, tronqué)` — au plus `max_bytes`
  - `read_web_page(url: str, max_bytes: int=DEFAULT_MAX_BYTES, max_chars: int=DEFAULT_MAX_CHARS) -> dict` — Page publique → {'url', 'final_url', 'text', 'truncated'} — texte lisible borné.

### Skills de rôle de l'assistant

Posture et domaine de l'assistant (science, design, dev) + rappel du contexte de laboratoire, déclarés par domaine — distinct de l'enrichissement

- **Domicile** : `wama/common/utils/assistant_skills.py` · **doc** : [docs/construction/suivi/ROADMAP.md §19.7](../construction/suivi/ROADMAP.md)
- **Module** : Skills de RÔLE de l'assistant — qui il est, ce qu'il sait, comment il répond.
- **API publique** (9) :
  - `class AssistantDomain` — Un domaine d'intervention de l'assistant.
  - `resolve_domain(key: str=None) -> AssistantDomain` — Domaine déclaré, ou le domaine par défaut si la clé est inconnue (fail-safe).
  - `program_competences(program: str) -> tuple` — Les compétences d'un programme externe (`AssistantDomain.program`), son socle en premier.
  - `program_driven_by(tool: str)` — Le SOCLE du programme externe dont `tool` est un outil (`mcp_<programme>_…`), None sinon. Lu du nom
  - `program_announcement(program: str, label: str) -> str` — La ligne qui accompagne les outils d'un programme : ses compétences, et quand les charger — ''
  - `role_instructions(key: str=None) -> str` — Texte du skill de rôle pour ce domaine — '' si le fichier est absent.
  - `competences_announcement(sauf: str=None) -> str` — Ligne d'annonce injectée au prompt système : quelles compétences existent, et comment
  - `laboratory_context(user, question: str, key: str=None) -> str` — Extraits du corpus du laboratoire pertinents pour la question — '' si rien.
  - `greeting(user) -> dict` — Textes d'accueil pour cette surface : {'message', 'attente', 'attente_apres_ms'}.

### Traduction de texte

Traduit un texte d'une langue à l'autre : passthrough si source = cible, cache (clé : modèle, langues, glossaire, texte), glossaire de termes à ne pas traduire, découpage par paragraphes, `on_chunk` pour l'aperçu « pendant ». Le modèle est une CLÉ DE CATALOGUE : distante par `chat_with_catalog_model` avec la clé de l'utilisateur, locale par la voie Ollama gouvernée. Sans modèle désigné (2026-12-20, décision de Fabien) : pour un compte connu, le TIRAGE COMMUN de la tâche `translation` (`drawn_translator` → `llm_utils.drawn_llm(task=…)` : notes FLORES+, distants que son profil ouvre au tirage automatique), `LOCAL_MODEL` (translategemma) sans compte, quand le tirage ne rend rien, et en REPLI d'un tiré refusé ou muet — jamais d'un modèle désigné. Le traducteur local passe par le SERVICE DE TRADUCTION (uvicorn 127.0.0.1:8005, à la demande, dans la liste des services ; squelette commun des services, aucun tenant : le modèle est à l'Ollama hôte, que le gouverneur décharge lui-même) et, éteint, s'exécute chez l'appelant. `lang_routing` DÉCIDE quand traduire une consigne avant un modèle qui ne parle pas sa langue ; le service EXÉCUTE. API ÉTROITE d'une app (2026-10-28) : `translate_text` et `translate_document` — un document TRADUIT EN GARDANT SA FORME, bloc par bloc, réécrit à sa place par la couche texte commune (`document_text`, unité `block`) ; c'est elle que le rôle `codegen` reçoit quand le schéma d'une app déclare la tâche `translation` (`options_query.task` ; la spécialité `options_resolution` jusqu'au 2026-12-20)

- **Domicile** : `wama/common/utils/translator.py` · **doc** : [docs/construction/suivi/ROADMAP.md §10](../construction/suivi/ROADMAP.md)
- **Module** : TranslatorService (ROADMAP §10.B) — exécute une décision de routing langue ([[lang_routing]]).
- **API publique** (8) :
  - `refusal_reply(source: str, reply: str) -> bool` — `reply` REFUSE-t-il de traduire `source` ? Vrai quand la réponse s'ouvre sur une excuse ou un
  - `pair_fallback_said(pair: str, report: dict) -> str` — La phrase qui dit qu'un tirage de traducteur pour `pair` s'est rabattu sur un groupe plus large
  - `drawn_translator(user, report: dict=None, exclude=(), pair: str='') -> str` — Le traducteur d'un appel qui n'en désigne aucun : pour un compte CONNU, le tirage commun de
  - `local_chat(prompt: str, *, temperature, timeout) -> tuple` — La consigne `prompt` traduite par le modèle LOCAL (`LOCAL_MODEL`, Ollama hôte) —
  - `class TranslatorService`
  - `glossary_terms(glossary) -> list` — Les termes d'un glossaire : une liste telle quelle, un TEXTE un terme par ligne (la forme
  - `translate_text(text: str, source_language: str, target_language: str, *, model: str='', user=None, glossary=None, on_chunk=None, timeout: int=120) -> str` — La traduction de `text`. `model` : une clé de catalogue (vide = le tirage de la tâche pour le compte, `drawn_translator`) ;
  - `translate_document(path, out_path, source_language: str, target_language: str, *, model: str='', user=None, glossary=None, on_chunk=None, progress_callback=Non…` — Le document `path` TRADUIT dans `out_path`, sa forme d'origine conservée (même format :

## Manifestes & registres

### Adoption des mécanismes

Qui consomme quoi (imports + briques front), niveau APP vs infrastructure, et jonction registre↔grille : mécanisme adopté par des apps que rien ne vérifie

- **Domicile** : `wama/common/services/mecanismes_scan.py` · **doc** : [docs/construction/architecture/WAMA_MECANISMES.md](../construction/architecture/WAMA_MECANISMES.md)
- **Module** : Balayage d'ADOPTION des mécanismes : qui consomme quoi, et à quel niveau.
- **API publique** (10) :
  - `python_modules(base: Path)` — Chemins .py de notre code (relatifs à base), vendored et artefacts élagués.
  - `front_sources(base: Path)` — Chemins .html/.js de notre front (templates + static d'app), relatifs à base.
  - `load_sources(base: Path | None=None) -> dict[str, str]` — {chemin relatif: contenu} pour tout le corpus balayé. Coûteux : à charger UNE fois.
  - `consumers(mechanism, sources: dict[str, str]) -> list[str]` — Fichiers qui IMPORTENT le domicile (ou une annexe), hors le mécanisme lui-même.
  - `code_only(rel: str, src: str) -> str` — Le source SANS sa prose (2026-10-19) : ce qu'il fait, pas ce qu'il raconte, positions
  - `owners_of_path(path: str) -> list` — Les mécanismes qui tiennent un fichier nommé comme une PAGE le nomme — un statique comme
  - `consuming_apps(mechanism, sources: dict[str, str], found=None) -> list[str]` — Apps du catalogue dont au moins un fichier NON-HARNAIS consomme le mécanisme.
  - `adoption_matrix(sources: dict[str, str] | None=None) -> dict` — Mesure complète, UNE passe : {key: {'consommateurs': [...], 'apps': [...], 'niveau_app': bool}}.
  - `mechanisms_without_criterion(sources: dict[str, str] | None=None) -> list[tuple]` — LE contrôle de jonction : mécanismes de NIVEAU APP qu'AUCUN critère de grille ne vérifie.
  - `orphan_criteria() -> list[str]` — Garde-fou SYMÉTRIQUE : critère dont le `mechanism=` ne correspond à aucune clé du registre.

### Aperçu « pendant » à plusieurs vues

Un worker publie plusieurs vues du même instant (`publish_partial(variant=, label=)`, publieur de partiels limité dans le temps `PartialFrames` — frames JPEG, et le SON déjà produit en WAV avec ses pics depuis le 2026-10-20) ; la face PENDANT de l'aperçu les liste et sert celle demandée (`?variant=`), le volet et la visionneuse affichent le bouton de bascule (`WamaMediaPreview.variantToggle`, brique d'aperçu `preview` — il vivait dans l'inspecteur jusqu'au 2026-10-13). Né le 2026-10-04 pour basculer entre détection et floutage de l'anonymizer — toute app peut publier ses vues

- **Domicile** : `wama/common/utils/preview_utils.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Common - Preview Utilities
- **API publique** (23) :
  - `get_or_create_anonymous_user()` — Get or create the anonymous user.
  - `file_face(url, path=None, name=None)` — Payload d'aperçu d'UN fichier : `{name, url, mime_type}`, plus `content` (le texte
  - `needs_server_peaks(rel) -> bool` — Un audio de MEDIA (chemin relatif) trop lourd pour que le navigateur en dessine l'onde.
  - `server_peaks(url: str)` — `{peaks, duration}` de l'audio servi à `url` quand il est trop lourd pour le navigateur —
  - `is_work_input(app_name, name) -> bool` — Le fichier `name` (chemin ou URL) peut-il être l'ENTRÉE de la card ? LA règle de la face
  - `work_input_name(app_name, instance) -> str` — Le fichier d'ENTRÉE de la card (relatif à MEDIA_ROOT) : la clé `source_file` de sa spec de
  - `publish_partial(app_name, pk, url_or_path, variant=None, label=None, overlay=None)` — Worker : publie l'URL (média) d'un aperçu PARTIEL courant, servi par `?side=during`.
  - `class PartialFrames` — L'aperçu « pendant » d'un traitement en cours, en FICHIERS : une frame (ou plusieurs
  - `publish_partial_peaks(app_name, pk, peaks, duration=None)` — Worker : publie des PICS d'onde partiels (« waveform par parties », cf. `waveform.compute_peaks`)
  - `emit_streaming_peaks(app_name, pk, pcm, sr, buckets=800)` — Worker de streaming (COMMUN, toute app) : calcule les pics uint8 d'une fenêtre PCM courante
  - `publish_partial_text(app_name, pk, text)` — Worker : publie le TEXTE partiel courant (transcription/description qui se construit),
  - `get_partial_text(app_name, pk)` — Lecture du texte partiel (endpoints de progression des apps + `?side=during`).
  - `clear_partial(app_name, pk)` — Worker : retire l'aperçu partiel (fin de traitement — la face SORTIE prend le relais).
  - `score_faces(app_name, instance, request, output_data) -> list` — Les faces de l'aperçu d'un élément qui MONTRENT une partition — ses process dans l'ordre du
  - `at_version(request, app_name, instance)` — `(élément, None)` — l'élément tel qu'il était à la version `?version=N` (`revisions.item_at`,
  - `unified_marks(request, app_name: str, pk)` — Les PISTES de marques d'un élément, pour la PAGE — la zone temporelle sous son aperçu
  - `unified_marks_edit(request, app_name: str, pk)` — Un GESTE d'une card sur une piste d'un de ses fichiers d'entrée — masquer un segment, le
  - `card_active(request, app_name: str, pk)` — ACTIVER ou DÉSACTIVER une card dans ce qui la contient (2026-12-01, décision de Fabien : « on
  - `unified_preview(request, app_name: str, pk: int)` — Unified preview endpoint for any registered app.
  - `with_playback_copy(data, request)` — Une vidéo que le navigateur ne lit pas — ou un audio qu'il ne POSITIONNE pas juste, un MP3
  - `register_app_preview(app_name: str, model_class, file_field: str='input_file', user_field: str='user', duration_field: str=None, width_field: str=None, height_…` — Convenience function to register an app with common field patterns.
  - `anonymizer_preview_adapter(media, request)` — Custom adapter for Anonymizer Media model. None once the input file is RELEASED (the
  - `transcriber_preview_adapter(transcript, request)` — Custom adapter for Transcriber Transcript model.

### Application du corpus de manifestes

Le sens ENTRANT du corpus : `manifest_export` écrit les manifestes DEPUIS les registres, rien ne les appliquait DANS l'autre sens. Sur une installation neuve, les 16 manifestes de librairies restaient lettre morte. ⚠ Kind par kind, et le choix est de NATURE : `library` est une déclaration pure (aucune I/O) → appliquée à l'installation ; `model` NON, car le catalogue reflète le DISQUE et sa vérité est le balayage (déjà périodique) — l'appliquer créerait des lignes pour des poids absents. Dry-run par défaut

- **Domicile** : `wama/common/management/commands/apply_manifests.py` · **doc** : [docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md](../construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md)
- **Module** : Applique le CORPUS de manifestes aux registres — le sens ENTRANT, qui manquait.
- **API publique** (1) :
  - `class Command(BaseCommand)`

### Audit des licences

Vue dérivée : licences+auteurs des registres (modèles, services, librairies, jeux de données, médias), traversée par app. Un modèle SERVI relève des conditions d'usage de son service, une ligne par service (`external_sources.terms_url` ; la licence de ses poids n'y est qu'une information, 2026-11-15/16) ; les dépendances que le registre `Library` ne porte pas sont LUES dans l'environnement, exceptions seules, chacune avec la librairie qui la tire (`transitives`, sur `library_index.installed_distributions`, lecture que partage `check_dep_vulns`). Ne voit PAS le code vendorisé (`static/vendors/`, codeformer) — inventorié à la main dans LICENSING.md §3

- **Domicile** : `wama/common/services/license_audit.py` · **doc** : [docs/construction/exploitation/LICENSING.md](../construction/exploitation/LICENSING.md)
- **Module** : Audit des licences — VUE DÉRIVÉE sur les registres, jamais un registre de plus.
- **API publique** (12) :
  - `registry_noun(registry: str) -> str` — Le nom d'UN élément d'un registre : « modèle » pour `model`, « jeu de données » pour `dataset`
  - `normaliser_licence(brut) -> str` — Texte libre → identifiant canonique. `''` si rien d'exploitable.
  - `license_terms(expression) -> tuple[str, list]` — `(opérateur, [identifiants normalisés])` d'une expression SPDX à un niveau (2026-11-05).
  - `qualifier(licence: str) -> dict` — `{id, famille, rang, libelle, attribution}` — `rang` croît avec la contrainte.
  - `service_terms(source_key) -> tuple` — `(texte de licence, adresse)` des conditions d'usage du service `source_key` — `('', None)`
  - `served_under_terms(model) -> bool` — Un modèle SERVI par un service distant relève des conditions du service — même quand la
  - `model_licence(model) -> str` — Le texte de licence qui VAUT pour une ligne du catalogue : le sien ; sinon, pour un modèle
  - `inventaire(user=None) -> list` — Toutes les lignes des registres, chacune qualifiée. Aucune écriture.
  - `transitives(installed=None, registry_keys=None) -> dict` — Les distributions installées que le registre ne porte PAS — les dépendances des librairies
  - `par_app(lignes=None) -> list` — Pour chaque app : les licences TRAVERSÉES par ce qu'elle requiert, et la plus contraignante.
  - `briefing(lines=None, crossed=None) -> dict` — Les MESURES que citent la présentation « Licences et dépôt » (`wama.views.licensing`) et
  - `synthese(user=None) -> dict` — Photo complète : lignes, répartition, plus contraignante, et ce qu'il faut citer.

### Bac à sable d'apps (jumelles exécutables)

Jumelle <app>_NN coexistante pour comparaison Playwright + diff par témoins (route §10.3 marches S/S2) — registre sandbox_apps.json injecté au boot (INSTALLED_APPS/urls/gating/catalogue) ; create/drop symétriques + `substitute <label> <cible>` : remplace UN fichier copié par sa version GÉNÉRÉE (cibles = gabarits `codegen`), témoin `.temoin` préservé, re-mesure, auto-revert sur échec — verdicts journalisés au registre ; `revert <label> <cible>` ramène une cible au témoin à la demande. TROIS JUGES depuis le 03/09, chacun né d'un défaut qui RENDAIT (page 200) sans FONCTIONNER : ① cohérence de paquet par AST (tout `from .x import Y` intra-paquet, imports PARESSEUX compris, doit résoudre) ; ② couple views↔templates (substituer les templates seuls = boutons morts) ; ③ smoke « file HABITÉE » (témoin créé→page rendue→supprimé : une file vide ne rend AUCUNE card, donc ne teste rien du rendu de card). Le gate d'acceptation d'une jumelle reste sa BATTERIE UI auto-dérivée (11 scénarios `<label>.*` du registre nocturne) : describer_01 = 11/11. Depuis le 2026-10-20 : la chaîne en UNE commande (`substitute <label> a,b+c,…`, seconde passe des groupes revenus, puis leur union — `models` compris quand le modèle copié tient le nœud), et UN sous-processus de juge par substitution (`check`, page, file habitée) — un démarrage de Django coûte ≈ 60 s sous WSL. Une app NÉE D'UN MANIFESTE (`create --from-manifest`, sans source) : le registre retient ses facettes (`born_registry_facts` — modes, prompts, tool_api, studio) et sa fiche de catalogue, RELUES à chaque `substitute` réussi ; sa triade et son nœud du Studio viennent de SA déclaration (`inject_sandbox_registry(born=…)`, chemins écrits pour la clé et re-ciblés), son outil de création de la vue de dépôt de sa card (`tool_api._card_creator`, ex-`_born_creator`, 2026-11-01, ROUTE §11 #43) — l'outil de création de TOUTE app depuis le 2026-11-26, jumelles comprises (plus aucun outil de source re-ciblé)

- **Domicile** : `wama/common/sandbox.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Bac à sable d'apps — jumelles EXÉCUTABLES (route §10.3, marche S, actée Fabien 2026-08-18).
- **API publique** (26) :
  - `load_registry() -> list` — Liste des jumelles [{label, generated_from, created, created_by?}] — [] si registre
  - `twin_source(label: str) -> str` — App SOURCE d'une jumelle ('' si ce label n'en est pas une).
  - `declaring_app(app: str) -> str` — L'app dont la DÉCLARATION fait foi pour `app` : elle-même, ou sa SOURCE si c'est une
  - `retarget_callable(fn, label: str)` — Un geste de l'app SOURCE re-ciblé sur une jumelle : `fn` appelé avec `app_label=label` FIXÉ
  - `module_level_statements(body)` — Les instructions exécutées AU NIVEAU DU MODULE, blocs compris : un nom posé dans un
  - `exposed_names(tree) -> set` — Les noms qu'un module EXPOSE (arbre AST) : définis, affectés ou importés au niveau du
  - `resolves(dotted: str, root: Path=None) -> bool` — Le chemin pointé `wama.<…>` désigne-t-il un module, ou un nom DÉFINI au niveau d'un module,
  - `manifest_key(label: str) -> str` — La clé du manifeste d'où est NÉE une app de zéro : la base de son label —
  - `inject_sandbox_registry(registry: dict, *, runnable=None, born=None) -> None` — Entrées d'un registre INDEXÉ PAR APP pour les jumelles : la déclaration de la source,
  - `surface_pairs(src: str, dst: str) -> list` — `[(clé de la source, clé de la jumelle)]` — une par domaine de la source qui a son propre
  - `born_declaration(label: str, facet: str)` — Facette DÉCLARÉE d'une app créée DE ZÉRO (`app_sandbox create --from-manifest`), telle que
  - `save_registry(entries: list) -> None` — Réécrit le registre. ⚠ Jamais le VRAI pendant `manage.py test` (2026-11-02, vécu) : un test qui
  - `entry_contributors(entry: dict) -> list` — Les développeurs d'une entrée du registre, sans doublon, le créateur d'abord.
  - `app_contributors(label: str) -> list` — Les développeurs de l'app `label` — [] : app d'opérateur (ligne de commande) ou inconnue.
  - `record_contributor(label: str, username: str) -> bool` — `username` prend part à l'app `label` : il rejoint ses développeurs (le premier devient son
  - `sandbox_labels() -> list` — Labels des jumelles dont le PACKAGE existe réellement (garde anti-registre orphelin :
  - `is_test_module(rel_parts) -> bool` — Le fichier (chemin RELATIF au paquet, en parties) est-il un module de TEST ?
  - `is_copied_twin_test(module_name: str, labels=None) -> bool` — Le module de test `module_name` (`wama.<jumelle>.tests_x`) est-il un test COPIÉ d'une
  - `twins_with_copied_views() -> set` — Labels des jumelles dont les VUES sont une COPIE figée de l'app source (non régénérées).
  - `sandbox_installed_apps() -> list` — Entrées INSTALLED_APPS des jumelles (consommé par settings.py, une fois au démarrage).
  - `sandbox_urlpatterns()` — URLconfs des jumelles — préfixe = label (underscore assumé : `/converter_01/` — le
  - `inject_sandbox_access(default_app_access: dict, app_group: dict) -> None` — Gating DEV-ONLY des jumelles (contrat marche S §3) + groupe d'affichage dédié.
  - `inject_sandbox_catalog(app_catalog: dict) -> None` — Entrées APP_CATALOG des jumelles : CLONE de l'app source (mêmes conventions — la
  - `app_origin(spec) -> str` — L'origine d'une entrée d'`APP_CATALOG` (`ORIGIN_*`), '' pour une entrée du bac à sable qui
  - `non_sandbox_apps(app_catalog: dict) -> list` — Apps RÉELLES du catalogue (les jumelles sont exclues de la grille de conformité :
  - `born_apps(app_catalog: dict) -> list` — Apps du bac à sable NÉES D'UN MANIFESTE (sans source) — à la différence d'une jumelle, elles

### Backends PROPOSÉS par un rôle LLM (marche B2)

Le rôle `backend` (wama-dev-ai/run_backend.py) écrit le backend d'un modèle installé ; ce module le JUGE (forme : contrat, ENGINE, SUPPORTED_MODELS au niveau module, interdits cache HF / téléchargement ; résolution SIMULÉE par le vivier ; smoke CPU PAR CONTRAT, `SMOKES`) puis, sur « Valider » au model manager, l'ÉCRIT dans `wama/common/backends/` — contrôles REFAITS, jamais par-dessus un module écrit ou retouché à la main (un backend que la route a écrit se REMPLACE, `route_written`, 2026-12-02), rien de commité. Levée ciblée de la règle « l'agent n'écrit pas dans wama/ » (Fabien, 29/09). Smoke image : deux images DISTINCTES ; smoke parole (2026-10-02) : un extrait réel des corpus d'évaluation, calé sur la référence, texte + segments ordonnés + WER ≤ 75 % (garde-fou contre l'absurde, pas un critère de qualité) ; smoke restauration audio (2026-12-02) : fichier rendu, audible, de la durée de l'entrée, puis sous la COUPE du contrat (`restored_under_cut`), puis une minute par les fenêtres de la porte, mémoire du process bornée (`restored_long`, `bounded_memory`, 2026-12-16). L'essai tourne dans un dossier courant VIDE : un fichier qu'une librairie y dépose le fait échouer (`_in_an_empty_folder`, même jour — le code d'une librairie pip n'est pas lu par les noms appelés, seul le clone d'un moteur vendorisé l'est). Une erreur d'essai désigne la ligne du module proposé (`failure_text`), ou l'appel du backend d'où est née une erreur levée dans la librairie de calcul ; UNE proposition en attente par module, la plus récente (`pending`)

- **Domicile** : `wama/common/services/backend_proposals.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : BACKENDS PROPOSÉS par le rôle `backend` (marche B2) — contrôles, résolution simulée, smoke, puis le geste « Valider » qui ÉCRIT le module dans `wama/common/backends/`.
- **API publique** (38) :
  - `backends_dir() -> Path`
  - `outputs_dir() -> Path`
  - `contract_for_task(task: str) -> tuple` — (module, classe) du contrat qu'un backend écrit pour `task` doit implémenter.
  - `required_methods(contract: tuple) -> set` — Méthodes abstraites que le contrat laisse à implémenter — lues par AST, jamais importées
  - `contract_must_read(contract: tuple) -> dict` — `{méthode: (paramètres…)}` que le CONTRAT déclare impossibles à ignorer (`MUST_READ`, lu par
  - `model_id_of(model_key: str) -> str` — Identifiant que `SUPPORTED_MODELS` doit déclarer — la règle de `backend_for_model`,
  - `pip_engine_roots(engine: str) -> dict` — `{module d'import: dossier installé}` de la librairie PIP du moteur (route library, canal
  - `engine_code_roots(engine: str) -> list` — Les dossiers du CODE du moteur : son clone s'il est vendorisé, sinon les paquets installés
  - `supported_entry_errors(model_id: str, entry, code: str=None) -> list` — Erreurs de l'entrée `SUPPORTED_MODELS[model_id]` d'un modèle installé : `model_key` (s'il
  - `replacing_loaders(engine: str, entry: str, root=None) -> str` — Ce qu'un backend appelle À LA PLACE de `entry`, une fonction (ou une classe, par son
  - `import_name(name) -> bool` — `name` peut-il être un nom d'IMPORT (`paquet` ou `paquet.sous_module`) ? Un nom de
  - `check_source(code: str, *, engine: str, model_id: str, contract: tuple) -> dict` — Contrôles de FORME d'un module de backend proposé. `ok` = aucune erreur.
  - `identifier_given_to_component_paths(cls) -> str` — Le nom de l'argument de `load()` que la classe passe TEL QUEL à `component_paths`, ou ''.
  - `simulate_resolution(code: str, *, module: str, engine: str, model_id: str, task: str='') -> dict` — La résolution que l'inventaire fera APRÈS écriture : le vivier réel + cette entrée.
  - `smoke(code: str, *, module: str, model_key: str, contract: tuple, out_dir: Path, here_only: bool=False) -> dict` — Exécute le backend proposé SUR CPU, sans l'écrire dans le paquet — un essai par CONTRAT
  - `trial_environment(code: str, module: str, model_key: str, contract: tuple) -> str` — L'environnement AUTRE où doit tourner l'essai du backend proposé ('' : ici) — celui que la
  - `off_scale_progress(progress) -> list` — Les valeurs qu'un rappel de progression a reçues et qui ne sont PAS un pourcentage (0-100) —
  - `failure_text(error, module: str='', code: str='') -> str` — Ce qu'un essai qui LÈVE rend au rôle : l'erreur, et OÙ dans le module proposé — sa ligne
  - `smoke_speech_clip()` — `(SystemAsset de parole, chemin de sa référence | None)` de l'extrait du smoke, ou
  - `bounded_memory(budget_gb: float)` — Borne l'espace d'adresses du processus à ce qu'il tient + `budget_gb` le temps du bloc, puis
  - `restored_long(backend, clip_path, folder: Path, module: str='', code: str='') -> dict` — La restauration d'un extrait LONG (`SMOKE_RESTORE_LONG_SECONDS`) par le chemin de la porte
  - `restored_audio_verdict(output_path, asked_path, duration: float) -> dict` — Ce qu'on peut DIRE d'un son restauré sans juger sa qualité (le smoke ne juge jamais une
  - `duration_mismatch(seconds: float, duration: float) -> str` — Ce qu'il y a à dire d'une sortie qui ne dure pas ce que durait l'entrée — '' dans la
  - `trial_refusal(proposal: dict) -> str` — Pourquoi l'ESSAI de cette proposition interdit de la valider — '' quand il ne l'interdit pas.
  - `restored_under_cut(backend, extract, wanted, module: str='', code: str='') -> dict` — La restauration de `extract` sous la coupe de l'essai (`SMOKE_RESTORE_CUT`) : le verdict de
  - `smoke_score_clip(path, rate: int=22050) -> str` — Écrit la mélodie du smoke dans `path` (WAV) et rend ses NOMS de notes attendus (`CDEF…`).
  - `abc_note_names(abc: str) -> str` — Noms des notes d'un texte ABC, dans l'ordre et sans octave (`C4D4|c2` → `CDC`) — en-têtes,
  - `separated_verdict(stems, out_dir, duration: float) -> dict` — Ce qu'on peut DIRE de pistes séparées sans juger la séparation : un dictionnaire
  - `smoke_face_image()` — Le chemin d'un PORTRAIT de la médiathèque système (`SystemAsset`, type `avatar` — ceux de
  - `smoke_orientation_page()` — (page droite, page tournée de `SMOKE_ORIENTATION_TURN`) — des lignes de texte dessinées, la
  - `proposals_by_recency() -> list` — Chaque sortie `backend_*.json` LISIBLE, de la plus récente à la plus ancienne :
  - `pending(read=None) -> list` — Propositions de backend en attente : `outputs/backend_*.json` au statut PENDING — UNE par
  - `written_at(name: str) -> str` — L'horodatage qu'une sortie de rôle porte dans son nom (`…_2026-12-03_12-17.json`, ou suivi
  - `applied(model_key: str)` — La proposition de backend VALIDÉE la plus récente pour `model_key` (son contenu), ou None :
  - `route_written(module: str, read=None)` — La proposition VALIDÉE qui a écrit `wama/common/backends/<module>.py` (son nom de fichier),
  - `refusals(name: str) -> list` — Ce que « Valider » refuserait de ce backend proposé MAINTENANT — les contrôles qu'`apply`
  - `apply(name: str, user=None) -> dict` — ÉCRIT le backend validé dans `wama/common/backends/<module>.py` — contrôles REFAITS,
  - `reject(name: str, user=None) -> bool`

### Document de détections (type `detections` sur disque)

Les objets détectés d'un média, frame par frame (boîte, contour en polygones, piste) — le type de donnée commun `detections` écrit sur disque (2026-10-04, décision de Fabien : détection et floutage séparés dans l'anonymizer). Écrit par un process « Détection », relu par le floutage (`blur_utils.blur_detections` ; les formes segmentées toutes ensemble, `blur_shapes`, mêmes finitions qu'un rectangle ; réécriture image par image `rewrite_media`) et par l'aperçu (dessiné dans le navigateur, `WamaPreviewOverlay` — le dessin côté serveur est retiré, R253) ; interpolation des trous d'un objet à la lecture (`by_frame`, la forme suit la boîte déduite) — même objet par la piste OU par une position plausible, le réglage seul pour limite, le centre comblé en COURBE (2026-10-05, card #1026) ; et PROLONGÉ de quelques images avant sa première détection et après sa dernière (`max_extrapolation`, réglage séparé). Recouvrement, courbe et extrapolation sont les primitives communes de `wama_data/functions` (`box_iou`, `hermite_gap`, `extrapolate_speed_accel`), celles du cam_analyzer. Sans Django ni app : la Data et le Lab peuvent le lire. 2026-11-24 (`ROADMAP §17quater` B) : les ATTRIBUTS d'un objet — couleur majoritaire, taille, plan par la profondeur — rangés dans le document (`attrs`, `detection_attributes.qualify`), lus comme les libellés (`colors`, `sizes`, `planes`) et choisis sans redétecter (`without_attributes`). 2026-11-25 : les mêmes attributs DEMANDÉS par une description (« red car » → `detection_attributes.read_concept`) ; le routeur commun cherche la classe nue et garde l'attribut dans son plan, la sélection le suit (`within_request`, un objet non qualifié reste flouté) ; et la RELATION (« face of red person » : le centre de l'objet dans la boîte de l'autre, `box_centre_inside`, la règle du banc de rappel) et le RANG (« nearest » par la profondeur, « largest » par la part de l'image), par OBJET sur une vidéo, jamais sans preuve — `detection_attributes.read_request` ; l'OBJET d'une vidéo, sa piste ou sans piste la chaîne de ses maillons (`object_keys`) ; le RENDU d'une zone — flou, pixellisation, masque plein, inversion (`blur_utils.cover`). 2026-11-25 (`ROADMAP §17quater` étape 2a) : le SEUIL DE FLOUTAGE par classe (`confident`, `threshold_of`, porté du cam_analyzer, qui y délègue) ; la détection descend au PLANCHER commun (`DETECTION_FLOOR`, gardé `conf_floor`, l'union au plus haut de ses détecteurs) ; les objets trouvés comptés à leur meilleure confiance (`found_objects`, `found_confidences`, `found_above` : la bande et « Ce qu'on floute » ne comptent que ce qui sera flouté) ; les seuils servis au dessin (`threshold_payload`, jumeau navigateur `WamaPreviewOverlay.belowThreshold`). 2026-11-26 (étapes 2b et 2c) : le plancher RÉGLABLE (0,05 par défaut) et les seuils MESURÉS d'une classe (`MEASURED_CLASS_THRESHOLDS`, lus par `Param.key_defaults`) ; le SUIVI COMMUN après détection, sur l'union des détecteurs, sans rien retirer (`detection_tracking.track_document`, le traceur et le réglage du cam_analyzer, ses pièces d'association au monde Data, `kinematics.track_association`) ; le seuil jugé par OBJET (`with_object_conf` : la meilleure confiance de l'objet, la règle « même objet » de `found_objects`, `_object_chains`). 2026-11-28 (étape 4) : la sélection d'une PLAGE de profondeur (`within_depth_span`, un objet sans profondeur jamais écarté) — à la place du choix premier plan / arrière-plan (R255) ; en MÈTRES depuis le 2026-12-01 (décision de Fabien) : la distance d'un objet, par objet (`depth_meters`, les repères d'un réglage `interval` à piste logarithmique et bouts ouverts, `DEPTH_SPAN_M`), une qualification d'un modèle métrique exigée (`depth_metric`) — les positions de 0 à 100 du 28/11 sont retirées (R265) puis reviennent comme seconde UNITÉ, celle d'un modèle non métrique (`depth_unit`, `depth_positions`), la plage traduite par les objets au changement de modèle (`convert_depth_span`). 2026-12-03 : l'EXCEPTION d'une description (« sauf… ») — un pas `except` du plan, épargné sur PREUVE seulement (`_spared`, `color_sure`), combiné par les connecteurs du monde Data (`wama_data.core.conditions.but_not`). 2026-12-05 : la PLACE dans l'image — la ZONE de deux plages (`within_zone`, le centre d'un objet : `wama_data.functions.geometry.shapes.shape_centre`) et les rangs de place (`leftmost`… avec `nth`/`count`, `_chosen_by_place`), jugés sur l'IMAGE DE RÉFÉRENCE où la sélection est définie (`reference_frame`, le temps d'une plage `Param.on_image`) puis suivis ; 2026-12-06 : la zone se DÉCLARE (`Param.image_axis`, lue par `process_pipeline.declared_zone` / `item_zone`), se dessine sur le lecteur et la page d'édition (`WamaPreviewOverlay.drawZone`, hors d'elle estompé) et s'y trace d'un rectangle (`WamaParams.placeInterval`) ; 2026-12-07 : la profondeur en 3ᵉ axe déclaré (`"z"`), la BOÎTE des trois au-dessus des curseurs, les objets en points (`object_places`, `Param.places_from`, `WamaParams.placeBoxSvg`)

- **Domicile** : `wama/common/utils/detections.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Les DÉTECTIONS d'un média, sur disque — le type de donnée commun `detections` (`common/catalog/data_types.DataType.DETECTIONS` : objets détectés par frame — frame, bbox, classe, piste).
- **API publique** (65) :
  - `floor_of(doc: dict)` — Le plancher auquel le document a été détecté (`conf_floor`), ou None pour un document
  - `render_mode_choices()` — Les choix d'un champ de modèle qui garde un mode (Django les lit à la demande).
  - `new_document(*, media: str, width: int, height: int, fps: float=0.0, frame_count: int=1, engine: str='', models=(), classes=(), prompt: str='') -> dict` — Un document vide, prêt à recevoir ses frames (`add`).
  - `detection(*, box, label: str='', conf: float=1.0, track=None, polygons=None, scored: bool=True) -> dict` — Une détection au format du document : entiers pour les pixels, confiance arrondie. `scored=False` :
  - `text_span(*, start: int, end: int, label: str, conf: float=1.0, sources=()) -> dict` — Une détection dans un TEXTE (2026-10-28, ROADMAP §16.4bis) : le passage `[start, end[` en
  - `add(doc: dict, frame_index: int, detections) -> None` — Range les détections d'UNE frame (rien n'est écrit pour une frame vide). Deux appels
  - `merge(docs) -> dict` — L'UNION de documents du même média (2026-10-10) — un par détecteur d'un ensemble : leurs
  - `apply_corrections(doc: dict, corrections) -> dict` — Le document CORRIGÉ par l'humain (2026-10-10, chantier SURFACES) — une copie, l'original
  - `boxes_at(doc: dict, *, width: float=0, frame: int=0) -> list` — Les `(box, conf)` d'UNE frame, ramenées à la largeur `width` (0 = telles quelles) — pour
  - `support(items, *, iou: float=AGREEMENT_IOU) -> list` — L'ACCORD géométrique entre sorties (`WAMA_QUALITE` M2/M6, 2026-10-16) — les objets que
  - `write(path: str, doc: dict) -> str` — Écrit le document (frames ordonnées) ; rend le chemin.
  - `read(path: str) -> dict` — Lit un document ; lève `ValueError` si ce n'en est pas un.
  - `decimation_of(doc: dict) -> int` — Le PAS d'analyse du document : une image analysée sur N (1 : toutes) — ce que le
  - `count(doc: dict) -> int` — Le nombre de détections du document (toutes frames).
  - `common_label(label: str) -> str` — Le nom COMMUN d'un libellé de détection (`model_coverage.canonical_class`) : le nom de
  - `labels(doc: dict) -> list` — Les LIBELLÉS que porte le document, sous leur nom COMMUN (`common_label`), dans l'ordre où
  - `without_labels(doc: dict, skip) -> dict` — Le document SANS les détections dont le libellé est dans `skip` — une copie, l'original
  - `threshold_of(det: dict, threshold: float, floors: dict | None=None) -> float` — Le SEUIL de floutage qui juge `det` : celui de sa classe dans `floors`, sinon `threshold`.
  - `threshold_payload(threshold: float, floors: dict | None=None) -> dict` — Les seuils de floutage tels qu'un DESSIN du navigateur les lit (2026-11-25 : l'aperçu et la
  - `confident(doc: dict, threshold: float, floors: dict | None=None) -> dict` — Le document sans les détections sous le seuil de LEUR classe (`floors`, au nom commun),
  - `colors(doc: dict) -> list` — Les COULEURS majoritaires des objets qualifiés (2026-11-24, `ROADMAP §17quater` B).
  - `sizes(doc: dict) -> list` — Les TAILLES des objets qualifiés (petit, moyen, grand).
  - `planes(doc: dict) -> list` — Les PLANS des objets qualifiés (premier plan, arrière-plan).
  - `without_attributes(doc: dict, skip, *, sharp: bool=False) -> dict` — Le document SANS les détections dont un attribut vaut une valeur écartée — `skip` :
  - `depth_positions(doc: dict) -> list` — Les POSITIONS relatives des objets (entières, sans doublon) — les repères du curseur quand
  - `depth_unit(doc: dict) -> list` — L'UNITÉ dans laquelle la profondeur de ce document se borne — `['m']` (un modèle métrique),
  - `depth_shown(meters: float) -> float` — Une distance telle qu'elle est MONTRÉE et comparée : deux chiffres significatifs (0,534 →
  - `depth_meters(doc: dict) -> list` — Les DISTANCES des objets du document en mètres (2026-12-01, à la place des positions de 0 à
  - `within_depth_span(doc: dict, span, *, sharp: bool=False) -> dict` — Le document SANS les objets hors de la PLAGE de profondeur choisie — `span` : la valeur
  - `convert_depth_span(span, before: dict, after: dict, unit: str)` — La même plage dans l'autre UNITÉ, traduite PAR LES OBJETS (2026-12-01, décision (a) de
  - `position_of(doc: dict, det: dict)` — `(x, y)` du centre de `det`, en % de l'image du document — None sans géométrie ni taille.
  - `reference_frame(doc: dict, time=None)` — L'index de l'IMAGE DE RÉFÉRENCE d'une sélection par position : l'image analysée la plus proche de
  - `reference_positions(doc: dict, time=None, object_of: dict=None) -> dict` — `{clé d'objet: {'x', 'y', 'box', 'label'}}` — où est chaque objet sur l'image de référence
  - `object_places(doc: dict) -> list` — `[[x, y, z]]` — où est chaque OBJET du document (2026-12-07, la boîte des axes de l'image,
  - `zone_reference(*spans)` — Le temps (secondes) de l'image où la zone a été définie — `time`, porté par la valeur d'une plage
  - `within_zone(doc: dict, x_span=None, y_span=None, time=None) -> dict` — Le document réduit aux objets dont le CENTRE est dans la ZONE sur l'image de référence
  - `requested_targets(plan) -> tuple` — Ce qu'un plan du routeur (`detection_ensemble.route_concepts`) DEMANDE, par libellé
  - `described_owners(plan) -> list` — Les concepts des contenants DÉCRITS d'un plan (`of.described`), dans l'ordre et sans doublon — qu'ils
  - `described_owner_proof(doc: dict, plan=None) -> dict` — `{concept: (images où il PROUVE, images qui portent un objet demandé à son sujet)}` par contenant DÉCRIT
  - `described_owners_proving_nothing(doc: dict, plan=None) -> list` — Les contenants DÉCRITS d'une demande (`of.described`) qui ne prouvent rien, sur AUCUNE image
  - `described_owner_labels(plan) -> set` — Les libellés des contenants DÉCRITS d'un plan (`of.described`) qui ne sont eux-mêmes demandés nulle
  - `without_described(plan) -> list` — `plan` sans la marque `described` de ses contenants : la sélection d'avant la réponse du modèle à
  - `within_request(doc: dict, plan=None, *, sharp: bool=False) -> dict` — Le document SANS les objets que la DEMANDE écarte (2026-11-25, `ROADMAP §17quater` B) — le
  - `objects_by_label(doc: dict, *, window: int=None) -> dict` — {libellé: nombre d'OBJETS} — ce que la card dit avoir trouvé (2026-11-19, Fabien : « voir
  - `found_objects(doc: dict, *, window: int=None) -> list` — `[(libellé commun, meilleure confiance)]`, un par OBJET — ce que `objects_by_label` compte
  - `with_object_conf(doc: dict, *, window: int=None) -> dict` — Le document où chaque détection d'un OBJET vu plus d'une fois porte `object_conf`, la
  - `found_confidences(doc: dict, *, window: int=None) -> dict` — `{libellé: {cran: objets}}` — les objets trouvés rangés par cran de leur meilleure
  - `found_above(confidences: dict, threshold: float, floors: dict | None=None) -> dict` — `{libellé: objets}` de `found_confidences` à partir du seuil de floutage de chaque classe
  - `mask_to_polygons(mask, epsilon: float=1.0, min_area: float=4.0, offset=(0, 0)) -> list` — Contours d'un masque (H×W, 0-1 ou 0-255) en polygones entiers, simplifiés à `epsilon`
  - `result_mask_polygons(masks, index: int, box, orig_shape) -> list | None` — Le contour de l'objet `index` d'un résultat de SEGMENTATION ultralytics (`result.masks.data`),
  - `attach_polygons(stored, found, *, min_iou: float=0.5, box_key: str='box', label_key: str='label') -> list` — Accroche à des détections DÉJÀ rangées (`stored`, dicts — clés de boîte et de classe du document
  - `polygons_to_mask(polygons, shape) -> 'object'` — Le masque (uint8, 0/255) que dessinent des polygones sur une image de forme `shape`.
  - `box_of_polygons(polygons) -> list` — Le rectangle englobant de polygones (x1, y1, x2, y2).
  - `valid_box(box, shape, min_size: int=5)` — Le rectangle ramené dans l'image ; None s'il est vide ou plus petit que `min_size`.
  - `fit_polygons(polygons, from_box, to_box) -> list` — Des polygones posés dans `from_box`, portés dans `to_box` (déplacés, mis à l'échelle, en
  - `by_frame(doc: dict, *, interpolate: bool=False, max_gap: int=0, max_extrapolation: int=0, min_iou: float=0.2, sharp_from: dict=None) -> dict` — {indice de frame: [détections]} — détections RELEVÉES, plus, si `interpolate`, celles que
  - `taken_out_by_hand(doc: dict, corrected: dict) -> dict` — `{image: [détections]}` du détecteur que l'utilisateur a RETIRÉES (`apply_corrections`).
  - `painted_box(box, reach: float=0, enlargement: float=1.0) -> tuple` — Tout ce que la peinture d'une zone peut atteindre : sa boîte, agrandie, plus ses finitions
  - `left_out_over(frames: dict, seen: dict, by_hand: dict, *, plan=None, reach: float=0, enlargement: float=1.0, **fill) -> dict` — `frames` (`by_frame`, ce qui RESTE NET sous « Inverser »), plus ce qui en a été ÉCARTÉ et le touche — marqué
  - `sharp_objects(found, reach: float=0, enlargement: float=1.0) -> list` — Ce qui reste net sur une image inversée, et ce qui le RECOUVRE : `[(objet net, écartés par-dessus)]`. Chaque objet net est jugé contre chaque écarté (`left_out`) — des couches peintes l'une sur
  - `ranked_among(doc: dict, seen: dict, threshold: float, floors: dict, labels) -> dict` — Les objets parmi lesquels un RANG (« la plus proche ») se prouve sous « Inverser » : `seen` (au seuil), plus ceux
  - `object_keys(doc: dict, *, max_gap: int=None, min_iou: float=0.2) -> dict` — {id(détection): clé de son OBJET} — le même objet d'une image à l'autre : sa piste quand le
  - `object_chain(doc: dict, frame: int, box, *, max_gap: int=0, min_iou: float=0.2) -> list` — L'OBJET sur toute la séquence (2026-11-15, la page de correction d'une vidéo : « un clic
  - `max_gap_for(fps: float, wanted: int) -> int` — Le trou le plus long que l'on comble : le RÉGLAGE, tel quel.
  - `rewrite_media(source: str, frames: dict, apply, output_path: str, *, on_frame=None, progress=None, paint_empty: bool=False, kept=None, indexed: bool=False) ->…` — Réécrit le média `source` en peignant chaque frame avec SES détections :

### Environnements d'exécution — déclarés, mesurés, construits

Les environnements où un modèle PEUT s'exécuter (`executing_environments` : la référence d'abord, puis chaque environnement secondaire construit qui a un service) ; ce que chacun PORTE se mesure (`library_index.environment_has_module`, `environment_exports` — le `dir()` d'une librairie lu par le Python de l'environnement, `run_in_environment`, gardé par l'empreinte de son installation), et l'environnement d'un MODÈLE s'en dérive (`environment_runner.model_environments`). Un backend n'est grisé que si aucun environnement ne porte tous ses paquets (`library_index.missing_modules`, la réponse unique du contrat, de l'inventaire et de son porteur). L'ancienne déclaration `ISOLATION` sur la classe est retirée (2026-12-07, `REMOVAL_LEDGER`). Un environnement ne naît que d'une librairie validée par un administrateur : son coût est la VRAM, chaque processus étant un détenteur de plus. Socle multi-venv (2026-11-11) : les ENVIRONNEMENTS se déclarent une fois (`WAMA_ENVIRONMENTS` / `WAMA_SERVICE_ENVIRONMENTS` de `scripts/wama_services.sh`, lus par `service_supervision.declared_environments`) ; un service est lancé avec le Python de SON environnement par le même lanceur, surveillé par la même surveillance ; les patches se rejouent dans le venv de l'interpréteur. Disposition d'un venv MESURÉE (2026-12-06 : `environment_platform` / `environment_site_packages` / `process_environment`) ; la route des librairies ajoute un environnement (`add_environment`, venv dans `venvs/<nom>`) et le CONSTRUIT (`environment_builder.build_environment`, marqueur `BUILDING_MARKER` pendant la construction) ; le service de l'environnement l'EXÉCUTE (`environment_runner`, 2026-12-07)

- **Domicile** : `wama/common/utils/service_supervision.py` · **doc** : [docs/construction/exploitation/INFRA_WSL_VS_WINDOWS.md](../construction/exploitation/INFRA_WSL_VS_WINDOWS.md)
- **Module** : Ce qu'un processus Python dit à la surveillance des services (`scripts/worker_watchdog.sh`), et ce qu'il lit de leur état.
- **API publique** (27) :
  - `ask_for_service(service: str) -> None` — Le service est éteint et quelqu'un en a besoin : la surveillance le relancera.
  - `note_stopped_on_purpose(service: str) -> None` — Le service s'arrête parce qu'on le lui demande, pas parce qu'il est tombé.
  - `declared_services() -> list` — Les services que la surveillance connaît : la liste du script qui les lance, seule déclaration,
  - `declared_environments() -> dict` — Les ENVIRONNEMENTS d'exécution `{nom: dossier du venv}`, dans l'ordre déclaré — le premier est
  - `reference_environment() -> str` — L'environnement de référence : celui des workers, du serveur web et des services sans autre.
  - `service_environment(service: str) -> str` — L'environnement dans lequel la surveillance lance `service` : celui dont il est le service
  - `environment_services() -> dict` — `{clé du service: environnement}` des environnements SECONDAIRES qui ont un service : tous
  - `environment_service(environment: str) -> str` — La clé du service de `environment` ('' : il n'en a pas — la référence, un venv Windows, un
  - `environment_service_port(environment: str) -> int` — Le port du service de `environment` : le port de base plus son rang déclaré. ValueError
  - `environment_platform(environment: str) -> str` — `windows` pour un venv à la disposition Windows, `linux` sinon (le défaut d'un venv à
  - `environment_python(environment: str) -> Path` — Le Python d'un environnement déclaré (`<venv>/bin/python`, `<venv>/Scripts/python.exe` pour
  - `environment_built(environment: str) -> bool` — Le venv de l'environnement existe (son Python est là) et sa construction est achevée — un
  - `environment_site_packages(environment: str)` — Le dossier `site-packages` de l'environnement, où se lisent ses distributions installées
  - `process_environment() -> str` — L'environnement déclaré dans lequel tourne CE processus ('' s'il n'en est aucun).
  - `executing_environments() -> list` — Les environnements où un modèle peut S'EXÉCUTER, dans l'ordre où la dérivation les essaie
  - `run_in_environment(environment: str, code: str, args=(), timeout: int=900)` — Lance `code` (`python -c`) avec le Python de `environment`, comme la surveillance lance un
  - `environment_action_refusal(environment: str) -> str` — Pourquoi la route ne peut pas AGIR dans `environment` depuis ce processus — y lancer pip,
  - `add_environment(name: str, folder: str='') -> bool` — AJOUTE l'environnement `name` à `WAMA_ENVIRONMENTS` (son venv : `folder`, sinon
  - `services_at_start() -> list` — Ceux qui démarrent avec WAMA : la section des scripts `start_wama`, héritée de leur environnement.
  - `watchdog_state() -> str` — `running`, `paused` ou `absent`, d'après le signe de vie que la surveillance écrit à chaque passage.
  - `services_overview() -> dict` — L'état de chaque service, et de la surveillance qui exécute les ordres.
  - `declared_companions() -> list` — La passerelle et les serveurs MCP que la surveillance sait relancer : la liste du script.
  - `declared_workers() -> list` — Les processus Celery que la surveillance connaît : la liste du script qui les lance.
  - `needs_password(key: str, action: str) -> bool` — Le geste COUPE-t-il un travail en cours ? Alors l'administrateur redonne son mot de passe
  - `processes_overview() -> list` — Les workers (un par un, et tous d'un geste), la passerelle et les serveurs MCP, le serveur
  - `control_process(key: str, action: str) -> tuple` — Dépose l'ordre de relancer un worker, le serveur web ou WAMA entier → (accepté ?, message).
  - `control_service(service: str, action: str) -> tuple` — Dépose l'ordre `start`, `stop` ou `restart` → (accepté ?, message à montrer).

### Fichiers des composants DÉCLARÉS

Une CLÉ de catalogue → `{rôle: Path}` des composants de `composition.components`, dans la révision que désigne `refs/main` ; un manque LÈVE avec son rôle. La moitié « exécution » de l'anatomie déclarée (l'installation en est l'autre) : un backend généré l'appelle au lieu de réécrire la recherche de snapshot (`kokoro_onnx_backend` la codait à la main)

- **Domicile** : `wama/common/utils/model_components.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : Fichiers des COMPOSANTS DÉCLARÉS d'un modèle installé — la moitié « exécution » de l'anatomie.
- **API publique** (5) :
  - `class ComponentsUnavailable(RuntimeError)` — Le modèle n'est pas installé, ou un composant déclaré est absent du disque — DIT.
  - `snapshot_dir(model) -> Path | None` — Dossier du snapshot d'une ligne de catalogue installée (révision de `refs/main`, sinon la
  - `installed_snapshot(model_key: str) -> Path` — Snapshot sur disque d'un modèle du CATALOGUE, désigné par sa clé — pour un backend qui
  - `component_repos(model_key: str) -> dict` — `{rôle: (dépôt HF, cache_dir)}` des composants DÉPÔTS FRÈRES du modèle (`repo` déclaré).
  - `component_paths(model_key: str, *, with_backbone: bool=False) -> dict` — `{rôle: Path}` pour chaque composant DÉCLARÉ du modèle `model_key`.

### Fournisseurs d'exécution ONNX

`onnx_providers()` : CUDA, DirectML, CoreML puis CPU en repli ; `cpu_only` pour un smoke qui ne dispute pas la carte. Extrait d'`AIUpscaler` le 29/09 au moment où un second backend onnxruntime arrivait (texte→image) — le module porte aussi la conversion/inspection de poids ONNX, plomberie de la chaîne modèles

- **Domicile** : `wama/common/utils/onnx_utils.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : ONNX Conversion Utilities
- **API publique** (8) :
  - `preload_cuda_libraries() -> bool` — Précharge les bibliothèques CUDA / cuDNN des paquets pip `nvidia-*` (ceux de torch), hors
  - `onnx_providers(device_id: int=0, cpu_only: bool=False) -> list` — Fournisseurs d'exécution onnxruntime, par ordre de préférence — CPU toujours en repli.
  - `convert_yolo_to_onnx(model_path: str, output_path: Optional[str]=None, imgsz: int=640, half: bool=False, dynamic: bool=True, simplify: bool=True, opset: int=12…` — Convert a YOLO model (.pt) to ONNX format using ultralytics export.
  - `convert_pytorch_to_onnx(model: Any, output_path: str, input_shape: Tuple[int, ...], input_names: List[str]=None, output_names: List[str]=None, dynamic_axes: Di…` — Convert a generic PyTorch model to ONNX format.
  - `batch_convert_yolo_to_onnx(models_dir: str, output_dir: Optional[str]=None, recursive: bool=True, **kwargs) -> Dict[str, Tuple[bool, str]]` — Convert multiple YOLO models in a directory to ONNX format.
  - `verify_onnx_model(onnx_path: str) -> Tuple[bool, str, Optional[Dict]]` — Verify an ONNX model is valid and get its metadata.
  - `get_onnx_runtime_info() -> Dict[str, Any]` — Get information about available ONNX runtime and providers.
  - `convert_anonymizer_models_to_onnx(output_subdir: str='onnx', **kwargs) -> Dict[str, Tuple[bool, str]]` — Convert all Anonymizer YOLO models to ONNX format.

### Gabarits de génération d'app (marches S2 + B1)

Rend le code CONVENTIONNEL d'une app depuis son manifeste — une cible par fichier (apps/urls/models/params/tasks/views/templates), consommées par `app_sandbox substitute` et le write-back ; le hors-convention reste un TROU NOMMÉ (stubs 501, commentaires [manifest-gen]), jamais un manque silencieux. Depuis le 02/09 (marche B1 CLOSE), le corps des TÂCHES se COMPOSE aussi : `backends/__init__.ROUTES` de l'app (nature → callable au contrat commun) monte au manifeste (processing.backend_routes) et tasks_gen émet l'appel — import relatif au paquet, la jumelle a CONVERTI (SUCCESS mesuré). DEUX SAVEURS depuis le 03/09 (2ᵉ app routée, describer) : `RESULT` déclare ce que les backends produisent — 'file' (le backend écrit output_path) ou 'text' (il REND le texte, la tâche le persiste dans la colonne déclarée et publie l'aperçu partiel) ; `NATURE_FIELD` nomme la colonne de nature. ⚠ Un fichier substitué doit exposer TOUT ce que les fichiers COPIÉS lui importent : params_gen émet l'alias `<X> = <X>_JSON` (le models copié importe la graphie courte — ImportError au rendu de CHAQUE card sinon). PLUSIEURS PROCESS depuis le 05/10 (le Writer, patron composer, décision n°11) : le pipeline se lit par la CLÉ (`pipeline_decl` : corpus, sinon brouillons), `function_specs_gen` écrit FunctionSpec + register_app_pipeline (le process « Sortie » commun = output_spec), tasks_gen une glu par process (`process=`), models_gen une colonne par sortie et par port, views_gen `start_process`. PROCESS COMMUNS depuis le 30/10 (`pipeline_decl.COMMON_PROCESSES` : la Sortie, l'OCR des scans et des images) — une déclaration lue par les deux générateurs ; une glu dont la brique ne demande que des noms du manifeste est RENDUE (`renders`), plus laissée au rôle `codegen`

- **Domicile** : `wama/common/manifests/codegen/templates_gen.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Gabarit `templates/<app>/index.html` (marche A — v1, marche S2).
- **API publique** (2) :
  - `render_index(manifest: dict, element: tuple=None) -> tuple` — (source, raison) — templates/<app>/index.html conventionnel, jamais partiel.
  - `render_base(manifest: dict) -> tuple` — (fichiers, raison) — `templates/<app>/base.html`, la FINE couche d'app sur l'ossature

### Grille de conformité

Mesure les 8 facettes F1–F8 des apps par analyse du code réel

- **Domicile** : `wama/common/services/conformity_checker.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : Vérification AUTOMATISÉE de conformité des apps — confrontation au RÉEL.
- **API publique** (2) :
  - `class Criterion`
  - `run_checks(app_ids: list[str]) -> dict` — Exécute tous les critères sur chaque app. Retourne le rapport sérialisable.

### L'outil d'ajout de toute app, dérivé du dépôt de sa card

`add_to_<app>` de l'assistant, de l'API REST, du MCP et du nœud du Studio — DÉRIVÉ pour toute app qui déclare sa triade, réelle, jumelle ou née d'un manifeste (`tool_api._card_creator`, 2026-11-26, décision de Fabien : « s'appliquer automatiquement à toute nouvelle application ») : un argument par port de la card (`studio_node_ports`), `domain` quand l'app en a plusieurs, les réglages du schéma. Le corps (`_deposit_on_card`) choisit le domaine (nommé, sinon la nature du fichier), télécharge une adresse dans le mode du port (`source_ingest.port_mode`) — sauf celle que le port principal de la card garde (`_card_address`, 2026-12-15) : née comme sa source, téléchargée hors du tour —, résout le NOM d'un asset de la médiathèque sur un port fichier, juge les réglages au schéma du domaine (`_domain_settings`) et POSTE la vue de dépôt du domaine (`served_route(app, 'upload', prefix=…)`) ; les ports du résultat se posent ensuite par le geste de la card (`_RESULT_GESTURES`). La vue lit chaque port sous son id (`media_paths.received_work` / `received_port` / `posted_text`, avec repli sur ses noms historiques) ; un geste rejoué ne réécrit pas le volet de l'auteur (`user_settings.replayed_gesture`) et ne lance rien. Remplace dix créateurs écrits à la main, leurs quatre alias et les outils de jumelle re-ciblés (`REMOVAL_LEDGER R250`)

- **Domicile** : `wama/tool_api.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Tool API
- **API publique** (228) :
  - `tool_effect(effect: str, *, sub_agent: bool=True, reason: str='', approval=None, when=None)` — Marque l'EFFET d'un outil sur sa fonction. `sub_agent=False` retire une LECTURE de ce qu'un
  - `held_args(tool_name: str, args: dict, user=None) -> dict | None` — Les arguments à GARDER jusqu'à l'accord de l'utilisateur, None si CET appel n'en demande pas
  - `needs_approval(tool_name: str, args: dict=None, user=None) -> bool` — Cet outil attend-il l'accord de l'utilisateur ? Avec `args`, pour CET appel (`held_args`) ;
  - `takes_confirm(fn) -> bool` — L'outil prend-il `confirm` — la forme par laquelle il exécute un geste à confirmer, une fois
  - `effect_of(tool_name: str) -> dict | None` — L'effet déclaré d'un outil du registre, None s'il n'en déclare pas (ou n'existe pas).
  - `tool_schema(provider)` — Déclare le schéma des arguments d'un outil : `provider()` rend une liste de `Param` (ou de
  - `tool_param_schema(tool_name: str) -> list` — Le schéma (liste de dicts) des arguments que lit l'outil : celui qu'il déclare
  - `creator_domains(tool_name: str, app_id: str) -> list` — Les domaines que SERT l'outil d'ajout d'une app, dans l'ordre déclaré : TOUS ceux de l'app
  - `opens_to_sub_agents(marker) -> bool` — La marque d'un outil (`tool_effect`) l'ouvre-t-elle à un sous-agent ? Une LECTURE, sauf
  - `sub_agent_tools() -> frozenset` — Les outils qu'un sous-agent peut appeler — DÉRIVÉS des marques, jamais recopiés : les
  - `marker_annotations(marker) -> dict` — Les annotations MCP qu'une marque d'effet (`tool_effect`) publie — MCP tient un outil non
  - `tool_annotations(tool_name: str) -> dict` — Les annotations MCP d'un outil, tirées de sa marque — UNE déclaration, deux lecteurs : notre
  - `list_user_files(user, folder: str='temp') -> dict` — List the files of ONE folder of the user's file tree (any extension, sub-folders included),
  - `find_user_files(user, query: str, limit: int=20) -> dict` — Find the user's files BY NAME everywhere the File Manager shows them: the temporary folder,
  - `sam3_examples() -> dict` — Return recommended SAM3 text prompt examples.
  - `list_media_assets(user, asset_type: str='', q: str='', origin: str='', page: int=1) -> dict` — List the media-library assets the user can USE: their own, those shared with them (lab,
  - `manage_media_asset(user, action: str, asset_id: int, name: str='', description: str=None, tags: str=None, attributes: dict=None) -> dict` — Edit or delete one of the user's OWN media-library assets, as the media library page does —
  - `list_unused_files(user) -> dict` — List the user's UNUSED files — those that removed items left behind and that no item uses
  - `preview_freed_files(user, app: str, pk: int=None, batch_id: int=None, whole_queue: bool=False, scope: str='') -> dict` — Say which of the user's files removing an item, a batch or a whole queue would FREE — the files
  - `manage_unused_files(user, action: str, ids: list=None, paths: list=None) -> dict` — Delete, keep or renew some of the user's unused files, as the media library and the deletion
  - `list_prompt_keywords(user, domain: str='', manage: bool=False) -> dict` — List the prompt keywords by category — those of the palette the apps' prompt fields offer
  - `manage_prompt_keyword(user, action: str, keyword_id: int=0, text: str='', category: str='style', domain: str='', scope: str='') -> dict` — Add a prompt keyword (private to the user), copy one another account shares, share or delete
  - `search_media_banks(user, query: str='', asset_type: str='', provider: str='', page: int=1) -> dict` — Search the external media banks (Wikimedia, Openverse, Pexels, Freesound…) of the media library.
  - `import_from_media_bank(user, provider: str, provider_id: str, title: str='', asset_type: str='', download_url: str='', license: str='', author: str='', tags: s…` — Import one result of search_media_banks into the user's media library, as the page's
  - `fold_side_panels(user, folded: bool=True) -> dict` — Fold or unfold the two side panels of the page (file explorer on the left, panel on the
  - `use_hand_mode(user, on: bool=True) -> dict` — Turn the HAND mode on or off — driving a 3D scene with the hands, through the webcam ("active
  - `open_page(user, page: str, domain: str='', tab: str='', item: int=0, view: str='') -> dict` — Take the user to a WAMA page — an application ("emmène-moi sur l'Anonymizer", "ouvre la
  - `get_page_bricks(user, page: str) -> dict` — Describe the BRICKS of a WAMA page: the panels it shows (what each does, and its keyboard
  - `set_brick_keys(user, brick: str, action: str='', keys: list=None) -> dict` — Give keyboard keys to an action of a UI brick, for this user only — what a click on a key
  - `set_overlay_layers(user, layers: dict=None, family: str=None) -> dict` — Show or hide LAYERS of the overlays — what is drawn over an image or a video to look at it
  - `reset_page_layout(user, page: str) -> dict` — Put the layout of a page back to its default, for this user — what "Par défaut" does in the
  - `list_page_layouts(user) -> dict` — List what the "Agencements" page of "Mon atelier" shows this user: the pages whose layout
  - `reset_all_page_layouts(user) -> dict` — Put EVERY page this user has arranged back to its default layout — "Tout rétablir" on the
  - `propose_page_layout(user, page: str) -> dict` — Propose the layout (agencement) this user gave a page as the page's DEFAULT for everyone —
  - `share_page_layout(user, page: str, scope: str='private') -> dict` — Share the layout (agencement) this user gave a page — « Partager » on the "Agencements" page
  - `adopt_page_layout(user, layout: int) -> dict` — Give this user's page the layout (agencement) `layout` — one shared with the user, a
  - `remove_page_brick(user, page: str, brick: str) -> dict` — Remove a UI brick (a panel) from a page, for this user only — what the cross in a panel's
  - `add_page_brick(user, page: str, brick: str) -> dict` — Put a UI brick (a panel) on a page, for this user only — what dropping it from the brick
  - `arrange_page_brick(user, page: str, gesture: str, brick: str, target: str='', side: str='', index: int=None, zone: str='', width: float=0, rows: int=0) -> dict` — Rearrange a page of this user by ONE gesture on one brick, as its title, its border or its menu
  - `set_brick_opacity(user, opacity: int=None) -> dict` — Set how visible the frame and the background of the bricks are on every page of this user while the
  - `get_media_asset_url(user, asset_id: int) -> dict` — Get the file URL of a specific media library asset.
  - `fetch_url_to_my_files(user, url: str) -> dict` — Put the file or page at an http(s) ADDRESS into the user's Temp folder, without creating any
  - `inspect_user_file(user, file_path: str) -> dict` — Ask WAMA what it can do with one of the user's files: which app PORT can take it
  - `manage_user_file(user, action: str, path: str='', new_name: str='', destination: str='', even_if_used: bool=False) -> dict` — Rename, move or delete one of the user's files or folders, create a folder, or empty a folder,
  - `look_at_image(user, file_path: str, question: str='') -> dict` — Look at ONE of the user's images: SHOWN to you if you can see pictures, described otherwise.
  - `pictures_shown(attached: list | None)` — Le temps d'un appel d'outil, une image regardée est JOINTE à `attached` au lieu d'être décrite par
  - `add_to_media_library(user, file_path: str, asset_type: str, name: str='', description: str='') -> dict` — Register one of the user's files as a media-library asset with an EXPLICIT role.
  - `search_web(user, query: str, max_results: int=5) -> dict` — Search the public web (no API key) and return result links with snippets.
  - `read_web_page(user, url: str, max_chars: int=8000) -> dict` — Fetch ONE public web page and return its readable text (SSRF-guarded, size-capped).
  - `search_publications(user, query: str, max_results: int=10, sources=None, year_from: int=None, year_to: int=None) -> dict` — Search the SCHOLARLY literature directly in the publication databases WAMA connects to (the
  - `translate_text(user, text, source_lang='fr', target_lang='en', glossary=None)` — Traduit un texte par le traducteur commun (TranslatorService : le modèle que le tirage de la
  - `list_studio_pipelines(user) -> dict` — List the user's saved studio pipelines (méta-app graphs), most recent first — and the
  - `run_studio_pipeline(user, pipeline_id: int=None, pipeline_name: str=None) -> dict` — Run a SAVED studio pipeline, by id or exact name. Validates the graph
  - `get_studio_run_status(user, run_id: int=None) -> dict` — Return the status of a studio run (or the last 5 runs if run_id is omitted).
  - `list_studio_nodes(user, query: str='') -> dict` — The NODES the user can put in a studio pipeline — entry and output cards, apps, catalogue
  - `check_studio_pipeline(user, graph: dict=None) -> dict` — Check a studio pipeline you COMPOSE, without saving or running it — the draft to show the user
  - `get_studio_pipeline(user, pipeline_id: int=0, declared_key: str='') -> dict` — The GRAPH of a studio pipeline — a saved one (pipeline_id, `list_studio_pipelines`) or one an
  - `save_studio_pipeline(user, name: str, graph: dict=None, confirm: bool=False) -> dict` — SAVE a pipeline you composed in the user's studio, under `name` (a pipeline of the same name
  - `delete_studio_pipeline(user, pipeline_id: int, confirm: bool=False) -> dict` — DELETE one of the user's saved studio pipelines (not undoable; a pipeline shared with them is
  - `list_ai_models(user, app: str=None, task: str=None, modality: str=None, downloaded_only: bool=False, include_proposed: bool=False, limit: int=50, query: str=No…` — List the AI model CATALOGUE (read-only — trou #18 ROUTE §11, lecture utile à l'assistant).
  - `get_ai_model(user, model_key: str) -> dict` — Full catalogue record of ONE model (read-only). `model_key` = '<app>:<id>'
  - `list_installations(user, kind: str='model', limit: int=20, install_id: int=None) -> dict` — The DATED history of model (or library) installations and uninstallations, most recent first:
  - `measure_model(user, model_key: str, dry_run: bool=False) -> dict` — MEASURE a model inside WAMA: make it ENTER the evaluations already in place for its task — one
  - `search_models(user, query: str, limit: int=20, max_results: int=5) -> dict` — SEARCH Hugging Face AND the Ollama library for models matching `query` and record them as
  - `prospect_models(user) -> dict` — PROSPECT for new models and record them as PROPOSALS — same verb as the page's
  - `get_install_options(user, model_key: str) -> dict` — INSTALL CHOICES of a proposal — same verb as the options the page shows before « Installer »
  - `install_model(user, model_key: str, force: bool=False, variant_ref: str='', variant_file: str='') -> dict` — INSTALL a model that is already PROPOSED (prospection candidate) or already in the
  - `plan_library_integration(user, dist: str) -> dict` — PLAN for integrating a Python library (pip distribution) — read-only, executes nothing.
  - `install_library(user, key: str, simulate: bool=False, environment: str='', reinstall: bool=False) -> dict` — INSTALL a Python library of the WAMA library registry into the environment (venv) it declares
  - `uninstall_library(user, key: str, environment: str='') -> dict` — UNINSTALL a library of the WAMA registry from an environment (the reference one by default) —
  - `settle_library_update(user, key: str, environment: str='') -> dict` — SEARCH THE CONSTRAINTS of a library UPDATE that would move installed packages — the "Chercher
  - `get_library_action(user, key: str) -> dict` — Where the last install / simulation / uninstall of the library `key` stands: `state`
  - `get_model_formats(user, model_key: str='') -> dict` — The WEIGHT FORMATS of the installed models — the model manager's format routes. Without
  - `convert_model_format(user, model_key: str, target_format: str='safetensors', backup: bool=True, delete_source: bool=False) -> dict` — CONVERT the weights of an installed model to another format — the « Convertir » button of the
  - `get_memory_state(user, view: str='summary', idle_threshold_s: int=300, min_size_mb: float=10, label: str='') -> dict` — Read the memory of the machine and of the graphics card, as the model manager page shows it:
  - `get_disk_space(user, required_gb: float=0) -> dict` — Free space on the disk that holds the AI models — and, with `required_gb`, whether a download
  - `get_model_catalog_state(user, view: str='stats', limit: int=20) -> dict` — Read the state of the model catalogue: 'stats' (counts), 'sync_logs' (last synchronisations
  - `get_backup_state(user, view: str='status', format_type: str='', model_type: str='') -> dict` — Read the remote backup space: 'status' (reachable, path, count), 'list' (backed-up models —
  - `get_model_evaluation_progress(user, kind: str='assess') -> dict` — Progress of a model evaluation started by assess_proposed_models ('assess') or
  - `list_model_proposals(user, kind: str='') -> dict` — The PROPOSALS waiting for an administrator's decision (model manager, « Propositions »):
  - `list_model_choices(user, task: str='', model_type: str='', modality: str='', source: str='', app: str='', domain: str='', mode: str='', cloud: bool=False) -> d…` — The models an app's model selector offers, read from the catalogue — the same list as the
  - `get_converter_presets(user) -> dict` — The converter's quality presets ('web', 'balanced', 'max') and what each one sets for an
  - `get_anonymizer_classes(user) -> dict` — The objects the anonymizer can be asked to blur, grouped, each `[value, French name]` — what the
  - `get_slider_effect(user, source: str, position: int, carriers: dict=None) -> dict` — What a quick↔quality slider that WRITES settings sets at `position` (0-100) — the settings it
  - `get_image_resolutions(user, model: str='') -> dict` — The image sizes the imager offers: with `model`, the resolutions recommended for that model
  - `free_memory(user, action: str, model_key: str='', confirm: bool=False) -> dict` — Free memory as the model manager's buttons do: 'unload' one resident model (`model_key`),
  - `free_gpu_for_item(user, app: str, item_id: int, confirm: bool=False) -> dict` — Agree that the WHOLE graphics card be freed so one of the user's items waiting for resources
  - `control_memory_cleaner(user, action: str, check_interval_s: int=0, idle_threshold_s: int=0, ram_warning_percent: float=0, ram_critical_percent: float=0) -> dict` — Start, stop or configure the automatic memory cleaner of the model manager page, which unloads
  - `control_service(user, service: str, action: str, confirm: bool=False) -> dict` — Start, stop or restart one of WAMA's background services (voice, vectors, privacy, TensorFlow),
  - `control_model_watcher(user, action: str) -> dict` — Start or stop the watcher of the models folder, which updates the catalogue when weights
  - `start_backup(user, target: str, model_key: str='', overwrite: bool=False, confirm: bool=False) -> dict` — Back up to the remote backup space, as the model manager's buttons do: 'database' (a dump of
  - `sync_model_catalog(user, clean: bool=False, delete_missing: bool=True) -> dict` — Synchronise the model catalogue with the disk and the apps' declarations — the page's
  - `assess_proposed_models(user, confirm: bool=False) -> dict` — Evaluate the CONFIDENCE of the proposed models with a local LLM jury — the page's « Évaluer la
  - `sync_model_benchmarks(user) -> dict` — Measure the PERFORMANCE of the catalogue's models from third-party benchmarks (Artificial
  - `reject_proposed_model(user, model_key: str, confirm: bool=False) -> dict` — Reject a proposed model (prospection candidate): its catalogue row is deleted, nothing was
  - `uninstall_model(user, model_key: str, withdraw: bool=True, include_shared: bool=False, confirm: bool=False) -> dict` — UNINSTALL an installed model — the model manager's « Désinstaller »: its weights are removed
  - `plan_model_integration(user, model: str='', route_id: int=None) -> dict` — PLAN for integrating an AI model — read-only, executes nothing.
  - `model_route(row, *, engine, loader, unserved, engine_packages, libraries, waiting, engine_library=None, library_due=None, environment='', anatomy_due=False) ->…` — La route de `row`, étape par étape : `[{key, label, done, detail}]`, `done` vrai, faux, ou
  - `follow_model_route(user, model_key: str, stop: bool=False) -> dict` — LEAD a model to the point where it serves in an app: WAMA then runs every machine step of its
  - `plan_app_integration(user, target: str) -> dict` — PLAN for integrating a GitHub project as a WAMA app (UI + models + libraries).
  - `install_app_requirements(user, app: str) -> dict` — INSTALL what an app REQUIRES and nothing in WAMA serves yet: its libraries, and for each NEED of the
  - `memory_recall(user, query: str, k: int=5, include_rag: bool=True, include_memory: bool=True, niveaux: list=None) -> dict` — Cherche dans la mémoire et les documents de l'utilisateur (`WAMA_MEMORY.md`).
  - `search_docs(user, query: str, k: int=5) -> dict` — Search WAMA's OWN documentation — how an app is used, what a setting means, and (for
  - `read_doc(user, doc: str, section: str='') -> dict` — Read one of WAMA's documents: its outline, or one section with its sub-sections.
  - `charger_competence(user, domaine: str, question: str='') -> dict` — Load a specialised competence (role skill) and the matching laboratory context.
  - `ask_claude_code(user, task: str, write: bool=False, timeout: int=300, model: str='') -> dict` — Delegate a DEVELOPMENT task to Claude Code, running on the owner's subscription.
  - `list_my_items(user, app: str='', limite: int=25, statut: str='all', q: str='') -> dict` — List what the user has produced across ALL apps — one vocabulary instead of ten.
  - `get_item_detail(user, app: str, pk: int, version: int=0) -> dict` — Everything known about ONE item, in the canonical schema — exactly what the user sees in
  - `get_item_preview(user, app: str, pk: int, side: str='input', variant: str='', look: bool=False, question: str='', version: int=0) -> dict` — Look at what an item actually holds — the SAME faces the user sees on the card, in the
  - `place_outputs_in_folder(user, folder: str, enabled: bool=True) -> dict` — Turn on (or off) the COPY of results beside the input files of a connected folder: every card
  - `get_item_result(user, app: str, pk: int, output_format: str='') -> dict` — Read the RESULT of a finished item — the extracted text of an OCR, a transcript, a
  - `get_item_marks(user, app: str, pk: int, track: str='', start: float=None, end: float=None, within_track: str='', within_mark: int=None, limit: int=MARKS_LIMIT,…` — Read the time marks an item carries on its timeline — the speaker turns, sentences and words
  - `edit_item_marks(user, app: str, pk: int, track: str, gesture: str, mark: int=None, at: float=None, count: int=None, values: dict=None, start: float=None, end:…` — Make one gesture on a track of an item's input media file — mask a segment (the item's
  - `get_item_history(user, app: str, pk: int, limit: int=50, offset: int=0) -> dict` — The HISTORY of an item: the gestures made on it, most recent first — on the tracks of its
  - `undo_item_gestures(user, app: str, pk: int, redo: bool=False, track: str='', count: int=1, every: bool=False, confirm: bool=False, to_gesture: int=0) -> dict` — UNDO the last gesture made on an item — or REDO the last one undone (`redo`). Without `track`,
  - `set_card_active(user, app: str, pk=0, active: bool=True, ids: list=None, only: bool=False) -> dict` — Turn an item OFF (or back ON) in what CONTAINS it, without removing it. An item of a batch
  - `list_item_versions(user, app: str, pk: int) -> dict` — List the VERSIONS of an item: the results the user chose to keep. An item has none until
  - `compare_item_versions(user, app: str, pk: int, first: int, second: int=0) -> dict` — COMPARE two kept versions of an item, or one with its present result: the settings, models,
  - `keep_item_version(user, app: str, pk: int) -> dict` — KEEP the item's present result as a version — its files, texts, intermediate outputs, settings
  - `set_item_versions(user, app: str, pk: int, on: bool) -> dict` — TURN ON or OFF the versions of an item. On: its kept versions show in the side panel and its
  - `keep_batch_versions(user, app: str, batch_id: int) -> dict` — KEEP a version of the present result of EVERY finished item of a batch — `keep_item_version`,
  - `restore_item_version(user, app: str, pk: int, number: int, keep_present: bool=True) -> dict` — TAKE BACK a kept version of an item: its result, settings and prompt become the item's again and
  - `delete_item_version(user, app: str, pk: int, number: int, confirm: bool=False) -> dict` — DELETE one kept version of an item (not undoable): its content goes, the item and its present
  - `get_file_marks(user, file_path: str, track: str='', start: float=None, end: float=None, within_track: str='', within_mark: int=None, limit: int=MARKS_LIMIT, of…` — Read the marks WAMA detects by itself in one of the user's media files, as segments on the
  - `delete_item(user, app: str, pk: int) -> dict` — Delete ONE of the user's items from an app queue.
  - `duplicate_item(user, app: str, pk: int) -> dict` — Duplicate ONE of the user's items, so it can be re-run with different settings.
  - `stop_item(user, app: str, pk: int) -> dict` — Stop ONE of the user's items that is waiting or running — the stop button of its card.
  - `update_item_settings(user, app: str, pk: int, settings: dict=None) -> dict` — Change the settings of ONE of the user's items — the settings button of its card.
  - `list_setting_tracks(user, app: str, pk: int) -> dict` — List the settings of one of the user's items that can VARY IN TIME (keyframes), with their
  - `set_setting_track(user, app: str, pk: int, name: str, keys=None) -> dict` — Make a setting of one of the user's items VARY IN TIME: its keyframes replace the previous
  - `start_process_on_items(user, app: str, process: str, item_ids=None) -> dict` — Run a step of the ORIGIN card from a SELECTION of the cards derived from it — the right-click
  - `list_text_proposals(user, app: str, pk: int) -> dict` — List the changes PROPOSED on the text of one of the user's items (a transcription, a document
  - `decide_text_proposals(user, app: str, pk: int, accept=None, reject=None) -> dict` — Accept or reject proposed changes on the text of one of the user's items — only those the user
  - `request_text_changes(user, app: str, pk: int, instruction: str) -> dict` — Ask for changes on the text of one of the user's items: « shorten it », « write the section on the
  - `launch_batch(user, app: str, batch_id: int, passes: int=1, keep_versions: bool=True, order: str='') -> dict` — Start (or restart) every item of one of the user's batches — the ▶ button of the batch card.
  - `set_batch_order(user, app: str, batch_id: int, mode: str) -> dict` — Switch the order of a RUNNING batch — the button of the batch card's order line. Takes effect
  - `start_process_on_batch(user, app: str, batch_id: int, process: str, upstreams: str='', confirm: bool=False) -> dict` — Run ONE step on every item of one of the user's batches — the ▶ of a step in the band of the
  - `update_batch_settings(user, app: str, batch_id: int, settings: dict=None, promote_from: int=None, realign: bool=False, scope: str='', replace_own: list=None) -…` — Set the settings of a whole batch — ONE of three gestures:
  - `duplicate_batch(user, app: str, batch_id: int) -> dict` — Duplicate one of the user's batches with all its items, to run it again with other
  - `delete_batch(user, app: str, batch_id: int, confirm: bool=False) -> dict` — Delete one of the user's batches AND all its items. Destructive and not undoable: say how
  - `reorder_batch_items(user, app: str, batch_id: int, item_ids: list=None) -> dict` — Put the items of one of the user's batches in a new order — the drag and drop inside a batch
  - `reorder_my_queue(user, app: str, batch_ids: list=None) -> dict` — Put the entries of the user's queue of an app in a new order — the drag and drop between
  - `move_item_to_batch(user, app: str, pk: int, batch_id: int) -> dict` — Move ONE of the user's items into another of their batches of the same app — dropping a card
  - `remove_item_from_batch(user, app: str, pk: int) -> dict` — Take ONE of the user's items out of its batch: it becomes an entry of its own in the queue
  - `merge_items_into_batch(user, app: str, item_ids: list=None) -> dict` — Gather several of the user's items of one app into ONE new batch, in the order given — the
  - `set_item_result_file(user, app: str, port: str='reference_result', pk: int=0, batch_id: int=0, path: str='', remove: bool=False) -> dict` — Put a file on a RESULT port of one of the user's items — the card menu's « Résultat de
  - `batch_progress(user, family: str, batch_id) -> dict | None` — Où en est UN LOT de `user` lancé depuis l'assistant — le bloc de lot de l'échange
  - `get_batch_state(user, app: str, batch_id: int) -> dict` — State of a batch: its overall status, the counts (success, running, pending, failure) and
  - `get_batch_result(user, app: str, batch_id: int) -> dict` — The results of a whole batch: its state and the address of the ZIP of its outputs — the
  - `list_app_access(user) -> dict` — Sandbox apps and who may use them: the ones you open to developers (creator or
  - `request_app_access(user, app: str, reason: str='') -> dict` — Ask to use and test a sandbox app you did not create (developers only). Its creator and the
  - `grant_app_access(user, app: str, username: str) -> dict` — Open a sandbox app to a developer so they can use and test it — for its creator or an
  - `revoke_app_access(user, grant_id: int) -> dict` — Withdraw a developer's access to a sandbox app — for its creator or an administrator.
  - `list_directory_accounts(user, unit: str) -> dict` — List the people of a unit of the institution's directory (a laboratory, a department, a team
  - `preregister_accounts(user, unit: str='', usernames: list=None, confirm: bool=False) -> dict` — Prepare the WAMA accounts of people who have none, from the institution's directory: every
  - `set_account_managed_units(user, username: str, units: list=None) -> dict` — Set the units (laboratory, team…) a WAMA account is MANAGER of: it then answers, for each unit
  - `activate_accounts(user, usernames: list, confirm: bool=False) -> dict` — Activate inactive WAMA accounts (preregistered, pending, disabled or returning) so that their holders can
  - `list_usage_limits(user) -> dict` — Read the limits that apply to the user's account: how long cards and temporary files are kept,
  - `set_usage_limit(user, key: str, value: int=None, subject_type: str='me', subject: str='', confirm: bool=False) -> dict` — Set a limit: the user's own choice, or, for an administrator, the rule imposed on everyone, a
  - `get_account_details(user, username: str) -> dict` — Read the record of one WAMA account, as the right panel of the accounts page shows it: its
  - `get_my_directory_data(user) -> dict` — Tell which data of the institution's directory WAMA keeps on your own profile (main unit,
  - `set_my_directory_data(user, add: list=None, remove: list=None) -> dict` — Add to your own profile, or remove from it, data of the institution's directory. A removed
  - `request_role(user, role: str, reason: str='') -> dict` — Ask for a business role, which opens the applications of that trade. The administrators are
  - `list_pending_decisions(user) -> dict` — EVERYTHING that waits for the user's decision, whatever its domain — proposed manifests and
  - `get_supervision_state(user) -> dict` — The STATE OF AFFAIRS of WAMA's processes for the user — what failed recently and WHY, what is
  - `decide_pending(user, kind: str, item_id: str, accept: bool, confirm: bool=False) -> dict` — VALIDATE or REFUSE one item of list_pending_decisions — the user's decision, never yours: call
  - `list_role_requests(user) -> dict` — List the requests for a business role: your own with their state, and for an administrator
  - `clear_my_queue(user, app: str, confirm: bool=False) -> dict` — Empty the user's WHOLE queue for one app — every item, at once.
  - `add_item_to_media_library(user, app: str, pk: int, asset_type: str='', name: str='', output_format: str='') -> dict` — Keep the RESULT of one of the user's items in their media library, so it can be reused as
  - `add_file_to_rag(user, path: str, level: str='', org_unit: str='', project: str='') -> dict` — Add one of the user's FILES to their RAG, so `memory_recall` (and the lab context of every
  - `set_rag_document_level(user, source_id: str, level: str, org_unit: str='', project: str='') -> dict` — Change the level of one document already in the user's RAG — private ('user'), shared with
  - `remove_from_rag(user, source_ids: list) -> dict` — Take one or more documents out of the user's RAG — their fragments and their shares — as the
  - `add_url_to_rag(user, url: str, level: str='', org_unit: str='', project: str='') -> dict` — Add the text of one public WEB PAGE to the user's RAG, given its address — for instance the
  - `add_text_to_rag(user, text: str, title: str='', level: str='', org_unit: str='', project: str='') -> dict` — Add a TEXT the user gives (a note, a glossary, a paragraph they pasted) to their RAG — the same
  - `add_item_to_rag(user, app: str, pk: int, level: str='', org_unit: str='', project: str='') -> dict` — Add the TEXT of one of the user's items (a transcription, an OCR, a description…) to their
  - `list_registries(user) -> dict` — List what WAMA knows how to NAME: its registries (apps, models, backends, functions,
  - `list_styles(user) -> dict` — List the styles (a period, an art movement, a technique) the user can give to a prompt: pass a
  - `save_my_style(user, name: str, text: str, replace: bool=False) -> dict` — Write a new style in the user's account, private to them: it then appears in the « Style » menu of
  - `list_datasets(user, query: str='', key: str='') -> dict` — List the datasets WAMA knows (experiments, training and evaluation sets), with the licence that
  - `list_languages(user, query: str='', code: str='') -> dict` — List the languages WAMA serves: for each, the models that declare it (by task), the app settings
  - `save_my_dataset(user, manifest: str, confirm: bool=False) -> dict` — Add one of the user's datasets to WAMA's dataset registry, or update it: a `dataset` manifest that
  - `manage_registry_entry(user, registry: str, entry: str, action: str, scope: str='', pk: int=0) -> dict` — Share, remove or make system one entry of a registry that accounts write to (`list_registries`
  - `get_my_access(user) -> dict` — What the current user is allowed to do: account tier, business roles, and which apps they
  - `get_my_page_errors(user, page: str='', minutes: int=0, limit: int=20) -> dict` — The errors the user's BROWSER saw on WAMA pages — a script that failed, an image, a video or
  - `list_my_memories(user, kind: str='', limite: int=25) -> dict` — List what WAMA remembers for this user — facts, events and procedures it has kept.
  - `list_my_discussions(user, limit: int=25) -> dict` — List the user's discussions with you — in the browser and in private messages (Discord), never a
  - `set_my_assistant_model(user, model_key: str) -> dict` — Change the model YOU (the assistant) think with for this user — when the user NAMES the model
  - `manage_my_discussion(user, action: str, discussion_id: int=0, title: str='') -> dict` — Start, open, rename or delete one of the user's discussions with you, where they are talking to
  - `read_discussion(user, discussion_id: int, limit: int=40) -> dict` — Read a discussion with you that the user can see — one of theirs, or one someone shared with
  - `list_my_binders(user) -> dict` — List the user's binders (« classeurs »): what they file cards, batches and other elements in,
  - `list_binder_kinds(user) -> dict` — The kinds a binder can have, and what the user can attach to each: one of their projects, one of the
  - `read_binder(user, binder_id: int) -> dict` — What one of the user's binders, or one they received, contains, grouped by family (an app's cards and batches, datasets,
  - `manage_my_binder(user, action: str, binder_id: int=0, name: str='', parent_id: int=0, tone: str='', kind: str='', subject: str='', consent: bool=False) -> dict` — Create, rename, recolour, move, give a kind to or delete one of the user's binders. Deleting a binder
  - `file_in_binder(user, binder_id: int, family: str, ids: list, nature: str='element', remove: bool=False, consent: bool=False) -> dict` — File elements in one of the user's binders, or take them out. Nothing is moved, copied or deleted: only
  - `filter_by_binder(user, binder_id: int=0, app: str='', show_all: bool=False) -> dict` — Show only what a binder contains (its sub-binders included) in the user's queues. It narrows the
  - `get_my_calendar(user, start: str='', end: str='', with_instance: bool=False, limit: int=100) -> dict` — Read the user's calendar ("Mon calendrier"): what they ran, what is planned or scheduled,
  - `schedule_items(user, tool: str, item_ids=None, when: str='', at: str='', domain: str='') -> dict` — Schedule the launch of one or more of the user's cards, as the card menu's "Schedule…" does:
  - `reschedule_action(user, schedule_id: int, when: str='', at: str='') -> dict` — Move one of the user's scheduled launches to another placement or date, as the card's
  - `cancel_scheduled_action(user, schedule_id: int) -> dict` — Cancel one of the user's scheduled launches; the card stays in its queue, waiting.
  - `list_my_notifications(user, unread_only: bool=False, limit: int=20) -> dict` — List the user's notifications in WAMA (the bell): finished or failed tasks, access
  - `list_my_shares(user) -> dict` — What the user shared and what was shared with them ("Mes partages"): for each entry its
  - `share_item(user, app: str, pk: int, scope: str='', person: str='', mode: str='read', batch: bool=False, copy_connected: bool=False, consent: bool=False, remove…` — SHARE one of the user's items, or a whole batch, as « Partager… » in its menu does: with a
  - `list_my_rag(user, level: str='', query: str='', limit: int=50) -> dict` — List the documents the user has entrusted to the RAG ("Mon RAG"): each source, at which
  - `read_rag_document(user, document_id: int) -> dict` — Read the whole text of ONE document of the RAG — one of the user's ("Mon RAG") or one shared
  - `read_document_text(user, file_path: str) -> dict` — Read the text of one of the user's documents (txt, md, csv, pdf, docx, html), as a document
  - `get_my_profile(user) -> dict` — Read the user's profile ("Profil"): identity, preferences (language, interface mode,
  - `list_my_connections(user, query: str='', state: str='') -> dict` — List the services the user has linked to WAMA, and those they could link ("Mes connexions"): API
  - `remember_fact(user, content: str, kind: str='semantic', subject: str='') -> dict` — Save something the user wants WAMA to remember — a fact, a correction, a preference, the
  - `job_progress(user, family: str, pk) -> dict | None` — Où en est UN élément de `user` lancé depuis l'assistant — la barre de progression de
  - `creator_derivable(label: str) -> bool` — `label` (app du bac à sable installée) a-t-il un outil de création dérivé ? — la règle de
  - `tool_role(tool_name)` — Rôle d'un outil dans la triade : 'add' | 'start' | 'status', sinon None.
  - `app_id_for_tool(tool_name)` — app_id gardé correspondant à un outil, ou None si l'outil est transverse.
  - `tool_family(tool_name)` — La FAMILLE d'un outil : la clé d'adapter de détail (`DetailRegistry`) des éléments qu'il
  - `items_of_step(tool_name, args, result) -> list` — Les éléments qu'un appel d'outil a CRÉÉS ou LANCÉS, en `(famille, id)` — lus au CONTRAT
  - `created_surface(tool_name, result) -> str | None` — La SURFACE de l'élément qu'un outil d'ajout a créé — celle que la création rend (`surface`,
  - `batch_of_step(tool_name, result)` — Le LOT qu'un appel d'outil a lancé, en `(surface, id du lot)`, sinon None — le ▶ d'une card
  - `tool_descriptions()` — Descriptions de TOUS les outils du registre, dérivées à la volée.
  - `tool_input_schema(tool_name: str) -> dict` — Schéma JSON (`type: object`) des arguments d'un outil du registre — DÉRIVÉ, jamais écrit.
  - `input_schema_for(fn, index=None) -> dict` — Schéma JSON des arguments d'une FONCTION d'outil : signature, complétée par le schéma
  - `decode_structured_args(fn, args: dict) -> dict` — Les arguments d'un outil dont la signature annonce un OBJET ou une LISTE (`dict`/`list`, le
  - `primary_arg_name(tool_name: str)` — Nom du 1er paramètre « utile » d'un outil (celui qui suit `user`), ou None.
  - `arrival_arguments(tool_name: str) -> frozenset` — Les arguments d'un outil d'AJOUT (`add_to_<app>`) qui prennent PLUSIEURS fichiers arrivés
  - `tool_arg_names(tool_name: str) -> set` — Les arguments NOMMÉS d'un outil (hors `user`, `*args`, `**params`) — dérivés de la signature.
  - `sanitize_tool_args(tool_name: str, args: dict)` — Prépare les arguments d'un appel d'outil : coercition par le SCHÉMA de l'app puis
  - `quality_intent_args(user, tool_name: str, args: dict) -> dict` — Le curseur Rapide ↔ Qualité de l'ASSISTANT entre dans l'appel d'un outil `add_to_<app>`
  - `relay_quality_intent(user, tool_name: str, result: dict, args: dict=None) -> dict` — Le résultat d'un outil `add_to_<app>` DIT le niveau du curseur de l'élément créé
  - `relay_next_step(tool_name: str, result: dict, args: dict=None) -> dict` — Dit au modèle, DANS LE RÉSULTAT, qu'un ajout n'a lancé AUCUN traitement — et qu'un lot a des
  - `execute_tool(tool_name: str, args: dict, user, *, model_call: bool=False) -> dict` — Dispatch a tool call from the agentic loop.
  - `action_routes() -> dict` — `{route key: view}` of every action route — a path with an `api/` segment — outside the API's
  - `triad_coverage() -> dict` — `{app: [the tools of its triad that are missing]}` for every app of the catalogue — the
  - `route_coverage() -> dict` — What the assistant's API covers of WAMA's action routes, PAGE by page (a page = the
  - `build_tools_list(names=None) -> str` — Génère la liste des outils (nom + args + description) pour le prompt de l'assistant.

### Les pages d'un PDF en images

Une image par page, rendue à la résolution demandée dans un dossier FOURNI par l'appelant (son `work_dir`, qui le supprime quoi qu'il advienne) ; PyMuPDF, `pdf2image` en repli, la rotation de la page appliquée. Née le 2026-11-06 de deux copies privées, dans les moteurs d'OCR GLM-OCR et olmOCR (portés), quand la lecture de partition (copisteria, qui appelait poppler, absent de l'hôte) en demandait une troisième. Le 2026-11-10 (décision de Fabien), l'INVERSE : `pages_to_pdf`, des pages (images, PDF) en UN PDF — une image à 150 ppp (la règle du converter pour une image → PDF), un JPEG posé tel quel, l'EXIF appliqué — lue par le fichier fichier unique d'un lot de pages (`export_formats.combine_lot`), le dépôt « un seul document » du Reader, et `ocr_base.upright_document` (les pages d'un PDF redressées et mises d'aplomb comme une photo, avant tout moteur — le contrat OCR l'applique à chaque `run`, jumelles générées comprises). Le 2026-11-19 (demande de Fabien), une VIDÉO JOUABLE dans une page (`embed_videos`) : le fichier embarqué à sa place, en annotation Screen + action Rendition (le multimédia normalisé du PDF), jouée à l'affichage de la page et au clic, l'image de la page restant dessous — lue par l'export PDF des présentations (`html_render.render_page_to_pdf`), qui y pose toute `<video>` qu'une étape contient, sans une ligne par vidéo. Le 2026-12-06, les seules pages demandées (`pages`, l'échantillon du type des pages) et le compte des pages (`pdf_page_count`, sorti du Reader)

- **Domicile** : `wama/common/utils/pdf_pages.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : Les PAGES d'un PDF en images — une par page, écrites dans un dossier FOURNI par l'appelant ; et l'inverse, des pages (images, PDF) en UN PDF (`pages_to_pdf`, 2026-11-10) ; et une VIDÉO jouable posée dans une page (`embed_videos`, 2026-11-19 : l'export de la présentation).
- **API publique** (4) :
  - `pdf_page_count(pdf_path: str) -> int` — Le nombre de pages de `pdf_path`, 0 s'il ne s'ouvre pas — PyMuPDF, `pdf2image` en repli
  - `pdf_page_images(pdf_path: str, dest_dir: str, dpi: int=200, prefix: str='page', pages=None) -> list` — Les chemins des images (`<prefix>_0000.png`…, une par page, dans l'ordre) de `pdf_path`,
  - `pages_to_pdf(paths, output_path: str, dpi: int=PAGE_DPI) -> str` — UN PDF fait de `paths`, dans l'ordre (2026-11-10, décision de Fabien : « fusionner tous
  - `embed_videos(pdf_path: str, videos) -> int` — Embarque chaque vidéo de `videos` dans `pdf_path` (réécrit en place) et rend leur nombre.

### Manifestes

Extraction/validation/projection des 7 kinds vers les registres. Le corpus versionné suit le registre À CHAUD par UNE porte (`corpus.follow` : installation, validation d'une proposition, désinstallation — 2026-10-12), que le runner de tests coupe ; un modèle suivi entraîne, en tâche de fond, les manifestes d'app qui le citent ou doivent le citer (`corpus.follow_apps`, 2026-11-02). Les DEUX sens sont gardés contre la perte (`manifests/losses.py`, 2026-11-08) : un export qui retirerait un fait du fichier actuel, ou une application qui le retirerait des registres, est refusé sans acceptation explicite (`--accept-losses`)

- **Domicile** : `wama/common/manifests/ingest.py` · **doc** : [docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md](../construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md)
- **Module** : Moteur d'INGEST — validate → (sandbox) store → verify → promote → un-ingest.
- **API publique** (10) :
  - `validate(manifest: dict) -> list[str]` — Erreurs d'enveloppe + erreurs de body (déléguées au kind) + références pendantes.
  - `resolve_requires(manifest: dict) -> tuple[list[dict], list[str]]` — Résout les références `requires` de l'ENVELOPPE (SPEC §7.3) — kind-agnostique.
  - `class KeyTaken(ValueError)` — La clé désigne déjà le manifeste d'un AUTRE (un autre compte, ou le système) : un compte ne
  - `ingest(manifest: dict, *, user=None, promote_to: Optional[str]=None, strict: bool=True)` — Crée ou met à jour la ligne `Manifest` (idempotent sur kind+key).
  - `promote(obj, *, by=None)` — Passe un manifeste AU SYSTÈME : plus de propriétaire, portée publique, demande close.
  - `extract(kind: str, key: str) -> Optional[dict]` — Produit le manifeste d'un objet EXISTANT en lisant les registres courants (round-trip).
  - `write_back(manifest: dict, *, apply: bool=False, accept_losses: bool=False)` — Projette (write-back) le manifeste vers l'état committé — geste EXPLICITE, jamais automatique
  - `verify(manifest: dict) -> list[dict]` — Retourne la liste des écarts entre le manifeste fourni et l'état courant des registres.
  - `un_ingest(kind: str, key: str) -> bool`
  - `diff_dicts(a: Any, b: Any, path: str='') -> list[dict]` — Écarts a(=manifeste) vs b(=courant). Ordre des listes ignoré pour les listes de scalaires.

### Passe-plat des déclarations de modèle

Lire la déclaration d'un modèle SANS importer l'app qui la porte : applique la convention `<paquet de l'app>/utils/model_config.py::<APP>_MODELS` (le paquet que déclare l'app, dans tous les mondes — `wama_lab.face_analyzer` depuis le 2026-11-08), ne connaît aucune app, et surtout ne touche AUCUNE BASE. ⚠ Le catalogue `AIModel` porte la même information, mais le lire ajouterait une dépendance ORM à chaque backend — or c'est justement l'absence de Django qui les rend déplaçables. On lirait la bonne donnée en détruisant la propriété cherchée

- **Domicile** : `wama/common/utils/model_declarations.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Lire la DÉCLARATION d'un modèle sans importer l'app qui la porte.
- **API publique** (3) :
  - `declarations(source: str) -> dict` — TOUTES les déclarations de modèle de l'app `source` (`{model_id: dict}`), `{}` si l'app
  - `declaration(source: str, model_id: str) -> Optional[dict]` — Déclaration de `model_id` telle que l'app `source` la porte, ou None.
  - `declaration_for(value: str, default_source: str='') -> Optional[dict]` — Déclaration du modèle désigné par une CLÉ de catalogue — ou par un identifiant nu, lu dans

### Pipeline étendu porté par la card

Ce qu'une card AJOUTE au pipeline déclaré de son app — nœuds, réglages, liens, au format du body du kind `pipeline` — sur une table commune adressée comme `ProcessRun` (`PipelineExtension`), avec sa PROVENANCE (`source` `{type, ref}`, jamais une désignation d'un pipeline du Studio). Recomposé au pipeline déclaré DU MOMENT par `AppPipeline.extended` (ses deux règles, le méta-process `pipeline`) : `pipeline_of(item)` le rend, lu une fois par card (une requête pour une page), le squelette le joue (`strict` : un ajout devenu invalide fait échouer le lancement en le disant). Suit la duplication, part avec la card, balayé orphelin (`process_runs.forget_orphans`) ; promu dans un lot sous `@pipeline`

- **Domicile** : `wama/common/services/card_pipelines.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Le pipeline que la CARD porte — ce qu'elle AJOUTE au pipeline déclaré de son app. `WAMA_APP_GENERATION_ROUTE §10.6` 3.2bis, marche 2 (forme validée par Fabien le 2026-11-10).
- **API publique** (12) :
  - `preload(items) -> None` — Lit en UNE requête l'ajout de chaque card de `items` et le retient sur l'instance — la page
  - `release(item) -> None` — Oublie ce qui a été lu sur l'instance (`process_pipeline.release`).
  - `added(item) -> dict | None` — L'ajout de la card (`{nodes, links}` au format du body du kind `pipeline`), ou None. Lu une
  - `composed(declared, body) -> dict` — Le graphe CANVAS du pipeline de la card : celui du pipeline déclaré, plus l'ajout.
  - `resolver_for(item)` — Ce que la card peut RÉFÉRENCER comme nœud `pipeline` : la règle du Studio pour le compte qui
  - `card_pipeline(item, declared, *, strict: bool=False)` — Le pipeline de la card : `declared` étendu de ce qu'elle ajoute, ou `declared` lui-même.
  - `added_body(declared, graph: dict) -> dict` — Ce qu'un graphe CANVAS ajoute au pipeline `declared` : ses nœuds non déclarés et les liens
  - `set_added(item, graph: dict | None, *, source: dict | None=None)` — La card PORTE désormais le pipeline `graph` (forme canvas du Studio, celle de
  - `check_body(item, body: dict | None) -> None` — Lève `ValueError` (nommé) si l'ajout `body` ne se compose pas au pipeline de cette card —
  - `set_added_body(item, body: dict | None, *, source: dict | None=None)` — Comme `set_added`, depuis l'AJOUT lui-même (la charge utile d'une promotion, une copie).
  - `copy(source_item, target_item) -> bool` — La copie d'une card (`duplicate_instance`) porte le même pipeline que sa source. Rend True
  - `forget(item) -> int` — La card disparaît : son ajout aussi. Rend le nombre de lignes retirées.

### Process « fonction » ajouté à une card (glu commune)

La glu commune d'un process que la card ajoute (`with_added_glues`), sur le patron d'`output_process` : la fonction PURE du catalogue jouée par la porte de l'exécuteur du Studio (`run_pure_function`, remontée ici), un méta-process par ses membres ; ses entrées TYPÉES lues dans ce que ses amonts ont rangé, sa sortie rangée dans le FICHIER DE TRAVAIL de la card (un par card, dossier temporaire du propriétaire) — la donnée TRANSITE, jamais dans la base de WAMA ; la ligne garde l'adresse et l'empreinte du contenu. Le FORMAT est celui du monde inscrit (`register_work_store` : le `.wdat` transitoire du monde Data, `wama_data/work_file.py`)

- **Domicile** : `wama/common/services/function_process.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §11.8 ⑩](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : Le process FONCTION qu'une card ajoute à son pipeline — commun à tous les mondes.
- **API publique** (12) :
  - `register_work_store(store) -> None` — Le monde qui RANGE une donnée typée s'inscrit (idempotent : le dernier inscrit gagne). Le
  - `work_store()` — Le rangement inscrit, ou None (aucun monde ne range de donnée typée dans ce processus).
  - `compute_place(spec)` — Le contexte sous lequel une fonction du catalogue CALCULE : une place CPU du gouverneur quand elle
  - `run_pure_function(spec, frames_by_port: dict, params: dict)` — `spec.fn(premier port, <autres ports par mot-clé>, **params)` — le contrat que
  - `base_of(function, inputs: dict)` — La table d'ENTRÉE d'une fonction qui garde la clé (catégorie déclarée dans
  - `work_file(item, extension: str) -> str` — L'emplacement (relatif à `MEDIA_ROOT`) du fichier de travail de CETTE card : un par card,
  - `is_pure(pipeline, spec) -> bool` — Le process ajouté a-t-il une glu ici ? Une fonction PURE du catalogue, ou un méta-process
  - `with_added_glues(pipeline, processes) -> dict` — Les glus de l'app, plus celle de chaque process que la card AJOUTE et qui a une glu ici
  - `upstream_frames(pipeline, spec, item, store) -> list` — Les données TYPÉES que les amonts LUS du process (`read_upstreams`) ont rangées dans le
  - `frames_by_port(function, frames, taken=()) -> dict` — `{port: cadre(s)}` — chaque cadre va au premier port d'entrée dont le type l'ACCEPTE
  - `function_step(pipeline, key: str)` — La GLU commune du process ajouté `key` de `pipeline`, au contrat du squelette.
  - `release_work_file(item) -> bool` — La card est RETIRÉE : son fichier de travail est libéré et annoncé (`released_files`), jamais

### Process « Meilleure version » d'une card

L'étape COMMUNE de fusion des VARIATIONS d'une card (2026-12-21, marche 7 palier 4 ; décisions de Fabien du 09/12 « combinaison et fusion ne font qu'UN » et du 21/12 « un mécanisme unifié qui tire les fonctions adaptées »), sur le patron d'`ocr_process` : `fusion_step(keep)` (la glu) prend les membres (`batch_plan.fusion_members`), lit leur résultat par ce que l'app déclare déjà (son évaluation pour un texte horodaté, le port de sortie de l'amont de la fusion pour un document typé — `process_runs.typed_output`), tire la sous-fonction du TYPE DE DONNÉE dans un registre que le monde qui sait fusionner remplit (`register_fusion` ; un texte horodaté : le vote de `wama_data/functions/fusion/versions`, accord MOT À MOT, niveaux de `divergence.SEUILS`, nuance `exact` ; des détections : l'UNION de `detection_ensemble`, inscrite par le substrat), fait des alternatives des propositions (source `variation`) et range l'analyse ; l'app ne dit que ce qu'elle GARDE (`keep`). Adoptée par le Transcriber et l'Anonymizer. L'analyse d'un texte nourrit les pistes COMMUNES « Accord des versions » (`agreement_tracks` : passages et mots, colorés par leur niveau sur l'échelle de sévérité). ⏳ la refusion des parties (`composes_derived`) sous la même étape — WAMA_QUALITE §10.12.1

- **Domicile** : `wama/common/services/fusion_process.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md §10.12.1](../construction/ia/WAMA_QUALITE.md)
- **Module** : Le process « MEILLEURE VERSION » d'une card — l'étape COMMUNE de fusion de ses variations.
- **API publique** (9) :
  - `register_fusion(kind: str, method: str, fn) -> None` — Le monde qui sait fusionner des résultats de type `kind` inscrit sa sous-fonction (idempotent :
  - `fusion_methods(kind: str) -> dict` — `{méthode: fonction}` inscrites pour `kind`, dans l'ordre d'inscription.
  - `fusion_method(kind: str, method: str='')` — La sous-fonction de `kind` : `method` si elle est nommée, sinon la première inscrite. Lève, en le
  - `fusion_analysis(item) -> dict` — L'ANALYSE de la dernière fusion réussie de la card — le fichier JSON de la ligne de son process
  - `agreement_passages(item) -> list` — Les PASSAGES de l'analyse, chacun avec ses mots — la source de la piste « Accord des versions ».
  - `agreement_tracks(key: str='agreement') -> tuple` — Les deux PISTES « Accord des versions » d'une card qui fusionne ses variations (décision de
  - `proposals_of(passages: list, names: dict) -> list` — Les ALTERNATIVES d'une analyse de texte devenues propositions : là où la meilleure version
  - `fused_label(fused: dict, members: int, set_aside: int) -> str` — Le libellé de la ligne : les versions fusionnées et, pour un texte, ses passages par niveau
  - `fusion_step(keep, *, kind: str=DataType.SEGMENTS, method: str='')` — La GLU du process de fusion, au contrat du squelette (`glu(item, ctx) -> dict`).

### Process « OCR des scans et des images » d'une card

Le process OPTIONNEL d'une app qui réécrit un document en gardant sa forme (2026-10-29, le Translator ; le domaine document de l'Anonymizer ensuite), sur le patron d'`output_process` : `ocr_step` (la glu) tire un moteur qui rend la place du texte (`positioned_ocr_keys`, `supports_text_positions`), lit les pages sans couche texte et, depuis le 30/10, les images bitmap des pages natives (`document_text.read_figure_text` : étiquettes lues par leurs MOTS, le dessin pris pour du texte écarté) et range leurs lignes sur la card ; `read_ocr_file` les rend au process suivant (`ocr=` de la couche texte). Son interrupteur se PROPOSE d'après l'entrée (`Param.default_from`, `needs_ocr`) — ROADMAP §10.B

- **Domicile** : `wama/common/services/ocr_process.py` · **doc** : [docs/construction/suivi/ROADMAP.md §10.B](../construction/suivi/ROADMAP.md)
- **Module** : Le process « OCR des scans et des images » d'une card — commun aux apps qui réécrivent un document en gardant sa forme (2026-10-29, décision de Fabien : « une étape optionnelle, son interrupteur s'adapte à l'entrée »). Le Translator d'abord ; le domaine document de l'Anonymizer ensuite.
- **API publique** (4) :
  - `positioned_ocr_keys() -> list` — Les clés de catalogue des modèles d'OCR dont le MOTEUR rend la place du texte
  - `positioned_ocr_backend(item, ctx)` — `(clé, moteur)` de l'OCR qui rend la place du texte pour `item` : TIRÉ parmi les modèles
  - `ocr_step(source_field: str, output_field: str)` — La GLU du process OCR, au contrat du squelette (`glu(item, ctx) -> dict`).
  - `read_ocr_file(item, field: str)` — Les lignes rangées par le process OCR (`{page: page du contrat}`), à passer à la couche

### Process « Préparation de la consigne » d'une card

Le process COMMUN AMONT d'une app dont un champ est une consigne déclarée (`PROMPT_TARGETS`, 2026-12-21, décision de Fabien ; l'Imager d'abord) : le HARNAIS de prompt appliqué à l'entrée (renommé le 2026-12-22 : la consigne est l'entrée, ce process son traitement). `instruction_step` (la glu, sans argument) passe chaque consigne de la card par la pipeline commune (`process_prompt_for`) pour le modèle de génération du LANCEMENT (`ctx.setting_model` du select que la cible nomme) — langue DÉTECTÉE, traduite par le traducteur du select de la card (`translator_param`, tiré seulement si une traduction est due, nommé à la route et à la ligne), enrichie, références jointes selon la déclaration. Ce qui part au modèle est gardé (`prompt_trace[<champ>]['sent']`) et montré sur la face du process (`instruction_result`, chaque étape appliquée) ; la génération le lit (`prompt_for_model`), et ne retraite que s'il n'est pas gardé pour son modèle — WAMA_LLM §2bis

- **Domicile** : `wama/common/services/instruction_process.py` · **doc** : [docs/construction/ia/WAMA_LLM.md §2bis](../construction/ia/WAMA_LLM.md)
- **Module** : Le process « Préparation de la consigne » d'une card — commun aux apps dont un champ est une CONSIGNE déclarée (`app_metadata.PROMPT_TARGETS`) : ce que l'utilisateur a tapé devient ce que le modèle de génération reçoit (2026-12-21, décision de Fabien : « un process Consigne, parfaitement aligné sur l'existant, parfaitement schéma-driven, sans rien réinventer » ; l'Imager d'abord). Renommé le 2026-12-22 (Fabien : « ça mélange l'entrée Prompt/consigne et le harnais qui s'y applique ») : la CONSIGNE est l'entrée de la card ; ce process est le HARNAIS de prompt qui s'y applique — toute la pipelin…
- **API publique** (10) :
  - `style_param(**overrides) -> dict` — Surcouche STANDARD du réglage « Style » d'une card (`derive_from_model`, le patron de
  - `instruction_eta(item)` — L'ETA du process (`ProcessSpec.eta`) : une clé par app, la taille d'un élément.
  - `instruction_watched(app: str) -> tuple` — Ce que la Consigne surveille HORS schéma : les champs-consigne déclarés de l'app, leur enrichi
  - `instruction_spec(app: str, *, depends_on=(), share: int=1, **spec)` — Le `ProcessSpec` de la Consigne de `app` (le patron d'`output_spec`) : il surveille les
  - `process_instruction(item, ctx, app: str=None, console=None) -> dict` — `({champ: entrée « sent »}, [traducteurs employés])` : chaque consigne déclarée de l'élément,
  - `keep_sent(item, sent: dict) -> None` — Garde ce qui est parti au modèle dans `prompt_trace[<champ>]['sent']` — par une mise à jour
  - `sent_entry(item, field: str)` — L'entrée « sent » gardée pour `field`, ou None.
  - `prompt_for_model(app: str, item, field: str, model_key: str, *, console=None, **kwargs)` — Ce que la GÉNÉRATION envoie au modèle `model_key` pour `field` : la consigne que le process
  - `instruction_step()` — La GLU du process « Consigne », au contrat du squelette (`glu(item, ctx) -> dict`).
  - `instruction_result(item)` — Le résultat LISIBLE de la Consigne (`ProcessSpec.result`, en markdown) : pour chaque consigne

### Process « Sortie » d'une card

Le second temps de toute app qui rend un fichier, en process À PART : `output_spec` (le `ProcessSpec`, qui surveille format / qualité / agrandissement) et `output_step` (la glu, au contrat du squelette). La glu du MOTEUR n'a que trois gestes : `drop_previous_outputs`, `generated(...)`, et l'enveloppe de tâche appelle `forget_lost_generation`. Changer de format ne rejoue plus le moteur (2026-10-03) — imager, composer, synthesizer, anonymizer, enhancer ×2. Un ancien rendu n'est retiré que sous les deux règles de `safe_delete_file` : il vit chez l'app de la card (`owns_file`) et aucune autre card ne le désigne. `output_step(transform=, apply=)` : le même process pour une transformation PROPRE à l'app — l'amélioration faciale de l'avatarizer (process « Visage », 2026-10-04)

- **Domicile** : `wama/common/services/output_process.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Le process « SORTIE » d'une card — commun à toutes les apps qui rendent un fichier.
- **API publique** (8) :
  - `output_spec(depends_on, *, key: str=OUTPUT_KEY, label: str=OUTPUT_LABEL, share: int=1, **spec)` — Le `ProcessSpec` du process de sortie : il surveille les réglages de sortie communs
  - `rendered_files(item, field) -> list` — Les rendus que la card porte aujourd'hui dans `field`, en chemins absolus — un champ
  - `output_sources(item, field) -> list` — Ce dont le process de sortie REPART : les originaux gardés quand il y en a (le rendu a
  - `files_fingerprint(paths) -> str` — Empreinte de ce que le moteur a écrit — DÉCLARÉE à la ligne d'exécution (`output_fingerprint`
  - `drop_previous_outputs(item, field, keep=(), natives: bool=True) -> None` — Le moteur REJOUE : les originaux gardés et les rendus de la fois d'avant qu'il n'a pas
  - `generated(paths, **result) -> dict` — Le retour d'une glu de MOTEUR, complété de ce que la brique attend d'elle : plus aucun
  - `forget_lost_generation(item, field, node: str) -> bool` — La sortie repart des fichiers que le moteur a laissés. S'ils ne sont plus là (retirés,
  - `output_step(field, *, domain, app_id: str, console=None, extra_fields=None, format_of=None, transform=None, apply=None, what: str='Réglages de sortie', input_s…` — La GLU du process de sortie, au contrat du squelette (`glu(item, ctx) -> dict`).

### Process « Traduction » d'une card

Le process COMMUN d'une app qui rend un TEXTE dans une langue de sortie (2026-12-21, décision de Fabien : un process à part de la « Sortie », qui convertit des fichiers sans modèle ; le Describer d'abord), sur le patron d'`ocr_process` : `translate_step` (la glu) lit le texte RÉDIGÉ par l'amont, en DÉTECTE la langue (`text_language.detect_text_language`), le garde tel quel s'il est déjà dans la langue de sortie, sinon le traduit par le traducteur commun (`TranslatorService`) avec le modèle du select de la card — « auto » : celui que le lancement a tiré (curseur compris), à défaut le tirage de la tâche `translation` pour le compte. Le modèle est nommé à la route (`ctx.ensure_model`, sans attendre la carte) et à la ligne, où sa durée s'apprend (`translation_eta`) — WAMA_LLM §2bis

- **Domicile** : `wama/common/services/translation_process.py` · **doc** : [docs/construction/ia/WAMA_LLM.md §2bis](../construction/ia/WAMA_LLM.md)
- **Module** : Le process « Traduction » d'une card — commun aux apps qui rendent un TEXTE dans une langue de sortie (2026-12-21, décision de Fabien : « on aligne » ; le traducteur du Describer en est le premier adopteur).
- **API publique** (5) :
  - `translator_param(**overrides) -> dict` — Surcouche STANDARD du select du TRADUCTEUR d'une card (`derive_from_model`, le patron
  - `translation_eta(item)` — L'ETA du process (`ProcessSpec.eta`) : une clé par app, la taille d'un élément — la durée
  - `translator_for(item, ctx, model_field: str, pair: str='') -> str` — La clé du traducteur de CE lancement : celle que la card désigne, ou sous « auto » le tirage
  - `translator_chosen(item, model_field: str) -> bool` — La card DÉSIGNE-t-elle son traducteur (un modèle, pas « auto ») ? Ce que lit
  - `translate_step(source_field: str, output_field: str, *, language_field: str='output_language', model_field: str='translation_model')` — La GLU du process de traduction, au contrat du squelette (`glu(item, ctx) -> dict`).

### Propositions de manifestes (geste « Valider »)

Le cycle sandbox → vérifié → promu (WAMA_MANIFEST_ARCHITECTURE §4) reçoit son premier appelant (29/09) : un rôle LLM DÉPOSE son manifeste au magasin (bac à sable), le model manager en montre le PLAN (champs comblés, divergences NON appliquées, erreurs), « Valider » SUPERPOSE à l'extraction en ne comblant que des vides (un manifeste brut effaçait la licence), projette, promeut, exporte au corpus ; « Rejeter » ne passe pas par un_ingest, qui déferait une projection jamais faite. Depuis le 18/10 (ROADMAP §29) la file lit la DEMANDE de promotion, plus le privé, et valider rend l'élément au SYSTÈME, plus à l'admin qui valide. Depuis le 08/11 la FILE est une brique commune (`_proposals_queue.html` + `wama-proposals.js`), montée sur la page du registre de ce qu'elle propose (librairies : `kind=library` ; model manager : `kind=model` + backends) — décision de Fabien du 07/11, WAMA_VOLETS §2 ; la fin d'une tâche qui a proposé ouvre la page du registre de sa famille (`dev_tools.proposals_page`)

- **Domicile** : `wama/common/manifests/proposals.py` · **doc** : [docs/construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md](../construction/architecture/WAMA_MANIFEST_ARCHITECTURE.md)
- **Module** : PROPOSITIONS de manifestes — le geste de validation qui manquait entre un rôle LLM et l'ingest.
- **API publique** (8) :
  - `fill_empty(current, proposed, path='')` — Superpose `proposed` sur `current` en ne comblant que les VIDES — récursif sur les dicts.
  - `propose(manifest: dict, *, origin: str='', user=None)` — Dépose un manifeste PROPOSÉ au magasin, en bac à sable. Rien n'est projeté.
  - `announce(kind: str, key: str, origin: str='', *, item=None) -> int` — Prévient les ADMINISTRATEURS qu'une proposition attend leur décision (2026-11-13, Fabien :
  - `pending(kind: str=None)` — Promotions DEMANDÉES et non tranchées, plus récentes d'abord — pas tout ce qui est privé.
  - `judge(manifest: dict) -> list` — Ce que « Valider » refuserait de ce manifeste s'il était proposé MAINTENANT — la même
  - `plan(obj) -> dict` — Ce que `apply()` FERAIT — sans rien écrire. `write_back` est le dry-run du kind.
  - `apply(obj, user=None) -> dict` — Applique une proposition : superposition, write-back RÉEL, promotion, export au corpus.
  - `reject(obj) -> bool` — Close une demande de promotion. N'appelle PAS `un_ingest` (cf. docstring du module).

### Registre des jeux de données

Les jeux d'expérimentation, d'entraînement et d'évaluation, lus des manifestes `dataset` (WAMA les désigne, ne stocke rien) : la licence qui VAUT pour un jeu fait d'autres jeux (la plus contraignante), les modèles qui ont vu un jeu, la présence sur le partage (rapport daté de `check_datasets`, jamais lu pendant l'affichage). Page, licences, banc et outil `list_datasets` lisent ce module. MIXTE depuis le 2026-12-05 : le jeu d'un COMPTE est un manifeste en base, à son auteur, sur la même page (`user_datasets` : déposer, partager, retirer, rendre système — un jeu promu entre au corpus, `corpus.follow_authored` ; outil `save_my_dataset`). Depuis le 2026-12-20, l'ACQUISITION d'un jeu publié par son manifeste (`acquire`, commande `acquire_dataset`) : révision figée, fichier par fichier avec la reprise des corpus d'évaluation, chaque fichier confronté à l'empreinte que le Hub publie avant d'être rangé sous `sources/`, sa fiche de provenance (`CARD_FILE`) écrite depuis le manifeste

- **Domicile** : `wama/common/services/datasets.py` · **doc** : [docs/construction/ia/WAMA_APPRENTISSAGE.md](../construction/ia/WAMA_APPRENTISSAGE.md)
- **Module** : Le REGISTRE DES JEUX de données — une lecture du corpus `manifests/datasets/`, jamais un stockage.
- **API publique** (21) :
  - `manifests() -> dict` — `{clé: manifeste}` de chaque jeu du corpus.
  - `ancestors(key: str, corpus: dict) -> list` — Tous les jeux dont `key` est fait, de proche en proche ; une boucle ne tourne pas.
  - `license_expression(key: str, corpus: dict) -> str` — La licence qui VAUT pour un jeu, en expression SPDX que `license_audit.qualifier` sait lire.
  - `authors(key: str, corpus: dict) -> str` — Qui citer pour un jeu : son auteur, puis ceux des jeux dont il est fait — un dérivé du labo porte
  - `overlapping(key: str, corpus: dict) -> list` — `[(autre jeu, lien, le lien vient de l'autre)]` : les jeux qui ont des photos en commun avec `key`.
  - `unresolved_links(corpus: dict=None) -> list` — `[(jeu, jeu cité)]` pour chaque dérivation ou recouvrement vers un jeu absent du corpus, ou vers soi.
  - `seen_in_training(benchmark: str, corpus: dict=None) -> dict` — `{clé de modèle: preuve}` : les modèles dont on SAIT qu'ils ont été entraînés sur le jeu que
  - `trainings_in_weights() -> tuple` — `({clé de modèle: jeu d'entraînement}, [modèles dont les poids n'ont rien dit])`, lu dans le fichier
  - `unlisted_trainings(trainings: dict, corpus: dict) -> list` — `[(jeu, modèle, jeu écrit dans les poids)]` : les poids citent un jeu du registre (`cited_as`, le nom
  - `share_root() -> str` — La racine des jeux sur le partage — la résolution du banc (`bench.benchmark_reference`).
  - `measure_presence(root=None, corpus: dict=None) -> dict` — Compare le partage et le corpus, en LECTURE SEULE et sans ouvrir un jeu : chaque jeu désigné
  - `write_report(measure: dict) -> Path`
  - `read_report() -> dict` — Le dernier rapport de présence, ou `{}` : la page dit alors « pas encore vérifié ».
  - `listing_fingerprint(folder) -> dict` — `{files, bytes, listing_sha256}` d'un dossier : l'empreinte de sa LISTE (chemin et taille de
  - `hub_datasets() -> str` — Adresse d'un jeu du Hub, telle que la porte `body.source.origin` — l'adresse DÉCLARÉE de la
  - `record_move(root, old: str, new: str, files: int, size: int, verification: str, *, day=None)` — Ajoute la ligne d'un déplacement à `MOVES.csv` (en-tête posé si le fichier n'existe pas) —
  - `hub_origin(manifest: dict) -> tuple` — `(dépôt, révision)` d'un jeu publié sur le Hub, ou `('', raison)` : la route ne tire qu'une
  - `provenance_card(manifest: dict, repo: str, revision: str, count: int) -> str` — Le `README.wama.md` d'un jeu acquis, écrit DEPUIS son manifeste (rien n'y est saisi à part).
  - `acquire(key: str, *, user=None, apply: bool=False, corpus: dict=None, root=None, say=logger.info) -> dict` — Tire le jeu `key` tel que son manifeste le déclare, le vérifie, le range — ou, sans `apply`,
  - `acquired_verification(repo: str, revision: str, count: int) -> str` — La colonne « verification » de `MOVES.csv` pour un jeu acquis : ce qui a été confronté, à quoi.
  - `cards(report: dict=None, user=None) -> list` — Une fiche par jeu, libellés français compris, triées par nom — la page, l'outil de

### Rendu vidéo image par image, à horodatages d'origine

Réécrit une vidéo en passant chaque image par une transformation de l'app, en UN encodage dans le conteneur demandé (celui de l'entrée : le moins de conversions possible), les codecs étant ceux d'une conversion vers ce format (`converter.video_backend.rendering_encoding`) : chaque image à SON horodatage d'origine (PyAV — une cadence variable garde ses temps), l'audio de la source RECOPIÉ à ses propres temps, jamais étiré (décisions de Fabien, 2026-10-28). La taille de sortie est celle de l'image transformée. Né pour le floutage (`detections.rewrite_media` : anonymizer, cam_analyzer), sorti en brique le 2026-10-29 pour l'agrandissement vidéo de l'enhancer, qui sortait MUET

- **Domicile** : `wama/common/utils/video_render.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : Rendu d'une vidéo image par image — chaque image à SON horodatage d'origine, le son recopié.
- **API publique** (2) :
  - `gpu_encoder_works(codec, width: int=256, height: int=256) -> bool` — L'encodeur `codec` (`h264_nvenc`) s'ouvre-t-il et encode-t-il une image ICI ? Sondé une fois
  - `render_video(source: str, paint, output_path: str, *, on_frame=None, progress=None, kept=None) -> str` — Réécrit la vidéo `source` en passant chaque image par `paint(indice, image) -> image`, et

### Routage des poids hors HuggingFace

QUATRE leviers pour tenir la règle « modèle principal catégorisé, sous-dépendances au cache partagé » (ROADMAP §5b), et le choix est imposé par la LIB, pas par le goût : A `cache_dir=` — B un CHEMIN local (`poids_locaux`) — C la variable propre à la lib, posée dans settings (`DEEPFACE_HOME`, `TTS_HOME`, `DOCTR_CACHE_DIR`) — D `hf_cache_scope`, DERNIER RECOURS déclaré. ⚠ B vaut pour CHAQUE fichier qu'une lib tire elle-même par son NOM, pas seulement pour le modèle : les voix de Kokoro partaient au cache partagé au premier usage (`kokoro_backend.local_voice`, 2026-11-03). ⚠ D restaure l'environnement mais JAMAIS LES FICHIERS : ce que la lib télécharge pendant la fenêtre reste dans le dossier du modèle — c'est ainsi que `timm/resnet18` a atterri chez table-transformer. Zéro mutation d'environnement dans le code aujourd'hui

- **Domicile** : `wama/common/utils/hf_weights.py` · **doc** : [docs/construction/suivi/ROADMAP.md](../construction/suivi/ROADMAP.md)
- **Module** : Poids d'un modèle rangés dans SON dossier — pour les libs qui n'acceptent pas `cache_dir=`.
- **API publique** (1) :
  - `poids_locaux(repo_id: str, dossier: str | Path, *, patterns: Optional[Sequence[str]]=None, token: Optional[str]=None, revision: Optional[str]=None) -> str` — Chemin LOCAL des poids de `repo_id`, garantis présents sous `dossier`.

### Réglages de sortie (formats, agrandissement)

Source commune des formats+qualités de fichier par domaine (réutilise le vocabulaire converter) ET leur APPLICATION : `apply_output_settings` enchaîne agrandissement (image) puis conversion après n'importe quel backend (2026-09-30). L'agrandissement (`output_upscale`, opt-in `include_upscale`) tire l'upscaler du catalogue — tâche `upscale`, capacité `scale` = facteur, curseur qualité de l'item — sans nommer ni modèle ni app ; il vivait dans UN backend (diffusers, LANCZOS ×2), ignoré des autres. `render_outputs` (2026-10-03) GARDE le fichier d'origine (`<nom>.native<ext>`, champ `native_outputs` du mixin `NativeOutputsMixin`, déclaré à la rétention) tant que ces réglages le transforment : le process « sortie » d'une app se rejoue SEUL, sans regénérer. « Original » = le format de l'ENTRÉE principale de la card (`input_format`, 2026-12-14), celui du moteur sans entrée de même nature. La QUALITÉ a sa fabrique (`output_quality_param`, 2026-11-19), lue aussi par l'export PDF des présentations (`page_pdf.export_params`) : vidéos réencodées et images des pages au préréglage du converter

- **Domicile** : `wama/common/utils/output_formats.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md §6.4](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : Source COMMUNE des formats + qualités de FICHIER de sortie — pendant de voice_options pour la sortie.
- **API publique** (19) :
  - `get_output_formats(domain: str) -> List[Tuple[str, str]]` — [(valeur, libellé)] des formats de fichier de sortie pour un domaine. 'original' = le
  - `format_option_groups(natures, extra=()) -> list` — Les options de format d'une app qui rend PLUSIEURS natures selon l'élément (l'enhancer et
  - `quality_applies(item, output_format: str | None=None) -> bool` — La qualité a-t-elle un effet sur la sortie de cet élément ? Oui quand le fichier est
  - `get_output_qualities(domain: str | None=None) -> List[Tuple[str, str]]` — Presets de qualité (web/équilibré/max). `domain` réservé pour d'éventuelles variantes futures.
  - `keep_size_param(contexts=None, dom_id=None, group: str | None=None, **extra)` — Le réglage « Garder la résolution d'origine » (2026-10-16, demande de Fabien) : la sortie
  - `output_format_params(domain, contexts=None, dom_id_format=None, dom_id_quality=None, include_quality: bool=True, group: str | None=None, include_upscale: bool=…` — Fabrique les Param COMMUNS output_format (+ output_quality) pour un domaine, prêts à concaténer au
  - `output_quality_param(contexts=None, dom_id=None, group: str | None=None, help: str='Appliquée à la conversion vers le format choisi.', default: str | None=None…` — Le réglage COMMUN « Qualité » d'une sortie (Rapide / Équilibré / Qualité), celui que
  - `output_format_params_for_app(app_name: str, contexts=None, dom_id_format=None, dom_id_quality=None, include_quality: bool=True, group: str | None=None, domain:…` — AUTO depuis APP_CATALOG : lit `multi_format_download` (early/late) + déduit le domaine des
  - `upscale_factor(value) -> int` — `'x4'` → 4, `'x2'` → 2 ; 0 pour « aucun » (`none`, ou le vide d'une ligne d'avant) ou une
  - `upscale_output_image(path: str, factor, *, item=None, app_id=None, denoise='', progress_callback=None) -> tuple` — Agrandit l'image `path` EN PLACE par un upscaler TIRÉ du catalogue ; rend `(largeur,
  - `input_format(item, domain: str, produced: str='') -> str | None` — « Original » = le format de l'ENTRÉE (Fabien, 2026-12-14 : « Original = format d'entrée
  - `wanted_format(item, output_format: str | None=None) -> str` — Le format de sortie DEMANDÉ, en minuscules ('original' = inchangé). `output_format` : la
  - `keep_size_target(item, domain: str, input_size=None)` — Les dimensions `(largeur, hauteur)` auxquelles ramener la sortie, ou None : le réglage
  - `apply_output_settings(paths, item, *, domain: str, app_id: str | None=None, console=None, output_format: str | None=None, input_size=None) -> list` — Les réglages de SORTIE de l'item appliqués aux fichiers produits, dans l'ordre du
  - `is_native(path) -> bool` — Ce chemin porte-t-il la marque d'un fichier d'origine gardé ?
  - `native_name(path) -> str` — Le nom sous lequel le fichier d'origine de `path` est gardé (idempotent).
  - `final_name(path) -> str` — Le nom du rendu d'un fichier d'origine gardé, avant conversion (idempotent).
  - `transforms_output(item, domain: str, output_format: str | None=None, input_size=None) -> bool` — Les réglages de sortie de l'item changent-ils le fichier que le moteur a écrit ?
  - `render_outputs(sources, item, *, domain: str, app_id: str | None=None, console=None, previous=(), output_format: str | None=None, transform=None, apply=None, i…` — Les réglages de sortie appliqués en GARDANT le fichier d'origine ; rend

### Résolution de backend par DÉCLARATION

Une app ne demande plus un MODULE, elle demande « le backend qui sait exécuter ce modèle » : `backend_for_model()` va de `composition.runtime.engine` (moitié modèle) à `BaseModelBackend.ENGINE` (moitié backend), départagé par `SUPPORTED_MODELS` quand le moteur est PARTAGÉ — `diffusers` est piloté par 8 backends, `transformers` par 4. L'import de la classe est CIBLÉ et TARDIF : le registre reste statique. C'est ce qui rend l'EMPLACEMENT PHYSIQUE des backends indifférent, préalable à leur passage au substrat transversal. ⚠ Rend None plutôt qu'un tirage quand rien ne tranche — une erreur silencieuse coûte plus cher qu'un refus ; et ne rend QUE des sous-classes du contrat (le porteur du démon Ollama n'en est pas un). Depuis le 29/09 la TÂCHE voyage : un contrat LIANT (`backend_inventory.TASK_CONTRACTS`) écarte un backend qui n'en dérive pas — un upscaler n'exécute pas un modèle texte→image, même seul sur `onnxruntime`. L'AUTRE moitié du routage depuis le 05/10 : `route_for_nature` suit la décision d'APP (`backends/__init__.ROUTES`, nature d'entrée → fonction au contrat commun), import relatif au paquet appelant — recopiée quatre fois avant (enhancer, describer, corps émis par tasks_gen, conversion inline) et contournée par la tâche du converter (`if/elif` à la main). LA PORTE DE LANCEMENT depuis le 07/10 : `backend_instance_for_key` (instance par clé, clé posée, clé d'accès d'un modèle DISTANT par `authorize()`) + `run_contract` (méthode de travail du contrat de tâche, réglages par leur nom de schéma, fichiers par le nom de leur PORT — la règle de `generic_runner.port_arguments` un cran plus bas) — une app ne connaît plus ses moteurs, et `tasks_gen` compose sur elle le corps d'une app qui choisit son modèle par tâche (08/10). `task=` (04/12) : la tâche DEMANDÉE quand ce n'est pas celle du modèle — un modèle de langage qui voit lit une page par le contrat de l'OCR

- **Domicile** : `wama/common/backends/manager.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Manager de backends COMMUN — extrait du pattern Transcriber/Imager.
- **API publique** (24) :
  - `register_engine_inventory(fn) -> None` — Enregistre un inventaire de moteurs. Le callable rend soit un MAPPING
  - `engine_backends() -> dict` — {moteur: classe de backend} pour tous les inventaires qui exposent leurs classes.
  - `invalidate_engine_cache() -> None` — À appeler après une installation de librairie ou l'écriture d'un backend : le prochain
  - `engine_missing_packages(engine: str) -> list` — Les paquets que le backend DÉCLARÉ du moteur `engine` exige et qui ne s'importent pas —
  - `known_engines() -> set` — Moteurs réellement EXÉCUTABLES — inventaires relus à CHAQUE appel (ré-autorisation
  - `backend_for_engine(engine: str, model_id: str='', entries=None, task: str='')` — Classe de backend qui pilote `engine` (et sert `model_id` si le moteur est partagé).
  - `engine_classes(task: str) -> dict` — Moteur → CLASSE de backend, pour les backends du contrat de `task` — DÉRIVÉ de la
  - `backend_for_model(model, entries=None, task: str='')` — Classe de backend qui sait exécuter `model`, ou None.
  - `backend_for_key(model_key: str, entries=None, task: str='')` — La MÊME porte que `backend_for_model`, adressée par la CLÉ de catalogue (`<source>:<id>`).
  - `engine_of(model_key: str) -> str` — Le moteur DÉCLARÉ au catalogue pour `model_key` (`composition.runtime.engine`, la moitié
  - `served_by_for_key(model_key: str, backend=None) -> str` — Le SERVICE qui charge le modèle de `model_key` pour tous les process — le `SERVED_BY` de son
  - `class ModelNotServed(RuntimeError)` — Aucun backend ne sert la clé de catalogue demandée — le lancement s'arrête en le disant,
  - `backend_instance(cls, model_key: str='', user=None)` — L'instance gardée chargée de la CLASSE `cls`, préparée pour `model_key` : la clé posée
  - `backend_instance_for_key(model_key: str, user=None, task: str='')` — L'INSTANCE prête du backend qui sert `model_key` — LA porte de lancement d'un modèle
  - `run_contract(instance, **values)` — Appelle la méthode de TRAVAIL du contrat de `instance` avec les valeurs qu'elle ACCEPTE,
  - `work_method_accepts(cls, name: str) -> bool` — La méthode de travail du contrat de `cls` reçoit-elle une valeur nommée `name` ? — lu sur
  - `route_for_nature(package: str, nature: str, routes: dict=None)` — La porte par NATURE d'entrée : le callable que les `ROUTES` d'une app déclarent pour
  - `invalidate_catalog_index() -> None` — Le prochain `catalog_keys_for_owner` relit le catalogue (après une synchro, un test).
  - `prime_catalog_index() -> int` — Remplit l'index du catalogue (et, par lui, importe les modules de backends) — rend le
  - `match_local_name(rows, name: str) -> list` — Clés, parmi les lignes `(clé, dépôt)` d'une classe, que désigne le nom local `name`.
  - `catalog_keys_for_owner(owner: str) -> list` — Clés catalogue désignées par une clé d'owner du registre VRAM — [] si rien ne se résout.
  - `backend_missing(model) -> Optional[str]` — Raison si `model` est POSITIVEMENT sans backend, sinon None.
  - `generic_scan_sources() -> frozenset` — Les sources des lignes « catalogué ≠ utilisable » : les familles « catalogue » et « poids » du
  - `class BackendManager` — Registre + cycle de vie de backends `BaseModelBackend` (singletons keep_loaded).

### Vivier des backends (registre DÉRIVÉ)

Inventaire des moteurs de WAMA, dérivé À CHAQUE AFFICHAGE des déclarations `wama/<app>/backends/` (ROUTES/RESULT/NATURE_FIELD + classes BaseModelBackend trouvées jusque dans les SOUS-MODULES) recoupées au catalogue AIModel. Deux usages : la vision d'ensemble (12ᵉ registre, page /common/backends/) et le VOISINAGE que le LLM de la marche B trie pour s'inspirer du backend le plus approchant (signature « natures → saveur », paquets, VRAM, modèles servis). Ne stocke RIEN et n'a pas de rafraîchisseur — une page qui DÉRIVE ne peut pas diverger de ses sources. Ne cite aucune app : il parcourt les apps installées (le registre ne connaît jamais ses producteurs). ⚠ MISE À JOUR 2026-09-06/07 — le lien FIN EXISTE désormais et `backend_ref` n'absout plus : le modèle déclare son moteur (`composition.runtime.engine`), le backend déclare celui qu'il pilote (`ENGINE`) et ce qu'il sert (`SUPPORTED_MODELS`), et l'inventaire porte les COORDONNÉES D'IMPORT pour résoudre PARESSEUSEMENT. Mesuré : 108/116 modèles déclarent leur moteur (14 la veille), 97 résolvent leur backend réel. `backend_ref` ne sert plus qu'à la PROVENANCE du lien

- **Domicile** : `wama/common/services/backend_inventory.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Registre des BACKENDS — vue DÉRIVÉE du vivier de moteurs de WAMA (demande Fabien 2026-09-03).
- **API publique** (15) :
  - `class BackendEntry` — UN backend exécutable — la maille que le LLM compare pour trouver « le plus approchant ».
  - `class AppBackends`
  - `inventory() -> List[AppBackends]` — Le vivier, DÉRIVÉ à l'appel. Une app = une entrée ; jamais de nom d'app en dur ici.
  - `summary() -> dict` — Chiffres de tête de page + le vivier. Aucun compteur recopié ailleurs (un chiffre vit
  - `forget_declared_engines() -> None` — Les moteurs déclarés ont CHANGÉ sans redémarrage — « Valider » vient d'écrire un backend
  - `declared_engines() -> dict` — {moteur: classe de backend} DÉRIVÉ des déclarations `ENGINE` des backends.
  - `count() -> int` — Total de backends du vivier (apps réelles) — pour le registre des registres. Le même ensemble
  - `orphelins(entrees, servis) -> tuple` — (muets, expliqués) — backends qu'AUCUN modèle ne désigne, séparés par la RAISON.
  - `resolvable_entries() -> List[BackendEntry]` — Le vivier que la résolution consulte — jumelles de bac à sable exclues. Un appelant qui
  - `contract_engines(task: str) -> dict` — Moteur → `(module, classe)` des backends CONCRETS du contrat de `task`, lus par AST dans
  - `resolve_entry(engine: str, model_id: str='', entries=None, task: str='') -> Optional[BackendEntry]` — ENTRÉE du vivier qui sait exécuter `model_id` avec `engine` — ou None. STATIQUE :
  - `engine_candidates(engine: str, entries=None, task: str='') -> List[BackendEntry]` — Les backends qui PILOTENT `engine` pour un modèle de `task` — avant que ses
  - `resolve_backend(engine: str, model_id: str='', entries=None, task: str='')` — Classe de backend qui sait exécuter `model_id` avec `engine` — ou None.
  - `app_backend_entries(app: str) -> List[BackendEntry]` — Backends que `app` RÉSOUT réellement, par le lien du catalogue — STATIQUE, dédoublonnés
  - `app_backend_paths(app: str) -> List[Path]` — Fichiers source des backends résolus par `app` (cf. `app_backend_entries`), n'existant

### ▶ d'un process (fabrique commune)

La vue `start/<pk>/<process>/` d'une app à pipeline — `make_process_start_view` (2026-10-04) : process connu, ayant lieu pour cette card (`AppPipeline.applicable`), anti-course (`begin_processing`), tâche lancée bornée à ce process. Écrite à la main dans six apps avec trois formes de refus ; mêmes crochets que `make_batch_views` (`task_for`, `reset_on_start`). Le pipeline se lit de l'app de l'élément (`pipeline_of`), il n'est pas un argument. Le geste est `start_one_process` : la vue et l'outil `start_<app>(…, process=…)` de l'assistant l'appellent tous deux (2026-10-14). 2026-11-18 (décision de Fabien : relancer un sous-process sur toutes les cards filles) : le MÊME ▶ joué sur chaque card d'un LOT (`start_on_batch`, route commune `api_process_on_batch`, outil `start_process_on_batch`), depuis la bande « Étapes du lot » de la card mère (`_batch_processes.html`, lignes lues sur celles des filles, `batch_process_rows`) ; une fille où l'étape n'a pas lieu ou déjà en cours est passée et dite. 2026-12-24 : rejouer un amont périmé et coûteux se DEMANDE avant, à toute porte — la bande d'une card (accord à usage unique), le lot (le serveur rend la question, `batch_upstream_question`, une réponse pour toutes les filles), l'assistant (demande d'accord tenue, `upstreams_gesture`) ; une étape rendue sur un amont GARDÉ reste à jour tant qu'il n'est pas rejoué (`process_pipeline.KEPT_KEY`)

- **Domicile** : `wama/common/utils/process_views.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Common — La vue « ▶ d'UN process » d'une card : fabrique commune (`make_process_start_view`).
- **API publique** (8) :
  - `process_reset_for(work_model)` — La remise à zéro par process que l'app de `work_model` déclare à sa fabrique, ou None.
  - `start_one_process(work_model, pk, process, *, user, task_for, reset_on_start=None, reset_for_process=None, keep_upstreams=None, ask_upstreams=False, keep_answe…` — Le ▶ d'UNE étape d'un élément : `(élément, tâche, None)`, ou `(None, None, (statut HTTP,
  - `upstreams_gesture(question: dict, answer: str='') -> str` — Ce qu'une porte SANS page montre à l'utilisateur avant de lancer une étape dont un amont
  - `batch_upstream_question(elements, process, *, user) -> dict` — Ce que le ▶ de l'étape `process` d'un LOT doit DEMANDER avant de partir — la question d'UNE
  - `start_on_batch(work_model, elements, process, *, user, upstreams='', ask=None)` — Le ▶ d'UNE étape sur chaque élément d'un LOT (2026-11-18, décision de Fabien : « le plus
  - `selection_specs(pipeline) -> list` — Les process de `pipeline` qui se lancent depuis une SÉLECTION de cards dérivées
  - `start_on_selection(work_model, ids, process, *, user)` — Le process `process` de la card d'ORIGINE, lancé depuis une SÉLECTION de ses cards DÉRIVÉES
  - `make_process_start_view(*, work_model, task_for, get_user=request_user, reset_on_start=None, reset_for_process=None)` — La vue `start_process(request, pk, process)` d'une app à pipeline.

### ▶ d'une card, ▶ et 🗑 de la file (fabrique commune)

Les vues `start`, `start_all` et `clear_all` d'une app — `make_item_views` (2026-10-29, ROUTE §11 #39) : anti-course (`begin_processing`), remise à zéro de l'app sous le verrou, cache de progression purgé, tâche envoyée ; « tout lancer » selon la sélection DÉCLARÉE (`pending` / `pending_exclude`, noms de `TRIAD_SPECS`) et, s'il en porte, les réglages postés vérifiés sur toute la file avant le premier lancement ; « tout effacer » sans les éléments en vol, par le geste de retrait de `batch_delete` (`discard_element`). Le menu ▾ de la barre de file offre les PÉRIMÈTRES (`START_SCOPES` / `CLEAR_SCOPES`, `?scope=`), grisés quand ils sont vides d'après les compteurs de la file. Trente copies dans dix apps. La fabrique INSCRIT sa déclaration par modèle (`declaration_for`) : l'outil `start_<app>` de l'assistant la lit — un geste, deux portes, comme `start_one_process`. Et les autres gestes d'une card, ⏹ ⬇ 🗑 ⧉ ⚙ (2026-11-01, ROUTE §11 #42 ④), lus à la déclaration que l'app donne à sa fabrique de lot (`batch_views.element_declaration`) : la copie rangée par `batch_common.place_copy`, le résultat servi comme son ZIP l'écrit (`ResultArchive`) — les dix apps le 2026-11-02, leurs spécificités déclarées (`on_stop`, `item_settings`, `settings_file` ; le vide qui est une valeur se lit du type du réglage depuis le 2026-11-25, `param_schema.emptied_values`) ; et la card rendue seule (`make_card_view`), avec les clés que la file lui donne

- **Domicile** : `wama/common/utils/item_views.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Common — Les vues d'ÉLÉMENT et de FILE : ▶ d'une card, ▶ de la file, 🗑 de la file (`make_item_views`, `WAMA_APP_GENERATION_ROUTE.md §11 #39`) ; puis les autres gestes d'une card, ⏹ ⬇ 🗑 ⧉ ⚙ (2026-11-01, `§11 #42` ④), lus à la déclaration que l'app donne déjà à sa fabrique de lot (`batch_views.element_declaration`) — l'enhancer les écrivait deux fois, une par domaine.
- **API publique** (13) :
  - `stale_only(queryset)` — Les éléments PÉRIMÉS de `queryset` — réussis dont une ligne de process est périmée : la
  - `narrowed(queryset, scope_filter)` — `queryset` borné par le filtre d'un périmètre — colonnes (dict) ou fonction.
  - `shown_ids(request)` — Les cards que la page montre (`SHOWN` : liste JSON, ou clés séparées par des virgules dans un
  - `only_shown(queryset, shown)` — `queryset` borné aux cards montrées — inchangé quand la page ne dit rien (`None`).
  - `queue_scopes(action: str) -> list` — Les entrées du menu ▾ d'une action de file (`start` | `clear`) : `{key, label, counter}` —
  - `class ItemStart` — Ce qu'une app déclare de son ▶ — lu par les vues ET par l'outil de l'assistant.
  - `declaration_for(work_model)` — La déclaration du ▶ de `work_model`, ou None. Inscrite au chargement des vues de son app :
  - `stop_element(item, declaration=None)` — Le geste ⏹ d'une card EN ATTENTE ou EN VOL, hors requête : sa tâche arrêtée et la card remise
  - `start_one_item(declaration, pk, *, user, reset=None, passes=None, batch_mode=None)` — Le ▶ d'UN élément : `(élément, tâche, None)`, ou `(None, None, (statut HTTP, message))`.
  - `start_queue(declaration, user, *, settings=None, apply_settings=None, on_queue_settings=None, scope: str='', shown=None)` — « Tout lancer » : chaque élément que la déclaration retient, par le geste du ▶.
  - `make_card_view(*, work_model, template: str, decorate=None, get_user=request_user)` — La vue `card_html(request, pk)` d'une app : la card d'UN élément rendue par le serveur
  - `discard_element(item, *, progress_key='', on_delete=None)` — Retirer UN élément de la file : révoquer sa tâche en file, ce que l'app sait de lui
  - `make_item_views(*, work_model, app_id: str, task=None, task_for=None, get_user=request_user, reset_on_start=None, startable=None, unstartable_message: str='',…` — Les vues `start(request, pk)`, `start_all(request)` et `clear_all(request)` d'une app.

## File d'attente & lots

### Cards dérivées — la FAMILLE d'une card (une card → N cards sous elle)

Les résultats d'un process deviennent des cards (2026-11-12, demande de Fabien : séparer l'audio d'une card du composer en pistes, chacune une card, pour transcrire un instrument seul). Depuis le 2026-11-23 (décision du 19/11) les cards dérivées d'une card vivent dans un lot à elles (`family_lot`), que la file range SOUS elle (`batch_common.nest_derived_lots`, `_queue_entry.html`) — un lot comme un autre, dont ▶, ⚙, réaligner, ZIP et étapes portent sur les seules dérivées ; nommées par ce qu'elles sont de leur source (`card_label_of`, `derived_label`). À TOUTE PROFONDEUR depuis le 2026-11-24 : la source peut être seule, la fille d'un lot, ou elle-même dérivée (un film, ses séquences, leurs plans) ; les scripts lisent les filles d'un lot par UN lecteur qui laisse les lots rangés dessous (`WamaQueueActions.ownCards`), et ouvrir un lot rangé ne referme pas celui qui le contient (`WamaQueue.pilesToClose`). Annoncées par le suivi de leur source pendant que la page est ouverte, elles se POSENT EN PLACE sous elle, sans recharger (✅ 2026-12-25, joué au navigateur : `queue-actions.js::showBornCards` prend leurs lots du rendu serveur de la page, `WamaQueue.initPiles` leur donne repli et accordéon ; le rechargement reste le repli — `ROUTE §10.6`). Réflexion d'ensemble sur le temps et l'imbrication : `ROUTE §10.7`. Copie des réglages sans les résultats (`duplicate_instance`), lien card → card (`DerivedCardMixin` : `derived_from`, `derived_role`, qui fait l'identité — une relance REMPLACE l'entrée des cards existantes), provenance du fichier (`input_provenance`, kind `app`). Une card dérivée ne se lance pas seule. Les familles d'avant : `manage.py split_family_lots`. 1ᵉʳ consommateur : le process `separate` du composer

- **Domicile** : `wama/common/utils/derived_cards.py` · **doc** : [docs/construction/ui/MODES_QUEUE_UX.md](../construction/ui/MODES_QUEUE_UX.md)
- **Module** : CARDS DÉRIVÉES — les résultats d'une card deviennent des cards, rangées sous elle.
- **API publique** (21) :
  - `role_kind(role) -> str` — La SORTE d'une card dérivée, lue sur son rôle : `SEGMENT` (extraite d'un ou plusieurs
  - `variation_role(model_key: str='', settings=None) -> str` — Le rôle d'une variation : `variation:<clé du modèle>`, puis `&<réglage>=<valeur>` pour chaque
  - `segment_role(start: float, end: float) -> str` — Le rôle d'une card extraite du segment `[start, end]` (au millième de seconde).
  - `segments_role(spans) -> str` — Le rôle d'une card extraite des segments `spans` (`[[début, fin], …]`, dans l'ordre) : celui
  - `role_label(role: str) -> str` — Ce que DIT un rôle de card dérivée : « Extrait 0:12 – 0:30 » pour un segment extrait,
  - `variation_base(role) -> str` — Le rôle d'une variation sans sa marque de copie ⧉ (`COPY_MARK`) — le rôle tel quel sinon.
  - `copy_role(card) -> str` — Le rôle d'une COPIE ⧉ de `card` (décision D-c du 2026-12-09) : une variation copiée devient une
  - `part_names(text) -> list` — Les NOMS d'une liste TAPÉE de parties (« Batterie, voix ») : séparés par une virgule, un
  - `names_part(name, role, label='') -> bool` — Ce nom tapé désigne-t-il cette partie ? Il égale son RÔLE (`derived_role`, la clé que le
  - `origin_of(card)` — La card d'ORIGINE d'une card dérivée — sa source, remontée jusqu'à celle qui n'en a pas ;
  - `part_source(card)` — La card dont `card` est une PARTIE (`PART` : une piste séparée) — celle dont un process l'a TIRÉE,
  - `time_origin(card)` — La card d'ORIGINE dont `card` tient ENCORE le temps, à l'échantillon près — None sinon. Une
  - `family_lot(source, derived)` — Le lot qui reçoit une card dérivée NEUVE de `source` — `derived` : ses cards dérivées déjà
  - `family_in_one_lot(lot, model)` — `(source, [cards dérivées])` quand `lot` est une famille rangée ENSEMBLE — une seule card
  - `split_family(lot, model) -> int` — Donne LEUR lot aux cards dérivées d'une famille rangée ensemble (`family_in_one_lot`) : la
  - `element_schema(item) -> list` — Le schéma de réglages de l'ÉLÉMENT `item`, tel que sa fabrique de lot le déclare
  - `several_settings(item, schema=None) -> dict` — {nom: [valeurs]} des réglages que `item` tient en PLUSIEURS valeurs — ceux qui le peuvent
  - `varied_settings(card) -> tuple` — Les réglages qui DISTINGUENT une variation de ses sœurs : ceux que sa source tient en plusieurs
  - `variation_parts(source, schema=None, *, user=None) -> list` — `[(rôle, {réglage: valeur})]` — une VARIATION par combinaison des valeurs que `source` tient en
  - `derive_variations(source, *, user=None) -> list` — Les VARIATIONS de `source` (`WAMA_QUALITE §10.12.1`, marche 7 de l'ordonnanceur de lot) : une
  - `derive_cards(source, parts, *, field, reset_fields=None)` — Range une card par `(rôle, fichier)` de `parts` dans le lot des cards dérivées de `source`

### Dossier de travail jetable

Les fichiers INTERMÉDIAIRES d'un traitement ne vivent pas dans `media/`. Mesuré le 2026-08-25 : `media/avatarizer/` pesait 1,69 Go pour 2101 fichiers dont 99,6 % de PNG — les frames de CodeFormer, écrites dans le dossier de sortie du job et jamais nettoyées ; `job_11` portait 1715,7 Mo pour une vidéo de 0,70 Mo. `media/` ne contient que `<app>/<user>/input|output/` et `users/` (MEDIA_STORAGE_TIERING.md) : un fichier de travail y est sauvegardé par le miroir, compté par le tiering et servi par Apache pour rien. Le `with` rend le nettoyage STRUCTUREL au lieu d'être une convention qu'on oublie. ADOPTÉ par 5 sites (avatarizer/codeformer, describer/views, enhancer/views, reader/glm_ocr, describer/video_describer) ; le dernier site, la boucle vidéo de l'enhancer (ex-`tasks.py:534`), porté le 26/08, n'écrit plus d'intermédiaire depuis le 2026-10-29 (rendu commun `video_render`, qui agrandit et encode au fil de la lecture) ; la glu `enhancer/tasks.py` garde le sien pour ranger la sortie. ⚠⚠ L'audit AUTOMATIQUE des `mkdtemp` a mal classé 2 sites sur 6 — `glm_ocr` déléguait par contrat DOCUMENTÉ, `enhancer/tasks` nettoyait déjà — mais la lecture site par site a trouvé l'inverse, des fuites qu'aucun motif ne voyait : un `rmdir` conditionné à « si le dossier est vide » qui ne se déclenchait donc jamais, un nettoyage placé APRÈS l'appel qui sautait sur exception, et un `except ImportError` qui empêchait un repli d'exister. Un relevé par motif oriente ; il ne conclut pas. Porte aussi `purge_job_dir` : la suppression d'une card doit emporter le dossier du job — 13 dossiers `job_*` orphelins relevés contre 4 rattachés. Depuis le 2026-12-21 (Fabien : aucune copie dans WAMA sauf la copie de LECTURE d'un fichier qu'un moteur ne lit pas tel quel), c'est le domicile de toute copie de lecture du son — la zone d'une card coupée, un canal, une fenêtre (`audio_decode.write_kept`, `split_channels`, `per_channel`, `per_window`) ; garde `tests_media_marks`

- **Domicile** : `wama/common/utils/work_dir.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Dossier de TRAVAIL jetable — les fichiers intermédiaires ne vivent pas dans `media/`.
- **API publique** (2) :
  - `work_dir(prefix: str='wama_work')` — Crée un dossier de travail jetable et le supprime À LA SORTIE, même sur exception.
  - `purge_job_dir(base_dir, job_id, *, prefix: str='job_') -> int` — Supprime le dossier de job `<base_dir>/<prefix><job_id>/`. Rend le nombre d'octets libérés.

### Duplication et suppression sûres

duplicate_instance(), release_card_files() (retirer une card libère TOUT ce qu'elle porte et prévient : ses champs fichier et ses listes de chemins déclarées, lus par `file_references.listed_paths` ; release_card_file() = le même geste pour un champ) et safe_delete_file() (relance) — fichiers partagés entre items ; la confirmation commune d'un retrait (`WamaApp.ask`) demande d'avance « supprimer aussi le fichier ? », case décochée (`released_files.freed_by`)

- **Domicile** : `wama/common/utils/queue_duplication.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : WAMA — Common utilities for queue item duplication and safe file deletion.
- **API publique** (12) :
  - `owns_file(instance, file_name: str) -> bool` — Le fichier vit-il dans le DOMICILE de l'app de cette card (`users/<uid>/<app>/…`) ?
  - `safe_delete_file(instance, field_name: str) -> bool` — ⚠ Depuis le 2026-09-30, RÉSERVÉ au REMPLACEMENT d'un fichier par SA card (l'ancien rendu
  - `release_card_file(instance, field_name: str) -> bool` — Une card que l'utilisateur RETIRE (supprimer, tout effacer, lot) LIBÈRE son fichier : il
  - `release_card_files(instance) -> int` — Le retrait à l'échelle de la CARD : elle libère TOUT ce qu'elle porte, lu de ses
  - `forget_traces(instance) -> None` — Ce qu'une card emporte avec elle et qui n'est PAS un fichier — par son retrait
  - `release_held_file(instance, file_name: str, *, holder, holder_field: str, origin: str) -> bool` — LIBÈRE un fichier que la card `instance` porte AILLEURS que dans un de ses `FileField` — une
  - `is_shared_elsewhere(instance, field_name: str, file_name: str) -> bool` — Une AUTRE ligne désigne-t-elle ce fichier — DANS N'IMPORTE QUEL MODÈLE ?
  - `set_aside_shared(instance, field_names) -> dict` — Avant qu'un passage RÉÉCRIVE les sorties `field_names` de sa card : chaque fichier de sortie que la
  - `delete_file_unless_shared(instance, field_name: str) -> bool` — Suppression VOULUE du fichier d'un objet — mais jamais s'il en reste un porteur.
  - `is_received(instance, user) -> bool` — La card appartient-elle à QUELQU'UN D'AUTRE que `user` (une card qu'on lui a partagée) ?
  - `duplicate_instance(instance, reset_fields=None, clear_fields=None, *, for_user=None)` — Create a new DB row that shares the same input file(s) as the original.
  - `copy_subfolder(rel: str, app: str) -> str` — Le sous-dossier d'app où COPIER `rel` chez un autre propriétaire : sa place relative dans le

### Identité d'un lot (titre, ce qui varie, nom donné)

Ce que la card mère, le volet, le menu « Ajouter à un lot », le calendrier, la page des partages et les notifications DISENT d'un lot — tout LU, rien déclaré : l'ENTRÉE de chaque élément (spec de la fiche Infos, son vrai nom par la provenance), l'ORIGINE (fichier de lot, sinon dossier commun des sources), ce qui VARIE (réglages `chip=True`, `card_chips.varying_chips_for_items`), et le NOM donné à la main (`BatchLabel`, adressé comme `BatchSettings`), qui prime. Titre : nom donné, titre LU dans le contenu (spec `content_title`, le plus lu des éléments — les pages d'une partition, 2026-11-08 ; le numéro de page lu, spec `content_page`, les RANGE : `order_by_read_pages`), entrée commune, fichier de lot, dossier, sinon plage des entrées. Deux requêtes par page, posées par `batch_common.attach_identities` dans les TROIS constructeurs de file (`build_batches_list`, le converter, l'index généré en FK directe). Geste « Renommer le lot… » du menu de la card mère → `common:api_batch_label` (`editable_or_404`)

- **Domicile** : `wama/common/services/batch_identity.py` · **doc** : [docs/construction/ui/CARD_DESIGN.md §3quater](../construction/ui/CARD_DESIGN.md)
- **Module** : IDENTITÉ D'UN LOT — ce que la card mère, le volet, le menu « Ajouter à un lot », le calendrier et la page des partages disent d'un lot (2026-10-19, demande de Fabien : « seul le numéro identifie un batch, pas son contenu »).
- **API publique** (14) :
  - `entry_file(element) -> str` — Le fichier d'ENTRÉE déclaré d'un élément (`spec.source_file` de sa spec de détail), en
  - `element_entry(element, origins=None) -> dict` — L'entrée DÉCLARÉE d'un élément : `{'name', 'text', 'nature', 'origin'}` (`''` / None quand
  - `element_entries(elements) -> list` — Les entrées déclarées de `elements`, dans leur ordre — leurs provenances lues en UNE
  - `read_title(element) -> str` — Le titre LU dans le contenu d'un élément (spec `content_title` de sa fiche), ou ''.
  - `content_title(elements) -> str` — Le titre que portent les éléments d'un lot : celui que le plus d'entre eux ont LU (une page
  - `read_page(element)` — Le numéro de page LU dans le contenu d'un élément (spec `content_page` de sa fiche), ou None.
  - `order_by_read_pages(lot, element_model, current=None) -> bool` — Range les éléments du lot par le numéro de page LU (spec `content_page`) — décision de Fabien
  - `entry_label(entry) -> str` — Ce qu'on DIT d'une entrée : son texte (le prompt, le texte à dire) s'il y en a un — c'est
  - `identify(pairs) -> list` — L'identité de chaque lot de `pairs` — `[(lot, [éléments]), …]`, éléments dans l'ordre des
  - `identity_of(batch) -> dict` — L'identité d'UN lot, ses éléments lus par `batch_elements` (pour qui ne tient que le lot).
  - `display_title(identity) -> str` — Le titre à afficher : le titre de l'identité, sinon le numéro (« Lot #12 »).
  - `label_of(batch) -> str` — Le nom donné à la main à ce lot, ou ''.
  - `rename(batch, label: str) -> str` — Donne (ou efface, `label` vide) le nom d'un lot. Rend le nom retenu ('' = effacé).
  - `forget(batch) -> int` — Le nom part avec le lot (appelé par la suppression du lot, comme `batch_settings.forget`).

### Import par lot

Parsing des fichiers batch (txt/csv/pdf/docx) et cycle de vie du lot. Depuis le 2026-10-20 : `parse_batch_lines` (les lignes normalisées, toutes familles) et `line_to_ports` (une ligne rangée dans les PORTS d'un nœud : colonne au nom d'un port, rôles `-i`/`-p`/`-r` en alias, refus nommé) — lus par le Studio. Depuis le 2026-11-02 : le gabarit téléchargeable de chaque app servi par `batch_template_response` (formats lus à la déclaration), le rangement des orphelins et la file aux deux formes de rattachement (FK directe comprise), la file listée par `listable_by`. Depuis le 2026-11-06 : les FICHIERS d'une ligne (`-r`) reçus comme sur la card — `line_file_ports` (le port de leur nature), `line_file_inputs` (désignés, ou adresse vers la source `WAMA_INGEST`), `attach_line_inputs` ; imager, synthesizer, composer, avatarizer. Depuis le 2026-12-04 : les RÉGLAGES d'une ligne (`line_settings`, `line_post`, `born_lines`), au schéma de l'app — six apps et le générateur les perdaient. Depuis le 2026-12-15 : les FORMATS d'un lot déclarés une fois (`SUPPORTED_BATCH_EXTENSIONS`), lus par toutes les voies (onglet « Fichier de lot », détection au dépôt par `WAMA_LOT_FORMATS`, « Envoyer vers », vues, catalogue) ; l'imager lit ses lignes par `parse_batch_lines` (son lecteur propre et sa syntaxe JSON/YAML retirés, R299)

- **Domicile** : `wama/common/utils/batch_parsers.py` · **doc** : [docs/construction/ui/BATCH_FORMAT.md](../construction/ui/BATCH_FORMAT.md)
- **Module** : WAMA Common — Batch file parsers
- **API publique** (31) :
  - `batch_file_refusal(filename: str) -> str` — Le motif de refus d'un fichier de lot, ou '' s'il est d'un format de lot.
  - `parse_batch_file_from_request(request, parser: Optional[Callable]=None) -> Tuple[List[Dict], List[str]]` — Extract batch_file from request.FILES, validate extension, parse it, clean up.
  - `add_filename_to_items(items: List[Dict]) -> List[Dict]` — Add a 'filename' key to each item dict derived from item['path'].
  - `batch_media_list_preview_response(request, item_enricher: Optional[Callable]=None)` — Standard batch_preview view helper for Type A apps (media_list).
  - `extract_batch_file_text(file_path: str) -> str` — Read and return the raw text from a batch file — one of the batch file formats
  - `parse_media_list_batch(file_path: str) -> Tuple[List[Dict], List[str]]` — Parse a batch file containing one media path or URL per line.
  - `ligne_est_une_reference(ligne: str) -> bool` — Cette ligne DÉSIGNE-T-ELLE un fichier (URL ou chemin) ? — critère structurel.
  - `parse_composer_batch(file_path: str, default_model: str='musicgen-small', default_duration: float=10.0) -> Tuple[List[Dict], List[str]]` — Parse a Composer batch file (pipe-separated).
  - `parse_unified_batch_line(line: str) -> Optional[Dict]` — Parse une ligne à balises → ``{input, prompt, reference, output, options{}}``.
  - `is_unified_batch_text(text: str) -> bool` — True si le fichier utilise le format à balises (1ʳᵉ ligne utile commence par une balise).
  - `parse_structured_batch_text(text: str) -> Tuple[List[Dict], List[str]]` — Parse un batch STRUCTURÉ (CSV à en-têtes OU balises) → items normalisés.
  - `parse_unified_batch(file_path: str) -> Tuple[List[Dict], List[str]]` — Parse un fichier batch structuré → liste d'items normalisés.
  - `parse_batch_lines(text: str, plain_as: str='input') -> Tuple[List[Dict], List[str]]` — Les LIGNES d'un fichier de lot, quelle que soit sa famille, sous la forme normalisée des
  - `line_to_ports(line: Dict, ports: List[Dict]) -> Tuple[Dict, Dict]` — Une ligne de lot rangée dans les PORTS d'un nœud — `({port: valeur}, réglages)`.
  - `line_settings(line, schema, warnings=None) -> Dict` — Les RÉGLAGES qu'une ligne de lot porte (`--clé valeur`, une colonne), sous leur nom de SCHÉMA —
  - `judged_line_settings(line, schema, warnings=None) -> Dict` — `line_settings`, jugés par la porte commune : lève `SettingsRefused` — ce qu'un APERÇU de lot dit
  - `line_post(post, line, schema, warnings=None) -> Dict` — Ce qu'une ligne POSTE pour l'élément qu'elle crée : les réglages du lot, et par-dessus les siens
  - `class NoLineRetained(SettingsRefused)` — Toutes les lignes d'un lot ont été écartées : rien n'est créé, et la réponse dit le motif de
  - `born_lines(lines, post, schema, born, warnings) -> List[Tuple[Dict, Dict]]` — `[(ligne, colonnes de réglage)]` — chaque ligne jugée AVANT que rien ne soit créé. `born(posté,
  - `line_set_aside(warnings, line_num, refusal) -> None` — Dit qu'une ligne de lot est ÉCARTÉE et pourquoi — la même phrase dans une app (`born_lines`) et
  - `line_file_ports(app_id, line) -> Dict[str, str]` — Les FICHIERS qu'une ligne de lot donne à un élément de `app_id`, rangés dans ses PORTS —
  - `line_file_inputs(user, app_id, files: Dict[str, str], fields: Dict[str, str]=None, *, model)` — Les fichiers d'une ligne (`line_file_ports`) REÇUS comme sur la card — `({champ: entrée
  - `attach_line_inputs(instance, received: Dict, remote: Dict)` — Pose sur l'élément CRÉÉ ce qu'a rendu `line_file_inputs` : chaque fichier reçu dans son champ
  - `is_csv_header_batch(text: str) -> bool` — True si la 1ʳᵉ ligne utile est un en-tête tableur (délimiteur , ; | ou tab)
  - `parse_csv_header_batch(text: str) -> Tuple[List[Dict], List[str]]` — Parse un tableur à en-têtes (délimiteur sniffé) → items normalisés (clés des balises).
  - `is_structured_batch_text(text: str) -> bool` — True si le texte est un batch structuré (CSV à en-têtes OU balises).
  - `build_batch_template(fields, example, *, app_label='', positional=True, notes=())` — Génère le TEMPLATE batch d'une app depuis sa DÉCLARATION de champs (A5-23).
  - `accepted_formats_note(app, domain=None) -> str` — « Formats acceptés : … » — les extensions que l'app DÉCLARE (`input_extensions` du
  - `batch_template_response(app_id, fields, example, *, label='', positional=True, notes=(), app=None, domain=None)` — La RÉPONSE de la vue `batch_template` d'une app : le gabarit de `build_batch_template`,
  - `apply_indexed_output_names(tasks, source_name, default_ext, *, key='output_filename')` — Nomme les sorties manquantes : ``<stem_du_fichier_batch>_<NN>.<ext>``.

### Intégrité des médias

Audit MESURÉ de `media/` en 4 états : RÉFÉRENCÉ (une ligne de base pointe dessus), orphelin, RÉSIDU DE TEST, et RÉFÉRENCÉ MAIS ABSENT — ce dernier étant celui que personne ne voyait : au 2026-08-25, **33 lignes de base pointent vers des fichiers inexistants**, et un téléchargement ou un aperçu y échoue sans rien dire. Signale aussi les fichiers ÉGARÉS hors des emplacements légitimes. ⚠⚠ La méthode exige DEUX signaux indépendants, jamais le nom seul : « orphelin » seul désignait 3447 fichiers sur 3779 (les sorties de workers ne passent pas par un FileField), et le nom seul aurait emporté le dépôt manuel d'une utilisatrice. ⚠ Un kind de manifeste `media` a été ÉCARTÉ : `manifests/` est versionné alors que `media/` porte des données personnelles, et un export serait périmé au moindre dépôt — un contrôle toujours rouge ne protège plus rien

- **Domicile** : `wama/common/management/commands/check_media_integrity.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Audit MESURÉ de `media/` — les fichiers sont-ils à leur place, et rien n'a-t-il survécu ?
- **API publique** (3) :
  - `measure(root: Path) -> dict` — Les comptes de l'audit, sans rien afficher — lus par la commande ET par le contrôle
  - `over_budget(counts: dict) -> list` — Les dépassements de budget, en phrases ; liste vide = dans les clous.
  - `class Command(BaseCommand)`

### Manipulation directe de la file

Endpoints génériques : sortir une card d'un batch, réordonner DANS un lot, ordonner la FILE (`reorder_queue`, 2026-09-04), déplacer, FUSIONNER (`merge`) et consolider. ⚠ `merge` ≠ `consolidate` : le premier fusionne en UN lot et REFUSE si les natures ne cohabitent pas (geste du drag&drop, on a visé une card) ; le second RANGE par nature en N lots. La nature est déclarée UNE fois (`group_key`) et la fabrique INSCRIT le regroupement à l'arrivée de son modèle : `consolidate_arrival`, appelé par tout chemin d'arrivée (dépôt de N fichiers, import du gestionnaire de fichiers, fichier de lot, lot du Studio, et depuis le 2026-11-17 l'outil d'ajout de l'assistant qui reçoit N fichiers de travail — `tool_api.arrival_arguments`, lus au contrat port → argument du Studio ; un port y prend plusieurs fichiers quand son jeton déclare `multi`, comme l'`input` de la card, 2026-11-18) — aucune app ne le redéfinit depuis le 2026-10-16 (tests_arrival_consolidation)

- **Domicile** : `wama/common/utils/queue_manipulation.py` · **doc** : [docs/construction/ui/CARD_DESIGN.md §3bis](../construction/ui/CARD_DESIGN.md)
- **Module** : WAMA Common — Manipulation DIRECTE de la file (CARD_DESIGN §3bis) : vues génériques.
- **API publique** (4) :
  - `consolidate_arrival(work_model, ids, user) -> list` — Range des éléments arrivés ENSEMBLE (un dépôt, un import, un fichier de lot) : un lot PAR
  - `ids_from_request(request)` — Identifiants postés — quelle que soit la FORME de la requête.
  - `make_queue_manipulation_views(*, work_model, batch_model, item_model, fk_name, get_user, item_extra=None, batch_extra=None, group_key=None)` — Retourne {'remove_from_batch', 'reorder', 'reorder_queue', 'move_to_batch',
  - `make_queue_manipulation_views_direct(*, work_model, batch_model, batch_fk='batch', row_field='batch_row_index', get_user, batch_extra=None, group_key=None)` — Variante FK-DIRECTE de ``make_queue_manipulation_views`` — pour les apps dont

### Nom du fichier de sortie

Une règle unique pour les 8 apps à liaison PRÉCOCE, en deux familles : entrée FICHIER → `<stem>_<process>_<modèle>[_<i>]<ext>` (l'utilisateur retrouve SON nom, augmenté de ce qu'on lui a fait et avec quoi) ; entrée PROMPT → `<process><id>_<modèle>[_<i>]<ext>` (l'identifiant de card remplace le nom absent et garantit l'unicité dans un `output/` PLAT). Le suffixe `_<i>` n'apparaît QUE si la card produit plusieurs fichiers — cas réel : `imager.num_images` va de 1 à 4. ⚠ Le mot de process est DÉCLARÉ (`APP_CATALOG['output_tag']`), plus écrit en dur dans chaque tâche (`blurred`, `enhanced`, `gen`… étaient invisibles à tout relevé et impossibles à changer sans toucher chaque app). ⚠ `output/` reste PLAT : c'est le NOM qui porte l'unicité, pas un sous-dossier par card — ce dernier est précisément ce qui a été démonté le 2026-08-25 (`job_<id>/`, 1,7 Go)

- **Domicile** : `wama/common/utils/output_naming.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Nom du fichier de SORTIE — une règle unique pour toutes les apps.
- **API publique** (4) :
  - `user_file_name(name: str, default: str='fichier') -> str` — Un nom D'ORIGINE donné à un fichier qu'on rend à l'utilisateur (une entrée d'archive) : la
  - `free_name(folder, name: str, yields=None) -> str` — `name` s'il est libre dans `folder`, sinon le premier ` (1)`, ` (2)`… avant l'extension : un
  - `output_tag(app: str) -> str` — Mot de process de l'app : déclaré dans `APP_CATALOG`, sinon table de repli, sinon l'app.
  - `compose_output_name(*, app: str, model: str='', ext: str='', source_name: str='', item_id=None, index: int=None, total: int=1, nature: str='') -> str` — Compose le nom du fichier de sortie. Rend un NOM, jamais un chemin.

### Notifications

notify_job_end() — LA fin d'un traitement (squelette de tâche) : e-mail (notify_job) et notification DANS WAMA au propriétaire selon ses préférences, puis aux collaborateurs ; la notification DÉSIGNE son élément (app + type + id), ce que relève la passerelle pour poster la fin dans le fil d'origine (2026-10-06) ; notify_in_app() — DANS WAMA (badge de l'en-tête, page /common/notifications/, lu / non lu) ; notify_in_app_grouped() — UNE notification non lue par compte et par type, mise à jour tant qu'elle attend (une file qui grossit ou se vide : « 4 souvenirs à valider », close quand il n'en reste aucun, 2026-12-02) ; SOUND_BY_KIND — les types qui SONNENT dans la page (fin de traitement), selon le réglage « Son dans WAMA » du profil ; notify_admins() — les deux canaux vers les administrateurs (mort d'un worker)

- **Domicile** : `wama/common/utils/notifications.py` · **doc** : [docs/construction/exploitation/WAMA_COLLABORATION.md](../construction/exploitation/WAMA_COLLABORATION.md)
- **Module** : Notifications utilisateur (email) — brique commune, métadonnée/préférence-driven.
- **API publique** (19) :
  - `notify_emails(recipients, subject, body, html=None)` — Envoie un email à une liste d'ADRESSES (pas forcément des Users) — ex. modérateurs.
  - `notify_user(user, subject, body, html=None)` — Envoie un email à l'utilisateur si une adresse est disponible. Fail-safe (jamais d'exception).
  - `class NotificationFamily` — Une FAMILLE de notifications : ce qu'elle regroupe (ses types, `Notification.kind`) et le
  - `family_email_mode(kind: str='', *, family: str='') -> int` — Ce que la famille de `kind` (ou `family`) fait par e-mail — un `EMAIL_MODES` : le réglage
  - `family_sends_email(kind: str='', *, family: str='') -> bool` — La famille de `kind` (ou `family`) envoie-t-elle l'e-mail AUSSITÔT ? (l'exploitation, qui part
  - `email_mode(user, kind: str) -> str` — Comment `user` reçoit par e-mail une notification de type `kind` : `'now'` (aussitôt),
  - `wants_email(user, kind: str) -> bool` — `user` reçoit-il AUSSITÔT par e-mail une notification de type `kind` ? (`email_mode`)
  - `digest_entries(user, now=None) -> list` — Les notifications qui entrent dans le résumé du jour de `user` (les plus anciennes d'abord).
  - `digest_text(user, entries) -> str` — Le corps du résumé : les notifications rangées par famille, chacune avec son lien.
  - `send_daily_digests(now=None, *, force=False) -> dict` — Envoie le résumé du jour à chaque personne qui en a un — une fois par jour, au premier passage
  - `notification_sound(notification, user) -> str` — Le son d'une notification pour cet utilisateur : `'done'`, `'failed'`, ou `''` (muette —
  - `notify_in_app(users, kind, title, body='', url='', *, app='', item=None, object_type='', object_id='', emailed: bool=False)` — Crée une notification DANS WAMA pour chaque utilisateur (`common.Notification`, badge de
  - `notify_in_app_grouped(users, kind, title, body='', url='', *, create: bool=True, **element) -> int` — UNE notification NON LUE par destinataire et par type : la suivante la MET À JOUR (titre,
  - `infrastructure_admins()` — Les comptes qui administrent l'infrastructure : ceux qui GÈRENT le model manager (même
  - `staff_emails(audiences=('admin', 'dev'))` — Adresses d'envoi pour une ou plusieurs audiences du staff : l'adresse FONCTIONNELLE
  - `notify_admins(kind, subject, body, url='', audiences=('admin', 'dev'))` — Prévient le staff technique DANS WAMA (chaque compte qui administre l'infrastructure, du
  - `notify_job_collaborators(item, app_label, item_name, success, detail='', app_id='')` — La fin d'un traitement, aussi pour ceux qui COLLABORENT sur l'élément (E3, décision de
  - `notify_job_end(item, app_id, app_label, item_name, success, detail='', *, user=None)` — LA fin d'un traitement — le point unique des tâches (squelette commun, signal de l'imager).
  - `notify_job(user, app_label, item_name, success, detail='', url='')` — Notifie la fin (ou l'échec) d'un traitement, en respectant les préférences du profil.

### Ordre MANUEL de la file

Position de l'entrée de file décidée par l'utilisateur (`QueueOrderMixin.queue_index`, 13 modèles de batch) + 6ᵉ tri « Manuel » — le SEUL tri qui LIT une colonne au lieu de la calculer. `queue_index == 0` = jamais ordonné à la main, et passe EN TÊTE par récence : une file jamais manipulée s'affiche comme en tri `recent`, et un import arrivé après un classement manuel apparaît en haut au lieu de se noyer dans un ordre qu'il n'a pas connu. `reorder_queue` écrit 1..N. L'ordre des cards DANS un lot (2026-11-08) : `batch_common.set_batch_order`, lu par la vue `reorder` des deux fabriques de `queue_manipulation` et par `batch_identity.order_by_read_pages` (les pages d'une partition rangées seules par le numéro de page lu, spec `content_page`)

- **Domicile** : `wama/common/models.py` · **doc** : [docs/construction/ui/CARD_DESIGN.md §3bis](../construction/ui/CARD_DESIGN.md)
- **Module** : Briques de modèles COMMUNES (cf. BATCH_MODEL_AUDIT.md).
- **API publique** (68) :
  - `job_status_values() -> list` — Les VALEURS des cinq états de FILE, dans l'ordre du vocabulaire.
  - `normalize_job_status(value) -> str` — Un état QUELCONQUE (base, JSON, littéral d'app) → le vocabulaire commun.
  - `class ProcessingTimeMixin(models.Model)` — Durée RÉELLE de traitement, en secondes. Le worker la CALCULE déjà (il la passe au learner
  - `class MediaDurationMixin` — `duration_display` d'un élément qui porte la durée de son média en secondes (`duration`) :
  - `class NativeOutputsMixin(models.Model)` — Les fichiers D'ORIGINE d'une card dont les réglages de sortie transforment le rendu
  - `class KeptOutputsMixin(models.Model)` — Les fichiers des VERSIONS d'une card — ses sorties telles qu'une version les a gardées, pour
  - `class DerivedCardMixin(models.Model)` — Une card NÉE d'une autre — un résultat d'une card devenu l'entrée d'une card sœur, dans le
  - `class QueueOrderMixin(models.Model)` — Position MANUELLE de l'entrée dans la file (CARD_DESIGN §3bis — manipulation directe).
  - `class BatchMixin` — Sémantique + cycle de fichiers communs aux modèles Batch (tout est batch ; unitaire = card unique).
  - `class OrgUnit(models.Model)` — Unité organisationnelle = nœud de l'arbre institut/université → département →
  - `class Project(models.Model)` — Projet de recherche = groupe de collaboration EXPLICITE qui peut TRAVERSER l'arbre
  - `class ProjectMembership(models.Model)` — Adhésion d'un utilisateur à un projet, avec son rôle et son org (traçabilité
  - `user_projects(user)` — Ids des projets dont l'utilisateur est membre (tous rôles).
  - `user_scope_org_ids(user)` — Ensemble des OrgUnit ids « couvrant » l'utilisateur : ses unités de rattachement
  - `profile_org_codes(prof)` — Le code d'annuaire qui RATTACHE un profil : son unité PRINCIPALE, et elle seule — la règle
  - `class ElementPreference(models.Model)` — ABONNEMENT d'un utilisateur à un élément de catalogue (app, modèle, fonction, skill…).
  - `class UserAppSetting(models.Model)` — RÉGLAGE GLOBAL d'un utilisateur pour une app — DURABLE (brique `utils/user_settings.py`).
  - `class Notification(models.Model)` — Notification DANS WAMA — la brique de `WAMA_COLLABORATION.md §2.3` : destinataire, type
  - `class ScopedVisibility(models.Model)` — Mixin ABSTRAIT : visibilité par scope (privé / PROJET / unité org / public).
  - `owner_field_of(model) -> str` — Le champ qui nomme le PROPRIÉTAIRE d'un élément partageable : `user` pour un élément de travail
  - `owner_id_of(obj)` — L'identifiant du propriétaire de `obj` (`owner_field_of`), None pour un élément système.
  - `scoped_visible_q(user, owner_field='user', model=None)` — `Q` filtrant les objets ScopedVisibility visibles pour `user` : les siens + les
  - `scope_branches(user, owner_field='user', model=None) -> dict` — Les BRANCHES du filtre commun, une par niveau — `public`, `owner` (les siens), `unit`,
  - `catalogue_visible_q(user, owner_field='owner', model=None)` — `Q` des éléments d'un CATALOGUE (modèles, puis librairies, fonctions…) que `user` voit
  - `scope_ids(obj) -> tuple` — `(id d'unité, id de projet)` de la portée d'une ligne, `None` pour l'absent — un code qu'aucune
  - `scope_values(model, unit_id=None, project_id=None) -> dict` — Les champs à ÉCRIRE pour poser la portée `(unit_id, project_id)` sur une ligne de `model` :
  - `scope_relations(model) -> list` — Les champs de portée d'un modèle qu'un `select_related` peut suivre (aucun sur un manifeste).
  - `class ShareConsent(models.Model)` — Le CONSENTEMENT donné en partageant un élément qui porte une PERSONNE — et son retrait.
  - `class ReceivedEntry(models.Model)` — Le RANGEMENT, chez le destinataire, d'une entrée de file qu'on lui a partagée (2026-10-02).
  - `class ObjectGrant(models.Model)` — Un DROIT sur une instance — et la DEMANDE de ce droit : la même ligne (2026-10-03).
  - `class ReleasedFile(models.Model)` — Un fichier que plus aucune card n'appelle — GARDÉ, l'utilisateur prévenu (2026-09-30).
  - `class LightenedInput(models.Model)` — Une ENTRÉE de card dont la copie n'est plus dans WAMA, mais dans le dossier connecté (2026-12-04) —
  - `class PromptScoped(models.Model)` — Modèle portant un prompt utilisateur TRAITÉ par la PromptPipeline (enrichissement).
  - `class ScopedQuerySet(models.QuerySet)` — QuerySet des modèles `ScopedVisibility` : expose `visible_to(user)`.
  - `class ScopedManager(models.Manager.from_queryset(ScopedQuerySet))` — Manager par défaut des modèles partageables.
  - `class UserFunction(ScopedVisibility)` — Fonction de traitement CRÉÉE PAR UN UTILISATEUR (WAMA Data), stockée en BDD, avec
  - `class UserTheme(ScopedVisibility)` — Un thème tiré d'une CHARTE graphique (PDF) — pour un labo, une équipe, un établissement
  - `class PageLayout(ScopedVisibility)` — L'AGENCEMENT d'une page (`WAMA_VOLETS §3-ter`, décidé le 2026-12-06 par Fabien : le niveau
  - `class Binder(ScopedVisibility)` — Un CLASSEUR (`WAMA_COLLABORATION §4.9`, décisions de Fabien des 2026-12-21 et 2026-12-24) : il
  - `class BinderEntry(models.Model)` — L'APPARTENANCE d'un élément à un classeur — un lien, jamais un stockage ni un droit : classer
  - `class PromptSkill(ScopedVisibility)` — Un SKILL de prompt qui a un AUTEUR (`ROADMAP §29`, décision de Fabien du 2026-10-20 :
  - `class Pronunciation(ScopedVisibility)` — Comment la VOIX dit un terme — une entrée du lexique de prononciation qui a un AUTEUR
  - `class Manifest(models.Model)` — Store des MANIFESTES (union discriminée par `manifest_kind`) — cf. WAMA_MANIFEST_SPEC.md.
  - `class Library(models.Model)` — Registre des librairies externes — **NÉ de la projection** du manifeste `library`.
  - `class RunOutcome(models.Model)` — Journal des FAITS observés sur un résultat produit — préalable de toute auto-amélioration
  - `class ItemRevision(models.Model)` — Une RÉVISION d'un élément : la trace de l'état que lui a donné un résultat produit — marche 8a
  - `class ProcessRun(models.Model)` — La LIGNE D'EXÉCUTION d'un process : « tel process, pour telle card, dans tel état » —
  - `class BatchSettings(models.Model)` — Les réglages de RÉFÉRENCE d'un lot — ce que la card mère tient (`MODES_QUEUE_UX §5ter`,
  - `class BatchLabel(models.Model)` — Le NOM qu'un utilisateur donne à un lot (2026-10-19, demande de Fabien) — il prime sur le
  - `class BatchActivity(models.Model)` — Les cards qu'un LOT laisse de côté — ses membres DÉSACTIVÉS (2026-12-20, décision de Fabien :
  - `class PipelineExtension(models.Model)` — Ce qu'une CARD AJOUTE à son pipeline déclaré — `WAMA_APP_GENERATION_ROUTE §10.6` 3.2bis,
  - `class SettingTrack(models.Model)` — La PISTE d'un réglage d'une card : ses IMAGES CLÉS (`WAMA_APP_GENERATION_ROUTE §10.7.15` ①,
  - `class CardGesture(models.Model)` — Un GESTE de l'HISTORIQUE d'une card (`WAMA_COLLABORATION §7.0bis`, décisions de Fabien du
  - `class ResultEvaluation(models.Model)` — La MESURE d'un résultat contre sa référence — chaînon ⑥ de `WAMA_QUALITE.md §5`, et la matière
  - `class TextProposal(models.Model)` — Une PROPOSITION de modification d'un texte : un passage, ce qui le remplacerait, pourquoi — la
  - `class ScheduledAction(models.Model)` — Une action PROGRAMMÉE — le QUAND du calendrier, la seule table neuve de son plan
  - `class CalendarFeed(models.Model)` — Jeton d'ABONNEMENT au calendrier `.ics` d'un utilisateur (`WAMA_MEMORY §9bis.1`).
  - `class Embedded(models.Model)` — Socle vectoriel commun au souvenir et au fragment. ABSTRAIT — aucune table.
  - `class MemoryItem(Embedded, ScopedVisibility)` — LE SOUVENIR — un fait, un événement ou une procédure. NON re-dérivable.
  - `class RagChunk(Embedded, ScopedVisibility)` — LE FRAGMENT — un morceau d'un document source. RE-DÉRIVABLE : la source fait foi, donc une
  - `class RagDocument(ScopedVisibility)` — UN document du RAG de son auteur — l'ANCRE de son partage (2026-12-01).
  - `class MediaVector(models.Model)` — Le vecteur d'UNE image portée par un élément de file — la recherche de la file par CONTENU
  - `class Conversation(ScopedVisibility)` — Un fil de dialogue avec l'assistant, quelle que soit la surface qui le porte.
  - `class ConversationTurn(models.Model)` — Un tour de conversation — ce que l'utilisateur a dit, ou ce que l'assistant a répondu.
  - `class InputProvenance(models.Model)` — D'OÙ vient le fichier d'entrée d'un élément — le LIEN qui manquait.
  - `class LineageLink(models.Model)` — La FILIATION : « ceci est issu de cela », écrit au geste qui le produit (`ROUTE §10.7.17`,
  - `element_input_upload_to(instance, filename)` — Où se range un fichier TÉLÉVERSÉ sur un port sans colonne : le dossier d'entrée de l'app de
  - `class ElementInput(models.Model)` — La VALEUR d'un port d'entrée d'une card, quand aucune colonne ne la garde — la table commune

### Plan d'exécution d'un lot et ordonnanceur (commun / varie, cycles de lot)

Ce qu'un lot jouera, DÉDUIT des déclarations : une étape est COMMUNE aux cards quand aucun réglage qui diffère entre elles ne la périme (`watched_of`, son interrupteur, le modèle de la card qu'elle emploie), ni elle ni son amont, et qu'elle a lieu sur toutes ; sinon elle VARIE (`compute`, montré par étape sur la bande « Étapes du lot », `batch_process_rows`). Et dans quel ORDRE : par CYCLES DE LOT (`Round`, `optimized`) — un modèle joue toutes les étapes qui lui reviennent avant qu'un autre ne le remplace, les étapes consécutives d'une card d'un même modèle d'affilée —, à côté de l'ordre séquentiel (`sequential`) et du gain de l'un sur l'autre (`gain` : les changements de modèle, `eta_estimator.switch_seconds`). Le modèle d'une étape est celui que le lancement a retenu ou que la card désigne ; en mode optimisé, l'ordonnanceur TIRE celui d'une card ouverte avant de grouper, UNE fois pour son lancement (`task_skeleton.launch_fact`, `auto_model.launch_key`), et la card joue ce tirage ; un « auto » que seul l'appel tranche (détecteur, prévision qui se tait) reste à sa place. L'ORDONNANCEUR s'exécute DANS le squelette : avant chaque étape, une card CÈDE quand son cycle n'est pas venu (`must_yield`, `yield_card` : en attente, sans finir) ; à chaque issue, `card_issue` lance le passage suivant d'une répétition et réveille les cards dont le tour est venu, par le message d'une re-livraison. Aucun état à lui : il recalcule depuis les lignes du plan, l'état des cards et leur mémoire de lancement. Le MODE voyage avec le geste du ▶ du lot (`gesture`, `note_gesture`, `retain_gesture` : séquentiel, optimisé, AUTO) ; AUTO se tranche une fois pour le geste (`decide_auto`) contre deux SEUILS du registre des limites (`accounts.limits`, `batch_gain_share`, `batch_gain_minutes`) ; `set_mode` le défait ; une card qui quitte son lot hors de sa tâche (arrêt, réconciliation) le lui dit (`card_left`), une cession dont la mémoire est perdue se réconcilie (`wait_lost`). Le LOT RÉPÉTÉ : le passage est une unité du lot — à chaque issue (`repetition_issue`), une répétition dont plus aucune card n'est en vol lance le passage suivant de toutes ses cards d'un geste (`_next_pass`), chaque passage gardé en version sur demande (`_keep_pass`), son compte DURABLE écrit dans le fait `produit` auquel la révision se rattache (`pass_detail`, `_counted_passes` : il lit aussi les révisions) ; une répétition restée sans issue reprend au chargement de la file (`resume_repetitions`). Le PLAN D'ESSAIS (marche 7, 2026-12-21) : une card qui tient un réglage en plusieurs valeurs joue l'amont commun, dérive ses VARIATIONS, leur prête cet amont et les lance (`await_variations`), puis cède jusqu'à l'issue de la dernière (`_wake_source`) ; le process qui les FUSIONNE (`ProcessSpec.fuses_variations`) ferme ce qui varie — lui et son aval sont joués par la source (`variation_steps`), sur ses membres actifs et réussis, la variation trop isolée écartée à 2 écarts-types (`fusion_members`, `wama_data/functions/fusion/versions`). ✅ marches 2, 3a, 3b (2026-12-13), 4 et 5 (2026-12-14 : modes, AUTO, seuils, issues manquantes ; lot répété) ; 🔄 marche 7 (plan d'essais, paliers 1-4, 2026-12-21). CE QUE LE LOT DIT (marche 6, 2026-12-24) : `lot_progress` recalcule à chaque lecture, sans tirer de modèle ni rien écrire, son ordre et ce qu'AUTO a pesé, le cycle en cours, les cards qui attendent, le passage d'une répétition et les cards qui l'ont quittée ; une adresse commune du lot le sert et le bascule (`common:api_batch_order`, outil `set_batch_order`), la card mère l'écrit sous elle et offre le choix du mode accolé à son ▶ (`mode_choices`, `queue-actions.js`) ; AUTO est le défaut du ▶ d'un lot. Le VOLET du lot sélectionné redit cet ordre et sa bascule (2026-12-24) : un miroir de la ligne de la card mère, tenu par la brique qui la lit (`mirrorBatchOrder`) — une lecture, deux vues ; l'aperçu d'une card avance à chaque fin d'étape (mécanisme `preview`, face `latest`)

- **Domicile** : `wama/common/services/batch_plan.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Le PLAN D'EXÉCUTION d'un lot et son ORDONNANCEUR — `WAMA_APP_GENERATION_ROUTE §10.6` 4.5 (décisions de Fabien du 2026-12-10 au 2026-12-13).
- **API publique** (48) :
  - `class LotStep` — Une ÉTAPE DU LOT : UN process, sur les cards où il a lieu, rangées par modèle.
  - `varying(values: list) -> set` — Les réglages dont la valeur DIFFÈRE entre les cards — `values` : un `{réglage: valeur}` par
  - `varies_because(pipeline, changed, model_varies: bool) -> dict` — `{étape: (ce qui la fait varier, …)}` — LA règle de ce qui varie (`WAMA_QUALITE §10.12.1`) :
  - `compute(pipeline, elements, values: list, models: list) -> list` — Les étapes du lot, en `LotStep` dans l'ordre du pipeline. `elements` : les cards ACTIVES du
  - `plan_for(elements) -> list` — Les étapes d'un lot à partir de ses cards : le pipeline, les réglages (`settings_snapshot`,
  - `describe(step, app: str, element=None) -> str` — Ce que l'infobulle d'une étape du lot dit du plan : « commune aux cards », ou « varie :
  - `summary(steps) -> str` — Les étapes du lot en une ligne, ce que la card du lot montre : « Nivellement → Transcription
  - `class CardStep` — Une étape qu'une card du lot doit encore jouer dans son lancement.
  - `class Round` — Un CYCLE DE LOT : UN modèle sur toutes les étapes qui lui reviennent — pour chaque card, ses
  - `segments(steps) -> list` — Les étapes d'UNE card coupées là où le modèle change : `[(modèle, (CardStep, …)), …]`. Une
  - `sequential(cards) -> list` — L'ordre SÉQUENTIEL — celui d'aujourd'hui : chaque card de bout en bout, dans l'ordre du lot.
  - `optimized(cards, loaded=None) -> list` — L'ordre par CYCLES DE LOT. `cards` : `[(card, [CardStep, …]), …]` dans l'ordre du lot ;
  - `switch_cost(rounds, loaded=None, cost=None) -> float` — Ce que coûtent les changements de modèle d'un ordre, en secondes : à chaque cycle d'un AUTRE
  - `gain(cards, loaded=None, cost=None) -> dict` — Les deux ordres d'un lot et le gain de l'un sur l'autre : `sequential_s` et `optimized_s`
  - `launch_facts(app_id: str, card) -> dict` — La mémoire du lancement EN COURS d'une card : ses faits quand elle appartient à la tâche
  - `step_model(pipeline, spec, card, facts: dict, *, app_id: str='', card_model=None)` — La clé de catalogue du modèle que l'étape `spec` charge pour `card`, CONNUE avant qu'elle
  - `card_steps(pipeline, card, facts: dict, *, app_id: str='', card_model=None) -> list` — Les étapes que `card` doit encore jouer dans son lancement en cours, dans l'ordre — celles
  - `lot_cards(item) -> list` — Les cards du lot de `item` (lui compris ; une card sans lot est un lot d'un), fraîches.
  - `lot_state(item, app_id: str, card_model=None, *, draw: bool=True) -> tuple` — `(cards, chargé)` : les cards du lot de `item` dont un lancement est OUVERT (actives),
  - `waiting_message(rounds, position: int) -> str` — Ce que dit une card qui attend son cycle de lot : « En attente dans le lot : cycle de lot 2
  - `must_yield(item, app_id: str, next_step: str, card_model=None) -> str` — La card `item` doit-elle CÉDER avant son étape `next_step` — appartient-elle à un cycle de
  - `yield_card(task, ctx, item, *, error_field: str, message: str, queue: str='') -> bool` — La card CÈDE à la frontière de deux étapes : en attente (`AWAITING_RESOURCES`), le message
  - `card_issue(item, app_id: str, outcome: str, card_model=None) -> str` — L'ISSUE d'une card — appelée par le squelette une fois par livraison qui s'achève :
  - `retake_failures(item, app_id: str, outcome: str) -> list` — La REPRISE DES ÉCHECS en fin de passe d'un LOT (décision 3 de Fabien, 2026-12-25 : « à la fin,
  - `mode_asked(value) -> str` — Le mode que demande `value` (un champ du geste qui lance) ; '' → AUTO, le défaut du ▶ d'un
  - `gesture(mode: str, user) -> dict` — Le GESTE d'un clic qui lance des cards : son mode, un id partagé par toutes, le compte qui
  - `gesture_sent(chosen) -> None` — Le geste a lancé TOUTES ses cards (appelé par la vue après sa boucle) : AUTO peut trancher.
  - `note_gesture(model, pk, chosen) -> None` — Le geste qui lance la card, noté pour sa tâche (`process_control.begin_processing`, sous son
  - `retain_gesture(app_id: str, item, launch: str) -> None` — À la PREMIÈRE livraison d'une card (`run_item_task`), le geste noté entre dans la mémoire de
  - `thresholds(user_id) -> tuple` — `(part en %, minutes)` : les SEUILS de l'ordre optimisé qui valent pour ce compte — la règle
  - `auto_decision(estimate: dict, share_pct: int, minutes: int) -> dict` — Ce qu'AUTO décide d'un gain estimé (`gain`) : l'ordre optimisé quand le gain atteint la part
  - `decide_auto(item, app_id: str, card_model=None, facts: dict=None) -> str` — AUTO tranché UNE fois pour le geste qui a lancé `item`, une fois toutes ses cards lancées
  - `set_mode(item, app_id: str, mode: str) -> int` — BASCULE le mode d'un lot qui tourne — « se défait en un clic » : chaque card du lot dont un
  - `card_left(item, stopped: bool=False) -> None` — Une card QUITTE son lancement hors de sa tâche — arrêtée (`process_control.stop_instance`),
  - `wait_lost(item, error_field: str='error_message') -> bool` — Une card qui a CÉDÉ dans son lot (`AWAITING_RESOURCES`, le message `WAITING_PREFIX` écrit en
  - `variation_steps(pipeline, item) -> set` — Les étapes que les VARIATIONS de `item` jouent à sa place : celles que la règle du lot fait
  - `await_variations(item, app_id: str, pipeline, launch: str) -> str` — La source `item` a joué son amont commun : ses VARIATIONS jouent le reste. À son premier appel
  - `variations_of(source) -> list` — Les VARIATIONS ACTIVES de `source` (rôle `variation:`, `derived_cards.role_kind`), dans
  - `fusion_members(source, surface: str) -> dict` — Ce que la FUSION de `source` lit (`WAMA_QUALITE §10.12.1` points 6-7, palier 4) : ses variations
  - `stop_variations(source, **stop) -> int` — La source arrêtée arrête ses VARIATIONS en cours (`WAMA_QUALITE §10.12.1` point 6) — par le même
  - `repetition(passes: int, user, mode: str, keep: bool)` — Le PREMIER passage d'une répétition que lance un geste (`passes` passages), ou None pour un seul :
  - `launch_pass(app_id: str, item, launch: str='') -> dict` — Le passage que joue le lancement de `item` : la note que ce lancement a posée
  - `pass_detail(app_id: str, item, launch: str) -> dict` — Ce que le fait `produit` d'une réussite garde de son passage (`{'pass': {…, 'launch'}}`), {} hors
  - `waiting_pass(item, app_id: str) -> dict` — Le passage qu'une card RÉUSSIE a fini dans une répétition qui n'est pas finie — ce qui la montre
  - `repetition_issue(item, app_id: str, outcome: str) -> str` — Le LOT RÉPÉTÉ à l'issue d'une card (`card_issue` : réussite ou fin) — le passage est une unité DU
  - `resume_repetitions(work_model, user=None) -> int` — REPREND les répétitions restées sans issue — ce que la page de la file fait à son chargement, à côté
  - `mode_choices() -> list` — Les modes qu'offre le ▶ d'un lot, dans l'ordre du menu : `[{value, label, hint, default}]` —
  - `card_mode(app_id: str, card, facts: dict=None) -> str` — Le mode que joue le lancement OUVERT de `card` : celui que sa mémoire de lancement a retenu,
  - `lot_progress(item, app_id: str) -> dict` — CE QUE LE LOT DIT de son avancement — pour la card mère, le volet et l'assistant (`ROUTE

### Réglages de référence d'un lot (promotion fille ↔ mère)

UNE ligne par lot (`BatchSettings`, adressée comme `ProcessRun`) : ce que la mère TIENT pour référence — posé par sa ⚙ (`batch_update` la retient désormais) ou PROMU d'une fille (`batch_promote`, POST `source=`) ; « ↓ réaligner » (`batch_realign`) la repose sur toutes les filles et efface les écarts individuels. La charge utile est DÉCLARÉE (`promote_payload`), par défaut les réglages du SCHÉMA lus par la règle de la révision ; le monde Data y mettra son protocole — même geste, deux charges. Les trois gestes écrivent par le chemin de la ⚙ de lot (deux temps, un refus n'écrit rien) ; la référence suit la duplication et part avec la suppression. 2026-11-05 : une fille garde ses VALEURS PROPRES (`own_settings` — liées à son entrée, tirées de son fichier ou entrée elle-même, ou réglées à la main), selon la PORTÉE du geste (`SCOPES`) et le choix « remplacer aussi » ligne par ligne ; la page les lit (`common:api_batch_own_settings`). Surfaces : la ⚙ et le volet de la mère (« Réaligner », avec sa portée) et d'une fille (« Faire de ses réglages la référence ») — `WamaParams.batchAlignment`, à côté des réglages (Fabien, 05/11 ; le menu « … » du 02 au 05/11) — et l'outil d'assistant `update_batch_settings`. 9 apps câblées + le générateur ; le composer suit avec son câblage pipeline

- **Domicile** : `wama/common/services/batch_settings.py` · **doc** : [docs/construction/ui/MODES_QUEUE_UX.md §5ter](../construction/ui/MODES_QUEUE_UX.md)
- **Module** : Les RÉGLAGES D'UN LOT — ce que la card MÈRE tient pour référence (`MODES_QUEUE_UX §5ter`, `WAMA_APP_GENERATION_ROUTE §10.6` 5.3 ; marche P5, 2026-10-03).
- **API publique** (10) :
  - `address(batch) -> dict` — Adresse d'un lot : `{app, batch_type, batch_id}` — dérivée du lot SEUL (convention de
  - `stored(batch) -> dict | None` — Les réglages de référence du lot, ou None s'il n'en a jamais reçu.
  - `remember(batch, settings: dict, *, source_id='') -> None` — La mère RETIENT ces réglages comme référence — réécrits, jamais empilés. `source_id` : la
  - `forget(batch) -> int` — Le lot disparaît : sa référence aussi. Rend le nombre de lignes retirées.
  - `references_for(batch_model, batch_ids) -> dict` — `{id de lot (int): id de la fille promue ('' pour la ⚙ de la mère)}` des lots de
  - `computed_values(item, schema) -> dict` — `{réglage: valeur}` que le fichier d'entrée de CETTE fille propose (`Param.default_from`) —
  - `input_settings(item, schema) -> set` — Les réglages de cette fille qui SONT une entrée de sa card — son port de consigne
  - `own_settings(item, schema, reference=None) -> dict` — `{réglage: COMPUTED | PERSONAL}` — les valeurs de cette fille qui ne sont pas celles du lot.
  - `kept(own: dict, scope: str=KEEP_OWN, replace=()) -> set` — Les réglages qu'un geste de la mère NE pose PAS sur cette fille : ses valeurs propres selon
  - `settings_of(item, schema=None) -> dict` — Les réglages d'UNE fille, prêts à être promus : ceux de son schéma d'app, lus par la

### Tri/filtrage de la file

Tri + filtrage communs de la file unifiée, préférence persistée et PARTAGÉE entre apps

- **Domicile** : `wama/common/utils/queue_view.py` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)
- **Module** : WAMA — Tri + filtrage COMMUNS de la file unifiée (batches_list).
- **API publique** (1) :
  - `apply_queue_sort_filter(request, batches_list, *, name_of)` — Applique le tri + filtrage de file (persistés en session) et renvoie

### Vues de lot (fabrique commune)

Les six ACTIONS de lot en une fabrique — `make_batch_views` : batch_start, batch_update, batch_delete, batch_duplicate, batch_download, batch_status — et l'ÉCRIVAIN de ZIP partagé avec la file (`zip_elements`, 2026-10-17 : rendu late-binding, sinon les sorties DÉCLARÉES de la card ; nommage déclaré ici une fois ; `ResultArchive` depuis le 2026-10-20, qui range dans UN ZIP les cards de plusieurs apps — celui d'une exécution du Studio ; `lot_overview`, la règle d'état d'un lot de `batch_status`, extraite le même jour pour le run de lot du Studio) — paramétrée comme la fabrique de file (les deux formes de rattachement par `batch_elements`/`attach_to_batch`). EXTRAITE le 2026-09-22 des corps conventionnels du générateur d'apps (`views_gen`), qui la consomme ; les apps réelles les écrivaient chacune à la main (60 lectures de lot recopiées, `ROUTE §11 #36`) — ADOPTÉE 10/10 le 2026-09-23, spécificités en kwargs (jamais un `if app`), chaque élément lu portant `batch_link` (la ligne qui le porte). Plus aucune vue de lot locale depuis le 2026-10-02 : le ZIP multi-format lit les formats DÉCLARÉS et le rendu ENREGISTRÉ (`export_formats`), et `batch_update` appelle la fonction de réglage de l'APP, celle de sa route d'élément (`apply_settings` — le lot et l'élément ne peuvent plus diverger ; refus = 400, aucune fille écrite). Critère `batch_views_common` VRAI 10/10 ; garde générique `tests_item_settings_contract.BatchSettingsFollowTheItemRouteTest`. Le 2026-11-10 (décision de Fabien) : `batch_download?combine=1` sert UN fichier fait des résultats du lot entier et réussi, quand l'app en déclare le rendu (`export_formats.register_lot_builder`), ou pour toute app un PDF quand ces résultats sont des pages (`export_formats.combine_lot`) — même route, rien à écrire par app

- **Domicile** : `wama/common/utils/batch_views.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Common — Les VUES DE LOT : fabrique commune (`make_batch_views`).
- **API publique** (17) :
  - `default_reset(progress_field: str='progress') -> dict` — `DEFAULT_RESET` d'un élément dont la progression porte un autre nom (anonymizer :
  - `read_settings_payload(request, schema=None, schema_names=(), list_names=(), held=None)` — Les RÉGLAGES postés à une vue d'édition — JSON ou formulaire, coercés selon le schéma.
  - `held_settings(items, schema) -> dict` — {nom: valeur} des réglages du schéma que TOUS ces éléments tiennent déjà — une card, ou les
  - `settings_from_values(data: dict, schema=None, schema_names=(), held=None) -> dict` — La lecture des réglages une fois REÇUS — d'une requête (`read_settings_payload`) ou d'ailleurs
  - `apply_item_settings(item, data, *, params_fields=(), options_field=None, extra_names=())` — Pose sur `item` les réglages présents dans `data` — colonnes déclarées (`params_fields`)
  - `columns_snapshot(item) -> dict` — Les colonnes de `item` telles qu'elles sont À CET INSTANT — à prendre juste après l'avoir
  - `columns_changed(item, before: dict) -> list` — Les colonnes que l'écriture des réglages a CHANGÉES depuis `columns_snapshot` — ce que
  - `element_declaration(work_model)` — La déclaration d'élément de `work_model` (`_ELEMENT_DECLARATIONS`), ou None. Inscrite au
  - `discard_entry(entry, work_model, *, on_delete=None) -> None` — Retirer une ENTRÉE de file — un lot et ses éléments, ou un élément seul : chaque élément par
  - `settings_saved(item, touched) -> None` — Une fois les réglages d'un élément ENREGISTRÉS — par ses trois écrivains (la ⚙ de sa card,
  - `write_element_settings(item, data) -> list` — Pose `data` sur l'élément `item` par l'écrivain de réglages DÉCLARÉ de son app — celui de sa
  - `element_label(item, item_label=None) -> str` — Le nom LISIBLE d'un élément : celui que l'app déclare (`item_label`), sinon le premier de ses
  - `zip_elements(work_model, items, request, declaration=None)` — Le ZIP des RÉSULTATS de `items` (seuls les éléments réussis y entrent) : `(tampon, format)`.
  - `class ResultArchive` — Les entrées d'un ZIP de RÉSULTATS, nommées sans collision — l'écrivain que partagent le ZIP
  - `export_stem(work_model, item, declaration=None)` — Souche d'une entrée RENDUE : celle que l'app déclare (`output_name`), sinon la règle
  - `lot_overview(statuses, total=None) -> tuple` — `(comptes, état global)` d'un LOT d'après l'état de ses éléments — la règle de
  - `make_batch_views(*, work_model, batch_model, get_user, task=None, file_fields=(), output_fields=(), output_field='output_file', params_fields=(), schema=None,…` — Retourne les huit vues de lot : {'batch_start', 'batch_update', 'batch_delete',

### Vues de progression (fabrique commune)

Le suivi d'UNE card (`progress`), la barre de FILE (`global_progress`) et le ZIP de cette file (`download_all`, 2026-10-17 : la même déclaration `queryset` / `domains`, les entrées par `batch_views.zip_elements`) en une fabrique — `make_progress_views` (`ROUTE §11 #37`, 2026-10-03). Les dix apps les écrivaient à la main : trois formules de progression d'ensemble, quatre vocabulaires de clés que le JS commun absorbait. UNE formule, celle du contrat de la barre commune (réussi = 100, en cours = sa progression vivante, échec et attente = 0 : un échec n'est pas terminé), un vocabulaire COMPLET ; les spécificités en crochets (`eta_for` = le triplet d'ETA, déclaré UNE fois dans le module de tâches — `<app>_eta_key_size`, que la glu rend aussi à `record_run` — pour une app à un seul process ; une card à process est estimée par `process_runs.launch_eta`), `extra`, `progress_of` — même crochet que `batch_views` —, `pipeline_model` pour la bande des process, `domains` pour une barre par domaine ; utilisateur par défaut : connecté, sinon anonyme). Le générateur d'apps la consomme. Critère `progress_views_common` ; contrat générique `tests_item_lifecycle_contract` (clés d'une card et de la file, toutes les apps)

- **Domicile** : `wama/common/utils/progress_views.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §11](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Common — Les VUES DE PROGRESSION : fabrique commune (`make_progress_views`).
- **API publique** (3) :
  - `queue_progress(rows) -> dict` — Les compteurs d'une file et sa progression d'ensemble, au vocabulaire COMPLET.
  - `request_user(request)` — L'utilisateur d'une requête de file : le compte connecté, sinon le compte anonyme partagé
  - `make_progress_views(*, work_model, app_id: str, get_user=request_user, progress_field: str='progress', progress_of=None, error_field: str='error_message', eta_…` — Les vues de FILE d'une app : `{'progress': vue(request, pk), 'global_progress':

## UI générée

### Agencement des cards d'une file

La card, brique COMPOSÉE de sept parts (Entrée, Réglages, Sortie, État, Actions, Étapes, Aperçu — `CARD_PARTS`), arrangée par les gestes d'une page : une disposition gardée sous la clé de page `card` (`volet.layout_home`), donc partagée, proposée, validée et jouée par l'assistant comme les autres. Vaut pour TOUTES les cards d'une file : le serveur la rend en UNE feuille (`card_css`), jamais card par card. Une densité en est un préréglage (`DENSITY_HIDES`) ; celle que le compte choisit passe devant sans rien perdre (`prefer_density`). Les gestes : `wama-card-layout.js`, sur les fonctions de composition de `wama-layout.js`

- **Domicile** : `wama/common/utils/card_layout.py` · **doc** : [docs/construction/ui/WAMA_VOLETS.md §3-ter](../construction/ui/WAMA_VOLETS.md)
- **Module** : L'agencement des CARDS d'une file (`WAMA_VOLETS §3-ter`, marche 6 — 2026-12-24).
- **API publique** (7) :
  - `card_tree(layout: dict) -> dict` — L'arbre des parts d'une disposition gardée (`{'rows': [part, …]}`) : UNE card, donc une seule
  - `canonical(declared, layout: dict) -> dict` — La disposition `layout` de la card, sous sa forme unique : UNE composition, toutes ses parts dedans — une
  - `card_css(layout: dict) -> str` — Les règles qui rendent l'agencement `layout` à toutes les cards d'une file. Large : une grille dont les
  - `starting_layout(user) -> dict` — D'où part un geste sur les cards de `user`, à l'écran (`starting`, `wama-card-layout.js`) comme par
  - `always_kept(user) -> bool` — Un agencement de cards égal au défaut se garde-t-il ? Oui pour un compte d'une autre densité que celle par
  - `card_state(user, page: str | None=None) -> dict` — Ce que la page d'une file lit de ses cards : `design` — la densité du compte, ou `OWN_DESIGN` quand son
  - `prefer_density(user, on: bool) -> None` — `user` choisit une DENSITÉ (`on`) ou son agencement, dans le sélecteur de la file. Rien ne se perd :

### Ajout à la file (mode attache)

Bouton « Ajouter à la file » de la card d'entrée : consigne + réglages du volet + fichier joint ou désigné par port (`appendInput`), URL postée seulement si l'élément la garde (sinon refusée, motif dit), rien n'est lancé (règle des deux temps). Côté serveur : `received_inputs`. Forme d'entrée DÉDUITE de l'obligation des ports (`app_registry.entry_form`, 2026-10-19 — dépôt / attache / mixte), lue par la card v4, le générateur (`views_gen.card_entry`) et `WamaImport({attach: 'card'})`. Adoptée le jour même par imager, avatarizer, composer et synthesizer (leur formulaire maison retiré). `ports: 'card'` (05/10) : les ports relus sur la card v4 à chaque envoi, chacun posté sous son nom — le relevé que le composer et le générateur écrivaient chacun ; lus par la brique de la card (`WamaInputSlots.filePorts`, 2026-10-20), la seule lecture des onglets hors d'elle. GESTE EXPLICITE (Fabien, 2026-11-25) : un dépôt REMPLIT la card v4 de toute app, seuls « Ajouter à la file » et « Lancer » (crée puis ▶, `startCreated`, route `start` de la card) créent ; rendus par la card, actifs quand l'obligation est remplie (`entry_form.needs`, `WamaInputSlots.checkReady` ; 2026-12-25 : jamais sur une card vide, et une matière dispense de la consigne ; la raison propre à une page passe par `hold`) ; câblés par la page (`data-entry-add="page"`) ou par la voie d'import avec ses réglages d'envoi (`WamaImport`, `data-entry-add="import"`) — progression d'envoi, identifiants tolérants et envoi groupé (`together`) partagés. Le port « En direct » (2026-11-29) : la capture arrêtée REMPLIT la card (`WamaInputSlots.holdLive`), une source à la place du fichier de travail (même groupe de `needs`), postée à SA route par l'ajout — le Speak ne crée plus rien à l'arrêt

- **Domicile** : `wama/common/static/common/js/wama-app-base.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)

### Axe de temps partagé (transport commun)

L'AXE auquel les vues s'abonnent et que le magnéto pilote — jamais une vue (`WAMA_DATA_WORLD §5bis`) : lecture, pause, aller, sauts, vitesse signée, shuttle ; l'axe est la SEULE horloge (2026-11-02, Fabien : le modèle de BIND, fin du « média maître ») — les médias attachés, autant qu'il en faut, le SUIVENT, recalés par une vitesse à peine corrigée puis un repositionnement (seuils réglables), muets en arrière — sauf un média qui DÉCLARE un lecteur à rebours (`attach(el, {reverse})`, `wama-reverse-audio.js` : le son décodé une fois, retourné, joué à la vitesse du recul ; 2026-11-18, Fabien : « je veux entendre le son à l'envers en lecture inversée […] tous les logiciels audiovisuels lisent l'audio à reculon ») : le lecteur audio commun et les lecteurs du mixage le déclarent ; un média qui joue et attend ses données retient l'axe le temps qu'elles arrivent (2026-11-08, `SYNC.hold`) ; un geste sur un média est une commande ; le pas va d'un TEMPS dès qu'une vue a posé ceux de ce qu'on joue (Alt : d'une mesure — 2026-12-06, Fabien), sinon de la cadence la plus fine déclarée ; sous charge les avis s'espacent, jamais le temps ; vitesse CHOISIE distincte du cran de shuttle ; une SÉLECTION de plages de son temps, posée par une vue (les segments choisis), et la lecture EN BOUCLE qui la parcourt, sinon tout l'axe (2026-11-26, Fabien : « ça servira partout » — bouton sur tout transport, Maj+L) ; ses TEMPS et le MÉTRONOME qui les fait entendre (2026-12-05, Fabien : « un métronome accessible partout où il y a de la lecture ») — la grille qu'une vue pose sous sa clé (`setBeats` : la partition, ses repères de mesure, `WamaScore.beatsOf`), sinon le tempo réglé au champ ou en tapant le rythme, une grille se lisant aussi par sa clé (`beats(de, à, clé)`, `grids()` — 2026-12-06) ; le métronome qui les bat est un mécanisme à part (`metronome`) ; les MESURES de ce qu'on entend (2026-12-05, « calé mesure par mesure » en lecture) — `measures` : les premiers temps, de rang écrit, d'une grille posée comme ENTENDUE par sa vue, sur lesquels une autre partition pose les siennes ; changer de lecture en garde la place musicale ; une mesure en ses temps par UNE règle (`barBeats`), que suivent les repères d'une partition et les MESURES d'un audio analysé — une piste que son producteur déclare telle (`Track.bars`, glu `common/catalog`), posée par la zone temporelle qui la montre (2026-12-06) ; la CONSIGNE DE TEMPO (2026-12-05, Fabien : « ajuster la vitesse de lecture à partir d'une consigne de tempo ») — la vitesse réglée en bpm (`nudgeTempo`, `tempoTarget`) sur le tempo LOCAL du morceau (la grille entendue, sinon le tempo réglé qu'on a donné), « vitesse fixe » ou « tempo fixe » — TENU à chaque mesure entendue (`TEMPO_MODES`), au clavier comme J/K/L la vitesse (U / O, Maj, I, Alt+I ; T tape le tempo par la suite du bouton « Tap ») ; la PISTE DE VITESSE (2026-12-07, `setSpeedTrack(keys, owner)` : UNE par axe, la vitesse jouée = la choisie × ses images clés au temps source — le réglage commun `playback_speed` d'une card, posé au montage de sa face comme la coupe ; le transport dit la vitesse jouée) ; clavier du magnéto. Né le 2026-10-15 avec la partition du composer ; l'éditeur du transcriber y est porté le 2026-10-20 (parité geste par geste, `transcriber.editor_parity`), les vidéos de l'APERÇU le 2026-11-05 (une vitesse choisie sur un média devient une commande, un média que l'axe n'a pas tu n'est jamais relancé, `keys` rend le magnéto sans l'inscrire — pour une couche du clavier comme la visionneuse) ; le cam_analyzer reste à porter (matrice de parité). Le 2026-10-21 : le TRANSPORT commun montable partout (`wama-transport.js`), les règles des SEGMENTS sans DOM (`wama-segments.js`) et les PICS FINS d'un média au commun (`waveform.dense_peaks`, fichier dérivé au dossier caché comme la copie de lecture). Le même jour, REDÉCOUPAGE décidé par Fabien — quatre niveaux, aucun ne connaît les autres : l'axe (le temps), le transport (ses COMMANDES seulement), les VUES qui le regardent (la ligne de temps `wama-timeline.js` : onde fenêtrée et couches, bande de qualité, minimap, zoom, outil Bornes) et les OUTILS DE DOMAINE (l'écriture à la lecture, brique `playback_writing`) ; un « aller à » se dit aux abonnés (`seek(t, 'goto')`)

- **Domicile** : `wama/common/static/common/js/wama-axis.js` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

### Barre d'outils générale (registre + profils)

UN registre d'outils (l'UNION de toutes les barres) et des PROFILS par nature de surface : `file` (12 files d'app) et `registre` (15 catalogues). Une surface tire des outils, elle ne les énumère pas — ajouter un outil à toutes les files est UNE clé, plus jamais douze gabarits (demande Fabien 2026-09-08 : « de façon globale, pas par app »). Les deux barres historiques SURVIVENT en façades vers `_toolbar.html`, ce qui laisse les 27 pages appelantes inchangées ; les deux ENVELOPPES sont conservées telles quelles (les fondre aurait changé les deux apparences). Chaque outil est un partial sous `common/toolbar/`. Un outil porte la préférence de SA surface (2026-12-08) : `disposition` bascule `card_layout` dans une file, `registry_layout` dans un registre (mosaïque par défaut, posée sur le `<body>`, montrée au-dessus de tuiles seulement)

- **Domicile** : `wama/common/toolbar.py` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)
- **Module** : Barre d'outils COMMUNE — UN registre d'outils, des PROFILS par nature de surface.
- **API publique** (3) :
  - `class Outil` — Un outil de barre. `partial` est la SEULE chose qui rend — le registre ne rend rien.
  - `outils_du_profil(profil: str) -> list` — Les `Outil` du profil, dans l'ordre déclaré. Profil inconnu → `KeyError` explicite.
  - `enveloppe_du_profil(profil: str) -> str`

### Barre de filtrage

Recherche + facettes EN DIRECT ; options dérivées du DOM (client) ou déclarées (server). Depuis le 2026-09-08 la recherche est un OUTIL du registre de barre (`toolbar_registry`), donc la même dans les registres et dans les 12 files. Masquage PAR CLASSE (`.wama-f-hors-filtre`) et non par `style.display` : une cible à `display` inline (l'entrée unitaire de file est en `display:contents`) ne survivait pas à la restauration. `data-cible-dans` BORNE la recherche — sans quoi deux files sur une même page se filtreraient l'une l'autre. `data-cible-vivante` (2026-09-28, calendrier) : une liste RE-RENDUE par un composant est relue à chaque application, et le composant appelle `WamaFilterBar.refresh(barre)` après rendu. Mode `remote` (2026-10-01, médiathèque) : la page charge sa liste elle-même, la barre émet `wama:filter-change` ({q, facets, sort}) ; outil de tri `sort_by` déclaré par la page. Facette à BOUTONS CUMULABLES (`toggles` sur la facette, 2026-12-16, résultats du cam_analyzer) : on active une valeur puis une autre, la liste les agrège, chaque bouton compte les éléments de sa valeur ; sur une cible vivante, une facette sans options déclarées se RE-DÉRIVE à chaque `refresh`

- **Domicile** : `wama/common/static/common/js/wama-filter-bar.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)

### Bouton de cycle

Bouton commun ▶/⏹/↻ toujours vert — l'icône porte l'action, l'état vit sur la card

- **Domicile** : `wama/common/static/common/js/wama-cycle-button.js`

### Capture caméra / micro du navigateur

Montée par base.html avant ses consommateurs : TOUTE ouverture de la caméra ou du micro passe par `WamaCapture` — contexte sécurisé vérifié avant de rien demander, refus EXPLIQUÉ par périphérique (autorisation, absence, occupé), périphérique choisi et repli sur celui par défaut, liste des périphériques AVEC leurs noms (la demande d'autorisation qu'elle exige est refermée aussitôt), réglages accordés et zoom matériel, enregistrement, permission lue sans rien demander, pistes rendues à l'arrêt et au `pagehide`. Consommée par l'écoute de l'assistant (et le Speak du transcriber, par elle), l'enregistrement de la médiathèque, les mains et le temps réel du Face Analyzer ; aucune page n'appelle `getUserMedia` elle-même (garde `tests_capture`), et les consommateurs sont rejoués chaque nuit (`common.capture.ui`). Elle ouvre le périphérique, elle ne traite pas le flux

- **Domicile** : `wama/common/static/common/js/wama-capture.js` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)

### Card v3

Dimensionnement déclaratif des pistes de card — dépend de l'app, des actions, des libellés (l'autre moitié vécue de la v3 — densités, pile — vit au front de file : queue_front, qui appelle WamaCardV3.measure)

- **Domicile** : `wama/common/static/common/js/wama-card-v3.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md §11](../construction/ui/CARD_DESIGN.md)

### Card « Nouvel élément »

Card d'entrée dépliable commune — les 6 modalités du partial : dépôt, URL, médiathèque, lot, dossier, live + slot de référence typé (extra_zone) — auto-init. v4 : un onglet par PORT, ses tuiles dans un ordre CONSTANT sur tous les ports — Importer · Médiathèque · URL, du plus proche au plus distant (Fabien, 2026-10-01, `CARD_DESIGN §11.11 B`). L'URL du port principal se DÉRIVE de `WAMA_INGEST` du modèle du domaine (`source_ingest.port_url_source`, 2026-11-23) ; la card qui crée câble son bouton (`wama-input-slots.js`, un lot d'une ligne)

- **Domicile** : `wama/common/static/common/js/wama-new-item-card.js` · **doc** : [docs/construction/ui/MODES_QUEUE_UX.md](../construction/ui/MODES_QUEUE_UX.md)

### Chips méta des cards

Chips des cards GÉNÉRÉS du schéma params (chip=True), groupés par section v3 (chips_by_section) ; `values` pour les réglages vivant en JSON (même assiette que card_gear), `extra` pour les chips d'app déjà formés. Porte aussi les réglages COMMUNS aux filles pour la card MÈRE (common_chips_for_items + partial _batch_meta_chips — slot meta_template, généralisation du pilote transcriber, porté aux 10 apps le 31/08), leur pendant, ce qui VARIE d'une fille à l'autre (varying_chips_for_items, identité du lot, 2026-10-19) et les propriétés d'ENTRÉE (input_props_for, extraite du pilote reader)

- **Domicile** : `wama/common/utils/card_chips.py` · **doc** : [docs/construction/ui/CARD_DESIGN.md §10.3](../construction/ui/CARD_DESIGN.md)
- **Module** : WAMA Common — CHIPS méta des cards (CARD_DESIGN §10.3, pilote Reader 2026-07-06).
- **API publique** (11) :
  - `catalog_name(model_key: str) -> str` — Le NOM lisible d'un modèle du catalogue (`AIModel.name`) — '' s'il n'y est pas. Mémoïsé
  - `catalog_names(model_keys) -> dict` — `{clé: nom}` de plusieurs modèles en UNE requête pour ceux que le mémo n'a pas — ce que lit
  - `field_unit(field) -> str` — L'UNITÉ d'un champ numérique : `unit` s'il est déclaré, sinon un `chip_label` COURT en
  - `chips_for(instance, params_json, extra=None, values=None)` — Construit la liste des chips d'une card depuis le schéma sérialisé (schema_to_dicts).
  - `auto_choice_label(value) -> str` — Le libellé d'un choix « auto » de modèle, '' pour toute autre valeur : « Automatique »
  - `display_value(field, value, instance=None)` — La valeur d'un réglage telle que WAMA la MONTRE — UNE écriture pour les chips de la card et
  - `input_props_for(instance, file_field='input_file', name='')` — Sous-ligne « propriétés RÉELLES du média » de la section ENTRÉE (CARD_DESIGN §11).
  - `notice_chips(rows) -> list` — Les pastilles des REMARQUES qu'ont rendues les process d'une card sur leur résultat — une
  - `common_chips_for_items(items, params_json, values_of=None)` — Chips des réglages COMMUNS aux filles d'un lot — pour la card MÈRE (slot
  - `varying_chips_for_items(items, params_json, values_of=None)` — Le PENDANT de `common_chips_for_items` : les réglages `chip=True` qui DIFFÈRENT d'une fille
  - `chips_by_section(instance, params_json, extra=None, values=None)` — Mêmes chips que `chips_for`, mais GROUPÉS par section de card v3 (CARD_DESIGN §11).

### Clavier des briques (une touche, un propriétaire)

Le module unique qui reçoit les frappes et les distribue selon la règle décidée par Fabien le 2026-10-29 : une touche déjà prise plus près du focus n'est pas redistribuée ; sous une couche ouverte (modale, panneau), seule une couche INSCRITE la reçoit (la visionneuse, le menu de card) ; une saisie ne passe que les touches déclarées (Ctrl+Espace) ; la brique qui a la main d'abord, puis les PRIORITAIRES (le transport) ; un observateur suit sans prendre. TOUTES les briques y sont inscrites depuis le même jour (aucune n'écoute plus le clavier de la page elle-même, `tests_surfaces.PageKeyListenersTest`). Les touches de chaque brique se DÉCLARENT au registre des briques (`surfaces.UIBrick.shortcuts`), d'où la liste de l'aide de la page (contrôles de page) et du catalogue. Depuis le 2026-11-12, une brique lui demande l'ACTION d'une frappe d'après sa table (`WamaKeys.action`, surchargeable par le nom de l'action : `remap`) au lieu de tester une touche — le transport, l'outil Bornes, l'écriture à la lecture ; les autres suivent — et il donne le RELÂCHÉ d'une touche à celui qui a pris son appui (`up`). Depuis le 2026-11-15 les touches se résolvent en trois étages — défaut de la brique, préréglage DÉCLARÉ d'une page (option d'emplacement `keys`), réglage d'un COMPTE (`utils/user_keys.py`, réglé sur la page des briques : `wama-key-settings.js`) — par une seule règle (`resolve_shortcuts` / `WamaKeys.resolve`), et un conflit entre deux briques d'une page se détecte (`surfaces.key_conflicts`). Depuis le 2026-12-08 (décision de Fabien : la cascade de proche en proche, « l'aperçu hérite de ce qu'il contient ») : de deux briques imbriquées qui ont la main, l'intérieure d'abord ; une brique qui en CONTIENT d'autres (`UIBrick.contains`, l'aperçu et la visionneuse contiennent le transport) en hérite les touches à la portée de la main (`surfaces.keys_of`), le réglage d'un compte allant à la brique fondamentale ; une touche que deux niveaux déclarent est une PRIORITÉ voulue, dite dans l'aide (`key_priorities`, « sinon … ») ; la racine qui a la main porte un repère visible (`data-wama-keys-hand`) ; tout propriétaire inscrit est déclaré (`EveryKeyOwnerIsDeclaredTest`, liste des écarts qui ne peut que baisser)

- **Domicile** : `wama/common/static/common/js/wama-keys.js` · **doc** : [docs/construction/ui/WAMA_VOLETS.md §3-ter](../construction/ui/WAMA_VOLETS.md)

### Console utilisateur

Lignes de journal structurées par utilisateur et par app. ⚠ Annoncé « via Redis », mais le chemin Redis exige `django_redis` — ABSENT des deux venvs et des `requirements` (vérifié 2026-08-22) : la console tourne DEPUIS TOUJOURS sur son repli cache, qui fonctionne mais n'est pas atomique (lire/insérer/réécrire, donc des lignes perdues quand gunicorn et les workers Celery poussent en même temps). Le correctif n'est PAS d'ajouter la dépendance : le client `redis` brut est déjà installé et la brique d'accès existe (`resource_governor._redis`, via `CELERY_BROKER_URL`)

- **Domicile** : `wama/common/utils/console_utils.py`
- **Module** : WAMA Unified Console Logging
- **API publique** (5) :
  - `redact_secrets(text: str) -> str` — `text`, chaque secret reconnu remplacé par `***` (son préfixe gardé : on voit qu'il y en
  - `set_line_domain(domain) -> None` — Le domaine des lignes écrites à partir de maintenant dans ce fil d'exécution ('' : aucun).
  - `line_address(app_id: str, item=None) -> tuple` — `(app, domaine)` d'une ligne écrite pour une tâche ou une card : l'APP de sa surface
  - `push_console_line(user_id: int, line: str, level: str='info', app: str='system', maxlen: int=500, domain: str=None) -> None` — Append a structured log line to the user's console buffer.
  - `get_console_lines(user_id: int, levels: Optional[List[str]]=None, app: Optional[str]=None, limit: int=200, domain: Optional[str]=None) -> List[dict]` — Retrieve structured console lines for a user.

### Contrôles de page (disposition, aide)

Ce qui vaut pour TOUTE la page vit dans l'en-tête, jamais dans une brique qu'une disposition peut déplacer (décision de Fabien, 2026-10-29) : le CADENAS, montré quand la page offre une disposition (le volet des pages d'apps, une surface), dont le bandeau prend la place du logo — « Disposition par défaut », « Figer » — et affiche les gestes sans prendre le pointeur ; l'AIDE de la page (touche « ? »), qui liste les raccourcis des briques de CETTE page, lus au registre des briques (`volet.page_controls_config` : chacune avec ce qui dit qu'elle est sur la page), la disposition et les gestes. Une page y DÉCLARE ce qu'elle apporte (`offerLayout`, `addShortcuts`, `addHelp`) ; le module ne nomme aucune page

- **Domicile** : `wama/common/static/common/js/wama-page-controls.js` · **doc** : [docs/construction/ui/WAMA_VOLETS.md §3-ter](../construction/ui/WAMA_VOLETS.md)

### Couches d'une surcouche (ce qu'un lecteur montre par-dessus un média)

2026-12-19 (demande de Fabien : « universel, uniforme, schéma-driven et commun à tout WAMA, y compris le monde Data et le Lab ») — la recette du 2026-12-05 (`WAMA_VOLETS §3-ter`, « profil de surcouches ») construite : une COUCHE se déclare une fois (`OverlayLayer` : clé, libellé, icône, famille Détection / Mesures / Vue, champs qui la portent `needs`, défaut) — les communes (boîtes, contours, libellés, confiance, n° de piste, zone), puis celles d'une app depuis son module de briques (`register_layers` : le cam_analyzer y ajoute n° global, garé, voie de la navette, distance, vitesse relative, TTC) ; une brique qui dessine déclare celles qu'elle sait dessiner (`UIBrick.layers`, comme ses touches) ; le choix est celui du COMPTE (`{couche: bool}`, ce qui diffère du défaut), servi avec les contrôles de page (`page_controls_config`, clé `overlay`), réglé par la barre commune (`WamaOverlayLayers.bar` : une couche un bouton, « tout » / « rien », seulement celles que le document porte), par la route `common:overlay_layers` et par l'assistant (`set_overlay_layers`) ; tout dessin abonné se redessine. Remplace les trois bascules par navigateur de `WamaPreviewOverlay` (2026-11-28), dont le choix gardé est repris une fois au compte. Lu par l'aperçu, la page d'édition des détections (zone) et le lecteur des caméras (vidéos et bulle de la vue de dessus). Depuis le 2026-12-26 (Fabien : « les familles d'objets ont du sens pour tout ce qui touche à la computer vision ») : une FAMILLE d'objets (`model_coverage.OBJECT_FAMILIES` — véhicules, deux-roues, personnes, animaux, visages, plaques —, d'où le tracking 360° tire aussi les siennes) peut montrer une couche autrement que tous les objets, au compte (`overlay_families`, seulement les écarts) ; le panneau commun « Affichage » (`WamaOverlayLayers.panel`) range les couches par famille en accordéon — une colonne par famille que le document porte, cases maîtresses DÉRIVÉES (ligne, colonne, section), un filtre de confiance que la page fournit — et les envois au compte partent un par un (deux envois simultanés s'écrasaient). Le lecteur des caméras le monte à la place de sa barre et de son curseur. ⏳ le préréglage d'une page, le profil nommé (`WAMA_COLLABORATION §4.8`), le face_analyzer (à son portage), les courbes et la vue de monitoring, les marquages au sol en famille, le panneau dans l'aperçu des cards et l'anonymizer

- **Domicile** : `wama/common/utils/overlay_layers.py` · **doc** : [docs/construction/ui/WAMA_VOLETS.md §3-ter](../construction/ui/WAMA_VOLETS.md)
- **Module** : WAMA Common — les COUCHES d'une surcouche : ce qu'un lecteur dessine par-dessus un média pour le regarder, jamais dans le résultat (`WAMA_VOLETS.md §3-ter`, « profil de surcouches », décidé le 2026-12-05 ; construit le 2026-12-19, demande de Fabien : « universel, uniforme, schéma-driven et commun à tout WAMA, y compris le monde Data et le Lab — il ne sert pas seulement la vidéo »).
- **API publique** (8) :
  - `class OverlayLayer`
  - `register_layers(*layers) -> None` — Inscrit des couches au registre. Une clé déjà prise par une AUTRE déclaration est refusée :
  - `all_layers() -> dict` — Le registre, les briques chargées (une app y inscrit ses couches avec ses briques).
  - `user_layers(user) -> dict` — `{couche: bool}` de ce que `user` a posé — {} pour un visiteur. Une couche que plus rien ne
  - `resolve(account=None) -> dict` — `{couche: bool}` de TOUTES les couches déclarées : défaut de la couche, puis le compte.
  - `user_family_layers(user) -> dict` — `{famille: {couche: bool}}` de ce que `user` a posé famille par famille — {} pour un
  - `save_user_layers(user, choices, family=None) -> list` — Garde ce que `user` montre ou cache (`{couche: bool}`, fondu dans ce qu'il avait posé ; une
  - `overlay_config(user, save_url='') -> dict` — Ce que la page donne à `WamaOverlayLayers` (servi avec les contrôles de page, `base.html`) :

### data-* du gear ⚙ des cards

data-* du ⚙ DÉRIVÉS du schéma (contrat cardSettings de l'inspecteur, qui lit la RACINE de card PUIS le bouton) — schéma en objets Param OU en dicts (chemin des vues générées) ; booléens 'true'/'false', tous les params item émis (anti-résidus)

- **Domicile** : `wama/common/utils/card_gear.py`
- **Module** : data-* du bouton ⚙ d'une card — GÉNÉRATION COMMUNE dérivée du schéma (extraite 2026-08-18).
- **API publique** (1) :
  - `gear_data(instance, params, values=None, extra=None) -> dict` — dict {nom-a-tirets: valeur aplatie} pour les data-* du bouton ⚙ (voir docstring).

### Domaines → modes

Schéma déclaratif des onglets-domaine et modes par app — scope la file ; un domaine NOMME son schéma de réglages (`params_schema`), sa surface est la clé de son modèle d'élément et le domaine d'un élément se dérive (`element_domain`), et se cherche en base par la même déclaration (`domain_filter`, 2026-11-01) ; un mode est un RÉGLAGE (`mode_param`) qui borne le menu de modèles (`options_mode`) ; une page à plusieurs domaines montre les volets de UN domaine (`_domain_tabs.html`, `WamaModes.domainTabs` : volets de file, réglages du volet, 2026-11-01) — celui que le SOCLE choisit depuis le 2026-11-12 : l'adresse (`?domain=`), sinon le compte (`navigation.page_domain`), le titre de la page en sélecteur (`_page_domain.html`), plus d'onglets ; chaque domaine déclare ce qu'il fait (`description`) et l'À propos, la Console et le compte de la file sont ceux du domaine de la page ; un fichier arrivé hors de sa card rejoint le domaine dont la CARD prend sa NATURE (`arrival_domain` sur `app_registry.card_work_natures`, 2026-12-15 — la lecture de la card, `card_input_ports`, que la card rend elle-même ; `file_nature`, `surface_file_nature` — la lecture propre d'un domaine déclarée par `extension_natures`), et « Envoyer vers » retient ce domaine pour la page de l'app (2026-11-01) ; un format de lot qu'aucune card ne prend en fichier est un LOT de saisies, qui va au premier domaine prenant une saisie (`sent_file_domain`, 2026-12-15 — la réponse de l'import, l'importeur de l'imager et les gestes nocturnes lisent cette règle) ; un fichier déjà reçu (URL, ligne de lot) se lit sans la porte (`domain_nature`), et une SOURCE pas encore arrivée dit sa nature par son adresse (`surface_source_nature`, 2026-11-10) ; les lots d'une page se rangent par domaine par `batch_common.batches_by_domain` (2026-11-15 : le premier élément du lot dit son domaine, la règle de la card — anonymizer, imager) ; l'outil d'ajout de l'assistant est UN par app et sert tous ses domaines (`tool_api.creator_domains` : ceux où arrive un fichier — `arrival_domains`, 2026-11-25, l'enhancer avait un second créateur pour l'audio — et ceux que l'appel nomme, 2026-12-24, la vidéo de l'imager), la réunion de leurs schémas annoncée (`param_schema.schema_union`), celui du domaine qui reçoit appliqué ; une jumelle reçoit les surfaces de domaine de sa source (`sandbox.surface_pairs`). Un domaine se NOMME `app.domaine` (2026-12-14, ROUTE §10.6 4.5 D1) ; ce que l'ancienne forme `<préfixe>_<app>` avait écrit se réaligne par `services/domain_realignment.realign` (migration locale `common/0069`)

- **Domicile** : `wama/common/utils/app_modes.py` · **doc** : [docs/construction/ui/MODES_QUEUE_UX.md](../construction/ui/MODES_QUEUE_UX.md)
- **Module** : Schéma déclaratif DOMAINES → MODES des apps — clé de voûte UX (voir MODES_QUEUE_UX.md).
- **API publique** (39) :
  - `get_app_modes(app: str) -> dict` — Schéma {domains:[…]} d'une app, ou {} si non déclaré.
  - `get_domains(app: str) -> list`
  - `has_domain_tabs(app: str) -> bool` — True si l'app a PLUSIEURS domaines : sa page se choisit par domaine — le titre du socle en
  - `library_nature_for(app: str, port_id: str) -> str` — La nature de médiathèque sur laquelle s'ouvre la sélection pour ce PORT ('' si aucune).
  - `get_domain(app: str, domain_id: str) -> dict`
  - `get_mode(app: str, domain_id: str, mode_id: str) -> dict`
  - `route_prefix(app: str, domain_id: str) -> str` — Préfixe des routes de ce domaine (`audio` → `audio_batch_delete`), '' par défaut.
  - `surface_name(app: str, prefix: str='') -> str` — La clé de la famille de routes `prefix` de l'app : `<app>.<domaine>` du domaine qui DÉCLARE
  - `domain_surface(app: str, domain_id: str) -> str` — La clé de ce domaine au registre de détail : `<app>.<domaine>` pour un domaine qui a son
  - `domain_names(app: str) -> list` — Les NOMS sous lesquels une app se présente là où le domaine se choisit AVANT l'élément : un
  - `surface_app(surface: str) -> str` — L'app qui PORTE cette clé — la lecture inverse de `domain_surface` : `enhancer.audio` →
  - `surface_domain(surface: str) -> str | None` — Le domaine que NOMME cette clé (`enhancer.audio` → `audio`), None pour une app.
  - `surface_routes(surface: str) -> tuple` — `(app, préfixe)` sous lesquels une clé sert ses routes : `enhancer.audio` →
  - `route_prefixes() -> list` — Les préfixes de routes que des domaines DÉCLARENT, tous confondus, triés (`['audio']`) —
  - `surface_domains(app: str, surface: str) -> list` — Les domaines de l'app que cette surface sert — un seul, sauf quand deux domaines
  - `domain_schema_name(app: str, domain_id: str) -> str` — Le nom du schéma de réglages de ce domaine (`*PARAMS_JSON` du module `params` de l'app),
  - `domain_schema(app: str, domain_id: str) -> list` — Le schéma de réglages de ce domaine : celui qu'il nomme, sinon le principal de l'app.
  - `home_domain(app: str) -> str | None` — Le domaine qui porte le schéma PRINCIPAL de l'app — celui d'un réglage du volet HORS schéma
  - `app_schemas(app: str) -> list` — `[(domaine | None, schéma)]` — TOUS les schémas de réglages de l'app : le principal
  - `element_domain(element) -> str | None` — Le domaine d'un ÉLÉMENT, dérivé de ce qui est déjà déclaré : la surface de son modèle
  - `element_domain_or_first(element) -> str | None` — Le domaine d'un élément (`element_domain`), sinon le PREMIER que son app déclare — celui
  - `element_schema_name(element) -> str` — Le nom du schéma de réglages du domaine d'un élément (`element_domain_or_first`), '' : le
  - `element_schema(element) -> list` — Le schéma de réglages d'un ÉLÉMENT — celui du domaine où il se range, de son app (une
  - `domain_filter(app: str, domain_id: str)` — Les éléments de ce domaine EN BASE : `callable(queryset) -> queryset`, ou None quand le
  - `domain_birth_field(app: str, domain_id: str) -> tuple | None` — `(champ, valeur)` à poser sur un élément NAISSANT pour qu'il soit de ce domaine — la lecture
  - `domain_filters(app: str, surface: str) -> dict` — `{domaine: filtre}` des domaines qui PARTAGENT la surface `surface` ({} quand elle n'en sert
  - `accepts(app: str, domain_id: str) -> tuple` — Catégories média (MEDIA_CATEGORIES) que ce domaine prend en ENTRÉE.
  - `domain_for_category(app: str, categorie: str) -> str | None` — Domaine d'une app capable d'accueillir cette catégorie média — base du ROUTAGE d'un
  - `file_nature(app: str, domain_id: str, path) -> str | None` — La nature d'un fichier DANS ce domaine — la clé que ses routes de backend lisent
  - `domain_nature(app: str, domain_id: str, path) -> str | None` — La nature d'un fichier DÉJÀ REÇU, lue par ce domaine — `file_nature` sans la porte : un
  - `arrival_domain(app: str, path) -> str | None` — Le domaine qui REÇOIT un FICHIER arrivé hors de sa card, par sa NATURE — importeurs du
  - `sent_file_domain(app: str, path) -> str | None` — Le domaine où arrive un fichier ENVOYÉ à l'app (« Envoyer vers », importeurs du gestionnaire
  - `arrival_domains(app: str) -> list` — Les domaines qui REÇOIVENT un fichier arrivé hors de leur card (`arrival_domain`), dans
  - `surface_file_nature(app: str, surface: str, path) -> str | None` — La nature d'un fichier qui entre par une SURFACE (la vue d'upload d'une famille de routes,
  - `surface_source_nature(app: str, surface: str, source) -> str | None` — La nature d'une SOURCE (une URL, la ligne d'un lot) qui entre par une surface, AVANT que son
  - `mode_param(app: str, domain_id: str) -> str` — Le param du schéma qui porte le mode de ce domaine ('' si le domaine n'en déclare pas).
  - `options_mode_for(app: str, domain_id: str) -> dict` — La déclaration `Param.options_mode` d'un select de modèle borné par le mode de ce
  - `mode_model_filter(app: str, domain_id: str, mode_id: str) -> dict` — Ce que le mode impose au MODÈLE, dans le vocabulaire de `model_selector.matches_inputs` :
  - `resolve_inputs(porteur: dict) -> list` — Détaille les entrées d'un MODE ou d'un DOMAINE (définitions `INPUT_TYPES`).

### Déclaration du volet par la page

Une page DÉCLARE les sections du volet droit qu'elle garde (retrait, jamais ajout) ; sans déclaration, l'état d'avant — les apps n'écrivent rien (context processor volet_defaut). 2026-10-28 : ses sections sont des panneaux de la disposition COMMUNE (`wama-brick-layout.js`, sans grille au centre) — réordonnées, retaillées, imbriquées, épinglées à un bord, gardées par compte et par page (`PANEL_SLOTS`, route `panel_layout`, validées par `clean_layout`) ; le volet reste celui d'avant tant que le compte n'a rien disposé, une section masquée retire son panneau (`setShown`) ; `arrangeable=False` pour une page qui a sa disposition (surface) ou la fera brique par brique (cam_analyzer) — scénario `common.panel_layout`. Même jour, étape ④ : la card d'entrée, la progression, la barre de la file et la file d'une page d'app sont les briques de la grille du centre, dans la même disposition (`centre_slots`, un jeu par domaine, marques `data-wama-brick` posées par les pièces communes ; à la hauteur de leur contenu sauf la file) — scénario `common.centre_layout`. 2026-12-01 (`WAMA_VOLETS §3-ter` marche ①) : une brique se RETIRE de la page par la croix de son titre, gardé avec la disposition (`removed`, `clean_layout`) et ramené par « Par défaut » — l'assistant aussi (`remove_brick`, une aiguille page ou surface : `layout_home`). 2026-12-06 (`WAMA_VOLETS §3-ter`) : l'AGENCEMENT d'une page — ce qu'un compte y change, dit contre la page d'origine (`origin_changes`), écrit par UNE fonction (`keep_layout`) — se partage, s'adopte, et, proposé par tout compte puis validé par un administrateur, devient son défaut (`default_layout`, registre `page_layouts`, une page : Mon atelier › Agencements)

- **Domicile** : `wama/common/utils/volet.py` · **doc** : [docs/construction/ui/WAMA_VOLETS.md §8](../construction/ui/WAMA_VOLETS.md)
- **Module** : Déclaration du VOLET DROIT par la page — `WAMA_VOLETS.md §8 n°2`.
- **API publique** (47) :
  - `volet(*, tete: bool=False, medias: bool=True, parametres: bool=True, actions: bool=True, arrangeable: bool=True, header: bool=True, left: bool=True, footer: bo…` — Déclaration de volet, toujours COMPLÈTE (cf. le pourquoi dans l'en-tête du module) — et, depuis le
  - `class PanelSlot` — Une section du volet comme emplacement de la disposition commune : la COLONNE du volet
  - `card_bricks() -> dict` — Les briques de SURFACE que le volet monte pour la card qu'on y regarde, `{section: brique}` —
  - `direct_bricks() -> list` — Les briques de Direct, dans l'ordre déclaré — seulement des briques du CENTRE connues du
  - `centre_slots(page: str) -> tuple` — Les briques du centre de la page `page` : un jeu par domaine quand l'app en a plusieurs
  - `left_slots() -> tuple` — Les briques du volet GAUCHE (2026-12-24, `WAMA_VOLETS §3-ter`, 4.4) : ce que CONTIENT la brique
  - `declaration(page: str) -> _PanelDeclaration` — Les emplacements de la page `page` : les sections du volet droit, les briques du centre, puis
  - `brick_opacity(user) -> int` — L'opacité des briques de ce compte, cadenas fermé (0 à 100) ; `DEFAULT_OPACITY` sans compte ou sans
  - `save_brick_opacity(user, value) -> int` — Garde l'opacité choisie, `None` revient au défaut ; `ValueError` pour ce qui n'est pas de 0 à 100.
  - `page_key(request) -> str` — La page dont on garde la disposition du volet : l'espace de noms de sa route — le plus
  - `layout_of(user, key: str, read: tuple | None=None) -> dict` — La disposition du volet que `user` a gardée pour la page `key` (`clean_layout`), `stored` à
  - `lets_arrange(declared, level: str) -> bool` — La page `declared` laisse-t-elle faire ce que demande le niveau `level` (`surfaces.ARRANGE_LEVELS`),
  - `beyond_level(page: str, declared, layout: dict) -> str` — Le niveau que demande la disposition `layout` et que la page ne laisse pas (`surfaces.ARRANGE_LEVELS`), dit
  - `read_layout_settings(user, app: str, setting: str, page: str, *more: str) -> tuple` — `(disposition gardée, pk choisi, …)` de la page `page` pour `user` — et les réglages `more` — LUS ENSEMBLE : un réglage
  - `chosen_layout(user, page: str, declared, pk) -> dict | None` — L'agencement que `user` a CHOISI pour la page `page` (« Choisir », la page « Agencements »)
  - `choose_layout(user, home: dict, pk: int) -> None` — `user` CHOISIT l'agencement `pk` pour la page `home` (`layout_home`) : sa disposition gardée
  - `choice_of(user, home: dict)` — Le pk de l'agencement que `user` a choisi pour la page `home`, ou None.
  - `kept_or_default(page: str, declared, kept: dict) -> dict` — La disposition gardée `kept`, sauf quand elle ne change RIEN à ce que la page déclare et
  - `kept_unless_default(page: str, declared, kept: dict) -> bool` — Faut-il GARDER la disposition `kept` qu'un compte enregistre (`clean_layout` fait) ? Non
  - `keep_layout(user, home: dict, raw: dict) -> dict` — GARDE pour `user` la disposition `raw` de la page `home` (`layout_home`) : validée par la
  - `layout_mark(layout: dict) -> str` — L'EMPREINTE de la disposition qu'un compte garde, telle qu'on vient de la lire ; '' quand il n'en garde
  - `keep_sent(user, home: dict, raw: dict) -> dict` — L'enregistrement d'une PAGE ouverte (`home` lue pour `user`) : elle envoie sa disposition entière, qui
  - `reset_to(page: str, declared, layout: dict) -> dict | None` — Ce que « Par défaut » du bandeau du cadenas appelle quand le défaut de la page est un
  - `declared_layout_of(declared) -> dict` — La disposition que la page `declared` DÉCLARE (`surfaces.declared_layout`), avec la composition dont
  - `is_arranged(layout: dict) -> bool` — Le compte a-t-il disposé ce volet ? Sinon il reste celui d'avant, sans grille — une brique
  - `layout_config(request) -> dict | None` — Ce que `wama-panel-layout.js` lit (`base.html`) ; None sans compte ou sans page nommée.
  - `always_there(brick) -> bool` — La brique de page est-elle sur TOUTES les pages ? Oui quand la page de base la charge — son
  - `own_page(brick) -> str` — La clé de page (`page_key`) d'une brique qui a SA page (`found_by`, 2026-12-08) : le dossier
  - `page_groups() -> list` — Les PAGES où des briques de page se retrouvent ensemble, `[(où, [clés])]` (2026-12-08) — ce
  - `page_controls_config(request=None) -> dict` — Ce que les CONTRÔLES DE PAGE lisent (`wama-page-controls.js`, `base.html`, 2026-10-29) : les
  - `page_bricks(page: str, user=None) -> dict | None` — Les BRIQUES d'une page, telles que l'assistant les dit (`tool_api.get_page_bricks`,
  - `app_pages(app: str) -> dict` — Les PAGES d'une app, telles qu'elle les déclare (2026-11-15, décision de Fabien pour la
  - `reset_layout(user, page: str) -> bool` — Remet la disposition de la page `page` (ou de la surface `<app>.<clé>`) à son DÉFAUT, pour
  - `arranged_pages(user) -> list` — Les pages que `user` a DISPOSÉES (2026-12-05, `WAMA_VOLETS §3-ter` marche ⑤) — celles dont
  - `changes_to_default(home: dict) -> tuple` — `(changes, défaut)` : ce que la disposition d'un compte (`home`, `layout_home(page, user)`)
  - `page_identity(home: dict) -> dict` — Comment une page se NOMME, pour qui lit ses dispositions (la page « Agencements ») :
  - `origin_changes(home: dict, raw: dict) -> list` — Ce que la disposition `raw` change à la page d'ORIGINE `home` (`layout_home`), telle que
  - `arrangers_of(page: str) -> list` — Les comptes dont la disposition de la page `page` passe DEVANT son défaut et en DIFFÈRE —
  - `layout_changes(declared, layout: dict, base: dict | None=None) -> list` — Ce qu'une disposition gardée CHANGE à une disposition de BASE de la page (2026-12-06,
  - `default_layout(page: str, declared) -> dict` — La disposition PAR DÉFAUT de la page `page` (2026-12-06, `WAMA_VOLETS §3-ter`, décision de
  - `system_layouts(page: str, declared) -> list` — Les agencements SYSTÈME de la page `page` (`PageLayout` sans propriétaire), le plus
  - `added_bricks(user) -> dict` — `{surface: [clés]}` des briques que `user` a AJOUTÉES, page par page — ce que confronte
  - `reset_all_layouts(user) -> list` — « Tout rétablir » (marche ⑤) : chaque page que `user` a disposée reprend la disposition
  - `remove_brick(user, page: str, brick: str) -> dict` — RETIRE une brique de la page `page` (ou de la surface `<app>.<clé>`) pour `user` — le geste
  - `add_brick(user, page: str, brick: str) -> dict` — POSE une brique sur la page `page` (ou la surface `<app>.<clé>`) pour `user` — le geste de la
  - `arrangement(page: str, user) -> dict` — Comment la page `page` est DISPOSÉE pour `user`, dite pour l'assistant (2026-12-23) : ses
  - `arrange_brick(user, page: str, gesture: str, brick: str, target: str='', **how) -> dict` — JOUE un geste d'agencement sur la page `page` (ou la surface `<app>.<clé>`) pour `user`
  - `palette(page: str, user) -> dict | None` — La PALETTE des briques d'une page (2026-12-05, `WAMA_VOLETS §3-ter`, décision du 2026-12-01 :
  - `layout_home(page: str, user=None) -> dict | None` — OÙ se garde la disposition d'une page de briques, désignée par sa clé — une page (`page_key` :

### Entrée de file (card seule OU lot)

Décide, pour une entrée de file, si elle s'affiche en card unique ou en card MÈRE avec ses filles repliables — et rend l'un ou l'autre. Le bloc vivait recopié À L'IDENTIQUE dans les gabarits d'app (10 au dernier compte — le partial fait foi) ; il n'a pu être centralisé (2026-08-25) qu'une fois deux verrous levés : `is_unitary` adopté (la décision se lit sur le modèle) et `elem` (les cards filles reçoivent leur élément sous le MÊME nom — avant, 8 graphies). Signature à 3 paramètres : `card_template`, plus `collapse_prefix` et `batch_key` pour la seule app à deux files sur une page (enhancer audio). ⚠ Tout le reste TRAVERSE PAR LE CONTEXTE — les ~9 paramètres de `_batch_card.html` sont fournis par l'app et passent au travers, sinon la signature atteindrait la quinzaine. Apparence uniformisée sur le TRANSCRIBER (référence), conforme à `CARD_DESIGN §11.2` (famille de lot = cyan #0dcaf0) : les 3 couleurs et 2 habillages qui coexistaient étaient des séquelles d'implémentations successives. Depuis le 2026-09-15 l'entrée porte `data-card-url` : quand une suppression réduit un lot à une card, `queue-actions.js` la redemande au serveur et la file se met à jour sans rechargement de la page (la vue dit l'état du lot : `batch_common.batch_state` ; la position d'une card seule : `is_batch_child`)

- **Domicile** : `wama/common/templates/common/_queue_entry.html` · **doc** : [docs/construction/ui/CARD_DESIGN.md §11.2](../construction/ui/CARD_DESIGN.md)

### File d'attente (front)

Comportements communs des files : collapse de batch persisté, mode Solitaire (accordéon), toggle Ligne/Mosaïque, les 3 densités et le modificateur PILE (CARD_DESIGN §11.4/§11.9), focus card, clearCards, data-wama-*, et ENTRER dans un lot dérivé au-delà de deux étages (fil d'Ariane, D9). Et la FILE elle-même, pièce unique depuis le 2026-10-20 (`_queue.html` : barre, conteneur, entrées, état vide — routes lues sous leurs orthographes admises, état vide TOUJOURS rendu et basculé ici) : les dix apps et le générateur l'incluent

- **Domicile** : `wama/common/static/common/js/wama-queue.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)

### Formats de téléchargement (⬇ late-binding)

Vocabulaire commun des formats choisis AU TÉLÉCHARGEMENT (libellé, icône, groupe) + split-button dérivé de la déclaration export_binding — pendant late-binding d'output_formats ; 6ᵉ action de card. Depuis le 2026-09-18, porte aussi le REGISTRE des builders de rendu (`register_export_builder`, un par app late-binding, chemin pointé résolu à l'usage) : c'est ce qui permet au geste médiathèque de rendre le format choisi par LE MÊME code que le ⬇. Depuis le 2026-10-02 le ZIP de LOT lit les deux mêmes déclarations (fabrique `make_batch_views`, format borné par `requested_format`, bouton de la card mère rendu par ce même ⬇) : les trois niveaux — card, lot, barre de file — parlent `?format=`. Depuis le 2026-10-13 la visionneuse commune offre les mêmes formats, et ce qu'un ÉLÉMENT ne peut pas rendre se déclare (`register_export_missing` : le `json` du reader sans résultat brut), lu par le ⬇ de la card (`item=`) et par elle. Depuis le 2026-11-10, le registre du rendu COMBINÉ d'un lot (`register_lot_builder`, `combined_formats` : les pages d'une partition en une partition), offert dans le menu du ⬇ unique de la card mère (tag `lot_combined`, `lot_menu`) ; et, pour TOUTE app, le PDF d'un lot dont les résultats sont des pages (`combine_lot`) — le PDF étant la sortie déclarée de la nature image (`CONVERTER_OUTPUT_FORMATS`), non un format de téléchargement ; et, pour toute app qui rend ses éléments, leurs textes réunis en un document (`_joined_texts`). Depuis le 2026-11-27, le CONTENU de l'archive au choix (`lot_content_entries` : tout par dossier de card, les entrées, chaque sortie d'étape — servi par `ResultArchive.add_contents`). Depuis le 2026-12-02, « les entrées » sont ce que la card a REÇU — le fichier de chacun de ses ports et sa consigne en `.txt` (`port_fields.card_inputs`) —, le ⬇ d'UNE card offre les mêmes contenus (`card_content_entries`, `download?content=`), et une sortie d'étape JSON qu'une surface montre comme texte est offerte (`surfaces.text_fields` : paroles horodatées). `file_formats` dit en quoi se rend le fichier d'une étape : une partition (`score_export`), des mots horodatés (`subtitles`, 2026-12-04)

- **Domicile** : `wama/common/utils/export_formats.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md §6.3](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : Vocabulaire COMMUN des formats de TÉLÉCHARGEMENT — libellé, icône et regroupement.
- **API publique** (28) :
  - `entry(value: str) -> dict` — Décrit UN format. Un format inconnu du vocabulaire reste affichable (repli neutre) —
  - `entries(formats, available=None) -> list[dict]` — Liste ordonnée d'entrées prêtes pour `common/_download_button.html`.
  - `entries_for_app(app_name: str, available=None) -> list[dict]` — Idem, en lisant la déclaration de l'app — l'appelant n'a que son nom à donner.
  - `register_export_missing(app_name: str, missing) -> None` — `missing` : `(élément) -> itérable des formats déclarés` que CET élément n'a pas.
  - `available_formats(app_name: str, item)` — Les formats déclarés que `item` peut rendre, ou None (= tous ceux que l'app déclare).
  - `requested_format(app_name: str, query) -> str` — Le format DEMANDÉ à un téléchargement d'une app late-binding, lu dans la query du bouton ⬇
  - `download_response(app_name: str, item, query, stem: str)` — Le ⬇ d'UN élément d'une app late-binding : le format DEMANDÉ (`requested_format`, borné aux
  - `attachment(data, ext: str, stem: str)` — La réponse qui sert `data` en fichier `<stem>.<ext>`, au type du vocabulaire — celle d'un
  - `rendered_stem(app_name: str, instance, source_name: str='') -> str` — Souche du nom d'un rendu late-binding — la convention du téléchargement
  - `is_late_binding(app_name: str) -> bool` — L'app choisit-elle son format AU TÉLÉCHARGEMENT (`export_binding='late'`, §6.4) ?
  - `register_export_builder(app_name: str, builder) -> None` — `builder` : callable `(instance, fmt) -> (ext, bytes) | None`, ou son chemin pointé
  - `export_builder_for(app_name: str)` — Le rendu déclaré par l'app, ou `None`. Une app early-binding n'en déclare pas : son
  - `register_lot_builder(app_name: str, builder, formats) -> None` — `builder` : `(éléments, fmt) -> (ext, bytes) | None` — UN fichier fait des résultats des
  - `lot_builder_for(app_name: str)` — Le rendu combiné déclaré par l'app (`register_lot_builder`), ou None.
  - `step_outputs(item, on_disk=True) -> list` — Les FICHIERS que les étapes du pipeline de l'élément ont écrits (`ProcessSpec.outputs`) et
  - `has_declared_result(item)` — L'élément porte-t-il un résultat que sa spec de détail déclare (`result_file` ou la
  - `offers_inputs(item) -> bool` — La card porte-t-elle de quoi remplir « Les entrées » de son archive ? Sans le disque (le menu
  - `lot_content_entries(lot_url: str, items) -> list` — Les CONTENUS qu'un lot offre à son ⬇, à côté de l'archive de ses résultats (2026-11-27,
  - `card_content_entries(item, url: str) -> list` — Les CONTENUS qu'UNE card offre à son ⬇, à côté de son résultat et de ses sorties d'étapes
  - `file_formats(found: dict) -> tuple` — Les formats dans lesquels le fichier `found` (`step_outputs`) s'emporte, le plus lisible d'abord :
  - `step_output_file(found: dict, fmt: str='', title: str='')` — `(nom, donnée)` d'une sortie d'étape (`step_outputs`) : le fichier tel quel (son chemin), ou
  - `download_links(app_name: str, item) -> list` — Ce que le ⬇ d'une card offre, en données : `[{label, url, formats?}]` — les formats de son
  - `step_output_entries(item, url: str) -> list` — Les entrées du menu ⬇ d'une card pour ses sorties d'étapes (`step_outputs`) : l'adresse de
  - `result_pages(item) -> list` — Les fichiers résultats DÉCLARÉS de `item` (`send_to.result_paths`, la lecture du ZIP et
  - `combined_formats(app_name: str, items) -> list` — Les formats en lesquels les éléments `items` d'un lot se combinent en UN fichier : ceux du
  - `combined_url(lot_url: str) -> str` — L'adresse du fichier combiné d'un lot : celle de son ZIP (`batch_download`), `combine=1`
  - `lot_menu(app_name: str, lot_url: str, items, ready: bool) -> list` — Les entrées du bouton ⬇ UNIQUE de la card mère d'un lot (2026-11-10, Fabien : un bouton qui
  - `combine_lot(app_name: str, items, fmt: str, item_label=None)` — `(ext, bytes)` du fichier combiné des `items` au format `fmt`, ou None — le rendu déclaré de

### Gestes au pointeur (glisser, défiler, pincer, appui long)

Montée par base.html, pour toute page des trois mondes (ROADMAP §27, étape 3, 2026-10-16). Trois choses : (1) `WamaGestures.track(el, {start, move, end, pinch})` suit un pointeur sur une surface qui dessine elle-même — seuil entre clic et glisser, boutons de souris filtrés, PINCEMENT à deux doigts ; Pointer Events, donc souris, stylet et doigt par le même code (canvas du studio, onde de l'éditeur du transcriber) ; (2) le glisser HTML5 AU DOIGT, sur tout `[draggable="true"]` : appui long puis le doigt bouge → `dragstart`/`dragover`/`drop`/`dragend` avec un `dataTransfer` réel, vignette qui suit, liste qui défile au bord — la file, la palette du studio et l'ordre des segments marchent au doigt sans une ligne chez eux, et la souris garde son glisser natif ; (3) l'APPUI LONG : l'infobulle (`title`) d'une commande sans la déclencher, sinon un `contextmenu` (menu de card, arbre — l'iPad n'en émet pas) ; sur ce qu'on glisse, il soulève : bouger glisse, relâcher ouvre le menu. Une page n'écrit ni `touchstart` pour un geste porté ici, ni mousedown/mousemove pour suivre un glisser ; mesuré chaque nuit sur de vrais événements tactiles par `common.gestures.touch`, et les mêmes pages à la souris par `common.gestures.mouse` (la garde du PC)

- **Domicile** : `wama/common/static/common/js/wama-gestures.js` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)

### Glisser-déposer et sélection multiple de la file

Les QUATRE gestes de manipulation directe, hérités par les 12 apps sans qu'aucune n'écrive une ligne : déposer SUR une card change l'APPARTENANCE (entrer dans un lot / en former un), déposer ENTRE deux cards change l'ORDRE (file ou lot) ; sélection multiple clic/Ctrl/Maj, qui EST celle de l'inspecteur (une seule sélection dans WAMA — la brique ANNONCE `wama:selection-change`, l'inspecteur REND). Une CASE en tête de chaque card la dessine (2026-10-16) : la cocher AJOUTE à la sélection, comme Ctrl+clic — à la souris sans clavier comme au doigt ; visible au survol, cochée ou dès qu'une sélection est en cours. Le SURVOL d'une card de file est une règle commune (`wama-inspector.css`), aucune app n'écrit le sien. Auto-monté sur `[data-wama-dnd]`, posé par le templatetag `queue_dnd_attrs` : une app qui ne le pose pas garde une file strictement inerte. SortableJS écarté (multi-sélection + fusion sur une card + règle « pas de CDN »)

- **Domicile** : `wama/common/static/common/js/wama-queue-dnd.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md §3bis](../construction/ui/CARD_DESIGN.md)

### Historique annuler / rétablir

Deux piles + plafond + état des boutons + raccourcis Ctrl+Z / Ctrl+Maj+Z / Ctrl+Y. PORTABLE parce que la machinerie ne touche JAMAIS le modèle : elle ne le connaît que par `snapshot()` et `restore(state)`, que l'appelant fournit. La coalescence des rafales de frappe (`burstWindow`) est une OPTION, pas un acquis — elle n'a aucun sens sur un éditeur non textuel, où chaque mutation est déjà atomique. ⚠⚠ La FILE D'ATTENTE ne peut PAS l'utiliser : ses gestes sont commis côté serveur à l'instant du dépôt, il n'y a pas de modèle client à photographier — son « annuler » est un REJEU D'OPÉRATION INVERSE, même mot, mécanisme différent. Les réunir ici donnerait une API qui MENT sur ce qu'elle garantit. DEUX consommateurs, et deux façons de marquer un cran — c'est l'ADOPTION qui l'a révélé : `push()` AVANT la mutation (transcriber, qui marque en tête de chaque opération) et `commit()` APRÈS (studio, dont les 9 opérations passent par UN entonnoir, `persistDraft`). La v1 n'offrait que `push()` : suffisant pour le consommateur dont elle sortait, insuffisant pour le suivant. `silence(fn)` couvre le chargement programmatique, et la garde de RÉ-ENTRANCE vit dans la brique — restaurer c'est muter (`loadGraph`→`clearCanvas`→`removeNode`→l'entonnoir), donc tout consommateur à entonnoir remplirait son historique de son propre travail

- **Domicile** : `wama/common/static/common/js/wama-history.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)

### Import de dossier récursif

Traversée récursive d'un drop/webkitdirectory — brique F2 montée globale (base.html)

- **Domicile** : `wama/common/static/common/js/wama-folder-import.js` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

### Inspecteur contextuel (volet droit)

Trois étages (card / lot / file) : sélection → Infos + preview + actions clonées (cloneActions) + PARAMÈTRES reflétés (initFromSchema : panel read/apply dérivés du schéma, cardSettings via card_gear) ; son aperçu (rendu, faces, visionneuse) vient de la brique `preview` (`media-preview.js`, 2026-10-13 — il l'hébergeait, et recopiait la bascule des faces)

- **Domicile** : `wama/common/static/common/js/wama-inspector.js` · **doc** : [docs/construction/ui/WAMA_VOLETS.md](../construction/ui/WAMA_VOLETS.md)

### Inspecteur — champs de détail

Schéma canonique des infos d'item affichées au volet droit

- **Domicile** : `wama/common/utils/detail_registry.py` · **doc** : [docs/construction/ui/INSPECTOR_DETAIL_FIELDS.md](../construction/ui/INSPECTOR_DETAIL_FIELDS.md)
- **Module** : WAMA Common — Registre des DÉTAILS d'item pour l'inspecteur (miroir de preview_registry).
- **API publique** (12) :
  - `props_icon_for(media_type: str) -> str`
  - `normalize_status(status: str) -> str` — Un statut d'app → le vocabulaire commun. Délègue au domicile (`common/models.py`).
  - `class DetailRegistry`
  - `register_app_detail(app_name, model_class, adapter)` — Enregistre l'adapter de détail d'une app. `adapter(instance) -> dict canonique`.
  - `register_app_detail_spec(app_name, model_class, spec)` — Variante DÉCLARATIVE (A3a) : la registration est une SPEC-donnée, pas un callable.
  - `spec_value(instance, form)` — UNE valeur de spec résolue contre l'instance — le vocabulaire entier tient ici :
  - `spec_schema(instance, spec, app_name)` — Le schéma de réglages d'un ÉLÉMENT : celui que la spec choisit pour lui (`params_schema`,
  - `detail_from_spec(instance, spec, app_name)` — Adapter GÉNÉRIQUE : résout la spec déclarative contre l'instance puis délègue à
  - `settings_from_schema(instance, schema, *, skip=(), carrier=None)` — {libellé: valeur} des réglages POSÉS du schéma — la liste « Réglages » du volet, pour les
  - `requested_and_employed(requested, model_keys) -> str` — « demandé → employé » : le choix tel qu'il se lit, puis les modèles retenus par leur nom du
  - `build_detail(instance, *, source_file=None, source_type=None, engine=None, engine_effective=None, result_file=None, result_files=None, result_role=None, result…` — Assemble le dict canonique d'un item (épine dorsale). Les valeurs vides sont OMISES
  - `unified_detail(request, app_name: str, pk: int)` — Endpoint commun : infos d'un item selon le schéma canonique (miroir de unified_preview).

### Lecteur audio (onde + transport)

Widget autonome : onde canvas (pics serveur ou décodés), play/pause, exclusivité inter-lecteurs et inter-onglets ; monté par la preview dans le volet ET les cards

- **Domicile** : `wama/common/static/common/js/wama-audio-player.js`

### Menu contextuel de card/lot + débordement « … »

Clic droit = la liste COMPLÈTE des actions (+ celles de la SÉLECTION MULTIPLE) ; le « … » de la rangée = le DÉBORDEMENT SEUL, au-delà des 6 actions nominales (bouton édition compris — décision Fabien 2026-09-08). Modèle HYBRIDE : les actions EXISTANTES sont LUES sur le `.btn-group-actions` de la card (contrat de `cloneActions`, donc zéro ligne par app et clic PROXIFIÉ vers le vrai bouton), les TRANSVERSES sont déclarées et leurs URLs viennent de `queue_dnd_attrs` — une route absente n'émet pas son attribut, donc l'entrée n'apparaît pas. Sous-menus en CASCADE, au survol et au clic, le parent restant ouvert (2026-09-14) et DIFFÉRÉS (« Recherche… » puis rempli : il n'attend pas le réseau). Se ferme sur un geste de l'UTILISATEUR hors du menu, jamais sur un `scroll` (un focus programmatique le refermait en 7 ms). 2ᵉ surface : l'arbre de fichiers (`ouvrir()` depuis `filemanager.js`, 2026-09-14), qui obtient depuis le 2026-09-18 les gestes d'ÉLÉMENT (Partager…, Ajouter à la médiathèque…, Ajouter au RAG) sur un fichier de SORTIE par `entreesPourChemin` — le serveur remonte à l'élément (`send_to.item_for_output_path`), les entrées sont CELLES de la card (`entreesPourElement`, une seule liste), posées en ENTRÉE DIFFÉRÉE à la racine du menu (`{chargement, charger}` : « Recherche… » puis remplacement, le menu n'attend pas le réseau). Depuis le 2026-10-14, un fichier qui n'est la sortie de RIEN (dépôt temporaire, entrée d'app, dossier connecté) a « Ajouter au RAG » sur le FICHIER, et une sélection de N fichiers « Ajouter N fichiers au RAG » (`entreesPourChemins`). ⚠ Le menu est posé sur `document.body` : une card vit dans un conteneur à `overflow` qui le rognerait. Le « … » suit les cards INSÉRÉES ou REMPLACÉES après le chargement (observation de la file, 2026-09-15). 3ᵉ surface (2026-12-08, `CARD_DESIGN §4bis`) : les tuiles de REGISTRE (`mountRegistry`), montées par la déclaration du volet (`data-wama-inspecte`), avec leurs seules actions de rangée — et le volet de registre les clone en tête (`cloneActions`)

- **Domicile** : `wama/common/static/common/js/wama-card-menu.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)

### Métronome (outil, et sa brique)

Fait ENTENDRE les temps d'un axe — un outil à part entière, autonome, utilisable partout où il y a une ligne de temps (2026-12-06, Fabien : « une brique fonctionnelle autonome dans le commun […] des pulsations cardiaques […] un rythme de signal dans le monde data ») : clics programmés sur l'horloge du son (Web Audio) ; la SOURCE de ses temps (une grille posée sur l'axe, choisie par sa clé, ou le tempo réglé) ; le SON (clic, bois, bip, battement de cœur, fichier de la médiathèque) ; la DIVISION dans les deux sens (un temps sur n, ×2/×3/×4) ; le niveau ; son, division et niveau gardés d'une page à l'autre. UN panneau de réglage (`panel`), ouvert par trois portes : la flèche à côté du bouton de tout transport (`menu`), le menu de la zone temporelle, la brique de surface `metronome` (posable sur toute page qui a une ligne de temps — `UIBrick.fits_axis`). Il ne connaît aucun média : il lit l'axe

- **Domicile** : `wama/common/static/common/js/wama-metronome.js` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

### Onglets « À propos » et « Aide » d'une app

Ce que l'app DÉCLARE (résumé, fonctionnalités, aide propre — jamais un nom de modèle) et ce qui se DÉRIVE : moteurs actuels (la lecture de « Modèles et publications »), RAPPORTS publiés qui la concernent (`common/reports.py`, avec la date écrite par leur générateur), entrées, sorties, capacités du catalogue, ORIGINE (WAMA et son monde, lu par `app_identity` et nommé par `world_label`, ou le bac à sable et TOUS ses développeurs). Rendus par le gabarit commun, chargés à l'ouverture de l'onglet (`/common/about|help/<app>/`) ; aucune app ne réécrit ces onglets. Une jumelle lit la déclaration de sa source ; `description_long` du catalogue en dérive

- **Domicile** : `wama/common/app_about.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md §4.3](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : « À PROPOS » et « AIDE » de chaque app — ce qui est DÉCLARÉ, et ce qui se DÉRIVE (2026-11-02).
- **API publique** (8) :
  - `declaration_key(app_id: str) -> str` — La clé de déclaration d'une app : la sienne, ou celle de sa SOURCE pour une jumelle.
  - `declared(app_id: str) -> dict`
  - `origin(app_id: str) -> dict` — D'où vient l'app : WAMA, ou le bac à sable — ses DÉVELOPPEURS (créateur d'abord, puis ceux
  - `short_name(name: str) -> str` — Le nom COURT d'un modèle pour une pastille : avant le tiret qui ouvre sa description
  - `engines(app_id: str, groups=None) -> list` — Les MOTEURS actuels, par groupe (un select de catalogue) : `[{label, names, more}]` — la
  - `reports(app_id: str) -> list` — Les rapports publiés qui parlent de l'app (déclarés dans `common/reports.py`), avec leur
  - `about_facts(app_id: str, groups=None, domain: str=None) -> dict` — Ce que l'onglet « À propos » montre : le déclaré et le dérivé, prêts à rendre.
  - `help_facts(app_id: str) -> dict` — Ce que l'onglet « Aide » montre : les gestes COMMUNS (le gabarit), les capacités déclarées

### Page « Direct » (onglet d’arrivée)

Premier onglet de toute page d'app (`app_modern_base.html`) : les briques DÉCLARÉES qu'il reçoit (`volet.DIRECT_BRICKS` — la card d'entrée, la MÊME brique que dans la file) le suivent (montré : posées dans Direct ; la file montrée : rendue à sa place), la card du domaine montré seule ; l'onglet de la session est retenu (un ajout recharge sur Direct) ; une page disposée garde sa card dans la grille. L'onglet d'ARRIVÉE : l'adresse (`?tab=`), sinon le réglage du compte, sinon la file d'attente tant que Direct n'est pas prête (2026-12-13, `navigation.LANDING_TAB_DEFAULT`). L'élément ajouté est sélectionné (`WamaQueue.focusCard` / `markFocus`, `WamaApp.addToQueue`). La card d'une app à résultat EN DIRECT (`instant_preview`, `has_live_input`) s'y DÉPLIE en deux volets, l'entrée et le résultat côte à côte (`is-unfolded`, 2026-12-01, « à la DeepL »)

- **Domicile** : `wama/common/static/common/js/wama-direct.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)

### Panneau de la cloche

Un clic sur la cloche ouvre ses notifications SANS quitter la page (2026-10-13) : ouvrir, lu / non lu, supprimer (avec « Annuler »), tout lire, et les gestes PROPRES à un type — déclarés par le serveur (STYLE_BY_KIND, ACTIONS_BY_KIND : « Accorder / Refuser » une demande d'accès), la page ne connaît aucun type. Ouvrir le panneau ne marque rien comme lu ; le lien de la cloche reste la page complète (Ctrl-clic)

- **Domicile** : `wama/common/services/notification_panel.py` · **doc** : [docs/construction/exploitation/WAMA_COLLABORATION.md](../construction/exploitation/WAMA_COLLABORATION.md)
- **Module** : Ce que le PANNEAU de la cloche montre d'une notification (`WAMA_COLLABORATION.md §2.3`, 2026-10-13, demande de Fabien : *« quand je clique sur la cloche, une petite fenêtre… je veux pouvoir interagir avec les notifications directement dans la petite fenêtre »*).
- **API publique** (3) :
  - `notification_actions(notification, user) -> list`
  - `notification_payload(notification, user) -> dict` — La notification telle que le panneau la rend : texte, état, style, gestes.
  - `notification_list(user, *, unread_only: bool=False, limit: int=20) -> dict` — Les notifications de `user`, les plus récentes d'abord : `{'unread', 'total', 'items'}`.

### Preview unifiée

Registre d'adaptateurs par modèle : la preview des cards vient du commun, pas des apps ; un MIME `model/…` ouvre la visionneuse 3D commune (`wama-3d-viewer.js`, three vendorisé), chargée À LA DEMANDE par l'importmap — sans importmap, téléchargement (2026-09-13, §17ter trou 2). Les faces entre Entrée et Sortie sont les PROCESS du pipeline de la card, DÉRIVÉES de ce qu'il déclare (`_process_faces`, 2026-10-12 — elles se déclaraient à la main, `register(faces=)`, R119) : libellé du process, résultat lisible (`ProcessSpec.result`, un texte) ou fichiers (`outputs`), rendu par le TYPE du port de sortie — des `detections` dessinées sur l'entrée par `WamaPreviewOverlay` (boîtes, libellés, confiance : des options d'AFFICHAGE de la surcouche, 2026-11-28 — les COUCHES déclarées au choix du compte depuis le 2026-12-19, mécanisme `overlay_layers` ; la face PENDANT porte les détections de son image en donnée, `publish_partial(overlay=)`) ; une face qui montre ce que montre déjà une autre n'est pas une étape de plus. La dernière face qui montre l'entrée est la référence de Comparer, ouvert aux VIDÉOS synchronisées (2026-10-05). La modale porte les mêmes faces d'où qu'on l'ouvre (volet, vignette de card), suit la face PENDANT en direct avec ses vues — par le MÊME suiveur que le volet (`followDuring`) —, et son PLEIN ÉCRAN est elle-même agrandie (la surcouche image seule ne sert plus qu'aux galeries sans élément). Depuis le 2026-10-12 : la face Entrée se lit, comme la Sortie, dans les clés canoniques du detail (`source_file`, sinon `source_text`) sous la règle des ports (travail, sinon prompt, jamais référence) ; UNE fabrique de face fichier (`file_face`, texte d'un .docx extrait) sert les cards ET le filemanager ; un texte inline voyage sous la seule clé `content` ; une card ouvre son entrée par le geste commun `.preview-media-link` (geste nocturne `<app>.preview`). Depuis le 2026-10-13, UNE brique front (`media-preview.js`, `WamaMediaPreview`) porte tout l'aperçu : rendu en ligne (cards, volet, fenêtre de sélection), bascule des faces COMMUNE au volet et à la visionneuse (`sidesBar`, Pendant compris — le volet en avait sa copie), Comparer (`compareFaces`, `compareView` ; fichier par fichier pour une sortie multiple, titré par ses deux fichiers), suiveur Pendant, visionneuse, et UNE navigation : une séquence (les cards de la file, les fichiers d'un dossier du gestionnaire, une galerie) puis les fichiers d'une sortie multiple — ←/→ fichier par fichier puis élément voisin, ↑/↓ d'élément en élément, face gardée, volet resynchronisé à la fermeture ; le volet et le gestionnaire de fichiers en sont consommateurs (geste nocturne `common.preview_navigation`). Depuis le soir du 2026-10-13, la FORME d'un résultat de process se déclare (`ProcessSpec.result_format`) : markdown mis en forme, RAPPORT de cohérence (score coloré, version proposée en regard du texte vérifié), tours de PAROLE (`segments`, le locuteur dans sa couleur) ; la face « Évaluation » (mesure contre la référence, `result_evaluation`) vient APRÈS la Sortie (`sides.after`) ; la visionneuse offre les TÉLÉCHARGEMENTS que l'app déclare (`export_formats`) et compte les mots de toute face texte — ce que portaient les modales propres du describer et du transcriber, retirées (R125, R126). Depuis le 2026-10-20, la CARD suit la face PENDANT comme le volet et la visionneuse — le describer y écrivait seul son texte partiel, le transcriber le recopiait dans le panneau de Speak (R158, R162). Depuis le 2026-11-18, l'aperçu de CHAQUE card est l'AFFICHEUR DE FACES commun (`mountCardFaces`), posé par UN hôte (`common/_card_preview.html`, cards réelles et générateur) : l'Entrée dès qu'elle existe, la face Pendant suivie, la Sortie, les onglets des faces — l'hôte n'était posé qu'une fois la sortie produite, avec un hôte d'attente à part (`data-card-during`, retiré) ; une face PARTITION y est la face « Partition » de la visionneuse (`renderInline`, partout où une face se montre). Depuis le 2026-10-28, la VIGNETTE d'un fichier est une brique (`tileHtml` : l'image, la 1ʳᵉ image d'une vidéo, sinon l'icône de la famille du type), décidée par le type que le serveur résout — lue par la grille d'une sortie multiple, la fenêtre de sélection et la médiathèque, qui l'écrivaient chacune et dont la dernière décidait par la nature de l'onglet (R183). Le même jour, l'AFFICHEUR DE FACES d'un élément devient commun (`faceViewer` : face par défaut, Pendant suivi puis Sortie, onglets, Comparer, double-clic vers la visionneuse) — le volet le portait seul pour son hôte unique ; il l'emprunte, et chaque ligne de job de l'échange de l'assistant le monte sous sa barre (geste `common.preview_chat_job`). Depuis le 2026-11-05, une VIDÉO de l'aperçu suit l'AXE de temps commun (`playOnAxis` : la vidéo seule, les deux de Comparer sur le même axe — l'ancien `syncVideos` retiré), l'horloge passe d'une face à l'autre par l'axe, la visionneuse passe à l'axe les touches du magnéto (Espace, J/K/L, Début/Fin) et la surcouche dessine l'image PRÉSENTÉE (`requestVideoFrameCallback`) — précision mesurée par `common.preview_sync`. 2026-11-19 (Fabien : « l'aperçu ouvert en modale ne garde pas les sélections de l'aperçu de la card ») : un aperçu EN LIGNE qui ouvre la visionneuse (double-clic sur la card, `faceViewer.open` du volet et de l'échange) lui passe ce qu'il tient — position, lecture en cours, audio écouté d'une partition (`_heldBy`, `_openHeld`) —, le passage que la visionneuse fait déjà d'une face à l'autre ; l'horloge d'un hôte se lit au lecteur audio COMMUN avant tout `<audio>` du DOM (`_hostMedia`). 2026-12-24 (ordonnanceur de lot, `ROUTE §10.6` 4.5) : l'aperçu d'une card AVANCE à chaque fin d'étape — le côté réservé `latest` rend la face de la dernière étape finie et à jour de la chaîne (`_latest_side`, lue de `AppPipeline.up_to_date`), une card en cours la demande au lieu de son Entrée, et le point d'état d'une étape qui passe au vert (`data-s`) la fait redemander (`faceViewer.advance`) ; une face choisie à la main reste, ses onglets se complètent (geste `common.preview_step_end`)

- **Domicile** : `wama/common/utils/preview_registry.py`
- **Module** : WAMA Common - Preview Registry
- **API publique** (2) :
  - `class PreviewRegistry` — Central registry for preview adapters.
  - `create_simple_adapter(file_field: str='input_file', duration_field: str=None, width_field: str=None, height_field: str=None, properties_field: str=None)` — Create a simple adapter function for common model patterns.

### Progression & ETA (front)

Moteur ETA par débit observé + barres aux 3 niveaux : card, batch, globale — la globale lit son adresse de la déclaration (`queue_context`) et démarre seule, une par domaine (2026-11-01). Le bloc d'une card RENDU EN JS (`WamaApp.progressBlockHtml` / `paintProgress`, 2026-11-06) : la ligne d'un job dans l'échange de l'assistant et la card d'un modèle en cours d'installation

- **Domicile** : `wama/common/static/common/js/wama-eta.js` · **doc** : [docs/construction/suivi/journal/2026-07.md §10](../construction/suivi/journal/2026-07.md)

### Présentation des états

L'APPARENCE d'un état (libellé, classe de badge, classe de texte, icône) déclarée UNE fois et poussée au client (`window.WAMA_STATES`, par le processeur de contexte global — le mécanisme qui sert déjà `WAMA_APP_CATALOG`) : gabarits, maps JS et inspecteur en DÉRIVENT au lieu de la recopier. Mesuré le 2026-09-18 : CINQ écritures du même fait, dont une DANS le commun (le ternaire de `wama-inspector.js`, qui ne connaissait que 4 états sur 7). ⚠ Le VOCABULAIRE (valeurs, libellés, alias) reste au domicile du modèle : ce module l'IMPORTE et n'ajoute que l'UI — la couche modèle n'a pas à connaître `bg-warning`. Les couleurs, elles, restent au CSS

- **Domicile** : `wama/common/utils/state_presentation.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.6](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : La PRÉSENTATION d'un état — UNE déclaration, plusieurs consommateurs.
- **API publique** (2) :
  - `states() -> list` — Les états AFFICHABLES, dans l'ordre : `DRAFT` puis les six du vocabulaire commun.
  - `js_payload() -> dict` — Ce que le CLIENT reçoit — même source que les gabarits, donc rien à resynchroniser.

### Rapports publiés

Les rapports servis à `/reports/<slug>/` (évaluations de modèles, analyses) se DÉCLARENT une fois — gabarit, titre, apps dont ils parlent (aucune pour un rapport TRANSVERSAL, que seul le menu porte). Le menu « Présentations & annexes » de l'accueil les liste, l'onglet « À propos » d'une app montre les siens ; leur date se LIT dans la page, où le générateur l'écrit (`scripts/reports/`). 2026-12-21 : leurs SCHÉMAS explicatifs ont une grammaire commune (`schema_drawing.py` : vue de côté et perspective, symboles, cotes, légende, couleurs = jetons `--sch-*` de l'enveloppe) ; une app déclare les siens dans `<app>_schemas.SCHEMAS`, chacun avec ce qu'il explique (passes, familles de bascules, résultats). 2026-12-24 : un rapport qui lit une échelle de mesure DÉCLARE laquelle (`reads`) et son générateur (`builder`) ; le banc le régénère après chaque mesure rangée (`rebuild_reports_reading`) — il se complète au fil des mesures

- **Domicile** : `wama/common/reports.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md §Rapports d'évaluation GÉNÉRÉS](../construction/ia/WAMA_QUALITE.md)
- **Module** : Les RAPPORTS publiés par WAMA — une déclaration, lue par tous ceux qui les montrent.
- **API publique** (6) :
  - `published_pages() -> list` — Les pages PUBLIÉES de l'accueil, dans l'ordre de son menu : présentations, rapports,
  - `report_date(slug: str) -> str` — La date du rapport telle que son générateur l'a écrite (« généré le 16 octobre 2026 »),
  - `report_evaluations(slug: str) -> dict` — Ce que le rapport évalue, lu dans la page : `{clé de modèle: [échelle interne, …]}` — vide
  - `reports_for(app_key: str) -> list` — Les rapports qui parlent de l'app (sa clé de déclaration) : `[{slug, label, date, url}]`.
  - `rebuild_reports_reading(metric: str) -> list` — Régénère les rapports qui lisent cette échelle (`REPORTS[…]['reads']`, par leur `builder`),
  - `reports_evaluating(model_keys) -> dict` — Les rapports qui évaluent chacun de ces modèles : `{clé: [{slug, label, date, url,

### Repli des volets latéraux par leur frontière

Un clic sur la FRONTIÈRE d'un volet (explorateur, panneau) le replie ou le rouvre, sur toute page : au repos rien de plus que le liseré, au survol une ligne et une pastille à chevron qui suit le pointeur ; volet replié, sa BANDE de 28 px qui le nomme (2026-12-24), une trace fine sur écran étroit. État par NAVIGATEUR (localStorage), appliqué avant le premier rendu. La place des volets a une SOURCE UNIQUE : les marges `--wama-left-gutter` / `--wama-right-gutter` (la bande replié, 0 sur écran étroit ou sans volet) que lisent le corps, l'en-tête et les barres fixes des pages ; une règle qui se calerait sur la largeur brute d'un volet est refusée par `tests_panel_toggle`. Au doigt (tablette), la pastille reste visible. Après chaque bascule : `resize` + `wama:panels`. DEUX CONTEXTES DE LARGEUR (2026-10-12) : sous le point de rupture `lg` de Bootstrap (tablette en portrait, fenêtre étroite), volets repliés d'office, un seul ouvert à la fois, mémoire à part — le choix fait en grand n'est jamais écrasé (`WamaPanelsContext`, posé par base.html avant le premier rendu). La barre du haut et le pied sont des grilles `1fr auto 1fr` : rien ne s'y chevauche, les libellés s'effacent derrière leur icône quand la barre manque de place (requête de conteneur) ; mesuré chaque nuit par `common.layout.tablet`. LA LARGEUR (2026-12-23) : disposition déverrouillée, la frontière se TIRE (ou ← →), la largeur est gardée avec la disposition de la page (`follow`, `surfaces.SIDE_PANELS`) et posée avant le premier rendu (`_side_panels.html`). LA PLACE (`place`, 2026-12-25) : un volet se range comme une brique épinglée — à tout bord, contre l'autre volet (`inner`), en onglet de l'autre, dans une autre fenêtre (`sendAway`)

- **Domicile** : `wama/common/static/common/js/wama-panel-toggle.js` · **doc** : [docs/construction/ui/WAMA_VOLETS.md](../construction/ui/WAMA_VOLETS.md)

### Règles des segments (portions de temps bornées)

Les règles d'une suite de SEGMENTS (le type `segments`), sans DOM donc testées sous V8 : scinder et fusionner en gardant les mots horodatés, les silences, une borne qui n'avale jamais sa voisine, la sévérité d'un segment, le recalage demandé au serveur. Déplacées de la page de correction du transcriber le 2026-10-21 ; partagées par la liste des segments, la ligne de temps, l'écriture à la lecture et les intervenants

- **Domicile** : `wama/common/static/common/js/wama-segments.js` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

### Résultat instantané de la saisie

Dans la zone du résultat en direct de la card d'entrée (`[data-wama-live-result]`, seconde colonne dans « Direct » depuis le 2026-12-01, partagée avec le texte du micro — `WamaInputSlots.wakeResult`), ce que l'app rendrait — PENDANT la frappe, sans rien mettre en file. Capacité d'app DÉCLARÉE (`instant_preview`, lue par `instant_result_url`) ; une source, la route `instant` du manifeste, d'où dérivent la vue générée (la glu `tasks.instant_result` sur un élément NON enregistré, réglages par la cascade de l'ajout), sa route et le trou de glu. Délai de saisie, seule la dernière réponse s'affiche (`CARD_DESIGN §11.11 D bis`). Un résultat SONORE (nature de sortie déclarée, `ports.entry.result`, 2026-12-01) se demande au geste « Écouter » et se joue EN FLUX (mode `listen`) — le Synthesizer, qui y a perdu son aperçu de voix (R266)

- **Domicile** : `wama/common/static/common/js/wama-instant.js` · **doc** : [docs/construction/ui/CARD_DESIGN.md](../construction/ui/CARD_DESIGN.md)

### Schéma de paramètres

Source unique des réglages d'app : volet droit, modales (item ET lot, `context`) et DÉFAUTS APPLICABLES d'un élément naissant (applicable_defaults, filtre show_if au vocabulaire du moteur JS) sont dérivés de lui. Depuis le 01/09 il porte AUSSI LA cascade des valeurs effectives (effective_settings : défauts du schéma ← preset ← réglages POSÉS — formulation Fabien, ROADMAP §23.2bis) : la base ne stocke que le POSÉ (vide = « le preset décide »), les défauts restent au schéma — c'est ce qui rend un preset POSSIBLE, et ce qui a remplacé resolve_options du converter + les défauts en dur des backends. Depuis le 12/10 (ROUTE §10.6 3.3bis, R1) c'est LA forme de tous les mondes : le pont `param_from_spec` projette les `ParamSpec` d'une fonction sans perte (depuis le 15/12 un `ParamSpec.task` y devient le select de catalogue de sa tâche, « auto » compris — ROUTE §10.6 5.5, et un `ParamSpec.label` le nom lu au-dessus du champ, la clé à défaut ; un choix d'`enum` y porte son nom, `(valeur, nom)`), le Studio rend tous ses nœuds par WamaParams (renderer commun `media_picker`, `isGesture`), et la PORTE des refus (`schema_refusals`/`checked_values` : choix hors liste, nombre illisible ou hors grille) est lue par la porte des outils, le lancement d'un graphe, l'exécution d'une fonction et le moteur de vue Data — et depuis le 04/12 par toute voie d'un réglage de card (`refuse_unreadable` : ⚙ d'un élément et d'un lot, volet, naissance, 400 par `SettingsRefusedMiddleware`), jamais sur une valeur déjà tenue (`held`). Depuis le 18/10 un PORTEUR peut valoir une LISTE, lue « l'une de » par les deux juges de `show_if` (la nature encore inconnue de ce que reçoit un nœud du Studio : les réglages de chaque nature possible se montrent), et la réduction de la ⚙ d'UN process a son jumeau serveur (`scoped_names` ⟷ `scopedSchema`), lu par le nœud d'étape et son exécuteur. La TEMPÉRATURE commune (2026-10-21) : `temperature_param(<champ modèle>)`, type `temperature` (vide = celle du modèle), lié à son modèle par une LISTE de `cap_from` (`cap_bindings` ⟷ `capBindings`) — grisé s'il ne tire pas, valeur de l'éditeur rappelée, borné au maximum et au minimum du moteur, une ligne qui dit si le résultat est REPRODUCTIBLE (2026-10-22). Et une condition `show_if` dont le champ n'est pas RENDU dans le conteneur ne cache rien (même date). Un réglage `advanced` sans groupe se range dans le groupe « Avancé » replié sur TOUTE surface, la température comprise (même date), avec ses deux voisins `seed_param` / `top_p_param` (types `seed`, `top_p`) ; vide = un CHOIX pour eux et une `model_range` (`EMPTY_IS_NONE_TYPES`), la graine de l'imager comprise. Un réglage posté HORS de la nature de l'élément — sa condition ne lit que des porteurs cachés — n'est pas écrit (`settings_outside_nature`, lu par `read_settings_payload`, 2026-11-19 : jumeau à l'écriture d'`applicable_defaults`). Le VIDE posté (2026-11-25, décision de Fabien) : une valeur là où le TYPE le dit — un texte vidé, un nombre sans défaut, un tirage ou le curseur rendus à la cascade, un choix qui propose le vide (`emptied_values`, lu par la ⚙ d'une card et d'un lot, le volet, la naissance) —, « non fourni » ailleurs ; un choix qui ne change rien a sa VRAIE valeur, `none` / `original` / `auto` (`neutral_choices`, `is_neutral`, `without_neutral` pour un moteur à options). Plus aucune liste par app (`empty_is_value`, R248). Un curseur qui ÉCRIT des réglages (`effect_source`, même jour — le converter) DIT ce que sa position pose, l'écrit dans les champs que l'« Avancé » surcharge ; la naissance commune et la mémoire du volet lisent la même déclinaison, que l'app inscrit au registre serveur (`effect_sources`, 2026-11-26 : `register_effect_source`, `schema_effects`, route `common:intent_effect` que lit `WamaParams.effectText`) — la jumelle générée en hérite. Une PLAGE entre deux bornes (type `interval`, 2026-11-28 : un curseur à deux poignées, valeur `{low, high}`, `_coerce_interval`, ses repères lus sur une sortie par `options_from`) et l'INVERSION d'un réglage d'un geste (`invertible` : les cases d'un `multiselect` échangées, « hors de la plage » pour un `interval`). Une LONGUE multi-sélection se montre compacte (étiquettes, recherche, liste groupée dépliable, 2026-12-03 — les classes à flouter de l'anonymizer). La ⚙ de LOT en une brique (`WamaParams.batchSettingsModal`, 2026-12-04 : valeurs partagées, refus dit, lancement seulement si l'enregistrement a tenu) — `INPUT_MODEL_MATCHING §7ter`. UN SEUL MOYEN, AUCUN CHOIX PROPOSÉ (2026-12-14, `ROUTE §10.6` 5.5) : un menu à une seule option retenable montre le NOM de ce moyen à la place du menu — la seule différence, la valeur enregistrée inchangée — règle `sole_means`, tranchée pour le compte par l'endpoint des selects et par toute source d'options (`sole_payload` : `sole`, et `held` : les valeurs tenues qui y mènent), jumeau `soleMeans` pour les choix fixes ; l'aide de modèle (`wama-model-help.js`) décrit ce moyen, pas l'« auto » tenu

- **Domicile** : `wama/common/utils/param_schema.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Schéma de paramètres WAMA — source unique pour rendre les réglages d'une app dans TOUTES les surfaces (modale item/batch, volet inspecteur card/batch/file) depuis une seule description, au lieu de markup dupliqué par template (cause des divergences).
- **API publique** (66) :
  - `class Param` — Description d'UN paramètre, indépendante de la surface de rendu.
  - `format_display(value, display_format: str) -> Optional[str]` — La valeur dans le FORMAT déclaré (`Param.display_format`), None si le format est inconnu
  - `derive_from_model(model_class, include: List[str], overrides: dict=None) -> List[Param]` — Construit la liste de `Param` d'une app à partir des champs d'un modèle Django.
  - `class ParamGroup` — Groupe d'affichage d'une surface de saisie (modale ⚙ / volet) — l'app le déclare,
  - `groups_to_dicts(groups: List[ParamGroup]) -> List[dict]` — Sérialise les groupes pour le front (JSON) / un template.
  - `schema_to_dicts(params: List[Param]) -> List[dict]` — Sérialise un schéma pour le front (JSON) / un template.
  - `cap_bindings(p) -> List[dict]` — Les liaisons `cap_from` d'un réglage, toujours en LISTE (un dict seul, la forme d'avant
  - `model_presets(schema, values) -> dict` — Ce que le modèle CHOISI (dans `values`) pose dans les réglages du schéma liés à lui —
  - `own_value(p, caps)` — La valeur que le modèle de fiche `caps` applique quand le réglage `p` est laissé VIDE (2026-12-04) :
  - `model_owned_values(schema, source, model_key) -> dict` — `{réglage: valeur}` des réglages `model_range` de `schema` pour UN lancement sous le modèle
  - `temperature_param(model_field: str, **overrides) -> dict` — Surcouche STANDARD du réglage de température, liée au choix de modèle `model_field` du
  - `seed_for_launch(seed) -> int` — La graine de CE lancement : celle de la card, sinon un tirage neuf — dans les bornes de la
  - `seed_param(model_field: str, **overrides) -> dict` — Surcouche STANDARD de la graine, liée au choix de modèle `model_field` : colonne
  - `top_p_param(model_field: str, **overrides) -> dict` — Surcouche STANDARD du top_p, liée au choix de modèle `model_field` : colonne
  - `voices_of(model_field: str) -> dict` — La liaison `cap_from` d'un select de VOIX (`options_source='voices'`) au choix de modèle
  - `sampling_of(source, prefix: str='') -> dict` — Les réglages de tirage d'un élément (ses colonnes `<prefix>temperature`, `<prefix>seed`,
  - `sampling_options(source, prefix: str='') -> dict` — `sampling_of` réduit à ce qui est RÉGLÉ — le `options` d'un moteur (le contrat uniforme de
  - `condition_met(cond, values) -> bool` — Une condition de la grammaire `show_if` est-elle satisfaite par `values` ? — la lecture
  - `unserved_settings(instance, schema, values=None) -> dict` — `{nom: raison}` des réglages que cet ÉLÉMENT ne sert pas (`Param.applies_if`) — la lecture de la
  - `condition_fields(cond) -> List[str]` — Les champs qu'une condition `show_if` LIT — un seul, ou ceux de chaque branche d'un `any`
  - `condition_text(cond) -> str` — Une condition `show_if` DITE en une ligne — `qualify_objects = true`, `engine ≠ "auto"`,
  - `scoped_names(schema, names) -> List[str]` — Les réglages de la ⚙ d'UN process : `names` (ce qu'il surveille), plus le champ qui COMMANDE
  - `carried_names(schema, names) -> List[str]` — Ceux des réglages de `scoped_names` que la ⚙ PORTE sans les montrer : un champ qui ne commande
  - `settings_outside_nature(schema, values) -> set` — Les réglages postés qui n'appartiennent pas à la NATURE de l'élément (2026-11-19, le converter
  - `applicable_defaults(schema, values=None) -> dict` — Défauts APPLICABLES d'un schéma pour un élément NAISSANT : params de contexte 'item'
  - `panel_dom_id(p)` — dom_id du param sur la surface VOLET, ou None s'il n'y figure pas.
  - `panel_name_key(p)` — Clé de stockage = le NOM du param, s'il figure au volet (None sinon). L'autre règle que
  - `remembered(p) -> bool` — Le réglage se retient-il (préférence de l'utilisateur) ? Sa déclaration `remember`, sinon
  - `domain_key(domain: str)` — LA règle de clé de stockage (2026-10-21, « une seule règle pour tous ») : `<domaine>.<nom>`
  - `setting_key(app: str, params, domain: str=None)` — La règle de clé des réglages RETENUS de `params` pour `app` — ce que la brique
  - `panel_defaults(params, key=None) -> dict` — {clé de stockage: défaut} des params du volet.
  - `panel_values_by_name(stored, params, key=None) -> dict` — Ré-indexe les réglages STOCKÉS vers ce que `WamaParams.render` attend (le `name` du
  - `panel_prefs_from_post(post, params, key=None) -> dict` — Chemin INVERSE de `panel_values_by_name` : les valeurs postées par NOM, re-clées pour le
  - `given_values(values) -> dict` — `values` réduit à ce qui est POSÉ (`_posee`) : le « posté » qu'un appel hors formulaire passe
  - `effective_settings(schema, posees=None, preset=None, contexte=None) -> dict` — Valeurs EFFECTIVES d'un élément — **défauts (schéma) ← preset ← réglages POSÉS**.
  - `empty_choice_label(p) -> str` — Ce que VIDE veut dire pour un réglage d'`EMPTY_IS_NONE_TYPES` — les mots de l'écran de réglage
  - `coerce_params(schema, data, caps=None)` — Borne UNIQUE des paramètres numériques = le SCHÉMA (`params.py`). Source de vérité serveur.
  - `schema_for_app(app_id: str) -> List[dict]` — Schéma de params d'une app, résolu depuis le REGISTRE (`wama/<app>/params.py`).
  - `groups_for_app(app_id: str, schema_name: str='') -> List[dict]` — Groupes d'affichage (`ParamGroup`) du schéma PRINCIPAL d'une app — le pendant de
  - `declared_param_schemas(app_id: str)` — TOUS les schémas de params déclarés par le module de l'app — pas seulement l'attribut
  - `schema_model_kwargs(app_id: str, params: dict) -> dict` — Sous-ensemble de `params` qui est À LA FOIS déclaré au schéma de l'app ET un champ
  - `schema_extra_params(app_id: str, params: dict) -> dict` — Symétrique de `schema_model_kwargs` : les params DÉCLARÉS au schéma qui ne sont PAS des
  - `choice_values(p) -> List[str]` — Valeurs VALIDES d'un select/radio : ses `choices` statiques. UNE fonction pour la porte
  - `offered_values(p) -> List[str]` — Les valeurs qu'un select PROPOSE : ses `choices`, sinon celles de ses `option_groups`
  - `schema_union(labelled_schemas) -> List[dict]` — La RÉUNION de plusieurs schémas, en dicts et dans l'ordre — ce qu'annonce un geste qui sert
  - `catalog_options(p) -> List[Tuple[str, str]]` — [(valeur, libellé)] d'un select tiré du CATALOGUE (`options_source='catalog'`), lus sur le
  - `sole_means(options) -> Optional[Tuple[str, str]]` — `(valeur, libellé)` du SEUL moyen qu'un réglage propose, sinon None — LA règle « un seul
  - `sole_payload(groups, also_held=()) -> Optional[dict]` — Ce qu'une SOURCE D'OPTIONS d'un select (un endpoint `{groups}` : catalogue, voix, avatars)
  - `catalog_choice_keys(app_id: str, domain: str=None) -> List[Tuple[dict, List[str]]]` — [(champ, [clés de catalogue])] des selects de catalogue d'une app, dans l'ordre du schéma —
  - `invalid_choice_values(schema, data) -> dict` — {nom: (valeurs_refusées, choices_valides_triés)} pour chaque valeur PRÉSENTE hors
  - `off_domain_models(schema, data) -> dict` — {nom: raison} pour chaque select de CATALOGUE dont la valeur PRÉSENTE est un modèle du
  - `applicable_value(p, value)` — La valeur APPLICABLE la plus proche de `value` sur la grille du réglage `p` (`step` depuis
  - `unapplicable_numeric_values(schema, data) -> dict` — {nom: (valeur_refusée, explication)} pour chaque nombre PRÉSENT que le schéma ne peut
  - `schema_choice_values(app_id, name) -> set` — Valeurs valides d'un param à `choices`, DÉRIVÉES du schéma — jamais recopiées.
  - `posted_several(data, name)` — Les valeurs d'un choix à valeur UNIQUE posté avec PLUSIEURS valeurs (2026-12-21,
  - `coerce_schema_values(schema, data, only_present: bool=True) -> dict` — Coercition COMPLÈTE d'un mapping selon le schéma : types (booléens) + bornes (numériques).
  - `neutral_choices() -> tuple` — Les valeurs d'un choix NEUTRE — chacune lue chez son domicile, jamais recopiée.
  - `is_neutral(value) -> bool` — Cette valeur ne demande-t-elle RIEN au moteur ? Le vide et `None` (non réglé, ou une donnée
  - `without_neutral(values: dict) -> dict` — `values` sans ce qui ne demande rien au moteur (`is_neutral`) — ce qu'un moteur à options
  - `emptied_values(schema, data) -> dict` — {nom: valeur} des réglages postés VIDES pour qui le vide EST une valeur — la règle par TYPE,
  - `class SettingsRefused(ValueError)` — Des réglages reçus que le schéma ne peut pas appliquer — rien n'est écrit, rien n'est créé.
  - `schema_refusals(schema, data, held=None) -> dict` — {nom: raison} de chaque valeur PRÉSENTE que le schéma refuse. Vide = tout est applicable.
  - `describe_refusals(refusals: dict, schema=None) -> str` — Une phrase par valeur refusée, dans l'ordre des noms — le texte d'une erreur montrée. Avec
  - `refuse_unreadable(schema, data, held=None) -> None` — Lève `SettingsRefused` si `data` porte une valeur que le schéma refuse (`schema_refusals`).
  - `checked_values(schema, data) -> dict` — Les valeurs FOURNIES, refusées si le schéma les refuse, sinon typées et bornées — la porte
  - `param_from_spec(spec) -> Param` — Le `Param` d'un `ParamSpec`. Lève `ValueError` sur un type que le pont ne connaît pas —

### Shuttle J/K/L

État de vitesse/direction de lecture (paliers éditeur) ; l'app fournit apply(speed) — la commande est commune ; depuis le 2026-10-15 elle peut s'appliquer à l'AXE commun (`axis.shuttle`) plutôt qu'à un lecteur — `forAxis(axis)`, le shuttle d'un axe, celui du transport et de la visionneuse (2026-11-05). Une PIÈCE qui ne prend aucune touche depuis le 2026-12-08 (`bindKeys` retiré) : J/K/L sont déclarés par la brique qui la porte (le transport, le lecteur du cam_analyzer)

- **Domicile** : `wama/common/static/common/js/wama-shuttle.js`

### Signalement au gestionnaire de fichiers

Noms d'événements centralisés (media:uploaded/processed/deleted) — l'arborescence du filemanager se rafraîchit sans que chaque app invente son event. Et `WamaFM.upload` (2026-10-18) : le DÉPÔT dans l'espace de l'utilisateur, geste partagé avec Discord et l'API (`enregistrer_fichier_utilisateur`) — le glisser-déposer sur le chat de l'assistant et la zone « Mes Fichiers » de l'accueil

- **Domicile** : `wama/common/static/common/js/wama-fm-notify.js`

### Socle JS d'application

La couche JS commune d'une page d'app — `_app_scripts.html` : formulaires du schéma (wama-params), ETA, lots, card d'entrée, voie d'import, barre de file ; options déclarées (appariement entrée ↔ modèle, capacités, modes, chips de prompt). Ce que `base.html` charge déjà n'y est PAS (une double exécution = deux écouteurs : le player audio muet du 18/08). Adopté par les 10 apps le 2026-10-03 (chaque gabarit recopiait ses balises ; l'anonymizer avait oublié la barre de file, sept scripts globaux étaient rechargés). Critère `app_scripts_common` ; garde `tests_item_lifecycle_contract` (socle présent, aucun script chargé deux fois sauf les idempotents déclarés)

- **Domicile** : `wama/common/templates/common/_app_scripts.html` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)

### Socle JS des apps

Plomberie commune file/cards : csrfFetch, urls et `Poller` — LA boucle d'interrogation du navigateur : jamais deux requêtes en vol, muette en onglet caché (2026-10-13 ; toute boucle des apps passe par lui, garde `tests_poller_js`) ; `loadScript` / `loadStyle` — LE chargement à la demande d'un module ou d'une feuille (2026-10-28 : trois copies privées réunies, garde `tests_script_loader`)

- **Domicile** : `wama/common/static/common/js/wama-app-base.js` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

### Suivre la lecture (verrou)

Une brique garde en vue ce qui est joué — le cadre de la brique ou la PAGE, selon qui défile — et un verrou (cadenas, Alt+L, gardé par le navigateur du lecteur) l'y oblige même en édition. Extrait le 2026-11-12 de la liste des segments du transcriber quand la partition l'a demandé (#1516) : `segment_list` et `score_view` l'emploient. Sa variante HORIZONTALE et continue (`along`, 2026-12-05) : une vue sur une ligne garde la tête de lecture au tiers de sa largeur, le contenu glisse (la partition sur une ligne)

- **Domicile** : `wama/common/static/common/js/wama-follow.js`

### Suivre la tête de lecture (traitement au fil de la lecture)

Le navigateur pose un curseur, une tâche longue le suit tranche par tranche, modèle gardé chargé, et s'arrête d'elle-même (arrêt demandé, 90 s d'inactivité, traitement prioritaire à laisser passer). Verrou de lancement, verrou vivant, refroidissement : chacun a son cas vécu. L'app fournit le chargement, la tranche et la question « dois-je céder ? » — jamais la mécanique. Extrait du mode Live du cam_analyzer quand le transcriber en est devenu le 2ᵉ utilisateur ; première forme du curseur de session. 3ᵉ boucle (2026-11-16) : le SUIVI d'un objet désigné sur la page de correction des détections (`anonymizer.tasks.live_track_task`, enchaînement des tranches par `services/object_tracking`, moteur `SAM3Processor.track_object`) ; les RÉSULTATS d'une boucle — déposés en cache, lus depuis un index, jamais écrits sur l'élément — sont au commun (`append_result`, `results_since`), le transcriber les lit de là

- **Domicile** : `wama/common/services/playhead_follow.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §5](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : Suivre la tête de lecture — la boucle « au fil de la lecture » COMMUNE.
- **API publique** (5) :
  - `class Channel` — Un canal de suivi : un préfixe par app, un identifiant par objet suivi.
  - `post_cursor(channel: Channel, cursor: Optional[dict], spawn: Callable[[], None]) -> dict` — Pose le curseur envoyé par le navigateur, et lance la boucle si aucune ne tourne.
  - `follow(channel: Channel, owner: str, step: Callable[[dict], bool], *, on_start: Optional[Callable[[], None]]=None, should_yield: Optional[Callable[[], bool]]=N…` — La boucle : suit le curseur du canal jusqu'à ce qu'une raison de s'arrêter survienne.
  - `append_result(channel: Channel, result: dict, ttl: int=RESULTS_TTL) -> dict` — Ajoute un résultat au canal, numéroté (`id` = son rang) ; rend le résultat rangé.
  - `results_since(channel: Channel, since) -> dict` — `{'next', 'running', 'results'}` — les résultats du canal depuis l'index `since`

### Sélecteur de médiathèque

Modale commune de choix d'un asset de la médiathèque (filtrée par type), rendue à l'appelant sous forme de File + méta (`onSelect`), ou de l'asset SEUL, sans téléchargement, pour qui le DÉSIGNE (`onPick`, 2026-09-28 — la tuile de card)

- **Domicile** : `wama/common/static/common/js/media-picker.js`

### Texte complet au survol

Un texte que le CSS coupe — ellipse, limite de lignes, ou une ligne qui dépasse du volet qui la rogne (l'arbre des fichiers) — montre son texte entier au survol (et à l'appui long au doigt), l'indication que la page avait écrite gardée dessous ; un texte qui tient n'est pas touché. Monté par `base.html`, donc sur toute page : aucune page n'écrit son texte dans `title`, aucun gabarit ne coupe un nom côté serveur. Posé le 2026-11-13 (le nom d'une card ne s'affichait pas en entier) à la place de cinq variantes

- **Domicile** : `wama/common/static/common/js/wama-full-text.js`

### Thèmes et tokens de couleur

Les thèmes DÉCLARÉS (`THEMES` : clé, libellé, mode natif de Bootstrap), passés à toute page par le contexte et posés par base.html sur `<html>` (`data-wama-theme`, `data-bs-theme`) ; leurs VALEURS dans `wama-theme.css`, un bloc par thème, chargé avant toute feuille. Un composant lit un token (`var(--wama-text-label)`), il n'écrit plus de couleur : la card commune est le 1ᵉʳ adopteur (2026-10-17). `common.contrast` joue chaque thème déclaré ; `tests_theme` exige que chaque thème définisse chaque token et tient le BUDGET des couleurs écrites en dur, qui ne peut que descendre. Le CLAIR (2026-10-18) est le miroir de luminance du sombre (`theme_mirror.mirror`, contrastes conservés), sauf les fixes et surfaces que `themes.py` déclare ; une région fixe son thème par `data-wama-theme` (îlot). Un thème DÉRIVÉ (`Theme.base`, 2026-10-19 : Université Gustave Eiffel, La Suite numérique) reçoit toutes les valeurs de sa base par la liste de sélecteurs de son bloc et ne redéfinit que son identité, chaque couleur venant de sa charte (`CHARTERS`) ; La Suite se décline aussi en sombre, dérivé du sombre. Un thème peut porter le logo de sa charte (`Theme.logo`, UGE) : la barre du haut les pose tous, la feuille ne montre que celui du thème actif ; une police sous licence commerciale est NOMMÉE, jamais servie (`LICENSED_FONTS`, TT Norms) ; une police libre est SERVIE, vendorisée par `update_vendors.sh` et déclarée par sa charte (`CHARTERS[…]['font']`, Roboto Flex pour La Suite, 2026-10-20). Le compte CHOISIT au Profil (2026-10-19) un thème déclaré — le SOMBRE par défaut — ou « Automatique », qui suit le mode du système (`wama-theme.js`, résolu avant le premier rendu) ; `theme_choice`, réglage durable `user_settings`. Un thème PERSONNALISÉ (2026-10-20, `Theme.generated` : clair ou sombre) naît d'une couleur d'accent cliquée au Profil (`PALETTES`, ou le sélecteur) : `theme_generator` en GÉNÈRE le bloc d'identité, chaque texte ajusté à 4,5:1 sur les fonds de sa base, posé par base.html dans `#wama-theme-generated`. Un thème de CHARTE (même jour) naît d'un PDF lu au Profil (`theme_charter` : les règles relèvent les couleurs écrites, le LLM local choisit parmi elles la principale, le nom, la police ; un humain valide) ; ses graines vivent sur une ligne `UserTheme` qui a une provenance — privée, partagée par la modale commune, système une fois promue par un admin ; ses gestes sont ceux de toute famille à auteur (`services/user_themes`, registre `themes`), sur la page « Thèmes » de Mon atelier (`common:themes_catalog`, 2026-12-07) comme au Profil

- **Domicile** : `wama/common/themes.py` · **doc** : [docs/construction/suivi/ROADMAP.md §28](../construction/suivi/ROADMAP.md)
- **Module** : Thèmes de WAMA — LA déclaration (chantier ouvert le 2026-10-17, demande de Fabien : « ça fonctionnera aussi quand on aura mis en place plusieurs thèmes/modes (sombre/clair/UGE/etc) »).
- **API publique** (17) :
  - `class Theme`
  - `font_stylesheets() -> list[str]` — Les feuilles des polices que WAMA SERT (`CHARTERS[…]['font']['stylesheet']`), une fois
  - `theme(key: str) -> Theme` — Le thème déclaré sous `key`, sinon le thème par défaut (jamais une page sans thème).
  - `choices() -> list[tuple[str, str]]` — Ce que propose le Profil : « Automatique », puis chaque thème déclaré.
  - `theme_choice(user) -> str` — Le choix du compte : une clé de thème, ou `AUTO`. `DEFAULT_CHOICE` sans compte, sans
  - `save_theme_choice(user, value, accent=None) -> str` — Enregistre le choix du compte, et la couleur d'accent si elle est donnée ; `ValueError`
  - `theme_accent(user) -> str` — La couleur d'accent du thème personnalisé du compte ; `DEFAULT_ACCENT` sans compte, sans
  - `generated_css(choice: str, accent: str) -> str` — La règle que `base.html` pose pour un choix de thème GÉNÉRÉ ; '' pour tout autre choix.
  - `charter_themes(user)` — Les thèmes de charte que `user` voit — le filtre des catalogues (l'administrateur voit tout,
  - `theme_charter(user)` — Le thème de charte choisi par le compte, s'il le voit encore ; None sinon. Fail-safe.
  - `profile_choice(user) -> str` — Ce que le Profil montre choisi : `charter:<pk>` sous un thème de charte, sinon le choix.
  - `account_generated_css(user, choice: str) -> str` — Le bloc GÉNÉRÉ que `base.html` pose pour le compte : les graines de sa charte s'il en a
  - `charter_choices(user) -> list[dict]` — Les thèmes de charte que le Profil propose, avec leur provenance comme partout dans WAMA
  - `palette_previews() -> list[dict]` — Ce que montre le Profil pour chaque couleur proposée : la graine, et l'accent qu'elle
  - `resolve(choice: str) -> Theme` — Le thème que le SERVEUR pose pour un choix. « Automatique » rend le défaut : le script de
  - `declared_for_pages(choice: str) -> dict` — Ce que lit `wama-theme.js` : le choix, le mode de Bootstrap de chaque thème, et le thème que
  - `theme_for(request) -> Theme` — Le thème que le serveur pose pour une requête (le choix du compte connecté).

### Vocabulaire des capacités

Canonicalise capabilities (tâche, modalités, entrées) — source du filtrage UI ; `category` (vocabulaire fermé `CATEGORY_LABELS`) range un select de modèle en optgroups (`options_group="category"`, 2026-09-29) ; bornes de TAILLE (`native_resolution`/`min_resolution`/`max_resolution`, `resolution_bounds`) pour l'image comme la vidéo — les tailles proposées en dérivent (2026-09-30), règle COMMUNE depuis le 2026-11-29 (`IMAGE_SIZE_PRESETS`, `size_config`, `recommended_sizes`, route `common:api_model_sizes`) que lit le choix de taille d'un couple largeur × hauteur du schéma (`cap_from` de mode `sizes`) ; les pas et le guidage RECOMMANDÉS (`recommended_steps`/`_guidance`), que VIDE désigne dans une plage laissée au modèle (type `model_range`, `cap_from` de mode `recommended`) et que le lancement lit sur le modèle réellement tiré (`param_schema.model_owned_values`, 2026-12-03) — la valeur appliquée reste sur la ligne du process (`process_pipeline.applied_settings`, 2026-12-04), dite au volet et gardée par une version ; la taille que l'écran montre (`size_choice`), préréglage de la naissance (`param_schema.model_presets`) ; les AUTRES réglages qu'un moteur dit lire (`reads_settings` → `params`, `_engine_settings`, 2026-12-01 — le dialogue de Higgs) ou qu'il dit régler par un booléen (`ENGINE_SETTING_FLAGS`, 2026-12-06 — la DURÉE, que YuE2 ne règle pas), que lit le mode `reads` ; la TEMPÉRATURE d'un modèle qui tire, quel que soit son type (2026-10-21) : `params` ∋ `temperature`, `recommended_temperature` (Ollama : son fichier de modèle), `max_temperature` ; la graine et le top_p (2026-10-22) : `params` ∋ `seed` / `top_p`, `recommended_top_p`, déclarés par le moteur (`reads_seed`, `default_top_p`)

- **Domicile** : `wama/common/utils/model_capabilities.py` · **doc** : [docs/construction/ui/INPUT_MODEL_MATCHING.md](../construction/ui/INPUT_MODEL_MATCHING.md)
- **Module** : Vocabulaire CANONIQUE des capacités modèle (`AIModel.capabilities`) — SOURCE UNIQUE.
- **API publique** (29) :
  - `is_language_tag(value) -> bool` — Vrai pour un code de langue du vocabulaire (`fr`, `yue`, `zh-cn`) ou `ANY_LANGUAGE`.
  - `language_base(code) -> str` — La LANGUE d'un code, sans ses sous-étiquettes (`zh-cn` → `zh`, `fr_FR` → `fr`), en minuscules ;
  - `speaks_language(languages, code) -> bool` — Vrai quand la liste `languages` (déclaration d'un modèle) couvre la langue `code` : `*`, ou la
  - `languages_outside_vocabulary(caps) -> Dict[str, list]` — `{clé: valeurs refusées}` des clés de langue de `caps` — une valeur qui n'est pas une liste
  - `reads_temperature(caps: Dict[str, Any]) -> bool` — La fiche dit-elle que le modèle LIT la température ? (son nom dans `params`).
  - `ollama_parameter(parameters: str, name: str)` — Un réglage numérique du fichier de modèle d'Ollama (`/api/show` → `parameters`, une ligne
  - `ollama_recommended_temperature(parameters: str)` — La température du fichier de modèle d'Ollama, ou None. MESURÉ le 2026-10-21 : gemma4 et
  - `sampling_caps_from_declaration(config: Dict[str, Any]) -> Dict[str, Any]` — `recommended_steps` / `recommended_guidance` depuis `default_steps` /
  - `duration_caps_from_declaration(config: Dict[str, Any]) -> Dict[str, Any]` — `max_duration_s` depuis le `max_duration` (secondes) d'une déclaration d'app — les modèles
  - `video_caps_from_declaration(config: Dict[str, Any], tokens=()) -> Dict[str, Any]` — Les capacités VIDÉO tirées d'une déclaration d'app (`fps`, `max_frames`, `resolution`
  - `resolution_caps_from_declaration(config: Dict[str, Any]) -> Dict[str, Any]` — `native_resolution` / `min_resolution` / `max_resolution` tirés d'une déclaration (image
  - `resolution_bounds(caps: Dict[str, Any]) -> Dict[str, Any]` — Les bornes de taille d'un modèle, lues UNE fois : `{native: (L, H) | None, min, max,
  - `size_config(caps: Dict[str, Any]) -> Dict[str, Any]` — `{min_size, max_size, default, fixed}` d'un modèle, tirés de ses CAPACITÉS
  - `recommended_sizes(caps: Dict[str, Any], reference_size=None) -> List[Dict[str, Any]]` — Les tailles qu'un modèle accepte : la NATIVE d'abord, puis les préréglages dont le PLUS
  - `size_choice(caps: Dict[str, Any], width, height) -> 'str | None'` — La taille « LxH » qu'un élément MONTRE sous ce modèle : la sienne si elle est offerte, ou si
  - `video_limits(caps: Dict[str, Any]) -> Dict[str, Any]` — Les limites vidéo d'un modèle, lues UNE fois : `{fps, max_frames, max_duration_s,
  - `get_languages(caps: Dict[str, Any]) -> List[str]` — Langues gérées, ou [] si non déclaré (le repli par type est géré par lang_routing).
  - `is_multilingual(caps: Dict[str, Any]) -> bool` — Vrai si le modèle gère >1 langue ou est agnostique ('*'). Remplace l'ex-clé `multilingual`.
  - `languages_count(caps: Dict[str, Any]) -> int` — Nombre de langues déclarées (0 si inconnu). Remplace l'ex-clé `languages_count`.
  - `supports(caps: Dict[str, Any], flag: str) -> bool` — Lecture booléenne tolérante d'un `supports_*` (ex. supports('supports_cloning')).
  - `catalog_capabilities(model_key: str) -> Dict[str, Any]` — Les capacités d'UN modèle telles que le catalogue les porte (`AIModel.capabilities`) — `{}`
  - `supports_timestamps_for(caps: Dict[str, Any], lang: str) -> bool` — Horodatage mot disponible POUR CETTE LANGUE.
  - `declared_engine_flag(cls, flag: str)` — Valeur d'un `supports_*` telle que la classe de moteur la DÉCLARE — ou `None`.
  - `declared_engine_value(cls, name: str)` — `(déclaré, valeur)` d'un attribut que la classe de moteur écrit dans son PROPRE corps (ou
  - `declared_model_capabilities(cls, model_key: str='') -> Dict[str, Any]` — Les capacités qu'un moteur déclare pour UN de ses modèles (`SUPPORTED_MODELS[…]
  - `apply_engine_flags(caps: Dict[str, Any], cls, model_key: str='') -> Dict[str, Any]` — Réaligne `caps` sur ce que la classe de moteur DÉCLARE — rend un NOUVEAU dict.
  - `normalize_capabilities(raw: Dict[str, Any]) -> Dict[str, Any]` — Convertit un dict `capabilities` produit avec des clés legacy vers le vocabulaire canonique.
  - `is_canonical_key(key: str) -> bool` — Vrai si `key` fait partie du vocabulaire canonique (utilitaire d'audit/tests).
  - `derive_inputs_from_tasks(tasks: str, is_video: bool=False) -> Dict[str, Any]` — `tasks` (raccourci d'app) → vocabulaire CANONIQUE : task + entrées consommées.

### Voie d'import (front)

Envoi d'un fichier vers l'endpoint upload de l'app (dépôt, clic), délégation du LOT à batch_import, consolidation et rafraîchissement — agnostique du monde (ni MIME ni extension). ⭐ Depuis le 2026-09-28 elle DÉSIGNE aussi (`handleDesignations` : médiathèque, arbre — `<champ>__designated`, pointé par le serveur) et se retrouve par l'id de sa zone ou de son input (`forElement`). Depuis le 2026-11-10 l'app peut déclarer `joinPages` : une case « un seul document » dans la zone, `join_pages=1` posté — un choix du DÉPÔT (le Reader réunit alors les images en UN PDF, une card), jamais un réglage d'élément

- **Domicile** : `wama/common/static/common/js/wama-import.js` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

### WAMA au doigt (écrans tactiles)

Une règle commune, montée par base.html EN DERNIER, pour tout écran dont le pointeur principal est un doigt — critère UNIQUE `(pointer: coarse)` : commandes à 44 px au moins (boutons, onglets, menus, titres repliables, `[role=button]`), cases, interrupteurs et curseurs à 24 px au moins — des PLANCHERS, jamais des tailles. Et la convention « révélé au survol » : `.wama-reveal-host` sur l'hôte, `.wama-reveal` sur l'action — montrée au survol, au clavier, et TOUJOURS au doigt ; son inverse `.wama-reveal-hide` pour ce qui lui cède la place. Une règle `:hover` locale qui révélerait un élément est refusée par `tests_touch`. Les briques affinent chez elles, sur le même critère (process des cards v3, lecteur audio, saisie de l'assistant, ports du studio, variante « large » de l'explorateur)

- **Domicile** : `wama/common/static/common/css/wama-touch.css` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)

### Zone temporelle d'un média (pistes sous l'aperçu)

La ligne de temps d'un média là où il est MONTRÉ (2026-11-28, `ROUTE §10.7.14` E1, E2, ㉑ — décisions de Fabien : une brique autonome, SOUS l'aperçu, repliée par défaut, le transport laissé à l'aperçu, la densité de l'aperçu) : sa ligne COMPLÈTE (l'axe lui-même : durée, tête de lecture, sélection, fenêtre du zoom — y cliquer lève la sélection), la ligne de sa piste PRINCIPALE, et ses autres pistes à déplier d'un geste. Repliée, elle n'est qu'un titre : aucun axe créé, aucune marque lue ; dépliée, elle monte la ligne de temps commune sans onde (`wama-timeline.js`, `cfg.tracks` : une ligne par piste, dessinée sur canevas ; la couleur de chaque marque est celle que sa piste DÉCLARE — `color_by`, `scale`, `steps` ; un clic choisit un segment et y place la lecture, Ctrl+clic ou la CASE du segment en ajoute, Maj+clic prend la plage — la sélection est celle de l'AXE, que la boucle parcourt ; sur une AUTRE piste, Ctrl+clic et Maj+clic s'ajoutent à ce qui est choisi (2026-12-07 : la boucle enchaîne des segments de plusieurs pistes, et les mesures choisies par Ctrl+clic sur la partition dessinée — `axis.editSelection`, `axis.barSpan`) ; Ctrl+molette, pincer et boutons zooment) et lit les lignes de chaque piste montrée par la route de marques de l'élément (`media_marks`, `common:unified_marks`), entière ou par la fenêtre montrée quand elle dépasse une page. Montée par l'afficheur de faces commun sous toute face qui nomme des pistes (card détaillée, volet, échange de l'assistant) ; le repli se retient par navigateur. Les GESTES de la card (2026-11-29) : là où l'index dit qu'elle peut en ranger (`editable`) et où l'aperçu a dit l'adresse d'action à qui peut modifier (`marks.edit_url`), la vue offre ce que la piste déclare et que la sélection permet (`WamaTimeline.offered` : masquer, scinder à la tête de lecture, fusionner, nommer, défaire — le geste du segment choisi, sinon le dernier de la piste —, tout retirer) ; la zone POSTE (`WamaApp.postSettings`) puis relit la ligne, le serveur seul calcule la piste. La COUPE (2026-11-29) : la zone pose sur l'axe du média ce que la card masque de ce fichier (`marks.cut`, `axis.setCut`), le dit sous ses lignes (`cutSaid` : le temps masqué, reçu ou non par le traitement) et le tient à jour à chaque ligne relue. Geste nocturne `common.preview_time_zone`. ⏳ la visionneuse, une surface, retailler / réordonner / extraire à l'écran

- **Domicile** : `wama/common/static/common/js/wama-time-zone.js` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)

## Données & infrastructure

### Abonnement aux éléments de catalogue

PRÉFÉRENCE d'affichage, appliquée APRÈS le droit et seulement à l'affichage : elle ne peut que RESTREINDRE ce à quoi l'utilisateur a déjà accès. Seules les EXCEPTIONS sont stockées (se réabonner efface la ligne) ; une nature d'élément s'ajoute par une entrée dans KINDS, et la page de catalogue hérite du mécanisme par deux attributs (`data-abo`, `data-abo-toggle`). Son PÉRIMÈTRE est celui du DROIT, pas d'APP_CATALOG : les surfaces transversales et Lab (`register_surface`) se masquent par la même clé `gate` que celle dont accessible() décide (§8.8.1)

- **Domicile** : `wama/common/services/subscriptions.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : ABONNEMENT aux éléments de catalogue — la couche PRÉFÉRENCE (PROFILES_PERMISSIONS §8).
- **API publique** (6) :
  - `masques(user, kind)` — Ensemble des `element_id` que l'utilisateur a explicitement masqués pour cette nature.
  - `est_abonne(user, kind, element_id)` — Abonné par DÉFAUT — seule une ligne explicite `subscribed=False` dit le contraire.
  - `filtrer(user, kind, element_ids)` — Sous-liste des éléments auxquels l'utilisateur est abonné (ordre préservé).
  - `definir(user, kind, element_id, abonne)` — Pose ou lève un masquage. Retourne l'état effectif (bool).
  - `definir_lot(user, kind, element_ids, abonne)` — Sélecteur TOUT / RIEN. Retourne le nombre d'éléments effectivement concernés.
  - `resume(user, kind, element_ids)` — `{'total', 'abonnes', 'masques'}` sur un ensemble d'éléments AUTORISÉS — de quoi rendre

### Accès aux éléments (apps aujourd'hui)

Décide seul qui voit quel élément, sur DEUX axes qui se cumulent : le TIER du compte (anonymous < utilisateur < developpeur < admin, tranche en premier) et les RÔLES métier (groupes `role:*`, intersection avec la politique de l'app). Le compte de service `anonymous` y est FERMÉ par code, pas par état de base. Signature GÉNÉRALE depuis S2 — accessible(user, kind, element_id) : chaque FAMILLE d'élément déclare dans KIND_DECISION qui décide pour elle, un kind inconnu LÈVE, et une décision unique ne garde que ce que ses POINTS D'APPLICATION lisent réellement (§8.9). Un outil gardé est une PAGE (card ou `register_surface`) ou, depuis le 2026-10-13, un OUTIL SANS PAGE (`register_pageless_tool` : gestionnaire de fichiers, assistant — routes résolues comme celles de toute app, l'assistant gardé aussi dans `conversation_turn`). `access_cases()` énumère tous les cas pour la présentation ; depuis le 2026-10-20, la CONSTELLATION des utilisateurs (`accounts/constellation.py`) montre ces décisions compte par compte, avec unités, projets, partages, apports et activité — page admin, intégrée à la présentation, jouée chaque nuit (`accounts.constellation.ui`) ; les deux vues montrent les mêmes outils (`presented_apps`). Depuis le 2026-11-02, le BAC À SABLE a UNE règle (un administrateur toutes ses apps, un développeur les siennes et celles qu'on lui OUVRE, un utilisateur simple aucune) et la 1ʳᵉ ligne d'`AccessGrant` (S3) : le créateur ou un administrateur ouvre une app à un développeur, pour l'utiliser — `accounts/app_access.py`

- **Domicile** : `wama/accounts/permissions.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Modèle d'accès WAMA à DEUX AXES (voir PROFILES_PERMISSIONS.md) : - PROFIL DE COMPTE (tier, unique, hiérarchique) : anonymous < utilisateur < developpeur < admin. - RÔLES MÉTIER (cumulatifs, = Django Groups préfixés 'role:') : communication / recherche / …
- **API publique** (29) :
  - `is_guest_account(user) -> bool` — Ce compte est-il un compte de SERVICE pour visiteur non connecté — le compte `anonymous`
  - `account_kind(user) -> str` — 'test' pour un compte de test (préfixe `wama_`) ou le compte système anonyme, 'person'
  - `is_directory_account(user) -> bool` — Ce compte est-il celui d'une personne que l'ANNUAIRE authentifie ? Un compte de personne
  - `app_group(app_id)`
  - `registry_page_prefixes() -> list` — Les chemins (sans `/` aux bords) des pages que les registres DÉCLARENT — elles se lisent
  - `account_page_prefixes() -> list` — Parmi elles, les pages où un compte règle ce qui est À LUI (`Registry.account_page` — la
  - `app_id_for_path(path)` — app_id gardé correspondant à un chemin de requête, ou None.
  - `unguarded_routes(app_id) -> list` — Les routes MONTÉES de l'app (son espace de noms, lu à son `url_name` du catalogue) que
  - `refused_app(user, path, allowed_apps=None)` — L'app gardée que `path` désigne et que `user` (connecté) n'a PAS le droit d'ouvrir, sinon
  - `can_open_page(user, access, path, allowed_apps=None) -> bool` — `user` peut-il ouvrir la page servie à `path` ? La MÊME décision que la requête réelle,
  - `tool_accessible(user, tool_name)` — Un user peut-il exécuter cet outil `tool_api` ? MÊME décision que `accessible()` : la
  - `can_manage_registries(user)` — GÉRER un registre — l'actualiser, et pour le registre des modèles : installer, supprimer,
  - `is_developer(user)` — Développeur ou administrateur — DOMICILE UNIQUE du prédicat (2026-09-15).
  - `all_gated_apps()` — Ensemble des app_ids soumis au contrôle d'accès (pour calculer accessible_apps).
  - `tier_rank(tier)`
  - `user_tier(user)`
  - `is_admin_tier(user)` — Le compte est-il ADMINISTRATEUR ? Le NIVEAU du profil, superutilisateur compris.
  - `administrators(like=None) -> list` — Les comptes ACTIFS administrateurs, ceux qu'on prévient d'une demande à trancher.
  - `unit_managers(unit) -> list` — Les responsables ACTIFS de `unit` (`OrgUnit`) — les comptes qui la déclarent
  - `set_managed_units(account, values) -> list` — Pose les unités dont `account` est RESPONSABLE (marche M3) : `values`, des codes qualifiés ou
  - `project_managers(project) -> list` — Les responsables ACTIFS d'un projet : son responsable (`Project.lead`) et ses membres de rôle
  - `level_managers(obj, like=None) -> tuple[list, bool]` — Ceux qui répondent AU NOM DU NIVEAU auquel `obj` est partagé (marche M3, 2026-12-23) : ses
  - `set_account_tier(user, tier: str)` — Le SEUL écrivain du niveau d'un compte, drapeaux Django compris ; rend le niveau posé.
  - `user_roles(user)` — Ensemble des clés de rôles métier d'un user (depuis ses Groups 'role:*').
  - `accessible(user, kind, element_id)` — Un user peut-il accéder à cet élément ? Point UNIQUE de décision (nav, vues, studio, outils).
  - `accessible_apps(user, app_ids)` — Sous-ensemble d'app_ids accessibles à user (préserve l'ordre).
  - `accessible_tools(user, tool_names)` — Sous-ensemble des outils `tool_api` que `user` peut exécuter (préserve l'ordre) — la
  - `presented_apps()` — Les outils que MONTRENT les vues des droits (scène de la présentation, constellation des
  - `access_cases()` — Tous les cas du modèle d'accès : chaque tier × chaque combinaison de rôles × chaque app.

### Accès ffmpeg

Résolution centralisée du binaire et des conversions (échappatoire FFMPEG_BINARY)

- **Domicile** : `wama/common/utils/ffmpeg_utils.py`
- **Module** : Résolution CENTRALISÉE de l'exécutable ffmpeg/ffprobe — brique commune WAMA.
- **API publique** (5) :
  - `is_wsl() -> bool` — True si on tourne sous WSL (Windows Subsystem for Linux).
  - `get_ffmpeg_exe() -> str` — Chemin d'un ffmpeg QUI FONCTIONNE (jamais None).
  - `get_ffprobe_exe() -> str` — Chemin de ffprobe. On le prend de PRÉFÉRENCE à côté du ffmpeg retenu (même install
  - `test_pattern_video(path: str, *, size: str='64x48', rate: int=20, seconds: float=3, audio_codec: str=None, video_filter: str=None, faststart: bool=False) -> str` — Une vidéo RÉELLE de mire (`testsrc`) en H.264, écrite à `path` par l'ffmpeg que WAMA
  - `adapt_path_for_ffmpeg(path: str, ffmpeg_exe: str=None) -> str` — Adapte un chemin pour ffmpeg quand on utilise un ffmpeg WINDOWS (.exe) depuis WSL :

### Accès scopé aux objets

Deux chemins NOMMÉS pour lire un objet partageable depuis une vue (possédé / visible)

- **Domicile** : `wama/common/utils/scoping.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Accès à un objet partageable depuis une vue — DEUX chemins nommés, et deux seulement.
- **API publique** (7) :
  - `visible_or_404(model, user, **kwargs)` — Objet que `user` a le droit de VOIR : le sien, ou partagé avec lui (unité/projet/public, ou
  - `listable_by(queryset, user)` — Ce que `user` a le droit de LISTER : `visible_to`, sauf pour un compte de visiteur (le
  - `can_view(instance, user, owner_field: str='') -> bool` — `user` peut-il VOIR cet objet DÉJÀ CHARGÉ ? Son propriétaire, le staff, ou quiconque peut le
  - `owned_or_404(model, user, **kwargs)` — Objet que `user` a le droit de MODIFIER — aujourd'hui : le sien, point.
  - `editable_or_404(model, user, *, trace: str='', **kwargs)` — Objet que `user` peut ÉDITER : le sien, ou un élément sur lequel il COLLABORE.
  - `can_edit(user, obj) -> bool` — Même règle qu'`editable_or_404`, pour un objet déjà en main (cards, gabarits, tâches).
  - `duplicable_or_404(model, user, **kwargs)` — Objet que `user` peut DUPLIQUER : tout ce qu'il peut voir (le sien, ou partagé avec lui).

### Activité vocale (le VAD garde-t-il la parole ?)

Confronte, sur quelques fenêtres du média, ce que le filtre de parole Silero retient à ce que l'énergie du signal dit actif : un VAD qui garde bien moins que l'actif rejette une parole lointaine. L'appelant décide (le transcriber transcrit alors sans filtre, réglage `vad_mode` auto) ; mesuré sur deux entretiens le 2026-09-25. `pause_windows` (2026-10-02) : fenêtres bornées couvrant TOUT l'audio, coupées au creux d'énergie — pour un moteur à fenêtre fixe sans repères de temps (FrWhisper) ; `quietest_point` : la même coupe sur un extrait seul, qu'emploie le découpage des audios longs du transcriber (`workers._split_audio_chunks`, plus de coupe à intervalle fixe). `speech_coverage` (2026-10-22) : la part de la parole que les segments rendus couvrent — un texte perdu se voit, quel que soit le moteur

- **Domicile** : `wama/common/utils/speech_activity.py` · **doc** : [wama/transcriber/TRANSCRIBER_CORRECTION.md §8](../../wama/transcriber/TRANSCRIBER_CORRECTION.md)
- **Module** : Activité vocale d'un enregistrement — le filtre de parole (VAD) garde-t-il ce que le signal porte ?
- **API publique** (8) :
  - `windows_for(duration_s: float) -> int` — Nombre de fenêtres sondées pour un média de `duration_s` secondes.
  - `active_frames(wave, sr: int, margin_db: float=ACTIVE_MARGIN_DB)` — Les trames de 100 ms ACTIVES (niveau au-dessus du plancher de bruit, 10ᵉ centile, de
  - `energy_active_ratio(wave, sr: int, margin_db: float=ACTIVE_MARGIN_DB) -> float` — Part des trames de 100 ms dont le niveau dépasse le plancher de bruit de `margin_db`.
  - `pause_windows(wave, sr: int, max_seconds: float, search_seconds: float=PAUSE_SEARCH_SECONDS) -> list` — `[(début, fin)]` en secondes, fenêtres CONTIGUËS couvrant TOUT l'audio, chacune ≤
  - `quietest_point(span, sr: int)` — Secondes, depuis le début de `span`, du MILIEU de sa trame de 100 ms la plus calme — là où
  - `vad_speech_ratio(wave, sr: int) -> float` — Part de l'audio que le VAD de faster-whisper retient, avec ses réglages par défaut.
  - `speech_coverage(path, spans, duration_s: float=0.0, windows: int=None, window_s: float=120.0, decode=None) -> dict` — La part de la PAROLE (trames actives à l'énergie) que couvrent les `spans` — `[(début,
  - `vad_rejects_speech(path, duration_s: float=0.0, windows: int=None, window_s: float=120.0, decode=None) -> dict` — Sonde `windows` fenêtres de `window_s` réparties dans le média (par défaut

### Actualisation des catalogues

REGISTRE des registres : une page catalogue déclare la CLÉ de son registre et hérite du bouton, de l'endpoint, de la permission et du compte-rendu. La NATURE déclarée (scan / mesure / re-déclaration / DÉRIVÉ) décide du rendu — un dérivé affiche « toujours à jour » au lieu d'un bouton qui ne ferait rien — ET le LIEU d'exécution : état partagé → tâche Celery non bloquante, registre en mémoire → sur place, avec propagation aux autres workers gunicorn. Depuis le 2026-10-13 : LIRE les registres (pages, model manager compris) relève du droit d'accès `registries`, tout compte sauf le visiteur ; les GÉRER — actualiser, et pour les modèles installer, supprimer, prospecter, libérer la carte — d'UNE règle, `can_manage_registries` (profil développeur ou administrateur). Depuis le 2026-12-06, une famille à lignes d'AUTEUR déclare le module de ses gestes (`Registry.gestures` : partager, retirer, rendre système) — la vue de sa page appelle ce module, l'outil de l'assistant `manage_registry_entry` le lit à la déclaration, jugé par la politique de la même page ; la vue `registry_gestures` (`common:registry_gestures`) en est l'aiguille de page, LUE au registre ; depuis le 2026-12-07, toute vue de famille y passe ses gestes communs (`views.family_gestures`, ses gestes propres en plus : créer, modifier, copier). Retirer suit UNE règle (`ownership.removal_refusal` / `remove_row`) : son auteur, ou un administrateur, ligne système comprise, sauf ce qui VIT dans le dépôt (crochet facultatif `in_repo(row)` du module). Un crochet facultatif `after_promotion(row, by)` suit une validation (`ownership.promote_element`). Depuis le 2026-12-08, les gestes COMMUNS d'un module vivent UNE fois (`services/owned_gestures.OwnedGestures` : la ligne visible, partager, retirer, rendre système, le refus et son code HTTP) — un module n'écrit que sa lecture (`rows`), ses frontières de promotion et `as_dict` ; le propriétaire se lit au modèle (`owner` ou `user`, `owner_field_of` : un pipeline). Dans une page, « Supprimer » et « Rendre système » sont menés par `wama-owned-gestures.js` (posé par `_owned_row_gestures.html`, la question de la page en `data-confirm`)

- **Domicile** : `wama/common/registries.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Registre des REGISTRES — l'actualisation devient un mécanisme, pas une page.
- **API publique** (19) :
  - `class RefreshResult` — Compte-rendu UNIFORME d'une actualisation, quelle que soit sa nature.
  - `class Registry` — Ce qu'une page catalogue déclare pour hériter de l'actualisation.
  - `execution_of(r: Registry) -> str`
  - `register(r: Registry) -> Registry`
  - `get(key: str) -> Registry`
  - `family_rows(registry)` — Les lignes d'une famille portée : `owner_model`, restreint à son kind quand la table est le
  - `family_of(row)` — Le registre porté dont `row` est un élément, ou None — par sa table, et par son kind quand
  - `carried_rows(element_id, *, access_kind: str='', manifest_kind: str='')` — Les lignes qui portent la provenance de l'élément `element_id` — `owner_model` filtré par
  - `declaring_app(element_id, *, access_kind: str) -> str` — L'app qui déclare l'élément du CODE `element_id`, lue par le registre de sa famille
  - `declared_in_code(element_id, *, access_kind: str) -> bool` — La clé `element_id` désigne-t-elle aussi un élément du CODE (`Registry.in_code`) ?
  - `is_authorized(r: Registry, user) -> bool` — Ce compte peut-il ACTUALISER ce registre ? Le lire relève de l'accès à l'outil « Registres »
  - `refusal(r: Registry) -> str` — Le motif d'un refus d'actualisation, lisible tel quel (les vues y lisent « réservé »).
  - `mark_refreshed(key: str) -> None` — Signale aux AUTRES processus qu'ils sont périmés.
  - `synchronize(key: str) -> bool` — Recharge SI un autre processus a actualisé depuis notre dernier passage. Rend True s'il a
  - `refresh(key: str, *, user=None) -> RefreshResult` — Exécute l'actualisation ICI, en synchrone. Chronomètre et uniformise le compte-rendu.
  - `launch(key: str, *, user=None) -> dict` — LE point d'entrée des vues. Décide où l'actualisation tourne et rend une réponse immédiate.
  - `task_state(task_id: str) -> dict` — État d'une actualisation lancée en Celery — de quoi faire patienter l'utilisateur.
  - `overview(with_coverage: bool=False) -> List[dict]` — Photo de tous les registres, pour l'UI et pour la documentation générée.
  - `run_startup() -> Dict[str, RefreshResult]` — Passe les registres marqués `on_startup`. Appelé une fois par processus.

### Annuaire lu par unité et comptes pré-inscrits

Retrouve les personnes d'une unité de l'annuaire, avec l'état de leur compte (sans compte, ou l'état lu par `moderation.account_states` : actif, pré-inscrit, en attente, désactivé, fermé et qui demande à revenir), et PRÉ-INSCRIT celles qui n'en ont pas : compte inactif, sans mot de passe local ni rôle, créé par le moteur de connexion lui-même — un administrateur peut l'activer avant la première venue. Lecture seule côté annuaire, liste FERMÉE d'attributs, le minimum sur le compte (identité, unité principale), personne de prévenu ; la liaison est aussi celle de `org_sync`. Une lecture (`lookup`) et une borne par passage pour ses trois surfaces : la commande `preregister_accounts` (sans effet sans `--apply`), la page des utilisateurs (« Importer depuis l'annuaire », « Activer la sélection ») et l'assistant (`list_directory_accounts`, `preregister_accounts`, `activate_accounts`). `reconcile` et la tâche quotidienne `common.reconcile_directory_accounts` disent aux administrateurs les arrivées des unités suivies et les départs, sans rien créer

- **Domicile** : `wama/accounts/directory.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : L'annuaire lu PAR UNITÉ, et les comptes préparés AVANT une première connexion (2026-11-25, demande de Fabien). Doc : `PROFILES_PERMISSIONS.md §1.12`.
- **API publique** (18) :
  - `class DirectoryUnavailable(Exception)` — L'annuaire n'est pas réglé, ne répond pas ou refuse la question — motif pour l'opérateur.
  - `connect()` — Une liaison ouverte à l'annuaire des réglages — LA liaison de toute lecture hors connexion
  - `session(conn=None)` — La liaison reçue, ou une liaison ouverte pour l'occasion et refermée ensuite.
  - `unit_record(attrs)` — Fiche d'unité → `{code, name, type, parent}`, ou None sans code. Le libellé d'abord, le
  - `search_units(conn, filterstr: str) -> list` — Les fiches d'unité qui répondent à `filterstr`, dans la base des structures des réglages.
  - `find_units(text: str, *, exact: bool=False, conn=None) -> list` — Les unités que désigne `text` — contenu dans le code ou le libellé, ou le code EXACT —
  - `login_attribute() -> str` — L'attribut qui porte l'identifiant de connexion — lu du filtre de recherche des réglages
  - `person_attributes() -> tuple` — La liste FERMÉE de ce qu'on lit d'une fiche de personne : son identifiant, les champs
  - `people_of(codes, *, conn=None) -> list` — Les personnes dont l'unité PRINCIPALE est l'une des unités `codes`, triées par
  - `person_org(username: str, *, conn=None) -> dict` — Ce que l'annuaire porte AUJOURD'HUI du rattachement de `username` : les champs de profil
  - `accounts_named(usernames) -> dict` — Les comptes WAMA de ces identifiants, `{identifiant en minuscules: compte}` — sans la casse,
  - `with_account_state(people) -> list` — Chaque personne avec l'état de son compte WAMA (`state`) : `STATE_ABSENT` sans compte,
  - `lookup(text: str='', codes=()) -> dict` — Les unités que désignent `text` (contenu dans le code ou le libellé) et `codes` (exacts),
  - `state_labels() -> dict` — Clé → libellé de tout état que `with_account_state` peut rendre.
  - `followed_units() -> list` — Les codes EXACTS des unités que cette instance suit (réglage
  - `reconcile(codes=None, *, conn=None) -> dict` — Rapproche WAMA de l'annuaire pour les unités `codes` (défaut : `followed_units`), sous-unités
  - `report_reconciliation(report: dict) -> int` — Prévient les administrateurs, DANS WAMA, de ce qu'un rapprochement a trouvé — rien s'il n'a
  - `preregister(usernames, *, limit: int=PREREGISTER_LIMIT) -> dict` — Crée, INACTIF, le compte de chaque identifiant qui n'en a pas ; rend

### Arbre organisationnel depuis l'annuaire

ou=structures (SUPANN) → OrgUnit + parents ; peuple ce dont dépend le partage par unité (RAG labo, médiathèque). Lecture seule côté LDAP, idempotente

- **Domicile** : `wama/accounts/management/commands/sync_org_units.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Synchronise l'arbre `OrgUnit` depuis l'annuaire SUPANN (`ou=structures`).
- **API publique** (2) :
  - `deviner_type(type_supann: str, code: str) -> str` — Type d'unité, best-effort. Le TYPE est cosmétique ; ne jamais bloquer une synchro dessus.
  - `class Command(BaseCommand)`

### Bascules de fonctionnalités

Registre de Feature par app + surcharges JSON de l'objet porteur — comparer AVEC/SANS. Depuis le 2026-12-19 (demande de Fabien : « regrouper par type de levier, une maîtresse et des sous-bascules ») : des FAMILLES déclarées à côté du registre (`FeatureFamily`, chaque bascule d'une seule, `family_problems`), le catalogue servi dans leur ordre (`describe(…, families)`), et le panneau COMMUN (`wama-feature-flags.js`, `WamaFeatureFlags.panel`) : un groupe par famille, sa bascule maîtresse DÉRIVÉE de ses sous-bascules (toutes, aucune, mixte) qui les règle toutes d'un geste, la portée (immédiat, en partie, au recalcul) en marque de ligne

- **Domicile** : `wama/common/utils/feature_flags.py`
- **Module** : Bascules de fonctionnalités (feature flags) portées par un objet-config — mécanisme GÉNÉRIQUE.
- **API publique** (9) :
  - `class Feature`
  - `class FeatureFamily`
  - `family_problems(families, registry)` — Ce qui rend un registre de familles incohérent avec ses bascules — [] quand chaque bascule
  - `read_by(registry, config, process)` — État {clé: bool} des bascules que le process `process` lit — sa photo au lancement.
  - `with_legacy(registry, process, photo)` — Photo {clé: bool} d'un calcul de `process`, complétée de l'état `legacy` de chaque bascule
  - `resolve(registry, config)` — État effectif {key: bool} : défauts du registre surchargés par config['features'].
  - `is_enabled(registry, config, key)` — État effectif d'UNE bascule (KeyError si la clé n'est pas au registre).
  - `describe(registry, config=None, families=())` — Catalogue sérialisable pour l'UI : métadonnées + état effectif de chaque bascule. Avec
  - `sanitize_overrides(registry, raw)` — Filtre un dict de surcharges venu du client : clés connues, valeurs booléennes.

### Bases de publications scientifiques

Un connecteur par base (OpenAlex, Crossref, HAL, arXiv) derrière UN contrat : une notice normalisée (`Publication` : DOI en minuscules, auteurs et ORCID, année, revue, résumé, lien, PDF en accès ouvert, identifiants). L'inventaire vient des sources `kind='publications'` du registre ; seules celles qui ont un connecteur sont interrogées. La recherche part vers toutes les bases EN MÊME TEMPS, fusionne par DOI (le reste du dédoublonnage est la marche M2) et DIT chaque base en panne, en quota ou qui refuse la clé. Clé de chacun au profil (OpenAlex), adresse de contact de Crossref posée par la personne, jamais celle de son compte (décision D11). Outil de l'assistant `search_publications`, que le bibliographe du concile reçoit sans câblage (lecture)

- **Domicile** : `wama/common/publications/registry.py` · **doc** : [docs/construction/suivi/ROADMAP.md](../construction/suivi/ROADMAP.md)
- **Module** : Quelles bases de publications, pour qui — et la recherche dans plusieurs bases à la fois.
- **API publique** (5) :
  - `connector_slugs() -> list[str]`
  - `declared_sources() -> list` — Les sources `publications` du registre QUI ONT un connecteur, dans l'ordre de la fusion.
  - `connector_for(slug: str, user) -> BasePublicationSource` — Le connecteur de `slug`, prêt à interroger avec la clé et la portée de `user`.
  - `merge(lists: list[list[Publication]], limit: int) -> list[dict]` — Les notices de plusieurs bases, sans doublon de DOI, au plus `limit`.
  - `search(user, query: str, *, sources=None, max_results: int=10, year_from: int | None=None, year_to: int | None=None) -> dict` — Cherche `query` dans les bases `sources` (toutes celles qui ont un connecteur par défaut),

### Cache-busting statique

`{% static_v %}` = `{% static %}` + `?v=<mtime>` : le navigateur re-télécharge un fichier statique dès qu'il change, le garde en cache sinon

- **Domicile** : `wama/common/templatetags/wama_static.py`
- **Module** : Cache-busting statique centralisé pour WAMA.
- **API publique** (1) :
  - `static_v(path)` — URL statique + `?v=<mtime>` pour casser le cache navigateur au changement.

### Card désactivée (active / inactive dans ce qui la contient)

Une card DÉSACTIVÉE reste à sa place avec ses réglages et ses fichiers ; ce que sa card source COMPOSE se fait sans elle, la réactiver la rend (2026-12-01, décision de Fabien : « on a qu'à la désactiver »). UNE vérité (revue le 2026-12-02, « un alignement complet ») : le process qui compose les cards dérivées NOMME le réglage de la source qui dit les parties laissées de côté (`ProcessSpec.composes_derived`, « Pistes à retirer » pour la refusion du composer) — réglable d'avance comme tout réglage (volet, ⚙, lot, Studio, assistant), ÉCRIT par le geste « Désactiver / Réactiver » du menu « … » d'une card dérivée (`wama-card-menu.js`, route `common:api_card_active`, outil `set_card_active` — par l'écrivain de réglages déclaré, `write_element_settings`, et il faut pouvoir modifier la card source), LU sur la card ; il périme le process comme tout réglage surveillé. UNE découpe de la liste tapée et UNE règle de nom (`derived_cards.part_names`, `names_part` : le rôle ou le libellé, sans la casse), lues aussi par la glu qui compose. La première forme (une table `InactiveCard`, seconde vérité, née après les cards) est retirée. GÉNÉRALISÉ le 2026-12-20 (Fabien : « partout et pour toutes les cards, même imbriquées », l'activation PORTÉE PAR LE LOT) : une card qui n'est pas une partie composée a pour contenant son LOT, qui retient ses membres désactivés (`BatchActivity`, adressée comme `BatchSettings` — UNE vérité par card : la source si elle compose, sinon le lot) ; ce qui suit une source désactivée dépend de sa NATURE (Fabien, 2026-12-24, `role_kind`) : une variation et une partie la suivent, un EXTRAIT garde son état — et le geste dit combien restent actifs (`active_extracts`) ; un lancement dont toutes les cards sont désactivées ne lance rien et le dit (`nothing_to_launch`) ; « Tout lancer » et le ▶ du lot sautent les désactivées (`active_only`), comme le plan et les cycles du lot ; gestes de sélection « Désactiver (N) », « Réactiver (N) », « Activer seulement la sélection » (`set_many`, `keep_only` : les autres cards du MÊME contenant) — jamais l'effet de bord d'un autre geste. Revérification du 2026-12-20 : le ▶ d'une étape sur un lot et la répétition d'un lot sautent aussi les désactivées ; l'état d'un lot part avec lui quel que soit le déclencheur (`BatchMixin.delete`) ; la file le lit en masse (`batch_common.prefetch_batches`) ; l'assistant le LIT (`list_my_items`, `active`). ⏳ les calques (la composition d'un lot), l'export d'un lot, une card hors de tout lot (refus nommé)

- **Domicile** : `wama/common/services/card_activity.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Une card ACTIVE ou DÉSACTIVÉE dans ce que sa card source COMPOSE — `WAMA_APP_GENERATION_ROUTE §10.7.6`, « Décisions de Fabien du 2026-12-01 », revue le 2026-12-02.
- **API publique** (10) :
  - `composing_setting(card) -> tuple` — `(source, nom du réglage)` quand `card` est une card DÉRIVÉE dont un process de la source
  - `is_active(card, _depth: int=0) -> bool` — La card est-elle active ? Active dans son contenant (le réglage de la source qui compose ses
  - `inactive_ids(items) -> set` — Les identifiants (texte) des cards de `items` qui sont désactivées — les lots et leurs
  - `active_only(items) -> list` — `items` sans ses cards désactivées, dans leur ordre — ce que lancent « Tout lancer » et le
  - `active_extracts(cards, user) -> list` — Les EXTRAITS encore actifs des cards `cards` que `user` peut modifier : ce que la désactivation
  - `nothing_to_launch(items) -> str` — Pourquoi un lancement n'a rien lancé quand TOUTES ses cards sont désactivées ; '' sinon. Dit par
  - `forget(lot) -> int` — Le lot disparaît : ce qu'il laissait de côté aussi (appelé avec `batch_settings.forget`).
  - `set_active(card, active: bool) -> bool` — Active ou désactive la card dans SON contenant. Rend True quand l'état a changé.
  - `set_many(cards, active: bool) -> int` — Le même geste sur une SÉLECTION : chaque card dans son contenant (les cards d'un même lot en
  - `keep_only(cards) -> int` — « Activer seulement la sélection » : dans chaque contenant des cards choisies (leur lot, ou

### Chemins média

Emplacements canoniques des entrées/sorties par app et par utilisateur (`app_media_dir` : `users/<uid>/<app>/input|output`). ⭐ Depuis le 2026-09-23 la brique décide aussi POINTER ou COPIER (`reference_or_copy`, décision de Fabien, cible annoncée le 12/09) : une source déjà sous `users/<uid>/` du MÊME utilisateur est désignée telle quelle — un `FileField` est déjà un pointeur, l'aperçu commun sert `/media/<chemin stocké>` — tandis qu'un dépôt depuis le poste, un dossier connecté (hors `MEDIA_ROOT`, et un traitement ne lit pas un disque réseau), une URL ou l'arbre d'AUTRUI se copient. ⚠ Une app qui lit ses entrées PAR DOSSIER (cam_analyzer, RTMaps) garde la copie, et son site le dit. ⭐ Depuis le 2026-09-28 : un asset SYSTÈME actif se pointe aussi, `readable_by` est LA règle de ce qu'un utilisateur peut désigner, et `received_inputs` est ce qu'une vue d'upload REÇOIT — un fichier téléversé ou DÉSIGNÉ (`<champ>__designated` : médiathèque, arbre), par la même vue, avec l'état du volet ; `designate` est la même désignation pour les outils de l'assistant (`tool_api.add_to_*`). ⭐ Depuis le 2026-09-29 : un asset de médiathèque PARTAGÉ (labo, projet, public) est désignable et POINTÉ par les personnes concernées — même règle de visibilité que la liste (`scoping.listable_by`), le compte anonyme n'en hérite pas. Depuis le 2026-10-20 : `check_designation`, les gardes de `designate` sans pointer ni copier — pour qui RETIENT une désignation avant qu'une app la reçoive (card d'entrée du Studio) ; depuis le 2026-10-22, `designated_file`, le fichier DISQUE de la désignation (dossier connecté compris) pour qui la LIT sans la recevoir (lot, « Jeu de données » et Sortie du Studio : `MEDIA_ROOT/<chemin>` manquait un montage)

- **Domicile** : `wama/common/utils/media_paths.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : WAMA Common - Media Path Utilities
- **API publique** (38) :
  - `get_app_media_path(app_name: str, user_id: Union[int, str], subfolder: str='input') -> Path` — Get the absolute path for an app's user-specific media folder.
  - `class OutsideMediaRoot(ValueError)` — Le chemin demandé sort de MEDIA_ROOT (traversée `..`, dossier frère, absolu étranger).
  - `resolve_under_media_root(candidate, *, must_exist: bool=True)` — Résout un chemin — absolu, ou RELATIF à MEDIA_ROOT — et GARANTIT qu'il y reste.
  - `resolve_media_file(candidate)` — Le fichier à LIRE pour un chemin de média reçu : `(chemin disque, chemin relatif)`, sous la garde
  - `name_in_use(path: Path) -> bool` — Ce nom est-il pris : par un fichier, ou par l'entrée d'une card qui n'est plus que dans un dossier
  - `get_app_media_url(app_name: str, user_id: Union[int, str], subfolder: str='input') -> str` — Get the URL path for an app's user-specific media folder.
  - `ensure_app_media_dirs(app_name: str, user_id: Union[int, str]) -> dict` — Ensure input and output directories exist for an app/user.
  - `get_unique_filename(folder: Union[str, Path], filename: str) -> str` — Generate a unique filename in a folder.
  - `app_media_dir(app_name: str, user_id: Union[int, str], subfolder: str='input') -> str` — Dossier média d'une app, RELATIF à `MEDIA_ROOT` — la FORME du chemin, en un seul endroit.
  - `get_relative_media_path(app_name: str, user_id: Union[int, str], subfolder: str, filename: str) -> str` — Get the relative path for storing in Django FileField.
  - `copy_into_app_input(source_path, app_name: str, user_id, subfolder: str='input', allowed_exts=None, *, for_instance=None, field=None, provenance_kind='temp', p…` — Copy a source file into an app's media folder with collision-safe naming.
  - `in_user_home(rel_path, user_id) -> bool` — Ce chemin (relatif à `MEDIA_ROOT`) est-il DANS l'arbre de CET utilisateur ?
  - `reference_or_copy(source_path, app_name: str, user_id, subfolder: str='input', allowed_exts=None, *, for_instance=None, field=None, provenance_kind=None, prove…` — POINTER le fichier s'il est déjà dans l'arbre de l'utilisateur, le COPIER sinon.
  - `is_system_asset_file(rel_path) -> bool` — Ce chemin est-il le fichier d'un asset SYSTÈME actif de la médiathèque ?
  - `readable_by(rel_path, user) -> bool` — Cet utilisateur peut-il DÉSIGNER ce fichier comme entrée d'une card ?
  - `designation_field(field: str) -> str` — Le champ POST qui porte la désignation du champ fichier `field`.
  - `keep_in_rag_field(field: str) -> str` — Le champ POST qui demande de garder aussi au RAG les fichiers du port `field`.
  - `class ReceivedInput` — UN fichier reçu par une vue d'upload : téléversé, ou DÉSIGNÉ.
  - `class ReceivedInputs(list)` — Les entrées reçues, plus `refusal` : le motif du premier refus (désignation illisible,
  - `class InputRefused(ValueError)` — Une désignation refusée : hors `MEDIA_ROOT`, absente, ou illisible pour cet utilisateur.
  - `designate(path, user, app_name: str, subfolder: str='input') -> ReceivedInput` — UN fichier DÉSIGNÉ par son chemin (relatif à `MEDIA_ROOT`, ou absolu dessous), reçu pour
  - `designated_source(path, user)` — `(fichier disque, chemin désigné)` d'une désignation qui passe les gardes de `designate`
  - `check_designation(path, user) -> str` — Le chemin désigné, s'il passe les gardes de `designate` — sans rien pointer ni copier.
  - `designated_file(path, user) -> str` — Le fichier DISQUE d'une désignation qui passe les gardes de `designate` — sans rien pointer
  - `received_inputs(request, user, app_name: str, field: str='file', subfolder: str='input') -> ReceivedInputs` — Ce qu'une vue d'upload reçoit : les fichiers TÉLÉVERSÉS sous `field`, puis les fichiers
  - `received_port(request, user, app_name: str, port: str, *legacy: str, subfolder: str='input') -> ReceivedInputs` — Ce qu'une vue de dépôt reçoit sur le PORT `port` : posté sous l'id du port (le contrat de
  - `received_work(request, user, app_name: str, *legacy: str, domain: str=None, subfolder: str='input') -> ReceivedInputs` — Le fichier de TRAVAIL d'un dépôt : reçu sous l'id de l'un des ports de travail que la card
  - `received_content(request, user, app_name: str, *legacy: str, domain: str=None, subfolder: str='input') -> ReceivedInputs` — Le DOCUMENT versé sur le port de CONTENU texte d'un dépôt (`work_text`, 2026-11-26,
  - `work_posted(request, app_name: str, *legacy: str, domain: str=None) -> bool` — Un fichier de travail est-il POSTÉ (téléversé ou désigné) sur l'un des ports de travail de la
  - `posted_text(request, app_name: str, *legacy: str, domain: str=None, role: str=None) -> str` — Le TEXTE d'un dépôt (consigne, contenu à dire…) : posté sous l'id de l'un des ports texte que
  - `typed_content(text: str, *, title: str='', fallback: str='text') -> ReceivedInput` — Un CONTENU texte SAISI devient un DOCUMENT : le `.txt` que la card range sur son port de
  - `posted_port(request, port: str, *legacy: str) -> str` — Le TEXTE posté sur un port de consigne ou de contenu : sous l'id du port, sinon sous l'un de
  - `class UploadToUserPath` — Callable class for Django FileField upload_to that generates user-specific paths.
  - `system_asset_relpath(asset_type: str, filename: str) -> str` — Chemin relatif (sous `MEDIA_ROOT`) d'un asset système : un sous-dossier par NATURE.
  - `class UploadToSystemAssetPath` — `upload_to` de `SystemAsset.file` — `media_library/system/<asset_type>/<fichier>`.
  - `upload_to_user_input(app_name: str)` — Convenience function to create an UploadToUserPath for input folder.
  - `upload_to_user_output(app_name: str)` — Convenience function to create an UploadToUserPath for output folder.
  - `migrate_file_to_user_path(old_path: Union[str, Path], app_name: str, user_id: Union[int, str], subfolder: str='input', move: bool=True) -> Optional[str]` — Migrate a file from old location to new user-specific location.

### Classeurs (ranger des éléments sans les déplacer)

Un classeur RANGE, un lot TRAITE (décisions de Fabien, 2026-12-21 et 2026-12-24). Classer n'écrit qu'un LIEN (`BinderEntry` : famille, nature, clé en texte) : un élément peut être dans plusieurs classeurs, l'en retirer ou supprimer le classeur ne le supprime pas. PARTAGER un classeur (`binder_sharing`, 2026-12-26) est le partage de tout WAMA appliqué à ce qu'il contient : même fenêtre, portées, modes, consentement et accord au retrait ; chaque droit donné par lui porte ce classeur (`ObjectGrant.through_binder`), ce qui y entre ensuite suit, ce qui en sort est repris. Un classeur se range dans un autre par la même table (jamais de cycle, `move`). Ce qui se classe se DÉRIVE (`filing_family`) : toute surface de file (card et lot) et tout registre qui déclare `share_modes` ; les médias ont déjà leurs dossiers. La lecture passe par la visibilité de chaque famille (`resolve`). Le FILTRE d'une file ne restreint que l'affichage, la page passe devant le compte (`current_filter`). Page « Mes classeurs », « Classer dans… » des cards, lots, sélections et lignes de registre, pastille, arbre du volet gauche (`wama-binders.js`) ; outils `list_my_binders`, `list_binder_kinds`, `read_binder`, `manage_my_binder`, `file_in_binder`, `filter_by_binder`. Son TYPE (`binder_kinds` : libre, projet, expérimentation) est déclaré une fois et ne change que la FICHE, relue à chaque affichage ; un projet naît de là, à son auteur (`services/projects.py`). ⏳ « Tout lancer »

- **Domicile** : `wama/common/services/binders.py` · **doc** : [docs/construction/exploitation/WAMA_COLLABORATION.md](../construction/exploitation/WAMA_COLLABORATION.md)
- **Module** : Les CLASSEURS — ranger des éléments de WAMA sans les déplacer (`WAMA_COLLABORATION §4.9`, décisions de Fabien des 2026-12-21 et 2026-12-24). Les gestes sont ceux de leur auteur ; un classeur PARTAGÉ se lit (`readable_by`), et ce que ce partage fait de son contenu vit dans `binder_sharing`.
- **API publique** (25) :
  - `class BinderRefused(Refused)` — Refus MOTIVÉ — le motif est destiné à l'utilisateur ; `status` est le code HTTP de la vue.
  - `binders_of(user)` — Les classeurs du compte ; aucun pour un visiteur.
  - `binder_of(user, pk) -> Binder`
  - `readable_by(user)` — Les classeurs que le compte LIT : les siens et ceux qu'on lui partage. Aucun geste ne s'y décide.
  - `readable_binder(user, pk) -> Binder`
  - `tree(user, *, received: bool=False) -> list` — Les classeurs du compte — ceux qu'on lui partage, avec `received` — dans l'ordre de l'ARBRE (chacun
  - `with_descendants(user, pk) -> set` — Le classeur et tous ceux qu'il contient, à toute profondeur.
  - `create(user, name, *, parent=None, tone: str='') -> Binder` — Un classeur neuf, rangé dans `parent` s'il est donné. Sans teinte choisie, la moins employée.
  - `update(user, pk, *, name=None, tone=None) -> Binder`
  - `set_kind(user, pk, kind, subject: str='', *, new_name: str='') -> Binder` — Donner son TYPE au classeur (`binder_kinds`) et ce qu'il désigne ; `new_name` CRÉE ce qu'il désigne
  - `take_out(row) -> tuple` — Sortir le classeur de l'arbre : `(celui qui le contenait, ceux qu'il contient)`.
  - `put_in(holder, pks) -> None` — Ranger ces classeurs dans `holder` (sa clé) ; à la racine sans lui.
  - `move(user, pk, parent=None, *, consent: bool=False) -> Binder` — Ranger le classeur dans `parent`, ou à la racine : il quitte celui qui le contenait. Jamais dans
  - `delete(user, pk) -> dict` — Supprimer LE classeur : ce qu'il contenait reste où il vit, et ses sous-classeurs remontent d'un
  - `class FilingFamily` — Une famille CLASSABLE : comment lire, parmi des clés, ce que le compte voit.
  - `filing_registry(key)` — Le registre partageable `key`, ou None (une file).
  - `filing_family(key) -> FilingFamily | None` — La famille classable `key` — une surface de file, ou un registre partageable ; None sinon.
  - `resolve(user, coords) -> dict` — `{(famille, nature, clé): objet}` — ce que le compte VOIT parmi ces coordonnées. Une famille
  - `file(user, pk, coords, *, consent: bool=False) -> dict` — CLASSER ces éléments : `{added, already, shared}` — `shared` : qui les voit désormais, le classeur
  - `unfile(user, pk, coords) -> dict` — RETIRER ces éléments du classeur — le lien part, et ce que le classeur en donnait à voir :
  - `filed_in(user, coords) -> dict` — `{(famille, nature, clé): [classeurs]}` — où ces éléments sont DÉJÀ classés, par le compte.
  - `contents(user, pk) -> list` — Ce que le classeur contient et que le compte VOIT, rangé par famille : `[{family, label,
  - `set_filter(user, pk=None, *, surface: str='') -> dict` — Ne montrer que ce que contient le classeur `pk`, sous-classeurs compris — sur la file `surface`,
  - `current_filter(user, surface: str='') -> dict` — Le filtre en vigueur : `{binder, name, level: 'page' | 'everywhere', includes: [classeurs]}`,
  - `queue_state(user, surface: str='') -> dict` — Ce que la page d'une file montre des classeurs, en UNE lecture : l'arbre, le filtre en vigueur, et

### Connexion d'un utilisateur par OAuth 2

UNE mécanique pour tout service où l'utilisateur accorde un accès dans SON navigateur (sortie du gestionnaire de fichiers le 2026-12-24) : demande (code d'autorisation + PKCE), attente en session, RETOUR à une adresse unique pour tous les usages (`/common/oauth/callback/`), échange, renouvellement, révocation d'un accès dont l'app n'a rien fait. L'app déclare ce qu'elle demande (`OAuthAccess`) et ce qu'elle fait du jeton (`register_purpose`). Le client OAuth est celui de l'instance (page Sources externes, `identifiant:secret`). Premier usage : Google Drive et OneDrive

- **Domicile** : `wama/common/utils/oauth_client.py` · **doc** : [docs/construction/suivi/ROADMAP.md](../construction/suivi/ROADMAP.md)
- **Module** : La connexion d'un utilisateur à un service qui parle OAuth 2 — UNE mécanique pour tous.
- **API publique** (13) :
  - `class OAuthAccess` — Ce qu'une app demande à un fournisseur : chez qui, et pour quoi faire.
  - `client_of(access: OAuthAccess) -> tuple[str, str]` — `(identifiant, secret)` du client OAuth de l'instance, ou `('', '')`.
  - `is_offered(access: OAuthAccess) -> bool` — L'instance a-t-elle posé son client ? Sinon rien à proposer à l'utilisateur.
  - `exchange(access: OAuthAccess, code: str, verifier: str, redirect_uri: str)` — `(jeton | None, erreur)` — échange le code reçu au retour contre un jeton.
  - `refresh(access: OAuthAccess, token: str) -> str | None` — Un jeton renouvelé, ou None. À garder à la place de l'ancien : certains fournisseurs en
  - `revoke(access: OAuthAccess, token: str) -> bool` — Révoque le jeton chez le fournisseur qui le permet (Google). Microsoft n'a pas de révocation
  - `read_json(access: OAuthAccess, token: str, url: str) -> dict` — Une lecture au nom de l'utilisateur ({} si le fournisseur ne répond pas, ou refuse).
  - `class Purpose`
  - `register_purpose(key: str, *, access_of: Callable, granted: Callable) -> None` — Déclare un usage — au `ready()` de l'app qui s'en sert. Idempotent.
  - `redirect_uri(request) -> str` — L'adresse de RETOUR à déclarer chez le fournisseur : celle de l'instance quand elle est posée
  - `start(request, purpose: str, target: str, name: str='')` — `({flow_id, login_url} | None, erreur)` — la page du fournisseur à ouvrir, et l'identifiant à
  - `complete(request)` — Le RETOUR du fournisseur : `(corps, statut)`, ou None si `state` n'est pas une demande de cette
  - `outcome(request, flow_id: str)` — `(corps, statut)` de la demande `flow_id`, ou None si ce n'en est pas une de cette session.

### Copie de lecture des vidéos et des audios

Une vidéo qu'une card porte et que le navigateur ne lit pas (conteneur, profil H.264, pixels — pas le seul nom du codec) reçoit, DÈS SON IMPORT et quelle que soit la voie, une copie de lecture H.264 servie par l'aperçu SEULEMENT ; l'original reste intact pour les traitements (2026-10-06, décision de Fabien). Rangée dans le dossier CACHÉ de l'utilisateur (`users/<id>/.preview/`), jamais à côté de l'original ni dans un dossier connecté ; balayée quand l'original part ; ni orpheline pour l'intégrité, ni dédupliquée, ni sauvegardée. Récepteur générique sur les champs fichier, tâche `common.make_playback_copy` (CPU), rattrapage `manage.py playback_copies`. Le verdict lit la sonde COMMUNE (`media_probe.probe_video_format`) ; l'écriture partage le geste de `ensure_h264`. 2026-11-16 : une PAGE D'ÉDITION lit aussi la copie (`surface_views._media_url`) et, la trouvant absente, la DIT et la remet en file (`playback_state`, une fois par quart d'heure) ; la vidéo se charge d'elle-même quand la copie est prête. 2026-11-18 : un AUDIO que le navigateur ne POSITIONNE pas juste (MP3 : jusqu'à 771 ms ; AAC brut et Vorbis : ~23 ms) reçoit la sienne, AAC en M4A, par la même voie — formats déclarés une fois (`SEEK_INEXACT_AUDIO`, verdict `seekability` sur `media_probe.probe_audio_format`), déclaration tenue par le banc nocturne `common.audio_seek` (mesure dans Chromium) ; servie à tout lecteur (`playback_url`) : aperçu, pages, mixage des pistes ; même cycle que les vidéos, une copie manquante remise en file par la page qui l'ouvre — UNE décision pour l'import, le rattrapage et la page (`copy_verdict`)

- **Domicile** : `wama/common/utils/video_compat.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Browser-compatibility helpers for video files.
- **API publique** (24) :
  - `get_video_codec(file_path: str, *, timeout: int=10) -> Optional[str]` — Return the codec name of the first video stream, lowercased
  - `is_browser_compatible_codec(codec: Optional[str]) -> bool` — True when the codec is one HTML5 ``<video>`` can play directly.
  - `ensure_h264(file_path: str, *, timeout: int=1800) -> Union[bool, str]` — Ensure a video is browser-compatible. When the codec is already in
  - `keyed_suffix(key: str, family: str=KEYED_SUFFIX) -> str` — Le suffixe du fichier dérivé à clé `key` (un identifiant) dans sa famille — pure.
  - `seekability(info: Optional[dict]) -> tuple` — `(positionnable, raison)` d'un audio décrit par la sonde commune (`media_probe.
  - `playability(info: Optional[dict]) -> tuple` — `(lisible, raison)` d'une vidéo décrite par la sonde COMMUNE (`media_probe.
  - `derived_rel(rel: str, suffix: str) -> str` — Le chemin (relatif à MEDIA_ROOT) d'un fichier DÉRIVÉ d'un média — pure. Sous
  - `playback_copy_rel(rel: str) -> str` — Le chemin de la copie de lecture d'un média (`derived_rel`) — `.m4a` pour un audio, `.mp4`
  - `playback_copy_for(rel: str) -> str` — La copie de lecture À JOUR d'un média (chemin relatif), ou '' — plus ancienne que
  - `playback_url(rel: str) -> str` — L'adresse qu'un LECTEUR reçoit pour le média `rel` : celle de sa copie de lecture à jour,
  - `audio_copy_args(codec: str) -> list` — La recette ffmpeg de la copie de lecture d'un audio : AAC en M4A, index en tête (faststart).
  - `copy_verdict(rel: str, source: str) -> tuple` — `(copie à faire, raison, recette ffmpeg)` d'un média présent sur le disque — LA décision,
  - `make_playback_copy(rel: str, *, timeout: int=3600) -> str` — Crée la copie de lecture d'un média si le navigateur ne le lit pas — ou, pour un audio, ne
  - `note_derived(rel: str, copy: str, gesture: str) -> None` — La FILIATION d'un fichier dérivé (`ROUTE §10.7.17`, marche ② — 2026-12-26) : `copy` est tiré du
  - `derived_files(rel: str) -> list` — Les fichiers dérivés d'un média présents sur le disque (relatifs à MEDIA_ROOT) : sa copie de
  - `move_derived(old: str, new: str, *, folder: bool=False) -> int` — Le média (ou le dossier) `old` est devenu `new` : ce qui en est tiré le SUIT, fichiers et liens de
  - `drop_playback_copy(rel: str) -> bool` — Retire les fichiers DÉRIVÉS d'un média — sa copie de lecture et, depuis le 2026-10-21, ses
  - `original_of_copy(copy_rel: str) -> str` — L'original (chemin relatif) d'un fichier dérivé — l'inverse de `derived_rel`, pour chacun
  - `sweep_orphan_playback_copies(dry_run: bool=False) -> dict` — Retire les fichiers dérivés (copies de lecture, pics fins) dont l'original n'existe plus, ou
  - `schedule_playback_copy(rel: str) -> bool` — Met en file la copie de lecture d'un média vidéo ou audio, UNE fois par version du fichier
  - `playback_state(rel: str)` — Ce qu'une page doit DIRE de la lecture d'un média qu'elle montre (2026-11-16, Fabien : « on
  - `backfill_playback_copies(dry_run: bool=False, audio_only: bool=False) -> dict` — Le RATTRAPAGE : les médias que des cards portaient AVANT le récepteur (aucun import ne
  - `schedule_wave_on_arrival(rel: str) -> bool` — Met en file les pics fins d'un AUDIO trop lourd pour le navigateur, dès qu'une card le porte
  - `register_playback_copy_receivers()` — Branche le récepteur sur tout modèle à champ fichier (le recensement COMMUN,

### Coupe d'une entrée (le média tel que la card l'emploie)

Ce qu'une card MASQUE d'un média sur la zone temporelle de son aperçu sort de son entrée. L'APERÇU le saute : la coupe est posée sur l'axe (`wama-axis.js`, `setCut` — une lecture qui ARRIVE dans une plage masquée passe de l'autre côté ; posée dedans, elle joue cette plage-là : on écoute ce qu'on a masqué en s'y plaçant). Le TRAITEMENT la reçoit là où un process le DÉCLARE (`ProcessSpec.cut_inputs` : des ports) : sa glu lit les plages GARDÉES du port par `ctx.kept_ranges(port)` (`task_skeleton`, `card_kept` ici) et les passe à son moteur, qui les taille dans SA commande (`cut_graph` : une entrée ffmpeg par plage, `trim` + `concat`, image et son ensemble, ses filtres à la suite dans le même graphe) — la coupe reste virtuelle, un seul encodage, l'avancement suivi sur la durée gardée. La coupe entre dans la photo du process (`process_pipeline.CUT_KEY` : la changer le périme), et la page dit si elle est reçue (`receives_cut`) ou seulement sautée par l'aperçu. Le fichier source n'est jamais modifié. Premier process : la conversion du Converter (elle exporte le média réagencé). ✅ 2026-12-01 : un moteur qui lit image par image prend les images gardées (`kept_frames`, à leur rang dans la source : la détection de l'anonymizer, YOLO compris) et le rendu commun n'écrit qu'elles (`video_render.render_video(kept=)` : le floutage, l'agrandissement vidéo) ; un moteur qui lit un tableau de son décode les plages bout à bout (`audio_decode.decode_kept`, l'amélioration audio) ; `kept_time` / `source_time` passent un temps d'un axe à l'autre, `source_ranges` / `kept_spans` un intervalle (les tours des locuteurs, la couverture de la parole). Même jour : la transcription (chaque plage comme un morceau, ses sondes sur l'axe gardé — `audio_decode.kept_window_decoder`), la description (ses deux extractions ffmpeg) et l'avatar (le son gardé écrit une fois pour un moteur qui ne lit qu'un fichier, `audio_decode.write_kept` ; la fréquence et les canaux d'origine, ou le refus, une seule fois pour tous les moteurs : `native_audio`). ✅ 2026-12-14, la coupe ORDONNÉE : une piste réordonnée donne l'ordre du montage (`catalog/marks.cut_order`, `ordered_kept` y range ce qui est gardé) — l'axe enchaîne les morceaux dans cet ordre (`setCut(hidden, montage)`) et le transport dit le temps du montage (`editedTime`, bascule « fichier entier ») ; `cut_graph` concatène dans l'ordre reçu, le rendu image par image remet ses morceaux dans l'ordre (`video_render._in_montage_order`). ✅ même jour, la MÉMOIRE VIVE de `cut_graph` : une entrée par plage au lieu d'un flux taillé N fois (1080p, deux plages : 0,5 Go au lieu de 4,2 sur 60 s et de 13 sur 180 s — la mémoire suit le nombre de plages, ~20 Mo chacune, plus la durée ; même sortie, mesurée — ROUTE ⑳) ; la règle d'ouverture d'une plage vit une fois (`range_input`), la fenêtre d'`audio_decode.decode_window` l'emprunte. ✅ 2026-12-24 : sous `kept_frames`, la LECTURE commune `read_frames(capture, pick)` (seules les images choisies sont converties), que prend aussi une passe qui choisit ses images autrement — la passe SAM3 du cam_analyzer : fenêtres d'intersection, puis zones de reprise par ligne. ⏳ la ligne de temps en temps du montage ; le double encodage du rendu réordonné ; une borne du nombre de plages ; la visionneuse

- **Domicile** : `wama/common/utils/media_cut.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : LA COUPE D'UNE ENTRÉE — ce qu'un traitement garde d'un média que la card a coupé.
- **API publique** (11) :
  - `class CutRefused(ValueError)` — Une coupe qui ne peut pas se recevoir — sa raison se DIT sur la card (le squelette en fait
  - `range_input(source: str, low: float, high: Optional[float]=None, threads: Optional[int]=None) -> tuple` — L'ENTRÉE ffmpeg qui lit `[low, high]` de `source` (secondes ; `high` None : jusqu'à la fin)
  - `cut_graph(source: str, kept: Iterable[Iterable[float]], *, video: bool, audio: bool, video_filters: Sequence[str]=(), audio_filters: Sequence[str]=()) -> List[…` — Les arguments ffmpeg — ENTRÉES comprises — qui gardent les plages `kept` (`[[début, fin],
  - `kept_shifts(kept: Iterable[Iterable[float]]) -> List[tuple]` — Chaque plage gardée avec son DÉCALAGE : `(début, fin, décalage)`, où `décalage` est ce qu'il
  - `kept_time(t: float, kept: Iterable[Iterable[float]]) -> Optional[float]` — Le temps `t` de la SOURCE placé sur l'axe de ce qui est gardé ; None quand `t` tombe dans
  - `source_time(t: float, kept: Iterable[Iterable[float]]) -> float` — Le temps `t` de l'axe de ce qui est gardé ramené sur l'axe de la SOURCE — pure. Le geste
  - `source_ranges(kept: Iterable[Iterable[float]], start: float, end: Optional[float]=None) -> List[List[float]]` — Les plages de la SOURCE que couvre `[start, end]` de l'axe de ce qui est gardé (`end`
  - `kept_spans(spans: Iterable[Iterable[float]], kept: Iterable[Iterable[float]]) -> List[List[float]]` — Des intervalles de la SOURCE (`[(début, fin)]`, les segments d'un résultat daté) placés sur
  - `kept_frames(capture, kept=None, step: int=1)` — Les images qu'un moteur ANALYSE d'une vidéo ouverte (`cv2.VideoCapture`) : `(rang, image)`,
  - `read_frames(capture, pick)` — La LECTURE commune d'une vidéo ouverte (`cv2.VideoCapture`) dont un moteur n'analyse que
  - `card_kept(card, port: str, rank: int=0) -> dict` — Ce que la card GARDE de l'entrée du port `port` : `{'kept', 'duration', 'kept_duration'}` —

### Des lignes datées en sous-titres : SRT, WebVTT

UNE écriture des sous-titres (2026-12-04, décision de Fabien) : `render_subtitles` pour le Transcriber (téléchargement, fichier rangé, références des corpus) ET pour les paroles horodatées d'une étape (`ProcessSpec.result_format='timed_words'`, aucun nom d'app), que le ⬇ d'une card, d'un lot, le dossier connecté et l'assistant offrent en SRT et VTT (`export_formats.file_formats`). `lyric_cues` y met les mots que l'utilisateur a corrigés, aux heures entendues, un refrain écrit une fois à chacun de ses passages ; le reste garde les mots de l'écoute

- **Domicile** : `wama/common/utils/subtitles.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : Des lignes DATÉES rendues en sous-titres, SRT ou WebVTT — une écriture pour tout WAMA (2026-12-04, décision de Fabien : « est-ce qu'il y aurait du sens à exporter les paroles en srt pour sous-titrer un clip musical », puis « ok » pour un seul rendu commun, que le Transcriber prend aussi).
- **API publique** (4) :
  - `render_subtitles(cues, fmt: str) -> str` — Le fichier `fmt` (`SUBTITLE_FORMATS`) des répliques `cues`, numérotées dans leur ordre. Le
  - `word_lines(words, gap: float=1.2, longest: int=14) -> list` — Des MOTS HORODATÉS (`[{word, start, end}]`) en lignes lisibles — des listes de mots : une ligne
  - `lyric_cues(words, text: str='') -> list` — Les répliques des mots ENTENDUS `words`. `text` — le contenu que l'utilisateur a relu (le champ
  - `render_timed_words(path, fmt: str, text: str='')` — `(extension, octets)` d'un fichier de mots horodatés au format `fmt` (`TIMED_WORDS_FORMATS`), ou

### Données d'annuaire choisies par la personne, rôle demandé

Ce que l'annuaire propose d'ajouter à un profil (unité — la principale, la seule appartenance que WAMA lise —, établissement, qualité : `DIRECTORY_DATA`) se choisit AVEC la personne : le minimum à la création du compte, puis une pastille par donnée au panneau d'accueil de la première connexion et sur le profil. `writable` est la règle que la connexion applique (ajoutée = rafraîchie, retirée = effacée et ne revient pas, sans choix = rien de neuf) ; une valeur vient toujours de l'annuaire, jamais du navigateur. Un rôle métier se DEMANDE (`role_requests`, ligne `AccessGrant` de famille `role`, page et réponse communes aux demandes d'accès) ; le droit reste le groupe `role:<clé>`. Outils : `get_my_directory_data`, `set_my_directory_data`, `request_role`, `list_role_requests`, `decide_pending`

- **Domicile** : `wama/accounts/directory_consent.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Les données d'annuaire d'un profil sont ajoutées AVEC la personne (2026-11-25, décision de Fabien — `PROFILES_PERMISSIONS.md §1.12`).
- **API publique** (10) :
  - `applies(user) -> bool` — Ce compte reçoit-il des données de l'annuaire ? Un compte d'annuaire
  - `pending(user) -> bool` — La personne doit-elle encore voir le panneau d'accueil ? Elle n'a jamais choisi.
  - `choice(profile, key: str) -> str` — Le choix de la personne pour la donnée `key`.
  - `writable(profile, org: dict) -> dict` — Ce que l'annuaire vient de rendre (`org`, clés de `ldap._parse_org`) et que le profil a le
  - `offer(user) -> dict` — Ce que l'annuaire porte AUJOURD'HUI pour ce compte (champs de profil), ou {} — annuaire
  - `state(user, proposed: dict=None) -> list` — Une ligne par donnée, pour le panneau d'accueil, le profil et l'assistant :
  - `decide(user, accept=(), decline=()) -> list` — Enregistre le choix de la personne : les données `accept` sont ajoutées (leur valeur LUE de
  - `refresh(user, *, apply: bool=True, conn=None) -> dict` — Met le profil d'un compte d'annuaire À JOUR de ce que l'annuaire porte aujourd'hui, sans
  - `refresh_all(*, apply: bool=True) -> dict` — `refresh` pour chaque compte d'annuaire de la base, sur UNE liaison. Rend
  - `acknowledge(user) -> None` — La personne a VU le panneau et ne change rien (« Garder ainsi ») : on ne le lui remontre

### Durées lisibles

UNE écriture d'une durée, deux jumelles qui rendent le même texte : l'HORLOGE « 1:35 », « 1:02:30 » (une durée de média, une position ; dixième ou milliseconde en option), les UNITÉS « 1 min 05 s » (un temps de traitement, une attente) et l'horodatage SRT (arrondi à la milliseconde, la forme qui a produit les références de la médiathèque). La valeur est TRONQUÉE, comme le lecteur. Né le 2026-11-19 (demande de Fabien) : une dizaine de réécritures (la plupart sans les heures), deux jumelles qui n'arrondissaient pas pareil, une seconde famille sans brique — toutes portées ; `MediaDurationMixin` donne `duration_display` à un élément qui porte `duration`. Garde : `tests_display_format` (jumelles côte à côte, SRT à l'octet, aucune durée écrite à la main)

- **Domicile** : `wama/common/utils/durations.py` · **doc** : [docs/construction/ui/INSPECTOR_DETAIL_FIELDS.md](../construction/ui/INSPECTOR_DETAIL_FIELDS.md)
- **Module** : Les DURÉES LISIBLES de WAMA — une écriture côté serveur (2026-11-19, demande de Fabien : « une petite fonction au commun pour aligner les durées en heures, minutes et secondes […] il faudrait qu'elle soit utilisée partout où il y a des durées » ; recensement : `INSPECTOR_DETAIL_FIELDS`, bloc du 2026-11-19 — une dizaine de réécritures, deux jumelles qui n'arrondissaient pas pareil).
- **API publique** (4) :
  - `format_clock(seconds, precision: int=0) -> str` — ``95.4 -> '1:35'``, ``3750 -> '1:02:30'``, ``(83.45, 1) -> '1:23.4'`` — une POSITION ou une
  - `format_duration(seconds) -> str` — La DURÉE d'un média en horloge (``95.4 -> '1:35'``) — '' quand elle est inconnue ou nulle.
  - `format_elapsed(seconds) -> str` — Un temps de traitement, une attente, en UNITÉS : « 45 s », « 1 min 05 s », « 2 min »,
  - `srt_timestamp(seconds) -> str` — ``95.4 -> '00:01:35,400'`` — l'horodatage d'un fichier SRT, ARRONDI à la milliseconde (la forme

### Décodage audio robuste

Décode l'audio là où torchcodec/torchaudio sont cassés (WSL) : soundfile + repli ffmpeg. `decode_audio` laisse un WAV à sa fréquence NATIVE ; un modèle de parole passe par `decode_audio_at` (fréquence GARANTIE, `resample`) — 2026-10-01, cinq consommateurs. Annexe torchaudio_compat = l'autre forme du même problème : shims soundfile posés DANS torchaudio pour les libs tierces qui l'appellent en interne (Coqui, DeepFilterNet). Un son de plusieurs canaux traverse un modèle MONO canal par canal, de fichier à fichier (`per_channel`, `split_channels` / `merge_channels`, 2026-12-14 : la restauration audio et SAM Audio rendaient un son stéréo en mono — `audio_enhancement_base.restore_audio`, `sam_audio_backend`). La recomposition rend aussi la fréquence et la quantification de la source (`merge_channels(rate=, codec=)`, `pcm_codec_for` ; soxr, dither triangulaire — même jour). Le pendant pour le TEMPS : un modèle qui ne traite qu'une durée bornée d'un bloc la DÉCLARE (`AudioEnhancementBackend.WINDOW_SECONDS`) et la porte le lui donne par fenêtres recouvrantes et ÉGALES, recomposées en fondu enchaîné (`per_window`, `audio_enhancement_base.windowed`, 2026-12-16 : MossFormer2_SE_48K saturait la carte sur 90 s ; DeepFilterNet y a porté son propre fenêtrage le même jour)

- **Domicile** : `wama/common/utils/audio_decode.py`
- **Module** : Décodage audio robuste pour WAMA (WSL où torchcodec/torchaudio est cassé).
- **API publique** (18) :
  - `decode_audio(path, target_sr: int=16000, mono: bool=True)` — Décode un fichier audio en (ndarray float32, sample_rate), robuste aux formats
  - `decode_stereo(path, target_sr: int=44100)` — `((2, time) float32, target_sr)` — un mélange qu'on RECOMPOSE garde ses deux canaux
  - `resample(samples, rate: int, target_sr: int)` — Échantillons mono → float32 à `target_sr` (polyphase, scipy) ; inchangés s'ils y sont.
  - `decode_audio_at(path, target_sr: int=16000)` — (mono float32 à `target_sr` GARANTI, `target_sr`) — ce qu'attend un modèle de parole.
  - `transcode_to_wav(path, out_path, target_sr: int=16000)` — Réécrit un média en WAV PCM 16 bits mono à `target_sr`, via ffmpeg — rend `out_path`.
  - `probe_duration_seconds(path)` — Durée d'un média en secondes via ffprobe — SANS décoder (coût négligeable).
  - `decode_window(path, target_sr: int=16000, start_s: float=0.0, duration_s=None, mono: bool=True)` — Décode UNE FENÊTRE [start_s, start_s+duration_s] d'un média en (ndarray float32, sr),
  - `decode_kept(path, target_sr: int, kept, channels: int=1)` — Ce que la card GARDE d'un média (`kept` : `[[début, fin], …]`, secondes de la source — la
  - `decode_used(path, target_sr: int, kept=None, *, mono: bool=True)` — Le son qu'une card EMPLOIE d'un fichier, `(signal float32, fréquence)` — la lecture d'un
  - `native_audio(path) -> tuple` — `(fréquence, canaux)` d'origine du son de `path` — ce qu'un moteur décode sous une coupe pour
  - `write_kept(path, kept, dest, rate: int=None, channels: int=None, timeout: float=None, codec: str='pcm_s16le') -> str` — Le son de `path` écrit en WAV à `dest` — ce que la card en GARDE (`kept`, sa coupe), bout à
  - `split_channels(path, folder) -> list` — Chaque canal du son de `path` écrit à part, en WAV mono, à la fréquence d'origine et en
  - `per_channel(path, folder, run, progress_callback=None) -> list` — Les canaux de `path` passés UN À UN à `run(canal, index, rappel)` — `canal` : le chemin du
  - `per_window(path, dest, folder, window_s: float, run, progress_callback=None, overlap_s: float=WINDOW_OVERLAP_SECONDS) -> str` — Le son MONO de `path` passé à `run(fenêtre, sortie, rappel)` par FENÊTRES de `window_s`
  - `pcm_codec_for(info: dict) -> str` — Le codec PCM d'un WAV qui garde la QUANTIFICATION du son sondé `info` (`probe_audio`) —
  - `merge_channels(paths, dest, *, rate: int=0, codec: str='') -> str` — Les sons MONO de `paths` (un par canal, dans l'ordre, même fréquence) recomposés en UN son
  - `kept_window_decoder(kept)` — Un `decode(path, sr, start, duration)` — la forme de `decode_window`, que les sondes de
  - `decode_for_pyannote(path, target_sr: int=16000)` — Décode en dict `{'waveform': (channels, time) torch.Tensor, 'sample_rate': int}`

### Dégradation contrôlée d'un enregistrement de parole

Profils DÉCLARÉS (bruit rose à un rapport signal/bruit donné, champ lointain : réverbération, atténuation) appliqués de façon déterministe à un corpus propre, pour évaluer les prétraitements sur une qualité CONNUE — à confronter à un corpus réel de qualité moyenne avant d'en faire un test d'évaluation

- **Domicile** : `wama/common/utils/audio_degradation.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : DÉGRADATION CONTRÔLÉE d'un enregistrement de parole — pour évaluer les prétraitements sur des audios de qualité MOYENNE dont on connaît exactement la dégradation (demande de Fabien, 2026-09-30, `WAMA_QUALITE §9bis`).
- **API publique** (5) :
  - `active_power(wave, sr: int, gate_db: float=8.0) -> float` — Puissance moyenne des trames de 20 ms au-dessus du plancher (15ᵉ centile + `gate_db`) —
  - `pink_noise(length: int, rng) -> np.ndarray` — Bruit rose (densité en 1/f) de puissance unitaire, par mise en forme spectrale.
  - `add_noise(wave, sr: int, snr_db: float, rng) -> np.ndarray` — Ajoute un bruit rose tel que parole active / bruit = `snr_db`.
  - `reverberate(wave, sr: int, rt60_s: float, rng) -> np.ndarray` — Réverbération synthétique : réponse impulsionnelle = trajet direct + queue de bruit à
  - `degrade(wave, sr: int, profile: str) -> np.ndarray` — Applique le profil déclaré `profile` : réverbération, puis bruit, puis atténuation ;

### Garde-fou des médias (processus)

Posé par `CommonConfig.ready()` dans TOUT processus Django (gunicorn, Celery, commandes, scripts `django.setup()`, tests) : `shutil.rmtree` refuse, par `PermissionError` que `ignore_errors` n'avale pas, d'effacer la racine des médias lue au démarrage, `users/`, `media_library/` ou un dossier qui les contient. Né de la perte TOTALE du 2026-10-27 (un `setUp` qui effaçait `settings.MEDIA_ROOT`, lancé hors du lanceur de tests). Et la CAUSE : un test de Django refuse de démarrer hors de `manage.py test` — sur les vrais médias, la vraie base, ou dans un processus dont le cache et le broker Celery sont les vrais (`runtime_side`). Les pendants AST, dans les tests d'hygiène, interdisent de passer `MEDIA_ROOT` à un `rmtree`, d'importer `rmtree` par son nom et de jouer une suite hors de `manage.py test`

- **Domicile** : `wama/common/utils/media_guard.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §10](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Garde-fou PROCESSUS : aucun `shutil.rmtree` ne peut effacer `media/` en bloc.
- **API publique** (3) :
  - `refusal(path, roots=None) -> str` — La raison de refuser d'effacer `path` en bloc, ou '' s'il peut l'être.
  - `test_refusal(test, media_root, database: str, test_process: bool=True) -> str` — La raison de refuser de JOUER `test` maintenant, ou '' : un test de Django (`SimpleTestCase`)
  - `install(media_root, database: str='') -> bool` — Protège `media_root` (et la base `database`) dans ce processus. Idempotent ; rend True si

### Grille des temps d'un audio

L'instant de chaque temps joué d'un audio, sa première et sa dernière attaque, en cache par fichier et date — la grille sur laquelle la notation d'un MIDI place ses notes (né le 2026-10-16 : #754 écrit à 88, joué à 89,1). Leur RANG et leur tempo (`beat_ranks`, `beat_period`, 2026-11-15 : de proche en proche et ajusté — la médiane d'une grille arrondie à la trame donnait 89 pour 90,1 ; `robust_tempo` de MuScriptor les lit aussi). Ne connaît aucune partition ; la chroma qui servait à DEVINER le calage (`WamaScore.align`) est retirée avec lui

- **Domicile** : `wama/common/utils/audio_rhythm.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : La grille des TEMPS d'un audio — où tombe chaque temps joué, et quelles hauteurs y sonnent.
- **API publique** (5) :
  - `beat_grid(path: str, kept=None)` — `{beats, chroma, duration}` de l'audio `path` (voir l'en-tête) ; None s'il est illisible.
  - `compute_beat_grid(path: str, kept=None) -> dict`
  - `beat_ranks(beat_times)` — `(rangs, instants)` des temps joués : le RANG de chaque temps compté de proche en proche —
  - `beat_period(beat_times) -> float` — L'intervalle (s) entre deux temps : la pente de la droite ajustée sur leurs RANGS
  - `attacks(samples, rate: int)` — `(première, dernière)` attaque (s) de ce qui SONNE dans `samples` — les débuts de notes

### Historique d'une card (ses gestes, défaire / rétablir)

`card.version.historique` (`WAMA_COLLABORATION §7.0bis`, décisions de Fabien du 2026-12-08/09) : UNE liste de gestes par card et par version (table `CardGesture`), dans l'ordre du temps, quel que soit le lieu du geste (aperçu, page d'édition, Direct, assistant) — chaque geste garde sa CIBLE (une piste) et son LIEU. Défaire ne retire rien (le geste passe à `undone`, rétablir le refait) ; seul un geste NEUF sur la même cible efface ce qu'on y avait défait. Défaire / rétablir sur toute la card (Ctrl+Z / Ctrl+Y) ou sur UNE piste (son dernier geste : les pistes sont indépendantes), par un, par N ou tous ; le geste d'un autre compte (collaboration) se confirme. L'état EFFECTIF reste où ses lecteurs le lisent, reconstruit depuis la base de la cible et ses gestes faits : pistes de réglage (`setting_tracks.rebuild`) et pistes des fichiers d'entrée (`media_marks.rebuild_card_track` ; les gestes rangés hors historique y entrent, `_adopt`). Suit la duplication, part avec la card et le balayage des orphelins. Route `common:api_card_history`, outils `get_item_history` / `undo_item_gestures`. Ce ne sont PAS les versions (`item_revisions`). L'historique GLISSE, il ne bloque jamais (Fabien, 2026-12-09) : au-delà de `LIMIT` (1000) gestes faits sur une cible, les plus anciens se FIGENT (`frozen` : appliqués, listés, plus défaits — `freeze_oldest`) ; une piste de réglage les fond dans sa base (`drop_oldest`). À l'écran : ↶ ↷ ⋯ au bout de chaque ligne de la zone de temps, « Tout défaire / Tout rétablir » sur la card (icônes déclarées une fois, `wama-timeline.js` `HISTORY_ICONS`). Les PAGES D'ÉDITION y rangent chaque enregistrement (2026-12-10, cible `edit:<champ>`, sa DIFFÉRENCE — `text_patch` —, écrit et défait par la même écriture, `surface_views.write_edited`) ; leur pile ne garde que le non-enregistré, puis Ctrl+Z passe à la card (`WamaHistory` `beyond`). UNE LISTE PAR VERSION (2026-12-12) : garder une version en copie l'historique de ce qu'elle garde (`keep` — pistes de réglage et champs édités, `carried`), la reprendre le rend (`take`, sur la base gardée de chaque piste), la supprimer l'efface (`forget`). La RELANCE prévient (2026-12-12) : la page demande ce qu'elle régénère (`regenerated` — les sorties des process que le lanceur jouera, `steps_to_run`, et celles qu'un process relancé seul périme en aval) et un oui FIGE ces gestes (`settle`) avant de relancer (`queue-actions.js`) ; une relance passée sans la question laisse l'historique GLISSER : le pas suivant fige les gestes d'un champ réécrit depuis (`_settle_rewritten`). ⏳ l'interrupteur des versions, la migration des enregistrements « Versions » (étape 5), les champs de donnée qu'un process réécrit (non déclarés)

- **Domicile** : `wama/common/services/card_history.py` · **doc** : [docs/construction/exploitation/WAMA_COLLABORATION.md](../construction/exploitation/WAMA_COLLABORATION.md)
- **Module** : L'HISTORIQUE d'une card — `card.version.historique` (`WAMA_COLLABORATION §7.0bis`, décisions de Fabien du 2026-12-08/09). UNE liste par card et par version, dans l'ordre du temps, quel que soit le lieu du geste : la table `CardGesture`.
- **API publique** (31) :
  - `edit_target(field: str) -> str`
  - `text_patch(before: str, after: str) -> dict` — La DIFFÉRENCE entre deux textes, réversible : la seule plage qui change (préfixe et suffixe
  - `patch_text(text: str, patch: dict, *, undo: bool) -> str` — `text` défait (`undo`) ou refait par la différence `patch` — `None` quand `text` n'est pas
  - `page_place(asked, default: str='preview') -> str` — Le lieu d'un geste reçu d'une page : celui qu'elle dit, s'il est l'un des siens ; `default`
  - `ready() -> bool` — La table de l'historique (`common/0066`) est-elle en base ? Seul un OUI se retient : un
  - `class NeedsConfirm(Exception)` — Le geste à défaire (ou à rétablir) est celui d'un AUTRE compte : à confirmer
  - `record(card, target: str, gesture: dict, *, user=None, place: str='', version: int=0)` — Range un geste FAIT sur la cible `target` — ce qu'on y avait défait ne se rétablit plus (les
  - `done(card, target: str, version: int=0) -> list` — Les gestes FAITS de la cible, figés compris, dans l'ordre : ce que sa reconstruction rejoue.
  - `prune(card, target: str, keep, version: int=0) -> int` — Retire de l'historique les gestes de la cible que `keep(geste)` ne garde pas — ceux d'une
  - `freeze_oldest(card, target: str, limit: int=None, version: int=0) -> int` — Au-delà de `limit` (`LIMIT`) gestes faits sur la cible, les plus anciens se FIGENT : ils restent
  - `drop_oldest(card, target: str, limit: int=None, version: int=0) -> list` — Au-delà de `limit` (`LIMIT`) gestes faits sur la cible, retire de l'historique les plus
  - `counts(card, version: int=0) -> dict` — `{cible: {'undo': n, 'redo': m}}` — combien de gestes chaque cible peut défaire et rétablir.
  - `step(card, *, redo: bool=False, target: str=None, count: int=1, every: bool=False, user=None, confirm: bool=False, version: int=0, beyond: int=None) -> dict` — DÉFAIRE (ou, `redo`, RÉTABLIR) — sur toute la card, ou sur la seule cible `target` : `count`
  - `go_to(card, seq: int, *, user=None, confirm: bool=False, version: int=0) -> dict` — Le CLIC SUR UNE LIGNE de la liste — le fonctionnement habituel des historiques des logiciels
  - `gesture_name(gesture: dict) -> str` — Le nom du geste rangé (`add`, `mask`, `write`…) : celui d'une marque est dans son `edit`.
  - `target_labels(card) -> dict` — Ce qu'une ligne de l'historique dit de sa CIBLE, `{cible: libellé}` — le nom que la piste porte
  - `entries(card, version: int=0, limit: int=PAGE, offset: int=0) -> dict` — L'historique de la card tel qu'un écran le liste — du plus récent au plus ancien : pour chaque
  - `totals(card, version: int=0) -> dict` — `{'total', 'undo', 'redo'}` de l'historique de la card : combien de gestes, combien se défont
  - `copy(source, target_card) -> int` — La copie d'une card (`duplicate_instance`) porte le même historique que sa source — on défait
  - `forget(card, prefix: str='', version: int=None) -> int` — La card disparaît : son historique aussi, celui de ses versions compris — ou, avec `prefix`,
  - `carried(target: str) -> bool` — La cible est-elle de celles qu'une VERSION emporte et rend : une piste de réglage, un champ
  - `keep(card, number: int, settings=None) -> int` — La version `number` de la card EMPORTE l'historique de ce qu'elle garde (`carried`) : une copie,
  - `held(card, number: int) -> list` — Les gestes que la version `number` emporte, lus MAINTENANT — ce que `take` rendra, quand la
  - `take(card, number: int, rows: list=None) -> int` — La card REPREND la version `number` : l'historique de ce que la version rend devient le sien —
  - `regenerated(card, process: str='', keep_upstreams: bool=False) -> dict` — Les cibles de l'historique de la card qu'une relance RÉGÉNÈRE : le champ écrit par une page
  - `settle(card, targets, *, user=None, confirm: bool=True, version: int=0) -> int` — La REMISE À ZÉRO ciblée, avant une relance qui réécrit ces cibles : leurs gestes faits se
  - `freeze(card, version: int=0) -> int` — La card REPART À NEUF (2026-12-14, la card extraite de segments, `media_marks.
  - `gestures_by_version(card) -> dict` — `{numéro de version: nombre de gestes}` des versions gardées de la card — ce que le volet
  - `adopt_existing(gestures, setting_tracks_model, users) -> int` — Les historiques propres des pistes de réglage (`SettingTrack.history`, `{base, done, undone}`)
  - `adopt_saved_states(gestures, revisions, apps, media_root: str) -> dict` — Les ENREGISTREMENTS de l'ancienne fenêtre « Versions » des pages d'édition (les révisions « corrigé à
  - `give_back(gestures, setting_tracks_model) -> None` — Le chemin inverse de `adopt_existing` : chaque piste de réglage reprend ses gestes.

### Identité de session du visiteur sans compte

Sur une app déclarée `public` (le converter, app d'essai), un visiteur non connecté agit sous un COMPTE TECHNIQUE propre à sa session (`wama_visitor_<jeton>`, tier `anonymous`, aucun rôle), créé à son premier geste par l'intergiciel d'accès et purgé avec ses éléments ET ses fichiers après sa durée de vie. Une identité, pas une étiquette : toute la logique de propriété existante (file, `users/<id>/`, portée) vaut pour lui sans retoucher une vue d'app. Bornes dans `settings` (taille, nombre d'éléments, identités neuves par adresse) ; routes qui font lire au serveur une adresse ou un chemin fermées ; aucun post-traitement GPU. Sur toute autre app, le visiteur VOIT et ne fait rien (403 de la même garde). `is_guest_account` = le prédicat unique « compte de visiteur » (partagé ou de session)

- **Domicile** : `wama/accounts/visitors.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Le VISITEUR sans compte, sur une app PUBLIQUE : une identité éphémère PAR SESSION.
- **API publique** (9) :
  - `max_upload_bytes() -> int`
  - `max_items() -> int`
  - `ttl() -> timedelta`
  - `new_identities_per_hour() -> int`
  - `is_visitor(user) -> bool` — Ce compte est-il l'identité éphémère d'un visiteur (pas le compte `anonymous` partagé) ?
  - `current(request)` — L'identité de visiteur que porte la session de cette requête, ou None.
  - `create(request)` — Crée l'identité du visiteur et l'attache à sa session.
  - `attach(request, app_id: str)` — Pose l'identité du visiteur sur la requête d'une app PUBLIQUE. Rend un refus, ou None.
  - `purge_expired(now=None, dry_run: bool=False) -> dict` — Détruit les identités de visiteur sans geste depuis `ttl()` : éléments (cascade) ET

### Identité et monde déclarés d'une app

Chaque app DÉCLARE son monde (media | data | lab | transverse) et son identité : dans son entrée d'APP_CATALOG, ou — hors catalogue — depuis son `ready()` (`register_app_world` ; `register_surface`, qui porte aussi l'identité de sa page ; `register_pageless_tool`, pour un outil gardé sans page). DEUX lectures, et seulement elles : `app_world()` (le manifeste d'app, le monde d'une fonction, le menu, `/apps/`, le journal, le calendrier) et `app_identity()` — libellé, couleur, icône complète, page, description, monde — pour tout ce qui NOMME une app (calendrier, journal, « Mon RAG », scène et page des droits, menu « Envoyer vers », phrases des outils de l'assistant, nom d'une source de modèle — `model_manager.models.source_identity`). Rien ne déduit un monde d'un libellé de navigation, et rien ne lit une déclaration hors du registre (garde `AppIdentityTest`)

- **Domicile** : `wama/common/app_registry.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Common — Application Registry
- **API publique** (62) :
  - `register_category_extensions(category, extensions)` — Un MONDE déclare les extensions qu'il POSSÈDE pour une nature de `MEDIA_CATEGORIES`.
  - `media_extensions() -> dict` — Les extensions reconnues, PAR NATURE — `{nature: [ext…]}`, sans le point.
  - `category_of_path(path)` — Catégorie média ('image'|'video'|'audio'|'document'|'archive'|'dataset'|'3d'|'score') d'un chemin
  - `normalize_types(types)` — ['wav','image','srt'] → ['audio','image','document'] (catégories média + jetons de rôle,
  - `known_port_types()` — Vocabulaire ADMIS pour le type d'un port — natures média + jetons de rôle + types de DONNÉE.
  - `app_capabilities(app_id)` — Capacités déclarées d'une app = les drapeaux `conventions` d'APP_CATALOG, retournés à plat.
  - `app_supports_during_preview(app_id)` — True si l'app déclare la capacité de preview « pendant » : on OBSERVE le média de sortie
  - `studio_node_ports(app_id)` — Dérive les PORTS d'un nœud studio pour une app, métadonnée-driven :
  - `content_types(accept, app_id=None) -> list` — Les TYPES d'un port de CONTENU texte (`work_text`, 2026-11-26) : le type texte du Studio — il
  - `file_natures(port) -> list` — Les natures que le port prend en FICHIER : ses `types`, moins `prompt` — le type de sa
  - `typed_only(port) -> bool` — Le port ne se remplit que par une SAISIE : une consigne, ou un contenu texte que l'app ne
  - `file_ports_for(app_id, category) -> list` — Les ports FICHIER (travail, référence — jamais la consigne) de l'app qui acceptent la nature
  - `is_context_token(token) -> bool` — Le jeton est-il un CONTEXTE de card (`context`, `app_modes.INPUT_TYPES` : `context_document`,
  - `holds_several(port) -> bool` — Le port tient PLUSIEURS fichiers pour UN élément — un port `multi` qui n'est pas de travail
  - `app_model_capabilities(app_id) -> list` — Les capacités des modèles DE l'app — l'inventaire UNIQUE dont dérivent ses ports
  - `app_input_ports(app_id, domain=None)` — Ports d'entrée d'une app DÉRIVÉS DES CAPACITÉS DE SES MODÈLES — l'auto-adaptation.
  - `app_has_live_input(app_id) -> bool` — L'app capte-t-elle EN DIRECT (Speak) ? — le port `live` de la card d'entrée.
  - `app_instant_preview(app_id) -> bool` — L'app montre-t-elle son résultat PENDANT la frappe (le Translator « à la DeepL ») ?
  - `app_own_input_ports(app_id)` — Ports d'entrée que l'APP consomme elle-même — aucun modèle ne les déclare (2026-09-30).
  - `ports_for_domain(app_id, domain, ports)` — Les ports d'une card, restreints à un DOMAINE de l'app (2026-09-30, card v4 multi-domaine).
  - `app_ports_carried_elsewhere(app_id) -> dict` — Ports que la card d'ENTRÉE de l'app ne montre pas, parce qu'un AUTRE geste les porte —
  - `card_input_ports(app_id, domain=None) -> list` — Les ports que la card d'ENTRÉE de l'app montre — l'inventaire du Studio (`studio_node_ports`)
  - `output_for_domain(app_id, domain, output) -> dict` — La sortie d'un nœud, restreinte à un DOMAINE de l'app : les natures que son NOM dit
  - `node_ports(name)` — Les ports du NŒUD que nomme `name` (`app_modes.domain_names`) : une app — ses ports
  - `card_work_natures(app_id, domain) -> set` — Les natures que la card de ce DOMAINE prend en fichier de TRAVAIL — ses ports de travail qui
  - `is_content_token(token) -> bool` — Le jeton est-il un CONTENU texte — un texte que l'app TRAITE (`kind: 'text'`, rôle
  - `is_text_port(port) -> bool` — Le port porte un TEXTE — une consigne (groupe `prompt`) ou un contenu à traiter (jeton de
  - `principal_text_port(ports) -> str` — L'id du port TEXTE principal d'une card : la cellule de saisie, l'entrée « texte » d'un nœud
  - `entry_form(ports) -> dict` — La FORME D'ENTRÉE d'une card, DÉDUITE de l'obligation que chaque port porte (2026-10-19).
  - `principal_entry(ports) -> dict` — L'ENTRÉE PRINCIPALE d'un nœud du Studio, tirée de la forme d'entrée (`entry_form`) :
  - `app_result_ports(app_id)` — Entrées que l'APP consomme elle-même autour du résultat — jamais un modèle.
  - `world_label(world: str) -> str` — Libellé d'un monde ; le nom brut si le monde est inconnu (jamais une chaîne vide).
  - `register_app_world(app_id: str, world: str) -> None` — Déclare le monde d'une app hors catalogue. Refuse un monde hors vocabulaire, et refuse
  - `register_surface(app_id: str, *, world: str, label: str, url_name: str, icon: str, description: str='', color: str | None=None, nav_hide: bool=False, order: in…` — Déclare la PAGE d'une app hors catalogue : son monde et son identité (libellé, route,
  - `register_pageless_tool(app_id: str, *, world: str, label: str, icon: str, probe: str, description: str='', receives_designations: bool=False) -> None` — Déclare un outil gardé SANS PAGE : son monde et son identité. Idempotent, comme
  - `pageless_tools() -> list` — Les outils sans page déclarés (copies), par libellé.
  - `pageless_tool_for(app: str) -> dict | None` — L'outil sans page `app`, ou None — le pendant de `surface_for`.
  - `declared_identity(app: str) -> dict | None` — L'identité DÉCLARÉE d'une app hors catalogue (libellé, monde, description…) : sa surface,
  - `app_identity(app: str) -> dict` — L'IDENTITÉ d'une app, quelle que soit sa façon de se déclarer — `{'app', 'declared',
  - `register_account_page(key: str, *, section: str, label: str, icon: str, access: str, url_name: str='', surface: str='', tone: str='', color: str='', order: int…` — Déclare une page du COMPTE. Idempotent, comme `register_surface`.
  - `account_pages() -> list` — Les pages du compte déclarées (copies), dans l'ordre du menu : section, rang, libellé.
  - `account_page_of(url_name: str) -> dict | None` — La page du compte que sert la route `url_name` (`'common:licenses_catalog'`), ou None.
  - `surfaces(world: str | None=None) -> list` — Surfaces déclarées (copies), d'un monde ou de tous, dans l'ordre de leur section.
  - `has_app_page(app: str) -> bool` — La page de `app` est-elle une PAGE D'APP (`common/app_modern_base.html`, ses onglets) ? Toute
  - `surface_for(app: str) -> dict | None` — Surface d'une app déclarée hors `APP_CATALOG` — Lab, Studio, Médiathèque —, ou None. Le
  - `app_media_folders(app_id: str) -> tuple` — Dossiers qu'une app montre dans l'explorateur de fichiers : `((sous-dossier, libellé), …)`.
  - `derive_category(entry) -> str` — Catégorie DÉRIVÉE des types déclarés — la déclaration explicite prime, la dérivation
  - `get_app_groups() -> list` — Sections de TOUT ce qui se montre groupé — menu Applications, accueil, `/apps/` : UNE
  - `app_world(app_id: str) -> str | None` — Monde DÉCLARÉ d'une app — `media | data | lab | transverse`, le vocabulaire de
  - `accepts_file(app_name: str, filename: str) -> bool` — Le serveur prend-il ce fichier pour cette app ? — les extensions DÉCLARÉES
  - `declared_extensions(app_name: str) -> list` — Les extensions que l'app DÉCLARE (`input_extensions`), sans point et triées — la forme que
  - `extensions_by_nature(app_name: str) -> list` — Les extensions DÉCLARÉES d'une app rangées par NATURE (`category_of_path`), dans l'ordre de
  - `port_accept(app_name: str, types) -> str` — L'attribut `accept` d'un PORT d'entrée — ce que la tuile Importer propose.
  - `accept_for_types(declared, types) -> str` — Le cœur de `port_accept`, sur une liste d'extensions DONNÉE — pour le générateur, qui
  - `port_takes(app_name: str, types, filename: str) -> bool` — Le serveur prend-il ce fichier par ce PORT ? — la liste même que la card propose
  - `get_app_extensions_for_filemanager() -> dict` — Returns a dict suitable for FileManager JS APP_EXTENSIONS:
  - `world_color(world: str) -> str` — Couleur de RÉFÉRENCE d'un monde — celle d'une surface hors catalogue sans couleur
  - `measured_adoption(mechanism: str) -> dict` — Ce que la grille MESURÉE dit d'un mécanisme : les critères qui le vérifient
  - `combined_state(states) -> object` — Plusieurs états mesurés en un : True s'ils sont tous verts, 'partial' si une partie l'est,
  - `sandbox_conformity(report: dict) -> dict` — Mesure des jumelles bac à sable, chacune avec l'écart à SA source (`report['apps']`).
  - `measure_and_write_conformity() -> dict` — Mesure les 10 apps (conformity_checker.run_checks) et ÉCRIT le rapport JSON.
  - `get_conformity_summary() -> dict` — Returns per-app conformity score:

### Importer universel (WAMA Data)

REGISTRE de capacités de lecture — aucun format privilégié : ajouter un format = déposer un lecteur, jamais éditer le moteur. Porte aussi l'HORODATAGE par flux (dont le ré-horodatage par fréquence théorique, qui n'interpole rien et ne s'applique que sur demande). ⚠ La MÉCANIQUE SQLite (ouverture en lecture seule, décodage UTF-8→cp1252 du texte des bases MATLAB, valeurs triées, les trois niveaux d'agrégation) est un socle partagé — un lecteur de base concret n'écrit plus que `can_read`, `probe` et `read`, c'est-à-dire sa seule connaissance du schéma

- **Domicile** : `wama_data/sources/__init__.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §6.6, §9terdecies](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : Importer UNIVERSEL de WAMA Data — un registre de capacités de lecture, pas un lecteur.
- **API publique** (13) :
  - `class Timestamper` — Décide l'instant d'un échantillon. Une instance par FLUX, choisie à l'import.
  - `class TimestampTS(Timestamper)` — L'horodatage porté par la donnée. Repli sur l'heure d'émission s'il manque.
  - `class TimeOfIssueTS(Timestamper)` — L'heure d'émission du système d'acquisition, quoi qu'il arrive.
  - `class ResamplingTS(Timestamper)` — RÉ-HORODATAGE : `origine + idx / fréquence`.
  - `class StreamSpec` — Un flux tel qu'un lecteur le rend. Indépendant du format d'origine.
  - `class SourceInfo` — Ce qu'on sait d'une source AVANT de la lire — pour proposer un import sans l'exécuter.
  - `class SourceReader` — Capacité d'import d'un format. À sous-classer, puis à enregistrer via `register_reader`.
  - `register_reader(reader: SourceReader) -> SourceReader`
  - `reader_for(path) -> Optional[SourceReader]` — Le lecteur capable de lire ce chemin, ou None. Premier enregistré qui accepte.
  - `supported_extensions() -> List[str]`
  - `probe(path) -> SourceInfo` — Inventaire d'une source, quel que soit son format.
  - `load(path, streams=None, timestampers=None, name: str='') -> TemporalReferential` — Lit une source et rend un référentiel temporel prêt à interroger.
  - `reader_modules() -> List[str]` — Modules de lecture du paquet — **DÉCOUVERTS, jamais cités**.

### JSON en ligne dans un script

Le filtre de gabarit `script_json` pose un JSON en ligne dans un `<script>` avec l'échappement de `json_script` (`<`, `>`, `&`) — une donnée saisie par un utilisateur ne peut plus fermer le bloc (XSS stocké, audit du 2026-11-06). Un gabarit neuf préfère `json_script` ; le filtre `safe` n'entre plus dans un script (garde)

- **Domicile** : `wama/common/templatetags/wama_json.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Un JSON injecté DANS un `<script>` : `{{ params_json|script_json }}`.
- **API publique** (2) :
  - `script_json_text(value) -> str` — Le texte à poser dans un `<script>` : la chaîne JSON reçue, ou la valeur sérialisée.
  - `script_json(value)` — `{{ x_json|script_json }}` : un JSON qui ne peut pas fermer le `<script>` qui le porte.

### La lecture MIDI d'une partition : banques de sons, page et serveur

Jouer une partition sans générer d'audio (2026-11-08, demande de Fabien). Les BANQUES DE SONS se déclarent une fois (`sound_banks` : GeneralUser GS et MuseScore General, vendorisées par `tools/update_vendors.sh`, origines au registre des sources). Dans la page, `wama-midi-player.js` rend la partition MONTRÉE en WAV (SpessaSynth hors temps réel, la banque en ligne d'abord puis sa copie locale ; abcjs et sa banque en ligne, repli sur SpessaSynth) — des versions de plus au transport commun (`ctx.addSource`, rendues à la demande, d'où vient le son DIT). Côté serveur, `midi_render` joue le même MIDI avec la même banque par FluidSynth (programme système, vérifié par `tools/install_wama.sh`) : l'export « Audio WAV » de la partition. `abc_to_midi` (2026-11-10) écrit le MIDI d'une partition côté serveur : LES scripts de la page sous V8, donc le même MIDI

- **Domicile** : `wama/common/utils/sound_banks.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : Les BANQUES DE SONS de la lecture MIDI d'une partition (2026-11-08, décision de Fabien) — déclarées une fois, lues par la page (le lecteur `wama-midi-player.js`, SpessaSynth) et par le rendu serveur (FluidSynth, à venir). Veille et choix : `PROSPECTION_PIPELINE.md §Session du 2026-11-08`.
- **API publique** (4) :
  - `class SoundBank`
  - `bank(key: str) -> SoundBank | None`
  - `local_file(sound_bank: SoundBank) -> Path` — Le fichier vendorisé d'une banque (dans les sources statiques) — ce que lit un rendu serveur.
  - `page_banks() -> dict` — Ce que la page reçoit (configuration d'une surface) : les banques, chacune avec son adresse

### La page de partition : portées, aplomb, texte à rôles

Compte les PORTÉES d'une page — cinq lignes horizontales longues et régulièrement espacées, mesurées par la part d'encre de chaque rangée de pixels — sur une image ou les premières pages d'un PDF ; aucun modèle. Lue par la propriété d'entrée `has_staves` de la sonde (`media_probe.INPUT_PROPERTIES`), calculée seulement quand un réglage la demande (`Param.default_from`) : la case « Lire une partition » du Reader se coche d'après le fichier, l'utilisateur la change. Née le 2026-11-08 (demande de Fabien : « une détection automatique […] qui peut rester un choix de l'utilisateur »). Ne voit pas un manuscrit sans portée. Le 2026-11-08 (six photos de partitions de batterie) : une PHOTO se met d'aplomb (EXIF, angle des lignes longues `page_angle`, feuille découpée du bureau `paper_box` ; `level_page` sert aussi la lecture), et le TEXTE d'une page lu par un OCR à positions reçoit ses rôles par sa place et sa taille (`text_roles` : titre, compositeur, numéro de page, « x3 ») ; `text_quality` départage les deux sens d'une page. Le 2026-11-09 (« lire la légende de la page », Fabien) : `drum_key` lit la LÉGENDE d'une page de batterie — la portée qu'un mot « Key » / « Légende » annonce à sa gauche, chaque note nommée par l'étiquette sous elle (une seconde rangée nomme la famille), une place donnée à deux instruments laissée sans nom

- **Domicile** : `wama/common/utils/score_page.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : La PAGE porte-t-elle une partition ? — compter ses PORTÉES (2026-11-08).
- **API publique** (11) :
  - `count_staves(gray) -> int` — Le nombre de PORTÉES d'une page en niveaux de gris (tableau numpy 2-D, 0 = noir).
  - `page_angle(gray, span: float=MAX_TILT) -> float` — L'angle (degrés) qui met d'aplomb les lignes longues d'une page en gris : celui qui rend le
  - `paper_box(gray)` — La FEUILLE dans une photo en gris : la boîte `(x0, y0, x1, y1)` de la plus grande zone claire,
  - `level_gray(gray)` — La page en gris mise d'aplomb et recadrée sur sa feuille (`_level`).
  - `level_page(path: str, folder: str) -> str` — Le chemin de la page `path` (une IMAGE) mise d'aplomb et recadrée sur sa feuille, écrite en
  - `text_roles(page: dict) -> dict` — La page `page` (forme de `OCRBackend.read_lines` : `width`, `height`, `lines`) dont chaque
  - `page_identity(page: dict) -> dict` — `{'title', 'composer', 'page_number'}` d'une page aux rôles donnés (`text_roles`) — '' / None
  - `text_quality(page: dict) -> float` — Ce que vaut la lecture du texte d'une page : la somme, sur ses lignes, de la confiance par le
  - `half_turned(path: str, folder: str) -> str` — La page `path` tournée d'un demi-tour, écrite en PNG dans `folder`.
  - `drum_key(lines: list, staves: list)` — La LÉGENDE de batterie d'une page (demande de Fabien, 2026-11-09 : « lire la légende de la
  - `page_staves(path: str)` — Le plus grand nombre de portées sur une page de `path` (image, ou les `PDF_PAGES`

### Langue d'un contenu (écrit, parlé)

La langue d'un TEXTE (`langid`, balises de section retirées, verdict peu sûr = inconnue — les paroles du composer, 2026-10-05) et celle d'un AUDIO (Whisper sur plusieurs passages — la langue d'un fichier proposée, le transcriber). Deux faces, une question : en quelle langue est ce contenu ? — jamais une heuristique d'app (celle du describer, morte, est retirée le jour même). L'audio passe par le contrat `language-identification` (`LanguageIdentificationBackend`, Whisper tiny servi par `WhisperLanguageBackend`, obtenu à la porte commune — 2026-11-06 : la sonde le chargeait elle-même)

- **Domicile** : `wama/common/utils/text_language.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : La LANGUE d'un texte — pendant écrit de `spoken_language` (2026-10-05).
- **API publique** (1) :
  - `detect_text_language(text) -> str` — Code ISO 639-1 de la langue du texte (`fr`, `en`, `zh`…), ou '' si elle n'est pas sûre.

### Le texte À DIRE (préparation avant vocalisation)

`text_for_speech` (la chaîne, dans un ordre dont chaque place se justifie) et `make_audible` (la mise en forme visuelle traduite en respirations : puce de tête, point en fin de ligne non ponctuée, tiret d'incise → virgule, `/` → « ou »). ⚠ Le domaine était écrit DEUX FOIS, sous le MÊME NOM de fonction : la vue de vocalisation avait les emojis, le Markdown et les respirations, `synthesizer/utils/text_extractor.py` avait les URL et les e-mails — donc le synthesizer, dont le métier est de lire un document à voix haute, lisait les listes d'un trait. Unifié le 2026-09-26 (demande de Fabien) ; le nom du synthesizer DÉLÈGUE, ses six appelants sont intacts. Consommateurs : la vue `kokoro_tts` (donc toute surface qui vocalise — accueil, volet, canaux) et le synthesizer. Depuis le 2026-10-18 (défauts entendus, mesurés par aller-retour voix → transcription) : parenthèses dites en incises (`say_incises`), emphase courte en majuscules (`say_emphasis`), code en ligne dit, et `pause_segments` — où la voix respire, et combien : les réglages de pauses (déclarés une fois, `common/tts/constants.VOICE_PAUSE_SETTINGS`) de l'assistant et du synthesizer, posés pour TOUT moteur par leur contrat commun (`tts_base.TTSBackend.synthesize`). Le second nettoyage du navigateur est RETIRÉ. Depuis le 2026-10-27, le LEXIQUE de prononciation (`lexicon`) : le fichier système `common/tts/pronunciations.json` et les lignes d'un compte (registre `pronunciations`), qu'un moteur dit par l'orthographe (`respell_with_lexicon`, au contrat commun) ou par les phonèmes (`phonemes_with_lexicon`, Kokoro) — joint à la demande par `tts_via_service(user=)`, le service vocal n'ayant pas Django ; une entrée `exact_case` ne vaut que dans sa casse (les unités, « 8 Go », 2026-10-28)

- **Domicile** : `wama/common/utils/tts_text.py` · **doc** : [docs/construction/ia/WAMA_LLM.md §1bis](../construction/ia/WAMA_LLM.md)
- **Module** : Le texte À DIRE — brique commune de préparation d'un texte pour la synthèse vocale.
- **API publique** (10) :
  - `pronunciations(language: str) -> dict` — Le lexique SYSTÈME de `language` (code WAMA, `fr`), celui du fichier : {graphie : entrée}.
  - `system_lexicons() -> dict` — Tout le fichier : {langue : {graphie : entrée}} — le registre `pronunciations` le lit.
  - `lexicon(language: str, extra=None) -> dict` — Le lexique que dit la voix : le fichier, puis `extra` ({graphie : entrée}, les lignes que
  - `respell_with_lexicon(text: str, language: str, extra=None) -> str` — Le texte À DIRE, chaque terme qui a une ORTHOGRAPHE (`spelling`) remplacé par elle — pour
  - `phonemes_with_lexicon(text: str, language: str, phonemize, finish=None, extra=None) -> str` — Les phonèmes de `text`, ceux du LEXIQUE à la place de ce que dirait le phonémiseur.
  - `make_audible(text: str) -> str` — Traduit la MISE EN FORME VISUELLE en respirations audibles.
  - `say_incises(text: str) -> str` — Parenthèses et crochets dits comme des INCISES — entre deux virgules (voir
  - `say_emphasis(text: str) -> str` — Les mots courts d'EMPHASE en majuscules (`_SHORT_EMPHASIS_WORDS`) passent en minuscules ;
  - `pause_segments(text: str, sentence_pause: float=0.0, clause_pause: float=0.0) -> list` — Le texte À DIRE découpé là où la voix doit RESPIRER : `[(segment, pause en s), …]`.
  - `text_for_speech(text: str) -> str` — Prépare un texte pour la synthèse vocale : la TTS doit LIRE, pas décrire.

### Lecture HTTP d'une source déclarée

Le client d'une source du registre `external_sources` : adresse et proxy lus au registre, clé refusée dite en clair (401, 403), refus de débit (429) noté et appris, appel servi compté (`source_quota`), et pour un client `paced` le RALENTISSEUR — chaque appel attend le créneau que les plafonds déclarés lui laissent, réservé dans le cache partagé (`source_quota.wait_for_room`), au plus quelques secondes, sinon il est refusé en le disant au lieu d'être envoyé pour se faire refuser. Les moteurs de recherche et les bases de publications en héritent ; les connecteurs de la médiathèque, en `urllib`, pas encore

- **Domicile** : `wama/common/utils/source_client.py` · **doc** : [docs/construction/suivi/ROADMAP.md](../construction/suivi/ROADMAP.md)
- **Module** : Le client HTTP d'une source DÉCLARÉE au registre des sources externes.
- **API publique** (3) :
  - `declared_request(method: str, url: str, source: str, **kwargs)` — UNE requête vers une adresse que le compte ou l'instance a posée, au nom de la source `source` :
  - `class SourceUnavailable(RuntimeError)` — La source a répondu, mais pas avec ce qu'on lui demandait (clé refusée, quota atteint,
  - `class SourceClient` — Une source déclarée, interrogée en JSON (ou en texte) : son protocole, et rien d'autre.

### Limites d'un compte, choisies ou imposées

Durées de conservation, nombre de versions gardées, demain les quotas (2026-12-02, demande de Fabien) : une limite = une entrée de `LIMITS`, lue par la page « Seuils et limites » (gestion des utilisateurs), la carte du profil et l'assistant (`list_usage_limits`, `set_usage_limit`). L'administration impose une règle à tout le monde et la surcharge par rôle, entité, projet ou compte (la plus précise l'emporte, 0 lève celle du dessus ; `UsageLimit` ne garde que les exceptions) ; la personne peut choisir moins, jamais plus. Une règle plus stricte prévient et attend le préavis avant d'effacer : ce qui supprime lit `applied`, jamais `effective`. Une limite peut être un SEUIL (`Limit.threshold`, 2026-12-14 : à partir de quand WAMA agit de lui-même — les seuils du mode AUTO d'un lot, `batch_plan` ; le niveau minimal d'un modèle au tirage automatique, `development_models.rank_floor`) : au même niveau le plus bas l'emporte, 0 = sans seuil

- **Domicile** : `wama/accounts/limits.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md §3ter](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Les LIMITES d'un compte — durées de conservation, nombre de versions, demain les quotas — et les règles qu'un administrateur IMPOSE (décision de Fabien, 2026-12-02 : « fixer les durées de rétention, les quotas, les limites globalement ou par entité (y compris projet) ou par utilisateur […] si je fixe la règle globalement, pouvoir surcharger avec une règle par entité puis par utilisateur »). Domaine : `PROFILES_PERMISSIONS.md §3`.
- **API publique** (25) :
  - `class Limit` — Une limite : sa clé (le nom de son champ de profil), ce qu'elle borne, son unité.
  - `class LimitRefused(Exception)` — Une règle refusée, avec sa raison lisible.
  - `strictest(*values) -> int` — La plus stricte de ces valeurs (0 = sans limite).
  - `widest(values) -> int` — La plus large de ces valeurs (0 = sans limite).
  - `is_stricter(value, than) -> bool`
  - `class Rules(dict)` — `{(sujet, id): {clé: valeur}}` de toutes les règles, lues une fois par passe — avec ce qui dit
  - `load_rules() -> Rules`
  - `general_rule(key: str, rules=None) -> int` — La règle qui vaut pour tout le monde : celle posée ici, sinon le réglage d'instance.
  - `rule_for(user, key: str, rules=None, *, inherited: bool=False) -> int` — La règle IMPOSÉE à `user` : la plus spécifique qui le concerne, sinon la générale. Plusieurs
  - `own_choice(user, key: str) -> int` — Ce que la personne a choisi dans son profil ; 0 si cette limite ne se choisit pas (un réglage
  - `effective(user, key: str, rules=None) -> int` — La limite de `user` : la plus stricte de son choix et de la règle imposée (0 = aucune).
  - `applied(user, key: str, rules=None) -> int` — La limite qui EFFACE aujourd'hui : le choix de la personne, et la règle imposée SI son préavis
  - `starts(user, key: str)` — Quand la règle ANNONCÉE à `user` s'appliquera, ou None (déjà en vigueur, ou pas encore dite).
  - `raise_hint(user, key: str) -> str` — « , ou augmentez la limite dans votre profil » — dit seulement à qui elle n'est pas IMPOSÉE.
  - `by_user(key: str, reader=None, only=None) -> dict` — `{id du compte: valeur}` des comptes à limite FINIE, règles lues une fois. `reader` :
  - `notice_days() -> int`
  - `settle(now=None) -> int` — Fait avancer les préavis, une fois par nuit AVANT toute purge. Une règle plus stricte que celle
  - `describe(key: str, value) -> str` — « 30 jours », « sans limite » — « sans seuil » pour un seuil, « 02:00 » pour une heure,
  - `profile_rows(user) -> list` — Les limites telles que la carte « Conservation » du profil les montre : le choix de la
  - `table(keys=None) -> list` — Toutes les règles, section par section : pour chaque sujet et chaque limite, la valeur POSÉE
  - `instance_rows() -> list` — Les réglages d'INSTANCE, une ligne chacun : la valeur posée (None = aucune) et celle du
  - `page_sections() -> list` — La page « Seuils et limites », section par section (`SECTIONS`) : ses réglages d'instance
  - `inherited_values() -> dict` — `{"<sujet>:<id>:<clé>": texte hérité}` de chaque case de la page — ce que la page remet à jour
  - `choose(user, values: dict) -> dict` — La personne CHOISIT ses limites (`{clé: nombre}`, 0 = sans limite) ; une clé absente garde sa
  - `set_rule(admin, subject_type: str, subject_id, key: str, value) -> dict` — Pose (nombre, 0 = sans limite) ou RETIRE (None ou '') la règle `key` d'un sujet. Rend

### Marques temporelles (pistes de segments et d'événements d'une card)

Les événements et les segments d'une card lus sous UN vocabulaire dans les trois mondes (2026-11-24, Fabien : « aligner tout le fonctionnement temporel de WAMA ») : une app DÉCLARE ses pistes (`register_tracks`, dans son `ready()`), un seul lecteur les rend (`read_tracks`) — `start`, `end` (absent = segment ouvert) ou `time`, `origin`, et `parent`, le rang de la marque parente : l'imbrication des marques, sans borne d'étages, écrite en document (`within`), par référence (`parent_ref`) ou retrouvée par contenance ; une piste peut être CALCULÉE (`runs_of` : les tours de parole, suites de phrases d'un locuteur). Aucun stockage ne change : le Transcriber garde `start_time`, le cam_analyzer `t_enter`. Ce qu'il rend a la forme que lisent les opérations du Segmenter (`within`, `overlapping`). Contraintes déclarées (inclusion, partition) vérifiables (`violations`). La déclaration est une facette du manifeste d'app (`inspector.tracks`), rejouée par `apps_gen`. 1ᵉʳˢ déclarants : transcriber (tours, phrases, mots) et cam_analyzer (fenêtres, conflits, situations). Un porteur qu'aucune app ne déclare se lit par le MÊME lecteur avec des pistes dites sur place (`read_tracks(porteur, pistes)`) : les flux d'événements et de segments d'un fichier de données (`.wdat`, `.trip`) sont dits par le fichier (`wama_data.frames.referential_tracks`). Les pistes déclarées se lisent au registre `tracks`. Une piste dit AUSSI ce que l'écran et les gestes ont à savoir (`§10.7.14`) : si elle est la piste PRINCIPALE de la card (`main`, celle de sa ligne segmentée), l'attribut qui colore ses marques et l'échelle (`color_by`, `scale`, `steps` : catégorie, sévérité, intensité), les gestes qu'elle permet (`gestures`) et où ils vont (`edits` : une piste dérivée, ou elle-même) — une marque mesurée d'un fichier ne se déplace ni ne se supprime, ses gestes vont dans une piste dérivée. La PISTE DÉRIVÉE (marche 1ter) : une piste source + la liste ordonnée des gestes faits dessus (scinder, fusionner, masquer, étiqueter, ajouter ; retailler, déplacer, réordonner, supprimer là où la piste le permet), REJOUÉE par le lecteur (`read_derived`, `apply_edits`) — la source n'est jamais modifiée. Un geste désigne sa cible par sa PLACE (`was`, ses bornes au moment du geste), au seuil de recouvrement des corrections humaines de détections (`utils/detections.CORRECTION_MIN_IOU`, mesure `utils/intervals.overlap_ratio`) : il survit à une piste remesurée ; le rejeu rend un compte rendu des gestes SAUTÉS (cible disparue, geste non déclaré) et de ceux faits sur une marque qui a bougé. Un geste entre dans la liste par `extend_edits`, qui le refuse s'il ne peut pas se faire ; `effective_line` rend ce qui reste après les masques, chaque segment à sa place. Aucun attribut ne se lit sous un nom que le lecteur écrit (`RESERVED`). La PLAGE (marche 1quater) : la « plage active » d'une card côté serveur — `read_span` la pose par ses bornes ou par UNE marque et rend, pour chaque piste, les marques qui y sont ou la traversent (`bounded` : leur rang, la marque telle quelle, `inside`), jamais rognées ; une marque qui ne fait que toucher la plage n'y est pas ; posée par une marque, elle suit la PARENTÉ déclarée avant le temps (ses marques filles, sa marque parente). `outline` rend l'index des pistes d'une card (ce que chacune dit d'elle-même — `describe`, que lit aussi le registre `tracks` —, le nombre de ses marques, leur étendue). L'assistant les lit par `get_item_marks` (`tool_api`), pour toute app qui déclare des pistes

- **Domicile** : `wama/common/catalog/marks.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §10.7](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : MARQUES — les événements et les segments d'une card, lus sous UN vocabulaire, dans les trois mondes.
- **API publique** (30) :
  - `class InvalidTracks(ValueError)` — Une déclaration de pistes incohérente — refusée à l'enregistrement, pas à la lecture.
  - `class InvalidEdit(ValueError)` — Un geste qui ne peut pas se faire sur la piste telle qu'elle est — refusé quand on l'AJOUTE
  - `class Track` — Une piste DÉCLARÉE par une app. Trois façons de dire d'où viennent ses lignes :
  - `track_to_dict(track: Track) -> dict` — La déclaration d'une piste en DONNÉE (ce que porte la facette `inspector.tracks` d'un
  - `describe(track: Track) -> dict` — Ce qu'une piste DIT d'elle-même, pour qui la montre sans la lire (le registre `tracks`,
  - `track_from_dict(data: dict) -> Track` — L'inverse de `track_to_dict` — la piste que le générateur écrit dans le `apps.py` d'une app
  - `validate(tracks: Iterable[Track]) -> List[str]` — Les défauts d'une déclaration, en clair — liste vide = cohérente.
  - `register_tracks(model, tracks: Iterable[Track]) -> None` — Déclare les pistes des cards de `model` (une classe de modèle, ou `'app.Modele'`) — dans le
  - `registered() -> Dict[str, Tuple[Track, ...]]` — Toutes les déclarations, par étiquette de modèle — ce que lit la garde générique.
  - `tracks_of(model_or_card) -> Tuple[Track, ...]` — Les pistes déclarées pour ce modèle ou cette card ; () quand l'app n'en déclare pas.
  - `read_tracks(card, tracks: Optional[Iterable[Track]]=None) -> Dict[str, List[dict]]` — Toutes les pistes d'une card : `{clé: [marques]}`, dans l'ordre déclaré. Les sources ne
  - `read_track(card, key: str, tracks: Optional[Iterable[Track]]=None) -> List[dict]` — Les marques d'UNE piste d'une card, sous les noms communs : `start`, `end` (`None` =
  - `violations(card, key: str, tolerance: float=TOLERANCE, tracks: Optional[Iterable[Track]]=None, edits: Optional[Iterable[dict]]=None) -> List[str]` — Ce que les marques d'une piste doivent à leurs marques parentes et ne tiennent pas —
  - `is_outside_edit(edit) -> bool` — Ce geste laisse-t-il un segment HORS DE LA CARD (`OUTSIDE`) — le masque qu'écrit une
  - `base_length(edits: Iterable[dict]) -> int` — Combien de gestes, en tête de la liste, font le POINT DE DÉPART d'une card extraite : tout
  - `inside(marks: Iterable[dict]) -> List[dict]` — Les marques qui appartiennent à la card : toutes sauf celles qu'une extraction a laissées
  - `apply_edits(track: Track, marks: Iterable[dict], edits: Optional[Iterable[dict]], tolerance: float=TOLERANCE) -> Tuple[List[dict], List[dict]]` — REJOUE une liste de gestes sur les marques d'une piste : rend les marques de la piste
  - `new_edit(gesture: str, marks: Iterable[dict]=(), mark: Optional[int]=None, **details) -> dict` — Un geste en DONNÉE, prêt à ranger : ses `was` sont LUS sur `marks`, la piste telle qu'elle
  - `extend_edits(track: Track, marks: Iterable[dict], edits: Optional[Iterable[dict]], gesture: str, mark: Optional[int]=None, tolerance: float=TOLERANCE, **detail…` — La liste des gestes AUGMENTÉE d'un geste fait sur la piste telle qu'elle se montre (la
  - `read_derived(card, key: str, edits: Optional[Iterable[dict]], tracks: Optional[Iterable[Track]]=None, tolerance: float=TOLERANCE) -> Tuple[List[dict], List[dic…` — Les marques de la piste DÉRIVÉE d'une card — sa piste `key` rejouée par la liste de gestes
  - `effective_line(marks: Iterable[dict], end: Optional[float]=None) -> List[dict]` — La LIGNE EFFECTIVE d'une piste : ses marques GARDÉES (non masquées), dans l'ordre de la
  - `hidden_ranges(tracks: Iterable[Iterable[dict]], end: Optional[float]=None, tolerance: float=TOLERANCE) -> List[List[float]]` — Les plages MASQUÉES d'un axe par les pistes qu'on y montre (`ROUTE §10.7.14 ⑱`, la COUPE) :
  - `kept_ranges(hidden: Iterable[Iterable[float]], end: float, tolerance: float=TOLERANCE) -> List[List[float]]` — Ce qui RESTE de `[0, end]` une fois les plages `hidden` retirées (`hidden_ranges`) — ce
  - `cut_order(tracks: Iterable[Iterable[dict]]) -> List[List[Optional[float]]]` — L'ORDRE d'une coupe (2026-12-14, `ROUTE §10.7.14 ⑳`) : les segments GARDÉS de la première
  - `ordered_kept(kept: Iterable[Iterable[float]], order: Iterable[Iterable[Optional[float]]], tolerance: float=TOLERANCE) -> List[List[float]]` — Les plages gardées (`kept_ranges`, dans l'ordre du fichier) remises dans l'ORDRE du montage
  - `extent(marks: Iterable[dict]) -> dict` — Le nombre et l'ÉTENDUE des marques d'une piste : `{'count', 'start', 'end'}` — du premier
  - `outline(card, tracks: Optional[Iterable[Track]]=None, edits: Optional[Dict[str, Iterable[dict]]]=None) -> Dict[str, dict]` — L'INDEX des pistes d'une card, dans l'ordre déclaré : pour chacune ce qu'elle dit
  - `span_of(mark: dict, key: str='', rank: Optional[int]=None) -> dict` — La PLAGE que pose une marque : ses bornes (`end` None = ouverte ; un événement pose une
  - `bounded(marks: Iterable[dict], start: float, end: Optional[float]=None, tolerance: float=TOLERANCE) -> List[dict]` — Les marques d'une piste qui sont DANS la plage `[start, end[` ou la traversent, dans l'ordre
  - `read_span(card, start: Optional[float]=None, end: Optional[float]=None, *, key: str='', rank: Optional[int]=None, tracks: Optional[Iterable[Track]]=None, edits…` — Toutes les pistes d'une card BORNÉES à une plage : `(plage, {clé: [{'rank', 'mark',

### Mes connexions

Tout ce à quoi un compte relie WAMA, une card par service (2026-12-24, demande de Fabien) : clés d'API de toute famille (la médiathèque comprise, un seul domicile : `accounts.UserApiKey`), dossiers distants, canaux de discussion. Une FAMILLE se DÉCLARE par l'app qui la porte (`register_family`, dans son `ready()`) : la page, son inspecteur et l'outil `list_my_connections` la montrent sans une ligne de plus. Une ligne ne porte jamais un secret, et lire la liste ne touche aucun service (un montage mort bloquerait la page). « Sources externes » reste la vue de l'INSTANCE

- **Domicile** : `wama/accounts/connections.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : « Mes connexions » — tout ce à quoi un compte relie WAMA, en UNE liste (2026-12-24, demande de Fabien : « une file de cards comme pour le reste où chaque utilisateur configure chaque source, connexion… plutôt que dans le volet droit »).
- **API publique** (6) :
  - `class Family`
  - `register_family(key: str, *, label: str, order: int, rows: Callable, app: str='') -> None` — Déclare une famille de connexions. Idempotent.
  - `families() -> list[Family]`
  - `row(name, *, kind: str, label: str, state: str, icon: str, description: str='', facts: tuple=(), since=None, gesture: dict | None=None) -> dict` — Une connexion. `name` : son identifiant dans sa famille. `facts` : `[(libellé, valeur)]`, les
  - `connections(user) -> tuple[list, list]` — `(lignes, familles illisibles)`. Une famille en panne n'emporte pas les autres — et se DIT :
  - `key_rows(user) -> list` — La famille des CLÉS D'API personnelles : une ligne par source déclarée à clé de chacun.

### Moteurs de recherche web

Un adaptateur par moteur (Exa, Staan, SearXNG, DuckDuckGo) derrière UN contrat : l'inventaire vient des sources `kind='recherche'` du registre, jamais d'une liste écrite dans le code appelant. Le choix a DEUX étages — défaut d'instance (`WAMA_SEARCH_ENGINE`) et préférence de chacun au profil qui le surcharge —, et un moteur à clé n'est proposé qu'à qui a posé la sienne. Né le 2026-09-26 (décision de Fabien) : la recherche de l'assistant était câblée sur UN moteur écrit en dur, et le jour où il a cessé de répondre autre chose qu'un défi anti-robot, la surface entière est tombée sans recours. ⚠ Un moteur qui répond autre chose que des résultats LÈVE (`SearchEngineUnavailable`) au lieu de rendre une liste vide : un échec qui emprunte la forme d'un succès se croit

- **Domicile** : `wama/common/search_engines/registry.py` · **doc** : [docs/construction/ia/WAMA_LLM.md](../construction/ia/WAMA_LLM.md)
- **Module** : Quel moteur de recherche, pour qui — et avec quelle clé.
- **API publique** (8) :
  - `engine_slugs() -> list[str]` — Les moteurs implémentés, dans l'ordre de préférence par défaut.
  - `declared_engines() -> list` — Les sources `recherche` du registre QUI ONT un adaptateur ici.
  - `needs_key(slug: str) -> bool`
  - `key_for(user, slug: str) -> str` — La clé pour ce moteur, par la règle commune (`accounts.api_keys.key_for`) : celle de
  - `usable_slugs(user) -> list[str]` — Les moteurs que CET utilisateur peut employer : sa clé posée, ou aucune clé requise —
  - `preferred_slug(user) -> str` — Le moteur de cet utilisateur : sa préférence, sinon le défaut d'instance, sinon le
  - `get_engine(slug: str, api_key: str='', scope: str='instance') -> BaseSearchEngine | None`
  - `engine_for(user) -> BaseSearchEngine` — Le moteur à employer pour cet utilisateur, prêt à interroger.

### Médias de test isolés

Le runner de tests redirige `MEDIA_ROOT` vers `media_tests/run-<id>/` — dossier SŒUR de `media/`, jamais dedans (servi, sauvegardé, miré) ; les exécutions orphelines (vides ou > 24 h, teardown jamais joué) se balaient à l'entrée de la suivante. Le nocturne, lui, écrit chez les COMPTES DE TEST dans `media/` (serveur vivant) et se balaie par NOM (`wama_temoin_*`, dossier temporaire compris). Question Fabien 2026-09-13 : « on ne change rien pour ça ». Même raison pour le CORPUS de manifestes, versionné (2026-10-12) : le runner pose `MANIFEST_CORPUS_SYNC = False`, qui coupe la porte `manifests.corpus.follow` — une installation, une validation ou une désinstallation jouée en base de test ne réécrit ni ne retire jamais un fichier réel

- **Domicile** : `wama/common/runners.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §①bis](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Runner de tests WAMA — isole le média des tests du média de PRODUCTION.
- **API publique** (3) :
  - `class WamaTestRunner(DiscoverRunner)` — `DiscoverRunner` + `MEDIA_ROOT` redirigé vers un dossier jetable.
  - `prune_copied_twin_tests(suite, labels=(), twins=None) -> int` — Retire de `suite` (en place, récursivement) les tests COPIÉS des jumelles du bac à sable,
  - `balayer_runs_orphelins(racine: Path, maintenant: float | None=None) -> int` — Retire de `media_tests/` les exécutions ORPHELINES : dossiers `run-*` vides, ou plus

### Natures d'assets de la médiathèque (A′)

UNE déclaration par nature (`ASSET_NATURES` : libellé, catégorie ∈ MEDIA_CATEGORIES, extensions, icône, pivot, schéma d'attributs, `data_type` inter-mondes) dont `ASSET_TYPES`/`ALLOWED_EXTENSIONS`/`ASSET_TYPE_CATEGORY`/`TYPE_GROUPS` et les trois tables JS de la page DÉRIVENT ; `attributes` JSON sur SystemAsset/UserAsset normalisé au `save()` (alias de catégorie REFUSÉ, `resolve_asset_type` pour les puits qui ne disent qu'une catégorie) ; UNE porte de compatibilité `asset_accepts` à trois états. Précédent copié : `AIModel.capabilities` + CANONICAL_CAPABILITIES. Décision Fabien 2026-09-13 — ni colonnes ni table par nature, ni `tags`

- **Domicile** : `wama/media_library/natures.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §9](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Vocabulaire des NATURES d'assets de la médiathèque — module PUR (importable sans Django).
- **API publique** (11) :
  - `class Attr` — Un attribut déclaré d'une nature : son TYPE (pour la coercition), sa description (doc
  - `class Nature` — Ce qu'une nature d'asset DÉCLARE. Tout consommateur en dérive, aucun ne la recopie.
  - `resolve_asset_type(value: str, filename: str='') -> str` — La NATURE que désigne `value` : une nature telle quelle ; une catégorie → sa nature par
  - `nature_of(asset_type: str) -> Nature` — La nature d'un `asset_type`, ou `KeyError` : une valeur hors vocabulaire n'est pas un
  - `attribute_schema(asset_type: str) -> Dict[str, Dict[str, Any]]` — Le schéma d'attributs d'une nature, sérialisable — c'est ce depuis quoi un formulaire
  - `is_canonical_attribute(asset_type: str, key: str) -> bool` — Audit : `key` est-il déclaré pour cette nature ? (jumeau d'`is_canonical_key`).
  - `admitted_on_add(asset_type: str) -> list` — Ce que le geste d'AJOUT admet pour une nature : les formats stockés tels quels, puis ceux
  - `natures_as_json() -> Dict[str, Dict[str, Any]]` — La déclaration entière, sérialisable pour la page médiathèque : icône, formats admis,
  - `normalize_attributes(asset_type: str, attrs: Dict[str, Any] | None) -> Dict[str, Any]` — Rend un NOUVEAU dict, coercé sur la déclaration de la nature.
  - `class AssetSpec` — Ce qu'un CONSOMMATEUR déclare accepter — un nœud studio, un moteur, un slot d'app.
  - `asset_accepts(spec: AssetSpec, asset_type: str, attributes: Dict[str, Any] | None) -> Tuple[str, str]` — Rend `(état, raison)` — la raison NOMME ce qui manque, pour être affichée telle quelle.

### Nivellement de la parole

Automation de niveau qui suit les mots : les passages sont égalisés (vers −20 dBFS), les silences gardent le gain des mots voisins (le bruit n'est pas pompé) ; le niveau de parole ne sort jamais plus bas qu'il n'est entré, puis le signal monte jusqu'à une crête de −0,2 dBFS (2026-10-21), crêtes limitées en douceur. Réglage optionnel du transcriber, MESURÉ dans les lots d'évaluation

- **Domicile** : `wama/common/utils/speech_leveling.py` · **doc** : [docs/construction/ia/WAMA_QUALITE.md](../construction/ia/WAMA_QUALITE.md)
- **Module** : NIVELLEMENT DE LA PAROLE — une automation de niveau qui suit les mots (idée de Fabien, 2026-09-25).
- **API publique** (2) :
  - `level_speech(wave, sample_rate: int=16000, *, target_db: float=-20.0, window_s: float=0.4, max_boost: float=24.0, max_cut: float=10.0, gate_db: float=8.0, smoo…` — Signal mono float → même signal, niveau de la parole amené vers `target_db` (dBFS, puissance
  - `level_file(in_path, out_path, sample_rate: int=16000) -> str` — Nivelle un fichier audio (tout format lisible par le décodeur commun) → WAV mono 16 bits.

### Noms dérivés (WAMA Data)

DOMICILE UNIQUE de la règle « le nom se DÉRIVE des paramètres, il ne se saisit pas » : deux productions de mêmes réglages portent le même nom, deux réglages différents ne peuvent pas le partager. Elle était appliquée par QUATRE règles dans TROIS lieux — dont une f-string écrite en dur — avant l'audit du 23/08. Les anciens emplacements réexportent ; un test vérifie l'IDENTITÉ des fonctions, donc une redéfinition locale même à l'identique échoue. Sans dépendance, par nécessité : c'est ce qui permet à `conditions.py` de l'importer sans cycle

- **Domicile** : `wama_data/core/naming.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §9ter.6 B7, §9sexies.4](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : NOMS DÉRIVÉS — la seule brique qui décide comment une production se nomme.
- **API publique** (6) :
  - `abbreviate(name: str) -> str` — Préfixe minuscule d'un nom de table — `debut_bloc` → `deb`.
  - `as_int(x: float) -> str` — `0` plutôt que `0.0`, `-2.5` conservé — un nom ne porte pas de décimale inutile.
  - `normalize(text: str) -> str` — Texte quelconque → fragment de nom : minuscules, alphanumérique, `_` unique, sans bords.
  - `derived_name(column: str, suffix: str) -> str` — Colonne dérivée — `vitesse` + `moyenne` → `vitesse_moyenne`.
  - `join_name(start_table: str, end_table: str, offset_start: float, offset_end: float) -> str` — Segmentation temporelle double — `deb_fin_0_0`, la graphie de l'outil d'origine.
  - `annex_name(stream: str, function: str) -> str` — Table ANNEXE née d'un calcul qui change la clé temporelle — `vitesse_calcul_par_segment`.

### Notation d'un MIDI multi-instrument (MIDI → ABC)

Un MIDI à une piste par instrument → une partition ABC lisible : une voix par instrument (libellé français), clavier sur deux portées, batterie en portée de percussion, accords, liaisons, altérations par mesure. Sur la métrique du MIDI quand le moteur en a trouvé une, sinon sur les temps JOUÉS de l'audio (`audio_rhythm`), anacrouse comprise. Né le 2026-10-16 pour la partition complète du composer (MuScriptor, tâche `audio-to-midi`) ; ne connaît aucun moteur. Porte aussi la LECTURE MIDI commune (`read_midi` : tempos, mesure, tonalité, marqueurs, une partie par piste et canal), que le moteur YuE2 consomme pour suivre une partition MIDI. Le 2026-11-09 : le lexique des noms de BATTERIE (`drum_sound` : un mot lu sur une légende, approché ou en français → son nom et son son General MIDI)

- **Domicile** : `wama/common/utils/midi_score.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Un MIDI multi-pistes → une partition ABC LISIBLE (2026-10-16, la « Partition complète » du composer).
- **API publique** (15) :
  - `drum_sound(label: str)` — `(nom, son General MIDI)` d'un instrument de batterie que nomme `label` (`DRUM_NAMES`), ou
  - `instrument_label(name: str) -> str` — Le libellé français d'une piste nommée par le moteur (`INSTRUMENT_LABELS`).
  - `instrument_keys(text: str) -> list` — Les clés d'instruments d'une liste TAPÉE (« Batterie, cordes, piano ») — la même table, lue
  - `class MidiPart` — Une partie du MIDI — une piste et un canal : son nom (`track_name`), batterie ou non (canal
  - `class MidiSong` — Ce qu'un fichier MIDI déclare, lu une fois (`read_midi`) : la base de temps, la carte des
  - `read_midi(source) -> MidiSong` — La LECTURE MIDI commune (2026-10-16) — un chemin ou des octets → `MidiSong`, par `mido`.
  - `abc_pitch(pitch: int) -> tuple` — (lettre ABC avec octave, dièse ?) d'une hauteur MIDI : 60 → ('C', False), 73 → ('c', True).
  - `split_length(steps: int) -> list` — Une durée en pas découpée en valeurs écrivables (la plus longue d'abord).
  - `dynamic_of(velocity: float) -> str` — La nuance écrite d'une vélocité MIDI moyenne (`_DYNAMICS`).
  - `bar_offset_of(markers) -> float` — Le décalage (s) qu'un moteur a ajouté pour poser la mesure 1 sur un temps fort — marqueur
  - `mark_downbeat(midi_bytes: bytes, seconds: float) -> bytes` — Le MIDI avec son marqueur de premier temps fort (`DOWNBEAT_MARKER`, en secondes d'audio).
  - `downbeat_of(markers)` — L'instant (s) du premier temps fort que dit un marqueur `downbeat=<s>`, None sinon.
  - `played_beat_steps(beat_times, grid: int, offset: float)` — `(secondes MIDI → pas)` sur les temps JOUÉS : une note se place entre les deux temps de
  - `played_beat_time(beat_times, grid: int, lead: int=0)` — L'inverse de `played_beat_steps` : `(pas écrit → secondes d'AUDIO)`, la grille des temps
  - `midi_to_abc(midi_bytes: bytes, *, title: str='', grid: int=4, bars_per_line: int=4, beat_times=None, marks: bool=True) -> str` — Le texte ABC d'un MIDI multi-pistes (voir l'en-tête). Lève `ValueError` sans aucune note.

### Partitions MusicXML (pages assemblées, MusicXML → ABC)

Commune à tout moteur de la tâche `image-to-score` (contrat `ScoreReadingBackend` : une page imprimée → son MusicXML) et à tout MusicXML importé : `merge_pages` fait UNE partition des pages lues (partie par partie, mesures renumérotées), `read_musicxml` lit un `.musicxml` ou un `.mxl` compressé, `musicxml_to_abc` rend l'ABC que lisent la page d'édition et YuE2 (xml2abc de W. G. Vree, librairie `abc-xml-converter` par la route). Née le 2026-11-06 (lecture de partition scannée, demande de Fabien) : aucune conversion MusicXML → ABC n'existait, et YuE2 refusait le MusicXML que le composer accepte en partition de référence ; patron de `midi_score`, ne connaît aucun moteur. Le 2026-11-08 (partitions de batterie de Fabien) : `apply_repeat_counts` fait d'un « x3 » lu sur la page une reprise jouée trois fois (`<repeat times>`), et la conversion retire avant `xml2abc` une clé posée sur une portée sans note, qui le faisait lever. Le 2026-11-09 (légende de batterie) : `drop_leading_measures` retire une légende lue comme une mesure, `apply_drum_key` donne à chaque note sans hauteur l'instrument de sa ligne (`score-instrument`, `midi-unpitched`, tête en croix) — `xml2abc` en tire la table de percussion de l'ABC (`I:percmap`). Le 2026-11-10 : `merge_drum_pages` assemble les pages d'un lot, la légende relue sur l'une (`drum_key_entries`) nommant les notes de toutes. Le 2026-11-10 : `score_source.abc_view` montre sur la page d'édition une partition fournie en MIDI ou MusicXML, le fichier fourni jamais réécrit

- **Domicile** : `wama/common/utils/musicxml_score.py` · **doc** : [wama/model_manager/PROSPECTION_PIPELINE.md](../../wama/model_manager/PROSPECTION_PIPELINE.md)
- **Module** : Partitions MUSICXML — la brique commune de WAMA (2026-11-06).
- **API publique** (15) :
  - `read_musicxml(path) -> str` — Le TEXTE MusicXML d'un fichier `.musicxml` / `.xml`, ou d'un `.mxl` — l'archive compressée
  - `musicxml_to_abc(text: str, title: str='') -> str` — L'ABC de la partition MusicXML `text` (`xml2abc`) ; `title` remplace le titre écrit (sinon
  - `note_count(text: str) -> int` — Le nombre de NOTES (silences exclus) d'un document MusicXML.
  - `work_title(text: str) -> str` — Le titre écrit dans un document MusicXML (`work/work-title`, sinon `movement-title`), ou ''.
  - `repeat_count(text: str)` — Le nombre de passages que dit un texte de page — « x3 », « ×2 », « 4x », « XZ » (un « x2 »
  - `repeat_words(times: int) -> str` — Les mots qui portent `times` passages jusqu'à la partition lue (`REPEAT_WORDS`).
  - `apply_repeat_counts(text: str) -> str` — La partition MusicXML `text` où chaque compte de passages écrit (`REPEAT_WORDS`) devient une
  - `unpitched_position(step: str, octave) -> int` — La place d'une note sans hauteur sur la portée (demi-interlignes, 0 = ligne du milieu).
  - `drop_leading_measures(text: str, count: int) -> str` — La partition `text` sans ses `count` premières mesures — une LÉGENDE lue comme de la musique
  - `apply_drum_key(text: str, entries: list) -> str` — La partition `text` dont les notes sans hauteur portent l'instrument que leur donne la
  - `drum_key_entries(text: str) -> list` — La légende que PORTENT les notes d'une partition — `apply_drum_key` à l'envers :
  - `without_drum_key(text: str) -> str` — La partition `text` sans ses instruments de batterie (déclarations et renvois des notes) —
  - `merge_drum_pages(pages: list) -> str` — UNE partition des `pages` (`merge_pages`), la LÉGENDE de batterie lue sur l'une d'elles
  - `drum_instruments(text: str) -> list` — Les noms des instruments que déclarent les parties d'une partition (`score-instrument`).
  - `merge_pages(pages: list) -> str` — UNE partition MusicXML faite de `pages` (textes MusicXML « partwise », dans l'ordre) : la

### Pistes automatiques d'un média (producteurs de marques)

Ce qui se segmente tout seul dans un fichier média, rangé UNE fois par fichier et rendu à toute card qui l'emploie (2026-11-25, `ROUTE §10.7.14 ⑲`). Un PRODUCTEUR reste propre à son app : elle déclare sa fonction au catalogue (réglages typés, nœud du Studio) et l'inscrit ici (`register_producer` : la piste qu'il remplit, les natures qu'il analyse, son analyse `'module:fonction'`) — ce module n'en nomme aucun. 1ᵉʳ producteur : les PLANS d'une vidéo (`converter.shots`, filtre `scdet` de ffmpeg, aucune librairie de plus) ; la même porte recevra les parties d'un morceau, les silences d'un audio. Le rangement est le cycle des pics fins, écrit une fois (`derived_json.DerivedJson` : fichier dérivé au dossier caché, à jour tant qu'il est plus récent que l'original, une tâche par version du fichier — `common.make_media_marks`, file CPU —, « en file » et « échec » lus d'une marque de cache) ; un fichier par producteur, `<média>.<clé>.marks.json`, famille reconnue à sa fin par le balayage et l'audit (`video_compat.KEYED_SUFFIX`). La lecture est celle des marques : les pistes d'un fichier dites sur place (`media_tracks`), lues par le lecteur commun (`marks.read_tracks`, `outline`, `read_span`). D'autres réglages que ceux qui ont produit la piste la REMPLACENT (une piste, un jeu de réglages, gardé avec elle). La piste appartient au FICHIER : la coupe qu'une card en fait est une piste dérivée portée par son entrée. Un producteur À MODÈLE (2026-11-25, `§10.7.14 ㉑` — la structure d'un morceau, `composer.music_marks` : parties, mesures, tonalité, accords d'un audio) déclare en plus `analysis` (UNE passe remplit plusieurs pistes : un fichier par piste, une seule mise en file, une piste laissée vide prête et vide), `task` (la tâche de son app, sur sa file, qui amène le modèle par la route) et `on_demand` (l'analyse ne part que si sa piste est demandée par son nom, jamais en listant les pistes d'un fichier) ; et ce qu'un process de card a déjà calculé sur ce fichier s'y DÉPOSE (`deposit`) au lieu d'être jeté. L'EMPLOI (2026-11-26) : une card lit, avec les pistes que son app déclare, celles des fichiers médias qu'elle porte (`card_tracks`) — clé `<place>.<piste>`, la place étant le PORT qui garde le fichier (`port_fields`, colonne ou table commune des entrées), sinon le champ d'un résultat (`audio_output`) : deux audios d'une card ne se confondent pas ; rien n'est copié sur la card. L'ARRIVÉE (2026-11-26) : un fichier qu'une card range (entrée ou résultat) met ses analyses en file par le récepteur des copies de lecture (`schedule_on_arrival`) — toute règle, et les analyses à modèle que l'app demande (`Producer.apps`). La PRINCIPALE d'un fichier (`Track.main`, une par nature) : la face de l'aperçu qui le montre porte ses pistes (`face_marks`). Outils de l'assistant : `get_file_marks`, `get_item_marks`. La PAGE (2026-11-28) : la face nomme ses pistes sous les clés de la CARD (`card_face_marks` — celles du fichier montré et, sur la face qui montre l'axe de la card, celles que son app déclare, dites sans être lues), et la route `common:unified_marks` (`/common/marks/<surface>/<clé>/`, adressée et gardée comme l'aperçu) rend leurs lignes ALLÉGÉES par pages ou par fenêtre — le corps de l'outil de l'assistant (`marks_answer`), lu par la zone temporelle d'une card (`time_zone`). Les GESTES (2026-11-29) : ce qu'une card fait de la piste d'un de ses fichiers d'entrée — masquer, scinder, fusionner, étiqueter ; défaire le dernier (ou le dernier qui a touché UNE marque), tout retirer — se pose par `edit_card_track` (la liste d'après : `revised_edits`, par la porte des gestes de `marks` ; daté et signé), se range dans l'emploi du port (`port_fields`), et la piste se lit alors DÉRIVÉE, telle que la card la montre (`card_edits`) ; la piste du fichier n'est jamais modifiée. Outil `edit_item_marks`, route d'action `common:api_marks_edit`. La COUPE (2026-11-29) : ce qu'une card masque d'un fichier, toutes pistes confondues, se LIT de ses gestes (`cuts_of`, `card_cuts`, `card_cut` — rien ne se range) ; la face de l'aperçu, la piste relue et l'assistant la disent (`cut` : les plages masquées, et `received` — un traitement de l'app la reçoit, `cut_receiver`). EXTRAIRE des segments (2026-12-10 pour un, 2026-12-14 pour une sélection ou les segments actifs, `ROUTE §10.7.14 ⑳`, geste `extract` d'une piste qui le déclare) : une card NÉE qui pointe le même fichier et ne garde qu'eux — les autres HORS DE LA CARD (`marks.OUTSIDE` : masqués, ni comptés ni montrés), son historique figé à la naissance — FILLE sous la card quand l'app range des cards sous une autre (`extract_children`, `derived_cards.derive_cards(field=None)`, identité = les bornes), sinon UNITAIRE, seule dans son lot (`extract_segments`)

- **Domicile** : `wama/common/utils/media_marks.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : LES PISTES AUTOMATIQUES D'UN MÉDIA — ce qui se segmente tout seul, rangé une fois par fichier.
- **API publique** (41) :
  - `class Producer` — Un producteur DÉCLARÉ par l'app dont c'est le métier.
  - `register_producer(producer: Producer) -> Producer` — Inscrit un producteur (dans le `ready()` de son app, par son module déclarant). Une seconde
  - `producers() -> Dict[str, Producer]` — Tous les producteurs inscrits, par clé. Un producteur s'inscrit depuis le module DÉCLARANT
  - `media_rel(path) -> str` — Le chemin RELATIF à MEDIA_ROOT d'un média donné absolu ou relatif — par LA garde de
  - `producers_for(rel: str) -> List[Producer]` — Les producteurs qui savent analyser ce média, d'après sa nature — dans l'ordre inscrit. La
  - `asked_by(producer: Producer, app: str) -> bool` — Une card de l'app `app` DEMANDE-t-elle cette analyse ? Toute RÈGLE (sans modèle) ; une
  - `media_tracks(rel: str) -> Tuple[Track, ...]` — Les pistes automatiques d'un média (chemin relatif à MEDIA_ROOT), dites sur place — à
  - `read_media_tracks(rel: str) -> Dict[str, List[dict]]` — Les marques des pistes automatiques d'un média, par le lecteur COMMUN et sous ses noms.
  - `marks_state(rel: str, *, schedule: bool=True, retry_failed: bool=False, asked: Tuple[str, ...]=()) -> Dict[str, dict]` — Où en est l'analyse de chaque piste automatique de ce média : `{clé: {'status': 'ready',
  - `stored_rel(name) -> str` — Le chemin relatif d'un fichier RANGÉ par une card (le nom d'un champ fichier, une ligne de la
  - `card_media(card) -> List[Tuple[str, str]]` — `[(place, chemin relatif)]` des fichiers MÉDIA d'une card qu'un producteur sait analyser :
  - `card_uses(card, analysed: bool=True) -> List[dict]` — Les EMPLOIS de fichiers média d'une card — ce que `card_media` nomme, avec ce qu'il faut
  - `card_media_tracks(card) -> Tuple[Track, ...]` — Les pistes automatiques des fichiers d'une card, DITES POUR ELLE : clé `<place>.<piste>`,
  - `card_tracks(card) -> Tuple[Track, ...]` — TOUTES les pistes qu'une card montre : celles que son app déclare (`marks.tracks_of`), puis
  - `card_marks_state(card, *, schedule: bool=True, retry_failed: bool=False, asked: Tuple[str, ...]=()) -> Dict[str, dict]` — Où en est l'analyse des pistes des fichiers d'une card, sous leurs clés de card
  - `schedule_on_arrival(rel, app: str='') -> List[str]` — Un fichier ARRIVE sur une card de l'app `app` (une entrée déposée, un résultat rendu) : ses
  - `face_marks(rel, app: str=None, retry_failed: bool=True) -> dict` — Les pistes d'un fichier MONTRÉ par l'aperçu (une face : l'entrée, un process, la sortie) —
  - `card_face_marks(card, rel, axis: bool=False, retry_failed: bool=True) -> dict` — Les pistes qu'une CARD montre sous une face de son aperçu — la zone temporelle de la face
  - `cut_said(holder, tracks, edits) -> Dict[str, dict]` — La COUPE de chaque fichier d'un porteur, entière : `{place: {'hidden', 'order'}}` — les
  - `montage_of(said: dict) -> List[List[Optional[float]]]` — Ce qu'une coupe GARDE, dans l'ORDRE où la lecture l'enchaîne (`said` : une coupe de
  - `cuts_of(holder, tracks, edits) -> Dict[str, List[List[float]]]` — Les plages MASQUÉES de chaque fichier d'un porteur (`cut_said`) : `{place: [[début, fin],
  - `card_cut_said(card) -> Dict[str, dict]` — La coupe entière de chaque fichier d'entrée d'une card (`cut_said`) ; {} sans geste — une
  - `card_cuts(card) -> Dict[str, List[List[float]]]` — Les plages masquées de chaque fichier d'entrée d'une card (`card_cut_said`) ; {} sans
  - `cut_receiver(card)` — `(place) -> bool` : un traitement de l'app de cette card REÇOIT-il le fichier de cette
  - `port_cuts(card) -> Dict[str, object]` — La coupe de chaque PORT d'entrée d'une card qui en masque ou en réordonne quelque chose
  - `card_cut(card, port: str, rank: int=0) -> dict` — L'entrée du port `port` telle que la card l'EMPLOIE : `{'rel', 'hidden'}` — le fichier
  - `light_mark(mark: dict) -> dict` — Une marque pour une LIGNE DE TEMPS : ses bornes, ce que sa piste déclare (un texte long
  - `marks_answer(result: dict, holder, name: str, track: str='', start=None, end=None, within_track: str='', within_mark=None, limit=None, offset=0, *, tracks=None…` — La réponse d'une lecture de marques — l'index des pistes ou une piste, entière ou bornée,
  - `class EditRefused(ValueError)` — Un geste qui ne peut pas se poser sur cette piste de la card — sa raison se DIT à qui l'a
  - `card_edits(card) -> Dict[str, List[dict]]` — Les gestes que la card a posés, par clé de piste de CARD (`<place>.<piste>`) — ce que
  - `revised_edits(track, source, current, gesture: str, mark: Optional[int]=None, bounded: bool=True, **details) -> List[dict]` — La liste des gestes d'une piste APRÈS une demande — `current` n'est pas modifiée, rien n'est
  - `edit_card_track(card, key: str, gesture: str, mark: Optional[int]=None, *, user=None, place: str='', **details) -> dict` — Pose un GESTE de la card sur la piste `key` d'un de ses fichiers d'entrée — ou défait le
  - `extract_children(card) -> bool` — Une card extraite de `card` peut-elle être sa FILLE (rangée sous elle, `derived_from`) ? Il y
  - `extract_segments(card, key: str, ranks: Optional[List[int]]=None, *, user=None, place: str='', child: Optional[bool]=None) -> dict` — EXTRAIT des segments de la piste `key` (la piste telle que la card la montre) en une card
  - `adopt_stored(card) -> set` — `_adopt` sur toutes les pistes à gestes des fichiers d'entrée de la card — avant de défaire
  - `use_files(card) -> dict` — `{lieu: fichier}` — le fichier que porte aujourd'hui chaque emploi d'entrée de la card : ce
  - `rebuild_card_track(card, key: str, gestures: list) -> list` — La liste des gestes de la piste `key` d'un fichier d'entrée RECONSTRUITE : les gestes faits de
  - `make_media_marks(rel: str, key: str, params: Optional[dict]=None) -> bool` — Analyse un média et range sa piste `key` — idempotent : ce qui est rangé et à jour reste,
  - `mark_failed(rel: str, key: str) -> None` — Dit l'ÉCHEC de l'analyse de la piste `key` pour cette version du média quand elle n'a pas
  - `deposit(rel: str, analysis: str, found: Optional[dict]) -> bool` — Range les pistes de l'ANALYSE `analysis` de ce média quand elle a tourné AILLEURS — le
  - `summary(rel: str, key: str) -> str` — Une phrase sur la piste rangée d'un média (« Plans — 12 sur 0:34 ») — ce qu'un lancement

### Pont référentiel ↔ cadres typés (WAMA Data)

SEULE frontière entre les deux vocabulaires du monde Data : le référentiel (paresseux, indexé, sans pandas) et le `TypedFrame` que mangent toutes les fonctions du catalogue. Sans lui le référentiel n'avait AUCUN consommateur — non parce qu'on ne s'en servait pas, mais parce qu'on ne POUVAIT pas. Traite quatre pièges mesurés : le temps de SESSION (± offset) vs le temps local du flux, la colonne temporelle brute PÉRIMÉE après ré-horodatage, le contrat `rows` réel mais non déclaré, et la PROVENANCE — ce qui revient d'un calcul ne peut pas se déclarer acquis (`is_base=False` sans échappatoire)

- **Domicile** : `wama_data/frames.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.7](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : LE PONT — `Signal` / `TemporalReferential` ↔ `TypedFrame`.
- **API publique** (8) :
  - `default_type(signal: Signal) -> str` — Type de cadre : la FAMILLE DÉCLARÉE d'abord, la structure en repli.
  - `frame_from_signal(signal: Signal, *, t0: Optional[float]=None, t1: Optional[float]=None, offset: float=0.0, data_type: Optional[str]=None, champs: Optional[Ite…` — Une FENÊTRE d'un flux, en cadre typé prêt pour le catalogue.
  - `frame_from_referential(ref: TemporalReferential, name: str, *, t0: Optional[float]=None, t1: Optional[float]=None, data_type: Optional[str]=None, champs: Optio…` — Une fenêtre d'un flux du référentiel, **en temps de session** (piège ①).
  - `frame_from_table(path, data_type: str, *, meta: Optional[Mapping[str, Any]]=None) -> TypedFrame` — Un fichier PLAT (CSV, TSV, TXT, XLSX…) en cadre du type DIT — l'entrée « Jeu de données »
  - `signal_from_frame(frame: TypedFrame, name: str, *, fs: Optional[float]=None, units: Optional[Mapping[str, str]]=None, comments: str='') -> Signal` — Un cadre typé redevient un flux — **toujours DÉRIVÉ, jamais acquis** (piège ④).
  - `adjoin(ref: TemporalReferential, name: str, frame: TypedFrame, *, offset: float=0.0, **kwargs) -> Signal` — Ajoute au référentiel un flux issu d'un calcul, et le rend.
  - `referential_tracks(ref: TemporalReferential) -> Tuple[Track, ...]` — Les flux d'ÉVÉNEMENTS et de SEGMENTS d'un référentiel, dits comme des pistes — sans
  - `read_referential_tracks(ref: TemporalReferential) -> Dict[str, List[dict]]` — Les marques des pistes d'un référentiel, par le lecteur COMMUN (`catalog/marks.read_tracks`)

### Refusion de pistes séparées

Recompose un morceau depuis ses pistes séparées SANS dégrader ce qu'on garde : l'original + Σ (gain − 1) · piste — tout à 1, l'original exact ; une piste à 0 retranchée (2026-11-16, demande de Fabien : « refusionner en retirant seulement la batterie »). Lecture stéréo à fréquence donnée (`audio_decode.decode_stereo`, un mp3 garde ses deux canaux) ; jamais écrêté. Le process `remix` du composer la lit. Le MIXAGE EN TEMPS RÉEL (2026-11-17, page d'édition) joue la MÊME formule dans le navigateur (`wama-stem-mix.js`, WebAudio) : toutes les sources parties au même échantillon, une piste décodée seulement quand elle quitte 100 % (borne de 1,5 Go, dite), le mixage étant une version de plus que l'axe suit ; la brique `stem_mixer` écrit les niveaux sur la card (`remix_levels`), que la refusion relit. TROIS MODES (Fabien, 2026-11-17, `WamaStemMix.modeFor`) : rien touché → l'original en <audio> ; touché à ×1 → cette formule exacte ; touché à une autre vitesse → l'ADDITION Σ gain · piste, un <audio> par piste attaché à l'axe (hauteur gardée, ~10-20 ms entre lecteurs, accepté en édition) — chaque fichier téléchargé une fois et joué depuis la mémoire (`blob:`) : six lecteurs tenaient les six connexions de l'hôte. 2026-11-18 : le SOLO (bouton S, Fabien) — une aide d'écoute, jamais écrite : les niveaux restent ce qui s'écrit et se rend

- **Domicile** : `wama/common/utils/stem_mix.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : RECOMPOSER un morceau depuis ses pistes séparées (2026-11-16, demande de Fabien : « refusionner les stems pour recréer un audio complet ou partiel — par exemple en retirant seulement la batterie »).
- **API publique** (2) :
  - `mix(original: str, stems: dict, gains: dict, rate: int=44100, kept=None)` — L'original (chemin) recomposé : chaque piste `stems[clé]` (chemin) pondérée par `gains[clé]`
  - `write_wav(path, samples, rate: int) -> None`

### Relevés de fond d'un fichier (contenu d'une base de données)

Ce qu'on veut savoir du contenu d'un fichier et qui serait trop long à lire à la requête (2026-12-24, `WAMA_DATA_WORLD §11.8bis` point 2) : un monde DÉCLARE sa mesure et la ligne qu'une card en montre pour les fichiers de sa nature (`register_survey`), le commun la met en file quand une card reçoit le fichier (le récepteur des copies de lecture), la range par le cycle des faits dérivés (`derived_json`, `<fichier>.<clé>.survey.json`), la refait quand le fichier ou la forme de la mesure change, dit son échec, et l'efface avec l'original. 1ᵉʳ relevé : le contenu d'une base (`wama_data/survey.py` — attributs, flux, effectifs, bornes ; 11 s sur la base réelle de 2019, 0,1 s pour son inventaire). Montré par le volet d'une card et la fenêtre « Informations » d'un fichier ; l'assistant n'en reçoit que la ligne, jamais un attribut. À distinguer de `media_probe` (lu sur-le-champ) et de `media_marks` (des marques sur un axe)

- **Domicile** : `wama/common/utils/file_surveys.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §11.8bis](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : LES RELEVÉS DE FOND d'un fichier — ce qu'on veut savoir de son contenu sans tenir une requête.
- **API publique** (8) :
  - `class Survey` — Un relevé DÉCLARÉ : sa clé (un identifiant), les natures de fichier qu'il lit
  - `register_survey(survey: Survey) -> Survey` — Inscrit un relevé (idempotent : le dernier inscrit sous une clé la tient). Une déclaration
  - `surveys() -> Dict[str, Survey]`
  - `surveys_for(rel: str) -> List[Survey]` — Les relevés qui lisent un fichier de cette nature (l'extension seule : rien n'est ouvert).
  - `survey_states(rel: str, *, schedule: bool=True) -> dict` — `{clé: {'label', 'status', 'data'?, 'line'?}}` des relevés d'un fichier (chemin relatif d'un champ
  - `survey_line(rel: str) -> str` — La ligne de propriétés d'un fichier que seul un relevé sait décrire (« trip • 28 flux • … »), ou ce
  - `schedule_on_arrival(rel: str) -> List[str]` — Un fichier ARRIVE sur une card : ses relevés partent, une fois par version du fichier (le récepteur
  - `make_survey(rel: str, key: str) -> bool` — Relève et range — idempotent. Rend True si le relevé est prêt. Un échec se marque

### Repères d'une partition sur son audio

Où tombe chaque mesure d'une partition dans l'audio dont elle est tirée : un couple (instant écrit, instant d'audio) par barre, écrit DANS l'ABC (ligne `% wama-sync:` de l'en-tête) par le moteur qui la note — `midi_score` (intro écrite en mesures de silence), SheetSage2 (ses temps datés, chaque mesure à sa longueur écrite) — et lu par la page (`WamaScore.syncOf`/`timeMap`) : la note colorée et la lecture MIDI (`WamaMidiPlayer.retimed`, un tempo par mesure) tombent où l'audio la joue. Né le 2026-11-15 (cards de Fabien : le calage deviné se trompait de 6 à 16 s) ; une partition fournie, sans repères, se cale sur la 1re et la dernière attaque — celles de l'audio ÉCOUTÉ depuis le 2026-11-18 (`?only=rhythm&source=`, une version de `Surface.sources_of` : seul le Rendu les donnait, une reprise sans rendu n'avait rien à suivre). La face « Partition » de la visionneuse reçoit ce que lit la page (`preview_utils._score_page_reads` : adresse de données, versions, version de chaque face) — un seul calage, page et visionneuse. Même jour : la gravure JUSTIFIÉE à la largeur de sa zone (`WamaScorePlayer.engrave`, reflux `wrap` d'abcjs à espacement borné, regravée plus large plutôt que coupée)

- **Domicile** : `wama/common/utils/score_timing.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Les REPÈRES d'une partition : où tombe chacune de ses mesures dans l'audio dont elle est tirée.
- **API publique** (11) :
  - `with_sync(abc: str, pairs) -> str` — `abc` avec la ligne de ses repères, posée juste avant `K:` (l'en-tête) — celle qu'il avait
  - `without_sync(abc: str) -> str` — La partition sans ses repères — ce qu'on donne à un MOTEUR (YuE2 suit une partition) : les
  - `sync_of(abc: str)` — Les repères `[(ms écrit, s d'audio)]` de la partition, ou None.
  - `audio_at(pairs, ms: float) -> float` — L'instant d'audio (s) du temps écrit `ms`, par les repères `pairs` : au prorata entre deux,
  - `written_at(pairs, s: float) -> float` — Le temps écrit (ms) de l'instant d'audio `s`, par les repères `pairs` — l'inverse
  - `sync_on_source(abc: str, kept) -> str` — La partition tirée de ce qu'une card GARDE d'un audio (`kept` : `[[début, fin], …]`, les
  - `bar_lines_from_beats(beats, written)` — L'instant (s) de chaque BARRE d'une partition écrite sur des temps DATÉS — `beats` :
  - `written_measures(abc: str)` — La longueur ÉCRITE (en noires) de chaque mesure d'une partition, lue sur sa PREMIÈRE voix :
  - `constant_tempo(abc: str)` — `(valeur du temps en ronde, temps par minute)` d'une partition à tempo CONSTANT (un seul
  - `sync_from_beats(abc: str, beats)` — Les repères d'une partition à tempo constant écrite sur des temps DATÉS : chaque mesure à
  - `written_bar_ms(bar_quarters: float, tempi: list) -> list` — L'instant écrit (ms) de chaque barre, mesure 1 à 0 : `tempi[b]` est le tempo (noires par

### Référentiel temporel (WAMA Data)

Aligne des flux à cadences INCOMMENSURABLES et répond aux questions temporelles : quel échantillon à t, quels segments le contiennent, quel événement suit, et la vue DÉCIMÉE (min/max par tranche) sans laquelle aucun tracé n'est viable. N'interpole jamais : la valeur rendue est toujours un échantillon existant

- **Domicile** : `wama_data/core/temporal.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §2-§3](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : Référentiel temporel de WAMA Data — la couche qui répond « que vaut ce signal à l'instant t ».
- **API publique** (3) :
  - `class SignalMeta` — Ce qu'on DÉCLARE d'un flux — l'équivalent des `MetaDatas`/`MetaDataVariables` d'un `.trip`.
  - `class Signal` — Un flux temporel : des instants triés + un accès aux valeurs.
  - `class TemporalReferential` — L'ensemble des flux d'une session, alignés sur une même origine.

### Réglages dans le temps (images clés)

Un réglage d'une card peut VARIER dans le temps : sa piste d'IMAGES CLÉS (2026-12-06, idée de Fabien du 2026-12-05). Une image clé porte une valeur à un instant du média SOURCE, la FORME du passage vers la suivante — `hold` (tenu), `linear`, `ease`, `ease_in`, `ease_out`, `ease_in_out` (les Bézier nommées de CSS), `bezier` (poignées libres), `smooth` (lisse sans dépassement, PCHIP — l'« Auto Clamped » de Blender) — et son ORIGINE (`add` posée à la main — l'origine d'une marque ajoutée, `marks.ADDED` —, automatique, Touch / Latch / Write — `WRITE_PASS_MODES`, que le transcriber y lit —, contrôleur ; `with_auto` réécrit les seules automatiques) : une piste de MARQUES (`marks_tracks`, lue par `marks.read_tracks`). La valeur à l'instant t (`value_at`) ou par TRANCHES (`slices`), et son jumeau navigateur `WamaSettingTrack.valueAt` sur n'importe quel axe. Proposée seulement si les DEUX moitiés le déclarent : le schéma (`Param.over_time`) et le process qui l'honore (`ProcessSpec.over_time` : 'frame' ou 'slices') — `services/setting_tracks.trackable`, et pour une card les process de son DOMAINE ; chaque valeur passe la porte des réglages reçus (`refuse_unreadable`). Rangée dans la table commune `SettingTrack` (adressée comme les lignes d'exécution, lue pour une page en une requête, recopiée à la duplication, retirée avec la card et par le balayage des orphelins, gardée, montrée et rendue par les VERSIONS de la card), photographiée par le process (`process_pipeline.TRACKS_KEY`), lue par la glu (`ctx.setting_at`, `ctx.setting_slices`). Premier lecteur : l'intensité du flou de l'Anonymizer, image par image. Écrite par la route `common:api_setting_tracks` et les outils `list_setting_tracks` / `set_setting_track`. À L'ÉCRAN (marche 2, le même jour) : une piste par réglage qui peut varier, ses gestes (`KEY_GESTURES` : poser, retirer, amener, valeur et forme) rangés SUR PLACE par la route d'action des marques (`media_marks.edit_card_track` → `edit_track`, le moteur des marques sur les images clés) ; la zone temporelle de l'aperçu et la ligne de temps commune en dessinent la COURBE et en posent les gestes ; sur la page d'édition, la brique des réglages porte un chronomètre par réglage et son champ suit la courbe. ENREGISTRÉE pendant la lecture (marche 3, 2026-12-07) dans les modes Touch / Latch / Write de `WamaWriteModes` (`wama-write-modes.js`, la conduite sortie de l'écriture du transcriber, que les deux briques empruntent) : une passe remplace la courbe dans sa plage (`write_pass`, geste `write` de la même route) et `with_auto` ne la réécrit plus. L'AUTOMATION (2026-12-07, décisions de Fabien) : chaque piste a un MODE (`AUTOMATION_MODES` — `off` garde la courbe mais rien ne la lit, ni process ni axe ; `read`, Touch, Latch, Write) et un HISTORIQUE (une base, `SettingTrack.history['base']`, et des gestes REJOUÉS — `undo` / `redo`, le DÉCALAGE d'une plage ou de toute la piste, `offset` ; depuis le 2026-12-09 les gestes vivent dans l'historique de la CARD, `card_history`), et une nouvelle passe automatique remplace la base sous les gestes de la main (`set_auto`). La VITESSE DE LECTURE commune (`playback_param`, honorée par l'axe, `PLAYBACK`) s'offre à toute card dont un fichier d'ENTRÉE est une vidéo ou un son (`plays`) ; ses MODES sont pilotés par le TRANSPORT (2026-12-10, `WamaTimeZone.speedDriver`, `axis.setSpeedTrack(…, mode)`) : en Lecture la courbe MÈNE et toucher la vitesse du transport la passe en Off (la consigne s'applique, la courbe en transparence) ; `offset` (`PLAYBACK_MODES`, propre à la vitesse) la multiplie par la consigne ; Touch / Latch / Write y écrivent la vitesse du transport. COPIER / COLLER une automation (2026-12-13, décisions de Fabien) : `excerpt` (toute la piste ou la courbe exacte d'une plage), `paste` (remplace de l'instant à l'instant + la durée copiée), `rescaled` (« proportion des plages » d'un réglage à un autre) ; la copie par la route des marques (`clip=1`, `clip_of`), le collage par le geste `paste` de l'historique ; à l'écran, deux boutons par piste, un geste de la card et des raccourcis, la copie gardée par le presse-papier COMMUN (`wama-clipboard.js`, une copie par nature). ⏳ les contrôleurs, la piste d'un lot

- **Domicile** : `wama/common/utils/setting_tracks.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Les RÉGLAGES DANS LE TEMPS — une piste d'IMAGES CLÉS par réglage (`WAMA_APP_GENERATION_ROUTE §10.7.15` ①, idée de Fabien du 2026-12-05, marche 1 le 2026-12-06). Pur : ni Django, ni app — le monde Data et le Lab le lisent comme les Médias ; son jumeau navigateur est `wama-setting-track.js` (`WamaSettingTrack`), tenu au même résultat par un test d'accord.
- **API publique** (11) :
  - `automation_modes(playback: bool=False) -> tuple` — Les modes qu'offre une piste — ceux de la vitesse de lecture (`PLAYBACK_MODES`, que le
  - `normalize_keys(keys: Optional[Iterable[dict]]) -> List[dict]` — Les images clés `keys` sous leur forme gardée — triées par temps, chacune
  - `with_auto(keys: Iterable[dict], produced: Iterable[dict]) -> List[dict]` — La piste `keys` dont les images clés AUTOMATIQUES sont remplacées par `produced` (ce qu'une
  - `value_at(keys: list, time: float, base=None)` — La valeur du réglage à l'instant `time` (secondes du média source) selon ses images clés
  - `rounded(value)` — `value` (un nombre, ou les membres d'une valeur composée) à l'ENTIER le plus proche, une
  - `write_pass(keys: Iterable[dict], start, end, samples, mode: str, base=None, snap=None) -> List[dict]` — La piste `keys` après une PASSE ENREGISTRÉE pendant la lecture (`ROUTE §10.7.15`, marche 3) —
  - `offset(keys: Iterable[dict], start, end, by, base=None, snap=None) -> List[dict]` — La piste `keys` DÉCALÉE de `by` entre `start` et `end` (secondes du média source) — le « trim »
  - `excerpt(keys: Iterable[dict], start=None, end=None, base=None) -> dict` — Ce qu'on COPIE d'une piste : `{'keys': images clés rapportées au début copié (0 s), 'span':
  - `rescaled(value, source, target)` — `value` ramenée PROPORTIONNELLEMENT de la plage `source` (`(min, max)` du réglage copié, ou
  - `paste(keys: Iterable[dict], clip: Iterable[dict], at=0.0, span=None, base=None, snap=None) -> List[dict]` — La piste `keys` après un COLLAGE des images clés `clip` (rapportées à 0 s, `excerpt`), posées
  - `slices(keys: list, start: float, end: float, base=None, step: float=SLICE_STEP_S) -> List[list]` — La piste en TRANCHES `[[début, fin, valeur], …]` qui couvrent `[start, end)` — pour un

### Réglages utilisateur par app

Réglages durables en base (UserAppSetting, cache devant) ; réglages du VOLET dérivés du schéma — lire, garder, remettre à zéro, faire naître un élément, deux routes JSON (`*_panel_settings`, `new_element_settings`, `make_panel_settings_views`)

- **Domicile** : `wama/common/utils/user_settings.py`
- **Module** : WAMA Common — Réglages UTILISATEUR par app, DURABLES en base (cache en lecture devant).
- **API publique** (18) :
  - `get_user_app_settings(user, app, defaults)` — Retourne le dict complet des réglages de ``user`` pour ``app``.
  - `get_user_app_setting(user, app, name, default=None)` — Lecture d'UN réglage.
  - `remembered_setting(user, app, name, default=None, domain=None)` — UN réglage retenu du volet, lu par son NOM — pour qui n'a pas le schéma en main (le curseur
  - `posed_settings(user, *, name=None, prefix=None) -> list` — Les réglages que ``user`` a POSÉS sous le nom ``name`` (ou dont le nom commence par
  - `setting_holders(app, name) -> list` — Les comptes qui ont POSÉ le réglage ``name`` de ``app`` — l'inverse de `posed_settings` :
  - `clear_user_app_settings(user, app, names)` — Retire les réglages `names` de ``user`` pour ``app`` : ils reprennent le défaut que
  - `remembered_values(user, app, params, *, key=None, extra=None, domain=None) -> dict` — {réglage: valeur} que ``user`` a POSÉS au volet de ``app`` — rien d'autre (aucun défaut).
  - `check_posted(user, app, params, post, *, key=None, extra=None, domain=None, context=None, inputs=None) -> None` — Lève `SettingsRefused` si ce qu'un volet ou un dépôt POSTE porte une valeur que le schéma ne
  - `read_panel_settings(user, app, params, *, key=None, extra=None, clean=None, domain=None) -> dict` — Les réglages du volet de ``user``, par NOM de param (ce que `WamaParams.render` attend),
  - `class replayed_gesture` — `with replayed_gesture(): …` — la vue appelée rejoue un geste pour un outil : le volet de
  - `save_panel_settings(user, app, params, data, *, key=None, extra=None, clean=None, domain=None, context=None, inputs=None) -> dict` — Garde comme préférences les réglages du volet présents dans `data` (par NOM), coercés par
  - `reset_panel_settings(user, app, params, *, key=None, extra=None, clean=None, domain=None) -> dict` — Remet le volet de ``user`` sur les défauts : ses préférences sont RETIRÉES (jamais
  - `input_proposals(params, inputs) -> dict` — `{réglage: {'value', 'note'}}` que les ENTRÉES proposent (`Param.default_from`, 2026-10-29) :
  - `inputs_by_port(app_id, *received) -> dict` — `{port: fichier}` des fichiers qu'un geste TIENT (dépôt, « Envoyer vers… », outil), chacun
  - `new_element_settings(user, app, params, model, *, post=None, context=None, key=None, extra=None, clean=None, options_field=None, preset=None, inputs=None, doma…` — Les colonnes de réglage d'un élément NAISSANT — il naît complet (`ROADMAP §23.2quater`),
  - `element_columns(values, model) -> dict` — `values` restreint aux colonnes concrètes de `model` — ce qu'un `objects.create(**…)`
  - `make_panel_settings_views(app, params, *, key=None, extra=None, clean=None, domain=None)` — Les deux vues JSON du volet — lecture (GET) et enregistrement (POST, JSON par NOM, clés
  - `save_user_app_settings(user, app, values, *, timeout=DEFAULT_TIMEOUT)` — Persiste chaque réglage fourni (en base, et en cache pour la lecture).

### Rétention des médias

Purge automatique des cards et du dossier temporaire au-delà de la durée qui vaut pour le compte — la sienne ou une règle imposée, préavis écoulé (FileField découverts)

- **Domicile** : `wama/common/services/retention.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Rétention des médias — purge automatique au-delà de la durée qui vaut pour le compte : son choix, ou celle qu'un administrateur lui impose, préavis écoulé (`accounts.limits`, qui porte la règle).
- **API publique** (10) :
  - `register_retention_model(label: str, *, path_lists=(), date: str=None, user: str=None)` — Déclare `label` à la rétention depuis le `ready()` de SON app — la forme d'une app GÉNÉRÉE,
  - `purge_element(obj)` — EFFACE une card et tout ce qu'elle porte — ses champs fichier, ses listes de chemins, les
  - `purge_expired_media(dry_run=False)` — Purge les médias expirés de tous les modèles enregistrés, par utilisateur (selon sa rétention).
  - `retention_days_by_user()` — {user_id: jours} de tous les utilisateurs à rétention FINIE (règle imposée comprise) — lu une
  - `retention_days_for(user)` — Rétention d'un utilisateur, en jours (règle imposée comprise) ; 0 = aucune.
  - `expirations_for(user, start, end)` — Médias de `user` qui EXPIRENT dans `[start, end)` : `[{app, model, id, expires_at}]`.
  - `purge_expired_temp(dry_run=False)` — Supprime, pour chaque utilisateur à durée finie, les fichiers de son dossier temporaire plus
  - `upcoming_temp_expirations(days_ahead)` — {user_id: n} des fichiers du temp qui seront supprimés dans <= days_ahead jours (pré-avis).
  - `upcoming_expirations(days_ahead)` — {user_id: [(model_label, count), ...]} des médias expirant dans <= days_ahead jours.
  - `expiring_rag_documents(user, days_ahead) -> list` — Les documents du RAG de `user` tirés de ce que la rétention supprimera d'ici `days_ahead`

### Sauvegarde & tirage

Moteur unique de miroir (modèles, base, médias, secrets) et restauration (`restore_backup`). 2026-10-27 : le tirage d'une perte PARTIELLE ne recopie que les fichiers absents (`keep_existing`, `--missing-only`) — un fichier modifié depuis la sauvegarde n'est plus remplacé par sa version ancienne ; 2026-10-28 : le tirage BORNÉ à ce que la base connaît encore (`keep`, `--known-only` : comptes réels, médiathèque, fichiers qu'une card hors compte de test référence) ; procédure : skill `restauration`

- **Domicile** : `wama/common/services/mirror_sync.py`
- **Module** : Miroir incrémental d'une arborescence locale vers un espace distant — brique COMMUNE.
- **API publique** (12) :
  - `resolve_remote_root(subdir: str, env_var: str | None=None) -> str` — Chemin de l'espace distant pour un domaine (`MODELS`, `DB`, `MEDIAS`…).
  - `remote_is_available(remote_path) -> bool` — L'espace distant est-il utilisable EN ÉCRITURE, sans effet de bord ?
  - `copy_file(source: Path, dest: Path) -> tuple[bool, float, str | None]` — PRIMITIVE DE COPIE UNIQUE du projet : crée les dossiers parents et copie.
  - `internal_link(path: Path, source_root: Path) -> str | None` — Valeur RELATIVE du lien si `path` est un lien symbolique vers un fichier situé DANS
  - `read_links_manifest(path: Path) -> dict`
  - `write_links_manifest(dest_root: Path, links: dict) -> None` — FUSIONNE `links` dans le manifeste de `dest_root` — cumulatif comme le reste de
  - `new_summary(remote_path) -> dict` — Squelette de compte rendu, partagé par les appelants pour publier un état initial
  - `mirror_tree(source_root, dest_root, *, overwrite: bool=False, exclude=None, dry_run: bool=False, progress_cb=None, on_file=None, progress_every: int=PROGRESS_E…` — Réplique `source_root` vers `dest_root` en conservant l'arborescence relative.
  - `purge_keep_latest(directory, pattern: str, keep: int) -> list[str]` — Ne conserve que les `keep` fichiers les plus récents de `directory` correspondant à
  - `remember_last_run(cache_key: str, state: str, payload: dict) -> dict` — Garde le bilan de la dernière exécution TERMINÉE (succès, partiel, échec), sans expiration.
  - `last_mirror_run(cache_key: str)` — Bilan de la dernière exécution terminée d'un miroir, ou None s'il n'a jamais tourné.
  - `run_mirror_job(runner, *, cache_key, task_id, label, ttl=24 * 3600)` — Exécute un miroir en publiant son avancement dans le cache — enveloppe COMMUNE aux

### Scènes de proximité (constellations 3D)

Une scène DÉCLARE ce qu'elle montre — couches, facteurs de distance pondérés (relationnel, catégoriel, numérique), sortes de groupes, mesures, textes — et UNE brique la monte : nœuds, sphères de verre qui enveloppent leurs membres, liens animés, volet de détail, curseurs, mode intégré. Déclarée par son domaine dans le `ready()` de son app ; une scène qui projette un registre (`registry`) donne à la page de ce registre son bouton « Constellation » (`scene_button`). Scènes : les utilisateurs (premier consommateur, son adresse gardée), les licences, les modèles ; une scène de la page commune est jouée chaque nuit (`common.scene.<clé>.ui`). La légende filtre ; les MAINS pilotent toute scène à la webcam — interface GLOBALE de la barre du haut (pointeur et pincement universels, ce qu'une page déclare en cible), MediaPipe dans le navigateur, modèle des gestes installé par la route

- **Domicile** : `wama/common/scenes.py` · **doc** : [docs/construction/ui/WAMA_SCENES_3D.md](../construction/ui/WAMA_SCENES_3D.md)
- **Module** : Les SCÈNES DE PROXIMITÉ (constellations 3D) — déclarées par leur domaine, montées par UNE brique.
- **API publique** (12) :
  - `class Scene`
  - `register_scene(scene: Scene) -> Scene` — Déclare une scène. Les incohérences se voient À LA DÉCLARATION, pas dans le navigateur.
  - `get_scene(key: str) -> Optional[Scene]`
  - `scene_for_registry(registry_key: str) -> Optional[Scene]` — La scène qui projette ce registre, s'il y en a une (bouton de l'en-tête de sa page).
  - `can_view(scene: Scene, user) -> bool`
  - `page_url(scene: Scene) -> str`
  - `openable_url(key: str, user) -> str` — L'adresse de la scène `key` si `user` peut l'OUVRIR, sinon '' — ce que lit une page qui
  - `data_url(scene: Scene) -> str`
  - `scene_data(scene: Scene, user) -> dict` — Le contrat de la scène, lu de sa source (`data`).
  - `scene_spec(scene: Scene) -> dict` — La déclaration, telle que la page la sert à la brique (`<script type="application/json">`).
  - `layer_token(name) -> str` — Le jeton CSS de la pastille d'une couche (`dot`, `glow`) : un nom de la palette de la scène
  - `page_context(scene: Scene, embed: bool) -> dict` — Le contexte du gabarit commun : la déclaration, et l'état de départ de chaque puce.

### Servir `/media/` sous la règle de lecture

`/media/` servi par WAMA quel que soit `DEBUG` : session exigée, chemin confiné, fichier servi si `readable_by` l'accepte (son arbre, administrateur, partage — entrée comprise), dérivé jugé sur son original, par morceaux, bac à sable html/svg ; `/static/` routé de même (2026-11-08, audit de sécurité — l'Alias Apache retiré)

- **Domicile** : `wama/common/utils/media_serving.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md §1.5bis](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Servir `/media/` et `/static/` sans dépendre de `DEBUG` — et `/media/` sous une RÈGLE de lecture.
- **API publique** (3) :
  - `media_judged_path(rel: str) -> str` — Le chemin sur lequel se juge la lecture de `rel` : l'original d'un fichier dérivé, sinon
  - `serve_media(request, path)` — `/media/<path>` — servi au compte qui a le droit de le lire, par morceaux si demandé.
  - `serve_static(request, path)` — `/static/<path>` — les fichiers collectés (`STATIC_ROOT`), quel que soit `DEBUG`.

### Servir un fichier par morceaux (HTTP Range)

Réponse 206 à une requête `Range` — ce qui rend un média seekable au-delà du déjà-téléchargé ; sert `/media/` (par `media_serving`) et la vidéo du cam_analyzer, dont la règle a été extraite (2026-10-15)

- **Domicile** : `wama/common/utils/ranged_response.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md §F3b](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : Servir un fichier PAR MORCEAUX (requêtes HTTP `Range`) — ce qui rend un média SEEKABLE.
- **API publique** (2) :
  - `parse_range(header: str, size: int)` — `(début, fin)` inclusifs d'un en-tête `Range` à UN intervalle, bornés à la taille ; None si
  - `ranged_file_response(request, path: str, content_type: str | None=None)` — La réponse qui sert `path` — son morceau (206) si la requête en demande un, sinon le

### Sonde média

Durée/codec/dimensions/pages d'un média pour les propriétés de card (via ffmpeg_utils) ; depuis le 2026-09-13, un OBJET 3D livre sa table des matières glTF sans décodage (`probe_object3d` : format, faces, rig, animations) sous la clé `attributes` — ce que la médiathèque pose à l'ingest sur la nature `object3d` (A′) ; un PDF, ses pages SANS couche texte (2026-10-29, `document_text.pages_without_text`, nature `document`). `INPUT_PROPERTIES` : ce qu'un réglage REPREND d'une entrée (`Param.default_from` — la durée, `needs_ocr`) avec la NOTE qui dit pourquoi ; lu à la naissance d'un élément (`user_settings.input_proposals`) et par la card (`common:api_media_probe`, fichier désigné OU téléversé ; `WamaApp.inputProposals`)

- **Domicile** : `wama/common/utils/media_probe.py` · **doc** : [docs/construction/suivi/ROADMAP.md §17ter](../construction/suivi/ROADMAP.md)
- **Module** : WAMA Common — Sonde média (durée / codec / dimensions / pages / entrées).
- **API publique** (11) :
  - `probe_audio(path: str) -> dict` — Sonde le premier flux audio d'un fichier.
  - `probe_video(path: str) -> dict` — Sonde le premier flux vidéo : codec • L×H • fps, + durée (stream puis format).
  - `probe_video_format(path: str, *, timeout: int=20) -> dict` — Ce que le NAVIGATEUR regarde du premier flux vidéo : `{container, codec, profile,
  - `probe_audio_format(path: str, *, timeout: int=20) -> dict` — Ce que le NAVIGATEUR regarde du premier flux audio : `{container, codec}`, ou {} (pas
  - `probe_audio_encoding(path: str) -> dict` — Ce qu'une CONVERSION doit garder du premier flux audio : `{codec, sample_rate, depth}`, ou
  - `content_nature(path) -> str` — La nature d'un fichier PRÉSENT, par son CONTENU là où l'extension ne tranche pas
  - `probe_object3d(path: str) -> dict` — Sonde d'un OBJET 3D (ROADMAP §17ter, trou 2) — ce que le fichier DÉCLARE, sans le décoder.
  - `probe_media(path: str) -> dict` — Sonde générique TOUS types (dispatch par extension).
  - `input_property(info: dict, name: str, path: str='')` — `{'value', 'note'}` de la propriété `name` sur la sonde `info` (`probe_media`) du fichier
  - `learn_duration(instance, path, field: str='duration', save: bool=True) -> float` — La durée du média `path` (son ou vidéo, par `probe_media`), posée sur le champ `field` de
  - `probe_media_cached(path: str, ttl: int=86400) -> dict` — `probe_media` avec cache Django par (chemin, mtime) — pour les endpoints à la requête

### Sources externes

Registre DÉCLARATIF de ce que WAMA joint au dehors : adresse, réglage qui la surcharge, variable portant la clé d'API, attribution exigée par la licence, et surtout la PORTÉE (service local ou Internet) — d'où le traitement du proxy est DÉRIVÉ au lieu d'être choisi à la main par chaque appelant. Ajouter une plateforme = une entrée. ⚠ Ne déclare JAMAIS le client : chaque source a sa forme (JSON authentifié, parquet, HTML scrapé), le parseur reste chez le consommateur. La CLÉ peut être celle de l'instance (`api_key_env`) ou celle de CHACUN, posée sur « Mes connexions » (`user_key`) : depuis le 2026-09-22 (décision de Fabien) les connecteurs de la médiathèque y sont déclarés (famille `media`) — adresse, proxy et sonde d'ici, clé de chaque utilisateur. Depuis le 2026-10-07 (décision de Fabien), la clé d'INSTANCE se pose par un admin sur la page « Sources externes » (`accounts.InstanceApiKey`, chiffrée) et prime sur le `.env`, qui reste le repli ; une source `shareable` (clés d'application : ILaaS) peut la PARTAGER avec les comptes sans clé — la clé personnelle prime toujours. Le champ de saisie est UNE brique (`WamaKeyField`) pour les deux pages. Une clé FACULTATIVE (`api_key_optional`, 2026-10-12 : le jeton de `github_api`) relève un quota sans rendre la source « non configurée » quand elle manque. La FORME des clés se déclare aussi (`api_key_prefix`, 2026-10-26, mesurée sur des clés réelles) : une clé tronquée est refusée au dépôt (`api_keys.key_shape_error`, dans `store_key`, le geste des deux écrans). Un service distant déclare la page de ses CONDITIONS D'USAGE (`terms_url`, 2026-11-15) : le service gère la licence des poids, WAMA tient ses conditions (audit des licences, page des sources). Une PLATEFORME de modèles déclare la fiche d'un modèle (`model_page`, 2026-10-22) : `model_platforms()` est le vocabulaire de `AIModel.platform_ref`, `model_page_url()` en rend la page (lien de card, validation du manifeste `model`), `hf_repo()` en tire le dépôt du Hub — la seule lecture du dépôt d'un modèle depuis le 2026-10-27 (`hf_id` ne se lit plus) ; un fournisseur distant se DIT par `remote_origin_label` — hébergement · fournisseur · coût — partout où il est nommé

- **Domicile** : `wama/common/external_sources.py` · **doc** : [docs/construction/suivi/PROJECT_STATUS.md](../construction/suivi/PROJECT_STATUS.md)
- **Module** : external_sources — registre DÉCLARATIF des sources externes joignables par WAMA.
- **API publique** (44) :
  - `cost_label(tier: str) -> str` — « gratuit (quota) », « facturé à l'usage », « abonnement » — '' pour un coût inconnu.
  - `remote_origin_label(source: str, cost_tier: str='') -> str` — LE libellé d'un modèle distant, calculé de ce qui est DÉCLARÉ : hébergement · fournisseur ·
  - `source_origin_label(source: str) -> str` — Où partent les données d'un FOURNISSEUR et ce qu'il coûte, sans son nom (que l'écran
  - `model_origin(model_key: str, execution: str='', cost_tier: str='') -> tuple` — `(clé, libellé, rang)` de l'ORIGINE d'un modèle — où son inférence a lieu.
  - `hosting_within(hosting: str, ceiling: str) -> bool` — `hosting` est-il admis par un profil plafonné à `ceiling` ?
  - `data_reuse_accepted(ceiling: str) -> bool` — Un profil plafonné à `ceiling` accepte-t-il qu'un hébergeur garde ou réutilise ses
  - `class Quota` — Une limite de débit DÉCLARÉE sur une source (`ExternalSource.quotas`) — lue par la brique
  - `class ExternalSource` — Une source externe : ce qu'elle est et comment on l'adresse — jamais comment on la lit.
  - `by_key() -> dict[str, ExternalSource]`
  - `model_platforms() -> dict[str, ExternalSource]` — Les PLATEFORMES de modèles, par préfixe de `AIModel.platform_ref` — les sources qui déclarent
  - `model_page_url(platform_ref: str) -> str | None` — L'adresse de la fiche publique d'un modèle, DÉRIVÉE de son `platform_ref`
  - `hf_repo(platform_ref) -> str` — Le dépôt du Hub (`org/nom`) qu'un `platform_ref` désigne, '' pour une autre plateforme.
  - `hf_platform_ref(repo) -> str` — Le `platform_ref` d'un dépôt du Hub (`org/nom` → `huggingface:org/nom`), '' sans dépôt.
  - `github_release_of(ref) -> tuple` — `owner/repo:tag` → (`owner/repo`, `tag`) ; ('', '') si la forme n'y est pas.
  - `github_platform_ref(ref) -> str` — `owner/repo:tag` → `github:owner/repo/releases/tag/<tag>` ('' si la forme n'y est pas).
  - `github_repo(platform_ref) -> str` — Le dépôt GitHub (`owner/repo`) qu'un `platform_ref` désigne — le dépôt seul
  - `github_ref_of_platform(platform_ref) -> str` — L'inverse : `github:owner/repo/releases/tag/<tag>` → `owner/repo:tag`, sinon ''.
  - `serves_many_tasks(key: str) -> bool` — La source `key` sert-elle des modèles de plusieurs tâches sous un même moteur, hors du
  - `llm_engine_inventory() -> dict` — {moteur: porteur} des fournisseurs LLM distants — un par source `llm` (2026-09-15).
  - `environment_source(key: str)` — La source du SERVICE d'un environnement secondaire (multi-venv, marche 7), DÉRIVÉE de
  - `added_mcp_servers() -> tuple` — Les serveurs MCP qu'un administrateur a ajoutés sur la page (2026-12-24, décision de Fabien) —
  - `added_mcp_server(key: str) -> ExternalSource | None`
  - `all_sources() -> tuple` — Ce à quoi CETTE instance se connecte : les sources déclarées et les serveurs MCP ajoutés.
  - `find(key: str) -> ExternalSource | None` — `get`, ou None pour une clé inconnue — pour une clé qui vient d'une requête.
  - `get(key: str) -> ExternalSource` — La source déclarée, ou celle qui se DÉRIVE : le service d'un environnement
  - `base_url(key: str) -> str` — Adresse EFFECTIVE : celle posée sur la page « Sources externes » (source déclarée
  - `address_origin(key: str) -> str` — D'où vient l'adresse : 'stored', 'setting', 'env', ou '' (défaut déclaré).
  - `stored_instance_address(key: str) -> str` — L'adresse posée en base pour `key` (`InstanceApiKey.base_url`), ou ''. Même lecture
  - `valid_address(text: str) -> str` — L'adresse saisie, normalisée (sans barre finale), ou '' si ce n'en est pas une :
  - `mcp_address_error(address: str) -> str` — Pourquoi `address` ne peut pas être celle d'un serveur MCP ajouté — '' si elle convient. Elle
  - `proxies_for(key: str)` — `proxies` à passer à `requests`, choisis d'après la PORTÉE déclarée.
  - `api_key(key: str) -> str` — Clé d'API de l'INSTANCE, ou '' — jamais une exception : une source sans clé se SKIPPE
  - `stored_instance_key(key: str) -> str` — La clé d'instance ENREGISTRÉE en base pour `key`, ou ''. Lue paresseusement : ce module
  - `api_key_origin(key: str) -> str` — D'où vient la clé d'instance : 'stored' (page Sources externes), 'env' (`.env`) ou ''.
  - `mcp_command(key: str) -> str` — La commande qui lance un serveur MCP externe (stdio), '' s'il n'en a pas de posée.
  - `is_configured(key: str) -> bool` — La source est-elle utilisable en l'état ? (clé posée si elle en exige une)
  - `attributions() -> tuple[str, ...]` — Attributions exigées par les licences des sources qui en portent une.
  - `effective_url(key: str) -> str` — Adresse EFFECTIVE d'une source — celle qu'on sonde et qu'on appelle. Pour Ollama, le
  - `probe(key: str, timeout: float=PROBE_TIMEOUT_S) -> dict` — Sonde UNE source : clé posée ? adresse joignable ? en combien de temps ?
  - `report_path()`
  - `probe_all(write: bool=False) -> dict` — Sonde TOUTES les sources déclarées, et écrit le rapport si demandé.
  - `probe_into_report(key: str) -> dict` — Sonde UNE source et range le relevé à sa place dans le dernier rapport (un serveur MCP qu'on
  - `drop_from_report(key: str) -> None` — Une source retirée ne se compte plus dans le dernier rapport.
  - `last_report() -> dict | None` — Le dernier rapport ÉCRIT, ou None — la page l'affiche sans jamais sonder elle-même.

### Taxonomie des natures & vocabulaire d'entrée

Source UNIQUE des natures de média (image/video/audio/document/archive/dataset/3d — `text` RETIRÉ le 2026-08-30, arbitrage §S2bis.6bis : les fichiers texte sont des documents, la saisie est le jeton de RÔLE `prompt`) : détecte la nature d'un nom de fichier (`category_of_path`, défaut 'document') et normalise un vocabulaire (`normalize_types`) ; un MONDE pousse ses extensions par `register_category_extensions` (dataset ← sonde wama_data), jamais en dur. Porte AUSSI la déclaration par app de ce qu'elle accepte — `input_types` (les natures) et `input_extensions` (les extensions) — d'où le manifeste tire `body.ports.inputs[].types` et `body.identity.input_extensions`, l'axe UX ses `accepts` de domaine, le gabarit généré son `accept=` de dropzone, et la vue générée sa dérivation de nature CONTRAINTE au vocabulaire déclaré

- **Domicile** : `wama/common/app_registry.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Common — Application Registry
- **API publique** (62) :
  - `register_category_extensions(category, extensions)` — Un MONDE déclare les extensions qu'il POSSÈDE pour une nature de `MEDIA_CATEGORIES`.
  - `media_extensions() -> dict` — Les extensions reconnues, PAR NATURE — `{nature: [ext…]}`, sans le point.
  - `category_of_path(path)` — Catégorie média ('image'|'video'|'audio'|'document'|'archive'|'dataset'|'3d'|'score') d'un chemin
  - `normalize_types(types)` — ['wav','image','srt'] → ['audio','image','document'] (catégories média + jetons de rôle,
  - `known_port_types()` — Vocabulaire ADMIS pour le type d'un port — natures média + jetons de rôle + types de DONNÉE.
  - `app_capabilities(app_id)` — Capacités déclarées d'une app = les drapeaux `conventions` d'APP_CATALOG, retournés à plat.
  - `app_supports_during_preview(app_id)` — True si l'app déclare la capacité de preview « pendant » : on OBSERVE le média de sortie
  - `studio_node_ports(app_id)` — Dérive les PORTS d'un nœud studio pour une app, métadonnée-driven :
  - `content_types(accept, app_id=None) -> list` — Les TYPES d'un port de CONTENU texte (`work_text`, 2026-11-26) : le type texte du Studio — il
  - `file_natures(port) -> list` — Les natures que le port prend en FICHIER : ses `types`, moins `prompt` — le type de sa
  - `typed_only(port) -> bool` — Le port ne se remplit que par une SAISIE : une consigne, ou un contenu texte que l'app ne
  - `file_ports_for(app_id, category) -> list` — Les ports FICHIER (travail, référence — jamais la consigne) de l'app qui acceptent la nature
  - `is_context_token(token) -> bool` — Le jeton est-il un CONTEXTE de card (`context`, `app_modes.INPUT_TYPES` : `context_document`,
  - `holds_several(port) -> bool` — Le port tient PLUSIEURS fichiers pour UN élément — un port `multi` qui n'est pas de travail
  - `app_model_capabilities(app_id) -> list` — Les capacités des modèles DE l'app — l'inventaire UNIQUE dont dérivent ses ports
  - `app_input_ports(app_id, domain=None)` — Ports d'entrée d'une app DÉRIVÉS DES CAPACITÉS DE SES MODÈLES — l'auto-adaptation.
  - `app_has_live_input(app_id) -> bool` — L'app capte-t-elle EN DIRECT (Speak) ? — le port `live` de la card d'entrée.
  - `app_instant_preview(app_id) -> bool` — L'app montre-t-elle son résultat PENDANT la frappe (le Translator « à la DeepL ») ?
  - `app_own_input_ports(app_id)` — Ports d'entrée que l'APP consomme elle-même — aucun modèle ne les déclare (2026-09-30).
  - `ports_for_domain(app_id, domain, ports)` — Les ports d'une card, restreints à un DOMAINE de l'app (2026-09-30, card v4 multi-domaine).
  - `app_ports_carried_elsewhere(app_id) -> dict` — Ports que la card d'ENTRÉE de l'app ne montre pas, parce qu'un AUTRE geste les porte —
  - `card_input_ports(app_id, domain=None) -> list` — Les ports que la card d'ENTRÉE de l'app montre — l'inventaire du Studio (`studio_node_ports`)
  - `output_for_domain(app_id, domain, output) -> dict` — La sortie d'un nœud, restreinte à un DOMAINE de l'app : les natures que son NOM dit
  - `node_ports(name)` — Les ports du NŒUD que nomme `name` (`app_modes.domain_names`) : une app — ses ports
  - `card_work_natures(app_id, domain) -> set` — Les natures que la card de ce DOMAINE prend en fichier de TRAVAIL — ses ports de travail qui
  - `is_content_token(token) -> bool` — Le jeton est-il un CONTENU texte — un texte que l'app TRAITE (`kind: 'text'`, rôle
  - `is_text_port(port) -> bool` — Le port porte un TEXTE — une consigne (groupe `prompt`) ou un contenu à traiter (jeton de
  - `principal_text_port(ports) -> str` — L'id du port TEXTE principal d'une card : la cellule de saisie, l'entrée « texte » d'un nœud
  - `entry_form(ports) -> dict` — La FORME D'ENTRÉE d'une card, DÉDUITE de l'obligation que chaque port porte (2026-10-19).
  - `principal_entry(ports) -> dict` — L'ENTRÉE PRINCIPALE d'un nœud du Studio, tirée de la forme d'entrée (`entry_form`) :
  - `app_result_ports(app_id)` — Entrées que l'APP consomme elle-même autour du résultat — jamais un modèle.
  - `world_label(world: str) -> str` — Libellé d'un monde ; le nom brut si le monde est inconnu (jamais une chaîne vide).
  - `register_app_world(app_id: str, world: str) -> None` — Déclare le monde d'une app hors catalogue. Refuse un monde hors vocabulaire, et refuse
  - `register_surface(app_id: str, *, world: str, label: str, url_name: str, icon: str, description: str='', color: str | None=None, nav_hide: bool=False, order: in…` — Déclare la PAGE d'une app hors catalogue : son monde et son identité (libellé, route,
  - `register_pageless_tool(app_id: str, *, world: str, label: str, icon: str, probe: str, description: str='', receives_designations: bool=False) -> None` — Déclare un outil gardé SANS PAGE : son monde et son identité. Idempotent, comme
  - `pageless_tools() -> list` — Les outils sans page déclarés (copies), par libellé.
  - `pageless_tool_for(app: str) -> dict | None` — L'outil sans page `app`, ou None — le pendant de `surface_for`.
  - `declared_identity(app: str) -> dict | None` — L'identité DÉCLARÉE d'une app hors catalogue (libellé, monde, description…) : sa surface,
  - `app_identity(app: str) -> dict` — L'IDENTITÉ d'une app, quelle que soit sa façon de se déclarer — `{'app', 'declared',
  - `register_account_page(key: str, *, section: str, label: str, icon: str, access: str, url_name: str='', surface: str='', tone: str='', color: str='', order: int…` — Déclare une page du COMPTE. Idempotent, comme `register_surface`.
  - `account_pages() -> list` — Les pages du compte déclarées (copies), dans l'ordre du menu : section, rang, libellé.
  - `account_page_of(url_name: str) -> dict | None` — La page du compte que sert la route `url_name` (`'common:licenses_catalog'`), ou None.
  - `surfaces(world: str | None=None) -> list` — Surfaces déclarées (copies), d'un monde ou de tous, dans l'ordre de leur section.
  - `has_app_page(app: str) -> bool` — La page de `app` est-elle une PAGE D'APP (`common/app_modern_base.html`, ses onglets) ? Toute
  - `surface_for(app: str) -> dict | None` — Surface d'une app déclarée hors `APP_CATALOG` — Lab, Studio, Médiathèque —, ou None. Le
  - `app_media_folders(app_id: str) -> tuple` — Dossiers qu'une app montre dans l'explorateur de fichiers : `((sous-dossier, libellé), …)`.
  - `derive_category(entry) -> str` — Catégorie DÉRIVÉE des types déclarés — la déclaration explicite prime, la dérivation
  - `get_app_groups() -> list` — Sections de TOUT ce qui se montre groupé — menu Applications, accueil, `/apps/` : UNE
  - `app_world(app_id: str) -> str | None` — Monde DÉCLARÉ d'une app — `media | data | lab | transverse`, le vocabulaire de
  - `accepts_file(app_name: str, filename: str) -> bool` — Le serveur prend-il ce fichier pour cette app ? — les extensions DÉCLARÉES
  - `declared_extensions(app_name: str) -> list` — Les extensions que l'app DÉCLARE (`input_extensions`), sans point et triées — la forme que
  - `extensions_by_nature(app_name: str) -> list` — Les extensions DÉCLARÉES d'une app rangées par NATURE (`category_of_path`), dans l'ordre de
  - `port_accept(app_name: str, types) -> str` — L'attribut `accept` d'un PORT d'entrée — ce que la tuile Importer propose.
  - `accept_for_types(declared, types) -> str` — Le cœur de `port_accept`, sur une liste d'extensions DONNÉE — pour le générateur, qui
  - `port_takes(app_name: str, types, filename: str) -> bool` — Le serveur prend-il ce fichier par ce PORT ? — la liste même que la card propose
  - `get_app_extensions_for_filemanager() -> dict` — Returns a dict suitable for FileManager JS APP_EXTENSIONS:
  - `world_color(world: str) -> str` — Couleur de RÉFÉRENCE d'un monde — celle d'une surface hors catalogue sans couleur
  - `measured_adoption(mechanism: str) -> dict` — Ce que la grille MESURÉE dit d'un mécanisme : les critères qui le vérifient
  - `combined_state(states) -> object` — Plusieurs états mesurés en un : True s'ils sont tous verts, 'partial' si une partie l'est,
  - `sandbox_conformity(report: dict) -> dict` — Mesure des jumelles bac à sable, chacune avec l'écart à SA source (`report['apps']`).
  - `measure_and_write_conformity() -> dict` — Mesure les 10 apps (conformity_checker.run_checks) et ÉCRIT le rapport JSON.
  - `get_conformity_summary() -> dict` — Returns per-app conformity score:

### Taxonomie des types de donnée

Vocabulaire commun des sources et des fonctions : sous-typage + compatibilité de ports. `segments` y est LE type « portion de temps bornée » (situation, état, section)

- **Domicile** : `wama/common/catalog/data_types.py` · **doc** : [docs/construction/mondes/WAMA_DATA_FUNCTION_CARDS.md §3](../construction/mondes/WAMA_DATA_FUNCTION_CARDS.md)
- **Module** : Taxonomie des TYPES DE DONNÉE de WAMA Data (pendant de `MEDIA_CATEGORIES` côté média).
- **API publique** (6) :
  - `class DataType` — Constantes de type de donnée (valeurs stables, utilisées dans les PortSpec).
  - `known_types() -> set` — Les valeurs de `DataType` — le vocabulaire des types de DONNÉE, en un seul endroit.
  - `normalize_type(data_type)` — Ramène une valeur éventuellement héritée au vocabulaire courant. Idempotent.
  - `ancestors(data_type)` — Ensemble des super-types (transitif), y compris le type lui-même.
  - `is_compatible(produced, expected)` — Une sortie de type `produced` peut alimenter une entrée attendant `expected`
  - `class TypedFrame` — Une donnée typée = un `pandas.DataFrame` + son `data_type` + méta optionnelles.

### Une partition au téléchargement : PDF, MusicXML, MIDI, ABC

L'ABC est le format de TRAVAIL de WAMA ; ce qu'on emporte est un PDF à lire, un MusicXML pour un éditeur de partitions, un MIDI pour un séquenceur (2026-12-02, Fabien : « il faut aussi pouvoir télécharger le pdf lisible »). `is_score` le dit de l'extension, aucun nom d'app : sortie d'étape, contenu choisi d'un lot, résultat déclaré et outil de l'assistant passent par `render_score` / `render_abc`. Rien n'est stocké, la version corrigée est celle qu'on reçoit ; le PDF est la gravure de la page (`WamaScorePlayer.printable`) imprimée par `page_pdf.html_pdf`

- **Domicile** : `wama/common/utils/score_export.py` · **doc** : [docs/construction/architecture/WAMA_APP_CONVENTIONS.md](../construction/architecture/WAMA_APP_CONVENTIONS.md)
- **Module** : Une partition rendue dans un format qu'on peut EMPORTER (2026-12-02, décision de Fabien : « OK avec ta proposition » — MIDI et MusicXML — « mais il faut aussi pouvoir télécharger le pdf lisible »).
- **API publique** (6) :
  - `is_score(name) -> bool` — `name` est-il une partition (`SCORE_EXTENSIONS`, la déclaration unique) ?
  - `abc_to_musicxml(abc: str) -> str` — Le document MusicXML de la partition ABC. Lève `ValueError` quand rien n'en sort.
  - `abc_to_pdf(abc: str, title: str='') -> bytes` — Le PDF A4 de la partition ABC. Lève `ValueError` (partition vide) ou `RuntimeError` (aucun
  - `render_score(path, fmt: str, title: str='') -> tuple` — `(extension, octets)` de la partition `path` au format `fmt` (`SCORE_FORMATS`). Lève
  - `render_abc(abc: str, fmt: str, title: str='') -> tuple` — `(extension, octets)` d'une partition ABC déjà lue — la partition d'un LOT, assemblée.
  - `rendered_or_none(path, fmt: str, title: str='')` — `render_score`, ou None en le journalisant : une archive ou un ⬇ ne tombe pas en erreur pour

### Unités d'affichage

Moteur UNIQUE de conversion d'unités pour la PRÉSENTATION (pint) : la donnée reste dans SON unité (`WamaVariables.unit`, `ParamSpec.unit`), la préférence utilisateur (métrique/impérial) ne convertit qu'à l'écran — résolution par DIMENSION, une unité inconnue reste affichable — et un export qui convertit doit le DIRE. Un trou de donnée traverse en trou (None), jamais en valeur

- **Domicile** : `wama/common/utils/units.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §10 D27](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : Unit display conversion — the single engine behind D27 (`WAMA_DATA_WORLD.md §10`).
- **API publique** (5) :
  - `registry()` — The process-wide pint registry — built once (instantiation costs ~100 ms).
  - `convert(value: Any, source: str, target: str) -> Optional[float]` — One value from `source` to `target` unit — offset units (°C → °F) included.
  - `convert_series(values: Sequence[Any], source: str, target: str) -> List[Optional[float]]` — A whole column, hole-preserving. The presentation layer decimates before converting.
  - `display_unit(source: str, system: str='metric') -> str` — The unit to DISPLAY a value in, given the user's preferred unit system.
  - `render(value: Any, source: str, system: str='metric', precision: int=4) -> str` — Presentation string in the preferred system — `render(30, 'km/h', 'imperial')` → '18.64 mph'.

### Utilitaires vidéo

Extraction audio des vidéos + téléchargement YouTube/yt-dlp

- **Domicile** : `wama/common/utils/video_utils.py`
- **Module** : WAMA Common - Video & YouTube Utilities Extraction audio depuis vidéos et téléchargement YouTube
- **API publique** (9) :
  - `get_ffprobe_path()` — DÉLÈGUE à la brique ffmpeg_utils (cf. _get_ffmpeg_path).
  - `get_media_info(file_path: str) -> dict` — Extract metadata from an image or video file.
  - `upload_media_from_url(url, output_path, *, with_title=False)` — Download a media file from a URL using yt_dlp (with robust options) or direct HTTP.
  - `extract_audio_from_video(video_path: str, output_audio_path: Optional[str]=None) -> str` — Extrait l'audio d'un fichier vidéo.
  - `download_youtube_audio(youtube_url: str, output_dir: str) -> Tuple[str, str]` — Télécharge l'audio d'une vidéo YouTube.
  - `is_video_file(filename: str) -> bool` — Vérifie si un fichier est une vidéo basé sur son extension.
  - `is_audio_file(filename: str) -> bool` — Vérifie si un fichier est un audio basé sur son extension.
  - `is_image_file(filename: str) -> bool` — Vérifie si un fichier est une image basé sur son extension.
  - `convert_video_to_web_compatible(input_path: str, output_path: Optional[str]=None) -> str` — Convertit une vidéo en format compatible web (H.264/AAC dans conteneur MP4).

### View-model d'exploration (WAMA Data)

Une VUE déclare ce qu'on regarde — flux, fenêtre, résolution, colonnes dérivées — et rien de plus : sérialisable en JSON, donc rejouable et diffable, et on persiste ELLE plutôt que les valeurs (une colonne matérialisée se périme sans le dire). Rend EXÉCUTABLE la règle « une nouvelle table SSI la clé temporelle change » en la DÉRIVANT de la `FunctionCategory` : ajouter une fonction au catalogue la range du bon côté sans toucher le view-model. La séparation tables/annexes rend la règle visible à l'écran au lieu d'avoir à l'expliquer. `plot` la rend TRAÇABLE (2026-12-25) : la fenêtre de chaque flux, échantillons réels s'ils tiennent, sinon minimum et maximum réels par tranche — jamais une moyenne ; servie par `/data/window/`, dessinée par la brique `timeseries_chart`

- **Domicile** : `wama_data/view.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.4, §9quater.7](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : Le VIEW-MODEL de l'Explorer — une DÉCLARATION de ce qu'on regarde.
- **API publique** (9) :
  - `class Track` — Un flux regardé, et les CHAMPS qu'on en montre. `fields` vide = tous.
  - `class Window` — Ce qu'on regarde du temps, ET à quelle résolution.
  - `class DerivedColumn` — Un calcul DÉCLARÉ sur un flux — pas son résultat.
  - `class View` — CE QU'ON REGARDE — sérialisable, donc rejouable, diffable, et entrant dans un manifeste.
  - `from_dict(raw: Mapping[str, Any]) -> View` — Reconstruit une vue depuis sa forme sérialisée. Valide comme à la construction.
  - `validate(view: View, ref: TemporalReferential) -> None` — Refuse une vue qui ne s'appliquera pas, EN LE DISANT — avant tout calcul.
  - `class Result` — Ce qu'une vue produit : les tables regardées, et celles que les calculs ont fait naître.
  - `apply(view: View, ref: TemporalReferential) -> Result` — Calcule ce que la vue déclare. **Ne persiste RIEN** (§9quater.5).
  - `plot(view: View, path) -> Dict[str, Any]` — Ce que la vue montre d'un fichier, en COURBES : `{tracks: {flux: donnée}, span, window}`.

### Visibilité et portée

Privé / unité / public : filtrage des lectures, mutations inchangées. Depuis le 2026-10-18 (`ROADMAP §29` étape 3), les éléments d'un CATALOGUE aussi : `catalogue_visible_q` (système et publics pour tous, les siens, sa portée ; tout pour l'admin), dont le premier porteur est `AIModel` — la provenance naît au geste d'installation, et `accessible(user, 'model', clé)` la lit sur la ligne. Depuis le 2026-10-19 (étape 4) : `UserFunction` par le même filtre, une fonction du CODE par l'app qui la porte (`Registry.element_app`, `function_catalog.accessible_specs`), et `StudioPipeline` porté comme une card (`listable_by`, `owned_or_404`). Depuis le 2026-12-08, leurs gestes d'auteur (partager, retirer) passent par le geste commun (`registry_gestures`) : `services/user_functions` et `studio/services/user_pipelines`

- **Domicile** : `wama/common/models.py` · **doc** : [docs/construction/exploitation/PROFILES_PERMISSIONS.md](../construction/exploitation/PROFILES_PERMISSIONS.md)
- **Module** : Briques de modèles COMMUNES (cf. BATCH_MODEL_AUDIT.md).
- **API publique** (68) :
  - `job_status_values() -> list` — Les VALEURS des cinq états de FILE, dans l'ordre du vocabulaire.
  - `normalize_job_status(value) -> str` — Un état QUELCONQUE (base, JSON, littéral d'app) → le vocabulaire commun.
  - `class ProcessingTimeMixin(models.Model)` — Durée RÉELLE de traitement, en secondes. Le worker la CALCULE déjà (il la passe au learner
  - `class MediaDurationMixin` — `duration_display` d'un élément qui porte la durée de son média en secondes (`duration`) :
  - `class NativeOutputsMixin(models.Model)` — Les fichiers D'ORIGINE d'une card dont les réglages de sortie transforment le rendu
  - `class KeptOutputsMixin(models.Model)` — Les fichiers des VERSIONS d'une card — ses sorties telles qu'une version les a gardées, pour
  - `class DerivedCardMixin(models.Model)` — Une card NÉE d'une autre — un résultat d'une card devenu l'entrée d'une card sœur, dans le
  - `class QueueOrderMixin(models.Model)` — Position MANUELLE de l'entrée dans la file (CARD_DESIGN §3bis — manipulation directe).
  - `class BatchMixin` — Sémantique + cycle de fichiers communs aux modèles Batch (tout est batch ; unitaire = card unique).
  - `class OrgUnit(models.Model)` — Unité organisationnelle = nœud de l'arbre institut/université → département →
  - `class Project(models.Model)` — Projet de recherche = groupe de collaboration EXPLICITE qui peut TRAVERSER l'arbre
  - `class ProjectMembership(models.Model)` — Adhésion d'un utilisateur à un projet, avec son rôle et son org (traçabilité
  - `user_projects(user)` — Ids des projets dont l'utilisateur est membre (tous rôles).
  - `user_scope_org_ids(user)` — Ensemble des OrgUnit ids « couvrant » l'utilisateur : ses unités de rattachement
  - `profile_org_codes(prof)` — Le code d'annuaire qui RATTACHE un profil : son unité PRINCIPALE, et elle seule — la règle
  - `class ElementPreference(models.Model)` — ABONNEMENT d'un utilisateur à un élément de catalogue (app, modèle, fonction, skill…).
  - `class UserAppSetting(models.Model)` — RÉGLAGE GLOBAL d'un utilisateur pour une app — DURABLE (brique `utils/user_settings.py`).
  - `class Notification(models.Model)` — Notification DANS WAMA — la brique de `WAMA_COLLABORATION.md §2.3` : destinataire, type
  - `class ScopedVisibility(models.Model)` — Mixin ABSTRAIT : visibilité par scope (privé / PROJET / unité org / public).
  - `owner_field_of(model) -> str` — Le champ qui nomme le PROPRIÉTAIRE d'un élément partageable : `user` pour un élément de travail
  - `owner_id_of(obj)` — L'identifiant du propriétaire de `obj` (`owner_field_of`), None pour un élément système.
  - `scoped_visible_q(user, owner_field='user', model=None)` — `Q` filtrant les objets ScopedVisibility visibles pour `user` : les siens + les
  - `scope_branches(user, owner_field='user', model=None) -> dict` — Les BRANCHES du filtre commun, une par niveau — `public`, `owner` (les siens), `unit`,
  - `catalogue_visible_q(user, owner_field='owner', model=None)` — `Q` des éléments d'un CATALOGUE (modèles, puis librairies, fonctions…) que `user` voit
  - `scope_ids(obj) -> tuple` — `(id d'unité, id de projet)` de la portée d'une ligne, `None` pour l'absent — un code qu'aucune
  - `scope_values(model, unit_id=None, project_id=None) -> dict` — Les champs à ÉCRIRE pour poser la portée `(unit_id, project_id)` sur une ligne de `model` :
  - `scope_relations(model) -> list` — Les champs de portée d'un modèle qu'un `select_related` peut suivre (aucun sur un manifeste).
  - `class ShareConsent(models.Model)` — Le CONSENTEMENT donné en partageant un élément qui porte une PERSONNE — et son retrait.
  - `class ReceivedEntry(models.Model)` — Le RANGEMENT, chez le destinataire, d'une entrée de file qu'on lui a partagée (2026-10-02).
  - `class ObjectGrant(models.Model)` — Un DROIT sur une instance — et la DEMANDE de ce droit : la même ligne (2026-10-03).
  - `class ReleasedFile(models.Model)` — Un fichier que plus aucune card n'appelle — GARDÉ, l'utilisateur prévenu (2026-09-30).
  - `class LightenedInput(models.Model)` — Une ENTRÉE de card dont la copie n'est plus dans WAMA, mais dans le dossier connecté (2026-12-04) —
  - `class PromptScoped(models.Model)` — Modèle portant un prompt utilisateur TRAITÉ par la PromptPipeline (enrichissement).
  - `class ScopedQuerySet(models.QuerySet)` — QuerySet des modèles `ScopedVisibility` : expose `visible_to(user)`.
  - `class ScopedManager(models.Manager.from_queryset(ScopedQuerySet))` — Manager par défaut des modèles partageables.
  - `class UserFunction(ScopedVisibility)` — Fonction de traitement CRÉÉE PAR UN UTILISATEUR (WAMA Data), stockée en BDD, avec
  - `class UserTheme(ScopedVisibility)` — Un thème tiré d'une CHARTE graphique (PDF) — pour un labo, une équipe, un établissement
  - `class PageLayout(ScopedVisibility)` — L'AGENCEMENT d'une page (`WAMA_VOLETS §3-ter`, décidé le 2026-12-06 par Fabien : le niveau
  - `class Binder(ScopedVisibility)` — Un CLASSEUR (`WAMA_COLLABORATION §4.9`, décisions de Fabien des 2026-12-21 et 2026-12-24) : il
  - `class BinderEntry(models.Model)` — L'APPARTENANCE d'un élément à un classeur — un lien, jamais un stockage ni un droit : classer
  - `class PromptSkill(ScopedVisibility)` — Un SKILL de prompt qui a un AUTEUR (`ROADMAP §29`, décision de Fabien du 2026-10-20 :
  - `class Pronunciation(ScopedVisibility)` — Comment la VOIX dit un terme — une entrée du lexique de prononciation qui a un AUTEUR
  - `class Manifest(models.Model)` — Store des MANIFESTES (union discriminée par `manifest_kind`) — cf. WAMA_MANIFEST_SPEC.md.
  - `class Library(models.Model)` — Registre des librairies externes — **NÉ de la projection** du manifeste `library`.
  - `class RunOutcome(models.Model)` — Journal des FAITS observés sur un résultat produit — préalable de toute auto-amélioration
  - `class ItemRevision(models.Model)` — Une RÉVISION d'un élément : la trace de l'état que lui a donné un résultat produit — marche 8a
  - `class ProcessRun(models.Model)` — La LIGNE D'EXÉCUTION d'un process : « tel process, pour telle card, dans tel état » —
  - `class BatchSettings(models.Model)` — Les réglages de RÉFÉRENCE d'un lot — ce que la card mère tient (`MODES_QUEUE_UX §5ter`,
  - `class BatchLabel(models.Model)` — Le NOM qu'un utilisateur donne à un lot (2026-10-19, demande de Fabien) — il prime sur le
  - `class BatchActivity(models.Model)` — Les cards qu'un LOT laisse de côté — ses membres DÉSACTIVÉS (2026-12-20, décision de Fabien :
  - `class PipelineExtension(models.Model)` — Ce qu'une CARD AJOUTE à son pipeline déclaré — `WAMA_APP_GENERATION_ROUTE §10.6` 3.2bis,
  - `class SettingTrack(models.Model)` — La PISTE d'un réglage d'une card : ses IMAGES CLÉS (`WAMA_APP_GENERATION_ROUTE §10.7.15` ①,
  - `class CardGesture(models.Model)` — Un GESTE de l'HISTORIQUE d'une card (`WAMA_COLLABORATION §7.0bis`, décisions de Fabien du
  - `class ResultEvaluation(models.Model)` — La MESURE d'un résultat contre sa référence — chaînon ⑥ de `WAMA_QUALITE.md §5`, et la matière
  - `class TextProposal(models.Model)` — Une PROPOSITION de modification d'un texte : un passage, ce qui le remplacerait, pourquoi — la
  - `class ScheduledAction(models.Model)` — Une action PROGRAMMÉE — le QUAND du calendrier, la seule table neuve de son plan
  - `class CalendarFeed(models.Model)` — Jeton d'ABONNEMENT au calendrier `.ics` d'un utilisateur (`WAMA_MEMORY §9bis.1`).
  - `class Embedded(models.Model)` — Socle vectoriel commun au souvenir et au fragment. ABSTRAIT — aucune table.
  - `class MemoryItem(Embedded, ScopedVisibility)` — LE SOUVENIR — un fait, un événement ou une procédure. NON re-dérivable.
  - `class RagChunk(Embedded, ScopedVisibility)` — LE FRAGMENT — un morceau d'un document source. RE-DÉRIVABLE : la source fait foi, donc une
  - `class RagDocument(ScopedVisibility)` — UN document du RAG de son auteur — l'ANCRE de son partage (2026-12-01).
  - `class MediaVector(models.Model)` — Le vecteur d'UNE image portée par un élément de file — la recherche de la file par CONTENU
  - `class Conversation(ScopedVisibility)` — Un fil de dialogue avec l'assistant, quelle que soit la surface qui le porte.
  - `class ConversationTurn(models.Model)` — Un tour de conversation — ce que l'utilisateur a dit, ou ce que l'assistant a répondu.
  - `class InputProvenance(models.Model)` — D'OÙ vient le fichier d'entrée d'un élément — le LIEN qui manquait.
  - `class LineageLink(models.Model)` — La FILIATION : « ceci est issu de cela », écrit au geste qui le produit (`ROUTE §10.7.17`,
  - `element_input_upload_to(instance, filename)` — Où se range un fichier TÉLÉVERSÉ sur un port sans colonne : le dossier d'entrée de l'app de
  - `class ElementInput(models.Model)` — La VALEUR d'un port d'entrée d'une card, quand aucune colonne ne la garde — la table commune

### Voix de référence (médiathèque) et voix de clonage

LA brique TTS des voix : `speaker_wav_for` (décidée par la CAPACITÉ du moteur, jamais par un nom de moteur, et qui TRANSMET la langue depuis le 2026-09-27), `resolve_speaker_wav` (sa_/ua_/cv_/nom d'avant), `default_voice_for_language` (« Voix par défaut » = la voix de référence de la LANGUE choisie, dans l'ordre du menu ; sans elle c'était un clip anglophone quelle que soit la langue), `describe_voice`, `voice_reference_groups` (optgroups dérivés d'une REQUÊTE sur `SystemAsset(voice)` + `attributes`), `ingest_voice_file` (le seul point d'entrée, ingest initial ET téléchargements). Les voix VIVENT en médiathèque depuis le 2026-09-13 (28 versées, dossier `voice_references/` retiré) ; le service TTS ne résout plus rien. Quatre consommateurs : synthesizer, avatarizer, `voice_options` (menus), assistant. Depuis le 2026-10-28, les voix PROPRES d'un moteur (Phonon, Kokoro, Bark — `TTSBackend.VOICES`, portées par le catalogue) : un groupe par jeu de modèles qui les nomment (`engine_voice_groups`, `data-models`), jugées dans les DEUX sens par une règle commune du navigateur (`WamaModelCaps.voiceFits` : sous un modèle, ses voix ; une voix choisie grise les autres modèles, `WamaInputMatch.voiceSlot`), et portées au tirage « auto » (`voice_draw_constraint`, clé `voice` d'`options_resolution` — lancement et prévision) ; et la voix de l'ASSISTANT — modèle choisi ou tiré « auto », le plus rapide en temps réel sauf voix choisie (`assistant_voice`)

- **Domicile** : `wama/common/tts/voice_refs.py` · **doc** : [docs/construction/exploitation/MEDIA_STORAGE_TIERING.md §9.4](../construction/exploitation/MEDIA_STORAGE_TIERING.md)
- **Module** : Voix de RÉFÉRENCE — la brique COMMUNE : résolution d'un preset en fichier, groupes du menu, libellés, téléchargement. Les voix VIVENT EN MÉDIATHÈQUE (`SystemAsset(asset_type='voice')`, `media_library/system/`) depuis le 2026-09-13 — plan `MEDIA_STORAGE_TIERING §9.4`.
- **API publique** (17) :
  - `attributes_from_voice_id(voice_id: str) -> Dict` — Les `attributes` (nature `voice`) qu'un identifiant de preset PORTE.
  - `voice_reference_groups() -> List[Dict]` — Les optgroups du menu « voix de référence », DÉRIVÉS de la médiathèque :
  - `readable_voice_assets(user)` — Les voix de médiathèque qu'un utilisateur a le DROIT d'employer : les SIENNES **et celles
  - `default_voice_for_language(language: str) -> Optional[str]` — L'id (`sa_<pk>`) de la voix de RÉFÉRENCE d'une langue — ce que « Voix par défaut » veut
  - `class VoiceUnavailable(ValueError)` — La voix CHOISIE (`sa_<id>`, `ua_<id>`) ne peut plus être employée : supprimée, retirée
  - `resolve_speaker_wav(voice_preset: str, user=None, language: str='') -> Optional[str]` — Résout un voice_preset en chemin `speaker_wav` (audio de référence) pour le CLONAGE
  - `is_cloned_voice(voice_preset: str) -> bool` — Cette voix est-elle un CLONAGE (`ua_<id>`, voix de la médiathèque d'un utilisateur) ?
  - `is_reference_voice(voice_preset: str) -> bool` — Cette voix est-elle un ENREGISTREMENT que seul un moteur qui clone sait dire — une voix de la
  - `models_naming_voice(voice_preset: str) -> List[str]` — Les clés des modèles dont les voix PROPRES comptent `voice_preset` (`capabilities.voices`,
  - `voice_draw_constraint(voice_preset: str) -> Dict` — Ce qu'une voix CHOISIE impose au tirage « auto » (2026-10-28) — `{}` quand elle n'impose
  - `model_supports_cloning(model_key: str) -> Optional[bool]` — Le moteur du modèle `model_key` CLONE-t-il ? — `True`/`False` si quelque chose le dit,
  - `speaker_wav_for(model_key: str, voice_preset: str, user=None, reference_path: Optional[str]=None, language: str='') -> Optional[str]` — LA porte des workers et des aperçus : le `speaker_wav` à passer au service TTS.
  - `ingest_voice_file(name: str, path, *, source_url: str='', license: str='', description: str='', replace: bool=False)` — Verse UN fichier de voix dans la médiathèque comme `SystemAsset(voice)` nommé `name`,
  - `estimate_voice_gender(path) -> str` — Le genre que la voix d'un FICHIER fait entendre ('male' / 'female'), '' si la mesure ne
  - `needs_voice_download() -> bool` — Vrai si une voix du catalogue n'est pas (encore) en médiathèque.
  - `download_missing_voice_refs(force: bool=False, names=None) -> Dict[str, str]` — Télécharge les voix de référence manquantes et les VERSE en médiathèque.
  - `describe_voice(preset_value: str, user=None) -> str` — Le libellé d'une valeur de `voice_preset`, quelle que soit sa forme — pour AFFICHER

### Écrivain de conteneur (WAMA Data)

UN MOTEUR, N SCHÉMAS — le pendant exact du registre de lecteurs, et le premier code du monde Data qui ÉCRIVE du SQLite (0 `INSERT` dans tout le monde avant lui). Le moteur tient la transaction, les tranches, l'indexation temporelle et la conversion des valeurs ; un schéma ne décide que des NOMS et du CATALOGUE — c'est ce qui garantit que `.wdat` (natif, D3) et `.trip` (compatibilité BIND) se comportent pareil là où ils le doivent. Écrit d'abord un `.partiel` puis renomme : un conteneur à moitié rempli s'ouvrirait normalement en mentant sur son contenu. ⚠ CE QUE LE SCHÉMA CIBLE NE SAIT PAS PORTER EST COMPTÉ, pas tu (`Rapport.pertes`) — une conversion qui appauvrit en silence fait croire à un aller-retour fidèle. La compatibilité est attestée par CONTRE-ÉPREUVE : ce que WAMA écrit, le lecteur `.trip` — écrit contre le format de l'autre, sans rien savoir de l'écrivain — le relit

- **Domicile** : `wama_data/containers/__init__.py` · **doc** : [docs/construction/mondes/WAMA_DATA_WORLD.md §9quater.2, §9duodecies](../construction/mondes/WAMA_DATA_WORLD.md)
- **Module** : ÉCRIVAIN DE CONTENEUR — un moteur, N schémas. Le pendant exact de `sources/` (un moteur, N lecteurs).
- **API publique** (12) :
  - `class Context` — Ce qui accompagne les flux dans le conteneur — le catalogue non temporel.
  - `class Entry` — Un flux PRÊT à écrire : sa table, ses colonnes de temps, ses colonnes de données.
  - `class Report` — Ce que l'écriture a produit — et ce qu'elle a **perdu**.
  - `class ContainerSchema` — Un format de conteneur. À sous-classer, puis à enregistrer via `register_schema`.
  - `register_schema(schema: ContainerSchema) -> ContainerSchema`
  - `available_schemas() -> List[str]`
  - `writable_extensions() -> List[str]`
  - `schema_for(target) -> Optional[ContainerSchema]` — Le schéma désigné par un nom de format **ou** par l'extension d'un chemin.
  - `schema_modules() -> List[str]` — Modules de schéma du paquet — **DÉCOUVERTS, jamais cités** (G1, cf. `sources.reader_modules`).
  - `ident(name: str) -> str` — Identifiant SQL cité. Un nom de colonne vient de la DONNÉE : il ne doit jamais atterrir tel
  - `sql_value(v: Any) -> Any` — Valeur Python → valeur SQLite.
  - `write(referential: TemporalReferential, path, *, format: str='', context: Optional[Context]=None, stream: Optional[Iterable[str]]=None, chunk_size: int=CHUNK_S…` — Écrit un référentiel dans un conteneur. Rend un `Report` — **y compris ce qui a été perdu**.

## Studio & surface d'outils (API)

### API REST v1

Passerelle générique (token+session) sur TOOL_REGISTRY : lister/exécuter, gating F7 à l'annonce ET à l'exécution

- **Domicile** : `wama/api/v1/views.py`
- **Module** : WAMA REST API v1 — Views
- **API publique** (6) :
  - `class ListToolsView(APIView)` — GET /api/v1/tools/
  - `class RunToolView(APIView)` — POST /api/v1/tools/run/
  - `class AssistantChatView(APIView)` — POST /api/v1/assistant/chat/
  - `class AssistantModelView(APIView)` — GET /api/v1/assistant/model/ → {"model": "<clé ou auto>"}
  - `class FileUploadView(APIView)` — POST /api/v1/files/upload/ (multipart : champ `file`)
  - `class FileDownloadView(APIView)` — GET /api/v1/files/download/?path=<chemin relatif à MEDIA_ROOT>

### Runner générique du studio

Exécute une app par son CONTRAT (triade tool_api normalisée) — zéro logique par app ; une app à plusieurs domaines a UN NŒUD PAR DOMAINE, nommé `app.domaine` (`app_modes.domain_names`, 2026-12-24) : ports, sortie, réglages, nom et card d'entrée se lisent à la déclaration du domaine (`app_registry.node_ports`), l'outil reste celui de l'app, le domaine en argument

- **Domicile** : `wama/studio/services/generic_runner.py` · **doc** : [docs/construction/mondes/STUDIO_VISION.md](../construction/mondes/STUDIO_VISION.md)
- **Module** : Studio — runner GÉNÉRIQUE piloté par le CONTRAT d'app (STUDIO_VISION « principe directeur », 2026-07-12). Zéro logique par app : tout vient des sources uniques.
- **API publique** (14) :
  - `node_app(key) -> str` — L'app d'un nœud (`enhancer.audio` → `enhancer`).
  - `node_domain(key)` — Le domaine que NOMME un nœud (`enhancer.audio` → `audio`), None pour le nœud d'une app.
  - `node_key(app, domain=None) -> str` — Le nœud de `domain` dans `app` : `<app>.<domaine>` quand l'app a plusieurs domaines, l'app
  - `node_keys() -> list` — Les nœuds d'app que le Studio sait exécuter, dans l'ordre du registre : un par app, un par
  - `node_conf(key)` — La déclaration d'un nœud, ou None : celle de l'app (`GENERIC_APPS`) pour un nœud d'app — et
  - `primary_ports(app_id, ports=None) -> set` — Les ports par lesquels arrive l'ENTRÉE PRINCIPALE du nœud (transmise par `create`).
  - `port_argument_name(app_id, port_id, accepted=None)` — L'argument de l'outil où ARRIVE le port `port_id` : celui du MÊME NOM ; à défaut, le CHAMP
  - `work_arguments(app_id) -> set` — Les arguments de `add_to_<app>` où arrivent PLUSIEURS fichiers ensemble
  - `single_file_arguments(app_id) -> set` — Les arguments de `add_to_<app>` d'un port FICHIER qui en prend UN (référence, résultat
  - `primary_argument(app_id)` — L'argument de `add_to_<app>` où arrive l'ENTRÉE PRINCIPALE du nœud : le premier de ses ports
  - `unwired_ports(app_id) -> list` — Les ports du nœud que l'outil de l'app ne LIT pas encore — le portage qui reste.
  - `unwired_ports_report(measure=None)` — (ok, détail) — la liste MESURÉE des ports non lus confrontée au budget, dans les deux
  - `port_arguments(app_id, inputs) -> dict` — Les liens reçus sur les ports NON principaux, en arguments nommés de l'outil.
  - `build_generic_runner(app_id)` — Le runner du nœud `app_id` (`node_keys`) : l'outil est celui de son APP, et le nœud d'un

### Surface d'outils

Registre central TOOL_REGISTRY : triades add/start/status par app, gating F7 via execute_tool, descriptions dérivées des schémas. Chaque outil DÉCLARE son effet sur sa fonction (`tool_effect` : lecture / écriture / destruction, 2026-10-28) — les outils d'un sous-agent (`sub_agent_tools`) et les annotations MCP en DÉRIVENT. Tout ajout fonctionnel la complète (2026-11-02) : chaque app du catalogue a sa triade, chaque geste des fabriques de vues son outil (`tests_tool_api_coverage`, skill `/api-outils`). Un MONDE y apporte les siens depuis son `ready()` (`tool_declarations.register_tool`, 2026-12-25 ; premier : `describe_databases` du monde Data) : `tool_api` n'en nomme aucun

- **Domicile** : `wama/tool_api.py` · **doc** : [docs/construction/architecture/WAMA_APP_GENERATION_ROUTE.md](../construction/architecture/WAMA_APP_GENERATION_ROUTE.md)
- **Module** : WAMA Tool API
- **API publique** (228) :
  - `tool_effect(effect: str, *, sub_agent: bool=True, reason: str='', approval=None, when=None)` — Marque l'EFFET d'un outil sur sa fonction. `sub_agent=False` retire une LECTURE de ce qu'un
  - `held_args(tool_name: str, args: dict, user=None) -> dict | None` — Les arguments à GARDER jusqu'à l'accord de l'utilisateur, None si CET appel n'en demande pas
  - `needs_approval(tool_name: str, args: dict=None, user=None) -> bool` — Cet outil attend-il l'accord de l'utilisateur ? Avec `args`, pour CET appel (`held_args`) ;
  - `takes_confirm(fn) -> bool` — L'outil prend-il `confirm` — la forme par laquelle il exécute un geste à confirmer, une fois
  - `effect_of(tool_name: str) -> dict | None` — L'effet déclaré d'un outil du registre, None s'il n'en déclare pas (ou n'existe pas).
  - `tool_schema(provider)` — Déclare le schéma des arguments d'un outil : `provider()` rend une liste de `Param` (ou de
  - `tool_param_schema(tool_name: str) -> list` — Le schéma (liste de dicts) des arguments que lit l'outil : celui qu'il déclare
  - `creator_domains(tool_name: str, app_id: str) -> list` — Les domaines que SERT l'outil d'ajout d'une app, dans l'ordre déclaré : TOUS ceux de l'app
  - `opens_to_sub_agents(marker) -> bool` — La marque d'un outil (`tool_effect`) l'ouvre-t-elle à un sous-agent ? Une LECTURE, sauf
  - `sub_agent_tools() -> frozenset` — Les outils qu'un sous-agent peut appeler — DÉRIVÉS des marques, jamais recopiés : les
  - `marker_annotations(marker) -> dict` — Les annotations MCP qu'une marque d'effet (`tool_effect`) publie — MCP tient un outil non
  - `tool_annotations(tool_name: str) -> dict` — Les annotations MCP d'un outil, tirées de sa marque — UNE déclaration, deux lecteurs : notre
  - `list_user_files(user, folder: str='temp') -> dict` — List the files of ONE folder of the user's file tree (any extension, sub-folders included),
  - `find_user_files(user, query: str, limit: int=20) -> dict` — Find the user's files BY NAME everywhere the File Manager shows them: the temporary folder,
  - `sam3_examples() -> dict` — Return recommended SAM3 text prompt examples.
  - `list_media_assets(user, asset_type: str='', q: str='', origin: str='', page: int=1) -> dict` — List the media-library assets the user can USE: their own, those shared with them (lab,
  - `manage_media_asset(user, action: str, asset_id: int, name: str='', description: str=None, tags: str=None, attributes: dict=None) -> dict` — Edit or delete one of the user's OWN media-library assets, as the media library page does —
  - `list_unused_files(user) -> dict` — List the user's UNUSED files — those that removed items left behind and that no item uses
  - `preview_freed_files(user, app: str, pk: int=None, batch_id: int=None, whole_queue: bool=False, scope: str='') -> dict` — Say which of the user's files removing an item, a batch or a whole queue would FREE — the files
  - `manage_unused_files(user, action: str, ids: list=None, paths: list=None) -> dict` — Delete, keep or renew some of the user's unused files, as the media library and the deletion
  - `list_prompt_keywords(user, domain: str='', manage: bool=False) -> dict` — List the prompt keywords by category — those of the palette the apps' prompt fields offer
  - `manage_prompt_keyword(user, action: str, keyword_id: int=0, text: str='', category: str='style', domain: str='', scope: str='') -> dict` — Add a prompt keyword (private to the user), copy one another account shares, share or delete
  - `search_media_banks(user, query: str='', asset_type: str='', provider: str='', page: int=1) -> dict` — Search the external media banks (Wikimedia, Openverse, Pexels, Freesound…) of the media library.
  - `import_from_media_bank(user, provider: str, provider_id: str, title: str='', asset_type: str='', download_url: str='', license: str='', author: str='', tags: s…` — Import one result of search_media_banks into the user's media library, as the page's
  - `fold_side_panels(user, folded: bool=True) -> dict` — Fold or unfold the two side panels of the page (file explorer on the left, panel on the
  - `use_hand_mode(user, on: bool=True) -> dict` — Turn the HAND mode on or off — driving a 3D scene with the hands, through the webcam ("active
  - `open_page(user, page: str, domain: str='', tab: str='', item: int=0, view: str='') -> dict` — Take the user to a WAMA page — an application ("emmène-moi sur l'Anonymizer", "ouvre la
  - `get_page_bricks(user, page: str) -> dict` — Describe the BRICKS of a WAMA page: the panels it shows (what each does, and its keyboard
  - `set_brick_keys(user, brick: str, action: str='', keys: list=None) -> dict` — Give keyboard keys to an action of a UI brick, for this user only — what a click on a key
  - `set_overlay_layers(user, layers: dict=None, family: str=None) -> dict` — Show or hide LAYERS of the overlays — what is drawn over an image or a video to look at it
  - `reset_page_layout(user, page: str) -> dict` — Put the layout of a page back to its default, for this user — what "Par défaut" does in the
  - `list_page_layouts(user) -> dict` — List what the "Agencements" page of "Mon atelier" shows this user: the pages whose layout
  - `reset_all_page_layouts(user) -> dict` — Put EVERY page this user has arranged back to its default layout — "Tout rétablir" on the
  - `propose_page_layout(user, page: str) -> dict` — Propose the layout (agencement) this user gave a page as the page's DEFAULT for everyone —
  - `share_page_layout(user, page: str, scope: str='private') -> dict` — Share the layout (agencement) this user gave a page — « Partager » on the "Agencements" page
  - `adopt_page_layout(user, layout: int) -> dict` — Give this user's page the layout (agencement) `layout` — one shared with the user, a
  - `remove_page_brick(user, page: str, brick: str) -> dict` — Remove a UI brick (a panel) from a page, for this user only — what the cross in a panel's
  - `add_page_brick(user, page: str, brick: str) -> dict` — Put a UI brick (a panel) on a page, for this user only — what dropping it from the brick
  - `arrange_page_brick(user, page: str, gesture: str, brick: str, target: str='', side: str='', index: int=None, zone: str='', width: float=0, rows: int=0) -> dict` — Rearrange a page of this user by ONE gesture on one brick, as its title, its border or its menu
  - `set_brick_opacity(user, opacity: int=None) -> dict` — Set how visible the frame and the background of the bricks are on every page of this user while the
  - `get_media_asset_url(user, asset_id: int) -> dict` — Get the file URL of a specific media library asset.
  - `fetch_url_to_my_files(user, url: str) -> dict` — Put the file or page at an http(s) ADDRESS into the user's Temp folder, without creating any
  - `inspect_user_file(user, file_path: str) -> dict` — Ask WAMA what it can do with one of the user's files: which app PORT can take it
  - `manage_user_file(user, action: str, path: str='', new_name: str='', destination: str='', even_if_used: bool=False) -> dict` — Rename, move or delete one of the user's files or folders, create a folder, or empty a folder,
  - `look_at_image(user, file_path: str, question: str='') -> dict` — Look at ONE of the user's images: SHOWN to you if you can see pictures, described otherwise.
  - `pictures_shown(attached: list | None)` — Le temps d'un appel d'outil, une image regardée est JOINTE à `attached` au lieu d'être décrite par
  - `add_to_media_library(user, file_path: str, asset_type: str, name: str='', description: str='') -> dict` — Register one of the user's files as a media-library asset with an EXPLICIT role.
  - `search_web(user, query: str, max_results: int=5) -> dict` — Search the public web (no API key) and return result links with snippets.
  - `read_web_page(user, url: str, max_chars: int=8000) -> dict` — Fetch ONE public web page and return its readable text (SSRF-guarded, size-capped).
  - `search_publications(user, query: str, max_results: int=10, sources=None, year_from: int=None, year_to: int=None) -> dict` — Search the SCHOLARLY literature directly in the publication databases WAMA connects to (the
  - `translate_text(user, text, source_lang='fr', target_lang='en', glossary=None)` — Traduit un texte par le traducteur commun (TranslatorService : le modèle que le tirage de la
  - `list_studio_pipelines(user) -> dict` — List the user's saved studio pipelines (méta-app graphs), most recent first — and the
  - `run_studio_pipeline(user, pipeline_id: int=None, pipeline_name: str=None) -> dict` — Run a SAVED studio pipeline, by id or exact name. Validates the graph
  - `get_studio_run_status(user, run_id: int=None) -> dict` — Return the status of a studio run (or the last 5 runs if run_id is omitted).
  - `list_studio_nodes(user, query: str='') -> dict` — The NODES the user can put in a studio pipeline — entry and output cards, apps, catalogue
  - `check_studio_pipeline(user, graph: dict=None) -> dict` — Check a studio pipeline you COMPOSE, without saving or running it — the draft to show the user
  - `get_studio_pipeline(user, pipeline_id: int=0, declared_key: str='') -> dict` — The GRAPH of a studio pipeline — a saved one (pipeline_id, `list_studio_pipelines`) or one an
  - `save_studio_pipeline(user, name: str, graph: dict=None, confirm: bool=False) -> dict` — SAVE a pipeline you composed in the user's studio, under `name` (a pipeline of the same name
  - `delete_studio_pipeline(user, pipeline_id: int, confirm: bool=False) -> dict` — DELETE one of the user's saved studio pipelines (not undoable; a pipeline shared with them is
  - `list_ai_models(user, app: str=None, task: str=None, modality: str=None, downloaded_only: bool=False, include_proposed: bool=False, limit: int=50, query: str=No…` — List the AI model CATALOGUE (read-only — trou #18 ROUTE §11, lecture utile à l'assistant).
  - `get_ai_model(user, model_key: str) -> dict` — Full catalogue record of ONE model (read-only). `model_key` = '<app>:<id>'
  - `list_installations(user, kind: str='model', limit: int=20, install_id: int=None) -> dict` — The DATED history of model (or library) installations and uninstallations, most recent first:
  - `measure_model(user, model_key: str, dry_run: bool=False) -> dict` — MEASURE a model inside WAMA: make it ENTER the evaluations already in place for its task — one
  - `search_models(user, query: str, limit: int=20, max_results: int=5) -> dict` — SEARCH Hugging Face AND the Ollama library for models matching `query` and record them as
  - `prospect_models(user) -> dict` — PROSPECT for new models and record them as PROPOSALS — same verb as the page's
  - `get_install_options(user, model_key: str) -> dict` — INSTALL CHOICES of a proposal — same verb as the options the page shows before « Installer »
  - `install_model(user, model_key: str, force: bool=False, variant_ref: str='', variant_file: str='') -> dict` — INSTALL a model that is already PROPOSED (prospection candidate) or already in the
  - `plan_library_integration(user, dist: str) -> dict` — PLAN for integrating a Python library (pip distribution) — read-only, executes nothing.
  - `install_library(user, key: str, simulate: bool=False, environment: str='', reinstall: bool=False) -> dict` — INSTALL a Python library of the WAMA library registry into the environment (venv) it declares
  - `uninstall_library(user, key: str, environment: str='') -> dict` — UNINSTALL a library of the WAMA registry from an environment (the reference one by default) —
  - `settle_library_update(user, key: str, environment: str='') -> dict` — SEARCH THE CONSTRAINTS of a library UPDATE that would move installed packages — the "Chercher
  - `get_library_action(user, key: str) -> dict` — Where the last install / simulation / uninstall of the library `key` stands: `state`
  - `get_model_formats(user, model_key: str='') -> dict` — The WEIGHT FORMATS of the installed models — the model manager's format routes. Without
  - `convert_model_format(user, model_key: str, target_format: str='safetensors', backup: bool=True, delete_source: bool=False) -> dict` — CONVERT the weights of an installed model to another format — the « Convertir » button of the
  - `get_memory_state(user, view: str='summary', idle_threshold_s: int=300, min_size_mb: float=10, label: str='') -> dict` — Read the memory of the machine and of the graphics card, as the model manager page shows it:
  - `get_disk_space(user, required_gb: float=0) -> dict` — Free space on the disk that holds the AI models — and, with `required_gb`, whether a download
  - `get_model_catalog_state(user, view: str='stats', limit: int=20) -> dict` — Read the state of the model catalogue: 'stats' (counts), 'sync_logs' (last synchronisations
  - `get_backup_state(user, view: str='status', format_type: str='', model_type: str='') -> dict` — Read the remote backup space: 'status' (reachable, path, count), 'list' (backed-up models —
  - `get_model_evaluation_progress(user, kind: str='assess') -> dict` — Progress of a model evaluation started by assess_proposed_models ('assess') or
  - `list_model_proposals(user, kind: str='') -> dict` — The PROPOSALS waiting for an administrator's decision (model manager, « Propositions »):
  - `list_model_choices(user, task: str='', model_type: str='', modality: str='', source: str='', app: str='', domain: str='', mode: str='', cloud: bool=False) -> d…` — The models an app's model selector offers, read from the catalogue — the same list as the
  - `get_converter_presets(user) -> dict` — The converter's quality presets ('web', 'balanced', 'max') and what each one sets for an
  - `get_anonymizer_classes(user) -> dict` — The objects the anonymizer can be asked to blur, grouped, each `[value, French name]` — what the
  - `get_slider_effect(user, source: str, position: int, carriers: dict=None) -> dict` — What a quick↔quality slider that WRITES settings sets at `position` (0-100) — the settings it
  - `get_image_resolutions(user, model: str='') -> dict` — The image sizes the imager offers: with `model`, the resolutions recommended for that model
  - `free_memory(user, action: str, model_key: str='', confirm: bool=False) -> dict` — Free memory as the model manager's buttons do: 'unload' one resident model (`model_key`),
  - `free_gpu_for_item(user, app: str, item_id: int, confirm: bool=False) -> dict` — Agree that the WHOLE graphics card be freed so one of the user's items waiting for resources
  - `control_memory_cleaner(user, action: str, check_interval_s: int=0, idle_threshold_s: int=0, ram_warning_percent: float=0, ram_critical_percent: float=0) -> dict` — Start, stop or configure the automatic memory cleaner of the model manager page, which unloads
  - `control_service(user, service: str, action: str, confirm: bool=False) -> dict` — Start, stop or restart one of WAMA's background services (voice, vectors, privacy, TensorFlow),
  - `control_model_watcher(user, action: str) -> dict` — Start or stop the watcher of the models folder, which updates the catalogue when weights
  - `start_backup(user, target: str, model_key: str='', overwrite: bool=False, confirm: bool=False) -> dict` — Back up to the remote backup space, as the model manager's buttons do: 'database' (a dump of
  - `sync_model_catalog(user, clean: bool=False, delete_missing: bool=True) -> dict` — Synchronise the model catalogue with the disk and the apps' declarations — the page's
  - `assess_proposed_models(user, confirm: bool=False) -> dict` — Evaluate the CONFIDENCE of the proposed models with a local LLM jury — the page's « Évaluer la
  - `sync_model_benchmarks(user) -> dict` — Measure the PERFORMANCE of the catalogue's models from third-party benchmarks (Artificial
  - `reject_proposed_model(user, model_key: str, confirm: bool=False) -> dict` — Reject a proposed model (prospection candidate): its catalogue row is deleted, nothing was
  - `uninstall_model(user, model_key: str, withdraw: bool=True, include_shared: bool=False, confirm: bool=False) -> dict` — UNINSTALL an installed model — the model manager's « Désinstaller »: its weights are removed
  - `plan_model_integration(user, model: str='', route_id: int=None) -> dict` — PLAN for integrating an AI model — read-only, executes nothing.
  - `model_route(row, *, engine, loader, unserved, engine_packages, libraries, waiting, engine_library=None, library_due=None, environment='', anatomy_due=False) ->…` — La route de `row`, étape par étape : `[{key, label, done, detail}]`, `done` vrai, faux, ou
  - `follow_model_route(user, model_key: str, stop: bool=False) -> dict` — LEAD a model to the point where it serves in an app: WAMA then runs every machine step of its
  - `plan_app_integration(user, target: str) -> dict` — PLAN for integrating a GitHub project as a WAMA app (UI + models + libraries).
  - `install_app_requirements(user, app: str) -> dict` — INSTALL what an app REQUIRES and nothing in WAMA serves yet: its libraries, and for each NEED of the
  - `memory_recall(user, query: str, k: int=5, include_rag: bool=True, include_memory: bool=True, niveaux: list=None) -> dict` — Cherche dans la mémoire et les documents de l'utilisateur (`WAMA_MEMORY.md`).
  - `search_docs(user, query: str, k: int=5) -> dict` — Search WAMA's OWN documentation — how an app is used, what a setting means, and (for
  - `read_doc(user, doc: str, section: str='') -> dict` — Read one of WAMA's documents: its outline, or one section with its sub-sections.
  - `charger_competence(user, domaine: str, question: str='') -> dict` — Load a specialised competence (role skill) and the matching laboratory context.
  - `ask_claude_code(user, task: str, write: bool=False, timeout: int=300, model: str='') -> dict` — Delegate a DEVELOPMENT task to Claude Code, running on the owner's subscription.
  - `list_my_items(user, app: str='', limite: int=25, statut: str='all', q: str='') -> dict` — List what the user has produced across ALL apps — one vocabulary instead of ten.
  - `get_item_detail(user, app: str, pk: int, version: int=0) -> dict` — Everything known about ONE item, in the canonical schema — exactly what the user sees in
  - `get_item_preview(user, app: str, pk: int, side: str='input', variant: str='', look: bool=False, question: str='', version: int=0) -> dict` — Look at what an item actually holds — the SAME faces the user sees on the card, in the
  - `place_outputs_in_folder(user, folder: str, enabled: bool=True) -> dict` — Turn on (or off) the COPY of results beside the input files of a connected folder: every card
  - `get_item_result(user, app: str, pk: int, output_format: str='') -> dict` — Read the RESULT of a finished item — the extracted text of an OCR, a transcript, a
  - `get_item_marks(user, app: str, pk: int, track: str='', start: float=None, end: float=None, within_track: str='', within_mark: int=None, limit: int=MARKS_LIMIT,…` — Read the time marks an item carries on its timeline — the speaker turns, sentences and words
  - `edit_item_marks(user, app: str, pk: int, track: str, gesture: str, mark: int=None, at: float=None, count: int=None, values: dict=None, start: float=None, end:…` — Make one gesture on a track of an item's input media file — mask a segment (the item's
  - `get_item_history(user, app: str, pk: int, limit: int=50, offset: int=0) -> dict` — The HISTORY of an item: the gestures made on it, most recent first — on the tracks of its
  - `undo_item_gestures(user, app: str, pk: int, redo: bool=False, track: str='', count: int=1, every: bool=False, confirm: bool=False, to_gesture: int=0) -> dict` — UNDO the last gesture made on an item — or REDO the last one undone (`redo`). Without `track`,
  - `set_card_active(user, app: str, pk=0, active: bool=True, ids: list=None, only: bool=False) -> dict` — Turn an item OFF (or back ON) in what CONTAINS it, without removing it. An item of a batch
  - `list_item_versions(user, app: str, pk: int) -> dict` — List the VERSIONS of an item: the results the user chose to keep. An item has none until
  - `compare_item_versions(user, app: str, pk: int, first: int, second: int=0) -> dict` — COMPARE two kept versions of an item, or one with its present result: the settings, models,
  - `keep_item_version(user, app: str, pk: int) -> dict` — KEEP the item's present result as a version — its files, texts, intermediate outputs, settings
  - `set_item_versions(user, app: str, pk: int, on: bool) -> dict` — TURN ON or OFF the versions of an item. On: its kept versions show in the side panel and its
  - `keep_batch_versions(user, app: str, batch_id: int) -> dict` — KEEP a version of the present result of EVERY finished item of a batch — `keep_item_version`,
  - `restore_item_version(user, app: str, pk: int, number: int, keep_present: bool=True) -> dict` — TAKE BACK a kept version of an item: its result, settings and prompt become the item's again and
  - `delete_item_version(user, app: str, pk: int, number: int, confirm: bool=False) -> dict` — DELETE one kept version of an item (not undoable): its content goes, the item and its present
  - `get_file_marks(user, file_path: str, track: str='', start: float=None, end: float=None, within_track: str='', within_mark: int=None, limit: int=MARKS_LIMIT, of…` — Read the marks WAMA detects by itself in one of the user's media files, as segments on the
  - `delete_item(user, app: str, pk: int) -> dict` — Delete ONE of the user's items from an app queue.
  - `duplicate_item(user, app: str, pk: int) -> dict` — Duplicate ONE of the user's items, so it can be re-run with different settings.
  - `stop_item(user, app: str, pk: int) -> dict` — Stop ONE of the user's items that is waiting or running — the stop button of its card.
  - `update_item_settings(user, app: str, pk: int, settings: dict=None) -> dict` — Change the settings of ONE of the user's items — the settings button of its card.
  - `list_setting_tracks(user, app: str, pk: int) -> dict` — List the settings of one of the user's items that can VARY IN TIME (keyframes), with their
  - `set_setting_track(user, app: str, pk: int, name: str, keys=None) -> dict` — Make a setting of one of the user's items VARY IN TIME: its keyframes replace the previous
  - `start_process_on_items(user, app: str, process: str, item_ids=None) -> dict` — Run a step of the ORIGIN card from a SELECTION of the cards derived from it — the right-click
  - `list_text_proposals(user, app: str, pk: int) -> dict` — List the changes PROPOSED on the text of one of the user's items (a transcription, a document
  - `decide_text_proposals(user, app: str, pk: int, accept=None, reject=None) -> dict` — Accept or reject proposed changes on the text of one of the user's items — only those the user
  - `request_text_changes(user, app: str, pk: int, instruction: str) -> dict` — Ask for changes on the text of one of the user's items: « shorten it », « write the section on the
  - `launch_batch(user, app: str, batch_id: int, passes: int=1, keep_versions: bool=True, order: str='') -> dict` — Start (or restart) every item of one of the user's batches — the ▶ button of the batch card.
  - `set_batch_order(user, app: str, batch_id: int, mode: str) -> dict` — Switch the order of a RUNNING batch — the button of the batch card's order line. Takes effect
  - `start_process_on_batch(user, app: str, batch_id: int, process: str, upstreams: str='', confirm: bool=False) -> dict` — Run ONE step on every item of one of the user's batches — the ▶ of a step in the band of the
  - `update_batch_settings(user, app: str, batch_id: int, settings: dict=None, promote_from: int=None, realign: bool=False, scope: str='', replace_own: list=None) -…` — Set the settings of a whole batch — ONE of three gestures:
  - `duplicate_batch(user, app: str, batch_id: int) -> dict` — Duplicate one of the user's batches with all its items, to run it again with other
  - `delete_batch(user, app: str, batch_id: int, confirm: bool=False) -> dict` — Delete one of the user's batches AND all its items. Destructive and not undoable: say how
  - `reorder_batch_items(user, app: str, batch_id: int, item_ids: list=None) -> dict` — Put the items of one of the user's batches in a new order — the drag and drop inside a batch
  - `reorder_my_queue(user, app: str, batch_ids: list=None) -> dict` — Put the entries of the user's queue of an app in a new order — the drag and drop between
  - `move_item_to_batch(user, app: str, pk: int, batch_id: int) -> dict` — Move ONE of the user's items into another of their batches of the same app — dropping a card
  - `remove_item_from_batch(user, app: str, pk: int) -> dict` — Take ONE of the user's items out of its batch: it becomes an entry of its own in the queue
  - `merge_items_into_batch(user, app: str, item_ids: list=None) -> dict` — Gather several of the user's items of one app into ONE new batch, in the order given — the
  - `set_item_result_file(user, app: str, port: str='reference_result', pk: int=0, batch_id: int=0, path: str='', remove: bool=False) -> dict` — Put a file on a RESULT port of one of the user's items — the card menu's « Résultat de
  - `batch_progress(user, family: str, batch_id) -> dict | None` — Où en est UN LOT de `user` lancé depuis l'assistant — le bloc de lot de l'échange
  - `get_batch_state(user, app: str, batch_id: int) -> dict` — State of a batch: its overall status, the counts (success, running, pending, failure) and
  - `get_batch_result(user, app: str, batch_id: int) -> dict` — The results of a whole batch: its state and the address of the ZIP of its outputs — the
  - `list_app_access(user) -> dict` — Sandbox apps and who may use them: the ones you open to developers (creator or
  - `request_app_access(user, app: str, reason: str='') -> dict` — Ask to use and test a sandbox app you did not create (developers only). Its creator and the
  - `grant_app_access(user, app: str, username: str) -> dict` — Open a sandbox app to a developer so they can use and test it — for its creator or an
  - `revoke_app_access(user, grant_id: int) -> dict` — Withdraw a developer's access to a sandbox app — for its creator or an administrator.
  - `list_directory_accounts(user, unit: str) -> dict` — List the people of a unit of the institution's directory (a laboratory, a department, a team
  - `preregister_accounts(user, unit: str='', usernames: list=None, confirm: bool=False) -> dict` — Prepare the WAMA accounts of people who have none, from the institution's directory: every
  - `set_account_managed_units(user, username: str, units: list=None) -> dict` — Set the units (laboratory, team…) a WAMA account is MANAGER of: it then answers, for each unit
  - `activate_accounts(user, usernames: list, confirm: bool=False) -> dict` — Activate inactive WAMA accounts (preregistered, pending, disabled or returning) so that their holders can
  - `list_usage_limits(user) -> dict` — Read the limits that apply to the user's account: how long cards and temporary files are kept,
  - `set_usage_limit(user, key: str, value: int=None, subject_type: str='me', subject: str='', confirm: bool=False) -> dict` — Set a limit: the user's own choice, or, for an administrator, the rule imposed on everyone, a
  - `get_account_details(user, username: str) -> dict` — Read the record of one WAMA account, as the right panel of the accounts page shows it: its
  - `get_my_directory_data(user) -> dict` — Tell which data of the institution's directory WAMA keeps on your own profile (main unit,
  - `set_my_directory_data(user, add: list=None, remove: list=None) -> dict` — Add to your own profile, or remove from it, data of the institution's directory. A removed
  - `request_role(user, role: str, reason: str='') -> dict` — Ask for a business role, which opens the applications of that trade. The administrators are
  - `list_pending_decisions(user) -> dict` — EVERYTHING that waits for the user's decision, whatever its domain — proposed manifests and
  - `get_supervision_state(user) -> dict` — The STATE OF AFFAIRS of WAMA's processes for the user — what failed recently and WHY, what is
  - `decide_pending(user, kind: str, item_id: str, accept: bool, confirm: bool=False) -> dict` — VALIDATE or REFUSE one item of list_pending_decisions — the user's decision, never yours: call
  - `list_role_requests(user) -> dict` — List the requests for a business role: your own with their state, and for an administrator
  - `clear_my_queue(user, app: str, confirm: bool=False) -> dict` — Empty the user's WHOLE queue for one app — every item, at once.
  - `add_item_to_media_library(user, app: str, pk: int, asset_type: str='', name: str='', output_format: str='') -> dict` — Keep the RESULT of one of the user's items in their media library, so it can be reused as
  - `add_file_to_rag(user, path: str, level: str='', org_unit: str='', project: str='') -> dict` — Add one of the user's FILES to their RAG, so `memory_recall` (and the lab context of every
  - `set_rag_document_level(user, source_id: str, level: str, org_unit: str='', project: str='') -> dict` — Change the level of one document already in the user's RAG — private ('user'), shared with
  - `remove_from_rag(user, source_ids: list) -> dict` — Take one or more documents out of the user's RAG — their fragments and their shares — as the
  - `add_url_to_rag(user, url: str, level: str='', org_unit: str='', project: str='') -> dict` — Add the text of one public WEB PAGE to the user's RAG, given its address — for instance the
  - `add_text_to_rag(user, text: str, title: str='', level: str='', org_unit: str='', project: str='') -> dict` — Add a TEXT the user gives (a note, a glossary, a paragraph they pasted) to their RAG — the same
  - `add_item_to_rag(user, app: str, pk: int, level: str='', org_unit: str='', project: str='') -> dict` — Add the TEXT of one of the user's items (a transcription, an OCR, a description…) to their
  - `list_registries(user) -> dict` — List what WAMA knows how to NAME: its registries (apps, models, backends, functions,
  - `list_styles(user) -> dict` — List the styles (a period, an art movement, a technique) the user can give to a prompt: pass a
  - `save_my_style(user, name: str, text: str, replace: bool=False) -> dict` — Write a new style in the user's account, private to them: it then appears in the « Style » menu of
  - `list_datasets(user, query: str='', key: str='') -> dict` — List the datasets WAMA knows (experiments, training and evaluation sets), with the licence that
  - `list_languages(user, query: str='', code: str='') -> dict` — List the languages WAMA serves: for each, the models that declare it (by task), the app settings
  - `save_my_dataset(user, manifest: str, confirm: bool=False) -> dict` — Add one of the user's datasets to WAMA's dataset registry, or update it: a `dataset` manifest that
  - `manage_registry_entry(user, registry: str, entry: str, action: str, scope: str='', pk: int=0) -> dict` — Share, remove or make system one entry of a registry that accounts write to (`list_registries`
  - `get_my_access(user) -> dict` — What the current user is allowed to do: account tier, business roles, and which apps they
  - `get_my_page_errors(user, page: str='', minutes: int=0, limit: int=20) -> dict` — The errors the user's BROWSER saw on WAMA pages — a script that failed, an image, a video or
  - `list_my_memories(user, kind: str='', limite: int=25) -> dict` — List what WAMA remembers for this user — facts, events and procedures it has kept.
  - `list_my_discussions(user, limit: int=25) -> dict` — List the user's discussions with you — in the browser and in private messages (Discord), never a
  - `set_my_assistant_model(user, model_key: str) -> dict` — Change the model YOU (the assistant) think with for this user — when the user NAMES the model
  - `manage_my_discussion(user, action: str, discussion_id: int=0, title: str='') -> dict` — Start, open, rename or delete one of the user's discussions with you, where they are talking to
  - `read_discussion(user, discussion_id: int, limit: int=40) -> dict` — Read a discussion with you that the user can see — one of theirs, or one someone shared with
  - `list_my_binders(user) -> dict` — List the user's binders (« classeurs »): what they file cards, batches and other elements in,
  - `list_binder_kinds(user) -> dict` — The kinds a binder can have, and what the user can attach to each: one of their projects, one of the
  - `read_binder(user, binder_id: int) -> dict` — What one of the user's binders, or one they received, contains, grouped by family (an app's cards and batches, datasets,
  - `manage_my_binder(user, action: str, binder_id: int=0, name: str='', parent_id: int=0, tone: str='', kind: str='', subject: str='', consent: bool=False) -> dict` — Create, rename, recolour, move, give a kind to or delete one of the user's binders. Deleting a binder
  - `file_in_binder(user, binder_id: int, family: str, ids: list, nature: str='element', remove: bool=False, consent: bool=False) -> dict` — File elements in one of the user's binders, or take them out. Nothing is moved, copied or deleted: only
  - `filter_by_binder(user, binder_id: int=0, app: str='', show_all: bool=False) -> dict` — Show only what a binder contains (its sub-binders included) in the user's queues. It narrows the
  - `get_my_calendar(user, start: str='', end: str='', with_instance: bool=False, limit: int=100) -> dict` — Read the user's calendar ("Mon calendrier"): what they ran, what is planned or scheduled,
  - `schedule_items(user, tool: str, item_ids=None, when: str='', at: str='', domain: str='') -> dict` — Schedule the launch of one or more of the user's cards, as the card menu's "Schedule…" does:
  - `reschedule_action(user, schedule_id: int, when: str='', at: str='') -> dict` — Move one of the user's scheduled launches to another placement or date, as the card's
  - `cancel_scheduled_action(user, schedule_id: int) -> dict` — Cancel one of the user's scheduled launches; the card stays in its queue, waiting.
  - `list_my_notifications(user, unread_only: bool=False, limit: int=20) -> dict` — List the user's notifications in WAMA (the bell): finished or failed tasks, access
  - `list_my_shares(user) -> dict` — What the user shared and what was shared with them ("Mes partages"): for each entry its
  - `share_item(user, app: str, pk: int, scope: str='', person: str='', mode: str='read', batch: bool=False, copy_connected: bool=False, consent: bool=False, remove…` — SHARE one of the user's items, or a whole batch, as « Partager… » in its menu does: with a
  - `list_my_rag(user, level: str='', query: str='', limit: int=50) -> dict` — List the documents the user has entrusted to the RAG ("Mon RAG"): each source, at which
  - `read_rag_document(user, document_id: int) -> dict` — Read the whole text of ONE document of the RAG — one of the user's ("Mon RAG") or one shared
  - `read_document_text(user, file_path: str) -> dict` — Read the text of one of the user's documents (txt, md, csv, pdf, docx, html), as a document
  - `get_my_profile(user) -> dict` — Read the user's profile ("Profil"): identity, preferences (language, interface mode,
  - `list_my_connections(user, query: str='', state: str='') -> dict` — List the services the user has linked to WAMA, and those they could link ("Mes connexions"): API
  - `remember_fact(user, content: str, kind: str='semantic', subject: str='') -> dict` — Save something the user wants WAMA to remember — a fact, a correction, a preference, the
  - `job_progress(user, family: str, pk) -> dict | None` — Où en est UN élément de `user` lancé depuis l'assistant — la barre de progression de
  - `creator_derivable(label: str) -> bool` — `label` (app du bac à sable installée) a-t-il un outil de création dérivé ? — la règle de
  - `tool_role(tool_name)` — Rôle d'un outil dans la triade : 'add' | 'start' | 'status', sinon None.
  - `app_id_for_tool(tool_name)` — app_id gardé correspondant à un outil, ou None si l'outil est transverse.
  - `tool_family(tool_name)` — La FAMILLE d'un outil : la clé d'adapter de détail (`DetailRegistry`) des éléments qu'il
  - `items_of_step(tool_name, args, result) -> list` — Les éléments qu'un appel d'outil a CRÉÉS ou LANCÉS, en `(famille, id)` — lus au CONTRAT
  - `created_surface(tool_name, result) -> str | None` — La SURFACE de l'élément qu'un outil d'ajout a créé — celle que la création rend (`surface`,
  - `batch_of_step(tool_name, result)` — Le LOT qu'un appel d'outil a lancé, en `(surface, id du lot)`, sinon None — le ▶ d'une card
  - `tool_descriptions()` — Descriptions de TOUS les outils du registre, dérivées à la volée.
  - `tool_input_schema(tool_name: str) -> dict` — Schéma JSON (`type: object`) des arguments d'un outil du registre — DÉRIVÉ, jamais écrit.
  - `input_schema_for(fn, index=None) -> dict` — Schéma JSON des arguments d'une FONCTION d'outil : signature, complétée par le schéma
  - `decode_structured_args(fn, args: dict) -> dict` — Les arguments d'un outil dont la signature annonce un OBJET ou une LISTE (`dict`/`list`, le
  - `primary_arg_name(tool_name: str)` — Nom du 1er paramètre « utile » d'un outil (celui qui suit `user`), ou None.
  - `arrival_arguments(tool_name: str) -> frozenset` — Les arguments d'un outil d'AJOUT (`add_to_<app>`) qui prennent PLUSIEURS fichiers arrivés
  - `tool_arg_names(tool_name: str) -> set` — Les arguments NOMMÉS d'un outil (hors `user`, `*args`, `**params`) — dérivés de la signature.
  - `sanitize_tool_args(tool_name: str, args: dict)` — Prépare les arguments d'un appel d'outil : coercition par le SCHÉMA de l'app puis
  - `quality_intent_args(user, tool_name: str, args: dict) -> dict` — Le curseur Rapide ↔ Qualité de l'ASSISTANT entre dans l'appel d'un outil `add_to_<app>`
  - `relay_quality_intent(user, tool_name: str, result: dict, args: dict=None) -> dict` — Le résultat d'un outil `add_to_<app>` DIT le niveau du curseur de l'élément créé
  - `relay_next_step(tool_name: str, result: dict, args: dict=None) -> dict` — Dit au modèle, DANS LE RÉSULTAT, qu'un ajout n'a lancé AUCUN traitement — et qu'un lot a des
  - `execute_tool(tool_name: str, args: dict, user, *, model_call: bool=False) -> dict` — Dispatch a tool call from the agentic loop.
  - `action_routes() -> dict` — `{route key: view}` of every action route — a path with an `api/` segment — outside the API's
  - `triad_coverage() -> dict` — `{app: [the tools of its triad that are missing]}` for every app of the catalogue — the
  - `route_coverage() -> dict` — What the assistant's API covers of WAMA's action routes, PAGE by page (a page = the
  - `build_tools_list(names=None) -> str` — Génère la liste des outils (nom + args + description) pour le prompt de l'assistant.
