"""
Le tour d'assistant EN FLUX (levier 5, `WAMA_LLM §1bis`) — 2026-09-26.

⚠ CE QUE CES GARDES PROTÈGENT, et aucun de ces défauts ne lève d'exception :
  1. **ce qui s'affiche** : la réflexion du modèle et les appels d'outils arrivent par le MÊME
     canal que la réponse. Les laisser passer ferait lire du JSON et 7 000 caractères de
     « pensée » à l'utilisateur — un écran faux, jamais une erreur ;
  2. **la décision doit se prendre SANS attendre la fin**, sinon il n'y a plus de flux : le
     portier est donc éprouvé fragment par fragment, y compris coupé au milieu d'une balise ;
  3. **le tour synchrone reste intact** : sans rappel, aucun `stream` n'est demandé à Ollama —
     l'API v1 et la passerelle ne paient pas un flux qu'elles n'affichent pas ;
  4. le flux ne CHANGE PAS le résultat : même texte, même trace, même fil qu'un tour bloquant.
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.services import assistant_engine
from wama.common.services.assistant_engine import _TokenGate

USAGE = {'input_tokens': 0, 'output_tokens': 0}


def _gate_output(fragments):
    """Ce que le portier laisse passer pour cette suite de fragments."""
    seen = []
    gate = _TokenGate(seen.append)
    for fragment in fragments:
        gate.feed(fragment)
    gate.close()
    return ''.join(seen)


class TokenGateTest(SimpleTestCase):

    def test_a_plain_answer_goes_through_unchanged(self):
        self.assertEqual('Bonjour Fabien.', _gate_output(['Bonjour ', 'Fabien', '.']))

    def test_the_model_reflection_never_reaches_the_screen(self):
        output = _gate_output(['<think>', 'je réfléchis longuement', '</think>', 'La réponse.'])
        self.assertEqual('La réponse.', output)

    def test_a_reflection_split_across_fragments_is_still_caught(self):
        """Le cas qui casse un filtre naïf : la balise n'arrive pas d'un bloc."""
        self.assertEqual('Réponse.', _gate_output(['<', 'thi', 'nk>', 'bla', '</thi', 'nk>', 'Réponse.']))

    def test_a_tool_call_is_never_displayed(self):
        output = _gate_output(['{"tool"', ': "list_user_files", "args": {}}'])
        self.assertEqual('', output)

    def test_a_tool_call_after_a_reflection_is_not_displayed_either(self):
        self.assertEqual('', _gate_output(['<think>hmm</think>', '{"tool": "x", "args": {}}']))

    def test_leading_whitespace_does_not_decide_anything(self):
        """Un blanc n'est pas un caractère utile : décider dessus ouvrirait le robinet avant
        d'avoir vu le `{` d'un appel d'outil."""
        self.assertEqual('', _gate_output(['\n  ', '{"tool": "x", "args": {}}']))

    def test_a_tool_call_announced_by_a_sentence_is_cut_at_the_call(self):
        """Mesuré le 2026-10-04 sur un modèle distant : il écrit une phrase PUIS l'appel. La
        phrase passe, le JSON non — y compris coupé au milieu de son ouverture."""
        output = _gate_output(['Je vérifie vos fichiers. ', '{"to', 'ol": "list_user_files"',
                               ', "args": {}}'])
        self.assertEqual('Je vérifie vos fichiers. ', output)
        self.assertEqual('Un instant.\n', _gate_output(['Un instant.\n{ "tool" : "x", "args": {}}']))

    def test_an_ordinary_brace_in_an_answer_still_goes_through(self):
        """Contre-épreuve : une accolade n'est pas un appel d'outil."""
        text = 'En JSON : {"clef": 1} ou {x}. Fin {'
        self.assertEqual(text, _gate_output(list(text)))


class OllamaStreamTest(SimpleTestCase):

    def _fake_stream(self, lines):
        """Un faux Ollama en flux : `client.stream(...)` rend les lignes JSON une par une."""
        class FakeResponse:
            status_code = 200

            def iter_lines(self):
                return iter(lines)

            def __enter__(self): return self
            def __exit__(self, *a): return False

        class FakeClient:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def stream(self, *a, **k): return FakeResponse()
        return FakeClient

    def test_fragments_are_handed_over_as_they_arrive_and_the_whole_text_is_returned(self):
        lines = [json.dumps({'message': {'content': 'Bon'}}),
                  json.dumps({'message': {'content': 'jour'}}),
                  json.dumps({'message': {'content': ''}, 'done': True,
                              'prompt_eval_count': 12, 'eval_count': 3})]
        seen = []
        with mock.patch('httpx.Client', self._fake_stream(lines)):
            text, usage = assistant_engine._ollama_call(
                [{'role': 'user', 'content': 'x'}], 'm', on_delta=seen.append)
        self.assertEqual(['Bon', 'jour'], seen)
        self.assertEqual('Bonjour', text)
        self.assertEqual({'input_tokens': 12, 'output_tokens': 3}, usage)

    def test_without_a_callback_the_stream_is_still_asked_and_the_whole_text_returned(self):
        """Sans flux, le délai de 180 s du client plafonnait la génération ENTIÈRE : la passerelle
        Discord mourait à 3 min pile sur un tour local avec réflexion (fil #43, 2026-10-12), pendant
        que le web, en flux, n'était coupé que par 180 s de silence. Cette garde disait l'inverse
        jusqu'à ce jour (« aucune raison de payer un flux qu'on n'affiche pas »)."""
        sent = {}
        lines = [json.dumps({'message': {'content': 'o'}}),
                 json.dumps({'message': {'content': 'k'}, 'done': True})]
        stream_client = self._fake_stream(lines)

        class RecordingClient(stream_client):
            def stream(self, method, url, json=None, **k):
                sent.update(json or {})
                return super().stream(method, url, json=json, **k)
        with mock.patch('httpx.Client', RecordingClient):
            text, _ = assistant_engine._ollama_call([{'role': 'user', 'content': 'x'}], 'm')
        self.assertIs(True, sent['stream'])
        self.assertEqual('ok', text)


class CloudStreamTest(SimpleTestCase):
    """Le flux d'un fournisseur DÉCLARÉ (Albert) — 2026-10-04. Mesuré : premier texte à ~0,5 s,
    fin à 1 à 2 s ; sans flux l'écran et la voix attendaient la fin."""

    @staticmethod
    def _chunk(content=None, reasoning=None):
        delta = mock.Mock(content=content, reasoning_content=reasoning)
        return mock.Mock(choices=[mock.Mock(delta=delta)])

    def _fake_litellm(self, chunks, sent):
        def completion(**kwargs):
            sent.update(kwargs)
            if kwargs.get('stream'):
                return iter(chunks)
            message = mock.Mock(content='entier')
            return mock.Mock(choices=[mock.Mock(message=message)])
        return mock.Mock(completion=completion)

    def test_text_fragments_are_handed_over_and_the_reflection_is_not(self):
        import sys
        from wama.common.utils import llm_utils
        sent, seen = {}, []
        chunks = [self._chunk(reasoning='je pèse le pour'), self._chunk('Bon'),
                  self._chunk('jour'), mock.Mock(choices=[])]
        with mock.patch.dict(sys.modules, {'litellm': self._fake_litellm(chunks, sent)}):
            text, error = llm_utils.llm_chat([{'role': 'user', 'content': 'x'}], model='m',
                                             provider='anthropic', api_key='k',
                                             on_delta=seen.append)
        self.assertIsNone(error)
        self.assertEqual('Bonjour', text)
        self.assertEqual(['Bon', 'jour'], seen)
        self.assertIs(True, sent['stream'])

    def test_without_a_callback_no_stream_is_asked_of_the_provider(self):
        """Contre-épreuve : les apps et les rôles qui appellent `llm_chat` ne changent pas."""
        import sys
        from wama.common.utils import llm_utils
        sent = {}
        with mock.patch.dict(sys.modules, {'litellm': self._fake_litellm([], sent)}):
            text, _ = llm_utils.llm_chat([{'role': 'user', 'content': 'x'}], model='m',
                                         provider='anthropic', api_key='k')
        self.assertEqual('entier', text)
        self.assertNotIn('stream', sent)

    def test_the_turn_hands_its_gate_to_a_declared_provider(self):
        seen = []
        with mock.patch('wama.common.utils.llm_utils.chat_with_source',
                        return_value=('ok', None)) as chat:
            assistant_engine._llm_call([{'role': 'user', 'content': 'x'}], 'm', 'albert',
                                       user=None, on_delta=seen.append)
        self.assertIs(chat.call_args.kwargs['on_delta'].__self__, seen)


class TurnEventsTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('stream_turn', password='x')

    def test_a_turn_emits_its_tool_steps_and_its_text_as_they_happen(self):
        calls = []

        def fake_llm(messages, llm_model, provider, user=None, think=None, on_delta=None,
                     **_settings):            # la température du tour, entre autres (2026-10-21)
            calls.append(on_delta)
            if len(calls) == 1:
                if on_delta:
                    on_delta('{"tool": "list_user_files", "args": {}}')
                return '{"tool": "list_user_files", "args": {}}', dict(USAGE)
            if on_delta:
                on_delta('Vos ')
                on_delta('fichiers.')
            return 'Vos fichiers.', dict(USAGE)

        events = []
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=fake_llm), \
             mock.patch('wama.tool_api.execute_tool', return_value={'files': []}):
            result = assistant_engine.run_assistant_turn(
                self.user, 'mes fichiers ?', provider='wama-dev-ai', model='m', history=[],
                on_event=events.append)

        types = [e['type'] for e in events]
        # `model` ouvre le tour depuis le 2026-10-04 : le moteur dit quel modèle il a retenu
        # (`conversation_turn` s'en sert pour annoncer l'attente, et ne le relaie pas).
        # `progress` précède l'étape depuis le 2026-12-25 : l'outil se dit AVANT de tourner.
        # … et une seconde le suit depuis le 2026-12-26 : l'outil a rendu, le modèle lit son résultat.
        self.assertEqual(['model', 'progress', 'step', 'progress', 'delta', 'delta'], types)
        self.assertEqual('ollama:m', events[0]['model_key'])
        self.assertEqual('Outil en cours : list_user_files.', events[1]['text'])
        self.assertEqual('list_user_files', events[2]['step']['tool'])
        # L'appel d'outil de la 1ʳᵉ itération n'a PAS été montré : seul le texte final passe.
        self.assertEqual('Vos fichiers.', ''.join(e['text'] for e in events if e['type'] == 'delta'))
        self.assertEqual('Vos fichiers.', result['response'])

    def test_each_step_carries_its_verdict_and_its_duration(self):
        """`WAMA_HARNESS §9` chantier 3 : the failure is read in a FIELD, never by reading the body
        of each tool again ; the duration is measured, never invented."""
        replies = iter(['{"tool": "list_user_files", "args": {}}',
                        '{"tool": "get_my_profile", "args": {}}', 'Fait.'])
        results = {'list_user_files': {'files': []}, 'get_my_profile': {'error': 'refusé'}}

        def fake_llm(messages, llm_model, provider, user=None, think=None, on_delta=None,
                     **_settings):
            return next(replies), dict(USAGE)

        with mock.patch.object(assistant_engine, '_llm_call', side_effect=fake_llm), \
             mock.patch('wama.tool_api.execute_tool',
                        side_effect=lambda name, args, user, **_kw: results[name]):
            result = assistant_engine.run_assistant_turn(
                self.user, 'mon profil ?', provider='wama-dev-ai', model='m', history=[])

        steps = result['tool_steps']
        self.assertEqual([('list_user_files', True), ('get_my_profile', False)],
                         [(s['tool'], s['ok']) for s in steps])
        for s in steps:
            self.assertIsInstance(s['seconds'], float)
            self.assertGreaterEqual(s['seconds'], 0)

    def test_a_remote_turn_streams_through_the_same_gate(self):
        """Le portier n'est plus réservé au local : un fournisseur distant qui diffuse voit son
        appel d'outil filtré de la même façon."""
        def fake_llm(messages, llm_model, provider, user=None, think=None, on_delta=None,
                     tools=None, **_settings):
            self.assertIsNotNone(on_delta)
            # gpt-oss est déclaré `native_tools` chez Albert : la déclaration native accompagne
            # l'appel (2026-10-11) — elle vaut pour ce modèle mesuré, pas pour toute la source.
            self.assertTrue(tools)
            on_delta('Réponse ')
            on_delta('distante.')
            return 'Réponse distante.', dict(USAGE)

        events = []
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=fake_llm):
            assistant_engine.run_assistant_turn(self.user, 'x', provider='albert',
                                                model='gpt-oss-120b', history=[],
                                                on_event=events.append)
        self.assertEqual('Réponse distante.',
                         ''.join(e['text'] for e in events if e['type'] == 'delta'))

    def test_without_a_listener_the_turn_is_the_one_that_already_existed(self):
        with mock.patch.object(assistant_engine, '_llm_call',
                               return_value=('réponse', dict(USAGE))) as call:
            result = assistant_engine.run_assistant_turn(
                self.user, 'x', provider='wama-dev-ai', model='m', history=[])
        self.assertIsNone(call.call_args.kwargs['on_delta'])
        self.assertEqual('réponse', result['response'])


class TurnWaitTest(TestCase):
    """La durée d'un tour : MESURÉE, écrite, apprise par l'ETA commune, puis ANNONCÉE au tour
    suivant (2026-10-04 — idée de Fabien : un décompte tiré du temps moyen par modèle)."""

    KEY = 'albert:some-model'

    def setUp(self):
        self.user = get_user_model().objects.create_user('turn_wait', password='x')

    def _turn(self, user=None, listen=True, deltas=('Bon', 'jour')):
        def fake_engine(u, message, on_event=None, **kwargs):
            if on_event is not None:
                on_event({'type': 'model', 'model_key': self.KEY, 'label': 'albert (some-model)'})
                for piece in deltas:
                    on_event({'type': 'delta', 'text': piece})
            return {'success': True, 'response': 'Bonjour', 'model': 'albert (some-model)',
                    'tool_steps': []}
        events = []
        with mock.patch.object(assistant_engine, 'run_assistant_turn', side_effect=fake_engine):
            result = assistant_engine.conversation_turn(
                user or self.user, 'salut', on_event=(events.append if listen else None))
        return result, events

    def test_nothing_is_announced_before_anything_was_measured(self):
        self.assertEqual(0.0, assistant_engine.expected_wait(self.KEY))
        _, events = self._turn()
        self.assertEqual(['delta', 'delta'], [e['type'] for e in events])

    def test_the_internal_model_event_never_reaches_the_surface(self):
        _, events = self._turn()
        self.assertNotIn('model', [e['type'] for e in events])

    def test_the_measured_wait_is_written_on_the_turn_and_learnt(self):
        from wama.common.models import ConversationTurn
        from wama.model_manager.models import ModelRuntimeStat
        result, _ = self._turn()
        turn = ConversationTurn.objects.filter(role='assistant').latest('pk')
        self.assertIsNotNone(turn.seconds_to_first_text)
        self.assertGreaterEqual(turn.seconds_total, turn.seconds_to_first_text)
        self.assertEqual(result['timing']['total'], turn.seconds_total)
        stat = ModelRuntimeStat.objects.get(model_key=assistant_engine.TURN_ETA_PREFIX + self.KEY)
        self.assertEqual(1, stat.samples)
        # La clé du MODÈLE (son débit au jeton, appris par le banc) n'est pas touchée.
        self.assertFalse(ModelRuntimeStat.objects.filter(model_key=self.KEY).exists())

    def test_a_learnt_wait_is_announced_as_a_countdown_before_the_text(self):
        assistant_engine._learn_wait(self.KEY, 6.0, self.user)
        self.assertAlmostEqual(6.0, assistant_engine.expected_wait(self.KEY))
        _, events = self._turn()
        self.assertEqual(['eta', 'delta', 'delta'], [e['type'] for e in events])
        self.assertEqual(6.0, events[0]['seconds'])

    def test_a_wait_too_short_to_read_is_not_announced(self):
        assistant_engine._learn_wait(self.KEY, 0.8, self.user)
        self.assertEqual(0.0, assistant_engine.expected_wait(self.KEY))

    def test_a_test_account_teaches_nothing(self):
        from wama.common.services.nightly_tests import TEST_USERNAME
        from wama.model_manager.models import ModelRuntimeStat
        tester = get_user_model().objects.create_user(TEST_USERNAME, password='x')
        self._turn(user=tester)
        self.assertFalse(ModelRuntimeStat.objects.filter(
            model_key=assistant_engine.TURN_ETA_PREFIX + self.KEY).exists())

    def test_without_a_listener_nothing_is_plugged_into_the_engine(self):
        """Contre-épreuve : un écouteur demanderait le flux au modèle pour une surface (API,
        passerelle) qui ne l'affiche pas."""
        from wama.common.models import ConversationTurn
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'success': True, 'response': 'ok', 'model': 'm',
                                             'tool_steps': []}) as engine:
            assistant_engine.conversation_turn(self.user, 'salut')
        self.assertIsNone(engine.call_args.kwargs['on_event'])
        turn = ConversationTurn.objects.filter(role='assistant').latest('pk')
        self.assertEqual(turn.seconds_total, turn.seconds_to_first_text)

    def test_the_catalogue_key_of_a_turn(self):
        key = assistant_engine.turn_model_key
        self.assertEqual('ollama:qwen3.5:4b', key('wama-dev-ai', 'qwen3.5:4b'))
        self.assertEqual('albert:some-model', key('albert', 'some-model'))
        self.assertEqual('anthropic:claude-x', key('claude', 'claude-x'))
        self.assertEqual('claude_code:opus', key('claude-abo', 'opus'))
        self.assertEqual('', key('albert', None))


class ChatStreamViewTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('stream_view', password='x')
        self.client.force_login(self.user)

    def _events(self, response):
        body = b''.join(response.streaming_content).decode()
        return [json.loads(bloc[5:].strip()) for bloc in body.split('\n\n')
                if bloc.startswith('data:')]

    def test_the_stream_carries_the_steps_then_the_final_result(self):
        def fake_turn(user, message, **kwargs):
            kwargs['on_event']({'type': 'step', 'step': {'tool': 'x', 'result': {}}})
            kwargs['on_event']({'type': 'delta', 'text': 'Salut'})
            return {'success': True, 'response': 'Salut', 'model': 'm', 'tool_steps': []}
        with mock.patch('wama.common.services.assistant_engine.conversation_turn',
                        side_effect=fake_turn):
            response = self.client.post(reverse('ai_chat_stream'),
                                       data=json.dumps({'message': 'salut'}),
                                       content_type='application/json')
        self.assertEqual('text/event-stream', response['Content-Type'])
        events = self._events(response)
        self.assertEqual(['step', 'delta', 'done'], [e['type'] for e in events])
        self.assertEqual('Salut', events[-1]['result']['response'])

    def test_a_failing_turn_becomes_a_readable_event_not_a_trace(self):
        with mock.patch('wama.common.services.assistant_engine.conversation_turn',
                        side_effect=RuntimeError('moteur cassé')):
            response = self.client.post(reverse('ai_chat_stream'),
                                       data=json.dumps({'message': 'x'}),
                                       content_type='application/json')
        events = self._events(response)
        self.assertEqual('error', events[-1]['type'])
        self.assertIn('moteur cassé', events[-1]['error'])

    def test_the_guards_are_the_same_as_the_blocking_turn(self):
        self.assertEqual(400, self.client.post(reverse('ai_chat_stream'),
                                               data=json.dumps({'message': '  '}),
                                               content_type='application/json').status_code)
        self.client.logout()
        # Depuis le 2026-10-13 l'assistant est un outil de la politique d'accès : le visiteur est
        # arrêté AVANT la vue, par la garde commune, qui lui dit de se connecter (403 +
        # `login_required`) — le même refus que pour toute app non publique.
        refused = self.client.post(reverse('ai_chat_stream'), data=json.dumps({'message': 'x'}),
                                   content_type='application/json')
        self.assertEqual(403, refused.status_code)
        self.assertTrue(refused.json()['login_required'])


class HomeUsesTheCommonBrickTest(TestCase):
    """L'accueil ne porte plus SON chat : il déclare celui de tout le monde."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('home_brick', password='x')
        self.client.force_login(self.user)

    def test_the_home_page_declares_the_common_chat_in_full_density(self):
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn('data-wama-chat', html)
        self.assertIn('data-density="full"', html)
        self.assertIn('data-stream-url="' + reverse('ai_chat_stream') + '"', html)
        self.assertIn('wama-assistant-chat.js', html)

    def test_the_hand_written_chat_of_the_home_page_is_gone(self):
        """Contre-épreuve du portage : ces identifiants étaient ceux des ~280 lines retirées.
        Sans cette garde, laisser les deux rendus en place passerait inaperçu."""
        html = self.client.get(reverse('home')).content.decode()
        for gone in ('id="ai-chat-messages"', 'id="ai-chat-form"', 'id="ai-chat-input"',
                        'id="ai-chat-submit"'):
            self.assertNotIn(gone, html, gone)

    def test_the_declared_greeting_and_waiting_word_are_still_served(self):
        """Ils VARIENT selon l'état de connexion et sont déclarés côté serveur : le portage ne
        doit pas les avoir figés dans du JavaScript."""
        from wama.common.utils.assistant_skills import greeting
        html = self.client.get(reverse('home')).content.decode()
        self.assertIn('data-assistant-greeting', html)
        self.assertIn(str(greeting(self.user)['attente_apres_ms']), html)


class CloudRateLimitTest(SimpleTestCase):
    """Une limite de débit (HTTP 429) d'un fournisseur LLM ATTEND puis recommence (2026-10-10).

    Mesuré au rejeu du fil web n° 37 : Albert accorde 10 requêtes par minute et par clé, un tour
    d'assistant à huit outils en fait neuf — le 429 finissait le tour par son message brut.
    """

    class RateLimitError(Exception):
        status_code = 429

        def __init__(self):
            super().__init__('10 requests per minute exceeded')
            self.response = mock.Mock(headers={'retry-after': '3'})

    def _llm(self, outcomes):
        import sys
        from wama.common.utils import llm_utils
        outcomes = iter(outcomes)

        def completion(**kwargs):
            outcome = next(outcomes)
            if isinstance(outcome, Exception):
                raise outcome
            return mock.Mock(choices=[mock.Mock(message=mock.Mock(content=outcome))])
        with mock.patch.dict(sys.modules, {'litellm': mock.Mock(completion=completion)}), \
                mock.patch('time.sleep') as sleep:
            result = llm_utils.llm_chat([{'role': 'user', 'content': 'x'}], model='m',
                                        provider='anthropic', api_key='k')
        return result, sleep

    def test_the_call_waits_what_the_provider_asks_then_answers(self):
        (text, error), sleep = self._llm([self.RateLimitError(), 'Bonjour'])
        self.assertEqual(('Bonjour', None), (text, error))
        sleep.assert_called_once_with(3.0)

    def test_the_wait_is_capped_and_a_lasting_refusal_is_said(self):
        from wama.common.utils import llm_utils
        refusals = [self.RateLimitError() for _ in range(llm_utils.RATE_LIMIT_RETRIES + 1)]
        (text, error), sleep = self._llm(refusals)
        self.assertIsNone(text)
        self.assertIn('10 requests per minute', error)
        self.assertEqual(llm_utils.RATE_LIMIT_RETRIES, sleep.call_count)

    def test_another_error_is_not_retried(self):
        """Contre-épreuve : seule la limite de débit attend."""
        (text, error), sleep = self._llm([ValueError('clé refusée')])
        # Le message du fournisseur reste CITÉ, dans une phrase qui dit qui et que faire
        # (`llm_utils.provider_error_text`, 2026-10-30).
        self.assertIsNone(text)
        self.assertIn('« clé refusée »', error)
        sleep.assert_not_called()


class NativeToolCallTest(SimpleTestCase):
    """Les outils DÉCLARÉS au fournisseur (`tools=`, 2026-10-11) : gpt-oss (Albert) appelle par un
    canal à part ; non déclarés, l'appel arrivait sans nom dans le raisonnement (réponse vide ~2
    fois sur 3). L'appel natif revient dans la forme texte que la boucle lit déjà."""

    TOOLS = [{'type': 'function', 'function': {'name': 'get_install_options',
                                               'parameters': {'type': 'object'}}}]

    @staticmethod
    def _function(name, arguments):
        fn = mock.Mock(arguments=arguments)
        fn.name = name                  # `Mock(name=…)` nommerait le double, pas l'attribut
        return fn

    def _call(self, name, arguments):
        return mock.Mock(function=self._function(name, arguments))

    def _chat(self, completion, **kwargs):
        import sys
        from wama.common.utils import llm_utils
        with mock.patch.dict(sys.modules, {'litellm': mock.Mock(completion=completion)}):
            return llm_utils.llm_chat([{'role': 'user', 'content': 'x'}], model='m',
                                      provider='anthropic', api_key='k', **kwargs)

    def test_a_named_call_comes_back_as_the_loop_reads_it(self):
        sent = {}

        def completion(**kwargs):
            sent.update(kwargs)
            call = self._call('get_install_options', '{"model_key": "proposed:hf:a/b"}')
            return mock.Mock(choices=[mock.Mock(message=mock.Mock(content='', tool_calls=[call]))])
        text, error = self._chat(completion, tools=self.TOOLS)
        self.assertIsNone(error)
        self.assertEqual({'tool': 'get_install_options', 'args': {'model_key': 'proposed:hf:a/b'}},
                         assistant_engine._parse_tool_call(text))
        self.assertEqual(self.TOOLS, sent['tools'])

    def test_a_streamed_call_is_reassembled_and_never_shown(self):
        shown = []
        parts = [mock.Mock(index=0, function=self._function('get_install_options', '{"model_key": ')),
                 mock.Mock(index=0, function=self._function(None, '"k"}'))]
        chunks = [mock.Mock(choices=[mock.Mock(delta=mock.Mock(content=None, tool_calls=[p]))])
                  for p in parts]
        text, _ = self._chat(lambda **kw: iter(chunks), tools=self.TOOLS, on_delta=shown.append)
        self.assertEqual({'tool': 'get_install_options', 'args': {'model_key': 'k'}},
                         json.loads(text))
        self.assertEqual([], shown)

    def test_without_tools_nothing_is_sent_and_text_is_unchanged(self):
        """Contre-épreuve : un appelant qui ne déclare rien garde l'appel d'avant."""
        sent = {}

        def completion(**kwargs):
            sent.update(kwargs)
            return mock.Mock(choices=[mock.Mock(message=mock.Mock(content='Bonjour'))])
        self.assertEqual(('Bonjour', None), self._chat(completion))
        self.assertNotIn('tools', sent)

    def test_only_a_source_that_states_it_receives_the_tools(self):
        user = mock.Mock(pk=1, is_authenticated=True)
        with mock.patch('wama.tool_api.callable_tools', return_value=['get_install_options']):
            specs = assistant_engine._native_tool_specs(user, 'albert',
                                                        [{'name': 'dev_x', 'args': ['action']}])
            self.assertEqual(['get_install_options', 'dev_x'],
                             [s['function']['name'] for s in specs])
            # OpenRouter ne déclare aucun modèle ; ILaaS en déclare cinq depuis le 2026-10-26, pas
            # le saturé qu'on n'a pas pu mesurer.
            self.assertIsNone(assistant_engine._native_tool_specs(user, 'openrouter', []))
            self.assertIsNone(assistant_engine._native_tool_specs(user, 'ilaas', [],
                                                                  'mistral-medium-latest'))
            self.assertTrue(assistant_engine._native_tool_specs(user, 'ilaas', [], 'mistral-small-4-119b'))
            self.assertIsNone(assistant_engine._native_tool_specs(user, 'wama-dev-ai', []))
            self.assertIsNone(assistant_engine._native_tool_specs(None, 'albert', []))

    def test_only_a_measured_model_of_the_source_receives_the_tools(self):
        """PAR MODÈLE (2026-10-11, le soir) : déclarés à toute la source Albert, les outils natifs
        ont rendu deepseek-v4-flash et gemma-4-31b muets — 0 appel sur 3 chacun, contre 3 sur 3
        par la liste du prompt. Seul gpt-oss, mesuré, les reçoit.
        Remesuré le 2026-12-14 sur les versions entrées au catalogue d'Albert le 2026-12-01,
        aller-retour complet : deepseek-v4-flash-0731 et gemma-4-31b-it 3/3, déclarés ;
        ministral-3-8b 2/3, non déclaré — c'est lui qui garde la liste du prompt.
        2026-12-25 : gemma, aussi sûr par l'index seul (`tools_from_index`), ne reçoit plus rien à côté."""
        user = mock.Mock(pk=1, is_authenticated=True)
        with mock.patch('wama.tool_api.callable_tools', return_value=['list_user_files']):
            for model in ('gpt-oss-120b', 'deepseek-v4-flash-0731'):
                self.assertTrue(assistant_engine._native_tool_specs(user, 'albert', [], model),
                                model)
            self.assertIsNone(assistant_engine._native_tool_specs(
                user, 'albert', [], 'ministral-3-8b-instruct-2512'))


