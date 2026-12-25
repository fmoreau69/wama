"""The describer card carries a PIPELINE — `WAMA_APP_GENERATION_ROUTE §10.6`, decision of
Fabien (2026-10-13): « every application must work as a pipeline ». Until then its task chained
transcription, key-frame captions, writing, summary and coherence in one function, the last two
SWALLOWED on failure.

What is held here, and why each point:

  * the processes are those of the NATURE of the input: an image is described in one process, an
    audio is transcribed first, a video also captions its key frames ;
  * a launch replays ONLY what is no longer valid: changing the language model must not listen to
    the audio again — the whole point of the split ;
  * the description receives what its upstreams rendered and never redoes it ;
  * an optional process that fails shows on ITS line, the card stays a success ;
  * the result of a process is erased when THAT process is replayed, never at the click ;
  * the MODEL of each role is chosen: a designated one is used, never replaced in silence ;
  * the common transcription brick runs ANY transcription model of the catalogue, « auto » kept.
"""
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.files.base import ContentFile
from django.test import Client, RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.models import JOB_FAILURE, JOB_STALE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.common.utils.whisper_utils import WhisperResult
from wama.describer import workers
from wama.describer.function_specs import PIPELINE
from wama.describer.models import Description


def _png() -> bytes:
    import io

    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (8, 8), (200, 30, 30)).save(buffer, format='PNG')
    return buffer.getvalue()


class _Cards(TestCase):
    """One user, cards of each nature, the models as stand-ins."""

    def setUp(self):
        self.user = User.objects.create_user('describer_pipeline', password='x')
        self.heard, self.framed, self.summaries, self.checks, self.reports = [], [], [], [], []
        self.framed_with = []
        self.contexts = []          # what each language-model call received as the card's context
        self.summary_error = None
        self.accounts = []          # the account each language-model call was made for
        # The language the drafted description is detected in (the common « Traduction » process):
        # None = the card's output language — the stand-in models write in it, nothing to translate.
        self.detected = None

    def _card(self, nature, name, content, **fields):
        fields.setdefault('output_language', 'en')       # no translation service in a test
        fields.setdefault('status', 'RUNNING')
        card = Description(user=self.user, detected_type=nature, filename=name, **fields)
        card.input_file.save(name, ContentFile(content), save=False)
        card.save()
        self.addCleanup(lambda: card.input_file.delete(save=False))
        return card

    def _audio(self, **fields):
        from wama.common.services.ui_smoke import _wav_silence
        return self._card('audio', 'talk.wav', _wav_silence(1.0, 8000), **fields)

    def _video(self, **fields):
        return self._card('video', 'clip.mp4', b'not really a video', **fields)

    # ── stand-ins ──────────────────────────────────────────────────────────────────────────
    def _whisper(self, path, **kwargs):
        self.heard.append(kwargs)
        return WhisperResult(text='hello everyone', language='en', duration=1.0)

    def _track(self, path, asr_model=None, console=None, user=None):
        self.heard.append({'model_key': asr_model, 'user': user})
        return 'hello from the track'

    def _frames(self, path, options=None, **kwargs):
        self.framed.append(options.get('vision_model'))
        self.framed_with.append(options.get('context') or '')
        return [{'frame': 1, 'time': 0, 'description': 'a red car'}]

    def _summary(self, text, **kwargs):
        if self.summary_error:
            raise self.summary_error
        self.contexts.append(kwargs.get('context') or '')
        self.summaries.append((text, kwargs.get('model'), kwargs.get('provider')))
        self.accounts.append(kwargs.get('user'))
        return {'summary': 'a greeting', 'key_points': [], 'action_items': []}

    def _check(self, text, **kwargs):
        self.contexts.append(kwargs.get('context') or '')
        self.checks.append(text)
        self.accounts.append(kwargs.get('user'))
        return {'score': 90, 'notes': ['fine'], 'suggestion': '', 'proposals': [
            {'at': 0, 'passage': text[:5], 'replacement': 'Other', 'reason': 'r', 'severity': 'warn'}]}

    def _meeting(self, text, **kwargs):
        self.contexts.append(kwargs.get('context') or '')
        self.reports.append((text, kwargs.get('model')))
        return '# Meeting report'

    def _run(self, card, process=None):
        Description.objects.filter(pk=card.pk).update(status='RUNNING')
        with mock.patch.object(workers, 'asr_key', return_value='transcriber:whisper'), \
                mock.patch('wama.common.utils.whisper_utils.transcribe_audio',
                           side_effect=self._whisper), \
                mock.patch('wama.describer.backends.video_backend.has_audio', return_value=True), \
                mock.patch('wama.describer.backends.video_backend.transcribe_track',
                           side_effect=self._track), \
                mock.patch('wama.describer.backends.video_backend.caption_frames',
                           side_effect=self._frames), \
                mock.patch('wama.common.utils.llm_utils.get_describer_model',
                           return_value='tier-llm'), \
                mock.patch('wama.common.utils.llm_utils.generate_structured_summary',
                           side_effect=self._summary), \
                mock.patch('wama.common.utils.llm_utils.verify_text_coherence',
                           side_effect=self._check), \
                mock.patch('wama.common.utils.llm_utils.generate_meeting_summary',
                           side_effect=self._meeting), \
                mock.patch('wama.common.utils.text_language.detect_text_language',
                           side_effect=lambda text: self.detected or card.output_language), \
                mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            workers.describe_content.run(card.pk, process)
        card.refresh_from_db()
        return card

    def _states(self, card):
        return {row.node_id: row.status for row in process_runs.lines(card)}


class ProcessesFollowTheNatureTest(_Cards):

    def _keys(self, card):
        return [spec.key for spec in PIPELINE.applicable(card, PIPELINE.requested_model(card))]

    def test_an_image_or_a_document_is_described_in_one_process(self):
        self.assertEqual(['describe', 'translate'], self._keys(self._card('image', 'a.png', _png())))
        self.assertEqual(['describe', 'translate'], self._keys(self._card('document', 'a.txt', b'some text')))

    def test_an_audio_is_transcribed_first_and_a_video_also_captions_its_key_frames(self):
        self.assertEqual(['transcribe', 'describe', 'translate'], self._keys(self._audio()))
        self.assertEqual(['transcribe', 'frames', 'describe', 'translate'], self._keys(self._video()))

    def test_the_options_take_place_when_switched_on(self):
        card = self._audio(generate_summary=True, verify_coherence=True)
        self.assertEqual(['transcribe', 'describe', 'translate', 'summarize', 'coherence'],
                         self._keys(card))

    def test_a_meeting_report_is_a_summary_type_the_video_is_still_described(self):
        card = self._video(summary_type='meeting', generate_summary=True)
        self.assertEqual(['transcribe', 'frames', 'describe', 'translate', 'summarize'], self._keys(card))

    def test_a_historical_nature_is_read_through_its_alias(self):
        self.assertEqual(['describe', 'translate'], self._keys(self._card('pdf', 'a.pdf', b'%PDF-1.4')))


