"""L'ÉCOUTE de l'assistant — dictée et conversation vocale, transcription LOCALE (2026-10-10).

Trois étages, chacun gardé ici :
  1. la vue `/api/stt/` (droits, garde de taille, langue du profil, erreurs du service) ;
  2. le client commun du service vocal (`stt_via_service`), qui partage la traduction d'erreurs
     de la voix ;
  3. la brique `wama-assistant-listen.js`, exécutée dans V8 (`py_mini_racer`) : découpage de la
     parole, en-tête WAV, et l'enchaînement de la conversation (reprendre la parole coupe la
     voix ET interrompt le tour ; sans annulation d'écho, l'écoute est sourde pendant que
     l'assistant parle).
Aucun micro, aucun GPU, aucun service réel : tout ce qui sort de WAMA est simulé.
"""
import io
import json
import os
import wave
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.services.service_calls import simulated_services


class SpeechToTextViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user('listen_tester', password='x')
        self.client.force_login(self.user)
        self.url = reverse('speech_to_text')
        patcher = mock.patch('wama.common.services.resource_governor.release_in_progress',
                             return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _post(self, body=b'RIFF....WAVE', content_type='audio/wav'):
        return self.client.post(self.url, data=body, content_type=content_type)

    def test_an_anonymous_visitor_is_refused(self):
        self.client.logout()
        self.assertEqual(403, self._post().status_code)

    def test_an_empty_body_is_refused(self):
        self.assertEqual(400, self._post(b'').status_code)

    def test_a_clip_too_long_for_a_reply_is_refused_before_the_service(self):
        with mock.patch('wama.common.tts.service_client.stt_via_service') as stt:
            self.assertEqual(413, self._post(b'x' * (2 * 1024 * 1024 + 1)).status_code)
        stt.assert_not_called()

    def test_the_transcript_comes_back_with_the_profile_language_reduced_for_whisper(self):
        self.user.profile.preferred_language = 'zh-cn'
        self.user.profile.save()
        with mock.patch('wama.common.tts.service_client.stt_via_service',
                        return_value={'text': '  你好  ', 'language': 'zh'}) as stt:
            response = self._post()
        self.assertEqual(200, response.status_code)
        self.assertEqual({'text': '你好', 'language': 'zh', 'engine': 'local'}, response.json())
        self.assertEqual('zh', stt.call_args.kwargs['language'])
        self.assertEqual('audio/wav', stt.call_args.kwargs['content_type'])

    def test_a_service_still_loading_says_so_instead_of_failing(self):
        from wama.common.tts.service_client import TTSServiceLoadingError
        with mock.patch('wama.common.tts.service_client.stt_via_service',
                        side_effect=TTSServiceLoadingError('loading')):
            response = self._post()
        self.assertEqual(503, response.status_code)
        self.assertTrue(response.json()['busy'])

    def test_an_unreachable_service_is_explained(self):
        with mock.patch('wama.common.tts.service_client.stt_via_service',
                        side_effect=RuntimeError('Service TTS inaccessible')):
            response = self._post()
        self.assertEqual(502, response.status_code)
        self.assertIn('inaccessible', response.json()['error'])

    def test_nothing_is_heard_while_the_card_is_being_released(self):
        with mock.patch('wama.common.services.resource_governor.release_in_progress',
                        return_value=True), \
             mock.patch('wama.common.tts.service_client.stt_via_service') as stt:
            self.assertEqual(503, self._post().status_code)
        stt.assert_not_called()


    def test_a_subtitle_credit_invented_on_noise_never_becomes_a_reply(self):
        """Vécu le 2026-10-11 : trois « Sous-titrage ST' 501 » envoyés à l'assistant."""
        with mock.patch('wama.common.tts.service_client.stt_via_service',
                        return_value={'text': "Sous-titrage ST' 501", 'language': 'fr'}):
            response = self._post()
        self.assertEqual('', response.json()['text'])


class SpeechInputEngineTest(TestCase):
    """Quel moteur écoute : le profil décide, le local reprend toute phrase que le distant lâche."""

    REMOTE = 'albert:whisper-large-v3'

    def setUp(self):
        from wama.model_manager.models import AIModel
        self.user = User.objects.create_user('listen_engine', password='x')
        AIModel.objects.update_or_create(
            model_key=self.REMOTE,
            defaults=dict(name='whisper-large-v3', model_type='speech', source='albert',
                          execution='cloud', is_available=True,
                          composition={'runtime': {'engine': 'albert'}},
                          capabilities={'task': 'transcription'}))
        AIModel.objects.update_or_create(
            model_key='albert:gpt-oss-120b',
            defaults=dict(name='gpt-oss-120b', model_type='llm', source='albert',
                          execution='cloud', is_available=True,
                          composition={'runtime': {'engine': 'albert'}},
                          capabilities={'task': 'text-generation'}))

    def _opened(self, keys):
        return mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                          return_value=set(keys))

    def _local(self, text='bonjour'):
        return mock.patch('wama.common.tts.service_client.stt_via_service',
                          return_value={'text': text, 'language': 'fr'})

    def test_a_local_only_profile_is_heard_locally(self):
        from wama.common.tts import speech_input
        with self._opened([]), self._local() as local, \
             mock.patch.object(speech_input, '_transcribe_remote') as remote:
            result = speech_input.transcribe_utterance(self.user, b'WAV', language='fr')
        remote.assert_not_called()
        local.assert_called_once()
        self.assertEqual('local', result['engine'])

    def test_the_remote_model_is_the_transcription_one_the_profile_opens(self):
        from wama.common.tts.speech_input import remote_stt_key
        with self._opened([self.REMOTE, 'albert:gpt-oss-120b']):
            self.assertEqual(self.REMOTE, remote_stt_key(self.user))
        with self._opened(['albert:gpt-oss-120b']):
            self.assertEqual('', remote_stt_key(self.user), 'un modèle de chat n\'écoute pas')
        # 2026-12-29 : a profile that masks what it sends there is heard here — a voice cannot be masked.
        with self._opened([self.REMOTE]), \
                mock.patch('wama.common.privacy.gate.gesture_for', return_value='pseudonymize'):
            self.assertEqual('', remote_stt_key(self.user))

    def test_a_cloud_profile_is_heard_remotely_without_the_local_service(self):
        from wama.common.tts import speech_input
        with self._opened([self.REMOTE]), self._local() as local, \
             mock.patch.object(speech_input, '_transcribe_remote',
                               return_value={'text': 'Liste mes fichiers.', 'language': 'fr'}):
            result = speech_input.transcribe_utterance(self.user, b'WAV', language='fr')
        local.assert_not_called()
        self.assertEqual({'text': 'Liste mes fichiers.', 'language': 'fr', 'engine': self.REMOTE},
                         result)

    def test_a_remote_failure_falls_back_to_the_local_listener(self):
        from wama.common.tts import speech_input
        with self._opened([self.REMOTE]), self._local('bonjour') as local, \
             mock.patch.object(speech_input, '_transcribe_remote',
                               side_effect=RuntimeError('HTTP 429')):
            result = speech_input.transcribe_utterance(self.user, b'WAV', language='fr')
        local.assert_called_once()
        self.assertEqual(('bonjour', 'local'), (result['text'], result['engine']))

    def test_warming_up_a_remote_listener_sends_nothing_anywhere(self):
        from wama.common.tts import speech_input
        with self._opened([self.REMOTE]), self._local() as local, \
             mock.patch.object(speech_input, '_transcribe_remote') as remote:
            result = speech_input.transcribe_utterance(self.user, b'WAV', warm_up=True)
        remote.assert_not_called()
        local.assert_not_called()
        self.assertEqual(self.REMOTE, result['engine'])

    def test_the_remote_call_goes_through_the_common_launch_door(self):
        """La garde `cloud_access` et la clé passent par `backend_instance_for_key`."""
        from wama.common.backends.speech_to_text_base import TranscriptionResult
        from wama.common.tts import speech_input
        backend = mock.Mock()
        backend.load.return_value = True
        backend.transcribe.return_value = TranscriptionResult(success=True, text='Oui.',
                                                              language='fr')
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        return_value=backend) as door, \
             mock.patch('wama.common.tts.service_client.speech_only_via_service',
                        return_value=b'SPEECH') as vad:
            result = speech_input._transcribe_remote(self.user, self.REMOTE, b'WAV', 'audio/wav')
        door.assert_called_once_with(self.REMOTE, self.user)
        backend.load.assert_called_once_with('whisper-large-v3')
        vad.assert_called_once()
        kwargs = backend.transcribe.call_args.kwargs
        # Le filtre a tourné dans le SERVICE : le backend ne le refait pas (import de 52 à 66 s).
        self.assertEqual((False, False), (kwargs['vad_filter'], kwargs['wait_on_rate_limit']))
        self.assertNotIn('language', kwargs, 'chez Albert, `language` TRADUIT la sortie')
        self.assertEqual('Oui.', result['text'])

    def test_a_clip_without_speech_never_leaves_wama(self):
        from wama.common.tts import speech_input
        backend = mock.Mock()
        backend.load.return_value = True
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        return_value=backend), \
             mock.patch('wama.common.tts.service_client.speech_only_via_service',
                        return_value=b''):
            result = speech_input._transcribe_remote(self.user, self.REMOTE, b'WAV', 'audio/wav')
        backend.transcribe.assert_not_called()
        self.assertEqual('', result['text'])

    def test_without_the_voice_service_the_clip_is_sent_unfiltered(self):
        """Contre-épreuve : le filtre est un plus, son absence ne coupe pas le micro."""
        from wama.common.backends.speech_to_text_base import TranscriptionResult
        from wama.common.tts import speech_input
        backend = mock.Mock()
        backend.load.return_value = True
        backend.transcribe.return_value = TranscriptionResult(success=True, text='Oui.')
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        return_value=backend), \
             mock.patch('wama.common.tts.service_client.speech_only_via_service',
                        side_effect=RuntimeError('Service TTS inaccessible')):
            result = speech_input._transcribe_remote(self.user, self.REMOTE, b'WAV', 'audio/wav')
        self.assertEqual('Oui.', result['text'])


