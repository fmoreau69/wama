"""The composer's card carries TWO processes — pilot of `WAMA_APP_GENERATION_ROUTE §10.6` (P3).

`plan` writes a score, `render` plays it. What the pilot must show, and what each test holds:

  * the pipeline is written down like the cam_analyzer's (registry → `pipeline` manifest with
    `function` nodes of the catalogue) — decision n°11 ;
  * `plan` only exists for an engine that SAYS it writes its score first, and only when the user
    did not give his own — every other model keeps a single process and behaves as before ;
  * the score is an output of the card (a file field), the execution line only points at it ;
  * a relaunch replays what is no longer valid and nothing else, and a render replayed alone uses
    the model that wrote the score it follows — even under « auto » ;
  * the engine side: YuE2 does say it, and its two calls go through the vendored pipeline's own
    `plan()` then its « provided score » path.

No model, no GPU: the engine is a stand-in ; the last class drives the REAL backend class over a
stand-in of the vendored pipeline.
"""
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.models import JOB_FAILURE, JOB_PENDING, JOB_STALE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.composer import tasks
from wama.composer.function_specs import PIPELINE
from wama.composer.models import ComposerGeneration
from wama.composer.tests_task import _celery_task
from wama.common.tests.helpers import INLINE_CONVERSION, stand_in_conversion

AUTO = 'auto:text-to-music'
SCORE_MODEL = 'huggingface:m-a-p/YuE2-3B'
PLAIN_MODEL = 'composer:musicgen-small'
SCORE = 'X:1\nK:C\nCDEF|GABc|'


class _ScoreEngine:
    """Stand-in of an engine that writes its score before playing it."""
    supports_score_planning = True
    built, unloaded, plans, renders = 0, 0, [], []
    error = None

    def __init__(self):
        type(self).built += 1

    def unload(self):
        _ScoreEngine.unloaded += 1

    def plan_score(self, **kwargs):
        _ScoreEngine.plans.append(kwargs)
        return SCORE

    def generate(self, **kwargs):
        # What the engine READ (a copy handed to it may be gone once the render is over).
        score = kwargs.get('score_path')
        kwargs['score_text'] = Path(score).read_text(encoding='utf-8') if score else None
        _ScoreEngine.renders.append(kwargs)
        if _ScoreEngine.error:
            raise _ScoreEngine.error
        Path(kwargs['output_path']).write_bytes(b'RIFF')


class _PlainEngine:
    """Stand-in of an engine with a single step — every model but YuE2 today."""
    renders = []

    def unload(self):
        pass

    def generate(self, **kwargs):
        _PlainEngine.renders.append(kwargs)
        Path(kwargs['output_path']).write_bytes(b'RIFF')


class _Deferred(Exception):
    """What the stand-in task raises in place of Celery's `Retry`."""


def _deferring_task():
    task = _celery_task()
    task.retry = staticmethod(lambda **kwargs: _Deferred(kwargs))
    return task


#: A model that takes a COVER by its audio (MusicGen Melody, `work_audio`).
COVER_MODEL = 'composer:musicgen-melody'
#: A SOUND EFFECT model (AudioGen, task `text-to-audio`) : no score, no lyrics.
SFX_MODEL = 'composer:audiogen-medium'
ENGINES = {SCORE_MODEL: _ScoreEngine, PLAIN_MODEL: _PlainEngine, COVER_MODEL: _PlainEngine,
           SFX_MODEL: _PlainEngine}
#: What the catalogue says of these models, as their real declarations do : what a process requires
#: from the model is read THERE (`ProcessSpec.needs`, 2026-11-05) — never stood in by a patch.
_PROMPT = {'inputs_required': ['prompt']}
CATALOGUE = {
    # `supports_score_planning` : le fait de SON MOTEUR, que la synchronisation porte sur sa fiche
    # (`apply_engine_flags`, 2026-11-06) — `plan` le lit là, comme la page.
    SCORE_MODEL: {**_PROMPT, 'task': 'text-to-music', 'supports_vocals': True,
                  'inputs_optional': ['work_score'], 'supports_score_planning': True},
    PLAIN_MODEL: {**_PROMPT, 'task': 'text-to-music', 'supports_vocals': False},
    COVER_MODEL: {**_PROMPT, 'task': 'text-to-music', 'supports_vocals': False,
                  'inputs_optional': ['work_audio']},
    SFX_MODEL: {**_PROMPT, 'task': 'text-to-audio', 'supports_vocals': False},
}


def catalogue_rows(**overrides):
    """The catalogue lines of the test models (`CATALOGUE`), a model's capabilities replaced by
    `overrides[key]` when given."""
    from wama.model_manager.models import AIModel
    for key, caps in CATALOGUE.items():
        AIModel.objects.update_or_create(model_key=key, defaults={
            'name': key, 'source': 'composer', 'capabilities': overrides.get(key, caps)})


class PlanThenRenderTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('composer_pipeline', password='x')
        # Les moteurs se résolvent pendant TOUT le test, comme le catalogue le fait en service :
        # l'état d'une card se lit au modèle qu'elle demande (`AppPipeline.still_counts`,
        # 2026-10-21) — hors de ce faux catalogue, la partition « n'aurait plus lieu ».
        engines = mock.patch('wama.common.backends.manager.backend_for_key',
                             side_effect=lambda key: ENGINES.get(key))
        engines.start()
        self.addCleanup(engines.stop)
        catalogue_rows()
        _ScoreEngine.built, _ScoreEngine.plans, _ScoreEngine.renders = 0, [], []
        _ScoreEngine.unloaded, _ScoreEngine.error = 0, None
        _PlainEngine.renders = []

    def _generation(self, **fields):
        fields.setdefault('model', SCORE_MODEL)
        return ComposerGeneration.objects.create(user=self.user, prompt='a calm piano\n[verse]\nla',
                                                 status='RUNNING', **fields)

    def _run(self, gen, drawn=SCORE_MODEL, process=None, clamp=None):
        """Runs the real task body on a FRESH instance (as a worker does) ; the draw, the prompt
        pipeline, the engines and the ETA record are stand-ins. `process` = a BOUNDED run."""
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING')
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.composer.utils.auto_model.resolve_auto_model',
                           return_value=drawn) as draw, \
                mock.patch('wama.common.backends.manager.backend_for_key',
                           side_effect=lambda key: ENGINES.get(key)), \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=lambda app, field, text, **kw: text) as routed, \
                mock.patch('wama.common.utils.model_readiness.warn_if_weights_missing'), \
                mock.patch('wama.composer.utils.model_config.clamp_duration',
                           side_effect=clamp or (lambda value, model_id=None: value)), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run'):
            tasks.compose_task.run.__func__(_celery_task(), gen.pk, process)
        gen = ComposerGeneration.objects.get(pk=gen.pk)
        gen.draw, gen.routed = draw, routed
        return gen

    def _states(self, gen):
        return {row.node_id: row.status for row in process_runs.lines(gen)}

    def test_the_temperature_of_the_card_reaches_the_engine(self):
        """The TEMPERATURE (2026-10-21): set on the card, passed to the engine's render in its
        sampling settings (2026-10-22); left empty, not sent — the engine applies its own."""
        for column, expected in ((0.6, {'temperature': 0.6}), (None, {})):
            with self.subTest(column=column):
                self._run(self._generation(model=PLAIN_MODEL, temperature=column), drawn=PLAIN_MODEL)
                self.assertEqual(expected, _PlainEngine.renders[-1]['sampling'])

    def test_the_seed_of_the_card_reaches_the_score_and_the_render(self):
        """The SEED (2026-10-22): YuE draws its score AND its render with it — the same one."""
        self._run(self._generation(seed=1234))
        self.assertEqual({'seed': 1234}, _ScoreEngine.plans[-1]['sampling'])
        self.assertEqual({'seed': 1234}, _ScoreEngine.renders[-1]['sampling'])

    # ── the two processes ───────────────────────────────────────────────────────────────────
    def test_a_model_that_writes_its_score_runs_plan_then_render(self):
        gen = self._run(self._generation())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertEqual((1, 1), (len(_ScoreEngine.plans), len(_ScoreEngine.renders)))
        self.assertEqual(1, _ScoreEngine.built, 'the engine loaded for the score serves the render')
        self.assertEqual(1, gen.routed.call_count, 'the prompt was routed once per process')

    def test_the_score_is_an_output_of_the_card_and_the_render_follows_it(self):
        from wama.common.utils.media_paths import app_media_dir
        gen = self._run(self._generation())
        home = app_media_dir('composer', self.user.id, 'output')
        self.assertTrue(gen.planned_score.name.startswith(home + '/'), gen.planned_score.name)
        self.assertTrue(gen.planned_score.name.endswith('.abc'))
        self.assertIn(f'/score{gen.pk}_', gen.planned_score.name,
                      'a score is named by its NATURE, not by the verb of the app (audio…)')
        written = Path(self.tmp) / gen.planned_score.name
        self.assertEqual(SCORE, written.read_text(encoding='utf-8'))
        self.assertEqual(str(written), str(Path(_ScoreEngine.renders[0]['score_path'])))
        plan, render, output = (process_runs.line(gen, key) for key in ('plan', 'render', 'output'))
        # The render declares a FINGERPRINT, not a path : the output process may move its file.
        self.assertEqual((gen.planned_score.name, '', gen.audio_output.name),
                         (plan.output_ref, render.output_ref, output.output_ref))
        self.assertEqual(('composer.plan', 'composer.render'),
                         (plan.process_key, render.process_key))

    def test_a_model_with_a_single_step_keeps_a_single_process(self):
        gen = self._run(self._generation(model=PLAIN_MODEL))
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual({'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertFalse(gen.planned_score)
        self.assertIsNone(_PlainEngine.renders[0]['score_path'])

    def _streaming_engine(self, fail=False):
        """An engine that hands the sound it has so far TWICE while it computes (`on_audio`, the
        music contract) — and records what the « Pendant » face serves at those moments."""
        from types import SimpleNamespace

        from django.test import RequestFactory

        from wama.common.utils.preview_utils import _during_preview_data
        test = self

        class _StreamingEngine(_PlainEngine):
            seen = []

            def generate(self, **kwargs):
                import numpy as np
                on_audio = kwargs['on_audio']
                for seconds in (1, 2):
                    if not hasattr(on_audio, 'due') or on_audio.due():
                        on_audio(np.zeros((8000 * seconds, 1), dtype='float32'), 8000)
                    _StreamingEngine.seen.append(_during_preview_data(
                        'composer', SimpleNamespace(pk=test._pk), RequestFactory().get('/')))
                if fail:
                    raise RuntimeError('moteur en panne')
                super().generate(**kwargs)
        _StreamingEngine.seen = []
        ENGINES[PLAIN_MODEL] = _StreamingEngine
        self.addCleanup(ENGINES.__setitem__, PLAIN_MODEL, _PlainEngine)
        return _StreamingEngine

    def test_the_pending_face_is_served_WHILE_the_engine_computes_then_withdrawn(self):
        """2026-10-20 (Fabien : « la preview est censée se charger au fur et à mesure »). The task
        cleared the partial on the line after the engine's single, FINAL call : the face lived for
        milliseconds. Here : a playable file with its wave while the engine runs, gone afterwards."""
        from types import SimpleNamespace

        from django.test import RequestFactory

        from wama.common.utils.preview_utils import _during_preview_data
        engine = self._streaming_engine()
        gen = self._generation(model=PLAIN_MODEL)
        self._pk = gen.pk
        gen = self._run(gen, drawn=PLAIN_MODEL)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        first = engine.seen[0]
        self.assertIsNotNone(first, 'the sound handed by the engine is served at once')
        self.assertIn(f'/partials/during_{gen.pk}.wav?v=', first['url'])
        self.assertTrue(first['peaks'])
        self.assertAlmostEqual(1.0, float(first['duration']), places=1)
        self.assertIsNone(_during_preview_data('composer', SimpleNamespace(pk=gen.pk),
                                               RequestFactory().get('/')),
                          'the Output takes over')
        self.assertFalse(list(Path(self.tmp).rglob(f'during_{gen.pk}.wav')), 'the partial file is gone')

    def test_a_failing_engine_withdraws_its_pending_face_too(self):
        from types import SimpleNamespace

        from django.test import RequestFactory

        from wama.common.utils.preview_utils import _during_preview_data
        self._streaming_engine(fail=True)
        gen = self._generation(model=PLAIN_MODEL)
        self._pk = gen.pk
        gen = self._run(gen, drawn=PLAIN_MODEL)
        self.assertEqual('FAILURE', gen.status)
        self.assertIsNone(_during_preview_data('composer', SimpleNamespace(pk=gen.pk),
                                               RequestFactory().get('/')))
        self.assertFalse(list(Path(self.tmp).rglob(f'during_{gen.pk}.wav')))

    def test_a_score_the_user_gave_is_followed_and_none_is_planned(self):
        gen = self._generation()
        gen.reference_score.save('mine.abc', ContentFile(b'X:1\nK:G\nGABc|'))
        gen = self._run(gen)
        self.assertEqual({'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertEqual([], _ScoreEngine.plans)
        self.assertTrue(_ScoreEngine.renders[0]['score_path'].replace('\\', '/')
                        .endswith(gen.reference_score.name))

    def test_an_old_planned_score_is_not_given_to_a_model_that_takes_none(self):
        """The card moved from a score model to a plain one: its `planned_score` is still in the
        base ; handing it over would make the plain engine refuse the render."""
        gen = self._run(self._generation())
        ComposerGeneration.objects.filter(pk=gen.pk).update(model=PLAIN_MODEL)
        gen = self._run(gen)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertIsNone(_PlainEngine.renders[0]['score_path'])

    # ── what a relaunch replays ─────────────────────────────────────────────────────────────
    def test_a_failed_render_is_relaunched_without_writing_the_score_again(self):
        _ScoreEngine.error = RuntimeError('engine down')
        gen = self._run(self._generation())
        self.assertEqual(('FAILURE', 0), (gen.status, gen.progress))
        # La sortie, PRÉVUE par le lancement, n'a pas joué : son tour n'est pas venu (`plan`).
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_FAILURE, 'output': JOB_PENDING},
                         self._states(gen))
        self.assertTrue(gen.planned_score, 'the score of the process that succeeded was lost')
        _ScoreEngine.error = None
        gen = self._run(gen)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual((1, 2), (len(_ScoreEngine.plans), len(_ScoreEngine.renders)))

    def test_a_render_setting_does_not_replay_the_score(self):
        gen = self._run(self._generation())
        ComposerGeneration.objects.filter(pk=gen.pk).update(duration=45)
        gen.refresh_from_db()
        self.assertEqual(JOB_STALE, PIPELINE.card_state(gen))
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_STALE, 'output': JOB_STALE},
                         self._states(gen))
        gen = self._run(gen)
        self.assertEqual((1, 2), (len(_ScoreEngine.plans), len(_ScoreEngine.renders)))
        self.assertEqual(45, _ScoreEngine.renders[1]['duration'])
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(gen))

    def test_a_new_prompt_replays_both(self):
        gen = self._run(self._generation())
        ComposerGeneration.objects.filter(pk=gen.pk).update(prompt='a fast drum solo')
        gen = self._run(gen)
        self.assertEqual((2, 2), (len(_ScoreEngine.plans), len(_ScoreEngine.renders)))
        self.assertEqual('a fast drum solo', _ScoreEngine.plans[1]['prompt'])

    def test_a_score_corrected_by_hand_is_rendered_without_being_planned_again(self):
        gen = self._run(self._generation())
        (Path(self.tmp) / gen.planned_score.name).write_text(SCORE + 'c4|', encoding='utf-8')
        self.assertEqual(JOB_STALE, PIPELINE.card_state(gen))
        gen = self._run(gen)
        self.assertEqual((1, 2), (len(_ScoreEngine.plans), len(_ScoreEngine.renders)))
        self.assertEqual(SCORE + 'c4|',
                         Path(_ScoreEngine.renders[1]['score_path']).read_text(encoding='utf-8'))

    def test_a_valid_card_relaunched_replays_both_even_after_the_launcher_reset(self):
        from wama.composer.views import _reset_for_relaunch
        gen = self._run(self._generation())
        _reset_for_relaunch(gen)
        gen.save()
        self.assertTrue(gen.planned_score, 'the launcher must not drop the score')
        gen = self._run(gen)
        self.assertEqual((2, 2), (len(_ScoreEngine.plans), len(_ScoreEngine.renders)))

    # ── « auto » ────────────────────────────────────────────────────────────────────────────
    def test_auto_stays_auto_and_each_line_names_the_drawn_model(self):
        gen = self._run(self._generation(model=AUTO))
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual(AUTO, gen.model)
        gen.draw.assert_called_once()
        # A line names the model ITS step employs (2026-12-02) : the output step employs none.
        self.assertEqual({'plan': SCORE_MODEL, 'render': SCORE_MODEL, 'output': ''},
                         {row.node_id: row.model_key for row in process_runs.lines(gen)})

    def test_a_render_replayed_alone_uses_the_model_that_wrote_the_score(self):
        """Under « auto » a relaunch draws again — except when it resumes from a score: another
        draw would hand the score of one model to a model that may not follow it."""
        _ScoreEngine.error = RuntimeError('engine down')
        gen = self._run(self._generation(model=AUTO))
        _ScoreEngine.error = None
        gen = self._run(gen, drawn=PLAIN_MODEL)
        gen.draw.assert_not_called()
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual([], _PlainEngine.renders)
        self.assertEqual(SCORE_MODEL, process_runs.line(gen, 'render').model_key)

    def test_a_full_relaunch_under_auto_draws_again(self):
        """Counter-test: nothing is resumed, so the draw is the draw of the moment."""
        gen = self._run(self._generation(model=AUTO))
        gen = self._run(gen, drawn=PLAIN_MODEL)
        gen.draw.assert_called_once()
        self.assertEqual(1, len(_PlainEngine.renders))

    # ── around the card ─────────────────────────────────────────────────────────────────────
    def test_a_copy_of_the_card_does_not_carry_the_score_of_the_original(self):
        from wama.common.utils.queue_duplication import duplicate_instance
        gen = self._run(self._generation())
        copy = duplicate_instance(gen, for_user=self.user, reset_fields={'status': 'PENDING'},
                                  clear_fields=['audio_output', 'planned_score'])
        self.assertFalse(copy.planned_score)
        self.assertFalse(process_runs.lines(copy).exists(), 'a copy starts with no line')
        with mock.patch('wama.common.backends.manager.backend_for_key',
                        side_effect=lambda key: ENGINES.get(key)):
            self.assertEqual(['plan', 'render', 'output'],
                             [spec.key for spec in PIPELINE.steps_to_run(copy, SCORE_MODEL)])

    def test_removing_the_card_frees_the_score_like_its_audio(self):
        from wama.common.services.released_files import freed_by
        gen = self._run(self._generation())
        self.assertIn(gen.planned_score.name, [str(name) for name in freed_by([gen])])


