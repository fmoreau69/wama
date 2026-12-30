"""
Route VENDOR de la route `library` (ROADMAP D-a, 2026-09-30) — une librairie que pip ne sait
pas installer, déclarée par son dépôt épinglé à un commit et un correctif versionné.

Ce que ces tests attestent, sur un VRAI dépôt git LOCAL (aucun réseau) :
  • les verrous de la déclaration (dépôt « owner/name », commit exact, correctif sous `patches/`) ;
  • pip OU vendor, jamais les deux ; la projection porte `vendor` et jamais `is_allowed` ;
  • le plan n'a aucun effet ; l'exécution exige l'allowlist ; elle clone AU COMMIT, applique le
    correctif et CONSTATE l'état ; la relancer ne fait rien ;
  • une modification locale NON déclarée n'est jamais écrasée — contre-épreuves : un chemin
    `ignore` et un simple changement de fins de ligne ne bloquent pas ;
  • les moteurs vendorisés du corpus sont déclarés et leurs correctifs existent ;
  • la seconde forme, un programme publié en ARCHIVE (Blender, 2026-12-26), tient le même contrat :
    empreinte exigée, rien écrasé qui ait été modifié, une autre version remplacée au succès seul.
"""
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings

from wama.common.manifests.builtin.library import (
    extract_library,
    validate_library_body,
    vendor_spec_error,
    write_back_library,
)
from wama.common.models import Library
from wama.model_manager.services import vendor_installer
from wama.model_manager.services.model_installer import install_library

GIT_ID = ['-c', 'user.email=test@wama.local', '-c', 'user.name=wama-test']


