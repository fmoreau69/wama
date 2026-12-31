"""
L'EXÉCUTEUR multi-venv (marche 7) : la glu d'un process dont le modèle s'exécute dans un AUTRE
environnement s'exécute dans le service de cet environnement.

L'environnement d'un modèle se DÉRIVE, il ne se déclare pas (Fabien, 2026-12-07 : « aligné sur le
fonctionnement des modèles » — comme `select_model` dérive le modèle du besoin) : le premier
environnement d'exécution qui porte ce que le modèle EXIGE (`model_environments`). L'ancienne
déclaration sur la classe (`ISOLATION = "env:<nom>"`) est retirée (`REMOVAL_LEDGER`) : elle doublait
celle des librairies, et ne voyait pas qu'un même backend sert des modèles de deux environnements.

Ce qui part, et pourquoi c'est la GLU et non le backend : le squelette des tâches (`task_skeleton`)
garde tout ce qui ORDONNANCE — la file, l'attente de la carte, la tâche déclarée au gouverneur, les
lignes d'exécution, la re-livraison, la durée max. Le worker `gpu` reste ainsi le seul ordonnanceur
(décision A de Fabien, 2026-11-11). Seul le TRAVAIL du process part : la glu, telle que l'app l'a
écrite, avec son contexte reconstruit à l'identique. Elle y retrouve la même base, le même Redis, le
même gouverneur et les mêmes réglages (le service fait `django.setup()`) — « tout fonctionne comme en
mono-venv » (exigence du 2026-11-11). Envoyer le BACKEND aurait demandé de faire traverser le réseau
à l'API propre de chaque contrat de tâche (paramètres, images, rappels de progression) : une
traduction par contrat, là où la glu n'a qu'un contrat, commun à toutes les apps.

    dérivation    model_environment(clé) → l'environnement AUTRE où s'exécute le modèle, ou ''
    côté WORKER   run_glue(environnement, glue, item, ctx) → le retour de la glu
                  (`service_jobs.run_job` : ⏹, durée max et relance de l'élément arrêtent le travail)
    côté SERVICE  glue_handler(payload, job) — monté par `common/environment_service/service.py`

Le travail traverse en JSON (`service_jobs`) : l'élément voyage par sa clé, la glu par son chemin
d'import, le contexte par ce que le squelette y a posé ; le retour de la glu (`fields`, `models`,
`label`…) revient tel quel, ses `fields` par l'encodeur de Django et relus par leur champ (une date
`timezone.now()` traverse) — une glu qui rendrait une autre valeur non JSON échoue EN LE DISANT.
"""
from __future__ import annotations

import json
import logging
import sys

logger = logging.getLogger(__name__)

#: Le traitement que le service d'un environnement sait faire (`JobBoard`).
GLUE_JOB = 'glue'
#: Et une FONCTION de module seule, sans élément ni contexte (`run_call`, 2026-12-31) : une mesure du banc
#: sur un modèle d'un autre environnement.
CALL_JOB = 'call'


class IsolatedElsewhere(RuntimeError):
    """Le modèle s'exécute dans un autre environnement : son backend ne s'instancie pas ici."""


def model_environments(row, entries=None, environments=None, executor=None) -> list:
    """Les environnements d'exécution (`service_supervision.executing_environments`, la référence
    d'abord) qui portent ce qu'EXIGE le modèle de la ligne de catalogue `row` — DÉRIVÉ, jamais
    déclaré :
      • les modules de son backend (`REQUIRED_PACKAGES`, `library_index.environment_has_module`) —
        la classe que résout la porte commune (`library_index.model_executor`) ;
      • quand son moteur EST la librairie dont son snapshot nomme les classes
        (`model_registry.snapshot_classes` : `transformers` et ses `architectures`, `diffusers` et
        son `_class_name`), l'une de ces classes exportée par cette librairie dans l'environnement
        (`library_index.class_environments`) — la preuve même du moteur
        (`model_registry.transformers_class_known`), posée dans chaque environnement.
    [] : aucun backend ne le sert, une brique le charge elle-même (`loaded_by`, elle tourne là où on
    l'appelle), ou aucun environnement ne porte ce qu'il exige — la route le dit
    (`installed_transformers_gap`). Ce que ni le backend ni le snapshot ne disent (une version dont
    une classe présente partout aurait besoin) n'est pas deviné : ⏳ à établir au cas par cas
    (FLUX 3, `INFRA_WSL_VS_WINDOWS §Le second venv`).
    `environments` : la liste à essayer, dans son ordre, à la place des environnements d'exécution
    — la construction y met celui qu'elle achève, pas encore « construit » (`environment_models`).
    `executor` : la classe d'un backend PROPOSÉ, pas encore écrit — son essai tourne là où il
    tournera une fois validé (`backend_proposals.trial_environment`)."""
    from wama.common.services.library_index import (class_environments, environment_has_module,
                                                    model_executor)
    from wama.common.utils.service_supervision import executing_environments
    executor = executor or model_executor(row, entries)
    if not isinstance(executor, type):
        return []
    environments = list(environments) if environments is not None else executing_environments()
    engine = ((getattr(row, 'composition', None) or {}).get('runtime') or {}).get('engine') or ''
    path = getattr(row, 'local_path', '') or (getattr(row, 'extra_info', None) or {}).get('path')
    if engine and path:
        from wama.model_manager.services.model_registry import snapshot_classes
        library, names = snapshot_classes(path)
        if library and library == engine:
            environments = class_environments(library, names, environments)
    modules = list(getattr(executor, 'REQUIRED_PACKAGES', None) or ())
    return [environment for environment in environments
            if all(environment_has_module(module, environment) for module in modules)]


