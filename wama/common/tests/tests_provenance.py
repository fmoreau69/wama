"""PROVENANCE D'UNE ENTRÉE — le lien source ⟷ copie de travail.

Décision Fabien du 2026-09-07, motivée dans `MEDIA_STORAGE_TIERING §8.7`. Ces tests tiennent
les quatre invariants qui ont justifié la brique — chacun correspond à un geste demandé et
impossible jusqu'ici.
"""
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

User = get_user_model()


class ProvenanceMixin:
    def setUp(self):
        self.user = User.objects.create_user('prov_test', password='x')
        self.racine = Path(tempfile.mkdtemp())

    def _fichier(self, nom='wama_temoin_prov.txt', contenu=b'bonjour'):
        f = self.racine / nom
        f.write_bytes(contenu)
        return f

    def _element(self):
        """Un élément RÉEL porteur d'un FileField — le describer est le plus simple."""
        from wama.describer.models import Description
        return Description.objects.create(user=self.user, detected_type='text')


class EnregistrementTest(ProvenanceMixin, TestCase):

    def test_la_brique_de_COPIE_enregistre_seule_quand_elle_connait_l_element(self):
        """Le cœur du contrat : une app n'écrit JAMAIS sa provenance elle-même.

        Si `copy_into_app_input` cessait d'enregistrer, chaque app devrait le faire — et on
        retrouverait les graphies divergentes que ce dépôt ferme partout ailleurs.
        """
        from wama.common.utils.media_paths import copy_into_app_input
        from wama.common.utils.provenance import provenance_of

        elem = self._element()
        src = self._fichier()
        with override_settings(MEDIA_ROOT=str(self.racine)):
            copy_into_app_input(src, 'describer', self.user.id, 'input',
                                for_instance=elem, field='input_file')
        p = provenance_of(elem, 'input_file')
        self.assertIsNotNone(p, 'la copie n’a pas enregistré la provenance')
        self.assertEqual('temp', p.kind)
        self.assertEqual('wama_temoin_prov.txt', p.original_name)
        self.assertEqual(len(b'bonjour'), p.size)
        self.assertEqual(64, len(p.sha256), 'empreinte non calculée sur un petit fichier')

    def test_une_seule_provenance_par_entree_la_seconde_REMPLACE(self):
        """Elle décrit un ÉTAT (d'où vient l'entrée AUJOURD'HUI), pas un journal. Empiler
        rendrait l'index inverse ambigu — quelle ligne dit la vérité ?"""
        from wama.common.models import InputProvenance
        from wama.common.utils.provenance import record_import

        elem = self._element()
        record_import(elem, 'input_file', self._fichier('a.txt'))
        record_import(elem, 'input_file', self._fichier('b.txt'))
        lignes = InputProvenance.objects.filter(object_id=elem.pk, field='input_file')
        self.assertEqual(1, lignes.count())
        self.assertEqual('b.txt', lignes.first().original_name)

    def test_an_upload_that_replaces_an_entry_forgets_its_former_source(self):
        """Restes du 2026-12-25 : un téléversement n'a pas de source dans WAMA (D21) — la trace de
        l'entrée qu'il REMPLACE restait, et l'effacement « copies comprises » aurait emporté une
        card qui ne porte plus ce fichier (`share_removal.copies_by_others`). Seules les entrées
        des ports s'oubliaient ; la colonne voisine garde la sienne."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        from wama.common.utils.media_paths import ReceivedInput
        from wama.common.utils.provenance import provenance_of, record_import

        elem = self._element()
        record_import(elem, 'input_file', self._fichier('original.txt'))
        record_import(elem, 'output_file', self._fichier('voisine.txt'))
        upload = SimpleUploadedFile('nouveau.txt', b'remplace')
        with override_settings(MEDIA_ROOT=str(self.racine)):
            ReceivedInput('nouveau.txt', upload).assign(elem, 'input_file')
        self.assertIsNone(provenance_of(elem, 'input_file'), 'the replaced entry kept its source')
        self.assertIsNotNone(provenance_of(elem, 'output_file'), 'only the replaced field forgets')

    def test_deux_CHAMPS_du_meme_element_ont_chacun_leur_provenance(self):
        """L'avatarizer a un visage ET une voix : la clé porte le champ, sinon la seconde
        entrée écraserait la première."""
        from wama.common.models import InputProvenance
        from wama.common.utils.provenance import record_import

        elem = self._element()
        record_import(elem, 'input_file', self._fichier('visage.png'))
        record_import(elem, 'output_file', self._fichier('voix.wav'))
        self.assertEqual(2, InputProvenance.objects.filter(object_id=elem.pk).count())

    def test_un_echec_d_enregistrement_ne_fait_JAMAIS_echouer_l_import(self):
        """Règle de tête de module, même famille que « une copie `-o` qui échoue ne fait pas
        échouer le job » : perdre la trace est regrettable, perdre le fichier ne l'est pas."""
        from wama.common.utils.provenance import record_provenance

        class SansUtilisateur:                       # ni `user`, ni `pk` exploitable
            pk = None
            _meta = type('M', (), {'app_label': 'x'})()

        self.assertIsNone(record_provenance(SansUtilisateur(), 'f', kind='temp', ref='r'))


