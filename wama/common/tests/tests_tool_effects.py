"""
Chaque outil de l'assistant DÉCLARE son effet sur sa fonction (`tool_api.tool_effect`,
`WAMA_HARNESS §9` chantier 2 — sa moitié déclarative, 2026-10-28).

POURQUOI. Les sous-agents de l'assistant seront en LECTURE SEULE (décision de Fabien du 28/10) :
il faut donc savoir, pour chaque outil, s'il lit, écrit ou détruit. Le dire dans une table à côté
du registre recréerait la coexistence de l'écart 5 ; le dire sur la fonction fait qu'un outil ne
peut pas exister sans dire sa nature — À CONDITION qu'un contrôle refuse l'outil muet. C'est ce
fichier. *Une règle qui demande de s'en souvenir n'est pas un contrôle.*

CE QUE CETTE GARDE TIENT :
  1. tout outil du registre — triade générée et jumelles du bac à sable comprises — porte un effet ;
  2. un outil déclaré LECTURE n'écrit pas dans son propre corps ni dans les fonctions du même
     fichier qu'il appelle (filet par AST : il ne voit pas une écriture faite dans un autre
     module, d'où le 1) ; et tout outil qui POSTe la vue d'une app est une écriture ;
  3. les outils d'un sous-agent DÉRIVENT des marques : les lectures, moins les exclusions
     déclarées avec leur raison ;
  4. le serveur MCP publie l'effet en annotations (`readOnlyHint` / `destructiveHint`) ;
  5. les outils de la surface de DÉVELOPPEMENT portent la même marque, la même règle les lit
     (lecture ouverte aux sous-agents) et la surface la publie — annotations et `_meta`
     (`SUB_AGENT_META`), que lit le moteur de prod sans importer ces outils (T3, 2026-12-01).
"""
import ast
import inspect

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from wama import tool_api
from wama.tool_api import (
    DESTROY, READ, TOOL_REGISTRY, WRITE, effect_of, sub_agent_tools, tool_effect,
)

#: Ce qui, appelé dans un corps, ÉCRIT : la base, une tâche, la vue d'une app, la mémoire, une
#: installation. `update` n'y est pas — c'est aussi le verbe d'un dict.
WRITE_CALLS = {'save', 'delete', 'create', 'bulk_create', 'get_or_create', 'update_or_create',
               'delay', 'apply_async', 'send_task', '_poster_vue', '_refus_app', 'remember',
               'request_install', 'install_from_spec', 'start_job'}
#: Le passage OBLIGÉ des écritures dans les apps (`tool_api`, bloc « VERBES DE CYCLE »).
APP_WRITE_GATES = {'_poster_vue', '_refus_app'}


def _effect(name):
    """L'effet d'un outil, None s'il n'en déclare pas — le test dédié le nomme."""
    return (effect_of(name) or {}).get('effect')


def _module_functions(*modules):
    functions = {}
    for module in modules or (tool_api,):
        tree = ast.parse(inspect.getsource(module))
        functions.update({n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)})
    return functions


def _calls(node):
    names = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            f = sub.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, 'id', None)
            if name:
                names.add(name)
    return names


def _reached_calls(name, functions, seen=None):
    """Les appels d'une fonction et des fonctions du MÊME fichier qu'elle appelle."""
    seen = seen if seen is not None else set()
    if name in seen or name not in functions:
        return set()
    seen.add(name)
    calls = _calls(functions[name])
    for callee in calls & functions.keys():
        calls |= _reached_calls(callee, functions, seen)
    return calls


class ToolEffectMarkTest(SimpleTestCase):

    def test_every_registered_tool_names_its_effect(self):
        silent = sorted(name for name in TOOL_REGISTRY if effect_of(name) is None)
        self.assertEqual([], silent, "outil sans effet déclaré : poser @tool_effect(...) "
                                     "sur sa fonction (tool_api, bloc « EFFET d'un outil »)")

    def test_the_generated_triad_names_its_effect_too(self):
        self.assertEqual(WRITE, effect_of('start_transcriber')['effect'])
        self.assertEqual(READ, effect_of('get_transcriber_status')['effect'])

    def test_a_tool_declared_read_writes_nothing_it_can_be_seen_to(self):
        functions = _module_functions()
        offenders = {}
        for name, fn in TOOL_REGISTRY.items():
            if _effect(name) != READ or fn.__name__ not in functions:
                continue            # la triade est construite par fabrique, marquée là
            found = _reached_calls(fn.__name__, functions) & WRITE_CALLS
            if found:
                offenders[name] = sorted(found)
        self.assertEqual({}, offenders)

    def test_a_tool_that_posts_to_an_app_is_a_write(self):
        functions = _module_functions()
        wrong = sorted(name for name, fn in TOOL_REGISTRY.items()
                       if fn.__name__ in functions
                       and _reached_calls(fn.__name__, functions) & APP_WRITE_GATES
                       and _effect(name) == READ)
        self.assertEqual([], wrong)

    def test_the_mark_rejects_an_unknown_effect_and_an_unexplained_exclusion(self):
        with self.assertRaises(ValueError):
            tool_effect('maybe')
        with self.assertRaises(ValueError):
            tool_effect(READ, sub_agent=False)


