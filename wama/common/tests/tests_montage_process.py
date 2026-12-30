"""Le process « Montage » (`services/montage_process.py`, 2026-12-30) : des images et des vidéos de formes différentes
deviennent une vidéo, joué sur de vrais fichiers.
"""
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from wama.common.services import montage_process as montage
from wama.common.utils.media_probe import probe_audio, probe_video, stream_layout


class MontageRuleTest(SimpleTestCase):

    def test_a_transition_never_takes_more_than_half_of_a_shot(self):
        for lengths, wanted, expected in (([100, 100, 100], 1, [25, 25]), ([100, 25, 100], 1, [12, 12]), ([100, 2, 100], 1, [0, 0]),
                                          ([100, 100], 0, [0]), ([100], 1, [])):
            with self.subTest(lengths=lengths, wanted=wanted):
                self.assertEqual(expected, montage.transition_frames(lengths, wanted, 25))

    def test_the_frame_is_the_chosen_one_else_the_first_shot_and_its_sides_are_even(self):
        for chosen, first, still, expected in (('1080x1920', (640, 480), False, (1080, 1920)), ('', (641, 481), False, (640, 480)),
                                               ('auto', (6000, 4000), True, (1920, 1280)), ('', (3840, 2160), False, (3840, 2160))):
            with self.subTest(chosen=chosen, first=first):
                self.assertEqual(expected, montage.frame_of(chosen, first, still))


