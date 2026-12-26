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

    def _to_library(self, add, *, run=True):
        """Add a file of a connected folder to the library (`add()`); the COPY is queued once the
        request is written (2026-12-23, Fabien's decision) — `run` plays the queued task, as the
        worker would. Returns `(answer, the queued calls)`."""
        from wama.media_library.services import add_connected_in_background
        queued = []
        with mock.patch('wama.media_library.tasks.add_connected_file_task.delay',
                        side_effect=lambda *args: queued.append(args)), \
                self.captureOnCommitCallbacks(execute=True):
            answer = add()
        if run:
            for args in queued:
                add_connected_in_background(*args)
        return answer, queued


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

    def test_the_media_library_copies_it_and_leaves_the_one_of_the_user(self):
        """2026-12-22 (decision of Fabien: the media library keeps its files in WAMA, never in a remote
        folder) — the input a card reads in the folder is COPIED into the library, never moved."""
        from wama.media_library.models import UserAsset
        from wama.tool_api import add_to_media_library
        self._place()
        added, _queued = self._to_library(lambda: add_to_media_library(self.user, self.rel, 'audio_music'))
        self.assertTrue(added.get('queued'), added)
        kept = self.media / UserAsset.objects.get(user=self.user, name=added['name']).file.name
        self.assertEqual((False, self.SOUND), (kept.is_symlink(), kept.read_bytes()))
        self.assertTrue(kept.name.startswith('song'), kept)
        self.assertEqual(self.SOUND, self.source.read_bytes())
        self.card.refresh_from_db()
        self.assertEqual(str(self.source), light_inputs.read_path(self.card.melody_reference.name),
                         'the card still reads it in the folder')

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


