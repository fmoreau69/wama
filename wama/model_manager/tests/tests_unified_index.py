"""L'indice unifié des notes tierces, marche 1 (`services/unified_index.py`, `WAMA_QUALITE §10.13`
M8 ; décisions à `PROSPECTION_PIPELINE.md`, « Indice unifié »). Sur des notes SYNTHÉTIQUES : aucun
disque, aucune base."""
import math
import random
from unittest import mock

from django.test import SimpleTestCase

from wama.model_manager.services import unified_index as ui

FAMILY = ('task', 'capacity', '')


def _logit(p):
    return math.log(p / (1 - p))


def _obs(scale, key, y):
    return {'family': FAMILY, 'scale': scale, 'key': key, 'name': key, 'value': y,
            'direction': 'higher', 'y': y}


def _synthetic(models=30, seed=1):
    """Trois bancs de difficultés et de pentes différentes, qui se recouvrent en partie."""
    rng = random.Random(seed)
    theta = {f'm{i}': rng.gauss(0, 1) for i in range(models)}
    benches = {'easy': (1.5, 1.0, range(0, 20)), 'hard': (0.8, -1.0, range(8, 30)),
               'mid': (1.1, 0.2, range(0, 30, 2))}
    obs = [_obs(s, k, a * theta[k] + c + rng.gauss(0, 0.05))
           for s, (a, c, idx) in benches.items() for k in (f'm{i}' for i in idx)]
    return theta, obs


