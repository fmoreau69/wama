"""
Qui met une tâche Celery en file — `common/services/runtime_side.py` (2026-09-29).

Règle de Fabien : *« tout doit passer côté WSL, rien côté Windows, sauf les tests à la demande »*.
Mesuré le 28/09 : 1 872 messages jamais consommés dans le Redis que joint Windows, et des tâches
de TEST reçues par les vrais workers depuis WSL (`tests_registries` → `refresh_registry`).
"""
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from wama.common.services.runtime_side import running_tests, tasks_dispatched


class DispatchRuleTest(SimpleTestCase):

    def test_only_a_wsl_process_outside_tests_dispatches(self):
        cases = {
            (('manage.py', 'runserver'), 'posix'): True,        # gunicorn, shell WSL
            (('celery', '-A', 'wama', 'beat'), 'posix'): True,  # beat, workers
            (('manage.py', 'test', 'wama'), 'posix'): False,    # tests depuis WSL (suite nocturne)
            (('manage.py', 'test'), 'nt'): False,               # tests à la demande sous Windows
            (('manage.py', 'check'), 'nt'): False,              # tout processus Windows
        }
        for (argv, os_name), expected in cases.items():
            with self.subTest(argv=argv, os=os_name):
                self.assertEqual(tasks_dispatched(list(argv), os_name), expected)

    def test_this_test_process_never_reaches_the_real_broker(self):
        from wama.celery import app
        self.assertTrue(running_tests())
        self.assertFalse(settings.WAMA_TASKS_DISPATCHED)
        self.assertEqual(settings.CELERY_BROKER_URL, 'memory://')
        self.assertTrue(str(app.conf.broker_url).startswith('memory://'),
                        'l’application Celery elle-même doit parler au broker en mémoire')
        with app.connection_for_write() as conn:
            self.assertEqual(conn.transport.driver_type, 'memory')

    def test_a_dispatch_during_tests_goes_nowhere(self):
        # Le cas mesuré : `launch()` d'un registre Celery met sa tâche en file. Elle doit
        # rester dans le processus — rien n'atteint un Redis.
        from wama.common.registries import CELERY, DERIVED, REGISTRIES, execution_of, launch
        key = next(k for k, r in REGISTRIES.items()
                   if execution_of(r) == CELERY and r.nature != DERIVED)
        with mock.patch('redis.connection.Connection.connect',
                        side_effect=AssertionError('Redis touché pendant un test')):
            result = launch(key)
        self.assertTrue(result.get('ok'), result)
        self.assertTrue(result.get('async'), 'le registre doit bien passer par une mise en file')


