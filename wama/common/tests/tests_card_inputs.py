"""THE FILES OF AN EXISTING CARD — `services/card_inputs`, its route and its two tools (2026-12-31).

The contract, on the declarations of every app: a card whose file is replaced is, its settings aside,
the card that would have been born with that file. What the card KNOWS of its file (name, size, length,
dimensions, nature, pages) is read again; the former file is released; the present result stays.
"""
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from wama.common import app_registry
from wama.common.services import card_inputs
from wama.common.tests.tests_port_fields import _corpus_capabilities
from wama.common.utils import app_modes
from wama.common.utils.media_paths import ReceivedInput

#: What a card keeps that is not said of its file, whatever the app.
NOT_THE_FILE = {'id', 'uuid', 'order', 'queue_order', 'row_index'}


def _bytes_of(name: str) -> bytes:
    """A REAL file of this name — `a.*` and `b.*` differ by what a card reads of them."""
    import io
    big = os.path.basename(name).startswith('b')
    ext = os.path.splitext(name)[1]
    if ext == '.wav':
        from wama.common.services.ui_smoke import _pcm_wav
        rate = 16000 if big else 8000
        return _pcm_wav(b'\x00\x00' * rate * (3 if big else 1), rate)
    if ext == '.png':
        from PIL import Image
        out = io.BytesIO()
        Image.new('RGB', (96, 64) if big else (32, 48), 'red').save(out, 'PNG')
        return out.getvalue()
    if ext == '.pdf':
        import fitz
        with fitz.open() as pdf:
            for _page in range(3 if big else 1):
                pdf.new_page(width=200, height=200)
            return pdf.tobytes()
    return ('Bonjour à tous, voici un texte plus long que le premier.' if big else 'Bonjour.').encode()


#: The file a port of this nature is given here. A nature missing from it is not exercised — said below.
SAMPLES = {'audio': '.wav', 'image': '.png', 'document': '.txt'}


def _deposit_url(app, domain) -> str:
    from django.urls import reverse

    from wama.common.manifests.codegen.urls_gen import served_route
    prefix = app_modes.route_prefix(app, domain)
    return reverse(f"{app}:{served_route(app, 'upload', prefix=f'{prefix}_' if prefix else '')}")


class _Cards(TestCase):
    """Cards deposited by the gesture of their app, on a throw-away media folder and the versioned corpus."""

    def temp_file(self, name):
        """`name` in the account's own temporary files ; its path, as the assistant gives it."""
        folder = os.path.join(self.media, 'users', str(self.user.pk), 'temp')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), 'wb') as out:
            out.write(_bytes_of(name))
        return f'users/{self.user.pk}/temp/{name}'

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser('card_inputs_test', 'ci@test.local', 'x')

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        corpus = _corpus_capabilities()
        for patch in (override_settings(MEDIA_ROOT=self.media),
                      mock.patch.object(app_registry, 'app_model_capabilities',
                                        lambda app_id: list(corpus.get(app_id, []))),
                      mock.patch('wama.common.utils.console_utils.push_console_line')):
            patch.enable() if hasattr(patch, 'enable') else patch.start()
            self.addCleanup(patch.disable if hasattr(patch, 'disable') else patch.stop)
        self.client.force_login(self.user)

    def upload(self, name):
        return SimpleUploadedFile(name, _bytes_of(name))

    def received(self, name):
        return [ReceivedInput(name, self.upload(name))]

    def born(self, app, domain, port, name, **others):
        """The card the deposit view of `app` creates from the file `name` given to `port` (`others` : the
        files of its other ports)."""
        from wama.common.utils.detail_registry import DetailRegistry
        model = DetailRegistry.get(app_modes.domain_surface(app, domain) or app)['model']
        known = set(model.objects.values_list('pk', flat=True))
        response = self.client.post(_deposit_url(app, domain), {
            port: self.upload(name), **{one: self.upload(file) for one, file in others.items()}})
        made = model.objects.exclude(pk__in=known)
        self.assertEqual(1, made.count(), f'{app}/{domain}/{port} : {response.status_code} '
                                          f'{response.content[:200]!r}')
        return made.get()


def _real_ports():
    """Each `(app, domain, port, extension)` of the real apps whose card is born of ONE work file."""
    for app in sorted(app_registry.APP_CATALOG):
        if app[-3:-2] == '_':
            continue
        for domain in [d['id'] for d in app_modes.get_domains(app)]:
            for port in app_registry.card_input_ports(app, domain):
                if port.get('group') != 'travail' or port.get('id') == 'work_result':
                    continue
                for nature in app_registry.file_natures(port):
                    ext = SAMPLES.get(nature)
                    if ext and app_registry.port_takes(app, [nature], f'x{ext}'):
                        yield app, domain, port, ext


