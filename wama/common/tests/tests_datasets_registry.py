"""The registry of DATASETS (2026-12-04, decision of Fabien; `WAMA_APPRENTISSAGE §8quater`).

Everything is read from the authored `dataset` manifests (`manifests/datasets/`). These guards loop
over the corpus and the vocabularies: a dataset added tomorrow enters them without a line of test.
"""
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama import tool_api
from wama.common.manifests import validate
from wama.common.manifests.builtin import dataset as kind
from wama.common.services import datasets


def _body(source=None, **card):
    return {'source': {'type': 'share', 'ref': 'sources/x/v1', 'license': 'mit', **(source or {})},
            'subjects': ['face'], **card}


def _dataset(license='mit', parents=(), **card):
    return {'key': 'x', 'body': _body({'license': license},
            derived_from=[{'dataset': p, 'evidence': 'files'} for p in parents], **card)}


class DatasetCardValidationTest(SimpleTestCase):
    """What the kind accepts: closed vocabularies, and a licence that is always written."""

    def errors(self, body):
        return kind.validate_dataset_body(body)

    def test_an_image_dataset_needs_neither_signals_nor_axes(self):
        self.assertEqual([], self.errors(_body()))
        bare = _body()
        del bare['subjects']
        self.assertTrue(any('dataset vide' in e for e in self.errors(bare)))

    def test_a_licence_is_written_and_an_unknown_one_says_what_was_searched(self):
        absent = _body()
        del absent['source']['license']
        self.assertTrue(any('source.license manquant' in e for e in self.errors(absent)))
        self.assertTrue(any('license_origin' in e for e in self.errors(_body({'license': ''}))))
        self.assertEqual([], self.errors(_body({'license': '', 'license_origin': 'searched'})))

    def test_only_a_set_made_of_others_takes_the_licence_of_its_sources(self):
        own = {'license': kind.INHERITED_LICENSE}
        self.assertTrue(any('derived_from' in e for e in self.errors(_body(own))))
        self.assertEqual([], self.errors(_body(own, derived_from=[{'dataset': 'y', 'evidence': 'files'}])))

    def test_a_dataset_of_the_share_is_never_a_machine_path(self):
        for ref in ('/mnt/shares/x', 'D:/x', '\\\\server\\x', 'sources/../../x', 'elsewhere/x'):
            with self.subTest(ref=ref):
                self.assertTrue(self.errors(_body({'ref': ref})))
        for area in kind.SHARE_AREAS:
            self.assertEqual([], self.errors(_body({'ref': f'{area}/x'})))

    def test_every_closed_vocabulary_turns_an_unknown_word_away(self):
        wrong = {
            'state': _body({'state': 'zzz'}), 'role': _body({'splits': {'a': {'role': 'zzz'}}}),
            'count': _body({'splits': {'a': {'role': 'test', 'count': '3'}}}),
            'subject': _body(subjects=['zzz']), 'task': _body(tasks=['zzz']),
            'format': _body(annotations={'format': 'zzz'}), 'personal': _body(personal_data='zzz'),
            'evidence': _body(derived_from=[{'dataset': 'y', 'evidence': 'zzz'}]),
            'model': _body(trained_models=[{'model': 'm'}]), 'issue': _body(issues=['']),
            'overlap': _body(overlaps=[{'dataset': 'y', 'photos': 2}]), 'name in weights': _body(cited_as=['']),
            # The USAGE constraints (2026-12-19, `WAMA_QUALITE §10.13` M5) : a constraint, a value.
            'usage constraint': _body(usage={'zzz': 'one'}),
            'usage value': _body(usage={'sound': ['close_talk', 'zzz']}),
            # The NATURE of a stream (2026-12-25) : for the whole stream, or one per column.
            'nature': _body(signals=[{'id': 's', 'data_type': 'timeseries', 'nature': 'zzz'}]),
            'nature of a column': _body(signals=[{'id': 's', 'data_type': 'timeseries',
                                                  'nature': {'a': 'cardiac', 'b': 'zzz'}}]),
        }
        for name, body in wrong.items():
            with self.subTest(field=name):
                self.assertEqual(1, len(self.errors(body)), self.errors(body))


class EffectiveLicenceTest(SimpleTestCase):
    """The licence that HOLDS for a merged set is computed: labels have been wrong (2026-12-04)."""

    def family(self, corpus, key):
        from wama.common.services.license_audit import qualifier
        return qualifier(datasets.license_expression(key, corpus))['famille']

    def test_a_merged_set_takes_the_strictest_licence_it_is_made_of(self):
        corpus = {'free': _dataset('cc-by-4.0'), 'closed': _dataset('cc-by-nc-nd'),
                  'copy': _dataset('cc-by-4.0', ['closed']),
                  'merged': _dataset(kind.INHERITED_LICENSE, ['free', 'copy'])}
        self.assertEqual('Non commerciale', self.family(corpus, 'copy'))
        self.assertEqual('Non commerciale', self.family(corpus, 'merged'))
        self.assertEqual('Permissive', self.family(corpus, 'free'))     # counter-check

    def test_a_hole_in_the_chain_is_never_a_green_light(self):
        for corpus in ({'m': _dataset('mit', ['gone'])},
                       {'m': _dataset('mit', ['silent']), 'silent': _dataset('')},
                       {'m': _dataset('', ['free']), 'free': _dataset('mit')},       # searched, not found
                       {'m': _dataset(kind.INHERITED_LICENSE, ['m'])}):
            self.assertIn('unknown', datasets.license_expression('m', corpus))
            self.assertEqual('Inconnue', self.family(corpus, 'm'))

    def test_the_authors_of_the_sources_are_named(self):
        corpus = {'a': _dataset(), 'b': _dataset(parents=['a']), 'c': _dataset(parents=['b', 'a'])}
        corpus['a']['body']['source']['author'], corpus['b']['body']['source']['author'] = 'Ann', 'Bob'
        self.assertEqual('Bob ; Ann', datasets.authors('c', corpus))
        self.assertEqual('Ann', datasets.authors('a', corpus))

    def test_a_loop_ends(self):
        corpus = {'a': _dataset('mit', ['b']), 'b': _dataset('mit', ['a'])}
        self.assertEqual(['b'], datasets.ancestors('a', corpus))

    def test_a_link_to_nothing_is_told(self):
        corpus = {'a': _dataset('mit', ['gone', 'b']), 'b': _dataset('mit', ['b'])}
        self.assertEqual([('a', 'gone'), ('b', 'b')], datasets.unresolved_links(corpus))
        corpus = {'a': _dataset(overlaps=[{'dataset': 'gone', 'photos': 2}])}
        self.assertEqual([('a', 'gone')], datasets.unresolved_links(corpus))


