"""Benchmarks made reliable at the source (2026-10-10) — the chain, the identity, the provenance.

Measured that day on the real catalogue (dry-run synchronisation): 27 of ~160 installed or remote
models had a benchmark. Three structural holes, each guarded here:
  • the CHAIN — an installed model got its benchmark only at the next FULL synchronisation (button
    or prospection), never scheduled: `queue_benchmarks`, the nightly entry, the source cache;
  • the IDENTITY — matching needed « family + version », an LLM rule: 20 media models (`kokoro`,
    `canary-1b-v2`, `vibevoice-asr`…) could never be named, though sources publish their exact
    repository and our rows carry their `platform_ref`;
  • the PROVENANCE — who produced a value (independent bench / verified / self-declared) and how
    it was attached to the model, now written with the benchmark.
"""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings

from wama.model_manager.models import AIModel
from wama.model_manager.services import benchmark_sync as bs

from .tests import _SourcesFactices


def _row(key, name, task='text-to-image', **extra):
    return AIModel.objects.create(model_key=key, name=name, model_type='diffusion',
                                  source=key.split(':')[0], is_downloaded=True,
                                  capabilities={'task': task}, **extra)


class RepositoryIdentityTest(_SourcesFactices, TestCase):

    def _entry(self, name, identity=None, repo='', value=42.0):
        return {'name': name, 'slug': name, 'identity': identity, 'repo': repo,
                'value': value, 'scale': 'aa_elo_text_to_image'}

    def test_a_model_without_family_and_version_is_matched_by_its_repository(self):
        _row('transcriber:canary-1b-v2', 'canary-1b-v2', platform_ref='huggingface:nvidia/canary-1b-v2')
        with self._sources({'text-to-image': [self._entry('nvidia/canary-1b-v2',
                                                          repo='nvidia/canary-1b-v2')]}):
            r = bs.synchronize(dry_run=False)
        self.assertEqual(['transcriber:canary-1b-v2'], [k for k, *_ in r['matched']])
        meta = AIModel.objects.get(model_key='transcriber:canary-1b-v2').benchmark_meta
        self.assertEqual(('repo', 'independent'), (meta['matched_by'], meta['provenance']))

    def test_another_repository_is_not_ours(self):
        # Counter-check: equality, not resemblance — and a model named by its repository is
        # « absent from the benches », never « without identity ».
        _row('transcriber:canary-1b-v2', 'canary-1b-v2', platform_ref='huggingface:nvidia/canary-1b-v2')
        with self._sources({'text-to-image': [self._entry('nvidia/canary-1b-flash',
                                                          repo='nvidia/canary-1b-flash')]}):
            r = bs.synchronize(dry_run=True)
        self.assertEqual([], r['matched'])
        self.assertEqual(['transcriber:canary-1b-v2 [text-to-image]'], r['unmatched'])
        self.assertEqual([], r['without_identity'])

    def test_the_repository_wins_over_a_family_match_in_the_same_source(self):
        _row('imager:hunyuan', 'HunyuanImage 2.1', platform_ref='huggingface:tencent/HunyuanImage-2.1')
        same_family = self._entry('HunyuanImage 2.1 Pro', ('hunyuanimage', (2, 1), None),
                                  value=1200.0)
        exact = self._entry('tencent/HunyuanImage-2.1', ('hunyuanimage', (2, 1), None),
                            repo='tencent/hunyuanimage-2.1', value=1077.0)
        with self._sources({'text-to-image': [same_family, exact]}):
            bs.synchronize(dry_run=False)
        row = AIModel.objects.get(model_key='imager:hunyuan')
        self.assertEqual((1077.0, 'repo'), (row.benchmark_index, row.benchmark_meta['matched_by']))

    def test_the_family_and_version_rule_is_unchanged_without_a_repository(self):
        _row('imager:hunyuan', 'HunyuanImage 2.1')
        with self._sources({'text-to-image': [self._entry('HunyuanImage 2.1',
                                                          ('hunyuanimage', (2, 1), None))]}):
            bs.synchronize(dry_run=False)
        self.assertEqual('identity',
                         AIModel.objects.get(model_key='imager:hunyuan').benchmark_meta['matched_by'])

    def test_the_repositories_a_row_states(self):
        row = AIModel(model_key='proposed:hf:zai-org/GLM-OCR', platform_ref='huggingface:Org/Other')
        self.assertEqual({'zai-org/glm-ocr', 'org/other'}, bs._local_repos(row))
        # A name is never a repository.
        self.assertEqual(set(), bs._local_repos(AIModel(model_key='synthesizer:kokoro')))

    def test_open_asr_keeps_an_entry_named_only_by_its_repository(self):
        """`nvidia/parakeet-tdt-0.6b-v3` has no « family + version » (version after the size):
        the loader dropped it, so no repository match could ever happen."""
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / 'fr.csv'
            csv.write_text('model,RTFx,FLEURS WER,MCV WER\n'
                           'nvidia/parakeet-tdt-0.6b-v3,3000,5.0,7.0\n', encoding='utf-8')
            with patch('huggingface_hub.hf_hub_download', return_value=str(csv)), \
                    patch.dict(bs.CATEGORIES, {'speech-to-text-fr': {'open_asr': 'multilingual_fr',
                                                                     'open_asr_value': None}},
                               clear=True):
                by_category, _ = bs.load_open_asr()
        entry = by_category['speech-to-text-fr'][0]
        self.assertEqual(('nvidia/parakeet-tdt-0.6b-v3', None, 6.0),
                         (entry['repo'], entry['identity'], entry['wer']))


