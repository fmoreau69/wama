"""La résolution écarte un backend dont le CONTRAT ne correspond pas à la tâche (2026-09-29).

LE DÉFAUT MESURÉ. Le manifeste de Supra2-IMG-ONNX (texte→image, moteur `onnxruntime`) appliqué
avant son backend, le modèle se retrouvait routé vers `AIUpscaler` : seul backend `onnxruntime`,
sans liste de modèles, il gagnait par la règle « un seul backend déclare ce moteur → c'est lui ».
Un moteur de niveau bibliothèque ne suffit pas à choisir.

CE QUE CES GARDES TIENNENT :
  1. avec la tâche, un backend hors contrat LIANT est écarté (contre-épreuve : sans elle, choisi) ;
  2. un contrat NON liant (`detect`) ne refuse rien — Table Transformer dérive du contrat commun ;
  3. le cas réel : Supra2-IMG-ONNX va à son backend, écrit par le rôle et validé par Fabien.
  4. (2026-09-30) sous un contrat LIANT, le candidat unique qui DÉCLARE sa liste ne sert que
     ses modèles — FrWhisper n'est plus confié à Qwen3-ASR — et le select le GRISE avec la
     raison au lieu de le proposer ; hors contrat liant, rien ne change.
Aucun import de backend : la résolution est statique.
"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from wama.common.backends.manager import backend_missing, invalidate_engine_cache
from wama.common.services.backend_inventory import (
    TASK_CONTRACTS, resolvable_entries, resolve_entry,
)


def _spy_work_dirs(test) -> list:
    """`[(préfixe, dossier)]` de chaque dossier de travail commun (`work_dir`) ouvert pendant le
    test — pour prouver qu'il a servi, qu'il n'est pas à côté de la sortie et qu'il est retiré."""
    from contextlib import contextmanager
    from unittest import mock

    from wama.common.utils import work_dir as module
    made, real = [], module.work_dir

    @contextmanager
    def spy(prefix='wama_work'):
        with real(prefix) as path:
            made.append((prefix, str(path)))
            yield path
    patcher = mock.patch.object(module, 'work_dir', spy)
    patcher.start()
    test.addCleanup(patcher.stop)
    return made


class ContractRoutingTest(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.entries = resolvable_entries()

    def test_an_upscaler_does_not_run_a_text_to_image_model(self):
        upscaler = [e for e in self.entries
                    if e.engine == 'onnxruntime' and e.module.endswith('ai_upscaler')]
        self.assertEqual(1, len(upscaler))
        self.assertIs(upscaler[0], resolve_entry('onnxruntime', 'Org/Img', upscaler),
                      "contre-épreuve : sans la tâche, le seul backend du moteur est choisi")
        self.assertIsNone(resolve_entry('onnxruntime', 'Org/Img', upscaler, task='text-to-image'))

    def test_a_non_binding_contract_rejects_nothing(self):
        self.assertFalse(TASK_CONTRACTS['detect'][2])
        chosen = resolve_entry('transformers', 'microsoft/table-transformer-detection',
                               self.entries, task='detect')
        self.assertIsNotNone(chosen)
        self.assertIn('table_transformer', chosen.module)

    def test_supra2_goes_to_the_backend_written_for_it(self):
        chosen = resolve_entry('onnxruntime', 'Bartholomheow/Supra2-IMG-ONNX', self.entries,
                               task='text-to-image')
        self.assertIsNotNone(chosen)
        self.assertTrue(chosen.module.endswith('supra2_img_onnx_backend'), chosen.module)


class DeclaredModelListTest(SimpleTestCase):
    """`QwenASRBackend` was the only transcription backend of the `transformers` engine: rule 1
    handed it FrWhisper and LinTO, two models installed « weights only » that it cannot load.
    Since 2026-10-01 FrWhisper has its own backend (`tests_validated_asr_backends`) — the unlisted
    model here is therefore a made-up one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.entries = resolvable_entries()

    def _chosen(self, model_id, task='transcription'):
        chosen = resolve_entry('transformers', model_id, self.entries, task=task)
        return chosen.name if chosen else None

    def test_a_listed_model_still_reaches_the_single_candidate(self):
        self.assertEqual('QwenASRBackend', self._chosen('qwen3-asr-1.7b'))

    def test_an_unlisted_model_is_not_handed_to_the_single_candidate(self):
        self.assertIsNone(self._chosen('org/unlisted-asr'))

    def test_the_select_greys_it_with_the_reason_and_keeps_the_listed_one(self):
        invalidate_engine_cache()

        def row(key, task='transcription'):
            return SimpleNamespace(model_key=key, capabilities={'task': task},
                                   composition={'runtime': {'engine': 'transformers'}},
                                   source='huggingface', is_proposed=False, execution='local')
        self.assertIn('aucun backend de transcription',
                      backend_missing(row('huggingface:org/unlisted-asr')) or '')
        self.assertIsNone(backend_missing(row('transcriber:qwen3-asr-1.7b')))
        # Hors contrat liant, le verdict reste permissif (rien ne change pour `detect`).
        self.assertIsNone(backend_missing(row('huggingface:org/unlisted', task='detect')))


