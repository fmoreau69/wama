"""The association pieces of the cam_analyzer's global tracker, MOVED to the Data world on
2026-11-26 (`ROADMAP §17quater` 2c) : the cam_analyzer imports them from here (its own tests keep
guarding their behaviour through its names) ; what is new is that the Data world knows no Lab
vocabulary — the families of classes come from the caller."""
from django.test import SimpleTestCase


class TrackAssociationTest(SimpleTestCase):

    def test_the_family_vocabulary_is_the_callers(self):
        from wama_data.functions.kinematics.track_association import dominant_family
        faces_and_plates = {'face': 'face', 'human face': 'face', 'license_plate': 'plate'}
        self.assertEqual('face', dominant_family({'face': 2.0, 'human face': 1.0, 'license_plate': 0.2},
                                                 families=faces_and_plates))
        self.assertIsNone(dominant_family({'car': 9.0}, families=faces_and_plates),
                          'a class outside the given vocabulary votes for nothing')
        with self.assertRaises(TypeError):
            dominant_family({'car': 9.0})            # no vocabulary of its own


class PieceContinuationsTest(SimpleTestCase):
    """What may continue what, inside one camera."""

    def _found(self, gap, shift=0.0, size=40.0, families=('v', 'v'), step=2.0):
        from wama_data.functions.kinematics.track_association import piece_continuations
        box = lambda x, s: (x, 100.0, x + s, 100.0 + s)
        first = [(f, box(step * f, 40.0)) for f in range(10)]
        second = [(9 + gap + k, box(step * (9 + gap + k) + shift, size)) for k in range(4)]
        return [(start, stop, adjacent) for _gap, start, stop, adjacent in
                piece_continuations([first, second], families, 12.0)]

    def test_a_box_that_overlaps_at_once_is_adjacent(self):
        self.assertEqual(self._found(1), [(1, 0, True)])
        self.assertEqual(self._found(3), [(1, 0, False)], 'three frames later it is only possible')

    def test_the_piece_is_expected_where_it_was_going(self):
        self.assertEqual(self._found(30, step=10.0), [(1, 0, False)])
        self.assertEqual(self._found(30, step=10.0, shift=-300.0), [], 'where it was last seen')

    def test_neither_too_late_nor_another_size_nor_another_family(self):
        self.assertEqual((len(self._found(36)), self._found(37)), (1, []))
        self.assertEqual(self._found(20, size=80.0), [])
        self.assertEqual(self._found(1, families=('v', 'p')), [])

    def test_an_adjacent_piece_is_always_served_before_a_distant_one(self):
        from wama_data.functions.kinematics.track_association import piece_continuations
        near = [(9, (0.0, 0.0, 40.0, 40.0))]
        far = [(5, (20.0, 0.0, 60.0, 40.0))]
        new = [(10, (20.0, 0.0, 60.0, 40.0))]
        found = sorted(piece_continuations([near, far, new], 'vvv', 12.0))
        self.assertEqual([stop for _gap, start, stop, _adjacent in found if start == 2], [0, 1])