class PhantomPhraseTest(SimpleTestCase):

    def test_known_subtitle_credits_are_removed(self):
        from wama.common.tts.speech_input import drop_phantom_phrases as drop
        for phantom in ("Sous-titrage ST' 501", "Sous-titrage ST’ 501.",
                        "Sous-titres réalisés par la communauté d'Amara.org",
                        "Sous-titrage Société Radio-Canada", "Merci d'avoir regardé cette vidéo !",
                        "Thank you for watching!"):
            self.assertEqual('', drop(phantom), phantom)

    def test_a_real_sentence_keeps_its_words_and_loses_the_credit(self):
        from wama.common.tts.speech_input import drop_phantom_phrases as drop
        self.assertEqual("Wama, est-ce que tu m'entends ?",
                         drop("Wama, est-ce que tu m'entends ? Sous-titrage ST' 501"))

    def test_what_a_user_really_says_is_never_filtered(self):
        """Contre-épreuve : des phrases voisines des génériques restent des répliques."""
        from wama.common.tts.speech_input import drop_phantom_phrases as drop
        for said in ('Merci.', 'Sous-titre cette vidéo.', 'Lance le sous-titrage du fichier 501.'):
            self.assertEqual(said, drop(said))


class AlbertRateLimitTest(SimpleTestCase):

    def test_a_caller_with_a_fallback_does_not_wait_on_the_rate_limit(self):
        import tempfile

        import requests

        from wama.common.backends.albert_asr_backend import AlbertTranscriptionBackend
        limited = requests.Response()
        limited.status_code = 429
        limited._content = b'{"detail": "rate limit"}'
        with tempfile.NamedTemporaryFile(suffix='.wav') as f:
            with wave.open(f.name, 'wb') as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(b'\x00\x00' * 1600)
            backend = AlbertTranscriptionBackend()
            backend.authorize('key')
            backend.load('whisper-large-v3')
            with mock.patch('requests.post', return_value=limited) as post, \
                 mock.patch('time.sleep') as sleep, \
                 mock.patch('wama.common.external_sources.base_url', return_value='https://x'):
                result = backend.transcribe(f.name, wait_on_rate_limit=False)
        self.assertFalse(result.success)
        self.assertEqual(1, post.call_count)
        sleep.assert_not_called()


class SpeechOnlyRouteTest(SimpleTestCase):
    """`/speech-only` du service vocal : le filtre de parole de l'écoute distante."""

    def setUp(self):
        from fastapi.testclient import TestClient

        from wama.common.tts import service as tts_service
        self.service = tts_service
        self.client = TestClient(tts_service.app)      # hors `with` : pas de démarrage réel

    def test_speech_comes_back_as_a_wav_and_silence_as_no_content(self):
        with mock.patch.object(self.service, '_speech_only_clip', return_value=b'RIFFSPEECH'):
            response = self.client.post('/speech-only', content=b'WAV',
                                        headers={'Content-Type': 'audio/wav'})
        self.assertEqual((200, b'RIFFSPEECH'), (response.status_code, response.content))
        with mock.patch.object(self.service, '_speech_only_clip', return_value=b''):
            response = self.client.post('/speech-only', content=b'WAV')
        self.assertEqual(204, response.status_code)

    @simulated_services()
    def test_the_client_reads_no_content_as_no_speech(self):
        import requests

        from wama.common.tts import service_client
        empty = requests.Response()
        empty.status_code = 204
        empty._content = b''
        with mock.patch('requests.post', return_value=empty) as post:
            self.assertEqual(b'', service_client.speech_only_via_service(b'WAV'))
        self.assertTrue(post.call_args.args[0].endswith('/speech-only'))


@simulated_services()
class SttServiceClientTest(SimpleTestCase):

    def _response(self, status, payload):
        import requests
        resp = requests.Response()
        resp.status_code = status
        resp._content = json.dumps(payload).encode()
        return resp

    def test_the_audio_goes_raw_to_the_stt_route_with_the_assistant_model(self):
        from wama.common.tts import service_client
        from wama.common.tts.constants import ASSISTANT_STT_MODEL
        with mock.patch('requests.post', return_value=self._response(
                200, {'text': 'bonjour', 'language': 'fr'})) as post:
            result = service_client.stt_via_service(b'AUDIO', language='fr')
        self.assertEqual({'text': 'bonjour', 'language': 'fr'}, result)
        url = post.call_args.args[0]
        self.assertTrue(url.endswith('/stt'), url)
        self.assertEqual(b'AUDIO', post.call_args.kwargs['data'])
        self.assertEqual({'language': 'fr', 'model': ASSISTANT_STT_MODEL},
                         post.call_args.kwargs['params'])
        self.assertEqual('audio/wav', post.call_args.kwargs['headers']['Content-Type'])

    def test_a_loading_service_raises_the_same_error_as_for_the_voice(self):
        from wama.common.tts import service_client
        loading = self._response(503, {'detail': {'status': 'loading', 'message': 'wait'}})
        with mock.patch('requests.post', return_value=loading):
            with self.assertRaises(service_client.TTSServiceLoadingError):
                service_client.stt_via_service(b'AUDIO')

    def test_the_voice_still_posts_its_payload_to_the_tts_route(self):
        """Contre-épreuve de l'extraction de `_post` : la voix garde son contrat."""
        from wama.common.tts import service_client
        ok = self._response(200, {})
        ok._content = b'RIFFWAV'
        with mock.patch('requests.post', return_value=ok) as post, \
             mock.patch('wama.common.tts.ui_meta.tts_engine_declared', return_value=None):
            audio = service_client.tts_via_service('Bonjour', 'kokoro-onnx', raw=True)
        self.assertEqual(b'RIFFWAV', audio)
        self.assertTrue(post.call_args.args[0].endswith('/tts'))
        self.assertEqual('Bonjour', post.call_args.kwargs['json']['text'])


FAKE_BROWSER = r"""
var window = this;
window.addEventListener = function () {};
window.sessionStorage = null;
var document = { readyState: 'complete', cookie: '',
                 querySelectorAll: function () { return []; },
                 addEventListener: function () {}, removeEventListener: function () {} };
var navigator = {};
var console = { warn: function () {}, error: function () {} };
function Event(name) { this.type = name; }
function fakeButton() {
  return { disabled: false, title: '', classList: { toggle: function () {} },
           querySelector: function () { return { className: '' }; },
           addEventListener: function () {} };
}
var calls = [];
var voice = { speaking: false, audible: false, echo: false,
              isSpeaking: function () { return this.speaking; },
              isAudible: function () { return this.speaking || this.audible; },
              isOwnSpeech: function () { return this.echo; },
              stop: function () { calls.push('voice.stop'); }, onChange: function () {} };
window.WamaAssistantVoice = voice;
var chat = { busy: false, sent: [],
             input: { value: '', dispatchEvent: function () {}, focus: function () {} },
             isBusy: function () { return this.busy; },
             abort: function () { calls.push('chat.abort'); },
             send: function () { this.sent.push(this.input.value); this.input.value = '';
                                 return Promise.resolve(true); } };
var root = { querySelector: function () { return fakeButton(); } };
"""


