"""
The binders (`WAMA_COLLABORATION §4.9`, 2026-12-24) : a binder FILES, it never moves nor deletes what it
holds ; SHARING it shares what it holds (step 3, 2026-12-26). Checked on every queue surface and every shareable registry, by declaration — no app is
named here.
"""
import json

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.urls import reverse

from wama.common.models import Binder, BinderEntry
from wama.common.services import binders
from wama.common.utils.batch_common import batch_model_for_app
from wama.common.utils.preview_registry import PreviewRegistry


def queue_surfaces() -> list:
    """The queues whose tables exist here (a sandbox twin may not be migrated)."""
    tables = set(connection.introspection.table_names())
    return [s for s in PreviewRegistry.list_registered()
            if batch_model_for_app(s) is not None
            and {PreviewRegistry.get_model(s)._meta.db_table,
                 batch_model_for_app(s)._meta.db_table} <= tables]


class BinderTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.me = User.objects.create_user('wama_binder_me', password='x')
        cls.other = User.objects.create_user('wama_binder_other', password='x')

    def _refused(self, status, call, *args, **kwargs):
        with self.assertRaises(binders.BinderRefused) as caught:
            call(*args, **kwargs)
        self.assertEqual(status, caught.exception.status)

    def test_a_card_and_a_batch_of_every_queue_are_filed_and_taken_out_untouched(self):
        """The link alone is written : the element keeps its row and its owner, a second filing adds
        nothing, taking it out or deleting the binder leaves it where it lives."""
        surfaces = queue_surfaces()
        self.assertGreater(len(surfaces), 5)
        for surface in surfaces:
            with self.subTest(surface=surface):
                card = PreviewRegistry.get_model(surface).objects.create(user=self.me)
                batch = batch_model_for_app(surface).objects.create(user=self.me)
                box = binders.create(self.me, f'box {surface}')
                coords = [(surface, 'element', card.pk), (surface, 'lot', batch.pk)]
                self.assertEqual({'added': 2, 'already': 0, 'shared': ''}, binders.file(self.me, box.pk, coords))
                self.assertEqual({'added': 0, 'already': 2, 'shared': ''}, binders.file(self.me, box.pk, coords))
                groups = binders.contents(self.me, box.pk)
                self.assertEqual([surface], [g['family'] for g in groups])
                self.assertEqual({('element', str(card.pk)), ('lot', str(batch.pk))},
                                 {(i['nature'], i['element_id']) for i in groups[0]['items']})
                state = binders.queue_state(self.me, surface)
                self.assertEqual([box.pk], state['items'][str(card.pk)])
                self.assertEqual([box.pk], state['batches'][str(batch.pk)])
                self.assertEqual({'removed': 1, 'still_shared': []}, binders.unfile(self.me, box.pk, coords[:1]))
                binders.delete(self.me, box.pk)
                card.refresh_from_db()
                batch.refresh_from_db()
                self.assertEqual(self.me.pk, card.user_id)

    def test_what_can_be_filed_comes_from_the_registries_and_the_queues(self):
        from wama.common.services.sharing import instance_registries
        for key in instance_registries():
            with self.subTest(registry=key):         # a binder is nested by `move`, never filed
                self.assertEqual(key != binders.BINDERS, binders.filing_family(key) is not None)
        for surface in PreviewRegistry.list_registered():
            with self.subTest(surface=surface):
                self.assertEqual(batch_model_for_app(surface) is not None,
                                 binders.filing_family(surface) is not None)
        self.assertIsNone(binders.filing_family('no_such_family'))

    def test_filing_never_opens_what_the_account_does_not_see(self):
        """An element of someone else is refused, the whole request with it ; a link written before the
        element left the account's sight shows nothing."""
        surface = queue_surfaces()[0]
        model = PreviewRegistry.get_model(surface)
        mine, theirs = (model.objects.create(user=u) for u in (self.me, self.other))
        box = binders.create(self.me, 'box')
        self._refused(404, binders.file, self.me, box.pk,
                      [(surface, 'element', mine.pk), (surface, 'element', theirs.pk)])
        self.assertFalse(box.entries.exists())
        BinderEntry.objects.create(binder=box, family=surface, element_id=str(theirs.pk))
        self.assertEqual([], binders.contents(self.me, box.pk))
        self.assertEqual([0], [b['count'] for b in binders.tree(self.me)])
        self.assertFalse(model.objects.visible_to(self.me).filter(pk=theirs.pk).exists()
                         if hasattr(model.objects, 'visible_to') else False)

    def test_a_binder_is_only_its_owners(self):
        box = binders.create(self.me, 'box')
        for call in (binders.contents, binders.delete, binders.update, binders.move):
            self._refused(404, call, self.other, box.pk)
        self.assertEqual([], binders.tree(self.other))
        guest = User.objects.create_user('anonymous')
        self._refused(403, binders.create, guest, 'box')

    def test_every_page_that_shares_a_registry_row_also_files_it(self):
        """What the assistant can file, the page can : wherever a page or a brick writes the « Partager… » of a
        registry row, it writes « Classer dans… » too. Read in the sources — a new page is seen at once."""
        from django.conf import settings
        from pathlib import Path
        found = {}
        for root in ('wama', 'wama_lab', 'wama_data'):
            for suffix in ('html', 'js'):
                for path in (Path(settings.BASE_DIR) / root).rglob(f'*.{suffix}'):
                    text = path.read_text(encoding='utf-8', errors='ignore')
                    if 'data-wama-share="' in text and '<button' in text:
                        found[path.name] = 'data-binder-file="' in text or '_filing_button.html' in text
        self.assertGreaterEqual(len(found), 3, found)
        self.assertEqual([], [name for name, files in found.items() if not files])

    def test_an_element_of_the_code_is_filed_by_its_key_from_its_page(self):
        self.client.force_login(self.me)
        page = self.client.get(reverse('common:datasets_catalog')).content.decode()
        filed = page.split('data-binder-file="datasets" data-pk="')
        self.assertGreater(len(filed), 1, 'no system dataset can be filed from the page')
        box = binders.create(self.me, 'box')
        self.assertEqual(1, binders.file(self.me, box.pk, [('datasets', 'element', filed[1].split('"')[0])])['added'])

    def test_a_filed_card_shows_its_real_name_and_the_cost_does_not_grow(self):
        """The name is the one of the origin, not of the file on disk ; more cards, no more queries."""
        from django.test.utils import CaptureQueriesContext
        from wama.common.models import InputProvenance
        from wama.common.services.batch_identity import _source_field, _spec_of
        surface, model, field = next(
            (s, m, f) for s in queue_surfaces() for m in [PreviewRegistry.get_model(s)]
            for f in [_source_field(m(), _spec_of(m)[1].get('source_file'))] if f)
        box = binders.create(self.me, 'box')

        def add(name):
            card = model.objects.create(user=self.me, **{field: 'x/disk_ab12.wav'})
            InputProvenance.objects.create(app=model._meta.app_label, object_type=model.__name__,
                                           object_id=card.pk, field=field, original_name=name,
                                           kind='upload', user=self.me)
            binders.file(self.me, box.pk, [(surface, 'element', card.pk)])

        def read():
            with CaptureQueriesContext(connection, ) as spent:
                names = [i['label'] for g in binders.contents(self.me, box.pk) for i in g['items']]
            return names, len(spent)
        add('Entretien.wav')
        read()
        names, first = read()
        self.assertEqual(['Entretien.wav'], names)
        for number in range(4):
            add(f'Suite {number}.wav')
        self.assertEqual(first, read()[1])

    def test_a_request_beyond_the_bound_is_refused_not_cut(self):
        from wama.common import binder_views
        self.client.force_login(self.me)
        box = binders.create(self.me, 'box')
        many = [['datasets', 'element', str(i)] for i in range(binder_views.MOST + 1)]
        answer = self.client.post(reverse('common:api_binders_act'), json.dumps(
            {'action': 'unfile', 'pk': box.pk, 'elements': many}), content_type='application/json')
        self.assertEqual(400, answer.status_code)
        self.assertIn(str(binder_views.MOST), answer.json()['error'])

    def test_a_deleted_project_or_member_leaves_no_name_behind(self):
        from wama.common.models import Manifest, ProjectMembership
        from wama.common.services import projects
        project = projects.create(self.me, 'Essai')
        ProjectMembership.objects.create(project=project, user=self.other, role='viewer')
        projects.write_manifest(project)
        rows = Manifest.objects.filter(manifest_kind='project', key=project.code)
        with self.captureOnCommitCallbacks(execute=True):
            self.other.delete()
        self.assertEqual([self.me.username], [m['user'] for m in rows.get().body['members']])
        project.delete()
        self.assertFalse(rows.exists())
        # Un manifeste déjà rangé sous ce code n'est pas pris.
        Manifest.objects.create(manifest_kind='project', key='essai', name='autre')
        self.assertEqual('essai-2', projects.create(self.me, 'Essai').code)

    def test_nesting_never_loops_and_a_deleted_binder_raises_its_sub_binders(self):
        top = binders.create(self.me, 'top')
        middle = binders.create(self.me, 'middle', parent=top.pk)
        low = binders.create(self.me, 'low', parent=middle.pk)
        self.assertEqual(['top', 'top › middle', 'top › middle › low'],
                         [b['path'] for b in binders.tree(self.me)])
        for target in (top, middle, low):
            self._refused(400, binders.move, self.me, top.pk, target.pk)
        self._refused(400, binders.file, self.me, top.pk, [(binders.BINDERS, 'element', low.pk)])
        binders.delete(self.me, middle.pk)
        self.assertEqual({'top', 'top › low'}, {b['path'] for b in binders.tree(self.me)})
        binders.move(self.me, low.pk)
        self.assertEqual({'low', 'top'}, {b['path'] for b in binders.tree(self.me)})

    def test_the_filter_of_a_page_wins_over_the_one_that_holds_everywhere(self):
        """D6 (2026-12-17) : two levels, the most specific wins ; it includes the sub-binders and says
        nothing once its binder is gone."""
        here, elsewhere = queue_surfaces()[:2]
        top, page = binders.create(self.me, 'top'), binders.create(self.me, 'page')
        low = binders.create(self.me, 'low', parent=top.pk)
        binders.set_filter(self.me, top.pk)
        self.assertEqual(sorted([top.pk, low.pk]), binders.current_filter(self.me, here)['includes'])
        binders.set_filter(self.me, page.pk, surface=here)
        self.assertEqual((page.pk, 'page'), tuple(binders.current_filter(self.me, here)[k]
                                                  for k in ('binder', 'level')))
        self.assertEqual('everywhere', binders.current_filter(self.me, elsewhere)['level'])
        binders.set_filter(self.me, binders.SHOW_ALL, surface=here)
        self.assertEqual({}, binders.current_filter(self.me, here))
        binders.set_filter(self.me, None, surface=here)
        self.assertEqual(top.pk, binders.current_filter(self.me, here)['binder'])
        binders.delete(self.me, top.pk)
        self.assertEqual({}, binders.current_filter(self.me, here))

    def test_the_page_and_the_tools_play_the_same_gestures(self):
        from wama import tool_api
        surface = queue_surfaces()[0]
        card = PreviewRegistry.get_model(surface).objects.create(user=self.me)
        self.client.force_login(self.me)

        def act(**payload):
            return self.client.post(reverse('common:api_binders_act'), json.dumps(payload),
                                    content_type='application/json')
        born = act(action='create', name='  my   box ', elements=[[surface, 'element', card.pk]]).json()
        self.assertEqual(1, born['added'])
        read = tool_api.read_binder(self.me, born['pk'])
        self.assertEqual(('my box', str(card.pk)),
                         (read['name'], read['groups'][0]['items'][0]['element_id']))
        ticks = self.client.post(reverse('common:api_binders_filed'),
                                 json.dumps({'elements': [[surface, 'element', card.pk]]}),
                                 content_type='application/json').json()
        self.assertEqual([1], [b['filed'] for b in ticks['binders']])
        self.assertContains(self.client.get(reverse('common:binder', args=[born['pk']])), 'my box')
        self.assertContains(self.client.get(reverse('common:binders')), 'my box')
        self.assertEqual(404, self.client.get(reverse('common:binder', args=[born['pk'] + 99])).status_code)
        self.assertEqual({'removed': 1, 'still_shared': []}, tool_api.file_in_binder(
            self.me, born['pk'], surface, [card.pk], remove=True))
        self.assertIn('error', tool_api.manage_my_binder(self.other, 'delete', born['pk']))
        self.assertTrue(tool_api.manage_my_binder(self.me, 'delete', born['pk'])['done'])
        self.assertFalse(Binder.objects.filter(user=self.me).exists())
        self.assertEqual(400, act(action='nothing').status_code)

    def test_a_kind_changes_the_sheet_and_nothing_else(self):
        """Every kind of `binder_kinds`, by declaration : what it attaches to comes from what the account
        sees, a subject out of its sight is refused, and the content of the binder stays."""
        from wama.common.manifests.kinds import get_kind
        from wama.common.services import binder_kinds, projects, user_datasets
        surface = queue_surfaces()[0]
        card = PreviewRegistry.get_model(surface).objects.create(user=self.me)
        projects.create(self.me, 'Essai')
        user_datasets.save(self.me, {'key': 'wama-binder-trial', 'name': 'Trial', 'world': 'data',
                                     'body': {'source': {'type': 'share', 'ref': 'sources/x', 'license': 'mit'},
                                              'subjects': ['driving']}})
        for kind in binder_kinds.KINDS.values():
            with self.subTest(kind=kind.key):
                box = binders.create(self.me, f'box {kind.key}')
                binders.file(self.me, box.pk, [(surface, 'element', card.pk)])
                if kind.subjects is None:
                    self.assertEqual({}, binder_kinds.sheet_of(self.me, binders.set_kind(self.me, box.pk, kind.key)))
                    continue
                get_kind(kind.manifest_kind)
                subject = next(iter(kind.subjects(self.me)))
                self._refused(404, binders.set_kind, self.me, box.pk, kind.key, 'no-such-subject')
                row = binders.set_kind(self.me, box.pk, kind.key, subject)
                sheet = binder_kinds.sheet_of(self.me, row)
                self.assertTrue(sheet['title'] and sheet['rows'])
                self.assertEqual(kind.key, next(b['kind'] for b in binders.tree(self.me) if b['pk'] == box.pk))
                self.client.force_login(self.me)
                self.assertContains(self.client.get(reverse('common:binder', args=[box.pk])), 'data-binder-sheet')
                row.subject = 'gone'
                self.assertIn('missing', binder_kinds.sheet_of(self.me, row))
                self.assertEqual('', binders.set_kind(self.me, box.pk, binder_kinds.FREE, subject).subject)
                self.assertEqual(1, len(binders.contents(self.me, box.pk)[0]['items']))

    def test_a_project_born_from_a_binder_is_private_to_its_author(self):
        """D4 and D5 (2026-12-17) : any account creates one, owns it, is its only member ; its manifest is
        written with it, private, and follows its members. Two projects of one name keep two codes."""
        from wama import tool_api
        from wama.common.models import Manifest, Project, ProjectMembership, user_projects
        from wama.common.services import binder_kinds, projects
        box = binders.create(self.me, 'box')
        done = tool_api.manage_my_binder(self.me, 'kind', box.pk, name='Essai 2026', kind='project')
        self.assertTrue(done.get('done'), done)
        project = Project.objects.get(code='essai-2026')
        self.assertEqual((self.me, self.me, {project.pk}), (project.owner, project.lead, user_projects(self.me)))
        self.assertEqual('essai-2026-2', projects.create(self.other, 'Essai 2026').code)
        kept = Manifest.objects.get(manifest_kind='project', key=project.code)
        self.assertEqual(('private', self.me), (kept.visibility, kept.owner))
        theirs = binders.create(self.other, 'box')
        self._refused(404, binders.set_kind, self.other, theirs.pk, 'project', project.code)
        ProjectMembership.objects.create(project=project, user=self.other, role='viewer')
        project.owner = self.other
        project.save()
        self.assertEqual({self.me.username, self.other.username},
                         {m['user'] for m in projects.write_manifest(project).body['members']})
        sheet = tool_api.read_binder(self.me, box.pk)['sheet']
        self.assertIn(self.other.username, next(r['value'] for r in sheet['rows'] if r['label'] == 'Membres'))
        ProjectMembership.objects.filter(user=self.me).delete()
        box.refresh_from_db()
        self.assertIn('missing', binder_kinds.sheet_of(self.me, box))
        binders.delete(self.me, box.pk)
        self.assertTrue(Project.objects.filter(pk=project.pk).exists())

    def test_a_project_is_offered_directly_and_its_managers_change_its_members(self):
        """2026-12-29 (`decision:place-des-projets`) : a binder is born a project in one gesture. Its owner and its
        leads add members, who are told ; a member only leaves ; the owner and the lead stay, whoever asks."""
        from wama import tool_api
        from wama.common.models import Manifest, Notification, Project, ProjectMembership, user_projects
        from wama.common.services import binder_kinds, projects

        def play(user, **payload):
            self.client.force_login(user)
            return self.client.post(reverse('common:api_project_members'), json.dumps(payload), content_type='application/json')
        me, other = self.me.username, self.other.username
        for key, kind in binder_kinds.KINDS.items():
            if kind.create:
                born = tool_api.manage_my_binder(self.me, 'create', name=f'Born {key}', kind=key)
                self.assertEqual(key, binders.binder_of(self.me, born['id']).kind)
        project = Project.objects.get(name='Born project')
        count = binders.binders_of(self.me).count()
        self._refused(400, binders.create, self.me, 'x', kind='experiment')
        self.assertEqual(count, binders.binders_of(self.me).count(), 'refused, nothing half made')
        code = project.code
        self.assertEqual(404, play(self.other, action='set', project=code, person=other).status_code, 'a stranger')
        asked = play(self.me, action='set', project=code, person=other)
        self.assertEqual((409, set()), (asked.status_code, user_projects(self.other)))
        self.assertIn('verra tout ce qui est partagé', asked.json()['confirm'])
        self.assertTrue(play(self.me, action='set', project=code, person=other, agreed=True).json()['added'])
        self.assertEqual({project.pk}, user_projects(self.other))
        self.assertTrue(Notification.objects.filter(recipient=self.other, kind='project_member').exists())
        named = lambda: {m['user']: m['role'] for m in Manifest.objects.get(manifest_kind='project', key=code).body['members']}  # noqa: E731
        self.assertEqual({me: 'lead', other: 'member'}, named())
        self.assertEqual(403, play(self.other, action='set', project=code, person=other, role='lead').status_code)
        self.assertEqual(403, play(self.other, action='remove', project=code, person=me, agreed=True).status_code)
        for person in (me, 'nobody-here'):
            self.assertIn(play(self.me, action='set', project=code, person=person, role='viewer', agreed=True).status_code, (400, 404))
        self.assertEqual(400, play(self.me, action='set', project=code, person=other, role='king').status_code)
        self.assertIn('pourra ajouter et retirer', play(self.me, action='set', project=code, person=other, role='lead').json()['confirm'])
        self.assertEqual('member', named()[other], 'managing is a right: asked before it is given')
        self.assertTrue(play(self.me, action='set', project=code, person=other, role='lead', agreed=True).json()['changed'])
        self.assertEqual('lead', named()[other])
        self.assertEqual(400, play(self.other, action='remove', project=code, person=me, agreed=True).status_code, 'the owner stays')
        sheet = binder_kinds.sheet_of(self.me, binders.binders_of(self.me).get(kind='project'))
        self.assertEqual([(me, False), (other, True)], [(m['username'], m['can_remove']) for m in sheet['people']['members']])
        page = self.client.get(reverse('common:binders'))
        self.assertEqual(200, page.status_code)
        self.client.force_login(self.me)
        self.assertContains(self.client.get(reverse('common:binder', args=[binders.binders_of(self.me).get(kind='project').pk])), 'data-member-add')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(tool_api.manage_project_member(self.other, code, other, remove=True)['awaiting_confirmation'])
            self.assertTrue(tool_api.manage_project_member(self.other, code, other, remove=True, confirm=True)['left'])
        self.assertEqual(({me: 'lead'}, set()), (named(), user_projects(self.other)))
        self.assertIn('error', tool_api.manage_project_member(self.other, code, me, remove=True))
        self.assertTrue(ProjectMembership.objects.filter(project=project, user=self.me).exists())
        self.assertFalse(projects.can_manage(self.other, project))

    def test_the_rights_on_the_members_hold_at_their_edges(self):
        """Two usernames apart by their case only ; a project of the administration, owned by nobody, or led by
        someone who is not its member ; an address tried gives no name before the project is really opened."""
        from wama.common.models import Project, ProjectMembership
        from wama.common.services import projects
        twin = User.objects.create_user(self.other.username.upper(), password='x')
        project = Project.objects.create(name='Edge', code='wama-binder-edge')
        for person, role in ((self.me, 'lead'), (self.other, 'member'), (twin, 'member')):
            ProjectMembership.objects.create(project=project, user=person, role=role)

        def status(gesture, *args, **more):
            try:
                gesture(*args, **more)
                return 200
            except projects.ProjectRefused as refusal:
                return refusal.status
        self.assertEqual(403, status(projects.remove_member, twin, project.code, self.other.username, agreed=True))
        self.assertTrue(project.memberships.filter(user=self.other).exists())
        self.assertEqual([''] * 2, [m['username'] for m in projects.people(twin, project)['members'] if not m['me']])
        for refused in (status(projects.set_member, self.me, project.code, self.me.username, 'viewer', agreed=True),
                        status(projects.remove_member, self.me, project.code, self.me.username, agreed=True)):
            self.assertEqual(400, refused, 'the last lead stays')
        gone = User.objects.create_user('wama_binder_gone', password='x', is_active=False)
        ProjectMembership.objects.create(project=project, user=gone, role='lead')
        self.assertEqual(400, status(projects.remove_member, self.me, project.code, self.me.username, agreed=True),
                         'an account closed since does not lead')
        self.assertEqual(200, status(projects.set_member, self.me, project.code, gone.username, 'viewer', agreed=True))
        led = Project.objects.create(name='Led', code='wama-binder-led', lead=self.me)
        self.assertEqual(200, status(projects.set_member, self.me, led.code, self.me.username, 'lead', agreed=True))
        self.other.email, self.other.first_name = 'edge@example.org', 'Camille'
        self.other.save()
        with self.assertRaises(projects.ProjectRefused) as asked:
            projects.set_member(self.me, led.code, 'edge@example.org')
        self.assertTrue(asked.exception.confirm)
        self.assertNotIn('Camille', str(asked.exception))

    def test_a_project_says_who_changed_what_and_its_owner_renames_it(self):
        """2026-12-29 : members, roles, name — who, when, what, from the page, the assistant or the administration
        alike. The code never moves ; the binder of the one who renames follows, the others keep the name they gave."""
        from wama import tool_api
        from wama.common.models import CardGesture, Manifest, Project, ProjectMembership
        from wama.common.services import binder_kinds, card_history, projects
        box = binders.create(self.me, 'Essai', kind='project')
        project = Project.objects.get(name='Essai')
        code, me, other = project.code, self.me.username, self.other.username

        def said():
            return [(line['by'], line['said'], line['place']) for line in projects.history(project)['entries']]

        def rename(user, **payload):
            self.client.force_login(user)
            return self.client.post(reverse('common:api_project_update'), json.dumps({'project': code, **payload}),
                                    content_type='application/json')
        self.assertEqual([(me, 'a créé le projet « Essai »', '')], said())
        projects.set_member(self.me, code, other, agreed=True)
        projects.set_member(self.me, code, other, 'viewer')
        projects.set_member(self.me, code, other, 'viewer')
        self.assertEqual([(me, f'a changé le rôle de {other} : membre → lecture seule', ''),
                          (me, f'a ajouté {other} (membre)', '')], said()[:2], 'nothing changed, nothing written')
        theirs = binders.create(self.other, 'Essai')
        binders.set_kind(self.other, theirs.pk, 'project', code)
        self.assertEqual(403, rename(self.other, name='Pris').status_code)
        projects.set_member(self.me, code, other, 'lead', agreed=True)
        self.assertEqual((True, 403), (projects.can_manage(self.other, project), rename(self.other, name='Pris').status_code),
                         'managing the members is not owning the name')
        self.assertEqual(404, rename(User.objects.create_user('wama_binder_stranger', password='x'), name='Pris').status_code)
        for refused in ('   ', 'x' * 121):
            self.assertEqual(400, rename(self.me, name=refused).status_code)
        self.assertTrue(rename(self.me, name='  Essai   2027 ', description='Une étude').json()['changed'])
        self.assertFalse(rename(self.me, name='Essai 2027').json()['changed'])
        self.assertEqual([(me, 'a changé la description', ''), (me, 'a renommé le projet : « Essai » → « Essai 2027 »', '')], said()[:2])
        project.refresh_from_db()
        self.assertEqual(('Essai 2027', 'Une étude', code), (project.name, project.description, project.code))
        self.assertEqual('Essai 2027', Manifest.objects.get(manifest_kind='project', key=code).name)
        box.refresh_from_db()
        theirs.refresh_from_db()
        self.assertEqual(('Essai 2027', 'Essai'), (box.name, theirs.name))
        self.assertTrue(tool_api.update_project(self.me, code, name='Essai 2028')['changed'])
        self.assertEqual('Une étude', Project.objects.get(code=code).description, 'an empty argument changes nothing')
        self.assertEqual(card_history.PLACES['assistant'], said()[0][2])
        self.assertIn('error', tool_api.update_project(self.other, code, name='Pris'))
        # What each one is shown : the form to whoever may, the history to every member, the assistant included.
        for user, held in ((self.me, box), (self.other, theirs)):
            self.client.force_login(user)
            page = self.client.get(reverse('common:binder', args=[held.pk]))
            self.assertContains(page, 'data-project-history')
            (self.assertContains if user == self.me else self.assertNotContains)(page, 'data-project-form')
            self.assertEqual(said()[0][1], tool_api.read_binder(user, held.pk)['sheet']['history']['entries'][0]['said'])
        with self.captureOnCommitCallbacks(execute=True):
            projects.remove_member(self.other, code, other, agreed=True)
        self.assertEqual((other, 'a quitté le projet', ''), said()[0])
        # The administration writes the same lines.
        boss = User.objects.create_superuser('wama_binder_boss', password='x')
        self.client.force_login(boss)
        row = ProjectMembership.objects.get(project=project)
        done = self.client.post(reverse('admin:common_project_change', args=[project.pk]), {
            'code': code, 'name': 'Essai 2028', 'description': 'Une étude', 'owner': self.me.pk, 'lead': boss.pk,
            'memberships-TOTAL_FORMS': 2, 'memberships-INITIAL_FORMS': 1, 'memberships-0-id': row.pk,
            'memberships-0-project': project.pk, 'memberships-0-user': self.me.pk, 'memberships-0-role': 'lead',
            'memberships-1-project': project.pk, 'memberships-1-user': self.other.pk, 'memberships-1-role': 'partner'})
        self.assertEqual(302, done.status_code)
        self.assertEqual({(boss.username, f'a ajouté {other} (partenaire)', 'Administration'),
                          (boss.username, f'a changé le responsable : {me} → {boss.username}', 'Administration')}, set(said()[:2]))
        # A closed account leaves no name, its last line says it is gone ; a deleted project, no history.
        with self.captureOnCommitCallbacks(execute=True):
            self.other.delete()
        self.assertNotIn(other, str(projects.history(project)))
        self.assertEqual(("Un compte supprimé", "ne fait plus partie du projet : son compte n'existe plus", ''), said()[0])
        self.assertIn(('Un compte supprimé', 'a quitté le projet', ''), said(), 'who left still left')
        self.assertIn('a ajouté un compte supprimé (partenaire)', [line for _by, line, _place in said()])
        self.assertIn('history', binder_kinds.sheet_of(self.me, box))
        pk = str(project.pk)
        project.delete()
        self.assertFalse(CardGesture.objects.filter(object_type='Project', object_id=pk).exists())

    def test_a_project_of_the_administration_is_renamed_like_any_other(self):
        """Fresh review of 2026-12-29 : a code no manifest admits, a name longer than a binder's, a description kept
        with its CRLF, an owner whose account is closed — none of them blocks the gesture, nor writes a false line."""
        from wama.common.models import OrgUnit, Project, ProjectMembership
        from wama.common.services import projects
        gone = User.objects.create_user('wama_binder_closed', password='x', is_active=False)
        project = Project.objects.create(name='N' * 150, code='wama binder odd', owner=gone, description='Une\r\ndeux')
        for person, role in ((self.me, 'lead'), (self.other, 'viewer')):
            ProjectMembership.objects.create(project=project, user=person, role=role)
        projects.note_changes(project, {}, self.me, 'admin')
        born = [line['said'] for line in projects.history(project)['entries']]
        with self.assertRaises(ValueError):                                 # the premise : no manifest admits this code
            projects.write_manifest(project)
        self.assertEqual({f"a créé le projet « {'N' * 150} »", f'a changé le propriétaire : aucun → {gone.username}',
                          f'a ajouté {self.me.username} (responsable)', f'a ajouté {self.other.username} (lecture seule)'}, set(born))
        same = projects.update(self.me, project.code, name='N' * 150, description='Une\ndeux')
        self.assertFalse(same['changed'])
        self.assertTrue(projects.update(self.me, project.code, description='Une\x00\ntrois')['changed'])
        before = projects.facts(project)                    # the administration posts its textarea back in CRLF
        Project.objects.filter(pk=project.pk).update(description='Une\r\ntrois')
        self.assertEqual(0, projects.note_changes(project, before, self.me, 'admin'))
        self.assertTrue(projects.update(self.me, project.code, name='Court')['changed'])
        self.assertTrue(projects.set_member(self.me, project.code, self.other.username, 'partner')['changed'])
        self.assertFalse(projects.can_edit(self.other, project))
        # An account or a unit that goes leaves its place empty : the history says so, without its name.
        unit = OrgUnit.objects.create(name='Unité témoin', code='WAMA_BINDER_UNIT', unit_type='labo')
        Project.objects.filter(pk=project.pk).update(owner_org=unit)
        with self.captureOnCommitCallbacks(execute=True):
            gone.delete()
            unit.delete()
        self.assertEqual([('Une unité supprimée', "ne porte plus le projet : elle n'existe plus"),
                          ('Un compte supprimé', "n'en est plus le propriétaire : son compte n'existe plus")],
                         [(line['by'], line['said']) for line in projects.history(project)['entries'][:2]])

    def _post(self, user, route, args=(), **payload):
        self.client.force_login(user)
        return self.client.post(reverse(route, args=args), json.dumps(payload), content_type='application/json')

    def _answer(self, user, offer, accept):
        self.client.force_login(user)
        return self.client.post(reverse('common:access_request_answer', args=[offer.pk]), {'accept': accept}).json()['done']

    def _project(self, name, *members):
        """A project of `me` born by its gesture, with these members."""
        from wama.common.models import Project
        from wama.common.services import projects
        binders.create(self.me, name, kind='project')
        project = Project.objects.get(name=name)
        for person in members:
            projects.set_member(self.me, project.code, person.username, agreed=True)
        return project

    def test_the_ownership_of_a_project_passes_to_a_member_who_accepts(self):
        """2026-12-29, decided by Fabien : offered to a MEMBER, by the page or the assistant ; nothing moves before the
        answer, given where every offer is answered ; the former owner stays a lead, whom the new one may change."""
        from wama import tool_api
        from wama.common.models import Manifest, Notification, ObjectGrant
        from wama.common.services import projects
        third = User.objects.create_user('wama_binder_third', password='x')
        project = self._project('Cession', self.other)
        code, me, other = project.code, self.me.username, self.other.username
        box = binders.binders_of(self.me).get(name='Cession')
        ask = lambda user, **more: self._post(user, 'common:api_project_transfer', project=code, **more)       # noqa: E731
        offer = lambda: ObjectGrant.objects.filter(object_type='common.Project', object_id=project.pk).latest('pk')    # noqa: E731
        kinds = lambda user: set(Notification.objects.filter(recipient=user).values_list('kind', flat=True))         # noqa: E731
        self.assertEqual((403, 404, 404, 400), (ask(self.other, person=other).status_code, ask(third, person=other).status_code,
                                                ask(self.me, person=third.username).status_code, ask(self.me, person=me).status_code))
        said = ask(self.me, person=other)
        self.assertEqual(409, said.status_code)
        self.assertIn('en resterez responsable', said.json()['confirm'])
        self.assertFalse(ObjectGrant.objects.filter(object_type='common.Project').exists(), 'read before it is done')
        self.assertEqual(other, ask(self.me, person=other, agreed=True).json()['offered'])
        again = ask(self.me, person=other, agreed=True)
        self.assertEqual((409, None), (again.status_code, again.json().get('confirm')), 'one offer at a time')
        project.refresh_from_db()
        self.assertEqual(self.me, project.owner, 'nothing moves before the answer')
        self.client.force_login(self.me)
        page = self.client.get(reverse('common:binder', args=[box.pk]))
        self.assertContains(page, 'data-project-offer-cancel')
        self.assertNotContains(page, 'data-project-cede')
        # Taken back, refused, then accepted : each one written, each one told.
        self.assertEqual((403, 200, 404), (ask(self.other, cancel=True).status_code, ask(self.me, cancel=True).status_code,
                                           ask(self.me, cancel=True).status_code))
        self.assertFalse(self._answer(self.other, offer(), '1'), 'an offer taken back is not accepted')
        self.assertTrue(tool_api.transfer_project(self.me, code, other)['awaiting_confirmation'])
        self.assertEqual(other, tool_api.transfer_project(self.me, code, other, confirm=True)['offered'])
        self.assertFalse(self._answer(third, offer(), '1'))
        self.assertTrue(self._answer(self.other, offer(), '0'))
        self.assertIn('ownership_returned', kinds(self.me))
        projects.transfer(self.me, code, other, agreed=True)
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse('common:access_request', args=[offer().pk])), 'Ce que cela change')
        self.assertEqual([f'{me} vous propose la propriété de « Cession »'],
                         [row['label'] for row in tool_api.list_pending_decisions(self.other)['waiting'] if str(row['id']) == str(offer().pk)])
        self.assertTrue(self._answer(self.other, offer(), '1'))
        project.refresh_from_db()
        self.assertEqual((self.other, self.other, {me: 'lead', other: 'lead'}),
                         (project.owner, project.lead, dict(project.memberships.values_list('user__username', 'role'))))
        self.assertEqual(self.other, Manifest.objects.get(manifest_kind='project', key=code).owner)
        self.assertEqual((False, True), (projects.can_transfer(self.me, project), projects.can_manage(self.me, project)))
        self.assertTrue(projects.set_member(self.other, code, me, 'viewer')['changed'], 'the new owner decides')
        lines = [(line['by'], line['said']) for line in projects.history(project)['entries']]
        for wanted in ((me, f'a proposé la propriété du projet à {other}'), (me, f'a retiré sa proposition de propriété à {other}'),
                       (other, 'a refusé la propriété du projet'), (other, f'a accepté la propriété du projet, que tenait {me}')):
            self.assertIn(wanted, lines)
        self.assertIn('ownership_offered', kinds(self.other))
        self.assertIn('ownership_taken', kinds(self.me))
        # Protected since the offer, by a program, or its author gone : not taken, and still refused.
        from wama.common.services import protection
        from wama.common.services.protection_context import without_a_person
        boss = User.objects.create_superuser('wama_binder_boss', password='x')
        projects.transfer(boss, code, me, agreed=True)
        protection.set_level(self.other, project, protection.LOCKED)
        self.assertFalse(self._answer(self.me, offer(), '1'), 'an administrator does not give a protected project away')
        projects.cancel_transfer(self.other, code)
        projects.transfer(self.other, code, me, agreed=True)
        with without_a_person():
            self.assertFalse(tool_api.decide_pending(self.me, 'share_offer', str(offer().pk), True, confirm=True)['done'])
        ObjectGrant.objects.filter(pk=offer().pk).update(granted_by=None)
        self.client.force_login(self.me)
        self.assertContains(self.client.get(reverse('common:access_request', args=[offer().pk])), 'Un compte supprimé')
        self.assertEqual((False, True), (self._answer(self.me, offer(), '1'), self._answer(self.me, offer(), '0')))

    def test_an_offer_of_ownership_ends_when_it_no_longer_holds(self):
        """Its person out of the project, its owner changed elsewhere, no answer in time, the project gone : the offer
        closes, silence never accepts — and the other deadlines of the night still pass."""
        from datetime import timedelta

        from django.utils import timezone

        from wama.accounts import limits
        from wama.common.models import Notification, ObjectGrant, Project
        from wama.common.services import projects, protection
        from wama.common.services.card_transfer import answer_deadlines
        other = self.other.username
        state = lambda pk: ObjectGrant.objects.filter(object_type='common.Project', object_id=pk).latest('pk').state   # noqa: E731

        def offered(name):
            project = self._project(name, self.other)
            projects.transfer(self.me, project.code, other, agreed=True)
            return project
        left = offered('Quitté')
        with self.captureOnCommitCallbacks(execute=False):
            projects.remove_member(self.other, left.code, other, agreed=True)
        self.assertFalse(self._answer(self.other, ObjectGrant.objects.latest('pk'), '1'), 'out, even before the offer closes')
        with self.captureOnCommitCallbacks(execute=True):
            projects.set_member(self.me, left.code, other, agreed=True)
            projects.remove_member(self.me, left.code, other, agreed=True)
        self.assertEqual('revoked', state(left.pk))
        moved = offered('Repris')
        before = projects.facts(moved)
        Project.objects.filter(pk=moved.pk).update(owner=None)                     # the administration's form
        projects.note_changes(moved, before, self.me, 'admin')
        self.assertEqual('revoked', state(moved.pk))
        fallen = lambda: Notification.objects.filter(recipient=self.other, title__contains='ne vous est plus proposée').count()   # noqa: E731
        self.assertEqual(1, fallen(), 'the person is told that the offer has fallen')
        # Its author deleted, or an administrator's offer on a project protected since : nothing left to accept.
        author = User.objects.create_user('wama_binder_author', password='x')
        orphan = self._project('Sans auteur', self.other)
        Project.objects.filter(pk=orphan.pk).update(owner=author)
        projects.transfer(author, orphan.code, other, agreed=True)
        with self.captureOnCommitCallbacks(execute=True):
            author.delete()
        self.assertEqual(('revoked', 2), (state(orphan.pk), fallen()))
        boss = User.objects.create_superuser('wama_binder_boss', password='x')
        shut = self._project('Protégé depuis', self.other)
        projects.transfer(boss, shut.code, other, agreed=True)
        protection.set_level(self.me, shut, protection.LOCKED)
        self.assertEqual('offered', state(shut.pk))
        answer_deadlines(timezone.now())
        self.assertEqual(('revoked', 3), (state(shut.pk), fallen()), 'closed by the night, not reminded')
        self.assertIn('ne tenait plus', projects.history(shut)['entries'][0]['said'])
        returned = lambda who: Notification.objects.filter(recipient=who, title__startswith='Votre proposition').count()   # noqa: E731
        self.assertEqual((1, 0), (returned(boss), returned(self.me)), 'who asked learns it ; the owner who changed it does not')
        # Named owner by the form while the offer waited : the person does not read that nothing changes.
        named = offered('Nommé')
        before = projects.facts(named)
        named.owner = self.other
        named.save(update_fields=['owner'])
        projects.note_administration(named, before, boss)
        self.assertEqual(('revoked', 3, 0), (state(named.pk), fallen(), returned(self.me)))
        self.assertEqual([1, 1], [Notification.objects.filter(recipient=who, title__contains='Nommé',
                                                              title__startswith='Un administrateur').count() for who in (self.other, self.me)])
        late = offered('Sans réponse')
        told = lambda kind: Notification.objects.filter(recipient=self.other, kind=kind, title__contains='Sans réponse').count()   # noqa: E731
        after = lambda rule: timezone.now() + timedelta(days=limits.general_rule(rule), minutes=1)            # noqa: E731
        self.assertEqual([1, 0], [answer_deadlines(after(limits.SHARE_REMINDER_DAYS))['reminded'] for _ in range(2)])
        self.assertEqual((1, 'offered'), (told('ownership_reminder'), state(late.pk)))
        done = answer_deadlines(after(limits.SHARE_ANSWER_DAYS))
        self.assertEqual((1, 0), (done['expired'], done['given_back']))
        late.refresh_from_db()
        self.assertEqual(('revoked', self.me, 1), (state(late.pk), late.owner, told('ownership_expired')))
        self.assertIn(other, projects.history(late)['entries'][0]['said'])
        projects.transfer(self.me, late.code, other, agreed=True)
        pk = late.pk
        late.delete()
        self.assertEqual(('revoked', 4), (state(pk), fallen()), 'the project gone, its person is told')

    def test_an_administrator_unblocks_a_project_without_reading_what_it_shares(self):
        """2026-12-29, decided by Fabien : members, roles, ownership of any project — each gesture written as the
        administration's and told to the owner ; what is shared with the project stays closed."""
        from wama import tool_api
        from wama.common.models import Manifest, Notification, ObjectGrant, Project, user_projects
        from wama.common.services import projects, protection
        boss = User.objects.create_superuser('wama_binder_boss', password='x')
        nobody = User.objects.create_user('wama_binder_nobody', password='x')
        project = self._project('Bloqué', self.other)
        code, me, other = project.code, self.me.username, self.other.username
        pages = [reverse('common:projects'), reverse('common:project', args=[project.pk])]
        for user, status in ((self.me, 302), (boss, 200)):
            self.client.force_login(user)
            self.assertEqual([status] * 2, [self.client.get(url).status_code for url in pages])
        page = self.client.get(pages[1])
        for shown in ('data-project-as-admin', 'data-member-add', 'data-project-transfer', 'data-project-history'):
            self.assertContains(page, shown)
        Manifest.objects.create(manifest_kind='dataset', key='wama-binder-hidden', name='Jeu réservé', owner=self.me,
                                visibility='project', scope_project=code, body={})
        self.assertIn('Jeu réservé', str(projects.sheet(self.me, project)))
        self.assertNotIn('Jeu réservé', str(tool_api.read_project(boss, code)), 'the catalogue shows it, not the sheet')
        self.assertNotContains(page, 'data-project-form')
        self.assertEqual(403, self._post(boss, 'common:api_project_members', action='set', project=code, person=boss.username,
                                         role='lead', agreed=True).status_code, 'nobody unblocks a project into their own hands')
        # Already a member, he gives himself neither a role nor the ownership ; the page does not offer it either.
        projects.set_member(self.me, code, boss.username, 'viewer', agreed=True)
        self.assertEqual([403, 403], [
            self._post(boss, 'common:api_project_members', action='set', project=code, person=boss.username, role='lead', agreed=True).status_code,
            self._post(boss, 'common:api_project_transfer', project=code, person=boss.username, agreed=True).status_code])
        seen = projects.people(boss, project)
        self.assertEqual(([other], [False]), ([m['username'] for m in seen['heirs']], [m['can_change'] for m in seen['members'] if m['me']]))
        with self.captureOnCommitCallbacks(execute=True):
            projects.remove_member(self.me, code, boss.username, agreed=True)
        listed = lambda user: {row['key']: row for row in tool_api.read_project(user)['projects']}            # noqa: E731
        self.assertEqual((True, True, {}), (code in listed(boss), code in listed(self.me), listed(nobody)))
        self.assertIn('error', tool_api.read_project(nobody, code))
        self.assertEqual('Bloqué', tool_api.read_project(boss, code)['title'])
        told = lambda: [n.body for n in Notification.objects.filter(recipient=self.me, title__contains='administrateur').order_by('pk')]    # noqa: E731
        self.assertEqual(200, self._post(boss, 'common:api_project_members', action='set', project=code, person=other,
                                         role='viewer').status_code)
        with self.captureOnCommitCallbacks(execute=True):
            tool_api.manage_project_member(boss, code, other, remove=True, confirm=True)
        projects.set_member(boss, code, other, agreed=True)
        self.assertEqual(3, len(told()), 'one message a gesture')
        self.assertIn(f'a changé le rôle de {other}', told()[0])
        self.assertEqual({'Administration'}, {line['place'] for line in projects.history(project)['entries'] if line['by'] == boss.username})
        self.assertNotIn(project.pk, user_projects(boss), 'unblocking opens nothing')
        self.assertEqual(403, self._post(boss, 'common:api_project_update', project=code, name='Pris').status_code)
        # The form of the Django administration, which may change the owner itself : the one before is told as well.
        third = User.objects.create_user('wama_binder_third', password='x')
        for new, count in ((third, 4), (self.me, 5)):
            before = projects.facts(project)
            project.owner = new
            project.save(update_fields=['owner'])
            projects.note_administration(project, before, boss)
            self.assertEqual(count, len(told()))
        self.assertEqual(2, Notification.objects.filter(recipient=third, title__contains='administrateur').count())
        # Without an owner, its designated lead answered for it : replaced, he is told as well.
        led = self._project('Sans propriétaire', self.other)
        Project.objects.filter(pk=led.pk).update(owner=None, lead=self.me)
        led.refresh_from_db()
        before = projects.facts(led)
        led.lead = third
        led.save(update_fields=['lead'])
        projects.note_administration(led, before, boss)
        self.assertEqual([1, 1], [Notification.objects.filter(recipient=who, title__contains='Sans propriétaire',
                                                              title__startswith='Un administrateur').count() for who in (self.me, third)])
        Notification.objects.filter(title__contains='Sans propriétaire').delete()
        # Protected and answered for : its owner alone. Nobody left to answer : the administrator offers it.
        protection.set_level(self.me, project, protection.LOCKED)
        self.assertEqual(403, self._post(boss, 'common:api_project_transfer', project=code, person=other, agreed=True).status_code)
        self.assertEqual(403, self._post(boss, 'common:api_project_members', action='set', project=code, person=nobody.username,
                                         agreed=True).status_code)
        page = self.client.get(pages[1])
        for refused in ('data-member-add', 'data-project-cede'):
            self.assertNotContains(page, refused, msg_prefix='what would be refused is not offered')
        self.assertFalse(listed(boss)[code]['blocked'])
        Project.objects.filter(pk=project.pk).update(owner=None)               # its lead answers for it : the refusal says so
        self.assertIn(f'{me}, qui en répond, peut lever cette protection',
                      self._post(boss, 'common:api_project_transfer', project=code, person=other, agreed=True).json()['error'])
        Project.objects.filter(pk=project.pk).update(owner=self.me)
        User.objects.filter(pk=self.me.pk).update(is_active=False)
        self.assertTrue(listed(boss)[code]['blocked'])
        self.assertTrue(projects.set_member(boss, code, nobody.username, agreed=True)['added'], 'protected, answered for by nobody')
        self.assertIn(f'{me} en restera responsable',
                      self._post(boss, 'common:api_project_transfer', project=code, person=other).json()['confirm'])
        projects.transfer(boss, code, other, agreed=True)
        self.assertTrue(self._answer(self.other, ObjectGrant.objects.latest('pk'), '1'))
        project.refresh_from_db()
        self.assertEqual((self.other, self.other, False), (project.owner, project.lead, listed(boss)[code]['blocked']))

    def test_every_queue_page_carries_the_address_of_its_binders(self):
        """The submenu, the chips and the filter hang on this one attribute, given by the common tag."""
        from wama.common.templatetags.wama_actions import _binders_url
        for surface in queue_surfaces():
            app, _dot, domain = surface.partition('.')
            with self.subTest(surface=surface):
                self.assertIn(f'surface={surface}', _binders_url(app, domain or None))