class AudioCardRunTest(_Cards):

    def test_each_process_has_its_line_and_the_description_reuses_the_transcription(self):
        card = self._run(self._audio(generate_summary=True, verify_coherence=True))
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual({'transcribe': JOB_SUCCESS, 'describe': JOB_SUCCESS, 'translate': JOB_SUCCESS,
                          'summarize': JOB_SUCCESS, 'coherence': JOB_SUCCESS}, self._states(card))
        self.assertEqual(1, len(self.heard), 'the audio was listened to once')
        self.assertEqual('transcriber:whisper', self.heard[0]['model_key'])
        self.assertEqual('hello everyone', card.transcript)
        self.assertIn('hello everyone', card.result_text)
        self.assertEqual(('a greeting', 90), (card.summary, card.coherence_score))
        from wama.common.services import text_proposals
        self.assertEqual(['coherence'], [r['source'] for r in text_proposals.open_rows(card, card.result_text)],
                         'what the check proposes is there to be accepted, one passage at a time')
        self.assertIsNone(process_runs.line(card), 'a pipeline card has no « main » line')

    def test_under_auto_the_remote_model_drawn_for_the_account_summarizes_and_checks(self):
        """2026-12-10 (after lot #3871) : « auto » takes the remote model the common draw gives the
        card's account (`llm_utils.card_llm_key`) ; the helpers receive HIS account, the lines name
        the model. Counter-test : nothing drawn, the style tier decides as before."""
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='albert:gpt-test', name='gpt-test', model_type='llm',
                               source='albert', execution='cloud', is_downloaded=True)
        with mock.patch('wama.common.utils.llm_utils.drawn_llm', return_value='albert:gpt-test'):
            card = self._run(self._audio(generate_summary=True, verify_coherence=True))
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual(('gpt-test', 'albert'), self.summaries[-1][1:])
        self.assertEqual([self.user, self.user], self.accounts, 'summary and check, for the account')
        lines = {row.node_id: row.model_key for row in process_runs.lines(card)}
        self.assertEqual(('albert:gpt-test', 'albert:gpt-test'), (lines['summarize'], lines['coherence']))
        with mock.patch('wama.common.utils.llm_utils.drawn_llm', return_value=''):
            self._run(self._audio(generate_summary=True))
        self.assertEqual(('tier-llm', None), self.summaries[-1][1:])

    def test_changing_the_language_model_does_not_listen_to_the_audio_again(self):
        card = self._run(self._audio(generate_summary=True))
        Description.objects.filter(pk=card.pk).update(llm_model='ollama:qwen3.8:latest')
        card.refresh_from_db()
        self.assertEqual({'describe', 'translate', 'summarize'}, PIPELINE.refresh(card))
        card = self._run(card)
        self.assertEqual(1, len(self.heard), 'the transcription was kept')
        self.assertEqual(('qwen3.8:latest', 'ollama'), self.summaries[-1][1:],
                         'the designated model wrote the summary')
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(card))

    def test_changing_the_transcription_model_replays_the_transcription_and_what_follows(self):
        card = self._run(self._audio())
        Description.objects.filter(pk=card.pk).update(asr_model='transcriber:qwen3-asr-0.6b')
        card.refresh_from_db()
        self.assertEqual({'transcribe', 'describe', 'translate'}, PIPELINE.refresh(card),
                         'the description reads a transcription that is no longer valid')
        self.assertEqual(['transcribe', 'describe', 'translate'],
                         [s.key for s in PIPELINE.steps_to_run(card, PIPELINE.requested_model(card))])

    def test_a_failed_summary_shows_on_its_line_and_leaves_the_card_a_success(self):
        self.summary_error = RuntimeError('Ollama is down')
        card = self._run(self._audio(generate_summary=True))
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual(JOB_FAILURE, self._states(card)['summarize'])
        self.assertIn('hello everyone', card.result_text, 'the description is kept')

    def test_the_summary_replayed_alone_keeps_the_transcription_and_the_description(self):
        card = self._run(self._audio(generate_summary=True))
        description = card.result_text
        card = self._run(card, process='summarize')
        self.assertEqual(1, len(self.heard))
        self.assertEqual(2, len(self.summaries))
        self.assertEqual(description, card.result_text)

    def test_the_launcher_no_longer_erases_what_the_processes_rendered(self):
        from wama.describer.views import _reset_for_relaunch
        card = self._run(self._audio(generate_summary=True))
        _reset_for_relaunch(card)
        self.assertTrue(card.result_text and card.summary and card.transcript)
        self.assertEqual((0, ''), (card.progress, card.error_message))


class MeetingReportTest(_Cards):
    """The meeting report is a SUMMARY TYPE (2026-10-13), as in the transcriber — it was a
    description style, written by each backend in place of the description."""

    def test_the_report_is_written_from_the_whole_speech_not_from_the_description(self):
        card = self._run(self._audio(summary_type='meeting', generate_summary=True))
        self.assertEqual([('hello everyone', 'tier-llm')], self.reports)
        self.assertEqual([], self.summaries, 'no structured summary was asked')
        self.assertEqual('# Meeting report', card.summary)
        self.assertIn('hello everyone', card.result_text, 'the description stays a description')
        self.assertEqual('compte-rendu', process_runs.line(card, 'summarize').output_summary['label'])

    def test_a_document_report_reads_the_document_text(self):
        card = self._run(self._card('document', 'minutes.txt', b'Alice opens the meeting.',
                                    summary_type='meeting', generate_summary=True))
        self.assertEqual('Alice opens the meeting.', self.reports[0][0])

    def test_changing_the_summary_type_replays_the_summary_only(self):
        card = self._run(self._audio(generate_summary=True))
        Description.objects.filter(pk=card.pk).update(summary_type='meeting')
        card.refresh_from_db()
        self.assertEqual({'summarize'}, PIPELINE.refresh(card))
        card = self._run(card)
        self.assertEqual((1, 1), (len(self.heard), len(self.reports)))
        self.assertEqual('# Meeting report', card.summary)

    def test_a_card_posted_in_the_old_meeting_style_keeps_its_report_as_a_summary(self):
        import importlib

        from django.apps import apps
        migration = importlib.import_module('wama.describer.migrations.0016_description_summary_type')
        card = self._audio(output_style='meeting', result_text='# Old report', status='SUCCESS')
        migration.meeting_style_to_summary_type(apps, None)
        card.refresh_from_db()
        self.assertEqual(('detailed', 'meeting', True, '# Old report'),
                         (card.output_style, card.summary_type, card.generate_summary, card.summary))