def environment_models(environment: str, environments=None) -> list:
    """`[(ligne de catalogue, classe de backend)]` des modèles qui s'exécutent dans `environment` —
    ceux dont c'est le PREMIER environnement qui porte ce qu'ils exigent (`model_environments`,
    parmi `environments`, les environnements d'exécution par défaut). Les modèles d'un environnement
    sont ce qu'il doit faire tourner : sa pile (`model_installer.environment_needs`) et la sonde de
    sa construction (`environment_builder._build`) se lisent là, une seule fois. [] : catalogue
    illisible (aucun modèle ne dit son besoin)."""
    from wama.common.services.library_index import model_executor
    try:
        from wama.common.services.backend_inventory import resolvable_entries
        from wama.model_manager.models import AIModel
        entries = resolvable_entries()
        rows = list(AIModel.objects.all())
    except Exception:  # noqa: BLE001
        logger.debug('[environnements] modèles de %s illisibles', environment, exc_info=True)
        return []
    found = []
    for row in rows:
        executor = model_executor(row, entries)
        if not isinstance(executor, type):
            continue
        runs_in = model_environments(row, entries, environments)
        if runs_in and runs_in[0] == environment:
            found.append((row, executor))
    return found


def awaited_environment(row, entries=None) -> str:
    """L'environnement qu'ATTEND le modèle de `row` ('' : aucun) — un environnement secondaire qui a
    un service (`environment_services` : ni la référence, ni un venv Windows), PAS ENCORE CONSTRUIT
    (en construction, ou jamais construit) ou EN COURS D'ÉCRITURE (`in_writing` : pip y a ôté un paquet
    qu'il n'a pas encore reposé), où se déclare (`environment_builder
    .environment_libraries`, les librairies autorisées de son `install.environments`) une librairie
    qu'exige le backend du modèle (`library_index.executor_libraries`). Demandé quand AUCUN
    environnement d'exécution ne le porte (`model_environment`). La tâche y va (`run_glue`) : elle
    ATTEND la construction en cours (`_build_wait`, la même attente qu'un modèle que la route
    installe) ; sans construction, elle échoue en le disant et un ADMINISTRATEUR est prévenu
    (`_announce_unbuilt` — décision de Fabien du 2026-12-08 : construire un environnement reste son
    geste). Une construction qui n'apporte pas ce qui manquait laisse, une fois finie, la glu dire
    pourquoi elle ne peut pas charger le modèle : rien n'est deviné sur ce qu'elle apportera."""
    from wama.common.services.library_index import executor_libraries, model_executor
    from wama.common.utils.service_supervision import environment_built, environment_services
    executor = model_executor(row, entries)
    if not isinstance(executor, type):
        return ''
    wanted = set(executor_libraries(executor))
    if not wanted:
        return ''
    from wama.model_manager.services.environment_builder import environment_libraries, in_writing
    for environment in environment_services().values():
        if environment_built(environment) and not in_writing(environment):
            continue
        if wanted & {lib.key for lib, *_rest in environment_libraries(environment)}:
            return environment
    return ''