class TheCardAndTheGraphicsCardTest(TestCase):
    """What the first REAL YuE2 generation showed on 2026-10-02 (element #281): the composer
    told the skeleton nothing about its need, so it started on a full card and ran out of memory ;
    and nobody released its engine, so the NEXT task of the worker ran out of memory too."""

    setUp = PlanThenRenderTest.setUp
    _generation = PlanThenRenderTest._generation
    _run = PlanThenRenderTest._run

    def test_the_engine_is_released_after_a_success(self):
        self._run(self._generation())
        self.assertEqual((1, 1), (_ScoreEngine.built, _ScoreEngine.unloaded))
        self.assertEqual({}, tasks._OPEN_BACKENDS)

    def test_the_engine_is_released_after_a_failure(self):
        _ScoreEngine.error = RuntimeError('CUDA out of memory')
        gen = self._run(self._generation())
        self.assertEqual('FAILURE', gen.status)
        self.assertEqual(1, _ScoreEngine.unloaded, 'a failed launch left its engine in the worker')
        self.assertEqual({}, tasks._OPEN_BACKENDS)

    def test_an_engine_that_cannot_unload_is_told_and_does_not_break_the_task(self):
        with mock.patch.object(_ScoreEngine, 'unload', side_effect=RuntimeError('stuck')), \
                self.assertLogs('wama.composer.tasks', level='WARNING'):
            gen = self._run(self._generation())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)

    def test_the_need_is_the_one_of_the_model_of_this_launch(self):
        """The skeleton derives the need from the model the task gives it (`model_key`, the draw
        of THIS launch) — the composer no longer copies the rule (2026-10-14)."""
        from wama.common.utils.task_skeleton import _vram_need
        gen = self._generation(model=AUTO)
        with mock.patch('wama.composer.utils.auto_model.resolve_auto_model',
                        return_value=SCORE_MODEL), \
                mock.patch('wama.common.utils.auto_model.vram_needed_gb',
                           return_value=7.3) as need, \
                mock.patch('wama.common.services.resource_governor.resident_here_gb',
                           return_value=0.0):
            self.assertEqual(7.3, _vram_need(gen, None, tasks._model_key(gen)))
        need.assert_called_once()
        self.assertEqual(need.call_args.args, (SCORE_MODEL,))   # `offload=` suit le backend

    def test_a_card_that_does_not_fit_now_waits_instead_of_starting(self):
        gen = self._generation()
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.common.backends.manager.backend_for_key',
                           side_effect=lambda key: ENGINES.get(key)), \
                mock.patch('wama.common.utils.auto_model.vram_needed_gb', return_value=7.3), \
                mock.patch('wama.common.services.resource_governor.effective_free_gb',
                           return_value=2.0), \
                mock.patch('wama.common.services.resource_governor.fits_alone',
                           return_value=True), \
                mock.patch('wama.common.services.resource_governor.release_granted',
                           return_value=None), \
                mock.patch('wama.common.services.resource_governor.holders_summary',
                           return_value='un modele de transcription'):
            with self.assertRaises(_Deferred):
                tasks.compose_task.run.__func__(_deferring_task(), gen.pk)
        gen.refresh_from_db()
        self.assertEqual('AWAITING_RESOURCES', gen.status)
        self.assertEqual((0, []), (_ScoreEngine.built, _ScoreEngine.plans),
                         'the engine was loaded although the card had no room')
        # Since 2026-10-14 the wait is decided at the PROCESS (the governor at the grain of the
        # pipeline step): the first GPU process says it waits on its own line, nothing ran.
        states = {row.node_id: row.status for row in process_runs.lines(gen)}
        self.assertEqual('AWAITING_RESOURCES', states.pop('plan'))
        self.assertTrue(all(s == 'PENDING' for s in states.values()), states)


