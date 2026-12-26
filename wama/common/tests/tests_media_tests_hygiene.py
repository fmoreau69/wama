"""Hygiène des MÉDIAS DE TEST (question de Fabien, 2026-09-13) : la suite écrit dans
`media_tests/` (sœur de `media/`, jamais dedans), les exécutions orphelines s'y balaient, et
les témoins du nocturne se reconnaissent à leur NOM — y compris dans le dossier temporaire."""
import os
import shutil
import tempfile
import time
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from wama.common import runners


class LesMediasDeTestVivent_HORS_DeMediaTest(SimpleTestCase):
    def test_le_dossier_des_tests_est_une_soeur_de_media_jamais_un_enfant(self):
        racine = Path(settings.BASE_DIR) / runners.DOSSIER_MEDIAS_DE_TEST
        media = Path(settings.BASE_DIR) / 'media'
        self.assertEqual(racine.parent, media.parent)
        self.assertFalse(str(racine.resolve()).startswith(str(media.resolve()) + os.sep))

    def test_cette_execution_ecrit_bien_sous_media_tests(self):
        """Le runner a redirigé MEDIA_ROOT : ce test tourne DANS un `run-*` de media_tests."""
        self.assertIn(runners.DOSSIER_MEDIAS_DE_TEST, Path(settings.MEDIA_ROOT).parts)
        self.assertTrue(Path(settings.MEDIA_ROOT).name.startswith('run-'))


class BalayageDesRunsOrphelinsTest(SimpleTestCase):
    def setUp(self):
        self.racine = Path(tempfile.mkdtemp(prefix='mt_'))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.racine, ignore_errors=True)

    def _run(self, nom, vide=True, age_s=0):
        d = self.racine / nom
        d.mkdir()
        if not vide:
            (d / 'x.txt').write_text('x')
        t = time.time() - age_s
        os.utime(d, (t, t))
        return d

    def test_vide_ou_vieux_est_balaye_recent_et_plein_est_garde(self):
        from unittest.mock import patch
        vide = self._run('run-vide')
        vieux = self._run('run-vieux', vide=False, age_s=runners.RUN_ORPHELIN_APRES_S + 60)
        vivant = self._run('run-vivant', vide=False, age_s=60)
        etranger = self.racine / 'pas-un-run'
        etranger.mkdir()
        # `_supprimer_sans_risque` exige que la racine soit `BASE_DIR/media_tests` : on la
        # fait pointer sur la racine JETABLE de ce test pour mesurer le tri, pas la garde.
        with patch.object(runners.settings, 'BASE_DIR', str(self.racine.parent)), \
             patch.object(runners, 'DOSSIER_MEDIAS_DE_TEST', self.racine.name):
            n = runners.balayer_runs_orphelins(self.racine)
        self.assertEqual(n, 2)
        self.assertFalse(vide.exists())
        self.assertFalse(vieux.exists())
        self.assertTrue(vivant.exists(), 'une campagne concurrente ne se balaie JAMAIS')
        self.assertTrue(etranger.exists())


def _names_media_root(node) -> bool:
    """`settings.MEDIA_ROOT`, possibly wrapped (`Path(…)`, `str(…)`, `Path(…).resolve()`)."""
    import ast
    while True:
        if isinstance(node, ast.Attribute) and node.attr == 'MEDIA_ROOT':
            return True
        if isinstance(node, ast.Call) and len(node.args) == 1:   # `os.path.join(…, 'x')` : a child
            node = node.args[0]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            node = node.func.value
        else:
            return False


def _code_trees(needles=(), tests=True):
    """`(chemin relatif, arbre AST)` du code des trois mondes (hors migrations et code vendorisé),
    pour les fichiers qui contiennent l'un des `needles` ; `tests=False` écarte les fichiers et
    dossiers de tests."""
    import ast
    base = Path(settings.BASE_DIR)
    for root in ('wama', 'wama_lab', 'wama_data'):
        for path in (base / root).rglob('*.py'):
            parts = set(path.parts)
            if 'migrations' in parts or 'vendor' in parts:
                continue
            if not tests and ('tests' in parts or path.name.startswith('test')):
                continue
            source = path.read_text(encoding='utf-8', errors='replace')
            if needles and not any(needle in source for needle in needles):
                continue
            yield path.relative_to(base).as_posix(), ast.parse(source)


