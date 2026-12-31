"""
Les RÉGLAGES DANS LE TEMPS (2026-12-06, `ROUTE §10.7.15` ①) : la brique pure des images clés
(`common/utils/setting_tracks.py`) et son jumeau navigateur, les deux moitiés de la déclaration
(`Param.over_time`, `ProcessSpec.over_time`) lues sur TOUTES les apps, la table des pistes et sa vie
avec la card (photo, duplication, retrait, orphelins), la route commune et les outils de l'assistant.
Aucun module existant ne gardait ce contrat : il naît ici.
"""
import json
import types
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from wama.common.utils import setting_tracks as S

JS = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-setting-track.js'
SERVED = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'wama-setting-track.js'


def _keys(*rows):
    return S.normalize_keys([dict(zip(('time', 'value', 'shape'), row)) for row in rows])


class KeyframeShapesTest(SimpleTestCase):
    """Les formes du passage — celles de l'audiovisuel et du graphisme (After Effects, Blender,
    REAPER, CSS) — et ce qu'elles rendent entre deux images clés."""

    def test_hold_keeps_the_value_until_the_next_keyframe(self):
        keys = _keys((1, 10, 'hold'), (3, 30, 'hold'))
        self.assertEqual([5, 10, 10, 30, 30],
                         [S.value_at(keys, t, base=5) for t in (0.5, 1, 2.999, 3, 9)])

    def test_linear_moves_at_constant_speed(self):
        keys = _keys((0, 0, 'linear'), (4, 40, 'hold'))
        self.assertEqual([10.0, 20.0, 30.0], [S.value_at(keys, t) for t in (1, 2, 3)])

    def test_the_named_easings_are_the_css_cubic_bezier_curves(self):
        # css-easing-1 : ease-in-out est symétrique (moitié du temps = moitié du chemin) ; ease-in
        # part lentement, ease-out arrive lentement.
        def at(shape, u):
            return S.value_at(_keys((0, 0, shape), (1, 100, 'hold')), u)
        self.assertAlmostEqual(50.0, at('ease_in_out', 0.5), places=6)
        self.assertLess(at('ease_in', 0.25), 25)
        self.assertGreater(at('ease_out', 0.25), 25)
        self.assertEqual(S.EASING_HANDLES['ease'], (0.25, 0.1, 0.25, 1.0))

    def test_free_bezier_handles_may_overshoot_in_value_never_in_time(self):
        keys = S.normalize_keys([{'time': 0, 'value': 0, 'shape': 'bezier',
                                  'handles': [0.3, 0, 0.3, 1.6]}, {'time': 1, 'value': 10}])
        self.assertGreater(max(S.value_at(keys, n / 100) for n in range(100)), 10)
        with self.assertRaisesMessage(ValueError, 'temps du passage'):
            S.normalize_keys([{'time': 0, 'value': 0, 'shape': 'bezier',
                               'handles': [1.2, 0, 0.3, 1]}])

    def test_smooth_passes_through_its_keyframes_without_overshoot(self):
        # La « Auto Clamped » de Blender : à un sommet, la courbe ne dépasse pas la valeur posée.
        keys = _keys((0, 0, 'smooth'), (1, 10, 'smooth'), (2, 10, 'smooth'), (3, 0, 'smooth'))
        values = [S.value_at(keys, n / 50) for n in range(151)]
        self.assertLessEqual(max(values), 10 + 1e-9)
        self.assertEqual(10.0, S.value_at(keys, 1.5))
        self.assertAlmostEqual(10.0, S.value_at(keys, 1), places=9)

    def test_an_interval_blends_member_by_member_and_a_choice_is_held(self):
        keys = S.normalize_keys([
            {'time': 0, 'value': {'low': 0, 'high': 10, 'outside': True}, 'shape': 'linear'},
            {'time': 2, 'value': {'low': 4, 'high': 2, 'outside': False}},
        ])
        self.assertEqual({'low': 2.0, 'high': 6.0, 'outside': True}, S.value_at(keys, 1))
        choice = _keys((0, 'blur', 'linear'), (2, 'pixelate', 'hold'))
        self.assertEqual('blur', S.value_at(choice, 1))

    def test_slices_cut_a_progressive_passage_and_keep_a_held_one_whole(self):
        keys = _keys((1, 10, 'hold'), (2, 20, 'linear'), (3, 30, 'hold'))
        out = S.slices(keys, 0, 4, base=0, step=0.5)
        self.assertEqual([[0, 1, 0], [1, 2, 10]], out[:2])
        self.assertEqual([[2, 2.5, 22.5], [2.5, 3, 27.5], [3, 4, 30]], out[2:])
        self.assertEqual([], S.slices(keys, 2, 2))

    def test_a_track_is_kept_sorted_and_whole_and_said_when_unreadable(self):
        kept = S.normalize_keys([{'time': 2, 'value': 1, 'extra': 'x'}, {'time': 1, 'value': 0}])
        self.assertEqual([1.0, 2.0], [k['time'] for k in kept])
        self.assertEqual({'time', 'value', 'shape', 'origin'}, set(kept[1]))
        self.assertEqual(('hold', S.ADDED), (kept[0]['shape'], kept[0]['origin']))
        for wrong, said in (([{'time': -1, 'value': 1}], 'positif'),
                            ([{'time': 1}], 'sans valeur'),
                            ([{'time': 1, 'value': 1, 'shape': 'wobble'}], 'inconnue'),
                            ([{'time': 1, 'value': 1, 'origin': 'guess'}], 'inconnue'),
                            ([{'time': 1, 'value': 1}, {'time': 1, 'value': 2}], 'même instant')):
            with self.subTest(said=said), self.assertRaisesMessage(ValueError, said):
                S.normalize_keys(wrong)

    def test_an_automatic_track_is_rewritten_under_the_hand_placed_keyframes(self):
        keys = S.normalize_keys([{'time': 1, 'value': 5, 'origin': S.ADDED},
                                 {'time': 2, 'value': 6, 'origin': S.AUTO},
                                 {'time': 4, 'value': 7, 'origin': 'write'}])
        out = S.with_auto(keys, [{'time': 1, 'value': 99}, {'time': 3, 'value': 8}])
        self.assertEqual([(1.0, 5, S.ADDED), (3.0, 8, S.AUTO), (4.0, 7, 'write')],
                         [(k['time'], k['value'], k['origin']) for k in out])
        # Une PASSE enregistrée surcharge l'automatique sur toute sa plage : une nouvelle détection
        # ne la défait pas ; entre deux passes, et hors d'elles, la piste automatique est réécrite.
        dense = [{'time': t / 2, 'value': t, 'origin': S.AUTO} for t in range(21)]
        recorded = S.write_pass(dense, 2, 4, [[2, 50]], 'touch', base=0)
        recorded = S.write_pass(recorded, 6, 7, [[6, 60]], 'touch', base=0)
        again = S.with_auto(recorded, [{'time': t / 2, 'value': -t} for t in range(21)])
        self.assertEqual([4, 50, 50, 60], [S.value_at(again, t) for t in (2, 2.01, 3.8, 6.5)])
        self.assertEqual({-9, -10}, {k['value'] for k in again if 4.4 < k['time'] < 5.1},
                         'entre les deux passes, la piste automatique est réécrite')
        self.assertFalse([k for k in again if k['origin'] == S.AUTO and 2 <= k['time'] <= 4])

    def test_a_hand_placed_keyframe_is_a_mark_added_by_a_gesture_and_write_pass_modes_are_origins(self):
        # Un seul vocabulaire : celui des marques de l'axe, et les modes d'automation déclarés ici.
        from wama.common.catalog.marks import ADDED
        from wama.transcriber.workers import WRITE_MODES
        self.assertEqual((ADDED, ADDED), (S.DEFAULT_ORIGIN, S.ORIGINS[0]))
        self.assertTrue(set(S.WRITE_PASS_MODES) <= set(S.ORIGINS))
        self.assertTrue(set(S.WRITE_PASS_MODES) <= set(WRITE_MODES))

    def test_an_unreadable_instant_is_before_the_first_keyframe_and_an_unknown_shape_is_held(self):
        keys = _keys((1, 10, 'linear'), (3, 30, 'hold'))
        for instant in (float('nan'), float('inf'), None):
            with self.subTest(instant=instant):
                self.assertEqual(5, S.value_at(keys, instant, base=5))
        raw = [{'time': 0.0, 'value': 0, 'shape': 'wobble'}, {'time': 2.0, 'value': 20, 'shape': 'hold'}]
        self.assertEqual(0, S.value_at(raw, 1))

    def test_a_recorded_pass_replaces_its_span_and_returns_to_the_curve_before(self):
        """Marche 3 : une passe enregistrée (Touch, Latch, Write) remplace la courbe DANS sa plage,
        la dernière valeur lue tenue jusqu'au retour (`RETURN_S`) ; avant et après, la courbe d'avant."""
        old = _keys((0, 10, 'linear'), (10, 90, 'hold'))
        read = [[4, 42], [4.5, 50], [5, 50], [5.5, 50], [5.8, 60]]
        out = S.write_pass(old, 4, 6, read, 'touch', base=0)
        self.assertEqual([(0.0, 10, 'linear', S.ADDED), (4.0, 42, 'linear', 'touch'),
                          (4.5, 50, 'linear', 'touch'), (5.5, 50, 'linear', 'touch'),
                          (5.8, 60, 'linear', 'touch'), (6 - S.RETURN_S, 60, 'linear', 'touch'),
                          (6.0, 58.0, 'linear', 'touch'), (10.0, 90, 'hold', S.ADDED)],
                         [(k['time'], k['value'], k['shape'], k['origin']) for k in out],
                         'un palier ne garde que ses deux bouts ; la forme qui courait reprend après')
        self.assertEqual([S.value_at(old, t) for t in (1, 3.9, 6, 8, 12)],
                         [S.value_at(out, t) for t in (1, 3.9, 6, 8, 12)])
        self.assertEqual(50, S.value_at(out, 5))
        # Write sans toucher le réglage : un PALIER à la valeur du départ, jamais une rampe.
        flat = S.write_pass(_keys((0, 0, 'linear'), (10, 100, 'hold')), 2, 6, [[2, 20]], 'write')
        self.assertEqual([10.0, 20.0, 20.0, 80.0], [S.value_at(flat, t) for t in (1, 3, 5.8, 8)])
        # Une valeur calculée aux bornes passe sur la grille du réglage ; un choix est tenu.
        snapped = S.write_pass(_keys((0, 0, 'linear'), (10, 100, 'hold')), 3, 7, [[3.5, 41]], 'latch',
                             snap=lambda v: int(v) | 1)
        self.assertEqual((31, 71), (snapped[1]['value'], snapped[-2]['value']))
        choice = S.write_pass([], 1, 3, [[1, 'pixelate']], 'latch', base='blur')
        # La valeur lue au début même diffère de la courbe : un saut, juste après le début.
        self.assertEqual(['blur', 'pixelate', 'pixelate', 'blur'],
                         [S.value_at(choice, t) for t in (1, 1 + 2 * S.JUMP_S, 2.5, 4)])
        self.assertEqual({'hold'}, {k['shape'] for k in choice})

    def test_outside_its_span_a_pass_leaves_every_shape_exactly_as_it_was(self):
        """Relecture du 2026-12-07 : recopier la forme d'un passage coupé déformait la courbe de part et
        d'autre de la passe (toutes les formes sauf tenu et linéaire). Chaque forme déclarée
        (`S.SHAPES`) y passe, une courbe lisse avec ses voisines."""
        for shape in S.SHAPES:
            def key(time, value):
                one = {'time': time, 'value': value, 'shape': shape}
                if shape == 'bezier':
                    one['handles'] = [0.2, -0.3, 0.7, 1.4]
                return one
            old = S.normalize_keys([key(0, 10), key(10, 90), key(20, 20), key(30, 60), key(40, 0)])
            out = S.write_pass(old, 4, 6, [[4, S.value_at(old, 4)], [5, 50]], 'touch', base=10)
            for t in (0.5, 2, 3.9, 6, 8, 9.9, 12, 19, 25, 35, 45):
                with self.subTest(shape=shape, t=t):
                    self.assertAlmostEqual(S.value_at(old, t, base=10), S.value_at(out, t, base=10), places=6)
        # La même plage coupe un seul passage : ses deux moitiés gardent la courbe.
        old = S.normalize_keys([{'time': 0, 'value': 0, 'shape': 'ease_in_out'}, {'time': 10, 'value': 100}])
        out = S.write_pass(old, 4, 6, [[4, 77]], 'latch')
        self.assertEqual([round(S.value_at(old, t), 6) for t in (2, 3, 6, 8)],
                         [round(S.value_at(out, t), 6) for t in (2, 3, 6, 8)])

    def test_a_pass_on_a_card_without_value_or_on_a_span_mixes_member_by_member(self):
        self.assertEqual([(1.0, 5), (2.9, 5), (3.0, 5)],
                         [(k['time'], k['value']) for k in S.write_pass([], 1, 3, [[1, 5]], 'touch', base=None)],
                         'rien à retrouver : la dernière valeur lue reste')
        self.assertEqual([], S.write_pass([], 1, 3, [], 'write', base=None))
        spans = S.write_pass([], 0, 4, [[0, {'low': 0, 'high': 10, 'outside': True}],
                                      [2, {'low': 4, 'high': 6, 'outside': True}]], 'latch',
                           base={'low': 0, 'high': 10, 'outside': True})
        self.assertEqual({'low': 2.0, 'high': 8.0, 'outside': True}, S.value_at(spans, 1))

    def test_a_recorded_pass_says_what_it_cannot_read(self):
        for args, said in (((1, 2, [], 'guess'), 'inconnu'), ((2, 2, [], 'touch'), 'plus tardif'),
                           (('x', 2, [], 'write'), 'illisible'), ((0, 2, [[1]], 'touch'), '[temps, valeur]'),
                           ((0, 2, [[1, None]], 'touch'), 'sans valeur'),
                           ((0, 2, [[0.5, 1]] * (S.MAX_SAMPLES + 1), 'touch'), 'au plus')):
            with self.subTest(said=said), self.assertRaisesMessage(ValueError, said):
                S.write_pass([], *args)
        # Une valeur lue hors de la plage n'entre pas.
        out = S.write_pass([], 1, 2, [[0.2, 9], [1.5, 3], [7, 9]], 'touch', base=1)
        self.assertNotIn(9, [k['value'] for k in out])

    def test_an_offset_shifts_the_whole_track_or_only_its_span(self):
        """Le DÉCALAGE (2026-12-07, le « trim » des stations audio) : toute la piste — sa valeur
        d'avant la première image clé comprise —, ou une plage seule, la courbe restant exactement
        la même hors d'elle."""
        keys = S.normalize_keys([{'time': 1, 'value': 10}, {'time': 3, 'value': 30}])
        whole = S.offset(keys, None, None, 2, base=5)
        self.assertEqual([7, 12, 32], [S.value_at(whole, t, base=5) for t in (0, 1, 3)])
        self.assertEqual({S.ADDED}, {k['origin'] for k in whole})
        line = S.normalize_keys([{'time': 0, 'value': 0, 'shape': 'linear'}, {'time': 10, 'value': 100}])
        span = S.offset(line, 2, 4, 10)
        for t, wanted in ((1, 10), (2, 20), (3, 40), (4 - 2 * S.JUMP_S, 50), (4, 40), (5, 50), (9, 90)):
            with self.subTest(t=t):
                self.assertAlmostEqual(wanted, S.value_at(span, t), delta=0.05)
        to_the_end = S.offset(line, 5, None, -10)
        # Jusqu'au bout : la courbe d'avant jusqu'à 5 s, décalée ensuite.
        self.assertEqual([40, 50, 50, 70, 90],
                         [round(S.value_at(to_the_end, t), 3) for t in (4, 5, 6, 8, 12)])

    def test_an_offset_says_what_it_cannot_shift(self):
        for args, kwargs, said in ((([], None, None, 'x'), {}, 'illisible'),
                                   (([], 2, 2, 1), {}, 'plus tardif'),
                                   (([{'time': 0, 'value': 'blur'}], None, None, 1), {}, 'ne se décale pas'),
                                   (([], None, None, 1), {}, 'rien à décaler')):
            with self.subTest(said=said), self.assertRaisesMessage(ValueError, said):
                S.offset(*args, **kwargs)

    # ── COPIER / COLLER une automation (2026-12-13, décisions de Fabien du jour) ──

    def _line(self):
        return S.normalize_keys([{'time': 0, 'value': 0, 'shape': 'smooth'}, {'time': 2, 'value': 80, 'shape': 'ease_in'},
                                 {'time': 5, 'value': 20, 'shape': 'linear'}, {'time': 8, 'value': 60}])

    def test_a_copied_span_is_the_exact_curve_and_pasted_back_in_place_changes_nothing(self):
        line = self._line()
        clip = S.excerpt(line, 1.5, 6.5, base=10)
        self.assertAlmostEqual(5.0, clip['span'])
        for t in (0, 0.3, 1.2, 2.9, 4.4, 5.0):
            with self.subTest(t=t):
                self.assertAlmostEqual(S.value_at(line, 1.5 + t), S.value_at(clip['keys'], t), delta=1e-9)
        again = S.paste(line, clip['keys'], at=1.5, span=clip['span'], base=10)
        for t in (0, 1, 1.5, 3, 5.5, 6.5, 7, 9):
            with self.subTest(again=t):
                self.assertAlmostEqual(S.value_at(line, t, base=10), S.value_at(again, t, base=10), delta=1e-6)

    def test_a_paste_elsewhere_lays_the_curve_and_leaves_the_rest_as_it_was(self):
        line = self._line()
        clip = S.excerpt(line, 1.5, 3.5)
        flat = S.normalize_keys([{'time': 0, 'value': 50}])
        out = S.paste(flat, clip['keys'], at=10, span=clip['span'], base=50)
        self.assertEqual([50, 50], [S.value_at(out, t, base=50) for t in (4, 10)],
                         'the curve before arrives up to the edge')
        for t in (0.5, 1.0, 1.9):
            with self.subTest(t=t):
                self.assertAlmostEqual(S.value_at(line, 1.5 + t), S.value_at(out, 10 + S.JUMP_S + t), delta=1e-6)
        self.assertEqual(50, S.value_at(out, 13), 'the curve before comes back after the span')
        self.assertEqual({S.ADDED}, {k['origin'] for k in out})
        whole = S.excerpt(line)
        self.assertIsNone(whole['span'])
        replaced = S.paste(flat, whole['keys'], at=3, base=50)
        self.assertEqual((50, 60), (S.value_at(replaced, 2.9, base=50), S.value_at(replaced, 20, base=50)),
                         'a whole track replaces everything after the instant')
        self.assertEqual([{'time': 0.0, 'value': 7, 'shape': 'hold', 'origin': S.ADDED}],
                         S.excerpt([], base=7)['keys'], 'an empty track copies the value of the card')
        # Avant sa première image clé, la piste vaut la card : la copie entière le porte, tenu.
        late = S.normalize_keys([{'time': 2, 'value': 80}])
        laid = S.paste(flat, S.excerpt(late, base=10)['keys'], at=4, base=50)
        self.assertEqual([50, 10, 10, 80], [S.value_at(laid, t, base=50) for t in (3.9, 4.5, 5.9, 6.5)])

    def test_a_copy_that_starts_inside_a_smooth_passage_of_an_interval_keeps_it_moving(self):
        """Une valeur composée sur une courbe lisse n'a pas de poignées : la copie garde la forme
        du passage qui court (approchée), jamais une tenue."""
        comp = S.normalize_keys([{'time': 0, 'value': {'low': 0, 'high': 10}, 'shape': 'smooth'},
                                 {'time': 4, 'value': {'low': 8, 'high': 20}, 'shape': 'smooth'},
                                 {'time': 8, 'value': {'low': 2, 'high': 12}}])
        first = S.excerpt(comp, 1, 6)['keys'][0]
        self.assertEqual('smooth', first['shape'])
        self.assertNotEqual(S.value_at(S.excerpt(comp, 1, 6)['keys'], 0),
                            S.value_at(S.excerpt(comp, 1, 6)['keys'], 2))

    def test_values_are_mapped_in_proportion_of_the_ranges(self):
        self.assertEqual([2.125, 7, {'low': 0.25, 'high': 4, 'outside': True}, 'blur', 0.5],
                         [S.rescaled(0.5, (0, 1), (0.25, 4)), S.rescaled(7, None, (0, 1)),
                          S.rescaled({'low': 0, 'high': 1, 'outside': True}, (0, 1), (0.25, 4)),
                          S.rescaled('blur', (0, 1), (0, 9)), S.rescaled(0.5, (0, 1), (0, 1))])
        # Each range in ITS scale (2026-12-14, Fabien : « une sorte de mise en forme pour passer de
        # log à linéaire ») : ×1 of a logarithmic 1/100–100 falls in the middle of a linear range,
        # and back ; MIDI-like linear ranges are untouched.
        speed, velocity = (0.01, 100, True), (0, 127)
        self.assertEqual([63.5, 0, 127, 95.25], [round(S.rescaled(v, speed, velocity), 6) for v in (1, 0.01, 100, 10)])
        self.assertEqual([1, 0.01], [round(S.rescaled(v, velocity, speed), 9) for v in (63.5, 0)])
        self.assertEqual(0, S.rescaled(-3, speed, velocity), 'nothing below zero on a log scale')
        self.assertEqual(64, S.rescaled(64, (0, 127, False), (0, 127)))

    def test_a_copy_or_a_paste_says_what_it_cannot_do(self):
        line = self._line()
        for call, said in ((lambda: S.excerpt([]), 'rien à copier'),
                           (lambda: S.excerpt(line, 3, 3), 'plus tardif'),
                           (lambda: S.excerpt(line, 'x', 2), 'illisible'),
                           (lambda: S.paste(line, []), 'rien à coller'),
                           (lambda: S.paste(line, line, at=-1), 'instant positif'),
                           (lambda: S.paste(line, line, at='x'), 'illisible'),
                           (lambda: S.paste(line, [{'time': t, 'value': 1} for t in range(S.MAX_SAMPLES + 1)]),
                            'au plus')):
            with self.subTest(said=said), self.assertRaisesMessage(ValueError, said):
                call()

    def test_an_integer_rounds_half_up_like_the_browser(self):
        self.assertEqual([3, -2, 2, {'low': 1, 'high': 3, 'outside': True}, 'x'],
                         [S.rounded(2.5), S.rounded(-2.5), S.rounded(1.6),
                          S.rounded({'low': 0.5, 'high': 2.5, 'outside': True}), S.rounded('x')])


