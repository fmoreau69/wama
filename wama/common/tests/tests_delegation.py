"""
La DÉLÉGATION — l'assistant confie une tâche à un sous-agent (`WAMA_HARNESS §7.4` étape 2,
2026-10-29).

CE QUE CETTE GARDE TIENT :
  1. `delegate` est un verbe de la BOUCLE, pas un outil du registre : MCP et `/api/v1/tools/` ne
     peuvent pas le servir ;
  2. il n'est annoncé (prompt et déclaration native) qu'à un tour qui peut l'exécuter : demandé
     (`can_delegate`), sous la profondeur maximale, hors abonnement ;
  3. le sous-agent est un tour de la même boucle : contexte neuf, profondeur 1 (lecture seule),
     ses propres bornes, même fournisseur et même modèle ;
  4. le parent ne lit que le RAPPORT — les résultats d'outils du sous-agent vont à la trace
     (`sub_steps`), jamais au modèle du parent — et l'usage s'additionne ;
  5. (étape 3) l'interrupteur est un réglage déclaré de l'assistant, éteint par défaut, que
     `conversation_turn` lit pour toutes les surfaces ; le nombre de sous-agents d'un tour est
     plafonné ; la trace dit la durée de chacun.
"""
import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from wama.common.services import assistant_engine
from wama.common.services.assistant_engine import (
    _SUB_AGENT_BRIEF, DELEGATE_TOOL, SUB_AGENT_MAX_ITERATIONS, SUB_AGENT_SECONDS,
)

DELEGATE = '{"tool": "delegate", "args": {"task": "Trouve la date de la conférence X", "domain": "investigation"}}'
SEARCH = '{"tool": "search_web", "args": {"query": "conférence X"}}'
SUB_RESULT = {'results': [{'url': 'https://example.org/x', 'snippet': 'SUB_RESULT_BODY'}]}


def _is_sub_agent(messages) -> bool:
    return any(str(m.get('content', '')).startswith(_SUB_AGENT_BRIEF) for m in messages)


def _turn(*, parent=(DELEGATE,), sub=(SEARCH,), **kwargs):
    """Un tour où le parent appelle `parent` puis répond, et le sous-agent appelle `sub` puis rend
    son rapport. Rend (résultat, messages vus par appel avec leur agent, outils exécutés)."""
    seen, executed, counts = [], [], {'parent': 0, 'sub': 0}

    def llm(messages, llm_model, *a, **k):
        agent = 'sub' if _is_sub_agent(messages) else 'parent'
        seen.append((agent, [dict(m) for m in messages], k))
        script = sub if agent == 'sub' else parent
        index = counts[agent]
        counts[agent] += 1
        if index < len(script):
            return script[index], {'input_tokens': 10, 'output_tokens': 1}
        answer = ('Rapport : la conférence a lieu le 3 mars, https://example.org/x'
                  if agent == 'sub' else 'Réponse finale.')
        return answer, {'input_tokens': 10, 'output_tokens': 1}

    def run(name, args, user, **_options):
        executed.append(name)
        return SUB_RESULT

    user = User.objects.create(username=f'delegation_{User.objects.count()}')
    with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm), \
            mock.patch('wama.tool_api.execute_tool', side_effect=run):
        result = assistant_engine.run_assistant_turn(user, 'Quand a lieu la conférence X ?',
                                                     provider='ollama', model='m', **kwargs)
    return result, seen, executed


def _system(seen, agent='parent') -> str:
    return next(messages for who, messages, _ in seen if who == agent)[0]['content']


class DelegateIsALoopVerbTest(TestCase):

    def test_it_is_not_in_the_registry_served_by_mcp_and_the_api(self):
        from wama.tool_api import TOOL_REGISTRY
        self.assertNotIn(DELEGATE_TOOL, TOOL_REGISTRY)

    def test_it_is_off_by_default(self):
        with mock.patch.object(assistant_engine, '_delegate') as delegate:
            _, seen, _ = _turn()
        delegate.assert_not_called()
        self.assertNotIn('- delegate(', _system(seen))

    def test_the_delegation_rule_joins_the_rules_only_when_offered(self):
        """Mesuré le 29/10 : les règles d'effort dans la seule description de l'outil ne faisaient
        pas déléguer ; la consigne se lit dans les RÈGLES du prompt — et seulement si proposée."""
        from wama.common.services.assistant_engine import _DELEGATION_RULE
        _, seen, _ = _turn(parent=(), can_delegate=True)
        self.assertIn(_DELEGATION_RULE, _system(seen))
        _, seen, _ = _turn(parent=())
        self.assertNotIn('SUB-AGENTS', _system(seen))

    def test_a_sub_agent_cannot_delegate_again(self):
        _, seen, _ = _turn(parent=(), depth=1, can_delegate=True)
        self.assertNotIn('- delegate(', _system(seen))

    def test_it_is_not_offered_on_the_subscription(self):
        user = User.objects.create(username='delegation_abo')
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True), \
                mock.patch.object(assistant_engine, '_llm_call', return_value=('ok', {})) as llm:
            assistant_engine.run_assistant_turn(user, 'q', provider='claude-abo', can_delegate=True)
        self.assertNotIn('- delegate(', llm.call_args.args[0][0]['content'])

    def test_the_native_declaration_carries_it(self):
        declared = [{'type': 'function', 'function': {'name': 'search_docs'}}]
        with mock.patch.object(assistant_engine, '_native_tool_specs', return_value=declared):
            _, seen, _ = _turn(parent=(), can_delegate=True)
        names = [spec['function']['name'] for spec in seen[0][2]['tools']]
        self.assertEqual(['search_docs', DELEGATE_TOOL], names)


class SubAgentRunTest(TestCase):

    def setUp(self):
        self.result, self.seen, self.executed = _turn(can_delegate=True)

    def test_the_parent_reads_the_report_and_nothing_else(self):
        last_parent = [messages for who, messages, _ in self.seen if who == 'parent'][-1]
        tool_message = last_parent[-1]['content']
        self.assertIn('Rapport : la conférence a lieu le 3 mars', tool_message)
        self.assertNotIn('SUB_RESULT_BODY', tool_message)
        self.assertEqual('Réponse finale.', self.result['response'])

    def test_the_sub_agent_starts_fresh_and_read_only(self):
        sub_messages = next(messages for who, messages, _ in self.seen if who == 'sub')
        self.assertEqual(2, len(sub_messages))                     # système + tâche : pas d'historique
        self.assertNotIn('Quand a lieu la conférence X', sub_messages[1]['content'])
        system = sub_messages[0]['content']
        self.assertIn('- search_web(', system)
        self.assertNotIn('- delete_item(', system)
        self.assertNotIn('- delegate(', system)

    def test_the_trace_keeps_the_sub_agent_steps(self):
        step = self.result['tool_steps'][0]
        self.assertEqual(DELEGATE_TOOL, step['tool'])
        agent = step['sub_agents'][0]
        self.assertEqual(['search_web'], [s['tool'] for s in agent['steps']])
        self.assertEqual(SUB_RESULT, agent['steps'][0]['result'])
        self.assertEqual('Trouve la date de la conférence X', agent['task'])
        self.assertEqual(['search_web'], self.executed)

    def test_the_usage_adds_up(self):
        # Parent : 2 appels ; sous-agent : 2 appels — 10 jetons d'entrée chacun.
        self.assertEqual(40, self.result['usage']['input_tokens'])

    def test_a_link_found_by_the_sub_agent_can_be_cited(self):
        result, _, _ = _turn(can_delegate=True)
        self.assertNotIn('retiré', result['tool_steps'][0]['result']['reports'][0]['report'])


class GuardrailsTest(TestCase):
    """Étape 3 : l'interrupteur déclaré, le plafond d'appels, le journal."""

    def _conversation_turn(self, settings):
        user = User.objects.create(username=f'delegation_switch_{User.objects.count()}')
        with mock.patch.object(assistant_engine, 'assistant_settings', return_value=settings), \
                mock.patch.object(assistant_engine, 'run_assistant_turn',
                                  return_value={'success': True, 'response': 'r'}) as turn:
            assistant_engine.conversation_turn(user, 'q', surface='api')
        return turn.call_args.kwargs['can_delegate']

    def test_the_setting_is_the_common_auto_cursor_manual_gesture(self):
        """Étape 5 : « auto » en tête, puis les choix manuels — la forme de la voix du composer."""
        from wama.assistant.params import PARAMS, USER_SETTINGS_DEFAULTS
        from wama.common.utils.auto_model import AUTO
        setting = next(p for p in PARAMS if p.name == 'sub_agents')
        self.assertEqual('select', setting.type)
        self.assertEqual(AUTO, USER_SETTINGS_DEFAULTS['sub_agents'])
        self.assertEqual(AUTO, setting.choices[0][0])

    def test_auto_follows_the_cursor_like_the_model_reflection(self):
        # Le curseur par défaut (50, « Équilibré ») ne propose rien ; « Qualité » propose.
        self.assertIs(False, self._conversation_turn({}))
        self.assertIs(False, self._conversation_turn({'sub_agents': 'auto', 'quality_intent': 50}))
        self.assertIs(True, self._conversation_turn({'sub_agents': 'auto', 'quality_intent': 90}))
        for intent in (0, 50, 100):
            self.assertEqual(assistant_engine.thinking_wanted(intent),
                             assistant_engine.delegation_wanted({'quality_intent': intent}))

    def test_the_manual_choices_override_the_cursor(self):
        self.assertIs(True, self._conversation_turn({'sub_agents': 'always', 'quality_intent': 0}))
        self.assertIs(False, self._conversation_turn({'sub_agents': 'never', 'quality_intent': 100}))

    def test_the_former_switch_is_read_without_a_migration(self):
        # Allumé = « toujours » ; éteint était le défaut, il vaut « auto » (suit le curseur).
        self.assertIs(True, self._conversation_turn({'sub_agents': True, 'quality_intent': 0}))
        self.assertIs(True, self._conversation_turn({'sub_agents': False, 'quality_intent': 90}))
        self.assertIs(False, self._conversation_turn({'sub_agents': False, 'quality_intent': 50}))

    def test_the_setting_is_served_and_saved_and_bounded_to_its_choices(self):
        """Sur la PAGE servie (le schéma du volet de l'accueil) et par la route de réglage, que la
        modale ⚙ poste en formulaire ; une valeur hors des choix déclarés n'est jamais écrite."""
        from django.urls import reverse

        from wama.assistant.params import PARAMS_JSON, SURFACES
        setting = next(p for p in PARAMS_JSON if p['name'] == 'sub_agents')
        self.assertEqual(list(SURFACES), list(setting['contexts']))      # volet ET modale ⚙
        user = User.objects.create(username='delegation_page')
        self.client.force_login(user)
        self.assertIn('ai-sub-agents', self.client.get(reverse('home')).content.decode())
        for posted in ('always', 'never', 'auto'):
            self.assertEqual(200, self.client.post(reverse('ai_chat_settings'),
                                                   {'sub_agents': posted}).status_code)
            self.assertEqual(posted, assistant_engine.assistant_settings(user)['sub_agents'])
        refused = self.client.post(reverse('ai_chat_settings'), {'sub_agents': 'true'})
        self.assertEqual(400, refused.status_code)
        self.assertEqual('auto', assistant_engine.assistant_settings(user)['sub_agents'])

    def test_the_tool_tells_the_model_how_much_effort_a_request_deserves(self):
        line, _ = assistant_engine._delegate_tool()
        self.assertIn('SCALE THE EFFORT', line)
        self.assertIn('no sub-agent', line)

    def test_the_number_of_sub_agents_per_turn_is_capped(self):
        from wama.common.services.assistant_engine import MAX_DELEGATIONS_PER_TURN
        calls = MAX_DELEGATIONS_PER_TURN + 1
        with mock.patch.object(assistant_engine, '_delegate',
                               return_value=({'report': 'r'}, [], {})) as delegate:
            result, _, _ = _turn(parent=(DELEGATE,) * calls, can_delegate=True)
        self.assertEqual(MAX_DELEGATIONS_PER_TURN, delegate.call_count)
        self.assertIn('Plafond', result['tool_steps'][-1]['result']['error'])

    def test_the_trace_says_how_long_each_sub_agent_took(self):
        result, _, _ = _turn(can_delegate=True)
        self.assertIsInstance(result['tool_steps'][0]['sub_agents'][0]['seconds'], float)


