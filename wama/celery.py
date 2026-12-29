"""
https://docs.celeryproject.org/en/stable/django/first-steps-with-django.html
https://www.section.io/engineering-education/django-celery-tasks/
https://buildwithdjango.com/blog/post/celery-progress-bars/
https://github.com/czue/celery-progress
"""

# import eventlet
# eventlet.monkey_patch()

import logging
import os
from celery import Celery

# set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')

app = Celery('wama')
app.config_from_object('django.conf:settings', namespace='CELERY')
# Pool and concurrency are configured per-worker via CLI flags in start scripts
# (gpu worker = solo/1, default worker = prefork/autoscale)

# Auto-discover tasks across ALL installed apps — no manual list to maintain.
# A new app's Celery tasks are picked up automatically as long as they live in
# one of the modules named here (the conventions used in WAMA).
#   tasks.py   : anonymizer, composer, converter, enhancer, imager,
#                model_manager, reader, cam_analyzer, face_analyzer, …
#   workers.py : avatarizer, describer, synthesizer, transcriber, …
#   gpu_tasks.py : studio — ses fonctions GPU, routées sur la file `gpu` par le NOM du module. Absent d'ici du
#                13/09 au 27/12/2026 : le worker refusait « Image → objet 3D » (« unregistered task »).
# Une tâche écrite dans un autre module n'existe pour aucun worker : `tests_runtime_side.TaskRegistryTest`.
TASK_MODULES = ('tasks', 'workers', 'gpu_tasks')
for _module in TASK_MODULES:
    app.autodiscover_tasks(related_name=_module)


# ---------------------------------------------------------------------------
# Garde ressources — posée UNE FOIS PAR PROCESS WORKER, pas par tâche
# ---------------------------------------------------------------------------
# `worker_process_init` est émis dans CHAQUE process d'exécution : le process
# unique du pool `solo` (worker gpu) comme chacun des enfants `prefork` (worker
# default, autoscale 1-4). C'est le seul point qui couvre tous les backends,
# y compris ceux qui font `.to('cuda')` sans passer par le model_manager
# (transcriber/vibevoice, reader/olmocr, describer, avatarizer, imager ltx…).
#
# Sans ça, le plafond de l'allocateur CUDA ne protégeait que la voie diffusers
# de l'imager — et un débordement VRAM depuis une autre app pouvait encore faire
# paniquer le noyau WSL2 (4 kernel panics le 29/07/2026).
from celery.signals import worker_process_init  # noqa: E402


@worker_process_init.connect
def _wama_configure_worker_resources(**_kwargs):
    try:
        from wama.common.services.resource_governor import configure_cuda_process
        configure_cuda_process()
    except Exception:  # jamais bloquant pour le démarrage d'un worker
        pass
    # Battement des réservations (2026-09-14) : un modèle résident d'un worker voyait sa
    # ligne de registre expirer au bout du TTL (1 h) — seul le service TTS la rafraîchissait.
    # Il redevenait invisible du gouverneur tout en occupant la VRAM. Même brique que le TTS.
    try:
        from wama.common.backends.base import start_reservation_heartbeat
        start_reservation_heartbeat()
    except Exception:
        pass
    # Le worker se DÉCLARE tenant (B1, 2026-09-20) : il sert les demandes de libération des
    # autres process — le déchargement ne restait jusque-là possible qu'à l'intérieur du process
    # qui le demandait. Le tenant par défaut du contrat : décharge ses backends résidents, ne
    # recharge rien (ils reviennent au prochain usage), n'est jamais « occupé » de lui-même —
    # sa tâche en cours est déclarée par le squelette, c'est elle qui compte.
    try:
        from wama.common.services.resource_governor import (
            contract_tenant, start_release_listener, tenant_id)
        start_release_listener(contract_tenant(f"celery:{tenant_id()}"))
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Un worker qui DÉMARRE solde les tâches de son prédécesseur mort (2026-09-24)
# ---------------------------------------------------------------------------
# Un worker tué en pleine tâche laissait ses éléments RUNNING à vie : la réconciliation
# commune ne tournait qu'au CHARGEMENT d'une page d'app, et seulement si le worker répondait à
# `inspect()`. Le worker relancé — par la surveillance, le script de démarrage ou à la main —
# détient la preuve positive : son nom, et les processus de SA machine. `worker_ready` est émis
# une fois, dans le processus principal. Les cards le voient à leur prochain rafraîchissement.
from celery.signals import worker_ready  # noqa: E402


@worker_ready.connect
def _wama_settle_dead_predecessor(sender=None, **_kwargs):
    try:
        from wama.common.utils.process_control import reconcile_dead_worker_tasks
        hostname = getattr(sender, 'hostname', '') or ''
        done = reconcile_dead_worker_tasks(hostname)
    except Exception:
        return                          # jamais bloquant pour le démarrage d'un worker
    if not done:
        return
    try:
        from wama.common.utils.notifications import notify_admins
        items = ', '.join(f"{label} #{pk}" for label, _model, pk in done[:20])
        more = f" (+{len(done) - 20})" if len(done) > 20 else ''
        notify_admins(
            'worker_tasks_interrupted',
            f"{len(done)} traitement(s) interrompu(s) par l'arrêt du worker {hostname}",
            f"Le worker {hostname} s'était arrêté pendant ces traitements : {items}{more}.\n"
            "Ils sont passés en échec relançable ; les relancer depuis leur card.")
    except Exception:
        pass


