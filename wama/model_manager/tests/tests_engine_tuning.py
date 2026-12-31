"""An engine setting WAMA measures by itself (`services/engine_tuning.py`): what is tried, what is kept, what
is served — and the declared tunings themselves (every one an app registers enters here on its own)."""
import json
import os
import tempfile
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, TestCase

from wama.model_manager.services import engine_tuning as et

RUNGS, OPTIONS = (10, 30, 60, 120, 300), (0.0, 0.25)
#: Real word counts of six extracts: the paired interval needs items of a realistic size.
WORDS = (1059, 550, 767, 708, 803, 724)


def trial(value, option, rate, spread=(0, 0, 0, 0, 0, 0), **more):
    """A finished trial whose extracts are wrong at `rate`, each shifted by its own `spread`."""
    return {'value': float(value), 'option': float(option), 'done': True, 'growth_gb': 0.0, 'seconds': 1.0,
            'items': {f'e{n}': [round(words * (rate + shift)), words]
                      for n, (words, shift) in enumerate(zip(WORDS, spread))}, **more}


def walk(start, rates, **more):
    """The trials an engine of error rates `{(value, option): rate}` goes through, and the one kept."""
    trials = []
    while (pair := et.next_trial(trials, start, RUNGS, OPTIONS)) is not None:
        trials.append(trial(*pair, rates.get(pair, 0.9)))
        assert len(trials) < 20, 'the search does not end'
    return [(t['value'], t['option']) for t in trials], et.retained(trials, start)


class TheSearchTest(SimpleTestCase):

    def test_it_climbs_while_the_error_drops_and_stops_there(self):
        """Parakeet Ultra, measured on 2026-12-31: 30 s declared, 60 s better, 120 s no better."""
        tried, kept = walk((30.0, 0.25), {(30, .25): .318, (60, .25): .290, (120, .25): .290,
                                          (10, .25): .321, (60, 0): .300})
        self.assertEqual([(30, .25), (60, .25), (120, .25), (10, .25), (60, 0)], tried)
        self.assertEqual((60, .25), et.pair_of(kept))
        self.assertNotIn((300, .25), tried)

    def test_a_value_in_place_stays_unless_another_is_surely_better(self):
        """Two extracts better, four worse: the mean may drop, nothing is sure."""
        start = trial(30, 0, .30)
        doubtful = trial(60, 0, .298, spread=(-.03, .02, .03, -.02, .01, -.005))
        self.assertLess(et.rate_of(doubtful), et.rate_of(start))
        self.assertEqual((30, 0), et.pair_of(et.retained([start, doubtful], (30.0, 0.0))))
        sure = trial(60, 0, .28)
        self.assertEqual((60, 0), et.pair_of(et.retained([start, sure], (30.0, 0.0))))

    def test_among_equals_the_smallest_value_is_kept(self):
        trials = [trial(30, 0, .32), trial(60, 0, .290), trial(120, 0, .2895)]
        self.assertEqual((60, 0), et.pair_of(et.retained(trials, (30.0, 0.0))))

    def test_a_failed_or_hopeless_trial_is_never_kept(self):
        start = trial(30, 0, .30)
        for broken in ({'error': 'CUDA out of memory'}, {'hopeless': True}):
            self.assertEqual((30, 0), et.pair_of(et.retained([start, trial(60, 0, .1, **broken)], (30.0, 0.0))))

    def test_a_trial_losing_on_each_of_its_first_extracts_stops(self):
        best, losing = trial(30, 0, .30), trial(10, 0, .35)
        losing['items'] = dict(list(losing['items'].items())[:et.HOPELESS_AFTER - 1])
        self.assertFalse(et.hopeless(losing, best))
        losing['items'] = dict(list(trial(10, 0, .35)['items'].items())[:et.HOPELESS_AFTER])
        self.assertTrue(et.hopeless(losing, best))
        losing['items']['e0'] = [1, WORDS[0]]
        self.assertFalse(et.hopeless(losing, best))

    def test_nothing_longer_than_the_bench_is_ever_served(self):
        tuning = SimpleNamespace(rungs=RUNGS)
        self.assertEqual((300.0, 0.0), et.starting_pair(tuning, (1800, 0)))
        self.assertEqual((30.0, .25), et.starting_pair(tuning, (30, .25)))


