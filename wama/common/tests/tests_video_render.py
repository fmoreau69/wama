"""The common timed video render (`common/utils/video_render.render_video`) — out of
`detections.py` on 2026-10-29, when the enhancer's video upscale became its second caller
(Fabien : « on porte l'upscale vidéo sur le rendu commun en conservant le son comme Anonymizer »).

What is held here, beyond what `tests_detections.RewriteVideoKeepsItsSoundTest` holds for the
blur : a paint that CHANGES the size gives a video of the painted size, its sound copied and in
phase, every frame at its time ; an interrupted render leaves no half-written file.
"""
import os
import shutil
import tempfile

import cv2
from django.test import SimpleTestCase

from wama.common.tests.helpers import frame_times, media_streams, video_with_sound
from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
from wama.common.utils.video_render import render_video


class _Interrupted(BaseException):
    """A stop that is not an `Exception` — a time limit, a worker shutdown."""


class RenderVideoTest(SimpleTestCase):

    def setUp(self):
        if not get_ffmpeg_exe():
            self.skipTest('ffmpeg absent')
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.source = video_with_sound(self.folder, 'talk.mp4', 'aac')

    def test_a_paint_that_doubles_the_size_keeps_the_sound_and_the_frame_times(self):
        seen = []
        written = render_video(
            self.source, lambda index, image: cv2.resize(image, None, fx=2, fy=2),
            os.path.join(self.folder, 'out', 'talk_x2.mp4'),
            on_frame=lambda index, original, painted: seen.append(
                (original.shape[:2], painted.shape[:2])))
        container, streams = media_streams(written)
        self.assertIn('mp4', container)
        self.assertEqual((128, 96), (streams['video']['width'], streams['video']['height']))
        self.assertEqual('aac', streams['audio']['codec_name'], 'the sound is copied')
        self.assertAlmostEqual(float(streams['video']['duration']),
                               float(streams['audio']['duration']), delta=0.12)
        before, after = frame_times(self.source), frame_times(written)
        self.assertEqual(len(before), len(after))
        self.assertLess(max(abs(a - b) for a, b in zip(before, after)), 0.002)
        self.assertEqual(((48, 64), (96, 128)), seen[0], 'the preview gets both images')
        self.assertEqual(len(before), len(seen))

    def test_the_gpu_encoder_keeps_the_frame_times_and_the_sound_or_the_software_one_takes_over(self):
        """2026-11-25 : the encoding table names a GPU encoder of the same quality
        (`video_backend._GPU_EQUIVALENT`, NVENC) ; the render takes it when it opens HERE, else the
        software codec — the same times and sound either way. (The test above, 128 × 96, is under
        NVENC's minimum size : it holds the software path.)"""
        from unittest import mock
        from wama.common.utils import video_render
        from wama.converter.backends.video_backend import rendering_encoding
        self.assertEqual('h264_nvenc', rendering_encoding('mp4', 'aac')['gpu_vcodec'])
        before = frame_times(self.source)
        for gpu in (video_render.gpu_encoder_works('h264_nvenc', 320, 240), False):
            with self.subTest(gpu=gpu), mock.patch.object(
                    video_render, 'gpu_encoder_works', return_value=gpu) as probe:
                written = render_video(
                    self.source, lambda index, image: cv2.resize(image, None, fx=5, fy=5),
                    os.path.join(self.folder, 'out', f'talk_x5_{gpu}.mp4'))
                probe.assert_called_once_with('h264_nvenc', 320, 240)
                _container, streams = media_streams(written)
                self.assertEqual(('h264', 320, 240), (streams['video']['codec_name'],
                                                     streams['video']['width'],
                                                     streams['video']['height']))
                self.assertEqual('aac', streams['audio']['codec_name'])
                after = frame_times(written)
                self.assertEqual(len(before), len(after))
                self.assertLess(max(abs(a - b) for a, b in zip(before, after)), 0.002)

    def test_a_cut_renders_only_the_kept_ranges_end_to_end_with_their_sound(self):
        """2026-12-01 (`ROUTE §10.7.14 ⑱`) : under the card's cut, the render reads the whole
        source and WRITES only the kept frames, each at its time on the kept axis, the sound of
        the same ranges with it — the copied sound (mp4/aac, mkv/opus) as the encoded one
        (mov/pcm → mp4/aac). The paint receives the frame's rank IN THE SOURCE (detections are
        filed by it)."""
        kept = [[0.0, 1.0], [2.0, 3.0]]
        for name, codec, out in (('talk.mp4', 'aac', 'cut.mp4'),
                                 ('talk.mkv', 'libopus', 'cut.mkv'),
                                 ('studio.mov', 'pcm_s16le', 'cut_pcm.mp4')):
            with self.subTest(source=name):
                source = video_with_sound(self.folder, name, codec)
                painted = []
                written = render_video(
                    source, lambda index, image: painted.append(index) or image,
                    os.path.join(self.folder, 'out', out), kept=kept)
                before, after = frame_times(source), frame_times(written)
                self.assertEqual(60, len(before))
                self.assertEqual(list(range(20)) + list(range(40, 60)), painted,
                                 'the masked frames are read, never painted')
                self.assertEqual(40, len(after))
                start = before[0]
                expected = [t - start for t in before[:20]] + [t - start - 1.0 for t in before[40:]]
                self.assertLess(max(abs((a - after[0]) - e) for a, e in zip(after, expected)),
                                0.002, 'each kept frame at its time on the kept axis')
                _container, streams = media_streams(written)
                self.assertAlmostEqual(2.0, float(streams['video']['duration']), delta=0.12)
                self.assertAlmostEqual(2.0, float(streams['audio']['duration']), delta=0.12,
                                       msg='the sound of the kept ranges only')

    def test_a_reordered_cut_renders_the_kept_ranges_in_the_order_of_the_montage(self):
        """2026-12-14 (`ROUTE §10.7.14 ⑳`) : a reordered track gives the kept ranges in the ORDER
        of the montage ; the source is still read and painted in the order of the file (the paint
        gets ranks of the source, rising), then the rendered pieces follow the montage — the
        second second of the source first. Sound and picture keep their length."""
        source = video_with_sound(self.folder, 'talk.mp4', 'aac')
        painted = []

        def paint(index, image):
            painted.append(index)
            marked = image.copy()
            marked[:] = 255 if index >= 40 else 0           # the range [2, 3] in white
            return marked

        written = render_video(source, paint, os.path.join(self.folder, 'out', 'montage.mp4'),
                               kept=[[2.0, 3.0], [0.0, 1.0]])
        self.assertEqual(list(range(20)) + list(range(40, 60)), painted, 'read in the order of the file')
        capture = cv2.VideoCapture(written)
        try:
            shades = []
            while True:
                ok, image = capture.read()
                if not ok:
                    break
                shades.append(float(image.mean()))
        finally:
            capture.release()
        self.assertAlmostEqual(40, len(shades), delta=1)
        self.assertGreater(min(shades[:18]), 200, 'the white range [2, 3] first')
        self.assertLess(max(shades[-18:]), 50, 'then the black range [0, 1]')
        _container, streams = media_streams(written)
        self.assertAlmostEqual(2.0, float(streams['video']['duration']), delta=0.12)
        self.assertAlmostEqual(2.0, float(streams['audio']['duration']), delta=0.12)
        self.assertEqual(['montage.mp4'], os.listdir(os.path.join(self.folder, 'out')),
                         'no working file left')

    def test_nothing_masked_renders_the_whole_video(self):
        written = render_video(self.source, lambda index, image: image,
                               os.path.join(self.folder, 'out', 'whole.mp4'), kept=[])
        self.assertEqual(len(frame_times(self.source)), len(frame_times(written)))

    def test_an_interrupted_render_leaves_no_file_behind(self):
        def paint(index, image):
            if index == 3:
                raise _Interrupted()
            return image

        out = os.path.join(self.folder, 'out')
        with self.assertRaises(_Interrupted):
            render_video(self.source, paint, os.path.join(out, 'talk_cut.mp4'))
        self.assertEqual([], os.listdir(out), 'neither the render nor its half-written file')