class MusicContractIsBindingTest(SimpleTestCase):
    """2026-10-05 — `text-to-music` was NOT binding: ACE-Step (engine `transformers`, no music
    backend) passed for executable, offered without greying and DRAWABLE by « auto », then failed
    at launch. Binding, it is said unlaunchable; the five served music models keep their backend."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.entries = resolvable_entries()

    def _row(self, key, engine):
        return SimpleNamespace(model_key=key, capabilities={'task': 'text-to-music'},
                               composition={'runtime': {'engine': engine}},
                               source=key.split(':', 1)[0], is_proposed=False, execution='local')

    def test_a_music_model_no_backend_serves_is_said_unlaunchable(self):
        invalidate_engine_cache()
        self.assertTrue(TASK_CONTRACTS['text-to-music'][2])
        self.assertIn('aucun backend de text-to-music',
                      backend_missing(self._row('huggingface:ACE-Step/Ace-Step1.5', 'transformers'))
                      or '')

    def test_the_served_music_models_keep_their_backend(self):
        for engine, model_id, module in (('audiocraft', 'musicgen-small', 'audiocraft_backend'),
                                         ('yue', 'm-a-p/YuE2-3B', 'yue2_3b_backend')):
            with self.subTest(engine=engine):
                chosen = resolve_entry(engine, model_id, self.entries, task='text-to-music')
                self.assertIsNotNone(chosen)
                self.assertTrue(chosen.module.endswith(module), chosen.module)


class AudioRestorationGoesThroughTheModelTest(SimpleTestCase):
    """2026-12-02 (Fabien : « il ne doit pas y avoir de moteurs écrits en dur. Les modèles
    connaissent leurs moteurs et les apps tirent les modèles ») : the audio restoration was the
    last launch that did not go through the model — two engines written in the dispatcher
    (« deepfilternet », else Resemble), so a third `audio-enhance` model chosen in the select would
    have been run BY RESEMBLE under its name. The task has its contract, and ONE door by the key."""

    def test_the_task_has_a_contract_whose_work_method_takes_the_port(self):
        from wama.common.backends.audio_enhancement_base import AudioEnhancementBackend
        from wama.common.backends.manager import _work_method, work_method_accepts
        from wama.common.services.backend_inventory import TASK_CONTRACTS
        module, name, _binding = TASK_CONTRACTS['audio-enhance']
        self.assertEqual(('audio_enhancement_base', 'AudioEnhancementBackend'), (module, name))
        self.assertEqual('enhance', _work_method(AudioEnhancementBackend))
        self.assertTrue(work_method_accepts(AudioEnhancementBackend, 'work_audio'),
                        'the port the models of the task declare arrives under its name')

    def test_every_engine_of_the_task_is_a_backend_of_the_contract(self):
        """Read from the inventory : whatever declares an engine in the module of the two
        historical engines derives the contract — no class left on the bare common contract."""
        from wama.common.backends import audio_enhancer
        from wama.common.backends.audio_enhancement_base import AudioEnhancementBackend
        engines = [klass for klass in vars(audio_enhancer).values()
                   if isinstance(klass, type) and getattr(klass, 'ENGINE', None)
                   and klass.__module__ == audio_enhancer.__name__]
        self.assertGreaterEqual(len(engines), 2)
        for klass in engines:
            with self.subTest(engine=klass.ENGINE):
                self.assertTrue(issubclass(klass, AudioEnhancementBackend))

    def test_the_door_loads_the_model_before_the_work_as_the_trial_does(self):
        """2026-12-03 (Voice Isolator) : the two historical engines load themselves inside
        `enhance`, so the door never called `load()` — a backend written to the contract passed
        its trial (which loads) and would have raised « not loaded » on the first card. The door
        loads with the identifier `SUPPORTED_MODELS` names ; a load that renders nothing is said."""
        from unittest import mock

        from wama.common.backends import audio_enhancement_base as base

        class Probe(base.AudioEnhancementBackend):
            ENGINE = 'probe'

            def __init__(self, renders=True):
                self.loads, self.ready, self.renders = [], False, renders

            def load(self, model=None):
                self.loads.append(model)
                self.ready = bool(self.renders)
                return self.renders

            def unload(self):
                self.ready = False

            @property
            def is_loaded(self):
                return self.ready

            def enhance(self, work_audio, output_path, progress_callback=None, kept=None):
                if not self.ready:
                    raise RuntimeError('not loaded')
                return output_path

        probe = Probe()
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        return_value=probe):
            self.assertEqual('out.wav', base.restore_audio('source:Org/Some-Model', 'in.wav', 'out.wav'))
            base.restore_audio('source:Org/Some-Model', 'in.wav', 'out.wav')
        self.assertEqual(['Org/Some-Model'], probe.loads, 'loaded once, by the model identifier')
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        return_value=Probe(renders=None)):
            with self.assertRaisesRegex(RuntimeError, r'load\(\) a rendu None'):
                base.restore_audio('source:Org/Some-Model', 'in.wav', 'out.wav')

    def test_the_contract_reads_the_input_the_card_uses_cut_or_not(self):
        """One gesture for both cases, by the common bricks : the role wrote, run after run, the
        cut brick called without a cut and an array taken for a tensor (2026-12-03)."""
        from unittest import mock

        import numpy as np

        from wama.common.backends.audio_enhancement_base import AudioEnhancementBackend
        whole, cut = np.zeros(8, dtype='float32'), np.ones((1, 3), dtype='float32')
        with mock.patch('wama.common.utils.audio_decode.decode_audio_at',
                        return_value=(whole, 48000)) as at, \
                mock.patch('wama.common.utils.audio_decode.decode_kept', return_value=cut) as kept:
            self.assertIs(whole, AudioEnhancementBackend.read_input('in.wav', 48000))
            self.assertIs(whole, AudioEnhancementBackend.read_input('in.wav', 48000, []))
            under_cut = AudioEnhancementBackend.read_input('in.wav', 48000, [[1.0, 2.0]])
        self.assertEqual((3,), under_cut.shape, 'mono, one dimension, in both cases')
        self.assertEqual(2, at.call_count)
        kept.assert_called_once_with('in.wav', 48000, [[1.0, 2.0]], channels=1)

    def test_the_common_reader_reads_the_pointers_of_a_cut_or_the_whole_file(self):
        """`audio_decode.decode_used` (2026-12-21, Fabien : « des pointages temporels virtuels, pas
        de coupes numériques de fichier ») : under a cut, the kept ranges decoded in memory, mono or
        with the channels of the source ; without, the whole file. No file is written."""
        from unittest import mock

        import numpy as np

        from wama.common.utils import audio_decode
        whole, cut = np.zeros(8, dtype='float32'), np.ones((2, 3), dtype='float32')
        with mock.patch.object(audio_decode, 'decode_audio_at', return_value=(whole, 22050)) as at, \
                mock.patch.object(audio_decode, 'decode_audio', return_value=(whole, 44100)) as full, \
                mock.patch.object(audio_decode, 'decode_kept', return_value=cut) as kept, \
                mock.patch.object(audio_decode, 'native_audio', return_value=(44100, 2)), \
                mock.patch.object(audio_decode, 'write_kept',
                                  side_effect=AssertionError('no digital cut of the file')):
            read = [audio_decode.decode_used('in.wav', 22050),
                    audio_decode.decode_used('in.wav', 22050, [], mono=False),
                    audio_decode.decode_used('in.wav', 22050, [[1.0, 2.0]]),
                    audio_decode.decode_used('in.wav', 22050, [[1.0, 2.0]], mono=False)]
        self.assertEqual([22050, 44100, 22050, 22050], [rate for _samples, rate in read],
                         'the rate returned is the one of the samples')
        self.assertIs(whole, read[0][0])
        self.assertIs(whole, read[1][0])
        self.assertEqual((3,), read[2][0].shape, 'mono : one dimension')
        self.assertIs(cut, read[3][0])
        at.assert_called_once_with('in.wav', 22050)
        full.assert_called_once_with('in.wav', target_sr=22050, mono=False)
        self.assertEqual([mock.call('in.wav', 22050, [[1.0, 2.0]], channels=1),
                          mock.call('in.wav', 22050, [[1.0, 2.0]], channels=2)], kept.call_args_list)

    def test_every_engine_of_a_contract_that_hands_the_cut_takes_its_pointers(self):
        """Generic, on the declarations (`TASK_CONTRACTS`) : when a task contract's method takes
        `kept` — the cut of the card, in pointers on the source (`ROUTE §10.7.14 ⑱`) — every engine
        of that contract takes it too, in the same method. A caller hands it only under a cut ; an
        engine without it would fail exactly there, on the extracted card (#3199, 2026-12-21)."""
        import ast
        import importlib
        import inspect
        from pathlib import Path

        from wama.common.services.backend_inventory import TASK_CONTRACTS, contract_engines
        package = Path(importlib.import_module('wama.common.backends').__file__).parent
        checked = 0
        for task, (module, class_name, _binding) in TASK_CONTRACTS.items():
            base = getattr(importlib.import_module(f'wama.common.backends.{module}'), class_name)
            methods = {name for name, member in vars(base).items()
                       if callable(member) and getattr(member, '__isabstractmethod__', False)
                       and 'kept' in inspect.signature(member).parameters}
            for engine, (engine_module, engine_class) in contract_engines(task).items():
                tree = ast.parse((package / f"{engine_module.rsplit('.', 1)[-1]}.py")
                                 .read_text(encoding='utf-8'))
                for node in ast.walk(tree):
                    if not (isinstance(node, ast.ClassDef) and node.name == engine_class):
                        continue
                    for method in node.body:
                        if isinstance(method, ast.FunctionDef) and method.name in methods:
                            taken = {a.arg for a in method.args.args + method.args.kwonlyargs}
                            with self.subTest(task=task, engine=engine, method=method.name):
                                checked += 1
                                self.assertTrue('kept' in taken or method.args.kwarg,
                                                f'{engine_class}.{method.name} does not take the cut')
        self.assertGreaterEqual(checked, 6, 'the separation, score, midi, music and restoration '
                                            'engines are read')

    def test_the_door_reaches_the_engine_by_the_key_and_hands_it_only_what_it_names(self):
        from unittest import mock

        from wama.common.backends import audio_enhancement_base as base

        class Probe(base.AudioEnhancementBackend):
            ENGINE = 'probe'
            seen = None

            def load(self, model=None):
                return True

            def unload(self):
                return None

            @property
            def is_loaded(self):
                return True

            def enhance(self, work_audio, output_path, progress_callback=None, kept=None,
                        quality=64):
                type(self).seen = {'work_audio': work_audio, 'output_path': output_path,
                                   'kept': kept, 'quality': quality}
                return output_path

        asked = []
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        side_effect=lambda key, user=None: asked.append(key) or Probe()):
            out = base.restore_audio('source:some-model', 'in.wav', 'out.wav', kept=[(0, 1)],
                                     mono=True, mode='both', quality=128)
        self.assertEqual((['source:some-model'], 'out.wav'), (asked, out))
        self.assertEqual({'work_audio': 'in.wav', 'output_path': 'out.wav', 'kept': [(0, 1)],
                          'quality': 128}, Probe.seen,
                         'settings the engine does not name stay out ; `mono` is the door\'s own')

    def test_the_restored_sound_keeps_the_channels_of_its_source(self):
        """2026-12-14 (Fabien : « on ne transforme pas un fichier stéréo en fichier mono […] on
        améliore en gardant les propriétés de la source ») : the models of the task work in mono,
        and Resemble Enhance, the voice isolator and DeepFilterNet past 10 min handed back ONE
        channel. The door gives the engine one channel at a time and rebuilds the source's
        channels — two different channels stay two different channels, in their order ; the
        caller that wants mono (the transcriber's working file) gets the mix, once."""
        import os
        import subprocess
        import tempfile
        from unittest import mock

        import numpy as np
        import soundfile as sf

        from wama.common.backends import audio_enhancement_base as base
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe

        class HalfEngine(base.AudioEnhancementBackend):
            """Works at ITS rate (48 kHz, like DeepFilterNet), writes its input at half level in
            floats — and records how many channels it was handed."""
            ENGINE = 'probe'
            handed = []

            def load(self, model=None):
                return True

            def unload(self):
                return None

            @property
            def is_loaded(self):
                return True

            def enhance(self, work_audio, output_path, progress_callback=None, kept=None):
                type(self).handed.append(sf.info(work_audio).channels)
                data = self.read_input(work_audio, 48000, kept)
                sf.write(output_path, data * 0.5, 48000, subtype='FLOAT')
                return output_path

        made = _spy_work_dirs(self)
        with tempfile.TemporaryDirectory() as folder:
            rate, t = 44100, np.arange(44100) / 44100
            left, right = 0.4 * np.sin(2 * np.pi * 440 * t), 0.4 * np.sin(2 * np.pi * 1320 * t)
            source = os.path.join(folder, 'source.wav')
            # Through ffmpeg into a compressed file as well : the split must read what WAMA reads.
            sf.write(source, np.stack([left, right], axis=1).astype('float32'), rate)
            compressed = os.path.join(folder, 'source.m4a')
            subprocess.run([get_ffmpeg_exe(), '-nostdin', '-y', '-v', 'error', '-i', source,
                            '-c:a', 'aac', '-b:a', '256k', compressed], check=True)
            with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                            return_value=HalfEngine()):
                for name in ('source.wav', 'source.m4a'):
                    with self.subTest(source=name):
                        HalfEngine.handed = []
                        out = os.path.join(folder, f'out_{name}.wav')
                        base.restore_audio('source:some-model', os.path.join(folder, name), out)
                        got, got_rate = sf.read(out, dtype='float32', always_2d=True)
                        self.assertEqual([1, 1], HalfEngine.handed, 'one channel at a time')
                        self.assertEqual((2, rate), (got.shape[1], got_rate),
                                         "the source's channels AND rate, not the engine's 48 kHz")
                        self.assertEqual('PCM_16', sf.info(out).subtype,
                                         "the source's 16 bits ; a lossy source : the usual 16")
                        n = min(len(got), len(t)) - 4096
                        for index, wave in enumerate((left, right)):
                            lag = 2048          # an encoder may shift ; compare by correlation
                            corr = np.corrcoef(got[lag:n, index], 0.5 * wave[lag:n])[0, 1]
                            other = np.corrcoef(got[lag:n, index], (right, left)[index][lag:n])[0, 1]
                            if name == 'source.wav':
                                # 44.1 → 48 → 44.1 kHz : the same sine, sample for sample — a
                                # resampling changes neither pitch nor duration.
                                self.assertGreater(corr, 0.999, f'channel {index} is ITS channel')
                            self.assertLess(abs(other), 0.1, f'channel {index} is not the other')
                HalfEngine.handed = []
                mixed = os.path.join(folder, 'mixed.wav')
                base.restore_audio('source:some-model', source, mixed, mono=True)
                self.assertEqual([1], HalfEngine.handed, 'mono asked : the mix, once')
                self.assertEqual(1, sf.info(mixed).channels)
                HalfEngine.handed = []
                one = os.path.join(folder, 'one.wav')
                sf.write(one, left.astype('float32'), rate)
                base.restore_audio('source:some-model', one, os.path.join(folder, 'one_out.wav'))
                self.assertEqual([1], HalfEngine.handed, 'a mono source is read as it is')
                self.assertEqual(rate, sf.info(os.path.join(folder, 'one_out.wav')).samplerate)
                deep = os.path.join(folder, 'deep.wav')
                sf.write(deep, np.stack([left, right], axis=1).astype('float32'), rate,
                         subtype='PCM_24')
                base.restore_audio('source:some-model', deep, os.path.join(folder, 'deep_out.wav'))
                self.assertEqual('PCM_24', sf.info(os.path.join(folder, 'deep_out.wav')).subtype,
                                 'a 24-bit source stays 24-bit')
                # A 16 kHz file : a denoiser gives it back at 16 kHz ; an engine that WIDENS the band
                # keeps its own rate — the rebuilt highs (above 8 kHz) would not fit in 16 kHz.
                narrow = os.path.join(folder, 'narrow.wav')
                sf.write(narrow, left[:16000].astype('float32'), 16000)
                base.restore_audio('source:some-model', narrow, os.path.join(folder, 'n1.wav'))
                self.assertEqual(16000, sf.info(os.path.join(folder, 'n1.wav')).samplerate)

            class WideningEngine(HalfEngine):
                def extends_bandwidth(self, **settings):
                    return True

            with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                            return_value=WideningEngine()):
                base.restore_audio('source:some-model', narrow, os.path.join(folder, 'n2.wav'))
                self.assertEqual(48000, sf.info(os.path.join(folder, 'n2.wav')).samplerate)
                base.restore_audio('source:some-model', source, os.path.join(folder, 'w.wav'))
                self.assertEqual(rate, sf.info(os.path.join(folder, 'w.wav')).samplerate,
                                 'a source already above the band : its own rate')
            # 2026-12-21 : the channels are READ copies, in the common work folder — never beside
            # the output (an app's folder, under `media/`) — removed at the end of the block.
            channels = [path for prefix, path in made if prefix == 'wama_channels']
            self.assertTrue(channels, 'the channels are split in the common work folder')
            self.assertEqual([], [p for p in channels if os.path.exists(p) or p.startswith(folder)],
                             'the working folder is removed, and never beside the output')

    def test_an_engine_with_a_window_never_gets_more_and_the_sound_is_rebuilt(self):
        """2026-12-16 (Fabien chose the door) : MossFormer2_SE_48K decoded a 90 s card in one
        block and filled the 24 GB of the GPU. An engine that declares the duration it takes in one
        block (`WINDOW_SECONDS`) gets windows no longer than that, overlapping ; the door rebuilds
        ONE sound of the input's length — the cut first, then the windows. An engine that declares
        nothing gets the whole file, as before."""
        import os
        import tempfile
        from unittest import mock

        import numpy as np
        import soundfile as sf

        from wama.common.backends import audio_enhancement_base as base

        class WindowedEngine(base.AudioEnhancementBackend):
            """Works at 48 kHz, writes its input at half level — and records the durations."""
            ENGINE = 'probe'
            WINDOW_SECONDS = 2.0
            handed = []

            def load(self, model=None):
                return True

            def unload(self):
                return None

            @property
            def is_loaded(self):
                return True

            def enhance(self, work_audio, output_path, progress_callback=None, kept=None):
                data = self.read_input(work_audio, 48000, kept)
                type(self).handed.append((round(len(data) / 48000, 3), kept))
                if progress_callback:
                    progress_callback(100)
                sf.write(output_path, data * 0.5, 48000, subtype='FLOAT')
                return output_path

        class WholeEngine(WindowedEngine):
            WINDOW_SECONDS = None
            handed = []

        made = _spy_work_dirs(self)
        with tempfile.TemporaryDirectory() as folder:
            rate = 44100
            t = np.arange(int(7 * rate)) / rate
            wave = (0.4 * np.sin(2 * np.pi * 330 * t)).astype('float32')
            source = os.path.join(folder, 'long.wav')
            sf.write(source, wave, rate)
            progress = []
            with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                            return_value=WindowedEngine()):
                out = os.path.join(folder, 'out.wav')
                base.restore_audio('source:some-model', source, out, progress_callback=progress.append)
                got, got_rate = sf.read(out, dtype='float32')
                handed = list(WindowedEngine.handed)
                WindowedEngine.handed = []
                cut = os.path.join(folder, 'cut.wav')
                base.restore_audio('source:some-model', source, cut, kept=[[1.0, 6.0]])
                cut_handed = list(WindowedEngine.handed)
                # Below the 16-bit step (3e-5) : the cut written for the windows keeps the floats.
                quiet = os.path.join(folder, 'quiet.wav')
                sf.write(quiet, wave * 2.5e-5, rate, subtype='FLOAT')
                quiet_cut = os.path.join(folder, 'quiet_cut.wav')
                base.restore_audio('source:some-model', quiet, quiet_cut, kept=[[1.0, 6.0]])
                quiet_got, _ = sf.read(quiet_cut, dtype='float32')
            with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                            return_value=WholeEngine()):
                base.restore_audio('source:some-model', source, os.path.join(folder, 'whole.wav'))
            windows = [path for prefix, path in made if prefix == 'wama_windows']
            leftovers = [p for p in windows if os.path.exists(p) or p.startswith(folder)]
            cut_seconds = sf.info(cut).duration
        self.assertGreater(len(handed), 3, handed)
        self.assertTrue(all(seconds <= 2.0 + 1e-3 for seconds, _ in handed), handed)
        self.assertTrue(all(kept is None for _, kept in handed + cut_handed),
                        'the cut is written first : a window goes without one')
        self.assertEqual(rate, got_rate)
        self.assertAlmostEqual(7.0, len(got) / rate, delta=0.02)
        n = min(len(got), len(wave)) - 2048
        # The overlaps fade between two renderings of the same signal : the sine comes back whole.
        self.assertLess(float(np.abs(got[2048:n] - 0.5 * wave[2048:n]).max()), 0.02)
        self.assertAlmostEqual(5.0, cut_seconds, delta=0.02)
        self.assertTrue(all(seconds <= 2.0 + 1e-3 for seconds, _ in cut_handed), cut_handed)
        # The windows run to the REAL end of the sound : a duration the probe cannot read, or reads
        # too long (a VBR MP3 without header), never hands the engine the whole sound in one block
        # nor an empty window — revérification of 2026-12-16.
        from wama.common.utils import audio_decode
        for probed in (None, 9.5, 7.0):
            with tempfile.TemporaryDirectory() as folder:
                source = os.path.join(folder, 'long.wav')
                sf.write(source, wave, rate, subtype='FLOAT')
                lengths = []

                def identity(piece, dest, step, lengths=lengths):
                    data, piece_rate = sf.read(piece, dtype='float32')
                    lengths.append(len(data) / piece_rate)
                    sf.write(dest, data, piece_rate, subtype='FLOAT')
                with mock.patch.object(audio_decode, 'probe_duration_seconds', return_value=probed):
                    out = audio_decode.per_window(source, os.path.join(folder, 'out.wav'), folder,
                                                  2.0, identity)
                rebuilt, _ = sf.read(out, dtype='float32')
            self.assertTrue(lengths and all(0 < s <= 2.0 + 1e-3 for s in lengths), (probed, lengths))
            self.assertEqual(len(wave), len(rebuilt), probed)
            self.assertLess(float(np.abs(rebuilt - wave).max()), 1e-5, probed)
            if probed == 7.0:
                # The duration known, the windows are EQUAL — no last window left with the rest
                # (1 s here ; 2 s of 240 s with DeepFilterNet, where a recurrent model restarted cold
                # strays from the one-block rendering — revérification of 2026-12-16).
                self.assertEqual(5, len(lengths), lengths)
                self.assertLess(max(lengths) - min(lengths), 3 / rate, lengths)
        start, n = rate, min(len(quiet_got), 5 * rate) - 2048
        expected = 0.5 * 2.5e-5 * wave[start + 2048:start + n]
        self.assertLess(float(np.abs(quiet_got[2048:n] - expected).max()), 2e-6,
                        'the cut is not requantized to 16 bits on its way to the windows')
        self.assertEqual([(7.0, None)], WholeEngine.handed, 'no window declared : the whole file')
        self.assertEqual(100, progress[-1])
        self.assertEqual(sorted(progress), progress, 'the progress only goes forward')
        self.assertTrue(windows, 'the windows are written in the common work folder')
        self.assertEqual([], leftovers, 'the working folder is removed, and never beside the output')

    def test_a_key_nothing_serves_is_refused_never_handed_to_another_engine(self):
        from unittest import mock

        from wama.common.backends import audio_enhancement_base as base
        from wama.common.backends.manager import ModelNotServed
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=None):
            with self.assertRaises(ModelNotServed):
                base.restore_audio('source:unknown-model', 'in.wav', 'out.wav')

    def test_no_caller_names_an_engine_any_more(self):
        """The two names of the old dispatcher are GONE (2026-12-03), and nothing names them — by
        AST, in every world, the TWINS included : left out of this guard on 2026-12-02, three of
        them (`enhancer_01`, `converter_01`, `transcriber_01`) still called both through their
        copied glue, which kept the names alive past the relaunch. A twin follows its source
        (`app_sandbox substitute <twin> utils | backends | nightly | management`)."""
        import ast
        import os
        from pathlib import Path

        import wama
        root = Path(wama.__file__).resolve().parent.parent
        gone = {'run_audio_enhancement', 'get_deepfilternet_backend'}
        found = []
        for world in ('wama', 'wama_lab', 'wama_data'):
            for folder, folders, files in os.walk(root / world):
                folders[:] = [d for d in folders if d not in ('__pycache__', 'vendor', 'migrations')]
                for name in files:
                    path = Path(folder) / name
                    rel = path.relative_to(root).as_posix()
                    if not name.endswith('.py') or name.startswith('tests'):
                        continue
                    try:
                        tree = ast.parse(path.read_text(encoding='utf-8'))
                    except (OSError, SyntaxError, ValueError):
                        continue
                    for node in ast.walk(tree):
                        names = ([a.name for a in node.names] if isinstance(node, ast.ImportFrom)
                                 else [node.attr] if isinstance(node, ast.Attribute)
                                 else [node.id] if isinstance(node, ast.Name) else [])
                        found += [(rel, node.lineno, n) for n in names if n in gone]
        self.assertEqual([], found)
        from wama.common.backends import audio_enhancer
        self.assertFalse(gone & set(vars(audio_enhancer)), 'the transition names are removed')