class IndexInverseTest(ProvenanceMixin, TestCase):
    """La question que le gestionnaire de fichiers n'a jamais pu poser : « qui référence ce
    fichier ? » C'est elle qui lève la seule objection restée debout contre le pointage
    (`§8.7` (a)) — non pas en interdisant la suppression, mais en la rendant INFORMÉE."""

    def test_on_retrouve_TOUTES_les_cards_qui_designent_une_source(self):
        from wama.common.utils.provenance import record_import, ref_for, referenced_by

        src = self._fichier('partagee.txt')
        a, b = self._element(), self._element()
        record_import(a, 'input_file', src)
        record_import(b, 'input_file', src)

        trouvees = referenced_by('temp', ref_for(src))
        self.assertEqual(2, len(trouvees))
        self.assertEqual({a.pk, b.pk}, {t.object_id for t in trouvees})

    def test_une_source_que_personne_ne_designe_rend_une_liste_VIDE(self):
        from wama.common.utils.provenance import referenced_by
        self.assertEqual([], referenced_by('temp', 'jamais/importe.txt'))

    def test_la_DEDUPLICATION_retrouve_une_copie_deja_faite_du_MEME_utilisateur(self):
        """« Même source, même copie » — le geste qu'`Envoyer vers` rend nécessaire : chaîner
        describer → imager → enhancer produit aujourd'hui TROIS copies des mêmes octets.

        ⚠ `same_source` RÉPOND, elle ne déduplique pas : réutiliser la copie appartient à
        l'appelant, parce qu'une card en cours de traitement ne doit pas voir son entrée
        partagée sous ses pieds.
        """
        from wama.common.utils.provenance import record_import, ref_for, same_source

        src = self._fichier('source_unique.txt')
        a = self._element()
        record_import(a, 'input_file', src)

        self.assertIsNotNone(same_source('temp', ref_for(src), self.user))
        autre = User.objects.create_user('prov_autre', password='x')
        self.assertIsNone(same_source('temp', ref_for(src), autre),
                          'la dédup ne doit JAMAIS traverser les utilisateurs')


