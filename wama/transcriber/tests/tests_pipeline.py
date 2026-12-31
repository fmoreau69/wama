"""The transcriber card carries FOUR processes — `WAMA_APP_GENERATION_ROUTE §10.6`, step P4 (second
pilot after the composer): transcribe (required) → diarize, summarize, coherence (optional, each
switched by a setting of the card).

What is held here, and why each point:

  * a launch replays ONLY what is no longer valid: changing the kind of summary must not
    transcribe again — the whole point of the split ;
  * the result of a process is erased when THAT process is replayed, no longer at the click of
    the launcher — otherwise replaying the summary would lose the transcription ;
  * an optional process that fails shows on ITS line and leaves the card « to be completed » —
    it used to be a console warning under a card that said « done » ;
  * an optional process switched off no longer weighs on the card ;
  * a process relaunched alone reads what the element kept (segments), not the memory of a task.
"""
import os
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.files.base import ContentFile
from django.test import Client, TestCase
from django.urls import reverse

from wama.common.models import JOB_FAILURE, JOB_PENDING, JOB_STALE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.transcriber import workers
from wama.transcriber.function_specs import PIPELINE
from wama.transcriber.models import Transcript


class _Pipeline(TestCase):
    """Shared fixture: one card, a stand-in ASR engine, pyannote and the LLM as stand-ins."""

    options = {'enable_diarization': True, 'generate_summary': True, 'verify_coherence': True}

    def setUp(self):
        from wama.common.services.ui_smoke import _wav_silence
        self.user = User.objects.create_user('transcriber_pipeline', password='x')
        self.item = Transcript(user=self.user, status='RUNNING', backend='auto', **self.options)
        self.item.audio.save('pipeline.wav', ContentFile(_wav_silence(1.0, 8000)), save=False)
        self.item.save()
        self.addCleanup(lambda: self.item.audio.delete(save=False))
        self.asr = self._asr()
        self.summaries, self.checks, self.diarized = [], [], []
        self.summary_error = None

    def _asr(self, native_diarization=False):
        from wama.common.backends.speech_to_text_base import TranscriptionResult, TranscriptionSegment
        asr = mock.MagicMock(display_name='Fake ASR', _current_model='fake-1')
        asr.name = 'fake'
        asr.supports_vad_filter = False
        asr.supports_diarization = native_diarization
        asr.max_audio_seconds = None           # no length limit : a mock would answer « one », of no value
        asr.load.return_value = True
        asr.transcribe.side_effect = lambda **kw: TranscriptionResult(
            success=True, text='bonjour à tous', language='fr',
            segments=[TranscriptionSegment('', 0.0, 0.5, 'bonjour'),
                      TranscriptionSegment('', 0.5, 1.0, 'à tous')])
        return asr

    def _diarize(self, audio_path, segments, **kwargs):
        self.diarized.append([s.text for s in segments])
        for index, segment in enumerate(segments):
            segment.speaker_id = f'SPEAKER_{index % 2:02d}'
        return segments

    def _summary(self, text, **kwargs):
        if self.summary_error:
            raise self.summary_error
        self.summaries.append(text)
        return {'summary': 'ils se saluent', 'key_points': ['salut'], 'action_items': []}

    def _check(self, text, *args, **kwargs):
        self.checks.append(text)
        self.rewording = kwargs.get('rewording')
        return {'score': 80, 'notes': ['rien'], 'suggestion': '', 'proposals': [
            {'at': text.index('tous'), 'passage': 'tous', 'replacement': 'toutes', 'reason': 'accord',
             'severity': 'error'}]}

    def _run(self, process=None):
        Transcript.objects.filter(pk=self.item.pk).update(status='RUNNING')
        with mock.patch.object(workers, 'get_backend', return_value=self.asr), \
                mock.patch('wama.common.utils.waveform.schedule_dense_peaks'), \
                mock.patch.object(workers, '_save_output_files'), \
                mock.patch('wama.common.utils.spoken_language.probe_languages',
                           return_value=[('fr', 0.95)]), \
                mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.common.backends.pyannote_diarizer.is_available',
                           return_value=True), \
                mock.patch('wama.common.backends.pyannote_diarizer.diarize',
                           side_effect=self._diarize), \
                mock.patch('wama.common.utils.llm_utils.generate_structured_summary',
                           side_effect=self._summary), \
                mock.patch('wama.common.utils.llm_utils.generate_meeting_summary',
                           side_effect=lambda text, **kw: self._summary(text)['summary']), \
                mock.patch('wama.common.utils.llm_utils.verify_text_coherence',
                           side_effect=self._check):
            workers.transcribe_without_preprocessing.run(self.item.pk, process)
        self.item.refresh_from_db()
        return self.item

    def _states(self):
        return {row.node_id: row.status for row in process_runs.lines(self.item)}

    def _counts(self):
        return (self.asr.transcribe.call_count, len(self.diarized), len(self.summaries),
                len(self.checks))


class FourProcessesTest(_Pipeline):

    def test_the_four_processes_run_in_order_and_each_has_its_line(self):
        item = self._run()
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual((1, 1, 1, 1), self._counts())
        self.assertEqual({'transcribe': JOB_SUCCESS, 'diarize': JOB_SUCCESS,
                          'summarize': JOB_SUCCESS, 'coherence': JOB_SUCCESS}, self._states())
        self.assertEqual('bonjour à tous', item.text)
        self.assertEqual(['SPEAKER_00', 'SPEAKER_01'], [s['speaker_id'] for s in item.segments_json])
        self.assertEqual(('ils se saluent', 80), (item.summary, item.coherence_score))
        self.assertIsNotNone(item.finished_at)
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(item))
        self.assertIsNone(process_runs.line(item), 'a pipeline card has no « main » line')

    def test_a_listening_cut_by_language_teaches_no_speed(self):
        """2026-12-30 : a sentence at a time an engine is up to six times slower ; the « auto » draw and the
        announced wait of every card read that speed."""
        heard = self.asr.transcribe.side_effect(audio_path='x')
        for cut, learned in ((True, 0), (False, 1)):
            heard.by_sentence = cut
            with mock.patch.object(workers, '_transcribe_maybe_chunked', return_value=heard), \
                    mock.patch.object(workers, 'transcriber_eta_key_size',
                                      return_value=('transcriber:whisper', 60.0, 'audio_sec')), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run') as record:
                self._run('transcribe')
            speeds = [c for c in record.call_args_list if c.args and c.args[0] == 'transcriber:whisper']
            self.assertEqual(learned, len(speeds), cut)

    def test_each_step_forgets_what_it_kept_in_the_service_of_an_environment(self):
        """`environment_runner.glue_handler` reads `glue.forget` : without it, a card started again with
        another model of the service was heard by the former one."""
        for key, glue in workers.PROCESSES.items():
            workers._RUNS[-1] = {'backend_name': 'former'}
            glue.forget(-1)
            self.assertNotIn(-1, workers._RUNS, key)

    def test_the_coherence_check_leaves_proposals_on_the_segments_and_never_touches_the_text(self):
        """2026-12-04 : the check returned one corrected text nobody could apply. Its passages are
        proposals placed at the TIME of the segment that holds them, the quality band reads the same
        ones, and the transcription keeps the words the engine heard. Rewording is off by default : a
        verbatim is only flagged (`TRANSCRIBER_CORRECTION §8.4`)."""
        from wama.common.services import text_proposals
        item = self._run()
        self.assertEqual([(0.5, 'tous', 'toutes', 'coherence')],
                         [(r['at'], r['passage'], r['replacement'], r['source'])
                          for r in text_proposals.rows(item)])
        self.assertEqual([None, 'error'], [s.get('coh_severity') for s in item.segments_json])
        self.assertEqual(['bonjour', 'à tous'], [s['text'] for s in item.segments_json])
        self.assertEqual('bonjour à tous', item.text)
        self.assertIs(False, self.rewording)
        Transcript.objects.filter(pk=item.pk).update(coherence_rewording=True)
        self._run('coherence')
        self.assertIs(True, self.rewording)
        self.assertEqual(1, len(text_proposals.rows(item)), 'a new check replaces its own proposals')

    def _llm_calls(self, drawn, draws=1):
        """Run the card with `drawn` as the draw for its account ; rend `[(étape, kwargs)]` des
        appels au résumé et à la cohérence. `draws` : how many times the launch draws (0 for a
        designated key)."""
        calls, summary, check = [], self._summary, self._check
        self._summary = lambda text, **kw: calls.append(('summary', kw)) or summary(text)
        self._check = lambda text, *a, **kw: calls.append(('coherence', kw)) or check(text, *a, **kw)
        with mock.patch('wama.common.utils.llm_utils.drawn_llm', return_value=drawn) as draw:
            item = self._run()
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual(['summary', 'coherence'], [name for name, _kw in calls])
        # 2026-12-12 : drawn ONCE for the launch (`ctx.setting_model`) — each step drew its own.
        self.assertEqual(draws, draw.call_count, 'the draw is kept from one step to the next')
        return calls

    def test_the_llm_model_the_card_designates_is_the_one_both_steps_call(self):
        """2026-12-12 (Fabien : « Oui pour le select llm_model au transcriber ») : the card declares
        the model of its summary and coherence, as the reader and the describer — a designated key
        is called as is, nothing is drawn, and both lines name it."""
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='albert:chosen-test', name='chosen-test', model_type='llm',
                               source='albert', execution='cloud', is_downloaded=True)
        Transcript.objects.filter(pk=self.item.pk).update(llm_model='albert:chosen-test')
        calls = self._llm_calls('albert:never-drawn', draws=0)
        for name, kwargs in calls:
            self.assertEqual(('chosen-test', 'albert'), (kwargs['model'], kwargs['provider']), name)
        lines = {row.node_id: row.model_key for row in process_runs.lines(self.item)}
        self.assertEqual(('albert:chosen-test', 'albert:chosen-test'),
                         (lines['summarize'], lines['coherence']))

    def test_the_summary_and_the_coherence_follow_the_model_drawn_for_the_account(self):
        """Lot #3871 (2026-12-10): the « sovereign cloud » option of the profile was never read —
        both steps called Ollama locally. They take the common draw for the card's account
        (`llm_utils.drawn_llm`), with its key (`user`), and their lines name the model."""
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='albert:gpt-test', name='gpt-test', model_type='llm',
                               source='albert', execution='cloud', is_downloaded=True)
        for name, kwargs in self._llm_calls('albert:gpt-test'):
            self.assertEqual(('gpt-test', 'albert', self.item.user_id),
                             (kwargs['model'], kwargs['provider'], kwargs['user'].pk), name)
        lines = {row.node_id: row.model_key for row in process_runs.lines(self.item)}
        self.assertEqual(('albert:gpt-test', 'albert:gpt-test'),
                         (lines['summarize'], lines['coherence']))

    def test_counter_test_without_an_open_cloud_the_local_funnel_decides_as_before(self):
        for name, kwargs in self._llm_calls(''):
            self.assertEqual(('', None), (kwargs['model'], kwargs['provider']), name)

    def test_a_card_without_any_option_has_a_single_process(self):
        Transcript.objects.filter(pk=self.item.pk).update(
            enable_diarization=False, generate_summary=False, verify_coherence=False)
        item = self._run()
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual({'transcribe': JOB_SUCCESS}, self._states())
        self.assertEqual((1, 0, 0, 0), self._counts())

    def test_changing_the_kind_of_summary_replays_the_summary_alone(self):
        self._run()
        Transcript.objects.filter(pk=self.item.pk).update(summary_type='meeting')
        self.item.refresh_from_db()
        self.assertEqual({'summarize'}, PIPELINE.refresh(self.item))
        self.assertEqual(JOB_STALE, PIPELINE.card_state(self.item))
        item = self._run()
        self.assertEqual((1, 1, 2, 1), self._counts(), 'neither the ASR nor pyannote ran again')
        self.assertEqual('bonjour à tous', item.text, 'the transcription was kept')
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(item))

    def test_a_valid_card_relaunched_replays_everything(self):
        self._run()
        self._run()
        self.assertEqual((2, 2, 2, 2), self._counts())

    def test_the_launcher_no_longer_erases_what_the_launch_may_keep(self):
        from wama.transcriber.views import _reset_for_relaunch
        item = self._run()
        _reset_for_relaunch(item)
        self.assertEqual(('bonjour à tous', 0), (item.text, item.progress))
        self.assertTrue(item.segments_json)

    def test_a_model_that_tells_the_speakers_itself_does_not_go_through_pyannote(self):
        self.asr = self._asr(native_diarization=True)
        item = self._run()
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual([], self.diarized)
        self.assertEqual(JOB_SUCCESS, self._states().get('diarize'),
                         'the line says the speakers were attributed — by the engine')


