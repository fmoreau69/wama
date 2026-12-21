"""COPIE DE LECTURE — une vidéo que le navigateur ne lit pas en reçoit une dès son import, servie
par l'aperçu seulement (2026-10-06, décision de Fabien ; `common/utils/video_compat.py`).

Held here, and above all what no error would reveal :
  * the ORIGINAL is never rewritten, moved or removed — imported or POINTED, its bytes stay ;
  * the copy lands in the user's HIDDEN folder (`users/<id>/.preview/…`), never next to the
    original, never in a connected folder ;
  * the verdict reads the container, the H.264 profile and the pixels — not the codec name alone
    (`SEQ08-01.mp4` : an AVI under a `.mp4` name, H.264 High 4:4:4, judged playable before) ;
  * the preview serves the copy only while it is up to date ; orphans are swept ;
  * an AUDIO the browser does not POSITION right (an MP3 : up to 771 ms off, 2026-11-18) gets an
    M4A copy by the same road — the formats declared once (`SEEK_INEXACT_AUDIO`), the declaration
    held against a measure in Chromium (`common.audio_seek`, whose readings are held here).
"""
import os
import shutil
import subprocess
import tempfile
from unittest import mock

import cv2
import numpy as np
from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from wama.common.utils import video_compat as vc

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                      'LOCATION': 'playback-copy-tests'}}


