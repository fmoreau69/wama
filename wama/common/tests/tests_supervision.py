"""The SUPERVISION registry (`common/supervision.py`, 2026-12-02 — Fabien : « chaque élément à
valider vit uniquement sur la page de son domaine »).

A declarative registry, no table of its own : each domain says once what waits there, who decides,
at which SPEED, and by which EXISTING gesture. Three readers — the « Supervision » section of the
Exploitation page, the assistant, and whatever comes next — and not one line per domain in them.

A contract tested ONCE, on the declarations : a domain that registers a kind enters these guards
without a line of test.
"""
import tempfile
import time
from pathlib import Path
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from wama.accounts.permissions import set_account_tier
from wama.common import supervision
from wama.common.supervision import DECIDABLE, INSPECT, KINDS, PAGE, SPEEDS, TERMINAL, WORD, PendingKind


class EveryKindIsAnHonestStatementTest(TestCase):
    """What each domain registered : readable, and decidable exactly when its speed says so."""

    def test_every_reader_and_gesture_resolves(self):
        self.assertTrue(KINDS, 'no domain registered a kind')
        for kind in KINDS.values():
            with self.subTest(kind=kind.key):
                self.assertTrue(callable(supervision._resolve(kind.pending)))
                self.assertIn(kind.speed, SPEEDS)
                self.assertEqual(kind.speed in DECIDABLE, bool(kind.decide),
                                 'a gesture exactly for what is decided here')
                if kind.decide:
                    self.assertTrue(callable(supervision._resolve(kind.decide)))
                else:
                    self.assertTrue(kind.how, 'what is not decided here says what to do instead')

    def test_the_gestures_the_doctrine_keeps_for_the_supervisor_are_never_decided_here(self):
        """Applying a role output writes into `wama/` : seen here, applied at the terminal ; a
        memory is validated on its page (a personal gesture, with its scope)."""
        self.assertEqual(TERMINAL, KINDS['role_output'].speed)
        self.assertEqual(PAGE, KINDS['memory'].speed)
        self.assertEqual(PAGE, KINDS['candidate'].speed, 'a variant or room to choose : its card')
        # What writes for good — or cedes a card — is read before it is decided.
        self.assertEqual({INSPECT}, {KINDS[k].speed for k in ('manifest', 'backend', 'access_request',
                                                             'unused_model', 'unused_library',
                                                             'library_update')})
        # Removing an environment is not a gesture of WAMA yet (Fabien, 2026-12-08): signalled only.
        self.assertEqual(PAGE, KINDS['unused_environment'].speed)

    def test_the_registry_knows_no_domain_each_one_pushes_its_own(self):
        """`AGENTS.md`, the rule of the worlds : the registry module names no producer."""
        import inspect
        source = inspect.getsource(supervision)
        homes = {kind.pending.split(':')[0] for kind in KINDS.values()}
        self.assertNotIn('wama.common.supervision', homes, 'a kind lives in the registry itself')
        self.assertTrue({'wama.common.supervision_builtin', 'wama.model_manager.supervision',
                         'wama.accounts.supervision'} <= homes)
        for home in homes:
            self.assertNotIn(home.rsplit('.', 1)[0] + '.' + home.rsplit('.', 1)[1], source)

    def test_every_gesture_turns_down_what_does_not_exist_and_says_so(self):
        """Each domain's gesture, reached with an id nothing bears : a said « no », never an error
        — the path of every adapter, without one line per domain."""
        from django.contrib.auth import get_user_model
        admin = get_user_model().objects.create_superuser('sup_adapters', password='x')
        set_account_tier(admin, 'admin')
        for kind in KINDS.values():
            if not kind.decide:
                continue
            with self.subTest(kind=kind.key):
                report = supervision._resolve(kind.decide)(admin, '999999999', True)
                self.assertIs(False, report.get('done'), report)
                self.assertTrue(report.get('reason'), report)

    def test_a_dishonest_statement_is_turned_down(self):
        cases = {'a speed nobody knows': dict(speed='fast', decide='m:f'),
                 'decided here without a gesture': dict(speed=WORD),
                 'a gesture for what is not decided here': dict(speed=TERMINAL, decide='m:f')}
        for said, fields in cases.items():
            with self.subTest(said=said), self.assertRaises(ValueError):
                supervision.register(PendingKind('_t', 'x', 'fa-x', pending='m:f',
                                                 **{'speed': WORD, **fields}))
        with self.assertRaises(ValueError):            # a key already taken by another statement
            supervision.register(PendingKind('manifest', 'x', 'fa-x', PAGE, 'm:f'))
        self.assertNotIn('_t', KINDS)


def _two(user):
    return [{'id': 7, 'label': 'un', 'can_decide': True, 'inspect_url': '/x/'},
            {'id': 8, 'label': 'deux', 'can_decide': False}]


def _bare(user):
    return [{'id': 7, 'label': 'un', 'can_decide': True}]


def _answer(user, item_id, accept):
    return {'done': True, 'state': 'granted' if accept else 'refused', 'who': user.username}