class HubBenchmarkLeaderboardsTest(TestCase):
    """The leaderboards of the Hub's OFFICIAL benchmark datasets: exact repository, direction,
    `verified` flag and source per row — declared values, written as such."""

    ROWS = [
        {'modelId': 'lightonai/LightOnOCR-2-1B', 'value': 83.2, 'verified': False,
         'lower_is_better': False, 'source': {'name': 'LightOnOCR technical report',
                                              'url': 'https://huggingface.co/papers/2601.14251'}},
        {'modelId': 'zai-org/GLM-OCR', 'value': 75.2, 'verified': True,
         'lower_is_better': False, 'source': {'name': 'GLM-OCR API evaluation'}},
        {'modelId': 'no-repository', 'value': 99.0},
    ]

    def _get(self, rows):
        class _Response:
            def raise_for_status(self):
                pass

            def json(self):
                return rows
        return patch('requests.get', return_value=_Response())

    def test_the_loader_keeps_repository_value_direction_and_provenance(self):
        with self._get(self.ROWS), \
                patch.dict(bs.CATEGORIES, {'ocr-olmocr-bench':
                                           {'hf_bench': ('allenai/olmOCR-bench', 'overall')}},
                           clear=True):
            by_category, _ = bs.load_hf_benchmarks()
        entries = {e['repo']: e for e in by_category['ocr-olmocr-bench']}
        self.assertEqual({'lightonai/lightonocr-2-1b', 'zai-org/glm-ocr'}, set(entries),
                         'a row without a readable repository is not kept')
        self.assertEqual(('self_declared', None),
                         (entries['lightonai/lightonocr-2-1b']['provenance'],
                          entries['lightonai/lightonocr-2-1b']['identity']))
        self.assertEqual('verified', entries['zai-org/glm-ocr']['provenance'])

    def test_an_ocr_model_gets_its_declared_value_without_a_percentile(self):
        _row('albert:lightonocr-2-1b', 'LightOnOCR 2 1B', platform_ref='huggingface:lightonai/LightOnOCR-2-1B',
             task='ocr', execution='cloud', is_available=True)
        board = {'ocr-olmocr-bench': [
            {'name': 'lightonai/LightOnOCR-2-1B', 'slug': 'lightonai/LightOnOCR-2-1B',
             'repo': 'lightonai/lightonocr-2-1b', 'identity': None, 'value': 83.2,
             'lower_is_better': False, 'provenance': 'self_declared',
             'source_name': 'LightOnOCR technical report', 'source_url': ''},
            {'name': 'zai-org/GLM-OCR', 'slug': 'zai-org/GLM-OCR', 'repo': 'zai-org/glm-ocr',
             'identity': None, 'value': 75.2, 'lower_is_better': False,
             'provenance': 'self_declared', 'source_name': '', 'source_url': ''}]}
        source = dict(next(s for s in bs.SOURCES if s['key'] == 'hf_bench'),
                      loader=lambda: (board, {}))
        with patch.object(bs, 'SOURCES_BY_PRIORITY', (source,)):
            bs.synchronize(dry_run=False)
        row = AIModel.objects.get(model_key='albert:lightonocr-2-1b')
        meta = row.benchmark_meta
        self.assertEqual(83.2, row.benchmark_index)
        self.assertEqual(('hf_bench:allenai/olmOCR-bench:overall', 'higher', 'self_declared',
                          'repo'),
                         (meta['scale'], meta['direction'], meta['provenance'], meta['matched_by']))
        # A declared value does not enter the inter-scale stage of the selection.
        self.assertIsNone(meta['percentile_rank'])

    def test_a_lower_is_better_board_is_read_the_right_way(self):
        source = next(s for s in bs.SOURCES if s['key'] == 'hf_bench')
        self.assertEqual('lower', bs._direction(source, {'lower_is_better': True}))
        self.assertEqual('higher', bs._direction(source, {'lower_is_better': False}))

    def test_the_declared_bench_kinds(self):
        self.assertEqual(('document', 'ocr-olmocr-bench', 'ocr-mdpbench',
                          'ocr-real5-omnidocbench', 'ocr-parsebench'),
                         bs.TASK_TO_BENCH_CATEGORY['ocr'])
        self.assertEqual(('music-with-vocals', 'music-instrumental'),
                         bs.TASK_TO_BENCH_CATEGORY['text-to-music'])
        # AA's free speech-to-text index takes 4 values (measured 2026-10-10): not a source.
        self.assertNotIn('aa', bs.CATEGORIES['speech-to-text'])


