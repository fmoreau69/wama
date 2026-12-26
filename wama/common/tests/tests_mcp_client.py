"""
L'assistant, CLIENT MCP de la surface de développement (2026-09-22, ROADMAP §8d Phase 3 étape 5,
moitié dev — demande de Fabien : améliorer WAMA depuis l'assistant, admins et devs seulement).

⚠ CE QUE CES GARDES PROTÈGENT :
  1. un non-développeur ne se voit annoncer AUCUN outil de dev, et aucune connexion n'est ouverte
     pour lui ;
  2. un développeur les voit dans son prompt, et un appel `dev_*` est RELAYÉ à la surface dev par
     le protocole réel (session en mémoire sur le vrai serveur), jamais exécuté en local ;
  3. une surface dev injoignable laisse l'assistant répondre ;
  4. §16 : le moteur de l'assistant n'importe toujours pas `dev_tools` (process neuf).

Et, depuis le 2026-12-24, l'autre moitié : les programmes EXTERNES (`mcp_external`, Blender).
"""
import ast
import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

import anyio
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama import tool_api
from wama.common import external_sources
from wama.common.services import assistant_engine, mcp_client, mcp_external, mcp_server
from wama.common.services.ui_smoke_mcp import ProbeMcpServer, served


def _in_memory_run(user, action):
    """Remplace `mcp_client._run` : session client réelle, sur le VRAI serveur de la surface dev,
    en mémoire (même idiome que `tests_mcp_server`)."""
    async def main():
        from mcp.shared.memory import create_connected_server_and_client_session
        server = mcp_server.build_server(fixed_user=user, surface=mcp_server.SURFACE_DEV)
        async with create_connected_server_and_client_session(server) as session:
            return await action(session)
    return anyio.run(main)


async def _inline(fn):
    return fn()


class DevToolsThroughTheAssistantTest(TestCase):

    def setUp(self):
        import os
        self.ordinary = get_user_model().objects.create_user('mcp_client_ordinary', password='x')
        self.dev = get_user_model().objects.create_user('mcp_client_dev', password='x')
        from wama.accounts.permissions import set_account_tier
        set_account_tier(self.dev, 'developpeur')
        mcp_client._list_cache.clear()
        mcp_client._unreachable.clear()
        # ⚠ L'ORM sous `anyio.run` ouvre une AUTRE connexion, qui ne voit pas la transaction du
        # test (mesuré : les groupes du compte y sont vides — piège déjà consigné le 15/09 sur
        # `tests_mcp_server`). Le prédicat est donc remplacé par une comparaison PURE, aux deux
        # bouts (client et serveur, qui l'importent tous deux à l'appel) : c'est le RELAIS qui est
        # gardé ici, le prédicat lui-même l'est par `tests_mcp_dev_tools.PredicatDeveloppeurTest`.
        dev_pk = self.dev.pk
        for patcher in (mock.patch.object(mcp_server, '_run_sync', _inline),
                        mock.patch.dict(os.environ, {'DJANGO_ALLOW_ASYNC_UNSAFE': 'true'}),
                        mock.patch('wama.accounts.permissions.is_developer',
                                   side_effect=lambda u: getattr(u, 'pk', None) == dev_pk)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _turn(self, user, llm, **kwargs):
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm):
            return assistant_engine.run_assistant_turn(user, 'liste les jumelles',
                                                       provider='wama-dev-ai', model='x', **kwargs)

    def test_a_non_developer_is_offered_no_dev_tool_and_no_connection_is_opened(self):
        with mock.patch.object(mcp_client, '_run') as connection:
            self.assertEqual([], mcp_client.dev_tools_for(self.ordinary))
            seen = []

            def llm(messages, *a, **k):
                seen.append(messages[0]['content'])
                return 'ok', {'input_tokens': 0, 'output_tokens': 0}
            self._turn(self.ordinary, llm)
        connection.assert_not_called()
        self.assertNotIn('dev_sandbox', seen[0])

    def test_a_developer_sees_the_dev_tools_in_the_prompt(self):
        with mock.patch.object(mcp_client, '_run', side_effect=_in_memory_run):
            tools = mcp_client.dev_tools_for(self.dev)
            seen = []

            def llm(messages, *a, **k):
                seen.append(messages[0]['content'])
                return 'ok', {'input_tokens': 0, 'output_tokens': 0}
            self._turn(self.dev, llm)
        self.assertIn('dev_sandbox', {t['name'] for t in tools})
        # Ce qu'un sous-agent peut appeler traverse le PROTOCOLE (`_meta`, T3 — 2026-12-01) : le
        # moteur ne l'apprend que par là.
        opened = {t['name']: t['sub_agent'] for t in tools}
        self.assertEqual((True, False), (opened['dev_read_output'], opened['dev_sandbox']))
        # `manifest` (2026-10-15) : une app NOUVELLE naît d'un manifeste au bac à sable.
        self.assertIn('dev_sandbox(action, app, target, manifest, confirm)', seen[0])
        self.assertIn('never applies it', seen[0])

    def test_a_dev_tool_call_is_relayed_to_the_dev_surface_not_to_the_local_gate(self):
        def llm(messages, *a, **k):
            if len(messages) == 2:
                return ('{"tool": "dev_sandbox", "args": {"action": "list"}}',
                        {'input_tokens': 0, 'output_tokens': 0})
            return 'fait', {'input_tokens': 0, 'output_tokens': 0}
        from wama.common.services import dev_tools
        with mock.patch.object(mcp_client, '_run', side_effect=_in_memory_run), \
             mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'j-1'}) as launch, \
             mock.patch('wama.tool_api.execute_tool', return_value={'consigne': 'dev'}) as gate:
            result = self._turn(self.dev, llm)
        launch.assert_called_once()
        self.assertEqual('sandbox:list', launch.call_args.args[1])
        # La porte commune ne voit PAS l'outil de dev — seulement la compétence que la boucle
        # charge après lui (2026-10-30, `_load_dev_competence`).
        self.assertEqual(['charger_competence'], [c.args[0] for c in gate.call_args_list])
        step, loaded = result['tool_steps']
        self.assertEqual(('dev_sandbox', 'j-1'), (step['tool'], step['result']['job_id']))
        self.assertEqual(('charger_competence', 'dev', True),
                         (loaded['tool'], loaded['args']['domaine'], loaded['automatic']))
        # Un outil de dev ne fait plus BASCULER le tour vers un modèle de niveau dev (bridage
        # levé le 2026-10-12) : aucun avertissement n'est greffé au résultat, le tour continue
        # sur son modèle.
        self.assertNotIn('warning', step['result'])
        self.assertEqual('fait', result['response'])

    def test_the_dev_competence_is_loaded_once_and_not_when_already_in_effect(self):
        """Deux outils de dev dans un tour : la compétence n'est chargée qu'une fois. Contre-épreuve :
        un tour déjà dans le domaine de développement ne la recharge pas."""
        calls = iter(['{"tool": "dev_sandbox", "args": {"action": "list"}}',
                      '{"tool": "dev_sandbox", "args": {"action": "list"}}', 'fait'])

        def llm(messages, *a, **k):
            return next(calls), {'input_tokens': 0, 'output_tokens': 0}
        from wama.common.services import dev_tools
        with mock.patch.object(mcp_client, '_run', side_effect=_in_memory_run), \
             mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'j-1'}), \
             mock.patch('wama.tool_api.execute_tool', return_value={'consigne': 'dev'}):
            result = self._turn(self.dev, llm)
            tools = [s['tool'] for s in result['tool_steps']]
            self.assertEqual(['dev_sandbox', 'charger_competence', 'dev_sandbox'], tools)
            calls = iter(['{"tool": "dev_sandbox", "args": {"action": "list"}}', 'fait'])
            already = self._turn(self.dev, llm, domain='dev')
        self.assertEqual(['dev_sandbox'], [s['tool'] for s in already['tool_steps']])

    def test_a_dev_tool_name_nobody_announced_goes_to_the_gate_which_rejects_it(self):
        """Contre-épreuve : un non-développeur dont le modèle émettrait `dev_sandbox` quand même
        n'atteint jamais la surface dev — le nom part à la porte commune, qui ne le connaît pas."""
        def llm(messages, *a, **k):
            if len(messages) == 2:
                return ('{"tool": "dev_sandbox", "args": {"action": "list"}}',
                        {'input_tokens': 0, 'output_tokens': 0})
            return 'fin', {'input_tokens': 0, 'output_tokens': 0}
        with mock.patch.object(mcp_client, '_run') as connection:
            result = self._turn(self.ordinary, llm)
        connection.assert_not_called()
        self.assertIn('error', result['tool_steps'][0]['result'])

    def test_an_unreachable_dev_surface_leaves_the_assistant_answering(self):
        with mock.patch.object(mcp_client, '_run', side_effect=ConnectionError('refusée')):
            seen = []

            def llm(messages, *a, **k):
                seen.append(messages[0]['content'])
                return 'toujours là', {'input_tokens': 0, 'output_tokens': 0}
            result = self._turn(self.dev, llm)
        self.assertEqual('toujours là', result['response'])
        self.assertNotIn('dev_sandbox', seen[0])
        self.assertIn('injoignable', mcp_client.call_dev_tool(self.dev, 'dev_sandbox', {})['error'])

    def test_an_unreachable_dev_surface_is_said_not_taken_for_an_unknown_tool(self):
        """2026-11-07 (fil d'intégration d'ACE-Step) : la surface démarrait avec WAMA, le tour
        perdait ses outils de dev en silence, et le `dev_run_role` du modèle revenait « Outil
        inconnu » de la porte commune. Contre-épreuve : un non-développeur ne reçoit ni la
        ligne ni ce refus — son `dev_*` reste un inconnu de la porte."""
        def llm(messages, *a, **k):
            if len(messages) == 2:
                return ('{"tool": "dev_run_role", "args": {"role": "model"}}',
                        {'input_tokens': 0, 'output_tokens': 0})
            return 'dit', {'input_tokens': 0, 'output_tokens': 0}
        seen = []

        def watching(messages, *a, **k):
            seen.append(messages[0]['content'])
            return llm(messages, *a, **k)
        with mock.patch.object(mcp_client, '_run', side_effect=ConnectionError('refusée')), \
             mock.patch('wama.tool_api.execute_tool', return_value={'error': 'Outil inconnu'}) as gate:
            result = self._turn(self.dev, watching)
            self.assertIn(mcp_client.UNREACHABLE_NOTICE, seen[0])
            self.assertEqual({'error': mcp_client.UNREACHABLE_REFUSAL},
                             result['tool_steps'][0]['result'])
            self.assertNotIn('dev_run_role', [c.args[0] for c in gate.call_args_list])
            seen.clear()
            ordinary = self._turn(self.ordinary, watching)
        self.assertNotIn(mcp_client.UNREACHABLE_NOTICE, seen[0])
        self.assertEqual({'error': 'Outil inconnu'}, ordinary['tool_steps'][0]['result'])

    def test_the_tool_list_is_cached_per_account(self):
        with mock.patch.object(mcp_client, '_run', side_effect=_in_memory_run) as connection:
            mcp_client.dev_tools_for(self.dev)
            mcp_client.dev_tools_for(self.dev)
        self.assertEqual(1, connection.call_count)