class ReplacingTheAudioTest(_Pipeline):

    def test_every_step_that_listens_watches_the_audio(self):
        """2026-12-31 : the audio of a card can be replaced ; the alignment listens too, without the
        `cut_inputs` by which the common guard (`tests_process_watched`) knows the other listeners."""
        listening = {'level', 'denoise', 'transcribe', 'align', 'diarize'}
        self.assertEqual(listening, {s.key for s in PIPELINE.specs if 'audio' in s.watched})


class OptionalProcessesTest(_Pipeline):

    def test_a_summary_that_fails_shows_on_its_line_and_leaves_the_card_to_be_completed(self):
        self.summary_error = RuntimeError('ollama is down')
        item = self._run()
        self.assertEqual('SUCCESS', item.status, 'the transcription is there: the element succeeded')
        states = self._states()
        self.assertEqual((JOB_SUCCESS, JOB_FAILURE, JOB_SUCCESS),
                         (states['transcribe'], states['summarize'], states['coherence']))
        self.assertIn('ollama is down', process_runs.line(item, 'summarize').error_message)
        self.assertEqual(JOB_PENDING, PIPELINE.card_state(item))
        # ▶ again completes ONLY what is missing.
        self.summary_error = None
        item = self._run()
        self.assertEqual((1, 1, 1, 1), self._counts())
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(item))
        self.assertEqual('ils se saluent', item.summary)

    def test_switching_the_failed_option_off_makes_the_card_successful_again(self):
        self.summary_error = RuntimeError('ollama is down')
        item = self._run()
        Transcript.objects.filter(pk=item.pk).update(generate_summary=False)
        item.refresh_from_db()
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(item))
        self.assertNotIn('summarize', [s.key for s in PIPELINE.applicable(item, 'auto')])

    def test_the_speakers_replayed_alone_read_the_kept_segments_and_stale_their_downstream(self):
        self._run()

        def other_voices(audio_path, segments, **kwargs):
            self.diarized.append([s.text for s in segments])
            for segment in segments:
                segment.speaker_id = 'SPEAKER_07'
            return segments
        self._diarize = other_voices
        item = self._run(process='diarize')
        self.assertEqual((1, 2, 1, 1), self._counts(), 'a bounded run never replays its downstream')
        self.assertEqual(['bonjour', 'à tous'], self.diarized[-1],
                         'the segments come from what the element kept, not from a task memory')
        self.assertEqual(['SPEAKER_07', 'SPEAKER_07'], [s['speaker_id'] for s in item.segments_json])
        self.assertEqual({'summarize', 'coherence'}, PIPELINE.refresh(item),
                         'who speaks changed: summary and coherence are stale')


class TranslationTest(_Pipeline):
    """2026-12-31 (Fabien) : the transcription in one's own language when the audio speaks another. The
    COMMON step (`translation_process`), beside the heard text, which it never touches."""

    options = {'enable_diarization': False, 'translate_transcript': True, 'output_language': 'en'}

    def _translated(self, found='fr', process=None):
        from wama.common.services import translation_process
        from wama.common.utils.translator import TranslatorService
        answer = {'ok': True, 'text': 'hello everyone', 'model': 'albert:mistral', 'relays': []}
        with mock.patch('wama.common.utils.text_language.detect_text_language', return_value=found), \
                mock.patch.object(translation_process, 'translator_for', return_value='albert:mistral'), \
                mock.patch.object(TranslatorService, 'translate', return_value=answer) as asked:
            return self._run(process), asked

    def test_the_translation_is_kept_beside_the_heard_text(self):
        item, asked = self._translated()
        self.assertEqual(('SUCCESS', 'bonjour à tous', 'fr', 'hello everyone'),
                         (item.status, item.text, item.language, item.translated_text))
        asked.assert_called_once()
        self.assertEqual({'transcribe': JOB_SUCCESS, 'translate': JOB_SUCCESS}, self._states())

    def test_another_output_language_replays_the_translation_alone(self):
        self._translated()
        Transcript.objects.filter(pk=self.item.pk).update(output_language='es')
        self.item.refresh_from_db()
        self.assertEqual({'translate'}, PIPELINE.refresh(self.item))
        item, asked = self._translated()
        self.assertEqual((1, 1), (self.asr.transcribe.call_count, asked.call_count))
        self.assertEqual('bonjour à tous', item.text)

    def test_a_text_already_in_that_language_is_not_translated_again(self):
        """`zh-cn` is what the select says, `zh` what the detection answers : one language."""
        Transcript.objects.filter(pk=self.item.pk).update(output_language='zh-cn')
        from wama.common.utils import spoken_language
        with mock.patch.object(spoken_language, 'language_shares', return_value={'zh': 10.0}):
            item, asked = self._translated(found='zh')
        asked.assert_not_called()
        self.assertEqual(item.text, item.translated_text)

    def test_a_text_that_mixes_two_languages_is_translated(self):
        """Read as a whole it is English, the output language ; a fifth of it was said in French."""
        from wama.common.utils import spoken_language
        with mock.patch.object(spoken_language, 'language_shares', return_value={'en': 80.0, 'fr': 20.0}):
            item, asked = self._translated(found='en')
        asked.assert_called_once()
        self.assertEqual(('auto', 'en'), asked.call_args.args[1:3])
        self.assertEqual('hello everyone', item.translated_text)
        Transcript.objects.filter(pk=self.item.pk).update(status='PENDING', translated_text='')
        with mock.patch.object(spoken_language, 'language_shares', return_value={'en': 99.0, 'fr': 1.0}):
            _item, asked = self._translated(found='en', process='translate')
        asked.assert_not_called()