def _write_avi(path, frames=10):
    """A short MJPG video in an AVI container — what a browser cannot read."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'MJPG'), 10, (64, 48))
    for i in range(frames):
        image = np.zeros((48, 64, 3), dtype=np.uint8)
        image[:, i * 4:(i + 1) * 4] = 255
        writer.write(image)
    writer.release()


class PlayabilityVerdictTest(SimpleTestCase):

    def test_the_seq08_case_is_not_playable_for_its_container_then_its_profile(self):
        seq08 = {'container': 'avi', 'codec': 'h264', 'profile': 'high 4:4:4 predictive',
                 'pix_fmt': 'yuv420p'}
        self.assertEqual((False, 'conteneur avi'), vc.playability(seq08))
        same_in_mp4 = dict(seq08, container='mov,mp4,m4a,3gp,3g2,mj2')
        self.assertEqual((False, 'profil H.264 high 4:4:4 predictive'), vc.playability(same_in_mp4))

    def test_what_browsers_read_is_playable_and_hevc_is_not_counted_on(self):
        mp4 = 'mov,mp4,m4a,3gp,3g2,mj2'
        self.assertEqual((True, ''), vc.playability(
            {'container': mp4, 'codec': 'h264', 'profile': 'high', 'pix_fmt': 'yuv420p'}))
        self.assertEqual((True, ''), vc.playability(
            {'container': 'matroska,webm', 'codec': 'vp9', 'profile': '', 'pix_fmt': 'yuv420p'}))
        self.assertFalse(vc.playability(
            {'container': mp4, 'codec': 'hevc', 'profile': 'main', 'pix_fmt': 'yuv420p'})[0])
        self.assertFalse(vc.playability(
            {'container': mp4, 'codec': 'h264', 'profile': 'high', 'pix_fmt': 'yuv444p'})[0])
        self.assertFalse(vc.playability(None)[0])

    def test_the_copy_lives_in_the_hidden_folder_and_maps_back_to_its_original(self):
        for original, copy in (
                ('users/7/anonymizer/input/SEQ08-01.mp4', 'users/7/.preview/anonymizer/input/SEQ08-01.mp4.mp4'),
                ('users/7/temp/rushes/a.avi', 'users/7/.preview/temp/rushes/a.avi.mp4'),
                ('system_assets/clip.avi', '.preview/system_assets/clip.avi.mp4')):
            self.assertEqual(copy, vc.playback_copy_rel(original))
            self.assertEqual(original, vc.original_of_copy(copy))


@override_settings(CACHES=LOCMEM)
class PlaybackCopyOnDiskTest(SimpleTestCase):

    def setUp(self):
        if not shutil.which('ffmpeg'):
            self.skipTest('ffmpeg absent')
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        self.rel = 'users/7/temp/rushes/clip.mp4'         # an AVI under a .mp4 name, like SEQ08
        _write_avi(os.path.join(self.root, self.rel))

    def _bytes(self, rel):
        with open(os.path.join(self.root, rel), 'rb') as fh:
            return fh.read()

    def test_a_copy_is_made_aside_playable_and_the_original_is_untouched(self):
        before = self._bytes(self.rel)
        copy = vc.make_playback_copy(self.rel)
        self.assertEqual('users/7/.preview/temp/rushes/clip.mp4.mp4', copy)
        from wama.common.utils.media_probe import probe_video_format
        self.assertFalse(vc.playability(probe_video_format(os.path.join(self.root, self.rel)))[0])
        self.assertTrue(vc.playability(probe_video_format(os.path.join(self.root, copy)))[0])
        self.assertEqual(before, self._bytes(self.rel), 'the original keeps its bytes')
        self.assertEqual(['clip.mp4'], os.listdir(os.path.join(self.root, 'users/7/temp/rushes')),
                         'nothing written next to the original')
        stamp = os.path.getmtime(os.path.join(self.root, copy))
        self.assertEqual(copy, vc.make_playback_copy(self.rel), 'idempotent')
        self.assertEqual(stamp, os.path.getmtime(os.path.join(self.root, copy)))

    def test_a_page_is_told_the_copy_is_being_prepared_and_requeues_it_once(self):
        """2026-11-16 (Fabien : « on informe l'utilisateur, et on le prévient que la copie de lecture
        se génère ») : an unplayable video without its copy says so, with its reason, and the copy is
        queued again — once per window, the import queueing being kept for thirty days ; nothing is
        said of a video with its copy up to date, a playable one, or another medium."""
        with mock.patch('wama.common.tasks.make_playback_copy_task.delay') as delay:
            said = vc.playback_state(self.rel)
            again = vc.playback_state(self.rel)
        from wama.common.utils.media_probe import probe_video_format
        reason = vc.playability(probe_video_format(os.path.join(self.root, self.rel)))[1]
        self.assertEqual({'playback': 'preparing', 'reason': reason}, said)
        self.assertTrue(reason, 'the reason the browser cannot read it is said')
        self.assertEqual(said, again)
        delay.assert_called_once_with(self.rel)
        vc.make_playback_copy(self.rel)
        self.assertIsNone(vc.playback_state(self.rel), 'its copy is up to date')
        self.assertIsNone(vc.playback_state('users/7/temp/photo.png'))
        self.assertIsNone(vc.playback_state(''))

    def test_a_playable_video_gets_no_copy(self):
        good = 'users/7/temp/good.mp4'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', os.path.join(self.root, self.rel),
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(self.root, good)],
                       check=True)
        self.assertEqual('', vc.make_playback_copy(good))
        self.assertFalse(os.path.exists(os.path.join(self.root, 'users/7/.preview/temp/good.mp4.mp4')))

    def test_ensure_h264_still_reencodes_in_place_through_the_shared_writer(self):
        """`ensure_h264` (cam_analyzer) and the copy share ONE writer since 2026-10-06 : the
        in-place re-encode keeps its contract — an AVI is promoted to `.mp4`, the AVI removed."""
        avi = os.path.join(self.root, 'users/7/cam/cam.avi')
        _write_avi(avi)
        promoted = vc.ensure_h264(avi)
        self.assertEqual(os.path.join(self.root, 'users/7/cam/cam.mp4'), promoted)
        self.assertFalse(os.path.exists(avi))
        self.assertEqual(['cam.mp4'], sorted(os.listdir(os.path.dirname(avi))), 'no temporary left')

    def test_a_failed_encode_leaves_neither_half_file_nor_harm(self):
        target = os.path.join(self.root, 'users/7/out/out.mp4')
        os.makedirs(os.path.dirname(target))
        with open(target, 'wb') as fh:
            fh.write(b'previous')
        self.assertFalse(vc._transcode(os.path.join(self.root, self.rel), target,
                                       ['-c:v', 'no-such-encoder'], timeout=60))

        def half_written(command, **_kwargs):            # ffmpeg dies mid-file
            with open(command[-1], 'wb') as fh:
                fh.write(b'half')
            return mock.Mock(returncode=1, stderr='killed')
        with mock.patch.object(vc.subprocess, 'run', side_effect=half_written):
            self.assertFalse(vc._transcode(os.path.join(self.root, self.rel), target, [], timeout=60))
        with open(target, 'rb') as fh:
            self.assertEqual(b'previous', fh.read(), 'the target is not touched')
        self.assertEqual(['out.mp4'], os.listdir(os.path.dirname(target)))

    def test_the_daily_purge_sweeps_the_orphan_copies(self):
        """The daily purge (beat) is what gives the place back — the retention parts it also
        runs are not under test here (dry run, their bricks stubbed)."""
        copy = vc.make_playback_copy(self.rel)
        os.remove(os.path.join(self.root, self.rel))
        from wama.common import tasks
        with mock.patch('wama.common.services.retention.purge_expired_media', return_value={}), \
                mock.patch('wama.common.services.retention.purge_expired_temp', return_value={}):
            result = tasks.purge_expired_media_task(dry_run=True)
        self.assertEqual({'seen': 1, 'removed': 1}, result['playback_copies'])
        self.assertTrue(os.path.exists(os.path.join(self.root, copy)), 'a dry run removes nothing')

    def test_a_stale_copy_is_not_served_and_an_orphan_is_swept(self):
        copy = vc.make_playback_copy(self.rel)
        self.assertEqual(copy, vc.playback_copy_for(self.rel))
        later = os.path.getmtime(os.path.join(self.root, copy)) + 10
        os.utime(os.path.join(self.root, self.rel), (later, later))   # the original is replaced
        self.assertEqual('', vc.playback_copy_for(self.rel), 'older than its original : not served')
        os.remove(os.path.join(self.root, self.rel))
        self.assertEqual({'seen': 1, 'removed': 1}, vc.sweep_orphan_playback_copies())
        self.assertFalse(os.path.exists(os.path.join(self.root, copy)))

    def test_the_preview_swaps_a_video_url_for_its_fresh_copy_only(self):
        from wama.common.utils.preview_utils import with_playback_copy
        request = RequestFactory().get('/')
        url = 'http://testserver/media/' + self.rel
        untouched = with_playback_copy({'url': url, 'mime_type': 'video/mp4'}, request)
        self.assertEqual(url, untouched['url'], 'no copy yet : the original, as before')
        copy = vc.make_playback_copy(self.rel)
        served = with_playback_copy({'url': url + '?v=3', 'mime_type': 'video/mp4'}, request)
        stamp = int(os.path.getmtime(os.path.join(self.root, copy)))
        self.assertEqual(f'http://testserver/media/{copy}?v={stamp}', served['url'],
                         'dated like any media URL of the preview : a REMADE copy keeps its name')
        self.assertTrue(served['playback_copy'])
        image = {'url': 'http://testserver/media/users/7/temp/a.png', 'mime_type': 'image/png'}
        self.assertEqual(image['url'], with_playback_copy(dict(image), request)['url'])


@override_settings(CACHES=LOCMEM)
class CreatedAtImportTest(TestCase):
    """The receiver : any card that CARRIES a video queues its copy once — whatever the import
    road ; a save that does not touch the file field (progress, status) queues nothing."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        self.user = get_user_model().objects.create_user('playback_copy_owner', password='x')
        # POINTED : the card designates a file of the user's temp, where it already lives.
        self.rel = f'users/{self.user.id}/temp/rushes/SEQ.mp4'
        _write_avi(os.path.join(self.root, self.rel))

    def _create(self):
        from wama.anonymizer.models import Media
        with mock.patch('wama.common.tasks.make_playback_copy_task.delay') as delay, \
                self.captureOnCommitCallbacks(execute=True):
            media = Media.objects.create(user=self.user, file=self.rel, file_ext='.mp4',
                                         media_type='video', status='PENDING')
        return media, delay

    def test_a_card_carrying_a_video_queues_its_copy_once(self):
        media, delay = self._create()
        delay.assert_called_once_with(self.rel)
        with mock.patch('wama.common.tasks.make_playback_copy_task.delay') as again, \
                self.captureOnCommitCallbacks(execute=True):
            media.save()                                  # same file version : not twice
        again.assert_not_called()

    def test_a_save_that_does_not_touch_the_file_is_not_even_looked_at(self):
        """Progress and status saves come every second : they must not stat the file."""
        media, _delay = self._create()
        with mock.patch.object(vc, 'schedule_playback_copy') as schedule:
            media.status = 'RUNNING'
            media.save(update_fields=['status'])
            schedule.assert_not_called()
            media.save(update_fields=['file'])
            schedule.assert_called_once_with(self.rel)

    def test_the_copy_of_a_pointed_file_never_lands_next_to_it(self):
        self._create()
        copy = vc.make_playback_copy(self.rel) if shutil.which('ffmpeg') else ''
        if copy:
            self.assertTrue(copy.startswith(f'users/{self.user.id}/.preview/temp/rushes/'))
        self.assertEqual(['SEQ.mp4'], os.listdir(os.path.join(
            self.root, f'users/{self.user.id}/temp/rushes')))

    def test_a_connected_folder_path_is_never_written(self):
        """A card never designates `mounts/…` (a connected folder is COPIED at import) ; even
        handed one, nothing is queued : the path does not exist under MEDIA_ROOT."""
        self.assertFalse(vc.schedule_playback_copy('mounts/3/rushes/SEQ.mp4'))