class TheCardShowsItsProcessesTest(TestCase):
    """P5 on the pilot: the composer card carries the common strip and the shown state."""

    setUp = PlanThenRenderTest.setUp
    _generation = PlanThenRenderTest._generation
    _run = PlanThenRenderTest._run

    def _card(self, gen):
        from django.template.loader import render_to_string
        from wama.composer.views import _decorate_generation
        return render_to_string('composer/_generation_card.html',
                                {'elem': _decorate_generation(gen), 'card_label': ''})

    def test_the_card_of_a_score_model_shows_its_two_processes(self):
        gen = self._run(self._generation())
        html = self._card(gen)
        self.assertIn('data-process="plan"', html)
        self.assertIn('data-process="render"', html)
        self.assertIn('Partition', html)
        self.assertIn('data-status="SUCCESS"', html)

    def test_a_stale_render_is_shown_on_the_card_while_the_element_stays_successful(self):
        gen = self._run(self._generation())
        ComposerGeneration.objects.filter(pk=gen.pk).update(duration=45)
        gen.refresh_from_db()
        html = self._card(gen)
        self.assertEqual('SUCCESS', gen.status, 'the element keeps its five states (P2 frontier)')
        self.assertIn('data-status="STALE"', html)
        self.assertIn('Périmé', html)
        self.assertIn('Recalculer ce qui est périmé', html, 'the cycle button reads the shown state')

    def test_each_process_has_its_own_gear_scoped_to_what_it_watches(self):
        """⚙ par process (P5) : the same `.settings-btn` as the card, with `data-only` = the
        settings the process WATCHES — the render's gear shows the duration, the plan's does not."""
        import re
        gen = self._run(self._generation())
        html = self._card(gen)
        gears = dict(re.findall(r'settings-btn wcv3-proc-settings"[^>]*data-process="(\w+)"[^>]*data-only="([^"]*)"', html))
        # Every step shows since 2026-11-07, each with its gear — those that do not take place too.
        from wama.composer.function_specs import PIPELINE
        self.assertEqual({spec.key for spec in PIPELINE.specs}, set(gears))
        self.assertIn('output_format', gears['output'].split(','))
        self.assertNotIn('output_format', gears['render'].split(','))
        self.assertIn('duration', gears['render'].split(','))
        self.assertNotIn('duration', gears['plan'].split(','))
        self.assertIn('prompt', gears['plan'].split(','))
        # « Paroles écrites » (2026-11-08, Fabien) : its gear holds what it writes — the lyrics,
        # with their ✍️ button —, which does not stale it.
        self.assertIn('lyrics', gears['write_lyrics'].split(','))
        self.assertNotIn('lyrics', PIPELINE.watched_of(PIPELINE.spec('write_lyrics')))

    def test_under_auto_the_output_score_has_its_checkbox_on_the_card(self):
        """2026-10-26, Fabien : « je ne vois pas le process "Partition de sortie" sur la card,
        uniquement dans les réglages ». Under « auto » it takes place whatever the draw (no
        `applies`), so the strip shows it — and the card passes its settings route, which is what
        makes the checkbox. Availability (a full-score model installed) is not what is tested."""
        from unittest import mock
        from django.urls import reverse
        from wama.composer.function_specs import PIPELINE
        gen = ComposerGeneration.objects.create(user=self.user, prompt='a calm piano',
                                                model='auto', status='PENDING')
        with mock.patch.object(PIPELINE, 'can_run', lambda spec: True):
            html = self._card(gen)
        self.assertIn('data-process="rendered_parts"', html)
        self.assertRegex(html, r'wcv3-proc-toggle"[^>]*data-toggle-field="extract_rendered_parts"'
                               r'[^>]*data-settings-url="' + reverse('composer:update_settings',
                                                                     args=[gen.pk]) + '"')
        self.assertIn(PIPELINE.spec('rendered_parts').label, html)

    def test_the_strip_folds_what_the_inputs_make_useless_even_under_auto(self):
        """2026-11-08, Fabien : « si on génère la partition et les paroles, la partie cover pourrait
        ne pas être affichée ». A card WITHOUT a cover audio, under « auto » : the three readings of
        the input fold, whatever the draw — but the composed score, which the draw decides, stays.
        Counter-proof : the same card WITH a cover audio shows its readings."""
        from unittest import mock
        from wama.common.services.process_pipeline import card_view
        from wama.composer.function_specs import PIPELINE
        gen = ComposerGeneration.objects.create(user=self.user, prompt='a calm piano',
                                                model='auto', status='PENDING')
        with mock.patch.object(PIPELINE, 'can_run', lambda spec: True):
            folded = {r['key'] for r in card_view(gen)[0] if r['hidden']}
            self.assertTrue({'extract_score', 'parts', 'extract_lyrics'} <= folded, folded)
            self.assertNotIn('plan', folded, 'the draw decides the composed score : not folded')
            gen.melody_reference.name = 'composer/input/cover.wav'
            gen.save(update_fields=['melody_reference'])
            folded = {r['key'] for r in card_view(gen)[0] if r['hidden']}
        self.assertFalse({'extract_score', 'parts', 'extract_lyrics'} & folded, folded)

    def test_a_single_step_model_shows_the_render_then_the_output_and_no_score(self):
        gen = ComposerGeneration.objects.create(user=self.user, prompt='a calm piano',
                                                model=PLAIN_MODEL, status='PENDING')
        html = self._card(gen)
        self.assertIn('data-process="render" data-state="active"', html)
        self.assertIn('data-process="output" data-state="active"', html)
        # Shown since 2026-11-07, « sans objet » and without ▶ : this model does not write a score.
        self.assertIn('data-process="plan" data-state="na"', html)
        self.assertNotRegex(html, r'wcv3-proc-run"[^>]*data-process="plan"')
        self.assertIn('data-status="PENDING"', html)

    def test_without_rendering_only_the_scores_of_the_input_take_place(self):
        """2026-11-07, Fabien : « si je veux seulement récupérer la partition d'un fichier audio ou
        d'une vidéo youtube […] sans forcément générer un cover ». The render switched off, what
        reads only it — the output, the output score and lyrics — does not take place either
        (`starved`) : the card asks for its input scores alone, and says why the rest is off."""
        from unittest import mock
        from wama.composer.function_specs import PIPELINE
        catalogue_rows()
        gen = ComposerGeneration.objects.create(user=self.user, prompt='', model=PLAIN_MODEL,
                                                generate_audio=False, extract_parts=True,
                                                extract_rendered_parts=True,
                                                extract_reduced_score=True,
                                                source_url='https://www.youtube.com/watch?v=abc')
        with mock.patch.object(PIPELINE, 'can_run', lambda spec: True):
            steps = [spec.key for spec in PIPELINE.applicable(gen, PLAIN_MODEL)]
            rows = {r['key']: (r['state'], r['reason']) for r in PIPELINE.card_rows(gen, PLAIN_MODEL)}
        self.assertEqual(['extract_score', 'parts'], [s for s in steps if s not in ('extract_lyrics',)])
        self.assertNotIn('render', steps)
        self.assertEqual('off', rows['render'][0])
        for key in ('output', 'rendered_parts'):
            with self.subTest(step=key):
                self.assertEqual(('na', PIPELINE.REASONS['starved']), rows[key])

    def test_the_progress_view_carries_the_processes(self):
        from django.test import Client
        from django.urls import reverse
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import GROUP_PREFIX
        gen = self._run(self._generation())
        # La vue est derrière le portier d'accès aux apps : le compte doit porter un rôle.
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')[0])
        client = Client(HTTP_HOST='localhost')
        client.force_login(self.user)
        with mock.patch('wama.common.backends.manager.backend_for_key',
                        side_effect=lambda key: ENGINES.get(key)):
            payload = client.get(reverse('composer:progress', args=[gen.pk])).json()
        # Every step is carried (2026-11-07) ; those that ran are the active ones.
        self.assertEqual(['plan', 'render', 'output'],
                         [p['key'] for p in payload['processes'] if p['state'] == 'active'])
        self.assertEqual('SUCCESS', payload['shown_state'])