class BrowserTwinAgreesTest(SimpleTestCase):
    """Le jumeau navigateur (`WamaSettingTrack.valueAt`) rend les MÊMES valeurs que la brique, forme
    par forme, sur une grille — lu dans V8 comme le navigateur le lit."""

    def _grid(self):
        """Une piste qui passe par CHAQUE forme déclarée (`S.SHAPES`), en nombre puis en plage — une
        forme ajoutée y entre d'elle-même."""
        def key(time, value, shape):
            one = {'time': time, 'value': value, 'shape': shape}
            if shape == 'bezier':
                one['handles'] = [0.3, -0.4, 0.6, 1.5]
            return one
        numbers = [key(1 + n * 0.7, (10, 30, 20, 25, 50, 40, 45, 47)[n % 8], shape)
                   for n, shape in enumerate(S.SHAPES)]
        start = numbers[-1]['time'] + 1
        spans = [key(start + n * 0.5, {'low': n % 3, 'high': 9 - n, 'outside': bool(n % 2)}, shape)
                 for n, shape in enumerate(S.SHAPES)]
        return S.normalize_keys(numbers + spans + [{'time': spans[-1]['time'] + 1, 'value': 'x'}])

    def _js(self, expression):
        from py_mini_racer import MiniRacer
        ctx = MiniRacer()
        ctx.eval(JS.read_text(encoding='utf-8'))
        return json.loads(ctx.eval(f"JSON.stringify({expression})"))

    def test_the_two_sides_give_the_same_values(self):
        keys = self._grid()
        times = [n / 40 for n in range(0, int(keys[-1]['time'] * 40) + 40)]
        js = self._js(f"{json.dumps(times)}.map(function (t) {{"
                      f" return WamaSettingTrack.valueAt({json.dumps(keys)}, t, 0); }})")
        for t, theirs in zip(times, js):
            ours = S.value_at(keys, t, base=0)
            with self.subTest(t=t):
                if isinstance(ours, dict):
                    self.assertEqual(set(ours), set(theirs))
                    for name, value in ours.items():
                        if isinstance(value, float):
                            self.assertAlmostEqual(value, theirs[name], places=9)
                        else:
                            self.assertEqual(value, theirs[name])
                elif isinstance(ours, (int, float)):
                    self.assertAlmostEqual(ours, theirs, places=9)
                else:
                    self.assertEqual(ours, theirs)

    def test_the_two_sides_list_the_same_shapes_and_round_and_read_an_instant_alike(self):
        self.assertEqual(
            [list(S.SHAPES), {k: list(v) for k, v in S.EASING_HANDLES.items()}],
            self._js("[WamaSettingTrack.SHAPES, WamaSettingTrack.EASING_HANDLES]"))
        values = [2.5, -2.5, 1.49, {'low': 0.5, 'high': 7.5, 'outside': False}, 'x']
        self.assertEqual([S.rounded(v) for v in values],
                         self._js(f"{json.dumps(values)}.map(WamaSettingTrack.rounded)"))
        keys = _keys((1, 10, 'linear'), (3, 30, 'hold'))
        self.assertEqual([5, 5], self._js(
            f"[NaN, Infinity].map(function (t) {{ return WamaSettingTrack.valueAt("
            f"{json.dumps(keys)}, t, 5); }})"))
        raw = [{'time': 0.0, 'value': 0, 'shape': 'wobble'}, {'time': 2.0, 'value': 20, 'shape': 'hold'}]
        self.assertEqual(S.value_at(raw, 1), self._js(f"WamaSettingTrack.valueAt({json.dumps(raw)}, 1)"))

    def test_the_served_copy_is_the_source(self):
        self.assertEqual(JS.read_bytes(), SERVED.read_bytes())


