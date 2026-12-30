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

    def test_a_passage_never_takes_more_than_half_of_a_shot(self):
        for durations, wanted, expected in (([4, 4, 4], 1, [1, 1]), ([4, 1, 4], 1, [.5, .5]), ([4, .06, 4], 1, [0, 0]), ([4, 4], 0, [0]), ([4], 1, [])):
            with self.subTest(durations=durations, wanted=wanted):
                self.assertEqual(expected, montage.passages(durations, wanted))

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

    def _play(self, *files, cut=None, **settings):
        item = SimpleNamespace(name='', _meta=SimpleNamespace(concrete_fields=[SimpleNamespace(name='name')]), **settings)
        self.said = []

        def place(extension, *, source_name):
            return source_name, str(self.folder / f'made.{extension}')
        ctx = SimpleNamespace(console=self.said.append, progress=lambda *a: None, output_place=place)
        with mock.patch('wama.common.utils.port_fields.card_inputs', return_value=[('work_file', f) for f in files]), \
                mock.patch('wama.common.utils.media_cut.card_kept', side_effect=lambda item, port, rank: (cut or {}).get(rank, {})):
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

    def test_a_passage_shortens_the_whole_and_goes_through_black(self):
        files = [self._photo(f'{color}.png', (160, 120), color) for color in ('red', 'blue', 'lime')]
        made = self._play(*files, image_seconds=2, transition='black', transition_seconds=.6)
        self.assertAlmostEqual(4.8, float(probe_video(str(made))['duration']), delta=.1)
        self.assertEqual([(1, 0, 0), (0, 0, 0), (0, 0, 1), (0, 0, 0), (0, 1, 0)], [self._color(made, at) for at in (.5, 1.7, 2.4, 3.1, 4.4)])

    def test_what_the_card_hides_of_a_video_is_not_shown_and_its_order_is_kept(self):
        cut = {0: {'kept': [[2, 3], [0, .5]], 'kept_duration': 1.5}}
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
