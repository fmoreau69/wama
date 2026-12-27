"""The PROGRESS of a job inside the assistant's exchange (2026-10-20).

Fabien: « add the global progress bar to the assistant, directly in the exchange — the user knows
where the job stands without having to ask again for a long processing ». Nothing new is read: the
server gives each item launched by a turn in the state of its card (`tool_api.job_progress`, the
status gesture's line — live progress, place in the GPU queue), the chat follows it with
`WamaApp.Poller` in the shape of the cards' common block, and the end is told by the existing
relay (`job_follow_ups`). These tests play the real chain (real card, real thread, real views) and,
in V8, the served chat.
"""
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

# A LOCAL cache: a progress key written in the SHARED cache under a test item's id could be the
# key of a real item (`<app>_progress_<pk>`).
LOCAL_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCAL_CACHE)
class JobProgressTest(TestCase):

    def setUp(self):
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.common.services import conversation_store as store
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        self.root = tempfile.mkdtemp()
        media_root = override_settings(MEDIA_ROOT=self.root)
        media_root.enable()
        self.addCleanup(media_root.disable)
        self.addCleanup(shutil.rmtree, self.root, True)
        cache.clear()
        self.store = store
        self.user = User.objects.create_user('job_progress', password='x')
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        self.client.force_login(self.user)
        self.lot, (self.card,) = _lot_de(Description, self.user, 1)
        self.steps = [{'tool': 'add_to_describer', 'args': {'file_path': 'x.png'},
                       'result': {'item_id': self.card.pk}}]

    def _set(self, status, progress=0):
        type(self.card).objects.filter(pk=self.card.pk).update(status=status, progress=progress)

    def test_the_assistant_is_told_the_state_of_every_registered_queue(self):
        """`_build_wama_context` reads every element WAMA declares (`DetailRegistry`), named by its
        identity. A hand-written list asked `get_model('wama.<app>', …)` — a DOTTED label, a
        LookupError swallowed for every app: the assistant was always told « all queues empty »."""
        from wama.common.app_registry import app_identity
        from wama.common.services.assistant_engine import _build_wama_context
        from wama.common.utils.detail_registry import DetailRegistry
        label = app_identity(DetailRegistry.surface_of(type(self.card)))['label']
        self._set('PENDING')
        self.assertIn(f'{label}: 1 en attente', _build_wama_context(self.user))
        self._set('SUCCESS')
        self.assertNotIn(f'{label}:', _build_wama_context(self.user))

    def test_a_running_job_is_read_like_its_card(self):
        from wama.tool_api import job_progress
        self._set('RUNNING', 40)
        cache.set(f'describer_progress_{self.card.pk}', 55)      # the live progress wins
        row = job_progress(self.user, 'describer', self.card.pk)
        self.assertEqual(('describer', self.card.pk, 'RUNNING', 55, False, False),
                         (row['family'], row['id'], row['status'], row['progress'],
                          row['terminal'], row['ok']))
        self.assertTrue(row['label'])

    def test_a_card_and_a_followed_family_write_the_same_line(self):
        """2026-11-06 : la ligne d'une card et celle d'une famille suivie (installation, run du
        Studio) s'écrivent UNE fois (`job_families.line`) — une card réussie se lit pleine, comme
        une installation finie, quel que soit le chiffre resté en base."""
        from wama.tool_api import job_progress
        self._set('SUCCESS', 40)
        row = job_progress(self.user, 'describer', self.card.pk)
        self.assertEqual(('SUCCESS', 100, True, True),
                         (row['status'], row['progress'], row['terminal'], row['ok']))

    def test_the_line_carries_the_common_preview_address_of_its_item(self):
        """2026-10-28, chantier ② de l'aperçu : la ligne de l'échange montre les faces de l'élément
        par l'aperçu COMMUN — celui du volet et de la card, jamais une adresse propre au chat."""
        from wama.tool_api import job_progress
        row = job_progress(self.user, 'describer', self.card.pk)
        self.assertEqual(reverse('common:unified_preview', args=['describer', self.card.pk]),
                         row['preview_url'])

    def test_the_line_leads_to_its_card_and_once_done_offers_what_its_download_button_gives(self):
        """2026-12-26 (Fabien : « à la fin du process, il n'y a jamais de lien pour rediriger vers
        la card ou télécharger le fichier ») : the line says where its card lives — the page a
        notification already leads to (`family_queue_url`) — and, once it succeeded, what the ⬇ of
        the card gives (`export_formats.download_links`). Nothing to download before."""
        from wama.common.services.journal import family_queue_url
        from wama.common.utils.export_formats import download_links, entries_for_app
        from wama.tool_api import job_progress
        self._set('RUNNING', 40)
        row = job_progress(self.user, 'describer', self.card.pk)
        self.assertEqual(family_queue_url('describer', type(self.card)), row['page_url'])
        self.assertTrue(row['page_url'])
        self.assertNotIn('downloads', row, 'still running : no file yet')
        self._set('SUCCESS', 100)
        row = job_progress(self.user, 'describer', self.card.pk)
        self.card.refresh_from_db()
        self.assertEqual(download_links('describer', self.card, plain=True), row['downloads'])
        self.assertEqual(len(entries_for_app('describer')), len(row['downloads']),
                         'the formats the app declares, as on its card')
        self.assertTrue(all(link['url'].startswith(reverse('describer:download', args=[self.card.pk]))
                            for link in row['downloads']))
        self._set('FAILURE', 40)
        self.assertNotIn('downloads', job_progress(self.user, 'describer', self.card.pk))

    def test_an_app_without_declared_format_offers_the_plain_link_of_its_button(self):
        """The ⬇ of a card whose app declares no format is a plain link to its file : `plain` gives
        it to who SHOWS the button ; without it (`get_item_result`), nothing changes."""
        from wama.common.utils import export_formats
        self._set('SUCCESS', 100)
        self.card.refresh_from_db()
        with mock.patch.object(export_formats, 'entries_for_app', return_value=[]):
            self.assertEqual([{'label': 'Résultat',
                               'url': reverse('describer:download', args=[self.card.pk])}],
                             export_formats.download_links('describer', self.card, plain=True))
            self.assertEqual([], export_formats.download_links('describer', self.card))
        self._set('RUNNING', 10)
        self.card.refresh_from_db()
        with mock.patch.object(export_formats, 'entries_for_app', return_value=[]):
            self.assertEqual([], export_formats.download_links('describer', self.card, plain=True))

    def test_every_followed_family_has_its_common_preview(self):
        """Les familles que l'échange suit (`TRIAD_SPECS`) sont des surfaces de l'aperçu commun :
        une famille hors registre rendrait une adresse vide, et sa ligne n'aurait aucune face."""
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.tool_api import TRIAD_SPECS
        self.assertEqual([], sorted(set(TRIAD_SPECS) - set(DetailRegistry.registered_apps())))

    def test_every_followed_family_offers_the_file_of_its_done_item(self):
        """Every family the exchange follows, no app named : the ⬇ of a done item resolves by its
        SURFACE (`export_formats.download_address`) — a domain surface serves it behind its prefix
        (`enhancer:audio_download`). Composed as `<key>:download`, the line of an audio enhancement
        had its page and NO file (a fresh review, 2026-12-26)."""
        from django.utils.module_loading import import_string
        from wama.common.utils.app_modes import surface_routes
        from wama.common.utils.export_formats import download_address, download_links
        from wama.tool_api import TRIAD_SPECS
        behind_a_prefix = []
        for family, spec in TRIAD_SPECS.items():
            with self.subTest(family=family):
                item = import_string(spec['model'])(pk=1, status='SUCCESS')
                address = download_address(family, item)
                self.assertTrue(address, 'its app serves a download')
                links = download_links(family, item, plain=True)
                self.assertTrue(links, 'a done item offers at least its file')
                self.assertTrue(all(link['url'].startswith(address) for link in links))
                if surface_routes(family)[1]:
                    behind_a_prefix.append(family)
        self.assertTrue(behind_a_prefix, 'the case this guard exists for is still declared')

    def test_without_a_declared_name_the_label_is_the_common_readable_name(self):
        """A line that declares no `name` (most declare `filename` or `prompt`): the label is the
        common rule of an element's readable name (`batch_views.element_label`)."""
        from wama import tool_api
        from wama.common.utils.batch_views import element_label
        spec = dict(tool_api.TRIAD_SPECS['describer'])
        spec['status_fields'] = {k: v for k, v in spec['status_fields'].items() if k != 'name'}
        with mock.patch.dict(tool_api.TRIAD_SPECS, {'describer': spec}):
            row = tool_api.job_progress(self.user, 'describer', self.card.pk)
        self.assertTrue(element_label(self.card))
        self.assertEqual(element_label(self.card), row['label'])

    def test_an_item_of_someone_else_or_an_unknown_family_is_not_read(self):
        from wama.tool_api import job_progress
        other = User.objects.create_user('job_progress_other', password='x')
        self.assertIsNone(job_progress(other, 'describer', self.card.pk))
        self.assertIsNone(job_progress(self.user, 'no_such_family', self.card.pk))
        self.assertIsNone(job_progress(self.user, 'describer', 'abc'))

    def test_the_status_gesture_reads_the_same_line(self):
        """The line moved out of `_status` (`_status_row`): the status tool still gives it."""
        from wama.tool_api import execute_tool
        self._set('RUNNING', 30)
        jobs = execute_tool('get_describer_status', {}, self.user)['jobs']
        self.assertEqual([(self.card.pk, 'RUNNING', 30)],
                         [(j['id'], j['status'], j['progress']) for j in jobs])

    def _turn(self, steps):
        reply = {'response': 'Lancé.', 'tool_steps': steps, 'model': 'test'}
        with mock.patch('wama.common.services.assistant_engine.conversation_turn',
                        return_value=dict(reply)):
            return self.client.post(reverse('ai_chat'), data=json.dumps({'message': 'go'}),
                                    content_type='application/json').json()

    def test_the_turn_reply_carries_its_jobs_while_they_run(self):
        self._set('RUNNING', 10)
        data = self._turn(self.steps)
        self.assertEqual([('describer', self.card.pk)], [(j['family'], j['id']) for j in data['jobs']])

    def test_a_job_faster_than_the_reply_keeps_its_line_on_its_output(self):
        """2026-11-04 (Fabien): a job over before the reply ends (an image, a conversion) had no
        line, so no preview at all — the faster the job, the less was seen. Its line is now given,
        terminal, and the chat opens it on the output face."""
        self._set('SUCCESS', 100)
        (job,) = self._turn(self.steps)['jobs']
        self.assertEqual((self.card.pk, True, True), (job['id'], job['terminal'], job['ok']))
        self.assertTrue(job['preview_url'])
        # Counter-check: a status read designates nothing, so it carries no line.
        self.assertNotIn('jobs', self._turn([{'tool': 'get_describer_status', 'args': {},
                                              'result': {'jobs': []}}]))

    @mock.patch('celery.app.task.Task.apply_async', return_value=mock.Mock(id='no-task'))
    def test_a_launched_batch_gives_the_line_of_each_child_card(self, _no_task):
        """2026-11-04 (Fabien: « dérouler le processus pour les cards filles d'un lot ») : the ▶ of
        a batch, played by the assistant, designates its launched children in the surface its
        domain declares (`enhancer.audio` for an audio batch of the enhancer, whose cards are not
        `enhancer` ones), and its end is told in the thread. Since 2026-11-05 a launched batch is
        ONE line, numbered by its batch — this assertion compared it to the child's number and
        held only when both happened to be equal (seen 2026-11-06 in a wider run: lot 7, card 2)."""
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        from wama.common.services.job_follow_ups import origin_conversation, turn_jobs
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.common.utils.preview_registry import PreviewRegistry
        from wama.tool_api import execute_tool
        for role in (DEFAULT_APP_ACCESS.get('enhancer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        audio_lot, (audio_card,) = _lot_de(PreviewRegistry.get_model('enhancer.audio'), self.user, 1)
        steps = []
        for app, lot in (('describer', self.lot), ('enhancer.audio', audio_lot)):
            args = {'app': app, 'batch_id': lot.pk}
            steps.append({'tool': 'launch_batch', 'args': args,
                          'result': execute_tool('launch_batch', args, self.user)})
            self.assertTrue(steps[-1]['result'].get('ids'), steps[-1])
        jobs = turn_jobs(self.user, steps)
        self.assertEqual(sorted([('batch', 'enhancer.audio', audio_lot.pk),
                                 ('batch', 'describer', self.lot.pk)]),
                         sorted((j['kind'], j['family'], j['id']) for j in jobs))
        (audio_job,) = [j for j in jobs if j['family'] == 'enhancer.audio']
        self.assertEqual({audio_card.pk}, {c['id'] for c in audio_job['items']})
        conversation = self.store.thread(self.user, surface='web')
        self.store.record_exchange(conversation, 'lance mes lots',
                                   {'response': 'Lancés.', 'tool_steps': steps})
        # The notification stores the APP, its element's type names the domain (D1, 2026-12-14).
        note = mock.Mock(app='enhancer', object_type=type(audio_card).__name__,
                         object_id=str(audio_card.pk), recipient_id=self.user.pk)
        self.assertEqual(conversation.pk, origin_conversation(note, 'web').pk)

    def test_the_jobs_endpoint_reads_each_item_of_the_user_only(self):
        self._set('PENDING')
        r = self.client.get(reverse('ai_chat_jobs'),
                            {'items': f'describer:{self.card.pk},describer:999999,nope:1,bad'})
        self.assertEqual(200, r.status_code)
        self.assertEqual([self.card.pk], [j['id'] for j in r.json()['jobs']])
        self.client.logout()
        self.assertEqual(403, self.client.get(reverse('ai_chat_jobs')).status_code)

    def test_the_thread_gives_back_the_line_of_a_job_running_or_over(self):
        """On reload, a result keeps its line (2026-11-04): before, only a job still running got
        its bar back, and the history showed text where an output had been produced."""
        from wama.views import _chat_thread
        conversation = self.store.thread(self.user, surface='web')
        self.store.record_exchange(conversation, 'décris ce fichier',
                                   {'response': 'Lancé.', 'tool_steps': self.steps})
        self._set('RUNNING', 20)
        (answer,) = [e for e in _chat_thread(self.user) if e['type'] == 'assistant']
        self.assertEqual([(self.card.pk, False)], [(j['id'], j['terminal']) for j in answer['jobs']])
        self._set('FAILURE')
        (answer,) = [e for e in _chat_thread(self.user) if e['type'] == 'assistant']
        self.assertEqual([(self.card.pk, True)], [(j['id'], j['terminal']) for j in answer['jobs']])
        # Counter-check: an item deleted since has no line left.
        type(self.card).objects.filter(pk=self.card.pk).delete()
        (answer,) = [e for e in _chat_thread(self.user) if e['type'] == 'assistant']
        self.assertNotIn('jobs', answer)


@override_settings(CACHES=LOCAL_CACHE)
class LaunchedBatchTest(TestCase):
    """2026-11-05 (Fabien: « mettre à jour la barre de progression de lot et à la fin de chaque card
    fille remplacer la preview par la suivante […] aller jusqu'au bout d'un lot sans surcharger le
    fil de discussion ») : a launched batch is ONE line of the exchange — the state of its batch card,
    its children shown one at a time — and ONE end in the thread, whatever its size."""

    def setUp(self):
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.common.services import conversation_store as store
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        from wama.tool_api import execute_tool
        self.root = tempfile.mkdtemp()
        media_root = override_settings(MEDIA_ROOT=self.root)
        media_root.enable()
        self.addCleanup(media_root.disable)
        self.addCleanup(shutil.rmtree, self.root, True)
        cache.clear()
        self.store = store
        self.user = User.objects.create_user('batch_progress', password='x')
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        self.client.force_login(self.user)
        self.lot, self.cards = _lot_de(Description, self.user, 3)
        args = {'app': 'describer', 'batch_id': self.lot.pk}
        with mock.patch('celery.app.task.Task.apply_async', return_value=mock.Mock(id='no-task')):
            self.steps = [{'tool': 'launch_batch', 'args': args,
                           'result': execute_tool('launch_batch', args, self.user)}]
        self.assertTrue(self.steps[0]['result'].get('started'), self.steps)

    def _set(self, card, status, progress=0, error=''):
        type(card).objects.filter(pk=card.pk).update(status=status, progress=progress,
                                                     error_message=error)

    def test_a_launched_batch_is_one_line_carrying_its_children(self):
        from wama.common.services.job_follow_ups import turn_jobs
        one, two, three = self.cards
        self._set(one, 'SUCCESS', 100)
        self._set(two, 'RUNNING', 40)
        self._set(three, 'RUNNING')
        (row,) = turn_jobs(self.user, self.steps)
        self.assertEqual(('batch', 'describer', self.lot.pk), (row['kind'], row['family'], row['id']))
        self.assertEqual([one.pk, two.pk, three.pk], [c['id'] for c in row['items']],
                         'the children, in the order of the lines, and no line of their own')
        self.assertEqual([reverse('common:unified_preview', args=['describer', c.pk]) for c in self.cards],
                         [c['preview_url'] for c in row['items']])
        # The bar of the batch card (`_batch_card.html`): finished / total, not a mean of progress.
        self.assertEqual((1, 3, 33, False), (row['counts']['success'], row['total'], row['progress'],
                                             row['terminal']))
        self.assertTrue(row['label'])
        self.assertTrue(row['download_url'], 'one result: the ZIP of the batch card')
        self.assertEqual('/describer/', row['page_url'])
        # Counter-check: nothing finished yet, no ZIP to give.
        self._set(one, 'RUNNING')
        self.assertEqual('', turn_jobs(self.user, self.steps)[0]['download_url'])

    def test_a_child_never_launched_does_not_hold_the_end_of_the_batch(self):
        from wama.tool_api import batch_progress
        one, two, three = self.cards
        self._set(one, 'SUCCESS', 100)
        self._set(two, 'FAILURE', error='boom')
        self._set(three, 'PENDING')
        row = batch_progress(self.user, 'describer', self.lot.pk)
        self.assertEqual((True, False), (row['terminal'], row['ok']))
        # Counter-check: waiting for the GPU is moving, not over.
        self._set(three, 'AWAITING_RESOURCES')
        self.assertFalse(batch_progress(self.user, 'describer', self.lot.pk)['terminal'])

    def test_the_queue_of_a_family_is_the_page_of_the_app_carrying_it(self):
        """One rule (`journal.family_queue_url`) for the link of a notification and the exchange:
        a surface is a tab of the app carrying its model, a Lab app has its own page — the old
        fallback of the notification (`/<package>/`) linked `/cam_analyzer/`, a page that is not."""
        from django.apps import apps
        from wama.common.services.journal import app_queue_url, family_queue_url
        from wama.common.utils.app_modes import APP_MODES, domain_surface
        from wama.common.utils.notifications import _job_url
        # A domain's surface opens the page of its app ON THAT DOMAIN (2026-11-17), park-wide.
        surfaces = [(app, d['id']) for app, decl in sorted(APP_MODES.items())
                    for d in decl.get('domains', []) if d.get('route_prefix')]
        self.assertTrue(surfaces)
        for app, domain in surfaces:
            self.assertEqual(f'{app_queue_url(app)}?domain={domain}',
                             family_queue_url(domain_surface(app, domain)))
        lab_model = next(iter(apps.get_app_config('cam_analyzer').get_models()))
        self.assertEqual(app_queue_url('cam_analyzer'), family_queue_url('', lab_model))
        self.assertNotEqual('/cam_analyzer/', family_queue_url('', lab_model))
        self.assertEqual('/describer/', _job_url(self.cards[0], 'describer'))

    def test_the_jobs_endpoint_follows_a_launched_batch_of_the_user_only(self):
        r = self.client.get(reverse('ai_chat_jobs'), {'items': f'batch:describer:{self.lot.pk}'})
        self.assertEqual([('batch', self.lot.pk)], [(j['kind'], j['id']) for j in r.json()['jobs']])
        self.client.force_login(User.objects.create_user('batch_progress_other', password='x'))
        r = self.client.get(reverse('ai_chat_jobs'), {'items': f'batch:describer:{self.lot.pk}'})
        self.assertEqual([], r.json()['jobs'])

    def test_beyond_the_followed_lines_one_line_says_how_many_more(self):
        """1a (2026-11-05): « tout lancer » on a queue of 22 showed 20 lines and was silent on the
        two others — they run, the reply now says so and leads to their queue."""
        from wama.common.services.job_follow_ups import TURN_JOBS_MAX, turn_jobs
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        _lot, cards = _lot_de(Description, self.user, TURN_JOBS_MAX + 2)
        ids = [c.pk for c in cards]
        rows = turn_jobs(self.user, [{'tool': 'start_describer', 'args': {},
                                      'result': {'status': 'started', 'ids': ids}}])
        self.assertEqual(TURN_JOBS_MAX, len([r for r in rows if 'kind' not in r]))
        self.assertEqual([{'kind': 'more', 'family': 'describer', 'count': 2, 'terminal': True,
                           'page_url': '/describer/'}], [r for r in rows if r.get('kind') == 'more'])
        # Counter-check: exactly the followed number, nothing more to say.
        rows = turn_jobs(self.user, [{'tool': 'start_describer', 'args': {},
                                      'result': {'status': 'started', 'ids': ids[:TURN_JOBS_MAX]}}])
        self.assertEqual([], [r for r in rows if r.get('kind') == 'more'])

    def _notice(self, card, ok=True):
        from wama.common.models import Notification
        from wama.common.utils.notifications import notify_in_app
        notify_in_app([self.user], 'job_done' if ok else 'job_failed',
                      f"Describer — « {card.pk} » {'terminé' if ok else 'a échoué'}",
                      app='describer', item=card)
        return Notification.objects.filter(recipient=self.user).latest('pk').pk

    def test_the_end_of_a_launched_batch_is_told_once_when_nothing_moves_any_more(self):
        from wama.common.models import ConversationTurn
        from wama.common.services.job_follow_ups import NOTICE_PREFIX, outputs_to_join, web_follow_ups
        from wama.common.models import Notification
        conversation = self.store.thread(self.user, surface='web')
        self.store.record_exchange(conversation, 'lance le lot',
                                   {'response': 'Lancé.', 'tool_steps': self.steps})
        one, two, three = self.cards
        for card in self.cards:
            self._set(card, 'RUNNING')
        self._set(one, 'SUCCESS', 100)
        notes = [self._notice(one)]
        self.assertEqual([], web_follow_ups(self.user, notes), 'a child ends: the batch still moves')
        self._set(two, 'FAILURE', error='boom')
        notes.append(self._notice(two, ok=False))
        self.assertEqual([], web_follow_ups(self.user, notes[1:]))
        self._set(three, 'SUCCESS', 100)
        notes.append(self._notice(three))
        (told,) = web_follow_ups(self.user, notes[2:])
        self.assertEqual('get_batch_result', told['tool_steps'][0]['tool'],
                         'the end of a batch rests on the tool really played')
        text = told['response']
        self.assertTrue(text.startswith('⚠ Describer — lot «'), text)
        self.assertIn('2 terminé(s), 1 en échec, sur 3.', text)
        self.assertIn(': boom', text, 'the failed child is named with its error')
        self.assertIn('Télécharger le lot (ZIP)](http', text)
        self.assertIn("Ouvrir le lot dans l'app](http", text)
        # Told once, whatever relays the notifications again (another tab, the turn's own end).
        self.assertEqual([], web_follow_ups(self.user, notes))
        self.assertEqual(1, ConversationTurn.objects.filter(
            conversation=conversation, role='user', content__startswith=NOTICE_PREFIX).count())
        # A channel joins no file of the last child to the end of the batch: its ZIP is a link —
        # while the end of an element alone keeps joining its outputs.
        last = Notification.objects.get(pk=notes[2])
        with mock.patch('wama.common.services.job_follow_ups.declared_output_urls',
                        return_value=['/media/out.png']):
            self.assertEqual([], outputs_to_join(last, told['tool_steps'][0]))
            self.assertEqual(['/media/out.png'],
                             outputs_to_join(last, {'tool': 'get_describer_status'}))

    def test_a_child_started_alone_keeps_its_own_end(self):
        """Counter-check: the batch path is taken for a child of a batch LAUNCHED by the turn only —
        a card of a batch started on its own is told as before."""
        from wama.common.services.job_follow_ups import web_follow_ups
        from wama.tool_api import primary_arg_name
        one = self.cards[0]
        conversation = self.store.thread(self.user, surface='web')
        self.store.record_exchange(conversation, 'lance le lot',
                                   {'response': 'Lancé.', 'tool_steps': self.steps})
        self.store.record_exchange(conversation, 'relance la première', {'response': 'Relancée.', 'tool_steps': [
            {'tool': 'start_describer', 'args': {primary_arg_name('start_describer'): one.pk},
             'result': {'status': 'started'}}]})
        self._set(one, 'SUCCESS', 100)
        (told,) = web_follow_ups(self.user, [self._notice(one)])
        self.assertEqual('get_describer_status', told['tool_steps'][0]['tool'])
        self.assertIn(f'« {one.pk} » terminé', told['response'])


#: A served chat without a browser: elements answering the selectors the chat uses, a Poller that
#: records what it follows, and a bell that counts its relays. The states' label and colour are
#: `WamaApp`'s (marked, so that a table written again in the chat shows); the queue chip is the
#: SERVED `wama-schedule.js`'s, loaded after this fake (`document.readyState` 'loading': it does
#: not start reading the queue).
FAKE_BROWSER = r"""
var window = this;
var document = { readyState: 'loading', querySelectorAll: function () { return []; },
                 querySelector: function () { return null; },
                 createElement: function () { return el(); },
                 cookie: '', addEventListener: function () {} };
var checked = 0, stopped = [], started = [], pollerCfg = null;
window.WamaApp = {
  checkNotifications: function () { checked++; },
  statusLabel: function (s) { return 'label:' + s; },
  statusBadge: function (s) { return 'badge:' + s; },
  Poller: function (cfg) {
    pollerCfg = cfg;
    this.start = function (id) { started.push(id); };
    this.stop = function (id) { stopped.push(id); };
    this.stopAll = function () {};
  },
};
function setTimeout(fn) { fn(); }
function setInterval() {}
function el() {
  var classes = {};
  return { className: '', textContent: '', innerHTML: '', style: {}, dataset: {},
           classList: { toggle: function (c, on) { classes[c] = !!on; },
                        remove: function (c) { classes[c] = false; } },
           has: function (c) { return !!classes[c]; } };
}
function fakeRow(key) {
  var row = el();
  row.dataset.jobKey = key;
  row.parts = { '.status-badge': el(), '.progress-text': el(), '.wama-progress-fill': el(),
                '.wama-eta': null, '.wama-queue-chip': null };
  row.querySelector = function (s) { return this.parts[s]; };
  row.appendChild = function (child) {
    var parts = this.parts;
    parts['.wama-queue-chip'] = child;
    child.remove = function () { parts['.wama-queue-chip'] = null; };
  };
  return row;
}
function fakeBlock(rows) {
  return { isConnected: true, dataset: { jobsBlock: '1' },
           querySelector: function (sel) {
             var key = sel.match(/data-job-key="([^"]+)"/)[1];
             return rows.filter(function (r) { return r.dataset.jobKey === key; })[0] || null; },
           querySelectorAll: function (sel) {
             return rows.filter(function (r) {
               return sel.indexOf(':not') === -1 || r.dataset.terminal !== '1'; }); } };
}
"""


def common_paint(served) -> str:
    """The SERVED common painter of a progress block (`WamaApp.paintProgress`,
    `progressBlockHtml` — 2026-11-06, extracted from the chat) grafted onto the fake `WamaApp`: the
    real brick paints, and it still reads the state's label and colour on `WamaApp`, so the fake's
    markers keep proving that no table is written again."""
    return ("var __fake = window.WamaApp;\n"
            + (served / 'wama-app-base.js').read_text(encoding='utf-8')
            + "\n__fake.paintProgress = window.WamaApp.paintProgress;"
              "\n__fake.progressBlockHtml = window.WamaApp.progressBlockHtml;"
              "\n__fake.isOpenStatus = window.WamaApp.isOpenStatus;"
              "\nwindow.WamaApp = __fake;")


class ChatFollowsTheJobsTest(SimpleTestCase):
    """The served chat paints each job like its card and stops following once all are over, asking
    the bell for its relay at the moment one ends (V8)."""

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER)
        ctx.eval(common_paint(served))
        for name in ('wama-schedule.js', 'wama-assistant-chat.js'):
            ctx.eval((served / name).read_text(encoding='utf-8'))
        ctx.eval("""
            var chat = Object.create(WamaAssistantChat._Chat.prototype);
            chat.cfg = { jobsUrl: '/api/ai-chat/jobs/' };
            var a = fakeRow('describer:1'), b = fakeRow('describer:2');
            var block = fakeBlock([a, b]);
            chat.followJobs(block);
        """)
        return ctx

    def _read(self, ctx, expr):
        return json.loads(ctx.eval('JSON.stringify(%s)' % expr))

    def test_a_waiting_job_carries_the_queue_chip_of_its_card_and_a_running_one_moves(self):
        ctx = self._ctx()
        ctx.eval("""chat.updateJobs('1', [
            {family: 'describer', id: 1, status: 'PENDING', progress: 0, terminal: false,
             queue: {state: 'queued', ahead: 3, expectedStart: '2026-10-20T10:00:00',
                     expectedEnd: '2026-10-20T10:05:00', durationSource: 'measured'}},
            {family: 'describer', id: 2, status: 'RUNNING', progress: 42, terminal: false,
             queue: {state: 'running', ahead: 0}}]);""")
        # The state's label and colour are WamaApp's, never a table of the chat.
        self.assertEqual(['label:PENDING', 'badge status-badge badge:PENDING'], self._read(
            ctx, "[a.parts['.status-badge'].textContent, a.parts['.status-badge'].className]"))
        chip = self._read(ctx, "a.parts['.wama-queue-chip'] && a.parts['.wama-queue-chip'].innerHTML")
        self.assertIn('En file · 3 tâches avant', chip or '', 'the chip of the card (WamaSchedule)')
        self.assertIsNone(self._read(ctx, "b.parts['.wama-queue-chip']"),
                          'a running entry has no queue chip, like on its card')
        self.assertEqual(['42%', '42%', True], self._read(
            ctx, "[b.parts['.progress-text'].textContent, b.parts['.wama-progress-fill'].style.width,"
                 " b.parts['.wama-progress-fill'].has('active')]"))
        self.assertEqual([], self._read(ctx, 'stopped'), 'still running: still followed')
        self.assertEqual(0, self._read(ctx, 'checked'))
        # 2026-12-24 : a task ahead has outlasted its expected duration — the line the assistant reads carries
        # no time then (`global_queue.place_of`), and the chip SAYS so rather than an hour that slips.
        ctx.eval("""chat.updateJobs('1', [
            {family: 'describer', id: 1, status: 'PENDING', progress: 0, terminal: false,
             queue: {state: 'queued', ahead: 1, startUnknown: true}}]);""")
        chip = self._read(ctx, "a.parts['.wama-queue-chip'] && a.parts['.wama-queue-chip'].innerHTML") or ''
        self.assertIn('En file · 1 tâche avant · début non prévisible', chip)
        self.assertNotIn('~', chip, 'no time is shown, and none is computed from a missing one')
        # Once it runs, its chip goes.
        ctx.eval("""chat.updateJobs('1', [
            {family: 'describer', id: 1, status: 'RUNNING', progress: 5, terminal: false,
             queue: {state: 'running', ahead: 0}}]);""")
        self.assertIsNone(self._read(ctx, "a.parts['.wama-queue-chip']"))

    def test_the_end_of_every_job_stops_the_follow_and_asks_the_bell(self):
        ctx = self._ctx()
        ctx.eval("""chat.updateJobs('1', [
            {family: 'describer', id: 1, status: 'SUCCESS', progress: 100, terminal: true, ok: true},
            {family: 'describer', id: 2, status: 'FAILURE', progress: 12, terminal: true, ok: false}]);""")
        self.assertEqual(['1'], self._read(ctx, 'stopped'))
        self.assertEqual(1, self._read(ctx, 'checked'), 'the relay is asked once, at the end')
        self.assertEqual(['label:SUCCESS', '100%', 'label:FAILURE'], self._read(
            ctx, "[a.parts['.status-badge'].textContent, a.parts['.progress-text'].textContent,"
                 " b.parts['.status-badge'].textContent]"))

    def test_the_follow_never_gives_up_but_stops_for_a_block_gone(self):
        """2026-11-06 : a bar of WAMA never gives up (`wama-global-progress.js`) — with the default
        of ten failed turns, a server restart froze the lines of the exchange for good. A block
        removed from the thread is no longer followed, the server answering or not."""
        ctx = self._ctx()
        self.assertTrue(self._read(ctx, 'pollerCfg.maxFails === Infinity'))
        ctx.eval("pollerCfg.onError('1', new Error('HTTP 502'));")
        self.assertEqual([], self._read(ctx, 'stopped'), 'a server restart is waited out')
        ctx.eval("block.isConnected = false; pollerCfg.onError('1', new Error('HTTP 502'));")
        self.assertEqual(['1'], self._read(ctx, 'stopped'))

    def test_a_job_line_mounts_the_common_face_viewer_at_its_preview_address(self):
        """2026-10-28 (Fabien : « intégrer la preview dans l'échange […] entrée/during/comparaison/
        sortie ») : the line mounts THE face viewer of the side panel (`WamaMediaPreview.faceViewer`),
        never a renderer of its own, and nothing without an address."""
        ctx = self._ctx()
        out = self._read(ctx, """(function () {
            var mounted = [];
            window.WamaMediaPreview = {faceViewer: function (host, url, opts) {
              var v = {host: host, url: url, opts: opts, refreshed: 0};
              v.refresh = function () { v.refreshed++; };
              mounted.push(v); return v; }};
            var row = el(); row.children = [];
            row.appendChild = function (c) { row.children.push(c); };
            row.dataset.jobStatus = 'RUNNING';
            chat.mountFaces(row, {preview_url: '/common/preview/describer/1/'});
            var bare = el(); bare.children = [];
            bare.appendChild = function (c) { bare.children.push(c); };
            chat.mountFaces(bare, {});
            var v = mounted[0];
            return [mounted.length, v.url, v.host.className, row.children.length, v.refreshed,
                    v.opts.compact, v.opts.status(), bare.children.length];
        })()""")
        self.assertEqual([1, '/common/preview/describer/1/', 'wcv3-preview wama-assistant-job-preview',
                          1, 1, True, 'RUNNING', 0], out)

    def test_a_new_job_line_carries_its_faces(self):
        """The line the chat BUILDS for a job mounts the faces (not only the helper called alone)."""
        ctx = self._ctx()
        out = self._read(ctx, """(function () {
            var mounted = [];
            window.WamaMediaPreview = {faceViewer: function (host, url) {
              mounted.push(url); return {refresh: function () {}}; }};
            function part() { var p = el(); p.remove = function () {}; return p; }
            document.createElement = function () {
              var r = el(); r.children = [];
              r.appendChild = function (c) { r.children.push(c); };
              r.querySelector = function () { return part(); };
              return r; };
            var row = chat.jobRow({family: 'describer', id: 3, status: 'RUNNING', progress: 0,
                                   terminal: false, label: 'photo.png',
                                   preview_url: '/common/preview/describer/3/'});
            return [mounted, row.children.map(function (c) { return c.className; }),
                    row.dataset.jobStatus, row._links.hidden];
        })()""")
        # The preview, then the place of its links UNDER it (hidden while it has none).
        self.assertEqual([['/common/preview/describer/3/'],
                          ['wcv3-preview wama-assistant-job-preview', 'small mt-1 wama-assistant-job-links'],
                          'RUNNING', True], out)

    def test_a_job_line_leads_to_its_card_and_offers_its_downloads_once_over(self):
        """2026-12-26 : the NAME of the line is the link to the page of its card ; under the preview,
        once the item is done, what its ⬇ gives (each format a score comes in) then the page — where
        the line of a lot has its own. Painted again only when they change."""
        ctx = self._ctx()
        out = self._read(ctx, """(function () {
            function node(tag) {
              var n = el(); n.tag = tag; n.children = []; n.attrs = {}; n.html = '';
              n.appendChild = function (c) { n.children.push(c); };
              n.setAttribute = function (k, v) { n.attrs[k] = v; };
              n.remove = function () {};
              n.heard = {};
              n.addEventListener = function (kind, f) { n.heard[kind] = f; };
              Object.defineProperty(n, 'innerHTML', {
                get: function () { return n.html; },
                set: function (v) { n.html = v; if (v === '') n.children = []; } });
              return n; }
            var name = node('span');
            document.createElement = function (tag) {
              var r = node(tag);
              r.querySelector = function (s) { return s === '.wama-assistant-job-name' ? name : node(); };
              return r; };
            function shown(zone) { return zone.children.map(function (c) {
              return [c.href, c.html.replace(/<[^>]*>/g, '').trim(), 'download' in c.attrs]; }); }
            var job = {family: 'describer', id: 3, status: 'RUNNING', progress: 10, terminal: false,
                       label: 'photo.png', page_url: '/describer/'};
            var row = chat.jobRow(job), zone = row._links;
            var running = [name.children.length, name.children[0].tag, name.children[0].href,
                           name.children[0].textContent, name.children[0].target, shown(zone), zone.hidden];
            // The click GOES to the card (the common gesture of the journal and the calendar) ; a
            // click meant for another tab, or a page without the brick, keeps the plain link.
            var went = [], stopped = 0;
            function click(link, more) {
              var event = {button: 0, preventDefault: function () { stopped += 1; }};
              Object.keys(more || {}).forEach(function (k) { event[k] = more[k]; });
              link.heard.click(event); }
            click(name.children[0]);
            window.WamaQueue = {openCard: function (url, id) { went.push([url, id]); }};
            click(name.children[0]);
            click(zone.children[0]);
            click(zone.children[0], {ctrlKey: true});
            click(zone.children[0], {button: 1});
            delete window.WamaQueue;
            job = {family: 'describer', id: 3, status: 'SUCCESS', progress: 100, terminal: true, ok: true,
                   label: 'photo.png', page_url: '/describer/', downloads: [
                     {label: 'Texte <brut>', url: '/describer/download/3/?format=txt'},
                     {label: 'Partition', url: '/d/3/?output=score&format=pdf',
                      formats: {pdf: '/d/3/?output=score&format=pdf', mid: '/d/3/?output=score&format=mid'}}]};
            chat.paintJob(row, job);
            var done = shown(zone), first = zone.children[0];
            chat.paintJob(row, job);
            var bare = chat.jobRow({family: 'describer', id: 4, status: 'RUNNING', progress: 0,
                                    terminal: false, label: 'sans page'});
            return {running: running, done: done, kept: zone.children[0] === first, hidden: zone.hidden,
                    went: went, stopped: stopped, files: zone.children.slice(0, -1).map(function (c) {
                      return !!c.heard.click; }),
                    escaped: zone.children[0].html, bare: [name.textContent, bare._links.hidden]};
        })()""")
        self.assertEqual([1, 'a', '/describer/', 'photo.png', None,
                          [['/describer/', "Ouvrir dans l'app", False]], False], out['running'])
        self.assertEqual([[['/describer/', 3], ['/describer/', 3]], 2], [out['went'], out['stopped']],
                         'the name and « Ouvrir dans l\'app » go to the CARD, in this tab ; nothing '
                         'without the brick, with ctrl or the middle button')
        self.assertEqual([False] * 4, out['files'], 'a download stays a download')
        self.assertEqual([['/describer/download/3/?format=txt', 'Texte &lt;brut&gt;', True],
                          ['/d/3/?output=score&format=pdf', 'Partition', True],
                          ['/d/3/?output=score&format=pdf', 'pdf', True],
                          ['/d/3/?output=score&format=mid', 'mid', True],
                          ['/describer/', "Ouvrir dans l'app", False]], out['done'])
        self.assertTrue(out['kept'], 'an unchanged line is not written again')
        self.assertFalse(out['hidden'])
        self.assertIn('Texte &lt;brut&gt;', out['escaped'], 'a label is text, never markup')
        self.assertEqual(['sans page', True], out['bare'], 'contre-épreuve : no address, the name alone')

    def test_every_change_of_state_replays_the_default_face(self):
        """Waiting → running : the PENDING face is followed ; running → done : the output — also for
        an app that publishes nothing while it computes (its follower stops without an end)."""
        ctx = self._ctx()
        out = self._read(ctx, """(function () {
            var refreshed = 0;
            a._faces = {refresh: function () { refreshed++; }};
            var seen = [];
            [['PENDING', false], ['PENDING', false], ['RUNNING', false], ['RUNNING', false],
             ['SUCCESS', true]].forEach(function (s) {
              chat.paintJob(a, {family: 'describer', id: 1, status: s[0], progress: 0,
                                terminal: s[1], ok: s[1]});
              seen.push(refreshed);
            });
            return seen;
        })()""")
        self.assertEqual([0, 0, 1, 1, 2], out, 'the first paint and an unchanged state replay nothing')

    def _block_of(self, ctx, jobs):
        """Builds the block of a reply with the served `jobsBlock`; gives what the Poller started."""
        return self._read(ctx, """(function () {
            started.length = 0;
            function part() { var p = el(); p.remove = function () {}; return p; }
            document.createElement = function () {
              var r = el();
              r.appendChild = function () {};
              r.querySelector = function () { return part(); };
              return r; };
            chat.jobsBlock(%s);
            return started;
        })()""" % json.dumps(jobs))

    def test_a_block_already_over_shows_its_lines_without_following_them(self):
        """2026-11-04: a reply's block may hold items already over (faster than the reply, or a
        reloaded thread). They are shown, and nothing polls the server for them."""
        ctx = self._ctx()
        over = {'family': 'describer', 'id': 4, 'status': 'SUCCESS', 'progress': 100,
                'terminal': True, 'ok': True}
        self.assertEqual([], self._block_of(ctx, [over]))
        running = dict(over, id=5, status='RUNNING', progress=10, terminal=False, ok=False)
        self.assertEqual(1, len(self._block_of(ctx, [over, running])), 'one running: followed')

    def test_the_links_the_reply_checks_are_the_links_it_makes_clickable(self):
        """2026-11-04: the status gives RELATIVE `/media/` addresses, the reply writes them as
        `[📥 Télécharger](/media/…)`, and the chat only linked http(s) — the user read raw
        Markdown. The chat links what `assistant_engine._URL_IN_TEXT` checks, nothing else."""
        ctx = self._ctx()

        def html(text):
            return self._read(ctx, 'WamaAssistantChat._toHtml(%s)' % json.dumps(text))

        self.assertEqual('<p><a href="/media/users/1/out.png" target="_blank" rel="noopener">📥 Télécharger</a></p>',
                         html('[📥 Télécharger](/media/users/1/out.png)'))
        self.assertIn('<a href="https://wama.example/media/a.txt"', html('[a](https://wama.example/media/a.txt)'))
        # Counter-checks: an address the check does not see, or one that would leave the attribute.
        self.assertNotIn('<a ', html('[x](/transcriber/download/1/)'))
        self.assertNotIn('<a ', html('[x](javascript:alert(1))'))
        self.assertNotIn('<a ', html('[x](/media/a" onmouseover="alert(1))'))
        self.assertNotIn('<a ', html('[x](https://a.example/" onmouseover="alert(1))'))

    def test_the_chat_links_with_the_address_pattern_of_the_reply_check(self):
        """One list of what an address is, declared by the reply check (`_URL_IN_TEXT`); the chat
        keeps a copy that must stay equal — a laxer copy would link what the check never saw."""
        import re
        from wama.common.services.assistant_engine import _URL_IN_TEXT
        js = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
              / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        copy = re.search(r"var LINK = /\\\[\(\[\^\\\]\]\+\)\\\]\\\(\((.+)\)\\\)/g;", js).group(1)
        self.assertEqual(_URL_IN_TEXT.pattern.replace("\\'", "'"), copy.replace('\\/', '/'))

    def _html(self, ctx, text):
        return self._read(ctx, 'WamaAssistantChat._toHtml(%s)' % json.dumps(text))

    def test_a_reply_is_laid_out_as_the_documents_of_wama_are(self):
        """2026-12-26 (Fabien : « les tableaux sont affichés en markdown sans être mis en forme »). The page
        lays a reply out itself, since it writes itself ; it must say what THE Markdown of WAMA says
        (`docs_catalog.render_markdown`) — measured that day on 583 real replies, 573 alike."""
        import html as entities
        import re

        from wama.common.docs_catalog import render_markdown

        def shape(html):
            html = re.sub(r'</?div[^>]*>| (?:id|target|rel|class)="[^"]*"|</?p>', '', html)
            return re.sub(r'\s+', '', entities.unescape(html.replace(' />', '>').replace('<br>', '\n')))
        ctx = self._ctx()
        for text in ('# Titre\n\n## Second ##\ntexte **gras**, *penché*, `a|b` et ~~barré~~',
                     '| A | B |\n|:--|--:|\n| **1** | `x` \\| y |\n| seul |\n\nsuite',
                     '- un\n- deux\n  - dedans\n\n1. a\n2. b\n\ntexte\n\n3. c',
                     '1. pas\n\n   ```bash\n   ls -l\n     x\n   ```\n2. suivant',
                     '> cité\n> encore\n\n---\n\n```\n<b>**brut**</b>\n```',
                     'wama/common/_a_b.py et 2 * 3 * 4, mot_a_mot, \\*libre\\*', 'un nom_a_ fin', '***fort*** et **a** *b*'):
            with self.subTest(text=text):
                self.assertEqual(shape(render_markdown(text)['html']), shape(self._html(ctx, text)))

    def test_what_a_reply_writes_never_becomes_a_tag(self):
        import re
        ctx, bad = self._ctx(), '<img src=x onerror=alert(1)>'
        for text in (bad, f'# {bad}', f'- {bad}', f'> {bad}', f'`{bad}`', f'```{bad}\n{bad}\n```', f'**{bad}**',
                     f'| {bad} | b |\n|---|---|\n| {bad} | [x](https://a.example/{bad}) |', f'[{bad}](/media/a)', '\x00' + bad,
                     '[a](/media/x_y_z*b*)'):
            with self.subTest(text=text):
                html = self._html(ctx, text)
                self.assertNotIn('<img', html)
                self.assertFalse(re.search(r'<[^>]*onerror', html), html)
                self.assertFalse(re.search(r'href="[^"]*<', html), html)

    def test_a_reply_still_being_written_is_always_a_closed_page(self):
        """Every fragment is laid out again : a table, a code block or a list cut anywhere never leaves a
        tag open, and a deep nesting ends."""
        import re
        ctx = self._ctx()
        text = '## T\n- **a**\n  1. b `c`\n\n| x | y |\n|---|:-:|\n| *1* | 2 |\n\n```py\nz\n```\n> fin [l](/media/a)'
        for cut in [text[:i] for i in range(len(text) + 1)] + ['>' * 5000 + ' x', '~~~~^^^^\nTypeError: x\n**a**']:
            html = self._html(ctx, cut)
            opened = []
            for close, tag in re.findall(r'<(/?)([a-z0-9]+)', html):
                if tag in ('br', 'hr'):
                    continue
                self.assertTrue(not close or (opened and opened[-1] == tag), (cut[-40:], html[-200:]))
                opened.pop() if close else opened.append(tag)
            self.assertEqual([], opened, cut[-40:])
        self.assertIn('<strong>a</strong>', html, 'the underline of a Python trace opens no code block')

    def test_copy_and_listen_take_the_reply_as_it_was_written(self):
        """The layout drops the numbers of a list and the bars of a table, that the voice knows how to read."""
        ctx, text = self._ctx(), '1. a\n\n| x | y |\n|---|---|\n| 1 | 2 |'
        ctx.eval('var said = {}; chat.fill(said, %s);' % json.dumps(text))
        self.assertIn('<table>', self._read(ctx, 'said.innerHTML'))
        self.assertEqual(text, self._read(ctx, 'chat.textOf(said)'))

    def test_an_item_no_longer_served_stops_and_says_so(self):
        ctx = self._ctx()
        ctx.eval("""chat.updateJobs('1', [
            {family: 'describer', id: 1, status: 'SUCCESS', progress: 100, terminal: true, ok: true}]);""")
        self.assertEqual('Introuvable', self._read(ctx, "b.parts['.status-badge'].textContent"))
        self.assertEqual(['1'], self._read(ctx, 'stopped'))


#: A batch line answering the selectors `paintBatch`/`showChild` use, a list whose options are
#: cleared like a real one, and a face viewer that records what it mounts.
FAKE_BATCH = r"""
var mounted = [];
window.WamaMediaPreview = {
  releaseMedia: function () {},
  faceViewer: function (host, url, opts) {
    var v = {url: url, opts: opts, refreshed: 0, stopped: 0};
    v.refresh = function () { v.refreshed++; };
    v.stop = function () { v.stopped++; };
    mounted.push(v); return v; }};
document.createElement = function () { return el(); };
function fakeBatchRow(key) {
  var row = el();
  row.dataset.jobKey = key;
  var list = el();
  list.options = [];
  list.appendChild = function (o) { list.options.push(o); };
  Object.defineProperty(list, 'innerHTML', {set: function () { list.options = []; }, get: function () { return ''; }});
  var parts = {'.wama-assistant-batch-child': list};
  ['.status-badge', '.progress-text', '[data-batch-field="success_count"]', '[data-batch-field="running_count"]',
   '[data-batch-field="failure_count"]', '[data-batch-field="total"]', '.wama-progress-fill', '.wama-eta',
   '.wama-assistant-batch-zip', '.wama-assistant-batch-page', '.wama-assistant-batch-follow',
   '[data-batch-step="-1"]', '[data-batch-step="1"]', '.wama-assistant-job-preview'].forEach(function (s) {
    parts[s] = el(); });
  var shows = ['success_count', 'running_count', 'failure_count'].map(function (k) {
    var s = el(); s.dataset.batchShow = k; return s; });
  row.parts = parts;
  row.querySelector = function (s) { return parts[s]; };
  row.querySelectorAll = function (s) { return s === '[data-batch-show]' ? shows : []; };
  row._batch = {family: 'describer', follow: true, shown: null, children: {}, order: []};
  return row;
}
function child(id, status) {
  return {id: id, label: 'f' + id + '.png', status: status, progress: status === 'SUCCESS' ? 100 : 10,
          terminal: status === 'SUCCESS' || status === 'FAILURE', ok: status === 'SUCCESS',
          preview_url: '/common/preview/describer/' + id + '/'};
}
function batch(statuses, terminal) {
  var items = statuses.map(function (s, i) { return child(i + 1, s); });
  var count = function (s) { return statuses.filter(function (x) { return x === s; }).length; };
  return {kind: 'batch', family: 'describer', id: 9, label: 'Lot', status: terminal ? 'FAILURE' : 'RUNNING',
          terminal: terminal, total: items.length,
          counts: {success: count('SUCCESS'), running: count('RUNNING'), failure: count('FAILURE')},
          progress: Math.round(100 * count('SUCCESS') / items.length), items: items,
          download_url: count('SUCCESS') ? '/describer/batch/9/download/' : '', page_url: '/describer/'};
}
"""


class ChatContinuesTheVoiceTest(ChatFollowsTheJobsTest):
    """2026-12-05 : le chat de la page d'arrivée donne à la voix la réponse ENTIÈRE du dernier tour
    fini (`continueVoice`, appelé par `render`) — jamais un avis, jamais une réponse en cours."""

    def _said(self, entries, running='null'):
        ctx = self._ctx()
        ctx.eval("var heard = []; window.WamaAssistantVoice = { continueReply: function (t) { heard.push(t); } };"
                 "chat.continueVoice(%s, %s);" % (entries, running))
        return self._read(ctx, 'heard')

    def test_the_last_answer_is_given_to_the_voice(self):
        self.assertEqual(['réponse'], self._said(
            "[{type: 'assistant', content: 'avant'}, {type: 'user', content: 'q'},"
            " {type: 'assistant', content: 'réponse'}, {type: 'assistant', notice: true, content: 'avis'}]"))

    def test_a_long_end_of_task_is_said_by_its_beginning_only(self):
        """2026-12-27: whole in the thread since the day before, a report was read aloud to its last line."""
        ctx = self._ctx()
        ctx.eval("var heard = [], quiet = {speak: function (t) { heard.push(t); }, isSpeaking: function () {"
                 " return false; }}; window.WamaAssistantVoice = quiet; chat.bubble = function () { return el(); };"
                 "chat.dropGreeting = chat.scrollToEnd = function () {}; chat.isBusy = function () { return false; };"
                 "chat.feed = {appendChild: function () {}};"
                 "var long = new Array(2000).join('Une phrase. ');"
                 "chat.tellFollowUp({response: long}, true); chat.tellFollowUp({response: 'court'}, true);"
                 "var said = chat.tellTurnFollowUps([{response: long}, {response: 'court'}]);")
        for spoken in (self._read(ctx, 'heard'), self._read(ctx, 'said')):
            self.assertLess(len(spoken[0]), 1300)
            self.assertTrue(spoken[0].endswith('La suite est écrite dans la discussion.'))
            self.assertEqual('court', spoken[1])

    def test_nothing_while_an_answer_is_still_running(self):
        self.assertEqual([], self._said("[{type: 'assistant', content: 'réponse'}]", running="{id: 1}"))

    def test_render_hands_it_over(self):
        """`render` appelle bien ce relais (sans lui, la suite ne se dirait jamais)."""
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        render = source[source.index('Chat.prototype.render = function'):]
        render = render[:render.index('\n  };\n')]
        self.assertIn('this.continueVoice(entries, running);', render)


class ChatShowsALaunchedBatchTest(SimpleTestCase):
    """2026-11-05 : the served chat shows a launched batch as ONE line — the bar and counts of its
    batch card, ONE preview (the common face viewer, all its faces) that follows the last child over,
    a list and ◀ ▶ to choose a child, the ZIP and the batch in the app (V8)."""

    _ctx = ChatFollowsTheJobsTest._ctx
    _read = ChatFollowsTheJobsTest._read

    def _batch_ctx(self):
        ctx = self._ctx()
        ctx.eval(FAKE_BATCH)
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
        ctx.eval((served / 'wama-eta.js').read_text(encoding='utf-8'))
        ctx.eval("var row = fakeBatchRow('batch:describer:9'); chat.jobBlocks['1'] = fakeBlock([row]);")
        return ctx

    def test_the_preview_follows_the_last_child_over_until_a_child_is_chosen(self):
        ctx = self._batch_ctx()
        ctx.eval("chat.paintBatch(row, batch(['SUCCESS', 'RUNNING', 'RUNNING'], false));")
        self.assertEqual(['/common/preview/describer/1/'], self._read(ctx, 'mounted.map(function (v) { return v.url; })'),
                         'nothing over yet but the first: its faces')
        # The bar and counts of the batch card; the ETA is the batch ticker's (`data-eta-ids`).
        self.assertEqual(['1/3', '33%', '1', '2', '0', '3', True, 'chat:describer:1,chat:describer:2,chat:describer:3'],
                         self._read(ctx, """[row.parts['.progress-text'].textContent,
                             row.parts['.wama-progress-fill'].style.width,
                             String(row.parts['[data-batch-field="success_count"]'].textContent),
                             String(row.parts['[data-batch-field="running_count"]'].textContent),
                             String(row.parts['[data-batch-field="failure_count"]'].textContent),
                             String(row.parts['[data-batch-field="total"]'].textContent),
                             row.querySelectorAll('[data-batch-show]')[2].hidden,
                             row.parts['.wama-eta'].dataset.etaIds]"""))
        self.assertEqual(['f1.png · label:SUCCESS', 'f2.png · label:RUNNING', 'f3.png · label:RUNNING'],
                         self._read(ctx, "row.parts['.wama-assistant-batch-child'].options.map(function (o) { return o.textContent; })"))
        # A child ends: its preview REPLACES the previous one.
        ctx.eval("chat.updateJobs('1', [batch(['SUCCESS', 'SUCCESS', 'RUNNING'], false)]);")
        self.assertEqual(['/common/preview/describer/1/', '/common/preview/describer/2/'],
                         self._read(ctx, 'mounted.map(function (v) { return v.url; })'))
        self.assertEqual(1, self._read(ctx, 'mounted[0].stopped'), 'the previous viewer stops')
        # The user chooses the first: the follow stops, the next end does not move the preview.
        ctx.eval("chat.showChild(row, 1, false);")
        ctx.eval("chat.updateJobs('1', [batch(['SUCCESS', 'SUCCESS', 'FAILURE'], true)]);")
        self.assertEqual('/common/preview/describer/1/', self._read(ctx, 'mounted[mounted.length - 1].url'))
        self.assertEqual([False, '1'], self._read(
            ctx, "[row.parts['.wama-assistant-batch-follow'].hidden, row.parts['.wama-assistant-batch-child'].value]"))
        # The viewer walks the children like the cards of a queue.
        self.assertEqual({'urls': ['/common/preview/describer/1/', '/common/preview/describer/2/',
                                   '/common/preview/describer/3/'], 'index': 0},
                         self._read(ctx, """(function () { var s = mounted[mounted.length - 1].opts.sequence();
                                            return {urls: s.urls, index: s.index}; })()"""))
        # Over: the follow stops and the bell is asked once — the end of the batch is told then.
        self.assertEqual((['1'], 1), (self._read(ctx, 'stopped'), self._read(ctx, 'checked')))
        self.assertEqual(['/describer/batch/9/download/', False, '/describer/', True, ''], self._read(
            ctx, """[row.parts['.wama-assistant-batch-zip'].href, row.parts['.wama-assistant-batch-zip'].hidden,
                     row.parts['.wama-assistant-batch-page'].href, row.parts['.wama-progress-fill'].has('is-frozen'),
                     row.parts['.wama-eta'].dataset.etaIds]"""))

    def test_the_preview_shows_the_child_that_ended_last_not_the_last_of_the_list(self):
        ctx = self._batch_ctx()
        ctx.eval("chat.paintBatch(row, batch(['RUNNING', 'RUNNING', 'SUCCESS'], false));")
        ctx.eval("chat.paintBatch(row, batch(['SUCCESS', 'RUNNING', 'SUCCESS'], false));")
        self.assertEqual(['/common/preview/describer/3/', '/common/preview/describer/1/'],
                         self._read(ctx, 'mounted.map(function (v) { return v.url; })'))

    def test_the_batch_line_is_played_on_the_served_page_every_night(self):
        """The served chain (the chat, the face viewer, the viewer's sequence) is played in a browser
        by `common.preview_chat_batch` — V8 holds the rules, the gesture holds the wiring."""
        from wama.common.services import nightly_tests
        from wama.common.services.ui_smoke_preview import register_preview_scenarios
        register_preview_scenarios()
        self.assertIn('common.preview_chat_batch', {s.id for s in nightly_tests.REGISTRY})

    def test_the_child_to_follow_is_the_last_over_then_the_one_running(self):
        out = self._read(self._ctx(), """(function () {
            var f = WamaAssistantChat._latestChild;
            function b(st, last) {
              var children = {}, order = [];
              st.forEach(function (s, i) { children[i + 1] = {status: s, terminal: s === 'SUCCESS' || s === 'FAILURE'};
                                            order.push(i + 1); });
              return {children: children, order: order, lastEnded: last};
            }
            return [f(b(['SUCCESS', 'FAILURE', 'RUNNING'])), f(b(['PENDING', 'AWAITING_RESOURCES', 'RUNNING'])),
                    f(b(['PENDING', 'PENDING'])), f(b(['SUCCESS', 'SUCCESS'], 1)), f(b([]))];
        })()""")
        self.assertEqual([2, 2, 1, 1, None], out)

    def test_a_block_routes_each_line_by_its_kind(self):
        ctx = self._ctx()
        out = self._read(ctx, """(function () {
            var kinds = [];
            chat.batchRow = function () { kinds.push('batch'); return el(); };
            chat.moreRow = function () { kinds.push('more'); return el(); };
            chat.jobRow = function () { kinds.push('job'); return el(); };
            started.length = 0;
            var block = el(); block.appendChild = function () {};
            document.createElement = function () { return block; };
            chat.jobsBlock([{kind: 'batch', family: 'describer', id: 9, terminal: false},
                            {family: 'describer', id: 1, terminal: true},
                            {kind: 'more', family: 'describer', count: 2, terminal: true}]);
            return [kinds, started.length];
        })()""")
        self.assertEqual([['batch', 'job', 'more'], 1], out)

    def test_the_line_beyond_the_followed_ones_leads_to_their_queue(self):
        ctx = self._ctx()
        out = self._read(ctx, """(function () {
            document.createElement = function () { var e = el(); e.children = [];
              e.appendChild = function (c) { e.children.push(c); }; return e; };
            var row = chat.moreRow({kind: 'more', family: 'describer', count: 2, page_url: '/describer/'});
            return [row.dataset.jobKey === undefined, row.children[0].href, row.children[0].textContent];
        })()""")
        self.assertEqual([True, '/describer/', '+ 2 autres — ouvrir la file'], out,
                         'not followed (no key), a link to the queue')

    def test_the_face_viewer_walks_a_sequence_of_addresses_like_cards(self):
        """The viewer opened from a batch line walks its children (`openSequence`, the gesture of the
        file manager) — the neighbour loaded by ADDRESS on the face being looked at, by the same rule
        as a card's neighbours (`_loadCard`)."""
        from py_mini_racer import MiniRacer
        from .tests_cap_from_js import FAKE_DOM
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'media-preview.js'
        brick = served.read_text(encoding='utf-8')
        v8 = MiniRacer()
        v8.eval(FAKE_DOM + 'var fetched = []; function fetch(u) { fetched.push(u); '
                           'return {then: function () { return {then: function () {}}; }}; }')
        v8.eval(brick)
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var P = window.WamaMediaPreview, moved = [];
            var walk = P.addressSequence({urls: ['/p/1/', '/p/2/'], index: 1,
                                          onMove: function (i) { moved.push(i); }}, {side: 'output'});
            walk.load(0, 'output');
            walk.onMove(0);
            return [walk.count, walk.index, walk.data.side, fetched, moved,
                    P.addressSequence({urls: ['/p/1/']}, {}), P.addressSequence(null, {})];
        })())"""))
        self.assertEqual([2, 1, 'output', ['/p/1/?side=output'], [0], None, None], out)
        viewer = brick[brick.index('function faceViewer('):]
        opener = viewer[viewer.index('function open()'):viewer.index('function attach(')]
        self.assertIn('if (walk) openSequence(walk);', opener)
        self.assertIn('else openForCard(m, opts.card || null, 0);', opener, 'without a sequence: the cards')
        load_card = brick[brick.index('function _loadCard('):brick.index('function _loadAddress(')]
        self.assertIn('return _loadAddress(', load_card, 'one rule for a card and an address')
