"""The FILES a lot line gives an element — one common path (2026-11-06, Fabien : « fais la brique
commune pour le -r de l'imager et du synthesizer »).

The imager (`-r` → the guiding image), the synthesizer (`-r` → the voice to clone) and the composer
(`-r` → the song to cover) read the column and then LOST it : nothing joined it to the card. A line
now goes to the PORTS of its app (`batch_parsers.line_file_ports`, the Studio's rule, the file's
nature choosing among candidates) and each file is received like on the card
(`line_file_inputs` : a path is DESIGNATED, an address goes to the element's declared source).
"""
import shutil
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

#: A prompt-first app with two work ports of two natures, and no `-i` (the composer's shape).
COVER_PORTS = [
    {'id': 'prompt', 'group': 'prompt', 'types': ['prompt']},
    {'id': 'work_score', 'group': 'travail', 'types': ['score']},
    {'id': 'work_audio', 'group': 'travail', 'types': ['audio']},
]


class TheReferenceGoesToThePortOfItsNatureTest(SimpleTestCase):

    def _port(self, reference, ports=COVER_PORTS, **line):
        from wama.common.utils.batch_parsers import line_to_ports
        return line_to_ports({'reference': reference, **line}, ports)[0]

    def test_among_several_work_ports_the_file_chooses_by_its_nature(self):
        self.assertEqual({'work_audio': 'theme.wav'}, self._port('theme.wav'))
        self.assertEqual({'work_score': 'song.abc'}, self._port('song.abc'))
        self.assertEqual({'work_score': 'photo.png'}, self._port('photo.png'),
                         'no port of that nature : the first candidate, as before')

    def test_the_main_work_port_stays_to_the_input_of_the_line(self):
        ports = self._port('other.wav', input='first.wav')
        self.assertEqual({'work_score': 'first.wav', 'work_audio': 'other.wav'}, ports)


