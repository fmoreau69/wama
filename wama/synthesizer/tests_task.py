"""The synthesis task runs through the COMMON skeleton (`run_item_task`) — step P6 of
`WAMA_APP_GENERATION_ROUTE §10.6`, 2026-10-03. The app keeps only its glue (`_synthesize`).

What is held here: a card ends in success with its audio, its execution line and its revision ;
a failure is stated on the card ; and a TTS service that is still LOADING is not a failure — the
task is delivered again (the policy the synthesizer held by hand around `self.retry()`).
"""
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from wama.common.services import process_runs
from wama.synthesizer import workers
from wama.synthesizer.models import VoiceSynthesis
from wama.common.tests.helpers import INLINE_CONVERSION, stand_in_conversion

MODEL = 'synthesizer:kokoro'


class _Again(Exception):
    """What the stand-in `retry` raises in place of Celery's `Retry`."""


class SynthesisTaskOnSkeletonTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('synthesis_skeleton', password='x')
        self.item = VoiceSynthesis(user=self.user, tts_model=MODEL, voice_preset='default',
                                   language='fr', status='RUNNING')
        self.item.text_file.save('bonjour.txt', ContentFile('Bonjour à tous.'.encode()), save=False)
        self.item.save()

    def _run(self, render, **settings):
        VoiceSynthesis.objects.filter(pk=self.item.pk).update(status='RUNNING', **settings)
        with mock.patch.object(workers, 'render_speech', side_effect=render) as self.rendered, \
                mock.patch.object(workers, '_update_audio_properties'), \
                mock.patch('wama.common.utils.generated_media.mark_as_generated') as self.marked, \
                mock.patch('wama.common.tts.voice_refs.speaker_wav_for', return_value=None), \
                mock.patch(INLINE_CONVERSION,
                           side_effect=self._convert), \
                mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            workers.synthesize_voice.run(self.item.pk)
        self.item.refresh_from_db()
        return self.item

    _convert = staticmethod(stand_in_conversion)

    def _states(self):
        return {line.node_id: line.status for line in process_runs.lines(self.item)}

    @staticmethod
    def _spoken(text, output_path, **kwargs):
        with open(output_path, 'wb') as out:
            out.write(b'RIFF0000WAVE')
        return output_path

    def test_a_card_succeeds_through_the_skeleton_with_its_audio_its_line_and_its_revision(self):
        from wama.common.models import ItemRevision
        item = self._run(self._spoken)
        self.assertEqual(('SUCCESS', 100), (item.status, item.progress))
        self.assertTrue(item.audio_output.name.endswith('.wav'), item.audio_output.name)
        self.assertIsNotNone(item.processing_seconds)
        self.assertEqual('Bonjour à tous.', item.text_content)
        self.assertEqual({'generate': 'SUCCESS', 'output': 'SUCCESS'}, self._states())
        self.assertEqual(MODEL, process_runs.line(item, 'generate').model_key)
        self.assertEqual(item.audio_output.name, process_runs.line(item, 'output').output_ref)
        self.assertEqual([], item.native_outputs, 'nothing transformed : a single file')
        self.assertEqual(1, ItemRevision.objects.filter(
            app='synthesizer', object_type='VoiceSynthesis', object_id=item.pk).count())

    def test_changing_the_format_replays_the_output_alone_and_keeps_the_wav(self):
        self._run(self._spoken)
        item = self._run(self._spoken, output_format='mp3')
        self.assertEqual('SUCCESS', item.status, item.error_message)
        self.rendered.assert_not_called()                 # the voice was NOT synthesized again
        self.assertTrue(item.audio_output.name.endswith('.mp3'), item.audio_output.name)
        self.assertTrue(item.native_outputs[0].endswith('.native.wav'), item.native_outputs)
        self.assertEqual(1, self.marked.call_count, 'the FINAL file carries the « generated » mention')
        item = self._run(self._spoken, output_format='original')
        self.rendered.assert_not_called()
        self.assertTrue(item.audio_output.name.endswith('.wav'))
        self.assertEqual([], item.native_outputs)

    def test_changing_the_voice_synthesizes_again_under_the_same_name(self):
        first = self._run(self._spoken).audio_output.name
        item = self._run(self._spoken, speed=1.5)
        self.assertEqual(1, self.rendered.call_count)
        self.assertEqual(first, item.audio_output.name,
                         'the previous audio is replaced, not left next to a renamed one')

    def test_the_pauses_set_on_the_card_reach_the_render_and_replay_the_voice(self):
        """Les PAUSES (2026-10-18) : lues sur la card, passées au rendu — et les changer périme la
        synthèse (`stales=generate`, comme tout réglage de voix)."""
        self._run(self._spoken)
        self._run(self._spoken, sentence_pause=0.6, clause_pause=0.2)
        self.assertEqual(1, self.rendered.call_count, 'a new pause synthesizes the voice again')
        kwargs = self.rendered.call_args.kwargs
        self.assertEqual((0.6, 0.2), (kwargs['sentence_pause'], kwargs['clause_pause']))

    def test_the_temperature_set_on_the_card_reaches_the_render_and_replays_the_voice(self):
        """La TEMPÉRATURE (2026-10-21) : vide = celle du moteur (rien n'est passé), réglée =
        passée au rendu dans ses réglages de tirage, et la changer périme la synthèse comme tout
        réglage de voix. La graine et le top_p (2026-10-22) suivent le même chemin."""
        self._run(self._spoken)
        self.assertEqual({}, self.rendered.call_args.kwargs['sampling'], "the engine's own")
        self._run(self._spoken, temperature=0.4)
        self.assertEqual(1, self.rendered.call_count, 'a new temperature synthesizes again')
        self.assertEqual({'temperature': 0.4}, self.rendered.call_args.kwargs['sampling'])
        self._run(self._spoken, temperature=0.4, seed=7, top_p=0.8)
        self.assertEqual(1, self.rendered.call_count, 'a new seed synthesizes again')
        self.assertEqual({'temperature': 0.4, 'seed': 7, 'top_p': 0.8},
                         self.rendered.call_args.kwargs['sampling'])

    def test_auto_stays_auto_and_the_line_names_the_drawn_model(self):
        with mock.patch.object(workers, 'resolve_tts_model', return_value=MODEL):
            item = self._run(self._spoken, tts_model='auto')
        self.assertEqual('SUCCESS', item.status, item.error_message)
        self.assertEqual('auto', item.tts_model)
        self.assertEqual(MODEL, process_runs.line(item, 'generate').model_key)
        self.assertEqual(MODEL, self.rendered.call_args.kwargs['model'])

    def test_a_failure_is_stated_on_the_card_and_the_bar_goes_back_to_zero(self):
        def broken(*args, **kwargs):
            raise RuntimeError('the voice model crashed')
        item = self._run(broken)
        self.assertEqual(('FAILURE', 0), (item.status, item.progress))
        self.assertIn('the voice model crashed', item.error_message)
        # La sortie, PRÉVUE par le lancement, n'a pas joué : son tour n'est pas venu (`plan`).
        self.assertEqual({'generate': 'FAILURE', 'output': 'PENDING'}, self._states())

    def test_a_tts_service_still_loading_is_not_a_failure_the_task_comes_back(self):
        from wama.common.tts.service_client import TTSServiceLoadingError

        def loading(*args, **kwargs):
            raise TTSServiceLoadingError('503 loading')
        asked = {}

        def retry(**kw):
            asked.update(kw)
            return _Again()
        with mock.patch.object(workers.synthesize_voice, 'retry', side_effect=retry), \
                self.assertRaises(_Again):
            self._run(loading)
        self.item.refresh_from_db()
        # Les attentes se comptent dans la mémoire du lancement (marche 4, 2026-12-14) :
        # la re-livraison part sans borne Celery, la tâche renonce au-delà de `max_attempts`.
        from wama.common.utils.task_skeleton import WAIT_RETRIES_UNLIMITED
        self.assertEqual({'countdown': 10, 'max_retries': WAIT_RETRIES_UNLIMITED}, asked)
        self.assertEqual('RUNNING', self.item.status)
        self.assertIn('Service TTS en chargement', self.item.error_message)