def _called_name(node) -> str:
    """Le nom appelé par un `ast.Call` (`f(…)` ou `x.f(…)`)."""
    return getattr(node.func, 'attr', getattr(node.func, 'id', ''))


def _media_root_removals(source: str) -> list:
    """Lines where `MEDIA_ROOT`, read at that moment, is handed to `rmtree` — called directly or
    registered with `addCleanup` / `addClassCleanup`."""
    import ast
    lines = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, 'attr', getattr(node.func, 'id', ''))
        if name == 'rmtree' and node.args and _names_media_root(node.args[0]):
            lines.append(node.lineno)
        elif (name in ('addCleanup', 'addClassCleanup') and len(node.args) >= 2
              and getattr(node.args[0], 'attr', getattr(node.args[0], 'id', '')) == 'rmtree'
              and _names_media_root(node.args[1])):
            lines.append(node.lineno)
    return lines


class NothingRemovesMediaRootReadOnTheFlyTest(SimpleTestCase):
    """2026-10-27 : every user's media was deleted by `addCleanup(shutil.rmtree,
    settings.MEDIA_ROOT, True)` in a test class that had lost its `override_settings`, run by a
    script outside the test runner. Whatever MEDIA_ROOT names at that moment gets removed : the
    throwaway folder is removed by the PATH the test created, never by the setting."""

    def test_no_code_hands_media_root_to_rmtree(self):
        base = Path(settings.BASE_DIR)
        found = []
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (base / root).rglob('*.py'):
                if 'migrations' in path.parts or 'vendor' in path.parts:
                    continue
                source = path.read_text(encoding='utf-8', errors='replace')
                if 'MEDIA_ROOT' not in source or 'rmtree' not in source:
                    continue
                found += [f'{path.relative_to(base)}:{n}' for n in _media_root_removals(source)]
        self.assertEqual([], found)

    def test_the_scan_sees_each_form_of_the_fault(self):
        for line in ('shutil.rmtree(settings.MEDIA_ROOT)',
                     'shutil.rmtree(Path(settings.MEDIA_ROOT).resolve(), ignore_errors=True)',
                     'self.addCleanup(shutil.rmtree, settings.MEDIA_ROOT, True)',
                     'self.addCleanup(rmtree, str(settings.MEDIA_ROOT))'):
            self.assertEqual([1], _media_root_removals(line), line)
        for line in ('self.addCleanup(shutil.rmtree, self.media, True)',
                     "shutil.rmtree(os.path.join(settings.MEDIA_ROOT, 'smoke'))"):
            self.assertEqual([], _media_root_removals(line), line)

    def test_rmtree_is_never_imported_by_name(self):
        """`from shutil import rmtree` binds the ORIGINAL function at import, before
        `CommonConfig.ready()` wraps it : the process guard (`media_guard`) would not see it."""
        import ast
        found = [f'{path}:{node.lineno}' for path, tree in _code_trees(('shutil',))
                 for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module == 'shutil'
                 and any(alias.name in ('rmtree', '*') for alias in node.names)]
        self.assertEqual([], found)

    def test_no_code_freezes_a_media_setting_at_import(self):
        """`from wama.settings import MEDIA_ROOT` (or a value derived from it) is read ONCE, at
        import — the runner's redirection never reaches it, and a test writes into the real
        `media/` (2026-10-27 : `media/anonymizer/` created during the full suite by a detector
        built without folders). Read `django.conf.settings` at call time."""
        import ast
        found = [f'{path}:{node.lineno}' for path, tree in _code_trees(('settings import',))
                 for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[-1] == 'settings'
                 and (node.module or '').split('.')[0] in ('wama', 'settings')
                 and any(alias.name.startswith('MEDIA') for alias in node.names)]
        self.assertEqual([], found)

    def test_the_default_folders_of_a_detector_follow_the_current_media_root(self):
        from wama.common.backends.detection_base import DetectionBackend
        root = Path(tempfile.mkdtemp(prefix='wama_detector_'))
        self.addCleanup(shutil.rmtree, root, True)
        with self.settings(MEDIA_ROOT=str(root)):
            source, destination = DetectionBackend.working_dirs()
        self.assertEqual((str(root / 'anonymizer' / 'input'), str(root / 'anonymizer' / 'output')),
                         (source, destination))
        self.assertTrue(Path(source).is_dir() and Path(destination).is_dir())

    def test_no_code_plays_a_test_suite_outside_manage_py_test(self):
        """The nightly played the `wama_data` suites IN PROCESS (`run_suite`) on the real settings
        until 2026-10-27 : a suite runs by `manage.py test` (`nightly_suite._run_label`), never by
        a runner built in the code. Test files are left out — they exercise the guard itself."""
        import ast
        played = {'TextTestRunner', 'run_suite', 'get_runner', 'run_tests'}
        found = [f'{path}:{node.lineno}' for path, tree in _code_trees(played, tests=False)
                 for node in ast.walk(tree)
                 if isinstance(node, ast.Call) and _called_name(node) in played]
        self.assertEqual([], found)