def model_environment(model_key: str) -> str:
    """L'environnement AUTRE où s'exécute le modèle `model_key` — le premier de `model_environments`
    quand ce processus n'en est pas, ou celui que la route CONSTRUIT pour lui quand aucun ne le porte
    encore (`awaited_environment` : la tâche y attend, ou y échoue en prévenant un administrateur) — ; '' : il s'exécute ici, ou nulle part (la
    glu dira pourquoi elle ne peut pas le charger), ou ce processus ne tourne dans aucun environnement déclaré (un
    shell Windows, un test : il charge ici, comme avant). Le squelette y envoie la glu
    (`task_skeleton`), la porte commune refuse d'instancier son backend ailleurs (`backend_instance`)
    et son service en dérive (`manager.served_by_for_key`)."""
    if not model_key:
        return ''
    try:
        from wama.common.utils.service_supervision import process_environment
        here = process_environment()
        if not here:
            return ''
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=model_key).first()
        environments = model_environments(row) if row is not None else []
        # Porté nulle part ENCORE : un environnement déclaré mais pas construit le portera peut-être —
        # la tâche y va (`run_glue` : attente tant que la construction tient son verrou, sinon échec
        # dit et administrateur prévenu).
        if not environments and row is not None:
            return awaited_environment(row)
    except Exception:  # noqa: BLE001 — catalogue ou déclaration illisibles : la glu tourne ici
        logger.debug('[environnements] environnement de %s illisible', model_key, exc_info=True)
        return ''
    if not environments or here in environments:
        return ''
    return environments[0]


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
        'launch_settings': ctx.launch_settings,
        'previous_launch_settings': ctx.previous_launch_settings,
        'cut_inputs': list(ctx.cut_inputs or ()),
    }


def _building(environment: str) -> bool:
    """La route ÉCRIT-elle `environment` en ce moment — construction ou mise à jour
    (`update_environment`) ? Le verrou de la construction le dit
    (`environment_builder.BUILD_LOCK_PREFIX`, au cache partagé) — pas le marqueur, qu'une
    construction tuée laisse derrière elle."""
    from wama.model_manager.services.environment_builder import in_writing
    return in_writing(environment)


