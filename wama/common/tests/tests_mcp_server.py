"""
Serveur MCP (2026-09-15) — l'adaptateur mince au-dessus de `tool_api`.

⚠ CE QUE CES GARDES PROTÈGENT : l'uniformité. MCP n'a de valeur que si un client y voit
EXACTEMENT ce que voient l'assistant et l'API — mêmes outils, mêmes droits, même porte. Les deux
dérives possibles ne lèvent aucune exception :
  1. une seconde porte (validation ou gating recopiés ici) qui finirait par dire autre chose
     qu'`execute_tool` ;
  2. un schéma d'arguments plus strict que la porte, qui ferait refuser côté client ce que WAMA
     accepte.
Les appels passent par le VRAI protocole (session client ↔ serveur en mémoire du SDK), pas par
les fonctions internes : c'est le contrat vu du client qui est gardé.
"""
import json
from types import SimpleNamespace
from unittest import mock

import anyio
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama.common.services import mcp_server
from wama.tool_api import TOOL_REGISTRY, tool_input_schema


async def _inline(fn):
    """Exécution en ligne : les requêtes restent dans la transaction du test."""
    return fn()


def _inline_orm(test):
    """Remplace le passage par un thread (`_run_sync`) par une exécution en ligne, pour la durée
    du test.

    ⚠ En ligne, l'ORM tourne DANS la boucle asyncio — ce que Django refuse
    (`SynchronousOnlyOperation`). On l'autorise ICI SEULEMENT : c'est la seule façon de rester
    sur la connexion, donc dans la transaction, du test. En production, `_run_sync` passe par un
    thread et la question ne se pose pas.
    """
    import os
    for patcher in (mock.patch.object(mcp_server, '_run_sync', _inline),
                    mock.patch.dict(os.environ, {'DJANGO_ALLOW_ASYNC_UNSAFE': 'true'})):
        patcher.start()
        test.addCleanup(patcher.stop)


