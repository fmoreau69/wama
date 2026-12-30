"""
Verrous de l'installation de librairies — jonction manifeste→pip (2026-08-31).

Ce que ces tests attestent : les VERROUS (ROADMAP §16.7) refusent avant de toucher pip
(pin exact, PyPI par nom, kill switch, allowlist humaine) et le plan (dry-run) n'a aucun
effet. Aucun test n'installe quoi que ce soit — le chemin `--apply` réel se valide à la
main sur une librairie choisie (geste humain par définition).
"""
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

from django.test import SimpleTestCase, TestCase

from wama.common.models import Library
from wama.model_manager.services.model_installer import (
    PIP_KILL_SWITCH_ENV,
    install_library,
    pip_install_packages,
    pip_spec_error,
)


class VerrousPipTest(TestCase):
    def test_un_spec_pinne_passe_les_verrous(self):
        self.assertIsNone(pip_spec_error('kokoro-onnx==0.4.9'))
        self.assertIsNone(pip_spec_error('chatterbox-tts[cuda]==0.1.2'))
        self.assertIsNone(pip_spec_error('faster-whisper==1.2.1'))

    def test_un_spec_non_pinne_est_refuse(self):
        for s in ('kokoro-onnx', 'kokoro-onnx>=0.4', 'kokoro-onnx~=0.4', 'pkg==*'):
            self.assertIsNotNone(pip_spec_error(s), s)

    def test_une_source_non_pypi_est_refusee(self):
        for s in ('git+https://github.com/x/y', 'file:///tmp/x', './paquet-local',
                  'pkg==1.0 --index-url https://ailleurs', '-e .', 'pkg==1.0; extra == "x"',
                  'https://evil/pkg.whl', 'pkg @ file:///tmp/pkg'):
            self.assertIsNotNone(pip_spec_error(s), s)

    def test_le_kill_switch_bloque_avant_pip(self):
        os.environ[PIP_KILL_SWITCH_ENV] = '1'
        try:
            res = pip_install_packages(['nimporte==1.0'])
        finally:
            os.environ.pop(PIP_KILL_SWITCH_ENV, None)
        self.assertFalse(res['ok'])
        self.assertIn(PIP_KILL_SWITCH_ENV, res['error'])

    def test_un_spec_invalide_est_refuse_avant_pip(self):
        res = pip_install_packages(['git+https://github.com/x/y'])
        self.assertFalse(res['ok'])
        self.assertIn('refusé', res['error'])


class LibraryOriginTest(TestCase):
    """2026-12-08 (Fabien, way (a): « mettre en place a pour le reste »): a library that does not come
    from PyPI by its name DECLARES a pinned origin (`install.origin`) — a GitHub repository at a
    commit, a wheel of a GitHub release at its fingerprint, an index served by a declared source —
    in the vocabulary of a model's declared files. The address is derived, never written; what is
    installed must be the declared origin, and the right version from another origin is reinstalled
    alone. No pip is executed here."""

    COMMIT = 'f4f32d4cd480dfec1c245d258174bc9bde3c2148'
    SHA = '1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85'
    ORIGINS = {
        'repository at a commit': ({'source': 'github', 'repo': 'acme/probe', 'revision': COMMIT},
                                   [f'probe-lib @ git+https://github.com/acme/probe.git@{COMMIT}']),
        'subdirectory of a repository': (
            {'source': 'github', 'repo': 'acme/probe', 'revision': COMMIT, 'subdirectory': 'libs/probe'},
            [f'probe-lib @ git+https://github.com/acme/probe.git@{COMMIT}#subdirectory=libs/probe']),
        'wheel of a release': ({'source': 'github', 'release': 'acme/probe:v1.0',
                                'file': 'probe_lib-1.0-py3-none-any.whl', 'sha256': SHA},
                               ['probe-lib @ https://github.com/acme/probe/releases/download/v1.0/'
                                f'probe_lib-1.0-py3-none-any.whl#sha256={SHA}']),
        'index of a declared source': ({'source': 'pytorch_download', 'index': 'whl/cu128'},
                                       ['--index-url', 'https://download.pytorch.org/whl/cu128',
                                        'probe-lib==1.0']),
    }

    def _calls(self):
        from types import SimpleNamespace
        calls = []

        def run(cmd, **kwargs):
            calls.append(list(cmd))
            return SimpleNamespace(returncode=0, stderr='',
                                   stdout='Would install probe-lib-1.0' if '--dry-run' in cmd else '')
        return calls, run

    def test_each_declared_origin_reaches_pip_as_its_pinned_address(self):
        from unittest.mock import patch
        for case, (origin, expected) in self.ORIGINS.items():
            with self.subTest(case):
                Library.objects.all().delete()
                Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                       is_allowed=True, origin=origin)
                calls, run = self._calls()
                with patch('subprocess.run', side_effect=run), \
                        patch('wama.model_manager.services.model_installer._replay_patches',
                              return_value={'ok': True}):
                    plan = install_library('probe-lib')['plan']
                    install_library('probe-lib', apply=True)
                self.assertEqual(origin, plan['origin'])
                dry, real = [c for c in calls if '--dry-run' in c], [c for c in calls if '--dry-run' not in c]
                self.assertEqual((2, 1), (len(dry), len(real)), 'plan, simulation before pip, pip')
                for cmd in (dry[0], dry[1], real[0]):
                    for part in expected:
                        self.assertIn(part, cmd, f'{case}: {cmd}')
                    if 'index' not in origin:
                        self.assertNotIn('probe-lib==1.0', cmd,
                                         'the bare name never stands in for a pinned address')

    def test_a_free_address_or_a_moving_reference_is_turned_down_before_pip(self):
        from unittest.mock import patch
        from wama.common.manifests.builtin.library import validate_library_body
        from wama.model_manager.services.model_installer import library_origin_error
        wrong = [
            {'source': 'github', 'repo': 'acme/probe', 'revision': 'main'},
            {'source': 'github', 'repo': 'https://github.com/acme/probe', 'revision': self.COMMIT},
            {'source': 'github', 'repo': 'acme/probe', 'revision': self.COMMIT, 'subdirectory': '../x'},
            {'source': 'github', 'repo': 'acme/probe', 'revision': self.COMMIT, 'subdirectory': 'a&egg=b'},
            {'source': 'github', 'release': 'acme/probe:latest', 'file': 'p-1.0-py3-none-any.whl',
             'sha256': self.SHA},
            {'source': 'github', 'release': 'acme/probe:v1', 'file': 'p-1.0-py3-none-any.whl'},
            {'source': 'github', 'release': 'acme/probe:v1', 'file': 'p.tar.gz', 'sha256': self.SHA},
            {'source': 'elsewhere', 'index': 'simple'},
            {'source': 'pytorch_download', 'index': '../simple'},
            {'source': 'pytorch_download', 'index': 'whl/cu128', 'url': 'https://evil'},
            'git+https://github.com/acme/probe',
        ]
        for origin in wrong:
            with self.subTest(origin=origin):
                self.assertTrue(library_origin_error(origin))
                body = {'identity': {'version': '1.0'},
                        'install': {'pip': 'probe-lib==1.0', 'origin': origin}}
                self.assertTrue(any('install.origin' in e for e in validate_library_body(body)))
        for origin, _expected in self.ORIGINS.values():
            self.assertIsNone(library_origin_error(origin), origin)
        without_pip = validate_library_body({'identity': {'version': '1'}, 'install': {
            'origin': self.ORIGINS['index of a declared source'][0]}})
        self.assertTrue(any(e.startswith('install.origin') for e in without_pip), without_pip)
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                               is_allowed=True, origin=wrong[0])
        with patch('subprocess.run') as run:
            res = install_library('probe-lib', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('origine refusée', res['error'])
        run.assert_not_called()

    def test_the_projection_writes_the_declared_origin_to_the_registry(self):
        from wama.common.manifests.builtin.library import write_back_library
        origin = self.ORIGINS['repository at a commit'][0]
        write_back_library({'manifest_kind': 'library', 'key': 'probe-lib', 'name': 'probe-lib',
                            'body': {'identity': {'version': '1.0'},
                                     'install': {'pip': 'probe-lib==1.0', 'origin': origin}}},
                           apply=True)
        self.assertEqual(origin, Library.objects.get(key='probe-lib').origin)

    def test_the_right_version_from_another_origin_is_reinstalled_alone(self):
        """xtcocotools (2026-12-08): built from a commit, declared from PyPI at the same version —
        the route reinstalls it, alone, and says so if pip still leaves the other origin. Counter-
        proof: installed from the declared commit, nothing is done."""
        import json as _json
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        commit = self.ORIGINS['repository at a commit'][0]
        elsewhere = self.ORIGINS['subdirectory of a repository'][0]
        for declared, should_install in (({}, True), (elsewhere, True), (commit, False)):
            with self.subTest(declared=declared):
                Library.objects.all().delete()
                Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                       is_allowed=True, origin=declared)
                calls, run = self._calls()
                with fake_environments(('main', 'linux', {'probe-lib': '1.0'})) as root:
                    info = next((root / 'venvs' / 'main').glob('lib/*/site-packages/probe_lib-1.0.dist-info'))
                    (info / 'direct_url.json').write_text(_json.dumps(
                        {'url': 'https://github.com/acme/probe.git',
                         'vcs_info': {'vcs': 'git', 'commit_id': self.COMMIT}}), encoding='utf-8')
                    with patch('subprocess.run', side_effect=run), \
                            patch('wama.model_manager.services.model_installer._replay_patches',
                                  return_value={'ok': True}):
                        plan = install_library('probe-lib')['plan']
                        res = install_library('probe-lib', apply=True)
                real = [c for c in calls if '--dry-run' not in c]
                if not should_install:
                    self.assertEqual(('', True), (plan['origin_mismatch'], plan['already_satisfied']))
                    self.assertTrue(res['ok'])
                    self.assertEqual([], real, 'the declared origin is there: nothing to do')
                    continue
                self.assertFalse(plan['already_satisfied'])
                self.assertIn('git https://github.com/acme/probe.git', plan['origin_mismatch'])
                self.assertEqual(1, len(real))
                self.assertIn('--force-reinstall', real[0])
                self.assertIn('--no-cache-dir', real[0], 'rebuilt, never a wheel pip kept from another day')
                self.assertIn('--no-deps', real[0], 'the distribution alone, never its dependencies')
                self.assertFalse(res['ok'], 'pip left the other origin: it is said')
                self.assertIn("pas l'origine déclarée", res['error'])

    def test_the_build_of_a_library_reads_the_tool_it_requires(self):
        """2026-12-30: the CUDA extensions of TRELLIS.2 do not compile with the system's CUDA 12.0. A
        library that REQUIRES a program declaring `build_env` is simulated and built with it — its folder
        in the variables, its executable and the venv's tools first on the PATH. Counter-proof: a
        library that requires none inherits the process environment untouched."""
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.common.manifests.builtin.library import program_folder
        from wama.common.tests.helpers import fake_environments
        tool = {'body': {'install': {'vendor': {'archive': {'source': 'nvidia_redist'}, 'engine': 'probe_tool',
                                                'executable': 'bin/cc', 'build_env': {'TOOL_HOME': ''}}}}}
        for required in ([], ['probe-tool']):
            with self.subTest(required=required):
                Library.objects.all().delete()
                Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0', is_allowed=True)
                seen = []

                def run(cmd, **kwargs):
                    seen.append(kwargs.get('env'))
                    return SimpleNamespace(returncode=0, stdout='', stderr='')
                with fake_environments(('main', 'linux', {})), patch('subprocess.run', side_effect=run), \
                        patch('wama.common.manifests.builtin.library.required_library_keys',
                              lambda key: required if key == 'probe-lib' else []), \
                        patch('wama.common.manifests.builtin.library.authored_vendor_manifest', lambda key: tool), \
                        patch('wama.model_manager.services.vendor_installer.install_required_libraries',
                              return_value=([], '')), \
                        patch('wama.model_manager.services.model_installer._replay_patches',
                              return_value={'ok': True}):
                    install_library('probe-lib', apply=True)
                self.assertEqual(2, len(seen), 'the simulation, then pip')
                for env in seen:
                    if not required:
                        self.assertIsNone(env)
                        continue
                    root = program_folder('probe_tool')
                    self.assertEqual(str(root), env['TOOL_HOME'].rstrip(os.sep))
                    self.assertEqual(str(root / 'bin'), env['PATH'].split(os.pathsep)[0])
                    self.assertTrue(env['PATH'].endswith(os.environ['PATH']))
                    self.assertGreaterEqual(int(env['MAX_JOBS']), 1)

    def test_a_requested_reinstall_rebuilds_it_and_its_compiled_modules_are_imported(self):
        """xtcocotools (2026-12-09): reinstalled from PyPI, pip took a wheel it had built against numpy 1
        and `xtcocotools._mask` broke under numpy 2.3.5 — version and origin were right. A requested
        reinstall rewrites the declared version, alone, rebuilt (`--no-cache-dir`), against the
        environment when the library declares it (`constraints.build_isolation`), then its COMPILED
        modules are imported there (`probe_compiled`). Counter-proofs: without the request nothing is
        done ; a probe that passes leaves the install green ; a bare shared library is no module."""
        from unittest.mock import patch
        from wama.common.services.library_index import distribution_extensions
        from wama.common.tests.helpers import fake_environments
        for probe_ok in (False, True):
            with self.subTest(probe_ok=probe_ok):
                Library.objects.all().delete()
                Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                       is_allowed=True, constraints={'build_isolation': False})
                calls, run = self._calls()
                with fake_environments(('main', 'linux', {'probe-lib': '1.0'})) as root:
                    info = next((root / 'venvs' / 'main').glob('lib/*/site-packages/probe_lib-1.0.dist-info'))
                    files = ('probe_lib/__init__.py', 'probe_lib/_fast.cpython-312-x86_64-linux-gnu.so',
                             'probe_lib/lib/libbare.so')
                    for name in files:  # `importlib.metadata` (3.12) skips what is not on disk
                        (info.parent / name).parent.mkdir(parents=True, exist_ok=True)
                        (info.parent / name).write_bytes(b'')
                    (info / 'RECORD').write_text(''.join(f'{name},,\n' for name in files), encoding='utf-8')
                    self.assertEqual({'probe_lib._fast'}, set(distribution_extensions('probe-lib', 'main')))
                    probe = {'ok': probe_ok, 'failed': {} if probe_ok else {
                        'probe_lib._fast': 'ValueError: numpy.dtype size changed'}}
                    with patch('subprocess.run', side_effect=run), \
                            patch('wama.model_manager.services.model_installer._replay_patches',
                                  return_value={'ok': True}), \
                            patch('wama.model_manager.services.environment_builder.probe_environment',
                                  return_value=probe) as probed:
                        untouched = install_library('probe-lib', apply=True)
                        quiet = [c for c in calls if '--dry-run' not in c]
                        plan = install_library('probe-lib', reinstall=True)['plan']
                        res = install_library('probe-lib', apply=True, reinstall=True)
                self.assertEqual(([], True), (quiet, untouched['ok']), 'nothing asked, nothing done')
                self.assertEqual((True, False, False),
                                 (plan['reinstall'], plan['already_satisfied'], plan['build_isolation']))
                dry, real = [c for c in calls if '--dry-run' in c], [c for c in calls if '--dry-run' not in c]
                self.assertEqual(1, len(real))
                for cmd in (dry[-1], real[0]):
                    for option in ('--force-reinstall', '--no-cache-dir', '--no-deps', '--no-build-isolation'):
                        self.assertIn(option, cmd)
                probed.assert_called_once()
                self.assertEqual({'probe_lib._fast'}, set(probed.call_args[0][1]))
                self.assertEqual(probe_ok, res['ok'], res.get('error'))
                if not probe_ok:
                    self.assertIn('numpy.dtype size changed', res['error'])

    def test_an_extension_of_torch_is_probed_with_torch_loaded(self):
        """nvdiffrast (2026-12-30), built and sound, was declared broken: its compiled module, imported alone, does not
        find the libraries that torch brings. Any other missing library stays a failure."""
        import io
        import json
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from wama.model_manager.services.environment_builder import PROBE
        for missing, broken in (('libc10.so', False), ('libother.so', True)):
            with self.subTest(missing=missing):
                loaded, out = [], io.StringIO()

                def load(name):
                    if name == '_fast' and (broken or 'torch' not in loaded):
                        raise ImportError(f'{missing}: cannot open shared object file')
                    loaded.append(name)
                    return object()
                with patch('django.setup'), patch('sys.argv', ['-c', '["_fast"]']), redirect_stdout(out), \
                        patch('importlib.import_module', side_effect=load):  # last: `patch` itself imports by it
                    exec(PROBE, {})  # the script of the route, played in place
                self.assertEqual(broken, bool(json.loads(out.getvalue())['failed']))
                self.assertEqual([] if broken else ['torch', '_fast'], loaded)


class ContraintesPipTest(TestCase):
    """`constraints.pip` (2026-09-15) : ce que l'installation ne doit pas déplacer, passé par `-c`.

    On lit ce qui PART vers pip (arguments + contenu du fichier au moment de l'appel) — pas un
    comportement de pip, qu'aucun test ne doit exécuter.
    """

    def _capture(self):
        from unittest.mock import MagicMock
        vu = {}

        def run(cmd, **kwargs):
            vu['cmd'] = list(cmd)
            if '-c' in cmd:
                chemin = cmd[cmd.index('-c') + 1]
                vu['chemin'] = chemin
                with open(chemin, encoding='utf-8') as f:
                    vu['contenu'] = f.read()
            return MagicMock(returncode=0, stdout='Would install paquet-1.0', stderr='')
        return vu, run

    def test_une_contrainte_non_pinnee_est_refusee_avant_pip(self):
        res = pip_install_packages(['nimporte==1.0'], constraints=['starlette>=0.4'])
        self.assertFalse(res['ok'])
        self.assertIn('refusé', res['error'])

    def test_l_installation_passe_les_pins_par_c_et_supprime_le_fichier(self):
        from unittest.mock import patch
        vu, run = self._capture()
        with patch('subprocess.run', side_effect=run):
            res = pip_install_packages(['mcp==1.30.0'], constraints=['starlette==0.46.2'])
        self.assertTrue(res['ok'])
        self.assertIn('-c', vu['cmd'])
        self.assertEqual('starlette==0.46.2\n', vu['contenu'])
        self.assertFalse(os.path.exists(vu['chemin']), "fichier de contraintes laissé derrière")

    def test_sans_contrainte_aucun_c_n_est_passe(self):
        from unittest.mock import patch
        vu, run = self._capture()
        with patch('subprocess.run', side_effect=run):
            pip_install_packages(['mcp==1.30.0'])
        self.assertNotIn('-c', vu['cmd'])

    def test_la_simulation_porte_les_memes_contraintes(self):
        from unittest.mock import patch
        from wama.model_manager.services.model_installer import simuler_installation
        vu, run = self._capture()
        with patch('subprocess.run', side_effect=run):
            res = simuler_installation('mcp==1.30.0', constraints=['starlette==0.46.2'])
        self.assertTrue(res['ok'])
        self.assertIn('--dry-run', vu['cmd'])
        self.assertEqual('starlette==0.46.2\n', vu['contenu'])
        self.assertFalse(os.path.exists(vu['chemin']))

    def test_le_manifeste_refuse_une_forme_de_contrainte_invalide(self):
        from wama.common.manifests.builtin.library import validate_library_body
        corps = {'identity': {'version': '1.0'}, 'install': {'pip': 'x==1.0'}}
        self.assertEqual([], validate_library_body(dict(corps, constraints={'pip': ['a==1']})))
        self.assertTrue(validate_library_body(dict(corps, constraints={'pip': 'a==1'})))