#: What a card needs BESIDE the port under test to be born at all (« an avatar AND what it says »).
COMPANIONS = {('avatarizer', 'work_audio'): {'work_image': 'c.png'}, ('avatarizer', 'work_image'): {'work_audio': 'c.wav'}}
#: Not born here, with the reason ; can only shrink.
NOT_BORN_HERE = {
    ('composer', 'work_audio'): 'its « auto » needs an installed model that covers a song ; its replacement is kept '
                                'by `composer/tests_extract_score`, which declares that catalogue',
}


class ReplacedIsLikeBornWithItTest(_Cards):

    def test_a_card_whose_file_is_replaced_is_the_card_born_with_that_file(self):
        from django.db.models import DateTimeField, FileField
        seen = set()
        for app, domain, port, ext in _real_ports():
            if (app, port['id']) in NOT_BORN_HERE:
                continue
            with self.subTest(app=app, domain=domain, port=port['id'], ext=ext):
                beside = COMPANIONS.get((app, port['id']), {})
                first = self.born(app, domain, port['id'], f'a{ext}', **beside)
                wanted = self.born(app, domain, port['id'], f'b{ext}', **beside)
                card_inputs.change(first, port['id'], self.received(f'b{ext}'), user=self.user)
                settings_ = {p.get('name') for p in app_modes.element_schema(first)}
                for field in type(first)._meta.concrete_fields:
                    if (field.is_relation or field.name in NOT_THE_FILE or field.name in settings_
                            or isinstance(field, (FileField, DateTimeField))):
                        continue
                    self.assertEqual(getattr(wanted, field.name), getattr(first, field.name), field.name)
                seen.add(app)
        self.assertGreaterEqual(len(seen), 8, f'measured on {sorted(seen)} only')


