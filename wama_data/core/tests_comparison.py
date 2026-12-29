"""Comparer deux traitements avec une incertitude (`core/comparison.py`)."""
from django.test import SimpleTestCase

from wama_data.core.comparison import change_verdict, paired_block_change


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
