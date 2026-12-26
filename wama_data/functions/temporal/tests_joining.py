"""Tests de la JOINTURE de segments non contigus — le cœur (`core/joining.py`) et ses adaptateurs au
catalogue, ensemble. Ce qui est gardé : rien n'est inventé, rien n'est compté deux fois, tout ce qui
change se dit."""
import unittest

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import can_connect, get

from ...core.joining import blend_joints, on_continuous_time, pieces, take


def _signal(times, **columns):
    import pandas as pd
    return TypedFrame(pd.DataFrame({'time': times, **columns}), DataType.TIMESERIES, meta={'units': {'v': 'm/s'}})


def _segments(*rows):
    import pandas as pd
    return TypedFrame(pd.DataFrame(list(rows)), DataType.SEGMENTS)


class JoiningTest(unittest.TestCase):

    def setUp(self):
        self.times = [float(t) for t in range(20)]
        self.signal = _signal(self.times, v=[10.0 * t for t in self.times])
        self.two = _segments({'start': 12.0, 'end': 15.0, 'name': 'b'}, {'start': 2.0, 'end': 5.0, 'name': 'a'})

    def test_juxtaposing_keeps_every_time_and_value_and_names_the_origin(self):
        before = self.signal.df.copy()
        out = get('segment_juxtapose').fn(self.signal, self.two)
        self.assertEqual([2, 3, 4, 5, 12, 13, 14, 15], list(out.df['time']))
        self.assertEqual([10 * t for t in out.df['time']], list(out.df['v']))
        self.assertEqual([2] * 4 + [1] * 4, list(out.df['from_segment']), 'the rank in the received table')
        self.assertEqual(['a'] * 4 + ['b'] * 4, list(out.df['from_segment_name']))
        self.assertEqual((8, 12), (out.meta['joining']['kept'], out.meta['joining']['left_out']))
        self.assertEqual({'v': 'm/s'}, out.meta['units'])
        self.assertTrue(before.equals(self.signal.df), 'the source is never rewritten')

    def test_concatenating_gives_one_continuous_time_and_keeps_the_first(self):
        out = get('segment_concatenate').fn(self.signal, self.two)
        self.assertEqual([0, 1, 2, 3, 3, 4, 5, 6], list(out.df['time']))
        self.assertEqual([2, 3, 4, 5, 12, 13, 14, 15], list(out.df['source_time']))
        self.assertEqual([10 * t for t in out.df['source_time']], list(out.df['v']), 'no value changes')
        spaced = get('segment_concatenate').fn(self.signal, self.two, spacing_s=1.0)
        self.assertEqual([0, 1, 2, 3, 4, 5, 6, 7], list(spaced.df['time']))

    def test_two_streams_joined_on_the_same_segments_stay_aligned(self):
        slow = _signal([0.0, 4.5, 9.0, 13.5, 18.0], w=[0, 1, 2, 3, 4])
        concatenate = get('segment_concatenate').fn
        fast_out, slow_out = concatenate(self.signal, self.two), concatenate(slow, self.two)
        by_rank = {p['rank']: p for p in fast_out.meta['joining']['pieces']}
        self.assertEqual([on_continuous_time(4.5, by_rank[2]), on_continuous_time(13.5, by_rank[1])],
                         list(slow_out.df['time']), 'the pieces of one stream read the instants of another')
        self.assertEqual([2.5, 4.5], list(slow_out.df['time']))

    def test_the_continuous_time_never_goes_back_whatever_the_bounds(self):
        """Rounding moved the first sample of a piece BEFORE the last one of the piece it follows, and
        every rolling calculation then refused the signal (one draw out of four, 2026-12-26)."""
        import random
        draw, times = random.Random(7), [i / 100 for i in range(5000)]
        signal = _signal(times, v=[0.0] * len(times))
        for _ in range(60):
            bounds = sorted(draw.sample(times, 6))
            joined = get('segment_concatenate').fn(signal, _segments(
                *({'start': bounds[k], 'end': bounds[k + 1]} for k in (0, 2, 4))))
            self.assertTrue(joined.df['time'].is_monotonic_increasing, bounds)
        get('joint_blending').fn(joined, column='v')

    def test_a_segment_without_a_start_is_refused_by_its_rank(self):
        for start in (None, float('nan')):
            for name in ('segment_juxtapose', 'segment_concatenate'):
                with self.subTest(start=start, name=name), self.assertRaisesRegex(ValueError, 'segment 2.*début'):
                    get(name).fn(self.signal, _segments({'start': 1.0, 'end': 2.0}, {'start': start, 'end': 5.0}))

    def test_a_shared_sample_is_taken_once_and_the_overlap_is_told(self):
        parts = pieces([{'start': 0.0, 'end': 5.0}, {'start': 5.0, 'end': 8.0},
                        {'start': 6.0, 'end': 10.0}, {'start': 7.0, 'end': 9.0}])
        self.assertEqual([1, 2, 3], [p['rank'] for p in parts], 'a segment entirely covered gives nothing')
        self.assertEqual([0.0, 0.0, 2.0], [p['trimmed'] for p in parts])
        self.assertEqual([(0, 6), (6, 9), (9, 11)], take(self.times, parts))
        out = get('segment_juxtapose').fn(self.signal, _segments(
            {'start': 0.0, 'end': 5.0}, {'start': 5.0, 'end': 8.0}, {'start': 1.0, 'end': 4.0}))
        self.assertEqual(9, len(out.df))
        self.assertEqual(1, out.meta['joining']['covered'])

    def test_an_open_segment_runs_to_the_end_and_has_no_continuous_time(self):
        still_open = _segments({'start': 2.0, 'end': 4.0}, {'start': 17.0, 'end': None})
        self.assertEqual([2, 3, 4, 17, 18, 19], list(get('segment_juxtapose').fn(self.signal, still_open).df['time']))
        with self.assertRaisesRegex(ValueError, 'segment 2 est encore ouvert'):
            get('segment_concatenate').fn(self.signal, still_open)
        with self.assertRaisesRegex(ValueError, 'déjà issu'):
            get('segment_juxtapose').fn(get('segment_juxtapose').fn(self.signal, self.two), self.two)

    def test_blending_a_joint_changes_only_the_rows_it_names(self):
        joined = get('segment_concatenate').fn(
            _signal(self.times, v=[0.0] * 10 + [8.0] * 10),
            _segments({'start': 0.0, 'end': 8.0}, {'start': 11.0, 'end': 19.0}), spacing_s=1.0)
        for method in ('blend', 'smooth', 'interpolate'):
            with self.subTest(method):
                out = get('joint_blending').fn(joined, column='v', window_s=4.0, method=method)
                self.assertEqual(list(joined.df['v']), list(out.df['v']), 'the source column stays')
                changed = [a != b for a, b in zip(out.df['v'], out.df['v_joined'])]
                self.assertEqual(changed, list(out.df['v_joined_changed']))
                self.assertTrue(any(changed))
                self.assertFalse(any(changed[:6]) or any(changed[12:]), 'never beyond the window')
                steps = [abs(b - a) for a, b in zip(out.df['v_joined'], out.df['v_joined'][1:])]
                self.assertLess(max(steps), 8.0, 'the jump is gone')
                joint = out.meta['joints']['v_joined']['joints'][0]
                self.assertEqual((8.0, sum(changed)), (joint['jump'], joint['changed']))
        with self.assertRaisesRegex(ValueError, 'from_segment'):
            get('joint_blending').fn(self.signal, column='v')

    def test_a_blend_keeps_the_shape_and_a_missing_value_stays_missing(self):
        times, origins = [float(t) for t in range(8)], [1] * 4 + [2] * 4
        values, touched, joints = blend_joints(times, [1.0, 1.0, None, 1.0, 5.0, 5.0, 5.0, 5.0], origins, 4.0)
        self.assertEqual([1.0, 1.0, None, 3.0, 3.0, 4.0, 5.0, 5.0], values)
        self.assertEqual([False, False, False, True, True, True, False, False], touched)
        empty = blend_joints(times, [None] * 4 + [5.0] * 4, origins, 4.0)
        self.assertEqual(([None] * 4 + [5.0] * 4, None), (empty[0], empty[2][0]['jump']))

    def test_the_three_joins_chain_from_a_segmentation_to_a_calculation(self):
        juxtapose, concatenate, blend = map(get, ('segment_juxtapose', 'segment_concatenate', 'joint_blending'))
        for produced, port in ((get('segment_around_events').outputs[0], juxtapose.inputs[1]),
                               (concatenate.outputs[0], blend.inputs[0]),
                               (juxtapose.outputs[0], get('calc_per_segment').inputs[1])):
            self.assertTrue(can_connect(produced, port), (produced.key, port.key))
