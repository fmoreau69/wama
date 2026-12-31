"""Backends PROPOSÉS par le rôle `backend` (marche B2, 2026-09-29) — contrôles et geste d'écriture.

La règle « l'agent n'écrit jamais dans wama/ » est levée pour CE geste (décision de Fabien) :
un backend validé par un humain s'écrit dans `wama/common/backends/`. Ces gardes tiennent ce qui
reste de la règle :
  1. les contrôles de FORME refusent ce que l'inventaire ne saurait pas résoudre (SUPPORTED_MODELS
     hors module, moteur faux, méthode du contrat manquante) et les interdits (cache HF, réseau) ;
  2. la résolution SIMULÉE choisit bien ce backend face à un autre du même moteur ;
  3. l'écriture REFAIT les contrôles, n'écrase jamais un module, et ne sort pas d'`outputs/` ;
  4. un rejet ne touche pas au paquet.
Aucun GPU, aucun LLM : le code proposé est écrit ici.
"""
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from wama.common.services import backend_proposals as bp

IMAGE = ('image_generation_base', 'ImageGenerationBackend')
GOOD = '''
"""Backend de test."""
from .image_generation_base import ImageGenerationBackend, GenerationResult

SUPPORTED_MODELS = {"Org/Img-ONNX": {"model_key": "huggingface:Org/Img-ONNX"}}


class ImgOnnxBackend(ImageGenerationBackend):
    ENGINE = "onnxruntime"
    REQUIRED_PACKAGES = ["onnxruntime"]
    name = "img_onnx"
    display_name = "Img ONNX"
    recommended_vram_gb = 1.0

    @classmethod
    def is_available(cls):
        return True

    def load(self, model_name=None):
        from wama.common.utils.model_components import component_paths
        self._paths = component_paths("huggingface:Org/Img-ONNX")
        return True

    def generate(self, params, progress_callback=None):
        return GenerationResult(success=False, error="test")

    def unload(self):
        self._paths = None
'''


def _generating(images_expr):
    """A proposed backend whose `generate` returns `images_expr` (evaluated with `params`)."""
    return GOOD.replace(
        'return GenerationResult(success=False, error="test")',
        'from PIL import Image\n'
        '        return GenerationResult(success=True, images=' + images_expr + ')')


class LoadRefusalTest(SimpleTestCase):
    """Every contract's trial loads through `_load_refusal` (2026-11-10): « load() a rendu False »
    was written for a `None` — a `load(...) -> None` that had loaded every weight (ACE-Step, three
    runs) — and the role could not correct what it was not told."""

    def _refusal(self, value):
        backend = mock.Mock()
        backend.load.return_value = value
        return bp._load_refusal(backend, 'huggingface:Org/X')

    def test_the_verdict_says_what_load_really_returned(self):
        self.assertIn('a rendu None', self._refusal(None)['error'])
        self.assertIn('a rendu False', self._refusal(False)['error'])
        self.assertIn('BaseModelBackend.load -> bool', self._refusal(None)['error'])

    def test_a_loaded_backend_passes(self):
        self.assertIsNone(self._refusal(True))

    def test_a_second_load_keeps_the_model_already_there(self):
        """The GPU worker keeps a backend between cards and calls `load()` for each: FrWhisper and Kyutai
        stacked a copy per card until CUDA ran out (2026-10-02). Their own guard held those two only."""
        class Weights:
            pass

        class Stacking:
            def __init__(self):
                self._model, self.name = None, 'x'

            def load(self, model_name=None):
                self._model = Weights()
                return True

        class Keeping(Stacking):
            def load(self, model_name=None):
                return self._model is not None or super().load(model_name)

        refused = bp._load_refusal(Stacking(), 'huggingface:Org/X')
        self.assertIn('`_model`', (refused or {}).get('error', ''))
        self.assertIsNone(bp._load_refusal(Keeping(), 'huggingface:Org/X'))

    def test_a_card_without_room_says_nothing_of_the_backend(self):
        from wama.common.utils.task_skeleton import ServiceNotReady
        backend = mock.Mock()
        backend.load.side_effect = ServiceNotReady('no room', room_gb=4.0)
        self.assertEqual({'ran': False, 'reason': 'no room'}, bp._load_refusal(backend, 'huggingface:Org/X'))

    def test_the_verdict_carries_what_the_load_logged_as_an_error(self):
        """A `load()` that catches its exception and returns False said nothing else
        (VibeVoice-ASR-HF, 2026-12-09: the model class did not import, the role retried blind)."""
        import logging

        class Swallowing:
            catalogue_key = ''

            def load(self, model_name=None):
                try:
                    raise ImportError("cannot import name 'VibeVoiceAsrForConditionalGeneration'")
                except ImportError as e:
                    logging.getLogger(__name__).exception('chargement impossible : %s', e)
                    return False

        with self.assertLogs(__name__, level='ERROR'):
            error = bp._load_refusal(Swallowing(), 'huggingface:Org/X')['error']
        self.assertIn('a rendu False', error)
        self.assertIn("ImportError: cannot import name 'VibeVoiceAsrForConditionalGeneration'", error)


class TrialEnvironmentTest(SimpleTestCase):
    """The trial of a proposed backend runs where the backend will run once validated (2026-12-09,
    VibeVoice-ASR-HF): before validation no backend serves the model, so the common door said
    « here », and the trial looked for the model class in the role's environment."""

    def _environment(self, here, derived):
        row = mock.Mock()
        with mock.patch('wama.common.utils.service_supervision.process_environment',
                        return_value=here), \
                mock.patch('wama.model_manager.models.AIModel.objects') as objects, \
                mock.patch('wama.common.services.environment_runner.model_environments',
                           return_value=derived) as derive:
            objects.filter.return_value.first.return_value = row
            found = bp.trial_environment(GOOD, 'img_onnx_trial', 'huggingface:Org/Img-ONNX', IMAGE)
        return found, derive

    def test_the_proposed_class_derives_the_environment(self):
        found, derive = self._environment('main', ['other'])
        self.assertEqual(found, 'other')
        self.assertEqual(derive.call_args.kwargs['executor'].__name__, 'ImgOnnxBackend')

    def test_an_environment_that_carries_the_model_keeps_the_trial_here(self):
        self.assertEqual(self._environment('main', ['main', 'other'])[0], '')
        self.assertEqual(self._environment('main', [])[0], '')
        self.assertEqual(self._environment('', ['other'])[0], '')

    def test_a_module_that_does_not_import_here_derives_from_the_row_alone(self):
        """Its class lives elsewhere — the very case the derivation is for (relecture, 2026-12-10)."""
        with mock.patch.object(bp, '_proposed_class', side_effect=ImportError('no class here')):
            found, derive = self._environment('main', ['other'])
        self.assertEqual(found, 'other')
        self.assertEqual(IMAGE[1], derive.call_args.kwargs['executor'].__name__,
                         'the class of the contract: without any, the derivation always answered « here »')

    def _smoke(self, stdout, returncode=0, stderr=''):
        proc = mock.Mock(stdout=stdout, stderr=stderr, returncode=returncode)
        with tempfile.TemporaryDirectory() as out, \
                mock.patch.object(bp, 'trial_environment', return_value='other'), \
                mock.patch('wama.common.utils.service_supervision.environment_built',
                           return_value=True), \
                mock.patch('wama.common.utils.service_supervision.run_in_environment',
                           return_value=proc) as launch:
            res = bp.smoke(GOOD, module='img_onnx_trial', model_key='huggingface:Org/Img-ONNX',
                           contract=IMAGE, out_dir=Path(out))
        return res, launch

    def test_the_trial_elsewhere_gives_its_verdict(self):
        res, launch = self._smoke('django boot\n' + bp.TRIAL_MARK + json.dumps({'ran': True, 'ok': True}))
        self.assertEqual(res, {'ran': True, 'ok': True, 'environment': 'other'})
        self.assertEqual(launch.call_args.args[0], 'other')

    def test_a_trial_elsewhere_without_verdict_says_why(self):
        res, _launch = self._smoke('', returncode=1, stderr='Traceback\nModuleNotFoundError: x')
        self.assertFalse(res['ok'])
        self.assertIn('« other »', res['error'])
        self.assertIn('ModuleNotFoundError: x', res['error'])

    def test_the_relaunched_trial_runs_in_place(self):
        with mock.patch.object(bp, 'trial_environment') as derive, \
                mock.patch.dict(bp.SMOKES, {'ImageGenerationBackend': lambda *a, **k: {'ok': 'here'}}):
            res = bp.smoke(GOOD, module='m', model_key='k:m', contract=IMAGE, out_dir=Path('.'),
                           here_only=True)
        self.assertEqual(res, {'ok': 'here'})
        derive.assert_not_called()


class SmokeContractTest(SimpleTestCase):
    """The smoke asks for TWO images and requires two DISTINCT ones (2026-09-30): the two backends
    proposed for Supra2-IMG passed a one-image smoke while one ignored `num_images` and the other
    returned identical images."""

    def _smoke(self, code):
        with tempfile.TemporaryDirectory() as out, \
                mock.patch('wama.common.utils.model_components.component_paths', return_value={}), \
                mock.patch.object(bp, 'settings', mock.Mock(BASE_DIR=Path(out))):
            return bp.smoke(code, module='img_onnx_smoke', model_key='huggingface:Org/Img-ONNX',
                            contract=IMAGE, out_dir=Path(out))

    def test_distinct_images_pass(self):
        res = self._smoke(_generating(
            '[Image.new("RGB", (8, 8), (i * 60, 0, 0)) for i in range(params.num_images)]'))
        self.assertTrue(res['ok'], res)

    def test_ignoring_num_images_fails(self):
        res = self._smoke(_generating('[Image.new("RGB", (8, 8))]'))
        self.assertFalse(res['ok'])
        self.assertIn('num_images', res['error'])

    def test_identical_images_fail(self):
        res = self._smoke(_generating(
            '[Image.new("RGB", (8, 8)) for _ in range(params.num_images)]'))
        self.assertFalse(res['ok'])
        self.assertIn('IDENTIQUES', res['error'])


SPEECH = ('speech_to_text_base', 'SpeechToTextBackend')
TRANSCRIBING = '''
"""Backend de test."""
from .speech_to_text_base import SpeechToTextBackend, TranscriptionResult, TranscriptionSegment

SUPPORTED_MODELS = {"Org/Asr": {}}


class AsrBackend(SpeechToTextBackend):
    ENGINE = "transformers"
    REQUIRED_PACKAGES = []
    name = "asr_smoke"

    def load(self, model_name=None):
        self._loaded = True
        return True

    def unload(self):
        self._loaded = False

    def transcribe(self, audio_path, language=None, hotwords=None, **kwargs):
        return TranscriptionResult(success=True, text=TEXT, language=language or "",
                                   segments=[TranscriptionSegment("", s, e, t) for s, e, t in SEGMENTS])
'''


