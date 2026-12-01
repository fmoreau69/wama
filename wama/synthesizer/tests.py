"""
WAMA Synthesizer - Tests
"""

import os
import tempfile
from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from .models import VoiceSynthesis
from .utils.text_extractor import clean_text_for_tts

User = get_user_model()


def _utilisateur_autorise(username='testuser'):
    """User de test AYANT le droit d'ouvrir le synthesizer.

    ⚠ Sans le rôle, les 8 tests de vues échouaient sur `302 != 200` — et ce message ne
    désigne PAS le coupable : ni l'URL, ni l'authentification. C'est
    `AppAccessMiddleware` (`wama/accounts/middleware.py`) qui, AVANT toute vue, interroge
    `accessible(user, 'synthesizer')` et redirige vers `home` quand c'est faux. La
    politique (`permissions.py`, `DEFAULT_APP_ACCESS`) exige le rôle `communication` pour
    cette app, et un `create_user` nu n'appartient à aucun groupe.

    Le rôle est donc accordé ICI, comme le fait `nightly_tests.get_test_user()` : un test
    de VUES doit FRANCHIR le portier, pas le contourner. Le neutraliser (superuser,
    `@override_settings` sans le middleware) rendrait ces tests aveugles à une régression
    du gating, qui est précisément un mécanisme transverse à surveiller.
    """
    from django.contrib.auth.models import Group
    from wama.accounts.permissions import GROUP_PREFIX
    user = User.objects.create_user(username=username, password='testpass123')
    group, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')
    user.groups.add(group)
    return user


class VoiceSynthesisModelTest(TestCase):
    """Tests pour le modèle VoiceSynthesis."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='testuser',
            password='testpass123'
        )

        # Créer un fichier texte temporaire
        self.text_content = "Ceci est un test de synthèse vocale."
        self.text_file = SimpleUploadedFile(
            "test.txt",
            self.text_content.encode('utf-8'),
            content_type="text/plain"
        )

    def test_create_synthesis(self):
        """Test de création d'une synthèse."""
        synthesis = VoiceSynthesis.objects.create(
            user=self.user,
            text_file=self.text_file,
            tts_model='coqui-xtts',
            language='fr'
        )

        self.assertEqual(synthesis.user, self.user)
        self.assertEqual(synthesis.status, 'PENDING')
        self.assertEqual(synthesis.tts_model, 'coqui-xtts')
        self.assertEqual(synthesis.language, 'fr')

    def test_filename_property(self):
        """Test de la propriété filename."""
        synthesis = VoiceSynthesis.objects.create(
            user=self.user,
            text_file=self.text_file
        )

        self.assertIn('test.txt', synthesis.filename)

    def test_estimate_duration(self):
        """Test de l'estimation de durée."""
        synthesis = VoiceSynthesis.objects.create(
            user=self.user,
            text_file=self.text_file
        )

        synthesis.text_content = "Ceci est un test " * 150  # 300 mots
        synthesis.word_count = 300
        synthesis.speed = 1.0

        duration = synthesis.estimate_duration()
        self.assertGreater(duration, 0)
        self.assertLess(duration, 300)  # Moins de 5 minutes

    # `test_format_duration` retiré le 2026-11-19 : il gardait une COPIE locale de l'horloge (sans
    # les heures), remplacée par la brique commune — gardée au commun (`tests_display_format`).

    def test_update_metadata(self):
        """Test de la mise à jour des métadonnées."""
        synthesis = VoiceSynthesis.objects.create(
            user=self.user,
            text_file=self.text_file
        )

        synthesis.text_content = "Ceci est un test de synthèse vocale."
        synthesis.update_metadata()

        self.assertEqual(synthesis.word_count, 7)
        self.assertGreater(synthesis.duration_seconds, 0)
        self.assertIsNotNone(synthesis.duration_display)


class TextExtractorTest(TestCase):
    """La préparation du texte à dire (la LECTURE d'un document est gardée au commun,
    `tests_document_text.ReadTextTest`)."""

    def test_clean_text_for_tts(self):
        """Test du nettoyage de texte."""
        dirty_text = "Test   with   spaces\n\n\nand http://example.com URLs"
        clean = clean_text_for_tts(dirty_text)

        self.assertNotIn("http://", clean)
        self.assertNotIn("   ", clean)


# `ViewsTest` RETIRÉ le 2026-09-26 : ses 7 tests (page, dépôt, extension refusée, ▶, progression,
# suppression, élément d'autrui) sont tenus pour TOUTES les apps par les contrats génériques
# (`common/tests_endpoints`, `tests_import_contract`, `tests_item_lifecycle_contract`,
# `tests_queue_delete_contract`) — `WAMA_VERIFICATION §8`.


