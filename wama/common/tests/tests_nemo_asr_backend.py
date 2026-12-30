"""
`NemoASRBackend` (Canary 1B v2 / Parakeet TDT 0.6B v3, 2026-09-28) — what can be held WITHOUT the
NeMo runtime: the declarations the installer and the catalogue read, the model a request loads,
and the conversion of NeMo stamps to the common segment shape (words like Whisper's).
The runtime itself is attested by a real run (see `TRANSCRIBER_CORRECTION §5`).
"""
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from wama.common.backends.nemo_asr_backend import NemoASRBackend


class WordsToSegmentsTest(SimpleTestCase):
    """`segments_from_words` (contract module, 2026-10-01): moved out of NeMo when Kyutai needed it.
    Kyutai emits its words with a VARIABLE delay, so a gap between two words is not a silence —
    its own punctuation cuts, the pause becomes a wide safety net."""

    WORDS = [{'word': w, 'start': s, 'end': s + 0.08} for w, s in (
        ('On', 0.0), ('est', 0.4), ('une', 0.8), ('association', 2.3), ('?', 2.5),
        ('Donc', 2.7), ('il', 2.9), ('faut.', 3.1))]

    def test_the_punctuation_cuts_when_asked_and_a_late_word_stays_in_its_sentence(self):
        from wama.common.backends.speech_to_text_base import segments_from_words
        segs = segments_from_words(self.WORDS, pause_seconds=2.0, sentence_ends='.?!')
        self.assertEqual(['On est une association ?', 'Donc il faut.'], [s.text for s in segs])
        self.assertEqual((0.0, 2.58), (segs[0].start_time, segs[0].end_time))

    def test_scripts_without_spaces_are_joined_as_they_are_written(self):
        """2026-12-30 (Cohere, ja/zh : its words come piece by piece)."""
        from wama.common.backends.speech_to_text_base import segments_from_words
        for pieces, text in ((('今日', 'は', '、', '会議'), '今日は、会議'),
                             (('我们', '用', 'WAMA', 'today'), '我们用 WAMA today'),
                             (('오늘', '회의'), '오늘 회의')):
            words = [{'word': p, 'start': i * 0.1, 'end': i * 0.1 + 0.1} for i, p in enumerate(pieces)]
            self.assertEqual([text], [s.text for s in segments_from_words(words)])

    def test_counter_check_without_sentence_ends_the_pause_alone_decides(self):
        from wama.common.backends.speech_to_text_base import segments_from_words
        segs = segments_from_words(self.WORDS)
        self.assertEqual(['On est une', 'association ? Donc il faut.'], [s.text for s in segs])


class CudaGraphDecodingTest(SimpleTestCase):
    """2026-10-02: with other models RESIDENT in the GPU worker, LinTO reused after Kyutai hit
    « illegal memory access » and took the whole queue down; with CUDA_LAUNCH_BLOCKING=1 the same
    sequence passed — a race between streams. The greedy RNNT/TDT decoder replays CUDA graphs on
    its own stream: it is switched off at load."""

    def _backend(self, decoding):
        from unittest import mock

        from omegaconf import OmegaConf
        backend = NemoASRBackend()
        backend._model = mock.Mock(cfg=OmegaConf.create({'decoding': decoding}))
        return backend

    def test_the_greedy_decoder_loses_its_cuda_graphs(self):
        backend = self._backend({'strategy': 'greedy_batch', 'greedy': {'max_symbols': 10}})
        backend._disable_cuda_graph_decoding()
        cfg = backend._model.change_decoding_strategy.call_args.args[0]
        self.assertFalse(cfg.greedy.use_cuda_graph_decoder)
        self.assertEqual(10, cfg.greedy.max_symbols, 'the rest of the decoding is kept')

    def test_counter_check_a_decoder_without_greedy_config_is_left_alone(self):
        backend = self._backend({'strategy': 'beam', 'beam': {'beam_size': 1}})
        backend._disable_cuda_graph_decoding()
        backend._model.change_decoding_strategy.assert_not_called()


