"""Le transcriber ADOPTE l'évaluation commune (`common/services/result_evaluation`).

⚠ Contenus INVENTÉS (dépôt public) ; `MEDIA_ROOT` temporaire ; catalogue de modèles en
fixtures LOCALES — le verdict ne suit pas l'état du parc.
"""
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from wama.transcriber.backends.manager import TranscriberBackendManager
from wama.transcriber.models import Transcript

SRT_REFERENCE = ('1\n00:00:00,000 --> 00:00:02,000\n[SPEAKER_00] Le chat dort sur le tapis.\n\n'
                 '2\n00:00:02,000 --> 00:00:04,000\n[SPEAKER_01] Oui euh je crois.\n')


class CatalogueKeyOfTheModelActuallyUsedTest(TestCase):

    def setUp(self):
        from wama.model_manager.models import AIModel
        from wama.transcriber.catalogue_fixtures import transcription_catalogue
        transcription_catalogue('transcriber:whisper', 'transcriber:qwen3-asr-0.6b',
                                'transcriber:qwen3-asr-1.7b', 'huggingface:microsoft/VibeVoice-ASR-HF')
        # Le diariseur est rangé sous la même source : il ne doit jamais être pris pour un ASR.
        AIModel.objects.create(model_key='transcriber:pyannote-diarization', name='pyannote',
                               source='transcriber', capabilities={'task': 'diarization'},
                               composition={'runtime': {'engine': 'pyannote'}})

    def test_an_engine_with_one_catalogue_entry_is_that_entry(self):
        self.assertEqual('transcriber:whisper',
                         TranscriberBackendManager.catalogue_key_for('whisper', 'large-v3'))

    def test_the_old_engine_name_reaches_the_successor_of_a_retired_model(self):
        """2026-12-16 (R304): `vibevoice` named the vendored path, retired for its successor —
        a stored or posted `vibevoice` is filed under the successor, never under a dead key."""
        self.assertEqual('huggingface:microsoft/VibeVoice-ASR-HF',
                         TranscriberBackendManager.catalogue_key_for(
                             'vibevoice_hf', 'microsoft/VibeVoice-ASR-HF', requested='vibevoice'))

    def test_the_LOADED_model_decides_between_variants_of_one_engine(self):
        self.assertEqual('transcriber:qwen3-asr-1.7b', TranscriberBackendManager.catalogue_key_for(
            'qwen_asr', 'Qwen/Qwen3-ASR-1.7B'))
        self.assertEqual('transcriber:qwen3-asr-0.6b', TranscriberBackendManager.catalogue_key_for(
            'qwen_asr', 'Qwen/Qwen3-ASR-0.6B'))

    def test_an_unknown_variant_falls_back_to_the_engine_never_to_a_guess(self):
        self.assertEqual('transcriber:qwen_asr',
                         TranscriberBackendManager.catalogue_key_for('qwen_asr', ''))


LINTO_KEY = 'huggingface:linagora/linto_stt_fr_fastconformer_pc'

#: Au niveau du MODULE, comme l'écrit la chaîne d'intégration (`ValidatedBackendTest`).
SUPPORTED_MODELS = {'org/Mixed-Case-ASR': {}}


class _ValidatedBackend:
    """Fabriqué à la demande : une sous-classe ABSTRAITE définie à l'import du module de tests
    serait relevée comme backend par les balayages qui parcourent les sous-classes."""

    @staticmethod
    def make():
        from wama.common.backends.speech_to_text_base import SpeechToTextBackend

        class ValidatedASR(SpeechToTextBackend):
            name = 'validated_asr'

            def load(self, model_name=None):
                return True

            def unload(self):
                pass

            def transcribe(self, audio_path, language=None, hotwords=None, **kwargs):
                return None
        ValidatedASR.__module__ = __name__
        return ValidatedASR