class TheCardShowsItsFourProcessesTest(_Pipeline):

    def _card(self):
        from django.template.loader import render_to_string
        from wama.transcriber.views import _decorate_card
        return render_to_string('transcriber/_transcript_card.html',
                                {'elem': _decorate_card(self.item), 'in_batch': False})

    def test_the_strip_shows_the_four_processes_before_any_run_with_their_switches(self):
        Transcript.objects.filter(pk=self.item.pk).update(status='PENDING', verify_coherence=False)
        self.item.refresh_from_db()
        html = self._card()
        for key in ('transcribe', 'diarize', 'summarize', 'coherence'):
            self.assertIn(f'data-process="{key}"', html)
        self.assertRegex(html, r'wcv3-proc-toggle"[^>]*data-toggle-field="generate_summary"'
                               r'[^>]*data-settings-url="[^"]*/settings/\d+/"[^>]* checked')
        self.assertRegex(html, r'wcv3-proc--off"[^>]*data-process="coherence"')
        self.assertNotRegex(html, r'wcv3-proc-toggle"[^>]*data-toggle-field="transcribe"')
        self.assertIn('data-element-status="PENDING"', html)

    def test_a_card_to_be_completed_says_so_while_its_element_stays_successful(self):
        self.summary_error = RuntimeError('ollama is down')
        self._run()
        html = self._card()
        self.assertIn('data-status="PENDING"', html)
        self.assertIn('data-element-status="SUCCESS"', html,
                      'the page follows the ELEMENT: a finished card is not polled in a loop')
        self.assertRegex(html, r'data-process="summarize"[^>]*>\s*(<input[^>]*>\s*)?'
                               r'<span class="wama-status-dot" data-s="FAILURE"')

    def _client(self):
        """A client that goes THROUGH the app gate (the account carries a role)."""
        from wama.accounts.permissions import GROUP_PREFIX
        for role in ('communication', 'recherche'):     # les rôles du compte de test nocturne
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        client = Client(HTTP_HOST='localhost')
        client.force_login(self.user)
        return client

    def _press(self, process):
        from types import SimpleNamespace
        client = self._client()
        with mock.patch('wama.transcriber.workers.transcribe_without_preprocessing.apply_async',
                        return_value=SimpleNamespace(id='t-bounded')) as sent:
            r = client.post(reverse('transcriber:start_process', args=[self.item.pk, process]))
        self.item.refresh_from_db()
        return r, sent

    def test_the_button_of_a_process_sends_a_bounded_task_and_keeps_the_transcription(self):
        self._run()
        r, sent = self._press('summarize')
        self.assertEqual((200, 'summarize'), (r.status_code, r.json().get('process')))
        self.assertEqual({'process': 'summarize'}, sent.call_args.kwargs.get('kwargs'))
        self.assertEqual(('RUNNING', 'bonjour à tous'), (self.item.status, self.item.text))

    def test_an_unknown_or_switched_off_process_is_refused_and_nothing_is_sent(self):
        Transcript.objects.filter(pk=self.item.pk).update(status='PENDING', generate_summary=False)
        r, sent = self._press('mix')
        self.assertEqual(400, r.status_code)
        self.assertIn('inconnu', r.json()['error'])
        r, sent = self._press('summarize')
        self.assertEqual(400, r.status_code)
        self.assertIn("n'a pas lieu", r.json()['error'])
        sent.assert_not_called()
        self.assertEqual('PENDING', self.item.status)

    def test_the_progress_view_carries_the_processes_and_the_element_state(self):
        self._run()
        client = self._client()
        payload = client.get(reverse('transcriber:progress', args=[self.item.pk])).json()
        # Le débruitage (2026-10-21) se montre en CASE À COCHER, désactivé, comme tout optionnel
        # à interrupteur ; le nivellement aussi depuis le 2026-11-18 (son interrupteur déclaré,
        # `toggle`) — il était « sans objet » tant que son `applies` lisait la case. Depuis le
        # 2026-11-07 TOUTES les étapes sont portées (décision de Fabien).
        states = {p['key']: p['state'] for p in payload['processes']}
        self.assertEqual(['transcribe', 'diarize', 'summarize', 'coherence'],
                         [k for k, s in states.items() if s == 'active'])
        self.assertEqual('off', states['denoise'])
        self.assertEqual('off', states['level'])
        self.assertFalse(next(p for p in payload['processes'] if p['key'] == 'denoise')['enabled'])
        self.assertEqual(('SUCCESS', 'SUCCESS'), (payload['status'], payload['shown_state']))


SRT_DOCUMENT = ('1\n00:00:00,000 --> 00:00:01,000\nBonjour à tous.\n\n'
                '2\n00:00:01,000 --> 00:00:02,000\nMerci.\n')


class ExistingResultPlaysTheImportProcessTest(_Pipeline):
    """A card that carries a document (port `work_result`) plays the pipeline with « import » in
    place of « transcribe » : speakers, summary and coherence run on the imported text, and no
    transcription engine is ever loaded (2026-10-03)."""

    options = {'enable_diarization': False, 'generate_summary': True, 'verify_coherence': False}

    def _deposit(self, content=SRT_DOCUMENT, name='other_tool.srt'):
        self.item.work_result.save(name, ContentFile(content.encode()), save=True)
        self.addCleanup(lambda: self.item.work_result.delete(save=False))
        workers.import_existing_result(self.item)
        self.item.refresh_from_db()
        return self.item

    def _run(self, process=None):
        with mock.patch.object(workers, 'transcribe_without_preprocessing', workers.transcribe), \
                mock.patch.object(workers, '_align_document', side_effect=self._aligned) as self.align:
            return super()._run(process)

    align_error = None

    def _aligned(self, transcript, ctx=None):
        if self.align_error:
            raise self.align_error
        return {'aligned': 3, 'failed': 0, 'too_long': 0, 'model_key': 'transcriber:fake-aligner'}

    def test_the_deposit_writes_the_import_line_and_forgets_the_engine_line(self):
        super()._run()                               # the card was first transcribed by an engine
        self.assertIn('transcribe', self._states())
        item = self._deposit()
        self.assertEqual(('SUCCESS', 'external:' + item.work_result.name.rsplit('/', 1)[-1][:-4]),
                         (item.status, item.model_key))
        states = self._states()
        self.assertEqual(JOB_SUCCESS, states['import'])
        self.assertNotIn('transcribe', states)

    def test_a_refused_document_leaves_no_line(self):
        self.item.work_result.save('empty.srt', ContentFile(b'WEBVTT\n'), save=True)
        self.addCleanup(lambda: self.item.work_result.delete(save=False))
        with self.assertRaises(ValueError):
            workers.import_existing_result(self.item)
        self.assertEqual({}, self._states())

    def test_the_summary_runs_on_the_imported_text_without_any_transcription_engine(self):
        self._deposit()
        item = self._run()
        self.assertEqual('SUCCESS', item.status, item.error_message)
        self.assertEqual((0, 0, 1, 0), self._counts())
        self.asr.load.assert_not_called()
        self.assertEqual(['Bonjour à tous. Merci.'], self.summaries)
        self.assertEqual('ils se saluent', item.summary)
        self.assertEqual({'import': JOB_SUCCESS, 'summarize': JOB_SUCCESS}, self._states())
        self.assertTrue(item.model_key.startswith('external:'))
        self.align.assert_not_called()        # a timed document (SRT) has nothing to align

    def test_an_unchanged_document_is_not_imported_again_for_a_summary(self):
        self._deposit()
        with mock.patch.object(workers, '_import_document',
                               side_effect=workers._import_document) as imported:
            self._run()
            self.assertEqual(0, imported.call_count, 'the deposit already imported it')
            self._run()                              # everything up to date : the user asks again
            self.assertEqual(1, imported.call_count)

    def test_the_speakers_are_decided_by_the_switch_alone(self):
        Transcript.objects.filter(pk=self.item.pk).update(enable_diarization=True, backend='vibevoice')
        self.item.refresh_from_db()
        self._deposit()
        item = self._run()
        self.assertEqual((0, 1, 1, 0), self._counts())
        self.assertEqual(['SPEAKER_00', 'SPEAKER_01'], [s['speaker_id'] for s in item.segments_json])

    def test_an_untimed_document_has_no_speakers_to_tell_and_does_not_fail(self):
        Transcript.objects.filter(pk=self.item.pk).update(enable_diarization=True)
        self.item.refresh_from_db()
        self._deposit('Titre\nSpeaker 0:\nBonjour à tous.\n', 'tool.txt')
        item = self._run()
        self.assertEqual('SUCCESS', item.status, item.error_message)
        self.assertEqual(0, len(self.diarized))
        self.assertEqual(JOB_SUCCESS, self._states()['diarize'])

    UNTIMED = 'Titre\nSpeaker 0:\nBonjour à tous.\n'

    def test_the_deposit_of_an_untimed_document_never_starts_the_alignment(self):
        """A card that is never launched must not use the GPU (Fabien, 2026-10-03)."""
        with self.captureOnCommitCallbacks() as queued, \
                mock.patch.object(workers, '_align_document') as align:
            self._deposit(self.UNTIMED, 'tool.txt')
        self.assertEqual([], queued)
        align.assert_not_called()
        self.assertEqual({'import': JOB_SUCCESS}, self._states())

    def test_an_untimed_document_is_aligned_at_launch_before_the_speakers(self):
        Transcript.objects.filter(pk=self.item.pk).update(enable_diarization=True)
        self.item.refresh_from_db()
        self._deposit(self.UNTIMED, 'tool.txt')
        item = self._run()
        self.assertEqual('SUCCESS', item.status, item.error_message)
        self.assertEqual(1, self.align.call_count)
        states = self._states()
        self.assertEqual((JOB_SUCCESS, JOB_SUCCESS), (states['align'], states['diarize']))
        self.assertEqual('transcriber:fake-aligner', process_runs.line(item, 'align').model_key)
        played = [s.key for s in PIPELINE.ordered() if s.key in states]
        self.assertLess(played.index('align'), played.index('diarize'))
        self.assertLess(process_runs.line(item, 'align').finished_at,
                        process_runs.line(item, 'diarize').started_at)

    def test_an_alignment_that_fails_keeps_the_card_and_shows_on_its_line(self):
        self._deposit(self.UNTIMED, 'tool.txt')
        self.align_error = RuntimeError('aligner is down')
        item = self._run()
        self.assertEqual('SUCCESS', item.status, 'optional : the estimated times stay')
        states = self._states()
        self.assertEqual((JOB_FAILURE, JOB_SUCCESS), (states['align'], states['summarize']))
        self.assertIn('aligner is down', process_runs.line(item, 'align').error_message)

    def test_the_alignment_can_be_replayed_alone(self):
        self._deposit(self.UNTIMED, 'tool.txt')
        self._run()
        self._run('align')
        self.assertEqual(1, self.align.call_count, 'played again by the bounded launch')
        self.assertEqual(1, len(self.summaries), 'its downstream is not replayed by a bounded launch')

    def test_an_unreadable_document_fails_the_card_and_says_why(self):
        self._deposit()
        self.item.work_result.save('broken.srt', ContentFile(b'WEBVTT\n'), save=True)
        item = self._run()
        self.assertEqual('FAILURE', item.status)
        self.assertIn('Résultat existant illisible', item.error_message)
        self.assertEqual(JOB_FAILURE, self._states()['import'])

    def test_the_strip_shows_import_in_place_of_transcription(self):
        from django.template.loader import render_to_string
        from wama.transcriber.views import _decorate_card, _task_for
        self._deposit()
        html = render_to_string('transcriber/_transcript_card.html',
                                {'elem': _decorate_card(self.item), 'in_batch': False})
        self.assertIn('data-process="import" data-state="active"', html)
        # Shown « sans objet » since 2026-11-07 (every step stays on the card), without ▶ :
        self.assertIn('data-process="transcribe" data-state="na"', html)
        self.assertIn('data-process="align" data-state="na"', html)   # a timed document : nothing to align
        self.assertNotRegex(html, r'wcv3-proc-run"[^>]*data-process="transcribe"')
        self.assertIn('data-process="summarize"', html)
        self.assertIs(workers.transcribe, _task_for(self.item))
        self.assertFalse(Transcript.objects.get(pk=self.item.pk).preprocess_audio)