class SpeechSmokeContractTest(SimpleTestCase):
    """The transcription contract had NO smoke until 2026-10-02: the two backends proposed for
    FrWhisper and Kyutai passed the checks and the simulated resolution, and failed on EVERY
    transcription. The smoke transcribes a real speech extract (here a fake one, 2 s, reference
    « bonjour à tous ») and judges behaviour, plus a guard against the absurd."""

    def _smoke(self, text, segments):
        import numpy as np
        code = TRANSCRIBING.replace('TEXT', repr(text)).replace('SEGMENTS', repr(segments))
        clip = mock.Mock(attributes={'language': 'fr'}, file=mock.Mock(path='clip.wav'))
        clip.name = 'clip'
        with tempfile.TemporaryDirectory() as out, \
                mock.patch.object(bp, 'smoke_speech_clip', return_value=(clip, 'ref.srt')), \
                mock.patch.object(bp, '_reference_window', return_value=(60.0, 62.0, 'bonjour à tous')), \
                mock.patch('wama.common.utils.audio_decode.decode_window',
                           return_value=(np.zeros(32000, dtype='float32'), 16000)) as decoded:
            result = bp.smoke(code, module='asr_smoke', model_key='huggingface:Org/Asr',
                              contract=SPEECH, out_dir=Path(out))
            self.asked_rate = decoded.call_args_list[0].args[1]
            return result

    def test_a_faithful_transcription_passes_and_reports_its_error_rate(self):
        res = self._smoke('Bonjour à tous.', [(0.0, 1.5, 'Bonjour à tous.')])
        self.assertTrue(res['ok'], res)
        self.assertEqual((0.0, [60.0, 62.0], 1), (res['wer'], res['window'], res['segments']))

    def test_the_rest_of_a_long_recording_is_there(self):
        """2026-12-29 (Cohere): one text per 35 s piece, only the first kept, no error — and the 30 s trial
        passed. 2026-12-30 (Nemotron 3.5 ASR): one segment laid from 0 to the end passed too, the library
        giving the time of every word. Counter-checks: everything heard; an engine bounded below is never
        handed such an extract."""
        import numpy as np
        engine = mock.Mock(max_audio_seconds=None)

        def told(text, end, cap=None, start=None):
            engine.max_audio_seconds = cap
            engine.transcribe.return_value = mock.Mock(success=True, text=text, segments=[
                mock.Mock(start_time=max(0.0, end - 5) if start is None else start, end_time=end)])
            with tempfile.TemporaryDirectory() as folder, \
                    mock.patch.object(bp, '_reference_window', return_value=(60.0, 135.0, 'mot ' * 100)), \
                    mock.patch('wama.common.utils.audio_decode.decode_window',
                               return_value=(np.zeros(16000 * 75, dtype='float32'), 16000)):
                return bp.transcribed_long(engine, 'clip.wav', 'ref.srt', 'fr', Path(folder))
        self.assertIn('45 mots rendus pour 100', told('mot ' * 45, 34.0))
        self.assertIn('finit à 0 s', told('mot ' * 95, 0.0))
        self.assertEqual('', told('mot ' * 95, 74.0))
        self.assertIn('un seul segment en couvre 74 s', told('mot ' * 95, 74.0, start=0.0))
        self.assertEqual('', told('mot', 1.0, cap=30))
        with mock.patch.object(bp, 'transcribed_long', return_value='la suite est perdue'):
            self.assertEqual('la suite est perdue', self._smoke('Bonjour à tous.', [(0.0, 1.5, 'x')]).get('error'))

    def test_the_trial_hears_what_the_card_will_hear(self):
        """2026-12-30 (Parakeet Ultra): tried on the processor at 16 kHz and full precision, green; on the card,
        its weights in half precision met full precision inputs, and any file at 44.1 kHz was turned away.
        Counter-checks: inputs brought to the weights pass; an engine that never loads in half is left alone."""
        import numpy as np
        import soundfile as sf
        import torch

        def told(cast, code='torch.float16'):
            engine = mock.Mock(_model=torch.nn.Linear(4, 1), _dtype=torch.float32)

            def transcribe(audio_path, language=None):
                try:
                    heard = torch.zeros(1, 4)
                    engine._model(heard.to(engine._model.weight.dtype if cast == 'model' else
                                           engine._dtype if cast == 'kept' else heard.dtype))
                except RuntimeError as e:
                    return mock.Mock(success=False, error=str(e))
                return mock.Mock(success=True, error=None)
            engine.transcribe = transcribe
            with tempfile.TemporaryDirectory() as folder:
                sf.write(f'{folder}/a.wav', np.zeros(bp.SMOKE_SPEECH_RATE * 3, dtype='float32'), bp.SMOKE_SPEECH_RATE)
                return bp.half_precision_refusal(engine, code, Path(folder) / 'a.wav', 'fr')
        self.assertIn('dtype=self._model.dtype', told(''))
        self.assertEqual(['', '', ''], [told('model'), told('kept'), told('', code='torch.float32')])
        with mock.patch.object(bp, 'half_precision_refusal', return_value='poids en demi-précision'):
            self.assertEqual('poids en demi-précision', self._smoke('Bonjour à tous.', [(0.0, 1.5, 'x')]).get('error'))
        with mock.patch.object(bp, 'half_precision_refusal', return_value=''):
            self._smoke('Bonjour à tous.', [(0.0, 1.5, 'Bonjour à tous.')])
            self.assertNotEqual(16000, self.asked_rate)

    def test_a_token_of_the_model_left_in_the_text_is_named(self):
        """2026-12-31 (Parakeet Ultra): `<blank>` in every sentence was called « 80 % of errors, nothing to do
        with speech », and a single `<fr-FR>` would have passed. Counter-check: the same text without it."""
        for text, ok in (('Bonjour<blank> à tous.', False), ('Bonjour à tous. <fr-FR>', False), ('Bonjour à tous.', True)):
            res = self._smoke(text, [(0.0, 1.5, text)])
            self.assertEqual((ok, not ok), (res['ok'], 'skip_special_tokens' in res.get('error', '')), res)

    def test_the_times_cover_the_speech_that_was_heard(self):
        """2026-12-31 (Parakeet Ultra): seconds taken for frames, 26 s of speech held in 2 — an engine bounded at 30 s
        never plays the long extract. Counter-checks: times that reach the end; an engine that gives none."""
        for end, ok in ((0.12, False), (1.5, True), (0.0, True)):
            with mock.patch.object(bp, 'transcribed_long', return_value=''):        # what a bounded engine gets
                res = self._smoke('Bonjour à tous.', [(0.0, end, 'Bonjour à tous.')])
            self.assertEqual((ok, not ok), (res['ok'], 'bonne unité' in res.get('error', '')), res)

    def test_the_segments_say_the_text_that_was_heard(self):
        """2026-12-30 (Nemotron 3.5 ASR) : times given per PIECE of word, taken for words — the correction page
        would have read « la person ne ». Counter-check: the same words, cut otherwise, pass."""
        from wama.common.backends.speech_to_text_base import segments_from_words, words_from_pieces
        pieces = [{'word': w, 'start': i * 0.25, 'end': i * 0.25 + 0.2}
                  for i, w in enumerate([' ', 'bon', 'jour', ' à', '▁', 'tous', '.'])]

        def told(words):
            return self._smoke('Bonjour à tous.', [(s.start_time, s.end_time, s.text)
                                                   for s in segments_from_words(words)])
        self.assertIn('words_from_pieces', told(pieces).get('error', ''))
        joined = words_from_pieces(pieces)
        self.assertEqual([('bonjour', 0.0), ('à', 0.75), ('tous.', 1.0)],
                         [(w['word'], round(w['start'], 2)) for w in joined])
        self.assertTrue(told(joined)['ok'])

    def test_unloading_with_nothing_loaded_does_not_raise(self):
        raising = TRANSCRIBING.replace('        self._loaded = False\n\n    def transcribe', (
            '        if self._loaded:\n            import gc\n        self._loaded = False\n        gc.collect()\n\n'
            '    def transcribe'))
        self.assertNotEqual(TRANSCRIBING, raising)
        with mock.patch.object(sys.modules[__name__], 'TRANSCRIBING', raising):
            self.assertIn("'gc'", self._smoke('Bonjour à tous.', [(0.0, 1.5, 'Bonjour à tous.')])['error'])

    def test_no_text_fails(self):
        res = self._smoke('', [])
        self.assertFalse(res['ok'])
        self.assertIn('aucun texte', res['error'])

    def test_an_exception_the_backend_catches_still_says_where_it_was_raised(self):
        """2026-12-30 (Nemotron 3.5 ASR) : a `transcribe` that returns `error=str(e)` named neither the line
        nor the callee ; the role met the same words twice and stopped. What it journals says both, and the
        role then receives the code of that callee (`run_backend.raised_material`). Counter-check: silent, the
        bare text stays."""
        body = ("return TranscriptionResult(success=True, text=TEXT, language=language or \"\",\n"
                "                                   segments=[TranscriptionSegment(\"\", s, e, t) for s, e, t in SEGMENTS])")
        self.assertIn(body, TRANSCRIBING)

        def refused(logged):
            swallowing = ('try:\n            return _read(audio_path)\n'
                          '        except Exception as e:\n'
                          f'            {logged}\n'
                          '            return TranscriptionResult(success=False, text="", error=str(e))')
            code = TRANSCRIBING.replace(body, swallowing).replace(
                'SUPPORTED_MODELS', 'import logging\n\n\ndef _read(path):\n    return range(path)\n\n\nSUPPORTED_MODELS', 1)
            with mock.patch.object(sys.modules[__name__], 'TRANSCRIBING', code):
                return self._smoke('', [])['error']
        said = "'str' object cannot be interpreted as an integer"
        told = refused('logging.getLogger(__name__).error("échec : %s", e, exc_info=True)')
        self.assertTrue(told.startswith(said), told)
        self.assertRegex(told, r'asr_smoke\.py ligne \d+ : `return range\(path\)`')
        self.assertEqual(said, refused('pass'))

    def test_segments_out_of_order_or_outside_the_extract_fail(self):
        for segments in ([(1.0, 1.5, 'tous'), (0.0, 0.5, 'bonjour')], [(0.0, 9.0, 'bonjour')]):
            with self.subTest(segments=segments):
                res = self._smoke('bonjour tous', segments)
                self.assertFalse(res['ok'])
                self.assertIn('segments', res['error'])

    def test_an_output_unrelated_to_the_speech_fails(self):
        res = self._smoke('the weather is fine today', [(0.0, 1.5, 'the weather is fine today')])
        self.assertFalse(res['ok'])
        self.assertIn("taux d'erreur", res['error'])

    def test_a_capability_offered_reads_the_setting_that_carries_it(self):
        """2026-12-29 (Cohere): `supports_clean_mode` declared, `transcript_mode` read — the name of its
        library —, `clean_mode` ignored, and the trial green. Declared by the class or for one model;
        read as an argument or in `kwargs`, and USED. Counter-check: nothing declared, nothing owed."""
        def errors(declared, read='', entry='{}'):
            code = (TRANSCRIBING.replace('    REQUIRED_PACKAGES', f'    {declared}\n    REQUIRED_PACKAGES', 1)
                    .replace('{"Org/Asr": {}}', '{"Org/Asr": %s}' % entry)
                    .replace('**kwargs):\n', f'**kwargs):\n        {read or "pass"}\n'))
            return [e for e in bp.check_source(code, engine='transformers', model_id='Org/Asr',
                                               contract=SPEECH)['errors'] if 'sans jamais lire' in e]
        on = 'supports_clean_mode = True'
        self.assertIn('`clean_mode`', ' '.join(errors(on, 'mode = kwargs.get("transcript_mode")')))
        self.assertEqual([], errors(on, 'audio_path = (audio_path, "clean" if kwargs.get("clean_mode") else "verbatim")'))
        self.assertEqual([], errors('supports_clean_mode = False'))
        self.assertEqual(1, len(errors('pass', entry='{"capabilities": {"supports_clean_mode": True}}')))
        self.assertEqual([], errors('supports_hotwords = True', 'audio_path = (audio_path, hotwords)'))
        self.assertEqual(1, len(errors('supports_hotwords = True')))
        # Read to be logged only (Parakeet Ultra, 2026-12-30): the setting is offered and changes nothing.
        voice, asked = 'supports_vad_filter = True', 'voice = kwargs.get("vad_filter")\n        '
        self.assertEqual(1, len(errors(voice, asked + 'if voice:\n            logger.info("on")')))
        self.assertEqual(1, len(errors(voice, asked + 'logger.info("%s", voice)')))
        self.assertEqual([], errors(voice, asked + 'if voice:\n            logger.info("on")\n            audio_path = cut(audio_path)'))

    def test_a_transcription_without_a_length_bound_is_said_before_validating(self):
        """2026-12-29 (Cohere): « the library cuts by itself », every piece in ONE batch: 5.2 GB for 5 min,
        9.2 for 26, and no bound. An ERROR there, so that the role corrects it; only said for an engine whose
        windows are computed one after the other (FrWhisper), or that hides its generation."""
        def told(code, level):
            return any('max_audio_seconds' in w for w in bp.check_source(
                code, engine='transformers', model_id='Org/Asr', contract=SPEECH)[level])

        def generating(line):
            return TRANSCRIBING.replace('        return TranscriptionResult(', f'        {line}\n        return TranscriptionResult(', 1)
        bounded = ('    REQUIRED_PACKAGES', '    max_audio_seconds = 1200\n    REQUIRED_PACKAGES', 1)
        whole, windows = generating('self.m.generate(audio_path)'), generating('[self.m.generate(w) for w in audio_path]')
        self.assertEqual((True, False), (told(whole, 'errors'), told(whole.replace(*bounded), 'errors')))
        for written, refused in (('20 * 60', False), ('None', True)):
            self.assertEqual(refused, told(whole.replace(*bounded).replace('= 1200', f'= {written}'), 'errors'))
            self.assertEqual(refused, told(TRANSCRIBING.replace(*bounded).replace('= 1200', f'= {written}'),
                                           'warnings'))
        self.assertEqual((False, True), (told(windows, 'errors'), told(windows, 'warnings')))
        self.assertEqual((True, False), (told(TRANSCRIBING, 'warnings'), told(TRANSCRIBING.replace(*bounded), 'warnings')))

    def test_every_speech_backend_of_the_pool_reads_what_it_offers(self):
        """The rule on the real engines: each capability of the contract that a backend declares."""
        import ast
        judged = 0
        for path in sorted(bp.backends_dir().glob('*.py')):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            tables = {t.id: bp._literal(n.value) for n in tree.body if isinstance(n, ast.Assign)
                      for t in n.targets if isinstance(t, ast.Name)}
            for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)
                        and SPEECH[1] in {getattr(b, 'id', '') for b in n.bases}):
                attrs = {t.id: bp._literal(s.value) for s in cls.body if isinstance(s, ast.Assign)
                         for t in s.targets if isinstance(t, ast.Name)}
                with self.subTest(backend=path.name):
                    self.assertEqual({}, bp.declared_unread(cls, attrs, tables.get('SUPPORTED_MODELS'), SPEECH))
                    self.assertEqual(0, bp.unbounded_generation(tree, cls), 'a bound, or window by window')
                judged += 1
        self.assertGreater(judged, 3, 'the pool is read')

    def test_a_contract_without_smoke_says_so(self):
        res = bp.smoke('', module='m', model_key='k:m', contract=('x', 'DetectionBackend'),
                       out_dir=Path('.'))
        self.assertEqual({'ran': False, 'reason': 'pas de smoke pour le contrat DetectionBackend'},
                         res)