class SchemaArgumentsTest(SimpleTestCase):

    def test_chaque_outil_a_un_schema_objet_serialisable(self):
        for name in TOOL_REGISTRY:
            with self.subTest(outil=name):
                schema = tool_input_schema(name)
                self.assertEqual('object', schema['type'])
                self.assertIsInstance(schema['properties'], dict)
                json.dumps(schema)

    def test_user_n_est_jamais_un_argument(self):
        """L'identité vient du jeton de la session — un argument `user` serait une usurpation."""
        for name in TOOL_REGISTRY:
            with self.subTest(outil=name):
                self.assertNotIn('user', tool_input_schema(name)['properties'])

    def test_requis_et_types_viennent_de_la_signature(self):
        schema = tool_input_schema('memory_recall')
        self.assertEqual(['query'], schema.get('required'))
        self.assertEqual('integer', schema['properties']['k']['type'])
        self.assertEqual('boolean', schema['properties']['include_rag']['type'])
        self.assertEqual(5, schema['properties']['k']['default'])

    def test_un_enum_n_est_jamais_plus_strict_que_la_porte(self):
        """Chaque valeur annoncée doit être acceptée par `invalid_choice_values` — et la garde
        doit porter sur au moins un enum réel, sinon elle passe à vide. Le schéma lu est CELUI de
        la porte (`tool_param_schema` : l'app de l'outil, ou ce qu'il déclare — 2026-11-18, la
        programmation), jamais une seconde résolution par l'app."""
        from wama.common.utils.param_schema import choice_values
        from wama.tool_api import tool_param_schema
        vus = 0
        for name in TOOL_REGISTRY:
            index = {p['name']: p for p in tool_param_schema(name)}
            for arg, prop in tool_input_schema(name)['properties'].items():
                if 'enum' in prop:
                    vus += 1
                    with self.subTest(outil=name, argument=arg):
                        self.assertTrue(set(prop['enum']) <= set(choice_values(index.get(arg))))
        self.assertGreater(vus, 0, "aucun enum mesuré : la garde tournerait à vide")

    def test_a_span_setting_announces_an_object_and_says_its_shape(self):
        """2026-11-28 (the `interval` type, a span between two bounds) : whatever the tool, an
        argument of that type is announced as an OBJECT and its line says the shape of the value —
        without it a model guesses ; the inversion is named only where the setting declares it."""
        from wama.tool_api import tool_param_schema
        seen = 0
        for name in TOOL_REGISTRY:
            spans = [p for p in tool_param_schema(name) if p.get('type') == 'interval']
            if not spans:
                continue
            properties = tool_input_schema(name)['properties']
            # Only the tools that ANNOUNCE the setting (the creator of the app's card) : a tool
            # of the same app with its own arguments has the schema, not the argument.
            for p in (p for p in spans if p['name'] in properties):
                seen += 1
                with self.subTest(tool=name, argument=p['name']):
                    prop = properties[p['name']]
                    self.assertEqual('object', prop.get('type'))
                    self.assertIn('{"low": n, "high": n}', prop['description'])
                    self.assertEqual(bool(p.get('invertible')), '"outside"' in prop['description'])
                    # …and the image it is judged on, where the setting says so (2026-12-05).
                    self.assertEqual(bool(p.get('on_image')), '"time"' in prop['description'])
        self.assertGreater(seen, 0, 'no span setting measured : the guard would run empty')

    def test_a_setting_that_keeps_several_values_announces_the_list_and_what_it_does(self):
        """2026-12-29 : « compare Whisper and Canary on this file » needs a LIST in the model setting,
        which the gate took since 2026-12-21 and no announcement said (`backend` : a string). Whatever
        the tool : one value, or a list of the same type and choices ; and only for such a setting."""
        from wama.tool_api import tool_param_schema
        seen, plain = 0, 0
        for name in TOOL_REGISTRY:
            properties = tool_input_schema(name)['properties']
            for p in (p for p in tool_param_schema(name) if p['name'] in properties):
                prop = properties[p['name']]
                with self.subTest(tool=name, argument=p['name']):
                    said = 'PLUSIEURS valeurs' in prop['description']
                    self.assertEqual(bool(p.get('several')), said)
                    if not said:
                        plain += 1
                        continue
                    seen += 1
                    one, many = prop['anyOf']
                    self.assertEqual(('array', one), (many['type'], many['items']))
                    self.assertNotIn('type', prop)
                    self.assertEqual(p.get('options_source') == 'catalog', '["auto"]' in prop['description'])
        self.assertGreater(min(seen, plain), 0, 'the guard would run empty')

    def test_a_quick_quality_slider_says_its_named_positions(self):
        """2026-12-15 : the converter's tool took « web / balanced / max » ; the tool derived from
        the card takes the slider POSITION — whatever the tool, a slider argument names the
        positions of the common scale (`QUALITY_PRESETS`), never a number for a model to guess."""
        from wama.model_manager.services.model_selector import QUALITY_PRESETS
        from wama.tool_api import tool_param_schema
        seen = 0
        for name in TOOL_REGISTRY:
            properties = tool_input_schema(name)['properties']
            for p in tool_param_schema(name):
                if p.get('type') != 'intent' or p['name'] not in properties:
                    continue
                seen += 1
                with self.subTest(tool=name, argument=p['name']):
                    for _key, label, position in QUALITY_PRESETS:
                        self.assertIn(f'{label} {position}', properties[p['name']]['description'])
        self.assertGreater(seen, 0, 'no slider measured : the guard would run empty')

    def test_a_setting_that_acts_only_under_another_says_so(self):
        """2026-12-02 (`qualify_depth` set alone through the assistant was ignored without a word) :
        whatever the tool, an argument shown only when another setting has a value (`show_if`)
        says on its line which one — on screen it is hidden, to a model it is told. Every form of
        the condition grammar the apps use (2026-12-02 : only `equals` was said at first)."""
        from wama.common.utils.param_schema import condition_fields
        from wama.tool_api import tool_param_schema
        forms = set()
        for name in TOOL_REGISTRY:
            properties = tool_input_schema(name)['properties']
            for p in tool_param_schema(name):
                cond = p.get('show_if')
                if set(condition_fields(cond)) <= {p['name']} or p['name'] not in properties:
                    continue
                forms.add('name' if isinstance(cond, str) else
                          next((k for k in ('any', 'all', 'not', 'in', 'equals', 'not_equals') if k in cond), 'name'))
                with self.subTest(tool=name, argument=p['name']):
                    _, _, said = properties[p['name']]['description'].partition("n'agit que si ")
                    self.assertTrue(said, 'the condition is not said')
                    for field in condition_fields(cond):
                        self.assertIn(field, said)
        self.assertGreater(len(forms), 1, f'too few forms measured : {forms}')

    def test_the_union_of_schemas_opens_a_setting_open_in_any_domain_whatever_the_order(self):
        """The rule itself, on declared schemas : the counter-proof of the catalogue test stayed
        green — in the enhancer the OPEN domain comes first, so a union keeping the first
        `choices` passed. Both orders, and the help that names each domain's values."""
        from wama.common.utils.param_schema import choice_values, schema_union
        closed = {'name': 'fmt', 'type': 'select', 'choices': [['mp3', 'MP3']]}
        grouped = {'name': 'fmt', 'type': 'select', 'option_groups': [['Image', [['png', 'PNG']]]]}
        for pair in (('Audio', [closed]), ('Image', [grouped])), (('Image', [grouped]), ('Audio', [closed])):
            with self.subTest(order=[label for label, _ in pair]):
                union = schema_union(pair)[0]
                self.assertEqual([], choice_values(union))
                self.assertIn('Audio : mp3', union['help'])
                self.assertIn('Image : png', union['help'])
        both = schema_union([('A', [closed]), ('B', [dict(closed, choices=[['wav', 'WAV']])])])[0]
        self.assertEqual(['mp3', 'wav'], choice_values(both))

    def test_a_creator_of_several_domains_is_never_stricter_than_any_of_them(self):
        """The app's one creator announces the UNION of its domains' schemas (2026-11-25,
        `param_schema.schema_union`) : every value one domain offers passes the announced gate —
        `png` for an image, `flac` for a sound. The exact gate is the receiving domain's.
        Read on the domains the creator SERVES (`tool_api.creator_domains`, 2026-12-24) : a domain
        the call NAMES counts — `mp4` for the video of the imager was refused at the gate, its
        creator being announced on the image schema alone."""
        from wama.common.utils.app_modes import domain_schema
        from wama.common.utils.param_schema import choice_values
        from wama.tool_api import app_id_for_tool, creator_domains, tool_param_schema, tool_role
        seen = 0
        for name in TOOL_REGISTRY:
            app = app_id_for_tool(name)
            if tool_role(name) != 'add' or not app or len(creator_domains(name, app)) < 2:
                continue
            announced = {p['name']: p for p in tool_param_schema(name)}
            versions = {}
            for domain in creator_domains(name, app):
                for p in domain_schema(app, domain):
                    entry = p if isinstance(p, dict) else p.to_dict()
                    versions.setdefault(entry['name'], []).append(set(choice_values(entry)))
            for setting, offered in versions.items():
                gate = set(choice_values(announced[setting]))
                with self.subTest(tool=name, setting=setting):
                    if not all(offered):
                        # Open in one domain (no `choices`) : the union is open too.
                        self.assertEqual(set(), gate)
                    else:
                        self.assertLessEqual(set().union(*offered), gate)
                seen += sum(bool(o) for o in offered)
        self.assertGreater(seen, 0, 'no domain choice measured : the guard would run empty')