class TheRegistryReadsAndDelegatesTest(TestCase):
    """With one witness kind : what `waiting` renders, what `decide` turns down, what it hands on."""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('supervised', password='x')

    def setUp(self):
        witness = PendingKind('_witness', 'Témoin', 'fa-vial', WORD, f'{__name__}:_two',
                              f'{__name__}:_answer')
        seen = PendingKind('_seen', 'Vu', 'fa-eye', TERMINAL, f'{__name__}:_two', how='au terminal')
        patcher = mock.patch.dict(KINDS, {'_witness': witness, '_seen': seen}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_what_waits_says_its_kind_its_speed_and_whether_it_is_decided_here(self):
        rows = supervision.waiting(self.user)
        self.assertEqual([('_witness', '7', True), ('_witness', '8', False),
                          ('_seen', '7', False), ('_seen', '8', False)],
                         [(r['kind'], r['id'], r['decidable']) for r in rows])
        self.assertEqual({'Témoin', 'Vu'}, {r['kind_label'] for r in rows})
        self.assertEqual(SPEEDS[WORD], rows[0]['speed_label'])
        self.assertEqual([], supervision.waiting(mock.Mock(is_authenticated=False)))

    def test_what_must_be_inspected_is_not_decided_without_its_link(self):
        """INSPECT promises something to read : a row of that speed with no inspection link is
        shown, never decided — the one thing that tells the two speeds apart mechanically."""
        blind = PendingKind('_blind', 'x', 'fa-x', INSPECT, f'{__name__}:_two', f'{__name__}:_answer')
        with mock.patch.dict(KINDS, {'_blind': blind}, clear=True):
            rows = supervision.waiting(self.user, '_blind')
            self.assertEqual([('7', True), ('8', False)], [(r['id'], r['decidable']) for r in rows])
            self.assertEqual([], supervision.waiting(self.user, '_witness'), 'one kind is read')
        no_link = PendingKind('_blind', 'x', 'fa-x', INSPECT, f'{__name__}:_bare', f'{__name__}:_answer')
        with mock.patch.dict(KINDS, {'_blind': no_link}, clear=True):
            self.assertFalse(supervision.waiting(self.user)[0]['decidable'])
            self.assertFalse(supervision.decide(self.user, '_blind', 7, True)['done'])

    def test_a_kind_that_cannot_be_read_does_not_hide_the_others(self):
        broken = PendingKind('_broken', 'x', 'fa-x', PAGE, f'{__name__}:_missing', how='x')
        with mock.patch.dict(KINDS, {'_broken': broken, **KINDS}, clear=True):
            self.assertEqual(4, len(supervision.waiting(self.user)))

    def test_a_decision_goes_to_the_gesture_of_its_domain(self):
        self.assertEqual({'done': True, 'state': 'granted', 'who': 'supervised'},
                         supervision.decide(self.user, '_witness', 7, True))
        self.assertEqual('refused', supervision.decide(self.user, '_witness', '7', False)['state'])

    def test_a_kind_without_a_gesture_to_say_no_offers_none_and_says_it(self):
        one_way = PendingKind('_one_way', 'Sens unique', 'fa-x', WORD, f'{__name__}:_two',
                              f'{__name__}:_answer', refuse_label='', how='laisser en attente')
        with mock.patch.dict(KINDS, {'_one_way': one_way}, clear=True):
            row = supervision.waiting(self.user)[0]
            self.assertEqual((True, ''), (row['decidable'], row['refuse_label']))
            no = supervision.decide(self.user, '_one_way', 7, False)
            self.assertFalse(no['done'])
            self.assertIn('laisser en attente', no['reason'])
            self.assertTrue(supervision.decide(self.user, '_one_way', 7, True)['done'])
            from django.template.loader import render_to_string
            html = render_to_string('common/_supervision.html', {'waiting': [row]})
        self.assertIn('data-supervision-accept="1"', html)
        self.assertNotIn('data-supervision-accept="0"', html)

    def test_what_the_account_may_not_decide_is_turned_down_and_said(self):
        for kind, item in (('_witness', 8),          # read, but not for this account to decide
                           ('_witness', 99),         # not waiting at all
                           ('_seen', 7),             # decided at the terminal
                           ('nothing', 1)):          # no such kind
            with self.subTest(kind=kind, item=item):
                report = supervision.decide(self.user, kind, item, True)
                self.assertFalse(report['done'])
                self.assertTrue(report['reason'])
        self.assertIn('au terminal', supervision.decide(self.user, '_seen', 7, True)['reason'])


class WhatWaitsInTheSubstrateTest(TestCase):
    """The kinds of the substrate, on their real stores — each reads what ITS rule lets an account see."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.author = User.objects.create_user('sup_author', password='x')
        cls.admin = User.objects.create_user('sup_admin', password='x')
        set_account_tier(cls.admin, 'admin')

    def _kinds(self, user):
        return [r['kind'] for r in supervision.waiting(user)]

    def test_a_promotion_waits_for_an_administrator_and_is_decided_by_the_common_answer(self):
        from wama.common.models import ObjectGrant, PromptSkill
        from wama.common.services.access_requests import request_promotion
        skill = PromptSkill.objects.create(owner=self.author, name='sup-skill', text='x')
        grant = request_promotion(self.author, skill)
        self.assertNotIn('promotion', self._kinds(self.author))
        row = next(r for r in supervision.waiting(self.admin) if r['kind'] == 'promotion')
        self.assertEqual((str(grant.pk), True, WORD), (row['id'], row['decidable'], row['speed']))
        self.assertIn(reverse('common:access_request', args=[grant.pk]), row['inspect_url'])
        # The author cannot decide it ; the administrator refuses it by the registry.
        self.assertFalse(supervision.decide(self.author, 'promotion', grant.pk, True)['done'])
        self.assertTrue(supervision.decide(self.admin, 'promotion', grant.pk, False)['done'])
        grant.refresh_from_db()
        self.assertEqual(ObjectGrant.STATE_REFUSED, grant.state)
        self.assertNotIn('promotion', self._kinds(self.admin))

    def test_an_account_that_waits_is_opened_from_here_and_a_prepared_one_is_not_waiting(self):
        from wama.accounts import moderation
        User = get_user_model()
        came = User.objects.create(username='sup_came', is_active=False)
        prepared = User.objects.create(username='sup_prepared', is_active=False)
        moderation.pending_login(came)                    # the identity was proven, the door closed
        self.assertNotIn('account', self._kinds(self.author))
        rows = [r for r in supervision.waiting(self.admin) if r['kind'] == 'account']
        self.assertEqual([(str(came.pk), True, 'Activer', '')],
                         [(r['id'], r['decidable'], r['accept_label'], r['refuse_label']) for r in rows])
        self.assertFalse(supervision.decide(self.author, 'account', came.pk, True)['done'])
        self.assertFalse(supervision.decide(self.admin, 'account', prepared.pk, True)['done'])
        self.assertFalse(supervision.decide(self.admin, 'account', came.pk, False)['done'])
        came.refresh_from_db()
        self.assertFalse(came.is_active)
        self.assertTrue(supervision.decide(self.admin, 'account', came.pk, True)['done'])
        came.refresh_from_db()
        prepared.refresh_from_db()
        self.assertEqual((True, False), (came.is_active, prepared.is_active))
        self.assertNotIn('account', self._kinds(self.admin))

    def test_the_candidates_of_the_prospection_are_one_line_that_leads_to_their_page(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.filter(is_proposed=True).delete()
        self.assertNotIn('candidate', self._kinds(self.admin))
        for key, said in (('proposed:a', 'new'), ('proposed:b', 'update'), ('proposed:c', 'new')):
            AIModel.objects.create(model_key=key, name=key, is_proposed=True, proposal_kind=said)
        AIModel.objects.create(model_key='sup:kept', name='kept')
        row, = [r for r in supervision.waiting(self.admin) if r['kind'] == 'candidate']
        self.assertEqual(('3 modèles candidats à examiner', '1 mise(s) à jour, 2 nouveauté(s)', False,
                          reverse('model_manager:index') + '?filter=proposed'),
                         (row['label'], row['detail'], row['decidable'], row['inspect_url']))
        self.assertNotIn('candidate', self._kinds(self.author))

    def test_an_unused_model_is_read_with_its_reasons_and_uninstalled_by_an_administrator(self):
        """`unused_models` (2026-12-06) : a model nothing uses any more waits here ; the developer
        sees it, the administrator decides, and the uninstallation goes by its route."""
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.unused_models import KEPT_KEY, UNUSED_KEY
        AIModel.objects.create(model_key='sup:unused', name='Unused', execution='local',
                               is_downloaded=True, disk_gb=2.5,
                               extra_info={UNUSED_KEY: {'at': '2027-02-01T00:00:00+00:00',
                                                        'last_used': None}})
        self.assertNotIn('unused_model', self._kinds(self.author))
        row, = [r for r in supervision.waiting(self.admin) if r['kind'] == 'unused_model']
        self.assertEqual(('sup:unused', True, 'Désinstaller', 'Garder'),
                         (row['id'], row['decidable'], row['accept_label'], row['refuse_label']))
        self.assertIn('?filter=unused&model=sup:unused', row['inspect_url'])
        self.assertIn('2.5 Go', row['label'])
        self.assertFalse(supervision.decide(self.author, 'unused_model', 'sup:unused', True)['done'])
        path = 'wama.model_manager.services.unused_models'
        with mock.patch(f'{path}._cheap_blockers', return_value=[]),                 mock.patch('wama.model_manager.services.model_installer.uninstall_model',
                           return_value={'ok': True, 'freed_gb': 2.5}) as uninstall:
            report = supervision.decide(self.admin, 'unused_model', 'sup:unused', True)
        self.assertTrue(report['done'], report)
        uninstall.assert_called_once_with('sup:unused', via='unused_models')
        self.assertNotIn(UNUSED_KEY, AIModel.objects.get(model_key='sup:unused').extra_info)
        # Kept : no uninstallation, and the refusal is remembered.
        AIModel.objects.filter(model_key='sup:unused').update(
            extra_info={UNUSED_KEY: {'at': '2027-02-01T00:00:00+00:00'}})
        self.assertTrue(supervision.decide(self.admin, 'unused_model', 'sup:unused', False)['done'])
        info = AIModel.objects.get(model_key='sup:unused').extra_info
        self.assertEqual((False, 'sup_admin'), (UNUSED_KEY in info, info[KEPT_KEY]['by']))

    def test_an_unused_library_is_removed_by_its_route_and_an_unused_environment_is_only_signalled(self):
        """`unused_libraries` (2026-12-08): a library nothing needs in an environment waits here ;
        the developer sees it, the administrator removes it (the library route, as a task) or keeps
        it. An environment no model runs in any more is a line without a gesture."""
        from django.core.cache import cache

        from wama.common.models import Library
        from wama.model_manager.services.unused_libraries import (KEPT_KEY, UNUSED_ENVIRONMENTS_CACHE,
                                                                  UNUSED_KEY)
        Library.objects.create(key='sup-lib', name='Sup lib', pip_spec='sup-lib==2.0',
                               extra_info={UNUSED_KEY: {'main': {'at': '2027-02-01T00:00:00+00:00',
                                                                 'version': '2.0'}}})
        self.assertNotIn('unused_library', self._kinds(self.author))
        row, = [r for r in supervision.waiting(self.admin) if r['kind'] == 'unused_library']
        self.assertEqual(('sup-lib@main', True, 'Retirer', 'Garder'),
                         (row['id'], row['decidable'], row['accept_label'], row['refuse_label']))
        self.assertIn('« main »', row['label'])
        self.assertFalse(supervision.decide(self.author, 'unused_library', 'sup-lib@main', True)['done'])
        path = 'wama.model_manager.services'
        with mock.patch(f'{path}.unused_libraries.blockers_of', return_value=[]), \
                mock.patch(f'{path}.model_installer.request_library_action',
                           return_value={'ok': True, 'started': True, 'task_id': 't'}) as action:
            report = supervision.decide(self.admin, 'unused_library', 'sup-lib@main', True)
        self.assertTrue(report['done'], report)
        action.assert_called_once_with('sup-lib', 'uninstall', user=self.admin, via='unused_libraries',
                                       environment='main')
        self.assertNotIn(UNUSED_KEY, Library.objects.get(key='sup-lib').extra_info)
        Library.objects.filter(key='sup-lib').update(
            extra_info={UNUSED_KEY: {'main': {'at': '2027-02-01T00:00:00+00:00'}}})
        self.assertTrue(supervision.decide(self.admin, 'unused_library', 'sup-lib@main', False)['done'])
        info = Library.objects.get(key='sup-lib').extra_info
        self.assertEqual((False, 'sup_admin'), (UNUSED_KEY in info, info[KEPT_KEY]['main']['by']))
        # The environment: read, never decided here.
        self.addCleanup(cache.delete, UNUSED_ENVIRONMENTS_CACHE)
        cache.set(UNUSED_ENVIRONMENTS_CACHE, {'environments': ['flux'], 'at': '2027-02-01'})
        row, = [r for r in supervision.waiting(self.admin) if r['kind'] == 'unused_environment']
        self.assertEqual(('flux', False), (row['id'], row['decidable']))
        self.assertFalse(supervision.decide(self.admin, 'unused_environment', 'flux', True)['done'])

    def test_a_library_update_is_applied_only_when_it_enters_alone(self):
        """`library_updates` (2026-12-08): a release PyPI publishes, simulated the night before, waits
        here ; the administrator applies the one that moves nothing, the others say why and can only
        be IGNORED (`can_accept`, review of 2026-12-08 — otherwise they came back every week)."""
        from wama.common.models import Library
        from wama.model_manager.services.library_updates import CLEAN, IGNORED_KEY, MOVES, UPDATE_KEY
        mark = {'from': '1.0', 'to': '1.2', 'at': '2027-02-01T00:00:00+00:00', 'note': 'n'}
        Library.objects.create(key='up-lib', name='Up lib', pip_spec='up-lib==1.0',
                               extra_info={UPDATE_KEY: {'main': {**mark, 'verdict': CLEAN}}})
        Library.objects.create(key='stuck-lib', name='Stuck lib', pip_spec='stuck-lib==1.0',
                               extra_info={UPDATE_KEY: {'main': {**mark, 'verdict': MOVES}}})
        self.assertNotIn('library_update', self._kinds(self.author))
        rows = {r['id']: r for r in supervision.waiting(self.admin) if r['kind'] == 'library_update'}
        self.assertEqual({'up-lib@main': (True, True), 'stuck-lib@main': (True, False)},
                         {k: (r['decidable'], r['can_accept']) for k, r in rows.items()})
        self.assertEqual(('Mettre à jour', 'Ignorer cette version'),
                         (rows['up-lib@main']['accept_label'], rows['up-lib@main']['refuse_label']))
        self.assertTrue(rows['stuck-lib@main']['inspect_url'].endswith('?library=stuck-lib'))
        self.assertFalse(supervision.decide(self.author, 'library_update', 'up-lib@main', True)['done'])
        refused = supervision.decide(self.admin, 'library_update', 'stuck-lib@main', True)
        # Refused by the registry before the gesture runs, saying why (its note).
        self.assertFalse(refused['done'])
        self.assertIn("ne s'accepte pas en l'état : n", refused['reason'])
        self.assertTrue(supervision.decide(self.admin, 'library_update', 'stuck-lib@main', False)['done'])
        self.assertEqual('1.2', Library.objects.get(key='stuck-lib').extra_info[IGNORED_KEY]['main']['version'])
        from django.template.loader import render_to_string
        html = render_to_string('common/_supervision.html', {'waiting': list(rows.values())})
        self.assertEqual((1, 2), (html.count('data-supervision-accept="1"'),
                                  html.count('data-supervision-accept="0"')),
                         'one « Mettre à jour » button (the clean update), two « Ignorer »')

    def test_the_memories_of_an_account_are_one_line_that_leads_to_their_page(self):
        from wama.common.models import MemoryItem
        for text in ('un', 'deux'):
            MemoryItem.objects.create(kind=MemoryItem.KIND_SEMANTIC, provenance='test', content=text,
                                      content_hash=text, subject='s', user=self.author,
                                      visibility=MemoryItem.VIS_PRIVATE)
        row = next(r for r in supervision.waiting(self.author) if r['kind'] == 'memory')
        self.assertEqual(('2 souvenirs à valider', False, reverse('common:memories')),
                         (row['label'], row['decidable'], row['inspect_url']))
        self.assertNotIn('memory', self._kinds(self.admin), 'the private memory of another account')

    def test_a_role_output_is_seen_with_its_command_and_only_the_latest_of_a_subject(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            def write(name, **data):
                (Path(folder) / name).write_text(json.dumps(
                    {'status': 'PENDING_HUMAN_VALIDATION', **data}), encoding='utf-8')
            write('codegen_app_01_step_2026-10-01_10-00.json', role='codegen')
            write('codegen_app_01_step_2026-10-02_10-00.json', role='codegen')
            write('task_fix_2026-10-03_10-00.json', role='task', mode='write')
            write('task_read_2026-10-03_11-00.json', role='task', mode='read')
            write('codegen_app_02_step_2026-10-01_10-00.json', role='codegen', status='APPLIED')
            # 2026-12-03 : written for a REAL app, or for a hole already filled — its command
            # would refuse it, so nothing waits for a decision any more.
            write('codegen_real_step_2026-10-01_10-00.json', role='codegen', app='real')

            def plan(data):
                if data.get('app') == 'real':
                    return {'applicable': False, 'reason': "real n'est pas une app du bac à sable."}
                return {'applicable': True, 'app': 'app_01', 'title': 'Glu de la tâche `step`',
                        'summary': 'remplace le trou de glu de `_step` dans wama/app_01/tasks.py'}

            decided = []
            with mock.patch('wama.common.services.backend_proposals.outputs_dir',
                            return_value=Path(folder)), \
                    mock.patch('wama.common.management.commands.app_sandbox.glue_plan', plan), \
                    mock.patch('wama.common.management.commands.app_sandbox.decide_glue',
                               side_effect=lambda user, name, accept: decided.append(
                                   (name, accept)) or {'done': True}), \
                    mock.patch('wama.common.services.dev_tools.decide_task_output',
                               side_effect=lambda user, name, accept: decided.append(
                                   ('task', name, accept)) or {'done': True}):
                rows = [r for r in supervision.waiting(self.admin)
                        if r['kind'] in ('role_output', 'role_proposal')]
                self.assertEqual([], [r for r in supervision.waiting(self.author)
                                      if r['kind'] in ('role_output', 'role_proposal')],
                                 'developers and administrators')
                report = supervision.decide(self.admin, 'role_proposal',
                                            'codegen_app_01_step_2026-10-02_10-00.json', True)
                terminal = supervision.decide(self.admin, 'role_output',
                                              'task_fix_2026-10-03_10-00.json', True)
                task_report = supervision.decide(self.admin, 'role_proposal',
                                                 'task_fix_2026-10-03_10-00.json', False)
        self.assertEqual({'codegen_app_01_step_2026-10-02_10-00.json', 'task_fix_2026-10-03_10-00.json'},
                         {r['id'] for r in rows})
        details = {r['id']: r for r in rows}
        # 2026-12-03 (decision of Fabien) : a role that DECLARES its gesture is decided here, after
        # inspection, with its own word on the button ; the others stay at the terminal. Since
        # 2026-12-25 the `task` role declares its own (`dev_tools.decide_task_output` — « débloquer »
        # the code changes proposed in WAMA) : no role is left at the terminal alone.
        task = details['task_fix_2026-10-03_10-00.json']
        proposal = details['codegen_app_01_step_2026-10-02_10-00.json']
        for row in (task, proposal):
            self.assertEqual((INSPECT, True, 'Appliquer'),
                             (row['speed'], row['decidable'], row['accept_label']))
        self.assertEqual(reverse('common:role_output', args=[proposal['id']]), proposal['inspect_url'])
        self.assertTrue(report['done'], report)
        self.assertTrue(task_report['done'], task_report)
        self.assertEqual([('codegen_app_01_step_2026-10-02_10-00.json', True),
                          ('task', 'task_fix_2026-10-03_10-00.json', False)], decided)
        self.assertFalse(terminal['done'], 'a proposal decided here is not a terminal output')
        self.assertIn('wama-dev-ai/run_task.py --apply wama-dev-ai/outputs/task_fix_2026-10-03_10-00.json',
                      details['task_fix_2026-10-03_10-00.json']['detail'])
        # What it DOES is said, and the command is complete: the app, never `<app>`.
        glue = details['codegen_app_01_step_2026-10-02_10-00.json']
        self.assertEqual('Glu de la tâche `step`', glue['label'])
        self.assertIn('remplace le trou de glu de `_step` dans wama/app_01/tasks.py', glue['detail'])
        self.assertIn('manage.py app_sandbox glue app_01 wama-dev-ai/outputs/'
                      'codegen_app_01_step_2026-10-02_10-00.json', glue['detail'])
        self.assertNotIn('<app>', glue['detail'])

    def test_every_role_that_applies_says_what_its_command_would_do(self):
        """Read at the declaration of the roles : a role with a command to apply names the reading
        of what that command would do — the supervision never shows a bare file name again."""
        from wama.common.services.dev_tools import ROLES
        from wama.common.supervision import _resolve
        applying = {role: spec for role, spec in ROLES.items() if spec.get('applies')}
        self.assertTrue(applying)
        for role, spec in applying.items():
            with self.subTest(role=role):
                self.assertTrue(callable(_resolve(spec['explains'])))

    def test_a_glue_is_applied_or_turned_down_by_who_develops_its_sandbox_app(self):
        """The gesture behind the button : it writes the glue in the SANDBOX app and marks the
        output — or marks it rejected ; a developer who does not develop that app is refused, and
        a hole already filled is never overwritten."""
        import json
        import tempfile
        from pathlib import Path
        from wama.common.management.commands import app_sandbox
        hole = "def _step(item, ctx):\n    raise NotImplementedError('TROU DE GLU')\n"
        output = {'role': 'codegen', 'status': 'PENDING_HUMAN_VALIDATION', 'app': 'probe_01',
                  'task': 'step_task', 'function': '_step', 'model': 'm',
                  'code': 'def _step(item, ctx):\n    return 1\n'}
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / 'probe_01').mkdir()
            tasks = Path(root) / 'probe_01' / 'tasks.py'
            tasks.write_text(hole, encoding='utf-8')
            for name in ('codegen_a.json', 'codegen_b.json'):
                (Path(root) / name).write_text(json.dumps(output), encoding='utf-8')
            with mock.patch.object(app_sandbox, 'load_registry',
                                   return_value=[{'label': 'probe_01'}]), \
                    mock.patch.object(app_sandbox, 'WAMA_DIR', Path(root)), \
                    mock.patch('wama.common.services.backend_proposals.outputs_dir',
                               return_value=Path(root)):
                stranger = app_sandbox.decide_glue(self.author, 'codegen_a.json', True)
                self.assertEqual(hole, tasks.read_text(encoding='utf-8'))
                turned_down = app_sandbox.decide_glue(self.admin, 'codegen_b.json', False)
                applied = app_sandbox.decide_glue(self.admin, 'codegen_a.json', True)
                again = app_sandbox.decide_glue(self.admin, 'codegen_a.json', True)
                written = tasks.read_text(encoding='utf-8')
                marks = {name: json.loads((Path(root) / name).read_text(encoding='utf-8'))
                         for name in ('codegen_a.json', 'codegen_b.json')}
        self.assertFalse(stranger['done'])
        self.assertIn('seuls ses auteurs, ses collaborateurs et les administrateurs', stranger['reason'])
        self.assertTrue(turned_down['done'])
        self.assertEqual(('REJECTED', self.admin.username),
                         (marks['codegen_b.json']['status'], marks['codegen_b.json']['rejected_by']))
        self.assertTrue(applied['done'], applied)
        self.assertEqual('wama/probe_01/tasks.py::_step', applied['written'])
        self.assertIn('return 1', written)
        self.assertEqual(('APPLIED', self.admin.username),
                         (marks['codegen_a.json']['status'], marks['codegen_a.json']['applied_by']))
        self.assertFalse(again['done'])
        self.assertIn("n'est plus un trou de glu", again['reason'])

    def test_the_inspection_page_shows_what_would_be_written_to_who_may_read_the_queue(self):
        import json
        import tempfile
        from pathlib import Path
        output = {'role': 'codegen', 'status': 'PENDING_HUMAN_VALIDATION', 'app': 'probe_01',
                  'model': 'm', 'code': 'def _step(item, ctx):\n    return "<b>1</b>"\n',
                  'checks': {'warnings': ['brique non appelée']}}
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / 'codegen_a.json').write_text(json.dumps(output), encoding='utf-8')
            with mock.patch('wama.common.services.backend_proposals.outputs_dir',
                            return_value=Path(root)):
                self.client.force_login(self.admin)
                page = self.client.get(reverse('common:role_output', args=['codegen_a.json']))
                missing = self.client.get(reverse('common:role_output', args=['codegen_zz.json']))
                self.client.force_login(self.author)
                refused = self.client.get(reverse('common:role_output', args=['codegen_a.json']))
        self.assertEqual((200, 404, 404),
                         (page.status_code, missing.status_code, refused.status_code))
        body = page.content.decode('utf-8')
        self.assertIn('brique non appelée', body)
        self.assertIn('&lt;b&gt;1&lt;/b&gt;', body, 'the proposed code is shown ESCAPED')
        self.assertIn('probe_01', body)

    def test_the_glue_reading_is_the_guards_of_the_command(self):
        """`glue_plan` refuses what `app_sandbox glue` refuses, with its words, and writes nothing :
        a real app, a hole already filled ; a hole still open says the file and the function."""
        import tempfile
        from pathlib import Path
        from wama.common.management.commands import app_sandbox
        hole = "def _step(item, ctx):\n    raise NotImplementedError('TROU DE GLU')\n"
        output = {'role': 'codegen', 'status': 'PENDING_HUMAN_VALIDATION', 'app': 'probe_01',
                  'task': 'step_task', 'function': '_step', 'model': 'm',
                  'code': 'def _step(item, ctx):\n    return 1\n',
                  'checks': {'warnings': ['brique non appelée']}}
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / 'probe_01').mkdir()
            tasks = Path(root) / 'probe_01' / 'tasks.py'
            tasks.write_text(hole, encoding='utf-8')
            with mock.patch.object(app_sandbox, 'load_registry',
                                   return_value=[{'label': 'probe_01'}]), \
                    mock.patch.object(app_sandbox, 'WAMA_DIR', Path(root)):
                open_hole = app_sandbox.glue_plan(output)
                real = app_sandbox.glue_plan(dict(output, app='reader'))
                self.assertEqual(hole, tasks.read_text(encoding='utf-8'), 'a reading writes nothing')
                tasks.write_text('def _step(item, ctx):\n    return 0\n', encoding='utf-8')
                filled = app_sandbox.glue_plan(output)
        self.assertTrue(open_hole['applicable'], open_hole)
        self.assertIn('`_step` dans wama/probe_01/tasks.py', open_hole['summary'])
        self.assertIn('1 avertissement(s)', open_hole['summary'])
        self.assertEqual((False, "reader n'est pas une app du bac à sable."),
                         (real['applicable'], real['reason']))
        self.assertFalse(filled['applicable'])
        self.assertIn("n'est plus un trou de glu", filled['reason'])


class TheSurfacesReadTheRegistryTest(TestCase):
    """The page section and the assistant's two tools read `supervision` — nothing of their own."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser('sup_page_admin', password='x')
        set_account_tier(cls.admin, 'admin')

    def setUp(self):
        witness = PendingKind('_witness', 'Témoin', 'fa-vial', WORD, f'{__name__}:_two',
                              f'{__name__}:_answer')
        patcher = mock.patch.dict(KINDS, {'_witness': witness}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        served = mock.patch('wama.common.services.process_supervision.served_code', return_value=[])
        served.start()                    # the page reads no real process note
        self.addCleanup(served.stop)

    def test_the_exploitation_page_shows_what_waits_and_its_route_decides(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse('common:operations')).content.decode()
        self.assertIn('data-wama-supervision', page)
        self.assertIn('data-kind="_witness" data-item="7"', page)
        # Decided here : two buttons ; not for this account : none, the row stays readable.
        first, second = page.split('data-item="7"')[1], page.split('data-item="8"')[1]
        self.assertIn('data-supervision-accept="1"', first.split('data-item="8"')[0])
        self.assertNotIn('data-supervision-accept', second.split('</section>')[0])
        url = reverse('common:api_supervision_decide')
        done = self.client.post(url, {'kind': '_witness', 'id': '7', 'accept': '1'})
        self.assertEqual((200, 'granted'), (done.status_code, done.json()['state']))
        self.assertEqual(400, self.client.post(url, {'kind': '_witness', 'id': '8',
                                                     'accept': '1'}).status_code)

    def test_the_assistant_lists_and_decides_through_the_same_registry(self):
        from wama import tool_api
        from wama.tool_api import TOOL_REGISTRY, needs_approval
        told = tool_api.list_pending_decisions(self.admin)
        self.assertEqual((2, ['7', '8']), (told['count'], [r['id'] for r in told['waiting']]))
        self.assertEqual({'kind', 'kind_label', 'id', 'label', 'detail', 'speed', 'speed_label',
                          'decidable', 'accept_label', 'refuse_label', 'inspect_url', 'how', 'by',
                          'since'}, set(told['waiting'][0]))
        # The agreement bears on WHAT the row is ; a client of the API or the MCP needs it as well.
        asked = tool_api.decide_pending(self.admin, '_witness', '7', True)
        self.assertEqual((True, 'Valider « un »'), (asked['awaiting_confirmation'], asked['gesture']))
        self.assertEqual('granted',
                         tool_api.decide_pending(self.admin, '_witness', '7', True, confirm=True)['state'])
        # What would be turned down says so BEFORE an agreement is asked for.
        self.assertIs(False, tool_api.decide_pending(self.admin, '_witness', '8', True)['done'])
        self.assertIn('list_pending_decisions', TOOL_REGISTRY)
        # A decision waits for the user's « oui » : the model never approves it itself.
        self.assertTrue(tool_api.takes_confirm(tool_api.decide_pending))
        self.assertFalse(needs_approval('list_pending_decisions'))

    def test_the_served_script_parses_and_posts_what_the_row_says(self):
        """The script of the section, as SERVED (`staticfiles/`) : it knows no kind — it posts the
        row's `kind`, `id` and the answer to the address the block bears."""
        from pathlib import Path
        from django.conf import settings
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'wama-supervision.js'
        source = Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-supervision.js'
        self.assertEqual(source.read_bytes(), served.read_bytes(), 'the served copy lags')
        ctx = MiniRacer()
        ctx.eval("""
            var posted = null, toasts = [];
            var window = { WamaApp: { csrfToken: function () { return 't'; },
                                      csrfHeaders: function (t, h) { return h; },
                                      toast: function (m) { toasts.push(m); } } };
            function fetch(url, options) { posted = { url: url, body: options.body };
                return { then: function () { return { then: function () { return { catch: function () {} }; } }; } }; }
        """)
        ctx.eval(served.read_text(encoding='utf-8'))
        ctx.eval("""
            var card = { dataset: { kind: 'promotion', item: '12' },
                         querySelectorAll: function () { return []; } };
            window.WamaSupervision._decide({ dataset: { decideUrl: '/decide/' } }, card, false, null);
        """)
        self.assertEqual({'url': '/decide/', 'body': 'kind=promotion&id=12&accept=0'},
                         dict(ctx.eval('posted')))
        # The domain says the rest of its route : the section repeats it, as the queue of its page does.
        ctx.eval("""
            fetch = function () { return { then: function () { return { then: function (told) {
                told({ done: true, next_step: 'trial', human_gesture: 'validate it' });
                return { catch: function () {} }; } }; } }; };
            card.remove = function () {};
            window.WamaSupervision._decide({ dataset: {}, querySelector: function () { return card; } },
                                           card, true, null);
        """)
        self.assertIn('trial → validate it', ctx.eval('toasts[toasts.length - 1]'))
        # What the gesture leaves to know (a code change applied whose tests did not start) is said too.
        ctx.eval("""
            fetch = function () { return { then: function () { return { then: function (told) {
                told({ done: true, note: 'nothing is verified', verification: { error: 'x' } });
                return { catch: function () {} }; } }; } }; };
            window.WamaSupervision._decide({ dataset: {}, querySelector: function () { return card; } },
                                           card, true, null);
        """)
        self.assertIn('nothing is verified', ctx.eval('toasts[toasts.length - 1]'))


def _two_running(user):
    from wama.common.services.job_families import line
    return [line('_witness', 1, label='un', status='RUNNING', progress=40)]


class TheStateOfAffairsTest(TestCase):
    """`process_supervision.overview` (ROUTE §10.8, palier S1, 2026-12-10) COMPOSES what the bricks
    already hold — the end notifications, the followed families, the process lines, the served code,
    the decisions — bounded by the account's rights ; the Exploitation page and the assistant's tool
    read it."""

    @classmethod
    def setUpTestData(cls):
        from wama.common.models import Notification
        cls.admin = get_user_model().objects.create_superuser('sup_state_admin', password='x')
        set_account_tier(cls.admin, 'admin')
        cls.user = get_user_model().objects.create_user('sup_state_user', password='x')
        down = ('RuntimeError: albert : Albert API (gemma-4-31b-it) est indisponible pour le moment')
        for who, title, body in (
                (cls.admin, 'Route en échec', f'en échec, tâche job0 — {down}'),
                (cls.admin, 'Rôle en échec', '[backend] REFUS : anatomie non déclarée'),
                (cls.admin, 'Card en échec', 'KeyError: segments'),
                (cls.user, 'Sa card en échec', 'KeyError: x')):
            Notification.objects.create(recipient=who, kind='job_failed', title=title, body=body)
        Notification.objects.create(recipient=cls.admin, kind='job_done', title='Finie')

    def setUp(self):
        from wama.common.services import job_families
        from wama.common.services.job_families import JobFamily
        patcher = mock.patch.dict(job_families._FAMILIES, {'_witness': JobFamily(
            key='_witness', model='auth.User', row=f'{__name__}._two_running', status_tool='',
            status_arg='',
            running=f'{__name__}._two_running')}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        served = mock.patch('wama.common.services.process_supervision.served_code', return_value=[
            {'key': 'gpu', 'label': 'Worker gpu', 'pid': 1, 'started_at': None, 'stale': True,
             'changed': ['wama/common/services/dev_routes.py']}])
        served.start()
        self.addCleanup(served.stop)

    def test_each_failure_carries_its_cause_and_the_gesture_its_class_proposes(self):
        from wama.common.services.process_supervision import failures
        rows = {row['title']: row for row in failures(self.admin)}
        self.assertEqual({'Route en échec', 'Rôle en échec', 'Card en échec'}, set(rows))
        self.assertEqual(('transient', 'route', 'unknown'),
                         tuple(rows[t]['class'] for t in ('Route en échec', 'Rôle en échec',
                                                          'Card en échec')))
        self.assertIn('anatomie non déclarée', rows['Rôle en échec']['cause'])
        self.assertTrue(rows['Route en échec']['advice'].startswith('retenter'))

    def test_a_failure_names_the_files_it_cites_that_changed_since_and_its_job(self):
        """2026-12-26, first trial on code in service : the assistant explained as open a defect fixed five
        hours earlier. The state says which cited files moved since, and gives the job whose log to open."""
        import os

        from wama import tool_api
        from wama.common.models import Notification
        from wama.common.utils.notifications import DEV_JOB_TYPE
        with tempfile.TemporaryDirectory() as folder, override_settings(BASE_DIR=folder):
            for name, age in (('moved', -60), ('still', 3600)):
                path = Path(folder, 'wama', 'demo', f'{name}.py')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('def f(a):\n    a = a or 0\n    return a + 1\n', encoding='utf-8')
                os.utime(path, (time.time() - age,) * 2)
            for name in ('moved', 'still'):
                Notification.objects.create(
                    recipient=self.admin, kind='job_failed', title=name, object_type=DEV_JOB_TYPE, object_id=f'job-{name}',
                    body=f'File "/mnt/d/x/wama/demo/gone.py", line 1, in g\nf()\n'
                         f'File "/mnt/d/x/wama/demo/{name}.py", line 2, in f\nreturn a + 1\n^^^^^\nTypeError: x')
            Notification.objects.create(recipient=self.user, kind='job_failed', title='his',
                                        body='File "/x/wama/demo/moved.py", line 2, in f\nreturn a + 1')
            Notification.objects.create(recipient=self.admin, kind='job_failed', title='rewritten',
                                        body='File "/x/wama/demo/moved.py", line 2, in f\nreturn a.old()')
            rows = {row['title']: row for row in tool_api.get_supervision_state(self.admin)['failures']}
            his = {row['title']: row for row in tool_api.get_supervision_state(self.user)['failures']}['his']
        self.assertIn('  2|     a = a or 0\n→ 3|     return a + 1', rows['moved']['code_now'], 'the fix is under the eyes')
        self.assertIn("n'est plus dans", rows['rewritten']['code_now'])
        self.assertNotIn('code_now', rows['still'])
        self.assertEqual((['wama/demo/moved.py'], False), (his['changed_since'], 'code_now' in his), 'code: administrators')
        self.assertEqual((['wama/demo/moved.py'], 'job-moved'), (rows['moved']['changed_since'], rows['moved']['job_id']))
        self.assertIn('existe encore', rows['moved']['advice'])
        self.assertEqual([], rows['still']['changed_since'])
        self.assertNotIn('existe encore', rows['still']['advice'])
        self.assertNotIn('job_id', rows['Card en échec'], 'the log of a card is not a development job')

    def test_a_failure_whose_gesture_succeeded_since_is_no_longer_to_choose(self):
        """Replayed on 2026-12-26 with the guidance alone : the model still explained the fixed defect. What
        WAMA can tell by itself — the same item, the same tests, the same job once its code changed — it does."""
        import json
        from datetime import timedelta

        from django.utils import timezone

        from wama import tool_api
        from wama.common.models import Notification
        from wama.common.services import process_supervision
        from wama.common.utils.notifications import DEV_JOB_TYPE
        trace = 'File "/x/wama/demo/moved.py", line 2, in f\nreturn a + 1\nTypeError: x'

        def told(minutes, kind, title, object_type, object_id, body=''):
            note = Notification.objects.create(recipient=self.admin, kind=kind, title=title, body=body, app='demo',
                                               object_type=object_type, object_id=object_id)
            Notification.objects.filter(pk=note.pk).update(created_at=timezone.now() - timedelta(minutes=minutes))
        for minutes, kind, item in ((50, 'job_failed', '1'), (40, 'job_done', '1'), (40, 'job_failed', '2'),
                                    (50, 'job_done', '2'), (30, 'job_done', '3'), (40, 'job_failed', '')):
            told(minutes, kind, f'card {item}', 'Card', item)
        with tempfile.TemporaryDirectory() as folder:
            for job, labels in (('t1', ['wama.demo.tests.ATest']), ('t2', ['wama.demo.tests.BTest']), ('t3', ['wama.demo.tests.ATest'])):
                Path(folder, f'{job}.json').write_text(json.dumps(
                    {'tool': 'operation:tests', 'command': ['python', 'manage.py', 'test', *labels, '--keepdb']}), encoding='utf-8')
                told(20 if job == 't3' else 30, 'job_done' if job == 't3' else 'job_failed', f'Tâche « operation:tests » {job}', DEV_JOB_TYPE, job)
            told(30, 'job_failed', 'Tâche « role:task » en échec', DEV_JOB_TYPE, 'r1', trace)
            told(30, 'job_failed', 'Tâche « role:model » en échec', DEV_JOB_TYPE, 'r2', trace)
            told(30, 'job_failed', 'Tâche « role:app » en échec', DEV_JOB_TYPE, 'r5', trace.replace('moved', 'still'))
            told(20, 'job_done', 'Tâche « role:app » terminée', DEV_JOB_TYPE, 'r6')
            told(25, 'job_failed', 'Tâche « role:task » refusée', DEV_JOB_TYPE, 'r3', 'REFUS')
            told(20, 'job_done', 'Tâche « role:task » terminée', DEV_JOB_TYPE, 'r4')
            with mock.patch('wama.common.services.dev_tools.jobs_dir', lambda: Path(folder)), \
                    mock.patch.object(process_supervision, '_changed_since', lambda text, at: ['wama/demo/moved.py'] if text else []):
                state = tool_api.get_supervision_state(self.admin)
        self.assertEqual({'card 1', 'Tâche « operation:tests » t1', 'Tâche « role:task » en échec'},
                         {row['title'] for row in state['overtaken']})
        for title in ('card 2', 'card ', 'Tâche « operation:tests » t2', 'Tâche « role:model » en échec', 'Tâche « role:app » en échec',
                      'Tâche « role:task » refusée'):
            self.assertIn(title, [row['title'] for row in state['failures']], 'still open')

    def test_a_told_failure_proposes_the_gesture_of_its_class_on_every_surface(self):
        from wama.common.models import Notification
        from wama.common.services.job_follow_ups import notice_text
        told = notice_text(Notification.objects.get(title='Rôle en échec'))
        self.assertIn('→ Échec défaut de route : corriger', told)
        self.assertNotIn('→', notice_text(Notification.objects.get(title='Finie')))

    def test_the_signatures_wama_already_writes_sign_the_class(self):
        """A step of a route that refuses is a route defect ; a request turned down (`[task]`), an
        account without a development model, the GPU room : not. A card the graphics card held back is
        in passing too (2026-12-28) ; a model bigger than the whole card is not."""
        from wama.common.services import resource_governor as gov
        from wama.common.services.process_supervision import WAIT_CUT_TEXT, failure_class
        from wama.common.utils.task_skeleton import _never_fits_message
        with mock.patch.object(gov, 'total_vram_gb', return_value=24.0), \
                mock.patch.object(gov, 'card_ceiling_gb', return_value=10.5):
            held, too_big = _never_fits_message(15.5), _never_fits_message(32.0)
        self.assertEqual(['transient', 'transient', 'unknown'],
                         [failure_class(text) for text in (held, f'{WAIT_CUT_TEXT} après 3 essais', too_big)])
        self.assertNotIn('jamais', held)
        self.assertEqual(['route', 'unknown', 'unknown', 'transient', 'unknown'],
                         [failure_class(text) for text in (
                             "[manifest-gen app:imager] corps de backend non généré (marche B)",
                             "[task] REFUS : chemin hors du dépôt",
                             "rôle « model » refusé : Aucun modèle de niveau développement disponible",
                             '[gpu] REFUS : 3.1 Go libres < 9.0 Go requis',
                             'list index out of range')])

    def test_an_account_reads_its_failures_and_decisions_and_only_an_administrator_the_rest(self):
        from wama.common.services.process_supervision import overview
        mine = overview(self.user)
        self.assertEqual(['Sa card en échec'], [row['title'] for row in mine['failures']])
        self.assertEqual((['_witness'], []), ([row['family'] for row in mine['running']],
                                              mine['served']))
        full = overview(self.admin)
        self.assertEqual('gpu', full['served'][0]['key'])
        self.assertIn('_witness', [row['family'] for row in full['running']])
        self.assertEqual([], overview(self.admin, with_running=False)['running'])

    def test_each_account_sees_the_open_process_lines_of_what_it_may_see(self):
        from wama.common.models import ProcessRun
        from wama.common.services.process_supervision import running
        for pk in ('1', '2'):
            ProcessRun.objects.create(app='transcriber', object_type='Transcript', object_id=pk,
                                      node_id='main', process_key=f'diarize{pk}', status='RUNNING')
        visible = {('transcriber.Transcript', '1')}
        with mock.patch('wama.common.services.global_queue.visible_items',
                        side_effect=lambda viewer, keys: visible & set(keys)):
            mine = [row['label'] for row in running(self.user) if row['family'] == 'process']
            every = [row['label'] for row in running(self.admin) if row['family'] == 'process']
        self.assertEqual(['transcriber · diarize1'], mine)
        self.assertEqual({'transcriber · diarize1', 'transcriber · diarize2'}, set(every))

    def test_the_exploitation_page_and_the_assistant_read_the_same_state(self):
        from wama import tool_api
        self.client.force_login(self.admin)
        page = self.client.get(reverse('common:operations')).content.decode()
        self.assertIn('anatomie non déclarée', page)
        self.assertIn('défaut de route', page)
        self.assertIn('Worker gpu', page)
        told = tool_api.get_supervision_state(self.admin)
        # 2026-12-24 : through the door of the assistant, its dates leave WRITTEN — left as objects, three
        # turns of a Discord thread fell on them (« Object of type datetime is not JSON serializable »).
        import json
        json.dumps(tool_api.execute_tool('get_supervision_state', {}, self.admin, model_call=True))
        self.assertEqual({'transient', 'route', 'unknown'}, {f['class'] for f in told['failures']})
        self.assertEqual([('gpu', True)], [(row['key'], row['stale']) for row in told['served']])
        self.assertEqual([], tool_api.get_supervision_state(self.user)['served'])
        # The next step names tools that exist, to the only accounts that may call them.
        import re
        named = set(re.findall(r'dev_\w+', told['next_step']))
        self.assertEqual({'dev_job_status', 'dev_read_log', 'dev_read_code'}, named)
        from wama.common.services import dev_inspect, dev_tools
        self.assertTrue(all(hasattr(dev_tools, name) or hasattr(dev_inspect, name) for name in named))
        self.assertNotIn('next_step', tool_api.get_supervision_state(self.user))
        self.assertIn('get_supervision_state', tool_api.TOOL_REGISTRY)
        self.assertFalse(tool_api.needs_approval('get_supervision_state'))


@skipUnless(Path('/proc/self/stat').exists(), 'the start of a process is read in /proc')
class TheServedCodeTest(SimpleTestCase):
    """A SERVICE notes the code it loaded, under the key control_service relaunches ; one whose code
    changed on the disk since is named to relaunch. A process is known by its start as the kernel
    says it — it survives an exec (Celery --detach) and tells a reused pid apart."""

    def setUp(self):
        import tempfile
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, self.dir, True)
        for name, value in (('_served_dir', self.dir),
                            ('_changed_code', {'wama/common/views.py': time.time() + 60}),
                            ('service_key', 'gpu')):
            patcher = mock.patch(f'wama.common.services.process_supervision.{name}',
                                 return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch('wama.common.utils.service_supervision.processes_overview',
                             return_value=[{'key': 'gpu', 'label': 'Worker gpu'}])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_living_service_whose_code_changed_since_is_stale_and_a_dead_note_is_ignored(self):
        import json
        import os
        from wama.common.services import process_supervision as ps
        ps.note_started(argv=['celery'], pid=os.getpid())
        dead = self.dir / 'gpu.1.json'
        dead.write_text(json.dumps({'key': 'gpu', 'pid': os.getppid(), 'ticks': -1,
                                    'started_at': 0}))           # its pid now carries another process
        rows = ps._served_rows()
        self.assertEqual([('gpu', 'Worker gpu', os.getpid(), True, ['wama/common/views.py'])],
                         [(r['key'], r['label'], r['pid'], r['stale'], r['changed']) for r in rows])
        self.assertTrue(dead.exists(), 'reading removes nothing')
        ps.note_started(argv=['celery'], pid=os.getpid())
        self.assertFalse(dead.exists(), 'a service start removes the notes of dead processes')
        with mock.patch.object(ps, '_changed_code', return_value={}):
            self.assertEqual([False], [r['stale'] for r in ps._served_rows()])

    def test_a_command_is_not_a_service(self):
        from wama.common.services import process_supervision as ps
        with mock.patch.object(ps, 'service_key', return_value=''):
            ps.note_started(argv=['manage.py', 'shell'])
        self.assertEqual([], list(self.dir.glob('*.json')))


class ServiceKeyTest(SimpleTestCase):
    """The key of the service a process IS, read in its command line as the process sees it (after
    an exec : `…/celery/__main__.py`) and checked against the lists of `scripts/wama_services.sh`."""

    def test_each_service_is_known_by_the_key_control_service_takes(self):
        from wama.common.services.process_supervision import service_key
        from wama.common.utils import service_supervision as ss
        main = '/venv/lib/python3.12/site-packages/celery/__main__.py'
        with mock.patch.object(ss, 'process_environment', return_value='transformers'), \
                mock.patch.object(ss, 'environment_service', side_effect=lambda e: f'environment_{e}'):
            found = [service_key(argv) for argv in (
                [main, '-A', 'wama', 'worker', '--pool=solo', '--queues=gpu', '--hostname=gpu@%h'],
                [main, '-A', 'wama', 'beat'],
                ['manage.py', 'run_mcp_server', '--surface', 'dev'],
                ['manage.py', 'run_mcp_server', '--surface', 'wama'],
                ['manage.py', 'run_gateway', 'discord'],
                ['/venv/bin/gunicorn', 'wama.wsgi:application'],
                ['/venv/lib/python3.12/site-packages/uvicorn/__main__.py',
                 'wama.common.environment_service.service:app', '--port', '8011'],
                ['manage.py', 'shell'])]
        self.assertEqual(['gpu', 'beat', 'wama_mcp_dev', 'wama_mcp', 'gateway_discord', ss.WEB,
                          'environment_transformers', ''], found)

    def test_what_a_service_does_not_load_does_not_make_it_stale(self):
        from wama.common.services.process_supervision import _NOT_SERVED
        self.assertEqual([False, True, True, True, True], [bool(_NOT_SERVED.search(name)) for name in (
            'wama/common/views.py', 'wama/common/tests/tests_x.py', 'wama/reader/tests.py',
            'wama/reader/migrations/0007_x.py', 'wama-dev-ai/run_backend.py')])
