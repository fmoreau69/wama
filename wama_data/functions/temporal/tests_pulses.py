"""Tests des IMPULSIONS — le cœur (`core/pulses.py`) et ses adaptateurs au catalogue, ensemble :
une seule fonction de détection et une d'alignement, leur contrat tient en un fichier.

Le signal de test imite un ECG : une onde R fine et haute à chaque battement, une onde T plus basse
et plus large 0,3 s après — c'est elle qu'une détection naïve compterait comme un second battement.
"""
import math
import unittest

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import can_connect, get

from ...core.pulses import TIME_MAP, align_pulses, detect_pulses, map_time

RATE = 250.0


def _ecg(beats, duration, rate=RATE, r=1.0, t_wave=0.25):
    """Échantillons (temps, valeur) : une onde R gaussienne étroite à chaque instant de `beats`, une
    onde T de hauteur `t_wave` 0,3 s après."""
    times = [i / rate for i in range(int(duration * rate))]
    values = []
    for x in times:
        v = 0.0
        for b in beats:
            v += r * math.exp(-((x - b) / 0.012) ** 2) + t_wave * math.exp(-((x - b - 0.3) / 0.05) ** 2)
        values.append(v)
    return times, values


class PulseDetectionTest(unittest.TestCase):

    def test_the_r_waves_are_found_and_the_t_waves_are_not(self):
        beats = [0.5 + 0.8 * k for k in range(12)]
        times, values = _ecg(beats, 10.5)
        found = detect_pulses(times, values)
        self.assertEqual([round(b, 2) for b in beats], [round(p['time'], 2) for p in found['pulses']])
        self.assertIsNone(found['pulses'][0]['interval'])
        self.assertAlmostEqual(75.0, found['pulses'][3]['rate'], places=0)
        self.assertEqual((0, 0), (found['irregular'], found['gaps']))

    def test_a_missed_beat_is_flagged_never_added(self):
        beats = [0.5 + 0.8 * k for k in range(12)]
        del beats[6]
        times, values = _ecg(beats, 10.5)
        found = detect_pulses(times, values)
        self.assertEqual(len(beats), len(found['pulses']), 'nothing invented where a beat is missing')
        flagged = [round(p['time'], 2) for p in found['pulses'] if p['gap']]
        self.assertEqual([round(beats[6], 2)], flagged, 'the pulse after the hole says it')
        self.assertEqual(1, found['gaps'])
        self.assertTrue(found['pulses'][6]['irregular'])

    def test_an_inverted_lead_and_missing_samples(self):
        beats = [0.4 + 0.75 * k for k in range(8)]
        times, values = _ecg(beats, 6.5)
        values = [-v for v in values]
        values[10] = None
        values[11] = float('nan')
        found = detect_pulses(times, values, polarity='negative')
        self.assertEqual([round(b, 2) for b in beats], [round(p['time'], 2) for p in found['pulses']])
        self.assertTrue(all(p['value'] < 0 for p in found['pulses']), 'the value read, not turned over')
        with self.assertRaises(ValueError):
            detect_pulses(times, values, polarity='sideways')

    def test_two_peaks_closer_than_the_minimum_keep_the_most_prominent(self):
        times = [i / 100 for i in range(300)]
        values = [0.0] * 300
        values[100], values[110], values[200] = 1.0, 0.7, 1.0
        found = detect_pulses(times, values, min_interval_s=0.25, prominence=0.5)
        self.assertEqual([1.0, 2.0], [p['time'] for p in found['pulses']])


class PulseAlignmentTest(unittest.TestCase):

    def test_two_tempi_drifting_apart_stay_paired_from_the_first_pulse(self):
        reference = [0.5 * k for k in range(41)]                  # 120 bpm
        other = [1.3 + (60 / 110) * k for k in range(41)]         # 110 bpm, 1,3 s plus tard
        found = align_pulses(reference, other)
        self.assertEqual(41, len(found['pairs']), (found['unmatched_reference'], found['unmatched_other']))
        self.assertEqual([0.0, 1.3], [found['pairs'][0]['time'], round(found['pairs'][0]['other_time'], 6)])
        self.assertAlmostEqual(120 / 110, found['ratio'], places=6)
        self.assertEqual(TIME_MAP, found['time_map'])

    def test_a_pulse_without_a_partner_is_counted_not_invented(self):
        reference = [0.8 * k for k in range(20)]
        other = [0.2 + t for t in reference]
        del other[7]
        other.append(30.0)                                        # une impulsion de trop, loin
        found = align_pulses(reference, other)
        self.assertEqual(19, len(found['pairs']))
        self.assertEqual((1, 1), (found['unmatched_reference'], found['unmatched_other']))
        self.assertAlmostEqual(0.2, found['offset'], places=6)
        self.assertEqual([], align_pulses([], other)['pairs'])

    def test_the_time_map_is_linear_between_pairs_and_the_edge_offset_beyond(self):
        pairs = [{'time': 0.0, 'other_time': 10.0, 'offset': 10.0},
                 {'time': 1.0, 'other_time': 12.0, 'offset': 11.0},
                 {'time': 2.0, 'other_time': 13.0, 'offset': 11.0}]
        self.assertEqual(12.0, map_time(pairs, 1.0))
        self.assertEqual(11.0, map_time(pairs, 0.5))
        self.assertEqual(12.5, map_time(pairs, 1.5))
        self.assertEqual(9.0, map_time(pairs, -1.0))
        self.assertEqual(14.0, map_time(pairs, 3.0))
        self.assertIsNone(map_time([], 1.0))


class PulseCatalogTest(unittest.TestCase):

    def _signal(self, times, values):
        import pandas as pd
        return TypedFrame(pd.DataFrame({'time': times, 'ecg': values}), DataType.SIGNAL)

    def test_detected_pulses_chain_into_the_alignment(self):
        detect, align = get('pulse_detection'), get('pulse_alignment')
        self.assertTrue(can_connect(detect.outputs[0], align.inputs[0]))
        self.assertTrue(can_connect(detect.outputs[0], align.inputs[1]))
        beats = [0.5 + 0.8 * k for k in range(10)]
        first = detect.fn(self._signal(*_ecg(beats, 8.5)), column='ecg')
        second = detect.fn(self._signal(*_ecg([b + 0.25 for b in beats], 8.8)), column='ecg')
        self.assertEqual(DataType.EVENTS, first.data_type)
        self.assertEqual(10, len(first.df))
        self.assertEqual({'pulse'}, set(first.df['type']))
        self.assertEqual('ecg', first.meta['pulses']['column'])
        matched = align.fn(first, second)
        self.assertEqual(10, len(matched.df))
        self.assertAlmostEqual(0.25, matched.meta['alignment']['offset'], places=2)
        self.assertEqual(TIME_MAP, matched.meta['time_map'])