class TheRunButtonPerProcessTest(TestCase):
    """P5, ▶ par process on the pilot: the strip carries one ▶ per process, the route launches a
    BOUNDED run (this process, its stale upstream only — never its downstream), and the reset
    spares the outputs of the other processes."""

    setUp = PlanThenRenderTest.setUp
    _generation = PlanThenRenderTest._generation
    _run = PlanThenRenderTest._run
    _states = PlanThenRenderTest._states
    _card = TheCardShowsItsProcessesTest._card

    def _press(self, gen, process):
        """Presses the ▶ of one process as the browser does (route + task sent, not run)."""
        from types import SimpleNamespace
        from django.contrib.auth.models import Group
        from django.test import Client
        from django.urls import reverse
        from wama.accounts.permissions import GROUP_PREFIX
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')[0])
        client = Client(HTTP_HOST='localhost')
        client.force_login(self.user)
        with mock.patch('wama.composer.tasks.compose_task.apply_async',
                        return_value=SimpleNamespace(id='t-bounded')) as sent, \
                mock.patch('wama.common.backends.manager.backend_for_key',
                           side_effect=lambda key: ENGINES.get(key)):
            r = client.post(reverse('composer:start_process', args=[gen.pk, process]))
        gen.refresh_from_db()
        return r, sent

    def test_a_duplicate_starts_without_any_output_of_its_processes(self):
        """⧉ « Dupliquer » : la copie repart sans résultat — rendu, partitions écrite, extraite et
        complète (`parts_score` manquait à `clear_fields` jusqu'au 2026-10-21)."""
        from django.contrib.auth.models import Group
        from django.test import Client
        from django.urls import reverse
        from wama.accounts.permissions import GROUP_PREFIX
        gen = self._run(self._generation())
        parts = gen.planned_score.name.replace('.abc', '_parts.abc')
        ComposerGeneration.objects.filter(pk=gen.pk).update(parts_score=parts)
        # La partition complète, rendue par SON process (une ligne qui la désigne) — l'option est
        # retirée depuis : c'est un ancien résultat, que la copie ne garde pas non plus.
        process_runs.succeed(gen, 'parts', output_ref=parts)
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')[0])
        client = Client(HTTP_HOST='localhost')
        client.force_login(self.user)
        self.assertEqual(200, client.post(reverse('composer:duplicate', args=[gen.pk])).status_code)
        copy = ComposerGeneration.objects.exclude(pk=gen.pk).get(user=self.user)
        self.assertEqual([], [f for f in ('audio_output', 'planned_score', 'extracted_score',
                                          'parts_score') if getattr(copy, f)])

    def test_the_strip_carries_a_run_button_per_process(self):
        gen = self._run(self._generation())
        html = self._card(gen)
        for key in ('plan', 'render'):
            self.assertRegex(html, rf'wcv3-proc-run"[^>]*data-id="{gen.pk}"[^>]*data-process="{key}"')

    def test_pressing_the_render_button_keeps_the_score_and_replays_only_the_render(self):
        gen = self._run(self._generation())
        self.assertTrue(gen.planned_score and gen.audio_output)
        r, sent = self._press(gen, 'render')
        self.assertEqual((r.status_code, r.json()['process']), (200, 'render'))
        self.assertEqual(sent.call_args.kwargs.get('kwargs'), {'process': 'render'},
                         'the task is sent BOUNDED to this process')
        self.assertEqual(gen.status, 'RUNNING')
        self.assertTrue(gen.planned_score, 'the score is NOT an output of the render: it stays')
        self.assertFalse(gen.audio_output, 'the audio is replaced, like any relaunch')
        gen = self._run(gen, process='render')
        self.assertEqual((len(_ScoreEngine.plans), len(_ScoreEngine.renders)), (1, 2))
        self.assertEqual(self._states(gen), {'plan': JOB_SUCCESS, 'render': JOB_SUCCESS,
                                             'output': JOB_STALE},
                         'a bounded run never plays its downstream : the output goes stale')

    def test_pressing_the_score_button_clears_the_score_but_keeps_the_audio(self):
        gen = self._run(self._generation())
        audio = gen.audio_output.name
        r, _sent = self._press(gen, 'plan')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(gen.planned_score, 'the output of the relaunched process is replaced')
        self.assertEqual(gen.audio_output.name, audio, 'relaunching the score does not take the audio')
        gen = self._run(gen, process='plan')
        self.assertEqual((len(_ScoreEngine.plans), len(_ScoreEngine.renders)), (2, 1),
                         'the downstream is NOT replayed by a bounded run')
        self.assertEqual(gen.audio_output.name, audio)

    def test_an_unknown_process_or_one_without_object_here_is_refused_and_nothing_is_sent(self):
        gen = self._run(self._generation())
        r, sent = self._press(gen, 'mix')
        self.assertEqual(r.status_code, 400)
        self.assertIn('inconnu', r.json()['error'])
        sent.assert_not_called()
        plain = ComposerGeneration.objects.create(user=self.user, prompt='a calm piano',
                                                  model=PLAIN_MODEL, status='PENDING')
        r, sent = self._press(plain, 'plan')
        self.assertEqual(r.status_code, 400)
        self.assertIn("n'a pas lieu", r.json()['error'])
        sent.assert_not_called()
        self.assertEqual(plain.status, 'PENDING', 'a refused press changes nothing on the card')