class ListenBrickTest(SimpleTestCase):
    """La brique servie (`staticfiles/`), exécutée par V8 avec un faux navigateur minimal."""

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        # Dans l'ordre de base.html : la capture (accès au micro, 2026-10-26) avant l'écoute.
        js = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
        source = ''.join((js / name).read_text(encoding='utf-8')
                         for name in ('wama-capture.js', 'wama-assistant-listen.js'))
        # L'en-tête WAV commun (`WamaApp.Speech.wavBytes`), seul morceau de `wama-app-base.js` lu ici.
        from wama.common.tests.tests_assistant_voice_js import _js_function
        wav = _js_function((js / 'wama-app-base.js').read_text(encoding='utf-8'), 'wavBytes')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + wav + 'window.WamaApp = { Speech: { wavBytes: wavBytes } };' + source)
        return ctx

    def _segment(self, ctx, pattern, mode='normal'):
        """Rend les événements du découpage pour [(amplitude, durée ms), …] à 48 kHz."""
        return json.loads(ctx.eval("""
            JSON.stringify((function () {
              var events = [], rate = 48000, len = 2048, k = 0;
              var seg = new WamaAssistantListen._Segmenter(rate, 900, function (evt, samples) {
                events.push(evt);
              });
              %s.forEach(function (p) {
                var n = Math.round(p[1] / (len / rate * 1000));
                for (var i = 0; i < n; i++, k++) {
                  var f = new Float32Array(len);
                  for (var j = 0; j < len; j++) {
                    f[j] = 0.001 * Math.sin(j * 7.3 + k)
                         + p[0] * Math.sin(2 * Math.PI * 220 * (j + k * len) / rate);
                  }
                  seg.feed(f, %r);
                }
              });
              return events;
            })())
        """ % (json.dumps(pattern), mode)))

    def test_a_spoken_phrase_between_two_silences_makes_one_utterance(self):
        ctx = self._ctx()
        self.assertEqual(['start', 'end'], self._segment(ctx, [[0, 1000], [0.1, 1500], [0, 1500]]))

    def test_a_short_click_is_not_a_phrase(self):
        ctx = self._ctx()
        self.assertNotIn('end', self._segment(ctx, [[0, 1000], [0.1, 130], [0, 1500]]))

    def test_interrupting_the_assistant_needs_a_sustained_voice(self):
        ctx = self._ctx()
        self.assertEqual([], self._segment(ctx, [[0, 1000], [0.1, 200], [0, 1500]], 'interrupt'))
        self.assertEqual(['start', 'end'],
                         self._segment(ctx, [[0, 1000], [0.1, 800], [0, 1500]], 'interrupt'))

    def test_a_deaf_listener_hears_nothing(self):
        ctx = self._ctx()
        self.assertEqual([], self._segment(ctx, [[0, 1000], [0.1, 1500], [0, 1500]], 'deaf'))

    def _room(self, ctx, pattern, opening_zeros=True):
        """Comme `_segment`, dans une pièce BRUITÉE : [(voix, durée ms, bruit rms)], précédé des
        trames nulles d'un micro qui s'ouvre."""
        return json.loads(ctx.eval("""
            JSON.stringify((function () {
              var events = [], rate = 48000, len = 2048, k = 0, seed = 7;
              function noise() { seed = (seed * 16807) %% 2147483647; return seed / 1073741823.5 - 1; }
              var seg = new WamaAssistantListen._Segmenter(rate, 900, function (evt) { events.push(evt); });
              if (%s) for (var z = 0; z < 3; z++) seg.feed(new Float32Array(len), 'normal');
              %s.forEach(function (p) {
                var n = Math.round(p[1] / (len / rate * 1000));
                for (var i = 0; i < n; i++, k++) {
                  var f = new Float32Array(len);
                  for (var j = 0; j < len; j++) {
                    f[j] = p[2] * 1.732 * noise() + p[0] * Math.sin(2 * Math.PI * 220 * (j + k * len) / rate);
                  }
                  seg.feed(f, 'normal');
                }
              });
              return events;
            })())
        """ % ('true' if opening_zeros else 'false', json.dumps(pattern))))

    def test_a_noisy_room_is_learnt_as_the_background(self):
        """2026-10-27 : au-dessus de -55 dBFS (souffle d'un casque, gain automatique), le fond
        n'était jamais appris — la « phrase » s'ouvrait à 85 ms et ne se fermait qu'au plafond
        de 30 s. Mesuré sur la brique servie : -56 dBFS découpait, -54 ne découpait plus."""
        ctx = self._ctx()
        noise = 10 ** (-50 / 20)
        self.assertEqual(['start', 'end', 'start', 'end'], self._room(ctx, [
            [0, 2000, noise], [0.05, 2000, noise], [0, 3000, noise],
            [0.05, 1500, noise], [0, 3000, noise]]))

    def test_the_noise_of_a_room_alone_is_not_a_phrase(self):
        """Contre-épreuve : le même bruit, sans voix, n'ouvre rien — pas même aux trames nulles
        de l'ouverture du micro, qui ne deviennent pas le fond."""
        ctx = self._ctx()
        self.assertEqual([], self._room(ctx, [[0, 8000, 10 ** (-50 / 20)]]))

    def _clip_seconds(self, ctx, pattern, mode='normal'):
        """Durée (s) de chaque phrase découpée pour [(amplitude, durée ms)] à 48 kHz, dès l'ouverture
        du micro — sans silence préalable."""
        return json.loads(ctx.eval("""
            JSON.stringify((function () {
              var clips = [], rate = 48000, len = 2048, k = 0;
              var seg = new WamaAssistantListen._Segmenter(rate, 900, function (evt, samples) {
                if (evt === 'end') clips.push(samples.length / rate);
              });
              %s.forEach(function (p) {
                var n = Math.round(p[1] / (len / rate * 1000));
                for (var i = 0; i < n; i++, k++) {
                  var f = new Float32Array(len);
                  for (var j = 0; j < len; j++) {
                    f[j] = 0.001 * Math.sin(j * 7.3 + k)
                         + p[0] * Math.sin(2 * Math.PI * 220 * (j + k * len) / rate);
                  }
                  seg.feed(f, %r);
                }
              });
              return clips;
            })())
        """ % (json.dumps(pattern), mode)))

    def test_words_said_as_the_mic_opens_are_kept(self):
        """2026-12-21 : une conversation reprise au chargement a transcrit « Allez, Muse Glimmer… »
        pour « Peux-tu installer Muse Glimmer… ». Qui parle dès l'ouverture fait apprendre sa voix
        comme fond ; la phrase ne s'ouvre qu'au premier creux, et l'avance de 400 ms perdait ce qui
        précédait. Ici : 1,5 s de voix dès l'ouverture, un creux, 1,5 s de voix, le silence — la
        phrase doit porter les DEUX moitiés (≈ 4,1 s), pas la seconde seule (≈ 2,8 s)."""
        ctx = self._ctx()
        clips = self._clip_seconds(ctx, [[0.05, 1500], [0, 200], [0.05, 1500], [0, 1500]])
        self.assertEqual(1, len(clips))
        self.assertGreater(clips[0], 3.9)

    def test_once_the_background_is_learnt_the_advance_is_short_again(self):
        """Contre-épreuve : passé la fenêtre du fond, l'avance redevient courte — une phrase dite
        après 5 s de calme ne traîne pas ce calme avec elle."""
        ctx = self._ctx()
        clips = self._clip_seconds(ctx, [[0, 5000], [0.05, 1500], [0, 1500]])
        self.assertEqual(1, len(clips))
        self.assertLess(clips[0], 3.0)

    def test_while_the_assistant_speaks_the_advance_stays_short(self):
        """Relecture du 2026-12-21 : pendant que l'assistant parle (`interrupt`), ce qui précède la
        phrase est SA voix — une longue avance la mettrait en tête de la phrase qui l'interrompt."""
        ctx = self._ctx()
        clips = self._clip_seconds(ctx, [[0.05, 1500], [0, 200], [0.05, 1500], [0, 1500]],
                                   mode='interrupt')
        self.assertEqual(1, len(clips))
        self.assertLess(clips[0], 3.5)

    def test_the_clip_is_a_standard_16_khz_mono_wav(self):
        ctx = self._ctx()
        data = json.loads(ctx.eval("""
            JSON.stringify(Array.from(new Uint8Array(WamaAssistantListen._wavBytes(
              WamaAssistantListen._downsample(new Float32Array(24000), 48000)))))
        """))
        with wave.open(io.BytesIO(bytes(data))) as w:
            self.assertEqual((1, 16000, 2, 8000),
                             (w.getnchannels(), w.getframerate(), w.getsampwidth(), w.getnframes()))

    def _controller(self, ctx, echo_cancelled):
        ctx.eval("""
            var c = new WamaAssistantListen._Controller(chat, root);
            c.mode = 'conversation';
            c.mic = { echoCancelled: %s, rate: 16000 };
        """ % ('true' if echo_cancelled else 'false'))

    def test_the_listener_only_interrupts_when_the_browser_cancels_the_echo(self):
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        self.assertEqual('normal', ctx.eval("c.frameMode()"))
        ctx.eval("voice.speaking = true;")
        self.assertEqual('interrupt', ctx.eval("c.frameMode()"))
        ctx.eval("c.mic.echoCancelled = false;")
        self.assertEqual('deaf', ctx.eval("c.frameMode()"),
                         "sans annulation d'écho, l'assistant s'interromprait lui-même")
        ctx.eval("voice.speaking = false; chat.busy = true;")
        self.assertEqual('normal', ctx.eval("c.frameMode()"),
                         "pendant qu'il réfléchit, rien ne joue : l'écoute reste ordinaire (2026-10-27)")

    def test_the_listening_button_names_the_microphone_the_browser_opened(self):
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("c.phase = 'listening'; c.mic.label = 'Casque USB'; c.mic.ctx = { state: 'running' };"
                 "c.render();")
        self.assertIn('micro : Casque USB', ctx.eval("c.talkBtn.title"))
        ctx.eval("c.mic.label = ''; c.render();")
        self.assertNotIn('micro :', ctx.eval("c.talkBtn.title"), 'sans nom, rien de plus')

    def test_a_phrase_said_while_it_thinks_replaces_the_question(self):
        """2026-10-27, décision de Fabien : l'écoute était sourde (ou durcie) pendant toute la
        réflexion, alors qu'aucun son ne sortait — « ma parole ne semble pas reçue »."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=False)
        ctx.eval("chat.busy = true; c.onSegment('start', null, c.frameMode());")
        self.assertEqual(['Plutôt la liste des images'], self._heard(ctx, 'Plutôt la liste des images'))
        self.assertEqual(['voice.stop', 'chat.abort'], json.loads(ctx.eval("JSON.stringify(calls)")))

    def test_speaking_over_the_assistant_stops_it_once_the_phrase_is_understood(self):
        """2026-10-13 : on ne coupe plus au premier son — l'annulation d'écho du navigateur peut
        ne pas couvrir ce que joue la page, et un écho coupait l'assistant."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("c.onSegment('start', null, 'interrupt');")
        self.assertEqual([], json.loads(ctx.eval("JSON.stringify(calls)")), 'pas au premier son')
        self.assertEqual('hearing', ctx.eval("c.phase"))
        self.assertEqual(['Arrête-toi'], self._heard(ctx, 'Arrête-toi'))
        self.assertEqual(['voice.stop', 'chat.abort'], json.loads(ctx.eval("JSON.stringify(calls)")))

    def test_its_own_echo_heard_over_it_does_not_stop_it(self):
        """Contre-épreuve : sa propre voix, revenue au micro, ne lui coupe pas la parole."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("voice.echo = true; c.onSegment('start', null, 'interrupt');")
        self.assertEqual([], self._heard(ctx, "vous avez besoin d'autre chose."))
        self.assertEqual([], json.loads(ctx.eval("JSON.stringify(calls)")))

    def test_an_ordinary_phrase_stops_nothing(self):
        """Contre-épreuve : une phrase dite pendant qu'il se tait part sans rien interrompre."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("c.onSegment('start', null, 'normal');")
        self.assertEqual(['Liste mes fichiers'], self._heard(ctx, 'Liste mes fichiers'))
        self.assertEqual([], json.loads(ctx.eval("JSON.stringify(calls)")))

    def test_a_transcribed_phrase_is_sent_as_the_next_turn(self):
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("c.sendTurn('Liste mes fichiers');")
        self.assertEqual(['Liste mes fichiers'], json.loads(ctx.eval("JSON.stringify(chat.sent)")))

    def test_a_stopped_conversation_sends_nothing_left_over(self):
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("c.mode = 'off'; c.sendTurn('trop tard');")
        self.assertEqual([], json.loads(ctx.eval("JSON.stringify(chat.sent)")))

    def _heard(self, ctx, text):
        """Une phrase captée en conversation, que le service transcrit en `text`."""
        ctx.eval("""
            var Blob = function (parts, opts) { this.parts = parts; };
            var fetch = function () {
              return Promise.resolve({ json: function () { return Promise.resolve({ text: %r }); } });
            };
            c.onSegment('end', new Float32Array(1600));
        """ % text)
        return json.loads(ctx.eval("JSON.stringify(chat.sent)"))

    def test_the_assistant_s_own_voice_heard_at_the_mic_is_not_sent_back(self):
        """2026-10-13 : « … si vous avez besoin d'autre chose », fin d'une réponse encore jouée
        par le haut-parleur, est repartie comme réplique — l'assistant s'est répondu."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("voice.echo = true;")
        self.assertEqual([], self._heard(ctx, "vous avez besoin d'autre chose."))

    def test_a_phrase_that_is_not_its_echo_is_still_sent(self):
        """Contre-épreuve."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        self.assertEqual(['Liste mes fichiers'], self._heard(ctx, 'Liste mes fichiers'))

    def test_the_assistant_is_active_while_its_voice_is_still_audible(self):
        """Le haut-parleur joue encore après la fin de l'audio (latence de sortie)."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=False)
        ctx.eval("voice.audible = true;")
        self.assertEqual('deaf', ctx.eval("c.frameMode()"))
        ctx.eval("voice.audible = false;")
        self.assertEqual('normal', ctx.eval("c.frameMode()"))

    def test_what_the_mic_kept_while_the_assistant_spoke_is_not_the_next_phrase(self):
        """L'avance du découpage (400 ms) se remplit aussi pendant que l'assistant parle : quand il
        se tait, elle est faite de SA voix et n'ouvre pas la phrase suivante."""
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("""
            c.segmenter = new WamaAssistantListen._Segmenter(48000, 900, function () {});
            var frame = new Float32Array(2048);
            for (var j = 0; j < 2048; j++) frame[j] = 0.003 * Math.sin(j * 0.05);
            voice.speaking = true;
            for (var i = 0; i < 10; i++) c.onFrame(frame);
        """)
        self.assertGreater(ctx.eval("c.segmenter.prerollMs"), 300, 'avance pleine pendant sa voix')
        ctx.eval("voice.speaking = false; c.onFrame(frame);")
        self.assertLess(ctx.eval("c.segmenter.prerollMs"), 50)

    def test_the_warm_up_announces_itself_and_the_label_names_who_listens(self):
        ctx = self._ctx()
        ctx.eval("""
            var fetched = [];
            var Blob = function (parts, opts) { this.parts = parts; };
            var fetch = function (url) {
              fetched.push(url);
              return Promise.resolve({ json: function () {
                return Promise.resolve({ text: '', engine: 'albert:whisper-large-v3' }); } });
            };
        """)
        self.assertIn('rien ne sort de WAMA', ctx.eval("WamaAssistantListen._listenerLabel()"))
        ctx.eval("WamaAssistantListen._warmUp();")
        self.assertEqual(['/api/stt/?warmup=1', '/api/end-of-turn/'],
                         json.loads(ctx.eval("JSON.stringify(fetched)")),
                         'le juge de fin de tour se charge d’avance, lui aussi')
        label = ctx.eval("WamaAssistantListen._listenerLabel()")
        self.assertIn('albert', label)
        self.assertNotIn('rien ne sort', label, "l'info-bulle ne dit plus « local » à tort")

    def _capture(self, ctx):
        """Une capture sans chat, micro simulé ; `answer(i, corps)` répond au i-ème envoi."""
        ctx.eval("""
            var posted = [], pending = [], heard = [], ended = [], errors = [];
            var Blob = function (parts, opts) { this.parts = parts; this.type = (opts || {}).type; };
            var fetch = function (url) {
              posted.push(url);
              return new Promise(function (resolve) { pending.push(resolve); });
            };
            function answer(i, body) {
              pending[i]({ json: function () { return Promise.resolve(body); } });
            }
            var cap = new WamaAssistantListen._Capture({
              onText: function (text) { heard.push(text); },
              onError: function (message) { errors.push(message); },
              onEnd: function (result) { ended.push(result); } });
            cap.mic = { rate: 16000 };
        """)

    def _js(self, ctx, expr):
        return json.loads(ctx.eval('JSON.stringify(%s)' % expr))

    def test_a_capture_transcribes_one_phrase_at_a_time_in_the_order_of_speech(self):
        ctx = self._ctx()
        self._capture(ctx)
        ctx.eval("cap.onSegment('end', new Float32Array(1600));"
                 "cap.onSegment('end', new Float32Array(1600));")
        self.assertEqual(1, self._js(ctx, 'posted.length'),
                         "la seconde phrase attend la première : pas de rafale chez le fournisseur")
        ctx.eval("answer(0, { text: 'Bonjour', language: 'fr', engine: 'albert:whisper-large-v3' });")
        self.assertEqual(2, self._js(ctx, 'posted.length'))
        ctx.eval("answer(1, { text: 'tout le monde', language: 'fr' });")
        self.assertEqual(['Bonjour', 'tout le monde'], self._js(ctx, 'heard'))

    def test_stopping_a_capture_waits_for_the_last_phrase_and_ends_once(self):
        ctx = self._ctx()
        self._capture(ctx)
        ctx.eval("""
            cap.onSegment('end', new Float32Array(1600));
            var result = null;
            cap.stop().then(function (r) { result = r; });
            cap.stop();
        """)
        self.assertEqual([], self._js(ctx, 'ended'), 'la phrase en vol arrive avant la fin')
        ctx.eval("answer(0, { text: 'Fin de la réunion', language: 'fr', engine: 'local' });")
        self.assertEqual(1, self._js(ctx, 'ended.length'), 'un second stop() ne rejoue pas la fin')
        result = self._js(ctx, 'result')
        self.assertEqual(('Fin de la réunion', 'fr', 'local', None),
                         (result['text'], result['language'], result['engine'], result['recording']))
        self.assertEqual('off', ctx.eval('cap.mode'))

    def test_a_refused_phrase_is_reported_and_the_next_one_still_goes(self):
        ctx = self._ctx()
        self._capture(ctx)
        # L'envoi part dans une micro-tâche : il existe à l'évaluation SUIVANTE.
        ctx.eval("cap.onSegment('end', new Float32Array(1600));"
                 "cap.onSegment('end', new Float32Array(1600));")
        ctx.eval("answer(0, { error: 'service vocal indisponible' });")
        self.assertEqual(['service vocal indisponible'], self._js(ctx, 'errors'))
        ctx.eval("answer(1, { text: 'encore là' });")
        self.assertEqual(['encore là'], self._js(ctx, 'heard'))

    def test_the_chat_brick_exposes_what_the_conversation_needs(self):
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        for needed in ('Chat.prototype.abort', 'Chat.prototype.isBusy', 'signal: this.signal()'):
            self.assertIn(needed, source)


