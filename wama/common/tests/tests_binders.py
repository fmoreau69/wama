"""
The binders (`WAMA_COLLABORATION §4.9`, 2026-12-24) : a binder FILES, it never moves, shares nor deletes
what it holds. Checked on every queue surface and every shareable registry, by declaration — no app is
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
                self.assertEqual({'added': 2, 'already': 0}, binders.file(self.me, box.pk, coords))
                self.assertEqual({'added': 0, 'already': 2}, binders.file(self.me, box.pk, coords))
                groups = binders.contents(self.me, box.pk)
                self.assertEqual([surface], [g['family'] for g in groups])
                self.assertEqual({('element', str(card.pk)), ('lot', str(batch.pk))},
                                 {(i['nature'], i['element_id']) for i in groups[0]['items']})
                state = binders.queue_state(self.me, surface)
                self.assertEqual([box.pk], state['items'][str(card.pk)])
                self.assertEqual([box.pk], state['batches'][str(batch.pk)])
                self.assertEqual(1, binders.unfile(self.me, box.pk, coords[:1]))
                binders.delete(self.me, box.pk)
                card.refresh_from_db()
                batch.refresh_from_db()
                self.assertEqual(self.me.pk, card.user_id)

    def test_what_can_be_filed_comes_from_the_registries_and_the_queues(self):
        from wama.common.services.sharing import instance_registries
        for key in instance_registries():
            with self.subTest(registry=key):
                self.assertIsNotNone(binders.filing_family(key))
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
        self.assertEqual({'removed': 1}, tool_api.file_in_binder(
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

    def test_every_queue_page_carries_the_address_of_its_binders(self):
        """The submenu, the chips and the filter hang on this one attribute, given by the common tag."""
        from wama.common.templatetags.wama_actions import _binders_url
        for surface in queue_surfaces():
            app, _dot, domain = surface.partition('.')
            with self.subTest(surface=surface):
                self.assertIn(f'surface={surface}', _binders_url(app, domain or None))
