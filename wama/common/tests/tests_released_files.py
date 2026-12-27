"""Retirer une card LIBÈRE ses fichiers — on prévient, on ne supprime pas (2026-09-30).

Décision de Fabien : « la suppression est un geste explicite de l'utilisateur, mais il est
prévenu » — à la suppression de la card, par une notification si le fichier reste inutilisé trop
longtemps, et en rouge dans les informations du fichier. Ce module éprouve la brique
(`common/services/released_files.py`) sur une vraie card qui possède son fichier.
"""
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from wama.common.models import Notification, ReleasedFile
from wama.common.services import released_files
from wama.common.utils.queue_duplication import release_card_file
from wama.synthesizer.models import VoiceSynthesis


def _owned_output(user, name='out.wav'):
    """Une synthèse dont la SORTIE vit chez l'app de son propriétaire (donc lui appartient)."""
    from wama.common.utils.media_paths import app_media_dir
    rel = f"{app_media_dir('synthesizer', user.id, 'output')}/{name}".replace('//', '/')
    path = Path(settings.MEDIA_ROOT) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'RIFF0000WAVE')
    synthesis = VoiceSynthesis.objects.create(user=user, text_file='x.txt')
    synthesis.audio_output.name = rel
    synthesis.save(update_fields=['audio_output'])
    return synthesis, rel, path


class ReleasingACardFileTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('releaser', password='x')

    def test_removing_a_card_keeps_its_file_and_notes_it(self):
        synthesis, rel, path = _owned_output(self.user)
        self.assertTrue(release_card_file(synthesis, 'audio_output'))
        synthesis.delete()
        self.assertTrue(path.exists(), 'le fichier n’est JAMAIS supprimé au retrait de la card')
        row = ReleasedFile.objects.get(path=rel)
        self.assertEqual(self.user, row.user)
        self.assertIn('VoiceSynthesis', row.origin)

    def test_a_file_still_carried_by_another_card_is_not_released(self):
        synthesis, rel, _ = _owned_output(self.user)
        twin = VoiceSynthesis.objects.create(user=self.user, text_file='y.txt')
        twin.audio_output.name = rel
        twin.save(update_fields=['audio_output'])
        self.assertFalse(release_card_file(synthesis, 'audio_output'))
        self.assertFalse(ReleasedFile.objects.filter(path=rel).exists())

    def test_it_is_announced_once(self):
        synthesis, rel, _ = _owned_output(self.user)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        first = released_files.take_unannounced(self.user)
        self.assertEqual([rel], [f['path'] for f in first])
        self.assertEqual([], released_files.take_unannounced(self.user))

    def test_deleting_it_is_an_explicit_gesture_that_rechecks_usage(self):
        synthesis, rel, path = _owned_output(self.user)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        row = ReleasedFile.objects.get(path=rel)
        result = released_files.delete_released(self.user, [row.pk])
        self.assertEqual([rel], result['deleted'])
        self.assertFalse(path.exists())
        self.assertFalse(ReleasedFile.objects.filter(path=rel).exists())

    def test_a_file_taken_back_by_a_card_is_kept_and_forgotten(self):
        synthesis, rel, path = _owned_output(self.user)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        again = VoiceSynthesis.objects.create(user=self.user, text_file='z.txt')
        again.audio_output.name = rel
        again.save(update_fields=['audio_output'])
        row = ReleasedFile.objects.get(path=rel)
        self.assertEqual({'deleted': [], 'kept': [rel]}, released_files.delete_released(self.user, [row.pk]))
        self.assertTrue(path.exists())
        self.assertFalse(ReleasedFile.objects.filter(path=rel).exists())

    def test_someone_else_cannot_delete_it(self):
        synthesis, rel, path = _owned_output(self.user)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        other = get_user_model().objects.create_user('not_the_owner', password='x')
        row = ReleasedFile.objects.get(path=rel)
        self.assertEqual([], released_files.delete_released(other, [row.pk])['deleted'])
        self.assertTrue(path.exists())

    def test_the_file_info_says_unused_and_since_when(self):
        synthesis, rel, _ = _owned_output(self.user)
        self.assertFalse(released_files.status_of(rel)['unused'])
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        status = released_files.status_of(rel)
        self.assertTrue(status['unused'])
        self.assertEqual(0, status['unused_days'])


class LongUnusedNotificationTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('forgetful', password='x')

    def test_one_grouped_notification_after_the_threshold_and_never_twice(self):
        for i in range(2):
            synthesis, _, _ = _owned_output(self.user, f'old{i}.wav')
            release_card_file(synthesis, 'audio_output')
            synthesis.delete()
        later = timezone.now() + timedelta(days=released_files.UNUSED_NOTICE_DAYS + 1)
        self.assertEqual(0, released_files.notify_long_unused(timezone.now()))
        self.assertEqual(1, released_files.notify_long_unused(later))
        note = Notification.objects.get(recipient=self.user, kind='files_unused')
        self.assertIn('2 fichier(s)', note.title)
        self.assertIn('rien n\'est supprimé sans vous', note.body)
        self.assertEqual(0, released_files.notify_long_unused(later))