class OneRuleForCatalogueSelectsTest(TestCase):
    """2026-10-07 (Fabien: « une route unique ») — `options_domain` is gone. A select drawn from
    the CATALOGUE has no `choices`: the door has nothing to refuse and the tool announces nothing
    (the assistant uses `list_ai_models`); a select with a STATIC list keeps being guarded. Its
    options are read server-side by ONE brick, `catalog_options` (panel pre-render, studio node,
    creation check), the same reading as the browser's options endpoint."""

    CATALOG = {'name': 'model', 'type': 'select', 'options_source': 'catalog',
               'options_query': {'task': 'upscale'}, 'options_auto': True}
    STATIC = {'name': 'engine', 'type': 'select', 'choices': [('a', 'A'), ('b', 'B')]}

    def test_a_catalog_select_neither_announces_nor_rejects(self):
        from wama.common.utils.param_schema import choice_values, invalid_choice_values
        self.assertEqual([], choice_values(self.CATALOG))
        self.assertEqual({}, invalid_choice_values([self.CATALOG], {'model': 'any:key'}))

    def test_a_static_list_is_still_guarded(self):
        from wama.common.utils.param_schema import invalid_choice_values
        self.assertIn('engine', invalid_choice_values([self.STATIC], {'engine': 'z'}))

    def test_catalog_options_reads_the_declared_domain_with_auto_first(self):
        from wama.common.utils.param_schema import catalog_options
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='enhancer:Up4', name='Up4', model_type='upscaling',
                               source='enhancer', is_downloaded=True,
                               capabilities={'task': 'upscale', 'scale': 4})
        AIModel.objects.create(model_key='enhancer:Voice', name='Voice', model_type='speech',
                               source='enhancer', is_downloaded=True,
                               capabilities={'task': 'audio-enhance'})
        values = [v for v, _ in catalog_options(self.CATALOG)]
        self.assertEqual(['auto', 'enhancer:Up4'], values)
        self.assertEqual([], catalog_options(self.STATIC), 'not a catalogue select')

    def test_no_param_of_any_app_has_a_door_domain_anymore(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import declared_param_schemas, schema_for_app
        for app in APP_CATALOG:
            declared = declared_param_schemas(app)
            fields = ([p for s in declared['schemas'].values() for p in (s or [])]
                      if declared and declared.get('schemas') else (schema_for_app(app) or []))
            for p in fields:
                with self.subTest(app=app, param=p.get('name')):
                    self.assertFalse(p.get('options_domain'))


class ProtocoleTest(TestCase):
    """Le contrat vu du CLIENT : session MCP réelle, en mémoire."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('mcp_protocole', password='x')
        _inline_orm(self)

    def _with_session(self, action):
        async def main():
            from mcp.shared.memory import create_connected_server_and_client_session
            server = mcp_server.build_server(fixed_user=self.user)
            async with create_connected_server_and_client_session(server) as session:
                return await action(session)
        return anyio.run(main)

    def test_la_liste_est_le_registre_filtre_par_les_droits(self):
        async def names(session):
            return sorted(t.name for t in (await session.list_tools()).tools)
        # La lecture UNIQUE de ce qu'on annonce (`accessible_tools`, 2026-11-18) — la liste du
        # serveur, celle de l'API v1 et celle du tour de l'assistant.
        with mock.patch('wama.accounts.permissions.accessible_tools',
                        side_effect=lambda user, names: [n for n in names if n != 'list_registries']):
            vus = self._with_session(names)
        self.assertEqual(sorted(n for n in TOOL_REGISTRY if n != 'list_registries'), vus)

    def test_un_appel_passe_par_execute_tool_avec_le_compte_de_la_session(self):
        with mock.patch('wama.tool_api.execute_tool', return_value={'ok': 1}) as porte:
            result = self._with_session(
                lambda session: session.call_tool('memory_recall', {'query': 'x', 'k': '3'}))
        # `'3'` arrive TEL QUEL à la porte : la validation du SDK ne l'a pas refusé. Et comme
        # appel de MODÈLE (`model_call`, 2026-10-30) : un argument inconnu y est refusé pour une
        # écriture, dit pour une lecture.
        porte.assert_called_once_with('memory_recall', {'query': 'x', 'k': '3'}, self.user,
                                      model_call=True)
        self.assertFalse(result.isError)
        self.assertEqual({'ok': 1}, result.structuredContent)

    def test_une_erreur_de_la_porte_est_rendue_en_isError(self):
        with mock.patch('wama.tool_api.execute_tool',
                        return_value={'error': 'forbidden', 'detail': 'non'}):
            result = self._with_session(lambda session: session.call_tool('list_registries', {}))
        self.assertTrue(result.isError)
        self.assertIn('forbidden', result.content[0].text)


class IdentiteTest(TestCase):

    def setUp(self):
        from rest_framework.authtoken.models import Token
        self.user = get_user_model().objects.create_user('mcp_identite', password='x')
        self.key = Token.objects.create(user=self.user).key
        _inline_orm(self)

    def test_un_jeton_valide_rend_son_compte(self):
        self.assertEqual(self.user, mcp_server.user_for_token(self.key))

    def test_un_jeton_inconnu_ou_vide_ne_rend_rien(self):
        self.assertIsNone(mcp_server.user_for_token('inconnu'))
        self.assertIsNone(mcp_server.user_for_token(''))

    def test_un_compte_desactive_n_ouvre_pas_de_session(self):
        self.user.is_active = False
        self.user.save()
        self.assertIsNone(mcp_server.user_for_token(self.key))

    def test_le_verificateur_porte_le_compte_dans_le_sujet(self):
        """Contrat du vérificateur : compte → `AccessToken` qui le porte.

        ⚠ La recherche du compte est DOUBLÉE ici : sous `anyio.run`, Django ouvre une connexion
        propre au contexte asynchrone, qui ne voit pas la transaction non commitée du test (le
        jeton y serait introuvable). La recherche elle-même est gardée par les tests synchrones
        ci-dessus."""
        with mock.patch.object(mcp_server, 'user_for_token', return_value=self.user):
            token = anyio.run(mcp_server.WamaTokenVerifier().verify_token, self.key)
        self.assertEqual(str(self.user.pk), token.subject)
        self.assertEqual([mcp_server.SCOPE], token.scopes)

    def test_le_verificateur_refuse_un_jeton_sans_compte(self):
        with mock.patch.object(mcp_server, 'user_for_token', return_value=None):
            self.assertIsNone(anyio.run(mcp_server.WamaTokenVerifier().verify_token, 'x'))


class TransportHttpTest(SimpleTestCase):
    """L'authentification est posée DEVANT le transport : sans jeton, rien n'est servi."""

    _INIT = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
             'params': {'protocolVersion': '2025-06-18', 'capabilities': {},
                        'clientInfo': {'name': 'test', 'version': '0'}}}

    def setUp(self):
        # L'adresse vient du REGISTRE (`wama_mcp`) — jamais recopiée ici (garde d'external_sources).
        self.host, self.port = mcp_server.http_address()
        self._HEADERS = {'Host': f'{self.host}:{self.port}',
                         'Accept': 'application/json, text/event-stream',
                         'Content-Type': 'application/json'}

    def _client(self):
        from starlette.testclient import TestClient
        return TestClient(mcp_server.build_http_app(self.host, self.port),
                          base_url=f'http://{self.host}:{self.port}')

    def test_sans_jeton_la_requete_est_refusee(self):
        with self._client() as client:
            r = client.post(mcp_server.MCP_PATH, json=self._INIT, headers=self._HEADERS)
        self.assertEqual(401, r.status_code)

    def test_avec_un_jeton_valide_la_session_s_ouvre(self):
        compte = SimpleNamespace(pk=7, is_active=True)
        with mock.patch.object(mcp_server, 'user_for_token', return_value=compte), \
                mock.patch.object(mcp_server, '_user_by_pk', return_value=compte):
            with self._client() as client:
                r = client.post(mcp_server.MCP_PATH, json=self._INIT,
                                headers=dict(self._HEADERS, Authorization='Bearer valide'))
        self.assertEqual(200, r.status_code)

    def test_the_turn_of_the_assistant_travels_with_each_request(self):
        """L'accord de l'utilisateur (`pending_actions.gate`) tient à cet en-tête, posé par
        `claude_code.wama_mcp_config` : lu à travers une VRAIE requête, et absent pour un client
        extérieur."""
        from wama.common.services.pending_actions import TURN_HEADER
        account = SimpleNamespace(pk=7, is_active=True)
        seen = []

        def call(user, name, arguments, turn=None):
            seen.append((name, turn))
            return {'ok': 1}
        with mock.patch.object(mcp_server, 'user_for_token', return_value=account),                 mock.patch.object(mcp_server, '_user_by_pk', return_value=account),                 mock.patch.object(mcp_server, 'call', side_effect=call):
            with self._client() as client:
                headers = dict(self._HEADERS, Authorization='Bearer valide')
                opened = client.post(mcp_server.MCP_PATH, json=self._INIT, headers=headers)
                if opened.headers.get('mcp-session-id'):
                    headers['mcp-session-id'] = opened.headers['mcp-session-id']
                client.post(mcp_server.MCP_PATH, headers=headers,
                            json={'jsonrpc': '2.0', 'method': 'notifications/initialized'})
                for extra in ({TURN_HEADER: 'tour42'}, {}):
                    client.post(mcp_server.MCP_PATH, headers=dict(headers, **extra),
                                json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                                      'params': {'name': 'list_registries', 'arguments': {}}})
        self.assertEqual([('list_registries', 'tour42'), ('list_registries', None)], seen)

    def test_un_hote_etranger_est_refuse_meme_avec_un_jeton(self):
        """DNS rebinding : la protection du SDK est désactivée par défaut, activée ici."""
        compte = SimpleNamespace(pk=7, is_active=True)
        with mock.patch.object(mcp_server, 'user_for_token', return_value=compte):
            with self._client() as client:
                r = client.post(mcp_server.MCP_PATH, json=self._INIT,
                                headers=dict(self._HEADERS, Host=f'evil.example:{self.port}',
                                             Authorization='Bearer valide'))
        self.assertNotEqual(200, r.status_code)