class EndOfTurnViewTest(TestCase):
    """`/api/end-of-turn/` (2026-10-28) : un avis manqué ne coûte rien — l'écoute garde alors
    le silence d'avant —, et sans modèle installé elle cesse de demander."""

    def setUp(self):
        self.user = User.objects.create_user('turn_tester', password='x')
        self.client.force_login(self.user)
        self.url = reverse('end_of_turn')

    def _post(self, body=b'RIFF....WAVE'):
        return self.client.post(self.url, data=body, content_type='audio/wav')

    def test_an_anonymous_visitor_is_refused(self):
        self.client.logout()
        self.assertEqual(403, self._post().status_code)

    def test_without_the_model_the_listener_is_told_to_stop_asking(self):
        with mock.patch('wama.common.tts.end_of_turn.model_installed', return_value=False), \
             mock.patch('wama.common.tts.service_client.end_of_turn_via_service') as service:
            data = self._post().json()
        self.assertEqual({'available': False, 'complete': None, 'probability': None}, data)
        service.assert_not_called()

    def test_only_a_clear_probability_becomes_a_verdict(self):
        """2026-10-28 : au seuil de 0,5 de l'éditeur, deux hésitations sur trois de la sonde
        (0,82 et 0,94) auraient coupé la phrase. Entre les deux seuils, le silence décide."""
        with mock.patch('wama.common.tts.end_of_turn.model_installed', return_value=True), \
             mock.patch('wama.common.tts.service_client.end_of_turn_via_service',
                        side_effect=[0.97, 0.12, 0.82]) as service:
            finished, unfinished, unsure = self._post().json(), self._post().json(), self._post().json()
        self.assertEqual({'available': True, 'complete': True, 'probability': 0.97}, finished)
        self.assertIs(False, unfinished['complete'])
        self.assertIsNone(unsure['complete'], "une hésitation à 0,82 ne coupe pas la phrase")
        # 2026-11-08 : only the clip — the backend in the voice service reads its declared file.
        service.assert_called_with(b'RIFF....WAVE')

    def test_a_silent_service_gives_no_verdict_rather_than_an_error(self):
        with mock.patch('wama.common.tts.end_of_turn.model_installed', return_value=True), \
             mock.patch('wama.common.tts.service_client.end_of_turn_via_service',
                        side_effect=RuntimeError('Service TTS inaccessible')):
            response = self._post()
        self.assertEqual(200, response.status_code)
        self.assertEqual({'available': True, 'complete': None, 'probability': None}, response.json())

    def test_an_empty_or_oversized_body_is_refused(self):
        self.assertEqual(400, self._post(b'').status_code)
        from wama.views import _STT_MAX_BYTES
        self.assertEqual(413, self._post(b'x' * (_STT_MAX_BYTES + 1)).status_code)

    @simulated_services()
    def test_the_client_posts_the_clip_alone(self):
        from wama.common.tts import service_client
        ok = SttServiceClientTest._response(None, 200, {'probability': 0.7})
        with mock.patch('requests.post', return_value=ok) as post:
            self.assertEqual(0.7, service_client.end_of_turn_via_service(b'WAV'))
        self.assertTrue(post.call_args.args[0].endswith('/end-of-turn'))
        self.assertNotIn('params', post.call_args.kwargs)
        self.assertEqual(b'WAV', post.call_args.kwargs['data'])