class TaskRegistryTest(SimpleTestCase):
    """The task registry is whole before the first test : filled under a test's mock, it stayed cut for
    every later test of the process, depending on their order (`WAMA_VERIFICATION §11.4`)."""

    def _missing_under_a_mocked_result(self, prepare):
        """The tasks a registry lacks when a test's mock is there at its first use ; `prepare(app)` runs
        before the mock. Counted against a whole registry : WHICH tasks are cut depends on the modules read."""
        from celery import Celery

        import wama.model_manager.tasks  # noqa: F401
        whole = Celery('registry-whole', set_as_current=False)
        whole.finalize()
        app = Celery('registry-probe', set_as_current=False)
        prepare(app)
        with mock.patch('celery.result.AsyncResult', return_value=mock.Mock()):
            try:
                app.tasks
            except AttributeError:
                pass
        return set(whole.tasks) - set(app.tasks)

    def _out_of_reach(self, task_modules):
        """The files of the installed apps that hold a Celery task, in a module no worker discovers."""
        import re
        from pathlib import Path

        from django.apps import apps
        found = []
        for config in apps.get_app_configs():
            if config.name.split('.')[0] in ('wama', 'wama_lab', 'wama_data'):
                found += [f'{config.name}.{path.stem}' for path in Path(config.path).glob('*.py')
                          if path.stem not in task_modules
                          and re.search(r'^@(shared_task|app\.task)\b', path.read_text(encoding='utf-8'), re.M)]
        return [name for name in found if name != 'wama.celery']

    def test_every_task_is_written_where_a_worker_discovers_it(self):
        """2026-12-27 : the GPU functions of the Studio were in `gpu_tasks`, that no worker loaded — launched
        for the first time in service, « unregistered task ». What a function of the catalogue launches counts too."""
        from wama.celery import TASK_MODULES
        from wama.common.catalog import function_catalog as fc
        self.assertEqual([], self._out_of_reach(TASK_MODULES))
        self.assertEqual(['wama.studio.gpu_tasks'], self._out_of_reach(('tasks', 'workers')), 'the check sees it')
        fc.load_all()
        jobs = {fc.resolve_impl(s['impl']) for s in fc.catalog_dict().values()
                if s.get('binding') == 'app' and s.get('impl')}
        names = {j.name.rsplit('.', 2)[-2] for j in jobs if hasattr(j, 'apply_async')}
        self.assertTrue(names and names <= set(TASK_MODULES), names)

    def test_a_mocked_result_no_longer_cuts_the_registry(self):
        from wama.common.runners import finalize_task_registry
        self.assertEqual(set(), self._missing_under_a_mocked_result(finalize_task_registry))

    def test_counter_proof_a_registry_filled_under_the_mock_is_cut(self):
        self.assertTrue(self._missing_under_a_mocked_result(lambda app: None))

    def test_the_runner_fills_it_before_the_tests(self):
        from django.test.runner import DiscoverRunner

        from wama.common import runners
        runner = runners.WamaTestRunner(verbosity=0)
        with mock.patch.object(DiscoverRunner, 'setup_test_environment'), \
                mock.patch.object(DiscoverRunner, 'teardown_test_environment'), \
                mock.patch.object(runners, 'finalize_task_registry') as filled:
            runner.setup_test_environment()
            runner.teardown_test_environment()
        filled.assert_called_once_with()


class StartupSyncTest(SimpleTestCase):
    """La synchro du catalogue au démarrage ne part que du côté autorisé."""

    def _ready(self, dispatched):
        from django.apps import apps
        config = apps.get_app_config('model_manager')
        with override_settings(WAMA_TASKS_DISPATCHED=dispatched), \
                mock.patch('sys.argv', ['manage.py', 'runserver']), \
                mock.patch('django.core.cache.cache.add', return_value=True), \
                mock.patch('wama.model_manager.tasks.sync_models_task.apply_async') as dispatch, \
                mock.patch.object(type(config), '_start_file_watcher'):
            config.ready()
        return dispatch

    def test_no_startup_sync_outside_the_allowed_side(self):
        self._ready(dispatched=False).assert_not_called()

    def test_counter_proof_the_allowed_side_still_syncs(self):
        self._ready(dispatched=True).assert_called_once()


class CacheSideTest(SimpleTestCase):
    """Le CACHE suit la même règle : hors du côté autorisé, en mémoire du process (2026-09-29).

    Un `manage.py` Windows hors tests écrivait dans le Redis WINDOWS (db1, clés `user_N_*`), que
    WAMA ne lit pas. Les settings sont relus dans un sous-processus hors tests (`manage.py shell`),
    la DÉCISION de `runtime_side` imposée — forcer `os.name` casserait `pathlib` sous Linux.
    """

    def _backend(self, dispatched):
        import subprocess
        import sys
        code = ("import os, sys; sys.argv = ['manage.py', 'shell']; "
                "import wama.common.services.runtime_side as side; "
                "side.tasks_dispatched = lambda *a, **k: %r; "
                "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings'); "
                "from django.conf import settings; "
                "print(settings.CACHES['default']['BACKEND'])" % dispatched)
        out = subprocess.run([sys.executable, '-c', code], cwd=str(settings.BASE_DIR),
                             capture_output=True, text=True, timeout=120)
        return out.stdout.strip().splitlines()[-1] if out.stdout.strip() else out.stderr[-300:]

    def test_a_process_outside_the_allowed_side_keeps_its_cache_in_memory(self):
        self.assertIn('LocMemCache', self._backend(False))

    def test_counter_proof_the_allowed_side_keeps_the_shared_redis(self):
        self.assertIn('RedisCache', self._backend(True))

    def test_this_test_process_uses_a_private_cache(self):
        self.assertIn('LocMemCache', settings.CACHES['default']['BACKEND'])