class DeclarationTest(SimpleTestCase):

    def test_the_runtime_installs_without_its_pins_and_the_list_is_exhaustive(self):
        """Honouring nemo_toolkit's pins would downgrade lightning, protobuf and fsspec: `--no-deps`,
        so every NEW package must be listed — each one pinned (the installer refuses otherwise)."""
        self.assertTrue(NemoASRBackend.PIP_NO_DEPS)
        self.assertIn('nemo-toolkit==3.0.0', NemoASRBackend.PIP_PACKAGES)
        self.assertTrue(all('==' in p for p in NemoASRBackend.PIP_PACKAGES), NemoASRBackend.PIP_PACKAGES)
        self.assertIn('nemo', NemoASRBackend.REQUIRED_PACKAGES)

    def test_a_request_selects_the_model_it_names_else_the_default(self):
        B = NemoASRBackend
        self.assertEqual('canary-1b-v2', B.model_id_for('transcriber:canary-1b-v2'))
        self.assertEqual('canary-1b-v2', B.model_id_for('nvidia/canary-1b-v2'))
        self.assertEqual('parakeet-tdt-0.6b-v3', B.model_id_for(None))
        self.assertEqual('parakeet-tdt-0.6b-v3', B.model_id_for('nemo'))

    def test_a_prospected_model_is_served_under_its_catalogue_key(self):
        """LinTO (2026-10-01) and Fluid Speech (2026-11-17) were installed by prospection: their
        catalogue key, and the rule of `backend_for_model` (last segment of the key), both name
        them — never the default (Parakeet would have loaded in Fluid Speech's place)."""
        from wama.common.services.backend_proposals import model_id_of
        from wama.transcriber.backends.manager import TranscriberBackendManager
        for key in ('huggingface:linagora/linto_stt_fr_fastconformer_pc',
                    'huggingface:FluidVoice-Labs/fluid-speech-pro'):
            with self.subTest(key):
                self.assertEqual(model_id_of(key), NemoASRBackend.model_id_for(key))
                self.assertEqual(model_id_of(key),
                                 TranscriberBackendManager.model_for_request(NemoASRBackend, key))
                spec = NemoASRBackend.SUPPORTED_MODELS[model_id_of(key)]
                self.assertEqual(key, spec['model_key'])
                self.assertNotIn('settings_key', spec, 'its folder comes from the catalogue, not MODEL_PATHS')
        self.assertIsNone(TranscriberBackendManager.model_for_request(
            NemoASRBackend, 'huggingface:linagora/another-model'), 'counter-check')

    def test_the_clean_mode_is_added_then_taken_back_in_place(self):
        """Fluid Speech's edited text is a low-rank adapter folded into the weights: added for a
        card that asks for it, taken back for the next one — the model it gives back is the one
        it got (`_set_clean_mode`). The low-rank form equals the full delta it stands for."""
        import torch

        from wama.common.backends.nemo_asr_backend import _clean_mode_deltas, clean_mode_delta
        torch.manual_seed(0)
        lstm = 'decoder.prediction.dec_rnn.lstm'
        model = torch.nn.Module()
        model.register_parameter('w', torch.nn.Parameter(torch.randn(6, 4)))
        state = {f'{lstm}.weight_ih_l0': torch.randn(5, 3), f'{lstm}.bias_ih_l0': torch.zeros(5),
                 'joint.pred.bias': torch.zeros(2), 'encoder.layer.weight': torch.randn(6, 4)}
        adapter = {'decoder_input': torch.randn(3), 'joint_hidden': torch.randn(2),
                   'layer.A': torch.randn(2, 4), 'layer.B': torch.randn(6, 2)}
        deltas = _clean_mode_deltas(state, adapter, 0.5)
        self.assertTrue(torch.allclose(clean_mode_delta(deltas['encoder.layer.weight'], state['encoder.layer.weight']),
                                       0.5 * adapter['layer.B'] @ adapter['layer.A']))
        self.assertTrue(torch.allclose(deltas[f'{lstm}.bias_ih_l0'],
                                       state[f'{lstm}.weight_ih_l0'] @ adapter['decoder_input']))
        backend = NemoASRBackend()
        backend._model, backend._clean_deltas = model, {'w': deltas['encoder.layer.weight']}
        before = model.w.detach().clone()
        backend._set_clean_mode(True)
        self.assertFalse(torch.allclose(before, model.w), 'the mode changed nothing')
        backend._set_clean_mode(True)                      # asked twice: added once
        backend._set_clean_mode(False)
        self.assertTrue(torch.allclose(before, model.w, atol=1e-6))
        parakeet = NemoASRBackend()
        parakeet._model, parakeet._clean_deltas = model, None
        parakeet._set_clean_mode(True)                     # a model without the mode ignores it
        self.assertTrue(torch.allclose(before, model.w, atol=1e-6))

    def test_only_fluid_speech_loads_its_extra_block(self):
        self.assertEqual(['FluidVoice-Labs/fluid-speech-pro'],
                         [k for k, spec in NemoASRBackend.SUPPORTED_MODELS.items() if spec.get('frame_cleaner')])

    def test_linto_loads_from_the_folder_its_catalogue_row_designates(self):
        from pathlib import Path
        from unittest import mock
        backend = NemoASRBackend()
        with mock.patch('wama.common.utils.model_components.installed_snapshot',
                        return_value=Path('/nowhere/snap')) as found:
            self.assertFalse(backend.load('huggingface:linagora/linto_stt_fr_fastconformer_pc'))
        found.assert_called_once_with('huggingface:linagora/linto_stt_fr_fastconformer_pc')

    def test_only_canary_demands_its_language(self):
        self.assertTrue(NemoASRBackend.SUPPORTED_MODELS['canary-1b-v2']['multitask'])
        self.assertFalse(NemoASRBackend.SUPPORTED_MODELS['parakeet-tdt-0.6b-v3']['multitask'])