class TheTracesOfRemovedCardsTest(ProvenanceMixin, TestCase):
    """The traces left by cards removed before 2026-12-26 (since, a card takes its own along) : they are
    counted, copied, then erased — the traces of the cards that exist never are (Fabien, 2026-12-27 :
    « dis-moi précisément ce qu'on efface »)."""

    def setUp(self):
        super().setUp()
        from wama.common.utils.provenance import record_import
        source = self._fichier('partagee.txt')
        self.alive, gone = self._element(), self._element()
        record_import(self.alive, 'input_file', source)
        record_import(gone, 'input_file', source)
        type(gone).objects.filter(pk=gone.pk)._raw_delete('default')     # removed, its trace left behind
        self.gone = gone.pk
        self.backup = self.racine / 'traces.json'

    def _traces(self):
        from wama.common.models import InputProvenance
        return set(InputProvenance.objects.values_list('object_id', flat=True))

    def _run(self, **options):
        from io import StringIO

        from django.core.management import call_command
        out = StringIO()
        call_command('complete_lineage', removed_cards=True, stdout=out, **options)
        return out.getvalue()

    def test_counting_erases_nothing(self):
        self.assertIn('1 trace(s) de cards retirées, sur 2', self._run())
        self.assertEqual({self.alive.pk, self.gone}, self._traces())

    def test_erasing_needs_a_copy_and_takes_only_the_removed_cards(self):
        import json

        from django.core import serializers
        from django.core.management.base import CommandError

        from wama.common.utils.file_references import usage
        from wama.common.utils.provenance import ref_for
        with self.assertRaises(CommandError):
            self._run(apply=True)
        from django.conf import settings
        inside = settings.BASE_DIR / 'traces_test_not_written.json'
        self.addCleanup(inside.unlink, missing_ok=True)     # the day the guard fails, nothing stays there
        with self.assertRaisesRegex(CommandError, 'hors du dépôt'):
            self._run(apply=True, backup=str(inside))
        self.assertEqual({self.alive.pk, self.gone}, self._traces(), 'no copy, nothing leaves')
        self._run(apply=True, backup=str(self.backup))
        self.assertEqual({self.alive.pk}, self._traces())
        [row] = json.loads(self.backup.read_text(encoding='utf-8'))
        self.assertEqual(self.gone, row['fields']['object_id'])
        for restored in serializers.deserialize('json', self.backup.read_text(encoding='utf-8')):
            restored.save()
        self.assertEqual({self.alive.pk, self.gone}, self._traces(), 'the copy puts them back')
        with self.assertRaises(CommandError):
            self._run(apply=True, backup=str(self.backup))
        self.assertEqual({self.alive.pk, self.gone}, self._traces(), 'never over an earlier copy')

    def test_a_trace_whose_model_is_not_installed_is_not_judged(self):
        from wama.common.models import InputProvenance
        InputProvenance.objects.filter(object_id=self.gone).update(app='app_not_here')
        self.assertIn('0 trace(s)', self._run())


class RegleDeReferenceTest(ProvenanceMixin, TestCase):

    def test_une_source_sous_MEDIA_ROOT_est_designee_par_son_chemin_RELATIF(self):
        """Les deux moitiés de la brique (`copy_into_app_input` et `record_import`) doivent
        calculer la MÊME adresse — deux règles divergentes et l'index inverse cesse de
        retrouver ses sources."""
        from wama.common.utils.provenance import ref_for

        src = self._fichier('dedans.txt')
        with override_settings(MEDIA_ROOT=str(self.racine)):
            self.assertEqual('dedans.txt', ref_for(src))

    def test_une_source_HORS_media_garde_son_chemin_brut(self):
        """Un montage vit hors `MEDIA_ROOT` : on le désigne tel quel plutôt que d'inventer."""
        from wama.common.utils.provenance import ref_for
        with override_settings(MEDIA_ROOT=str(self.racine / 'ailleurs')):
            chemin = self._fichier('dehors.txt')
            self.assertEqual(str(chemin), ref_for(chemin))

    def test_l_empreinte_n_est_PAS_calculee_au_dela_du_seuil(self):
        """Lire 8 Go depuis un montage SMB pour une trace coûterait plus qu'elle ne rapporte.
        Une empreinte vide veut dire « non calculée », jamais « fichier vide »."""
        from wama.common.utils.provenance import sha256_of

        src = self._fichier('gros.bin', b'x' * 5000)
        self.assertEqual('', sha256_of(src, limite=100))
        self.assertEqual(64, len(sha256_of(src, limite=10000)))