class IntegrationTest(TestCase):
    """Tests d'intégration."""

    def setUp(self):
        self.client = Client()
        self.user = _utilisateur_autorise()     # cf. ViewsTest.setUp
        self.client.force_login(self.user)

    def test_full_workflow(self):
        """Test du workflow complet."""
        # 1. Upload
        text_file = SimpleUploadedFile(
            "test.txt",
            b"Ceci est un test de synthese vocale.",
            content_type="text/plain"
        )

        response = self.client.post(
            reverse('synthesizer:upload'),
            {
                'file': text_file,
                'tts_model': 'kokoro',
                'language': 'fr',
                'speed': 1.0,
                'pitch': 1.0
            }
        )

        self.assertEqual(response.status_code, 200)
        synthesis_id = response.json()['id']

        # 2. Vérifier la synthèse créée
        synthesis = VoiceSynthesis.objects.get(id=synthesis_id)
        self.assertEqual(synthesis.status, 'PENDING')

        # 3. Démarrer (sans vraiment exécuter Celery en test)
        response = self.client.post(
            reverse('synthesizer:start', args=[synthesis_id])
        )
        self.assertEqual(response.status_code, 200)

        # 4. Vérifier le statut
        synthesis.refresh_from_db()
        self.assertEqual(synthesis.status, 'RUNNING')

        # 5. Simuler la complétion
        # ⚠ la progression a DEUX canaux : le cache (fil temps réel, lu EN PREMIER par
        # `views.progress`) et la colonne en base (repli). Écrire la seule colonne, comme
        # le faisait ce test, laissait le cache à 0 posé par `start` — la vue répondait
        # donc 0 alors que la base disait 100. Ce n'est pas un défaut de l'app : son
        # écrivain, `workers._set_progress`, tient les deux canaux ensemble. Le test
        # passe donc par LUI plutôt que de recopier la clé de cache ici (une clé recopiée
        # est une clé qui divergera).
        from wama.synthesizer.workers import _set_progress
        _set_progress(synthesis, 100)
        synthesis.status = 'SUCCESS'
        synthesis.save(update_fields=['status'])

        # 6. Vérifier la progression
        response = self.client.get(
            reverse('synthesizer:progress', args=[synthesis_id])
        )
        data = response.json()
        self.assertEqual(data['status'], 'SUCCESS')
        self.assertEqual(data['progress'], 100)


# `PerformanceTest` RETIRÉ le 2026-09-26 : il testait l'ORM de Django (bulk_create,
# select_related), pas un comportement de WAMA.


class ConfinementServerPathTest(TestCase):
    """🔴 Traversée de chemin refusée (2026-09-05, `MEDIA_STORAGE_TIERING §8.6` D1).

    `import_individual_from_path` faisait `Path(MEDIA_ROOT) / server_path` sans `resolve()`
    ni contrôle : un `../../…` lisait n'importe quel fichier du serveur et injectait son
    texte dans une card. La vue passe désormais par la brique commune de confinement —
    ce test franchit le portier (rôle `communication`) et exige le REFUS, jamais un 404
    qui laisserait croire que le chemin a simplement été cherché.
    """

    def setUp(self):
        self.user = _utilisateur_autorise('confinement')
        self.client = Client()
        self.client.login(username='confinement', password='testpass123')

    def test_un_server_path_qui_remonte_hors_de_media_est_refuse_403(self):
        # Un fichier qui EXISTE hors de MEDIA_ROOT : sans la garde, la vue le lirait.
        rep = self.client.post(reverse('synthesizer:import_individual_from_path'),
                               {'server_path': '../manage.py'})
        self.assertEqual(rep.status_code, 403, rep.content[:200])
        self.assertFalse(VoiceSynthesis.objects.filter(user=self.user).exists(),
                         'aucune card ne doit naître d\'un chemin refusé')

    def test_le_meme_refus_vaut_pour_le_lot_depuis_server_path(self):
        rep = self.client.post(reverse('synthesizer:batch_create'),
                               {'server_path': '../manage.py'})
        self.assertEqual(rep.status_code, 403, rep.content[:200])