class VideoCardRunTest(_Cards):

    def test_the_description_is_written_from_the_frames_and_the_track_the_upstreams_rendered(self):
        card = self._run(self._video())
        self.assertEqual({'transcribe': JOB_SUCCESS, 'frames': JOB_SUCCESS,
                          'describe': JOB_SUCCESS, 'translate': JOB_SUCCESS}, self._states(card))
        self.assertEqual((1, 1), (len(self.heard), len(self.framed)), 'nothing was redone')
        self.assertIn('a red car', card.result_text)
        self.assertIn('hello from the track', card.result_text)
        self.assertEqual(1, len(card.frame_captions))

    def test_changing_the_vision_model_does_not_listen_to_the_track_again(self):
        """ANOTHER model than the one the key frames had drawn under « auto » (BLIP here) : since
        2026-12-24 (`ROUTE §10.6`, rule (a)) naming the very model a step employed stales nothing —
        the key frames stay, only what employed another model is replayed."""
        card = self._run(self._video())
        self.assertEqual('describer:blip', self.framed[-1], 'drawn under « auto »')
        Description.objects.filter(pk=card.pk).update(vision_model='describer:blip')
        card.refresh_from_db()
        self.assertEqual({'describe', 'translate'}, PIPELINE.refresh(card),
                         'the key frames employed that very model : nothing of theirs to redo')
        other = 'ollama:qwen3.8:latest'
        Description.objects.filter(pk=card.pk).update(vision_model=other)
        card.refresh_from_db()
        self.assertEqual({'frames'}, PIPELINE.refresh(card), 'another model : the key frames too')
        self._run(card)
        self.assertEqual((1, 2), (len(self.heard), len(self.framed)))
        self.assertEqual(other, self.framed[-1])

    def test_under_auto_the_key_frames_draw_their_model_from_the_select(self):
        """`ROUTE §10.6` 5.5 (2026-12-14) : un sous-process tire son modèle par sa tâche — sous
        « auto », les images-clés reçoivent le tirage commun du select `vision_model` (il était
        BLIP en dur), BLIP quand le tirage ne rend rien."""
        for drawn, expected in (('ollama:qwen3.8:latest', 'ollama:qwen3.8:latest'),
                                ('', 'describer:blip')):
            with self.subTest(drawn=drawn), \
                    mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                               return_value=drawn) as draw:
                self._run(self._video())
            self.assertEqual(expected, self.framed[-1])
            self.assertIn(('describer', 'vision_model'),
                          [(c.kwargs.get('app_id'), c.kwargs.get('field'))
                           for c in draw.call_args_list])

    def test_the_draft_is_translated_by_the_common_process_for_the_card_account(self):
        """2026-12-21 (Fabien : « un seul service de traduction partout », puis « deux process
        séparés ») : the description is DRAFTED by `describe` in the language its model writes,
        then the common « Traduction » process (`translation_process`) renders it in the output
        language — through the common translator, FOR the card's account, on its own line, which
        names the translator. A refused translation fails ITS line and says why: the draft stays,
        nothing upstream is redone (before, the image and video backends translated themselves, in
        French only, and a refusal was a console line under a « done » card)."""
        from wama.common.utils import translator
        key = 'ollama:translategemma:12b'
        self.detected = 'en'
        answer = {'ok': True, 'text': 'Une voiture rouge.', 'model': key}
        with mock.patch.object(translator, 'drawn_translator', return_value=key), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed') as route, \
                mock.patch.object(translator.TranslatorService, '__init__', return_value=None) as built, \
                mock.patch.object(translator.TranslatorService, 'translate',
                                  return_value=answer) as run:
            card = self._run(self._video(output_language='fr'))
        self.assertEqual(JOB_SUCCESS, self._states(card)['translate'])
        # Drawn for a card in « auto » : it may hand over (`relay`, 2026-12-23).
        self.assertEqual([{'model': key, 'user': self.user, 'relay': True}],
                         [c.kwargs for c in built.call_args_list])
        self.assertIn(key, [c.args[0] for c in route.call_args_list])
        self.assertEqual(('en', 'fr'), run.call_args.args[1:])
        self.assertIn('a red car', card.draft_text)
        self.assertEqual('Une voiture rouge.', card.result_text)
        self.assertEqual(key, process_runs.lines(card).get(node_id='translate').model_key)
        with mock.patch.object(translator, 'drawn_translator', return_value=key), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'), \
                mock.patch.object(translator.TranslatorService, '__init__', return_value=None), \
                mock.patch.object(translator.TranslatorService, 'translate',
                                  return_value={'ok': False, 'error': 'refusé'}):
            card = self._run(self._video(output_language='fr'))
        states = self._states(card)
        self.assertEqual(JOB_SUCCESS, states['describe'])
        self.assertNotEqual(JOB_SUCCESS, states['translate'])
        self.assertIn('refusé', card.error_message)
        self.assertIn('a red car', card.draft_text, 'the draft is kept')

    def test_the_translator_is_the_model_of_the_translation_step_chosen_by_its_select(self):
        """2026-12-21 (Fabien : « il faut aligner ») : the translator is declared like every model
        of a step — its select (`translation_model`, task `translation`) is watched by the
        « Traduction » step, never by `describe`: changing it replays the translation alone. A
        designated key goes to the route (`ctx.ensure_model`) and to the service (which hands over
        to the next translator if it does not answer, and says so — 2026-12-22). A draft already in
        the output language is kept as is: nothing translated, nothing installed."""
        from wama.common.utils import translator
        key = 'ollama:translategemma:12b'
        self.assertIn('translation_model', PIPELINE.model_settings(PIPELINE.spec('translate')))
        self.assertNotIn('translation_model', PIPELINE.model_settings(PIPELINE.spec('describe')))
        answer = {'ok': True, 'text': 'Une voiture rouge.', 'model': key}
        for detected, expected in (('en', [key]), ('fr', [])):
            self.detected = detected
            with self.subTest(detected=detected), \
                    mock.patch.object(translator.TranslatorService, '__init__',
                                      return_value=None) as built, \
                    mock.patch.object(translator.TranslatorService, 'translate', return_value=answer), \
                    mock.patch('wama.common.utils.model_readiness.ensure_installed') as route:
                card = self._run(self._video(output_language='fr', translation_model=key))
                self.assertEqual(expected, [c.kwargs.get('model') for c in built.call_args_list])
                self.assertEqual(expected, [c.args[0] for c in route.call_args_list
                                            if c.args[0] == key])
                self.assertEqual(JOB_SUCCESS, self._states(card)['translate'])
        Description.objects.filter(pk=card.pk).update(translation_model='auto')
        card.refresh_from_db()
        self.assertEqual({'translate'}, PIPELINE.refresh(card))