class ParallelWaveTest(TestCase):
    """Étape 2 bis : un couloir par SERVEUR, tiré par le tirage commun ; les couloirs tournent en
    même temps, les tâches d'un couloir l'une après l'autre ; le plafond compte des sous-agents."""

    LOT = ['ollama:a', 'ollama:b', 'claude_code:opus', 'albert:x', 'albert:y', 'ilaas:z']
    #: Ce que le CATALOGUE déclare distant (`AIModel.execution`) — la règle lit lui, pas un nom.
    REMOTE = {'claude_code:opus', 'albert:x', 'albert:y', 'ilaas:z'}

    def _lanes(self, lot, count, provider='ollama', model='a', council=False, council_lot=None):
        """`lot` : le lot de l'assistant outillé ; `council_lot` : celui du plancher de niveau
        développement que tire un concile (par défaut le même)."""
        user = User.objects.create(username=f'wave_lanes_{User.objects.count()}')
        with mock.patch('wama.common.services.development_models.agent_candidates',
                        return_value=lot), \
                mock.patch('wama.common.services.development_models.development_candidates',
                           return_value=lot if council_lot is None else council_lot), \
                mock.patch('wama.common.services.development_models.dev_cloud_keys',
                           return_value=set()), \
                mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                           return_value=set()), \
                mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                           side_effect=lambda key: key in self.REMOTE), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           side_effect=lambda *a, candidates, **k: candidates[0]):
            return assistant_engine._sub_agent_lanes(user, provider, model, count, council=council)

    def test_a_council_leaves_the_local_out_when_remotes_suffice(self):
        # Décision de Fabien (29/10) : le couloir local faisait toute la durée du council.
        self.assertEqual([('albert', 'x'), ('ilaas', 'z'), ('albert', 'y')],
                         self._lanes(self.LOT, 3, council=True))

    def test_a_council_takes_one_local_lane_only_when_remotes_run_out(self):
        self.assertEqual([('albert', 'x'), ('ollama', 'a')],
                         self._lanes(['ollama:a', 'ollama:b', 'albert:x'], 3, council=True))
        # Tour distant : son modèle d'abord, puis le local tiré quand plus aucun distant ne reste.
        self.assertEqual([('albert', 'x'), ('ollama', 'b')],
                         self._lanes(['ollama:b', 'albert:x'], 2, provider='albert', model='x',
                                     council=True))

    def test_local_or_remote_is_read_from_the_catalogue_not_from_a_server_name(self):
        # Un serveur distant déclaré `local` au catalogue ne compte pas comme distant.
        self.REMOTE = {'ilaas:z'}
        self.assertEqual([('ilaas', 'z'), ('ollama', 'a')],
                         self._lanes(['albert:x', 'ilaas:z', 'ollama:a'], 3, council=True))

    def test_independent_tasks_keep_their_local_lane(self):
        self.assertEqual([('ollama', 'a'), ('albert', 'x'), ('ilaas', 'z')],
                         self._lanes(self.LOT, 3, council=False))

    def test_one_lane_per_server_drawn_without_the_subscription(self):
        self.assertEqual([('ollama', 'a'), ('albert', 'x'), ('ilaas', 'z')],
                         self._lanes(self.LOT, 3))
        self.assertEqual([('ollama', 'a'), ('albert', 'x')], self._lanes(self.LOT, 2))

    def test_beyond_the_servers_another_remote_model_never_a_second_local(self):
        # Étape 4 : cinq agents sur trois serveurs — un autre modèle d'Albert, jamais `ollama:b`.
        self.assertEqual([('ollama', 'a'), ('albert', 'x'), ('ilaas', 'z'), ('albert', 'y')],
                         self._lanes(self.LOT, 5))

    def test_a_local_only_profile_has_a_single_lane(self):
        self.assertEqual([('ollama', 'a')], self._lanes(['ollama:a', 'ollama:b'], 3))

    def test_a_council_draws_from_the_development_floor_not_the_agent_lot(self):
        # Fabien, 2026-12-07 : pas de petit modèle au concile. `ilaas:small` passe le plancher de
        # l'assistant outillé, pas celui de niveau développement.
        lanes = self._lanes(['albert:x', 'ilaas:small', 'ilaas:z', 'ollama:a'], 4, provider='albert',
                            model='x', council=True,
                            council_lot=['albert:x', 'ilaas:z', 'ollama:a'])
        self.assertEqual([('albert', 'x'), ('ilaas', 'z'), ('ollama', 'a')], lanes)
        self.assertNotIn(('ilaas', 'small'), lanes)

    def test_the_turn_model_sits_in_a_council_only_at_its_floor(self):
        lanes = self._lanes(['ilaas:small', 'albert:x', 'ilaas:z'], 2, provider='ilaas',
                            model='small', council=True, council_lot=['albert:x', 'ilaas:z'])
        self.assertEqual([('albert', 'x'), ('ilaas', 'z')], lanes)
        # Hors concile, le modèle du tour garde son couloir.
        self.assertEqual(('ilaas', 'small'),
                         self._lanes(['ilaas:small', 'albert:x'], 2, provider='ilaas',
                                     model='small')[0])

    def test_a_council_mixes_sovereign_remotes_and_one_local_at_most(self):
        # La combinaison habituelle : des distants de plusieurs serveurs, un local pour compléter.
        lot = ['albert:x', 'albert:y', 'ilaas:z', 'ilaas:w', 'ollama:a', 'ollama:b']
        self.REMOTE = {'albert:x', 'albert:y', 'ilaas:z', 'ilaas:w'}
        lanes = self._lanes(lot, 6, provider='albert', model='x', council=True)
        self.assertEqual(4, sum(1 for p, _ in lanes if p != 'ollama'))
        self.assertEqual([('ollama', 'a')], [lane for lane in lanes if lane[0] == 'ollama'])

    def _wave(self, tasks, lanes, delegate, budget=3):
        user = User.objects.create(username=f'wave_{User.objects.count()}')
        with mock.patch.object(assistant_engine, '_sub_agent_lanes', return_value=lanes), \
                mock.patch.object(assistant_engine, '_delegate', side_effect=delegate):
            return assistant_engine._delegate_wave(
                user, {'tasks': tasks}, provider='ollama', llm_model='a', depth=0, deadline=None,
                budget=budget)

    def test_the_lanes_run_at_the_same_time_each_on_its_server(self):
        import threading
        barrier = threading.Barrier(3, timeout=10)      # séquentiel : la barrière casse
        served = {}

        def delegate(user, task_args, *, provider, llm_model, depth, deadline, **k):
            barrier.wait()
            served[task_args['task']] = provider
            return {'report': f"rapport {task_args['task']}", 'model': provider}, [], {}

        result, trace, _ = self._wave(['t1', 't2', 't3'],
                                      [('ollama', 'a'), ('albert', 'x'), ('ilaas', 'z')], delegate)
        self.assertNotIn('error', result)
        self.assertEqual(['rapport t1', 'rapport t2', 'rapport t3'],
                         [r['report'] for r in result['reports']])
        self.assertEqual({'t1': 'ollama', 't2': 'albert', 't3': 'ilaas'}, served)
        self.assertEqual(['t1', 't2', 't3'], [agent['task'] for agent in trace])

    def test_tasks_share_a_lane_one_after_the_other(self):
        order = []

        def delegate(user, task_args, *, provider, **k):
            order.append((task_args['task'], provider))
            return {'report': 'r'}, [], {}

        self._wave(['t1', 't2', 't3'], [('ollama', 'a')], delegate)
        self.assertEqual([('t1', 'ollama'), ('t2', 'ollama'), ('t3', 'ollama')], order)

    def test_tasks_beyond_the_budget_do_not_run(self):
        delegate = mock.Mock(return_value=({'report': 'r'}, [], {}))
        result, trace, _ = self._wave(['t1', 't2', 't3'], [('ollama', 'a')], delegate, budget=2)
        self.assertEqual(2, delegate.call_count)
        self.assertEqual(2, len(trace))
        self.assertIn('Plafond', result['not_run'])

    def test_a_failing_sub_agent_does_not_bring_the_turn_down(self):
        def delegate(user, task_args, **k):
            if task_args['task'] == 't2':
                raise RuntimeError('panne')
            return {'report': 'r'}, [], {}

        result, _, _ = self._wave(['t1', 't2'], [('ollama', 'a'), ('albert', 'x')], delegate)
        self.assertNotIn('error', result)
        self.assertIn('panne', result['reports'][1]['error'])

    def test_the_tool_announces_the_parallel_form(self):
        line, spec = assistant_engine._delegate_tool()
        self.assertIn('tasks', line)
        self.assertEqual('array', spec['function']['parameters']['properties']['tasks']['type'])

    def test_the_cap_counts_sub_agents_not_calls(self):
        from wama.common.services.assistant_engine import MAX_DELEGATIONS_PER_TURN
        many = MAX_DELEGATIONS_PER_TURN - 1
        call = json.dumps({'tool': 'delegate', 'args': {'tasks': [{'task': f't{i}'}
                                                                  for i in range(many)]}})
        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               side_effect=lambda user, provider, model, count, **k: [(provider, model)]), \
                mock.patch.object(assistant_engine, '_delegate',
                                  return_value=({'report': 'r'}, [], {})) as delegate:
            result, _, _ = _turn(parent=(call, call), can_delegate=True)
        self.assertEqual(MAX_DELEGATIONS_PER_TURN, delegate.call_count)
        steps = result['tool_steps']
        self.assertEqual([many, 1], [len(step['sub_agents']) for step in steps])
        self.assertIn('Plafond', steps[1]['result']['not_run'])