class BinderSharingTest(TestCase):
    """Sharing a binder shares what it HOLDS, by the common sharing (`services/binder_sharing`)."""

    @classmethod
    def setUpTestData(cls):
        from wama.common.models import Project, ProjectMembership
        cls.me = User.objects.create_user('wama_binder_me', password='x')
        cls.other = User.objects.create_user('wama_binder_other', password='x')
        cls.third = User.objects.create_user('wama_binder_third', password='x')
        cls.project = Project.objects.create(name='Essai', code='wama-binder-trial', owner=cls.me, lead=cls.third)
        for user in (cls.me, cls.other):
            ProjectMembership.objects.create(project=cls.project, user=user, role='viewer')
        cls.surface = queue_surfaces()[0]
        cls.model = PreviewRegistry.get_model(cls.surface)

    def _card(self, owner=None, surface=None, **fields):
        return PreviewRegistry.get_model(surface or self.surface).objects.create(user=owner or self.me, **fields)

    def _box(self, *cards, name='box', parent=None):
        box = binders.create(self.me, name, parent=parent)
        if cards:
            binders.file(self.me, box.pk, [(self.surface, 'element', c.pk) for c in cards])
        return box

    def _share(self, box, person=None, level='read', **more):
        from wama.common.services.sharing import share_with_person
        return share_with_person(self.me, box, Binder, person or self.other, level, surface='binders', **more)

    def _share_project(self, box):
        from wama.common.services.sharing import partager
        return partager(self.me, box, 'project', project_id=self.project.pk)

    def _unshare(self, box, person):
        from wama.common.services.share_removal import request_unshare
        return request_unshare(self.me, box, Binder, persons=[person])

    def _sees(self, user, *rows):
        from wama.common.utils.scoping import listable_by
        return [listable_by(type(r)._default_manager.all(), user).filter(pk=r.pk).exists() for r in rows]

    def _use(self, user, card):
        from wama.common.services.run_outcome import record
        record(card._meta.app_label, card, 'telecharge', user=user)

    def test_a_person_sees_the_content_of_every_queue_and_only_while_it_is_shared(self):
        for surface in queue_surfaces():
            with self.subTest(surface=surface):
                card = self._card(surface=surface)
                batch = batch_model_for_app(surface).objects.create(user=self.me)
                box = self._box(name=f'box {surface}')
                binders.file(self.me, box.pk, [(surface, 'element', card.pk), (surface, 'lot', batch.pk)])
                self.assertEqual([False] * 3, self._sees(self.other, box, card, batch))
                self.assertIn('2 élément', self._share(box)['note'])
                self.assertEqual([True] * 3, self._sees(self.other, box, card, batch))
                self.assertEqual({'element', 'lot'}, {i['nature'] for g in binders.contents(self.other, box.pk)
                                                      for i in g['items']})
                self._unshare(box, self.other)
                self.assertEqual([False] * 3, self._sees(self.other, box, card, batch))

    def test_every_family_of_a_registry_follows_by_its_own_rule(self):
        """An author's line is given — or OFFERED, where its family waits for an answer."""
        from django.apps import apps
        from wama.common.models import ObjectGrant
        from wama.common.services import binder_sharing
        from wama.common.services.sharing import instance_registries
        from wama.common.tests.tests_registry_provenance import _authored_row
        for key, registry in instance_registries().items():
            if key == binders.BINDERS:
                continue
            with self.subTest(registry=key):
                row = _authored_row(apps.get_model(registry.owner_model), registry, self.me)
                box = self._box(name=f'box {key}')
                binders.file(self.me, box.pk, [(key, 'element', row.pk)])
                self._share(box, level='collaborate')       # the widest mode of a pipeline since 2026-12-30
                line = ObjectGrant.objects.get(object_type=row._meta.label, object_id=row.pk, beneficiary=self.other)
                self.assertEqual((box.pk, 'offered' if registry.share_needs_acceptance else 'granted'),
                                 (line.through_binder_id, line.state))
                # Held in the widest mode its family has, or waiting for an answer : nothing new to announce.
                top = self._box(name=f'top {key}')
                self._share(top, level='collaborate')
                self.assertEqual('', binder_sharing.notice(self.me, top, [(key, 'element', row.pk)]))
                self._unshare(box, self.other)
                line.refresh_from_db()
                self.assertEqual('revoked', line.state)

    def test_what_is_not_the_sharers_stays_out_and_is_said(self):
        from wama.common.services.sharing import share_with_person
        theirs, mine = self._card(self.other), self._card()
        share_with_person(self.other, theirs, self.model, self.me, surface=self.surface)
        report = self._share(self._box(mine, theirs), self.third)
        self.assertEqual([True, False], self._sees(self.third, mine, theirs))
        self.assertIn('1 ne le sont pas', report['note'])

    def test_a_share_given_elsewhere_survives_the_unsharing_of_the_binder(self):
        from wama.common.services.sharing import share_with_person
        directly, twice, only = self._card(), self._card(), self._card()
        box, second = self._box(directly, twice, only), self._box(twice, name='second')
        self._share(box)
        share_with_person(self.me, directly, self.model, self.other, surface=self.surface)
        self._share(second)
        self._unshare(box, self.other)
        self.assertEqual([True, True, False], self._sees(self.other, directly, twice, only))

    def test_a_scope_reaches_the_private_content_and_leaves_the_others_alone(self):
        from wama.common.services.share_removal import request_unshare
        private, public = self._card(), self._card(visibility='public')
        box = self._box(private, public)
        self.assertIn('1 gardent leur propre partage', self._share_project(self._box(
            self._card(visibility='unit'), name='kept'))['note'])
        self._share_project(box)
        for row in (private, public):
            row.refresh_from_db()
        self.assertEqual(('project', self.project.pk, 'public'),
                         (private.visibility, private.scope_project_id, public.visibility))
        self.assertEqual([True, True], self._sees(self.other, box, private))
        # Used by a member : the level is asked, nothing moves until it agrees.
        self._use(self.other, private)
        self.assertTrue(request_unshare(self.me, box, Binder, persons=[], level=True)['unshare_requested'])
        self.assertEqual([True, True], self._sees(self.other, box, private))
        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import answer_any
        answer_any(self.third, ObjectGrant.objects.get(object_type=Binder._meta.label, object_id=box.pk,
                                                       level='unshare', beneficiary=self.third), True)
        private.refresh_from_db()
        public.refresh_from_db()
        self.assertEqual(('private', 'public'), (private.visibility, public.visibility))

    def test_a_scope_held_by_two_binders_goes_with_the_last_one(self):
        from wama.common.services.share_removal import _withdraw_scope
        card = self._card()
        first, second = self._box(card), self._box(card, name='second')
        for box in (first, second):
            self._share_project(box)
        for box, expected in ((first, 'project'), (second, 'private')):
            _withdraw_scope([Binder.objects.get(pk=box.pk)], self.me)
            card.refresh_from_db()
            self.assertEqual(expected, card.visibility)

    def test_what_enters_a_shared_binder_is_shared_and_what_leaves_is_not(self):
        """Filed, or nested : what enters is said before (`tree()['shared']`) ; what leaves is taken back —
        except from who used it, whose share becomes a direct one, and is said."""
        top = self._box(name='top')
        self._share(top)
        self._share_project(top)
        seen_by = 'Essai (wama-binder-trial) et 1 personne'
        self.assertEqual(seen_by, binders.tree(self.me)[0]['shared'])
        filed, used, nested = self._card(), self._card(), self._card()
        done = binders.file(self.me, top.pk, [(self.surface, 'element', c.pk) for c in (filed, used)])
        self.assertEqual(seen_by, done['shared'])
        low = self._box(nested, name='low')
        self.assertEqual([True, True, False], self._sees(self.other, filed, used, nested))
        binders.move(self.me, low.pk, top.pk)
        self.assertEqual([True, True], self._sees(self.other, low, nested))
        from wama.common.models import ProjectMembership
        ProjectMembership.objects.filter(project=self.project, user=self.other).delete()    # the person alone
        self._use(self.other, used)
        left = binders.unfile(self.me, top.pk, [(self.surface, 'element', c.pk) for c in (filed, used)])
        self.assertIn(self.other.username, left['still_shared'])
        self.assertEqual([False, True], self._sees(self.other, filed, used))
        binders.move(self.me, low.pk)
        self.assertEqual([False, False, True], self._sees(self.other, low, nested, top))
        # The share kept is a DIRECT one : it no longer depends on the binder.
        binders.delete(self.me, top.pk)
        self.assertEqual([True], self._sees(self.other, used))

    def _scope(self, *rows):
        for row in rows:
            row.refresh_from_db()
        return [row.visibility for row in rows]

    def test_a_scope_given_directly_after_the_binder_no_longer_depends_on_it(self):
        from wama.common.services.share_removal import _withdraw_scope
        from wama.common.services.sharing import partager
        card, inside = self._card(), self._card()
        top = self._box(card, name='top')
        low = self._box(inside, name='low', parent=top.pk)
        self._share_project(top)
        for row in (card, low):
            row.refresh_from_db()
            partager(self.me, row, 'project', project_id=self.project.pk)
        _withdraw_scope([Binder.objects.get(pk=top.pk)], self.me)
        self.assertEqual(['project'] * 3, self._scope(card, low, inside))

    def test_a_sub_binder_shared_more_widely_opens_with_its_content(self):
        """One scope per element : the wider binder gives it, the narrower takes it back over afterwards."""
        from wama.common.services.share_removal import _withdraw_scope
        from wama.common.services.sharing import partager
        direct, card = self._card(visibility='unit'), self._card()
        top = self._box(name='top')
        low = self._box(card, direct, name='low', parent=top.pk)
        self._share_project(top)
        low.refresh_from_db()
        self.assertIn('1 gardent', partager(self.me, low, 'public')['note'])
        self.assertEqual(['public', 'unit'], self._scope(card, direct))
        self.assertNotIn('gardent', self._share_project(self._box(card, name='narrow'))['note'])
        second = self._box(card, name='second')
        self._share_project(second)
        _withdraw_scope([Binder.objects.get(pk=low.pk)], self.me)
        self.assertEqual(['project', 'project'], self._scope(card, second))
        # The binder that held it first gets it back, the wider one gone.
        held = self._card()
        first, wide = self._box(held, name='first'), self._box(held, name='wide')
        self._share_project(first)
        partager(self.me, wide, 'public')
        self.assertEqual(['public'], self._scope(held))
        _withdraw_scope([Binder.objects.get(pk=wide.pk)], self.me)
        self.assertEqual(['project'], self._scope(held))

    def test_a_sub_binder_shared_more_widely_is_not_withdrawn_from_the_one_that_holds_it(self):
        """Widening replaces the line the holder had given : nobody withdrew anything, the holder still reaches it."""
        from wama.common.services.binder_sharing import _cut, sharing_binders
        from wama.common.services.sharing import partager
        top = self._box(name='top')
        low = self._box(self._card(), name='low', parent=top.pk)
        self._share_project(top)
        low.refresh_from_db()
        partager(self.me, low, 'public')
        self.assertEqual(frozenset(), _cut(top))
        self.assertEqual({top.pk, low.pk}, {b.pk for b in sharing_binders(low)})

    def test_a_deleted_binder_hands_down_only_what_still_holds_it(self):
        """Withdrawn from `top`, then moved out and `top` moved into it : deleting it does not cut `top` from itself."""
        card, spare = self._card(), self._card()
        top = self._box(card, spare, name='top')
        low = self._box(name='low', parent=top.pk)
        self._share(top)
        self._unshare(low, self.other)
        binders.move(self.me, low.pk, None)
        binders.move(self.me, top.pk, low.pk)
        binders.delete(self.me, low.pk)
        binders.unfile(self.me, top.pk, [(self.surface, 'element', spare.pk)])
        self.assertEqual([True, True, False], self._sees(self.other, top, card, spare))

    def test_what_was_withdrawn_by_hand_stays_out_until_filed_again(self):
        """A date or a mode that changes does not give it back ; filing it again, or a new share, does."""
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.services.share_removal import _withdraw_scope, request_unshare
        from wama.common.services.sharing import expire_shares
        kept, gone, inside = self._card(), self._card(), self._card()
        box = self._box(kept, gone)
        low = self._box(inside, name='low', parent=box.pk)
        self._share(box)
        request_unshare(self.me, gone, self.model, persons=[self.other])
        self._unshare(low, self.other)
        expected = [True, False, False, False]
        self.assertEqual(expected, self._sees(self.other, kept, gone, low, inside))
        for change in ({'until': timezone.now() + timedelta(days=2)}, {'level': 'collaborate'}):
            with self.subTest(change=list(change)):
                self.assertIn('2 n', self._share(box, **change)['note'])
                self.assertEqual(expected, self._sees(self.other, kept, gone, low, inside))
        binders.unfile(self.me, box.pk, [(self.surface, 'element', gone.pk)])
        binders.file(self.me, box.pk, [(self.surface, 'element', gone.pk)])
        self.assertEqual([True, False], self._sees(self.other, gone, inside))
        self._unshare(box, self.other)
        self._share(box)
        self.assertEqual([True] * 4, self._sees(self.other, kept, gone, low, inside))
        request_unshare(self.me, gone, self.model, persons=[self.other])       # and so is a deadline
        self._share(box, until=timezone.now() + timedelta(days=2))
        expire_shares(timezone.now() + timedelta(days=3))
        self._share(box)
        self.assertEqual([True] * 4, self._sees(self.other, kept, gone, low, inside))
        # The same rule for the scope : a new end is a new share.
        self._share_project(box)
        gone.refresh_from_db()
        _withdraw_scope([gone], self.me)
        self._share_project(box)
        self.assertEqual(['project', 'private'], self._scope(kept, gone))

    def test_a_scope_withdrawn_by_hand_is_known_by_every_binder_that_gave_it(self):
        """One line carries the scope of an element, whatever the number of binders : each of them remembers."""
        from wama.common.services.share_removal import _withdraw_scope
        from wama.common.services.sharing import partager
        kept, gone = self._card(), self._card()
        boxes = [self._box(kept, gone, name=name) for name in ('first', 'second')]
        for box in boxes:
            self._share_project(box)
        gone.refresh_from_db()
        _withdraw_scope([gone], self.me)
        for box in boxes:
            self._share_project(box)
            self.assertEqual(['project', 'private'], self._scope(kept, gone))
        partager(self.me, boxes[1], 'public')
        self.assertEqual(['public', 'private'], self._scope(kept, gone))
        binders.unfile(self.me, boxes[1].pk, [(self.surface, 'element', gone.pk)])
        binders.file(self.me, boxes[1].pk, [(self.surface, 'element', gone.pk)])
        self.assertEqual(['public', 'public'], self._scope(kept, gone))

    def test_moving_a_sub_binder_does_not_give_back_what_was_withdrawn_from_it(self):
        from wama.common.services.share_removal import request_unshare
        kept, gone = self._card(), self._card()
        top = self._box(name='top')
        low = self._box(kept, gone, name='low', parent=top.pk)
        self._share(top)
        request_unshare(self.me, gone, self.model, persons=[self.other])
        binders.move(self.me, low.pk, top.pk)
        self.assertEqual([True, True, False], self._sees(self.other, low, kept, gone))
        # What the binder itself replaced (another mode) is not a withdrawal by hand : it comes back with a binder.
        self._share(top, level='collaborate')
        binders.unfile(self.me, low.pk, [(self.surface, 'element', kept.pk)])
        binders.move(self.me, self._box(kept, name='moved').pk, top.pk)
        self.assertEqual([True, False], self._sees(self.other, kept, gone))

    def test_what_is_filed_in_a_withdrawn_sub_binder_stays_out_and_only_there(self):
        """A sub-binder withdrawn by hand : what enters it later is not given by the binder that holds it, by a person
        or by a scope ; a card filed elsewhere in that binder keeps its access ; filed again, it comes back whole."""
        from wama.common.services.binder_sharing import audiences, sharing_binders
        from wama.common.services.share_removal import _withdraw_scope
        inside, both, late = self._card(), self._card(), self._card()
        top = self._box(name='top')
        low = self._box(inside, both, name='low', parent=top.pk)
        deep = self._box(name='deep', parent=low.pk)
        self._box(both, name='beside', parent=top.pk)
        self._share(top)
        self._unshare(low, self.other)
        self.assertEqual([], sharing_binders(low))
        self.assertEqual({}, audiences([low]))
        for target in (low, deep):
            binders.file(self.me, target.pk, [(self.surface, 'element', late.pk)])
        self._share(top, level='collaborate')
        self.assertEqual([False, False, True, False, False], self._sees(self.other, low, inside, both, late, deep))
        binders.move(self.me, low.pk, None)
        binders.move(self.me, low.pk, top.pk)
        self.assertEqual([True] * 5, self._sees(self.other, low, inside, both, late, deep))
        # The same by the scope.
        self._unshare(top, self.other)
        self._share_project(top)
        low.refresh_from_db()
        _withdraw_scope([low], self.me)
        self.assertEqual(['private', 'project', 'private'], self._scope(inside, both, late))
        newer = self._card()
        binders.file(self.me, low.pk, [(self.surface, 'element', newer.pk)])
        self._share_project(top)
        self.assertEqual(['private', 'project', 'private'], self._scope(newer, both, late))
        # Deleted, it raises its own sub-binders : they do not get what it had been withdrawn from.
        deep.refresh_from_db()
        binders.delete(self.me, low.pk)
        self._share_project(top)
        self.assertEqual(['private', 'private'], self._scope(deep, late))

    def test_a_card_made_private_does_not_read_every_shared_binder(self):
        """The binders are found from the card : those that do not hold it cost nothing, however many."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from wama.common.services.share_removal import _withdraw_scope
        from wama.common.services.sharing import _poser
        costs = []
        for more in (1, 4):
            for n in range(more):
                self._share_project(self._box(self._card(), name=f'{more} {n}'))
            card = self._card()
            _poser(card, 'project', None, self.project.pk, self.me)
            with CaptureQueriesContext(connection) as asked:
                _withdraw_scope([card], self.me)
            costs.append(len(asked))
        self.assertEqual(costs[0], costs[1])

    def test_a_loss_is_said_by_what_is_lost_and_only_when_nothing_else_shows_it(self):
        """A project that still shows the card : nothing is announced, by the filing or by a deadline. One card out
        of a batch is named itself, not its batch."""
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.models import Notification
        from wama.common.services.sharing import _poser, expire_shares, share_with_person
        said = Notification.objects.filter(recipient=self.other)
        covered = self._card()
        _poser(covered, 'project', None, self.project.pk, self.me)
        box = self._box(covered)
        self._share(box)
        binders.unfile(self.me, box.pk, [(self.surface, 'element', covered.pk)])
        share_with_person(self.me, covered, self.model, self.other, surface=self.surface,
                          until=timezone.now() + timedelta(days=2))
        expire_shares(timezone.now() + timedelta(days=3))
        self.assertEqual([True], self._sees(self.other, covered))
        self.assertFalse(said.filter(kind__in=('access_revoked', 'share_expired')).exists())
        surface, field = next((s, f.name) for s in queue_surfaces()
                              for f in PreviewRegistry.get_model(s)._meta.concrete_fields
                              if f.is_relation and f.related_model is batch_model_for_app(s))
        batch = batch_model_for_app(surface).objects.create(user=self.me)
        cards = [self._card(surface=surface, **{field: batch}) for _ in range(3)]
        coords = [(surface, 'element', c.pk) for c in cards]
        lot = self._box(name='of a batch')
        self._share(lot)
        binders.file(self.me, lot.pk, coords)
        for gone in (coords[:1], coords[1:]):
            binders.unfile(self.me, lot.pk, gone)
        self.assertEqual([(cards[0]._meta.model_name, str(cards[0].pk)), (batch._meta.model_name, str(batch.pk))],
                         [(n.object_type.split('.')[-1].lower(), n.object_id)
                          for n in said.filter(kind='access_revoked').order_by('pk')])

    def test_an_element_that_leaves_is_said_to_who_loses_it_only(self):
        from wama.common.models import Notification
        from wama.common.services.sharing import share_with_person
        lost, direct = self._card(), self._card()
        box = self._box(lost, direct)
        self._share(box)
        share_with_person(self.me, direct, self.model, self.other, surface=self.surface)
        said = Notification.objects.filter(recipient=self.other, kind='access_revoked')
        binders.unfile(self.me, box.pk, [(self.surface, 'element', c.pk) for c in (lost, direct)])
        self.assertEqual([False, True], self._sees(self.other, lost, direct))
        self.assertEqual(1, said.count())
        self.assertIn(box.name, said.get().body)

    def test_what_the_owner_no_longer_sees_in_the_queue_is_still_filed(self):
        """A card whose ownership is being offered leaves its owner's queue, not the binder : another card taken
        out must not take its share away."""
        from wama.common.models import ObjectGrant
        ceding, other = self._card(), self._card()
        box = self._box(ceding, other)
        self._share(box)
        ObjectGrant.objects.create(object_type=ceding._meta.label, object_id=ceding.pk, surface=self.surface,
                                   beneficiary=self.other, level='own', state='offered', offered=True,
                                   granted_by=self.me)
        binders.unfile(self.me, box.pk, [(self.surface, 'element', other.pk)])
        self.assertEqual([True, False], self._sees(self.other, ceding, other))

    def test_the_registry_gesture_asks_the_level_before_narrowing(self):
        """The address of the registries and the assistant's tool, like the common window."""
        from wama import tool_api
        card = self._card()
        box = self._box(card)
        self._share_project(box)
        self._use(self.other, card)

        def narrow(scope):
            return tool_api.manage_registry_entry(self.me, 'binders', box.name, 'share', scope=scope, pk=box.pk)
        self.assertIn('consent', narrow('unit:1').get('error', ''))
        self.assertIn('Demande de retrait', narrow('private').get('message', ''))
        self.client.force_login(self.me)
        answer = self.client.post(reverse('common:registry_gestures', args=['binders']), json.dumps(
            {'action': 'share', 'pk': box.pk, 'scope': 'private'}), content_type='application/json')
        self.assertIn('attend', answer.json()['message'])
        self.assertEqual(['project', 'project'], self._scope(box, card))

    def test_a_share_taken_from_a_sub_binder_leaves_the_rest_of_its_parent(self):
        kept, gone = self._card(), self._card()
        top = self._box(kept, name='top')
        low = self._box(gone, name='low', parent=top.pk)
        self._share(top)
        self.assertEqual([True] * 4, self._sees(self.other, top, low, kept, gone))
        self._unshare(low, self.other)
        self.assertEqual([True, False, True, False], self._sees(self.other, top, low, kept, gone))

    def test_the_gestures_that_remove_for_everyone_never_aim_at_a_binder(self):
        """"Remove for everyone" and the GDPR erasure would read as "and what it holds" : refused, nothing moves."""
        from wama.common.services.share_removal import request_erasure, request_removal
        from wama.common.services.sharing import RefusDePartage
        card = self._card()
        box = self._box(card)
        self._share(box)
        for gesture in (request_removal, request_erasure):
            with self.subTest(gesture=gesture.__name__), self.assertRaisesMessage(RefusDePartage, 'son propre geste'):
                gesture(self.me, box, Binder)
        self.assertEqual([True, True], self._sees(self.other, box, card))

    def test_a_shared_binder_is_read_not_handled_by_who_receives_it(self):
        from wama import tool_api
        card = self._card()
        box = self._box(card)
        self._share(box, level='collaborate')
        for call in (binders.update, binders.move, binders.delete):
            with self.assertRaises(binders.BinderRefused):
                call(self.other, box.pk)
        with self.assertRaises(binders.BinderRefused):
            binders.file(self.other, box.pk, [])
        self.assertEqual([], binders.tree(self.other))
        self.assertEqual([(box.pk, 'wama_binder_me')],
                         [(b['pk'], b['owner']) for b in binders.tree(self.other, received=True)])
        self.client.force_login(self.other)
        page = self.client.get(reverse('common:binder', args=[box.pk]))
        self.assertContains(page, 'data-binder-received')
        self.assertNotContains(page, 'data-binder-act="delete"')
        self.assertContains(self.client.get(reverse('common:binders')), 'data-binder-received')
        self.assertEqual([box.pk], [b['id'] for b in tool_api.list_my_binders(self.other)['received']])
        self.assertEqual(str(card.pk), tool_api.read_binder(self.other, box.pk)['groups'][0]['items'][0]['element_id'])
        # The mode follows : who collaborates on the binder collaborates on its cards.
        from wama.common.services.access_requests import collaboration_grant
        self.assertIsNotNone(collaboration_grant(self.other, card))

    def test_every_page_gesture_says_with_whom_before_it_shares(self):
        """File, nest, create inside : the ROUTE asks (Fabien, 2026-12-26), so no path of the page can skip it.
        Silent when nothing new is given to see."""
        top, low, private = self._box(name='top'), self._box(self._card(), name='low'), self._box(name='alone')
        self._share(top)
        self._share_project(top)
        card, received = self._card(), self._card(owner=self.other)
        self.model.objects.filter(pk=received.pk).update(visibility='public')
        self.client.force_login(self.me)

        def act(action, **more):
            return self.client.post(reverse('common:api_binders_act'), json.dumps({'action': action, **more}),
                                    content_type='application/json')
        filing = [[self.surface, 'element', card.pk]]
        asked = [('file', {'pk': top.pk, 'elements': filing}), ('move', {'pk': low.pk, 'parent': top.pk}),
                 ('create', {'name': 'born', 'parent': top.pk})]
        for action, more in asked:
            with self.subTest(action=action):
                before = (Binder.objects.count(), BinderEntry.objects.count())
                said = act(action, **more)
                self.assertEqual(409, said.status_code)
                self.assertIn('Essai (wama-binder-trial) et 1 personne', said.json()['confirm'])
                self.assertIn('sur le point de partager', said.json()['confirm'])
                # The project answers by its lead, who is not `me` : taking it back will need them, and it is said.
                self.assertIn('accord', said.json()['confirm'])
                self.assertEqual(before, (Binder.objects.count(), BinderEntry.objects.count()))
                self.assertEqual(200, act(action, agreed=True, **more).status_code)
        for action, more in [('file', {'pk': top.pk, 'elements': filing}),                      # already there
                             ('file', {'pk': top.pk, 'elements': [[self.surface, 'element', received.pk]]}),
                             ('move', {'pk': low.pk, 'parent': top.pk}),                        # already there
                             ('file', {'pk': private.pk, 'elements': filing}),
                             ('create', {'name': 'mine', 'parent': private.pk})]:
            with self.subTest(silent=action, more=more):
                self.assertEqual(200, act(action, **more).status_code)

    def test_a_share_taken_back_by_hand_is_not_given_again_in_silence(self):
        """Moving a binder, or filing a card, where one of the recipients had lost it gives it back : it is said.
        What the same recipients already see elsewhere in the shared binder is not asked twice."""
        from wama.common.services.binder_sharing import notice
        card, lone = self._card(), self._card()
        top = self._box(name='top')
        inner = self._box(name='inner', parent=top.pk)
        low = self._box(card, name='low', parent=inner.pk)
        for person in (self.other, self.third):
            self._share(top, person)
        coords = [(self.surface, 'element', card.pk)]
        self.assertEqual('', notice(self.me, top, coords, rows=[low]), 'seen by both already')
        self.assertIn('partager', notice(self.me, top, [(self.surface, 'element', lone.pk)]))
        self._unshare(low, self.third)
        self.assertEqual([True, False], [self._sees(who, low)[0] for who in (self.other, self.third)])
        self.assertIn('« low »', notice(self.me, top, rows=[low]))
        self.assertIn('partager', notice(self.me, top, coords))
        self.client.force_login(self.me)
        moved = self.client.post(reverse('common:api_binders_act'), json.dumps(
            {'action': 'move', 'pk': low.pk, 'parent': top.pk}), content_type='application/json')
        self.assertEqual(409, moved.status_code)
        self.assertFalse(self._sees(self.third, low)[0])

    def test_what_had_been_taken_back_never_returns_by_another_shared_binder_without_a_word(self):
        """A binder the recipients already see enters ANOTHER shared binder : what had been withdrawn from them in it
        — by its own share, or by the one of the binder it leaves — would come back. It is asked, and said."""
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.services.binder_sharing import notice
        from wama.common.services.share_removal import _withdraw_scope, request_unshare
        self.client.force_login(self.me)

        def move(row, to, **more):
            return self.client.post(reverse('common:api_binders_act'), json.dumps(
                {'action': 'move', 'pk': row.pk, 'parent': to.pk, **more}), content_type='application/json')
        for case in ('its own share', 'the binder it leaves', 'a scope'):
            with self.subTest(withdrawn_from=case):
                kept, gone = self._card(), self._card()
                mid, top = self._box(name='mid'), self._box(name='top')
                low = self._box(kept, gone, name='low', parent=mid.pk)
                share = self._share_project if case == 'a scope' else self._share
                for box in (low if case == 'its own share' else mid, top):
                    share(box)
                if case == 'a scope':
                    gone.refresh_from_db()
                    _withdraw_scope([gone], self.me)
                    given = lambda: [v == 'project' for v in self._scope(kept, gone)]
                else:
                    request_unshare(self.me, gone, self.model, persons=[self.other])
                    given = lambda: self._sees(self.other, kept, gone)
                self.assertEqual([True, False], given())
                low.refresh_from_db()
                self.assertEqual('', notice(self.me, mid, rows=[low]), 'the same share gives nothing back')
                asked = move(low, top)
                self.assertEqual(409, asked.status_code)
                self.assertIn('« low » et ce qu', asked.json()['confirm'])
                self.assertIn('Vous aviez retiré', asked.json()['confirm'])
                self.assertEqual([True, False], given())
                self.assertEqual(200, move(low, top, agreed=True).status_code)
                self.assertEqual([True, True], given())
        # A share that ends sooner than the binder's is not « already seen ».
        dated, box = self._card(), self._box(name='lasting')
        self._share(self._box(dated, name='until'), until=timezone.now() + timedelta(days=1))
        self._share(box)
        coords = [(self.surface, 'element', dated.pk)]
        self.assertIn('partager', notice(self.me, box, coords))
        self._share(box, until=timezone.now() + timedelta(hours=1))
        self.assertEqual('', notice(self.me, box, coords))

    def test_what_shows_a_person_waits_for_the_consent_of_any_share(self):
        """Sharing the binder, then filing in it once shared : both ask, nothing is written before."""
        from unittest import mock
        from wama.common.services.sharing import ConsentRequired
        card, late = self._card(), self._card()
        box = self._box(card)
        with mock.patch.object(self.model, 'share_consent_subject', lambda _s: "la voix d'une personne", create=True):
            with self.assertRaises(ConsentRequired):
                self._share(box)
            self.assertEqual([False, False], self._sees(self.other, box, card))
            self._share(box, consent=True)
            self.client.force_login(self.me)

            def file(**more):
                return self.client.post(reverse('common:api_binders_act'), json.dumps(
                    {'action': 'file', 'agreed': True, 'pk': box.pk, 'elements': [[self.surface, 'element', late.pk]], **more}),
                    content_type='application/json')
            refused = file()
            self.assertEqual((409, 1), (refused.status_code, box.entries.count()))
            self.assertIn('voix', refused.json()['statement'])
            self.assertEqual(1, file(consent=True).json()['added'])
        self.assertEqual([True, True], self._sees(self.other, card, late))

    def test_an_end_date_closes_the_binder_and_its_content_with_one_notice(self):
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.models import Notification
        from wama.common.services.sharing import expire_shares, share_with_person
        cards = [self._card(), self._card()]
        box = self._box(*cards)
        self._share(box, until=timezone.now() + timedelta(days=2))
        expire_shares(timezone.now() + timedelta(days=3))
        self.assertEqual([False] * 3, self._sees(self.other, box, *cards))
        said = Notification.objects.filter(recipient=self.other, kind='share_expired')
        self.assertEqual(1, said.count())
        # Shared again : its whole content comes back, also when the mode had changed in between. A right that
        # remains is not announced as lost.
        self._share(box)
        self._share(box, level='collaborate', until=timezone.now() + timedelta(days=2))
        expire_shares(timezone.now() + timedelta(days=3))
        self.assertEqual([False] * 3, self._sees(self.other, box, *cards))
        self._share(box, until=timezone.now() + timedelta(days=2))
        self.assertEqual([True] * 3, self._sees(self.other, box, *cards))
        self._share(self._box(cards[0], name='lasting'))
        share_with_person(self.me, cards[1], self.model, self.other, surface=self.surface,
                          until=timezone.now() + timedelta(days=2))
        share_with_person(self.me, cards[0], self.model, self.other, surface=self.surface,
                          until=timezone.now() + timedelta(days=2))
        said.delete()
        expire_shares(timezone.now() + timedelta(days=3))
        self.assertEqual([True, False], self._sees(self.other, *cards))
        self.assertEqual({str(box.pk), str(cards[1].pk)}, set(said.values_list('object_id', flat=True)))

    def test_a_family_that_waits_for_an_answer_keeps_one_offer_and_every_path(self):
        """A RAG document : the end date is carried ; a refusal is not asked again ; what is accepted once is
        held by each path that gives it."""
        from datetime import timedelta
        from django.apps import apps
        from django.utils import timezone
        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import answer_offer
        from wama.common.services.sharing import expire_shares, instance_registries, share_with_person
        from wama.common.tests.tests_registry_provenance import _authored_row
        for key, registry in instance_registries().items():
            if not registry.share_needs_acceptance:
                continue
            with self.subTest(registry=key):
                model, until = apps.get_model(registry.owner_model), timezone.now() + timedelta(days=2)
                row = _authored_row(model, registry, self.me)
                lines = ObjectGrant.objects.filter(object_type=row._meta.label, object_id=row.pk)
                first, second = self._box(name=f'first {key}'), self._box(name=f'second {key}')
                binders.file(self.me, first.pk, [(key, 'element', row.pk)])
                self._share(first, until=until)
                self.assertEqual(until, lines.get().expires_at)
                answer_offer(self.other, lines.get(), False)
                self._share(first, until=until + timedelta(days=1))
                self.assertEqual(['refused'], list(lines.values_list('state', flat=True)))
                share_with_person(self.me, row, model, self.other, surface=key, until=until)
                direct = lines.get(state='offered')
                self.assertEqual((None, until), (direct.through_binder_id, direct.expires_at))
                answer_offer(self.other, direct, True)
                binders.file(self.me, second.pk, [(key, 'element', row.pk)])
                self._share(second)
                self.assertEqual({None, second.pk}, set(
                    ObjectGrant.in_force().filter(pk__in=lines).values_list('through_binder_id', flat=True)))
                # An offer that ran out unanswered is offered again by the next share.
                late = _authored_row(model, registry, self.me)
                third = self._box(name=f'third {key}')
                binders.file(self.me, third.pk, [(key, 'element', late.pk)])
                self._share(third, until=until)
                expire_shares(until + timedelta(days=1))
                self._share(third)
                self.assertEqual(1, ObjectGrant.objects.filter(object_type=late._meta.label, object_id=late.pk,
                                                               state='offered').count())
                # Offered by two binders before any answer : one question, one answer for both ; and taken out of
                # the one that asked, the question stays asked by the other.
                for answered in (True, False):
                    both = _authored_row(model, registry, self.me)
                    boxes = [self._box(name=f'{n} {answered} {key}') for n in (4, 5)]
                    for box in boxes:
                        binders.file(self.me, box.pk, [(key, 'element', both.pk)])
                        self._share(box)
                    of_both = ObjectGrant.objects.filter(object_type=both._meta.label, object_id=both.pk)
                    if answered:
                        answer_offer(self.other, of_both.get(), True)
                    binders.unfile(self.me, boxes[0].pk, [(key, 'element', both.pk)])
                    self.assertEqual([('granted' if answered else 'offered', boxes[1].pk)], list(
                        of_both.exclude(state='revoked').values_list('state', 'through_binder_id')))
                    binders.unfile(self.me, boxes[1].pk, [(key, 'element', both.pk)])
                    self.assertFalse(of_both.exclude(state='revoked').exists())

    def test_the_window_says_what_the_content_shows_and_where_a_right_comes_from(self):
        from unittest import mock
        from wama.common.services.sharing import connected_inputs, etat, persons_of
        card = self._card()
        box = self._box(card)
        with mock.patch.object(self.model, 'share_consent_subject', lambda _s: "la voix d'une personne", create=True):
            self.assertIn('voix', etat(box)['consent']['statement'])
        with mock.patch('wama.common.services.light_inputs.held_in_folder', side_effect=list):
            self.assertEqual([card], connected_inputs(box, Binder, 'element'))
        self._share(box)
        self.assertEqual([box.name], [p['through'] for p in persons_of(card)])
        self.assertEqual([''], [p['through'] for p in persons_of(box)])

    def test_the_window_and_the_assistant_share_a_binder_like_anything_else(self):
        from wama import tool_api
        card = self._card()
        box = self._box(card)
        read = tool_api.share_item(self.me, 'binders', box.pk)
        self.assertEqual({'read', 'fork', 'collaborate'}, {m['key'] for m in read['modes']})
        self.assertTrue(tool_api.share_item(self.me, 'binders', box.pk, person=self.other.username).get('ok'))
        self.assertEqual([True, True], self._sees(self.other, box, card))
        # Filing in it is then a share : the same agreement of the user as `share_item`.
        effect = tool_api.file_in_binder.wama_effect
        self.assertTrue(effect['when']({'binder_id': box.pk}, self.me))
        self.assertFalse(effect['when']({'binder_id': self._box(name='private').pk}, self.me))
        # Neither « remove for all » nor the erasure ever goes through a binder.
        for gesture in ('remove_for_all', 'erase'):
            self.assertIn('error', tool_api.share_item(self.me, 'binders', box.pk, confirm=True, **{gesture: True}))
        card.refresh_from_db()
        self.assertTrue(Binder.objects.filter(pk=box.pk).exists())
        self.assertTrue(tool_api.manage_my_binder(self.me, 'delete', box.pk)['done'])
        self.assertEqual([False], self._sees(self.other, card))