class AskingBeforeRemovalTest(TestCase):
    """La confirmation DEMANDE d'avance (2026-10-01) : aperçu de ce que le retrait libérerait,
    puis la décision — supprimer ou garder — sur ces chemins-là."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('asked', password='x')

    def test_the_last_card_of_a_file_frees_it(self):
        synthesis, rel, _ = _owned_output(self.user)
        self.assertEqual([rel], released_files.freed_by([synthesis]))

    def test_a_file_another_card_still_uses_is_not_offered(self):
        synthesis, rel, _ = _owned_output(self.user)
        twin = VoiceSynthesis.objects.create(user=self.user, text_file='t.txt')
        twin.audio_output.name = rel
        twin.save(update_fields=['audio_output'])
        self.assertEqual([], released_files.freed_by([synthesis]))
        # …mais retirer les DEUX (un lot, toute la file) le libère bien.
        self.assertEqual([rel], released_files.freed_by([synthesis, twin]))

    def test_a_file_the_card_only_designates_is_never_offered(self):
        path = Path(settings.MEDIA_ROOT) / f'users/{self.user.id}/temp/source.wav'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        card = VoiceSynthesis.objects.create(user=self.user, text_file='x.txt')
        card.audio_output.name = f'users/{self.user.id}/temp/source.wav'
        card.save(update_fields=['audio_output'])
        self.assertEqual([], released_files.freed_by([card]))

    def test_keeping_means_not_announced_again(self):
        synthesis, rel, path = _owned_output(self.user)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        self.assertEqual(1, released_files.keep_released(self.user, paths=[rel]))
        self.assertEqual([], released_files.take_unannounced(self.user))
        self.assertTrue(path.exists())
        self.assertTrue(released_files.status_of(rel)['unused'], 'toujours dit inutilisé')

    def test_the_preview_route_and_the_decision_by_path(self):
        synthesis, rel, path = _owned_output(self.user)
        self.client.force_login(self.user)
        url = reverse('common:api_released_files_preview')
        files = self.client.get(url, {'surface': 'synthesizer', 'nature': 'element',
                                      'pk': synthesis.pk}).json()['files']
        self.assertEqual([rel], [f['path'] for f in files])
        queue = self.client.get(url, {'surface': 'synthesizer', 'nature': 'queue'}).json()['files']
        self.assertEqual([rel], [f['path'] for f in queue])
        # Le retrait, puis la case cochée : suppression par CHEMIN.
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        done = self.client.post(reverse('common:api_released_files_delete'), {'paths': [rel]}).json()
        self.assertEqual([rel], done['deleted'])
        self.assertFalse(path.exists())

    def test_the_preview_of_someone_elses_card_is_refused(self):
        synthesis, _rel, _ = _owned_output(self.user)
        other = get_user_model().objects.create_user('curious', password='x')
        self.client.force_login(other)
        r = self.client.get(reverse('common:api_released_files_preview'),
                            {'surface': 'synthesizer', 'nature': 'element', 'pk': synthesis.pk})
        self.assertEqual(404, r.status_code)


class RemovalAsksAboutTheRagTest(TestCase):
    """Décision de Fabien du 2026-12-25 : retirer une card ne retire RIEN du RAG — verser au RAG est
    un geste à part, que « Mon RAG » défait. La confirmation le DIT et DEMANDE (seconde case,
    décochée) : l'aperçu du retrait nomme les documents du RAG du compte tirés de ce qui part — la
    card versée par « Ajouter au RAG », un fichier libéré versé pour lui-même, le texte gardé par
    « Garder aussi dans mon RAG » —, et « Retirer du RAG » les retire, page ou assistant."""

    def setUp(self):
        from wama.common.memory.index import add_document_text_to_rag, add_to_rag, kept_text_origin
        from wama.common.utils.media_paths import app_media_dir
        self.user = get_user_model().objects.create_user('rag_asked', password='x')
        self.synthesis, self.rel, _path = _owned_output(self.user, 'rag_out.wav')
        notes = f"{app_media_dir('synthesizer', self.user.id, 'input')}/rag_notes.txt"
        self.notes = Path(settings.MEDIA_ROOT) / notes
        self.notes.parent.mkdir(parents=True, exist_ok=True)
        self.notes.write_text('le protocole des essais, gardé au RAG', encoding='utf-8')
        self.synthesis.text_file.name = notes
        self.synthesis.save(update_fields=['text_file'])
        self.item = f'synthesizer:{self.synthesis.pk}'
        add_to_rag(self.user, 'le texte de la synthèse', source_ref=self.item, source_id=self.item)
        self.file = f'file:{self.user.pk}:rag_out'
        add_to_rag(self.user, 'la sortie versée pour elle-même', source_ref=self.rel,
                   source_id=self.file)
        # Le texte gardé au dépôt, avec l'origine que le dépôt écrit (la card et son fichier).
        self.kept = add_document_text_to_rag(self.user, str(self.notes), 'rag_notes.txt',
                                             origin=kept_text_origin(self.synthesis, notes))
        add_to_rag(self.user, 'un autre document, sans lien', source_ref='ailleurs')

    def _kept_id(self):
        from wama.common.models import RagDocument
        return RagDocument.objects.get(user=self.user, source_ref='rag_notes.txt').source_id

    def test_the_preview_names_the_rag_documents_drawn_from_what_goes(self):
        self.client.force_login(self.user)
        found = self.client.get(reverse('common:api_released_files_preview'),
                                {'surface': 'synthesizer', 'nature': 'element',
                                 'pk': self.synthesis.pk}).json()
        self.assertEqual({self.item, self.file, self._kept_id()},
                         {d['source_id'] for d in found['rag']}, found)
        self.assertIn('rag_out.wav', {d['name'] for d in found['rag']}, 'a file is named by its name')

    def test_only_the_accounts_own_documents_are_offered(self):
        from wama.common.memory.index import rag_documents_from
        other = get_user_model().objects.create_user('rag_other', password='x')
        self.assertEqual([], rag_documents_from(other, [self.synthesis],
                                                released_files.freed_by([self.synthesis])))

    def test_removing_the_card_leaves_the_rag_and_the_second_box_takes_them_out(self):
        from wama.common.models import RagDocument
        ids = {self.item, self.file, self._kept_id()}
        release_card_file(self.synthesis, 'audio_output')
        self.synthesis.delete()
        self.assertEqual(ids, set(RagDocument.objects.filter(user=self.user, source_id__in=ids)
                                  .values_list('source_id', flat=True)),
                         'a removal alone takes nothing out of the RAG')
        self.client.force_login(self.user)
        done = self.client.post(reverse('common:rag_retirer'),
                                {'source_id': sorted(ids) + ['file:0:never-there']}).json()
        self.assertGreaterEqual(done['retires'], 3, 'fragments')
        self.assertEqual(3, done['documents'], 'the DOCUMENTS removed, what the page says')
        self.assertFalse(RagDocument.objects.filter(user=self.user, source_id__in=ids).exists())
        self.assertTrue(RagDocument.objects.filter(user=self.user, source_ref='ailleurs').exists(),
                        'nothing else leaves')

    def test_the_assistant_previews_and_removes_like_the_page(self):
        from unittest import mock

        from wama import tool_api
        from wama.common.models import RagDocument
        with mock.patch('wama.accounts.permissions.accessible', return_value=True):
            preview = tool_api.preview_freed_files(self.user, 'synthesizer', pk=self.synthesis.pk)
        self.assertEqual({self.item, self.file, self._kept_id()},
                         {d['source_id'] for d in preview['rag']}, preview)
        done = tool_api.remove_from_rag(self.user, [self.item])
        self.assertEqual(1, done.get('removed'), done)
        self.assertFalse(RagDocument.objects.filter(user=self.user, source_id=self.item).exists())
        self.assertIn('error', tool_api.remove_from_rag(self.user, []))

    def test_a_shared_document_says_with_whom_before_it_is_removed(self):
        """Remarque du concile du 2026-12-25, retenue par Fabien : cocher « retirer aussi » retire le
        document à ceux qui le reçoivent — la confirmation le DIT (`shared`), « Mon RAG » aussi."""
        from wama.common.models import RagDocument
        RagDocument.objects.filter(user=self.user, source_id=self.item).update(
            visibility=RagDocument.VIS_PUBLIC)
        self.client.force_login(self.user)
        found = self.client.get(reverse('common:api_released_files_preview'),
                                {'surface': 'synthesizer', 'nature': 'element',
                                 'pk': self.synthesis.pk}).json()['rag']
        shared = {d['source_id']: d['shared'] for d in found}
        self.assertTrue(shared[self.item], found)
        self.assertEqual('', shared[self.file], 'a private document says nothing')
        page = self.client.get(reverse('common:rag')).content.decode()
        self.assertIn(f'data-shared="{shared[self.item]}"', page, 'the row the confirmation reads')

    def test_a_file_deletion_reads_the_rag_documents_of_the_file_or_of_the_folder(self):
        """Q2 (2026-12-25) : le gestionnaire de fichiers et la médiathèque posent la même question
        que la confirmation d'une card — la lecture est la même (`rag_documents_from`, sans élément)."""
        self.client.force_login(self.user)
        url = reverse('common:api_rag_from_files')
        notes = self.notes.relative_to(settings.MEDIA_ROOT).as_posix()
        one = self.client.get(url, {'path': notes}).json()['rag']
        self.assertEqual({self._kept_id()}, {d['source_id'] for d in one}, 'the text kept from it')
        out = self.client.get(url, {'path': self.rel}).json()['rag']
        self.assertEqual({self.file}, {d['source_id'] for d in out}, 'the file added for itself')
        folder = self.client.get(url, {'path': Path(notes).parent.as_posix(), 'folder': '1'}).json()
        self.assertEqual({self._kept_id()}, {d['source_id'] for d in folder['rag']})
        self.assertEqual([], self.client.get(url, {'path': '../' + notes}).json()['rag'])
        other = get_user_model().objects.create_user('rag_from_files_other', password='x')
        self.client.force_login(other)
        self.assertEqual([], self.client.get(url, {'path': notes}).json()['rag'],
                         "someone else's documents are never offered")

    def test_the_reading_never_walks_another_accounts_files(self):
        """La garde est celle du gestionnaire (`is_path_allowed`), celle des suppressions que la
        lecture précède : un chemin d'un autre compte, ou la racine des médias, n'est jamais relu
        (l'extraction du texte gardé s'y ferait sinon, et servirait d'oracle)."""
        from unittest import mock

        from wama.common.memory import index
        other = get_user_model().objects.create_user('rag_walker', password='x')
        self.client.force_login(other)
        notes = self.notes.relative_to(settings.MEDIA_ROOT).as_posix()
        url = reverse('common:api_rag_from_files')
        with mock.patch.object(index, 'rag_documents_from', wraps=index.rag_documents_from) as read:
            for query in ({'path': notes}, {'path': f'users/{self.user.pk}', 'folder': '1'},
                          {'path': 'users', 'folder': '1'}, {'path': '/' + notes}):
                self.assertEqual([], self.client.get(url, query).json()['rag'], query)
        self.assertEqual([[]] * 4, [c.args[2] for c in read.call_args_list],
                         'no path of another account reaches the reading')

    def test_a_file_added_for_itself_that_moves_is_not_said_gone(self):
        """Filiation, marche ② (2026-12-26) : le lien d'un fichier versé au RAG SUIT le fichier
        (`file_references.repoint`) ; « Mon RAG » le lit à sa nouvelle adresse au lieu de le dire
        « source disparue ». Un document sans lien lit toujours l'adresse de son dépôt."""
        from wama.common.memory.index import add_to_rag, list_rag
        from wama.common.utils.file_references import repoint
        source_id = f'file:{self.user.pk}:moving'
        add_to_rag(self.user, 'un fichier versé pour lui-même, puis renommé', source_ref=self.rel,
                   source_id=source_id, origin={'path': self.rel, 'gesture': 'rag.file'})
        moved = self.rel.replace('rag_out.wav', 'rag_out_renamed.wav')
        (Path(settings.MEDIA_ROOT) / self.rel).rename(Path(settings.MEDIA_ROOT) / moved)

        def gone():
            return {d['source_id']: d['source_gone'] for d in list_rag(self.user)}
        self.assertTrue(gone()[source_id], 'before the link follows, the deposit path leads nowhere')
        repoint(self.rel, moved)
        self.assertFalse(gone()[source_id], 'the link followed the file')
        self.assertTrue(gone()[self.file], 'a document without a link reads its deposit path')

    def test_a_file_of_a_connected_folder_is_marked_only_when_it_is_gone(self):
        """Un fichier d'un dossier connecté est versé sous son adresse `mounts/<id>/…`
        (`add_file_to_rag`) : il se lit LÀ (`source_disk_path`), pas sous les médias. Disparu quand
        le fichier n'y est plus ou que le dossier connecté est retiré ; jamais marqué quand le dossier
        ne répond pas."""
        from unittest import mock

        from wama.common.memory.index import add_to_rag, list_rag
        from wama.filemanager.models import MountedFolder
        root = Path(settings.MEDIA_ROOT) / 'mount_probe' / str(self.user.pk)
        root.mkdir(parents=True, exist_ok=True)
        (root / 'cours.txt').write_text('le cours', encoding='utf-8')
        mount = MountedFolder.objects.create(user=self.user, name='NAS', local_path=str(root))
        source_id = f'file:{self.user.pk}:mounted'
        add_to_rag(self.user, 'le cours du dossier connecté', source_ref=f'mounts/{mount.id}/cours.txt',
                   source_id=source_id)

        def gone():
            return {d['source_id']: d['source_gone'] for d in list_rag(self.user)}[source_id]
        self.assertFalse(gone(), 'the file is there, in its connected folder')
        # La confirmation d'une suppression ne lit rien d'un dossier connecté : le gestionnaire n'y
        # supprime ni un fichier ni un dossier (`api_delete`, `api_delete_all` : sous les médias seuls).
        self.client.force_login(self.user)

        def asked(**query):
            return [d['source_id'] for d in
                    self.client.get(reverse('common:api_rag_from_files'), query).json()['rag']]
        self.assertEqual([], asked(path=f'mounts/{mount.id}//cours.txt'))
        self.assertEqual([], asked(path=f'mounts/{mount.id}', folder='1'))
        MountedFolder.objects.filter(pk=mount.pk).update(local_path=str(root / 'unplugged'))
        (root / 'cours.txt').unlink()
        self.assertFalse(gone(), 'a folder that does not answer has lost nothing we know of')
        # Un DISTANT tombé (WSL redémarré) laisse son point de montage, VIDE : lisible, mais plus
        # monté (`remote_mounts.is_mounted`, la règle d'`ensure_mounted`).
        MountedFolder.objects.filter(pk=mount.pk).update(local_path=str(root),
                                                         remote_config={'type': 'sftp'})
        with mock.patch('sys.platform', 'linux'):
            self.assertFalse(gone(), 'an empty mount point left by a fallen remote has lost nothing')
        MountedFolder.objects.filter(pk=mount.pk).update(remote_config={})
        self.assertTrue(gone(), 'the file left its connected folder')
        (root / 'cours.txt').write_text('le cours', encoding='utf-8')
        mount.delete()
        self.assertTrue(gone(), 'the connected folder was removed')

    def test_a_document_offered_to_a_person_says_so_before_it_is_removed(self):
        """Une proposition encore sans réponse compte comme un partage (`sharing.persons_of`) : le
        retrait du document la clôt aussi (`close_all`), la confirmation le dit."""
        from wama.common.models import ObjectGrant, RagDocument
        from wama.common.memory.index import rag_documents_from
        other = get_user_model().objects.create_user('rag_offered', password='x')
        document = RagDocument.objects.get(user=self.user, source_id=self.item)
        ObjectGrant.objects.create(object_type=RagDocument._meta.label, object_id=document.pk,
                                   beneficiary=other, level=ObjectGrant.LEVEL_READ,
                                   state=ObjectGrant.STATE_OFFERED, offered=True,
                                   granted_by=self.user)
        shared = {d['source_id']: d['shared'] for d in rag_documents_from(self.user, [self.synthesis])}
        self.assertEqual('1 personne', shared[self.item])

    def test_the_assistant_deleting_a_file_names_what_stays_in_the_rag(self):
        from wama import tool_api
        from wama.common.models import RagDocument
        notes = self.notes.relative_to(settings.MEDIA_ROOT).as_posix()
        self.synthesis.text_file.name = ''
        self.synthesis.save(update_fields=['text_file'])     # plus aucune card ne l'utilise
        done = tool_api.manage_user_file(self.user, 'delete', path=notes)
        self.assertTrue(done.get('done'), done)
        self.assertFalse(self.notes.exists())
        self.assertEqual({self._kept_id()}, {d['source_id'] for d in done.get('rag', [])}, done)
        self.assertTrue(RagDocument.objects.filter(source_id=self._kept_id()).exists(),
                        'deleting the file takes nothing out of the RAG')

    def test_my_rag_marks_a_document_whose_source_is_gone_and_keeps_it(self):
        """Q3 (2026-12-25) : « Mon RAG » marque « source disparue » l'élément ou le fichier
        supprimé ; le document reste — « Retirer » est à côté. Depuis la filiation (2026-12-26), le
        texte gardé au dépôt a sa source, la card : il est marqué quand elle est partie (il ne l'était
        jamais, faute de lien). Un texte sans élément (saisi, téléversé) ne l'est jamais."""
        from wama import tool_api
        from wama.common.memory.index import list_rag
        before = {d['source_id']: d['source_gone'] for d in list_rag(self.user)}
        self.assertFalse(any(before.values()), before)
        release_card_file(self.synthesis, 'audio_output')
        self.synthesis.delete()
        Path(settings.MEDIA_ROOT, self.rel).unlink()
        after = {d['source_id']: d['source_gone'] for d in list_rag(self.user)}
        self.assertEqual({self.item: True, self.file: True, self._kept_id(): True},
                         {k: after[k] for k in (self.item, self.file, self._kept_id())})
        self.assertFalse(any(v for k, v in after.items()
                             if k not in (self.item, self.file, self._kept_id())))
        self.client.force_login(self.user)
        page = self.client.get(reverse('common:rag')).content.decode()
        self.assertEqual(3, page.count('rag-source-gone'), 'three rows marked')
        rows = {r['source_id']: r['source_gone'] for r in tool_api.list_my_rag(self.user)['documents']}
        self.assertTrue(rows[self.item] and rows[self.file] and rows[self._kept_id()])

    def test_a_document_drawn_from_something_else_too_says_so_and_is_not_gone(self):
        """Le même texte TÉLÉVERSÉ à part sur « Mon RAG » : le document garde une seconde origine
        (la filiation, 2026-12-26). La confirmation le dit (`others`) ; la card partie, il n'est pas
        « source disparue »."""
        from wama.common.memory.index import add_document_text_to_rag, list_rag, rag_documents_from
        add_document_text_to_rag(self.user, str(self.notes), 'rag_notes.txt',
                                 origin={'gesture': 'rag.upload'})
        rows = {d['source_id']: d['others']
                for d in rag_documents_from(self.user, [self.synthesis],
                                            released_files.freed_by([self.synthesis]))}
        self.assertEqual({self.item: 0, self.file: 0, self._kept_id(): 1}, rows)
        release_card_file(self.synthesis, 'audio_output')
        self.synthesis.delete()
        after = {d['source_id']: d['source_gone'] for d in list_rag(self.user)}
        self.assertEqual((True, False), (after[self.item], after[self._kept_id()]))