class TheLaunchKeepsItsModelTest(_Pipeline):
    """2026-10-21, card #2522 : a transcription by a REMOTE model (Albert) plays on the default
    queue, the speakers on the GPU queue — the skeleton re-delivers the task and the next process
    runs in ANOTHER worker, whose `_RUNS` is empty. The model the launch drew is kept by the
    skeleton (`tests_process_governance.TheLaunchRemembersAcrossDeliveriesTest`) ; the audio the
    processes listen to is a declared output since the same day (`ThePreparationIsDeclaredTest`)."""

    options = {'enable_diarization': True, 'generate_summary': False, 'verify_coherence': False}

    def test_the_transcription_uses_the_model_the_launch_kept(self):
        """Re-delivered BEFORE the transcription (#2522 : GPU queue → default queue), the glue
        must not draw « auto » again — the skeleton already chose for the launch."""
        from wama.common.utils.task_skeleton import TaskContext, _close_launch
        self.addCleanup(workers._RUNS.clear)
        ctx = TaskContext('transcriber', Transcript, self.item)
        ctx.launch = 'launch-A'
        self.addCleanup(_close_launch, 'transcriber', self.item.pk)
        ctx.model_key = 'transcriber:kept-by-the-launch'
        with mock.patch('wama.transcriber.backends.manager.resolve_auto_key') as draw, \
                mock.patch.object(workers, 'get_backend', return_value=self.asr) as backend, \
                mock.patch('wama.common.utils.waveform.schedule_dense_peaks'), \
                mock.patch.object(workers, '_save_output_files'), \
                mock.patch('wama.common.utils.spoken_language.probe_languages',
                           return_value=[('fr', 0.95)]):
            workers._transcribe_step(self.item, ctx)
        draw.assert_not_called()
        self.assertEqual('transcriber:kept-by-the-launch', backend.call_args.args[0])


