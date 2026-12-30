"""
Gouvernance des ressources WAMA (GPU / CPU / RAM) — POINT D'ENTRÉE UNIQUE.

POURQUOI CE MODULE EXISTE
=========================
Les mécanismes de ressources étaient dispersés et donc invisibles : plafond
allocateur CUDA posé sur UN chemin de chargement, registre d'unloaders VRAM
local à un process, sérialisation GPU implicite dans un flag CLI de `start_wama`.
Résultat concret le 29/07/2026 : une génération imager a débordé de 24 Go à
38,1 Go, la VM WSL2 a paniqué 4 fois, et le service TTS — qui détient de la VRAM
dans un process séparé — n'était vu par aucun de ces mécanismes.

Réserver, attendre, libérer et prioriser la VRAM passe par ici : c'est ce fichier.
⚠ Corrigé le 2026-11-05, ce bloc disait « toute logique d'allocation […] et nulle part
ailleurs ». C'est l'INTENTION (`ROADMAP §Gouvernance`, point 5), pas l'état. Aujourd'hui :
  - CHOISIR UN MODÈLE : `model_manager.services.model_selector`, sur le budget lu ici ;
  - CHOISIR UNE STRATÉGIE de chargement : `MemoryManager.get_memory_strategy`, sur la vue de
    son process (total − alloué ici), pas sur la carte ;
  - CHOISIR UNE PRÉCISION : ici depuis le 2026-11-05 (`chosen_precision`, parmi celles que le
    moteur déclare — `BaseModelBackend.load_precisions`, FLUX) ; LTX garde une ligne de catalogue
    par précision.

CE QU'IL COUVRE (état au 2026-11-05, point 1 au 2026-12-22)
====================================
  1. `configure_cuda_process()`  — garde niveau PROCESS : plafonne l'allocateur
     CUDA. À appeler une fois par process susceptible de toucher le GPU ; posé à la première
     allocation (2026-12-22). `restore_cuda_cap()` le rend après un moteur qui l'a changé ;
     `process_cap_bytes()` le donne aux allocateurs hors PyTorch (onnxruntime, TensorFlow).
  2. Registre VRAM PARTAGÉ (Redis) — `reserve_vram` / `release_reservation` /
     `unseen_reserved_gb` / `effective_free_gb`, visible de TOUS les process (worker
     GPU, service TTS, workers web), contrairement au registre d'unloaders qui reste
     local. Une ligne est une ANNONCE ou une empreinte DÉJÀ PRISE : chaque sonde ne
     retranche que ce qu'elle ne voit pas encore (cf. `unseen_reserved_gb`). Le libre d'une
     décision se lit à la CARTE (`card_free_gb`), qui voit tous les occupants.
  3. `APP_TIERS` / `celery_priority_for` — priorités DÉCLARATIVES par app, câblées
     dans `CELERY_TASK_ROUTES` depuis le 2026-07-29.
  4. Libération INTER-process : `request_release` / `obtain_vram`, servis par les tenants de
     chaque process (`Tenant`, `serve_release_requests`), sur accord de l'utilisateur.

  5. PLACES CPU (2026-12-20) — `cpu_place` / `cpu_places` / `cpu_holders` : un calcul qui
     déclare `cost={'cpu_bound': True}` prend une place partagée avant de tourner
     (`function_process.run_pure_function`, la porte des fonctions du catalogue). Mémoire vive
     haute (`ram_is_high`, 2026-12-25) : un calcul à la fois.

CE QU'IL NE COUVRE PAS ENCORE (cf. ROADMAP §Gouvernance des ressources)
======================================================================
  - Le plafond d'un allocateur que WAMA ne configure pas (2026-12-22, mesuré au code) : CTranslate2
    (faster-whisper, `whisper_backend`) n'offre aucune limite ; la session onnxruntime qu'ultralytics
    crée lui-même pour un YOLO `.onnx` (`backends/anonymize.py`) ne reçoit pas d'options de
    fournisseur ; un binaire natif (audio.cpp) a son allocateur. Leur empreinte reste gardée par
    l'admission (annonce au registre), pas par un plafond.
  - Une tâche de la file `default` (`--autoscale=4,1`) qui n'est pas une fonction du catalogue — une
    conversion ffmpeg — part sans regarder ni la mémoire vive ni les places CPU.
  - Équité entre utilisateurs : la file est FIFO strict, un batch de 50 items
    d'un utilisateur affame les autres.
  - Le CHOIX du déchargement : `MemoryManager.get_memory_strategy`, sur la vue de son process
    (`ROADMAP §Gouvernance`, point 5). La précision, elle, se choisit ici (`chosen_precision`).
Ces points s'ajoutent ICI, pas dans les apps.

POURQUOI PAS RAY / SLURM / TRITON
=================================
Analysé le 29/07/2026 : la sérialisation GPU existe déjà (worker `gpu` en
`--pool=solo --prefetch-multiplier=1`, une tâche à la fois toutes apps et tous
utilisateurs confondus). Le manque n'est pas un ordonnanceur, c'est que ce
verrou est invisible, non priorisable et percé (le service TTS lui échappe).
Empiler un second runtime pour récupérer de la sémantique que Celery+Redis
expriment déjà coûterait plus qu'il ne rapporte. Ray redevient le bon choix au
passage multi-GPU / multi-nœuds (serveur R760xa) — d'où l'intérêt de tout
centraliser ici : la bascule se fera dans ce fichier, pas dans les 11 apps.
"""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. Garde niveau PROCESS — plafond de l'allocateur CUDA
# ---------------------------------------------------------------------------

# Fraction du total physique au-delà de laquelle l'allocateur CUDA doit ÉCHOUER.
ALLOCATOR_CAP_FRACTION = float(os.environ.get("WAMA_CUDA_CAP_FRACTION", "0.95"))

_cuda_configured = False


def configure_cuda_process() -> bool:
    """
    Plafonne l'allocateur CUDA de CE process à `ALLOCATOR_CAP_FRACTION` de la
    VRAM physique. Idempotent, silencieux si CUDA est absent.

    CRITIQUE sous WSL2/WDDM : sans ce plafond, une allocation qui dépasse la
    VRAM physique n'échoue PAS — le pilote la fait déborder en RAM hôte et
    pagine à travers la frontière GPU-PV. Cette pagination sature
    `dxgkio_make_resident` (ENOMEM en rafale) et finit par faire paniquer le
    noyau invité : la VM WSL entière est réinitialisée, pas seulement le worker.

    Vécu 29/07/2026 : imager #42 (qwen-image-2), transformer déplacé jusqu'à
    38,1 Go sur une carte de 24 Go → 4 min 14 de pagination → kernel panic.

    ⚠ NIVEAU PROCESS, PAS NIVEAU CHEMIN DE CHARGEMENT. C'était le défaut de la
    première version (posée dans `MemoryManager.apply_memory_strategy`) : elle
    ne couvrait que la voie diffusers de l'imager, alors que transcriber,
    reader, describer, avatarizer et le service TTS font `.to('cuda')` en
    direct et pouvaient encore tuer la VM.

    POSÉ À LA PREMIÈRE ALLOCATION, pas à l'appel (2026-12-22, décision de Fabien) : poser le plafond
    (`set_per_process_memory_fraction`) OUVRE le contexte CUDA du processus — 386 Mio sur la carte,
    mesurés sur un processus neuf, qu'aucune libération ne rend avant la fin du processus. Chaque
    enfant du worker `default`, le web et les services les tenaient donc sans jamais rien charger :
    l'essentiel des 2,95 Go que « Libérer la carte » ne rendait pas. Le plafond passe désormais par
    la file d'initialisation de torch (`torch.cuda._lazy_call`) : il est posé DANS l'initialisation
    CUDA que déclenche le premier usage du GPU, avant que la première allocation ne parte — la
    protection est la même, un processus qui ne touche jamais la carte n'y prend plus rien. CUDA
    déjà initialisé, ou torch sans cette file : posé tout de suite, comme avant.
    """
    global _cuda_configured
    if _cuda_configured:
        return False
    try:
        import torch

        if not torch.cuda.is_available():
            return False
        lazy_call = getattr(torch.cuda, '_lazy_call', None)
        is_initialized = getattr(torch.cuda, 'is_initialized', None)
        _cuda_configured = True
        if lazy_call is None or is_initialized is None or is_initialized():
            return _apply_cuda_cap(torch)
        lazy_call(lambda: _apply_cuda_cap(torch))
        logger.info(f"[ResourceGovernor] pid={os.getpid()} plafond CUDA "
                    f"({ALLOCATOR_CAP_FRACTION:.0%}) posé à la première allocation")
        return True
    except Exception as exc:
        _cuda_configured = False
        logger.warning(f"[ResourceGovernor] plafond CUDA non appliqué : {exc}")
        return False


def _apply_cuda_cap(torch) -> bool:
    """Pose le plafond — tout de suite, ou dans l'initialisation CUDA de torch. Ne lève jamais :
    une exception dans la file d'initialisation ferait échouer le premier usage du GPU
    (`DeferredCudaCallError`), donc la tâche qui le demande."""
    try:
        torch.cuda.set_per_process_memory_fraction(ALLOCATOR_CAP_FRACTION)
        total_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        logger.info(
            f"[ResourceGovernor] pid={os.getpid()} allocateur CUDA plafonné à "
            f"{ALLOCATOR_CAP_FRACTION:.0%} de {total_gb:.1f} GB "
            f"(= {total_gb * ALLOCATOR_CAP_FRACTION:.1f} GB) — anti-débordement WDDM"
        )
        return True
    except Exception as exc:
        logger.warning(f"[ResourceGovernor] plafond CUDA non appliqué : {exc}")
        return False


class _CapWhenTorchLoads:
    """Crochet d'import à UN coup : quand `torch` s'importe, le plafond est posé juste après
    l'exécution du module — avant toute allocation possible, puisqu'une allocation passe par
    torch. Retiré de `sys.meta_path` dès qu'il a servi."""

    def find_spec(self, name, path=None, target=None):
        if name != 'torch':
            return None
        import sys
        from importlib.util import find_spec
        if self in sys.meta_path:
            sys.meta_path.remove(self)
        spec = find_spec('torch')
        loader = getattr(spec, 'loader', None)
        if loader is None or not hasattr(loader, 'exec_module'):
            return spec
        execute = loader.exec_module

        def exec_module(module):
            execute(module)
            configure_cuda_process()
        loader.exec_module = exec_module
        return spec


def configure_cuda_process_when_torch_loads() -> None:
    """Le plafond CUDA du processus, posé au PREMIER IMPORT de torch plutôt qu'au démarrage
    (2026-10-20) — ce qu'appelle le `ready()` de `common`, pour les processus Django.

    `configure_cuda_process()` importait torch dans CHAQUE processus Django (≈ 10–13 s sous WSL),
    y compris ceux qui n'y touchent jamais — `manage.py check`, les smokes de page, la plupart des
    commandes : mesuré ce jour-là sur la chaîne de génération d'apps, qui en lance une trentaine
    par jumelle. Le plafond n'a de sens que là où torch se charge : il y est posé au même instant,
    et un processus qui n'importe jamais torch ne paie plus rien. torch déjà chargé, ou crochet
    impossible à poser : le plafond tout de suite, comme avant. Les workers Celery et le service
    TTS gardent leur appel direct (`worker_process_init`, `startup`) : ils chargent torch de toute
    façon."""
    import sys
    if 'torch' in sys.modules:
        configure_cuda_process()
        return
    try:
        if not any(isinstance(f, _CapWhenTorchLoads) for f in sys.meta_path):
            sys.meta_path.insert(0, _CapWhenTorchLoads())
    except Exception:
        configure_cuda_process()


#: Dossier de l'amorce des sous-processus (`child_boot/sitecustomize.py`).
CHILD_BOOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'child_boot')


def capped_child_env(env: dict | None = None) -> dict:
    """L'environnement d'un SOUS-PROCESSUS Python qui charge torch, avec le plafond CUDA du
    processus parent (2026-11-02). L'amorce `child_boot/sitecustomize.py` passe en tête du
    `PYTHONPATH` : elle pose `configure_cuda_process` au premier import de torch dans l'enfant.

    Jusque-là MuseTalk et CodeFormer tournaient sans plafond — un enfant qui dépasse la VRAM
    physique déborde en RAM hôte à travers WDDM, le scénario des paniques du noyau WSL2 décrit
    à `configure_cuda_process`. Un binaire natif (audio.cpp) n'est pas concerné."""
    env = dict(os.environ if env is None else env)
    existing = env.get('PYTHONPATH', '')
    env['PYTHONPATH'] = CHILD_BOOT_DIR + (os.pathsep + existing if existing else '')
    env['WAMA_CUDA_CAP_FRACTION'] = str(ALLOCATOR_CAP_FRACTION)
    return env


def restore_cuda_cap() -> bool:
    """Rend au processus le plafond du GOUVERNEUR, après qu'un moteur l'a changé (2026-12-22).

    Un moteur vendorisé peut poser SON plafond au processus (YuE2 : budget − 2 Gio ; ACE-Step), et
    ce réglage survit au déchargement. Son `unload()` le rend ici — jamais à 1.0, qui retirerait la
    garde : une allocation au-delà de la carte déborderait alors en RAM hôte sous WSL2
    (`configure_cuda_process`). Les deux backends le faisaient chacun à sa façon, l'un à 1.0, et le
    contrôle des backends proposés EXIGEAIT 1.0. Ne lève jamais ; False sans CUDA, et sans contexte
    ouvert : régler la fraction l'OUVRIRAIT (386 Mio), et un moteur qui a posé la sienne l'a ouvert —
    sinon rien n'a bougé, le plafond en file s'appliquera au premier usage (relecteur neuf)."""
    try:
        import torch
        if not torch.cuda.is_available() or not torch.cuda.is_initialized():
            return False
        torch.cuda.set_per_process_memory_fraction(ALLOCATOR_CAP_FRACTION)
        return True
    except Exception as exc:
        logger.warning(f"[ResourceGovernor] plafond CUDA non rendu : {exc}")
        return False


def process_cap_bytes() -> int | None:
    """La même fraction de la carte, en OCTETS, pour les allocateurs qui ne sont pas celui de PyTorch
    (2026-12-22).

    `set_per_process_memory_fraction` ne borne que PyTorch. onnxruntime (`onnx_utils.onnx_providers`,
    `gpu_mem_limit`) et TensorFlow (`tensorflow_service.runtime`, périphérique logique) passent par le
    même pilote et débordent de la même façon : mesuré le jour même, chacun REFUSE l'allocation
    au-delà de sa limite (onnxruntime : « Available memory … is smaller than requested » ;
    TensorFlow : `ResourceExhaustedError`, croissance progressive comprise).
    ⚠ Même valeur, pas même portée : pour TensorFlow c'est le processus ; pour onnxruntime l'ARÈNE
    d'une session (trois sessions en ont chacune une), hors espace de travail cuDNN/cuBLAS ; et chaque
    allocateur d'un processus a la sienne. La garde est celle du 29/07 — une allocation seule ne passe
    jamais la carte en débordant ; la SOMME est gardée par l'admission (`card_free_gb` moins les
    annonces), pas par ce plafond. Lu à la carte (`total_vram_gb`) sans ouvrir de contexte. None si
    la carte ne se lit pas."""
    total = total_vram_gb()
    return int(total * ALLOCATOR_CAP_FRACTION * 1024 ** 3) if total > 0 else None


#: VRAM de la carte une fois MESURÉE (elle ne change pas pendant la vie du processus), et son nom.
_CARD_GB = 0.0
_CARD_NAME = ''


def card_name() -> str:
    """Le NOM de la carte (« NVIDIA GeForce RTX 4090 »), '' sans GPU — lu par la même mesure que sa
    VRAM (`total_vram_gb`), donc sans ouvrir de contexte CUDA dans un processus qui n'en a pas.
    Ajouté le 2026-12-19 pour l'empreinte matérielle de l'ETA (`eta_estimator.hardware_fingerprint`),
    qui ouvrait un contexte CUDA (torch) dans tout processus enregistrant le chargement d'un modèle
    Ollama — le service de traduction compris : un second chemin de lecture de la carte."""
    total_vram_gb()
    return _CARD_NAME