class ScopeAndSourceCacheTest(_SourcesFactices, TestCase):

    def _entry(self):
        return self._entree('HunyuanImage 2.1', ('hunyuanimage', (2, 1), None))

    def test_a_synchronisation_can_be_bounded_to_the_installed_models(self):
        _row('imager:hunyuan', 'HunyuanImage 2.1')
        _row('imager:hunyuan-copy', 'HunyuanImage 2.1')
        with self._sources({'text-to-image': [self._entry()]}):
            r = bs.synchronize(dry_run=True, keys=['imager:hunyuan'])
        self.assertEqual(['imager:hunyuan'], [k for k, *_ in r['matched']])

    def test_the_cache_is_read_only_when_asked_and_keeps_identities_comparable(self):
        _row('imager:hunyuan', 'HunyuanImage 2.1')
        calls = []
        source = dict(bs.SOURCES_BY_PRIORITY[0],
                      loader=lambda: calls.append(1) or ({'text-to-image': [self._entry()]}, {}))
        with tempfile.TemporaryDirectory() as tmp, override_settings(BASE_DIR=Path(tmp)), \
                patch.object(bs, 'SOURCES_BY_PRIORITY', (source,)):
            bs.synchronize(dry_run=True, cache='off')
            self.assertFalse((Path(tmp) / 'logs/benchmarks/source_aa.json').exists(),
                             '`off` writes nothing — the default, tests included')
            bs.synchronize(dry_run=True, cache='read')       # nothing fresh: loader, then written
            r = bs.synchronize(dry_run=True, cache='read')   # fresh: from disk
            self.assertEqual(2, len(calls))
            # Identities come back from JSON as lists; matching compares tuples.
            self.assertEqual(['imager:hunyuan'], [k for k, *_ in r['matched']])
            bs.synchronize(dry_run=True, cache='refresh')
            self.assertEqual(3, len(calls))

    def test_a_stale_cache_is_reloaded(self):
        source = dict(bs.SOURCES_BY_PRIORITY[0],
                      loader=lambda: ({'text-to-image': [self._entry()]}, {}))
        with tempfile.TemporaryDirectory() as tmp, override_settings(BASE_DIR=Path(tmp)):
            path = bs._source_cache_path('aa')
            path.write_text(json.dumps({'at': 0, 'by_category': {}, 'reasons': {}}),
                            encoding='utf-8')
            by_category, _ = bs._load_source(source, 'read')
        self.assertIn('text-to-image', by_category)

    def test_an_unknown_cache_mode_is_refused(self):
        with self.assertRaises(ValueError):
            bs.synchronize(dry_run=True, cache='always')