SCORE = ('score_extraction_base', 'ScoreExtractionBackend')
SCORING = '''
"""Backend de test."""
from .score_extraction_base import ScoreExtractionBackend

SUPPORTED_MODELS = {"Org/Score": {}}


class ScoreBackend(ScoreExtractionBackend):
    ENGINE = "transformers-remote-code"
    REQUIRED_PACKAGES = []
    name = "score_smoke"

    def load(self, model_name=None):
        return True

    def unload(self):
        pass

    def extract_score(self, model_id, audio_path, output_dir=None, melody_only=True,
                         progress_callback=None):
        return ABC
'''
#: What SheetSage2 really returned on the smoke melody (2026-10-03): 32 notes + one stray F.
FAITHFUL_ABC = ('X:1\nM:4/4\nL:1/16\nQ:1/4=120\nV: Ins clef=treble name="Ins Melody"\nK:C\n'
                '% intro\nV: Ins\nC4D4E4F4|G4A4B4c4|B4A4G4F4|E4D4C4C4|\n'
                'C4D4E4F4|G4A4B4c4|B4A4G4F4|E4D4C4C4|\nF4z12|Z|\n')


class ScoreSmokeContractTest(SimpleTestCase):
    """The `audio-to-score` contract (2026-10-03) is judged on a SYNTHESIZED melody whose notes are
    known — no music is shipped in the system library — like speech is judged on its reference."""

    def _smoke(self, abc):
        with tempfile.TemporaryDirectory() as out:
            return bp.smoke(SCORING.replace('ABC', repr(abc)), module='score_smoke',
                            model_key='huggingface:Org/Score', contract=SCORE, out_dir=Path(out))

    def test_the_real_engine_output_passes(self):
        res = self._smoke(FAITHFUL_ABC)
        self.assertTrue(res['ok'], res)
        self.assertEqual(33, res['notes'])
        self.assertGreater(res['match'], 0.95)

    def test_a_score_unrelated_to_the_melody_fails(self):
        res = self._smoke('X:1\nK:C\nG8G8G8G8|G8G8G8G8|\n')
        self.assertFalse(res['ok'])
        self.assertIn('notes de la mélodie', res['error'])

    def test_text_without_a_key_header_is_not_a_score(self):
        res = self._smoke('C D E F G A B c')
        self.assertFalse(res['ok'])
        self.assertIn('K:', res['error'])

    def test_note_names_skip_headers_comments_rests_annotations_and_octaves(self):
        abc = 'X:1\nT:Titre\nK:G\n% commentaire\n"Am"A2 !trill!B,2 z4 ^c\'2|Z|\n'
        self.assertEqual('ABC', bp.abc_note_names(abc))

    def test_the_smoke_clip_names_the_notes_it_plays(self):
        import soundfile as sf
        with tempfile.TemporaryDirectory() as tmp:
            expected = bp.smoke_score_clip(Path(tmp) / 'clip.wav')
            info = sf.info(str(Path(tmp) / 'clip.wav'))
        self.assertEqual('CDEFGABCBAGFEDCC' * 2, expected)
        self.assertAlmostEqual(32 * 0.5 + bp.SMOKE_SCORE_TAIL_SECONDS, info.duration, places=1)


MUSICAL = '''
"""Backend de test."""
from .music_generation_base import MusicGenerationBackend

SUPPORTED_MODELS = {"Org/Song": {}}


class SongSmokeBackend(MusicGenerationBackend):
    ENGINE = "song-engine"
    REQUIRED_PACKAGES = []
    name = "song_smoke"

    def load(self, model=None):
        return True

    @property
    def is_loaded(self):
        return True

    def unload(self):
        pass

    def generate(self, model_id, prompt, duration, output_path, melody_path=None,
                 progress_callback=None, on_audio=None, score_path=None, sampling=None):
        import numpy as np
        import soundfile as sf
        rate = 16000
        t = np.arange(int(rate * duration * SPAN)) / rate
        sf.write(output_path, LEVEL * np.sin(2 * np.pi * 440 * t), rate)
        for step in PROGRESS if progress_callback else ():
            try:
                progress_callback(*step)
            except TypeError:
                if not SWALLOW:
                    raise
        return RETURNED
'''


class MusicSmokeContractTest(SimpleTestCase):
    """The `text-to-music` contract (2026-11-10): before it, a music backend that passed the checks
    was validated without a single run (`pas de smoke pour le contrat`, ACE-Step). The trial
    writes a short instrumental and reads it back — a guard against nonsense, not a judge of music."""

    def _smoke(self, span=1.0, level=0.3, returned='output_path', progress=((50,), (100,)),
               swallow=False):
        code = (MUSICAL.replace('SPAN', repr(span)).replace('LEVEL', repr(level))
                .replace('RETURNED', returned).replace('PROGRESS', repr(progress))
                .replace('SWALLOW', repr(swallow)))
        with tempfile.TemporaryDirectory() as out:
            res = bp.smoke(code, module='song_smoke', model_key='huggingface:Org/Song',
                           contract=MUSIC, out_dir=Path(out))
            res['kept'] = (Path(out) / 'backend_smoke_song_smoke.wav').is_file()
        return res

    def test_an_audible_piece_of_the_asked_length_passes_and_is_kept_to_listen(self):
        res = self._smoke()
        self.assertTrue(res['ok'], res)
        self.assertAlmostEqual(bp.SMOKE_MUSIC_SECONDS, res['duration'], places=1)
        self.assertTrue(res['kept'], 'the human listens to it before validating')

    def test_silence_fails(self):
        res = self._smoke(level=0.0)
        self.assertFalse(res['ok'])
        self.assertIn('SILENCIEUX', res['error'])

    def test_a_piece_far_longer_than_asked_fails(self):
        res = self._smoke(span=3.0)
        self.assertFalse(res['ok'])
        self.assertIn('demandées', res['error'])

    def test_the_engine_s_two_argument_progress_reaching_the_composer_s_callback_fails(self):
        """ACE-Step calls its progress with (value, text): handed straight to the composer's
        one-argument callback, it broke the first trial (2026-11-10)."""
        res = self._smoke(progress=((0.5, 'Generating'),))
        self.assertFalse(res['ok'])
        # The verdict NAMES the engine's call shape: told only « takes exactly one argument (2
        # given) », the reprise wrapped it in another one-argument function (2026-11-10).
        self.assertIn("args=(0.5, 'Generating')", res['error'])

    def test_every_call_shape_of_the_engine_is_named_once(self):
        """ACE-Step calls its progress positionally on one side and with `desc=` on the other: told
        only the first shape, the reprise wrote an adapter the second one broke (2026-11-10)."""
        code = MUSICAL.replace('SPAN', '1.0').replace('LEVEL', '0.3').replace('RETURNED', 'output_path')
        code = code.replace('        for step in PROGRESS if progress_callback else ():\n',
                            '        progress_callback(0.1, "Phase 1")\n'
                            '        progress_callback(0.2, "Phase 1")\n'
                            '        progress_callback(0.5, desc="Decoding")\n'
                            '        for step in () if progress_callback else ():\n')
        with tempfile.TemporaryDirectory() as out:
            res = bp.smoke(code, module='song_smoke', model_key='huggingface:Org/Song',
                           contract=MUSIC, out_dir=Path(out))
        self.assertFalse(res['ok'])
        self.assertIn('2 forme(s)', res['error'])
        self.assertIn("args=(0.1, 'Phase 1')", res['error'])
        self.assertIn("kwargs={'desc': 'Decoding'}", res['error'])

    def test_a_backend_that_swallows_the_callback_error_is_still_caught(self):
        """ACE-Step catches the exception and returns its text: the record, not the raise, says it."""
        res = self._smoke(progress=((0.5, 'Generating'),), returned='output_path',
                          swallow=True)
        self.assertFalse(res['ok'])
        self.assertIn('args=(0.5,', res['error'])

    def test_a_progress_in_fractions_instead_of_percent_fails(self):
        res = self._smoke(progress=((0.1,), (0.9,)))
        self.assertFalse(res['ok'])
        self.assertIn('pourcentage', res['error'])

    def test_a_final_hundred_does_not_hide_a_progress_stuck_in_fractions(self):
        """The module proposed on 2026-11-10 sent `int(0.51)` — 0 all along — then 100."""
        res = self._smoke(progress=((0,), (0,), (0,), (100,)))
        self.assertFalse(res['ok'])
        self.assertIn('pourcentage', res['error'])
        # Counter-proof: a start, then the end, is a sound progress.
        self.assertTrue(self._smoke(progress=((0,), (100,)))['ok'])

    def test_returning_another_path_than_output_path_fails(self):
        res = self._smoke(returned='output_path + ".wav"')
        self.assertFalse(res['ok'])
        self.assertIn('au lieu de output_path', res['error'])


