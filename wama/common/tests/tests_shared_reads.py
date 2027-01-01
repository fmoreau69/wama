"""Ce qu'un compte peut LIRE de l'arbre d'un autre, et ce qu'un visiteur peut déclencher
(2026-11-06, audit de sécurité — chaque garde a été rouge avant son correctif) :

  - `in_user_home` / `readable_by` jugent le chemin NORMALISÉ : `users/<moi>/../<autre>/…` n'est
    pas chez moi ;
  - les sites qui reçoivent un chemin passent par la désignation commune (`designated_source`) :
    l'extraction de texte de l'avatarizer ne lit plus le fichier d'autrui ;
  - l'arbre du gestionnaire ne déploie pas le dossier d'un autre compte ;
  - le JSON des voix, injecté dans un `<script>`, ne peut pas le fermer ;
  - l'enrichissement de prompt n'appelle pas de LLM pour un visiteur.
"""
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.utils.media_paths import in_user_home, readable_by

User = get_user_model()


class NormalisedPathsTest(TestCase):

    def setUp(self):
        self.me = User.objects.create_user('wama_reads_me')
        self.other = User.objects.create_user('wama_reads_other')

    def test_a_parent_segment_does_not_make_another_tree_mine(self):
        forged = f'users/{self.me.id}/../{self.other.id}/temp/x.txt'
        self.assertFalse(in_user_home(forged, self.me.id))
        self.assertFalse(readable_by(forged, self.me))
        self.assertTrue(in_user_home(f'users/{self.me.id}/temp/./a/../x.txt', self.me.id))

    def test_climbing_above_the_media_root_is_never_mine(self):
        self.assertFalse(in_user_home(f'users/{self.me.id}/../../../etc/passwd', self.me.id))
        self.assertFalse(readable_by('../../etc/passwd', self.me))