def total_vram_gb() -> float:
    """VRAM physique de la carte, 0.0 si pas de GPU — la SEULE mesure de WAMA (2026-10-10).

    Elle existait en trois copies : celle-ci, le jury de la prospection
    (`prospect_agents._vram_totale_gb`, par `mem_get_info`) et le filtre des classements
    (`prospector`, par nvidia-smi). Les deux autres délèguent désormais ici.
    Sans contexte CUDA déjà ouvert dans le processus, la carte se lit par nvidia-smi
    (`SystemMonitor`) : `get_device_properties` OUVRIRAIT ce contexte — quelques centaines de Mo
    tenus par un processus web pour connaître un nombre. Même valeur, seul le chemin change.
    """
    global _CARD_GB, _CARD_NAME
    if _CARD_GB:
        return _CARD_GB
    value, name = 0.0, ''
    # torch DÉJÀ chargé seulement (2026-12-19) : l'importer ici, dans un processus Django, déclenche
    # le plafond posé au premier import (`configure_cuda_process_when_torch_loads`), qui OUVRE le
    # contexte que ce test voulait éviter — mesuré : contexte initialisé par la seule lecture.
    import sys
    try:
        torch = sys.modules.get('torch')
        if torch is not None and torch.cuda.is_available() and torch.cuda.is_initialized():
            props = torch.cuda.get_device_properties(0)
            value, name = props.total_memory / (1024 ** 3), props.name
    except Exception:
        value = 0.0
    if not value:
        try:
            from wama.common.services.system_monitor import SystemMonitor
            gpus = SystemMonitor.get_gpu_info() or []
            card = max(gpus, key=lambda g: float(g.get('memory_total_gb') or 0), default={})
            value, name = float(card.get('memory_total_gb') or 0), str(card.get('name') or '')
        except Exception:
            value = 0.0
    if not value:
        try:
            import torch
            if torch.cuda.is_available():
                props = torch.cuda.get_device_properties(0)
                value, name = props.total_memory / (1024 ** 3), props.name
        except Exception:
            value = 0.0
    if value:
        _CARD_GB, _CARD_NAME = value, name
    return value


# ---------------------------------------------------------------------------
# 2. Registre VRAM PARTAGÉ (Redis) — visible de tous les process
# ---------------------------------------------------------------------------

_LEDGER_KEY = "wama:vram:reservations"

#: Dernier USAGE par owner. Hash SÉPARÉ et non un 3ᵉ champ de la ligne de réservation :
#: `_reservations_raw` parse `"<go>:<horodatage>"` et traiterait un champ supplémentaire
#: comme une ligne illisible — donc périmée, donc PURGÉE. Une réservation vivante aurait
#: été effacée par un process resté sur l'ancien format.
_USED_KEY = "wama:vram:last_used"

#: Empreintes DÉJÀ PRISES à la carte : owner → pid dont l'allocateur torch les tient (2026-09-14),
#: ou `_OUTSIDE_TORCH_PID` quand aucun allocateur torch ne les connaît (2026-11-04). Hash SÉPARÉ,
#: même raison que `_USED_KEY`. Sans lui, le registre ne distinguait pas une ANNONCE (posée avant
#: d'allouer) d'une empreinte prise — et les sondes qui voient déjà cette dernière la
#: retranchaient une seconde fois (cf. `unseen_reserved_gb`).
_ALLOC_KEY = "wama:vram:allocated"

#: Valeur de `reserve_vram(allocated=…)` : l'empreinte est prise à la carte, hors de tout
#: allocateur torch — CTranslate2, onnxruntime (mesure de `_wrap_load`), l'Ollama hôte (`/api/ps`).
OUTSIDE_TORCH = 'outside_torch'
#: Ce que le hash retient alors : aucun pid n'est 0, donc la sonde `process` la compte toujours.
_OUTSIDE_TORCH_PID = 0

#: Horodatage du PREMIER dépôt d'une ligne — son chargement : owner → ts (2026-09-14). Le
#: battement réécrit l'horodatage de la ligne (TTL) ; sans ce hash, un modèle chargé et jamais
#: utilisé paraissait « actif » à chaque battement, et le nettoyeur ne le voyait jamais inactif.
_LOADED_KEY = "wama:vram:loaded_at"

#: ESPACE DE PROCESSUS de l'écrivain d'une ligne : owner → "<boot_id>/<pidns>" (2026-09-29).
#: Ne se pose que pour un owner qui porte le pid de son écrivain (`owner_pid`). C'est ce qui
#: autorise un LECTEUR à conclure « ce détenteur est mort » : seulement s'il voit les mêmes pid
#: (même noyau démarré, même espace de noms). Un lecteur Windows, un autre hôte partageant le
#: Redis, une autre distribution WSL : marqueur différent → on n'en conclut rien, le TTL garde.
_PID_SPACE_KEY = "wama:vram:pid_space"

#: Occupation de la CARTE (Go, nvidia-smi) à l'instant d'une ANNONCE : owner → Go (2026-11-05).
#: Ce que la carte a pris depuis, moins ce que les empreintes publiées depuis expliquent, est la
#: part de l'annonce qui s'est RÉALISÉE (`unseen_reserved_gb`) : un sous-processus annoncé à 14 Go
#: qui en tient 6,89 ne se compte plus deux fois — la carte voit ses 6,89, l'annonce retranche le
#: reste. Posée une fois (le battement d'une annonce ne la réécrit pas).
_CARD_USED_KEY = "wama:vram:card_used_at"

#: Ce qui vit et meurt avec une ligne de réservation.
_SIDE_KEYS = (_USED_KEY, _ALLOC_KEY, _LOADED_KEY, _PID_SPACE_KEY, _CARD_USED_KEY)

#: TENANTS déclarés : nom → pid du process qui le sert (2026-11-05). Le nom d'un service est sa
#: clé au registre des sources (`external_sources.SOURCES`, `kind='service'`) : c'est ainsi qu'un
#: moteur dit où il se charge (`BaseModelBackend.SERVED_BY`) et que le gouverneur retrouve ses
#: lignes (`served_resident_gb`). Écrit par `start_release_listener`.
_TENANTS_KEY = "wama:vram:tenants"

# Une réservation expire seule : si un process meurt sans libérer (kernel panic,
# kill -9), sa ligne ne doit pas bloquer le GPU pour toujours. Un détenteur VIVANT la
# rafraîchit (`RESERVATION_HEARTBEAT_S`) : le TTL ne sanctionne que le process mort.
RESERVATION_TTL_S = 3600

#: Période de rafraîchissement d'une ligne tenue par un process vivant — strictement sous le
#: TTL. Utilisée par le battement des résidents (`base.start_reservation_heartbeat`) et par
#: `vram_reservation` pour les blocs plus longs que le TTL (audio.cpp : `1800 + 30 × durée` s).
RESERVATION_HEARTBEAT_S = 600


def _redis():
    """Connexion Redis via le broker Celery déjà configuré (aucune conf en plus)."""
    try:
        from django.conf import settings
        import redis

        url = getattr(settings, "CELERY_BROKER_URL", None) or "redis://localhost:6379/0"
        return redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
    except Exception as exc:
        logger.debug(f"[ResourceGovernor] Redis indisponible : {exc}")
        return None


def _now() -> float:
    import time

    return time.time()


_PID_SPACE_UNSET = object()
_pid_space_cache = _PID_SPACE_UNSET


def _pid_space() -> str | None:
    """Identité de l'espace de pid de CE process — noyau démarré + espace de noms —, ou None
    hors Linux. Constante pour la vie du process, donc lue une fois."""
    global _pid_space_cache
    if _pid_space_cache is _PID_SPACE_UNSET:
        try:
            with open('/proc/sys/kernel/random/boot_id') as fh:
                boot = fh.read().strip()
            _pid_space_cache = f"{boot}/{os.readlink('/proc/self/ns/pid')}"
        except (OSError, AttributeError):
            _pid_space_cache = None
    return _pid_space_cache


def owner_pid(owner: str) -> int | None:
    """Pid porté par une clé d'owner (`<module>.<Classe>:<pid>#…`, `composer.audiocpp:<pid>`),
    ou None (`ollama-host#…` : la ligne est posée par la synchro, pas par le détenteur)."""
    head = owner.split(OWNER_MODEL_SEP, 1)[0]
    _, sep, tail = head.rpartition(':')
    return int(tail) if sep and tail.isdigit() else None


def reserve_vram(owner: str, gb: float, *, allocated: bool | str = False,
                 expires_in_s: float | None = None) -> bool:
    """
    Déclare que `owner` détient `gb` de VRAM. Écrase la ligne existante du même
    owner (donc sert aussi de rafraîchissement de TTL).

    `owner` doit être STABLE et identifier le détenteur réel, pas la tâche. Formes publiées :
    `<module>.<Classe>:<pid>#<clé>` (contrat de backend), `composer.audiocpp:<pid>`
    (sous-processus), `ollama-host#ollama:<nom>` (`ollama_host_owner`).

    `allocated=True` : l'empreinte est DÉJÀ prise par l'allocateur torch de CE process (mesure
    de `_wrap_load`). Les sondes qui la voient déjà ne la retranchent plus
    (`unseen_reserved_gb`). `allocated=OUTSIDE_TORCH` : elle est prise à la carte, mais hors de
    tout allocateur torch. Par défaut une ligne est une ANNONCE — et republier en annonce retire
    le marqueur.

    `expires_in_s` : durée de vie plus courte que `RESERVATION_TTL_S`, pour une résidence
    bornée connue d'avance (rappel mémoire : Ollama garde l'embedder 5 min). Posée en
    ANTIDATANT l'horodatage de la ligne : le format `"<go>:<ts>"` reste lisible des process
    restés sur l'ancien code, qui la purgent au même instant.
    """
    client = _redis()
    if client is None:
        return False
    try:
        now = _now()
        stamp = now
        if expires_in_s is not None:
            stamp = now - (RESERVATION_TTL_S - max(0.0, min(float(expires_in_s),
                                                              float(RESERVATION_TTL_S))))
        client.hset(_LEDGER_KEY, owner, f"{gb:.3f}:{stamp:.0f}")
        client.hsetnx(_LOADED_KEY, owner, f"{now:.0f}")
        if allocated:
            client.hset(_ALLOC_KEY, owner,
                        str(_OUTSIDE_TORCH_PID if allocated == OUTSIDE_TORCH else os.getpid()))
            client.hdel(_CARD_USED_KEY, owner)
        else:
            client.hdel(_ALLOC_KEY, owner)
            # L'occupation de la carte à l'annonce : une fois, avant que le détenteur n'alloue.
            if client.hget(_CARD_USED_KEY, owner) is None:
                used = _card_reading()[1]
                if used is not None:
                    client.hset(_CARD_USED_KEY, owner, f"{used:.3f}")
        # Le détenteur écrit lui-même sa ligne : on note où vit son pid, pour qu'un lecteur du
        # même espace puisse constater sa MORT sans attendre le TTL (`_reservations_raw`).
        space = _pid_space()
        if space and owner_pid(owner) == os.getpid():
            client.hset(_PID_SPACE_KEY, owner, space)
        for key in (_LEDGER_KEY, *_SIDE_KEYS):
            client.expire(key, RESERVATION_TTL_S * 2)
        _note_seen(client, owner, now)
        return True
    except Exception as exc:
        logger.debug(f"[ResourceGovernor] reserve_vram({owner}) : {exc}")
        return False


def release_reservation(owner: str) -> bool:
    """
    Libère la RÉSERVATION de `owner` dans le registre Redis. Sans effet s'il n'en avait pas.

    ⚠ NE TOUCHE PAS AU GPU — c'est de la comptabilité, pas un déchargement. Le vrai
    déchargement est `model_manager.services.memory_manager.MemoryManager.release_vram()`.

    Renommée le 2026-08-04 : les deux fonctions s'appelaient `release_vram` avec des sémantiques
    OPPOSÉES (l'une écrit une ligne de registre, l'autre vide la VRAM). Un appel confondu ne
    libérait rien, ou déchargeait tout — et rien dans le nom ne permettait de s'en apercevoir.
    """
    client = _redis()
    if client is None:
        return False
    try:
        # Registre d'abord, annexes ensuite : entre les deux, une ligne absente ne compte pour
        # rien. L'usage et le chargement partent avec elle (2026-09-14) : un modèle rechargé
        # plus tard par le même détenteur n'hérite plus de l'inactivité de sa vie antérieure.
        client.hdel(_LEDGER_KEY, owner)
        for key in _SIDE_KEYS:
            client.hdel(key, owner)
        return True
    except Exception as exc:
        logger.debug(f"[ResourceGovernor] release_reservation({owner}) : {exc}")
        return False


#: Alias RÉTROCOMPATIBLE, à retirer une fois les appelants hors-dépôt (le cas échéant) migrés.
#: Conservé parce qu'un `release_vram` absent échouerait à l'import — donc au démarrage — alors
#: que le renommage vise justement à éviter les accidents.
release_vram = release_reservation


@contextmanager
def vram_reservation(owner: str, gb: float):
    """
    Réserve `gb` pour la DURÉE d'un bloc, puis libère — y compris si le bloc lève.

    Destiné aux consommateurs de VRAM qui ne sont PAS des `BaseModelBackend` résidents :
    typiquement un **sous-processus** (MuseTalk, CodeFormer) ou un **service séparé** (TTS).
    Leur empreinte est invisible du process appelant — sans déclaration, le gouverneur croit
    la VRAM libre et laisse démarrer une autre tâche GPU par-dessus. C'est exactement le
    scénario qui a produit les kernel panics du 29/07.

    La ligne est RAFRAÎCHIE toutes les `RESERVATION_HEARTBEAT_S` tant que le bloc dure
    (2026-09-14). Cette docstring disait « appelants bornés à 10 et 30 min » : audio.cpp,
    arrivé depuis, attend jusqu'à `1800 + 30 × durée` s — sa réservation expirait en pleine
    génération. Le TTL ne protège plus que du process MORT, qui n'a plus de battement.

        with vram_reservation(f"avatarizer.musetalk:{os.getpid()}", 8.0):
            subprocess.run([...], timeout=600)
    """
    import threading

    stop = threading.Event()

    def _beat():
        while not stop.wait(RESERVATION_HEARTBEAT_S):
            reserve_vram(owner, gb)

    reserve_vram(owner, gb)
    battement = threading.Thread(target=_beat, daemon=True, name=f"vram-reservation:{owner}")
    battement.start()
    try:
        yield
    finally:
        # Arrêter le battement AVANT de libérer : sinon une republication tardive recréerait
        # une ligne fantôme pour une heure. Le délai couvre un appel Redis bloqué (2 s × 2).
        stop.set()
        battement.join(timeout=10)
        release_reservation(owner)


# ---------------------------------------------------------------------------
# PLACES CPU — l'admission d'un calcul CPU (2026-12-20)
# ---------------------------------------------------------------------------
# Décision de Fabien du 2026-12-20 (« oui pour le gouverneur avec places CPU », `WAMA_DATA_WORLD
# §11.8bis` point 8) : le monde Data calcule surtout sur le processeur, et rien ne bornait le
# nombre de calculs simultanés. Un calcul qui DÉCLARE `cost={'cpu_bound': True}` (`FunctionSpec`)
# prend une PLACE avant de tourner et la rend après ; sans place libre, il attend. Le compte est
# PARTAGÉ (Redis, comme le registre VRAM) : il vaut pour tous les processus — workers, Studio.
# Une place est un CHAMP NUMÉROTÉ du registre, pris par `HSETNX` : l'écriture est atomique, deux
# candidats ne prennent jamais la même (revérification du 2026-12-20 : la première forme, écrire
# puis relire, en admettait deux). La ligne porte `<détenteur>|<admis>|<battement>|<espace de pid>` ;
# un détenteur vivant la rafraîchit, un détenteur MORT sort sans attendre le TTL (même règle que
# le registre VRAM, `_dead_in_space`), une ligne sans battement sort au TTL.
# LA MÉMOIRE VIVE (2026-12-25 ; décision de Fabien du 2026-12-14 : elle « doit entrer dans l'admission,
# à côté de la VRAM ») : au-dessus du seuil haut, un calcul n'est plus admis à CÔTÉ d'un autre — il
# attend que celui-ci finisse. Seul, il part toujours : la mémoire peut être tenue par autre chose que
# des calculs (des modèles déchargés), et l'attendre bloquerait sans fin.