class LesTemoinsSeReconnaissentAuNomTest(TestCase):
    def test_la_fixture_du_studio_vit_chez_le_compte_de_test_et_porte_le_prefixe(self):
        from wama.studio import nightly_scenarios as ns
        self.assertTrue(ns._ENTREE_NOM.startswith('wama_temoin_'))

        class U:
            pk = 424242
        # sans ffmpeg : on ne génère rien, on ne lit que le CHEMIN décidé
        from unittest.mock import patch
        with patch.object(ns.os.path, 'exists', return_value=True):
            rel = ns._entree('/nulle/part', U())
        self.assertEqual(rel, f'users/424242/temp/{ns._ENTREE_NOM}')

    def test_le_balayage_couvre_aussi_le_dossier_temporaire_de_notre_seul_prefixe(self):
        from wama.common.services.nightly_tests import sweep_test_witnesses
        tmp = Path(tempfile.gettempdir())
        notre = tmp / f'wama_temoin_hygiene_{os.getpid()}.txt'
        autre = tmp / f'tmp_export_hygiene_{os.getpid()}.txt'
        notre.write_text('x'); autre.write_text('x')
        try:
            sweep_test_witnesses()
            self.assertTrue(notre.exists(), "un témoin récent peut servir à un scénario en cours")
            for p in (notre, autre):
                os.utime(p, (0, 0))
            sweep_test_witnesses()
            self.assertFalse(notre.exists(), 'notre témoin est balayé')
            self.assertTrue(autre.exists(), "un fichier qui n'est pas à nous ne l'est jamais")
        finally:
            for p in (notre, autre):
                p.unlink(missing_ok=True)

    def _asset(self, owner, name, hours=48):
        """One media library row of `owner`, `hours` old, carrying a file named `name`."""
        from datetime import timedelta
        from django.core.files.base import ContentFile
        from django.utils import timezone
        from wama.media_library.models import UserAsset
        row = UserAsset(user=owner, name=name, asset_type='document')
        row.file.save(name, ContentFile(b'x'), save=True)
        UserAsset.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(hours=hours))
        return UserAsset.objects.get(pk=row.pk)

    def _tester(self):
        from django.contrib.auth import get_user_model
        from wama.common.services.nightly_tests import TEST_USERNAME
        return get_user_model().objects.create_user(TEST_USERNAME, password='x')

    def test_the_sweep_never_removes_a_file_a_row_still_carries(self):
        from wama.common.services.nightly_tests import sweep_test_witnesses
        row = self._asset(self._tester(), 'wama_temoin_carried.txt')
        carried = Path(row.file.path)
        from django.conf import settings
        orphan = Path(settings.MEDIA_ROOT) / 'users' / str(row.user_id) / 'wama_temoin_orphan.txt'
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_text('x')
        sweep_test_witnesses()
        self.assertTrue(carried.exists(), 'the file leaves with its row, never before it')
        self.assertFalse(orphan.exists())

    def test_a_leftover_is_a_witness_only_when_every_proof_holds(self):
        """Belonging to a test account proves nothing : a working copy of a real session and copies of
        real media lived there on 2026-12-25. Everything short of all the proofs is for a person."""
        from django.contrib.auth import get_user_model
        from wama.common.models import ScopedVisibility
        from wama.common.services.nightly_tests import witness_leftovers
        tester = self._tester()
        person = get_user_model().objects.create_user('someone', password='x')
        proven = self._asset(tester, 'wama_temoin_left.txt')
        real_media = self._asset(tester, 'holiday.txt')
        shared = self._asset(tester, 'wama_temoin_shared.txt')
        type(shared).objects.filter(pk=shared.pk).update(visibility=ScopedVisibility.VIS_PUBLIC)
        self._asset(tester, 'wama_temoin_running.txt', hours=1)     # a scenario may be playing
        self._asset(person, 'wama_temoin_theirs.txt')               # not a test account
        found = witness_leftovers()
        self.assertEqual([str(proven.pk)], [row['pk'] for row in found['witnesses']])
        self.assertEqual([str(real_media.pk), str(shared.pk)], [row['pk'] for row in found['to_judge']])
        self.assertEqual(5, type(proven).objects.count(), 'a listing removes nothing')

    def test_only_the_proven_witnesses_are_removed(self):
        """Fabien, 2026-12-25 : the proven ones leave by themselves, nothing else ever does."""
        from unittest import mock
        from wama.common.services import nightly_tests
        from wama.common.services.nightly_tests import remove_proven_witnesses, sweep_test_witnesses
        tester = self._tester()
        proven = self._asset(tester, 'wama_temoin_left.txt')
        kept = [self._asset(tester, 'holiday.txt'), self._asset(tester, 'wama_temoin_running.txt', hours=1)]
        removed = remove_proven_witnesses()
        self.assertEqual([str(proven.pk)], [row['pk'] for row in removed])
        self.assertEqual(['wama_temoin_left.txt'], [Path(f).name for f in removed[0]['files']], 'the trace')
        sweep_test_witnesses()
        self.assertFalse(Path(proven.file.path).exists())
        self.assertEqual({r.pk for r in kept}, set(type(proven).objects.values_list('pk', flat=True)))
        self.assertTrue(all(Path(r.file.path).exists() for r in kept))
        # Judged AGAIN when it leaves : a listing already out of date removes nothing.
        stale = {'witnesses': [{'model': kept[0]._meta.label, 'pk': str(kept[0].pk)}], 'to_judge': []}
        with mock.patch.object(nightly_tests, 'witness_leftovers', return_value=stale):
            self.assertEqual([], remove_proven_witnesses())
        self.assertTrue(type(proven).objects.filter(pk=kept[0].pk).exists())

    def _card(self, tester, **fields):
        """One two-day-old card of `tester`, whose only file bears a witness name."""
        from datetime import timedelta
        from django.core.files.base import ContentFile
        from django.utils import timezone
        from wama.composer.models import ComposerGeneration
        card = ComposerGeneration(user=tester, prompt='x', **fields)
        card.audio_output.save('wama_temoin_card.wav', ContentFile(b'x'), save=True)
        ComposerGeneration.objects.filter(pk=card.pk).update(created_at=timezone.now() - timedelta(days=2))
        return card

    def test_what_a_removal_would_carry_away_must_be_a_witness_too(self):
        """A name proves the row, not what hangs on it : a real file in the common table of inputs, a card
        derived from it, a shared batch — each one leaves the row to a person."""
        from unittest import mock
        from django.core.files.base import ContentFile
        from wama.common.models import ElementInput
        from wama.common.services import nightly_tests, sharing
        from wama.common.services.process_runs import address
        from wama.common.utils import batch_common
        tester = self._tester()
        plain, holding, origin = self._card(tester), self._card(tester), self._card(tester)
        entry = ElementInput(**address(holding), user=tester, port='reference')
        entry.file.save('my_song.wav', ContentFile(b'x'), save=True)
        derived = self._card(tester, derived_from=origin)
        type(derived).objects.filter(pk=derived.pk).update(audio_output='users/1/composer/output/real.wav')
        found = nightly_tests.witness_leftovers()
        self.assertEqual([str(plain.pk)], [row['pk'] for row in found['witnesses']])
        self.assertEqual({str(c.pk) for c in (holding, origin, derived)},
                         {row['pk'] for row in found['to_judge']})
        lot = object()
        with mock.patch.object(batch_common, 'batch_of', return_value=lot), \
                mock.patch.object(sharing, 'is_shared', side_effect=lambda element: element is lot):
            self.assertEqual([], nightly_tests.remove_proven_witnesses())
        self.assertTrue(type(plain).objects.filter(pk=plain.pk).exists())
