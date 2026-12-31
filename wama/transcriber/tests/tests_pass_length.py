"""The pass length of a speech engine, as the transcriber declares it to the common measure
(`pass_length.py`): what is deduced, which cards a change concerns, how the bench cuts its recordings."""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from wama.transcriber import pass_length


class WhatIsDeducedIsNotMeasuredTest(SimpleTestCase):

    def declared(self, **engine):
        cls = type('Engine', (), engine)
        with mock.patch('wama.common.backends.manager.backend_for_model', return_value=cls):
            return pass_length.declared(SimpleNamespace(model_key='test:small'))

    def test_only_an_engine_wama_cuts_for_is_measured(self):
        self.assertEqual((30.0, 0.25), self.declared(max_audio_seconds=30, passage_silence_seconds=0.25))
        self.assertIsNone(self.declared(max_audio_seconds=None), 'it makes its own windows')
        self.assertIsNone(self.declared(max_audio_seconds=3600, supports_diarization=True))
        self.assertIsNone(self.declared(max_audio_seconds=1500, ENGINE='albert'), 'a remote provider')
        self.assertIsNone(self.declared())

    def test_an_engine_of_several_models_is_read_for_the_one_asked(self):
        """Parakeet, LinTO and Canary share a class that declares 30 s: each has its own length."""
        models = {'small': {'max_audio_seconds': 10, 'passage_silence_seconds': 0.25}, 'large': {}}
        self.assertEqual((10.0, 0.25), self.declared(max_audio_seconds=30, SUPPORTED_MODELS=models))


class WhichCardsAreConcernedTest(SimpleTestCase):

    def test_a_card_cut_otherwise_is_heard_again_and_no_other(self):
        def card(seconds, *languages):
            return SimpleNamespace(duration_seconds=seconds, segments_json=[{'language': c} for c in languages])
        longer = ((30, 0), (60, 0))
        self.assertTrue(pass_length.touches(card(45, 'fr'), *longer))
        self.assertFalse(pass_length.touches(card(20, 'fr'), *longer), 'heard in one pass either way')
        self.assertFalse(pass_length.touches(card(600, 'fr', 'en'), *longer), 'cut by sentence')
        self.assertTrue(pass_length.touches(card(20, 'fr'), (30, 0), (30, 0.25)))


class TheBenchTest(SimpleTestCase):

    def test_an_extract_never_cuts_somebody_off(self):
        said = [{'start_time': 2.0, 'end_time': 90.0}, {'start_time': 88.0, 'end_time': 200.0},
                {'start_time': 200.5, 'end_time': 290.0}, {'start_time': 289.0, 'end_time': 340.0}]
        self.assertEqual((2.0, 200.0), pass_length.longest_span(said, 300))
        with self.assertRaises(ValueError):
            pass_length.longest_span([{'start_time': 0.0, 'end_time': 400.0}], 300)

    def test_the_reference_is_read_again_from_the_corpus_not_copied(self):
        said = [{'start_time': 5.0, 'end_time': 6.0, 'text': 'deux'}, {'start_time': 1.0, 'end_time': 2.0, 'text': 'un'},
                {'start_time': 11.0, 'end_time': 12.0, 'text': 'dehors'}]
        with mock.patch('wama.transcriber.utils.transcript_documents.read_transcript_document',
                        return_value=SimpleNamespace(segments=said)):
            self.assertEqual('un deux', pass_length.reference_text({'reference': 'r', 'start': 0, 'end': 10}))