_CPU_KEY = "wama:cpu:places"
#: Cœurs laissés au serveur web, à la base et au système quand `WAMA_CPU_PLACES` n'est pas posé.
CPU_RESERVED_CORES = 2
CPU_PLACE_TTL_S = RESERVATION_TTL_S
CPU_PLACE_HEARTBEAT_S = RESERVATION_HEARTBEAT_S
CPU_WAIT_POLL_S = 0.5


def cpu_places() -> int:
    """Le nombre de calculs CPU admis en même temps : `WAMA_CPU_PLACES`, sinon les cœurs du
    processus moins `CPU_RESERVED_CORES` (au moins 1)."""
    raw = os.environ.get("WAMA_CPU_PLACES", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return max(1, (os.cpu_count() or 1) - CPU_RESERVED_CORES)


def ram_ceiling_percent() -> float:
    """La part de mémoire vive occupée au-delà de laquelle un seul calcul tourne à la fois :
    `WAMA_RAM_MAX_PERCENT`, sinon le seuil haut de WAMA (`memory_monitor.RAM_HIGH_PERCENT`)."""
    from wama.model_manager.services.memory_monitor import RAM_HIGH_PERCENT
    try:
        declared = float(os.environ.get("WAMA_RAM_MAX_PERCENT", "").strip())
    except ValueError:
        return RAM_HIGH_PERCENT
    return declared if 0 < declared <= 100 else RAM_HIGH_PERCENT


def ram_is_high() -> bool:
    """La mémoire vive de la machine où tourne ce processus (sous WSL, la VM : c'est elle qui le borne)
    dépasse-t-elle `ram_ceiling_percent` ? Illisible, elle ne borne rien, comme le registre."""
    from wama.model_manager.services.memory_monitor import WAMAMemoryMonitor
    return WAMAMemoryMonitor.get_ram_usage().percent > ram_ceiling_percent()


def cpu_holders() -> dict[str, float]:
    """Les places TENUES : `{détenteur: instant d'admission}`, les lignes mortes retirées."""
    client = _redis()
    return {} if client is None else {
        holder: admitted for holder, admitted in _cpu_live(client, _now()).values()}


def _cpu_line(holder: str, admitted: float, beat: float) -> str:
    return f"{holder}|{admitted:.3f}|{beat:.3f}|{_pid_space() or ''}"


def _cpu_live(client, now: float) -> dict[str, tuple[str, float]]:
    """`{place: (détenteur, admis)}` des places vivantes ; les lignes illisibles, sans battement
    depuis le TTL ou tenues par un process mort sont retirées."""
    live, dead, spaces = {}, [], {}
    for raw_slot, raw in (client.hgetall(_CPU_KEY) or {}).items():
        slot = raw_slot.decode() if isinstance(raw_slot, bytes) else str(raw_slot)
        text = raw.decode() if isinstance(raw, bytes) else str(raw)
        try:
            holder, admitted, beat, space = text.rsplit('|', 3)
            admitted, beat = float(admitted), float(beat)
        except ValueError:
            dead.append(slot)
            continue
        if now - beat > CPU_PLACE_TTL_S:
            dead.append(slot)
            continue
        live[slot] = (holder, admitted)
        spaces[holder] = space
    gone = _dead_in_space(spaces)
    dead += [slot for slot, (holder, _) in live.items() if holder in gone]
    if dead:
        client.hdel(_CPU_KEY, *dead)
    return {slot: line for slot, line in live.items() if slot not in dead}


def _cpu_try_take(client, holder: str, places: int) -> str | None:
    """La place prise par `holder` (son numéro), ou None quand toutes sont tenues — ou quand la mémoire
    vive est haute et qu'un autre calcul tourne. Il ne reste alors que la place 0 : deux candidats
    arrivés ensemble ne la prennent pas tous les deux (`HSETNX`)."""
    now = _now()
    taken = _cpu_live(client, now)
    if ram_is_high():
        if taken:
            return None
        places = 1
    for slot in map(str, range(places)):
        if slot not in taken and client.hsetnx(_CPU_KEY, slot, _cpu_line(holder, now, now)):
            client.expire(_CPU_KEY, CPU_PLACE_TTL_S * 2)
            return slot
    return None


def _cpu_give_back(client, slot: str, holder: str) -> None:
    """Rend la place `slot` si `holder` la tient encore (une ligne retirée puis reprise par un
    autre n'est jamais effacée par l'ancien détenteur)."""
    if _cpu_holder_of(client.hget(_CPU_KEY, slot)) == holder:
        client.hdel(_CPU_KEY, slot)


def _cpu_holder_of(raw) -> str:
    text = raw.decode() if isinstance(raw, bytes) else (raw or '')
    return text.rsplit('|', 3)[0]


@contextmanager
def cpu_place(label: str, on_wait=None):
    """Tient une place CPU le temps d'un bloc — attend qu'une se libère, la rend même si le bloc
    lève. Sans Redis, ou registre illisible, rien ne borne (comme le registre VRAM) : le calcul
    tourne, et on le dit. Une erreur qui n'est PAS du registre (fin de durée d'une tâche) passe.

    `on_wait(attend)` (2026-12-25) : appelé avec True à chaque tour d'attente, puis une fois avec
    False quand l'attente finit — la card le dit (`process_runs.follow_wait`), et ce qu'il lève (un
    lancement arrêté) met fin à l'attente. L'attente n'est pas du travail : elle recule la durée max
    de l'étape (`model_loads.waited`), qui aurait arrêté comme « bloqué » un calcul qui attend."""
    import threading
    import time
    import uuid

    from redis.exceptions import RedisError

    from wama.common.utils import model_loads

    client = _redis()
    if client is None:
        yield
        return
    holder = f"{label}:{os.getpid()}#{uuid.uuid4().hex[:8]}"
    places, waited, slot, readable = cpu_places(), False, None, True
    while True:
        turn = time.monotonic()
        try:
            slot = _cpu_try_take(client, holder, places)
        except RedisError as exc:
            logger.warning(f"[ResourceGovernor] place CPU de {label} non comptée : {exc}")
            readable = False
        if slot is not None or not readable:
            break
        if not waited:
            logger.info(f"[ResourceGovernor] {label} attend une place CPU ({places} au plus"
                        f"{', une seule : mémoire vive haute' if ram_is_high() else ''})")
            waited = True
        if on_wait is not None:
            on_wait(True)
        time.sleep(CPU_WAIT_POLL_S)
        model_loads.waited(time.monotonic() - turn)
    if not readable:
        if waited and on_wait is not None:
            on_wait(False)
        yield
        return
    admitted = _now()
    stop = threading.Event()

    def _beat():
        while not stop.wait(CPU_PLACE_HEARTBEAT_S):
            try:
                if _cpu_holder_of(client.hget(_CPU_KEY, slot)) == holder:
                    client.hset(_CPU_KEY, slot, _cpu_line(holder, admitted, _now()))
                    client.expire(_CPU_KEY, CPU_PLACE_TTL_S * 2)
            except RedisError:
                pass

    beat = threading.Thread(target=_beat, daemon=True, name=f"cpu-place:{holder}")
    beat.start()
    try:
        if waited and on_wait is not None:
            on_wait(False)
        yield
    finally:
        stop.set()
        beat.join(timeout=10)
        try:
            _cpu_give_back(client, slot, holder)
        except RedisError as exc:
            logger.debug(f"[ResourceGovernor] place CPU de {label} : {exc}")


def reservations(exclude: str | None = None) -> dict[str, float]:
    """
    Réservations VIVANTES (Go par owner). Les lignes plus vieilles que
    `RESERVATION_TTL_S` sont ignorées ET purgées : elles viennent d'un process
    mort sans libérer.
    """
    return {owner: gb for owner, (gb, _) in _reservations_raw(exclude=exclude).items()}


def _reservations_raw(exclude: str | None = None) -> dict[str, tuple[float, float]]:
    """Réservations vivantes AVEC leur horodatage : owner → (Go, posé_le).

    Le timestamp sert de repli d'inactivité pour un modèle chargé mais jamais
    utilisé (`idle_models`) — `reservations()` n'expose que les Go pour ne pas
    changer son contrat.
    """
    client = _redis()
    if client is None:
        return {}
    try:
        raw = client.hgetall(_LEDGER_KEY) or {}
    except Exception:
        return {}

    alive, stale, now = {}, [], _now()
    dead = _dead_owners([k.decode() if isinstance(k, bytes) else str(k) for k in raw], client)
    for key, value in raw.items():
        owner = key.decode() if isinstance(key, bytes) else str(key)
        text = value.decode() if isinstance(value, bytes) else str(value)
        try:
            gb_text, stamp_text = text.split(":", 1)
            gb, stamp = float(gb_text), float(stamp_text)
        except ValueError:
            stale.append(owner)
            continue
        if now - stamp > RESERVATION_TTL_S or owner in dead:
            stale.append(owner)
            continue
        if owner != exclude:
            alive[owner] = (gb, stamp)

    if stale:
        try:
            client.hdel(_LEDGER_KEY, *stale)
            for key in _SIDE_KEYS:           # usage, marqueur alloué, chargement : suivent leur ligne
                client.hdel(key, *stale)
            logger.info(f"[ResourceGovernor] réservations périmées purgées : {stale}"
                        + (f" (process mort : {sorted(dead)})" if dead else ''))
        except Exception:
            pass
    return alive


def _dead_owners(owners, client) -> set:
    """Owners dont le process écrivain est MORT, constaté depuis le même espace de pid.

    ⚠⚠ LE DÉFAUT MESURÉ (2026-09-29). Après une relance de WAMA, `/model_manager/` affichait
    « 4 modèles chargés » et « 7 inactifs » : 8 lignes au registre pour 4 modèles, dont QUATRE
    tenues par des pid morts (l'ancien worker GPU et l'ancien service TTS). Elles survivaient
    jusqu'à `RESERVATION_TTL_S` (1 h) — et pendant cette heure elles ne faussaient pas que
    l'affichage : ~24 Go FANTÔMES retranchés de la VRAM libre du tirage et de la garde.
    Le TTL sanctionne un process mort, mais une heure trop tard.

    Constat POSITIF seulement : même espace de pid (marqueur posé par l'écrivain), pid absent.
    Pas de marqueur (ligne posée par un tiers, ancien code, autre hôte) → on ne conclut rien. Un
    pid RÉUTILISÉ se lit vivant : c'est le côté sûr de l'asymétrie (`process_control._pid_alive`).
    """
    here = _pid_space()
    if not here or not owners:
        return set()
    try:
        spaces = {(k.decode() if isinstance(k, bytes) else str(k)):
                  (v.decode() if isinstance(v, bytes) else str(v))
                  for k, v in (client.hgetall(_PID_SPACE_KEY) or {}).items()}
    except Exception:
        return set()
    return _dead_in_space({owner: spaces.get(owner) for owner in owners})


def _dead_in_space(spaces: dict) -> set:
    """`{détenteur: espace de pid noté par l'écrivain}` → les détenteurs dont le pid est MORT dans
    l'espace de CE process. La règle de `_dead_owners`, partagée avec les places CPU (2026-12-20)."""
    here = _pid_space()
    if not here:
        return set()
    from wama.common.utils.process_control import _pid_alive
    dead = set()
    for owner, space in spaces.items():
        pid = owner_pid(owner)
        if pid and space == here and not _pid_alive(pid):
            dead.add(owner)
    return dead


def reserved_gb(exclude: str | None = None) -> float:
    """Total BRUT réservé, tous détenteurs et process confondus (sauf `exclude`).

    ⚠ Ne pas le retrancher d'une sonde : il contient aussi les empreintes que la sonde voit déjà.
    Pour « combien retrancher », c'est `unseen_reserved_gb(probe)` (2026-09-14)."""
    return sum(reservations(exclude=exclude).values())


def line_age_s(owner: str) -> float | None:
    """Secondes depuis le PREMIER dépôt de la ligne de `owner` (`_LOADED_KEY` : son chargement,
    ou l'annonce qui le précède — le battement ne le réécrit pas), None sans ligne. Ce qui
    distingue une annonce fraîche d'un modèle parti (`refresh_ollama_residency`, 2026-10-20)."""
    client = _redis()
    if client is None:
        return None
    try:
        raw = client.hget(_LOADED_KEY, owner)
        return None if raw is None else max(0.0, _now() - float(
            raw.decode() if isinstance(raw, bytes) else raw))
    except Exception:
        return None


#: Sépare détenteur et modèle dans la clé d'owner (cf. `common.backends.base`).
#: `#` et non `:` : les clés de catalogue en contiennent (`anonymizer:yolo:yolo11n.pt`).
OWNER_MODEL_SEP = '#'


def resident_models() -> dict[str, float]:
    """
    Modèles actuellement RÉSIDENTS en VRAM — `AIModel.model_key` → Go — tous process
    confondus (workers Celery, service TTS, web).

    C'est la réponse à une question à laquelle `AIModel.is_loaded` ne pouvait pas
    répondre : un booléen en base n'est écrit par personne (aucun `is_loaded=True` dans
    le dépôt) et surtout un modèle vit dans le process qui l'a chargé — un singleton
    Python n'est jamais visible d'un autre process. Le registre partagé, lui, l'est,
    et ses lignes expirent seules si un worker meurt sans libérer.

    Les détenteurs qui ne déclarent pas de modèle (sous-processus MuseTalk/CodeFormer
    via `vram_reservation`) sont ignorés : ils occupent de la VRAM sans qu'un modèle du
    catalogue soit résident — c'est `reserved_gb()` qui les compte, et `other_holders()` qui
    les NOMME (2026-11-02).
    """
    par_modele: dict[str, float] = {}
    for owner, gb in reservations().items():
        for cle in model_keys_of(owner):
            # Somme : le même modèle peut être résident dans PLUSIEURS process
            # (deux workers GPU), et chacun en occupe sa propre empreinte.
            par_modele[cle] = par_modele.get(cle, 0.0) + gb
    return par_modele


#: Préfixe d'un suffixe d'owner qui porte le NOM LOCAL du modèle (celui que le backend
#: connaît), et non sa clé catalogue — résolu à la LECTURE (2026-09-14).
OWNER_LOCAL_NAME_PREFIX = '@'


def model_keys_of(owner: str) -> list[str]:
    """Clés catalogue du modèle porté par une clé d'owner — [] s'il n'en porte pas, ou si le
    nom ne se résout pas.

    Deux formes de suffixe :
    - une clé catalogue (`ollama-host#ollama:gemma3:4b`) ;
    - `@<nom local>`, publié par le contrat de backend : le process qui charge (service TTS
      compris, SANS ORM) ne sait que sa classe et le nom qu'il sert ; la clé se résout ici, dans
      un process Django (`backends.manager.catalog_keys_for_owner`). Jusqu'au 2026-09-14 la
      source se déduisait du chemin du module : `common:<id>` pour 101 modèles, 0 juste.
    Un nom qui désigne plusieurs clés (Whisper, servi pour describer ET transcriber) les rend
    toutes.
    """
    if OWNER_MODEL_SEP not in owner:
        return []
    suffixe = owner.split(OWNER_MODEL_SEP, 1)[1].strip()
    if not suffixe:
        return []
    if not suffixe.startswith(OWNER_LOCAL_NAME_PREFIX):
        return [suffixe]
    try:
        from wama.common.backends.manager import catalog_keys_for_owner
        return list(catalog_keys_for_owner(owner))
    except Exception:
        return []


def model_key_of(owner: str) -> str | None:
    """Première clé de `model_keys_of` — pour un appelant qui n'en attend qu'une."""
    cles = model_keys_of(owner)
    return cles[0] if cles else None


def resident_here_gb(model_key: str) -> float:
    """Go que CE process tient déjà pour `model_key` (ses backends résidents) — 0.0 sinon.

    Un chargement de ce modèle ici serait IDEMPOTENT (`BaseModelBackend.load`) : ces Go ne sont
    pas un besoin. Écrit le 2026-10-14 pour l'attente de VRAM au grain du PROCESS (squelette de
    tâche) : le rendu du composer suit sa partition, même modèle, même worker — le pilote ne voit
    plus libres les Go que la partition vient de charger, et sans ce décompte le rendu attendrait
    pour toujours le modèle qu'il tient déjà. Le même cas existait d'une card à la suivante.
    Seul CE process compte : un modèle résident dans un autre (service TTS, Ollama hôte, un
    second worker) ne se partage pas avec un chargement d'ici."""
    if not model_key:
        return 0.0
    me = os.getpid()
    return sum(gb for owner, gb in reservations().items()
               if owner_pid(owner) == me and model_key in model_keys_of(owner))


#: Détenteur des lignes de résidence de l'OLLAMA HÔTE (service séparé, lu par `/api/ps`).
OLLAMA_HOST_OWNER_PREFIX = f"ollama-host{OWNER_MODEL_SEP}"


def ollama_host_owner(name: str) -> str:
    """Clé d'owner de la résidence du modèle Ollama `name` — UNE ligne par modèle résident.

    La convention ne s'écrit qu'ICI (2026-09-14) : la synchro du catalogue la pose, et la voie
    qui décharge Ollama (`MemoryManager.unload_model`, qu'olmOCR emprunte) la retire — elle
    l'ignorait jusque-là, laissant une ligne fantôme jusqu'à la synchro suivante. Depuis le
    2026-10-20 le client des vecteurs y ANNONCE aussi sa résidence, au lieu d'une seconde ligne
    `vectors-<espace>#…` qui comptait deux fois le même modèle.
    """
    return f"{OLLAMA_HOST_OWNER_PREFIX}ollama:{name}"


#: La source `ollama` du registre des sources (`external_sources.SOURCES`) : le `SERVED_BY` d'un
#: moteur dont l'Ollama hôte charge les modèles. Ses lignes n'ont pas de pid, elles se reconnaissent
#: à leur préfixe (`OLLAMA_HOST_OWNER_PREFIX`).
OLLAMA_HOST_SOURCE = 'ollama'


def tenant_pid(name: str) -> int | None:
    """Pid du process qui sert le tenant `name` (`_TENANTS_KEY`), None s'il ne s'est pas déclaré."""
    client = _redis()
    if client is None or not name:
        return None
    try:
        raw = client.hget(_TENANTS_KEY, name)
        return int(raw.decode() if isinstance(raw, bytes) else raw) if raw is not None else None
    except Exception:
        return None


def _name_tenant(name: str) -> None:
    """Le process courant sert le tenant `name` (relu par `served_resident_gb`)."""
    client = _redis()
    if client is None or not name:
        return
    try:
        client.hset(_TENANTS_KEY, name, str(os.getpid()))
        client.expire(_TENANTS_KEY, RESERVATION_TTL_S * 2)
    except Exception:
        logger.debug("[ResourceGovernor] tenant %s non déclaré", name, exc_info=True)


def served_resident_gb(model_key: str, served_by: str = '') -> float:
    """Go déjà résidents pour `model_key` DANS LE PROCESS QUI LE SERVIRA — 0.0 sinon.

    `served_by` est le `SERVED_BY` de son moteur (`backends.manager.served_by_for_key`) : vide, le
    modèle se charge dans le process appelant (`resident_here_gb`) ; un service (`tts_service`,
    `privacy_service`), ses lignes se reconnaissent au pid qu'il a déclaré (`tenant_pid`) ; l'Ollama
    hôte, à leur préfixe. Ces Go ne sont pas un besoin de la tâche : son service ne rechargera pas
    ce qu'il tient. Écrit le 2026-11-05 — depuis la lecture de la carte (2026-11-04), une tâche du
    synthesizer attendait 11,5 Go pour un Higgs que le service de voix tenait déjà (9,39 libres) ;
    `resident_here_gb` ne comptait que le worker, qui ne charge jamais Higgs.
    ⚠ Un résident d'un AUTRE process que celui qui servira ne compte pas : Whisper tenu par le
    service de voix pour la conversation n'épargne rien au transcriber, qui charge le sien."""
    if not model_key:
        return 0.0
    if not served_by:
        return resident_here_gb(model_key)
    if served_by == OLLAMA_HOST_SOURCE:
        def serves(owner):
            return owner.startswith(OLLAMA_HOST_OWNER_PREFIX)
    else:
        pid = tenant_pid(served_by)
        if pid is None:
            return 0.0

        def serves(owner):
            return owner_pid(owner) == pid
    return sum(gb for owner, gb in reservations().items()
               if serves(owner) and model_key in model_keys_of(owner))


def _allocated_by() -> dict[str, int]:
    """owner → pid dont l'allocateur torch tient DÉJÀ l'empreinte, `_OUTSIDE_TORCH_PID` si elle
    est prise hors de tout allocateur torch (cf. `_ALLOC_KEY`)."""
    client = _redis()
    if client is None:
        return {}
    try:
        raw = client.hgetall(_ALLOC_KEY) or {}
    except Exception:
        return {}
    out: dict[str, int] = {}
    for k, v in raw.items():
        try:
            out[k.decode() if isinstance(k, bytes) else str(k)] = int(
                v.decode() if isinstance(v, bytes) else v)
        except (TypeError, ValueError):
            continue
    return out


def unseen_reserved_gb(probe: str = 'card', exclude: str | None = None, *,
                       card_used_gb=None) -> float:
    """
    VRAM réservée que la SONDE `probe` ne voit pas encore — la seule part à lui retrancher.

    Une ligne du registre est soit une ANNONCE (sous-processus, juge de prospection, embedder :
    posée AVANT d'allouer), soit une empreinte DÉJÀ PRISE (`_wrap_load` publie APRÈS la mesure).
    Retrancher la seconde d'une sonde qui la voit déjà la compte deux fois : c'est le défaut
    mesuré le 2026-09-14 — `effective_free_gb`, `MemoryManager._free_vram_gb` et
    `get_free_vram_gb` retranchaient tout le registre, résidents compris.

    - `probe='card'` — `card_free_gb`, la carte entière : voit toute empreinte prise, on ne
      retranche que les annonces ;
    - `probe='process'` — total − `memory_allocated` de CE process : ne voit que ce que l'allocateur
      torch de ce process tient, on retranche tout le reste.

    Une ANNONCE se réalise pendant que son détenteur alloue (un sous-processus, un backend
    paresseux) : la carte en voit alors une part. `probe='card'` ne lui retranche que le RESTE —
    ce que la carte a pris depuis l'annonce (`_CARD_USED_KEY`), moins les empreintes publiées
    depuis et les annonces plus récentes, qui l'expliquent autrement (`_announcements_unseen`).
    ⚠ Corrigé le 2026-11-05, cette docstring disait « compter un sous-processus deux fois pendant
    qu'il tourne est prudent » : mesuré, un sous-processus annoncé à 14 Go qui en tenait 6,89
    laissait voir 0 Go libre à une carte qui en avait 6,89 — et le reste de la machine attendait.
    `card_used_gb` : l'occupation de la carte déjà lue par l'appelant (une lecture de moins).
    """
    if probe not in ('card', 'process'):
        raise ValueError(f"sonde inconnue : {probe!r} (attendu 'card' ou 'process')")
    # Marqueurs lus AVANT les lignes : une ligne publiée entre les deux lectures est comptée
    # comme annonce (prudent), jamais l'inverse.
    alloues = _allocated_by()
    pid = os.getpid()
    lines = reservations(exclude=exclude)
    if probe == 'process':
        return sum(gb for owner, gb in lines.items() if alloues.get(owner) != pid)
    announced = {owner: gb for owner, gb in lines.items() if owner not in alloues}
    if not announced:
        return 0.0
    if card_used_gb is None:
        card_used_gb = _card_reading()[1]
    return sum(_announcements_unseen(announced, lines, alloues, card_used_gb).values())


def _announcements_unseen(announced: dict, lines: dict, allocated: dict,
                          card_used_gb) -> dict[str, float]:
    """Pour chaque annonce, la part que la carte ne voit pas encore : son montant moins ce que la
    carte a pris depuis elle et que rien d'autre n'explique — les empreintes publiées depuis, et
    les annonces plus récentes, servies d'abord (une croissance ne s'attribue qu'une fois).
    Sans occupation de la carte, ou sans relevé à l'annonce (posée par un code plus ancien) :
    l'annonce entière. Une libération pendant l'intervalle diminue la croissance, donc compte
    l'annonce plus entière — le côté prudent ; seule une occupation que le registre ne nomme pas
    (bureau Windows) qui GRANDIT dans l'intervalle se lirait comme réalisée."""
    if card_used_gb is None:
        return dict(announced)
    client = _redis()
    if client is None:
        return dict(announced)

    def _floats(key):
        try:
            raw = client.hgetall(key) or {}
        except Exception:
            return {}
        out = {}
        for k, v in raw.items():
            try:
                out[k.decode() if isinstance(k, bytes) else str(k)] = float(
                    v.decode() if isinstance(v, bytes) else v)
            except (TypeError, ValueError):
                continue
        return out

    at_announce, loaded_at = _floats(_CARD_USED_KEY), _floats(_LOADED_KEY)
    taken = [(loaded_at.get(owner, 0.0), gb) for owner, gb in lines.items() if owner in allocated]
    unseen, served = {}, []                    # `served` : (annoncée le, part réalisée)
    for owner in sorted(announced, key=lambda o: loaded_at.get(o, 0.0), reverse=True):
        gb, since, base = announced[owner], loaded_at.get(owner), at_announce.get(owner)
        if since is None or base is None:
            unseen[owner] = gb
            continue
        growth = (float(card_used_gb) - base
                  - sum(g for t, g in taken if t > since)
                  - sum(s for t, s in served if t >= since))
        realised = min(gb, max(0.0, growth))
        served.append((since, realised))
        unseen[owner] = gb - realised
    return unseen


def mark_used(owner: str) -> bool:
    """Horodate le dernier USAGE de `owner` (appelé à chaque `process()` d'un backend).

    Sans ce signal, « inactif » ne peut pas se distinguer de « chargé » : c'est ce qui
    manquait à `WAMAMemoryTracker`, dont le champ `last_used` existait mais que personne
    n'alimentait (aucun appel à `register_model` dans le dépôt).
    """
    client = _redis()
    if client is None:
        return False
    try:
        now = _now()
        client.hset(_USED_KEY, owner, f"{now:.0f}")
        client.expire(_USED_KEY, RESERVATION_TTL_S * 2)
        _note_seen(client, owner, now)
        return True
    except Exception as exc:
        logger.debug(f"[ResourceGovernor] mark_used({owner}) : {exc}")
        return False


#: Empreintes MESURÉES au chargement, en attente d'être rendues au catalogue : owner → "go:ts"
#: (2026-09-14). Hash SÉPARÉ et HORS `_SIDE_KEYS` : une mesure SURVIT à la libération de sa
#: réservation — un modèle peut être déchargé bien avant le passage de
#: `model_manager.persist_measured_vram` (toutes les 10 min).
_MEASURED_KEY = "wama:vram:measured"
MEASURED_TTL_S = 24 * 3600


def record_measured_vram(owner: str, gb: float) -> bool:
    """Consigne une empreinte MESURÉE au chargement de `owner` — jamais une valeur déclarée.

    Deux mesureurs, chacun pour une mesure FRAÎCHE et concluante :
    - `_wrap_load` : l'allocateur torch du process qui charge, ou à défaut ce que son contexte
      CUDA a perdu (CTranslate2, onnxruntime) ;
    - `ModelRegistry.measure_ollama_load` (2026-10-20) : l'écart de la CARTE autour d'un
      chargement de l'Ollama hôte, que l'allocateur ne voit pas — détenteur `ollama_host_owner` ;
      appelé par les espaces de vecteurs, `llm_utils.ollama_chat`, le tour de l'assistant, le
      client de vision (`vision_probe`, le Describer compris) et la chauffe du banc.
    La clé catalogue se résout plus tard, à la persistance (process Django) : le service TTS,
    qui mesure aussi, n'a pas d'ORM.
    """
    client = _redis()
    if client is None:
        return False
    try:
        client.hset(_MEASURED_KEY, owner, f"{gb:.3f}:{_now():.0f}")
        client.expire(_MEASURED_KEY, MEASURED_TTL_S)
        return True
    except Exception as exc:
        logger.debug(f"[ResourceGovernor] record_measured_vram({owner}) : {exc}")
        return False


def measured_vram() -> dict[str, tuple[float, float]]:
    """Mesures en attente de persistance : owner → (Go, horodatage). Lignes illisibles ignorées."""
    client = _redis()
    if client is None:
        return {}
    try:
        raw = client.hgetall(_MEASURED_KEY) or {}
    except Exception:
        return {}
    out: dict[str, tuple[float, float]] = {}
    for k, v in raw.items():
        owner = k.decode() if isinstance(k, bytes) else str(k)
        text = v.decode() if isinstance(v, bytes) else str(v)
        try:
            gb_text, stamp_text = text.split(":", 1)
            out[owner] = (float(gb_text), float(stamp_text))
        except ValueError:
            continue
    return out


def forget_measured_vram(rendues: dict) -> int:
    """Oublie les mesures RENDUES au catalogue — `rendues` : owner → horodatage lu.

    Une ligne dont l'horodatage a changé entre la lecture et l'oubli (nouveau chargement mesuré
    entre-temps) est GARDÉE : elle sera rendue au passage suivant au lieu d'être perdue.
    """
    return _forget_unchanged(_MEASURED_KEY, rendues, lambda text: text.split(":", 1)[1])


def _forget_unchanged(key: str, rendered: dict, stamp_of) -> int:
    """Retire de `key` les lignes RENDUES (`owner → horodatage lu`) dont l'horodatage n'a pas bougé
    depuis la lecture (`stamp_of(texte)`) ; une ligne réécrite entre-temps reste pour le passage
    suivant. Corps commun des mesures et des usages."""
    client = _redis()
    if client is None or not rendered:
        return 0
    forgotten = 0
    for owner, stamp in rendered.items():
        try:
            cur = client.hget(key, owner)
            if cur is None:
                continue
            text = cur.decode() if isinstance(cur, bytes) else str(cur)
            if float(stamp_of(text)) == float(stamp):
                forgotten += client.hdel(key, owner)
        except Exception:
            continue
    return forgotten


#: Derniers USAGES vus, en attente d'être rendus au catalogue (`AIModel.last_used_at`) : owner →
#: horodatage (2026-12-06, demande de Fabien : « vérifier si un modèle n'est plus utilisé nulle part
#: dans WAMA et proposer de le désinstaller »). Écrit à chaque détention (`reserve_vram` : un
#: backend qui charge, un sous-processus, la résidence de l'Ollama hôte rafraîchie) et à chaque
#: usage (`mark_used`). Hash SÉPARÉ, hors `_SIDE_KEYS` comme les mesures : un usage survit à la
#: libération de la ligne, jusqu'au passage de `model_manager.persist_model_usage` (10 min). Une
#: semaine au plus : le hash entier si ce passage ne vient pas, chaque entrée qu'il ne sait pas
#: résoudre sinon (comptée sur sa date — l'expiration du hash est repoussée à chaque écriture).
_SEEN_KEY = "wama:models:seen"
SEEN_TTL_S = 7 * 24 * 3600


def _note_seen(client, owner: str, now: float) -> None:
    """Horodate l'usage de `owner` dans le hash des usages. Ne lève jamais."""
    try:
        client.hset(_SEEN_KEY, owner, f"{now:.0f}")
        client.expire(_SEEN_KEY, SEEN_TTL_S)
    except Exception as exc:
        logger.debug(f"[ResourceGovernor] usage de {owner} non noté : {exc}")


def seen_models() -> dict[str, float]:
    """Usages en attente d'être rendus au catalogue : owner → horodatage. Lignes illisibles ignorées."""
    client = _redis()
    if client is None:
        return {}
    try:
        raw = client.hgetall(_SEEN_KEY) or {}
    except Exception:
        return {}
    out: dict[str, float] = {}
    for k, v in raw.items():
        try:
            out[k.decode() if isinstance(k, bytes) else str(k)] = float(
                v.decode() if isinstance(v, bytes) else v)
        except (TypeError, ValueError):
            continue
    return out


def forget_seen(rendered: dict) -> int:
    """Oublie les usages RENDUS au catalogue (`owner → horodatage lu`) ; un usage plus récent, noté
    entre la lecture et l'oubli, reste."""
    return _forget_unchanged(_SEEN_KEY, rendered, lambda text: text)


def idle_models(idle_threshold_s: int = 300) -> list[dict]:
    """
    Modèles RÉSIDENTS inactifs depuis plus de `idle_threshold_s`, tous process confondus.

    Un modèle chargé mais jamais utilisé compte son inactivité depuis son CHARGEMENT :
    sans ce repli il paraîtrait éternellement actif, alors que c'est le cas le plus
    typique d'occupation inutile (préchargement suivi d'aucune demande).
    """
    client = _redis()
    usages: dict[str, float] = {}
    charges: dict[str, float] = {}
    if client is not None:
        for cible, key in ((usages, _USED_KEY), (charges, _LOADED_KEY)):
            try:
                for k, v in (client.hgetall(key) or {}).items():
                    owner = k.decode() if isinstance(k, bytes) else str(k)
                    try:
                        cible[owner] = float(v.decode() if isinstance(v, bytes) else v)
                    except (TypeError, ValueError):
                        continue
            except Exception:
                pass

    now, out = _now(), []
    for owner, (gb, pose_le) in _reservations_raw().items():
        cles = model_keys_of(owner)
        if not cles:
            continue                      # détenteur sans modèle (sous-processus) ou non résolu
        # Dernier usage, sinon le CHARGEMENT — et non l'horodatage de la ligne, que le battement
        # réécrit toutes les 10 min (2026-09-14). La ligne ne sert plus de repli qu'aux lignes
        # posées par un process resté sur l'ancien code, sans `_LOADED_KEY`.
        dernier = usages.get(owner) or charges.get(owner) or pose_le
        inactif = now - dernier
        if inactif >= idle_threshold_s:
            for cle in cles:              # un même poids servi sous deux clés : une ligne chacune
                out.append({
                    'model_key': cle,
                    'owner': owner,
                    'vram_gb': round(gb, 2),
                    'idle_seconds': int(inactif),
                    'idle_minutes': round(inactif / 60, 1),
                    'jamais_utilise': owner not in usages,
                })
    return sorted(out, key=lambda d: -d['idle_seconds'])


def _card_reading() -> tuple:
    """`(libre, occupé)` en Go de la carte la plus libre (nvidia-smi), `(None, None)` si elle ne se
    lit pas ; l'occupé vaut None quand le relevé ne le porte pas. N'ouvre aucun contexte CUDA."""
    try:
        from wama.common.services.system_monitor import SystemMonitor
        gpus = [g for g in (SystemMonitor.get_gpu_info() or []) if g.get('memory_free_gb') is not None]
    except Exception:
        return None, None
    if not gpus:
        return None, None
    card = max(gpus, key=lambda g: float(g['memory_free_gb']))
    used = card.get('memory_used_gb')
    return float(card['memory_free_gb']), (float(used) if used is not None else None)


def card_free_gb() -> float | None:
    """VRAM libre de la CARTE (nvidia-smi), tous occupants confondus : les process de WAMA, ses
    services, l'Ollama hôte, le bureau Windows. None si elle ne se lit pas. La carte la plus libre
    s'il y en a plusieurs, comme `get_free_vram_gb`. N'ouvre aucun contexte CUDA."""
    return _card_reading()[0]


def card_used_gb() -> float | None:
    """Mémoire OCCUPÉE de la carte (nvidia-smi), tous occupants confondus ; None si elle ne se lit
    pas. C'est la seule mesure de ce que TensorFlow y prend : `nvidia-smi` par processus rend [N/A]
    sous WSL, et son compteur à lui ne dit pas ce qu'il garde (`BaseModelBackend.NO_TORCH_IN_PROCESS`)."""
    return _card_reading()[1]


def card_ceiling_gb() -> float | None:
    """Ce que la carte peut libérer AU MIEUX : son libre, plus ce que les détenteurs du registre y
    tiennent déjà (ils se déchargent, `obtain_vram` ; un sous-processus finit) — donc la carte moins
    ce qu'aucune ligne ne nomme. None si elle ne se lit pas. Une MESURE à chaque appel, jamais une
    constante : 20,3 Go le 2026-11-05, 20,6 le 2026-12-22.

    Écrit le 2026-11-05 : `fits_alone` comparait au TOTAL de la carte. Mesuré ce jour-là, 3,3 Go
    occupés sans ligne et 0,41 Go que le pilote se réserve laissaient 20,3 Go au mieux sur 23,99 :
    FLUX.1-dev (22,17) « tenait seul » et attendait sans fin une place qui ne viendrait jamais.
    ⚠ Ce qu'aucune ligne ne nomme est surtout À WAMA (mesuré le 2026-12-22, compteurs « GPU Process
    Memory » de Windows : 2,95 Go sans ligne) : le CONTEXTE CUDA de chaque processus qui pose le
    plafond (`configure_cuda_process`), 386 Mio même sans modèle (mesuré sur un processus neuf), ici
    quatre workers ; la part hors poids des deux services qui tiennent un modèle (~1 Go) ; le bureau
    Windows ne pesait qu'environ 0,65 Go. Une libération décharge les POIDS, pas ces contextes —
    d'où leur place hors du plafond. Cette docstring les disait « bureau Windows, contextes CUDA ».
    Depuis le soir même, le plafond attend la PREMIÈRE ALLOCATION (`configure_cuda_process`) : seuls
    les processus qui ont touché la carte y tiennent encore un contexte."""
    free, used = _card_reading()
    if free is None:
        return None
    ceiling = free - unseen_reserved_gb('card', card_used_gb=used) + reserved_gb()
    total = total_vram_gb()
    return min(total, ceiling) if total > 0 else ceiling


def effective_free_gb(exclude: str | None = None) -> float:
    """
    VRAM réellement disponible = ce que la CARTE a de libre, MOINS ce que des process ont
    ANNONCÉ sans l'avoir encore pris (`unseen_reserved_gb('card')`).

    ⚠ Corrigé le 2026-11-04 : la sonde était `torch.cuda.mem_get_info`, supposée voir toute la
    machine. Mesuré sous WSL2, elle ne voit que CE process : 4 Go tenus par un autre process et
    Whisper chargé dans un autre lui prennent 0 Mo, alors que `nvidia-smi` les voit. D'où deux
    erreurs de sens contraire : le worker comptait deux fois son propre Whisper (vu par la sonde,
    retranché en annonce, et pour 10 Go déclarés quand il en prend 3,66 — il se voyait 1,2 Go
    libres pour ~8 réels), et les empreintes torch des AUTRES process n'étaient comptées nulle part.
    Le libre est celui que dit le pilote (`memory.free`, lu par `SystemMonitor.get_gpu_info`) depuis le
    2026-11-05 : total − used le surestimait de `memory.reserved` (422 Mio mesurés).

    Sans nvidia-smi, repli sur `mem_get_info` : il voit au moins ce process, le registre dit le reste.
    """
    free, used = _card_reading()
    if free is not None:
        return max(0.0, free - unseen_reserved_gb('card', exclude=exclude, card_used_gb=used))
    try:
        import torch

        if not torch.cuda.is_available():
            return 0.0
        own_view_gb = torch.cuda.mem_get_info()[0] / (1024 ** 3)
    except Exception:
        return 0.0
    return max(0.0, own_view_gb - unseen_reserved_gb('process', exclude=exclude))


# ---------------------------------------------------------------------------
# 2 bis. Mode « dépannage GPU » (WAMA_GPU_SAFE_MODE) — réduction de la superposition
# de charges sur le GPU partagé hôte/WSL, le temps de diagnostiquer les crashs hôte
# (INFRA_WSL_VS_WINDOWS §crashs). Interrupteur de CONDITIONS : OFF = comportement
# nominal à l'octet. Le gouverneur est le DOMICILE de cette politique — les
# consommateurs (pipeline de prompts, backends sous-processus) l'interrogent ici.
# ---------------------------------------------------------------------------

def gpu_safe_mode() -> bool:
    """Vrai si le mode dépannage GPU est actif (settings/env `WAMA_GPU_SAFE_MODE`)."""
    from django.conf import settings
    return bool(getattr(settings, 'WAMA_GPU_SAFE_MODE', False))


def pipeline_keep_alive() -> str | None:
    """
    `keep_alive` à passer aux appels Ollama de la pipeline de prompts : '0' en mode
    dépannage (le modèle LLM est déchargé sitôt la réponse rendue, au lieu de rester
    résident ~5 min pendant que la génération GPU monte en charge), None sinon
    (= défaut Ollama, comportement nominal).
    """
    return '0' if gpu_safe_mode() else None


def wait_for_free_vram(needed_gb: float, *, timeout_s: float = 180.0,
                       poll_s: float = 5.0, exclude: str | None = None,
                       console=None) -> tuple[bool, float]:
    """
    Attend que `effective_free_gb()` atteigne `needed_gb`, puis rend (True, mesure).
    À l'épuisement du délai : (False, dernière mesure) — au CALLER de refuser EN LE
    DISANT (jamais un défaut silencieux). Ne décharge rien : un modèle de l'Ollama hôte part
    de lui-même (keep_alive), celui d'un worker ou d'un service non (`make_room` les fait partir).
    """
    import time
    fin = time.monotonic() + max(0.0, timeout_s)
    libre = effective_free_gb(exclude=exclude)
    while libre < needed_gb:
        if time.monotonic() >= fin:
            return False, libre
        msg = (f"[ResourceGovernor] VRAM mesurée {libre:.1f} Go < {needed_gb:.1f} Go requis "
               f"— attente (mode dépannage GPU)")
        logger.info(msg)
        if console:
            try:
                console(msg)
            except Exception:
                pass
        time.sleep(poll_s)
        libre = effective_free_gb(exclude=exclude)
    return True, libre


# ---------------------------------------------------------------------------
# 2 ter. TENANTS, TÂCHES EN COURS et DEMANDES DE LIBÉRATION — chantier B1 (2026-09-20)
# ---------------------------------------------------------------------------
# Décisions de Fabien (16/09, reformulées le 20/09 — `ROADMAP §Gouvernance`, bloc B1/B2/B3) :
# une tâche qui ne tient pas dans la VRAM libre ATTEND (illimité) que les résidences se
# libèrent d'elles-mêmes (`make_room`, depuis le 2026-12-28 : jusque-là aucune ne le faisait) ; libérer TOUTE la carte n'intervient que sur ACCORD EXPLICITE de
# l'utilisateur ; un service (TTS, worker, retranscription live à venir) se DÉCLARE au
# gouverneur — nom, occupé ?, décharger, recharger — rien n'est câblé en dur ; le gouverneur
# décide, tous les chemins passent par lui.
#
# Ce que le registre ne savait pas dire avant ce bloc, mesuré le 20/09 : les TÂCHES en cours
# (lues jusque-là dans les statuts `RUNNING` des tables d'app, invisibles d'ici) ; « occupé »
# (un verrou du service TTS n'était visible que de lui) ; et surtout le DÉCHARGEMENT restait
# LOCAL au process (`base.unload_live_backends`, `MemoryManager.release_vram`) — « canal de
# requête inter-process : conçu, non implémenté » (ROADMAP :546). Le canal est ci-dessous : une
# DEMANDE écrite dans Redis, servie par chaque tenant dans son propre process, acquittée ; la
# vérité finale reste la sonde (`effective_free_gb`), jamais le nombre d'acquittements.
#
# Formats : hashs NEUFS, valeurs JSON (la contrainte `"<go>:<ts>"` ne vaut que pour la ligne
# de réservation, lue par des process restés sur l'ancien code).

_TASKS_KEY = "wama:vram:tasks"          # jeton → {app, item, gb, tenant, ts, ttl}
_BUSY_KEY = "wama:vram:busy"            # tenant → ts du dernier « occupé » déclaré
_REQUESTS_KEY = "wama:vram:requests"    # id → {gb, requester, reason, ts}
_ACKS_KEY = "wama:vram:acks"            # id → {tenant: {freed, busy, ts}}
_GRANTS_KEY = "wama:vram:grants"        # "app:item" → ts de l'accord explicite de l'utilisateur

#: Un tenant est « occupé » s'il l'a dit, ou si l'un de ses résidents a servi, depuis moins de
#: cette fenêtre (proposition du 20/09 : un modèle temps réel qui parle est occupé tant qu'il
#: parle ; passée la minute, il ne l'est plus).
BUSY_WINDOW_S = 60
#: Une demande de libération non close meurt seule (requérant mort).
REQUEST_TTL_S = 15 * 60
#: Un accord explicite de l'utilisateur vaut pour l'item, un jour — pas pour toujours.
GRANT_TTL_S = 24 * 3600
#: Le TTL d'une ligne « tâche en cours » posée sans durée (`task_started(max_s=None)`). Le
#: squelette pose celle de l'étape et la prolonge de chaque chargement (`task_extend`, 2026-12-22) :
#: la ligne expire avec l'étape au lieu d'un jour entier ; sans durée max (`max_s=0`), elle vit
#: autant que son worker.
TASK_DEFAULT_MAX_S = 30 * 60


def tenant_id() -> str:
    """Identité d'un TENANT = un process (le worker gpu, le service TTS, gunicorn…). Les clés
    d'owner du contrat portent ce pid (`<Classe>:<pid>#…`) : c'est ce qui relie un résident à
    son tenant sans table."""
    return str(os.getpid())


def tenant_of_owner(owner: str) -> str | None:
    """Tenant (pid) d'une clé d'owner du contrat, None pour une ligne sans process (Ollama hôte)."""
    import re
    m = re.search(r':(\d+)(?:#|$)', owner or '')
    return m.group(1) if m else None


def fits_alone(needed_gb: float) -> bool | None:
    """`needed_gb` tiendrait-il sur la carte vidée de WAMA (`card_ceiling_gb`) ? None sans GPU (on
    ne conclut pas d'une absence). C'est le premier des trois cas de Fabien (20/09) : ce qui ne
    tient pas même seul ne se sélectionne pas et ne se lance pas — aucune attente ne changera ce
    que la carte peut libérer. Sans relevé de la carte, son total, comme avant le 2026-11-05."""
    total = total_vram_gb()
    if total <= 0:
        return None
    ceiling = card_ceiling_gb()
    return float(needed_gb) <= (ceiling if ceiling is not None else total)


@dataclass(frozen=True)
class PrecisionChoice:
    """La précision de chargement retenue par le gouverneur (`chosen_precision`)."""

    precision: object            # `backends.base.LoadPrecision`
    peak_gb: float               # son pic, ce que la garde demande
    faithful_gb: float           # le pic de la plus fidèle que le moteur déclare
    room_gb: float | None        # ce que la carte peut libérer au mieux (`card_ceiling_gb`)
    reduced: bool                # une précision moins fidèle que la première déclarée


def chosen_precision(model_key: str, backend=None, *, fits_now: bool = False):
    """La précision dans laquelle `model_key` se chargera — décidée ICI, pas par le moteur
    (`ROADMAP §Gouvernance`, point 5 ; accord de Fabien le 2026-11-05).

    Parmi les précisions que son moteur DÉCLARE (`load_precisions`) et sait appliquer dans ce
    process (`LoadPrecision.available`), la plus FIDÈLE dont le pic (`memory_manager.reduced_peak_gb`)
    tient, avec la marge de la machine (`FULL_GPU_MIN_FREE_GB`), dans ce que la carte peut libérer au
    mieux (`card_ceiling_gb`). Recalculée à chaque lancement, jamais mémorisée : la même déclaration
    rend les poids pleins sur une carte qui les tient. Aucune ne tient : la plus réduite — la garde
    la refuse alors en le disant.
    `fits_now` (le chargement) : et qui tient dans le libre de l'INSTANT, pour ne jamais charger plus
    fidèle que ce que la garde a admis si la carte a changé entre-temps.
    None : le moteur ne déclare rien, ou les poids de ses composants ne sont pas relevés.

    Mesuré le 2026-11-05 (FLUX.1-dev, 20,3 Go au mieux) : la règle du moteur, sur la RAM, prenait
    les poids pleins (22,17) ou le 8 bits (20,2 alloués, OOM), et jamais le 4 bits, seul à tenir."""
    if not model_key:
        return None
    if backend is None:
        from wama.common.backends.manager import backend_for_key
        backend = backend_for_key(model_key)
    if backend is None:
        return None
    from wama.common.utils.model_keys import backend_model_id
    try:
        declared = [p for p in backend.load_precisions(backend_model_id(model_key)) if p.available()]
    except Exception:
        logger.warning("[ResourceGovernor] précisions de %s illisibles", model_key, exc_info=True)
        return None
    if not declared:
        return None
    try:
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=model_key).first()
    except Exception:
        return None
    if row is None:
        return None
    from wama.model_manager.services.memory_manager import (
        FULL_GPU_MIN_FREE_GB, backbone_row, peaks_from_weights, reduced_peak_gb, replacing_weights)
    # Un ADAPTATEUR (la LoRA logo) se charge sur sa dorsale : c'est elle qu'on réduit, son propre
    # fichier s'y ajoute (option B de `memory_manager.model_footprint_gb`, décision du 2026-09-21).
    # Une variante qui REMPLACE des composants de sa dorsale (ACE-Step SFT) : l'anatomie fusionnée.
    backbone = backbone_row(row)
    merged = replacing_weights(row, backbone) if backbone is not None else None
    weights = merged or ((backbone if backbone is not None else row).extra_info or {}).get('weights') or {}
    own_gb = (peaks_from_weights((row.extra_info or {}).get('weights') or {}).get('full', 0.0)
              if backbone is not None and merged is None else 0.0)
    offload = bool(getattr(backend, 'OFFLOADS', False))
    # Une précision aux poids publiés à part (un GGUF) se pèse à leur taille déclarée.
    peaks = [(p, reduced_peak_gb(weights, p, offload=offload, reduced_gb=p.weights_gb()))
             for p in declared]
    peaks = [(p, round(gb + own_gb, 2)) for p, gb in peaks if gb]
    if not peaks:
        return None
    room = card_ceiling_gb()
    if room is None:
        room = total_vram_gb() or None
    free_now = effective_free_gb() if fits_now else None
    pick = next(((p, gb) for p, gb in peaks
                 if (room is None or gb + FULL_GPU_MIN_FREE_GB <= room)
                 and (free_now is None or gb <= free_now)), peaks[-1])
    return PrecisionChoice(precision=pick[0], peak_gb=pick[1], faithful_gb=peaks[0][1],
                           room_gb=room, reduced=pick[0] is not peaks[0][0])


