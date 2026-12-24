"""Relaunching a card WHILE it runs (2026-10-22, decision of Fabien).

« On accepte l'enregistrement des réglages pendant un traitement et on permet de relancer le job
complet ou par étapes, à condition que l'arrêt de la tâche en cours soit bien géré et la relance
soit bien gérée aussi. Il faut aussi demander confirmation à l'utilisateur. »

Four pieces, one test class each:
  * the task skeleton stops COOPERATIVELY — a `--pool=solo` worker cannot be killed mid-task —:
    a launch the element no longer carries (relaunched, stopped) withdraws and writes nothing
    (`task_skeleton.LaunchSuperseded`);
  * `begin_processing` replaces a running launch only with the user's CONFIRMED grant
    (`process_control.grant_replace`, consumed once, by that user only);
  * the common view that records the grant (`common:api_replace_grant`) and every app's settings
    route, which now accept a running element without rewriting what its task writes
    (`batch_views.columns_changed`);
  * the confirmation itself, in the common card actions (`queue-actions.js`), run in V8.
"""
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.utils import task_skeleton
from wama.common.utils.process_control import begin_processing, grant_replace
from wama.common.utils.task_skeleton import run_item_task


def _task(task_id, retries=0):
    class _T:
        class request:
            id = task_id
            delivery_info = {}
    _T.request.retries = retries
    return _T


class _SynthesisCase(TestCase):
    """A witness element of an app that runs on the skeleton (the synthesizer)."""

    def setUp(self):
        from wama.synthesizer.models import VoiceSynthesis
        self.user = get_user_model().objects.create_user('relaunch_owner', password='x')
        self.model = VoiceSynthesis
        self.item = VoiceSynthesis.objects.create(user=self.user, text_content='bonjour',
                                                  status='RUNNING', task_id='launch-a')
        cache.delete(task_skeleton._launch_key('synthesizer', self.item.pk))

    def _row(self):
        return self.model.objects.values('status', 'task_id', 'error_message').get(pk=self.item.pk)

    def _run(self, glue, task_id='launch-a', retries=0):
        # `close_old_connections()` would close the TestCase connection (see the redelivery tests).
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(task_id, retries), app_id='synthesizer', model=self.model,
                          item_id=self.item.pk, process=glue)


