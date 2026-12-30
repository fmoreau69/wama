"""Le process « Assemblage » (`services/assembly_process.py`, 2026-12-28) : les fichiers pris ensemble d'une card
deviennent UN fichier, dans le conteneur le plus simple qui porte toutes les pistes, sans rien réencoder.
"""
import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from wama.common.services import assembly_process as assembly


class SimplestContainerTest(SimpleTestCase):

    def test_the_container_is_the_simplest_that_carries_every_track(self):
        v, a = (lambda codec: ('v', codec)), (lambda codec: ('a', codec))
        for tracks, expected in (
                ([v('vp8')], '.webm'), ([v('vp9'), a('opus')], '.webm'), ([v('h264'), a('aac')], '.mp4'),
                ([a('opus')], '.ogg'), ([a('aac')], '.m4a'), ([a('pcm_s16le')], '.mkv'),
                ([v('h264'), a('opus')], '.mkv'), ([v('vp8'), v('vp8')], '.mkv'),
                ([v('vp8'), a('opus'), a('opus')], '.mkv'), ([a('opus'), a('opus')], '.mkv')):
            with self.subTest(tracks=tracks):
                self.assertEqual(expected, assembly.container_for(tracks))

    def test_a_track_keeps_the_name_its_source_was_given(self):
        for name, expected in (('users/1/temp/takes/x/02_vue-de-face.webm', 'vue de face'), ('entretien.mp4', 'entretien'),
                               ('01_.webm', 'piste')):
            self.assertEqual(expected, assembly.track_name(name))