def _hash_json(key: str) -> dict:
    client = _redis()
    if client is None:
        return {}
    import json
    try:
        raw = client.hgetall(key) or {}
    except Exception:
        return {}
    out = {}
    for k, v in raw.items():
        name = k.decode() if isinstance(k, bytes) else str(k)
        try:
            out[name] = json.loads(v.decode() if isinstance(v, bytes) else v)
        except (TypeError, ValueError):
            continue
    return out


def _hset_json(key: str, field: str, value: dict, ttl_s: float = RESERVATION_TTL_S * 2) -> bool:
    client = _redis()
    if client is None:
        return False
    import json
    try:
        client.hset(key, field, json.dumps(value))
        client.expire(key, int(ttl_s))
        return True
    except Exception as exc:
        logger.debug(f"[ResourceGovernor] {key}[{field}] : {exc}")
        return False


def _hdel(key: str, *fields) -> None:
    client = _redis()
    if client is None or not fields:
        return
    try:
        client.hdel(key, *fields)
    except Exception:
        pass


# ── Tâches en cours ─────────────────────────────────────────────────────────────────────

def task_started(app_id: str, item_id, needed_gb: float = 0.0, *,
                 max_s: float | None = None, process: str = '') -> str:
    """Déclare une tâche GPU EN COURS ; rend son jeton. Posé par le squelette commun autour de
    la glu (`run_item_task`) — un seul point, aucune app. La ligne expire d'elle-même à
    `max_s` (défaut `TASK_DEFAULT_MAX_S`) : un worker mort ne laisse pas une tâche fantôme.

    Depuis le 2026-10-14 la ligne vaut pour UN PROCESS de la card (`process`, la clé du
    `ProcessSpec`) : le squelette ne la pose qu'autour d'un process qui sollicite la carte — la
    conversion du converter ou le floutage de l'anonymizer ne sont plus « une tâche GPU »."""
    tenant = tenant_id()
    token = f"{app_id}:{item_id}:{tenant}"
    # Où vit le pid du `tenant` : un lecteur du même espace constate sa MORT sans attendre `ttl`
    # (jumeau de `_dead_owners`, 2026-09-29). Posé seulement quand le tenant EST le pid de
    # l'écrivain — même règle que `reserve_vram` : on n'atteste que ce qu'on sait de soi.
    pid_space = _pid_space() if tenant == str(os.getpid()) else None
    ttl = float(max_s if max_s is not None else TASK_DEFAULT_MAX_S)
    if ttl <= 0 and not pid_space:
        # `max_s=0` : aucune durée max (la règle de la page « Seuils et limites » le permet) — la
        # ligne vit alors autant que son worker, ce qui ne se constate qu'avec son espace de pid.
        ttl = TASK_DEFAULT_MAX_S
    line = {
        'app': app_id, 'item': item_id, 'gb': round(float(needed_gb or 0.0), 3),
        'tenant': tenant, 'ts': _now(), 'ttl': max(ttl, 0.0),
    }
    if process:
        line['process'] = process
    if pid_space:
        line['pid_space'] = pid_space
    _hset_json(_TASKS_KEY, token, line)
    return token