def _git(cwd, *args):
    return subprocess.run(['git', *GIT_ID, *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _valid_vendor(**over):
    spec = {'repo': 'owner/engine-repo', 'commit': 'a' * 40, 'engine': 'fake_engine'}
    spec.update(over)
    return spec


def _valid_archive(**over):
    archive = {'source': 'blender_download', 'file': 'v1/engine-1.0.tar.gz', 'size': 10, 'sha256': 'a' * 64}
    archive.update(over)
    return {'archive': archive, 'engine': 'fake_engine', 'executable': 'bin/run'}


class VendorSpecLocksTest(TestCase):
    def test_a_published_archive_passes_with_its_digest_and_nothing_looser(self):
        self.assertIsNone(vendor_spec_error(_valid_archive()))
        for over in ({'sha256': ''}, {'sha256': 'a' * 63}, {'source': 'https://x'}, {'source': 'nowhere'},
                     {'file': '../x.tar.gz'}, {'file': 'v1/engine.zip'}, {'file': 'v1/setup.exe'}):
            self.assertIsNotNone(vendor_spec_error(_valid_archive(**over)), over)
        for field, value in (('executable', ''), ('executable', '../run'), ('executable', '/bin/sh'),
                             ('engine', '../x'), ('patch', 'patches/x.diff'), ('commit', 'a' * 40)):
            self.assertIsNotNone(vendor_spec_error({**_valid_archive(), field: value}), (field, value))

    def test_a_program_in_several_archives_and_the_variables_of_a_build_are_checked_too(self):
        """2026-12-30, the CUDA compiler: NVIDIA publishes it in three archives, and a library's build
        reads where it is (`CUDA_HOME`). Each archive carries its digest; a variable is the tool's own,
        never one that would redirect every program of the process."""
        more = _valid_archive(file='v1/headers-1.0.tar.gz')['archive']
        self.assertIsNone(vendor_spec_error({**_valid_archive(), 'additions': [more],
                                             'build_env': {'TOOL_HOME': '', 'TOOL_LIB': 'lib'}}))
        for field, value in (('additions', [{**more, 'sha256': ''}]), ('additions', ['x']), ('additions', more),
                             ('build_env', ['TOOL_HOME']), ('build_env', {'PATH': ''}),
                             ('build_env', {'LD_PRELOAD': 'x.so'}), ('build_env', {'tool-home': ''}),
                             ('build_env', {'TOOL_HOME': '../x'}), ('build_env', {'TOOL_HOME': '/opt'})):
            self.assertIsNotNone(vendor_spec_error({**_valid_archive(), field: value}), (field, value))

    def test_a_pinned_declaration_passes(self):
        self.assertIsNone(vendor_spec_error(_valid_vendor()))
        self.assertIsNone(vendor_spec_error(_valid_vendor(patch='patches/x_local.diff',
                                                          ignore=['weights/', 'models'])))

    def test_a_moving_or_free_source_is_refused(self):
        for over in ({'repo': 'https://github.com/owner/repo'}, {'repo': 'owner'},
                     {'repo': '../owner/repo'}, {'commit': 'main'}, {'commit': 'v1.5'},
                     {'commit': 'a' * 7}, {'commit': 'A' * 40}, {'engine': ''},
                     {'engine': '../musetalk'}, {'patch': 'elsewhere/x.diff'},
                     {'patch': 'patches/../x.diff'}, {'ignore': '/abs'},
                     {'ignore': ['../out']}, {'url': 'https://x'}):
            self.assertIsNotNone(vendor_spec_error(_valid_vendor(**over)), over)

    def test_pip_or_vendor_never_both(self):
        body = {'identity': {'version': '1'}}
        self.assertEqual(validate_library_body(dict(body, install={'vendor': _valid_vendor()})), [])
        self.assertTrue(validate_library_body(dict(body, install={'pip': 'x==1',
                                                                  'vendor': _valid_vendor()})))
        self.assertTrue(validate_library_body(dict(body, install={})))
        self.assertTrue(validate_library_body(dict(body, install={'vendor': {'repo': 'x'}})))

    def test_the_import_root_is_a_path_inside_the_clone(self):
        self.assertIsNone(vendor_spec_error(_valid_vendor(import_root='src')))
        for root in ('../src', '/abs', 'src/../..'):
            self.assertIsNotNone(vendor_spec_error(_valid_vendor(import_root=root)), root)

    def test_projection_carries_vendor_but_never_the_allowlist(self):
        manifest = {'key': 'fake_engine', 'name': 'Fake',
                    'body': {'identity': {'version': 'aaaa'},
                             'install': {'vendor': _valid_vendor()}}}
        write_back_library(manifest, apply=True)
        lib = Library.objects.get(key='fake_engine')
        self.assertEqual(lib.vendor['commit'], 'a' * 40)
        self.assertEqual(lib.pip_spec, '')
        self.assertFalse(lib.is_allowed)


class VendorInstallTest(TestCase):
    """Un dépôt amont LOCAL à deux commits, un correctif sous un `patches/` jetable."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='wama-vendor-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        upstream = self.tmp / 'upstream'
        upstream.mkdir()
        _git(upstream, 'init', '-q')
        (upstream / 'engine.py').write_text("VALUE = 1\n", encoding='utf-8', newline='\n')
        (upstream / 'other.py').write_text("OTHER = 1\n", encoding='utf-8', newline='\n')
        _git(upstream, 'add', '.')
        _git(upstream, 'commit', '-q', '-m', 'first')
        self.pinned = _git(upstream, 'rev-parse', 'HEAD')
        (upstream / 'engine.py').write_text("VALUE = 2\n", encoding='utf-8', newline='\n')
        _git(upstream, 'commit', '-q', '-am', 'second — must NOT be installed')
        self.upstream = upstream

        # Correctif déclaré : VALUE = 1 → VALUE = 42, exporté comme on exporte un vrai correctif.
        root = self.tmp / 'wama'
        (root / 'patches').mkdir(parents=True)
        work = self.tmp / 'work'
        _git(self.tmp, 'clone', '-q', str(upstream), str(work))
        _git(work, 'checkout', '-q', self.pinned)
        (work / 'engine.py').write_text("VALUE = 42\n", encoding='utf-8', newline='\n')
        (root / 'patches' / 'fake_local.diff').write_text(_git(work, 'diff') + '\n',
                                                          encoding='utf-8', newline='\n')
        self.root = root
        self.vendor_root = self.tmp / 'vendor'

        patchers = [mock.patch.object(vendor_installer, 'repo_url', lambda repo: str(upstream)),
                    mock.patch.object(vendor_installer, 'repo_root', lambda: root)]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)
        override = override_settings(BACKEND_VENDOR_DIR=self.vendor_root)
        override.enable()
        self.addCleanup(override.disable)

        self.lib = Library.objects.create(
            key='fake_engine', name='Fake engine', version=self.pinned[:12],
            vendor={'repo': 'owner/engine-repo', 'commit': self.pinned, 'engine': 'fake_engine',
                    'patch': 'patches/fake_local.diff', 'ignore': ['weights/']})
        self.clone = self.vendor_root / 'fake_engine'

    def test_the_plan_has_no_effect(self):
        res = install_library('fake_engine', apply=False)
        self.assertTrue(res['ok'])
        self.assertEqual(res['plan']['route'], 'vendor')
        self.assertEqual(res['plan']['actions'], ['clone', 'apply_patch'])
        self.assertFalse(self.clone.exists())

    def test_execution_requires_the_human_allowlist(self):
        res = install_library('fake_engine', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('is_allowed', res['error'])
        self.assertFalse(self.clone.exists())

    def test_install_clones_the_pinned_commit_applies_the_patch_and_is_idempotent(self):
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertEqual(_git(self.clone, 'rev-parse', 'HEAD'), self.pinned)
        self.assertEqual((self.clone / 'engine.py').read_text(), "VALUE = 42\n")
        lib = Library.objects.get(key='fake_engine')
        self.assertTrue(lib.is_installed)
        self.assertEqual(lib.installed_version, self.pinned)
        # Relancer ne fait rien : l'état constaté est déjà conforme.
        again = install_library('fake_engine', apply=True)
        self.assertTrue(again['ok'])
        self.assertEqual(again['plan']['actions'], [])
        self.assertFalse(again['installed'])

    def test_an_undeclared_local_change_is_never_overwritten(self):
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        install_library('fake_engine', apply=True)
        (self.clone / 'other.py').write_text("OTHER = 'hand-made fix'\n", encoding='utf-8')
        res = install_library('fake_engine', apply=True)
        self.assertFalse(res['ok'])
        self.assertEqual(res['plan']['state']['local_changes'], ['other.py'])
        self.assertEqual((self.clone / 'other.py').read_text(), "OTHER = 'hand-made fix'\n")

    def _new_patch(self):
        """The declared patch evolves : VALUE = 42 becomes VALUE = 43."""
        patch = self.root / 'patches' / 'fake_local.diff'
        patch.write_text(patch.read_text(encoding='utf-8').replace('+VALUE = 42', '+VALUE = 43'),
                         encoding='utf-8', newline='\n')

    def test_a_patch_that_evolves_replaces_the_one_the_route_laid(self):
        """2026-12-27 (TripoSR) : the clone under yesterday's patch was read as hand-made changes, and blocked."""
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        install_library('fake_engine', apply=True)
        self._new_patch()
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertEqual(['remove_patch', 'apply_patch'], res['plan']['actions'])
        self.assertEqual("VALUE = 43\n", (self.clone / 'engine.py').read_text())
        self.assertEqual([], install_library('fake_engine', apply=True)['plan']['actions'])

    def test_a_patch_that_renames_a_file_explains_its_old_name(self):
        """2026-12-30 (SkinTokens, whose package had the name of another engine's): the old names, gone from the clone,
        were read as hand-made changes."""
        (self.root / 'patches' / 'fake_local.diff').write_text(
            'diff --git a/other.py b/renamed.py\nsimilarity index 100%\nrename from other.py\nrename to renamed.py\n',
            encoding='utf-8', newline='\n')
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertTrue((self.clone / 'renamed.py').is_file())
        (self.clone / 'engine.py').write_text('MINE = 1\n', encoding='utf-8')
        self.assertEqual(['engine.py'], install_library('fake_engine', apply=True)['plan']['state']['local_changes'])

    def test_a_hand_made_line_under_an_old_patch_still_blocks(self):
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        for name in ('engine.py', 'other.py'):
            with self.subTest(file=name):
                shutil.rmtree(self.clone, ignore_errors=True)
                install_library('fake_engine', apply=True)
                before = (self.clone / name).read_text() + 'MINE = 1\n'
                (self.clone / name).write_text(before, encoding='utf-8', newline='\n')
                self._new_patch()
                res = install_library('fake_engine', apply=True)
                self.assertFalse(res['ok'])
                self.assertIn(name, res['plan']['state']['local_changes'])
                self.assertEqual(before, (self.clone / name).read_text())
                patch = self.root / 'patches' / 'fake_local.diff'
                patch.write_text(patch.read_text(encoding='utf-8').replace('+VALUE = 43', '+VALUE = 42'),
                                 encoding='utf-8', newline='\n')

    def test_ignored_paths_and_line_endings_do_not_block(self):
        """Contre-épreuve : ni un chemin `ignore` ni une conversion CRLF ne sont des modifications."""
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        install_library('fake_engine', apply=True)
        (self.clone / 'weights').mkdir()
        (self.clone / 'weights' / 'model.pth').write_bytes(b'weights')
        (self.clone / 'other.py').write_bytes(b"OTHER = 1\r\n")
        state = vendor_installer.vendor_state(Library.objects.get(key='fake_engine').vendor)
        self.assertEqual(state['verdict'], 'conform', state)
        self.assertEqual(state['untracked'], [])

    def test_a_clone_at_another_commit_is_moved_to_the_pinned_one(self):
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        _git(self.tmp, 'clone', '-q', str(self.upstream), str(self.clone))   # à « second »
        state = vendor_installer.vendor_state(Library.objects.get(key='fake_engine').vendor)
        self.assertEqual(state['verdict'], 'other_commit')
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertEqual(_git(self.clone, 'rev-parse', 'HEAD'), self.pinned)
        self.assertEqual((self.clone / 'engine.py').read_text(), "VALUE = 42\n")


class ArchiveInstallTest(TestCase):
    """Un programme publié en archive : de vraies archives locales, à la place du téléchargement."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='wama-archive-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.served = {version: self._archive(version) for version in ('1.0', '2.0')}

        def deliver(url, target, sha256='', **_kwargs):
            shutil.copyfile(self.served[url.rsplit('-', 1)[1].removesuffix('.tar.gz')], target)
            got = hashlib.sha256(Path(target).read_bytes()).hexdigest()
            return {'ok': got == sha256, 'path': target, 'error': 'empreinte différente'}

        patcher = mock.patch('wama.model_manager.services.model_installer.download_asset', deliver)
        patcher.start()
        self.addCleanup(patcher.stop)
        override = override_settings(PROGRAMS_DIR=self.tmp / 'programs')
        override.enable()
        self.addCleanup(override.disable)
        self.lib = Library.objects.create(key='fake_engine', name='Fake', version='1.0', is_allowed=True,
                                          vendor=self._vendor('1.0'))
        self.program = self.tmp / 'programs' / 'fake_engine' / 'bin' / 'run'

    def _archive(self, version):
        tree = self.tmp / version / f'engine-{version}-linux'
        (tree / 'bin').mkdir(parents=True)
        (tree / 'bin' / 'run').write_text(version, encoding='utf-8')
        path = self.tmp / f'engine-{version}.tar.gz'
        with tarfile.open(path, 'w:gz') as archive:
            archive.add(tree, arcname=tree.name)
        return path

    def _vendor(self, version, **over):
        digest = hashlib.sha256(self.served[version].read_bytes()).hexdigest()
        return _valid_archive(**{'file': f'v/engine-{version}.tar.gz', 'sha256': digest, **over})

    def _pin_release(self, version, **over):
        Library.objects.filter(key='fake_engine').update(version=version, vendor=self._vendor(version, **over))

    def _partials(self):
        return [p.name for p in self.program.parents[2].iterdir() if p.name.startswith('.')]

    def test_it_is_planned_without_effect_then_unpacked_without_its_top_folder(self):
        from wama.common.manifests.builtin.library import vendor_present
        plan = install_library('fake_engine', apply=False)['plan']
        self.assertEqual(['unpack'], plan['actions'])
        self.assertTrue(plan['url'].startswith('https://download.blender.org/'), plan['url'])
        self.assertFalse(vendor_present('fake_engine'))
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertEqual('1.0', self.program.read_text(encoding='utf-8'))
        self.assertTrue(vendor_present('fake_engine'))
        self.assertEqual('1.0', Library.objects.get(key='fake_engine').installed_version)
        self.assertEqual([], install_library('fake_engine', apply=True)['plan']['actions'])
        self.assertEqual([], self._partials())

    def test_its_additions_are_laid_in_the_same_folder_and_a_changed_one_is_another_version(self):
        headers = self._vendor('2.0')['archive']
        with tarfile.open(self.served['2.0'], 'w:gz') as archive:
            tree = self.tmp / 'headers' / 'engine-headers'
            (tree / 'include').mkdir(parents=True)
            (tree / 'include' / 'tool.h').write_text('h', encoding='utf-8')
            archive.add(tree, arcname=tree.name)
        headers['sha256'] = hashlib.sha256(self.served['2.0'].read_bytes()).hexdigest()
        Library.objects.filter(key='fake_engine').update(vendor={**self.lib.vendor, 'additions': [headers]})
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertEqual('1.0', self.program.read_text(encoding='utf-8'))
        self.assertEqual('h', (self.program.parents[1] / 'include' / 'tool.h').read_text(encoding='utf-8'))
        self.assertEqual([], install_library('fake_engine')['plan']['actions'])
        self._pin_release('1.0')
        self.assertEqual(['unpack'], install_library('fake_engine')['plan']['actions'],
                         'the same program without its additions is not what was laid')

    def test_other_bytes_than_the_declared_ones_install_nothing(self):
        self._pin_release('1.0', sha256='b' * 64)
        res = install_library('fake_engine', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('empreinte', res['error'])
        self.assertFalse(self.program.exists())
        self.assertEqual([], self._partials())

    def test_another_version_replaces_the_folder_unless_someone_changed_it(self):
        install_library('fake_engine', apply=True)
        self._pin_release('2.0')
        self.program.write_text('hand-made', encoding='utf-8')
        res = install_library('fake_engine', apply=True)
        self.assertFalse(res['ok'])
        self.assertEqual(['bin/run'], res['plan']['state']['local_changes'])
        self.assertEqual('hand-made', self.program.read_text(encoding='utf-8'))
        self.program.write_text('1.0', encoding='utf-8')
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertEqual('2.0', self.program.read_text(encoding='utf-8'))
        self.assertEqual([], self._partials())

    def test_a_folder_the_route_did_not_lay_is_left_alone(self):
        self.program.parent.mkdir(parents=True)
        self.program.write_text('mine', encoding='utf-8')
        self.assertFalse(install_library('fake_engine', apply=True)['ok'])
        self.assertEqual('mine', self.program.read_text(encoding='utf-8'))


class VendorRequiresTest(TestCase):
    """Une librairie vendorisée qui REQUIERT une autre librairie vendorisée (2026-11-13, SAM Audio :
    `dacvae`, `perception_models`… tirés par `git+`) — deux vrais dépôts git LOCAUX, un corpus
    jetable qui porte le `requires`."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='wama-vendor-requires-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repos, self.commits = {}, {}
        for repo, files in (('owner/engine-repo', {'engine.py': 'import depmod\nVALUE = depmod.DEP\n'}),
                            ('owner/dep-repo', {'src/depmod.py': 'DEP = 7\n'})):
            upstream = self.tmp / repo.replace('/', '_')
            for name, text in files.items():
                (upstream / name).parent.mkdir(parents=True, exist_ok=True)
                (upstream / name).write_text(text, encoding='utf-8', newline='\n')
            _git(upstream, 'init', '-q')
            _git(upstream, 'add', '.')
            _git(upstream, 'commit', '-q', '-m', 'first')
            self.repos[repo], self.commits[repo] = upstream, _git(upstream, 'rev-parse', 'HEAD')
        self.vendor_root = self.tmp / 'vendor'
        self.corpus = self.tmp / 'base'
        (self.corpus / 'manifests' / 'libraries').mkdir(parents=True)
        self.vendors = {
            'fake_engine': {'repo': 'owner/engine-repo', 'commit': self.commits['owner/engine-repo'],
                            'engine': 'fake_engine'},
            'fake_dep': {'repo': 'owner/dep-repo', 'commit': self.commits['owner/dep-repo'],
                         'engine': 'fake_dep', 'import_root': 'src'}}
        self._write_manifest('fake_engine', requires=['fake_dep'])
        self._write_manifest('fake_dep')
        for key, vendor in self.vendors.items():
            Library.objects.create(key=key, name=key, version=vendor['commit'][:12], vendor=vendor)
        patcher = mock.patch.object(vendor_installer, 'repo_url', lambda repo: str(self.repos[repo]))
        patcher.start()
        self.addCleanup(patcher.stop)
        override = override_settings(BACKEND_VENDOR_DIR=self.vendor_root, BASE_DIR=self.corpus)
        override.enable()
        self.addCleanup(override.disable)
        from wama.common.manifests.builtin.library import forget_vendor_engines
        forget_vendor_engines()
        self.addCleanup(forget_vendor_engines)

    def _write_manifest(self, key, requires=()):
        manifest = {'manifest_kind': 'library', 'key': key, 'name': key, 'schema_version': '1.0',
                    'world': 'transverse', 'visibility': 'public', 'projects': [],
                    'source': {'type': 'authored', 'ref': f"github:{self.vendors[key]['repo']}"},
                    'requires': [{'kind': 'library', 'key': r} for r in requires],
                    'body': {'identity': {'version': 'a' * 12},
                             'install': {'vendor': self.vendors[key]}}}
        (self.corpus / 'manifests' / 'libraries' / f'{key}.json').write_text(
            json.dumps(manifest), encoding='utf-8')

    def test_the_plan_names_the_required_library_and_installs_nothing(self):
        res = install_library('fake_engine', apply=False)
        self.assertTrue(res['ok'], res)
        self.assertEqual(['fake_dep'], [r['key'] for r in res['plan']['requires']])
        self.assertTrue(res['plan']['requires'][0]['would_install'])
        self.assertFalse(self.vendor_root.exists())

    def test_the_required_library_is_installed_first_and_its_refusal_stops_everything(self):
        """2026-12-24 (Fabien : « une demande d'installation autorise ses librairies requises ») :
        installing an allowed library allows and installs what it requires ; a library not allowed
        installs nothing, its requirements included ; a requirement its own route refuses stops
        everything."""
        refused = install_library('fake_engine', apply=True)
        self.assertFalse(refused['ok'])
        self.assertFalse(self.vendor_root.exists(), 'nothing without the decision')
        self.assertFalse(Library.objects.get(key='fake_dep').is_allowed)
        Library.objects.filter(key='fake_engine').update(is_allowed=True)
        Library.objects.filter(key='fake_dep').update(vendor={**self.vendors['fake_dep'], 'commit': 'main'})
        refused = install_library('fake_engine', apply=True)
        self.assertFalse(refused['ok'])
        self.assertIn('fake_dep', refused['error'])
        self.assertFalse((self.vendor_root / 'fake_engine').exists(), "rien sans sa requise")
        Library.objects.filter(key='fake_dep').update(vendor=self.vendors['fake_dep'])
        res = install_library('fake_engine', apply=True)
        self.assertTrue(res['ok'], res.get('error'))
        self.assertTrue(Library.objects.get(key='fake_dep').is_allowed, 'allowed by the request')
        for key, vendor in self.vendors.items():
            self.assertEqual(vendor['commit'], _git(self.vendor_root / key, 'rev-parse', 'HEAD'))
        # Fresh reviewer, same day : a requirement already cloned at ANOTHER commit is not moved by
        # the request of another library (Fabien : « pas si ça […] change la version ») — refused
        # before anything, and not allowed.
        upstream = self.repos['owner/dep-repo']
        (upstream / 'src' / 'depmod.py').write_text('DEP = 8\n', encoding='utf-8', newline='\n')
        _git(upstream, 'commit', '-q', '-am', 'second')
        Library.objects.filter(key='fake_dep').update(
            is_allowed=False, vendor={**self.vendors['fake_dep'],
                                      'commit': _git(upstream, 'rev-parse', 'HEAD')})
        moved = install_library('fake_engine', apply=True)
        self.assertFalse(moved['ok'])
        self.assertIn('autre commit', moved['error'])
        self.assertFalse(Library.objects.get(key='fake_dep').is_allowed)
        self.assertEqual(self.vendors['fake_dep']['commit'],
                         _git(self.vendor_root / 'fake_dep', 'rev-parse', 'HEAD'), 'not moved')

    def test_the_engine_imports_the_code_of_its_required_clone(self):
        """Le geste commun `import_vendored` pose aussi le clone REQUIS, à son `import_root` ;
        `missing_packages` nomme un clone requis absent. Contre-épreuve : sans le `requires`, le
        moteur ne voit pas `depmod`."""
        import sys

        from wama.common.backends.base import BaseModelBackend
        from wama.common.manifests.builtin.library import required_vendor_roots

        class FakeEngine(BaseModelBackend):
            ENGINE, VENDORED, REQUIRED_PACKAGES = 'fake_engine', True, ()

        self.assertEqual([('fake_dep', self.vendor_root / 'fake_dep' / 'src')],
                         required_vendor_roots('fake_engine'))
        self.assertIn('vendor:fake_dep (manage.py install_library fake_dep)',
                      FakeEngine.missing_packages())
        Library.objects.update(is_allowed=True)
        self.assertTrue(install_library('fake_engine', apply=True)['ok'])
        self.assertEqual([], FakeEngine.missing_packages())
        saved = list(sys.path)
        self.addCleanup(lambda: (sys.path.__setitem__(slice(None), saved),
                                 [sys.modules.pop(m, None) for m in ('engine', 'depmod')]))
        self.assertEqual(7, FakeEngine.import_vendored('engine').VALUE)

        sys.path[:] = saved
        for name in ('engine', 'depmod'):
            sys.modules.pop(name, None)
        self._write_manifest('fake_engine')                      # contre-épreuve : plus de `requires`
        with self.assertRaises(ModuleNotFoundError):
            FakeEngine.import_vendored('engine')

    def test_a_circular_requires_stops_instead_of_looping(self):
        self._write_manifest('fake_dep', requires=['fake_engine'])
        Library.objects.update(is_allowed=True)
        res = install_library('fake_engine', apply=True)
        self.assertFalse(res['ok'])
        self.assertIn('circulaire', res['error'])


class VendoredEnginesCorpusTest(TestCase):
    """Les moteurs vendorisés sont DÉCLARÉS au corpus, et leur déclaration tient."""

    ENGINES = {'musetalk': 'musetalk_backend.py', 'codeformer': 'codeformer_backend.py',
               'triposr': 'image_to_3d_backend.py', 'mpfb': 'mpfb_backend.py', 'trellis2': 'trellis2_backend.py',
               'pixal3d': 'pixal3d_backend.py', 'mapanything': 'mapanything_backend.py'}

    def test_each_vendored_engine_has_a_valid_authored_manifest(self):
        base = Path(settings.BASE_DIR)
        for key, backend in self.ENGINES.items():
            manifest = extract_library(key)
            self.assertIsNotNone(manifest, key)
            self.assertEqual(manifest['source']['type'], 'authored', key)
            self.assertEqual(validate_library_body(manifest['body']), [], key)
            vendor = manifest['body']['install']['vendor']
            if vendor.get('patch'):
                self.assertTrue((base / vendor['patch']).is_file(), vendor['patch'])
            source = (base / 'wama' / 'common' / 'backends' / backend).read_text(encoding='utf-8')
            self.assertIn(f"ENGINE = '{vendor['engine']}'", source, key)

    def test_each_vendored_backend_says_so_and_reports_a_missing_clone(self):
        from wama.common.backends.manager import backend_for_engine
        for key in self.ENGINES:
            cls = backend_for_engine(key)
            self.assertIsNotNone(cls, key)
            self.assertTrue(cls.VENDORED, key)
            marker = f'vendor:{key} (manage.py install_library {key})'
            with override_settings(BACKEND_VENDOR_DIR='/nowhere'):
                self.assertIn(marker, cls.missing_packages(), key)
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / key / '.git').mkdir(parents=True)
                with override_settings(BACKEND_VENDOR_DIR=tmp):
                    self.assertNotIn(marker, cls.missing_packages(), key)

    def test_the_blender_extension_waits_for_its_host(self):
        """Une extension de Blender requiert l'hôte : sans lui, son backend se dit indisponible."""
        from wama.common.backends.manager import backend_for_engine
        from wama.common.manifests.builtin.library import ARCHIVE_MARKER
        host = 'vendor:blender (manage.py install_library blender)'
        with tempfile.TemporaryDirectory() as tmp, override_settings(BACKEND_VENDOR_DIR=tmp,
                                                                     PROGRAMS_DIR=tmp):
            (Path(tmp) / 'mpfb' / '.git').mkdir(parents=True)
            self.assertEqual([host], backend_for_engine('mpfb').missing_packages())
            (Path(tmp) / 'blender').mkdir()
            (Path(tmp) / 'blender' / ARCHIVE_MARKER).write_text('{}', encoding='utf-8')
            self.assertEqual([], backend_for_engine('mpfb').missing_packages())

    def test_a_backend_that_is_not_vendored_never_reports_a_clone(self):
        """Contre-épreuve : la vérification ne vaut que pour les moteurs DÉCLARÉS vendorisés."""
        from wama.common.backends.manager import backend_for_engine
        cls = backend_for_engine('talkinghead')
        self.assertFalse(cls.VENDORED)
        with override_settings(BACKEND_VENDOR_DIR='/nowhere'):
            self.assertFalse([m for m in cls.missing_packages() if m.startswith('vendor:')])

    def test_a_validated_vendor_library_extracts_before_reaching_the_corpus(self):
        """« Valider » projette au registre PUIS exporte au corpus : l'export d'une PREMIÈRE
        librairie vendorisée doit trouver son manifeste au registre (2026-10-01, YuE)."""
        key = 'never_in_corpus_engine'
        manifest = {'manifest_kind': 'library', 'key': key, 'name': 'Never', 'schema_version': '1.0',
                    'world': 'transverse', 'visibility': 'public', 'projects': [],
                    'body': {'identity': {'version': 'a' * 12, 'license': 'MIT'},
                             'install': {'vendor': _valid_vendor(engine=key)},
                             'dependencies': ['torch']}}
        self.assertIsNone(extract_library(key), 'contre-épreuve : rien avant la projection')
        write_back_library(manifest, apply=True)
        extracted = extract_library(key)
        self.assertEqual(extracted['body']['install']['vendor']['engine'], key)
        self.assertEqual(validate_library_body(extracted['body']), [])
        self.assertEqual(write_back_library(extracted)['would_change'], [],
                         "l'aller-retour registre → manifeste → registre ne change rien")

    def test_a_validated_library_reaches_the_corpus_before_it_is_installed(self):
        """2026-12-27 (trimesh) : the export reads the INSTALLED package ; it wrote nothing and the gate said « écrit »."""
        from wama.common.manifests import corpus
        manifest = {'manifest_kind': 'library', 'key': 'not-installed-lib', 'body': {}}
        with override_settings(MANIFEST_CORPUS_SYNC=True), \
                mock.patch.object(corpus, 'system_manifest', return_value=manifest), \
                mock.patch.object(corpus, 'write_library', return_value='écrit') as write, \
                mock.patch('django.core.management.call_command') as export:
            self.assertEqual('écrit', corpus.follow('not-installed-lib', 'library'))
            write.assert_called_once_with(manifest)
            export.assert_not_called()
            with mock.patch('wama.common.manifests.builtin.library.extract_library', return_value=manifest):
                corpus.follow('not-installed-lib', 'library')
            export.assert_called_once()                        # installed : the export reads the package

    def test_an_authored_pip_library_keeps_what_its_package_does_not_say(self):
        """2026-10-16 : un manifeste PyPI écrit à la main porte `constraints.no_deps` ; ré-extrait du
        paquet installé, il le perdait — l'export ne doit pas le remplacer."""
        for key in ('muscriptor', 'beat-this', 'rotary-embedding-torch'):
            manifest = extract_library(key)
            self.assertEqual('authored', manifest['source']['type'], key)
            self.assertIs(True, manifest['body']['constraints'].get('no_deps'), key)
            self.assertEqual([], validate_library_body(manifest['body']), key)

    def test_a_pip_library_still_goes_through_pip(self):
        """Contre-épreuve : la délégation ne capte que les librairies vendorisées."""
        Library.objects.create(key='some-pip-lib', name='x', pip_spec='some-pip-lib==1.0')
        with mock.patch('wama.model_manager.services.vendor_installer.install_vendor') as vendor, \
                mock.patch('wama.model_manager.services.model_installer.simuler_installation',
                           return_value={'ok': True}):
            res = install_library('some-pip-lib', apply=False)
        vendor.assert_not_called()
        self.assertEqual(res['plan']['spec'], 'some-pip-lib==1.0')
        json.dumps(res, default=str)