class SeenInTrainingTest(SimpleTestCase):

    def test_a_model_trained_on_what_a_bench_set_is_made_of_is_known(self):
        corpus = {'origin': _dataset(trained_models=[{'model': 'app:m', 'evidence': 'weights'}]),
                  'bench_set': _dataset(parents=['origin'], benchmarks=['b_v1']),
                  'other': _dataset(benchmarks=['c_v1'])}
        self.assertEqual({'app:m': 'weights'}, datasets.seen_in_training('b_v1', corpus))
        self.assertEqual({}, datasets.seen_in_training('c_v1', corpus))
        corpus['merged'] = _dataset(parents=['other'], trained_models=[{'model': 'app:n', 'evidence': 'w'}])
        self.assertEqual({'app:n': 'w'}, datasets.seen_in_training('c_v1', corpus), 'a merge that holds it')

    def test_shared_photos_count_whichever_card_says_it(self):
        for side in ('bench_set', 'trained_on'):
            corpus = {'bench_set': _dataset(benchmarks=['b_v1']),
                      'trained_on': _dataset(trained_models=[{'model': 'app:m', 'evidence': 'w'}])}
            self.assertEqual({}, datasets.seen_in_training('b_v1', corpus))
            other = {'bench_set': 'trained_on', 'trained_on': 'bench_set'}[side]
            corpus[side]['body']['overlaps'] = [{'dataset': other, 'photos': 3, 'parts': {}}]
            corpus['merged'] = _dataset(parents=['trained_on'],
                                        trained_models=[{'model': 'app:merged', 'evidence': 'w'}])
            with self.subTest(side=side):
                self.assertEqual({'app:m': 'w', 'app:merged': 'w'}, datasets.seen_in_training('b_v1', corpus))

    def test_weights_that_cite_a_dataset_must_be_on_its_card(self):
        """2026-12-04: five plate models had been trained on the set that measures them, card silent."""
        corpus = {'faces': _dataset(cited_as=['faces.yaml'], trained_models=[{'model': 'app:known', 'evidence': 'w'}]),
                  'quiet': _dataset()}
        trainings = {'app:known': '/x/Faces.yaml', 'app:new': '/y/Faces.yaml', 'app:other': 'coco.yaml'}
        self.assertEqual([('faces', 'app:new', '/y/Faces.yaml')], datasets.unlisted_trainings(trainings, corpus))

    def test_an_onnx_export_says_what_trained_it(self):
        import onnx
        from wama.model_manager.services.weights_metadata import read_metadata
        read = []
        for text in ('Ultralytics YOLO11l model trained on /d/Plates-11/data.yaml', 'A detector'):
            model = onnx.helper.make_model(onnx.helper.make_graph([], 'g', [], []))
            onnx.helper.set_model_props(model, {'description': text})
            with tempfile.TemporaryDirectory() as folder:
                onnx.save(model, f'{folder}/m.onnx')
                read.append(read_metadata(f'{folder}/m.onnx')['train_data'])
        self.assertEqual(['/d/Plates-11/data.yaml', None], read)

    def test_the_bench_says_it_next_to_the_score(self):
        from wama.model_manager.management.commands import bench
        row = {'model': 'app:m', 'name': 'm', 'outputs': 1, 'mean_confidence': None, 'inference_s': 1,
               'vram_gb': 1, 'saturated': False, 'error': None, 'scale': 2, 'lpips': .1}
        with tempfile.NamedTemporaryFile(suffix='.json') as sample, \
                mock.patch.object(bench, 'models_for_task', return_value=['m']), \
                mock.patch.object(bench, 'run_bench', return_value=[row, {**row, 'model': 'app:n'}]), \
                mock.patch('wama.model_manager.services.bench.benchmark_reference',
                           return_value=sample.name), \
                mock.patch.object(datasets, 'seen_in_training', return_value={'app:m': 'read in weights'}):
            out = StringIO()
            call_command('bench', task='upscale', benchmark='b_v1', stdout=out)
        warned = [line for line in out.getvalue().splitlines() if 'entraine sur ce jeu' in line]
        self.assertEqual(1, len(warned), out.getvalue())
        self.assertIn('app:m', warned[0])


