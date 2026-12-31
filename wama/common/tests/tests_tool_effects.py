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
import importlib
import inspect
import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from wama import tool_api
from wama.common.utils import tool_declarations
from wama.common.utils.tool_declarations import declared_tools, register_tool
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


def _world_modules():
    """The modules in which the worlds write the tools they declare (`tool_declarations`)."""
    return {importlib.import_module(t.ref.partition(':')[0]) for t in declared_tools()}


def _module_functions(*modules):
    functions = {}
    for module in modules or (*_world_modules(), tool_api):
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


class ToolsOfTheWorldsTest(SimpleTestCase):
    """A WORLD brings its tools to the assistant from its own `ready()` (2026-12-25) : the substrate names
    none, and a world's tool never takes a name the substrate holds nor breaks the registry."""

    def test_every_declared_tool_is_in_the_registry_under_its_gate(self):
        self.assertTrue(declared_tools())
        for declared in declared_tools():
            tool = TOOL_REGISTRY.get(declared.name)
            self.assertEqual(declared.ref, f'{tool.__module__}:{tool.__name__}')
            self.assertEqual(declared.app, tool_api.app_id_for_tool(declared.name))

    def test_the_substrate_imports_no_world_for_its_tools(self):
        worlds = {t.ref.split('.')[0].partition(':')[0] for t in declared_tools()} - {'wama'}
        self.assertTrue(worlds)
        imported = {(getattr(n, 'module', None) or '').split('.')[0]
                    for n in ast.walk(ast.parse(inspect.getsource(tool_api))) if isinstance(n, ast.ImportFrom)}
        self.assertEqual(set(), worlds & imported)

    def test_a_taken_name_and_a_broken_module_leave_the_registry_as_it_was(self):
        with mock.patch.dict(tool_declarations._DECLARED, clear=True), \
                mock.patch.dict(TOOL_REGISTRY), mock.patch.dict(tool_api.TOOL_APP_OVERRIDE), \
                self.assertLogs('wama.tool_api', 'ERROR') as said:
            before = dict(TOOL_REGISTRY)
            register_tool('os.path:join')                       # free: it enters
            register_tool('wama_nowhere.tools:lost_tool')
            register_tool('json:list_user_files')
            with mock.patch.object(json, 'list_user_files', print, create=True):
                tool_api._register_world_tools()
            self.assertEqual({'join'}, TOOL_REGISTRY.keys() - before.keys())
            self.assertIs(before['list_user_files'], TOOL_REGISTRY['list_user_files'])
        self.assertEqual(2, len(said.output), said.output)

    def test_one_name_has_one_declaration(self):
        with mock.patch.dict(tool_declarations._DECLARED, clear=True):
            register_tool('os.path:join')
            register_tool('os.path:join')
            for wrong in ('posixpath:join', 'os.path', 'os.path:'):
                with self.assertRaises(ValueError):
                    register_tool(wrong)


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
        self.assertTrue({'ask_claude_code', 'open_page', 'fold_side_panels', 'show_full_screen'} <= excluded.keys())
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