class CouncilTest(TestCase):
    """Étape 4 : un council n'est pas un mode, c'est une COMPOSITION — des agents du registre (de 1
    à n, sur la même question), puis une façon de conclure : un vote déterministe ou un décideur."""

    def _wave(self, args, reports, budget=6, decider_answer='Synthèse.'):
        user = User.objects.create(username=f'council_{User.objects.count()}')
        lanes = [('ollama', 'a'), ('albert', 'x'), ('ilaas', 'z'), ('albert', 'y'), ('ilaas', 'w')]
        answers = iter(reports)

        def delegate(user, task_args, *, provider, llm_model, **k):
            self.asked.append(task_args)
            return {'report': next(answers), 'model': f'{provider}:{llm_model}'}, [], {}

        self.asked = []
        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               side_effect=lambda user, provider, model, count, **k: lanes[:count]), \
                mock.patch.object(assistant_engine, '_delegate', side_effect=delegate), \
                mock.patch.object(assistant_engine, '_decider_lane',
                                  return_value=('ilaas', 'decider-model')) as decider_lane, \
                mock.patch.object(assistant_engine, 'run_assistant_turn',
                                  return_value={'success': True, 'response': decider_answer,
                                                'model': 'ilaas (decider-model)'}) as decider:
            result = assistant_engine._delegate_wave(user, args, provider='ollama', llm_model='a',
                                                     depth=0, deadline=None, budget=budget)
        return result, decider, decider_lane

    def test_the_same_question_goes_to_each_named_agent(self):
        self._wave({'task': 'Q ?', 'agents': ['science', 'critique', 'methodology']}, ['r'] * 3)
        self.assertEqual([('Q ?', 'science'), ('Q ?', 'critique'), ('Q ?', 'methodology')],
                         [(a['task'], a['domain']) for a in self.asked])

    def test_a_vote_is_counted_from_the_verdict_lines(self):
        (result, _, _), _, _ = self._wave(
            {'task': 'Q ?', 'agents': ['general'] * 3, 'decide': 'vote', 'options': ['oui', 'non']},
            ['bla\nVERDICT: oui', 'VERDICT : `Oui`', 'pour moi\nVERDICT: non'])
        decision = result['decision']
        self.assertEqual(({'oui': 2, 'non': 1}, 'oui', 0.67, 0),
                         (decision['counts'], decision['winner'], decision['agreement'],
                          decision['abstentions']))
        self.assertIn('VERDICT', self.asked[0]['task'])          # chaque votant sait quoi écrire

    def test_a_tie_or_an_off_list_answer_is_said_not_settled(self):
        (result, _, _), _, _ = self._wave(
            {'task': 'Q ?', 'agents': ['general'] * 3, 'decide': 'vote', 'options': ['oui', 'non']},
            ['VERDICT: oui', 'VERDICT: non', 'VERDICT: peut-être'])
        self.assertIsNone(result['decision']['winner'])
        self.assertEqual(1, result['decision']['abstentions'])

    def test_a_vote_needs_options_and_decide_has_two_modes(self):
        for args in ({'task': 'Q', 'agents': ['general'], 'decide': 'vote'},
                     {'task': 'Q', 'agents': ['general'], 'decide': 'juge'}):
            (result, trace, _), _, _ = self._wave(args, ['r'])
            self.assertIn('error', result)
            self.assertEqual([], self.asked)

    def test_the_decider_reads_anonymous_reports_without_tools(self):
        (result, trace, _), decider, decider_lane = self._wave(
            {'task': 'Q ?', 'agents': ['science', 'critique'], 'decide': 'synthesis'},
            ['avis UN', 'avis DEUX'])
        message, kwargs = decider.call_args.args[1], decider.call_args.kwargs
        self.assertIn('[A]', message)
        self.assertIn('avis UN', message)
        self.assertNotIn('albert', message)                         # aucun modèle nommé
        self.assertEqual((frozenset(), 1, 'ilaas', 'decider-model'),
                         (kwargs['allowed_tools'], kwargs['depth'], kwargs['provider'],
                          kwargs['model']))
        self.assertEqual({'ollama:a', 'albert:x'}, decider_lane.call_args.args[3])
        self.assertTrue(callable(kwargs['on_event']))                # en flux, lui aussi
        self.assertEqual('Synthèse.', result['decision']['text'])
        self.assertEqual('decider', trace[-1]['role'])
        self.assertEqual({0, 1}, set(trace[-1]['letters'].values()))

    def test_the_decider_takes_its_place_under_the_cap(self):
        (result, trace, _), _, _ = self._wave(
            {'task': 'Q ?', 'agents': ['general'] * 3, 'decide': 'synthesis'}, ['r'] * 3, budget=3)
        self.assertEqual(2, len(self.asked))
        self.assertEqual(3, len(trace))                             # deux avis + le décideur
        self.assertIn('Plafond', result['not_run'])

    def test_the_decider_is_drawn_outside_the_agents(self):
        user = User.objects.create(username='council_decider')
        with mock.patch.object(assistant_engine, '_sub_agent_candidates',
                               return_value=(['albert:x', 'ilaas:z', 'albert:y'], set())), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           side_effect=lambda *a, candidates, quality_intent, **k: candidates[0]):
            lane = assistant_engine._decider_lane(user, 'ollama', 'a', {'albert:x'})
        self.assertEqual(('ilaas', 'z'), lane)

    def test_review_mode_cross_ranks_then_the_decider_reads_the_ranking(self):
        """Le LLM Council de Karpathy : chaque agent classe les avis anonymes, le classement
        s'agrège, le décideur le lit."""
        from wama.common.services.assistant_engine import _REVIEW_BRIEF
        user = User.objects.create(username='council_review')
        lanes = [('ollama', 'a'), ('albert', 'x'), ('ilaas', 'z')]
        calls = []

        def turn(user, message, *, provider, model, **k):
            calls.append((message, provider, k))
            if message.startswith(_REVIEW_BRIEF[:40]):
                return {'response': 'A bien, B moins.\nCLASSEMENT FINAL:\n1. Avis A\n2. Avis B\n'
                                    '3. Avis C', 'model': provider}
            return {'response': 'Décision.', 'model': 'decider'}

        with mock.patch.object(assistant_engine, '_sub_agent_lanes', return_value=lanes), \
                mock.patch.object(assistant_engine, '_delegate',
                                  side_effect=lambda user, t, provider, **k: (
                                      {'report': f"avis {t['domain']}", 'model': provider}, [], {})), \
                mock.patch.object(assistant_engine, '_decider_lane', return_value=('ilaas', 'd')), \
                mock.patch.object(assistant_engine, 'run_assistant_turn', side_effect=turn):
            result, trace, _ = assistant_engine._delegate_wave(
                user, {'task': 'Q ?', 'agents': ['science', 'critique', 'methodology'],
                       'decide': 'review'},
                provider='ollama', llm_model='a', depth=0, deadline=None, budget=6)
        reviews = [c for c in calls if c[0].startswith(_REVIEW_BRIEF[:40])]
        self.assertEqual(['albert', 'ilaas', 'ollama'], sorted(c[1] for c in reviews))
        # Depuis le 2026-11-04 un relecteur VÉRIFIE les faits : outils de lecture d'un sous-agent
        # (profondeur 1), en quelques actions (`CouncilUnderTrialTest`).
        self.assertTrue(all(c[2]['depth'] == 1 and 'allowed_tools' not in c[2] for c in reviews))
        decider_message = calls[-1][0]
        self.assertIn('Relectures croisées', decider_message)
        self.assertIn('Classement agrégé', decider_message)
        self.assertNotIn('albert', decider_message)                 # toujours anonyme
        self.assertEqual('review', result['decision']['mode'])
        self.assertEqual(3, len(result['decision']['ranking']))
        self.assertEqual(['agent'] * 3 + ['reviewer'] * 3 + ['decider'],
                         [entry.get('role', 'agent') for entry in trace])

    def test_a_ranking_is_read_after_its_mark_without_duplicates_or_strangers(self):
        text = ("L'avis B est solide.\nCLASSEMENT FINAL:\n1. Avis [C]\n2. **Avis A**\n3. Avis C\n"
                "4. Avis Z")
        self.assertEqual(['C', 'A'], assistant_engine._parse_ranking(text, {'A', 'B', 'C'}))
        self.assertEqual(['B', 'A'], assistant_engine._parse_ranking('Avis B puis Avis A',
                                                                     {'A', 'B'}))

    def test_the_aggregate_is_the_mean_rank_without_one_s_own_answer(self):
        rankings = [['A', 'B', 'C'], ['A', 'C', 'B'], ['B', 'A', 'C']]
        rows = assistant_engine._aggregate_rankings(rankings, ['A', 'B', 'C'], ['A', 'B', 'C'])
        self.assertEqual([('B', 1.0), ('A', 1.5), ('C', 2.0)],
                         [(row['letter'], row['average_rank']) for row in rows])

    def test_reviewers_do_not_count_as_sub_agents_under_the_cap(self):
        from wama.common.services.assistant_engine import MAX_DELEGATIONS_PER_TURN
        council = json.dumps({'tool': 'delegate', 'args': {
            'task': 'Q', 'agents': ['general', 'critique'], 'decide': 'review'}})
        more = json.dumps({'tool': 'delegate', 'args': {
            'tasks': [{'task': f't{i}'} for i in range(MAX_DELEGATIONS_PER_TURN)]}})
        reviewer = {'role': 'reviewer', 'steps': [], 'model': 'm'}
        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               side_effect=lambda user, provider, model, count, **k:
                               [(provider, model), ('ilaas', 'z')]), \
                mock.patch.object(assistant_engine, '_delegate',
                                  return_value=({'report': 'r'}, [], {})), \
                mock.patch.object(assistant_engine, '_peer_review',
                                  return_value=([], [reviewer, reviewer], {})), \
                mock.patch.object(assistant_engine, '_decider_lane', return_value=('ilaas', 'd')), \
                mock.patch.object(assistant_engine, '_synthesise',
                                  return_value=({'text': 'd'}, {'role': 'decider', 'steps': []}, {})):
            result, _, _ = _turn(parent=(council, more), can_delegate=True)
        second = result['tool_steps'][1]
        # 2 agents + 1 décideur pris ; les 2 relectures ne comptent pas.
        self.assertEqual(MAX_DELEGATIONS_PER_TURN - 3, len(second['sub_agents']))

    def test_the_decider_is_never_a_model_that_gave_an_opinion(self):
        # Fabien, 2026-12-07 : le principe de base du concile. Le repli sur le modèle du tour, qui
        # avait siégé, est retiré.
        user = User.objects.create(username='council_decider_none')
        with mock.patch.object(assistant_engine, '_sub_agent_candidates',
                               return_value=(['albert:x', 'ilaas:z'], set())), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           side_effect=lambda *a, candidates, quality_intent, **k: candidates[0]):
            self.assertIsNone(assistant_engine._decider_lane(user, 'albert', 'x',
                                                             {'albert:x', 'ilaas:z'}))

    def test_without_an_arbiter_the_council_says_so_and_keeps_the_reports(self):
        user = User.objects.create(username='council_no_arbiter')
        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               return_value=[('albert', 'x'), ('ilaas', 'z')]), \
                mock.patch.object(assistant_engine, '_delegate',
                                  return_value=({'report': 'r'}, [], {})), \
                mock.patch.object(assistant_engine, '_decider_lane', return_value=None), \
                mock.patch.object(assistant_engine, '_synthesise') as synthesise:
            result, _, _ = assistant_engine._delegate_wave(
                user, {'task': 'Q', 'agents': ['general', 'critique'], 'decide': 'synthesis'},
                provider='albert', llm_model='x', depth=0, deadline=None, budget=6)
        synthesise.assert_not_called()
        self.assertEqual(2, len(result['reports']))
        self.assertEqual(assistant_engine._NO_ARBITER, result['decision']['error'])

    def test_a_council_with_a_single_model_says_so_instead_of_running(self):
        # « Ce qu'il ne faut pas, c'est utiliser uniquement des modèles locaux » (Fabien,
        # 2026-12-07) : un profil 100 % local n'obtient qu'un couloir.
        user = User.objects.create(username='council_single_model')
        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               return_value=[('ollama', 'a')]), \
                mock.patch.object(assistant_engine, '_delegate') as delegate:
            result, trace, _ = assistant_engine._delegate_wave(
                user, {'task': 'Q', 'agents': ['facts', 'critique', 'ideas'],
                       'decide': 'synthesis'},
                provider='ollama', llm_model='a', depth=0, deadline=None, budget=6)
        delegate.assert_not_called()
        self.assertEqual([], trace)
        self.assertIn('au moins deux modèles', result['error'])
        self.assertIn('ollama:a', result['error'])
        # Des tâches INDÉPENDANTES, elles, se partagent un couloir sans rien dire.
        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               return_value=[('ollama', 'a')]), \
                mock.patch.object(assistant_engine, '_delegate',
                                  return_value=({'report': 'r'}, [], {})) as delegate:
            result, _, _ = assistant_engine._delegate_wave(
                user, {'tasks': [{'task': 'a'}, {'task': 'b'}]}, provider='ollama',
                llm_model='a', depth=0, deadline=None, budget=6)
        self.assertEqual(2, delegate.call_count)
        self.assertNotIn('error', result)

    def test_a_chosen_arbiter_never_sits_among_the_agents(self):
        user = User.objects.create(username='council_chosen_out')
        with mock.patch('wama.common.services.development_models.development_candidates',
                        return_value=['albert:x', 'ilaas:z']), \
                mock.patch('wama.common.services.development_models.dev_cloud_keys',
                           return_value=set()), \
                mock.patch.object(assistant_engine, 'assistant_settings',
                                  return_value={'council_decider': 'ilaas:z'}):
            lot, _ = assistant_engine._sub_agent_candidates(user, council=True)
            lane = assistant_engine._decider_lane(user, 'albert', 'x', {'albert:x'})
        self.assertEqual(['albert:x'], lot)
        self.assertEqual(('ilaas', 'z'), lane)

    def test_an_arbiter_named_by_the_request_is_honoured_or_its_refusal_said(self):
        """`WAMA_QUALITE §10.13` M9 : le 19/12, « Qwen4 arbitre » avait été ignoré sans un mot —
        l'arbitre se tirait au plancher, seul le réglage `council_decider` le désignait. Un arbitre
        NOMMÉ (`decider`) passe la porte commune (`check_chat_model`) : admis, il arbitre et ne
        siège pas ; refusé, le concile se tient avec l'arbitre tiré et le résultat le DIT."""
        user = User.objects.create(username='council_named_arbiter')
        args = {'task': 'Q', 'agents': ['facts', 'critique'], 'decide': 'synthesis',
                'decider': 'albert:named'}

        def wave(check):
            with mock.patch('wama.common.services.development_models.development_candidates',
                            # `mistral:w` ahead of it : the draw alone would never pick the named one.
                            return_value=['albert:x', 'ilaas:z', 'mistral:w', 'albert:named']), \
                    mock.patch('wama.common.services.development_models.dev_cloud_keys',
                               return_value=set()), \
                    mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                               return_value=True), \
                    mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                               side_effect=lambda *a, candidates, **k: candidates[0]), \
                    mock.patch.object(assistant_engine, 'assistant_settings', return_value={}), \
                    mock.patch.object(assistant_engine, 'check_chat_model', return_value=check), \
                    mock.patch('wama.model_manager.services.cloud_models.cloud_refusal',
                               return_value=''), \
                    mock.patch.object(assistant_engine, '_delegate',
                                      return_value=({'report': 'r'}, [], {})) as delegate, \
                    mock.patch.object(assistant_engine, '_synthesise',
                                      return_value=({'text': 'conclu'}, {'role': 'decider'}, {})
                                      ) as synthesise:
                result, _, _ = assistant_engine._delegate_wave(
                    user, args, provider='albert', llm_model='x', depth=0, deadline=None, budget=6)
            sat = {(c.kwargs['provider'], c.kwargs['llm_model']) for c in delegate.call_args_list}
            return result, sat, synthesise.call_args.kwargs['lane']

        result, sat, lane = wave((None, 0))
        self.assertEqual(('albert', 'named'), lane)
        self.assertNotIn(('albert', 'named'), sat, 'the named arbiter never sits')
        self.assertNotIn('decider_refused', result)
        result, sat, lane = wave(("Ce modèle distant n'est pas ouvert par vos clés d'API.", 403))
        self.assertNotIn(lane, sat, 'the drawn arbiter, never one that sat')
        self.assertIn('albert:named', result['decider_refused'])
        self.assertIn("n'est pas ouvert par vos clés", result['decider_refused'])
        # A named arbiter without a decision to make is refused as well, and SAID.
        self.assertIn('synthesis', assistant_engine._named_decider(user, 'albert:named', 'vote')[1])

    def test_a_named_arbiter_is_turned_down_before_the_wave_with_the_open_keys(self):
        """2026-12-25 (discussion n° 52) : nine waves of 7 to 13 minutes held with a drawn arbiter —
        the key of the subscription was never the right one, and the answer only said so with the
        result. Asked by the loop (`retry_decider`), an arbiter that is not kept stops the wave
        BEFORE it leaves : nothing runs, nothing counts under the cap, the reason is the precise one
        of the profile and the open keys closest to the name are given. Once per turn : the second
        time, the council is held with the drawn arbiter, as before."""
        from wama.model_manager.models import AIModel
        user = User.objects.create(username='council_named_before')
        args = {'task': 'Q', 'agents': ['facts', 'critique'], 'decide': 'review',
                'decider': 'claude-abo:opus-5-6'}
        # The precise reason is the one of the COMMON door (`check_chat_model`) : the settings, the
        # API and `!modele` read it too — it lived beside the door, for the arbiter alone.
        AIModel.objects.create(model_key='claude-abo:opus-5-6', name='Opus', model_type='llm',
                               execution='cloud', is_available=True, source='claude-abo')
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value=set()), \
                mock.patch('wama.model_manager.services.cloud_models.cloud_refusal',
                           return_value='Le plafond de votre profil ne va pas jusque-là.') as why, \
                mock.patch.object(assistant_engine, '_named_like',
                                  return_value=['claude_code:opus']), \
                mock.patch.object(assistant_engine, '_sub_agent_lanes') as lanes, \
                mock.patch.object(assistant_engine, '_delegate') as delegate:
            result, trace, _ = assistant_engine._delegate_wave(
                user, args, provider='albert', llm_model='x', depth=0, deadline=None, budget=6,
                retry_decider=True)
        lanes.assert_not_called()
        delegate.assert_not_called()
        self.assertEqual([], trace)
        for said in ('claude-abo:opus-5-6', 'Le plafond de votre profil', 'claude_code:opus',
                     "Rien n'a été lancé"):
            self.assertIn(said, result['error'])
        self.assertEqual('claude-abo', why.call_args.args[1], 'the source of the named key')
        self.assertIs(True, result[assistant_engine.DECIDER_RETRY], 'said as DATA to the loop')
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value=set()), \
                mock.patch('wama.model_manager.services.cloud_models.cloud_refusal',
                           return_value='Le plafond de votre profil ne va pas jusque-là.'):
            self.assertEqual(('Le plafond de votre profil ne va pas jusque-là.', 403),
                             assistant_engine.check_chat_model(user, 'claude-abo:opus-5-6'))
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value=set()), \
                mock.patch('wama.model_manager.services.cloud_models.cloud_refusal', return_value=''):
            self.assertIn("n'est pas ouvert par vos clés",
                          assistant_engine.check_chat_model(user, 'claude-abo:opus-5-6')[0],
                          'no precise reason : the common sentence')
        # A key the catalogue does not know keeps the reason of the common door.
        self.assertIn('inconnu', assistant_engine._refusal_reason(user, 'nowhere:none', 'review'))
        # The loop asks for it ONCE per turn — read from the DATA of the refused result, never from
        # its sentence : a refusal that only looks like it (the same words, no mark) asks again.
        sentence = assistant_engine._DECIDER_REFUSED_FIRST.format(key='k', reason='r', open='o')
        call = json.dumps({'tool': DELEGATE_TOOL, 'args': args})
        for refused, asked in (({'error': 'refus', assistant_engine.DECIDER_RETRY: True}, [True, False]),
                               ({'error': sentence}, [True, True])):
            with mock.patch.object(assistant_engine, '_delegate_wave', side_effect=[
                    (refused, [], {}), ({'reports': []}, [], {})]) as wave:
                _turn(parent=(call, call), can_delegate=True)
            self.assertEqual(asked, [c.kwargs['retry_decider'] for c in wave.call_args_list])

    def test_the_open_arbiters_are_the_ones_closest_to_the_name_given(self):
        from wama.model_manager.models import AIModel
        user = User.objects.create(username='council_named_like')
        for key, execution in (('claude_code:opus', 'cloud'), ('claude_code:sonnet', 'cloud'),
                               ('anthropic:claude-opus', 'cloud'), ('ollama:qwen', 'local')):
            AIModel.objects.create(model_key=key, name=key, model_type='llm', execution=execution,
                                   is_available=True, source=key.partition(':')[0])
        # Neither a model PROPOSED and not validated, nor a local one that is not installed : the
        # lot is the LAUNCHABLE one the account sees (`development_models.launchable`).
        AIModel.objects.create(model_key='claude_code:opus-proposed', name='p', model_type='llm',
                               execution='cloud', is_available=True, is_proposed=True, source='claude_code')
        AIModel.objects.create(model_key='ollama:claude-like', name='l', model_type='llm',
                               execution='local', is_available=True, is_downloaded=False, source='ollama')
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value={'claude_code:opus', 'claude_code:sonnet', 'claude_code:opus-proposed'}):
            near = assistant_engine._named_like(user, 'claude-abo:opus-5-6')
            self.assertEqual(['claude_code:opus', 'claude_code:sonnet'], near,
                             'both words first, never a remote the account has not opened')
            with mock.patch.object(assistant_engine, '_sub_agent_candidates',
                                   return_value=(['ilaas:z'], set())):
                self.assertEqual(['ilaas:z'], assistant_engine._named_like(user, 'zzz'),
                                 'no word in common : the lot of the council')

    def test_the_drawn_arbiter_has_its_seat_reserved_before_the_lanes(self):
        """Mesuré le 2026-12-20 (concile du cadre) : five remote models and one local in the lot,
        five hats took the five remote ones, and the arbiter drawn AFTER the opinions only found the
        local one — on a full card, « Arbitre en échec ». The arbiter's seat is reserved first : a
        remote arbiter that never sits, the local completing the opinions. With too few models for
        two opinions besides it, nothing is reserved."""
        user = User.objects.create(username='council_reserved_arbiter')
        remote = ['albert:a', 'albert:b', 'ilaas:c', 'ilaas:d', 'albert:e']

        def wave(lot):
            with mock.patch('wama.common.services.development_models.development_candidates',
                            return_value=lot), \
                    mock.patch('wama.common.services.development_models.dev_cloud_keys',
                               return_value=set()), \
                    mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                               side_effect=lambda k: not k.startswith('ollama:')), \
                    mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                               side_effect=lambda *a, candidates, **k: candidates[0]), \
                    mock.patch.object(assistant_engine, 'assistant_settings', return_value={}), \
                    mock.patch.object(assistant_engine, '_delegate',
                                      return_value=({'report': 'r'}, [], {})) as delegate, \
                    mock.patch.object(assistant_engine, '_synthesise',
                                      return_value=({'text': 'conclu'}, {'role': 'decider'}, {})
                                      ) as synthesise:
                assistant_engine._delegate_wave(
                    user, {'task': 'Q', 'agents': ['facts', 'intuition', 'benefits', 'critique', 'ideas'],
                           'decide': 'synthesis'},
                    provider='albert', llm_model='a', depth=0, deadline=None, budget=6)
            sat = {(c.kwargs['provider'], c.kwargs['llm_model']) for c in delegate.call_args_list}
            return sat, synthesise.call_args.kwargs['lane']

        sat, lane = wave(remote + ['ollama:q'])
        self.assertEqual(('albert', 'a'), lane, 'the best remote, drawn first')
        self.assertNotIn(lane, sat, 'the reserved arbiter never sits')
        self.assertIn(('ollama', 'q'), sat, 'the local completes the opinions')
        self.assertEqual('', assistant_engine._reserved_arbiter(user, 'vote'), 'nothing to conclude')
        with mock.patch('wama.common.services.development_models.development_candidates',
                        return_value=['albert:a', 'ilaas:c']), \
                mock.patch('wama.common.services.development_models.dev_cloud_keys', return_value=set()):
            self.assertEqual('', assistant_engine._reserved_arbiter(user, 'synthesis'),
                             'two models : both give an opinion, nothing reserved')

    def test_a_saturated_local_lane_may_give_way_to_a_remote_one(self):
        """« Cloud si WAMA est saturé » (`ROADMAP §8d` étape 4) : ses distants entrent au lot d'une
        vague, et chaque tirage de couloir les passe à la bascule commune — jamais au tirage direct,
        qui ne les retient pas tant que le local tiré tient sur la carte."""
        user = User.objects.create(username='lane_saturation')
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value=set()), \
                mock.patch('wama.model_manager.services.cloud_models.saturation_cloud_keys',
                           return_value={'albert:x'}), \
                mock.patch('wama.common.services.development_models.agent_candidates',
                           side_effect=lambda user, cloud_keys: sorted(cloud_keys) + ['ollama:a']), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           return_value='ollama:a') as draw:
            lot, cloud = assistant_engine._sub_agent_candidates(user)
            assistant_engine._draw_key(user, lot, cloud, 50)
            self.assertEqual({'albert:x'}, draw.call_args.kwargs['saturation_keys'])
            # The TURN draws by the same switch (`resolve_turn_model`) : its floor lot and its draw.
            with mock.patch.object(assistant_engine, 'assistant_settings', return_value={}):
                assistant_engine.resolve_turn_model(user)
                turn = draw.call_args.kwargs
                # So does the WINDOW RELAY, « the turn's draw replayed » (revérification of
                # 2026-12-15 : it drew without them).
                with mock.patch.object(assistant_engine, '_window_chars', return_value=10 ** 6):
                    assistant_engine._wider_model(user, 'ollama:b', 10)
            relay = draw.call_args.kwargs
            # And the RESUMPTION of an invented turn (`escalation_model`) : a saturated local
            # gives way through the same switch.
            from wama.common.services import development_models
            with mock.patch('wama.model_manager.services.model_selector.select_model',
                            return_value=mock.Mock(model_key='ollama:a')), \
                    mock.patch('wama.common.utils.auto_model.relieved_by_cloud',
                               return_value='albert:x') as relieved:
                resumed = development_models.escalation_model(user, None)
        self.assertEqual(['albert:x', 'ollama:a'], lot)
        self.assertEqual(set(), set(cloud))
        for kwargs in (turn, relay):
            self.assertEqual({'albert:x'}, kwargs['saturation_keys'])
            self.assertEqual(['albert:x', 'ollama:a'], kwargs['candidates'])
        self.assertEqual('albert:x', resumed)
        self.assertEqual(('ollama:a', {'albert:x'}), relieved.call_args.args[:2])

    def test_the_decider_prefers_a_remote_model(self):
        user = User.objects.create(username='council_decider_remote')
        with mock.patch.object(assistant_engine, '_sub_agent_candidates',
                               return_value=(['ollama:big', 'ilaas:z'], set())), \
                mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                           side_effect=lambda key: key == 'ilaas:z'), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           side_effect=lambda *a, candidates, quality_intent, **k: candidates[0]):
            self.assertEqual(('ilaas', 'z'),
                             assistant_engine._decider_lane(user, 'ollama', 'a', set()))

    def test_only_a_council_asks_for_remote_lanes(self):
        user = User.objects.create(username='council_flag')
        for args, expected in (({'task': 'Q', 'agents': ['general', 'critique']}, True),
                               ({'tasks': [{'task': 'a'}, {'task': 'b'}], 'decide': 'synthesis'},
                                True),
                               ({'tasks': [{'task': 'a'}, {'task': 'b'}]}, False)):
            with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                                   return_value=[('ollama', 'a')]) as lanes, \
                    mock.patch.object(assistant_engine, '_delegate',
                                      return_value=({'report': 'r'}, [], {})), \
                    mock.patch.object(assistant_engine, '_synthesise',
                                      return_value=({'text': 'd'}, {'role': 'decider'}, {})), \
                    mock.patch.object(assistant_engine, '_decider_lane',
                                      return_value=('ollama', 'a')):
                assistant_engine._delegate_wave(user, args, provider='ollama', llm_model='a',
                                                depth=0, deadline=None, budget=6)
            self.assertIs(expected, lanes.call_args.kwargs['council'], args)

    def test_the_specialised_agents_are_declared_roles(self):
        from wama.common.utils.assistant_skills import (
            competences_announcement, resolve_domain, role_instructions,
        )
        line, spec = assistant_engine._delegate_tool()
        # 2026-11-16 : + les chapeaux de De Bono (blanc, rouge, jaune, vert ; le noir est `critique`).
        # 2026-11-26 : + le bibliographe (les publications scientifiques, depuis le concile).
        for key in ('critique', 'methodology', 'facts', 'intuition', 'benefits', 'ideas',
                    'bibliography'):
            self.assertEqual(key, resolve_domain(key).key)
            self.assertTrue(role_instructions(key))
            self.assertIn(key, spec['function']['parameters']['properties']['agents']['items']['enum'])
            # Postures d'AGENT : nommées par `delegate`, hors de la liste des compétences que le
            # modèle charge de lui-même ; la ligne de l'utilisateur les nomme (2026-11-10).
            self.assertNotIn(f'- `{key}`', competences_announcement())

    def test_a_six_hats_council_is_a_composition_the_tool_names(self):
        """2026-11-16 : the assistant had « adopted » the six hats by saving a memory, and ran its
        council as ONE agent told to play them all. The hats are declared agents ; five of them fit
        one turn, the sixth (blue) is the decider the tool already has."""
        from wama.common.utils.assistant_skills import role_instructions
        line, spec = assistant_engine._delegate_tool()
        hats = ['facts', 'intuition', 'benefits', 'critique', 'ideas']
        self.assertLessEqual(len(hats), assistant_engine.MAX_DELEGATIONS_PER_TURN)
        self.assertIn(', '.join(hats), line)
        self.assertIn('synthesis', assistant_engine.DECISION_MODES)
        colours = {'facts': 'WHITE', 'intuition': 'RED', 'benefits': 'YELLOW', 'ideas': 'GREEN'}
        for key, colour in colours.items():
            self.assertIn(f'{colour} hat', role_instructions(key))