class ReplacingAFileTest(_Cards):
    """On one card, what the gesture promises — the Reader: one work file, a name, pages, a pipeline."""

    def reading(self, name='a.pdf', **fields):
        card = self.born('reader', 'lecture', 'work_file', name)
        if fields:
            type(card).objects.filter(pk=card.pk).update(**fields)
            card.refresh_from_db()
        return card

    def url(self, card):
        return f'/common/api/card/reader/{card.pk}/inputs/'

    def test_the_former_file_stays_on_the_disk_and_is_released(self):
        from wama.common.models import ReleasedFile
        card = self.reading()
        former = card.input_file.path
        card_inputs.change(card, 'work_file', self.received('b.pdf'), user=self.user)
        self.assertTrue(os.path.exists(former))
        self.assertTrue(ReleasedFile.objects.filter(path__endswith=os.path.basename(former)).exists())
        self.assertNotEqual(former, card.input_file.path)

    def test_the_result_stays_and_the_step_that_read_the_file_becomes_stale_and_says_why(self):
        from wama.common.services import process_runs
        from wama.common.services.process_pipeline import pipeline_of
        card = self.reading(status='SUCCESS', result_text='lu')
        pipeline = pipeline_of(card)
        spec = pipeline.spec('read')
        process_runs.lines(card).delete()
        process_runs.start(card, 'read', process_key='read', settings_snapshot=pipeline.snapshot(spec, card))
        row = process_runs.line(card, 'read')
        self.assertIsNotNone(row)
        type(row).objects.filter(pk=row.pk).update(status='SUCCESS')
        card_inputs.change(card, 'work_file', self.received('b.pdf'), user=self.user)
        card = type(card).objects.get(pk=card.pk)
        self.assertEqual('lu', card.result_text)
        pipeline.refresh(card)
        self.assertEqual('STALE', process_runs.line(card, 'read').status)
        why = pipeline.stale_reasons(card, pipeline.rows(card))['read']
        self.assertIn('b', why['title'])
        self.assertIn('.pdf', why['title'])

    def test_nothing_changes_on_a_running_card(self):
        card = self.reading(status='RUNNING')
        former = card.input_file.name
        answer = self.client.post(self.url(card), {'work_file': self.upload('b.pdf')})
        self.assertEqual(409, answer.status_code)
        self.assertIn('arrêtez', answer.json()['error'])
        card.refresh_from_db()
        self.assertEqual(former, card.input_file.name)

    def test_several_files_on_a_card_of_one_file_change_nothing_and_offer_new_cards(self):
        card = self.reading()
        answer = self.client.post(self.url(card), {'work_file': [self.upload('b.pdf'), self.upload('b.png')]})
        self.assertEqual((409, True), (answer.status_code, answer.json()['new_cards']))
        card.refresh_from_db()
        self.assertEqual(1, card.page_count)

    def test_a_file_the_entry_does_not_take_is_refused_by_its_name(self):
        answer = self.client.post(self.url(self.reading()), {'work_file': self.upload('b.wav')})
        self.assertEqual(409, answer.status_code)
        self.assertIn('b.wav', answer.json()['error'])

    def test_the_card_of_someone_else_is_not_found(self):
        card = self.reading()
        other = get_user_model().objects.create_user('card_inputs_other', password='x')
        self.client.force_login(other)
        self.assertEqual(404, self.client.post(self.url(card), {'work_file': self.upload('b.pdf')}).status_code)

    def test_the_route_reads_what_it_wrote(self):
        card = self.reading()
        self.client.post(self.url(card), {'work_file': self.upload('b.pdf')})
        ports = {p['id']: p for p in self.client.get(self.url(card)).json()['ports']}
        self.assertTrue(ports['work_file']['replaceable'])
        self.assertEqual(['b.pdf'], [os.path.splitext(f['name'])[0][:1] + '.pdf' for f in ports['work_file']['files']])

    def test_the_tab_shows_the_ports_of_the_entry_card_with_what_the_card_holds(self):
        card = self.reading()
        answer = self.client.get(self.url(card), {'pane': 1}).json()
        self.assertIn('data-port-pane="work_file"', answer['html'])
        self.assertIn('Une seule card : celle-ci.', answer['html'])
        self.assertNotIn('data-wama-ports', answer['html'], 'the page reads the ports of its entry cards only')
        self.assertNotIn('html', self.client.get(self.url(card)).json())
        shown = {p['id']: p for p in answer['ports']}['work_file']['files'][0]
        self.assertEqual(('application/pdf', card.input_file.size), (shown['mime_type'], shown['size']))
        self.assertTrue(shown['url'])

    def test_several_ports_change_together_or_not_at_all(self):
        card = self.born('describer', 'description', 'work_file', 'a.png')
        url = f'/common/api/card/describer/{card.pk}/inputs/'
        former = card.input_file.name
        refused = self.client.post(url, {'work_file': self.upload('b.png'), 'context_document': self.upload('b.wav')})
        self.assertEqual(409, refused.status_code)
        card.refresh_from_db()
        self.assertEqual(former, card.input_file.name, 'one refused file: the card is as it was')
        self.assertEqual(200, self.client.post(url, {'work_file': self.upload('b.png'),
                                                     'context_document': self.upload('b.txt')}).status_code)
        card.refresh_from_db()
        held = {p['id']: [f['name'] for f in p['files']] for p in card_inputs.held(card)['ports']}
        self.assertNotEqual(former, card.input_file.name)
        self.assertEqual(['b.txt'], held['context_document'])

    def test_a_card_seen_without_the_right_to_change_it_shows_its_files_only(self):
        from django.http import Http404
        with mock.patch('wama.common.utils.scoping.changeable_or_404', side_effect=Http404):
            answer = self.client.get(self.url(self.reading()), {'pane': 1}).json()
        self.assertIn('partagée en lecture', answer['fixed'])
        self.assertFalse(any(p['replaceable'] or p['removable'] for p in answer['ports']))
        self.assertNotIn('Remplacer', answer['html'])

    def test_an_address_is_fetched_aside_and_the_card_keeps_its_file_until_then(self):
        card, folder = self.reading(), os.path.join(self.media, 'users', str(self.user.pk), 'temp')
        former = card.input_file.name
        with mock.patch('wama.common.tasks.fetch_card_input_task.delay') as sent, \
                mock.patch('wama.common.utils.url_guard.verifier_url', side_effect=lambda url: url):
            answer = self.client.post(self.url(card), {'address': 'work_file:https://example.org/b.pdf'})
        self.assertEqual(200, answer.status_code, answer.content)
        self.assertEqual(('work_file', 'https://example.org/b.pdf', self.user.pk), sent.call_args.args[-3:])
        card.refresh_from_db()
        self.assertEqual(former, card.input_file.name)
        self.assertTrue(self.client.get(self.url(card)).json()['arriving'])
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'b.pdf'), 'wb') as out:
            out.write(_bytes_of('b.pdf'))
        with mock.patch('wama.common.utils.source_ingest.download_to_user',
                        return_value=os.path.join(folder, 'b.pdf')), \
                mock.patch('wama.common.utils.notifications.notify_in_app') as told:
            self.assertEqual('', card_inputs.take_address(card, 'work_file', 'https://example.org/b.pdf', user=self.user))
        card.refresh_from_db()
        self.assertEqual((3, 'card_input_done'), (card.page_count, told.call_args.args[1]))
        self.assertFalse(self.client.get(self.url(card)).json()['arriving'])

    def test_an_address_that_cannot_be_taken_says_why_and_leaves_the_card(self):
        card = self.reading()
        former = card.input_file.name
        refused = self.client.post(self.url(card), {'address': 'work_file:http://127.0.0.1/b.pdf'})
        self.assertEqual(409, refused.status_code, refused.content)
        with mock.patch('wama.common.utils.source_ingest.download_to_user', side_effect=ValueError('page introuvable')), \
                mock.patch('wama.common.utils.notifications.notify_in_app') as told:
            self.assertIn('introuvable', card_inputs.take_address(card, 'work_file', 'https://example.org/x', user=self.user))
        self.assertEqual('card_input_failed', told.call_args.args[1])
        card.refresh_from_db()
        self.assertEqual(former, card.input_file.name)

    def test_a_title_the_person_gave_stays_and_the_name_of_the_former_file_goes(self):
        from wama.common.utils.source_ingest import learn_file_facts
        card = self.reading()
        for held, expected in ((os.path.basename(card.input_file.name), 'b.pdf'), ('Mon rapport', 'Mon rapport')):
            card.original_filename = held
            learn_file_facts(card, card.input_file.path, 'b.pdf', former={os.path.basename(card.input_file.name)})
            self.assertEqual(expected, card.original_filename)

    def test_the_present_result_is_kept_with_its_file_when_versions_are_on(self):
        from wama.common.services import revisions
        card = self.reading(status='SUCCESS', result_text='lu')
        revisions.set_versions('reader', card, True)
        card.refresh_from_db()
        former = card.input_file.name
        done = card_inputs.change(card, 'work_file', self.received('b.pdf'), user=self.user)
        self.assertEqual(former, revisions.item_at('reader', card, done['kept_version']).input_file.name)
        # The relaunch keeps the present result again: it is the same version, still made from the former file.
        self.assertEqual('', revisions.keep_before_relaunch('reader', type(card).objects.get(pk=card.pk), user=self.user))
        self.assertEqual(1, len(revisions.versions_of('reader', card)))
        self.assertEqual(former, revisions.item_at('reader', card, done['kept_version']).input_file.name)

    def test_the_tool_replaces_through_the_same_gesture(self):
        from wama.tool_api import change_item_files, get_item_files
        card = self.reading()
        answer = change_item_files(self.user, 'reader', card.pk, file=self.temp_file('b.pdf'))
        self.assertNotIn('error', answer)
        card.refresh_from_db()
        self.assertEqual(3, card.page_count)
        self.assertEqual(['b.pdf'], [f['name'] for f in get_item_files(self.user, 'reader', card.pk)['ports'][0]['files']])