class AnAddressReachesTheCardThroughTheSasTest(ProvenanceMixin, TestCase):
    """2026-12-15 (Fabien : « oui pour la provenance ») — an address downloaded into the sas
    (`source_ingest.download_to_user` : the assistant's creators for a port that keeps no URL, the
    Studio's entry) is remembered by its sas file, and the card that DESIGNATES that file inherits it,
    by both designation sites : the deposit's reception (`ReceivedInput.record`) and the pointing
    rule (`reference_or_copy`). A sas file with no origin keeps its path, as before."""

    URL = 'https://example.org/a/song.mp3'

    def _downloaded(self):
        from unittest import mock

        from django.conf import settings

        def fake(url, mode, dest_dir):
            path = Path(dest_dir) / 'Mon_titre_abime.mp3'
            path.write_bytes(b'ID3 song')
            return str(path), 'Mon titre'
        from wama.common.utils.source_ingest import download_to_user
        with mock.patch('wama.common.utils.source_ingest._download', side_effect=fake):
            rel = download_to_user(self.user, f' {self.URL} ', 'audio')
        held = Path(settings.MEDIA_ROOT) / rel
        self.addCleanup(lambda: held.unlink(missing_ok=True))
        return rel, held

    def test_the_sas_file_remembers_its_address_and_the_media_title(self):
        from wama.common.utils.provenance import provenance_of
        from wama.filemanager.models import UserFile
        rel, _held = self._downloaded()
        row = provenance_of(UserFile.objects.get(file=rel), 'file')
        self.assertEqual(('url', self.URL, 'Mon titre.mp3'), (row.kind, row.ref, row.original_name))

    def test_a_card_designating_it_inherits_the_address_by_both_sites(self):
        from wama.common.utils.media_paths import designate, reference_or_copy
        from wama.common.utils.provenance import provenance_of
        rel, held = self._downloaded()
        received, pointed = self._element(), self._element()
        designate(rel, self.user, 'describer').record(received, 'input_file')
        reference_or_copy(held, 'describer', self.user.id, 'input', for_instance=pointed,
                          field='input_file', user=self.user)
        for card in (received, pointed):
            with self.subTest(card=card.pk):
                row = provenance_of(card, 'input_file')
                self.assertEqual(('url', self.URL, 'Mon titre.mp3'),
                                 (row.kind, row.ref, row.original_name))

    def test_every_writer_of_a_sas_origin_hands_on_the_address(self):
        """2026-12-16 — « Envoyer vers » (`record_origin`), the lot lines of the anonymizer, the
        converter and the generated views, and the input copy all write `temp` + the sas path
        through `record_provenance`: the writer itself hands on the remembered address, so no site
        can erase it (they did, by `update_or_create`, after the deposit had recorded it)."""
        from wama.common.utils.provenance import provenance_of, record_provenance
        rel, held = self._downloaded()
        card = self._element()
        record_provenance(card, 'input_file', kind='temp', ref=rel, source_path=held)
        row = provenance_of(card, 'input_file')
        self.assertEqual(('url', self.URL, 'Mon titre.mp3'), (row.kind, row.ref, row.original_name))

    def test_sending_an_input_file_as_is_leaves_its_card_its_true_origin(self):
        """2026-12-27 : l'ENTRÉE d'une card, envoyée telle quelle à une autre app qui la pointe, est portée
        par les deux. L'envoi écrivait « vient de ce fichier » sur la première, à la place de son
        adresse : elle se disait issue d'elle-même. Celle qui la reçoit, elle, en vient bien."""
        from django.core.files.base import ContentFile
        from wama.common.utils.provenance import (input_origins, provenance_of, record_origin,
                                                  record_provenance)
        first, received = self._element(), self._element()
        first.input_file.save('sent.txt', ContentFile(b'x'), save=True)
        self.addCleanup(lambda: first.input_file.storage.delete(first.input_file.name))
        rel = first.input_file.name
        record_provenance(first, 'input_file', kind='url', ref=self.URL)
        self.assertEqual(0, record_origin(rel, kind='app', ref=rel))
        self.assertEqual(('url', self.URL), (provenance_of(first, 'input_file').kind,
                                             provenance_of(first, 'input_file').ref))
        # Une trace écrite à tort avant ce jour ne se lit plus comme une origine.
        record_provenance(first, 'input_file', kind='app', ref=rel)
        self.assertEqual([], list(input_origins(first)))
        # Contre-épreuve : un fichier venu d'AILLEURS laisse sa trace à la card qui le porte.
        type(received).objects.filter(pk=received.pk).update(input_file='users/0/temp/elsewhere.txt')
        self.assertEqual(1, record_origin('users/0/temp/elsewhere.txt', kind='temp',
                                          ref='users/0/temp/elsewhere.txt'))

    def test_a_sas_file_with_no_origin_keeps_its_path(self):
        """Counter-check : the inheritance reads the sas file's OWN trace, never a guess."""
        from django.conf import settings
        from django.core.files.uploadedfile import SimpleUploadedFile

        from wama.common.utils.media_paths import designate
        from wama.common.utils.provenance import provenance_of
        from wama.filemanager.services import enregistrer_fichier_utilisateur
        rel = enregistrer_fichier_utilisateur(self.user, SimpleUploadedFile('plain.txt', b'x'))['path']
        self.addCleanup(lambda: (Path(settings.MEDIA_ROOT) / rel).unlink(missing_ok=True))
        card = self._element()
        designate(rel, self.user, 'describer').record(card, 'input_file')
        row = provenance_of(card, 'input_file')
        self.assertEqual(('temp', rel), (row.kind, row.ref))