class PanelVoiceFieldIsGeneratedTest(TestCase):
    """Le champ de voix du VOLET est GÉNÉRÉ du schéma depuis le 2026-09-23.

    Les quatre optgroups écrits dans le gabarit (défaut / références / « Mes voix » / Bark)
    redisaient à la main ce que `get_voice_groups` sert déjà à la modale d'item, à
    l'avatarizer et à l'endpoint commun — et cette copie-là ne savait pas dire les voix
    PARTAGÉES. Ce que ces gardes tiennent, c'est ce qui pouvait casser SANS lever :
      • le champ n'est plus dans le gabarit → un `<option>` réapparu y serait un retour en
        arrière muet (la page marcherait, avec deux inventaires qui divergent) ;
      • un select généré n'a pas de `name=` en contexte 'panel' → un lecteur qui n'interroge
        que `[name=]` cesse d'enregistrer la voix, sans erreur ni trace ;
      • le groupe « Mes voix » se retrouve par sa CLÉ, plus par un id de gabarit — sinon la
        voix qu'on vient de cloner atterrit dans un groupe recréé, ailleurs et autrement
        libellé.
    """

    def setUp(self):
        self.client = Client()
        self.user = _utilisateur_autorise('panel_voice_user')
        self.client.force_login(self.user)

    def _page(self):
        return self.client.get(reverse('synthesizer:index')).content.decode('utf-8')

    def _template_source(self):
        from pathlib import Path
        from django.conf import settings
        return (Path(settings.BASE_DIR) / 'wama' / 'synthesizer' / 'templates' / 'synthesizer'
                / 'index.html').read_text(encoding='utf-8')

    def test_the_panel_carries_a_host_instead_of_hand_written_voice_options(self):
        # Depuis le 2026-10-11 le VOLET ENTIER est généré dans `#synthPanelFields` ; la ligne de
        # la voix y reçoit l'id de son ancienne enveloppe, que Higgs masque et que voiceSlot désigne.
        page = self._page()
        self.assertIn('id="synthPanelFields"', page)
        self.assertIn("voice.id = 'voicePresetGroup'", page,
                      'la zone de la voix reste nommée : Higgs la masque, voiceSlot la désigne')
        # Une seule des dix options Bark suffit à signer la liste écrite à la main.
        self.assertNotIn('<option value="bark_v2_en_0"', page)
        self.assertNotIn('id="customVoicesGroup"', page)

    def test_the_page_serves_the_common_voice_groups_with_their_keys(self):
        import json
        page = self._page()
        line = next(text_line for text_line in page.splitlines()
                    if text_line.strip().startswith('var voiceGroups = '))
        groups = json.loads(line.split('=', 1)[1].strip().rstrip(';'))
        keys = [g['key'] for g in groups]
        # « mine » est TOUJOURS là, même sans voix clonée : c'est là qu'on insère la suivante.
        self.assertIn('default', keys)
        self.assertIn('mine', keys)
        # Les voix PROPRES d'un moteur (Bark, Kokoro, Phonon) viennent de sa ligne de catalogue,
        # un groupe par modèle (`engine:<clé>`, 2026-10-28) — la copie « bark » est retirée.
        self.assertNotIn('bark', keys)

    def test_the_generated_field_points_at_the_common_voice_source(self):
        from wama.synthesizer.params import PARAMS_JSON
        param = next(p for p in PARAMS_JSON if p['name'] == 'voice_preset')
        self.assertEqual('voices', param['options_source'])
        self.assertEqual('voice_preset', param['dom_id']['panel'],
                         'le JS d\'app lit le select par cet id — il ne doit pas bouger')

    def test_the_panel_saver_reads_generated_fields_too(self):
        """Le champ GÉNÉRÉ (`data-param=`, la voix) doit être lu par l'enregistrement d'une card
        inspectée. Depuis le 2026-10-18 cet enregistrement passe par le lecteur que l'inspecteur
        DÉRIVE du schéma : c'est lui qui doit connaître les deux identités d'un champ. Depuis le
        2026-11-18 l'envoi lui-même est COMMUN (`initFromSchema`, `saveItem` par défaut) : le gabarit
        n'en écrit plus, et l'envoi commun lit le volet par ce lecteur (`panel.read()`)."""
        from pathlib import Path
        from django.conf import settings
        self.assertNotIn('saveItem', self._template_source())
        inspector = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
                     / 'wama-inspector.js').read_text(encoding='utf-8')
        self.assertIn('[data-param="\' + key + \'"]', inspector)
        self.assertIn("postSettings(entry.dataset.settingsUrl.replace('/0/', '/' + id + '/'), panel.read())",
                      inspector)


    def test_the_voice_group_is_found_by_its_key_in_the_common_brick(self):
        """Une voix ajoutée depuis la médiathèque rejoint son groupe PAR SA CLÉ — et depuis le
        2026-09-30 c'est la brique COMMUNE qui le fait (`wama-params.js`, bouton médiathèque de
        tout champ `options_source: 'voices'`) : le JS de l'app n'insère plus rien lui-même."""
        from pathlib import Path
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        for rel in ('wama/common/static/common/js/wama-params.js',
                    'staticfiles/common/js/wama-params.js'):
            path = base / rel
            if not path.exists():
                continue
            js = path.read_text(encoding='utf-8')
            self.assertIn('optgroup[data-group-key="', js, rel)
            # L'annonce reste indispensable : elle fait rejouer les filtres de capacité sur une
            # voix fraîchement ajoutée (une voix clonée sous un moteur qui ne clone pas).
            self.assertIn("dispatchEvent(new CustomEvent('wama:options-filled'", js, rel)
        for rel in ('wama/synthesizer/static/synthesizer/js/index.js',
                    'staticfiles/synthesizer/js/index.js'):
            path = base / rel
            if path.exists():
                js = path.read_text(encoding='utf-8')
                self.assertNotIn('customVoicesGroup', js, rel)
                self.assertNotIn('function addCustomVoiceOption', js, rel)

    def test_the_voice_field_is_rendered_by_an_inline_script(self):
        """Le rendu du champ vit dans un script EN LIGNE du gabarit. Que TOUS les scripts en
        ligne de TOUTES les pages se parsent est tenu par le contrat générique
        `common/tests_served_assets_contract` (2026-09-26) ; reste ici ce qui est propre au
        synthesizer — le rendu du champ de voix est bien DANS un de ces blocs, sans quoi le
        contrat attesterait d'autres blocs pendant que celui-ci manquerait. Depuis le
        2026-10-11 ce bloc rend le volet ENTIER (`renderPanel`), voix comprise."""
        import re
        blocks = re.findall(r'<script>(.*?)</script>', self._page(), re.S)
        self.assertTrue(any('renderPanel' in b and 'voiceGroups' in b for b in blocks),
                        'le rendu du volet (voix comprise) n\'est plus dans un script en ligne')


