"""Revisions of an element — the brick of marche 8a (`WAMA_COLLABORATION.md §7.1`).

What the common task skeleton promises (a success = a revision tied to the `produit` fact) is
held by the generic contract `tests_task_skeleton_contract`, on every adopter. Here: what the
service itself promises, on a real element model (the converter's, whose settings are columns).
"""
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.services import revisions


class _Base(TestCase):

    def setUp(self):
        from wama.converter.models import ConversionJob
        self.user = get_user_model().objects.create_user('revision_owner', password='x')
        self.item = ConversionJob.objects.create(user=self.user, input_filename='in.png',
                                                 quality=85, flip_h=True)


class NumberingTest(_Base):

    def test_each_record_takes_the_next_number_of_its_own_element(self):
        from wama.converter.models import ConversionJob
        other = ConversionJob.objects.create(user=self.user, input_filename='b.png')
        first = revisions.record_revision('converter', self.item)
        second = revisions.record_revision('converter', self.item)
        elsewhere = revisions.record_revision('converter', other)
        self.assertEqual((1, 2, 1), (first.number, second.number, elsewhere.number))
        self.assertEqual([2, 1], [r.number for r in revisions.revisions_of('converter', self.item)])
        self.assertEqual(2, revisions.current_revision('converter', self.item).number)

    def test_the_owner_is_the_default_author(self):
        self.assertEqual(self.user, revisions.record_revision('converter', self.item).user)

    def test_an_unknown_number_is_refused_by_name(self):
        with self.assertRaises(LookupError):
            revisions.get_revision('converter', self.item, 7)

    def test_a_failure_to_record_never_raises(self):
        """Best-effort: a lost trace must not fail the task that succeeded."""
        with mock.patch.object(revisions, 'settings_snapshot', side_effect=RuntimeError('panne')):
            self.assertIsNone(revisions.record_revision('converter', self.item))


class SettingsSnapshotTest(_Base):

    def test_item_settings_come_from_the_schema_and_keep_unset_as_none(self):
        snapshot = revisions.settings_snapshot('converter', self.item)
        self.assertEqual(85, snapshot.get('quality'))
        self.assertIs(True, snapshot.get('flip_h'))
        self.assertIn('fps', snapshot)
        self.assertIsNone(snapshot['fps'], 'an unset setting must stay "unset", not a default')

    def test_the_snapshot_is_frozen_in_the_revision(self):
        revision = revisions.record_revision('converter', self.item)
        self.item.quality = 40
        self.item.save(update_fields=['quality'])
        revision.refresh_from_db()
        self.assertEqual(85, revision.settings['quality'])

    def test_an_element_without_schema_gives_an_empty_snapshot(self):
        from wama.common.models import ItemRevision
        self.assertEqual({}, revisions.settings_snapshot('common', ItemRevision()))

    def test_the_settings_kept_are_those_of_the_domain_of_the_card(self):
        """A card of a domain with its own schema (the audio of the enhancer) keeps THAT schema's
        settings in its versions — not the app's main one, nor none under its surface (2026-12-14,
        second review: audio versions carried no settings at all)."""
        from wama.common.utils.app_modes import (domain_schema, element_domain_or_first, get_domains,
                                                 surface_app)
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.param_schema import _pget, schema_for_app
        own_schema = 0
        for surface in DetailRegistry.registered_apps():
            app, model = surface_app(surface), DetailRegistry.get(surface)['model']
            if len(get_domains(app)) < 2:
                continue
            card = model()
            schema = domain_schema(app, element_domain_or_first(card))
            columns = {f.name for f in model._meta.concrete_fields}
            expected = {_pget(p, 'name') for p in schema
                        if 'item' in (_pget(p, 'contexts') or ()) and _pget(p, 'name') in columns}
            with self.subTest(surface=surface):
                self.assertEqual(expected, set(revisions.settings_snapshot(surface, card)))
            own_schema += schema != (schema_for_app(app) or [])
        self.assertTrue(own_schema, 'no card of a domain with its own schema: the case is not exercised')