class WhatCameFromTheFormerFileTest(_Cards):
    """A replaced source (Fabien, 2026-12-31, for any app): what was drawn from the former file leaves the card, what
    described it is detached, and neither is lost to those who hold it — a kept version, the card one duplicated."""

    def transcribed(self, **fields):
        """A Transcriber card that succeeded, its cleaned audio on the disk and its reference beside."""
        card = self.born('transcriber', 'audio', 'work_audio', 'a.wav')
        card.reference_result.save('a.txt', self.upload('a.txt'), save=True)
        for field in ('denoised_audio', 'leveled_audio'):
            getattr(card, field).save(f'{field}.wav', SimpleUploadedFile(f'{field}.wav', _bytes_of('a.wav')), save=True)
        type(card).objects.filter(pk=card.pk).update(status='SUCCESS', text='bonjour', **fields)
        return type(card).objects.get(pk=card.pk)

    def replace(self, card):
        return card_inputs.change(card, 'work_audio', self.received('b.wav'), user=self.user)

    def reference_offered(self):
        """The reference as an entry of the tab: what an app that does not carry it elsewhere shows."""
        ports = card_inputs._ports
        return mock.patch.object(card_inputs, '_ports', lambda card: [
            *ports(card), {'id': 'reference_result', 'types': ['document'], 'group': 'comparaison'},
            {'id': 'work_result', 'types': ['document'], 'group': 'travail'}])

    def test_every_app_drops_what_its_steps_had_drawn_and_keeps_its_result(self):
        from django.core.files.base import ContentFile
        from django.db.models import FileField

        from wama.common.services import process_runs, revisions
        from wama.common.services.process_pipeline import pipeline_of
        dropped = {}
        for app, domain, port, ext in _real_ports():
            if (app, port['id']) in NOT_BORN_HERE:
                continue
            with self.subTest(app=app, domain=domain, port=port['id']):
                card = self.born(app, domain, port['id'], f'a{ext}', **COMPANIONS.get((app, port['id']), {}))
                pipeline = pipeline_of(card)
                if pipeline is None:
                    continue
                named = set(revisions._named_result_fields(card_inputs._surface(card), card))
                for spec in pipeline.specs:
                    for name in spec.outputs:
                        if isinstance(type(card)._meta.get_field(name), FileField):
                            getattr(card, name).save(f'{name}.bin', ContentFile(b'x'), save=False)
                    process_runs.succeed(card, spec.key, process_key=pipeline.function_key(spec),
                                         output_ref=next((getattr(card, n).name for n in spec.outputs), ''),
                                         settings_snapshot=pipeline.snapshot(spec, card))
                card.status = 'SUCCESS'
                card.save()
                held = {f.name: getattr(card, f.name).name for f in type(card)._meta.concrete_fields
                        if isinstance(f, FileField) and getattr(card, f.name)}
                card_inputs.change(card, port['id'], self.received(f'b{ext}'), user=self.user)
                live = pipeline._live_rows(card)
                for spec in pipeline.specs:
                    for name in set(spec.outputs) & set(held):
                        if name in named:
                            self.assertEqual(held[name], getattr(card, name).name, f'{name}: the result stays')
                        elif not getattr(card, name):
                            self.assertTrue(spec.key not in live or live[spec.key].status == 'STALE', spec.key)
                            self.assertTrue(os.path.exists(os.path.join(self.media, held[name])), f'{name} was erased')
                            dropped.setdefault(app, set()).add(name)
        self.assertGreaterEqual(dropped.get('transcriber', set()), {'denoised_audio', 'leveled_audio'}, dropped)
        self.assertIn('anonymizer', dropped)

    def test_the_reference_of_the_former_file_is_detached_said_and_not_erased(self):
        card = self.transcribed()
        former = card.reference_result.path
        done = self.replace(card)
        self.assertEqual([os.path.basename(former)], done['detached'])
        self.assertFalse(card.reference_result)
        self.assertTrue(os.path.exists(former))
        self.assertEqual('bonjour', card.text)

    def test_a_reference_given_with_the_new_file_is_its_own(self):
        card = self.transcribed()
        with self.reference_offered():
            card_inputs.change_all(card, {'reference_result': self.received('b.txt'),
                                          'work_audio': self.received('b.wav')}, user=self.user)
        self.assertTrue(os.path.basename(card.reference_result.name).startswith('b'), card.reference_result.name)

    def test_changing_what_describes_the_file_takes_nothing_from_the_card(self):
        for port, other in (('reference_result', 'work_result'), ('work_result', 'reference_result')):
            with self.subTest(port=port), self.reference_offered():
                card = self.transcribed()
                card.work_result.save('a.txt', self.upload('a.txt'), save=True)
                held = [getattr(card, name).name for name in (other, 'denoised_audio', 'leveled_audio')]
                card_inputs.change(card, port, self.received('b.txt'), user=self.user)
                self.assertEqual(held, [getattr(card, name).name for name in (other, 'denoised_audio', 'leveled_audio')])

    def test_the_card_one_duplicated_keeps_everything(self):
        from wama.common.utils.queue_duplication import duplicate_instance
        card = self.transcribed()
        copy = duplicate_instance(card)
        names = ('audio', 'reference_result', 'denoised_audio', 'leveled_audio')
        held = {name: getattr(card, name).name for name in names}
        self.replace(copy)
        card.refresh_from_db()
        self.assertEqual(held, {name: getattr(card, name).name for name in names})
        self.assertTrue(all(os.path.exists(os.path.join(self.media, one)) for one in held.values()))

    def test_a_step_whose_output_left_is_played_again_when_the_former_file_comes_back(self):
        from wama.common.services import process_runs
        from wama.common.services.process_pipeline import pipeline_of
        card = self.transcribed(preprocess_audio=True)
        pipeline, former = pipeline_of(card), card.audio.name
        steps = [s for s in pipeline.specs if 'denoised_audio' in s.outputs]
        for spec in steps:
            process_runs.succeed(card, spec.key, process_key=pipeline.function_key(spec),
                                 output_ref=card.denoised_audio.name, settings_snapshot=pipeline.snapshot(spec, card))
        self.replace(card)
        type(card).objects.filter(pk=card.pk).update(audio=former)
        card = type(card).objects.get(pk=card.pk)
        pipeline.refresh(card)
        pipeline.settle_back(card)
        self.assertEqual({'STALE'}, {process_runs.line(card, s.key).status for s in steps})

    def test_a_kept_version_holds_its_file_and_its_reference_and_gives_them_back(self):
        from wama.common.models import ReleasedFile
        from wama.common.services import revisions
        from wama.common.utils.file_references import is_referenced_elsewhere
        card = self.transcribed()
        revisions.set_versions('transcriber', card, True)
        card.refresh_from_db()
        names = ('audio', 'reference_result', 'denoised_audio', 'leveled_audio')
        held = {name: getattr(card, name).name for name in names}
        number = self.replace(card)['kept_version']
        for name, rel in held.items():
            self.assertFalse(ReleasedFile.objects.filter(path=rel).exists(), f'{name} announced as unused')
            self.assertTrue(is_referenced_elsewhere(rel, label='', pk=None, field=''), f'{name} held by no one')
        seen = revisions.item_at('transcriber', card, number)
        self.assertEqual(held, {name: getattr(seen, name).name for name in names})
        self.assertTrue(revisions.version_rows('transcriber', card)[0]['made_from'])
        duration = card.duration_seconds
        revisions.restore_version('transcriber', card, number, user=self.user)
        card = type(card).objects.get(pk=card.pk)
        self.assertEqual(held, {name: getattr(card, name).name for name in names})
        self.assertNotEqual(duration, card.duration_seconds, 'what the card knows is that of the file given back')
        self.assertEqual('', revisions.version_rows('transcriber', card)[0]['made_from'])

    def test_a_result_is_said_of_the_former_file_until_it_is_made_again(self):
        from wama.common.services import process_runs, revisions
        from wama.common.services.process_pipeline import pipeline_of
        card, pipeline = self.transcribed(), pipeline_of(self.transcribed())
        spec, former = pipeline.spec('transcribe'), card.audio.name
        done = lambda: process_runs.succeed(card, 'transcribe', process_key=pipeline.function_key(spec),
                                            settings_snapshot=pipeline.snapshot(spec, card))
        asked = lambda: revisions.results_of_another_file('transcriber', [card])
        note = lambda **more: revisions.record_revision('transcriber', card, output_fields=['text'], **more)
        done()
        self.assertEqual(set(), asked())
        self.replace(card)
        self.assertEqual({card.pk}, asked())
        for text, origin in (('corrigé', 'manual'), ('résumé', 'process')):      # a correction, then a step after it
            type(card).objects.filter(pk=card.pk).update(text=text)
            card.refresh_from_db()
            note(origin=origin)
            self.assertEqual({card.pk}, asked(), text)
        number = revisions.keep_version('transcriber', card, user=self.user).number
        self.assertEqual(former, revisions.item_at('transcriber', card, number).audio.name)
        self.assertEqual(set(), revisions.results_of_another_file(
            'transcriber', [revisions.item_at('transcriber', card, number)]))
        done()                                                                   # transcribed again, from the new file
        type(card).objects.filter(pk=card.pk).update(text='neuf')
        card.refresh_from_db()
        note()
        self.assertEqual(set(), asked())

    def test_a_result_is_made_again_once_every_step_that_gives_it_has_played(self):
        from django.utils import timezone

        from wama.common.services import process_runs
        from wama.common.services.process_pipeline import pipeline_of
        card = self.born('anonymizer', 'visual', 'work_file', 'a.png')
        pipeline, steps = pipeline_of(card), ('detect', 'blur', 'output')
        for step in steps:
            process_runs.succeed(card, step)
        since = timezone.now()
        self.assertFalse(pipeline.made_again(card, since))
        process_runs.lines(card).update(status='STALE')
        for step, made in zip(steps, (False, False, True)):
            process_runs.succeed(card, step)
            self.assertEqual(made, pipeline.made_again(card, since), step)
        process_runs.lines(card).update(status='STALE')          # a setting changed since: still made from the new file
        self.assertTrue(pipeline.made_again(card, since))
        text = self.transcribed(generate_summary=True)           # an optional step gives no result of its own
        for step in ('transcribe', 'summarize'):
            process_runs.succeed(text, step)
        since = timezone.now()
        process_runs.lines(text).update(status='STALE')
        process_runs.succeed(text, 'transcribe')
        self.assertTrue(pipeline_of(text).made_again(text, since))

    def test_the_source_of_a_deleted_version_is_released_and_not_erased(self):
        from wama.common.models import ReleasedFile
        from wama.common.services import revisions
        card = self.transcribed()
        revisions.set_versions('transcriber', card, True)
        card.refresh_from_db()
        former = card.audio.name
        number = self.replace(card)['kept_version']
        revisions.delete_version('transcriber', card, number)
        self.assertTrue(os.path.exists(os.path.join(self.media, former)))
        self.assertTrue(ReleasedFile.objects.filter(path=former).exists())


