"""
L'EXÉCUTEUR d'`ISOLATION` (multi-venv, marche 7) : la glu d'un process dont le backend vit dans un
AUTRE environnement s'exécute dans le service de cet environnement.

Ce qui part, et pourquoi c'est la GLU et non le backend : le squelette des tâches (`task_skeleton`)
garde tout ce qui ORDONNANCE — la file, l'attente de la carte, la tâche déclarée au gouverneur, les
lignes d'exécution, la re-livraison, la durée max. Le worker `gpu` reste ainsi le seul ordonnanceur
(décision A de Fabien, 2026-11-11). Seul le TRAVAIL du process part : la glu, telle que l'app l'a
écrite, avec son contexte reconstruit à l'identique. Elle y retrouve la même base, le même Redis, le
même gouverneur et les mêmes réglages (le service fait `django.setup()`) — « tout fonctionne comme en
mono-venv » (exigence du 2026-11-11). Envoyer le BACKEND aurait demandé de faire traverser le réseau
à l'API propre de chaque contrat de tâche (paramètres, images, rappels de progression) : une
traduction par contrat, là où la glu n'a qu'un contrat, commun à toutes les apps.

    déclaration   ISOLATION = "env:<nom>" sur la classe du backend (`BaseModelBackend.ISOLATION`)
    côté WORKER   run_glue(environnement, glue, item, ctx) → le retour de la glu
                  (`service_jobs.run_job` : ⏹, durée max et relance de l'élément arrêtent le travail)
    côté SERVICE  glue_handler(payload, job) — monté par `common/environment_service/service.py`

Le travail traverse en JSON (`service_jobs`) : l'élément voyage par sa clé, la glu par son chemin
d'import, le contexte par ce que le squelette y a posé ; le retour de la glu (`fields`, `models`,
`label`…) revient tel quel — une glu qui rendrait une valeur non JSON échoue EN LE DISANT.
"""
from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

#: Le préfixe de la forme EXÉCUTÉE d'`ISOLATION` : le nom d'un environnement déclaré
#: (`WAMA_ENVIRONMENTS`). Les deux autres formes (`venv:<chemin>`, `service:<url>`) restent des
#: déclarations que rien n'exécute.
ENVIRONMENT_ISOLATION = 'env:'

#: Le traitement que le service d'un environnement sait faire (`JobBoard`).
GLUE_JOB = 'glue'


class IsolatedElsewhere(RuntimeError):
    """Le backend vit dans un autre environnement : il ne s'instancie pas ici."""


def backend_environment(cls) -> str:
    """L'environnement que la classe de backend `cls` déclare (`ISOLATION = "env:<nom>"`), '' sinon
    — y compris pour les deux formes que rien n'exécute."""
    isolation = (getattr(cls, 'ISOLATION', '') or '').strip()
    return isolation[len(ENVIRONMENT_ISOLATION):].strip() if isolation.startswith(ENVIRONMENT_ISOLATION) else ''


def foreign_environment(cls) -> str:
    """L'environnement de `cls` quand ce n'est PAS celui de ce processus ('' : il tourne ici)."""
    environment = backend_environment(cls)
    if not environment:
        return ''
    from wama.common.utils.service_supervision import process_environment
    return '' if environment == process_environment() else environment


def model_environment(model_key: str) -> str:
    """L'environnement AUTRE où se charge le modèle `model_key` ('' : ici, ou rien de déclaré). La
    classe vient de la porte commune (`backend_for_key`) ; une clé que rien ne sert reste ici — c'est
    la glu qui dira pourquoi elle ne peut pas le charger."""
    if not model_key:
        return ''
    try:
        from wama.common.backends.manager import backend_for_key
        cls = backend_for_key(model_key)
    except Exception:  # noqa: BLE001 — catalogue illisible : la glu tourne ici, comme avant
        logger.debug('[environnements] backend de %s illisible', model_key, exc_info=True)
        return ''
    return foreign_environment(cls) if cls is not None else ''


