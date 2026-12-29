"""THE ACCESS TO A SANDBOX APP — one rule, and its opening by a grant (2026-11-02, Fabien's decisions):
« une seule règle partout, un dev ne voit que ses propres apps, admin toutes » ; « on est censé
pouvoir surcharger l'accès à une app via le partage » ; « créateur et admin accordent, aux devs
seulement, pour le moment : utiliser/tester ».

What is held :
  1. the decision (`accessible`, the grouped read included) : an administrator, every sandbox app ;
     a developer, the ones they created and the ones opened to them (a grant in force) ; a plain
     user, none — a policy edited in the database does not widen it ;
  2. a developer REQUESTS, the creator and the administrators are told ; a plain user, an
     administrator or someone who already has access cannot request ;
  3. the creator or an administrator GRANTS (a pending request included), answers, REVOKES — at
     once ; another developer cannot, and nobody grants a plain user ;
  4. a grant opens USE only : developing the app (regenerate, revert, remove) stays with its
     creator and the administrators ;
  5. the surfaces : the request page, the apps catalogue (hidden from a plain user, « Demander
     l'accès » for a developer), the « Partages » page, and the assistant's tools.
"""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from wama.accounts import app_access
from wama.accounts.models import AccessGrant, UserProfile
from wama.accounts.permissions import DEFAULT_APP_ACCESS, accessible, accessible_apps

APP = 'notes_01'
CLI_APP = 'clitwin_01'
REGISTRY = [{'label': APP, 'generated_from': '', 'created_by': 'access_creator'},
            {'label': CLI_APP, 'generated_from': 'reader', 'created_by': ''}]


def _account(name, tier='utilisateur'):
    user = get_user_model().objects.create_user(name, password='x')
    UserProfile.objects.update_or_create(user=user, defaults={'account_tier': tier})
    return get_user_model().objects.get(pk=user.pk)


class _Sandbox(TestCase):
    """The sandbox registry is GITIGNORED : posed here, so HEAD measures the rule, not the tree."""

    def setUp(self):
        policy = {'roles': ['ingenierie'], 'min_tier': 'developpeur'}
        # Lecture ET écriture simulées : une écriture du registre (un développeur qui régénère
        # rejoint ses développeurs) ne doit jamais atteindre le vrai fichier (2026-11-02, vécu).
        # Une copie NEUVE à chaque lecture : une écriture d'un test ne déborde pas sur le suivant.
        for patch in (mock.patch('wama.common.sandbox.load_registry',
                                 side_effect=lambda: [dict(e) for e in REGISTRY]),
                      mock.patch('wama.common.sandbox.save_registry'),
                      mock.patch.dict(DEFAULT_APP_ACCESS, {APP: policy, CLI_APP: policy})):
            patch.start()
            self.addCleanup(patch.stop)
        self.creator = _account('access_creator', 'developpeur')
        self.dev = _account('access_dev', 'developpeur')
        self.admin = _account('access_admin', 'admin')
        self.plain = _account('access_plain')


class OneRuleTest(_Sandbox):

    def test_admin_all_developer_their_own_plain_user_none(self):
        for user, own, cli in ((self.admin, True, True), (self.creator, True, False),
                               (self.dev, False, False), (self.plain, False, False)):
            with self.subTest(user=user.username):
                self.assertEqual((own, cli), (accessible(user, 'app', APP),
                                              accessible(user, 'app', CLI_APP)))
                self.assertEqual([a for a in (APP, CLI_APP, 'reader') if accessible(user, 'app', a)],
                                 accessible_apps(user, [APP, CLI_APP, 'reader']),
                                 'the grouped read decides exactly like the unit decision')

    def test_a_grant_in_force_opens_it_an_expired_or_revoked_one_does_not(self):
        grant = app_access.grant_access(self.creator, APP, self.dev)
        self.assertTrue(accessible(self.dev, 'app', APP))
        grant.expires_at = timezone.now() - timedelta(minutes=1)
        grant.save()
        self.assertFalse(accessible(self.dev, 'app', APP))
        grant.expires_at = None
        grant.save()
        app_access.revoke(self.creator, grant)
        self.assertFalse(accessible(self.dev, 'app', APP), 'revoked : at once')

    def test_a_policy_edited_in_the_database_does_not_widen_it(self):
        from wama.accounts.models import AppAccessPolicy
        AppAccessPolicy.objects.create(app_id=APP, public=True)
        self.assertFalse(accessible(self.plain, 'app', APP))
        self.assertFalse(accessible(self.dev, 'app', APP))