class AnotherAccountsFilesTest(TestCase):

    def setUp(self):
        if 'media_tests' not in str(settings.MEDIA_ROOT).replace('\\', '/'):
            self.skipTest('MEDIA_ROOT non redirigé : rien n’est écrit')
        self.me = User.objects.create_user('wama_reads_reader')
        self.victim = User.objects.create_user('wama_reads_victim')
        self.me.groups.add(Group.objects.get_or_create(name='role:communication')[0])
        folder = Path(settings.MEDIA_ROOT) / f'users/{self.victim.id}/temp'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'private_note.txt').write_text('WITNESS-OF-B', encoding='utf-8')
        self.client = Client()
        self.client.force_login(self.me)

    def test_the_document_text_does_not_read_the_file_of_another_account(self):
        # La lecture du texte d'un document (geste commun de la cellule de saisie, R300 : ex-
        # `avatarizer:extract_text`) passe par la désignation commune.
        reply = self.client.post(reverse('common:document_text'),
                                 {'media_path': f'users/{self.victim.id}/temp/private_note.txt'})
        self.assertEqual(reply.status_code, 403)
        self.assertNotIn(b'WITNESS-OF-B', reply.content)

    def test_its_own_file_is_still_extracted(self):
        mine = Path(settings.MEDIA_ROOT) / f'users/{self.me.id}/temp'
        mine.mkdir(parents=True, exist_ok=True)
        (mine / 'note.txt').write_text('MY-TEXT', encoding='utf-8')
        reply = self.client.post(reverse('common:document_text'),
                                 {'media_path': f'users/{self.me.id}/temp/note.txt'})
        self.assertEqual(reply.status_code, 200)
        self.assertIn(b'MY-TEXT', reply.content)

    def test_a_sent_document_gives_its_text_and_an_unreadable_one_is_turned_down(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        url = reverse('common:document_text')
        reply = self.client.post(url, {'file': SimpleUploadedFile('consigne.md', 'UNE CONSIGNE'.encode())})
        self.assertEqual(200, reply.status_code)
        self.assertEqual('UNE CONSIGNE', reply.json()['text'].strip())
        reply = self.client.post(url, {'file': SimpleUploadedFile('photo.png', b'\x89PNG')})
        self.assertEqual(400, reply.status_code)
        self.assertIn('.png', reply.json()['error'])
        self.assertEqual(400, self.client.post(url, {}).status_code)
        self.client.logout()
        self.assertNotEqual(200, self.client.post(url, {'file': SimpleUploadedFile('a.txt', b'x')}).status_code)

    def test_the_assistant_reads_a_document_by_the_same_view(self):
        from wama.tool_api import execute_tool
        mine = Path(settings.MEDIA_ROOT) / f'users/{self.me.id}/temp'
        mine.mkdir(parents=True, exist_ok=True)
        (mine / 'consigne.txt').write_text('A FOX IN THE SNOW', encoding='utf-8')
        got = execute_tool('read_document_text', {'file_path': f'users/{self.me.id}/temp/consigne.txt'}, self.me)
        self.assertEqual('A FOX IN THE SNOW', got.get('text', '').strip(), got)
        got = execute_tool('read_document_text',
                           {'file_path': f'users/{self.victim.id}/temp/private_note.txt'}, self.me)
        self.assertIn('error', got)
        self.assertNotIn('WITNESS-OF-B', str(got))

    def test_the_file_tree_does_not_unfold_another_accounts_folder(self):
        reply = self.client.get(reverse('filemanager:api_children'),
                                {'path': f'users/{self.victim.id}/temp'})
        self.assertEqual(reply.status_code, 403)
        self.assertNotIn(b'private_note.txt', reply.content)
        listing = self.client.get(reverse('filemanager:api_children'), {'path': 'users'})
        self.assertEqual(listing.status_code, 403)

    def test_its_own_folder_still_unfolds(self):
        mine = Path(settings.MEDIA_ROOT) / f'users/{self.me.id}/temp'
        mine.mkdir(parents=True, exist_ok=True)
        (mine / 'visible.txt').write_text('x', encoding='utf-8')
        reply = self.client.get(reverse('filemanager:api_children'),
                                {'path': f'users/{self.me.id}/temp'})
        self.assertEqual(reply.status_code, 200)
        self.assertIn(b'visible.txt', reply.content)


class ScriptInjectionTest(TestCase):

    def test_a_voice_name_cannot_close_the_script_block(self):
        # L'échappement vit au gabarit depuis le 2026-11-07 (`|script_json`) : c'est la page qui
        # se juge, et les deux gabarits qui posent ces groupes passent par la brique.
        from django.template import Context, Template
        from wama.common.utils import voice_options
        hostile = [{'label': 'x', 'options': [{'value': 'v', 'label': '</script><script>x()</script>'}]}]
        with mock.patch.object(voice_options, 'get_voice_groups', return_value=hostile):
            groups = voice_options.voice_groups_json(None)
        rendered = Template('{% load wama_json %}{{ g|script_json }}').render(Context({'g': groups}))
        self.assertNotIn('</script>', rendered)
        self.assertEqual(json.loads(rendered), hostile, 'le JSON reste lisible tel quel')
        for page in ('synthesizer/templates/synthesizer/index.html',
                     'avatarizer/templates/avatarizer/index.html'):
            text = (Path(settings.BASE_DIR) / 'wama' / page).read_text(encoding='utf-8')
            self.assertIn('voice_groups_json|default:"[]"|script_json', text)

    def test_the_two_patched_scripts_still_parse(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent')
        for rel in ('media_library/js/media-library.js', 'studio/js/wama-studio.js'):
            src = (Path(settings.BASE_DIR) / 'staticfiles' / rel).read_text(encoding='utf-8')
            MiniRacer().eval('(function(){' + src + '\n})')       # parse, n'exécute pas

    def test_the_license_and_the_pipeline_label_are_escaped_where_they_are_drawn(self):
        base = Path(settings.BASE_DIR) / 'wama'
        library = (base / 'media_library/static/media_library/js/media-library.js').read_text('utf-8')
        studio = (base / 'studio/static/studio/js/wama-studio.js').read_text('utf-8')
        self.assertRegex(library, r'\[[^\]]*\basset\.license\b[^\]]*\]\.filter\(Boolean\)\.map\(esc\)')
        self.assertIn('${esc(r.license)}', library)
        for bare in ('${asset.license}', '${r.license}'):
            self.assertNotIn(bare, library)
        self.assertIn("esc(a.label) + '</span>'", studio)
        self.assertNotIn("+ a.label + '</span>'", studio)


def _concept_targets():
    """(app, field, element model) of every DECLARED concept prompt whose element keeps what was
    understood (`<field>_processed`) — read from `PROMPT_TARGETS`, no app named."""
    from wama.common.utils.app_metadata import PROCESSED_SUFFIX, PROMPT_TARGETS
    from wama.common.utils.preview_registry import PreviewRegistry
    out = []
    for app, targets in PROMPT_TARGETS.items():
        model = PreviewRegistry.get_model(app)
        for tgt in targets:
            field = tgt.get('field')
            if tgt.get('kind') == 'concept' and model is not None \
                    and hasattr(model, f'{field}{PROCESSED_SUFFIX}'):
                out.append((app, field, model))
    return out


class UnderstoodPromptTest(TestCase):
    """2026-11-24 (decision of Fabien : « what the system understood must be shown to the user ») —
    a CONCEPT prompt is understood, not enriched : the ✨ button runs the launch pipeline for it,
    what a launch understood is kept beside the typed text, and typing again drops it."""

    def test_the_fleet_is_measured(self):
        self.assertTrue(_concept_targets(), 'no declared concept prompt keeps what it understood')

    def test_the_button_understands_a_concept_prompt_by_its_declaration(self):
        from wama.common.utils import app_metadata
        for app, field, _model in _concept_targets():
            with self.subTest(app=app), \
                    mock.patch.object(app_metadata, 'process_prompt_for',
                                      return_value={'prompt': 'human face, logo'}) as pipeline, \
                    mock.patch('wama.common.utils.prompt_enrichment.enrich_on_demand') as enrich:
                self.assertEqual('human face, logo',
                                 app_metadata.enrich_prompt_value(app, field, 'les visages'))
                enrich.assert_not_called()
                self.assertIs(True, pipeline.call_args.kwargs['enrich'])
            with mock.patch.object(app_metadata, 'process_prompt_for',
                                   return_value={'prompt': 'les visages'}), \
                    self.assertRaises(RuntimeError):
                app_metadata.enrich_prompt_value(app, field, 'les visages')

    def test_the_offered_targets_are_understood_by_their_declaration_without_the_llm(self):
        """2026-11-24 (A.5, targets offered checked) : a term the field DECLARES is understood by
        its declaration — a description made of them costs no LLM and survives one that does not
        answer ; only the free rest goes to the pipeline, and comes back after the known ones."""
        from wama.common.services.model_coverage import canonical_class
        from wama.common.utils import app_metadata, prompt_pipeline
        declared = [(app, t['field'], t['vocabulary'])
                    for app, targets in app_metadata.PROMPT_TARGETS.items()
                    for t in targets if t.get('vocabulary')]
        self.assertTrue(declared, 'no field offers targets')
        for app, field, vocab in declared:
            with self.subTest(app=app, field=field):
                terms = vocab['terms']
                self.assertEqual([t['concept'] for t in terms],
                                 [canonical_class(t['concept']) for t in terms],
                                 'a declared concept is written under its common name')
                default = app_metadata.default_prompt(app, field)
                self.assertTrue(default, 'the field is born with its offered targets')
                with mock.patch.object(prompt_pipeline, 'process_prompt',
                                       side_effect=AssertionError('the LLM was called')):
                    res = app_metadata.process_prompt_for(app, field, default, full=True)
                self.assertEqual(', '.join(t['concept'] for t in terms if t.get('default')),
                                 res['prompt'])
                self.assertEqual(default, res['original'])
                first = terms[0]
                with mock.patch.object(prompt_pipeline, 'process_prompt',
                                       return_value={'prompt': 'red car'}) as pipeline:
                    mixed = app_metadata.process_prompt_for(
                        app, field, f"{first['text'].upper()}, la voiture rouge", full=True)
                self.assertEqual('la voiture rouge', pipeline.call_args.args[0],
                                 'only the free rest goes to the pipeline')
                self.assertEqual(f"{first['concept']}, red car", mixed['prompt'])

    def test_what_a_launch_understood_is_kept_and_typing_again_drops_it(self):
        from django.contrib.auth.models import User as Account
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.app_metadata import apply_prompt_state, keep_processed_prompt
        owner = Account.objects.create_user('wama_understood')
        for app, field, model in _concept_targets():
            with self.subTest(app=app):
                item = _instance(model, owner)
                setattr(item, field, 'les visages')
                self.assertFalse(keep_processed_prompt(item, field, {'prompt': 'les visages',
                                                                     'original': 'les visages'}),
                                 'nothing changed : nothing kept')
                self.assertTrue(keep_processed_prompt(item, field, {
                    'prompt': 'human face', 'original': 'les visages', 'translated': True}))
                item.refresh_from_db()
                self.assertEqual('human face', getattr(item, f'{field}_processed'))
                self.assertTrue(item.prompt_trace[field]['translated'])
                touched = apply_prompt_state(item, field, 'les visages et les logos', 'user')
                self.assertEqual('', getattr(item, f'{field}_processed'),
                                 'the typed text changed : what was understood of the old one goes')
                self.assertIn(f'{field}_processed', touched)


class TheModalsPostTheDisplayedFaceTest(SimpleTestCase):
    """The imager's modal posted the ORIGINAL under the `processed` state, which
    `apply_prompt_state` writes into `<field>_processed` : saving an enriched card replaced the
    enriched text by the typed one (2026-08-05 → 2026-10-04). Nothing says so at run time. Since
    2026-11-24 the common modal cycle posts every two-state prompt — its DISPLAYED text with the
    other fields, its state read at the controller — and no app does it by hand any more (the
    imager's and the composer's copies were removed ; moved from `composer/tests_prompt_harness`)."""

    COMMON = 'common/js/wama-params.js'

    def test_the_common_cycle_posts_the_state_of_every_two_state_prompt(self):
        import re
        root = Path(settings.BASE_DIR)
        for served in (root / 'wama' / 'common' / 'static' / self.COMMON,
                       root / 'staticfiles' / self.COMMON):
            with self.subTest(file=served.name, served='staticfiles' in served.parts):
                src = served.read_text(encoding='utf-8')
                self.assertIn("textarea[data-prompt-state][name]", src)
                self.assertTrue(re.search(r"fd\.set\(t\.name \+ '_state', ctrl \? ctrl\.snapshot\(\)"
                                          r"\.state", src), 'the state is read at the controller')

    def test_no_app_posts_a_prompt_state_by_hand(self):
        import re
        hand = re.compile(r"fd\.(?:set|append)\('\w*_state'|fd\.(?:set|append)\('\w+',[^;]*\.original\b")
        found = []
        for script in (Path(settings.BASE_DIR) / 'wama').glob('*/static/**/*.js'):
            if 'common' in script.relative_to(Path(settings.BASE_DIR) / 'wama').parts[:1]:
                continue
            if hand.search(script.read_text(encoding='utf-8', errors='replace')):
                found.append(str(script.relative_to(settings.BASE_DIR)))
        self.assertEqual([], found, 'a modal posts its prompt state by hand : the common cycle does')


class PromptOfAVideoThatStartsFromAnImageTest(TestCase):
    """2027-01-01, generation #4104 : « animate this image », enriched WITHOUT seeing the photo, was sent as
    rustling leaves and a sunrise for a photo of a concert. A target that declares `first_frame` is enriched
    from what its image shows — at the ingestion, at the launch and by the ✨ button —, or not at all."""

    SHOWN = 'Three musicians play on a small stage under blue light.'

    def setUp(self):
        from django.core.cache import cache
        cache.clear()                                       # in memory under `manage.py test`
        self.owner = User.objects.create_user('wama_first_frame')

    def _cards(self, guided=True):
        """(app, field, a card that starts from an image) for every declaration of the fleet."""
        from django.apps import apps
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.app_metadata import PROMPT_TARGETS
        declared = [(app, t) for app, targets in PROMPT_TARGETS.items() for t in targets if t.get('first_frame')]
        self.assertTrue(declared, 'no target declares the image its generation starts from')
        for app, target in declared:
            spec = target['first_frame']
            item = _instance(apps.get_model(target['model']), self.owner)
            values = {target['field']: 'animate this image', spec['field']: 'wama_first_frame.png',
                      spec['when']['field']: spec['when']['equals'] if guided else 'other',
                      f"{target['field']}_processed": '', 'status': 'PENDING'}
            for name in values:
                item._meta.get_field(name)                  # a declaration names real fields
            type(item).objects.filter(pk=item.pk).update(**values)
            item.refresh_from_db()
            yield app, target['field'], item

    def _chain(self, shown=SHOWN):
        """The vision model and the language model, both replaced : (reads the image, writes the prompt)."""
        see = mock.patch('wama.common.utils.reference_comprehension.describe_first_frame', return_value=shown)
        write = mock.patch('wama.common.utils.llm_utils.llm_chat',
                           return_value=('three musicians play, the drummer nods, blue light, one shot', None))
        for patch in (see, write, mock.patch('wama.common.utils.prompt_enrichment.enrichment_enabled',
                                             return_value=True)):
            self.addCleanup(patch.stop)
        return see.start(), write.start()

    def _enrichers(self, app, field, item):
        """The three ways a prompt is enriched, each on the SAME card."""
        from wama.common.utils.app_metadata import enrich_instance_prompts, process_prompt_for
        client = Client()
        client.force_login(self.owner)
        return {
            'ingestion': lambda: enrich_instance_prompts(app, item, user=self.owner),
            'launch': lambda: process_prompt_for(app, field, getattr(item, field), instance=item),
            'button': lambda: client.post(reverse('common:enrich_prompt'), content_type='application/json',
                                          data=json.dumps({'prompt': getattr(item, field), 'app': app,
                                                           'field': field, 'item': item.pk})).json()}

    def _systems(self, write):
        return [call.kwargs['messages'][0]['content'] for call in write.call_args_list]

    def test_every_way_to_enrich_it_is_told_what_the_image_shows(self):
        from django.core.cache import cache
        see, write = self._chain()
        for way in ('ingestion', 'launch', 'button'):
            for app, field, item in self._cards():
                with self.subTest(app=app, way=way):
                    cache.clear()
                    see.reset_mock(), write.reset_mock()
                    self._enrichers(app, field, item)[way]()
                    see.assert_called_once()
                    self.assertTrue(str(see.call_args.args[0]).endswith('wama_first_frame.png'))
                    self.assertIn(self.SHOWN, self._systems(write)[-1])

    def test_an_image_that_cannot_be_read_leaves_the_prompt_as_typed(self):
        _see, write = self._chain(shown='')
        for app, field, item in self._cards():
            with self.subTest(app=app):
                ways = self._enrichers(app, field, item)
                self.assertEqual([], ways['ingestion']())
                self.assertEqual('animate this image', ways['launch']())
                self.assertIn('image de départ', ways['button']()['error'])
                write.assert_not_called()

    def test_a_card_that_starts_from_no_image_is_enriched_as_before(self):
        see, write = self._chain()
        for app, field, item in self._cards(guided=False):
            with self.subTest(app=app):
                self._enrichers(app, field, item)['ingestion']()
                see.assert_not_called()
                self.assertNotIn('STARTS FROM AN IMAGE', self._systems(write)[-1])

    def test_a_card_launched_or_rewritten_during_the_reading_is_not_overwritten(self):
        see, _write = self._chain()
        for app, field, item in self._cards():
            for change in ({'status': 'RUNNING'}, {field: 'another text'}):
                with self.subTest(app=app, change=change):
                    rows = type(item).objects.filter(pk=item.pk)
                    rows.update(**{'status': 'PENDING', field: 'animate this image'})
                    item.refresh_from_db()
                    see.side_effect = lambda *a, **k: rows.update(**change) and self.SHOWN
                    self.assertEqual([], self._enrichers(app, field, item)['ingestion']())
                    item.refresh_from_db()
                    self.assertEqual('', getattr(item, f'{field}_processed'))

    def test_the_button_does_not_read_the_image_of_another_account(self):
        see, _write = self._chain()
        stranger = User.objects.create_user('wama_first_frame_other')
        for app, field, item in self._cards():
            with self.subTest(app=app):
                type(item).objects.filter(pk=item.pk).update(user=stranger)
                self._enrichers(app, field, item)['button']()
                see.assert_not_called()

    def test_an_unchanged_image_is_read_once_and_a_failed_reading_is_tried_again(self):
        import tempfile
        from wama.common.utils.reference_comprehension import describe_first_frame
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch('wama.model_manager.services.vision_probe.describe_image_ollama') as vision:
            image = Path(folder) / 'photo.png'
            image.write_bytes(b'one')
            vision.return_value = {'ok': False, 'error': 'down'}
            self.assertEqual('', describe_first_frame(image))
            vision.return_value = {'ok': True, 'description': self.SHOWN}
            self.assertEqual([self.SHOWN] * 2, [describe_first_frame(image) for _ in range(2)])
            self.assertEqual(2, vision.call_count)
            image.write_bytes(b'another photo')
            describe_first_frame(image)
            self.assertEqual(3, vision.call_count)
            self.assertEqual('', describe_first_frame(Path(folder) / 'absent.png'))

    def test_the_brick_says_that_an_image_not_yet_sent_is_not_read(self):
        import importlib.util
        if importlib.util.find_spec('py_mini_racer') is None:
            self.skipTest('py_mini_racer is absent from this environment')
        from py_mini_racer import MiniRacer
        for unread, expected in (('true', [0, 1, 'info']), ('false', [1, 0, None])):
            with self.subTest(unread=unread):
                v8 = MiniRacer()
                v8.eval("""
                    function el() { return {style: {}, dataset: {}, addEventListener: function () {},
                        querySelector: function () { return null; }, insertAdjacentElement: function () {}}; }
                    var said = [], sent = [];
                    var window = {WamaApp: {toast: function (m, kind) { said.push(kind); }}};
                    var document = {createElement: el, querySelector: function () { return null; }};
                    function fetch(url, o) { sent.push(JSON.parse(o.body).item); return new Promise(function () {}); }
                    var field = el(); field.value = 'animate this image';""")
                v8.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-prompt-enrich.js')
                        .read_text(encoding='utf-8'))
                v8.eval("window.WamaPromptEnrich.attach(field, {app: 'imager', item: 12, unreadImage: "
                        "function () { return %s; }}).enrich();" % unread)
                self.assertEqual(expected, json.loads(v8.eval(
                    'JSON.stringify([sent.length, said.length, said[0] || null])')))
                self.assertEqual([12] if expected[0] else [], json.loads(v8.eval('JSON.stringify(sent)')))

    def test_the_surfaces_of_the_app_give_the_brick_what_it_needs(self):
        root = Path(settings.BASE_DIR) / 'staticfiles/imager/js'
        self.assertIn('item: id', (root / 'settings_modal.js').read_text(encoding='utf-8'))
        self.assertIn('unreadImage: function', (root / 'input_card.js').read_text(encoding='utf-8'))


class VisitorTriggersNoLlmTest(TestCase):

    def test_prompt_enrichment_rejects_a_visitor_before_any_model_call(self):
        with mock.patch('wama.common.utils.app_metadata.enrich_prompt_value') as engine:
            reply = Client().post(reverse('common:enrich_prompt'),
                                  data=json.dumps({'prompt': 'a cat', 'app': 'imager'}),
                                  content_type='application/json')
        self.assertEqual(reply.status_code, 403)
        engine.assert_not_called()

    def test_an_account_still_enriches(self):
        user = User.objects.create_user('wama_reads_enrich')
        client = Client()
        client.force_login(user)
        with mock.patch('wama.common.utils.app_metadata.enrich_prompt_value',
                        return_value='ENRICHED'):
            reply = client.post(reverse('common:enrich_prompt'),
                                data=json.dumps({'prompt': 'a cat', 'app': 'imager'}),
                                content_type='application/json')
        self.assertEqual(reply.json().get('enhanced'), 'ENRICHED')