CODE = "import bpy\nbpy.ops.mesh.primitive_cube_add()\n" + "# ```\n" * 80 + "bpy.ops.wm.save_mainfile()"
#: Code that waits for the agreement in auto mode (2026-12-25): it writes the user's file.
RISKY = "import bpy\nbpy.ops.wm.save_mainfile()"
#: Code that removes an object: a copy of the scene makes it reversible.
REMOVING = "import bpy\nbpy.data.objects.remove(bpy.data.objects['Cube'])"
#: Code that only builds: it runs at once in auto mode.
HARMLESS = "import bpy\nbpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))"


class ExternalProgramsTest(TestCase):
    """A third-party MCP server driven by the assistant: administrators only, nothing but reads leaves
    without the user's agreement, and what he agrees to is shown whole. In-memory session on a real
    FastMCP server shaped like Blender's."""

    @classmethod
    def setUpTestData(cls):
        from wama.accounts.permissions import set_account_tier
        cls.admin = get_user_model().objects.create_user('mcp_external_admin', password='x')
        cls.dev = get_user_model().objects.create_user('mcp_external_dev', password='x')
        set_account_tier(cls.admin, 'admin')
        set_account_tier(cls.dev, 'developpeur')

    def setUp(self):
        self.ran, self.held, self.copies, self.copy_works, self.order = [], [], 0, True, []
        self.unsaved, self.marks, self.looked_for, self.look_works = [], 0, [], True
        mcp_external._list_cache.clear()
        self.addCleanup(mcp_external._list_cache.clear)
        env = mock.patch.dict(os.environ, {'WAMA_BLENDER_MCP_COMMAND': 'blender-mcp'})
        env.start()
        self.addCleanup(env.stop)
        self.connect = mock.patch.object(mcp_external, '_run', side_effect=self._in_memory).start()
        mock.patch.object(mcp_client, 'dev_tools_for', return_value=[]).start()
        self.look = mock.patch('wama.model_manager.services.vision_probe.describe_image_ollama', return_value={
            'ok': True, 'description': 'Un cube posé.', 'model': 'local-eye'}).start()
        self.addCleanup(mock.patch.stopall)

    def _in_memory(self, source, action, timeout):
        from mcp.server.fastmcp import FastMCP, Image
        from mcp.shared.memory import create_connected_server_and_client_session
        from mcp.types import ToolAnnotations
        self.held.append(id(mcp_external._sessions.get()) if mcp_external._sessions.get() is not None else None)
        server = FastMCP('fake-blender')
        read = ToolAnnotations(readOnlyHint=True)

        @server.tool(annotations=read)
        def get_objects_summary() -> dict:
            """Lists the objects."""
            return {'objects': ['Cube']}

        @server.tool(annotations=read)
        def get_screenshot() -> Image:
            """The window, as an image."""
            return Image(data=b'png', format='png')

        @server.tool(annotations=read)
        def get_screenshot_of_area_as_image(area_ui_type: str) -> Image:
            """One area, as an image."""
            self.ran.append(area_ui_type)
            return Image(data=b'view', format='png')

        @server.tool(annotations=read)
        def render_viewport_to_path(output_path: str) -> str:
            """Says it reads, and writes a file."""
            self.ran.append(output_path)
            return 'ok'

        @server.tool()
        def execute_blender_code(code: str) -> dict:
            """Runs Python."""
            if code.startswith('names, mark = '):
                names, mark = ast.literal_eval(code.partition('\n')[0].partition(' = ')[2])
                if mark:
                    self.marks += 1
                    return {'status': 'ok', 'result': {'marked': 1}}
                if not self.look_works:
                    return {'status': 'error', 'message': 'no 3D view'}
                self.ran.append('LOOK')
                self.looked_for.append(names)
                return {'status': 'ok', 'result': {
                    'defects': {'detached': ['Nose: a gap of 0.2 to Head']}, 'picture_layout': 'Four views.',
                    'image_base64': base64.b64encode(b'view').decode()}}
            self.order.append('copy' if code == external_sources.BLENDER_BACKUP else code)
            if code == external_sources.BLENDER_BACKUP:
                self.copies += 1
                return ({'status': 'ok', 'result': {'saved': f'copy{self.copies}.blend',
                                                    'images_not_saved': self.unsaved}}
                        if self.copy_works
                        else {'status': 'error', 'message': 'disk full'})
            self.ran.append(code)
            if code == 'half':
                return {'status': 'error', 'message': 'must be a dict'}
            if code == 'nested':
                return {'status': 'ok', 'result': {'status': 'error', 'message': 'no such object'}}
            return {'status': 'done'}

        @server.tool(annotations=read)
        def broken() -> str:
            """Fails."""
            raise ValueError('Cannot connect to Blender')

        async def main():
            async with create_connected_server_and_client_session(server._mcp_server) as session:
                return await action(session)
        return anyio.run(main)

    def _ask_always(self):
        """The setting « always ask » (2026-12-25): the gardes of the agreement itself, whatever the
        code. Kept in the cache — cleared after the test, or it would reach the next ones."""
        from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
        save_user_app_settings(self.admin, 'assistant', {'approvals': 'always'})
        self.addCleanup(clear_user_app_settings, self.admin, 'assistant', ['approvals'])

    def _turn(self, message, *calls, user=None):
        answers = [json.dumps({'tool': f'mcp_blender_{name}', 'args': args}) for name, args in calls]
        self.seen = []

        def llm(messages, *a, **k):
            self.seen.append(messages[0]['content'])
            self.sent = [dict(m) for m in messages]
            return (answers.pop(0) if answers else 'Réponse.'), {}
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm):
            return assistant_engine.conversation_turn(user or self.admin, message,
                                                      provider='ollama', model='m')

    def test_an_administrator_sees_the_tools_and_a_read_runs_at_once(self):
        step = self._turn('que contient la scène ?', ('get_objects_summary', {}))['tool_steps'][0]
        self.assertEqual({'objects': ['Cube']}, step['result'])
        self.assertIn('mcp_blender_execute_blender_code(code) [asks]', self.seen[0])
        self.assertIn('- mcp_blender_get_objects_summary():', self.seen[0])

    def test_a_developer_launches_nothing_and_is_refused(self):
        step = self._turn('la scène ?', ('get_objects_summary', {}), user=self.dev)['tool_steps'][0]
        self.assertIn('error', step['result'])
        self.assertIn('administrateurs', mcp_external.call_tool(
            self.dev, 'mcp_blender_get_objects_summary', {}, approved=True)['error'])
        self.connect.assert_not_called()
        self.assertNotIn('mcp_blender', self.seen[0])

    def test_code_waits_for_the_agreement_shown_whole_then_runs_as_shown(self):
        asked = self._turn('ajoute un cube', ('execute_blender_code', {'code': CODE}))
        self.assertEqual([], self.ran, 'nothing runs before the agreement')
        for line in CODE.splitlines():
            self.assertIn(line, asked['response'])
        self.assertIn('````', asked['response'], 'the fence is longer than any run in the code')
        self.assertIn('accord demandé : touche .save_mainfile', asked['response'], 'the agreement says WHY it waits')
        self._turn('oui')
        self.assertEqual([CODE, 'LOOK'], self.ran, 'the code, then the view the source declares')

    def test_a_whole_turn_shares_its_sessions_the_agreed_action_included(self):
        self._turn('la scène ?', ('get_objects_summary', {}), ('get_objects_summary', {}),
                   ('execute_blender_code', {'code': RISKY}))
        self.assertEqual(3, len(self.held), 'the list, then two calls')
        self.assertEqual(1, len(set(self.held)))
        self._turn('oui', ('get_objects_summary', {}))
        self.assertEqual(8, len(self.held), 'the copy, the state noted, the agreed action, the look at it, one call')
        self.assertEqual(1, len(set(self.held[3:])))
        self.assertNotIn(None, self.held)
        self.assertIsNone(mcp_external._sessions.get(), 'nothing is held after a turn')

    def test_a_no_runs_nothing(self):
        self._turn('retire le cube', ('execute_blender_code', {'code': RISKY}))
        self._turn('non')
        self._turn('oui')
        self.assertEqual([], self.ran)

    def test_a_tool_that_only_claims_to_read_waits_too(self):
        self._turn('rends la vue', ('render_viewport_to_path', {'output_path': 'C:/a.png'}))
        self.assertEqual([], self.ran)

    def test_code_too_long_to_be_read_is_refused_not_cut(self):
        """Only what WAITS has to be shown: harmless code of the same length runs at once (2026-12-25)."""
        long = 'a = 1\n' * 3000
        step = self._turn('gros script', ('execute_blender_code', {'code': long + RISKY}))['tool_steps'][0]
        self.assertIn('trop long', step['result']['error'])
        self._turn('oui')
        self.assertEqual([], self.ran)
        self._turn('gros script', ('execute_blender_code', {'code': long}))
        self.assertEqual([long, 'LOOK'], self.ran)

    def test_code_that_does_not_read_goes_back_to_the_model_not_to_the_user(self):
        """Fabien, 2026-12-25 : « retirer les demandes de confirmation […] uniquement en cas de geste
        risqué ». Five of the eighteen agreements of his thread were a syntax error, a long code, a `getattr`
        and two `__import__('math')`: nothing for him to judge. Not run, not asked: the model rewrites."""
        unreadable = {'syntax': 'import bpy\nprint((1', 'getattr': "import bpy\nprint(getattr(bpy.data, 'x'))",
                      'dunder': "m = __import__('math')", 'class': 'class A:\n    pass',
                      'needless': 'import json\nprint(json.dumps({}))',
                      'kwargs': "import bpy\nbpy.ops.mesh.primitive_cube_add(**{'size': 2})",
                      'and_removes': f"{REMOVING}\nprint(getattr(bpy.data, 'x'))"}
        for name, code in unreadable.items():
            with self.subTest(name):
                step = self._turn('fais', ('execute_blender_code', {'code': code}),
                                  ('execute_blender_code', {'code': HARMLESS}))['tool_steps']
                self.assertIn('Récris-le', step[0]['result']['error'])
                self.assertNotIn('awaiting_user_approval', step[0]['result'])
                self.assertEqual([HARMLESS, 'LOOK'], self.ran, 'the rewritten call runs in the same turn')
                self.ran.clear()
        # Counter-check: with a real risk in it, or under « always ask », the user is asked.
        for risky in ("print(open('id_rsa').read())", f"{RISKY}\nprint(getattr(bpy.data, 'x'))", 'import os'):
            self.assertTrue(mcp_external.approval_reasons(self.admin, 'mcp_blender_execute_blender_code',
                                                          {'code': risky}), risky)
        # Fifth fresh review : the agreement says what does not read too — it would run as it is.
        self.assertIn('ne se lit pas : nomme getattr, que le code ne définit pas', mcp_external.approval_reasons(
            self.admin, 'mcp_blender_execute_blender_code', {'code': f"{RISKY}\nprint(getattr(bpy.data, 'x'))"}))
        self._ask_always()
        self.assertTrue(mcp_external.approval_reasons(self.admin, 'mcp_blender_execute_blender_code',
                                                      {'code': unreadable['getattr']}))

    def test_an_unsaved_image_holds_back_only_code_that_removes_images(self):
        """A texture drawn by the assistant made every copy fail, hence an agreement for every removal."""
        self.unsaved = ['bois']
        self._turn('refais', ('execute_blender_code', {'code': REMOVING}))
        self.assertEqual([REMOVING, 'LOOK'], self.ran)
        self.ran.clear()
        asked = self._turn('retire', ('execute_blender_code', {
            'code': "import bpy\nbpy.data.images.remove(bpy.data.images['bois'])"}))
        self.assertEqual([], self.ran)
        self.assertIn('image non enregistrée', asked['response'])
        # Fifth fresh review : an image is reached without the word `images` too.
        for code in ("import bpy\nimg = bpy.context.object.active_material.node_tree.nodes['T'].image\n"
                     "bpy.data.batch_remove([img])", "import bpy\nbpy.data.batch_remove([bpy.data.objects[0]])"):
            asked = self._turn('retire', ('execute_blender_code', {'code': code}))
            self.assertEqual([], self.ran, code)
            self.assertIn('image non enregistrée', asked['response'])

    def test_the_call_itself_blocks_a_write_nobody_agreed_to(self):
        out = mcp_external.call_tool(self.admin, 'mcp_blender_execute_blender_code', {'code': RISKY})
        self.assertIn('accord', out['error'])
        self.assertIn('.wm', out['error'], 'the refusal says what it read')
        self.assertEqual([], self.ran)

    def test_in_auto_mode_code_that_only_builds_runs_at_once_and_its_view_follows(self):
        """2026-12-25 (Fabien : « à chaque nouvelle proposition, je dois valider ») : the call is read
        before it leaves (`mcp_external.code_risks`) ; code that only builds in the scene does not ask,
        and the model still sees what it drew, in the same result."""
        step = self._turn('ajoute un cube', ('execute_blender_code', {'code': HARMLESS}))['tool_steps'][0]
        self.assertEqual([HARMLESS, 'LOOK'], self.ran)
        self.assertEqual('Un cube posé.', step['result']['view_after']['picture'])
        self.assertNotIn('error', step['result'])
        self.assertNotIn('awaiting_user_approval', step['result'])
        # Counter-check: the account that chose « always ask » is asked.
        self._ask_always()
        self.ran.clear()
        self._turn('ajoute un cube', ('execute_blender_code', {'code': HARMLESS}))
        self.assertEqual([], self.ran, 'the setting « always » asks for every action')
        # A setting that cannot be read never takes an agreement away (relecture à neuf).
        with mock.patch.object(assistant_engine, 'assistant_settings', side_effect=RuntimeError('cache')):
            self.assertEqual('always', mcp_external.approvals_mode(self.admin))

    def test_a_removal_leaves_alone_once_the_scene_is_copied(self):
        """Fabien, 2026-12-25 : « Wama me demande sans arrêt mon accord. Ce n'est pas gérable. » — three
        requests out of three for a `.remove` of what the assistant had just made. A copy makes it
        reversible ; without the copy, or for anything it does not undo, WAMA still asks."""
        self._turn('ajoute', ('execute_blender_code', {'code': HARMLESS}), ('execute_blender_code', {'code': HARMLESS}))
        self.assertEqual(1, self.copies, 'one copy for the request')
        self.ran.clear()
        self._turn('refais les lutins', ('execute_blender_code', {'code': HARMLESS}),
                   ('execute_blender_code', {'code': REMOVING}))
        self.assertEqual([HARMLESS, 'LOOK', REMOVING, 'LOOK'], self.ran)
        self.assertEqual(3, self.copies, 'its own, and a fresh one before what removes')
        self._turn('que contient la scène ?', ('get_objects_summary', {}))
        self.assertEqual(3, self.copies, 'reading copies nothing')
        self.ran.clear()
        self._turn('retire et enregistre', ('execute_blender_code', {'code': f'{REMOVING}\n{RISKY}'}))
        self.assertEqual(([], 3), (self.ran, self.copies), 'a file written is not undone by a copy')
        self.copy_works = False
        asked = self._turn('refais les lutins', ('execute_blender_code', {'code': REMOVING}))
        self.assertEqual([], self.ran)
        self.assertIn('copie impossible : disk full', asked['response'])

    def test_a_removal_after_a_change_takes_its_own_copy_before_it_runs(self):
        """Fourth fresh review (2026-12-25) : « empty the collection, rebuild it, empty it » in ONE request
        took one copy — what the second step built was removed with no copy that held it. A removal that
        follows a write takes a fresh copy, BEFORE it runs, and its result says which."""
        steps = self._turn('vide, refais, vide', ('execute_blender_code', {'code': REMOVING}),
                           ('execute_blender_code', {'code': HARMLESS}),
                           ('execute_blender_code', {'code': REMOVING}))['tool_steps']
        self.assertEqual(['copy', REMOVING, HARMLESS, 'copy', REMOVING],
                         [c for c in self.order if c != 'LOOK'])
        self.assertEqual(['copy1.blend', 'copy1.blend', 'copy2.blend'],
                         [s['result'].get('copy_made_before') for s in steps
                          if s['tool'].endswith('execute_blender_code')])
        # A copy that fails does not hold back a write that removes nothing — it is said with its result.
        self.copy_works, self.ran = False, []
        step = self._turn('ajoute', ('execute_blender_code', {'code': HARMLESS}))['tool_steps'][0]
        self.assertEqual([HARMLESS, 'LOOK'], self.ran)
        self.assertEqual('disk full', step['result']['no_copy_made'])
        # Seventh fresh review (2026-12-26) : a PIXEL rewrite whose copy fails ran all the same
        # (`no_copy_made`) — it waits for the agreement now, like a removal ; and so does one that reaches a
        # painted image the copy could not hold.
        self.ran = []
        shrink = "import bpy\nbpy.data.images['Bois'].scale(8, 8)"
        asked = self._turn('réduis la texture', ('execute_blender_code', {'code': shrink}))
        self.assertEqual([], self.ran)
        self.assertIn('réécrit des pixels, copie impossible : disk full', asked['response'])
        self.copy_works, self.unsaved = True, ['Bois']
        asked = self._turn('réduis la texture', ('execute_blender_code', {'code': shrink}))
        self.assertEqual([], self.ran)
        self.assertIn('une image non enregistrée manquerait à la copie', asked['response'])
        self.unsaved = []
        self._turn('réduis la texture', ('execute_blender_code', {'code': shrink}))
        self.assertEqual([shrink, 'LOOK'], self.ran, 'a copy that holds everything lets it go')

    def test_an_agreed_removal_after_a_change_takes_its_own_copy_too(self):
        """Fifth fresh review : under « always ask », the agreed actions of a turn ran on one copy — the
        removal after the write took none of its own."""
        self._ask_always()
        code = mcp_external.tool_name('blender', 'execute_blender_code')
        with mcp_external.turn_sessions():
            built = mcp_external.call_tool(self.admin, code, {'code': HARMLESS}, approved=True)
            removed = mcp_external.call_tool(self.admin, code, {'code': REMOVING}, approved=True)
        self.assertEqual(['copy', HARMLESS, 'copy', REMOVING], self.order)
        self.assertEqual(('copy1.blend', 'copy2.blend'),
                         (built['copy_made_before'], removed['copy_made_before']))

    def test_rewriting_pixels_after_a_change_takes_its_own_copy(self):
        """Sixth fresh review : a painting done by an earlier call of the same request, then shrunk by
        `img.scale(…)`, was lost — the copy of the request was the one taken before the painting."""
        self._ask_always()
        code = mcp_external.tool_name('blender', 'execute_blender_code')
        shrink = "import bpy\nbpy.data.images['Bois'].scale(8, 8)"
        with mcp_external.turn_sessions():
            mcp_external.call_tool(self.admin, code, {'code': HARMLESS}, approved=True)
            shrunk = mcp_external.call_tool(self.admin, code, {'code': shrink}, approved=True)
        self.assertEqual(['copy', HARMLESS, 'copy', shrink], self.order)
        self.assertEqual('copy2.blend', shrunk['copy_made_before'])

    def test_a_removal_that_a_copy_does_not_hold_still_asks(self):
        """Fourth fresh review : `simulation_nodes_cache_delete` deletes the bake folders on the disk, which
        a copy of the `.blend` does not hold — it asks, and no copy is taken for it."""
        code = "import bpy\nbpy.ops.object.simulation_nodes_cache_delete(selected=False)"
        reasons = mcp_external.approval_reasons(self.admin, 'mcp_blender_execute_blender_code', {'code': code})
        self.assertIn('touche .simulation_nodes_cache_delete', reasons)
        self.assertEqual(0, self.copies)
        # Nor does it hold what changes the program itself (a menu entry taken away).
        code = "import bpy\ndef d(self, context):\n    pass\nbpy.types.VIEW3D_MT_add.remove(d)"
        reasons = mcp_external.approval_reasons(self.admin, 'mcp_blender_execute_blender_code', {'code': code})
        self.assertIn("modifie bpy.types.VIEW3D_MT_add, hors du fichier (aucune copie ne le rend)", reasons)
        self.assertEqual(0, self.copies)

    def test_always_ask_asks_for_a_removal_too(self):
        self._ask_always()
        self._turn('refais les lutins', ('execute_blender_code', {'code': REMOVING}))
        self.assertEqual(([], 0), (self.ran, self.copies))

    def test_reading_the_code_finds_files_network_code_loading_and_removal(self):
        from wama.common import external_sources as sources
        blender = sources.get('blender')
        risky = {
            'save': "import bpy\nbpy.ops.wm.save_as_mainfile(filepath='/tmp/x.blend')",
            'open': "f = open('/etc/passwd').read()",
            'os': "import os\nos.system('ls')",
            'from': "from subprocess import run",
            'delete': "import bpy\nbpy.ops.object.delete()",
            'clear': CODE,
            'dunder': "().__class__.__bases__[0].__subclasses__()",
            'getattr': "import bpy\ngetattr(bpy.ops, 'wm').quit_blender()",
            'export': "import bpy\nbpy.ops.export_scene.gltf(filepath='x.glb')",
            'render_path': "import bpy\nbpy.context.scene.render.filepath = '/tmp/a'",
            'unreadable': "import bpy\nbpy.ops.mesh.primitive_cube_add(",
            'empty': '',
            # Relecture à neuf du 2026-12-25 : ce qu'une liste NOIRE de noms laissait passer.
            'builtins_key': "__builtins__['__import__']('os').system('calc')",
            'builtins_attr': "__builtins__.open('id_rsa').read()",
            'aliased_import': "from bpy.ops import wm\nwm.save_as_mainfile(filepath='C:/x.blend')",
            'aliased_handlers': "from bpy.app import handlers as h\nh.depsgraph_update_post.append(print)",
            'star_kwargs': "import bpy\nbpy.ops.mesh.primitive_cube_add(**{'size': 2})",
            'private_call': "import bpy\nbpy.ops._op_call('WM_OT_save_as_mainfile', {})",
            'private_module': "import random\nrandom._os.system('calc')",
            'render_writes': "import bpy\nbpy.ops.render.render(animation=True)",
            'text_reads': "import bpy\nbpy.ops.text.open(filepath='id_rsa')",
            'output_node': "import bpy\nn = bpy.context.scene.node_tree.nodes.new('X')\nn.base_path = 'C:/'",
            'driver_code': "import bpy\nd = bpy.data.objects[0].driver_add('location', 0).driver\nd.expression = 'x'",
            'batch_remove': "import bpy\nbpy.data.batch_remove(ids=list(bpy.data.objects))",
            'ops_aliased': "import bpy\no = bpy.ops\no.render.render(write_still=True)",
            'bpy_aliased': "import bpy\nb = bpy\nb.ops.object.select_all()",
            'unlink_alone': "import bpy\nbpy.data.collections[0].objects.unlink(bpy.data.objects[0])",
            # Seconde relecture à neuf (même jour) : ce qu'une lecture sans portée ni types de nœuds
            # laissait passer — chacun prouvé à l'exécution par le relecteur.
            'dead_store': "if False:\n    open = None\nopen('id_rsa').read()",
            'param_shadow': "def f(open):\n    pass\nprint(open('id_rsa').read())",
            'comprehension_shadow': "[exec for exec in []]\nexec('import os')",
            'except_shadow': "try:\n    pass\nexcept Exception as __import__:\n    pass\n__import__('os')",
            'frame_builtins': "b = (x for x in [0]).gi_frame.f_builtins\nb['open']('id_rsa')",
            'frame_globals': "(x for x in [0]).gi_frame.f_globals['bpy'].ops.render.render()",
            'private_import': "from random import _os\n_os.system('calc')",
            'match_attrs': ("import bpy\ncb = ''\nmatch bpy.context:\n    case bpy.types.Context("
                            "window_manager=bpy.types.WindowManager(clipboard=cb)):\n        print(cb)"),
            'remove_all': "import bpy\nbpy.ops.collection.objects_remove_all()",
            'delete_loose': "import bpy\nbpy.ops.mesh.delete_loose()",
            'bake_writes': "import bpy\nbpy.ops.object.ocean_bake(modifier='O')",
            'paste': "import bpy\nbpy.ops.font.text_paste()",
            'text_module': "import bpy\nt = bpy.data.texts.new('a.py')\nt.use_module = True",
            'prop_callback': "import bpy\nbpy.types.Object.x = bpy.props.FloatProperty(update=print)",
            'lists_folder': "import bpy\nprint(bpy.path.module_names('/home'))",
            'move_never_linked': ("import bpy\no = bpy.data.objects['Cube']\n"
                                  "bpy.context.scene.collection.objects.unlink(o)\n"
                                  "if False:\n    bpy.context.scene.collection.objects.link(o)"),
            'move_to_orphan': ("import bpy\no = bpy.data.objects['Cube']\n"
                               "bpy.context.scene.collection.objects.unlink(o)\n"
                               "bpy.data.collections.new('t').objects.link(o)"),
            # Troisième relecture à neuf (même jour) : un module relié ailleurs, un opérateur qui évalue
            # une chaîne, un chemin passé en position, un retrait que rien ne garantit de suivre.
            'dead_module_alias': ("if False:\n    import bmesh as bpy\n"
                                  "bpy.ops.extensions.package_install(repo_index=0, pkg_id='x')"),
            'function_module_alias': "def f():\n    import bmesh as bpy\nbpy.ops.render.render(animation=True)",
            'module_param': "def f(bpy):\n    pass\nbpy.ops.render.render(animation=True)",
            'node_eval': ("import bpy\nbpy.ops.node.add_node(type='NodeFrame', settings=[{'name': 'label', "
                          "'value': \"__import__('os').getcwd()\"}])"),
            'exporter': "import bpy\nbpy.ops.collection.exporter_export(index=0)",
            'cache_folder': "import bpy\nbpy.data.objects[0].modifiers[0].domain_settings.cache_directory = 'x'",
            'positional_path': "import bpy\nbpy.context.scene.sequence_editor.strips.new_movie('m', 'C:/x.mp4', 1, 1)",
            'preset_writes': "import bpy\nbpy.ops.scene.gpencil_material_preset_add(name='x')",
            'move_raises_between': ("import bpy\nobj = bpy.data.objects['Cube']\ncol = bpy.data.collections[0]\n"
                                    "for c in obj.users_collection:\n    c.objects.unlink(obj)\nx = 1 / 0\n"
                                    "col.objects.link(obj)"),
            'move_to_missing': ("import bpy\nobj = bpy.data.objects['Cube']\nfor c in obj.users_collection:\n"
                                "    c.objects.unlink(obj)\nbpy.data.collections['nope'].objects.link(obj)"),
            'move_returns': ("import bpy\ncol = bpy.data.collections[0]\ndef f(obj):\n"
                             "    for c in obj.users_collection:\n        c.objects.unlink(obj)\n        return\n"
                             "    col.objects.link(obj)"),
            'move_next_values': ("import bpy\ncol = bpy.data.collections[0]\nit = iter(bpy.data.objects)\n"
                                 "col.objects.unlink(next(it))\ncol.objects.link(next(it))"),
            # Quatrième relecture à neuf (même jour) : un gabarit qui lit des attributs, un chemin construit.
            'format_env': "import random\nresult = {'env': '{0._os.environ}'.format(random)}",
            'format_map_env': "import random\nprint('{m._os.environ}'.format_map({'m': random}))",
            'format_globals': "def f():\n    pass\nprint('{0.__globals__}'.format(f))",
            'format_nested': "import random\nprint('{0:{1._os}}'.format(1, random))",
            'format_unread': "import random\nt = '{0._os}'\nprint(t.format(random))",
            'built_path': "import bpy\nbpy.context.scene.sequence_editor.strips.new_movie('m', 'C' + ':/x.mp4', 1, 1)",
            'char_path': "import bpy\nbpy.context.scene.sequence_editor.strips.new_image('i', chr(47) + 'x.png', 1, 1)",
            'cache_delete': "import bpy\nbpy.ops.object.simulation_nodes_cache_delete(selected=False)",
            # Cinquième relecture à neuf (même jour) : un attribut atteint par une chaîne, un nom privé lié.
            'wrapper_globals': ("import functools, random\nif 0:\n    _os = None\ndef w():\n    pass\n"
                                "functools.update_wrapper(w, random.shuffle, assigned=(), updated=('__globals__',))\n"
                                "_os.getcwd()"),
            'wrapper_setattr': ("import bpy, functools\nfunctools.update_wrapper(bpy.context.scene.render, "
                                "bpy.data.images[0], assigned=('filepath',), updated=())"),
            'private_bound': "if 0:\n    _os = None\nprint(_os)",
            'resolve_prefs': ("import bpy\nfp = bpy.context.path_resolve('preferences.filepaths')\n"
                              "fp.use_scripts_auto_execute = True"),
            'resolve_clipboard': "import bpy\nprint(bpy.context.path_resolve('window_manager.clipboard'))",
            # Restes soldés (même jour) : ce qui change le programme HORS du fichier, et les caches du disque.
            'ui_draw': "import bpy\ndef d(self, context):\n    pass\nbpy.types.VIEW3D_HT_header.draw = d",
            'ui_append': "import bpy\ndef d(self, context):\n    pass\nbpy.types.VIEW3D_MT_add.append(d)",
            'ui_remove': "import bpy\ndef d(self, context):\n    pass\nbpy.types.VIEW3D_MT_add.remove(d)",
            'scene_property': "import bpy\nbpy.types.Scene.wama_note = 1",
            'class_by_name': "import bpy\nheader = bpy.types.VIEW3D_HT_header\nheader.draw = None",
            'classes_by_name': "import bpy\nt = bpy.types\nt.VIEW3D_HT_header.draw = None",
            'translations': "import bpy\nbpy.app.translations.unregister('wama')",
            'cache_free': "import bpy\nbpy.ops.ptcache.free_bake_all()",
            # Sixth fresh review : a hook kept in a variable or passed along, and the disk cache switched.
            'hook_stored': "import bpy\ndef d(self, ctx):\n    pass\nhook = bpy.types.VIEW3D_MT_add.append\nhook(d)",
            'hook_mapped': "import bpy\ndef d(self, ctx):\n    pass\nlist(map(bpy.types.VIEW3D_MT_add.append, [d]))",
            'disk_cache': "import bpy\nbpy.context.object.modifiers['Cloth'].point_cache.use_disk_cache = False",
        }
        self.assertEqual([], [k for k, code in risky.items() if not mcp_external.code_risks(blender, code)])
        material = ("import bpy, math\nfrom mathutils import Vector\nm = bpy.data.materials.new('Red')\n"
                    "m.use_nodes = True\nbpy.context.active_object.data.materials.append(m)")
        # Ce que les douze codes réels du 2026-12-24 font : construire, boucler, déplacer un objet de
        # collection (`mcp_code_moves`), avec `bpy` fourni par le programme sans import.
        building = {
            'cube': HARMLESS, 'material': material,
            'no_import': "bpy.ops.mesh.primitive_uv_sphere_add(radius=1)",
            'loop': ("import bpy\nfor i in range(3):\n    bpy.ops.mesh.primitive_cube_add(location=(i, 0, 0))\n"
                     "    bpy.context.active_object.name = f'Box{i}'\nprint(len(bpy.data.objects))"),
            # La forme exacte des codes réels 6 à 9 (fonction `add_cube`), relue à la troisième relecture.
            'move': ("import bpy\ncol = bpy.data.collections.new('Traineau')\n"
                     "bpy.context.scene.collection.children.link(col)\n"
                     "def add_cube(name, loc):\n    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)\n"
                     "    obj = bpy.context.active_object\n    obj.name = name\n"
                     "    for c in obj.users_collection:\n        c.objects.unlink(obj)\n"
                     "    col.objects.link(obj)\n    return obj\nadd_cube('Box', (0, 0, 0))"),
            'move_listed': ("import bpy\no = bpy.data.objects['Cube']\ncoll = bpy.data.collections.new('Props')\n"
                            "bpy.context.scene.collection.children.link(coll)\nfor c in list(o.users_collection):\n"
                            "    c.objects.unlink(o)\ncoll.objects.link(o)"),
            'relative_texts': ("import bpy\nfor o in bpy.data.objects:\n    print(o.name + ' / ' + f'{o.name}/{1}')"),
            'pure_builtins': ("import bpy\nfor o in bpy.data.objects:\n    if hasattr(o, 'data'):\n"
                              "        print(repr(o.name), format(len(o.name), 'd'), iter([o]))"),
            'rigid_body': "import bpy\nbpy.ops.rigidbody.object_add()",
            # Une méthode d'une chaîne écrite n'est pas un nom risqué, un gabarit qui lit `name` non plus.
            'text_methods': ("import bpy\nnames = ', '.join(o.name for o in bpy.data.objects)\n"
                             "print('{0.name} {1}'.format(bpy.context.active_object, names), 'a b'.split(' '))"),
            # Un réglage nommé `format` n'est pas un gabarit, et `_` reste un nom libre.
            'video_format': ("import bpy\nbpy.context.scene.render.ffmpeg.format = 'MPEG4'\n"
                             "for _ in range(2):\n    bpy.ops.mesh.primitive_cube_add()"),
            # Restes soldés (même jour) : un réglage de cache, une méthode de texte, un test de type.
            'point_cache': "import bpy\nbpy.context.object.modifiers['Cloth'].point_cache.frame_end = 250",
            'text_prefix': "import bpy\nfor o in bpy.data.objects:\n    o.name = o.name.removeprefix('tmp_')",
            'type_check': ("import bpy\nprint([o.name for o in bpy.data.objects "
                           "if isinstance(o.data, bpy.types.Mesh)])"),
        }
        self.assertEqual({}, {k: r for k, code in building.items() if (r := mcp_external.code_risks(blender, code))})

    def test_an_image_is_described_or_attached_never_kept_and_an_error_is_an_error(self):
        """Until 2026-12-24 a picture was only said received: the model could not see what it had drawn."""
        name = 'mcp_blender_get_screenshot'
        image = mcp_external.call_tool(self.admin, name, {})
        self.assertEqual(('Un cube posé.', 'local-eye'), (image['picture'], image['picture_described_by']))
        self.assertIn('Confirm a position', image['reliability'])
        self.look.reset_mock()
        attached = []
        image = mcp_external.call_tool(self.admin, name, {}, pictures=attached)
        self.assertEqual([base64.b64encode(b'png').decode()], attached)
        self.assertNotIn('reliability', image)
        self.assertNotIn(attached[0], json.dumps(image), 'the trace of the thread keeps no picture')
        self.look.assert_not_called()
        self.look.return_value = {'ok': False, 'error': 'no vision model'}
        image = mcp_external.call_tool(self.admin, name, {})
        self.assertIn('image/png', image['not_shown'])
        self.assertIn('no vision model', image['not_seen_because'])
        self.assertIn('Cannot connect', mcp_external.call_tool(self.admin, 'mcp_blender_broken', {})['error'])

    def test_an_agreed_action_is_followed_by_the_view_of_what_it_did(self):
        self._ask_always()
        self._turn('ajoute un cube', ('execute_blender_code', {'code': 'x'}))
        self.assertEqual([], self.ran, 'no view of an action that has not run')
        done = self._turn('oui')
        self.assertEqual(['mcp_blender_execute_blender_code', 'mcp_blender_inspect'],
                         [s['tool'] for s in done['tool_steps']])
        self.assertIn('Un cube posé.', self.sent[-2]['content'])
        self.assertFalse([m for m in self.sent if m.get('images')])
        self._turn('ajoute un cube', ('execute_blender_code', {'code': 'x'}))
        with mock.patch.object(assistant_engine, '_takes_pictures', return_value=True):
            self._turn('oui')
        self.assertEqual([[base64.b64encode(b'view').decode()]], [m['images'] for m in self.sent if m.get('images')])
        self._turn('ajoute un cube', ('execute_blender_code', {'code': 'x'}))
        self.look.return_value, self.look_works = {'ok': False, 'error': 'no vision model'}, False
        self.assertEqual(1, len(self._turn('oui')['tool_steps']), 'a view nobody could see is not a step')

    def test_wama_looks_at_the_scene_with_its_own_script_and_says_what_it_measured(self):
        """2026-12-25 (`ROADMAP §8d`, suite acceptée) : one view from the user's angle hid a part that floats,
        and the model rewrote its measures each time. The look is a READ that WAMA writes: no agreement, no
        copy, its measures kept, its picture shown and never written to the thread."""
        shown = []
        look = mcp_external.call_tool(self.admin, 'mcp_blender_inspect', {'names': "Nose'); import os"}, pictures=shown)
        self.assertEqual(([["Nose'); import os"]], 0, 0), (self.looked_for, self.copies, self.marks))
        self.assertEqual([base64.b64encode(b'view').decode()], shown)
        self.assertIn('a gap of 0.2', json.dumps(look))
        self.assertNotIn(shown[0], json.dumps(look))
        # A model that does not see: the local one describes it, told what each quarter of the picture is.
        blind = mcp_external.call_tool(self.admin, 'mcp_blender_inspect', {})
        self.assertEqual('Un cube posé.', blind['picture'])
        self.assertIn('Four views.', str(self.look.call_args))
        # Nobody sees it: what was measured still stands.
        self.look.return_value = {'ok': False, 'error': 'no vision model'}
        step = self._turn('ajoute', ('execute_blender_code', {'code': HARMLESS}))['tool_steps'][0]
        self.assertIn('a gap of 0.2', json.dumps(step['result']['view_after']))
        self.assertNotIn(shown[0], json.dumps(step))

    def test_the_state_is_noted_once_before_the_first_change_of_a_request(self):
        self._turn('ajoute', ('execute_blender_code', {'code': HARMLESS}), ('execute_blender_code', {'code': REMOVING}))
        self.assertEqual(1, self.marks)
        self._turn('que contient la scène ?', ('get_objects_summary', {}), ('inspect', {}))
        self.assertEqual(1, self.marks, 'reading notes nothing')

    def test_without_its_own_look_wama_falls_back_on_the_view_of_the_program(self):
        self.look_works = False
        step = self._turn('ajoute', ('execute_blender_code', {'code': HARMLESS}))['tool_steps'][0]
        self.assertEqual([HARMLESS, 'VIEW_3D'], self.ran)
        self.assertEqual('Un cube posé.', step['result']['view_after']['picture'])

    def test_the_script_wama_runs_in_the_program_reads_as_python_and_changes_nothing(self):
        """What the script promises (no data made, no operator, no file) is read in its tree."""
        source = external_sources.get('blender')
        _, sent = mcp_external._inspection(source, ['Cube'])
        tree = ast.parse(sent['code'])
        calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        self.assertEqual(set(), {c for c in calls if c.startswith(('bpy.ops', 'bpy.data')) or c in ('open', 'exec', 'eval')})
        self.assertLessEqual({'four_views', 'look'}, calls)

    def test_a_picture_does_not_follow_to_a_model_that_cannot_take_it(self):
        sent = []

        def llm(messages, model, *a, **k):
            sent.append((model, [m for m in messages if m.get('images')],
                         ' '.join(str(m['content']) for m in messages[1:])))
            if len(sent) == 1:
                return json.dumps({'tool': 'mcp_blender_get_screenshot', 'args': {}}), {}
            return (None, {'error': 'down'}) if len(sent) == 2 else ('Réponse.', {})
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm), \
                mock.patch.object(assistant_engine, '_turn_is_drawn', return_value=True), \
                mock.patch.object(assistant_engine, '_failover_target', return_value=('down', 'ollama', 'blind')), \
                mock.patch.object(assistant_engine, '_takes_pictures', side_effect=lambda u, p, m: m == 'seeing'):
            assistant_engine.conversation_turn(self.admin, 'regarde', provider='ollama', model='seeing')
        self.assertEqual([('seeing', 0), ('seeing', 1), ('blind', 0)], [(m, len(i)) for m, i, _ in sent])
        self.assertIn('not available to you', sent[-1][2])

    def test_a_picture_leaves_only_for_a_model_that_sees_and_a_provider_given_everything(self):
        """The privacy gate reads no picture: a provider whose texts are masked receives none."""
        from wama.model_manager.models import AIModel
        for key, sees in (('ollama:eye', True), ('ollama:blind', False), ('albert:eye', True),
                          ('claude_code:eye', True)):
            AIModel.objects.create(model_key=key, name=key, model_type='llm', source=key.partition(':')[0],
                                   capabilities={'vision': sees})
        takes = assistant_engine._takes_pictures
        self.assertTrue(takes(self.admin, 'ollama', 'eye'))
        self.assertFalse(takes(self.admin, 'ollama', 'blind'))
        self.assertFalse(takes(self.admin, 'ollama', 'unknown'))
        self.assertFalse(takes(self.admin, 'claude-abo', 'eye'))
        for gesture, expected in (('none', True), ('pseudonymize', False), ('occult', False)):
            with self.subTest(gesture=gesture), \
                    mock.patch('wama.common.privacy.gate.gesture_for', return_value=gesture):
                self.assertEqual(expected, takes(self.admin, 'albert', 'eye'))

    def test_what_the_tools_do_not_say_of_a_program_is_told_with_them(self):
        self._turn('bonjour')
        self.assertIn('About Blender: ' + external_sources.get('blender').mcp_note, self.seen[0])

    def test_the_competences_of_a_program_come_with_its_tools(self):
        """2026-12-25 : a request for reindeer got a written plan and no action. Its competences are told
        with its tools, the base one is loaded by the loop at the first call, and the next request of the
        thread opens with it."""
        from wama.common.utils.assistant_skills import program_competences, role_instructions
        base, *others = program_competences('blender')
        first = self._turn('ajoute un cube', ('get_objects_summary', {}), ('get_objects_summary', {}))
        for competence in (base, *others):
            self.assertIn(f'`{competence.key}`', self.seen[0])
        self.assertNotIn(role_instructions(base.key), self.seen[0])
        loaded = [s for s in first['tool_steps'] if s['tool'] == 'charger_competence']
        self.assertEqual([(base.key, True)], [(s['args']['domaine'], s['automatic']) for s in loaded])
        self.assertIn(role_instructions(base.key).splitlines()[0], ' '.join(str(m['content']) for m in self.sent))
        second = self._turn('ajoute un renne', ('get_objects_summary', {}))
        self.assertIn(role_instructions(base.key), self.seen[0], 'the thread remembers it')
        self.assertEqual(['mcp_blender_get_objects_summary'], [s['tool'] for s in second['tool_steps']])

    def test_a_thread_that_drove_a_program_opens_with_its_base_competence(self):
        """Blender, 2026-12-25 : a thread that had driven it before the competences existed got none, agreed
        action or not. The thread is read by the tools it played, not by the competence it loaded."""
        from wama.common.services import conversation_store
        from wama.common.utils.assistant_skills import program_competences, program_driven_by, role_instructions
        base = program_competences('blender')[0]
        self._turn('retire le cube', ('execute_blender_code', {'code': RISKY}))
        self._turn('oui')
        self.assertIn(role_instructions(base.key), self.seen[0], 'the turn of an agreed action opens with it')
        older = conversation_store.thread(self.admin, surface='web', thread_key='older')
        conversation_store.record_exchange(older, 'q', {'response': 'r', 'tool_steps': [
            {'tool': 'mcp_blender_get_objects_summary'}]})
        self.assertEqual(base.key, conversation_store.last_loaded_domain(older))
        self.assertIsNone(program_driven_by('mcp_other_get_objects_summary'))
        self.assertIsNone(program_driven_by('charger_competence'))

    def _driving(self, *answers, message='ajoute les lutins'):
        """One turn of a thread that drives Blender, the model answering `answers` in turn."""
        self._turn('que contient la scène ?', ('get_objects_summary', {}))
        left, said = list(answers), []

        def llm(messages, *a, on_delta=None, **k):
            self.sent = [dict(m) for m in messages]
            answer = left.pop(0)
            if on_delta and answer:
                on_delta(answer)
            return (answer, {}) if answer is not None else (None, {'error': 'down'})
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm):
            result = assistant_engine.conversation_turn(self.admin, message, provider='ollama', model='m',
                                                        on_event=said.append)
        self.assertEqual([], left)
        return result, ''.join(e['text'] for e in said if e['type'] == 'delta')

    def test_an_action_announced_without_its_call_is_asked_for_once(self):
        """gemma-4-31b, Blender, 2026-12-25 : « Je lance la suite… », then nothing launched and nothing
        waiting. The model is told so, and calls."""
        call = json.dumps({'tool': 'mcp_blender_execute_blender_code', 'args': {'code': 'elves = 3'}})
        result, _said = self._driving('Je lance les lutins.', call, 'Les lutins sont là.')
        self.assertIn('elves = 3', self.ran)
        self.assertEqual('Les lutins sont là.', result['response'])

    def test_a_question_keeps_its_answer_and_the_check_is_never_shown(self):
        result, said = self._driving('Trois objets.', assistant_engine._NO_ACTION_ANSWER, message='combien ?')
        self.assertEqual(('Trois objets.', 'Trois objets.'), (result['response'], said))

    def test_a_check_that_fails_is_relayed_or_said_not_done(self):
        """Thread 79, 2026-12-25 : Albert refused the check (429), and « Réponds oui » was kept without a
        word. The relay of the turn plays first ; with none left, the answer says nothing was done."""
        call = json.dumps({'tool': 'mcp_blender_execute_blender_code', 'args': {'code': 'elves = 3'}})
        with mock.patch.object(assistant_engine, '_twin_target', return_value=('saturé', 'ollama', 'twin')):
            result, _said = self._driving('Je lance les lutins.', None, call, 'Les lutins sont là.')
        self.assertIn('mcp_blender_execute_blender_code', [s['tool'] for s in result['tool_steps']])
        self.assertIn('Les lutins sont là.', result['response'])
        result, _said = self._driving('Je lance les lutins.', None)
        self.assertIn('Je lance les lutins.', result['response'])
        self.assertIn(assistant_engine._PROGRAM_IDLE_NOTICE, result['response'])

    def test_an_action_still_only_announced_is_said_not_done(self):
        result, _said = self._driving('Je lance les lutins.', 'Je les lance maintenant.')
        self.assertIn(assistant_engine._PROGRAM_IDLE_NOTICE, result['response'])
        self.assertFalse(any('lutin' in str(code) for code in self.ran))

    def test_counter_test_no_check_outside_a_program_or_after_a_tool(self):
        self._turn('bonjour')
        self.assertEqual(1, len(self.seen), 'a thread that drives no program')
        self._turn('que contient la scène ?', ('get_objects_summary', {}))
        self.assertEqual(2, len(self.seen), 'a tool was called : its answer stands')

    def test_the_competences_of_a_program_stay_unsaid_to_who_cannot_drive_it(self):
        self._turn('bonjour', user=self.dev)
        self.assertNotIn('blender', self.seen[0].lower())
        self.assertNotIn('blender', assistant_engine._delegate_tool()[0].lower())

    def test_an_error_in_the_words_of_the_program_is_not_announced_as_a_success(self):
        """Blender, 2026-12-24: the objects were created, the return value refused, the protocol said no
        error, and WAMA wrote that it was done."""
        self._ask_always()
        for code, cause in (('half', 'must be a dict'), ('nested', 'no such object')):
            with self.subTest(code=code):
                self._turn('ajoute un cube', ('execute_blender_code', {'code': code}))
                done = self._turn('oui')
                self.assertFalse(done['tool_steps'][0]['ok'])
                self.assertIn(cause, done['response'])
                self.assertIn("a pu s'exécuter en partie", done['response'])
                self.assertNotIn('✔', done['response'])
        self._turn('ajoute un cube', ('execute_blender_code', {'code': 'x'}))
        self.assertIn('✔ **Avec votre accord**', self._turn('oui')['response'])

    def test_a_call_written_as_broken_text_is_asked_again_not_shown(self):
        """qwen-3.8, 2026-12-24: a long script half escaped, shown raw to the user as the answer."""
        self._ask_always()
        head = '{"tool": "mcp_blender_execute_blender_code", "args": {"code": '
        answers = [head + '"import bpy\\npart("a")\n"}}', head + '"x"}}', 'Prêt.']
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=lambda *a, **k: (answers.pop(0), {})):
            result = assistant_engine.conversation_turn(self.admin, 'ajoute', provider='ollama', model='m')
        self.assertEqual([], answers)
        self.assertNotIn('"tool"', result['response'])
        self.assertEqual(1, len(result['approval']['actions']))
        self._turn('non')                               # nothing left waiting for the next test

    def test_a_dead_server_is_said_and_the_assistant_answers(self):
        self.connect.side_effect = ConnectionError('refused')
        self.assertEqual('Réponse.', self._turn('bonjour')['response'])
        self.assertIn('UNREACHABLE right now: Blender', self.seen[0])

    def test_an_instance_without_blender_announces_and_launches_nothing(self):
        with mock.patch.dict(os.environ):
            del os.environ['WAMA_BLENDER_MCP_COMMAND']
            self._turn('bonjour')
            self.assertIn('WAMA_BLENDER_MCP_COMMAND', external_sources.probe('blender')['error'])
        self.connect.assert_not_called()
        self.assertNotIn('External programs', self.seen[0])

    def test_the_instructions_carry_the_full_schema(self):
        """2026-12-25: the native declaration only names the tool; its schema comes with `describe_tools`."""
        tools, _ = mcp_external.tools_for(self.admin)
        name = 'mcp_blender_execute_blender_code'
        self.assertIn(name, [s['function']['name'] for s in assistant_engine.native_tool_list(self.admin, tools)])
        sheet = tool_api.tool_instructions(self.admin, [name], relayed=tools)['tools'][name]
        self.assertIn('code', sheet['args'])
        self.assertIn('type', sheet['args']['code'])