class NoDepsConstraintTest(ContraintesPipTest):
    """`constraints.no_deps` (2026-10-01, accelerate 1.12) : la librairie s'installe — et se
    SIMULE — sans ses dépendances, pour ne pas laisser pip rétrograder nvidia-nccl-cu12."""

    def _plan_and_install(self, constraints):
        from unittest.mock import patch
        Library.objects.create(key='accelerate', name='accelerate', pip_spec='accelerate==1.12.0',
                               constraints=constraints, is_allowed=True)
        seen = []
        _, run = self._capture()

        def recording(cmd, **kwargs):
            seen.append(list(cmd))
            return run(cmd, **kwargs)
        with patch('subprocess.run', side_effect=recording), \
                patch('wama.model_manager.services.model_installer._replay_patches',
                      return_value={'ok': True}):
            plan = install_library('accelerate', apply=False)
            install_library('accelerate', apply=True)
        return plan, seen

    def test_no_deps_reaches_the_simulation_and_the_installation(self):
        plan, seen = self._plan_and_install({'no_deps': True})
        self.assertTrue(plan['plan']['no_deps'])
        pip_calls = [c for c in seen if 'pip' in c and 'install' in c]
        self.assertTrue(pip_calls and all('--no-deps' in c for c in pip_calls), pip_calls)

    def test_without_the_constraint_dependencies_are_resolved(self):
        """Contre-épreuve : sans `no_deps`, rien ne change (pip résout les dépendances)."""
        _, seen = self._plan_and_install({})
        self.assertFalse([c for c in seen if '--no-deps' in c])

    def test_the_manifest_rejects_a_non_boolean_no_deps(self):
        from wama.common.manifests.builtin.library import validate_library_body
        corps = {'identity': {'version': '1.0'}, 'install': {'pip': 'x==1.0'}}
        self.assertEqual([], validate_library_body(dict(corps, constraints={'no_deps': True})))
        self.assertTrue(validate_library_body(dict(corps, constraints={'no_deps': 'yes'})))
        # 2026-12-15 : the upstream pins accepted unmet are named, and only under no_deps.
        self.assertEqual([], validate_library_body(dict(corps, constraints={
            'no_deps': True, 'unmet_requirements': ['numpy', 'librosa']})))
        for wrong in ({'no_deps': True, 'unmet_requirements': 'numpy'},
                      {'no_deps': True, 'unmet_requirements': ['']},
                      {'unmet_requirements': ['numpy']}):
            with self.subTest(constraints=wrong):
                self.assertTrue(validate_library_body(dict(corps, constraints=wrong)))