class ASupersededLaunchWritesNothingTest(_SynthesisCase):

    def test_a_relaunched_element_is_left_to_its_new_launch(self):
        def glue(item, ctx):
            # what `begin_processing` then the launching view do while this task runs
            self.model.objects.filter(pk=item.pk).update(task_id='launch-b')
            return {'fields': {'text_content': 'written by the replaced launch'}}
        self._run(glue)
        row = self._row()
        self.assertEqual(('RUNNING', 'launch-b'), (row['status'], row['task_id']),
                         'the replaced launch wrote its end over the new one')
        self.assertEqual('bonjour', self.model.objects.get(pk=self.item.pk).text_content,
                         'the replaced launch wrote its result')

    def test_a_stopped_element_stays_stopped(self):
        """⏹ (`stop_instance`) clears the task and leaves « en cours »: the task cannot be killed
        on a solo worker, it must not then write SUCCESS over the stop."""
        def glue(item, ctx):
            self.model.objects.filter(pk=item.pk).update(status='FAILURE', task_id='',
                                                         error_message="Interrompu par l'utilisateur")
            return {}
        self._run(glue)
        self.assertEqual('FAILURE', self._row()['status'])
        self.assertEqual("Interrompu par l'utilisateur", self._row()['error_message'])

    def test_the_glue_is_stopped_at_its_next_progress(self):
        reached = []

        def glue(item, ctx):
            self.model.objects.filter(pk=item.pk).update(task_id='launch-b')
            ctx.progress(40)
            reached.append('after progress')
            return {}
        with mock.patch.object(task_skeleton, 'CURRENT_CHECK_S', 0.0):
            self._run(glue)
        self.assertEqual([], reached, 'the glue went on after its launch was replaced')
        self.assertEqual('RUNNING', self._row()['status'])

    def test_a_launch_that_is_still_current_ends_as_before(self):
        """Counter-proof: nothing changed under the task, it ends in SUCCESS."""
        self._run(lambda item, ctx: ctx.progress(50) or {})
        self.assertEqual('SUCCESS', self._row()['status'])

    def test_a_task_id_never_seen_proves_nothing(self):
        """The launching view writes the task id just AFTER `.delay()`: until the task has seen
        its own, another id (the previous launch's) is not a replacement."""
        self.model.objects.filter(pk=self.item.pk).update(task_id='previous-launch')
        self._run(lambda item, ctx: {})
        self.assertEqual('SUCCESS', self._row()['status'])

    def test_a_redelivered_launch_remembers_what_it_had_seen(self):
        """Re-delivered to another worker after a wait, the launch keeps what it had seen: a
        relaunch posed during the wait is a replacement there too."""
        cache.set(task_skeleton._launch_key('synthesizer', self.item.pk),
                  {'task': 'launch-a', 'facts': {'current_seen': {'ours': True,
                                                                  'started_active': True}}},
                  timeout=600)
        self.model.objects.filter(pk=self.item.pk).update(task_id='launch-b')
        ran = []
        self._run(lambda item, ctx: ran.append(1) or {}, retries=1)
        self.assertEqual([], ran, 'a replaced launch ran again at its redelivery')
        self.assertEqual(('RUNNING', 'launch-b'), (self._row()['status'], self._row()['task_id']))

    def test_outside_a_worker_nothing_is_checked(self):
        """A direct call (no launch id) keeps the behaviour every test of the apps relies on."""
        def glue(item, ctx):
            self.model.objects.filter(pk=item.pk).update(task_id='')
            return {}
        self._run(glue, task_id='')
        self.assertEqual('SUCCESS', self._row()['status'])


class ReplacingARunningLaunchTest(_SynthesisCase):

    def test_without_a_grant_a_running_element_is_refused(self):
        self.assertEqual((None, 'already_running'),
                         begin_processing(self.model, self.item.pk, user=self.user))

    def test_the_grant_of_its_user_replaces_it_once(self):
        grant_replace(self.model, self.item.pk, self.user)
        item, err = begin_processing(self.model, self.item.pk, user=self.user)
        self.assertIsNone(err)
        self.assertEqual(('RUNNING', ''), (item.status, item.task_id))
        self.assertEqual((None, 'already_running'),
                         begin_processing(self.model, self.item.pk, user=self.user),
                         'a grant is for ONE relaunch')

    def test_the_grant_of_another_user_is_not_taken(self):
        other = get_user_model().objects.create_user('relaunch_other', password='x')
        grant_replace(self.model, self.item.pk, other)
        self.assertEqual((None, 'already_running'),
                         begin_processing(self.model, self.item.pk, user=self.user))

    def test_the_open_lines_of_the_replaced_launch_are_closed(self):
        from wama.common.services import process_runs
        process_runs.start(self.item, process_runs.MAIN_NODE, process_key='synthesizer',
                           task_id='launch-a')
        grant_replace(self.model, self.item.pk, self.user)
        begin_processing(self.model, self.item.pk, user=self.user)
        (line,) = process_runs.lines(self.item)
        self.assertEqual('FAILURE', line.status)

    def test_the_reason_of_an_earlier_failure_does_not_survive_a_launch(self):
        """2026-12-16 : a relaunched transcriber card stayed « en cours » under its old refusal —
        its app reset did not name `error_message`. Cleared by the common start, whatever the app's
        reset (here a callable that does not touch it)."""
        self.model.objects.filter(pk=self.item.pk).update(status='FAILURE',
                                                          error_message='refus antérieur')
        item, err = begin_processing(self.model, self.item.pk, user=self.user,
                                     reset=lambda i: None)
        self.assertIsNone(err)
        self.assertEqual(('RUNNING', ''), (item.status, item.error_message))
        self.assertEqual('', self._row()['error_message'])


