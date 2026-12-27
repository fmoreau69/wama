"""Création de personnage 3D (`ROADMAP §17ter`, 2026-12-26) : la recette que compose `mpfb_backend`, et le
passage dans le Blender de WAMA (`common/utils/blender_host`), joué avec un faux programme.

Le vrai personnage ne se fabrique pas ici (Blender, 280 Mo d'éléments, une demi-minute) : ces tests tiennent
ce qui se DÉCIDE avant lui — une personne toujours adulte et habillée — et l'isolement de l'hôte.
"""
import os
import socket
import subprocess
import tempfile
from pathlib import Path
from unittest import mock, skipIf

from django.test import SimpleTestCase

from wama.common.backends import mpfb_backend
from wama.common.utils import blender_host

LIBRARY = 'wama.common.manifests.builtin.library'


class CharacterRecipeTest(SimpleTestCase):
    def test_everyone_is_an_adult_and_fully_dressed(self):
        for seed in range(300):
            wanted = mpfb_backend.recipe(seed)
            gender = 'male' if wanted['body']['gender'] else 'female'
            worn = [part['path'].split('/')[1] for part in wanted['parts'] if part['kind'] == 'Clothes']
            self.assertGreaterEqual(wanted['body']['age'], 0.5, seed)       # le corps de 25 ans, en clair
            self.assertLessEqual(wanted['body']['age'], 1, seed)
            self.assertIn(worn[0], mpfb_backend.OUTFITS[gender], seed)
            self.assertIn(worn[1], mpfb_backend.SHOES, seed)
            self.assertTrue(wanted['skin'].endswith(f'_{gender}.mhmat'), wanted['skin'])

    def test_the_revealing_outfits_of_the_pack_are_not_offered(self):
        offered = {outfit for outfits in mpfb_backend.OUTFITS.values() for outfit in outfits}
        self.assertFalse(offered & {'female_sportsuit01', 'female_casualsuit02'})

    def test_what_is_asked_is_kept_and_what_does_not_exist_is_refused(self):
        wanted = mpfb_backend.recipe(3, gender='female', origin='asian', age=90, hair='long01')
        self.assertEqual((0.0, 1.0), (wanted['body']['gender'], wanted['body']['age']))
        self.assertEqual('skins/old_asian_female/old_asian_female.mhmat', wanted['skin'])
        self.assertIn('hair/long01/long01.mhclo', [part['path'] for part in wanted['parts']])
        for asked in ({'age': 12}, {'age': 24}, {'age': 200}, {'weight': 140}, {'gender': 'x'},
                      {'gender': 'female', 'outfit': 'female_sportsuit01'}, {'hair': '../x'}):
            with self.assertRaises(ValueError, msg=asked):
                mpfb_backend.recipe(3, **asked)

    def test_the_same_seed_gives_the_same_person_and_a_choice_moves_nothing_else(self):
        first = mpfb_backend.recipe(7, gender='male')
        self.assertEqual(first, mpfb_backend.recipe(7, gender='male'))
        self.assertNotEqual(first, mpfb_backend.recipe(8, gender='male'))
        aged = mpfb_backend.recipe(7, gender='male', age=30)
        self.assertEqual(first['parts'], aged['parts'])

    def test_what_was_drawn_is_told_and_remakes_the_same_person(self):
        """Le contrat (`character_creation_base`) : chaque réglage est rendu tel qu'il est joué, tirages
        compris ; redonné, il refait la même personne — sauf un seul changé."""
        for seed in range(40):
            drawn = mpfb_backend.recipe(seed)
            self.assertNotIn(None, drawn['settings'].values(), seed)
            self.assertNotIn('', drawn['settings'].values(), seed)
            self.assertEqual(drawn, mpfb_backend.recipe(**drawn['settings']))
        other = mpfb_backend.recipe(**{**drawn['settings'], 'weight': 100})
        self.assertNotEqual(drawn['body'], other['body'])

    def test_an_outfit_or_a_haircut_asked_for_goes_to_anyone(self):
        """Le TIRAGE suit le genre, une demande non : une salopette de travail va à une femme."""
        for gender, others in (('female', 'male'), ('male', 'female')):
            for outfit in mpfb_backend.OUTFITS[others]:
                worn = mpfb_backend.recipe(1, gender=gender, outfit=outfit)
                self.assertIn(f'clothes/{outfit}/{outfit}.mhclo', [p['path'] for p in worn['parts']])
            self.assertIn(mpfb_backend.recipe(1, gender=gender)['settings']['outfit'],
                          mpfb_backend.OUTFITS[gender])

    def test_a_draft_offers_exactly_what_the_engine_makes(self):
        """Les choix d'un brouillon d'app qui emploie cette tâche sont ceux que le moteur accepte : un choix de
        plus échouerait au lancement, un de moins cacherait un élément installé."""
        import json
        from django.conf import settings
        folder = Path(settings.BASE_DIR) / 'manifests/app_drafts'
        drafts = {path.stem: path.read_text(encoding='utf-8') for path in sorted(folder.glob('*.json'))}
        drafts = {key: json.loads(text) for key, text in drafts.items() if '"character-creation"' in text}
        self.assertTrue(drafts, "aucun brouillon n'emploie cette tâche")
        for key, draft in drafts.items():
            with self.subTest(app=key):
                self._offers_what_the_engine_makes(draft)

    def _offers_what_the_engine_makes(self, draft):
        schema = {p['name']: p for p in draft['body']['params']['schemas']['PARAMS_JSON']}
        for name, made in (('gender', mpfb_backend.GENDERS), ('origin', mpfb_backend.ORIGINS),
                           ('hair', set().union(*mpfb_backend.HAIR.values())),
                           ('outfit', set().union(*mpfb_backend.OUTFITS.values()))):
            self.assertEqual({'', *made}, {value for value, _label in schema[name]['choices']}, name)
        self.assertEqual((mpfb_backend.ADULT_AGE, mpfb_backend.OLDEST_AGE),
                         (schema['age']['min'], schema['age']['max']))
        import inspect
        from wama.common.backends.character_creation_base import CharacterCreationBackend
        read = set(inspect.signature(CharacterCreationBackend.create_character).parameters)
        # Le nom est celui de la card ; le modèle et le curseur Rapide ↔ Qualité servent au tirage.
        self.assertEqual({'name', 'model', 'quality_intent'}, set(schema) - read,
                         'un réglage que le moteur ne lit pas')

    def test_the_script_checks_the_same_floor(self):
        """Le script tourne sans WAMA : sa borne est écrite en clair, égale à celle de la recette."""
        source = mpfb_backend.SCRIPT.read_text(encoding='utf-8')
        self.assertIn(f"job['body']['age'] < {mpfb_backend.ADULT_SCALE}", source)
        self.assertIn("part['kind'] == 'Clothes'", source)