class InstallationQueuesItsBenchmarkTest(TestCase):

    def test_the_models_that_received_their_identity_are_queued(self):
        from wama.model_manager.services.model_installer import queue_benchmarks
        res = {'provenance': {'models': [{'model': 'huggingface:Org/X', 'applied': True}]}}
        with patch('wama.model_manager.tasks.sync_benchmarks_task.delay') as delay:
            queue_benchmarks(res, ['huggingface:Org/X', 'huggingface:Org/Partial'])
        delay.assert_called_once_with(keys=['huggingface:Org/X'], cache='read')
        self.assertEqual(['huggingface:Org/X'], res['benchmarks_queued'])

    def test_without_identity_the_created_rows_are_queued(self):
        from wama.model_manager.services.model_installer import queue_benchmarks
        res = {'provenance': {'identity': {}}}
        with patch('wama.model_manager.tasks.sync_benchmarks_task.delay') as delay:
            queue_benchmarks(res, ['ollama:new:latest'])
        delay.assert_called_once_with(keys=['ollama:new:latest'], cache='read')

    def test_a_queueing_failure_never_fails_the_installation(self):
        from wama.model_manager.services.model_installer import queue_benchmarks
        res = {}
        with patch('wama.model_manager.tasks.sync_benchmarks_task.delay',
                   side_effect=RuntimeError('broker down')):
            queue_benchmarks(res, ['huggingface:Org/X'])
        self.assertNotIn('benchmarks_queued', res)

    def test_both_installation_paths_queue_it(self):
        """`record_provenance` is the single body of `install_from_spec` and of the Ollama
        branch: the benchmark is queued there, after the identity."""
        from wama.model_manager.services import model_installer as mi
        from wama.model_manager.services.model_sync import SyncResult
        with patch.object(mi, 'pull_hf_model', return_value={'ok': True, 'path': '/p'}), \
                patch.object(mi, 'register_after_install',
                             return_value=SyncResult(success=True, added=1,
                                                     added_keys=['huggingface:Org/X'])), \
                patch('wama.model_manager.services.provenance.record_after_install',
                      return_value={'identity': {'platform_ref': 'huggingface:Org/X'},
                                    'models': [{'model': 'huggingface:Org/X'}]}), \
                patch('wama.model_manager.tasks.sync_benchmarks_task.delay') as delay:
            res = mi.install_from_spec({'kind': 'hf', 'ref': 'Org/X', 'category': 'vision'})
        self.assertTrue(res['ok'])
        delay.assert_called_once_with(keys=['huggingface:Org/X'], cache='read')

    def test_the_benchmarks_are_refreshed_every_night(self):
        entry = settings.CELERY_BEAT_SCHEDULE['benchmarks-refresh']
        self.assertEqual(('model_manager.sync_benchmarks', 'default'),
                         (entry['task'], entry['options']['queue']))