class CardsBornOfAnotherTest(_Cards):

    def source(self):
        return self.born('transcriber', 'audio', 'work_audio', 'a.wav')

    def derived(self, source, role):
        from wama.common.utils.queue_duplication import duplicate_instance
        card = duplicate_instance(source)
        type(card).objects.filter(pk=card.pk).update(derived_from=source, derived_role=role)
        card.refresh_from_db()
        return card

    def test_they_get_their_file_from_their_source(self):
        source = self.source()
        for role, said in (('variation:m', 'card source'), ('segment:0-1', 'extrait'), ('vocals', 'piste')):
            with self.subTest(role=role):
                card = self.derived(source, role)
                self.assertIn(said, card_inputs.held(card)['fixed'])
                with self.assertRaises(card_inputs.InputsRefused):
                    card_inputs.change(card, 'work_audio', self.received('b.wav'), user=self.user)

    def test_the_variations_follow_the_file_of_their_source_and_the_parts_keep_theirs(self):
        source = self.source()
        follower, part = self.derived(source, 'variation:m'), self.derived(source, 'vocals')
        former = part.audio.name
        done = card_inputs.change(source, 'work_audio', self.received('b.wav'), user=self.user)
        follower.refresh_from_db()
        part.refresh_from_db()
        self.assertEqual([follower.pk], done['variations'])
        self.assertEqual((source.audio.name, source.duration_display),
                         (follower.audio.name, follower.duration_display))
        self.assertEqual(former, part.audio.name)

    def test_a_result_of_the_former_file_is_neither_measured_compared_nor_fused(self):
        """Still read on its card, it is no longer a result of the file the card carries: the reference one gives now
        is the one of the new file, and the variations made again from it are the only ones that vote."""
        from wama.common.services import result_evaluation as evaluation
        from wama.common.services import process_runs, revisions
        from wama.common.services.batch_plan import fusion_members
        from wama.common.services.process_pipeline import pipeline_of
        source = self.source()
        family = [source, *(self.derived(source, f'variation:m{rank}') for rank in range(3))]

        def heard(card, text):
            type(card).objects.filter(pk=card.pk).update(status='SUCCESS', text=text, segments_json=[
                {'start_time': 0.0, 'end_time': 1.0, 'text': text}])
            card.refresh_from_db()
            pipeline = pipeline_of(card)
            spec = pipeline.spec('transcribe')
            process_runs.succeed(card, spec.key, process_key=pipeline.function_key(spec),
                                 settings_snapshot=pipeline.snapshot(spec, card))
            # The skeleton measures BEFORE it records the run.
            measured = evaluation.evaluate('transcriber', card)
            revisions.record_revision('transcriber', card, output_fields=['text'])
            return [row.value for row in measured if row.metric == 'wer']

        for card in family:
            heard(card, 'le chat dort sur le tapis')
        card_inputs.change(source, 'work_audio', self.received('b.wav'), user=self.user)
        for card in family:
            card.refresh_from_db()
        former, again = family[1], family[2:]
        attach = lambda: evaluation.attach_reference('transcriber', [source], SimpleUploadedFile(
            'new.txt', 'il est parti hier matin'.encode()))
        self.assertEqual(0, attach()['measured'], 'no text of the former file is measured against the new reference')
        for card in again:
            self.assertEqual([0.0], heard(card, 'il est parti hier matin'), 'made again, it is measured at once')
        self.assertEqual(2, attach()['measured'])
        for card in family:
            card.refresh_from_db()
        self.assertEqual([[], [], 0.0, 0.0], [
            next((row.value for row in evaluation.evaluate('transcriber', card) if row.metric == 'wer'), [])
            for card in family])

        members = fusion_members(source, 'transcriber')
        self.assertEqual(({c.pk for c in again}, [former]), ({c.pk for c in members['kept']}, members['missing']))
        agreement = evaluation.batch_agreement('transcriber', family[1:])
        self.assertEqual([{c.pk for c in again}], [{e['pk'] for e in g['engines']} for g in agreement['groups']])
        self.assertIsNone(evaluation.batch_agreement('transcriber', family[:3]), 'one result of the new file only')
        offered = lambda card: {one['key'] for one in evaluation.compared_sources(card, self.user)}
        self.assertEqual({f'card:{again[1].pk}', 'reference', 'output'}, offered(again[0]))
        self.assertEqual(set(), offered(source))
        self.assertEqual('le chat dort sur le tapis', source.text)

    def test_a_running_variation_holds_the_file_of_its_source(self):
        source = self.source()
        card = self.derived(source, 'variation:m')
        type(card).objects.filter(pk=card.pk).update(status='RUNNING')
        with self.assertRaises(card_inputs.InputsRefused):
            card_inputs.change(source, 'work_audio', self.received('b.wav'), user=self.user)


