"""The ▶ of ONE process — the common view factory (`process_views.make_process_start_view`).

`WAMA_APP_GENERATION_ROUTE.md §10.6` 5.1, `§11 #38` (2026-10-04) : the view `start/<pk>/<process>/`
was written by hand in six apps, with three shapes of refusal. What is held here, once for all of
them : an unknown process and a process without object for this card are refused and NOTHING is
sent ; a card already running answers 409 ; someone else's card is not found ; the task receives
the process ; the reset is applied under the lock ; a model known only at launch leaves the
decision to the task.

The element is a real one (an avatar job : its pipeline has a process that does not always take
place) ; the task is a stand-in.
"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase

from wama.avatarizer.models import AvatarJob
from wama.common.services.process_pipeline import APP_PIPELINES, AppPipeline, pipeline_of
from wama.common.utils.process_views import make_process_start_view

User = get_user_model()


class ProcessStartViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user('process_start_owner', password='x')
        self.sent = []
        task = SimpleNamespace(apply_async=lambda **kw: self.sent.append(kw)
                               or SimpleNamespace(id='task-1'))
        self.view = make_process_start_view(
            work_model=AvatarJob, task_for=lambda job: task, get_user=lambda request: request.user,
            reset_on_start={'progress': 0, 'error_message': ''})

    def _job(self, **kw):
        values = dict(user=self.user, mode='pipeline', text_content='Bonjour.',
                      avatar_source='upload', avatar_upload='x/face.png', progress=40,
                      error_message='old failure')
        values.update(kw)
        return AvatarJob.objects.create(**values)

    def _post(self, view, job, process, user=None):
        request = RequestFactory().post(f'/start/{job.pk}/{process}/')
        request.user = user or self.user
        response = view(request, pk=job.pk, process=process)
        return response.status_code, json.loads(response.content)

    def test_a_known_process_is_sent_bounded_and_the_card_is_reset_under_the_lock(self):
        job = self._job()
        code, body = self._post(self.view, job, 'animate')
        self.assertEqual((200, 'animate', 'RUNNING', 'task-1'),
                         (code, body['process'], body['status'], body['task_id']))
        self.assertEqual([{'args': (job.pk,), 'kwargs': {'process': 'animate'}}], self.sent)
        job.refresh_from_db()
        self.assertEqual(('RUNNING', 'task-1', 0, ''),
                         (job.status, job.task_id, job.progress, job.error_message))

    def test_an_unknown_process_is_refused_and_nothing_is_sent(self):
        job = self._job()
        code, body = self._post(self.view, job, 'mix')
        self.assertEqual(400, code)
        self.assertIn('process inconnu', body['error'])
        job.refresh_from_db()
        self.assertEqual(('PENDING', [], 40), (job.status, self.sent, job.progress))

    def test_a_process_without_object_for_this_card_is_refused(self):
        """A card that brings its audio has no voice to synthesize."""
        job = self._job(mode='standalone', text_content='', audio_input='x/voice.wav')
        code, body = self._post(self.view, job, 'speak')
        self.assertEqual(400, code)
        self.assertIn("n'a pas lieu", body['error'])
        self.assertEqual([], self.sent)

    def test_a_card_already_running_answers_409_and_is_not_sent_twice(self):
        job = self._job(status='RUNNING')
        code, body = self._post(self.view, job, 'animate')
        self.assertEqual((409, []), (code, self.sent))
        self.assertIn('en cours', body['error'])

    def test_the_card_of_someone_else_is_not_found(self):
        job = self._job()
        stranger = User.objects.create_user('process_start_stranger', password='x')
        with self.assertRaises(Http404):
            self._post(self.view, job, 'animate', user=stranger)
        job.refresh_from_db()
        self.assertEqual(('PENDING', []), (job.status, self.sent))

    def test_a_reset_that_depends_on_the_process_receives_it(self):
        seen = []
        view = make_process_start_view(
            work_model=AvatarJob, task_for=lambda job: SimpleNamespace(
                apply_async=lambda **kw: SimpleNamespace(id='task-2')),
            get_user=lambda request: request.user,
            reset_for_process=lambda job, process: seen.append((job.pk, process)))
        job = self._job()
        self.assertEqual(200, self._post(view, job, 'animate')[0])
        self.assertEqual([(job.pk, 'animate')], seen)

    def test_a_launch_from_chosen_cards_is_noted_for_its_task_until_any_other_launch(self):
        """2026-12-24 : `keep_upstreams` (a step started from a selection of the cards its upstream
        rendered) travels to the task as a note under the lock of the launch — for THIS step only,
        read at each delivery, and forgotten by the next launch of the card whatever it is. So do the
        settings such a launch takes for itself (`launch_settings`) : the card keeps its own."""
        from wama.common.utils.process_control import keeps_upstreams, launch_settings_of
        from wama.common.utils.process_views import start_one_process
        job = self._job()
        task = SimpleNamespace(apply_async=lambda **kw: SimpleNamespace(id='task-3'))
        _item, _task, refused = start_one_process(AvatarJob, job.pk, 'animate', user=self.user,
                                                  task_for=lambda job: task, keep_upstreams=True,
                                                  launch_settings={'quality': 'high'})
        self.assertIsNone(refused)
        self.assertEqual((True, True, False), (keeps_upstreams(job, 'animate'),
                                               keeps_upstreams(job, 'animate'),
                                               keeps_upstreams(job, 'speak')))
        self.assertEqual([{'quality': 'high'}, {'quality': 'high'}, {}, {}],
                         [launch_settings_of(job, step) for step in ('animate', 'animate', 'speak', '')])
        AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
        self.assertEqual(200, self._post(self.view, job, 'animate')[0])
        self.assertFalse(keeps_upstreams(job, 'animate'), 'the ▶ of the band replays what is stale')
        self.assertEqual({}, launch_settings_of(job, 'animate'), 'the ▶ of the band : the settings of the card')

    def test_the_answer_given_on_the_page_reaches_the_launch_once(self):
        """2026-12-24, decision of 2026-11-19 (b) : the page asks BEFORE the ▶ of a step
        (`queue-actions.js`) ; « do not replay » travels as a one-use grant the ordinary launch
        consumes — of that user, for that step, gone with the next launch whatever it is."""
        from wama.common.utils.process_control import grant_kept_upstreams, keeps_upstreams
        job = self._job()
        grant_kept_upstreams(AvatarJob, job.pk, self.user, 'animate')
        self.assertEqual(200, self._post(self.view, job, 'animate')[0])
        self.assertTrue(keeps_upstreams(job, 'animate'))
        AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
        self.assertEqual(200, self._post(self.view, job, 'animate')[0])
        self.assertFalse(keeps_upstreams(job, 'animate'), 'a grant is for ONE launch')

    def test_counter_proof_a_grant_for_another_step_or_another_user_keeps_nothing(self):
        from wama.common.utils.process_control import grant_kept_upstreams, keeps_upstreams
        other = User.objects.create_user('process_start_other', password='x')
        for holder, step in ((self.user, 'speak'), (other, 'animate')):
            with self.subTest(holder=holder.username, step=step):
                job = self._job()
                grant_kept_upstreams(AvatarJob, job.pk, holder, step)
                self.assertEqual(200, self._post(self.view, job, 'animate')[0])
                self.assertFalse(keeps_upstreams(job, 'animate'))
                AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
                self.assertEqual(200, self._post(self.view, job, step)[0])
                self.assertFalse(keeps_upstreams(job, step), 'the grant did not survive a launch')

    def test_a_grant_never_outlives_the_gesture_it_answered(self):
        """Fresh-eyes review of 2026-12-24 : the grant is taken at the ENTRANCE of the step launcher
        — a launch that does not go (the card already runs) consumes it too ; and a door that
        carries its own answer (the assistant : « replay ») is not overruled by a grant a page left."""
        from wama.common.utils.process_control import grant_kept_upstreams, keeps_upstreams
        from wama.common.utils.process_views import start_one_process
        job = self._job()
        grant_kept_upstreams(AvatarJob, job.pk, self.user, 'animate')
        AvatarJob.objects.filter(pk=job.pk).update(status='RUNNING')
        self.assertEqual(409, self._post(self.view, job, 'animate')[0])
        AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
        self.assertEqual(200, self._post(self.view, job, 'animate')[0])
        self.assertFalse(keeps_upstreams(job, 'animate'), 'the grant went with the launch turned down')
        AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
        grant_kept_upstreams(AvatarJob, job.pk, self.user, 'animate')
        task = SimpleNamespace(apply_async=lambda **kw: SimpleNamespace(id='task-5'))
        _item, _task, refused = start_one_process(
            AvatarJob, job.pk, 'animate', user=self.user, task_for=lambda job: task,
            keep_upstreams=False)
        self.assertIsNone(refused)
        self.assertFalse(keeps_upstreams(job, 'animate'), 'the door said « replay »')
        AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
        self.assertEqual(200, self._post(self.view, job, 'animate')[0])
        self.assertFalse(keeps_upstreams(job, 'animate'), 'and the grant it met is gone')
        # Second fresh-eyes review : a grant whose gesture was given up is dropped by ANY launch of
        # the card (the whole card here), not only by the launcher of a step.
        from wama.common.utils.process_control import begin_processing
        AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
        grant_kept_upstreams(AvatarJob, job.pk, self.user, 'animate')
        self.assertIsNone(begin_processing(AvatarJob, job.pk, user=self.user)[1])
        AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
        self.assertEqual(200, self._post(self.view, job, 'animate')[0])
        self.assertFalse(keeps_upstreams(job, 'animate'), 'the launch of the card dropped the grant')

    def test_a_door_without_the_answer_gets_the_question_and_sends_nothing(self):
        """The assistant has no page to ask on : its launch is refused WITH the question
        (`NEEDS_ANSWER`, the whole question for the gesture it shows), and goes once the USER
        agreed. Until then an answer is only PROPOSED (2026-12-24 : the door let a model answer
        « keep » by itself)."""
        from unittest import mock

        from wama.common.utils.process_control import keeps_upstreams
        from wama.common.utils.process_views import NEEDS_ANSWER, start_one_process
        job = self._job()
        task = SimpleNamespace(apply_async=lambda **kw: self.sent.append(kw)
                               or SimpleNamespace(id='task-4'))
        asked = {'text': '« Animer » dépend de « Dire »…', 'upstreams': [{'key': 'speak'}]}
        with mock.patch.object(AppPipeline, 'upstream_question', return_value=asked):
            for proposed in (None, False, True):
                _item, _task, refused = start_one_process(
                    AvatarJob, job.pk, 'animate', user=self.user, task_for=lambda job: task,
                    ask_upstreams=True, keep_upstreams=proposed)
                self.assertEqual((NEEDS_ANSWER, asked['text'], asked), refused, proposed)
                job.refresh_from_db()
                self.assertEqual(('PENDING', []), (job.status, self.sent))
            _item, _task, refused = start_one_process(
                AvatarJob, job.pk, 'animate', user=self.user, task_for=lambda job: task,
                keep_upstreams=True)
            self.assertIsNone(refused, 'the answer « keep », agreed, is an answer')
            self.assertTrue(keeps_upstreams(job, 'animate'))
            AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
            self.assertEqual(200, self._post(self.view, job, 'animate')[0],
                             'the ▶ of the page is never refused : the page asked before')
        # Fresh reviewer, 2026-12-24 : « keep » ANSWERS a question. With none to ask (the stale upstream is
        # cheap : the ▶ of the page replays it without asking), a « keep » a model filled in is no agreement —
        # the step left with it, and its band said « up to date » over a stale upstream. A selection keeps by
        # RULE (`start_on_selection`), question or not.
        with mock.patch.object(AppPipeline, 'upstream_question', return_value=None):
            for confirmed in (False, True):
                AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
                _item, _task, refused = start_one_process(
                    AvatarJob, job.pk, 'animate', user=self.user, task_for=lambda job: task,
                    ask_upstreams=not confirmed, keep_upstreams=True, keep_answers=True)
                self.assertIsNone(refused, confirmed)
                self.assertFalse(keeps_upstreams(job, 'animate'), 'nothing was asked : nothing is kept')
            AvatarJob.objects.filter(pk=job.pk).update(status='PENDING')
            self.assertIsNone(start_one_process(AvatarJob, job.pk, 'animate', user=self.user,
                                                task_for=lambda job: task, keep_upstreams=True)[2])
            self.assertTrue(keeps_upstreams(job, 'animate'), 'kept by rule')

    def test_a_model_known_only_at_launch_leaves_the_decision_to_the_task(self):
        """Under « auto » the composer does not know which processes take place before the task
        draws the model (`requested_model` gives None) : the view does not refuse on a guess."""
        real = pipeline_of(self._job())
        undecided = AppPipeline('avatarizer', real.specs, label='Demo', model_of=lambda job: None)
        APP_PIPELINES['avatarizer'] = undecided
        self.addCleanup(APP_PIPELINES.__setitem__, 'avatarizer', real)
        job = self._job(mode='standalone', text_content='', audio_input='x/voice.wav')
        code, body = self._post(self.view, job, 'speak')
        self.assertEqual((200, 'speak'), (code, body['process']))


class BatchStepRunTest(TestCase):
    """The ▶ of ONE step on every card of a BATCH (2026-11-18, decision of Fabien : « le plus simple
    pour permettre de relancer un sous-process sur toutes les cards filles ») — the ▶ of the step
    of each card (`start_one_process`), never a second launch : a card where the step does not
    take place, a running card and a card of someone else are skipped and SAID, the others start
    with the process ; the mother card's band reads its rows from the cards' own rows."""

    def setUp(self):
        from unittest import mock

        from wama.avatarizer.models import BatchAvatarJob, BatchAvatarJobItem
        self.user = User.objects.create_user('batch_step_owner', password='x')
        self.sent = []
        task = SimpleNamespace(apply_async=lambda **kw: self.sent.append(kw)
                               or SimpleNamespace(id=f'task-{len(self.sent)}'))
        declared = SimpleNamespace(task_of=lambda job: task, reset_on_start=None)
        for target, value in (('wama.common.utils.item_views.declaration_for', declared),
                              ('wama.common.utils.process_views.process_reset_for', None)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.batch = BatchAvatarJob.objects.create(user=self.user, total=3)
        self.spoken = self._job()
        self.recorded = self._job(mode='standalone', text_content='', audio_input='x/voice.wav')
        self.running = self._job(status='RUNNING')
        for row, job in enumerate((self.spoken, self.recorded, self.running)):
            BatchAvatarJobItem.objects.create(batch=self.batch, job=job, row_index=row)

    def _job(self, **kw):
        values = dict(user=self.user, mode='pipeline', text_content='Bonjour.',
                      avatar_source='upload', avatar_upload='x/face.png')
        values.update(kw)
        return AvatarJob.objects.create(**values)

    def _post(self, process, user=None, **fields):
        from wama.common.views import api_process_on_batch
        request = RequestFactory().post('/', fields)
        request.user = user or self.user
        response = api_process_on_batch(request, surface='avatarizer', pk=self.batch.pk,
                                        process=process)
        return response.status_code, json.loads(response.content)

    def test_each_card_where_the_step_takes_place_runs_it_and_the_others_are_said(self):
        code, body = self._post('speak')
        self.assertEqual((200, [self.spoken.pk]), (code, body['started']))
        self.assertEqual([{'args': (self.spoken.pk,), 'kwargs': {'process': 'speak'}}], self.sent)
        reasons = {row['id']: row['reason'] for row in body['skipped']}
        self.assertEqual({self.recorded.pk, self.running.pk}, set(reasons))
        self.assertIn("n'a pas lieu", reasons[self.recorded.pk])
        self.assertIn('en cours', reasons[self.running.pk])
        self.spoken.refresh_from_db()
        self.assertEqual('RUNNING', self.spoken.status)

    def test_a_grant_left_on_one_card_does_not_answer_for_the_gesture_of_the_batch(self):
        """Second fresh-eyes review of 2026-12-24 : the ▶ of a step on a LOT carries no answer to
        « replay the upstream ? » — a grant recorded from the band of one card is consumed, never
        followed."""
        from wama.common.utils.process_control import grant_kept_upstreams, keeps_upstreams
        grant_kept_upstreams(AvatarJob, self.spoken.pk, self.user, 'speak')
        self.assertEqual([self.spoken.pk], self._post('speak')[1]['started'])
        self.assertFalse(keeps_upstreams(self.spoken, 'speak'))
        AvatarJob.objects.filter(pk=self.spoken.pk).update(status='PENDING')
        self._post('speak')
        self.assertFalse(keeps_upstreams(self.spoken, 'speak'), 'and it is gone')

    ASKED = {'process': 'animate', 'label': 'Animer', 'text': '« Animer » dépend de « Dire »…',
             'keep_label': 'Ne pas la rejouer',
             'upstreams': [{'key': 'speak', 'label': 'Dire', 'duration_s': 376,
                            'duration_text': '6 min 16 s'}]}

    def test_a_costly_stale_upstream_is_asked_once_for_the_whole_batch(self):
        """2026-12-24 (Fabien : « ce n'est pas normal ») — the ▶ of a step on a LOT replayed the
        stale upstreams of every card without asking (decision of 2026-11-19 : never in silence).
        Without an answer NOTHING starts and the question comes back, gathered over the cards
        that would start ; the answer holds for the whole lot."""
        from unittest import mock

        from wama.common.services import card_activity
        from wama.common.utils.process_control import keeps_upstreams
        from wama.common.utils.process_views import NEEDS_ANSWER
        cards = [self.spoken.pk, self.recorded.pk]
        with mock.patch.object(AppPipeline, 'upstream_question', return_value=self.ASKED):
            code, body = self._post('animate')
            self.assertEqual((NEEDS_ANSWER, []), (code, self.sent))
            asked = body['question']
            self.assertEqual((cards, 3, 'Animer'), (asked['cards'], asked['total'], asked['label']),
                             'the running card would not start : it does not ask')
            self.assertEqual([{'key': 'speak', 'label': 'Dire', 'cards': 2, 'duration_s': 752,
                               'duration_text': asked['upstreams'][0]['duration_text']}],
                             asked['upstreams'], 'each upstream once, with what it costs on the lot')
            self.assertIn('« Dire » (environ ', asked['text'])
            self.assertIn('2 cards)', asked['text'])
            self.assertIn('sur 2 des 3 cards du lot', asked['text'])
            self.assertEqual(asked['text'], body['error'])
            self.assertEqual({'PENDING'}, set(AvatarJob.objects.filter(pk__in=cards)
                                              .values_list('status', flat=True)))
            # the door that has no agreement yet asks even with a proposed answer (the assistant)
            self.assertEqual(NEEDS_ANSWER, self._post('animate', upstreams='keep', ask='1')[0])
            self.assertEqual((400, []), (self._post('animate', upstreams='maybe')[0], self.sent))
            card_activity.set_active(self.recorded, False)
            self.assertEqual([self.spoken.pk], self._post('animate')[1]['question']['cards'],
                             'a card turned off would not start either')
            card_activity.set_active(self.recorded, True)
            code, body = self._post('animate', upstreams='keep')
            self.assertEqual((200, cards), (code, body['started']))
            self.assertTrue(all(keeps_upstreams(job, 'animate')
                                for job in (self.spoken, self.recorded)))
            AvatarJob.objects.filter(pk__in=cards).update(status='PENDING')
            self.assertEqual(cards, self._post('animate', upstreams='replay')[1]['started'])
            self.assertFalse(any(keeps_upstreams(job, 'animate')
                                 for job in (self.spoken, self.recorded)))
        with mock.patch.object(AppPipeline, 'upstream_question', return_value={}):
            AvatarJob.objects.filter(pk__in=cards).update(status='PENDING')
            self.assertEqual(cards, self._post('animate')[1]['started'], 'nothing to ask : it goes')
            # … and « keep » answers nothing there (fresh reviewer, same day) : the daughter is replayed.
            AvatarJob.objects.filter(pk__in=cards).update(status='PENDING')
            body = self._post('animate', upstreams='keep')[1]
            self.assertEqual((cards, 'replay'), (body['started'], body['upstreams']), 'and it is SAID')
            self.assertFalse(any(keeps_upstreams(job, 'animate')
                                 for job in (self.spoken, self.recorded)))
        # A lot where ONE daughter has the question : the answer covers what the question SHOWED — that
        # daughter. The one whose own stale upstream is cheap asked nothing : it replays it, as by its own
        # ▶ (two fresh reviewers read it both ways on 2026-12-24 ; held this way until Fabien decides).
        with mock.patch.object(AppPipeline, 'upstream_question',
                               side_effect=lambda item, *a, **k: self.ASKED
                               if item.pk == self.spoken.pk else {}):
            AvatarJob.objects.filter(pk__in=cards).update(status='PENDING')
            body = self._post('animate', upstreams='keep')[1]
            self.assertEqual((cards, 'keep', [self.spoken.pk]),
                             (body['started'], body['upstreams'], body['kept']))
            self.assertEqual((True, False), (keeps_upstreams(self.spoken, 'animate'),
                                             keeps_upstreams(self.recorded, 'animate')))
            # … and what is SAID follows what LEFT : the daughter that had the question turned down at
            # its launch, nothing was kept (fresh reviewer on `a81a64c26`).
            from wama.common.utils import process_views
            real = process_views.start_one_process

            def turned_down(model, pk, *args, **kwargs):
                if pk == self.spoken.pk:
                    return None, None, (409, 'déjà en cours')
                return real(model, pk, *args, **kwargs)
            AvatarJob.objects.filter(pk__in=cards).update(status='PENDING')
            with mock.patch.object(process_views, 'start_one_process', side_effect=turned_down):
                body = self._post('animate', upstreams='keep')[1]
            self.assertEqual(([self.recorded.pk], 'replay', []),
                             (body['started'], body['upstreams'], body['kept']))

    def test_a_duration_never_measured_is_said_and_never_summed(self):
        from unittest import mock

        from wama.common.utils.process_views import batch_upstream_question
        unknown = {**self.ASKED, 'upstreams': [{**self.ASKED['upstreams'][0], 'duration_s': None,
                                                'duration_text': ''}]}
        answers = iter((self.ASKED, unknown))
        with mock.patch.object(AppPipeline, 'upstream_question',
                               side_effect=lambda *a, **k: next(answers)):
            asked = batch_upstream_question([self.spoken, self.recorded], 'animate', user=self.user)
        self.assertIsNone(asked['upstreams'][0]['duration_s'])
        self.assertIn('« Dire » (durée jamais mesurée, 2 cards)', asked['text'])
        self.assertIn('sur les 2 cards du lot', asked['text'])

    def test_the_assistant_tool_holds_the_question_of_the_batch_until_the_user_agrees(self):
        """The tool of the assistant is the same door (`api_process_on_batch`) : without the
        user's agreement (`confirm`, which the assistant's gate takes away from a model) it
        launches nothing and gives the gesture to confirm — the answer is only proposed."""
        from unittest import mock

        from wama import tool_api
        from wama.common.utils.process_control import keeps_upstreams
        cards = [self.spoken.pk, self.recorded.pk]
        with mock.patch.object(AppPipeline, 'upstream_question', return_value=self.ASKED), \
                mock.patch.object(tool_api, '_batch_write_refusal', return_value=None):
            for proposed, said in (('', "en rejouant d'abord « Dire »"),
                                   ('replay', "en rejouant d'abord « Dire »"),
                                   ('keep', 'sans rejouer « Dire »')):
                held = tool_api.start_process_on_batch(self.user, 'avatarizer', self.batch.pk,
                                                       'animate', upstreams=proposed)
                self.assertTrue(held.get('awaiting_confirmation'), held)
                self.assertEqual(proposed or 'replay', held['upstreams'])
                self.assertIn(f'Lancer « Animer » sur le lot (2 cards) {said}', held['gesture'])
                self.assertEqual([], self.sent)
            self.assertIn('upstreams', tool_api.start_process_on_batch(
                self.user, 'avatarizer', self.batch.pk, 'animate', upstreams='maybe')['error'])
            done = tool_api.start_process_on_batch(self.user, 'avatarizer', self.batch.pk,
                                                   'animate', upstreams='keep', confirm=True)
            self.assertEqual(cards, done.get('started'), done)
            self.assertTrue(keeps_upstreams(self.spoken, 'animate'))
            AvatarJob.objects.filter(pk__in=cards).update(status='PENDING')
            self.assertNotIn('note', done, 'a « keep » that was followed has nothing to add')
            done = tool_api.start_process_on_batch(self.user, 'avatarizer', self.batch.pk,
                                                   'animate', confirm=True)
            self.assertEqual(cards, done.get('started'), 'yes to the question as put : replay')
            self.assertFalse(keeps_upstreams(self.spoken, 'animate'))
        # A « keep » that answered nothing kept nothing — and the tool SAYS it (second fresh reviewer,
        # 2026-12-24 : it returned « started » alone, the model announced a result taken as it was).
        with mock.patch.object(AppPipeline, 'upstream_question', return_value={}), \
                mock.patch.object(tool_api, '_batch_write_refusal', return_value=None):
            AvatarJob.objects.filter(pk__in=cards).update(status='PENDING')
            done = tool_api.start_process_on_batch(self.user, 'avatarizer', self.batch.pk,
                                                   'animate', upstreams='keep', confirm=True)
            self.assertEqual(cards, done.get('started'), done)
            self.assertIn("n'a rien gardé", done.get('note', ''))

    def test_a_card_its_batch_turned_off_is_skipped_and_said(self):
        """Revérification du 2026-12-20 : « Tout lancer » et le ▶ du lot sautaient les cards
        désactivées, le ▶ d'une ÉTAPE sur le lot les lançait — même règle partout."""
        from wama.common.services import card_activity
        card_activity.set_active(self.spoken, False)
        code, body = self._post('speak')
        self.assertEqual([], self.sent)
        reasons = {row['id']: row['reason'] for row in body['skipped']}
        self.assertEqual('card désactivée', reasons[self.spoken.pk])

    def test_a_batch_where_no_card_starts_answers_400_with_the_reasons(self):
        AvatarJob.objects.filter(pk=self.spoken.pk).update(status='RUNNING')
        code, body = self._post('speak')
        self.assertEqual((400, []), (code, self.sent))
        self.assertIn("n'a pas lieu", body['error'])

    def test_the_batch_of_someone_else_is_not_found(self):
        stranger = User.objects.create_user('batch_step_stranger', password='x')
        with self.assertRaises(Http404):
            self._post('animate', user=stranger)
        self.assertEqual([], self.sent)

    def test_the_mother_card_band_counts_each_step_on_the_cards_where_it_takes_place(self):
        from django.template.loader import render_to_string
        from wama.common.services.process_pipeline import decorate_cards
        from wama.common.templatetags.wama_actions import batch_process_rows
        jobs = decorate_cards([self.spoken, self.recorded, self.running])
        info = {'obj': self.batch, 'items': [SimpleNamespace(elem=job) for job in jobs]}
        rows = {row['key']: row for row in batch_process_rows('avatarizer', None, info)}
        self.assertEqual((2, 3), (rows['speak']['active'], rows['animate']['active']))
        # A step's state is read from its runs, not from the card : nothing ran yet.
        self.assertEqual(('PENDING', 0), (rows['animate']['status'], rows['animate']['done']))
        self.assertEqual(f'/common/api/batch/avatarizer/{self.batch.pk}/process/speak/',
                         rows['speak']['url'])
        html = render_to_string('common/_batch_processes.html',
                                {'app': 'avatarizer', 'domain': None, 'batch_info': info})
        self.assertIn(f'data-batch-process-url="{rows["animate"]["url"]}"', html)
        # The plan of the batch (`batch_plan`, 2026-12-10) : what makes a step vary is said on its
        # mark and in its tooltip, by the label of the setting (here the text each card speaks).
        self.assertTrue(rows['speak']['varies'])
        self.assertTrue(rows['speak']['plan'].startswith('varie : '), rows['speak']['plan'])
        self.assertIn('data-plan-varies="1"', html)


