"""Les PORTS d'un nœud du Studio arrivent à l'app — ou le disent (2026-09-30).

Constat de Fabien : « le studio utilise les apps en tant que card ; si l'app déclare ses capacités,
le studio en hérite, c'est tout ». Mesuré le même jour : le nœud affichait tous les ports de l'app,
mais le runner n'en transmettait qu'un — un lien sur la voix de référence, la mélodie, l'image…
était IGNORÉ sans un mot. Convention désormais : un port arrive dans l'argument du MÊME NOM de
l'outil `add_to_<app>` (`generic_runner.port_arguments`).

La liste de ce qui reste à porter (`generic_runner.UNWIRED_PORTS_BUDGET`, qui ne peut que
DESCENDRE) se mesure sur le catalogue RÉEL — les ports dérivent des modèles, que la base de test n'a
pas : c'est le geste nocturne `studio.node_ports_wired`. Ici : le MÉCANISME, et le pilote.
"""
from unittest.mock import patch

from django.test import TestCase

from wama.studio.services import generic_runner


class OneNodePerDomainTest(TestCase):
    """An app of SEVERAL domains has one node PER DOMAIN (decision of 2026-11-14, `ROUTE §10.6 4.5`,
    step ⑦) — named as the domain is named everywhere (`app_modes.domain_names`). Generic : read on
    the registry and on the declarations, no app named. Until then the node of such an app was the
    node of its FIRST domain : the audio of the enhancer, the video of the imager and the documents
    of the anonymizer could not be reached from a pipeline."""

    def _apps_of_several_domains(self):
        from wama.common.utils.app_modes import domain_names
        found = [app for app in generic_runner.GENERIC_APPS if len(domain_names(app)) > 1]
        self.assertGreater(len(found), 2, 'non-vacuity : apps of several domains are in the registry')
        return found

    def test_the_nodes_are_the_domain_names_and_the_whole_app_is_not_one(self):
        from wama.common.utils.app_modes import domain_names
        from wama.studio.services.node_params import node_schema
        from wama.studio.services.runners import runner_for
        keys = generic_runner.node_keys()
        for app in generic_runner.GENERIC_APPS:
            with self.subTest(app=app):
                self.assertEqual(domain_names(app), [k for k in keys if generic_runner.node_app(k) == app])
                for key in domain_names(app):
                    self.assertIsNotNone(runner_for(key), f'{key} : a node the Studio runs')
                    self.assertIsNotNone(node_schema(key), f'{key} : a node with its settings')
        for app in self._apps_of_several_domains():
            with self.subTest(whole=app):
                self.assertIsNone(runner_for(app), 'the whole app is not a node : one name per thing')
                self.assertIsNone(node_schema(app))

    def test_a_domain_node_reads_the_domain_and_nothing_of_the_app_is_lost(self):
        """Ports and output are those of the DOMAIN (its settings : `CatalogueSelectsReachTheNodeTest`) —
        a file port keeps only the natures the domain accepts — ; together, the domain nodes carry
        every port and every output nature of the app (nothing became unreachable)."""
        from wama.common.app_registry import (file_natures, is_text_port, node_ports, normalize_types,
                                              studio_node_ports)
        from wama.common.utils.app_modes import domain_names, get_domain
        told_apart = 0
        for app in self._apps_of_several_domains():
            whole = studio_node_ports(app)
            ports_seen, natures_seen, shapes = set(), set(), set()
            for key in domain_names(app):
                domain = generic_runner.node_domain(key)
                ports = node_ports(key)
                ids = [p['id'] for p in ports['inputs']]
                with self.subTest(node=key):
                    self.assertEqual(app, generic_runner.node_app(key))
                    self.assertEqual(key, generic_runner.node_key(app, domain), 'read back from an element')
                    self.assertLessEqual(set(ids), {p['id'] for p in whole['inputs']})
                    self.assertTrue(set(ports['output']['types']) <= set(whole['output']['types']))
                    self.assertTrue(ports['output']['types'], 'a node with no output feeds nothing')
                    conf = generic_runner.node_conf(key)
                    self.assertTrue(conf.get('input_kinds') or conf.get('primary_input'),
                                    'the node has a principal entry, derived from ITS ports')
                    accepted = set(normalize_types([a for a in get_domain(app, domain).get('accepts') or ()
                                                    if a != 'prompt']))
                    for port in ports['inputs'] if accepted else ():
                        taken = file_natures(port) if is_text_port(port) else port.get('types') or ()
                        self.assertLessEqual(set(taken), accepted,
                                             f"{port['id']} : a nature the domain does not accept")
                ports_seen |= set(ids)
                natures_seen |= set(ports['output']['types'])
                shapes.add((tuple((p['id'], tuple(p.get('types') or ())) for p in ports['inputs']),
                            tuple(ports['output']['types'])))
            with self.subTest(app=app):
                self.assertEqual({p['id'] for p in whole['inputs']}, ports_seen)
                self.assertEqual(set(whole['output']['types']), natures_seen)
            told_apart += len(shapes) > 1
        self.assertGreater(told_apart, 1, 'non-vacuity : apps whose domain nodes differ')

    def test_the_tool_is_the_app_one_and_takes_the_domain(self):
        """One tool per app (D1 of 2026-12-14) : the domain node calls it with ITS domain, for the
        creation and — when the start tool takes it — for the start."""
        from wama.tool_api import tool_arg_names
        measured = 0
        for app in self._apps_of_several_domains():
            for key in (k for k in generic_runner.node_keys() if generic_runner.node_app(k) == app):
                domain = generic_runner.node_domain(key)
                entry = ({'prompt': 'wama'} if generic_runner.node_conf(key).get('primary_input') == 'prompt'
                         else {generic_runner.node_conf(key)['input_kinds'][0]: 'users/1/witness.bin'})
                runner = generic_runner.build_generic_runner(key)
                with self.subTest(node=key), \
                        patch('wama.tool_api.execute_tool', return_value={'item_id': 7}) as call:
                    runner['create'](None, entry, {})
                    tool, args = call.call_args[0][0], call.call_args[0][1]
                    self.assertEqual(f'add_to_{app}', tool)
                    if 'domain' in tool_arg_names(tool):
                        self.assertEqual(domain, args.get('domain'))
                        measured += 1
                    runner['start'](None, 7)
                    tool, args = call.call_args[0][0], call.call_args[0][1]
                    self.assertEqual(f'start_{app}', tool)
                    self.assertEqual(domain if 'domain' in tool_arg_names(tool) else None,
                                     args.get('domain'))
        self.assertGreater(measured, 3, 'non-vacuity : creators that take the domain')