class ABatchLineGivesItsFilesTest(TestCase):
    """Through the REAL import route of each app : what the line names is on the element."""

    def setUp(self):
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('batch_line_files', password='x')
        for app in ('imager', 'synthesizer'):
            for role in (DEFAULT_APP_ACCESS.get(app) or {}).get('roles', []):
                self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        self.files = {}
        for app, name in (('imager', 'guide.png'), ('synthesizer', 'voice.wav')):
            folder = get_app_media_path(app, self.user.id, 'input')
            folder.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(b'\x89PNG' if name.endswith('.png') else b'RIFF')
            self.files[app] = f"{app_media_dir(app, self.user.id, 'input')}/{name}"

    def _post(self, url_name, text, field='batch_file'):
        upload = SimpleUploadedFile('lot.txt', text.encode('utf-8'), content_type='text/plain')
        return self.client.post(reverse(url_name), {field: upload}).json()

    def test_the_imager_line_joins_its_image_and_follows_the_mode_of_the_card(self):
        from wama.imager.models import ImageGeneration
        out = self._post('imager:import_batch',
                         f'-p "a lighthouse" -r "{self.files["imager"]}"\n'
                         '-p "a harbour" -r "https://example.org/sea.jpg"\n-p "a boat"\n')
        guided, remote, plain = (ImageGeneration.objects.get(pk=pk) for pk in out['children_ids'])
        self.assertEqual((self.files['imager'], 'img2img'),
                         (guided.reference_image.name, guided.generation_mode))
        self.assertEqual(('https://example.org/sea.jpg', 'img2img'),
                         (remote.source_url, remote.generation_mode))
        self.assertEqual(('', 'txt2img'), (plain.reference_image.name or '', plain.generation_mode))

    def test_the_synthesizer_line_joins_its_voice(self):
        from wama.synthesizer.models import VoiceSynthesis
        out = self._post('synthesizer:batch_create',
                         f'-p "Bonjour à tous" -r "{self.files["synthesizer"]}"\n-p "Au revoir"\n')
        cloned, plain = (VoiceSynthesis.objects.get(pk=pk) for pk in out['synthesis_ids'])
        self.assertEqual(self.files['synthesizer'], cloned.voice_reference.name)
        self.assertFalse(plain.voice_reference)

    def test_a_file_the_user_cannot_read_drops_its_line_and_says_why(self):
        from wama.synthesizer.models import VoiceSynthesis
        out = self._post('synthesizer:batch_create',
                         '-p "Bonjour" -r "users/999999/synthesizer/input/voice.wav"\n-p "Salut"\n')
        self.assertEqual(1, len(out['synthesis_ids']), out)
        self.assertTrue(any(w.startswith('Ligne 1') for w in out['warnings']), out['warnings'])
        self.assertFalse(VoiceSynthesis.objects.filter(voice_reference__contains='999999').exists())

    #: One address of each nature, for an app whose line is a file.
    SOURCES = {'audio': 'a.mp3', 'image': 'a.png', 'video': 'a.mp4', 'document': 'a.pdf'}

    def _lots(self):
        """(surface, route, model, schema, the head of a line) of every lot an app offers."""
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        from wama.common.app_registry import APP_CATALOG, principal_text_port, studio_node_ports
        from wama.common.manifests.codegen.urls_gen import served_route
        from wama.common.utils.app_modes import element_schema, get_domain, surface_domains, surface_routes
        from wama.common.utils.detail_registry import DetailRegistry
        for surface in DetailRegistry.registered_apps():
            app, prefix = surface_routes(surface)
            if app not in APP_CATALOG or APP_CATALOG[app].get('sandbox'):      # twins are regenerated
                continue
            route = served_route(app, 'batch_create', None, prefix=prefix)
            if not route:
                continue
            for role in (DEFAULT_APP_ACCESS.get(app) or {}).get('roles', []):
                self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
            model = DetailRegistry.get(surface)['model']
            ports = (studio_node_ports(app) or {}).get('inputs') or []
            # What the line is made of, read in the declarations (second reviewer, 2026-12-06 : no
            # app named here) : what the surface's domains accept, else its work ports' natures ;
            # a card whose principal port is a text takes a text.
            natures = [n for d in surface_domains(app, surface) for n in get_domain(app, d).get('accepts') or ()] \
                or [t for p in ports if p.get('group') == 'travail' for t in p.get('types') or []]
            nature = next((n for n in natures if n in self.SOURCES), '')
            probe = model()
            if principal_text_port(ports) or not nature:
                head = '-p "words"'
            else:
                head = f'-i "https://example.org/{self.SOURCES[nature]}"'
                if hasattr(probe, 'media_type'):
                    probe.media_type = nature
            # A talking head : it WEARS a 3D object, its line names a face. What also RETURNS 3D objects (a
            # converter, 2026-12-28) takes them as its matter.
            made = ((studio_node_ports(app) or {}).get('output') or {}).get('types') or []
            if '3d' not in made and any('3d' in (p.get('types') or []) for p in ports):
                head = '-p "words" -r "face.png"'
            yield surface, f'{app}:{route}', model, element_schema(probe), head

    def test_a_line_gives_its_settings_to_its_element_in_every_app(self):
        """2026-12-04 : six apps and the generator read the options of a line, then lost them ; a value
        that cannot be read was replaced by the lot's, with or without a word. One reader for all
        (`batch_parsers.line_settings`) : the line decides its element, an unreadable value drops it and
        says why, an unknown name is told, the other lines are created."""
        from wama.common.utils.param_schema import NUMERIC_TYPES, _pget
        seen = []
        for surface, route, model, schema, head in self._lots():
            columns = {f.name for f in model._meta.concrete_fields}
            numbers = [p for p in schema if _pget(p, 'type') in NUMERIC_TYPES and _pget(p, 'name') in columns]
            setting = next((p for p in numbers if _pget(p, 'min') is not None and not _pget(p, 'show_if')
                            and _pget(p, 'type') != 'intent'),
                           next(p for p in schema if _pget(p, 'type') in NUMERIC_TYPES))
            name = _pget(setting, 'name')
            value = (_pget(setting, 'min') or 0) + (_pget(setting, 'step') or 1)
            with self.subTest(surface=surface, setting=name):
                before = set(model.objects.values_list('pk', flat=True))
                out = self._post(route, '\n'.join((f'{head} --{name} {value}', f'{head} --{name} beaucoup',
                                                   f'{head} --no_such_setting 3')))
                made = model.objects.exclude(pk__in=before).order_by('pk')
                self.assertEqual(2, len(made), out)
                if name in columns:
                    self.assertEqual([True, False], [getattr(m, name) == value for m in made],
                                     'the line decides its element, and only its own')
                said = ' '.join(out['warnings'])
                self.assertIn('beaucoup', said)
                self.assertIn('no_such_setting', said)
                # Every line refused : nothing is created, and the answer says why (2026-12-06 : six
                # views copied that answer after `born_lines`, which now says it — `NoLineRetained`).
                before = set(model.objects.values_list('pk', flat=True))
                upload = SimpleUploadedFile('lot.txt', f'{head} --{name} beaucoup'.encode('utf-8'),
                                            content_type='text/plain')
                r = self.client.post(reverse(route), {'batch_file': upload})
                self.assertEqual(400, r.status_code, r.content[:300])
                self.assertIn('beaucoup', r.json().get('error', ''))
                self.assertFalse(model.objects.exclude(pk__in=before).exists())
            seen.append(surface)
        self.assertGreater(len(seen), 9, seen)

    def test_every_other_name_on_a_schema_leads_a_line_to_its_setting(self):
        """2026-12-07 (Fabien : « aligner le Studio avec ce qui existe ») : the other names of a setting
        in a lot file (`--voice`, `--cfg`) lived in three tables of the apps, which the Studio did not
        read. They are declared on the setting (`Param.line_names`) and read by the one reader, app and
        Studio alike. A name that another setting of the same schema already carries would never be
        reached : it is refused here."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.app_modes import app_schemas
        from wama.common.utils.batch_parsers import line_settings
        seen = []
        for app in APP_CATALOG:
            for domain, schema in app_schemas(app):
                for p in schema or ():
                    p = p if isinstance(p, dict) else p.to_dict()
                    for other in p.get('line_names') or ():
                        seen.append(f"{app}.{domain or ''}.{p['name']}:{other}")
                        with self.subTest(name=seen[-1]):
                            warnings = []
                            self.assertEqual({p['name']: 'x'},
                                             line_settings({'options': {other: 'x'}}, schema, warnings))
                            self.assertEqual([], warnings)
        self.assertGreater(len(seen), 10, seen)

    def test_the_avatarizer_line_reads_only_an_audio_its_author_can_read(self):
        """Its batch checked the confinement only : the audio of another account passed. It is now
        DESIGNATED like on the card — and a refused line is dropped with its reason, instead of a
        job born without audio."""
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        from wama.avatarizer.models import AvatarJob
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        from wama.studio.tests.tests_entries import _avatar_ports
        for role in (DEFAULT_APP_ACCESS.get('avatarizer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        folder = get_app_media_path('avatarizer', self.user.id, 'input')
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'speech.wav').write_bytes(b'RIFF')
        mine = f"{app_media_dir('avatarizer', self.user.id, 'input')}/speech.wav"
        other = get_user_model().objects.create_user('batch_line_other', password='x')
        theirs_dir = get_app_media_path('avatarizer', other.id, 'input')
        theirs_dir.mkdir(parents=True, exist_ok=True)
        (theirs_dir / 'secret.wav').write_bytes(b'RIFF')
        theirs = f"{app_media_dir('avatarizer', other.id, 'input')}/secret.wav"
        with _avatar_ports():
            out = self._post('avatarizer:batch_create',
                             f'-i "{mine}" -r "avatar.png"\n-i "{theirs}" -r "avatar.png"\n')
        jobs = AvatarJob.objects.filter(user=self.user)
        self.assertEqual([mine], [j.audio_input.name for j in jobs], out)
        self.assertTrue(any(w.startswith('Ligne 2') for w in out['warnings']), out['warnings'])


class ALotOfSettingsTest(SimpleTestCase):
    """The lot of an app that declares no input (`batch_parsers.settings_batch_parser`, 2026-12-26) : a
    line is an element, a column is a setting — by its name or another one the schema gives it."""

    SCHEMA = [{'name': 'name', 'label': 'Nom', 'type': 'text', 'line_names': ['nom']},
              {'name': 'kind', 'label': 'Genre', 'type': 'select', 'line_names': ['genre'],
               'choices': [['', 'Au hasard'], ['a', 'Premier'], ['b', 'Second']]},
              {'name': 'age', 'label': 'Âge', 'type': 'model_range', 'min': 20, 'max': 90, 'unit': 'ans'},
              {'name': 'seed', 'label': 'Graine', 'type': 'seed', 'min': 0, 'max': 99}]

    def _read(self, text, suffix='.csv', **options):
        import tempfile
        from wama.common.utils.batch_parsers import line_settings, settings_batch_parser
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f'lot{suffix}'
            path.write_text(text, encoding='utf-8')
            lines, warnings = settings_batch_parser(self.SCHEMA, **options)(str(path))
        self.given = [line.get('input') for line in lines]
        return [line_settings(line, self.SCHEMA) for line in lines], warnings

    def test_an_optional_input_is_given_by_its_line_or_not_at_all(self):
        """`entry` (2026-12-28) : the file of a line beside its settings, a column of files alone, a plain
        list of files — and a line without any stays a line of settings."""
        from wama.common.utils.batch_parsers import settings_line_label
        read, warnings = self._read('fichier;age\nphotos/a.png;\n;30\n', entry=True)
        self.assertEqual(([{}, {'age': '30'}], []), (read, warnings))
        self.assertEqual(['photos/a.png', None], [given or None for given in self.given])
        self.assertEqual('a.png', settings_line_label({'input': 'photos/a.png', 'options': {}}, self.SCHEMA))
        for text, suffix in (('fichier\na.png\nb.png\n', '.csv'), ('a.png\nb.png\n', '.txt')):
            self._read(text, suffix, entry=True)
            self.assertEqual(['a.png', 'b.png'], self.given, text)
        _read, warnings = self._read('fichier;prompt;age\na.png;un texte;30\n', entry=True)
        self.assertEqual((['a.png'], 1), (self.given, len(warnings)), 'an instruction is still said aside')

    def test_a_table_names_its_settings_and_an_empty_cell_is_not_given(self):
        read, warnings = self._read('nom;genre;Âge;seed\nPaul;a;;12\n;b;40;\n')
        self.assertEqual([{'name': 'Paul', 'kind': 'a', 'seed': '12'}, {'kind': 'b', 'age': '40'}], read)
        self.assertEqual([], warnings)

    def test_one_column_is_enough_and_tags_read_the_same(self):
        self.assertEqual([{'seed': '3'}, {'seed': '4'}], self._read('seed\n3\n4\n')[0])
        self.assertEqual([{'kind': 'a', 'age': '30'}], self._read('--genre a --age 30\n', '.txt')[0])

    def test_a_file_that_names_no_setting_is_not_a_lot_and_a_role_is_said(self):
        read, warnings = self._read('un\ndeux\n', '.txt')
        self.assertEqual([], read)
        self.assertTrue(warnings)
        read, warnings = self._read('input;age\na.png;30\n')
        self.assertEqual([{'age': '30'}], read)
        self.assertTrue(any('input' in w for w in warnings), warnings)

    def test_the_template_is_a_lot_its_own_reader_takes(self):
        from wama.common.utils.batch_parsers import settings_template_response
        from wama.common.utils.param_schema import refuse_unreadable
        text = settings_template_response('demo', self.SCHEMA).content.decode('utf-8')
        read, _warnings = self._read(text, '.txt')
        self.assertEqual([{'kind': 'a', 'age': '55'}], read, 'an example inside the bounds, no fixed seed')
        refuse_unreadable(self.SCHEMA, read[0])
        self.assertIn('a (Premier)', text, 'what a column of choices accepts is written')

    def test_the_template_names_the_file_column_of_an_optional_input_only(self):
        from wama.common.utils.batch_parsers import settings_template_response
        for entry in (True, False):
            text = settings_template_response('demo', self.SCHEMA, entry=entry).content.decode('utf-8')
            self.assertEqual(entry, 'fichier : facultatif' in text)
            read, _warnings = self._read(text, '.txt', entry=entry)
            self.assertEqual([{'kind': 'a', 'age': '55'}], read)

    def test_an_app_with_inputs_reads_its_lots_as_before(self):
        from wama.common.utils.batch_parsers import is_csv_header_batch
        self.assertFalse(is_csv_header_batch('age;kind\n30;a\n'))
        self.assertTrue(is_csv_header_batch('age;kind\n30;a\n', self.SCHEMA))
