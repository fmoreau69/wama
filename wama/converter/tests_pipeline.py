"""The converter card carries a PIPELINE — `WAMA_APP_GENERATION_ROUTE §10.6`, decision of Fabien
(2026-10-13): « every application must work as a pipeline ». Its task converted THEN applied the
AI post-processing (upscale, denoise, audio enhancement) to the converted file, rewritten in place.

What is held here, and why each point:

  * two processes — convert, and enhance only when a post-processing is ASKED and the account may
    have one (a guest may not) ;
  * the RAW conversion is kept when a post-processing follows (option 1 of Fabien): replaying the
    post-processing alone (×2 → ×4) starts again from it — never from an already processed file —
    and does not convert again ;
  * withdrawing the post-processing converts again: the output is the plain conversion ;
  * a failed post-processing fails the card (it was asked) but the conversion stays ;
  * the launcher no longer erases the output at the click ; a process has its own ▶.
"""
import os
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from wama.common.models import JOB_FAILURE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.converter import tasks
from wama.converter.function_specs import PIPELINE
from wama.converter.models import ConversionJob


def witness_thirds(path):
    """The analysis of a witness producer : three segments of one second."""
    return [{'start': 0.0, 'end': 1.0}, {'start': 1.0, 'end': 2.0}, {'start': 2.0, 'end': 3.0}]