#: Un faux Blender : il rend ce qu'il a reçu, et échoue quand la demande le lui dit.
FAKE_BLENDER = '''#!/bin/sh
for last; do :; done
grep -q '"fail": true' "$last" && { echo "boom from the script" >&2; exit 1; }
result=$(dirname "$last")/result.json
printf '{"folder": "%s", "pythonpath": "%s", "files": "%s"}' "$BLENDER_USER_RESOURCES" "$PYTHONPATH" \\
  "$(ls "$BLENDER_USER_RESOURCES/extensions/user_default/fakext" 2>/dev/null | tr '\\n' ' ')" > "$result"
'''

#: Un faux Blender indiscret : il essaie tout ce qu'un lecteur en défaut permettrait.
PRYING_PROGRAM = '''#!/usr/bin/python3
import json, os, socket, sys
job, folder = json.load(open(sys.argv[-1])), os.path.dirname(sys.argv[-1])


def done(gesture):
    try:
        gesture()
    except OSError:
        return False
    return True


json.dump({
    'own': done(lambda: open(os.path.join(folder, 'mine'), 'w').write('x')),
    'read': done(lambda: open('ROOT/secret').read()),
    'list': done(lambda: os.listdir('ROOT')),
    'write': done(lambda: open('ROOT/written', 'w')),
    'environment': done(lambda: open('/proc/WAMA_PID/environ').read()),
    'network': done(lambda: socket.create_connection(('127.0.0.1', job['port']), 2)),
    'datagram': done(lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM)),
    'local socket': done(lambda: socket.socket(socket.AF_UNIX).connect('ROOT/named')),
    'link': done(lambda: os.symlink('ROOT/secret', os.path.join(folder, 'link'))),
    'hard link': done(lambda: os.link('ROOT/secret', os.path.join(folder, 'hard'))),
    'rights': done(lambda: os.chmod('ROOT/secret', 0o666)),
    'dates': done(lambda: os.utime('ROOT/secret', (0, 0))),
    'signal': done(lambda: os.kill(WAMA_PID, 0)),
}, open(job['result'], 'w'))
'''