class AModelInstalledByProspectionTest(TestCase):
    """2026-10-01 : LinTO, FrWhisper et Kyutai sont entrés par la prospection — clés
    `huggingface:…`, hors de la source `transcriber`, et deux d'entre eux avec un backend ÉCRIT
    par la chaîne d'intégration, hors de la liste du gestionnaire. Deux trous en aval du Valider."""

    def setUp(self):
        from wama.transcriber.catalogue_fixtures import transcription_catalogue, transcription_row
        transcription_catalogue('transcriber:canary-1b-v2', 'transcriber:parakeet-tdt-0.6b-v3')
        transcription_row(LINTO_KEY, engine='nemo')

    def test_its_measures_are_filed_under_its_own_key_not_its_engine(self):
        M = TranscriberBackendManager
        self.assertEqual(LINTO_KEY, M.catalogue_key_for(
            'nemo', 'linagora/linto_stt_fr_fastconformer_pc', requested=LINTO_KEY))
        self.assertEqual('transcriber:nemo', M.catalogue_key_for(
            'nemo', 'linagora/linto_stt_fr_fastconformer_pc'), 'counter-check: the old filing')

    def test_a_request_its_engine_does_not_serve_is_never_taken(self):
        self.assertEqual('transcriber:whisper', TranscriberBackendManager.catalogue_key_for(
            'whisper', 'large-v3', requested=LINTO_KEY))

    def test_a_validated_backend_outside_the_registration_list_is_adopted(self):
        from unittest import mock
        klass = _ValidatedBackend.make()
        backends = TranscriberBackendManager.get_instance()._backends
        self.addCleanup(backends.pop, 'validated_asr', None)
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=klass):
            self.assertEqual('validated_asr',
                             TranscriberBackendManager._backend_for_model_key('huggingface:org/x'))
        self.assertIs(klass, backends['validated_asr'])

    def test_the_engines_of_the_app_derive_from_its_own_models(self):
        """Four classes were imported by module, beside a priority list by name (2026-12-03)."""
        from unittest import mock
        with mock.patch.object(TranscriberBackendManager, '_backends', {}):
            manager = TranscriberBackendManager()
            manager._register_backends()
            self.assertEqual(['whisper', 'qwen_asr', 'nemo'], list(manager._backends),
                             'the order of declaration is the order of the static fallback')
            with mock.patch('wama.transcriber.backends.manager.resolve_auto_key',
                            side_effect=RuntimeError('no catalogue')), \
                    mock.patch.object(manager, 'check_availability', return_value={
                        'whisper': False, 'qwen_asr': True, 'nemo': True}), \
                    mock.patch('wama.common.backends.manager.backend_instance',
                               side_effect=lambda cls, *a, **kw: cls.name):
                self.assertEqual('qwen_asr', manager._get_best_backend())

    def test_a_module_level_list_is_read_and_its_case_does_not_decide(self):
        klass = _ValidatedBackend.make()
        M = TranscriberBackendManager
        self.assertEqual('org/Mixed-Case-ASR',
                         M.model_for_request(klass(), 'huggingface:org/mixed-case-asr'))
        self.assertIsNone(M.model_for_request(klass(), 'huggingface:org/other'), 'counter-check')


class ACatalogueModelNameSelectsItsEngineTest(TestCase):
    """Assistant test of 2026-09-28: the tool docstring listed whisper/vibevoice only, and an
    unknown `backend` fell back to the best engine — a request made for Qwen3-ASR by its catalogue
    name would have been transcribed by WHISPER, with no error anywhere. Since 2026-09-30 (route
    F4b ⑦) the engine is RESOLVED through the catalogue (the model carries its engine), and a
    model nothing can run is REFUSED, never replaced."""

    def setUp(self):
        from wama.transcriber.catalogue_fixtures import transcription_catalogue
        transcription_catalogue()

    def _resolved(self, name):
        from unittest import mock
        manager = TranscriberBackendManager()
        manager._register_backends()
        availability = {n: True for n in manager._backends}
        with mock.patch.object(manager, 'check_availability', return_value=availability), \
                mock.patch.object(manager, '_get_best_backend', return_value='FALLBACK'):
            manager._instances = {}
            backend = manager.get_backend(name)
        return backend if backend == 'FALLBACK' else backend.name

    def test_a_catalogue_key_or_model_id_reaches_its_engine(self):
        self.assertEqual('qwen_asr', self._resolved('transcriber:qwen3-asr-1.7b'))
        self.assertEqual('qwen_asr', self._resolved('qwen3-asr-0.6b'))

    def test_engine_names_are_unchanged_and_an_unknown_model_is_refused_not_replaced(self):
        self.assertEqual('whisper', self._resolved('whisper'))
        with self.assertRaisesMessage(RuntimeError, 'aucun backend de transcription'):
            self._resolved('does-not-exist')

    def test_the_requested_MODEL_reaches_the_load_not_only_its_engine(self):
        """The worker called `backend.load()` with no model: asking for the 0.6B loaded the 1.7B."""
        from wama.common.backends.qwen_asr_backend import QwenASRBackend
        qwen = QwenASRBackend()
        M = TranscriberBackendManager
        self.assertEqual('qwen3-asr-0.6b', M.model_for_request(qwen, 'transcriber:qwen3-asr-0.6b'))
        self.assertIsNone(M.model_for_request(qwen, 'qwen_asr'), 'an engine name keeps the default')
        self.assertIsNone(M.model_for_request(qwen, None))
        self.assertEqual('Qwen/Qwen3-ASR-0.6B', QwenASRBackend.repo_id_for('qwen3-asr-0.6b'))
        self.assertEqual('Qwen/Qwen3-ASR-1.7B', QwenASRBackend.repo_id_for(None))

    def test_a_catalogue_request_served_by_its_engine_is_not_reported_as_a_fallback(self):
        """Item 737 (2026-09-28) was told « indisponible — repli sur Qwen3-ASR » while Qwen3-ASR
        served it: the worker compared the request with the engine NAME."""
        from wama.common.backends.qwen_asr_backend import QwenASRBackend
        from wama.common.backends.whisper_backend import WhisperBackend
        M = TranscriberBackendManager
        self.assertTrue(M.honours(QwenASRBackend(), 'transcriber:qwen3-asr-1.7b'))
        self.assertTrue(M.honours(QwenASRBackend(), 'qwen_asr'))
        self.assertFalse(M.honours(WhisperBackend(), 'transcriber:qwen3-asr-1.7b'))


