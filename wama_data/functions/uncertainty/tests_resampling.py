"""The paired bootstrap of two corpus rates (2026-12-01, `WAMA_QUALITE §4`) — what tells « same
quality » from « better » when the model selection compares two measured models."""
from django.test import SimpleTestCase

from wama_data.functions.uncertainty import indistinguishable, paired_rate_difference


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