class RemovalWithoutAQueueTest(TestCase):
    """The apps of the Lab removed their sessions on their own : a bare question, the files erased —
    even those a duplicated session still used, for a camera (2026-12-27). Every app of that world, by its
    declaration (`journal`), now answers the common window and frees its files."""

    def setUp(self):
        self.user = get_user_model().objects.create_superuser('lab_removal', password='x')
        self.client.force_login(self.user)

    def _apps(self):
        from wama.common.app_registry import app_world
        from wama.common.services import journal
        return [(s.app, s.model) for s in journal.sources() if app_world(s.app) == 'lab']

    def _session(self, app, model, files=None):
        """A session whose every file field — its own and those of the rows it takes along — is filled ;
        `files` : the files of another one (a duplicate shares them)."""
        from django.db.models import FileField

        from wama.common.utils.media_paths import app_media_dir
        session, held, n = model.objects.create(user=self.user), [], 0
        holders = [session] + [rel.related_model(**{rel.field.name: session}) for rel in model._meta.related_objects
                               if rel.one_to_many and any(isinstance(f, FileField)
                                                          for f in rel.related_model._meta.concrete_fields)]
        for holder in holders:
            for field in holder._meta.concrete_fields:
                if isinstance(field, FileField):
                    rel_path = files[n] if files else f'{app_media_dir(app, self.user.pk, "input")}/{session.pk}_{n}.mp4'
                    path = Path(settings.MEDIA_ROOT) / rel_path
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'video')
                    setattr(holder, field.name, rel_path)
                    held, n = held + [rel_path], n + 1
            holder.save()
        return session, holders[1:], held

    def _preview(self, app, pk):
        return self.client.get(reverse('common:api_released_files_preview'), {'surface': app, 'pk': str(pk)})

    def test_a_session_frees_its_files_and_leaves_those_a_duplicate_uses(self):
        self.assertGreaterEqual(len(self._apps()), 2, 'the Lab is measured')
        for app, model in self._apps():
            with self.subTest(app=app):
                session, _parts, files = self._session(app, model)
                twin = self._session(app, model, files)[0]
                self.assertEqual([], self._preview(app, session.pk).json()['files'], 'the duplicate uses them')
                for target, freed in ((session, []), (twin, sorted(files))):
                    self.assertEqual(freed, [f['path'] for f in self._preview(app, target.pk).json()['files']])
                    with self.assertNoLogs('wama', level='WARNING'):
                        said = self.client.post(reverse(f'wama_lab:{app}:delete_session', args=[target.pk]))
                    self.assertTrue(said.json()['success'])
                    self.assertFalse(model.objects.filter(pk=target.pk).exists())
                    self.assertEqual(freed, sorted(ReleasedFile.objects.filter(path__in=files)
                                                   .values_list('path', flat=True)))
                    self.assertTrue(all((Path(settings.MEDIA_ROOT) / f).exists() for f in files), 'never erased')

    def test_a_session_erased_by_any_path_takes_its_traces_along(self):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        for app, model in self._apps():
            with self.subTest(app=app):
                (session, *_rest), (source, *_more) = self._session(app, model), self._session(app, model)
                lineage.record(session, relation=LineageLink.RELATION_COPY, source=source, user=self.user)
                links = LineageLink.objects.filter(derived_app=app, derived_object_id=session.pk)
                self.assertEqual(1, links.count())
                model.objects.filter(pk=session.pk).delete()
                self.assertEqual(0, links.count())

    def test_a_part_removed_alone_leaves_the_file_a_duplicate_uses(self):
        """The camera of a session : its deletion erased the video of the duplicated session."""
        from wama_lab.cam_analyzer.models import AnalysisSession
        session, (camera,), files = self._session('cam_analyzer', AnalysisSession)
        _twin, (other,), _same = self._session('cam_analyzer', AnalysisSession, files)
        for part, freed in ((camera, 0), (other, 1)):
            self.client.post(reverse('wama_lab:cam_analyzer:delete_camera', args=[part.pk]))
            self.assertEqual(freed, ReleasedFile.objects.filter(path__in=files).count())
            self.assertTrue((Path(settings.MEDIA_ROOT) / files[0]).exists())

    def test_someone_elses_session_is_never_read(self):
        app, model = self._apps()[0]
        session = model.objects.create(user=get_user_model().objects.create_user('lab_other', password='x'))
        self.assertEqual(404, self._preview(app, session.pk).status_code)