class CardContextReadByTheProcessesTest(_Cards):
    """The documents joined to a card guide its DESCRIPTION, its summary and its coherence check
    (2026-12-03, the plan of 2026-09-30: « a domain document guides the description »), and changing
    them replays these three — never the transcription."""

    def _join(self, card, *texts):
        from wama.common.utils.media_paths import ReceivedInput
        from wama.common.utils.port_fields import store_port_inputs
        store_port_inputs(card, 'context_document', [
            ReceivedInput(f'c{i}.md', ContentFile(text.encode('utf-8'), name=f'c{i}.md'))
            for i, text in enumerate(texts)])

    def test_every_process_that_writes_receives_it(self):
        long_text = b'The test protocol of the project. ' * 60      # long enough to be condensed
        makers = {'audio': self._audio, 'video': self._video,
                  'document': lambda **f: self._card('document', 'a.txt', long_text, **f)}
        for nature, make in makers.items():
            with self.subTest(nature=nature):
                card = make(generate_summary=True, verify_coherence=True, max_length=1,
                            llm_model='ollama:qwen3.8:latest')
                self._join(card, 'SIMU is the name of the project.')
                self.contexts.clear()
                self._run(card)
                self.assertEqual(3, len(self.contexts), 'description, summary, coherence')
                self.assertTrue(all('SIMU is the name' in c for c in self.contexts), self.contexts)

    def test_an_image_is_seen_with_it_and_blip_says_it_cannot_read_it(self):
        from wama.common.utils import llm_utils
        from wama.describer.backends import image_backend
        card = self._card('image', 'a.png', _png())
        options = {'output_language': 'en', 'context': 'SIMU is the name of the project.'}
        with mock.patch.object(llm_utils, 'ollama_chat', return_value=('a red square', None)) as chat:
            image_backend.describe_image(card.input_file.path,
                                         options={**options, 'vision_model': 'ollama:gemma4:e4b'})
        messages = chat.call_args.args[0]
        self.assertIn('SIMU is the name', messages[0]['content'])
        self.assertTrue(messages[-1]['images'])
        said, fake = [], mock.MagicMock()
        fake.process.return_value = 'a red square'
        with mock.patch('wama.describer.backends.get_blip', return_value=fake):
            image_backend.describe_image(card.input_file.path, console=said.append,
                                         options={**options, 'vision_model': 'describer:blip'})
        self.assertTrue(any('Contexte joint sans effet' in line for line in said), said)

    def test_the_key_frames_of_a_video_are_seen_with_it(self):
        from wama.describer.backends import image_backend, video_backend
        context = 'SIMU is the name of the project.'
        with mock.patch.object(video_backend, 'extract_frames', return_value=['f1.jpg']), \
                mock.patch.object(image_backend, '_describe_with_vision_model',
                                  return_value=('a road', None)) as seen:
            video_backend.caption_frames('/nowhere/a.mp4', {'vision_model': 'ollama:gemma4:e4b',
                                                            'context': context}, duration=10)
        self.assertIn(context, seen.call_args.args)
        card = self._video()
        self._join(card, context)
        self._run(card)
        self.assertIn(context, self.framed_with[-1])

    def test_a_short_text_returned_as_is_says_the_context_had_no_effect(self):
        from wama.describer.backends import audio_backend, text_backend
        card = self._card('document', 'a.txt', b'A short note.')
        for call, options in ((text_backend.describe_text, {}),
                              (audio_backend.describe_audio, {'transcript': 'A short speech.'})):
            for context, expected in (('SIMU', 1), ('', 0)):
                said = []
                call(card.input_file.path, options={**options, 'context': context}, console=said.append)
                self.assertEqual(expected, sum('Contexte joint sans effet' in s for s in said), said)

    def test_changing_it_replays_its_readers_and_keeps_the_transcription(self):
        card = self._audio(generate_summary=True, verify_coherence=True)
        self._join(card, 'first', 'second')
        card = self._run(card)
        self.assertEqual(set(), PIPELINE.refresh(card))
        from wama.common.utils.port_fields import input_rows
        list(input_rows(card, 'context_document'))[1].delete()     # the second file alone goes
        self.assertEqual({'describe', 'translate', 'summarize', 'coherence'}, PIPELINE.refresh(card))

    def test_a_card_rendered_before_the_context_was_watched_stays_valid(self):
        card = self._audio()
        self._join(card, 'joined before the watch')
        card = self._run(card)
        for row in process_runs.lines(card):
            row.settings_snapshot = {k: v for k, v in (row.settings_snapshot or {}).items()
                                     if k != 'context_document'}
            row.save()
        self.assertEqual(set(), PIPELINE.refresh(card))