# Une mise à jour d'environnement tuée avec son worker (2026-12-29) : le premier worker qui redémarre la
# fait défaire, hors de son démarrage. Seul le worker de `default`, où tournent les installations, le
# demande : une fois par démarrage, pas une par worker.
@worker_ready.connect
def _wama_recover_interrupted_updates(sender=None, **_kwargs):
    try:
        from wama.common.utils.service_supervision import interrupted_updates
        if 'default' in sender.app.amqp.queues.consume_from and interrupted_updates():
            from wama.model_manager.tasks import recover_updates_task
            recover_updates_task.delay()
    except Exception:
        pass                            # jamais bloquant pour le démarrage d'un worker


# Le même instant DATE les messages de la table `unacked` (2026-10-13) : un message délivré AVANT
# le démarrage du worker de sa file l'a été à un prédécesseur mort — un orphelin, qui attend
# l'échéance de visibilité et n'occupe rien. Sans cette date, la file globale le comptait comme la
# tâche en cours (`global_queue._classify_held`). `sender` est le Consumer : ses files sont celles
# de `-Q` (mesuré sur un worker jetable, celery 5.5.3).
@worker_ready.connect
def _wama_note_consumer_ready(sender=None, **_kwargs):
    try:
        from wama.common.services.global_queue import note_consumer_ready
        note_consumer_ready(sorted(sender.app.amqp.queues.consume_from))
    except Exception:
        pass                            # jamais bloquant pour le démarrage d'un worker


# ---------------------------------------------------------------------------
# Un envoi depuis WINDOWS ne part nulle part — et le dit (2026-09-29)
# ---------------------------------------------------------------------------
# Règle de Fabien : tout passe côté WSL, rien côté Windows (`common/services/runtime_side.py`).
# Hors de WSL, `settings` pose le broker en mémoire : la tâche ne quitte pas le processus. Le
# 02/09, une installation lancée d'un shell Windows « avait réussi » sans jamais s'exécuter, sans
# un mot (INFRA §Deux Redis) : on l'écrit donc au journal, avec le geste qui marche. Les tests,
# eux, restent silencieux — ne rien envoyer y est le comportement attendu.
from celery.signals import before_task_publish  # noqa: E402


@before_task_publish.connect
def _wama_warn_undispatched(sender=None, **_kwargs):
    try:
        from django.conf import settings
        if getattr(settings, 'WAMA_TASKS_DISPATCHED', True) or settings.WAMA_RUNNING_TESTS:
            return
        logging.getLogger('wama.celery').warning(
            "Tâche %s NON envoyée : ce processus tourne côté Windows, où WAMA ne met rien en file "
            "(les workers vivent dans WSL). La relancer depuis WSL.", sender)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Le planning dit qu'il LANCE, pas seulement qu'il vit (2026-12-28)
# ---------------------------------------------------------------------------
# `beat_init` n'est émis que dans le processus de `beat` : lui seul pose ce signe, à chaque envoi.
from celery.signals import after_task_publish, beat_init  # noqa: E402


@beat_init.connect
def _wama_beat_says_it_sends(sender=None, **_kwargs):
    from wama.common.utils.service_supervision import note_beat_sent

    def sent(**_kw):
        note_beat_sent()
    sent()
    # APRÈS la publication : avant, un broker tombé laisserait croire que la tâche est partie.
    after_task_publish.connect(sent, weak=False, dispatch_uid='wama_beat_sent')


# ---------------------------------------------------------------------------
# La fin d'une étape de la nuit lance la suivante (2026-12-28)
# ---------------------------------------------------------------------------
# sauvegardes → purge → tests : `services/beat_chain.py`. Une tâche que le planning n'a pas lancée ne
# porte pas de nom d'étape : ces deux lectures ne lui coûtent rien, et n'enchaînent rien.
from celery.signals import task_postrun, task_prerun  # noqa: E402


@task_prerun.connect
def _wama_step_started(task=None, **_kwargs):
    # Ce que CETTE tâche lira de protégé borne ses modèles ; celle d'avant ne déteint pas.
    from wama.common.services import protection_context
    protection_context.open_task(eager=bool(getattr(task.request, 'is_eager', False)))
    try:
        from wama.common.services.beat_chain import step_started
        step_started(task.request)
    except Exception:                   # jamais bloquant pour la tâche ; le filet relance la suite
        logging.getLogger('wama.celery').exception("début d'étape non noté")


@task_postrun.connect
def _wama_step_ended(task=None, state=None, retval=None, **_kwargs):
    from wama.common.services import protection_context
    protection_context.close_task()
    try:
        from wama.common.services.beat_chain import step_ended
        step_ended(task.request, state, retval)
    except Exception:
        logging.getLogger('wama.celery').exception("fin d'étape non relayée")


@app.task(bind=True)
def debug_task(self):
    print(f'Request: {self.request!r}')