class SubAgentToolsTest(SimpleTestCase):

    def test_only_reads_and_never_a_write(self):
        tools = sub_agent_tools()
        self.assertTrue(tools)
        self.assertEqual({READ}, {_effect(name) for name in tools})
        for name in ('delete_item', 'clear_my_queue', 'add_to_transcriber', 'start_transcriber',
                     'install_model', 'remember_fact'):
            self.assertNotIn(name, tools)

    def test_the_declared_exclusions_are_out_and_say_why(self):
        tools = sub_agent_tools()
        excluded = {name: effect_of(name) for name in TOOL_REGISTRY
                    if _effect(name) == READ and not effect_of(name)['sub_agent']}
        self.assertTrue({'ask_claude_code', 'open_page', 'fold_side_panels'} <= excluded.keys())
        for name, effect in excluded.items():
            self.assertNotIn(name, tools)
            self.assertTrue(effect['reason'], name)

    def test_a_plain_read_is_in(self):
        for name in ('list_my_items', 'get_item_detail', 'search_docs', 'get_transcriber_status'):
            self.assertIn(name, sub_agent_tools())


class DevelopmentSurfaceEffectsTest(TestCase):
    """La surface de développement (`dev_tools`, process séparé) : même marque, même règle."""

    def test_every_development_tool_names_its_effect_and_reads_write_nothing(self):
        from wama.common.services import dev_inspect, dev_tools
        silent = sorted(n for n, fn in dev_tools.DEV_TOOLS.items()
                        if getattr(fn, 'wama_effect', None) is None)
        self.assertEqual([], silent, "outil de dev sans effet : poser @tool_effect(...)")
        functions = _module_functions(dev_tools, dev_inspect)
        offenders = {n: sorted(_reached_calls(n, functions) & WRITE_CALLS)
                     for n, fn in dev_tools.DEV_TOOLS.items()
                     if fn.wama_effect['effect'] == READ
                     and _reached_calls(n, functions) & WRITE_CALLS}
        self.assertEqual({}, offenders)
        for launcher in ('dev_run_role', 'dev_sandbox', 'dev_regen_check', 'dev_claude_code',
                         'dev_run_operation'):
            self.assertEqual(WRITE, dev_tools.DEV_TOOLS[launcher].wama_effect['effect'], launcher)

    def test_the_surface_publishes_the_effect_and_what_a_sub_agent_may_call(self):
        from wama.accounts.permissions import set_account_tier
        from wama.common.services import dev_tools
        admin = User.objects.create_user('effects_dev_admin', password='x')
        set_account_tier(admin, 'admin')
        listed = {t.name: t for t in dev_tools.tools_for(admin)}
        self.assertEqual(set(dev_tools.DEV_TOOLS), set(listed))
        for name, tool in listed.items():
            marker = dev_tools.DEV_TOOLS[name].wama_effect
            with self.subTest(tool=name):
                self.assertEqual(marker['effect'] == READ, tool.annotations.readOnlyHint)
                self.assertEqual(tool_api.opens_to_sub_agents(marker),
                                 tool.meta[tool_api.SUB_AGENT_META])
        self.assertTrue(listed['dev_read_output'].meta[tool_api.SUB_AGENT_META])
        self.assertFalse(listed['dev_run_role'].meta[tool_api.SUB_AGENT_META])


class ApprovalMarkTest(SimpleTestCase):
    """Le chantier 2 (décision de Fabien du 2026-12-01) : les DESTRUCTIONS et les écritures
    DURABLES attendent l'accord de l'utilisateur — dit par la même marque."""

    def test_every_destruction_and_the_declared_durable_writes_need_approval(self):
        destructions = [n for n in TOOL_REGISTRY if _effect(n) == DESTROY]
        self.assertTrue(destructions)
        for name in destructions + ['install_model', 'install_library', 'grant_app_access',
                                    'save_studio_pipeline', 'activate_accounts']:
            with self.subTest(tool=name):
                self.assertTrue(tool_api.needs_approval(name))
                self.assertTrue(tool_api.tool_annotations(name)['destructiveHint'],
                                'un client MCP le demande sur ce signal')
        for name in ('add_to_transcriber', 'start_transcriber', 'list_my_items'):
            self.assertFalse(tool_api.needs_approval(name), name)
        with self.assertRaises(ValueError):
            tool_effect(READ, approval=True)

    def test_only_a_closed_list_of_answers_decides(self):
        from wama.common.services.pending_actions import decision
        self.assertEqual(['yes', 'yes', 'no', None, None],
                         [decision(m) for m in ('Oui !', ' OK. ', 'non', 'oui mais renomme-le',
                                                'supprime aussi l’autre')])