class AssembledFileTest(SimpleTestCase):
    """De vrais fichiers, écrits comme un navigateur les écrit (`-live` : aucune durée dans l'en-tête)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='wama_assembly_')
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def _record(self, name, *, image=False, sound=False):
        from wama.common.utils.ffmpeg_utils import run_ffmpeg
        path = self.folder / name
        run_ffmpeg([*(['-f', 'lavfi', '-i', 'testsrc=size=160x120:rate=10:duration=2'] if image else []),
                    *(['-f', 'lavfi', '-i', 'sine=duration=2'] if sound else []),
                    *(['-c:v', 'libvpx'] if image else []), *(['-c:a', 'libopus'] if sound else []),
                    '-f', 'webm', '-live', '1', path])
        return SimpleNamespace(name=name, path=str(path))

    def _play(self, *files, name=''):
        said, item = [], SimpleNamespace(name=name, _meta=SimpleNamespace(concrete_fields=[SimpleNamespace(name='name')]))

        def place(extension, *, source_name):
            return f'out/{source_name}', str(self.folder / f'made.{extension}')
        ctx = SimpleNamespace(console=said.append, output_place=place)
        with mock.patch('wama.common.utils.port_fields.card_inputs', return_value=[('work_file', f) for f in files]):
            made = assembly.assembly_step('output_file')(item, ctx)
        return made, said

    def _tracks(self, extension):
        from wama.common.utils.ffmpeg_utils import get_ffprobe_exe
        out = subprocess.run([get_ffprobe_exe(), '-v', 'error', '-of', 'json', '-show_entries',
                              'format=duration:stream=codec_name:stream_tags=title', str(self.folder / f'made{extension}')],
                             capture_output=True, text=True, check=True).stdout
        found = json.loads(out)
        return ([(s['codec_name'], (s.get('tags') or {}).get('title')) for s in found['streams']],
                float((found.get('format') or {}).get('duration') or 0))

    def test_one_source_comes_back_closed_and_nothing_is_encoded_again(self):
        made, _said = self._play(self._record('01_ecran.webm', image=True))
        self.assertEqual({'fields': {'output_file': 'out/ecran.webm'}, 'output_ref': 'out/ecran.webm', 'notices': []}, made)
        tracks, duration = self._tracks('.webm')
        self.assertEqual([('vp8', 'ecran')], tracks)
        self.assertAlmostEqual(2, duration, delta=0.2)

    def test_an_image_and_a_sound_make_one_ordinary_media_named_after_the_card(self):
        made, _said = self._play(self._record('01_camera.webm', image=True), self._record('02_micro.ogg', sound=True), name='Essai 3')
        self.assertEqual('.webm', Path(made['output_ref']).suffix)
        self.assertIn('Essai', made['output_ref'])
        self.assertEqual([('vp8', 'camera'), ('opus', 'micro')], self._tracks('.webm')[0])

    def test_several_views_share_one_file_a_named_track_each(self):
        made, said = self._play(self._record('01_vue-de-face.webm', image=True, sound=True),
                                self._record('02_vue-de-dos.webm', image=True), self._record('03_micro.ogg', sound=True))
        self.assertEqual('out/enregistrement.mkv', made['output_ref'])
        self.assertEqual([('vp8', 'vue de face'), ('opus', 'vue de face'), ('vp8', 'vue de dos'), ('opus', 'micro')],
                         self._tracks('.mkv')[0])
        self.assertIn('3 source(s)', said[-1])

    def test_a_source_that_began_later_starts_later_in_the_file(self):
        folder, self.folder = self.folder, self.folder / 'takes' / '20261229-101500-0123abcd'
        self.folder.mkdir(parents=True)
        files = [self._record('01-1800000000000_face.webm', image=True), self._record('02-1800000001500_micro.ogg', sound=True)]
        self.folder = folder
        _made, said = self._play(*files)
        from wama.common.utils.ffmpeg_utils import get_ffprobe_exe
        out = subprocess.run([get_ffprobe_exe(), '-v', 'error', '-of', 'json', '-show_entries', 'packet=stream_index,pts_time',
                              str(self.folder / 'made.webm')], capture_output=True, text=True, check=True).stdout
        first = {}
        for packet in json.loads(out)['packets']:
            first.setdefault(packet['stream_index'], float(packet['pts_time']))
        self.assertAlmostEqual(1.5, first[1] - first[0], delta=0.05)
        self.assertTrue(any('+1500 ms' in line for line in said), said)
        self.assertEqual([('vp8', 'face'), ('opus', 'micro')], self._tracks('.webm')[0])

    def test_starts_are_used_only_when_all_are_known_and_belong_together(self):
        for starts, expected in (([10.0, 12.5], [0.0, 2.5]), ([10.0, None], [0.0, 0.0]), ([], []),
                                 ([10.0, 10.0 + 13 * 3600], [0.0, 0.0])):
            with self.subTest(starts=starts):
                self.assertEqual(expected, assembly.delays(starts))

    def test_an_unreadable_source_is_named_and_the_others_are_kept(self):
        (self.folder / '02_rien.webm').write_bytes(b'x')
        made, said = self._play(self._record('01_camera.webm', image=True),
                                SimpleNamespace(name='02_rien.webm', path=str(self.folder / '02_rien.webm')))
        self.assertEqual('out/camera.webm', made['output_ref'])
        self.assertTrue(any('rien' in line for line in said), said)
        from wama.common.models import JOB_SUCCESS
        from wama.common.utils.card_chips import notice_chips
        chip, = notice_chips([SimpleNamespace(status=JOB_SUCCESS, output_summary={'notices': made['notices']})])
        self.assertEqual('1 remarque', chip['label'])
        self.assertIn('rien', chip['title'], 'the console is wiped, the card stays')
        with self.assertRaisesRegex(ValueError, 'aucune piste'):
            self._play(SimpleNamespace(name='02_rien.webm', path=str(self.folder / '02_rien.webm')))

    def test_a_failure_of_the_tool_is_told_and_leaves_no_half_file(self):
        recorded = self._record('01_camera.webm', image=True)
        (self.folder / 'made.webm').write_bytes(b'half')
        failed = subprocess.CalledProcessError(1, 'ffmpeg', stderr='moov absent')
        with mock.patch('wama.common.utils.ffmpeg_utils.run_ffmpeg', side_effect=failed), \
                self.assertRaisesRegex(ValueError, 'moov absent'):
            self._play(recorded)
        self.assertFalse((self.folder / 'made.webm').exists())


class DeclaredProcessTest(SimpleTestCase):

    def test_the_generator_writes_its_glue_whole(self):
        from wama.common.manifests.codegen.pipeline_decl import COMMON_PROCESSES
        from wama.common.manifests.codegen.tasks_gen import _common_glue_call
        rendered = _common_glue_call(COMMON_PROCESSES[assembly.ASSEMBLY_KEY], {}, {'outputs': ['output_file']})
        self.assertEqual(('wama.common.services.assembly_process', 'assembly_step', "assembly_step('output_file')"), rendered)