class CheckSourceTest(SimpleTestCase):

    def _check(self, code, engine='onnxruntime'):
        return bp.check_source(code, engine=engine, model_id='Org/Img-ONNX', contract=IMAGE)

    def test_a_well_formed_backend_passes(self):
        res = self._check(GOOD)
        self.assertTrue(res['ok'], res['errors'])
        self.assertEqual('ImgOnnxBackend', res['class_name'])

    def test_the_contract_methods_are_derived_from_the_contract_itself(self):
        self.assertEqual({'is_available', 'load', 'generate', 'unload'},
                         bp.required_methods(IMAGE))

    def test_each_defect_is_named(self):
        cases = {
            'SUPPORTED_MODELS absent': GOOD.replace('SUPPORTED_MODELS = {', 'OTHER = {'),
            'ENGINE': GOOD.replace('ENGINE = "onnxruntime"', 'ENGINE = "torch"'),
            'non implémentées': GOOD.replace('def generate(', 'def _generate('),
            'mutation du cache HF': GOOD.replace(
                'return True\n\n    def load', 'import os\n        os.environ["HF_HUB_CACHE"] = "x"'
                '\n        return True\n\n    def load'),
            'téléchargement': GOOD.replace('component_paths("', 'snapshot_download("'),
            # 2026-12-02 (Voice Isolator) : a DISTRIBUTION name where import names are read — the
            # engine stayed « without backend » for ever, its library installed.
            "noms d'IMPORT": GOOD.replace('REQUIRED_PACKAGES = ["onnxruntime"]',
                                          'REQUIRED_PACKAGES = ["onnxruntime-gpu"]'),
        }
        for expected, code in cases.items():
            res = self._check(code)
            self.assertFalse(res['ok'], expected)
            self.assertTrue(any(expected in e for e in res['errors']), (expected, res['errors']))

    def test_a_dotted_module_is_an_import_name_a_pip_spec_is_not(self):
        self.assertTrue(all(bp.import_name(n) for n in ('df', 'inworld.voice_isolation', 'cv2')))
        self.assertFalse(any(bp.import_name(n) for n in ('inworld-voice-isolation', 'x==1.0', '', None)))

    def test_the_model_id_must_be_declared(self):
        res = bp.check_source(GOOD, engine='onnxruntime', model_id='Org/Other', contract=IMAGE)
        self.assertIn('Org/Other', ' '.join(res['errors']))

    def test_catalogue_facts_copied_into_the_entry_are_refused(self):
        """2026-10-06: the role's prompt demanded {'name', 'description', 'vram'} — five backends
        carried them, read by nobody (the inventory reads keys only)."""
        copied = GOOD.replace('{"model_key": "huggingface:Org/Img-ONNX"}',
                              '{"name": "Img", "description": "t", "vram": "1GB"}')
        res = self._check(copied)
        self.assertFalse(res['ok'])
        self.assertTrue(any('LIT pas' in e and 'vram' in e for e in res['errors']), res['errors'])

    def test_an_execution_parameter_the_code_reads_is_kept(self):
        """Counter-case (the first, stricter version of the rule would have refused it): a value
        the backend READS — like NeMo's `multitask` — is a parameter, not a second truth."""
        read = GOOD.replace(
            '{"model_key": "huggingface:Org/Img-ONNX"}',
            '{"model_key": "huggingface:Org/Img-ONNX", "steps": 4}').replace(
            'return True\n\n    def load',
            'return bool(SUPPORTED_MODELS["Org/Img-ONNX"]["steps"])\n\n    def load', 1)
        self.assertIn('["steps"]', read, 'the read was really inserted')
        res = self._check(read)
        self.assertTrue(res['ok'], res['errors'])

    def test_the_entry_may_be_empty_but_never_name_another_model(self):
        self.assertTrue(self._check(GOOD.replace('{"model_key": "huggingface:Org/Img-ONNX"}',
                                                 '{}'))['ok'])
        res = self._check(GOOD.replace('huggingface:Org/Img-ONNX', 'huggingface:Org/Other'))
        self.assertTrue(any('AUTRE' in e for e in res['errors']), res['errors'])

    def test_no_backend_of_the_pool_copies_catalogue_facts_for_an_installed_model(self):
        """Pool-wide, whoever wrote the backend (role or hand): a module-level entry that names
        a HuggingFace repository (`org/name` — an installed model) designates its row and nothing
        else. The bundled upscalers (`RealESR_Gx4`…) keep their facts: they run without a base."""
        import ast
        backends = Path(settings.BASE_DIR) / 'wama' / 'common' / 'backends'
        checked = 0
        for path in sorted(backends.glob('*.py')):
            code = path.read_text(encoding='utf-8')
            tree = ast.parse(code)
            for n in tree.body:
                if not (isinstance(n, ast.Assign) and len(n.targets) == 1
                        and getattr(n.targets[0], 'id', '') == 'SUPPORTED_MODELS'):
                    continue
                try:
                    entries = ast.literal_eval(n.value)
                except ValueError:
                    continue
                for model_id, entry in (entries.items() if isinstance(entries, dict) else ()):
                    if '/' in str(model_id):
                        checked += 1
                        with self.subTest(backend=path.name, model=model_id):
                            self.assertEqual([], bp.supported_entry_errors(model_id, entry, code))
        self.assertGreaterEqual(checked, 7, 'the six role-shaped backends + Swin2SR in AIUpscaler')

    def test_the_role_prompt_no_longer_asks_for_copied_facts(self):
        """A prompt is not a control — but a prompt that DEMANDS the defect makes every run fail."""
        prompt = (Path(settings.BASE_DIR) / 'wama-dev-ai' / 'prompts' / 'backend.txt').read_text(
            encoding='utf-8')
        self.assertNotIn("{'name', 'description', 'vram'}", prompt)
        self.assertIn("'model_key'", prompt)


MUSIC = ('music_generation_base', 'MusicGenerationBackend')

VENDORED_GOOD = '''
from typing import Callable, Optional
from .music_generation_base import MusicGenerationBackend, split_caption_lyrics

SUPPORTED_MODELS = {"m-a-p/YuE2-3B": {}}


class SongBackend(MusicGenerationBackend):
    ENGINE = "yue"
    VENDORED = True
    REQUIRED_PACKAGES: list = []

    def load(self, model=None):
        self._p = self.import_vendored("yue2.pipeline", subdir="src")
        return True

    @property
    def is_loaded(self):
        return True

    def unload(self):
        from wama.common.services.resource_governor import restore_cuda_cap
        restore_cuda_cap()

    def generate(self, model_id, prompt, duration, output_path, melody_path=None,
                 progress_callback=None, on_audio=None, score_path=None):
        self.refuse_score(score_path, "YuE")
        if melody_path:
            raise ValueError("pas de mélodie de référence")
        style, lyrics = split_caption_lyrics(prompt)
        return output_path
'''