class EndOfTurnServiceRecipeTest(SimpleTestCase):
    """`/end-of-turn` du service vocal suit la recette de l'éditeur : la FIN de la phrase, sur
    8 s, complétée par du silence AU DÉBUT. Un écart rendrait des avis plausibles et faux, que
    rien ne montrerait à l'usage — d'où cette garde, sans modèle ni extracteur réels. Depuis le
    2026-11-08 la recette est celle du backend (`SmartTurnBackend`), que le service tient."""

    def setUp(self):
        import numpy as np
        from fastapi.testclient import TestClient

        from wama.common.backends.smart_turn_backend import SmartTurnBackend
        from wama.common.tts import service as tts_service
        self.np, self.service = np, tts_service
        self.client = TestClient(tts_service.app)
        self.heard = []

        class Extractor:
            def __call__(inner, wave, **kwargs):
                self.heard.append((wave, kwargs))
                return mock.Mock(input_features=np.zeros((1, 80, 800), dtype='float32'))

        class Session:
            def run(inner, outputs, feeds):
                self.heard.append(feeds)
                return [np.array([[0.91]], dtype='float32')]

        backend = SmartTurnBackend()
        backend._extractor, backend._session, backend._loaded = Extractor(), Session(), True
        patcher = mock.patch.object(tts_service, '_turn_backend', return_value=backend)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _wav(self, samples, rate=16000):
        import soundfile as sf
        buf = io.BytesIO()
        sf.write(buf, samples, rate, format='WAV', subtype='FLOAT')
        return buf.getvalue()

    def test_a_short_phrase_is_padded_with_silence_before_it(self):
        np = self.np
        phrase = np.full(16000, 0.5, dtype='float32')
        response = self.client.post('/end-of-turn', content=self._wav(phrase))
        self.assertEqual({'probability': 0.91}, {k: round(v, 2) for k, v in response.json().items()})
        wave, kwargs = self.heard[0]
        self.assertEqual(8 * 16000, len(wave))
        self.assertTrue(np.all(wave[:7 * 16000] == 0) and np.allclose(wave[-16000:], 0.5),
                        'le silence AVANT la phrase, la phrase à la fin')
        self.assertEqual((16000, 'max_length'), (kwargs['sampling_rate'], kwargs['padding']))
        self.assertIn('input_features', self.heard[1])

    def test_a_long_phrase_keeps_its_last_eight_seconds(self):
        np = self.np
        phrase = np.concatenate([np.full(5 * 16000, 0.1), np.full(8 * 16000, 0.7)]).astype('float32')
        self.client.post('/end-of-turn', content=self._wav(phrase))
        self.assertTrue(np.allclose(self.heard[0][0], 0.7), 'la FIN est gardée, pas le début')

    def test_a_missing_model_an_empty_body_or_a_wrong_rate_is_refused(self):
        from wama.common.backends.smart_turn_backend import SmartTurnBackend
        silence = self._wav(self.np.zeros(16000, dtype='float32'))
        with mock.patch.object(self.service, '_turn_backend', return_value=SmartTurnBackend()), \
                mock.patch('wama.common.tts.end_of_turn.model_folder',
                           return_value=Path('/nowhere/smart-turn')):
            missing = self.client.post('/end-of-turn', content=silence)
        self.assertEqual(500, missing.status_code)
        self.assertIn('Smart Turn absent', missing.json()['detail'])
        self.assertEqual(400, self.client.post('/end-of-turn', content=b'').status_code)
        wrong = self.client.post('/end-of-turn',
                                 content=self._wav(self.np.zeros(4800, dtype='float32'), 48000))
        self.assertEqual(500, wrong.status_code)
        self.assertIn('16000', wrong.json()['detail'])


