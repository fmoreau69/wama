"""
Manager de backends COMMUN — extrait du pattern Transcriber/Imager.

Registre générique réutilisable : enregistre des classes `BaseModelBackend`, instancie en
singleton (keep_loaded), expose disponibilité/infos, décharge. Sélection auto par priorité.

⚠️ ADDITIF : aucune app n'est forcée de l'adopter. Une app crée son manager et enregistre ses
backends ; ça remplace le boilerplate des managers par-app (transcriber/imager) quand on voudra,
sans toucher aux apps non migrées (ex. Anonymizer, dont Cam Analyzer réutilise les modèles).

La sélection VRAM-aware au niveau CATALOGUE reste à `model_manager.services.model_selector.select_model`
(granularité variante de modèle) ; ici on gère le cycle de vie des backends (granularité moteur).
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional, Type

from .base import BaseModelBackend

logger = logging.getLogger(__name__)


# ── Inventaire des MOTEURS d'exécution — grisage AUTOMATIQUE (décision Fabien 02/09) ────
#
# Le pending « griser les moteurs sans backend » (31/08) est tranché : PAS de grisage à la
# main — un système qui VÉRIFIE. Chaque producteur enregistre l'inventaire des moteurs
# qu'il sait exécuter (`apps.py:ready()` — le registre ne connaît JAMAIS ses producteurs,
# règle AGENTS.md) ; `backend_missing()` rend un verdict à la demande. Comme l'inventaire
# est RELU à chaque appel, un backend qui apparaît RÉ-AUTORISE tout seul — rien à dégriser.
#
# Verdict PERMISSIF par construction (même doctrine que `matches_inputs`) : on ne condamne
# que le POSITIVEMENT inlançable — un moteur déclaré qu'aucun inventaire ne sert, et depuis le
# 2026-09-29 (décision Fabien) un modèle SANS moteur que NULLE app ne porte : aucune route
# d'exécution, ce n'est plus une absence d'information. Un modèle porteur d'un `backend_ref`
# d'app, un candidat, un distant n'ont toujours pas de verdict sans moteur (cf. `backend_missing`).
#
# Consommateurs : `select_model` (un tirage AUTO inlançable est toujours faux → exclu) et
# `get_registry_models` (le select AFFICHE, grisé AVEC la raison — lister n'est pas
# pouvoir choisir, jamais d'exclusion de liste : INPUT_MODEL_MATCHING §2).
_ENGINE_INVENTORIES: List = []


def register_engine_inventory(fn) -> None:
    """Enregistre un inventaire de moteurs. Le callable rend soit un MAPPING
    {moteur: classe de backend} — forme préférée, elle seule permet de remonter au
    contrat du backend (`PIP_PACKAGES`, `missing_packages`) —, soit un simple itérable
    de noms (forme tolérée : aucune classe, le moteur est réputé exécutable)."""
    _ENGINE_INVENTORIES.append(fn)


def engine_backends() -> dict:
    """{moteur: classe de backend} pour tous les inventaires qui exposent leurs classes.

    Rend les moteurs ENREGISTRÉS (installés ou non) : c'est la question « qui sait
    exécuter ce moteur ? », distincte de « peut-il tourner maintenant ? »
    (`known_engines`). C'est cette carte qui permet à un manifeste de MODÈLE de
    remonter à la LIBRAIRIE que son moteur exige (`requires`, 2026-09-03).
    """
    carte = {}
    for fn in _ENGINE_INVENTORIES:
        try:
            res = fn()
            if isinstance(res, dict):
                carte.update(res)
        except Exception as e:   # un inventaire cassé ne condamne pas les autres
            logger.debug("[engines] inventaire %r illisible : %s", fn, e)
    return carte


#: Verdict d'IMPORTABILITÉ par classe de backend : {classe: (instant, exécutable)}.
#: Mémoïsé à court terme (2026-09-05) — `missing_packages()` interroge `importlib.find_spec`
#: pour chaque paquet de chaque backend, soit **400 `find_spec` et 2 904 `stat` sur `/mnt/d`
#: par appel** (profilé). `get_registry_models` appelait `backend_missing` PAR MODÈLE (×8),
#: et la page synthesizer trois fois `get_registry_models` : ~24 inventaires disque par
#: rendu, **4,5 s** pour `/synthesizer/` contre 0,6 s pour `/transcriber/` — c'est ce qui
#: faisait tomber le geste nocturne `synthesizer.import` (mesure pendant le rechargement).
#: La doctrine du 03/09 tient : les INVENTAIRES sont relus à chaque appel (un backend
#: ENREGISTRÉ ré-autorise seul, `tests_auto_model` le tient) ; seul le `stat` du disque n'est
#: pas refait dans la minute. Un pip install n'est pas un événement de la seconde — et
#: `invalidate_engine_cache()` existe pour l'installeur qui veut un verdict immédiat.
_EXECUTABLE_CACHE: dict = {}
ENGINE_CACHE_TTL_S = 60.0


def invalidate_engine_cache() -> None:
    """À appeler après une installation de librairie ou l'écriture d'un backend : le prochain
    `known_engines()` re-mesure l'importabilité de chaque backend ET relit les moteurs déclarés
    (`backend_inventory.forget_declared_engines`, 2026-12-02 : un moteur NEUF validé à chaud
    restait inconnu jusqu'au redémarrage)."""
    _EXECUTABLE_CACHE.clear()
    _CONTRACT_VERDICT_CACHE.clear()
    from wama.common.services.backend_inventory import _RESOLVABLE_CACHE, forget_declared_engines
    _RESOLVABLE_CACHE.clear()
    forget_declared_engines()


def _executable(cls) -> bool:
    import time
    now = time.monotonic()
    hit = _EXECUTABLE_CACHE.get(cls)
    if hit is not None and now - hit[0] < ENGINE_CACHE_TTL_S:
        return hit[1]
    ok = not getattr(cls, 'missing_packages', lambda: [])()
    _EXECUTABLE_CACHE[cls] = (now, ok)
    return ok


def engine_missing_packages(engine: str) -> list:
    """Les paquets que le backend DÉCLARÉ du moteur `engine` exige et qui ne s'importent pas —
    [] quand aucun backend ne le déclare (rien à installer : il faut l'écrire) ou quand tout est
    là. La moitié « librairie » du verdict de `backend_missing`."""
    declared = engine_backends().get(engine)
    if declared is None:
        return []
    try:
        return list(getattr(declared, 'missing_packages', lambda: [])() or [])
    except Exception:
        logger.debug("[engines] paquets du moteur %s illisibles", engine, exc_info=True)
        return []


def known_engines() -> set:
    """Moteurs réellement EXÉCUTABLES — inventaires relus à CHAQUE appel (ré-autorisation
    auto) ; le verdict d'importabilité par classe est mémoïsé une minute (cf. ci-dessus).

    ⚠ La politique « exécutable » (backend enregistré ET runtime importable) vit ICI
    depuis le 2026-09-03, plus chez chaque producteur : elle y était recopiée, donc
    vouée à diverger — et un producteur qui filtrait lui-même privait le commun de la
    carte des classes (cf. `engine_backends`). Un inventaire sans classe reste réputé
    exécutable : on ne condamne pas ce qu'on ne sait pas mesurer (même permissivité
    que `backend_missing`).
    """
    moteurs = set()
    for fn in _ENGINE_INVENTORIES:
        try:
            res = fn()
            if isinstance(res, dict):
                moteurs.update(k for k, c in res.items() if _executable(c))
            else:
                moteurs.update(res)
        except Exception as e:
            logger.debug("[engines] inventaire %r illisible : %s", fn, e)
    return moteurs


# ── RÉSOLUTION PAR DÉCLARATION (2026-09-06, étape 1 du plan Fabien) ──────────────────────
#
# Une app ne doit plus jamais importer un backend PAR SON CHEMIN. Elle demande « le backend
# qui pilote ce moteur », ou mieux « le backend qui sait exécuter ce modèle », et le registre
# résout. C'est ce qui rend l'EMPLACEMENT PHYSIQUE indifférent — préalable au déplacement des
# backends vers le substrat transversal : tant qu'on importe par chemin, tout déplacement
# casse des imports ; une fois qu'on résout par déclaration, le déplacement ne casse rien.
#
# Deux dépendances inter-apps existent déjà et sont exactement la pathologie visée :
#   • `common/utils/whisper_utils` importe `transcriber.backends.manager` ;
#   • `wama_lab/cam_analyzer` importe `anonymizer.backends.sam3_processor` — une app du monde
#     LAB qui dépend d'une app du monde MÉDIAS.
#
# ⚠ La résolution IMPORTE réellement le module du backend : c'est une exécution, pas une
# lecture. Elle est donc CIBLÉE (un module) et TARDIVE (à la demande) — jamais un balayage.
# Le registre, lui, reste statique. *Lire une déclaration ne doit rien exécuter ; exécuter
# est une décision de l'appelant.*


def backend_for_engine(engine: str, model_id: str = '', entries=None, task: str = ''):
    """Classe de backend qui pilote `engine` (et sert `model_id` si le moteur est partagé).

    None a plusieurs causes, qui ne se valent pas — `known_engines()` et `engine_backends()`
    les distinguent : moteur inconnu ; moteur HORS PROCESSUS déclaré par un inventaire à la
    main (`audio-cpp`, `ollama` — ils ne sont pas du code Python qu'on charge) ; plusieurs
    backends candidats sans `SUPPORTED_MODELS` pour trancher ; module illisible.
    """
    from wama.common.services.backend_inventory import resolve_backend
    classe = resolve_backend(engine, model_id, entries, task=task)
    # ⚠ GARDE : `engine_backends()` peut rendre un PORTEUR qui n'est pas un backend — le
    # porteur du démon Ollama en est un. Une première version rendait cet objet, qui n'a ni
    # `load` ni `process` : l'appelant aurait cru tenir un backend. On ne rend QUE le contrat.
    if classe is not None and isinstance(classe, type) and issubclass(classe, BaseModelBackend):
        return classe
    return None


def engine_classes(task: str) -> dict:
    """Moteur → CLASSE de backend, pour les backends du contrat de `task` — DÉRIVÉ de la
    déclaration `ENGINE` de chacun (`backend_inventory.contract_engines`, lu sans Django).

    La porte d'un DISPATCH PAR MOTEUR qui tourne hors Django (le service TTS) : le moteur vient
    du catalogue par l'appelant, la classe se dérive ici — la même moitié backend que
    `backend_for_model`, sans la ligne de catalogue. Remplace la table qu'une app écrivait à la
    main (`ENGINE_BACKENDS` du synthesizer, 2026-10-12). Import CIBLÉ des seuls modules du
    contrat ; un module qui ne s'importe pas est laissé de côté et dit au journal."""
    import importlib
    from wama.common.services.backend_inventory import contract_engines
    out = {}
    for engine, (module, name) in sorted(contract_engines(task).items()):
        try:
            out[engine] = getattr(importlib.import_module(module), name)
        except Exception as e:
            logger.warning('[engines] %s.%s (moteur %s) ne s\'importe pas : %s', module, name,
                           engine, e)
    return out


def backend_for_model(model, entries=None, task: str = ''):
    """Classe de backend qui sait exécuter `model`, ou None.

    `task` : la tâche DEMANDÉE quand ce n'est pas celle du modèle (2026-12-04) — un modèle de langage
    qui voit LIT une page quand on l'en charge : même moteur, contrat de l'OCR.

    C'est le point d'entrée que les apps doivent employer : elles connaissent leur MODÈLE
    (catalogue), pas le module qui l'exécute. Le chemin passe par la déclaration
    `composition.runtime.engine` — la moitié modèle du lien — et rejoint la moitié backend
    (`BaseModelBackend.ENGINE`), départagée par `SUPPORTED_MODELS` quand le moteur est partagé.

    ⚠ Ne consulte PAS `backend_ref` : il porte un nom d'app, donc une appartenance, jamais
    une exécutabilité (cf. `backend_missing`, dont le court-circuit a été retiré le 05/09).
    """
    composition = getattr(model, 'composition', None) or {}
    runtime = composition.get('runtime') or {}
    # Un modèle qu'une brique charge ELLE-MÊME (`loaded_by`) a son exécutant déclaré : son moteur
    # dit la LIBRAIRIE qui le fait tourner (Whisper tiny : `faster-whisper`, le moteur du backend
    # Whisper), jamais un backend à qui le confier — même règle que `backend_missing`.
    if runtime.get('loaded_by'):
        return None
    engine = runtime.get('engine') or ''
    # `model_key` vaut `<source>:<model_id>` — et parfois `<source>:<famille>:<id>` (yolo).
    # C'est le DERNIER segment qui porte l'identifiant qu'un `SUPPORTED_MODELS` déclarerait.
    cle = getattr(model, 'model_key', '') or ''
    # La TÂCHE voyage (2026-09-29) : un moteur partagé entre tâches ne suffit pas à choisir —
    # cf. `backend_inventory.TASK_CONTRACTS`.
    task = task or (getattr(model, 'capabilities', None) or {}).get('task') or ''
    from wama.common.utils.model_keys import backend_model_id
    return backend_for_engine(engine, backend_model_id(cle), entries, task=task)


def backend_for_key(model_key: str, entries=None, task: str = ''):
    """La MÊME porte que `backend_for_model`, adressée par la CLÉ de catalogue (`<source>:<id>`).

    Pourquoi elle existe (1ᵉʳ adoptant, 2026-09-07 — composer, puis enhancer) : une app ne tient
    pas la LIGNE du catalogue, elle tient l'IDENTIFIANT du modèle choisi (sa colonne `model` /
    `ai_model`). Sans cette entrée, chaque app recopierait les mêmes trois lignes de recherche
    — c'est ce que le dépôt interdit. Elle DÉLÈGUE, elle ne décide rien : aucun second chemin.

    ⚠ Recherche ORM TARDIVE : ce module est importé par des backends SANS Django. Une base
    absente ou une ligne manquante rendent None — l'appelant dit alors POURQUOI il s'arrête,
    il ne devine pas un backend « par défaut » (c'est la règle de `resolve_backend`).

    `entries` (même sens sur les trois portes) : le vivier déjà lu
    (`backend_inventory.resolvable_entries()`), pour un appelant qui résout EN SÉRIE. Sans lui,
    chaque appel relit l'inventaire — 48 fois pour les 48 modèles de l'anonymizer à chaque
    extraction de manifeste (mesuré le 2026-09-14).
    """
    if not model_key:
        return None
    try:
        from wama.model_manager.models import AIModel
        ligne = AIModel.objects.filter(model_key=model_key).first()
    except Exception as e:                       # hors Django, base absente : pas de verdict
        logger.warning('[backends] catalogue illisible pour %s : %s', model_key, e)
        return None
    return backend_for_model(ligne, entries, task) if ligne is not None else None


def engine_of(model_key: str) -> str:
    """Le moteur DÉCLARÉ au catalogue pour `model_key` (`composition.runtime.engine`, la moitié
    modèle du lien de `backend_for_model`) — '' si inconnu ou catalogue illisible. Vivait dans
    `services.detection_ensemble` (2026-10), qui l'emprunte désormais ici (2026-11-05)."""
    if not model_key:
        return ''
    try:
        from wama.model_manager.models import AIModel
        composition = (AIModel.objects.filter(model_key=model_key)
                       .values_list('composition', flat=True).first()) or {}
    except Exception:
        return ''
    return ((composition.get('runtime') or {}).get('engine') or '')


def served_by_for_key(model_key: str, backend=None) -> str:
    """Le SERVICE qui charge le modèle de `model_key` pour tous les process — le `SERVED_BY` de son
    backend (`BaseModelBackend.SERVED_BY`), ou, quand aucun backend Python ne le charge, celui du
    porteur de son moteur (l'Ollama hôte, `ollama_host._MoteurOllama`). '' = le process appelant.
    `backend` : la classe déjà résolue par l'appelant (`backend_for_key`), une lecture de moins."""
    if backend is None:
        engine = engine_of(model_key)
        backend = engine_backends().get(engine) if engine else None
    if backend is None:
        return ''
    if getattr(backend, 'SERVED_BY', ''):
        return backend.SERVED_BY
    # Un modèle qui s'exécute dans un AUTRE environnement (dérivé, `environment_runner
    # .model_environment`) est servi par le service de cet environnement : ce qu'il y tient déjà
    # n'est pas un besoin de la tâche.
    from wama.common.services.environment_runner import model_environment
    from wama.common.utils.service_supervision import environment_service
    elsewhere = model_environment(model_key)
    return environment_service(elsewhere) if elsewhere else ''


class ModelNotServed(RuntimeError):
    """Aucun backend ne sert la clé de catalogue demandée — le lancement s'arrête en le disant,
    il ne retombe jamais sur un autre modèle que celui qui a été choisi."""


#: Instances UNE PAR CLASSE de backend — le cache commun `BackendManager` (singletons
#: keep_loaded) : un moteur lourd (olmOCR, ~10 min de chargement) reste chargé d'un élément au
#: suivant. ⚠ Par CLASSE, pas par clé (corrigé le 2026-10-09, première version par clé) : c'est
#: l'usage établi (un moteur par instance au transcriber, le singleton olmOCR du reader), et un moteur qui sert PLUSIEURS modèles (Qwen3-ASR
#: 0,6B / 1,7B, NeMo) change de modèle à son `load(model)` — une instance par clé en aurait chargé
#: deux côte à côte sur le GPU (cohabitation déjà mesurée en incident, `transcriber/workers.py`).
_INSTANCES_BY_CLASS = None


def backend_instance(cls, model_key: str = '', user=None):
    """L'instance gardée chargée de la CLASSE `cls`, préparée pour `model_key` : la clé posée
    (`catalogue_key`, vide quand l'appelant n'en a pas — jamais celle de l'appel précédent) et,
    pour un modèle d'un FOURNISSEUR (`execution='cloud'`), la clé d'accès de `user` par la garde
    commune (`cloud_access`) puis `authorize()`, À CHAQUE appel — l'instance est partagée.
    L'entrée des apps qui tiennent déjà la classe ; les autres passent par la clé
    (`backend_instance_for_key`). LÈVE `CloudAccessRefused` si la garde refuse."""
    global _INSTANCES_BY_CLASS
    # Un modèle qui s'exécute dans un AUTRE environnement (dérivé de ce qu'il exige, `environment_runner
    # .model_environment`) ne se charge jamais ici : avec les paquets de ce venv, il échouerait (ou
    # pire, tournerait sur d'autres versions). Sa glu passe par le service de son environnement
    # (`environment_runner.run_glue`, appelé par le squelette). Sans clé, rien ne se dérive.
    from wama.common.services.environment_runner import IsolatedElsewhere, model_environment
    elsewhere = model_environment(model_key)
    if elsewhere:
        raise IsolatedElsewhere(
            f"« {model_key} » s'exécute dans l'environnement « {elsewhere} » ({cls.__name__} y "
            "trouve ce qu'il exige, pas ici) : il ne se charge que là — le squelette des tâches y "
            "envoie la glu qui l'emploie")
    if _INSTANCES_BY_CLASS is None:
        _INSTANCES_BY_CLASS = BackendManager('catalogue')
    name = f'{cls.__module__}.{cls.__qualname__}'
    if _INSTANCES_BY_CLASS._backends.get(name) is not cls:
        _INSTANCES_BY_CLASS.unload(name)              # classe rechargée : on repart
        _INSTANCES_BY_CLASS.register(name, cls)
    instance = _INSTANCES_BY_CLASS.get_backend(name)
    instance.catalogue_key = model_key or ''
    sends_as_is = True
    if model_key:
        from wama.model_manager.services.cloud_models import is_cloud_key
        if is_cloud_key(model_key):
            from wama.common.privacy.gate import privacy_gate
            from wama.common.services.source_quota import saturation_scope
            from wama.common.utils.model_keys import split_key
            from wama.model_manager.services.cloud_models import cloud_access
            source, model_id = split_key(model_key)
            instance.authorize(cloud_access(user, source, model_id),
                               scope=saturation_scope(user, source))
            # Le geste du profil pour cet hébergement (`BaseModelBackend.sends_as_is`).
            sends_as_is = privacy_gate(user, source) is None
    instance.sends_as_is = sends_as_is            # posé une fois calculé : l'instance est partagée
    return instance


def backend_instance_for_key(model_key: str, user=None, task: str = ''):
    """L'INSTANCE prête du backend qui sert `model_key` — LA porte de lancement d'un modèle
    choisi, pour TOUTE app (2026-10-07, décision de Fabien : « que le code l'accepte déjà »).

    Ce que chaque app réécrivait (imager `_image_backend_for`, transcriber `_remote_backend`,
    enhancer `_upscaler_for`, reader `if/elif`) :
      1. la classe par la clé (`backend_for_key` : moteur déclaré ↔ `ENGINE`, contrat de tâche) ;
      2. l'instance, gardée chargée d'un appel à l'autre (UNE par classe, `backend_instance`) ;
      3. la clé posée sur l'instance (`catalogue_key`) — un moteur qui sert plusieurs modèles,
         ou une source hors processus, y lit QUEL modèle ;
      4. pour un modèle d'un FOURNISSEUR (`execution='cloud'`), la clé d'API de `user` par la
         garde commune (`cloud_access` : profil, modèle ouvert par sa clé) puis `authorize()`.
    Un modèle distant arrive donc dans n'importe quelle app sans une ligne d'app : il ne lui
    faut qu'un backend au contrat de sa tâche (glu du rôle `backend`, validée par un humain).

    `task` : la tâche demandée, quand ce n'est pas celle du modèle (`backend_for_model`).

    LÈVE `ModelNotServed` si rien ne sert la clé, `CloudAccessRefused` si la garde refuse.
    """
    cls = backend_for_key(model_key, task=task)
    if cls is None:
        raise ModelNotServed(f"« {model_key} » : aucun backend ne sert ce modèle (absent du "
                             "catalogue, moteur non déclaré, ou aucun backend du contrat de sa "
                             "tâche).")
    return backend_instance(cls, model_key, user)


def run_contract(instance, **values):
    """Appelle la méthode de TRAVAIL du contrat de `instance` avec les valeurs qu'elle ACCEPTE,
    retenues PAR LEUR NOM — les réglages d'un élément, nommés comme au schéma (`mode`,
    `language`), et ses fichiers, nommés comme leur PORT (`work_file`), arrivent tels quels sans
    glu d'app : la règle « un port arrive dans l'argument du même nom » de l'outil `add_to_<app>`
    (`generic_runner.port_arguments`), un cran plus bas. La méthode se LIT sur le contrat de tâche
    (`backend_inventory.TASK_CONTRACTS` : celle qu'il déclare abstraite, `run` pour l'OCR,
    `transcribe` pour la parole) ; sans contrat, le point d'entrée commun `process`. Une valeur
    que la méthode ne connaît pas est écartée — sauf si elle accepte `**kwargs`."""
    import inspect
    target = getattr(instance, _work_method(type(instance)))
    params = inspect.signature(target).parameters.values()
    if not any(p.kind is p.VAR_KEYWORD for p in params):
        names = {p.name for p in params}
        values = {k: v for k, v in values.items() if k in names}
    return target(**values)


def work_method_accepts(cls, name: str) -> bool:
    """La méthode de travail du contrat de `cls` reçoit-elle une valeur nommée `name` ? — lu sur
    sa SIGNATURE (aucune déclaration à tenir à côté) : `tasks_gen` ne compose un corps que si le
    contrat reçoit le port d'entrée de l'app sous son nom. Un `**kwargs` ne compte pas : il
    avalerait le port sans que la méthode le lise (`transcribe(audio_path, …, **kwargs)`)."""
    import inspect
    return name in inspect.signature(getattr(cls, _work_method(cls))).parameters


def _contract_class(cls):
    """La classe de CONTRAT de tâche (`TASK_CONTRACTS`) dont `cls` dérive, ou None."""
    from wama.common.services.backend_inventory import TASK_CONTRACTS
    contract_names = {spec[1] for spec in TASK_CONTRACTS.values()}
    return next((k for k in cls.__mro__ if k.__name__ in contract_names), None)


def _work_method(cls) -> str:
    """Nom de la méthode de travail que le contrat de tâche de `cls` déclare (`process` sinon) :
    sa méthode d'INSTANCE abstraite propre. Une méthode de classe abstraite n'en est pas une
    (`ImageGenerationBackend.is_available`, une sonde) ; deux candidates lèvent — un contrat
    ambigu se corrige à sa déclaration, il ne se tranche pas par l'ordre alphabétique."""
    import inspect
    klass = _contract_class(cls)
    if klass is None:
        return 'process'
    common = set(getattr(BaseModelBackend, '__abstractmethods__', ()))
    own = sorted(name for name in set(getattr(klass, '__abstractmethods__', ())) - common
                 if not isinstance(inspect.getattr_static(klass, name, None),
                                   (classmethod, staticmethod)))
    if len(own) > 1:
        raise TypeError(f"{klass.__name__} : contrat ambigu, plusieurs méthodes de travail {own}")
    return own[0] if own else 'process'


def route_for_nature(package: str, nature: str, routes: dict = None):
    """La porte par NATURE d'entrée : le callable que les `ROUTES` d'une app déclarent pour
    `nature`, au contrat commun des routes (« fichier » ou « texte », marche B1).

    L'AUTRE moitié du routage, et pas un second chemin vers un backend : les trois portes
    ci-dessus vont du MODÈLE au backend (le catalogue) ; celle-ci suit la décision de routage
    de l'APP (`backends/__init__.ROUTES`, « la frontière », 397cbe25) — une nature mène à une
    fonction de l'app, qui résout elle-même son modèle par les portes du catalogue.

    `package` : le paquet de l'app appelante (`__package__`) — l'import est RELATIF À LUI, ce
    qui laisse une jumelle du bac à sable résoudre SES copies de `backends/` sans citer un nom
    d'app. `routes` : la table quand l'appelant la tient déjà (corps généré, depuis le
    manifeste) ; sinon celle du paquet `backends` de l'app.

    Une nature sans route LÈVE (`ValueError`) : la tâche échoue en le disant, elle ne tombe
    jamais sur une route « par défaut ». Né le 2026-10-05 : la résolution était recopiée trois
    fois (enhancer, describer, corps émis par `tasks_gen`) et le converter, qui déclare ses
    ROUTES, les contournait par un `if/elif` écrit à la main."""
    from importlib import import_module
    if routes is None:
        routes = getattr(import_module('.backends', package), 'ROUTES', None) or {}
    path = routes.get((nature or '').strip())
    if not path:
        raise ValueError(f"Nature d'entrée non supportée : {nature!r} (aucune route déclarée)")
    module, name = path.rsplit('.', 1)
    return getattr(import_module('.' + module, package), name)


# ── Clé CATALOGUE d'un modèle résident, résolue À LA LECTURE (2026-09-14) ───────────────
#
# Le contrat de backend publie au registre VRAM `<module>.<Classe>:<pid>#@<nom local>` : le
# process qui charge ne connaît que sa classe et le nom qu'il sert — et le service TTS n'a pas
# d'ORM. La clé se reconstitue ICI, par la moitié inverse du lien que `backend_for_model` suit
# dans l'autre sens : parmi les modèles du catalogue que cette classe exécute, celui que ce nom
# désigne. Avant, la source se DÉDUISAIT du chemin du module (`base._app_of`) — juste tant que
# les backends vivaient dans les apps, faux pour les 101 modèles résolus depuis leur
# déménagement sous `common/backends/` (397cbe25 ; mesuré le 2026-09-14 : 0 clé juste).
CATALOG_INDEX_TTL_S = 60.0
_CATALOG_INDEX: dict = {}


def invalidate_catalog_index() -> None:
    """Le prochain `catalog_keys_for_owner` relit le catalogue (après une synchro, un test)."""
    _CATALOG_INDEX.clear()


def _catalog_index() -> dict:
    """{`module.Classe`: [(clé, dépôt du Hub)]} — mémoïsé une minute : le catalogue ne bouge qu'à la
    synchro, et les lecteurs de résidence (sélecteur, model_manager) l'interrogent souvent."""
    import time
    now = time.monotonic()
    hit = _CATALOG_INDEX.get('index')
    if hit is not None and now - hit[0] < CATALOG_INDEX_TTL_S:
        return hit[1]
    from wama.model_manager.models import AIModel
    from wama.common.services.backend_inventory import resolvable_entries
    entries = resolvable_entries()
    index: dict = {}
    # Tout ce que `backend_for_model` lit d'une ligne : un champ oublié se relit ligne par ligne —
    # `capabilities` manquait depuis le 2026-09-29, soit 902 requêtes par index (2026-12-25).
    for ligne in AIModel.objects.only('model_key', 'platform_ref', 'composition', 'capabilities'):
        classe = backend_for_model(ligne, entries)
        if classe is not None:
            index.setdefault(f"{classe.__module__}.{classe.__name__}", []).append(
                (ligne.model_key, ligne.hf_repo))
    _CATALOG_INDEX['index'] = (now, index)
    return index


def prime_catalog_index() -> int:
    """Remplit l'index du catalogue (et, par lui, importe les modules de backends) — rend le
    nombre de classes indexées. Porte PUBLIQUE du préchauffage de l'assistant
    (`assistant_engine.warm_up`) : le premier tirage « auto » d'un processus payait ~5 s ici."""
    return len(_catalog_index())


def match_local_name(rows, name: str) -> list:
    """Clés, parmi les lignes `(clé, dépôt)` d'une classe, que désigne le nom local `name`.

    La première règle qui trouve l'emporte :
      1. égalité avec la clé, l'identifiant (après la source), le dernier segment ou le dépôt
         (`yolov8n.pt` → `anonymizer:yolo:yolov8n.pt` ; `Qwen/Qwen3-ASR-1.7B`) ;
      2. dernier composant du dépôt égal au nom, ou finissant par `-<nom>` (Whisper :
         `large-v3` → `Systran/faster-whisper-large-v3`, `tiny` → `Systran/faster-whisper-tiny`) ;
      3. la classe n'exécute qu'UN modèle du catalogue → c'est lui (Kokoro-onnx, Audio8…).
    Sinon [] : entre plusieurs modèles, on ne devine pas. Un nom qui en désigne plusieurs les
    rend tous (mêmes poids servis sous deux clés).
    """
    name = (name or '').strip()
    if not name or not rows:
        return []
    exact = [cle for cle, hf in rows
             if name in (cle, cle.split(':', 1)[-1], cle.rsplit(':', 1)[-1], hf)]
    if exact:
        return exact
    base = name.rstrip('/').rsplit('/', 1)[-1]
    par_hf = [cle for cle, hf in rows if hf and (
        hf.rsplit('/', 1)[-1] == base or hf.rsplit('/', 1)[-1].endswith(f'-{base}'))]
    if par_hf:
        return par_hf
    return [rows[0][0]] if len(rows) == 1 else []


def catalog_keys_for_owner(owner: str) -> list:
    """Clés catalogue désignées par une clé d'owner du registre VRAM — [] si rien ne se résout.

    Un suffixe qui n'est pas un nom local (`ollama-host#ollama:gemma3:4b`) EST déjà une clé.
    """
    from wama.common.services.resource_governor import OWNER_LOCAL_NAME_PREFIX, OWNER_MODEL_SEP
    if not owner or OWNER_MODEL_SEP not in owner:
        return []
    detenteur, suffixe = owner.split(OWNER_MODEL_SEP, 1)
    suffixe = suffixe.strip()
    if not suffixe:
        return []
    if not suffixe.startswith(OWNER_LOCAL_NAME_PREFIX):
        return [suffixe]
    classe = detenteur.rsplit(':', 1)[0]            # `<module>.<Classe>:<pid>`
    try:
        rows = _catalog_index().get(classe, [])
    except Exception as e:                          # hors Django, base absente : pas de verdict
        logger.debug('[backends] catalogue illisible pour %s : %s', owner, e)
        return []
    return match_local_name(rows, suffixe[len(OWNER_LOCAL_NAME_PREFIX):])


def backend_missing(model) -> Optional[str]:
    """Raison si `model` est POSITIVEMENT sans backend, sinon None.

    `model` : AIModel (ou tout porteur de `composition`/`backend_ref`).
    """
    # ⚠ Un court-circuit `if model.backend_ref: return None` vivait ICI jusqu'au 2026-09-05.
    # Il partait d'une idée juste — « l'app qui déclare un backend l'assume » — mais
    # `backend_ref` porte un nom d'APP, pas de backend : il attestait donc une APPARTENANCE,
    # jamais une EXÉCUTABILITÉ. Résultat : tout modèle rattaché à une app était réputé
    # exécutable, y compris quand son moteur n'existait nulle part. Il masquait exactement ce
    # que cette fonction existe pour dire.
    #
    # RETIRÉ après avoir MESURÉ son effet réel : sur 174 modèles, un SEUL change de verdict
    # (`ResembleAI/chatterbox` → moteur `chatterbox-tts`, qu'aucun backend ne pilote —
    # vérifié : `wama/synthesizer/backends/` n'en contient pas). Le nouveau verdict est JUSTE.
    # Les 159 modèles qui ne déclarent pas de moteur restent non condamnés : on ne condamne
    # pas ce qu'on ne sait pas mesurer.
    #
    # Le CHAMP `backend_ref` survit à son court-circuit : il sert encore la PROVENANCE du lien
    # au registre des backends (`lien='backend_ref'`). Son retrait complet reste un chantier —
    # il suppose que les 95 modèles qui le portent déclarent leur moteur (14 aujourd'hui).
    composition = getattr(model, 'composition', None) or {}
    runtime = composition.get('runtime') or {}
    # Un modèle qu'une BRIQUE ou une app charge elle-même, hors de tout backend (`loaded_by`,
    # 2026-10-31 — le banc, la diarisation… le navigateur) a sa route : il n'est pas condamné.
    # Le module nommé est VÉRIFIÉ par une garde (`tests_model_loaded_by`), pas importé ici.
    if runtime.get('loaded_by'):
        return None
    engine = runtime.get('engine') or ''
    if engine:
        if engine not in known_engines():
            # Deux raisons que ce message CONFONDAIT (2026-12-02, `inworld-voice-isolation`) :
            # aucun backend ne déclare ce moteur — le geste est d'en écrire un —, ou un backend le
            # déclare et ses paquets ne s'importent pas — le geste est d'installer la librairie.
            # Sous « sans backend installé », l'assistant puis le plan d'intégration renvoyaient
            # au backend, qui existait.
            missing = engine_missing_packages(engine)
            if missing:
                return (f"moteur « {engine} » : son backend existe, ses paquets ne s'importent "
                        f"pas ({', '.join(missing)})")
            return f"moteur « {engine} » sans backend installé"
        return _unserved_by_task_contract(model, engine)
    # ⚠⚠ AUCUN MOTEUR DÉCLARÉ — la permissivité est LEVÉE pour le seul cas sans route (décision
    # de Fabien, 2026-09-29). Elle se justifiait le 05/09 : 159 modèles sur 174 ne déclaraient
    # pas de moteur, les condamner aurait grisé des listes entières. Remesuré le 29/09 : 2 lignes
    # sur tout le catalogue hors candidats (109 installés, 11 non téléchargés et 24 distants en
    # déclarent tous un) — et ce sont exactement les deux inexécutables, deux lignes du balayage
    # générique qu'aucune app ne porte (Supra2-IMG-ONNX, Minimax-h3). La première était PROPOSÉE
    # au select texte→image par la route F4b et pouvait gagner le tirage, puis échouer au
    # lancement. *Une permissivité justifiée par un compte se remesure quand le compte change.*
    #
    # Le critère est la SOURCE, pas `backend_ref` (qui n'atteste qu'une appartenance — cf. plus
    # haut) : seule une ligne du BALAYAGE GÉNÉRIQUE (`generic_scan_sources`) n'a, sans moteur,
    # aucune route. Une ligne d'app est routée par le gestionnaire de son app ; une ligne Ollama
    # a son moteur par nature ; un candidat n'est pas proposé à l'exécution ; un distant est
    # exécuté par son fournisseur.
    if (getattr(model, 'source', '') not in generic_scan_sources()
            or getattr(model, 'is_proposed', False)
            or getattr(model, 'execution', '') == 'cloud'):
        return None
    return "aucun moteur déclaré et aucune app ne le porte — aucune route d'exécution"


def _unserved_by_task_contract(model, engine: str) -> Optional[str]:
    """Raison si le moteur existe mais qu'AUCUN backend du contrat LIANT de la tâche ne sert CE
    modèle, sinon None (2026-09-30).

    « Le moteur est exécutable » ne disait pas « ce modèle l'est » : FrWhisper, LinTO et Kyutai
    STT, installés « poids seulement », déclarent `transformers` — moteur bien servi, par
    Qwen3-ASR. Le select les proposait donc comme lançables, et le lancement échouait ou les
    confiait au mauvais backend. Limité aux contrats LIANTS (`TASK_CONTRACTS`) et aux moteurs
    que le VIVIER de backends connaît : c'est là, et seulement là, que la résolution sait dire
    non ; ailleurs le verdict reste permissif, comme avant."""
    import time
    from wama.common.services.backend_inventory import TASK_CONTRACTS, resolve_entry
    task = (getattr(model, 'capabilities', None) or {}).get('task') or ''
    contract = TASK_CONTRACTS.get(task)
    if not contract or not contract[2]:
        return None
    from wama.common.utils.model_keys import backend_model_id
    model_id = backend_model_id(getattr(model, 'model_key', '') or '')
    memo_key, now = (engine, model_id, task), time.monotonic()
    hit = _CONTRACT_VERDICT_CACHE.get(memo_key)
    if hit is not None and now - hit[0] < ENGINE_CACHE_TTL_S:
        return hit[1]
    # Le vivier mémorisé à la SOURCE (`resolvable_entries`, 2026-10-13) — sa copie locale ici
    # était le seul endroit qui en profitait.
    from wama.common.services.backend_inventory import resolvable_entries
    entries = resolvable_entries()
    # Un moteur servi HORS du vivier (inventaire de noms : `audio-cpp`, `ollama`, le service TTS)
    # n'a pas de backend à résoudre : la résolution ne sait rien en dire, on ne condamne pas.
    if not any(e.engine == engine for e in entries):
        verdict = None
    elif resolve_entry(engine, model_id, entries, task=task) is not None:
        verdict = None
    else:
        verdict = f"moteur « {engine} » : aucun backend de {task} ne sert ce modèle"
    _CONTRACT_VERDICT_CACHE[memo_key] = (now, verdict)
    return verdict


#: Verdicts par contrat, mémorisés une minute comme `_EXECUTABLE_CACHE` (le vivier qui les fonde
#: l'est à sa source, `backend_inventory.resolvable_entries`, depuis le 2026-10-13) :
#: une liste d'options demande le verdict de CHACUN de ses modèles, et relire le vivier coûtait
#: ~0,4 s par modèle sur `/mnt/d` (mesuré le 2026-09-30).
_CONTRACT_VERDICT_CACHE: dict = {}


#: Sources des lignes créées par le BALAYAGE GÉNÉRIQUE d'un snapshot (`model_registry`,
#: « catalogué ≠ utilisable ») : aucune app ne les déclare, seul un moteur DÉCLARÉ les rend
#: exécutables. Les autres sources sont des apps (leur gestionnaire route) ou des plateformes
#: qui exécutent elles-mêmes (Ollama, fournisseurs distants).
#: `github` (2026-10-07) : une version GitHub installée est cataloguée par la même passe que les
#: snapshots HF (`_github_release_to_model`) — même statut, « catalogué ≠ utilisable ».
def generic_scan_sources() -> frozenset:
    """Les sources des lignes « catalogué ≠ utilisable » : les familles « catalogue » et « poids » du
    registre des sources (Hugging Face, GitHub, les serveurs de poids officiels). DÉRIVÉES depuis le
    2026-10-27, au lieu d'une liste écrite ici qui portait `custom` et aurait dû apprendre chaque
    serveur de poids un par un."""
    from wama.common.external_sources import SOURCES
    return frozenset(s.key for s in SOURCES if s.kind in ('catalogue', 'poids'))


class BackendManager:
    """Registre + cycle de vie de backends `BaseModelBackend` (singletons keep_loaded)."""

    def __init__(self, name: str = "backend", priority: Optional[List[str]] = None):
        self.name = name
        self.priority = list(priority or [])
        self._backends: Dict[str, Type[BaseModelBackend]] = {}
        self._instances: Dict[str, BaseModelBackend] = {}

    # ── Enregistrement ───────────────────────────────────────────────────────
    def register(self, key: str, backend_cls: Type[BaseModelBackend]) -> None:
        self._backends[key] = backend_cls

    def register_many(self, mapping: Dict[str, Type[BaseModelBackend]]) -> None:
        for k, c in mapping.items():
            self.register(k, c)

    def keys(self) -> List[str]:
        return list(self._backends)

    # ── Disponibilité / infos ────────────────────────────────────────────────
    def available(self) -> Dict[str, bool]:
        """{clé: is_available()} — quels backends peuvent réellement tourner."""
        out = {}
        for k, c in self._backends.items():
            try:
                out[k] = bool(c.is_available())
            except Exception as e:  # is_available d'un backend ne doit jamais casser le manager
                logger.debug("[%s] is_available(%s) a levé: %s", self.name, k, e)
                out[k] = False
        return out

    def info(self) -> Dict[str, dict]:
        out = {}
        for k, c in self._backends.items():
            try:
                avail = bool(c.is_available())
                missing = c.missing_packages()
            except Exception:
                avail, missing = False, []
            out[k] = {
                'available': avail,
                'missing_packages': missing,
                'description': getattr(c, 'description', ''),
                'recommended_vram_gb': getattr(c, 'recommended_vram_gb', None),
                'loaded': k in self._instances,
            }
        return out

    # ── Récupération / sélection ─────────────────────────────────────────────
    def _auto_select(self) -> Optional[str]:
        avail = self.available()
        for k in self.priority:               # priorité explicite d'abord
            if avail.get(k):
                return k
        for k, ok in avail.items():            # sinon premier dispo
            if ok:
                return k
        return None

    def get_backend(self, key: Optional[str] = None) -> Optional[BaseModelBackend]:
        """
        Retourne l'INSTANCE (singleton keep_loaded) du backend `key`. Si key=None, auto-sélection
        par priorité parmi les disponibles. None si rien ne correspond / n'est disponible.
        """
        if key is None:
            key = self._auto_select()
        if key is None:
            return None
        cls = self._backends.get(key)
        if cls is None:
            logger.warning("[%s] backend inconnu: %s", self.name, key)
            return None
        if key not in self._instances:
            self._instances[key] = cls()
        return self._instances[key]

    # ── Cycle de vie ─────────────────────────────────────────────────────────
    def unload(self, key: str) -> None:
        inst = self._instances.pop(key, None)
        if inst is not None:
            try:
                inst.unload()
            except Exception as e:
                logger.warning("[%s] unload(%s) a levé: %s", self.name, key, e)

    def unload_all(self) -> None:
        for k in list(self._instances):
            self.unload(k)