class ModelChoiceTest(SimpleTestCase):

    def test_the_language_model_is_the_style_tier_under_auto_and_the_designated_one_otherwise(self):
        from wama.describer.backends.model_choice import llm_for
        with mock.patch('wama.common.utils.llm_utils.get_describer_model',
                        return_value='tier-llm') as tier:
            self.assertEqual(('tier-llm', None), llm_for({'llm_model': 'auto'}, 'audio', 'summary'))
        tier.assert_called_once_with('audio', 'summary')
        self.assertEqual(('gemma4:12b', 'ollama'),
                         llm_for({'llm_model': 'ollama:gemma4:12b'}, 'audio', 'summary'))

    def test_a_remote_model_is_its_providers_for_language_as_for_vision(self):
        """2026-12-10 : the language select opens the remote models (`options_cloud`) — called for
        the card's account by the helpers. The vision select too since 2026-12-24 (Fabien's decision ;
        this guard held the opposite) — a source nothing here can call is still refused."""
        from wama.describer.backends.model_choice import llm_for, llm_key_of, vision_for
        self.assertEqual(('gpt-oss-120b', 'albert'),
                         llm_for({'llm_model': 'albert:gpt-oss-120b'}, 'text', 'detailed'))
        self.assertEqual('albert:gpt-oss-120b', llm_key_of('gpt-oss-120b', 'albert'))
        self.assertEqual('ollama:tier-llm', llm_key_of('tier-llm', None))
        self.assertEqual('albert:some-vision', vision_for({'vision_model': 'albert:some-vision'}))
        with self.assertRaises(ValueError):
            vision_for({'vision_model': 'imager:hunyuan-image-2.1'})

    def test_the_vision_model_is_the_cascade_under_auto_blip_or_the_designated_one(self):
        from wama.describer.backends.model_choice import BLIP_KEY, vision_for
        self.assertIsNone(vision_for({'vision_model': 'auto'}))
        self.assertEqual(BLIP_KEY, vision_for({'vision_model': 'describer:blip'}))
        self.assertEqual('ollama:gemma4:e4b', vision_for({'vision_model': 'ollama:gemma4:e4b'}))

    def test_the_vision_candidates_are_the_cascade_describe_image_tries(self):
        """The backend called ALONE (the glue designates a model, `workers._see`) : the designated
        model alone ; under « auto » the best Ollama vision model then BLIP, its fallback ; BLIP alone
        under the GPU guard or without any Ollama vision model. Catalogue keys since 2026-12-24."""
        from wama.describer.backends import image_backend
        from wama.describer.backends.model_choice import BLIP_KEY
        for best, guard, options, expected in (
                ('gemma4:12b', False, {'vision_model': 'auto'}, ['ollama:gemma4:12b', BLIP_KEY]),
                ('gemma4:12b', False, {'vision_model': 'ollama:gemma4:e4b'}, ['ollama:gemma4:e4b']),
                ('gemma4:12b', False, {'vision_model': 'describer:blip'}, [BLIP_KEY]),
                ('gemma4:12b', True, {}, [BLIP_KEY]),
                (None, False, {}, [BLIP_KEY])):
            with self.subTest(best=best, guard=guard, options=options), \
                    mock.patch.object(image_backend, '_best_ollama_vision_model', return_value=best), \
                    mock.patch.object(image_backend, '_gpu_safe_mode', return_value=guard):
                self.assertEqual(expected, image_backend.vision_candidates(options))


class CaptionInstantsTest(SimpleTestCase):
    """A caption is dated at the instant of ITS frame : ffmpeg (`fps=1/interval`) gives the frame
    of the middle of each interval (measured 2026-11-25). They used to say `rank × 10`."""

    def test_the_frame_of_a_rank_is_the_middle_of_its_interval(self):
        from wama.describer.backends.video_backend import instant_of
        self.assertEqual([5, 15, 25], [instant_of(rank, 10) for rank in range(3)])
        self.assertEqual([16.5, 49.5], [instant_of(rank, 33) for rank in range(2)])

    def test_a_long_video_dates_its_captions_on_the_interval_it_was_sampled_at(self):
        """Beyond 3 minutes the interval stretches (18 frames at most) : six minutes are sampled
        every 20 s, and the captions say 10 s, 30 s — not 0 s, 10 s."""
        from wama.describer.backends import image_backend, video_backend
        sampled = []

        def frames(path, interval, max_frames, dest_dir=None):
            sampled.append(interval)
            return ['f1.jpg', 'f2.jpg']

        with mock.patch.object(video_backend, 'extract_frames', frames), \
                mock.patch.object(image_backend, '_describe_with_vision_model', return_value=('a road', None)):
            captions = video_backend.caption_frames(
                '/nowhere/long.mp4', {'vision_model': 'ollama:gemma4:e4b'}, duration=360)
        self.assertEqual([20], sampled)
        self.assertEqual([(1, 10), (2, 30)], [(c['frame'], c['time']) for c in captions])

    def test_under_the_card_cut_frames_come_from_the_kept_ranges_dated_on_the_source(self):
        """2026-12-01 (`ROUTE §10.7.14 ⑱`) : a real 3 s video, the card keeps [0, 1] and [2, 3] ;
        one frame a second is drawn from the kept 2 s only (ffmpeg, the common cut graph). And
        the captions are dated on the SOURCE axis : keeping [0, 10] and [30, 40], the frames of
        the kept 20 s (every 10 s, at 5 and 15 s of the kept axis) are at 5 s and 35 s."""
        import shutil
        import tempfile

        from wama.common.tests.helpers import video_with_sound
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        from wama.describer.backends import video_backend
        if not get_ffmpeg_exe():
            self.skipTest('ffmpeg absent')
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        source = video_with_sound(folder, 'clip.mp4', 'aac')
        kept = [[0.0, 1.0], [2.0, 3.0]]
        drawn = video_backend.extract_frames(source, 1, 18, dest_dir=folder, kept=kept)
        self.assertEqual(2, len(drawn), 'one frame per kept second')

        def describe(frames, progress, console, interval=10):
            return [{'frame': i + 1, 'time': video_backend.instant_of(i, interval),
                     'description': 'x'} for i, _ in enumerate(frames)]
        with mock.patch.object(video_backend, 'describe_frames', describe), \
                mock.patch.object(video_backend, 'extract_frames',
                                  side_effect=lambda *a, **kw: ['f1.jpg', 'f2.jpg']) as extract:
            long_kept = [[0.0, 10.0], [30.0, 40.0]]
            captions = video_backend.caption_frames(source, {}, kept=long_kept)
        self.assertEqual(long_kept, extract.call_args.kwargs['kept'])
        self.assertEqual(10, extract.call_args.args[1], 'the interval of the kept 20 s')
        self.assertEqual([5, 35], [c['time'] for c in captions])

    def test_the_captions_of_a_card_are_its_marks_under_the_common_names(self):
        from wama.common.catalog import marks
        card = SimpleNamespace(_meta=Description._meta, frame_captions=[
            {'frame': 1, 'time': 5, 'description': 'a road'},
            {'frame': 2, 'time': 15, 'description': 'a roundabout'},
            {'frame': 3, 'description': 'undated : not a mark'}])
        self.assertEqual(
            [{'time': 5.0, 'description': 'a road', 'frame': 1, 'origin': 'frames'},
             {'time': 15.0, 'description': 'a roundabout', 'frame': 2, 'origin': 'frames'}],
            marks.read_track(card, 'captions'))


