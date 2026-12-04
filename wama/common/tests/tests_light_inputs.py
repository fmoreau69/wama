"""The input of a card whose results were left beside its source is no longer kept twice (2026-12-04,
decision of Fabien — `services/light_inputs.py`). What is guarded: the user's file is never written nor
removed, WAMA's copy goes only when the source proves identical and nothing else holds it, every common
reader still finds the input, and a launch brings it back — in every app of the skeleton."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings

from wama.common.services import light_inputs

User = get_user_model()
BACKEND = 'django.contrib.auth.backends.ModelBackend'


class LightInputCase(TestCase):
    """A composer card born from `album/song.wav` of a connected folder, its result ready to be placed."""

    SOUND = b'RIFF the song of the user'

    def setUp(self):
        from wama.composer.models import ComposerGeneration
        from wama.filemanager.models import MountedFolder
        self.media, self.home = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        for folder in (self.media, self.home):
            self.addCleanup(shutil.rmtree, folder, True)
        override = override_settings(MEDIA_ROOT=str(self.media))
        override.enable()
        self.addCleanup(override.disable)
        self.user = User.objects.create_user('light_owner', password='x')
        self.mount = MountedFolder.objects.create(user=self.user, name='Mes sons', place_outputs=True,
                                                  local_path=str(self.home))
        self.source = self.home / 'album' / 'song.wav'
        self.source.parent.mkdir()
        self.source.write_bytes(self.SOUND)
        self.ref = f'mounts/{self.mount.pk}/album/song.wav'
        self.model = ComposerGeneration
        self.card = self._card()
        self.rel = self.card.melody_reference.name
        self.local = self.media / self.rel

    def _card(self, **values):
        from wama.common.utils.media_paths import copy_into_app_input
        (self.media / 'song_audio.wav').write_bytes(b'result')
        card = self.model.objects.create(user=self.user, prompt='p', status='SUCCESS',
                                         audio_output='song_audio.wav', **values)
        _path, rel = copy_into_app_input(self.source, 'composer', self.user.pk, for_instance=card,
                                         field='melody_reference', provenance_kind='mount',
                                         provenance_ref=self.ref)
        self.model.objects.filter(pk=card.pk).update(melody_reference=rel)
        card.refresh_from_db()
        return card

    def _place(self, card=None):
        from wama.common.services.output_placement import place
        done = place(card or self.card)
        self.assertEqual('', done['error'])
        self.assertEqual(self.SOUND, self.source.read_bytes(), 'the file of the user never changes')
        return done


class TheCopyGoesOnlyWhenTheSourceStandsTest(LightInputCase):

    def test_the_copy_goes_and_the_card_still_names_it(self):
        from wama.common.services.output_placement import placed_by
        self.assertTrue(self.local.is_file())
        self._place()
        self.assertFalse(self.local.exists())
        self.card.refresh_from_db()
        self.assertEqual(self.rel, self.card.melody_reference.name)
        self.assertTrue(placed_by(self.card)['input_only_in_folder'])
        self.assertEqual({self.rel}, light_inputs.lightened_paths())
        self.assertTrue((self.media / 'song_audio.wav').is_file(), 'the result stays in WAMA')

    def test_the_copy_stays_when_anything_is_in_doubt(self):
        from wama.common.utils.queue_duplication import duplicate_instance

        def other_bytes():                      # same size, same date: only the content tells
            stat = self.source.stat()
            self.local.write_bytes(self.SOUND[::-1])
            os.utime(self.local, (stat.st_atime, stat.st_mtime))

        def running():
            self.model.objects.filter(pk=self.card.pk).update(status='RUNNING')

        def derived_running():
            self.model.objects.create(user=self.user, prompt='p', status='RUNNING', derived_from=self.card)

        def pointed():
            target = self.media / 'users' / str(self.user.pk) / 'temp' / 'song.wav'
            target.parent.mkdir(parents=True)
            shutil.move(self.local, target)
            self.local = target
            self.model.objects.filter(pk=self.card.pk).update(
                melody_reference=target.relative_to(self.media).as_posix())

        def linked():
            self.local.unlink()
            self.local.symlink_to(self.source)
        for doubt in (other_bytes, running, derived_running, pointed, linked,
                      lambda: duplicate_instance(self.card)):
            with self.subTest(doubt=getattr(doubt, '__name__', 'shared')):
                self.card = self._card()
                self.rel, self.local = self.card.melody_reference.name, self.media / self.card.melody_reference.name
                doubt()
                self.card.refresh_from_db()
                self._place()
                self.assertTrue(self.local.exists())
                self.assertFalse(light_inputs.name_taken(self.rel), 'nothing must say it went')

    def test_a_folder_that_is_inside_the_medias_of_wama_loses_nothing(self):
        """« Connected » may name a folder of WAMA itself: the copy beside the source is then the user's."""
        from wama.filemanager.models import MountedFolder
        inside = self.media / 'users' / str(self.user.pk) / 'temp'
        inside.mkdir(parents=True)
        shutil.copy2(self.source, inside / 'song.wav')
        MountedFolder.objects.filter(pk=self.mount.pk).update(local_path=str(inside))
        from wama.common.models import InputProvenance
        InputProvenance.objects.filter(object_id=self.card.pk).update(ref=f'mounts/{self.mount.pk}/song.wav')
        self._place()
        self.assertTrue(self.local.exists())
        self.assertTrue((inside / 'song.wav').exists())

    def test_a_placement_that_failed_keeps_the_copy(self):
        from wama.common.services import output_placement
        with mock.patch.object(output_placement.os, 'replace', side_effect=OSError(28, 'No space left')):
            self.assertIn('No space', output_placement.place(self.card)['error'])
        self.assertTrue(self.local.is_file())

    def test_the_name_stays_taken(self):
        """A new import of the same name would give ANOTHER content to the card."""
        from wama.common.utils.media_paths import copy_into_app_input, get_unique_filename
        self._place()
        other = self.home / 'song.wav'
        other.write_bytes(b'another song')
        _path, rel = copy_into_app_input(other, 'composer', self.user.pk)
        self.assertNotEqual(self.rel, rel)
        self.assertNotEqual(self.local.name, get_unique_filename(self.local.parent, self.local.name))
        from django.core.files.storage import default_storage
        self.assertNotEqual(self.rel, default_storage.get_available_name(self.rel), 'any file field of any app')
        from wama.common.services.card_transfer import _moved_path
        self.assertNotEqual(self.rel, _moved_path(self.rel, 'composer', self.user.pk, self.user.pk))
        self.client.force_login(self.user, backend=BACKEND)
        temp = self.media / 'users' / str(self.user.pk) / 'temp'
        temp.mkdir(parents=True)
        (temp / 'mine.wav').write_bytes(b'mine')
        held = (temp / 'held.wav').relative_to(self.media).as_posix()
        from wama.common.models import LightenedInput
        LightenedInput.objects.update(path=held)
        from django.urls import reverse
        answer = self.client.post(reverse('filemanager:api_rename'), {
            'path': (temp / 'mine.wav').relative_to(self.media).as_posix(), 'new_name': 'held.wav'})
        self.assertEqual(400, answer.status_code)

    def test_the_name_is_free_again_once_no_card_names_it(self):
        from wama.common.utils.queue_duplication import release_card_files
        self._place()
        card = self.model.objects.get(pk=self.card.pk)
        release_card_files(card)
        card.delete()
        self.assertFalse(light_inputs.name_taken(self.rel))
        self.assertTrue(self.source.exists())