class VendoredEngineCheckTest(SimpleTestCase):
    """Les règles d'un backend dont le moteur est VENDORISÉ (2026-10-01, YuE2) — sur un faux clone."""

    def setUp(self):
        from django.test import override_settings
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pkg = Path(tmp.name) / 'yue' / 'src' / 'yue2'
        pkg.mkdir(parents=True)
        (pkg / '__init__.py').write_text('', encoding='utf-8')
        # Un clone qui TÉLÉCHARGE ses poids derrière son entrée documentée (ACE-Step 1.5,
        # 2026-11-08 : `initialize_service` → `_ensure_models_present` → `snapshot_download`).
        # Et qui RÉÉCRIT le dossier des poids sans rien télécharger (`_sync_model_code_if_needed`,
        # 2026-11-10) ; `load_weights` lit par `torch.load`, homonyme de la fonction `load` du
        # clone qui écrit — un homonyme de bibliothèque n'en fait pas un écrivain.
        (pkg / 'pipeline.py').write_text(
            'import shutil\nimport torch\ntorch.cuda.set_per_process_memory_fraction(0.9)\n'
            'from huggingface_hub import snapshot_download\n'
            'def _fetch(path):\n    snapshot_download("org/x", local_dir=path)\n'
            'def _sync_code(path):\n    shutil.copy2("modeling.py", path)\n'
            'def initialize_service(path):\n    _fetch(path)\n    _sync_code(path)\n'
            '    return load_weights(path)\n'
            'def load_weights(path):\n    return torch.load(path)\n'
            'def load(secret):\n    open(secret, "w").write("x")\n', encoding='utf-8')
        # Et une entrée qui est la MÉTHODE d'un mixin, hérité par la classe qu'on instancie
        # (ACE-Step : `AceStepHandler` ← `InitServiceMixin` ← `InitServiceOrchestratorMixin`).
        (pkg / 'service.py').write_text(
            'from huggingface_hub import snapshot_download\n'
            'class SetupMixin:\n    def _prepare(self, path):\n        return path\n'
            'class EntryMixin:\n    def start(self, path):\n        self._prepare(path)\n'
            '        self._download(path)\n'
            '    def _download(self, path):\n        snapshot_download("org/x", local_dir=path)\n'
            'class Base(EntryMixin, SetupMixin):\n    pass\n'
            'class Handler(Base):\n    pass\n', encoding='utf-8')
        # Et des CONSTRUCTEURS qui téléchargent (clearvoice, 2026-12-15 : `CLS_MossFormer2_SE_48K`
        # par `self.load_model()`), dont l'un par l'appel d'une INSTANCE (`self.network_wrapper(…)`,
        # dont le `__call__` instancie la classe qui télécharge).
        (pkg / 'model.py').write_text(
            'from huggingface_hub import snapshot_download\n'
            'class Net:\n    def __init__(self, cfg):\n        self.cfg = cfg\n'
            'class Fetching(Net):\n    def __init__(self, cfg):\n        super().__init__(cfg)\n'
            '        self.pull_weights(cfg)\n'
            '    def pull_weights(self, cfg):\n        snapshot_download("org/x", local_dir=cfg)\n'
            'class Wrapper:\n    def __call__(self, cfg):\n        return Fetching(cfg)\n'
            'class Facade:\n    def __init__(self, cfg):\n        self.Wrapper = Wrapper()\n'
            '        self.Wrapper(cfg)\n', encoding='utf-8')
        override = override_settings(BACKEND_VENDOR_DIR=tmp.name)
        override.enable()
        self.addCleanup(override.disable)
        patcher = mock.patch.object(bp, '_is_vendored_engine', lambda engine: engine == 'yue')
        patcher.start()
        self.addCleanup(patcher.stop)

    def _check(self, code):
        return bp.check_source(code, engine='yue', model_id='m-a-p/YuE2-3B', contract=MUSIC)

    def test_a_well_formed_vendored_backend_passes(self):
        res = self._check(VENDORED_GOOD)
        self.assertTrue(res['ok'], res['errors'])

    def test_the_music_contract_requires_generate(self):
        self.assertIn('generate', bp.required_methods(MUSIC))
        self.assertEqual(MUSIC, bp.contract_for_task('text-to-music'))

    def test_each_vendored_defect_is_named(self):
        cases = {
            'VENDORED = True': VENDORED_GOOD.replace('    VENDORED = True\n', ''),
            'import_vendored(...)': VENDORED_GOOD.replace(
                'self.import_vendored("yue2.pipeline", subdir="src")', 'None'),
            'PAQUET': VENDORED_GOOD.replace('"yue2.pipeline", subdir="src"',
                                            '"pipeline", subdir="src/yue2"'),
            'aucun module': VENDORED_GOOD.replace('yue2.pipeline', 'yue2.nowhere'),
            'plafonne la VRAM': VENDORED_GOOD.replace('        restore_cuda_cap()\n', '        pass\n'),
            # Rendre 1.0 retirait la garde du processus, et ce contrôle l'EXIGEAIT (2026-12-22).
            'restore_cuda_cap()': VENDORED_GOOD.replace(
                '        restore_cuda_cap()\n',
                '        import torch\n        torch.cuda.set_per_process_memory_fraction(1.0)\n'),
            # …et même À CÔTÉ du retour au plafond du gouverneur (relecteur neuf, même jour).
            'règle lui-même la fraction': VENDORED_GOOD.replace(
                '        restore_cuda_cap()\n',
                '        restore_cuda_cap()\n        import torch\n'
                '        torch.cuda.set_per_process_memory_fraction(1.0)\n'),
            'nomme le code VENDORISÉ': VENDORED_GOOD.replace('REQUIRED_PACKAGES: list = []',
                                                             'REQUIRED_PACKAGES = ["yue2"]'),
            # L'entrée qui télécharge, appelée — le chargeur qu'elle appelle, lui, passe (le cas
            # bien formé ci-dessus ne l'appelle pas ; le suivant l'appelle).
            'y télécharge lui-même': VENDORED_GOOD.replace(
                '        return True\n', '        self._p.initialize_service("/w")\n        return True\n', 1),
            # A contract parameter ignored instead of refused (`MUST_READ`, ACE-Step 2026-11-10).
            "ne lit jamais ['score_path']": VENDORED_GOOD.replace(
                '        self.refuse_score(score_path, "YuE")\n', ''),
        }
        for expected, code in cases.items():
            res = self._check(code)
            self.assertFalse(res['ok'], expected)
            self.assertTrue(any(expected in e for e in res['errors']), (expected, res['errors']))

    def test_the_refusal_names_the_loaders_to_call_instead(self):
        """Refused on « call the loaders it calls », two models called `initialize_service` again
        (ACE-Step, 2026-11-09): the refusal names them, and the steps the backend leaves out."""
        res = self._check(VENDORED_GOOD.replace(
            '        return True\n', '        self._p.initialize_service("/w")\n        return True\n', 1))
        refusal = next(e for e in res['errors'] if 'y télécharge lui-même' in e)
        self.assertIn('load_weights (fonction de module, src/yue2/pipeline.py:', refusal)
        self.assertIn('_fetch (télécharge)', refusal)
        self.assertIn('_sync_code (écrit un fichier)', refusal)

    def test_a_method_loader_is_named_with_its_class_and_the_class_to_instantiate(self):
        """Told only `file:line`, a model called `_resolve_initialize_device` on its MODULE — it is
        a method of a mixin of the engine's handler (ACE-Step, 2026-11-10, `AttributeError`)."""
        sentence = bp.replacing_loaders('yue', 'start')
        self.assertIn('_prepare (méthode de SetupMixin', sentence)
        self.assertIn('_download (télécharge)', sentence)
        self.assertIn('start est une méthode de EntryMixin, dont hérite Base', sentence)
        self.assertIn('Handler (src/yue2/service.py:', sentence)
        # Counter-proof: a module function says so.
        self.assertIn('load_weights (fonction de module',
                      bp.replacing_loaders('yue', 'initialize_service'))

    def test_a_library_homonym_does_not_make_a_writer(self):
        """`torch.load` is not the clone's `load`: read by the bare name, every loader of ACE-Step
        « wrote » (307 functions, measured on 2026-11-10). A call on `self`, a bare name, or a
        module of the clone is followed; a library's method is not."""
        from wama.common.utils.download_calls import entry_loaders, functions_reaching_write
        root = Path(settings.BACKEND_VENDOR_DIR) / 'yue'
        writers = functions_reaching_write(root)
        self.assertEqual({'_sync_code', 'initialize_service', 'load'}, set(writers))
        self.assertEqual(['load_weights'], list(entry_loaders(root, 'initialize_service')['loaders']))

    def test_a_constructor_is_read_by_its_class_and_an_instance_call_by_its_call(self):
        """Keyed by bare name, every `__init__` of a package made one, located at the first seen,
        and `Cls(args)` led nowhere: told only « `__init__` (`__init__.py:16`) », the backend role
        instantiated clearvoice's `CLS_MossFormer2_SE_48K`, whose constructor downloads — and its
        trial dropped 212 MB of weights in the current folder (2026-12-15)."""
        from wama.common.utils.download_calls import functions_reaching_download
        reaching = functions_reaching_download(Path(settings.BACKEND_VENDOR_DIR) / 'yue')
        self.assertTrue({'Fetching', 'Facade', 'Wrapper.__call__', 'pull_weights'} <= set(reaching),
                        reaching)
        self.assertEqual('src/yue2/model.py:5', reaching['Fetching'])
        # Contre-épreuve : building the parent, or the wrapper itself, downloads nothing.
        self.assertFalse({'Net', 'Wrapper', '__init__', '__call__'} & set(reaching), reaching)

    def test_a_pip_engine_is_judged_by_what_its_trial_writes_not_by_the_names_it_calls(self):
        """2026-12-15, clearvoice : a backend built the class whose constructor downloads, and its
        trial dropped 212 MB under `checkpoints/`. Reading the PIP library's code by the names
        called (2026-12-15 → 16) refused 27 of the 35 existing backends read — Voice Isolator,
        Whisper, every diffusers one : `from_pretrained` leads to the Hub whether it is given an
        installed path or not. The library's code is no longer read by names ; the trial runs in an
        empty current folder, and what lands there fails it, named."""
        import os
        root = Path(settings.BACKEND_VENDOR_DIR) / 'yue' / 'src'
        code = VENDORED_GOOD.replace('"yue"', '"pipeng"').replace(
            '        return True\n', '        self._n = Fetching("/w")\n        return True\n', 1)
        with mock.patch.object(bp, 'pip_engine_roots', lambda engine: {'yue2': root / 'yue2'}
                               if engine == 'pipeng' else {}):
            res = bp.check_source(code, engine='pipeng', model_id='m-a-p/YuE2-3B', contract=MUSIC)
        self.assertFalse([e for e in res['errors'] if 'y télécharge lui-même' in e], res['errors'])

        here = os.getcwd()

        def downloads_itself():
            Path('checkpoints').mkdir()
            Path('checkpoints/weights.bin').write_bytes(b'x' * 2_000_000)
            return {'ran': True, 'ok': True, 'seconds': 1}
        verdict = bp._in_an_empty_folder(downloads_itself)
        self.assertEqual(here, os.getcwd(), 'the current folder comes back')
        self.assertFalse(verdict['ok'])
        self.assertIn(bp.WROTE_IN_FOLDER, verdict['error'])
        self.assertIn('checkpoints/weights.bin', verdict['error'])
        self.assertIn('2.0 Mo', verdict['error'])
        self.assertFalse(Path(here, 'checkpoints', 'weights.bin').exists())
        # Contre-épreuve : a trial that writes nothing keeps its verdict.
        clean = {'ran': True, 'ok': True, 'seconds': 1}
        self.assertEqual(clean, bp._in_an_empty_folder(lambda: dict(clean)))

    def test_the_loader_below_the_download_is_allowed(self):
        """Contre-épreuve : appeler le chargeur que l'entrée appelle, sur les chemins installés."""
        res = self._check(VENDORED_GOOD.replace(
            '        return True\n', '        self._p.load_weights("/w")\n        return True\n', 1))
        self.assertTrue(res['ok'], res['errors'])

    def test_an_annotated_class_attribute_is_read(self):
        """Contre-épreuve du faux positif : `REQUIRED_PACKAGES: list = []` est bien déclaré."""
        res = self._check(VENDORED_GOOD)
        self.assertFalse([e for e in res['errors'] if 'REQUIRED_PACKAGES' in e])

    def test_a_non_vendored_engine_is_not_held_to_these_rules(self):
        res = bp.check_source(VENDORED_GOOD.replace('"yue"', '"audiocraft"'), engine='audiocraft',
                              model_id='m-a-p/YuE2-3B', contract=MUSIC)
        self.assertFalse([e for e in res['errors'] if 'VENDORISÉ' in e or 'VRAM' in e], res['errors'])


