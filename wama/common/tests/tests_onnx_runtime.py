"""
Le moteur ONNX atteint la carte graphique — et rien ne le lui retire en silence (2026-10-04).

Défaut MESURÉ en cherchant pourquoi la voix de l'assistant était lente : deux distributions
concurrentes étaient installées dans le venv Linux, `onnxruntime` (processeur) et
`onnxruntime-gpu`. Elles fournissent le MÊME module ; la première masquait la seconde, donc le
moteur n'offrait que le processeur — sans erreur, sans avertissement. La voix (Kokoro ONNX) et
l'agrandisseur de l'Enhancer tournaient sur le processeur depuis un temps inconnu.

⚠ Le défaut REVIENDRA à la première installation d'une librairie qui dépend du nom
`onnxruntime` (faster-whisper, kokoro-onnx, qwen-tts…) : pip réinstallera la version processeur.
C'est exactement ce que la première garde attrape.
"""
import sys
from importlib import metadata
from unittest import mock, skipUnless

from django.test import SimpleTestCase


def _installed(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


GPU_BUILD = _installed('onnxruntime-gpu')


@skipUnless(sys.platform.startswith('linux') and GPU_BUILD, 'pas de moteur ONNX GPU dans ce venv')
class GpuRuntimeNotShadowedTest(SimpleTestCase):

    def test_the_cpu_build_is_not_installed_next_to_the_gpu_build(self):
        self.assertIsNone(
            _installed('onnxruntime'),
            "`onnxruntime` (processeur) est installé à côté de `onnxruntime-gpu` : il le masque, "
            "et tout moteur ONNX retombe sur le processeur en silence. Réparer : "
            "`pip uninstall -y onnxruntime` puis "
            f"`pip install --force-reinstall --no-deps onnxruntime-gpu=={GPU_BUILD}`.")

    def test_the_runtime_offers_the_graphics_card(self):
        import onnxruntime
        self.assertIn('CUDAExecutionProvider', onnxruntime.get_available_providers())

    def test_a_session_created_by_a_library_reaches_the_card_once_preloaded(self):
        """2026-11-26 (banc des plaques : `license-plate-finetune-v1s.onnx` à 713 ms par image) :
        ultralytics crée SA session ; sans le préchargement des bibliothèques CUDA des paquets
        `nvidia-*`, le fournisseur CUDA échoue (`libcudnn.so.9`) et la session tourne sur le
        processeur. Mesuré dans un processus NEUF : celui des tests a déjà tout chargé."""
        import subprocess
        import tempfile
        from pathlib import Path
        script = (
            "import importlib.util, onnx, onnxruntime as ort\n"
            "from onnx import helper, TensorProto\n"
            "spec = importlib.util.spec_from_file_location('onnx_utils', %r)\n"
            "module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)\n"
            "x = helper.make_tensor_value_info('x', TensorProto.FLOAT, [1])\n"
            "y = helper.make_tensor_value_info('y', TensorProto.FLOAT, [1])\n"
            "model = helper.make_model(helper.make_graph([helper.make_node('Identity', ['x'], ['y'])],"
            " 'g', [x], [y]), opset_imports=[helper.make_opsetid('', 13)], ir_version=9)\n"
            "onnx.save(model, %r)\n"
            "module.preload_cuda_libraries()\n"
            "print(ort.InferenceSession(%r, providers=['CUDAExecutionProvider',"
            " 'CPUExecutionProvider']).get_providers()[0])\n")
        source = str(Path(__file__).resolve().parents[1] / 'utils' / 'onnx_utils.py')
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'identity.onnx')
            done = subprocess.run([sys.executable, '-c', script % (source, path, path)],
                                  capture_output=True, text=True, timeout=120)
        self.assertEqual('CUDAExecutionProvider', done.stdout.strip().splitlines()[-1:][0]
                         if done.stdout.strip() else done.stderr[-400:])

    def test_the_common_provider_list_asks_for_the_card_first_and_keeps_the_cpu_last(self):
        from wama.common.utils.onnx_utils import onnx_providers
        providers = onnx_providers()
        self.assertEqual(providers[0][0], 'CUDAExecutionProvider')
        self.assertEqual(providers[-1], 'CPUExecutionProvider')
        self.assertEqual(onnx_providers(cpu_only=True), ['CPUExecutionProvider'])


class VoiceEngineUsesTheCommonProvidersTest(SimpleTestCase):
    """Le moteur de voix construit SA session avec la liste commune : laissé à lui-même,
    `kokoro_onnx` ne demande la carte que si une variable d'environnement le dit."""

    def test_the_session_is_built_with_the_common_provider_list(self):
        from pathlib import Path

        from wama.common.backends import kokoro_onnx_backend as module

        session = mock.Mock()
        session.get_providers.return_value = ['CUDAExecutionProvider', 'CPUExecutionProvider']
        fake_ort = mock.Mock()
        fake_ort.InferenceSession.return_value = session
        fake_kokoro = mock.Mock()
        fake_kokoro.Kokoro.from_session.return_value.get_voices.return_value = ['ff_siwis']
        backend = module.KokoroOnnxBackend()
        with mock.patch.dict(sys.modules, {'onnxruntime': fake_ort, 'kokoro_onnx': fake_kokoro}), \
                mock.patch.object(module, '_snapshot_dir', return_value=Path('/snapshot')), \
                mock.patch.object(module, '_declared_patterns',
                                  return_value={'acoustic_model': 'model.onnx', 'voices': '*.bin'}), \
                mock.patch.object(Path, 'is_file', return_value=True), \
                mock.patch.object(module.KokoroOnnxBackend, '_ensure_voices_npz',
                                  return_value=Path('/voices.npz')), \
                mock.patch('wama.common.utils.onnx_utils.onnx_providers',
                           return_value=['SENTINEL']), \
                mock.patch.object(module.KokoroOnnxBackend, 'process', return_value='/nowhere'), \
                mock.patch.object(module.os, 'unlink'), \
                mock.patch('wama.common.backends.base._vram_snapshot', return_value=None):
            # La sonde d'avant chargement IMPORTE torch : sous ce `patch.dict` de sys.modules, il
            # en était retiré à la sortie, et l'import suivant d'un autre test échouait (« function
            # '_has_torch_function' already has a docstring » — 26 rouges de suite, 2026-12-22).
            backend.load()
        self.assertEqual(fake_ort.InferenceSession.call_args.kwargs['providers'], ['SENTINEL'])
        self.assertEqual(backend.execution_provider, 'CUDAExecutionProvider')
