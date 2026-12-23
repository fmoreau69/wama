"""Le contrat LONG d'un service (`common/services/service_jobs.py`) : un travail se soumet, se sonde,
s'arrête par un canal à part — et ce qui arrive au worker (⏹, délai) atteint le service.

Le service est une vraie application FastAPI montée par `JobBoard.mount`, jouée par son client de
test ; seul le transport du worker (`_request`) y est branché."""
import threading
import time
from unittest import mock

from django.test import SimpleTestCase

from wama.common.services import service_jobs
from wama.common.services.service_jobs import (CANCELLED, Job, JobBoard, JobFailed, JobLost,
                                               run_job)

#: Une sonde rapide, et une borne qui transforme toute régression en échec plutôt qu'en attente.
FAST = {'poll_s': 0.01, 'timeout': 5}


class _Stop(Exception):
    """Ce que lève la progression d'une glu quand l'élément a été arrêté (`LaunchSuperseded`)."""


def _wait_for(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


class LongJobContractTest(SimpleTestCase):

    def _service(self, handlers, on_request=None):
        """Un service qui monte le contrat ; le transport du worker passe par son client de test."""
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        board = JobBoard(handlers)
        app = FastAPI()
        board.mount(app)
        client = TestClient(app)

        def transport(service, method, path, **kwargs):
            if on_request is not None:
                on_request(board, method, path)
            return client.request(method, path, **kwargs)
        patcher = mock.patch.object(service_jobs, '_request', side_effect=transport)
        patcher.start()
        self.addCleanup(patcher.stop)
        return board

    def test_a_job_runs_in_the_service_and_its_progress_and_result_reach_the_worker(self):
        released = threading.Event()

        def generate(payload, job):
            job.progress(50, 'à mi-chemin')
            released.wait(5)
            return {'image': payload['out']}
        self._service({'generate': generate})
        seen = []

        def heartbeat(pct, message):
            seen.append((pct, message))
            if pct == 50:
                released.set()
        result = run_job('flux_service', 'generate', {'out': '/media/x.png'}, heartbeat=heartbeat,
                         **FAST)
        self.assertEqual({'image': '/media/x.png'}, result)
        self.assertIn((50, 'à mi-chemin'), seen)

    def test_a_model_loaded_in_the_service_reaches_the_worker(self):
        """2026-12-22 : a load in the service does not count in the max duration of the step
        either — each one reaches the worker once (`loaded`), as the difference of the total;
        the one made just before the job finishes too (2026-12-23 : the DONE branch returned
        before reading it)."""
        from wama.common.utils import model_loads
        steps = {10: threading.Event(), 20: threading.Event()}
        clock = [1000.0]

        def load(seconds):
            with model_loads.loading(counted=True):
                clock[0] += seconds

        def generate(payload, job):
            def count(seconds):
                job.load_s += seconds
            with model_loads.window(count):
                load(3.0)
                job.progress(10)
                steps[10].wait(5)
                load(2.0)
                load(0.2)                 # sous le plancher : pas un chargement
                job.progress(20)
                steps[20].wait(5)
                load(1.5)                 # juste avant la fin
            return 'fini'
        self._service({'generate': generate})
        loads = []

        def heartbeat(pct, message):
            if pct in steps:
                steps[pct].set()
        with mock.patch.object(model_loads, '_now', lambda: clock[0]):
            self.assertEqual('fini', run_job('flux_service', 'generate', {}, heartbeat=heartbeat,
                                             loaded=loads.append, **FAST))
        self.assertEqual([3.0, 2.0, 1.5], loads)

    def test_the_probes_of_a_job_do_not_relay_its_load_a_second_time(self):
        """A probe open while the job loads would carry that load in its header: the job relays
        it already (`Job.load_s`), so the requests of the contract do not (2026-12-23)."""
        from wama.common.services import service_calls
        with mock.patch.object(service_calls, 'call_service') as call:
            service_jobs._request('flux_service', 'GET', '/jobs/1')
            service_jobs._request('flux_service', 'POST', '/jobs', json={})
        self.assertEqual([False, False], [c.kwargs['relay_loads'] for c in call.call_args_list])

    def test_a_stop_on_the_worker_side_stops_the_running_job(self):
        def generate(payload, job):
            for _ in range(500):
                job.progress(10)
                time.sleep(0.01)
            return 'fini'
        board = self._service({'generate': generate})

        def heartbeat(pct, message):
            if pct == 10:
                raise _Stop()
        with self.assertRaises(_Stop):
            run_job('flux_service', 'generate', {}, heartbeat=heartbeat, **FAST)
        job = next(iter(board._jobs.values()))
        # Already stopped when the worker gets its hand back: the card (its gpu token) is only
        # given back once the work over there has actually ceased.
        self.assertEqual(CANCELLED, job.status)

    def test_a_slow_answer_of_a_busy_service_is_no_news(self):
        """A probe that times out does not fail the card: the service is busy, the job goes on."""
        from wama.common.services.service_calls import ServiceTimeout
        released = threading.Event()

        def generate(payload, job):
            released.wait(5)
            return 'fini'
        self._service({'generate': generate})
        real = service_jobs._request
        probes = []

        def slow_once(service, method, path, **kwargs):
            if method == 'GET':
                probes.append(path)
                if len(probes) == 1:
                    raise ServiceTimeout(service, 'lent')
                released.set()
            return real(service, method, path, **kwargs)
        with mock.patch.object(service_jobs, '_request', side_effect=slow_once):
            self.assertEqual('fini', run_job('flux_service', 'generate', {}, **FAST))

    def test_a_stop_is_seen_even_while_the_service_answers_slowly(self):
        """A busy service that answers every probe late must not hide ⏹ from the worker."""
        from wama.common.services.service_calls import ServiceTimeout

        def generate(payload, job):
            for _ in range(500):
                job.progress(10)
                time.sleep(0.01)
        board = self._service({'generate': generate})
        real = service_jobs._request
        probes = []

        def always_slow(service, method, path, **kwargs):
            if method == 'GET' and not board._jobs[path.rsplit('/', 1)[1]].cancelled:
                probes.append(path)
                if len(probes) < 300:
                    raise ServiceTimeout(service, 'lent')
            return real(service, method, path, **kwargs)

        def heartbeat(pct, message):
            raise _Stop()
        with mock.patch.object(service_jobs, '_request', side_effect=always_slow):
            with self.assertRaises(_Stop):
                run_job('flux_service', 'generate', {}, heartbeat=heartbeat, **FAST)
        self.assertLessEqual(len(probes), 2)

    def test_a_job_that_does_not_stop_is_handed_over_then_awaited(self):
        """Past the stop wait, the job goes to `stuck` (an environment service is restarted) and the
        worker waits again for it to cease — the card is never given back under a running job."""
        released = threading.Event()
        self.addCleanup(released.set)

        def generate(payload, job):
            released.wait(5)          # a long backend call: no progress, so ⏹ is not seen
        board = self._service({'generate': generate})
        handed = []

        def stuck(service, job_id):
            handed.append((service, job_id))
            released.set()            # what the restart does: the work stops
        with mock.patch.object(service_jobs, 'STOP_WAIT_S', 0.1):
            with self.assertRaises(TimeoutError):
                run_job('flux_service', 'generate', {}, poll_s=0.01, timeout=0.05, stuck=stuck)
        job = next(iter(board._jobs.values()))
        self.assertEqual([('flux_service', job.id)], handed)
        self.assertEqual(CANCELLED, job.status)

    def test_a_deadline_on_the_worker_side_stops_the_job_too(self):
        def generate(payload, job):
            for _ in range(500):
                job.progress(5)
                time.sleep(0.01)
        board = self._service({'generate': generate})
        with self.assertRaises(TimeoutError):
            run_job('flux_service', 'generate', {}, poll_s=0.01, timeout=0.1)
        job = next(iter(board._jobs.values()))
        self.assertTrue(_wait_for(lambda: job.status == CANCELLED), job.status)

    def test_a_failure_in_the_service_is_said_to_the_worker(self):
        def generate(payload, job):
            raise ValueError('page illisible')
        self._service({'generate': generate})
        with self.assertRaisesRegex(JobFailed, 'page illisible'):
            run_job('flux_service', 'generate', {}, **FAST)

    def test_a_kind_the_service_does_not_know_fails_at_once(self):
        self._service({'generate': lambda payload, job: None})
        with self.assertRaisesRegex(JobFailed, '404'):
            run_job('flux_service', 'upscale', {}, **FAST)

    def test_a_job_the_service_forgot_is_lost(self):
        released = threading.Event()
        self.addCleanup(released.set)

        def generate(payload, job):
            released.wait(5)

        def forget_on_probe(board, method, path):
            if method == 'GET':
                board._jobs.clear()
        self._service({'generate': generate}, on_request=forget_on_probe)
        with self.assertRaises(JobLost):
            run_job('flux_service', 'generate', {}, **FAST)

    def test_a_service_that_is_off_is_asked_for_and_the_task_waits(self):
        """Through the real transport (the common call of the services, `service_calls`): the
        submission asks for the service, once."""
        import requests

        from wama.common.services.service_calls import simulated_services
        from wama.common.utils.task_skeleton import ServiceNotReady
        with simulated_services(), \
                mock.patch('wama.common.external_sources.base_url', return_value='http://x'), \
                mock.patch('wama.common.external_sources.proxies_for', return_value={}), \
                mock.patch('requests.post', side_effect=requests.ConnectionError()), \
                mock.patch('wama.common.utils.service_supervision.ask_for_service') as asked:
            with self.assertRaises(ServiceNotReady):
                run_job('flux_service', 'generate', {}, **FAST)
        asked.assert_called_once_with('flux_service')
        # A test process reaches no service, and asks for none.
        with mock.patch('requests.post') as post, \
                mock.patch('wama.common.utils.service_supervision.ask_for_service') as asked:
            with self.assertRaises(ServiceNotReady):
                run_job('flux_service', 'generate', {}, **FAST)
        post.assert_not_called()
        asked.assert_not_called()

    def test_a_queued_job_stopped_before_its_turn_never_starts(self):
        started = []
        board = JobBoard({'generate': lambda payload, job: started.append(job.id)})
        job = Job('generate', {})
        board._jobs[job.id] = job
        board.cancel(job.id)
        board.run_one(job)
        self.assertEqual([], started)
        self.assertEqual(CANCELLED, job.status)

    def test_jobs_of_a_service_run_one_at_a_time_in_order(self):
        running, order, overlap = [], [], []

        def generate(payload, job):
            if running:
                overlap.append(payload['n'])
            running.append(payload['n'])
            time.sleep(0.02)
            order.append(payload['n'])
            running.remove(payload['n'])
        board = JobBoard({'generate': generate})
        jobs = [board.submit('generate', {'n': n}) for n in range(4)]
        self.assertTrue(_wait_for(lambda: all(job.status == 'done' for job in jobs)))
        self.assertEqual([0, 1, 2, 3], order)
        self.assertEqual([], overlap)
