"""The Celery worker supervision stays coherent with the startup scripts (2026-09-24/26).

`scripts/wama_services.sh` is the ONE definition of the runtime environment and of the worker
launches; `start_wama_prod.sh`, `start_wama_dev.sh` and `scripts/worker_watchdog.sh` call it. The
day it was written, a manual restart had copied the environment and forgotten three variables:
these guards keep a second copy from coming back, and keep the supervision's traps closed.
"""
import re
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE = Path(settings.BASE_DIR)
SERVICES = BASE / 'scripts' / 'wama_services.sh'
WATCHDOG = BASE / 'scripts' / 'worker_watchdog.sh'
STARTERS = [BASE / 'start_wama_prod.sh', BASE / 'start_wama_dev.sh']


def _read(path):
    return path.read_text(encoding='utf-8')


class WorkerSupervisionScriptsTest(SimpleTestCase):

    def test_the_start_scripts_launch_workers_only_through_the_shared_definition(self):
        for path in STARTERS:
            src = _read(path)
            self.assertIn('source $PROJECT_DIR/scripts/wama_services.sh', src, path.name)
            self.assertIn('wama_worker_env', src, path.name)
            self.assertIn('start_celery_worker "$w"', src, path.name)
            self.assertNotRegex(src, r'(?m)^\s*celery -A wama (worker|beat)',
                                f'{path.name}: a second copy of a worker launch')
            self.assertIn('scripts/worker_watchdog.sh', src, f'{path.name}: no supervision')

    def test_the_model_services_start_inside_the_worker_environment(self):
        """The uvicorn services load models too: started before `wama_worker_env`, they ran
        without `USE_TF=0` while TensorFlow is installed (2026-11-04, read in /proc on the live
        services) — the parallel CUDA context behind « CUDA error: unknown error » in WSL2."""
        for path in STARTERS:
            src = _read(path)
            env_call = re.search(r'(?m)^wama_worker_env\s*$', src)
            self.assertIsNotNone(env_call, path.name)
            first_service = src.index('start_wama_service')
            self.assertLess(env_call.start(), first_service, path.name)

    def test_the_start_scripts_launch_services_only_through_the_shared_definition(self):
        """A service started by hand in a script is a second copy of its port and its options."""
        for path in STARTERS:
            self.assertNotRegex(_read(path), r'(?m)^\s*(nohup\s+)?python -m uvicorn',
                                f'{path.name}: a second copy of a service launch')

    def test_the_supervision_is_stopped_before_the_workers_are_killed(self):
        """Left alive, it would relaunch the workers the restart is stopping."""
        for path in STARTERS:
            src = _read(path)
            stop_watchdog = src.index('pkill -f "scripts/[w]orker_watchdog.sh"')
            self.assertLess(stop_watchdog, src.index('pkill -f "celery"'), path.name)

    def test_death_is_read_on_the_process_never_on_a_ping(self):
        """The solo gpu worker does not answer `inspect ping` while it works: a ping would take a
        busy worker for a dead one (the inverted signal of 2026-07-25)."""
        src = _read(WATCHDOG)
        self.assertIn('supervise_one', src)
        self.assertIn('celery_worker_alive', _read(SERVICES))
        for path in (WATCHDOG, SERVICES):
            self.assertNotRegex(_read(path), r'(?m)^[^#]*inspect\s+ping', path.name)
        self.assertIn('source "$PROJECT_DIR/scripts/wama_services.sh"', src)

    def test_every_outcome_the_supervision_reports_is_known_to_the_command(self):
        from wama.common.management.commands.worker_died import OUTCOMES
        src = _read(WATCHDOG) + _read(SERVICES)
        passed = set(re.findall(r'\breport "\$w" "?(\w+)"?', src))
        passed |= set(re.findall(r'\boutcome=(\w+)', src))
        self.assertTrue(passed)
        self.assertLessEqual(passed, set(OUTCOMES), passed - set(OUTCOMES))

    def test_the_higgs_export_lives_in_the_shared_model_environment(self):
        """Exported by the prod start script alone until 2026-12-19: the dev start launched the
        voice service without it. It now lives in `wama_worker_env`, which both starters call —
        and `patches/apply_patches.py` (patch 4) checks it THERE."""
        env = re.search(r'(?ms)^wama_worker_env\(\) \{.*?^\}', _read(SERVICES)).group(0)
        self.assertIn('export HIGGS_DISABLE_CUDA_GRAPHS=1', env)
        self.assertIn('scripts" / "wama_services.sh"', _read(BASE / 'patches' / 'apply_patches.py'))
        for path in STARTERS:
            self.assertNotIn('export HIGGS_DISABLE_CUDA_GRAPHS', _read(path), f'{path.name}: a second copy')

    def test_both_starters_stop_and_await_the_services_the_same_way(self):
        """Audit of 2026-12-19: prod stopped the voice with its own TERM/3 s/KILL and the others with a
        bare `pkill`, dev with a bare `pkill`; prod waited for « ok », dev for any answer (« loading »
        included) and preloaded the .pt Kokoro (87.9 s) since only prod exported `kokoro-onnx`."""
        for path in STARTERS:
            src = _read(path)
            self.assertIn('do stop_wama_service "$s" || true; done', src, path.name)
            self.assertNotRegex(src, r'(?m)^[^#]*pkill[^\n]*wama_service_pattern', path.name)
            self.assertIn('wama_wait_service_ready tts_service', src, path.name)
            self.assertNotRegex(src, r'(?m)^[^#]*:8001/health', f'{path.name}: a second readiness loop')
            self.assertEqual(set(re.findall(r'(?m)^\s*export TTS_PRELOAD=(\S+)', src)) - {'none'}, set(),
                             f'{path.name}: the preload is the service default, scripts only say none')
        self.assertIn('os.environ.get("TTS_PRELOAD", "kokoro-onnx")',
                      _read(BASE / 'wama' / 'common' / 'tts' / 'service.py'))