class MotherBandFollowsItsDaughtersTest(SimpleTestCase):
    """2026-12-07 (Fabien, lot #1990 du Reader : « la card de lot n'a pas suivi l'avancement des
    cards filles — le lot indique le process encore en cours, alors que les cards filles ont terminé
    leurs pipelines ») : the band of a lot's steps was rendered once, with the page. It is now read
    again, in the browser, on the bands of its daughters — by THE rule of the server."""

    JS = Path(__file__).resolve().parent.parent / 'static' / 'common' / 'js' / 'queue-actions.js'
    CASES = (['SUCCESS', 'SUCCESS'], ['SUCCESS', 'RUNNING'], ['SUCCESS', 'AWAITING_RESOURCES'],
             ['SUCCESS', 'FAILURE'], ['STALE', 'SUCCESS'], ['PENDING', 'SUCCESS'],
             ['FAILURE', 'RUNNING'], ['PENDING', 'PENDING'], [])

    def _v8(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        v8 = MiniRacer()
        v8.eval("""
            var document = {cookie: '', readyState: 'loading', addEventListener: function () {},
                            querySelector: function () { return null; },
                            querySelectorAll: function () { return []; }};
            var window = {location: {href: 'http://t/'},
                          WamaApp: {isOpenStatus: function (s) {
                              return s === 'RUNNING' || s === 'AWAITING_RESOURCES'; }}};
            var WamaApp = window.WamaApp;
            function el(attrs) {
                var e = {dataset: attrs.dataset || {}, textContent: attrs.text || '', title: '',
                         kids: attrs.kids || {}, list: attrs.list || []};
                e.querySelector = function (s) {
                    for (var k in e.kids) { if (s.indexOf(k) !== -1) return e.kids[k]; }
                    return null; };
                e.querySelectorAll = function () { return e.list; };
                return e;
            }
            // A step of a daughter's band : its state (active / na) and its dot.
            function row(key, state, status) {
                return el({dataset: {process: key, state: state},
                           kids: {'.wama-status-dot': el({dataset: {s: status}})}});
            }
            function daughter(rows) {
                var kids = {};
                rows.forEach(function (r) { kids['[data-process="' + r.dataset.process + '"]'] = r; });
                return el({kids: kids});
            }
            function step(key, status) {
                return el({dataset: {process: key},
                           kids: {'.wama-status-dot': el({dataset: {s: status}}),
                                  // The mark of the plan (« = », « ⑂ ») is a note too: the count is the <small>.
                                  'small.wcv3-proc-note': el({text: '0/2'}),
                                  '.wcv3-proc-name': el({text: 'Lecture'})}});
            }
        """)
        v8.eval(self.JS.read_text(encoding='utf-8'))
        return v8

    def test_the_rule_is_the_servers(self):
        from wama.common.services.process_runs import batch_step_status
        v8 = self._v8()
        for statuses in self.CASES:
            with self.subTest(statuses=statuses):
                done = statuses.count('SUCCESS')
                self.assertEqual(batch_step_status(statuses),
                                 v8.eval(f'window.WamaQueueActions.batchStepStatus('
                                         f'{json.dumps(statuses)}, {done})'))

    def test_a_step_finished_on_every_daughter_is_no_longer_running(self):
        v8 = self._v8()
        out = v8.eval("""(function () {
            var read = step('read', 'RUNNING'), second = step('second_read', 'RUNNING');
            var band = el({list: [read, second]});
            var group = el({kids: {'[data-batch-processes]': band}});
            var cards = [daughter([row('read', 'active', 'SUCCESS'), row('second_read', 'active', 'SUCCESS')]),
                         daughter([row('read', 'active', 'SUCCESS'), row('second_read', 'na', 'PENDING')])];
            window.WamaQueueActions.syncBatchSteps(group, cards);
            var mid = [read.kids['.wama-status-dot'].dataset.s, read.kids['small.wcv3-proc-note'].textContent,
                       second.kids['.wama-status-dot'].dataset.s, second.kids['small.wcv3-proc-note'].textContent];
            // A daughter relaunched : the step of the lot is running again.
            cards[1].kids['[data-process="read"]'].kids['.wama-status-dot'].dataset.s = 'RUNNING';
            window.WamaQueueActions.syncBatchSteps(group, cards);
            return mid.concat([read.kids['.wama-status-dot'].dataset.s, read.title]);
        })()""")
        self.assertEqual(['SUCCESS', '2/2', 'SUCCESS', '1/1', 'RUNNING',
                          'Lecture : à jour sur 1 card sur 2'], list(out))

    def test_a_daughter_without_its_band_leaves_the_mother_as_it_is(self):
        v8 = self._v8()
        out = v8.eval("""(function () {
            var read = step('read', 'RUNNING');
            var group = el({kids: {'[data-batch-processes]': el({list: [read]})}});
            window.WamaQueueActions.syncBatchSteps(group, [daughter([row('read', 'active', 'SUCCESS')]),
                                                           daughter([])]);
            return read.kids['.wama-status-dot'].dataset.s;
        })()""")
        self.assertEqual('RUNNING', out, 'nothing is guessed from half of the daughters')

    def test_the_foot_of_a_lot_says_what_the_server_says(self):
        """The foot (`_batch_foot.html`) read again on the cards of the page: a dot per ACTIVE card, one for all
        beyond the server's bound, « 2 sur 3 » — and nothing written when nothing moved: the observer of the queue
        reads the lot again at each write."""
        from types import SimpleNamespace
        from wama.common.services.batch_identity import FOOT_DOTS, foot_of
        v8 = self._v8()
        v8.eval("""
            var writes = 0;
            document.createElement = function () { return {dataset: {}}; };
            function foot() {
                var said = {}, dots = {children: [], appendChild: function (d) { writes++; this.children.push(d); }};
                Object.defineProperty(dots, 'textContent', {set: function () { writes++; this.children = []; }});
                return {dots: dots, said: said, querySelector: function (s) {
                    if (s.indexOf('data-foot-dots') !== -1) return dots;
                    var k = s.indexOf('ratio') !== -1 ? 'ratio' : 'count';
                    ['running', 'failed'].forEach(function (one) { if (s.indexOf(one) !== -1) k = one; });
                    return said[k] = said[k] || {textContent: '', hidden: true}; }};
            }
            function sync(group, statuses, off) {
                window.WamaQueueActions.syncFoot(group, statuses.map(function (s, i) {
                    return {dataset: {status: s}, classList: {contains: function () { return off.indexOf(i) !== -1; }}}; }));
                return JSON.stringify([group.dots.children.map(function (d) { return d.dataset.s; }),
                                       group.said.count.textContent, group.said.ratio.textContent,
                                       ['running', 'failed'].map(function (k) {
                                           return group.said[k].hidden ? 0 : parseInt(group.said[k].textContent, 10); })]);
            }
        """)
        for statuses, off in ((['SUCCESS', 'RUNNING', 'PENDING'], []), (['SUCCESS', 'FAILURE', 'SUCCESS'], [1]),
                              (['SUCCESS'] * FOOT_DOTS, []), (['SUCCESS'] * FOOT_DOTS + ['RUNNING'], []), (['SUCCESS'], [0])):
            with self.subTest(statuses=statuses, off=off):
                cards = [SimpleNamespace(pk=i, status=s, derived_role=f'variation:{i}') for i, s in enumerate(statuses)]
                said = foot_of({'derived_of': 9, 'items': cards, 'inactive': {str(i) for i in off}})
                call = f'sync(g, {json.dumps(statuses)}, {off})'
                self.assertEqual([said['dots'], said['count'], said['ratio'], [said['running'], said['failed']]],
                                 json.loads(v8.eval(f'var g = foot(); {call}')))
                self.assertEqual(0, v8.eval(f'writes = 0; {call}; writes'), 'nothing moved, nothing written')

    def test_the_frame_of_a_source_says_what_the_server_says(self):
        """The steps the lot plays, read again on the bands of its ACTIVE variations (`lotStepsSaid`), say word for
        word what `AppPipeline.lot_steps` said — count, state, question of the ▶ — down to no active card at all."""
        from types import SimpleNamespace
        from wama.common.services import process_pipeline
        labels = {'read': 'Lecture', 'sort': 'Tri'}
        v8 = self._v8()
        for bands in ([], [{'read': 'SUCCESS', 'sort': 'SUCCESS'}, {'read': 'SUCCESS', 'sort': 'RUNNING'}],
                      [{'read': 'SUCCESS'}, {'read': 'FAILURE', 'sort': 'SUCCESS'}], [{'read': 'SUCCESS'}], [{}, {}]):
            with self.subTest(bands=bands):
                specs = {key: SimpleNamespace(key=key, label=label) for key, label in labels.items()}
                pipeline = SimpleNamespace(
                    played_by_variations=lambda item: set(labels), ordered=lambda: list(specs.values()), spec=specs.get,
                    _lot_urls=lambda item, cards: (None, lambda key: ''),
                    _bands_of=lambda item, cards: [[{'key': key, 'state': 'active', 'status': status}
                                                    for key, status in band.items()] for band in bands])
                with mock.patch('wama.common.services.batch_plan.variations_of', return_value=[SimpleNamespace(pk=1)]), \
                        mock.patch('wama.common.services.card_activity.active_only', return_value=[object()] * len(bands)):
                    said = process_pipeline.AppPipeline.lot_steps(pipeline, SimpleNamespace())
                told = json.loads(v8.eval('JSON.stringify(window.WamaQueueActions.lotStepsSaid('
                                          f'{json.dumps(labels)}, {json.dumps(bands)}))'))
                self.assertEqual({key: {name: one[name] for name in told[key]} for key, one in said.items()}, told)
                self.assertEqual({'active', 'done', 'status', 'text', 'title', 'confirm'}, set(told['read']))

    def test_the_run_of_a_framed_step_follows_the_lot_and_the_right_of_the_viewer(self):
        """The ▶ framed on a source: cards born since enter its count and its address (`updateLotStep`) ; on a card
        received « en Modification » it opens the notice — it would relaunch the cards of the original —, while a
        collaborator launches it (`ownerOnly`)."""
        def function(name, start, end):
            text = (self.JS.parent / name).read_text(encoding='utf-8')
            return text[text.index(start):].split(end)[0] + end
        v8 = self._v8()
        v8.eval(function('wama-app-base.js', 'function updateLotStep', '\n  }\n') + """
            var run = {dataset: {confirm: 'c', batchProcessUrl: '/lot/1/?of=5'}, hidden: false};
            var step = {dataset: {lotCards: '1,2'}, closest: function () { return null; },
                        querySelector: function (s) { return s === '.batch-proc-run' ? run : null; }};
            function follow(lot) { updateLotStep(step, lot); return JSON.stringify([step.dataset.lotCards, run.dataset.batchProcessUrl]); }
        """)
        said = {'status': 'RUNNING', 'active': 1, 'done': 0, 'confirm': 'c'}
        for more, expected in (({}, ['1,2', '/lot/1/?of=5']), ({'cards': [1, 2, 9], 'url': '/lot/7/?of=5'}, ['1,2,9', '/lot/7/?of=5'])):
            self.assertEqual(expected, json.loads(v8.eval(f'follow({json.dumps({**said, **more})})')))
        v8.eval(function('wama-card-menu.js', 'var OWNER_ONLY =', '\n    }\n'))
        for collab, own, kept in ((True, False, False), (True, True, False), (False, True, True), (False, False, True)):
            with self.subTest(collaborates=collab, own_version=own):
                held = v8.eval(f'ownerOnly({json.dumps(collab)}, {json.dumps(own)})')
                self.assertEqual(kept, '.batch-proc-run' in held)
                self.assertIn('.delete-btn', held)

    def test_the_page_follows_the_dots_changed_in_place(self):
        src = self.JS.read_text(encoding='utf-8')
        self.assertIn("attributeFilter: ['data-status', 'data-s']", src)
        self.assertIn('syncBatchSteps(group, cards);', src)


class EveryPipelineAppExposesTheRunButtonTest(TestCase):
    """Generic over the fleet : every app that DECLARES a pipeline routes `start/<pk>/<process>/`
    through the factory — a new pipeline app cannot forget the ▶ of a process, nor write its own."""

    def test_each_declared_pipeline_has_the_route_and_the_factory_view(self):
        from django.urls import NoReverseMatch, reverse
        from django.urls import resolve
        from wama.common.catalog.function_catalog import load_all
        load_all()
        self.assertGreaterEqual(len(APP_PIPELINES), 7, sorted(APP_PIPELINES))
        for app in sorted(APP_PIPELINES):
            if app.startswith('demo'):
                continue
            with self.subTest(app=app):
                try:
                    url = reverse(f'{app}:start_process', args=[1, 'x'])
                except NoReverseMatch:
                    self.fail(f"{app} déclare un pipeline sans route `start_process`")
                view = resolve(url).func
                while hasattr(view, '__wrapped__'):
                    view = view.__wrapped__
                self.assertEqual('wama.common.utils.process_views', view.__module__,
                                 f"{app} : ▶ d'un process écrit à la main")