def task_finished(token: str) -> None:
    _hdel(_TASKS_KEY, token)


def task_extend(token: str, seconds: float) -> bool:
    """Prolonge de `seconds` la ligne « tâche en cours » de `token` : un modèle s'est chargé
    pendant l'étape, et son chargement ne compte pas dans sa durée max (`task_skeleton._time_guard`,
    2026-12-22) — la ligne expirerait sinon avant la fin d'une étape vivante, et la carte paraîtrait
    libre. Rend True si la ligne existait."""
    line = _hash_json(_TASKS_KEY).get(token)
    if not line:
        return False
    if _line_ttl(line) <= 0:
        return True                   # une ligne sans durée max vit autant que son worker
    line['ttl'] = _line_ttl(line) + max(0.0, float(seconds or 0))
    return _hset_json(_TASKS_KEY, token, line)


def _line_ttl(line: dict) -> float:
    """La durée de vie d'une ligne « tâche en cours » : 0 = autant que son worker (`task_started`)."""
    ttl = line.get('ttl')
    return float(ttl) if ttl is not None else float(TASK_DEFAULT_MAX_S)


def release_cached_vram(error=None) -> bool:
    """Rend à la carte ce que l'allocateur CUDA de CE process garde en cache sans s'en servir —
    les activations d'un calcul fini ou interrompu. Les poids des modèles gardés chargés restent :
    seuls les blocs LIBRES repartent. Rend True quand le cache a été vidé.

    Appelé par le squelette à la fin de CHAQUE process GPU, et avant de juger la place qui manque
    (`make_room`) : 2026-12-28, 13,4 Go gardés 48 min après des réussites, que rien ne rendait. Il ne
    l'était d'abord qu'à l'issue d'une tâche en échec (2026-12-16, Fabien : « vide le cache
    CUDA dans le squelette »). Mesuré le jour même : une card de l'Enhancer tombée en « CUDA out of
    memory » laissait 22 Go au worker GPU, sans tâche en cours — la carte restait pleine pour tous
    jusqu'à une demande de libération. Chaque backend vidait le cache à sa façon après SON travail,
    rien ne le faisait après un échec. `gc.collect()` d'abord : les cadres d'une trace d'erreur
    forment des cycles qui retiennent encore les tenseurs. `error` : l'erreur du calcul, encore en vol —
    ses cadres sont vidés, et ceux de ce qu'elle enveloppe (`raise … from exc`).

    N'importe jamais torch : un process qui n'a pas initialisé CUDA n'a rien à rendre. Chaque carte
    du process est vidée. LE geste de WAMA pour vider ce cache (revérification du 2026-12-16) : la
    libération après déchargement (`MemoryManager.release_vram`), le bouton « Clear GPU »
    (`MemoryManager.clear_gpu_memory`) et le nettoyeur (`WAMAMemoryCleaner.clear_gpu_cache`)
    l'appellent ; chacun le refaisait à sa façon."""
    import sys
    torch = sys.modules.get('torch')
    if torch is None:
        return False
    try:
        if not torch.cuda.is_initialized():
            return False
        import gc
        import traceback
        while error is not None:
            traceback.clear_frames(error.__traceback__)
            error = error.__cause__ or error.__context__
        gc.collect()
        for index in range(torch.cuda.device_count()):
            with torch.cuda.device(index):
                torch.cuda.empty_cache()
        _return_freed_ram()
        return True
    except Exception:
        logger.debug("[ResourceGovernor] vidage du cache CUDA ignoré", exc_info=True)
        return False