class ThePreparationIsDeclaredTest(_Pipeline):
    """2026-10-21, decision of Fabien — « rendre le pré-traitement en tant que process déclaré » :
    the leveling and the denoising were done INSIDE `transcribe`, in a temporary file, once per
    delivery (#2522 : leveled twice). They are two declared optional processes (`level`, CPU ;
    `denoise`, GPU, switched by `preprocess_audio`), each KEEPS its audio on the card as any
    process output — the transcription and the speakers listen to it, the preview and the
    correction page make it heard. Held here:

      * the order of the preprocessing bench (level, then denoise ; never denoise unleveled audio) ;
      * the engine and pyannote hear the audio of the nearest upstream that rendered one ;
      * a denoising that fails says so on ITS line and the transcription hears the leveled audio ;
      * switching the leveling off makes the transcription stale ONCE, and the relaunch hears the
        original — the common engine used to keep it stale forever ;
      * a card transcribed BEFORE the split (no line of the new processes, the leveling in the
        photo of its transcription) stays valid : changing its kind of summary does not
        transcribe again (`ProcessSpec.split_from`) ;
      * the kept audio is a face of the preview, and a duplicate does not inherit it."""

    options = {'enable_diarization': True, 'generate_summary': True, 'verify_coherence': False}
    _client = TheCardShowsItsFourProcessesTest._client

    def setUp(self):
        import shutil
        import tempfile
        from django.test import override_settings
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        super().setUp()
        self.leveled, self.denoised, self.denoise_error = [], [], None
        self.denoisers = []

    def _level(self, src, dst):
        self.leveled.append(src)
        with open(dst, 'wb') as handle:
            handle.write(b'RIFF leveled')
        return dst

    def _denoise(self, preprocessor, src, dst, model_key=None):
        if self.denoise_error:
            raise self.denoise_error
        self.denoised.append(src)
        self.denoisers.append(model_key)
        with open(dst, 'wb') as handle:
            handle.write(b'RIFF denoised')
        return dst

    def _set(self, **fields):
        Transcript.objects.filter(pk=self.item.pk).update(**fields)
        self.item.refresh_from_db()

    def _run(self, process=None, task=None):
        from wama.transcriber.utils.audio_preprocessor import AudioPreprocessor
        heard = []
        diarize = self._diarize

        def listening(audio_path, segments, **kwargs):
            heard.append(('diarize', audio_path))
            return diarize(audio_path, segments, **kwargs)
        self._diarize = listening
        self.asr.transcribe.reset_mock()          # what THIS launch made the engine hear
        with mock.patch('wama.common.utils.speech_leveling.level_file', side_effect=self._level), \
                mock.patch.object(AudioPreprocessor, 'preprocess', autospec=True,
                                  side_effect=self._denoise), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'), \
                mock.patch.object(workers, 'transcribe_without_preprocessing',
                                  getattr(workers, task or 'transcribe')):
            item = super()._run(process)
        self._diarize = diarize
        self.heard = [('transcribe', call.kwargs['audio_path'])
                      for call in self.asr.transcribe.call_args_list] + heard
        return item

    def _abs(self, field):
        return os.path.join(self.tmp, getattr(self.item, field).name)

    def test_the_leveled_audio_is_kept_and_is_what_the_engine_and_pyannote_hear(self):
        self._set(level_speech=True)
        item = self._run()
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual(JOB_SUCCESS, self._states()['level'])
        self.assertNotIn('denoise', self._states(), 'the denoising was not asked for')
        self.assertTrue(os.path.isfile(self._abs('leveled_audio')), 'the leveled audio is kept')
        self.assertEqual([item.audio.path], self.leveled, 'leveled once, from the original')
        self.assertEqual([('transcribe', self._abs('leveled_audio')),
                          ('diarize', self._abs('leveled_audio'))], self.heard)
        self.assertEqual(f'users/{self.user.pk}/transcriber/output',
                         os.path.dirname(item.leveled_audio.name), 'an output of the card')

    def test_denoising_comes_after_leveling_and_is_what_the_engine_hears(self):
        """Order fixed by the preprocessing bench (2026-10-01): DeepFilterNet erases speech
        recorded low, so asking for it levels first — even without the leveling option. Since
        2026-11-18 the denoising IMPOSES the leveling (`required_by_steps`) : its switch, checked
        and locked, says so on the strip."""
        self._set(preprocess_audio=True, level_speech=False)
        level = {r['key']: r for r in PIPELINE.card_rows(self.item, 'auto')}['level']
        self.assertEqual(('level_speech', True, "Imposée par l'étape « Débruitage »"),
                         (level['toggle'], level['enabled'], level['imposed_by']))
        item = self._run()
        self.assertEqual(['level', 'denoise', 'transcribe'],
                         [k for k in ('level', 'denoise', 'transcribe') if k in self._states()])
        self.assertEqual([self._abs('leveled_audio')], self.denoised,
                         'the denoiser gets the LEVELED audio')
        self.assertEqual(('transcribe', self._abs('denoised_audio')), self.heard[0])
        self.assertEqual(['enhancer:deepfilternet'],
                         process_runs.line(item, 'denoise').output_summary.get('models')
                         or [process_runs.line(item, 'denoise').model_key])

    def test_the_denoiser_is_the_model_the_card_designates(self):
        """The denoising draws its model by its TASK (2026-12-14, `ROUTE §10.6` 5.5 — it named
        DeepFilterNet in its glue) : a key set on the card is the one played and said on its line ;
        "auto" with no model of the task installed falls back to DeepFilterNet, which the route
        installs."""
        self._set(preprocess_audio=True, denoise_model='enhancer:resemble')
        item = self._run()
        self.assertEqual(['enhancer:resemble'], self.denoisers)
        line = process_runs.line(item, 'denoise')
        self.assertEqual(['enhancer:resemble'],
                         line.output_summary.get('models') or [line.model_key])
        self._set(denoise_model='auto')
        self.denoisers = []
        with mock.patch('wama.common.utils.auto_model.model_for_task', return_value='') as drawn:
            self._run(process='denoise')
        self.assertEqual(['enhancer:deepfilternet'], self.denoisers)
        self.assertEqual(('audio-enhance', 'auto', 'denoise_model'),
                         (drawn.call_args.args[0], drawn.call_args.args[1],
                          drawn.call_args.kwargs['field']))

    def test_a_failed_denoising_says_so_and_the_engine_hears_the_leveled_audio(self):
        self._set(preprocess_audio=True)
        self.denoise_error = RuntimeError("DeepFilterNet indisponible : l'audio n'est pas débruité")
        item = self._run()
        self.assertEqual('SUCCESS', item.status, 'an optional process does not fail the card')
        self.assertEqual(JOB_FAILURE, process_runs.line(item, 'denoise').status)
        self.assertIn('DeepFilterNet', process_runs.line(item, 'denoise').error_message)
        self.assertEqual(('transcribe', self._abs('leveled_audio')), self.heard[0])
        self.assertIn('transcribe', PIPELINE.refresh(item),
                      'the transcription does not reflect what the card asks : stale')

    def test_without_the_options_nothing_is_prepared(self):
        item = self._run()
        self.assertEqual([], self.leveled)
        self.assertNotIn('level', self._states())
        self.assertEqual(('transcribe', item.audio.path), self.heard[0])

    def test_leveling_added_later_and_run_alone_then_feeds_the_next_steps(self):
        """Fabien's case (2026-10-22) : the full task ran WITHOUT preparation ; the leveling is
        switched on and ONLY it is run (its ▶) — the leveled audio is produced, kept, readable ;
        the transcription, rendered from the original, is then stale, and its ▶ (or the card's)
        transcribes the leveled audio without leveling again."""
        self._run()
        self.assertNotIn('level', self._states())
        self._set(level_speech=True)
        self.assertIn('level', [row['key'] for row in PIPELINE.card_rows(self.item, 'auto')],
                      'the strip offers the new step, with its ▶')
        self.assertEqual(['level'], [s.key for s in PIPELINE.steps_to_run(self.item, 'auto',
                                                                         only='level')])
        item = self._run(process='level')
        self.assertTrue(os.path.isfile(self._abs('leveled_audio')), 'produced and kept')
        self.assertEqual([], self.heard, 'run alone : nothing downstream was replayed')
        self.assertIn('transcribe', PIPELINE.refresh(item),
                      'the transcription was rendered from the original : stale')
        item = self._run(process='transcribe')
        self.assertEqual(('transcribe', self._abs('leveled_audio')), self.heard[0])
        self.assertEqual(1, len(self.leveled), 'the leveling is resumed, not redone')

    def test_the_prepared_audio_can_be_heard_without_being_transcribed(self):
        """Fabien (2026-10-22) : the preparation also serves the human ear. « Transcrire l'audio
        préparé » unticked : the leveled audio is produced, kept and offered to listen to, while
        the engine and pyannote hear the original ; ticking it back stales the transcription
        ONCE, and the relaunch hears the leveled audio (`ProcessSpec.upstream_switch`)."""
        from wama.common.surfaces import surface
        self._set(level_speech=True, use_prepared_audio=False)
        item = self._run()
        self.assertTrue(os.path.isfile(self._abs('leveled_audio')), 'produced and kept')
        self.assertEqual([('transcribe', item.audio.path), ('diarize', item.audio.path)], self.heard)
        self.assertEqual(['', 'level'],
                         [v['key'] for v in surface('transcriber', 'correct').sources_of(item, 'audio')],
                         'offered to the ear all the same')
        self.assertEqual(set(), PIPELINE.refresh(item), 'nothing it reads changed')
        self._set(use_prepared_audio=True)
        self.assertIn('transcribe', PIPELINE.refresh(self.item), 'now it should hear the leveled audio')
        item = self._run()
        self.assertEqual(('transcribe', self._abs('leveled_audio')), self.heard[0])
        self.assertEqual(1, len(self.leveled), 'the leveling is resumed, not redone')
        self.assertEqual(set(), PIPELINE.refresh(item))

    def test_a_full_relaunch_releases_the_audio_of_a_preparation_switched_off(self):
        """Fabien (2026-10-22) : leveling switched off, FULL relaunch → the leveled audio leaves
        the card — RELEASED (still on disk, the user is told), never erased ; its line goes. A
        bounded run (one process's ▶) keeps it."""
        from wama.common.models import ReleasedFile
        self._set(level_speech=True)
        self._run()
        leveled = self._abs('leveled_audio')
        rel = self.item.leveled_audio.name
        self._set(level_speech=False)
        self._run(process='transcribe')
        self.assertEqual(rel, self.item.leveled_audio.name, 'a bounded run keeps it')
        self.assertIn('level', self._states())
        item = self._run()
        self.assertFalse(item.leveled_audio, 'the full relaunch takes it off the card')
        self.assertNotIn('level', self._states(), 'its line goes with it')
        self.assertTrue(os.path.isfile(leveled), 'released, not erased')
        self.assertTrue(ReleasedFile.objects.filter(path=rel).exists(), 'the user is told')

    def test_switching_the_leveling_off_stales_the_transcription_once(self):
        self._set(level_speech=True)
        self._run()
        self._set(level_speech=False)
        self.assertIn('transcribe', PIPELINE.refresh(self.item),
                      'the transcription heard a leveling the card no longer asks for')
        item = self._run()
        self.assertEqual(('transcribe', item.audio.path), self.heard[0], 'the original, now')
        self.assertEqual(1, len(self.leveled), 'nothing was leveled again')
        self.assertEqual(set(), PIPELINE.refresh(item), 'replayed without it: valid again')
        self.assertEqual(JOB_SUCCESS, PIPELINE.card_state(item))
        rows = {row['key']: row['state'] for row in PIPELINE.card_rows(item, 'auto')}
        # « off » since 2026-11-18 : the leveling has its own switch (`toggle`), unchecked — it was
        # « sans objet » while the switch was read in its `applies`, and folded with the useless steps.
        self.assertEqual('off', rows['level'], 'its switch is unchecked : the user can check it back')

    def test_a_card_transcribed_before_the_split_stays_valid(self):
        """Its transcription leveled the audio itself : its photo holds the leveling settings,
        it has no line of `level`. Changing the kind of summary replays the summary alone."""
        self._set(level_speech=True)
        self._run()
        process_runs.lines(self.item).filter(node_id='level').delete()
        row = process_runs.line(self.item, 'transcribe')
        photo = {k: v for k, v in row.settings_snapshot.items() if not k.startswith('@')}
        photo.update(level_speech=True, preprocess_audio=False)
        row.settings_snapshot = photo
        row.save(update_fields=['settings_snapshot'])
        for later in ('diarize', 'summarize'):          # rendered then, without `level` either
            line = process_runs.line(self.item, later)
            photo = dict(line.settings_snapshot)
            photo['@upstream'] = {k: v for k, v in photo.get('@upstream', {}).items()
                                  if k != 'level'}
            line.settings_snapshot = photo
            line.save(update_fields=['settings_snapshot'])
        self._set(leveled_audio=None)
        self.assertEqual(set(), PIPELINE.refresh(self.item), 'nothing changed: valid')
        self._set(summary_type='meeting')
        self.assertEqual(['summarize'],
                         [s.key for s in PIPELINE.steps_to_run(self.item, 'auto')])
        strip = {row['key']: row for row in PIPELINE.card_rows(self.item, 'auto')}
        self.assertEqual(JOB_SUCCESS, strip['level']['status'], 'done within the transcription')
        self._set(summary_type='structured', level_speech=False)
        self.assertIn('transcribe', PIPELINE.refresh(self.item),
                      'its leveling is no longer asked for: its transcription is stale')

    def test_the_prepared_audio_switch_is_a_setting_the_card_shows_and_writes(self):
        """« Transcrire l'audio préparé » had its process switch (`upstream_switch`) and an
        override, but no place in the schema (`include`) : neither the ⚙ modal nor the route knew
        it (found on 2026-10-22). `derive_from_model` now refuses such an override."""
        from wama.common.utils.param_schema import schema_for_app
        param = next((p for p in schema_for_app('transcriber')
                      if p['name'] == 'use_prepared_audio'), None)
        self.assertIsNotNone(param, 'the switch is not in the schema')
        self.assertIn('item', param['contexts'], 'the ⚙ modal shows it')
        response = self._client().post(reverse('transcriber:update_settings', args=[self.item.pk]),
                                       {'use_prepared_audio': 'false'})
        self.assertEqual(200, response.status_code, response.content[:200])
        self.item.refresh_from_db()
        self.assertFalse(self.item.use_prepared_audio, 'the route does not write it')

    def test_a_preparation_tried_with_and_without_is_held_by_the_card_and_makes_its_variations(self):
        """2026-12-26, « la voie 1 » (Fabien: several values live IN the setting's own column, on the
        card's row): the ⚙ route writes the list the switch posts, the card reads it back as written,
        each combination of what it holds in several values is ONE variation that holds single
        values of the same types — filtered by the ORM as before —, and a single value posted again
        takes the place of the list."""
        from wama.common.utils.derived_cards import derive_variations, several_settings, varied_settings
        url = reverse('transcriber:update_settings', args=[self.item.pk])
        response = self._client().post(url, {'preprocess_audio': '[true,false]',
                                             'vad_mode': '["auto","off"]'})
        self.assertEqual(200, response.status_code, response.content[:200])
        self.item.refresh_from_db()
        self.assertEqual({'preprocess_audio': [True, False], 'vad_mode': ['auto', 'off']},
                         several_settings(self.item))
        self.assertEqual((False, 'auto'), (self.item.level_speech, self.item.language_mode),
                         'a setting left alone keeps its single value')
        cards = derive_variations(self.item)
        self.assertEqual({(True, 'auto'), (True, 'off'), (False, 'auto'), (False, 'off')},
                         {(card.preprocess_audio, card.vad_mode) for card in cards})
        self.assertEqual(4, len({card.derived_role for card in cards}))
        self.assertEqual({'preprocess_audio', 'vad_mode'},
                         set(varied_settings(Transcript.objects.get(pk=cards[0].pk))))
        mine = Transcript.objects.filter(derived_from=self.item)
        self.assertEqual((2, 2), (mine.filter(preprocess_audio=True).count(),
                                  mine.filter(vad_mode='off').count()))
        self._client().post(url, {'preprocess_audio': 'false', 'vad_mode': 'auto'})
        self.item.refresh_from_db()
        self.assertEqual((False, 'auto', {}), (self.item.preprocess_audio, self.item.vad_mode,
                                               several_settings(self.item)))

    def _same_file_lot(self, *settings):
        """An old « same file » lot: the piece and its duplicates, each with its own settings, all done."""
        from wama.common.utils.batch_common import attach_to_batch, batch_of, open_lot
        from wama.common.utils.batch_views import element_declaration
        from wama.common.utils.queue_duplication import duplicate_instance
        declared = element_declaration(Transcript)
        lot = open_lot(declared['batch_model'], self.item.user, total=len(settings))
        cards = []
        for row, values in enumerate(settings):
            card = duplicate_instance(self.item, reset_fields={**values, 'status': 'SUCCESS', 'text': f'text {row}'})
            attach_to_batch(card, lot, row, **declared['link'])
            cards.append(card)
        self.assertEqual({lot.pk}, {batch_of(Transcript.objects.get(pk=c.pk)).pk for c in cards})
        return lot, cards

    def test_an_old_same_file_lot_becomes_a_source_and_its_variations_and_back(self):
        """2026-12-31 (decision (3) of 2026-12-08, Fabien on the 29th: « chacun après son accord »): the lot keeps its
        number, its cards and their results; ONE card is born above, which holds the values tried and would derive
        exactly these cards; undone, everything is as before."""
        from wama.common.services import lot_alignment
        from wama.common.utils.batch_common import batch_of
        from wama.common.utils.derived_cards import derive_variations, several_settings
        lot, cards = self._same_file_lot({'level_speech': False}, {'level_speech': True})
        type(lot).objects.filter(pk=lot.pk).update(queue_index=7)
        before = list(Transcript.objects.filter(pk__in=[c.pk for c in cards]).order_by('pk').values())
        done = lot_alignment.align(lot, Transcript)
        source = Transcript.objects.get(pk=done['source'])
        self.assertEqual(('PENDING', '', cards[0].audio.name), (source.status, source.text, source.audio.name))
        self.assertEqual({'level_speech': [False, True]}, several_settings(source))
        self.assertEqual((7, 1), (batch_of(source).queue_index, batch_of(source).items.count()), 'in the place of the lot')
        self.assertEqual([c.pk for c in cards], [c.pk for c in derive_variations(source)],
                         'a ▶ on the source gives birth to nothing')
        after = list(Transcript.objects.filter(pk__in=[c.pk for c in cards]).order_by('pk').values())
        said = ('derived_from_id', 'derived_role')
        self.assertEqual([{k: v for k, v in row.items() if k not in said} for row in before],
                         [{k: v for k, v in row.items() if k not in said} for row in after], 'nothing else is written')
        self.assertEqual({lot.pk}, {batch_of(Transcript.objects.get(pk=c.pk)).pk for c in cards})
        self.assertIsNone(lot_alignment.judge(lot, Transcript), 'it is no longer an old lot')
        self.assertEqual({'cards': 2, 'source_removed': True}, lot_alignment.undo(done))
        self.assertEqual(before, list(Transcript.objects.filter(pk__in=[c.pk for c in cards]).order_by('pk').values()))
        self.assertFalse(Transcript.objects.filter(pk=source.pk).exists())
        self.assertTrue(cards[0].audio.storage.exists(cards[0].audio.name), 'the shared file stays')

    def test_a_source_that_has_served_stays_when_its_lot_is_given_back(self):
        from wama.common.services import lot_alignment
        lot, _cards = self._same_file_lot({'level_speech': False}, {'level_speech': True})
        done = lot_alignment.align(lot, Transcript)
        Transcript.objects.filter(pk=done['source']).update(status='SUCCESS')
        self.assertEqual({'cards': 2, 'source_removed': False}, lot_alignment.undo(done))
        self.assertTrue(Transcript.objects.filter(pk=done['source']).exists())

    def test_a_lot_that_is_not_a_plan_is_listed_with_its_reason_and_left_alone(self):
        """A ▶ on its source would launch combinations nobody asked for, or rewrite a card already processed."""
        from io import StringIO

        from django.core.management import CommandError, call_command
        from wama.common.services import lot_alignment
        apart = {'copies': ({}, {}),
                 'jamais été': ({'level_speech': False, 'vad_mode': 'auto'}, {'level_speech': True, 'vad_mode': 'off'}),
                 'les mêmes réglages': ({'level_speech': False}, {'level_speech': True}, {'level_speech': True}),
                 'plusieurs valeurs': ({'verify_coherence': False}, {'verify_coherence': True}),
                 'Auto': ({'backend': 'auto'}, {'backend': 'transcriber:whisper'})}
        for reason, settings in apart.items():
            with self.subTest(reason):
                lot, cards = self._same_file_lot(*settings)
                self.assertIn(reason, lot_alignment.judge(lot, Transcript)['why'])
                count = Transcript.objects.count()
                with self.assertRaises(CommandError):
                    call_command('align_variation_lots', apply=f'transcriber:{lot.pk}', stdout=StringIO())
                self.assertEqual(count, Transcript.objects.count())
                self.assertFalse(Transcript.objects.filter(pk__in=[c.pk for c in cards]).exclude(derived_from=None))
        lot, cards = self._same_file_lot({'level_speech': False}, {'level_speech': True})
        Transcript.objects.filter(pk=cards[1].pk).update(status='RUNNING')
        self.assertIn('en cours', lot_alignment.judge(lot, Transcript)['why'])
        Transcript.objects.filter(pk=cards[1].pk).update(status='SUCCESS', visibility='public')
        self.assertIn('partagé', lot_alignment.judge(lot, Transcript)['why'])
        out = StringIO()
        count = Transcript.objects.count()
        call_command('align_variation_lots', user=self.item.user.username, stdout=out)
        self.assertIn('restent tels quels', out.getvalue())
        self.assertEqual(count, Transcript.objects.count(), 'the list changes nothing')

    def test_the_skeleton_measures_how_much_speech_the_transcription_covers(self):
        """The declared measure (`ProcessSpec.checks`) is played by the skeleton at the end of the
        launch, on the audio the transcription HEARD — here the leveled one —, and kept on its
        line (2026-10-22, the (b) guard)."""
        self._set(level_speech=True)
        measured = {'ratio': 0.5, 'active_s': 10.0, 'covered_s': 5.0, 'windows': 3, 'short': True}
        with mock.patch('wama.common.utils.speech_activity.speech_coverage',
                        return_value=measured) as probe:
            item = self._run()
        self.assertTrue(probe.called, 'the skeleton did not play the declared measure')
        self.assertEqual(os.path.basename(item.leveled_audio.name),
                         os.path.basename(probe.call_args.args[0]), 'it judges what was heard')
        (kept,) = process_runs.line(item, 'transcribe').output_summary['checks']
        self.assertEqual(('speech_coverage', True), (kept['key'], kept['short']))

    def test_the_version_listened_to_is_kept_on_the_card(self):
        """« Persister le choix de version de l'audio dans la card » (Fabien, 2026-10-22) : the
        page writes it through the common settings route (`Surface.sources_setting`), and reads it
        back at the next opening ; « Original » again notes nothing."""
        import json
        from wama.common.surfaces import surface
        self._set(preprocess_audio=True)
        item = self._run()
        found = surface('transcriber', 'correct')
        self.assertEqual('listened_sources', found.sources_setting)
        self.assertEqual('listened_sources', found.to_dict()['sources_setting'],
                         'the page knows where to keep it')
        client = self._client()
        url = reverse('transcriber:update_settings', args=[item.pk])
        response = client.post(url, json.dumps({'listened_sources': {'audio': 'level'}}),
                               content_type='application/json')
        self.assertEqual(200, response.status_code, response.content[:200])
        item.refresh_from_db()
        self.assertEqual({'audio': 'level'}, item.listened_sources)
        with mock.patch('wama.common.surface_views._server_peaks', return_value=None):
            data = client.get(f'/common/surface/transcriber/correct/{item.pk}/data/').json()
        self.assertEqual({'audio': 'level'}, data['settings']['values']['listened_sources'],
                         'the next opening reads it back')
        page = client.get(f'/common/surface/transcriber/correct/{item.pk}/')
        self.assertContains(page, '"sources_setting": "listened_sources"',
                            msg_prefix='the SERVED page tells the core where to keep it')
        client.post(url, json.dumps({'listened_sources': {}}), content_type='application/json')
        item.refresh_from_db()
        self.assertFalse(item.listened_sources, '« Original » again: nothing kept')

    def test_the_kept_audio_is_a_face_of_the_preview_and_a_duplicate_starts_without_it(self):
        """⧉ « Dupliquer » : la copie repart sans résultat, audio préparé compris — ce que ses
        process ont écrit (`AppPipeline.produced_fields`) et la correction de ce résultat ; son
        entrée, elle, est partagée, et les noms des locuteurs suivent."""
        from django.test import RequestFactory
        from wama.common.utils.preview_utils import _process_faces
        self._set(level_speech=True, preprocess_audio=True)
        item = self._run()
        faces = _process_faces('transcriber', item, RequestFactory().get('/'), None, None)
        meta, data = faces['level']
        self.assertEqual(('Nivellement', 'fa-volume-high'), (meta['label'], meta['icon']))
        self.assertIn(os.path.basename(item.leveled_audio.name), data['url'])
        self.assertIn('denoise', faces)
        # Une correction COMPACTÉE (lot #358, 2026-12-10) : celle du résultat de la source.
        item.corrected_segments_json = [{'start_time': 0, 'end_time': 9, 'text': 'tout', 'speaker_id': 'A'}]
        item.correction_status = 'draft'
        item.speaker_map = {'A': 'Alice'}
        item.save(update_fields=['corrected_segments_json', 'correction_status', 'speaker_map'])
        response = self._client().post(reverse('transcriber:duplicate', args=[item.pk]))
        self.assertEqual(200, response.status_code, response.content[:200])
        copy = Transcript.objects.exclude(pk=item.pk).get(user=self.user)
        self.assertEqual((False, False), (bool(copy.leveled_audio), bool(copy.denoised_audio)),
                         'the copy has no line: it keeps no prepared audio')
        self.assertEqual(item.audio.name, copy.audio.name, 'its input is shared, as before')
        self.assertEqual((None, 'none'), (copy.corrected_segments_json, copy.correction_status),
                         'the correction of a result the copy does not have would hide its own')
        self.assertEqual({'A': 'Alice'}, copy.speaker_map, 'the names of the speakers follow')

    def test_the_correction_page_lets_one_listen_to_each_version(self):
        """« Se rendre compte à l'oreille » (Fabien, 2026-10-21) : the surface offers the
        original and the prepared audio — DERIVED from the pipeline (`Surface.sources_of`), the
        transcriber names nothing — and serves the peaks of the chosen one only."""
        from django.test import Client
        from wama.common.surfaces import surface
        self._set(preprocess_audio=True)
        item = self._run()
        found = surface('transcriber', 'correct')
        self.assertEqual([('', 'Original'), ('level', 'Nivellement'), ('denoise', 'Débruitage')],
                         [(v['key'], v['label']) for v in found.sources_of(item, 'audio')])
        self.assertEqual([], found.sources_of(item, 'latest'), 'a document has no versions')
        client = Client(HTTP_HOST='localhost')
        client.force_login(self.user)
        base = f'/common/surface/transcriber/correct/{item.pk}/data/'
        with mock.patch('wama.common.surface_views._server_peaks', return_value=None):
            data = client.get(base).json()
        self.assertEqual(['', 'level', 'denoise'], [v['key'] for v in data['sources']['audio']])
        self.assertTrue(data['sources']['audio'][1]['url'].endswith(
            os.path.basename(item.leveled_audio.name)))
        with mock.patch('wama.common.utils.waveform.dense_peaks',
                        return_value={'status': 'pending'}) as peaks:
            client.get(base + '?only=peaks&role=audio&source=level')
            client.get(base + '?only=peaks&role=audio&source=leveled_audio')
        self.assertEqual([item.leveled_audio.name, ''], [c.args[0] for c in peaks.call_args_list],
                         'only a version the surface offers — never a field the page names')
        self._set(preprocess_audio=False, level_speech=False)
        self.assertEqual([], found.sources_of(self.item, 'audio'),
                         'a preparation the card no longer asks for is not offered')


