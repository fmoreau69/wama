"""The governor at the grain of the PROCESS, and each process on ITS queue (2026-10-14).

Decision of Fabien, the same day: « declare to the governor the steps of a card's pipeline, not
the whole process of an app's card » — a long CPU conversion must not reserve the GPU queue, an
AI post-processing must not go around it. The route had it written (`ROUTE §10.6` 4.5: « waiting
for resources (governor), ETA per process »; nuance of 15/09: `vram_needed` « at the grain of the
process »); only the ETA had been delivered.

What these guards hold:
- only a process that uses the card (`ProcessSpec.gpu`) is declared running to the governor, and
  only while it runs; a CPU process never waits for VRAM;
- the VRAM need is the declared one, otherwise the one of the card's model in the catalogue,
  minus what THIS worker already holds of it (the composer's render follows its score on the same
  model: without that, it would wait forever for what it holds);
- a process delivered on the wrong queue is handed over to its own (`task.retry(queue=…)`) with
  an explicit priority — never as a failure — and the next delivery resumes there: nothing
  replayed, the bar, the measured seconds and the employed models of the launch carried over;
- the flag is coherent with what the catalogue says of the function (`gpu`, `llm`, `tts` tags),
  for every real app.

No GPU, no Redis: the probe is simulated, the registry is the fake Redis.
"""
import os
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama.common.models import JOB_PENDING, JOB_SUCCESS, ProcessRun
from wama.common.services import process_runs
from wama.common.services import resource_governor as gov
from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
from wama.common.tests.tests_queue_delete_contract import _instance
from wama.common.tests.tests_task_skeleton_contract import _adopters
from wama.common.tests.tests_vram_ledger import _FauxRedis

#: Catalogue tags that say a function uses the card — directly, or through a local service.
GPU_TAGS = {'gpu', 'llm', 'tts'}


class _Resent(Exception):
    """What a fake `task.retry` returns: the skeleton raises it."""


def _task(queue='', retries=0, priority=None):
    """A bound-task double: its delivery (queue, priority) and the re-deliveries it asked for."""
    sent = []
    info = {'routing_key': queue, 'priority': priority} if queue else {}

    class _T:
        class request:
            id = 'task-governance'
            delivery_info = info
        request.retries = retries

        @staticmethod
        def retry(**options):
            sent.append(options)
            return _Resent(options)
    return _T, sent


class _Base(TestCase):

    def setUp(self):
        self.app, self.model = _adopters()[0]
        self.redis = _FauxRedis()
        for patch in (mock.patch.object(gov, '_redis', return_value=self.redis),
                      mock.patch.object(gov, 'total_vram_gb', return_value=24.0),
                      mock.patch('wama.common.utils.task_skeleton.close_old_connections')):
            patch.start()
            self.addCleanup(patch.stop)
        self.calls, self.seen = [], {}
        # `enhance` employs THE card's model (`card_model`): since 2026-12-10 only such a process
        # inherits that model's need — another one waits for the model its glue names.
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('convert', share=1),
            ProcessSpec('enhance', depends_on=('convert',), gpu=True, share=3, card_model=True),
        ), label='Demo')

    def _element(self, name):
        user = get_user_model().objects.create_user(name, password='x')
        item = _instance(self.model, user)
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        return item

    def _glue(self, key):
        def glue(element, ctx):
            self.calls.append(key)
            self.seen[key] = [(t['app'], t.get('process')) for t in gov.running_tasks()]
            return {'models': [f'family:{key}']}
        return glue

    def _run(self, item, task, free=24.0, **kwargs):
        from wama.common.utils.task_skeleton import run_item_task
        processes = {spec.key: self._glue(spec.key) for spec in self.pipeline.specs}
        with mock.patch.object(gov, 'effective_free_gb', return_value=free), \
                mock.patch.object(gov, 'release_granted', return_value=None), \
                mock.patch.object(gov, 'holders_summary', return_value=''):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes, **kwargs)
        return self.model.objects.get(pk=item.pk)

    def _states(self, item):
        return {row.node_id: row.status for row in process_runs.lines(item)}


class OnlyTheGpuProcessHoldsTheCardTest(_Base):

    def test_the_conversion_is_not_a_gpu_task_and_the_post_processing_is(self):
        task, _sent = _task()
        item = self._run(self._element('gov_holds'), task)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], self.seen['convert'], 'a CPU process does not hold the card')
        self.assertEqual([(self.app, 'enhance')], self.seen['enhance'])
        self.assertEqual([], gov.running_tasks(), 'released when the process returns')

    def test_a_cpu_process_never_waits_for_vram(self):
        self.pipeline = AppPipeline(self.app, (ProcessSpec('convert'),), label='Demo')
        task, sent = _task()
        item = self._run(self._element('gov_cpu_no_wait'), task, free=0.5, vram_needed=8.0)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], sent)

    def test_the_line_of_the_gpu_process_is_released_when_it_fails(self):
        def broken(element, ctx):
            raise RuntimeError('out of memory')
        task, _sent = _task()
        item = self._element('gov_fails')
        from wama.common.utils.task_skeleton import run_item_task
        with mock.patch.object(gov, 'effective_free_gb', return_value=24.0):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline,
                          processes={'convert': self._glue('convert'), 'enhance': broken})
        self.assertEqual('FAILURE', self.model.objects.get(pk=item.pk).status)
        self.assertEqual([], gov.running_tasks())

    def test_who_holds_the_card_names_the_process(self):
        token = gov.task_started('converter', 12, 2.0, process='enhance')
        self.addCleanup(gov.task_finished, token)
        with mock.patch.object(gov, 'resident_models', return_value={}):
            self.assertIn('converter #12 (enhance)', gov.holders_summary())


class TheNeedOfTheProcessTest(_Base):

    def test_without_a_declared_need_the_model_of_the_card_gives_it(self):
        task, _sent = _task()
        with mock.patch('wama.common.utils.auto_model.vram_needed_gb', return_value=8.0) as need:
            with self.assertRaises(_Resent):
                self._run(self._element('gov_derived'), task, free=1.0, model_key='family:m')
        # `offload` : le pic de la stratégie que SON moteur sait appliquer (`OFFLOADS`) ; aucun
        # backend ne sert `family:m`, donc la somme.
        need.assert_called_with('family:m', offload=False)
        self.assertEqual(['convert'], self.calls, 'the conversion played, the GPU process waits')

    def test_a_model_this_worker_already_holds_is_not_a_need(self):
        gov.reserve_vram(f'wama.x.Engine:{os.getpid()}#family:m', 8.0, allocated=True)
        task, sent = _task()
        with mock.patch('wama.common.utils.auto_model.vram_needed_gb', return_value=8.0):
            item = self._run(self._element('gov_resident_here'), task, free=0.5,
                             model_key='family:m')
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], sent, 'no wait for the model it holds')

    def test_the_same_model_held_by_another_process_is_still_a_need(self):
        gov.reserve_vram('wama.x.Engine:999999#family:m', 8.0, allocated=True)
        self.assertEqual(0.0, gov.resident_here_gb('family:m'))
        task, _sent = _task()
        with mock.patch('wama.common.utils.auto_model.vram_needed_gb', return_value=8.0):
            with self.assertRaises(_Resent):
                self._run(self._element('gov_resident_elsewhere'), task, free=0.5,
                          model_key='family:m')