class ALotKeepsItsNatureTest(_Cards):

    def test_a_file_of_another_nature_leaves_the_lot_as_it_is(self):
        from wama.common.utils.queue_manipulation import consolidate_arrival
        cards = [self.born('converter', 'conversion', 'work', name) for name in ('a.png', 'b.png')]
        consolidate_arrival(type(cards[0]), [c.pk for c in cards], self.user)
        card = type(cards[0]).objects.get(pk=cards[0].pk)
        with self.assertRaises(card_inputs.InputsRefused) as refused:
            card_inputs.change(card, 'work', self.received('b.wav'), user=self.user)
        self.assertTrue(refused.exception.new_cards)
        card.refresh_from_db()
        self.assertEqual('image', card.media_type)

    def test_the_lot_of_one_card_follows_the_nature_of_its_card(self):
        from wama.common.utils.batch_common import batch_of
        from wama.common.utils.queue_manipulation import consolidate_arrival
        card = self.born('converter', 'conversion', 'work', 'a.png')
        consolidate_arrival(type(card), [card.pk], self.user)
        card_inputs.change(card, 'work', self.received('b.wav'), user=self.user)
        self.assertEqual(('audio', 'audio'), (card.media_type, batch_of(card).media_type))


class TheFilesOfALotTest(_Cards):
    """A lot of different files: one file per card. Adding one makes a card, removing one deletes its card."""

    def lot(self, *names):
        from wama.common.utils.batch_common import batch_of
        from wama.common.utils.queue_manipulation import consolidate_arrival
        cards = [self.born('converter', 'conversion', 'work', name) for name in names]
        consolidate_arrival(type(cards[0]), [c.pk for c in cards], self.user)
        return type(cards[0]), batch_of(type(cards[0]).objects.get(pk=cards[0].pk)), [c.pk for c in cards]

    def test_it_shows_one_file_per_card_and_says_which_card(self):
        _model, lot, pks = self.lot('a.png', 'b.png')
        answer = self.client.get(f'/common/api/batch/converter/{lot.pk}/inputs/', {'pane': 1}).json()
        self.assertEqual(pks, [f['rank'] for f in answer['ports'][0]['files']])
        self.assertTrue(answer['ports'][0]['removable'])
        self.assertIn('data-port-pane="work"', answer['html'])
        self.assertNotIn('Une seule card', answer['html'])

    def test_a_file_added_is_a_card_of_the_lot_with_the_settings_its_cards_share(self):
        from wama.common.utils.batch_common import batch_elements
        from wama.common.utils.batch_views import write_element_settings
        model, lot, pks = self.lot('a.png', 'b.png')
        for card in model.objects.filter(pk__in=pks):
            write_element_settings(card, {'output_format': 'webp'})
        answer = self.client.post(f'/common/api/batch/converter/{lot.pk}/inputs/', {'work': self.upload('c.png')})
        self.assertEqual(200, answer.status_code, answer.content)
        cards = batch_elements(type(lot).objects.get(pk=lot.pk), model)
        self.assertEqual([*pks, answer.json()['added'][0]], [c.pk for c in cards])
        self.assertEqual({'webp'}, {c.output_format for c in cards})

    def test_a_file_of_another_nature_makes_a_card_beside_the_lot_and_says_so(self):
        from wama.common.utils.batch_common import batch_elements
        model, lot, pks = self.lot('a.png', 'b.png')
        answer = self.client.post(f'/common/api/batch/converter/{lot.pk}/inputs/', {'work': self.upload('b.wav')}).json()
        self.assertEqual(['b.wav'], [one['name'] for one in answer['apart']])
        self.assertTrue(model.objects.filter(pk=answer['added'][0]).exists())
        self.assertEqual(pks, [c.pk for c in batch_elements(type(lot).objects.get(pk=lot.pk), model)])

    def test_removing_a_file_deletes_its_card_and_never_the_last_one(self):
        model, lot, pks = self.lot('a.png', 'b.png')
        kept = model.objects.get(pk=pks[0]).input_file.path
        url = f'/common/api/batch/converter/{lot.pk}/inputs/'
        self.assertEqual([pks[0]], self.client.post(url, {'remove': f'work:{pks[0]}'}).json()['removed'])
        self.assertFalse(model.objects.filter(pk=pks[0]).exists())
        self.assertTrue(os.path.exists(kept), 'released, never erased')
        self.assertEqual(409, self.client.post(url, {'remove': f'work:{pks[1]}'}).status_code)
        self.assertTrue(model.objects.filter(pk=pks[1]).exists())

    def test_the_assistant_adds_a_file_through_the_same_gesture(self):
        from wama.common.utils.batch_common import batch_elements
        from wama.tool_api import add_file_to_batch
        model, lot, pks = self.lot('a.png', 'b.png')
        path, stranger = self.temp_file('c.png'), get_user_model().objects.create_user('lot_inputs_tool', password='x')
        self.assertIn('error', add_file_to_batch(stranger, 'converter', lot.pk, path))
        answer = add_file_to_batch(self.user, 'converter', lot.pk, path)
        self.assertEqual([*pks, *answer.get('added', ())],
                         [c.pk for c in batch_elements(type(lot).objects.get(pk=lot.pk), model)], answer)
        self.assertEqual([1, []], [len(answer['added']), answer['apart']])

    def test_a_running_card_and_the_lot_of_someone_else_stay(self):
        model, lot, pks = self.lot('a.png', 'b.png')
        model.objects.filter(pk=pks[0]).update(status='RUNNING')
        url = f'/common/api/batch/converter/{lot.pk}/inputs/'
        self.assertIn('arrêtez-la', self.client.post(url, {'remove': f'work:{pks[0]}'}).json()['error'])
        self.client.force_login(get_user_model().objects.create_user('lot_inputs_other', password='x'))
        self.assertEqual(404, self.client.post(url, {'remove': f'work:{pks[1]}'}).status_code)
        self.assertEqual(2, model.objects.filter(pk__in=pks).count())