class TheEstimateLineIsBootstrappedFromTheRunsTest(_Pipeline):
    """`eta_estimator.relearn_lines_from_runs` (2026-10-21) : the one-shot that seeded the « fixed +
    per unit » line of the process keys from the kept process rows — played once on the live base.
    Held here on REAL transcriber rows : only real accounts are replayed (the rule of
    `record_run`), and a key that already has its line is never replayed (no run counted twice)."""

    options = {'enable_diarization': True, 'generate_summary': False, 'verify_coherence': False}

    def _card(self, user, seconds):
        from wama.common.services.ui_smoke import _wav_silence
        item = Transcript(user=user, status='RUNNING', backend='auto', duration_seconds=seconds,
                          **self.options)
        item.audio.save('bootstrap.wav', ContentFile(_wav_silence(1.0, 8000)), save=False)
        item.save()
        self.addCleanup(lambda: item.audio.delete(save=False))
        return item

    def test_real_runs_are_replayed_once_and_test_accounts_never(self):
        from wama.common.services.nightly_tests import TEST_USERNAME
        from wama.model_manager.models import ModelRuntimeStat
        from wama.model_manager.services.eta_estimator import relearn_lines_from_runs
        robot = User.objects.create_user(TEST_USERNAME, password='x')
        self.asr.max_audio_seconds = None           # a stand-in engine without a length limit
        for user, seconds in ((self.user, 20.0), (self.user, 8000.0), (robot, 5.0)):
            self.item = self._card(user, seconds)
            self._run()
        key = workers.step_eta_key_size(self.item, 'diarize', self.item.diarization_model)[0]
        ModelRuntimeStat.objects.filter(model_key=key).update(
            size_ema=None, seconds_ema=None, size_sq_ema=None, size_seconds_ema=None)
        self.assertEqual(2, relearn_lines_from_runs(apply=False).get(key),
                         'the test account run must not be replayed')
        relearn_lines_from_runs(apply=True)
        stat = ModelRuntimeStat.objects.get(model_key=key)
        self.assertIsNotNone(stat.size_seconds_ema)
        self.assertNotIn(key, relearn_lines_from_runs(apply=False), 'a run counted twice')