def environment_service_of(cls) -> str:
    """Le service qui charge les modèles de `cls` quand il vit dans un autre environnement — celui de
    cet environnement ('' sinon). Le `SERVED_BY` d'un backend isolé, dérivé (`served_by_for_key`)."""
    environment = backend_environment(cls)
    if not environment:
        return ''
    from wama.common.utils.service_supervision import environment_service
    return environment_service(environment)


# ── Côté WORKER ──────────────────────────────────────────────────────────────────────────────


def _import_path(function) -> str:
    """`module:nom` d'une fonction que le service importera. Une fonction locale (une fermeture) ne
    s'importe pas : `ValueError`, que la tâche dit."""
    qualname = getattr(function, '__qualname__', '') or ''
    if not qualname or '<locals>' in qualname or '<lambda>' in qualname:
        raise ValueError(f"la glu {function!r} n'est pas une fonction de module : elle ne peut pas "
                         "s'exécuter dans le service d'un autre environnement")
    return f'{function.__module__}:{qualname}'


def _import(path: str):
    from importlib import import_module
    module, _, qualname = path.partition(':')
    target = import_module(module)
    for part in qualname.split('.'):
        target = getattr(target, part)
    return target


def _payload(glue, item, ctx) -> dict:
    """Ce qui reconstruit, dans le service, l'appel `glue(item, ctx)` du squelette. La part de barre
    et l'écriture de progression de l'app ne traversent PAS : la glu annonce 0–100 là-bas, et c'est
    le worker qui l'écrit (`run_glue`) — une écriture de progression peut être une fermeture."""
    model = type(item)
    return {
        'glue': _import_path(glue),
        'app_id': ctx.app_id,
        'model': f'{model._meta.app_label}.{model.__name__}',
        'item_id': item.pk,
        'launch': ctx.launch,
        'model_key': ctx.model_key,
        'redelivered': bool(ctx.redelivered),
        'step': ctx.step,
        'snapshot': ctx.snapshot,
        'previous_snapshot': ctx.previous_snapshot,
        'cut_inputs': list(ctx.cut_inputs or ()),
    }


#: Un environnement que la route CONSTRUIT : la tâche l'attend (toutes les 30 s, une heure au plus)
#: au lieu d'échouer — la construction suit la validation d'une librairie, sans geste de plus.
BUILD_WAIT_S, BUILD_WAIT_ATTEMPTS = 30, 120


def run_glue(environment: str, glue, item, ctx) -> dict:
    """Exécute `glue(item, ctx)` dans le service de `environment` et rend son retour — l'appel du
    squelette, ailleurs. Chaque sonde du contrat long rejoue ICI la progression annoncée là-bas
    (`ctx.progress` : part de barre, écriture de l'app, et vérification que le lancement est toujours
    celui de l'élément) — ⏹ ou une relance arrêtent donc le travail côté service, comme la durée max
    du squelette. La glu écrit elle-même la console et les fichiers (même base, même cache, même
    disque). Ce que la glu attend là-bas (`ServiceNotReady` : un modèle à installer) est une attente
    ici aussi, comme un environnement en construction ; un arrêt vu là-bas se relit ici
    (`LaunchSuperseded`)."""
    from wama.common.services.service_jobs import JobFailed, run_job
    from wama.common.utils.service_supervision import (BUILDING_MARKER, declared_environments,
                                                       environment_action_refusal,
                                                       environment_built, environment_service)
    from wama.common.utils.task_skeleton import ServiceNotReady
    service = environment_service(environment)
    if not service:
        raise IsolatedElsewhere(f"l'environnement « {environment} » n'a pas de service "
                                "(inconnu, ou venv Windows) : ce modèle ne peut pas s'exécuter")
    if not environment_built(environment):
        if (declared_environments()[environment] / BUILDING_MARKER).exists():
            raise ServiceNotReady(
                f"l'environnement « {environment} » se construit : la tâche attend",
                countdown=BUILD_WAIT_S, max_attempts=BUILD_WAIT_ATTEMPTS,
                gave_up=f"l'environnement « {environment} » n'est pas construit après une heure")
        raise IsolatedElsewhere(environment_action_refusal(environment) or
                                f"l'environnement « {environment} » n'est pas construit")
    ctx.console(f"Exécution dans l'environnement « {environment} ».", level='info')
    try:
        answer = run_job(service, GLUE_JOB, _payload(glue, item, ctx), heartbeat=ctx.progress)
    except JobFailed:
        # Arrêté là-bas parce que l'élément a quitté ce lancement : ici aussi, sans rien écrire.
        ctx.check_current(force=True)
        raise
    wait = answer.get('wait')
    if wait:
        raise ServiceNotReady(wait['message'], countdown=wait['countdown'],
                              max_attempts=wait['max_attempts'], gave_up=wait['gave_up'])
    # L'élément supprimé ou relancé pendant le travail : la tâche se retire, comme ici.
    ctx.check_current(force=True)
    # La glu a pu écrire l'élément là-bas : la suite du squelette lit la base, pas l'ancienne copie.
    item.refresh_from_db()
    ctx.step_models = [k for k in answer.get('step_models') or [] if k]
    return answer.get('result') or {}