class TheProvenanceOfATwinIsNotTheOneOfItsAppTest(TestCase):

    def test_two_cards_of_the_same_number_in_two_apps_keep_each_their_origin(self):
        """A sandbox twin has the same model names: without the app in the key, its card #n overwrote
        the origin of the real card #n (2026-12-02)."""
        from types import SimpleNamespace
        from wama.common.utils.provenance import provenance_of, record_provenance
        user = User.objects.create_user('prov_twin', password='x')
        cards = []
        for app in ('describer', 'describer_01'):
            model = type('Description', (), {'_meta': SimpleNamespace(app_label=app)})
            card = model()
            card.pk, card.user = 7, user
            record_provenance(card, 'input_file', kind='temp', ref=f'from {app}')
            cards.append(card)
        self.assertEqual(['from describer', 'from describer_01'],
                         [provenance_of(card, 'input_file').ref for card in cards])


class TheOutputsGoBesideTheirSourceTest(TestCase):
    """2026-12-02, Fabien : « placer les fichiers intermédiaires et de sorties à côté des fichiers
    d'entrée pointés ». A card born from a file of a CONNECTED folder leaves a copy of its results
    next to it, when the folder asks for it (`services/output_placement.py`) — read from the origin
    of the card and from the writer of its ⬇, nothing declared by an app."""

    def setUp(self):
        import shutil
        from wama.composer.models import ComposerGeneration
        from wama.filemanager.models import MountedFolder
        self.media, self.home = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        for folder in (self.media, self.home):
            self.addCleanup(shutil.rmtree, folder, True)
        override = override_settings(MEDIA_ROOT=str(self.media))
        override.enable()
        self.addCleanup(override.disable)
        self.user = User.objects.create_user('beside_test', password='x')
        self.mount = MountedFolder.objects.create(user=self.user, name='Mes sons',
                                                  local_path=str(self.home), place_outputs=True)
        (self.home / 'album').mkdir()
        (self.home / 'album' / 'song.mp3').write_bytes(b'source')
        for name, data in (('song_remix.wav', b'remix'), ('song_audio.wav', b'result')):
            (self.media / name).write_bytes(data)
        self.card = ComposerGeneration.objects.create(
            user=self.user, prompt='p', status='SUCCESS', audio_output='song_audio.wav',
            remix_audio='song_remix.wav')
        self._born_from(f'mounts/{self.mount.pk}/album/song.mp3')

    def _born_from(self, ref, kind='mount'):
        from wama.common.utils.provenance import record_provenance
        record_provenance(self.card, 'source_audio', kind=kind, ref=ref, original_name='song.mp3')

    def _tree(self):
        return {p.relative_to(self.home).as_posix(): p.read_bytes()
                for p in self.home.rglob('*') if p.is_file()}

    def test_the_result_lands_beside_the_source_and_the_steps_in_its_folder(self):
        from wama.common.services.output_placement import place, placed_by
        done = place(self.card)
        self.assertEqual('', done['error'])
        self.assertEqual({'album/song.mp3': b'source', 'album/song_audio.wav': b'result',
                          f'album/song_composer{self.card.pk}/song_remix.wav': b'remix'}, self._tree())
        self.assertEqual(done, placed_by(self.card))
        self.assertTrue((self.media / 'song_audio.wav').is_file(), 'a copy, never a move')

    def test_a_relaunch_replaces_its_own_copy_and_never_a_file_of_the_user(self):
        from wama.common.services.output_placement import place
        (self.home / 'album' / 'song_audio.wav').write_bytes(b'of the user')
        place(self.card)
        (self.media / 'song_audio.wav').write_bytes(b'second run')
        place(self.card)
        tree = self._tree()
        self.assertEqual(b'of the user', tree['album/song_audio.wav'])
        self.assertEqual(b'second run', tree['album/song_audio (1).wav'])
        self.assertEqual(4, len(tree), tree)

    def test_a_copy_the_user_corrected_survives_the_next_run(self):
        """Found by the review of 2026-12-02: the name alone said « mine », so a transcription corrected
        in its folder was lost at the next run."""
        from wama.common.services.output_placement import place
        place(self.card)
        for corrected in (b'RESULT', b'corrected by hand'):           # same size, then another one
            with self.subTest(corrected=corrected):
                (self.home / 'album' / 'song_audio.wav').write_bytes(corrected)
                (self.media / 'song_audio.wav').write_bytes(b'run ' + corrected)
                place(self.card)
                tree = self._tree()
                self.assertEqual(corrected, tree['album/song_audio.wav'])
                self.assertEqual(b'run ' + corrected, tree['album/song_audio (1).wav'])

    def test_nothing_is_written_when_the_source_cannot_be_reached(self):
        """An unmounted share leaves an EMPTY local folder: writing there fills the server's disk,
        out of the user's sight."""
        from wama.common.services.output_placement import place
        (self.home / 'album' / 'song.mp3').unlink()
        done = place(self.card)
        self.assertIn('song.mp3', done['error'])
        self.assertEqual(([], {}), (done['files'], self._tree()))

    def test_a_copy_of_the_card_and_a_card_derived_from_it_go_to_the_same_place(self):
        from wama.common.services.output_placement import destination_of
        from wama.common.utils.queue_duplication import duplicate_instance
        expected = destination_of(self.card)[1]
        self.assertEqual(expected, destination_of(duplicate_instance(self.card))[1])
        derived = type(self.card).objects.create(user=self.user, prompt='p', derived_from=self.card)
        self.assertEqual(expected, destination_of(derived)[1])

    def test_the_parts_and_the_readable_forms_of_a_score_are_placed_too(self):
        from unittest import mock
        from wama.common.services.output_placement import place
        (self.media / 'song_drums.wav').write_bytes(b'drums')
        (self.media / 'song_score.abc').write_text('X:1\nL:1/4\nK:C\nCDEF|\n', encoding='utf-8')
        model = type(self.card)
        model.objects.create(user=self.user, prompt='p', derived_from=self.card, derived_role='drums',
                             melody_reference='song_drums.wav')
        model.objects.filter(pk=self.card.pk).update(extracted_score='song_score.abc')
        self.card.refresh_from_db()
        with mock.patch('wama.common.utils.score_export.abc_to_pdf', return_value=b'%PDF'):
            self.assertEqual('', place(self.card)['error'])
        steps = f'album/song_composer{self.card.pk}/'
        self.assertEqual({'song_remix.wav', 'song_drums.wav', 'song_score.abc', 'song_score.pdf',
                          'song_score.musicxml', 'song_score.mid'},
                         {name.removeprefix(steps) for name in self._tree() if name.startswith(steps)})

    def test_a_folder_sent_again_does_not_bring_the_results_back_as_inputs(self):
        import json
        from unittest import mock
        from django.urls import reverse
        from wama.common.services.output_placement import place, without_placed
        files = place(self.card)['files']
        source = f'mounts/{self.mount.pk}/album/song.mp3'
        self.assertEqual([source], without_placed([source, *files], self.user))
        self.assertEqual(files, without_placed(files, self.user), 'the results alone ARE what is sent')
        self.client.force_login(self.user, backend='django.contrib.auth.backends.ModelBackend')
        sent = []
        with mock.patch('wama.filemanager.views.importer_for',
                        return_value=lambda path, user: sent.append(Path(path).name) or {'id': 1}):
            self.client.post(reverse('filemanager:api_import'), json.dumps(
                {'folder': f'mounts/{self.mount.pk}', 'app': 'transcriber'}), content_type='application/json')
        self.assertEqual(['song.mp3'], sent)

    def test_nothing_is_written_without_the_option_nor_in_the_folder_of_another(self):
        from wama.common.services.output_placement import place, request_placement, set_placement
        before = self._tree()
        set_placement(self.user, 'mes sons', False)
        self.assertIsNone(place(self.card))
        self.assertFalse(request_placement(self.card))
        set_placement(self.user, f'mounts/{self.mount.pk}', True)
        stranger = User.objects.create_user('beside_stranger', password='x')
        self.assertIsNone(set_placement(stranger, f'mounts/{self.mount.pk}', False))
        self.card.user = stranger
        self.assertIsNone(place(self.card), 'the folder belongs to another account')
        self.card.user = self.user
        for ref, kind in (('users/1/temp/song.mp3', 'temp'), (f'mounts/{self.mount.pk}/../x/a.mp3', 'mount')):
            with self.subTest(ref=ref):
                self._born_from(ref, kind)
                self.assertIsNone(place(self.card))
        self.assertEqual(before, self._tree())

    def test_a_copy_that_fails_is_told_and_the_card_stays_done(self):
        from unittest import mock
        from wama.common.models import Notification
        from wama.common.services import output_placement
        from wama.common.tasks import place_outputs_task
        with mock.patch.object(output_placement.os, 'replace', side_effect=OSError(28, 'No space left')):
            done = place_outputs_task('composer', 'ComposerGeneration', self.card.pk)
        self.assertIn('No space left', done['error'])
        self.assertEqual({'album/song.mp3': b'source'}, self._tree(), 'no truncated file is left')
        self.card.refresh_from_db()
        self.assertEqual('SUCCESS', self.card.status)
        self.assertTrue(Notification.objects.filter(recipient=self.user, kind='outputs_not_placed').exists())

    def test_the_page_and_the_assistant_set_the_option_by_one_writer(self):
        from django.urls import reverse
        from wama import tool_api
        self.client.force_login(self.user, backend='django.contrib.auth.backends.ModelBackend')
        url = reverse('filemanager:api_mount_place_outputs', args=[self.mount.pk])
        answer = self.client.post(url, '{"enabled": false}', content_type='application/json')
        self.assertEqual({'success': True, 'place_outputs': False}, answer.json())
        out = tool_api.place_outputs_in_folder(self.user, 'Mes sons')
        self.assertTrue(out['place_outputs'], out)
        self.mount.refresh_from_db()
        self.assertTrue(self.mount.place_outputs)
        self.assertIn('connected_folders', tool_api.place_outputs_in_folder(self.user, 'elsewhere'))