def _build_wait(environment: str):
    """L'ATTENTE d'un environnement que la route construit : la même que celle d'un modèle que la
    route installe (`model_readiness.INSTALL_POLL_S`, un tour toutes les 30 s), au plus la durée de
    vie du verrou de construction (`BUILD_LOCK_TTL`)."""
    from wama.common.utils.model_readiness import INSTALL_POLL_S
    from wama.common.utils.task_skeleton import ServiceNotReady
    from wama.model_manager.services.environment_builder import BUILD_LOCK_TTL
    return ServiceNotReady(
        f"l'environnement « {environment} » se construit ou se met à jour : la tâche attend",
        countdown=INSTALL_POLL_S, max_attempts=int(BUILD_LOCK_TTL // INSTALL_POLL_S),
        gave_up=f"l'environnement « {environment} » n'a pas fini de se construire ou de se mettre à jour")


#: Une ANNONCE par environnement non construit au plus pendant ce délai (secondes) : chaque tâche qui
#: le demande échoue en le disant, une seule prévient les administrateurs.
UNBUILT_NOTICE_TTL = 6 * 3600
UNBUILT_NOTICE_PREFIX = 'environment_runner:unbuilt_notice:'


def _announce_unbuilt(environment: str, model_key: str = '') -> bool:
    """Prévient les ADMINISTRATEURS (notification dans WAMA et e-mail, `notify_admins`) qu'une tâche
    demande `environment` et qu'il n'est pas construit — décision de Fabien du 2026-12-08 : un
    environnement ne se construit pas tout seul, le construire (y installer une de ses librairies,
    page des librairies) est un geste d'administrateur, comme installer une librairie
    (`LIBRARY_WRITE_ACTIONS`). Au plus une annonce par `UNBUILT_NOTICE_TTL` ; rend True si elle part."""
    from django.core.cache import cache
    if not cache.add(UNBUILT_NOTICE_PREFIX + environment, True, UNBUILT_NOTICE_TTL):
        return False
    try:
        from django.urls import reverse
        url = reverse('model_manager:libraries_catalog')
    except Exception:  # noqa: BLE001 — l'annonce part sans lien plutôt que pas du tout
        url = ''
    from wama.common.utils.notifications import notify_admins
    wanted = f"Le modèle « {model_key} » s'exécute" if model_key else "Une tâche s'exécute"
    notify_admins('environment_unbuilt', f"Environnement « {environment} » à construire",
                  f"{wanted} dans l'environnement « {environment} », déclaré mais pas construit : "
                  "les tâches qui le demandent échouent en le disant.\n"
                  "Le construire : installer une de ses librairies dans cet environnement (page des "
                  "librairies) — un geste d'administrateur.",
                  url=url, audiences=('admin',))
    return True


def _restart_stuck(service: str, job_id: str) -> None:
    """Un travail qui ne s'arrête pas (`service_jobs.STOP_WAIT_S`) : le service est RELANCÉ par la
    surveillance — l'équivalent, pour un service, du processus enfant tué après sa grâce
    (`process_control.run_child`). Le worker `gpu` est seul à y envoyer du travail (décision A) :
    la relance n'emporte que ce travail-là, et la carte n'est rendue qu'une fois le calcul arrêté."""
    # `place_order` : un travail encore vivant prouve que la route n'écrit pas encore dans le venv, même si
    # elle en tient le verrou et attend sa fin.
    from wama.common.utils.service_supervision import place_order
    accepted, message = place_order(service, 'restart')
    logger.warning('[environnements] %s ne s\'arrête pas : %s', job_id, message)
    if not accepted:
        raise RuntimeError(message)


def _fields_to_json(fields: dict) -> dict:
    """Les champs qu'une glu rend (`fields`), mis en JSON avec l'encodeur de Django — une date
    (`timezone.now()`), une durée, un décimal traversent ; le worker les relit par leur champ
    (`_fields_from_json`)."""
    from django.core.serializers.json import DjangoJSONEncoder
    return json.loads(json.dumps(fields, cls=DjangoJSONEncoder))


def _fields_from_json(model, fields: dict) -> dict:
    """Les champs revenus du service, rendus à leur type par LEUR champ (`to_python`) : le squelette
    les écrit et les pose sur l'élément comme en mono-venv."""
    return {name: model._meta.get_field(name).to_python(value) for name, value in fields.items()}


def _service_ready(environment: str, model_key: str = '') -> str:
    """Le service de `environment`, prêt à recevoir du travail — sinon ce qui l'en empêche est LEVÉ : une
    attente (il se construit), ou un refus dit (sans service, pas construit : un administrateur est prévenu)."""
    from wama.common.utils.service_supervision import (environment_action_refusal,
                                                       environment_built, environment_service)
    service = environment_service(environment)
    if not service:
        raise IsolatedElsewhere(f"l'environnement « {environment} » n'a pas de service (celui de "
                                "référence, dont seuls les workers exécutent les tâches, un venv "
                                "Windows, ou un nom inconnu) : ce modèle ne peut pas s'exécuter d'ici")
    # En construction, ou construit et en train d'être MIS À JOUR (2026-12-29, le même verrou) : la route
    # y écrit, son service est arrêté.
    if _building(environment):
        from wama.model_manager.services.environment_builder import ask_recovery
        ask_recovery(environment)
        raise _build_wait(environment)
    if not environment_built(environment):
        _announce_unbuilt(environment, model_key)
        raise IsolatedElsewhere((environment_action_refusal(environment) or
                                 f"l'environnement « {environment} » n'est pas construit")
                                + " — un administrateur est prévenu (notification et e-mail)")
    return service


def run_call(environment: str, function, args, *, model_key: str = ''):
    """`function(*args)` dans le service de `environment` : une fonction de module, des arguments et un
    retour JSON. Pour ce qui n'est la glu d'aucun élément — les essais d'un réglage de moteur."""
    from wama.common.services.service_jobs import run_job
    from wama.common.utils import model_loads
    service = _service_ready(environment, model_key)
    return run_job(service, CALL_JOB, {'function': _import_path(function), 'args': list(args)},
                   stuck=_restart_stuck, loaded=model_loads.note)['result']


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
    from wama.common.utils.task_skeleton import ServiceNotReady
    service = _service_ready(environment, str(getattr(ctx, 'model_key', '') or ''))
    ctx.console(f"Exécution dans l'environnement « {environment} ».", level='info')
    try:
        # Un modèle chargé là-bas ne compte pas plus qu'ici dans la durée max de l'étape (2026-12-22).
        from wama.common.utils import model_loads
        answer = run_job(service, GLUE_JOB, _payload(glue, item, ctx), heartbeat=ctx.progress,
                         stuck=_restart_stuck, loaded=model_loads.note)
    except JobFailed:
        # Arrêté là-bas parce que l'élément a quitté ce lancement : ici aussi, sans rien écrire.
        ctx.check_current(force=True)
        raise
    wait = answer.get('wait')
    if wait:
        raise ServiceNotReady(wait['message'], countdown=wait['countdown'],
                              max_attempts=wait['max_attempts'], gave_up=wait['gave_up'],
                              room_gb=wait.get('room_gb') or 0.0)
    # L'élément supprimé ou relancé pendant le travail : la tâche se retire, comme ici.
    ctx.check_current(force=True)
    # La glu a pu écrire l'élément là-bas : la suite du squelette lit la base, pas l'ancienne copie.
    item.refresh_from_db()
    ctx.step_models = [k for k in answer.get('step_models') or [] if k]
    result = answer.get('result') or {}
    if result.get('fields'):
        result['fields'] = _fields_from_json(type(item), result['fields'])
    return result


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
    ctx.launch_settings = dict(payload.get('launch_settings') or {})
    ctx.previous_launch_settings = dict(payload.get('previous_launch_settings') or {})
    ctx.cut_inputs = tuple(payload.get('cut_inputs') or ())
    return ctx


def call_handler(payload: dict, job) -> dict:
    """Le traitement `call` du service d'un environnement (`run_call`)."""
    from django.db import close_old_connections

    from wama.common.services.resource_governor import release_cached_vram
    from wama.common.utils import model_loads
    close_old_connections()

    def count_load(seconds):
        job.load_s += seconds
    try:
        with model_loads.window(count_load):
            answer = {'result': _import(payload['function'])(*payload['args'])}
        json.dumps(answer)
        return answer
    finally:
        release_cached_vram(sys.exc_info()[1])
        close_old_connections()


def glue_handler(payload: dict, job) -> dict:
    """Le traitement `glue` du service d'un environnement : l'élément relu, la glu importée, appelée
    avec son contexte. Rend `{'result': retour de la glu, 'step_models': […]}`, ou `{'wait': …}`
    quand la glu ATTEND (un modèle que la route installe) — le worker re-livre alors sa tâche."""
    from django.apps import apps
    from django.db import close_old_connections

    from wama.common.services import protection_context
    from wama.common.services.resource_governor import release_cached_vram
    from wama.common.services.service_jobs import JobCancelled
    from wama.common.utils import model_loads
    from wama.common.utils.task_skeleton import (LaunchSuperseded, ServiceNotReady,
                                                 set_console_domain)
    close_old_connections()
    glue = _import(payload['glue'])

    def count_load(seconds):
        job.load_s += seconds
    try:
        item = apps.get_model(payload['model']).objects.select_related('user').get(
            pk=payload['item_id'])
        set_console_domain(payload['app_id'], item)
        ctx = _context(payload, item, job)
        # Chaque chargement vécu pendant la glu s'ajoute au travail, que le worker sonde (`Job.load_s`) ; ce
        # qui protège la card borne ses modèles ici aussi (un autre processus : la portée ne traverse pas).
        with protection_context.scope(item), model_loads.window(count_load):
            result = ctx.learnable(glue(item, ctx))
    except LaunchSuperseded:
        raise JobCancelled() from None
    except ServiceNotReady as wait:
        return {'wait': {'message': str(wait), 'countdown': wait.countdown,
                         'max_attempts': wait.max_attempts, 'gave_up': wait.gave_up,
                         'room_gb': wait.room_gb}}
    finally:
        # La mémoire du calcul est dans CE processus : le squelette, à la fin du process, ne vide que celle
        # du worker (relecture à neuf du 2026-12-28).
        release_cached_vram(sys.exc_info()[1])
        # Ce qu'une glu garde en mémoire d'un process à l'autre (`glue.forget`, le transcriber) s'oublie ici
        # aussi : le worker n'efface que la sienne. Une card relancée avec un autre modèle du service y
        # retrouvait l'ANCIEN, et chaque card y laissait ses segments (relecture à neuf du 2026-12-30).
        forget = getattr(glue, 'forget', None)
        if forget is not None:
            forget(payload['item_id'])
        close_old_connections()
    if isinstance(result, dict) and result.get('fields'):
        try:
            result = {**result, 'fields': _fields_to_json(result['fields'])}
        except (TypeError, ValueError) as exc:
            raise TypeError(f"la glu {payload['glue']} rend un champ qui ne traverse pas en JSON "
                            f"({exc})") from None
    answer = {'result': result, 'step_models': list(ctx.step_models)}
    try:
        json.dumps(answer)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"la glu {payload['glue']} rend une valeur qui ne traverse pas en JSON "
                        f"({exc})") from None
    return answer