class DesignatedVisionModelTest(TestCase):

    def setUp(self):
        import tempfile
        handle = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        handle.write(_png())
        handle.close()
        self.path = handle.name
        self.addCleanup(lambda: __import__('os').remove(self.path))

    def test_a_designated_model_that_does_not_answer_is_an_error_not_a_blip_fallback(self):
        from wama.describer.backends import image_backend
        with mock.patch.object(image_backend, '_describe_with_vision_model',
                               return_value=(None, 'no answer')), \
                mock.patch('wama.describer.backends.get_blip') as blip:
            with self.assertRaises(RuntimeError):
                image_backend.describe_image(self.path, options={'vision_model': 'ollama:gemma4:e4b',
                                                                 'output_language': 'en'})
        blip.assert_not_called()

    def test_designating_blip_skips_the_ollama_cascade(self):
        from wama.describer.backends import image_backend
        fake = mock.MagicMock()
        fake.process.return_value = 'a red square'
        with mock.patch.object(image_backend, '_describe_with_vision_model') as ollama, \
                mock.patch('wama.describer.backends.get_blip', return_value=fake):
            text = image_backend.describe_image(self.path, options={
                'vision_model': 'describer:blip', 'output_language': 'en'})
        ollama.assert_not_called()
        self.assertIn('red square', text.lower())

    def test_under_auto_the_cascade_is_unchanged(self):
        from wama.describer.backends import image_backend
        with mock.patch.object(image_backend, '_best_ollama_vision_model', return_value='gemma4:12b'), \
                mock.patch.object(image_backend, '_gpu_safe_mode', return_value=False), \
                mock.patch.object(image_backend, '_describe_with_vision_model',
                                  return_value=('a red square', None)) as ollama:
            text = image_backend.describe_image(self.path, options={'output_language': 'en'})
        self.assertEqual('ollama:gemma4:12b', ollama.call_args[0][0])
        self.assertEqual('A red square.', text)

    def test_under_the_gpu_guard_auto_goes_to_blip_without_asking_ollama(self):
        from wama.describer.backends import image_backend
        fake = mock.MagicMock()
        fake.process.return_value = 'a red square'
        with mock.patch.object(image_backend, '_gpu_safe_mode', return_value=True), \
                mock.patch.object(image_backend, '_best_ollama_vision_model') as best, \
                mock.patch.object(image_backend, '_describe_with_vision_model') as ollama, \
                mock.patch('wama.describer.backends.get_blip', return_value=fake):
            text = image_backend.describe_image(self.path, options={'output_language': 'en'})
        best.assert_not_called()
        ollama.assert_not_called()
        self.assertIn('red square', text.lower())


class RemoteVisionTest(_Cards):
    """2026-12-24 (Fabien : « ouvre le Describer aux distants ») : the vision model may be a REMOTE one
    — for an image as for the key frames, for the card's account, and only where the profile lets a
    picture leave."""

    REMOTE = 'ilaas:gemma-4-31b'

    def _image(self, **fields):
        return self._card('image', 'a.png', _png(), **fields)

    def _seen(self, card, drawn, answers, cloud=(), refusal=''):
        """Runs `card` ; `drawn` : what the common draw returns, in order ; `answers` : by key, what
        each model answers. Returns the keys called, the draws' exclusions and the console."""
        from wama.describer.backends import image_backend
        called, said = [], []

        def see(key, path, prompt, sampling=None, context='', user=None):
            called.append((key, user))
            return answers[key]
        blip = mock.MagicMock()
        blip.process.return_value = 'a red square'
        with mock.patch.object(image_backend, '_describe_with_vision_model', side_effect=see), \
                mock.patch('wama.describer.backends.get_blip', return_value=blip), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'), \
                mock.patch('wama.common.utils.auto_model.declared_cloud_keys',
                           return_value=list(cloud)), \
                mock.patch('wama.common.privacy.gate.picture_refusal', return_value=refusal), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           side_effect=list(drawn)) as draw, \
                mock.patch('wama.common.utils.task_skeleton.TaskContext.console',
                           side_effect=lambda text, *a, **k: said.append(str(text))):
            self._run(card)
        vision = [c.kwargs for c in draw.call_args_list if c.kwargs.get('field') == 'vision_model']
        return called, [k.get('exclude') for k in vision], said

    def _models(self, card):
        return next(r for r in process_runs.lines(card) if r.node_id == 'describe').model_key

    def test_an_image_under_auto_is_seen_by_the_drawn_remote_model_for_its_account(self):
        card = self._image()
        called, _excluded, _said = self._seen(card, [self.REMOTE],
                                              {self.REMOTE: ('a red square', None)})
        self.assertEqual([(self.REMOTE, self.user)], called)
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual(self.REMOTE, self._models(card))

    def test_a_drawn_model_that_fails_hands_over_then_blip_closes(self):
        card, local = self._image(), 'ollama:gemma4:12b'
        called, excluded, said = self._seen(
            card, [self.REMOTE, local], {self.REMOTE: (None, 'quota reached'), local: (None, 'mute')})
        self.assertEqual([self.REMOTE, local], [key for key, _ in called])
        self.assertEqual([[], [self.REMOTE]], excluded)
        self.assertEqual('describer:blip', self._models(card))
        self.assertTrue(any('quota reached' in line for line in said), said)

    def test_a_source_the_profile_sends_no_picture_to_is_left_out_of_the_draw(self):
        card = self._image()
        _called, excluded, _said = self._seen(card, ['describer:blip'], {}, cloud=[self.REMOTE],
                                              refusal='protected')
        self.assertEqual([[self.REMOTE]], excluded)

    def test_a_chosen_remote_model_that_fails_is_an_error_with_its_reason(self):
        card = self._image(vision_model=self.REMOTE)
        with mock.patch('wama.common.utils.auto_model.chosen_model_relays',
                        return_value=[self.REMOTE]):
            called, _excluded, _said = self._seen(card, [], {self.REMOTE: (None, 'quota reached')})
        self.assertEqual([self.REMOTE], [key for key, _ in called])
        self.assertEqual('FAILURE', card.status)
        self.assertIn('quota reached', card.error_message)

    def test_the_queue_of_a_description_follows_the_model_it_will_play(self):
        """2026-12-25 (Fabien : « l'auto sur du distant, ça ne doit pas attendre en file ») : an image is
        described by the vision model, any other content by the language one — only the one that plays
        says whether the step holds the card. The draw of « auto » is made once and kept."""
        from wama.common.utils import task_skeleton
        from wama.model_manager.models import AIModel
        AIModel.objects.get_or_create(model_key=self.REMOTE, defaults={
            'name': 'm', 'model_type': 'llm', 'source': 'ilaas', 'execution': 'cloud'})
        spec = next(s for s in PIPELINE.specs if s.key == 'describe')
        local = 'ollama:gemma4:12b'
        text = self._card('text', 'a.txt', b'one two three')
        for card, vision, language, remote in (
                (self._image(), self.REMOTE, local, True), (self._image(), local, self.REMOTE, False),
                (text, self.REMOTE, local, False), (text, local, self.REMOTE, True)):
            with self.subTest(kind=card.pk, vision=vision, language=language), \
                    mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                               return_value=vision) as draw:
                ctx = task_skeleton.TaskContext('describer', Description, card)
                ctx.__dict__['_setting_models'] = {'llm_model': language, 'vision_model': 'auto'}
                self.assertEqual(remote, task_skeleton._plays_remote(PIPELINE, spec, ctx))
                task_skeleton._plays_remote(PIPELINE, spec, ctx)
                self.assertLessEqual(draw.call_count, 1, 'drawn once for the launch')

    def test_a_remote_model_that_fails_on_a_key_frame_stops_there(self):
        """Its refusal (quota, key, profile) holds for the next frames : each would wait again."""
        from wama.describer.backends import image_backend, video_backend
        for model, calls in ((self.REMOTE, 1), ('ollama:gemma4:e4b', 3)):
            with self.subTest(model=model), \
                    mock.patch.object(image_backend, '_describe_with_vision_model',
                                      return_value=(None, 'quota reached')) as seen, \
                    self.assertRaisesMessage(RuntimeError, 'quota reached'):
                video_backend.describe_frames_with(model, ['1.jpg', '2.jpg', '3.jpg'], user=self.user)
            self.assertEqual(calls, seen.call_count)


