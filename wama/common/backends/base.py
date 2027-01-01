"""
Contrat de backend de modèle COMMUN à WAMA — extrait de l'app de référence (Transcriber).

But : un fonctionnement générique et **non bloquant pour de nouveaux modèles**. Un nouveau backend =
une sous-classe qui déclare ses dépendances et implémente le cycle de vie ; **aucune modif du cœur**.

⚠️ Cet en-tête a longtemps dit « CONTRAT SEUL, aucune app n'est encore migrée dessus » et renvoyait
à `BACKEND_CARTOGRAPHY.md` — **les deux sont faux depuis 2026-07** (corrigé le 13/08). Huit apps en
dérivent (anonymizer, avatarizer, composer, enhancer, imager, reader, transcriber, et depuis le
14/08 le synthesizer — dont les backends sont chargés par le service TTS, un process séparé : le
registre Redis du gouverneur étant cross-process, la comptabilité reste juste). La cartographie
est consolidée dans `WAMA_APP_GENERATION_ROUTE.md` (l'ancien fichier est archivé sous `docs/construction/archive/`).

Ce module est aussi **l'alimentation de la route de suivi des modèles** : `__init_subclass__`
enveloppe `load`/`unload`/`process` à N'IMPORTE QUELLE profondeur d'héritage, et c'est par là que
le gouverneur (`common/services/resource_governor.py`) apprend qui occupe la VRAM
(`reserve_vram` / `release_reservation` / `mark_used`). Le registre `_LIVE_BACKENDS` ci-dessous
en est le pendant côté ACTION : il enregistre l'unloader de l'app à la première résidence réelle.
Sans ce module, le gouverneur ne verrait rien — voir `WAMA_MECANISMES.md` (Contrat de backend).

Le COMMUN est le **cycle de vie** (is_available / load / is_loaded / unload), pas le verbe métier :
les apps exposent `transcribe()/generate()/enhance()/...` en déléguant à `process(**kwargs)`.

Jonction prospection/installation : `missing_packages()` indique les libs à installer pour qu'un
modèle puisse tourner → consommé par le model_installer (proposer/poser les paquets) et par les tests
nocturnes (`is_available()==False` → scénario skippé, pas en échec).
"""
from __future__ import annotations

import functools
import importlib.util
import logging
import os
import time
import weakref
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoadPrecision:
    """Une précision de CHARGEMENT qu'un moteur sait appliquer à un modèle (`ROADMAP §Gouvernance`,
    point 5.d — « en ne retenant que ce que le moteur DÉCLARE savoir faire »). Le moteur la déclare
    (`BaseModelBackend.load_precisions`), le gouverneur choisit (`resource_governor.chosen_precision`),
    la garde demande son pic et le chargement l'applique.

    `label` : le vocabulaire de `memory_manager.dtype_bytes` (`BF16`, `FP8`, `INT8`, `NF4`, `Q4_K_M`…).
    `quantized` : les composants qu'elle réduit (rôles de `extra_info['weights']`) ; vide = aucun, la
    précision des fichiers. `resident` : ceux qui RESTENT sur la carte quand le moteur décharge les
    autres — mesuré le 2026-11-05, un transformeur bitsandbytes en 8 bits ne se déplace pas, en 4 bits
    il descend au processeur. `library` : le module qu'elle exige, importable ICI ou non.
    `weights` + `weights_dir` : quand la précision ne se calcule pas au chargement mais se LIT dans
    des poids publiés à part (un GGUF, 2026-11-06), leurs fichiers DÉCLARÉS (forme du pilote
    `files` : `{path, size, sha256, origin}`) et leur dossier. La découverte en fait une ligne de
    catalogue que la route installe ; la précision n'existe ici qu'une fois ces fichiers en place
    (`declared_files_present`, comme tout moteur qui lit les siens), et leur poids déclaré est celui
    de son composant réduit (`weights_gb`, `resource_governor.chosen_precision`).
    `streamed_gb` : le moteur passe alors ses composants COUCHE PAR COUCHE
    (`enable_sequential_cpu_offload`), aucun n'est jamais entier sur la carte. Son pic est celui du
    travail, qu'aucun poids ne donne : il se MESURE, à la plus grande taille servie, et se déclare ici
    (2027-01-01, LTX-Video en pleine précision : 24,3 Go de transformer, 7,3 Go au pic)."""

    label: str
    quantized: tuple = ()
    resident: tuple = ()
    library: str = ''
    weights: tuple = field(default=(), hash=False)
    weights_dir: str = ''
    streamed_gb: float = 0.0

    def available(self) -> bool:
        """La librairie qu'elle exige s'importe-t-elle dans ce process (find_spec, sans importer), et
        ses poids publiés à part, s'il en faut, sont-ils en place ?"""
        if self.library:
            try:
                if importlib.util.find_spec(self.library) is None:
                    return False
            except (ImportError, ValueError):
                return False
        if not self.weights:
            return True
        from wama.model_manager.services.model_installer import declared_files_present
        return declared_files_present(self.weights_dir, self.weights)

    def weights_gb(self):
        """Le poids DÉCLARÉ (Go) de ses poids publiés à part — la taille épinglée que le pilote
        `files` vérifie, pas une estimation —, None pour une précision qui se calcule au chargement."""
        if not self.weights:
            return None
        return sum(int(f.get('size') or 0) for f in self.weights) / 1024 ** 3

    def weights_path(self) -> str:
        """Le chemin de son PREMIER fichier déclaré — celui que le moteur charge —, '' sans poids
        publiés à part."""
        return str(Path(self.weights_dir) / self.weights[0]['path']) if self.weights else ''


_WRAPPED = "_wama_governor_wrapped"

#: Attribut d'instance mémorisant la clé d'owner RÉELLEMENT publiée au registre VRAM.
#: Indispensable depuis que la clé porte le modèle : au déchargement le backend a déjà
#: oublié son modèle courant, la clé ne serait donc plus reconstituable.
_GOV_KEY = "_wama_governor_owner"

#: Attribut d'instance mémorisant les Go RÉELLEMENT publiés — sans lui, un rafraîchissement
#: de TTL (`refresh_live_reservations`) devrait re-mesurer, ce qui n'a pas de sens hors du
#: chargement (la mesure est un delta autour de `load()`).
_GOV_GB = "_wama_governor_gb"

#: Attribut d'instance : les Go publiés ont-ils été MESURÉS par l'allocateur torch — donc déjà
#: alloués dans ce process ? Republié tel quel par le battement : une empreinte mesurée ne
#: redevient pas une simple annonce parce que son TTL a été rafraîchi.
_GOV_ALLOC = "_wama_governor_allocated"

# En dessous, la mesure est jugée non concluante (chargement paresseux) et l'on
# retombe sur `recommended_vram_gb`.
_MEASURE_FLOOR_GB = 0.1
#: La place libre qu'exige, EN PLUS de ses poids, un modèle réparti de lui-même (`device_map="auto"`) pour
#: entrer en entier : transformers ne lui offre que 90 % du libre, accelerate en réserve la plus grosse
#: couche. Au moins `_SPILL_ROOM_GB`, sinon cette part des poids.
_SPILL_ROOM_GB, _SPILL_ROOM_SHARE = 4.0, 0.15


# ── Registre des backends RÉSIDENTS (source du reclaim VRAM cross-app) ───────────
#
# Le gouverneur tient une COMPTABILITÉ (qui détient combien) ; il ne sait pas *décharger*.
# Le reclaim, lui, a besoin de l'objet vivant. Ce registre est ce chaînon : alimenté par
# l'enveloppe `load` (donc à n'importe quelle profondeur d'héritage, cf. classe intermédiaire),
# purgé par l'enveloppe `unload`, et en WeakSet pour ne jamais maintenir un modèle en vie.
#
# ⚠ Il rend le reclaim AUTOMATIQUE : plus rien à déclarer tant que les backends dérivent de
# BaseModelBackend. Un modèle hors contrat (variable de module) doit encore appeler
# `register_vram_unloader` dans son `apps.py::ready()`.
#
# ⚠ 2026-09-14 — le registre était RANGÉ PAR APP, l'app étant déduite du CHEMIN du module.
# Depuis que les backends vivent sous `wama/common/backends/` (08/09), toutes les instances
# tombaient dans le seau `common` : décharger « un modèle inactif » vidait tout le process, et
# l'exclusion du propriétaire (`reessayer_apres_liberation`) ne protégeait plus rien. Le
# registre est désormais PLAT et le reclaim vise un MODÈLE DU CATALOGUE, résolu par la règle
# partagée — le modèle déclare son moteur, le backend déclare ce qu'il sert.
_LIVE_BACKENDS: "weakref.WeakSet" = weakref.WeakSet()


