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

    def test_every_queue_page_carries_the_address_of_its_binders(self):
        """The submenu, the chips and the filter hang on this one attribute, given by the common tag."""
        from wama.common.templatetags.wama_actions import _binders_url
        for surface in queue_surfaces():
            app, _dot, domain = surface.partition('.')
            with self.subTest(surface=surface):
                self.assertIn(f'surface={surface}', _binders_url(app, domain or None))