class TheReplaceGrantViewTest(_SynthesisCase):

    def _post(self, pk):
        return self.client.post(reverse('common:api_replace_grant'),
                                {'surface': 'synthesizer', 'pk': pk})

    def test_a_running_card_of_its_user_is_granted(self):
        self.client.force_login(self.user)
        r = self._post(self.item.pk)
        self.assertEqual((200, True), (r.status_code, r.json()['granted']))
        _item, err = begin_processing(self.model, self.item.pk, user=self.user)
        self.assertIsNone(err, 'the grant recorded by the view was not consumed by the launch')

    def test_a_card_that_does_not_run_needs_no_grant(self):
        self.model.objects.filter(pk=self.item.pk).update(status='SUCCESS')
        self.client.force_login(self.user)
        self.assertFalse(self._post(self.item.pk).json()['granted'])

    def test_the_same_route_records_that_the_stale_upstreams_are_not_replayed(self):
        """2026-12-24 : the other one-use grant of a launch — the answer to the question asked
        before the ▶ of a step (`AppPipeline.upstream_question`)."""
        from wama.common.services.process_pipeline import pipeline_of
        from wama.common.utils.process_control import ALREADY_RUNNING, take_keep_grant
        step = pipeline_of(self.item).ordered()[-1].key
        self.client.force_login(self.user)
        url = reverse('common:api_replace_grant')
        post = lambda named: self.client.post(url, {'surface': 'synthesizer', 'pk': self.item.pk,
                                                    'keep_upstreams': named}).json()
        # Fresh-eyes review of 2026-12-24 : that answer never grants the STOP of a running card —
        # the question was asked of a card seen at rest ; gone running since, its ▶ is turned down.
        self.assertEqual({'granted': False, 'kept': True}, post(step))
        _item, err = begin_processing(self.model, self.item.pk, user=self.user, process=step)
        self.assertEqual(ALREADY_RUNNING, err)
        # The step launcher takes it (`start_one_process`, `tests_process_views`) : once.
        self.assertTrue(take_keep_grant(self.model, self.item.pk, self.user, step))
        self.assertFalse(take_keep_grant(self.model, self.item.pk, self.user, step))
        self.assertFalse(post('not-a-step')['kept'], 'a step the pipeline does not know gets nothing')

    def test_someone_who_cannot_edit_the_card_gets_nothing(self):
        other = get_user_model().objects.create_user('relaunch_stranger', password='x')
        self.client.force_login(other)
        self.assertEqual(404, self._post(self.item.pk).status_code)
        self.assertEqual((None, 'already_running'),
                         begin_processing(self.model, self.item.pk, user=self.user))