class EveryReaderStillFindsTheInputTest(LightInputCase):

    def _get(self, user):
        self.client.force_login(user, backend=BACKEND)
        return self.client.get(f'/media/{self.rel}')

    def _input_face(self):
        """The « Entrée » face of a card that works on this file (the composer's shows its prompt)."""
        from wama.common.utils.preview_utils import _input_preview
        from wama.transcriber.models import Transcript
        request = RequestFactory().get('/')
        request.user = self.user
        return _input_preview('transcriber', Transcript(pk=0, user=self.user, audio=self.rel), request)

    def test_the_media_route_serves_the_connected_file_to_who_could_read_the_copy(self):
        self._place()
        served = self._get(self.user)
        self.assertEqual((200, self.SOUND), (served.status_code, b''.join(served.streaming_content)))
        self.assertEqual(403, self._get(User.objects.create_user('light_stranger', password='x')).status_code)

    def test_a_source_changed_or_gone_is_told_never_shown(self):
        self._place()
        self.assertIn(f'/media/{self.rel}', self._input_face()['url'])
        self.source.write_bytes(self.SOUND + b', corrected since')
        self.assertIn('a changé', self._input_face()['content'])
        self.assertEqual(404, self._get(self.user).status_code)
        self.source.unlink()
        self.assertIn('joignable', self._input_face()['content'])
        self.mount.delete()
        self.assertIn('Reconnectez', self._input_face()['content'])

    def test_a_folder_connected_again_is_the_same_folder(self):
        from wama.filemanager.models import MountedFolder
        self._place()
        self.mount.delete()
        again = MountedFolder.objects.create(user=self.user, name='Encore', local_path=str(self.home))
        self.assertEqual(str(self.source), light_inputs.read_path(self.rel))
        self.assertEqual(f'mounts/{again.pk}/album/song.wav', light_inputs.designation(self.rel, self.user))

    def test_the_common_readers(self):
        from types import SimpleNamespace
        from wama.common.utils import derived_json, media_paths, preview_utils, video_compat
        from wama.common.utils.batch_views import ResultArchive
        version = derived_json.version_of(self.rel)
        self._place()
        self.assertEqual(version, derived_json.version_of(self.rel), 'what was derived stays up to date')
        self.assertIn('?v=', preview_utils._versioned(f'/media/{self.rel}'))
        self.assertEqual(str(self.source), video_compat._original(self.rel))
        found, named = media_paths.designated_source(self.rel, self.user)
        self.assertEqual((str(self.source), self.ref), (str(found), named))
        archive = ResultArchive()
        archive.add_contents(self.model, [self.card], SimpleNamespace(GET={}, user=self.user), 'inputs')
        self.assertIn(self.source, [data for _name, data in archive.entries])

    def test_the_audits_do_not_take_it_for_a_loss(self):
        from wama.common.management.commands.check_media_integrity import measure
        from wama.common.management.commands.restore_backup import known_media
        from wama.common.utils.video_compat import derived_rel, sweep_orphan_playback_copies
        self._place()
        counts = measure(self.media)
        self.assertEqual([self.rel], counts['in_folders'])
        self.assertNotIn(self.rel, counts['absent'])
        self.assertFalse(known_media()(self.rel))
        away = self.source.rename(self.source.with_name('away.wav'))
        self.assertTrue(known_media()(self.rel), 'the folder no longer gives it: the backup may')
        away.rename(self.source)
        wave = self.media / derived_rel(self.rel, '.peaks.json')
        wave.parent.mkdir(parents=True)
        wave.write_text('{}')
        sweep_orphan_playback_copies()
        self.assertTrue(wave.exists())
        self.card.delete()
        sweep_orphan_playback_copies()
        self.assertFalse(wave.exists(), 'no card names it any more')

    def test_a_folder_of_wama_renamed_or_emptied_keeps_the_card_whole(self):
        from wama.common.utils.file_references import detach, repoint, usage
        self._place()
        folder = os.path.dirname(self.rel)
        self.assertEqual(0, usage(folder, folder=True)['count'], 'emptying it takes nothing from the card')
        detach(folder, folder=True)
        self.card.refresh_from_db()
        self.assertEqual(self.rel, self.card.melody_reference.name)
        repoint(folder, folder + '_old', folder=True)
        self.card.refresh_from_db()
        self.assertNotEqual(self.rel, self.card.melody_reference.name)
        self.assertEqual(str(self.source), light_inputs.read_path(self.card.melody_reference.name))

    def test_the_gestures_that_move_a_file_leave_the_one_of_the_user(self):
        from wama.tool_api import add_to_media_library
        self._place()
        self.assertIn('dossier connecté', add_to_media_library(self.user, self.rel, 'audio_music')['error'])
        self.assertEqual(self.SOUND, self.source.read_bytes())

    def test_the_pulse_of_the_song_is_read_there(self):
        from wama.common import surface_views
        self._place()
        with mock.patch('wama.common.utils.audio_rhythm.beat_grid', side_effect=lambda path: path):
            self.assertEqual(str(self.source), surface_views._rhythm_of(self.rel))

    def test_the_archive_of_the_inputs_says_what_the_folder_no_longer_gives(self):
        from types import SimpleNamespace
        from wama.common.utils.batch_views import ResultArchive
        self._place()
        self.source.unlink()
        archive = ResultArchive()
        archive.add_contents(self.model, [self.card], SimpleNamespace(GET={}, user=self.user), 'inputs')
        told = {name: data for name, data in archive.entries if 'absent' in name}
        self.assertEqual(1, len(told), archive.entries)
        self.assertIn('joignable', str(*told.values()))