class TheTreeWalkersLeaveTheCopiesAloneTest(SimpleTestCase):
    """Walkers of the media tree must not take a copy for what it is not : an ORPHAN or a STRAY
    file (integrity — whose nightly budget of strays is 2), a DOUBLE to merge, or a file to back
    up (it derives from an original that is backed up)."""

    def test_integrity_counts_no_copy_as_orphan_or_stray(self):
        from wama.common.management.commands import check_media_integrity as integrity
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        for rel in ('users/7/.preview/anonymizer/input/a.avi.mp4', '.preview/media_library/system/b.avi.mp4'):
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            open(os.path.join(root, rel), 'wb').close()
        from pathlib import Path
        # The base is not read here: neither the references nor the inputs kept in a connected folder
        # (`light_inputs.lightened_paths`, read by `measure` since 2026-12-04 — red until 2026-12-21).
        with mock.patch.object(integrity, '_references_vives', return_value={}), \
                mock.patch('wama.common.services.light_inputs.lightened_paths', return_value=set()):
            measured = integrity.measure(Path(root))
        self.assertEqual(([], []), (measured['orphans'], measured['stray']))

    def test_dedupe_and_backup_skip_the_hidden_folder(self):
        from wama.common.management.commands import dedupe_user_media
        self.assertIn(vc.PLAYBACK_DIR, dedupe_user_media.EXCLUS)
        from wama.common.services import media_backup
        with mock.patch.object(media_backup, 'mirror_tree') as mirror, \
                mock.patch.object(media_backup, 'media_root', return_value=mock.Mock(is_dir=lambda: True)), \
                mock.patch.object(media_backup, 'remote_media_path', return_value='/nas'):
            media_backup.backup_all_media()
        self.assertEqual((vc.PLAYBACK_DIR,), mirror.call_args.kwargs['exclude'])