#: Le minimum de page pour exécuter `wama-app-base.js` dans V8 : `fetch` répond `status`, les
#: confirmations et les toasts (`document.body.appendChild`) sont relevés.
_PAGE_STUB = """
var toasts = [], urls = [], confirms = [], status = 200, answer = {rag: [], documents: 0};
function el() { return {style: {}, classList: {add: function(){}, remove: function(){}},
  addEventListener: function(){}, appendChild: function(){}, remove: function(){},
  setAttribute: function(){}, querySelector: function(){ return null; }}; }
var window = {confirm: function (t) { confirms.push(t); return true; }};
var document = {readyState: 'complete', addEventListener: function(){},
  querySelector: function(){ return null; }, querySelectorAll: function(){ return []; },
  createElement: el, cookie: 'csrftoken=x', documentElement: {},
  body: {appendChild: function (e) { toasts.push(e); }}, visibilityState: 'visible'};
var navigator = {}; var localStorage = {getItem: function(){ return null; }, setItem: function(){}};
function fetch(url) {
  urls.push(url);
  return Promise.resolve({ok: status < 400, status: status,
                          json: function () { return Promise.resolve(answer); }});
}
window.fetch = fetch;
function setTimeout() {} function clearTimeout() {}
function URLSearchParams() { this.p = []; }
URLSearchParams.prototype.append = function (k, v) { this.p.push([k, v]); };
URLSearchParams.prototype.has = function (k) { return this.p.some(function (e) { return e[0] === k; }); };
URLSearchParams.prototype.toString = function () {
  return this.p.map(function (e) { return encodeURIComponent(e[0]) + '=' + encodeURIComponent(e[1]); }).join('&'); };
function FormData() { this.append = function () {}; }
"""