class StandaloneContractTest(SimpleTestCase):
    """The backends keep their common « text » contract (the twin calls them alone): without the
    upstream results in `options`, they make them themselves."""

    def test_an_audio_described_alone_is_transcribed_by_the_requested_model(self):
        from wama.describer.backends import audio_backend
        with mock.patch.object(audio_backend, 'transcribe_speech',
                               return_value='short words') as heard:
            text = audio_backend.describe_audio('x.wav', options={'asr_model': 'auto'})
        heard.assert_called_once()
        self.assertIn('short words', text)

    def test_an_audio_whose_transcription_is_given_is_not_listened_to(self):
        from wama.describer.backends import audio_backend
        with mock.patch.object(audio_backend, 'transcribe_speech') as heard:
            text = audio_backend.describe_audio('x.wav', options={'transcript': 'given words'})
        heard.assert_not_called()
        self.assertIn('given words', text)


class TranscriptionBrickTest(SimpleTestCase):
    """`whisper_utils.transcribe_audio` runs any transcription model of the catalogue."""

    def _backend(self):
        from wama.common.backends.speech_to_text_base import TranscriptionResult
        backend = mock.MagicMock(max_audio_seconds=None)
        backend.load.return_value = True
        backend.transcribe.return_value = TranscriptionResult(success=True, text='hi',
                                                              language='en', segments=[])
        return backend

    def test_without_a_key_it_is_whisper_large_v3_as_before(self):
        from wama.common.utils import whisper_utils
        backend = self._backend()
        with mock.patch('wama.transcriber.backends.manager.get_backend',
                        return_value=backend) as get:
            self.assertEqual('hi', whisper_utils.transcribe_audio('x.wav').text)
        get.assert_called_once_with('whisper')
        backend.load.assert_called_once_with('large-v3')

    def test_a_designated_key_is_resolved_loaded_and_cut_by_the_transcriber_rule(self):
        from wama.common.utils import whisper_utils
        from wama.transcriber.backends.manager import TranscriberBackendManager
        backend, user = self._backend(), object()
        with mock.patch('wama.transcriber.backends.manager.get_backend',
                        return_value=backend) as get, \
                mock.patch.object(TranscriberBackendManager, 'model_for_request',
                                  return_value='Qwen3-ASR-0.6B'), \
                mock.patch('wama.transcriber.workers._transcribe_maybe_chunked',
                           return_value=backend.transcribe.return_value) as cut:
            whisper_utils.transcribe_audio('x.wav', model_key='transcriber:qwen3-asr-0.6b',
                                           user=user, duration=4000.0)
        get.assert_called_once_with('transcriber:qwen3-asr-0.6b', user=user)
        backend.load.assert_called_once_with('Qwen3-ASR-0.6B')
        self.assertEqual(4000.0, cut.call_args[0][2])

    def _heard_with(self, cap, **options):
        """What the engine receives, and how many times the language probe listened."""
        from wama.common.utils import spoken_language, whisper_utils
        from wama.transcriber.backends.manager import TranscriberBackendManager
        backend = self._backend()
        backend.max_audio_seconds = cap
        with mock.patch('wama.transcriber.backends.manager.get_backend', return_value=backend), \
                mock.patch.object(TranscriberBackendManager, 'model_for_request', return_value='x'), \
                mock.patch.object(spoken_language, 'probe_languages',
                                  return_value=[('en', 0.4), ('fr', 0.9), ('fr', 0.9)]) as probe, \
                mock.patch('wama.transcriber.workers._transcribe_maybe_chunked',
                           return_value=backend.transcribe.return_value) as cut:
            whisper_utils.transcribe_audio('song.mp3', model_key='transcriber:qwen3-asr-1.7b',
                                           user=object(), duration=221.5, **options)
        return cut.call_args[0][3], probe.call_count

    def test_an_engine_that_hears_by_passages_gets_the_language_of_the_whole_audio(self):
        """2026-12-24 : each 30 s passage detected its own language — the first of a French song
        came back in English. With the task, the transcriber's probe decides for all of them, and
        its model is asked to the route first."""
        task = mock.Mock()
        sent, probed = self._heard_with(30, ctx=task)
        self.assertEqual(('fr', 1), (sent['language'], probed))
        task.ensure_model.assert_called_once()

    def test_counter_proof_the_probe_only_listens_when_it_decides_something(self):
        self.assertEqual((None, 0), (lambda sent, n: (sent['language'], n))(*self._heard_with(30)),
                         'without a task : as before, a language per passage')
        self.assertEqual((None, 0), (lambda sent, n: (sent['language'], n))(
            *self._heard_with(None, ctx=mock.Mock())), 'an engine that hears the whole file decides alone')
        self.assertEqual(('de', 0), (lambda sent, n: (sent['language'], n))(
            *self._heard_with(30, ctx=mock.Mock(), language='de')), 'an imposed language is kept')

    def test_a_remote_model_without_a_user_is_refused(self):
        from wama.common.utils import whisper_utils
        from wama.transcriber.backends.manager import TranscriberBackendManager
        with mock.patch.object(TranscriberBackendManager, '_is_remote_key', return_value=True), \
                mock.patch('wama.transcriber.backends.manager.get_backend') as get:
            with self.assertRaises(RuntimeError):
                whisper_utils.transcribe_audio('x.wav', model_key='albert:whisper-large-v3')
        get.assert_not_called()


