"""
FrWhisper and Kyutai STT 1B — the two transcription backends written by the `backend` role and
validated on 2026-10-01. Both failed on EVERY transcription as written (563be488); what is held
here without GPU nor weights: they are the backends the catalogue resolves for their models, and
the two conversions the real run proved wrong (Kyutai's frame-aligned tokens → timed words,
FrWhisper's Whisper windows → segments). The runtime itself was attested by a real run on 5 min
of SUMM-RE (`WAMA_QUALITE`).
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from wama.common.backends.frwhisper_backend import FrWhisperBackend
from wama.common.backends.stt_1b_en_fr_trfs_backend import KyutaiSttBackend


class DecodedAtTheModelRateTest(SimpleTestCase):
    """`decode_audio` leaves a WAV at its NATIVE rate; Kyutai then heard 16 kHz as 24 kHz (sped up
    by half, 2026-10-01). `decode_audio_at` guarantees the rate a speech model expects."""

    def _wav(self, rate, seconds=1.0):
        import tempfile

        import numpy as np
        import soundfile as sf
        handle = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
        handle.close()
        self.addCleanup(lambda: __import__('os').unlink(handle.name))
        sf.write(handle.name, np.zeros(int(rate * seconds), dtype='float32'), rate)
        return handle.name

    def test_a_wav_comes_back_at_the_requested_rate(self):
        from wama.common.utils.audio_decode import decode_audio, decode_audio_at
        path = self._wav(16000)
        self.assertEqual(16000, decode_audio(path, target_sr=24000)[1], 'the trap: native rate')
        audio, rate = decode_audio_at(path, target_sr=24000)
        self.assertEqual((24000, 24000), (rate, len(audio)))

    def test_counter_check_a_wav_already_at_the_rate_is_untouched(self):
        from wama.common.utils.audio_decode import decode_audio_at
        audio, rate = decode_audio_at(self._wav(16000), target_sr=16000)
        self.assertEqual((16000, 16000), (rate, len(audio)))


class ALoadedModelIsReusedTest(SimpleTestCase):
    """2026-10-02 campaign: the GPU worker keeps a backend between cards; both backends reloaded
    their model on EVERY card, stacking copies until CUDA ran out of memory (19:53, 20:18)."""

    def _reloads(self, backend):
        """`load()` on a backend whose model is already there: it must not go back to the disk
        (`component_paths` is where every load starts)."""
        resident = object()
        backend._model, backend._loaded = resident, True
        with mock.patch(f'{type(backend).__module__}.component_paths',
                        side_effect=AssertionError('reloaded')) as paths:
            self.assertTrue(backend.load(), 'the next card reuses the model')
        self.assertFalse(paths.called)
        self.assertIs(resident, backend._model)

    def test_frwhisper_reuses_its_loaded_model(self):
        self._reloads(FrWhisperBackend())

    def test_kyutai_reuses_its_loaded_model(self):
        self._reloads(KyutaiSttBackend())

    def test_counter_check_a_half_loaded_backend_is_freed_before_loading_again(self):
        backend = KyutaiSttBackend()
        backend._model, backend._loaded = object(), False
        with mock.patch.object(backend, 'unload', wraps=backend.unload) as unload, \
                mock.patch(f'{type(backend).__module__}.component_paths',
                           side_effect=RuntimeError('no weights')):
            self.assertFalse(backend.load())
        unload.assert_called_once()


class TheCatalogueResolvesThemTest(SimpleTestCase):
    """Three transcription backends now drive `transformers`: the model id decides."""

    def test_each_model_reaches_its_own_backend(self):
        from wama.common.backends.manager import backend_for_engine
        self.assertIs(FrWhisperBackend,
                      backend_for_engine('transformers', 'aihpi/FrWhisper', task='transcription'))
        self.assertIs(KyutaiSttBackend, backend_for_engine(
            'transformers', 'kyutai/stt-1b-en_fr-trfs', task='transcription'))

    def test_counter_check_qwen_keeps_its_models(self):
        from wama.common.backends.manager import backend_for_engine
        from wama.common.backends.qwen_asr_backend import QwenASRBackend
        self.assertIs(QwenASRBackend,
                      backend_for_engine('transformers', 'qwen3-asr-0.6b', task='transcription'))


class _Tokenizer:
    """SentencePiece-like: id → piece, `▁` opens a word."""
    PIECES = {10: '▁On', 11: '▁est', 12: '▁une', 13: '▁asso', 14: 'ciation', 15: '▁?'}
    all_special_ids = [0]

    def convert_ids_to_tokens(self, token_id):
        return self.PIECES.get(token_id)

    @staticmethod
    def convert_tokens_to_string(pieces):
        return ''.join(pieces).replace('▁', ' ')


class KyutaiTimedWordsTest(SimpleTestCase):
    """One token per 80 ms audio frame, behind the audio by the extractor's declared delay."""

    def _backend(self):
        backend = KyutaiSttBackend()
        backend._processor = SimpleNamespace(tokenizer=_Tokenizer())
        backend._model = SimpleNamespace(config=SimpleNamespace(pad_token_id=3, bos_token_id=48000))
        return backend

    def test_a_word_is_timed_by_the_frame_of_its_first_piece_minus_the_delay(self):
        ids = [48000, 3, 3, 10, 3, 11, 12, 3, 3, 13, 14, 3, 15]
        words = self._backend()._words(ids, 0.08, 0.5)
        self.assertEqual(['On', 'est', 'une', 'association', '?'], [w['word'] for w in words])
        association = words[3]
        self.assertEqual((0.22, 0.38), (association['start'], association['end']),
                         'frames 9 and 10, minus 0.5 s: two pieces, one word')

    def test_padding_and_the_start_token_carry_nothing_and_time_never_goes_negative(self):
        words = self._backend()._words([48000, 10, 3, 3], 0.08, 0.5)
        self.assertEqual([{'word': 'On', 'start': 0.0, 'end': 0.08}], words)


