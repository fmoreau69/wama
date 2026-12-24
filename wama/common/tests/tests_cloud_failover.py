"""Failover of an assistant turn when its cloud provider is saturated (ROADMAP §8d step 2).

Measured on 2026-10-12: a free OpenRouter model answering 429 cost 83.8 s — the minute's wait,
one more try on the SAME provider, then the error. Since 2026-10-13 a failure that says the
provider is saturated NOTES it (`llm_chat` → `source_quota.note_saturation`), and:
  - a DRAWN model (« auto ») switches at once: the common draw is replayed — the note already
    leaves the provider out of the admission — and the switch is SAID;
  - a CHOSEN model does not switch on its own (Fabien's decision, 13/10): the relay is PROPOSED,
    with the catalog key a click resends the message with.
`_llm_call` is replaced: what is held here is the turn's decision, not the network.
"""
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from wama.common.services import assistant_engine
from wama.common.services import source_quota

USAGE = {'input_tokens': 0, 'output_tokens': 0}
REFUSED = {'error': 'RateLimitError: 429', 'status': 502}


class CloudFailoverTest(TestCase):

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user('cloud_failover', password='x')

    def tearDown(self):
        cache.clear()

    def _turn(self, answers, draws, model_down=False, account='self', **kwargs):
        """Runs a turn whose LLM calls play `answers` in order; a `None` answer is a refusal that
        notes its provider saturated, as `llm_chat` does — or, `model_down`, that model alone down
        (a provider that answered with a server error). `draws`: what the draw returns. `account`:
        None for a turn WITHOUT account (the system)."""
        calls = []
        answers = iter(answers)
        # The request as each call reads it (the turn may rewrite it for a local model).
        self.asked = []

        def fake_llm(messages, llm_model, provider, user=None, **call_kwargs):
            calls.append((provider, llm_model, call_kwargs))
            self.asked.append(messages[1]['content'])
            answer = next(answers)
            if answer is None:
                if model_down:
                    source_quota.note_saturation(assistant_engine._provider_source(provider),
                                                 scope=source_quota.ALL_KEYS, seconds=60,
                                                 reason='indisponible', model=llm_model)
                else:
                    source_quota.note_saturation(assistant_engine._provider_source(provider),
                                                 scope='instance', seconds=60,
                                                 reason='limite de débit')
                return None, dict(REFUSED)
            return answer, dict(USAGE)

        events = []
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=fake_llm), \
                mock.patch.object(assistant_engine, 'resolve_turn_model', side_effect=draws):
            result = assistant_engine.run_assistant_turn(self.user if account == 'self' else account,
                                                         'bonjour', history=[],
                                                         on_event=events.append, **kwargs)
        return result, calls, events

    def test_a_drawn_model_switches_at_once_and_says_so(self):
        result, calls, events = self._turn(
            [None, 'Réponse du relais.'],
            [('albert', 'chat'), ('ilaas', 'mistral')])
        self.assertEqual([('albert', 'chat'), ('ilaas', 'mistral')],
                         [(provider, model) for provider, model, _ in calls])
        # No minute's wait: the drawn turn has a relay.
        self.assertIs(False, calls[0][2].get('rate_limit_wait'))
        self.assertEqual('Réponse du relais.', result['response'])
        self.assertIn('relais (albert : limite de débit)', result['model'])
        said = ''.join(e['text'] for e in events if e['type'] == 'delta')
        self.assertIn('albert : limite de débit', said)
        self.assertEqual('ilaas:mistral', [e for e in events if e['type'] == 'model'][-1]['model_key'])

    def test_a_turn_without_account_switches_like_any_other(self):
        """2026-12-24 (Fabien : « ouvre aussi la bascule de l'assistant à ILaaS ») : the SYSTEM turn
        (no account) draws among the shared instance keys since that day, and switches on a refusal
        like any drawn turn — before, it was never counted as drawn and ended on its error. Its
        CHOSEN model passes to itself served elsewhere too (`_twin_target`)."""
        result, calls, _events = self._turn(
            [None, 'Réponse du relais.'], [('ilaas', 'qwen-3.8-27b'), ('ilaas', 'gemma-4-31b')],
            model_down=True, account=None)
        self.assertEqual([('ilaas', 'qwen-3.8-27b'), ('ilaas', 'gemma-4-31b')],
                         [(provider, model) for provider, model, _ in calls])
        self.assertIs(False, calls[0][2].get('rate_limit_wait'))
        self.assertEqual('Réponse du relais.', result['response'])
        with mock.patch('wama.common.utils.auto_model.chosen_model_relays',
                        side_effect=lambda key, user=None: [key, 'albert:gemma-4-31b-it']):
            result, calls, _events = self._turn(
                [None, 'Réponse du jumeau.'], [('ilaas', 'gemma-4-31b'), ('ilaas', 'mistral')],
                account=None, model='ilaas:gemma-4-31b')
        self.assertEqual([('ilaas', 'gemma-4-31b'), ('albert', 'gemma-4-31b-it')],
                         [(provider, model) for provider, model, _ in calls])
        self.assertEqual('Réponse du jumeau.', result['response'])

    def test_a_relay_is_never_the_model_already_tried(self):
        """The loop guard: a draw that returns the failed MODEL again ends the turn on its error,
        instead of calling it a second time. (Until 2026-12-19 the guard was the SOURCE.)"""
        result, calls, _events = self._turn([None], [('albert', 'chat'), ('albert', 'chat')],
                                            model_down=True)
        self.assertEqual(1, len(calls))
        self.assertIn('429', result['error'])

    def test_a_model_down_relays_to_another_model_of_the_same_provider(self):
        """2026-12-19 (Fabien: « il faut essayer jusqu'à retrouver un modèle qui tourne »): a
        provider that answered with a server error has that model down; the replayed draw may give
        another of ITS models, and the turn goes on with it — then with a third when the second is
        down too."""
        result, calls, _events = self._turn(
            [None, None, 'Réponse.'],
            [('albert', 'chat'), ('albert', 'other'), ('albert', 'third')], model_down=True)
        self.assertEqual([('albert', 'chat'), ('albert', 'other'), ('albert', 'third')],
                         [(provider, model) for provider, model, _ in calls])
        self.assertEqual('Réponse.', result['response'])

    def test_a_chosen_model_does_not_switch_and_the_relay_is_proposed(self):
        """Served nowhere else (`chosen_model_relays` gives it alone), a chosen model does not switch
        to ANOTHER model : the relay is proposed."""
        with mock.patch('wama.common.utils.auto_model.chosen_model_relays',
                        side_effect=lambda key, user=None: [key]):
            result, calls, _events = self._turn([None], [('albert', 'chat'), ('ilaas', 'mistral')],
                                                model='albert:chat')
        self.assertEqual(1, len(calls))
        # The chosen model keeps the wait it always had.
        self.assertNotIn('rate_limit_wait', calls[0][2])
        self.assertIn('limite de débit', result['error'])
        self.assertEqual('ilaas:mistral', result['fallback']['model_key'])

    def test_a_chosen_model_switches_to_itself_served_elsewhere_and_says_so(self):
        """Decision of Fabien, 2026-12-23 : a chosen model served by another source too passes to
        it on a refusal — the SAME model, never the draw of another — without the minute's wait,
        and the turn says so."""
        with mock.patch('wama.common.utils.auto_model.chosen_model_relays',
                        side_effect=lambda key, user=None: [key] + [
                            k for k in ('ilaas:gemma-4-31b', 'albert:gemma-4-31b-it') if k != key]):
            result, calls, events = self._turn(
                [None, 'Réponse du jumeau.'], [('ilaas', 'gemma-4-31b'), ('ilaas', 'mistral')],
                model='ilaas:gemma-4-31b')
        self.assertEqual([('ilaas', 'gemma-4-31b'), ('albert', 'gemma-4-31b-it')],
                         [(provider, model) for provider, model, _ in calls])
        self.assertIs(False, calls[0][2].get('rate_limit_wait'))
        self.assertEqual('Réponse du jumeau.', result['response'])
        self.assertIn('relais (ilaas : limite de débit)', result['model'])
        self.assertEqual('albert:gemma-4-31b-it',
                         [e for e in events if e['type'] == 'model'][-1]['model_key'])

    def _routed_for(self, needs_english):
        """A prompt pipeline that translates the request only for the model `needs_english`."""
        def routed(app, field, value, **kwargs):
            return 'hello' if kwargs['model_id'] == needs_english else value
        return routed

    def test_a_relay_to_the_local_model_prepares_it_as_a_local_start(self):
        """The relay keeps the turn's messages (same harness) and gets what a local start gets: the
        request translated when the local model lacks the language. Since 2026-12-22 the language is
        routed for EVERY model of the turn, remote ones included (Fabien: « on passe par les langues
        des modèles ») — each from the request as typed. The window is judged by one rule for every
        model since 2026-12-24 (`_window_relay`, `tests_tool_result_budget.WindowRelayTest`)."""
        with mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                        side_effect=self._routed_for('ollama:gemma')) as intent:
            result, calls, _events = self._turn(
                [None, 'Réponse locale.'], [('albert', 'chat'), ('ollama', 'gemma')])
        self.assertEqual(['bonjour', 'hello'], self.asked)
        self.assertEqual(['albert:chat', 'ollama:gemma'],
                         [call.kwargs['model_id'] for call in intent.call_args_list])
        self.assertEqual(('ollama', 'gemma'), calls[-1][:2])
        self.assertEqual('Réponse locale.', result['response'])

    def test_a_relay_starts_again_from_the_request_as_typed(self):
        """Counter-case: the remote model lacked the language (request translated for it), its
        relay handles it — the relay receives the request as typed, not the translation made for
        the model before it."""
        with mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                        side_effect=self._routed_for('albert:chat')):
            result, _calls, _events = self._turn(
                [None, 'Réponse du relais.'], [('albert', 'chat'), ('ilaas', 'mistral')])
        self.assertEqual(['hello', 'bonjour'], self.asked)
        self.assertEqual('Réponse du relais.', result['response'])

    def test_the_last_call_after_the_tool_limit_switches_too(self):
        tool = '{"tool": "get_status", "args": {}}'
        answers = [tool] * assistant_engine.MAX_TOOL_ITERATIONS + [None, 'Fin par le relais.']
        with mock.patch('wama.tool_api.execute_tool', return_value={'ok': True}):
            result, calls, _events = self._turn(answers, [('albert', 'chat'), ('ilaas', 'mistral')])
        self.assertEqual(('ilaas', 'mistral'), calls[-1][:2])
        self.assertIs(False, calls[-2][2].get('rate_limit_wait'))
        self.assertEqual('Fin par le relais.', result['response'])
        self.assertIn('relais (albert : limite de débit)', result['model'])

    def test_a_chosen_model_ends_on_the_trace_after_the_tool_limit(self):
        """Counter-test: a chosen model does not switch on its own — the last call failing still
        ends on the trace of what was done, as before."""
        tool = '{"tool": "get_status", "args": {}}'
        answers = [tool] * assistant_engine.MAX_TOOL_ITERATIONS + [None]
        with mock.patch('wama.tool_api.execute_tool', return_value={'ok': True}):
            result, calls, _events = self._turn(answers, [('albert', 'chat'), ('ilaas', 'mistral')],
                                                model='albert:chat')
        self.assertEqual(assistant_engine.MAX_TOOL_ITERATIONS + 1, len(calls))
        self.assertNotIn('rate_limit_wait', calls[-1][2])
        self.assertIn('get_status', result['response'])

    def test_a_silent_local_model_relays_like_a_remote(self):
        """2026-12-21 (Fabien's decision): two turns drawn on `ollama:qwen4:latest` died on 180 s of
        silence while Albert and ILaaS answered — `_failover_target` never relayed a LOCAL turn. The
        local outage now posts the common note (`llm_utils.note_provider_failure`) and the drawn turn
        relays. The local call is the REAL `_ollama_call`, only its stream is silent."""
        import httpx
        calls = []

        def fake_llm(messages, llm_model, provider, user=None, **call_kwargs):
            calls.append((provider, llm_model))
            if provider in assistant_engine._LOCAL_PROVIDERS:
                return assistant_engine._ollama_call(messages, llm_model)
            return 'Réponse du relais.', dict(USAGE)

        with mock.patch.object(assistant_engine, '_llm_call', side_effect=fake_llm), \
                mock.patch('wama.common.utils.ollama_host.measured_load',
                           side_effect=lambda name, call, **kwargs: call()), \
                mock.patch.object(assistant_engine, '_ollama_stream',
                                  side_effect=httpx.ReadTimeout('silence')), \
                mock.patch.object(assistant_engine, 'resolve_turn_model',
                                  side_effect=[('ollama', 'big:36b'), ('albert', 'chat')]):
            result = assistant_engine.run_assistant_turn(self.user, 'bonjour', history=[])
        self.assertEqual([('ollama', 'big:36b'), ('albert', 'chat')], calls)
        self.assertEqual('Réponse du relais.', result['response'])
        self.assertIn('relais (ollama : indisponible)', result['model'])

    def test_ollama_silence_notes_the_model_and_a_refused_connection_notes_ollama(self):
        """The note is posted where the local call fails: a silence notes THAT model (another local
        model may answer), a refused connection notes Ollama entirely — the rule of
        `llm_utils._UNREACHABLE_TYPES` for a remote."""
        import httpx
        load = mock.patch('wama.common.utils.ollama_host.measured_load',
                          side_effect=lambda name, call, **kwargs: call())
        with load, mock.patch.object(assistant_engine, '_ollama_stream',
                                     side_effect=httpx.ReadTimeout('silence')):
            text, error = assistant_engine._ollama_call([], 'big:36b')
        self.assertIsNone(text)
        self.assertEqual(504, error['status'])
        self.assertTrue(source_quota.saturation_reason(self.user, 'ollama', 'big:36b'))
        self.assertFalse(source_quota.saturation_reason(self.user, 'ollama', 'other:8b'))
        with load, mock.patch.object(assistant_engine, '_ollama_stream',
                                     side_effect=httpx.ConnectError('refused')):
            assistant_engine._ollama_call([], 'big:36b')
        self.assertTrue(source_quota.saturation_reason(self.user, 'ollama', 'other:8b'))

    def test_the_shared_ollama_call_notes_its_silence_too(self):
        """The rule lives in `llm_utils.provider_saturation`, read by both Ollama paths — the
        assistant's stream and `ollama_chat`, the roles' and the apps' call (relecture du
        2026-12-21 : the note was first written in the assistant's call only)."""
        import httpx
        from wama.common.utils import llm_utils
        with mock.patch('wama.common.utils.ollama_host.measured_load',
                        side_effect=httpx.ReadTimeout('silence')):
            text, error = llm_utils.ollama_chat([{'role': 'user', 'content': 'x'}], model='mid:12b')
        self.assertIsNone(text)
        self.assertTrue(source_quota.saturation_reason(self.user, 'ollama', 'mid:12b'))
        self.assertFalse(source_quota.saturation_reason(self.user, 'ollama', 'other:8b'))
        # Counter-test: a reply that is not an outage (the daemon answered with an error) notes nothing.
        with mock.patch('wama.common.utils.ollama_host.measured_load',
                        side_effect=ValueError('bad json')):
            llm_utils.ollama_chat([{'role': 'user', 'content': 'x'}], model='other:8b')
        self.assertFalse(source_quota.saturation_reason(self.user, 'ollama', 'other:8b'))

    def test_a_failure_that_is_not_a_saturation_changes_nothing(self):
        """Counter-test: a refused key or an unknown model notes nothing — no relay, the error
        is returned as before."""
        def fake_llm(messages, llm_model, provider, user=None, **call_kwargs):
            return None, {'error': 'clé refusée', 'status': 401}
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=fake_llm) as call, \
                mock.patch.object(assistant_engine, 'resolve_turn_model',
                                  return_value=('albert', 'chat')):
            result = assistant_engine.run_assistant_turn(self.user, 'bonjour', history=[])
        self.assertEqual(1, call.call_count)
        self.assertEqual('clé refusée', result['error'])
        self.assertNotIn('fallback', result)


