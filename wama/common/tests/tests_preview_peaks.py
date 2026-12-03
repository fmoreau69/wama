"""Server-side waveform PEAKS for an audio too heavy for the browser (2026-10-04).

Fabien: « dans Composer, j'ai testé YuE2 ; la forme d'onde de la preview ne s'affiche pas, alors
qu'elle s'affiche sur les cards plus anciennes ». Measured: a 3:52 song in 32-bit float at 48 kHz
weighs 89 MB, beyond the common player's decoding bound (30 MB) — it fell back to a bare timeline.
The front already draws peaks it is given; the preview now gives them for such a file.
"""
import shutil
import tempfile
import importlib.util
from pathlib import Path
from unittest import mock, skipUnless

from django.test import SimpleTestCase, override_settings

from wama.common.utils import preview_utils, waveform


@override_settings(MEDIA_URL='/media/', CACHES={
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class AHeavyAudioGetsItsPeaksTest(SimpleTestCase):

    def setUp(self):
        import numpy as np
        import soundfile as sf
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media, True)
        from django.core.cache import cache
        cache.clear()                      # the « queued » marks of the test before
        # No database here : what waits for the end of a transaction leaves at once.
        commit = mock.patch('django.db.transaction.on_commit', side_effect=lambda send: send())
        commit.start()
        self.addCleanup(commit.stop)
        target = Path(self.media) / 'users/1/composer/output/song.wav'
        target.parent.mkdir(parents=True)
        tone = np.sin(np.linspace(0, 2000, 16000 * 3)).astype('float32')
        sf.write(str(target), tone, 16000, subtype='FLOAT')
        self.url = 'http://localhost/media/users/1/composer/output/song.wav?v=1'

    def _data(self):
        return {'name': 'song.wav', 'url': self.url, 'mime_type': 'audio/x-wav'}

    REL = 'users/1/composer/output/song.wav'

    def _given(self, **kwargs):
        """What the preview gives for the heavy song, and the tasks it sent — decoding is refused."""
        data = self._data()
        with mock.patch.object(preview_utils, 'CLIENT_DECODE_LIMIT_BYTES', 1000), \
                mock.patch('wama.common.tasks.make_dense_peaks_task.delay') as delay, \
                mock.patch.object(waveform, 'compute_peaks', side_effect=AssertionError('in the request')):
            preview_utils._add_server_peaks(data, **kwargs)
        return data, delay

    def test_beyond_the_browser_bound_a_task_draws_the_peaks_never_the_request(self):
        """2026-12-03 (Fabien : « quand je clique sur l'onglet entrée, le temps de chargement est très
        long, d'autant plus pour un audio long ») : ffmpeg decoded the whole file IN the request, 24 to
        34 s, again every day. The face leaves at once and says its wave is on its way."""
        data, delay = self._given()
        self.assertEqual(('pending', None), (data['peaks_status'], data.get('peaks')))
        delay.assert_called_once()
        data, delay = self._given(poll=True)
        self.assertEqual('pending', data['peaks_status'])
        delay.assert_not_called()
        tone = [i % 200 for i in range(2000)]
        with mock.patch.object(waveform, 'compute_peaks', return_value=(tone, 3.0)):
            self.assertTrue(waveform.make_dense_peaks(self.REL))
        data, delay = self._given()
        delay.assert_not_called()
        self.assertEqual((800, 3.0), (len(data['peaks']), data['duration']))
        self.assertNotIn('peaks_status', data)

    def test_a_failed_wave_is_said_and_retried_only_by_a_page_that_opens(self):
        with mock.patch.object(waveform, 'compute_peaks', return_value=(None, 0)):
            self.assertFalse(waveform.make_dense_peaks(self.REL))
        data, delay = self._given(poll=True)
        self.assertEqual('failed', data['peaks_status'])
        delay.assert_not_called()
        data, delay = self._given()
        self.assertEqual('pending', data['peaks_status'])
        delay.assert_called_once()

    def test_a_lost_task_is_asked_again_within_the_hour(self):
        """The « queued » mark kept for thirty days said « calcul en cours » as long : a worker restarted
        loses its task, and the request no longer draws the wave itself."""
        self.assertLessEqual(waveform.DENSE_QUEUED_TTL, 3600)

    def test_a_heavy_sound_has_its_wave_drawn_as_soon_as_a_card_carries_it(self):
        from wama.common.utils import video_compat
        with mock.patch('wama.common.tasks.make_dense_peaks_task.delay') as delay:
            self.assertFalse(video_compat.schedule_wave_on_arrival(self.REL), 'light : the browser draws it')
            with mock.patch.object(preview_utils, 'CLIENT_DECODE_LIMIT_BYTES', 1000):
                self.assertTrue(video_compat.schedule_wave_on_arrival(self.REL))
                self.assertFalse(video_compat.schedule_wave_on_arrival(self.REL), 'once per version')
                self.assertFalse(video_compat.schedule_wave_on_arrival(
                    f'users/1/{video_compat.PLAYBACK_DIR}/song.wav'), 'a playback copy is not a medium')
        delay.assert_called_once_with(self.REL)

    def test_a_container_without_image_is_a_sound_wherever_it_is_shown(self):
        """Card #2352 (2026-12-03) : a microphone recording named `.webm`, Ogg inside, was shown by the
        video player. What the file CONTAINS decides, for the preview and for the editor."""
        from wama.common.utils import media_probe
        shown = []
        for name, image, sound in (('mic.webm', {}, {'container': 'ogg', 'codec': 'opus'}),
                                   ('film.webm', {'codec_name': 'vp9'}, {'container': 'matroska,webm'}),
                                   ('broken.webm', {}, {})):
            (Path(self.media) / name).write_bytes(b'0' * 2000)
            with mock.patch.object(media_probe, 'probe_video_format', return_value=image), \
                    mock.patch.object(media_probe, 'probe_audio_format', return_value=sound):
                shown.append((preview_utils._by_content({'url': f'/media/{name}', 'mime_type': 'video/webm'})['mime_type'],
                              media_probe.content_nature(str(Path(self.media) / name))))
        self.assertEqual([('audio/ogg', 'audio'), ('video/webm', 'video'), ('video/webm', 'video')], shown)
        with mock.patch.object(preview_utils, 'CLIENT_DECODE_LIMIT_BYTES', 1000), \
                mock.patch.object(media_probe, 'probe_audio_format', return_value={'container': 'ogg'}), \
                mock.patch('wama.common.tasks.make_dense_peaks_task.delay'):
            self.assertEqual({'peaks_status': 'pending'}, preview_utils.server_peaks('/media/mic.webm'), 'the editor')
            self.assertIsNone(preview_utils.server_peaks('/media/film.webm'))

    def test_the_wave_is_asked_again_until_it_is_drawn_or_said_unavailable(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer')
        from django.conf import settings
        source = (Path(settings.BASE_DIR) / 'wama/common/static/common/js/media-preview.js').read_text(encoding='utf-8')
        body = source[source.index('const PEAKS_EVERY_MS'):source.index('// Rendu INLINE compact')]
        v8 = MiniRacer()
        v8.eval("""var window = {}, said = [], asked = [], box = {}, shown = box, loop = null;
            var document = {getElementById: function () { return shown; }};
            function faceUrl(base, side) { return base + '?side=' + side; }
            window.WamaAudioPlayer = {setPeaks: function (id, p) { said.push(p); }, waveSaid: function (id, s) { said.push(s); }};
            window.WamaApp = {Poller: function (o) {
              this.start = function () { loop = o; }; this.stop = function () { loop = null; }; }};
            function turn(answer) { if (!loop) return 'over'; var o = loop, url = o.urlTemplate('peaks');
              if (url) { asked.push(url); o.onData('peaks', answer); } return loop ? 'on' : 'over'; }""" + body)
        import json
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var wait = {url: 'a', peaks_status: 'pending', _baseUrl: '/p/1/', side: 'input'}, out = [];
            _drawSound(Object.assign({peaks: [1]}, wait), 'x'); out.push(turn());
            _drawSound(wait, 'x'); out.push(turn({peaks_status: 'pending'}), turn({peaks: [2, 3]}));
            _drawSound(wait, 'x'); out.push(turn({peaks_status: 'failed'}));
            _drawSound(wait, 'x'); for (var i = 0; i < PEAKS_TRIES; i++) turn({peaks_status: 'pending'}); out.push(turn());
            _drawSound(wait, 'x'); shown = {}; out.push(turn({peaks: [9]}));
            return [out, said, asked[0]];
        })())"""))
        self.assertEqual(['over', 'on', 'over', 'over', 'over', 'over'], out[0])
        self.assertEqual([[1], [2, 3], 'failed', 'failed'], out[1], 'another sound in its place is left alone')
        self.assertEqual('/p/1/?side=input&poll=1', out[2], 'a poll : nothing failed is run again')

    def test_the_wave_keeps_its_loudest_point_at_the_preview_resolution(self):
        fine = [0] * 5000
        fine[4999] = 255
        coarse = waveform.coarser_peaks(fine)
        self.assertEqual((800, 255), (len(coarse), coarse[-1]), 'the maximum of each bucket, to the end')
        self.assertEqual([1, 2], waveform.coarser_peaks([1, 2]), 'a short sound is not stretched')

    def test_a_light_audio_stays_decoded_by_the_browser(self):
        data = self._data()
        preview_utils._add_server_peaks(data)
        self.assertNotIn('peaks', data, 'additive: below the bound, nothing changes')

    def test_peaks_already_given_and_other_media_are_left_alone(self):
        given = dict(self._data(), peaks=[1, 2, 3])
        image = dict(self._data(), mime_type='image/png')
        with mock.patch.object(preview_utils, 'CLIENT_DECODE_LIMIT_BYTES', 1000):
            preview_utils._add_server_peaks(given)
            preview_utils._add_server_peaks(image)
        self.assertEqual([1, 2, 3], given['peaks'])
        self.assertNotIn('peaks', image)

    def test_the_bound_is_the_player_s(self):
        """One bound, two places: the server takes over exactly where the player gives up."""
        from django.conf import settings
        js = (Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-audio-player.js'
              ).read_text(encoding='utf-8')
        self.assertIn('MAX_DECODE_BYTES = 30 * 1024 * 1024', js)
        self.assertEqual(30 * 1024 * 1024, preview_utils.CLIENT_DECODE_LIMIT_BYTES)


@skipUnless(importlib.util.find_spec('py_mini_racer') is not None, 'py_mini_racer absent de ce venv')
class TheWaveformReachesTheEndTest(SimpleTestCase):
    """Fabien, 2026-10-04: « la forme d'onde ne s'affiche pas jusqu'au bout dans la preview ».
    The player split the canvas by `ceil(len / W)` samples per column: harmless on decoded PCM,
    wrong on 800 server PEAKS — at 500 px the step was 2 and the last 100 px stayed flat."""

    def _bars(self, peaks, width):
        import json
        from django.conf import settings
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval("var window = {}; var bars = [];"
                "var document = {addEventListener: function () {}};"
                "var canvas = {width: %d, height: 50, getContext: function () { return {"
                "clearRect: function () {}, fillRect: function (x, y, w, h) {"
                "if (w === 1 && h !== 50) bars.push([x, h]); }}; }};" % width)
        src = (Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-audio-player.js')
        v8.eval(src.read_text(encoding='utf-8'))
        v8.eval("window.WamaAudioPlayer.draw(canvas, %s, 0)" % json.dumps(peaks))
        return v8.eval("JSON.stringify(bars)")

    def test_every_column_of_the_canvas_carries_the_audio(self):
        import json
        for count, width in ((800, 500), (800, 1000), (300, 333)):
            with self.subTest(peaks=count, width=width):
                bars = json.loads(self._bars([1.0] * count, width))
                self.assertEqual(width, len(bars))
                self.assertEqual([], [x for x, h in bars if h < 40], 'flat columns: the wave stops early')