class AConnectedFileIsPointedTest(LightInputCase):
    """A file of a connected folder is POINTED, never copied (2026-12-21, decision of Fabien —
    `MEDIA_STORAGE_TIERING §8.8.1`): a link registered by WAMA at the card's address, read in place."""

    def _pointed(self):
        from wama.common.utils.media_paths import designate
        received = designate(self.ref, self.user, 'composer')
        card = self.model.objects.create(user=self.user, prompt='p', status='SUCCESS',
                                          melody_reference=received.value)
        received.record(card, 'melody_reference')
        return card, received.value, self.media / received.value

    def test_the_card_reads_the_file_of_the_user_in_place(self):
        from wama.common.models import LightenedInput
        from wama.common.utils.media_paths import resolve_media_file
        card, rel, link = self._pointed()
        self.assertTrue(rel.startswith(f'users/{self.user.pk}/composer/'), rel)
        self.assertEqual((True, str(self.source.resolve())), (link.is_symlink(), os.readlink(link)))
        self.assertEqual(self.SOUND, (self.media / card.melody_reference.name).read_bytes())
        self.assertTrue(LightenedInput.objects.get(path=rel).pointed)
        self.assertEqual((self.source.resolve(), rel), resolve_media_file(rel))
        self.client.force_login(self.user, backend=BACKEND)
        served = self.client.get(f'/media/{rel}')
        self.assertEqual((200, self.SOUND), (served.status_code, b''.join(served.streaming_content)))
        self.assertEqual(self.ref, light_inputs.designation(rel, self.user), 'sent on: the folder again')
        from wama.common.services.output_placement import placed_by
        self.assertIsNone(placed_by(card))

    def test_a_link_out_of_the_medias_opens_nothing_unless_registered(self):
        from wama.common.models import LightenedInput
        from wama.common.utils.media_paths import OutsideMediaRoot, resolve_under_media_root
        _card, rel, link = self._pointed()
        stray = link.with_name('stray.wav')
        stray.symlink_to(self.source)
        with self.assertRaises(OutsideMediaRoot):
            resolve_under_media_root(stray.relative_to(self.media).as_posix())
        elsewhere = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, elsewhere, True)
        (elsewhere / 'secret.txt').write_text('not in the folder')
        link.unlink()
        link.symlink_to(elsewhere / 'secret.txt')
        with self.assertRaises(OutsideMediaRoot, msg='a registered row does not open another folder'):
            resolve_under_media_root(rel)
        link.unlink()
        link.symlink_to(self.source)
        self.assertEqual(self.source.resolve(), resolve_under_media_root(rel)[0])
        LightenedInput.objects.filter(path=rel).update(pointed=False)
        with self.assertRaises(OutsideMediaRoot, msg='a lightened row is no link'):
            resolve_under_media_root(rel)

    def test_under_the_ceiling_the_file_is_copied(self):
        from wama.accounts import limits
        from wama.accounts.models import UsageLimit
        UsageLimit.objects.create(subject_type=limits.EVERYONE, subject_id=0, key=limits.MOUNT_COPY_MB,
                                  value=1)
        _card, rel, local = self._pointed()
        self.assertEqual((False, self.SOUND), (local.is_symlink(), local.read_bytes()))
        self.assertFalse(light_inputs.name_taken(rel))
        big = self.home / 'album' / 'big.wav'
        big.write_bytes(b'x' * (1024 * 1024 + 1))
        from wama.common.utils.media_paths import designate
        received = designate(f'mounts/{self.mount.pk}/album/big.wav', self.user, 'composer')
        self.assertTrue((self.media / received.value).is_symlink(), 'above the ceiling: pointed')

    def test_removing_or_purging_the_card_takes_only_the_link(self):
        from wama.common.models import ReleasedFile
        from wama.common.services.released_files import freed_by
        from wama.common.services.retention import purge_element
        from wama.common.utils.queue_duplication import release_card_files
        for remove in (release_card_files, purge_element):
            with self.subTest(remove=remove.__name__):
                card, rel, link = self._pointed()
                self.assertEqual([], freed_by([card]), 'nothing of WAMA to offer for deletion')
                remove(card)
                self.model.objects.filter(pk=card.pk).delete()      # the next one names the same file
                self.assertFalse(link.is_symlink())
                self.assertFalse(light_inputs.name_taken(rel))
                self.assertEqual((True, self.SOUND), (self.source.exists(), self.source.read_bytes()))
                self.assertFalse(ReleasedFile.objects.exists())

    def test_a_missing_link_is_linked_again_and_a_lost_file_is_told(self):
        card, rel, link = self._pointed()
        link.unlink()                                    # a media backup pulled back: no link
        self.assertEqual(str(self.source), light_inputs.read_path(rel))
        self.assertEqual([rel], light_inputs.restore(card))
        self.assertTrue(link.is_symlink())
        away = self.source.rename(self.source.with_name('away.wav'))
        self.assertIn('joignable', light_inputs.unreadable(rel))
        with self.assertRaises(light_inputs.InputUnreachable):
            light_inputs.restore(card)
        away.rename(self.source)
        self.source.write_bytes(self.SOUND + b' edited')
        self.assertEqual('', light_inputs.unreadable(rel), 'a pointed file lives its life')
        self.mount.delete()
        self.assertIn('Reconnectez', light_inputs.unreadable(rel))
        with self.assertRaisesRegex(light_inputs.InputUnreachable, 'Reconnectez'):
            light_inputs.restore(card)

    def test_a_file_brought_back_is_counted_once(self):
        """Revérification du 2026-12-22 — a pointed input whose link went missing is linked again by
        `restore`, then copied by `materialize`: « N fichiers copiés » counted it twice."""
        card, rel, link = self._pointed()
        link.unlink()
        self.assertEqual([rel], light_inputs.bring_into_wama(card))
        self.assertEqual((False, self.SOUND), (link.is_symlink(), link.read_bytes()))

    def test_a_transfer_hands_over_a_copy(self):
        from wama.common.services.card_transfer import transfer_card
        recipient = User.objects.create_user('pointed_recipient', password='x')
        card, rel, _link = self._pointed()
        transfer_card(self.user, card, recipient)
        card.refresh_from_db()
        held = self.media / card.melody_reference.name
        self.assertEqual((recipient.pk, False, self.SOUND), (card.user_id, held.is_symlink(), held.read_bytes()))
        self.assertFalse(light_inputs.name_taken(rel))
        self.assertTrue(self.source.exists())

    def _share(self, url, data, *, run=True):
        """POST the share; the copy the modal asked for is QUEUED once the request is written
        (`sharing.launch_connected_copy`) — `run` plays the queued task, as the worker would.
        Returns `(answer, the queued calls)`."""
        from wama.common.services.sharing import copy_in_background
        queued = []
        with mock.patch('wama.common.tasks.copy_connected_inputs_task.delay',
                        side_effect=lambda *args: queued.append(args)), \
                self.captureOnCommitCallbacks(execute=True):
            answer = self.client.post(url, data)
        if run:
            for args in queued:
                copy_in_background(*args)
        return answer, queued

    def test_the_share_modal_offers_the_copy_and_copies_only_when_asked(self):
        """2026-12-22 (Fabien : « la copie est surtout utile au moment d'un partage ») — the share modal
        counts what the share would leave in the owner's folders; the copy is made only when ticked, in
        the BACKGROUND once the share is made (decision of Fabien, the same day), and a file that cannot
        be read refuses the share before anything changes."""
        from django.urls import reverse

        from wama.common.models import Notification
        self.client.force_login(self.user, backend=BACKEND)
        card, rel, link = self._pointed()
        url = reverse('common:api_partage', args=['composer', 'element', card.pk])
        self.assertEqual({'count': 1, 'bytes': len(self.SOUND)}, self.client.get(url).json()['connected'])
        shared, queued = self._share(url, {'visibility': 'public'})
        self.assertEqual((True, 0, [], True),
                         (shared.json()['ok'], shared.json()['copying'], queued, link.is_symlink()),
                         'not ticked: the file stays pointed')
        away = self.source.rename(self.source.with_name('away.wav'))
        refused, queued = self._share(url, {'visibility': 'private', 'copy_connected': '1'})
        card.refresh_from_db()
        self.assertEqual((400, 'public', []), (refused.status_code, card.visibility, queued),
                         'an unreadable file refuses the share: nothing changes, nothing queued')
        self.assertIn('joignable', refused.json()['reason'])
        away.rename(self.source)
        asked, queued = self._share(url, {'visibility': 'public', 'copy_connected': '1'}, run=False)
        self.assertEqual((True, 1, True), (asked.json()['ok'], asked.json()['copying'], link.is_symlink()),
                         'the answer comes before the copy')
        self.assertEqual([('composer', 'element', card.pk, self.user.pk)], queued)
        from wama.common.services.sharing import copy_in_background
        self.assertEqual({'copied': 1, 'error': ''}, copy_in_background(*queued[0]))
        self.assertEqual((False, self.SOUND), (link.is_symlink(), link.read_bytes()))
        self.assertFalse(light_inputs.name_taken(rel))
        self.assertTrue(Notification.objects.filter(recipient=self.user, kind='connected_copy_done').exists())
        self.assertEqual(0, self.client.get(url).json()['connected']['count'], 'nothing left to offer')
        self._place()                                            # the lightened input counts too
        self.assertEqual(1, light_inputs.held_in_folder([self.card])['count'])

    def test_the_assistant_offers_the_copy_and_shares_through_the_same_view(self):
        """2026-12-22 — `share_item` reads what the modal offers (the files left in the folders among
        it), then shares by the modal's view, the copy queued the same way; it is approved by the user."""
        from django.contrib.auth.models import Group

        from wama import tool_api
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.common.services.sharing import copy_in_background
        # The account passes the app guard, never bypasses it: the composer asks for this role.
        self.user.groups.add(Group.objects.get_or_create(name=GROUP_PREFIX + 'communication')[0])
        self.user = User.objects.get(pk=self.user.pk)
        card, _rel, link = self._pointed()
        offered = tool_api.share_item(self.user, 'composer', card.pk)
        self.assertEqual(1, (offered.get('connected') or {}).get('count'), offered)
        self.assertIn('public', [s['value'] for s in offered['scopes']])
        self.assertFalse(tool_api.needs_approval('share_item', {'app': 'composer', 'pk': card.pk}, self.user))
        self.assertTrue(tool_api.needs_approval('share_item', {'app': 'composer', 'pk': card.pk,
                                                               'scope': 'public'}, self.user))
        queued = []
        with mock.patch('wama.common.tasks.copy_connected_inputs_task.delay',
                        side_effect=lambda *args: queued.append(args)), \
                self.captureOnCommitCallbacks(execute=True):
            shared = tool_api.share_item(self.user, 'composer', card.pk, scope='public', copy_connected=True)
        card.refresh_from_db()
        self.assertEqual((True, 1, 'public'), (shared.get('ok'), shared.get('copying'), card.visibility), shared)
        copy_in_background(*queued[0])
        self.assertFalse(link.is_symlink())
        # Revérification du 2026-12-22, corrected 2026-12-23 — a UNIT and a PROJECT, the scopes whose
        # value carries an id (`unit:<id>`, `project:<id>`, read by `sharing.scope_parts`).
        from wama.common.models import OrgUnit, Project, ProjectMembership
        unit = OrgUnit.objects.create(code='LI_U', name='Labo LI', unit_type='labo')
        self.user.profile.org_entity_code = 'LI_U'
        self.user.profile.save(update_fields=['org_entity_code'])
        project = Project.objects.create(code='LI_P', name='Projet LI')
        ProjectMembership.objects.create(project=project, user=self.user)
        offered = [s['value'] for s in tool_api.share_item(self.user, 'composer', card.pk)['scopes']]
        for scope, field, target in ((f'unit:{unit.pk}', 'scope_org_unit_id', unit.pk),
                                     (f'project:{project.pk}', 'scope_project_id', project.pk)):
            with self.subTest(scope=scope):
                self.assertIn(scope, offered)
                # Narrowing a level asks it first (2026-12-23 au soir) : this reads how the scope value
                # is parsed, from a private card.
                self.model.objects.filter(pk=card.pk).update(visibility='private')
                self.assertTrue(tool_api.share_item(self.user, 'composer', card.pk, scope=scope).get('ok'))
                card.refresh_from_db()
                self.assertEqual((scope.split(':')[0], target), (card.visibility, getattr(card, field)))

    def test_a_copy_that_fails_after_the_share_tells_the_owner_and_the_share_stays(self):
        """The file read at the share, gone when the worker copies: the share is made, the owner is told
        which file, the link stays and the modal offers the copy again."""
        from django.urls import reverse

        from wama.common.models import Notification
        from wama.common.services.sharing import copy_in_background
        self.client.force_login(self.user, backend=BACKEND)
        card, _rel, link = self._pointed()
        url = reverse('common:api_partage', args=['composer', 'element', card.pk])
        _asked, queued = self._share(url, {'visibility': 'public', 'copy_connected': '1'}, run=False)
        away = self.source.rename(self.source.with_name('away.wav'))
        self.addCleanup(away.rename, self.source)
        self.assertIn('joignable', copy_in_background(*queued[0])['error'])
        card.refresh_from_db()
        told = Notification.objects.get(recipient=self.user, kind='connected_copy_failed')
        self.assertEqual(('public', True), (card.visibility, link.is_symlink()))
        self.assertIn('joignable', told.body)
        self.assertTrue(told.url, 'the notification leads to the queue of the item')

    def test_the_owner_is_told_whatever_the_copy_finds_and_only_the_owner_is_served(self):
        """Revérification du 2026-12-22 — the modal promised « vous serez prévenu à la fin »: a copy with
        nothing left, an item removed meanwhile, an unexpected error are told too; a queued call naming
        another account copies nothing of this card."""
        from wama.common.models import Notification
        from wama.common.services import sharing
        card, _rel, link = self._pointed()
        stranger = User.objects.create_user('pointed_stranger', password='x')
        self.assertEqual({'copied': 0, 'error': 'introuvable'},
                         sharing.copy_in_background('composer', 'element', card.pk, stranger.pk))
        self.assertTrue(link.is_symlink(), 'not the owner: nothing copied')
        # 2026-12-23 — the share withdrawn before the task ran: the copy was asked for it only.
        self.assertEqual('plus partagé', sharing.copy_in_background('composer', 'element', card.pk,
                                                                    self.user.pk)['error'])
        self.assertTrue(link.is_symlink(), 'no longer shared: nothing copied')
        self.assertTrue(Notification.objects.filter(recipient=self.user, kind='connected_copy_failed',
                                                    body__contains='retiré').exists())
        self.model.objects.filter(pk=card.pk).update(visibility='public')
        self.assertEqual(1, sharing.copy_in_background('composer', 'element', card.pk, self.user.pk)['copied'])
        self.assertEqual(0, sharing.copy_in_background('composer', 'element', card.pk, self.user.pk)['copied'])
        told = Notification.objects.filter(recipient=self.user, kind='connected_copy_done').order_by('pk')
        self.assertEqual(2, told.count())
        self.assertIn('Rien à copier', told.last().title)
        with mock.patch.object(sharing, 'copy_connected_inputs', side_effect=RuntimeError('disk')), \
                self.assertRaises(RuntimeError):
            sharing.copy_in_background('composer', 'element', card.pk, self.user.pk)
        self.assertTrue(Notification.objects.filter(recipient=self.user, kind='connected_copy_failed',
                                                    title__contains='interrompue').exists())
        self.model.objects.filter(pk=card.pk).delete()
        self.assertEqual('introuvable', sharing.copy_in_background('composer', 'element', card.pk,
                                                                   self.user.pk)['error'])
        self.assertTrue(Notification.objects.filter(recipient=self.user, kind='connected_copy_failed',
                                                    title__contains='abandonnée').exists())

    def test_a_card_removed_during_its_copy_leaves_no_copy_behind(self):
        """Revérification du 2026-12-22, corrected 2026-12-23 — the card goes while its inputs are being
        copied: the copy just made is aimed at by nothing, it goes at once; the user's file stays."""
        from wama.common.services import light_inputs as inputs, sharing
        card, rel, _link = self._pointed()
        self.model.objects.filter(pk=card.pk).update(visibility='public')
        real = inputs.bring_into_wama

        def copy_then_remove(target):
            done = real(target)
            self.model.objects.filter(pk=target.pk).delete()
            return done
        with mock.patch.object(inputs, 'bring_into_wama', side_effect=copy_then_remove):
            answer = sharing.copy_in_background('composer', 'element', card.pk, self.user.pk)
        self.assertEqual(0, answer['copied'], answer)
        self.assertFalse((self.media / rel).exists(), 'the copy of a removed card is not left behind')
        self.assertEqual(self.SOUND, self.source.read_bytes())

    def test_a_share_turned_down_after_the_check_queues_no_copy(self):
        """Revérification du 2026-12-22 — every file reads, then the share itself is turned down: the copy
        is queued only once the share is made, so nothing is queued and the link stays."""
        from django.urls import reverse

        from wama.common.services import sharing
        self.client.force_login(self.user, backend=BACKEND)
        card, _rel, link = self._pointed()
        url = reverse('common:api_partage', args=['composer', 'element', card.pk])
        with mock.patch.object(sharing, 'partager', side_effect=sharing.RefusDePartage('no scope')):
            turned_down, queued = self._share(url, {'visibility': 'public', 'copy_connected': '1'})
        self.assertEqual((400, [], True), (turned_down.status_code, queued, link.is_symlink()))

    def test_a_share_turned_down_before_the_copy_copies_nothing_and_a_shared_card_keeps_its_copy(self):
        """Revérification du 2026-12-22 — the recipient is found BEFORE anything is copied; a refusal
        queues no copy; a shared card is never lightened again (the copy was the user's choice)."""
        from django.urls import reverse
        self.client.force_login(self.user, backend=BACKEND)
        card, _rel, link = self._pointed()
        url = reverse('common:api_partage', args=['composer', 'element', card.pk])
        turned_down, queued = self._share(url, {'person': 'nobody_by_that_name', 'copy_connected': '1'})
        self.assertEqual((400, [], True), (turned_down.status_code, queued, link.is_symlink()))
        self.model.objects.filter(pk=self.card.pk).update(visibility='public')
        self.card.refresh_from_db()
        self._place()
        self.assertTrue(self.local.is_file(), 'shared: the copy stays')
        self.model.objects.filter(pk=self.card.pk).update(visibility='private')
        self.card.refresh_from_db()
        self.assertEqual([self.rel], light_inputs.lighten(self.card), 'private again: it goes')

    def test_a_lot_counts_and_copies_what_its_elements_read_in_the_folder(self):
        """Revérification du 2026-12-22 — `nature='lot'`: the modal counts the files of ALL its elements, and
        the copy brings each one into WAMA."""
        from django.urls import reverse

        from wama.composer.models import ComposerBatch, ComposerBatchItem
        self.client.force_login(self.user, backend=BACKEND)
        batch = ComposerBatch.objects.create(user=self.user, total=2)
        links = []
        for row in range(2):
            card, _rel, link = self._pointed()
            ComposerBatchItem.objects.create(batch=batch, generation=card, row_index=row)
            links.append(link)
        url = reverse('common:api_partage', args=['composer', 'lot', batch.pk])
        self.assertEqual({'count': 2, 'bytes': 2 * len(self.SOUND)}, self.client.get(url).json()['connected'])
        asked, _queued = self._share(url, {'visibility': 'public', 'copy_connected': '1'})
        self.assertEqual((True, 2), (asked.json()['ok'], asked.json()['copying']))
        self.assertEqual([(False, self.SOUND)] * 2, [(l.is_symlink(), l.read_bytes()) for l in links])

    def test_a_restore_of_the_medias_never_writes_through_the_link(self):
        """Revérification du 2026-12-22 — pulling the NAS copy back keeps the link, alive or broken: `copy2`
        would follow it and write into the user's folder."""
        from wama.common.services.mirror_sync import mirror_tree
        _card, rel, link = self._pointed()
        remote = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, remote, True)
        (remote / rel).parent.mkdir(parents=True)
        (remote / rel).write_bytes(b'an old copy of another size')
        for options in ({}, {'overwrite': True}, {'keep_existing': True}):
            with self.subTest(**options):
                mirror_tree(remote, self.media, **options)
                self.assertEqual((True, self.SOUND), (link.is_symlink(), self.source.read_bytes()))
        away = self.source.rename(self.source.with_name('away.wav'))
        mirror_tree(remote, self.media, keep_existing=True)
        self.assertEqual((True, False), (link.is_symlink(), self.source.exists()),
                         'a broken link is not re-created through')
        away.rename(self.source)

    def test_a_name_taken_meanwhile_is_left_to_its_card_and_no_link_means_a_copy(self):
        """Revérification du 2026-12-22 — the link is laid BEFORE its row: a name taken by a neighbouring
        import keeps its link and its row; a system that refuses links gets the copy of before."""
        from wama.common.models import LightenedInput
        from wama.common.utils import media_paths
        _card, rel, link = self._pointed()
        other = self.home / 'album' / 'other.wav'
        other.write_bytes(b'other')
        other_ref = f'mounts/{self.mount.pk}/album/other.wav'
        with self.assertRaises(FileExistsError):
            light_inputs.point(other, link, user=self.user, ref=other_ref, folder=self.mount.local_path)
        self.assertEqual((str(self.source.resolve()), self.ref),
                         (os.readlink(link), LightenedInput.objects.get(path=rel).ref))
        free = link.with_name('free.wav')
        with mock.patch.object(media_paths, '_free_path', side_effect=[link, free]):
            media_paths.designate(other_ref, self.user, 'composer')
        self.assertEqual((True, b'other'), (free.is_symlink(), free.read_bytes()), 'the next free name')
        with mock.patch.object(light_inputs.os, 'symlink', side_effect=PermissionError(1, 'no link here')):
            received = media_paths.designate(other_ref, self.user, 'composer')
        held = self.media / received.value
        self.assertEqual((False, b'other'), (held.is_symlink(), held.read_bytes()), 'no link possible: a copy')
        self.assertFalse(light_inputs.name_taken(received.value))

    def test_the_file_manager_deletes_the_link_with_its_row(self):
        """Revérification du 2026-12-22 — deleting from the file manager, one file or a whole folder, takes
        the link AND its row (the name is free again), never the file of the user."""
        import json

        from django.urls import reverse
        self.client.force_login(self.user, backend=BACKEND)
        for route, target in (('filemanager:api_delete', lambda rel: rel),
                              ('filemanager:api_delete_all', lambda rel: rel.rsplit('/', 1)[0])):
            with self.subTest(route=route):
                card, rel, link = self._pointed()
                answer = self.client.post(reverse(route), json.dumps({'path': target(rel), 'confirm': True}),
                                          content_type='application/json')
                self.assertEqual(200, answer.status_code, answer.content)
                self.assertEqual((False, False), (link.is_symlink(), light_inputs.name_taken(rel)))
                self.assertEqual(self.SOUND, self.source.read_bytes())
                self.model.objects.filter(pk=card.pk).delete()

    def test_another_account_reads_the_pointed_file_only_while_it_is_shared(self):
        """Revérification du 2026-12-22 — `/media/<link>` is judged on the card's address: a stranger is
        refused, a person the card is shared with reads it, and is refused again once it is withdrawn.
        Reading a file is not a USE (`share_removal.used_by`) : since 2026-12-23 the share is withdrawn
        at once, without asking her (« autant commencer le plus léger possible »)."""
        from wama.common.models import ObjectGrant
        from wama.common.services.share_removal import request_unshare
        from wama.common.services.sharing import share_with_person
        card, rel, _link = self._pointed()
        reader = User.objects.create_user('pointed_reader', password='x')
        self.client.force_login(reader, backend=BACKEND)
        self.assertEqual(403, self.client.get(f'/media/{rel}').status_code)
        share_with_person(self.user, card, self.model, reader, 'read', nature='element', surface='composer',
                          consent=True)
        served = self.client.get(f'/media/{rel}')
        self.assertEqual((200, self.SOUND), (served.status_code, b''.join(served.streaming_content)))
        done = request_unshare(self.user, card, self.model, persons=[reader])
        self.assertEqual((1, False), (done['withdrawn'], ObjectGrant.objects.filter(
            level=ObjectGrant.LEVEL_UNSHARE, beneficiary=reader).exists()), done)
        self.assertEqual(403, self.client.get(f'/media/{rel}').status_code)

    def test_the_media_library_copies_it_never_moves_it(self):
        """2026-12-22 — a pointed input, a file of the folder dropped on the library page, a gone file:
        copied into WAMA, the link and the user's file untouched; unreadable, said. Since 2026-12-23
        (Fabien's decision) the copy runs in the BACKGROUND: nothing is copied in the request, the task
        adds the asset and tells the user — the refusals that need no reading stay in the request."""
        from wama.common.models import Notification
        from wama.common.utils.media_paths import designation_field, resolve_under_media_root
        from wama.media_library.models import UserAsset
        from wama.media_library.services import LibraryAddQueued, LibraryAddRefused, add_file_to_library
        _card, rel, link = self._pointed()
        source = resolve_under_media_root(rel)[0]
        queued, calls = self._to_library(
            lambda: add_file_to_library(self.user, 'audio_music', source=source, name='pointed'), run=False)
        self.assertIsInstance(queued, LibraryAddQueued)
        self.assertEqual((1, False), (len(calls), UserAsset.objects.filter(name='pointed').exists()),
                         'nothing is copied in the request')
        from wama.media_library.services import add_connected_in_background
        add_connected_in_background(*calls[0])
        asset = UserAsset.objects.get(user=self.user, name='pointed')
        kept = self.media / asset.file.name
        self.assertEqual((False, self.SOUND, True), (kept.is_symlink(), kept.read_bytes(), link.is_symlink()))
        # Its origin is the ADDRESS of the connected folder (2026-12-26), told by its name, both ways.
        from wama.common.services.lineage import of_file
        self.assertEqual(['Copié du dossier connecté : Mes sons › album/song.wav'],
                         [o['text'] for o in of_file(asset.file.name, self.user)['origins']])
        self.assertTrue(any('pointed' in one['text'] for one in of_file(self.ref, self.user)['issued']))
        self.assertEqual(self.SOUND, self.source.read_bytes())
        told = Notification.objects.get(recipient=self.user, kind='connected_copy_done')
        self.assertEqual('/media-library/', told.url)
        with self.assertRaisesRegex(LibraryAddRefused, 'existe déjà'):    # said in the request
            self._to_library(lambda: add_file_to_library(self.user, 'audio_music', source=source,
                                                         name='pointed'))
        self.client.force_login(self.user, backend=BACKEND)
        from django.urls import reverse
        dropped, _calls = self._to_library(lambda: self.client.post(reverse('media_library:api_upload'), {
            'asset_type': 'audio_music', 'name': 'dropped', designation_field('file'): self.ref}))
        self.assertEqual((202, True), (dropped.status_code, dropped.json().get('queued')), dropped.content)
        kept = self.media / UserAsset.objects.get(user=self.user, name='dropped').file.name
        self.assertEqual((False, self.SOUND), (kept.is_symlink(), kept.read_bytes()))
        self.assertTrue(self.source.is_file(), 'dropped from the folder: it stays there')
        with mock.patch('wama.media_library.services.estimate_attributes', return_value={}) as listened:
            estimated = self.client.post(reverse('media_library:api_estimate'), {
                'asset_type': 'audio_music', designation_field('file'): self.ref})
        self.assertEqual(200, estimated.status_code, estimated.content)
        self.assertEqual(self.SOUND, Path(listened.call_args[0][1]).read_bytes(), 'the add card listens too')
        away = self.source.rename(self.source.with_name('away.wav'))
        self.addCleanup(away.rename, self.source)
        with self.assertRaisesRegex(LibraryAddRefused, 'ne se lit pas'):
            add_file_to_library(self.user, 'audio_music', source=self.source, name='gone')
        with self.assertRaisesRegex(LibraryAddRefused, 'ne se lit pas'):    # gone in the worker: said
            add_file_to_library(self.user, 'audio_music', source=self.source, name='gone', background=False)
        late = add_connected_in_background(self.user.pk, 'audio_music', str(self.source), {'name': 'late'})
        self.assertIsNone(late['asset'])
        failed = Notification.objects.get(recipient=self.user, kind='connected_copy_failed')
        self.assertIn('refusé', failed.title)

    def test_the_media_library_never_moves_the_file_of_another_account(self):
        """Revérification du 2026-12-22 — the assistant's tool reads what `readable_by` lets it read (an
        administrator: every file); the gesture MOVES a file of the medias. Only a file of the caller's
        own tree moves, and a file already in the library is said — for every caller, not only the page."""
        from wama import tool_api
        from wama.media_library.models import UserAsset
        owner_file = self.media / f'users/{self.user.pk}/temp/owned.wav'
        owner_file.parent.mkdir(parents=True, exist_ok=True)
        owner_file.write_bytes(self.SOUND)
        rel = owner_file.relative_to(self.media).as_posix()
        admin = User.objects.create_superuser('pointed_admin', password='x')
        answer = tool_api.add_to_media_library(admin, rel, 'audio_music', name='taken')
        self.assertIn('votre espace', answer.get('error', ''), answer)
        self.assertEqual((True, False), (owner_file.is_file(), UserAsset.objects.filter(user=admin).exists()))
        kept = tool_api.add_to_media_library(self.user, rel, 'audio_music', name='mine')
        self.assertIn('id', kept, kept)
        moved = UserAsset.objects.get(pk=kept['id']).file.name
        again = tool_api.add_to_media_library(self.user, moved, 'audio_music', name='twice')
        self.assertIn('déjà dans la médiathèque', again.get('error', ''), again)

    def test_the_media_backup_does_not_follow_it(self):
        from wama.common.services import media_backup
        from wama.common.services.mirror_sync import mirror_tree
        _card, rel, _link = self._pointed()
        for follow, kept in ((False, False), (True, True)):
            with self.subTest(follow=follow):
                remote = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, remote, True)
                mirror_tree(self.media, remote, follow_outside_links=follow)
                self.assertEqual(kept, (remote / rel).exists())
        with mock.patch.object(media_backup, 'mirror_tree') as mirrored, \
                mock.patch.object(media_backup, 'media_root', return_value=self.media):
            media_backup.backup_all_media()
        self.assertIs(False, mirrored.call_args.kwargs['follow_outside_links'])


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