def _catalog_keys_of_instance(instance) -> list:
    """Clés catalogue du modèle que tient `instance` — [] si inconnues (hors Django, non résolu)."""
    owner = getattr(instance, _GOV_KEY, None) or _governor_owner(instance)
    try:
        from wama.common.backends.manager import catalog_keys_for_owner
        return catalog_keys_for_owner(owner)
    except Exception:
        return []


def unload_live_backends(model_key: Optional[str] = None, exclude_sources=None, *,
                         contract=None, keep=None) -> int:
    """Décharge les backends résidents de CE process ; rend le nombre d'instances déchargées.

    `model_key` : seulement ceux qui tiennent ce modèle du catalogue.
    `exclude_sources` : épargne ceux dont une clé porte l'une de ces sources (`anonymizer`…) —
    le propriétaire d'une inférence en cours ne se décharge pas lui-même.
    `contract` : seulement les instances de cette classe de contrat ; `keep` : l'instance à garder.
    Ensemble, ils tiennent UN seul résident par contrat (générateurs d'images, 2026-12-03) : un
    moteur en déchargement garde ses poids (12 à 40 Go) dans la mémoire de la MACHINE, que le
    gouverneur de la carte ne mesure pas.
    Une instance dont la clé n'est pas résolue n'est ni visée par `model_key` (on ne décharge
    pas au hasard) ni épargnée par `exclude_sources` (rien ne dit qu'elle est au propriétaire).
    """
    exclude = set(exclude_sources or ())
    freed = 0
    for instance in list(_LIVE_BACKENDS):
        try:
            if instance is keep or (contract is not None and not isinstance(instance, contract)):
                continue
            if not getattr(instance, 'is_loaded', True):
                continue
            if model_key is not None or exclude:
                keys = _catalog_keys_of_instance(instance)
                if model_key is not None and model_key not in keys:
                    continue
                if exclude and any(k.split(':', 1)[0] in exclude for k in keys):
                    continue
            instance.unload()
            freed += 1
        except Exception:
            logger.warning("Déchargement de %s échoué", type(instance).__name__, exc_info=True)
    return freed


def refresh_live_reservations() -> int:
    """Rafraîchit le TTL de la ligne de registre de chaque backend résident de CE process.

    Une réservation expire après `RESERVATION_TTL_S` (1 h) pour qu'un process mort ne gèle
    pas le GPU — garde-fou légitime, mais qui rendrait INVISIBLE un modèle résident à demeure
    dans un process vivant (cas nommé : Kokoro dans le service TTS, chaud en permanence pour
    la vocalisation temps réel). Un process qui héberge des résidents longue durée appelle
    ceci périodiquement (période < TTL) ; les Go re-publiés sont ceux MESURÉS au chargement
    (`_GOV_GB`), pas une re-mesure. Retourne le nombre de lignes rafraîchies.
    """
    refreshed = 0
    for instance in list(_LIVE_BACKENDS):
        owner = getattr(instance, _GOV_KEY, None)
        gb = getattr(instance, _GOV_GB, None)
        if not owner or not gb:
            continue
        try:
            from wama.common.services.resource_governor import reserve_vram
            reserve_vram(owner, float(gb), allocated=getattr(instance, _GOV_ALLOC, False))
            refreshed += 1
        except Exception:
            logger.debug("Rafraîchissement de %s ignoré", owner, exc_info=True)
    return refreshed


_HEARTBEAT = None


def start_reservation_heartbeat() -> bool:
    """Lance, UNE fois par process, le battement qui garde vivantes les lignes des résidents.

    Brique commune du service TTS (`startup`) et des workers Celery (`worker_process_init`,
    `wama/celery.py`) — jusqu'au 2026-09-14 seul le TTS l'avait, et un modèle résident d'un
    worker sortait du registre au bout du TTL tout en occupant la VRAM.

    Thread DÉMON, et c'est voulu : il meurt avec le process, si bien qu'une ligne dont le
    détenteur est mort expire comme avant. Sans résident, un battement ne touche pas Redis.
    Rend True s'il vient d'être lancé.
    """
    global _HEARTBEAT
    if _HEARTBEAT is not None and _HEARTBEAT.is_alive():
        return False
    import threading
    import time

    from wama.common.services.resource_governor import RESERVATION_HEARTBEAT_S

    def _beat():
        while True:
            time.sleep(RESERVATION_HEARTBEAT_S)
            try:
                refresh_live_reservations()
            except Exception:
                logger.debug("Battement des réservations ignoré", exc_info=True)

    _HEARTBEAT = threading.Thread(target=_beat, daemon=True, name="wama-reservation-heartbeat")
    _HEARTBEAT.start()
    return True


def _track_live(instance) -> None:
    # Plus d'unloader inscrit par app (2026-09-14) : `MemoryManager.release_vram` /
    # `unload_model` interrogent ce registre directement, au grain du modèle.
    _LIVE_BACKENDS.add(instance)
    # Le battement part avec le PREMIER résident du process, où qu'il tourne (2026-11-02) : seuls
    # les workers Celery et le service TTS le lançaient. Le service privacy (:8003) et gunicorn
    # publiaient leurs modèles sans le battre — leur ligne expirait au bout du TTL (1 h) pendant
    # que le modèle restait en mémoire, et le tirage croyait la carte plus libre qu'elle ne l'était.
    start_reservation_heartbeat()


def _untrack_live(instance) -> None:
    _LIVE_BACKENDS.discard(instance)


def _card_used_gb() -> Optional[float]:
    """La mémoire occupée de la carte, tous occupants confondus — None si elle ne se lit pas."""
    try:
        from wama.common.services.resource_governor import card_used_gb
        return card_used_gb()
    except Exception:
        return None


def _shares_card_reserve(instance) -> bool:
    """Un autre modèle de ce processus sans PyTorch tient déjà une réserve sur la carte : le delta de
    celui-ci ne dit que ce qu'elle a dû grandir (mesuré le 2026-11-09 : l'âge seul +6,6 Go, le genre
    après lui +0). Ce n'est donc PAS l'empreinte du modèle, et elle ne remonte pas au catalogue."""
    return any(other is not instance and getattr(other, 'NO_TORCH_IN_PROCESS', False)
               and getattr(other, _GOV_GB, None) and _still_loaded(other)
               for other in list(_LIVE_BACKENDS))