class WriteModesTest(SimpleTestCase):
    """Les modes d'ENREGISTREMENT pendant la lecture (marche 3) : UNE conduite au navigateur
    (`wama-write-modes.js`), celle de l'écriture d'un texte et des réglages qui varient — ses noms
    ceux que le serveur déclare (`WRITE_PASS_MODES`) ; Touch, Latch et Write s'arment et se
    referment comme dans les stations audio. Sous V8, sur un axe simulé."""

    WRITE_MODES_JS = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-write-modes.js'

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        self.engine.eval('''
            var window = {}, document = {createElement: function (tag) {
                return {tag: tag, children: [], appendChild: function (c) { this.children.push(c); return c; }};
            }};''' + self.WRITE_MODES_JS.read_text(encoding='utf-8') + '''
            var state = {playing: false, rate: 1, time: 0}, subs = [], passes = [];
            var axis = {playing: function () { return state.playing; }, rate: function () { return state.rate; },
                        time: function () { return state.time; },
                        subscribe: function (fn) { subs.push(fn); fn({reason: 'subscribe', playing: state.playing, rate: state.rate}); }};
            function go(playing, time, rate, reason) {
                state.playing = playing; state.time = time; state.rate = rate == null ? 1 : rate;
                subs.forEach(function (fn) { fn({playing: playing, rate: state.rate, reason: reason || 'state'}); });
            }
            function at(time) { go(state.playing, time, state.rate, 'tick'); }
            var R = window.WamaWriteModes.writer({axis: axis, onDisarm: function (s, e) { passes.push([s, e]); }});
        ''')

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def test_the_modes_are_those_of_the_server_and_the_served_copy_is_the_source(self):
        self.assertEqual(list(S.WRITE_PASS_MODES), self._eval('return window.WamaWriteModes.MODES;'))
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'wama-write-modes.js'
        self.assertEqual(self.WRITE_MODES_JS.read_bytes(), served.read_bytes())
        options = self._eval('''
            var sel = window.WamaWriteModes.select({extra: [['complement', 'Complément']], hints: {touch: ' (R)'}});
            return sel.children.map(function (o) { return [o.value, o.textContent]; });''')
        self.assertEqual([['', 'Lecture'], ['complement', 'Complément'], ['touch', 'Touch (R)'],
                          ['latch', 'Latch'], ['write', 'Write']], options)

    def test_touch_latch_and_write_arm_and_close_like_an_automation_pass(self):
        passes = self._eval('''
            R.setMode('touch'); R.touch();                       // à l'arrêt : rien ne s'arme
            go(true, 1); at(2); R.touch(); at(3); R.release();   // Touch : tenu de 2 à 3
            at(3.5); R.setMode('latch'); at(4); R.touch(); at(5); R.release(); go(false, 6);   // Latch : jusqu'à l'arrêt
            go(true, 7); R.setMode('write'); go(false, 9);       // Write : toute la lecture
            go(true, 10); at(11); R.setMode('');                 // quitter le mode referme
            R.setMode('complement'); R.touch(); R.tick();         // un mode propre à une brique n'arme rien
            R.setMode('latch'); R.touch(); go(true, 13, -1);     // un passage en arrière referme
            return passes;''')
        self.assertEqual([[2, 3], [4, 6], [7, 9], [10, 11], [11, 13]], passes)

    def test_a_jump_closes_the_pass_where_playback_was_and_cancel_writes_nothing(self):
        passes = self._eval('''
            go(true, 0); R.setMode('latch'); at(1); R.touch(); at(2);
            go(true, 8, 1, 'seek'); at(9);              // aller à : fermée à 2, rouverte à 8
            at(3);                                      // la boucle revient : fermée à 9, rouverte à 3
            at(4); R.cancel(); go(false, 5);            // abandonnée : rien d'écrit
            go(true, 0); R.setMode('touch'); at(1); R.touch(); at(2);
            go(true, 6, 1, 'goto'); at(7); R.release(); // Touch tenue : rouverte après le saut
            R.touch(); R.release();                     // un clic : une passe d'un instant (la brique la range
            go(true, 9, 1, 'seek'); at(10); go(false, 11);   //  comme une valeur réglée) ; lâchée : rien après
            return [passes, window.WamaWriteModes.BAND, window.WamaWriteModes.badge('x').className];''')
        self.assertEqual([[1, 2], [8, 9], [1, 2], [6, 7], [7, 7]], passes[0])
        self.assertEqual(('rgba(239,68,68,0.32)', 'badge bg-danger d-none'), tuple(passes[1:]))


class KeyframesOnScreenTest(SimpleTestCase):
    """La piste d'un réglage À L'ÉCRAN (`ROUTE §10.7.15` ②) : la ligne de temps commune
    (`wama-timeline.js`) offre les gestes que la piste DÉCLARE (`setting_tracks.KEY_GESTURES`, lus
    ici, jamais recopiés) sur ses images clés, en dessine la courbe par le jumeau des process, et la
    zone temporelle de l'aperçu la passe à la vue — sous V8, comme le navigateur les lit."""

    def setUp(self):
        from py_mini_racer import MiniRacer

        from wama.common.catalog.marks import IN_PLACE
        from wama.common.services.setting_tracks import KEY_GESTURES
        common = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
        self.engine = MiniRacer()
        self.engine.eval('var window = {};' + ''.join(
            (common / name).read_text(encoding='utf-8')
            for name in ('wama-setting-track.js', 'wama-durations.js', 'wama-timeline.js',
                         'wama-time-zone.js')))
        keys = [{'rank': 0, 'mark': {'time': 1, 'value': 0, 'shape': 'linear'}},
                {'rank': 1, 'mark': {'time': 3, 'value': 100, 'shape': 'hold'}}]
        lane = {'key': 'setting:x', 'kind': 'events', 'gestures': list(KEY_GESTURES), 'edits': IN_PLACE,
                'entries': keys, 'setting': {'name': 'x', 'base': 50, 'min': 0, 'max': 100}}
        self.engine.eval(f'var T = window.WamaTimeline, Z = window.WamaTimeZone, '
                         f'S = window.WamaSettingTrack, LANE = {json.dumps(lane)};')

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def test_the_gestures_of_a_keyframe_are_offered_where_they_make_sense(self):
        out = self._eval('''
            function names(o) { var k = {}; Object.keys(o).forEach(function (n) { k[n] = o[n]; }); return k; }
            return [names(T.offered(LANE, [], 2, 10)), names(T.offered(LANE, [], 3, 10)),
                    names(T.offered(LANE, [1], 2, 10)), names(T.offered(LANE, [0, 1], 2, 10))];
        ''')
        free, taken, one, two = out
        self.assertEqual(([{'gesture': 'add', 'time': 2}], []), (free['add'], free['delete']),
                         'à la tête de lecture : poser')
        self.assertEqual((False, False), ('undo' in free, 'reset' in free),
                         'défaire passe par l’historique de la card, au bout de la ligne (2026-12-09) : '
                         'la barre ne l’offre plus')
        self.assertEqual(([], []), (taken['add'], taken['move']), 'une image clé est déjà à cet instant')
        self.assertEqual(([{'gesture': 'move', 'mark': 1, 'to': 2}], [{'gesture': 'delete', 'mark': 1}],
                          [{'gesture': 'label', 'mark': 1}], [{'gesture': 'label', 'mark': 1}]),
                         (one['move'], one['delete'], one['label'], one['shape']))
        self.assertEqual(([], [1, 0]), (two['move'], [b['mark'] for b in two['delete']]),
                         'retirées de la dernière à la première ; on n’en amène qu’une')

    def test_every_gesture_a_setting_track_states_has_its_tool_and_a_segment_track_keeps_its_own(self):
        from wama.common.services.setting_tracks import KEY_GESTURES
        tools = {name for name, *_rest in self._eval('return T.EDIT_TOOLS;')}
        self.assertLessEqual(set(KEY_GESTURES), tools)
        said = self._eval('''
            var parts = {kind: 'segments', gestures: ['mask', 'label'], edits: 'derived', edited: 1,
                         entries: [{rank: 0, mark: {start: 0, end: 4}}]};
            var tools = ['add', 'move', 'delete', 'shape', 'mask'];
            return [tools.map(function (n) { return T.stated(LANE, n); }),
                    tools.map(function (n) { return T.stated(parts, n); }),
                    T.offered(parts, [0], 2, 10).mask, T.offered(parts, [0], 2, 10).add];
        ''')
        self.assertEqual([True, True, True, True, False], said[0])
        self.assertEqual([False, False, False, False, True], said[1])
        self.assertEqual((False, False), (self._eval("return T.stated(LANE, 'undo');"),
                                          self._eval("return T.stated(LANE, 'reset');")),
                         'défaire et tout retirer ne sont plus des outils de la barre (2026-12-09)')
        self.assertEqual(([{'gesture': 'mask', 'mark': 0}], []), (said[2], said[3]))
        # RÉORDONNER (2026-12-14) : UN segment choisi avance ou recule d'un VOISIN MONTRÉ (le rang 2,
        # hors de la card, n'est pas envoyé à la ligne) ; une piste de réglage n'a pas ces outils.
        moved = self._eval('''
            var shots = {kind: 'segments', gestures: ['reorder', 'mask'], edits: 'derived',
                         entries: [{rank: 0, mark: {start: 0, end: 4}}, {rank: 1, mark: {start: 4, end: 8}},
                                   {rank: 3, mark: {start: 12, end: 16}}]};
            var o = T.offered(shots, [1], 2, 16), first = T.offered(shots, [0], 2, 16);
            return [o.earlier, o.later, first.earlier, T.offered(shots, [0, 1], 2, 16).later,
                    T.stated(shots, 'earlier'), T.stated(LANE, 'earlier'), T.stated(LANE, 'later')];
        ''')
        self.assertEqual([[{'gesture': 'reorder', 'mark': 1, 'to': 0}],
                          [{'gesture': 'reorder', 'mark': 1, 'to': 3}], [], [], True, False, False], moved)

    def test_the_curve_is_the_value_the_processes_read(self):
        out = self._eval('''
            var keys = LANE.entries.map(function (e) { return e.mark; });
            var curve = T.curveOf(LANE, 0, 4, 8);
            var expected = curve.map(function (p) { return S.valueAt(keys, p[0] / 8 * 4, 50) / 100; });
            var choice = JSON.parse(JSON.stringify(LANE));
            choice.setting = {name: 'mode', base: 'a'};
            choice.entries = [{rank: 0, mark: {time: 1, value: 'b'}}];
            return [curve.map(function (p) { return p[1]; }), expected, T.curveOf(choice, 0, 4, 8),
                    T.curveOf({entries: LANE.entries}, 0, 4, 8)];
        ''')
        self.assertEqual(out[1], out[0])
        self.assertEqual([0.5, 0.0, 0.5, 1.0, 1.0], out[0], 'la card avant la première, la courbe, la dernière')
        self.assertEqual([None, None], out[2:])
        # A LOGARITHMIC setting (2026-12-14, the playback speed) : ×1 in the middle of 1/100–100, ×10
        # at three quarters ; its diamonds and its colour on the same scale.
        log = self._eval('''
            var lane = {setting: {name: 'playback_speed', base: 1, min: 0.01, max: 100, scale: 'log'},
                        entries: [{rank: 0, mark: {time: 0, value: 10, shape: 'hold'}}],
                        color_by: 'value', scale: 'intensity', steps: [0.01, 100]};
            var range = T.valueRange(lane), linear = JSON.parse(JSON.stringify(lane));
            linear.setting.scale = '';
            var r6 = function (v) { return Math.round(v * 1e6) / 1e6; };
            return [range, T.curveOf(lane, 0, 4, 4).map(function (p) { return r6(p[1]); }),
                    r6(T.heightOf(range, 1)), T.heightOf(range, 0), T.heightOf(T.valueRange(linear), 1)];
        ''')
        self.assertEqual([0.01, 100, True], log[0])
        self.assertEqual([0.75, 0.75, 0.75], log[1])
        self.assertEqual([0.5, 0], log[2:4])
        self.assertAlmostEqual(0.99 / 99.99, log[4], msg='a linear setting keeps its linear height')

    def test_a_track_kept_in_place_that_is_not_a_setting_keeps_the_path_of_segments(self):
        """Seule une piste de RÉGLAGE se range sans liste de gestes : une autre piste rangée sur place
        (des phrases) garde la fusion — le chemin d'avant les images clés. Défaire ne s'offre plus
        dans la barre, pour aucune piste : il passe par l'historique de la card (2026-12-09)."""
        said = self._eval('''
            var lines = {kind: 'segments', gestures: ['merge', 'split'], edits: 'in_place', edited: 1,
                         entries: [{rank: 0, mark: {start: 0, end: 4}}, {rank: 1, mark: {start: 4, end: 8}}]};
            var o = T.offered(lines, [0, 1], 6, 10);
            return [o.merge, 'undo' in o, 'reset' in o, T.stated(lines, 'undo'), T.KEY_GAP > 0];
        ''')
        self.assertEqual([[{'gesture': 'merge', 'mark': 0, 'count': 2}], False, False, False, True], said)

    def test_a_copy_spans_the_chosen_time_and_a_paste_goes_to_the_track_of_the_same_setting(self):
        """COPIER / COLLER à l'écran (2026-12-13) : la plage copiée est celle choisie sur l'axe (de son
        début à sa fin), une copie va sur la piste du même réglage, une copie seule sur la piste en
        main ; la piste dit la nature qu'elle prend, et la zone demande la copie par la route."""
        from wama.common.services.setting_tracks import CLIP_KIND
        out = self._eval(f'''
            var x = {{name: 'x', label: 'X'}}, y = {{name: 'y', label: 'Y'}};
            var lanes = [{{key: 'setting:x', name: 'x'}}, {{key: 'setting:z', name: 'z'}}];
            return [T.selectionHull([[3, 4], [1, 2]]), T.selectionHull([[2, 2]]),
                    T.pastePlan([x, y], lanes, 'setting:z'), T.pastePlan([y], lanes, 'setting:z'),
                    T.clipKindOf({{setting: {{clip_kind: {json.dumps(CLIP_KIND)}}}}}), T.clipKindOf(LANE),
                    Z.clipQuery('setting:x', [1, 2.5]), Z.clipQuery('setting:x', null)];
        ''')
        self.assertEqual([[1, 4], None,
                          {'pairs': [['setting:x', {'name': 'x', 'label': 'X'}]], 'missing': ['Y']},
                          {'pairs': [['setting:z', {'name': 'y', 'label': 'Y'}]], 'missing': []},
                          CLIP_KIND, '',
                          '?track=setting%3Ax&clip=1&start=1&end=2.5', '?track=setting%3Ax&clip=1'], out)

    def test_the_common_clipboard_keeps_one_copy_per_kind_and_tells_who_listens(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = this, store = {}, said = []; window.addEventListener = function () {};'
                    'window.localStorage = {getItem: function (k) { return store[k] || null; },'
                    ' setItem: function (k, v) { store[k] = String(v); }};')
        engine.eval((Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
                     / 'wama-clipboard.js').read_text(encoding='utf-8'))
        out = json.loads(engine.eval('''
            var off = WamaClipboard.subscribe(function (kind) { said.push(kind); });
            WamaClipboard.put('automation', {tracks: [1]}); WamaClipboard.put('notes', {n: 1});
            WamaClipboard.put('automation', {tracks: [2]}); off(); WamaClipboard.put('notes', {n: 2});
            JSON.stringify([WamaClipboard.get('automation'), WamaClipboard.get('notes'),
                            WamaClipboard.get('style'), said, Object.keys(JSON.parse(store['wama.clipboard']))]);
        '''))
        self.assertEqual([{'tracks': [2]}, {'n': 2}, None, ['automation', 'notes', 'automation'],
                          ['automation', 'notes']], out)
        # Stockage plein : la copie neuve reste celle de la page, jamais l'ancienne relue.
        full = json.loads(engine.eval('''
            window.localStorage.setItem = function () { throw new Error('quota'); };
            WamaClipboard.put('automation', {tracks: [3]});
            JSON.stringify([WamaClipboard.get('automation'), WamaClipboard.get('notes')]);
        '''))
        self.assertEqual([{'tracks': [3]}, {'n': 2}], full)

    def test_the_preview_zone_passes_a_setting_to_its_lines_and_shows_one_that_varies(self):
        out = self._eval('''
            var used = Object.assign({count: 2}, LANE), idle = Object.assign({}, LANE, {key: 'setting:y', count: 0});
            var plain = {key: 'parts', label: 'Parties', kind: 'segments', count: 4};
            var marks = {held: true, main: '', tracks: [used, idle, plain]};
            var lines = Z.lanes(marks, {}, {});
            return [Z.mainOf(marks).key, lines.map(function (l) { return l.key; }),
                    lines.filter(function (l) { return l.key === 'setting:x'; })[0].setting.name,
                    lines.filter(function (l) { return l.key === 'setting:x'; })[0].edits];
        ''')
        self.assertEqual(['parts', ['setting:x', 'parts'], 'x', 'in_place'], out)