class RequesterTierTest(TestCase):
    """T3 (a), `WAMA_VERIFICATION §12.7` — decided by Fabien on 2026-12-15, specified on 2026-12-22
    (« only the model evaluations, outside tasks »): the card of a TEST account or of the model
    EVALUATION account leaves after every task of a person, whatever its app; a person's card — a
    visitor's too, and a lot comparing several models — keeps the route of its app."""

    def test_each_launch_of_a_card_carries_the_tier_of_its_requester(self):
        from wama.common.catalog.measures import EVALUATION_USERNAME
        from wama.common.services.nightly_tests import TEST_USERNAME
        from wama.common.utils.item_views import _launch, declaration_for
        users = get_user_model().objects
        accounts = {name: users.get_or_create(username=name)[0] for name in (
            'tier_person', 'wama_visitor_tier', TEST_USERNAME, EVALUATION_USERNAME)}
        expected = {'tier_person': None, 'wama_visitor_tier': None,
                    TEST_USERNAME: gov.TIER_VALUES['basse'],
                    EVALUATION_USERNAME: gov.TIER_VALUES['basse']}
        checked = 0
        for app, model in _adopters():
            declared = declaration_for(model)
            if declared is None:
                continue
            checked += 1
            for name, account in accounts.items():
                item = _instance(model, account)
                with self.subTest(app=app, account=name), \
                        mock.patch('celery.app.task.Task.apply_async',
                                   return_value=mock.Mock(id='t')) as sent:
                    _launch(declared, item)
                    self.assertEqual(expected[name], sent.call_args.kwargs.get('priority'))
        self.assertGreater(checked, 0)

    def test_the_tier_of_the_requester_never_raises_a_priority(self):
        from wama.common.catalog.measures import EVALUATION_USERNAME
        person, _ = get_user_model().objects.get_or_create(username='tier_person')
        evaluation, _ = get_user_model().objects.get_or_create(username=EVALUATION_USERNAME)
        self.assertEqual(gov.celery_priority_for('transcriber'),
                         gov.celery_priority_for('transcriber', person))
        self.assertEqual(gov.TIER_VALUES['basse'], gov.celery_priority_for('transcriber', evaluation))
        self.assertEqual(gov.TIER_VALUES['basse'], gov.celery_priority_for('imager', evaluation))
        self.assertEqual(gov.TIER_VALUES['basse'], gov.celery_priority_for('imager', person))


class EachProcessOnItsQueueTest(_Base):

    def test_a_gpu_process_delivered_on_the_default_queue_is_handed_over_to_the_gpu_queue(self):
        task, sent = _task('default')
        item = self._element('gov_hop_up')
        with self.assertRaises(_Resent):
            self._run(item, task)
        self.assertEqual(['convert'], self.calls)
        self.assertEqual('gpu', sent[0]['queue'])
        self.assertEqual(0, sent[0]['countdown'])
        self.assertEqual(gov.celery_priority_for(self.model._meta.app_label), sent[0]['priority'],
                         'the priority of the app, as its route: a message sent WITHOUT priority '
                         'is delivered as priority 0 (measured) — it would enter the GPU queue '
                         'ahead of everything')
        item = self.model.objects.get(pk=item.pk)
        self.assertEqual('RUNNING', item.status, 'a hand-over is not a failure')
        self.assertEqual({'convert': JOB_SUCCESS, 'enhance': JOB_PENDING}, self._states(item))
        self.assertEqual([], gov.running_tasks())

    def test_a_card_of_the_evaluation_account_is_handed_over_behind_the_tasks_of_people(self):
        """T3 (a), `WAMA_VERIFICATION §12.7` (decided 2026-12-15, specified 2026-12-22): the
        priority of a hand-over is also the one its REQUESTER imposes — a model evaluation stays
        behind, whatever its app."""
        from wama.common.catalog.measures import EVALUATION_USERNAME
        task, sent = _task('default')
        account, _ = get_user_model().objects.get_or_create(username=EVALUATION_USERNAME)
        item = _instance(self.model, account)
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        with self.assertRaises(_Resent):
            self._run(item, task)
        self.assertEqual(gov.TIER_VALUES['basse'], sent[0]['priority'])

    def test_a_cpu_process_leaves_the_gpu_queue_and_the_delivered_priority_is_never_reused(self):
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('generate', gpu=True), ProcessSpec('output', depends_on=('generate',)),
        ), label='Demo')
        task, sent = _task('gpu', priority=0)
        with self.assertRaises(_Resent):
            self._run(self._element('gov_hop_down'), task)
        self.assertEqual(['generate'], self.calls)
        self.assertEqual(('default', gov.celery_priority_for(self.model._meta.app_label)),
                         (sent[0]['queue'], sent[0]['priority']))

    def test_the_next_delivery_resumes_there_with_the_bar_the_seconds_and_the_models(self):
        timed = any(f.name == 'processing_seconds' for f in self.model._meta.get_fields())
        item = self._element('gov_resume')
        task, _sent = _task('default')
        with self.assertRaises(_Resent):
            self._run(item, task)
        ProcessRun.objects.filter(object_id=str(item.pk), node_id='convert').update(duration_s=5.0)
        self.calls.clear()
        bar = []

        def enhance(element, ctx):
            self.calls.append('enhance')
            ctx.progress(0)
            return {'models': ['family:enhance']}
        task, sent = _task('gpu', retries=1)
        from wama.common.utils.task_skeleton import run_item_task
        with mock.patch.object(gov, 'effective_free_gb', return_value=24.0), \
                mock.patch('wama.common.utils.task_skeleton._signal') as signal:
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline,
                          processes={'convert': self._glue('convert'), 'enhance': enhance},
                          progress_fn=lambda element, pct, msg: bar.append(round(pct)))
        item = self.model.objects.get(pk=item.pk)
        self.assertEqual([], sent)
        self.assertEqual(['enhance'], self.calls, 'the conversion is not played again')
        self.assertEqual('SUCCESS', item.status)
        produced = [c for c in signal.call_args_list if c.args[2] == 'produit'][0]
        self.assertEqual(['family:convert', 'family:enhance'], produced.args[3])
        self.assertGreaterEqual(produced.args[4]['secondes'], 5.0)
        self.assertEqual([25, 100], bar,
                         'the bar starts where the conversion left it — never back to zero')
        if timed:
            self.assertGreaterEqual(item.processing_seconds, 5.0)

    def test_a_resumed_launch_whose_waiting_process_no_longer_counts_replays_nothing(self):
        """Lot #3871 (2026-12-10): the coherence waited for VRAM, its option was unticked during
        the wait — every remaining process was up to date, and « all up to date → all » made the
        redelivery transcribe the whole audio again, three times. A launch that RESUMES pursues its
        plan: nothing left means finished."""
        wanted = {'enhance': True}
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('convert', share=1),
            ProcessSpec('enhance', depends_on=('convert',), gpu=True, share=3,
                        applies=lambda element, model_key: wanted['enhance']),
        ), label='Demo')
        item = self._element('gov_resume_nothing_left')
        task, _sent = _task()
        with self.assertRaises(_Resent):
            self._run(item, task, free=1.0, vram_needed=8.0)
        self.assertEqual(['convert'], self.calls, 'the GPU process waits')
        wanted['enhance'] = False
        self.calls.clear()
        task, sent = _task(retries=1)
        item = self._run(item, task)
        self.assertEqual([], self.calls, 'the conversion is not played again')
        self.assertEqual([], sent)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual(JOB_SUCCESS, self._states(item)['convert'])

    def _imposed_by_the_draw(self):
        """`score` is switched off on the card and IMPOSED only by the model this launch draws —
        the reduced score of a YuE2 cover under « auto » (card #3199, 2026-12-20). The pipeline
        declares no `model_of`: the card requests no model, as under « auto »."""
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('score', gpu=True, toggle='score_switch_not_a_field'),
            ProcessSpec('render', depends_on=('score',), gpu=True),
            ProcessSpec('output', depends_on=('render',)),
        ), label='Demo')
        patch = mock.patch.object(AppPipeline, 'imposed', classmethod(
            lambda cls, spec, model_key: spec.key == 'score' and model_key == 'family:drawn'))
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_step_imposed_by_the_drawn_model_survives_the_change_of_queue(self):
        """Card #3199 (2026-12-20): at each change of queue the full-relaunch release judged the
        steps with the model the card REQUESTS (None under « auto ») — the imposed score lost its
        line, the resumed launch replayed it on the GPU, and the card looped gpu → default → gpu
        for ever. A resumed launch is not a relaunch, and the release reads the launch's model."""
        self._imposed_by_the_draw()
        item = self._element('gov_imposed_resume')
        task, sent = _task('gpu')
        with self.assertRaises(_Resent):
            self._run(item, task, model_key='family:drawn')
        self.assertEqual(['score', 'render'], self.calls)
        self.assertEqual('default', sent[0]['queue'])
        self.calls.clear()
        task, sent = _task('default', retries=1)
        item = self._run(item, task, model_key='family:drawn')
        self.assertEqual([], sent, 'never handed back to the GPU queue')
        self.assertEqual(['output'], self.calls, 'the score and the render are not played again')
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual(JOB_SUCCESS, self._states(item)['score'])

    def test_a_new_launch_keeps_the_line_of_a_step_the_drawn_model_imposes(self):
        """The release of a full relaunch reads the model of the LAUNCH, as `steps_to_run` does:
        a line the drawn model imposes is not released (its file would be, and announced)."""
        self._imposed_by_the_draw()
        item = self._run(self._element('gov_imposed_new'), _task()[0], model_key='family:drawn')
        self.assertEqual(JOB_SUCCESS, self._states(item)['score'])
        self.pipeline.release_absent(item, 'family:drawn')
        self.assertIn('score', self._states(item))
        self.pipeline.release_absent(item)
        self.assertNotIn('score', self._states(item),
                         'the counter-proof: under the requested model (None) it no longer counts')

    def test_a_new_launch_of_an_up_to_date_card_still_plays_everything(self):
        """The counter-proof: « all up to date → all » stays the rule of a NEW launch (the user asks
        for a result again) — only a resumed launch reads it as finished."""
        item = self._run(self._element('gov_relaunch_all'), _task()[0])
        self.calls.clear()

        class _Other:
            class request:
                id = 'task-governance-again'
                delivery_info = {}
            request.retries = 0
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        self._run(item, _Other)
        self.assertEqual(['convert', 'enhance'], self.calls)

    def test_outside_a_worker_nothing_moves(self):
        task, sent = _task()
        item = self._run(self._element('gov_no_delivery'), task)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], sent)

    def test_the_converter_converts_beside_the_gpu_queue_and_post_processes_on_it(self):
        """Fabien's question (2026-10-14): « a long video conversion runs on the GPU, or on the
        CPU while booking a GPU slot? » — now on the CPU, booking nothing."""
        from wama.common.utils.task_skeleton import queue_of
        from wama.converter.function_specs import PIPELINE
        self.assertEqual({'convert': 'default', 'enhance': 'gpu'},
                         {spec.key: queue_of(spec) for spec in PIPELINE.specs})