class ThePipelineIsInTheCatalogueTest(SimpleTestCase):
    """Decision n°11: written like the cam_analyzer's — and exported like it."""

    def test_each_process_is_a_function_of_the_catalogue_bound_to_the_app(self):
        from wama.common.catalog import function_catalog as fc
        for spec in PIPELINE.specs:
            declared = fc.get(PIPELINE.function_key(spec))
            self.assertIsNotNone(declared, spec.key)
            self.assertEqual((fc.Binding.APP, 'composer'), (declared.binding, declared.app))

    def test_the_pipeline_is_extracted_as_a_valid_manifest_of_the_media_world(self):
        from wama.common.manifests.ingest import extract, validate
        manifest = extract('pipeline', 'composer')
        self.assertIsNotNone(manifest, 'the registry is not a pipeline source')
        self.assertEqual([], validate(manifest))
        self.assertEqual('media', manifest['world'])
        # The separated stems (2026-11-12) first : the input alone decides, nothing reads them.
        # The remix (2026-11-16) right after them, which it reads.
        self.assertEqual([('separate', 'composer.separate'), ('remix', 'composer.remix'),
                          ('extract_score', 'composer.extract_score'), ('parts', 'composer.parts'),
                          ('extract_lyrics', 'composer.extract_lyrics'),
                          ('write_lyrics', 'composer.write_lyrics'),
                          ('plan', 'composer.plan'), ('render', 'composer.render'),
                          ('output', 'composer.output'),
                          ('rendered_score', 'composer.rendered_score'),
                          ('rendered_parts', 'composer.rendered_parts'),
                          ('rendered_lyrics', 'composer.rendered_lyrics')],
                         [(node['id'], node['function']) for node in manifest['body']['nodes']])
        # Two ALTERNATIVE upstreams of the render (2026-10-03): the score comes from the cover
        # audio, or from the prompt. The full score of the INPUT (2026-10-26) reads the cover and
        # feeds nothing : no link ; the score of the RENDER is a branch of it, beside the output.
        # The lyrics of the input (2026-11-03) take the sections of the score and feed what sings
        # them ; those of the output are a branch of the render.
        links = {(link['from'], link['to']) for link in manifest['body']['links']}
        # The written lyrics (2026-11-08) come after the heard ones and before the composed score.
        # Since 2026-11-08 (Fabien : lyrics and scores on one level) the lyrics of the input no
        # longer hang on the reduced score : declared after it, they still run after it.
        self.assertLess([s.key for s in PIPELINE.ordered()].index('extract_score'),
                        [s.key for s in PIPELINE.ordered()].index('extract_lyrics'))
        self.assertEqual({('extract_lyrics', 'plan'),
                          ('extract_lyrics', 'write_lyrics'), ('write_lyrics', 'plan'),
                          ('write_lyrics', 'render'),
                          ('extract_score', 'render'), ('extract_lyrics', 'render'), ('plan', 'render'),
                          ('render', 'output'), ('render', 'rendered_parts'), ('render', 'rendered_lyrics'),
                          # Sa partition réduite (2026-11-08, la symétrie) : une branche du rendu.
                          ('render', 'rendered_score'),
                          # La refusion lit les pistes séparées (2026-11-16).
                          ('separate', 'remix'),
                          # Le cover reprend l'entrée OU la refusion (2026-11-18) : son audio et
                          # celui de la partition réduite qu'il suit, aiguillés (`cover_from_remix`).
                          ('remix', 'extract_score'), ('remix', 'render')},
                         links)

    def test_the_export_command_lists_it(self):
        from wama.common.management.commands.manifest_export import _pipeline_keys
        self.assertIn('composer', _pipeline_keys())

    def test_the_task_has_a_glue_for_every_process(self):
        self.assertEqual({'separate', 'remix', 'extract_score', 'extract_lyrics', 'write_lyrics', 'plan',
                          'render', 'output', 'parts', 'rendered_score', 'rendered_parts',
                          'rendered_lyrics'},
                         {spec.key for spec in PIPELINE.specs})
        for spec in PIPELINE.specs:
            self.assertTrue(callable(getattr(tasks, f'_{spec.key}')), spec.key)