class UnifiedIndexTest(SimpleTestCase):

    def test_a_note_goes_to_the_logit_scale_by_its_nature(self):
        from wama.model_manager.services.benchmark_sync import NATURE_CAPACITY, NATURE_PREFERENCE
        self.assertAlmostEqual(math.log(10), ui.to_logit(1400, 'higher', NATURE_PREFERENCE)
                               - ui.to_logit(1000, 'higher', NATURE_PREFERENCE))
        self.assertAlmostEqual(ui.to_logit(90, 'higher', NATURE_CAPACITY),
                               ui.to_logit(10, 'lower', NATURE_CAPACITY),
                               msg='an error rate reads the other way round')
        self.assertAlmostEqual(_logit(0.9), ui.to_logit(90, 'higher', NATURE_CAPACITY))
        self.assertIsNone(ui.to_logit(120, 'higher', NATURE_CAPACITY))

    def test_the_fit_finds_the_order_of_the_capacities_across_benches(self):
        theta, obs = _synthetic()
        result = ui.family_index(obs, min_pairs=5)
        fitted = result['fit']['theta']
        self.assertEqual(['easy', 'hard', 'mid'], result['linked'])
        keys = sorted(theta)
        self.assertGreater(ui._spearman([theta[k] for k in keys], [fitted[k] for k in keys]), 0.98)

    def test_a_better_model_arriving_does_not_move_the_others(self):
        """Décision 6 : the capacity of a model does not move when better ones arrive — its RANK
        does, read among the available models."""
        _theta, obs = _synthetic()
        before = ui.family_index(obs, min_pairs=5)['fit']
        anchor = before['anchor']
        after = ui.family_index(obs + [_obs('easy', 'champion', 9.0)], min_pairs=5,
                                anchor=anchor)['fit']
        drift = max(abs(after['theta'][k] - before['theta'][k]) for k in before['theta'])
        self.assertLess(drift, 0.05)
        self.assertEqual('champion', max(after['theta'], key=after['theta'].get))

    def test_a_bench_that_does_not_fit_its_family_is_flagged_not_absorbed(self):
        """A bench that links to ONE neighbour (faithful on the ten models it shares with « easy »)
        but says anything elsewhere (ten models at random) : flagged and out of the fit."""
        theta, obs = _synthetic()
        rng = random.Random(7)
        obs += [_obs('loose', f'm{i}', theta[f'm{i}']) for i in range(10)]
        obs += [_obs('loose', f'm{i}', rng.gauss(0, 3)) for i in range(20, 30)]
        result = ui.family_index(obs, min_pairs=5, min_correlation=0.8)
        self.assertIn('loose', result['flagged'])
        self.assertNotIn('loose', result['linked'])
        self.assertNotIn('loose', result['fit']['scales'])

    def test_after_a_bridge_is_flagged_only_one_connected_group_is_fitted(self):
        """Revérification du 2026-12-20 : a flagged bench can be the only bridge between two groups ;
        fitting both groups together would give them no common scale. The largest group stays,
        the other is set apart."""
        rng = random.Random(3)
        theta = {f'm{i}': rng.gauss(0, 1) for i in range(40)}
        obs = [_obs('left1', f'm{i}', theta[f'm{i}']) for i in range(0, 20)]
        obs += [_obs('left2', f'm{i}', 1.2 * theta[f'm{i}'] + 0.3) for i in range(0, 20)]
        obs += [_obs('right1', f'm{i}', 0.9 * theta[f'm{i}']) for i in range(28, 40)]
        obs += [_obs('right2', f'm{i}', 0.7 * theta[f'm{i}'] - 1) for i in range(28, 40)]
        # The only bench rating both groups : it links them, then is judged not to fit.
        obs += [_obs('bridge', f'm{i}', theta[f'm{i}']) for i in (*range(10, 20), *range(28, 38))]
        self.assertEqual({'left1', 'left2', 'right1', 'right2', 'bridge'},
                         ui.linked_scales(obs, 8, 0.8)[0], 'the bridge links the two groups')
        with mock.patch.object(ui, '_fit_without',
                               side_effect=lambda o, linked, s, *a: 0.1 if s == 'bridge' else 0.99):
            result = ui.family_index(obs, min_pairs=8, min_correlation=0.8)
        self.assertEqual({'bridge': 0.1}, result['flagged'])
        self.assertEqual(['left1', 'left2'], result['linked'])
        self.assertEqual(['right1', 'right2'], result['apart'])
        self.assertEqual({'left1', 'left2'}, set(result['fit']['scales']))

    def test_benches_of_two_languages_are_two_families(self):
        """The LANGUAGE a category declares (`benchmark_sync.CATEGORIES[…]['language']`) splits the
        families : a French and an English transcription bench never relate."""
        from wama.model_manager.services import benchmark_sync
        source = {'key': 'asr', 'value': lambda e: e['v'], 'scale': lambda e, cat: cat,
                  'nature': benchmark_sync.NATURE_CAPACITY, 'direction': 'lower'}
        loaded = {'speech-to-text-fr': [{'repo': 'a/b', 'v': 5}],
                  'speech-to-text': [{'repo': 'a/b', 'v': 6}]}
        with mock.patch.object(benchmark_sync, 'SOURCES_BY_PRIORITY', (source,)), \
                mock.patch.object(benchmark_sync, '_load_source', return_value=(loaded, {})):
            obs = ui.observations()
        self.assertEqual({'fr', 'en'}, {o['family'][2] for o in obs})

    def test_a_source_that_fails_is_named_not_silently_skipped(self):
        from wama.model_manager.services import benchmark_sync
        broken = {'key': 'broken', 'value': lambda e: 1, 'scale': lambda e, cat: 's'}
        missing = []
        with mock.patch.object(benchmark_sync, 'SOURCES_BY_PRIORITY', (broken,)), \
                mock.patch.object(benchmark_sync, '_load_source', side_effect=OSError('down')):
            self.assertEqual([], ui.observations(missing=missing))
        self.assertEqual(['broken (OSError)'], missing)

    def test_a_bench_sharing_too_few_models_stays_a_scale_apart(self):
        theta, obs = _synthetic()
        obs += [_obs('island', k, theta[k]) for k in sorted(theta)[:3]]
        obs += [_obs('island', f'only{i}', 0.1 * i) for i in range(10)]
        result = ui.family_index(obs, min_pairs=5)
        self.assertIn('island', result['apart'])

    def test_the_anchor_is_spread_never_cut_on_a_tie(self):
        obs = [_obs(s, k, 0.0) for s in ('a', 'b') for k in ('x1', 'x2', 'x3', 'x4', 'x5', 'x6')]
        obs += [_obs('a', 'solo', 0.0)]
        self.assertEqual(['x1', 'x2', 'x3', 'x4', 'x5', 'x6'], ui.derived_anchor(obs, size=5))

    def test_capacity_and_preference_are_two_families_and_an_ambiguous_key_is_dropped(self):
        """Décision 1 : a capacity and a preference are never related — the nature the SOURCE
        declares (`benchmark_sync.source_nature`) splits them ; two entries of one bench under one
        key (two settings of a model) say nothing of it."""
        from wama.model_manager.services import benchmark_sync
        capacity = {'key': 'cap', 'value': lambda e: e['v'], 'scale': lambda e, cat: 'cap_scale',
                    'nature': benchmark_sync.NATURE_CAPACITY}
        preference = {'key': 'pref', 'value': lambda e: e['v'], 'scale': lambda e, cat: 'elo',
                      'nature': benchmark_sync.NATURE_PREFERENCE}
        loaded = {'cap': {'cat': [{'name': 'Model A', 'v': 60}, {'name': 'Model B (Low)', 'v': 40},
                                  {'name': 'Model B (High)', 'v': 70}]},
                  'pref': {'cat': [{'name': 'Model A', 'v': 1200}]}}
        with mock.patch.object(benchmark_sync, 'SOURCES_BY_PRIORITY', (capacity, preference)), \
                mock.patch.object(benchmark_sync, '_load_source',
                                  side_effect=lambda s, cache='off': (loaded[s['key']], {})), \
                mock.patch.object(benchmark_sync, 'category_task', return_value='task'):
            obs = ui.observations()
        self.assertEqual({('task', 'capacity', ''), ('task', 'preference', '')},
                         {o['family'] for o in obs})
        self.assertEqual(['name:model-a'], sorted(o['key'] for o in obs if o['scale'] == 'cap_scale'))