class KyutaiGeneratesInInferenceModeTest(SimpleTestCase):
    """2026-10-02 campaign: in the GPU worker, the first Kyutai card after LinTO and FrWhisper died
    on « Inplace update to inference tensor outside InferenceMode ». Generation runs inside
    `torch.inference_mode()`, where such an update is allowed."""

    def test_generation_happens_in_inference_mode(self):
        import torch
        seen = {}

        class Tensor:
            def to(self, device):
                return self

        class Tokens(list):
            def tolist(self):
                return list(self)

        def generate(**inputs):
            seen['inference_mode'] = torch.is_inference_mode_enabled()
            return [Tokens([48000, 10])]

        backend = KyutaiSttBackend()
        backend._loaded, backend._device = True, 'cpu'
        backend._processor = mock.Mock(
            return_value={'input_values': Tensor()},
            feature_extractor=SimpleNamespace(sampling_rate=24000, audio_delay_seconds=0.5),
            tokenizer=_Tokenizer(), batch_decode=lambda out, **k: ['On'])
        backend._model = SimpleNamespace(
            generate=generate,
            config=SimpleNamespace(pad_token_id=3, bos_token_id=48000,
                                   codec_config=SimpleNamespace(frame_size=1920)))
        with mock.patch('wama.common.utils.audio_decode.decode_audio_at',
                        return_value=([0.0] * 24000, 24000)):
            result = backend.transcribe('x.wav', language='fr')
        self.assertTrue(result.success, result.error)
        self.assertTrue(seen['inference_mode'])
        self.assertFalse(torch.is_inference_mode_enabled(), 'the mode does not leak out')


class _Inputs(dict):
    """What `WhisperProcessor(...)` returns: a mapping with `input_features` and `.to()`."""

    def __init__(self, frames):
        super().__init__(input_features=SimpleNamespace(shape=(1, 128, frames)))
        self.input_features = self['input_features']

    def to(self, *args):
        return self


class FrWhisperWindowsTest(SimpleTestCase):

    TEXTS = [' un peu', 'je crois ', '   ']

    def _run(self, language=None, seconds=65, **kwargs):
        """65 s of audio → three windows; the model says one text per window, the last empty."""
        import numpy as np
        backend = FrWhisperBackend()
        backend._loaded, backend._device, backend._dtype = True, 'cpu', None
        texts = iter(self.TEXTS)
        backend._processor = mock.Mock(side_effect=lambda *a, **k: _Inputs(3000),
                                       batch_decode=lambda out, **k: [next(texts)])
        backend._model = mock.Mock(generate=mock.Mock(return_value='tokens'))
        with mock.patch('wama.common.utils.audio_decode.decode_audio',
                        return_value=(np.zeros(16000 * seconds, dtype='float32'), 16000)):
            return backend, backend.transcribe('x.wav', language=language, **kwargs)

    def test_each_window_of_at_most_30_s_becomes_a_segment_and_they_rejoin_with_a_space(self):
        _, result = self._run()
        self.assertTrue(result.success, result.error)
        self.assertEqual('un peu je crois', result.text, 'decoded as one block they fused: « peuje »')
        spans = [(s.start_time, s.end_time) for s in result.segments]
        self.assertEqual(2, len(spans), 'the empty third window is dropped')
        self.assertEqual(spans[0][1], spans[1][0], 'contiguous windows')
        self.assertTrue(all(end - start <= 30.0 for start, end in spans), spans)

    def test_no_time_tokens_are_forced_and_the_language_reaches_the_decoding(self):
        """Forcing time tokens on this fine-tune made it STOP mid-window (2026-10-02: WER 82 %
        with, 56 % without, same 26 s extract)."""
        backend, _ = self._run(language='fr-FR')
        options = backend._model.generate.call_args.kwargs
        self.assertEqual(('fr', False), (options['language'], options['return_timestamps']))
        self.assertNotIn('return_segments', options)

    def test_the_text_so_far_is_handed_after_each_window_that_says_something(self):
        """2026-12-10 : the card shows the text as the audio goes (`on_partial`, offered to every
        engine by the transcriber) — once per window that says something, never for the empty one."""
        shown = []
        _, result = self._run(on_partial=shown.append)
        self.assertEqual(['un peu', 'un peu je crois'], shown)
        self.assertEqual('un peu je crois', result.text)