class DeletionDropsTheCopyTest(TestCase):

    def test_safe_delete_file_takes_the_playback_copy_with_the_original(self):
        from wama.common.utils import queue_duplication
        instance = mock.Mock()
        instance.clip = mock.Mock()
        instance.clip.name = 'users/7/anonymizer/output/x.avi'
        with mock.patch.object(queue_duplication, 'owns_file', return_value=True), \
                mock.patch.object(queue_duplication, 'is_shared_elsewhere', return_value=False), \
                mock.patch('wama.common.utils.video_compat.drop_playback_copy') as drop:
            self.assertTrue(queue_duplication.safe_delete_file(instance, 'clip'))
        drop.assert_called_once_with('users/7/anonymizer/output/x.avi')

    def test_delete_file_unless_shared_takes_it_too_and_a_shared_file_keeps_it(self):
        """The twin road : a file deleted because no other card shares it — and the counter-proof,
        a shared file stays, its copy with it."""
        from wama.common.utils import queue_duplication
        instance = mock.Mock()
        instance.clip = mock.Mock()
        instance.clip.name = 'users/7/anonymizer/input/y.avi'
        for shared, expected in ((False, 1), (True, 0)):
            with mock.patch.object(queue_duplication, 'is_shared_elsewhere', return_value=shared), \
                    mock.patch('wama.common.utils.video_compat.drop_playback_copy') as drop:
                queue_duplication.delete_file_unless_shared(instance, 'clip')
            self.assertEqual(expected, drop.call_count, f'shared={shared}')