class _FakeShare(SimpleTestCase):
    """A share of two datasets and one bench, and `check_datasets` played on it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for path in ('sources/here/v1', 'derived/made', 'benchmarks/b_v1'):
            (self.root / path).mkdir(parents=True)
        (self.root / 'benchmarks/b_v1/reference.json').write_text('{}')
        (self.root / 'sources/here/v1/a.jpg').write_bytes(b'12345')
        self.corpus = {'here': _dataset(benchmarks=['b_v1']), 'made': _dataset(parents=['here'])}
        self.corpus['here']['body']['source']['ref'] = 'sources/here/v1'
        self.corpus['made']['body']['source']['ref'] = 'derived/made'

    def check(self, *keys, options=()):
        out = StringIO()
        with mock.patch.object(datasets, 'manifests', return_value=self.corpus), \
                mock.patch.object(datasets, 'share_root', return_value=str(self.root)), \
                mock.patch.object(datasets, 'write_report') as written:
            try:
                call_command('check_datasets', *(['--fingerprint', *keys] if keys else []), *options, stdout=out)
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), written.called


class ShareControlTest(_FakeShare):
    """`check_datasets`: the corpus against the share, read only, with three different answers."""

    def test_everything_in_place(self):
        self.assertEqual((0, True), self.check()[::2])

    def test_what_is_missing_on_either_side_is_named(self):
        (self.root / 'derived/made').rmdir()
        (self.root / 'sources/nobody/v2').mkdir(parents=True)
        (self.root / 'benchmarks/b_v1/reference.json').unlink()
        code, text, _ = self.check()
        self.assertEqual(1, code)
        for told in ('made : dossier absent', 'sources/nobody/v2 : rangé', 'banc « b_v1 »'):
            self.assertIn(told, text)

    def test_a_silent_share_says_nothing_about_the_datasets(self):
        """The last report is kept: an unplugged share would otherwise make every dataset vanish."""
        self.root = self.root / 'unplugged'
        code, _text, written = self.check()
        self.assertEqual((3, False), (code, written))

    def test_the_fingerprint_sees_a_file_that_left_and_not_our_own_label(self):
        source = self.corpus['here']['body']['source']
        folder = self.root / source['ref']
        source['fingerprint'] = datasets.listing_fingerprint(folder)
        self.assertEqual(1, source['fingerprint']['files'])
        (folder / 'README.wama.md').write_text('our label')
        (folder / 'Thumbs.db').write_text('left by a file explorer')
        self.assertEqual(0, self.check('here')[0])
        (folder / 'a.jpg').write_bytes(b'1234')
        self.assertEqual(1, self.check('here')[0])

    def test_weights_that_say_nothing_are_counted(self):
        for trainings, told, expected in ((({}, ['app:m']), 'autre hôte', 1), (({'app:n': 'x'}, ['app:m']), 'app:m', 0)):
            with mock.patch.object(datasets, 'trainings_in_weights', return_value=trainings):
                code, text, _ = self.check(options=('--weights',))
            self.assertEqual(expected, code)
            self.assertIn(told, text)

    def test_the_fingerprint_is_the_one_written_when_the_share_was_tidied(self):
        """`path<TAB>size<NEWLINE>`, sorted: the records of 2026-12-01 are compared to it."""
        import hashlib
        self.assertEqual(hashlib.sha256(b'a.jpg\t5\n').hexdigest(),
                         datasets.listing_fingerprint(self.root / 'sources/here/v1')['listing_sha256'])


class AcquireTest(_FakeShare):
    """`datasets.acquire` (2026-12-20): a published dataset enters the share by its manifest — pinned
    revision, every file checked against the digest the Hub publishes BEFORE it is put in place, the
    place never rewritten, a passing refusal of the source retried (the 429 that stopped FLORES+)."""

    REVISION = 'a' * 40
    FILES = {'devtest/fra_Latn.jsonl': b'{"text": "Bonjour"}\n', 'README.md': b'# card\n'}

    def setUp(self):
        super().setUp()
        self.corpus['pub'] = _dataset()
        self.corpus['pub']['body']['source'].update(
            ref='sources/pub/aaaaaaaa', origin='https://huggingface.co/datasets/org/pub',
            version=self.REVISION)

    @staticmethod
    def _sibling(name, data):
        import hashlib
        from types import SimpleNamespace
        blob = hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()
        return SimpleNamespace(rfilename=name, size=len(data), blob_id=blob, lfs=None)

    def acquire(self, *, served=None, published=None, failures=(), apply=True):
        served = dict(self.FILES if served is None else served)
        published = [self._sibling(n, d) for n, d in (self.FILES if published is None else published).items()]
        failures = list(failures)

        def download(repo, name, **kwargs):
            """One file at a time; a file the Hub does not serve answers like the Hub: it raises."""
            if failures:
                raise failures.pop(0)
            self.asked = {'repo_id': repo, **kwargs}
            (Path(kwargs['local_dir']) / '.cache/huggingface').mkdir(parents=True, exist_ok=True)
            if name not in served:
                return None
            path = Path(kwargs['local_dir']) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(served[name])
            return str(path)

        with mock.patch('wama.model_manager.services.prospector.hub_files', return_value=published), \
                mock.patch('huggingface_hub.hf_hub_download', side_effect=download) as pulled, \
                mock.patch('wama.common.utils.network_retry.time.sleep') as self.slept:
            result = datasets.acquire('pub', apply=apply, corpus=self.corpus, root=self.root)
        return result, pulled

    def test_the_dataset_lands_in_place_checked_and_labelled(self):
        result, _ = self.acquire()
        target = self.root / 'sources/pub/aaaaaaaa'
        self.assertTrue(result['ok'], result)
        self.assertEqual(('org/pub', 'dataset', self.REVISION),
                         (self.asked['repo_id'], self.asked['repo_type'], self.asked['revision']))
        self.assertEqual({'against': 'published', 'count': 2}, result['verified'])
        self.assertEqual(self.FILES['devtest/fra_Latn.jsonl'], (target / 'devtest/fra_Latn.jsonl').read_bytes())
        self.assertFalse((target / '.cache').exists())
        self.assertIn(self.REVISION, (target / datasets.CARD_FILE).read_text(encoding='utf-8'))
        # The fingerprint to copy into the card is the one `check_datasets --fingerprint` recounts.
        self.assertEqual(datasets.listing_fingerprint(target), result['fingerprint'])
        self.assertEqual([], list((self.root / datasets.INCOMING).iterdir()))
        # 2026-12-21 (Fabien : « ok pour MOVES.csv ») : the move from the drop zone is written to the
        # share's correspondence table, in the format of the earlier moves.
        import csv
        rows = list(csv.reader((self.root / datasets.MOVES_FILE).open(encoding='utf-8')))
        self.assertEqual(list(datasets.MOVES_HEADER), rows[0])
        self.assertEqual(['incoming/pub/aaaaaaaa', 'sources/pub/aaaaaaaa',
                          str(result['fingerprint']['files']), str(result['fingerprint']['bytes'])],
                         rows[1][1:5])
        self.assertIn(f'org/pub@{self.REVISION}', rows[1][5])

    def test_a_move_is_appended_never_rewritten(self):
        from datetime import date
        table = self.root / datasets.MOVES_FILE
        table.write_text('date,ancien,nouveau,fichiers,octets,verification\n'
                         '2026-12-01,A,B,1,2,"identique ; md5"\n', encoding='utf-8')
        datasets.record_move(self.root, 'C', 'D', 3, 4, 'x, y', day=date(2026, 12, 21))
        self.assertEqual('date,ancien,nouveau,fichiers,octets,verification\n'
                         '2026-12-01,A,B,1,2,"identique ; md5"\n'
                         '2026-12-21,C,D,3,4,"x, y"\n', table.read_text(encoding='utf-8'))

    def test_a_revision_that_publishes_nothing_puts_nothing_in_place(self):
        """Revérification du 2026-12-20 : an empty list passed every check (nothing wrong, nothing
        missing) and put an empty folder in place as a dataset."""
        result, pulled = self.acquire(served={}, published={})
        self.assertFalse(result['ok'])
        self.assertIn('aucun fichier', result['error'])
        pulled.assert_not_called()
        self.assertFalse((self.root / 'sources/pub/aaaaaaaa').exists())
        # The address it reads is the one the Hub source declares (`external_sources`).
        self.assertEqual('https://huggingface.co/datasets/', datasets.hub_datasets())

    def test_without_apply_it_only_says_the_plan(self):
        result, pulled = self.acquire(apply=False)
        self.assertEqual((True, 2), (result['dry_run'], result['files']))
        self.assertFalse(pulled.called)
        self.assertFalse((self.root / 'sources/pub').exists())

    def test_a_file_that_is_not_the_published_one_puts_nothing_in_place(self):
        result, _ = self.acquire(served={**self.FILES, 'README.md': b'# altered\n'})
        self.assertFalse(result['ok'])
        self.assertIn('README.md', result['error'])
        self.assertFalse((self.root / 'sources/pub').exists())
        # Nothing moved, nothing recorded.
        self.assertFalse((self.root / datasets.MOVES_FILE).exists())

    def test_a_file_that_did_not_arrive_puts_nothing_in_place(self):
        result, _ = self.acquire(served={'README.md': self.FILES['README.md']})
        self.assertIn('non reçu : devtest/fra_Latn.jsonl', result['error'])
        self.assertFalse((self.root / 'sources/pub').exists())

    def test_a_passing_refusal_of_the_source_is_retried(self):
        from types import SimpleNamespace
        busy = Exception('429 Too Many Requests')
        busy.response = SimpleNamespace(status_code=429, headers={})
        result, pulled = self.acquire(failures=[busy, busy])
        self.assertTrue(result['ok'], result)
        self.assertEqual(4, pulled.call_count)         # the first file asked three times, then the second
        # The source's window is counted in minutes: the long waits of the evaluation corpora.
        self.assertEqual([60, 120], [c.args[0] for c in self.slept.call_args_list])

    def test_only_a_pinned_origin_on_the_hub_is_pulled(self):
        source = self.corpus['pub']['body']['source']
        for field, value, told in (('version', 'main', 'révision figée'),
                                   ('origin', 'https://example.org/pub', 'hors du Hub')):
            with self.subTest(field=field):
                saved = source[field]
                source[field] = value
                result, pulled = self.acquire()
                source[field] = saved
                self.assertIn(told, result['error'])
                self.assertFalse(pulled.called)

    def test_a_dataset_in_place_is_never_rewritten(self):
        (self.root / 'sources/pub/aaaaaaaa').mkdir(parents=True)
        result, pulled = self.acquire()
        self.assertEqual((False, True), (result['ok'], result['present']))
        self.assertFalse(pulled.called)


class CommonImagesTest(_FakeShare):
    """The same photo under another name, resized, mirrored or on a black band (2026-12-02)."""

    def setUp(self):
        super().setUp()
        import numpy as np
        from PIL import Image, ImageOps
        (self.root / 'sources/here/v1/a.jpg').unlink()
        (self.root / 'derived/made/test').mkdir()
        noise = np.random.default_rng(4)
        photo = lambda: Image.fromarray(noise.integers(40, 255, (9, 9), np.uint8)).resize((360, 270), 3)  # noqa: E731
        small, mirrored, banded, alone = (photo() for _ in range(4))
        for name, image in (('small.rf.0a1.jpg', small), ('small.rf.0b2.jpg', small), ('m.png', mirrored),
                            ('b.png', banded), ('alone.png', alone)):
            image.save(self.root / 'sources/here/v1' / name)
        padded = Image.new('L', (360, 400))
        padded.paste(banded, (0, 60))
        for name, image in (('1.jpg', small.resize((200, 150))), ('2.jpg', ImageOps.mirror(mirrored)),
                            ('3.png', padded), ('4.png', photo())):
            image.save(self.root / 'derived/made/test' / name)
        (self.root / 'derived/made/test/broken.jpg').write_bytes(b'no image')
        for at, folder in enumerate(('sources/here/v1', 'derived/made/test')):    # flat images are no pair
            flat = Image.new('L', (90, 90), 255)
            flat.paste(90, (10 + 40 * at, 10, 30 + 40 * at, 30))
            flat.save(self.root / folder / 'object-on-white.png')
        self.corpus['made']['body']['derived_from'] = []

    def compare(self):
        return self.check(options=('--common-images', 'here', 'made'))[:2]

    def test_photos_are_counted_once_and_the_card_must_say_them(self):
        code, text = self.compare()
        self.assertIn('3 photo(s) sur 4 (test : 3) ; sans empreinte : 1 et 2', text)
        self.assertEqual(1, code, 'the card is silent')
        link = {'dataset': 'made', 'photos': 3, 'parts': {'test': 3}}
        self.corpus['here']['body']['overlaps'] = [link]
        self.assertEqual(0, self.compare()[0])
        link['parts'] = {'test': 2}
        self.assertEqual(1, self.compare()[0], 'the card is wrong')

    def test_a_photo_in_two_parts_is_told_for_both(self):
        made = self.root / 'derived/made'
        (made / 'train').mkdir()
        (made / 'train/same.jpg').write_bytes((made / 'test/1.jpg').read_bytes())
        self.assertIn('3 photo(s) sur 4 (test : 3, train : 1)', self.compare()[1])
        code, text, _ = self.check(options=('--common-images', 'made', 'made'))
        self.assertIn('(test : 2, train : 2)', text)                       # one photo, one file on each side
        self.assertEqual(1, code)

    def test_nothing_to_compare_is_not_a_green_light(self):
        for image in (self.root / 'sources/here/v1').iterdir():
            image.unlink()
        code, text = self.compare()
        self.assertEqual(1, code)
        self.assertIn('aucune image à comparer', text)

    def test_what_names_a_photo(self):
        from wama.common.utils.image_overlap import photo_name
        self.assertEqual(photo_name('train/images/a_jpg.rf.0a1b.jpg'), photo_name('valid/images/a_jpg.rf.9f.jpg'))
        self.assertNotEqual(photo_name('s1/1.pgm'), photo_name('s2/1.pgm'))

    def test_a_set_made_of_the_other_shares_its_photos_by_nature(self):
        self.corpus['made']['body']['derived_from'] = [{'dataset': 'here', 'evidence': 'files'}]
        self.assertEqual(0, self.compare()[0])


class DatasetCorpusTest(SimpleTestCase):
    """The manifests of the repository themselves."""

    def test_each_manifest_is_valid_and_each_origin_has_its_own(self):
        corpus = datasets.manifests()
        self.assertTrue(corpus)
        for key, manifest in corpus.items():
            with self.subTest(dataset=key):
                self.assertEqual([], validate(manifest))
        self.assertEqual([], datasets.unresolved_links(corpus))

    def test_each_licence_has_its_family(self):
        """A licence word the table does not know lands in « à qualifier », and nobody reads it."""
        from wama.common.services.license_audit import A_QUALIFIER, qualifier
        corpus = datasets.manifests()
        unplaced = {key: datasets.license_expression(key, corpus) for key in corpus
                    if qualifier(datasets.license_expression(key, corpus))['rang'] == A_QUALIFIER}
        self.assertEqual({}, unplaced)

    def test_what_the_lab_made_says_what_it_is_made_of(self):
        """A set under `derived/` either has a public origin or cites the sets it is made of."""
        for key, manifest in datasets.manifests().items():
            source = manifest['body']['source']
            if str(source['ref']).startswith('derived/'):
                with self.subTest(dataset=key):
                    self.assertTrue(source.get('origin') or manifest['body'].get('derived_from'))

    def test_a_system_set_of_the_corpus_lives_in_the_repository(self):
        """D4 (`WAMA_COLLABORATION §4.8`) : a set of the corpus is removed by the repository ; a
        system set kept in the base only, or an account's set, by its gesture."""
        from wama.common.models import Manifest
        from wama.common.services import user_datasets
        key = next(iter(datasets.manifests()))
        self.assertTrue(user_datasets.in_repo(Manifest(owner=None, key=key)))
        self.assertFalse(user_datasets.in_repo(Manifest(owner=None, key='_zz_not_in_the_corpus')))
        self.assertFalse(user_datasets.in_repo(Manifest(owner_id=1, key=key)))


class DatasetsPageTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('datasets-reader', password='x')

    def test_the_registry_its_page_and_the_licences_list_the_same_datasets(self):
        import wama.common.registries_builtin  # noqa: F401
        from wama.common.registries import DERIVED, get
        from wama.common.services.license_audit import inventaire
        corpus = datasets.manifests()
        registry = get('datasets')
        self.assertEqual((DERIVED, 'dataset', len(corpus)),
                         (registry.nature, registry.manifest_kind, registry.count()))
        self.client.force_login(self.user)
        page = self.client.get(reverse(registry.url_name)).content.decode()
        listed = {l['cle']: l['licence'] for l in inventaire() if l['registre'] == 'dataset'}
        self.assertEqual({key: datasets.license_expression(key, corpus) for key in corpus}, listed)
        for key in corpus:
            self.assertIn(f'data-id="{key}"', page)

    def test_every_choice_of_a_facet_keeps_at_least_one_dataset(self):
        """Choices and values are written in two places: a choice nothing carries filters all out."""
        self.client.force_login(self.user)
        response = self.client.get(reverse('common:datasets_catalog'))
        page = response.content.decode()
        import html
        import re
        for facet in response.context['facets']:
            held = {part for value in re.findall(rf'data-f-{facet["cle"]}="([^"]*)"', page)
                    for part in html.unescape(value).split(' · ')}
            with self.subTest(facet=facet['cle']):
                self.assertTrue(facet['options'])
                self.assertEqual(set(), set(facet['options']) - held)

    def test_a_declared_signal_nature_is_found_on_the_page_and_by_the_assistant(self):
        import json
        from wama.common.services import user_datasets
        body = _body(signals=[{'id': 'central', 'data_type': 'timeseries',
                               'nature': {'ecg': 'cardiac', 'eda': 'electrodermal'}}])
        user_datasets.save(self.user, json.dumps(
            {'manifest_kind': 'dataset', 'key': 'zz-physio', 'name': 'zz', 'body': body}))
        self.client.force_login(self.user)
        response = self.client.get(reverse('common:datasets_catalog'))
        facet = next(f for f in response.context['facets'] if f['cle'] == 'signal')
        self.assertLessEqual({'Activité cardiaque', 'Activité électrodermale'}, set(facet['options']))
        self.assertIn('signaux', response.content.decode())
        found = tool_api.list_datasets(self.user, query='cardiaque')['datasets']
        self.assertIn('zz-physio', [row['key'] for row in found])
        self.assertNotIn('zz-physio', [row['key'] for row in
                                       tool_api.list_datasets(self.user, query='dynamique du véhicule')['datasets']])

    def test_the_side_panel_gets_the_limits_and_the_place_of_a_dataset(self):
        """The panel of a catalogue shows the FIRST `.wama-cat-meta` of a card (`wama-inspector.js`)."""
        import html
        self.client.force_login(self.user)
        page = self.client.get(reverse('common:datasets_catalog')).content.decode()
        for card in datasets.cards():
            tile = page.split(f'data-id="{card["key"]}"', 1)[1].split('<div class="wama-cat-meta">', 1)[1]
            depth, inside = 1, ''
            for piece in tile.split('<')[0:]:
                depth += piece.startswith('div') - piece.startswith('/div>')
                if not depth:
                    break
                inside += '<' + piece
            said = html.unescape(inside)
            with self.subTest(dataset=card['key']):
                shared = [f"{o['photos']} photo" for o in card['overlaps']]
                for told in [card['location'], *card['issues'], *(s['name'] for s in card['splits']), *shared]:
                    self.assertIn(told, said)
                self.assertEqual(card['license_inherited'], 'héritée de ses sources' in said)

    def test_shared_photos_are_told_on_both_cards(self):
        told = {(c['key'], o['key']) for c in datasets.cards() for o in c['overlaps']}
        self.assertTrue(told)
        self.assertEqual(told, {(other, key) for key, other in told})

    def test_a_set_without_a_licence_of_its_own_says_it_inherits(self):
        made = [key for key, m in datasets.manifests().items()
                if m['body']['source']['license'] == kind.INHERITED_LICENSE]
        self.assertTrue(made)
        told = {c['key'] for c in datasets.cards() if c['license_inherited']}
        self.assertEqual(set(), set(made) - told)

    def test_the_page_never_asks_the_share(self):
        self.client.force_login(self.user)
        with mock.patch.object(datasets, 'share_root', side_effect=AssertionError('share read')):
            self.assertEqual(200, self.client.get(reverse('common:datasets_catalog')).status_code)

    def test_the_licence_of_wama_itself_does_not_depend_on_them(self):
        """A dataset stays on the share: the strictest EMBEDDED licence is not the one of a dataset."""
        from wama.common.services import license_audit
        with mock.patch.object(datasets, 'manifests', return_value={}):
            without = license_audit.synthese()['pire']
        self.assertEqual(without, license_audit.synthese()['pire'])


class DatasetsToolTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('datasets-asker', password='x')

    def test_the_assistant_reads_the_cards_of_the_page(self):
        answer = tool_api.execute_tool('list_datasets', {}, self.user)
        self.assertEqual({c['key'] for c in datasets.cards()}, {d['key'] for d in answer['datasets']})
        json.dumps(answer)
        some = answer['datasets'][0]
        found = tool_api.execute_tool('list_datasets', {'query': some['name']}, self.user)
        self.assertIn(some['key'], [d['key'] for d in found['datasets']])
        self.assertEqual(0, tool_api.execute_tool('list_datasets', {'query': 'zzz-none'}, self.user)['count'])

    def test_one_dataset_in_full_or_a_readable_error(self):
        card = datasets.cards()[0]
        one = tool_api.execute_tool('list_datasets', {'key': card['key']}, self.user)
        self.assertEqual(card['splits'], one['dataset']['splits'])
        json.dumps(one)
        self.assertIn('error', tool_api.execute_tool('list_datasets', {'key': 'zzz'}, self.user))
        self.assertIn('error', tool_api.execute_tool('list_datasets', {}, AnonymousUser()))


def _account_manifest(key='account-trip', origin=None, **body):
    source = {'ref': 'claude/WAMA-Data/trip/', 'type': 'rtmaps', **({'origin': origin} if origin else {})}
    return {'manifest_kind': 'dataset', 'key': key, 'name': 'Account trip', 'body': _body(source, **body)}