# ── Côté SERVICE ─────────────────────────────────────────────────────────────────────────────


def _context(payload: dict, item, job):
    """Le `TaskContext` du squelette, reconstruit : mêmes poignées, même mémoire de lancement. La
    progression de la glu (0–100 de SON travail) va au travail, que le worker sonde et écrit ; ⏹
    envoyé par le worker (`DELETE /jobs/<id>`) se lit comme un arrêt de l'élément
    (`LaunchSuperseded`, qu'une glu ne peut pas avaler)."""
    from django.apps import apps

    from wama.common.utils.task_skeleton import LaunchSuperseded, TaskContext

    class _EnvironmentContext(TaskContext):
        def check_current(self, force: bool = False) -> None:
            if job.cancelled:
                raise LaunchSuperseded()
            super().check_current(force)

        def progress(self, pct: int, msg: str = None) -> None:
            self.check_current()
            job.progress(max(0.0, min(100.0, float(pct))), msg)

    ctx = _EnvironmentContext(payload['app_id'], apps.get_model(payload['model']), item)
    ctx.launch = payload.get('launch') or ''
    ctx.model_key = payload.get('model_key')
    ctx.redelivered = bool(payload.get('redelivered'))
    ctx.enter_step(payload.get('step'), 0.0, 100.0)
    ctx.snapshot = payload.get('snapshot')
    ctx.previous_snapshot = payload.get('previous_snapshot')
    ctx.cut_inputs = tuple(payload.get('cut_inputs') or ())
    return ctx


def glue_handler(payload: dict, job) -> dict:
    """Le traitement `glue` du service d'un environnement : l'élément relu, la glu importée, appelée
    avec son contexte. Rend `{'result': retour de la glu, 'step_models': […]}`, ou `{'wait': …}`
    quand la glu ATTEND (un modèle que la route installe) — le worker re-livre alors sa tâche."""
    from django.apps import apps
    from django.db import close_old_connections

    from wama.common.services.service_jobs import JobCancelled
    from wama.common.utils.task_skeleton import (LaunchSuperseded, ServiceNotReady,
                                                 set_console_domain)
    close_old_connections()
    try:
        item = apps.get_model(payload['model']).objects.select_related('user').get(
            pk=payload['item_id'])
        set_console_domain(payload['app_id'], item)
        ctx = _context(payload, item, job)
        result = _import(payload['glue'])(item, ctx) or {}
    except LaunchSuperseded:
        raise JobCancelled() from None
    except ServiceNotReady as wait:
        return {'wait': {'message': str(wait), 'countdown': wait.countdown,
                         'max_attempts': wait.max_attempts, 'gave_up': wait.gave_up}}
    finally:
        close_old_connections()
    answer = {'result': result, 'step_models': list(ctx.step_models)}
    try:
        json.dumps(answer)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"la glu {payload['glue']} rend une valeur qui ne traverse pas en JSON "
                        f"({exc})") from None
    return answer