#: Le strict nécessaire du DOM pour rendre une bulle d'erreur et cliquer son bouton (V8).
FAKE_DOM = r"""
var window = this;
function element() {
  return { children: [], textContent: '', appendChild: function (c) { this.children.push(c); },
           addEventListener: function (type, fn) { this['on' + type] = fn; } };
}
var document = { readyState: 'complete', querySelectorAll: function () { return []; },
                 // L'onglet montré d'une page d'app (`bc07830d6`, 2026-12-16) : aucun ici.
                 querySelector: function () { return null; },
                 cookie: '', createElement: element };
var bodies = [];
function fetch(url, options) { bodies.push(options.body); return new Promise(function () {}); }
"""


class ProposedRelayInTheChatTest(SimpleTestCase):
    """Côté chat web (`wama-assistant-chat.js`, fichier SERVI) : le relais PROPOSÉ pour un modèle
    choisi devient un bouton, et le clic renvoie le même message avec ce modèle, pour ce message
    seul. Un bouton qui renverrait sans le modèle retomberait sur le modèle saturé — un défaut
    qu'aucun test Python ne voit."""

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_DOM + source)
        ctx.eval("var chat = Object.create(WamaAssistantChat._Chat.prototype);"
                 "chat.bubble = function () { return element(); };"
                 "var sent = []; chat.send = function (relay) { sent.push(relay); };")
        return ctx

    def test_the_proposed_relay_resends_the_message_with_its_model(self):
        ctx = self._ctx()
        ctx.eval("var line = chat.errorBubble({error: 'saturé', fallback: {model_key: "
                 "'ilaas:mistral', label: 'ILaaS · mistral'}}, 'bonjour');"
                 "line.children[0].onclick();")
        self.assertEqual('Répondre avec ILaaS · mistral', ctx.eval("line.children[0].textContent"))
        # Les fichiers déposés repartent avec le relais (bouton « Joindre », 27/10) — aucun ici.
        self.assertEqual({'message': 'bonjour', 'model': 'ilaas:mistral', 'files': []},
                         json.loads(ctx.eval("JSON.stringify(sent[0])")))

    def test_an_error_without_relay_has_no_button(self):
        ctx = self._ctx()
        self.assertEqual(0, ctx.eval("chat.errorBubble({error: 'clé refusée'}, 'bonjour')"
                                     ".children.length"))

    def test_the_model_rides_with_this_message_only(self):
        ctx = self._ctx()
        ctx.eval("chat.cfg = {chatUrl: '/chat/'}; chat.signal = function () { return null; };"
                 "chat.sendBlocking('bonjour', 'ilaas:mistral'); chat.sendBlocking('merci', null);")
        self.assertEqual([{'message': 'bonjour', 'model': 'ilaas:mistral'}, {'message': 'merci'}],
                         [json.loads(b) for b in ctx.eval("bodies")])