def _write_audio(root, rel, args, seconds=3):
    """A short noise encoded by WAMA's ffmpeg (`args` : the codec)."""
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                    f'anoisesrc=d={seconds}:c=pink:r=44100:seed=7', *args, path], check=True)
    return path


class AudioSeekabilityTest(SimpleTestCase):

    def test_only_the_formats_measured_unseekable_get_a_copy(self):
        for info, seekable in (({'container': 'mp3', 'codec': 'mp3'}, False),
                               ({'container': 'aac', 'codec': 'aac'}, False),
                               ({'container': 'ogg', 'codec': 'vorbis'}, False),
                               ({'container': 'ogg', 'codec': 'opus'}, True),
                               ({'container': 'mov,mp4,m4a,3gp,3g2,mj2', 'codec': 'aac'}, True),
                               ({'container': 'mov,mp4,m4a,3gp,3g2,mj2', 'codec': 'mp3'}, True),
                               ({'container': 'flac', 'codec': 'flac'}, True),
                               ({'container': 'wav', 'codec': 'pcm_s16le'}, True),
                               ({}, True), (None, True)):
            self.assertEqual(seekable, vc.seekability(info)[0], info)
        self.assertIn('positionnement inexact', vc.seekability({'container': 'mp3', 'codec': 'mp3'})[1])

    def test_an_audio_copy_is_an_m4a_in_the_hidden_folder_and_maps_back(self):
        self.assertIn('.m4a', vc.DERIVED_SUFFIXES)
        for original, copy in (
                ('users/1/composer/input/Plus_D_eau.mp3', 'users/1/.preview/composer/input/Plus_D_eau.mp3.m4a'),
                ('users/1/temp/a b.ogg', 'users/1/.preview/temp/a b.ogg.m4a'),
                ('users/1/temp/clip.avi', 'users/1/.preview/temp/clip.avi.mp4')):
            self.assertEqual(copy, vc.playback_copy_rel(original))
            self.assertEqual(original, vc.original_of_copy(copy))

    def test_the_recipe_rewraps_a_raw_aac_and_encodes_the_others(self):
        self.assertIn('copy', vc.audio_copy_args('aac'))
        args = vc.audio_copy_args('mp3')
        start = args.index('-c:a')
        self.assertEqual(['-c:a', 'aac', '-b:a', '160k'], args[start:start + 4])
        self.assertIn('+faststart', args)