def _footprint_to_publish(instance, before, owner, free_before=None, card_before=None):
    """(Go, déjà pris ?) à publier après un chargement RÉUSSI — (None, False) : rien à réserver.

    Du plus sûr au moins sûr :
      1. MESURE torch concluante → Go mesurés, marqués ALLOUÉS (les sondes les voient déjà) ;
      2. rechargement IDEMPOTENT — même détenteur déjà publié, mesure nulle puisque rien n'a
         bougé → on garde ce qui avait été publié. Jusqu'au 2026-09-14 la valeur DÉCLARÉE
         écrasait alors la mesure (un modèle mesuré 38 Go repassait à son preset) ;
      2 bis. backend mesuré à la CARTE (`NO_TORCH_IN_PROCESS`, `card_before` lu avant le
         chargement) → le delta de la mémoire occupée, marqué pris hors de torch ; un delta nul
         quand le processus tient déjà une réserve sur la carte (mesuré le 2026-11-09 : l'âge puis
         le genre, le second +0) → une ligne minimale ; sinon sa valeur déclarée. Un tel moteur
         n'a pas de PyTorch dans son processus : les étapes suivantes, qui l'importeraient, ne
         le concernent pas ;
      3. pas de CUDA dans ce process → rien : un process sans GPU ne peut pas en occuper ;
      4. backend qui se déclare sur CPU (`device`) → rien : sa valeur déclarée est celle du GPU ;
      5. MESURE du contexte CUDA concluante (`_measured_outside_torch_gb`) → Go mesurés, marqués
         pris hors de torch : CTranslate2 et onnxruntime allouent sans passer par son allocateur.
         Mesuré le 2026-11-04 : Whisper large-v3 prend 3,66 Go et en déclarait 10 ;
      6. sinon la valeur DÉCLARÉE (`recommended_vram_gb`), publiée comme ANNONCE — chargement
         paresseux, ou process sans contexte CUDA ouvert. None pour un backend purement CPU.
    """
    gb = _measured_vram_gb(before) if before is not None else None
    if gb is not None and gb >= _MEASURE_FLOOR_GB:
        return gb, True
    if getattr(instance, _GOV_KEY, None) == owner and getattr(instance, _GOV_GB, None):
        return float(getattr(instance, _GOV_GB)), getattr(instance, _GOV_ALLOC, False)
    if card_before is not None:
        card_after = _card_used_gb()
        delta = None if card_after is None else card_after - card_before
        from wama.common.services.resource_governor import OUTSIDE_TORCH
        if delta is not None and delta >= _MEASURE_FLOOR_GB:
            return delta, OUTSIDE_TORCH
        # La réserve de ce processus a suffi au modèle : il n'a rien ajouté à la carte, sa déclaration
        # compterait deux fois ce qu'elle tient. Une ligne minimale le dit résident.
        if delta is not None and _shares_card_reserve(instance):
            return _MEASURE_FLOOR_GB, OUTSIDE_TORCH
        declared = getattr(instance, 'recommended_vram_gb', None)
        return (float(declared), False) if declared else (None, False)
    if before is None:
        return None, False
    if str(getattr(instance, 'device', '') or '').lower().startswith('cpu'):
        return None, False
    outside = _measured_outside_torch_gb(free_before)
    if outside is not None and outside >= _MEASURE_FLOOR_GB:
        from wama.common.services.resource_governor import OUTSIDE_TORCH
        return outside, OUTSIDE_TORCH
    declared = getattr(instance, 'recommended_vram_gb', None)
    return (float(declared), False) if declared else (None, False)


def _still_loaded(instance) -> bool:
    try:
        return bool(getattr(instance, 'is_loaded', False))
    except Exception:
        return False


def _holds_no_local_vram(instance) -> bool:
    """Le backend DÉCLARE n'occuper aucune VRAM dans ce processus : `recommended_vram_gb = 0`,
    écrit exprès — un fournisseur distant (Albert), un modèle servi par Ollama hors du processus
    (GLM-OCR). Jamais l'absence de déclaration (`None`, le défaut), qui se mesure.

    POURQUOI (2026-10-26, conversation vocale : « ma parole met longtemps à être reconnue ») :
    la mesure d'avant chargement importait PyTorch. Pour la PREMIÈRE phrase écoutée par Albert
    dans un worker gunicorn neuf, cela coûtait ~28 s sur 31 (mesuré : lecture de milliers de
    fichiers de torch sur /mnt/d), pour un `load()` qui ne fait que retenir un nom."""
    return getattr(instance, 'recommended_vram_gb', None) == 0


def _held_model(instance) -> Optional[str]:
    """L'identité (`_governor_owner`) du modèle que tient `instance`, ou None s'il n'en tient aucun."""
    return _governor_owner(instance) if _still_loaded(instance) else None


def _learn_switch_time(instance, kind: str, seconds: float, held_before: Optional[str] = None,
                       keys=None, model=None, noted: bool = True) -> None:
    """Apprend la durée d'un chargement (`kind='load'`) ou d'un déchargement (`'unload'`) RÉEL, sous
    les clés de catalogue du modèle (`eta_estimator.record_load` / `record_unload`, 2026-12-13) —
    le coût d'un changement de modèle que l'ordonnanceur de lot économise
    (`WAMA_APP_GENERATION_ROUTE §10.6` 4.5). Un chargement IDEMPOTENT (le même modèle était déjà
    tenu) n'est pas un chargement ; le plancher de `record_load` écarte aussi le chargement
    paresseux. Un backend qui ne tient rien ici (distant) n'arrive pas jusqu'ici. Ne lève jamais.
    `model` : le modèle chargé quand ce n'est pas celui que sert le backend (le pipeline image→vidéo
    de Wan) ; sans `instance` (une fonction de module, `weights_loading`), les `keys` données.
    `noted=False` : le chargement est IMBRIQUÉ dans un autre (un backend dont le `load()` charge un
    autre backend) — il s'apprend sous ses clés, mais le plus extérieur seul le note."""
    try:
        if kind == 'load':
            owner = _governor_owner(instance, model) if instance is not None else None
            if instance is not None and held_before == owner:
                return
            # Un VRAI chargement : ce qui le relaie hors de ce processus le compte (le travail d'un
            # service, sa réponse) — l'horloge d'ici était suspendue pendant (`_wrap_load`). Avant
            # les clés : un service sans Django n'irait pas plus loin.
            if noted:
                from wama.common.utils import model_loads
                model_loads.note(seconds, paused=True)
            # Les clés du modèle CHARGÉ — pas `_catalog_keys_of_instance`, qui lit encore la clé
            # publiée du modèle PRÉCÉDENT tant que le gouverneur n'a pas reçu la nouvelle.
            if instance is not None:
                from wama.common.backends.manager import catalog_keys_for_owner
                keys = catalog_keys_for_owner(owner)
        from wama.model_manager.services.eta_estimator import record_load, record_unload
        learn = record_load if kind == 'load' else record_unload
        for key in dict.fromkeys(keys or ()):
            learn(key, seconds)
    except Exception:
        logger.debug("Durée de %s ignorée", kind, exc_info=True)


@contextmanager
def weights_loading(instance=None, *, model=None, keys=None):
    """Un chargement de poids fait PENDANT le travail, hors de `load()` (MusicGen à chaque génération,
    une langue de Kokoro, le pipeline image→image d'un modèle de diffusion…) : le même traitement que
    l'enveloppe de `load()` — les horloges de l'étape suspendues pendant, le chargement noté (sa durée
    ne compte pas dans le travail) et APPRIS sous les clés du modèle (`_learn_switch_time` : une seule
    mesure, celle de l'enveloppe, 2026-12-23). Imbriqué dans `load()` (le même code appelé par lui),
    il ne fait rien : l'enveloppe compte déjà. `instance` : le backend (`BaseModelBackend.
    loading_weights`) ; sans lui, une fonction de module donne les `keys` du modèle qu'elle charge.
    Un chargement en échec n'apprend rien. Gardé par `tests_vram_ledger.EnveloppeTest` (relevé de
    tous les backends)."""
    from wama.common.utils import model_loads
    started = model_loads._now()
    with model_loads.loading() as outermost:
        yield
    if outermost and not (instance is not None and _holds_no_local_vram(instance)):
        _learn_switch_time(instance, 'load', model_loads._now() - started, model=model, keys=keys)


def _spill_room_gb(size_gb: float) -> float:
    return max(_SPILL_ROOM_GB, size_gb * _SPILL_ROOM_SHARE)


def _spilled_gb(instance) -> Optional[float]:
    """La taille (Go) d'un modèle que son chargement vient de RÉPARTIR entre la carte et la mémoire
    centrale (`device_map="auto"`) alors qu'il tient seul sur la carte : un autre lui a pris sa place entre
    la vérification et le chargement. None s'il est entier, ou si la carte vide ne l'aurait pas pris entier
    (réparti exprès)."""
    try:
        for value in list(vars(instance).values()):
            spread = getattr(value, 'hf_device_map', None)
            if not isinstance(spread, dict) or not {'cpu', 'disk'} & {str(p) for p in spread.values()}:
                continue
            from wama.common.services.resource_governor import total_vram_gb
            size = value.get_memory_footprint() / 1024 ** 3
            if size + _spill_room_gb(size) < total_vram_gb():
                return size
    except Exception:
        logger.debug("Répartition du modèle illisible", exc_info=True)
    return None