class BinderLaunchTest(TestCase):
    """« Tout lancer » of a binder (`services/binder_launch`) : a shortcut to the « start all » of each queue,
    bounded to what the binder holds. The task itself is never sent here (`item_views._launch`)."""

    @classmethod
    def setUpTestData(cls):
        from wama.accounts.permissions import set_account_tier
        cls.me = User.objects.create_user('wama_binder_launcher', password='x')
        cls.other = User.objects.create_user('wama_binder_other', password='x')
        set_account_tier(cls.me, 'admin')                # every app is open, the sandbox twins too

    def setUp(self):
        from unittest import mock
        self.sent = []
        patched = mock.patch('wama.common.utils.item_views._launch',
                             side_effect=lambda declared, item: self.sent.append((type(item), item.pk)))
        patched.start()
        self.addCleanup(patched.stop)

    @staticmethod
    def _startable(surface, card):
        from wama.common.utils.item_views import declaration_for
        check = declaration_for(PreviewRegistry.get_model(surface)).startable
        return check is None or check(card)

    def _card(self, surface, owner=None, **fields):
        from wama.common.tests.tests_queue_delete_contract import _instance
        model = PreviewRegistry.get_model(surface)
        card = _instance(model, owner or self.me)
        model.objects.filter(pk=card.pk).update(**{'status': 'PENDING', **fields})
        return model.objects.get(pk=card.pk)

    def test_every_queue_starts_what_the_binder_holds_and_nothing_else(self):
        """A card filed in a sub-binder, a filed batch with its cards ; never the card next to them, and a
        card filed twice starts once."""
        from wama.common.services import binder_launch
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        started_somewhere = 0
        for surface in queue_surfaces():
            with self.subTest(surface=surface):
                model = PreviewRegistry.get_model(surface)
                lone, aside = self._card(surface), self._card(surface)
                lot, cards = _lot_de(model, self.me, 2)
                model.objects.filter(pk__in=[c.pk for c in cards]).update(status='PENDING')
                box = binders.create(self.me, f'box {surface}')
                inner = binders.create(self.me, 'inner', parent=box.pk)
                binders.file(self.me, inner.pk, [(surface, 'element', lone.pk)])
                binders.file(self.me, box.pk, [(surface, 'lot', lot.pk), (surface, 'element', cards[0].pk)])
                expected = {(model, c.pk) for c in [lone, *model.objects.filter(pk__in=[c.pk for c in cards])]
                            if self._startable(surface, c)}
                self.sent.clear()
                plan = binder_launch.plan(self.me, box.pk)
                self.assertEqual([], self.sent, 'counting starts nothing')
                done = binder_launch.launch(self.me, box.pk)
                self.assertEqual(expected, set(self.sent))
                self.assertEqual(len(expected), len(self.sent))
                self.assertEqual([len(expected)] * 2, [done['count'], plan['scopes'][0]['count']])
                aside.refresh_from_db()
                self.assertEqual('PENDING', aside.status)
                self.assertEqual(0, binder_launch.launch(self.me, box.pk)['count'], 'already running')
                started_somewhere += bool(expected)
        self.assertGreater(started_somewhere, 5)

    def _ready_surface(self):
        return next(s for s in queue_surfaces() if self._startable(s, self._card(s)))

    def test_what_cannot_start_is_said_and_never_started(self):
        """A received card is in the queue of someone else ; a card running or turned off keeps its place. The menu
        says it before, the gesture after, in the same words."""
        from wama.common.services import binder_launch
        from wama.common.services.card_activity import set_active
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        surface = self._ready_surface()
        running, theirs = self._card(surface, status='RUNNING'), self._card(surface, owner=self.other)
        model = type(running)
        lot, cards = _lot_de(model, self.me, 3)
        model.objects.filter(pk__in=[c.pk for c in cards]).update(status='PENDING')
        mine, *off = model.objects.filter(pk__in=[c.pk for c in cards]).order_by('pk')
        for card in off:
            set_active(card, False)
        box = binders.create(self.me, 'box')
        binders.file(self.me, box.pk, [(surface, 'lot', lot.pk), (surface, 'element', running.pk)])
        model.objects.filter(pk=theirs.pk).update(visibility='public')
        binders.file(self.me, box.pk, [(surface, 'element', theirs.pk)])
        expected = {('reçue', 1), ('en cours', 1), ('désactivées', 2)}
        plan = binder_launch.plan(self.me, box.pk)
        self.assertEqual((1, expected), (plan['scopes'][0]['count'], {(r['why'], r['count']) for r in plan['left']}))
        done = binder_launch.launch(self.me, box.pk)
        self.assertEqual([(model, mine.pk)], self.sent)
        self.assertEqual(expected, {(r['why'], r['count']) for r in done['left']})
        failed = binder_launch.launch(self.me, box.pk, 'failure')             # what is said follows what is asked
        self.assertNotIn('désactivées', {r['why'] for r in failed['left']})
        for call in (binder_launch.plan, binder_launch.launch):
            with self.assertRaises(binders.BinderRefused):
                call(self.other, box.pk)

    def test_a_card_that_cannot_leave_says_what_it_lacks(self):
        """The app says why, once (`unstartable_message`)."""
        from wama.common.services import binder_launch
        from wama.common.utils.item_views import declaration_for
        seen = 0
        for surface in queue_surfaces():
            card = self._card(surface)
            if self._startable(surface, card):
                continue
            with self.subTest(surface=surface):
                box = binders.create(self.me, f'box {surface}')
                binders.file(self.me, box.pk, [(surface, 'element', card.pk)])
                left = binder_launch.plan(self.me, box.pk)['left']
                said = declaration_for(type(card)).unstartable_message.rstrip('.')
                self.assertEqual([(1, said or 'à régler avant de lancer')], [(r['count'], r['why']) for r in left])
                seen += 1
        self.assertTrue(seen, 'no queue refuses a card in the state of its birth : nothing measured')

    def test_an_app_closed_to_the_account_stays_closed_by_this_common_route(self):
        """The real policy, the real account, on EVERY queue : a domain of an app (`x.audio`) is its app."""
        from wama.accounts.models import AppAccessPolicy
        from wama.common.services import binder_launch
        plain = User.objects.create_user('wama_binder_plain', password='x')
        for surface in queue_surfaces():
            with self.subTest(surface=surface):
                card = self._card(surface, owner=plain)
                box = binders.create(plain, f'box {surface}')
                binders.file(plain, box.pk, [(surface, 'element', card.pk)])
                AppAccessPolicy.objects.update_or_create(app_id=card._meta.app_label, defaults={'min_tier': 'admin'})
                done = binder_launch.launch(plain, box.pk)
                self.assertEqual((0, [(1, 'app fermée à votre compte')]),
                                 (done['count'], [(r['count'], r['why']) for r in done['left']]))
        self.assertEqual([], self.sent)

    def test_a_received_batch_counts_only_the_cards_that_are_seen(self):
        """Sharing one card shows its batch, never its private sisters — their number included."""
        from wama.common.services import binder_launch
        from wama.common.services.sharing import share_with_person
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        surface = self._ready_surface()
        model = PreviewRegistry.get_model(surface)
        lot, cards = _lot_de(model, self.other, 3)
        share_with_person(self.other, cards[0], model, self.me, 'read', surface=surface)
        box = binders.create(self.me, 'box')
        binders.file(self.me, box.pk, [(surface, 'lot', lot.pk)])
        self.assertEqual([(1, 'reçue')], [(r['count'], r['why']) for r in binder_launch.plan(self.me, box.pk)['left']])

    def test_a_binder_without_a_card_launches_nothing_and_the_menu_cost_does_not_grow(self):
        from django.test.utils import CaptureQueriesContext
        from wama.common.services import binder_launch
        empty = binders.create(self.me, 'empty')
        self.assertEqual({'count': 0, 'families': [], 'errors': [], 'left': []}, binder_launch.launch(self.me, empty.pk))
        surface, costs = self._ready_surface(), []
        box = binders.create(self.me, 'box')
        for more in (1, 1, 6):
            binders.file(self.me, box.pk, [(surface, 'element', self._card(surface).pk) for _n in range(more)])
            with CaptureQueriesContext(connection) as asked:
                binder_launch.plan(self.me, box.pk)
            costs.append(len(asked))
        self.assertEqual(costs[1], costs[2])

    def test_one_queue_that_fails_does_not_stop_the_others(self):
        from unittest import mock
        from wama.common.services import binder_launch
        from wama.common.utils import item_views
        first, second = [s for s in queue_surfaces() if self._startable(s, self._card(s))][:2]
        box = binders.create(self.me, 'box')
        for surface in (first, second):
            binders.file(self.me, box.pk, [(surface, 'element', self._card(surface).pk)])
        real, broken = item_views.start_queue, PreviewRegistry.get_model(first)

        def start(declared, *args, **kwargs):
            if declared.work_model is broken:
                raise RuntimeError('panne')
            return real(declared, *args, **kwargs)
        with mock.patch.object(item_views, 'start_queue', side_effect=start), self.assertLogs(level='ERROR'):
            done = binder_launch.launch(self.me, box.pk)
        self.assertEqual((1, ['panne']), (done['count'], [e['error'] for e in done['errors']]))

    def test_the_page_and_the_tool_start_alike_and_redoing_waits_for_an_answer(self):
        """What would replace a result is asked by the ROUTE, and held for the assistant."""
        from wama import tool_api
        surface = self._ready_surface()
        fresh, over = self._card(surface), self._card(surface, status='SUCCESS')
        box = binders.create(self.me, 'box')
        binders.file(self.me, box.pk, [(surface, 'element', c.pk) for c in (fresh, over)])
        self.client.force_login(self.me)
        url = reverse('common:api_binder_launch', args=[box.pk])
        counts = {s['key']: s['count'] for s in self.client.get(url).json()['scopes']}
        self.assertEqual({'pending': 1, 'all': 2}, {k: counts[k] for k in ('pending', 'all')})
        self.assertContains(self.client.get(reverse('common:binder', args=[box.pk])), 'data-binder-act="launch"')
        held = tool_api.launch_binder.wama_effect['when']
        self.assertEqual([False, True], [bool(held({'binder_id': box.pk, 'scope': s}, self.me))
                                         for s in ('pending', 'all')])
        for body, status in (('{"scope": "nothing"}', 400), ('[]', 400), ('{', 400)):
            self.assertEqual(status, self.client.post(url, body, content_type='application/json').status_code)
        asked = self.client.post(url, '{"scope": "all"}', content_type='application/json')
        self.assertEqual(409, asked.status_code)
        self.assertIn('1 card déjà réussie', asked.json()['confirm'])
        self.assertEqual([], self.sent)
        done = self.client.post(url, json.dumps({'scope': 'pending'}), content_type='application/json').json()
        self.assertEqual(1, done['count'])
        type(over).objects.filter(pk=fresh.pk).update(status='RUNNING')
        self.assertEqual(1, tool_api.launch_binder(self.me, box.pk, 'all')['count'], 'the running one is left')
        self.assertEqual([fresh.pk, over.pk], [pk for _model, pk in self.sent])
        self.assertIn('error', tool_api.launch_binder(self.other, box.pk))
