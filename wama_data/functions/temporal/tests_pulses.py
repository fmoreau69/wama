"""Tests des IMPULSIONS — le cœur (`core/pulses.py`) et ses adaptateurs au catalogue, ensemble :
une seule fonction de détection et une d'alignement, leur contrat tient en un fichier.

Le signal de test imite un ECG : une onde R fine et haute à chaque battement, une onde T plus basse
et plus large 0,3 s après — c'est elle qu'une détection naïve compterait comme un second battement.
"""
import math
import random
import unittest

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import can_connect, get

from ...core.pulses import SPEED_MAP, TIME_MAP, align_pulses, detect_pulses, map_time, retime, speed_keys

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

    def test_what_is_not_a_beat_never_moves_the_threshold(self):
        """Until 2026-12-25 the threshold came from the amplitude of the whole signal : a drifting
        baseline raised it above the beats (849 missed out of 2 299 on a real ECG)."""
        beats = [0.5 + 0.8 * k for k in range(36)]
        times, clean = _ecg(beats, 30)
        rare = [2.0 + 5 * k for k in range(6)]
        noise = random.Random(3)
        cases = {
            'drift': (beats, [v + 4 * math.sin(2 * math.pi * 0.08 * t) for t, v in zip(times, clean)]),
            'step': (beats, [v + 5 * (t > 11.05) for t, v in zip(times, clean)]),
            'half the height from 15 s': (beats, [v * (1 if t < 15 else 0.5) for t, v in zip(times, clean)]),
            'rare pulses in noise': (rare, [v + noise.gauss(0, 0.03) for v in _ecg(rare, 30, t_wave=0)[1]]),
        }
        for name, (expected, values) in cases.items():
            with self.subTest(name):
                found = [p['time'] for p in detect_pulses(times, values)['pulses']]
                self.assertEqual(len(expected), len(found))
                self.assertLess(max(abs(a - b) for a, b in zip(expected, found)), 0.02)

    def test_a_signal_sampled_slower_than_the_minimal_interval_keeps_its_pulses(self):
        times = [float(i) for i in range(20)]
        values = [5.0 if i % 4 == 2 else 0.0 for i in range(20)]
        for interval in (0.0, 0.25):
            with self.subTest(interval=interval):
                found = detect_pulses(times, values, min_interval_s=interval)['pulses']
                self.assertEqual([2.0, 6.0, 10.0, 14.0, 18.0], [p['time'] for p in found])

    def test_the_edge_of_a_loss_of_signal_is_never_a_pulse(self):
        # The first sample after a gap, on a falling slope, has no trough before it : it is not a peak.
        times = [i / 30 for i in range(1800)]
        lost = [(5.1 + 6 * k, 6.4 + 6.3 * k) for k in range(8)]
        kept = [t for t in times if not any(a < t < b for a, b in lost)]
        found = detect_pulses(kept, [math.sin(2 * math.pi * 1.2 * t) for t in kept])['pulses']
        self.assertGreater(len(found), 40)
        for pulse in found:
            phase = (pulse['time'] * 1.2 - 0.25) % 1
            self.assertLess(min(phase, 1 - phase) / 1.2, 0.06, pulse)

    def test_pulses_too_rare_for_a_typical_one_are_found_by_a_given_prominence(self):
        # A trigger every 30 s: the deduced threshold falls into the noise, which the setting's help says.
        noise, rare = random.Random(5), [15.0 + 30 * k for k in range(4)]
        times, clean = _ecg(rare, 120, rate=100, r=5.0, t_wave=0)
        values = [v + noise.gauss(0, 0.05) for v in clean]
        self.assertEqual(4, len(detect_pulses(times, values, prominence=2.0)['pulses']))
        self.assertGreater(len(detect_pulses(times, values)['pulses']), 40, 'the limit the help warns about')
        said = {p.key: p.description for p in get('pulse_detection').params}['prominence']
        self.assertIn('rares', said)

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


class RetimingTest(unittest.TestCase):
    """Une correspondance APPLIQUÉE à un flux de données (reste de D12)."""

    PAIRS = [{'time': 0.0, 'other_time': 10.0}, {'time': 1.0, 'other_time': 12.0},
             {'time': 2.0, 'other_time': 13.0}]

    def test_every_pulse_lands_on_its_partner_and_the_reverse_undoes_it(self):
        there = retime([10.0, 11.0, 12.0, 12.5, 13.0], self.PAIRS)
        self.assertEqual([0.0, 0.5, 1.0, 1.5, 2.0], there['times'])
        self.assertEqual([10.0, 11.0, 12.0, 12.5, 13.0],
                         retime(there['times'], self.PAIRS, retimed='reference')['times'])

    def test_one_offset_keeps_every_interval_and_the_outside_is_counted(self):
        found = retime([9.0, 10.0, None, 14.0], self.PAIRS, method='offset')
        self.assertEqual([-2.0, -1.0, None, 3.0], found['times'])
        self.assertEqual((-11.0, 1, 1), (found['offset'], found['before'], found['after']))

    def test_nothing_to_apply_is_refused_not_returned_unchanged(self):
        for pairs, reason in (([], 'aucune paire'), (self.PAIRS + [{'time': 3.0, 'other_time': 12.5}], 'croisent')):
            with self.assertRaisesRegex(ValueError, reason):
                retime([1.0], pairs)

    def test_a_stream_is_retimed_through_the_catalogue_its_values_untouched(self):
        import pandas as pd
        detect, align, apply = get('pulse_detection'), get('pulse_alignment'), get('pulse_retime')
        self.assertTrue(can_connect(align.outputs[0], apply.inputs[1]))
        beats = [0.5 + 0.8 * k for k in range(10)]
        drift = [1.0 + 1.05 * b for b in beats]                   # une autre horloge, qui dérive
        frames = [TypedFrame(pd.DataFrame(dict(zip(('time', 'ecg'), _ecg(b, d)))), DataType.SIGNAL)
                  for b, d in ((beats, 8.5), (drift, 10.0))]
        first, second = (detect.fn(f, column='ecg') for f in frames)
        out = apply.fn(frames[1], align.fn(first, second))
        self.assertEqual(list(frames[1].df['ecg']), list(out.df['ecg']))
        self.assertEqual(list(frames[1].df['time']), list(out.df['source_time']))
        self.assertEqual(DataType.SIGNAL, out.data_type)
        for got, want in zip(detect.fn(out, column='ecg').df['time'], first.df['time']):
            self.assertAlmostEqual(want, got, places=6)
        self.assertEqual(TIME_MAP, out.meta['retime']['time_map'])


