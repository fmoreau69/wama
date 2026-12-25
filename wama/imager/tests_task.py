"""Both imager tasks run through the COMMON skeleton (`run_item_task`) — step P6 of
`WAMA_APP_GENERATION_ROUTE §10.6`, 2026-10-03, the last app that was outside it. The app keeps its
two glues (`_generate_image`, `_generate_video`); its own launch guards are gone (R215), the
skeleton's are the ones that hold.

The engines are stand-ins : the CHAINING is tested, not the diffusion.
"""
import os
import shutil
import tempfile
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Optional
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from wama.common.backends.image_generation_base import ImageGenerationBackend
from wama.common.services import process_runs
from wama.imager import tasks
from wama.imager.models import ImageGeneration
from wama.common.tests.helpers import INLINE_CONVERSION, stand_in_conversion

MODEL = 'imager:stable-diffusion-xl'


class _FakeImage:
    def save(self, path):
        with open(path, 'wb') as out:
            out.write(b'png')


class _FakeImageBackend:
    name, display_name, device = 'fake', 'Fake diffusion', 'cuda'
    loaded = None
    error = None
    generated = 0

    def load(self, model):
        _FakeImageBackend.loaded = model
        return True

    def generate(self, params, progress):
        _FakeImageBackend.generated += 1
        progress(50)
        if self.error:
            return SimpleNamespace(success=False, error=self.error, images=[], seed_used=None)
        return SimpleNamespace(success=True, error=None, seed_used=7,
                               images=[_FakeImage() for _ in range(params.num_images)])


def _same_prompt(app, field, text, **kw):
    """The prompt pipeline stand-in: the prompt goes as typed (the « Consigne » asks the full form)."""
    if kw.get('full'):
        return {'prompt': text, 'original': text, 'translated': False, 'enriched': False,
                'routing': None, 'reason': 'direct', 'input_lang': 'en'}
    return text


class _OnSkeleton(TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        media_root = override_settings(MEDIA_ROOT=self.root)
        media_root.enable()
        self.addCleanup(media_root.disable)
        self.addCleanup(shutil.rmtree, self.root, True)
        self.user = get_user_model().objects.create_user('imager_skeleton', password='x')
        _FakeImageBackend.error = None
        _FakeImageBackend.generated = 0

    def _patches(self):
        return (mock.patch('wama.common.utils.task_skeleton.close_old_connections'),
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=_same_prompt),
                mock.patch('wama.common.utils.model_readiness.warn_if_weights_missing'),
                mock.patch('wama.model_manager.services.eta_estimator.record_run'))