class WhisperHandsItsTextAsItGoesTest(SimpleTestCase):
    """2026-12-10 : faster-whisper yields its segments as the audio goes — each one hands the
    text so far (`on_partial`) ; a failing display never stops the transcription."""

    def _engine(self):
        from wama.common.backends.whisper_backend import WhisperBackend
        segment = lambda start, text: SimpleNamespace(start=start, end=start + 1, text=f' {text}',
                                                      avg_logprob=-0.1, words=None)
        engine = WhisperBackend()
        engine._loaded = True
        engine._model = SimpleNamespace(transcribe=lambda path, **opts: (
            iter([segment(0, 'Bonjour'), segment(1, 'à tous')]),
            SimpleNamespace(duration=2.0, language='fr')))
        return engine

    def test_each_segment_hands_the_text_so_far(self):
        shown = []
        result = self._engine().transcribe('x.wav', on_partial=shown.append)
        self.assertEqual(['Bonjour', 'Bonjour à tous'], shown)
        self.assertEqual('Bonjour à tous', result.text)

    def test_counter_check_a_failing_display_does_not_stop_it(self):
        def broken(text):
            raise RuntimeError('cache down')
        result = self._engine().transcribe('x.wav', on_partial=broken)
        self.assertTrue(result.success, result.error)
        self.assertEqual('Bonjour à tous', result.text)


class AnEngineSaysWhetherItsTextComesAsItGoesTest(SimpleTestCase):
    """2026-12-12 (Fabien : « ce n'est peut-être pas possible pour tous les modèles ») : nothing said
    which engine shows its text as the audio goes. The engine DECLARES it (`supports_partial_text`),
    the catalogue line carries it (`ENGINE_STEP_FLAGS`) and the card says it while transcribing.
    Read by AST over every backend module : no engine is imported (no torch)."""

    def _engines(self):
        """`{class: (claims, hands)}` for every class of `common/backends/` with a `transcribe`."""
        import ast
        from pathlib import Path
        from django.conf import settings
        found = {}
        for path in sorted((Path(settings.BASE_DIR) / 'wama' / 'common' / 'backends').glob('*.py')):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in (n for n in tree.body if isinstance(n, ast.ClassDef)):
                transcribe = next((f for f in node.body if isinstance(f, ast.FunctionDef)
                                   and f.name == 'transcribe'), None)
                if transcribe is None:
                    continue
                # It HANDS the text when its transcription CALLS the callback — the contract's
                # signature and docstrings name it without calling it.
                hands = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                            and n.func.id == 'on_partial' for n in ast.walk(transcribe))
                claims = any(isinstance(s, (ast.Assign, ast.AnnAssign))
                               and 'supports_partial_text' in ast.unparse(s)
                               and ast.unparse(s.value) == 'True' for s in node.body)
                found[node.name] = (claims, hands)
        return found

    def test_an_engine_states_it_exactly_when_its_transcription_hands_it(self):
        engines = self._engines()
        self.assertEqual({'FrWhisperBackend', 'WhisperBackend'},
                         {name for name, (claims, hands) in engines.items() if hands})
        self.assertEqual([], [name for name, (claims, hands) in engines.items()
                              if claims != hands])

    def test_the_catalogue_line_and_the_card_say_it(self):
        from wama.common.backends.nemo_asr_backend import NemoASRBackend
        from wama.common.backends.whisper_backend import WhisperBackend
        from wama.common.utils.model_capabilities import apply_engine_flags
        from wama.transcriber.workers import partial_text_said
        self.assertTrue(apply_engine_flags({}, WhisperBackend)['supports_partial_text'])
        self.assertNotIn('supports_partial_text', apply_engine_flags({}, NemoASRBackend),
                         'an engine that claims nothing says nothing (a silence, not a fact)')
        self.assertIn('au fur et à mesure', partial_text_said(WhisperBackend))
        self.assertIn("d'un bloc", partial_text_said(NemoASRBackend))