class ApprovalInTheLoopTest(TestCase):
    """La boucle GARDE l'action ; le « oui » de l'utilisateur, lu avant le modèle, l'exécute."""

    def setUp(self):
        from unittest import mock
        self.user = User.objects.create_user('approval_owner', password='x')
        self.executed = []

        def run(name, args, user, **_options):
            self.executed.append((name, dict(args)))
            if name == 'clear_my_queue' and not args.get('confirm'):
                return tool_api._unconfirmed('Vider toute la file reader (3 élément(s))')
            return {'done': name}
        for target, kwargs in (('wama.tool_api.execute_tool', {'side_effect': run}),
                               ('wama.accounts.permissions.accessible', {'return_value': True})):
            patcher = mock.patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _turn(self, message, calls=()):
        """Un tour par `conversation_turn` ; le modèle appelle `calls` puis répond."""
        from unittest import mock

        from wama.common.services import assistant_engine
        answers = [f'{{"tool": "{name}", "args": {json}}}' for name, json in calls]

        def llm_call(*_args, **_kwargs):
            return (answers.pop(0) if answers else 'Réponse.'), {}
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm_call) as llm:
            result = assistant_engine.conversation_turn(self.user, message, provider='ollama',
                                                        model='m')
        return result, llm

    def test_a_marked_tool_waits_then_runs_on_yes_once(self):
        result, _ = self._turn('supprime le 7', [('delete_item',
                                                  '{"app": "reader", "pk": 7, "confirm": true}')])
        (step,) = [s for s in result['tool_steps'] if s['tool'] == 'delete_item']
        self.assertTrue(step['result']['awaiting_user_approval'])
        self.assertEqual([], self.executed, "le modèle ne s'approuve pas en remplissant confirm")
        self.assertIn('En attente de votre accord', result['response'],
                      "dit d'office, quoi qu'ait écrit le modèle")
        done, llm = self._turn('oui')
        llm.assert_not_called()
        self.assertEqual([('delete_item', {'app': 'reader', 'pk': 7})], self.executed)
        self.assertTrue(done['response'].startswith('Fait'), done['response'])
        self._turn('oui')
        self.assertEqual(1, len(self.executed), 'le jeton est consommé : un second oui ne refait rien')

    def test_a_tool_that_says_unconfirmed_waits_and_runs_with_confirm(self):
        self._turn('vide ma file', [('clear_my_queue', '{"app": "reader", "confirm": true}')])
        self.assertEqual([('clear_my_queue', {'app': 'reader'})], self.executed,
                         'appelé SANS le confirm du modèle')
        self._turn('Oui.')
        self.assertEqual(('clear_my_queue', {'app': 'reader', 'confirm': True}), self.executed[-1])

    def test_no_or_another_request_cancels_and_another_account_cannot_confirm(self):
        self._turn('supprime', [('delete_item', '{"app": "reader", "pk": 1}')])
        cancelled, llm = self._turn('non')
        llm.assert_not_called()
        self.assertIn('Annulé', cancelled['response'])
        self._turn('supprime', [('delete_item', '{"app": "reader", "pk": 2}')])
        _, llm = self._turn('en fait, liste mes éléments')
        llm.assert_called()
        self._turn('oui')
        other = User.objects.create_user('approval_other', password='x')
        from wama.common.services import pending_actions
        self._turn('supprime', [('delete_item', '{"app": "reader", "pk": 3}')])
        self.assertIsNone(pending_actions.answer(other, pending_actions.thread_of('web'), 'oui'))
        self.assertEqual([], self.executed, 'rien exécuté : non, autre demande, autre compte')


class McpAnnotationsTest(TestCase):

    def test_the_mcp_listing_carries_the_effect(self):
        from wama.common.services.mcp_server import tools_for
        admin = User.objects.create_superuser('effects_admin', 'effects@example.org', 'x')
        annotations = {t.name: t.annotations for t in tools_for(admin)}
        self.assertTrue(annotations['list_my_items'].readOnlyHint)
        self.assertFalse(annotations['list_my_items'].destructiveHint)
        self.assertFalse(annotations['add_to_transcriber'].readOnlyHint)
        self.assertFalse(annotations['add_to_transcriber'].destructiveHint)
        self.assertTrue(annotations['delete_item'].destructiveHint)
        self.assertEqual(DESTROY, effect_of('clear_my_queue')['effect'])