#: Les écritures de l'assistant qui s'exécutent DIRECTEMENT — chacune défaisable, privée, ou portée
#: par le geste même que l'utilisateur vient de demander. Une écriture neuve absente d'ici doit dire
#: l'accord qu'elle attend (`tool_effect(approval=…)`) ou prendre `confirm` ; les triades (ajouter,
#: lancer) sont directes par décision de Fabien (2026-12-01).
DIRECT_WRITES = {
    # Filtrer l'affichage par un classeur : défait du même geste, aucun droit (ranger, lui, attend un accord).
    'filter_by_binder',
    # ranger, régler, copier, arrêter ses propres cards
    'duplicate_item', 'duplicate_batch', 'launch_batch', 'stop_item',
    # un document de sortie : un fichier de plus dans SES fichiers, privé, qu'il supprime (2026-12-25)
    'make_document',
    # un style dans SON compte, privé ; remplacer le sien exige replace=true (2026-12-25)
    'save_my_style',
    # l'ordre d'un lot qui tourne : rien d'interrompu, défait du même geste (2026-12-24)
    'set_batch_order', 'rename_batch',
    'start_process_on_items', 'request_text_changes', 'update_item_settings', 'update_batch_settings', 'set_card_active',
    'set_setting_track',
    # les fichiers d'une card, d'un lot : l'ancien est libéré, jamais effacé, et le résultat reste lisible (2026-12-31)
    'change_item_files', 'add_file_to_batch',
    'keep_item_version', 'keep_batch_versions', 'set_item_versions', 'make_own_version',
    'reorder_batch_items', 'reorder_my_queue', 'move_item_to_batch', 'remove_item_from_batch',
    'merge_items_into_batch', 'set_item_result_file', 'add_item_to_media_library',
    # sa médiathèque : l'import d'une banque (le bouton « Importer », sans confirmation) reste
    # PRIVÉ et se retire
    'import_from_media_bank',
    # une adresse déposée dans SON sas (Temp), sans card — le champ « Depuis une adresse » du
    # gestionnaire de fichiers, sans confirmation ; le fichier se retire (2026-12-15)
    'fetch_url_to_my_files',
    'place_outputs_in_folder', 'run_studio_pipeline',
    # son calendrier, son affichage, ses demandes
    'schedule_items', 'reschedule_action', 'cancel_scheduled_action', 'remove_page_brick',
    'add_page_brick', 'arrange_page_brick', 'set_brick_opacity',
    'reset_page_layout', 'set_brick_keys', 'set_overlay_layers', 'request_app_access', 'request_role',
    'set_card_density',
    'remember_fact',               # une proposition, inactive jusqu'à sa validation
    # le catalogue et ses gardiens : recalculés du disque ou des sources, réservés aux développeurs
    'sync_model_catalog', 'sync_model_benchmarks', 'search_models', 'prospect_models',
    'get_install_options', 'control_memory_cleaner', 'control_model_watcher',
    # une MESURE de modèle mise en file (réservée aux développeurs, simulable), et le modèle de SON
    # assistant (le réglage du volet) — posés le 2026-12-19 sans leur ligne, relevés le 2026-12-25
    'measure_model', 'set_my_assistant_model',
}
#: Même règle pour la surface de développement : un rôle PROPOSE, une opération est une lecture longue.
DIRECT_DEV_WRITES = {'dev_run_role', 'dev_regen_check', 'dev_run_operation'}


