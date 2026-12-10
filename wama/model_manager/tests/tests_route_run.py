"""The route of a model LED by WAMA, step after step (2026-12-04, decision of Fabien : « une route
d'installation complète par trigger qui enchaîne les étapes »).

What must hold, whatever the model : a machine step starts by itself, a human decision is waited for
and never taken, a step that changed nothing is not played again, one step runs at a time, and the
person who asked is told how it ended. The plan is the one reading (`tool_api.plan_model_integration`,
`tests_model_loaded_by`) : here it is given, and the round is the real one.
"""
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from wama.accounts.permissions import set_account_tier
from wama.common.services import dev_routes
from wama.model_manager.models import AIModel, InstallEvent, ModelRouteRun
from wama.model_manager.services import route_run

KEY = 'routeprobe:m'


def _role(name, retry=False):
    return {'do': 'role', 'role': name, 'args': {'catalog': KEY}, 'retry': retry}


def _plan(action, usable=False, **more):
    return {'action': action, 'usable': usable, 'next_step': 'step', 'human_gesture': 'gesture',
            'state': {}, **more}


INSTALL = {'do': 'install_library', 'library': 'probelib'}
WAITING_MANIFEST = {'do': 'decide', 'what': 'manifest'}
WAITING_BACKEND = {'do': 'decide', 'what': 'backend'}


class NextMoveTest(SimpleTestCase):
    """The decision alone : what is done of the plan just read."""

    def _move(self, plan, *played, admin=True):
        run = SimpleNamespace(history=[{'signature': route_run.signature(a), 'outcome': 'terminé'}
                                       for a in played],
                              requested_by=object())
        with mock.patch('wama.accounts.permissions.is_admin_tier', return_value=admin):
            return route_run.next_move(run, plan)[0]

    def test_a_machine_step_starts_and_a_human_one_waits(self):
        for action, expected in ((_role('model'), route_run.LAUNCH), (INSTALL, route_run.LAUNCH),
                                 (WAITING_MANIFEST, route_run.WAIT),
                                 (WAITING_BACKEND, route_run.WAIT),
                                 ({'do': 'code'}, route_run.STOP),
                                 ({'do': 'weights'}, route_run.STOP), (None, route_run.DONE)):
            with self.subTest(action=action):
                self.assertEqual(expected, self._move(_plan(action, usable=action is None)))

    def test_a_step_that_changed_nothing_is_not_played_again(self):
        self.assertEqual(route_run.STOP, self._move(_plan(_role('model')), _role('model')))
        self.assertEqual(route_run.STOP, self._move(_plan(INSTALL), INSTALL))
        # Counter-proof : another step of the same nature is not the same step — another role, or
        # the same role on something else (the library of another engine).
        self.assertEqual(route_run.LAUNCH, self._move(_plan(_role('backend')), _role('model')))
        one, other = ({'do': 'role', 'role': 'librarian', 'args': {'dist': d}} for d in 'ab')
        self.assertEqual(route_run.LAUNCH, self._move(_plan(other), one))

    def test_a_step_the_route_itself_asks_to_replay_runs_once_more(self):
        again = _plan(_role('backend', retry=True))
        self.assertEqual(route_run.LAUNCH, self._move(again, again['action']))
        self.assertEqual(route_run.STOP, self._move(again, again['action'], again['action']))

    def test_a_library_is_installed_for_an_administrator_only(self):
        self.assertEqual(route_run.WAIT, self._move(_plan(INSTALL), admin=False))

    def test_a_model_that_serves_after_its_steps_ends_the_route(self):
        due = _plan(_role('backend'), usable=True)
        self.assertEqual(route_run.DONE, self._move(due, due['action']))
        due['state'] = {'awaiting_decision': {'backend': {'backend_x.json': []}}}
        self.assertEqual(route_run.WAIT, self._move(due, due['action']))

    def test_the_end_says_whether_an_app_offers_the_model(self):
        """« Terminée : il sert » was said of a model no app draws."""
        run = SimpleNamespace(history=[], requested_by=object())
        for app, said in (({'done': True, 'detail': 'composer'}, '(app : composer)'),
                          ({'done': None, 'detail': "aucun select d'app ne le tire"}, 'aucun select')):
            plan = _plan(None, usable=True, route=[{'key': 'app', **app}])
            with self.subTest(app=app):
                self.assertIn(said, route_run.next_move(run, plan)[1])


class LedRouteTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user('route_admin', password='x')
        set_account_tier(cls.admin, 'admin')
        cls.plain = User.objects.create_user('route_plain', password='x')
        AIModel.objects.create(model_key=KEY, name='m', model_type='speech', source='routeprobe',
                               is_downloaded=True)

    def setUp(self):
        self.jobs, self.launched, self.told, self.gesture = {}, [], [], 'install'
        self.logs = {}

        def launch(user, role, args):
            job_id = f'job{len(self.launched)}'
            self.launched.append((user, role, args))
            self.jobs[job_id] = 'running'
            return {'job_id': job_id}

        def library(key, action, user=None, via=''):
            self.launched.append((user, action, key))
            self.jobs[key] = 'RUNNING'
            return {'ok': True}

        self.plan = _plan(_role('model'))
        for target, replacement in (
                ('wama.common.services.dev_tools.dev_run_role', launch),
                ('wama.common.services.dev_tools.job_state',
                 lambda job_id, with_log=True: {'status': self.jobs[job_id],
                                                'log_tail': self.logs.get(job_id, '')}),
                ('wama.model_manager.services.model_installer.request_library_action', library),
                ('wama.model_manager.services.model_installer.library_action_state',
                 lambda key: {'state': self.jobs[key], 'error': '', 'action': self.gesture}),
                ('wama.tool_api.plan_model_integration', lambda user, key: self.plan),
                ('wama.common.services.dev_routes._role_running', lambda: False),
                ('wama.common.utils.notifications.notify_in_app',
                 lambda users, kind, title, **kw: self.told.append((users, kind, kw['body'])))):
            patcher = mock.patch(target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _round(self, plan=None, after_s=60):
        """One round of the watcher, `after_s` after the previous one."""
        if plan is not None:
            self.plan = plan
        ModelRouteRun.objects.exclude(checked_at=None).update(
            checked_at=timezone.now() - timedelta(seconds=after_s))
        dev_routes.advance_model_routes()
        return ModelRouteRun.objects.filter(model_key=KEY).first()

    def test_each_validation_starts_the_next_step_to_the_end(self):
        self.assertTrue(route_run.follow(KEY, self.admin)['ok'])
        run = self._round()
        self.assertEqual([(self.admin, 'model', {'catalog': KEY})], self.launched)
        self._round()
        self.assertEqual(1, len(self.launched), 'a running step is waited for')
        self.jobs['job0'] = 'done'
        run = self._round(_plan(WAITING_MANIFEST))
        self.assertIn('le manifeste proposé', run.step)
        self._round()
        self.assertEqual(1, len(self.launched), 'nothing starts in place of the administrator')
        # « Valider » done elsewhere : the plan has moved, and the round finds it out alone.
        self._round(_plan(INSTALL))
        self.assertEqual((self.admin, 'install', 'probelib'), self.launched[-1])
        self.jobs['probelib'] = 'SUCCESS'
        self._round(_plan(_role('backend')))
        self.assertEqual('backend', self.launched[-1][1])
        self.jobs['job2'] = 'done'
        self._round(_plan(WAITING_BACKEND))
        run = self._round(_plan(None, usable=True))
        self.assertEqual(ModelRouteRun.STATUS_DONE, run.status)
        self.assertEqual(3, len(self.launched))
        (users, kind, body), = self.told
        self.assertEqual(([self.admin], 'job_done'), (users, kind))
        self.assertIn('workers', body, 'what to relaunch is said')

    def test_the_round_after_a_step_ends_does_not_wait_for_the_slow_rhythm(self):
        route_run.follow(KEY, self.admin)
        self._round()
        self.jobs['job0'] = 'done'
        self._round(_plan(INSTALL), after_s=1)
        self.assertEqual(2, len(self.launched))
        self.jobs['probelib'] = 'SUCCESS'
        self._round(_plan(WAITING_BACKEND))
        # A route that waits for a human is read at the slow rhythm : the plan is not free.
        self.assertIn('backend', self._round(_plan(None, usable=True), after_s=1).step)
        self.assertEqual(ModelRouteRun.STATUS_DONE, self._round().status)

    def test_a_failed_step_stops_the_route_and_says_why(self):
        route_run.follow(KEY, self.admin)
        self._round()
        self.jobs['job0'] = 'failed'
        # The CAUSE is the last useful line of the role's log (2026-12-09): « en échec » alone sent
        # the reader to the log, where it stood on one line.
        self.logs['job0'] = ('  warn(\n[backend] REFUS : anatomie non déclarée\n'
                             '\x1b[1;31mUserWarning: noise\x1b[0m\n')
        run = self._round()
        self.assertEqual(ModelRouteRun.STATUS_STOPPED, run.status)
        self.assertIn('en échec, tâche job0 — [backend] REFUS : anatomie non déclarée', run.step)
        self.assertEqual('job_failed', self.told[0][1])
        self.assertIn('REFUS : anatomie non déclarée', self.told[0][2])
        self.assertEqual(1, len(self.launched))
        # Asking again IS the human gesture : the step may be played once more.
        route_run.follow(KEY, self.admin)
        self._round()
        self.assertEqual(2, len(self.launched))

    def test_a_step_is_decided_on_what_the_engines_are_now(self):
        """The process keeps one minute what it knows of the engines : right after « Valider », the
        plan it read still asked for the backend — the role was played again for nothing."""
        from wama.common.backends import manager
        stale = [True]
        with mock.patch.object(manager, 'invalidate_engine_cache', lambda: stale.clear()),                 mock.patch('wama.tool_api.plan_model_integration',
                           lambda user, key: _plan(_role('backend')) if stale
                           else _plan(None, usable=True)):
            route_run.follow(KEY, self.admin)
            run = self._round()
        self.assertEqual([], self.launched)
        self.assertEqual(ModelRouteRun.STATUS_DONE, run.status)

    def test_a_stop_asked_while_the_plan_is_read_is_kept(self):
        """The round reads the plan for seconds ; its own writing used to erase the stop."""
        def stopped_meanwhile(user, key):
            route_run.stop(KEY, self.admin)
            return _plan(_role('model'))
        for plan in (stopped_meanwhile,
                     lambda user, key: stopped_meanwhile(user, key) and _plan(None, usable=True)):
            route_run.follow(KEY, self.admin)
            with mock.patch('wama.tool_api.plan_model_integration', plan):
                run = self._round()
            self.assertEqual(ModelRouteRun.STATUS_STOPPED, run.status)
            self.assertIn('arrêtée par', run.step)
        self.assertEqual(([], []), (self.launched, self.told))

    def test_a_route_taken_up_again_does_not_count_the_role_of_before(self):
        route_run.follow(KEY, self.admin)
        self._round()
        route_run.stop(KEY, self.admin)
        route_run.follow(KEY, self.admin)
        self._round()
        self.assertEqual(1, len(self.launched), 'the role launched before the stop is waited for')
        self.jobs['job0'] = 'failed'
        self._round()
        self.assertEqual(2, len(self.launched), 'asking again allows the step to be played')

    def test_a_second_request_joins_the_route_already_led(self):
        route_run.follow(KEY, self.admin)
        self._round()
        self.jobs['job0'] = 'done'
        self._round(_plan(WAITING_MANIFEST))
        other = get_user_model().objects.create_user('route_other', password='x')
        set_account_tier(other, 'developpeur')
        joined = route_run.follow(KEY, other)
        self.assertTrue(joined['already_followed'])
        run = ModelRouteRun.objects.get(model_key=KEY)
        self.assertEqual((self.admin, 1), (run.requested_by, len(run.history)))

    def test_another_gesture_on_the_library_is_not_its_installation(self):
        """The request JOINS whatever runs on that library : a simulation that ends installed nothing,
        and the route read it as « installation : done », then stopped."""
        route_run.follow(KEY, self.admin)
        self.gesture = 'plan'
        self._round(_plan(INSTALL))
        self.jobs['probelib'] = 'SUCCESS'
        self._round()
        self.assertEqual(2, len(self.launched), 'the installation is asked again')
        self.gesture, self.jobs['probelib'] = 'install', 'SUCCESS'
        self.assertEqual(1, len(self._round(_plan(WAITING_BACKEND)).history))

    def test_the_administrators_are_told_once_that_a_library_waits_for_them(self):
        dev = get_user_model().objects.create_user('route_dev', password='x')
        set_account_tier(dev, 'developpeur')
        route_run.follow(KEY, dev)
        self._round(_plan(INSTALL))
        self._round()
        (users, kind, body), = self.told
        self.assertEqual(([self.admin], 'promotion_requested'), (list(users), kind))
        self.assertIn(KEY, body)
        self.assertEqual([], self.launched)

    def test_the_route_is_an_element_the_assistant_follows_to_its_end(self):
        """Its end was notified under the family of the INSTALLATIONS : never told in the thread."""
        from wama.common.services import job_families
        from wama.common.services.job_follow_ups import family_model
        from wama.tool_api import follow_model_route, items_of_step
        said = follow_model_route(self.admin, KEY)
        run = ModelRouteRun.objects.get(model_key=KEY)
        self.assertEqual([(route_run.FAMILY, run.pk)],
                         items_of_step('follow_model_route', {'model_key': KEY}, said))
        self.assertIs(ModelRouteRun, family_model(route_run.FAMILY))
        family = job_families.get(route_run.FAMILY)
        self.assertFalse(family.read(self.admin, run.pk)['terminal'])
        self._round(_plan(None, usable=True))
        line = family.read(self.admin, run.pk)
        self.assertEqual((True, True, KEY), (line['terminal'], line['ok'], line['model_key']))
        mock.patch.stopall()                    # the real reading, by the number of the route
        from wama.tool_api import plan_model_integration
        self.assertEqual(KEY, plan_model_integration(self.admin, route_id=run.pk)['model'])

    def test_one_step_at_a_time_over_all_the_routes(self):
        AIModel.objects.create(model_key='routeprobe:n', name='n', model_type='speech',
                               source='routeprobe', is_downloaded=True)
        route_run.follow(KEY, self.admin)
        route_run.follow('routeprobe:n', self.admin)
        self._round()
        self.assertEqual(1, len(self.launched))
        self.assertIn('attend la fin', ModelRouteRun.objects.get(model_key='routeprobe:n').step)
        with mock.patch.object(dev_routes, '_role_running', lambda: True):
            self.jobs['job0'] = 'done'
            self._round(_plan(_role('backend')))
        self.assertEqual(1, len(self.launched), 'a role launched by someone else holds the route')

    def test_a_crash_of_the_round_stops_that_route_alone(self):
        route_run.follow(KEY, self.admin)
        with mock.patch('wama.tool_api.plan_model_integration', side_effect=RuntimeError('boom')), \
                self.assertLogs('wama.common.services.dev_routes', 'ERROR'):
            run = self._round()
        self.assertEqual(ModelRouteRun.STATUS_STOPPED, run.status)
        self.assertIn('boom', run.step)

    def test_a_candidate_being_installed_becomes_its_catalogue_line(self):
        AIModel.objects.create(model_key='proposed:hf:org/m', name='m', model_type='speech',
                               source='routeprobe', is_proposed=True)
        self.assertFalse(route_run.follow('proposed:hf:org/m', self.admin)['ok'],
                         'weights neither there nor coming')
        event = InstallEvent.objects.create(kind=InstallEvent.KIND_MODEL, key='proposed:hf:org/m',
                                            started_at=timezone.now())
        self.assertTrue(route_run.follow('proposed:hf:org/m', self.admin)['ok'])
        dev_routes.advance_model_routes()
        self.assertEqual([], self.launched)
        AIModel.objects.filter(model_key='proposed:hf:org/m').delete()
        event.status, event.finished_at = InstallEvent.STATUS_SUCCESS, timezone.now()
        event.detail = {'integration': [{'model': KEY, 'usable': False}]}
        event.save()
        run = self._round()
        self.assertEqual(KEY, run.model_key)
        self.assertEqual('model', self.launched[0][1])

    def test_the_weights_that_did_not_come_stop_the_route(self):
        AIModel.objects.filter(model_key=KEY).update(is_downloaded=False)
        event = InstallEvent.objects.create(kind=InstallEvent.KIND_MODEL, key=KEY,
                                            started_at=timezone.now())
        route_run.follow(KEY, self.admin)
        event.status, event.finished_at = InstallEvent.STATUS_FAILURE, timezone.now()
        event.detail = {'error': 'disque plein'}
        event.save()
        run = self._round()
        self.assertEqual(ModelRouteRun.STATUS_STOPPED, run.status)
        self.assertIn('disque plein', run.step)

    def test_the_card_of_the_model_asks_and_stops(self):
        url = reverse('model_manager:api_model_route')

        def post(**data):
            return self.client.post(url, data, content_type='application/json')
        self.client.force_login(self.plain)
        self.assertNotEqual(200, post(model_id=KEY, follow=True).status_code)
        self.assertFalse(ModelRouteRun.objects.exists())
        self.client.force_login(self.admin)
        self.assertEqual('active', post(model_id=KEY, follow=True).json()['followed']['status'])
        self.assertEqual('stopped', post(model_id=KEY, follow=False).json()['followed']['status'])
        self.assertEqual(400, post(model_id='routeprobe:absent', follow=True).status_code)

    def test_the_install_button_can_ask_for_the_whole_route(self):
        self.client.force_login(self.admin)
        url = reverse('model_manager:api_prospect_install')
        asked = {'ok': True, 'model_key': KEY, 'task_id': 't'}
        with mock.patch('wama.model_manager.services.model_installer.request_install',
                        return_value=asked):
            self.client.post(url, {'model_id': KEY}, content_type='application/json')
            self.assertFalse(ModelRouteRun.objects.exists())
            self.client.post(url, {'model_id': KEY, 'follow': True}, content_type='application/json')
            self.assertTrue(ModelRouteRun.objects.filter(model_key=KEY, status='active').exists())
            # The installation is under way : a route that cannot be led is SAID, never an error 500.
            for broken in ({'return_value': {'ok': False, 'error': 'refus'}},
                           {'side_effect': RuntimeError('refus')}):
                with mock.patch.object(route_run, 'follow', **broken):
                    answer = self.client.post(url, {'model_id': KEY, 'follow': True},
                                              content_type='application/json').json()
                self.assertTrue(answer['success'])
                self.assertIn('refus', answer['follow_error'])

    def test_the_dialog_offers_to_lead_a_catalogue_line_as_well(self):
        """Only a candidate offered it ; a line of the catalogue not downloaded was installed without
        a word of what comes next. What is due is MEASURED : nothing, when its engine is there."""
        AIModel.objects.filter(model_key=KEY).update(is_downloaded=False)
        self.client.force_login(self.admin)
        url = reverse('model_manager:api_prospect_install_options')
        for due, expected in ((False, ['backend du moteur validé']), (True, [])):
            self.plan = _plan({'do': 'weights'}, route=[
                {'key': 'weights', 'label': 'poids installés', 'done': False},
                {'key': 'backend', 'label': 'backend du moteur validé', 'done': due}])
            answer = self.client.get(url, {'model_id': KEY}).json()
            self.assertEqual((expected, bool(expected)), (answer['after_install'], answer['can_follow']))

    def test_the_assistant_leads_for_the_account_that_asks(self):
        from wama.tool_api import follow_model_route
        self.assertEqual('forbidden', follow_model_route(self.plain, KEY)['reason'])
        self.assertEqual('active', follow_model_route(self.admin, KEY)['followed']['status'])
        self.assertEqual('stopped', follow_model_route(self.admin, KEY, stop=True)['followed']['status'])
