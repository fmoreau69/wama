"""The libraries page gets the model's fiche AND its gestures (Fabien's decision, 2026-11-07,
`WAMA_VOLETS §2` point 2) — simulate / install / uninstall, by ONE request body
(`model_installer.request_library_action`) that the page and the assistant's tools both call, run
in a task by the command-line drivers (`install_library` / `uninstall_library`), never a third path.
"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.models import Library
from wama.model_manager import tasks
from wama.model_manager.services import model_installer as mi


def _account(username, tier):
    from wama.accounts.models import UserProfile
    user = get_user_model().objects.create_user(username, password='x')
    profile, _ = UserProfile.objects.get_or_create(user=user)
    profile.account_tier = tier
    profile.save()
    return get_user_model().objects.get(pk=user.pk)


def _dispatched():
    """The task's `delay`, replaced : nothing leaves for a worker."""
    return mock.patch.object(tasks.library_action_task, 'delay',
                             side_effect=lambda *a: SimpleNamespace(id='task-%d' % len(a)))


class OneRequestBodyTest(TestCase):

    def setUp(self):
        cache.delete(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')
        self.lib = Library.objects.create(key='probe-lib', name='probe-lib',
                                          pip_spec='probe-lib==1.0.0')
        self.admin = _account('lib_admin', 'admin')
        self.dev = _account('lib_dev', 'developpeur')

    def test_a_developer_may_simulate_but_not_write_the_environment(self):
        with _dispatched() as delay:
            self.assertEqual('forbidden', mi.request_library_action(
                'probe-lib', 'install', user=self.dev)['reason'])
            self.assertEqual('forbidden', mi.request_library_action(
                'probe-lib', 'uninstall', user=self.dev)['reason'])
            self.assertEqual('forbidden', mi.request_library_action(
                'probe-lib', 'reinstall', user=self.dev)['reason'])
            delay.assert_not_called()
            res = mi.request_library_action('probe-lib', 'plan', user=self.dev, via='model_manager')
        self.assertTrue(res['started'])
        delay.assert_called_once_with('probe-lib', 'plan', self.dev.pk, 'model_manager')
        self.lib.refresh_from_db()
        self.assertFalse(self.lib.is_allowed, 'a simulation decides nothing')

    def test_an_administrators_install_request_is_the_human_decision(self):
        # « Réinstaller » (2026-12-09) is the same install, rewritten: the same decision.
        for action in ('install', 'reinstall'):
            Library.objects.filter(pk=self.lib.pk).update(is_allowed=False)
            cache.delete(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')
            with self.subTest(action=action), _dispatched() as delay:
                res = mi.request_library_action('probe-lib', action, user=self.admin)
                self.assertTrue(res['started'])
                delay.assert_called_once_with('probe-lib', action, self.admin.pk, '')
                self.lib.refresh_from_db()
                self.assertTrue(self.lib.is_allowed)
        self.addCleanup(cache.delete, tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')

    def test_the_environment_is_published_with_the_request_never_added_to_the_message(self):
        with _dispatched() as delay:
            res = mi.request_library_action('probe-lib', 'plan', user=self.admin, environment='win')
            unknown = mi.request_library_action('probe-lib', 'plan', user=self.admin,
                                                environment='nowhere')
        self.addCleanup(cache.delete, tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')
        self.assertEqual('win', res['environment'])
        delay.assert_called_once_with('probe-lib', 'plan', self.admin.pk, '')
        self.assertEqual('win', cache.get(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')['environment'])
        self.assertEqual('unknown_environment', unknown['reason'])

    def test_a_second_request_joins_the_running_task(self):
        with _dispatched() as delay, \
                mock.patch('wama.common.utils.task_progress.progression_en_cours',
                           side_effect=[None, {'state': 'RUNNING', 'action': 'plan'}]):
            mi.request_library_action('probe-lib', 'plan', user=self.admin)
            again = mi.request_library_action('probe-lib', 'install', user=self.admin)
        self.assertTrue(again['already_running'])
        self.assertEqual(1, delay.call_count)

    def test_a_library_of_the_corpus_the_registry_lacks_enters_it_on_the_administrators_request(self):
        """The plan of a model says « install the library » of any library WAMA knows — registry or
        corpus — and the request answered « absent from the registry » (demucs, 2026-12-04)."""
        from wama.common.manifests.corpus import corpus_manifests
        _path, manifest = next(corpus_manifests('library'))
        key = manifest['key']
        Library.objects.filter(key=key).delete()
        with _dispatched() as delay:
            for user, action in ((self.dev, 'install'), (self.admin, 'plan')):
                self.assertFalse(mi.request_library_action(key, action, user=user)['ok'])
                self.assertFalse(Library.objects.filter(key=key).exists())
            delay.assert_not_called()
            self.assertTrue(mi.request_library_action(key, 'install', user=self.admin)['started'])
        self.addCleanup(cache.delete, tasks.LIBRARY_CACHE_PREFIX + key)
        self.assertTrue(Library.objects.get(key=key).is_allowed)

    def test_searching_the_constraints_of_an_update_is_for_an_administrator_and_a_moving_one(self):
        """« Chercher les contraintes (librarian) » (2026-12-08): what it measures becomes what « Mettre
        à jour » applies — an administrator's gesture, and only on an update whose release would move
        installed packages (one that enters alone, or none at all, has nothing to search)."""
        from wama.model_manager.services.library_updates import CLEAN, MOVES, UPDATE_KEY
        with _dispatched() as delay:
            self.assertEqual('nothing_to_settle', mi.request_library_action(
                'probe-lib', 'settle', user=self.admin)['reason'])
            Library.objects.filter(pk=self.lib.pk).update(extra_info={UPDATE_KEY: {
                'main': {'from': '1.0.0', 'to': '1.2', 'verdict': CLEAN}}})
            for environment in ('', 'main'):        # found, or named: a clean one has nothing to search
                self.assertEqual('nothing_to_settle', mi.request_library_action(
                    'probe-lib', 'settle', user=self.admin, environment=environment)['reason'])
            Library.objects.filter(pk=self.lib.pk).update(extra_info={UPDATE_KEY: {
                'main': {'from': '1.0.0', 'to': '1.2', 'verdict': MOVES}}})
            self.assertEqual('forbidden', mi.request_library_action(
                'probe-lib', 'settle', user=self.dev)['reason'])
            delay.assert_not_called()
            res = mi.request_library_action('probe-lib', 'settle', user=self.admin, via='model_manager')
        self.addCleanup(cache.delete, tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')
        self.assertEqual((True, 'main'), (res['started'], res['environment']),
                         'the environment of the moving update, found without being named')
        delay.assert_called_once_with('probe-lib', 'settle', self.admin.pk, 'model_manager')

    def test_the_constraints_of_a_library_living_in_several_environments_are_searched_in_its_home(self):
        """`constraints` holds for EVERY environment of the library: measured in a secondary one, they
        would pin its home environment to another venv's versions (review of 2026-12-08)."""
        from wama.model_manager.services.library_updates import MOVES, UPDATE_KEY, settle_target
        moving = {'from': '1.0.0', 'to': '1.2', 'verdict': MOVES}
        Library.objects.filter(pk=self.lib.pk).update(
            environment_specs={'main': 'probe-lib==1.0.0', 'tts': 'probe-lib==1.0.0'},
            extra_info={UPDATE_KEY: {'main': moving, 'tts': moving}})
        self.lib.refresh_from_db()
        with mock.patch('wama.common.utils.service_supervision.reference_environment',
                        return_value='main'):
            self.assertEqual(('main', ''), settle_target(self.lib, 'main'))
            environment, why = settle_target(self.lib, 'tts')
        self.assertIn('« main »', why)

    def test_unknown_gesture_and_unknown_library_are_refused(self):
        with _dispatched() as delay:
            self.assertEqual('unknown_action', mi.request_library_action(
                'probe-lib', 'pip install x', user=self.admin)['reason'])
            self.assertEqual('not_found', mi.request_library_action(
                'not-in-registry', 'plan', user=self.admin)['reason'])
        delay.assert_not_called()


class TheTaskRunsTheCommandLineDriversTest(TestCase):

    def setUp(self):
        cache.delete(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')

    def test_each_gesture_calls_its_driver_and_publishes_the_issue(self):
        # An install (or its plan) receives the task's progress: a venv build says where it is.
        cases = {'plan': ('install_library', {'apply': False, 'progress': mock.ANY}),
                 'install': ('install_library', {'apply': True, 'progress': mock.ANY}),
                 # the command line's `--reinstall`, by the same driver
                 'reinstall': ('install_library', {'apply': True, 'progress': mock.ANY,
                                                   'reinstall': True}),
                 'uninstall': ('uninstall_library', {'apply': True})}
        for action, (driver, kwargs) in cases.items():
            cache.delete(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')
            with self.subTest(action=action), \
                    mock.patch.object(mi, driver, return_value={'ok': True, 'plan': {}}) as called:
                tasks.library_action_task.apply(args=('probe-lib', action, None, 'model_manager'))
                # No environment asked: '' — the one the library declares (multi-venv, 2026-12-06).
                called.assert_called_once_with('probe-lib', via='model_manager', environment='',
                                               **kwargs)
                state = cache.get(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')
                self.assertEqual(('SUCCESS', action), (state['state'], state['action']))

    def test_searching_the_constraints_runs_the_librarians_measure_for_the_requesting_admin(self):
        admin = _account('task_admin', 'admin')
        cache.set(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib', {'state': 'RUNNING', 'environment': 'main'})
        answer = {'ok': True, 'verdict': 'clean', 'note': 'entre seule', 'environment': 'main'}
        with mock.patch('wama.model_manager.services.library_updates.settle',
                        return_value=answer) as measured:
            tasks.library_action_task.apply(args=('probe-lib', 'settle', admin.pk, 'model_manager'))
        measured.assert_called_once_with('probe-lib', 'main', user=admin)
        state = mi.library_action_state('probe-lib')
        self.assertEqual(('SUCCESS', 'settle', 'clean'), (state['state'], state['action'], state['verdict']))

    def test_the_task_reads_the_environment_the_request_published(self):
        """Multi-venv (2026-12-06): a new argument in the Celery message would be refused by a worker
        not yet restarted — the environment travels in the state the request publishes."""
        cache.set(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib', {'state': 'RUNNING', 'environment': 'win'})
        with mock.patch.object(mi, 'install_library', return_value={'ok': True}) as called:
            tasks.library_action_task.apply(args=('probe-lib', 'plan', None, 'model_manager'))
        self.assertEqual('win', called.call_args.kwargs['environment'])
        self.assertEqual('win', cache.get(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib')['environment'])

    def test_the_progress_of_a_build_is_published_while_the_task_runs(self):
        seen = []

        def driver(key, **kwargs):
            kwargs['progress']('photo du venv principal par liens durs : 5000 fichiers reliés…')
            seen.append(cache.get(tasks.LIBRARY_CACHE_PREFIX + key))
            return {'ok': True}
        with mock.patch.object(mi, 'install_library', side_effect=driver):
            tasks.library_action_task.apply(args=('probe-lib', 'install', None, ''))
        self.assertEqual(('RUNNING', 'photo du venv principal par liens durs : 5000 fichiers reliés…'),
                         (seen[0]['state'], seen[0]['status']))

    def test_a_refusal_of_the_driver_is_published_as_a_failure(self):
        refused = {'ok': False, 'error': 'encore requise : manifests/apps/x.json'}
        with mock.patch.object(mi, 'uninstall_library', return_value=refused):
            tasks.library_action_task.apply(args=('probe-lib', 'uninstall', None, ''))
        state = mi.library_action_state('probe-lib')
        self.assertEqual('FAILURE', state['state'])
        self.assertIn('encore requise', state['error'])

    def test_a_running_state_whose_task_is_dead_reads_interrupted(self):
        cache.set(tasks.LIBRARY_CACHE_PREFIX + 'probe-lib',
                  {'state': 'RUNNING', 'task_id': 'dead', 'action': 'install'}, 60)
        with mock.patch('wama.common.utils.task_progress.progression_en_cours', return_value=None):
            state = mi.library_action_state('probe-lib')
        self.assertEqual('FAILURE', state['state'])
        self.assertIn('interrompue', state['error'])


class ThePageAndTheToolsTest(TestCase):

    def setUp(self):
        Library.objects.create(key='probe-lib', name='probe-lib', pip_spec='probe-lib==1.0.0',
                               license='MIT', constraints={'pip': ['numpy==2.3.5']})

    def test_the_served_page_carries_the_fiche_and_the_rights_of_the_account(self):
        self.client.force_login(_account('page_admin', 'admin'))
        page = self.client.get(reverse('model_manager:libraries_catalog'))
        self.assertContains(page, 'data-can-install="1"')
        self.assertContains(page, 'model_manager/js/library-catalog.js')
        self.assertContains(page, 'id="libraryActionButtons"')
        details = json.loads(page.content.decode().split('id="library-details" type="application/json">', 1)[1]
                            .split('</script>', 1)[0])
        detail = next(d for d in details if d['key'] == 'probe-lib')
        self.assertEqual(('1.0.0', 'pip', ['numpy==2.3.5'], 'MIT'),
                         (detail['declared_version'], detail['route'], detail['constraints_pip'],
                          detail['license']))

    def test_one_card_per_library_with_the_version_of_each_environment(self):
        """Multi-venv (2026-12-06): the same distribution in two venvs is ONE card, each environment
        named with its own version, and the « Environnement » facet filters by venv."""
        from wama.common.tests.helpers import fake_environments
        self.client.force_login(_account('env_admin', 'admin'))
        with fake_environments(('main', 'linux', {'probe-lib': '1.0.0'}),
                               ('win', 'windows', {'probe-lib': '0.9'})):
            page = self.client.get(reverse('model_manager:libraries_catalog'))
        self.assertContains(page, 'data-f-environment="main · win"')
        self.assertContains(page, 'installée 1.0.0')
        self.assertContains(page, 'win : 0.9')
        self.assertContains(page, 'data-f-facette="environment"')
        details = json.loads(page.content.decode().split('id="library-details" type="application/json">', 1)[1]
                            .split('</script>', 1)[0])
        detail = next(d for d in details if d['key'] == 'probe-lib')
        self.assertEqual([{'environment': 'main', 'version': '1.0.0', 'declared': 'probe-lib==1.0.0',
                           'origin': ''},
                          {'environment': 'win', 'version': '0.9', 'declared': '', 'origin': ''}],
                         detail['environments'])

    def test_the_fiche_says_an_installation_outside_an_index_and_the_proposed_update(self):
        """2026-12-08: what the route does not install (a git commit, a local version) is MEASURED and
        said on the fiche, and so is the update the weekly check found."""
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.library_updates import MOVES, UPDATE_KEY
        Library.objects.filter(key='probe-lib').update(extra_info={UPDATE_KEY: {'main': {
            'from': '1.0.0', 'to': '1.2', 'verdict': MOVES, 'note': 'elle déplacerait x'}}})
        self.client.force_login(_account('origin_admin', 'admin'))
        with fake_environments(('main', 'linux', {'probe-lib': '1.0.0'})) as root:
            info = root / 'venvs' / 'main' / 'lib' / 'python3.12' / 'site-packages' / 'probe_lib-1.0.0.dist-info'
            (info / 'direct_url.json').write_text(json.dumps({
                'url': 'https://github.com/o/probe-lib', 'vcs_info': {'vcs': 'git', 'commit_id': 'a' * 40}}))
            page = self.client.get(reverse('model_manager:libraries_catalog'))
        details = json.loads(page.content.decode().split('id="library-details" type="application/json">', 1)[1]
                            .split('</script>', 1)[0])
        detail = next(d for d in details if d['key'] == 'probe-lib')
        self.assertEqual('git https://github.com/o/probe-lib@aaaaaaaaaaaa', detail['environments'][0]['origin'])
        self.assertEqual([{'id': 'probe-lib@main', 'environment': 'main', 'from': '1.0.0', 'to': '1.2',
                           'verdict': MOVES, 'note': 'elle déplacerait x', 'state': 'déplacerait des paquets',
                           'can_accept': False, 'settled': ''}], detail['updates'])
        # 2026-12-09 (Fabien: the proposals live on the registry page too): the tile says it, the
        # « Mise à jour » facet filters it, and an administrator decides it by the supervision's body.
        self.assertContains(page, 'data-f-update="déplacerait des paquets"')
        self.assertContains(page, 'main : → 1.2 (déplacerait des paquets)')
        self.assertContains(page, 'data-f-facette="update"')
        self.assertContains(page, 'data-decide-url="%s"' % reverse('common:api_supervision_decide'))

    def test_a_library_without_a_proposed_update_says_none_and_a_developer_cannot_decide(self):
        self.client.force_login(_account('none_dev', 'developpeur'))
        page = self.client.get(reverse('model_manager:libraries_catalog'))
        self.assertContains(page, 'data-f-update="aucune"')
        self.assertNotContains(page, 'data-decide-url="%s"' % reverse('common:api_supervision_decide'))

    def test_the_decision_taken_from_the_fiche_is_the_one_of_the_supervision(self):
        """« Ignorer cette version » posted to the supervision's endpoint withdraws the mark — the same
        `library_updates.decide` as the operations page."""
        from wama.model_manager.services.library_updates import CLEAN, IGNORED_KEY, UPDATE_KEY
        Library.objects.filter(key='probe-lib').update(extra_info={UPDATE_KEY: {'main': {
            'from': '1.0.0', 'to': '1.2', 'verdict': CLEAN}}})
        self.client.force_login(_account('decide_admin', 'admin'))
        r = self.client.post(reverse('common:api_supervision_decide'),
                             {'kind': 'library_update', 'id': 'probe-lib@main', 'accept': '0'})
        self.assertEqual(200, r.status_code, r.content)
        info = Library.objects.get(key='probe-lib').extra_info
        self.assertEqual(({}, '1.2'), (info.get(UPDATE_KEY) or {}, info[IGNORED_KEY]['main']['version']))

    def test_a_library_living_in_another_environment_only_shows_as_installed(self):
        """Like in a single venv: its « live » version is the one of the environment it lives in
        (`home_environment`), not the reference that does not hold it — `pip_spec` is then the version
        of that environment (`Library.targets`, 2026-12-29)."""
        from wama.common.tests.helpers import fake_environments
        Library.objects.filter(key='probe-lib').update(pip_spec='probe-lib==2.0',
                                                       environment_specs={'flux': 'probe-lib==2.0'})
        self.client.force_login(_account('home_admin', 'admin'))
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {'probe-lib': '2.0'})):
            page = self.client.get(reverse('model_manager:libraries_catalog'))
        details = json.loads(page.content.decode().split('id="library-details" type="application/json">', 1)[1]
                            .split('</script>', 1)[0])
        detail = next(d for d in details if d['key'] == 'probe-lib')
        self.assertEqual(('2.0', '2.0', False),
                         (detail['live_version'], detail['declared_version'], detail['drift']))
        self.assertContains(page, 'installée 2.0')

    def test_a_developer_simulates_and_an_ordinary_account_has_no_actions(self):
        self.client.force_login(_account('page_dev', 'developpeur'))
        page = self.client.get(reverse('model_manager:libraries_catalog'))
        self.assertContains(page, 'data-can-plan="1" data-can-install="0"')
        self.client.force_login(_account('page_user', 'utilisateur'))
        page = self.client.get(reverse('model_manager:libraries_catalog'))
        self.assertEqual(200, page.status_code)
        self.assertNotContains(page, 'id="libraryActionButtons"')

    def test_the_view_says_a_refusal_in_http(self):
        self.client.force_login(_account('view_dev', 'developpeur'))
        with _dispatched():
            r = self.client.post(reverse('model_manager:api_library_action'),
                                 json.dumps({'key': 'probe-lib', 'action': 'install'}),
                                 content_type='application/json')
        self.assertEqual(403, r.status_code)

    def test_the_assistants_tools_take_the_same_body(self):
        from wama import tool_api as T
        self.assertEqual('forbidden', T.install_library(_account('tool_user', 'utilisateur'),
                                                        'probe-lib')['error'])
        admin = _account('tool_admin', 'admin')
        with mock.patch.object(mi, 'request_library_action',
                               return_value={'ok': True, 'started': True}) as body:
            self.assertTrue(T.install_library(admin, 'probe-lib', simulate=True)['started'])
            T.install_library(admin, 'probe-lib', reinstall=True)
            T.uninstall_library(admin, 'probe-lib')
            T.settle_library_update(admin, 'probe-lib', environment='main')
        self.assertEqual([('probe-lib', 'plan'), ('probe-lib', 'reinstall'), ('probe-lib', 'uninstall'),
                          ('probe-lib', 'settle')],
                         [c.args for c in body.call_args_list])
        self.assertEqual('main', body.call_args.kwargs['environment'])
        self.assertEqual({'install_library': 'write', 'uninstall_library': 'destroy',
                          'settle_library_update': 'write', 'get_library_action': 'read'},
                         {n: T.effect_of(n)['effect'] for n in
                          ('install_library', 'uninstall_library', 'settle_library_update',
                           'get_library_action')})


class ServedPageScriptTest(SimpleTestCase):
    """The SERVED file (V8) : the gestures each account is offered, and the plan said in clear."""

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        ctx = MiniRacer()
        ctx.eval("""var window = this; var document = {readyState: 'complete',
                    querySelector: function () { return null; },
                    getElementById: function () { return null; },
                    addEventListener: function () {}};""")
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'model_manager' / 'js' / 'library-catalog.js'
        ctx.eval(served.read_text(encoding='utf-8'))
        return ctx

    def _offered(self, ctx, can, detail, decide=False):
        return ctx.eval("""(function () {
            var s = WamaLibraryCatalog.actionSchema(%s, function () {}, %s);
            var f = %s;
            return s.filter(function (a) { return a.when(f); }).map(function (a) { return a.label; });
        })()""" % (json.dumps(can), 'function () {}' if decide else 'null', json.dumps(detail)))

    def test_the_gestures_follow_the_account_and_the_library(self):
        ctx = self._ctx()
        absent = {'route': 'pip', 'live_version': '', 'drift': False}
        installed = {'route': 'pip', 'live_version': '1.0.0', 'drift': True}
        vendored = {'route': 'vendor', 'live_version': 'abc', 'drift': False}
        self.assertEqual(['Simuler l’installation'],
                         list(self._offered(ctx, {'plan': True, 'install': False}, installed)))
        self.assertEqual(['Simuler l’installation', 'Installer'],
                         list(self._offered(ctx, {'plan': True, 'install': True}, absent)))
        self.assertEqual(['Simuler l’installation', 'Aligner sur la version déclarée', 'Désinstaller'],
                         list(self._offered(ctx, {'plan': True, 'install': True}, installed)))
        # Contre-épreuve : une librairie vendorisée n'a pas de retrait par la route.
        self.assertNotIn('Désinstaller',
                         list(self._offered(ctx, {'plan': True, 'install': True}, vendored)))
        # Déjà à la version déclarée : la réécrire (2026-12-09) — un administrateur, une librairie de
        # pip, et jamais à côté d'« Aligner », qui réécrit déjà.
        rebuild = 'Réinstaller (reconstruire)'
        aligned = dict(installed, drift=False)
        self.assertEqual(['Simuler l’installation', rebuild, 'Désinstaller'],
                         list(self._offered(ctx, {'plan': True, 'install': True}, aligned)))
        for can, detail in (({'plan': True, 'install': False}, aligned),
                            ({'plan': True, 'install': True}, installed),
                            ({'plan': True, 'install': True}, vendored),
                            ({'plan': True, 'install': True}, absent)):
            self.assertNotIn(rebuild, list(self._offered(ctx, can, detail)))
        # Declared in a side environment that does not have that version yet (2026-12-29): its own
        # gesture, aimed at THAT environment — « Installer » aims at the one the library lives in.
        apart = 'Installer dans l’environnement à part'
        rows = [{'environment': 'main', 'version': '1.0.0', 'declared': 'x==1.0.0'},
                {'environment': 'side', 'version': '', 'declared': 'x==2.0.0'}]
        both = dict(aligned, key='x', home='main', environments=rows)
        self.assertIn(apart, list(self._offered(ctx, {'plan': True, 'install': True}, both)))
        there = dict(both, environments=[rows[0], dict(rows[1], version='2.0.0')])
        for can, detail in (({'plan': True, 'install': False}, both),
                            ({'plan': True, 'install': True}, there),
                            ({'plan': True, 'install': True}, dict(both, home='side'))):
            self.assertNotIn(apart, list(self._offered(ctx, can, detail)))
        # Une mise à jour qui déplacerait des paquets : la mesure du librarian, pour un administrateur.
        librarian = 'Chercher les contraintes (librarian)'
        moving = dict(installed, drift=False, updates=[{'environment': 'main', 'verdict': 'moves'}])
        entering = dict(moving, updates=[{'environment': 'main', 'verdict': 'clean'}])
        self.assertIn(librarian, list(self._offered(ctx, {'plan': True, 'install': True}, moving)))
        self.assertNotIn(librarian, list(self._offered(ctx, {'plan': True, 'install': False}, moving)))
        self.assertNotIn(librarian, list(self._offered(ctx, {'plan': True, 'install': True}, entering)))
        # The proposed update is decided on the fiche (2026-12-09): « Mettre à jour » only for one that
        # enters alone (`can_accept`, read from the server), « Ignorer » for any — an administrator.
        admin = {'plan': True, 'install': True}
        applicable = dict(entering, updates=[{'id': 'x@main', 'verdict': 'clean', 'can_accept': True}])
        self.assertEqual(['Mettre à jour', 'Ignorer cette version'],
                         list(self._offered(ctx, admin, applicable, decide=True))[:2])
        self.assertEqual(['Ignorer cette version'],
                         [g for g in self._offered(ctx, admin, moving, decide=True)
                          if g in ('Mettre à jour', 'Ignorer cette version')])
        for can, decide in (({'plan': True, 'install': False}, True), (admin, False)):
            offered = list(self._offered(ctx, can, applicable, decide=decide))
            self.assertNotIn('Mettre à jour', offered)
            self.assertNotIn('Ignorer cette version', offered)

    def test_the_link_of_the_supervision_opens_the_fiche_of_its_library(self):
        """« Inspecter » leads to `?library=<key>` (review of 2026-12-08: nothing read it, the page opened
        with nothing selected): the tile of that library is clicked, the others are not."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        ctx = MiniRacer()
        ctx.eval("""var window = this; var clicked = [];
            function URLSearchParams(search) {
                var found = {};
                String(search).replace(/^\\?/, '').split('&').forEach(function (pair) {
                    var kv = pair.split('='); if (kv[0]) { found[kv[0]] = decodeURIComponent(kv[1] || ''); }
                });
                this.get = function (k) { return k in found ? found[k] : null; };
            }
            var location = {search: '?library=b-lib'};
            function tile(key) { return {dataset: {id: key}, click: function () { clicked.push(key); }}; }
            var grid = {dataset: {}, querySelectorAll: function () { return [tile('a-lib'), tile('b-lib')]; }};
            var WamaInspector = {init: function () {}}, WamaDetails = {};
            var document = {readyState: 'complete',
                querySelector: function () { return grid; },
                getElementById: function (id) { return id === 'library-details' ? {textContent: '[]'} : null; },
                addEventListener: function () {}};""")
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'model_manager' / 'js' / 'library-catalog.js'
        ctx.eval(served.read_text(encoding='utf-8'))
        self.assertEqual(['b-lib'], list(ctx.eval('clicked')))

    def test_the_plan_says_what_pip_would_move_and_escapes_it(self):
        ctx = self._ctx()
        html = ctx.eval('WamaLibraryCatalog.stateHtml(%s)' % json.dumps({
            'state': 'SUCCESS', 'ok': True, 'action': 'plan',
            'plan': {'simulation': {'ok': True, 'would_install': ['<b>x-1</b>'],
                                    'retrogradations': [{'paquet': 'torch', 'installee': '2.9.1',
                                                         'deviendrait': '2.2.2'}]}}}))
        # An environment built, or brought up to date whole : what changes there, what the request
        # allows, what would not work there, why it is refused — escaped like the rest (2026-12-29).
        whole = ctx.eval('WamaLibraryCatalog.stateHtml(%s)' % json.dumps({
            'state': 'SUCCESS', 'ok': True, 'action': 'plan', 'plan': {'simulation': {}, 'update': {
                'refusal': '<i>non</i>', 'moved': ['dep 1.0 → 2.0'], 'granted': ['dep'],
                'ruptures': [{'distribution': 'gradio'}, {'distribution': 'gradio'}]}}}))
        for said in ('Met à jour l’environnement : dep 1.0 → 2.0', 'Autorise aussi : dep',
                     'Ne fonctionnerait pas dans cet environnement : gradio<', '&lt;i&gt;non&lt;/i&gt;'):
            self.assertIn(said, whole)
        self.assertIn('Déplacerait torch : 2.9.1 → 2.2.2', html)
        self.assertIn('&lt;b&gt;x-1&lt;/b&gt;', html)
        self.assertNotIn('<b>x-1</b>', html)