class SettingsSavedDuringTheRunTest(TestCase):
    """Every app's settings route accepts a RUNNING element (the 8 refusals are gone), and a
    settings view writes only what it changed (`columns_changed`)."""

    def test_every_settings_route_accepts_a_running_element(self):
        from wama.common.tests.tests_item_settings_contract import (
            ItemSettingsRouteContractTest, _posted, _surfaces, _writable_fields)
        from wama.common.tests.tests_queue_delete_contract import _instance
        login = ItemSettingsRouteContractTest._login_for
        surfaces = _surfaces()
        self.assertGreaterEqual(len(surfaces), 8)
        for app, model, schema in surfaces:
            fields = _writable_fields(model, schema)
            with self.subTest(app=app):
                user = login(self, app)
                item = _instance(model, user)
                model.objects.filter(pk=item.pk).update(status='RUNNING', task_id='running-task')
                item.refresh_from_db()
                name, values = fields[0]
                target = next(v for v in values if v != getattr(item, name))
                r = self.client.post(reverse(f'{app}:update_settings', args=[item.pk]),
                                     {name: _posted(target)})
                self.assertEqual(200, r.status_code, r.content[:300])
                item.refresh_from_db()
                self.assertEqual(target, getattr(item, name), 'setting refused while running')
                self.assertEqual(('RUNNING', 'running-task'), (item.status, item.task_id),
                                 'saving the settings touched the running launch')

    def test_only_the_changed_columns_are_saved(self):
        from wama.common.utils.batch_views import columns_changed, columns_snapshot
        from wama.synthesizer.models import VoiceSynthesis
        user = get_user_model().objects.create_user('relaunch_columns', password='x')
        item = VoiceSynthesis.objects.create(user=user, text_content='a', status='RUNNING')
        view_copy = VoiceSynthesis.objects.get(pk=item.pk)
        before = columns_snapshot(view_copy)
        # the task ends while the settings view holds its copy
        VoiceSynthesis.objects.filter(pk=item.pk).update(status='SUCCESS', progress=100)
        view_copy.text_content = 'b'
        changed = columns_changed(view_copy, before)
        self.assertEqual(['text_content'], changed)
        view_copy.save(update_fields=changed)
        item.refresh_from_db()
        self.assertEqual(('SUCCESS', 100, 'b'), (item.status, item.progress, item.text_content))

    def test_a_json_changed_in_place_is_seen(self):
        from wama.common.utils.batch_views import columns_changed, columns_snapshot
        from wama.synthesizer.models import VoiceSynthesis
        json_fields = [f.name for f in VoiceSynthesis._meta.concrete_fields
                       if f.get_internal_type() == 'JSONField']
        if not json_fields:
            self.skipTest('no JSON column on the witness model')
        user = get_user_model().objects.create_user('relaunch_json', password='x')
        item = VoiceSynthesis.objects.create(user=user, text_content='a')
        before = columns_snapshot(item)
        value = getattr(item, json_fields[0])
        if isinstance(value, dict):
            value['wama_contract'] = 1
        elif isinstance(value, list):
            value.append('wama_contract')
        else:
            setattr(item, json_fields[0], {'wama_contract': 1})
        self.assertIn(json_fields[0], columns_changed(item, before))

    def test_counter_proof_a_full_save_rewrites_the_end_of_the_task(self):
        """What the narrowed saves prevent: the view's copy put RUNNING back over SUCCESS."""
        from wama.synthesizer.models import VoiceSynthesis
        user = get_user_model().objects.create_user('relaunch_full', password='x')
        item = VoiceSynthesis.objects.create(user=user, text_content='a', status='RUNNING')
        view_copy = VoiceSynthesis.objects.get(pk=item.pk)
        VoiceSynthesis.objects.filter(pk=item.pk).update(status='SUCCESS')
        view_copy.text_content = 'b'
        view_copy.save()
        item.refresh_from_db()
        self.assertEqual('RUNNING', item.status)


