"""SHARING AN APP — one rule, and what a share opens (Fabien, 2026-11-02 : « une seule règle partout, un dev ne voit que
ses propres apps, admin toutes » ; 2026-12-30 : « la surcharge des droits sur le cas spécifique que le partage permet »,
in place of « aux devs seulement »).

What is held :
  1. the decision (`accessible`, the grouped read included) : an administrator, every sandbox app ;
     a developer, the ones they created ; anyone, whatever their level, the ones shared with them — a sandbox app or an
     app of WAMA their trade does not open ; a policy edited in the database does not widen it ;
  2. what each MODE allows on the app : read, use it ; fork, change it as one's own version ; collaborate, change it with
     its author, who alone removes and shares it ;
  3. a developer REQUESTS, the author and the administrators are told ; the author or an administrator shares,
     answers, withdraws — at once, the person's own version staying theirs ;
  4. the development tools a share opens, bounded to that app and to one's own tasks ;
  5. a CARD received opens although its app stays closed, that card and nothing else ;
  6. the surfaces : the request page, the apps catalogue, the « Partages » page, the assistant's tools.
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

    def test_a_share_opens_the_app_whatever_the_level_and_the_trade(self):
        self.assertFalse(accessible(self.plain, 'app', 'reader'), 'the witness : a trade they do not have')
        app_access.grant_access(self.creator, APP, self.plain)
        app_access.grant_access(self.admin, 'reader', self.plain, mode='fork')
        self.assertEqual([APP, 'reader'], [a for a in (APP, CLI_APP, 'reader', 'imager') if accessible(self.plain, 'app', a)])
        self.assertEqual([APP, 'reader'], accessible_apps(self.plain, [APP, CLI_APP, 'reader', 'imager']))

    def test_an_app_of_wama_is_shared_by_an_administrator_and_never_edited_together(self):
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.grant_access(self.dev, 'reader', self.plain)
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.grant_access(self.admin, 'reader', self.plain, mode='collaborate')
        self.assertEqual(['read', 'fork'], [m['key'] for m in app_access.offered_modes('reader')])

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
        told = Notification.objects.filter(kind='access_request', recipient=self.creator)
        self.assertEqual((grant.pk, 1), (app_access.request_access(self.dev, APP).pk, told.count()), 'not repeated')
        other = app_access.request_access(self.dev, APP, mode='collaborate')
        self.assertEqual((grant.pk, 'collaborate', 'tester le CV', 2), (other.pk, other.mode, other.reason, told.count()),
                         'the same request, for something else')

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

    def test_only_the_creator_and_admins_grant(self):
        other = _account('access_other', 'developpeur')
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.grant_access(other, APP, self.dev)
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.grant_access(self.creator, CLI_APP, self.dev)   # not its creator
        self.assertEqual(AccessGrant.STATE_GRANTED,
                         app_access.grant_access(self.admin, CLI_APP, self.dev).state)

    def test_another_developer_cannot_revoke(self):
        grant = app_access.grant_access(self.creator, APP, self.dev)
        with self.assertRaises(app_access.AppAccessRefused):
            app_access.revoke(_account('access_other2', 'developpeur'), grant)


class ModeTest(_Sandbox):

    def test_each_mode_allows_what_it_says_and_nothing_more(self):
        for level in (self.plain, self.dev):
            for mode, develops, forks in (('read', False, False), ('fork', False, True), ('collaborate', True, True)):
                with self.subTest(user=level.username, mode=mode):
                    app_access.grant_access(self.creator, APP, level, mode=mode)
                    self.assertEqual((True, develops, forks, False), (
                        accessible(level, 'app', APP), app_access.can_develop(level, APP),
                        app_access.can_fork(level, APP), app_access.can_grant(level, APP)))
        self.assertEqual(2, AccessGrant.in_force().filter(element_id=APP).count(), 'a new mode replaces the former one')

    def test_the_former_word_still_reads_as_read_only(self):
        AccessGrant.objects.create(subject_type='user', subject_id=self.plain.pk, kind='app', element_id=APP,
                                   level='use', state='granted')
        self.assertEqual({APP: 'read'}, app_access.granted_apps(self.plain))

    def test_every_mode_shared_by_wama_is_said_for_an_app(self):
        from wama.common.services.sharing import SHARE_MODES
        self.assertEqual({m['key'] for m in SHARE_MODES}, set(app_access.MAY))
        self.assertLessEqual(set(app_access.MAY), {key for key, _label in AccessGrant.LEVEL_CHOICES})

    def test_changing_an_app_received_in_fork_lands_on_ones_own_version(self):
        from wama.common.services import dev_tools
        app_access.grant_access(self.creator, APP, self.plain, mode='fork')
        with mock.patch.object(dev_tools, 'start_job', side_effect=lambda user, tool, argv, **k: {'argv': argv}) as job:
            asked = dev_tools.dev_sandbox(self.plain, 'substitute', app=APP, target='params')
            self.assertEqual(['fork', APP, 'params', '--owner', 'access_plain'], asked['argv'][3:])
            for action in ('revert', 'remove', 'create', 'list'):
                self.assertIn('error', dev_tools.dev_sandbox(self.plain, action, app=APP, target='params', confirm=True), action)
            app_access.grant_access(self.creator, APP, self.dev)
            self.assertIn('error', dev_tools.dev_sandbox(self.dev, 'fork', app=APP), 'read only : no version')
        self.assertEqual(1, job.call_count)

    def test_a_collaborator_changes_the_app_itself_and_is_named_without_becoming_its_author(self):
        from wama.common import sandbox
        from wama.common.services import dev_tools
        entries = [dict(e) for e in REGISTRY]
        for person in (self.plain, self.dev):
            app_access.grant_access(self.creator, APP, person, mode='collaborate')
        with mock.patch('wama.common.sandbox.load_registry', side_effect=lambda: [dict(e) for e in entries]), \
                mock.patch('wama.common.sandbox.save_registry', side_effect=lambda rows: entries.__setitem__(slice(None), rows)), \
                mock.patch.object(dev_tools, 'start_job', side_effect=lambda user, tool, argv, **k: {'argv': argv}):
            self.assertEqual(['substitute', APP, 'params'], dev_tools.dev_sandbox(
                self.plain, 'substitute', app=APP, target='params')['argv'][3:])
            self.assertIn('error', dev_tools.dev_sandbox(self.plain, 'remove', app=APP, confirm=True))
            self.assertEqual(['access_creator', 'access_plain'], sandbox.app_contributors(APP))
            dev_tools.dev_sandbox(self.dev, 'substitute', app=APP, target='params')
            for person in (self.plain, self.dev):
                app_access.revoke(self.creator, AccessGrant.in_force().get(subject_id=person.pk))
                self.assertFalse(accessible(person, 'app', APP), 'being named opens nothing, to a developer either')


class OwnVersionTest(_Sandbox):
    VERSION = {'label': 'notes_02', 'fork_of': APP, 'generated_from': '', 'created_by': 'access_plain'}

    def test_it_is_the_persons_even_once_the_share_is_withdrawn(self):
        grant = app_access.grant_access(self.creator, APP, self.plain, mode='fork')
        REGISTRY.append(self.VERSION)
        self.addCleanup(REGISTRY.remove, self.VERSION)
        for _share in ('in force', 'withdrawn'):
            self.assertEqual([True] * 4, [accessible(self.plain, 'app', 'notes_02'), app_access.can_develop(self.plain, 'notes_02'),
                                          app_access.can_grant(self.plain, 'notes_02'), app_access.develops_by_share(self.plain)])
            self.assertFalse(accessible(self.dev, 'app', 'notes_02'))
            if _share == 'in force':
                self.assertEqual('notes_02', app_access.share_state(self.plain, APP)['own_version'])
                app_access.revoke(self.creator, grant)
        self.assertFalse(accessible(self.plain, 'app', APP))

    def test_it_is_named_after_the_app_be_it_of_wama_or_of_the_sandbox(self):
        from wama.common.management.commands import app_sandbox
        from wama.common.sandbox import LABEL_RE
        command, born = app_sandbox.Command(), []
        with mock.patch('wama.common.app_registry.APP_CATALOG', {'describer': {}, 'writer_01': {}}), \
                mock.patch.object(app_sandbox, 'WAMA_DIR') as folder, mock.patch.object(app_sandbox, '_copy_package', return_value=[]), \
                mock.patch.object(app_sandbox, '_save_entry', side_effect=born.append), \
                mock.patch.object(app_sandbox, 'load_registry', return_value=[{'label': 'writer_01'}]), \
                mock.patch.object(command, '_fresh_tables', return_value=True), \
                mock.patch.object(app_sandbox, '_judge', return_value=mock.Mock(returncode=0)), \
                mock.patch.object(app_sandbox, 'tell_version_born'), mock.patch.object(command, 'stdout'):
            folder.__truediv__.side_effect = lambda name: mock.MagicMock(**{
                'exists.return_value': False, '__truediv__.return_value.exists.return_value': True})
            for app in ('describer', 'writer_01'):
                command._fork(app, 'access_plain')
        self.assertEqual(['describer_01', 'writer_02'], [entry['label'] for entry in born])
        self.assertTrue(all(LABEL_RE.match(entry['label']) for entry in born))

    def test_its_register_entry_is_the_original_renamed_and_owned_by_the_person(self):
        from wama.common import sandbox
        from wama.common.management.commands.app_sandbox import _rename_text
        original = {'label': APP, 'generated_from': '', 'from_manifest': 'manifests/app_drafts/notes.json',
                    'created_by': 'access_creator', 'contributors': ['access_dev'], 'collaborators': ['access_admin'],
                    'catalog': {'label': 'Notes', 'url_name': f'{APP}:index'}, 'substituted': {'views': {'verdict': 'ok'}}}
        rename = lambda text: _rename_text(text, APP, 'notes_02')  # noqa: E731
        with mock.patch('wama.common.sandbox.load_registry', return_value=[original]):
            made = sandbox.own_version_entry(APP, 'notes_02', 'access_plain', rename)
            self.assertEqual(('notes_02', APP, ['access_plain'], 'notes_02:index', 'ok', original['from_manifest']), (
                made['label'], made['fork_of'], sandbox.entry_credits(made), made['catalog']['url_name'],
                made['substituted']['views']['verdict'], made['from_manifest']))
            twin = sandbox.own_version_entry('reader', 'reader_02', 'access_plain', rename)
        self.assertEqual(('reader', 'reader'), (twin['generated_from'], twin['fork_of']), 'an app of WAMA : its twin')

    def test_a_closed_account_leaves_its_versions_to_any_heir_and_its_apps_to_a_developer(self):
        from wama.common import sandbox
        entries = [{'label': APP, 'created_by': 'gone'}, {**self.VERSION, 'created_by': 'gone'},
                   {'label': 'other_01', 'created_by': 'access_creator', 'collaborators': ['gone']}]
        with mock.patch('wama.common.sandbox.load_registry', side_effect=lambda: [dict(e) for e in entries]), \
                mock.patch('wama.common.sandbox.save_registry') as saved:
            sandbox.replace_contributor('gone', 'access_plain', develops=False)
        self.assertEqual([[], ['access_plain'], ['access_creator']], [sandbox.entry_credits(e) for e in saved.call_args[0][0]])


class SharedToolsTest(_Sandbox):

    def test_a_share_to_modify_opens_the_tools_of_that_app_and_no_other(self):
        from wama.common.services import dev_tools
        names = lambda user: {t.name for t in dev_tools.tools_for(user)}  # noqa: E731
        self.assertEqual(set(), names(self.plain))
        app_access.grant_access(self.creator, APP, self.plain)
        self.assertEqual(set(), names(self.plain), 'read only : nothing to develop')
        app_access.grant_access(self.creator, APP, self.plain, mode='collaborate')
        self.assertEqual(set(dev_tools.SHARED_TOOLS), names(self.plain))
        self.assertGreater(len(names(self.dev)), len(dev_tools.SHARED_TOOLS))
        for tool, arguments in (('dev_claude_code', {'task': 'x'}), ('dev_read_code', {'path': 'manage.py'}),
                                ('dev_run_role', {'role': 'task', 'args': {'task': 'x', 'files': 'manage.py'}}),
                                ('dev_run_role', {'role': 'codegen', 'args': {'app': 'reader', 'task': 'read_document_task'}}),
                                ('dev_run_role', {'role': 'codegen', 'args': {'app': CLI_APP, 'task': 'read_document_task'}})):
            with self.subTest(tool=tool, arguments=arguments), mock.patch.object(dev_tools, 'start_job') as job:
                self.assertEqual('forbidden', dev_tools.call(self.plain, tool, arguments).get('error'))
                job.assert_not_called()

    def test_only_ones_own_tasks_and_the_outputs_of_ones_app_are_read(self):
        import json
        import tempfile
        from pathlib import Path

        from wama.common.services import dev_tools
        app_access.grant_access(self.creator, APP, self.plain, mode='collaborate')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for n, who in enumerate(('access_dev', 'access_plain')):
                (root / f'job{n}.json').write_text(json.dumps({'id': f'job{n}', 'user': who}), encoding='utf-8')
            for app in (APP, CLI_APP):
                (root / f'codegen_{app}.json').write_text(json.dumps({'app': app}), encoding='utf-8')
            state = lambda job_id, with_log=True: json.loads((root / f'{job_id}.json').read_text(encoding='utf-8'))  # noqa: E731
            with mock.patch.object(dev_tools, 'jobs_dir', return_value=root), mock.patch.object(dev_tools, 'job_state', state), \
                    mock.patch.object(dev_tools, 'outputs_dir', return_value=root), mock.patch.object(dev_tools, 'base_dir', return_value=root):
                self.assertEqual(['job1'], [j['id'] for j in dev_tools.dev_list_jobs(self.plain)['jobs']])
                self.assertIn('error', dev_tools.call(self.plain, 'dev_job_status', {'job_id': 'job0'}))
                self.assertEqual('job1', dev_tools.call(self.plain, 'dev_job_status', {'job_id': 'job1'})['id'])
                self.assertIn('error', dev_tools.call(self.plain, 'dev_read_output', {'path': f'codegen_{CLI_APP}.json'}))
                self.assertEqual(APP, dev_tools.call(self.plain, 'dev_read_output', {'path': f'codegen_{APP}.json'})['content']['app'])


class ReceivedCardTest(_Sandbox):
    """A card shared with someone whose trade does not open its app."""

    def setUp(self):
        super().setUp()
        from wama.reader.models import ReadingItem
        self.model = ReadingItem
        self.owner = _account('access_owner', 'developpeur')
        self.card, self.other = (ReadingItem.objects.create(user=self.owner, original_filename=name) for name in ('a.pdf', 'b.pdf'))

    def _share(self, mode='read'):
        from wama.common.services.sharing import share_with_person
        share_with_person(self.owner, self.card, self.model, self.plain, mode, surface='reader')

    def _codes(self, *asked):
        self.client.force_login(self.plain)
        return [getattr(self.client, method)(reverse(f'reader:{name}', args=args)).status_code for method, name, args in asked]

    def test_it_opens_alone_and_closes_with_the_share(self):
        asked = (('get', 'index', []), ('get', 'card_html', [self.card.pk]), ('get', 'card_html', [self.other.pk]),
                 ('post', 'upload', []), ('post', 'start_all', []), ('post', 'delete', [self.other.pk]))
        self.assertEqual({302, 403}, set(self._codes(*asked)) | {302, 403}, 'the witness : the app is closed')
        self.assertNotIn(200, self._codes(*asked))
        self._share()
        codes = self._codes(*asked)
        self.assertEqual([200, 200], codes[:2])
        self.assertTrue(all(code in (302, 403) for code in codes[2:]), codes)
        self.assertContains(self.client.get(reverse('reader:index')), 'data-opened-by-share')
        self.assertFalse(accessible(self.plain, 'app', 'reader'), 'the app itself stays closed')
        from wama.common.models import ObjectGrant
        ObjectGrant.objects.filter(beneficiary=self.plain).update(state='revoked')
        self.assertNotIn(200, self._codes(*asked))

    def _withdraw(self):
        from wama.common.models import ObjectGrant
        ObjectGrant.objects.filter(beneficiary=self.plain).update(state='revoked')

    def test_received_to_read_it_is_read_and_copied_and_nothing_of_the_app_works_on_it(self):
        self._share()
        self.client.force_login(self.plain)
        refused = self.client.post(reverse('reader:update_settings', args=[self.card.pk]), {'language': 'fr'},
                                   headers={'accept': 'application/json'})
        self.assertEqual(403, refused.status_code)
        self.assertIn('lire et copier', refused.json()['error'])
        self.assertEqual([302, 302, 200], self._codes(('post', 'start', [self.card.pk]), ('post', 'batch_start', [self.card.pk]),
                                                      ('post', 'duplicate', [self.card.pk])))
        copy = self.model.objects.get(user=self.plain)
        self.assertEqual([200, 302], self._codes(('get', 'card_html', [copy.pk]), ('post', 'start', [copy.pk])),
                         'copying it does not open the app')
        self.assertEqual([200], self._codes(('post', 'duplicate', [copy.pk])))
        again = self.model.objects.filter(user=self.plain).exclude(pk=copy.pk).get()
        self.assertEqual([200, 200], self._codes(('get', 'card_html', [again.pk]), ('post', 'delete', [again.pk])))

    def test_a_version_is_changed_as_long_as_the_share_lasts_then_only_read(self):
        self._share('fork')
        self.assertEqual([200], self._codes(('post', 'update_settings', [self.card.pk])))
        own = self.model.objects.filter(user=self.plain).first() or self._own()
        self.assertTrue(app_access.opens_received(self.plain, 'reader', {own.pk}, change=True))
        self._withdraw()
        self.assertEqual([200, 302, 302], self._codes(('get', 'card_html', [own.pk]), ('post', 'update_settings', [own.pk]),
                                                      ('post', 'start', [own.pk])))
        self.assertEqual([200], self._codes(('post', 'delete', [own.pk])))

    def _own(self):
        from wama.common.services.forks import writable
        return writable(self.plain, self.card)

    def test_what_a_lent_app_gave_back_is_read_not_relaunched(self):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        made, own = (self.model.objects.create(user=self.plain, original_filename=name) for name in ('lent.pdf', 'own.pdf'))
        for card, gesture in ((made, app_access.LENT_GESTURE), (own, 'studio.node')):
            lineage.record(card, relation=LineageLink.RELATION_OUTPUT, path='x', gesture=gesture, user=self.plain)
        self.assertEqual({self.model: {made.pk}}, app_access.received_ids(self.plain, 'reader'))
        self.assertFalse(app_access.opens_received(self.plain, 'reader', {made.pk}, change=True))
        reads = lambda *cards: app_access.opens_received(self.plain, 'reader', {c.pk for c in cards})   # noqa: E731
        self.assertEqual((True, False, False), (reads(made), reads(own), reads(made, own)), 'every number aimed at, not one of them')

    def test_a_number_names_an_element_of_the_model_its_address_aims_at(self):
        from wama.reader.models import BatchReadingItem
        self._share()
        BatchReadingItem.objects.create(pk=self.card.pk, user=self.owner)
        aimed = lambda model: app_access.opens_received(self.plain, 'reader', {self.card.pk}, model=model)   # noqa: E731
        self.assertEqual((True, False), (aimed(self.model), aimed(BatchReadingItem)))
        self.assertNotIn(200, self._codes(('get', 'batch_status', [self.card.pk]), ('post', 'batch_delete', [self.card.pk])))

    def test_every_app_says_what_its_numbers_name_and_what_needs_no_more_than_reading(self):
        import re

        from django.apps import apps
        from django.urls import URLPattern, get_resolver

        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.detail_registry import DetailRegistry
        cards = {DetailRegistry.get(surface)['model'] for surface in DetailRegistry.registered_apps()}

        def addresses(patterns, app=''):
            for one in patterns:
                if isinstance(one, URLPattern):
                    yield app, one
                else:
                    yield from addresses(one.url_patterns, one.namespace or app)
        others = {app: {'batch'} | {re.findall('[A-Z][a-z]+', m.__name__)[-1].lower() for m in apps.get_app_config(app).get_models()
                                    if m not in cards and any(f.name == 'user' for f in m._meta.fields)}
                  for app in APP_CATALOG if app in apps.app_configs}
        seen, silent, expected = 0, [], lambda name: ('POST',) if name in app_access.KEPT_GESTURES else ()
        for app, address in addresses(get_resolver().url_patterns):
            if app in APP_CATALOG and '<int' in str(address.pattern):
                seen += 1
                view, conventional = address.callback, address.name in (
                    'start', 'update_settings', 'batch_start', *app_access.KEPT_GESTURES)
                declared = getattr(view, 'element_model', None)
                other = declared is None and others[app] & set(address.name.split('_'))   # not the card of the app : it must say so
                if app_access.aimed_model(view, app) is None or other or conventional and tuple(
                        getattr(view, 'needs_only_read', ())) != expected(address.name):
                    silent.append(f'{app}:{address.name}')
        self.assertGreater(seen, 200)
        self.assertEqual([], silent)

    def test_a_received_lot_is_copied_like_a_card_and_the_copy_is_read(self):
        from wama.common.models import ScopedVisibility
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.batch_common import attach_to_batch, batch_elements, batch_model_for
        lot_model = batch_model_for(self.model)
        self.assertTrue(issubclass(lot_model, ScopedVisibility))
        from wama.reader.models import BatchReadingItemLink
        lot = lot_model.objects.create(user=self.owner, total=2)
        for i, card in enumerate((self.card, self.other)):
            attach_to_batch(card, lot, i, item_model=BatchReadingItemLink, fk_name='reading')
        self.assertNotIn(200, self._codes(('post', 'batch_duplicate', [lot.pk])))
        share_with_person(self.owner, lot, self.model, self.plain, 'read', nature='lot', surface='reader')
        self.assertEqual([200], self._codes(('post', 'batch_duplicate', [lot.pk])))
        copy = lot_model.objects.get(user=self.plain)
        self.assertEqual({self.plain.pk}, {c.user_id for c in batch_elements(copy, self.model)})
        self.assertEqual(2, len(list(batch_elements(copy, self.model))))
        self.assertTrue(app_access.opens_received(self.plain, 'reader', {copy.pk}, model=lot_model), 'the lot of what was received')
        self.assertFalse(app_access.opens_received(self.plain, 'reader', {copy.pk}, change=True, model=lot_model))
        attach_to_batch(self.model.objects.create(user=self.plain, original_filename='own.pdf'), copy, 5,
                        item_model=BatchReadingItemLink, fk_name='reading')
        self.assertFalse(app_access.opens_received(self.plain, 'reader', {copy.pk}, model=lot_model), 'a card of one\'s own is not received')

    def test_what_was_received_is_known_without_a_query_per_lot(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from wama.common.utils.batch_common import attach_to_batch, batch_elements, batch_model_for, numbers_by_lot
        from wama.reader.models import BatchReadingItemLink
        self._share()
        lot_model = batch_model_for(self.model)

        def counted():
            with CaptureQueriesContext(connection, ) as queries:
                app_access.received_ids(self.plain, 'reader')
            return len(queries)
        few = None
        for n in range(5):
            lot = lot_model.objects.create(user=self.plain, total=1)
            attach_to_batch(self.model.objects.create(user=self.plain, original_filename=f'{n}.pdf'), lot, 0,
                            item_model=BatchReadingItemLink, fk_name='reading')
            few = few or counted()
        self.assertEqual(few, counted())
        lots = lot_model.objects.filter(user=self.plain)
        self.assertEqual({lot.pk: {c.pk for c in batch_elements(lot, self.model)} for lot in lots}, numbers_by_lot(lots, self.model))

    def test_the_copy_of_a_received_lot_takes_no_file_of_the_other_and_leaves_none_behind_when_it_fails(self):
        """The copy shares the batch file instead of copying it : between the lots of ONE person only."""
        import tempfile
        from pathlib import Path

        from django.apps import apps
        from django.db.models import FileField
        from django.test import override_settings

        from wama.common.services.light_inputs import InputUnreachable
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.batch_common import attach_to_batch, batch_model_for, lot_fields
        from wama.common.utils.media_paths import copy_into_app_input
        from wama.reader.models import BatchReadingItemLink
        holding = [m for m in apps.get_models() if hasattr(m, 'items') and any(
            isinstance(f, FileField) for f in m._meta.fields) and any(f.name == 'user' for f in m._meta.fields)]
        self.assertTrue(holding, 'the witness : some lots keep the file they came from')
        for lot_model in holding:
            name = next(f.name for f in lot_model._meta.fields if isinstance(f, FileField))
            lot = lot_model(user=self.owner)
            extra = lambda _lot: {name: 'users/1/lot.txt', 'total': 3}                   # noqa: B023, E731
            with self.subTest(lot=lot_model.__name__):
                self.assertEqual({name, 'total'}, set(lot_fields(extra, lot, self.owner)))
                self.assertEqual({'total': 3}, lot_fields(extra, lot, self.plain))
        lot, made = batch_model_for(self.model).objects.create(user=self.owner, total=1), []
        attach_to_batch(self.card, lot, 0, item_model=BatchReadingItemLink, fk_name='reading')
        share_with_person(self.owner, lot, self.model, self.plain, 'read', nature='lot', surface='reader')
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            source = Path(media) / 'page.pdf'
            source.write_bytes(b'x')

            def half_done(**_kwargs):
                made.append(copy_into_app_input(source, 'reader', self.plain.pk)[1])
                self.assertTrue((Path(media) / made[0]).is_file())
                raise InputUnreachable('its entry is out of reach')
            with mock.patch('wama.common.utils.batch_views.duplicate_instance', side_effect=half_done):
                self.assertEqual([409], self._codes(('post', 'batch_duplicate', [lot.pk])))
            self.assertFalse((Path(media) / made[0]).exists())

    def test_the_assistant_aims_at_the_model_its_argument_names(self):
        """Two models of an app each have their number 12."""
        from wama import tool_api as T
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.batch_common import attach_to_batch, batch_model_for
        from wama.reader.models import BatchReadingItemLink
        lot_model = batch_model_for(self.model)
        self._share('collaborate')
        lot_model.objects.create(pk=self.card.pk, user=self.owner)
        self.assertIsNone(T._refus_app(self.plain, 'reader', self.card.pk))
        self.assertEqual('forbidden', T._batch_write_refusal(self.plain, 'reader', self.card.pk)['error'])
        shared = lot_model.objects.create(pk=self.other.pk + 1000, user=self.owner)
        attach_to_batch(self.other, shared, 0, item_model=BatchReadingItemLink, fk_name='reading')
        share_with_person(self.owner, shared, self.model, self.plain, 'read', nature='lot', surface='reader')
        self.assertIsNone(T._batch_write_refusal(self.plain, 'reader', shared.pk, change=False))
        self.assertIsNotNone(T._batch_write_refusal(self.plain, 'reader', shared.pk))
        self.assertIsNotNone(T._refus_app(self.plain, 'reader', shared.pk, change=False))

    def test_each_argument_of_a_tool_names_a_model(self):
        from wama import tool_api as T
        from wama.studio.models import StudioPipeline, StudioRun
        self.assertEqual((StudioPipeline, StudioRun), (T._aimed_model('studio', 'pipeline_id'), T._aimed_model('studio', 'run_id')))
        self.assertEqual(self.model, T._aimed_model('reader', 'item_id'))
        self.assertEqual('AudioEnhancement', T._aimed_model('enhancer.audio', 'item_id').__name__)

    def test_a_reading_tool_opens_with_the_share_and_an_adding_one_never(self):
        from wama import tool_api as T
        reads = next(n for n in T.TOOL_REGISTRY if T.app_id_for_tool(n) == 'reader' and T.tool_role(n) == 'status')
        adds = next(n for n in T.TOOL_REGISTRY if T.app_id_for_tool(n) == 'reader' and T.tool_role(n) == 'add')
        offered = lambda: [n in T.callable_tools(self.plain) for n in (reads, adds)]   # noqa: E731
        self.assertEqual([False, False], offered())
        self._share()
        self.assertEqual([True, False], offered())
        self.assertEqual((True, False), (T._aims_at_received(self.plain, reads, {}), T._aims_at_received(self.plain, adds, {})))

    def test_the_assistant_follows_the_same_rule(self):
        from wama import tool_api as T
        self._share()
        self.assertEqual('forbidden', T._refus_app(self.plain, 'reader', self.card.pk)['error'])
        self.assertIsNone(T._refus_app(self.plain, 'reader', self.card.pk, change=False))
        with mock.patch.object(T, '_poster_vue', return_value=(200, {'ok': 1})) as posted:
            self.assertIn('error', T._card_gesture(self.plain, 'reader', 'start', self.card.pk, 'Lancement', 'de lancement')[0])
            posted.assert_not_called()
            self.assertIsNone(T._card_gesture(self.plain, 'reader', 'duplicate', self.card.pk, 'Copie', 'de copie')[0])
        self._share('collaborate')
        self.assertIsNone(T._refus_app(self.plain, 'reader', self.card.pk))
        self.assertEqual('forbidden', T._refus_app(self.plain, 'reader', self.other.pk)['error'])
        self.assertEqual('forbidden', T._refus_app(self.plain, 'reader')['error'])
        start = next(name for name in T.TOOL_REGISTRY if T.tool_role(name) == 'start' and T.app_id_for_tool(name) == 'reader')
        aimed = T.primary_arg_name(start)
        self.assertTrue(T._aims_at_received(self.plain, start, {aimed: self.card.pk}))
        self.assertFalse(T._aims_at_received(self.plain, start, {aimed: self.other.pk}))
        self.assertFalse(T._aims_at_received(self.plain, start, {}))
        self._share('read')
        self.assertFalse(T._aims_at_received(self.plain, start, {aimed: self.card.pk}))

    def test_a_card_one_made_oneself_does_not_reopen_the_app(self):
        self.model.objects.create(user=self.plain, original_filename='mine.pdf')
        self.assertEqual({}, app_access.received_ids(self.plain, 'reader'))

    def test_a_card_handed_over_opens_to_its_new_owner(self):
        from wama.common.services.card_transfer import transfer_card
        transfer_card(self.owner, self.card, self.plain)
        self.assertEqual({self.model: {self.card.pk}}, app_access.received_ids(self.plain, 'reader'))


    def test_every_tool_that_launches_a_card_names_it_by_a_number(self):
        """What `_aims_at_received` reads : a launch tool whose first argument is not a card's number would stay closed on a
        received card, without a word."""
        from wama.common.app_registry import APP_CATALOG
        from wama.tool_api import TOOL_REGISTRY, app_id_for_tool, primary_arg_name, tool_role
        unread = [n for n in TOOL_REGISTRY if tool_role(n) == 'start' and app_id_for_tool(n) in APP_CATALOG
                  and not (primary_arg_name(n) or '').endswith(('_id', 'pk'))]
        self.assertEqual([], unread)


class DevelopmentStaysWithAuthorsTest(_Sandbox):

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
            app_access.grant_access(self.creator, APP, self.plain, mode='fork')
            page = self.client.get(reverse('common:apps_catalog'))
            item = next(a for a in page.context['apps_list'] if a['name'] == APP)
            self.assertEqual((True, 'fork', True, False), (item['autorisee'], item['shared']['mode']['key'],
                                                           item['shared']['may_fork'], item['can_grant']))
            self.assertContains(page, f'data-app-fork="{APP}"')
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
            self.client.force_login(self.plain)
            self.assertEqual(403, self.client.post(url, {'fork': APP}).status_code)
            app_access.grant_access(self.creator, APP, self.plain, mode='fork')
            self.assertEqual({'job_id': 'j'}, self.client.post(url, {'fork': APP}).json())
            relayed.assert_called_with(self.plain, 'dev_sandbox', {'action': 'fork', 'app': APP})
            self.client.force_login(self.dev)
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
        grant = app_access.grant_access(self.creator, APP, self.dev, mode='collaborate')
        shared = [s for s in shares_overview(self.creator)['shared'] if s['nature'] == 'app']
        self.assertEqual(['collaborate'], [p['mode']['key'] for p in shared[0]['persons']])
        self.assertEqual([(APP, ['access_dev'])], [(s['app'], [p['name'] for p in s['persons']])
                                                   for s in shared])
        received = [s for s in shares_overview(self.dev)['received'] if s['nature'] == 'app']
        self.assertEqual([(APP, 'access_creator', 'collaborate')], [(s['app'], s['owner'], s['mode']['key']) for s in received])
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
        shared = T.execute_tool('grant_app_access', {'app': APP, 'username': 'access_plain', 'mode': 'fork'}, self.creator)
        self.assertEqual((True, 'fork'), (shared.get('granted'), shared.get('mode')), shared)
        self.assertIn('error', T.execute_tool('grant_app_access', {'app': APP, 'username': 'access_admin'}, self.creator))
        self.assertIn('error', T.execute_tool('revoke_app_access', {'grant_id': asked['request_id']},
                                              self.dev))
