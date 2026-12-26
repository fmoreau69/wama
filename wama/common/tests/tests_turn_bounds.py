"""
Les BORNES d'un tour de l'assistant — le socle des sous-agents (`WAMA_HARNESS §7.4` étape 1,
2026-10-29).

Un sous-agent est un tour de LA boucle (`run_assistant_turn`), pas une seconde boucle : il en
reçoit des bornes — outils permis, nombre d'itérations, échéance, profondeur. CE QUE CETTE GARDE
TIENT :
  1. sans bornes, le tour de l'utilisateur est celui d'avant (liste entière, relais de dev) ;
  2. un tour borné n'annonce QUE ses outils (prompt et déclaration native) et n'exécute rien
     d'autre — un outil hors bornes est refusé avant la porte `execute_tool` ;
  3. les itérations et l'échéance finissent la boucle par le dernier appel sans outil ;
  4. un sous-agent (profondeur ≥ 1) est en LECTURE SEULE par construction, et la profondeur est
     bornée dans le code ;
  5. la reprise d'un tour inventé (`_invented_turn`) garde les bornes.
"""
import inspect
import itertools
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from wama import tool_api
from wama.common.services import assistant_engine
from wama.common.services.assistant_engine import (
    _DEADLINE_PROMPT, _TOOL_LIMIT_PROMPT, MAX_AGENT_DEPTH, MAX_TOOL_ITERATIONS,
)


def _turn(calls=(), answer='Réponse.', **bounds):
    """Un tour local : le modèle appelle `calls` dans l'ordre, puis répond. Rend (résultat,
    messages vus à chaque appel du modèle, outils réellement exécutés)."""
    seen, executed = [], []

    def llm(messages, llm_model, *a, **k):
        seen.append([dict(m) for m in messages])
        index = len(seen) - 1
        if index < len(calls):
            return '{"tool": "%s", "args": {"q": "x"}}' % calls[index], {}
        return answer, {}

    def run(name, args, user, **_options):
        executed.append(name)
        return {'ok': True}

    user = User.objects.create(username=f'bounds_{User.objects.count()}')
    with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm), \
            mock.patch('wama.tool_api.execute_tool', side_effect=run):
        result = assistant_engine.run_assistant_turn(user, 'question', provider='ollama',
                                                     model='m', **bounds)
    return result, seen, executed


def _system(seen) -> str:
    return seen[0][0]['content']


class UnboundedTurnTest(TestCase):

    def test_the_defaults_leave_the_user_turn_as_it_was(self):
        params = inspect.signature(assistant_engine.run_assistant_turn).parameters
        self.assertIsNone(params['allowed_tools'].default)
        self.assertEqual(MAX_TOOL_ITERATIONS, params['max_iterations'].default)
        self.assertIsNone(params['deadline'].default)
        self.assertEqual(0, params['depth'].default)
        _, seen, _ = _turn()
        # Tous les outils que CE compte peut exécuter (2026-11-18), sans autre borne.
        from wama.accounts.permissions import accessible_tools
        user = User.objects.get(username__startswith='bounds_')
        self.assertIn(tool_api.build_tools_index(accessible_tools(user, tool_api.TOOL_REGISTRY)), _system(seen))
        self.assertIn('charger_competence', _system(seen))

    def test_the_whole_development_relay_is_offered_only_to_an_unbounded_turn(self):
        """Un tour sans bornes reçoit TOUTE la surface de développement ; un tour borné, les
        seules lectures ouvertes aux sous-agents qu'il nomme (T3, 2026-12-01)."""
        from wama.common.services import mcp_client
        with mock.patch.object(mcp_client, 'dev_tools_for', return_value=DEV_SURFACE):
            _, seen, _ = _turn()
        self.assertIn('- dev_run_role(', _system(seen))
        self.assertIn('- dev_read_output(', _system(seen))
        with mock.patch.object(mcp_client, 'dev_tools_for', return_value=DEV_SURFACE):
            _, seen, _ = _turn(allowed_tools={'search_docs', 'dev_run_role', 'dev_read_output'})
        self.assertIn('- dev_read_output(', _system(seen))
        self.assertNotIn('- dev_run_role(', _system(seen))
        with mock.patch.object(mcp_client, 'dev_tools_for', return_value=DEV_SURFACE):
            _, seen, _ = _turn(allowed_tools={'search_docs'})
        self.assertNotIn('- dev_read_output(', _system(seen))


#: Ce que la surface de développement rend à un développeur (`mcp_client.dev_tools_for`) : une
#: lecture ouverte aux sous-agents, un lancement qui ne l'est pas.
DEV_SURFACE = [
    {'name': 'dev_read_output', 'description': 'Lit une proposition.', 'args': ['path'],
     'sub_agent': True},
    {'name': 'dev_run_role', 'description': 'Lance un rôle.', 'args': ['role'], 'sub_agent': False},
]