def _wrap_load(func):
    """Déclare l'empreinte VRAM au gouverneur après un chargement réussi, et apprend sa durée."""
    if getattr(func, _WRAPPED, False):
        return func

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        # Rien à mesurer pour un backend qui ne tient rien ici (cf. `_holds_no_local_vram`) :
        # sans mesure, `_footprint_to_publish` ne publie rien — ce que sa déclaration de 0 disait.
        # Un moteur sans PyTorch dans son processus (`NO_TORCH_IN_PROCESS`) se mesure à la CARTE : la
        # sonde d'avant chargement y importerait PyTorch.
        no_local = _holds_no_local_vram(self)
        card_before = (_card_used_gb() if getattr(self, 'NO_TORCH_IN_PROCESS', False) and not no_local
                       else None)
        before = None if no_local or card_before is not None else _vram_snapshot()
        free_before = None if before is None else _context_free_bytes()
        held_before = None if no_local else _held_model(self)
        started = time.monotonic()
        # Le chargement ne compte pas dans la durée max de l'étape en cours (décision de Fabien du
        # 2026-12-22) : son garde-temps est suspendu pendant, et juge le chargement sur SA durée
        # apprise (`model_loads.loading`, `task_skeleton._time_guard`).
        from wama.common.utils import model_loads
        with model_loads.loading() as outermost:
            result = func(self, *args, **kwargs)
        spilled = None if result is False or no_local else _spilled_gb(self)
        if spilled:
            # Gardé ainsi, il servait à moitié sur le processeur toutes les cards suivantes, et son
            # empreinte s'apprenait trop petite (2026-12-28, VibeVoice : 11 Go sur 20, une heure par card).
            from wama.common.utils.task_skeleton import ServiceNotReady
            self.unload()                     # rend aussi la place (`_wrap_unload`)
            # « out of memory » : la forme que relisent un banc (`oom_room_gb`) et la classe d'un échec.
            said = (f"la carte n'avait plus la place du modèle entier ({spilled:.0f} Go, out of memory) : chargé à "
                    "moitié, il a été rendu")
            raise ServiceNotReady(said, countdown=60, room_gb=_spill_room_gb(spilled),
                                  gave_up=f'{said} — la place a encore manqué à la reprise')
        if result is not False and not no_local:
            _learn_switch_time(self, 'load', time.monotonic() - started, held_before,
                               noted=outermost)
        try:
            if result is not False:
                from wama.common.services.resource_governor import (
                    release_reservation, reserve_vram,
                )
                owner = _governor_owner(self)
                gb, allocated = _footprint_to_publish(self, before, owner, free_before, card_before)
                # La clé porte désormais le modèle : un backend qui BASCULE de modèle
                # sans décharger (diffusers, cogvideox…) publierait deux lignes pour un
                # seul détenteur, dont une fantôme jusqu'à expiration du TTL. On rend
                # donc la précédente. D'où la mémorisation de la clé PUBLIÉE : au
                # déchargement, `_current_model` est déjà remis à None et la clé ne
                # serait plus reconstituable.
                prev = getattr(self, _GOV_KEY, None)
                if prev and prev != owner:
                    release_reservation(prev)
                try:
                    if gb:
                        reserve_vram(owner, float(gb), allocated=allocated)
                        # Rendre la MESURE au catalogue (2026-09-14) : seulement une mesure
                        # FRAÎCHE — ni la valeur gardée d'un rechargement idempotent (même
                        # détenteur déjà publié), ni une valeur déclarée (`allocated` faux).
                        if allocated and prev != owner and not (
                                card_before is not None and _shares_card_reserve(self)):
                            from wama.common.services.resource_governor import (
                                record_measured_vram)
                            record_measured_vram(owner, float(gb))
                        setattr(self, _GOV_KEY, owner)
                        setattr(self, _GOV_GB, float(gb))
                        setattr(self, _GOV_ALLOC, allocated)
                    elif prev:
                        setattr(self, _GOV_KEY, None)
                        setattr(self, _GOV_GB, None)
                        setattr(self, _GOV_ALLOC, False)
                except Exception:
                    pass
        except Exception:
            logger.debug("Déclaration VRAM au gouverneur ignorée", exc_info=True)
        # Un chargement REFUSÉ (`False`) ne rend pas le backend résident — sauf s'il l'était
        # déjà (bascule ratée, ancien modèle toujours là) : le reclaim doit voir ce qui occupe.
        if result is not False or _still_loaded(self):
            _track_live(self)
        return result

    setattr(wrapper, _WRAPPED, True)
    return wrapper


def _wrap_unload(func):
    """Libère la réservation VRAM au gouverneur après un déchargement."""
    if getattr(func, _WRAPPED, False):
        return func

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        # Les clés du modèle tenu se lisent AVANT : `func` remet `_current_model` à None.
        held_keys = (_catalog_keys_of_instance(self)
                     if not _holds_no_local_vram(self) and _still_loaded(self) else [])
        started = time.monotonic()
        # Le déchargement non plus ne compte pas dans la durée max de l'étape (2026-12-23).
        from wama.common.utils import model_loads
        with model_loads.loading() as outermost:
            result = func(self, *args, **kwargs)
        if outermost:
            # Le TRAVAIL de l'étape ne le compte pas non plus (sa fenêtre en est créditée), comme le
            # garde-temps qui était suspendu (2026-12-23, relecteur au contexte neuf).
            model_loads.note(time.monotonic() - started, paused=True)
        if held_keys:
            _learn_switch_time(self, 'unload', time.monotonic() - started, keys=held_keys)
        # La place d'abord, la ligne ensuite : un moteur vide le cache avant que ses cycles soient ramassés
        # (19 sur 45 le 2026-12-29), et le process gardait ses poids déchargés, que plus rien ne nommait.
        from wama.common.services.resource_governor import release_cached_vram
        release_cached_vram()
        try:
            # `release_reservation` et NON `release_vram` : ici on rend la LIGNE DE REGISTRE du
            # gouverneur, on ne décharge rien du GPU (le déchargement vient de se produire
            # juste au-dessus, dans `func`). L'ancien nom était l'homonyme de
            # `MemoryManager.release_vram()`, qui lui vide réellement la VRAM.
            from wama.common.services.resource_governor import release_reservation
            # La clé PUBLIÉE, pas une clé recalculée : `func` vient de décharger et a
            # remis `_current_model` à None, donc `_governor_owner(self)` ne rendrait
            # plus la même chaîne et la ligne resterait au registre jusqu'au TTL.
            release_reservation(getattr(self, _GOV_KEY, None) or _governor_owner(self))
            try:
                setattr(self, _GOV_KEY, None)
                setattr(self, _GOV_GB, None)
                setattr(self, _GOV_ALLOC, False)
            except Exception:
                pass
        except Exception:
            logger.debug("Libération de la réservation au gouverneur ignorée", exc_info=True)
        # ⚠ Si `func` LÈVE, rien de ce qui précède ne s'exécute : la ligne reste, le backend reste
        # suivi, et le battement la garde vivante. C'est VOULU — un déchargement qui échoue ne
        # prouve pas que la VRAM est rendue ; libérer la ligne ferait croire à de la place libre.
        _untrack_live(self)
        return result

    setattr(wrapper, _WRAPPED, True)
    return wrapper


def _wrap_process(func):
    """Horodate l'USAGE du modèle au gouverneur, à chaque traitement."""
    if getattr(func, _WRAPPED, False):
        return func

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        # AVANT l'appel : un traitement long (génération vidéo) ne doit pas paraître
        # inactif pendant toute son exécution. Et si `func` lève, le modèle a quand
        # même servi — l'horodatage reste juste.
        try:
            owner = getattr(self, _GOV_KEY, None)
            if owner:
                from wama.common.services.resource_governor import mark_used
                mark_used(owner)
        except Exception:
            logger.debug("Horodatage d'usage ignoré", exc_info=True)
        return func(self, *args, **kwargs)

    setattr(wrapper, _WRAPPED, True)
    return wrapper