class ImageTaskOnSkeletonTest(_OnSkeleton):

    def _generation(self, **kw):
        values = dict(user=self.user, prompt='a red fox in the snow', model=MODEL,
                      generation_mode='txt2img', num_images=2, status='RUNNING')
        values.update(kw)
        return ImageGeneration.objects.create(**values)

    def _run(self, generation, backend=None):
        patches = self._patches() + (
            mock.patch.object(tasks, '_image_backend_for',
                              return_value=(backend or _FakeImageBackend(), None)),
            mock.patch(INLINE_CONVERSION,
                       side_effect=self._convert))
        for p in patches:
            p.start()
        try:
            outcome = tasks.generate_image_task.run(generation.pk)
        finally:
            for p in patches:
                p.stop()
        generation.refresh_from_db()
        return outcome

    _convert = staticmethod(stand_in_conversion)

    def _relaunch(self, generation, **settings):
        ImageGeneration.objects.filter(pk=generation.pk).update(status='RUNNING', **settings)
        generation.refresh_from_db()
        return self._run(generation)

    def _states(self, generation):
        return {line.node_id: line.status for line in process_runs.lines(generation)}

    def test_a_generation_succeeds_through_the_skeleton_with_its_images_and_its_line(self):
        generation = self._generation()
        self._run(generation)
        self.assertEqual(('SUCCESS', 100), (generation.status, generation.progress),
                         generation.error_message)
        self.assertEqual(2, len(generation.generated_images))
        self.assertTrue(all(os.path.exists(p) for p in generation.generated_images))
        self.assertIsNotNone(generation.completed_at)
        self.assertIsNotNone(generation.processing_seconds)
        self.assertEqual('stable-diffusion-xl', _FakeImageBackend.loaded)
        self.assertEqual({'instruction': 'SUCCESS', 'generate': 'SUCCESS', 'output': 'SUCCESS'},
                         self._states(generation))
        self.assertEqual(MODEL, process_runs.line(generation, 'generate').model_key)
        rendered = process_runs.line(generation, 'output').output_ref
        self.assertTrue(generation.generated_images[0].replace(os.sep, '/').endswith(rendered))
        self.assertEqual([], generation.native_outputs, 'nothing transformed : a single file per image')
        self.assertIsNone(process_runs.line(generation), 'a pipeline card has no « main » line')

    def _run_with_real_prompts(self, generation, engine, chunk, process=None):
        """A run where the prompt pipeline is the REAL one (only the translator's model call and the
        route are stand-ins, the enrichment is off)."""
        from wama.common.utils import translator
        patches = [p for p in self._patches() if getattr(p, 'attribute', '') != 'process_prompt_for']
        patches += [mock.patch.object(tasks, '_image_backend_for', return_value=(engine, None)),
                    mock.patch(INLINE_CONVERSION, side_effect=self._convert),
                    mock.patch('wama.common.utils.prompt_enrichment.enrichment_enabled',
                               return_value=False),
                    mock.patch('wama.common.utils.prompt_pipeline._user_lang', return_value='fr'),
                    mock.patch('wama.common.utils.model_readiness.ensure_installed'),
                    mock.patch.object(translator.TranslatorService, '_translate_chunk',
                                      autospec=True, side_effect=chunk)]
        for p in patches:
            p.start()
        try:
            tasks.generate_image_task.run(generation.pk, process=process)
        finally:
            for p in patches:
                p.stop()
        generation.refresh_from_db()

    def test_the_instruction_translates_for_the_launch_model_and_the_generation_sends_it(self):
        """2026-12-21 (Fabien : un process « Consigne », l'Imager d'abord). The prompt's language is
        detected ; the diffusion model reads English only, so the card's translator renders it, is
        named on the Consigne's line, and the generation sends what the Consigne kept — shown on its
        face. Relaunching the generation alone translates nothing ; another translator makes the
        Consigne stale."""
        from wama.common.services.instruction_process import instruction_result
        key, other = 'ollama:translategemma:12b', 'ilaas:gemma-4-31b'
        sent, calls = [], []

        class Engine(_FakeImageBackend):
            def generate(self, params, progress):
                sent.append(params.prompt)
                return super().generate(params, progress)

        def chunk(service, text, *args):
            calls.append(service.model)
            return {'ok': True, 'text': 'a red fox lying in the snow at sunrise'}

        french = 'un renard roux couché dans la neige au lever du soleil'
        generation = self._generation(prompt=french, num_images=1, translation_model=key)
        self._run_with_real_prompts(generation, Engine(), chunk)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual(['a red fox lying in the snow at sunrise'], sent)
        self.assertEqual([key], calls)
        self.assertEqual(key, process_runs.line(generation, 'instruction').model_key)
        kept = generation.prompt_trace['prompt']['sent']
        self.assertEqual((True, 'fr', 'en', key), (kept['translated'], kept['from'], kept['to'],
                                                    kept['translator']))
        self.assertEqual(french, generation.prompt, 'what the user typed is never touched')
        self.assertIn('traduite fr → en', instruction_result(generation))
        # The ▶ of the generation replays the generation alone : the kept prompt, no translation.
        # (the prompt pipeline is watched itself : a translation answered by the cache is no call)
        from wama.common.utils import app_metadata
        ImageGeneration.objects.filter(pk=generation.pk).update(status='RUNNING')
        with mock.patch.object(app_metadata, 'process_prompt_for',
                               wraps=app_metadata.process_prompt_for) as pipeline:
            self._run_with_real_prompts(generation, Engine(), chunk, process='generate')
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        pipeline.assert_not_called()
        self.assertEqual(([key], 2), (calls, len(sent)), 'relaunching the generation translates nothing')
        self.assertEqual(sent[0], sent[1])
        # Another translator : the Consigne is stale, and replays with it.
        self._relaunch_with(generation, Engine(), chunk, translation_model=other)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual([key, other], calls)
        self.assertEqual(other, process_runs.line(generation, 'instruction').model_key)

    def _relaunch_with(self, generation, engine, chunk, **settings):
        ImageGeneration.objects.filter(pk=generation.pk).update(status='RUNNING', **settings)
        generation.refresh_from_db()
        self._run_with_real_prompts(generation, engine, chunk)

    def test_a_prompt_the_model_understands_goes_as_typed_with_no_translator(self):
        sent, calls = [], []

        class Engine(_FakeImageBackend):
            def generate(self, params, progress):
                sent.append(params.prompt)
                return super().generate(params, progress)

        english = 'a red fox lying in the snow at sunrise'
        generation = self._generation(prompt=english, num_images=1)
        self._run_with_real_prompts(generation, Engine(), lambda *a, **k: calls.append(a) or {})
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual(([english], []), (sent, calls))
        kept = generation.prompt_trace['prompt']['sent']
        self.assertEqual((False, '', 'en'), (kept['translated'], kept['translator'], kept['from']),
                         'no translator drawn, none named')

    def test_the_style_of_the_card_reaches_the_engine_and_changing_it_replays_the_instruction(self):
        """2026-12-25 : the style is applied by the instruction step, said on its face, and never
        touches what the user typed."""
        from wama.common.services.instruction_process import instruction_result
        sent = []

        class Engine(_FakeImageBackend):
            def generate(self, params, progress):
                sent.append(params.prompt)
                return super().generate(params, progress)

        english = 'a red fox lying in the snow at sunrise'
        generation = self._generation(prompt=english, num_images=1, style='style-film-noir')
        self._run_with_real_prompts(generation, Engine(), None)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertIn('film noir', sent[0])
        self.assertTrue(sent[0].endswith(english))
        self.assertEqual(english, generation.prompt)
        self.assertIn('mise au style', instruction_result(generation))
        self._relaunch_with(generation, Engine(), None, style='')
        self.assertEqual(english, sent[1], 'no style any more : the instruction played again')

    def test_a_kept_version_says_the_values_used_where_the_card_leaves_them_to_the_model(self):
        """2026-12-04 : the card keeps « empty » (the choice) ; the step keeps what it passed to the
        engine, and so does the version — even after a run whose model recommends something else."""
        from wama.common.services import revisions
        from wama.common.utils.detail_registry import settings_from_schema
        from wama.common.utils.param_schema import SEED_MAX
        from wama.imager.params import IMAGE_PARAMS_JSON
        seeds = []

        class Engine(_FakeImageBackend):
            def generate(self, params, progress):
                seeds.append(params.seed)
                return SimpleNamespace(**{**vars(super().generate(params, progress)), 'seed_used': None})

        def shown(item):
            said = settings_from_schema(item, IMAGE_PARAMS_JSON)
            return [said.get(p['label']) for n in ('steps', 'guidance_scale', 'seed')
                    for p in IMAGE_PARAMS_JSON if p['name'] == n]

        caps = 'wama.common.utils.model_capabilities.catalog_capabilities'
        generation = self._generation(num_images=1)
        self.assertEqual([None, None, None], shown(generation), 'nothing ran yet')
        with mock.patch(caps, return_value={'recommended_steps': 12, 'recommended_guidance': 4.5}):
            self._run(generation, Engine())
        first = shown(generation)
        self.assertEqual(['Du modèle → 12 steps', f'Aléatoire → {seeds[0]}'], [first[0], first[2]])
        self.assertIn('Du modèle → 4.5', first[1])
        self.assertTrue(0 <= seeds[0] <= SEED_MAX, 'a drawn seed can be given back as a setting')
        self.assertEqual((None, None, None), (generation.steps, generation.guidance_scale, generation.seed),
                         'the card still says the choice')
        number = revisions.keep_version('imager', generation).number
        with mock.patch(caps, return_value={'recommended_steps': 28, 'recommended_guidance': 3.0}):
            process_runs.lines(generation).delete()
            ImageGeneration.objects.filter(pk=generation.pk).update(status='RUNNING')
            generation.refresh_from_db()
            self._run(generation, Engine())
        self.assertEqual('Du modèle → 28 steps', shown(generation)[0])
        self.assertEqual(first, shown(revisions.item_at('imager', generation, number)))

    def test_the_generation_is_seen_while_it_runs_then_the_partial_goes(self):
        """Aperçu « pendant » (2026-10-06) : le backend reçoit un récepteur le temps de LA
        génération, y publie l'image approchée de ses latents ; après, plus rien — le backend est
        un singleton, et la face SORTIE prend le relais."""
        import numpy as np
        from django.core.cache import cache
        from wama.common.utils import preview_utils
        seen = {}

        class PreviewingBackend(_FakeImageBackend):
            def generate(self, params, progress):
                sink = self.preview_sink
                seen['sink'] = sink is not None
                if sink is not None and sink.due():
                    sink(np.zeros((8, 8, 3), dtype=np.uint8))
                seen['during'] = cache.get(preview_utils._partial_variants_key('imager', generation.pk))
                return super().generate(params, progress)

        generation = self._generation()
        backend = PreviewingBackend()
        self._run(generation, backend)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertTrue(seen['sink'], 'no sink handed to the backend')
        self.assertEqual('Génération', (seen['during'] or {}).get('generate', {}).get('label'))
        self.assertIsNone(backend.preview_sink, 'the sink must be detached from the singleton')
        self.assertIsNone(cache.get(preview_utils._partial_variants_key('imager', generation.pk)))

    def test_the_end_is_notified_once_and_names_the_generation(self):
        """ONE end notifier: the common skeleton — and the notification designates the generation,
        which is what the channel gateway reads. A second notifier would post twice in a channel
        thread. (The imager's own `post_save` signal, retired as R105, did NOT double the task
        ends — the skeleton writes terminal statuses by `QuerySet.update()`, which fires no
        signal — it only reacted to the synchronous gestures of the views.)"""
        from wama.common.models import Notification
        generation = self._generation(num_images=1)
        self._run(generation)
        note = Notification.objects.get(recipient=self.user, kind='job_done')   # exactly one
        self.assertEqual(('imager', 'ImageGeneration', str(generation.pk)),
                         (note.app, note.object_type, note.object_id))

    def test_changing_the_format_replays_the_output_alone_and_keeps_the_original(self):
        generation = self._generation(num_images=1)
        self._run(generation)
        native = generation.generated_images[0]
        self._relaunch(generation, output_format='webp')
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual(1, _FakeImageBackend.generated, 'the model was NOT asked again')
        self.assertTrue(generation.generated_images[0].endswith('.webp'))
        kept = os.path.join(self.root, generation.native_outputs[0])
        self.assertTrue(kept.endswith('.native.png'))
        with open(kept, 'rb') as original:
            self.assertEqual(b'png', original.read())
        self.assertFalse(os.path.exists(native), 'the rendered file is the webp, the png is the kept one')

    def test_another_format_is_rendered_from_the_original_then_back_to_a_single_file(self):
        generation = self._generation(num_images=1)
        self._run(generation)
        self._relaunch(generation, output_format='webp')
        self._relaunch(generation, output_format='jpg')
        with open(generation.generated_images[0], 'rb') as rendered:
            self.assertEqual(b'png>jpg', rendered.read(), 'from the ORIGINAL, not from the webp')
        folder = os.path.dirname(generation.generated_images[0])
        self.assertEqual(2, len(os.listdir(folder)), os.listdir(folder))
        self._relaunch(generation, output_format='original')
        self.assertEqual([], generation.native_outputs)
        self.assertEqual(1, len(os.listdir(folder)), os.listdir(folder))
        self.assertTrue(generation.generated_images[0].endswith('.png'))
        self.assertEqual(1, _FakeImageBackend.generated)

    def test_changing_the_prompt_generates_again_and_drops_the_kept_original(self):
        generation = self._generation(num_images=1)
        self._run(generation)
        self._relaunch(generation, output_format='webp')
        self._relaunch(generation, prompt='a blue heron')
        self.assertEqual(2, _FakeImageBackend.generated)
        self.assertTrue(generation.generated_images[0].endswith('.webp'))
        folder = os.path.dirname(generation.generated_images[0])
        self.assertEqual(2, len(os.listdir(folder)), os.listdir(folder))

    def test_a_lost_original_makes_the_generation_play_again(self):
        generation = self._generation(num_images=1)
        self._run(generation)
        os.remove(generation.generated_images[0])
        self._relaunch(generation, output_format='webp')
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual(2, _FakeImageBackend.generated)

    def test_an_upscaling_that_fails_stops_the_card_and_keeps_the_generation(self):
        generation = self._generation(num_images=1, output_upscale='x4')
        with mock.patch('wama.common.utils.output_formats.upscale_output_image',
                        side_effect=RuntimeError('no upscaler')):
            self._run(generation)
        self.assertEqual('FAILURE', generation.status)
        self.assertIn('no upscaler', generation.error_message)
        self.assertEqual({'instruction': 'SUCCESS', 'generate': 'SUCCESS', 'output': 'FAILURE'},
                         self._states(generation))
        self._relaunch(generation, output_upscale='none')     # « Aucun » (2026-11-25)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual(1, _FakeImageBackend.generated, 'only the output was played again')

    def test_a_backend_failure_is_stated_on_the_card_and_the_bar_goes_back_to_zero(self):
        _FakeImageBackend.error = 'out of memory'
        generation = self._generation()
        self._run(generation)
        self.assertEqual(('FAILURE', 0), (generation.status, generation.progress))
        self.assertIn('out of memory', generation.error_message)
        self.assertIsNotNone(generation.completed_at)
        # La sortie, PRÉVUE par le lancement, n'a pas joué : son tour n'est pas venu (`plan`).
        self.assertEqual({'instruction': 'SUCCESS', 'generate': 'FAILURE', 'output': 'PENDING'},
                         self._states(generation))

    def test_a_pending_generation_sent_without_a_launcher_goes_running(self):
        generation = self._generation(status='PENDING')
        self._run(generation)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)

    def test_a_launch_sent_without_a_launcher_on_a_finished_card_plays_what_changed(self):
        """The studio node sends the task itself (`studio.tasks._run_app_function`): the card
        still carries the task and the status of its last run. Refused until 2026-11-05 by the
        app's own guards (R215)."""
        generation = self._generation(num_images=1)
        self._run(generation)
        ImageGeneration.objects.filter(pk=generation.pk).update(task_id='the-last-run',
                                                                output_format='webp')
        with mock.patch.object(tasks.generate_image_task, 'request_stack') as stack:
            stack.top = SimpleNamespace(id='a-studio-launch', retries=0, delivery_info={})
            self._run(generation)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual(1, _FakeImageBackend.generated, 'only the output was played again')
        self.assertTrue(generation.generated_images[0].endswith('.webp'), generation.generated_images)

    def test_a_redelivered_message_of_a_replaced_launch_is_dropped(self):
        generation = self._generation(task_id='the-fresh-dispatch')
        with mock.patch.object(tasks.generate_image_task, 'request_stack') as stack:
            stack.top = SimpleNamespace(id='an-old-task', retries=0,
                                        delivery_info={'redelivered': True})
            self._run(generation)
        self.assertEqual(('RUNNING', 'the-fresh-dispatch'), (generation.status, generation.task_id))
        self.assertEqual(0, _FakeImageBackend.generated)

    def test_auto_is_drawn_once_at_launch_and_named_on_the_line(self):
        """2026-12-13 (`ROUTE §10.6` 4.5, step 3b) : the skeleton draws « auto » once for the launch
        (`model_key=`) and the glue plays that key — it no longer draws a second time."""
        generation = self._generation(model='auto')
        with mock.patch('wama.imager.utils.auto_model.resolve_auto_model',
                        return_value=MODEL) as draw:
            self._run(generation)
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual(1, draw.call_count, 'one draw for the launch, played by the glue')
        self.assertEqual(MODEL, process_runs.line(generation, 'generate').model_key)
        self.assertEqual('auto', generation.model, 'the drawn model is on the line, not in the setting')


