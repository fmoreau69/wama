"""The paired bootstrap of two corpus rates (2026-12-01, `WAMA_QUALITE §4`) — what tells « same
quality » from « better » when the model selection compares two measured models."""
from django.test import SimpleTestCase

from wama_data.functions.uncertainty import (change_verdict, indistinguishable, paired_block_change,
                                             paired_rate_difference)


def _items(errors_a, errors_b, length=100):
    return [(a, length, b, length) for a, b in zip(errors_a, errors_b)]


class PairedRateDifferenceTest(SimpleTestCase):

    def test_close_rates_on_the_same_items_cannot_be_told_apart(self):
        a = [4, 5, 3, 6, 4, 5, 4, 3, 5, 4] * 2
        b = [5, 4, 4, 5, 3, 6, 4, 4, 4, 5] * 2
        low, high = paired_rate_difference(_items(a, b))
        self.assertLessEqual(low, 0.0)
        self.assertGreaterEqual(high, 0.0)
        self.assertTrue(indistinguishable(_items(a, b)))

    def test_a_clear_gap_is_told_apart(self):
        a = [2, 3, 2, 1, 2, 3, 2, 2, 1, 2] * 2
        b = [9, 8, 10, 9, 7, 9, 8, 10, 9, 8] * 2
        low, high = paired_rate_difference(_items(a, b))
        self.assertLess(high, 0.0, 'a makes fewer errors on every resample')
        self.assertFalse(indistinguishable(_items(a, b)))

    def test_the_pairing_removes_what_the_items_share(self):
        """Items of very unequal difficulty, b always one error above a : unpaired, the spread of
        the items would hide the gap ; paired, every resample keeps it."""
        a = [0, 40, 2, 60, 1, 30, 5, 50, 0, 45] * 2
        b = [x + 1 for x in a]
        low, high = paired_rate_difference(_items(a, b))
        self.assertLess(high, 0.0)

    def test_the_same_items_always_give_the_same_interval(self):
        items = _items([3, 5, 4, 6, 2], [4, 4, 5, 5, 3])
        self.assertEqual(paired_rate_difference(items), paired_rate_difference(items))

    def test_nothing_measured_is_never_said_equal(self):
        self.assertIsNone(paired_rate_difference([]))
        self.assertIsNone(paired_rate_difference([(0, 0, 0, 0)]), 'no length : nothing measured')
        self.assertFalse(indistinguishable([]))


class ScreenBeforeTheBootstrapTest(SimpleTestCase):
    """2026-12-25 : a gap of more than `SCREEN_SIGMAS` standard errors is told apart without
    resampling — the translation draw resampled tens of thousands of sentences per pair of models.
    The verdict must stay the bootstrap's."""

    def test_the_screen_gives_the_verdict_of_the_bootstrap(self):
        import random
        from unittest import mock

        from wama_data.functions.uncertainty import resampling
        rng = random.Random(7)
        for case in range(60):
            n = rng.choice([2, 3, 8, 30, 200])
            shift = rng.choice([0, 0.5, 2, 5, 20])
            lengths = [rng.choice([1, 10, 100, 1000]) for _ in range(n)]
            a = [rng.uniform(0, 0.6) * length for length in lengths]
            b = [max(0.0, x + (shift + rng.uniform(-10, 10)) * length / 100) for x, length in zip(a, lengths)]
            items = [(e_a, length, e_b, length) for e_a, e_b, length in zip(a, b, lengths)]
            low, high = paired_rate_difference(items)
            self.assertEqual(low <= 0.0 <= high, indistinguishable(items), f'case {case}')
        # Second reading (2026-12-25) : two items of very unequal lengths, tied for the bootstrap —
        # the linear error is far too small there, so the screen waits for enough items.
        self.assertTrue(indistinguishable([(0, 1, 1, 1), (100, 1000, 0, 1000)]))
        far = _items([2.0] * 300, [60.0 + (k % 7) for k in range(300)])
        with mock.patch.object(resampling, 'paired_rate_difference') as bootstrap:
            self.assertFalse(resampling.indistinguishable(far))
        bootstrap.assert_not_called()


class PairedBlockChangeTest(SimpleTestCase):
    def test_the_same_data_on_both_sides_changes_nothing(self):
        blocks = {k: (k % 5, 20) for k in range(30)}
        change = paired_block_change(blocks, dict(blocks))
        self.assertEqual((change['change'], change['low'], change['high']), (0.0, 0.0, 0.0))
        self.assertEqual(change_verdict(change), 'same')

    def test_a_steady_drop_is_better_and_a_steady_rise_is_worse(self):
        """Apparié : les blocs diffèrent beaucoup entre eux (0 à 40 %), l'écart de 5 points se voit quand même."""
        base = {k: (10 * (k % 5), 100) for k in range(30)}
        lower = {k: (max(0, n - 5), d) for k, (n, d) in base.items()}
        self.assertEqual(change_verdict(paired_block_change(base, lower)), 'better')
        self.assertEqual(change_verdict(paired_block_change(lower, base)), 'worse')
        self.assertEqual(change_verdict(paired_block_change(base, lower), lower_is_better=False), 'worse')

    def test_a_gain_held_by_a_single_block_is_not_a_result(self):
        base = {k: (10, 100) for k in range(30)}
        change = paired_block_change(base, {**base, 7: (0, 100)})
        self.assertLess(change['change'], 0)
        self.assertEqual(change_verdict(change), 'same')

    def test_an_almost_empty_block_weighs_what_it_holds(self):
        change = paired_block_change({1: (0, 1000), 2: (1, 1)}, {1: (0, 1000), 2: (1, 1)})
        self.assertAlmostEqual(change['before'], 1 / 1001)

    def test_too_few_blocks_give_a_change_but_no_interval(self):
        change = paired_block_change({1: (1, 10), 2: (2, 10)}, {1: (0, 10), 2: (1, 10)})
        self.assertAlmostEqual(change['change'], -0.1)
        self.assertEqual((change['low'], change_verdict(change)), (None, 'unknown'))
        self.assertEqual(change_verdict(paired_block_change({}, {})), 'unknown')

    def test_a_block_only_one_side_measures_still_counts(self):
        """Un traitement qui ne trouve plus aucun objet dans un morceau : c'est un résultat, pas une absence."""
        base = {k: (10, 100) for k in range(20)}
        gone = {k: v for k, v in base.items() if k % 2} | {k: (0, 0) for k in range(0, 20, 2)}
        self.assertEqual(paired_block_change(base, gone)['blocks'], 20)
        items = [(1, 10, 0, 0), (0, 0, 2, 10), (1, 10, 2, 10)]
        self.assertEqual(paired_rate_difference(items[2:]), paired_rate_difference(items))
        self.assertIsNotNone(paired_rate_difference(items, one_sided=True))
        self.assertNotEqual(paired_rate_difference([(9, 10, 0, 0), *items], one_sided=True), paired_rate_difference(items))