class TheDrawDecidesWhoHoldsTheCardTest(_Base):
    """2026-10-14 (ROADMAP §8d step 4, Fabien: « if the task is planned remote, no slot must be
    booked »): a process that uses THE card's model (`ProcessSpec.card_model`) does not hold the
    card when that model was drawn REMOTE — no GPU queue, no VRAM wait, nothing declared. The
    other GPU processes of the card keep the card, without inheriting the remote model's need."""

    REMOTE, LOCAL = 'albert:whisper-test', 'transcriber:whisper-test'

    def setUp(self):
        super().setUp()
        from wama.model_manager.models import AIModel
        for key, execution in ((self.REMOTE, 'cloud'), (self.LOCAL, 'local')):
            AIModel.objects.create(model_key=key, name=key, model_type='speech',
                                   source=key.split(':')[0], execution=execution)
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('transcribe', gpu=True, card_model=True),
            ProcessSpec('summarize', depends_on=('transcribe',), gpu=True),
        ), label='Demo')
        patch = mock.patch('wama.common.utils.auto_model.vram_needed_gb', return_value=8.0)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_remote_draw_leaves_the_gpu_queue_before_the_process_plays(self):
        task, sent = _task('gpu')
        with self.assertRaises(_Resent):
            self._run(self._element('draw_hop_down'), task, free=0.5, model_key=self.REMOTE)
        self.assertEqual([], self.calls)
        self.assertEqual('default', sent[0]['queue'])

    def test_on_the_default_queue_it_plays_without_vram_and_undeclared(self):
        task, sent = _task('default')
        with self.assertRaises(_Resent):
            self._run(self._element('draw_plays'), task, free=0.5, model_key=self.REMOTE)
        self.assertEqual(['transcribe'], self.calls, 'played at once, no VRAM wait')
        self.assertEqual([], self.seen['transcribe'], 'not declared to the governor')
        self.assertEqual('gpu', sent[0]['queue'], 'the local summary goes back to the GPU queue')

    def test_the_other_gpu_process_does_not_inherit_the_remote_models_need(self):
        self.pipeline = AppPipeline(self.app, (ProcessSpec('summarize', gpu=True),), label='Demo')
        task, sent = _task('gpu')
        item = self._run(self._element('draw_foreign'), task, free=0.5, model_key=self.REMOTE)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], sent, 'no wait for a model it does not use')
        self.assertEqual([(self.app, 'summarize')], self.seen['summarize'], 'still holds the card')

    def _selector(self):
        """The app declares its model selector (`engine`), watched by no step here: only a step that
        declares `card_model` employs the card's model (`AppPipeline.employs_card_model`)."""
        return mock.patch('wama.common.utils.detail_registry.DetailRegistry.get',
                          return_value={'spec': {'engine': 'model_selector_test'}})

    def test_a_local_cards_model_need_is_not_imposed_on_a_step_that_employs_another(self):
        """Lot #3871 (2026-12-10): the coherence waited for the 11.6 GB of Whisper, the card's
        model, while the LLM it employs was the one holding the card — a wait without end."""
        self.pipeline = AppPipeline(self.app, (ProcessSpec('coherence', gpu=True),), label='Demo')
        task, sent = _task('gpu')
        with self._selector():
            item = self._run(self._element('draw_local_foreign'), task, free=0.5,
                             model_key=self.LOCAL)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], sent, 'no wait for the card model it does not employ')
        self.assertEqual([(self.app, 'coherence')], self.seen['coherence'], 'still holds the card')

    def _two_llm_steps(self, drawn):
        """Two GPU steps that read a model select (`AppPipeline.model_settings`) whose launch key is
        `drawn` ; rend la liste des tirages (`auto_model.launch_key`)."""
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('summarize', gpu=True),
            ProcessSpec('coherence', depends_on=('summarize',), gpu=True)), label='Demo')
        draws = []
        patches = (self._selector(),
                   mock.patch.object(AppPipeline, 'model_settings', return_value=('llm_model',)),
                   # A select that opens the remote models : only those say where a step plays.
                   mock.patch('wama.common.utils.auto_model.catalog_fields',
                              return_value=[{'name': 'llm_model', 'options_cloud': True}]),
                   mock.patch('wama.common.utils.auto_model.launch_key',
                              side_effect=lambda item, app, field: draws.append(field) or drawn))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return draws

    def test_a_step_whose_model_select_is_remote_leaves_the_gpu_queue_before_it_plays(self):
        """2026-12-12 (Fabien : « choisir le modèle avant d'entrer dans la file ») : a summary given
        to a remote model still booked the GPU queue — its model was only known at the call. The
        key of its select is read BEFORE the queue choice, once for the launch."""
        draws = self._two_llm_steps(self.REMOTE)
        task, sent = _task('gpu')
        with self.assertRaises(_Resent):
            self._run(self._element('select_remote_hop'), task, free=0.5, model_key=self.LOCAL)
        self.assertEqual([], self.calls)
        self.assertEqual('default', sent[0]['queue'])
        task, sent = _task('default')
        item = self._run(self._element('select_remote_plays'), task, free=0.5,
                         model_key=self.LOCAL)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], sent, 'no VRAM wait, no queue change')
        self.assertEqual(([], []), (self.seen['summarize'], self.seen['coherence']),
                         'not declared to the governor')
        self.assertEqual(['llm_model', 'llm_model'], draws, 'one draw per launch, not per step')

    def test_counter_test_a_select_left_to_auto_keeps_the_card(self):
        self._two_llm_steps('auto')
        task, sent = _task('default')
        with self.assertRaises(_Resent):
            self._run(self._element('select_auto'), task, free=0.5, model_key=self.LOCAL)
        self.assertEqual('gpu', sent[0]['queue'], 'unknown before the call : the declared flag')

    def _one_step_reading(self, *selects, **spec):
        """One GPU step without a card model (the Describer, the Reader): it reads its own selects."""
        self.pipeline = AppPipeline(self.app, (ProcessSpec('describe', gpu=True, **spec),), label='Demo')
        for patch in (mock.patch.object(AppPipeline, 'model_settings', return_value=selects),
                      mock.patch('wama.common.utils.auto_model.catalog_fields',
                                 return_value=[{'name': 'vision_model', 'options_cloud': 'vision'},
                                               {'name': 'llm_model', 'options_cloud': True},
                                               {'name': 'turner'}])):
            patch.start()
            self.addCleanup(patch.stop)

    def _drawn(self, **keys):
        patch = mock.patch('wama.common.utils.auto_model.launch_key',
                           side_effect=lambda item, app, field: keys.get(field, 'auto'))
        patch.start()
        self.addCleanup(patch.stop)

    def test_an_app_that_names_no_card_model_leaves_the_gpu_queue_for_a_remote_step(self):
        """2026-12-25 (Fabien : « l'auto sur du distant, ça ne doit pas attendre en file ») : the
        Describer and the Reader give no `model_key` to the skeleton — their steps were all taken for
        the card's model, and a remote one, even CHOSEN, waited in the GPU queue. A helper that opens
        no remote (the page classifier, on the processor) does not say where the step plays."""
        self._one_step_reading('vision_model', 'turner')
        self._drawn(vision_model=self.REMOTE, turner=self.LOCAL)
        task, sent = _task('gpu')
        with self.assertRaises(_Resent):
            self._run(self._element('no_card_model'), task, free=0.5)
        self.assertEqual(('default', []), (sent[0]['queue'], self.calls))

    def test_counter_test_two_selects_of_which_one_is_local_keep_the_card(self):
        self._one_step_reading('vision_model', 'llm_model')
        self._drawn(vision_model=self.REMOTE, llm_model=self.LOCAL)
        task, sent = _task('gpu')
        self._run(self._element('one_local'), task)
        self.assertEqual(([], ['describe']), (sent, self.calls))

    def test_a_step_says_itself_which_models_it_will_play(self):
        """`ProcessSpec.launch_models` : what the selects alone cannot say (an image is seen by the
        vision model, a text read by the language one ; an « auto » only the app draws)."""
        self._one_step_reading('vision_model', 'llm_model',
                               launch_models=lambda item, ctx: [ctx.setting_model('vision_model')])
        self._drawn(vision_model=self.REMOTE, llm_model=self.LOCAL)
        task, sent = _task('gpu')
        with self.assertRaises(_Resent):
            self._run(self._element('says_itself'), task)
        self.assertEqual('default', sent[0]['queue'])

    def _playing(self, task, item, *keys):
        """Runs the step with a glue that plays `keys` in turn, every remote one failing."""
        from wama.common.utils.task_skeleton import run_item_task

        def describe(element, ctx):
            for key in keys:
                ctx.place_model('vision_model', key)
                self.calls.append(key)
            return {}
        with mock.patch.object(gov, 'effective_free_gb', return_value=24.0):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes={'describe': describe})

    def test_a_local_model_that_replaces_a_remote_one_goes_back_to_the_gpu_queue(self):
        self._one_step_reading('vision_model')
        self._drawn(vision_model=self.REMOTE)
        item = self._element('falls_back')
        task, sent = _task('default')
        with self.assertRaises(_Resent):
            self._playing(task, item, self.REMOTE, self.LOCAL)
        self.assertEqual(([self.REMOTE], 'gpu'), (self.calls, sent[0]['queue']),
                         'the local one did not load beside the running treatments')
        # The next delivery keeps the replacement : it stays on the card, and a remote model this
        # launch has already replaced does not send it back (two failing models would do it for ever).
        self.calls.clear()
        task, sent = _task('gpu')
        self._playing(task, item, self.LOCAL, self.REMOTE)
        self.assertEqual(([self.LOCAL, self.REMOTE], []), (self.calls, sent))

    def test_a_remote_model_known_once_the_step_has_begun_leaves_the_card(self):
        """The Reader sorts the pages on the card, then draws : a remote reader does not hold it."""
        self._one_step_reading('vision_model')
        self._drawn()
        task, sent = _task('gpu')
        with self.assertRaises(_Resent):
            self._playing(task, self._element('sorted_then_remote'), self.REMOTE)
        self.assertEqual(('default', []), (sent[0]['queue'], self.calls))

    def _sent_with(self, opened, **values):
        from wama.common.utils.task_skeleton import send_options
        self.sendings = getattr(self, 'sendings', 0) + 1
        item = self._element(f'sent_{self.sendings}')
        for name, value in values.items():
            setattr(item, name, value)
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=self.pipeline), \
                mock.patch.object(self.pipeline, 'steps_to_run', return_value=list(self.pipeline.specs)), \
                mock.patch('wama.common.utils.auto_model.declared_cloud_keys', return_value=opened), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice') as draw:
            options = send_options(item)
        draw.assert_not_called()                # the request of a click draws nothing
        return options.get('queue')

    def test_a_launch_that_could_be_remote_is_sent_outside_the_gpu_queue(self):
        """The route of an app sends everything on the GPU queue : the skeleton only saw a remote model
        when its turn came. An account without remote models keeps the route."""
        self._one_step_reading('vision_model')
        self.assertEqual('default', self._sent_with([self.REMOTE], vision_model='auto'))
        self.assertEqual('default', self._sent_with([], vision_model=self.REMOTE))
        self.assertIsNone(self._sent_with([], vision_model='auto'))
        self.assertIsNone(self._sent_with([self.REMOTE], vision_model=self.LOCAL))
        with mock.patch('wama.common.utils.auto_model.awaits_detection', return_value=True):
            self.assertEqual('default', self._sent_with([self.REMOTE], vision_model='auto'),
                             'a remote reading has its pages sorted remotely')

    def test_a_select_that_awaits_its_detector_is_placed_by_the_draw_made_without_it(self):
        """2026-12-25 : a remote reading waited for the card only to have its pages sorted. The draw made
        before the detector says where the step plays ; a local one still takes the card."""
        self._one_step_reading('vision_model')
        self._drawn()
        for before, delivered, queue in ((self.REMOTE, 'gpu', 'default'), (self.LOCAL, 'default', 'gpu')):
            task, sent = _task(delivered)
            with mock.patch('wama.common.utils.auto_model.awaits_detection', return_value=True), \
                    mock.patch('wama.common.utils.auto_model.choice_before_detection', return_value=before), \
                    self.assertRaises(_Resent):
                self._run(self._element(f'awaits_{queue}'), task, free=0.5)
            self.assertEqual((queue, []), (sent[0]['queue'], self.calls))

    def test_a_local_first_step_is_sent_on_the_gpu_queue(self):
        self._one_step_reading()
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('transcribe', gpu=True),
            ProcessSpec('summarize', depends_on=('transcribe',), gpu=True)), label='Demo')
        reads = lambda spec: ('vision_model',) if spec.key == 'summarize' else ()   # noqa: E731
        with mock.patch.object(self.pipeline, 'model_settings', side_effect=reads):
            self.assertIsNone(self._sent_with([self.REMOTE], vision_model='auto'))

    def test_every_sending_of_a_card_asks_for_its_queue(self):
        """The three sendings (▶, batch, one step) read `send_options` ; none sends with the tier alone."""
        from pathlib import Path

        from wama.common.utils import batch_views, item_views, process_views
        for module in (batch_views, item_views, process_views):
            source = Path(module.__file__).read_text(encoding='utf-8')
            self.assertIn('send_options(', source, module.__name__)
            self.assertNotIn('requester_options(', source, module.__name__)

    def _step_naming(self, key, degree=process_runs.REQUIRED):
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('diarize', gpu=True, degree=degree),), label='Demo')

        def diarize(element, ctx):
            ctx.ensure_model(key)
            self.calls.append('diarize-loaded')
            return {}
        return {'diarize': diarize}

    def test_a_step_waits_for_the_model_its_glue_loads_and_the_wait_is_not_a_failure(self):
        """The need of a step that employs another model is THAT model's, when its glue names it
        (`ctx.ensure_model`) — an optional step that waits is redelivered, never failed."""
        processes = self._step_naming('pyannote:diarization-test', degree=process_runs.OPTIONAL)
        item = self._element('step_waits_its_model')
        task, sent = _task('gpu')
        from wama.common.utils.task_skeleton import run_item_task
        with self._selector(), mock.patch.object(gov, 'effective_free_gb', return_value=0.5), \
                mock.patch.object(gov, 'release_granted', return_value=None), \
                mock.patch.object(gov, 'holders_summary', return_value=''), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'):
            with self.assertRaises(_Resent):
                run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                              pipeline=self.pipeline, processes=processes, model_key=self.LOCAL)
        self.assertEqual([], self.calls, 'the model is not loaded before its room is there')
        self.assertEqual(45, sent[0]['countdown'])
        item = self.model.objects.get(pk=item.pk)
        self.assertEqual('AWAITING_RESOURCES', item.status)
        from wama.common.models import JOB_AWAITING_RESOURCES
        self.assertEqual({'diarize': JOB_AWAITING_RESOURCES}, self._states(item))

    def test_a_measure_lets_the_waiting_people_pass(self):
        """First delivered or woken by its delay : behind the queue it goes back into it, without a delay ; to a
        card that waits for its place it leaves one try before each of its own."""
        from django.core.cache import cache

        from wama.common.catalog.measures import EVALUATION_USERNAME
        from wama.common.utils.task_skeleton import DIFFEREMENT_DELAI_S
        cache.clear()
        self.addCleanup(cache.clear)
        self._one_step_reading()
        waits = mock.patch('wama.common.services.global_queue.someone_waits', side_effect=lambda queue: who)
        item = self._element(EVALUATION_USERNAME)
        with waits:
            for who, retries, countdown in (('queue', 0, 0), ('queue', 1, 0), ('card', 2, DIFFEREMENT_DELAI_S + 5),
                                            ('card', 3, None)):
                with self.subTest(who=who, retries=retries):
                    self.calls.clear()
                    self.model.objects.filter(pk=item.pk).update(status='RUNNING')
                    task, sent = _task('gpu', retries=retries)
                    if countdown is None:
                        self.assertEqual('SUCCESS', self._run(item, task).status, 'its turn')
                        continue
                    with self.assertRaises(_Resent):
                        self._run(item, task)
                    self.assertEqual((countdown, gov.TIER_VALUES['basse'], []),
                                     (sent[0]['countdown'], sent[0]['priority'], self.calls))
                    self.assertEqual('AWAITING_RESOURCES', self.model.objects.get(pk=item.pk).status)
            who = 'queue'
            self.assertEqual('SUCCESS', self._run(self._element('person'), _task('gpu')[0]).status)

    def _exhausted(self, name, *, others, foreign=False, free=20.0, deliveries=1, rises=9, spilled=False):
        """A step whose computation finds the card full (12.5 GB refused), `rises` times ; `others` : the GB
        other models hold ; `spilled` : its model was loaded by halves instead. Rend l'élément, les re-livraisons et le nombre de calculs."""
        from wama.common.utils.task_skeleton import ServiceNotReady, run_item_task
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('diarize', gpu=True, card_model=not foreign),), label='Demo')
        item, (task, sent) = self._element(name), _task('gpu')
        computed = []

        def glue(element, ctx):
            if foreign:
                ctx.ensure_model('pyannote:diarization-test')
            computed.append(1)
            if len(computed) <= rises:
                if spilled:
                    raise ServiceNotReady('loaded by halves', room_gb=12.5, gave_up='twice (out of memory)')
                raise RuntimeError('CUDA out of memory. Tried to allocate 12.50 GiB. GPU 0 has a total capacity')
            return {}
        frees = list(free) if isinstance(free, (list, tuple)) else [free] * deliveries
        for room in frees:
            with self._selector(), mock.patch.object(gov, 'effective_free_gb', return_value=room), \
                    mock.patch.object(gov, 'card_ceiling_gb', return_value=22.0), \
                    mock.patch.object(gov, 'reservations', return_value={'wama.x.M:6000': others} if others else {}), \
                    mock.patch.object(gov, 'make_room', side_effect=lambda need, **kw: (room >= need, room)), \
                    mock.patch.object(gov, 'release_granted', return_value=None), \
                    mock.patch.object(gov, 'holders_summary', return_value=''), \
                    mock.patch('wama.common.utils.task_skeleton._vram_need', return_value=2.5), \
                    mock.patch('wama.common.utils.model_readiness.ensure_installed'):
                try:
                    run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                                  pipeline=self.pipeline, processes={'diarize': glue}, model_key=self.LOCAL)
                except (_Resent, RuntimeError):
                    pass
        return self.model.objects.get(pk=item.pk), sent, len(computed)

    def test_a_card_exhausted_behind_other_models_starts_again_with_the_room_it_missed(self):
        """2026-12-28 : a long transcription announced 2.5 GB, asked 12.5 more in the middle of its
        computation, and failed behind 20 GB of models nobody used. It waits for 15 GB and starts again."""
        for foreign in (False, True):
            with self.subTest(foreign=foreign):
                item, sent, computed = self._exhausted(f'oom_waits_{foreign}', others=20.0, foreign=foreign)
                self.assertEqual(('AWAITING_RESOURCES', 1, 1), (item.status, len(sent), computed))
                item, sent, computed = self._exhausted(f'oom_room_{foreign}', others=20.0, foreign=foreign,
                                                       free=(20.0, 14.0, 16.0), rises=1)
                self.assertEqual(('SUCCESS', 2, 2), (item.status, len(sent), computed),
                                 '14 GB free is not enough for 2.5 + 12.5, 16 is')

    def test_a_card_exhausted_twice_or_alone_is_a_failure(self):
        item, sent, computed = self._exhausted('oom_twice', others=20.0, deliveries=2)
        self.assertEqual(('FAILURE', 1, 2), (item.status, len(sent), computed), 'once per step')
        item, sent, computed = self._exhausted('oom_alone', others=0.0)
        self.assertEqual(('FAILURE', 0, 1), (item.status, len(sent), computed), 'no one to wait for')

    def test_a_model_loaded_by_halves_starts_again_with_the_room_it_missed_once(self):
        """Fresh reading of 2026-12-28 : it waited for the same room, too short by what `device_map="auto"` keeps
        out, so it could load by halves sixty times. The one that took its place may be gone (`others` = 0)."""
        item, sent, computed = self._exhausted('spill_room', others=0.0, free=(20.0, 14.0, 16.0), rises=1, spilled=True)
        self.assertEqual(('SUCCESS', 2, 2), (item.status, len(sent), computed), '14 GB is not enough, 16 is')
        item, sent, computed = self._exhausted('spill_twice', others=0.0, deliveries=2, spilled=True)
        self.assertEqual(('FAILURE', 1, 2), (item.status, len(sent), computed), 'once per step')
        with mock.patch.object(gov, 'fits_alone', side_effect=lambda gb: gb < 10):
            item, sent, computed = self._exhausted('spill_no_more', others=0.0, free=(20.0, 14.0), rises=1, spilled=True)
        self.assertEqual(('SUCCESS', 1, 2), (item.status, len(sent), computed), 'never more than the card can make')

    def test_a_remote_model_named_by_the_glue_waits_for_no_room(self):
        processes = self._step_naming(self.REMOTE)
        item = self._element('step_remote_model')
        task, sent = _task('gpu')
        from wama.common.utils.task_skeleton import run_item_task
        with self._selector(), mock.patch.object(gov, 'effective_free_gb', return_value=0.5), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes, model_key=self.LOCAL)
        self.assertEqual(['diarize-loaded'], self.calls)
        self.assertEqual([], sent)
        self.assertEqual('SUCCESS', self.model.objects.get(pk=item.pk).status)

    def test_a_model_that_never_fits_fails_its_step_and_only_a_required_one_the_card(self):
        """Revérification of 2026-12-11 : the model a step's glue names will never fit, even on
        an empty card — that step FAILS like any glue failure. Optional (speakers, coherence) : it
        fails alone, the card goes on (rule 4.4) ; required (counter-test) : the card fails."""
        from wama.common.utils.task_skeleton import run_item_task
        for degree, card_status in ((process_runs.OPTIONAL, 'SUCCESS'),
                                    (process_runs.REQUIRED, 'FAILURE')):
            with self.subTest(degree=degree):
                self.calls.clear()
                processes = self._step_naming('pyannote:diarization-test', degree=degree)
                item = self._element(f'never_fits_{degree}')
                task, sent = _task('gpu')
                with self._selector(), mock.patch.object(gov, 'effective_free_gb',
                                                         return_value=0.5), \
                        mock.patch.object(gov, 'fits_alone', return_value=False), \
                        mock.patch.object(gov, 'total_vram_gb', return_value=1.0), \
                        mock.patch('wama.common.utils.model_readiness.ensure_installed'):
                    try:
                        run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                                      pipeline=self.pipeline, processes=processes,
                                      model_key=self.LOCAL)
                    except Exception:
                        pass                  # a required failure may surface to Celery
                self.assertEqual([], self.calls, 'never loaded')
                self.assertEqual([], sent, 'no wait : no wait will ever make it fit')
                self.assertEqual(card_status, self.model.objects.get(pk=item.pk).status)
                line = next(row for row in process_runs.lines(item) if row.node_id == 'diarize')
                self.assertIn('ne tiendra jamais', line.error_message)

    def test_counter_test_a_local_draw_keeps_the_card_and_waits(self):
        task, sent = _task('gpu')
        with self.assertRaises(_Resent):
            self._run(self._element('draw_local'), task, free=0.5, model_key=self.LOCAL)
        self.assertEqual([], self.calls)
        self.assertNotEqual('default', (sent[0].get('queue') or 'gpu'),
                            'a local model waits for its VRAM, it does not leave the GPU queue')

    def test_each_line_carries_the_model_its_process_employs(self):
        """2026-12-01 (card #176, Fabien : « c'est le même modèle sur toutes les étapes, c'est
        normal ? ») : every line carried the CARD's model, levelling included. The card's model is
        a line's only for a process that declares it (`card_model`) ; another names its own
        (`ctx.ensure_model`) ; a process without a model names none."""
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('level'),
            ProcessSpec('transcribe', depends_on=('level',), card_model=True),
            ProcessSpec('diarize', depends_on=('transcribe',)),
        ), label='Demo')

        def silent(element, ctx):                      # no model, and says none
            return {}

        def diarize(element, ctx):
            ctx.ensure_model('pyannote:diarization-test')
            return {}
        task, _sent = _task('default')
        from wama.common.utils.task_skeleton import run_item_task
        item = self._element('models_by_line')
        # The app declares its model selector (`engine`) ; no step here watches it, so only the
        # step that DECLARES the card's model (`card_model`) carries it.
        selector = {'spec': {'engine': 'model_selector_test'}}
        with mock.patch.object(gov, 'effective_free_gb', return_value=24.0), \
                mock.patch('wama.common.utils.detail_registry.DetailRegistry.get',
                           return_value=selector), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, model_key=self.LOCAL,
                          processes={'level': silent, 'transcribe': silent, 'diarize': diarize})
        lines = {row.node_id: row.model_key for row in process_runs.lines(item)}
        self.assertEqual({'level': '', 'transcribe': self.LOCAL,
                          'diarize': 'pyannote:diarization-test'}, lines)

    def test_the_transcriber_declares_its_transcription_on_the_cards_model_only(self):
        from wama.common.utils.task_skeleton import queue_of
        from wama.transcriber.function_specs import PIPELINE
        self.assertEqual({'transcribe'}, {s.key for s in PIPELINE.specs if s.card_model})
        spec = next(s for s in PIPELINE.specs if s.key == 'transcribe')
        self.assertEqual(('gpu', 'default'), (queue_of(spec), queue_of(spec, gpu=False)))

    def test_the_declaration_survives_the_manifest_round_trip(self):
        """Exported to the `pipeline` manifest, read back by the generator: a generated twin of the
        transcriber keeps `card_model` (written only when true — pure addition)."""
        from wama.common.manifests.codegen.pipeline_decl import process_specs
        from wama.transcriber.function_specs import PIPELINE
        specs = {s['key']: s for s in process_specs(PIPELINE.manifest())}
        self.assertTrue(specs['transcribe']['card_model'])
        self.assertFalse(specs['summarize']['card_model'])
        declared = {n['id']: n['process'] for n in PIPELINE.graph()['nodes']}
        self.assertNotIn('card_model', declared['summarize'])

    def test_the_models_a_step_says_it_plays_survive_the_round_trip(self):
        from wama.common.manifests.codegen.pipeline_decl import process_specs
        from wama.common.catalog.function_catalog import load_all, resolve_impl
        from wama.common.services.process_pipeline import app_pipeline
        load_all()
        said = {}
        for app in ('describer', 'reader'):
            pipeline = app_pipeline(app)
            back = {s['key']: s['launch_models'] for s in process_specs(pipeline.manifest())}
            for spec in pipeline.specs:
                self.assertEqual(spec.launch_models or '', back[spec.key])
                if spec.launch_models:
                    self.assertTrue(callable(resolve_impl(spec.launch_models)))
                    said[f'{app}.{spec.key}'] = spec.launch_models
        self.assertTrue(said)

    def test_the_generator_writes_it_back(self):
        """On the generator's own case (the Writer draft), its first process declared on the
        card's model: the generated `function_specs.py` carries `card_model=True` there only."""
        import copy
        import json
        from wama.common.manifests.codegen import function_specs_gen
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline
        from wama.common.tests.tests_codegen_from_scratch import DRAFT, _calls
        pipeline, functions = declared_pipeline('writer')
        pipeline = copy.deepcopy(pipeline)
        pipeline['body']['nodes'][0]['process']['card_model'] = True
        with mock.patch.object(function_specs_gen, 'declared_pipeline',
                               return_value=(pipeline, functions)):
            src, reason = function_specs_gen.render_function_specs(
                json.loads(DRAFT.read_text(encoding='utf-8')))
        self.assertIsNotNone(src, reason)
        flagged = [c.args[0].value for c in _calls(src, 'ProcessSpec')
                   if any(k.arg == 'card_model' for k in c.keywords)]
        self.assertEqual([pipeline['body']['nodes'][0]['id']], flagged)