class NoEngineNamedInADispatchTest(SimpleTestCase):
    """Fabien, 2026-12-02 : « il ne doit pas y avoir de moteurs écrits en dur. Les modèles
    connaissent leurs moteurs et les apps tirent les modèles ». The audio restoration chose
    between two engines by an `if engine == "deepfilternet"` in the substrate, behind a route the
    conformity grid saw as declared and read (`backend_routes`) — a per-app criterion cannot see
    what a route calls. This guard reads the CODE of the three worlds (AST, twins, tests and
    vendored engines left out) : a value that READS an engine or a backend — a name, an
    attribute, `x.get('engine')`, `x['backend']` — is never compared to a name written in the
    code. Every site is listed with its nature ; a new one makes the guard red.

    Widened on the same day by a fresh reader : the first form saw names only, five sites ; it
    missed `doc.get('engine') != 'yolo'`, `config.get('engine') == 'nemo'` and every value named
    « backend ». The list « measured » was the list of the pattern, not of the code."""

    #: Not a MODEL engine : the comparison names a tool or a kind, with nothing to draw from the
    #: catalogue — `(file, literal)`.
    NOT_A_MODEL_ENGINE = {
        **{('wama/converter/backends/document_backend.py', latex):
           "the PDF engine pandoc is given (a LaTeX binary found on the machine)"
           for latex in ('xelatex', 'pdflatex', 'lualatex')},
        ('wama/model_manager/management/commands/backup_db.py', 'postgresql'): "the database engine",
        ('wama/model_manager/management/commands/restore_db.py', 'postgresql'): "the database engine",
        ('wama/accounts/views.py', 'LDAPBackend'): "the authentication backend of the session",
        ('wama/common/manifests/projection.py', 'db'): "where a manifest facet is stored",
        ('wama/common/manifests/projection.py', 'code'): "where a manifest facet is stored",
        ('wama/common/manifests/builtin/app.py', 'code'): "where a manifest facet is stored",
        ('wama/common/utils/waveform.py', 'ffmpeg'): "the decoder of a waveform, a tool",
        ('wama/common/utils/waveform.py', 'soundfile'): "the decoder of a waveform, a tool",
        ('wama/reader/tasks.py', 'fitz_direct'):
            "not a model : the native text of a PDF, read without any engine",
    }
    #: Gaps measured on 2026-12-03, in files other sessions work on — a list that can only shrink.
    DECLARED_GAPS = {
        ('wama/anonymizer/tasks.py', 'yolo'):
            "a NOTE, not a draw : which detector wrote the document, so whether missing contours "
            "are to be explained",
        ('wama/common/backends/emotions.py', 'deepface'):
            "the choice of the Face Analyzer's hand-written select ; closes when its settings "
            "become a schema that draws the models (`face-analysis`)",
        ('wama/common/backends/emotions.py', 'fer'):
            "the same choice, second name",
        ('wama/transcriber/views.py', 'local'):
            "the record of a live dictation labels its local engine « whisper » by name",
    }

    def _sites(self):
        import ast
        import os
        import re
        from pathlib import Path

        import wama
        root = Path(wama.__file__).resolve().parent.parent
        twin = re.compile(r'_\d\d(/|$)')
        sites = set()
        for world in ('wama', 'wama_lab', 'wama_data'):
            for folder, folders, files in os.walk(root / world):
                folders[:] = [d for d in folders if d not in ('__pycache__', 'vendor', 'migrations')]
                for name in files:
                    path = Path(folder) / name
                    rel = path.relative_to(root).as_posix()
                    if not name.endswith('.py') or name.startswith('tests') or twin.search(rel):
                        continue
                    try:
                        tree = ast.parse(path.read_text(encoding='utf-8'))
                    except (OSError, SyntaxError, ValueError):
                        continue
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Compare):
                            sites |= {(rel, value) for value in self._named_engines(node)}
        return sites

    @staticmethod
    def _read_name(side) -> str:
        """What a side of a comparison READS : a name, an attribute, the key of `x.get('…')` or of
        `x['…']` — '' for anything else."""
        import ast
        if isinstance(side, ast.Attribute) and side.attr in ('name', 'key'):
            # `backend.name` : what is read is the engine, through its name (2026-12-04 — two
            # draws of the transcriber were written so, out of sight).
            return f'{getattr(side.value, "id", getattr(side.value, "attr", ""))}.{side.attr}'
        if isinstance(side, (ast.Name, ast.Attribute)):
            return getattr(side, 'id', getattr(side, 'attr', ''))
        if (isinstance(side, ast.Call) and getattr(side.func, 'attr', '') == 'get' and side.args
                and isinstance(side.args[0], ast.Constant) and isinstance(side.args[0].value, str)):
            return side.args[0].value
        if (isinstance(side, ast.Subscript) and isinstance(side.slice, ast.Constant)
                and isinstance(side.slice.value, str)):
            return side.slice.value
        return ''

    @classmethod
    def _named_engines(cls, node) -> list:
        """The literals a value reading an engine or a backend is compared to in `node` — `auto`
        and the empty string are not names of engines."""
        import ast
        sides = [node.left, *node.comparators]
        if not any(word in cls._read_name(side).lower()
                   for side in sides for word in ('engine', 'backend')):
            return []
        values = []
        for side in sides:
            elements = side.elts if isinstance(side, (ast.Tuple, ast.List, ast.Set)) else [side]
            values += [e.value for e in elements
                       if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        return [v for v in values if v and v.lower() != 'auto']

    def test_the_reading_sees_every_form_of_the_comparison(self):
        import ast
        seen = {source: self._named_engines(ast.parse(source).body[0].value) for source in (
            "engine == 'a'", "self.engine != 'b'", "doc.get('engine') != 'c'",
            "config['engine'] == 'd'", "backend in ('e', 'f')", "used_backend == 'g'",
            "engine == 'auto'", "model == 'h'", "engine == other",
            "backend.name == 'i'", "self.backend.name == 'j'", "file.name == 'k'")}
        self.assertEqual({"engine == 'a'": ['a'], "self.engine != 'b'": ['b'],
                          "doc.get('engine') != 'c'": ['c'], "config['engine'] == 'd'": ['d'],
                          "backend in ('e', 'f')": ['e', 'f'], "used_backend == 'g'": ['g'],
                          "engine == 'auto'": [], "model == 'h'": [], "engine == other": [],
                          "backend.name == 'i'": ['i'], "self.backend.name == 'j'": ['j'],
                          "file.name == 'k'": []}, seen)

    def test_an_engine_is_never_compared_to_a_name_written_in_the_code(self):
        new = sorted(self._sites() - set(self.NOT_A_MODEL_ENGINE) - set(self.DECLARED_GAPS))
        self.assertEqual([], new, "an engine named in the code : draw the model, its engine comes "
                                  "with it (`backend_for_key`, the model's capabilities)")

    def test_the_declared_lists_hold_only_what_the_code_still_does(self):
        """A gap that is closed leaves the list in the same commit — a list with slack is a
        licence to add."""
        sites = self._sites()
        stale = sorted(site for site in {**self.DECLARED_GAPS, **self.NOT_A_MODEL_ENGINE}
                       if site not in sites)
        self.assertEqual([], stale)