class StampsToSegmentsTest(SimpleTestCase):

    def test_segments_carry_their_words_in_the_common_shape(self):
        hyp = SimpleNamespace(text='Bonjour à tous. Merci.', timestamp={
            'word': [{'word': 'Bonjour', 'start': 0.1, 'end': 0.5}, {'word': 'à', 'start': 0.5, 'end': 0.6},
                     {'word': 'tous.', 'start': 0.6, 'end': 1.0}, {'word': 'Merci.', 'start': 1.4, 'end': 1.9}],
            'segment': [{'segment': 'Bonjour à tous.', 'start': 0.1, 'end': 1.0},
                        {'segment': 'Merci.', 'start': 1.4, 'end': 1.9}]})
        segs = NemoASRBackend._segments_of(hyp, 2.0)
        self.assertEqual([(0.1, 1.0), (1.4, 1.9)], [(s.start_time, s.end_time) for s in segs])
        self.assertEqual(['Bonjour', 'à', 'tous.'], [w['word'] for w in segs[0].words])
        self.assertEqual({'word', 'start', 'end', 'probability'}, set(segs[0].words[0]))

    def test_without_segment_stamps_one_segment_spans_the_chunk(self):
        segs = NemoASRBackend._segments_of(SimpleNamespace(text='Bonjour.', timestamp={}), 9.4)
        self.assertEqual([(0.0, 9.4, 'Bonjour.')], [(s.start_time, s.end_time, s.text) for s in segs])

    @staticmethod
    def _unpunctuated(seconds=30.0):
        """LinTO (2026-10-01): timed words, but ONE segment for the whole span (no punctuation)."""
        words, t = [], 0.0
        while t < seconds:
            words.append({'word': 'mot', 'start': round(t, 2), 'end': round(t + 0.3, 2)})
            t += 0.4 if int(t) % 8 else 1.2        # a long pause every ~8 s
        return SimpleNamespace(text=' '.join(w['word'] for w in words), timestamp={
            'word': words, 'segment': [{'segment': 'mot …', 'start': 0.0, 'end': words[-1]['end']}]})

    def test_a_long_unpunctuated_span_is_cut_at_the_pauses_of_its_words(self):
        segs = NemoASRBackend._segments_of(self._unpunctuated(), 30.0)
        self.assertGreater(len(segs), 2)
        self.assertTrue(all(s.end_time - s.start_time <= NemoASRBackend.MAX_SEGMENT_SECONDS for s in segs))
        self.assertEqual(sum(len(s.words) for s in segs),
                         len(self._unpunctuated().timestamp['word']), 'no word lost')

    def test_short_punctuated_segments_are_left_as_they_are(self):
        """Counter-check: Parakeet's own segments (cut on punctuation) do not move."""
        hyp = SimpleNamespace(text='Bonjour. Merci.', timestamp={
            'word': [{'word': 'Bonjour.', 'start': 0.1, 'end': 0.5},
                     {'word': 'Merci.', 'start': 2.4, 'end': 2.9}],
            'segment': [{'segment': 'Bonjour.', 'start': 0.1, 'end': 0.5},
                        {'segment': 'Merci.', 'start': 2.4, 'end': 2.9}]})
        segs = NemoASRBackend._segments_of(hyp, 3.0)
        self.assertEqual(['Bonjour.', 'Merci.'], [s.text for s in segs])