class _Case(TestCase):
    """One local model, one tuning whose engine answers from a table."""
    RATES = {(30.0, 0.0): .32, (60.0, 0.0): .28, (120.0, 0.0): .28, (10.0, 0.0): .40, (60.0, 0.25): .29}

    def setUp(self):
        from wama.model_manager.models import AIModel
        self.model = AIModel.objects.create(
            model_key='test:tuned', name='Tuned', source='custom', is_downloaded=True, is_available=True,
            capabilities={'task': 'transcription', 'languages': ['fr']},
            extra_info={'vram_measured': {'max_gb': 2.0}})
        self.declared = (30.0, 0.0)
        self.heard = []
        self.tuning = et.Tuning(key='test-tuning', label='Test', task='transcription', benchmark='bench_v1',
                                rungs=RUNGS, options=OPTIONS, declared='d', measure='m', told='t',
                                unit='audio_sec')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sample = os.path.join(folder.name, 'reference.json')
        with open(self.sample, 'w', encoding='utf-8') as f:
            json.dump({'entries': [{'name': f'e{n}', 'language': 'fr'} for n in range(6)]}, f)
        for patch in (mock.patch.dict(et._TUNINGS, {'test-tuning': self.tuning}, clear=True),
                      mock.patch.object(et, '_call', self.call),
                      mock.patch.object(et, 'tuning_reference', lambda tuning: (self.sample, '')),
                      mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)

    def call(self, path, *args):
        if path == 'd':
            return self.declared
        if path == 't':
            return f'{args[0]:g}/{args[1]:g}'
        _key, extract, value, option = args
        self.heard.append((extract['name'], value, option))
        return self.answer(extract, value, option)

    def answer(self, extract, value, option):
        words = WORDS[int(extract['name'][1:])]
        return {'errors': round(words * self.RATES[value, option]), 'words': words, 'size': 300.0,
                'seconds': value / 2, 'growth_gb': value / 100}

    def settle(self, **more):
        self.model.refresh_from_db()
        return et._settle(self.tuning, self.model, self.sample, record=True, **more)


class TheMeasureTest(_Case):

    def test_the_kept_value_is_served_and_its_peak_reserved(self):
        from wama.model_manager.services.memory_manager import measured_vram_gb
        self.assertIsNone(et.tuned('test:tuned', 'test-tuning'))
        self.assertEqual(2.0, measured_vram_gb(self.model))
        answer = self.settle()
        self.assertEqual((60.0, 0.0), (answer['value'], answer['option']))
        self.assertEqual((60.0, 0.0), et.tuned('test:tuned', 'test-tuning'))
        self.model.refresh_from_db()
        self.assertEqual(2.6, measured_vram_gb(self.model))
        # 10 s loses on each extract: three were enough.
        self.assertEqual(3, len([h for h in self.heard if h[1] == 10.0]))

    def test_a_measure_no_longer_holds_once_the_engine_starts_from_something_else(self):
        self.settle()
        self.declared = (120.0, 0.0)
        self.assertIsNone(et.tuned('test:tuned', 'test-tuning'))

    def test_a_pass_cut_short_resumes_where_it_stopped(self):
        stops = iter([False] * 8 + [True])
        cut = self.settle(deadline=lambda seconds: next(stops))
        self.assertEqual(1, cut['unfinished'])
        self.assertIsNone(et.tuned('test:tuned', 'test-tuning'))
        self.assertEqual(8, len(self.heard))
        self.settle()
        self.assertEqual(len(self.heard), len(set(self.heard)), 'an extract was heard twice')
        self.assertEqual((60.0, 0.0), et.tuned('test:tuned', 'test-tuning'))

    def test_a_length_that_does_not_fit_is_left_out_and_the_start_must_work(self):
        def too_long(extract, value, option):
            if value >= 60:
                raise RuntimeError('CUDA out of memory')
            return _Case.answer(self, extract, value, option)
        with mock.patch.object(self, 'answer', too_long):
            self.settle()
        self.assertEqual((30.0, 0.0), et.tuned('test:tuned', 'test-tuning'))
        self.model.extra_info = {}
        self.model.save()

        def broken(*_):
            raise RuntimeError('no engine')
        with mock.patch.object(self, 'answer', broken), self.assertRaisesMessage(RuntimeError, 'no engine'):
            self.settle()
        self.assertIsNone(et.tuned('test:tuned', 'test-tuning'))

    def test_the_learned_speed_moves_by_what_the_two_trials_say(self):
        """A card costs more than its engine alone (40 s and 0.5 here, 0.1 in a trial): the speed learned on cards is
        moved by the gap between the two trials, never replaced. Same weights: the loading time stays."""
        from wama.model_manager.models import ModelRuntimeStat
        from wama.model_manager.services.eta_estimator import (compute_place, estimate, learned_speed, record_load,
                                                               record_run, relearn_speed, shift_speed)
        for size in (100.0, 500.0) * 5:         # sizes apart: the wait is then read on a line
            record_run('test:tuned', size, 'audio_sec', 40 + size / 2)
        former = learned_speed('test:tuned')[1]
        record_load('test:tuned', 40.0)
        self.settle()
        gap = 30 / 300 - 15 / 300               # `answer` : half its length for each extract of 300 s
        unit, speed, samples = learned_speed('test:tuned')
        self.assertEqual(('audio_sec', 10), (unit, samples))
        self.assertAlmostEqual(former + gap, speed)
        for size in (100.0, 500.0):
            self.assertAlmostEqual(40 + size * (0.5 + gap),
                                   estimate('test:tuned', size, 'audio_sec', model_loaded=True), 1)
        self.assertEqual(40.0, ModelRuntimeStat.objects.get(
            model_key='test:tuned', hardware_fingerprint=compute_place('test:tuned')).load_ema_seconds)
        self.assertEqual(0, relearn_speed('test:tuned', [], 'audio_sec'))
        self.declared = (60.0, 0.0)
        record_run('test:tuned', 300.0, 'audio_sec', 90.0)
        with mock.patch.object(self, 'answer', lambda e, v, o: {**_Case.answer(self, e, 60.0, 0.0), 'errors': 100}):
            self.settle()
        self.assertEqual(11, learned_speed('test:tuned')[2])
        self.assertTrue(shift_speed('test:tuned', -9.0, 'audio_sec', floor=0.05))
        self.assertAlmostEqual(0.05, learned_speed('test:tuned')[1], msg='never faster than the engine alone')
        self.assertFalse(shift_speed('test:never-timed', 0.1, 'audio_sec'))

    def test_a_sync_keeps_the_measure(self):
        """The discovery knows nothing of it: unless kept, the next sync would erase it."""
        import inspect

        from wama.model_manager.services import model_sync
        self.assertIn('TUNING_KEY)', inspect.getsource(model_sync))

    def test_the_model_sheet_says_it(self):
        from wama.model_manager.services.quality_facts import facts_by_key, quality_facts
        self.assertNotIn('tuning', facts_by_key(quality_facts(self.model)))
        self.settle()
        self.model.refresh_from_db()
        told, = facts_by_key(quality_facts(self.model))['tuning']
        self.assertIn('60/0', told)
        self.assertIn("28,0 % d'erreur sur 6 extraits", told)