#: Le strict nécessaire du DOM et du flux pour rendre une bulle et lire un tour SSE (V8).
FAKE_BROWSER = r"""
var window = this;
function element() {
  return { children: [], className: '', textContent: '', innerHTML: '', style: {},
           appendChild: function (c) { this.children.push(c); c.parentNode = this; return c; },
           insertBefore: function (c, before) {
             var at = this.children.indexOf(before);
             this.children.splice(at < 0 ? this.children.length : at, 0, c); return c; },
           replaceChild: function (c, old) { this.children[this.children.indexOf(old)] = c; return old; },
           addEventListener: function () {}, setAttribute: function () {},
           querySelector: function (selector) {
             var name = selector.replace('.', '');
             for (var i = 0; i < this.children.length; i++) {
               var child = this.children[i];
               if ((' ' + child.className + ' ').indexOf(' ' + name + ' ') !== -1) return child;
               var found = child.querySelector && child.querySelector(selector);
               if (found) return found;
             }
             return null;
           } };
}
var document = { readyState: 'complete', querySelectorAll: function () { return []; },
                 querySelector: function () { return null; },   // l'onglet montré (`turnBody`)
                 cookie: '', createElement: element };
function ReadableStream() {}
function TextDecoder() {}
TextDecoder.prototype.decode = function (value) { return value || ''; };
function sse(events) {
  var chunks = events.map(function (e) { return 'data: ' + JSON.stringify(e) + '\n\n'; });
  return { ok: true, headers: { get: function () { return 'text/event-stream'; } },
           body: { getReader: function () { return { read: function () {
             return Promise.resolve(chunks.length ? { done: false, value: chunks.shift() }
                                                  : { done: true });
           } }; } } };
}
"""


class ApprovalButtonsTest(SimpleTestCase):
    """Le chantier 2 (2026-12-01) : les actions GARDÉES (`approval`) se confirment ou s'annulent par
    deux boutons sous la réponse, qui envoient « oui » ou « non » avec le JETON de ce qu'ils montrent
    — dans les deux transports ; sans action gardée, aucun bouton. V8, fichier SERVI."""

    APPROVAL = "approval: {token: 'jeton7', actions: ['Supprimer la card — pk : 7']}"

    def _chat(self):
        ctx = ModelLabelTest._chat(self, 'compact')
        ctx.eval("var sent = []; chat.send = function (relay) { sent.push(relay); };"
                 "chat.applyActions = function () {};"
                 "var makeElement = document.createElement;"
                 "document.createElement = function (tag) { var e = makeElement(tag);"
                 "  e.addEventListener = function (name, fn) { e.click = fn; };"
                 "  e.querySelectorAll = function () { return e.children; }; return e; };"
                 "var boxes = function () { return chat.feed.children.filter(function (c) {"
                 "  return (c.className || '').indexOf('wama-assistant-approval') !== -1; }); };")
        return ctx

    def _answer(self, ctx, transport, extra):
        if transport == 'blocking':
            ctx.eval("fetch = function () { return Promise.resolve({ json: function () {"
                     "  return Promise.resolve({success: true, response: 'Je supprime ?', " + extra
                     + "}); } }); }; chat.sendBlocking('x', null);")
        else:
            ctx.eval("fetch = function () { return Promise.resolve(sse(["
                     "  {type: 'done', result: {success: true, response: 'Je supprime ?', " + extra
                     + "}}])); }; chat.sendStreaming('x', null);")

    def test_the_buttons_send_yes_or_no_with_the_token_of_what_they_show(self):
        for transport in ('blocking', 'streaming'):
            ctx = self._chat()
            self._answer(ctx, transport, self.APPROVAL)
            with self.subTest(transport=transport):
                self.assertEqual(1, ctx.eval('boxes().length'))
                self.assertEqual('Confirmer|Annuler', ctx.eval(
                    "boxes()[0].children.map(function (c) { return c.textContent; }).join('|')"))
                ctx.eval("boxes()[0].children.forEach(function (b) { b.click(); });")
                self.assertEqual('oui/jeton7|non/jeton7', ctx.eval(
                    "sent.map(function (r) { return r.message + '/' + r.approval; }).join('|')"))

    def test_the_token_travels_in_the_body_and_a_new_message_closes_the_buttons(self):
        ctx = self._chat()
        self._answer(ctx, 'blocking', self.APPROVAL)
        ctx.eval("var shown = boxes()[0]; chat.closeApproval();")
        self.assertTrue(ctx.eval("shown.children.every(function (b) { return b.disabled; })"))
        for transport in ('sendBlocking', 'sendStreaming'):
            ctx.eval("var body; fetch = function (url, o) { body = JSON.parse(o.body);"
                     "  return new Promise(function () {}); }; chat.lastApproval = 'jeton7';"
                     f"chat.{transport}('oui', null);")
            self.assertEqual('jeton7', ctx.eval('body.approval'), transport)

    def test_a_reloaded_page_offers_the_buttons_again_and_marks_a_held_step(self):
        ctx = self._chat()
        ctx.eval("delete chat.toolSteps;")                  # la vraie, pas celle du faux
        ctx.eval("chat.render([{type: 'assistant', content: 'Je supprime ?'},"
                 " {type: 'approval', token: 'jeton7', actions: ['x']}]);")
        self.assertEqual(1, ctx.eval('boxes().length'))
        marks = ctx.eval(
            "chat.toolSteps([{tool: 'a', ok: true, result: {awaiting_user_approval: true}},"
            " {tool: 'b', ok: false, result: {done: false, reason: 'non'}}, {tool: 'c', ok: true,"
            " result: {}}]).children.map(function (c) { return c.textContent.split(' ').pop(); }).join('|')")
        self.assertEqual('⏳|❌|✅', marks)

    def test_no_held_action_no_button(self):
        ctx = self._chat()
        self._answer(ctx, 'blocking', "tool_steps: [{tool: 'list_my_items', result: {items: []}}]")
        self.assertEqual(0, ctx.eval('boxes().length'))