class AllowedToolsTest(TestCase):

    def test_only_the_allowed_tools_are_announced(self):
        _, seen, _ = _turn(allowed_tools={'search_docs'})
        system = _system(seen)
        self.assertIn('- search_docs(', system)
        self.assertNotIn('- delete_item(', system)
        # L'annonce des compétences suppose l'outil qui les charge.
        self.assertNotIn('charger_competence', system)

    def test_a_tool_outside_the_bounds_never_reaches_the_gate(self):
        result, _, executed = _turn(['delete_item', 'search_docs'], allowed_tools={'search_docs'})
        self.assertEqual(['search_docs'], executed)
        self.assertIn('non permis', result['tool_steps'][0]['result']['error'])
        self.assertIn('delete_item', result['response'])        # le refus est DIT, par la trace

    def test_the_bounded_list_is_cut_from_the_built_one(self):
        tool_api._TOOLS_LIST_CACHE.clear()
        self.addCleanup(tool_api._TOOLS_LIST_CACHE.clear)
        with mock.patch.object(tool_api, 'tool_descriptions',
                               wraps=tool_api.tool_descriptions) as built:
            full = tool_api.build_tools_list()
            bounded = tool_api.build_tools_list({'search_docs', 'no_such_tool'})
        self.assertEqual(1, built.call_count)
        line = next(l for l in full.splitlines() if l.startswith('- search_docs('))
        self.assertEqual(['Available tools:', line], bounded.splitlines())

    def test_the_native_declaration_follows_the_bounds(self):
        user = User.objects.create(username='bounds_native')
        names = {s['function']['name']
                 for s in assistant_engine.native_tool_list(user, names={'search_docs'})}
        self.assertEqual({'search_docs'}, names)
        self.assertGreater(len(assistant_engine.native_tool_list(user)), 1)


