"""
Model Manager App Configuration

Starts the file watcher for automatic model synchronization
when Django server starts.
"""

import os
import sys
import logging
from django.apps import AppConfig

logger = logging.getLogger(__name__)


class ModelManagerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.model_manager'
    verbose_name = 'Model Manager'

    # Commandes pendant lesquelles on NE déclenche aucune synchro/watcher.
    _SKIP_CMDS = [
        'migrate', 'makemigrations', 'collectstatic',
        'sync_models', 'verify_models', 'shell', 'dbshell', 'test', 'createsuperuser',
        'rotate_logs',  # pure manipulation de fichiers : aucune synchro à déclencher
    ]

    def ready(self):
        """
        Called when Django starts.
        - Déclenche une réconciliation du catalogue au démarrage (web + worker, prod
          incluse), dédupliquée entre process → catalogue frais après chaque redémarrage.
        - Démarre le file watcher en dev (runserver) uniquement.
        La réconciliation périodique est planifiée via Celery Beat (CELERY_BEAT_SCHEDULE).
        """
        # La gestion des modèles se DÉCLARE : son monde et sa page (route §10.6 point 6.1).
        # `nav_hide` : présente au catalogue `/apps/`, pas au menu Applications — elle a son
        # entrée dans la section Administration. Depuis le 2026-10-13 c'est une page des
        # REGISTRES (le registre des modèles) : elle se lit sous leur droit, `gate='registries'`,
        # et ses gestes restent aux développeurs (`views.is_admin_or_dev`).
        from wama.common.app_registry import register_surface
        register_surface('model_manager', world='transverse', label='Gestion des modèles',
                         url_name='model_manager:index', icon='fa-microchip',
                         nav_hide=True, order=30, gate='registries')
        # Ce qui attend une décision chez elle (manifestes et backends proposés) — poussé au
        # registre de la supervision (2026-12-02).
        from .supervision import register_kinds
        register_kinds()
        # Ses pages du menu du compte (2026-10-14) — la gestion des modèles y RENVOIE à sa
        # surface, sans redire sa route. `access='account'` : les trois vues sont `login_required`
        # (la politique `registries` et la fermeture au visiteur se lisent du chemin).
        from wama.common.app_registry import register_account_page
        from wama.common.utils.volet import CATALOG_BRICKS
        register_account_page('functions', section='workshop', label='Fonctions',
                              icon='fa-project-diagram', tone='info', access='account',
                              url_name='model_manager:functions_catalog', order=10,
                              centre=CATALOG_BRICKS)
        register_account_page('libraries', section='wama', label='Librairies', icon='fa-book',
                              tone='warning', access='account',
                              url_name='model_manager:libraries_catalog', order=30,
                              centre=CATALOG_BRICKS, panel=('proposals',), brick_access={'proposals': 'developer'})
        register_account_page('models', section='wama', label='Models', icon='fa-microchip',
                              tone='info', access='account', surface='model_manager', order=50,
                              centre=CATALOG_BRICKS, panel=('model_management',),
                              brick_access={'model_management': 'developer'})
        # La scène 3D du registre des modèles (brique commune des constellations, 2026-10-21).
        from .services.model_scene import register_scene
        register_scene()

        # Journal DÉDIÉ pour la synchro du catalogue (brique COMMUNE) : `[ModelSync]`
        # émet une ligne par modèle à chaque réconciliation et représentait 71 % de
        # celery-default.log (138 328 lignes sur 194 328), noyant les traces de tâches
        # réelles. `propagate=False` : ces lignes ne remontent plus au logger racine.
        # La remise à zéro se fait par `manage.py rotate_logs` au démarrage, PAS ici
        # (ready() tourne dans chacun des ~7 process).
        self._attach_sync_log()

        # Couche « Installations » du calendrier : le calendrier ne connaît pas ses producteurs,
        # le model_manager inscrit la sienne (`calendar.register_instance_layer`, 2026-09-30).
        from wama.common.services.calendar import register_instance_layer
        from .services import install_history
        register_instance_layer(install_history.CALENDAR_LAYER,
                                label=install_history.CALENDAR_LAYER_LABEL, app='model_manager',
                                events=install_history.calendar_events)
        # Ses tâches sans card dans la file GPU : leur titre et leur durée (2026-12-28).
        from wama.common.services.global_queue import register_system_task
        register_system_task('model_manager.replay_bench',
                             'wama.model_manager.services.model_evaluation.bench_queue_entry')
        register_system_task('model_manager.assess_proposed', title='Évaluation de modèles')
        # Une INSTALLATION est un élément suivi (2026-11-06) : sa ligne dans l'échange de
        # l'assistant et sa fin racontée au fil (`job_families` ne connaît pas ses producteurs).
        from wama.common.services.job_families import JobFamily, register
        register(JobFamily(key=install_history.FAMILY,
                           model='wama.model_manager.models.InstallEvent',
                           row='wama.model_manager.services.install_history.job_row',
                           status_tool='list_installations', status_arg='install_id',
                           tools=('install_model',),
                           running='wama.model_manager.services.install_history.running_rows'))
        # Une route de modèle MENÉE en est un autre (2026-12-04) : une ligne par famille, sans quoi
        # sa fin, notifiée sous la famille des installations, n'était jamais racontée au fil.
        from .services import route_run
        register(JobFamily(key=route_run.FAMILY,
                           model='wama.model_manager.models.ModelRouteRun',
                           row='wama.model_manager.services.route_run.job_row',
                           status_tool='plan_model_integration', status_arg='route_id',
                           tools=('follow_model_route',),
                           running='wama.model_manager.services.route_run.running_rows'))

        if any(cmd in sys.argv for cmd in self._SKIP_CMDS):
            return
        # Hors du côté autorisé (Windows, tests), aucune tâche ne part : ne rien dispatcher du tout
        # plutôt que d'écrire à chaque démarrage une synchro qui n'atteindra aucun worker (706 dans
        # le Redis Windows vidé le 28/09). `runtime_side` est LA règle, lue ici sans la recopier.
        from django.conf import settings
        if not getattr(settings, 'WAMA_TASKS_DISPATCHED', True):
            return

        # Sync au démarrage — prod-compatible (NE dépend PAS de RUN_MAIN, contrairement
        # au watcher), non bloquant (dispatch Celery), dédupliqué via un verrou cache.
        self._dispatch_startup_sync()

        # Le watcher ne tourne qu'en runserver (RUN_MAIN) : en prod multi-worker il
        # serait dupliqué et inutile → on s'appuie sur sync-démarrage + Beat.
        if os.environ.get('RUN_MAIN') == 'true':
            self._start_file_watcher()

    # Loggers de MAINTENANCE du catalogue : ils émettent une ligne par modèle à
    # chaque réconciliation (~97 modèles), ce qui noie les traces de tâches
    # réelles dans le journal du worker. Leur DÉTAIL part dans un journal dédié.
    #
    # Ce qui RESTE volontairement dans celery-default.log : la trace de niveau
    # tâche, qui vient d'autres loggers — « Task model_manager.sync_models
    # received », « Starting background model sync », le résumé « Model sync
    # complete: +0, ~97, -0 » et « succeeded ». On voit donc toujours que la
    # tâche a tourné et ce qu'elle a changé, sans le détail modèle par modèle.
    _SYNC_LOGGERS = (
        'wama.model_manager.services.model_sync',      # [ModelSync]
        'wama.model_manager.services.model_registry',  # [ModelRegistry]
    )

    def _attach_sync_log(self):
        """Route le détail de maintenance du catalogue vers `logs/model-sync.log`."""
        try:
            from wama.common.utils.log_rotation import attach_dedicated_log

            for name in self._SYNC_LOGGERS:
                attach_dedicated_log(name, 'model-sync.log')
        except Exception as exc:
            logger.debug(f"Journal dédié model-sync non attaché : {exc}")

    def _dispatch_startup_sync(self):
        """Dispatch (une seule fois, tous process confondus) une réconciliation au démarrage.

        ⚠ Un worker gunicorn RECYCLÉ (`max_requests`, ou remplacé après un délai dépassé) n'est
        pas un démarrage (`WAMA_RECYCLED_WORKER`, posé par `gunicorn_conf.post_fork`). Mesuré le
        2026-10-11 : le verrou de 5 min expirait entre deux recyclages, une synchro partait toutes
        les 5 à 10 min (depuis le 09/10 au moins) et chacune durait 7 à 36 min — jusqu'à quatre
        en même temps, et l'une d'elles a remis « téléchargés » deux modèles qu'on venait de
        désinstaller."""
        if os.environ.get('WAMA_RECYCLED_WORKER'):
            return
        try:
            from django.core.cache import cache
            # Verrou court partagé (Redis) : seul le 1er process au démarrage dispatche.
            if not cache.add('model_manager_startup_sync', 1, timeout=300):
                return
            from .tasks import sync_models_task
            sync_models_task.apply_async(kwargs={'clean': False}, countdown=20)
            logger.info("Model catalog reconcile dispatched at startup")
        except Exception as e:
            # Broker down au démarrage, etc. : la réconciliation Beat prendra le relais.
            logger.debug(f"Startup model sync not dispatched: {e}")

    def _start_file_watcher(self):
        """Start the model file watcher."""
        try:
            from .services.file_watcher import get_file_watcher, is_watchdog_available

            if not is_watchdog_available():
                logger.info(
                    "Model file watcher disabled: watchdog not installed. "
                    "Install with: pip install watchdog"
                )
                return

            watcher = get_file_watcher()
            if watcher.start():
                dirs = watcher.get_watched_directories()
                logger.info(
                    f"Model file watcher started, watching {len(dirs)} directories"
                )
            else:
                logger.warning("Failed to start model file watcher")

        except Exception as e:
            logger.error(f"Error starting file watcher: {e}")