class ApprovalMarkTest(SimpleTestCase):
    """Le chantier 2 (décision de Fabien du 2026-12-01) : les DESTRUCTIONS et les écritures
    DURABLES attendent l'accord de l'utilisateur — dit par la même marque."""

    def test_every_write_is_either_held_or_listed_as_direct(self):
        """Sans cette garde, une écriture durable neuve s'exécutait d'elle-même : la relecture du
        2026-12-03 en a trouvé cinq, dont le rôle donné à un compte et le partage au RAG."""
        held = {n for n, fn in TOOL_REGISTRY.items()
                if tool_api.needs_approval(n) or tool_api.takes_confirm(fn)}
        writes = {n for n in TOOL_REGISTRY if _effect(n) in (WRITE, DESTROY)
                  and not n.startswith(('add_to_', 'start_'))}
        writes |= {'start_process_on_batch', 'start_process_on_items'}
        self.assertEqual(set(), writes - held - DIRECT_WRITES, 'écriture sans accord ni raison')
        self.assertEqual(set(), DIRECT_WRITES - writes, 'outil disparu ou devenu une lecture')
        self.assertEqual(set(), DIRECT_WRITES & held, 'gardé désormais : le retirer de la liste')
        # Fabien, 2026-12-04 : « l'accord partout » — ce qui TRANCHE ne se liste jamais comme direct.
        deciding = {n for n in writes if n.startswith(('answer_', 'decide_'))}
        # … et ce qui ATTEND une réponse n'a qu'UN outil, quel que soit le domaine (le même jour) ;
        # les autres : corriger le texte de l'utilisateur lui-même, personne n'attend sa réponse ; et la revue d'un
        # compte supprimé (2026-12-30), où chaque élément se garde POUR quelqu'un (une portée) — la file des décisions
        # n'en montre qu'une ligne, qui mène à sa page ; et ce que chacun a écrit sur une page d'édition (2026-12-31),
        # où accepter ne fait qu'ôter une couleur : rien n'y attend non plus.
        self.assertEqual({'decide_pending', 'decide_text_proposals', 'decide_account_review', 'decide_item_changes'}, deciding)
        self.assertEqual(set(), deciding & DIRECT_WRITES)
        from wama.common.services.dev_tools import DEV_TOOLS
        dev = {n for n, fn in DEV_TOOLS.items() if fn.wama_effect['effect'] != READ}
        self.assertEqual(DIRECT_DEV_WRITES,
                         {n for n in dev if not tool_api.takes_confirm(DEV_TOOLS[n])})

    def test_every_destruction_needs_approval_and_names_its_gesture(self):
        destructions = [n for n in TOOL_REGISTRY if _effect(n) == DESTROY]
        self.assertTrue(destructions)
        for name in destructions:
            self.assertTrue(tool_api.needs_approval(name), name)
        for name in TOOL_REGISTRY:
            if tool_api.needs_approval(name):
                with self.subTest(tool=name):
                    self.assertTrue(tool_api.tool_annotations(name)['destructiveHint'],
                                    'un client MCP le demande sur ce signal')
                    if not tool_api.takes_confirm(TOOL_REGISTRY[name]):
                        self.assertTrue(effect_of(name)['gesture'], 'que lirait l’utilisateur ?')
        with self.assertRaises(ValueError):
            tool_effect(READ, approval=True)

    def test_some_approvals_depend_on_the_arguments(self):
        for name, held, direct in (
                ('install_library', {'key': 'x'}, {'key': 'x', 'simulate': True}),
                ('set_rag_document_level', {'level': 'unit'}, {'level': 'user'}),
                ('add_file_to_rag', {'path': 'a', 'level': 'project'}, {'path': 'a'}),
                ('set_my_directory_data', {'remove': ['tel']}, {'add': ['tel']}),
                ('convert_model_format', {'delete_source': True}, {'model_key': 'x'})):
            with self.subTest(tool=name):
                self.assertEqual((True, False), (tool_api.needs_approval(name, held),
                                                 tool_api.needs_approval(name, direct)))

    def test_an_empty_level_is_the_private_rag_whatever_the_profile(self):
        """Un niveau vide est celui d'un geste qui n'en choisit pas : le RAG PRIVÉ (2026-12-08, Fabien :
        « ok pour Privé par défaut ») — il était celui du profil, qui pouvait être l'unité (relecture
        du 2026-12-04). Un niveau qui partage attend toujours l'accord, et se montre."""
        from types import SimpleNamespace
        self.assertIsNone(tool_api.held_args('add_file_to_rag', {'path': 'a'},
                                             SimpleNamespace(profile=SimpleNamespace())))
        self.assertEqual({'path': 'a', 'level': 'unit'}, tool_api.held_args(
            'add_file_to_rag', {'path': 'a', 'level': 'unit'}, SimpleNamespace(profile=None)))

    def test_a_boolean_written_as_text_means_the_same_to_the_gate_and_to_the_tool(self):
        """`bool('false')` est vrai : la porte lisait « ne pas retirer la source », l'outil la retirait."""
        for name, arg in (('convert_model_format', 'delete_source'), ('install_library', 'simulate')):
            for text, meant in (('false', False), ('non', False), ('true', True), ('oui', True)):
                with self.subTest(tool=name, text=text):
                    self.assertIs(meant, tool_api.sanitize_tool_args(name, {arg: text})[0][arg])
                    self.assertEqual(tool_api.needs_approval(name, {arg: meant}),
                                     tool_api.needs_approval(name, {arg: text}))

    def test_the_trace_never_calls_a_held_action_done_nor_a_granted_failure_twice(self):
        from wama.common.services.assistant_engine import _done_notice, _refusals_notice
        held = {'tool': 'delete_item', 'result': {'awaiting_user_approval': True, 'action': 'x'}}
        failed = {'tool': 'delete_item', 'result': {'error': 'élément introuvable'}}
        read = {'tool': 'list_my_items', 'result': {'items': []}}
        self.assertEqual(' Actions exécutées : list_my_items.', _done_notice([read, held]))
        self.assertEqual('', _done_notice([held]))
        self.assertIn("rien n'a été fait", _refusals_notice([held, failed]))
        self.assertEqual('', _refusals_notice([failed, held]), 'gardée ensuite : la demande la montre')
        self.assertEqual('', _refusals_notice([{**failed, 'approved': True}]), '`report` l’a déjà dit')

    def test_an_answered_action_is_named_never_explained_again_nor_cut_inside_a_code_block(self):
        """2026-12-26 : the whole explanation came back above the answer ; bounded, it was cut INSIDE a code
        block, which left the rest of a Discord thread in code (ninth fresh review)."""
        from wama.common.services import pending_actions
        code = 'outil — code : \n```\n' + 'x = 1\n' * 200 + '```'
        long = 'Appliquer — ' + 'y' * 2000
        for action, kept in ((code, 'outil — code :…'), (long, long[:pending_actions.VALUE_CHARS] + '…'), ('court', 'court')):
            group = {'actions': [{'summary': action}]}
            for told in (pending_actions.report([{'action': action, 'result': {}}]),
                         pending_actions.cancelled_note(group), pending_actions.late_note(group)):
                with self.subTest(action=action[:20], told=told[:30]):
                    self.assertTrue(told.endswith(kept), told[-60:])
                    self.assertNotIn('```', told)

    def test_only_a_closed_vocabulary_decides(self):
        from wama.common.services.pending_actions import decision
        for expected, answers in (('yes', ('Oui !', ' OK. ', 'Oui, vas-y.', 'je confirme', 'oui merci',
                                           "D’accord")),
                                  ('no', ('non', 'Non, merci.', 'annule')),
                                  (None, ('oui mais renomme-le', 'supprime aussi l’autre', '', 'merci',
                                          'ok non'))):
            for answer in answers:
                with self.subTest(answer=answer):
                    self.assertEqual(expected, decision(answer))