class InstallLibraryTest(TestCase):
    def _lib(self, **surcharges):
        champs = dict(key='kokoro-onnx', name='kokoro-onnx',
                      pip_spec='kokoro-onnx==0.4.9')
        champs.update(surcharges)
        return Library.objects.create(**champs)

    def test_absente_du_registre_est_refusee(self):
        res = install_library('inconnue')
        self.assertFalse(res['ok'])
        self.assertIn('absente du registre', res['error'])

    def test_sans_is_allowed_l_installation_est_refusee(self):
        self._lib()   # is_allowed=False par défaut (jamais posé par la projection)
        res = install_library('kokoro-onnx', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('is_allowed', res['error'])

    def test_un_pip_spec_non_pinne_au_registre_est_refuse(self):
        self._lib(pip_spec='kokoro-onnx', is_allowed=True)
        res = install_library('kokoro-onnx', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('refusé', res['error'])

    def test_le_plan_n_installe_rien_et_dit_ce_qu_il_ferait(self):
        self._lib(is_allowed=True)
        res = install_library('kokoro-onnx')          # apply=False : plan seul
        self.assertTrue(res['ok'])
        self.assertTrue(res['would_install'])
        # Multi-venv (2026-12-06) : le plan NOMME son environnement (la référence par défaut) et
        # dit ce que portent les autres — l'ancienne clé `venv_win` « non traité » ne l'est plus.
        from wama.common.utils.service_supervision import reference_environment
        self.assertEqual(reference_environment(), res['plan']['environment'])
        self.assertIn('elsewhere', res['plan'])
        lib = Library.objects.get(key='kokoro-onnx')
        self.assertFalse(lib.is_installed)            # aucun effet

    def test_une_contrainte_non_pinnee_est_refusee_avant_pip(self):
        self._lib(is_allowed=True, constraints={'pip': ['starlette<0.47']})
        res = install_library('kokoro-onnx', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('refusé', res['error'])

    def test_le_plan_expose_et_simule_avec_les_contraintes(self):
        """Une simulation SANS les contraintes annoncerait une montée que l'installation ne
        ferait pas (cas mesuré : `mcp` → starlette 1.6.0 sans le pin, rien avec)."""
        from unittest.mock import patch
        self._lib(is_allowed=True, constraints={'pip': ['starlette==0.46.2']})
        with patch('wama.model_manager.services.model_installer.simuler_installation',
                   return_value={'ok': True}) as simulation:
            res = install_library('kokoro-onnx')
        self.assertEqual(['starlette==0.46.2'], res['plan']['constraints'])
        self.assertEqual(['starlette==0.46.2'], simulation.call_args.kwargs['constraints'])

    def test_deja_satisfaite_ne_reinstalle_pas(self):
        # `django` est forcément présent dans le venv de test : version constatée = cible.
        import importlib.metadata as im
        version = im.version('django')
        self._lib(key='django', name='django', pip_spec=f'django=={version}',
                  is_allowed=True)
        res = install_library('django', apply=True)
        self.assertTrue(res['ok'])
        self.assertFalse(res['installed'])            # rien tiré, patches non rejoués
        self.assertIsNone(res['patches'])
        lib = Library.objects.get(key='django')
        self.assertTrue(lib.is_installed)
        self.assertEqual(lib.installed_version, version)


class TheVenvIsNotMovedTest(TestCase):
    """2026-12-02 (`inworld-voice-isolation`) : the real installation went straight to pip, which
    « satisfied » torch's pin by taking `nvidia-nccl-cu12` from 2.30.4 down to 2.27.5 under the
    running services. The simulation existed, for a PLAN only. It now runs in the executor, before
    pip, and what would move an installed package is refused ; the same simulation tells the
    `librarian` role which constraint the manifest needs. No pip is executed here."""

    def _pip(self, would_install):
        """A scripted pip : `would_install(cmd) -> 'Would install …' line` ; every call recorded."""
        from unittest.mock import MagicMock
        calls = []

        def run(cmd, **kwargs):
            calls.append(list(cmd))
            if '--dry-run' in cmd:
                return MagicMock(returncode=0, stdout=would_install(cmd), stderr='')
            return MagicMock(returncode=0, stdout='Successfully installed probe-lib-1.0', stderr='')
        return calls, run

    @staticmethod
    def _installed():
        import importlib.metadata as im
        return im.version('django')

    def _library(self, **constraints):
        return Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                      is_allowed=True, constraints=constraints)

    def test_an_installation_that_would_move_an_installed_package_is_refused_before_pip(self):
        from unittest.mock import patch
        self._library()
        calls, run = self._pip(lambda cmd: 'Would install probe-lib-1.0 Django-0.0.1')
        # The trial of an existing side environment (`try_stack`) has its own guard : the machine may
        # have one, and it is not the venv this test protects.
        with patch('subprocess.run', side_effect=run), \
                patch('wama.model_manager.services.environment_builder.try_stack',
                      return_value={'ok': False, 'error': 'not tried'}), \
                patch('wama.model_manager.services.model_installer._replay_patches') as patches:
            res = install_library('probe-lib', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn(f'Django {self._installed()} → 0.0.1', res['error'])
        self.assertIn('constraints.no_deps', res['error'], 'the remedy is named')
        self.assertEqual(['Django'], [m['paquet'] for m in res['moved']])
        self.assertEqual(['Django'], [m['paquet'] for m in res['plan']['simulation']['retrogradations']])
        self.assertEqual([], [c for c in calls if '--dry-run' not in c], 'pip never installed')
        patches.assert_not_called()
        self.assertFalse(Library.objects.get(key='probe-lib').is_installed)

    def test_what_moves_nothing_is_installed_and_the_log_says_what_pip_wrote(self):
        """Contre-épreuve : the library itself and a NEW package are no move."""
        from unittest.mock import patch
        from wama.model_manager.models import InstallEvent
        self._library()
        calls, run = self._pip(lambda cmd: 'Would install probe-lib-1.0 a-brand-new-dist-2.0')
        with patch('subprocess.run', side_effect=run), \
                patch('wama.model_manager.services.model_installer._replay_patches',
                      return_value={'ok': True}), \
                patch('importlib.metadata.version',
                      side_effect=self._versions(lambda: any('--dry-run' not in c for c in calls))):
            res = install_library('probe-lib', apply=True)
        self.assertTrue(res['ok'], res)
        self.assertEqual(1, len([c for c in calls if '--dry-run' not in c]))
        self.assertEqual(['probe-lib-1.0'], InstallEvent.objects.get(key='probe-lib').detail['installed'])

    def test_an_installation_that_would_break_a_requirement_is_refused_before_pip(self):
        """2026-12-08 (Fabien: « pose la vérification sur toute installation de la route ») — nothing
        moves, yet the state left behind breaks what holds today: what an installed distribution
        requires of the library, or, under `no_deps`, what the library requires. A requirement
        already broken before is not the installation's doing, and pip runs."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        dry_run = LibraryUpdatesTest._dry_run_with_report
        cases = {
            'an installed distribution requires another release': (
                {}, {'probe-lib': '0.9', 'consumer-lib': ('3.0', ['probe-lib<1'])},
                {'probe-lib': ('1.0', [])}, 'consumer-lib 3.0 exige probe-lib<1'),
            'under no_deps, the library requires what is not there': (
                {'no_deps': True}, {'shared-lib': '1.0'},
                {'probe-lib': ('1.0', ['shared-lib>=2'])}, 'probe-lib 1.0 exige shared-lib>=2'),
            'a requirement broken before is not the installation\'s doing': (
                {}, {'old-lib': ('1.0', ['gone-lib>=1'])}, {'probe-lib': ('1.0', [])}, None),
            # 2026-12-15 (clearvoice: numpy<2, measured harmless on numpy 2.3.5) — an upstream pin
            # an administrator accepted with the manifest.
            'an unmet requirement of its own, accepted, is no rupture': (
                {'no_deps': True, 'unmet_requirements': ['Shared_Lib']}, {'shared-lib': '1.0'},
                {'probe-lib': ('1.0', ['shared-lib>=2'])}, None),
            # 2026-12-16 : a run of separators is one dash (PEP 503), on both sides of the match.
            'an acceptance spelled with a run of separators names the same distribution': (
                {'no_deps': True, 'unmet_requirements': ['Shared__Lib']}, {'shared-lib': '1.0'},
                {'probe-lib': ('1.0', ['shared-lib>=2'])}, None),
            'the acceptance names a distribution, not every one': (
                {'no_deps': True, 'unmet_requirements': ['other-lib']}, {'shared-lib': '1.0'},
                {'probe-lib': ('1.0', ['shared-lib>=2'])}, 'probe-lib 1.0 exige shared-lib>=2'),
            'what another distribution requires of it is never accepted': (
                {'no_deps': True, 'unmet_requirements': ['probe-lib']},
                {'probe-lib': '0.9', 'consumer-lib': ('3.0', ['probe-lib<1'])},
                {'probe-lib': ('1.0', [])}, 'consumer-lib 3.0 exige probe-lib<1'),
        }
        for case, (constraints, installed, resolved, said) in cases.items():
            with self.subTest(case):
                Library.objects.all().delete()
                self._library(**constraints)
                calls = []

                def run(cmd, **kwargs):
                    calls.append(list(cmd))
                    if '--dry-run' in cmd:
                        return dry_run(resolved)(cmd)
                    from types import SimpleNamespace
                    return SimpleNamespace(returncode=0, stderr='', stdout='')
                with fake_environments(('main', 'linux', installed)), \
                        patch('subprocess.run', side_effect=run), \
                        patch('wama.model_manager.services.model_installer._replay_patches',
                              return_value={'ok': True}):
                    plan = install_library('probe-lib')['plan']
                    res = install_library('probe-lib', apply=True)
                installs = [c for c in calls if '--dry-run' not in c]
                if said is None:
                    self.assertEqual([], plan['ruptures'])
                    self.assertEqual(1, len(installs), 'pip ran')
                    continue
                self.assertIn(said, ' '.join(f"{r['distribution']} {r['version']} exige "
                                             f"{r['requirement']}" for r in plan['ruptures']),
                              'the plan says it before any decision')
                self.assertFalse(res['ok'])
                self.assertIn(said, res['error'])
                self.assertEqual(plan['ruptures'], res['plan']['ruptures'])
                self.assertEqual([], installs, 'pip never installed')

    @staticmethod
    def _versions(installed):
        """`importlib.metadata.version` where the probe library appears once pip really ran
        (`installed()`) — every other distribution is read for real."""
        import importlib.metadata as im
        real = im.version

        def version(name):
            if name != 'probe-lib':
                return real(name)
            if installed():
                return '1.0'
            raise im.PackageNotFoundError(name)
        return version

    def test_a_simulation_that_fails_installs_nothing(self):
        from unittest.mock import MagicMock, patch
        self._library()
        calls = []

        def run(cmd, **kwargs):
            calls.append(list(cmd))
            return MagicMock(returncode=1, stdout='', stderr='No matching distribution')
        with patch('subprocess.run', side_effect=run):
            res = install_library('probe-lib', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('simulation impossible', res['error'])
        self.assertEqual(1, len(calls), 'the dry run only')

    def test_the_constraint_a_manifest_needs_is_computed_from_the_simulation(self):
        from unittest.mock import patch
        from wama.model_manager.services.model_installer import settle_library_constraints
        moving = 'Would install probe-lib-1.0 Django-0.0.1'
        cases = {
            'nothing moves : nothing to declare':
                (lambda cmd: 'Would install probe-lib-1.0', {}),
            'its dependencies are there in other versions : no_deps':
                (lambda cmd: 'Would install probe-lib-1.0' if '--no-deps' in cmd else moving,
                 {'no_deps': True}),
            'it brings a new package too : the moved ones are pinned':
                (lambda cmd: ('Would install probe-lib-1.0 a-brand-new-dist-2.0' if '-c' in cmd
                              else moving + ' a-brand-new-dist-2.0'),
                 {'pip': [f'Django=={self._installed()}']}),
            'neither resolves it : nothing mechanical, said':
                (lambda cmd: moving + ' a-brand-new-dist-2.0', {}),
        }
        for case, (would_install, wanted) in cases.items():
            with self.subTest(case=case):
                calls, run = self._pip(would_install)
                with patch('subprocess.run', side_effect=run), \
                        patch('wama.model_manager.services.environment_builder.try_stack',
                              return_value={'ok': False, 'error': 'not tried'}):
                    settled = settle_library_constraints('probe-lib==1.0')
                self.assertEqual(wanted, settled['constraints'])
                # A brought package's modules are READ in its published archive (`pip download`,
                # 2026-12-24, `published_modules`) : simulations and reads, never an install.
                self.assertTrue(all('--dry-run' in c or 'download' in c for c in calls),
                                'simulations and reads only')
                self.assertEqual(bool(settled['note']), 'nothing moves' not in case)
        self.assertIn('décision humaine', settled['note'])

    def test_under_no_deps_what_the_library_requires_unmet_is_named_for_the_administrator(self):
        """2026-12-15 (clearvoice) : the role proposed `no_deps` without a word, and the
        installation then refused the library's own pins (`numpy<2`). The role names them, for
        the administrator to accept by validating — even when the registry already accepts them
        (a run again must not lose them) ; what ANOTHER distribution requires stops `no_deps`."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.model_installer import settle_library_constraints
        dry_run = LibraryUpdatesTest._dry_run_with_report
        cases = {
            'its own pin is named': ({'shared-lib': '1.0'}, ['shared-lib']),
            'a pin already accepted is named again': ({'shared-lib': '1.0'}, ['shared-lib']),
            'another distribution requires it otherwise : no no_deps': (
                {'probe-lib': '0.9', 'shared-lib': '1.0',
                 'consumer-lib': ('3.0', ['probe-lib<1'])}, None),
        }
        for case, (installed, unmet) in cases.items():
            with self.subTest(case):
                Library.objects.all().delete()
                if 'already' in case:
                    self._library(no_deps=True, unmet_requirements=['shared-lib'])

                def run(cmd, **kwargs):
                    if '--no-deps' in cmd:
                        return dry_run({'probe-lib': ('1.0', ['shared-lib>=2'])})(cmd)
                    return dry_run({'probe-lib': ('1.0', ['shared-lib>=2']),
                                    'shared-lib': ('2.0', [])})(cmd)
                with fake_environments(('main', 'linux', installed)), \
                        patch('subprocess.run', side_effect=run):
                    settled = settle_library_constraints('probe-lib==1.0')
                if unmet is None:
                    self.assertNotIn('no_deps', settled['constraints'])
                    continue
                self.assertEqual({'no_deps': True, 'unmet_requirements': unmet},
                                 settled['constraints'])
                self.assertIn('probe-lib 1.0 exige shared-lib>=2', settled['note'])

    def test_a_library_that_brings_new_packages_keeps_the_installed_ones_before_any_environment(self):
        """2026-12-24 (audio-separator pins `rotary-embedding-torch<0.7`, the venv holds 0.9.1 ;
        Fabien : « On n'ajoute pas un venv pour une seule librairie sans avoir tenté avant avec la
        version en place ») — `no_deps` only served a library that brings nothing, this one went
        straight to a new environment. What it brings is posed first, each its own library
        (`requires`), at the version pip resolved ; its pin on the installed package is named for
        the administrator. What it brings moving an installed package is not this step ; what it
        brings whose modules an installed distribution already serves under another name
        (`onnx-weekly` beside `onnx`) is not installed — it would overwrite their files — and is
        named ; a brought package whose modules cannot be read stops the step."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import model_installer as mi
        dry_run = LibraryUpdatesTest._dry_run_with_report
        plain = ('1.0', ['shared-lib<0.7', 'new-lib>=2'])
        shadowing = ('1.0', ['shared-lib<0.7', 'new-lib>=2', 'shadow-lib'])
        quiet = ('1.0', ['shadow-lib'])  # nothing moves : `onnx2torch-py313` bringing `onnx-weekly`
        cases = {
            'the installed version is kept, what it brings comes first':
                (plain, {'new-lib': ('2.0', [])}, set(), True,
                 {'no_deps': True, 'unmet_requirements': ['shared-lib']}, ['new-lib==2.0']),
            'what it brings would break an installed package : not this step':
                (plain, {'new-lib': ('2.0', ['shared-lib>=3'])}, set(), True, {}, None),
            'what an installed module already serves is not installed, it is named':
                (shadowing, {'new-lib': ('2.0', [])}, {'shadow_lib'}, True,
                 {'no_deps': True, 'unmet_requirements': ['shadow-lib', 'shared-lib']},
                 ['new-lib==2.0']),
            'a brought package whose modules cannot be read : not this step':
                (plain, {'new-lib': ('2.0', [])}, set(), False, {}, None),
            'nothing moves, but what it brings would overwrite an installed module : named':
                (quiet, {}, {'shadow_lib'}, True,
                 {'no_deps': True, 'unmet_requirements': ['shadow-lib']}, []),
        }
        for case, (library, brought, present, readable, constraints, requires) in cases.items():
            with self.subTest(case):
                def run(cmd, **kwargs):
                    if 'new-lib==2.0' in cmd:
                        return dry_run(brought)(cmd)
                    if '--no-deps' in cmd:
                        return dry_run({'probe-lib': library})(cmd)
                    if library is quiet:
                        return dry_run({'probe-lib': library, 'shadow-lib': ('1.0', [])})(cmd)
                    return dry_run({'probe-lib': library, 'shared-lib': ('0.5', []),
                                    'new-lib': ('2.0', []),
                                    **({'shadow-lib': ('1.0', [])} if library is shadowing
                                       else {})})(cmd)
                with fake_environments(('main', 'linux', {'shared-lib': '1.0'})), \
                        patch('subprocess.run', side_effect=run), \
                        patch.object(mi, 'published_modules',
                                     side_effect=lambda dist, version: (
                                         frozenset({dist.replace('-', '_')}) if readable else None)), \
                        patch('wama.common.services.library_index.module_present',
                              side_effect=lambda module, environment='': module in present), \
                        patch.object(mi, 'environment_answer',
                                     return_value={'environment': 'probe_lib', 'new': True,
                                                   'note': 'measured elsewhere'}):
                    settled = mi.settle_library_constraints('probe-lib==1.0')
                self.assertEqual(constraints, settled['constraints'])
                self.assertEqual(requires, settled.get('requires'))
                self.assertEqual(requires is None, 'environment' in settled,
                                 'an environment only when the installed versions cannot be kept')
                if requires:
                    self.assertIn('probe-lib 1.0 exige shared-lib<0.7', settled['note'])
                if present:
                    self.assertIn('shadow-lib (shadow_lib)', settled['note'])

    def test_what_a_pip_library_requires_is_installed_before_it(self):
        """2026-12-24 : the `requires` of a pip library (what it brings, posed first) goes through
        the same route before it — as for a vendored library ; a refused requirement stops it, and
        a library not allowed installs none of its requirements. Same day (Fabien : « une demande
        d'installation autorise ses librairies requises ») : a requirement not yet allowed is
        allowed by the request of an allowed library — refused only by its own route (here its
        pip specification) — and only when the whole batch installs cleanly (Fabien : « pas si ça
        casse quelque chose ou change la version d'une librairie ») : the batch is simulated before
        anything is allowed or installed (fresh reviewer, same day — the requirement already there
        in another version, the requested library itself moving a version), and a requirement whose
        install then fails loses the allowance. The library's own requirement that its requirement
        supplies is no rupture of its plan — at the pinned version only. Second reviewer, same day :
        the batch reaches a requirement of a requirement, and a batch where everything is already
        allowed simulates nothing more."""
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        dry_run = LibraryUpdatesTest._dry_run_with_report
        moving = 'requirement would move a version'
        cases = ('allowed', 'requirement not allowed yet', 'requirement refused', moving,
                 'requirement there in another version', 'the requested library would move a version',
                 'requirement pinned below what the library requires', 'requirement install fails',
                 'nested requirement would move a version', 'not allowed')
        dry_runs = {}
        for case in cases:
            with self.subTest(case):
                Library.objects.all().delete()
                target = '1.0' if case.startswith('requirement pinned below') else '2.0'
                Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                       is_allowed=case != 'not allowed', constraints={'no_deps': True})
                Library.objects.create(key='new-lib', name='new-lib',
                                       pip_spec='new-lib>=2.0' if case == 'requirement refused'
                                       else f'new-lib=={target}',
                                       is_allowed=case == 'allowed')
                nested = case.startswith('nested')
                Library.objects.create(key='mid-lib', name='mid-lib', pip_spec='mid-lib==1.0',
                                       is_allowed=True)
                installed = {'shared-lib': '0.9',
                             **({'new-lib': '1.5'} if 'another version' in case else {})}
                calls, site = [], []

                def run(cmd, **kwargs):
                    calls.append(list(cmd))
                    if '--dry-run' in cmd:
                        # `moving` : the requirement would bring shared-lib back from 0.9 to 0.6.
                        if 'mid-lib==1.0' in cmd:
                            return dry_run({'mid-lib': ('1.0', [])})(cmd)
                        if f'new-lib=={target}' in cmd:
                            return dry_run({'new-lib': (target, []),
                                            **({'shared-lib': ('0.6', [])} if case == moving or nested
                                               else {})})(cmd)
                        return dry_run({'probe-lib': ('1.0', ['new-lib>=2']),
                                        **({'shared-lib': ('0.6', [])} if 'would move' in case
                                           and 'requested' in case else {})})(cmd)
                    if case == 'requirement install fails':
                        return SimpleNamespace(returncode=1, stderr='network down', stdout='')
                    # pip « installs » : the distribution appears in the environment, as pip ranges it.
                    name, _sep, version = next(a for a in cmd if '==' in a).partition('==')
                    info = site[0] / f"{name.replace('-', '_')}-{version}.dist-info"
                    info.mkdir()
                    (info / 'METADATA').write_text(
                        f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n', encoding='utf-8')
                    return SimpleNamespace(returncode=0, stderr='', stdout='')
                with fake_environments(('main', 'linux', installed)) as root, \
                        patch('wama.common.manifests.builtin.library.required_library_keys',
                              side_effect=lambda key: (
                                  (['mid-lib'] if nested else ['new-lib']) if key == 'probe-lib'
                                  else ['new-lib'] if key == 'mid-lib' and nested else [])), \
                        patch('subprocess.run', side_effect=run), \
                        patch('wama.model_manager.services.model_installer._replay_patches',
                              return_value={'ok': True}):
                    site.append(root / 'venvs' / 'main' / 'lib' / 'python3.12' / 'site-packages')
                    plan = install_library('probe-lib')
                    res = install_library('probe-lib', apply=True)
                installs = [next(a for a in c if '==' in a) for c in calls if '--dry-run' not in c]
                dry_runs[case] = sum('--dry-run' in c for c in calls)
                self.assertEqual(['mid-lib' if nested else 'new-lib'],
                                 [r['key'] for r in plan['plan']['requires']])
                self.assertTrue(plan['would_install'])
                if target == '2.0' and case != 'requirement refused' and not nested:
                    self.assertEqual([], plan['plan']['ruptures'],
                                     'what its requirement supplies is no rupture')
                allowed = Library.objects.get(key='new-lib').is_allowed
                if case in ('allowed', 'requirement not allowed yet'):
                    self.assertTrue(res['ok'], res.get('error'))
                    self.assertEqual(['new-lib==2.0', 'probe-lib==1.0'], installs, 'in that order')
                    self.assertTrue(allowed)
                    continue
                self.assertFalse(res['ok'])
                if case == 'requirement install fails':
                    self.assertEqual(['new-lib==2.0'], installs)
                    self.assertFalse(allowed, 'an allowance whose install failed is withdrawn')
                    continue
                self.assertEqual([], installs, 'nothing is installed')
                self.assertFalse(allowed, 'nothing is allowed')
                if case == 'requirement refused':
                    self.assertIn('librairie requise « new-lib »', res['error'])
                elif case == moving:
                    self.assertIn('shared-lib 0.9', res['error'])
                elif case == 'requirement there in another version':
                    self.assertIn('déjà installée en 1.5', res['error'])
                elif case == 'the requested library would move a version':
                    self.assertIn('« probe-lib »', res['error'])
                    self.assertIn('shared-lib 0.9', res['error'])
                elif case.startswith('requirement pinned below'):
                    self.assertIn('new-lib>=2', res['error'])
                elif nested:
                    self.assertIn('librairie requise « new-lib »', res['error'])
                    self.assertIn('shared-lib 0.9', res['error'])
                if case != 'not allowed':
                    self.assertIn('à investiguer', res['error'])
        # The batch (the requested library and its requirement, planned once more) is simulated only
        # when a requirement waits for its allowance.
        self.assertEqual(dry_runs['allowed'] + 2, dry_runs['requirement not allowed yet'])


    def test_a_requirement_whose_environment_waits_for_its_build_is_not_allowed_by_another_request(self):
        """Second reviewer, 2026-12-24 : the plan of a library whose environment is not built yet
        carries no simulation of its own (`build` instead), and was judged clean — the request of
        another library allowed it, then built a whole environment. Building it stays the
        administrator's decision ; the library requested in it keeps its route, refusal included."""
        from wama.model_manager.services.vendor_installer import _unclean_plan
        res = {'ok': True, 'plan': {'environment': 'env_probe', 'build': {'moved': [], 'ruptures': []}}}
        self.assertIn('pas encore construit', _unclean_plan(res))
        self.assertEqual('', _unclean_plan(res, own_move_allowed=True))
        res['plan']['build']['refusal'] = 'the build would move numpy'
        self.assertEqual('the build would move numpy', _unclean_plan(res, own_move_allowed=True))


class UninstallLibraryTest(TestCase):
    """2026-10-23 : the counterpart of `install_library` (Fabien : remove AirLLM « proprement, par
    les mécanismes de WAMA »). Same contract — a plan without effect, the kill switch, the dated
    log, the state checked after — and REFUSED while anything still needs the library. pip is
    never really called here."""

    def _lib(self, **fields):
        values = dict(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0.0',
                      is_allowed=True, is_installed=True, installed_version='1.0.0')
        values.update(fields)
        return Library.objects.create(**values)

    def test_a_library_a_manifest_still_requires_is_not_removed(self):
        from unittest.mock import patch
        from wama.model_manager.services.model_installer import library_requirers, uninstall_library
        self.assertIn('apps/transcriber.json', library_requirers('faster-whisper')['manifests'],
                      'the corpus is read : the transcriber requires faster-whisper')
        self._lib(key='faster-whisper', name='faster-whisper', pip_spec='faster-whisper==1.0.0')
        with patch('subprocess.run') as run:
            res = uninstall_library('faster-whisper', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('encore requise', res['error'])
        run.assert_not_called()

    def test_an_installed_package_that_depends_on_it_blocks_the_removal(self):
        # `django` is required by installed packages of the venv (channels, celery beat…).
        from wama.model_manager.services.model_installer import library_requirers
        self.assertTrue(library_requirers('django')['packages'])

    def _free(self, versions):
        """`probe-lib` installed then gone, nobody requiring it."""
        import importlib.metadata as im
        from unittest.mock import patch
        real = im.version

        def version(name):
            if name != 'probe-lib':
                return real(name)
            value = versions.pop(0)
            if value is None:
                raise im.PackageNotFoundError(name)
            return value
        return (patch('importlib.metadata.version', side_effect=version),
                patch('wama.model_manager.services.model_installer.library_requirers',
                      return_value={'packages': [], 'manifests': []}),
                patch('wama.model_manager.services.model_installer._replay_patches',
                      return_value={'ok': True}))

    def test_the_plan_removes_nothing(self):
        from unittest.mock import patch
        from wama.model_manager.services.model_installer import uninstall_library
        self._lib()
        a, b, c = self._free(['1.0.0'])
        with a, b, c, patch('subprocess.run') as run:
            res = uninstall_library('probe-lib')
        self.assertTrue(res['ok'])
        self.assertTrue(res['would_uninstall'])
        run.assert_not_called()
        self.assertTrue(Library.objects.get(key='probe-lib').is_installed)

    def test_the_removal_takes_the_package_alone_logs_it_and_withdraws_the_permission(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.model_manager.models import InstallEvent
        from wama.model_manager.services.model_installer import uninstall_library
        self._lib()
        a, b, c = self._free(['1.0.0', None])
        with a, b, c, patch('subprocess.run', return_value=SimpleNamespace(
                returncode=0, stdout='Successfully uninstalled probe-lib-1.0.0', stderr='')) as run:
            res = uninstall_library('probe-lib', apply=True, via='cli')
        self.assertTrue(res['ok'], res)
        self.assertEqual(['-m', 'pip', 'uninstall', '-y', 'probe-lib'], run.call_args.args[0][1:],
                         'its own package, never its dependencies')
        lib = Library.objects.get(key='probe-lib')
        self.assertEqual((False, '', False), (lib.is_installed, lib.installed_version, lib.is_allowed))
        event = InstallEvent.objects.get(key='probe-lib')
        self.assertEqual(('uninstall', 'library', 'SUCCESS', 'cli'),
                         (event.action, event.kind, event.status, event.via))

    def test_the_kill_switch_stops_before_pip(self):
        from unittest.mock import patch
        from wama.model_manager.services.model_installer import uninstall_library
        self._lib()
        a, b, c = self._free(['1.0.0'])
        with a, b, c, patch('subprocess.run') as run, \
                patch.dict(os.environ, {PIP_KILL_SWITCH_ENV: '1'}):
            res = uninstall_library('probe-lib', apply=True)
        self.assertFalse(res['ok'])
        run.assert_not_called()


class LibraryEnvironmentsTest(TestCase):
    """Multi-venv route (decision of Fabien, 2026-12-06): a library is installed, simulated and
    removed in a NAMED environment, with ITS python and ITS installed distributions — never the
    venv of the process by default — and the registry keeps one row per library with the version
    measured in each environment. Fake venvs (`helpers.fake_environments`): pip itself never runs."""

    def setUp(self):
        if os.name == 'nt':
            self.skipTest('a Linux environment is acted upon from WSL only')

    def _pip(self, root, env, installs):
        """A stand-in for pip: the dry run says what it `installs` ; the real run writes the
        distribution's metadata into the environment's site-packages, as pip would."""
        from types import SimpleNamespace
        seen = []

        def run(argv, **_kw):
            seen.append(argv)
            if '--dry-run' in argv:
                return SimpleNamespace(returncode=0, stderr='',
                                       stdout='Would install ' + ' '.join(installs))
            if 'install' in argv:
                site = root / 'venvs' / env / 'lib' / 'python3.12' / 'site-packages'
                for item in installs:
                    name, _, version = item.rpartition('-')
                    info = site / f"{name.replace('-', '_')}-{version}.dist-info"
                    info.mkdir()
                    (info / 'METADATA').write_text(
                        f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n', encoding='utf-8')
                return SimpleNamespace(returncode=0, stderr='',
                                       stdout='Successfully installed ' + ' '.join(installs))
            return SimpleNamespace(returncode=0, stdout='', stderr='')
        return run, seen

    def test_a_library_declared_elsewhere_installs_with_the_python_of_its_environment(self):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.models import InstallEvent
        lib = Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==2.0',
                                     environment_specs={'flux': 'probe-lib==2.0'}, is_allowed=True)
        with fake_environments(('main', 'linux', {'probe-lib': '1.0'}),
                               ('flux', 'linux', {})) as root:
            run, seen = self._pip(root, 'flux', ['probe-lib-2.0'])
            with patch('subprocess.run', side_effect=run), \
                    patch('wama.model_manager.services.model_installer._replay_patches',
                          return_value={'ok': True}) as patches:
                res = install_library('probe-lib', apply=True, via='cli')
            python = str(root / 'venvs' / 'flux' / 'bin' / 'python')
        self.assertTrue(res['ok'], res)
        self.assertEqual('flux', res['environment'])
        self.assertEqual({'main': '1.0'}, res['plan']['elsewhere'])
        self.assertTrue(seen and all(argv[0] == python for argv in seen), seen)
        patches.assert_called_once_with('flux')
        lib.refresh_from_db()
        self.assertEqual({'flux': '2.0'}, lib.installed_versions)
        self.assertFalse(lib.is_installed, 'the reference environment is not touched')
        self.assertEqual('flux', InstallEvent.objects.get(key='probe-lib').detail['environment'])

    def test_an_environment_outside_the_library_targets_is_turned_down(self):
        from wama.common.tests.helpers import fake_environments
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==2.0',
                               environment_specs={'flux': 'probe-lib==2.0'}, is_allowed=True)
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {})):
            res = install_library('probe-lib', apply=True, environment='main')
        self.assertFalse(res['ok'])
        self.assertIn('ne se déclare pas', res['error'])

    def test_a_windows_venv_is_read_and_never_written(self):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==2.0',
                               environment_specs={'main': 'probe-lib==2.0',
                                                  'win': 'probe-lib==2.0'}, is_allowed=True)
        with fake_environments(('main', 'linux', {}), ('win', 'windows', {'probe-lib': '1.5'})), \
                patch('subprocess.run') as run:
            # The plan simulates in the reference environment (its python) and READS the Windows one.
            plan = install_library('probe-lib')
            run.reset_mock()
            written = pip_install_packages(['probe-lib==2.0'], environment='win')
            simulated = install_library('probe-lib', environment='win')
        self.assertEqual({'win': '1.5'}, plan['plan']['elsewhere'])
        self.assertFalse(written['ok'])
        self.assertIn('Windows', written['error'])
        self.assertIn('Windows', simulated['plan']['simulation']['error'])
        run.assert_not_called()

    def test_the_removal_keeps_the_permission_while_another_environment_holds_it(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.model_installer import uninstall_library
        lib = Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==2.0',
                                     is_allowed=True, is_installed=True, installed_version='2.0',
                                     installed_versions={'flux': '2.0'})
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {'probe-lib': '2.0'})) as root:
            def run(argv, **_kw):
                for info in (root / 'venvs' / 'flux').glob('lib/python3.12/site-packages/probe_lib-*'):
                    (info / 'METADATA').unlink()
                    info.rmdir()
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            with patch('subprocess.run', side_effect=run) as called, \
                    patch('wama.model_manager.services.model_installer._replay_patches',
                          return_value={'ok': True}):
                res = uninstall_library('probe-lib', apply=True, environment='flux')
            python = str(root / 'venvs' / 'flux' / 'bin' / 'python')
        self.assertTrue(res['ok'], res)
        self.assertEqual(python, called.call_args.args[0][0])
        lib.refresh_from_db()
        self.assertEqual({}, lib.installed_versions)
        self.assertTrue(lib.is_installed and lib.is_allowed, 'the reference still holds it')

    def test_removing_without_naming_an_environment_aims_where_the_library_lives(self):
        """The page asks « Retirer » without an environment: like installing, it aims at the one the
        library lives in (`home_environment`) — not the reference, which does not hold it."""
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.model_installer import uninstall_library
        lib = Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==2.0',
                                     environment_specs={'flux': 'probe-lib==2.0'}, is_allowed=True,
                                     installed_versions={'flux': '2.0'})
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {'probe-lib': '2.0'})) as root:
            def run(argv, **_kw):
                for info in (root / 'venvs' / 'flux').glob('lib/python3.12/site-packages/probe_lib-*'):
                    (info / 'METADATA').unlink()
                    info.rmdir()
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            with patch('subprocess.run', side_effect=run) as called, \
                    patch('wama.model_manager.services.model_installer._replay_patches',
                          return_value={'ok': True}):
                res = uninstall_library('probe-lib', apply=True)
            python = str(root / 'venvs' / 'flux' / 'bin' / 'python')
        self.assertTrue(res['ok'], res)
        self.assertEqual('flux', res['plan']['environment'])
        self.assertEqual(python, called.call_args.args[0][0])
        lib.refresh_from_db()
        self.assertEqual(({}, False), (lib.installed_versions, lib.is_allowed))

    def test_what_the_reference_cannot_take_gets_an_environment_of_its_own(self):
        """Nothing resolves in the reference environment: the answer is a measured environment —
        an existing one that takes it clean, else an existing one brought up to date after a real trial
        (2026-12-29: « je ne veux pas multiplier les venv » — a package that would move there used to be
        enough to propose a new one), a NEW one only when no existing one stands the trial, and why."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        moved = {'ok': True, 'would_install': ['probe-lib-2.0', 'shared-lib-3.0'],
                 'retrogradations': [{'paquet': 'shared-lib', 'installee': '1.0',
                                      'deviendrait': '3.0'}]}
        clean = {'ok': True, 'would_install': ['probe-lib-2.0'], 'retrogradations': []}

        def simulate(spec, environment='', **_kw):
            return clean if environment == 'side' else moved
        with fake_environments(('main', 'linux', {'shared-lib': '1.0'}), ('side', 'linux', {}),
                               ('win', 'windows', {})), \
                patch.object(mi, 'simuler_installation', side_effect=simulate):
            settled = mi.settle_library_constraints('probe-lib==2.0')
        self.assertEqual({}, settled['constraints'])
        self.assertEqual(('side', False),
                         (settled['environment']['environment'], settled['environment']['new']))
        moved = {**moved, 'resolved': {
            'probe-lib': {'name': 'probe-lib', 'version': '2.0', 'requirements': ['shared-lib>=3']},
            'shared-lib': {'name': 'shared-lib', 'version': '3.0', 'requirements': []}}}
        answers = {}
        for trial in (True, False):
            with fake_environments(('main', 'linux', {'shared-lib': '1.0'}),
                                   ('side', 'linux', {'shared-lib': '2.0'})), \
                    patch.object(eb, 'try_stack', return_value={'ok': trial, 'error': 'peft breaks'}) as tried, \
                    patch.object(mi, 'simuler_installation', return_value=moved):
                answers[trial] = mi.settle_library_constraints('probe-lib==2.0')['environment']
            self.assertEqual(('side', ['probe-lib==2.0', 'shared-lib==3.0']),
                             (tried.call_args.args[0], sorted(tried.call_args.args[1])))
        self.assertEqual(('side', False, True, ['shared-lib==3.0']),
                         tuple(answers[True][k] for k in ('environment', 'new', 'update', 'companions')))
        self.assertIn('shared-lib 2.0 → 3.0', answers[True]['note'])
        self.assertEqual(('probe_lib', True, ['shared-lib==3.0']),
                         tuple(answers[False][k] for k in ('environment', 'new', 'companions')))
        self.assertNotIn('update', answers[False])
        self.assertIn('peft breaks', answers[False]['note'])
        # Where nothing moves, the trial is played all the same ; an environment being written is
        # neither a yes nor a no : no new one is proposed for that.
        alone = {**clean, 'resolved': {'probe-lib': {'name': 'probe-lib', 'version': '2.0', 'requirements': []}}}
        for trial, expected in (({'ok': True}, ('side', False, None)),
                                ({'ok': False, 'error': 'backend breaks'}, ('probe_lib', True, None)),
                                ({'ok': False, 'error': 'no network', 'undone': True},
                                 ('side', False, 'no network'))):
            with self.subTest(trial=trial), \
                    fake_environments(('main', 'linux', {'shared-lib': '1.0'}), ('side', 'linux', {})), \
                    patch.object(eb, 'try_stack', return_value=trial) as tried, \
                    patch.object(mi, 'simuler_installation', side_effect=lambda *_a, environment='', **_kw:
                                 alone if environment == 'side' else moved):
                answer = mi.environment_answer('probe-lib==2.0', {})
                self.assertEqual(expected, (answer['environment'], answer['new'], answer.get('refusal')))
                tried.assert_called_once_with('side', ['probe-lib==2.0'])
                tried.reset_mock()
                with eb.environment_written('side'):
                    held = mi.environment_answer('probe-lib==2.0', {})
                self.assertEqual((False, 'side'), (held['new'], held['environment']))
                self.assertTrue(held['refusal'])
                tried.assert_not_called()
        with fake_environments(('main', 'linux', {}), ('side', 'linux', {})), \
                patch('subprocess.run', side_effect=subprocess.TimeoutExpired('pip', 300)):
            late = mi.simuler_installation('probe-lib==2.0', environment='side')
            settled = mi.settle_library_constraints('probe-lib==2.0')
        self.assertTrue(settled['undone'], 'the role keeps what was proposed')
        # A failure at ANY step of the measure, not only the first : the role would replace what waits.
        moves = {'ok': True, 'would_install': [], 'retrogradations': [
            {'paquet': 'shared-lib', 'installee': '1.0', 'deviendrait': '3.0'}], 'resolved': {
            'new-lib': {'name': 'new-lib', 'version': '1.0', 'requirements': []}}}
        for brings, answers_in_order in (((), [late]), ((), [{'ok': False, 'error': 'no'}, late]),
                                         (('new-lib-1.0',), [late]),
                                         (('new-lib-1.0',), [{**moves, 'retrogradations': []}, late])):
            with self.subTest(brings=brings, steps=len(answers_in_order)), \
                    fake_environments(('main', 'linux', {'shared-lib': '1.0'})), \
                    patch.object(mi, 'published_modules', return_value=['new_lib']), \
                    patch.object(mi, 'simuler_installation', side_effect=[
                        {**moves, 'would_install': list(brings)}, *answers_in_order]):
                self.assertTrue(mi.settle_library_constraints('probe-lib==2.0').get('undone'))
        for undone in (True, False):
            with fake_environments(('main', 'linux', {'shared-lib': '1.0'})), \
                    patch.object(mi, 'simuler_installation', return_value=moves), \
                    patch.object(mi, 'settle_environment_stack', return_value={
                        'ok': False, 'error': late['error'] if undone else 'conflict'}):
                self.assertEqual(undone, bool(mi.settle_library_constraints('probe-lib==2.0').get('undone')))
        self.assertTrue(eb.passing_failure('ConnectTimeoutError(<pip…>)'))
        self.assertFalse(eb.passing_failure('No matching distribution found for probe-lib==2.0'))
        for failing in (lambda *_a, environment='', **_kw: late,
                        lambda *_a, environment='', floors=None, **_kw:
                        moved if not isinstance(_a[0], list) else {'ok': False, 'error': 'ReadTimeoutError'}):
            with fake_environments(('main', 'linux', {'shared-lib': '1.0'}),
                                   ('side', 'linux', {'shared-lib': '2.0'})), \
                    patch.object(mi, 'simuler_installation', side_effect=failing):
                answer = mi.environment_answer('probe-lib==2.0', {})
            self.assertEqual((False, True, True), (answer['new'], bool(answer.get('refusal')),
                                                   answer.get('undone')), answer)

    def test_the_closest_existing_environment_is_tried_first_and_what_works_there_keeps_working(self):
        """The nearest is the one where the least stops working, then moves ; one where a library
        DECLARED there would break is set aside, named. Declared last, `near` is still tried first."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        resolved = {'ok': True, 'would_install': [], 'retrogradations': [
            {'paquet': 'shared-lib', 'installee': '1.0', 'deviendrait': '3.0'}], 'resolved': {
            'probe-lib': {'name': 'probe-lib', 'version': '2.0', 'requirements': ['shared-lib>=3']},
            'shared-lib': {'name': 'shared-lib', 'version': '3.0', 'requirements': []}}}

        def simulate(spec, floors=None, **_kw):
            return {'ok': False, 'error': 'no newer user-lib'} if floors else resolved
        held = {'shared-lib': '1.0', 'user-lib': ('1.0', ['shared-lib<2'])}
        Library.objects.create(key='user-lib', name='user-lib', pip_spec='user-lib==1.0',
                               environment_specs={'held': 'user-lib==1.0'}, is_allowed=True)
        tried = []

        def trial(name, stack):
            tried.append(name)
            return {'ok': name == 'far', 'error': 'broken import'}
        with fake_environments(('main', 'linux', {'shared-lib': '1.0'}), ('held', 'linux', held),
                               ('far', 'linux', held), ('near', 'linux', {'shared-lib': '1.0'})), \
                patch.object(mi, 'simuler_installation', side_effect=simulate), \
                patch.object(eb, 'try_stack', side_effect=trial):
            answer = mi.environment_answer('probe-lib==2.0', {})
        self.assertEqual(['near', 'far'], tried, 'the closest first ; the one that would break never')
        self.assertEqual(('far', False), (answer['environment'], answer['new']))
        self.assertIn('user-lib', answer['note'], 'what stops working there is said')
        self.assertEqual({'held', 'near'}, set(answer['discarded']))
        self.assertIn('user-lib', answer['discarded']['held'])
        self.assertIn('broken import', answer['discarded']['near'])
        # One that could not be tried does not stop the others ; alone left, it stops a NEW one.
        for far, expected in ((True, ('far', False, None)), (False, ('near', False, 'busy'))):
            with self.subTest(far=far), \
                    fake_environments(('main', 'linux', {'shared-lib': '1.0'}), ('far', 'linux', held),
                                      ('near', 'linux', {'shared-lib': '1.0'})), \
                    patch.object(mi, 'simuler_installation', side_effect=simulate), \
                    patch.object(eb, 'try_stack', side_effect=lambda name, _stack: (
                        {'ok': False, 'error': 'busy', 'undone': True} if name == 'near'
                        else {'ok': far, 'error': 'broken import'})):
                answer = mi.environment_answer('probe-lib==2.0', {})
            self.assertEqual(expected, (answer['environment'], answer['new'], answer.get('refusal')))

    def test_a_stack_is_tried_over_the_venv_and_leaves_nothing(self):
        """`try_stack`: the packages go to a throwaway folder read over the venv — pip never writes in
        the environment —, the probe imports what is declared there, what the stack brings and the
        backends of its models ; its failure is the answer, and the folder is gone."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        Library.objects.create(key='user-lib', name='user-lib', pip_spec='user-lib==1.0',
                               environment_specs={'side': 'user-lib==1.0'}, is_allowed=True)
        folders = []

        def pip(python, specs, *, no_deps=False, constraints=None, timeout=0, options=(), bound=False):
            folders.append(Path(options[options.index('--target') + 1]))
            info = folders[-1] / 'new_lib-3.0.dist-info'
            info.mkdir()
            (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: new-lib\nVersion: 3.0\n')
            (info / 'top_level.txt').write_text('new_lib\n_private\n')
            self.assertEqual((['new-lib==3.0'], True, True), (specs, no_deps, bound))
            return {'ok': True, 'written': [], 'error': ''}
        probe = {'ok': False, 'failed': {'user_lib': 'ImportError: x'}, 'outside': {}, 'error': 'red'}
        fine = {'ok': True, 'failed': {}, 'outside': {}}
        with fake_environments(('main', 'linux', {}), ('side', 'linux', {'user-lib': '1.0'})) as root, \
                patch.object(mi, 'run_pip_install', side_effect=pip) as laid, \
                patch.object(eb, 'probe_environment', side_effect=[probe, fine]) as probed:
            top = next((root / 'venvs' / 'side').glob('lib/python3.12/site-packages/user_lib-*'))
            (top / 'top_level.txt').write_text('user_lib\n')
            red = eb.try_stack('side', ['new-lib==3.0'])
            loose = eb.try_stack('side', ['new-lib'])
        self.assertFalse(red['ok'])
        self.assertIn('user_lib', red['error'])
        self.assertEqual({'user_lib', 'new_lib'}, set(probed.call_args_list[0].args[1]))
        self.assertEqual(str(folders[0]), probed.call_args_list[0].kwargs['overlay'])
        self.assertFalse(folders[0].exists(), 'the trial leaves nothing')
        self.assertFalse(loose['ok'], 'the locks of the route hold for a trial too')
        self.assertEqual(1, laid.call_count)
        # What the environment could not import WITHOUT the stack is not its doing.
        for before, ok in ((probe, True), (fine, False)):
            with fake_environments(('main', 'linux', {}), ('side', 'linux', {'user-lib': '1.0'})), \
                    patch.object(mi, 'run_pip_install', side_effect=pip), \
                    patch.object(eb, 'probe_environment', side_effect=[probe, before]) as probed:
                self.assertEqual(ok, eb.try_stack('side', ['new-lib==3.0'])['ok'])
            self.assertFalse(probed.call_args.kwargs.get('overlay'), 'the witness reads the venv alone')
        # A package the environment holds already, one of whose modules never imported there ; and a trial
        # that could not take place says so : it is no answer about the stack.
        broken = {'ok': False, 'failed': {'new_lib': 'ImportError: old'}, 'outside': {}, 'error': 'red'}
        silent = {'ok': False, 'error': 'django does not start'}
        for probes, laid, expected in (
                ([broken, broken], pip, (True, None)), ([broken, silent], pip, (False, True)),
                ([silent, silent], pip, (False, True)), ([silent, fine], pip, (False, None)),
                ([{'ok': False, 'error': 'TimeoutExpired: probe'}, fine], pip, (False, True)),
                ([], [{'ok': False, 'error': 'ReadTimeoutError'}], (False, True)),
                ([], [{'ok': False, 'error': 'no matching distribution'}], (False, None)),
                ([], [OSError('disk')], (False, True))):
            with self.subTest(expected=expected, probes=probes), \
                    fake_environments(('main', 'linux', {}), ('side', 'linux', {'user-lib': '1.0',
                                                                               'new-lib': '2.0'})) as root, \
                    patch.object(mi, 'run_pip_install', side_effect=laid), \
                    patch.object(eb, 'probe_environment', side_effect=probes) as probed:
                top = next((root / 'venvs' / 'side').glob('lib/python3.12/site-packages/new_lib-*'))
                (top / 'top_level.txt').write_text('new_lib\n')
                tried = eb.try_stack('side', ['new-lib==3.0'])
                self.assertEqual(expected, (tried['ok'], tried.get('undone')), tried)
                if probes:
                    self.assertIn('new_lib', probed.call_args.args[1], 'the witness reads what is there')

    # ── The STACK of an environment (2026-12-07): measured to a fixed point ───────────────────
    #: The reference: `diff` wants a hub, `tr` refuses a hub 1.x, `qt` is pinned to `tr` 4.0 —
    #: and `diff` already breaks `oldpin` there, as the real reference breaks dozens: not new.
    STACK_MAIN = {'diff': ('0.3', ['hub>=0.5', 'oldpin==1']), 'hub': '0.9', 'oldpin': '2.0',
                  'tr': ('4.0', ['hub<1']), 'qt': ('1.0', ['tr==4.0'])}

    @staticmethod
    def _stack_pip(specs, constraints=None, environment='', floors=None, **_kw):
        """A stand-in pip: `diff==0.4` brings hub 1.3 ; `tr` moves forward only when asked (a
        floor, or its pin) ; no `qt` newer than 1.0 exists."""
        floors = {k.lower(): v for k, v in (floors or {}).items()}
        if 'qt' in floors:
            return {'ok': False, 'error': 'ResolutionImpossible: no qt>1.0'}
        resolved = {'diff': {'name': 'diff', 'version': '0.4',
                             'requirements': ['hub>=1', 'oldpin==1']},
                    'hub': {'name': 'hub', 'version': '1.3', 'requirements': []}}
        if 'tr' in floors or 'tr==5.0' in specs:
            resolved['tr'] = {'name': 'tr', 'version': '5.0', 'requirements': ['hub>=1']}
        return {'ok': True, 'resolved': resolved, 'would_install': [], 'retrogradations': []}

    def _stack(self, needed=()):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import model_installer as mi
        with fake_environments(('main', 'linux', self.STACK_MAIN)), \
                patch.object(mi, 'simuler_installation', side_effect=self._stack_pip):
            return mi.settle_environment_stack(['diff==0.4'], needed=needed, environment='flux')

    def test_a_rupture_outside_what_must_work_there_is_accepted_and_said(self):
        """Nothing that must work in the environment needs `tr`: its rupture is accepted and
        named, it stays served by the reference — the stack is what the request moves."""
        stack = self._stack()
        self.assertTrue(stack['ok'], stack)
        self.assertEqual(['diff==0.4', 'hub==1.3'], stack['stack'])
        self.assertEqual(['tr'], [r['distribution'] for r in stack['accepted']])
        self.assertEqual([], stack['advanced'])

    def test_a_rupture_of_what_must_work_there_moves_it_forward_and_the_stack_settles(self):
        """`tr` must work there (a model needs it): it moves forward with the stack, and the
        rupture it causes to `qt` — outside — is accepted. Counter-proof of the previous test."""
        stack = self._stack(needed=['tr'])
        self.assertTrue(stack['ok'], stack)
        self.assertEqual(['diff==0.4', 'hub==1.3', 'tr==5.0'], stack['stack'])
        self.assertEqual([('tr', '5.0')],
                         [(a['distribution'], a['version']) for a in stack['advanced']])
        self.assertIn('hub<1', stack['advanced'][0]['because'])
        self.assertEqual(['qt'], [r['distribution'] for r in stack['accepted']])

    def test_a_rupture_that_nothing_newer_resolves_stops_the_stack_saying_why(self):
        """`qt` must work there and no newer `qt` accepts `tr` 5.0: the stack is refused, named."""
        stack = self._stack(needed=['qt'])
        self.assertFalse(stack['ok'])
        self.assertIn('qt', stack['error'])
        self.assertEqual([], stack['stack'])

    def test_a_constraint_that_resolves_keeps_the_library_in_the_reference(self):
        """Counter-proof: when pins resolve, no environment is proposed."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import model_installer as mi
        moved = {'ok': True, 'would_install': ['probe-lib-2.0', 'shared-lib-3.0'],
                 'retrogradations': [{'paquet': 'shared-lib', 'installee': '1.0',
                                      'deviendrait': '3.0'}]}
        pinned = {'ok': True, 'would_install': ['probe-lib-2.0'], 'retrogradations': []}
        with fake_environments(('main', 'linux', {'shared-lib': '1.0'})), \
                patch.object(mi, 'simuler_installation',
                             side_effect=lambda spec, constraints=None, **_kw:
                             pinned if constraints else moved):
            settled = mi.settle_library_constraints('probe-lib==2.0')
        self.assertEqual({'pip': ['shared-lib==1.0']}, settled['constraints'])
        self.assertNotIn('environment', settled)