class IdentifierIsNotTheCatalogueKeyTest(SimpleTestCase):
    """2026-12-03 (Voice Isolator) : three proposals out of seven passed the argument of `load()`
    — the identifier `SUPPORTED_MODELS` declares — to `component_paths`, which wants the catalogue
    key. It only fell at the trial, one reprise later ; it reads without running anything."""

    def _given(self, body: str) -> str:
        import ast
        cls = ast.parse('class B:\n' + ''.join(f'    {line}\n' for line in body.splitlines())).body[0]
        return bp.identifier_given_to_component_paths(cls)

    def test_the_argument_of_load_handed_as_it_is_is_named(self):
        self.assertEqual('model', self._given(
            'def load(self, model=None):\n    paths = component_paths(model)\n    return True'))
        self.assertEqual('name', self._given(
            'def load(self, name):\n    return mc.component_paths(name, with_backbone=True)'))

    def test_the_key_read_from_the_declaration_or_written_out_is_not(self):
        for body in (
                "def load(self, model=None):\n    return component_paths(SUPPORTED_MODELS[model]['model_key'])",
                "def load(self, model=None):\n    return component_paths('huggingface:Org/X')",
                "def load(self, model=None):\n    model = SUPPORTED_MODELS[model]['model_key']\n"
                "    return component_paths(model)",
                "def load(self):\n    return component_paths(self.catalogue_key)",
                "def enhance(self, model):\n    return component_paths(model)"):
            with self.subTest(body=body):
                self.assertEqual('', self._given(body))

    def test_the_check_stops_it_with_the_remedy(self):
        bad = GOOD.replace('component_paths("huggingface:Org/Img-ONNX")',
                           'component_paths(model_name)')
        self.assertNotEqual(GOOD, bad)
        res = bp.check_source(bad, engine='onnxruntime', model_id='Org/Img-ONNX', contract=IMAGE)
        self.assertTrue([e for e in res['errors']
                         if "SUPPORTED_MODELS[model_name]['model_key']" in e], res['errors'])
        good = bp.check_source(GOOD, engine='onnxruntime', model_id='Org/Img-ONNX', contract=IMAGE)
        self.assertFalse([e for e in good['errors'] if 'component_paths' in e], good['errors'])


class SimulatedResolutionTest(SimpleTestCase):

    def test_the_proposed_backend_wins_its_model_over_the_upscaler_of_the_same_engine(self):
        """`onnxruntime` est déjà revendiqué par AIUpscaler : c'est SUPPORTED_MODELS qui
        départage — sinon l'inventaire rendrait None (indécidable) ou le mauvais."""
        res = bp.simulate_resolution(GOOD, module='img_onnx_backend', engine='onnxruntime',
                                     model_id='Org/Img-ONNX')
        self.assertTrue(res['resolved'], res)
        self.assertTrue(any('ai_upscaler' in r for r in res['rivals']), res['rivals'])

    def test_the_backend_a_proposal_would_replace_is_not_its_rival(self):
        """2026-12-03 : the corrected proposal for Voice Isolator was said « not chosen » — the
        faulty module it replaces, written by the route, barred its own successor. A module
        written by hand stays a rival : nothing replaces it."""
        from wama.common.services.backend_inventory import BackendEntry
        old = BackendEntry(app='common', name='img_onnx_backend', path='img_onnx_backend',
                           kind='classe', engine='onnxruntime', supported_models=['Org/Img-ONNX'],
                           module='wama.common.backends.img_onnx_backend')
        seen = {}

        def resolve(engine, model_id, entries, task=''):
            seen['pool'] = [e.module for e in entries]
            return entries[-1]

        for written, expected in ((object(), False), (None, True)):
            with mock.patch('wama.common.services.backend_inventory.resolvable_entries',
                            return_value=[old]), \
                    mock.patch('wama.common.services.backend_inventory.resolve_entry', resolve), \
                    mock.patch.object(bp, 'route_written', return_value=written):
                res = bp.simulate_resolution(GOOD, module='img_onnx_backend',
                                             engine='onnxruntime', model_id='Org/Img-ONNX')
            self.assertEqual(expected, old.module in res['rivals'], (written, res))
            self.assertEqual(expected, seen['pool'].count(old.module) == 2, seen['pool'])


class AudioRestoreSmokeContractTest(SimpleTestCase):
    """2026-12-02 : the backend of Voice Isolator was validated without ever running — its task
    (`audio-enhance`) had no contract, so no smoke. The verdict of what a restoration renders,
    without judging its quality : the asked file, readable, audible, as long as the input."""

    def _verdict(self, samples, rate=48000, duration=1.0, rendered=None):
        import numpy as np
        import soundfile as sf
        with tempfile.TemporaryDirectory() as root:
            asked = Path(root) / 'out.wav'
            sf.write(str(asked), np.asarray(samples, dtype='float32'), rate)
            return bp.restored_audio_verdict(str(asked) if rendered is None else rendered,
                                             str(asked), duration)

    def test_the_contract_has_its_smoke(self):
        from wama.common.services.backend_inventory import TASK_CONTRACTS
        self.assertIn(TASK_CONTRACTS['audio-enhance'][1], bp.SMOKES)

    def test_a_trial_that_raises_says_where_in_the_proposed_module(self):
        """2026-12-03 : « TypeError: 'NoneType' object is not iterable » named nothing, and the
        reprise of the role changed something else. The line of the PROPOSED module is said, with
        its text and the callee that raised ; an error born outside it stays as it is."""
        code = ("def helper(spans):\n"
                "    return [low for low, high in spans]\n"
                "\n"
                "def enhance(kept=None):\n"
                "    return helper(kept)\n")
        scope = {}
        exec(compile(code, '/tmp/smoke/probe_backend.py', 'exec'), scope)
        try:
            scope['enhance']()
        except TypeError as error:
            said = bp.failure_text(error, 'probe_backend', code)
            elsewhere = bp.failure_text(error, 'other_backend', code)
        self.assertIn("TypeError: 'NoneType' object is not iterable", said)
        self.assertIn('probe_backend.py ligne 2 : `return [low for low, high in spans]`', said)
        self.assertEqual("TypeError: 'NoneType' object is not iterable", elsewhere)

    def test_an_error_born_in_the_compute_library_names_the_engine_call_that_caused_it(self):
        """2026-12-16 : « can't allocate memory » raised at the bottom of torch (`linear.py:134`)
        named nothing the role could read ; the call of the ENGINE that caused it does
        (`decode_batch.py:442`, a sound decoded in one block)."""
        scope = {}
        exec(compile("def forward():\n    raise MemoryError('no room')\n",
                     '/venv/lib/python3.12/site-packages/torch/nn/modules/linear.py', 'exec'), scope)
        exec(compile("def decode_one_audio(model):\n    return model()\n",
                     '/venv/lib/python3.12/site-packages/engine/utils/decode_batch.py', 'exec'), scope)
        code = "def enhance(decode, model):\n    return decode(model)\n"
        exec(compile(code, '/tmp/smoke/probe_backend.py', 'exec'), scope)
        try:
            scope['enhance'](scope['decode_one_audio'], scope['forward'])
        except MemoryError as error:
            said = bp.failure_text(error, 'probe_backend', code)
        self.assertIn('(levé par decode_one_audio, decode_batch.py:2)', said)
        self.assertNotIn('linear.py', said)

    def test_the_trial_plays_a_long_input_through_the_door_s_windows(self):
        """2026-12-16 : MossFormer2_SE_48K passed the 6 s trial and filled the GPU on a 90 s card.
        The trial plays a minute by the door's path (`windowed`) : an engine that declares its
        window gets nothing longer and the minute comes back whole ; one that decodes in one block
        and runs out of memory is told to declare it."""
        import numpy as np
        import soundfile as sf

        def engine(window):
            class Probe:
                WINDOW_SECONDS = window
                handed = []

                def enhance(self, work_audio, output_path, progress_callback=None, kept=None):
                    audio, rate = sf.read(work_audio, dtype='float32')
                    self.handed.append(len(audio) / rate)
                    if len(audio) / rate > 20:
                        raise MemoryError('decoded in one block')
                    sf.write(output_path, audio * 0.5, rate, subtype='FLOAT')
                    return output_path
            return Probe()

        with tempfile.TemporaryDirectory() as root:
            clip = Path(root) / 'clip.wav'
            seconds = bp.SMOKE_SPEECH_START + bp.SMOKE_RESTORE_LONG_SECONDS + 1
            t = np.arange(int(8000 * seconds)) / 8000
            sf.write(str(clip), (0.3 * np.sin(2 * np.pi * 220 * t)).astype('float32'), 8000)
            windowed, whole = engine(20.0), engine(None)
            good = bp.restored_long(windowed, clip, Path(root))
            bad = bp.restored_long(whole, clip, Path(root), 'probe_backend')
        self.assertTrue(good['ok'], good)
        self.assertAlmostEqual(bp.SMOKE_RESTORE_LONG_SECONDS, good['seconds_out'], delta=0.1)
        self.assertTrue(max(windowed.handed) <= 20.0 + 1e-3, windowed.handed)
        self.assertFalse(bad['ok'])
        self.assertIn("d'un seul bloc", bad['error'])
        self.assertIn('WINDOW_SECONDS', bad['error'])
        self.assertIn('MemoryError: decoded in one block', bad['error'])

    def test_separated_stems_are_judged_without_judging_the_separation(self):
        """2026-12-03 : a proposed separation backend was validated without ever running (no
        trial for its contract). What the trial can say : one file per stem, in the folder asked,
        readable, as long as the input, and not all silent."""
        import numpy as np
        import soundfile as sf
        from wama.common.services.backend_inventory import TASK_CONTRACTS
        self.assertIn(TASK_CONTRACTS['audio-source-separation'][1], bp.SMOKES)
        tone = (0.2 * np.sin(np.linspace(0, 440 * 2 * np.pi, 22050))).astype('float32')
        silence = np.zeros(22050, dtype='float32')
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / 'stems'
            out.mkdir()

            def stem(name, samples, folder=out):
                sf.write(str(folder / f'{name}.wav'), samples, 22050)
                return str(folder / f'{name}.wav')
            good = bp.separated_verdict({'vocals': stem('vocals', silence),
                                         'other': stem('other', tone)}, out, 1.0)
            silent = bp.separated_verdict({'vocals': stem('quiet', silence)}, out, 1.0)
            short = bp.separated_verdict({'other': stem('short', tone[:5000])}, out, 1.0)
            elsewhere = bp.separated_verdict({'other': stem('away', tone, Path(root))}, out, 1.0)
            nothing = bp.separated_verdict({}, out, 1.0)
        self.assertTrue(good['ok'], good)
        self.assertEqual(['vocals', 'other'], good['stems'], 'one silent stem is not a failure')
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            sf.write(str(out / 'vocals.wav'), silence[:3000], 22050)
            sf.write(str(out / 'other.wav'), tone, 22050)
            cut_short = bp.separated_verdict({'vocals': str(out / 'vocals.wav'),
                                              'other': str(out / 'other.wav')}, out, 1.0)
        self.assertIn('piste « vocals » : sortie de', cut_short['error'],
                      'a SILENT stem is still held to the duration of the input')
        self.assertIn('silencieuses', silent['error'])
        self.assertIn('piste « other » : sortie de', short['error'])
        self.assertIn('hors du dossier demandé', elsewhere['error'])
        self.assertIn('dictionnaire {piste: chemin} non vide', nothing['error'])

    def test_the_trial_plays_the_cut_of_the_contract(self):
        """2026-12-03 : the trial restored the whole file only, and a backend that RAISED as soon
        as a card was cut (an argument invented for the cut brick) passed it. The cut is in the
        contract (`kept`) : the trial plays it and expects the KEPT duration."""
        import numpy as np
        import soundfile as sf

        def backend(how):
            class Probe:
                def enhance(self, work_audio, output_path, progress_callback=None, kept=None):
                    audio, rate = sf.read(work_audio, dtype='float32')
                    if how == 'raises':
                        raise TypeError("decode_kept() got an unexpected keyword argument 'rate'")
                    if how == 'honours':
                        audio = np.concatenate([audio[int(low * rate):int(high * rate)]
                                                for low, high in kept])
                    sf.write(output_path, audio, rate)
                    return output_path
            return Probe()

        seconds = bp.SMOKE_RESTORE_SECONDS
        tone = 0.2 * np.sin(np.linspace(0, 440 * 2 * np.pi * seconds, int(48000 * seconds)))
        with tempfile.TemporaryDirectory() as root:
            extract = Path(root) / 'in.wav'
            sf.write(str(extract), tone.astype('float32'), 48000)
            verdicts = {how: bp.restored_under_cut(backend(how), extract, Path(root) / f'{how}.wav')
                        for how in ('honours', 'ignores', 'raises')}
        self.assertTrue(verdicts['honours']['ok'], verdicts['honours'])
        self.assertEqual(sum(high - low for low, high in bp.SMOKE_RESTORE_CUT),
                         verdicts['honours']['seconds_out'])
        self.assertFalse(verdicts['ignores']['ok'])
        self.assertIn('sous une coupe', verdicts['ignores']['error'])
        self.assertIn(f'sortie de {seconds:.1f} s', verdicts['ignores']['error'])
        self.assertIn("unexpected keyword argument 'rate'", verdicts['raises']['error'])
        self.assertGreater(len(bp.SMOKE_RESTORE_CUT), 1, 'two spans: one alone would hide a '
                           'backend that treats the first span only')

    def test_an_audible_file_of_the_input_length_passes(self):
        import numpy as np
        tone = 0.2 * np.sin(np.linspace(0, 440 * 2 * np.pi, 48000))
        self.assertTrue(self._verdict(tone)['ok'])

    def test_silence_another_length_or_another_path_fail(self):
        import numpy as np
        tone = 0.2 * np.sin(np.linspace(0, 440 * 2 * np.pi, 48000))
        self.assertIn('silencieuse', self._verdict(np.zeros(48000))['error'])
        self.assertIn('pour une entrée de', self._verdict(tone, duration=3.0)['error'])
        self.assertIn('output_path', self._verdict(tone, rendered='elsewhere.wav')['error'])