class FrontReadsThePanelBySchemaTest(TestCase):
    """Le FRONT du synthesizer lit ses réglages par le SCHÉMA (2026-10-18), plus par des listes de
    clés écrites à la main : l'inspecteur enregistrait huit clés, la modale de lot se pré-remplissait
    de six (sur la 1ʳᵉ fille, défauts en dur), et chaque création (dépôt, texte, lot, import,
    « Démarrer tout ») relisait le volet champ par champ. Un réglage ajouté au schéma (ex.
    `sentence_pause`) n'y circulait pas. Côté serveur : `tests_creation.PanelSettingsFollowTheSchemaTest`."""

    def _sources(self):
        from pathlib import Path
        from django.conf import settings
        base = Path(settings.BASE_DIR) / 'wama' / 'synthesizer'
        return ((base / 'templates' / 'synthesizer' / 'index.html').read_text(encoding='utf-8'),
                (base / 'static' / 'synthesizer' / 'js' / 'index.js').read_text(encoding='utf-8'))

    def test_no_setting_is_read_by_a_hand_written_list_of_names(self):
        import re
        from wama.synthesizer.params import PARAMS_JSON
        template, js = self._sources()
        # Les noms du SCHÉMA, pas une liste recopiée : le dialogue et la scène de Higgs, au schéma
        # depuis le 2026-12-01, étaient postés champ par champ (`appendHiggsFields`).
        names = '(?:' + '|'.join(re.escape(p['name']) for p in PARAMS_JSON) + ')'
        self.assertNotRegex(template, r'var keys\s*=\s*\[')
        self.assertEqual([], re.findall(r"\.append\(\s*'" + names + "'", js + template),
                         'un réglage du schéma posté champ par champ')
        self.assertEqual([], re.findall(r"getElementById\('" + names + r"'\)\.value", js),
                         'un réglage du volet relu par son id')

    def test_the_lot_settings_use_the_common_cycle_on_what_the_children_share(self):
        template, js = self._sources()
        self.assertNotIn('id="batchSettingsModal"', template, 'modale de lot écrite dans le gabarit')
        self.assertIn('WamaInspector.sharedGearValues(', js)
        self.assertIn("context: 'batch'", js)
        self.assertIn('WamaQueueActions.onBatchSettings(', js)