class OverTimeIsDeclaredOnBothHalvesTest(SimpleTestCase):
    """Une piste n'est proposée que si le SCHÉMA laisse varier le réglage et qu'un PROCESS l'honore —
    vrai pour toute app, lu sur les déclarations (aucun nom d'app ici, sauf le premier lecteur)."""

    def test_every_honoured_setting_is_said_to_vary_and_honoured_in_a_known_way(self):
        from wama.common.services import process_pipeline
        from wama.common.utils.param_schema import _pget, declared_param_schemas
        process_pipeline._load_declarations()
        self.assertIn('anonymizer', process_pipeline.APP_PIPELINES)
        for app, pipeline in sorted(process_pipeline.APP_PIPELINES.items()):
            honoured = {n: how for spec in pipeline.specs
                        for n, how in dict(spec.over_time or {}).items()}
            if not honoured:
                continue
            varying = {_pget(p, 'name') for schema in
                       ((declared_param_schemas(app) or {}).get('schemas') or {}).values()
                       for p in schema if _pget(p, 'over_time')}
            for name, how in honoured.items():
                with self.subTest(app=app, setting=name):
                    self.assertIn(how, S.HONOURS)
                    self.assertIn(name, varying, 'honoré par un process, non déclaré au schéma')

    def test_a_setting_said_to_vary_is_honoured_by_some_process(self):
        # Sinon la déclaration est morte : le schéma promet une variation qu'aucun moteur ne joue.
        from wama.common.services import process_pipeline
        from wama.common.services.setting_tracks import trackable
        from wama.common.utils.param_schema import _pget, declared_param_schemas
        process_pipeline._load_declarations()
        measured = 0
        for app in sorted(process_pipeline.APP_PIPELINES):
            for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
                for p in schema:
                    if _pget(p, 'over_time'):
                        measured += 1
                        with self.subTest(app=app, setting=_pget(p, 'name')):
                            self.assertIn(_pget(p, 'name'), trackable(app))
        self.assertTrue(measured, 'no schema lets a setting vary in time: nothing measured')

    def test_the_declaration_is_exported_only_when_set(self):
        from wama.common.services import process_pipeline
        process_pipeline._load_declarations()
        for app, pipeline in sorted(process_pipeline.APP_PIPELINES.items()):
            nodes = {n['id']: n for n in pipeline.graph()['nodes']}
            for spec in pipeline.specs:
                process = (nodes.get(spec.key) or {}).get('process') or {}
                with self.subTest(app=app, process=spec.key):
                    if spec.over_time:
                        self.assertEqual(dict(spec.over_time), process['over_time'])
                    else:
                        self.assertNotIn('over_time', process)

    def test_a_card_is_offered_only_the_tracks_of_the_processes_of_its_domain(self):
        # Le domaine d'une card est une DONNÉE fixe (`ProcessSpec.domains`) : un process réservé à un
        # autre domaine ne lui offre aucune piste.
        from unittest import mock

        from wama.common.services import process_pipeline
        from wama.common.services.setting_tracks import trackable
        from wama.common.utils import app_modes
        process_pipeline._load_declarations()
        measured = 0
        for app, pipeline in sorted(process_pipeline.APP_PIPELINES.items()):
            for spec in pipeline.specs:
                if not (spec.over_time and spec.domains):
                    continue
                measured += 1
                card = types.SimpleNamespace(_meta=types.SimpleNamespace(app_label=app))
                own = set(spec.over_time) - {n for other in pipeline.specs if other is not spec
                                             and not other.domains for n in (other.over_time or {})}
                with self.subTest(app=app, process=spec.key):
                    with mock.patch.object(app_modes, 'element_domain_or_first',
                                           return_value=spec.domains[0]):
                        self.assertTrue(set(spec.over_time) <= set(trackable(card)))
                    with mock.patch.object(app_modes, 'element_domain_or_first',
                                           return_value='another-domain'):
                        self.assertFalse(own & set(trackable(card)))
        self.assertTrue(measured, 'no process reserved to a domain plays a setting in time')


class TaskReadsTheValueAtItsInstantTest(SimpleTestCase):
    """La glu lit la valeur À L'INSTANT (`ctx.setting_at`) ou par tranches (`ctx.setting_slices`) —
    celle de la piste PHOTOGRAPHIÉE par le process, sinon la valeur de la card."""

    def _ctx(self, tracks, **item):
        from wama.common.services.process_pipeline import TRACKS_KEY
        from wama.common.utils.task_skeleton import TaskContext
        said = []
        from django.db import models
        fields = {name: models.IntegerField() for name, value in item.items() if isinstance(value, int)}
        meta = types.SimpleNamespace(app_label='anonymizer', get_field=lambda name: fields[name])
        ctx = types.SimpleNamespace(
            snapshot={TRACKS_KEY: tracks} if tracks else {},
            item=types.SimpleNamespace(_meta=meta, **item),
            console=said.append)
        for name in ('setting_track', 'setting_at', 'setting_slices', 'tracked_settings',
                     '_setting_base'):
            setattr(ctx, name, getattr(TaskContext, name).__get__(ctx))
        return ctx, said

    def test_a_track_gives_the_value_at_the_instant_and_an_integer_field_stays_integer(self):
        keys = _keys((1, 11, 'linear'), (3, 31, 'hold'))
        ctx, said = self._ctx({'blur_ratio': keys}, blur_ratio=5)
        self.assertEqual([5, 11, 21, 31], [ctx.setting_at('blur_ratio', t) for t in (0, 1, 2, 9)])
        self.assertIsInstance(ctx.setting_at('blur_ratio', 1.5), int)
        self.assertEqual(1, len(said))
        self.assertEqual([[0, 1, 5], [1, 3, 21], [3, 4, 31]],
                         ctx.setting_slices('blur_ratio', 0, 4, step=10))
        self.assertIsInstance(ctx.setting_slices('blur_ratio', 1, 3, step=0.3)[0][2], int)
        self.assertEqual(['blur_ratio'], ctx.tracked_settings())

    def test_without_a_track_the_card_value_holds_for_the_whole_file(self):
        ctx, said = self._ctx({}, blur_ratio=7)
        self.assertEqual((7, [[0, 4, 7]], [], []),
                         (ctx.setting_at('blur_ratio', 2), ctx.setting_slices('blur_ratio', 0, 4),
                          said, ctx.tracked_settings()))


