"""La reprise d'un appel à une source externe après une panne PASSAGÈRE (`common/utils/network_retry`).

2026-11-17 : l'installation de `FluidVoice-Labs/fluid-speech-pro` a échoué en 0,9 s — le Hub n'a pas
répondu à cet instant (`LocalEntryNotFoundError`) — et la même demande, refaite trois minutes plus
tard, a tout téléchargé. Demande de Fabien : une nouvelle tentative automatique, avec une courte
pause. Ce que ces gardes tiennent : ce qui se reprend (et ce qui ne se reprend jamais), l'attente
que la source demande, le nombre de reprises, et l'adoption par les pilotes de la route.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.test import SimpleTestCase

from wama.common.utils import network_retry as nr


class _Response:
    def __init__(self, status, headers=None):
        self.status_code, self.headers = status, headers or {}


class _HttpError(Exception):
    def __init__(self, status, headers=None):
        super().__init__(f'HTTP {status}')
        self.response = _Response(status, headers)


class LocalEntryNotFoundError(Exception):
    """Le nom que lève `huggingface_hub` quand le Hub ne répond pas et qu'aucune copie n'existe."""


class ConnectTimeout(Exception):
    pass


@mock.patch('time.sleep')
class WhatIsRetriedTest(SimpleTestCase):

    def _flaky(self, *errors, result='done'):
        calls = []

        def call():
            calls.append(1)
            if len(calls) <= len(errors):
                raise errors[len(calls) - 1]
            return result
        return call, calls

    def test_a_hub_that_did_not_answer_is_asked_again_after_a_short_pause(self, sleep):
        call, calls = self._flaky(LocalEntryNotFoundError('cannot find the snapshot folder'))
        self.assertEqual('done', nr.with_retries(call, 'org/model'))
        self.assertEqual(2, len(calls))
        sleep.assert_called_once_with(nr.RETRY_WAITS_S[0])

    def test_the_pauses_grow_and_the_last_error_comes_back_as_it_was(self, sleep):
        errors = [ConnectTimeout('slow')] * (len(nr.RETRY_WAITS_S) + 1)
        call, calls = self._flaky(*errors)
        with self.assertRaises(ConnectTimeout):
            nr.with_retries(call, 'org/model')
        self.assertEqual(len(nr.RETRY_WAITS_S) + 1, len(calls))
        self.assertEqual([mock.call(w) for w in nr.RETRY_WAITS_S], sleep.call_args_list)

    def test_the_wait_the_source_asks_for_is_kept_and_capped(self, sleep):
        for asked, waited in (('3', 3.0), ('7200', float(nr.MAX_WAIT_S))):
            with self.subTest(asked):
                sleep.reset_mock()
                call, _ = self._flaky(_HttpError(429, {'Retry-After': asked}))
                nr.with_retries(call, 'org/model')
                sleep.assert_called_once_with(waited)

    def test_a_fault_of_the_request_is_never_retried(self, sleep):
        """Same request, same answer: a missing repository, a refused access, a 400."""
        for status in (400, 401, 403, 404):
            with self.subTest(status):
                call, calls = self._flaky(_HttpError(status))
                with self.assertRaises(_HttpError):
                    nr.with_retries(call, 'org/model')
                self.assertEqual(1, len(calls))
        call, calls = self._flaky(ValueError('bad spec'))
        with self.assertRaises(ValueError):
            nr.with_retries(call, 'org/model')
        self.assertEqual(1, len(calls))
        sleep.assert_not_called()

    def test_a_status_inside_a_connection_error_decides(self, sleep):
        """A 404 wrapped in a connection-looking error stays a 404; a 503 is transient."""
        wrapped = ConnectTimeout('wrapper')
        wrapped.__cause__ = _HttpError(404)
        self.assertEqual('', nr.transient_reason(wrapped))
        self.assertEqual('HTTP 503', nr.transient_reason(_HttpError(503)))

    def test_the_caller_is_told_while_it_waits(self, sleep):
        told = []
        call, _ = self._flaky(_HttpError(502))
        nr.with_retries(call, 'org/model', on_retry=lambda *a: told.append(a))
        self.assertEqual([(2, len(nr.RETRY_WAITS_S) + 1, nr.RETRY_WAITS_S[0], 'HTTP 502')], told)


class AWrittenFailureIsReadByTheSameRuleTest(SimpleTestCase):
    """`transient_text_reason` reads a failure already WRITTEN (a notification, a log line) with the
    rule of `transient_reason` — what the supervision proposes to retry (2026-12-10, ROUTE §10.8.5:
    the backend role of VibeVoice-ASR-HF failed because ILaaS and Albert did not answer)."""

    def test_what_wama_writes_of_a_provider_down_or_saturated_is_transient(self):
        from wama.common.utils.llm_utils import PROVIDER_RATE_LIMITED_TEXT, PROVIDER_UNAVAILABLE_TEXT
        text = ('RuntimeError: albert (relais de ilaas) : Albert API (DINUM) (gemma-4-31b-it) '
                f'{PROVIDER_UNAVAILABLE_TEXT} — « Connection error. »')
        self.assertEqual(PROVIDER_UNAVAILABLE_TEXT, nr.transient_text_reason(text))
        self.assertTrue(nr.transient_text_reason(f'ILaaS {PROVIDER_RATE_LIMITED_TEXT}.'))

    def test_a_connection_error_and_a_transient_status_are_transient(self):
        self.assertEqual('LocalEntryNotFoundError',
                         nr.transient_text_reason('huggingface_hub.errors.LocalEntryNotFoundError: x'))
        self.assertEqual('HTTP 429', nr.transient_text_reason('the Hub answered HTTP 429'))
        self.assertEqual('HTTP 429', nr.transient_text_reason(
            "litellm.RateLimitError: Error code: 429 - {'error': 'rate limited'}"))

    def test_the_status_decides_first_as_for_an_exception(self):
        self.assertEqual('', nr.transient_text_reason('HTTP 404 : dépôt absent (ConnectionError)'))

    def test_a_fault_of_the_request_is_not(self):
        self.assertEqual('', nr.transient_text_reason('HTTP 404 : dépôt absent'))
        self.assertEqual('', nr.transient_text_reason("[backend] REFUS : anatomie non déclarée"))
        self.assertEqual('', nr.transient_text_reason(''))

    def test_a_loop_ollama_cut_is_what_the_model_answered_not_an_outage(self):
        """2026-12-25 (Fabien : « il faut corriger ») : Ollama cuts a model that repeats itself and
        says it in an HTTP 500 — asked again, it loops again (translategemma en-pl waited up to 10
        min a sentence). Written or raised, it is never transient ; a bare 500 still is."""
        said = 'Ollama HTTP 500: prediction aborted, token repeat limit reached'
        self.assertEqual('', nr.transient_text_reason(said))
        self.assertEqual('', nr.transient_reason(_LoopError()))
        self.assertEqual('HTTP 500', nr.transient_text_reason('Ollama HTTP 500: internal error'))
        self.assertEqual('HTTP 500', nr.transient_reason(_HttpError(500)))


    def test_a_remote_model_that_never_stops_is_the_model_s_answer_not_its_source_s_outage(self):
        """2026-12-27 (llama-3.1-8b at ILaaS, FLORES+ en-cs/734): LiteLLM cuts the repeated chunk and says it
        in an HTTP 500 — read by its status, the provider was blamed and the sentence asked again for ever."""
        from wama.common.utils.llm_utils import provider_error_text
        raised = type('MidStreamFallbackError', (Exception,), {'status_code': 500})
        loop = raised('litellm.MidStreamFallbackError: litellm.APIConnectionError: ' + 'x' * 200
                      + ' The model is repeating the same chunk =  les.')
        said = provider_error_text('ILaaS', 'm', loop)
        self.assertEqual(('', '', True), (nr.transient_text_reason(said), nr.transient_reason(loop),
                                          nr.replied(said)), said)
        # Several models failed (`TranslatorService.translate`): the loop of one hides no outage of another.
        both = f"aucun traducteur n'a répondu (a : {said} ; b : HTTP 503)"
        self.assertEqual(('HTTP 503', False), (nr.transient_text_reason(both), nr.replied(both)))
        # Counter-check: the same error without the loop is still the provider's outage.
        outage = provider_error_text('ILaaS', 'm', type('InternalServerError', (Exception,), {'status_code': 500})('x'))
        self.assertTrue(nr.transient_text_reason(outage), outage)


class _LoopError(_HttpError):
    def __init__(self):
        super().__init__(500)
        self.args = ('Ollama: token repeat limit reached',)


class RetryRoundsTest(SimpleTestCase):
    """`retry_rounds` : the failures of a WHOLE pass taken up in spaced rounds — one rule for every
    evaluation and every batch (Fabien, 2026-12-25), its number of rounds the instance setting
    `failed_retries` (default 3), the knowledge of the failures kept."""

    def _pass(self, plan):
        """`plan` : `{key: [result of each attempt]}` — '' succeeds, a text is the failure."""
        state = {key: results[0] for key, results in plan.items()}
        seen = {key: 1 for key in plan}

        def attempt(key):
            seen[key] += 1
            state[key] = plan[key][min(seen[key], len(plan[key])) - 1]
        return state, seen, attempt

    @mock.patch('time.sleep')
    def test_the_caller_can_say_what_is_taken_up(self, _sleep):
        state, seen, attempt = self._pass({'ok': [''], 'full': ['no space left', '']})
        self.assertEqual([], nr.retry_rounds(list(state), attempt, state.get, rounds=1)['retried'])
        out = nr.retry_rounds(list(state), attempt, state.get, rounds=1, retry_if=bool)
        self.assertEqual((['full'], {'ok': 1, 'full': 2}), (out['recovered'], seen))

    @mock.patch('time.sleep')
    def test_only_a_transient_failure_is_taken_up_and_the_count_is_kept(self, sleep):
        from wama.common.services.source_quota import LEFT_TO_EXCHANGES
        from wama.common.utils.llm_utils import PROVIDER_KEY_REFUSED_TEXT, PROVIDER_RATE_LIMITED_TEXT
        outage = 'albert : HTTP 503'
        # What WAMA refuses ITSELF (the day's ceiling of the key, kept for exchanges) and what the source
        # refuses for a reason that is not the model's (a revoked key) — fresh-eyes review, 2026-12-26.
        held = f"Albert (m) {PROVIDER_RATE_LIMITED_TEXT} — {LEFT_TO_EXCHANGES}"
        keyless = f"Albert (m) {PROVIDER_KEY_REFUSED_TEXT} : vérifiez-la dans « Mes connexions »"
        state, seen, attempt = self._pass({
            'ok': [''], 'refused': ['refus du modèle'], 'back': [outage, ''],
            'lasting': [outage] * 9, 'loop': ['Ollama HTTP 500: token repeat limit reached'],
            'held': [held] * 9, 'keyless': [keyless] * 9, 'outage_then_held': [outage, held]})
        out = nr.retry_rounds(list(state), attempt, state.get, rounds=3, waits=(60, 120))
        self.assertEqual({'ok': 1, 'refused': 1, 'back': 2, 'lasting': 4, 'loop': 1, 'held': 1,
                          'keyless': 1, 'outage_then_held': 2}, seen,
                         'neither the day ceiling nor a refused key opens within the minute')
        self.assertEqual(['back', 'lasting', 'outage_then_held'], out['retried'])
        self.assertEqual(['back'], out['recovered'])
        self.assertEqual({'refused', 'lasting', 'loop', 'held', 'keyless', 'outage_then_held'},
                         set(out['failed']))
        self.assertEqual({'refused': 1, 'back': 1, 'lasting': 4, 'loop': 1, 'keyless': 1,
                          'outage_then_held': 1}, out['attempts'], 'a call WAMA did not send is no attempt')
        # 2026-12-26 (Fabien : a provider outage, « surement pas un échec de traduction ») : the
        # attempts lost to an outage are set apart from the model's answers, and what the outage left
        # without a result is named — it is not ranged, it is to be relaunched.
        self.assertEqual({'back': 1, 'lasting': 4, 'keyless': 1, 'outage_then_held': 1}, out['provider'])
        self.assertEqual(['lasting', 'keyless'], out['unavailable'])
        self.assertEqual(['held', 'outage_then_held'], out['held'])
        self.assertEqual(3, out['rounds'])
        self.assertEqual([mock.call(60), mock.call(120), mock.call(120)], sleep.call_args_list,
                         'the last wait repeats')

    @mock.patch('time.sleep')
    def test_no_round_starts_after_the_deadline_and_what_it_cuts_judges_nothing(self, sleep):
        """2026-12-28 : a measure of the night stops at its deadline, its rounds included ; a LOCAL model
        whose time ran out and that did not get its rounds is not yet its failure."""
        from datetime import datetime, timedelta, timezone
        from wama.common.utils.network_retry import LOCAL_TIMEOUT_TEXT
        plan = {'slow': [LOCAL_TIMEOUT_TEXT] * 9, 'refused': ['refus du modèle']}
        now = datetime.now(timezone.utc)
        for waits, minutes, asked in (((600,), 5, 1), ((0,), -1, 1), ((0,), 60, 3)):
            state, seen, attempt = self._pass(plan)
            out = nr.retry_rounds(list(state), attempt, state.get, rounds=2, waits=waits,
                                  deadline=now + timedelta(minutes=minutes))
            self.assertEqual((asked, [] if asked == 3 else ['slow'], []),
                             (seen['slow'], out['left'], out['unavailable']), (waits, minutes))
        sleep.assert_not_called()
        # The deadline falls INSIDE a round : the next element is not asked.
        state, seen, attempt = self._pass({'a': [LOCAL_TIMEOUT_TEXT] * 9, 'b': [LOCAL_TIMEOUT_TEXT] * 9})
        with mock.patch.object(nr, 'ends_after', side_effect=lambda _until, wait=0: seen['a'] > 1):
            out = nr.retry_rounds(list(state), attempt, state.get, rounds=2, waits=(0,), deadline=now)
        self.assertEqual(({'a': 2, 'b': 1}, ['a', 'b']), (seen, out['left']))

    def test_what_left_the_question_without_an_answer_is_never_the_model_s(self):
        """2026-12-26, two fresh-eyes reviews : an exhausted credit (HTTP 402) is the source's, an absent key
        or an access WAMA does not open is a call that never left — each text taken from the code that
        writes it (a hand-written « CloudAccessRefused: » had proved nothing : the name never gets here)."""
        from wama.common.privacy.gate import WHOLE_FILES, file_refused_text
        from wama.common.utils import llm_utils
        from wama.model_manager.services.cloud_models import CloudAccessRefused
        from wama.common.services.source_quota import LEFT_TO_EXCHANGES
        from wama.common.utils.llm_utils import PROVIDER_KEY_MISSING_TEXT, provider_error_text
        with mock.patch.object(llm_utils, 'chat_with_source', side_effect=CloudAccessRefused('non ouvert')):
            closed = [llm_utils.chat_with_catalog_model('albert:m', [], user=mock.Mock())[1],
                      llm_utils.chat_for_user([], provider='albert', user=mock.Mock())[1]]
        never_sent = [*dict.fromkeys(closed), *(file_refused_text('albert', nature) for nature in WHOLE_FILES),
                      LEFT_TO_EXCHANGES,
                      f'{PROVIDER_KEY_MISSING_TEXT} « albert »']
        state, seen, attempt = self._pass({text: [text] * 9 for text in never_sent})
        out = nr.retry_rounds(list(state), attempt, state.get, rounds=2, waits=())
        self.assertEqual((never_sent, {}, []), (out['held'], out['attempts'], out['unavailable']))
        broke = provider_error_text('Albert', 'm', mock.Mock(status_code=402))
        self.assertTrue(nr.source_refused(broke), broke)
        for text in ('refus du modèle : « no »', 'réponse vide', llm_utils.EMPTY_RESPONSE_ERROR,
                     'Ollama HTTP 500: token repeat limit reached'):
            self.assertTrue(nr.replied(text), text)
        for text in ('OutOfMemoryError: CUDA out of memory', 'a : HTTP 503 ; b : réponse vide', broke, *never_sent):
            self.assertFalse(nr.replied(text), text)

    def test_ollama_says_a_failure_and_a_cut_alike_streamed_or_not(self):
        """Fresh-eyes review, 2026-12-27: the card failing in the middle of a streamed answer lost its status,
        and was read as what the model had answered. Real text of `logs/dev_jobs`, 2026-11-10."""
        import json

        from wama.common.utils import llm_utils
        broken = 'an error was encountered while running the model: CUDA error: an illegal memory access'

        def client(*lines, status=200):
            answer = mock.MagicMock(status_code=status, text=json.dumps({'error': broken}))
            answer.iter_lines.return_value = [json.dumps(line) for line in lines]
            answer.json.return_value = lines[-1]
            opened = mock.MagicMock()
            opened.stream.return_value.__enter__.return_value = opened.post.return_value = answer
            opened.__enter__.return_value = opened
            return opened

        def ask(opened, stream, outcome):
            with mock.patch('httpx.Client', return_value=opened), \
                    mock.patch('wama.common.utils.ollama_host.learn_load'), \
                    mock.patch('wama.common.utils.ollama_host.measured_load', side_effect=lambda m, post, **k: post()):
                return llm_utils.ollama_chat([], model='m:1b', outcome=outcome, stream=stream)
        start = {'message': {'content': 'half a page'}}
        for opened, stream in ((client(start, {'error': broken}), True), (client({}, status=500), False)):
            with self.subTest(stream=stream):
                said = ask(opened, stream, {})[1]
                self.assertEqual(('HTTP 500', False), (nr.transient_text_reason(said), nr.replied(said)), said)
        for stream in (True, False):
            outcome = {}
            whole = {**start, 'done': True, 'done_reason': 'length'}
            self.assertEqual(('half a page', None), ask(client(whole), stream, outcome))
            self.assertTrue(outcome.get('cut'), stream)

    @mock.patch('time.sleep')
    def test_a_local_model_still_late_after_every_round_has_failed_itself_a_stopped_ollama_has_not(self, sleep):
        """Decision of Fabien, 2026-12-27: a LOCAL model past its delay is asked again, then counted to the
        model; Ollama stopped is the machine's — asked again, and left without a result. The texts are those
        `ollama_chat` returns, from the errors httpx raises."""
        import httpx

        from wama.common.utils import llm_utils

        def said(error):
            with mock.patch('wama.common.utils.ollama_host.measured_load', side_effect=error), \
                    mock.patch.object(llm_utils, 'note_provider_failure'):
                return llm_utils.ollama_chat([], model='m:1b')[1]
        late, down = said(httpx.ReadTimeout('timed out')), said(httpx.ConnectError('Connection refused'))
        self.assertIn(nr.LOCAL_DOWN_TEXT, down)
        # Read as it comes (the OCR), the same two failures say the same thing.
        for error, expected in ((httpx.ReadTimeout('timed out'), late),
                                (httpx.ConnectError('Connection refused'), down)):
            with mock.patch.object(llm_utils, 'note_provider_failure'):
                streamed = llm_utils._stream_chat(mock.Mock(stream=mock.Mock(side_effect=error)), 'u',
                                                  {'model': 'm:1b'}, {})
            self.assertEqual((None, expected), streamed)
        state, seen, attempt = self._pass({'late': [late] * 9, 'down': [down] * 9, 'back': [late, '']})
        out = nr.retry_rounds(list(state), attempt, state.get, rounds=2, waits=())
        self.assertEqual({'late': 3, 'down': 3, 'back': 2}, seen)
        self.assertEqual((['down'], {'down': 3}), (out['unavailable'], out['provider']))
        self.assertEqual({'late', 'down'}, set(out['failed']))
        self.assertFalse(nr.replied(late), 'a delay is asked again, not kept as an answer')

    @mock.patch('time.sleep')
    def test_the_number_of_rounds_is_the_setting_and_zero_takes_nothing_up(self, sleep):
        from django.test import override_settings
        for rounds in (0, 1, 3):
            with self.subTest(rounds), override_settings(WAMA_FAILED_RETRIES=rounds), \
                    mock.patch('wama.accounts.limits.load_rules', return_value={}):
                state, seen, attempt = self._pass({'lasting': ['HTTP 429'] * 9})
                out = nr.retry_rounds(['lasting'], attempt, state.get)
                self.assertEqual(1 + rounds, seen['lasting'])
                self.assertEqual(rounds, out['rounds'])

    def test_the_default_is_three_relaunches(self):
        from django.conf import settings

        from wama.accounts.limits import FAILED_RETRIES, LIMITS
        self.assertEqual(3, settings.WAMA_FAILED_RETRIES)
        self.assertEqual(('processing', True), (LIMITS[FAILED_RETRIES].section,
                                                LIMITS[FAILED_RETRIES].instance))


@mock.patch('time.sleep')
class TheInstallDriversRetryTest(SimpleTestCase):
    """Chaque pilote de la route passe par la règle commune (`model_installer.retrying`)."""

    def test_the_hub_driver_takes_up_a_snapshot_the_hub_did_not_serve(self, sleep):
        from wama.model_manager.services import model_installer as mi
        attempts = []

        def snapshot_download(**kwargs):
            attempts.append(kwargs['repo_id'])
            if len(attempts) == 1:
                raise LocalEntryNotFoundError('Please check your internet connection')
            return '/models/snap'
        said = []
        meter = mock.Mock(say=said.append, measuring=mock.MagicMock())
        with TemporaryDirectory() as tmp, \
                mock.patch('wama.common.utils.model_locations.model_dir', return_value=Path(tmp)), \
                mock.patch('huggingface_hub.snapshot_download', side_effect=snapshot_download), \
                mock.patch.object(mi, 'format_duplicates', return_value=[]), \
                mock.patch.object(mi, 'verify_hf_snapshot',
                                  return_value={'ok': True, 'verified': {'against': 'published'}}):
            res = mi.pull_hf_model('Org/model', 'speech', meter=meter)
        self.assertTrue(res['ok'], res)
        self.assertEqual(2, len(attempts))
        self.assertTrue(any('nouvelle tentative 2/' in s for s in said), said)

    def test_a_source_that_limits_its_calls_is_waited_for_in_minutes(self, sleep):
        """2026-12-30: sixteen gigabytes in twenty files, given up at the fifteenth forty seconds after an HTTP 429.
        An outage keeps its two short pauses."""
        from wama.model_manager.services import model_installer as mi
        for status, pauses in ((429, nr.RATE_LIMIT_WAITS_S), (503, nr.RETRY_WAITS_S)):
            with self.subTest(status=status):
                sleep.reset_mock()
                with self.assertRaises(_HttpError):
                    mi.retrying(mock.Mock(side_effect=_HttpError(status)), 'w.bin')
                self.assertEqual([mock.call(w) for w in pauses], sleep.call_args_list)

    def test_a_download_taken_up_from_zero_counts_its_bytes_once(self, sleep):
        from wama.model_manager.services import model_installer as mi

        class Stream:
            def __init__(self, fail):
                self.fail = fail

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def raise_for_status(self):
                pass

            def iter_content(self, chunk_size):
                yield b'x' * 5
                if self.fail:
                    raise ConnectTimeout('cut')
                yield b'y' * 3
        streams = iter([Stream(True), Stream(False)])
        meter = mi.InstallMeter(lambda s: None, expected_bytes=8, every_s=0)
        with TemporaryDirectory() as tmp, mock.patch('requests.get', side_effect=lambda *a, **k: next(streams)):
            res = mi.download_asset('https://example.org/w.bin', str(Path(tmp) / 'w.bin'), meter=meter)
        self.assertTrue(res['ok'], res)
        self.assertEqual(8, meter.done, 'the cut attempt gave back what it had counted')

    def test_the_hub_reading_of_the_prospection_keeps_its_one_retry(self, sleep):
        from wama.model_manager.services import prospector
        calls = []

        def call():
            calls.append(1)
            raise _HttpError(429, {'Retry-After': '2'})
        with self.assertRaises(prospector.HubRateLimited):
            prospector._hub_call(call, 'org/model')
        self.assertEqual(2, len(calls))
        sleep.assert_called_once_with(2.0)