class TheInputComesBackTest(LightInputCase):

    def test_it_comes_back_at_the_same_place_with_its_date(self):
        self._place()
        self.assertEqual([self.rel], light_inputs.restore(self.card))
        self.assertEqual(self.SOUND, self.local.read_bytes())
        self.assertEqual(int(self.source.stat().st_mtime), int(self.local.stat().st_mtime))
        self.assertEqual([], light_inputs.restore(self.card), 'it is there: nothing to do')
        from wama.common.management.commands.check_media_integrity import measure
        from wama.common.management.commands.restore_backup import known_media
        from wama.common.services.output_placement import placed_by
        self.assertNotIn('input_only_in_folder', placed_by(self.card))
        self.assertTrue(known_media()(self.rel))
        self.local.unlink()
        self.assertEqual([self.rel], measure(self.media)['absent'], 'lost after its return: a real loss')
        shutil.copy2(self.source, self.local)
        self._place()
        self.assertFalse(self.local.exists(), 'and goes again with the next placement')

    def test_a_derived_card_brings_back_the_input_of_its_origin(self):
        """A separated track reads the pulse of the WHOLE song (`composer` full score)."""
        self._place()
        track = self.model.objects.create(user=self.user, prompt='p', derived_from=self.card)
        self.assertEqual([self.rel], light_inputs.restore(track))
        self._place()
        self.source.unlink()
        self.assertEqual([], light_inputs.restore(track), 'its own work does not stop for it')

    def test_a_transfer_takes_it_along_or_is_told_why_not(self):
        from wama.common.services.card_transfer import transfer_card
        from wama.common.services.sharing import RefusDePartage
        recipient = User.objects.create_user('light_recipient', password='x')
        self._place()
        moved = self.source.rename(self.source.with_name('moved.wav'))
        with self.assertRaisesRegex(RefusDePartage, 'joignable'):
            transfer_card(self.user, self.card, recipient)
        moved.rename(self.source)
        self.card.refresh_from_db()
        transfer_card(self.user, self.card, recipient)
        self.card.refresh_from_db()
        self.assertEqual(recipient.pk, self.card.user_id)
        self.assertEqual(self.SOUND, (self.media / self.card.melody_reference.name).read_bytes())
        self.assertTrue(self.source.exists())

    def test_the_copy_of_a_received_card_has_its_input(self):
        from wama.common.utils.queue_duplication import duplicate_instance
        reader = User.objects.create_user('light_reader', password='x')
        self._place()
        copy = duplicate_instance(self.card, for_user=reader)
        self.assertEqual(self.SOUND, (self.media / copy.melody_reference.name).read_bytes())
        self.assertNotEqual(self.rel, copy.melody_reference.name)
        self.source.unlink()
        before = self.model.objects.count()
        with self.assertRaises(light_inputs.InputUnreachable):
            duplicate_instance(self.card, for_user=reader)
        self.assertEqual(before, self.model.objects.count(), 'no copy that names the file of another')