class AccountDatasetsTest(TestCase):
    """The registry is MIXED since 2026-12-05 (Fabien: « un registre commun avec distinction des
    niveaux comme les skills, la prononciation »): an account's dataset is a `dataset` manifest IN THE
    DATABASE, its own, on the same page as the corpus (`services/user_datasets`)."""

    @classmethod
    def setUpTestData(cls):
        from wama.accounts.models import UserProfile
        from wama.common.models import OrgUnit, Project, ProjectMembership
        users = get_user_model().objects
        cls.author = users.create_user('ds-author', password='x')
        cls.colleague = users.create_user('ds-colleague', password='x')
        cls.member = users.create_user('ds-member', password='x')
        cls.stranger = users.create_user('ds-stranger', password='x')
        cls.admin = users.create_user('ds-admin', password='x')
        UserProfile.objects.update_or_create(user=cls.admin, defaults={'account_tier': 'admin'})
        cls.admin = users.get(pk=cls.admin.pk)          # its profile read again, tier included
        cls.unit = OrgUnit.objects.create(code='DS_LAB', name='Data lab', unit_type='labo')
        for user in (cls.author, cls.colleague):
            profile = user.profile
            profile.org_entity_code = 'DS_LAB'
            profile.save(update_fields=['org_entity_code'])
        cls.project = Project.objects.create(code='DS_PRJ', name='Data project')
        for user in (cls.author, cls.member):
            ProjectMembership.objects.create(project=cls.project, user=user)

    def keys(self, user):
        return {c['key'] for c in datasets.cards(report={}, user=user)}

    def save(self, user=None, replace=True, **manifest):
        from wama.common.services import user_datasets
        return user_datasets.save(user or self.author, json.dumps(_account_manifest(**manifest)),
                                  replace=replace)

    def test_replacing_ones_own_dataset_shows_what_changes_first(self):
        """D16 (Fabien, 2026-12-24): the same key again writes nothing until the author has seen what
        changes; the page and the assistant ask through the same service, an identical deposit asks
        nothing, and the manifest of someone else is never compared nor shown."""
        from wama.common.services.user_datasets import DatasetRefused, DatasetReplaced
        row = self.save(replace=False)
        self.save(replace=False)                                   # identical: nothing to ask
        self.client.force_login(self.author)
        url = reverse('common:datasets_manage')
        text = json.dumps(_account_manifest(subjects=['vehicle']))

        def post(**more):
            return self.client.post(url, json.dumps({'action': 'save', 'manifest': text, **more}),
                                    content_type='application/json')
        asked = post()
        self.assertEqual(428, asked.status_code)
        said = ' '.join(asked.json()['question']['changes'])
        self.assertTrue('vehicle' in said and 'face' in said, said)
        held = tool_api.execute_tool('save_my_dataset', {'manifest': text}, self.author)
        self.assertTrue(held['awaiting_confirmation'] and 'vehicle' in held['gesture'], held)
        row.refresh_from_db()
        self.assertEqual(['face'], row.body['subjects'], 'nothing written before the answer')
        self.assertEqual(200, post(replace=True).status_code)
        row.refresh_from_db()
        self.assertEqual(['vehicle'], row.body['subjects'])
        with self.assertRaises(DatasetRefused) as refused:
            self.save(user=self.stranger, replace=False)
        self.assertNotIsInstance(refused.exception, DatasetReplaced)
        self.assertEqual(409, refused.exception.status)

    def test_a_deposit_is_private_to_its_author_and_never_system(self):
        row = self.save()
        self.assertEqual(('private', self.author.pk), (row.visibility, row.owner_id))
        self.assertIn('account-trip', self.keys(self.author))
        self.assertNotIn('account-trip', self.keys(self.stranger))
        self.assertNotIn('account-trip', {c['key'] for c in datasets.cards(report={})})
        card = next(c for c in datasets.cards(report={}, user=self.author) if c['key'] == 'account-trip')
        self.assertTrue(card['account']['mine'] and card['account']['can_share'])
        self.assertIsNone(next(c for c in datasets.cards(report={}, user=self.author)
                               if c['key'] != 'account-trip')['account'])

    def test_a_key_of_the_corpus_or_of_another_account_is_not_taken(self):
        from wama.common.services.user_datasets import DatasetRefused
        system_key = next(k for k in datasets.manifests() if k.upper() != k)
        # A key that differs only by case is the same file on the corpus disk (NTFS, `/mnt/d`).
        for key in (system_key, system_key.upper(), 'a/b', 'x:y', '.hidden'):
            with self.subTest(key=key), self.assertRaises(DatasetRefused):
                self.save(key=key)
        self.save()
        for key in ('account-trip', 'Account-Trip'):
            with self.subTest(key=key), self.assertRaises(DatasetRefused) as refused:
                self.save(user=self.stranger, key=key, subjects=['vehicle'])
            self.assertEqual(409, refused.exception.status)
        from wama.common.models import Manifest
        kept = Manifest.objects.get(manifest_kind='dataset', key='account-trip')
        self.assertEqual((self.author.pk, ['face']), (kept.owner_id, kept.body['subjects']))

    def test_ingest_never_hands_a_manifest_to_another_account(self):
        """Lock 0 (`WAMA_DATA_WORLD` point G): the key is unique for the instance."""
        from wama.common.manifests.ingest import KeyTaken, ingest
        ingest(_account_manifest(), user=self.author)
        with self.assertRaises(KeyTaken):
            ingest(_account_manifest(), user=self.stranger)
        ingest(_account_manifest(), user=self.author)          # its author updates it
        ingest(_account_manifest())                            # the system way keeps the owner
        from wama.common.models import Manifest
        self.assertEqual(self.author.pk, Manifest.objects.get(key='account-trip').owner_id)

    def test_an_account_never_sets_a_scope_through_the_envelope(self):
        """Gap 9 of `WAMA_COLLABORATION §4.8` (2026-12-07): for an account, the scope is set by the
        share gesture (author, target that covers them, bounds, consent), never written in what is
        deposited — a new line is private, a deposited one keeps its own, back to private is allowed."""
        from wama.common.manifests.ingest import ingest
        from wama.common.models import Manifest
        for wider in ({'visibility': 'public'}, {'visibility': 'unit', 'scope_org_unit': 'ANY'}):
            with self.subTest(**wider), self.assertRaisesRegex(ValueError, 'Partager'):
                ingest({**_account_manifest(key='scoped-trip'), **wider}, user=self.author)
        self.assertFalse(Manifest.objects.filter(key='scoped-trip').exists(), 'rolled back')
        with self.assertRaisesRegex(ValueError, 'Partager'):
            ingest(_account_manifest(key='scoped-trip'), user=self.author, promote_to='public')
        ingest(_account_manifest(key='scoped-trip'), user=self.author)
        Manifest.objects.filter(key='scoped-trip').update(visibility='public')
        ingest({**_account_manifest(key='scoped-trip'), 'visibility': 'public'}, user=self.author)
        ingest(_account_manifest(key='scoped-trip'), user=self.author)     # back to private
        self.assertEqual('private', Manifest.objects.get(key='scoped-trip').visibility)
        ingest({**_account_manifest(key='system-trip'), 'visibility': 'public'})   # the system way
        self.assertEqual('public', Manifest.objects.get(key='system-trip').visibility)

    def test_sharing_writes_the_codes_of_the_manifest_and_opens_it_to_that_scope(self):
        """Lock 0: a manifest carries its scope as CODES; the common gesture wrote ids. Another level takes the
        share from the first one, which agrees before (2026-12-26)."""
        from wama.common.services import user_datasets
        from wama.common.services.share_removal import _withdraw_scope
        from wama.common.services.sharing import scope_label, scope_value
        row = self.save()
        user_datasets.share(self.author, row.pk, f'unit:{self.unit.pk}')
        row.refresh_from_db()
        self.assertEqual(('unit', self.unit.qualified_code, ''),
                         (row.visibility, row.scope_org_unit, row.scope_project))
        self.assertEqual((f'unit:{self.unit.pk}', 'Data lab'), (scope_value(row), scope_label(row)))
        self.assertIn('account-trip', self.keys(self.colleague))
        self.assertNotIn('account-trip', self.keys(self.member))
        with self.assertRaisesRegex(user_datasets.DatasetRefused, "consent d'abord"):
            user_datasets.share(self.author, row.pk, f'project:{self.project.pk}')
        _withdraw_scope([row], self.author)
        user_datasets.share(self.author, row.pk, f'project:{self.project.pk}')
        row.refresh_from_db()
        self.assertEqual(('', 'DS_PRJ'), (row.scope_org_unit, row.scope_project))
        self.assertIn('account-trip', self.keys(self.member))
        self.assertNotIn('account-trip', self.keys(self.colleague))
        # Saving it again updates it and keeps its scope.
        self.assertEqual('project', self.save(subjects=['vehicle']).visibility)

    def test_only_the_author_shares_and_the_author_or_an_admin_removes(self):
        from wama.common.services import user_datasets
        row = self.save()
        user_datasets.share(self.author, row.pk, 'public')
        for gesture in (lambda: user_datasets.share(self.colleague, row.pk, 'private'),
                        lambda: user_datasets.delete(self.colleague, row.pk)):
            with self.assertRaises(user_datasets.DatasetRefused):
                gesture()
        user_datasets.delete(self.admin, row.pk)
        self.assertNotIn('account-trip', self.keys(self.author))

    def test_a_promotion_makes_it_system_and_writes_it_to_the_corpus(self):
        from wama.common.manifests import corpus
        from wama.common.services import user_datasets
        row = self.save()
        other = self.save(key='case-trip')
        with self.assertRaises(user_datasets.DatasetRefused):
            user_datasets.promote(self.author, row.pk)
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(corpus, 'corpus_folder', return_value=Path(folder)), \
                self.settings(MANIFEST_CORPUS_SYNC=True):
            user_datasets.promote(self.admin, row.pk)
            written = json.loads((Path(folder) / 'account-trip.json').read_text(encoding='utf-8'))
            # A file of the corpus that differs only by case is never overwritten (NTFS, `/mnt/d`).
            (Path(folder) / 'CASE-TRIP.json').write_text('{}', encoding='utf-8')
            user_datasets.promote(self.admin, other.pk)
            beside = sorted(p.name for p in Path(folder).iterdir())
        row.refresh_from_db()
        self.assertEqual((None, 'public'), (row.owner_id, row.visibility))
        self.assertEqual(('account-trip', None), (written['key'], written.get('owner')))
        self.assertEqual([], validate(written))
        # The repository is public: the accounts named by the promotion stay in the store.
        self.assertEqual(('ds-author', 'ds-admin'), (row.source.get('proposed_by'), row.source.get('promoted_by')))
        self.assertEqual(set(), {'proposed_by', 'promoted_by'} & set(written['source']))
        self.assertEqual(['CASE-TRIP.json', 'account-trip.json'], beside)

    def test_the_page_of_origin_is_a_web_address_or_nothing(self):
        for origin, shown in (('https://example.org/set', 'https://example.org/set'),
                              ('javascript:alert(1)', ''), ('file:///etc/passwd', '')):
            with self.subTest(origin=origin):
                self.save(origin=origin)
                card = next(c for c in datasets.cards(report={}, user=self.author) if c['key'] == 'account-trip')
                self.assertEqual(shown, card['origin'])

    def test_a_manifest_family_reads_only_its_kind(self):
        """The manifest store holds every kind: a family carried there counts its own only."""
        from wama.common.models import Manifest
        from wama.common.registries import family_of, family_rows, get
        from wama.common.services.access_requests import promotion_family
        other = Manifest.objects.create(manifest_kind='model', key='account-trip', name='m',
                                        owner=self.author)
        row = self.save()
        self.assertEqual([row.pk], list(family_rows(get('datasets')).values_list('pk', flat=True)))
        self.assertEqual(('datasets', None), (family_of(row).key, family_of(other)))
        self.assertIsNone(promotion_family(other))

    def test_the_page_lists_them_with_their_gestures_and_the_tool_deposits(self):
        row = self.save()
        self.client.force_login(self.author)
        page = self.client.get(reverse('common:datasets_catalog')).content.decode()
        self.assertIn(f'data-pk="{row.pk}"', page)
        self.assertIn('data-wama-share="datasets"', page)          # la modale commune (D1, 2026-12-07)
        self.assertIn('id="dsNew"', page)
        self.client.force_login(self.stranger)
        self.assertNotIn('account-trip', self.client.get(reverse('common:datasets_catalog')).content.decode())
        deposit = {'manifest': json.dumps(_account_manifest('tool-trip'))}
        self.assertTrue(tool_api.execute_tool('save_my_dataset', deposit, self.stranger)['awaiting_confirmation'])
        self.assertNotIn('tool-trip', self.keys(self.stranger))
        answer = tool_api.execute_tool('save_my_dataset', {**deposit, 'confirm': True}, self.stranger)
        self.assertEqual('à moi', answer['dataset']['provenance'])
        listed = tool_api.execute_tool('list_datasets', {'key': 'tool-trip'}, self.stranger)
        self.assertTrue(listed['dataset']['account']['mine'])
        self.assertIn('error', tool_api.execute_tool('save_my_dataset', {'manifest': '{'}, self.stranger))

    def test_the_provenance_filter_offers_one_value_per_provenance_never_an_author(self):
        """The values of the filter are `ownership.provenance_group`'s, the line's author is on the card."""
        from wama.common.manifests.ownership import PROVENANCE_GROUPS
        from wama.common.services import user_datasets
        row = self.save()
        user_datasets.share(self.author, row.pk, 'public')
        for user, group in ((self.author, 'mine'), (self.colleague, 'shared')):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                page = self.client.get(reverse('common:datasets_catalog')).content.decode()
                self.assertIn(f'data-f-provenance="{PROVENANCE_GROUPS[group]}" data-pk="{row.pk}"', page)
                self.assertIn(f'data-f-provenance="{PROVENANCE_GROUPS["system"]}"', page)
                self.assertNotIn('data-f-provenance="partagé par', page)

    def test_the_assistant_shares_and_removes_as_the_buttons_of_the_page(self):
        """`manage_registry_entry` calls the module the registry names (`Registry.gestures`) : the
        service's checks are the page's, and an impossible call asks no agreement."""
        from wama.common.models import Manifest
        row = self.save()

        def args(**more):
            return {'registry': 'datasets', 'entry': 'account-trip', **more}

        def run(user, **more):
            return tool_api.execute_tool('manage_registry_entry', args(**more), user)
        self.assertTrue(tool_api.needs_approval('manage_registry_entry', args(action='share', scope='public'),
                                                self.author))
        self.assertFalse(tool_api.needs_approval('manage_registry_entry', args(action='delete'), self.stranger))
        self.assertIn('error', run(self.stranger, action='delete'))            # it does not see it
        self.assertEqual('public', run(self.author, action='share', scope='public')['entry']['scope'])
        wrong = run(self.author, action='share', scope='nowhere')
        self.assertIn('public', [s['value'] for s in wrong['scopes']])
        # The choices answered are those of THIS registry (`share_scopes`), not the whole common
        # scope : a registry that declares fewer is answered with fewer (2026-12-08).
        import dataclasses
        from unittest import mock
        from wama.common.services import sharing
        real = sharing.instance_registry
        with mock.patch.object(sharing, 'instance_registry', lambda obj: dataclasses.replace(
                real(obj), share_scopes=('private',)) if real(obj) else None):
            narrow = run(self.author, action='share', scope='nowhere')
        self.assertEqual(['private'], [s['value'] for s in narrow['scopes']])
        self.assertIn('error', run(self.colleague, action='share', scope='private'))   # not its author
        self.assertIn('error', run(self.author, action='promote'))                     # an administrator's
        asked = run(self.author, action='request_promotion')                           # the author asks
        self.assertTrue(asked['done'])
        self.assertEqual(asked['entry']['request_id'], run(self.author, action='request_promotion')
                         ['entry']['request_id'], 'asked twice : the same request')
        self.assertIn('error', run(self.colleague, action='request_promotion'))       # not its author
        self.assertIn('error', run(self.author, registry='models', action='delete'))  # no gestures there
        self.assertTrue(run(self.admin, action='delete')['done'])
        self.assertFalse(Manifest.objects.filter(pk=row.pk).exists())

    def test_the_gestures_route_answers_like_the_service(self):
        self.client.force_login(self.author)
        url = reverse('common:datasets_manage')
        made = self.client.post(url, json.dumps({'action': 'save', 'manifest': json.dumps(_account_manifest())}),
                                content_type='application/json').json()
        self.assertTrue(made['success'])
        self.client.force_login(self.stranger)
        refused = self.client.post(url, json.dumps({'action': 'delete', 'pk': made['dataset']['pk']}),
                                   content_type='application/json')
        self.assertEqual(404, refused.status_code)