class DiscussionMenuTest(SimpleTestCase):
    """Le menu des discussions (2026-12-04), à l'écran : un message dit où il est écrit, la page ne
    change que pour un geste qui la concerne, et un tour qui court encore se remontre. V8, fichier
    SERVI."""

    def _chat(self):
        ctx = ModelLabelTest._chat(self, 'compact')
        ctx.eval("chat.cfg.threadsUrl = '/threads/'; chat.cfg.threadUrl = '/thread/';"
                 "chat.threadKey = 'k1'; chat.threadTitle = 'Un'; chat.turn = Promise.resolve();"
                 "chat.input = { focus: function () {}, value: '' }; chat.stopAllJobs = function () {};"
                 "chat.showGreeting = function () {}; chat.dropGreeting = function () {};"
                 "Object.defineProperty(chat.feed, 'innerHTML', { set: function () { chat.feed.children.length = 0; } });"
                 "var aborted = 0, timers = [], asked = [], answer = {};"
                 "chat.abort = function () { aborted++; };"
                 "chat.startWaiting = function () { chat.waitingEl = 1; };"
                 "chat.stopWaiting = function () { chat.waitingEl = null; };"
                 "setTimeout = function (fn) { timers.push(fn); };"
                 "fetch = function (url, o) { asked.push([url, o && o.body ? JSON.parse(o.body) : null]);"
                 "  return Promise.resolve({ ok: true, json: function () { return Promise.resolve(answer); } }); };"
                 "var said = function () { return chat.feed.children.map(function (c) {"
                 "  return c.children[0] && (c.children[0].textContent || c.children[0].innerHTML); }).join('|'); };")
        return ctx

    def _read(self, ctx, expression):
        return json.loads(ctx.eval(f'JSON.stringify({expression})'))

    def test_every_message_names_the_discussion_it_is_written_in(self):
        for transport in ('sendBlocking', 'sendStreaming'):
            ctx = self._chat()
            ctx.eval(f"fetch = function (u, o) {{ asked.push(JSON.parse(o.body)); return new Promise(function () {{}}); }};"
                     f"chat.{transport}('x', null);")
            self.assertEqual('k1', ctx.eval('asked[0].thread'), transport)

    def test_only_a_gesture_on_the_page_s_discussion_changes_the_page(self):
        ctx = self._chat()
        ctx.eval("answer = {thread: 'k2', title: 'Deux', entries: [{type: 'user', content: 'bonjour'}]};"
                 "chat.threadAction({action: 'delete', thread: 'k9'});"
                 "chat.threadAction({action: 'rename', thread: 'k9', title: 'Neuf'});")
        self.assertEqual(['k1', 'Un', ''], self._read(ctx, '[chat.threadKey, chat.threadTitle, said()]'))
        ctx.eval("chat.threadAction({action: 'rename', thread: 'k1', title: 'Premier'});")
        self.assertEqual(['k1', 'Premier', ''], self._read(ctx, '[chat.threadKey, chat.threadTitle, said()]'))
        ctx.eval("chat.threadAction({action: 'open', thread: 'k2'});")
        self.assertEqual(['k2', 'Deux', 'bonjour'], self._read(ctx, '[chat.threadKey, chat.threadTitle, said()]'))
        self.assertEqual(0, ctx.eval('aborted'))

    def test_leaving_in_the_middle_of_a_reply_stops_listening_without_losing_it(self):
        ctx = self._chat()
        ctx.eval("chat.isBusy = function () { return true; }; answer = {thread: 'k2', entries: []};"
                 "chat.threadAction({action: 'new'});")
        self.assertEqual([1, 'k2'], self._read(ctx, '[aborted, chat.threadKey]'))

    def test_a_running_turn_shows_its_question_and_waits_for_the_answer(self):
        ctx = self._chat()
        ctx.eval("chat.render([{type: 'running', content: 'longue question'}]);")
        self.assertEqual(['longue question', 1, 1], self._read(ctx, '[said(), chat.waitingEl, timers.length]'))
        ctx.eval("answer = {thread: 'k1', title: 'Un', entries: [{type: 'running', content: 'longue question'}]};"
                 "timers.shift()();")
        self.assertEqual([1, 1], self._read(ctx, '[chat.waitingEl, timers.length]'), 'il court encore')
        ctx.eval("answer = {thread: 'k1', title: 'Un', entries: [{type: 'user', content: 'longue question'},"
                 " {type: 'assistant', content: 'voilà'}]}; timers.shift()();")
        self.assertEqual(['longue question|<p>voilà</p>', None, 0],
                         self._read(ctx, '[said(), chat.waitingEl, timers.length]'))

    def _sent(self, served, *, storage='{}'):
        """A chat whose server serves `served`, with a tab storage and a caret at the edge of its text."""
        ctx = self._chat()
        ctx.eval("var kept = %s; var sessionStorage = { getItem: function (k) { return kept[k] || null; },"
                 " setItem: function (k, v) { kept[k] = v; }, removeItem: function (k) { delete kept[k]; } };"
                 "chat.cfg.account = '7'; chat.deposits = []; chat.renderDeposits = chat.autoGrow = function () {};"
                 "chat.input.setSelectionRange = function (a, b) { this.selectionStart = a; this.selectionEnd = b; };"
                 "var edge = true; chat.caretAtEdge = function () { return edge; };"
                 "answer = {thread: 'k1', sent: %s};"
                 "function press(step) { return chat.recallSent(step); }"
                 "function put(text) { chat.input.value = text; chat.input.setSelectionRange(text.length, text.length); }"
                 "put('');" % (storage, json.dumps(served)))
        return ctx

    def test_the_arrows_walk_the_messages_sent_and_give_the_draft_back(self):
        """2026-12-26 (Fabien : « comme dans claude ») : ↑ goes back, ↓ comes down to the draft; what was
        typed filters; the attached files come back with their message; a caret inside the text moves."""
        ctx = self._sent([{'text': 'Ajoute un sapin', 'files': [], 'at': 1},
                          {'text': 'Décris', 'files': ['users/7/a.png'], 'at': 2},
                          {'text': 'Ajoute un lutin', 'files': [], 'at': 3}])
        walked = []
        for step in (-1, -1, -1, -1, 1, 1, 1):
            self.assertTrue(ctx.eval(f'press({step})'))
            walked.append(ctx.eval('chat.input.value'))
        self.assertEqual(['Ajoute un lutin', 'Décris', 'Ajoute un sapin', 'Ajoute un sapin', 'Décris',
                          'Ajoute un lutin', ''], walked)
        self.assertFalse(ctx.eval('press(1)'), 'nothing below the draft: the arrow stays the caret’s')
        self.assertEqual(1, ctx.eval('asked.length'), 'asked once')
        ctx.eval("press(-1); press(-1);")
        self.assertEqual('users/7/a.png', ctx.eval('chat.deposits[0].path'))
        ctx.eval("put('ajoute'); press(-1); press(-1);")
        self.assertEqual('Ajoute un sapin', ctx.eval('chat.input.value'), 'only what begins this way')
        ctx.eval("press(1); press(1);")
        self.assertEqual('ajoute', ctx.eval('chat.input.value'))
        ctx.eval("put('rien de tel'); press(-1);")
        self.assertEqual('Ajoute un lutin', ctx.eval('chat.input.value'), 'nothing begins this way: all')
        ctx.eval("put('première\\nseconde'); edge = false;")
        self.assertFalse(ctx.eval('press(-1)'), 'inside a text, the arrow moves the caret')

    def test_a_message_that_failed_is_recalled_in_its_own_discussion_and_account_only(self):
        """The server only keeps a finished turn: what this tab sent and got no answer for is kept here,
        under the account and the discussion, until the server serves it."""
        ctx = self._sent([{'text': 'ancien', 'files': [], 'at': 1}])
        ctx.eval("fetch = function (url) { return url.indexOf('sent=1') < 0 ? Promise.reject(new Error('coupé'))"
                 "  : Promise.resolve({ ok: true, json: function () { return Promise.resolve(answer); } }); };"
                 "chat.busy = chat.closeApproval = chat.tellTurnFollowUps = function () {};"
                 "chat.cfg.streamUrl = ''; put('perdu ?'); chat.send();")
        self.assertEqual(['', ['wama.assistant.sent:7:k1']], self._read(ctx, '[chat.input.value, Object.keys(kept)]'))
        ctx.eval("press(-1);")
        self.assertEqual('perdu ?', ctx.eval('chat.input.value'))
        ctx.eval("press(-1);")
        self.assertEqual('ancien', ctx.eval('chat.input.value'))
        ctx.eval("answer = {thread: 'k2', sent: []}; chat.takeThread({thread: 'k2'}); put(''); press(-1);")
        self.assertEqual('', ctx.eval('chat.input.value'), 'not in another discussion')
        ctx.eval("chat.cfg.account = '8'; chat.takeThread({thread: 'k1'}); press(-1);")
        self.assertEqual('', ctx.eval('chat.input.value'), 'nor for another account of the same tab')
        # Once the server has it, the tab lets it go; a deleted discussion forgets.
        ctx.eval("chat.cfg.account = '7'; answer = {sent: [{text: 'perdu ?', files: [], at: Date.now()}]};"
                 "chat.takeThread({thread: 'k1'}); press(-1); press(-1);")
        self.assertEqual(['perdu ?', '[]'], self._read(ctx, "[chat.input.value, kept['wama.assistant.sent:7:k1']]"))
        # A slow server: after a moment, what this tab kept; the list of the server completes the walk.
        ctx.eval("var late, whole = {ok: true, json: function () { return Promise.resolve("
                 "  {sent: [{text: 'plus ancien', files: [], at: 2}]}); }};"
                 "fetch = function () { return new Promise(function (ok) { late = ok; }); };"
                 "kept['wama.assistant.sent:7:k1'] = JSON.stringify([{text: 'gardé', files: [], at: 5}]);"
                 "chat.takeThread({thread: 'k1'}); put(''); timers.length = 0; press(-1);")
        self.assertEqual('', ctx.eval('chat.input.value'))
        ctx.eval('timers.shift()();')
        self.assertEqual('gardé', ctx.eval('chat.input.value'))
        ctx.eval('late(whole);')
        ctx.eval('timers.length = 0; press(-1);')
        self.assertEqual('plus ancien', ctx.eval('chat.input.value'))
        ctx.eval("fetch = function () { return Promise.resolve({ ok: true, json: function () {"
                 " return Promise.resolve(answer); } }); }; put('');")
        # Sent before the discussion was known (server down when the panel asked for it): given to the one
        # the server names. The same discussion read again does not cut a walk in progress.
        ctx.eval("chat.threadKey = null; put('très tôt'); chat.send(); answer = {sent: []};"
                 "chat.takeThread({thread: 'k3'}); press(-1);")
        self.assertEqual(['très tôt', True, None], self._read(
            ctx, "[chat.input.value, 'wama.assistant.sent:7:k3' in kept, kept['wama.assistant.sent:7:?'] || null]"))
        ctx.eval("chat.takeThread({thread: 'k3'}); press(1);")
        self.assertEqual('', ctx.eval('chat.input.value'), 'down to the draft')
        # Discussion still unknown: the server is asked for the OPEN one (no key; an empty key names the
        # first one). What no discussion received follows to the next one shown, the one chosen included.
        ctx.eval("fetch = function () { return Promise.reject(new Error('coupé')); };"
                 "chat.threadKey = null; chat.sent = null; put('avant'); chat.send();")
        ctx.eval("put(''); var urls = []; fetch = function (url, o) { urls.push(url); var d = {thread: o && o.method ? 'k9' : 'k8', sent: [],"
                 " entries: []}; return Promise.resolve({ ok: true, json: function () {"
                 " return Promise.resolve(d); } }); }; press(-1);")
        self.assertEqual(['avant', False], self._read(ctx, "[chat.input.value, urls[0].indexOf('thread=') > 0]"))
        ctx.eval("chat.threadAction({action: 'new'});")
        self.assertEqual(['k9', 'avant'], self._read(
            ctx, "[chat.threadKey, JSON.parse(kept['wama.assistant.sent:7:k9'])[0].text]"))
        # What the server DID receive is in the discussion that was open: never offered in another.
        ctx.eval("chat.threadKey = null; chat.sendBlocking = function () { return Promise.resolve(); };"
                 "chat.nameThread = function () {}; put('reçu'); chat.send();")
        self.assertEqual('[]', ctx.eval("kept['wama.assistant.sent:7:?']"))
        # The page that already carries its discussion (home) offers it as well.
        ctx.eval("kept['wama.assistant.sent:7:?'] = JSON.stringify([{text: 'du volet', files: [], at: 6}]);"
                 "document.getElementById = function () { return null; };"
                 "chat.threadKey = 'k7'; chat.cfg.threadEl = 'el'; chat.loadThread(); chat.cfg.threadEl = '';")
        self.assertIn('du volet', ctx.eval("kept['wama.assistant.sent:7:k7']"))
        # Pressed while the panel is still asking which discussion is open: served once it is known.
        ctx.eval("var opened; fetch = function (url) { return url.indexOf('sent=1') < 0"
                 " ? new Promise(function (ok) { opened = ok; })"
                 " : Promise.resolve({ ok: true, json: function () { return Promise.resolve({thread: 'k6',"
                 " sent: [{text: 'du fil', files: [], at: 1}]}); } }); };"
                 "chat.threadKey = null; chat.sent = null; put(''); chat.loadThread(); press(-1);"
                 "opened({ ok: true, json: function () { return Promise.resolve({thread: 'k6', entries: []}); } });")
        self.assertEqual(['k6', 'du fil'], self._read(ctx, '[chat.threadKey, chat.input.value]'))
        # Another discussion shown while the server is waited for: the press was not for it.
        ctx.eval("fetch = function () { return new Promise(function () {}); }; timers.length = 0;"
                 "kept['wama.assistant.sent:7:k3'] = JSON.stringify([{text: 'de k3', files: [], at: 5}]);"
                 "chat.takeThread({thread: 'k3'}); put(''); press(-1); chat.takeThread({thread: 'k2'}); timers.shift()();")
        self.assertEqual('', ctx.eval('chat.input.value'))
        # What is typed while the server is waited for stays; two quick presses walk two messages.
        ctx.eval("var serve = []; fetch = function () { return new Promise(function (ok) { serve.push(function () {"
                 " ok({ ok: true, json: function () { return Promise.resolve({sent: [{text: 'un', files: [], at: 1},"
                 " {text: 'deux', files: [], at: 2}]}); } }); }); }); };"
                 "delete kept['wama.assistant.sent:7:k3']; chat.takeThread({thread: 'k3'});"
                 "put(''); press(-1); put('je tape'); serve.shift()();")
        self.assertEqual('je tape', ctx.eval('chat.input.value'))
        ctx.eval("chat.sent = null; put(''); press(-1); press(-1); serve.forEach(function (go) { go(); });")
        self.assertEqual('un', ctx.eval('chat.input.value'))
        ctx.eval("kept['wama.assistant.sent:7:k3'] = JSON.stringify([{text: 'très tôt', files: [], at: 5}]);")
        # « Effacer » while the server is down: the discussion comes back, and what was sent in it too.
        ctx.eval("chat.cfg.clearUrl = '/clear/'; fetch = function () { return Promise.reject(new Error('coupé')); };"
                 "chat.stopAllJobs = chat.setStatus = chat.paintThread = function () {}; chat.clear();")
        self.assertIn('très tôt', ctx.eval("kept['wama.assistant.sent:7:k3']"))
        ctx.eval("chat.forgetSent('k1');")
        self.assertEqual([], self._read(ctx, 'Object.keys(kept).filter(function (k) { return /:7:k1$/.test(k); })'))

    def test_a_running_turn_says_what_it_does_while_the_page_waits(self):
        """2026-12-25 : the waiting word of a followed turn is what the turn SAYS it does (`doing`),
        read again at each pass — a council ran up to 14 minutes behind a bare spinner."""
        ctx = self._chat()
        ctx.eval("var word = { textContent: '' }; clearTimeout = clearInterval = function () {};"
                 "chat.startWaiting = function () { chat.waitingEl = { querySelector: function () { return word; } }; };"
                 "chat.render([{type: 'running', content: 'q', doing: 'depuis 2 min — Avis 1/5 reçu.'}]);")
        self.assertEqual('depuis 2 min — Avis 1/5 reçu.', ctx.eval('word.textContent'))
        ctx.eval("answer = {thread: 'k1', entries: [{type: 'running', content: 'q', doing: 'depuis 3 min — Avis 4/5 reçu.'}]};"
                 "timers.shift()();")
        self.assertEqual('depuis 3 min — Avis 4/5 reçu.', ctx.eval('word.textContent'))

    def test_a_page_reopened_during_a_turn_shows_what_it_already_said(self):
        """2026-12-26 : the first message of the assistant stayed in the page that was left. Shown above
        the waiting line, completed at each pass (never repeated), then replaced by the thread."""
        ctx = self._chat()
        ctx.eval("chat.toolSteps = function (steps) { var d = element(), t = element();"
                 "  t.textContent = steps.map(function (s) { return s.tool; }).join('+'); d.appendChild(t); return d; };"
                 "chat.startWaiting = function () { var w = element(), t = element(); t.textContent = '...';"
                 "  w.appendChild(t); chat.waitingEl = w; chat.feed.appendChild(w); };"
                 "chat.stopWaiting = function () { var i = chat.feed.children.indexOf(chat.waitingEl);"
                 "  if (i >= 0) chat.feed.children.splice(i, 1); chat.waitingEl = null; };"
                 "chat.showProgress = function () {};"
                 "var turn = function (said, tools) { return {type: 'running', content: 'q', doing: '', said: said,"
                 "  steps: tools.map(function (t) { return {tool: t}; })}; };"
                 "chat.render([turn('Je regarde', ['a'])]);")
        self.assertEqual('q|a|<p>Je regarde</p>|...', ctx.eval('said()'))
        ctx.eval("answer = {thread: 'k1', entries: [turn('Je regarde vos photos', ['a', 'b'])]}; timers.shift()();")
        self.assertEqual('q|a|b|<p>Je regarde vos photos</p>|...', ctx.eval('said()'))
        ctx.eval("answer = {thread: 'k1', entries: [{type: 'user', content: 'q'},"
                 " {type: 'assistant', content: 'fini'}]}; timers.shift()();")
        self.assertEqual('q|<p>fini</p>', ctx.eval('said()'))
        # TWO turns ran, the one followed has ended : the thread is read whole — the text of the other
        # never lands under the question of the first (fresh review, 2026-12-26).
        ctx.eval("var other = function (said, id) { var t = turn(said, []); t.turn = id; t.content = 'q' + id;"
                 " return t; };"
                 "chat.render([other('texte B', 'B')]);"
                 "var held = chat.feed.children[1];"
                 "answer = {thread: 'k1', entries: [other('texte B', 'B')]}; timers.shift()();")
        self.assertTrue(ctx.eval('held === chat.feed.children[1]'), 'nothing new said : the bubble stays')
        ctx.eval("answer = {thread: 'k1', entries: [{type: 'user', content: 'qB'},"
                 " {type: 'assistant', content: 'fini B'}, other('texte A', 'A')]}; timers.shift()();")
        self.assertEqual('qB|<p>fini B</p>|qA|<p>texte A</p>|...', ctx.eval('said()'))
        ctx.eval("answer = {thread: 'k1', entries: [{type: 'user', content: 'q'},"
                 " {type: 'assistant', content: 'fini'}]}; timers.shift()();")
        # Taken over on THIS page : the text is already on screen, only the waiting is added.
        ctx.eval("chat.followRunning(turn('Je regarde', ['a']), true);")
        self.assertEqual('q|<p>fini</p>|...', ctx.eval('said()'))

    def test_a_turn_taken_over_by_a_new_message_is_followed_to_its_answer(self):
        """The server finishes the turn a new message took over, and writes it to the thread
        (`WAMA_LLM`, the rule of the voice) — its answer only showed at the next reload (« Je n'ai
        rien reçu »). Once the new turn ends, the page follows the earlier one WITHOUT repeating
        its question, then reads the discussion again as the thread keeps it."""
        ctx = self._chat()
        ctx.eval("chat.followRunning({content: 'première', doing: ''}, true);")
        self.assertEqual(['', 1, 1], self._read(ctx, '[said(), chat.waitingEl, timers.length]'),
                         'the question is already on screen')
        ctx.eval("answer = {thread: 'k1', title: 'Un', entries: [{type: 'user', content: 'seconde'},"
                 " {type: 'assistant', content: 'b'}, {type: 'user', content: 'première'},"
                 " {type: 'assistant', content: 'a'}]}; timers.shift()();")
        self.assertEqual(['seconde|<p>b</p>|première|<p>a</p>', None],
                         self._read(ctx, '[said(), chat.waitingEl]'))
        # It had ALREADY ended when the new turn finished : no spinner, the thread is read once.
        ctx.eval("chat.followRunning(null, true);")
        self.assertEqual([None, 1], self._read(ctx, '[chat.waitingEl, timers.length]'))

    def test_taking_the_floor_back_stops_the_waiting(self):
        ctx = self._chat()
        ctx.eval("chat.render([{type: 'running', content: 'q'}]); chat.stopRunning(); timers.shift()();")
        self.assertEqual([None, []], self._read(ctx, '[chat.waitingEl, asked]'))

    def test_the_assistant_s_own_change_waits_for_its_answer(self):
        ctx = self._chat()
        ctx.eval("chat.applyActions([{tool: 'manage_my_discussion', result: {action: 'discussion', thread: 'k7'}}]);")
        self.assertEqual(['k1', []], self._read(ctx, '[chat.threadKey, asked]'))
        ctx.eval("answer = {thread: 'k7', title: 'Sept', entries: []}; var spoken;"
                 "chat.spoken = new Promise(function (r) { spoken = r; }); chat.followPendingThread();")
        self.assertEqual([0, []], self._read(ctx, '[timers.length, asked]'), 'la réponse se dit encore')
        ctx.eval("spoken(true);")
        ctx.eval("timers.shift()();")
        self.assertEqual(['k7', '/thread/?thread=k7'], self._read(ctx, '[chat.threadKey, asked[0][0]]'))
        ctx.eval("asked = []; chat.followPendingThread();")
        self.assertEqual([0, []], self._read(ctx, '[timers.length, asked]'), 'une seule fois')

    def test_talking_again_cancels_the_change_the_assistant_asked_for(self):
        ctx = self._chat()
        ctx.eval("answer = {thread: 'k7', entries: []}; chat.pendingThread = 'k7'; chat.followPendingThread();")
        self.assertEqual(1, ctx.eval('timers.length'))
        ctx.eval("chat.pendingThread = null; timers.shift()();")          # ce que fait `send`
        self.assertEqual(['k1', []], self._read(ctx, '[chat.threadKey, asked]'))

    def test_sending_drops_what_the_previous_turn_asked_for(self):
        ctx = self._chat()
        ctx.eval("chat.deposits = []; chat.renderDeposits = chat.autoGrow = chat.closeApproval = function () {};"
                 "chat.busy = function () {}; chat.followPendingPage = function () {};"
                 "chat.root = element(); chat.pendingThread = 'k7'; chat.input.value = 'encore';"
                 "fetch = function () { return new Promise(function () {}); }; chat.send();")
        self.assertIsNone(self._read(ctx, 'chat.pendingThread'))

    def test_a_message_sent_before_the_discussion_is_known_waits_for_it(self):
        """2026-12-04 : le volet demande sa discussion au serveur ; envoyé avant la réponse, un message
        partait dans la PREMIÈRE discussion, puis la réponse l'effaçait de l'écran."""
        ctx = self._chat()
        ctx.eval("chat.threadKey = null; chat.deposits = []; chat.root = element(); chat.busy = function () {};"
                 "chat.renderDeposits = chat.autoGrow = chat.closeApproval = function () {};"
                 "var loaded; fetch = function (url, o) { asked.push(o && o.body ? JSON.parse(o.body) : url);"
                 "  return o && o.body ? new Promise(function () {}) : new Promise(function (r) { loaded = r; }); };"
                 "chat.loadThread(); chat.input.value = 'bonjour'; chat.send();")
        self.assertEqual(['/thread/'], self._read(ctx, 'asked'))
        ctx.eval("loaded({ ok: true, json: function () { return Promise.resolve("
                 "  {thread: 'k5', title: 'Cinq', entries: [{type: 'user', content: 'avant'}]}); } });")
        self.assertEqual(['k5', 'bonjour', 'avant|bonjour'],
                         self._read(ctx, '[asked[1].thread, asked[1].message, said()]'))

    def test_an_unknown_discussion_is_left_to_the_server(self):
        for transport in ('sendBlocking', 'sendStreaming'):
            ctx = self._chat()
            ctx.eval("chat.threadKey = null; fetch = function (u, o) { asked.push(JSON.parse(o.body));"
                     f"  return new Promise(function () {{}}); }}; chat.{transport}('x', null);")
            self.assertFalse(ctx.eval("'thread' in asked[0]"), transport)

    def test_a_refused_answer_is_not_an_empty_discussion(self):
        """Session expirée : le serveur répond 401 en JSON, sans discussion — le fil affiché et sa clé
        ne doivent pas s'effacer."""
        ctx = self._chat()
        ctx.eval("chat.render([{type: 'running', content: 'q'}]);"
                 "fetch = function () { return Promise.resolve({ ok: false, status: 401, json: function () {"
                 "  return Promise.resolve({error: 'Authentification requise'}); } }); };")
        for _ in range(14):
            ctx.eval("timers.shift()();")
            self.assertEqual(['k1', 'q', 1, 1], self._read(ctx, '[chat.threadKey, said(), chat.waitingEl, timers.length]'))
        ctx.eval("timers.shift()();")
        self.assertEqual(['q', None, 0], self._read(ctx, '[said(), chat.waitingEl, timers.length]'),
                         "l'attente a une fin")
        ctx.eval("chat.pendingThread = 'k7'; chat.followPendingThread();")
        ctx.eval("timers.shift()();")
        self.assertEqual(['k1', 'q'], self._read(ctx, '[chat.threadKey, said()]'))

    def test_the_assistant_s_renaming_shows_in_the_bar(self):
        ctx = self._chat()
        ctx.eval("chat.applyActions([{result: {action: 'rename', thread: 'k9', title: 'Neuf'}}]);")
        self.assertEqual('Un', ctx.eval('chat.threadTitle'))
        ctx.eval("chat.applyActions([{result: {action: 'rename', thread: 'k1', title: 'Premier'}}]);")
        self.assertEqual('Premier', ctx.eval('chat.threadTitle'))