@override_settings(CACHES=LOCMEM)
class AudioPlaybackCopyOnDiskTest(SimpleTestCase):

    def setUp(self):
        if not shutil.which('ffmpeg'):
            self.skipTest('ffmpeg absent')
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)

    def test_an_mp3_gets_a_seekable_m4a_aside_and_keeps_its_bytes(self):
        from wama.common.utils.media_probe import probe_audio_format
        rel = 'users/7/composer/input/song.mp3'
        path = _write_audio(self.root, rel, ['-c:a', 'libmp3lame', '-q:a', '4'])
        with open(path, 'rb') as fh:
            before = fh.read()
        copy = vc.make_playback_copy(rel)
        self.assertEqual('users/7/.preview/composer/input/song.mp3.m4a', copy)
        info = probe_audio_format(os.path.join(self.root, copy))
        self.assertEqual('aac', info['codec'])
        self.assertTrue(vc.seekability(info)[0], 'the copy is a seekable format')
        with open(path, 'rb') as fh:
            self.assertEqual(before, fh.read(), 'the original keeps its bytes')
        self.assertEqual(['song.mp3'], os.listdir(os.path.dirname(path)), 'nothing written next to it')
        self.assertEqual(copy, vc.make_playback_copy(rel), 'idempotent')

    def test_a_seekable_audio_gets_no_copy_and_a_raw_aac_is_only_rewrapped(self):
        from wama.common.utils.media_probe import probe_audio_format
        wav = 'users/7/temp/take.wav'
        _write_audio(self.root, wav, ['-c:a', 'pcm_s16le'])
        self.assertEqual('', vc.make_playback_copy(wav))
        self.assertFalse(os.path.exists(os.path.join(self.root, 'users/7/.preview')))
        adts = 'users/7/temp/take.aac'
        _write_audio(self.root, adts, ['-c:a', 'aac', '-b:a', '96k'])
        copy = vc.make_playback_copy(adts)
        self.assertTrue(copy.endswith('take.aac.m4a'), copy)
        info = probe_audio_format(os.path.join(self.root, copy))
        self.assertEqual(('aac', 'mov,mp4,m4a,3gp,3g2,mj2'), (info['codec'], info['container']))

    def test_a_page_requeues_a_missing_audio_copy_like_a_video_one(self):
        """Same lifecycle as the videos (Fabien, 2026-11-18) : an unseekable audio whose copy is
        missing — failed, or queued to a worker that did not know audios — is queued again when a
        page opens it, once per window ; a seekable one is left alone."""
        rel = 'users/7/temp/voice.mp3'
        _write_audio(self.root, rel, ['-c:a', 'libmp3lame', '-b:a', '128k'])
        wav = 'users/7/temp/take.wav'
        _write_audio(self.root, wav, ['-c:a', 'pcm_s16le'])
        with mock.patch('wama.common.tasks.make_playback_copy_task.delay') as delay:
            said = vc.playback_state(rel)
            again = vc.playback_state(rel)
            self.assertIsNone(vc.playback_state(wav))
        self.assertEqual({'playback': 'preparing', 'reason': 'MP3 : positionnement inexact'}, said)
        self.assertEqual(said, again)
        delay.assert_called_once_with(rel)
        vc.make_playback_copy(rel)
        self.assertIsNone(vc.playback_state(rel), 'its copy is up to date')

    def test_the_preview_and_the_pages_play_the_audio_copy(self):
        from wama.common.surface_views import _media_url
        from wama.common.utils.preview_utils import with_playback_copy
        rel = 'users/7/temp/voice.mp3'
        _write_audio(self.root, rel, ['-c:a', 'libmp3lame', '-b:a', '128k'])
        request = RequestFactory().get('/')
        url = 'http://testserver/media/' + rel
        self.assertEqual(url, with_playback_copy({'url': url, 'mime_type': 'audio/mpeg'}, request)['url'],
                         'no copy yet : the original, as before')
        self.assertTrue(vc.playback_url(rel).endswith(rel))
        copy = vc.make_playback_copy(rel)
        served = with_playback_copy({'url': url, 'mime_type': 'audio/mpeg'}, request)
        self.assertEqual(('audio/mp4', True), (served['mime_type'], served['playback_copy']))
        self.assertIn(copy, served['url'])
        self.assertTrue(vc.playback_url(rel).endswith(copy), 'the pages read the same copy')
        self.assertEqual(vc.playback_url(rel), _media_url(rel))