class TheFlagSaysWhatTheCatalogueSaysTest(SimpleTestCase):
    """`ProcessSpec.gpu` is a GUARD since 2026-10-14: a process wrongly declared CPU would run
    beside the GPU work and hold the card undeclared. What the function does is said by the
    catalogue's tags — a model on the card (`gpu`), a language model of the Ollama host (`llm`),
    the TTS service (`tts`). Measured the day it was written: the two voices disagreed
    (synthesizer `True`, avatarizer `False`) and every `llm` process was `False`."""

    def test_every_process_of_every_real_app_declares_what_its_function_does(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG, load_all
        from wama.common.sandbox import non_sandbox_apps
        from wama.common.services import process_pipeline as pp
        load_all()
        pp._load_declarations()
        real = set(non_sandbox_apps(APP_CATALOG))
        checked = 0
        for app, pipeline in pp.APP_PIPELINES.items():
            if app not in real:
                continue
            for spec in pipeline.specs:
                function = FUNCTION_CATALOG.get(pipeline.function_key(spec))
                with self.subTest(app=app, process=spec.key):
                    self.assertIsNotNone(function)
                    uses_the_card = bool(GPU_TAGS & set(function.tags or ()))
                    self.assertEqual(uses_the_card, spec.gpu)
                checked += 1
        self.assertGreater(checked, 25, 'the ten apps were read')


class TheLaunchRemembersAcrossDeliveriesTest(_Base):
    """2026-10-21, transcriber #2522 — a re-delivered task runs its next process in ANOTHER
    worker: what the launch decided must not be redone there — an « auto » model was drawn at
    every delivery. The skeleton keeps the launch's model and memory under its task id
    (`task.retry` keeps it) and forgets them at its REAL end only. (The audio leveled twice is
    held otherwise since the same day: the leveled audio is the declared output of a process.)"""

    def _deliveries(self, item, first_glue, second_glue, model_key=None):
        from wama.common.utils.task_skeleton import run_item_task
        task, _sent = _task('default')
        with mock.patch.object(gov, 'effective_free_gb', return_value=24.0):
            with self.assertRaises(_Resent):
                run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                              pipeline=self.pipeline, model_key=model_key,
                              processes={'convert': first_glue, 'enhance': second_glue})
            task, _sent = _task('gpu', retries=1)
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, model_key=model_key,
                          processes={'convert': first_glue, 'enhance': second_glue})
        return self.model.objects.get(pk=item.pk)

    def test_the_drawn_model_is_not_drawn_again_by_the_next_delivery(self):
        draws, seen = iter(['family:a', 'family:b']), []

        def draw(element):
            return next(draws)

        def glue(element, ctx):
            seen.append(ctx.model_key)
            return {}
        item = self._deliveries(self._element('launch_model'), glue, glue, model_key=draw)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual(['family:a', 'family:a'], seen,
                         'a second draw could decide otherwise about the next processes')

    def test_a_secondary_select_is_drawn_once_for_its_launch_across_deliveries(self):
        """2026-12-13 : le modèle d'un select SECONDAIRE (le modèle de langage du résumé et de la
        cohérence) se tire une fois par lancement (`TaskContext.setting_model`) — la livraison
        suivante, dans un autre worker, relit la clé retenue au lieu d'en tirer une autre."""
        from wama.common.utils import auto_model
        draws, seen = iter(['ollama:a', 'ollama:b']), []

        def glue(element, ctx):
            seen.append(ctx.setting_model('llm_model'))
            return {}
        with mock.patch.object(auto_model, 'launch_key',
                               side_effect=lambda *a, **k: next(draws)) as drawn:
            item = self._deliveries(self._element('launch_setting'), glue, glue)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual((['ollama:a', 'ollama:a'], 1), (seen, drawn.call_count),
                         'the next delivery drew the secondary model again')

    def test_the_card_plays_the_model_the_lot_scheduler_drew_for_its_launch(self):
        """2026-12-13, marche 3b de `ROUTE §10.6` 4.5 : l'ordonnanceur de lot tire le modèle d'une
        card ouverte AVANT de grouper les étapes (`batch_plan.step_model`) ; la card joue CE
        tirage à sa première livraison, jamais un second qui pourrait en décider autrement."""
        from wama.common.utils.task_skeleton import launch_fact
        item = self._element('launch_predrawn')
        self.model.objects.filter(pk=item.pk).update(task_id='task-governance')
        item.refresh_from_db()
        self.assertEqual('family:lot', launch_fact(self.app, item, 'model_key', lambda: 'family:lot'))
        draws, seen = [], []

        def draw(element):
            draws.append(1)
            return 'family:own'

        def glue(element, ctx):
            seen.append(ctx.model_key)
            return {}
        item = self._deliveries(item, glue, glue, model_key=draw)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual((['family:lot', 'family:lot'], []), (seen, draws),
                         'the card drew again instead of playing the draw its launch retained')

    def test_a_draw_is_kept_for_its_launch_only_and_the_first_writer_wins(self):
        from django.core.cache import cache
        from wama.common.utils.task_skeleton import _launch_key, launch_fact
        item = self._element('launch_first_writer')
        # Sans lancement (aucune tâche), rien n'est retenu : chaque lecture tire.
        self.assertEqual(['a', 'b'], [launch_fact(self.app, item, 'm', lambda v=v: v, launch='')
                                      for v in 'ab'])
        self.assertIsNone(cache.get(_launch_key(self.app, item.pk)))
        # Un lancement : le premier tirage est retenu, le suivant le relit.
        self.assertEqual(['a', 'a'], [launch_fact(self.app, item, 'm', lambda v=v: v, launch='L1')
                                      for v in 'ab'])
        # Deux tirages CONCURRENTS (l'ordonnanceur et la card) : celui qui écrit le second relit le
        # premier, il ne l'écrase pas.
        def concurrent():
            launch_fact(self.app, item, 'r', lambda: 'first', launch='L1')
            return 'second'
        self.assertEqual('first', launch_fact(self.app, item, 'r', concurrent, launch='L1'))
        # Un vide ne se retient pas ; un autre lancement ne relit pas celui-là.
        self.assertEqual('', launch_fact(self.app, item, 'n', lambda: '', launch='L1'))
        self.assertEqual('c', launch_fact(self.app, item, 'n', lambda: 'c', launch='L1'))
        self.assertEqual('z', launch_fact(self.app, item, 'm', lambda: 'z', launch='L2'))
        cache.delete(_launch_key(self.app, item.pk))

    def test_two_changes_of_one_launch_never_overlap(self):
        """Revérification de la marche 3b (2026-12-13) : deux workers qui modifient la mémoire du
        MÊME lancement (la card qui retient un fait, l'ordonnanceur qui pré-tire ou réveille) se
        suivent — le second voit ce que le premier a écrit, rien ne s'efface."""
        import threading
        from django.core.cache import cache
        from wama.common.utils.task_skeleton import _launch_key, change_launch, launch_facts
        item = self._element('launch_two_changes')
        started, release, seen = threading.Event(), threading.Event(), []

        def slow(facts):
            started.set()
            release.wait(2)
            facts['first'] = 1

        def fast(facts):
            seen.append(dict(facts))
            facts['second'] = 2
        first = threading.Thread(target=change_launch, args=(self.app, item.pk, 'L1', slow))
        first.start()
        self.assertTrue(started.wait(2))
        second = threading.Thread(target=change_launch, args=(self.app, item.pk, 'L1', fast))
        second.start()
        second.join(0.2)
        self.assertTrue(second.is_alive(), 'the second change waits for the first')
        release.set()
        first.join(3)
        second.join(3)
        self.assertEqual([{'first': 1}], seen)
        self.assertEqual({'first': 1, 'second': 2}, launch_facts(self.app, item.pk, 'L1'))
        # The lock is the common one of a cache entry read then written whole (`cache_entry.one_writer`,
        # 2026-12-26 — the same rule was written twice, here and for the marks of a discussion). Its
        # key stays the one the workers in service hold ; a lock that never comes (an orphan) does not
        # stop the task — the change is made without it, and the log says so ; it is not ours to remove.
        from wama.common.utils import cache_entry, task_skeleton
        lock = f'{_launch_key(self.app, item.pk)}:lock'
        cache.set(lock, 'orphan', 30)
        with mock.patch.object(task_skeleton, 'LAUNCH_LOCK_WAIT_S', 0.05), \
                self.assertLogs(cache_entry.logger, level='WARNING') as logs:
            change_launch(self.app, item.pk, 'L1', lambda facts: facts.update(third=3))
        self.assertIn(f'#{item.pk}', logs.output[0])
        self.assertEqual({'first': 1, 'second': 2, 'third': 3}, launch_facts(self.app, item.pk, 'L1'))
        self.assertEqual('orphan', cache.get(lock))
        cache.delete(lock)
        with cache_entry.one_writer('probe:entry') as held:
            self.assertTrue(held)
            self.assertTrue(cache.get('probe:entry:writer'), 'its default key')
        self.assertIsNone(cache.get('probe:entry:writer'), 'removed by its holder')
        cache.delete(_launch_key(self.app, item.pk))

    def test_what_a_process_decided_is_found_by_the_next_one_and_forgotten_at_the_end(self):
        found = []

        def decide(element, ctx):
            ctx.remember('language', 'fr')
            return {}

        def reuse(element, ctx):
            found.append(ctx.recall('language'))
            return {}
        item = self._deliveries(self._element('launch_fact'), decide, reuse)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual(['fr'], found, 'the re-delivery lost what the launch decided')
        from wama.common.utils.task_skeleton import _launch_key
        from django.core.cache import cache
        self.assertIsNone(cache.get(_launch_key(self.app, item.pk)), 'the launch ended: forgotten')

    def test_a_failed_launch_is_forgotten_too(self):
        from django.core.cache import cache
        from wama.common.utils.task_skeleton import _launch_key, run_item_task

        def decide(element, ctx):
            ctx.remember('language', 'fr')
            raise RuntimeError('boom')
        item = self._element('launch_fails')
        task, _sent = _task()
        with mock.patch.object(gov, 'effective_free_gb', return_value=24.0):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline,
                          processes={'convert': decide, 'enhance': self._glue('enhance')})
        self.assertEqual('FAILURE', self.model.objects.get(pk=item.pk).status)
        self.assertIsNone(cache.get(_launch_key(self.app, item.pk)))

    def test_a_new_launch_recalls_nothing_and_clears_an_interrupted_one(self):
        from django.core.cache import cache
        from wama.common.utils.task_skeleton import _launch_key, run_item_task
        recalled = []
        item = self._element('launch_stale')
        cache.set(_launch_key(self.app, item.pk),
                  {'task': 'killed-worker', 'facts': {'language': 'de'}})

        def glue(element, ctx):
            recalled.append(ctx.recall('language'))
            return {}
        task, _sent = _task()
        with mock.patch.object(gov, 'effective_free_gb', return_value=24.0):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes={'convert': glue, 'enhance': glue})
        self.assertEqual([None, None], recalled, 'another launch reuses nothing')
        self.assertIsNone(cache.get(_launch_key(self.app, item.pk)),
                          'the interrupted launch left its memory behind')

    def test_outside_a_worker_nothing_is_remembered(self):
        from wama.common.utils.task_skeleton import TaskContext
        item = self._element('launch_direct')
        ctx = TaskContext(self.app, self.model, item)
        ctx.remember('x', 1)
        self.assertIsNone(ctx.recall('x'))