#: A fake browser, just enough for `queue-actions.js`: listeners in registration order (capture
#: first at dispatch), elements that answer `closest` from the selectors they are declared to
#: match, a `fetch` that grants, and the two common globals the block reads.
FAKE_BROWSER = r"""
var window = this;
var listeners = [];
var document = {
  cookie: '', documentElement: {},
  addEventListener: function (t, fn, cap) { listeners.push({ t: t, fn: fn, cap: !!cap }); },
  querySelector: function () { return null; },
  querySelectorAll: function () { return []; },
};
var fetched = [], historyAnswer = { now: [], stale: [] }, posted = [], settleTaken = true;
var grants = [], kept = true, ticked = false, grantLost = false, historyLost = false;
var keptHistory = null, keepLost = false, answers = null;
function fetch(url, opts) {
  fetched.push(url);
  var again = url.indexOf('&keep=1') !== -1;
  if (again && keepLost) return Promise.reject(new Error('network'));
  if (url.indexOf('/history/') !== -1 ? historyLost : grantLost) return Promise.reject(new Error('network'));
  if (opts && opts.body && opts.body.parts) grants.push(opts.body.parts);
  var said = url.indexOf('/history/') !== -1 ? ((again && keptHistory) || historyAnswer)
                                             : { granted: true, kept: kept };
  return Promise.resolve({ status: 200, ok: true,
                           json: function () { return Promise.resolve(said); } });
}
function FormData() { this.parts = {}; }
FormData.prototype.append = function (k, v) { this.parts[k] = v; };
var asked = [], answer = true;
var WamaShare = { coordonnees: function (card) { return { surface: 'synthesizer', pk: card.dataset.id }; } };
var WamaApp = { ask: function (o) { asked.push(o.text);
                                    var ok = (answers && answers.length) ? answers.shift() : answer;
                                    return Promise.resolve({ ok: ok, option: ticked && !!o.option }); },
                postSettings: function (url, body) { posted.push([url, JSON.parse(body)]); return Promise.resolve(settleTaken); } };
function node(selectors, dataset, parent, classes) {
  var n = { sels: selectors, dataset: dataset || {}, parent: parent || null, isConnected: true,
            classList: { contains: function (c) { return (classes || []).indexOf(c) !== -1; } } };
  n.closest = function (sel) {
    var wanted = sel.split(',').map(function (s) { return s.trim(); });
    for (var cur = n; cur; cur = cur.parent) {
      for (var i = 0; i < wanted.length; i++) if (cur.sels.indexOf(wanted[i]) !== -1) return cur;
    }
    return null;
  };
  n.click = function () { dispatch(n); };
  return n;
}
function dispatch(target) {
  var stopped = false;
  var e = { target: target, preventDefault: function () {},
            stopPropagation: function () {}, stopImmediatePropagation: function () { stopped = true; } };
  var ordered = listeners.filter(function (l) { return l.t === 'click' && l.cap; })
      .concat(listeners.filter(function (l) { return l.t === 'click' && !l.cap; }));
  for (var i = 0; i < ordered.length && !stopped; i++) ordered[i].fn(e);
}
var launched = [];
"""

SCENE = r"""
var card = node(['.wama-card'], { id: '7', status: STATUS });
var play = node(['.wama-cycle-btn[data-cycle-action="start"]'], { process: 'level' }, card);
document.addEventListener('click', function (e) { if (e.target === play) launched.push('start'); });
play.click();
"""