class _Planned:
    def __init__(self, abc):
        self.abc = abc


class _Song:
    audio, sample_rate = [0.0], 48000

    def save(self, path):
        Path(path).write_bytes(b'RIFF')
        return path


class _VendoredPipeline:
    """Stand-in of `yue2.pipeline.YuE2Pipeline`: `plan()` and the call that takes `abc=`."""

    def __init__(self):
        self.planned, self.called = [], []

    def plan(self, **kwargs):
        self.planned.append(kwargs)
        return _Planned(SCORE)

    def __call__(self, **kwargs):
        self.called.append(kwargs)
        return _Song()


class TheEngineSaysItPlansTest(SimpleTestCase):
    """The REAL backend class, over a stand-in of its vendored pipeline."""

    def _backend(self):
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        backend = YuE2Backend()
        backend._pipeline, backend._warm = _VendoredPipeline(), True
        return backend

    def test_yue2_says_it_and_the_other_music_engines_do_not(self):
        from wama.common.backends.base import BaseModelBackend
        from wama.common.backends.music_generation_base import MusicGenerationBackend
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        from wama.common.utils.model_capabilities import declared_engine_flag
        self.assertTrue(declared_engine_flag(YuE2Backend, 'supports_score_planning'))
        self.assertFalse(BaseModelBackend.supports_score_planning)
        self.assertFalse(MusicGenerationBackend.supports_score_planning)

    def test_the_flag_is_in_the_common_vocabulary(self):
        from wama.common.utils import model_capabilities
        self.assertIn('supports_score_planning', model_capabilities.CANONICAL_CAPABILITIES)

    def test_the_synchronisation_writes_the_engine_step_on_its_catalogue_line(self):
        """2026-11-06 : `plan` lisait la classe du moteur, la page ne pouvait donc pas le savoir. Le
        fait du moteur va sur la fiche (`apply_engine_flags`) ; un moteur qui ne le déclare pas ne
        l'affirme pas — le défaut du contrat n'écrase rien."""
        from wama.common.backends.audiocraft_backend import AudioCraftBackend
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        from wama.common.utils.model_capabilities import apply_engine_flags
        self.assertIs(True, apply_engine_flags({'task': 'text-to-music'}, YuE2Backend)['supports_score_planning'])
        self.assertNotIn('supports_score_planning', apply_engine_flags({'task': 'text-to-music'},
                                                                       AudioCraftBackend))


    def test_the_score_comes_from_the_plan_step_of_the_vendored_pipeline(self):
        backend = self._backend()
        text = backend.plan_score(model_id='YuE2-3B', prompt='a calm piano\n[verse]\nla la')
        self.assertEqual(SCORE, text)
        asked = backend._pipeline.planned[0]
        self.assertEqual(('a calm piano', '[verse]\nla la', 'full', backend.SEED),
                         (asked['style'], asked['lyrics'], asked['cot'], asked['seed']))
        self.assertEqual([], backend._pipeline.called, 'planning must not render')

    def test_the_render_hands_the_planned_score_back_to_the_pipeline(self):
        with tempfile.TemporaryDirectory() as folder:
            score = Path(folder) / 'score.abc'
            score.write_text(SCORE, encoding='utf-8')
            backend = self._backend()
            backend.generate(model_id='YuE2-3B', prompt='a calm piano\n[verse]\nla la',
                             duration=30, output_path=str(Path(folder) / 'out.wav'),
                             score_path=str(score))
            given = backend._pipeline.called[0]
            self.assertEqual((SCORE, backend.SEED), (given['abc'], given['seed']))
            self.assertEqual([], backend._pipeline.planned)

    def test_unloading_closes_the_pipeline_and_gives_the_process_its_cap_back(self):
        """The vendored pipeline lowers the cap of the PROCESS when it is built ; unloading must
        hand back the governor's cap, not 1.0 — without it an allocation beyond the card spills
        into host RAM under WSL2 instead of failing."""
        import torch
        from wama.common.services.resource_governor import ALLOCATOR_CAP_FRACTION
        backend = self._backend()
        pipeline = backend._pipeline
        pipeline.closed = 0

        def close():
            pipeline.closed += 1
        pipeline.close = close
        with mock.patch.object(torch.cuda, 'is_available', return_value=True), \
                mock.patch.object(torch.cuda, 'is_initialized', return_value=True), \
                mock.patch.object(torch.cuda, 'set_per_process_memory_fraction') as cap, \
                mock.patch.object(torch.cuda, 'empty_cache') as emptied:
            backend.unload()
        self.assertEqual(1, pipeline.closed)
        self.assertFalse(backend.is_loaded)
        self.assertIsNone(backend._pipeline)
        cap.assert_called_once_with(ALLOCATOR_CAP_FRACTION)
        emptied.assert_called()        # by the engine, then by the contract (`_wrap_unload`, 2026-12-29)

    def test_an_engine_that_does_not_plan_says_so(self):
        from wama.common.backends.music_generation_base import MusicGenerationBackend
        with self.assertRaisesMessage(NotImplementedError, 'supports_score_planning'):
            MusicGenerationBackend.plan_score(mock.Mock(), 'm', 'a prompt')