class ListenSharesTheSynthesisChainTest(TestCase):
    """« Écouter » (2026-12-01, `CARD_DESIGN §11.8` exigence 6) : la route `instant` dit le texte
    ENTIER en FLUX, par la chaîne de la synthèse — même nettoyage, même tirage « auto », mêmes
    pauses, même vitesse et même hauteur (la fréquence de lecture du flux) — et ne crée rien. Elle
    remplace l'aperçu de voix (les premiers mots rendus en fichier, R266), qui remplaçait lui-même
    une chaîne SSE à part (2026-09-28). Le service est SIMULÉ : on mesure ce que la vue lui envoie
    et la forme de ce qu'elle rend, pas la voix."""

    RATE = 24000

    def setUp(self):
        self.client = Client()
        self.user = _utilisateur_autorise('listen_user')
        self.client.force_login(self.user)
        self.calls = []

    def _fake_stream(self, text, model, **kwargs):
        self.calls.append({'text': text, 'model': model, **kwargs})
        return self.RATE, iter([b'\x00\x10' * 400])

    def _post(self, **fields):
        from unittest import mock
        data = {'instant_text': 'Bonjour 🎧 à tous.', 'tts_model': 'synthesizer:kokoro',
                'voice_preset': 'default', 'language': 'fr', 'speed': '1.0', 'pitch': '1.0'}
        data.update(fields)
        with mock.patch('wama.common.tts.service_client.tts_stream_via_service',
                        side_effect=self._fake_stream), \
                mock.patch('wama.common.services.resource_governor.release_in_progress',
                           return_value=False):
            return self.client.post(reverse('synthesizer:instant'), data)

    def test_listening_streams_the_whole_text_and_creates_nothing(self):
        before = VoiceSynthesis.objects.count()
        text = ' '.join(f'mot{i}' for i in range(120)) + '.'
        response = self._post(instant_text=text)
        self.assertEqual(200, response.status_code)
        self.assertEqual('audio/L16', response['Content-Type'])
        self.assertEqual(str(self.RATE), response['X-Sample-Rate'])
        self.assertFalse(response.has_header('X-Spoken'), "le texte d'un utilisateur dans un en-tête")
        self.assertEqual(b'\x00\x10' * 400, b''.join(response.streaming_content))
        self.assertEqual(text, self.calls[0]['text'], 'le texte ENTIER, plus les premiers mots')
        self.assertEqual(before, VoiceSynthesis.objects.count(), 'rien en file')

    def test_a_long_text_goes_by_the_engine_segments_with_the_gap_of_the_file(self):
        """Revérification du 2026-12-01 : le flux ne découpait qu'aux pauses — avec les pauses à 0,
        tout le texte partait d'un bloc vers kokoro, qui tronque au-delà de 400 caractères. Il
        prend maintenant les segments du fichier (`speech_segments`) et le même silence entre eux
        (`segment_gap`) ; le dialogue de Higgs ouvre le premier segment seulement."""
        from wama.synthesizer.utils.speech_render import (segment_gap, speech_options,
                                                          speech_segments)
        sentence = 'Une phrase assez longue pour remplir un segment de kokoro sans peine. ' * 3
        text = (sentence.strip() + ' ') * 4
        response = self._post(instant_text=text.strip(), sentence_pause='0', clause_pause='0',
                              multi_speaker='true', scene_description='[S1] une femme')
        body = b''.join(response.streaming_content)
        expected = speech_segments(text.strip(), 'synthesizer:kokoro')
        self.assertGreater(len(expected), 1)
        self.assertEqual(expected, [c['text'] for c in self.calls], 'les segments du fichier')
        self.assertTrue(all(len(c['text']) <= 400 for c in self.calls))
        silence = b'\x00\x00' * int(self.RATE * segment_gap(speech_options(0, 0)))
        self.assertEqual((b'\x00\x10' * 400 + silence) * (len(expected) - 1) + b'\x00\x10' * 400, body)
        self.assertTrue(all(c['multi_speaker'] for c in self.calls))
        self.assertEqual(['[S1] une femme'] + [''] * (len(expected) - 1),
                         [c['scene_description'] for c in self.calls])

    def test_speed_and_pitch_play_at_the_rate_the_file_would_get(self):
        """La vitesse et la hauteur relisent les échantillons du fichier à `fréquence × facteur`
        (`audio_processor`) : le flux annonce cette fréquence-là, le son est le même."""
        response = self._post(speed='1.5', pitch='1.2')
        self.assertEqual(str(round(self.RATE * 1.5 * 1.2)), response['X-Sample-Rate'])

    def test_the_text_is_cleaned_like_the_synthesis(self):
        self._post()
        self.assertNotIn('🎧', self.calls[0]['text'], 'text_for_speech non appliqué')

    def test_auto_is_resolved_before_reaching_the_service(self):
        from unittest import mock
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                        return_value='synthesizer:kokoro') as resolve:
            self._post(tts_model='auto')
        resolve.assert_called_once()
        self.assertEqual('synthesizer:kokoro', self.calls[0]['model'])

    def test_the_pauses_of_the_panel_are_heard_while_listening(self):
        """Les PAUSES réglées (2026-10-18), par la construction des options de la synthèse
        (`speech_options`) ; sans réglage, le défaut commun — celui de l'assistant."""
        from wama.common.tts.constants import VOICE_PAUSE_SETTINGS
        self._post(sentence_pause='0.5', clause_pause='0.1')
        self.assertEqual({'sentence_pause': 0.5, 'clause_pause': 0.1}, self.calls[0]['options'])
        self.calls.clear()
        self._post()
        self.assertEqual({name: VOICE_PAUSE_SETTINGS[name]['default']
                          for name in ('sentence_pause', 'clause_pause')},
                         self.calls[0]['options'])

    def test_an_empty_text_or_a_cold_service_is_said(self):
        from unittest import mock

        from wama.common.tts.service_client import TTSServiceLoadingError
        # Rien à dire : la réponse de la forme générée (`views_gen`), sans appel au service.
        empty = self._post(instant_text='  ')
        self.assertEqual((200, {'text': ''}), (empty.status_code, empty.json()))
        self.assertEqual([], self.calls)
        with mock.patch('wama.common.tts.service_client.tts_stream_via_service',
                        side_effect=TTSServiceLoadingError('loading')), \
                mock.patch('wama.common.services.resource_governor.release_in_progress',
                           return_value=False):
            cold = self.client.post(reverse('synthesizer:instant'), {'instant_text': 'Bonjour.'})
        self.assertEqual(503, cold.status_code)
        self.assertTrue(cold.json()['busy'])

    def test_the_assistant_voice_and_listening_share_one_stream_response(self):
        """UNE réponse en flux (`common/tts/streaming`) : celle de l'assistant n'en garde que sa
        politique de repli ; l'aperçu de voix retiré ne répond plus."""
        import inspect

        from wama import views
        self.assertIn('speech_stream_response(', inspect.getsource(views._tts_stream_response))
        self.assertNotIn('StreamingHttpResponse(', inspect.getsource(views._tts_stream_response))
        self.assertEqual(404, self.client.post('/synthesizer/voice-preview/', {}).status_code)

    def test_worker_and_listening_share_one_render_chain(self):
        from wama.synthesizer import workers
        from wama.synthesizer.utils import speech_render
        self.assertIs(workers.render_speech, speech_render.render_speech)
        self.assertIs(workers.resolve_tts_model, speech_render.resolve_tts_model)
        self.assertFalse(hasattr(workers, '_synthesize_via_service'),
                         'une 2ᵉ chaîne de rendu est revenue dans le worker')

    def test_the_segment_limit_reads_the_full_catalog_key(self):
        """La table est indexée par le nom NU : une clé entière la ratait (800 pour tous)."""
        from wama.synthesizer.utils.speech_render import chunk_limit, split_text_into_chunks
        self.assertEqual(400, chunk_limit('synthesizer:kokoro'))
        chunks = split_text_into_chunks('Une phrase. ' * 60, 400)
        self.assertTrue(all(len(c) <= 400 for c in chunks))
        self.assertGreater(len(chunks), 1)

    def test_the_segments_cut_at_the_sentence_marks_of_the_speech_brick(self):
        """Les phrases sont celles de `tts_text` (2026-10-18) — `…` compris : la regex locale ne
        connaissait que `. ! ?`."""
        from wama.synthesizer.utils.speech_render import split_text_into_chunks
        self.assertEqual(['Il hésite…', 'Puis il part.'],
                         split_text_into_chunks('Il hésite… Puis il part.', 12))