class SeveralFilesOnOneEntryTest(_Cards):
    """The context of a Describer card keeps several files: one is added, replaced or removed, the others stay."""

    def names(self, card):
        return [f['name'] for p in card_inputs.held(card)['ports'] if p['id'] == 'context_document' for f in p['files']]

    def test_one_is_added_replaced_then_removed(self):
        card = self.born('describer', 'description', 'work_file', 'a.png')
        change = lambda *a, **k: card_inputs.change(card, 'context_document', *a, user=self.user, **k)
        change(self.received('a.txt'))
        change(self.received('c.txt'))
        change(self.received('d.txt'))
        self.assertEqual(['a.txt', 'c.txt', 'd.txt'], self.names(card))
        change(self.received('b.txt'), rank=1)
        self.assertEqual(['a.txt', 'b.txt', 'd.txt'], self.names(card))
        change(rank=0, remove=True)
        self.assertEqual(['b.txt', 'd.txt'], self.names(card))
        change(rank=1, remove=True)
        self.assertEqual(['b.txt'], self.names(card))

    def test_the_file_a_card_works_on_is_never_removed(self):
        card = self.born('describer', 'description', 'work_file', 'a.png')
        with self.assertRaises(card_inputs.InputsRefused):
            card_inputs.change(card, 'work_file', rank=0, remove=True, user=self.user)