class ApprovalInTheLoopTest(TestCase):
    """La boucle GARDE l'action, la réponse la MONTRE, le « oui » de l'utilisateur, lu avant le modèle,
    l'exécute — puis le modèle continue. Vrais outils, vraie base : ce qui ne doit pas bouger ne
    bouge pas (le contrat de `WAMA_HARNESS §9`, chantier 2)."""

    @classmethod
    def setUpTestData(cls):
        from wama.accounts.permissions import set_account_tier
        cls.user = User.objects.create_user('approval_owner', password='x')
        set_account_tier(cls.user, 'admin')

    def setUp(self):
        from wama.converter.models import ConversionJob
        self.jobs = [ConversionJob.objects.create(user=self.user, media_type='image') for _ in range(3)]

    def _left(self):
        from wama.converter.models import ConversionJob
        return set(ConversionJob.objects.filter(user=self.user).values_list('pk', flat=True))

    def _turn(self, message, calls=(), answer='Réponse.', **kwargs):
        """Un tour par `conversation_turn` ; le modèle appelle `calls` puis répond (ou tombe en
        panne, quand `answer` est une exception)."""
        from unittest import mock

        from wama.common.services import assistant_engine
        answers = [json.dumps({'tool': name, 'args': args}) for name, args in calls]

        def llm_call(messages, *_args, **_kwargs):
            self.read = [dict(m) for m in messages]
            if answers:
                return answers.pop(0), {}
            if isinstance(answer, Exception):
                raise answer
            return answer, {}
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm_call) as llm:
            result = assistant_engine.conversation_turn(self.user, message, provider='ollama',
                                                        model='m', **kwargs)
        return result, llm

    def _delete(self, *jobs):
        return [('delete_item', {'app': 'converter', 'pk': j.pk, 'confirm': True}) for j in jobs]

    def test_every_action_of_the_turn_is_shown_then_run_on_one_yes_and_the_model_goes_on(self):
        a, b, c = self.jobs
        asked, _ = self._turn('supprime les deux premières', self._delete(a, b),
                              answer='C’est fait, tout est supprimé.')
        self.assertEqual({a.pk, b.pk, c.pk}, self._left(), 'le modèle ne s’approuve pas lui-même')
        self.assertEqual([f'Supprimer la card — app : converter · pk : {j.pk}' for j in (a, b)],
                         asked['approval']['actions'])
        for shown in asked['approval']['actions']:
            self.assertIn(shown, asked['response'], 'la CIBLE est dite d’office, quoi qu’il écrive')
        self.assertIn('En attente de votre accord', asked['response'])
        done, llm = self._turn('Oui, vas-y.', answer='Il en reste une.')
        self.assertEqual({c.pk}, self._left())
        llm.assert_called()
        self.assertTrue(done['response'].endswith('Il en reste une.'), done['response'])
        self.assertIn('Avec votre accord', done['response'])
        self.assertEqual([True, True], [s['approved'] for s in done['tool_steps']])
        self.assertIn('[WAMA] The user agreed', self.read[-1]['content'])
        self.assertIn('delete_item', self.read[-2]['content'])
        self._turn('oui')
        self.assertEqual({c.pk}, self._left(), 'une seule fois')

    def test_anything_else_cancels_and_says_so(self):
        a = self.jobs[0]
        for said, reaches_model in (('non', False), ('oui mais renomme-la', True), ('/aide', False)):
            with self.subTest(said=said):
                self._turn('supprime', self._delete(a))
                answer, llm = self._turn(said)
                self.assertEqual(reaches_model, llm.called)
                self.assertIn(f'pk : {a.pk}', answer['response'], 'l’annulation se dit')
                if reaches_model:
                    self.assertIn('CANCELLED', self.read[-1]['content'])
                self._turn('oui')
                self.assertIn(a.pk, self._left())

    def test_a_button_runs_only_what_it_shows(self):
        """Une vieille demande restée à l'écran, un autre onglet : son bouton n'exécute rien, et la
        demande en cours attend toujours."""
        a, b, _c = self.jobs
        old, _ = self._turn('supprime la 1', self._delete(a))
        new, _ = self._turn('plutôt la 2', self._delete(b))
        stale, llm = self._turn('oui', approval=old['approval']['token'])
        llm.assert_not_called()
        self.assertIn("n'est plus en attente", stale['response'])
        self.assertTrue({a.pk, b.pk} <= self._left())
        self._turn('oui', approval=new['approval']['token'])
        self.assertEqual((True, False), (a.pk in self._left(), b.pk in self._left()))
        again, _ = self._turn('oui', approval=new['approval']['token'])
        self.assertIn('déjà reçu une réponse', again['response'])
        self.assertNotIn("rien n'a été exécuté", again['response'], 'la card EST supprimée')

    def test_a_notice_the_model_copies_from_the_thread_is_not_shown(self):
        """qwen-3.8, Blender, 2026-12-24 : le modèle recopiait la demande d'accord qu'il relisait dans
        le fil. Une seule est montrée, celle de WAMA ; une copie sans action derrière ne se croit pas."""
        from wama.common.services.pending_actions import NOTHING_BEHIND, without_notices
        a = self.jobs[0]
        first, _ = self._turn('supprime', self._delete(a))
        copy = first['response'].split('\n\n', 1)[1]
        self.assertIn('En attente de votre accord', copy)
        again, _ = self._turn('non, enfin si', self._delete(a), answer=f'Je la prépare.\n\n{copy}\n\nÀ vous.')
        self.assertEqual(1, again['response'].count('En attente de votre accord'), again['response'])
        for kept in ('Je la prépare.', 'À vous.'):
            self.assertIn(kept, again['response'])
        self._turn('non')
        invented, _ = self._turn('et la 2 ?', answer=copy)
        self.assertEqual(NOTHING_BEHIND, invented['response'])
        self.assertNotIn('approval', invented)
        code = ('Voici.\n\n⏳ **En attente de votre accord** — répondez « oui » :\n- outil — code :\n```\nimport x\n\n'
                'y = 1\n```\nJe peux aussi vérifier.\n\n✔ **Avec votre accord** : autre\n')
        self.assertEqual('Voici.\n\nJe peux aussi vérifier.', without_notices(code))
        plain = 'La card est en attente de votre accord.\r\n- a\n'
        self.assertEqual(plain, without_notices(plain), 'a text without a notice is left as it is')

    def test_a_late_yes_is_told_so_and_its_buttons_come_back_only_while_it_counts(self):
        from django.core.cache import cache

        from wama.common.services import pending_actions
        from wama.views import _chat_thread
        a = self.jobs[0]
        asked, _ = self._turn('supprime', self._delete(a))
        self.assertIn('dans les 15 minutes', asked['response'])
        self.assertEqual({'type': 'approval', **asked['approval']}, _chat_thread(self.user)[-1])
        key = pending_actions._group_key(self.user, pending_actions.thread_of('web'))
        group = cache.get(key)
        cache.set(key, {**group, 'at': group['at'] - pending_actions.TTL_S - 1}, 60)
        self.assertNotIn('approval', [e['type'] for e in _chat_thread(self.user)])
        late, llm = self._turn('oui')
        llm.assert_not_called()
        self.assertIn('Trop tard', late['response'])
        self.assertIn(f'pk : {a.pk}', late['response'])
        self.assertIn(a.pk, self._left())
        _, llm = self._turn('oui')
        llm.assert_called()                             # dit une fois ; la suite est une conversation

    def test_the_answer_to_a_request_is_told_even_when_the_turn_breaks(self):
        from unittest import mock

        from wama.common.services import assistant_engine
        a, b, _c = self.jobs
        engine = 'wama.common.services.assistant_engine.run_assistant_turn'
        self._turn('supprime', self._delete(a))
        with mock.patch(engine, side_effect=RuntimeError('coupure')):
            done = assistant_engine.conversation_turn(self.user, 'oui')
        self.assertNotIn(a.pk, self._left())
        self.assertIn('Avec votre accord', done['response'])
        self.assertIn('coupure', done['response'])
        self._turn('supprime', self._delete(b))
        with mock.patch(engine, return_value={'error': 'panne'}):
            broken = assistant_engine.conversation_turn(self.user, 'plutôt la 3')
        self.assertIn('panne', broken['error'])
        self.assertIn('Annulé', broken['error'])
        self.assertIn(f'pk : {b.pk}', broken['error'])
        with mock.patch(engine, side_effect=RuntimeError('coupure')), self.assertRaises(RuntimeError):
            assistant_engine.conversation_turn(self.user, 'bonjour')

    def test_the_target_a_tool_worked_out_is_shown(self):
        """« Pré-inscrire — unit : vision » ne disait ni qui ni combien (relecture du 2026-12-04)."""
        from wama.common.services import pending_actions
        turn = pending_actions.begin(self.user, 'web:')
        shown = pending_actions.gate(
            self.user, 'preregister_accounts', {'unit': 'vision'}, turn=turn,
            run=lambda args: tool_api._unconfirmed('Pré-inscrire', count=2, usernames=['ada', 'alan'],
                                                   unit='vision'))['action']
        self.assertEqual('Pré-inscrire — unit : vision · count : 2 · usernames : ["ada", "alan"]', shown)

    def test_nothing_stays_armed_behind_a_failure_a_newer_message_or_a_cleared_thread(self):
        from unittest import mock

        from wama.common.services import assistant_engine, conversation_store, pending_actions
        a = self.jobs[0]
        thread = pending_actions.thread_of('web')

        def broken_turn(user, *args, **kwargs):
            pending_actions.hold(user, 'delete_item', {'app': 'converter', 'pk': a.pk},
                                 turn=pending_actions.current_turn())
            return {'error': 'panne'}
        with mock.patch.object(assistant_engine, 'run_assistant_turn', side_effect=broken_turn):
            self.assertIn('error', assistant_engine.conversation_turn(self.user, 'supprime'))
        self.assertIsNone(pending_actions.waiting(self.user, thread))

        turn = pending_actions.begin(self.user, thread)
        pending_actions.hold(self.user, 'delete_item', {'app': 'converter', 'pk': a.pk}, turn=turn)
        pending_actions.begin(self.user, thread)                # un message plus récent est parti
        self.assertTrue(pending_actions.arm(self.user, thread, turn)['overtaken'])
        self.assertIsNone(pending_actions.waiting(self.user, thread))

        self._turn('supprime', self._delete(a))
        self.assertIsNotNone(pending_actions.waiting(self.user, thread))
        conversation_store.clear_thread(self.user)
        self._turn('oui')
        self.assertIn(a.pk, self._left())

    def test_another_account_or_thread_never_answers_and_one_yes_is_taken_once(self):
        from django.core.cache import cache

        from wama.common.services import pending_actions
        a = self.jobs[0]
        self._turn('supprime', self._delete(a))
        other = User.objects.create_user('approval_other', password='x')
        thread = pending_actions.thread_of('web')
        self.assertIsNone(pending_actions.take(other, thread))
        self._turn('oui', surface='discord', thread_key='salon')
        self.assertIn(a.pk, self._left())
        group = pending_actions.waiting(self.user, thread)
        self.assertIsNotNone(pending_actions.take(self.user, thread))
        cache.set(pending_actions._group_key(self.user, thread), group, 60)    # l'autre lecture, en course
        self.assertIsNone(pending_actions.take(self.user, thread))

    def test_a_failure_after_the_yes_is_a_failure(self):
        from unittest import mock
        refused = {'done': False, 'reason': 'demande introuvable'}
        row = {'label': 'un rôle', 'detail': '', 'inspect_url': '', 'accept_label': 'Valider'}
        with mock.patch('wama.common.supervision.decide', return_value=refused), \
                mock.patch('wama.common.supervision.decidable_row', return_value=(row, '')):
            self._turn('valide', [('decide_pending', {'kind': 'role', 'item_id': '9', 'accept': True})])
            answer, _ = self._turn('oui')
        self.assertIn('refusé ou en échec', answer['response'])
        self.assertIn('demande introuvable', answer['response'])

    def test_a_turn_nobody_can_answer_holds_nothing_and_says_it(self):
        """L'API sans fil (`history` fourni) : la demande ne doit pas atterrir dans le chat web du
        compte, où un « ok » l'exécuterait."""
        from unittest import mock

        from wama.common.services import assistant_engine, pending_actions
        a = self.jobs[0]
        answers = [json.dumps({'tool': n, 'args': p}) for n, p in self._delete(a)] + ['Voilà.']
        with mock.patch.object(assistant_engine, '_llm_call',
                               side_effect=lambda *x, **k: (answers.pop(0), {})):
            result = assistant_engine.run_assistant_turn(self.user, 'supprime', provider='ollama',
                                                         model='m')
        self.assertIn("demande l'accord", result['response'])
        self.assertIsNone(pending_actions.waiting(self.user, pending_actions.thread_of('web')))
        self.assertIn(a.pk, self._left())

    def test_a_claude_launched_by_the_assistant_passes_the_same_gate(self):
        """L'abonnement et `ask_claude_code` appellent les outils par MCP, tous autorisés d'avance et
        sans personne pour répondre : la surface reconnaît le TOUR qui les a lancés."""
        from unittest import mock

        from wama.common.services import claude_code, mcp_server, pending_actions
        a = self.jobs[0]
        args = {'app': 'converter', 'pk': a.pk, 'confirm': True}
        thread = pending_actions.thread_of('web')
        turn = pending_actions.begin(self.user, thread)

        def header():
            config = json.loads(claude_code.wama_mcp_config(self.user)[0])
            return config['mcpServers']['wama']['headers'][pending_actions.TURN_HEADER]
        with mock.patch('wama.common.services.mcp_client.api_key', return_value='k'):
            with pending_actions.in_turn(turn):
                inside = header()
            outside = header()
        self.assertEqual([turn, pending_actions.NO_TURN], [inside, outside])
        self.assertIn('error', mcp_server.call(self.user, 'delete_item', args, turn=outside))
        self.assertTrue(mcp_server.call(self.user, 'delete_item', args, turn=inside)
                        ['awaiting_user_approval'])
        self.assertIn(a.pk, self._left())
        self.assertEqual(1, len(pending_actions.arm(self.user, thread, turn)['actions']))
        self.assertTrue(mcp_server.call(self.user, 'delete_item',
                                        {'app': 'converter', 'pk': a.pk})['deleted'],
                        'un client extérieur répond de l’accord de son utilisateur')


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