class TheEntryTest(_Case):
    """A model is tuned like it is measured: by the same sets, before its evaluation lots."""

    def setUp(self):
        super().setUp()
        from wama.common.catalog.measures import LOTS, EvaluationSet
        self.lot = EvaluationSet(key='lots:x:1', runner=LOTS, tasks=frozenset({'transcription'}),
                                 models={'other'}, label='lot', surface='x', reference_card=1)
        for patch in (mock.patch('wama.common.catalog.measures.field_for_task', return_value='backend'),
                      mock.patch('wama.common.backends.manager.backend_missing', return_value='')):
            patch.start()
            self.addCleanup(patch.stop)

    def sets(self):
        from wama.common.catalog.measures import _tuning_sets
        return [*_tuning_sets(), self.lot]

    def cells(self):
        from wama.common.catalog.measures import missing_cells
        return {c['set']: c for c in missing_cells(['test:tuned'], sets=self.sets())}

    def test_the_lots_wait_for_the_tuning_then_open(self):
        from wama.model_manager.services.model_evaluation import enroll
        cells = self.cells()
        self.assertFalse(cells['bench:test-tuning:bench_v1']['pending'])
        self.assertTrue(cells['lots:x:1']['pending'])
        self.assertIn('Test', cells['lots:x:1']['reason'])
        entered = [s['set'] for s in enroll('test:tuned', sets=self.sets(), dry_run=True)['entered']]
        self.assertEqual(['bench:test-tuning:bench_v1'], entered)
        self.settle()
        cells = self.cells()
        self.assertEqual(['lots:x:1'], list(cells))
        self.assertFalse(cells['lots:x:1']['pending'])

    def test_a_failed_tuning_holds_nothing_back(self):
        from wama.model_manager.services.model_evaluation import note_entry
        note_entry('test:tuned', 'bench:test-tuning:bench_v1', 'ValueError: unreadable')
        self.assertFalse(self.cells()['lots:x:1']['pending'])

    def test_the_bench_plays_it_like_any_protocol(self):
        from wama.model_manager.services import bench
        with mock.patch.object(bench, 'benchmark_reference', return_value=self.sample):
            row, = bench.replay('test-tuning', 'bench_v1', 'test:tuned')
        self.assertIsNone(row['error'])
        self.assertEqual(60.0, row['value'])
        self.assertEqual('transcription', bench.protocol_task('test-tuning'))


class TheRegisteredTuningsTest(SimpleTestCase):
    """What an app declares: importable, on a named bench its dataset sheets cite."""

    def test_every_registered_tuning_is_complete(self):
        from importlib import import_module

        from wama.common.services.datasets import manifests
        from wama.model_manager.models import ModelTask
        cited = {name for m in manifests().values() for name in (m.get('body') or {}).get('benchmarks') or []}
        self.assertTrue(et.tunings())
        for key, tuning in et.tunings().items():
            with self.subTest(tuning=key):
                self.assertIn(tuning.task, ModelTask.values)
                self.assertEqual(sorted(tuning.rungs), list(tuning.rungs))
                self.assertIn(tuning.benchmark, cited)
                for path in filter(None, (tuning.declared, tuning.measure, tuning.told, tuning.touches)):
                    module, _, name = path.partition(':')
                    self.assertTrue(callable(getattr(import_module(module), name)), path)
                for pair in ((v, o) for v in tuning.rungs for o in tuning.options):
                    self.assertTrue(et._call(tuning.told, *pair))