class PulseSpeedTrackTest(unittest.TestCase):
    """La piste de vitesse automatique : lue par la brique COMMUNE des images clés (celle des
    process et, par son jumeau, du navigateur), elle fait tomber chaque impulsion à l'heure."""

    @staticmethod
    def _heard(keys, source_times):
        """L'heure ENTENDUE de chaque instant source, le média joué à la vitesse de la piste
        (`setting_tracks.value_at`, base 1) : la somme des durées source / vitesse, tranche par tranche."""
        from wama.common.utils.setting_tracks import value_at
        heard, out = 0.0, [0.0]
        for a, b in zip(source_times, source_times[1:]):
            heard += (b - a) / value_at(keys, (a + b) / 2, 1.0)
            out.append(heard)
        return out

    def test_played_at_its_speed_every_pulse_lands_on_its_partner(self):
        from wama.common.utils.setting_tracks import normalize_keys
        reference = [0.0]
        for gap in (0.82, 0.79, 0.85, 0.91, 0.77, 0.80, 0.88):    # un cœur, irrégulier
            reference.append(reference[-1] + gap)
        other = [2.0 + 0.5 * k for k in range(len(reference))]    # un métronome à 120, plus tard
        pairs = [{'time': a, 'other_time': b} for a, b in zip(reference, other)]
        keys = speed_keys(pairs)
        self.assertEqual(keys, normalize_keys(keys))              # le format de la brique, tel quel
        self.assertEqual({'auto'}, {k['origin'] for k in keys})
        self.assertEqual(other, [k['time'] for k in keys])        # au temps SOURCE du recalé
        heard = self._heard(keys, other)
        for got, want in zip(heard, reference):
            self.assertAlmostEqual(want - reference[0], got, places=9)
        self.assertEqual(1.0, keys[-1]['value'])                  # au-delà : la vitesse 1 (`map_time`)
        # Contre-épreuve : une forme progressive décale les impulsions entre deux paires.
        smooth = [dict(k, shape='linear') for k in keys]
        self.assertNotAlmostEqual(reference[2] - reference[0], self._heard(smooth, other)[2], places=3)

    def test_the_reference_can_be_the_retimed_one(self):
        pairs = [{'time': 0.0, 'other_time': 1.0}, {'time': 1.0, 'other_time': 3.0},
                 {'time': 3.0, 'other_time': 4.0}]
        self.assertEqual([(0.0, 0.5), (1.0, 2.0), (3.0, 1.0)],
                         [(k['time'], k['value']) for k in speed_keys(pairs, retimed='reference')])
        self.assertEqual([(1.0, 2.0), (3.0, 0.5), (4.0, 1.0)],
                         [(k['time'], k['value']) for k in speed_keys(pairs)])
        self.assertEqual([], speed_keys(pairs[:1]))
        with self.assertRaises(ValueError):
            speed_keys(pairs, retimed='both')

    def test_a_key_set_by_hand_survives_a_new_automatic_track(self):
        from wama.common.utils.setting_tracks import with_auto
        pairs = [{'time': float(k), 'other_time': 0.5 * k} for k in range(4)]
        hand = [{'time': 0.75, 'value': 1.2, 'origin': 'add'}]
        merged = with_auto(hand, speed_keys(pairs))
        self.assertIn((0.75, 1.2, 'add'), [(k['time'], k['value'], k['origin']) for k in merged])
        self.assertEqual(4, sum(k['origin'] == 'auto' for k in merged))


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
        speed = get('pulse_speed_track')
        self.assertTrue(can_connect(align.outputs[0], speed.inputs[0]))
        track = speed.fn(matched)
        self.assertEqual(DataType.EVENTS, track.data_type)
        self.assertEqual({'keyframe'}, set(track.df['type']))
        self.assertEqual(10, len(track.df))
        self.assertAlmostEqual(0.25, track.meta['speed_track']['start_offset'], places=2)
        self.assertEqual(SPEED_MAP, track.meta['speed_track']['speed_map'])