class SynthesisIsHeardWhileItGrowsTest(TestCase):
    """Aperçu « PENDANT » (2026-09-28) : l'audio déjà synthétisé est publié après chaque segment
    d'un texte long, par la brique commune (`publish_partial` + pics → face `?side=during`)."""

    def _wav(self, frames):
        import wave
        handle, path = tempfile.mkstemp(suffix='.wav')
        os.close(handle)
        with wave.open(path, 'wb') as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(8000)
            out.writeframes(b'\x00\x10' * frames)
        return path

    def _render(self, text, on_partial):
        from unittest import mock
        from wama.synthesizer.utils import speech_render
        out = tempfile.mkdtemp()
        with mock.patch.object(speech_render, 'tts_via_service',
                               side_effect=lambda *a, **k: self._wav(8000)):
            return speech_render.render_speech(
                text, os.path.join(out, 'final.wav'), model='synthesizer:kokoro',
                language='fr', voice_preset='default', on_partial=on_partial)

    def test_a_long_text_is_published_segment_after_segment(self):
        from pydub import AudioSegment
        seen = []
        final = self._render('Une phrase assez longue pour remplir. ' * 30,
                             lambda audio, done, total: seen.append((len(audio), done, total)))
        total = seen[0][2]
        self.assertGreater(total, 2, 'le texte devait tenir en plusieurs segments')
        self.assertEqual([done for _, done, _ in seen], list(range(1, total)),
                         'un partiel après chaque segment, SAUF le dernier (le résultat le remplace)')
        self.assertTrue(all(a < b for (a, _, _), (b, _, _) in zip(seen, seen[1:])), "l'audio doit grandir")
        # Le fichier final est inchangé : chaque segment d'une seconde suivi de 200 ms de silence.
        self.assertEqual(total * 1200, len(AudioSegment.from_wav(final)))

    def test_a_single_segment_has_nothing_to_show_before_its_result(self):
        seen = []
        self._render('Bonjour.', lambda *args: seen.append(args))
        self.assertEqual([], seen)

    def test_the_pauses_reach_the_service_and_set_the_gap_between_segments(self):
        """Les PAUSES (2026-10-18) partent au service dans `options` — le contrat commun des
        moteurs les pose — et la pause de fin de phrase devient le silence entre deux segments
        (la découpe par longueur coupe aux fins de phrase)."""
        from unittest import mock
        from pydub import AudioSegment
        from wama.synthesizer.utils import speech_render
        sent = []

        def service(*args, **kwargs):
            sent.append(kwargs['options'])
            return self._wav(8000)

        out = tempfile.mkdtemp()
        with mock.patch.object(speech_render, 'tts_via_service', side_effect=service):
            final = speech_render.render_speech(
                'Une phrase assez longue pour remplir. ' * 30, os.path.join(out, 'final.wav'),
                model='synthesizer:kokoro', language='fr', voice_preset='default',
                sentence_pause=0.5, clause_pause=0.1)
        self.assertEqual({'sentence_pause': 0.5, 'clause_pause': 0.1}, sent[0])
        self.assertEqual(len(sent) * 1500, len(AudioSegment.from_wav(final)))

    def test_the_pauses_are_declared_once_and_kept_out_of_the_batch_modal(self):
        """Libellé, bornes, aide et DÉFAUT de la déclaration COMMUNE (celle de l'assistant —
        décision de Fabien du 2026-10-20 pour le défaut, qui valait 0 ici) ; volet et modale
        d'élément, PAS le lot : la modale de lot commune reposterait leur défaut sur des filles aux
        pauses différentes (`MODES_QUEUE_UX §5ter`). Le défaut du MODÈLE est le même : un élément
        né hors du schéma (assistant, lot, API) parle comme celui du volet."""
        from wama.assistant.params import PARAMS_JSON as ASSISTANT
        from wama.common.tts.constants import VOICE_PAUSE_SETTINGS
        from wama.synthesizer.models import VoiceSynthesis
        from wama.synthesizer.params import PARAMS_JSON
        mine = {p['name']: p for p in PARAMS_JSON}
        theirs = {p['name']: p for p in ASSISTANT}
        for name in ('sentence_pause', 'clause_pause'):
            self.assertEqual(['item', 'panel'], list(mine[name]['contexts']))
            self.assertEqual(VOICE_PAUSE_SETTINGS[name]['label'], mine[name]['label'])
            self.assertEqual(mine[name]['label'], theirs['voice_' + name]['label'])
            self.assertGreater(VOICE_PAUSE_SETTINGS[name]['default'], 0)
            self.assertEqual(theirs['voice_' + name]['default'], mine[name]['default'])
            self.assertEqual(mine[name]['default'],
                             VoiceSynthesis._meta.get_field(name).get_default())

    def test_the_worker_publishes_the_during_face_then_clears_it(self):
        from types import SimpleNamespace
        from django.test import RequestFactory
        from pydub import AudioSegment
        from wama.common.utils.preview_utils import _during_preview_data
        from wama.synthesizer import workers
        synthesis = SimpleNamespace(id=987654, user_id=987654, speed=1.0, pitch=1.0)
        workers._during_preview(synthesis)(AudioSegment.from_wav(self._wav(8000)), 1, 3)
        request = RequestFactory().get('/')
        data = _during_preview_data('synthesizer', SimpleNamespace(pk=synthesis.id), request)
        self.assertIsNotNone(data, 'la capacité est déclarée et un partiel est publié : la face doit exister')
        self.assertIn('/partials/during_987654', data['url'])
        self.assertTrue(data['peaks'])
        workers._clear_during(synthesis)
        self.assertIsNone(_during_preview_data('synthesizer', SimpleNamespace(pk=synthesis.id), request))