class WhatTheModelDoesIsReadOnItsCatalogueLineTest(TestCase):
    """2026-11-06, Fabien : « tu es sûr pour le composer ? on ne laisse pas de trou ». Écrire la
    partition et l'extraire jugeaient encore le modèle dans le code (la classe du moteur, deux
    lectures des entrées). Ce qu'ils exigent est une DONNÉE (`ProcessSpec.needs`) lue sur la fiche du
    catalogue — la même que la page lit — et le moteur résolu n'y entre plus."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('composer_needs', password='x')
        # Aucun moteur ne se résout : seule la fiche peut répondre.
        engines = mock.patch('wama.common.backends.manager.backend_for_key', return_value=None)
        engines.start()
        self.addCleanup(engines.stop)

    def _takes_place(self, process, model, **fields):
        gen = ComposerGeneration.objects.create(user=self.user, prompt='a calm piano', model=model,
                                                **fields)
        with mock.patch('wama.composer.utils.model_choice.score_extraction_available',
                        return_value=True):
            return PIPELINE.takes_place(PIPELINE.spec(process), gen, model)

    def test_writing_the_score_follows_the_line_not_the_engine_class(self):
        catalogue_rows()
        self.assertTrue(self._takes_place('plan', SCORE_MODEL))
        self.assertFalse(self._takes_place('plan', PLAIN_MODEL))
        catalogue_rows(**{SCORE_MODEL: {k: v for k, v in CATALOGUE[SCORE_MODEL].items()
                                        if k != 'supports_score_planning'}})
        self.assertFalse(self._takes_place('plan', SCORE_MODEL), 'an absent capability is not served')

    def test_extracting_the_score_needs_a_model_that_follows_it_without_taking_the_audio(self):
        catalogue_rows()
        cover = {'source_url': 'https://example.org/song.mp3'}
        self.assertTrue(self._takes_place('extract_score', SCORE_MODEL, **cover))
        self.assertFalse(self._takes_place('extract_score', COVER_MODEL, **cover), 'it takes the audio itself')
        self.assertFalse(self._takes_place('extract_score', SCORE_MODEL), 'no song to cover')
        both = {**CATALOGUE[SCORE_MODEL], 'inputs_optional': ['work_score', 'work_audio']}
        catalogue_rows(**{SCORE_MODEL: both})
        self.assertFalse(self._takes_place('extract_score', SCORE_MODEL, **cover),
                         'a model that takes the audio is given the audio')
        self.assertTrue(self._takes_place('plan', SCORE_MODEL, **cover),
                        'no extraction : its alternative, writing the score, takes place')
        # Autonomous since 2026-11-07 (Fabien) : the user's switch asks for it under ANY music model.
        catalogue_rows()
        self.assertTrue(self._takes_place('extract_score', COVER_MODEL, extract_reduced_score=True,
                                          **cover))
        self.assertTrue(self._takes_place('extract_score', PLAIN_MODEL, extract_reduced_score=True,
                                          **cover), 'nothing to render with it : still a score of the input')

    def test_no_process_of_the_composer_judges_its_model_in_code_any_more(self):
        """The judgements that were code (`plans_a_score`, `covers_audio_by_score`) are gone."""
        from wama.composer import function_specs
        from wama.composer.utils import model_choice
        self.assertFalse(hasattr(function_specs, 'plans_a_score'))
        self.assertFalse(hasattr(model_choice, 'covers_audio_by_score'))
        self.assertEqual(function_specs.PLANS_A_SCORE, PIPELINE.spec('plan').needs)
        # Since 2026-11-07 the reduced score is the user's switch, IMPOSED by such a model.
        self.assertEqual(function_specs.COVERS_BY_SCORE, PIPELINE.spec('extract_score').required_by)
        self.assertEqual(function_specs.MAKES_MUSIC, PIPELINE.spec('extract_score').needs)


class TheOutputProcessTest(TestCase):
    """The composer's fourth process, « output » (common brick) : changing the format or the quality
    replays the output ALONE, from the WAV the render left — measured for real on 2026-10-03."""

    setUp = PlanThenRenderTest.setUp
    _generation = PlanThenRenderTest._generation
    _states = PlanThenRenderTest._states

    _convert = staticmethod(stand_in_conversion)

    def _run(self, gen, **settings):
        ComposerGeneration.objects.filter(pk=gen.pk).update(**settings)
        with mock.patch(INLINE_CONVERSION,
                        side_effect=self._convert):
            return PlanThenRenderTest._run(self, gen, drawn=PLAIN_MODEL)

    def _on_disk(self, gen):
        import os
        folder = os.path.dirname(os.path.join(self.tmp, gen.audio_output.name))
        return sorted(os.listdir(folder))

    def test_changing_the_format_replays_the_output_alone_and_keeps_the_wav(self):
        gen = self._run(self._generation(model=PLAIN_MODEL))
        self.assertEqual({'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        gen = self._run(gen, output_format='mp3')
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual(1, len(_PlainEngine.renders), 'the music was NOT rendered again')
        self.assertTrue(gen.audio_output.name.endswith('.mp3'), gen.audio_output.name)
        self.assertEqual(2, len(self._on_disk(gen)), self._on_disk(gen))
        gen = self._run(gen, output_format='original')
        self.assertEqual(1, len(_PlainEngine.renders))
        self.assertTrue(gen.audio_output.name.endswith('.wav'))
        self.assertEqual([], gen.native_outputs)
        self.assertEqual(1, len(self._on_disk(gen)), self._on_disk(gen))

    def test_a_duration_the_render_adjusts_itself_does_not_make_it_stale(self):
        """Measured for real (2026-10-03) : the model's floor moved 5 s to 10 s, the render wrote
        it into the setting it watches — and was « stale » the moment it succeeded, so the next
        launch rendered again for a change of FORMAT."""
        floor = lambda value, model_id=None: max(value, 10)   # noqa: E731
        gen = self._generation(model=PLAIN_MODEL, duration=5)
        gen = PlanThenRenderTest._run(self, gen, drawn=PLAIN_MODEL, clamp=floor)
        self.assertEqual(10, gen.duration)
        self.assertEqual({'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(gen))
        ComposerGeneration.objects.filter(pk=gen.pk).update(output_format='mp3')
        with mock.patch(INLINE_CONVERSION,
                        side_effect=self._convert):
            gen = PlanThenRenderTest._run(self, gen, drawn=PLAIN_MODEL, clamp=floor)
        self.assertEqual(1, len(_PlainEngine.renders), 'only the output was played again')

    def test_a_new_duration_renders_again_and_replaces_everything(self):
        gen = self._run(self._generation(model=PLAIN_MODEL), output_format='mp3')
        gen = self._run(gen, duration=45)
        self.assertEqual(2, len(_PlainEngine.renders))
        self.assertTrue(gen.audio_output.name.endswith('.mp3'))
        self.assertEqual(2, len(self._on_disk(gen)), self._on_disk(gen))