def _return_freed_ram() -> None:
    """Rend au système la mémoire vive que ce process a libérée : la bibliothèque C la garde pour elle. Mesuré le 2026-12-30,
    un modèle 3D déchargé : 14,4 Go encore pris par le process, 3,2 Go après ce geste. Rien à faire hors de Linux."""
    import ctypes
    import sys
    if sys.platform == 'linux':
        ctypes.CDLL(None).malloc_trim(0)


def running_tasks() -> list[dict]:
    """Tâches GPU en cours, tous process confondus — lignes expirées purgées, ET lignes dont le
    worker est MORT (constat positif, même espace de pid).

    ⚠ LE JUMEAU DE `_dead_owners` (relevé par une autre instance le 2026-09-29) : la ligne d'un
    worker tué restait « en cours » jusqu'à son `ttl` — 3 h pour le transcriber. Mesuré :
    `transcriber:741:734725`, tâche en SUCCESS depuis longtemps, comptée en cours ; deux tâches
    à la fois sur le worker gpu `solo`, file globale et `gpu_is_busy()` faussés. Même règle que
    le registre VRAM : sans marqueur d'espace, on ne conclut rien et le `ttl` garde."""
    from wama.common.utils.process_control import _pid_alive
    here = _pid_space()
    now, alive, stale = _now(), [], []
    for token, line in _hash_json(_TASKS_KEY).items():
        try:
            ttl = _line_ttl(line)
            if ttl > 0 and now - float(line.get('ts', 0)) > ttl:
                stale.append(token)
                continue
        except (TypeError, ValueError):
            stale.append(token)
            continue
        tenant = str(line.get('tenant') or '')
        if (here and line.get('pid_space') == here and tenant.isdigit()
                and not _pid_alive(int(tenant))):
            stale.append(token)
            continue
        alive.append({'token': token, **line})
    _hdel(_TASKS_KEY, *stale)
    return alive


# ── Occupé ─────────────────────────────────────────────────────────────────────────────

def mark_busy(tenant: str | None = None) -> bool:
    """Un tenant se déclare OCCUPÉ (le service TTS quand son verrou de synthèse est pris)."""
    return _hset_json(_BUSY_KEY, tenant or tenant_id(), {'ts': _now()})


def clear_busy(tenant: str | None = None) -> None:
    _hdel(_BUSY_KEY, tenant or tenant_id())


def busy_tenants(window_s: float = BUSY_WINDOW_S) -> set[str]:
    """Tenants occupés : déclarés depuis moins de `window_s`, ou dont un résident a SERVI depuis
    moins de `window_s` (`mark_used`, émis à chaque `process()` d'un backend du contrat)."""
    now, out = _now(), set()
    for tenant, line in _hash_json(_BUSY_KEY).items():
        try:
            if now - float(line.get('ts', 0)) < window_s:
                out.add(tenant)
        except (TypeError, ValueError):
            continue
    client = _redis()
    if client is not None:
        try:
            for k, v in (client.hgetall(_USED_KEY) or {}).items():
                owner = k.decode() if isinstance(k, bytes) else str(k)
                stamp = float(v.decode() if isinstance(v, bytes) else v)
                tenant = tenant_of_owner(owner)
                if tenant and now - stamp < window_s:
                    out.add(tenant)
        except Exception:
            pass
    return out


def gpu_is_busy(window_s: float = BUSY_WINDOW_S, *, exclude_tenant: str | None = None) -> bool:
    """Une tâche tourne, ou un tenant sert — hors `exclude_tenant` (le requérant lui-même)."""
    me = exclude_tenant
    if any(t.get('tenant') != me for t in running_tasks()):
        return True
    return bool(busy_tenants(window_s) - ({me} if me else set()))


# ── Accord explicite de l'utilisateur ──────────────────────────────────────────────────

def _grant_key(app_id: str, item_id) -> str:
    return f"{app_id}:{item_id}"


def grant_release(app_id: str, item_id, user_id=None) -> bool:
    """L'utilisateur ACCEPTE que toute la carte soit libérée pour CET item (bouton de la card en
    attente). Sans cet accord, le gouverneur attend ; il ne décharge jamais d'office."""
    return _hset_json(_GRANTS_KEY, _grant_key(app_id, item_id),
                      {'ts': _now(), 'user': user_id}, ttl_s=GRANT_TTL_S)


def revoke_grant(app_id: str, item_id) -> None:
    _hdel(_GRANTS_KEY, _grant_key(app_id, item_id))


def release_granted(app_id: str, item_id) -> dict | None:
    """L'accord vivant pour cet item (`{'ts', 'user'}`), ou None. C'est le squelette — qui connaît
    l'item — qui vérifie que `user` en est le propriétaire (ou un admin)."""
    line = _hash_json(_GRANTS_KEY).get(_grant_key(app_id, item_id))
    try:
        if line and _now() - float(line.get('ts', 0)) < GRANT_TTL_S:
            return line
    except (TypeError, ValueError):
        pass
    return None


# ── Demandes de libération (le canal inter-process) ────────────────────────────────────

def request_release(needed_gb: float, requester: str, reason: str = '', *, models=None) -> str | None:
    """Écrit une DEMANDE : « libérez ce que vous tenez, il me faut `needed_gb` ». Rend son id.
    Chaque tenant la sert dans son process (`serve_release_requests`) ; le requérant attend la
    SONDE, pas les acquittements (`obtain_vram`).

    `models` (2026-11-03) : une demande CIBLÉE — « déchargez CES modèles », le bouton du model
    manager. Seul le tenant qui les tient répond, et il n'y touche pas s'il est au travail."""
    import uuid
    request_id = uuid.uuid4().hex[:12]
    line = {'gb': round(float(needed_gb), 3), 'requester': requester, 'reason': reason or '',
            'ts': _now()}
    if models:
        line['models'] = list(models)
    ok = _hset_json(_REQUESTS_KEY, request_id, line, ttl_s=REQUEST_TTL_S * 2)
    return request_id if ok else None


def pending_release_requests() -> dict[str, dict]:
    """Demandes vivantes (id → ligne) ; les périmées sont purgées avec leurs acquittements."""
    now, alive, stale = _now(), {}, []
    for request_id, line in _hash_json(_REQUESTS_KEY).items():
        try:
            if now - float(line.get('ts', 0)) > REQUEST_TTL_S:
                stale.append(request_id)
                continue
        except (TypeError, ValueError):
            stale.append(request_id)
            continue
        alive[request_id] = line
    if stale:
        _hdel(_REQUESTS_KEY, *stale)
        _hdel(_ACKS_KEY, *stale)
    return alive


def acknowledge_release(request_id: str, tenant: str, *, freed: int = 0,
                        busy: bool = False) -> bool:
    """Un tenant dit ce qu'il a fait pour cette demande : `freed` instances déchargées, ou
    `busy` (il sert, il ne se décharge pas — le requérant attendra)."""
    acks = _hash_json(_ACKS_KEY).get(request_id) or {}
    acks[tenant] = {'freed': int(freed), 'busy': bool(busy), 'ts': _now()}
    return _hset_json(_ACKS_KEY, request_id, acks, ttl_s=REQUEST_TTL_S * 2)


def release_acks(request_id: str) -> dict:
    return _hash_json(_ACKS_KEY).get(request_id) or {}


def close_release_request(request_id: str) -> None:
    """Le requérant a ce qu'il voulait (ou renonce) : la demande disparaît, et les tenants qui
    s'étaient déchargés POUR elle peuvent restaurer (`serve_release_requests`)."""
    _hdel(_REQUESTS_KEY, request_id)
    _hdel(_ACKS_KEY, request_id)