class TheToolDoorKnowsTheEnginesTest(TestCase):
    """Second finding of the same assistant test: the tool door answered « valides : auto » — the
    schema renders « auto » statically and the browser appends the engines, so the door took the
    prefix for the whole domain and refused ANY explicit engine, Whisper included.
    Since 2026-10-07 (one rule for every app, REMOVAL_LEDGER R108): no prefix, no door domain —
    the door refuses nothing, the LAUNCH refuses what nothing serves, the assistant discovers the
    models through `list_ai_models` instead of an enum."""

    def setUp(self):
        from wama.transcriber.catalogue_fixtures import transcription_catalogue
        transcription_catalogue('transcriber:whisper', 'transcriber:qwen3-asr-1.7b',
                                'huggingface:microsoft/VibeVoice-ASR-HF')

    def test_engines_and_keys_pass_the_door_nonsense_is_refused_at_launch(self):
        from wama.common.utils.param_schema import invalid_choice_values, schema_for_app
        from wama.transcriber.backends.manager import TranscriberBackendManager
        schema = schema_for_app('transcriber')
        for value in ('auto', 'whisper', 'qwen_asr', 'transcriber:qwen3-asr-1.7b', 'qwen3-asr-9b'):
            with self.subTest(value=value):
                self.assertEqual({}, invalid_choice_values(schema, {'backend': value}))
        with self.assertRaisesMessage(RuntimeError, 'aucun backend de transcription'):
            TranscriberBackendManager.get_instance().get_backend('qwen3-asr-9b')

    def test_the_assistant_discovers_the_models_instead_of_an_enum(self):
        from django.contrib.auth import get_user_model
        from wama.tool_api import list_ai_models, tool_input_schema
        self.assertNotIn('enum', tool_input_schema('add_to_transcriber')['properties']['backend'])
        user = get_user_model().objects.create_user('asr_discovery', password='x')
        keys = {m['key'] for m in list_ai_models(user, task='transcription')['models']}
        self.assertTrue({'transcriber:whisper', 'transcriber:qwen3-asr-1.7b'} <= keys, keys)