@dataclass
class _VideoParams:
    """What a video engine declares in `PARAMS` — the task offers its values BY NAME."""
    prompt: str
    model: str = ''
    negative_prompt: Optional[str] = None
    width: int = 832
    height: int = 480
    num_frames: int = 81
    fps: int = 24
    seed: Optional[int] = None


class VideoTaskOnSkeletonTest(_OnSkeleton):

    class Backend(ImageGenerationBackend):
        PARAMS = _VideoParams
        FRAME_STEP = 4
        exported = None
        released = 0

        @classmethod
        def is_available(cls):
            return True

        def load(self, model_name=None):
            return True

        def unload(self):
            VideoTaskOnSkeletonTest.Backend.released += 1

        def generate(self, params, progress):
            progress(50)
            return SimpleNamespace(success=True, error=None, seed_used=3,
                                   video_frames=[object()] * params.num_frames)

        def export_video(self, frames, path, fps):
            VideoTaskOnSkeletonTest.Backend.exported = (len(frames), fps)
            with open(path, 'wb') as out:
                out.write(b'mp4')
            return True

    def test_a_video_succeeds_through_the_skeleton_with_its_file_and_its_line(self):
        generation = ImageGeneration.objects.create(
            user=self.user, prompt='waves on a beach', model='imager:test-video-model',
            generation_mode='txt2vid', video_duration=2, video_fps=16, video_resolution='480p',
            status='RUNNING')
        patches = self._patches() + (
            mock.patch('wama.common.backends.manager.backend_for_key', return_value=self.Backend),
            mock.patch('wama.common.utils.model_declarations.declaration_for', return_value={}),
            mock.patch.object(tasks, '_report_effective_video_settings'))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        VideoTaskOnSkeletonTest.Backend.released = 0
        tasks.generate_video_task.run(generation.pk)
        self.assertEqual(1, VideoTaskOnSkeletonTest.Backend.released,
                         'the instance is shared : a video engine gives its weights back')
        generation.refresh_from_db()
        self.assertEqual(('SUCCESS', 100), (generation.status, generation.progress),
                         generation.error_message)
        self.assertTrue(generation.output_video.name.endswith('.mp4'), generation.output_video.name)
        self.assertTrue(os.path.exists(os.path.join(self.root, generation.output_video.name)))
        # 2 s at the card's 16 fps (the model declares none), on the engine's 4k+1 grid.
        self.assertEqual((33, 16), self.Backend.exported)
        self.assertEqual('imager:test-video-model', process_runs.line(generation, 'generate').model_key)
        rendered = process_runs.line(generation, 'output')
        self.assertEqual(('SUCCESS', generation.output_video.name), (rendered.status, rendered.output_ref))

        # Changing the format replays the output alone, from the kept MP4.
        ImageGeneration.objects.filter(pk=generation.pk).update(status='RUNNING', output_format='webm')
        played = []
        self.enterContext(mock.patch.object(
            self.Backend, 'generate', lambda self, params, progress: played.append(1)))

        def convert(path, fmt, preset='balanced', **_kw):
            converted = os.path.splitext(path)[0] + '.' + fmt
            os.replace(path, converted)
            return converted
        with mock.patch(INLINE_CONVERSION, side_effect=convert):
            tasks.generate_video_task.run(generation.pk)
        generation.refresh_from_db()
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertEqual([], played, 'the video was NOT generated again')
        self.assertTrue(generation.output_video.name.endswith('.webm'), generation.output_video.name)
        self.assertTrue(generation.native_outputs[0].endswith('.native.mp4'))

    def test_a_video_is_seen_while_it_is_generated_then_the_partial_goes(self):
        """Aperçu « pendant » (2026-10-06) : le même récepteur que l'image, le temps de la vidéo."""
        import numpy as np
        from django.core.cache import cache
        from wama.common.utils import preview_utils
        seen = {}

        class PreviewingBackend(self.Backend):
            preview_sink = None

            def generate(self, params, progress):
                sink = self.preview_sink
                seen['sink'] = sink is not None
                if sink is not None and sink.due():
                    sink(np.zeros((8, 8, 3), dtype=np.uint8))
                seen['during'] = cache.get(preview_utils._partial_variants_key('imager', generation.pk))
                return super().generate(params, progress)

        generation = ImageGeneration.objects.create(
            user=self.user, prompt='waves on a beach', model='imager:test-video-model',
            generation_mode='txt2vid', video_duration=2, video_fps=16, video_resolution='480p',
            status='RUNNING')
        patches = self._patches() + (
            mock.patch('wama.common.backends.manager.backend_for_key', return_value=PreviewingBackend),
            mock.patch('wama.common.utils.model_declarations.declaration_for', return_value={}),
            mock.patch.object(tasks, '_report_effective_video_settings'))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        tasks.generate_video_task.run(generation.pk)
        generation.refresh_from_db()
        self.assertEqual('SUCCESS', generation.status, generation.error_message)
        self.assertTrue(seen['sink'], 'no sink handed to the video backend')
        self.assertEqual('Génération', (seen['during'] or {}).get('generate', {}).get('label'))
        self.assertIsNone(cache.get(preview_utils._partial_variants_key('imager', generation.pk)))

    def test_an_unresolved_video_model_fails_and_says_which(self):
        generation = ImageGeneration.objects.create(
            user=self.user, prompt='p', model='imager:ghost-video', generation_mode='txt2vid',
            video_duration=2, video_fps=16, video_resolution='480p', status='RUNNING')
        patches = self._patches() + (
            mock.patch('wama.common.backends.manager.backend_for_key', return_value=None),)
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        tasks.generate_video_task.run(generation.pk)
        generation.refresh_from_db()
        self.assertEqual('FAILURE', generation.status)
        self.assertIn('imager:ghost-video', generation.error_message)