def release_ollama_host() -> int:
    """Décharge les modèles de l'Ollama HÔTE que le registre tient résidents (`keep_alive: 0`,
    `MemoryManager.unload_model`, qui retire aussi leur ligne). Rend le nombre déchargé.

    Réservé à une libération ACCORDÉE par l'utilisateur (`obtain_vram`) : jamais d'office. Le
    suffixe de la ligne est la clé du catalogue (`ollama_host_owner`)."""
    owners = [o for o in reservations() if o.startswith(OLLAMA_HOST_OWNER_PREFIX)]
    if not owners:
        return 0
    from wama.model_manager.services.memory_manager import MemoryManager
    freed = 0
    for owner in owners:
        try:
            if MemoryManager.unload_model(owner[len(OLLAMA_HOST_OWNER_PREFIX):]):
                freed += 1
        except Exception:
            logger.debug("Déchargement de %s ignoré", owner, exc_info=True)
    return freed


def obtain_vram(needed_gb: float, requester: str, *, reason: str = '',
                timeout_s: float = 120.0, poll_s: float = 2.0, console=None,
                stop_once_answered: bool = False) -> tuple[bool, float]:
    """Demande la libération, puis ATTEND que la SONDE rende `needed_gb` (bornée : le pilote
    rend la mémoire en secondes, pas en minutes — au-delà, quelque chose ne libère pas et on le
    dit). Rend (obtenu, libre mesuré). La demande est close dans tous les cas.

    L'Ollama HÔTE n'est le tenant d'aucun process WAMA : c'est le requérant qui le décharge
    (`release_ollama_host`, 2026-11-02) — il restait jusque-là sur la carte, et la demande
    expirait au bout de `timeout_s` quand il était le détenteur qui manquait.

    `stop_once_answered` (2026-12-22) : l'attente s'arrête AVANT `timeout_s` quand plus rien n'est à
    obtenir MAINTENANT — chaque process qui écoute et tient une ligne a répondu (déchargé, ou occupé :
    il gardera ses modèles jusqu'à la fin de sa tâche) —, deux sondes de suite (le pilote rend la
    mémoire en une seconde ou deux). Une ligne d'un process qui n'écoute pas (repli de la voix dans
    gunicorn, sous-processus) ne fait pas attendre : elle ne répondra jamais. Le requérant qui veut
    attendre la fin d'une tâche REDEMANDE plus tard (la card à sa tentative suivante, une tâche de
    développement après `DIFFEREMENT_DELAI_S`) : la demande ne vit que le temps d'obtenir — c'est
    elle qui rend l'assistant muet (`release_in_progress`)."""
    import time
    request_id = request_release(needed_gb, requester, reason)
    if request_id is None:
        return False, effective_free_gb()
    release_ollama_host()
    fin = time.monotonic() + max(0.0, timeout_s)
    settled = False
    try:
        while True:
            libre = effective_free_gb()
            if libre >= needed_gb:
                return True, libre
            if stop_once_answered and _all_holders_answered(requester, request_id):
                if settled:
                    busy = sorted(t for t, a in release_acks(request_id).items() if a.get('busy'))
                    msg = (f"[ResourceGovernor] {libre:.1f} Go libres ({needed_gb:.1f} demandés) : "
                           + (f"occupés jusqu'à la fin de leur tâche : {busy}" if busy else
                              "plus rien à libérer, le reste est tenu hors des modèles"))
                    logger.info(msg)
                    if console:
                        try:
                            console(msg)
                        except Exception:
                            pass
                    return False, libre
                settled = True
            else:
                settled = False
            if time.monotonic() >= fin:
                acks = release_acks(request_id)
                occupes = sorted(t for t, a in acks.items() if a.get('busy'))
                msg = (f"[ResourceGovernor] {libre:.1f} Go libres après demande de libération "
                       f"({needed_gb:.1f} requis) — {len(acks)} tenant(s) ont répondu"
                       + (f", occupés : {occupes}" if occupes else ""))
                logger.info(msg)
                if console:
                    try:
                        console(msg)
                    except Exception:
                        pass
                return False, libre
            time.sleep(poll_s)
    finally:
        close_release_request(request_id)


def _listening_tenants() -> set[str] | None:
    """Les pids des process qui ÉCOUTENT les demandes de libération (ils se nomment au démarrage de
    leur écoute, `start_release_listener` → `_name_tenant`) ; None si le registre ne se lit pas."""
    client = _redis()
    if client is None:
        return None
    try:
        return {(v.decode() if isinstance(v, bytes) else str(v))
                for v in (client.hgetall(_TENANTS_KEY) or {}).values()}
    except Exception:
        return None


def _all_holders_answered(requester: str, request_id: str) -> bool:
    """Chaque autre process qui tient une ligne au registre ET écoute a répondu à la demande : une
    libération n'a plus rien à obtenir maintenant (`obtain_vram(stop_once_answered=True)`). Les lignes
    sans process (l'Ollama hôte) sont au requérant (`release_ollama_host`) ; celles d'un process qui
    n'écoute pas ne répondront jamais. Registre illisible : tous écoutent (on attend)."""
    listening, acks = _listening_tenants(), release_acks(request_id)
    for owner in reservations():
        tenant = tenant_of_owner(owner)
        if tenant in (None, requester) or tenant in acks:
            continue
        if listening is None or tenant in listening:
            return False
    return True


def release_in_progress() -> bool:
    """Une libération est en cours (au moins une demande vivante). L'assistant le lit pour rester
    MUET et répondre un message d'attente (Fabien, 16/09 : il charge aussi un LLM, pas seulement
    la voix — le laisser parler pendant une libération, c'est recharger ce qu'on vient de rendre).
    Décharger UN modèle (`models`) n'est pas libérer la carte : l'assistant reste libre."""
    return any(not line.get('models') for line in pending_release_requests().values())


def unload_resident(model_key: str, *, timeout_s: float = 15.0, poll_s: float = 0.5) -> tuple[bool, str]:
    """Décharge un modèle RÉSIDENT, où qu'il vive → `(déchargé, ce qu'il faut dire à l'utilisateur)`.

    Le geste du model manager (2026-11-03) : `MemoryManager.unload_model` n'agit que dans SON
    process, et un modèle vit dans celui qui l'a chargé — depuis gunicorn, décharger un modèle d'un
    worker ou d'un service échouait toujours, sans dire pourquoi. Ici : d'abord dans ce process,
    puis par le canal des tenants. Le requérant attend le REGISTRE, qui dit si le modèle est parti.
    Un tenant au travail refuse et le dit ; un process qui n'écoute pas se nomme par son silence."""
    import time

    from wama.model_manager.services.memory_manager import MemoryManager
    if MemoryManager.unload_model(model_key):
        return True, f"{model_key} déchargé."
    if model_key not in resident_models():
        return False, f"{model_key} n'est pas chargé."
    request_id = request_release(0.0, tenant_id(), reason=f"déchargement de {model_key}",
                                 models=[model_key])
    if request_id is None:
        return False, f"{model_key} : le registre de la carte est injoignable."
    fin = time.monotonic() + max(0.0, timeout_s)
    try:
        while True:
            if model_key not in resident_models():
                return True, f"{model_key} déchargé."
            acks = release_acks(request_id)
            if any(ack.get('busy') for ack in acks.values()):
                return False, (f"{model_key} sert en ce moment : il ne se décharge pas sous une "
                               f"tâche en cours. Réessayez quand elle sera finie.")
            if acks and not any(ack.get('freed') for ack in acks.values()):
                return False, (f"{model_key} : le process qui le tient ne sait pas le décharger "
                               f"seul (le service de voix, par exemple, se libère en entier).")
            if time.monotonic() >= fin:
                return False, (f"{model_key} : le process qui le tient n'a pas répondu en "
                               f"{timeout_s:.0f} s (service à relancer ?).")
            time.sleep(poll_s)
    finally:
        close_release_request(request_id)


#: Un modèle d'un AUTRE process ne part pour faire de la place qu'inutilisé depuis ce délai (celui
#: d'`idle_models`) ; ceux du process qui demande n'ont pas de délai : entre deux tâches, ils ne servent à rien.
ROOM_IDLE_S = 300


def _settled_free_gb(needed_gb: float, timeout_s: float = 10.0, poll_s: float = 1.0) -> float:
    """Le libre une fois la mémoire RENDUE par le pilote : jusqu'à `needed_gb`, ou deux relevés de
    suite qui ne montent plus (une seconde ou deux, `obtain_vram`)."""
    import time
    end, free = time.monotonic() + timeout_s, effective_free_gb()
    while free < needed_gb and time.monotonic() < end:
        time.sleep(poll_s)
        seen = effective_free_gb()
        if seen <= free + 0.05:
            return max(seen, free)
        free = seen
    return free


def _leaving_models(keep=(), since: float | None = None) -> list[dict]:
    """Les modèles résidents qui peuvent partir pour faire de la place, du plus longtemps inutilisé au
    plus récent : `[{key, gb, mine}]`. Jamais une voix gardée chaude (`keep_resident`), ni un modèle de
    `keep`, ni ce que ce process a chargé ou employé depuis `since` (l'étape en cours s'en sert), ni
    celui d'un process au travail ou qui n'écoute pas les demandes, ni l'Ollama hôte (son keep_alive)."""
    from wama.common.backends.manager import backend_for_key
    me, now = tenant_id(), _now()
    at_work = busy_tenants() | {str(task.get('tenant')) for task in running_tasks()}
    listening = _listening_tenants() or set()
    spared, found = {line_owner for line_owner in reservations()
                     if set(model_keys_of(line_owner)) & set(keep)}, {}
    idle = idle_models(0)
    # Tenu aussi ailleurs, un modèle que l'étape en cours emploie se déchargerait ICI d'abord (`unload_resident`).
    in_use = set() if since is None else {
        line['model_key'] for line in idle
        if tenant_of_owner(line['owner']) == me and now - line['idle_seconds'] >= since - 1}
    for line in idle:
        owner, key, idle_s = line['owner'], line['model_key'], line['idle_seconds']
        tenant = tenant_of_owner(owner)
        if tenant is None or owner in spared or owner in found or key in in_use:
            continue
        if getattr(backend_for_key(key), 'keep_resident', False):
            spared.add(owner)                 # un même poids peut être servi sous plusieurs clés
            continue
        if tenant != me and (idle_s < ROOM_IDLE_S or tenant in at_work or tenant not in listening):
            continue
        found[owner] = {'key': key, 'gb': line['vram_gb'], 'mine': tenant == me}
    return list(found.values())


def make_room(needed_gb: float, *, keep=(), since: float | None = None,
              console=None) -> tuple[bool, float]:
    """Fait la place de `needed_gb` avec ce que plus personne n'emploie, et rien d'autre → `(obtenu,
    libre mesuré)`. D'abord la mémoire que ce process garde vide (`release_cached_vram`), puis les
    modèles inactifs, un par un, le plus longtemps inutilisé d'abord (`_leaving_models`) — aucun si,
    ensemble, ils ne suffisent pas.

    C'est le cas (b) de Fabien (20/09) : « les résidences se libèrent d'elles-mêmes ». Rien ne le
    faisait pour un worker (mesuré le 2026-12-28 : 13,4 Go de mémoire vide gardés 48 min par un worker
    sans tâche, puis des cards de 2,5 Go en attente derrière 21 Go de modèles inactifs) : le battement des
    lignes les tient vivantes, et le nettoyeur, dans le serveur web, n'atteint pas les workers. Libérer
    TOUTE la carte, voix et modèles en service compris, reste le cas (c), sur accord (`obtain_vram`)."""
    release_cached_vram()
    free = effective_free_gb()
    if free >= needed_gb:
        return True, free
    leaving = _leaving_models(keep, since)
    if free + sum(model['gb'] for model in leaving) < needed_gb:
        return False, free
    from wama.model_manager.services.memory_manager import MemoryManager
    for model in leaving:
        key = model['key']
        gone = MemoryManager.unload_model(key) if model['mine'] else unload_resident(key)[0]
        if not gone:
            continue
        free = _settled_free_gb(needed_gb)
        msg = f"Place faite sur la carte : {key} déchargé (inutilisé), {free:.1f} Go libres."
        logger.info("[ResourceGovernor] %s", msg)
        if console:
            console(msg)
        if free >= needed_gb:
            return True, free
    return False, free


def holders_summary(limit: int = 4) -> str:
    """Une phrase pour l'utilisateur : QUI tient QUOI — modèles résidents (Go) et tâches en cours.
    C'est l'information qui manquait à la card « En attente de ressources » : sans elle, l'attente
    ressemble à une panne et l'utilisateur renonce (Fabien, 20/09)."""
    parts = []
    residents = sorted(resident_models().items(), key=lambda kv: -kv[1])
    if residents:
        shown = ', '.join(f"{k} ({gb:.1f} Go)" for k, gb in residents[:limit])
        extra = len(residents) - limit
        parts.append("résidents : " + shown + (f" +{extra}" if extra > 0 else ''))
    others = sorted(other_holders().items(), key=lambda kv: -kv[1])
    if others:
        parts.append("autres détenteurs : " + ', '.join(
            f"{name} ({gb:.1f} Go)" for name, gb in others[:limit]))
    tasks = running_tasks()
    if tasks:
        parts.append("en cours : " + ', '.join(
            f"{t['app']} #{t['item']}" + (f" ({t['process']})" if t.get('process') else '')
            for t in tasks[:limit]))
    return ' ; '.join(parts)


def other_holders() -> dict[str, float]:
    """Ce qui tient de la VRAM SANS être un modèle du catalogue — nom lisible → Go : un
    sous-processus (`avatarizer.musetalk:<pid>` → `avatarizer.musetalk`), un juge, ou un backend
    dont le nom local ne se résout pas (`…Backend:<pid>#@nom` → `nom`).

    `resident_models` les écarte, à raison (aucun modèle n'y est résident) ; mais jusqu'au
    2026-11-02 RIEN ne les montrait : la card « En attente de ressources » et le panneau du
    model manager taisaient les 8 Go de MuseTalk, et l'attente ressemblait à une panne."""
    out: dict[str, float] = {}
    for owner, gb in reservations().items():
        if model_keys_of(owner):
            continue
        holder, sep, local = owner.partition(OWNER_MODEL_SEP)
        name = local.lstrip('@') if sep and local.strip('@') else holder.rsplit(':', 1)[0]
        out[name] = out.get(name, 0.0) + gb
    return out


# ── Durée max d'UNE étape : un DÉTECTEUR de tâche morte ────────────────────────────────
# Décision de Fabien du 2026-12-22 : « une durée max calculée et non fixe, proportionnelle à l'ETA
# par exemple et hors temps de chargement du modèle. Une génération de vidéo peut prendre des
# heures. Cette durée max est là pour vérifier si une tâche est morte. » Elle remplace les minutes
# FIXES (16/09 : 30 min par défaut, réglables au profil ; 24/09 : par modèle au model manager ;
# 180 min au transcriber, 120 à l'imager — retirées, `REMOVAL_LEDGER R315`), qui ne servaient
# qu'à rattraper une durée qui ne suivait pas la taille du travail.
#
# La règle se règle sur la page « Seuils et limites » (`accounts/limits.py`, réglages d'instance) ;
# chaque étape d'un lancement est gardée par le squelette commun (`task_skeleton._time_guard`), qui
# la réarme avec la durée max de l'étape et la recule de chaque chargement de modèle mesuré.
# ⚠ Mesuré le 20/09 : `--pool=solo` N'HONORE AUCUNE limite Celery (`celery/concurrency/solo.py:29`,
# `'timeouts': ()`) — la garde est celle du squelette.
#
# Valeurs mesurées le 2026-12-23 sur 183 lancements réels (durée réelle, chargement compris, contre
# la durée prévue du travail) : un facteur 3 en aurait arrêté un VIVANT (17 min pour 5 prévues), un
# facteur 4 aucun — d'où 4, avec un plancher de 15 min (`settings.WAMA_TASK_*`).