class ToolIndexTest(TestCase):
    """2026-12-25 (Fabien: « fournir seulement ce qui sert au modèle à connaître l'existence de ses
    outils »): the turn announces an INDEX, `describe_tools` gives the instructions on demand. The full
    list and its native twin overflowed the window of gemma-4-31b, and ILaaS answered nothing."""

    def test_every_tool_is_announced_once_and_shortly(self):
        lines = tool_api.build_tools_index().splitlines()[1:]
        self.assertEqual(sorted(tool_api.TOOL_REGISTRY), sorted(l[2:].split('(')[0] for l in lines))
        self.assertLess(max(map(len, lines)), 330)
        self.assertLess(len(tool_api.build_tools_index()), len(tool_api.build_tools_list()) / 2)

    def test_a_line_that_leaves_something_out_says_so(self):
        cut = tool_api.index_line('t', list('abcdefghij'), 'First sentence. Second one.')
        self.assertEqual('- t(a, b, c, d, e, f, g, h, …): First sentence. …', cut)
        self.assertEqual('- t(a) [asks]: Whole.', tool_api.index_line('t', ['a'], 'Whole.', ' [asks]'))

    def test_the_instructions_carry_every_argument_of_the_tool(self):
        user = User.objects.create(username='index_reader', is_superuser=True)
        for name in ('add_to_anonymizer', 'import_from_media_bank'):
            sheet = tool_api.execute_tool('describe_tools', {'names': [name]}, user)['tools'][name]
            self.assertEqual(tool_api.tool_descriptions()[name]['args'], sheet['args'])
        self.assertIn('WAMA remembers the rest', sheet['details'], 'what the docstring adds is given too')

    def test_an_unknown_name_gets_the_closest_ones_and_a_relayed_tool_is_described(self):
        user = User.objects.create(username='index_reader', is_superuser=True)
        answer = tool_api.tool_instructions(user, 'search_doc, dev_read_output', relayed=DEV_SURFACE)
        self.assertIn('search_docs', answer['unknown']['search_doc'])
        self.assertEqual('Lit une proposition.', answer['tools']['dev_read_output']['description'])
        for wrong in (5, True, {'a': 1}, None):
            self.assertIn('error', tool_api.tool_instructions(user, wrong), 'a badly typed call is told, not raised')

    def test_the_council_is_consulted_like_any_tool(self):
        calls = iter(['{"tool": "describe_tools", "args": {"names": ["delegate"]}}', 'fini'])
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=lambda *a, **k: (next(calls), {})):
            result = assistant_engine.run_assistant_turn(
                User.objects.create(username='index_reader', is_superuser=True), 'un concile ?', can_delegate=True)
        read = result['tool_steps'][0]['result']
        self.assertIn('decide', read['tools']['delegate']['args'])
        self.assertNotIn('unknown', read)

    def test_a_bounded_turn_only_reads_the_instructions_of_its_tools(self):
        user = User.objects.create(username='index_reader', is_superuser=True)
        answer = tool_api.tool_instructions(user, ['delete_item'], allowed={'search_docs'})
        self.assertEqual({}, answer['tools'])
        self.assertEqual([], answer['unknown']['delete_item'])

    def test_too_many_names_are_answered_in_part_and_it_is_said(self):
        user = User.objects.create(username='index_reader', is_superuser=True)
        with mock.patch.object(tool_api, 'INSTRUCTIONS_CHARS', 100):
            answer = tool_api.tool_instructions(user, ['search_docs', 'delete_item'])
        self.assertEqual((['search_docs'], ['delete_item']), (list(answer['tools']), answer['not_shown']))

    def test_reading_instructions_does_not_use_up_the_actions_of_the_turn(self):
        _, seen, executed = _turn(['describe_tools', 'search_docs', 'search_docs'], max_iterations=2)
        self.assertEqual(['search_docs', 'search_docs'], executed)
        # Counter-test: beyond FREE_LOOKUPS they count, the loop always ends.
        _, seen, _ = _turn(['describe_tools'] * 50, max_iterations=2)
        self.assertEqual(2 + assistant_engine.FREE_LOOKUPS + 1, len(seen))

    def test_a_lookup_is_neither_an_action_nor_an_example_served_again(self):
        steps = [{'tool': 'describe_tools', 'args': {}, 'result': {'tools': {}}},
                 {'tool': 'search_docs', 'args': {}, 'result': {'ok': 1}}]
        self.assertEqual(' Actions exécutées : search_docs.', assistant_engine._done_notice(steps))
        served = assistant_engine._sanitize_history([{'role': 'assistant', 'content': 'x', 'tool_steps': steps}])
        self.assertNotIn('describe_tools', str(served))
        self.assertIn('search_docs', str(served))

    def test_a_badly_formed_call_gets_the_instructions_with_its_refusal(self):
        """One request saved: some services count them."""
        user = User.objects.create(username='index_reader', is_superuser=True)
        for args in ({}, {'nope': 1}):
            refused = tool_api.execute_tool('import_from_media_bank', args, user, model_call=True)
            self.assertIn('error', refused)
            self.assertIn('provider_id', refused['instructions']['args'])
        self.assertNotIn('instructions', tool_api.execute_tool('import_from_media_bank', {}, user))
        unknown = tool_api.execute_tool('search_doc', {}, user, model_call=True)['error']
        self.assertIn('search_docs', unknown)
        self.assertLess(len(unknown), 300)


class LoopEndTest(TestCase):

    def test_max_iterations_ends_the_loop_with_a_call_without_tools(self):
        _, seen, executed = _turn(['search_docs'] * 5, max_iterations=2)
        self.assertEqual(['search_docs', 'search_docs'], executed)
        self.assertEqual(3, len(seen))
        self.assertEqual(_TOOL_LIMIT_PROMPT, seen[-1][-1]['content'])

    def test_a_passed_deadline_stops_before_the_next_tool(self):
        # Horloge : 0 au premier passage (l'outil part), 5 ensuite (l'échéance 1 est passée).
        clock = mock.Mock()
        clock.monotonic.side_effect = itertools.chain([0], itertools.repeat(5))
        with mock.patch.object(assistant_engine, 'time', clock):
            _, seen, executed = _turn(['search_docs'] * 3, deadline=1)
        self.assertEqual(['search_docs'], executed)
        self.assertEqual(_DEADLINE_PROMPT, seen[-1][-1]['content'])

    def test_without_deadline_no_amount_of_time_ends_the_turn(self):
        """L'horloge se lit aussi pour la durée de chaque outil (`tool_trace.step`, 2026-11-16) : ce
        qui est gardé, c'est qu'elle n'arrête rien."""
        clock = mock.Mock()
        clock.monotonic.side_effect = itertools.count(0, 10 ** 6)
        with mock.patch.object(assistant_engine, 'time', clock):
            _, seen, executed = _turn(['search_docs'] * 3)
        self.assertEqual(['search_docs'] * 3, executed)
        self.assertNotIn(_DEADLINE_PROMPT, [m['content'] for m in seen[-1]])