class ModelLabelTest(SimpleTestCase):
    """Le MODÈLE qui a répondu s'écrit au pied de CHAQUE réponse (2026-10-30, Fabien : « il faut
    toujours indiquer le modèle utilisé ») — dans les deux densités, que la réponse arrive d'un bloc
    ou au fil du flux. Il n'était posé qu'à l'accueil (`full`) : au volet droit, seule la ligne
    d'état le disait, et le tour suivant l'écrasait. V8, fichier SERVI."""

    def _chat(self, density):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        from pathlib import Path

        from django.conf import settings
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-assistant-chat.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval(FAKE_BROWSER + source)
        ctx.eval("var chat = Object.create(WamaAssistantChat._Chat.prototype);"
                 "chat.full = %s; chat.feed = element(); chat.lastFiles = [];"
                 "chat.cfg = {chatUrl: '/chat/', streamUrl: '/stream/'};"
                 "chat.signal = function () {}; chat.stopWaiting = function () {};"
                 "chat.scrollToEnd = function () {}; chat.appendJobs = function () {};"
                 "chat.toolSteps = function () { return element(); };"
                 "chat.followPendingPage = function () {};"
                 "function label() { var m = chat.feed.querySelector('.wama-assistant-model');"
                 "  return m ? m.textContent : null; }" % ('true' if density == 'full' else 'false'))
        return ctx

    def test_a_reply_in_one_block_names_its_model_in_both_densities(self):
        for density in ('full', 'compact'):
            ctx = self._chat(density)
            ctx.eval("fetch = function () { return Promise.resolve({ json: function () {"
                     "  return Promise.resolve({success: true, response: 'Bonjour',"
                     "                          model: 'ilaas (qwen-3.8-27b)'}); } }); };"
                     "chat.sendBlocking('x', null);")
            self.assertEqual('ilaas (qwen-3.8-27b)', ctx.eval('label()'), density)

    def test_a_streamed_reply_names_its_model_in_both_densities(self):
        for density in ('full', 'compact'):
            ctx = self._chat(density)
            ctx.eval("fetch = function () { return Promise.resolve(sse(["
                     "  {type: 'delta', text: 'Bon'}, {type: 'step', step: {tool: 't'}},"
                     "  {type: 'delta', text: 'jour'},"
                     "  {type: 'done', result: {success: true, response: 'Bonjour',"
                     "                          model: 'albert (gemma-4-31b-it)'}}])); };"
                     "chat.sendStreaming('x', null);")
            self.assertEqual('albert (gemma-4-31b-it)', ctx.eval('label()'), density)

    def test_a_remote_reply_without_fragments_names_its_model_too(self):
        ctx = self._chat('compact')
        ctx.eval("fetch = function () { return Promise.resolve(sse(["
                 "  {type: 'done', result: {success: true, response: 'Bonjour',"
                 "                          model: 'ilaas (qwen-3.8-27b)'}}])); };"
                 "chat.sendStreaming('x', null);")
        self.assertEqual('ilaas (qwen-3.8-27b)', ctx.eval('label()'))

    def test_a_turn_carries_the_page_the_user_is_on(self):
        """2026-11-28 (`WAMA_HARNESS §9` S) : le corps d'un tour porte l'adresse de la page, par
        les deux transports ; sans adresse (ce faux navigateur n'en a pas), il ne porte rien."""
        ctx = self._chat('compact')
        ctx.eval("var sent = []; fetch = function (url, options) {"
                 "  sent.push(JSON.parse(options.body));"
                 "  return Promise.resolve({ json: function () {"
                 "    return Promise.resolve({success: true, response: 'ok'}); } }); };"
                 "chat.sendBlocking('x', null);")
        self.assertIs(True, ctx.eval("sent[0].page === undefined"))
        ctx.eval("window.location = {pathname: '/somewhere/', search: '?domain=a'};"
                 "chat.sendBlocking('y', null);"
                 "fetch = function (url, options) { sent.push(JSON.parse(options.body));"
                 "  return Promise.resolve(sse([{type: 'done', result: {success: true,"
                 "                               response: 'ok'}}])); };"
                 "chat.sendStreaming('z', null);")
        self.assertEqual(['/somewhere/?domain=a'] * 2, [ctx.eval('sent[1].page'), ctx.eval('sent[2].page')])

    def test_a_reply_without_a_model_gets_no_empty_label(self):
        ctx = self._chat('full')
        ctx.eval("chat.feed.appendChild(chat.bubble('Bonjour', 'assistant', ''));")
        self.assertIsNone(ctx.eval('label()'))
