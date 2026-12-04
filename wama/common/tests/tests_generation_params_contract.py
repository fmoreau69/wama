"""Un backend de génération ne lit que des champs qui EXISTENT dans ses paramètres (2026-09-29).

LE DÉFAUT MESURÉ. `Flux2KleinBackend.generate` lisait `params.num_inference_steps` alors que
`GenerationParams` nomme ce champ `steps` : l'AttributeError levait hors du `try`, donc TOUTE
génération FLUX.2 Klein échouait — sans qu'aucun test ne le voie, parce qu'aucun n'exécute une
génération. Relevé à l'œil, en relisant ce fichier comme voisin du rôle `backend`.

La garde est GÉNÉRIQUE et STATIQUE : pour chaque classe du paquet `backends` qui hérite
d'`ImageGenerationBackend`, les attributs `params.<x>` lus dans `generate()` doivent être des champs
de la classe de paramètres ANNOTÉE (`GenerationParams`, ou le jeu propre d'un backend vidéo), lue
par AST dans le module du backend ou dans `image_generation_base`. Rien n'est importé : un backend
qui ne s'importe pas dans ce venv reste contrôlé.
"""
import ast
from pathlib import Path

from django.test import SimpleTestCase

BACKENDS = Path(__file__).resolve().parents[1] / 'backends'


def _dataclass_fields(tree) -> dict:
    """{nom de classe: champs annotés} pour les classes d'un module."""
    out = {}
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            out[n.name] = {s.target.id for s in n.body
                           if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
    return out


def _violations(path: Path, shared: dict) -> list:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    local = _dataclass_fields(tree)
    found = []
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
        if 'ImageGenerationBackend' not in {getattr(b, 'id', getattr(b, 'attr', '')) for b in cls.bases}:
            continue
        for fn in (s for s in cls.body if isinstance(s, ast.FunctionDef) and s.name == 'generate'):
            arg = next((a for a in fn.args.args if a.arg == 'params'), None)
            ann = getattr(getattr(arg, 'annotation', None), 'id', None) if arg else None
            fields = local.get(ann) or shared.get(ann)
            if not fields:
                continue                      # annotation absente ou hors portée : on ne devine pas
            for node in ast.walk(fn):
                if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                        and node.value.id == 'params' and node.attr not in fields
                        and not isinstance(node.ctx, ast.Store)):
                    found.append(f'{path.name}:{node.lineno} {cls.name} lit params.{node.attr} '
                                 f'(absent de {ann})')
    return found


class GenerationParamsContractTest(SimpleTestCase):

    def test_generate_reads_only_fields_its_params_define(self):
        shared = _dataclass_fields(ast.parse(
            (BACKENDS / 'image_generation_base.py').read_text(encoding='utf-8')))
        self.assertIn('steps', shared['GenerationParams'])
        found = []
        for path in sorted(BACKENDS.glob('*.py')):
            found += _violations(path, shared)
        self.assertEqual([], found)

    def test_the_guard_sees_the_defect_it_was_written_for(self):
        """Contre-épreuve : le défaut d'origine, réintroduit dans une copie, est vu."""
        import tempfile
        shared = _dataclass_fields(ast.parse(
            (BACKENDS / 'image_generation_base.py').read_text(encoding='utf-8')))
        source = (BACKENDS / 'flux2_klein_backend.py').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / 'flux2_klein_backend.py'
            broken.write_text(source.replace('int(params.steps or', 'int(params.num_inference_steps or'),
                              encoding='utf-8')
            found = _violations(broken, shared)
        self.assertTrue(any('num_inference_steps' in f for f in found), found)