class StaleBenchmarkTest(_SourcesFactices, TestCase):
    """2026-11-02, Fabien's decision: a value no source gives any more is KEPT, marked stale
    (AA v5 no longer rates gemma4:12b; its v4 value stays). The report said « stays NULL »."""

    def _rated(self, source):
        return _row('imager:old', 'Old Model 1', benchmark_index=40.0,
                    platform_ref='huggingface:org/old-model',
                    benchmark_meta={'source': source, 'scale': 'aa_intelligence_index',
                                    'synced_at': '2026-10-28T00:25:23+00:00',
                                    'benchmarks': [{'source': source, 'value': 40.0,
                                                    'scale': 'aa_intelligence_index'}]})

    def test_the_kept_note_enters_the_history_with_its_date(self):
        """2026-12-05 : l'historique court garde la dernière note de chaque échelle, datée."""
        self._rated('artificial-analysis')
        with self._sources({'text-to-image': []}):
            bs.synchronize(dry_run=False)
        history = AIModel.objects.get(model_key='imager:old').benchmark_meta[bs.HISTORY_KEY]
        self.assertEqual({'aa_intelligence_index': {'value': 40.0, 'at': '2026-10-28'}}, history)

    def test_the_bridge_is_only_laid_by_a_whole_synchronisation(self):
        """Bornée à quelques lignes (après une installation), la synchro n'a lu les populations que
        d'elles : le pont y perdrait son rang. Il ne se pose qu'à la synchro entière."""
        self._rated('artificial-analysis')
        with self._sources({'text-to-image': []}), \
                patch.object(bs, 'bridge_retired_notes', return_value=[]) as bridge:
            bs.synchronize(dry_run=False, keys=['imager:old'])
            bridge.assert_not_called()
            bs.synchronize(dry_run=False)
            bridge.assert_called_once()

    def test_a_rated_row_keeps_in_its_history_the_scale_it_lost(self):
        """La méta se réécrit à chaque synchro : l'ancienne échelle (la v4 d'un modèle passé en v5)
        y était perdue. Elle reste dans l'historique, à sa date ; la nouvelle s'y ajoute."""
        self._rated('artificial-analysis')
        entry = {'name': 'org/old-model', 'slug': 'org/old-model', 'identity': None,
                 'repo': 'org/old-model', 'value': 41.0, 'scale': 'aa_elo_text_to_image'}
        with self._sources({'text-to-image': [entry]}):
            bs.synchronize(dry_run=False)
        history = AIModel.objects.get(model_key='imager:old').benchmark_meta[bs.HISTORY_KEY]
        self.assertEqual('2026-10-28', history['aa_intelligence_index']['at'])
        self.assertEqual(41.0, history['aa_elo_text_to_image']['value'])

    def test_a_value_no_source_gives_any_more_is_kept_and_marked(self):
        self._rated('artificial-analysis')
        with self._sources({'text-to-image': []}):
            r = bs.synchronize(dry_run=False)
        row = AIModel.objects.get(model_key='imager:old')
        self.assertEqual(40.0, row.benchmark_index)
        self.assertIn(bs.STALE_KEY, row.benchmark_meta)
        self.assertEqual(['imager:old'], r['kept_stale'])

    def test_a_row_no_source_rates_any_more_gets_its_remembered_capacity(self):
        """2026-12-21 (Fabien : la note unifiée est « indispensable pour gérer les modèles non mesurés
        dans wama ») : the row the retired note serves FIRST is the one no source rates any more —
        written beside its stale note, read by the draw although the note is stale. The revérification
        of the same day found it computed and never written (the branch left before)."""
        from wama.model_manager.services import unified_index as ui
        self._rated('artificial-analysis')
        cap = {'family': 'text-generation/capacity', 'capacity': -0.9, 'se': 0.04, 'range': [-6.0, 3.0],
               'drift': 0.1, 'version': ui.INDEX_VERSION, 'remembered': True,
               'from_scale': 'aa_intelligence_index'}
        with self._sources({'text-to-image': []}), \
                patch.object(ui, 'remembered_capacities', return_value={'imager:old': [cap]}):
            bs.synchronize(dry_run=False)
        row = AIModel.objects.get(model_key='imager:old')
        self.assertIn(bs.STALE_KEY, row.benchmark_meta)
        self.assertEqual([cap], ui.current_capacities(row))
        # The index not computed this night : kept as it was ; computed and nothing for it : gone.
        with self._sources({'text-to-image': []}), \
                patch.object(ui, 'index_observations', side_effect=RuntimeError('down')):
            bs.synchronize(dry_run=False)
        self.assertEqual([cap], ui.current_capacities(AIModel.objects.get(model_key='imager:old')))
        with self._sources({'text-to-image': []}), \
                patch.object(ui, 'remembered_capacities', return_value={}):
            bs.synchronize(dry_run=False)
        self.assertEqual([], ui.current_capacities(AIModel.objects.get(model_key='imager:old')))

    def test_counter_proof_a_missing_source_does_not_make_its_value_stale(self):
        self._rated('arena')                       # the fake Arena is unavailable
        with self._sources({'text-to-image': []}):
            bs.synchronize(dry_run=False)
        self.assertNotIn(bs.STALE_KEY, AIModel.objects.get(model_key='imager:old').benchmark_meta)

    def test_rated_again_the_mark_goes(self):
        row = self._rated('artificial-analysis')
        row.benchmark_meta = {**row.benchmark_meta, bs.STALE_KEY: '2026-11-01'}
        row.save()
        entry = {'name': 'org/old-model', 'slug': 'org/old-model', 'identity': None,
                 'repo': 'org/old-model', 'value': 41.0, 'scale': 'aa_elo_text_to_image'}
        with self._sources({'text-to-image': [entry]}):
            bs.synchronize(dry_run=False)
        row.refresh_from_db()
        self.assertEqual(41.0, row.benchmark_index)
        self.assertNotIn(bs.STALE_KEY, row.benchmark_meta)