class RoleRelayIsTracedTest(SimpleTestCase):
    """A wama-dev-ai role relayed to another provider (`role_utils._relay`) writes its output
    under the provider and model that ANSWERED — 2026-10-29: a glue written by local qwen3.8, ILaaS
    being down, was recorded and announced as mistral-small's."""

    def test_the_output_names_who_answered_and_keeps_the_request(self):
        import tempfile
        from wama.common.tests.tests_dev_ai_bridge import _charger
        role_utils = _charger('role_utils')
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(role_utils, 'OUTPUTS', Path(folder)), \
                mock.patch.object(role_utils, 'RELAYS', [
                    {'from': 'ilaas', 'provider': 'ollama', 'model': 'qwen3.8:latest',
                     'reason': 'indisponible'}]):
            out = json.loads(role_utils.write_output(
                'codegen', 'x', {'provider': 'ilaas', 'model': 'mistral-small'}).read_text(
                    encoding='utf-8'))
            self.assertEqual(('ollama', 'qwen3.8:latest'), (out['provider'], out['model']))
            self.assertEqual({'provider': 'ilaas', 'model': 'mistral-small'}, out['requested'])
        # Counter-proof : without a relay, the output is written as requested.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(role_utils, 'OUTPUTS', Path(folder)), \
                mock.patch.object(role_utils, 'RELAYS', []):
            out = json.loads(role_utils.write_output(
                'codegen', 'x', {'provider': 'ilaas', 'model': 'mistral-small'}).read_text(
                    encoding='utf-8'))
            self.assertEqual(('ilaas', 'mistral-small'), (out['provider'], out['model']))
            self.assertNotIn('requested', out)
