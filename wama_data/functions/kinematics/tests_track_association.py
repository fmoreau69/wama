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