class RequestGrantRevokeTest(_Sandbox):

    def test_a_developer_requests_and_the_creator_and_admins_are_told(self):
        from wama.common.models import Notification
        grant = app_access.request_access(self.dev, APP, 'tester le CV')
        self.assertEqual((AccessGrant.STATE_REQUESTED, 'tester le CV'), (grant.state, grant.reason))
        told = set(Notification.objects.filter(kind='access_request').values_list(
            'recipient__username', flat=True))
        self.assertTrue({'access_creator', 'access_admin'} <= told)
        self.assertEqual(grant.pk, app_access.request_access(self.dev, APP).pk, 'not repeated')

    def test_who_cannot_request(self):
        for user, app in ((self.plain, APP), (self.admin, APP), (self.creator, APP),
                          (self.dev, 'reader')):
            with self.subTest(user=user.username, app=app):
                with self.assertRaises(app_access.AppAccessRefused):
                    app_access.request_access(user, app)

    def test_the_creator_accepts_and_the_request_becomes_the_grant(self):
        grant = app_access.request_access(self.dev, APP)
        self.assertEqual({'state': 'granted'}, app_access.answer(self.creator, grant, True))
        grant.refresh_from_db()
        self.assertEqual((AccessGrant.STATE_GRANTED, self.creator), (grant.state, grant.granted_by))
        self.assertTrue(accessible(self.dev, 'app', APP))

    def test_a_refusal_keeps_it_closed(self):
        grant = app_access.request_access(self.dev, APP)
        app_access.answer(self.admin, grant, False)
        self.assertFalse(accessible(self.dev, 'app', APP))
        # La réponse est ÉCRITE (`access_requests.close_request`, l'écriture commune des demandes) :
        # relue de la base, pas seulement de l'objet en mémoire.
        stored = AccessGrant.objects.get(pk=grant.pk)
        self.assertEqual((AccessGrant.STATE_REFUSED, self.admin),
                         (stored.state, stored.granted_by))
        self.assertIsNotNone(stored.answered_at)
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.answer(self.admin, stored, True)

    def test_only_the_creator_and_admins_grant_and_only_to_developers(self):
        other = _account('access_other', 'developpeur')
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.grant_access(other, APP, self.dev)
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.grant_access(self.creator, APP, self.plain)
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.grant_access(self.creator, CLI_APP, self.dev)   # not its creator
        self.assertEqual(AccessGrant.STATE_GRANTED,
                         app_access.grant_access(self.admin, CLI_APP, self.dev).state)

    def test_another_developer_cannot_revoke(self):
        grant = app_access.grant_access(self.creator, APP, self.dev)
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.revoke(_account('access_other2', 'developpeur'), grant)


class GrantOpensUseOnlyTest(_Sandbox):

    def test_developing_the_app_stays_with_its_creator_and_the_admins(self):
        from wama.common.services import dev_tools
        app_access.grant_access(self.creator, APP, self.dev)
        refused = dev_tools.dev_sandbox(self.dev, 'remove', app=APP)
        self.assertEqual('forbidden', refused.get('error'))
        with mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'x'}) as job:
            self.assertEqual({'job_id': 'x'}, dev_tools.dev_sandbox(
                self.creator, 'remove', app=APP, confirm=True))
            dev_tools.dev_sandbox(self.admin, 'substitute', app=APP, target='params')
        self.assertEqual(2, job.call_count)