class RemovalAsksAboutTheRagInThePageTest(SimpleTestCase):
    """La moitié PAGE d'une suppression hors d'une file (`WAMA_MEMORY §7ter`, D6 ; 2026-12-27) :
    `WamaApp.confirmRemoval` lit ce que le geste emporte ou laisse (un chemin, un dossier, un asset, une
    session du Lab), pose la fenêtre de la file (`WamaQueueActions.askRemoval`) quand il y a quelque chose
    à dire, et retombe sur la question simple sinon ; `removeFromRag` dit ce que la route a RETIRÉ, et dit
    un refus au lieu d'annoncer un succès. Le JS SERVI, dans V8 ; une promesse se règle entre deux `eval`."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(_PAGE_STUB + (Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-app-base.js')
                     .read_text(encoding='utf-8'))
        self.v8.eval('var app = window.WamaApp; var out = {};')

    def _settle(self):
        self.v8.eval('1')
        self.v8.eval('1')

    def _json(self, expr):
        import json
        return json.loads(self.v8.eval(f'JSON.stringify({expr})'))

    def test_the_question_reads_what_leaves_and_falls_back_to_the_plain_one(self):
        self.v8.eval("app.confirmRemoval('a', {paths: ['users/1/temp/a.txt'], folder: true});"
                     "app.confirmRemoval('b', {asset: 7});"
                     "app.confirmRemoval('c', {surface: 'cam_analyzer', pk: 'u-1'});"
                     "app.confirmRemoval('d', {}).then(function (a) { out.answer = a; });")
        for _ in range(3):
            self._settle()
        self.assertEqual(['/common/api/rag/from-files/?path=users%2F1%2Ftemp%2Fa.txt&folder=1',
                          '/common/api/rag/from-files/?asset=7',
                          '/common/api/released-files/preview/?surface=cam_analyzer&pk=u-1'], self._json('urls'))
        self.assertEqual({'ok': True, 'files': [], 'rag': [], 'drawn': False}, self._json('out.answer'))
        self.assertEqual({'a', 'b', 'c', 'd'}, set(self._json('confirms')), 'nothing to say: the plain question')

    def _asked(self, answer, status=200, reply='{ok: true, option: true, extras: {drawn: true, rag: true}}'):
        """What the window says when the server answers `answer`, and what it settles afterwards."""
        self.v8.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/queue-actions.js')
                     .read_text(encoding='utf-8'))
        self.v8.eval(f"var WamaQueueActions = window.WamaQueueActions; var WamaApp = window.WamaApp;"
                     f"answer = {answer}; status = {status}; urls.length = 0; confirms.length = 0;"
                     f"var shown = null, said = []; app.ask = function (o) {{ shown = o; return Promise.resolve({reply}); }};"
                     f"app.toast = function (m) {{ said.push(m); }}; app.removeFromRag = function (r) {{ out.rag = r; "
                     f"return Promise.resolve(); }};"
                     f"app.confirmRemoval('Supprimer ?', {{asset: 7}}).then(function (a) {{ out.answer = a; }});")
        for _ in range(5):
            self._settle()
        return self._json('{shown: shown, answer: out.answer, said: said, confirms: confirms}')

    def test_what_was_drawn_from_it_is_offered_and_the_answer_is_settled_after(self):
        seen = self._asked("{rag: [{source_id: 'f', name: 'a.txt'}], drawn: ['Composer #3'], shared: {}}")
        self.assertEqual([['drawn', False], ['rag', False]],
                         [[e['key'], e['checked']] for e in seen['shown']['extras']])
        self.assertEqual((True, True), (seen['answer']['ok'], seen['answer']['drawn']))
        self.v8.eval("app.settleRemoval(out.answer, {drawn: {removed: [], message: 'aussi retiré'}});")
        for _ in range(4):
            self._settle()
        self.assertEqual(['f'], self._json('out.rag.map(function (d) { return d.source_id; })'))
        self.assertIn('aussi retiré', self._json('said'))

    def test_a_shared_asset_is_said_ceded_and_a_refusal_posts_nothing(self):
        seen = self._asked("{shared: {text: 'Il est partagé.', refused: ''}}")
        self.assertEqual('Il est partagé.', seen['shown']['text'])
        self.assertIn('dessaisir', seen['shown']['okLabel'])
        self.v8.eval("app.settleRemoval(out.answer, {relinquished: true, message: 'proposé à bob'});")
        self._settle()
        self.assertIn('proposé à bob', self._json('said'))
        self.v8.eval('out.answer = null;')
        seen = self._asked("{shared: {text: 'x', refused: 'il contient une voix'}}")
        self.assertEqual((None, False), (seen['shown'], seen['answer']['ok']))
        self.assertIn('il contient une voix', seen['said'][0])

    def test_a_reading_that_failed_is_said(self):
        self.assertIn('n’a pas pu lire', self._asked('{}', status=500)['shown']['text'])

    def test_the_box_says_a_document_that_comes_from_elsewhere_too(self):
        """`others` (la filiation, 2026-12-26) : le document ne vient pas que de ce qui part."""
        details = self._json("app.ragRemovalExtras([{name: 'a.txt', shared: '', others: 0},"
                             " {name: 'b.txt', shared: '', others: 1},"
                             " {name: 'c.txt', shared: 'LESCOT', others: 2}])[0].details")
        self.assertEqual(['a.txt', 'b.txt — il vient aussi d’une autre source',
                          'c.txt (partagé : LESCOT) — il vient aussi de 2 autres sources'], details)

    def _remove(self):
        self.v8.eval("app.removeFromRag([{source_id: 'a'}, {source_id: 'b'}]);")
        self._settle()
        return self._json('toasts.map(function (e) { return e.textContent; })')[-1]

    def test_the_removal_says_what_the_route_removed(self):
        self.v8.eval("answer = {retires: 7, documents: 1};")      # fragments, then documents
        self.assertIn('1 document(s) retiré(s)', self._remove())

    def test_a_refused_or_empty_removal_is_said_not_announced_as_done(self):
        self.v8.eval("status = 500;")
        self.assertIn('pas été retirés', self._remove())
        self.v8.eval("status = 200; answer = {retires: 0, documents: 0};")
        said = self._remove()
        self.assertIn('pas été retirés', said)
        self.assertNotIn('retiré(s)', said)


class CardMenuLibraryRemovalAsksAboutTheRagTest(SimpleTestCase):
    """« Retirer de la médiathèque » from a card's « … » menu (`wama-card-menu.js`) asked with a bare
    `confirm`: the RAG question of D6 (`WAMA_MEMORY §7ter`, Q2) was not asked there (2026-12-25). It
    now goes through `WamaApp.confirmRemoval` with the asset already shelved, posts the removal only
    when the answer is yes, and takes out of the RAG what the ticked box named. The served JS, in V8."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(_PAGE_STUB + """
            window.addEventListener = function () {};
            var asked = [], removed = [], say = 'yes';
            var WamaApp = window.WamaApp = {toast: function () {},
              confirmRemoval: function (text, what) { asked.push(what);
                return Promise.resolve({ok: say === 'yes', drawn: true, rag: [{source_id: 'file:1:abc'}]}); },
              settleRemoval: function (a, data) { removed.push([a.rag, data.success]); }};
            var sent = []; FormData = function () { this.append = function (k, v) { sent.push([k, v]); }; };
            answer = {success: true, in_library: {audio_music: {asset_id: 9, name: 'chant.wav'}},
                      candidates: [], choices: {}, labels: {}};
        """ + (Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-card-menu.js').read_text(encoding='utf-8'))

    def _remove_shelved(self, say):
        import json
        self.v8.eval(f"say = '{say}'; urls.length = 0;"
                     "var entry = window.WamaCardMenu.entreesPourElement({surface: 'composer', pk: 4}, 'x')"
                     "  .filter(function (e) { return e.charger; })[0];"
                     "entry.charger().then(function (items) { items[0].agir(); });")
        for _ in range(4):                                  # one promise settles per `eval`
            self.v8.eval('1')
        return json.loads(self.v8.eval('JSON.stringify({asked: asked, removed: removed, urls: urls, sent: sent})'))

    def test_the_shelved_asset_is_asked_about_its_rag_documents_then_removed(self):
        seen = self._remove_shelved('yes')
        self.assertEqual([{'asset': 9}], seen['asked'], 'the question reads the asset that leaves')
        self.assertEqual(['/media-library/api/export/composer/4/'] * 2, seen['urls'], 'read, then removed')
        self.assertEqual([[[{'source_id': 'file:1:abc'}], True]], seen['removed'], 'settled after the removal')
        self.assertIn(['drawn', '1'], seen['sent'], 'the ticked box goes with the request')

    def test_a_no_removes_nothing(self):
        seen = self._remove_shelved('no')
        self.assertEqual(['/media-library/api/export/composer/4/'], seen['urls'], 'nothing posted')
        self.assertEqual([], seen['removed'])


class UnusedListTest(TestCase):
    """L'onglet « Inutilisés » de la médiathèque (2026-10-01) : TOUS les fichiers libérés, avec taille
    et ancienneté, sans les marquer annoncés ; un fichier repris par une card n'y figure plus."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('unused_list', password='x')

    def _release(self, name):
        synthesis, rel, path = _owned_output(self.user, name)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        return rel, path

    def test_the_list_gives_size_and_age_and_announces_nothing(self):
        rel, path = self._release('kept.wav')
        listed = released_files.list_unused(self.user)
        self.assertEqual([rel], [f['path'] for f in listed['files']])
        self.assertEqual(path.stat().st_size, listed['files'][0]['size'])
        self.assertEqual(path.stat().st_size, listed['total_size'])
        self.assertEqual(0, listed['files'][0]['unused_days'])
        self.assertEqual([rel], [f['path'] for f in released_files.take_unannounced(self.user)],
                         'lire la liste ne vaut pas annonce')

    def test_the_origin_reads_as_an_app_and_a_role(self):
        """L'origine affichée est LISIBLE (app · rôle du fichier), jamais la clé technique ; une
        origine illisible se rend telle quelle plutôt que de lever."""
        self.assertEqual('fichier de lot',
                         released_files.origin_label('composer.ComposerBatch#1 · batch_file').split(' · ')[1])
        self.assertTrue(released_files.origin_label('synthesizer.VoiceSynthesis#3 · audio_output')
                        .endswith(' · sortie'))
        self.assertTrue(released_files.origin_label('converter.ConversionJob#9 · input_file')
                        .endswith(' · entrée'))
        self.assertEqual('n’importe quoi', released_files.origin_label('n’importe quoi'))

    def test_a_file_taken_back_leaves_the_list(self):
        rel, _ = self._release('taken.wav')
        again = VoiceSynthesis.objects.create(user=self.user, text_file='t.txt')
        again.audio_output.name = rel
        again.save(update_fields=['audio_output'])
        self.assertEqual([], released_files.list_unused(self.user)['files'])

    def test_the_usage_of_a_whole_list_is_read_at_once(self):
        """D39 (2026-12-26) : l'usage se lisait fichier par fichier — 459 requêtes chacun, l'onglet d'un
        compte qui en portait 700 ne se chargeait plus. Trois fichiers de plus : aucune requête de plus."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        kept = [self._release('one.wav')[0]]
        with CaptureQueriesContext(connection) as one:
            released_files.list_unused(self.user)
        kept += [self._release(f'more_{i}.wav')[0] for i in range(3)]
        with CaptureQueriesContext(connection) as four:
            listed = released_files.list_unused(self.user)
        self.assertEqual(sorted(kept), sorted(f['path'] for f in listed['files']))
        self.assertEqual(len(one), len(four), 'the number of queries follows the number of files')

    def test_many_are_deleted_by_packets_and_the_reused_one_is_kept(self):
        """2026-12-27 : `delete_released` relisait tout le dépôt pour CHAQUE fichier. Un paquet se
        vérifie d'un coup, juste avant de partir ; un fichier repris entre-temps reste, dans n'importe
        quel paquet."""
        from unittest import mock

        from wama.common.utils import file_references

        def checks(n, prefix):
            names = [self._release(f'{prefix}_{i}.wav') for i in range(n)]
            with mock.patch.object(file_references, 'referenced_outside',
                                   wraps=file_references.referenced_outside) as read:
                done = released_files.delete_released(self.user, paths=[rel for rel, _p in names])
            self.assertEqual(sorted(rel for rel, _p in names), sorted(done['deleted']))
            self.assertFalse(any(path.exists() for _rel, path in names))
            return read.call_count
        with mock.patch.object(released_files, 'DELETE_CHUNK', 3):
            self.assertEqual((1, 2), (checks(3, 'one'), checks(4, 'two')))
            files = [self._release(f'mixed_{i}.wav') for i in range(5)]
            reused, reused_path = files[4]
            again = VoiceSynthesis.objects.create(user=self.user, text_file='t.txt')
            VoiceSynthesis.objects.filter(pk=again.pk).update(audio_output=reused)
            done = released_files.delete_released(self.user, paths=[rel for rel, _p in files])
        self.assertEqual(([reused], 4), (done['kept'], len(done['deleted'])))
        self.assertTrue(reused_path.exists())
        self.assertFalse(ReleasedFile.objects.filter(user=self.user, path=reused).exists())

    def test_among_many_only_the_reused_and_the_lost_leave_the_list(self):
        reused, _ = self._release('reused.wav')
        lost, lost_path = self._release('lost.wav')
        kept, _ = self._release('still_unused.wav')
        again = VoiceSynthesis.objects.create(user=self.user, text_file='t.txt')
        again.audio_output.name = reused
        again.save(update_fields=['audio_output'])
        lost_path.unlink()
        self.assertEqual([kept], [f['path'] for f in released_files.list_unused(self.user)['files']])
        self.assertEqual([kept], list(ReleasedFile.objects.filter(user=self.user)
                                      .values_list('path', flat=True)), 'the two others are forgotten')

    def test_the_route_and_the_library_tab(self):
        rel, _ = self._release('routed.wav')
        self.client.force_login(self.user)
        data = self.client.get(reverse('common:api_released_files_all')).json()
        self.assertEqual([rel], [f['path'] for f in data['files']])
        other = get_user_model().objects.create_user('unused_other', password='x')
        self.client.force_login(other)
        self.assertEqual([], self.client.get(reverse('common:api_released_files_all')).json()['files'])


class FiniteRetentionForUnusedFilesTest(TestCase):
    """Rétention FINIE (décision de Fabien, 2026-10-01) : la durée choisie s'applique aussi aux
    fichiers gardés — annoncés avant leur terme, supprimés au terme s'il ne répond pas, la liste de
    ce qui est parti envoyée ensuite ; « Garder » leur redonne la durée. Jamais de suppression sans
    annonce préalable."""

    def setUp(self):
        from wama.accounts.models import UserProfile
        self.user = get_user_model().objects.create_user('finite_retention', password='x')
        profile, _ = UserProfile.objects.get_or_create(user=self.user)
        profile.media_retention_days = 10
        profile.save()
        synthesis, self.rel, self.path = _owned_output(self.user, 'kept_with_retention.wav')
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        self.now = timezone.now()

    def _at(self, days):
        return self.now + timedelta(days=days)

    def test_announced_before_the_term_then_deleted_and_reported(self):
        self.assertEqual(0, released_files.notify_long_unused(self._at(5)), 'trop tôt pour prévenir')
        self.assertEqual(1, released_files.notify_long_unused(self._at(8)))
        note = Notification.objects.get(recipient=self.user, kind='files_unused')
        self.assertIn('bientôt supprimé', note.title)
        self.assertIn('10 jours', note.body)
        self.assertEqual({'deleted': 1, 'users': 1}, released_files.purge_expired_released(self._at(11)))
        self.assertFalse(self.path.exists())
        gone = Notification.objects.get(recipient=self.user, kind='files_deleted')
        self.assertIn('kept_with_retention.wav', gone.body)

    def test_never_deleted_without_having_been_announced(self):
        self.assertEqual(0, released_files.purge_expired_released(self._at(30))['deleted'])
        self.assertTrue(self.path.exists())

    def test_keep_gives_the_whole_duration_again(self):
        released_files.notify_long_unused(self._at(8))
        row = ReleasedFile.objects.get(path=self.rel)
        self.assertEqual(1, released_files.renew_released(self.user, ids=[row.pk]))
        row.refresh_from_db()
        self.assertIsNone(row.notified_at, 'il sera annoncé de nouveau avant son prochain terme')
        self.assertEqual(0, released_files.purge_expired_released(self._at(11))['deleted'])
        self.assertTrue(self.path.exists())

    def test_the_list_says_when_it_will_go(self):
        listed = released_files.list_unused(self.user)
        self.assertEqual(10, listed['retention_days'])
        self.assertTrue(listed['files'][0]['deletes_on'])

    def test_infinite_retention_deletes_nothing(self):
        other = get_user_model().objects.create_user('infinite_retention', password='x')
        synthesis, _rel, path = _owned_output(other, 'kept_forever.wav')
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        released_files.notify_long_unused(self._at(400))
        released_files.purge_expired_released(self._at(800))
        self.assertTrue(path.exists())
        self.assertIsNone(released_files.list_unused(other)['retention_days'] or None)


class AnnounceRouteTest(TestCase):

    def test_the_page_reads_the_announcement_and_deletes_on_request(self):
        user = get_user_model().objects.create_user('announced', password='x')
        synthesis, rel, path = _owned_output(user)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        self.client.force_login(user)
        files = self.client.get(reverse('common:api_released_files')).json()['files']
        self.assertEqual([rel], [f['path'] for f in files])
        response = self.client.post(reverse('common:api_released_files_delete'),
                                    {'ids': [files[0]['id']]})
        self.assertEqual([rel], response.json()['deleted'])
        self.assertFalse(path.exists())


class AssistantToolsTest(TestCase):
    """L'assistant fait les mêmes gestes que la page (2026-12-15, `/api-outils`) : chaque outil lit
    ou poste LA vue — liste « Inutilisés », aperçu d'un retrait, supprimer / garder / renouveler."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('unused_tools', password='x')

    def _released(self, name):
        synthesis, rel, path = _owned_output(self.user, name)
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        return rel, path

    def test_the_tools_preview_list_and_delete_like_the_page(self):
        from wama import tool_api
        from unittest import mock
        synthesis, rel, path = _owned_output(self.user, 'tool_freed.wav')
        # Un verbe transverse qui vise une app passe sa garde : fermée au compte, l'aperçu est refusé.
        self.assertEqual('forbidden', tool_api.preview_freed_files(
            self.user, 'synthesizer', pk=synthesis.pk).get('error'))
        with mock.patch('wama.accounts.permissions.accessible', return_value=True):
            preview = tool_api.preview_freed_files(self.user, 'synthesizer', pk=synthesis.pk)
        self.assertIn('files', preview, preview)
        self.assertEqual([rel], [f['path'] for f in preview['files']])
        release_card_file(synthesis, 'audio_output')
        synthesis.delete()
        listed = tool_api.list_unused_files(self.user)
        self.assertEqual([rel], [f['path'] for f in listed['files']], listed)
        self.assertEqual([rel], [f['path'] for f in released_files.take_unannounced(self.user)],
                         'lire la liste ne vaut pas annonce')
        done = tool_api.manage_unused_files(self.user, 'delete', ids=[listed['files'][0]['id']])
        self.assertEqual({'deleted': [rel], 'kept': []}, done)
        self.assertFalse(path.exists())

    def test_keep_and_renew_go_through_their_routes(self):
        from wama import tool_api
        rel, path = self._released('tool_kept.wav')
        self.assertEqual({'kept': 1}, tool_api.manage_unused_files(self.user, 'keep', paths=[rel]))
        self.assertEqual([], released_files.take_unannounced(self.user))
        row = ReleasedFile.objects.get(path=rel)
        self.assertEqual({'renewed': 1}, tool_api.manage_unused_files(self.user, 'renew', ids=[row.pk]))
        self.assertTrue(path.exists())

    def test_only_deleting_waits_for_the_user_and_nothing_reaches_another_account(self):
        from wama import tool_api
        rel, path = self._released('tool_guarded.wav')
        self.assertTrue(tool_api.needs_approval('manage_unused_files', {'action': 'delete', 'ids': [1]}))
        self.assertFalse(tool_api.needs_approval('manage_unused_files', {'action': 'keep', 'ids': [1]}))
        other = get_user_model().objects.create_user('unused_tools_other', password='x')
        row = ReleasedFile.objects.get(path=rel)
        self.assertEqual({'deleted': [], 'kept': []},
                         tool_api.manage_unused_files(other, 'delete', ids=[row.pk]))
        self.assertTrue(path.exists())
        self.assertIn('error', tool_api.preview_freed_files(self.user, 'synthesizer'),
                      'une cible, et une seule')
        self.assertIn('error', tool_api.manage_unused_files(self.user, 'erase', ids=[row.pk]))
