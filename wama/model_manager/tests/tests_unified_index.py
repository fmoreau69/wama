"""L'indice unifié des notes tierces, marches 1 et 2 (`services/unified_index.py`, `WAMA_QUALITE
§10.13` M8 ; décisions à `PROSPECTION_PIPELINE.md`, « Indice unifié »). Sur des notes SYNTHÉTIQUES :
aucun disque, aucune base."""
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

    def test_a_note_goes_to_the_logit_scale_by_its_declared_unit(self):
        from wama.model_manager.services.benchmark_sync import UNIT_DECIBEL, UNIT_ELO, UNIT_PERCENT
        self.assertIsNone(ui.to_logit(9.3, 'higher', UNIT_DECIBEL),
                          'an unbounded SDR (MVSep) stays out of the index, it is not a percentage')
        self.assertAlmostEqual(math.log(10), ui.to_logit(1400, 'higher', UNIT_ELO)
                               - ui.to_logit(1000, 'higher', UNIT_ELO))
        self.assertAlmostEqual(ui.to_logit(90, 'higher', UNIT_PERCENT),
                               ui.to_logit(10, 'lower', UNIT_PERCENT),
                               msg='an error rate reads the other way round')
        self.assertAlmostEqual(_logit(0.9), ui.to_logit(90, 'higher', UNIT_PERCENT))
        self.assertIsNone(ui.to_logit(120, 'higher', UNIT_PERCENT))
        self.assertIsNone(ui.to_logit(0.9, 'higher', None), 'no unit is ever guessed')

    def test_every_source_states_the_unit_of_each_bench_it_rates(self):
        """M8 marche 2 : the index reads a note by its DECLARED unit — a source added without one
        would stay out of it (named), never be read as a percentage by default."""
        from wama.model_manager.services import benchmark_sync
        for source in benchmark_sync.SOURCES:
            for cat in benchmark_sync.CATEGORIES:
                self.assertIn(benchmark_sync.source_unit(source, cat), benchmark_sync.UNITS,
                              f"{source['key']} / {cat}")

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
                  'nature': benchmark_sync.NATURE_CAPACITY, 'direction': 'lower',
                  'unit': benchmark_sync.UNIT_PERCENT}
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
        declares (`benchmark_sync.source_nature`) splits them. Two SETTINGS of a model in one bench
        are two keys, each with its setting (2026-12-21 : dropped as ambiguous, they left 18 of the 80
        LLM notes of AA — « Qwen4 35B A3B (Xhigh) » among the lost) ; two entries still alike are
        dropped."""
        from wama.model_manager.services import benchmark_sync
        capacity = {'key': 'cap', 'value': lambda e: e['v'], 'scale': lambda e, cat: 'cap_scale',
                    'nature': benchmark_sync.NATURE_CAPACITY, 'unit': benchmark_sync.UNIT_PERCENT}
        preference = {'key': 'pref', 'value': lambda e: e['v'], 'scale': lambda e, cat: 'elo',
                      'nature': benchmark_sync.NATURE_PREFERENCE, 'unit': benchmark_sync.UNIT_ELO}
        loaded = {'cap': {'cat': [{'name': 'Model A', 'v': 60}, {'name': 'Model B (Low)', 'v': 40},
                                  {'name': 'Model B (High)', 'v': 70}, {'name': 'Model C', 'v': 30},
                                  {'name': 'Model C', 'v': 35}]},
                  'pref': {'cat': [{'name': 'Model A', 'v': 1200}]}}
        with mock.patch.object(benchmark_sync, 'SOURCES_BY_PRIORITY', (capacity, preference)), \
                mock.patch.object(benchmark_sync, '_load_source',
                                  side_effect=lambda s, cache='off': (loaded[s['key']], {})), \
                mock.patch.object(benchmark_sync, 'category_task', return_value='task'):
            obs = ui.observations()
        self.assertEqual({('task', 'capacity', ''), ('task', 'preference', '')},
                         {o['family'] for o in obs})
        self.assertEqual(['name:model-a', 'name:model-b-high', 'name:model-b-low'],
                         sorted(o['key'] for o in obs if o['scale'] == 'cap_scale'))

    def test_only_independent_notes_with_a_declared_unit_enter(self):
        """M8 marche 2 : linking scales compares worlds — an author's own note (`self_declared`) never
        counts there as a third-party measure (`benchmark_sync.entry_provenance`, the percentile
        rule) ; a category whose source declares no unit is NAMED, not read."""
        from wama.model_manager.services import benchmark_sync
        source = {'key': 'mixed', 'value': lambda e: e['v'], 'scale': lambda e, cat: 's',
                  'nature': benchmark_sync.NATURE_CAPACITY,
                  'unit': lambda cat: benchmark_sync.UNIT_PERCENT if cat == 'measured' else None}
        loaded = {'mixed': {'measured': [{'repo': 'a/one', 'v': 50},
                                         {'repo': 'a/two', 'v': 60, 'provenance': 'self_declared'}],
                            'unitless': [{'repo': 'a/three', 'v': 0.5}]}}
        missing = []
        with mock.patch.object(benchmark_sync, 'SOURCES_BY_PRIORITY', (source,)), \
                mock.patch.object(benchmark_sync, 'category_task', return_value='task'):
            obs = ui.observations(loaded=loaded, missing=missing)
        self.assertEqual(['repo:a/one'], [o['key'] for o in obs])
        self.assertEqual(['mixed (unitless : unité non déclarée)'], missing)


class ServedIndexTest(SimpleTestCase):
    """M8 marche 2 : what the draw is served — a family linked, anchored on its FROZEN group and
    stable ; every other one named with its reason."""

    def setUp(self):
        _theta, self.obs = _synthetic()
        self.anchor = ui.derived_anchor(self.obs)
        self.label = ui.family_label(FAMILY)

    def _served(self, anchors, drift=0.1, unlinked=0, rho=0.999):
        st = {'median_drift': drift, 'unlinked': unlinked, 'median_rank_correlation': rho,
              'repeats': 12}
        with mock.patch.object(ui, 'ANCHORS', anchors), \
                mock.patch.object(ui, 'stability', return_value=st):
            return ui.served_index(self.obs)

    def test_a_linked_anchored_stable_family_is_served(self):
        served, refused = self._served({self.label: tuple(self.anchor)})
        self.assertEqual({}, refused)
        self.assertEqual(30, len(served[self.label]['theta']))
        low, high = served[self.label]['range']
        self.assertEqual(min(served[self.label]['theta'].values()), low)
        self.assertGreater(high, low)

    def test_without_a_frozen_anchor_the_family_is_not_served(self):
        self.assertEqual({self.label: 'ancrage non figé'}, self._served({})[1])

    def test_a_frozen_anchor_the_sources_no_longer_rate_calls_for_a_new_version(self):
        """The frozen anchor is rated WHOLE or the family is not served (2026-12-20, Fabien's
        decision on the council's opinion) : ONE anchor model gone would move the unit under the same
        version — the rule before tolerated half the anchor. The family keeps the lower stages."""
        one_gone = tuple(self.anchor) + ('gone',)
        reason = self._served({self.label: one_gone})[1][self.label]
        self.assertIn('incomplet', reason)
        self.assertIn(f'{len(self.anchor)}/{len(one_gone)}', reason)

    def test_an_unstable_family_is_not_served(self):
        """Three conditions (2026-12-20 — « le seuil à 0,5, mais lui seul n'est pas suffisant ») :
        the median drift, NO trial that unlinks the family (music : 1 in 12), and the order kept."""
        anchor = {self.label: tuple(self.anchor)}
        self.assertIn('dérive médiane', self._served(anchor, drift=ui.STABILITY_MAX_DRIFT)[1][self.label])
        self.assertIn('délie la famille dans 1', self._served(anchor, unlinked=1)[1][self.label])
        self.assertIn('corrélation de rangs',
                      self._served(anchor, rho=ui.STABILITY_MIN_RANK_CORRELATION - 0.01)[1][self.label])
        self.assertEqual({}, self._served(anchor)[1])

    def test_the_frozen_anchor_fixes_the_unit_not_the_data(self):
        """Décision 5 : the frozen group sets the zero and the unit — mean 0, sd 1 on it, even when
        the data would derive another group."""
        frozen = ('m21', 'm23', 'm25', 'm27', 'm29', 'm1')
        self.assertNotEqual(set(frozen), set(self.anchor))
        served, _refused = self._served({self.label: frozen})
        theta = served[self.label]['theta']
        values = [theta[k] for k in frozen]
        mean = sum(values) / len(values)
        self.assertAlmostEqual(0.0, mean, places=6)
        self.assertAlmostEqual(1.0, math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)),
                               places=6)

    def test_the_capacity_written_for_a_matched_entry(self):
        from wama.model_manager.services import benchmark_sync
        served, _refused = self._served({self.label: tuple(self.anchor)})
        # The synthetic keys are bare ; a source entry is keyed by its name (`_entry_key`).
        found = served[self.label]
        served[self.label] = {**found, 'theta': {f'name:{k}': v for k, v in found['theta'].items()},
                              'se': {f'name:{k}': v for k, v in found['se'].items()}}
        source = {'key': 'src', 'nature': benchmark_sync.NATURE_CAPACITY}
        with mock.patch.object(benchmark_sync, 'category_task', return_value='task'):
            found = ui.entry_capacity(served, source, 'cat', {'name': 'm3'})
            self.assertIsNone(ui.entry_capacity(served, source, 'cat', {'name': 'unknown'}))
        self.assertEqual((self.label, ui.INDEX_VERSION), (found['family'], found['version']))
        self.assertEqual(0.1, found['drift'], 'the family drift travels with the capacity (ties)')
        self.assertAlmostEqual(served[self.label]['theta']['name:m3'], found['capacity'], places=3)


class RememberedNotesTest(SimpleTestCase):
    """A RETIRED version of a ranking is one more column of its family (2026-12-21, Fabien : « le
    remède est la note unifiée que l'on construit […] indispensable pour gérer les modèles non mesurés
    dans wama ») : the catalogue kept the note (`benchmark_sync.HISTORY_KEY`), the models rated by
    both versions link the columns, and a model the current version no longer rates gets a capacity."""

    LIVE, OLD = 'idx_v5.1', 'idx_v5'

    @staticmethod
    def _percent(t):
        return round(100 / (1 + math.exp(-t)), 3)

    def _world(self):
        from wama.model_manager.services.benchmark_sync import HISTORY_KEY, UNIT_PERCENT
        rng = random.Random(3)
        theta = {f'm{i}': rng.gauss(0, 1) for i in range(30)}
        live = [{'family': FAMILY, 'scale': self.LIVE, 'key': f'name:m{i}', 'name': f'm{i}',
                 'value': self._percent(theta[f'm{i}']), 'direction': 'higher',
                 'y': ui.to_logit(self._percent(theta[f'm{i}']), 'higher', UNIT_PERCENT),
                 'unit': UNIT_PERCENT} for i in range(0, 20)]
        # m8..m29 rated by the retired version ; m8..m19 are rows the current source still matches.
        catalogue = [(f'row-m{i}', {'benchmarks': [{'category': 'llm',
                                                    **({'aa_name': f'm{i}'} if i < 20 else {})}],
                                    HISTORY_KEY: {self.OLD: {'value': self._percent(0.9 * theta[f'm{i}'] - 0.2),
                                                             'direction': 'higher'}}})
                     for i in range(8, 30)]
        return theta, live, catalogue

    def test_a_retired_version_is_a_column_keyed_like_the_current_entry(self):
        _theta, live, catalogue = self._world()
        old = ui.remembered_observations(live, catalogue)
        self.assertEqual({self.OLD}, {o['scale'] for o in old})
        self.assertEqual({FAMILY}, {o['family'] for o in old})
        keys = {o['key'] for o in old}
        self.assertIn('name:m8', keys, 'a row the current source matches takes its entry key')
        self.assertIn('model:row-m25', keys, 'a row it no longer rates is keyed by itself')

    def test_a_model_the_current_version_no_longer_rates_gets_its_capacity(self):
        theta, live, catalogue = self._world()
        rows = live + ui.remembered_observations(live, catalogue)
        result = ui.family_index(rows, min_pairs=5)
        self.assertEqual({self.LIVE, self.OLD}, set(result['linked']))
        fitted = result['fit']['theta']
        unrated = [i for i in range(20, 30)]
        self.assertTrue(all(f'model:row-m{i}' in fitted for i in unrated))
        # The order of the models rated by the retired version only is the true one.
        order = sorted(unrated, key=lambda i: fitted[f'model:row-m{i}'])
        self.assertEqual(sorted(unrated, key=lambda i: theta[f'm{i}']), order)

    def test_variants_of_one_row_count_once_and_a_live_or_unknown_scale_is_never_remembered(self):
        from wama.model_manager.services.benchmark_sync import HISTORY_KEY
        _theta, live, _catalogue = self._world()
        note = lambda scale, v: {HISTORY_KEY: {scale: {'value': v, 'direction': 'higher'}}}
        catalogue = [('p:x', note(self.OLD, 40)), ('p:x:free', note(self.OLD, 40)),
                     ('p:y', note(self.OLD, 40)), ('p:y:batch', note(self.OLD, 55)),
                     ('p:z', note(self.LIVE, 40)), ('p:w', note('other_v2', 40)),
                     ('p:v', note('dual_v1', 40))]
        # A ranking whose current version is in two families : where its old note goes is unknown.
        dual = [{**live[0], 'scale': 'dual_v2'}, {**live[0], 'scale': 'dual_v2', 'family': ('t', 'capacity', 'fr')}]
        old = ui.remembered_observations(live + dual, catalogue)
        self.assertEqual([('model:p:x', ['p:x', 'p:x:free'])],
                         [(o['key'], o['model_keys']) for o in old],
                         'one note for the variants ; two notes that differ say nothing')

    def test_a_remembered_capacity_is_read_beside_the_benches_and_on_a_stale_row(self):
        label = ui.family_label(FAMILY)
        served = {label: {'theta': {'model:p:x': 0.4}, 'se': {'model:p:x': 0.1},
                          'range': [-2.0, 2.0], 'drift': 0.1}}
        obs = [{'family': FAMILY, 'scale': self.OLD, 'key': 'model:p:x', 'remembered': True,
                'model_keys': ['p:x', 'p:x:free']}]
        found = ui.remembered_capacities(served, obs)
        self.assertEqual({'p:x', 'p:x:free'}, set(found))
        cap = found['p:x'][0]
        self.assertEqual((label, 0.4, True, self.OLD),
                         (cap['family'], cap['capacity'], cap['remembered'], cap['from_scale']))
        row = lambda meta: type('Model', (), {'benchmark_meta': meta})()
        self.assertEqual([cap], ui.current_capacities(
            row({'stale_since': '2026-12-01', ui.REMEMBERED_KEY: [cap]})), 'read although stale')
        matched = {**cap, 'capacity': 0.7, 'remembered': False}
        self.assertEqual([matched], ui.current_capacities(
            row({'benchmarks': [{'unified': [matched]}], ui.REMEMBERED_KEY: [cap]})),
            'the capacity of a matched entry comes first for its family')
        self.assertEqual([], ui.current_capacities(
            row({ui.REMEMBERED_KEY: [{**cap, 'version': ui.INDEX_VERSION - 1}]})), 'another version')


class LotCapacitiesTest(SimpleTestCase):
    """M8 marche 2 : the stage of the draw reads the capacities the synchronisation wrote."""

    @staticmethod
    def _model(*capacities, stale=False):
        benches = [{'category': f'c{i}', 'unified': {'family': f, 'capacity': c, 'se': 0.1,
                                                     'range': [-3, 3], 'version': v}}
                   for i, (f, c, v) in enumerate(capacities)]
        meta = {'benchmarks': benches, **({'stale_since': '2026-12-01'} if stale else {})}
        return type('Model', (), {'benchmark_meta': meta})()

    def test_the_family_rating_the_most_models_of_the_lot_is_read(self):
        v = ui.INDEX_VERSION
        lot = [self._model(('t/en', 1.0, v), ('t/fr', 0.2, v)), self._model(('t/en', -0.5, v)),
               self._model(('t/en', 0.0, v)), self._model(('t/fr', 0.9, v))]
        found = ui.lot_capacities(lot)
        self.assertEqual('t/en', found.family)
        self.assertEqual({id(lot[0]): 1.0, id(lot[1]): -0.5, id(lot[2]): 0.0}, found.values)
        self.assertEqual((-3, 3), found.bounds)

    def test_two_families_rating_as_many_models_leave_the_stage(self):
        v = ui.INDEX_VERSION
        lot = [self._model(('t/en', 1.0, v)), self._model(('t/fr', 0.9, v))]
        self.assertEqual(('', {}, None), ui.lot_capacities(lot)[:3], 'nothing says which to believe')

    def test_the_language_of_the_card_picks_the_family_of_that_language(self):
        """« C'est le modèle qui porte ses langues […] la card n'a qu'à tirer les infos » (Fabien,
        2026-12-20) : a model carries one capacity per language ; the card's language keeps its own
        family, and a family without a language stays."""
        v = ui.INDEX_VERSION
        lot = [self._model(('t/c/en', 1.0, v), ('t/c/fr', 0.2, v)), self._model(('t/c/fr', 0.9, v)),
               self._model(('t/c/en', 0.5, v))]
        self.assertEqual('', ui.lot_capacities(lot).family, 'no language : two each, abstains')
        found = ui.lot_capacities(lot, 'fr')
        self.assertEqual(('t/c/fr', {id(lot[0]): 0.2, id(lot[1]): 0.9}), (found.family, found.values))
        self.assertEqual('t/c/en', ui.lot_capacities(lot, 'en').family)
        neutral = [self._model(('i/preference', 1.0, v)), self._model(('i/preference', 0.4, v))]
        self.assertEqual('i/preference', ui.lot_capacities(neutral, 'fr').family)

    def test_capacities_within_the_noise_are_ties(self):
        """Two capacities closer than the standard error of their difference or the family drift
        do not tell (`TIE_FACTOR`, council's black hat, k = 1 ; the error of the difference since
        2026-12-24) — the draw lets the cheaper one stay."""
        v = ui.INDEX_VERSION
        u = lambda c, se, drift: {'family': 't/c/fr', 'capacity': c, 'se': se, 'drift': drift,
                                  'range': [-3, 3], 'version': v}
        model = lambda *caps: type('Model', (), {'benchmark_meta': {'benchmarks': [
            {'category': 'c', 'unified': list(caps)}]}})()
        lot = [model(u(0.36, 0.05, 0.31)), model(u(0.34, 0.05, 0.31)), model(u(0.68, 0.05, 0.31))]
        ties = ui.lot_capacities(lot).ties
        self.assertIn(frozenset((id(lot[0]), id(lot[1]))), ties)
        self.assertNotIn(frozenset((id(lot[0]), id(lot[2]))), ties, '0.32 apart : told apart')

    def test_the_error_of_the_difference_combines_both_errors(self):
        """2026-12-24 (Fabien : « la façon statistique me va bien ») : 0.5 apart, errors 0.4 and
        0.4 — under the larger one (0.4) they were told apart, under √(0.4² + 0.4²) = 0.57 they tie."""
        v = ui.INDEX_VERSION
        u = lambda c: {'family': 't/c/fr', 'capacity': c, 'se': 0.4, 'drift': 0.1,
                       'range': [-3, 3], 'version': v}
        model = lambda cap: type('Model', (), {'benchmark_meta': {'benchmarks': [
            {'category': 'c', 'unified': [cap]}]}})()
        lot = [model(u(1.0)), model(u(0.5))]
        self.assertIn(frozenset((id(lot[0]), id(lot[1]))), ui.lot_capacities(lot).ties)
        # The family drift stays a floor : 0.25 apart, errors 0.05 (√ = 0.07), drift 0.3 — a tie.
        w = lambda c: {'family': 't/c/fr', 'capacity': c, 'se': 0.05, 'drift': 0.3,
                       'range': [-3, 3], 'version': v}
        lot = [model(w(1.0)), model(w(0.75))]
        self.assertIn(frozenset((id(lot[0]), id(lot[1]))), ui.lot_capacities(lot).ties)

    def test_another_version_and_a_stale_note_are_never_read(self):
        v = ui.INDEX_VERSION
        lot = [self._model(('t/en', 1.0, v - 1)), self._model(('t/en', 0.5, v), stale=True),
               self._model(('t/en', 0.1, v)), self._model(('t/en', 0.3, v))]
        self.assertEqual({id(lot[2]): 0.1, id(lot[3]): 0.3}, ui.lot_capacities(lot)[1])

    def test_one_bench_rated_by_two_families_counts_in_both(self):
        """The synchronisation writes ONE capacity per family of a bench (a LLM : AA capacity and
        Arena preference) ; the lot's family reads it even when it is not the most precise."""
        v = ui.INDEX_VERSION

        def both(pref, cap):
            u = lambda f, c, se: {'family': f, 'capacity': c, 'se': se, 'range': [-3, 3], 'version': v}
            return type('Model', (), {'benchmark_meta': {'benchmarks': [
                {'category': 'llm', 'unified': [u('l/capacity', cap, 0.1), u('l/preference', pref, 0.3)]}]}})()

        lot = [both(0.5, 1.0), self._model(('l/preference', 0.2, v)), self._model(('l/preference', 0.9, v))]
        found = ui.lot_capacities(lot)
        self.assertEqual('l/preference', found.family)
        self.assertEqual({id(lot[0]): 0.5, id(lot[1]): 0.2, id(lot[2]): 0.9}, found.values)