class SurfacesTest(_Sandbox):

    def test_the_request_page_is_seen_by_the_requester_and_the_deciders_only(self):
        grant = app_access.request_access(self.dev, APP)
        url = reverse('accounts:app-access-page', args=[grant.pk])
        for user, status in ((self.dev, 200), (self.creator, 200), (self.admin, 200),
                             (_account('access_stranger', 'developpeur'), 404)):
            self.client.force_login(user)
            self.assertEqual(status, self.client.get(url).status_code, user.username)
        self.client.force_login(self.creator)
        page = self.client.get(url).content.decode()
        self.assertIn(reverse('accounts:app-access-answer', args=[grant.pk]), page)
        self.assertTrue(self.client.post(reverse('accounts:app-access-answer', args=[grant.pk]),
                                         {'accept': '1'}).json()['done'])
        self.assertTrue(accessible(self.dev, 'app', APP))

    def test_the_catalogue_hides_the_sandbox_from_a_plain_user_and_offers_the_request(self):
        from wama.common.app_registry import APP_CATALOG
        with mock.patch.dict(APP_CATALOG, {APP: {'label': 'Notes', 'sandbox': True,
                                                 'url_name': '', 'description': ''}}):
            self.client.force_login(self.plain)
            names = [a['name'] for a in self.client.get(reverse('common:apps_catalog'))
                     .context['apps_list']]
            self.assertNotIn(APP, names)
            self.client.force_login(self.dev)
            item = next(a for a in self.client.get(reverse('common:apps_catalog'))
                        .context['apps_list'] if a['name'] == APP)
            self.assertEqual((False, APP, False),
                             (item['autorisee'], item['access_request']['app'], item['can_grant']))
            self.client.force_login(self.creator)
            item = next(a for a in self.client.get(reverse('common:apps_catalog'))
                        .context['apps_list'] if a['name'] == APP)
            self.assertEqual((True, None, True),
                             (item['autorisee'], item['access_request'], item['can_grant']))

    def test_one_window_says_all_that_is_left_to_ask(self):
        """2026-12-28 (Fabien : the « + » of « Applications » asks for an access, and is not there when nothing is
        left) : the jobs the person has not, the sandbox apps not opened to them — each with its pending request."""
        from wama.accounts.access_options import access_options, may_ask
        from wama.accounts.permissions import ROLES
        url = reverse('accounts:app-access-request')
        for user, roles, apps in ((self.admin, set(), []), (self.plain, set(ROLES), []), (self.dev, set(ROLES), [CLI_APP, APP])):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                said = self.client.get(url).json()
                self.assertEqual(access_options(user), said)
                self.assertEqual((roles, apps), ({r['key'] for r in said['roles']}, [a['app'] for a in said['apps']]))
                self.assertIs(bool(roles or apps), may_ask(user))
        held = next(iter(ROLES))
        with mock.patch('wama.accounts.permissions.user_roles', return_value=[held]):
            self.assertEqual(set(ROLES) - {held}, {r['key'] for r in access_options(self.plain)['roles']}, 'a job held is not asked')
        with mock.patch('wama.accounts.role_requests.requestable_roles', return_value=[]):
            app_access.request_access(self.dev, APP)
            self.assertTrue(may_ask(self.dev), 'the other one is still to ask')
            app_access.request_access(self.dev, CLI_APP)
            self.assertFalse(may_ask(self.dev), 'both are waiting for an answer')
            self.assertEqual(2, len(access_options(self.dev)['apps']), 'they are still said')

    def test_creating_an_app_in_the_sandbox_is_for_who_develops(self):
        """2026-12-28 : the « + » of the sandbox level and of its menu. What an app is born from is read at the
        source ; the creation is the assistant's tool, asked once with ONE source."""
        from wama.common import sandbox
        url = reverse('common:api_sandbox_create')
        with mock.patch('wama.common.services.mcp_client.call_dev_tool', return_value={'job_id': 'j'}) as relayed:
            self.client.force_login(self.plain)
            self.assertEqual([403, 403], [self.client.get(url).status_code, self.client.post(url, {'app': 'reader'}).status_code])
            self.client.force_login(self.dev)
            offered = self.client.get(url).json()
            self.assertEqual(sandbox.creation_choices(), offered)
            self.assertIn('reader', [row['app'] for row in offered['apps']])
            self.assertNotIn(APP, [row['app'] for row in offered['apps']])
            for bad in ({}, {'app': 'reader', 'manifest': 'x.json'}):
                self.assertEqual(400, self.client.post(url, bad).status_code, bad)
            relayed.assert_not_called()
            self.assertEqual({'job_id': 'j'}, self.client.post(url, {'app': 'reader'}).json())
            relayed.assert_called_once_with(self.dev, 'dev_sandbox', {'action': 'create', 'app': 'reader'})
            relayed.return_value = {'error': 'refusé'}
            self.assertEqual(400, self.client.post(url, {'app': 'reader'}).status_code)

    def test_the_sandbox_has_its_own_level_in_the_explorer(self):
        """2026-12-28 : apart from the apps in service, and there for a developer even when empty — its « + » creates."""
        from wama.common.app_registry import APP_CATALOG
        from wama.filemanager.views import _app_folders_config, build_file_tree
        entry = {**APP_CATALOG['reader'], 'label': 'Notes', 'sandbox': True}
        with mock.patch.dict(APP_CATALOG, {APP: entry}):
            level = lambda user: next((n for n in _app_folders_config(user.pk, user) if n['id'] == 'world_sandbox'), None)  # noqa: E731
            self.assertIsNone(level(self.plain))
            for user, held in ((self.creator, [APP]), (self.dev, [])):
                self.assertEqual((held, True), ([n['id'] for n in level(user)['children']], bool(level(user).get('adds'))), user)
            # The tree SERVED says the words of the « + » and the gesture it carries, not that there is one.
            (served,) = [n for root in build_file_tree(self.dev) if root['id'] == 'section_apps'
                         for n in root['children'] if n['id'] == 'world_sandbox']
            self.assertEqual({'label', 'key'}, set(served['adds']))
            self.assertEqual('sandbox_app', served['adds']['key'], 'an addition declared once (`common/additions.py`)')
            self.assertIn('bac à sable', served['adds']['label'])

    def test_the_shares_page_lists_the_opened_app_and_revokes_it(self):
        from wama.common.services.sharing import shares_overview
        grant = app_access.grant_access(self.creator, APP, self.dev)
        shared = [s for s in shares_overview(self.creator)['shared'] if s['nature'] == 'app']
        self.assertEqual([(APP, ['access_dev'])], [(s['app'], [p['name'] for p in s['persons']])
                                                   for s in shared])
        received = [s for s in shares_overview(self.dev)['received'] if s['nature'] == 'app']
        self.assertEqual([(APP, 'access_creator')], [(s['app'], s['owner']) for s in received])
        self.client.force_login(self.creator)
        revoke = shared[0]['persons'][0]['revoke_url']
        self.assertTrue(self.client.post(revoke).json()['done'])
        grant.refresh_from_db()
        self.assertEqual(AccessGrant.STATE_REVOKED, grant.state)

    def test_the_assistant_requests_grants_and_lists(self):
        from wama import tool_api as T
        asked = T.execute_tool('request_app_access', {'app': APP, 'reason': 'test'}, self.dev)
        self.assertTrue(asked.get('requested'), asked)
        listed = T.execute_tool('list_app_access', {}, self.creator)
        self.assertEqual([asked['request_id']], [r['id'] for r in listed['to_answer']])
        given = {'kind': 'app_access', 'item_id': str(asked['request_id']), 'accept': 'true'}
        self.assertFalse(T.execute_tool('decide_pending', given, self.dev)['done'], 'not their own request')
        answered = T.execute_tool('decide_pending', {**given, 'confirm': True}, self.creator)
        self.assertEqual((True, 'granted'), (answered['done'], answered.get('state')), answered)
        refused = T.execute_tool('grant_app_access', {'app': APP, 'username': 'access_plain'},
                                 self.creator)
        self.assertIn('error', refused)
        self.assertIn('error', T.execute_tool('revoke_app_access', {'grant_id': asked['request_id']},
                                              self.dev))