class BridgeBetweenVersionsTest(TestCase):
    """2026-12-05, décision de Fabien : une note retirée se convertit vers une échelle actuelle
    quand assez de modèles ont été notés des DEUX côtés — estimée, et dite telle. Sans ces paires,
    aucune conversion : on n'invente pas d'équivalence."""

    OLD, NEW = 'aa_intelligence_index', 'aa_intelligence_index_v5'

    def _histories(self, n, slope=0.5, noise=()):
        out = []
        for i in range(n):
            x = 10.0 + 2 * i
            y = slope * x + 1 + (noise[i] if i < len(noise) else 0)
            out.append({self.OLD: {'value': x}, self.NEW: {'value': y}})
        return out

    def test_enough_pairs_give_an_estimate_on_the_current_scale(self):
        bridged = bs.bridge_for(self.OLD, 13.0, 'higher', self._histories(8))
        self.assertEqual((self.NEW, 7.5, 8, True), (bridged['scale'], bridged['value'],
                                                    bridged['pairs'], bridged['estimated']))

    def test_too_few_pairs_give_nothing(self):
        self.assertIsNone(bs.bridge_for(self.OLD, 13.0, 'higher', self._histories(7)))

    def test_the_same_pair_twice_counts_once(self):
        """La ligne `proposed:` et sa jumelle téléchargée portent la même note."""
        histories = self._histories(7)
        self.assertIsNone(bs.bridge_for(self.OLD, 13.0, 'higher', histories + histories[:1]))

    def test_no_extrapolation_outside_the_pairs(self):
        self.assertIsNone(bs.bridge_for(self.OLD, 40.0, 'higher', self._histories(8)))

    def test_scales_that_do_not_agree_give_nothing(self):
        noisy = self._histories(8, slope=0.0, noise=(9, -9, 8, -8, 7, -7, 6, -6))
        self.assertIsNone(bs.bridge_for(self.OLD, 13.0, 'higher', noisy))

    def test_a_missing_source_leaves_the_bridge_it_founded(self):
        """Une source en panne : ses échelles n'ont pas de population lue, le pont ne se recalcule
        pas — il reste, comme la marque, que la panne d'une source ne pose pas."""
        old = _row('imager:old', 'Old', benchmark_index=13.0,
                   benchmark_meta={'scale': self.OLD, bs.STALE_KEY: '2026-11-02',
                                   bs.BRIDGED_KEY: {'scale': self.NEW, 'value': 7.5}})
        bs.bridge_retired_notes([old], {}, keep=True)
        self.assertIn(bs.BRIDGED_KEY, AIModel.objects.get(model_key='imager:old').benchmark_meta)
        bs.bridge_retired_notes([old], {})
        self.assertNotIn(bs.BRIDGED_KEY, AIModel.objects.get(model_key='imager:old').benchmark_meta,
                         'toutes les sources lues, rien ne le fonde plus : il part')

    def test_another_ranking_is_never_a_target(self):
        """Un pont relie deux VERSIONS d'un classement, jamais deux classements (AA → Arena)."""
        histories = [{self.OLD: h[self.OLD], 'arena_elo_text': h[self.NEW]} for h in self._histories(8)]
        self.assertIsNone(bs.bridge_for(self.OLD, 13.0, 'higher', histories))

    def test_a_dotted_version_is_a_version_of_the_same_ranking(self):
        """AA publie `v5.1` (2026-12) : jusqu'au 2026-12-21 la lignée ne retirait que `_v<entier>`,
        aucune note v5 n'était pontée vers la v5.1."""
        self.assertEqual('aa_intelligence_index', bs.scale_lineage('aa_intelligence_index_v5.1'))
        self.assertEqual(bs.scale_lineage(self.NEW), bs.scale_lineage('aa_intelligence_index_v5.1'))
        histories = [{self.NEW: h[self.OLD], 'aa_intelligence_index_v5.1': h[self.NEW]}
                     for h in self._histories(8)]
        bridged = bs.bridge_for(self.NEW, 13.0, 'higher', histories,
                                current={'aa_intelligence_index_v5.1'})
        self.assertEqual('aa_intelligence_index_v5.1', bridged['scale'])

    def test_a_version_no_source_gives_any_more_is_not_a_target(self):
        self.assertIsNone(bs.bridge_for(self.OLD, 13.0, 'higher', self._histories(8),
                                        current={'aa_intelligence_index_v6'}))
        self.assertIsNotNone(bs.bridge_for(self.OLD, 13.0, 'higher', self._histories(8),
                                           current={self.NEW}))

    def test_the_bridge_is_written_on_the_retired_row(self):
        for i, h in enumerate(self._histories(8)):
            _row(f'imager:pair{i}', f'Pair {i}', benchmark_meta={bs.HISTORY_KEY: h})
        old = _row('imager:old', 'Old', benchmark_index=13.0,
                   benchmark_meta={'scale': self.OLD, bs.STALE_KEY: '2026-11-02'})
        # La population de l'échelle actuelle, lue par la synchro : son rang vient d'elle.
        population = [{'v': 5.0}, {'v': 9.0}, {'v': 12.0}]
        report = bs.bridge_retired_notes([old], {self.NEW: (population, lambda e: e['v'], 'higher')})
        self.assertEqual([('imager:old', self.NEW, 7.5, 8)], report)
        bridged = AIModel.objects.get(model_key='imager:old').benchmark_meta[bs.BRIDGED_KEY]
        self.assertEqual((7.5, 3), (bridged['value'], bridged['population']))