#: Sépare l'identité du DÉTENTEUR (backend + process) de celle du MODÈLE dans la clé
#: d'owner. `#` et non `:` : les clés de catalogue en contiennent déjà
#: (`anonymizer:yolo:yolo11n.pt`), un découpage sur `:` serait ambigu.
GOVERNOR_MODEL_SEP = '#'


def _backend_model_key(instance, model=None) -> Optional[str]:
    """Suffixe d'owner désignant le modèle porté par ce backend — `@<nom local>` — ou None
    s'il n'en expose pas.

    Le backend publie ce qu'IL sait : le nom qu'il sert (`_current_model`, `current_model`,
    `model_name`). La clé CATALOGUE se résout à la LECTURE (`resource_governor.model_keys_of`
    → `backends.manager.catalog_keys_for_owner`), dans un process qui a le catalogue : le
    service TTS, qui publie lui aussi, n'a pas d'ORM.

    ⚠ Corrigé le 2026-09-14. Cette fonction reconstituait `<source>:<model_id>` en déduisant la
    source du CHEMIN du module (`wama.<app>.…`) — vrai tant que les backends vivaient dans les
    apps. Depuis leur déménagement sous `wama/common/backends/` (08/09) elle rendait
    `common:<id>` : 0 clé juste sur les 101 modèles résolus (mesuré), sans que rien ne le dise.
    """
    name = model
    if name is None:
        for attr in ('_current_model', 'current_model', 'model_name'):
            name = getattr(instance, attr, None)
            if name:
                break
    if not name:
        return None
    if getattr(instance, 'NO_TORCH_IN_PROCESS', False):
        declared = ((getattr(instance, 'SUPPORTED_MODELS', None) or {}).get(name) or {}).get('model_key')
        if declared:
            return declared
    from wama.common.services.resource_governor import OWNER_LOCAL_NAME_PREFIX
    return f"{OWNER_LOCAL_NAME_PREFIX}{name}"


def _governor_owner(instance, model=None) -> str:
    """Identité de ce backend, dans CE process, pour le registre VRAM partagé.

    Porte le MODÈLE quand le backend l'expose. Sans lui le registre ne sait dire que
    « tel backend détient 8 Go dans tel process » : impossible d'en déduire QUEL modèle
    est résident, donc impossible pour `select_model(prefer_loaded=True)` d'éviter un
    déchargement/rechargement. La docstring de `reserve_vram` donnait déjà
    « imager:qwen-image-2 » en exemple d'owner — l'intention précédait l'implémentation.
    """
    base = f"{type(instance).__module__}.{type(instance).__name__}:{os.getpid()}"
    key = _backend_model_key(instance, model)
    return f"{base}{GOVERNOR_MODEL_SEP}{key}" if key else base


def _measured_vram_gb(before_bytes) -> Optional[float]:
    """Empreinte VRAM réellement prise depuis `before_bytes`, ou None hors CUDA."""
    try:
        import torch

        if not torch.cuda.is_available():
            return None
        return max(0.0, (torch.cuda.memory_allocated() - before_bytes) / (1024 ** 3))
    except Exception:
        return None


def _vram_snapshot() -> Optional[int]:
    try:
        import torch

        return torch.cuda.memory_allocated() if torch.cuda.is_available() else None
    except Exception:
        return None


def _context_free_bytes() -> Optional[int]:
    """Libre vu par le contexte CUDA de ce process (`mem_get_info`), None s'il n'en a pas encore
    ouvert : le lire l'ouvrirait, et un backend qui finit sur CPU tiendrait quelques centaines de
    Mo pour rien. Depuis le 2026-12-22, aucun processus ne l'ouvre plus au démarrage : le plafond
    (`configure_cuda_process`) attend la première allocation."""
    try:
        import torch

        if torch.cuda.is_available() and torch.cuda.is_initialized():
            return int(torch.cuda.mem_get_info()[0])
    except Exception:
        pass
    return None


def _measured_outside_torch_gb(free_before) -> Optional[float]:
    """Ce que le contexte CUDA a perdu depuis `free_before`, ou None. Sous WSL2 cette sonde ne voit
    que ce process (mesuré le 2026-11-04) : la mesure ne prend rien des autres. Sous Linux natif
    elle voit la carte entière : un chargement concurrent ailleurs pèserait vers le haut, le sens
    prudent."""
    if free_before is None:
        return None
    free_now = _context_free_bytes()
    return None if free_now is None else max(0.0, (free_before - free_now) / (1024 ** 3))