class ReplyTimingLogTest(TestCase):
    """Une ligne de journal par réplique (2026-10-28) : départager une phrase lente (gouverneur,
    préchauffage, Whisper froid, limite d'Albert) au lieu de la reconstituer."""

    def test_each_reply_says_who_heard_it_and_how_long_it_took(self):
        from wama.common.tts import speech_input
        user = User.objects.create_user('timing_tester', password='x')
        wav = b'RIFF' + b'\0' * (44 - 4 + 32000)              # 1 s à 16 kHz, 16 bits, mono
        with mock.patch.object(speech_input, 'remote_stt_key', return_value=''), \
             mock.patch('wama.common.tts.service_client.stt_via_service',
                        return_value={'text': 'bonjour', 'language': 'fr'}), \
             self.assertLogs('wama.common.tts.speech_input', level='INFO') as logs:
            speech_input.transcribe_utterance(user, wav, language='fr')
        self.assertTrue(any('réplique de 1.0 s transcrite par local en' in line for line in logs.output),
                        logs.output)

    def test_a_remote_failure_says_what_it_cost_before_the_local_took_over(self):
        from wama.common.tts import speech_input
        user = User.objects.create_user('timing_fallback', password='x')
        with mock.patch.object(speech_input, 'remote_stt_key', return_value='albert:whisper-large-v3'), \
             mock.patch.object(speech_input, '_transcribe_remote', side_effect=RuntimeError('429')), \
             mock.patch('wama.common.tts.service_client.stt_via_service',
                        return_value={'text': 'bonjour', 'language': 'fr'}), \
             self.assertLogs('wama.common.tts.speech_input', level='INFO') as logs:
            speech_input.transcribe_utterance(user, b'RIFF' + b'\0' * 100, language='fr')
        self.assertTrue(any('indisponible après' in line for line in logs.output), logs.output)


class EndOfTurnModelLineTest(SimpleTestCase):
    """Le modèle est une ligne du catalogue, installée par la route (pilote `files`, Hub à un
    commit figé) — jamais un téléchargement au premier usage."""

    def test_the_catalog_line_names_its_file_from_a_pinned_hub_commit(self):
        from wama.common.tts.end_of_turn import MODEL_KEY, TURN_FILES, model_folder
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry.__new__(ModelRegistry)
        registry._models, registry.discovery_errors = {}, []
        registry._discover_turn_end_models()
        self.assertEqual([], registry.discovery_errors)
        line = registry._models[MODEL_KEY]
        self.assertEqual('end-of-turn', line.capabilities['task'])
        self.assertEqual(TURN_FILES, line.extra_info['declared_files'])
        self.assertEqual(str(model_folder()), line.extra_info['install_dir'])
        self.assertEqual(0.0, line.vram_gb)
        origin = TURN_FILES[0]['origin']
        self.assertEqual('huggingface', origin['source'])
        self.assertRegex(origin['revision'], r'^[0-9a-f]{40}$')

    def test_the_task_has_its_category_and_its_inputs(self):
        from wama.model_manager.models import (
            ModelTask, ModelType, TASK_DEFAULT_INPUTS, TASK_TO_MODEL_TYPE, TASK_TO_PLATFORM_TAGS,
        )
        self.assertEqual(ModelType.SPEECH, TASK_TO_MODEL_TYPE[ModelTask.END_OF_TURN])
        self.assertIn(ModelTask.END_OF_TURN, TASK_DEFAULT_INPUTS)
        self.assertIsNone(TASK_TO_PLATFORM_TAGS[ModelTask.END_OF_TURN][0],
                          'le tag HF voice-activity-detection nomme aussi les VAD ordinaires')


class EndOfTurnBrickTest(SimpleTestCase):
    """Le découpage de la brique servie, avec un juge de fin de tour simulé (V8). Le silence
    garde ses bornes : l'avis ne fait que déplacer la décision entre elles."""

    _ctx = ListenBrickTest._ctx

    def _feed(self, ctx, pattern):
        """Nourrit le découpage `seg` (déjà créé) de [(amplitude, durée ms)] à 48 kHz."""
        ctx.eval("""
            %s.forEach(function (p) {
              var n = Math.round(p[1] / (len / rate * 1000));
              for (var i = 0; i < n; i++, k++) {
                var f = new Float32Array(len);
                for (var j = 0; j < len; j++) {
                  f[j] = 0.001 * Math.sin(j * 7.3 + k)
                       + p[0] * Math.sin(2 * Math.PI * 220 * (j + k * len) / rate);
                }
                seg.feed(f, 'normal');
              }
            });
        """ % json.dumps(pattern))

    def _start(self, ctx, verdict='deferred'):
        """Un découpage de conversation (900 ms) dont le juge rend `verdict` — ou, par défaut,
        une promesse que le test résout lui-même (`answer(...)`)."""
        ctx.eval("""
            var events = [], asked = 0, pending = [], rate = 48000, len = 2048, k = 0;
            function answer(v) { pending.shift()(v); }
            var seg = new WamaAssistantListen._Segmenter(rate, 900, function (evt) { events.push(evt); },
              function (samples) {
                asked++;
                var v = %s;
                return v === 'deferred' ? new Promise(function (r) { pending.push(r); }) : Promise.resolve(v);
              });
        """ % json.dumps(verdict))

    def _events(self, ctx):
        return json.loads(ctx.eval("JSON.stringify(events)"))

    def test_a_finished_phrase_leaves_without_waiting_for_the_silence(self):
        ctx = self._ctx()
        self._start(ctx, {'complete': True})
        self._feed(ctx, [[0, 1000], [0.1, 1500], [0, 400]])
        self.assertEqual(['start', 'end'], self._events(ctx), 'partie à 400 ms, pas à 900')
        self.assertEqual(1, ctx.eval("asked"))

    def test_an_unfinished_phrase_may_pause_longer(self):
        ctx = self._ctx()
        self._start(ctx, {'complete': False})
        self._feed(ctx, [[0, 1000], [0.1, 1500], [0, 400]])
        self._feed(ctx, [[0, 900]])
        self.assertEqual(['start'], self._events(ctx), 'une pause de 1,3 s ne coupe plus la phrase')
        self._feed(ctx, [[0, 800]])
        self.assertEqual(['start', 'end'], self._events(ctx), 'la borne longue tient')

    def test_without_a_verdict_the_silence_decides_as_before(self):
        """Contre-épreuve : modèle absent ou service muet → les 900 ms d'avant, à l'identique."""
        ctx = self._ctx()
        self._start(ctx, None)
        self._feed(ctx, [[0, 1000], [0.1, 1500], [0, 400]])
        self.assertEqual(['start'], self._events(ctx))
        self._feed(ctx, [[0, 600]])
        self.assertEqual(['start', 'end'], self._events(ctx))

    def test_a_late_verdict_does_not_cut_a_voice_that_resumed(self):
        ctx = self._ctx()
        self._start(ctx)
        self._feed(ctx, [[0, 1000], [0.1, 1500], [0, 400], [0.1, 600]])
        ctx.eval("answer({complete: true});")
        self.assertEqual(['start'], self._events(ctx), "l'avis valait pour la pause d'avant")
        self._feed(ctx, [[0, 400]])
        self.assertEqual(2, ctx.eval("asked"), 'chaque pause a son avis')
        ctx.eval("answer({complete: true});")
        self.assertEqual(['start', 'end'], self._events(ctx))

    def test_the_judge_hears_the_last_seconds_and_a_missing_route_stops_the_asking(self):
        ctx = self._ctx()
        ctx.eval("""
            var Blob = function (parts) { this.size = parts[0].byteLength; };
            var posted = [];
            var fetch = function (url, opts) {
              posted.push([url, opts.body.size]);
              return Promise.resolve({ status: 404, ok: false });
            };
            WamaAssistantListen._judgeTurn(new Float32Array(48000 * 12), 48000);
        """)
        ctx.eval("WamaAssistantListen._judgeTurn(new Float32Array(48000), 48000);")
        posted = json.loads(ctx.eval("JSON.stringify(posted)"))
        self.assertEqual([['/api/end-of-turn/', 44 + 8 * 16000 * 2]], posted,
                         '8 s gardées à 16 kHz, puis plus aucune demande après le 404')