class VideoParamsAreDeclaredByTheEngineTest(SimpleTestCase):
    """What a video FAMILY imposes (grid of frames, step or fixity of the size, ceiling of a variant)
    is declared by its engine and applied by `ImageGenerationBackend.video_params` (2026-12-03). The
    task of the imager wrote it by family, dispatched on the PREFIX of the model name : a video model
    of another source fell into the branch of another engine."""

    def _engines(self):
        """Every engine of the substrate that declares video parameters."""
        import importlib

        from wama.common.backends.image_generation_base import ImageGenerationBackend
        engines = []
        for path in sorted(BACKENDS.glob('*_backend.py')):
            if 'PARAMS' not in path.read_text(encoding='utf-8'):
                continue
            module = importlib.import_module(f'wama.common.backends.{path.stem}')
            engines += [c for c in vars(module).values()
                        if isinstance(c, type) and issubclass(c, ImageGenerationBackend)
                        and c.__module__ == module.__name__ and c.PARAMS is not None]
        return engines

    def test_every_video_engine_turns_a_request_into_its_own_parameters(self):
        engines = self._engines()
        self.assertGreaterEqual(len(engines), 5)
        for engine in engines:
            for seconds in (0.1, 1, 5, 6.5, 15):
                with self.subTest(engine=engine.__name__, seconds=seconds):
                    params = engine.video_params(
                        model='x', seconds=seconds, size=(1280, 720), prompt='a fox',
                        negative_prompt='', seed=3, guidance_scale=2.5, num_inference_steps=7,
                        reference_image='/in.png', generation_mode='txt2vid')
                    self.assertIsInstance(params, engine.PARAMS)
                    self.assertEqual(('a fox', 3, 7), (params.prompt, params.seed,
                                                       params.num_inference_steps))
                    self.assertEqual(2.5, getattr(params, 'guidance_scale', None)
                                     or getattr(params, 'cfg_scale', None), 'the guidance is received')
                    self.assertEqual(1 % engine.FRAME_STEP, params.num_frames % engine.FRAME_STEP)
                    self.assertGreaterEqual(params.num_frames, 1)
                    if not engine.NATIVE_SIZE_ONLY:
                        self.assertEqual((0, 0), (params.width % engine.SIZE_STEP,
                                                  params.height % engine.SIZE_STEP))

    def test_the_models_of_the_parc_keep_what_the_task_applied(self):
        """Duration asked, size asked → what each model was given BEFORE the declaration (the
        branches of `imager/tasks.py` at 7f4ba39e0), read on its real declaration."""
        from wama.common.backends.cogvideox_backend import CogVideoXBackend
        from wama.common.backends.ltx_video_backend import LTXVideoBackend
        from wama.common.backends.mochi_backend import MochiBackend
        from wama.common.backends.wan_video_backend import WanVideoBackend
        from wama.common.utils.model_capabilities import (resolution_bounds,
                                                          video_caps_from_declaration)
        from wama.common.utils.model_declarations import declaration_for
        before = [
            (CogVideoXBackend, 'cogvideox-5b-i2v', 5, (1280, 720), (720, 480, 41, 8)),
            (CogVideoXBackend, 'cogvideox-5b-i2v', 6, (832, 480), (720, 480, 49, 8)),
            (LTXVideoBackend, 'ltx-video-13b-0.9.8-distilled', 5, (1280, 720), (1280, 704, 113, 24)),
            (LTXVideoBackend, 'ltx-video-13b-0.9.8-distilled', 15, (832, 480), (832, 480, 353, 24)),
            (LTXVideoBackend, 'ltx-video-13b-0.9.8-distilled-fp8', 5, (1280, 720), (768, 416, 113, 24)),
            (LTXVideoBackend, 'ltx-video-13b-0.9.8-distilled-fp8', 5, (832, 480), (768, 416, 113, 24)),
            (MochiBackend, 'mochi-1-preview', 2, (1280, 720), (848, 480, 60, 30)),
            (WanVideoBackend, 'fastwan-2.2-ti2v-5b', 5, (1280, 720), (1280, 720, 121, 24)),
        ]
        for engine, model, seconds, size, expected in before:
            with self.subTest(model=model, seconds=seconds, size=size):
                declared = declaration_for(f'imager:{model}')
                self.assertTrue(declared, 'the model is still declared')
                caps = video_caps_from_declaration(declared, [])
                params = engine.video_params(model=model, seconds=seconds, size=size, prompt='p',
                                             fps=caps.get('fps'),
                                             native_size=resolution_bounds(caps)['native'])
                self.assertEqual(expected, (params.width, params.height, params.num_frames, params.fps))

    def test_an_empty_negative_prompt_leaves_the_one_of_the_engine(self):
        from wama.common.backends.ltx_video_backend import LTXVideoBackend
        ask = dict(model='x', seconds=1, size=(704, 480), prompt='p')
        self.assertIn('blurry', LTXVideoBackend.video_params(negative_prompt='', **ask).negative_prompt)
        self.assertEqual('rain', LTXVideoBackend.video_params(negative_prompt='rain', **ask).negative_prompt)