class TheEntryCardKeepsOneHomePerSettingTest(TestCase):
    """La card d'entrée ne duplique plus les réglages du volet (constat de Fabien, 2026-09-27).

    Elle annonçait elle-même « Modèle, langue et options avancées : volet de droite » tout en
    portant un sélecteur de voix et un curseur de vitesse. Deux domiciles pour un même réglage,
    et le second n'avait pas de source propre : il RECOPIAIT le volet, donc il se réparait
    (recâblé sur `wama:options-filled` quand le select est devenu généré) au lieu de servir.

    ⚠ Ce que cette garde tient vraiment : que le retrait n'ait pas emporté ce que le volet
    doit encore offrir. Un contrôle retiré d'un côté DOIT exister de l'autre.
    """

    def setUp(self):
        self.client = Client()
        self.user = _utilisateur_autorise('entry_card_user')
        self.client.force_login(self.user)

    def _page(self):
        return self.client.get(reverse('synthesizer:index')).content.decode('utf-8')

    def test_the_entry_card_no_longer_mirrors_voice_and_speed(self):
        page = self._page()
        self.assertNotIn('id="textVoiceQuick"', page)
        self.assertNotIn('id="textSpeedQuick"', page)
        self.assertIn('id="textTitle"', page, 'le titre reste : il n\'existe QUE là')

    def test_what_the_card_removed_the_panel_still_offers(self):
        """Contre-épreuve : la voix et la vitesse n'ont pas disparu de la page, elles n'ont
        plus qu'UN domicile — le volet."""
        # Le volet est GÉNÉRÉ (2026-10-11) : il offre ce que le schéma déclare au contexte panel.
        from wama.synthesizer.params import PARAMS_JSON
        page = self._page()
        self.assertIn('id="synthPanelFields"', page)
        # Sans `contexts` déclaré, un param vaut pour toutes les surfaces (`WamaParams.render`).
        in_panel = {p['name'] for p in PARAMS_JSON
                    if not p.get('contexts') or 'panel' in p['contexts']}
        self.assertTrue({'voice_preset', 'speed'} <= in_panel, in_panel)

    def test_no_dead_reference_to_the_removed_mirror(self):
        """Un JS qui lirait encore les ids retirés serait muet, jamais en erreur."""
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR)
        for path in (base / 'wama' / 'synthesizer' / 'static' / 'synthesizer' / 'js' / 'index.js',
                     base / 'staticfiles' / 'synthesizer' / 'js' / 'index.js'):
            if not path.exists():
                continue
            js = path.read_text(encoding='utf-8')
            for dead in ('textVoiceQuick', 'textSpeedQuick', 'cloneVoiceOptions'):
                self.assertNotIn(dead, js, f'{dead} dans {path.name}')

    def test_listening_lives_in_the_result_zone_of_the_entry_card(self):
        """« Écouter » (2026-12-01) : la zone du résultat de la card d'entrée, en mode `listen` (le
        résultat de l'app est un SON), lue de la capacité `instant_preview` ; l'aperçu de voix du
        volet est retiré (R266) — plus aucun de ses ids, ni dans la page ni dans le JS servi."""
        from pathlib import Path

        from django.conf import settings
        page = self._page()
        self.assertEqual(1, page.count('data-instant-mode="listen"'))
        self.assertEqual(1, page.count('data-instant-listen'))
        self.assertIn('data-instant-params="synthPanelParams"', page, 'les réglages du volet')
        for dead in ('previewTextBtn', 'previewAudioContainer', 'voicePreviewZone', 'voice-preview'):
            self.assertNotIn(dead, page, dead)
        base = Path(settings.BASE_DIR)
        for path in (base / 'wama' / 'synthesizer' / 'static' / 'synthesizer' / 'js' / 'index.js',
                     base / 'staticfiles' / 'synthesizer' / 'js' / 'index.js'):
            js = path.read_text(encoding='utf-8')
            for dead in ('previewTextBtn', 'voicePreview'):
                self.assertNotIn(dead, js, f'{dead} dans {path}')


class BarkIsInstalledByTheRouteTest(TestCase):
    """2026-10-18 : Bark's three weights were pulled by the library at first load
    (`preload_models()`), beside the catalogue. They are DECLARED (`BARK_FILES`) where the library
    reads them, installed and removed by the `files` driver. 2026-10-19 : its audio codec too
    (EnCodec, pulled by torch.hub), and `load` no longer sets `XDG_CACHE_HOME` for the whole
    process — it tells the library where the route installed them."""

    def test_the_declared_files_pass_the_lock_of_the_files_driver(self):
        from wama.common.backends.bark_backend import BARK_FILES, bark_weights_dir
        from wama.model_manager.services.model_installer import declared_files_error
        self.assertIsNone(declared_files_error(
            {'kind': 'files', 'files': BARK_FILES, 'target_dir': str(bark_weights_dir())}))
        self.assertEqual({'suno/bark_v0/text_2.pt', 'suno/bark_v0/coarse_2.pt',
                          'suno/bark_v0/fine_2.pt',
                          'torch/hub/checkpoints/encodec_24khz-d7cc33bc.th'},
                         {f['path'] for f in BARK_FILES})

    def test_the_declared_names_are_the_ones_the_libraries_read(self):
        """Read from the INSTALLED libraries, not copied : a renamed checkpoint upstream turns the
        declaration into files nobody loads."""
        from pathlib import Path
        from unittest import mock
        try:
            from bark import generation
            from encodec import EncodecModel
        except ImportError as exc:                      # venv without the TTS stack
            self.skipTest(f'bark/encodec absents : {exc}')
        from wama.common.backends import bark_backend
        names = {generation.REMOTE_MODEL_PATHS[t]['file_name'] for t in ('text', 'coarse', 'fine')}
        self.assertEqual({f"{bark_backend.BARK_CHECKPOINTS}/{n}" for n in names},
                         {f['path'] for f in bark_backend.BARK_FILES[:3]})

        class Read(Exception):
            pass
        with mock.patch.object(EncodecModel, '_get_pretrained', side_effect=Read) as read,                 self.assertRaises(Read):
            EncodecModel.encodec_model_24khz(repository=Path('/declared'))
        self.assertEqual(bark_backend.ENCODEC_CHECKPOINT, read.call_args.args[0])

    def test_load_points_the_library_at_the_declared_files_without_touching_the_environment(self):
        import os
        import sys
        import types
        from pathlib import Path
        from unittest import mock
        from wama.common.backends import bark_backend
        root = Path('/models/speech/bark')
        generation = types.SimpleNamespace(CACHE_DIR='~/.cache/suno/bark_v0', USE_SMALL_MODELS=True,
                                           models={})
        seen = {}

        def preload_models():
            seen.update(cache_dir=generation.CACHE_DIR, small=generation.USE_SMALL_MODELS,
                        codec=generation.models.get('codec'))
        codec = mock.MagicMock()
        encodec = types.SimpleNamespace(EncodecModel=mock.MagicMock())
        encodec.EncodecModel.encodec_model_24khz.return_value = codec
        bark = types.SimpleNamespace(SAMPLE_RATE=24000, generate_audio=mock.MagicMock(),
                                     preload_models=preload_models, generation=generation)
        before = dict(os.environ)
        with mock.patch.dict(sys.modules, {'bark': bark, 'bark.generation': generation,
                                           'encodec': encodec}),                 mock.patch.object(bark_backend, 'bark_weights_dir', return_value=root):
            self.assertTrue(bark_backend.BarkBackend().load())
        self.assertEqual(before, dict(os.environ), 'load changed the environment of the process')
        self.assertEqual({'cache_dir': str(root / 'suno/bark_v0'), 'small': False, 'codec': codec},
                         seen)
        self.assertEqual(root / 'torch/hub/checkpoints',
                         encodec.EncodecModel.encodec_model_24khz.call_args.kwargs['repository'])

    def test_the_catalogue_row_carries_them_and_one_file_is_not_enough(self):
        from pathlib import Path
        from unittest import mock
        from wama.common.backends import bark_backend
        from wama.model_manager.services.model_registry import ModelRegistry
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'suno' / 'bark_v0').mkdir(parents=True)
            (Path(tmp) / 'suno' / 'bark_v0' / 'fine_2.pt').write_bytes(b'0')
            with mock.patch.object(bark_backend, 'bark_weights_dir', return_value=Path(tmp)):
                registry = ModelRegistry()
                registry._models = {}
                registry._discover_synthesizer_models()
        row = registry._models['synthesizer:bark']
        self.assertEqual(bark_backend.BARK_FILES, row.extra_info['declared_files'])
        self.assertEqual(tmp, row.extra_info['install_dir'])
        self.assertFalse(row.is_downloaded, 'one file of three said « downloaded »')