class ListenBrickIsMountedEverywhereTest(TestCase):
    """Les deux surfaces de l'assistant DÉCLARENT les boutons ; la brique est chargée par
    `base.html`. L'ancienne dictée par le navigateur (audio envoyé à Google) a disparu."""

    def setUp(self):
        self.user = User.objects.create_user('listen_mount', password='x', is_staff=True,
                                             is_superuser=True)
        self.client.force_login(self.user)

    def test_the_home_chat_offers_dictation_and_conversation(self):
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn('wama-assistant-listen.js', html)
        self.assertIn('data-assistant-talk', html)
        self.assertIn('data-assistant-mic', html)
        # Le CODE de l'ancienne dictée, pas le mot (un commentaire le nomme pour dire qu'il est parti).
        self.assertNotIn('window.webkitSpeechRecognition', html)
        self.assertNotIn('new SR()', html)

    def test_the_panel_chat_template_offers_the_same_buttons(self):
        source = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'templates' / 'common'
                  / '_assistant_avatar.html').read_text(encoding='utf-8')
        self.assertIn('data-assistant-talk', source)
        self.assertIn('data-assistant-mic', source)
        self.assertIn("{% url 'speech_to_text' %}", source)


class TranscriberSpeakListensThroughTheCommonBrickTest(TestCase):
    """Le port « en direct » du transcriber (Speak, 2026-10-12) écoute par la même brique que
    l'assistant : plus de reconnaissance du navigateur, et la card dit quel moteur a écouté."""

    def setUp(self):
        # Superutilisateur : l'accès à l'app (profil) n'est pas l'objet de ces tests.
        self.user = User.objects.create_user('speak_tester', password='x', is_staff=True,
                                             is_superuser=True)
        self.client.force_login(self.user)

    def test_the_served_speak_script_uses_the_common_capture(self):
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'transcriber' / 'js'
                  / 'index.js').read_text(encoding='utf-8')
        self.assertIn('listen.capture(', source)
        self.assertIn('record: true', source)
        self.assertNotIn('webkitSpeechRecognition', source, "l'audio partait chez Google")

    def _save(self, engine, recorded=b'\x1aE\xdf\xa3', **extra):
        import shutil
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from wama.transcriber.models import Transcript
        media = tempfile.mkdtemp(prefix='wama_speak_')
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        with override_settings(MEDIA_ROOT=media):
            response = self.client.post(reverse('transcriber:save_realtime'), {
                'audio': SimpleUploadedFile('realtime.webm', recorded, 'audio/webm'),
                'text': 'Bonjour', 'language': 'fr', 'engine': engine, **extra})
        self.assertEqual(200, response.status_code, response.content)
        return Transcript.objects.get(pk=response.json()['id'])

    def test_a_realtime_card_opens_the_correction_page_with_its_timed_phrases(self):
        """Les phrases situées par la capture deviennent les segments de la card — ceux que la
        page de correction lit. Avant le 2026-11-16 elle s'ouvrait vide : seul le texte était
        gardé, et il fallait retranscrire pour corriger."""
        import json
        from wama.transcriber.views import _editor_segments
        t = self._save('local', text='Bonjour\nÀ demain', segments=json.dumps([
            {'start_time': 3.2, 'end_time': 4.9, 'text': 'À demain'},
            {'start_time': 0.4, 'end_time': 1.5, 'text': 'Bonjour'},
            {'start_time': 'x', 'end_time': 2, 'text': 'illisible'}]))
        self.assertEqual([(0.4, 1.5, 'Bonjour'), (3.2, 4.9, 'À demain')],
                         [(s['start_time'], s['end_time'], s['text']) for s in _editor_segments(t)])
        self.assertEqual(2, t.segments.count(), "les lignes de segments (SRT, aperçus) aussi")

    def test_a_recording_is_kept_under_the_container_the_browser_wrote(self):
        """Card #2352 (2026-12-03) : the browser recorded Ogg, the page named it `.webm`."""
        self.assertEqual(['.ogg', '.webm'], [os.path.splitext(self._save('local', recorded=head).audio.name)[1]
                                             for head in (b'OggS\x00\x02', b'\x1aE\xdf\xa3')])

    def test_without_timed_phrases_each_line_becomes_an_untimed_turn(self):
        """Contre-épreuve : une page servie avant la capture horodatée n'envoie que le texte —
        chaque phrase devient un tour SANS heure, comme un document repris ; rien n'est inventé."""
        from wama.transcriber.views import _editor_segments
        t = self._save('local', text='Bonjour\n\nÀ demain')
        self.assertEqual([(None, 'Bonjour'), (None, 'À demain')],
                         [(s['start_time'], s['text']) for s in _editor_segments(t)])
        self.assertEqual(0, t.segments.count())

    def test_a_realtime_card_is_finished_at_one_hundred_percent(self):
        """Elle disait « Terminé 0 % » : la progression restait à son défaut."""
        t = self._save('local')
        self.assertEqual(('SUCCESS', 100), (t.status, t.progress))

    def test_the_live_pass_is_the_transcription_line_of_the_card_up_to_date(self):
        """La passe en direct EST la transcription de la card : sa ligne réussie, à jour."""
        from wama.common.services import process_runs
        from wama.common.services.process_runs import JOB_SUCCESS
        from wama.transcriber.function_specs import PIPELINE
        t = self._save('local')
        line = process_runs.line(t, 'transcribe')
        self.assertEqual(JOB_SUCCESS, line.status)
        self.assertEqual('en direct (whisper)', line.output_summary.get('label'))
        self.assertNotIn('transcribe', PIPELINE.refresh(t))

    def test_another_model_makes_the_live_transcription_stale(self):
        """Contre-épreuve : un meilleur modèle choisi ensuite périme la ligne — ▶ retranscrit
        avec lui (décision du 2026-10-12 : la qualité vient de la relance de la card)."""
        from wama.transcriber.function_specs import PIPELINE
        from wama.transcriber.models import Transcript
        t = self._save('local')
        Transcript.objects.filter(pk=t.pk).update(backend='transcriber:whisper-large-v3')
        t.refresh_from_db()
        self.assertIn('transcribe', PIPELINE.refresh(t))

    def test_the_served_capture_situates_each_phrase_on_the_recording(self):
        """La brique commune rend les phrases horodatées, et le Speak les poste."""
        static = Path(settings.BASE_DIR) / 'staticfiles'
        listen = (static / 'common' / 'js' / 'wama-assistant-listen.js').read_text(encoding='utf-8')
        self.assertIn('segments: self.segments', listen)
        self.assertIn('self.fed += frame.length', listen)
        speak = (static / 'transcriber' / 'js' / 'index.js').read_text(encoding='utf-8')
        self.assertIn("['segments', JSON.stringify(result.segments", speak)

    def test_a_realtime_card_names_the_engine_that_listened(self):
        self.assertEqual('albert', self._save('albert:whisper-large-v3').used_backend)
        self.assertEqual('whisper', self._save('local').used_backend)

    def test_a_realtime_card_is_not_a_measure_of_the_model(self):
        """Contre-épreuve : un texte découpé phrase à phrase n'est attribué à aucun modèle."""
        t = self._save('albert:whisper-large-v3')
        self.assertEqual('', t.model_key)
        self.assertTrue(t.is_realtime)

    def test_a_realtime_card_is_born_with_the_author_preferences(self):
        """La card naît par la cascade commune des dépôts : sa relance suit les préférences de
        l'auteur. Avant, la diarisation était FORCÉE et le reste prenait les défauts du modèle."""
        import json
        self.client.post(reverse('transcriber:save_user_settings'),
                         json.dumps({'enable_diarization': False, 'hotwords': 'Eiffel, WAMA',
                                     'vad_mode': 'off'}), content_type='application/json')
        t = self._save('local')
        self.assertEqual((False, 'Eiffel, WAMA', 'off'),
                         (t.enable_diarization, t.hotwords, t.vad_mode))

    def test_without_preferences_a_realtime_card_keeps_the_defaults(self):
        """Contre-épreuve : sans préférence, la diarisation reste active par défaut — un
        lancement rapide la garde, comme pour un fichier déposé."""
        self.assertTrue(self._save('local').enable_diarization)

    def test_the_speak_post_does_not_rewrite_the_author_preferences(self):
        """Speak ne poste aucun réglage du volet : enregistrer une card ne touche pas aux
        préférences, qui restent celles que l'auteur a posées."""
        import json
        self.client.post(reverse('transcriber:save_user_settings'),
                         json.dumps({'enable_diarization': False}),
                         content_type='application/json')
        self._save('local')
        served = self.client.get(reverse('transcriber:get_user_settings')).json()
        self.assertFalse(served['enable_diarization'])

    def test_relaunching_a_realtime_card_goes_through_the_normal_transcription(self):
        """La qualité vient de la relance (↻) sur l'audio enregistré : la card temps réel part
        dans la tâche de transcription ordinaire, rien de propre au temps réel."""
        from unittest import mock
        t = self._save('local')
        task = mock.Mock()
        task.delay.return_value = mock.Mock(id='speak-relaunch')
        with mock.patch('wama.transcriber.views._task_for', return_value=task) as task_for:
            response = self.client.post(reverse('transcriber:start', args=[t.pk]))
        self.assertEqual(200, response.status_code, response.content)
        task.delay.assert_called_once_with(t.pk)
        self.assertTrue(task_for.call_args.args[0].is_realtime)
        t.refresh_from_db()
        self.assertEqual('RUNNING', t.status)