class OutputsTest(_Base):

    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp(prefix='wama_revisions_')
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def _write_output(self, content: bytes):
        from pathlib import Path
        path = Path(self.media) / 'users' / 'out.txt'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        self.item.output_file.name = 'users/out.txt'
        self.item.save(update_fields=['output_file'])

    def test_files_are_referenced_with_their_fingerprint(self):
        self._write_output(b'first result')
        refs = revisions.output_references(self.item)
        self.assertEqual(['output_file'], [r['field'] for r in refs],
                         'an empty FileField (input_file) must not be referenced')
        self.assertEqual('users/out.txt', refs[0]['path'])
        self.assertEqual(64, len(refs[0]['sha256']))

    def test_only_the_fields_the_process_wrote_are_outputs(self):
        """Measured on the Writer's 1st real revision: its INPUT document was recorded as an
        output, and the document it produced (a text field) was not."""
        self._write_output(b'result')
        self.item.input_file.name = 'users/in.png'
        self.item.output_format = 'webp'
        self.item.save(update_fields=['input_file', 'output_format'])
        refs = revisions.output_references(self.item, ['output_file', 'output_format', 'status'])
        self.assertEqual(['output_file', 'output_format', 'status'], [r['field'] for r in refs])
        text = refs[1]
        self.assertEqual(('', 64), (text['path'], len(text['sha256'])))

    def test_a_text_output_changed_since_the_revision_is_named_with_the_element(self):
        self.item.output_format = 'webp'
        self.item.save(update_fields=['output_format'])
        revision = revisions.record_revision('converter', self.item, output_fields=['output_format'])
        self.assertEqual([], revisions.outputs_changed_since(revision, self.item))
        self.item.output_format = 'avif'
        self.assertEqual(['output_format'], revisions.outputs_changed_since(revision, self.item))
        self.assertEqual([], revisions.outputs_changed_since(revision),
                         'without the element, a text output is not judged')

    def test_the_result_is_what_the_app_names_plus_the_written_content(self):
        """Reste 1 (2026-11-30): the converter names `output_file` as its result; a written date
        or setting (a scalar) is a fact about the result, a written file is a result."""
        self._write_output(b'result')
        self.item.converted_file.name = 'users/native.png'
        self.item.save(update_fields=['converted_file'])
        written = ['converted_file', 'created_at', 'output_format', 'progress']
        self.assertEqual(['output_file', 'converted_file'],
                         revisions.result_fields('converter', self.item, written))

    def test_an_empty_result_field_is_not_an_output(self):
        self.assertEqual([], revisions.result_fields('converter', self.item, ['converted_file']))

    def test_a_process_fingerprint_is_compared_only_to_another_revision(self):
        revision = revisions.record_revision('converter', self.item,
                                             fingerprints={'transcribe': 'a' * 64, 'empty': ''})
        self.assertEqual([{'process': 'transcribe', 'path': '', 'sha256': 'a' * 64}],
                         revision.outputs)
        self.assertEqual([], revisions.outputs_changed_since(revision, self.item),
                         'a process fingerprint cannot be recomputed without its glue')

    def _version(self, text):
        from wama.converter.models import ConversionJob
        ConversionJob.objects.filter(pk=self.item.pk).update(options_legacy={'text': text})
        self.item.refresh_from_db()
        return revisions.record_revision('converter', self.item, output_fields=['options_legacy'],
                                         values={'options_legacy': self.item.options_legacy})

    def test_an_unchanged_value_is_written_once_and_read_from_every_version(self):
        made = [self._version(text) for text in ('a', 'a', 'a', 'b')]
        held = [revisions.VALUE_KEY in r.outputs[0] for r in made]
        self.assertEqual([True, False, False, True], held)
        self.assertEqual(['a', 'a', 'a', 'b'], [
            revisions.kept_value('converter', self.item, r.number, 'options_legacy')[1]['text'] for r in made])
        self.assertTrue(all(revisions.keeps_value(r, 'options_legacy') for r in made))

    def test_a_value_a_kept_version_points_at_moves_to_it_when_its_holder_is_lightened(self):
        made = [self._version(text) for text in ('a', 'a', 'a')]
        revisions.prune_values('converter', self.item, keep=2)
        read = [revisions.kept_value('converter', self.item, r.number, 'options_legacy') for r in made]
        self.assertEqual([(False, None), (True, {'text': 'a'}), (True, {'text': 'a'})], read)

    def test_the_limit_of_the_account_applies_to_the_values_at_the_next_version(self):
        from wama.accounts.limits import KEPT_VERSIONS, choose
        made = [self._version(text) for text in 'abc']
        choose(self.user, {KEPT_VERSIONS: 2})
        made.append(self._version('d'))
        for r in made:
            r.refresh_from_db()
        self.assertEqual([False, False, True, True],
                         [revisions.keeps_value(r, 'options_legacy') for r in made])
        self.assertTrue(made[0].outputs[0]['purged'])

    def test_the_current_value_of_a_field_never_goes_under_a_limit(self):
        made = [self._version('a'), self._version('b')]
        for _ in range(4):
            revisions.record_revision('converter', self.item, output_fields=[])
        revisions.prune_values('converter', self.item, keep=1)
        self.assertEqual([(False, None), (True, {'text': 'b'})],
                         [revisions.kept_value('converter', self.item, r.number, 'options_legacy') for r in made])

    def test_a_deleted_card_takes_its_versions_with_it(self):
        """They carry the content of its results: it must not outlive the card."""
        from wama.common.models import ItemRevision
        from wama.common.services.retention import purge_element
        from wama.common.utils.queue_duplication import release_card_files
        from wama.converter.models import ConversionJob
        for removal in (release_card_files, purge_element):
            with self.subTest(removal=removal.__name__):
                item = ConversionJob.objects.create(user=self.user, input_filename='x.png')
                other = ConversionJob.objects.create(user=self.user, input_filename='y.png')
                for card in (item, other):
                    revisions.record_revision('converter', card)
                gone = item.pk
                removal(item)
                self.assertFalse(ItemRevision.objects.filter(app='converter', object_id=gone).exists())
                self.assertEqual(1, revisions.revisions_of('converter', other).count())

    def test_a_file_overwritten_since_the_revision_is_named(self):
        """Until outputs are immutable, the fingerprint keeps the history honest."""
        self._write_output(b'first result')
        revision = revisions.record_revision('converter', self.item)
        self.assertEqual([], revisions.outputs_changed_since(revision))
        self._write_output(b'second result, same path')
        self.assertEqual(['output_file'], revisions.outputs_changed_since(revision))