class CouncilUnderTrialTest(TestCase):
    """L'épreuve du council du 2026-11-04 (pipelines imbriqués) : deux agents ont cherché au lieu de
    juger, deux sont tombés en panne sans être remplacés, une réponse vide a été relue comme un avis,
    et le décideur a conclu sans matière. Chaque garde ici tient l'un de ces quatre défauts."""

    def test_a_council_agent_is_asked_for_an_opinion_an_independent_task_for_a_report(self):
        from wama.common.services.assistant_engine import _COUNCIL_AGENT_BRIEF
        user = User.objects.create(username='trial_brief')
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'success': True, 'response': 'r'}) as sub:
            assistant_engine._delegate(user, {'task': 'Q ?'}, provider='albert', llm_model='m',
                                       depth=0, deadline=None, council=True)
            council_message = sub.call_args.args[1]
            assistant_engine._delegate(user, {'task': 'Q ?'}, provider='albert', llm_model='m',
                                       depth=0, deadline=None)
            task_message = sub.call_args.args[1]
        self.assertTrue(council_message.startswith(_COUNCIL_AGENT_BRIEF))
        self.assertTrue(task_message.startswith(_SUB_AGENT_BRIEF))

    def test_the_wave_tells_each_agent_whether_it_sits_in_a_council(self):
        user = User.objects.create(username='trial_flag')
        for args, expected in (({'task': 'Q', 'agents': ['general', 'critique']}, True),
                               ({'tasks': [{'task': 'a'}, {'task': 'b'}]}, False)):
            with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                                   return_value=[('albert', 'x'), ('ilaas', 'z')]), \
                    mock.patch.object(assistant_engine, '_delegate',
                                      return_value=({'report': 'r'}, [], {})) as delegate:
                assistant_engine._delegate_wave(user, args, provider='albert', llm_model='x',
                                                depth=0, deadline=None, budget=6)
            self.assertEqual({expected}, {c.kwargs['council'] for c in delegate.call_args_list})

    def test_a_turn_without_a_written_answer_says_so_as_data(self):
        user = User.objects.create(username='trial_empty')
        with mock.patch.object(assistant_engine, '_llm_call', return_value=('', {})):
            empty = assistant_engine.run_assistant_turn(user, 'Q ?', provider='ollama', model='m')
        with mock.patch.object(assistant_engine, '_llm_call', return_value=('Réponse.', {})):
            answered = assistant_engine.run_assistant_turn(user, 'Q ?', provider='ollama', model='m')
        self.assertTrue(empty.get('unanswered'))
        self.assertNotIn('unanswered', answered)

    def test_an_unanswered_agent_is_a_failure_not_an_opinion(self):
        user = User.objects.create(username='trial_unanswered')
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'success': True, 'unanswered': True,
                                             'response': '⚠ aucune réponse', 'model': 'm'}):
            result, _, _ = assistant_engine._delegate(user, {'task': 'Q ?'}, provider='albert',
                                                      llm_model='m', depth=0, deadline=None)
        self.assertIn('error', result)
        self.assertNotIn('report', result)

    def test_a_failed_agent_is_replaced_once_and_its_review_follows_the_replacement(self):
        user = User.objects.create(username='trial_replaced')
        served = []

        def delegate(user, task_args, *, provider, llm_model, **k):
            served.append((provider, llm_model))
            if provider == 'ilaas' and llm_model == 'busy':
                return {'error': 'Sous-agent en échec : busy'}, [], {}
            return {'report': f'avis de {llm_model}', 'model': llm_model}, [], {}

        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               return_value=[('albert', 'x'), ('ilaas', 'busy')]), \
                mock.patch.object(assistant_engine, '_delegate', side_effect=delegate), \
                mock.patch.object(assistant_engine, '_replacement_lane',
                                  return_value=('ilaas', 'spare')) as spare, \
                mock.patch.object(assistant_engine, '_peer_review',
                                  return_value=([], [], {})) as review, \
                mock.patch.object(assistant_engine, '_synthesise',
                                  return_value=({'text': 'd'}, {'role': 'decider'}, {})), \
                mock.patch.object(assistant_engine, '_decider_lane',
                                  return_value=('ilaas', 'd')) as decider_lane:
            result, trace, _ = assistant_engine._delegate_wave(
                user, {'task': 'Q', 'agents': ['general', 'critique'], 'decide': 'review'},
                provider='albert', llm_model='x', depth=0, deadline=None, budget=6)
        self.assertEqual({'albert:x', 'ilaas:busy'}, spare.call_args.args[1] - {'ilaas:spare'})
        self.assertEqual(['avis de x', 'avis de spare'], [r['report'] for r in result['reports']])
        self.assertEqual(('ilaas', 'spare'), served[-1])
        self.assertIn('busy', trace[1]['replaced'])
        # Sa relecture tourne sur le remplaçant, qui a écrit l'avis — pas sur le modèle en panne.
        lanes, assignment = review.call_args.args[3], review.call_args.args[4]
        self.assertEqual(('ilaas', 'spare'), lanes[assignment[1]])
        # Le décideur est tiré HORS du remplaçant aussi : il a donné un avis. Le modèle en panne, lui,
        # n'en a donné aucun : il peut arbitrer (2026-12-08, session e7).
        self.assertIn('ilaas:spare', decider_lane.call_args.args[3])
        self.assertNotIn('ilaas:busy', decider_lane.call_args.args[3])

    def test_a_failed_arbiter_is_replaced_once_and_the_turn_says_when_it_concludes_itself(self):
        # 2026-12-08 (session e7) : l'arbitre local, GPU occupé, n'a rien rendu en 3 min ; il
        # n'avait pas de remplaçant, et l'assistant concluait seul sans le dire.
        user = User.objects.create(username='trial_arbiter_replaced')

        def wave(decisions):
            with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                                   return_value=[('albert', 'x'), ('ilaas', 'z')]), \
                    mock.patch.object(assistant_engine, '_delegate',
                                      return_value=({'report': 'r'}, [], {})), \
                    mock.patch.object(assistant_engine, '_decider_lane',
                                      side_effect=[('albert', 'd1'), ('ilaas', 'd2')]) as lane, \
                    mock.patch.object(assistant_engine, '_synthesise',
                                      side_effect=[(d, {'role': 'decider'}, {})
                                                   for d in decisions]):
                result, trace, _ = assistant_engine._delegate_wave(
                    user, {'task': 'Q', 'agents': ['facts', 'critique'], 'decide': 'synthesis'},
                    provider='albert', llm_model='x', depth=0, deadline=None, budget=6)
            return result['decision'], trace, lane

        decision, trace, lane = wave([{'error': 'Décideur en échec : délai'}, {'text': 'conclu'}])
        self.assertEqual('conclu', decision['text'])
        self.assertEqual(['albert:d1'], decision['replaced'])
        # 2026-12-25 : pourquoi l'arbitre CHOISI n'a pas arbitré se dit aussi (seule l'erreur du
        # remplaçant l'était — la cause, celle du premier, restait au journal).
        self.assertEqual(['albert:d1 — Décideur en échec : délai'], decision['replaced_errors'])
        self.assertIn('albert:d1', lane.call_args_list[1].args[4])     # jamais tiré deux fois
        self.assertEqual(2, [e.get('role') for e in trace].count('decider'))
        decision, _, _ = wave([{'error': 'Décideur en échec : délai'},
                               {'error': 'Décideur sans réponse : ⚠'}])
        self.assertIn('albert:d1, ilaas:d2', decision['error'])
        # 2026-12-26 : what the READER is shown (`error`, printed by the exported document) is the
        # fact ; the instruction to the model of the turn travels apart (`next_step`).
        self.assertNotIn('Dis à', decision['error'])
        self.assertIn('TIENNE', decision['next_step'])
        self.assertIn('albert:d1 — Décideur en échec : délai ; ilaas:d2 — Décideur sans réponse',
                      decision['error'], "l'échec de CHAQUE arbitre, pas du dernier seul")
        self.assertNotIn('Dis à', assistant_engine._NO_ARBITER)
        self.assertIn('TIENNE', assistant_engine._CONCLUDE_YOURSELF)
        # Un arbitre CHOISI en échec se remplace par le tirage, comme les autres.
        with mock.patch.object(assistant_engine, 'assistant_settings',
                               return_value={'council_decider': 'ilaas:z'}), \
                mock.patch.object(assistant_engine, '_sub_agent_candidates',
                                  return_value=(['albert:x', 'albert:y'], set())), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           side_effect=lambda *a, candidates, **k: candidates[0]):
            self.assertEqual(('ilaas', 'z'), assistant_engine._decider_lane(user, 'a', 'x', set()))
            self.assertEqual(('albert', 'y'), assistant_engine._decider_lane(
                user, 'a', 'x', {'albert:x'}, ['ilaas:z']))
        # Une réponse VIDE du décideur est un échec, pas une conclusion.
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'response': '⚠ vide', 'unanswered': True}):
            decision, _, _ = assistant_engine._synthesise(
                user, 'Q', {'letters': {'A': 0}, 'text': 'Avis [A] :\nr'}, lane=('albert', 'd'),
                depth=0, deadline=None)
        self.assertIn('error', decision)

    def test_a_silent_lane_is_asked_once_and_an_answering_remote_takes_its_tasks(self):
        """2026-12-25 (discussion n° 52) : the council lot of the account held one remote for the
        opinions and one local to load, on a busy card — the local cost 180 s for EACH of its two
        or three tasks, and their opinions were lost, wave after wave. A lane whose model did not
        answer is not asked again ; without a fresh model, a REMOTE lane of the wave that still
        answers takes its tasks, and the result SAYS that every opinion comes from one model."""
        user = User.objects.create(username='trial_silent_lane')

        decided, arbiter_lanes, arbiter_calls = [], [], []

        def wave(lanes, failing, empty=None, arbiter_answer=None, **more):
            served, said = [], []

            def delegate(user, task_args, *, provider, llm_model, **k):
                served.append((task_args['domain'], provider))
                if provider == failing:
                    return {'error': 'Sous-agent en échec : délai'}, [], {}
                if (task_args['domain'], provider) == empty:
                    return {'error': 'Sous-agent sans rapport : ⚠ vide', 'unanswered': True}, [], {}
                return {'report': f"avis {task_args['domain']}", 'model': llm_model}, [], {}

            with mock.patch.object(assistant_engine, '_sub_agent_lanes', return_value=list(lanes)), \
                    mock.patch.object(assistant_engine, '_delegate', side_effect=delegate), \
                    mock.patch.object(assistant_engine, '_replacement_lane', return_value=None), \
                    mock.patch.object(assistant_engine, '_reserved_arbiter', return_value=''), \
                    mock.patch.object(assistant_engine, '_decider_lane', return_value=('albert', 'arb')), \
                    mock.patch.object(assistant_engine, '_peer_review') as review, \
                    mock.patch.object(assistant_engine, '_synthesise', return_value=(
                        arbiter_answer or {'text': 'conclusion', 'model': 'albert:arb'},
                        {'role': 'decider'}, {})) as arbiter, \
                    mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                               side_effect=lambda key: not key.startswith('ollama')):
                result, trace, _ = assistant_engine._delegate_wave(
                    user, {'task': 'Q', 'agents': ['a', 'b', 'c', 'd', 'e'], **more}, provider='ilaas',
                    llm_model='g', depth=0, deadline=None, budget=6, say=said.append)
            decided.append((review.called, arbiter.called))
            arbiter_lanes.append(arbiter.call_args.kwargs.get('lane') if arbiter.called else None)
            arbiter_calls.append(arbiter.call_count)
            return result, trace, served, said

        result, trace, served, said = wave([('ilaas', 'g'), ('ollama', 'local')], 'ollama')
        self.assertEqual(1, [provider for _, provider in served].count('ollama'),
                         'the silent local is asked ONCE, not once per task')
        self.assertEqual([f'avis {d}' for d in 'abcde'], [r.get('report') for r in result['reports']])
        self.assertIn('délai', trace[1]['replaced'])
        self.assertIn("n'a pas répondu", trace[3]['replaced'])
        self.assertIn('ilaas:g', result['one_model'])
        # The wave SAYS where it stands (`WAMA_HARNESS §9`, chantier 4 — sub-agents on screen).
        self.assertEqual('Concile réuni : 5 avis demandés (ilaas:g, ollama:local).', said[0])
        self.assertIn("ollama:local n'a pas répondu : sa tâche est confiée à ilaas:g.", said)
        self.assertEqual(5, sum(' reçu (' in line for line in said))
        self.assertTrue(any(line.startswith('Avis 5/5 ') for line in said))
        # Contre-épreuve : a LOCAL lane never takes the tasks of another — it gets one call at a time.
        result, _, served, _ = wave([('ollama', 'local'), ('ilaas', 'g')], 'ilaas')
        self.assertEqual(['error' in r for r in result['reports']], [False, True, False, True, False])
        self.assertEqual(1, [provider for _, provider in served].count('ilaas'))
        self.assertIn('ollama:local', result['one_model'], 'three opinions, one model : said too')
        self.assertNotIn('decision', result, 'no decision was asked : the opinions and the note')
        # Opinions of ONE model are not a council (Fabien, 2026-12-07 — `_COUNCIL_NEEDS_MODELS`,
        # applied to what the wave RENDERED) : neither cross-reviews (the model would rank its own
        # opinions), nor arbiter, nor vote. The opinions are kept, and the result says whose the
        # conclusion is.
        from wama.common.services import user_discussions
        for decide in ('review', 'synthesis', 'vote'):
            with mock.patch.object(assistant_engine, '_tally') as tally:
                result, _, _, _ = wave([('ilaas', 'g'), ('ollama', 'local')], 'ollama', decide=decide,
                                       **({'options': ['oui', 'non']} if decide == 'vote' else {}))
            self.assertEqual((False, False, False), (*decided[-1], tally.called), decide)
            self.assertEqual(decide, result['decision']['mode'])
            self.assertIn("pas un concile", result['decision']['error'])
            # What the READER is told (the exported document shows it) is not the note to the model.
            self.assertNotIn("Dis-le", result['decision']['error'])
            self.assertIn("Dis-le", result['one_model'])
            self.assertEqual(5, sum('report' in r for r in result['reports']), 'the opinions are kept')
            conclusion = user_discussions.wave_sections({'tool': DELEGATE_TOOL, 'result': result})[-1]
            self.assertIn("pas un concile", conclusion[1], decide)
            self.assertNotIn('aucune voix', conclusion[1], 'a vote set aside is not a vote without voices')
        # ONE opinion rendered out of several asked (the other lanes failed, nothing took their
        # tasks) is one model too : no « decision of the council » on a single opinion.
        lone = {'a': 'ilaas'}

        def one_answers(u, task_args, *, provider, llm_model, **kw):
            if lone.get(task_args['domain']) == provider:
                return {'report': 'avis a', 'model': llm_model}, [], {}
            return {'error': 'Sous-agent en échec : délai'}, [], {}

        with mock.patch.object(assistant_engine, '_sub_agent_lanes',
                               return_value=[('ilaas', 'g'), ('albert', 'm')]), \
                mock.patch.object(assistant_engine, '_delegate', side_effect=one_answers), \
                mock.patch.object(assistant_engine, '_replacement_lane', return_value=None), \
                mock.patch.object(assistant_engine, '_reserved_arbiter', return_value=''), \
                mock.patch.object(assistant_engine, '_synthesise') as arbiter, \
                mock.patch('wama.model_manager.services.cloud_models.is_cloud_key', return_value=True):
            result, _, _ = assistant_engine._delegate_wave(
                user, {'task': 'Q', 'agents': ['a', 'b'], 'decide': 'synthesis'}, provider='ilaas',
                llm_model='g', depth=0, deadline=None, budget=6)
            self.assertEqual((False, 1), (arbiter.called, sum('report' in r for r in result['reports'])))
            self.assertIn("pas un concile", result['decision']['error'])
            # … and three ASKED of which the budget of the turn kept one (places taken by a first wave).
            result, _, _ = assistant_engine._delegate_wave(
                user, {'task': 'Q', 'agents': ['a', 'b', 'c'], 'decide': 'synthesis'}, provider='ilaas',
                llm_model='g', depth=0, deadline=None, budget=2)
        self.assertEqual((False, 1), (arbiter.called, len(result['reports'])))
        self.assertIn("pas un concile", result['decision']['error'])
        # 2026-12-26 (Fabien) : the arbiter the user CHOSE — named in the request, or their setting —
        # and of ANOTHER model than the opinions concludes anyway : alone, without cross-reviews, and
        # no DRAWN arbiter takes its seat when it fails. A drawn arbiter never does (above).
        for how in ('named', 'setting'):
            for decide in ('review', 'synthesis'):
                with mock.patch.object(assistant_engine, 'assistant_settings', return_value=(
                        {'council_decider': 'claude_code:opus'} if how == 'setting' else {})), \
                        mock.patch.object(assistant_engine, '_named_decider', return_value=(
                            'claude_code:opus' if how == 'named' else '', '')):
                    result, _, _, said = wave([('ilaas', 'g'), ('ollama', 'local')], 'ollama',
                                              decide=decide)
                self.assertEqual((False, True), decided[-1], f'{how}, {decide} : no review, the arbiter')
                self.assertEqual(assistant_engine._lane_of('claude_code:opus'), arbiter_lanes[-1])
                self.assertEqual('conclusion', result['decision']['text'])
                self.assertIn('claude_code:opus', result['one_model'])
                self.assertIn("pas celle d'un concile", result['decision']['one_model'])
                self.assertTrue(any('conclut seul' in line for line in said))
                shown = user_discussions.wave_sections({'tool': DELEGATE_TOOL, 'result': result})[-1][1]
                self.assertLess(shown.index("pas celle d'un concile"), shown.rindex('conclusion'),
                                'the mention, then what the arbiter concluded')
        # The chosen arbiter fails : said, and nobody is drawn in its place.
        with mock.patch.object(assistant_engine, '_named_decider', return_value=('claude_code:opus', '')):
            result, _, _, _ = wave([('ilaas', 'g'), ('ollama', 'local')], 'ollama', decide='synthesis',
                                   arbiter_answer={'error': 'Décideur en échec : délai'})
        self.assertEqual(1, arbiter_calls[-1], 'one attempt : the chosen arbiter, no replacement')
        self.assertIn('claude_code:opus — Décideur en échec', result['decision']['error'])
        # … and nothing then says that it concluded (a fresh review, 2026-12-26 : both sentences
        # stated « la conclusion est celle de l'arbitre » beside « conclus toi-même », and the
        # exported document printed it above « Sans conclusion »).
        self.assertIn("n'a pas conclu", result['one_model'])
        self.assertIn('la TIENNE', result['one_model'])
        self.assertNotIn('est la sienne seule', result['one_model'])
        shown = user_discussions.wave_sections({'tool': DELEGATE_TOOL, 'result': result})[-1][1]
        self.assertIn("l'arbitre choisi n'a pas conclu", shown)
        self.assertNotIn("est celle de l'arbitre choisi", shown)
        self.assertIn('Sans conclusion', shown)
        # The chosen arbiter IS the model of the opinions : it would judge its own — nothing concludes.
        with mock.patch.object(assistant_engine, '_named_decider', return_value=('ilaas:g', '')):
            result, _, _, _ = wave([('ilaas', 'g'), ('ollama', 'local')], 'ollama', decide='synthesis')
        self.assertEqual((False, False), decided[-1])
        self.assertIn("pas un concile", result['decision']['error'])
        # Contre-épreuve : two models gave opinions — the council decides as before.
        wave([('ilaas', 'g'), ('albert', 'm')], None, decide='synthesis')
        self.assertEqual((False, True), decided[-1])
        # A lane that answered EMPTY to one task is not silent (the model answers : `unanswered`,
        # as data) : this task goes to the other lane, and ITS next ones are still asked to it.
        result, trace, served, _ = wave([('ilaas', 'g'), ('albert', 'm')], None, empty=('b', 'albert'))
        self.assertEqual([('b', 'albert'), ('b', 'ilaas'), ('d', 'albert')],
                         [call for call in served if call[0] in 'bd'])
        self.assertEqual([f'avis {d}' for d in 'abcde'], [r.get('report') for r in result['reports']])
        self.assertNotIn('one_model', result)

    def test_a_second_wave_in_the_same_discussion_is_turned_down_with_the_state_of_the_first(self):
        """A message sent while a council runs starts a second turn (the server finishes the first,
        `WAMA_LLM`) : nine councils were started in discussion n° 52, several at once on the same
        models. The second wave does not leave ; the model reads where the first one stands."""
        call = json.dumps({'tool': DELEGATE_TOOL, 'args': {'task': 'Q'}})
        with mock.patch.object(assistant_engine, '_other_waves',
                               return_value='depuis 4 min — Avis 3/5 reçu'), \
                mock.patch.object(assistant_engine, '_delegate_wave') as wave:
            result, _, _ = _turn(parent=(call,), can_delegate=True)
        wave.assert_not_called()
        error = result['tool_steps'][0]['result']['error']
        self.assertIn('depuis 4 min — Avis 3/5 reçu', error)
        self.assertIn("rien n'a été relancé", error)
        # Contre-épreuve : nothing else runs in the discussion — the wave leaves.
        result, _, _ = _turn(parent=(call,), can_delegate=True)
        self.assertIn('reports', result['tool_steps'][0]['result'])

    def test_the_engine_marks_the_wave_of_its_turn_and_lifts_the_mark_whatever_happens(self):
        """Fresh review of 2026-12-25 : the guards replaced `_other_waves` and `note_running` — none
        saw the mark the ENGINE sets. A real turn under its mark : the wave is said while it runs
        (what refuses a second one, `_other_waves`), lifted once it has returned — or failed, or
        was turned down before leaving, which says nothing to read."""
        from wama.common.services import conversation_store as store
        marker = User.objects.create(username='trial_wave_mark')
        call = json.dumps({'tool': DELEGATE_TOOL, 'args': {'task': 'Q'}})

        def mark():
            return store.running_turns(marker, 't')[0]

        for outcome, said in ((({'reports': [{'task': 'Q', 'report': 'r'}]}, [{'task': 'Q'}], {}),
                               'Je lis les rapports des sous-agents.'),
                              (({'error': 'refus'}, [], {}), ''),
                              (RuntimeError('panne'), '')):
            with self.subTest(outcome=type(outcome).__name__, said=said):
                during = []

                def wave(*a, **k):
                    during.append((mark()['wave'], mark()['doing']))
                    if isinstance(outcome, Exception):
                        raise outcome
                    return outcome

                with store.turn_running(marker, 't', 'question'):
                    with mock.patch.object(assistant_engine, '_delegate_wave', side_effect=wave), \
                            mock.patch.object(store, 'claim_wave', wraps=store.claim_wave) as taken:
                        try:
                            _turn(parent=(call,), can_delegate=True)
                        except RuntimeError:
                            pass
                    self.assertEqual([(True, 'Sous-agents : tirage des modèles.')], during)
                    # 2026-12-26 : read « no other wave » and mark its own in ONE gesture
                    # (`claim_wave`, under the lock of the marks) — read then marked, two turns of
                    # one discussion started at the same instant both left.
                    taken.assert_called_once_with(assistant_engine._WAVE_DRAWING)
                    self.assertEqual((False, said), (mark()['wave'], mark()['doing']))
        self.assertEqual([], store.running_turns(marker, 't'))

    def test_a_wave_too_long_for_the_turn_points_to_the_document_not_to_a_new_wave(self):
        """Fresh review of 2026-12-25 : the cut of a wave was said in the HISTORY only. In the turn
        itself, a result over the bound told the model to « call the tool again with a filter » —
        for sub-agents, to start the council again. It names the document instead."""
        long = {'reports': [{'task': 'Q', 'report': 'x' * (assistant_engine.TOOL_RESULT_CHARS + 10)}]}
        said = assistant_engine._tool_result_message(
            DELEGATE_TOOL, long, limit=assistant_engine.TOOL_RESULT_CHARS, announce=True)['content']
        self.assertIn("make_document(source='reports')", said)
        self.assertNotIn("rappelle l'outil", said)
        other = assistant_engine._tool_result_message(
            'search_web', long, limit=assistant_engine.TOOL_RESULT_CHARS, announce=True)['content']
        self.assertIn("rappelle l'outil", other, 'contre-épreuve : another tool is called again')
        self.assertNotIn('make_document', other)

    def test_the_turn_says_what_it_does_and_a_sub_agent_stays_quiet(self):
        """Fabien, 2026-12-25 : « explique mieux ce qu'il fait plutôt que de rester muet ». The turn
        says the tool it runs and where its wave stands (event `progress`) ; a sub-agent says
        nothing — it would overwrite the line of the turn that waits for it."""
        from wama.common.services import conversation_store
        events, noted = [], []
        with mock.patch.object(conversation_store, 'note_running',
                               side_effect=lambda text, **_k: noted.append(text)):
            _turn(can_delegate=True, on_event=events.append)
        said = [e['text'] for e in events if e.get('type') == 'progress']
        # The same lines go to the mark of the turn (the reloaded page, the next turn) — and the
        # sub-agent, whose events nobody listens to, must not write THERE either.
        self.assertEqual(said, noted)
        self.assertEqual('Sous-agents : tirage des modèles.', said[0])
        self.assertIn('1 sous-agent(s) lancé(s) (ollama:m).', said)
        self.assertTrue(any(line.startswith('Rapport 1/1 reçu (') for line in said), said)
        self.assertEqual('Je lis les rapports des sous-agents.', said[-1])
        self.assertFalse([line for line in said if 'search_web' in line], 'the tool of the SUB-agent')
        events.clear()
        _turn(parent=(SEARCH,), on_event=events.append)
        kinds = [(e['type'], e.get('text')) for e in events if e['type'] in ('progress', 'step')]
        self.assertEqual([('progress', 'Outil en cours : search_web.'), ('step', None),
                          ('progress', 'Je lis le résultat de search_web.')], kinds,
                         'said BEFORE the tool runs, the step after — then the tool is no longer '
                         '« en cours » while the model reads what it gave (2026-12-26)')

    def test_a_tool_reads_the_steps_of_its_own_turn(self):
        """`make_document(source='reports')` hands the reports of the wave the SAME answer ran ; the
        steps of a turn are written in the discussion at its end only. The loop lends them to the
        tool it runs (`tool_trace.during_turn`) and takes them back."""
        from wama.common.services import tool_trace
        seen = []

        def run(name, args, user, **_options):
            seen.append([step['tool'] for step in tool_trace.turn_steps()])
            return SUB_RESULT
        replies = iter((SEARCH, '{"tool": "search_web", "args": {"query": "autre"}}'))
        user = User.objects.create(username='trial_turn_steps')
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=lambda *a, **k: (
                next(replies, 'Réponse finale.'), {'input_tokens': 1, 'output_tokens': 1})), \
                mock.patch('wama.tool_api.execute_tool', side_effect=run):
            assistant_engine.run_assistant_turn(user, 'q', provider='ollama', model='m')
        self.assertEqual([[], ['search_web']], seen)
        self.assertEqual([], tool_trace.turn_steps(), 'nothing is left once the turn has ended')

    def test_the_replacement_is_a_remote_model_the_wave_has_not_taken(self):
        user = User.objects.create(username='trial_spare')
        with mock.patch.object(assistant_engine, '_sub_agent_candidates',
                               return_value=(['ollama:a', 'albert:x', 'ilaas:z'], set())), \
                mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                           side_effect=lambda key: not key.startswith('ollama:')), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           side_effect=lambda *a, candidates, **k: candidates[0]):
            self.assertEqual(('ilaas', 'z'),
                             assistant_engine._replacement_lane(user, {'albert:x'}))
            # No remote left (2026-12-13, a council with as many remotes as hats) : ONE local, as the
            # lanes complete a council — never a second local lane beside one the wave already runs.
            self.assertEqual(('ollama', 'a'),
                             assistant_engine._replacement_lane(user, {'albert:x', 'ilaas:z'}))
            self.assertIsNone(assistant_engine._replacement_lane(
                user, {'albert:x', 'ilaas:z', 'ollama:b'}))

    def test_the_decider_leaves_a_point_without_argument_open(self):
        from wama.common.services.assistant_engine import _DECIDER_BRIEF
        self.assertIn("reste ouvert", _DECIDER_BRIEF)
        self.assertIn("pas d'avis exploitable", _DECIDER_BRIEF)

    # ── Rejouée, corrections en place : les trois défauts qui restaient ──────────────────────

    def _scripted_turn(self, replies, **options):
        """Un tour dont chaque appel au modèle rend la réponse suivante de `replies` — (texte,
        usage). Rend (résultat, messages vus par appel, outils exécutés). `options` : les bornes du
        tour (`run_assistant_turn`)."""
        user = User.objects.create(username=f'trial_turn_{User.objects.count()}')
        script, seen, executed = iter(replies), [], []

        def llm(messages, *a, **k):
            seen.append([dict(m) for m in messages])
            return next(script)

        def run(name, args, user, **_options):
            executed.append((name, args))
            return {'results': []}

        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm), \
                mock.patch('wama.tool_api.execute_tool', side_effect=run):
            result = assistant_engine.run_assistant_turn(user, 'Q ?', provider='albert', model='m',
                                                         **options)
        return result, seen, executed

    def test_the_cut_crosses_the_declared_source_up_to_the_turn(self):
        """`llm_chat(outcome=…)` → `chat_with_source` → `_llm_call` : la coupure arrive au tour."""
        def chat(messages, *, outcome=None, **k):
            outcome['cut'] = True
            return 'début', None

        with mock.patch('wama.common.utils.llm_utils.llm_chat', side_effect=chat), \
                mock.patch('wama.common.privacy.gate.privacy_gate', return_value=None):
            text, usage = assistant_engine._llm_call([{'role': 'user', 'content': 'Q'}], 'm',
                                                     'albert')
        self.assertEqual(('début', True), (text, usage.get('cut')))

    def test_a_cut_reply_gets_its_end_once_and_is_glued(self):
        from wama.common.services.assistant_engine import _CUT_CONTINUE_PROMPT
        result, seen, _ = self._scripted_turn([('Première part, ', {'cut': True}),
                                               ('et la fin.', {})])
        self.assertEqual('Première part, et la fin.', result['response'])
        self.assertNotIn('cut', result)
        self.assertEqual(_CUT_CONTINUE_PROMPT, seen[1][-1]['content'])

    def test_a_reply_still_cut_says_so_as_data_and_in_words(self):
        from wama.common.services.assistant_engine import _CUT_NOTICE
        result, seen, _ = self._scripted_turn([('Début, ', {'cut': True}),
                                               ('suite', {'cut': True})])
        self.assertEqual(2, len(seen))                               # une seule suite demandée
        self.assertTrue(result.get('cut'))
        self.assertTrue(result['response'].startswith('Début, suite'))
        self.assertIn(_CUT_NOTICE, result['response'])

    def test_a_tool_call_cut_in_two_becomes_a_call_again(self):
        result, _, executed = self._scripted_turn([
            ('{"tool": "search_docs", "args": {"query": "pip', {'cut': True}),
            ('elines"}}', {}), ('Réponse.', {})])
        self.assertEqual([('search_docs', {'query': 'pipelines'})], executed)
        self.assertEqual('Réponse.', result['response'])

    def test_a_malformed_call_to_a_known_tool_is_asked_again_not_shown(self):
        from wama.common.services.assistant_engine import _MALFORMED_CALL_PROMPT
        result, seen, executed = self._scripted_turn([
            ('```json\n{"tool": "search_docs", "args": {"query": "x"}\n', {}),
            ('{"tool": "search_docs", "args": {"query": "x"}}', {}), ('Réponse.', {})])
        self.assertEqual(_MALFORMED_CALL_PROMPT, seen[1][-1]['content'])
        self.assertEqual([('search_docs', {'query': 'x'})], executed)
        self.assertEqual('Réponse.', result['response'])

    def test_unreadable_arguments_are_said_and_a_repeated_envelope_is_unfolded(self):
        """Discussion n° 52, four calls of `delegate` answered « `task` est requis » : the provider
        had handed arguments it could not read (`_raw`, a JSON cut by the length limit) or the
        envelope twice (`{"args": …}`). What reads is read ; what does not is SAID, nothing runs."""
        from wama.common.services.assistant_engine import _readable_args
        for given in ({'args': {'task': 'Q'}}, {'args': '{"task": "Q"}'}, {'_raw': '{"task": "Q"}'},
                      {'args': {'_raw': '{"task": "Q"}'}}):
            self.assertEqual(({'task': 'Q'}, 0), _readable_args(DELEGATE_TOOL, given), given)
        self.assertEqual(17, _readable_args(DELEGATE_TOOL, {'_raw': '{"task": "Q coupé'})[1])
        # A tool outside the registry (development surface, program) may have a parameter `args`.
        self.assertEqual(({'args': {'x': 1}}, 0), _readable_args('a_program_tool', {'args': {'x': 1}}))
        self.assertEqual(({'query': 'x'}, 0), _readable_args('search_docs', {'query': 'x'}))
        cut = json.dumps({'tool': 'search_docs', 'args': {'_raw': '{"query": "pip'}})
        result, _, executed = self._scripted_turn([(cut, {}), ('Réponse.', {})])
        self.assertEqual([], executed)
        self.assertIn('illisibles (14 caractères', result['tool_steps'][0]['result']['error'])
        # 2026-12-26 : the same cut call came back up to the limit of the turn (four in a row in
        # discussion n° 52, each paid with a model call). TWO in a row : the turn concludes — one
        # last call without tool, told why. A readable call in between starts the count again.
        from wama.common.services.assistant_engine import _UNREADABLE_STOP_PROMPT
        result, seen, executed = self._scripted_turn([(cut, {}), (cut, {}), ('Réponse.', {})])
        self.assertEqual((2, 3), (len(result['tool_steps']), len(seen)))
        # The answer says what was turned away, like every refusal of a turn (`_refusals_notice`).
        self.assertTrue(result['response'].startswith('Réponse.'), result['response'])
        self.assertIn('illisibles', result['response'])
        self.assertEqual(_UNREADABLE_STOP_PROMPT, seen[-1][-1]['content'])
        fine = json.dumps({'tool': 'search_docs', 'args': {'query': 'x'}})
        result, seen, executed = self._scripted_turn([(cut, {}), (fine, {}), (cut, {}), ('Réponse.', {})])
        self.assertEqual((3, [('search_docs', {'query': 'x'})]),
                         (len(result['tool_steps']), executed))
        self.assertNotIn(_UNREADABLE_STOP_PROMPT, [m['content'] for m in seen[-1]])

    def test_a_call_ollama_cannot_parse_is_asked_again_not_a_failed_turn(self):
        """Tours 1116, 1118, 1126 (09/12, `gemma4:12b`) : l'analyseur d'appels d'Ollama coupe le
        tour — avant le flux (`expected 'call:' prefix`) ou pendant (`expected '{' in tool call`)
        —, et le tour finissait en erreur 500. Un renvoi, comme pour un JSON illisible."""
        from wama.common.services.assistant_engine import _MALFORMED_CALL_PROMPT, _ollama_error
        for body in ('{"error":"expected \'call:\' prefix"}', '{"error":"expected \'{\' in tool call"}'):
            result, seen, _ = self._scripted_turn([(None, _ollama_error(body, 500)),
                                                   ('Réponse.', {})])
            self.assertEqual(_MALFORMED_CALL_PROMPT, seen[1][-1]['content'], body)
            self.assertEqual('Réponse.', result['response'], body)
        result, seen, _ = self._scripted_turn([(None, _ollama_error(body, 500))] * 2)
        self.assertEqual(2, len(seen), 'one retry only')
        self.assertIn('tool call', result['error'])
        self.assertNotIn('malformed_call', _ollama_error('{"error":"model not found"}', 404),
                         'any other Ollama error stays a failure of the provider')

    def test_an_error_inside_the_ollama_stream_is_not_a_partial_answer(self):
        """Une ligne `{"error": …}` en cours de flux était sautée : le texte partiel revenait
        comme une réponse complète."""
        lines = ['{"message": {"content": "Je cherche"}}', '{"error": "expected \'{\' in tool call"}']
        response = mock.MagicMock(status_code=200)
        response.iter_lines.return_value = lines
        client = mock.MagicMock()
        client.__enter__.return_value.stream.return_value.__enter__.return_value = response
        with mock.patch('httpx.Client', return_value=client):
            text, error = assistant_engine._ollama_stream('http://o/api/chat', {'model': 'm'},
                                                          lambda _f: None)
        self.assertIsNone(text)
        self.assertTrue(error['malformed_call'])
        # Closed without its end message : Ollama stopped on the way, the beginning is not the answer.
        response.iter_lines.return_value = lines[:1]
        with mock.patch('httpx.Client', return_value=client):
            text, error = assistant_engine._ollama_stream('http://o/api/chat', {'model': 'm'},
                                                          lambda _f: None)
        self.assertIsNone(text)
        self.assertIn('interrompue avant sa fin', error['error'])

    def test_an_unknown_tool_name_stays_text_and_is_not_asked_again(self):
        text = 'Exemple de format : {"tool": "outil_inconnu", "args": {'
        result, seen, _ = self._scripted_turn([(text, {})])
        self.assertEqual(1, len(seen))
        self.assertEqual(text, result['response'])

    def test_a_cut_opinion_reaches_its_readers_marked_as_cut(self):
        user = User.objects.create(username='trial_cut_opinion')
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'success': True, 'response': 'avis', 'cut': True}):
            result, _, _ = assistant_engine._delegate(user, {'task': 'Q ?'}, provider='albert',
                                                      llm_model='m', depth=0, deadline=None)
        self.assertTrue(result['cut'])
        text = assistant_engine._anonymise([result, {'report': 'entier'}])['text']
        self.assertEqual(1, text.count('COUPÉ'))

    # ── 2026-12-14 : les avis du concile coupés au plafond d'un tour ordinaire ───────────────

    def test_several_ends_glue_each_new_part_once(self):
        result, seen, _ = self._scripted_turn([('A, ', {'cut': True}), ('B, ', {'cut': True}),
                                               ('C.', {})], cut_continuations=3)
        self.assertEqual('A, B, C.', result['response'])
        said = [m['content'] for m in seen[2] if m['role'] == 'assistant']
        self.assertEqual(['A, ', 'B, '], said, 'each part joins the exchange once, never glued twice')

    def test_a_one_round_turn_still_gets_its_end_and_not_the_closing_prompt(self):
        """The arbiter has a single round: its asked end used to meet the closing prompt."""
        from wama.common.services.assistant_engine import _CUT_CONTINUE_PROMPT
        result, seen, _ = self._scripted_turn([('Début, ', {'cut': True}), ('fin.', {})],
                                              max_iterations=1, allowed_tools=frozenset())
        self.assertEqual(_CUT_CONTINUE_PROMPT, seen[1][-1]['content'])
        self.assertEqual('Début, fin.', result['response'])
        self.assertNotIn('cut', result)

    def test_the_council_reads_its_reply_ceiling_from_the_limits_page(self):
        from wama.accounts import limits
        admin = User.objects.create(username='trial_council_limit_admin')
        user = User.objects.create(username='trial_council_limit')
        limits.set_rule(admin, 'user', user.pk, limits.COUNCIL_REPLY_TOKENS, 12345)
        expected = {'reply_tokens': 12345, 'cut_continuations': assistant_engine.COUNCIL_CONTINUATIONS}
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'response': 'avis', 'model': 'm'}) as turn:
            assistant_engine._delegate(user, {'task': 'Q ?'}, provider='albert', llm_model='m',
                                       depth=0, deadline=None, council=True)
            council = turn.call_args.kwargs
            assistant_engine._delegate(user, {'task': 'Q ?'}, provider='albert', llm_model='m',
                                       depth=0, deadline=None)
            plain = turn.call_args.kwargs
            assistant_engine._synthesise(user, 'Q', {'letters': {'A': 0}, 'text': 'Avis [A] : r'},
                                         lane=('albert', 'd'), depth=0, deadline=None)
            arbiter = turn.call_args.kwargs
        self.assertEqual(expected, {k: council[k] for k in expected})
        self.assertNotIn('reply_tokens', plain, 'an ordinary sub-agent keeps the ordinary ceiling')
        self.assertEqual(expected, {k: arbiter[k] for k in expected})
        self.assertGreater(arbiter['max_iterations'], 1, 'a round for each end it may ask')

    def test_reviewers_check_the_facts_with_read_tools_in_a_few_actions(self):
        from wama.common.services.assistant_engine import REVIEW_MAX_ITERATIONS, _REVIEW_BRIEF
        user = User.objects.create(username='trial_reviewers')
        anonymised = {'letters': {'A': 0, 'B': 1}, 'text': 'Avis [A] :\na\n\nAvis [B] :\nb'}
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'response': 'CLASSEMENT FINAL:\n1. Avis A\n2. Avis B',
                                             'model': 'm'}) as turn:
            assistant_engine._peer_review(user, 'Q ?', anonymised, [('albert', 'x')], [0, 0],
                                          depth=0, deadline=None)
        kwargs = turn.call_args.kwargs
        # Les outils d'un sous-agent (profondeur 1 : lecture seule), pas « aucun outil ».
        self.assertNotIn('allowed_tools', kwargs)
        self.assertEqual((1, REVIEW_MAX_ITERATIONS), (kwargs['depth'], kwargs['max_iterations']))
        self.assertIn('VÉRIFIE', _REVIEW_BRIEF)