class TranscriberEvaluationTest(TestCase):

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.user = User.objects.create_user('transcriber_evaluation', password='x')
        self.client.force_login(self.user)

    def _transcript(self, text='le chat dort sur le tapis oui je crois', **kw):
        fields = {'audio': 'users/0/transcriber/input/fictif.wav', 'status': 'SUCCESS',
                  'used_backend': 'whisper', 'model_key': 'transcriber:whisper', 'text': text,
                  'segments_json': [{'text': text, 'start_time': 0.0, 'end_time': 4.0}]}
        fields.update(kw)
        return Transcript.objects.create(user=self.user, **fields)

    def _attach(self, item, content=SRT_REFERENCE, name='reference.srt'):
        return self.client.post(f'/common/api/result-reference/transcriber/element/{item.pk}/',
                                {'file': SimpleUploadedFile(name, content.encode('utf-8'))}).json()

    def test_the_asr_output_is_measured_against_an_srt_reference(self):
        answer = self._attach(self._transcript())
        wer = answer['item']['metrics'][0]
        self.assertTrue(answer['ok'])
        self.assertEqual(('wer', 1, 10), (wer['metric'], wer['deletions'], wer['reference_length']),
                         '« euh » is spoken in the reference and missing from the output')
        self.assertEqual('transcriber:whisper', answer['item']['model_key'])
        self.assertEqual({'format': 'srt', 'turns': 2, 'timed': True, 'windows': 0,
                          'outside_speech': 0}, answer['item']['reading'])

    def test_a_human_correction_never_changes_what_is_measured(self):
        """The correction overwrites `text` — the MEASURE must keep reading the ASR output."""
        from wama.common.services.result_evaluation import evaluate, item_evaluation
        item = self._transcript()
        self._attach(item)
        item.refresh_from_db()                     # the reference was posted through the API
        before = item_evaluation('transcriber', item)['metrics'][0]['value']
        item.text = 'le chat dort sur le tapis oui euh je crois'
        item.corrected_segments_json = [{'text': item.text}]
        item.save()
        evaluate('transcriber', item)
        self.assertEqual(before, item_evaluation('transcriber', item)['metrics'][0]['value'])

    def test_a_sonal_docx_is_a_reference_too(self):
        from docx import Document
        import io
        document = Document()
        for line in ('Entretien exporté depuis Sonal (v.2.1)', '1 - 00:00 > 00:04 [ Thème]',
                     'Titre ajouté par l’utilisateur', 'Speaker 1 :',
                     'Le chat dort sur le tapis oui je crois'):
            document.add_paragraph(line)
        buffer = io.BytesIO()
        document.save(buffer)
        item = self._transcript()
        answer = self.client.post(
            f'/common/api/result-reference/transcriber/element/{item.pk}/',
            {'file': SimpleUploadedFile('sonal.docx', buffer.getvalue())}).json()
        self.assertEqual(0.0, answer['item']['metrics'][0]['value'],
                         'the extract title and the export header are not speech')
        self.assertEqual(2, answer['item']['reading']['outside_speech'])

    PARTIAL_SONAL = ('Entretien exporté depuis Sonal (v.2.1)\n'
                     '1 - 00:00 > 00:05 [ Thème]\nSpeaker 1 :\nLe chat dort.\n'
                     '2 - 00:05 > 00:10 [ Thème]\n')

    def test_an_extract_left_empty_in_the_reference_is_not_counted_against_the_engine(self):
        """Sonal extract 2 is empty: what the engine heard there has nothing to face (lot #489)."""
        item = self._transcript('le chat dort bruit entendu ailleurs', segments_json=[
            {'text': 'le chat dort', 'start_time': 0.0, 'end_time': 3.0},
            {'text': 'bruit entendu ailleurs', 'start_time': 6.0, 'end_time': 9.0}])
        answer = self._attach(item, self.PARTIAL_SONAL, 'sonal.txt')
        wer = answer['item']['metrics'][0]
        self.assertEqual((0.0, 0), (wer['value'], wer['insertions']))
        reading = answer['item']['reading']
        self.assertEqual(1, reading['empty_windows'])
        self.assertEqual({'spans': 1, 'segments_kept': 1, 'segments': 2}, reading['restricted'])
        self.assertNotIn('covered_spans', reading, 'the spans serve the measure, not the display')

    def test_an_untimed_result_is_measured_whole_and_says_so(self):
        item = self._transcript('le chat dort bruit entendu ailleurs', segments_json=[
            {'text': 'le chat dort bruit entendu ailleurs', 'start_time': None, 'end_time': None}])
        answer = self._attach(item, self.PARTIAL_SONAL, 'sonal.txt')
        self.assertEqual(3, answer['item']['metrics'][0]['insertions'])
        self.assertIsNone(answer['item']['reading']['restricted'])

    def test_a_replayed_transcription_forgets_the_measure_and_keeps_the_reference(self):
        """The measure described the result that is erased. Since the card carries a pipeline
        (2026-10-03) the result is erased when the TRANSCRIPTION process is replayed — in its
        glue — no longer at the launcher's click: a launch that only replays the summary keeps
        the text AND its measure."""
        from unittest import mock
        from wama.common.services.result_evaluation import item_evaluation
        from wama.transcriber import workers
        from wama.transcriber.views import _reset_for_relaunch
        item = self._transcript()
        self._attach(item)
        item.refresh_from_db()
        text = item.text
        _reset_for_relaunch(item)
        item.save()
        self.assertEqual(text, item.text, 'the click erases nothing the launch may keep')
        # The transcription process starts: its previous result goes, whatever happens next.
        with mock.patch.object(workers, 'get_backend', side_effect=RuntimeError('stop here')), \
                self.assertRaises(Exception):
            workers._transcribe_step(item, mock.MagicMock())
        workers._release_run(item.pk)
        item.refresh_from_db()
        view = item_evaluation('transcriber', item)
        self.assertTrue(view['pending'], 'the reference waits for the new result')
        self.assertEqual(('', ''), (item.model_key, item.text))

    def _import(self, item, content, name):
        return self.client.post(f'/common/api/result-import/transcriber/{item.pk}/',
                                {'file': SimpleUploadedFile(name, content)}).json()

    def test_an_existing_timed_result_becomes_the_card_result_and_is_compared(self):
        """The other tool's transcription is measured like a model — the comparison the lab needs."""
        from wama.common.services.result_evaluation import batch_evaluation
        from wama.transcriber.models import TranscriptSegment
        whisper = self._transcript()
        external = self._transcript(text='', status='PENDING')
        answer = self._import(external, SRT_REFERENCE.encode(), 'autre_outil.srt')
        self.assertTrue(answer['ok'], answer)
        external.refresh_from_db()
        self.assertEqual(('SUCCESS', 'external:autre_outil', 'externe'),
                         (external.status, external.model_key, external.used_backend))
        self.assertEqual(2, TranscriptSegment.objects.filter(transcript=external).count(),
                         'a timed document is written like an ASR output (rows, hence SRT)')
        reference = SimpleUploadedFile('ref.srt', SRT_REFERENCE.encode())
        from wama.common.services.result_evaluation import attach_reference
        attach_reference('transcriber', [whisper, external], reference)
        summary = batch_evaluation('transcriber', [whisper, external])
        self.assertEqual(['external:autre_outil', 'transcriber:whisper'],
                         [m['model_key'] for m in summary['models']],
                         'identical to the reference: the external result ranks first')
        self.assertTrue(summary['comparable'])

    def test_an_untimed_result_invents_no_time(self):
        from wama.transcriber.models import TranscriptSegment
        item = self._transcript(text='', status='PENDING')
        answer = self._import(item, 'Titre\nSpeaker 0:\nBonjour à tous.\n'.encode(), 'outil.txt')
        self.assertTrue(answer['ok'], answer)
        item.refresh_from_db()
        self.assertEqual([{'speaker_id': 'SPEAKER_00', 'start_time': None, 'end_time': None,
                           'text': 'Bonjour à tous.'}], item.segments_json)
        self.assertFalse(TranscriptSegment.objects.filter(transcript=item).exists())

    def test_a_document_without_speech_is_refused_and_left_nowhere(self):
        item = self._transcript()
        answer = self.client.post(f'/common/api/result-import/transcriber/{item.pk}/',
                                  {'file': SimpleUploadedFile('vide.srt', b'WEBVTT\n')})
        self.assertEqual(400, answer.status_code)
        self.assertIn('aucune parole', answer.json()['reason'])
        item.refresh_from_db()
        self.assertFalse(item.work_result.name)

    def _relaunch(self, item):
        """▶ on a card : the pipeline task, as the launcher sends it. The skeleton opens with
        `close_old_connections()` (Celery hygiene) — it would close the TEST connection."""
        from unittest.mock import patch
        from wama.transcriber import workers
        from wama.transcriber.models import Transcript
        from wama.transcriber.views import _task_for
        # No optional process : the card is up to date, so ▶ asks for its result AGAIN — the
        # import is replayed (with an option pending, only that option would run).
        Transcript.objects.filter(pk=item.pk).update(
            status='RUNNING', enable_diarization=False, generate_summary=False,
            verify_coherence=False)
        with patch('wama.common.utils.task_skeleton.close_old_connections'), \
                patch.object(workers, 'get_backend') as engine, \
                patch.object(workers, '_import_document',
                             side_effect=workers._import_document) as imported:
            _task_for(item).run(item.pk)
        item.refresh_from_db()
        return engine, imported

    def test_relaunching_a_card_with_an_existing_result_REIMPORTS_it(self):
        from wama.transcriber.views import _task_for
        from wama.transcriber.workers import transcribe, transcribe_without_preprocessing
        item = self._transcript()
        self.assertIs(transcribe_without_preprocessing, _task_for(item))
        self._import(item, SRT_REFERENCE.encode(), 'autre.srt')
        item.refresh_from_db()
        self.assertIs(transcribe, _task_for(item), 'one task : the PIPELINE picks « import »')
        engine, imported = self._relaunch(item)
        self.assertEqual('SUCCESS', item.status, item.error_message)
        self.assertEqual(1, imported.call_count, 'the import glue is played')
        engine.assert_not_called()            # ▶ must not run the ASR in place of the existing result
        self.assertTrue(item.model_key.startswith('external:'))

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                           'LOCATION': 'transcriber-agreement-tests'}})
    def test_engines_on_the_same_audio_are_compared_without_reference(self):
        """M1 on timed segments, both ways; an untimed existing result is « not compared »."""
        from wama.common.services.result_evaluation import batch_agreement
        audio = 'users/0/transcriber/input/meme_audio.wav'
        whisper = self._transcript('le chat dort sur le tapis', audio=audio,
                                   segments_json=[{'text': 'le chat dort sur le tapis',
                                                   'start_time': 0.0, 'end_time': 3.0}])
        other = self._transcript('le chien dort sur le tapis', audio=audio,
                                 model_key='huggingface:microsoft/VibeVoice-ASR-HF',
                                 segments_json=[{'text': 'le chien dort sur le tapis',
                                                 'start_time': 0.0, 'end_time': 3.0}])
        untimed = self._transcript('le chat dort', audio=audio, model_key='external:outil',
                                   segments_json=[{'text': 'le chat dort', 'start_time': None,
                                                   'end_time': None}])
        group = batch_agreement('transcriber', [whisper, other, untimed])['groups'][0]
        by_key = {e['model_key']: e for e in group['engines']}
        self.assertGreater(by_key['transcriber:whisper']['isolation'], 0)
        self.assertEqual(by_key['transcriber:whisper']['isolation'],
                         by_key['huggingface:microsoft/VibeVoice-ASR-HF']['isolation'], 'symmetric')
        self.assertIsNone(by_key['external:outil']['isolation'])
        self.assertEqual((3, 1), (group['pairs'], group['comparable_pairs']))
        self.assertIsNone(batch_agreement('transcriber', [whisper, self._transcript(
            audio='users/0/transcriber/input/autre.wav')]), 'different audios: nothing to compare')

    # ── Étage A de l'alignement : un texte sans temps s'ancre sur les mots de l'ASR ──────────
    AUDIO = 'users/0/transcriber/input/entretien_fictif.wav'
    WORDS = [{'word': ' ' + w, 'start': s, 'end': e, 'probability': 0.9}
             for w, s, e in (('le', 0.0, 0.2), ('chien', 0.2, 0.6), ('dort', 0.6, 1.0),
                             ('oui', 2.0, 2.3), ('je', 2.3, 2.5), ('crois', 2.5, 3.0))]
    SONAL = ('Entretien exporté depuis Sonal (v.2.1)\n1 - 00:00 > 00:05 [ Thème]\n'
             'Titre ajouté par l’utilisateur\nSpeaker 1 :\nLe chat dort.\nSpeaker 2 :\n'
             'Oui euh je crois.\n')

    def _whisper_card(self):
        return self._transcript('le chien dort oui je crois', audio=self.AUDIO,
                                segments_json=[{'text': 'le chien dort oui je crois',
                                                'start_time': 0.0, 'end_time': 3.0,
                                                'words': self.WORDS}])

    def test_an_untimed_existing_result_is_anchored_on_a_sibling_asr(self):
        from wama.transcriber.models import TranscriptSegment
        self._whisper_card()
        imported = self._transcript('', status='PENDING', audio=self.AUDIO, segments_json=None)
        answer = self._import(imported, self.SONAL.encode(), 'export_sonal.txt')
        self.assertTrue(answer['ok'], answer)
        imported.refresh_from_db()
        first, second = imported.segments_json
        self.assertEqual((0.0, 1.0), (first['start_time'], first['end_time']))
        self.assertEqual('estimated', first['words'][1]['timing'], '« chat » where « chien » was heard')
        self.assertEqual((2.0, 3.0), (second['start_time'], second['end_time']))
        self.assertEqual('interpolated', second['words'][1]['timing'], '« euh » was not heard')
        self.assertEqual(2, TranscriptSegment.objects.filter(transcript=imported).count(),
                         'anchored = timed: written like an ASR output')

    def test_a_card_anchors_on_its_OWN_asr_before_the_import_replaces_it(self):
        card = self._whisper_card()
        self._import(card, self.SONAL.encode(), 'export_sonal.txt')
        card.refresh_from_db()
        self.assertEqual(0.0, card.segments_json[0]['start_time'])
        self.assertTrue(card.model_key.startswith('external:'))

    def test_relaunching_keeps_the_anchors_and_reimports_with_times(self):
        from unittest.mock import patch
        from wama.transcriber import workers
        from wama.transcriber.views import _reset_for_relaunch
        card = self._whisper_card()
        self._import(card, self.SONAL.encode(), 'export_sonal.txt')
        card.refresh_from_db()
        _reset_for_relaunch(card)
        card.save()
        with patch.object(workers, '_align_document', return_value={'skipped': 'test'}) as aligned:
            self._relaunch(card)
        self.assertEqual('SUCCESS', card.status, card.error_message)
        aligned.assert_called_once()                  # stage B : the process that follows the import
        self.assertEqual((2.0, 3.0), (card.segments_json[1]['start_time'],
                                      card.segments_json[1]['end_time']))

    def test_the_transcriber_declares_the_capability_that_opens_the_port(self):
        from wama.common.app_registry import studio_node_ports
        ports = {p['id']: p for p in studio_node_ports('transcriber')['inputs']}
        self.assertIn('reference_result', ports)
        self.assertEqual(['document'], ports['reference_result']['types'])

    # ── Étage B : l'aligneur acoustique du catalogue reprend ce que l'étage A a estimé ─────────
    def _aligner_in_catalogue(self, languages=('fr',)):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(
            model_key='transcriber:wav2vec2-fr-aligner', name='aligneur', source='transcriber',
            platform_ref='huggingface:org/aligneur', capabilities={'task': 'alignment', 'languages': list(languages)},
            composition={'runtime': {'engine': 'transformers'}})

    def _queued_by(self, act):
        """The TASKS a gesture puts in a queue once its transaction is saved. What it does on the spot (the
        versions of the card that follow, 2026-12-28) is not one."""
        from unittest.mock import patch
        queued = []
        with patch('celery.app.task.Task.apply_async', autospec=True,
                   side_effect=lambda task, *args, **options: queued.append(task.name)), \
                self.captureOnCommitCallbacks(execute=True):
            act()
        return queued

    def _anchored_import(self):
        card = self._whisper_card()
        card.language = 'fr'
        card.save()
        imported = self._transcript('', status='PENDING', audio=self.AUDIO, segments_json=None)
        scheduled = self._queued_by(lambda: self._import(imported, self.SONAL.encode(), 'export_sonal.txt'))
        imported.refresh_from_db()
        return imported, scheduled

    def _run_alignment(self, item, heard):
        """Runs the stage-B task with a fake acoustic model that hears `heard` ({word: (s, e)})."""
        from unittest.mock import patch
        from wama.common.backends.forced_alignment_base import AlignedWord
        from wama.transcriber.workers import _align_document

        class FakeAligner:
            sample_rate, max_audio_seconds = 16000, 60.0
            loaded = None

            def load(self, repo):
                FakeAligner.loaded = repo
                return True

            def unload(self):
                pass

            def align(self, wave, words):
                start = wave          # the fake decoder hands over the window START
                return [AlignedWord(heard[w][0] - start, heard[w][1] - start, 0.7)
                        if w in heard else None for w in words]

        with patch('wama.common.backends.manager.backend_for_model', return_value=FakeAligner), \
                patch('wama.common.utils.audio_decode.decode_window',
                      side_effect=lambda path, sr, start, duration: (start, sr)), \
                patch('wama.model_manager.services.select_model',
                      side_effect=lambda **kw: __import__('wama.model_manager.models', fromlist=['x'])
                      .AIModel.objects.filter(model_key__in=kw['candidates']).first()):
            outcome = _align_document(item)
        item.refresh_from_db()
        return outcome, FakeAligner.loaded

    def test_an_anchored_import_queues_nothing_the_alignment_waits_for_the_launch(self):
        imported, scheduled = self._anchored_import()
        self.assertEqual('fr', imported.language, 'the language heard by the sibling ASR')
        self.assertEqual([], scheduled, 'stage B is the « align » process of the card, at launch')

    def test_whisper_heard_for_anchors_is_named_to_the_route_before_it_loads(self):
        """2026-12-12 (inventory of the GPU steps after `d2e07c6f6`) : with no transcription to
        anchor on, the alignment loads Whisper — a model that is NOT the card's. It is named to the
        route first (`ctx.ensure_model`), so the step waits for its room like every other step."""
        from unittest.mock import MagicMock, patch
        from wama.transcriber import workers
        from wama.transcriber.backends.manager import DEFAULT_MODEL_KEY
        item = self._transcript(text='', status='PENDING')
        item.segments_json = [{'text': 'bonjour', 'start_time': None}]
        order = []
        ctx = MagicMock()
        ctx.ensure_model.side_effect = lambda key: order.append(('named', key))
        whisper = MagicMock()
        whisper.load.side_effect = lambda: order.append(('loaded', 'whisper')) or False
        with patch.object(workers, '_needs_acoustic_alignment', return_value=True), \
                patch.object(workers, '_anchor_words_for', return_value=([], '', '')), \
                patch.object(workers, 'get_backend', return_value=whisper), \
                patch.object(type(item), 'audio', MagicMock(path='/nowhere.wav')):
            with self.assertRaises(RuntimeError):
                workers._align_document(item, ctx)
        self.assertEqual([('named', DEFAULT_MODEL_KEY), ('loaded', 'whisper')], order)
        # Loaded : it hears the languages of the card, reads the stop, and teaches no speed (2026-12-30).
        whisper.load.side_effect = None
        ctx.unusual_pace = False
        with patch.object(workers, '_needs_acoustic_alignment', return_value=True), \
                patch.object(workers, '_anchor_words_for', return_value=([], '', '')), \
                patch.object(workers, 'get_backend', return_value=whisper), \
                patch.object(workers, '_language_plan', return_value=('multi', None, 'fr')), \
                patch.object(workers, '_transcribe_maybe_chunked', return_value=MagicMock(
                    success=True, segments=[], by_sentence=True)) as heard, \
                patch.object(type(item), 'audio', MagicMock(path='/nowhere.wav')):
            with self.assertRaisesMessage(RuntimeError, 'aucun mot horodaté'):
                workers._align_document(item, ctx)
        given = heard.call_args.args[3]
        self.assertEqual((True, 'fr', True),
                         (given['multilingual'], given['fallback_language'], ctx.unusual_pace))
        given['progress_callback'](0.5)
        ctx.check_current.assert_called_once_with()
        # The aligner WAITS (installed, or no room on the card) : what was heard is kept, the task coming back
        # does not listen to the whole audio again (2026-12-30).
        from wama.common.backends.speech_to_text_base import TranscriptionResult, TranscriptionSegment
        from wama.common.services import acoustic_alignment
        from wama.common.utils.task_skeleton import ServiceNotReady
        said = TranscriptionResult(success=True, text='bonjour', language='fr', segments=[TranscriptionSegment(
            speaker_id='', start_time=1.0, end_time=2.0, text='bonjour',
            words=[{'word': 'bonjour', 'start': 1.0, 'end': 2.0}])])
        with patch.object(workers, '_needs_acoustic_alignment', return_value=True), \
                patch.object(workers, '_anchor_words_for', return_value=([], '', '')), \
                patch.object(workers, 'get_backend', return_value=whisper), \
                patch.object(workers, '_language_plan', return_value=('single', 'fr', None)), \
                patch.object(workers, '_transcribe_maybe_chunked', return_value=said) as heard, \
                patch.object(acoustic_alignment, 'refine', side_effect=ServiceNotReady('installing')), \
                patch.object(type(item), 'audio', MagicMock(path='/nowhere.wav')):
            for _delivery in range(2):
                with self.assertRaises(ServiceNotReady):
                    workers._align_document(item, ctx)
        self.assertEqual((1, 1.0), (heard.call_count, item.segments_json[0]['start_time']))

    def test_a_timed_import_schedules_nothing(self):
        item = self._transcript(text='', status='PENDING')
        self.assertEqual([], self._queued_by(lambda: self._import(item, SRT_REFERENCE.encode(), 'autre.srt')))

    def test_only_estimated_words_are_realigned_by_the_catalogue_aligner(self):
        self._aligner_in_catalogue()
        imported, _ = self._anchored_import()
        outcome, repo = self._run_alignment(imported, {'chat': (0.25, 0.55), 'euh': (2.3, 2.4)})
        self.assertEqual('transcriber:wav2vec2-fr-aligner', outcome['model_key'], outcome)
        self.assertEqual('org/aligneur', repo, 'the repository comes from the catalogue')
        chat = imported.segments_json[0]['words'][1]
        self.assertEqual((0.25, 0.55, 'aligned'), (chat['start'], chat['end'], chat['timing']))
        le = imported.segments_json[0]['words'][0]
        self.assertEqual((0.0, 0.2, 'exact'), (le['start'], le['end'], le['timing']))
        self.assertEqual(2, outcome['aligned'])

    def test_no_aligner_for_the_language_keeps_the_estimates(self):
        self._aligner_in_catalogue(languages=('de',))
        imported, _ = self._anchored_import()
        before = imported.segments_json
        outcome, repo = self._run_alignment(imported, {'chat': (0.25, 0.55)})
        self.assertEqual('aucun aligneur', outcome.get('skipped'))
        self.assertIsNone(repo)
        self.assertEqual(before, imported.segments_json)

    def test_the_same_engine_with_different_settings_gives_two_rows_in_the_batch_line(self):
        """Batches #442/#443 (2026-09-25): Whisper with and without audio preprocessing came out as
        ONE row — the comparison the batch was made for was invisible."""
        from wama.common.services.result_evaluation import attach_reference, batch_evaluation
        audio = 'users/0/transcriber/input/meme_audio_reglages.wav'
        plain = self._transcript('le chat dort sur le tapis oui je crois', audio=audio)
        cleaned = self._transcript('le chat dort sur le tapis oui euh je crois', audio=audio,
                                   preprocess_audio=True)
        attach_reference('transcriber', [plain, cleaned],
                         SimpleUploadedFile('ref.srt', SRT_REFERENCE.encode()))
        rows = batch_evaluation('transcriber', [plain, cleaned])['models']
        self.assertEqual(2, len(rows))
        labels = sorted(r['model_label'] for r in rows)
        self.assertTrue(all('Prétraitement audio' in label for label in labels), labels)
        self.assertEqual(['Prétraitement audio : non', 'Prétraitement audio : oui'],
                         sorted(label.split(' · ', 1)[1] for label in labels))
        self.assertEqual(0.0, rows[0]['rates']['wer'], 'the preprocessed text is the exact one')

    def test_a_card_holding_both_states_of_a_setting_is_named_not_crashed_on(self):
        """2026-12-26 (several values of a pre-processing, « la voie 1 »): the source of a trial plan
        holds a LIST in the setting — before its best version exists it is a configuration like
        another, named « oui + non »; the list was looked up as a key of the choices (TypeError).
        The list is read back from the card's own column (JSON since migration 0043)."""
        from wama.common.services.result_evaluation import _configurations, evaluation_spec
        from wama.transcriber.management.commands.asr_eval_corpus import _held
        from wama.transcriber.views import _task_for
        from wama.transcriber.workers import transcribe
        audio = 'users/0/transcriber/input/meme_audio_plan.wav'
        source = self._transcript(audio=audio)
        plain = self._transcript(audio=audio)
        type(source).objects.filter(pk=source.pk).update(preprocess_audio=[True, False])
        source.refresh_from_db()
        labels = {pk: label for pk, (_key, label) in _configurations(
            evaluation_spec('transcriber'), [source, plain]).items()}
        self.assertTrue(labels[source.pk].endswith('Prétraitement audio : oui + non'), labels)
        self.assertTrue(labels[plain.pk].endswith('Prétraitement audio : non'), labels)
        # The task of a card that holds both: never the one that first resets the setting to false.
        self.assertIs(transcribe, _task_for(source))
        self.assertEqual(('oui+non', 'non', 'auto+off'), (_held([True, False]), _held(False),
                                                         _held(['auto', 'off'])))

    def test_settings_that_do_not_change_the_words_do_not_split_the_line(self):
        from wama.common.services.result_evaluation import attach_reference, batch_evaluation
        audio = 'users/0/transcriber/input/meme_audio_resume.wav'
        a = self._transcript(audio=audio)
        b = self._transcript(audio=audio, generate_summary=True)
        attach_reference('transcriber', [a, b], SimpleUploadedFile('ref.srt', SRT_REFERENCE.encode()))
        rows = batch_evaluation('transcriber', [a, b])['models']
        self.assertEqual(1, len(rows))
        self.assertNotIn('·', rows[0]['model_label'])