class PublicationTest(_Base):

    def test_publishing_makes_a_version_and_unpublishing_keeps_the_history(self):
        revisions.record_revision('converter', self.item)
        revisions.record_revision('converter', self.item)
        self.assertIsNone(revisions.published_revision('converter', self.item))

        published = revisions.publish('converter', self.item, 1, user=self.user, note='séminaire')
        self.assertTrue(published.is_published)
        self.assertEqual('séminaire', published.publish_note)
        # The published version stays v1 while v2 is the current revision.
        self.assertEqual(1, revisions.published_revision('converter', self.item).number)
        self.assertEqual(2, revisions.current_revision('converter', self.item).number)

        revisions.unpublish('converter', self.item, 1)
        self.assertIsNone(revisions.published_revision('converter', self.item))
        self.assertEqual(2, revisions.revisions_of('converter', self.item).count())


class TwoTextsSideBySideTest(SimpleTestCase):
    """`text_diff.aligned_rows`, what the viewer shows of two versions that are texts (2026-12-04)."""

    def test_each_sentence_faces_its_own_and_only_the_changed_words_are_marked(self):
        from wama.common.utils.text_diff import aligned_rows
        rows = aligned_rows('One cat. It sleeps  well.\nThe end', 'One dog. It sleeps well.\nAdded.\nThe end')
        marked = [[t.strip() for t, changed in r[side] if changed] for r in rows for side in ('first', 'second')]
        self.assertEqual([['cat'], ['dog'], [], [], [], ['Added.'], [], []],
                         marked, rows)
        self.assertEqual([False, True, False, True], [r['same'] for r in rows])
        for side, text in (('first', 'One cat. It sleeps  well.\nThe end'),
                           ('second', 'One dog. It sleeps well.\nAdded.\nThe end')):
            self.assertEqual(text, ''.join(t for r in rows for t, _changed in r[side]), 'nothing is lost')

    def test_a_very_long_text_is_compared_sentence_by_sentence(self):
        from wama.common.utils import text_diff
        sentences = [f'Sentence number {n} is here.' for n in range(text_diff._TOO_LONG // 5)]
        changed = [*sentences[:100], 'Sentence number x is here.', *sentences[101:]]
        rows = text_diff.aligned_rows(' '.join(sentences), ' '.join(changed))
        self.assertEqual([('Sentence number 100 is here.', 'Sentence number x is here.')],
                         [tuple(''.join(t for t, c in r[side] if c).strip() for side in ('first', 'second'))
                          for r in rows if not r['same']])

    def test_a_document_is_compared_whole_although_its_preview_is_cut(self):
        from unittest import mock
        from wama.common.services.version_compare import _text_of
        face = {'mime_type': 'text/plain', 'content': 'cut', 'url': '/media/a.docx'}
        with mock.patch('wama.common.utils.preview_utils._local_media_path', return_value='/a.docx'), \
                mock.patch('wama.common.utils.document_text.read_text', return_value='whole') as read:
            self.assertEqual('whole', _text_of(face))
            read.side_effect = RuntimeError('unreadable')
            self.assertEqual('cut', _text_of(face))
        self.assertIsNone(_text_of({'mime_type': 'image/png', 'url': '/media/a.png'}))
        # 2026-12-05: an ABC score is text to the browser, never to the reader — it is engraved.
        with mock.patch('wama.common.utils.preview_utils._local_media_path', return_value='/a.abc'):
            self.assertIsNone(_text_of({'mime_type': 'text/vnd.abc', 'content': 'X:1', 'url': '/media/a.abc'}))

    def test_a_long_text_is_shown_where_it_diverges_and_two_empty_settings_say_nothing(self):
        from unittest import mock
        from wama.common.services.version_compare import _differences
        same, limit = 'the same beginning ' * 20, 80
        # A model on both sides: the line « Modèle » says nothing, and does not hide an empty setting.
        state = {'models': ['family:engine'], 'instruction': same + 'ends here', 'measures': {}, 'inputs': {},
                 'shas': {}, 'settings': {'notes': same + 'a cat' + same, 'empty': ''}}
        with mock.patch('wama.common.utils.app_modes.element_schema', return_value=[
                    {'name': 'notes', 'label': 'Notes', 'type': 'text'},
                    {'name': 'empty', 'label': 'Empty', 'type': 'text'}]), \
                mock.patch('wama.common.utils.port_fields.instruction_fields', return_value={}), \
                mock.patch('wama.common.services.result_evaluation._model_label', side_effect=str):
            rows = _differences('x', None, state, {
                **state, 'instruction': same + 'stops there',
                'settings': {'notes': same + 'a dog' + same, 'empty': None}}, limit)
        self.assertEqual(['notes', 'instruction'], [row['key'] for row in rows], rows)
        self.assertEqual([True] * 4, ['a cat' in rows[0]['before'], 'a dog' in rows[0]['after'],
                                      'ends here' in rows[1]['before'], 'stops there' in rows[1]['after']], rows)


class VersionsInThePanelTest(SimpleTestCase):
    """What `wama-card-versions.js` writes in the right panel (2026-12-03), run in V8."""

    def setUp(self):
        import importlib.util
        if importlib.util.find_spec('py_mini_racer') is None:
            self.skipTest('py_mini_racer absent de ce venv')
        from pathlib import Path

        from django.conf import settings
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval('var window = {WamaApp: {escapeHtml: '
                     's => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")}};')
        self.v8.eval((Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-card-versions.js')
                     .read_text(encoding='utf-8'))

    def _render(self, versions):
        import json
        return self.v8.eval(f'window.WamaCardVersions.render({json.dumps(versions)})')

    def test_a_card_without_a_version_shows_nothing(self):
        self.assertEqual(['', '', ''], [self._render(v) for v in (None, {}, {'rows': []})])

    def test_the_list_offers_the_present_result_and_each_version_marking_the_shown_one(self):
        rows = [{'number': 3, 'created_at': '2026-12-03T10:00:00+00:00', 'origin': 'process', 'models': ['<b>M</b>'],
                 'user': 'A'}]
        html = self._render({'rows': rows, 'editable': True, 'deletable': True, 'shown': '3',
                             'download': '/app/download/5/'})
        self.assertIn('Résultat présent', html)
        self.assertIn('&lt;b>M', html)
        self.assertEqual(1, html.count('is-shown'))
        self.assertLess(html.index('Résultat présent'), html.index('is-shown'))
        offered = lambda html: [k for k in ('restore', 'download', 'delete') if f'wama-version-{k}' in html]
        self.assertEqual(['restore', 'download', 'delete'], offered(html))
        self.assertIn('href="/app/download/5/?version=3"', html)
        # A collaborator deletes nothing; a reader only looks and downloads; the result shown by the card
        # is not to be taken back.
        self.assertEqual(['restore'], offered(self._render({'rows': rows, 'editable': True})))
        self.assertEqual(['download'], offered(self._render({'rows': rows, 'download': '/d/'})))
        self.assertEqual([], offered(self._render({'rows': [{**rows[0], 'current': True}], 'editable': True})))

    def test_a_version_says_what_changed_and_is_compared_to_the_one_looked_at(self):
        change = {'label': 'Pas', 'before': '20', 'after': '<30>'}
        rows = [{'number': 2, 'since': {'from': 1, 'changes': [change] * 5, 'same': False}, 'current': True},
                {'number': 1, 'since': None}]
        offered = lambda **extra: [line.split('"')[0] for line in self._render(
            {'rows': rows, 'compare': '/c/', **extra}).split('title="Comparer avec ')[1:]]
        self.assertEqual(['le résultat présent'], offered(), 'v2 is the present result')
        self.assertEqual(['la version 1', 'le résultat présent'], offered(shown='1'))
        self.assertEqual(['la version 2'], offered(shown='2'))
        html = self._render({'rows': rows})
        self.assertNotIn('Comparer', html)
        self.assertEqual(1, html.count('Depuis v1 : Pas : 20 → &lt;30> · '))
        self.assertIn('et 2 de plus', html)

    def test_the_versions_of_the_others_are_listed_even_without_one_of_its_own(self):
        """2026-12-28 (`services/fork_review.py`) : each is looked at and compared ; taken back by the owner alone."""
        people = [{'pk': 4, 'label': 'Version de <A>', 'said': 'suit l\'originale, sauf : Pas', 'take': '/t/'},
                  {'pk': 5, 'label': 'L\'originale de B', 'said': '', 'take': ''}]
        html = self._render({'rows': [], 'people': people})
        self.assertIn('Version de &lt;A>', html)
        self.assertNotIn('Résultat présent', html)
        self.assertEqual([2, 2, 1, 1], [html.count(f'wama-people-{k}') for k in ('look', 'compare', 'take')]
                         + [html.count('sauf : Pas')])
        both = self._render({'rows': [{'number': 1}], 'people': people})
        self.assertLess(both.index('Résultat présent'), both.index('Versions des autres'))

    def test_taking_a_version_back_asks_first_and_says_which(self):
        self.v8.eval("""
            var sent = [], done = 0, clicks = {}, answer = {ok: true, option: true}, asked = [];
            function FormData() { this.append = function (k, v) { sent.push(k + '=' + v); }; }
            var WamaApp = window.WamaApp;
            WamaApp.csrfToken = function () { return ''; }; WamaApp.toast = function () {};
            WamaApp.ask = function (q) { asked.push(q.text); return Promise.resolve(answer); };
            WamaApp.csrfFetch = function (url) { sent.push(url);
                return Promise.resolve({ok: true, status: 200, json: function () { return Promise.resolve({taken: 4}); }}); };
            var host = {querySelectorAll: function (which) {
                var kind = (/wama-people-(\\w+)/.exec(which) || [])[1];
                return kind ? [{dataset: {personCard: '4'}, addEventListener: function (n, f) { clicks[kind] = f; }}] : []; }};
            window.WamaCardVersions.bind(host, {rows: [], people: [{pk: 4, label: 'Version de A', take: '/t/', keeps: true, unkept: ['vos coupes']}]},
                                         {restored: function () { done++; }});
            answer.ok = false; clicks.take();""")
        self.assertEqual((0, 0), (self.v8.eval('sent.length'), self.v8.eval('done')), 'refused : nothing leaves')
        self.v8.eval('answer.ok = true; clicks.take();')
        self.v8.eval('1')
        self.assertEqual('version=4,keep_present=true,/t/', self.v8.eval('sent.join()'))
        self.v8.eval('1')
        self.assertEqual((1, 'Version de A'), (self.v8.eval('done'), self.v8.eval("asked[0].match(/« (.*) »/)[1]")))
        self.assertIn('sans être gardés : vos coupes', self.v8.eval('asked[0]'))

    def test_keeping_is_done_only_when_the_server_says_so(self):
        """A session that ended answers 200 with the login page: the relaunch that follows `keep` must not
        happen (2026-12-04)."""
        self.v8.eval("""
            var heard = [], answer, document = {dispatchEvent: function () {}};
            function FormData() { this.append = function () {}; }
            function CustomEvent() {}
            window.WamaApp.csrfToken = function () { return ''; };
            window.WamaApp.csrfFetch = function () { return Promise.resolve(answer); };
            var WamaApp = window.WamaApp;
            function attempt(ok, body) {
                answer = {ok: ok, status: ok ? 200 : 409,
                          json: function () { return body ? Promise.resolve(body) : Promise.reject(new Error('html')); }};
                window.WamaCardVersions.keep({surface: 'a', pk: 1})
                    .then(function () { heard.push('kept'); }, function () { heard.push('refused'); });
            }""")
        for ok, body, verdict in (('true', 'null', 'refused'), ('false', "{error: 'x'}", 'refused'),
                                  ('true', '{kept: 2}', 'kept')):
            self.v8.eval(f'heard.length = 0; attempt({ok}, {body})')
            with self.subTest(body=body):
                self.assertEqual(verdict, self.v8.eval('heard.join()'))

    def test_the_address_of_a_version_keeps_what_the_address_already_carries(self):
        address = lambda url, n: self.v8.eval(f"window.WamaCardVersions.address('{url}', '{n}')")
        self.assertEqual(['/p/1/', '/p/1/?version=3', '/p/1/?side=output&version=3'],
                         [address('/p/1/', ''), address('/p/1/', '3'), address('/p/1/?side=output', '3')])