class EnvironmentBuildTest(TestCase):
    """Multi-venv, step 5 (2026-12-06): installing a library into a declared environment that is
    not built yet BUILDS its venv — the reference photographed by hard links (nothing copied, the
    reference never written), its scripts pointed at the new python, the libraries declared there
    installed with the torch/CUDA stack frozen, patches replayed, a positive probe; a failure
    leaves nothing. Real links on throwaway venvs; `venv`, pip and the probe are stand-ins."""

    def setUp(self):
        if os.name == 'nt':
            self.skipTest('a Linux environment is built from WSL only')

    def _reference(self, root):
        """What the throwaway reference carries besides its metadata: a module, a script that
        runs its python, a binary."""
        main = root / 'venvs' / 'main'
        site = main / 'lib' / 'python3.12' / 'site-packages'
        (site / 'probe_lib').mkdir()
        (site / 'probe_lib' / '__init__.py').write_text('VERSION = 1\n', encoding='utf-8')
        torch = next(site.glob('torch-*.dist-info')) / 'METADATA'
        torch.write_text(torch.read_text(encoding='utf-8')
                         + 'Requires-Dist: nvidia-nccl-cu12==2.27.5\nRequires-Dist: filelock\n',
                         encoding='utf-8')
        (main / 'bin' / 'probe-cli').write_text(f'#!{main}/bin/python\nprint(1)\n', encoding='utf-8')
        # pip's trampoline for a python path longer than a shebang allows.
        (main / 'bin' / 'long-cli').write_text(
            f"#!/bin/sh\n'''exec' \"{main}/bin/python\" \"$0\" \"$@\"\n' '''\nprint(1)\n",
            encoding='utf-8')
        (main / 'bin' / 'ninja').write_bytes(b'\x7fELF binary')
        return main, site

    def _stand_ins(self, root, probe=None, resolved=None):
        """`python -m venv` lays out the new venv ; pip writes the declared version ; the probe
        answers `probe` ; the simulation resolves `resolved` (the library alone by default)."""
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        new_site = root / 'venvs' / 'flux' / 'lib' / 'python3.12' / 'site-packages'

        def run(argv, **_kw):
            if argv[1:3] == ['-m', 'venv']:
                venv = Path(argv[-1])
                (venv / 'bin').mkdir(parents=True, exist_ok=True)
                (venv / 'bin' / 'python').write_text('')
                new_site.mkdir(parents=True, exist_ok=True)
            return SimpleNamespace(returncode=0, stdout='', stderr='')

        def pip(python, specs, **_kw):
            for old in new_site.glob('probe_lib-1.0.dist-info'):
                for item in old.iterdir():
                    item.unlink()                   # pip removes before it writes
                old.rmdir()
            info = new_site / 'probe_lib-2.0.dist-info'
            info.mkdir(exist_ok=True)
            (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: probe-lib\nVersion: 2.0\n',
                                           encoding='utf-8')
            return {'ok': True, 'written': ['probe-lib-2.0'], 'error': ''}
        resolved = resolved or {'probe-lib': ('2.0', [])}
        quiet = {'ok': True, 'would_install': [f'{k}-{v}' for k, (v, _r) in resolved.items()],
                 'retrogradations': [],
                 'resolved': {k: {'name': k, 'version': v, 'requirements': r}
                              for k, (v, r) in resolved.items()}}
        return [patch.object(eb.subprocess, 'run', side_effect=run),
                patch.object(mi, 'run_pip_install', side_effect=pip),
                patch.object(mi, 'simuler_installation', return_value=quiet),
                patch.object(mi, '_replay_patches', return_value={'ok': True}),
                patch.object(eb, 'probe_environment',
                             return_value=probe or {'ok': True, 'failed': {}, 'outside': {}})]

    def _library_in_flux(self):
        return Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                      environment_specs={'flux': 'probe-lib==2.0'}, is_allowed=True)

    def test_installing_into_an_unbuilt_environment_builds_it_from_hard_links(self):
        import contextlib
        from wama.common.tests.helpers import fake_environments
        from wama.common.utils.service_supervision import environment_built
        from wama.model_manager.models import InstallEvent
        lib = self._library_in_flux()
        dists = {'probe-lib': '1.0', 'torch': '2.9.1+cu128', 'nvidia-nccl-cu12': '2.27.5',
                 'filelock': '3.0'}
        with fake_environments(('main', 'linux', dists), ('flux', 'missing', {})) as root, \
                contextlib.ExitStack() as stack:
            main, site = self._reference(root)
            mocks = [stack.enter_context(p) for p in self._stand_ins(root)]
            plan = install_library('probe-lib', environment='flux')
            res = install_library('probe-lib', apply=True, environment='flux', via='cli')
            flux = root / 'venvs' / 'flux'
            new_site = flux / 'lib' / 'python3.12' / 'site-packages'
            same = os.stat(site / 'probe_lib' / '__init__.py').st_ino == \
                os.stat(new_site / 'probe_lib' / '__init__.py').st_ino
            script = (flux / 'bin' / 'probe-cli').read_text(encoding='utf-8')
            trampoline = (flux / 'bin' / 'long-cli').read_text(encoding='utf-8')
            reference_script = (main / 'bin' / 'probe-cli').read_text(encoding='utf-8')
            ninja_linked = os.stat(main / 'bin' / 'ninja').st_ino == os.stat(flux / 'bin' / 'ninja').st_ino
            reference_kept = (site / 'probe_lib-1.0.dist-info' / 'METADATA').exists()
            built = environment_built('flux')
            pip_constraints = mocks[1].call_args.kwargs['constraints']
        self.assertEqual(['nvidia-nccl-cu12==2.27.5', 'torch==2.9.1+cu128'],
                         plan['plan']['build']['frozen'],
                         'torch and what it pins exactly — never filelock, which it does not pin')
        self.assertEqual((['probe-lib 1.0 → 2.0'], [], []),
                         (plan['plan']['build']['moved'], plan['plan']['build']['undeclared'],
                          plan['plan']['build']['ruptures']),
                         'what the whole build command would write that differs from the reference')
        self.assertTrue(res['ok'], res)
        self.assertTrue(same, 'the photo is a hard link, not a copy')
        self.assertTrue(script.startswith(f'#!{flux}/bin/python'), script)
        self.assertIn(f'"{flux}/bin/python"', trampoline)
        self.assertTrue(reference_script.startswith(f'#!{main}/bin/python'))
        self.assertTrue(ninja_linked)
        self.assertTrue(reference_kept, 'replacing a distribution in the new venv keeps the reference')
        self.assertTrue(built)
        self.assertEqual(['nvidia-nccl-cu12==2.27.5', 'torch==2.9.1+cu128', 'probe-lib==2.0'], pip_constraints,
                         'the frozen stack, then the measured one')
        mocks[3].assert_called_once_with('flux')
        lib.refresh_from_db()
        self.assertEqual({'flux': '2.0'}, lib.installed_versions)
        event = InstallEvent.objects.get(key='probe-lib')
        self.assertEqual(('flux', 1), (event.detail['environment'], event.detail['built']['moved']))

    def test_a_build_that_fails_its_probe_leaves_nothing_and_the_environment_unbuilt(self):
        import contextlib
        from wama.common.tests.helpers import fake_environments
        from wama.common.utils.service_supervision import environment_built
        self._library_in_flux()
        failed = {'ok': False, 'failed': {'probe_lib': 'ImportError: x'}, 'outside': {},
                  'error': 'des librairies ne s’importent pas depuis ce venv'}
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'torch': '2.9.1+cu128'}),
                               ('flux', 'missing', {})) as root, contextlib.ExitStack() as stack:
            main, site = self._reference(root)
            for p in self._stand_ins(root, probe=failed):
                stack.enter_context(p)
            res = install_library('probe-lib', apply=True, environment='flux')
            left = (root / 'venvs' / 'flux').exists()
            reference_intact = (site / 'probe_lib' / '__init__.py').read_text(encoding='utf-8')
            built = environment_built('flux')
        self.assertFalse(res['ok'])
        self.assertEqual('probe', res['build']['step'])
        self.assertIn('probe_lib', res['error'])
        self.assertFalse(left, 'what the build laid is removed')
        self.assertEqual('VERSION = 1\n', reference_intact)
        self.assertFalse(built)

    def test_a_build_probes_the_backends_of_the_models_that_will_run_there(self):
        """Step 3 (2026-12-07): the models whose first environment will be this one (the
        reference tried first, `environment_models`) say what must import there — their backend
        module and its `REQUIRED_PACKAGES` (peft broken by a new transformers is not seen by
        importing the declared libraries alone)."""
        import contextlib
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.common.services import environment_runner
        from wama.common.tests.helpers import fake_environments
        self._library_in_flux()
        backend = type('FarBackend', (), {'REQUIRED_PACKAGES': ['probe_lib', 'peft_like'],
                                          '__module__': 'wama.reader.backends.far_backend'})
        served = [(SimpleNamespace(model_key='huggingface:org/far'), backend)]
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'torch': '2.9.1+cu128'}),
                               ('flux', 'missing', {})) as root, contextlib.ExitStack() as stack:
            self._reference(root)
            mocks = [stack.enter_context(p) for p in self._stand_ins(root)]
            models = stack.enter_context(patch.object(environment_runner, 'environment_models',
                                                      return_value=served))
            res = install_library('probe-lib', apply=True, environment='flux')
        self.assertTrue(res['ok'], res)
        self.assertEqual((('flux', ['main', 'flux']), {}), models.call_args)
        self.assertEqual(['huggingface:org/far'], res['plan']['build']['models'])
        probe = mocks[-1].call_args
        code = set(probe.kwargs['code'])
        self.assertLessEqual({'wama.reader.backends.far_backend', 'peft_like'}, code)
        self.assertFalse(code & set(probe.args[1]), 'a declared library is probed once, as a library')
        self.assertIn('probe_lib', code | set(probe.args[1]))

    def test_a_build_installs_each_library_with_its_own_pip_options(self):
        """`constraints.pip` and `no_deps` of every library (`library_pip_options`), as in the
        reference venv: its constraints bound the whole resolution with the frozen stack, a
        `no_deps` library goes in its own call without dependencies."""
        import contextlib
        from django.core.cache import cache
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.environment_builder import BUILD_LOCK_PREFIX
        lib = self._library_in_flux()
        lib.constraints = {'pip': ['filelock==3.0'], 'no_deps': True}
        lib.save(update_fields=['constraints'])
        Library.objects.create(key='other-lib', name='other-lib', pip_spec='other-lib==1.0',
                               environment_specs={'flux': 'other-lib==1.0'}, is_allowed=True)
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'torch': '2.9.1+cu128'}),
                               ('flux', 'missing', {})) as root, contextlib.ExitStack() as stack:
            self._reference(root)
            mocks = [stack.enter_context(p) for p in self._stand_ins(root)]
            plan = install_library('probe-lib', environment='flux')
            res = install_library('probe-lib', apply=True, environment='flux')
            calls = [(c.args[1], c.kwargs['no_deps'], c.kwargs['constraints'])
                     for c in mocks[1].call_args_list]
            simulated = [(c.args[0], c.kwargs.get('constraints'), c.kwargs.get('no_deps'))
                         for c in mocks[2].call_args_list]
            released = cache.get(BUILD_LOCK_PREFIX + 'flux') is None
        self.assertTrue(res['ok'], res)
        pins = ['filelock==3.0', 'torch==2.9.1+cu128']
        # The measured stack bounds the real command too : a release published since was never tried.
        bounds = pins + plan['plan']['build']['stack']
        self.assertIn('probe-lib==2.0', bounds)
        self.assertEqual([(['other-lib==1.0'], False, bounds), (['probe-lib==2.0'], True, bounds)], calls)
        self.assertEqual([(['other-lib==1.0'], pins, False), (['probe-lib==2.0'], pins, True)],
                         simulated[:2], 'the plan simulates the very commands the build runs')
        self.assertIn('probe-lib', plan['plan']['build']['libraries'])
        self.assertTrue(released, 'the build lock falls when the build ends')

    def test_a_build_that_would_write_an_undeclared_version_is_refused_before_anything(self):
        """The whole build command moves `filelock` too, and no library declares it in `flux`:
        refused before a link is laid — what an administrator validates is what is built.
        Counter-proof: once `filelock` declares itself there, the plan carries no refusal."""
        import contextlib
        from wama.common.tests.helpers import fake_environments
        self._library_in_flux()
        dists = {'probe-lib': '1.0', 'torch': '2.9.1+cu128', 'filelock': '3.0'}
        moves = {'probe-lib': ('2.0', []), 'filelock': ('3.1', [])}
        with fake_environments(('main', 'linux', dists), ('flux', 'missing', {})) as root, \
                contextlib.ExitStack() as stack:
            self._reference(root)
            mocks = [stack.enter_context(p) for p in self._stand_ins(root, resolved=moves)]
            refused = install_library('probe-lib', apply=True, environment='flux')
            laid = (root / 'venvs' / 'flux').exists()
            Library.objects.create(key='filelock', name='filelock', pip_spec='filelock==3.0',
                                   environment_specs={'flux': 'filelock==3.1'}, is_allowed=True)
            accepted = install_library('probe-lib', environment='flux')
        self.assertFalse(refused['ok'])
        self.assertIn('filelock==3.1', refused['error'])
        self.assertFalse(laid, 'nothing is laid')
        mocks[1].assert_not_called()
        self.assertEqual(('', []), (accepted['plan']['build']['refusal'],
                                    accepted['plan']['build']['undeclared']))

    def test_a_build_keeps_the_locks_of_the_route_and_runs_once_per_environment(self):
        """Every spec the build installs passes the same locks as any install (PyPI by name, exact
        pin) — `run_pip_install` leaves them to its caller —, and a second build of the same
        environment, asked while the first runs, leaves it alone."""
        import contextlib
        from django.core.cache import cache
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.environment_builder import (BUILD_LOCK_PREFIX,
                                                                     build_refusal)
        self._library_in_flux()
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'torch': '2.9.1+cu128'}),
                               ('flux', 'missing', {})) as root, contextlib.ExitStack() as stack:
            self._reference(root)
            mocks = [stack.enter_context(p) for p in self._stand_ins(root)]
            cache.set(BUILD_LOCK_PREFIX + 'flux', True)
            try:
                running = build_refusal('flux')
                during = install_library('probe-lib', apply=True, environment='flux')
            finally:
                cache.delete(BUILD_LOCK_PREFIX + 'flux')
            Library.objects.create(key='loose-lib', name='loose-lib', pip_spec='loose-lib==1.0',
                                   environment_specs={'flux': 'git+https://example.org/loose'},
                                   is_allowed=True)
            locked = install_library('probe-lib', apply=True, environment='flux')
            created = (root / 'venvs' / 'flux').exists()
        from wama.model_manager.models import InstallEvent
        self.assertIn('en cours de construction', running)
        self.assertFalse(during['ok'])
        self.assertIn('en cours de construction', during['error'])
        self.assertFalse(InstallEvent.objects.filter(key='probe-lib').exists(),
                         'nothing ran, nothing is journaled')
        self.assertIn('loose-lib', locked['error'])
        self.assertFalse(locked['ok'])
        self.assertFalse(created, 'nothing is laid before the locks pass')
        mocks[1].assert_not_called()

    def test_the_probe_runs_in_the_venv_and_says_what_comes_from_elsewhere(self):
        """`probe_environment` reads what the environment's python answers: a module read outside
        the venv — a sibling folder whose name only STARTS like it included — and a probe that ran
        in another prefix both fail. The python is a stand-in that runs the real probe script
        without Django (its `django.setup` is the real trial's, 440 s)."""
        import stat
        import sys
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import environment_builder as eb
        with fake_environments(('main', 'linux', {}), ('flux', 'missing', {})) as root:
            flux = root / 'venvs' / 'flux'
            (flux / 'bin').mkdir(parents=True)
            for folder, name in ((flux, 'inside_mod'), (root / 'venvs' / 'flux_2', 'sibling_mod')):
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f'{name}.py').write_text('', encoding='utf-8')
            stub = root / 'django'
            stub.mkdir()
            (stub / '__init__.py').write_text('def setup():\n    pass\n', encoding='utf-8')
            python = flux / 'bin' / 'python'
            python.write_text(
                '#!/bin/sh\n'
                f'PYTHONPATH="$PYTHONPATH:{flux}:{root / "venvs" / "flux_2"}:{root}" exec "{sys.executable}" '
                f'-c "import sys; sys.prefix = \'{flux}\'; code = sys.argv.pop(1); exec(code)" '
                '"$2" "$3" "$4" "$5"\n',
                encoding='utf-8')
            python.chmod(python.stat().st_mode | stat.S_IEXEC)
            probe_script = eb.PROBE
            fine = eb.probe_environment('flux', ['inside_mod'])
            sibling = eb.probe_environment('flux', ['inside_mod', 'sibling_mod'])
            missing = eb.probe_environment('flux', ['no_such_mod'])
            # WAMA's own code (a backend module) is judged by its IMPORT only: read outside the
            # venv it passes, broken it fails.
            served = eb.probe_environment('flux', ['inside_mod'], code=['sibling_mod'])
            broken = eb.probe_environment('flux', ['inside_mod'], code=['no_such_backend'])
            # A folder read over the venv (`try_stack`) : its modules count as the venv's, no other.
            trial = root / 'trial'
            trial.mkdir()
            (trial / 'trial_mod.py').write_text('', encoding='utf-8')
            over = eb.probe_environment('flux', ['inside_mod', 'trial_mod'], overlay=str(trial))
            without = eb.probe_environment('flux', ['inside_mod', 'trial_mod'])
            still = eb.probe_environment('flux', ['sibling_mod'], overlay=str(trial))
        self.assertIn('django.setup()', probe_script)
        self.assertTrue(fine['ok'], fine)
        self.assertFalse(sibling['ok'])
        self.assertEqual(['sibling_mod'], list(sibling['outside']))
        self.assertEqual(['no_such_mod'], list(missing['failed']))
        self.assertTrue(served['ok'], served)
        self.assertEqual(['no_such_backend'], list(broken['failed']))
        self.assertTrue(over['ok'], over)
        self.assertEqual(['trial_mod'], list(without['failed']))
        self.assertEqual(['sibling_mod'], list(still['outside']))

    # ── An environment ALREADY built is brought up to date in one block (2026-12-29) ─────────
    def _update(self, *, probe=None, trial=None, side=None, resolved=None, apply=True, waiting=('dep',),
                needs=(), meanwhile=None, inside=None, resting=None):
        """`probe-lib` 2.0 asked in `side`, built with 1.0, where it moves `dep` and brings `extra` —
        both declared there, not allowed yet. `meanwhile()` runs between the plan and the lock,
        `inside(answer)` before the throwaway venvs leave. Returns (answer, steps of the gestures)."""
        import contextlib
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.common.utils import service_supervision
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        steps = []
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                               environment_specs={'side': 'probe-lib==2.0'}, is_allowed=True)
        for key in waiting:
            Library.objects.create(key=key, name=key, pip_spec=f'{key}==2.0',
                                   environment_specs={'side': f'{key}==2.0'})
        resolved = resolved or {'probe-lib': ('2.0', ['dep>=2']), 'dep': ('2.0', [])}
        moving = {'ok': True, 'would_install': [], 'retrogradations': [
            {'paquet': 'dep', 'installee': '1.0', 'deviendrait': '2.0'}],
            'resolved': {k: {'name': k, 'version': v, 'requirements': r}
                         for k, (v, r) in resolved.items()}}

        def pip(python, specs, *, no_deps=False, constraints=(), options=(), bound=False, **_kw):
            self.assertTrue(bound, 'what is put back after a kill stops with its worker')
            steps.append(('pip', sorted(specs), no_deps))
            self.pip_calls.append((set(constraints or ()), list(options)))
            return {'ok': True, 'written': [s.replace('==', '-') for s in specs], 'error': ''}
        self.pip_calls, self.rest_states, taken, real_lock = [], [], [], eb.environment_written

        def lock(environment, **kw):
            taken.append(environment)
            if meanwhile and len(taken) == 2:           # the first one is the ordinary installation's
                meanwhile()
            return real_lock(environment, **kw)

        def run(argv, **_kw):
            steps.append(('uninstall', argv[argv.index('-y') + 1:]))
            return SimpleNamespace(returncode=0, stdout='', stderr='')

        def tried(environment, stack, locked=False):
            steps.append(('trial', sorted(stack)))
            return trial or {'ok': True, 'error': ''}

        def probed(*_a, **_kw):
            steps.append(('probe',))
            return probe or {'ok': True, 'failed': {}, 'outside': {}}

        @contextlib.contextmanager
        def rest(service, say=None, before=None):
            if resting:
                raise resting
            steps.append(('rest', service))
            self.rest_states.append(before)
            try:
                yield True
            finally:                                    # what the real one does
                steps.append(('left off' if service_supervision.half_written('side') else 'restart', service))
        versions = {'probe-lib': '2.0', 'dep': '2.0', 'extra': '2.0'}
        with fake_environments(('main', 'linux', {'probe-lib': '1.0'}),
                               ('side', 'linux', side or {'probe-lib': '1.0', 'dep': '1.0'})), \
                patch.object(mi, 'simuler_installation', return_value=moving), \
                patch.object(mi, 'run_pip_install', side_effect=pip), \
                patch.object(mi, 'environment_needs', return_value=list(needs)), \
                patch.object(mi, 'probe_compiled', return_value=''), \
                patch.object(mi, '_replay_patches', return_value={'ok': True}), \
                patch.object(eb.subprocess, 'run', side_effect=run), \
                patch.object(eb, 'environment_written', side_effect=lock), \
                patch.object(eb, 'try_stack', side_effect=tried), \
                patch.object(eb, 'probe_environment', side_effect=probed), \
                patch.object(service_supervision, 'service_at_rest', rest), \
                patch('wama.common.services.library_index.environment_version',
                      side_effect=lambda dist, environment='': versions.get(dist)
                      if environment == 'side' and ('probe',) in steps else '1.0'):
            try:
                answer = install_library('probe-lib', apply=apply, environment='side')
            except SystemExit as stop:                  # a worker being stopped
                answer = stop
            if inside:
                inside(answer)
        return answer, steps

    def test_an_installation_that_moves_packages_of_a_side_environment_updates_it_whole(self):
        """It was refused (« déplacerait des paquets ») though the stack had been measured and
        validated for that very environment. One command, tried first, the service at rest while the
        venv is written ; what the validated stack draws is allowed by the request."""
        plan, seen = self._update(apply=False)
        self.assertEqual((True, '', ['dep'], []), (
            plan['ok'], plan['plan']['update']['refusal'], plan['plan']['update']['granted'], seen))
        self.assertFalse(Library.objects.get(key='dep').is_allowed, 'a plan allows nothing')
        # Validated, not allowed yet : what the plan shows holds the library one asks for.
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        Library.objects.update(is_allowed=False)
        Library.objects.create(key='tied-lib', name='tied-lib', pip_spec='tied-lib==1.0',
                               environment_specs={'side': 'tied-lib==2.0'})

        def simulate(specs, **_kw):
            versions = [s.split('==') for s in ([specs] if isinstance(specs, str) else specs)]
            needs = {'probe-lib': ['dep>=2'], 'tied-lib': ['dep>=2']}
            return {'ok': True, 'resolved': {n: {'name': n, 'version': v, 'requirements': needs.get(n, [])}
                                             for n, v in [*versions, ('dep', '2.0')]}}
        with fake_environments(('main', 'linux', {}), ('side', 'linux', {
                'probe-lib': '1.0', 'dep': '1.0', 'tied-lib': ('1.0', ['dep<2'])})), \
                patch.object(mi, 'environment_needs', return_value=[]), \
                patch.object(mi, 'simuler_installation', side_effect=simulate):
            plan = eb.update_plan('side', asked='probe-lib')
        self.assertEqual(('', ['probe-lib', 'dep', 'tied-lib'], []),
                         (plan['refusal'], plan['granted'], plan['ruptures']),
                         'and the one the stack moved forward, that nothing draws')
        Library.objects.all().delete()
        done, seen = self._update()
        self.assertTrue(done['ok'], done)
        stack = ['dep==2.0', 'probe-lib==2.0']
        self.assertEqual([('trial', stack), ('rest', 'environment_side'), ('pip', stack, False),
                          ('probe',), ('restart', 'environment_side')], seen)
        rows = {lib.key: (lib.is_allowed, lib.installed_versions) for lib in Library.objects.all()}
        self.assertEqual({'probe-lib': (True, {'side': '2.0'}), 'dep': (True, {'side': '2.0'})}, rows)
        self.assertLessEqual(set(stack), self.pip_calls[0][0], 'nothing but the stack that was tried')

    def test_the_plan_is_measured_again_when_the_environment_changed_before_the_lock(self):
        done, seen = self._update(meanwhile=lambda: Library.objects.filter(key='dep').delete())
        self.assertFalse(done['ok'])
        self.assertIn('dep==2.0', done['error'], 'nobody declares it there any more')
        self.assertEqual([], seen, 'neither the trial, nor the service, nor pip')

    def test_an_update_killed_on_the_way_is_undone_when_a_worker_starts_again(self):
        """2026-12-29 : the versions of before lived in the memory of the worker. Killed, the venv stayed half
        written and said « built », its service off for good. The mark carries them : what needs the
        environment waits, nothing else writes there, and a starting worker puts everything back."""
        from unittest.mock import patch
        from wama.common.services.environment_runner import _restart_stuck, awaited_environment, run_glue
        from wama.common.utils import service_supervision as supervision
        from wama.common.utils.task_skeleton import ServiceNotReady
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        from wama.model_manager.tasks import recover_updates_task
        state = {'held': False, 'asked': True}
        seen = {}

        def after(answer):
            seen['stopped'] = isinstance(answer, SystemExit)
            seen['marked'] = supervision.interrupted_updates()
            with self.assertRaises(ServiceNotReady):
                run_glue('side', print, None, SimpleNamespace(model_key='a:model'))
            seen['trial'] = trial_of('side', ['dep==2.0'])
            seen['install'] = mi.pip_install_packages(['dep==1.0'], environment='side')['error']
            seen['service'] = supervision.control_service('environment_side', 'start')
            seen['row'] = awaited_environment(object())
            self.pip_calls.clear()
            with patch('wama.common.utils.notifications.notify_admins') as notice, \
                    patch.object(supervision, 'place_order', return_value=(True, '')) as order:
                with eb.environment_written('side', recovering=True):
                    self.assertEqual({}, recover_updates_task(), 'a living update is left alone')
                with patch.object(mi, '_replay_patches', return_value={'ok': False, 'tail': 'a patch lost'}):
                    self.assertIn('a patch lost', recover_updates_task()['side'])
                seen['still'] = supervision.interrupted_updates()
                _restart_stuck('environment_side', 'a job')
                seen['done'] = recover_updates_task()
                seen['notices'], seen['orders'] = notice.call_count, order.call_args_list
            seen['left'] = supervision.interrupted_updates()
        from types import SimpleNamespace
        trial_of = eb.try_stack
        with patch.object(eb, '_note_laid', side_effect=SystemExit), \
                patch.object(recover_updates_task, 'delay') as asked, \
                patch('wama.common.services.library_index.model_executor', return_value=dict), \
                patch('wama.common.services.library_index.executor_libraries', return_value=['probe-lib']), \
                patch.object(supervision, 'service_state', return_value=state):
            _answer, steps = self._update(inside=after)
        self.assertTrue(seen['stopped'])
        self.assertEqual((['side'], ['side'], []), (seen['marked'], seen['still'], seen['left']))
        self.assertEqual((False, True), (seen['trial']['ok'], seen['trial']['undone']))
        self.assertFalse(seen['service'][0], 'nobody starts a service on a half-written venv')
        self.assertIn("en cours d'écriture", seen['service'][1])
        self.assertIn('interrompue', seen['install'])
        self.assertEqual(({'side': ''}, 2), (seen['done'], seen['notices']))
        self.assertEqual([('environment_side', 'restart')], [c.args for c in seen['orders']],
                         'a stuck job is alive : nothing is written yet under it, its order goes through')
        self.assertEqual('side', seen['row'], 'its task waits there, it is not sent to the reference')
        asked.assert_called_once_with()
        self.assertEqual(['rest', 'left off', 'rest', 'left off', 'rest', 'restart'],
                         [step[0] for step in steps if step[0] in ('rest', 'left off', 'restart')])
        self.assertEqual([state] * 3, self.rest_states, 'the hold of the route is not an administrator\'s')
        self.assertIn(('pip', ['dep==1.0', 'probe-lib==1.0'], True), steps)
        self.assertIn('--force-reinstall', self.pip_calls[-1][1], 'a half-written package says its version')
        # Stopped BEFORE the first write (the service was finishing its work) : nothing to undo.
        Library.objects.all().delete()
        with patch.object(supervision, 'environment_service', return_value='environment_side'):
            self._update(resting=SystemExit, inside=lambda _a: self.assertEqual(
                [], supervision.interrupted_updates()))
        # Stopped once the write has started, then a recovery that is stopped too : the mark stays.
        Library.objects.all().delete()
        with patch.object(eb, '_lay_overrides', side_effect=SystemExit):
            self._update(inside=lambda _a: self.assertEqual(
                (['side'], True), (supervision.interrupted_updates(), supervision.half_written('side'))))
        with patch.object(mi, '_replay_patches') as replayed:
            self.assertEqual('', eb._put_back('side', {}), 'killed before the first write')
        replayed.assert_not_called()

    def test_a_program_that_writes_a_venv_dies_with_the_one_that_waits_for_it(self):
        """A pip that outlives its worker would write under the next one, the lock gone."""
        import time
        from wama.common.utils.process_control import start_ticks
        script = ('import subprocess, sys; from wama.common.utils.process_control import dies_with_us; '
                  'p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"], stdout=2, **%s); '
                  'print(p.pid, flush=True); sys.stdin.read()')
        for bound, survives in (('dies_with_us()', False), ('{}', True)):
            parent = subprocess.Popen([sys.executable, '-c', script % bound], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, text=True, cwd=Path(__file__).resolve().parents[3])
            child = int(parent.stdout.readline())
            born = start_ticks(child)
            self.assertIsNotNone(born)
            parent.kill()
            parent.communicate()
            until = time.monotonic() + (1 if survives else 10)
            while start_ticks(child) == born and time.monotonic() < until:
                time.sleep(0.1)
            self.assertEqual(survives, start_ticks(child) == born, bound)
            if survives:
                os.kill(child, 9)
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.model_manager.services import model_installer as mi
        for bound in (True, False):
            with patch('subprocess.run', return_value=SimpleNamespace(
                    returncode=0, stdout='', stderr='')) as run:
                mi.run_pip_install('python', ['dep==1.0'], bound=bound)
            self.assertEqual(bound, 'preexec_fn' in run.call_args.kwargs, 'only where the write can be undone')

    def test_only_one_gesture_writes_in_an_environment_and_a_dead_one_holds_nothing(self):
        import subprocess as processes
        from django.core.cache import cache
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                               environment_specs={'side': 'probe-lib==1.0'}, is_allowed=True)
        lock = eb.BUILD_LOCK_PREFIX + 'side'
        self.addCleanup(cache.delete, lock)
        with fake_environments(('main', 'linux', {}), ('side', 'linux', {'probe-lib': '1.0'})), \
                patch.object(mi, 'run_pip_install') as pip, \
                patch.object(mi, 'simuler_installation') as simulated, \
                patch.object(processes, 'run') as run:
            with eb.environment_written('side') as busy:
                self.assertEqual('', busy)
                refused = [mi.pip_install_packages(['dep==1.0'], environment='side')['error'],
                           mi.uninstall_library('probe-lib', apply=True, environment='side')['error'],
                           eb.try_stack('side', ['dep==1.0'])['error']]
                with eb.environment_written('main') as reference:
                    self.assertEqual('', reference, 'the reference is never locked')
            for mock in (pip, simulated, run):
                mock.assert_not_called()
            self.assertIsNone(cache.get(lock))
            dead = {'pid': os.getpid(), 'ticks': 1}                 # another process had this number
            cache.set(lock, dead)
            self.assertFalse(eb.written_now('side'))
            taking = f'{eb.BUILD_LOCK_PREFIX}taking:side'
            cache.set(taking, True)
            with eb.environment_written('side') as busy:
                self.assertIn('en cours', busy, 'another one is taking it over')
            self.assertEqual(dead, cache.get(lock))
            cache.delete(taking)
            with eb.environment_written('side') as busy:
                self.assertEqual(('', True), (busy, eb.written_now('side')))
                cache.set(lock, {'pid': 1, 'ticks': 1})             # expired, taken by another one
            self.assertIsNotNone(cache.get(lock), 'only its own lock is given back')
        for error in refused:
            self.assertIn('en cours', error)

    def test_a_package_rewritten_alone_rests_the_service_and_is_patched_under_the_lock(self):
        """2026-12-29 : only the whole update did. A library whose own version changes was rewritten under
        the service that runs it, and a task could enter between pip and the patches."""
        import contextlib
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.common.utils import service_supervision
        from wama.model_manager.services import environment_builder as eb
        from wama.model_manager.services import model_installer as mi
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                               environment_specs={'side': 'probe-lib==1.0'}, is_allowed=True)
        rested, locked = [], []

        @contextlib.contextmanager
        def rest(service, *_a, **_kw):
            rested.append(service)
            yield True

        def replay(_environment=''):
            locked.append(eb.written_now('side'))
            return {'ok': True}
        for installed, expected in (('1.0', 'environment_side'), (None, '')):
            changes = [{'paquet': 'probe-lib', 'installee': '1.0', 'deviendrait': '2.0'}] if installed else []
            with fake_environments(('main', 'linux', {}), ('side', 'linux', {'probe-lib': '1.0'})), \
                    patch.object(mi, 'simuler_installation', return_value={
                        'ok': True, 'would_install': [], 'retrogradations': changes, 'resolved': {}}), \
                    patch.object(mi, 'run_pip_install', return_value={'ok': True, 'written': []}) as pip, \
                    patch.object(mi, '_replay_patches', side_effect=replay), \
                    patch.object(service_supervision, 'service_at_rest', rest):
                done = mi.pip_install_packages(['probe-lib==2.0'], environment='side')
                self.assertEqual((True, {'ok': True}), (done['ok'], done['patches']))
                self.assertEqual(expected, rested.pop())
                self.assertFalse(pip.call_args.kwargs.get('bound'), 'nothing would undo it : it ends alone')
        with fake_environments(('main', 'linux', {}), ('side', 'linux', {'probe-lib': '1.0'})), \
                patch('subprocess.run') as run, \
                patch.object(service_supervision, 'service_at_rest', side_effect=RuntimeError('still working')):
            refused = mi.uninstall_library('probe-lib', apply=True, environment='side')
        run.assert_not_called()
        self.assertIn('still working', refused['error'])
        self.assertEqual([True, True], locked)

    def test_a_failed_trial_writes_nothing_and_a_red_probe_puts_the_versions_back(self):
        refused, seen = self._update(trial={'ok': False, 'error': 'VibeLike breaks'})
        self.assertFalse(refused['ok'])
        self.assertIn('VibeLike breaks', refused['error'])
        self.assertEqual(['trial'], [step[0] for step in seen], 'neither the service nor pip')
        # What the trial saw broken BEFORE the stack does not undo the update either ; anything else does.
        for already, ok in ((['old_mod'], True), ([], False)):
            Library.objects.all().delete()
            done, _seen = self._update(trial={'ok': True, 'already': already}, probe={
                'ok': False, 'failed': {'old_mod': 'ImportError'}, 'outside': {}, 'error': 'red'})
            self.assertEqual(ok, done['ok'], done.get('error'))
        Library.objects.all().delete()
        back, seen = self._update(
            probe={'ok': False, 'failed': {'dep': 'ImportError'}, 'outside': {}, 'error': 'red'},
            waiting=('dep', 'extra'), resolved={'probe-lib': ('2.0', ['dep>=2', 'extra']),
                                                'dep': ('2.0', []), 'extra': ('2.0', [])})
        self.assertFalse(back['ok'])
        self.assertIn("revenu à ses versions d'avant", back['error'])
        self.assertEqual([('uninstall', ['extra']), ('pip', ['dep==1.0', 'probe-lib==1.0'], True),
                          ('restart', 'environment_side')], seen[-3:])
        self.assertFalse(Library.objects.filter(key__in=['dep', 'extra'], is_allowed=True).exists(),
                         'a request that failed allows nothing')

    def test_an_update_that_nobody_declared_or_that_breaks_what_works_there_is_refused(self):
        undeclared, seen = self._update(waiting=())
        self.assertIn('dep==2.0', undeclared['error'])
        self.assertEqual([], seen)
        side = {'probe-lib': '1.0', 'dep': '1.0', 'served-lib': ('1.0', ['dep<2'])}
        for needs, ok in ((['served-lib'], False), ([], True)):
            Library.objects.all().delete()
            answer, _seen = self._update(side=side, needs=needs)
            self.assertEqual(ok, answer['ok'], answer.get('error'))
            if not ok:
                self.assertIn('served-lib 1.0 exige dep<2', answer['error'])
            else:
                self.assertEqual(['served-lib'], [r['distribution'] for r in
                                                  answer['plan']['update']['ruptures']])

    def test_the_route_builds_only_what_it_owns(self):
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.environment_builder import build_refusal
        with fake_environments(('main', 'linux', {}), ('flux', 'missing', {}),
                               ('win', 'windows', {})) as root:
            foreign = root / 'venvs' / 'flux'
            foreign.mkdir(parents=True)
            (foreign / 'keep.txt').write_text('not ours', encoding='utf-8')
            answers = {name: build_refusal(name) for name in ('main', 'flux', 'win', 'nowhere')}
            kept = (foreign / 'keep.txt').exists()
        self.assertIn('référence', answers['main'])
        self.assertIn("n'est pas une construction de la route", answers['flux'])
        self.assertIn('venv Windows', answers['win'])
        self.assertIn('inconnu', answers['nowhere'])
        self.assertTrue(kept)