class TheCardShowsItsProcessesTest(TestCase):
    """The imager card shows « Génération → Sortie » (common strip), each with its ▶ ; the page
    follows the ELEMENT status, the strip and the cycle button the SHOWN state."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        self.user = get_user_model().objects.create_user('imager_strip', password='x')
        for role in (DEFAULT_APP_ACCESS.get('imager') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        self.generation = ImageGeneration.objects.create(
            user=self.user, prompt='a red fox', model=MODEL, generation_mode='txt2img',
            status='SUCCESS')
        from wama.imager.function_specs import PIPELINE
        for key in ('generate', 'output'):
            process_runs.start(self.generation, key,
                               settings_snapshot=PIPELINE.snapshot(PIPELINE.spec(key), self.generation))
            process_runs.succeed(self.generation, key, output_summary={'fingerprint': key})

    def _card(self):
        from django.urls import reverse
        return self.client.get(reverse('imager:card_html', args=[self.generation.pk])).content.decode()

    def test_the_strip_shows_both_processes_with_their_buttons(self):
        html = self._card()
        for key in ('generate', 'output'):
            self.assertRegex(html, rf'wcv3-proc-run"[^>]*data-id="{self.generation.pk}"[^>]*data-process="{key}"')
        self.assertIn('data-status="SUCCESS"', html)

    def test_a_changed_format_shows_a_stale_output_under_a_finished_element(self):
        ImageGeneration.objects.filter(pk=self.generation.pk).update(output_format='webp')
        html = self._card()
        self.assertIn('data-status="STALE"', html)
        self.assertIn('data-element-status="SUCCESS"', html,
                      'the page follows the ELEMENT : a finished card is not polled in a loop')
        states = dict(__import__('re').findall(
            r'data-process="(\w+)"[^>]*>\s*<span class="wama-status-dot" data-s="(\w+)"', html))
        # A card rendered BEFORE the « Consigne » existed (lines for `generate` and `output` only):
        # its generation held the prompt in itself, so it vouches for the Consigne (`split_from`) —
        # adopting the process re-renders nothing.
        self.assertEqual({'instruction': 'SUCCESS', 'generate': 'SUCCESS', 'output': 'STALE'}, states)

    def test_the_button_of_a_process_sends_a_bounded_task(self):
        from django.urls import reverse
        sent = {}
        with mock.patch.object(tasks.generate_image_task, 'apply_async',
                               side_effect=lambda **kw: sent.update(kw) or SimpleNamespace(id='t-1')):
            r = self.client.post(reverse('imager:start_process', args=[self.generation.pk, 'output']))
        self.assertEqual((200, 'output'), (r.status_code, r.json().get('process')))
        self.assertEqual({'process': 'output'}, sent.get('kwargs'))
        self.generation.refresh_from_db()
        self.assertEqual(('RUNNING', 't-1'), (self.generation.status, self.generation.task_id))
        r = self.client.post(reverse('imager:start_process', args=[self.generation.pk, 'mix']))
        self.assertEqual(400, r.status_code)

    def test_the_progress_view_carries_the_processes(self):
        from django.urls import reverse
        payload = self.client.get(reverse('imager:progress', args=[self.generation.pk])).json()
        self.assertEqual(['instruction', 'generate', 'output'], [p['key'] for p in payload['processes']])
        self.assertEqual('SUCCESS', payload['shown_state'])