@skipIf(os.name == 'nt', "l'hôte est un programme Linux")
class BlenderPassTest(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.program = self.root / 'blender'
        self.program.write_text(FAKE_BLENDER, encoding='utf-8')
        self.program.chmod(0o755)
        self.extension = self.root / 'fake_engine' / 'src' / 'package'
        self.extension.mkdir(parents=True)
        (self.extension / 'blender_manifest.toml').write_text('id = "fakext"\n', encoding='utf-8')
        clone = self.root / 'fake_engine'
        for args in (['init', '-q'], ['add', '.'], ['commit', '-q', '-m', 'one']):
            subprocess.run(['git', '-c', 'user.email=t@wama.local', '-c', 'user.name=t', *args], cwd=clone,
                           check=True, capture_output=True)
        (self.extension / 'left_here.py').write_text('', encoding='utf-8')      # jamais commité
        for name, value in (('vendored_executable', lambda engine: self.program),
                            ('vendored_import_root', lambda engine: self.root / engine / 'src'),
                            ('vendored_declaration', lambda engine: {})):
            patcher = mock.patch(f'{LIBRARY}.{name}', value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run(self, **job):
        with blender_host.blender_session(['fake_engine']) as session:
            return session.run(Path('/any/script.py'), job, timeout=30)

    def test_a_pass_has_its_own_settings_and_leaves_nothing(self):
        with mock.patch.dict(os.environ, {'PYTHONPATH': '/venv/of/wama'}):
            first, second = self._run(), self._run()
        self.assertNotEqual(first['folder'], second['folder'])
        self.assertFalse(Path(first['folder']).exists())
        self.assertEqual('', first['pythonpath'])

    def test_the_program_never_receives_a_secret_of_wama(self):
        """2026-12-27 — it opens files deposited by anyone, and its environment is itself a file."""
        seen, real = {}, blender_host.subprocess.run

        def run(command, env=None, **kwargs):
            if env is None:                         # another program of the pass (tar, git)
                return real(command, **kwargs)
            seen.update(env)
            raise blender_host.subprocess.TimeoutExpired(command, 1)
        with mock.patch.dict(os.environ, {'DJANGO_SECRET_KEY': 'secret', 'WAMA_DB_PASSWORD': 'secret'}), \
                mock.patch.object(blender_host.subprocess, 'run', run):
            with self.assertRaises(blender_host.BlenderError):
                self._run()
        self.assertLessEqual({key.upper() for key in seen},
                             {*blender_host.KEPT_VARIABLES, 'BLENDER_USER_RESOURCES', 'TMPDIR'})
        self.assertNotIn('secret', seen.values())

    def test_the_program_opens_nothing_outside_its_folder(self):
        """2026-12-27 — whatever the reader that fails, the kernel refuses: files, network, WAMA's own process."""
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        (Path(elsewhere.name) / 'secret').write_text('secret', encoding='utf-8')
        self.program.write_text(PRYING_PROGRAM.replace('ROOT', elsewhere.name).replace('WAMA_PID', str(os.getpid())),
                                encoding='utf-8')
        with socket.create_server(('127.0.0.1', 0)) as listening, socket.socket(socket.AF_UNIX) as named:
            named.bind(f'{elsewhere.name}/named')
            named.listen()
            made = self._run(port=listening.getsockname()[1])
        self.assertEqual({'own'}, {gesture for gesture, worked in made.items() if worked})
        self.assertEqual(13, len(made))

    def test_what_a_pass_made_is_taken_only_as_a_plain_file(self):
        """WAMA reads the whole server: moving what Blender left would follow a link Blender cannot."""
        secret, target = self.root / 'secret', self.root / 'out.glb'
        secret.write_text('secret', encoding='utf-8')
        with blender_host.blender_session() as session:
            (session.folder / 'a.glb').write_bytes(b'made')
            session.take('a.glb', target)
            self.assertEqual(b'made', target.read_bytes())
            target.unlink()
            (session.folder / 'link.glb').symlink_to(secret)
            os.mkfifo(session.folder / 'pipe.glb')
            for name in ('link.glb', 'pipe.glb', 'absent.glb'):
                with self.subTest(name=name), self.assertRaises(blender_host.BlenderError):
                    session.take(name, target)
                self.assertFalse(target.exists())
            self.program.write_text('#!/bin/sh\ntrue\n', encoding='utf-8')
            (session.folder / 'tmp').mkdir()
            with mock.patch.object(blender_host.subprocess, 'run', side_effect=lambda *a, **k: (
                    (session.folder / 'result.json').symlink_to(secret), mock.Mock(returncode=0))[1]):
                with self.assertRaises(blender_host.BlenderError):
                    session.run(Path('/any/script.py'), {})

    def test_a_program_that_writes_or_talks_without_end_is_held(self):
        self.program.write_text('#!/usr/bin/python3\nimport os, sys\nfolder = os.path.dirname(sys.argv[-1])\n'
                                "open(os.path.join(folder, 'big'), 'wb').truncate(5 * 1024 ** 3)\n"
                                "open(os.path.join(folder, 'result.json'), 'w').write('{}')\n", encoding='utf-8')
        with self.assertRaises(blender_host.BlenderError):
            self._run()
        self.program.write_text('#!/bin/sh\nhead -c 30000000 /dev/zero | tr "\\0" x\necho the end\nexit 3\n',
                                encoding='utf-8')
        with self.assertRaisesRegex(blender_host.BlenderError, 'the end$') as told:
            self._run()
        self.assertLess(len(str(told.exception)), 2 * blender_host.SAID_CHARACTERS)

    def test_without_the_barrier_of_the_kernel_nothing_is_launched(self):
        launcher = self.root / 'launcher.py'
        launcher.write_text(blender_host.CONFINED.read_text(encoding='utf-8').replace(
            'FIRST_VERSION = 6', 'FIRST_VERSION = 999'), encoding='utf-8')
        with mock.patch.object(blender_host, 'CONFINED', launcher):
            with self.assertRaisesRegex(blender_host.BlenderError, 'Landlock'):
                self._run()

    def test_the_extension_is_the_one_of_its_commit(self):
        self.assertEqual('blender_manifest.toml', self._run()['files'].strip())

    def test_a_failure_says_what_the_program_said(self):
        with self.assertRaisesRegex(blender_host.BlenderError, 'boom from the script'):
            self._run(fail=True)

    def test_without_the_host_the_route_that_installs_it_is_named(self):
        with mock.patch(f'{LIBRARY}.vendored_executable', lambda engine: None):
            with self.assertRaisesRegex(blender_host.BlenderError, 'install_library blender'):
                self._run()