class ListeningMeasureTest(TestCase):
    """THE MEASURE OF THE LISTENING (2026-11-16, Fabien : « on mesure bien pour ne pas introduire
    de régression »). Each reply says WHY it closed and over what it started — in the page
    (`utterances()`) and on the server's log line (header `X-Wama-Listen`), never its text there.
    Nothing of the listening itself changes : the tests of the cutting above stay as they were."""

    _ctx = ListenBrickTest._ctx
    _controller = ListenBrickTest._controller
    _feed = EndOfTurnBrickTest._feed

    def _reasons(self, ctx, verdict, pattern):
        ctx.eval("""
            var ends = [], rate = 48000, len = 2048, k = 0;
            var seg = new WamaAssistantListen._Segmenter(rate, 900, function (evt, samples, info) {
              if (evt === 'end') ends.push(info);
            }, function () { return Promise.resolve(%s); });
        """ % json.dumps(verdict))
        # One evaluation per step : the simulated verdict only lands between two of them.
        for step in pattern:
            self._feed(ctx, [step])
        return json.loads(ctx.eval("JSON.stringify(ends)"))

    def test_each_way_of_closing_a_phrase_has_its_name(self):
        phrase = [[0, 1000], [0.1, 1500], [0, 400]]             # the verdict is asked in that pause
        cases = (('judge', {'complete': True, 'probability': 0.98}, []),
                 ('patient', {'complete': False, 'probability': 0.01}, [[0, 1700]]),
                 ('silence', {'complete': None, 'probability': 0.9}, [[0, 600]]),
                 ('silence', None, [[0, 600]]))
        for reason, verdict, pause in cases:
            with self.subTest(reason=reason, verdict=verdict):
                ends = self._reasons(self._ctx(), verdict, phrase + pause)
                self.assertEqual([reason], [e['reason'] for e in ends])
                self.assertEqual((verdict or {}).get('probability'), ends[0]['probability'])
                self.assertGreater(ends[0]['speechMs'], 1000)

    def test_a_phrase_closed_by_a_gesture_or_by_the_ceiling_says_so(self):
        ctx = self._ctx()
        self._reasons(ctx, None, [[0, 1000], [0.1, 1500]])
        ctx.eval("seg.finish();")
        self.assertEqual(['manual'], [e['reason'] for e in json.loads(ctx.eval("JSON.stringify(ends)"))])
        ends = self._reasons(self._ctx(), None, [[0, 1000], [0.1, 31000]])
        self.assertEqual('max', ends[0]['reason'])

    def _hear(self, ctx, text, info):
        ctx.eval("""
            var Blob = function (parts, opts) { this.parts = parts; };
            var posted = [];
            var fetch = function (url, opts) {
              posted.push(opts.headers['X-Wama-Listen'] || null);
              return Promise.resolve({ json: function () { return Promise.resolve({ text: %s }); } });
            };
            c.onSegment('end', new Float32Array(1600), %s);
        """ % (json.dumps(text), json.dumps(info)))
        return (json.loads(ctx.eval("JSON.stringify(WamaAssistantListen.utterances())")),
                json.loads(ctx.eval("JSON.stringify(posted)")))

    def test_a_reply_is_kept_in_the_page_with_what_it_became_and_sent_with_its_context(self):
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("voice.speaking = true; c.onSegment('start', null, 'interrupt');")
        kept, posted = self._hear(ctx, 'Arrête-toi', {'reason': 'judge', 'speechMs': 800,
                                                         'quietMs': 340, 'totalMs': 1140,
                                                         'probability': 0.98})
        self.assertEqual(['mode=conversation;end=judge;speech=800;quiet=340;over=voice;aec=1;p=0.98'],
                         posted)
        entry = kept[0]
        self.assertEqual(('judge', 'voice', 'barge-in', 'Arrête-toi', True),
                         (entry['end'], entry['over'], entry['outcome'], entry['text'], entry['aec']))

    def test_its_own_voice_and_an_ordinary_reply_are_told_apart(self):
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        ctx.eval("voice.echo = true;")
        kept, _ = self._hear(ctx, 'cruciale.', {'reason': 'silence'})
        self.assertEqual('own-voice', kept[0]['outcome'])
        ctx.eval("voice.echo = false; c.onSegment('start', null, 'normal');")
        kept, posted = self._hear(ctx, 'Liste mes fichiers', {'reason': 'silence', 'speechMs': 900})
        self.assertEqual(('sent', 'none'), (kept[1]['outcome'], kept[1]['over']))
        self.assertNotIn(';p=', posted[0], 'no verdict, no probability')

    def test_the_list_handed_out_is_a_copy(self):
        ctx = self._ctx()
        self._controller(ctx, echo_cancelled=True)
        self._hear(ctx, 'Bonjour', {'reason': 'silence'})
        ctx.eval("WamaAssistantListen.utterances()[0].outcome = 'altered';")
        self.assertEqual('sent', json.loads(ctx.eval(
            "JSON.stringify(WamaAssistantListen.utterances())"))[0]['outcome'])

    # ── The server's line ─────────────────────────────────────────────────────────────────────
    def _logged(self, context):
        from wama.common.tts import speech_input
        user = User.objects.create_user(f'measure_{len(context)}', password='x')
        wav = b'RIFF' + b'\0' * (44 - 4 + 32000)
        with mock.patch.object(speech_input, 'remote_stt_key', return_value=''), \
             mock.patch('wama.common.tts.service_client.stt_via_service',
                        return_value={'text': 'bonjour tout le monde', 'language': 'fr'}), \
             self.assertLogs('wama.common.tts.speech_input', level='INFO') as logs:
            speech_input.transcribe_utterance(user, wav, language='fr', context=context)
        return logs.output[-1]

    def test_the_log_line_carries_the_context_and_never_the_text(self):
        line = self._logged('mode=conversation;end=judge;speech=800;quiet=340;over=voice;aec=1;p=0.98')
        self.assertIn('[écoute : mode=conversation;end=judge;speech=800;quiet=340;over=voice;aec=1;'
                      'p=0.98]', line)
        self.assertNotIn('bonjour', line)

    def test_without_context_the_line_is_the_one_of_before(self):
        self.assertTrue(self._logged('').endswith(' s'), 'counter-proof : nothing appended')

    def test_what_the_browser_sends_is_reduced_to_well_formed_pairs(self):
        from wama.common.tts.speech_input import listen_context
        self.assertEqual('end=judge;p=0.98',
                         listen_context('END=judge;<script>=1;p=0.98;text=bonjour tout le monde;\n=x'))
        self.assertEqual('', listen_context(None))
        self.assertLessEqual(len(listen_context(';'.join(['a=1'] * 50)).split(';')), 10)

    def test_the_view_passes_the_header_to_the_log(self):
        user = User.objects.create_user('measure_view', password='x')
        self.client.force_login(user)
        with mock.patch('wama.common.services.resource_governor.release_in_progress',
                        return_value=False), \
             mock.patch('wama.common.tts.speech_input.remote_stt_key', return_value=''), \
             mock.patch('wama.common.tts.service_client.stt_via_service',
                        return_value={'text': 'bonjour', 'language': 'fr'}), \
             self.assertLogs('wama.common.tts.speech_input', level='INFO') as logs:
            response = self.client.post(reverse('speech_to_text'), data=b'RIFF....WAVE',
                                        content_type='audio/wav',
                                        headers={'X-Wama-Listen': 'mode=dictation;end=manual'})
        self.assertEqual(200, response.status_code)
        self.assertIn('[écoute : mode=dictation;end=manual]', logs.output[-1])