class NodePortsReachTheAppTest(TestCase):

    #: A budget line, for the guards below : the real budget is EMPTY since 2026-11-26 (every tool is
    #: derived from its card, one argument per port), the rule it holds is still measured.
    LINE = {'imager': ['work_image']}

    def test_the_real_budget_is_empty(self):
        """Measured on the REAL catalogue by the nightly gesture `studio.node_ports_wired` : the
        test base has no models, its node ports are not the tool's (drawn from the catalogue)."""
        self.assertEqual({}, generic_runner.UNWIRED_PORTS_BUDGET)

    def test_the_budget_report_catches_growth_and_forgotten_lines(self):
        with patch.dict(generic_runner.UNWIRED_PORTS_BUDGET, self.LINE):
            budget = generic_runner.UNWIRED_PORTS_BUDGET
            # The measure is taken per NODE (one per domain, 2026-12-24) ; the budget is held per
            # APP — a port the tool does not read is unread for the tool of the app.
            owner = generic_runner.node_app
            exact = lambda key: list(budget.get(owner(key), []))
            self.assertTrue(generic_runner.unwired_ports_report(exact)[0])
            grown = lambda key: exact(key) + (['new_port'] if key == 'synthesizer' else [])
            ok, detail = generic_runner.unwired_ports_report(grown)
            self.assertFalse(ok)
            self.assertIn('new_port', detail)
            solved = lambda key: [] if owner(key) == 'imager' else exact(key)
            ok, detail = generic_runner.unwired_ports_report(solved)
        self.assertFalse(ok)
        self.assertIn('retirer du budget', detail)

    def test_a_twin_is_judged_on_its_source_line(self):
        """A twin settles with its source's line — never a budget line of its own (red every night
        from 2026-10-30)."""
        registry = [{'label': 'imager_01', 'generated_from': 'imager'}]
        apps = {**generic_runner.GENERIC_APPS, 'imager_01': generic_runner.GENERIC_APPS['imager']}
        budget = self.LINE
        owner = generic_runner.node_app
        inherited = lambda key: list(budget.get('imager' if owner(key) == 'imager_01' else owner(key), []))
        with patch.dict(generic_runner.GENERIC_APPS, apps), \
                patch.dict(generic_runner.UNWIRED_PORTS_BUDGET, self.LINE), \
                patch('wama.common.sandbox.load_registry', return_value=registry):
            self.assertTrue(generic_runner.unwired_ports_report(inherited)[0])
            beyond = lambda key: inherited(key) + (['new_port'] if owner(key) == 'imager_01' else [])
            ok, detail = generic_runner.unwired_ports_report(beyond)
        self.assertFalse(ok)
        self.assertIn('imager_01', detail)

    def test_the_budget_only_names_real_port_tokens(self):
        from wama.common.utils.app_modes import INPUT_TYPES
        for app, ports in generic_runner.UNWIRED_PORTS_BUDGET.items():
            self.assertIn(app, generic_runner.GENERIC_APPS)
            for port in ports:
                self.assertIn(port, INPUT_TYPES, f'{app}.{port} : jeton de port inconnu')

    def test_the_synthesizer_node_is_fully_wired(self):
        """The text to say is a CONTENT (`work_text`, 2026-11-26) : it is the node's principal text
        entry — typed or given as a document —, and a link saved on `prompt` stays read."""
        from wama.common.app_registry import principal_text_port, studio_node_ports
        self.assertEqual([], generic_runner.unwired_ports('synthesizer'))
        text = principal_text_port((studio_node_ports('synthesizer') or {}).get('inputs') or [])
        self.assertEqual({'prompt', text}, generic_runner.primary_ports('synthesizer'))

    def test_every_link_reaches_the_synthesizer_tool_by_port_name(self):
        """A document linked to the text port arrives in the tool's text argument (the tool tells a
        path from a text) — under the port's name, or under the OLD name of a renamed port
        (`port_fields` `aliases` : none is declared since 2026-11-28, the rule is judged on one
        posed here — a graph saved before a rename keeps reaching the port)."""
        from wama.common.app_registry import principal_text_port, studio_node_ports
        from wama.common.utils import port_fields
        from wama.common.utils.detail_registry import DetailRegistry
        text = principal_text_port((studio_node_ports('synthesizer') or {}).get('inputs') or [])
        kwarg = generic_runner.primary_argument('synthesizer')
        runner = generic_runner.build_generic_runner('synthesizer')
        label = DetailRegistry.get('synthesizer')['model']._meta.label
        for port in (text, 'former_name'):
            with self.subTest(port=port), \
                    patch.dict(port_fields._ALIASES, {label: {'former_name': text}}), \
                    patch('wama.tool_api.execute_tool', return_value={'item_id': 7}) as call:
                runner['create'](None, {port: 'users/1/doc.pdf', 'reference_voice': 'users/1/voice.wav'}, {})
                args = call.call_args[0][1]
                self.assertEqual('users/1/doc.pdf', args[kwarg])
                self.assertEqual('users/1/voice.wav', args['reference_voice'])

    def test_a_prompt_still_goes_to_the_text_argument(self):
        """The tool is derived from the card (2026-11-26) : the text arrives in the text port."""
        runner = generic_runner.build_generic_runner('synthesizer')
        with patch('wama.tool_api.execute_tool', return_value={'item_id': 7}) as call:
            runner['create'](None, {'prompt': 'Bonjour'}, {})
        # A link saved on `prompt` reaches the tool's text argument, whatever its name (`work_text`
        # since the synthesizer says its text as a content, 2026-11-26).
        self.assertEqual('Bonjour', call.call_args[0][1][generic_runner.primary_argument('synthesizer')])

    @staticmethod
    def _model(key, task, optional):
        """Les ports dérivent des MODÈLES (la base de test n'en a pas) : le modèle qui ouvre le port."""
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=key, name=key, model_type='diffusion', source=key.split(':')[0],
                               vram_gb=1.0, is_available=True, is_downloaded=True,
                               capabilities={'task': task, 'inputs_required': ['prompt'],
                                             'inputs_optional': list(optional)})

    def test_a_link_on_an_unwired_port_is_an_error_not_a_silence(self):
        # Every tool reads every port since 2026-11-26 (derived from its card) : a tool that would
        # NOT read one (written by hand again) is simulated by its signature.
        self._model('imager:sdxl', 'image-to-image', ['work_image'])
        from wama.common.utils.app_modes import domain_names
        runner = generic_runner.build_generic_runner(domain_names('imager')[0])
        with patch('wama.tool_api.execute_tool', return_value={'item_id': 7}), \
                patch('wama.tool_api.tool_arg_names', return_value={'prompt'}):
            with self.assertRaisesMessage(ValueError, 'ne le lit pas encore'):
                runner['create'](None, {'prompt': 'a cat', 'work_image': 'users/1/c.png'}, {})

    def test_an_optional_work_port_beside_a_required_prompt_is_not_the_main_input(self):
        """Le morceau à reprendre (cover) est un port de TRAVAIL qu'AUCUN modèle n'exige : le nœud
        composer garde le prompt pour entrée principale (2026-10-03). Sans cette règle, il exigeait
        un audio, et « Texte → Composer » échouait — mesuré sur le catalogue réel."""
        self._model('composer:musicgen-melody', 'text-to-music', ['work_audio'])
        io = generic_runner._derive_io_from_ports('composer')
        self.assertEqual('prompt', io.get('primary_input'))
        self.assertNotIn('input_kinds', io)

    def test_a_required_work_port_stays_the_main_input(self):
        """Contre-épreuve : un port de travail EXIGÉ (l'audio de l'avatarizer, du transcriber) reste
        l'entrée principale."""
        self._model('transcriber:whisper', 'transcription', [])
        from wama.model_manager.models import AIModel
        AIModel.objects.filter(model_key='transcriber:whisper').update(
            capabilities={'task': 'transcription', 'inputs_required': ['work_audio']})
        self.assertIn('audio', generic_runner._derive_io_from_ports('transcriber').get('input_kinds') or ())

    def test_the_song_to_cover_reaches_the_composer_tool(self):
        self._model('composer:musicgen-melody', 'text-to-music', ['work_audio'])
        runner = generic_runner.build_generic_runner('composer')
        with patch('wama.tool_api.execute_tool', return_value={'item_id': 7}) as call:
            runner['create'](None, {'prompt': 'jazz', 'work_audio': 'users/1/m.wav'}, {})
        self.assertEqual('users/1/m.wav', call.call_args[0][1]['work_audio'])

    def test_no_input_at_all_is_still_refused(self):
        runner = generic_runner.build_generic_runner('synthesizer')
        with self.assertRaisesMessage(ValueError, 'aucun prompt'):
            runner['create'](None, {}, {})