@dataclass(frozen=True)
class TaskTimeRule:
    """La règle de la durée max d'une étape, lue une fois par lancement (`task_time_rule`).
    `factor` : multiple de la durée prévue, décimal (la page le pose en %, `task_eta_percent` ; 0 =
    aucune durée max) ; `floor_s` : jamais moins ; `fallback_s` : la durée max d'une étape dont la
    durée n'est pas encore connue."""
    factor: float
    floor_s: float
    fallback_s: float

    def limit_s(self, expected_s: float | None = None) -> float:
        """La durée max d'une étape dont le TRAVAIL doit durer `expected_s` (None : inconnu)."""
        if self.factor <= 0:
            return 0.0
        if expected_s and expected_s > 0:
            return max(self.floor_s, self.factor * float(expected_s))
        return max(self.floor_s, self.fallback_s)

    @property
    def between_s(self) -> float:
        """Avant la première étape et entre deux étapes : le plancher (0 sans durée max)."""
        return self.floor_s if self.factor > 0 else 0.0


def task_time_rule(rules=None) -> TaskTimeRule:
    """La règle EN VIGUEUR, telle que la page « Seuils et limites » la pose (sinon les réglages
    d'instance de `settings.py`)."""
    from wama.accounts import limits
    rules = limits.load_rules() if rules is None else rules
    return TaskTimeRule(
        factor=max(0, limits.general_rule(limits.TASK_ETA_PERCENT, rules)) / 100.0,
        floor_s=60.0 * max(0, limits.general_rule(limits.TASK_FLOOR_MINUTES, rules)),
        fallback_s=60.0 * max(0, limits.general_rule(limits.TASK_FALLBACK_MINUTES, rules)))


# ── Le tenant : déclaré, jamais câblé ──────────────────────────────────────────────────

class Tenant:
    """Ce qu'un process qui tient de la VRAM DÉCLARE au gouverneur : son nom, comment savoir
    s'il est occupé, comment se décharger, comment se recharger après. Le worker Celery et le
    service TTS en instancient un ; un service futur aussi — sans toucher au gouverneur.

    `unload()` rend le nombre d'instances déchargées ; `restore()` est appelé une fois la
    demande CLOSE, seulement si ce tenant s'est déchargé pour elle (le TTS recharge ses
    `keep_resident`, un worker ne recharge rien : ses modèles reviennent au prochain usage) ;
    `is_busy()` : True = « je sers, je ne me décharge pas maintenant » (le requérant attend).
    `unload_model(clé)` (2026-11-03) : décharger UN modèle, rend vrai s'il l'a fait ; un tenant qui
    ne le déclare pas ne sert pas les demandes ciblées."""

    def __init__(self, name: str, *, unload, restore=None, is_busy=None, unload_model=None):
        self.name = name
        self._unload = unload
        self._restore = restore
        self._is_busy = is_busy
        self._unload_model = unload_model
        self.unloaded_for: set[str] = set()

    def is_busy(self) -> bool:
        try:
            return bool(self._is_busy()) if self._is_busy else False
        except Exception:
            return True                  # dans le doute, on ne décharge pas

    def unload(self) -> int:
        return int(self._unload() or 0)

    def restore(self) -> None:
        if self._restore:
            self._restore()

    def unload_models(self, keys) -> int:
        if not self._unload_model:
            return 0
        return sum(1 for key in keys if self._unload_model(key))


def _at_work(tenant: Tenant, me: str) -> bool:
    """Ce tenant est-il au travail ? Ce qu'il DÉCLARE (`is_busy`, le verrou du service de voix), son
    dernier usage (`busy_tenants`), ou une tâche que le squelette a posée à son nom (`running_tasks`)
    — le worker `solo` n'est jamais « occupé » de lui-même. Une seule lecture pour les demandes
    ciblées ET complètes : la complète ne lisait que `is_busy` (relu à contexte neuf le 2026-12-22),
    et le worker se serait déchargé sous sa tâche en cours."""
    return (tenant.is_busy() or me in busy_tenants()
            or any(str(task.get('tenant')) == me for task in running_tasks()))


def _say_busy(request_id: str, me: str, ack) -> None:
    """Acquitte « occupé » — une fois : une demande reprise à chaque passage (2026-12-22) ne réécrit
    pas toutes les 3 s un acquittement inchangé (`acknowledge_release` relit puis réécrit le
    dictionnaire de la demande : moins on l'écrit, moins un acquittement voisin se perd)."""
    if not (ack and ack.get('busy')):
        acknowledge_release(request_id, me, busy=True)


def _serve_targeted(tenant: Tenant, request_id: str, keys: list, me: str, ack=None) -> int:
    """Une demande CIBLÉE : seul celui qui TIENT le modèle répond, et une tâche en cours le garde —
    décharger sous elle la ferait échouer (`_at_work`)."""
    mine = {key for owner in reservations() if tenant_of_owner(owner) == me
            for key in model_keys_of(owner)}
    held = [key for key in keys if key in mine]
    if not held:
        return 0
    if _at_work(tenant, me):
        _say_busy(request_id, me, ack)
        return 0
    try:
        freed = tenant.unload_models(held)
    except Exception:
        logger.warning("[ResourceGovernor] %s : déchargement de %s échoué", tenant.name, held, exc_info=True)
        freed = 0
    acknowledge_release(request_id, me, freed=freed)
    return freed


def serve_release_requests(tenant: Tenant) -> int:
    """UN passage : sert les demandes que ce tenant n'a pas encore servies, restaure après
    celles qui sont closes. Rend le nombre d'instances déchargées. Appelé en boucle par le
    thread de `start_release_listener`, et directement par les tests.

    Une demande acquittée « occupé » est REPRISE au passage suivant (2026-12-22) : le tenant se
    décharge à la fin de sa tâche, tant que la demande vit. Jusque-là le premier acquittement
    valait pour toujours — un service occupé au moment de la demande ne se déchargeait jamais
    pour elle, et le requérant attendait sa sonde jusqu'au bout du délai, alors que l'accord de
    l'utilisateur est d'attendre la fin des tâches en cours (Fabien, même jour)."""
    me = tenant_id()
    pending = pending_release_requests()
    freed_total = 0
    for request_id, line in pending.items():
        if line.get('requester') == me:
            continue                     # on ne se décharge pas pour sa propre demande
        ack = release_acks(request_id).get(me)
        if ack is not None and not ack.get('busy'):
            continue
        if line.get('models'):
            freed_total += _serve_targeted(tenant, request_id, line['models'], me, ack)
            continue
        if _at_work(tenant, me):
            _say_busy(request_id, me, ack)
            continue
        try:
            freed = tenant.unload()
        except Exception:
            logger.warning("[ResourceGovernor] %s : déchargement échoué", tenant.name, exc_info=True)
            freed = 0
        freed_total += freed
        if freed:
            tenant.unloaded_for.add(request_id)
        acknowledge_release(request_id, me, freed=freed)
    closed = [r for r in tenant.unloaded_for if r not in pending]
    if closed:
        tenant.unloaded_for.difference_update(closed)
        try:
            tenant.restore()
        except Exception:
            logger.warning("[ResourceGovernor] %s : restauration échouée", tenant.name, exc_info=True)
    return freed_total


_LISTENER = None
RELEASE_POLL_S = 3.0


def start_release_listener(tenant: Tenant, poll_s: float = RELEASE_POLL_S) -> bool:
    """Lance, une fois par process, le thread démon qui sert les demandes de libération pour
    `tenant`. Même famille que `base.start_reservation_heartbeat` (qui garde les lignes
    vivantes) — celui-ci écoute. Rend True s'il vient d'être lancé."""
    global _LISTENER
    if _LISTENER is not None and _LISTENER.is_alive():
        return False
    import threading
    import time

    # Le tenant se NOMME au gouverneur (2026-11-05) : c'est par ce nom qu'un moteur servi par lui
    # retrouve ses résidents (`served_resident_gb`). Redit au rythme du battement, sous le TTL.
    _name_tenant(tenant.name)

    def _loop():
        named_at = time.monotonic()
        while True:
            time.sleep(poll_s)
            if time.monotonic() - named_at >= RESERVATION_HEARTBEAT_S:
                _name_tenant(tenant.name)
                named_at = time.monotonic()
            try:
                serve_release_requests(tenant)
            except Exception:
                logger.debug("[ResourceGovernor] écoute des demandes ignorée", exc_info=True)

    _LISTENER = threading.Thread(target=_loop, daemon=True, name=f"wama-vram-listener:{tenant.name}")
    _LISTENER.start()
    return True


def contract_tenant(name: str, *, restore=None, is_busy=None) -> Tenant:
    """Le tenant par défaut d'un process qui héberge des modèles : décharge par
    `MemoryManager.release_vram()` (existant) — les backends du contrat (`unload_live_backends`)
    ET les modèles hors contrat inscrits dans `_VRAM_UNLOADERS` (pipeline pyannote en variable de
    module), puis `empty_cache`. Revérification du 20/09 : la 1re version n'appelait que
    `unload_live_backends` et laissait les hors-contrat résidents — le second angle mort nommé au
    palier B1, fermé ici par la brique qui le couvrait déjà. Le worker Celery l'emploie tel quel ;
    le service TTS y ajoute son occupé (verrou) et sa restauration (ses `keep_resident`)."""
    def _unload() -> int:
        from wama.model_manager.services.memory_manager import MemoryManager
        return MemoryManager.release_vram()

    def _unload_model(key: str) -> bool:
        from wama.model_manager.services.memory_manager import MemoryManager
        return MemoryManager.unload_model(key)
    return Tenant(name, unload=_unload, restore=restore, is_busy=is_busy, unload_model=_unload_model)


# ---------------------------------------------------------------------------
# 3. Priorités — DÉCLARATIF, pas codé en dur dans les apps
# ---------------------------------------------------------------------------

# ⚠⚠ PIÈGE — DANS LE TRANSPORT REDIS, LA PRIORITÉ EST INVERSÉE : **0 = LE PLUS
# PRIORITAIRE**. C'est l'inverse d'AMQP/RabbitMQ (où 9 est le plus prioritaire).
# Kombu implémente la priorité Redis en créant une liste par palier et consomme
# la PREMIÈRE liste non vide — donc le palier 0 d'abord. Écrire `cam_analyzer: 9`
# en croyant le rendre prioritaire produit EXACTEMENT L'INVERSE.
#
# Pour rendre l'erreur impossible, on ne manipule pas de nombres ici : on déclare
# des PALIERS NOMMÉS, et la conversion vers la convention du transport est faite
# à un seul endroit (`celery_priority_for`).

# Valeurs de palier du transport (doivent correspondre à `priority_steps` côté
# broker, cf. `CELERY_BROKER_TRANSPORT_OPTIONS`). Ordre = du + prioritaire au -.
TIER_VALUES = {
    "lab": 0,        # recherche — passe devant tout
    "haute": 3,
    "normale": 6,
    "basse": 9,
}

PRIORITY_STEPS = tuple(sorted(TIER_VALUES.values()))

# Décision Fabien (29/07/2026) : **WAMA-Lab prioritaire** — les traitements de
# recherche passent devant la production média.
APP_TIERS = {
    "cam_analyzer": "lab",
    "face_analyzer": "lab",
    "transcriber": "haute",
    "describer": "normale",
    "anonymizer": "normale",
    "enhancer": "normale",
    "synthesizer": "normale",
    "reader": "normale",
    "composer": "basse",
    "avatarizer": "basse",
    "imager": "basse",
    # Fonctions GPU du STUDIO (`studio.gpu_tasks`, ex. image→3D §17ter) : demandées par un
    # utilisateur dans un pipeline, au palier des apps média courantes.
    "studio": "normale",
    # Pseudo-app : campagne de tests nocturnes (`common.run_nightly_tests`).
    # Charge des modèles, donc file GPU, mais ne doit JAMAIS passer devant un
    # traitement demandé par un utilisateur.
    "_nightly_tests": "basse",
    # Pseudo-app : passe d'évaluation LLM des candidats de prospection
    # (`model_manager.assess_proposed`). La charge tourne dans l'OLLAMA HÔTE (même GPU
    # physique) : file gpu --pool=solo pour la SÉRIALISER derrière les traitements, palier
    # le plus bas. Leçon du 2026-08-19 : enchaînée hors gouverneur, elle a fait tomber
    # l'hôte (pattern « Ollama hôte enchaîné », instabilité sous l'OS).
    "_prospect_assess": "basse",
    # Pseudo-app : vectorisation du RAG et des souvenirs (`common.reindex_memory`, 2026-10-16) —
    # embeddings (`memory.embed.EMBEDDING_MODEL`) dans l'Ollama HÔTE, même profil que la passe ci-dessus : file gpu
    # --pool=solo, derrière tout traitement utilisateur (`WAMA_MEMORY §5bis`).
    "_memory_reindex": "basse",
    # Pseudo-app : indexation des images de la file dans l'espace `media` (`common.index_media`,
    # 2026-10-19) — même profil que la passe ci-dessus (`WAMA_MEMORY §7sexies`).
    "_media_index": "basse",
    # Pseudo-app : le rejeu d'un banc pour un modèle qui ENTRE dans les mesures existantes
    # (`model_manager.replay_bench`, 2026-12-19, `WAMA_QUALITE §10.13`) — un calcul de fond.
    "_measure_replay": "basse",
    # Pseudo-app : une consigne donnée dans une page d'édition (`common.propose_text_edits`,
    # 2026-12-04) — un modèle de langage de l'Ollama hôte, quelques secondes, l'utilisateur attend
    # devant la page : devant les traitements de fond, derrière la recherche.
    "_text_proposals": "haute",
}

DEFAULT_TIER = "normale"


def tier_for(app_label: str) -> str:
    """Palier déclaré d'une app (nom lisible)."""
    return APP_TIERS.get(app_label, DEFAULT_TIER)


def requester_tier(account) -> str:
    """Le palier qu'impose le DEMANDEUR, quelle que soit l'app — '' quand c'est l'app qui décide.

    `WAMA_VERIFICATION §12.7`, T3 (a), décidé par Fabien le 2026-12-15 et précisé le 2026-12-22
    (« uniquement les évaluations de modèles hors tâches ») : un compte de TEST
    (`nightly_tests.is_test_account`) et le compte d'ÉVALUATION des modèles
    (`catalog.measures.EVALUATION_USERNAME`, à qui appartiennent les lots d'évaluation où un modèle
    entre) passent après toute tâche d'une personne. Une personne — un visiteur aussi — garde le
    palier de l'app : son lot qui compare plusieurs modèles est une TÂCHE, jamais reléguée."""
    if not getattr(account, 'username', None):
        return ''
    from wama.common.catalog.measures import is_evaluation_account
    from wama.common.services.nightly_tests import is_test_account
    return 'basse' if is_evaluation_account(account) or is_test_account(account) else ''


def celery_priority_for(app_label: str, account=None) -> int:
    """
    Valeur `priority` à passer à Celery pour cette app, dans la convention du
    transport Redis (**0 = le plus prioritaire**). Seule fonction qui connaît
    cette inversion — ne pas la ré-implémenter ailleurs. `account` : le compte pour qui
    le travail se fait — son palier (`requester_tier`) l'emporte quand il est plus bas.
    """
    return max(TIER_VALUES[tier_for(app_label)], TIER_VALUES.get(requester_tier(account), 0))


def requester_options(item) -> dict:
    """Les options d'ENVOI de la tâche d'une card : `{'priority': …}` quand son compte impose un
    palier (`requester_tier`), {} sinon — la route de l'app décide, rien ne change pour une personne.
    Lu par chaque lancement d'une card (▶, lot, étape) ; les relivraisons de Celery gardent la
    priorité du message (`Task.signature_from_request`), celles du squelette la recalculent par
    `celery_priority_for(app, compte)`."""
    account = getattr(item, 'user', None)
    if not requester_tier(account):
        return {}
    return {'priority': celery_priority_for(item._meta.app_label, account)}


def task_routes() -> dict:
    """
    Complète les routes Celery avec la priorité de chaque app.

    Consommé par `settings.CELERY_TASK_ROUTES` : la file reste déclarée dans les
    settings (c'est une donnée de déploiement), la priorité vient d'ici (c'est
    une décision d'ordonnancement).

    ⚠ LA PRIORITÉ RÉORDONNE LA FILE, ELLE NE PRÉEMPTE PAS. Le worker `gpu` est en
    `--pool=solo` : une tâche imager déjà EN COURS n'est pas interrompue par
    l'arrivée d'une tâche lab — celle-ci passera devant les tâches en ATTENTE.
    La préemption supposerait de tuer un traitement en cours ; hors sujet ici.
    """
    return {app: {"priority": celery_priority_for(app)} for app in APP_TIERS}