class SubAgentDepthTest(TestCase):

    def test_a_sub_agent_is_given_the_read_tools_only(self):
        _, seen, _ = _turn(depth=1)
        system = _system(seen)
        self.assertIn('- search_docs(', system)
        self.assertNotIn('- delete_item(', system)
        self.assertNotIn('- add_to_anonymizer(', system)

    def test_a_write_tool_asked_for_a_sub_agent_is_dropped(self):
        _, seen, executed = _turn(['delete_item'], depth=1,
                                  allowed_tools={'delete_item', 'search_docs'})
        self.assertEqual([], executed)
        self.assertNotIn('- delete_item(', _system(seen))

    def test_a_sub_agent_of_a_developer_reads_with_the_development_tools_only(self):
        """T3 (décision de Fabien du 2026-12-01) : un concile sur un rapport de
        `wama-dev-ai/outputs/` doit pouvoir le LIRE. La lecture part au relais ; le lancement,
        même nommé, est refusé avant lui."""
        from wama.common.services import mcp_client
        with mock.patch.object(mcp_client, 'dev_tools_for', return_value=DEV_SURFACE), \
                mock.patch.object(mcp_client, 'call_dev_tool',
                                  return_value={'content': {}}) as relay:
            result, seen, executed = _turn(['dev_read_output', 'dev_run_role'], depth=1)
        self.assertIn('- dev_read_output(', _system(seen))
        self.assertNotIn('- dev_run_role(', _system(seen))
        self.assertEqual(['dev_read_output'], [c.args[1] for c in relay.call_args_list])
        (refused,) = [s for s in result['tool_steps'] if s['tool'] == 'dev_run_role']
        self.assertIn('non permis', str(refused['result']), refused)
        self.assertEqual([], [n for n in executed if n.startswith('dev_')],
                         "un outil de dev ne passe jamais par la porte des outils WAMA")

    def test_depth_is_bounded_in_the_code(self):
        user = User.objects.create(username='bounds_depth')
        with self.assertRaises(ValueError):
            assistant_engine.run_assistant_turn(user, 'q', provider='ollama', model='m',
                                                depth=MAX_AGENT_DEPTH + 1)


class SubscriptionPathTest(TestCase):
    """L'abonnement Claude Code tourne SA boucle, avec tous les outils du compte par MCP : un tour
    borné n'y tiendrait pas ses bornes — il est arrêté avant tout appel au modèle."""

    def _turn(self, **bounds):
        user = User.objects.create(username=f'bounds_abo_{User.objects.count()}')
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True), \
                mock.patch.object(assistant_engine, '_llm_call', return_value=('ok', {})) as llm:
            result = assistant_engine.run_assistant_turn(user, 'q', provider='claude-abo', **bounds)
        return result, llm

    def test_a_sub_agent_never_runs_on_the_subscription(self):
        result, llm = self._turn(depth=1)
        self.assertIn('abonnement', result.get('error', ''))
        llm.assert_not_called()

    def test_the_user_turn_still_does(self):
        result, llm = self._turn()
        self.assertNotIn('error', result)
        llm.assert_called()


class InventedTurnRetryTest(TestCase):

    def test_the_retry_of_an_invented_turn_keeps_the_bounds(self):
        bounds = {'allowed_tools': frozenset({'search_docs'}), 'max_iterations': 3,
                  'deadline': 12.5, 'depth': 1}
        with mock.patch('wama.common.services.development_models.escalation_model',
                        return_value='ollama:big'), \
                mock.patch.object(assistant_engine, 'run_assistant_turn',
                                  return_value={'success': True, 'response': 'r'}) as retry:
            assistant_engine._invented_turn(
                None, 'q', provider='ollama', llm_model='m', local=True, etiquette='e',
                total_usage={}, history=[], domain=None, surface='web', on_event=None,
                escalated_from=None, bounds=bounds)
        self.assertEqual(bounds, {k: retry.call_args.kwargs[k] for k in bounds})

    def test_a_chosen_model_that_invented_is_never_replaced_by_another(self):
        """2026-12-24 (Fabien : « un modèle choisi manuellement, quel qu'il soit, doit rester le
        même ») : a CHOSEN model that invented a result is not resumed by a stronger model — the
        turn says no action ran, and the notice invites the user to choose."""
        with mock.patch('wama.common.services.development_models.escalation_model',
                        return_value='ollama:big') as escalation, \
                mock.patch.object(assistant_engine, 'run_assistant_turn') as retry:
            result = assistant_engine._invented_turn(
                None, 'q', provider='ollama', llm_model='m', local=True, etiquette='e',
                total_usage={}, history=[], domain=None, surface='web', on_event=None,
                escalated_from=None, bounds={}, drawn=False)
        retry.assert_not_called()
        escalation.assert_not_called()
        self.assertEqual(assistant_engine._INVENTED_TURN_NOTICE, result['response'])