class CatalogueSelectsReachTheNodeTest(TestCase):
    """A model select drawn from the CATALOGUE (route F4b) fell into the « text » case of the
    studio's own projection: a free text field instead of the list the app offers — 7 nodes out
    of 8 (measured 2026-10-07). Since R1 (2026-10-12, ROUTE §10.6 point 3.3bis) the node exposes
    the app's schema ITSELF, and the select is filled by the common endpoint of its source — the
    one the app's modal reads — so the node offers what the app offers, by construction."""

    SWIN2SR = 'huggingface:onnx-community/swin2SR-realworld-sr-x4-64-bsrgan-psnr-ONNX'

    def setUp(self):
        from wama.model_manager.models import AIModel
        for key in ('enhancer:BSRGANx4', self.SWIN2SR):
            AIModel.objects.create(
                model_key=key, name=key.rsplit('/', 1)[-1], model_type='upscaling',
                source=key.split(':', 1)[0], is_downloaded=True,
                capabilities={'task': 'upscale', 'scale': 4},
                composition={'runtime': {'engine': 'onnxruntime'}})

    def _user(self):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        user = get_user_model().objects.create_user('studio_catalog', password='x')
        for role in (DEFAULT_APP_ACCESS.get('studio') or {}).get('roles', []):
            user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        return user

    def test_an_app_node_exposes_the_app_schema_itself(self):
        """The whole schema, every field as the app declares it — not a projection of it. The node
        of a DOMAIN, the schema of that domain (`app_modes.domain_schema`) and ITS groups : the
        gear of a card of this domain, not that of the first one (2026-12-24)."""
        from wama.common.utils.app_modes import domain_schema, domain_schema_name
        from wama.common.utils.param_schema import Param, groups_for_app, schema_for_app, schema_to_dicts
        from wama.studio.services.node_params import node_schema
        own_schemas = 0
        for key in generic_runner.node_keys():
            app, domain = generic_runner.node_app(key), generic_runner.node_domain(key)
            with self.subTest(node=key):
                # Les réglages propres au nœud : des `Param` déclarés par leurs seuls champs.
                extra = schema_to_dicts([Param(**entry) for entry in
                                         generic_runner.GENERIC_APPS[app].get('extra_params_spec') or []])
                declared = domain_schema(app, domain) if domain else schema_for_app(app)
                self.assertEqual(list(declared) + extra, node_schema(key)['params'])
                named = domain_schema_name(app, domain) if domain else ''
                self.assertEqual(groups_for_app(app, named), node_schema(key)['groups'])
                own_schemas += bool(named) and declared != schema_for_app(app)
        self.assertGreater(own_schemas, 2, 'non-vacuity : domain nodes whose schema is their own')

    @staticmethod
    def _node_with(app, setting):
        """The node of `app` whose schema carries `setting` (an app of several domains has one node
        per domain)."""
        from wama.studio.services.node_params import node_schema
        return next(key for key in generic_runner.node_keys() if generic_runner.node_app(key) == app
                    and any(p['name'] == setting for p in node_schema(key)['params']))

    def test_the_enhancer_node_offers_auto_and_the_catalogue_models(self):
        """End to end: the node's declared domain, asked to the COMMON endpoint, lists the models."""
        from urllib.parse import urlencode
        from wama.studio.services.node_params import node_schema
        entry = next(p for p in node_schema(self._node_with('enhancer', 'ai_model'))['params']
                     if p['name'] == 'ai_model')
        self.assertEqual(('select', 'catalog'), (entry['type'], entry['options_source']))
        self.client.force_login(self._user())
        query = dict(entry['options_query'] or {})
        if entry.get('options_auto'):
            query['auto'] = '1'
        data = self.client.get('/model-manager/api/models/options/?' + urlencode(query)).json()
        values = [o[0] if isinstance(o, list) else o['value']
                  for g in data['groups'] for o in g['options']]
        self.assertEqual('auto', values[0])
        self.assertTrue({'enhancer:BSRGANx4', self.SWIN2SR} <= set(values), values)

    def test_the_catalogue_serves_the_schemas_of_the_nodes_it_offers(self):
        """The settings travel WITH the catalogue (R2, 2026-10-18): one request, the same access
        filter — every offered node that has settings carries its schema, and nothing else does."""
        from django.urls import reverse
        self.client.force_login(self._user())
        data = self.client.get(reverse('studio:api_nodes')).json()
        schemas = data['schemas']
        entry = next(p for p in schemas[self._node_with('enhancer', 'ai_model')]['params']
                     if p['name'] == 'ai_model')
        self.assertEqual('catalog', entry['options_source'])
        from wama.common.utils.app_modes import domain_names
        self.assertTrue(schemas[domain_names('anonymizer')[0]]['groups'],
                        "the app's groups travel with its schema")
        from wama.studio.services.node_params import builtin_node_ids
        self.assertEqual([], sorted(set(schemas) - set(data['nodes']) - set(builtin_node_ids())),
                         'schemas served for nodes the catalogue does not offer')
        self.assertEqual([], sorted(n for n in data['nodes'] if not n.startswith('function:')
                                    and n not in schemas),
                         'app nodes offered without settings')

    def test_the_separate_settings_route_is_gone(self):
        """REMOVAL_LEDGER R143: it arrived 10 to 15 s after the catalogue and ignored access."""
        from django.urls import NoReverseMatch, reverse
        with self.assertRaises(NoReverseMatch):
            reverse('studio:api_run_options')