class TranscriptionDrawTest(TestCase):

    def test_auto_draws_in_the_transcription_domain_whisper_first_with_the_card_slider(self):
        user = User.objects.create_user('describer_draw', password='x')
        card = Description.objects.create(user=user, asr_model='auto', quality_intent=20)
        seen = {}

        def fake_select(source, **kwargs):
            seen.update(kwargs)
            return 'transcriber:whisper'

        with mock.patch('wama.model_manager.services.select_model_id', fake_select):
            self.assertEqual('transcriber:whisper', workers.asr_key(card))
        self.assertEqual('transcription', seen.get('task'))
        self.assertEqual(['whisper', 'vibevoice', 'qwen'], seen.get('priority'))
        self.assertEqual(['work_audio'], seen.get('available_inputs'))
        self.assertEqual(20, seen.get('quality_intent'))

    def test_a_designated_model_is_kept(self):
        user = User.objects.create_user('describer_draw2', password='x')
        card = Description.objects.create(user=user, asr_model='transcriber:canary-1b-v2')
        self.assertEqual('transcriber:canary-1b-v2', workers.asr_key(card))


class CardAndViewsTest(_Cards):

    def _client(self):
        from wama.accounts.permissions import GROUP_PREFIX
        for role in ('communication', 'recherche'):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        client = Client(HTTP_HOST='localhost')
        client.force_login(self.user)
        return client

    def test_a_process_is_launched_alone_by_its_button_and_refused_where_it_has_no_object(self):
        audio = self._run(self._audio(generate_summary=True))
        image = self._card('image', 'a.png', _png(), status='SUCCESS')
        client = self._client()
        with mock.patch('wama.describer.workers.describe_content.apply_async',
                        return_value=SimpleNamespace(id='t-bounded')) as sent:
            ok = client.post(reverse('describer:start_process', args=[audio.pk, 'summarize']))
            refused = client.post(reverse('describer:start_process', args=[image.pk, 'frames']))
        self.assertEqual(200, ok.status_code)
        self.assertEqual({'process': 'summarize'}, sent.call_args.kwargs['kwargs'])
        self.assertEqual(400, refused.status_code)
        audio.refresh_from_db()
        self.assertTrue(audio.result_text, 'the button of one process erases nothing')

    def test_the_card_shows_its_processes_with_a_checkbox_for_each_option(self):
        card = self._audio(generate_summary=False, verify_coherence=True, status='PENDING')
        html = self._client().get(reverse('describer:card_html', args=[card.pk])).content.decode()
        for key in ('transcribe', 'describe', 'summarize', 'coherence'):
            self.assertIn(f'data-process="{key}"', html)
        self.assertIn('data-toggle-field="generate_summary"', html)
        self.assertIn('data-element-status="PENDING"', html)

    def test_a_summary_switched_off_is_no_longer_served(self):
        card = self._run(self._audio(generate_summary=True))
        Description.objects.filter(pk=card.pk).update(generate_summary=False)
        payload = self._client().get(reverse('describer:progress', args=[card.pk])).json()
        self.assertEqual('', payload['summary'])
        # An option switched off stays on the strip, as its checkbox ; since 2026-11-07 every step
        # is carried — the frames of an AUDIO card are « sans objet », folded at the end since
        # 2026-11-08 (« une étape inutile n'a pas lieu d'apparaître »).
        self.assertEqual([('transcribe', 'active'), ('describe', 'active'), ('translate', 'active'),
                          ('summarize', 'off'), ('coherence', 'off'), ('frames', 'na')],
                         [(p['key'], p['state']) for p in payload['processes']])
        self.assertEqual([True, True, True, False, False, True],
                         [p['enabled'] for p in payload['processes']])
        self.assertEqual(['frames'], [p['key'] for p in payload['processes'] if p['hidden']])

    def test_the_settings_route_writes_the_model_of_each_role(self):
        card = self._audio(status='PENDING')
        r = self._client().post(reverse('describer:update_settings', args=[card.pk]),
                                {'asr_model': 'transcriber:canary-1b-v2',
                                 'llm_model': 'ollama:gemma4:12b', 'quality_intent': '80'})
        self.assertEqual(200, r.status_code)
        card.refresh_from_db()
        self.assertEqual(('transcriber:canary-1b-v2', 'ollama:gemma4:12b', 80),
                         (card.asr_model, card.llm_model, card.quality_intent))
        self.assertEqual('ollama:gemma4:12b', r.json()['llm_model'])

    def test_a_duplicate_carries_none_of_the_results(self):
        card = self._run(self._video(generate_summary=True))
        r = self._client().post(reverse('describer:duplicate', args=[card.pk]))
        copy = Description.objects.get(pk=r.json()['duplicated'])
        self.addCleanup(lambda: Description.objects.filter(pk=copy.pk).delete())
        self.assertEqual(('', '', [], ''), (copy.result_text, copy.transcript,
                                            copy.frame_captions, copy.summary))

    def test_the_assistant_launches_with_the_reset_of_the_card_button(self):
        """Since 2026-10-29 the button and the tool `start_describer` read ONE declaration, the
        one the views make to their factory (`item_views.declaration_for`)."""
        from wama.common.utils.item_views import declaration_for
        from wama.describer import views
        from wama.describer.models import Description
        self.assertIs(views._reset_for_relaunch, declaration_for(Description).reset_on_start)


class FacesOfTheDescriberTest(_Cards):
    """The common preview shows the describer processes as faces — the transcription, the
    key-frame captions, the summary; the description IS the output and is not repeated."""

    def test_the_faces_are_the_processes_that_rendered_something(self):
        from wama.common.utils.preview_utils import _process_faces
        card = self._run(self._video(generate_summary=True))
        output = {'name': 'description', 'mime_type': 'text/plain', 'content': card.result_text}
        faces = _process_faces('describer', card, RequestFactory().get('/'), None, output)
        self.assertEqual(['transcribe', 'frames', 'summarize'], list(faces))
        self.assertEqual('hello from the track', faces['transcribe'][1]['content'])
        self.assertIn('a red car', faces['frames'][1]['content'])

    def test_a_coherence_report_reads_its_score_notes_and_proposal(self):
        from wama.describer.function_specs import coherence_report
        card = self._run(self._audio(verify_coherence=True))
        report = coherence_report(card)
        self.assertEqual(90, report['score'])
        self.assertEqual(card.result_text.strip(), report['original'],
                         'the proposal is set against the description it checked')
        Description.objects.filter(pk=card.pk).update(verify_coherence=False)
        card.refresh_from_db()
        self.assertIsNone(coherence_report(card), 'an option switched off shows nothing')