class SubscriptionArbiterTest(TestCase):
    """Claude par l'ABONNEMENT en arbitre du council (décision de Fabien du 29/10) : choisi par un
    réglage, appelé SANS aucun outil de WAMA — et la supervision existante ne bouge pas."""

    def test_the_cli_runs_without_the_wama_surface_when_asked(self):
        from wama.common.services import claude_code
        with mock.patch.object(claude_code, 'chemin_cli', return_value='claude'), \
                mock.patch.object(claude_code, 'wama_mcp_config', return_value=('{"mcp": 1}', {})):
            usual = claude_code.prepare('q')['argv']
            bare = claude_code.prepare('q', outils=(), mcp=False)['argv']
        self.assertIn('--mcp-config', usual)                       # la supervision : inchangée
        self.assertIn('--allowedTools', usual)
        self.assertNotIn('--mcp-config', bare)
        self.assertNotIn('--allowedTools', bare)                   # jamais une liste vide
        self.assertEqual('', bare[bare.index('--tools') + 1])      # l'arbitre n'a AUCUN outil du CLI

    def test_the_engine_calls_the_cli_bare_for_a_tool_free_turn(self):
        with mock.patch('wama.common.services.claude_code.demander',
                        return_value={'success': True, 'texte': 'ok'}) as ask:
            assistant_engine._claude_code_call([{'role': 'user', 'content': 'q'}], wama_tools=False)
            self.assertEqual(((), False), (ask.call_args.kwargs['outils'], ask.call_args.kwargs['mcp']))
            assistant_engine._claude_code_call([{'role': 'user', 'content': 'q'}])
            self.assertNotIn('mcp', ask.call_args.kwargs)

    def test_the_llm_call_hands_the_choice_to_the_subscription_path(self):
        with mock.patch.object(assistant_engine, '_claude_code_call',
                               return_value=('ok', {})) as call:
            assistant_engine._llm_call([{'role': 'user', 'content': 'q'}], 'opus', 'claude-abo',
                                       wama_tools=False)
        self.assertIs(False, call.call_args.kwargs['wama_tools'])

    def _abo_turn(self, **bounds):
        user = User.objects.create(username=f'arbiter_{User.objects.count()}')
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True), \
                mock.patch.object(assistant_engine, '_llm_call', return_value=('ok', {})) as llm:
            result = assistant_engine.run_assistant_turn(user, 'q', provider='claude-abo', **bounds)
        return result, llm

    def test_a_tool_free_turn_runs_on_the_subscription_without_tools(self):
        result, llm = self._abo_turn(depth=1, allowed_tools=frozenset())
        self.assertNotIn('error', result)
        self.assertIs(False, llm.call_args.kwargs['wama_tools'])

    def test_a_bounded_turn_with_tools_is_still_refused_there(self):
        result, llm = self._abo_turn(depth=1)
        self.assertIn('abonnement', result.get('error', ''))
        llm.assert_not_called()

    def test_the_user_turn_keeps_its_call_unchanged(self):
        _, llm = self._abo_turn()
        self.assertNotIn('wama_tools', llm.call_args.kwargs)

    def test_a_chosen_arbiter_always_arbitrates(self):
        user = User.objects.create(username='arbiter_chosen')
        with mock.patch.object(assistant_engine, 'assistant_settings',
                               return_value={'council_decider': 'claude_code:opus'}):
            lane = assistant_engine._decider_lane(user, 'ollama', 'a', {'claude_code:opus'})
        self.assertEqual(('claude-abo', 'opus'), lane)

    def test_the_arbiter_setting_is_served_and_bounded(self):
        from django.urls import reverse

        from wama.assistant.params import PARAMS_JSON, SURFACES, USER_SETTINGS_DEFAULTS
        from wama.common.utils.auto_model import AUTO
        setting = next(p for p in PARAMS_JSON if p['name'] == 'council_decider')
        self.assertEqual(list(SURFACES), list(setting['contexts']))
        self.assertEqual(AUTO, USER_SETTINGS_DEFAULTS['council_decider'])
        user = User.objects.create(username='arbiter_page')
        self.client.force_login(user)
        self.assertIn('ai-council-decider', self.client.get(reverse('home')).content.decode())
        self.assertEqual(200, self.client.post(reverse('ai_chat_settings'),
                                               {'council_decider': 'auto'}).status_code)
        self.assertEqual(400, self.client.post(reverse('ai_chat_settings'),
                                               {'council_decider': 'nowhere:none'}).status_code)
        self.assertEqual('auto', assistant_engine.assistant_settings(user)['council_decider'])