class BaseModelBackend(ABC):
    """
    Backend de modèle local (chargement/déchargement + traitement).

    DÉCLARATION AUTOMATIQUE AU GOUVERNEUR DE RESSOURCES
    ===================================================
    Tout sous-classe voit ses `load()` / `unload()` enveloppés automatiquement
    (`__init_subclass__`) pour déclarer/libérer son empreinte VRAM dans le
    registre PARTAGÉ (`common/services/resource_governor.py`).

    Pourquoi ici et pas dans chaque app : c'est le seul point par lequel passent
    tous les backends, présents ET à venir. Un backend futur hérite de la
    déclaration sans que personne n'y pense — c'est ce qui évite de « perdre un
    mécanisme en route ».

    L'empreinte déclarée est **MESURÉE** (delta `torch.cuda.memory_allocated()`
    autour du chargement), et retombe sur `recommended_vram_gb` seulement si la
    mesure est impossible. La mesure prime volontairement sur le déclaratif :
    le 29/07/2026, le preset de `qwen-image` annonçait 16 Go pour une empreinte
    réelle de 38,1 Go — c'est cet écart qui a fait paniquer le noyau WSL2.

    Le câblage ne peut JAMAIS faire échouer un chargement : toute erreur du
    gouverneur est avalée (le backend garde son comportement d'origine).
    """

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # N'envelopper QUE les méthodes définies par cette classe-ci : sans ce
        # garde, une sous-classe de sous-classe (imager : Base → ImagerBase →
        # backend concret) ré-envelopperait une méthode déjà enveloppée et
        # compterait l'empreinte deux fois.
        if "load" in cls.__dict__:
            cls.load = _wrap_load(cls.__dict__["load"])
        if "unload" in cls.__dict__:
            cls.unload = _wrap_unload(cls.__dict__["unload"])
        if "process" in cls.__dict__:
            cls.process = _wrap_process(cls.__dict__["process"])

    def loading_weights(self, model=None):
        """Le bloc d'un chargement de poids fait PENDANT le travail, hors de `load()`
        (`weights_loading`) : `with self.loading_weights(): self._pipe = ….from_pretrained(…)`.
        `model` : le modèle chargé, quand ce n'est pas celui que le backend sert."""
        return weights_loading(self, model=model)

    # ── Déclaratif (métadonnée-driven) ───────────────────────────────────────
    # Modules d'import requis pour faire tourner ce backend (ex. ['df', 'torch']).
    REQUIRED_PACKAGES: List[str] = []
    # Paquets pip à installer si un import manque (souvent = REQUIRED_PACKAGES, mais le nom pip
    # peut différer du nom d'import : ex. import 'cv2' ↔ pip 'opencv-python'). Override au besoin.
    PIP_PACKAGES: Optional[List[str]] = None
    #: Installer les paquets SANS leurs dépendances (`pip install --no-deps`, 2026-09-03).
    #: À déclarer quand un pin AMONT trop serré rétrograderait une dépendance PARTAGÉE du
    #: venv — cas mesuré : `qwen-tts==0.1.1` épingle `transformers==4.57.3` alors que WAMA
    #: tourne en 4.57.6 et que le paquet s'importe parfaitement sans rétrogradation.
    #: ⚠ Le prix est un DEVOIR : en `--no-deps`, pip ne comble plus les oublis — `PIP_PACKAGES`
    #: doit lister EXHAUSTIVEMENT ce qui manque au venv (à VÉRIFIER par un import réel).
    PIP_NO_DEPS: bool = False
    recommended_vram_gb: Optional[float] = None
    description: str = ""
    #: Les modèles du catalogue que le CONTRAT emploie à côté du modèle servi, s'ils sont
    #: installés (2026-11-10, décision de Fabien) : le classifieur d'orientation qui redresse le
    #: document de tout moteur d'OCR. Demandés à la route avec le modèle, par `ctx.ensure_model`
    #: et par le squelette (`model_readiness.ensure_installed`) — une jumelle générée les reçoit
    #: sans une ligne de glu. Facultatifs : un refus d'installation se DIT, la tâche continue.
    OPTIONAL_MODELS: tuple = ()

    #: MOTEUR piloté par ce backend — la librairie qui exécute réellement le modèle
    #: (`faster-whisper`, `diffusers`, `coqui`, `audio-cpp`…), déclarée le 2026-09-03
    #: (recadrage Fabien : *le backend n'EST PAS le moteur, il l'APPELLE*).
    #:
    #: C'est la MOITIÉ BACKEND du lien modèle↔moteur : le modèle déclare le moteur qu'il
    #: exige (`AIModel.composition['runtime']['engine']`), le backend déclare celui qu'il
    #: sait piloter, et `known_engines()` en dérive l'inventaire des exécutables — plus
    #: aucune liste tenue à la main. Vocabulaire PARTAGÉ avec les manifestes de modèle :
    #: une valeur nouvelle ici doit être celle qu'un modèle écrirait, sinon le lien ne se
    #: refermera jamais.
    #:
    #: Vide = backend qui n'expose pas de moteur nommé (base métier abstraite, adaptateur
    #: interne). Ce n'est pas un défaut : ce qui compte est qu'aucun moteur EXIGÉ par un
    #: modèle ne reste sans exécutant — c'est ce que la page Backends signale.
    ENGINE: str = ""

    # ENVIRONNEMENT d'exécution : il ne se DÉCLARE pas sur la classe, il se DÉRIVE par modèle
    # (`environment_runner.model_environments`, Fabien le 2026-12-07 : « aligné sur le fonctionnement
    # des modèles ») — le premier environnement d'exécution, la référence d'abord, qui porte les
    # `REQUIRED_PACKAGES` du backend et, quand le moteur du modèle est la librairie dont son
    # snapshot nomme les classes, l'une d'elles. Un même backend sert ainsi des modèles de deux
    # environnements. L'attribut `ISOLATION` qui le déclarait est retiré (`REMOVAL_LEDGER`).
    # ⚠ Le MODULE d'un backend doit donc s'importer dans TOUS les environnements (la porte commune
    # lit sa classe partout) : les imports de sa librairie vont dans `load()`.
    # ⚠ Un environnement ne se crée pas ici : il naît d'une librairie qu'un administrateur valide
    # (la route des librairies, `install.environments`), son coût étant la VRAM — chaque processus
    # d'un environnement est un détenteur de plus, que le gouverneur doit voir.

    #: Le MOTEUR est un dépôt VENDORISÉ (route `library`, voie vendor — ROADMAP D-a, 2026-09-30) :
    #: son code vit sous `settings.BACKEND_VENDOR_DIR/<ENGINE>/`, installé par
    #: `manage.py install_library <ENGINE>` depuis le manifeste `manifests/libraries/<ENGINE>.json`.
    #: Déclaré, le clone absent entre dans `missing_packages()` — chaque backend vendorisé le
    #: vérifiait à sa façon (TripoSR seul le disait ; MuseTalk et CodeFormer ne le voyaient qu'au
    #: lancement, en `RuntimeError`).
    VENDORED: bool = False

    #: Le moteur sait DÉCHARGER ses composants vers le processeur (`enable_model_cpu_offload`,
    #: séquentiel, `MemoryManager.apply_offload_strategy`) : seul le plus gros composant doit
    #: tenir sur la carte. Le besoin VRAM que la garde du squelette compare est alors le pic EN
    #: DÉCHARGEMENT de la cascade commune (`model_footprint_gb(offload=True)`), pas la somme.
    #: Déclaré le 2026-11-01 : sans lui, la garde comparait la somme pour tout le monde et
    #: refusait « il ne tiendra jamais » à FLUX.1-dev (31,4 Go de somme, 22,2 au plus gros
    #: composant), que son moteur charge en 8 bits ou déchargé (`DiffusersBackend._get_flux_strategy`).
    OFFLOADS: bool = False

    #: Le SERVICE qui charge ce moteur pour tous les process — une clé `kind='service'` du registre
    #: des sources (`external_sources.SOURCES` : `tts_service`, `privacy_service`, `ollama`) ; vide =
    #: le process qui l'appelle. Un modèle déjà résident dans ce service n'est pas un besoin de la
    #: tâche qui le lui demande (`resource_governor.served_resident_gb`). Déclaré le 2026-11-05 :
    #: depuis que le libre se lit à la carte, une tâche du synthesizer attendait les 11,5 Go de
    #: Higgs que le service de voix tenait déjà, et le reader ceux d'un OCR chargé dans Ollama.
    #: ≠ l'ENVIRONNEMENT d'un modèle (un autre venv, dont le service se DÉRIVE —
    #: `manager.served_by_for_key`) ; `SERVED_BY` dit le PROCESS qui charge, dans le même venv (le
    #: service de voix en est un).
    SERVED_BY: str = ''

    #: Ce moteur tourne dans un processus qui ne doit importer NI PyTorch NI le reste du parc
    #: (TensorFlow, 2026-11-09). D'où deux conséquences dans l'enveloppe du gouverneur : le chargement
    #: se mesure à la mémoire OCCUPÉE de la carte (nvidia-smi), jamais à l'allocateur de PyTorch ; et
    #: la ligne porte la CLÉ de catalogue déclarée (`SUPPORTED_MODELS`), que `model_keys_of` lit sans
    #: `catalog_keys_for_owner`, dont l'index importe tous les backends.
    NO_TORCH_IN_PROCESS: bool = False

    @classmethod
    def load_precisions(cls, model_id: str) -> tuple:
        """Les précisions (`LoadPrecision`) que ce moteur sait charger pour `model_id`, de la plus
        FIDÈLE à la plus réduite. Vide = il charge les fichiers tels quels, sans choix. Le
        gouverneur retient la plus fidèle qui tient sur ce que la carte peut libérer
        (`resource_governor.chosen_precision`) ; le moteur applique ce choix, il ne décide plus."""
        return ()

    #: Clé de CATALOGUE du modèle pour lequel CETTE instance a été résolue (`<source>:<id>`) —
    #: posée par la porte commune (`manager.backend_instance_for_key`). Un moteur LOCAL qui sert
    #: plusieurs modèles la lit pour savoir lequel charger ; un moteur hors processus (Ollama, un
    #: fournisseur) y lit l'identifiant qu'il nomme à son service. Remontée du contrat de la
    #: parole le 2026-10-07 : TOUTE app doit pouvoir accueillir demain un modèle distant.
    catalogue_key: str = ''

    #: Le profil de l'utilisateur laisse-t-il partir TEL QUEL ce qu'on envoie à la source de ce
    #: modèle ? Posé par la porte commune avec la clé (`backend_instance`, 2026-12-05) : faux quand
    #: il pseudonymise ou occulte pour cet hébergement (`privacy.gate.privacy_gate`). Un backend qui
    #: envoie ce que la porte ne sait pas protéger (une image, un son) refuse alors l'envoi.
    sends_as_is: bool = True

    def unsent_reason(self, nature: str = 'image', unsent: str = '') -> str:
        """Pourquoi ce moteur n'envoie PAS le fichier qu'on lui donne, '' quand il le peut. Un
        fournisseur DISTANT ne reçoit une image ou un son que si le profil de l'utilisateur laisse
        partir tel quel ce qu'il envoie à cet hébergement (`sends_as_is`) : rien n'y pseudonymise un
        visage ou une voix, donc rien ne part. Un service de cette machine (Ollama) n'a rien à refuser.
        LA règle de tout moteur distant (l'OCR depuis le 2026-12-05, la transcription depuis le
        2026-12-29) : l'appeler AVANT de préparer l'envoi, et lever ou rendre sa phrase."""
        from wama.common import external_sources
        if self.sends_as_is or not external_sources.is_remote_provider(self.ENGINE):
            return ''
        from wama.common.privacy.gate import file_refused_text
        return file_refused_text(self.ENGINE, nature, unsent)

    def authorize(self, api_key: str, scope: str = 'instance') -> None:
        """Clé d'API de l'appel suivant, posée par la porte commune APRÈS la garde
        `cloud_access` (modèle d'un fournisseur), et la PORTÉE de cette clé
        (`source_quota.saturation_scope`) : un backend de fournisseur compte ses appels pour
        elle. No-op pour un moteur local ; un backend de fournisseur les retient (patron
        `AlbertTranscriptionBackend`)."""
        self._api_key = api_key or ''
        self._scope = scope or 'instance'

    @classmethod
    def vendor_dir(cls) -> Path:
        """Dossier du code vendorisé du moteur — racine DÉCLARÉE (`BACKEND_VENDOR_DIR`) + ENGINE."""
        from django.conf import settings
        return Path(settings.BACKEND_VENDOR_DIR) / cls.ENGINE

    @classmethod
    def import_vendored(cls, module: str, subdir: str = ''):
        """Importe un module du code VENDORISÉ du moteur — jamais installé dans le venv, mis sur
        le chemin d'import le temps de l'importer (`subdir` : `src` pour un dépôt en disposition
        src/). Un seul geste pour tous les moteurs vendorisés (2026-10-01 ; TripoSR le faisait à
        la main, et le backend de YuE2 proposé par le rôle `backend` l'avait oublié).

        Les clones des librairies vendorisées que le moteur REQUIERT (`requires` de son manifeste,
        2026-11-13 : SAM Audio importe `dacvae`, `perception_models`…) vont sur le chemin aussi,
        après le sien (`library.required_vendor_roots`) — le geste commun `library.import_vendored`."""
        from wama.common.manifests.builtin.library import import_vendored
        return import_vendored(cls.ENGINE, module, subdir)

    #: POURQUOI ce backend est conservé alors qu'aucun modèle ne le désigne — vide = en service.
    #:
    #: Déclaré le 2026-09-08 (demande de Fabien : « pour les backends morts, on les laisse —
    #: ils peuvent servir d'exemple — mais peut-on leur attribuer un tag pour l'indiquer ? »).
    #: Le vivier savait déjà repérer un backend que plus aucun modèle ne désigne ; il ne savait
    #: pas DIRE si c'est un oubli ou une décision. Les deux se ressemblent à l'écran et ne se
    #: traitent pas pareil : l'un se corrige, l'autre se laisse.
    #:
    #: ⚠ Une CHAÎNE, pas un booléen : un drapeau nu ferait relire le code pour savoir pourquoi,
    #: et la raison se perdrait au premier départ. Même règle que partout ici — on dit POURQUOI.
    #: ⚠ Littéral (l'inventaire lit par AST, sans importer), et ce n'est PAS un permis de garder :
    #: un backend déprécié reste comptabilisé, testé et entretenu ; il est simplement EXPLIQUÉ.
    #:   ex. ``DEPRECATED = "modèles retirés du catalogue le 2026-01 ; conservé comme exemple"``
    DEPRECATED: str = ""

    #: Ce backend n'a PAS de ligne de catalogue parce que ses poids sont dans la roue de sa librairie :
    #: rien à installer ni à retirer séparément — vide = ses modèles sont au catalogue. Écrit le
    #: 2026-11-09 pour FER (décision du 2026-09-05) : ni un oubli, ni un backend qu'on garde par
    #: décision (`DEPRECATED`), il sert. ⚠ Littéral : l'inventaire le lit par AST.
    BUNDLED_WEIGHTS: str = ""

    # ── Capacités déclarées par le moteur (vocabulaire commun) ───────────────
    # Vocabulaire figé par `common/utils/model_capabilities.py` (source unique) — qui annonce
    # depuis 2026-07-01 que le préfixe `supports_` est « ALIGNÉ sur les flags backend », alors
    # que le contrat commun n'en portait AUCUN. Conséquence mesurée le 2026-08-20 : DEUX chemins
    # de déclaration pour la même notion — le STT les portait au backend (`SpeechToTextBackend`,
    # recopiés par son manager), le TTS ne les portait nulle part et c'est le registre de
    # découverte qui les écrivait à la main À LA PLACE des moteurs (`supports_cloning=True
    # # XTTS = clonage`). Un moteur ne pouvait donc pas déclarer ce qu'il sait faire.
    #
    # Défauts FALSE : un backend ne promet rien tant qu'il ne l'a pas déclaré. Une sous-classe
    # qui redéclare le même flag garde exactement son comportement (override à valeur égale).
    supports_diarization: bool = False
    supports_timestamps: bool = False
    supports_hotwords: bool = False
    supports_streaming: bool = False
    supports_cloning: bool = False
    #: Le moteur honore `vad_filter` (filtre de parole avant de transcrire, réglage `vad_mode`
    #: d'une card). Jusqu'au 2026-10-01 le worker ne le passait qu'au moteur NOMMÉ `whisper` :
    #: un autre moteur qui sait filtrer ne pouvait pas le recevoir.
    supports_vad_filter: bool = False
    #: Le moteur REND son texte au fil de l'eau (`on_partial(texte cumulé)`, offert à tout moteur de
    #: transcription, 2026-12-10) — Whisper, FrWhisper. Un moteur qui rend tout d'un bloc ne le
    #: déclare pas : la card le DIT pendant la transcription au lieu de rester muette (2026-12-12,
    #: Fabien : « ce n'est peut-être pas possible pour tous les modèles »). Écrit sur la fiche du
    #: catalogue (`model_capabilities.ENGINE_RENDERING_FLAGS`).
    supports_partial_text: bool = False
    #: Le moteur sait écrire la partition d'un morceau AVANT de le jouer, en une étape qu'on
    #: peut appeler seule (`MusicGenerationBackend.plan_score`). C'est ce qui donne à la card du
    #: composer un process `plan` distinct du rendu (ROUTE §10.6, pilote P3 — 2026-10-02).
    supports_score_planning: bool = False
    #: Le moteur RÈGLE la durée de ce qu'il produit (réglage `duration`, 2026-12-06 — Fabien :
    #: « grise le curseur Durée »). Déclaré vrai par le contrat de musique, faux par le moteur qui
    #: ne la règle pas (YuE2) : le curseur se grise sous lui, raison dite. Un booléen, et non un nom
    #: dans `params` : l'écran ne grise jamais sur une ABSENCE (une ligne pas encore synchronisée).
    supports_duration: bool = False
    #: Le moteur d'OCR rend la PLACE de ce qu'il lit — chaque ligne et chaque mot avec sa boîte
    #: (`OCRBackend.read_lines`, 2026-10-29), pas seulement le texte. C'est ce qui permet de
    #: réécrire un document SCANNÉ en gardant sa forme : l'étape préalable du Translator, le domaine
    #: document de l'Anonymizer, la forme d'un scan au Reader (ROADMAP §10.B, §16.4bis).
    supports_text_positions: bool = False
    #: Borne LANGUE de `supports_timestamps` (cf. vocabulaire commun) : liste vide/None = la
    #: capacité vaut pour toutes les langues du moteur. Lire via `supports_timestamps_for()`,
    #: jamais le booléen seul — sinon la borne se perd au premier appelant qui l'ignore.
    timestamp_languages: Optional[List[str]] = None
    #: Langues que le moteur ACCEPTE sans les servir proprement — il produit un résultat, mais
    #: par un pipeline d'emprunt (cas mesuré : Kokoro rabat 8 langues sur le pipeline anglais,
    #: donc une voix anglaise lit de l'allemand). Elles ne sont PAS dans `languages` : le
    #: catalogue ne doit jamais les annoncer comme gérées. Déclarées ici pour que l'UI puisse
    #: les DISTINGUER d'un refus pur et le dire à l'utilisateur — sans quoi l'app choisit entre
    #: mentir (« supportée ») et mentir autrement (« impossible »), alors qu'un son sort.
    #: Vide/None = le moteur n'a pas de repli, ce qui est le cas général.
    fallback_languages: Optional[List[str]] = None
    #: La TEMPÉRATURE que le moteur applique quand rien n'est demandé (2026-10-21, la notion
    #: commune à tout modèle qui tire — `model_capabilities.TEMPERATURE`). Un moteur qui TIRE la
    #: déclare dans son corps (Higgs : 0,7) et lit le réglage par `sampling_temperature` ; un
    #: moteur qui ne tire pas, ou dont WAMA ne transmet pas la température, déclare `None` — sa
    #: fiche dit alors qu'il ne la lit pas, et le réglage se grise sous lui. Non déclaré (ce
    #: défaut du contrat) = rien d'affirmé : `declared_engine_value` remonte la MRO jusqu'ici.
    default_temperature: Optional[float] = None
    #: La plus BASSE température que le moteur accepte (2026-10-21). Non déclarée = 0, où il prend
    #: toujours le choix le plus probable — même entrée, même résultat (reproductible). Un moteur
    #: qui ne sait pas descendre à 0 la déclare (Bark divise par elle) : le curseur s'arrête là.
    min_temperature: Optional[float] = None
    #: Le moteur rend le MÊME résultat à chaque lancement, quel que soit le réglage : il ne tire
    #: pas (Kokoro), ou tire avec une graine fixe (YuE). Dit sous le réglage (2026-10-21).
    reproducible: Optional[bool] = None

    def sampling_temperature(self, kwargs) -> Optional[float]:
        """La température d'UN appel : celle que la card a réglée (`options['temperature']`, le
        contrat uniforme), sinon celle du moteur (`default_temperature`) — jamais sous son
        minimum (`min_temperature`)."""
        value = ((kwargs or {}).get('options') or {}).get('temperature')
        value = self.default_temperature if value in (None, '') else float(value)
        if value is not None and self.min_temperature is not None:
            value = max(float(self.min_temperature), value)
        return value

    @staticmethod
    def samples(temperature) -> bool:
        """Tirer au hasard ? Non à 0 : le choix le plus probable, la règle de Higgs et
        d'AudioCraft — que transformers REFUSE en tirage (`temperature` strictement positive)."""
        return temperature is None or float(temperature) > 0

    #: Le TOP P que le moteur applique sans réglage (2026-10-22) — même règle que
    #: `default_temperature` : une valeur déclarée = il le lit (`sampling_top_p`) ; `None` déclaré
    #: = il ne le lit pas, le réglage se grise sous lui ; non déclaré = rien d'affirmé.
    default_top_p: Optional[float] = None
    #: Le moteur LIT une graine (2026-10-22) : vrai = `sampling_seed` la pose avant de tirer, ou il
    #: la passe à sa librairie ; faux = il ne tire pas, ou pas avec une graine qu'on lui donne.
    #: Non déclaré = rien d'affirmé. Les moteurs d'image et de vidéo la lisent tous
    #: (`GenerationParams.seed`, déclaré une fois sur `ImageGenerationBackend`).
    reads_seed: Optional[bool] = None
    #: Les AUTRES réglages de l'élément que le moteur lit (2026-12-01) — leur nom de schéma, ajouté
    #: aux `params` du modèle (`model_capabilities._engine_settings`), que la liaison `cap_from` de
    #: mode `reads` lit : le réglage se grise, raison dite, sous un moteur qui ne le lit pas. Higgs :
    #: le dialogue à plusieurs voix et sa description de scène, que la page montrait par une
    #: expression régulière sur le nom du modèle. Non déclaré = rien d'affirmé.
    reads_settings: tuple = ()

    @staticmethod
    def _sampling_option(kwargs, name):
        value = ((kwargs or {}).get('options') or {}).get(name)
        return None if value in (None, '') else value

    def sampling_top_p(self, kwargs) -> Optional[float]:
        """Le top_p d'UN appel : celui de la card (`options['top_p']`), sinon celui du moteur."""
        value = self._sampling_option(kwargs, 'top_p')
        return self.default_top_p if value is None else float(value)

    def sampling_seed(self, kwargs) -> Optional[int]:
        """La graine d'UN appel (`options['seed']`), POSÉE sur les générateurs du processus
        (`seed_generators` : random, numpy, torch) — même graine, mêmes réglages, même résultat
        sur la même machine. `None` : rien n'est posé, un tirage neuf."""
        value = self._sampling_option(kwargs, 'seed')
        if value is None:
            return None
        seed = int(value)
        seed_generators(seed)
        return seed

    # ── Disponibilité / dépendances (hook prospection) ───────────────────────
    @classmethod
    def missing_packages(cls) -> List[str]:
        """Modules requis qu'aucun environnement d'exécution ne porte tous ensemble (sans les
        importer réellement) — `library_index.missing_modules` : [] dès qu'un environnement les
        porte tous, sinon ceux qui manquent à celui de référence, où s'installe ce qui manque.

        ⚠ La question posée n'est plus « que manque-t-il DANS CE VENV ? » (2026-12-07) : un backend
        dont les paquets vivent dans un autre environnement s'y exécute, et `find_spec` d'ici seul
        l'aurait grisé à vie — c'est ce que l'ancienne déclaration `ISOLATION` taisait au lieu de
        le mesurer.
        """
        from wama.common.services.library_index import missing_modules
        missing = missing_modules(cls.REQUIRED_PACKAGES)
        if cls.VENDORED and cls.ENGINE:
            from wama.common.manifests.builtin.library import (required_vendor_roots,
                                                               vendor_library_key, vendor_present)
            if not vendor_present(cls.ENGINE):
                missing.append(f'vendor:{cls.ENGINE} (manage.py install_library {cls.ENGINE})')
            # Les clones REQUIS (2026-11-13) : sans eux, l'import du moteur échoue de la même façon.
            for engine, _root in required_vendor_roots(cls.ENGINE):
                if not vendor_present(engine):
                    missing.append(f'vendor:{engine} (manage.py install_library '
                                   f'{vendor_library_key(engine) or engine})')
        return missing

    @classmethod
    def is_available(cls) -> bool:
        """
        True si le backend peut RÉELLEMENT tourner. Défaut : aucun paquet pip manquant (find_spec).

        ⚠️ OVERRIDE par un vrai try-import quand il y a des dépendances NATIVES : `find_spec('df')`
        trouve le paquet alors qu'`import df` peut échouer (lib native `libdf` absente). Le défaut
        find_spec répond à « faut-il pip install ? » (→ missing_packages), pas à « ça importe ? ».
        Exemple d'override correct : `DeepFilterNetBackend.is_available()` fait `try: import df`.
        """
        return not cls.missing_packages()

    @classmethod
    def pip_install_spec(cls) -> List[str]:
        """Paquets pip à installer pour rendre le backend disponible (pour le model_installer)."""
        if cls.PIP_PACKAGES is not None:
            return cls.PIP_PACKAGES
        return list(cls.REQUIRED_PACKAGES)

    # ── Cycle de vie (à implémenter) ─────────────────────────────────────────
    @abstractmethod
    def load(self, model: Optional[str] = None) -> bool:
        """Charge le modèle en mémoire. Retourne True si chargé. Idempotent si déjà chargé."""

    @property
    @abstractmethod
    def is_loaded(self) -> bool:
        """True si le modèle est actuellement chargé en mémoire."""

    @abstractmethod
    def unload(self) -> None:
        """Décharge le modèle et libère la VRAM/RAM. No-op si déjà déchargé."""

    @abstractmethod
    def process(self, **kwargs):
        """Point d'entrée métier générique. Les apps exposent un alias (transcribe/generate/…)."""

    # ── Confort ──────────────────────────────────────────────────────────────
    def info(self) -> dict:
        return {
            "backend": type(self).__name__,
            "available": self.is_available(),
            "missing_packages": self.missing_packages(),
            "loaded": self.is_loaded,
            "recommended_vram_gb": self.recommended_vram_gb,
            "description": self.description,
        }


def seed_generators(seed: int) -> None:
    """Pose `seed` sur les générateurs que les moteurs tirent (2026-10-22) : `random`, numpy, torch
    (CPU et CUDA) — chacun s'il est présent. Le service TTS sert un appel à la fois (`--workers 1`) :
    la graine d'un appel ne se mêle pas à celle d'un autre."""
    import random
    random.seed(seed)
    try:
        import numpy as np
        np.random.seed(seed % (2 ** 32))
    except ImportError:
        pass
    try:
        import torch
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass
