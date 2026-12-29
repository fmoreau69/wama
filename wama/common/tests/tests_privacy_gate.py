"""The PRIVACY GATE before a remote model (ROADMAP §16.4bis, decisions of 2026-10-28).

What is held here : by default a commercial cloud gets PSEUDONYMS and the answer comes back with
the real values (streamed or not, tool calls staying valid JSON), while the private and sovereign
clouds get the text as is ; the user's choice per hosting level overrides the defaults ; a value
the detector missed elsewhere is replaced too ; the same data keeps the same pseudonym ; when the
detection cannot run, NOTHING is sent (`CloudAccessRefused`, 503) ; the profile shows one row per
hosting level and stores only known levels and gestures.
"""
import re
import wave
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

NAMES = ('Marie Dupont', 'anne.leroy@exemple.fr')


def _fake_detect(segments, language='', **kwargs):
    """A deterministic detector : finds the FIRST occurrence of each known value only — so the
    gate's propagation to the other occurrences is what the tests observe."""
    frames = []
    for index, text in enumerate(segments):
        found = []
        for value in NAMES:
            at = text.find(value)
            if at >= 0:
                label = 'EMAIL_ADDRESS' if '@' in value else 'PERSON'
                found.append({'label': label, 'span': [at, at + len(value)], 'conf': 0.9})
        if found:
            frames.append({'i': index, 'd': found})
    return {'frames': frames, 'unavailable': [], 'language': language}


class GateTestCase(SimpleTestCase):

    def setUp(self):
        from wama.common.privacy import gate
        gate._cache.clear()
        patcher = mock.patch('wama.common.privacy.service_client.detect_segments',
                             side_effect=_fake_detect)
        self.detect = patcher.start()
        self.addCleanup(patcher.stop)
        language = mock.patch('wama.common.utils.text_language.detect_text_language',
                              return_value='fr')
        language.start()
        self.addCleanup(language.stop)

    def _gate(self, gesture='pseudonymize'):
        from wama.common.privacy.gate import Gate
        return Gate(gesture, 'Test')


class PseudonymizationTest(GateTestCase):

    def test_values_become_numbered_pseudonyms_and_come_back_in_the_answer(self):
        gate = self._gate()
        sent = gate.outgoing([
            {'role': 'system', 'content': 'Tu es WAMA.'},
            {'role': 'user', 'content': 'Écris à Marie Dupont (anne.leroy@exemple.fr).'},
        ])
        self.assertEqual('Tu es WAMA.', sent[0]['content'])
        self.assertEqual('Écris à [PERSONNE_1] ([EMAIL_1]).', sent[1]['content'])
        answer = gate.incoming('Bonjour [PERSONNE_1], réponse envoyée à personne_1 et [EMAIL_1].')
        self.assertEqual('Bonjour Marie Dupont, réponse envoyée à Marie Dupont et '
                         'anne.leroy@exemple.fr.', answer)

    def test_an_occurrence_the_detector_missed_is_replaced_too(self):
        """The fake detector sees only the first « Marie Dupont » of a text."""
        sent = self._gate().outgoing_texts(['Marie Dupont, puis encore Marie Dupont.'])
        self.assertEqual(['[PERSONNE_1], puis encore [PERSONNE_1].'], sent)

    def test_a_person_in_a_file_name_is_replaced_and_a_tool_name_is_not(self):
        """« Marie_Dupont_ville.wdat » (Fabien, 2026-12-26): the detector does not read a person through
        underscores; the text is read again with spaces, and only a PERSON of that reading is kept."""
        tool = {'label': 'ID_NUMBER', 'span': [0, 9], 'conf': 0.9}

        def detect(segments, language='', **kwargs):
            answer = _fake_detect(segments, language)
            answer['frames'] += [{'i': i, 'd': [tool]} for i, text in enumerate(segments)
                                 if text == 'list user files']
            return answer
        self.detect.side_effect = detect
        gate = self._gate()
        sent = gate.outgoing_texts(['{"names": ["Marie_Dupont_ville.wdat"]}', 'list_user_files'])
        self.assertEqual(['{"names": ["[PERSONNE_1]_ville.wdat"]}', 'list_user_files'], sent)
        self.assertEqual('Marie_Dupont_ville.wdat', gate.incoming('[PERSONNE_1]_ville.wdat'))
        self.assertEqual(1, self.detect.call_count)

    def test_a_surname_alone_in_a_file_name_is_replaced_and_a_name_of_code_is_not(self):
        """Measured on the installed detectors (2026-12-26) : read again with spaces, « Dupont_ville.wdat » is a
        PLACE, « Leroy_nuit_02.wdat » a person of one word — and « claude_code » too, which must go out."""
        said = {'Dupont ville.wdat': ('LOCATION', 0, 17), 'essai Leroy nuit.csv': ('PERSON', 6, 11),
                'Dubois 02.parquet': ('PERSON', 0, 6), 'bernard bilan.pptx': ('PERSON', 0, 7),
                'essai Petit.xyz': ('PERSON', 6, 11), 'S01 Martin.2024.csv': ('PERSON', 4, 10),
                **{f'claude code{end}': ('PERSON', 0, 6) for end in ('', '.py', '.ts', '.run')}}

        def detect(segments, language='', **kwargs):
            return {'unavailable': [], 'frames': [
                {'i': i, 'd': [{'label': said[t][0], 'span': list(said[t][1:]), 'conf': .9}]}
                for i, t in enumerate(segments) if t in said]}
        self.detect.side_effect = detect
        sent = self._gate().outgoing_texts(
            ['Dupont_ville.wdat', 'essai_Leroy_nuit.csv', 'Dubois_02.parquet', 'S01_Martin.2024.csv',
             'claude_code', 'claude_code.py', 'claude_code.ts', 'claude_code.run', 'bernard_bilan.pptx',
             'essai_Petit.xyz'])
        self.assertEqual(['[ADRESSE_1]', 'essai_[PERSONNE_1]_nuit.csv', '[PERSONNE_2]_02.parquet',
                          'S01_[PERSONNE_3].2024.csv', 'claude_code', 'claude_code.py', 'claude_code.ts',
                          'claude_code.run', '[PERSONNE_4]_bilan.pptx', 'essai_[PERSONNE_5].xyz'], sent)

    def test_a_known_name_is_replaced_inside_a_folder_name_and_a_lower_case_word_is_not(self):
        gate = self._gate()
        for value in ('Leroy', 'claude'):
            gate._name(value, 'PERSON')
        self.assertEqual('[PERSON_1]_nuit_02 claude_code [PERSON_2]',
                         gate._propagate('Leroy_nuit_02 claude_code claude'))

    def test_a_long_line_of_underscores_is_read_at_once(self):
        from time import perf_counter
        from wama.common.privacy.gate import _file_names
        begun = perf_counter()
        self.assertEqual([], _file_names('Nom_Prenom' + '_' * 20000))
        self.assertLess(perf_counter() - begun, 1)

    def test_reading_again_never_replaces_less_than_the_first_reading(self):
        def detect(segments, language='', **kwargs):
            spans = {'Dupont_Marie_1985': 17, 'Dupont Marie 1985': 12}
            return {'unavailable': [], 'frames': [
                {'i': i, 'd': [{'label': 'PERSON', 'span': [0, spans[t]], 'conf': .9}]}
                for i, t in enumerate(segments)]}
        self.detect.side_effect = detect
        self.assertEqual(['[PERSONNE_1]'], self._gate().outgoing_texts(['Dupont_Marie_1985']))

    def test_the_same_data_keeps_its_pseudonym_across_messages_and_turns(self):
        history = ['Marie Dupont a écrit.', 'Bonjour.\n\nMarie Dupont relance.']
        first = self._gate().outgoing_texts(history)
        second = self._gate().outgoing_texts(history + ['Et anne.leroy@exemple.fr ?'])
        self.assertEqual(first, second[:2])
        self.assertIn('[PERSONNE_1]', second[1])

    def test_an_unknown_placeholder_and_ordinary_brackets_are_left_alone(self):
        gate = self._gate()
        gate.outgoing_texts(['Marie Dupont'])
        self.assertEqual('[PERSONNE_2] et [note]', gate.incoming('[PERSONNE_2] et [note]'))

    def test_a_tool_call_comes_back_as_valid_json_with_the_real_values(self):
        import json
        gate = self._gate()
        gate.outgoing_texts(['Envoie à Marie Dupont'])
        gate._backward['PERSONNE_1'] = 'Marie "la" Dupont'      # a value that needs escaping
        call = gate.incoming('{"tool": "send", "args": {"to": "[PERSONNE_1]"}}')
        self.assertEqual({'tool': 'send', 'args': {'to': 'Marie "la" Dupont'}}, json.loads(call))

    def test_occulting_puts_the_bare_label_and_never_restores(self):
        gate = self._gate('occult')
        self.assertEqual(['Écris à [PERSONNE].'], gate.outgoing_texts(['Écris à Marie Dupont.']))
        self.assertEqual('[PERSONNE] a répondu', gate.incoming('[PERSONNE] a répondu'))

    def test_the_cache_spares_a_second_detection_of_the_same_paragraph(self):
        self._gate().outgoing_texts(['Consigne longue.\n\nMarie Dupont'])
        self._gate().outgoing_texts(['Consigne longue.\n\nAutre chose'])
        detected = [seg for call in self.detect.call_args_list for seg in call.args[0]]
        self.assertEqual(1, detected.count('Consigne longue.'))


class StreamTest(GateTestCase):

    def test_a_pseudonym_cut_between_fragments_comes_back_whole(self):
        gate = self._gate()
        gate.outgoing_texts(['Marie Dupont'])
        shown = []
        relay = gate.stream(shown.append)
        for fragment in ('Bonjour [PERS', 'ONNE_', '1], comment ', 'allez-vous ?'):
            relay(fragment)
        gate.flush()
        self.assertEqual('Bonjour Marie Dupont, comment allez-vous ?', ''.join(shown))
        self.assertFalse(any('PERS' in piece for piece in shown), shown)

    def test_occulting_leaves_the_stream_untouched(self):
        gate = self._gate('occult')
        sink = mock.Mock()
        self.assertIs(sink, gate.stream(sink))


class DefaultsAndChoicesTest(SimpleTestCase):

    def _user(self, chosen=None):
        return mock.Mock(is_authenticated=True, profile=mock.Mock(cloud_privacy=chosen or {}))

    def test_by_default_only_a_commercial_cloud_is_gated(self):
        from wama.common.privacy.gate import privacy_gate
        for user in (None, self._user()):
            self.assertIsNone(privacy_gate(user, 'albert'))
            self.assertEqual('pseudonymize', privacy_gate(user, 'anthropic').gesture)
            self.assertEqual('pseudonymize', privacy_gate(user, 'claude_code').gesture)

    def test_the_user_choice_overrides_the_default_per_hosting_level(self):
        from wama.common.privacy.gate import privacy_gate
        user = self._user({'sovereign': 'occult', 'third_party': 'none'})
        self.assertEqual('occult', privacy_gate(user, 'albert').gesture)
        self.assertIsNone(privacy_gate(user, 'anthropic'))

    def test_an_unknown_stored_gesture_falls_back_to_the_default(self):
        from wama.common.privacy.gate import gesture_for
        self.assertEqual('pseudonymize', gesture_for(self._user({'third_party': 'x'}), 'third_party'))


class FailClosedTest(GateTestCase):

    def _call(self):
        from wama.common.utils.llm_utils import chat_with_source
        return chat_with_source('anthropic', 'claude-x',
                                [{'role': 'user', 'content': 'Écris à Marie Dupont.'}])

    def test_the_remote_model_receives_pseudonyms_and_the_caller_gets_real_values(self):
        with mock.patch('wama.common.utils.llm_utils.llm_chat',
                        return_value=('Message pour [PERSONNE_1].', None)) as llm:
            text, err = self._call()
        self.assertEqual('Écris à [PERSONNE_1].', llm.call_args.args[0][0]['content'])
        self.assertEqual(('Message pour Marie Dupont.', None), (text, err))

    def test_nothing_is_sent_when_the_detection_cannot_run(self):
        from wama.common.privacy.service_client import PrivacyUnavailable
        from wama.model_manager.services.cloud_models import CloudAccessRefused
        self.detect.side_effect = PrivacyUnavailable('délai dépassé (180 s)')
        with mock.patch('wama.common.utils.llm_utils.llm_chat') as llm, \
                self.assertRaises(CloudAccessRefused) as refused:
            self._call()
        llm.assert_not_called()
        self.assertEqual(503, refused.exception.status)
        self.assertIn('rien n\'a été envoyé', str(refused.exception))

    def test_nothing_is_sent_when_an_installed_detector_did_not_load(self):
        from wama.model_manager.services.cloud_models import CloudAccessRefused
        self.detect.side_effect = lambda segments, language='', **k: {
            'frames': [], 'unavailable': ['nlp:bardsai'], 'language': language}
        with mock.patch('wama.common.utils.llm_utils.llm_chat') as llm, \
                self.assertRaises(CloudAccessRefused):
            self._call()
        llm.assert_not_called()

    def test_a_sovereign_cloud_is_called_as_is_by_default(self):
        from wama.common.utils.llm_utils import chat_with_source
        with mock.patch('wama.common.utils.llm_utils.llm_chat', return_value=('ok', None)) as llm:
            chat_with_source('albert', 'm', [{'role': 'user', 'content': 'Marie Dupont'}])
        self.assertEqual('Marie Dupont', llm.call_args.args[0][0]['content'])
        self.detect.assert_not_called()


class ProfileSettingTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('gate_user', password='x')
        self.client.force_login(self.user)

    def _post(self, payload):
        import json
        return self.client.post(reverse('accounts:profile-cloud-policy'), json.dumps(payload),
                                content_type='application/json')

    def test_a_choice_per_hosting_level_is_stored(self):
        response = self._post({'cloud_privacy': {'sovereign': 'pseudonymize',
                                                 'third_party': 'occult'}})
        self.assertEqual(200, response.status_code, response.content)
        self.user.profile.refresh_from_db()
        self.assertEqual({'sovereign': 'pseudonymize', 'third_party': 'occult'},
                         self.user.profile.cloud_privacy)

    def test_an_unknown_level_or_gesture_is_refused_and_nothing_stored(self):
        for wrong in ({'third_party_all': 'occult'}, {'third_party': 'send_anyway'}, ['occult']):
            self.assertEqual(400, self._post({'cloud_privacy': wrong}).status_code)
        self.user.profile.refresh_from_db()
        self.assertEqual({}, self.user.profile.cloud_privacy)

    def test_the_profile_page_shows_one_row_per_hosting_level_with_the_defaults(self):
        page = self.client.get(reverse('accounts:profile')).content.decode()
        for level in ('private', 'sovereign', 'third_party'):
            self.assertIn(f'id="cloudPrivacy-{level}"', page)
        third = re.search(r'id="cloudPrivacy-third_party".*?</select>', page, re.S).group(0)
        self.assertRegex(third, r'value="pseudonymize"\s+selected')


class WholeFileToARemoteEngineTest(SimpleTestCase):
    """2026-12-29 (Fabien : « oui le refus ») — a page, a voice : what a remote engine receives WHOLE stays
    here when the profile masks what it sends to that hosting. On every backend whose engine is a declared
    provider ; a new one that forgets the common rule (`BaseModelBackend.unsent_reason`) sends, and fails here."""

    @staticmethod
    def _backends():
        import importlib

        from wama.common import external_sources
        from wama.common.privacy.gate import whole_file_of
        from wama.common.services.backend_inventory import TASK_CONTRACTS, contract_engines
        for task in TASK_CONTRACTS:
            nature = whole_file_of(task)
            for engine, (module, name) in contract_engines(task).items() if nature else ():
                if external_sources.is_remote_provider(engine):
                    yield task, nature, engine, getattr(importlib.import_module(module), name)

    def _run(self, backend_class, engine, sends_as_is, load=True):
        """`(what the engine said, how many sends left)` for one file given to `backend_class`."""
        import os
        import tempfile

        from PIL import Image
        backend = backend_class()
        backend.catalogue_key, backend.sends_as_is = f'{engine}:m', sends_as_is
        backend.authorize('key', scope='user:3')
        answer = mock.Mock(status_code=200, headers={}, json=lambda: {'text': 'heard'})
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch('requests.post', return_value=answer) as post, \
                mock.patch('wama.common.utils.llm_utils.llm_chat', return_value=('read', None)) as chat, \
                mock.patch('wama.common.services.source_quota.background_room', return_value=True), \
                mock.patch('wama.common.services.source_quota.record'), \
                mock.patch('wama.common.services.source_quota.learn_announced'), \
                mock.patch('wama.common.external_sources.base_url', return_value='https://x'):
            try:
                if hasattr(backend, 'transcribe'):
                    path = os.path.join(folder, 'a.wav')
                    with wave.open(path, 'wb') as sound:
                        sound.setnchannels(1), sound.setsampwidth(2), sound.setframerate(16000)
                        sound.writeframes(b'\x00\x00' * 1600)
                    if load:
                        backend.load('m')
                    else:                             # loaded for an account, then lent to another
                        backend._current_model, backend._loaded = 'm', True
                    result = backend.transcribe(path)
                    said = result.text or result.error
                else:
                    path = os.path.join(folder, 'a.png')
                    Image.new('RGB', (900, 900), 'white').save(path)
                    said = backend.run(path)
            except RuntimeError as exc:
                said = str(exc)
        return said, post.call_count + chat.call_count

    def test_no_remote_engine_sends_a_file_the_profile_protects(self):
        from wama.common.privacy.gate import WHOLE_FILES
        seen = set()
        for task, nature, engine, backend_class in self._backends():
            for load in (True, False):
                with self.subTest(task=task, engine=engine, load=load):
                    said, sends = self._run(backend_class, engine, False, load)
                    self.assertEqual(0, sends, 'nothing leaves')
                    self.assertIn(WHOLE_FILES[nature][0], said)
                    said, sends = self._run(backend_class, engine, True, load)
                    self.assertGreaterEqual(sends, 1, f'sent as it is, it leaves : {said}')
            seen.add((task, engine))
        self.assertLessEqual({('transcription', 'albert'), ('ocr', 'albert')}, seen)

    def test_the_nature_of_what_leaves_is_read_from_the_task(self):
        from wama.common.privacy.gate import whole_file_of
        for task, nature in (('transcription', 'audio'), ('ocr', 'image'), ('captioning', 'image'),
                             ('text-generation,ocr', 'image'), ('text-generation', ''), ('text-to-speech', ''),
                             ('translation', ''), ('text-to-image', ''), ('', ''), (None, '')):
            self.assertEqual(nature, whole_file_of(task), task)


class PictureToARemoteModelTest(SimpleTestCase):
    """2026-12-24 — a picture described by a REMOTE model (`vision_probe.describe_image`) : the gate
    reads text only, so the picture leaves only for a hosting the profile sends to as it is."""

    KEY = 'ilaas:gemma-4-31b'

    def _describe(self, gesture, size=(8, 8), fmt='PNG', key=KEY):
        import os
        import tempfile

        from PIL import Image

        from wama.model_manager.services import vision_probe
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'picture')
            Image.new('RGB', size, (200, 30, 30)).save(path, format=fmt)
            with mock.patch('wama.common.privacy.gate.gesture_for', return_value=gesture), \
                    mock.patch('wama.common.utils.llm_utils.chat_with_catalog_model',
                               return_value=('a red square', None)) as remote, \
                    mock.patch.object(vision_probe, 'describe_image_ollama',
                                      return_value={'ok': True, 'description': 'local'}) as local:
                return vision_probe.describe_image(path, key, 'Describe.', user='me'), remote, local

    def test_it_leaves_when_the_profile_sends_as_is_for_the_account(self):
        answer, remote, local = self._describe('none')
        self.assertEqual({'ok': True, 'description': 'a red square'}, answer)
        self.assertEqual(self.KEY, remote.call_args.args[0])
        self.assertTrue(remote.call_args.args[1][-1]['images'][0])
        self.assertEqual('me', remote.call_args.kwargs['user'])
        local.assert_not_called()

    def test_it_stays_when_the_profile_protects_that_hosting(self):
        for gesture in ('pseudonymize', 'occult'):
            with self.subTest(gesture=gesture):
                answer, remote, _local = self._describe(gesture)
                remote.assert_not_called()
                self.assertFalse(answer['ok'])
                self.assertIn('ne se pseudonymise pas', answer['error'])

    def test_a_local_model_never_meets_the_gate(self):
        answer, remote, local = self._describe('pseudonymize', key='ollama:gemma4:12b')
        self.assertTrue(answer['ok'])
        self.assertEqual('gemma4:12b', local.call_args.kwargs['model'])
        remote.assert_not_called()

    def test_a_large_or_unreadable_format_is_rewritten_before_it_leaves(self):
        import base64
        import io

        from PIL import Image

        from wama.common.utils.llm_utils import REMOTE_MAX_SIDE
        for size, fmt, expected in (((REMOTE_MAX_SIDE + 500, 10), 'PNG', 'JPEG'),
                                    ((8, 8), 'TIFF', 'JPEG'), ((8, 8), 'PNG', 'PNG')):
            with self.subTest(size=size, fmt=fmt):
                _answer, remote, _local = self._describe('none', size=size, fmt=fmt)
                sent = Image.open(io.BytesIO(base64.b64decode(
                    remote.call_args.args[1][-1]['images'][0])))
                self.assertEqual(expected, sent.format)
                self.assertLessEqual(max(sent.size), REMOTE_MAX_SIDE)
