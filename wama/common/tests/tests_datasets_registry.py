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


class SeenInTrainingTest(SimpleTestCase):

    def test_a_model_trained_on_what_a_bench_set_is_made_of_is_known(self):
        corpus = {'origin': _dataset(trained_models=[{'model': 'app:m', 'evidence': 'weights'}]),
                  'bench_set': _dataset(parents=['origin'], benchmarks=['b_v1']),
                  'other': _dataset(benchmarks=['c_v1'])}
        self.assertEqual({'app:m': 'weights'}, datasets.seen_in_training('b_v1', corpus))
        self.assertEqual({}, datasets.seen_in_training('c_v1', corpus))
        corpus['merged'] = _dataset(parents=['other'], trained_models=[{'model': 'app:n', 'evidence': 'w'}])
        self.assertEqual({'app:n': 'w'}, datasets.seen_in_training('c_v1', corpus), 'a merge that holds it')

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


class ShareControlTest(SimpleTestCase):
    """`check_datasets`: the corpus against the share, read only, with three different answers."""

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

    def check(self, *keys):
        out = StringIO()
        with mock.patch.object(datasets, 'manifests', return_value=self.corpus), \
                mock.patch.object(datasets, 'share_root', return_value=str(self.root)), \
                mock.patch.object(datasets, 'write_report') as written:
            try:
                call_command('check_datasets', *(['--fingerprint', *keys] if keys else []), stdout=out)
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), written.called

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

    def test_the_fingerprint_is_the_one_written_when_the_share_was_tidied(self):
        """`path<TAB>size<NEWLINE>`, sorted: the records of 2026-12-01 are compared to it."""
        import hashlib
        self.assertEqual(hashlib.sha256(b'a.jpg\t5\n').hexdigest(),
                         datasets.listing_fingerprint(self.root / 'sources/here/v1')['listing_sha256'])


class DatasetCorpusTest(SimpleTestCase):
    """The manifests of the repository themselves."""

    def test_each_manifest_is_valid_and_each_origin_has_its_own(self):
        corpus = datasets.manifests()
        self.assertTrue(corpus)
        for key, manifest in corpus.items():
            with self.subTest(dataset=key):
                self.assertEqual([], validate(manifest))
        self.assertEqual([], datasets.unresolved_links(corpus))

    def test_what_the_lab_made_says_what_it_is_made_of(self):
        """A set under `derived/` either has a public origin or cites the sets it is made of."""
        for key, manifest in datasets.manifests().items():
            source = manifest['body']['source']
            if str(source['ref']).startswith('derived/'):
                with self.subTest(dataset=key):
                    self.assertTrue(source.get('origin') or manifest['body'].get('derived_from'))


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
                for told in [card['location'], *card['issues'], *(s['name'] for s in card['splits'])]:
                    self.assertIn(told, said)
                self.assertEqual(card['license_inherited'], 'héritée de ses sources' in said)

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