class LanguageTest(SimpleTestCase):
    """First GPU run (2026-09-28): a French clip, no language on the item, Canary given the SITE
    language (`LANGUAGE_CODE = 'en-us'`) — it came out TRANSLATED into English, with no error."""

    def _canary(self, captured):
        from unittest import mock

        import numpy as np
        backend = NemoASRBackend()
        backend._loaded, backend._model_id = True, 'canary-1b-v2'

        def transcribe(audio, **options):
            captured.update(options)
            return [SimpleNamespace(text='Bonjour.', timestamp={})]
        backend._model = SimpleNamespace(transcribe=transcribe)
        return backend, mock.patch.object(NemoASRBackend, '_load_audio',
                                          return_value=np.zeros(16000, dtype='float32'))

    def test_canary_gets_the_HEARD_language_never_the_site_language(self):
        from unittest import mock
        captured = {}
        backend, audio = self._canary(captured)
        with audio, mock.patch('wama.common.utils.spoken_language.detect_spoken_language',
                               return_value=('fr', 0.97)):
            result = backend.transcribe('clip.wav')
        self.assertEqual(('fr', 'fr'), (captured['source_lang'], captured['target_lang']))
        self.assertEqual('fr', result.language)

    def test_a_given_language_is_used_without_listening(self):
        from unittest import mock
        captured = {}
        backend, audio = self._canary(captured)
        with audio, mock.patch('wama.common.utils.spoken_language.detect_spoken_language') as heard:
            backend.transcribe('clip.wav', language='de')
        heard.assert_not_called()
        self.assertEqual('de', captured['source_lang'])

    def test_an_unsupported_heard_language_fails_instead_of_being_translated(self):
        from unittest import mock
        backend, audio = self._canary({})
        with audio, mock.patch('wama.common.utils.spoken_language._identifier') as identifier:
            identifier.return_value.identify_language.return_value = ('zh', 0.93)
            result = backend.transcribe('clip.wav')
        self.assertFalse(result.success)
        self.assertIn('zh', result.error)

    def test_a_probe_that_cannot_listen_leaves_the_known_language(self):
        """2026-12-30 : a missing probe stopped the whole listening, though the language was known."""
        from unittest import mock
        captured = {}
        backend, audio = self._canary(captured)
        with audio, mock.patch('wama.common.utils.spoken_language._identifier', side_effect=OSError('no weights')):
            self.assertIn('no weights', backend.transcribe('clip.wav').error, 'nothing known : said, never guessed')
            backend.transcribe('clip.wav', fallback_language='fr')
        self.assertEqual('fr', captured['source_lang'])

    def test_each_pass_listens_with_the_cards_language_model(self):
        """2026-12-14 (`ROUTE §10.6` 5.5) : the transcriber offers its card's probe model to
        every engine ; NeMo, which listens again pass by pass, hears with it."""
        from unittest import mock
        backend, audio = self._canary({})
        with audio, mock.patch('wama.common.utils.spoken_language._identifier') as identifier:
            identifier.return_value.identify_language.return_value = ('fr', 0.95)
            backend.transcribe('clip.wav', language_model='huggingface:org/other-language-id')
        identifier.assert_called_with('huggingface:org/other-language-id')

    def _heard(self, language, probability, fallback):
        from unittest import mock
        captured = {}
        backend, audio = self._canary(captured)
        with audio, mock.patch('wama.common.utils.spoken_language._identifier') as identifier:
            identifier.return_value.identify_language.return_value = (language, probability)
            result = backend.transcribe('clip.wav', fallback_language=fallback)
        return result, captured.get('source_lang')

    def test_an_unsupported_pass_takes_the_fallback_instead_of_failing_the_card(self):
        """FLEURS-CS #904 : un passage détecté « la » (latin, p = 0,40) faisait échouer la card."""
        result, source = self._heard('la', 0.40, fallback='fr')
        self.assertTrue(result.success)
        self.assertEqual('fr', source)

    def test_an_unsure_pass_takes_the_fallback_a_sure_one_keeps_its_language(self):
        self.assertEqual('fr', self._heard('es', 0.35, fallback='fr')[1])
        self.assertEqual('es', self._heard('es', 0.90, fallback='fr')[1], 'une bascule sûre est suivie')


class WiringTest(TestCase):

    def test_the_transcriber_routes_canary_and_parakeet_to_nemo(self):
        from wama.transcriber.backends.manager import TranscriberBackendManager as M
        from wama.transcriber.catalogue_fixtures import transcription_catalogue
        # Le moteur se RÉSOUT par le catalogue depuis le 2026-09-30 (route F4b ⑦).
        transcription_catalogue('transcriber:canary-1b-v2', 'transcriber:parakeet-tdt-0.6b-v3')
        self.assertEqual('nemo', M._backend_for_model_key('transcriber:canary-1b-v2'))
        self.assertEqual('nemo', M._backend_for_model_key('parakeet-tdt-0.6b-v3'))
        self.assertEqual('canary-1b-v2',
                         M.model_for_request(NemoASRBackend(), 'transcriber:canary-1b-v2'))

    def test_the_discovery_lists_both_with_their_languages_and_install_dir(self):
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        registry._models = {}
        registry._discover_transcriber_models()
        for key in ('transcriber:canary-1b-v2', 'transcriber:parakeet-tdt-0.6b-v3'):
            with self.subTest(key=key):
                info = registry._models[key]
                self.assertIn('fr', info.capabilities['languages'])
                self.assertNotIn('*', info.capabilities['languages'])
                self.assertTrue(info.extra_info.get('install_dir'))
                self.assertEqual('transcription', info.capabilities['task'])