class TheBestVersionFusesTheVariationsTest(_Pipeline):
    """Marche 7, palier 4 (2026-12-21, `WAMA_QUALITE §10.12.1` points 6-7) : the card that holds its
    model in several values carries the BEST VERSION of what its variations transcribed — voted
    passage by passage, the least isolated giving the cut ; what the others heard where it keeps
    something else becomes a proposal (source `variation`) ; the analysis is the file of its line. The
    process takes place on that card only, never on a variation, and summary and coherence follow it."""

    VERSIONS = (('whisper:a', ['bonjour à tous', 'il est sorti hier']),
                ('whisper:b', ['bonjour à tous', 'il est sorti hier']),
                ('whisper:c', ['bonjour à tous', 'il est parti']))

    def test_every_step_that_reads_a_setting_held_in_several_values_is_left_to_the_variations(self):
        """2026-12-26 (several values of a pre- or post-processing, « la voie 1 »): the glue of a
        step reads ONE value (`_vad_filter_for`, `denoiser`, `_level_step`…). Measured on the declared
        pipeline: whichever of these settings the source holds as a list, every step that reads it —
        its switch, its watched settings, what it imposes — is played by the variations, which hold
        one value each; the source never plays it. Since the columns hold several values (JSON,
        migration 0043), the schema itself says which settings can: nothing is simulated."""
        from wama.common.services.batch_plan import variation_steps
        lists = {'preprocess_audio': [True, False], 'level_speech': [True, False],
                 'vad_mode': ['auto', 'off'], 'language_mode': ['auto', 'multi'],
                 'denoise_model': ['auto', 'transcriber:other'], 'backend': ['auto', 'transcriber:other']}
        for name, values in lists.items():
            with self.subTest(setting=name):
                source = Transcript(preprocess_audio=False, level_speech=False)
                setattr(source, name, values)
                readers = {spec.key for spec in PIPELINE.ordered()
                           if spec.toggle == name or name in PIPELINE.watched_of(spec)}
                self.assertTrue(readers, 'a setting no step reads would vary nothing')
                aside = variation_steps(PIPELINE, source)
                self.assertLessEqual(readers, aside)
                self.assertNotIn('best_version', aside)
        # « With AND without » the denoising: the leveling it imposes follows the variations, unless
        # the card levels anyway.
        source = Transcript(preprocess_audio=[True, False], level_speech=False)
        self.assertIn('level', variation_steps(PIPELINE, source))
        source.level_speech = True
        self.assertNotIn('level', variation_steps(PIPELINE, source))

    def _variations(self):
        from wama.common.utils.derived_cards import variation_role
        Transcript.objects.filter(pk=self.item.pk).update(backend=[k for k, _ in self.VERSIONS])
        self.item.refresh_from_db()
        cards = []
        for key, texts in self.VERSIONS:
            card = Transcript(user=self.user, status='SUCCESS', backend=key, text=' '.join(texts),
                              language='fr', derived_from=self.item,
                              derived_role=variation_role(key, []),
                              segments_json=[{'start_time': float(i), 'end_time': i + 1.0, 'text': text,
                                              'speaker_id': f'SPEAKER_0{i}',
                                              'words': [{'word': word, 'start': i + k / 5,
                                                         'end': i + (k + 1) / 5}
                                                        for k, word in enumerate(text.split())]}
                                             for i, text in enumerate(texts)])
            card.audio.name = self.item.audio.name           # a variation shares the source's input
            card.save()
            cards.append(card)
        return cards

    def test_the_source_carries_the_voted_version_its_proposals_and_its_analysis(self):
        import json
        from types import SimpleNamespace
        from django.conf import settings
        from wama.common.services import text_proposals
        cards = self._variations()
        folder = os.path.join(settings.MEDIA_ROOT, 'best_version_test')
        os.makedirs(folder, exist_ok=True)
        place = os.path.join(folder, 'analysis.json')
        ctx = SimpleNamespace(output_place=lambda *a, **k: ('best_version_test/analysis.json', place),
                              progress=lambda *a, **k: None, console=lambda *a, **k: None,
                              app_id='transcriber')
        # The glue of the pipeline IS the common fusion step (`fusion_process.fusion_step`), declined
        # by what the Transcriber keeps on its card (2026-12-21, one step, no per-app fusion).
        with mock.patch.object(workers, '_save_output_files'):
            out = workers.PROCESSES['best_version'](self.item, ctx)
        item = Transcript.objects.get(pk=self.item.pk)
        self.assertEqual('bonjour à tous il est sorti hier', item.text)
        self.assertEqual([('SPEAKER_00', 'bonjour à tous'), ('SPEAKER_01', 'il est sorti hier')],
                         [(s['speaker_id'], s['text']) for s in item.segments_json])
        self.assertEqual(('', ''), (item.model_key, item.used_backend), 'the version of no model')
        rows = text_proposals.rows(item)
        # The proposal bears on the words that differ, not on the whole passage (2026-12-28).
        self.assertEqual([('variation', 'sorti hier', 'parti')],
                         [(r['source'], r['passage'], r['replacement']) for r in rows])
        with open(place, encoding='utf-8') as handle:
            analysis = json.load(handle)
        self.assertEqual({'agree': 1, 'resolved': 1, 'conflict': 0, 'untranscribed': 0},
                         analysis['counts'])
        self.assertEqual(sorted(str(c.pk) for c in cards), sorted(analysis['members']))
        # The agreement, word by word: the second passage is « to check », its odd word too.
        self.assertEqual({'accord': 1, 'attention': 1, 'divergence': 0}, analysis['levels'])
        second = analysis['passages'][1]
        self.assertEqual(['accord', 'accord', 'attention', 'attention'],
                         [w['level'] for w in second['words']])
        self.assertEqual((True, False), (analysis['passages'][0]['exact'], second['exact']))
        self.assertEqual(('segments', 'vote'), (analysis['kind'], analysis['method']))
        self.assertEqual('best_version_test/analysis.json', out['output_ref'])
        self.assertIn('1 à vérifier', out['label'])
        self.assertEqual(workers._transcript_fingerprint(item), out['output_fingerprint'])
        # The DEDICATED « Accord des versions » tracks read that analysis once its line is kept: the
        # passages and their words, coloured by their agreement on the severity scale.
        from wama.common.catalog.marks import read_track
        from wama.common.models import JOB_SUCCESS, ProcessRun
        from wama.common.services.process_runs import address
        self.assertEqual([], read_track(item, 'agreement'), 'no fusion line, no mark')
        from datetime import timedelta
        from django.utils import timezone
        ended = timezone.now()
        ProcessRun.objects.create(**address(item), node_id='best_version', process_key='best_version',
                                  status=JOB_SUCCESS, output_ref=out['output_ref'], finished_at=ended)
        self.assertEqual([('accord', True, False), ('attention', False, False)],
                         [(m['level'], m['exact'], m['composed']) for m in read_track(item, 'agreement')])
        self.assertEqual([('bonjour', 'accord', 0), ('à', 'accord', 0), ('tous', 'accord', 0),
                          ('il', 'accord', 1), ('est', 'accord', 1), ('sorti', 'attention', 1),
                          ('hier', 'attention', 1)],
                         [(m['text'], m['level'], m['parent'])
                          for m in read_track(item, 'agreement_words')])
        # Read on the cutting the person makes (2026-12-28) : a sentence split on the page has its own
        # colour, before anything is saved ; the page is told where to ask, a card without versions is not.
        self.client.force_login(item.user)
        base = f'/common/surface/transcriber/correct/{item.pk}/'
        cut = [{'start_time': 0, 'end_time': 2, 'text': 'bonjour à tous'},
               {'start_time': 2, 'end_time': 3, 'text': 'il est'},
               {'start_time': 3, 'end_time': 4, 'text': 'sorti hier'}]
        from wama.accounts.permissions import GROUP_PREFIX
        item.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        answer = self.client.post(base + 'agreement/', {'segments': cut}, content_type='application/json')
        self.assertEqual(200, answer.status_code, answer.content[:300])
        told = answer.json()['segments']
        self.assertEqual(['accord', 'accord'], [s['level'] for s in told[:2]])
        self.assertNotEqual('accord', told[2]['level'])
        self.assertEqual([[0, 5], [6, 10]], [p[:2] for p in told[2]['places']])
        self.assertEqual(400, self.client.post(base + 'agreement/', {'segments': [3]},
                                               content_type='application/json').status_code)
        self.assertIn(base + 'agreement/', self.client.get(base).content.decode())
        # The assistant answers « what is left to review ? » from the same reading ; a setting touched
        # since (the line gone stale) does not take the text away, nor its guidance.
        ProcessRun.objects.filter(**address(item), node_id='best_version').update(status='STALE')
        Transcript.objects.filter(pk=item.pk).update(status='SUCCESS')
        from wama import tool_api
        left = tool_api.list_text_proposals(item.user, 'transcriber', item.pk)
        self.assertIn('to_review', left, left)
        self.assertEqual((1, ['il est sorti hier']),
                         (left['to_review']['left'], [p['text'] for p in left['to_review']['passages']]), left)
        # Small gaps count for a verbatim, as on the page, and come last (2026-12-29).
        voter = analysis['passages'][0]['roles'].pop()
        analysis['passages'][0]['alternatives'] = [{'text': 'bonjour euh à tous', 'roles': [voter]}]
        with open(place, 'w', encoding='utf-8') as handle:
            json.dump(analysis, handle)
        for fidelity, expected in (('coherence', ['attention']), ('verbatim', ['attention', 'accord'])):
            Transcript.objects.filter(pk=item.pk).update(fidelity=fidelity)
            left = tool_api.list_text_proposals(item.user, 'transcriber', item.pk)['to_review']
            self.assertEqual(expected, [p['level'] for p in left['passages']], fidelity)
        # REPLACED, not stale : a step upstream played again since, the text is the one of a model — the
        # agreement of the old versions guides nothing any more (2026-12-29).
        ProcessRun.objects.create(**address(item), node_id='transcribe', process_key='transcribe',
                                  status=JOB_SUCCESS, started_at=ended + timedelta(seconds=30),
                                  finished_at=ended + timedelta(minutes=1))
        self.assertEqual([], read_track(item, 'agreement'))
        self.assertNotIn('agreement/', self.client.get(base).content.decode())
        # … and a setting touched since (that step gone stale in turn) does not bring it back.
        ProcessRun.objects.filter(**address(item), node_id='transcribe').update(status='STALE')
        self.assertEqual([], read_track(item, 'agreement'))
        self.assertNotIn(f'{cards[0].pk}/agreement/', self.client.get(
            f'/common/surface/transcriber/correct/{cards[0].pk}/').content.decode())
        # The process takes place on the source only ; summary and coherence follow it there.
        keys = [s.key for s in PIPELINE.applicable(item)]
        self.assertLess(keys.index('best_version'), keys.index('summarize'))
        self.assertNotIn('best_version', [s.key for s in PIPELINE.applicable(cards[0])])
        self.assertNotIn('summarize', [s.key for s in PIPELINE.applicable(cards[0])])

    def test_the_other_versions_of_an_entry_are_read_beside_the_corrected_text(self):
        """2026-12-29 (Fabien: « la brique existante de la page d'édition où l'on choisit sa source, on en
        pose 2 l'une à côté de l'autre »): the page offers the other versions of the same entry and the
        reference, each read on demand; a card alone has nothing to compare and keeps its page."""
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.common.services.result_evaluation import compared_sources
        cards = self._variations()
        Transcript.objects.filter(pk=self.item.pk).update(status='SUCCESS', segments_json=[
            {'start_time': 0.0, 'end_time': 1.0, 'text': 'bonjour à tous', 'speaker_id': 'SPEAKER_00'}])
        lone = Transcript(user=self.user, status='SUCCESS', segments_json=[
            {'start_time': 0.0, 'end_time': 1.0, 'text': 'une autre entrée'}])
        lone.audio.name = 'users/0/transcriber/input/another.wav'
        lone.save()
        running = Transcript(user=self.user, status='RUNNING', derived_from=self.item,
                             derived_role=cards[0].derived_role)
        running.audio.name = self.item.audio.name
        running.save()
        item = Transcript.objects.get(pk=self.item.pk)
        offered = compared_sources(item, self.user)
        self.assertEqual([f'card:{c.pk}' for c in cards] + ['output'], [s['key'] for s in offered])
        self.assertEqual(4, len({s['label'] for s in offered}), offered)
        # From a variation too: its source and its siblings are the versions of the same entry.
        self.assertIn(f'card:{item.pk}', [s['key'] for s in compared_sources(cards[0], self.user)])
        self.assertEqual([], compared_sources(lone, self.user), 'a card alone has nothing to compare')

        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        self.client.force_login(self.user)
        base = '/common/surface/transcriber/correct/%s/'
        page, alone = (self.client.get(base % pk).content.decode() for pk in (item.pk, lone.pk))
        self.assertIn(f'card:{cards[2].pk}', page)
        self.assertEqual((True, False), ('"compares": true' in page, '"compares": true' in alone))

        def read(source, pk=item.pk):
            return self.client.get(base % pk + 'compared/', {'source': source})
        rows = read(f'card:{cards[2].pk}').json()['segments']
        self.assertEqual(['bonjour à tous', 'il est parti'], [s['text'] for s in rows])
        self.assertNotIn('words', rows[0], 'the list reads no timed word')
        self.assertEqual(['bonjour à tous'], [s['text'] for s in read('output').json()['segments']])
        for refused in (f'card:{lone.pk}', f'card:{running.pk}', 'reference', '', 'anything'):
            self.assertEqual(404, read(refused).status_code, refused)

        # The reference of the card, once it carries one: a plain text has no time, it is still read.
        item.reference_result.save('compared_reference.txt', ContentFile('bonjour à tous'.encode()))
        self.addCleanup(lambda: item.reference_result.delete(save=False))
        self.assertIn('reference', [s['key'] for s in compared_sources(item, self.user)])
        self.assertEqual(['bonjour à tous'], [s['text'] for s in read('reference').json()['segments']])
        self.assertEqual(200, self.client.post(base % item.pk + 'agreement/', {'segments': [
            {'start_time': None, 'end_time': None, 'text': 'bonjour'}]}, content_type='application/json').status_code)

    def test_a_turned_off_variation_is_no_member_and_makes_the_fusion_stale(self):
        from wama.common.services.batch_plan import variations_of
        cards = self._variations()
        spec = PIPELINE.spec('best_version')
        before = PIPELINE.snapshot(spec, self.item)
        self.assertEqual(sorted(str(c.pk) for c in cards), sorted(before['@members']))
        with mock.patch('wama.common.services.card_activity.inactive_ids',
                        return_value={str(cards[2].pk)}):
            self.assertEqual([c.pk for c in cards[:2]], [c.pk for c in variations_of(self.item)])
            after = PIPELINE.snapshot(spec, self.item)
        self.assertNotEqual(before['@members'], after['@members'])
        self.assertTrue(process_runs._watched_changed(before, after), 'the fusion is stale')