class EveryAppOfTheSkeletonReadsItsInputTest(LightInputCase):
    """The apps declare nothing: whatever column holds the input, the launch finds the file there."""

    def _launch(self, app, model, glue):
        from wama.common.models import LightenedInput
        from wama.common.tests.tests_task_skeleton_contract import _instance, _task
        from wama.common.utils.media_paths import app_media_dir
        from wama.common.utils.task_skeleton import run_item_task
        from django.db.models import FileField
        fields = [f.name for f in model._meta.concrete_fields if isinstance(f, FileField)
                  and str(getattr(f.upload_to, 'subfolder', '')).startswith('input')]
        if not fields:
            return None, ''
        item = _instance(model, self.user)
        rel = app_media_dir(app, self.user.pk, 'input').rstrip('/') + '/song.wav'
        model.objects.filter(pk=item.pk).update(status='RUNNING', **{fields[0]: rel})
        stat = self.source.stat()
        self._gone = lambda: LightenedInput.objects.update_or_create(path=rel, defaults={
            'user': self.user, 'ref': self.ref, 'folder': str(self.home), 'size': stat.st_size,
            'sha256': hashlib.sha256(self.SOUND).hexdigest(), 'written_at': int(stat.st_mtime)})
        self._gone()
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=app, model=model, item_id=item.pk, process=glue)
        return model.objects.get(pk=item.pk), rel

    def test_the_launch_brings_it_back_or_fails_saying_so(self):
        from wama.common.tests.tests_task_skeleton_contract import _adopters
        seen = 0
        for app, model in _adopters():
            with self.subTest(app=app):
                read = []

                def glue(item, ctx):
                    read.extend(p.read_bytes() for p in (self.media / 'users').rglob('song.wav')
                                if f'/{app}/' in p.as_posix())
                    return {}
                item, rel = self._launch(app, model, glue)
                if item is None:
                    continue
                seen += 1
                self.assertEqual(('SUCCESS', [self.SOUND]), (item.status, read))
                (self.media / rel).unlink()
                self._gone()
                away = self.source.rename(self.source.with_name('away.wav'))
                try:
                    item, _rel = self._launch_again(app, model, item, glue)
                finally:
                    away.rename(self.source)
                self.assertEqual(('FAILURE', 1), (item.status, len(read)))
                if hasattr(item, 'error_message'):
                    self.assertIn('joignable', item.error_message)
        self.assertGreaterEqual(seen, 6)

    def _launch_again(self, app, model, item, glue):
        from wama.common.tests.tests_task_skeleton_contract import _task
        from wama.common.utils.task_skeleton import run_item_task
        model.objects.filter(pk=item.pk).update(status='RUNNING')
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=app, model=model, item_id=item.pk, process=glue)
        return model.objects.get(pk=item.pk), ''