class PatchesLandInTheInterpreterVenvTest(SimpleTestCase):
    """Multi-venv (2026-11-11): `patches/apply_patches.py` patched `venv_linux` whatever python ran
    it, so a library installed into another environment would have had its patches replayed into
    the reference venv. It now patches the venv of the interpreter that runs it — the one
    `_replay_patches` passes — and in the single venv both are the same folder."""

    SCRIPT = Path(__file__).resolve().parents[3] / 'patches' / 'apply_patches.py'

    def _site_line(self, python):
        out = subprocess.run([python, str(self.SCRIPT)], capture_output=True, text=True,
                             timeout=300, cwd=str(self.SCRIPT.parents[1])).stdout
        return next((line for line in out.splitlines() if line.startswith('site-packages:')), '')

    def test_another_environment_is_patched_in_its_own_venv(self):
        if not Path('/proc/version').exists():
            self.skipTest('Linux venv layout (lib/python*/site-packages) required')
        with tempfile.TemporaryDirectory() as tmp:
            venv.create(tmp, with_pip=False)
            line = self._site_line(str(Path(tmp) / 'bin' / 'python'))
        self.assertIn(str(Path(tmp)), line)
        self.assertNotIn('venv_linux', line)

    def test_a_file_shared_by_hard_link_is_patched_without_touching_the_other_venv(self):
        """A second venv shares the reference venv's identical files by HARD LINKS (2026-11-11):
        a patch written in place would land in both. The script must REPLACE the file."""
        if not Path('/proc/version').exists():
            self.skipTest('Linux venv layout (lib/python*/site-packages) required')
        rel = Path('boson_multimodal/model/higgs_audio/modeling_higgs_audio.py')
        original = 'audio_present_key_value = _audio_attn_out[2]\n'
        with tempfile.TemporaryDirectory() as tmp:
            venv.create(Path(tmp) / 'venv', with_pip=False)
            target = next((Path(tmp) / 'venv').glob('lib/python*/site-packages')) / rel
            target.parent.mkdir(parents=True)
            target.write_text(original, encoding='utf-8')
            other = Path(tmp) / 'other_venv_copy.py'
            os.link(target, other)
            self._site_line(str(Path(tmp) / 'venv' / 'bin' / 'python'))
            self.assertIn('if len(_audio_attn_out) > 2 else None', target.read_text(encoding='utf-8'))
            self.assertEqual(original, other.read_text(encoding='utf-8'), 'the other venv was patched')
            self.assertEqual(1, other.stat().st_nlink)

    def test_the_reference_venv_still_patches_itself(self):
        if not Path('/proc/version').exists():
            self.skipTest('Linux venv layout (lib/python*/site-packages) required')
        self.assertIn(sys.prefix, self._site_line(sys.executable))