class TrackLivesWithItsCardTest(TestCase):
    """La table des pistes : posée par la route commune, lue par la photo du process, recopiée à la
    duplication, retirée avec la card et par le balayage des orphelins, lue comme une piste de
    marques. La card d'accueil est celle du premier lecteur ; le réglage se lit des déclarations."""

    @classmethod
    def setUpTestData(cls):
        cls.me = get_user_model().objects.create_user('tracks_me', password='x')
        cls.other = get_user_model().objects.create_user('tracks_other', password='x')

    def setUp(self):
        from wama.anonymizer.models import Media
        self.media = Media.objects.create(user=self.me, file='users/1/x.mp4', blur_ratio=5)

    def _post(self, user, body, pk=None):
        from django.urls import reverse
        self.client.force_login(user)
        return self.client.post(
            reverse('common:api_setting_tracks', args=['anonymizer', pk or self.media.pk]),
            data=json.dumps(body), content_type='application/json')

    def test_a_track_is_set_converted_by_the_schema_and_enters_the_snapshot(self):
        from wama.common.services import setting_tracks
        from wama.common.services.process_pipeline import TRACKS_KEY, app_pipeline
        pipeline = app_pipeline('anonymizer')
        blur = pipeline.spec('blur')
        before = pipeline.snapshot(blur, self.media)
        self.assertNotIn(TRACKS_KEY, before)
        response = self._post(self.me, {'name': 'blur_ratio', 'keys': [
            {'time': 2, 'value': '400', 'shape': 'ease_in_out'}, {'time': 0, 'value': 9}]})
        self.assertEqual(200, response.status_code, response.content)
        keys = setting_tracks.track_of(self.media, 'blur_ratio')
        self.assertEqual([(0.0, 9), (2.0, 99)], [(k['time'], k['value']) for k in keys])
        self.assertEqual({'blur_ratio': keys}, pipeline.snapshot(blur, self.media)[TRACKS_KEY])
        self.assertNotIn(TRACKS_KEY, pipeline.snapshot(pipeline.spec('detect'), self.media))
        self._post(self.me, {'name': 'blur_ratio', 'keys': []})
        self.assertEqual(before, pipeline.snapshot(blur, self.media))

    def test_a_setting_that_does_not_vary_or_a_card_of_another_account_is_turned_away(self):
        response = self._post(self.me, {'name': 'roi_enlargement', 'keys': [{'time': 0, 'value': 1}]})
        self.assertEqual(400, response.status_code)
        self.assertIn('blur_ratio', response.json()['error'])
        self.assertEqual(404, self._post(self.other, {'name': 'blur_ratio', 'keys': []}).status_code)
        self.client.force_login(self.me)
        from django.urls import reverse
        self.assertEqual(405, self.client.put(
            reverse('common:api_setting_tracks', args=['anonymizer', self.media.pk])).status_code)

    def test_an_unreadable_value_is_turned_down_never_replaced_by_the_default(self):
        from wama.common.services import setting_tracks
        response = self._post(self.me, {'name': 'blur_ratio', 'keys': [{'time': 1, 'value': 'forte'}]})
        self.assertEqual(400, response.status_code)
        self.assertIn('forte', response.json()['error'])
        self.assertEqual([], setting_tracks.track_of(self.media, 'blur_ratio'))

    def test_a_card_of_another_domain_has_no_track_to_offer(self):
        from wama.anonymizer.models import Media
        from wama.common.services import setting_tracks
        document = Media.objects.create(user=self.me, file='users/1/x.pdf', media_type='document')
        self.assertEqual(({}, {'blur_ratio': 'frame', setting_tracks.PLAYBACK_SPEED: setting_tracks.PLAYBACK}),
                         (setting_tracks.trackable(document), setting_tracks.trackable(self.media)))
        response = self._post(self.me, {'name': 'blur_ratio', 'keys': [{'time': 0, 'value': 9}]},
                              pk=document.pk)
        self.assertEqual(400, response.status_code)

    def test_any_card_that_plays_a_video_or_a_sound_may_vary_its_playback_speed(self):
        """2026-12-07 (décisions de Fabien : la lecture d'abord, commune comme la coupe) : la vitesse
        de LECTURE est un réglage déclaré UNE fois au commun, offert à toute card qui montre une vidéo
        ou un son — pas à une image, pas à un document —, passé par la même porte que les autres,
        posé par la même route ; aucun process ne l'honore (c'est l'axe qui la lit), donc aucune
        photo ne change ; la page reçoit ses images clés avec l'index (`setting.keys`)."""
        from wama.anonymizer.models import Media
        from wama.common.services import setting_tracks
        from wama.common.services.process_pipeline import app_pipeline
        from wama.common.utils.param_schema import SettingsRefused
        name = setting_tracks.PLAYBACK_SPEED
        image = Media.objects.create(user=self.me, file='users/1/p.jpg')
        document = Media.objects.create(user=self.me, file='users/1/x.pdf', media_type='document')
        self.assertEqual((setting_tracks.PLAYBACK, None, None),
                         (setting_tracks.offered_settings(self.media).get(name),
                          setting_tracks.trackable(image).get(name), setting_tracks.trackable(document).get(name)))
        pipeline = app_pipeline('anonymizer')
        before = {spec.key: pipeline.snapshot(spec, self.media) for spec in pipeline.specs}
        with self.assertRaises(SettingsRefused):
            setting_tracks.set_track(self.media, name, [{'time': 0, 'value': 'vite'}])
        kept = setting_tracks.set_track(self.media, name, [{'time': 0, 'value': '900'}, {'time': 2, 'value': 0.005}])
        self.assertEqual([(0.0, 100.0), (2.0, 0.01)], [(k['time'], k['value']) for k in kept],
                         'converted and bounded by the declaration (1/100 - 100)')
        self.assertEqual(before, {spec.key: pipeline.snapshot(spec, self.media) for spec in pipeline.specs})
        lane = next(e for e in setting_tracks.face_entries(self.media) if e['key'] == f'setting:{name}')
        self.assertEqual((1.0, kept, setting_tracks.PLAYBACK, 'Vitesse de lecture', 'log'),
                         (lane['setting']['base'], lane['setting']['keys'], lane['setting']['honoured'], lane['label'],
                          lane['setting']['scale']))
        blur = next(e for e in setting_tracks.face_entries(self.media) if e['key'] == 'setting:blur_ratio')
        self.assertNotIn('keys', blur['setting'], 'a track a process reads is read by its lines')

    def test_a_track_is_read_as_a_track_of_marks(self):
        from wama.common.catalog import marks
        from wama.common.services import setting_tracks
        setting_tracks.set_track(self.media, 'blur_ratio', [
            {'time': 1, 'value': 3, 'shape': 'linear'}, {'time': 4, 'value': 31, 'origin': 'latch'}])
        read = marks.read_tracks(self.media, tracks=setting_tracks.marks_tracks(self.media))
        self.assertEqual([{'time': 1.0, 'value': 3, 'shape': 'linear', 'origin': marks.ADDED},
                          {'time': 4.0, 'value': 31, 'shape': 'hold', 'origin': 'latch'}],
                         read['setting:blur_ratio'])

    def test_the_page_preload_reads_every_track_in_one_query(self):
        from wama.anonymizer.models import Media
        from wama.common.services import setting_tracks
        from wama.common.services.process_pipeline import TRACKS_MEMO, preload
        second = Media.objects.create(user=self.me, file='users/1/y.mp4')
        setting_tracks.set_track(self.media, 'blur_ratio', [{'time': 1, 'value': 3}])
        items = list(Media.objects.filter(pk__in=[self.media.pk, second.pk]).order_by('pk'))
        from wama.common.models import SettingTrack
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as seen:
            preload(items)
        table = SettingTrack._meta.db_table
        self.assertEqual(1, sum(table in q['sql'] for q in seen.captured_queries))
        self.assertEqual(({'blur_ratio'}, {}),
                         (set(items[0].__dict__[TRACKS_MEMO]), items[1].__dict__[TRACKS_MEMO]))

    def test_duplication_copies_the_track_and_removal_takes_it_away(self):
        from wama.common.models import SettingTrack
        from wama.common.services import setting_tracks
        from wama.common.services.process_runs import forget_orphans
        from wama.common.utils.queue_duplication import duplicate_instance, forget_traces
        setting_tracks.set_track(self.media, 'blur_ratio', [{'time': 1, 'value': 3}])
        copy = duplicate_instance(self.media)
        self.assertEqual(setting_tracks.track_of(self.media, 'blur_ratio'),
                         setting_tracks.track_of(copy, 'blur_ratio'))
        forget_traces(copy)
        self.assertEqual([], setting_tracks.track_of(copy, 'blur_ratio'))
        orphan_pk = self.media.pk
        type(self.media).objects.filter(pk=orphan_pk)._raw_delete('default')   # sans signal : ses traces restent
        self.assertTrue(SettingTrack.objects.filter(object_id=str(orphan_pk)).exists(), 'an orphan to sweep')
        # Le balayage laisse passer un délai de grâce : la ligne est vieillie.
        from datetime import timedelta

        from django.utils import timezone
        SettingTrack.objects.filter(object_id=str(orphan_pk)).update(
            updated_at=timezone.now() - timedelta(days=30))
        forget_orphans()
        self.assertFalse(SettingTrack.objects.filter(app='anonymizer', object_id=str(orphan_pk))
                         .exists())

    def test_the_assistant_lists_and_sets_a_track_through_the_same_route(self):
        from wama import tool_api as T
        from wama.common.tests.tests_tool_api_coverage import _account
        me = _account('tracks_assistant', role='recherche')
        from wama.anonymizer.models import Media
        media = Media.objects.create(user=me, file='users/1/z.mp4', blur_ratio=5)
        out = T.execute_tool('set_setting_track', {'app': 'anonymizer', 'pk': media.pk,
                                                   'name': 'blur_ratio',
                                                   'keys': '[{"time": 1, "value": 15}]'}, me)
        self.assertNotIn('error', out, out)
        listed = T.execute_tool('list_setting_tracks', {'app': 'anonymizer', 'pk': media.pk}, me)
        self.assertEqual(('frame', 5, 15),
                         (listed['settings']['blur_ratio']['honoured'],
                          listed['settings']['blur_ratio']['base'],
                          listed['tracks']['blur_ratio'][0]['value']))
        self.assertIn('error', T.execute_tool('set_setting_track', {
            'app': 'anonymizer', 'pk': media.pk, 'name': 'blur_ratio',
            'keys': [{'time': 1, 'value': 2, 'shape': 'wobble'}]}, me))

    # ── Marche 2 (`ROUTE §10.7.15` ②) : la piste à l'écran, ses gestes par la route des marques ──

    def _gesture(self, user, body):
        from django.urls import reverse
        self.client.force_login(user)
        return self.client.post(reverse('common:api_marks_edit', args=['anonymizer', self.media.pk]),
                                data=json.dumps(body), content_type='application/json')

    def _rows(self):
        from wama.common.services import setting_tracks
        return [(k['time'], k['value'], k.get('shape', S.DEFAULT_SHAPE), k['origin'])
                for k in setting_tracks.track_of(self.media, 'blur_ratio')]

    def test_keyframes_are_placed_retouched_moved_and_removed_by_the_gestures_of_marks(self):
        key = 'setting:blur_ratio'
        added = self._gesture(self.me, {'track': key, 'gesture': 'add', 'time': 2})
        self.assertEqual((200, 1), (added.status_code, added.json().get('count')), added.content)
        # Sans valeur dite, celle que le réglage a À CET INSTANT : ici, la valeur de la card.
        self.assertEqual([(2.0, 5, 'hold', S.ADDED)], self._rows())
        self._gesture(self.me, {'track': key, 'gesture': 'add', 'time': 4, 'set': {'value': '31'}})
        self._gesture(self.me, {'track': key, 'gesture': 'label', 'mark': 0,
                                'set': {'shape': 'ease_in_out'}})
        self._gesture(self.me, {'track': key, 'gesture': 'add', 'time': 3})
        between = self._rows()[1][1]
        self.assertTrue(5 < between < 31 and between % 2, between)  # lue sur la courbe, sur la grille
        self._gesture(self.me, {'track': key, 'gesture': 'delete', 'mark': 1})
        self._gesture(self.me, {'track': key, 'gesture': 'move', 'mark': 0, 'to': 1})
        # La valeur passe la porte des réglages : '400' devient la borne haute, jamais un défaut.
        self._gesture(self.me, {'track': key, 'gesture': 'label', 'mark': 1, 'set': {'value': '400'}})
        self.assertEqual([(1.0, 5, 'ease_in_out', S.ADDED), (4.0, 99, 'hold', S.ADDED)], self._rows())
        for refused in ({'gesture': 'redo'}, {'gesture': 'mask', 'mark': 0},
                        {'gesture': 'move', 'mark': 0, 'to': 4},
                        {'gesture': 'label', 'mark': 0, 'set': {'shape': 'wobble'}}):
            with self.subTest(refused=refused):
                self.assertEqual(400, self._gesture(self.me, {'track': key, **refused}).status_code)
        self.assertEqual(404, self._gesture(self.other, {'track': key, 'gesture': 'reset'}).status_code)
        self.assertEqual(2, len(self._rows()))
        self._gesture(self.me, {'track': key, 'gesture': 'reset'})
        self.assertEqual([], self._rows())

    def test_a_pass_recorded_during_playback_is_one_more_gesture_of_the_marks_route(self):
        """Marche 3 : une passe Touch / Latch / Write se range par le geste `write` de la même route
        que les autres (la même porte, le même verrou) — et l'assistant l'écrit par le même outil."""
        key = 'setting:blur_ratio'
        done = self._gesture(self.me, {'track': key, 'gesture': 'write', 'start': 1, 'end': 3,
                                       'set': {'origin': 'latch', 'samples': [[1, '5'], [1.5, '21']]}})
        self.assertEqual(200, done.status_code, done.content)
        rows = self._rows()
        self.assertEqual({'latch'}, {origin for *_rest, origin in rows})
        # Une valeur lue dans un champ (« 21 ») passe la porte du réglage : un NOMBRE, qui se mélange.
        self.assertEqual([(1.0, 5, 'linear'), (1.5, 21, 'linear'), (3 - S.RETURN_S, 21, 'linear'),
                          (3.0, 5, 'hold')],
                         [(t, v, shape) for t, v, shape, _origin in rows],
                         'la valeur de la card revient à la fin')
        for refused in ({'set': {'origin': 'guess', 'samples': []}},
                        {'set': {'origin': 'touch', 'samples': [[2, 'forte']]}}):
            with self.subTest(refused=refused):
                answer = self._gesture(self.me, {'track': key, 'gesture': 'write', 'start': 1,
                                                 'end': 3, **refused})
                self.assertEqual(400, answer.status_code)
        self.assertEqual(404, self._gesture(self.other, {'track': key, 'gesture': 'write', 'start': 1,
                                                         'end': 3, 'set': {'origin': 'touch'}}).status_code)
        self.assertEqual(4, len(self._rows()))
        from wama import tool_api as T
        from wama.anonymizer.models import Media
        from wama.common.services import setting_tracks
        from wama.common.tests.tests_tool_api_coverage import _account
        me = _account('tracks_record_assistant', role='recherche')
        media = Media.objects.create(user=me, file='users/1/r.mp4', blur_ratio=5)
        out = T.execute_tool('edit_item_marks', {
            'app': 'anonymizer', 'pk': media.pk, 'track': key, 'gesture': 'write',
            'start': 5, 'end': 6, 'values': {'origin': 'write', 'samples': [[5, 41]]}}, me)
        self.assertNotIn('error', out, out)
        keys = setting_tracks.track_of(media, 'blur_ratio')
        self.assertEqual((5, 41, 5, {'write'}),
                         (S.value_at(keys, 4, base=5), S.value_at(keys, 5.5), S.value_at(keys, 7),
                          {k['origin'] for k in keys}))

    # ── L'automation (2026-12-07, décisions de Fabien) : une piste, son HISTORIQUE, son MODE ──

    def _said(self, body):
        answer = self._gesture(self.me, {'track': 'setting:blur_ratio', **body})
        self.assertEqual(200, answer.status_code, answer.content)
        return answer.json()

    def test_every_gesture_can_be_undone_and_redone_even_a_reset(self):
        self._said({'gesture': 'add', 'time': 1, 'set': {'value': 11}})
        self._said({'gesture': 'add', 'time': 3, 'set': {'value': 33}})
        undone = self._said({'gesture': 'undo'})
        self.assertEqual((1, 1, 1), (undone['count'], undone['edits'], undone['redo']))
        self.assertEqual([11, 33], [v for _t, v, *_ in self._said_rows_after({'gesture': 'redo'})])
        cleared = self._said({'gesture': 'reset'})
        self.assertEqual((0, 3), (cleared['count'], cleared['edits']))
        self.assertEqual([11, 33], [v for _t, v, *_ in self._said_rows_after({'gesture': 'undo'})])
        for _ in range(2):
            self._said({'gesture': 'undo'})
        self.assertEqual([], self._rows())
        # Au bout des gestes défaits, aucun « défaire » de plus ; tout se rétablit.
        self.assertEqual(400, self._gesture(self.me, {'track': 'setting:blur_ratio', 'gesture': 'undo'}).status_code)
        for _ in range(3):
            self._said({'gesture': 'redo'})
        self.assertEqual([], self._rows(), 'the reset made again')
        self.assertEqual(400, self._gesture(self.me, {'track': 'setting:blur_ratio', 'gesture': 'redo'}).status_code)

    def _said_rows_after(self, body):
        self._said(body)
        return self._rows()

    def test_a_new_gesture_drops_what_was_undone_and_the_oldest_melt_into_the_base(self):
        from unittest import mock

        from wama.common.models import SettingTrack
        self._said({'gesture': 'add', 'time': 1, 'set': {'value': 11}})
        self._said({'gesture': 'undo'})
        self.assertEqual(1, self._said({'gesture': 'add', 'time': 2, 'set': {'value': 21}})['edits'])
        self.assertEqual(0, self._said({'gesture': 'add', 'time': 3, 'set': {'value': 31}})['redo'])
        from wama.common.services import card_history
        with mock.patch.object(card_history, 'LIMIT', 2):
            self._said({'gesture': 'add', 'time': 4, 'set': {'value': 41}})
        history = SettingTrack.objects.get(object_id=str(self.media.pk), name='blur_ratio').history
        self.assertEqual(([2.0], 2), ([k['time'] for k in history['base']],
                                      len(card_history.done(self.media, 'setting:blur_ratio'))))
        for _ in range(2):
            self._said({'gesture': 'undo'})
        self.assertEqual([(2.0, 21)], [(t, v) for t, v, *_ in self._rows()], 'the base keeps the oldest')

    def test_an_offset_is_a_gesture_of_the_history(self):
        self._said({'gesture': 'add', 'time': 1, 'set': {'value': 11}})
        self._said({'gesture': 'offset', 'set': {'by': 4}})
        self.assertEqual([(0.0, 9), (1.0, 15)], [(t, v) for t, v, *_ in self._rows()],
                         'the whole track, the value of the card included')
        self._said({'gesture': 'undo'})
        self.assertEqual([(1.0, 11)], [(t, v) for t, v, *_ in self._rows()])
        for refused in ({'set': {'by': 'beaucoup'}}, {'set': {'by': 2}, 'start': 3, 'end': 3}):
            with self.subTest(refused=refused):
                self.assertEqual(400, self._gesture(self.me, {'track': 'setting:blur_ratio',
                                                              'gesture': 'offset', **refused}).status_code)

    def test_a_copy_is_pasted_as_a_gesture_of_the_history_mapped_to_the_ranges(self):
        """COPIER / COLLER (2026-12-13) : la copie se lit par la route des marques (`clip=1` — la voir
        suffit), le collage est un geste de l'historique (défait comme les autres), au même instant
        que la copie par défaut ; d'un réglage à un autre, les valeurs sont ramenées à la plage du
        réglage cible (« proportion des plages »), et ce que sa porte ne lit pas est refusé."""
        from django.urls import reverse

        from wama.common.services import setting_tracks
        self._said({'gesture': 'add', 'time': 1, 'set': {'value': 11}})
        self._said({'gesture': 'add', 'time': 3, 'set': {'value': 33}})
        self.client.force_login(self.me)
        url = reverse('common:unified_marks', args=['anonymizer', self.media.pk])
        clip = self.client.get(url, {'track': 'setting:blur_ratio', 'clip': 1, 'start': 1, 'end': 3}).json()['clip']
        self.assertEqual((setting_tracks.CLIP_KIND, 'anonymizer', 'blur_ratio', 1.0, 2.0, [11, 33]),
                         (clip['kind'], clip['app'], clip['name'], clip['start'], clip['span'],
                          [k['value'] for k in clip['keys']]))
        self.assertIn('error', self.client.get(url, {'track': 'parts', 'clip': 1}).json())
        # Copier LIT : aucune analyse échouée relancée, comme un sondage.
        from unittest import mock

        from wama.common.utils import media_marks
        with mock.patch.object(media_marks, 'card_marks_state', wraps=media_marks.card_marks_state) as state:
            self.client.get(url, {'track': 'setting:blur_ratio', 'clip': 1})
        self.assertEqual([False], [c.kwargs.get('retry_failed') for c in state.call_args_list])
        lane = next(e for e in setting_tracks.face_entries(self.media) if e['key'] == 'setting:blur_ratio')
        self.assertEqual(setting_tracks.CLIP_KIND, lane['setting']['clip_kind'], 'the screen offers Copy and Paste')
        self._said({'gesture': 'reset'})
        pasted = self._said({'gesture': 'paste', 'set': {'clip': clip}})
        # Au même instant que la copie ; la valeur de la card (5) jusqu'au collage et après lui.
        self.assertEqual([(1.0, 5), (1.001, 11), (3.001, 33), (3.002, 5)],
                         [(round(t, 3), v) for t, v, *_ in self._rows()])
        self.assertEqual((4, 1), (pasted['edits'], self._said({'gesture': 'undo'})['redo']))
        self.assertEqual([], self._rows(), 'undone, the reset is back')
        # D'un réglage à un autre : la vitesse de lecture (1/100 à 100, logarithmique) vers le flou
        # (linéaire), chacun dans son échelle.
        speed = {**clip, 'name': setting_tracks.PLAYBACK_SPEED, 'keys': [{'time': 0, 'value': 100.0}]}
        self._said({'gesture': 'paste', 'start': 5, 'set': {'clip': speed}})
        low, high = setting_tracks._bounds(setting_tracks.param_of('anonymizer', 'blur_ratio'))
        rows = [(round(t, 3), v) for t, v, *_ in self._rows()]
        self.assertEqual([(5.0, 5), (round(5 + S.JUMP_S, 3), high)], rows[:2],
                         'the top of one range is the top of the other, laid where it was asked')
        # ×1, in the middle of the logarithmic speed, falls in the middle of the linear blur (on its
        # odd grid) — not near its bottom, as a linear mapping of 1/100–100 would put it.
        middle = {**speed, 'keys': [{'time': 0, 'value': 1.0}]}
        self._said({'gesture': 'paste', 'start': 8, 'set': {'clip': middle}})
        self.assertIn((round(8 + S.JUMP_S, 3), 49), [(round(t, 3), v) for t, v, *_ in self._rows()])
        for refused in ({'set': {'clip': 'x'}}, {'set': {'clip': {**clip, 'keys': [{'time': 0, 'value': 'blur'}]}}},
                        {'set': {'clip': {**clip, 'keys': []}}}):
            with self.subTest(refused=refused):
                self.assertEqual(400, self._gesture(self.me, {'track': 'setting:blur_ratio', 'gesture': 'paste',
                                                              **refused}).status_code)
        self.assertNotEqual(low, high)

    def test_a_track_turned_off_keeps_its_curve_but_nothing_reads_it(self):
        from wama.common.services import setting_tracks
        from wama.common.services.process_pipeline import app_pipeline
        pipeline = app_pipeline('anonymizer')
        blur = pipeline.spec('blur')
        before = pipeline.snapshot(blur, self.media)
        self._said({'gesture': 'add', 'time': 1, 'set': {'value': 11}})
        read = pipeline.snapshot(blur, self.media)
        off = self._said({'gesture': 'mode', 'set': {'mode': 'off'}})
        self.assertEqual(('off', 1), (off['mode'], off['edits']), 'the mode is not in the history')
        self.assertEqual((before, {}), (pipeline.snapshot(blur, self.media), setting_tracks.tracks_of(self.media)))
        lane = next(e for e in setting_tracks.face_entries(self.media) if e['key'] == 'setting:blur_ratio')
        self.assertEqual(('off', 1, list(S.AUTOMATION_MODES)),
                         (lane['setting']['mode'], lane['count'], [m for m, _label in lane['setting']['modes']]))
        self._said({'gesture': 'mode', 'set': {'mode': 'read'}})
        self.assertEqual(read, pipeline.snapshot(blur, self.media))
        for unknown in ('loud', S.OFFSET_MODE):     # Offset : the playback speed's alone
            with self.subTest(mode=unknown):
                self.assertEqual(400, self._gesture(self.me, {'track': 'setting:blur_ratio', 'gesture': 'mode',
                                                              'set': {'mode': unknown}}).status_code)

    def test_the_playback_speed_turned_off_reaches_the_axis_empty(self):
        from wama.common.services import setting_tracks
        name = setting_tracks.PLAYBACK_SPEED
        setting_tracks.set_track(self.media, name, [{'time': 1, 'value': 2}])
        setting_tracks.edit_track(self.media, f'setting:{name}', 'mode', set={'mode': 'off'})
        lane = next(e for e in setting_tracks.face_entries(self.media) if e['key'] == f'setting:{name}')
        self.assertEqual(([], 1), (lane['setting']['keys'], lane['count']))
        # Its modes are the playback's (2026-12-10) : Offset too, where the transport's speed
        # multiplies the curve — and the keys reach the axis again.
        self.assertEqual(list(S.PLAYBACK_MODES), [m for m, _label in lane['setting']['modes']])
        setting_tracks.edit_track(self.media, f'setting:{name}', 'mode', set={'mode': S.OFFSET_MODE})
        lane = next(e for e in setting_tracks.face_entries(self.media) if e['key'] == f'setting:{name}')
        self.assertEqual((S.OFFSET_MODE, 1), (lane['setting']['mode'], len(lane['setting']['keys'])))

    def test_a_new_automatic_curve_becomes_the_base_under_the_hand_s_gestures(self):
        """« Assez de défaire ramène à la courbe automatique » (Fabien, 2026-12-07) : une passe
        AUTOMATIQUE remplace la base, les gestes de la main sont REJOUÉS dessus."""
        from wama.common.services import setting_tracks
        setting_tracks.set_auto(self.media, 'blur_ratio', [{'time': 1, 'value': 21}, {'time': 2, 'value': 41}])
        self._said({'gesture': 'offset', 'set': {'by': 2}})
        setting_tracks.set_auto(self.media, 'blur_ratio', [{'time': 1, 'value': 31}])
        self.assertEqual([33], [v for t, v, *_ in self._rows() if t == 1.0], 'the offset stays an offset')
        self._said({'gesture': 'undo'})
        self.assertEqual([(1.0, 31, S.AUTO)], [(t, v, o) for t, v, _s, o in self._rows()])

    def test_a_copy_carries_mode_and_history_a_restored_version_starts_afresh(self):
        from wama.common.services import setting_tracks
        from wama.common.utils.queue_duplication import duplicate_instance
        self._said({'gesture': 'add', 'time': 1, 'set': {'value': 11}})
        self._said({'gesture': 'mode', 'set': {'mode': 'latch'}})
        copy = duplicate_instance(self.media)
        line = setting_tracks.lines_of(copy)['blur_ratio']
        self.assertEqual(('latch', 1), (line['mode'], line['undo']))
        setting_tracks.restore(self.media, {'blur_ratio': setting_tracks.track_of(self.media, 'blur_ratio')})
        line = setting_tracks.lines_of(self.media)['blur_ratio']
        self.assertEqual(('read', 0), (line['mode'], line['undo']))

    def test_a_restored_version_replays_its_history_on_the_base_it_kept(self):
        """Step 4 (2026-12-12, `WAMA_COLLABORATION §7.0bis`) : a version carries the history of its
        modifications and the BASE they replay on — taken back, undoing gives that base again."""
        from wama.common.services import card_history, setting_tracks
        setting_tracks.set_auto(self.media, 'blur_ratio', [{'time': 1, 'value': 21}])
        self._said({'gesture': 'offset', 'set': {'by': 2}})
        tracks, bases = setting_tracks.tracks_of(self.media), setting_tracks.bases_of(self.media)
        kept = self._rows()
        self.assertEqual([21], [k['value'] for k in bases['blur_ratio']], 'the automatic curve is the base')
        self.assertEqual(1, card_history.keep(self.media, 7))
        setting_tracks.set_auto(self.media, 'blur_ratio', [{'time': 1, 'value': 51}])
        setting_tracks.restore(self.media, tracks, bases)
        self.assertEqual(1, card_history.take(self.media, 7))
        self.assertEqual(kept, self._rows())
        self._said({'gesture': 'undo'})
        self.assertEqual([(1.0, 21, S.AUTO)], [(t, v, o) for t, v, _s, o in self._rows()])
        # Read BEFORE the present is kept : the account's limit may drop the version taken back.
        held = card_history.held(self.media, 7)
        card_history.forget(self.media, version=7)
        self.assertEqual(1, card_history.take(self.media, 7, rows=held), 'its history read beforehand')

    def test_a_version_leaves_behind_the_gestures_of_a_track_it_does_not_keep(self):
        """A version keeps the FOLLOWED tracks (`tracks_of` : not one set Off) ; the gestures of another
        would come back without a track to replay on — a curve that never existed."""
        from wama.common.services import card_history, setting_tracks
        setting_tracks.set_track(self.media, 'blur_ratio', [{'time': 1, 'value': 21}])
        self._said({'gesture': 'mode', 'set': {'mode': 'off'}})
        tracks = setting_tracks.tracks_of(self.media)
        self.assertEqual({}, tracks)
        self.assertEqual(0, card_history.keep(self.media, 7, settings=set(tracks)))
        self.assertEqual(1, card_history.keep(self.media, 8), 'without a filter, every track goes')

    def test_a_keyframe_written_by_a_function_becomes_the_hand_s_once_retouched(self):
        from wama.common.services import setting_tracks
        setting_tracks.set_track(self.media, 'blur_ratio', [
            {'time': 1, 'value': 3, 'origin': S.AUTO}, {'time': 2, 'value': 9, 'origin': S.AUTO}])
        self._gesture(self.me, {'track': 'setting:blur_ratio', 'gesture': 'label', 'mark': 1,
                                'set': {'value': 13}})
        self.assertEqual([(1.0, 3, 'hold', S.AUTO), (2.0, 13, 'hold', S.ADDED)], self._rows())

    def test_a_timed_face_of_the_card_offers_one_line_per_varying_setting(self):
        from wama.common.catalog import marks
        from wama.common.services import setting_tracks
        from wama.common.utils.media_marks import card_face_marks, card_tracks
        face = card_face_marks(self.media, 'users/1/x.mp4', axis=True)
        lane = next(t for t in face['tracks'] if t['key'] == 'setting:blur_ratio')
        said = lane['setting']
        self.assertEqual((True, sorted(setting_tracks.KEY_GESTURES), marks.IN_PLACE, 'events', 0, 5,
                          'frame', 'value', marks.INTENSITY, [said['min'], said['max']]),
                         (lane['editable'], lane['gestures'], lane['edits'], lane['kind'],
                          lane['count'], said['base'], said['honoured'], lane['color_by'],
                          lane['scale'], lane['steps']))
        self.assertEqual(list(S.SHAPES), [shape for shape, _label in said['shapes']])
        # Ce qu'elle peut défaire et rétablir, à côté de la piste d'un fichier (même clé, 2026-12-09) ;
        # son MODE dans `setting`, au bout de sa ligne.
        self.assertEqual(({'undo': 0, 'redo': 0}, S.READ), (lane['history'], said['mode']))
        self.assertNotIn('undo', said, 'one fact, one place : the counts are the track\'s `history`')
        self._said({'gesture': 'add', 'time': 1, 'set': {'value': 11}})
        self._said({'gesture': 'undo'})
        lane = next(t for t in card_face_marks(self.media, 'users/1/x.mp4', axis=True)['tracks']
                    if t['key'] == 'setting:blur_ratio')
        self.assertEqual({'undo': 0, 'redo': 1}, lane['history'])
        # Une image n'a pas d'axe de temps : aucune ligne de réglage sous elle.
        image = card_face_marks(self.media, 'users/1/x.jpg', axis=True)
        self.assertFalse([t for t in image.get('tracks', ()) if setting_tracks.owns(t['key'])])
        self.assertIn('setting:blur_ratio', [t.key for t in card_tracks(self.media)])

    def test_an_image_card_offers_no_track_anywhere(self):
        """Une image n'a pas d'axe de temps (`setting_tracks.timed`) : ni l'aperçu, ni la page
        d'édition, ni l'assistant, ni la route d'action n'y posent une piste — la règle une fois."""
        from django.urls import reverse
        from wama.anonymizer.models import Media
        from wama.common.services import setting_tracks
        from wama.common.surface_views import _setting_tracks_url
        from wama.common.utils.media_marks import card_face_marks, card_tracks
        image = Media.objects.create(user=self.me, file='users/1/p.jpg', blur_ratio=5)
        face = card_face_marks(image, 'users/1/p.jpg', axis=True)
        # La piste reste HONORÉE (`trackable`, marche 1 : sa seule image, à 0 s), elle ne s'OFFRE pas.
        self.assertEqual(({'blur_ratio': 'frame'}, {}, [], [], ''),
                         (setting_tracks.trackable(image), setting_tracks.offered_settings(image),
                          [t.key for t in card_tracks(image) if setting_tracks.owns(t.key)],
                          [t['key'] for t in face.get('tracks', ()) if setting_tracks.owns(t['key'])],
                          _setting_tracks_url('anonymizer', image)))
        self.client.force_login(self.me)
        refused = self.client.post(reverse('common:api_marks_edit', args=['anonymizer', image.pk]),
                                   data=json.dumps({'track': 'setting:blur_ratio', 'gesture': 'add',
                                                    'time': 1}), content_type='application/json')
        self.assertEqual(400, refused.status_code)
        self.assertEqual([], setting_tracks.track_of(image, 'blur_ratio'))

    def test_the_screen_shows_what_the_process_reads_an_integer_for_an_integer_field(self):
        """L'écran montre ce que la glu passe au process : un champ ENTIER reçoit l'entier le plus
        proche de la courbe — la règle `setting_tracks.whole`, lue par la glu (la garde de
        `TaskReadsTheValueAtItsInstantTest`) ET dite à l'écran (`setting.whole`)."""
        from wama.common.services import setting_tracks
        lane = next(e for e in setting_tracks.face_entries(self.media) if e['key'] == 'setting:blur_ratio')
        self.assertEqual((True, False), (lane['setting']['whole'],
                                         setting_tracks.whole(self.media, 'not_a_field')))

    def test_the_marks_route_and_the_page_route_read_the_keyframes(self):
        from django.urls import reverse
        from wama.common.services import setting_tracks
        setting_tracks.set_track(self.media, 'blur_ratio', [{'time': 1, 'value': 3, 'shape': 'linear'}])
        self.client.force_login(self.me)
        read = self.client.get(reverse('common:unified_marks', args=['anonymizer', self.media.pk]),
                               {'track': 'setting:blur_ratio'}).json()
        self.assertEqual([(1.0, 3, 'linear')],
                         [(m['mark']['time'], m['mark']['value'], m['mark']['shape']) for m in read['marks']])
        page = self.client.get(reverse('common:api_setting_tracks', args=['anonymizer', self.media.pk])).json()
        self.assertEqual((['setting:blur_ratio', 'setting:playback_speed'],
                          reverse('common:api_marks_edit', args=['anonymizer', self.media.pk]),
                          reverse('common:api_card_history', args=['anonymizer', self.media.pk])),
                         ([lane['key'] for lane in page['lanes']], page['edit_url'], page['history_url']))
        from wama.common.surface_views import _setting_tracks_url
        from wama.anonymizer.models import Media
        document = Media.objects.create(user=self.me, file='users/1/x.pdf', media_type='document')
        self.assertEqual((reverse('common:api_setting_tracks', args=['anonymizer', self.media.pk]), ''),
                         (_setting_tracks_url('anonymizer', self.media), _setting_tracks_url('anonymizer', document)))

    def test_the_assistant_places_a_keyframe_through_the_gestures_of_marks(self):
        from wama import tool_api as T
        from wama.common.tests.tests_tool_api_coverage import _account
        me = _account('tracks_marks_assistant', role='recherche')
        from wama.anonymizer.models import Media
        media = Media.objects.create(user=me, file='users/1/w.mp4', blur_ratio=5)
        listed = T.execute_tool('get_item_marks', {'app': 'anonymizer', 'pk': media.pk}, me)
        self.assertIn('setting:blur_ratio', json.dumps(listed))
        out = T.execute_tool('edit_item_marks', {'app': 'anonymizer', 'pk': media.pk,
                                                 'track': 'setting:blur_ratio', 'gesture': 'add',
                                                 'time': 1, 'values': {'value': 13}}, me)
        self.assertEqual(1, out.get('count'), out)
        from wama.common.services import setting_tracks
        self.assertEqual(13, setting_tracks.track_of(media, 'blur_ratio')[0]['value'])
        # Copier / coller (2026-12-13) : la copie se lit par le même outil, le collage est un geste.
        clip = T.execute_tool('get_item_marks', {'app': 'anonymizer', 'pk': media.pk,
                                                 'track': 'setting:blur_ratio', 'clip': True}, me)['clip']
        self.assertEqual(('blur_ratio', None), (clip['name'], clip['span']))
        out = T.execute_tool('edit_item_marks', {'app': 'anonymizer', 'pk': media.pk,
                                                 'track': 'setting:blur_ratio', 'gesture': 'paste',
                                                 'start': 4, 'values': {'clip': clip}}, me)
        self.assertNotIn('error', out, out)
        # Toute la piste, laid 4 s later : the card value (5) up to its first key, then 13.
        self.assertEqual([(4.0, 13), (4.001, 5), (5.001, 13)],
                         [(round(k['time'], 3), k['value']) for k in setting_tracks.track_of(media, 'blur_ratio')][-3:])

    def test_a_tool_named_by_a_surface_is_guarded_by_the_app_that_carries_it(self):
        # La règle de `_card_gesture` : une SURFACE (`audio_enhancer`) se garde par son app — la garde la résout
        # elle-même depuis le 2026-12-31 (elle lit aussi l'élément, qu'un partage peut ouvrir).
        from unittest import mock

        from wama import tool_api as T
        from wama.common.utils.app_modes import APP_MODES, domain_surface, surface_routes
        surfaces = [domain_surface(app, d.get('id')) for app, decl in sorted(APP_MODES.items())
                    for d in decl.get('domains', []) if d.get('route_prefix')]
        surface = next(s for s in surfaces if s and surface_routes(s)[0] != s)
        app = surface_routes(surface)[0]
        closed = {'error': 'fermée'}
        with mock.patch.object(T, '_app_closed', side_effect=lambda user, a, *_: closed if a == surface else None):
            self.assertEqual(closed, T.list_setting_tracks(self.me, surface, 1))
        with mock.patch.object(T, '_refus_app', side_effect=lambda user, a, *_: closed if a == surface else None):
            self.assertEqual(closed, T.set_setting_track(self.me, surface, 1, 'x', []))