class MontageFileTest(SimpleTestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='wama_montage_test_')
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def _photo(self, name, size, color, **saved):
        from PIL import Image
        Image.new('RGB', size, color).save(self.folder / name, **saved)
        return SimpleNamespace(name=name, path=str(self.folder / name))

    def _video(self, name, size, seconds, *, sound=False, rate=10, green_from=None):
        from wama.common.utils.ffmpeg_utils import run_ffmpeg
        then = f",drawbox=color=lime:t=fill:enable='gte(t,{green_from})'" if green_from else ''
        run_ffmpeg(['-f', 'lavfi', '-i', f'color=red:size={size}:rate={rate}:duration={seconds},format=rgb24{then}',
                    *(['-f', 'lavfi', '-i', f'sine=duration={seconds}'] if sound else []), '-pix_fmt', 'yuv420p', self.folder / name])
        return SimpleNamespace(name=name, path=str(self.folder / name))

    def _play(self, *files, cut=None, progress=None, **settings):
        item = SimpleNamespace(name='', _meta=SimpleNamespace(concrete_fields=[SimpleNamespace(name='name')]), **settings)
        self.said = []

        def place(extension, *, source_name):
            return source_name, str(self.folder / f'made.{extension}')
        self.done = []
        ctx = SimpleNamespace(console=self.said.append, progress=progress or self.done.append, output_place=place,
                              kept_ranges=lambda port, rank: (cut or {}).get(rank, []))
        with mock.patch('wama.common.utils.port_fields.ranked_files', return_value=[('work_file', i, f) for i, f in enumerate(files)]):
            made = montage.montage_step()(item, ctx)
        return self.folder / f"made{Path(made['output_ref']).suffix}"

    def _color(self, path, at):
        from PIL import Image

        from wama.common.utils.ffmpeg_utils import run_ffmpeg
        run_ffmpeg(['-ss', at, '-i', path, '-frames:v', '1', self.folder / 'seen.png'])
        with Image.open(self.folder / 'seen.png') as image:
            return tuple(round(v / 255) for v in image.convert('RGB').getpixel((image.width // 2, image.height // 2)))

    def test_images_and_videos_of_any_shape_follow_one_another(self):
        files = [self._video('a.mp4', '160x120', 2, sound=True), self._photo('b.png', (300, 700), 'blue'), self._video('c.mp4', '64x64', 1, rate=25)]
        made = self._play(*files, image_seconds=1.5)
        self.assertEqual({'v:0': ('h264', '160', '120'), 'a:0': ('aac', '48000', '2')}, {s[0]: s[1:4] for s in stream_layout(str(made))})
        self.assertEqual([(1, 0, 0), (0, 0, 1), (1, 0, 0)], [self._color(made, at) for at in (1, 2.7, 4)])
        for probe in (probe_video, probe_audio):
            self.assertAlmostEqual(4.5, float(probe(str(made))['duration']), delta=.12)

    def _flashing(self, name, seconds, *, at=.4, late=0.0, rate=30):
        """Dark and silent, but for a flash and a beep at the same moment ; `late` : its sound BEGINS later than its picture."""
        from wama.common.utils.ffmpeg_utils import run_ffmpeg
        run_ffmpeg(['-f', 'lavfi', '-i', f"color=black:size=64x48:rate={rate}:duration={seconds},format=rgb24,"
                    f"drawbox=color=white:t=fill:enable='between(t,{at},{at + .1})'", '-itsoffset', late, '-f', 'lavfi', '-i',
                    f"aevalsrc='0.8*sin(2*PI*1000*t)*between(t,{at - late},{at - late + .1})':s=48000:d={seconds - late}",
                    '-pix_fmt', 'yuv420p', self.folder / name])
        return SimpleNamespace(name=name, path=str(self.folder / name))

    def _apart(self, path, filled=('-af', 'aresample=async=1:first_pts=0')):
        """What separates each beep from its flash, in seconds. `filled=()` : read as the apps that COUNT samples do."""
        import subprocess

        import numpy as np

        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe

        def read(*asked):
            return subprocess.run([get_ffmpeg_exe(), '-v', 'error', '-i', str(path), *asked, '-'], capture_output=True, check=True).stdout

        def starts(on, step):
            at = np.flatnonzero(on) * step
            return [round(float(t), 3) for i, t in enumerate(at) if not i or t - at[i - 1] > .2]
        light = np.frombuffer(read('-map', '0:v', '-vf', 'fps=100,scale=1:1,format=gray', '-f', 'rawvideo'), np.uint8)
        sound = np.frombuffer(read('-map', '0:a', *filled, '-ac', '1', '-ar', '48000', '-f', 'f32le'), np.float32)
        loud = np.abs(sound[:len(sound) // 48 * 48]).reshape(-1, 48).max(1)
        flashes, beeps = starts(light > 128, .01), starts(loud > .2, .001)
        self.assertEqual(len(flashes), len(beeps))
        return [abs(b - f) for f, b in zip(flashes, beeps)]

    def test_the_sound_stays_with_its_picture_from_the_first_shot_to_the_last(self):
        """Review of 2026-12-30 : each shot ended its picture on a whole frame and its sound on its own length ; half a second apart after twenty shots."""
        shot = self._flashing('a.mp4', 1.013)
        for case in ({}, {'transition': 'fade', 'transition_seconds': .2}, {'cut': {0: [[.3, .813]] * 12}}):
            with self.subTest(case=case):
                apart = self._apart(self._play(*[shot] * (1 if 'cut' in case else 12), **case))
                self.assertEqual((12, True), (len(apart), max(apart) < .045), apart)

    def test_a_sound_that_begins_after_its_picture_keeps_its_place(self):
        """What the assembly of a take writes. The cut that every app shares (`cut_graph`) had the same fault : nearly a second."""
        from wama.common.utils.ffmpeg_utils import run_ffmpeg
        from wama.common.utils.media_cut import cut_graph
        late = self._flashing('late.mkv', 3, at=2.0, late=1.5, rate=25)
        self.assertLess(max(self._apart(late.path)), .045, 'the file itself')
        for transition in ('', 'fade'):                # two sounds that melt are counted by what they hold : the silence must be there
            self.assertLess(max(self._apart(self._play(late, late, transition=transition, transition_seconds=.4))), .045, transition)
        run_ffmpeg([*cut_graph(late.path, [[.5, 2.9], [0, 2.9]], video=True, audio=True), self.folder / 'cut.mp4'])
        for asked in ({}, {'filled': ()}):             # a hole between two instants is lost by who counts samples
            self.assertLess(max(self._apart(self.folder / 'cut.mp4', **asked)), .045, asked)

    def test_the_sound_does_not_hold_the_pictures_in_memory_and_a_big_frame_takes_fewer_shots(self):
        """Review of 2026-12-31, six shots in 1920x1080 that melt : 2.4 GB with the sound read with the picture, 0.9 apart."""
        shots = [{'path': 'a.mp4', 'still': False, 'seconds': 2, 'kept': [[0, 2]], 'sound': True}] * 2
        asked = montage.montage_graph(shots, (64, 48))[0]
        self.assertEqual((4, 2), (asked.count('a.mp4'), asked.count('-vn')))
        graph = asked[asked.index('-filter_complex') + 1]
        self.assertEqual([], [part for part in ('[0:v:0]', '[1:a:0]', '[2:v:0]', '[3:a:0]') if part not in graph], graph)
        with self.assertRaisesRegex(ValueError, '3840×2160 en prend 37 au plus'):
            self._play(self._video('a.mp4', '160x120', 1), cut={0: [[0, .1]] * 40}, frame='3840x2160')

    def test_a_melt_at_a_rate_that_is_not_whole_keeps_every_picture_at_its_moment(self):
        shot = self._flashing('a.mp4', 1.0, rate='24000/1001')
        apart = self._apart(self._play(*[shot] * 20, transition='fade', transition_seconds=.2))
        self.assertEqual((20, True), (len(apart), max(apart) < .045), apart)

    def test_what_is_masked_of_a_file_put_twice_is_masked_both_times(self):
        """The card shows one track per file : its first place holds the cut."""
        shot, photo = self._video('a.mp4', '160x120', 2, green_from=.9), self._photo('b.png', (160, 120), 'blue')
        made = self._play(shot, photo, shot, cut={0: [[1, 2]]}, image_seconds=1)
        self.assertAlmostEqual(3, float(probe_video(str(made))['duration']), delta=.1)
        self.assertEqual([(0, 1, 0), (0, 0, 1), (0, 1, 0)], [self._color(made, at) for at in (.5, 1.5, 2.5)])

    def test_the_making_is_followed_and_an_end_asked_in_the_middle_leaves_no_file(self):
        shot = self._video('a.mp4', '640x480', 3, rate=25)
        self._play(shot)
        self.assertEqual(sorted(self.done), self.done)
        self.assertGreater(self.done[-1], 90)
        (self.folder / 'made.mp4').unlink()

        def ended(value):
            if value > 5:
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self._play(shot, progress=ended)
        self.assertFalse((self.folder / 'made.mp4').exists())

    def test_more_shots_than_the_memory_takes_is_said_before_anything_is_made(self):
        shot = self._video('a.mp4', '160x120', 1)
        with self.assertRaisesRegex(ValueError, str(montage.MOST_PIECES)):
            self._play(shot, cut={0: [[0, .1]] * (montage.MOST_PIECES + 1)})
        self.assertEqual([], self.done)

    def test_a_transition_shortens_the_whole_and_goes_through_black(self):
        files = [self._photo(f'{color}.png', (160, 120), color) for color in ('red', 'blue', 'lime')]
        made = self._play(*files, image_seconds=2, transition='black', transition_seconds=.6)
        self.assertAlmostEqual(4.8, float(probe_video(str(made))['duration']), delta=.1)
        self.assertEqual([(1, 0, 0), (0, 0, 0), (0, 0, 1), (0, 0, 0), (0, 1, 0)], [self._color(made, at) for at in (.5, 1.7, 2.4, 3.1, 4.4)])

    def test_what_the_card_hides_of_a_video_is_not_shown_and_its_order_is_kept(self):
        cut = {0: [[2, 3], [0, .5]]}
        made = self._play(self._video('a.mp4', '160x120', 3, sound=True, green_from=1.9), self._photo('b.png', (160, 120), 'blue'), cut=cut, image_seconds=1)
        self.assertAlmostEqual(2.5, float(probe_video(str(made))['duration']), delta=.12)
        self.assertEqual([(0, 1, 0), (1, 0, 0), (0, 0, 1)], [self._color(made, at) for at in (.5, 1.2, 2)])

    def test_the_sound_can_be_left_out(self):
        made = self._play(self._video('a.mp4', '160x120', 1, sound=True), keep_sound=False)
        self.assertEqual(['v:0'], [s[0] for s in stream_layout(str(made))])

    def test_a_photo_held_upright_stays_upright_and_a_lone_photo_stays_an_image(self):
        from PIL import Image
        exif = Image.Exif()
        exif[0x0112] = 6                                  # the camera was turned a quarter
        photo = self._photo('a.jpg', (200, 100), 'blue', exif=exif)
        for frame, expected in (('', (100, 200)), ('300x300', (300, 300))):
            with self.subTest(frame=frame):
                made = self._play(photo, frame=frame)
                self.assertEqual('.png', made.suffix)
                with Image.open(made) as image:
                    self.assertEqual(expected, image.size)
        made = self._play(photo, self._photo('b.png', (50, 50), 'red'), image_seconds=.5)
        self.assertEqual(('100', '200'), next(s[2:4] for s in stream_layout(str(made)) if s[0] == 'v:0'))

    def test_a_file_that_cannot_be_shown_says_its_name(self):
        (self.folder / 'son.mp3').write_bytes(b'x')
        with self.assertRaisesRegex(ValueError, 'son.mp3'):
            self._play(SimpleNamespace(name='son.mp3', path=str(self.folder / 'son.mp3')))
