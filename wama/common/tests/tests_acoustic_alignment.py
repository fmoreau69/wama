"""Stage B of forced alignment, LOADED (`common/services/acoustic_alignment.py`, 2026-11-03).

The catalogue aligner re-listens to the words whose time is not sure — the words a document
anchoring could only estimate (transcriber), and the words Whisper dated ACROSS a pause of the voice
(avatar 3D, card #1532: « faisant » dated 3.78-4.78 s, said from 4.5 s on).
"""
from types import SimpleNamespace
from unittest import mock

import numpy as np
from django.test import SimpleTestCase, TestCase

SR = 16000


def _voice(pattern):
    """A wave of 100 ms frames: '#' a loud tone, '.' near silence."""
    t = np.arange(SR // 10) / SR
    loud = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    quiet = np.full(SR // 10, 1e-4, dtype=np.float32)
    return np.concatenate([loud if c == '#' else quiet for c in pattern])


def _turns(*words):
    return [{'text': ' '.join(w[0] for w in words),
             'words': [dict({'word': ' ' + w, 'start': s, 'end': e}, **({'timing': k} if k else {}))
                       for w, s, e, k in words]}]


class DoubtWordsOverSilenceTest(SimpleTestCase):

    def _doubt(self, pattern, turns):
        from wama.common.services import acoustic_alignment
        with mock.patch('wama.common.utils.audio_decode.decode_audio_at',
                        return_value=(_voice(pattern), SR)):
            return acoustic_alignment.doubt_words_over_silence(turns, 'voice.wav')

    def test_a_word_dated_across_a_pause_of_the_voice_becomes_estimated(self):
        #          0    .    1    .    2
        pattern = '####......####.####'
        turns = _turns(('sécurité', 0.0, 0.4, 'exact'), ('faisant', 0.4, 1.4, 'exact'),
                       ('face', 1.4, 1.9, 'exact'))
        self.assertEqual(1, self._doubt(pattern, turns))
        self.assertEqual(['exact', 'estimated', 'exact'], [w['timing'] for w in turns[0]['words']])

    def test_a_short_dip_inside_a_word_is_not_a_pause(self):
        """One quiet frame (a consonant closure) stays a sure word."""
        turns = _turns(('apprendre', 0.0, 0.9, None))
        self.assertEqual(0, self._doubt('####.####', turns))
        self.assertNotIn('timing', turns[0]['words'][0], 'a sure word is left untouched')

    def test_a_word_already_unsure_or_aligned_is_left_to_its_stage(self):
        turns = _turns(('voici', 0.0, 1.0, 'aligned'), ('une', 1.0, 2.0, 'interpolated'))
        self.assertEqual(0, self._doubt('##......##.......##', turns))
        self.assertEqual(['aligned', 'interpolated'], [w['timing'] for w in turns[0]['words']])

    def test_a_silent_audio_doubts_nothing(self):
        turns = _turns(('bonjour', 0.0, 1.0, 'exact'))
        self.assertEqual(0, self._doubt('..........', turns))


class RefineWithCatalogueAlignerTest(TestCase):

    def _aligner_in_catalogue(self):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(
            model_key='transcriber:wav2vec2-fr-aligner', name='aligneur', source='transcriber',
            platform_ref='huggingface:org/aligneur',
            capabilities={'task': 'alignment', 'languages': ['fr']},
            composition={'runtime': {'engine': 'transformers'}})

    def _refine(self, turns, language='fr', ctx=None, heard=None, call=None):
        from wama.common.backends.forced_alignment_base import AlignedWord
        from wama.common.services import acoustic_alignment
        heard = heard or {}
        call = call or (lambda: acoustic_alignment.refine(turns, 'voice.wav', language, ctx=ctx))
        events = []

        class FakeAligner:
            sample_rate, max_audio_seconds = SR, 60.0

            def load(self, repo):
                events.append(('load', repo))
                return True

            def unload(self):
                events.append(('unload',))

            def align(self, start, words):
                return [AlignedWord(heard[w][0] - start, heard[w][1] - start, 0.8)
                        if w in heard else None for w in words]

        with mock.patch('wama.common.backends.manager.backend_for_model', return_value=FakeAligner), \
                mock.patch('wama.common.utils.audio_decode.decode_window',
                           side_effect=lambda path, sr, start, duration: (start, sr)), \
                mock.patch('wama.model_manager.services.select_model',
                           side_effect=lambda **kw: __import__('wama.model_manager.models', fromlist=['x'])
                           .AIModel.objects.filter(model_key__in=kw['candidates']).first()):
            return call(), events

    def test_without_an_aligner_for_the_language_nothing_is_loaded(self):
        self._aligner_in_catalogue()
        outcome, events = self._refine(_turns(('hello', 0.0, 1.0, 'estimated')), language='en')
        self.assertIsNone(outcome)
        self.assertEqual([], events)

    def test_the_doubted_word_takes_the_time_the_aligner_hears_and_its_neighbours_keep_theirs(self):
        self._aligner_in_catalogue()
        installed = []
        ctx = SimpleNamespace(ensure_model=installed.append)
        turns = _turns(('sécurité', 3.08, 3.5, 'exact'), ('faisant', 3.78, 4.78, 'estimated'),
                       ('face', 4.78, 5.02, 'exact'))
        outcome, events = self._refine(turns, ctx=ctx, heard={
            'sécurité': (3.0, 3.4), 'faisant': (4.6, 4.88), 'face': (4.9, 5.1)})
        turns, report, model = outcome
        self.assertEqual(['transcriber:wav2vec2-fr-aligner'], installed,
                         'the route installs a missing aligner before it is loaded')
        self.assertEqual(('load', 'org/aligneur'), events[0])
        self.assertEqual(('unload',), events[-1])
        self.assertEqual(1, report['aligned'])
        self.assertEqual([(3.08, 3.5, 'exact'), (4.6, 4.88, 'aligned'), (4.78, 5.02, 'exact')],
                         [(w['start'], w['end'], w['timing']) for w in turns[0]['words']])
        self.assertEqual('transcriber:wav2vec2-fr-aligner', model.model_key)

    def test_timed_words_of_a_segment_without_words_are_spread_then_aligned(self):
        """`timed_words` (2026-11-08, the composer's lyrics — 3rd consumer of the composition) : a
        segment dated as a whole (Qwen3-ASR : 30 s slices, no word times) has its words spread in
        its interval, then the catalogue aligner re-listens to them ; a dated word is kept."""
        from wama.common.services import acoustic_alignment
        self._aligner_in_catalogue()
        segments = [SimpleNamespace(start=0.0, end=4.0, text='la mer revient', words=[]),
                    {'start_time': 4.0, 'end_time': 5.0, 'text': 'encore',
                     'words': [{'word': ' encore', 'start': 4.2, 'end': 4.7}]}]
        heard = {'la': (0.5, 0.7), 'mer': (0.8, 1.4), 'revient': (2.0, 2.6)}
        got, _events = self._refine(None, heard=heard, call=lambda: acoustic_alignment.timed_words(
            segments, 'song.wav', 'fr', ctx=None))
        self.assertEqual(['la', 'mer', 'revient', 'encore'], [w['word'] for w in got['words']])
        self.assertEqual([(0.5, 0.7), (0.8, 1.4), (2.0, 2.6), (4.2, 4.7)],
                         [(w['start'], w['end']) for w in got['words']])
        self.assertEqual(['aligned', 'aligned', 'aligned', 'exact'], [w['timing'] for w in got['words']])
        self.assertEqual('transcriber:wav2vec2-fr-aligner', got['aligner'])
        self.assertTrue(got['said'].startswith('Alignement acoustique (aligneur) : 3 mot(s) recalé(s)'),
                        'the sentence of every caller of the stage B (`alignment_said`)')

    def test_the_aligner_is_the_one_of_the_text_not_of_what_the_ear_called_it(self):
        """2026-12-04, measured : a French song, its text heard in French, every slice of it called
        « en » by the listening model — the French aligner, installed, was never asked."""
        from wama.common.services import acoustic_alignment
        self._aligner_in_catalogue()
        text = 'Les champs ont pris la couleur du sable et les sources reviennent à moitié'
        got, _events = self._refine(None, heard={'sable': (3.0, 3.4)}, call=lambda: acoustic_alignment.timed_words(
            [SimpleNamespace(start=0.0, end=6.0, text=text, words=[])], 'song.wav', 'en'))
        self.assertEqual(('fr', 'transcriber:wav2vec2-fr-aligner'), (got['language'], got['aligner']))
        # Too short to judge : the ear's word stays.
        self.assertEqual('en', acoustic_alignment.language_to_align([{'text': 'la mer'}], 'en'))

    def test_without_an_aligner_the_estimate_stays_and_says_why(self):
        from wama.common.services import acoustic_alignment
        segments = [SimpleNamespace(start=0.0, end=3.0, text='la mer revient', words=None)]
        got = acoustic_alignment.timed_words(segments, 'song.wav', 'xx')
        self.assertEqual('', got['aligner'])
        self.assertIn('aucun aligneur', got['reason'])
        self.assertIn('les heures restent estimées', got['said'])
        self.assertEqual(['interpolated'] * 3, [w['timing'] for w in got['words']])
        self.assertTrue(all(0.0 <= w['start'] <= w['end'] <= 3.0 for w in got['words']))

    def _listened_again(self, heard, segments=None, language='xx'):
        """`timed_words` inside a task, the second listening giving `heard` (`[(word, start)]`)."""
        from wama.common.services import acoustic_alignment
        asked, unloaded = [], []

        def transcribe(path, **kwargs):
            asked.append(kwargs)
            if isinstance(heard, Exception):
                raise heard
            return SimpleNamespace(segments=[SimpleNamespace(
                words=[{'word': ' ' + w, 'start': at, 'end': at + .5} for w, at in heard])])
        ctx = SimpleNamespace(ensure_model=lambda key: key)
        with mock.patch('wama.common.utils.whisper_utils.transcribe_audio', transcribe), \
                mock.patch('wama.model_manager.services.memory_manager.MemoryManager.unload_model',
                           side_effect=unloaded.append):
            got = acoustic_alignment.timed_words(
                segments or [SimpleNamespace(start=0.0, end=30.0, text='la mer revient', words=None)],
                'song.wav', language, audio_end=30.0, ctx=ctx)
        return got, asked, unloaded

    def test_in_a_language_without_an_aligner_the_words_take_the_times_of_a_second_listening(self):
        """2026-12-04, measured on an English song : 74 % of the words within 0.5 s of an independent
        listening, 21 % when spread over a slice of 30 s. The TEXT stays the one of the first ear."""
        got, asked, unloaded = self._listened_again([('la', 7.0), ('mère', 8.0), ('revient', 9.0)])
        self.assertEqual([('la', 7.0, 'exact'), ('mer', 8.0, 'estimated'), ('revient', 9.0, 'exact')],
                         [(w['word'], w['start'], w['timing']) for w in got['words']])
        self.assertEqual((1, unloaded[0], ''), (len(unloaded), got['aligner'], got['reason']))
        self.assertIn('seconde écoute', got['said'])
        self.assertFalse(asked[0]['vad_filter'], 'a speech filter drops what is SUNG')
        self.assertIsNone(asked[0]['language'], "a text too short to judge : never the first ear's word")
        sung = SimpleNamespace(start=0.0, end=30.0, words=None,
                               text='the rain keeps pouring down on the city and nobody is going home tonight')
        self.assertEqual('en', self._listened_again([('the', 1.0)], [sung], language='zh')[1][0]['language'])

    def test_a_listening_that_did_not_recognise_the_text_is_not_believed(self):
        for heard, why in (([('thank', 1.0), ('you', 2.0)], "n'a pas reconnu"), ([], "n'a pas reconnu"),
                           (RuntimeError('full'), 'en échec : full')):
            with self.subTest(why=why):
                got, _asked, unloaded = self._listened_again(heard)
                self.assertEqual(['interpolated'] * 3, [w['timing'] for w in got['words']])
                self.assertIn(why, got['reason'])
                self.assertEqual(('', 1), (got['aligner'], len(unloaded)))

    def test_a_second_listening_that_cannot_be_installed_keeps_the_estimate_one_on_its_way_waits(self):
        from wama.common.services import acoustic_alignment
        from wama.common.utils.task_skeleton import ServiceNotReady, _HandOver, _StepRefused
        turns = [SimpleNamespace(start=0.0, end=3.0, text='la mer revient', words=None)]

        def heard(error):
            ctx = SimpleNamespace(ensure_model=mock.Mock(side_effect=error))
            return acoustic_alignment.timed_words(turns, 'song.wav', 'xx', ctx=ctx)
        got = heard(RuntimeError('no room'))
        self.assertEqual((3, ''), (len(got['words']), got['aligner']))
        self.assertIn('no room', got['reason'])
        # Its room on the card too (2026-12-30) : it was read as a failed listening, the words estimated.
        for wait in (ServiceNotReady('installing'), _HandOver('later'), _StepRefused()):
            with self.assertRaises(type(wait)):
                heard(wait)
            with mock.patch.object(acoustic_alignment, 'refine', side_effect=wait), \
                    self.assertRaises(type(wait)):
                heard(None)

    def test_words_already_dated_are_not_listened_to_again(self):
        dated = [{'start': 0.0, 'end': 1.0, 'text': 'la', 'words': [{'word': 'la', 'start': .2, 'end': .5}]}]
        self.assertEqual([], self._listened_again([], segments=dated)[1])