class _Jobs(TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        self.user = get_user_model().objects.create_user('converter_pipeline', password='x')
        self.conversions, self.enhanced_from = 0, []
        self.enhance_error = None

    def _job(self, **fields):
        source = self.root / 'in' / 'photo.png'
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(b'source')
        fields.setdefault('status', 'RUNNING')
        return ConversionJob.objects.create(user=self.user, input_file='in/photo.png',
                                            input_filename='photo.png', media_type='image',
                                            output_format='webp', **fields)

    # ── stand-ins ──────────────────────────────────────────────────────────────────────────
    def _convert(self, input_path, output_path, output_format, options=None,
                 progress_callback=None):
        self.conversions += 1
        Path(output_path).write_bytes(b'converted')

    def _enhance(self, job, path, console, progress, ensure_model=None, ctx=None):
        if self.enhance_error:
            raise self.enhance_error
        self.ensure_model = ensure_model
        self.enhanced_from.append(Path(path).read_bytes())
        Path(path).write_bytes(Path(path).read_bytes() + b'+' + (job.upscale or 'ai').encode())

    def _run(self, job, process=None):
        ConversionJob.objects.filter(pk=job.pk).update(status='RUNNING')
        with mock.patch('wama.common.backends.manager.route_for_nature',
                        return_value=self._convert), \
                mock.patch('wama.converter.utils.cross_app.apply_cross_app_options',
                           side_effect=self._enhance), \
                mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            tasks.convert_media_task.run(job.pk, process)
        job.refresh_from_db()
        return job

    def _states(self, job):
        return {row.node_id: row.status for row in process_runs.lines(job)}

    def _read(self, field_file):
        return (self.root / field_file.name).read_bytes()


class ProcessesTest(_Jobs):

    def _keys(self, job):
        return [s.key for s in PIPELINE.applicable(job, PIPELINE.requested_model(job))]

    def test_the_post_processing_takes_place_only_when_asked_and_allowed(self):
        self.assertEqual(['convert'], self._keys(self._job()))
        self.assertEqual(['convert', 'enhance'], self._keys(self._job(upscale='x2')))
        with mock.patch('wama.accounts.permissions.is_guest_account', return_value=True):
            self.assertEqual(['convert'], self._keys(self._job(upscale='x2')))


class ConversionRunTest(_Jobs):

    def test_a_plain_conversion_is_the_output(self):
        job = self._run(self._job())
        self.assertEqual({'convert': JOB_SUCCESS}, self._states(job))
        self.assertEqual(b'converted', self._read(job.output_file))
        self.assertFalse(job.converted_file)

    def test_an_object_goes_through_the_real_engine_with_the_settings_of_its_card(self):
        """2026-12-27 (`ROADMAP §17ter.1`) — no stand-in : the card's columns reach Blender, and what
        it measured is said in the console of the element."""
        from wama.common.manifests.builtin.library import vendored_executable
        from wama.common.services.ui_smoke import witness_geometry
        from wama.common.utils.media_probe import probe_object3d
        if vendored_executable('blender') is None:
            self.skipTest('Blender de WAMA non installé')
        job = self._job(object_unit='cm', object_ground=True)
        (self.root / job.input_file.name).with_suffix('.stl').write_bytes(witness_geometry('.stl'))
        ConversionJob.objects.filter(pk=job.pk).update(
            input_file=str(Path(job.input_file.name).with_suffix('.stl')), input_filename='cube.stl',
            media_type='3d', output_format='glb', status='RUNNING')
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.common.utils.task_skeleton.TaskContext.console') as console:
            tasks.convert_media_task.run(job.pk)
        job.refresh_from_db()
        self.assertEqual('SUCCESS', job.status, job.error_message)
        seen = probe_object3d(str(self.root / job.output_file.name))['attributes']
        self.assertEqual(([0.01, 0.02, 0.03], 'm'), (seen['size'], seen['units']))
        self.assertTrue(any('volume fermé' in str(call.args[0]) for call in console.call_args_list))

    def test_a_video_whose_card_masks_a_part_is_converted_without_it(self):
        """2026-11-29 (`ROUTE §10.7.14 ⑱`) — the trade of the converter : it EXPORTS the media as
        the card cut it. Real files, the real backend : a 3 s video, its middle third masked on a
        track of its file, converted — the output lasts what is kept, the source stays whole, the
        process keeps the cut in its photo, and lifting the mask stales it."""
        from wama.common.catalog.data_types import DataType
        from wama.common.catalog.marks import DERIVED, Track
        from wama.common.services.process_pipeline import CUT_KEY
        from wama.common.tests.helpers import media_streams, video_with_sound
        from wama.common.tests.tests_media_marks import _only
        from wama.common.utils import media_marks as mm
        _only(self, mm.Producer(
            track=Track('thirds', 'Thirds', kind=DataType.SEGMENTS, origin='thirds',
                        gestures=('mask',), edits=DERIVED),
            natures=('video',), detect=f'{__name__}:witness_thirds'))
        (self.root / 'in').mkdir(parents=True, exist_ok=True)
        source = video_with_sound(str(self.root / 'in'), 'clip.mp4', 'aac')
        size = Path(source).stat().st_size
        job = ConversionJob.objects.create(
            user=self.user, input_file='in/clip.mp4', input_filename='clip.mp4',
            media_type='video', output_format='mp4', status='RUNNING')
        self.assertTrue(mm.make_media_marks('in/clip.mp4', 'thirds'))
        mm.edit_card_track(job, 'work.thirds', 'mask', 1, user=self.user)
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch.object(tasks, 'converter_eta_key_size',
                                  wraps=tasks.converter_eta_key_size) as eta:
            tasks.convert_media_task.run(job.pk, None)
        job.refresh_from_db()
        learned = [call.kwargs['size_bytes'] for call in eta.call_args_list
                   if 'size_bytes' in call.kwargs]
        self.assertEqual([size], learned, 'the time is learned on the file of the card, the one '
                                          'its progress view predicts from')
        self.assertEqual(('SUCCESS', {'convert': JOB_SUCCESS}), (job.status, self._states(job)),
                         job.error_message)
        _container, streams = media_streams(str(self.root / job.output_file.name))
        for kind in ('video', 'audio'):
            self.assertAlmostEqual(2.0, float(streams[kind]['duration']), delta=0.25, msg=kind)
        self.assertEqual(size, Path(source).stat().st_size, 'the source is never modified')
        self.assertEqual({'work': [[1.0, 2.0]]},
                         process_runs.line(job, 'convert').settings_snapshot[CUT_KEY])
        self.assertEqual(set(), PIPELINE.refresh(job))
        mm.edit_card_track(job, 'work.thirds', 'undo', user=self.user)
        self.assertEqual({'convert'}, PIPELINE.refresh(job), 'the cut changed : to convert again')

    def test_the_raw_conversion_is_kept_and_the_post_processing_works_on_a_copy(self):
        job = self._run(self._job(upscale='x2'))
        self.assertEqual({'convert': JOB_SUCCESS, 'enhance': JOB_SUCCESS}, self._states(job))
        self.assertEqual(b'converted', self._read(job.converted_file), 'the raw stays raw')
        self.assertEqual(b'converted+x2', self._read(job.output_file))

    def test_replaying_the_post_processing_starts_again_from_the_raw_conversion(self):
        job = self._run(self._job(upscale='x2'))
        ConversionJob.objects.filter(pk=job.pk).update(upscale='x4')
        job.refresh_from_db()
        self.assertEqual({'enhance'}, PIPELINE.refresh(job))
        job = self._run(job)
        self.assertEqual(1, self.conversions, 'not converted again')
        self.assertEqual([b'converted', b'converted'], self.enhanced_from,
                         'never from an already processed file')
        self.assertEqual(b'converted+x4', self._read(job.output_file))

    def test_withdrawing_the_post_processing_makes_the_plain_conversion_the_output(self):
        job = self._run(self._job(upscale='x2'))
        ConversionJob.objects.filter(pk=job.pk).update(upscale='')
        job.refresh_from_db()
        self.assertIn('convert', PIPELINE.refresh(job))
        job = self._run(job)
        self.assertEqual(b'converted', self._read(job.output_file))
        self.assertFalse(job.converted_file)

    def test_a_failed_post_processing_fails_the_card_and_keeps_the_conversion(self):
        self.enhance_error = RuntimeError('GPU out of memory')
        job = self._run(self._job(upscale='x2'))
        self.assertEqual('FAILURE', job.status)
        self.assertEqual(JOB_FAILURE, self._states(job)['enhance'])
        self.assertEqual(b'converted', self._read(job.converted_file))

    def test_the_post_processing_receives_the_skeletons_route_to_its_models(self):
        """2026-11-02: the post-processing loads a model (DeepFilterNet for sound) — it asks the
        route first, through the skeleton's `ensure_model`, like every glue."""
        self._run(self._job(upscale='x2'))
        self.assertEqual('ensure_model', getattr(self.ensure_model, '__name__', None))


class TheDenoiserIsAskedFromTheRouteTest(SimpleTestCase):
    """The converter's audio post-processing loads DeepFilterNet 3. Absent, the ROUTE installs it
    and the task waits (`model_readiness`), as for the transcriber's `denoise` step — the engine
    never fetches it (2026-11-02)."""

    def _apply(self, options, drawn='', designated='auto'):
        """Plays the audio post-processing ; `drawn` is what the common draw answers (`model_for_task`
        — '' : no model of the task installed). Returns what was asked, then what was loaded."""
        import os
        import tempfile as _tempfile
        from types import SimpleNamespace

        from wama.converter.utils import cross_app
        calls = []
        fd, path = _tempfile.mkstemp(suffix='.wav')
        os.close(fd)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        job = SimpleNamespace(media_type='audio', cross_app_options=options, output_format='wav',
                              options={}, audio_enhance_model=designated)
        with mock.patch('wama.common.utils.auto_model.model_for_task',
                        return_value=drawn) as self.draw,                 mock.patch('wama.common.backends.audio_enhancement_base.restore_audio',
                           side_effect=lambda key, *a, **k: calls.append(f'loaded {key}')):
            cross_app.apply_cross_app_options(job, path, lambda *a: None, lambda p: None,
                                              ensure_model=calls.append)
        return calls

    def test_the_denoiser_is_asked_before_it_is_loaded(self):
        from wama.common.backends.audio_enhancer_files import DEEPFILTERNET_KEY
        self.assertEqual([DEEPFILTERNET_KEY, f'loaded {DEEPFILTERNET_KEY}'],
                         self._apply({'audio_enhance': True}))

    def test_the_restorer_the_card_designates_is_asked_then_loaded(self):
        """2026-12-14 (`ROUTE §10.6` 5.5) : the restorer is drawn by its TASK — DeepFilterNet was
        named in the glue. The card's select is what the draw receives ; DeepFilterNet first under
        « auto », the model the post-processing used before the select."""
        other = 'huggingface:inworld/voice-isolator'
        self.assertEqual([other, f'loaded {other}'],
                         self._apply({'audio_enhance': True}, drawn=other, designated=other))
        self.assertEqual(('audio-enhance', other, 'audio_enhance_model', ['deepfilternet']),
                         (self.draw.call_args.args[0], self.draw.call_args.args[1],
                          self.draw.call_args.kwargs['field'],
                          self.draw.call_args.kwargs['priority']))

    def test_the_image_denoiser_receives_the_cards_setting(self):
        from types import SimpleNamespace

        from wama.converter.utils import cross_app
        job = SimpleNamespace(media_type='image', cross_app_options={'denoise': True},
                              output_format='png', options={}, denoise_model='enhancer:chosen')
        with mock.patch('wama.common.backends.ai_upscaler.image_denoiser',
                        return_value='enhancer:chosen') as draw, \
                mock.patch('wama.common.backends.ai_upscaler.upscale_image_file',
                           return_value=(4, 4)), \
                mock.patch.object(cross_app.os, 'replace'):
            cross_app.apply_cross_app_options(job, '/x/out.png', lambda *a: None,
                                              lambda p: None, ensure_model=lambda key: None)
        self.assertEqual(('enhancer:chosen', 'denoise_model'),
                         (draw.call_args.kwargs['requested'], draw.call_args.kwargs['field']))

    def test_the_image_denoiser_drawn_by_its_task_is_asked_then_loaded(self):
        """2026-12-04: the image branch loaded a named denoiser without asking the route."""
        from types import SimpleNamespace

        from wama.converter.utils import cross_app
        for options, loaded in (({'denoise': True}, 'model_name'),
                                ({'denoise': True, 'upscale': 'x2'}, 'denoise')):
            with self.subTest(options=options):
                calls = []
                job = SimpleNamespace(media_type='image', cross_app_options=options,
                                      output_format='png', options={})

                def run(*args, **kwargs):
                    calls.append(kwargs[loaded])
                    return 4, 4

                with mock.patch('wama.common.backends.ai_upscaler.image_denoiser',
                                return_value='enhancer:drawn'), \
                        mock.patch('wama.common.backends.ai_upscaler.upscale_image_file',
                                   side_effect=run), \
                        mock.patch('wama.common.utils.output_formats.upscale_output_image',
                                   side_effect=run), \
                        mock.patch.object(cross_app.os, 'replace'):
                    cross_app.apply_cross_app_options(job, '/x/out.png', lambda *a: None,
                                                      lambda p: None, ensure_model=calls.append)
                self.assertEqual(['enhancer:drawn', 'enhancer:drawn'], calls)

    def test_counter_proof_nothing_is_asked_when_no_post_processing_is(self):
        self.assertEqual([], self._apply({}))


class ViewsTest(_Jobs):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_the_launcher_no_longer_erases_the_output_at_the_click(self):
        job = self._run(self._job(upscale='x2'))
        ConversionJob.objects.filter(pk=job.pk).update(status='SUCCESS')
        with mock.patch('wama.converter.tasks.convert_media_task.delay',
                        return_value=mock.Mock(id='t-1')):
            self.client.post(reverse('converter:start', args=[job.pk]))
        job.refresh_from_db()
        self.assertTrue(job.output_file and job.converted_file)

    def test_the_post_processing_has_its_own_play(self):
        job = self._run(self._job(upscale='x2'))
        ConversionJob.objects.filter(pk=job.pk).update(status='SUCCESS')
        with mock.patch.object(tasks.convert_media_task, 'apply_async',
                               return_value=mock.Mock(id='t-2')) as launch:
            response = self.client.post(reverse('converter:start_process',
                                                args=[job.pk, 'enhance']))
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual({'process': 'enhance'}, launch.call_args.kwargs['kwargs'])


class CutEnginesTest(SimpleTestCase):
    """2026-11-29 (`ROUTE §10.7.14 ⑱`, decision of Fabien : « si on peut faire sans […] pourquoi
    ce fichier intermédiaire ? ») — the engines of the converter receive what the card KEEPS
    (`kept=`) and cut it in their OWN command : one encoding, no intermediate file, their own
    filters after the cut in the same graph, the progress followed on the kept duration. Real
    files, by the ffmpeg WAMA resolves."""

    def setUp(self):
        from wama.common.tests.helpers import video_with_sound
        self.folder = tempfile.mkdtemp()
        self.addCleanup(__import__('shutil').rmtree, self.folder, True)
        self.source = video_with_sound(self.folder, 'clip.mp4', 'aac')
        self.size = Path(self.source).stat().st_size

    def _check(self, out, kinds, duration, seen):
        from wama.common.tests.helpers import media_streams
        _container, streams = media_streams(out)
        self.assertTrue(set(kinds) <= set(streams), streams)
        for kind in kinds:
            self.assertAlmostEqual(duration, float(streams[kind]['duration']), delta=0.3, msg=kind)
        self.assertGreaterEqual(max(seen or [0]), 90, 'the progress is read on the kept duration')
        self.assertEqual(sorted(['clip.mp4', Path(out).name]), sorted(os.listdir(self.folder)),
                         'no intermediate file')
        self.assertEqual(self.size, Path(self.source).stat().st_size, 'the source is never modified')
        return streams

    def test_a_video_keeps_its_ranges_and_its_own_filters_in_one_encoding(self):
        from wama.converter.backends.video_backend import convert_video
        out, seen = str(Path(self.folder) / 'out.mp4'), []
        convert_video(self.source, out, 'mp4', options={'resize_w': 32, 'flip_h': True},
                      progress_callback=seen.append, kept=[[0.0, 1.0], [2.0, 3.0]])
        streams = self._check(out, ('video', 'audio'), 2.0, seen)
        self.assertEqual(32, int(streams['video']['width']), 'the size of the conversion is applied')

    def test_a_sound_keeps_its_ranges_and_its_loudness_in_one_encoding(self):
        from wama.converter.backends.audio_backend import convert_audio
        out, seen = str(Path(self.folder) / 'out.mp3'), []
        convert_audio(self.source, out, 'mp3', options={'normalize': True},
                      progress_callback=seen.append, kept=[[0.5, 2.0]])
        self._check(out, ('audio',), 1.5, seen)

    def test_an_asked_bitrate_is_the_bitrate_of_every_lossy_format(self):
        """2026-12-15 — the bitrate went through the format's own flag, `-q:a` for mp3 and
        vorbis (a VBR scale 0-9) : an MP3 asked at 320 kbps came out at 38 kbps."""
        import numpy as np
        import soundfile as sf
        from wama.converter.backends.audio_backend import convert_audio
        noise = str(Path(self.folder) / 'noise.wav')
        sf.write(noise, np.random.default_rng(0).uniform(-0.5, 0.5, (48000 * 3, 2)), 48000,
                 subtype='PCM_24')
        for fmt in ('mp3', 'ogg', 'm4a'):
            out = str(Path(self.folder) / f'out.{fmt}')
            convert_audio(noise, out, fmt, options={'audio_bitrate': '256k'})
            kbps = Path(out).stat().st_size * 8 / 3 / 1000
            # A floor only : vorbis keeps an AVERAGE loosely (381 kbps measured on this noise).
            self.assertGreater(kbps, 200, f'{fmt} : {kbps:.0f} kbps for 256k asked')
            os.remove(out)
        os.remove(noise)

    def test_the_sound_keeps_what_is_not_asked_and_takes_what_is(self):
        """2026-12-15 — « Inchangée » everywhere : a WAV was always 16-bit (a 24-bit source
        truncated), and the normalisation returned 192 kHz (`loudnorm`)."""
        import numpy as np
        import soundfile as sf
        from wama.common.tests.helpers import media_streams
        from wama.converter.backends.audio_backend import convert_audio
        source = str(Path(self.folder) / 'tone.wav')
        sf.write(source, 0.3 * np.sin(np.linspace(0, 2000, 44100 * 2)), 44100, subtype='PCM_24')

        def audio(fmt, **options):
            out = str(Path(self.folder) / f'out.{fmt}')
            convert_audio(source, out, fmt, options=options)
            stream = media_streams(out)[1]['audio']
            os.remove(out)
            return stream

        kept = audio('wav')
        self.assertEqual(('pcm_s24le', '44100'), (kept['codec_name'], kept['sample_rate']))
        self.assertEqual('24', audio('flac')['bits_per_raw_sample'])
        self.assertEqual('pcm_s16le', audio('wav', bit_depth='16')['codec_name'])
        self.assertEqual('pcm_f32le', audio('wav', bit_depth='32f')['codec_name'])
        self.assertEqual('44100', audio('wav', normalize=True)['sample_rate'],
                         'the normalisation returns to the source rate')
        self.assertEqual('96000', audio('flac', sample_rate='96000')['sample_rate'])
        with self.assertRaisesMessage(ValueError, '96000 Hz'):
            audio('mp3', sample_rate='96000')
        with self.assertRaisesMessage(ValueError, 'FLAC'):
            audio('flac', bit_depth='32f')

    def test_the_video_takes_its_codec_rates_and_depth_and_keeps_its_sound(self):
        """2026-12-15 — the codec was imposed by the container, only a constant quality could be
        set, the sound was re-encoded at every conversion, and an MP3 extracted at `-q:a 2`
        whatever bitrate was asked."""
        from wama.common.tests.helpers import media_streams
        from wama.converter.backends.video_backend import convert_video

        def video(fmt, **options):
            out = str(Path(self.folder) / f'out.{fmt}')
            convert_video(self.source, out, fmt, options=options)
            streams = media_streams(out)[1]
            size = Path(out).stat().st_size
            os.remove(out)
            return streams, size

        from wama.converter.backends import video_backend
        commands = []
        run = video_backend._run_ffmpeg
        with mock.patch.object(video_backend, '_run_ffmpeg',
                               side_effect=lambda cmd, *a, **k: (commands.append(cmd),
                                                                 run(cmd, *a, **k))):
            video('mkv')
            video('mp4', normalize=True)
        self.assertIn('copy', commands[0], 'nothing asked : the sound is copied')
        self.assertNotIn('copy', commands[1], 'a sound setting : the sound is encoded')
        self.assertEqual('48000', video('mp4', sample_rate='48000')[0]['audio']['sample_rate'])
        streams = video('mp4', video_codec='h265', video_bit_depth='10')[0]
        self.assertEqual(('hevc', 'yuv420p10le'),
                         (streams['video']['codec_name'], streams['video']['pix_fmt']))
        # SVT-AV1 demands 64 px of height at least : the 64×48 pattern is enlarged.
        self.assertEqual('av1', video('webm', video_codec='av1',
                                      resize_w=128)[0]['video']['codec_name'])
        with self.assertRaisesMessage(ValueError, 'VP9'):
            video('mp4', video_codec='vp9')
        # The target bitrate decides the weight — on a NOISY pattern : the 64×48 one is too plain
        # for x264 to spend even 1 Mb/s on it.
        from wama.common.utils.ffmpeg_utils import test_pattern_video
        noisy = test_pattern_video(str(Path(self.folder) / 'noisy.mp4'), size='320x240',
                                   video_filter='noise=alls=80:allf=t+u')
        for rate, mbps in (('1M', 1.0), ('4M', 4.0)):
            out = str(Path(self.folder) / 'rate.mp4')
            convert_video(noisy, out, 'mp4', options={'video_bitrate': rate})
            measured = Path(out).stat().st_size * 8 / 3 / 1e6
            self.assertAlmostEqual(mbps, measured, delta=mbps * 0.35, msg=f'{rate} : {measured:.2f}')
            os.remove(out)
        os.remove(noisy)
        low = video('mp3', audio_bitrate='128k')[1]
        high = video('mp3', audio_bitrate='320k')[1]
        self.assertGreater(high, 2 * low, 'the extraction takes the asked bitrate')

    def test_the_image_keeps_its_colour_profile_and_metadata_unless_removed(self):
        """2026-12-15 — the colour profile was lost at every conversion, and the metadata
        always removed (decision of Fabien : kept)."""
        from PIL import Image, ImageCms
        source = str(Path(self.folder) / 'photo.jpg')
        exif = Image.Exif()
        exif[0x010F] = 'WAMA test camera'          # Make
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
        Image.new('RGB', (64, 48), (200, 30, 60)).save(source, 'JPEG', exif=exif, icc_profile=icc,
                                                       subsampling=0)
        from wama.converter.backends.image_backend import convert_image

        def image(fmt, **options):
            out = str(Path(self.folder) / f'out.{fmt}')
            convert_image(source, out, fmt, options=options)
            with Image.open(out) as img:
                img.load()
                found = (img.info.get('icc_profile'), img.getexif().get(0x010F), img)
            os.remove(out)
            return found

        for fmt in ('jpg', 'png', 'webp', 'tiff'):
            profile, make, _img = image(fmt, resize_w=32)
            self.assertEqual(icc, profile, fmt)
            self.assertEqual('WAMA test camera', make, fmt)
        profile, make, _img = image('jpg', strip_metadata=True)
        self.assertEqual((icc, None), (profile, make), 'the profile stays, the metadata goes')
        from PIL.JpegImagePlugin import get_sampling
        self.assertEqual(0, get_sampling(image('jpg', resize_w=32)[2]),
                         'Auto : the 4:4:4 of the source JPEG')
        self.assertEqual(2, get_sampling(image('jpg', subsampling='420')[2]))

    def test_an_animated_gif_keeps_its_ranges_in_both_passes(self):
        from wama.converter.backends.video_backend import convert_video
        out, seen = str(Path(self.folder) / 'out.gif'), []
        convert_video(self.source, out, 'gif', options={'gif_fps': 10, 'gif_width': 32},
                      progress_callback=seen.append, kept=[[0.0, 1.0], [2.0, 3.0]])
        # Deux plages : la palette est la TROISIÈME entrée (`[2:v]`) — une plage seule ne distingue
        # pas l'indice lu de `len(kept)` d'un `1` écrit en dur (revérification du 2026-12-14).
        self._check(out, ('video',), 2.0, seen)