class WorkerSupervisionShellTest(SimpleTestCase):
    """Executed by bash — skipped where bash is absent (Windows venv)."""

    def setUp(self):
        self.bash = shutil.which('bash')
        if not self.bash or not Path('/proc/version').exists():
            self.skipTest('bash (Linux) required')

    def _bash(self, script):
        return subprocess.run([self.bash, '-c', script], capture_output=True, text=True,
                              cwd=str(BASE), timeout=30)

    def test_the_three_scripts_parse(self):
        for path in [SERVICES, WATCHDOG] + STARTERS:
            r = self._bash(f'bash -n "{path}"')
            self.assertEqual(0, r.returncode, f'{path.name}: {r.stderr}')

    def test_every_pattern_is_bracketed_and_an_unknown_worker_is_never_alive(self):
        """A bracketed pattern never matches its own command line; an EMPTY pattern would make
        `pgrep` match every process — an unknown worker would read as alive."""
        r = self._bash(f'PROJECT_DIR="{BASE}" LOG_DIR=/tmp; source "{SERVICES}"; '
                       'for w in $WAMA_CELERY_WORKERS; do celery_worker_pattern $w; done; '
                       'celery_worker_alive bogus && echo BOGUS_ALIVE || echo BOGUS_DEAD')
        lines = r.stdout.split()
        self.assertIn('BOGUS_DEAD', lines)
        patterns = [l for l in r.stdout.splitlines() if l and not l.startswith('BOGUS')]
        workers = self._bash(f'PROJECT_DIR="{BASE}" LOG_DIR=/tmp; source "{SERVICES}"; '
                             'echo $WAMA_CELERY_WORKERS').stdout.split()
        self.assertEqual(len(workers), len(patterns), r.stdout)     # one pattern per worker
        for pattern in patterns:
            self.assertRegex(pattern, r'\[\w\]', pattern)

    def test_the_shared_readiness_wait_waits_for_ok_not_for_any_answer(self):
        """`wama_wait_service_ready` returns on « ok » only — « loading » keeps it waiting — and gives
        up after its bound, saying so (2026-12-19, the dev loop stopped at the first answer)."""
        # `curl` runs in a pipe (a subshell): the fake counts its calls in a file, not a variable.
        r = self._bash(f'PROJECT_DIR="{BASE}" LOG_DIR=/tmp; source "{SERVICES}"; sleep() {{ :; }}; '
                       'F=/tmp/wama_wait_calls.$$; : > $F; '
                       'curl() { echo "$*" >> $F; [ $(wc -l < $F) -lt 3 ] '
                       '&& echo \'{"status": "loading"}\' || echo \'{"status": "ok"}\'; }; '
                       'wama_wait_service_ready tts_service 600 && echo READY_AFTER=$(wc -l < $F); '
                       'echo ASKED=$(grep -c "127.0.0.1:8001/health" $F); rm -f $F; '
                       'curl() { echo \'{"status": "loading"}\'; }; '
                       'wama_wait_service_ready tts_service 4 || echo GAVE_UP')
        self.assertIn('READY_AFTER=3', r.stdout, r.stdout + r.stderr)
        self.assertIn('ASKED=3', r.stdout, 'it asks the port of the service spec')
        self.assertIn('GAVE_UP', r.stdout)
        self.assertIn('AVERTISSEMENT', r.stdout)

    def test_the_default_worker_pool_is_declared_not_duplicated(self):
        r = self._bash(f'PROJECT_DIR="{BASE}" LOG_DIR=/tmp; source "{SERVICES}"; '
                       'celery() { echo "$*"; }; start_celery_worker default; '
                       'WAMA_DEFAULT_WORKER_POOL=solo start_celery_worker default')
        prod, dev = r.stdout.strip().splitlines()
        self.assertIn('--pool=prefork', prod)
        self.assertIn('--autoscale=4,1', prod)
        self.assertIn('--pool=solo', dev)

    def test_every_routed_queue_has_its_worker(self):
        """A task routed to a queue no worker consumes waits forever, in silence. The nightly
        campaign got its own queue on 2026-10-13: the route and the worker come together."""
        from django.conf import settings
        r = self._bash(f'PROJECT_DIR="{BASE}" LOG_DIR=/tmp; source "{SERVICES}"; '
                       'celery() { echo "$*"; }; '
                       'for w in $WAMA_CELERY_WORKERS; do start_celery_worker $w; done')
        consumed = {q for qs in re.findall(r'--queues=(\S+)', r.stdout) for q in qs.split(',')}
        routed = {route['queue'] for route in settings.CELERY_TASK_ROUTES.values()}
        routed |= {entry['options']['queue'] for entry in settings.CELERY_BEAT_SCHEDULE.values()
                   if (entry.get('options') or {}).get('queue')}
        self.assertEqual(set(), routed - consumed, 'queue(s) without a worker')
        self.assertIn('nightly', consumed)