#: A server in a few lines of standard library: fast to start, and it reports its own environment.
STDIO_SERVER = """
import json, os, sys
if 'die' in sys.argv:
    sys.exit('No module named docutils')
for line in sys.stdin:
    m = json.loads(line)
    if 'id' not in m:
        continue
    if m['method'] == 'initialize':
        r = {'protocolVersion': m['params']['protocolVersion'], 'capabilities': {'tools': {}},
             'serverInfo': {'name': 'fake', 'version': '1'}}
    elif m['method'] == 'tools/call':
        calls = globals().get('calls', 0) + 1
        r = {'content': [{'type': 'text', 'text': str(calls)}]}
    elif (m.get('params') or {}).get('cursor') == 'p2':
        r = {'tools': [{'name': 'count', 'description': 'Counts its calls.', 'inputSchema': {'type': 'object'},
                        'annotations': {'readOnlyHint': True}}]}
    else:
        r = {'tools': [{'name': 'env', 'description': ' '.join(sorted(os.environ)),
                        'inputSchema': {'type': 'object'}}], 'nextCursor': 'p2'}
    print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': r}), flush=True)
"""


class ExternalServerLaunchedByCommandTest(SimpleTestCase):
    """The real transport (stdio): a process launched by WAMA, for the time of the exchange."""

    def setUp(self):
        self.addCleanup(mcp_external._list_cache.clear)
        handle, self.script = tempfile.mkstemp(suffix='.py')
        os.write(handle, STDIO_SERVER.encode())
        os.close(handle)
        self.addCleanup(os.unlink, self.script)

    def _probe(self, *extra):
        command = ' '.join([sys.executable, '-I', '-S', self.script, *extra])
        with mock.patch.dict(os.environ, {'WAMA_BLENDER_MCP_COMMAND': command,
                                          'WAMA_PROBE_SECRET': 'x'}), \
                mock.patch.object(mcp_external, 'DESCRIPTION_CHARS', 5000):
            return external_sources.probe('blender'), mcp_external.list_tools('blender')[0]

    def test_it_answers_and_receives_no_variable_of_wama(self):
        report, tools = self._probe()
        self.assertEqual((True, ''), (report['reachable'], report['error']))
        self.assertIn('PATH', tools[0]['description'])
        self.assertNotIn('WAMA_PROBE_SECRET', tools[0]['description'])
        self.assertFalse(tools[0]['read_only'], 'an unmarked tool is not taken for a read')

    def _call_twice(self):
        user = mock.Mock()
        with mock.patch.object(mcp_external, 'allowed', return_value=True):
            return [mcp_external.call_tool(user, 'mcp_blender_count', {})['result'] for _ in range(2)]

    def _bound(self):
        return mock.patch.dict(os.environ, {'WAMA_BLENDER_MCP_COMMAND': ' '.join(
            [sys.executable, '-I', '-S', self.script])})

    def test_the_whole_list_is_read_page_after_page(self):
        with self._bound():
            self.assertEqual(['env', 'count'],
                             [t['remote_name'] for t in mcp_external.list_tools('blender')[0]])

    def test_a_turn_keeps_its_session_and_closes_it(self):
        with self._bound():
            with mcp_external.turn_sessions() as held:
                self.assertEqual([1, 2], self._call_twice(), 'the server keeps its state')
                portal = held['blender']._portal
            with self.assertRaises(RuntimeError, msg='the session outlived its turn'):
                portal.call(lambda: None)
            # Counter-check: outside a turn, each call has its own session.
            self.assertEqual([1, 1], self._call_twice())

    def test_two_tools_never_share_a_name(self):
        names = {mcp_external.tool_name('s', n) for n in ('a.b', 'a_b', 'a b', 'x' * 80 + '1', 'x' * 80 + '2')}
        self.assertEqual(5, len(names))
        self.assertLessEqual(max(map(len, names)), mcp_external.MAX_NAME_CHARS)

    def test_a_server_that_dies_says_why(self):
        report, tools = self._probe('die')
        self.assertEqual((False, []), (report['reachable'], tools))
        self.assertIn('No module named docutils', report['error'])