class DelegateCallTest(TestCase):

    def _delegate(self, args, deadline=None):
        user = User.objects.create(username=f'delegation_call_{User.objects.count()}')
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'success': True, 'response': 'r', 'tool_steps': []}) as sub:
            result = assistant_engine._delegate(user, args, provider='albert', llm_model='gpt-oss',
                                                depth=0, deadline=deadline)
        return result, sub

    def test_the_sub_agent_gets_its_own_bounds_and_the_parent_model(self):
        _, sub = self._delegate({'task': 't', 'domain': 'investigation'})
        kwargs = sub.call_args.kwargs
        self.assertEqual(('albert', 'gpt-oss'), (kwargs['provider'], kwargs['model']))
        self.assertEqual((1, SUB_AGENT_MAX_ITERATIONS, []),
                         (kwargs['depth'], kwargs['max_iterations'], kwargs['history']))
        self.assertEqual('investigation', kwargs['domain'])
        # EN FLUX : une requête muette est coupée vers 165-175 s chez ILaaS (mesuré le 29/10).
        self.assertTrue(callable(kwargs['on_event']))

    def test_the_parent_deadline_bounds_the_sub_agent(self):
        _, sub = self._delegate({'task': 't'}, deadline=0.0)
        self.assertEqual(0.0, sub.call_args.kwargs['deadline'])
        _, sub = self._delegate({'task': 't'})
        self.assertGreater(sub.call_args.kwargs['deadline'], SUB_AGENT_SECONDS / 2)

    def test_a_development_domain_falls_back_to_the_default(self):
        _, sub = self._delegate({'task': 't', 'domain': 'dev'})
        self.assertIsNone(sub.call_args.kwargs['domain'])

    def test_a_missing_task_runs_nothing(self):
        (result, _, _), sub = self._delegate({'domain': 'science'})
        self.assertIn('task', result['error'])
        sub.assert_not_called()
        # In a WAVE, an empty task takes neither a lane nor a replacement : the whole call is
        # turned down at once (2026-12-25 — it was run, failed, then run again on a spare model).
        user = User.objects.create(username='delegation_call_empty_task')
        with mock.patch.object(assistant_engine, '_sub_agent_lanes') as lanes, \
                mock.patch.object(assistant_engine, '_delegate') as delegate:
            result, trace, _ = assistant_engine._delegate_wave(
                user, {'tasks': [{'task': 'a'}, {'task': ' '}]}, provider='albert', llm_model='x',
                depth=0, deadline=None, budget=6)
        lanes.assert_not_called()
        delegate.assert_not_called()
        self.assertEqual(([], True), (trace, "Rien n'a été lancé" in result['error']))