class ApplyGestureTest(SimpleTestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.backends, self.outputs = Path(tmp.name) / 'backends', Path(tmp.name) / 'outputs'
        self.backends.mkdir()
        self.outputs.mkdir()
        for name, path in (('backends_dir', self.backends), ('outputs_dir', self.outputs)):
            p = mock.patch.object(bp, name, return_value=path)
            p.start()
            self.addCleanup(p.stop)

    def _proposal(self, code=GOOD, module='img_onnx_backend'):
        f = self.outputs / 'backend_huggingface_Org_Img-ONNX_2026-09-29_12-00.json'
        f.write_text(json.dumps({'status': 'PENDING_HUMAN_VALIDATION', 'role': 'backend',
                                 'model_key': 'huggingface:Org/Img-ONNX', 'module': module,
                                 'engine': 'onnxruntime', 'contract': list(IMAGE),
                                 'code': code}), encoding='utf-8')
        # Le contrat doit être LISIBLE depuis le dossier simulé (lecture AST des méthodes).
        real = Path(bp.__file__).resolve().parents[1] / 'backends' / 'image_generation_base.py'
        (self.backends / 'image_generation_base.py').write_text(real.read_text(encoding='utf-8'),
                                                                 encoding='utf-8')
        return f.name

    def test_validating_writes_the_module_and_marks_the_proposal(self):
        name = self._proposal()
        self.assertEqual([name], [p['file'] for p in bp.pending()])
        res = bp.apply(name)
        self.assertTrue(res['applied'], res)
        self.assertEqual(GOOD, (self.backends / 'img_onnx_backend.py').read_text(encoding='utf-8'))
        self.assertEqual([], bp.pending())

    def test_the_checks_are_redone_at_writing_time(self):
        """Un fichier d'outputs/ modifié après le rôle ne passe pas pour autant."""
        name = self._proposal(code=GOOD.replace('ENGINE = "onnxruntime"', 'ENGINE = "x"'))
        res = bp.apply(name)
        self.assertFalse(res['applied'])
        self.assertFalse((self.backends / 'img_onnx_backend.py').exists())

    def test_an_existing_module_is_never_overwritten(self):
        (self.backends / 'img_onnx_backend.py').write_text('# existant\n', encoding='utf-8')
        res = bp.apply(self._proposal())
        self.assertFalse(res['applied'])
        self.assertEqual('# existant\n',
                         (self.backends / 'img_onnx_backend.py').read_text(encoding='utf-8'))

    def test_a_trial_that_failed_or_predates_the_trial_of_today_bars_the_validation(self):
        """Decision of Fabien, 2026-12-03 : a trial that RAN and FAILED refuses « Valider » ; one
        that could not run lets it through, said on the page. Lived that day : three proposals of
        one backend validated one after the other — the one left in place had passed the trial of
        BEFORE the cut and raised on a cut card, the one in between had a failed trial."""
        audio = ['audio_enhancement_base', 'AudioEnhancementBackend']
        cases = (
            ({'ran': True, 'ok': False, 'error': 'TypeError: x'}, audio, 'ÉCHOUÉ (TypeError: x)'),
            ({'ran': True, 'ok': True}, audio, "date d'avant"),
            ({'ran': True, 'ok': True, 'cut_seconds_out': 3.0}, audio, 'long_seconds_out absent'),
            ({'ran': True, 'ok': True, 'cut_seconds_out': 3.0, 'long_seconds_out': 60.0}, audio, ''),
            ({'ran': True, 'ok': True}, list(bp.DEFAULT_CONTRACT), ''),
            ({'ran': False, 'reason': 'pas de smoke pour le contrat'}, audio, ''),
            ({}, audio, ''),
        )
        for trial, contract, expected in cases:
            with self.subTest(trial=trial, contract=contract[1]):
                said = bp.trial_refusal({'smoke': trial, 'contract': contract})
                self.assertIn(expected, said) if expected else self.assertEqual('', said)
        self.assertEqual(set(bp.SMOKE_MARKS) - set(bp.SMOKES), set(),
                         'a mark is declared for a contract that has a trial')
        body = {'status': 'PENDING_HUMAN_VALIDATION', 'model_key': 'huggingface:Org/Img-ONNX',
                'module': 'img_onnx_backend', 'engine': 'onnxruntime', 'code': GOOD,
                'smoke': {'ran': True, 'ok': False, 'error': 'boom'}}
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            (out / 'backend_probe_2026-12-03_02-49.json').write_text(json.dumps(body),
                                                                    encoding='utf-8')
            with mock.patch.object(bp, 'outputs_dir', return_value=out), \
                    mock.patch.object(bp, 'backends_dir', return_value=out / 'backends'):
                refused = bp.refusals('backend_probe_2026-12-03_02-49.json')
                written = bp.apply('backend_probe_2026-12-03_02-49.json')
        self.assertEqual(1, len(refused), refused)
        self.assertIn('son essai a ÉCHOUÉ (boom)', refused[0])
        self.assertFalse(written['applied'], 'nothing is written past a failed trial')

    def test_a_proposal_deposited_again_replaces_the_one_that_waited(self):
        """2026-12-03 : the role replayed three times left three proposals of the same module in
        the queue, two of them known faulty. As for a manifest, the newest is THE proposal ; an
        older one is no longer shown, and « Valider » on it says why."""
        body = {'status': 'PENDING_HUMAN_VALIDATION', 'model_key': 'huggingface:Org/Img-ONNX',
                'module': 'img_onnx_backend', 'engine': 'onnxruntime', 'code': GOOD}
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            for stamp in ('2026-12-03_02-34', '2026-12-03_02-43'):
                (out / f'backend_probe_{stamp}.json').write_text(json.dumps(body), encoding='utf-8')
            (out / 'backend_other_2026-12-01_00-00.json').write_text(
                json.dumps(dict(body, module='other_backend')), encoding='utf-8')
            with mock.patch.object(bp, 'outputs_dir', return_value=out), \
                    mock.patch.object(bp, 'backends_dir', return_value=out / 'backends'):
                shown = [item['file'] for item in bp.pending()]
                older = bp.refusals('backend_probe_2026-12-03_02-34.json')
                newest = bp.refusals('backend_probe_2026-12-03_02-43.json')
        self.assertEqual(['backend_probe_2026-12-03_02-43.json',
                          'backend_other_2026-12-01_00-00.json'], shown)
        self.assertEqual(1, len(older), older)
        self.assertIn('backend_probe_2026-12-03_02-43.json', older[0])
        self.assertFalse([e for e in newest if 'plus récente' in e], newest)

    def test_a_proposal_older_than_the_validated_one_is_no_longer_proposed(self):
        """Fabien, 2026-12-03 : the right proposal validated, the one before it — failed trial —
        came up in its place in the queue. Older than the validated proposal of its module, a
        pending one is neither shown nor validated ; a NEWER one (a correction) still is."""
        body = {'status': 'PENDING_HUMAN_VALIDATION', 'model_key': 'huggingface:Org/Img-ONNX',
                'module': 'img_onnx_backend', 'engine': 'onnxruntime', 'code': GOOD}
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            (out / 'backends').mkdir()
            (out / 'backends' / 'img_onnx_backend.py').write_text(GOOD, encoding='utf-8')

            def write(stamp, **changes):
                (out / f'backend_probe_{stamp}.json').write_text(
                    json.dumps(dict(body, **changes)), encoding='utf-8')
            write('2026-12-03_12-08')
            write('2026-12-03_12-17', status='APPLIED')
            with mock.patch.object(bp, 'outputs_dir', return_value=out), \
                    mock.patch.object(bp, 'backends_dir', return_value=out / 'backends'):
                self.assertEqual([], bp.pending())
                refused = bp.refusals('backend_probe_2026-12-03_12-08.json')
                write('2026-12-03_12-30')
                shown = [item['file'] for item in bp.pending()]
        self.assertEqual(1, len(refused), refused)
        self.assertIn('plus ancienne que la proposition validée en place '
                      '(backend_probe_2026-12-03_12-17.json)', refused[0])
        self.assertEqual(['backend_probe_2026-12-03_12-30.json'], shown,
                         'counter-proof: a correction proposed AFTER the validation is shown')

    def test_the_most_recent_is_read_by_the_stamp_whatever_the_name_carries(self):
        """Second reading of 2026-12-03 : two validated proposals of the disk carry a suffix after
        their stamp (`…_2026-10-01_05-40_revue.json`) — read as « no stamp », the guard above was
        blind for their modules ; and « the most recent » was sorted by FILE NAME in two readings
        out of three, while two forms of name coexist for one family of keys."""
        self.assertEqual('2026-10-01_05-40', bp.written_at('backend_x_2026-10-01_05-40_revue.json'))
        self.assertEqual('2026-12-03_12-17', bp.written_at('backend_x_2026-12-03_12-17.json'))
        self.assertEqual('2026-12-03_12-17-09', bp.written_at('backend_x_2026-12-03_12-17-09.json'))
        self.assertEqual('', bp.written_at('backend_x.json'))
        body = {'model_key': 'huggingface:Org/Img-ONNX', 'module': 'img_onnx_backend',
                'engine': 'onnxruntime', 'code': GOOD}
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            (out / 'backends').mkdir()
            # The OLDER name sorts AFTER the newer one alphabetically (`zz…` > `aa…`).
            (out / 'backend_zz_2026-10-01_05-40_revue.json').write_text(
                json.dumps(dict(body, status='APPLIED', code=GOOD + '# old\n')), encoding='utf-8')
            (out / 'backend_aa_2026-12-03_12-17.json').write_text(
                json.dumps(dict(body, status='APPLIED')), encoding='utf-8')
            (out / 'backends' / 'img_onnx_backend.py').write_text(GOOD, encoding='utf-8')
            (out / 'backend_zz_2026-11-01_00-00.json').write_text(
                json.dumps(dict(body, status='PENDING_HUMAN_VALIDATION')), encoding='utf-8')
            with mock.patch.object(bp, 'outputs_dir', return_value=out), \
                    mock.patch.object(bp, 'backends_dir', return_value=out / 'backends'):
                self.assertEqual(GOOD, bp.applied('huggingface:Org/Img-ONNX')['code'])
                self.assertEqual('backend_aa_2026-12-03_12-17.json',
                                 bp.route_written('img_onnx_backend'))
                self.assertEqual([], bp.pending(), 'older than the validated one, by its STAMP')

    def test_only_a_waiting_proposal_is_validated_and_older_ones_do_not_stay_waiting(self):
        """`apply` did not look at the status : a replaced or rejected proposal, named by its
        file, went back over the validated one. And what waited for the same module, older than
        the validated proposal, stayed « waiting » on the disk — invisible, never rejectable."""
        body = {'status': 'PENDING_HUMAN_VALIDATION', 'model_key': 'huggingface:Org/Img-ONNX',
                'module': 'img_onnx_backend', 'engine': 'onnxruntime', 'contract': list(IMAGE),
                'code': GOOD}
        with tempfile.TemporaryDirectory() as root:
            out = Path(root)
            (out / 'backends').mkdir()
            contract = Path(bp.__file__).resolve().parents[1] / 'backends' / 'image_generation_base.py'
            (out / 'backends' / contract.name).write_bytes(contract.read_bytes())
            for stamp, status in (('2026-12-03_12-00', 'PENDING_HUMAN_VALIDATION'),
                                  ('2026-12-03_12-08', 'SUPERSEDED'),
                                  ('2026-12-03_12-17', 'PENDING_HUMAN_VALIDATION')):
                (out / f'backend_probe_{stamp}.json').write_text(
                    json.dumps(dict(body, status=status)), encoding='utf-8')
            with mock.patch.object(bp, 'outputs_dir', return_value=out), \
                    mock.patch.object(bp, 'backends_dir', return_value=out / 'backends'), \
                    mock.patch('wama.common.backends.manager.invalidate_engine_cache'):
                replaced = bp.apply('backend_probe_2026-12-03_12-08.json')
                done = bp.apply('backend_probe_2026-12-03_12-17.json')
                left = json.loads((out / 'backend_probe_2026-12-03_12-00.json')
                                  .read_text(encoding='utf-8'))
                again = bp.apply('backend_probe_2026-12-03_12-17.json')
        self.assertFalse(replaced['applied'])
        self.assertIn('proposition SUPERSEDED', replaced['errors'][0])
        self.assertTrue(done['applied'], done)
        self.assertEqual(('SUPERSEDED', 'backend_probe_2026-12-03_12-17.json'),
                         (left['status'], left['superseded_by']))
        self.assertFalse(again['applied'], 'a validated proposal is not validated twice')

    def test_the_route_replaces_the_backend_it_wrote_and_never_a_module_touched_by_hand(self):
        """2026-12-02 (Voice Isolator : a validated backend declared a distribution name, and the
        only way to correct it was to edit it by hand, outside every check) : a NEW validated
        proposal replaces the module the route itself wrote ; the proposal before says so. A
        module retouched since its validation is a human's work again : never overwritten."""
        first = bp.apply(self._proposal())
        self.assertEqual((True, ''), (first['applied'], first['replaced']))
        applied = self.outputs / 'backend_huggingface_Org_Img-ONNX_2026-09-29_12-00.json'
        corrected = GOOD.replace('display_name = "Img ONNX"', 'display_name = "Img ONNX, corrected"')
        second = self.outputs / 'backend_huggingface_Org_Img-ONNX_2026-12-02_09-00.json'
        second.write_text(json.dumps({**json.loads(applied.read_text(encoding='utf-8')),
                                      'status': 'PENDING_HUMAN_VALIDATION', 'code': corrected}),
                          encoding='utf-8')
        self.assertEqual(applied.name, bp.pending()[0]['replaces'], 'said BEFORE the decision')
        self.assertEqual([], bp.refusals(second.name))
        res = bp.apply(second.name)
        self.assertEqual((True, applied.name), (res['applied'], res['replaced']))
        self.assertIn('relancez', res['note'])
        self.assertEqual(corrected, (self.backends / 'img_onnx_backend.py').read_text(encoding='utf-8'))
        self.assertEqual(('SUPERSEDED', second.name),
                         tuple(json.loads(applied.read_text(encoding='utf-8'))[k]
                               for k in ('status', 'superseded_by')))
        # Contre-épreuve : retouché à la main depuis, il n'est plus « ce que la route a écrit ».
        (self.backends / 'img_onnx_backend.py').write_text(corrected + '\n# a hand edit\n',
                                                          encoding='utf-8')
        third = self.outputs / 'backend_huggingface_Org_Img-ONNX_2026-12-02_10-00.json'
        third.write_text(json.dumps({**json.loads(second.read_text(encoding='utf-8')),
                                     'status': 'PENDING_HUMAN_VALIDATION', 'code': GOOD}),
                         encoding='utf-8')
        self.assertIsNone(bp.route_written('img_onnx_backend'))
        self.assertFalse(bp.apply(third.name)['applied'])
        self.assertIn('a hand edit', (self.backends / 'img_onnx_backend.py').read_text(encoding='utf-8'))

    def test_a_module_name_or_a_path_outside_outputs_is_refused(self):
        self.assertFalse(bp.apply(self._proposal(module='../../evil'))['applied'])
        with self.assertRaises(FileNotFoundError):
            bp.apply('../../settings.py')

    def test_rejecting_writes_nothing_in_the_package(self):
        name = self._proposal()
        self.assertTrue(bp.reject(name))
        self.assertFalse((self.backends / 'img_onnx_backend.py').exists())
        self.assertEqual([], bp.pending())


class ComponentPathsTest(TestCase):
    """La brique que tout backend généré appelle : une CLÉ → les fichiers de ses composants
    DÉCLARÉS, dans la révision que désigne `refs/main`. Un manque se DIT, avec son rôle."""

    def setUp(self):
        from wama.model_manager.models import AIModel
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / 'models--Org--Img-ONNX'
        for rev in ('old', 'pinned'):
            (self.repo / 'snapshots' / rev / 'dit').mkdir(parents=True)
            (self.repo / 'snapshots' / rev / 'dit' / 'model.onnx').write_bytes(b'x')
        (self.repo / 'refs').mkdir()
        (self.repo / 'refs' / 'main').write_text('pinned\n', encoding='utf-8')
        self.row = AIModel.objects.create(
            model_key='huggingface:Org/Img-ONNX', name='Img', model_type='diffusion',
            source='huggingface', is_downloaded=True, local_path=str(self.repo),
            composition={'components': [{'role': 'dit', 'pattern': 'dit/model.onnx',
                                         'format': 'onnx'}],
                         'runtime': {'engine': 'onnxruntime'}})

    def test_the_declared_component_is_found_in_the_pinned_revision(self):
        from wama.common.utils.model_components import component_paths
        paths = component_paths('huggingface:Org/Img-ONNX')
        self.assertEqual(self.repo / 'snapshots' / 'pinned' / 'dit' / 'model.onnx', paths['dit'])

    def test_a_missing_component_or_anatomy_is_said_with_its_role(self):
        from wama.common.utils.model_components import ComponentsUnavailable, component_paths
        self.row.composition = {'components': [{'role': 'vae', 'pattern': 'vae/*.onnx'}]}
        self.row.save()
        with self.assertRaisesRegex(ComponentsUnavailable, 'vae'):
            component_paths('huggingface:Org/Img-ONNX')
        self.row.composition = {}
        self.row.save()
        with self.assertRaisesRegex(ComponentsUnavailable, 'anatomie'):
            component_paths('huggingface:Org/Img-ONNX')

    def test_a_sibling_repo_is_given_with_the_cache_dir_of_the_model(self):
        """Un dépôt FRÈRE (YuE2 → son VAE) : son identifiant et le cache_dir du modèle principal,
        pour qu'il arrive À CÔTÉ de lui ; component_paths, lui, ne le rend pas (aucun motif)."""
        from wama.common.utils.model_components import component_paths, component_repos
        self.row.composition = {'components': [{'role': 'dit', 'pattern': 'dit/model.onnx'},
                                               {'role': 'vae', 'repo': 'Org/Img-Vae'}],
                                'runtime': {'engine': 'onnxruntime'}}
        self.row.save()
        self.assertEqual({'vae': ('Org/Img-Vae', self.repo.parent)},
                         component_repos('huggingface:Org/Img-ONNX'))
        self.assertNotIn('vae', component_paths('huggingface:Org/Img-ONNX'))


class OnnxProvidersTest(SimpleTestCase):

    def test_cpu_only_never_offers_a_gpu_and_cpu_is_always_the_fallback(self):
        """La carte est demandée sous le plafond du processus (`gpu_mem_limit`, 2026-12-22) : celui
        de PyTorch ne borne pas onnxruntime, qui au-delà déborderait en RAM hôte sous WSL2."""
        from wama.common.services import resource_governor as gov
        from wama.common.utils.onnx_utils import onnx_providers
        self.assertEqual(['CPUExecutionProvider'], onnx_providers(cpu_only=True))
        with mock.patch('onnxruntime.get_available_providers',
                        return_value=['CUDAExecutionProvider', 'CPUExecutionProvider']), \
                mock.patch.object(gov, 'process_cap_bytes', return_value=12345):
            self.assertEqual([('CUDAExecutionProvider', {'device_id': 0, 'gpu_mem_limit': 12345}),
                              'CPUExecutionProvider'], onnx_providers())
        with mock.patch('onnxruntime.get_available_providers',
                        return_value=['CUDAExecutionProvider', 'CPUExecutionProvider']), \
                mock.patch.object(gov, 'process_cap_bytes', return_value=None):
            self.assertEqual([('CUDAExecutionProvider', {'device_id': 0}), 'CPUExecutionProvider'],
                             onnx_providers())