@override_settings(CACHES=LOCMEM)
class AudioBackfillTest(TestCase):

    def test_a_dry_run_counts_the_audios_to_copy_and_writes_nothing(self):
        if not shutil.which('ffmpeg'):
            self.skipTest('ffmpeg absent')
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        media = override_settings(MEDIA_ROOT=root)
        media.enable()
        self.addCleanup(media.disable)
        user = get_user_model().objects.create_user('audio_copy_owner', password='x')
        mp3 = f'users/{user.id}/temp/a.mp3'
        wav = f'users/{user.id}/temp/b.wav'
        _write_audio(root, mp3, ['-c:a', 'libmp3lame', '-q:a', '4'])
        _write_audio(root, wav, ['-c:a', 'pcm_s16le'])
        from wama.anonymizer.models import Media
        with mock.patch('wama.common.tasks.make_playback_copy_task.delay') as delay:
            for rel in (mp3, wav):
                Media.objects.create(user=user, file=rel, file_ext=os.path.splitext(rel)[1],
                                     media_type='audio', status='PENDING')
            delay.reset_mock()
            counted = vc.backfill_playback_copies(dry_run=True, audio_only=True)
            delay.assert_not_called()
        self.assertEqual({'videos': 0, 'audios': 2, 'audio_on_disk': 2, 'audio_to_copy': 1,
                          'audio_copied': 0, 'queued': 0}, counted)
        self.assertFalse(os.path.exists(os.path.join(root, f'users/{user.id}/.preview')))


class AudioSeekBenchTest(SimpleTestCase):
    """The readings of `common.audio_seek` (the seeking of each audio format, measured in Chromium
    on a witness — 2026-11-18) : pure, held here on hand-made signals."""

    def test_the_heard_offset_is_found_in_the_witness(self):
        from wama.common.services.ui_smoke_audio_seek import heard_offset_ms
        sr = 8000
        reference = np.random.default_rng(3).standard_normal(sr * 10)
        at = 4.0
        late = int(0.25 * sr)                      # heard 250 ms BEFORE what currentTime says
        recorded = reference[int(at * sr) - late:int(at * sr) - late + 2 * sr]
        offset, ncc = heard_offset_ms(recorded, reference, at, sr=sr, window_s=1.0)
        self.assertEqual(-250.0, offset)
        self.assertGreater(ncc, 0.99)
        self.assertEqual((None, 0.0), heard_offset_ms(np.zeros(2 * sr), reference, at, sr=sr))

    def test_a_format_is_judged_on_all_its_instants_and_disagreements_are_named(self):
        from wama.common.services.ui_smoke_audio_seek import disagreements, measured_seekable
        self.assertTrue(measured_seekable([-1.8, 2.5, 0.0]))
        self.assertFalse(measured_seekable([-1.8, -230.0, 0.0]))
        self.assertIsNone(measured_seekable([-1.8, None, 0.0]), 'a missing measure does not make it right')
        self.assertFalse(measured_seekable([-22.6, -23.2, None]), 'one proven offset is enough')
        self.assertIsNone(measured_seekable([]))
        rows = [{'name': 'mp3_vbr', 'declared': False, 'measured': False},
                {'name': 'flac', 'declared': True, 'measured': True},
                {'name': 'ogg_vorbis', 'declared': False, 'measured': True},
                {'name': 'webm_opus', 'declared': True, 'measured': None}]
        self.assertEqual(['ogg_vorbis', 'webm_opus'], disagreements(rows))

    def test_the_bench_covers_the_decision_and_is_registered_without_gpu(self):
        from wama.common.services import ui_smoke_audio_seek as bench
        from wama.common.services.nightly_tests import REGISTRY
        self.assertIn('mp3_vbr', [name for name, _ext, _args in bench.FORMATS])
        self.assertEqual('mp3_vbr', bench.COPIED, 'the copy measured is the one of the decision')
        bench.register_audio_seek_scenarios()
        (scenario,) = [s for s in list.__iter__(REGISTRY) if s.id == 'common.audio_seek']
        self.assertEqual(('ui', 0.0), (scenario.stage, scenario.vram_gb))