class LibraryUpdatesTest(TestCase):
    """Multi-venv, step 4 (Fabien, 2026-12-08): the release PyPI publishes is SIMULATED at night in
    each environment where a library declares itself, then proposed ; an administrator applies the
    one that enters alone — manifest, registry, corpus, then the install route. Fake venvs, a fake
    pip and a fake PyPI: nothing leaves the test."""

    def setUp(self):
        if os.name == 'nt':
            self.skipTest('a Linux environment is acted upon from WSL only')

    @staticmethod
    def _dry_run(would_install):
        from types import SimpleNamespace

        def run(argv, **_kw):
            return SimpleNamespace(returncode=0, stderr='', stdout='Would install ' + ' '.join(would_install))
        return run

    @staticmethod
    def _pypi(**versions):
        return lambda dist: ({'version': versions[dist], 'requires_python': '>=3.9',
                              'dependencies': ['numpy']} if dist in versions else None)

    def test_a_newer_stable_release_that_enters_alone_is_marked_once_and_an_older_one_never(self):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import CLEAN, UPDATE_KEY, check
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0')
        Library.objects.create(key='steady-lib', name='steady-lib', pip_spec='steady-lib==3.0')
        Library.objects.create(key='early-lib', name='early-lib', pip_spec='early-lib==1.0')
        Library.objects.create(key='pending-lib', name='pending-lib', pip_spec='pending-lib==2.0')
        pypi = self._pypi(**{'probe-lib': '1.2', 'steady-lib': '3.0', 'early-lib': '2.0rc1',
                             'pending-lib': '2.5'})
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'steady-lib': '3.0',
                                                  'early-lib': '1.0', 'pending-lib': '1.0'})), \
                patch('subprocess.run', side_effect=self._dry_run(['probe-lib-1.2'])) as pip:
            report = check(release_of=pypi)
            again = check(release_of=pypi)
        self.assertEqual(['probe-lib@main'], report['marked'])
        mark = Library.objects.get(key='probe-lib').extra_info[UPDATE_KEY]['main']
        self.assertEqual(('1.0', '1.2', CLEAN, ['numpy']),
                         (mark['from'], mark['to'], mark['verdict'], mark['dependencies']))
        self.assertEqual([], again['marked'], 'nothing changed: no second simulation')
        self.assertEqual(1, pip.call_count)
        for key in ('steady-lib', 'early-lib', 'pending-lib'):
            self.assertNotIn(UPDATE_KEY, Library.objects.get(key=key).extra_info, key)

    def test_a_release_of_the_platform_is_simulated_and_shown_but_never_applied(self):
        """Fabien, 2026-12-08: the platform (`identity.role` = `platform`) is simulated to SEE what could
        move, installs off — the mark says so, « Mettre à jour » is not offered and `decide` turns it
        down before anything is written. Counter-proof: the same release of a library outside the
        platform stays applicable."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import (CLEAN, SIMULATION_ONLY_NOTE, UPDATE_KEY,
                                                                 check, decide)
        from wama.model_manager.supervision import pending_library_updates
        Library.objects.create(key='socle-lib', name='socle-lib', pip_spec='socle-lib==1.0')
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0')
        from django.contrib.auth import get_user_model
        admin = get_user_model().objects.create_superuser('socle_admin', 'socle@x.org', 'x')
        from types import SimpleNamespace

        def dry_run(argv, **_kw):
            """Each simulation would install the very release it is asked for, nothing else."""
            spec = next(a for a in argv if '==' in str(a))
            return SimpleNamespace(returncode=0, stderr='', stdout='Would install ' + spec.replace('==', '-'))
        with fake_environments(('main', 'linux', {'socle-lib': '1.0', 'probe-lib': '1.0'})), \
                patch('wama.common.services.library_index.platform_libraries',
                      return_value=frozenset({'socle-lib'})), \
                patch('subprocess.run', side_effect=dry_run):
            check(release_of=self._pypi(**{'socle-lib': '1.2', 'probe-lib': '1.2'}))
        marks = {key: Library.objects.get(key=key).extra_info[UPDATE_KEY]['main']
                 for key in ('socle-lib', 'probe-lib')}
        self.assertEqual((CLEAN, True), (marks['socle-lib']['verdict'], marks['socle-lib']['simulation_only']))
        self.assertFalse(marks['probe-lib']['simulation_only'])
        rows = {row['id']: row for row in pending_library_updates(admin)}
        self.assertEqual((False, True), (rows['socle-lib@main']['can_accept'], rows['probe-lib@main']['can_accept']))
        self.assertIn(SIMULATION_ONLY_NOTE, rows['socle-lib@main']['detail'])
        with patch('wama.model_manager.services.model_installer.request_library_action') as action:
            report = decide('socle-lib@main', True)
        self.assertEqual((False, SIMULATION_ONLY_NOTE), (report['done'], report['reason']))
        action.assert_not_called()
        self.assertIn('main', Library.objects.get(key='socle-lib').extra_info[UPDATE_KEY], 'the mark stays')

    def test_the_release_that_defines_a_model_s_classes_is_measured_in_its_wheel_and_marked(self):
        """2026-12-09, cohere-transcribe-2.0: whether the published release DEFINES a class is read in
        its wheel (`pip download`, a throwaway folder), kept per version — one download — and, when it
        does, its update is marked at once, the weekly scan's own simulation. Counter-proofs: a class
        only NAMED in a module (not defined) is not defined; nothing defined, nothing marked."""
        import zipfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import (CLEAN, RELEASE_CLASSES_KEY, UPDATE_KEY,
                                                                 update_for_classes)
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0')
        downloads = []

        def pip(argv, **_kw):
            if 'download' in argv:
                downloads.append(list(argv))
                folder = Path(argv[argv.index('-d') + 1])
                with zipfile.ZipFile(folder / 'probe_lib-1.2-py3-none-any.whl', 'w') as wheel:
                    wheel.writestr('probe_lib/models/new/modeling_new.py',
                                   'from x import Base\n\nclass NewForTask(Base):\n    pass\n')
                    wheel.writestr('probe_lib/__init__.py', '__all__ = ["NamedOnly"]  # class NamedOnly\n')
                return SimpleNamespace(returncode=0, stderr='', stdout='')
            spec = next(a for a in argv if '==' in str(a))
            return SimpleNamespace(returncode=0, stderr='', stdout='Would install ' + spec.replace('==', '-'))
        with fake_environments(('main', 'linux', {'probe-lib': '1.0'})), \
                patch('subprocess.run', side_effect=pip):
            release_of = self._pypi(**{'probe-lib': '1.2'})
            named = update_for_classes('probe-lib', ['NamedOnly'], release_of=release_of)
            self.assertEqual((False, {}), (named['defines'], named['marks']))
            self.assertNotIn(UPDATE_KEY, Library.objects.get(key='probe-lib').extra_info)
            found = update_for_classes('probe-lib', ['NewForTask'], release_of=release_of)
            again = update_for_classes('probe-lib', ['NewForTask', 'NamedOnly'], release_of=release_of)
        self.assertEqual(('1.2', True), (found['release'], found['defines']))
        self.assertEqual(CLEAN, found['marks']['main']['verdict'])
        self.assertEqual(found['marks'], again['marks'])
        self.assertEqual(2, len(downloads), 'one download per class not yet measured, kept per version')
        for argv in downloads:
            # the REFERENCE environment's Python — an empty name read in the real one a Python that
            # does not exist (2026-12-09: the measure came back None, the test was green)
            self.assertTrue(argv[0].replace('\\', '/').endswith('venvs/main/bin/python'), argv[0])
            for option in ('probe-lib==1.2', '--no-deps', '--only-binary'):
                self.assertIn(option, argv)
        self.assertEqual({'NamedOnly': False, 'NewForTask': True},
                         Library.objects.get(key='probe-lib').extra_info[RELEASE_CLASSES_KEY]['1.2'])
        # What the plan READS afterwards, without network nor pip (the route runs in a web request):
        # the measured release, its marks — and `due` for classes nobody has measured yet.
        from wama.model_manager.services.library_updates import classes_update_known
        with patch('subprocess.run', side_effect=AssertionError('the read measured')):
            read = classes_update_known('probe-lib', ['NewForTask'])
            self.assertEqual(('1.2', True, False), (read['release'], read['defines'], read['due']))
            self.assertEqual(found['marks'], read['marks'])
            self.assertEqual((False, False), (classes_update_known('probe-lib', ['NamedOnly'])['defines'],
                                              classes_update_known('probe-lib', ['NamedOnly'])['due']))
            self.assertTrue(classes_update_known('probe-lib', ['NeverMeasured'])['due'])

    def test_a_measure_of_a_release_s_classes_runs_once_at_a_time_in_the_background(self):
        """The route asks for the measure (`request_classes_measure`); a second request while it runs
        joins it — one wheel, one simulation — and the task gives the lock back when it ends."""
        from django.core.cache import cache
        from unittest.mock import patch
        from wama.model_manager import tasks
        from wama.model_manager.services.library_updates import (CLASSES_MEASURE_PREFIX,
                                                                 request_classes_measure)
        cache.delete(CLASSES_MEASURE_PREFIX + 'probe-lib')
        self.addCleanup(cache.delete, CLASSES_MEASURE_PREFIX + 'probe-lib')
        with patch.object(tasks.measure_release_classes_task, 'delay') as delay:
            self.assertTrue(request_classes_measure('probe-lib', ['B', 'A', 'A']))
            self.assertTrue(request_classes_measure('probe-lib', ['A']))
        delay.assert_called_once_with('probe-lib', ['A', 'B'])
        with patch('wama.model_manager.services.library_updates.update_for_classes',
                   return_value={'release': '1.2', 'defines': True, 'marks': {'main': {}}}) as measured:
            tasks.measure_release_classes_task.apply(args=('probe-lib', ['A', 'B']))
        measured.assert_called_once_with('probe-lib', ['A', 'B'])
        self.assertIsNone(cache.get(CLASSES_MEASURE_PREFIX + 'probe-lib'), 'the lock is given back')

    def test_a_release_that_would_move_installed_packages_is_said_and_never_applied(self):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import MOVES, UPDATE_KEY, check, decide
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0')
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'shared-lib': '1.0'})), \
                patch('subprocess.run', side_effect=self._dry_run(['probe-lib-1.2', 'shared-lib-2.0'])):
            check(release_of=self._pypi(**{'probe-lib': '1.2'}))
        mark = Library.objects.get(key='probe-lib').extra_info[UPDATE_KEY]['main']
        self.assertEqual(MOVES, mark['verdict'])
        self.assertIn('shared-lib 1.0 → 2.0', mark['note'])
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'shared-lib': '1.0'})), \
                patch('wama.model_manager.services.model_installer.request_library_action') as action:
            report = decide('probe-lib@main', True)
        self.assertEqual((False, mark['note']), (report['done'], report['reason']),
                         'refused for what the simulation said, nothing else')
        action.assert_not_called()

    @staticmethod
    def _dry_run_with_report(resolved):
        """A fake `pip install --dry-run --report`: `resolved` = `{name: (version, [requirements])}`,
        written to the report pip is asked for, as pip writes it."""
        import json as _json
        from types import SimpleNamespace

        def run(argv, **_kw):
            report = argv[argv.index('--report') + 1]
            Path(report).write_text(_json.dumps({'install': [
                {'metadata': {'name': name, 'version': version, 'requires_dist': list(requires)}}
                for name, (version, requires) in resolved.items()]}), encoding='utf-8')
            return SimpleNamespace(returncode=0, stderr='', stdout='Would install ' + ' '.join(
                f'{name}-{version}' for name, (version, _r) in resolved.items()))
        return run

    def test_a_release_that_would_break_a_requirement_is_said_and_never_applied(self):
        """Nothing moves, yet the state left behind breaks a requirement: what an installed
        distribution requires of the library (pip never rereads it), and, under `no_deps`, what
        the new release requires (pip does not resolve it). A requirement already broken before is
        not the update's doing."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import (BREAKS, CLEAN, UPDATE_KEY, check,
                                                                 decide)
        pypi = self._pypi(**{'probe-lib': '1.2'})
        cases = {
            'an installed distribution requires the old release': (
                {}, {'probe-lib': '1.0', 'consumer-lib': ('3.0', ['probe-lib<1.2'])},
                {'probe-lib': ('1.2', [])}, 'consumer-lib 3.0 exige probe-lib<1.2'),
            'under no_deps, the new release requires what is not there': (
                {'no_deps': True}, {'probe-lib': '1.0', 'shared-lib': '1.0'},
                {'probe-lib': ('1.2', ['shared-lib>=2'])}, 'probe-lib 1.2 exige shared-lib>=2'),
            'a requirement broken before the update is not its doing': (
                {}, {'probe-lib': '1.0', 'old-lib': ('1.0', ['gone-lib>=1'])},
                {'probe-lib': ('1.2', [])}, None),
        }
        for case, (constraints, installed, resolved, said) in cases.items():
            with self.subTest(case):
                Library.objects.all().delete()
                Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                       constraints=constraints)
                with fake_environments(('main', 'linux', installed)), \
                        patch('subprocess.run', side_effect=self._dry_run_with_report(resolved)):
                    check(release_of=pypi)
                mark = Library.objects.get(key='probe-lib').extra_info[UPDATE_KEY]['main']
                if said is None:
                    self.assertEqual((CLEAN, []), (mark['verdict'], mark['ruptures']))
                    continue
                self.assertEqual(BREAKS, mark['verdict'])
                self.assertIn(said, mark['note'])
                with fake_environments(('main', 'linux', installed)), \
                        patch('wama.model_manager.services.model_installer.request_library_action') \
                        as action:
                    report = decide('probe-lib@main', True)
                self.assertFalse(report['done'])
                action.assert_not_called()

    def test_a_mark_simulated_before_ruptures_were_read_is_simulated_again(self):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import BREAKS, UPDATE_KEY, check
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                               extra_info={UPDATE_KEY: {'main': {
                                   'from': '1.0', 'to': '1.2', 'verdict': 'clean', 'moved': []}}})
        with fake_environments(('main', 'linux', {
                'probe-lib': '1.0', 'consumer-lib': ('3.0', ['probe-lib<1.2'])})), \
                patch('subprocess.run',
                      side_effect=self._dry_run_with_report({'probe-lib': ('1.2', [])})):
            report = check(release_of=self._pypi(**{'probe-lib': '1.2'}))
        self.assertEqual(['probe-lib@main'], report['marked'])
        self.assertEqual(BREAKS, Library.objects.get(key='probe-lib').extra_info[UPDATE_KEY]['main'][
            'verdict'])

    def test_updating_writes_the_manifest_projects_it_and_installs_by_the_route(self):
        from unittest.mock import patch
        from wama.common.manifests.corpus import SWITCHED_OFF
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import CLEAN, UPDATE_KEY, decide
        manifest = {'manifest_kind': 'library', 'key': 'probe-lib', 'schema_version': '1.0',
                    'name': 'probe-lib', 'description': '', 'world': 'transverse',
                    'visibility': 'public', 'projects': [],
                    'source': {'type': 'authored', 'ref': 'importlib.metadata:probe-lib==1.0'},
                    'body': {'identity': {'version': '1.0'},
                             'install': {'pip': 'probe-lib==1.0'},
                             'entry_points': {}, 'dependencies': [], 'constraints': {'no_deps': True}}}
        mark = {'from': '1.0', 'to': '1.2', 'verdict': CLEAN, 'at': '2027-02-01T00:00:00+00:00',
                'requires_python': '>=3.9', 'dependencies': ['numpy']}
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                               version='1.0', extra_info={UPDATE_KEY: {'main': mark}})
        with fake_environments(('main', 'linux', {'probe-lib': '1.0'})), \
                patch('wama.common.manifests.builtin.library.corpus_manifest', return_value=manifest), \
                patch('wama.model_manager.services.model_installer.request_library_action',
                      return_value={'ok': True, 'started': True, 'task_id': 't'}) as action:
            report = decide('probe-lib@main', True)
        self.assertTrue(report['done'], report)
        self.assertEqual(SWITCHED_OFF, report['corpus'], 'the test harness never writes the corpus')
        action.assert_called_once_with('probe-lib', 'install', user=None, via='library_update',
                                       environment='main')
        lib = Library.objects.get(key='probe-lib')
        self.assertEqual(('probe-lib==1.2', '1.2', ['numpy'], {'no_deps': True}),
                         (lib.pip_spec, lib.version, lib.dependencies, lib.constraints))
        self.assertNotIn(UPDATE_KEY, lib.extra_info)

    def test_an_update_in_a_secondary_environment_changes_only_its_specifier(self):
        """...when the library also lives in the reference; one that lives ONLY elsewhere has its
        identity there (`Library.home_environment`, review of 2026-12-08), which follows."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import updated_manifest
        both = {'main': 'probe-lib==1.0', 'flux': 'probe-lib==2.0'}
        manifest = {'manifest_kind': 'library', 'key': 'probe-lib',
                    'source': {'type': 'authored', 'ref': 'importlib.metadata:probe-lib==1.0'},
                    'body': {'identity': {'version': '1.0'},
                             'install': {'pip': 'probe-lib==1.0', 'environments': dict(both)}}}
        lib = Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                     environment_specs=both)
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {})), \
                patch('wama.common.manifests.builtin.library.corpus_manifest', return_value=manifest):
            updated = updated_manifest(lib, 'flux', {'from': '2.0', 'to': '2.1'})
            # The reference reaches the version of `flux`, or `flux` the one of the reference : both stay
            # declared, or the library would read as living in `flux` only (2026-12-29).
            manifest['body']['install'] = {'pip': 'probe-lib==1.0', 'environments': {'flux': 'probe-lib==2.0'}}
            lib.environment_specs = {'flux': 'probe-lib==2.0'}
            meeting = [updated_manifest(lib, env, {'from': a, 'to': b})['body']['install'] for env, a, b in
                       (('main', '1.0', '2.0'), ('flux', '2.0', '1.0'))]
            lib.pip_spec = 'probe-lib==2.0'
            manifest['body']['install'] = {'pip': 'probe-lib==2.0',
                                           'environments': {'flux': 'probe-lib==2.0'}}
            alone = updated_manifest(lib, 'flux', {'from': '2.0', 'to': '2.1'})
        self.assertEqual([{'pip': f'probe-lib=={v}', 'environments': {
            'flux': f'probe-lib=={v}', 'main': f'probe-lib=={v}'}} for v in ('2.0', '1.0')], meeting)
        self.assertEqual({'pip': 'probe-lib==1.0',
                          'environments': {'main': 'probe-lib==1.0', 'flux': 'probe-lib==2.1'}},
                         updated['body']['install'])
        self.assertEqual(('1.0', 'importlib.metadata:probe-lib==1.0'),
                         (updated['body']['identity']['version'], updated['source']['ref']))
        self.assertEqual(('probe-lib==2.1', {'flux': 'probe-lib==2.1'}, '2.1'),
                         (alone['body']['install']['pip'], alone['body']['install']['environments'],
                          alone['body']['identity']['version']))
        self.assertEqual('probe-lib==2.0', manifest['body']['install']['pip'], 'the source is untouched')

    def test_an_ignored_version_stays_out_until_the_next_one(self):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import IGNORED_KEY, UPDATE_KEY, check, decide
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0')
        with fake_environments(('main', 'linux', {'probe-lib': '1.0'})), \
                patch('subprocess.run', side_effect=self._dry_run(['probe-lib-1.2'])):
            check(release_of=self._pypi(**{'probe-lib': '1.2'}))
            self.assertTrue(decide('probe-lib@main', False)['done'])
            self.assertEqual([], check(release_of=self._pypi(**{'probe-lib': '1.2'}))['marked'])
            self.assertEqual(['probe-lib@main'],
                             check(release_of=self._pypi(**{'probe-lib': '1.3'}))['marked'])
        info = Library.objects.get(key='probe-lib').extra_info
        self.assertEqual(('1.2', '1.3'), (info[IGNORED_KEY]['main']['version'],
                                          info[UPDATE_KEY]['main']['to']))

    def test_an_installation_outside_an_index_is_counted_and_never_proposed(self):
        """2026-12-08 (Fabien: « pip is not the only mode »): measured that day, suno-bark came from a
        git commit and torch from the PyTorch index (`+cu128`) — what PyPI publishes under the same name
        is not their next version, proposing it would replace code by other code."""
        import json
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import UPDATE_KEY, check
        Library.objects.create(key='git-lib', name='git-lib', pip_spec='git-lib==0.1')
        Library.objects.create(key='local-lib', name='local-lib', pip_spec='local-lib==2.9.1+cu128')
        Library.objects.create(key='folder-lib', name='folder-lib', pip_spec='folder-lib==1.0',
                               extra_info={UPDATE_KEY: {'main': {'from': '1.0', 'to': '1.1',
                                                                 'verdict': 'clean'}}})
        with fake_environments(('main', 'linux', {'git-lib': '0.1', 'local-lib': '2.9.1+cu128',
                                                  'folder-lib': '1.0'})) as root:
            site = root / 'venvs' / 'main' / 'lib' / 'python3.12' / 'site-packages'
            (site / 'git_lib-0.1.dist-info' / 'direct_url.json').write_text(json.dumps(
                {'url': 'https://github.com/o/git-lib.git',
                 'vcs_info': {'vcs': 'git', 'commit_id': 'f4f32d4cd480dfec1c245d258174bc9bde3c2148'}}))
            (site / 'folder_lib-1.0.dist-info' / 'direct_url.json').write_text(json.dumps(
                {'url': 'file:///mnt/d/somewhere/folder-lib', 'dir_info': {}}))
            with patch('subprocess.run') as pip:
                report = check(release_of=self._pypi(**{'git-lib': '0.1.5', 'local-lib': '2.15.0',
                                                        'folder-lib': '1.1'}))
        pip.assert_not_called()
        self.assertEqual([], report['marked'])
        self.assertEqual({'git-lib@main': 'git https://github.com/o/git-lib.git@f4f32d4cd480',
                          'local-lib@main': 'version locale 2.9.1+cu128',
                          'folder-lib@main': 'dossier file:///mnt/d/somewhere/folder-lib'},
                         report['outside_index'])
        self.assertEqual(['folder-lib@main'], report['cleared'], 'a mark from before is withdrawn')

    def _moving(self):
        from wama.model_manager.services.library_updates import MOVES, UPDATE_KEY
        return Library.objects.create(
            key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
            constraints={'no_deps': True},
            extra_info={UPDATE_KEY: {'main': {'from': '1.0', 'to': '1.2', 'verdict': MOVES,
                                              'note': 'elle déplacerait shared-lib 1.0 → 2.0',
                                              'moved': [{'paquet': 'shared-lib'}]}}})

    def test_constraints_the_librarian_measures_make_a_moving_update_applicable(self):
        """« Chercher les contraintes (librarian) » (2026-12-08): the librarian's measure for the
        proposed release, REPLAYED with the constraints the library already declares — what the install
        will do. Entering alone then, the mark becomes clean and the manifest will carry them."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import CLEAN, UPDATE_KEY, settle, updated_manifest
        lib = self._moving()
        found = {'constraints': {'pip': ['shared-lib==1.0']}, 'note': '`constraints.pip` posé'}
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'shared-lib': '1.0'})), \
                patch('wama.model_manager.services.model_installer.settle_library_constraints',
                      return_value=found) as measured, \
                patch('subprocess.run', side_effect=self._dry_run(['probe-lib-1.2'])) as pip:
            report = settle('probe-lib')
        measured.assert_called_once_with('probe-lib==1.2', environment='main')
        self.assertIn('--no-deps', pip.call_args.args[0], 'replayed with what the library declares')
        self.assertIn('-c', pip.call_args.args[0], 'and with the measured pins')
        self.assertEqual((True, CLEAN, 'main'), (report['ok'], report['verdict'], report['environment']))
        mark = Library.objects.get(pk=lib.pk).extra_info[UPDATE_KEY]['main']
        self.assertEqual((CLEAN, {'pip': ['shared-lib==1.0'], 'no_deps': True}, []),
                         (mark['verdict'], mark['constraints'], mark['moved']))
        manifest = {'manifest_kind': 'library', 'key': 'probe-lib',
                    'source': {'type': 'extracted', 'ref': 'importlib.metadata:probe-lib==1.0'},
                    'body': {'identity': {'version': '1.0'}, 'install': {'pip': 'probe-lib==1.0'},
                             'constraints': {'no_deps': True}}}
        with fake_environments(('main', 'linux', {})), \
                patch('wama.common.manifests.builtin.library.corpus_manifest', return_value=manifest):
            updated = updated_manifest(Library.objects.get(pk=lib.pk), 'main', mark)
        self.assertEqual(({'pip': ['shared-lib==1.0'], 'no_deps': True}, 'authored'),
                         (updated['body']['constraints'], updated['source']['type']))

    def test_constraints_that_would_break_a_requirement_leave_the_update_unapplicable(self):
        """The replay with the measured constraints moves nothing, but under `no_deps` the new
        release requires what is not installed: the mark stays as it was, and says so."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import MOVES, UPDATE_KEY, settle
        lib = self._moving()
        found = {'constraints': {'pip': ['shared-lib==1.0']}, 'note': '`constraints.pip` posé'}
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'shared-lib': '1.0'})), \
                patch('wama.model_manager.services.model_installer.settle_library_constraints',
                      return_value=found), \
                patch('subprocess.run', side_effect=self._dry_run_with_report(
                    {'probe-lib': ('1.2', ['shared-lib>=2'])})):
            report = settle('probe-lib')
        mark = Library.objects.get(pk=lib.pk).extra_info[UPDATE_KEY]['main']
        self.assertEqual((True, MOVES, MOVES), (report['ok'], report['verdict'], mark['verdict']))
        self.assertIn('probe-lib 1.2 exige shared-lib>=2', mark['settled']['note'])

    def test_a_measure_that_finds_nothing_leaves_the_update_unapplicable_and_says_why(self):
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import MOVES, UPDATE_KEY, decide, settle
        lib = self._moving()
        nothing = {'constraints': {}, 'note': "ni `no_deps` ni des versions figées ne la résolvent"}
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'shared-lib': '1.0'})), \
                patch('wama.model_manager.services.model_installer.settle_library_constraints',
                      return_value=nothing), \
                patch('subprocess.run') as pip:
            report = settle('probe-lib', 'main')
            refused = decide('probe-lib@main', True)
        pip.assert_not_called()
        mark = Library.objects.get(pk=lib.pk).extra_info[UPDATE_KEY]['main']
        self.assertEqual((MOVES, nothing['note']), (report['verdict'], report['note']))
        self.assertEqual((MOVES, nothing['note']), (mark['verdict'], mark['settled']['note']))
        self.assertFalse(refused['done'])
        # The 4th outcome of the measure (an environment of its own) is PROPOSED by the librarian role;
        # an update creates no proposal, so its note never sends to one.
        elsewhere = {'constraints': {}, 'environment': {'environment': 'probe_lib'},
                     'note': "rien ne la résout — décision humaine (Valider la proposition)"}
        with fake_environments(('main', 'linux', {'probe-lib': '1.0', 'shared-lib': '1.0'})),                 patch('wama.model_manager.services.model_installer.settle_library_constraints',
                      return_value=elsewhere):
            said = settle('probe-lib', 'main')['note']
        self.assertNotIn('Valider', said)
        self.assertIn('non applicable', said)

    def test_a_decision_taken_while_the_check_runs_is_not_undone_by_it(self):
        """The check simulates for minutes: an « Ignorer » written meanwhile survives its write (the
        `extra_info` is re-read under a lock, review of 2026-12-08)."""
        from unittest.mock import patch
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import IGNORED_KEY, UPDATE_KEY, check
        lib = Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                     extra_info={'unused': {'tts': {'at': 'x'}}})

        def pypi(dist):
            Library.objects.filter(pk=lib.pk).update(extra_info={
                'unused': {'tts': {'at': 'x'}}, IGNORED_KEY: {'main': {'version': '1.2'}}})
            return self._pypi(**{'probe-lib': '1.2'})(dist)
        with fake_environments(('main', 'linux', {'probe-lib': '1.0'})),                 patch('subprocess.run', side_effect=self._dry_run(['probe-lib-1.2'])):
            check(release_of=pypi)
        info = Library.objects.get(pk=lib.pk).extra_info
        self.assertNotIn(UPDATE_KEY, info, 'the version ignored meanwhile is not proposed')
        self.assertEqual(({'tts': {'at': 'x'}}, '1.2'), (info['unused'], info[IGNORED_KEY]['main']['version']))

    def test_a_decision_waits_for_a_gesture_already_running_on_the_library(self):
        """A « Simuler » or « Chercher les contraintes » running: the request would JOIN it and do
        nothing of the decision — so the decision waits, and nothing is written (review of 2026-12-08)."""
        from unittest.mock import patch
        from wama.model_manager.services.library_updates import CLEAN, UPDATE_KEY, decide
        mark = {'from': '1.0', 'to': '1.2', 'verdict': CLEAN}
        lib = Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0',
                                     extra_info={UPDATE_KEY: {'main': mark}})
        with patch('wama.common.utils.task_progress.progression_en_cours',
                   return_value={'status': 'RUNNING'}),                 patch('wama.model_manager.services.model_installer.request_library_action') as action:
            for accept in (True, False):
                report = decide('probe-lib@main', accept)
                self.assertEqual((False, True), (report['done'], 'en cours' in report['reason']))
        action.assert_not_called()
        self.assertEqual({UPDATE_KEY: {'main': mark}}, Library.objects.get(pk=lib.pk).extra_info)

    def test_the_published_release_is_read_from_the_declared_source_and_a_cut_read_is_retried(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        import requests

        from wama.common.services.library_index import published_release
        body = {'info': {'name': 'Probe-Lib', 'version': '1.2', 'requires_python': '>=3.9',
                         'requires_dist': ['numpy>=1', 'pytest; extra == "test"']}}
        answers = [requests.exceptions.ChunkedEncodingError('cut'),
                   SimpleNamespace(status_code=200, headers={}, json=lambda: body,
                                   raise_for_status=lambda: None)]

        def get(url, **_kw):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            self.assertTrue(url.endswith('/pypi/probe-lib/json'), url)
            return answer
        with patch('requests.get', side_effect=get), \
                patch('wama.common.services.source_quota.record'):
            release = published_release('probe-lib')
        self.assertEqual(('Probe-Lib', '1.2', ['numpy']),
                         (release['name'], release['version'], release['dependencies']))
        with patch('requests.get', side_effect=requests.exceptions.ConnectionError('down')):
            self.assertIsNone(published_release('probe-lib'))