class CardHistoryTest(TestCase):
    """L'HISTORIQUE de la card (`WAMA_COLLABORATION §7.0bis`, décisions de Fabien du 2026-12-08/09) :
    UNE liste par card, dans l'ordre du temps, quelle que soit la piste ; défaire ne retire rien
    (rétablir le refait) ; défaire et rétablir sur toute la card ou sur une piste ; un geste neuf
    n'efface que ce qui avait été défait sur SA piste ; le geste d'un autre compte se confirme. Lu
    sur deux pistes de réglage de la card d'accueil (`offered_settings`) — le même service tient les
    pistes des fichiers (`tests_tool_api_lectures`)."""

    @classmethod
    def setUpTestData(cls):
        from wama.common.tests.tests_tool_api_coverage import _account
        cls.me = _account('history_me', role='recherche')      # l'assistant ouvre l'app à ce rôle
        cls.other = get_user_model().objects.create_user('history_other', password='x')

    def setUp(self):
        from wama.anonymizer.models import Media
        from wama.common.services import setting_tracks
        self.media = Media.objects.create(user=self.me, file='users/1/h.mp4', blur_ratio=5)
        names = sorted(setting_tracks.offered_settings(self.media))
        self.assertGreaterEqual(len(names), 2, names)
        self.first, self.second = (f'setting:{name}' for name in names[:2])

    def _post(self, url, body, user=None):
        self.client.force_login(user or self.me)
        return self.client.post(url, data=json.dumps(body), content_type='application/json')

    def _gesture(self, track, body, user=None):
        from django.urls import reverse
        return self._post(reverse('common:api_marks_edit', args=['anonymizer', self.media.pk]),
                          {'track': track, **body}, user)

    def _history(self, body=None, user=None):
        from django.urls import reverse
        url = reverse('common:api_card_history', args=['anonymizer', self.media.pk])
        if body is None:
            self.client.force_login(user or self.me)
            return self.client.get(url)
        return self._post(url, body, user)

    def _count(self, track):
        from wama.common.services import setting_tracks
        return len(setting_tracks.track_of(self.media, track.split(':', 1)[1]))

    def _add(self, track, time, user=None):
        answer = self._gesture(track, {'gesture': 'add', 'time': time, 'place': 'edit'}, user)
        self.assertEqual(200, answer.status_code, answer.content)

    def test_one_list_in_time_order_undone_and_redone_on_the_whole_card(self):
        self._add(self.first, 1)
        self._add(self.second, 2)
        self._add(self.first, 3)
        listed = self._history().json()
        self.assertEqual(([self.first, self.second, self.first], 3, 0),
                         ([e['target'] for e in listed['entries']], listed['undo'], listed['redo']))
        self.assertEqual(("Page d'édition", 'history_me', 'add'),
                         (listed['entries'][0]['place_label'], listed['entries'][0]['by'],
                          listed['entries'][0]['gesture']))
        # Ctrl+Z : le dernier dans le temps, quelle que soit sa piste.
        self.assertEqual([self.first], self._history({'action': 'undo'}).json()['targets'])
        self.assertEqual([self.second], self._history({'action': 'undo'}).json()['targets'])
        self.assertEqual((1, 0), (self._count(self.first), self._count(self.second)))
        # Ctrl+Y : le dernier défait d'abord ; puis Ctrl+Z défait ce qu'on vient de rétablir.
        self.assertEqual([self.second], self._history({'action': 'redo'}).json()['targets'])
        self.assertEqual([self.second], self._history({'action': 'undo'}).json()['targets'])
        undone = self._history().json()
        self.assertEqual((3, 1, 2), (undone['total'], undone['undo'], undone['redo']),
                         'an undone gesture stays in the list')
        self.assertEqual(['undone', 'undone', 'done'], [e['state'] for e in undone['entries']])
        self.assertEqual(2, self._history({'action': 'redo', 'every': True}).json()['count'])
        self.assertEqual((2, 1), (self._count(self.first), self._count(self.second)))

    def test_a_click_on_a_line_brings_the_card_right_after_that_gesture(self):
        """2026-12-21, Fabien : « le fonctionnement habituel des historiques de logiciels
        audiovisuels, rien de plus » — the card goes back to the state right AFTER the gesture clicked
        (`card_history.go_to`) : the later gestures are undone, the undone ones up to it redone."""
        from wama import tool_api as T
        self._add(self.first, 1)
        self._add(self.second, 2)
        self._add(self.first, 3)
        a, b, c = reversed([e['seq'] for e in self._history().json()['entries']])
        went = self._history({'action': 'to', 'seq': a}).json()
        self.assertEqual(('to', 2, 0), (went['action'], went['undone'], went['redone']), went)
        self.assertEqual((1, 0), (self._count(self.first), self._count(self.second)))
        went = self._history({'action': 'to', 'seq': c}).json()
        self.assertEqual((0, 2), (went['undone'], went['redone']), went)
        self.assertEqual((2, 1), (self._count(self.first), self._count(self.second)))
        said = self._history({'action': 'to', 'seq': c})
        self.assertEqual(400, said.status_code)
        self.assertIn('déjà', said.json()['error'])
        # Both ways at once : the middle one undone alone (on its track), then clicked — it comes
        # back, the later one goes.
        self._history({'action': 'undo', 'target': self.second})
        went = self._history({'action': 'to', 'seq': b}).json()
        self.assertEqual((1, 1), (went['undone'], went['redone']), went)
        self.assertEqual((1, 1), (self._count(self.first), self._count(self.second)))
        self.assertEqual(['undone', 'done', 'done'], [e['state'] for e in self._history().json()['entries']])
        # The assistant walks the same list (`undo_item_gestures(to_gesture=)`).
        out = T.execute_tool('undo_item_gestures', {'app': 'anonymizer', 'pk': self.media.pk,
                                                    'to_gesture': a}, self.me)
        self.assertEqual(('to', 1), (out.get('action'), out.get('undone')), out)
        self.assertEqual((1, 0), (self._count(self.first), self._count(self.second)))
        self.assertEqual(400, self._history({'action': 'to', 'seq': 99999}).status_code)
        # Both ways, the second step refused once the first is done (review of 2026-12-21) : the two
        # steps are no single transaction (undoing may rewrite a text file), so the answer SAYS where
        # the card stands instead of a refusal that would hide it.
        from unittest import mock

        from wama.common.services import card_history
        from wama.common.utils.media_marks import EditRefused
        self._history({'action': 'redo', 'target': self.first})          # a done, b undone, c done
        real = card_history.step

        def refused_redo(*args, **kwargs):
            if kwargs.get('redo'):
                raise EditRefused('refused for the test')
            return real(*args, **kwargs)

        with mock.patch.object(card_history, 'step', side_effect=refused_redo):
            half = self._history({'action': 'to', 'seq': b})
        self.assertEqual(200, half.status_code, half.content)
        self.assertEqual((1, 0), (half.json()['undone'], half.json()['redone']))
        self.assertIn('refused for the test', half.json()['warning'])
        self.assertEqual((1, 0), (self._count(self.first), self._count(self.second)))

    def test_a_track_is_undone_alone_and_a_new_gesture_drops_only_its_own_undone(self):
        self._add(self.first, 1)
        self._add(self.second, 2)
        self._add(self.first, 3)
        self._add(self.first, 4)
        # Sur UNE piste : son dernier geste, les autres pistes ne bougent pas ; par 2.
        self.assertEqual(2, self._history({'action': 'undo', 'target': self.first, 'count': 2})
                         .json()['count'])
        self.assertEqual((1, 1), (self._count(self.first), self._count(self.second)))
        self._history({'action': 'undo', 'target': self.second})
        # Un geste neuf sur la première piste efface SES défaits, pas ceux de la seconde.
        self._add(self.first, 5)
        steps = self._history().json()['targets']
        self.assertEqual(({'undo': 2, 'redo': 0}, {'undo': 0, 'redo': 1}),
                         (steps[self.first], steps[self.second]))
        self.assertEqual([self.second], self._history({'action': 'redo'}).json()['targets'])
        said = self._history({'action': 'redo', 'target': self.first})
        self.assertEqual(400, said.status_code)
        self.assertIn('rétablir', said.json()['error'])

    def test_the_gesture_of_another_account_is_undone_once_confirmed(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import entry_of
        entry = entry_of(self.media)
        ObjectGrant.objects.create(object_type=entry._meta.label, object_id=entry.pk,
                                   beneficiary=self.other, level='collaborate', state='granted')
        self._add(self.first, 1, user=self.other)
        asked = self._history({'action': 'undo'})
        self.assertEqual((409, ['history_other']), (asked.status_code, asked.json()['authors']))
        self.assertEqual(1, self._count(self.first), 'nothing undone before the confirmation')
        self.assertEqual(409, self._gesture(self.first, {'gesture': 'undo'}).status_code)
        self.assertEqual(200, self._history({'action': 'undo', 'confirm': True}).status_code)
        self.assertEqual(0, self._count(self.first))
        # Son propre geste se défait sans question ; un inconnu ne touche à rien.
        self.assertEqual(200, self._history({'action': 'redo'}, user=self.other).status_code)
        # A click on a line that would undo MY gesture asks the other account first (2026-12-21).
        self._add(self.second, 2)
        theirs = self._history().json()['entries'][-1]['seq']
        asked = self._history({'action': 'to', 'seq': theirs}, user=self.other)
        self.assertEqual((409, ['history_me']), (asked.status_code, asked.json()['authors']))
        self.assertEqual(1, self._count(self.second), 'nothing undone before the confirmation')
        self.assertEqual(200, self._history({'action': 'to', 'seq': theirs, 'confirm': True},
                                            user=self.other).status_code)
        self.assertEqual(0, self._count(self.second))
        stranger = get_user_model().objects.create_user('history_stranger', password='x')
        self.assertEqual(404, self._history({'action': 'undo'}, user=stranger).status_code)
        self.assertEqual(400, self._history({'action': 'erase'}).status_code)

    def _set(self, user=None, **values):
        from django.urls import reverse
        self.client.force_login(user or self.me)
        answer = self.client.post(reverse('anonymizer:update_settings', args=[self.media.pk]), values)
        self.assertEqual(200, answer.status_code, answer.content[:300])

    def _blur(self):
        self.media.refresh_from_db()
        return self.media.blur_ratio

    def test_a_setting_is_said_from_what_to_what_among_the_other_gestures(self):
        """2026-12-27 : ONE list for the card. A setting takes its place in it: said, undone, done again."""
        self._add(self.first, 1)
        self._set(blur_ratio=31)
        entry = self._history().json()['entries'][0]
        self.assertEqual(('settings', 'set', 'Réglages', 'history_me'),
                         (entry['target'], entry['gesture'], entry['place_label'], entry['by']))
        self.assertIn('5 → 31', entry['said'])
        went = self._history({'action': 'undo'}).json()
        self.assertEqual(5, went['settings_changed']['blur_ratio'], 'what the form of the edit page takes back')
        self.assertEqual((5, 1), (self._blur(), self._count(self.first)))
        self._history({'action': 'redo'})
        self.assertEqual(31, self._blur())
        self.assertEqual(2, self._history().json()['total'], 'a step is not one gesture more')

    def test_a_slider_dragged_is_one_gesture_and_brought_back_none(self):
        for value in (11, 21, 31):
            self._set(blur_ratio=value)
        (entry,) = self._history().json()['entries']
        self.assertIn('5 → 31', entry['said'])
        self._set(blur_ratio=5)
        from wama.common.models import CardGesture
        self.assertEqual([], [r.gesture for r in CardGesture.objects.all()], 'back where it started')
        # Another setting, or another moment : another gesture.
        from datetime import timedelta
        self._set(blur_ratio=11)
        CardGesture.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        self._set(blur_ratio=21)
        self.assertEqual(2, self._history().json()['total'])

    def test_a_launch_between_two_changes_keeps_them_apart(self):
        """The result took the value of that moment : joined, it would be nowhere in the history."""
        from wama.common.services import process_runs
        self._set(blur_ratio=31)
        process_runs.start(self.media, 'blur')
        process_runs.succeed(self.media, 'blur')
        self._set(blur_ratio=51)
        self.assertEqual(['31 → 51', '5 → 31'],
                         [e['said'].split(' : ')[-1] for e in self._history().json()['entries']])
        self._history({'action': 'undo'})
        self.assertEqual(31, self._blur())

    def test_a_change_joined_to_the_last_one_leaves_nothing_to_do_again(self):
        self._add(self.first, 1)
        self._set(blur_ratio=11)
        from datetime import timedelta
        from wama.common.models import CardGesture
        CardGesture.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        self._set(blur_ratio=21)
        for action in ('undo', 'undo', 'redo'):              # 11 is back, 11 → 21 waits to be done again
            self._history({'action': action})
        CardGesture.objects.filter(state='done', target='settings').update(created_at=timezone.now())
        self.assertEqual((11, 1), (self._blur(), self._history().json()['redo']))
        self._set(blur_ratio=15)                             # joined to 5 → 11
        self.assertEqual(0, self._history().json()['redo'])
        self.assertEqual(15, self._blur())

    def test_a_step_undone_on_a_track_makes_its_process_up_to_date_again(self):
        with mock.patch('wama.common.services.process_pipeline.settle_card') as settled:
            self._add(self.first, 1)
            settled.reset_mock()
            self._history({'action': 'undo'})
        self.assertEqual([self.media.pk], [call.args[0].pk for call in settled.call_args_list])

    def test_a_setting_rewritten_outside_the_history_is_never_undone_over(self):
        from wama.anonymizer.models import Media
        self._set(blur_ratio=31)
        Media.objects.filter(pk=self.media.pk).update(blur_ratio=77)              # a task, a version taken back
        self._history({'action': 'undo'})
        self.assertEqual(77, self._blur())
        self.assertEqual(['frozen'], [e['state'] for e in self._history().json()['entries']])

    def test_a_copy_keeps_who_changed_what_and_when(self):
        from datetime import timedelta
        from wama.common.models import CardGesture
        from wama.common.utils.queue_duplication import duplicate_instance
        self._set(blur_ratio=31)
        then = timezone.now() - timedelta(days=3)
        CardGesture.objects.update(created_at=then)
        copy = duplicate_instance(self.media)
        (row,) = CardGesture.objects.filter(app='anonymizer', object_id=str(copy.pk))
        self.assertEqual((then, self.me.pk, [5, 31]), (row.created_at, row.user_id, row.gesture['values']['blur_ratio']))

    def test_the_assistant_reads_and_walks_the_same_history(self):
        from wama import tool_api as T
        self._add(self.first, 1)
        self._add(self.second, 2)
        read = T.execute_tool('get_item_history', {'app': 'anonymizer', 'pk': self.media.pk}, self.me)
        self.assertEqual(2, read.get('total'), read)
        out = T.execute_tool('undo_item_gestures', {'app': 'anonymizer', 'pk': self.media.pk,
                                                    'every': True}, self.me)
        self.assertEqual(2, out.get('count'), out)
        out = T.execute_tool('undo_item_gestures', {'app': 'anonymizer', 'pk': self.media.pk,
                                                    'redo': True, 'track': self.first}, self.me)
        self.assertEqual(([self.first], 1, 0),
                         (out.get('targets'), self._count(self.first), self._count(self.second)), out)
        made = T.execute_tool('edit_item_marks', {'app': 'anonymizer', 'pk': self.media.pk,
                                                  'track': self.second, 'gesture': 'add', 'time': 4},
                              self.me)
        self.assertNotIn('error', made, made)
        self.assertEqual('assistant', T.execute_tool('get_item_history', {
            'app': 'anonymizer', 'pk': self.media.pk}, self.me)['entries'][0]['place'])

    def test_a_copy_carries_the_history_and_the_card_takes_it_away(self):
        from wama.common.models import CardGesture
        from wama.common.services import card_history
        from wama.common.utils.queue_duplication import duplicate_instance, release_card_files
        self._add(self.first, 1)
        self._history({'action': 'undo'})
        copy = duplicate_instance(self.media)
        self.assertEqual({self.first: {'undo': 0, 'redo': 1}}, card_history.counts(copy))
        card_history.step(copy, redo=True, user=self.me)
        self.assertEqual((1, 0), (self._count_of(copy), self._count(self.first)),
                         'the copy redoes on its own track')
        release_card_files(copy)
        self.assertFalse(CardGesture.objects.filter(object_id=str(copy.pk), app='anonymizer').exists())

    def _count_of(self, item):
        from wama.common.services import setting_tracks
        return len(setting_tracks.track_of(item, self.first.split(':', 1)[1]))

    def test_the_migration_moves_the_track_histories_and_gives_them_back(self):
        from django.contrib.auth.models import User

        from wama.common.models import CardGesture, SettingTrack
        from wama.common.services import card_history
        name = self.first.split(':', 1)[1]
        SettingTrack.objects.create(app='anonymizer', object_type='Media', object_id=str(self.media.pk),
                                    name=name, keys=[{'time': 2, 'value': 9}],
                                    history={'base': [], 'done': [{'gesture': 'replace', 'keys': [],
                                                                   'by': 'history_me'},
                                                                  {'gesture': 'replace', 'keys': []}],
                                             'undone': [{'gesture': 'reset', 'n': 1},
                                                        {'gesture': 'reset', 'n': 2}]})
        self.assertEqual(4, card_history.adopt_existing(CardGesture, SettingTrack, User))
        row = SettingTrack.objects.get(object_id=str(self.media.pk), name=name)
        self.assertEqual({'base': []}, row.history)
        rows = CardGesture.objects.filter(object_id=str(self.media.pk)).order_by('seq')
        self.assertEqual((['done', 'done', 'undone', 'undone'], self.me.pk),
                         ([r.state for r in rows], rows[0].user_id))
        # Le DERNIER de la liste des défaits était le premier à rétablir : il a le plus grand rang.
        self.assertEqual(2, rows.filter(state='undone').order_by('-acted')[0].gesture['n'])
        card_history.give_back(CardGesture, SettingTrack)
        back = SettingTrack.objects.get(object_id=str(self.media.pk), name=name).history
        self.assertEqual((2, [1, 2]), (len(back['done']), [g['n'] for g in back['undone']]))