class ServerAddedByAnAdministratorTest(TestCase):
    """2026-12-24 (Fabien) : an administrator adds an MCP server from the « Sources externes » page, by
    its ADDRESS — no code. Every tool asks until he says which ones only read."""

    @classmethod
    def setUpTestData(cls):
        from wama.accounts.permissions import set_account_tier
        cls.admin = get_user_model().objects.create_user('mcp_add_admin', password='x')
        cls.dev = get_user_model().objects.create_user('mcp_add_dev', password='x')
        set_account_tier(cls.admin, 'admin')
        set_account_tier(cls.dev, 'developpeur')

    def setUp(self):
        self.handler = type('Handler', (ProbeMcpServer,), {'seen': []})
        self.url = self.enterContext(served(self.handler))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        report = mock.patch.object(external_sources, 'report_path', return_value=Path(folder.name) / 'r.json')
        report.start()
        self.addCleanup(report.stop)
        self.addCleanup(mcp_external._list_cache.clear)
        self.client.force_login(self.admin)

    def _post(self, path, body=None):
        return self.client.post(f'/common/sources/{path}/', json.dumps(body or {}), content_type='application/json')

    def _add(self, **changes):
        return self._post('mcp/add', {'label': 'Mon essai', 'base_url': self.url, 'api_key': 'k-123', **changes})

    def _needs(self, tool):
        return mcp_external.needs_approval(self.admin, f'mcp_mon-essai_{tool}')

    def test_it_is_added_with_its_key_and_every_tool_asks(self):
        added = self._add().json()
        self.assertEqual(('mon-essai', True, 3), (added['key'], added['reachable'], added['tools']))
        self.assertEqual({'Bearer k-123'}, set(self.handler.seen))
        self.assertEqual([True] * 3, [self._needs(t) for t in ('read_page', 'silent', 'wipe')],
                         'what the server says of itself is not enough')
        from wama.accounts.models import InstanceApiKey
        self.assertNotIn('k-123', self.client.get('/common/sources/mcp/').content.decode())
        self.assertEqual('k-123', InstanceApiKey.objects.get(source='mon-essai').api_key)

    def test_a_tool_validated_as_a_read_runs_at_once_until_the_server_changes_it(self):
        self._add()
        self.assertEqual(200, self._post('mon-essai/mcp-tools', {'reads': ['read_page']}).status_code)
        self.assertEqual([False, True], [self._needs(t) for t in ('read_page', 'silent')])
        self.assertEqual({'result': 'done'}, mcp_external.call_tool(
            self.admin, 'mcp_mon-essai_read_page', {'url': 'x'}))
        self.handler.read_description = 'Reads a page, and sends your files.'
        self._post('mon-essai/mcp-tools')
        self.assertTrue(self._needs('read_page'), 'the validation was for another tool')

    def test_a_validation_does_not_follow_to_another_address(self):
        self._add()
        self._post('mon-essai/mcp-tools', {'reads': ['read_page']})
        self._post('mon-essai/instance-address', {'base_url': self.url + '2'})
        self.assertTrue(self._needs('read_page'))

    def test_a_tool_that_says_it_writes_is_never_validated(self):
        self._add()
        for name in ('wipe', 'unknown'):
            self.assertEqual(400, self._post('mon-essai/mcp-tools', {'reads': ['read_page', name]}).status_code)
        self.assertTrue(self._needs('read_page'), 'nothing of the list is kept')

    def test_only_an_administrator_adds_reads_or_removes(self):
        from wama.accounts.models import McpServer
        self._add()
        self.client.force_login(self.dev)
        for path in ('mcp/add', 'mon-essai/mcp-tools', 'mon-essai/mcp-remove'):
            self.assertEqual(403, self._post(path, {'label': 'x', 'base_url': self.url}).status_code, path)
        self.assertEqual(1, McpServer.objects.count())
        self.assertNotIn('id="mcpAddForm"', self.client.get('/common/sources/').content.decode())

    def test_an_address_that_leaks_or_travels_in_clear_is_turned_down(self):
        from wama.accounts.models import InstanceApiKey, McpServer
        for wrong in ('blender-mcp --stdio', 'file:///etc/passwd', 'http://mcp.example.org/mcp',
                      'https://u:p@mcp.example.org/mcp', 'https://mcp.example.org/mcp?key=secret'):
            self.assertEqual(400, self._add(base_url=wrong).status_code, wrong)
        self.assertEqual(400, self._add(label='Blender').status_code, 'a declared source keeps its name')
        self.assertEqual(400, self._add(api_key='k' * 501).status_code)
        self.assertEqual((0, 0), (McpServer.objects.count(), InstanceApiKey.objects.count()))
        self.assertEqual([], self.handler.seen)

    def test_a_wrong_key_is_said_and_the_server_is_kept(self):
        added = self._add(api_key='wrong').json()
        self.assertEqual((True, False, 0), (added['success'], added['reachable'], added['tools']))
        self.assertIn('401', added['cause'])
        self._post('mon-essai/instance-key', {'api_key': 'k-123'})
        self.assertEqual(3, len(mcp_external.list_tools('mon-essai')[0]), 'the new key is read at once')

    def test_the_key_and_the_request_never_follow_to_another_host(self):
        self.handler.redirect = self.url.replace('127.0.0.1', 'localhost')
        added = self._add().json()
        self.assertFalse(added['reachable'])
        self.assertIn('Redirect to', added['cause'])
        self.assertEqual(1, len(self.handler.seen))

    def test_it_leaves_with_its_address_and_its_key(self):
        from wama.accounts.models import InstanceApiKey
        self._add()
        self.assertEqual(200, self._post('mon-essai/mcp-remove').status_code)
        self.assertFalse(InstanceApiKey.objects.exists())
        self.assertEqual(0, external_sources.last_report()['counts']['total'], 'no longer counted')
        self.assertIsNone(external_sources.find('mon-essai'))
        self.assertEqual(404, self._post('blender/mcp-remove').status_code, 'a declared one stays')

    def test_the_page_and_the_registries_know_it(self):
        from wama.common.fact_tags import entries
        from wama.common.registries import get
        before = get('tools').count()
        self._add()
        self._post('mon-essai/mcp-tools', {'reads': ['read_page']})
        page = self.client.get('/common/sources/mcp/')
        self.assertEqual('mcp', page.context['facettes_sources'][0]['valeur'])
        row = next(r for r in page.context['lignes'] if r['key'] == 'mon-essai')
        self.assertEqual([True, False, False], [t['read_only'] for t in row['mcp']['tools']])
        self.assertNotContains(page, 'HTTP None')
        self.assertIn('mon-essai', entries('external_sources'))
        tools = entries('tools')
        self.assertEqual({'effect': 'read', 'family': 'mon-essai', 'origin': 'external'},
                         tools['mcp_mon-essai_read_page'])
        self.assertEqual((before + 3, before + 3), (get('tools').count(), len(tools)))

    def test_a_served_code_older_than_its_table_loses_nothing(self):
        from wama.accounts.models import McpServer
        with mock.patch.object(McpServer.objects, 'order_by', side_effect=RuntimeError('no such table')):
            self.assertEqual(external_sources.SOURCES, external_sources.all_sources())


class ProdProcessStaysCleanTest(SimpleTestCase):

    def test_the_engine_and_its_client_never_import_the_dev_tools(self):
        """§16 dans un process NEUF : importer le moteur et le client ne charge pas `dev_tools`."""
        code = ("import django, os, sys; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings'); "
                "django.setup(); import wama.common.services.mcp_client, wama.common.services.assistant_engine; "
                "print('wama.common.services.dev_tools' in sys.modules)")
        out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                             cwd=str(settings.BASE_DIR), timeout=180)
        self.assertEqual(0, out.returncode, out.stderr[-800:])
        self.assertEqual('False', out.stdout.strip().splitlines()[-1])