class UnifiedCapacityWrittenTest(_SourcesFactices, TestCase):
    """M8 marche 2 (2026-12-20) : the synchronisation computes the unified index on the sources it
    has just read and writes, in each matched bench, the capacity of the entry it matched — and a
    failure of the index never costs the synchronisation its notes."""

    def _entry(self):
        return {'name': 'FLUX.2 [dev]', 'slug': 'flux-2-dev', 'identity': None,
                'repo': 'black-forest-labs/flux.2-dev', 'value': 1100.0,
                'scale': 'aa_elo_text_to_image'}

    def _served(self, key='repo:black-forest-labs/flux.2-dev'):
        return ({'text-to-image/preference': {'theta': {key: 1.25}, 'se': {key: 0.2},
                                              'range': [-2.0, 1.5], 'drift': 0.1}}, {})

    def test_the_capacity_of_the_matched_entry_is_written_in_its_bench(self):
        from wama.model_manager.services import unified_index
        _row('imager:flux2', 'FLUX.2 dev', platform_ref='huggingface:black-forest-labs/FLUX.2-dev')
        with self._sources({'text-to-image': [self._entry()]}), \
                patch.object(unified_index, 'served_index', return_value=self._served()):
            r = bs.synchronize(dry_run=False)
        meta = AIModel.objects.get(model_key='imager:flux2').benchmark_meta
        # La dérive de la famille voyage avec la capacité (2026-12-20) : la règle d'égalité la lit.
        self.assertEqual([{'family': 'text-to-image/preference', 'capacity': 1.25, 'se': 0.2,
                           'range': [-2.0, 1.5], 'drift': 0.1,
                           'version': unified_index.INDEX_VERSION}],
                         meta['benchmarks'][0]['unified'])
        self.assertEqual({'text-to-image/preference': 1}, r['unified']['served'])

    def test_an_entry_the_index_does_not_rate_gets_no_capacity(self):
        from wama.model_manager.services import unified_index
        _row('imager:flux2', 'FLUX.2 dev', platform_ref='huggingface:black-forest-labs/FLUX.2-dev')
        with self._sources({'text-to-image': [self._entry()]}), \
                patch.object(unified_index, 'served_index', return_value=self._served('repo:other')):
            bs.synchronize(dry_run=False)
        meta = AIModel.objects.get(model_key='imager:flux2').benchmark_meta
        self.assertNotIn('unified', meta['benchmarks'][0])

    def test_a_failing_index_is_said_and_the_notes_are_still_written(self):
        from wama.model_manager.services import unified_index
        _row('imager:flux2', 'FLUX.2 dev', platform_ref='huggingface:black-forest-labs/FLUX.2-dev')
        with self._sources({'text-to-image': [self._entry()]}), \
                patch.object(unified_index, 'served_index', side_effect=ValueError('boom')), \
                self.assertLogs('wama.model_manager.services.benchmark_sync', 'ERROR'):
            r = bs.synchronize(dry_run=False)
        self.assertEqual({'*': 'ValueError: boom'}, r['unified']['refused'])
        self.assertEqual(1100.0, AIModel.objects.get(model_key='imager:flux2').benchmark_index)