class TheConfirmationIsCommonTest(SimpleTestCase):
    """V8, on the SERVED file: a relaunch of a RUNNING card asks, records the grant, then lets the
    very same gesture through; a card that does not run is never stopped."""

    def _ctx(self, status, answer=True, history=None, settle_taken=True):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'queue-actions.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + source)
        ctx.eval(f'answer = {"true" if answer else "false"};')
        if history is not None:
            ctx.eval(f'historyAnswer = {json.dumps(history)};')
        ctx.eval(f'settleTaken = {"true" if settle_taken else "false"};')
        ctx.eval(SCENE.replace('STATUS', repr(status)))
        return ctx

    def _state(self, ctx):
        return (ctx.eval('JSON.stringify(launched)'), ctx.eval('asked.length'),
                ctx.eval('JSON.stringify(fetched)'))

    def test_a_running_card_is_relaunched_after_confirmation(self):
        launched, asked, fetched = self._state(self._ctx('RUNNING'))
        self.assertEqual(1, asked)
        # The ▶ of a STEP reads what it would replay first (2026-12-24) ; nothing to ask here.
        self.assertEqual(['/common/api/card/synthesizer/7/history/?relaunch=1&process=level',
                          '/common/api/replace-grant/'], json.loads(fetched))
        self.assertEqual('["start"]', launched, 'the gesture was not replayed after the grant')

    def test_a_refusal_launches_nothing(self):
        launched, asked, fetched = self._state(self._ctx('RUNNING', answer=False))
        self.assertEqual((1, '[]', '[]'), (asked, launched, fetched))

    def test_a_card_that_does_not_run_is_not_asked(self):
        launched, asked, fetched = self._state(self._ctx('SUCCESS'))
        # Its history is read (2026-12-12, step 6) ; nothing it regenerates : no question.
        self.assertEqual((0, '["start"]', '["/common/api/card/synthesizer/7/history/?relaunch=1&process=level"]'),
                         (asked, launched, fetched))

    def _regenerating(self, answer):
        ctx = self._ctx('SUCCESS', answer=answer, history={
            'now': [{'target': 'edit:text', 'label': 'Texte', 'count': 2}], 'stale': []})
        return self._state(ctx) + (ctx.eval('JSON.stringify(posted)'),)

    def test_a_relaunch_that_regenerates_edited_gestures_asks_then_settles_them(self):
        """Step 6 of `WAMA_COLLABORATION §7.0bis` : WAMA says what the relaunch rewrites, and a yes
        settles those gestures before the very same gesture goes through."""
        launched, asked, _fetched, posted = self._regenerating(True)
        self.assertEqual((1, '["start"]'), (asked, launched))
        self.assertEqual([['/common/api/card/synthesizer/7/history/',
                           {'action': 'settle', 'targets': ['edit:text']}]], json.loads(posted))

    def test_a_relaunch_refused_settles_and_launches_nothing(self):
        launched, asked, _fetched, posted = self._regenerating(False)
        self.assertEqual((1, '[]', '[]'), (asked, launched, posted))

    def test_a_settle_the_server_turns_down_launches_nothing(self):
        ctx = self._ctx('SUCCESS', history={
            'now': [{'target': 'edit:text', 'label': 'Texte', 'count': 2}], 'stale': []}, settle_taken=False)
        launched, asked, _fetched = self._state(ctx)
        self.assertEqual((1, '[]'), (asked, launched), 'the question had promised frozen gestures')

    def test_what_a_relaunch_only_makes_stale_asks_nothing(self):
        """Their own relaunch will ask : nothing is frozen behind the user's back."""
        ctx = self._ctx('SUCCESS', history={
            'now': [], 'stale': [{'target': 'edit:text', 'label': 'Texte', 'count': 2}]})
        launched, asked, _fetched = self._state(ctx)
        self.assertEqual((0, '["start"]', '[]'), (asked, launched, ctx.eval('JSON.stringify(posted)')))

    #: What the history route says when the ▶ of the step would replay a costly stale upstream.
    UPSTREAMS = {'now': [], 'stale': [], 'upstreams': {
        'text': '« Niveler » dépend de « Séparer » (environ 7 min 36 s)…',
        'keep_label': "Ne pas la rejouer : reprendre ce qu'elle a déjà rendu"}}

    def _asked_about_upstreams(self, answer=True, ticked=False, kept=True, history=None, lost='',
                               answers=None, kept_history=None, status='SUCCESS'):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'queue-actions.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + source)
        ctx.eval(f'answer = {json.dumps(answer)}; ticked = {json.dumps(ticked)}; '
                 f'kept = {json.dumps(kept)}; historyAnswer = {json.dumps(history or self.UPSTREAMS)};'
                 f'grantLost = {json.dumps(lost == "grant")}; historyLost = {json.dumps(lost == "history")};'
                 f'keepLost = {json.dumps(lost == "keep")}; answers = {json.dumps(answers)};'
                 f'keptHistory = {json.dumps(kept_history)};')
        ctx.eval(SCENE.replace('STATUS', repr(status)))
        self.fetched = json.loads(ctx.eval('JSON.stringify(fetched)'))
        return (json.loads(ctx.eval('JSON.stringify(asked)')),
                json.loads(ctx.eval('JSON.stringify(launched)')),
                json.loads(ctx.eval('JSON.stringify(grants)')))

    def test_the_step_that_would_replay_a_costly_upstream_asks_before_it_goes(self):
        """Decision of 2026-11-19 (b), 2026-12-24 : the SAME reading made before a relaunch says the
        question ; « Lancer » lets the gesture through as before, the ticked box records the
        one-use grant first — for this card and this step."""
        asked, launched, grants = self._asked_about_upstreams()
        self.assertEqual(([self.UPSTREAMS['upstreams']['text']], ['start'], []),
                         (asked, launched, grants))
        asked, launched, grants = self._asked_about_upstreams(ticked=True)
        self.assertEqual((1, ['start'], [{'surface': 'synthesizer', 'pk': '7',
                                          'keep_upstreams': 'level'}]),
                         (len(asked), launched, grants))

    def test_counter_proof_a_no_or_a_grant_turned_down_launches_nothing(self):
        asked, launched, grants = self._asked_about_upstreams(answer=False, ticked=True)
        self.assertEqual((1, [], []), (len(asked), launched, grants))
        asked, launched, grants = self._asked_about_upstreams(ticked=True, kept=False)
        self.assertEqual((1, []), (len(asked), launched),
                         'the question had promised that nothing would be replayed')

    def test_an_answer_the_network_loses_launches_nothing_an_unread_history_lets_through(self):
        """Fresh-eyes review of 2026-12-24 : the grant POST that never arrives fell into the
        « reading failed » branch and LAUNCHED, upstreams replayed against the answer just given.
        A history that cannot be read still lets the gesture through, as before."""
        asked, launched, _grants = self._asked_about_upstreams(ticked=True, lost='grant')
        self.assertEqual((1, []), (len(asked), launched))
        asked, launched, _grants = self._asked_about_upstreams(lost='history')
        self.assertEqual((0, ['start']), (len(asked), launched))

    def test_what_the_relaunch_rewrites_is_read_again_without_the_kept_upstreams(self):
        """The upstreams kept are not rewritten : their edited gestures are not said frozen — the
        SECOND reading is the one the question about edited gestures follows ; lost, the first
        stays (it says more, never less)."""
        edited = dict(self.UPSTREAMS, now=[{'target': 'edit:text', 'label': 'Texte', 'count': 2}])
        asked, launched, _grants = self._asked_about_upstreams(
            ticked=True, history=edited, kept_history={'now': [], 'stale': []})
        self.assertEqual(1, len([url for url in self.fetched if url.endswith('&keep=1')]),
                         self.fetched)
        self.assertEqual((1, ['start']), (len(asked), launched), 'nothing of the kept upstream is frozen')
        asked, launched, _grants = self._asked_about_upstreams(
            ticked=True, history=edited, kept_history={'now': [], 'stale': []}, lost='keep')
        self.assertEqual((2, ['start']), (len(asked), launched), 'a second reading lost keeps the first')
        self._asked_about_upstreams()
        self.assertEqual([], [url for url in self.fetched if 'keep=1' in url])

    def test_a_gesture_given_up_at_the_next_question_leaves_no_grant_behind(self):
        """Second fresh-eyes review of 2026-12-24 : the grant was recorded BEFORE the question about
        edited gestures — refused there, it stayed 120 s and answered for the next ▶ of the step,
        against the answer given that time. It is recorded last, just before the click."""
        edited = dict(self.UPSTREAMS, now=[{'target': 'edit:text', 'label': 'Texte', 'count': 2}])
        asked, launched, grants = self._asked_about_upstreams(
            ticked=True, history=edited, answers=[True, False])
        self.assertEqual((2, [], []), (len(asked), launched, grants))
        asked, launched, grants = self._asked_about_upstreams(ticked=True, history=edited)
        self.assertEqual((2, ['start'], [{'surface': 'synthesizer', 'pk': '7', 'keep_upstreams': 'level'}]),
                         (len(asked), launched, grants))
        self.assertEqual('/common/api/replace-grant/', self.fetched[-1], 'the grant is the last request')

    def test_the_step_of_a_running_card_asks_about_its_upstreams_too(self):
        """Second fresh-eyes review : the ▶ of a step on a card IN FLIGHT only asked to stop it, then
        replayed a costly upstream without a word. Same question, after the one about stopping."""
        asked, launched, grants = self._asked_about_upstreams(status='RUNNING', ticked=True)
        self.assertEqual((2, ['start']), (len(asked), launched))
        self.assertEqual(self.UPSTREAMS['upstreams']['text'], asked[1])
        self.assertEqual([{'surface': 'synthesizer', 'pk': '7', 'keep_upstreams': 'level'},
                          {'surface': 'synthesizer', 'pk': '7'}], grants)
        asked, launched, grants = self._asked_about_upstreams(status='RUNNING', answers=[True, False])
        self.assertEqual((2, [], []), (len(asked), launched, grants), 'no to the upstreams : nothing is stopped')

    def test_the_upstream_question_comes_before_the_one_about_edited_gestures(self):
        history = dict(self.UPSTREAMS, now=[{'target': 'edit:text', 'label': 'Texte', 'count': 2}])
        asked, launched, _grants = self._asked_about_upstreams(history=history)
        self.assertEqual((2, ['start']), (len(asked), launched))
        self.assertEqual(self.UPSTREAMS['upstreams']['text'], asked[0])

    #: The ▶ of a step on a LOT : its POST, answered by the question (428) until an answer comes.
    BATCH_SCENE = r"""
var batchPosts = [], alerts = [], reloaded = 0, stubborn = STUBBORN, nothingToAsk = QUIET;
function alert(m) { alerts.push(m); }
var location = { reload: function () { reloaded++; } };
var cardFetch = fetch;
fetch = function (url, opts) {
  if (url.indexOf('/process/') === -1) return cardFetch(url, opts);
  var parts = (opts.body && opts.body.parts) || null;
  batchPosts.push(parts);
  var goes = nothingToAsk || (parts && parts.upstreams && !stubborn);
  var said = goes ? { success: true, started: [1, 2] }
                  : { error: 'refused', question: { process: 'level', text: 'LOT ?', keep_label: 'Garder' } };
  return Promise.resolve({ status: goes ? 200 : 428, ok: !!goes,
                           json: function () { return Promise.resolve(said); } });
};
var run = node(['.batch-proc-run[data-batch-process-url]'], { batchId: '3' });
run.getAttribute = function () { return '/common/api/batch/synthesizer/3/process/level/'; };
run.querySelector = function () { return null; };
run.click();
"""

    def _batch_step(self, answer=True, ticked=False, stubborn=False, quiet=False):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'queue-actions.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + source)
        ctx.eval(f'answer = {json.dumps(answer)}; ticked = {json.dumps(ticked)};')
        ctx.eval(self.BATCH_SCENE.replace('STUBBORN', json.dumps(stubborn))
                 .replace('QUIET', json.dumps(quiet)))
        return tuple(json.loads(ctx.eval(f'JSON.stringify({name})'))
                     for name in ('asked', 'batchPosts', 'reloaded', 'alerts'))

    def test_the_step_of_a_batch_puts_the_question_the_server_holds_then_goes_with_the_answer(self):
        """2026-12-24 (Fabien : « ce n'est pas normal ») — the ▶ of a step on a LOT replayed costly
        stale upstreams without a word. The server launches nothing and gives the question back ;
        the page puts it in THE dialog of a card's step and posts the same gesture again with the
        answer, for the whole lot."""
        self.assertEqual((['LOT ?'], [None, {'upstreams': 'replay'}], 1, []), self._batch_step())
        self.assertEqual((['LOT ?'], [None, {'upstreams': 'keep'}], 1, []),
                         self._batch_step(ticked=True))

    def test_counter_proof_a_no_posts_nothing_more_and_a_quiet_batch_is_not_asked(self):
        self.assertEqual((['LOT ?'], [None], 0, []), self._batch_step(answer=False))
        self.assertEqual(([], [None], 1, []), self._batch_step(quiet=True))
        asked, posts, reloaded, alerts = self._batch_step(stubborn=True)
        self.assertEqual((['LOT ?'], [None, {'upstreams': 'replay'}], 0, ['refused']),
                         (asked, posts, reloaded, alerts),
                         'a server that asks again despite the answer is a refusal, said once')

    def test_the_route_of_the_history_is_the_one_the_block_reads(self):
        self.assertEqual('/common/api/card/synthesizer/7/history/',
                         reverse('common:api_card_history', args=['synthesizer', 7]))
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'queue-actions.js').read_text(encoding='utf-8')
        self.assertIn("const HISTORY_API = '/common/api/card/{app}/{pk}/history/';", source)

    def test_the_route_of_the_grant_is_the_one_the_block_posts_to(self):
        self.assertEqual('/common/api/replace-grant/', reverse('common:api_replace_grant'))
