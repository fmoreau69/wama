"""A setting bound to a capability of the chosen model (`cap_from`) — the DECLARATIONS, every app.

`tests_cap_from_js` keeps the rule itself (V8). Here: what the apps DECLARE can be bound at all,
and the capability the screen reads is the one the task applies. Session of 2026-10-02: the
composer offered 10 minutes on its slider while MusicGen produces 30 s — the task reduced the
duration silently at launch. The mechanism existed (imager, 2026-09-23); the composer now declares
it, its capability comes from its model declarations, and the grid criterion recognises the
declarative form. No app is named in the generic class: an app that declares `cap_from` enters.
"""
from django.test import SimpleTestCase, TestCase

from wama.common.services import conformity_checker as cc
from wama.common.utils.model_capabilities import (CANONICAL_CAPABILITIES,
                                                  duration_caps_from_declaration)


def _declared_bindings():
    """(app, schema attribute, schema, param) for every BINDING of a declared setting — a setting
    may read several capabilities (the temperature, 2026-10-21): one tuple per binding, the param
    carrying that binding alone as its `cap_from`."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.param_schema import cap_bindings, declared_param_schemas
    out = []
    for app, spec in APP_CATALOG.items():
        if (spec or {}).get('sandbox'):
            continue
        declared = declared_param_schemas(app) or {}
        for attr, schema in (declared.get('schemas') or {}).items():
            for p in schema:
                if isinstance(p, dict):
                    out += [(app, attr, schema, {**p, 'cap_from': cf}) for cf in cap_bindings(p)]
    return out


class EveryDeclaredBindingCanBeBoundTest(SimpleTestCase):

    def test_the_fleet_is_measured(self):
        apps = {app for app, *_ in _declared_bindings()}
        self.assertGreaterEqual(len(apps), 2, sorted(apps))

    def test_each_binding_names_a_catalogue_model_field_of_its_own_schema(self):
        """`WamaParams._bindCapFrom` needs the model field in the SAME schema, with a catalogue
        source or, for a select fed by the catalogue, its own domain (2026-12-30) — otherwise the bound is
        inactive (and says so in the console)."""
        for app, attr, schema, p in _declared_bindings():
            with self.subTest(app=app, schema=attr, param=p['name']):
                cf = p['cap_from']
                model = next((q for q in schema if q.get('name') == cf.get('field')), None)
                self.assertIsNotNone(model, f"`{cf.get('field')}` is not a field of this schema")
                self.assertTrue(cf.get('source') or model.get('help_source')
                                or (model.get('options_source') == 'catalog' and model.get('options_query')),
                                'no catalogue source to read the capabilities from')
                shared = set(p.get('contexts') or ()) & set(model.get('contexts') or ())
                self.assertTrue(shared or not (p.get('contexts') and model.get('contexts')),
                                'the setting and its model field are never rendered together')

    def test_each_binding_reads_a_canonical_capability(self):
        for app, attr, _schema, p in _declared_bindings():
            with self.subTest(app=app, schema=attr, param=p['name']):
                cf = p['cap_from']
                self.assertIn(cf.get('capability'), CANONICAL_CAPABILITIES)
                if cf.get('extension'):
                    self.assertIn(cf['extension'], CANONICAL_CAPABILITIES)
                from wama.common.utils.param_schema import CAP_FROM_MODES, MODEL_PRESET_MODES
                self.assertIn(cf.get('mode', 'range'), CAP_FROM_MODES)
                self.assertLessEqual(set(MODEL_PRESET_MODES), set(CAP_FROM_MODES))

    def test_a_recommended_binding_names_what_empty_stands_for(self):
        """« recommended » names the value an EMPTY `model_range` stands for (2026-12-03) : the
        setting must be one — on any other type nothing reads it — and the capability a recommended
        number ; conversely a `model_range` without it would never say the model's value."""
        from wama.common.utils.param_schema import MODEL_RANGE
        bound = _declared_bindings()
        recommended = [(app, p) for app, _attr, _schema, p in bound
                       if p['cap_from'].get('mode') == 'recommended']
        self.assertTrue(recommended, 'no app declares a recommended value')
        for app, p in recommended:
            with self.subTest(app=app, param=p['name']):
                self.assertEqual(MODEL_RANGE, p['type'])
                self.assertTrue(p['cap_from']['capability'].startswith('recommended_'),
                                p['cap_from']['capability'])
        named = {(app, attr, p['name']) for app, attr, _s, p in bound if p['cap_from'].get('mode') == 'recommended'}
        self.assertEqual([], [(app, attr, p['name']) for app, attr, _s, p in bound
                              if p['type'] == MODEL_RANGE and (app, attr, p['name']) not in named])

    def test_a_sizes_binding_pairs_two_number_columns_of_its_schema(self):
        """« sizes » (2026-11-29) writes the size chosen into TWO settings — the carrier and its
        `pair`. Both must be number settings of the same schema, rendered on the same surfaces,
        and columns of the app's model: a pair missing from the render, or a carrier that is no
        column, would offer sizes that nothing stores."""
        from wama.common.utils.detail_registry import DetailRegistry
        sizes = [(app, schema, p) for app, _attr, schema, p in _declared_bindings()
                 if p['cap_from'].get('mode') == 'sizes']
        self.assertTrue(sizes, 'no app declares a size choice')
        for app, schema, p in sizes:
            with self.subTest(app=app, param=p['name']):
                cf = p['cap_from']
                pair = next((q for q in schema if q.get('name') == cf.get('pair')), None)
                self.assertIsNotNone(pair, f"`{cf.get('pair')}` is not a field of this schema")
                self.assertEqual(('number', 'number'), (p['type'], pair['type']))
                self.assertEqual(set(p.get('contexts') or ()), set(pair.get('contexts') or ()))
                columns = {f.name for f in DetailRegistry.get(app)['model']._meta.concrete_fields}
                self.assertLessEqual({p['name'], pair['name']}, columns)

    def test_a_voices_binding_filters_a_voice_select_by_the_voices_capability(self):
        """« voices » (2026-10-28) keeps the voices the chosen model can say: it binds a select fed
        by the common voice source, read on the `voices` capability — anything else would filter
        nothing, silently."""
        voices = [(app, p) for app, _attr, _schema, p in _declared_bindings()
                  if p['cap_from'].get('mode') == 'voices']
        self.assertEqual({'synthesizer', 'avatarizer'}, {app for app, _p in voices})
        for app, p in voices:
            with self.subTest(app=app, param=p['name']):
                self.assertEqual('voices', p['cap_from']['capability'])
                self.assertEqual(('select', 'voices'), (p['type'], p.get('options_source')))

    def test_a_reads_binding_reads_a_list_of_settings_or_a_boolean(self):
        """« reads » greys a setting the chosen model does not read: the capability must be the
        list of settings an engine reads (`params`) or a boolean of the vocabulary — a numeric limit
        would grey nothing, or everything, without a word."""
        reads = [(app, p) for app, _attr, _schema, p in _declared_bindings()
                 if p['cap_from'].get('mode') == 'reads']
        self.assertGreaterEqual(len({app for app, _p in reads}), 3, 'transcriber, enhancer, reader')
        for app, p in reads:
            with self.subTest(app=app, param=p['name']):
                capability = p['cap_from']['capability']
                self.assertTrue(capability == 'params'
                                or CANONICAL_CAPABILITIES[capability].startswith('bool'), capability)


class TheSizesRouteServesTheModelsSizesTest(TestCase):
    """`common:api_model_sizes` — what a « sizes » binding offers, read on the catalogue
    capabilities by the common rule (`model_capabilities.recommended_sizes`, 2026-11-29)."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create_user('sizes_reader', password='x'))

    def _model(self, key, **caps):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=key, name=key, model_type='diffusion',
                               source=key.split(':')[0], vram_gb=1.0, is_available=True,
                               is_downloaded=True, is_proposed=False,
                               capabilities={'task': 'text-to-image', **caps})

    def _sizes(self, **query):
        from django.urls import reverse
        rep = self.client.get(reverse('common:api_model_sizes'), query)
        self.assertEqual(200, rep.status_code, rep.content[:200])
        return rep.json()

    def test_a_fixed_size_model_offers_its_size_alone(self):
        """Fixed at 1024 : three presets have 1024 as their longest side (1024×768, 768×1024) —
        they are not offered. At 256 no preset reaches it, and the rule was blind (counter-proof
        of 2026-11-29)."""
        for side in (256, 1024):
            with self.subTest(side=side):
                key = f'huggingface:Org/Fixed{side}'
                self._model(key, native_resolution=f'{side}x{side}', min_resolution=side,
                            max_resolution=side)
                data = self._sizes(model=key)
                self.assertEqual(([f'{side}x{side}'], True),
                                 ([s['key'] for s in data['sizes']], data['config']['fixed']))

    def test_the_native_size_first_then_the_presets_within_the_bounds(self):
        self._model('huggingface:Org/Bounded', native_resolution='1024x1024', min_resolution=512,
                    max_resolution=1536)
        keys = [s['key'] for s in self._sizes(model='huggingface:Org/Bounded')['sizes']]
        self.assertEqual('1024x1024', keys[0])
        self.assertIn('1344x768', keys)
        self.assertNotIn('2048x2048', keys, 'beyond the declared maximum')

    def test_the_input_image_size_comes_first_when_it_guides_the_element(self):
        self._model('huggingface:Org/Bounded', native_resolution='1024x1024', min_resolution=256,
                    max_resolution=1024)
        first = self._sizes(model='huggingface:Org/Bounded', ref='1600x1200')['sizes'][0]
        self.assertEqual(('1024x768', True), (first['key'], first.get('reference')))

    def test_auto_or_an_unknown_model_gets_the_default_bounds(self):
        """Counter-test: nothing known about the model — the historical 256-1024, 512×512 first."""
        from wama.common.utils.model_capabilities import DEFAULT_SIZE_BOUNDS
        for model in ('auto', 'huggingface:Org/Unknown', ''):
            with self.subTest(model=model):
                data = self._sizes(model=model)
                self.assertEqual((DEFAULT_SIZE_BOUNDS['min'], DEFAULT_SIZE_BOUNDS['max'],
                                  '512x512', False),
                                 (data['config']['min_size'], data['config']['max_size'],
                                  data['sizes'][0]['key'], data['config']['fixed']))


class DurationCapabilityFromDeclarationTest(SimpleTestCase):

    def test_a_declared_maximum_becomes_the_canonical_capability(self):
        self.assertEqual({'max_duration_s': 30.0}, duration_caps_from_declaration({'max_duration': 30}))

    def test_nothing_declared_affirms_nothing(self):
        for config in ({}, {'max_duration': 0}, {'max_duration': None}, {'max_duration': True}):
            self.assertEqual({}, duration_caps_from_declaration(config), config)


class ComposerDurationFollowsTheModelTest(TestCase):
    """One fact — the model's maximum duration — for the screen, the catalogue and the task."""

    def test_the_slider_is_bound_to_the_capability_of_the_chosen_model(self):
        from wama.composer.params import PARAMS_JSON
        from wama.common.utils.param_schema import cap_bindings
        duration = next(p for p in PARAMS_JSON if p['name'] == 'duration')
        bound, greyed = cap_bindings(duration)
        self.assertEqual({'field': 'model', 'capability': 'max_duration_s'}, bound)
        # And greyed under an engine that does not read it (2026-12-06, YuE2 : the song lasts as
        # long as its lyrics) — what its engine declares, `supports_duration`.
        self.assertEqual(('model', 'supports_duration', 'reads'),
                         tuple(greyed[k] for k in ('field', 'capability', 'mode')))

    def test_the_slider_starts_where_the_model_starts(self):
        """Rendered without a value (new profile) the slider sat at the middle of its scale, 305 s,
        with an empty label (seen in the browser, 2026-10-03): the schema default is the model's."""
        from wama.composer.models import ComposerGeneration
        from wama.composer.params import PARAMS_JSON
        duration = next(p for p in PARAMS_JSON if p['name'] == 'duration')
        self.assertEqual(ComposerGeneration._meta.get_field('duration').default, duration['default'])

    def test_the_catalogue_receives_the_capability_of_every_declared_model(self):
        from wama.common.utils.model_declarations import declarations
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        registry._models = {}
        registry._discover_composer_models()
        declared = declarations('composer')
        self.assertTrue(declared)
        for model_id, config in declared.items():
            with self.subTest(model=model_id):
                caps = registry._models[f'composer:{model_id}'].capabilities
                self.assertEqual(float(config['max_duration']), caps['max_duration_s'])

    def test_the_task_applies_the_same_limit_by_catalogue_key_or_bare_id(self):
        from wama.composer.utils.model_config import clamp_duration
        self.assertEqual(30, clamp_duration(600, 'composer:musicgen-small'))
        self.assertEqual(30, clamp_duration(600, 'musicgen-small'))
        self.assertEqual(300, clamp_duration(600, 'composer:minimax-music3'))

    def test_without_a_declared_limit_only_the_schema_bounds(self):
        """Counter-test: no model, a model of another source, an « auto » — the schema's 600 s."""
        from wama.composer.utils.model_config import clamp_duration
        for model in (None, 'huggingface:m-a-p/YuE2-3B', 'auto:text-to-music'):
            self.assertEqual(600, clamp_duration(600, model), model)
        self.assertEqual(600, clamp_duration(9999, None), 'the schema still bounds')


class ModelCapabilitiesCriterionTest(SimpleTestCase):
    """`model_caps_ui` recognises BOTH forms — it only knew the wired one, so the imager, bound by
    `cap_from` since 2026-09-23, was red."""

    def _verdict(self, app):
        criterion = next(c for c in cc.CRITERIA if c.key == 'model_caps_ui')
        return criterion.fn(cc._AppFiles(app))

    def test_the_declarative_form_is_green_and_names_its_line(self):
        for app in ('imager', 'composer'):
            with self.subTest(app=app):
                state, evidence = self._verdict(app)
                self.assertIs(state, True)
                self.assertIn(f'{app}/params.py:', evidence)

    def test_the_wired_form_is_still_green(self):
        """Counter-test: an app that calls `WamaModelCaps` and declares no `cap_from` — a made-up
        one : the synthesizer served as the example and was declarative already (`voices_of`, its
        Higgs dialogue since 2026-12-01), the criterion just did not see a helper's binding."""
        from unittest import mock
        from wama.common.tests.tests_queue_delete_contract import CriteresDeLaGrilleTest
        f, _cc = CriteresDeLaGrilleTest._app(self, {
            'params.py': "PARAMS = [Param(name='voice', type='select')]\n",
            'static/app/js/index.js': "WamaModelCaps.init({select: '#model'});\n"})
        criterion = next(c for c in cc.CRITERIA if c.key == 'model_caps_ui')
        with mock.patch.object(cc, '_uses_models', return_value=True), \
                mock.patch.object(cc, '_has_engine_select', return_value=True):
            state, evidence = criterion.fn(f)
        self.assertIs(state, True)
        self.assertNotIn('cap_from', evidence)

    def test_an_app_without_an_engine_select_stays_outside(self):
        self.assertEqual((None, None), self._verdict('converter'))

    def test_a_comment_naming_the_mechanism_is_not_an_adoption(self):
        from wama.common.tests.tests_queue_delete_contract import CriteresDeLaGrilleTest
        f, _cc = CriteresDeLaGrilleTest._app(self, {'params.py': "# cap_from={'field': 'model'}\n"})
        self.assertIsNone(f.find_code(cc.PARAMS, r'\bcap_from\s*=\s*\{'))

    def test_the_generated_literal_form_is_a_declaration_too(self):
        """A twin's `params.py` is the schema rendered as a LITERAL (`params_gen`) : its binding is a
        dict key, `'cap_from': {…}` — the same declaration, unread until 2026-11-06 (four twins red
        with their bindings in place). Counter-proof : that form in a comment is still not one."""
        from unittest import mock
        from wama.common.tests.tests_queue_delete_contract import CriteresDeLaGrilleTest
        criterion = next(c for c in cc.CRITERIA if c.key == 'model_caps_ui')
        literal = ("PARAMS_JSON = [{'name': 'hotwords',\n"
                   "                'cap_from': {'field': 'backend', 'capability': 'supports_hotwords'}}]\n")
        schema = {'schemas': {'PARAMS_JSON': [
            {'name': 'hotwords', 'cap_from': {'field': 'backend', 'capability': 'supports_hotwords'}}]}}
        for text, expected in ((literal, True), ("# 'cap_from': {'field': 'backend'}\n", False)):
            with self.subTest(expected=expected), \
                 mock.patch.object(cc, '_uses_models', lambda f: True), \
                 mock.patch.object(cc, '_has_engine_select', lambda f: True), \
                 mock.patch.object(cc, '_capability_named_settings', lambda f: {'hotwords'}), \
                 mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                            return_value=schema):
                f, _cc = CriteresDeLaGrilleTest._app(self, {'params.py': text})
                self.assertIs(criterion.fn(f)[0], expected)


#: The three comment shapes that made `model_caps_ui` / `input_match_ui` green on 2026-10-13 —
#: the transcriber and the enhancer announced the REMOVAL of their `WamaModelCaps` in a comment.
COMMENTED = {
    'templates/app/index.html': (
        "{% comment %}Le grisage par `WamaModelCaps.init(` est RETIRÉ.{% endcomment %}\n"
        "<script>\n  // WamaInputMatch.init({ … }) retiré lui aussi\n</script>\n"),
    'static/app/js/index.js': "// WamaModelCaps.init({ controls }) — ancienne forme\n",
}


class TheGridCountsACallNotAMentionTest(SimpleTestCase):
    """`model_caps_ui` and `input_match_ui` look for a CALL of the brick outside comments."""

    def _files(self, files):
        from wama.common.tests.tests_queue_delete_contract import CriteresDeLaGrilleTest
        return CriteresDeLaGrilleTest._app(self, files)[0]

    def _verdict(self, key, files, named=frozenset({'hotwords'})):
        from unittest import mock
        criterion = next(c for c in cc.CRITERIA if c.key == key)
        with mock.patch.object(cc, '_uses_models', lambda f: True), \
             mock.patch.object(cc, '_has_engine_select', lambda f: True), \
             mock.patch.object(cc, '_capability_named_settings',
                               lambda f: set(named) if named is not None else None):
            return criterion.fn(self._files(files))

    def test_a_comment_announcing_the_removal_is_not_an_adoption(self):
        for key in ('model_caps_ui', 'input_match_ui'):
            with self.subTest(criterion=key):
                self.assertIs(self._verdict(key, COMMENTED)[0], False)

    def test_a_call_is_an_adoption(self):
        """Counter-test: the same files plus a real call — green, and the evidence names it."""
        for key, call in (('model_caps_ui', 'WamaModelCaps.init({modelSelectId: "m"});'),
                          ('input_match_ui', 'WamaInputMatch.init({selectId: "m"});')):
            with self.subTest(criterion=key):
                files = dict(COMMENTED)
                files['static/app/js/index.js'] += call + '\n'
                state, evidence = self._verdict(key, files)
                self.assertIs(state, True)
                self.assertIn('index.js:2', evidence)

    def test_the_server_read_matching_is_an_adoption_too(self):
        """`fromCardMatch` (2026-11-09) is the brick's second entry: the generated pages call it."""
        files = dict(COMMENTED)
        files['static/app/js/index.js'] += 'WamaInputMatch.fromCardMatch(card, ph, MATCH, {});\n'
        state, evidence = self._verdict('input_match_ui', files)
        self.assertIs(state, True)
        self.assertIn('index.js:2', evidence)

    def test_nothing_to_derive_is_outside_with_its_reason_never_blindly(self):
        """No capability of the proposed models names a setting (the describer): outside, said.
        An unreadable catalogue (None) is NOT « nothing »: red, never N/A on a blind read."""
        state, reason = self._verdict('model_caps_ui', COMMENTED, named=set())
        self.assertIsNone(state)
        self.assertIn('ne nomme', reason)
        self.assertIs(self._verdict('model_caps_ui', COMMENTED, named=None)[0], False)


class EverySettingAModelNamesIsBoundTest(SimpleTestCase):
    """2026-11-05 : the composer was GREEN by its duration while « Voix », named by the capability
    `supports_vocals`, was bound to nothing. One `cap_from` no longer covers the app : every setting
    a capability names must be bound (declarative form)."""

    def _verdict(self, schema, named):
        from unittest import mock
        criterion = next(c for c in cc.CRITERIA if c.key == 'model_caps_ui')
        files = {'params.py': "PARAMS = [Param(name='duration', cap_from={'field': 'model'})]\n"}
        from wama.common.tests.tests_queue_delete_contract import CriteresDeLaGrilleTest
        with mock.patch.object(cc, '_uses_models', lambda f: True), \
             mock.patch.object(cc, '_has_engine_select', lambda f: True), \
             mock.patch.object(cc, '_capability_named_settings', lambda f: set(named)), \
             mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                        return_value={'schemas': {'PARAMS_JSON': schema}}):
            return criterion.fn(CriteresDeLaGrilleTest._app(self, files)[0])

    def test_a_named_setting_left_unbound_is_red_whatever_else_is_bound(self):
        state, why = self._verdict([{'name': 'duration', 'cap_from': {'field': 'model'}},
                                    {'name': 'vocals'}], {'vocals'})
        self.assertIs(state, False)
        self.assertIn('vocals', why)

    def test_bound_it_is_green(self):
        """Counter-proof : the same app once the named setting is bound."""
        state, _why = self._verdict([{'name': 'duration', 'cap_from': {'field': 'model'}},
                                     {'name': 'vocals', 'cap_from': {'field': 'model',
                                                                     'capability': 'supports_vocals',
                                                                     'mode': 'reads'}}], {'vocals'})
        self.assertIs(state, True)


class CapabilityNamedSettingsTest(SimpleTestCase):
    """What « a capability names a setting » reads: `params` lists, and `supports_<setting>`."""

    def _named(self, schema, models):
        from unittest import mock
        from wama.common.tests.tests_queue_delete_contract import CriteresDeLaGrilleTest
        f = CriteresDeLaGrilleTest._app(self, {})[0]
        with mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                        lambda app: {'schemas': {'PARAMS_JSON': schema}}), \
             mock.patch('wama.model_manager.services.get_registry_models',
                        lambda source, **q: ([], [{'capabilities': c} for c in models])):
            return cc._capability_named_settings(f)

    SELECT = {'name': 'backend', 'type': 'select', 'options_source': 'catalog',
              'options_query': {'task': 'transcription'}}

    def test_a_listed_setting_and_a_supports_flag_name_settings(self):
        schema = [self.SELECT, {'name': 'hotwords'}, {'name': 'mode'}, {'name': 'other'}]
        models = [{'supports_hotwords': False, 'supports_timestamps': True},
                  {'params': ['mode', 'unknown']}]
        self.assertEqual({'hotwords', 'mode'}, self._named(schema, models))

    def test_capabilities_that_name_no_setting_of_the_app_name_nothing(self):
        """The describer: transcription models flag hotwords and timestamps, chat models flag
        vision and tools — none of them is a describer setting."""
        schema = [self.SELECT, {'name': 'output_style'}, {'name': 'max_length'}]
        models = [{'supports_hotwords': True, 'supports_timestamps': True},
                  {'vision': True, 'tools': True, 'inputs_required': ['prompt']}]
        self.assertEqual(set(), self._named(schema, models))


class ThePagesReadCapabilitiesNotModelNamesTest(SimpleTestCase):
    """What a page offers under a model comes from its CAPACITIES, never from its NAME (2026-12-02).
    The synthesizer hid the language and the voice under Higgs by a regular expression on the
    model's key, claiming the engine handled them — `higgs_backend.process` reads both : the user
    could not choose them, and the engine received the hidden values. Every app, the models it
    declares (`model_declarations`) ; comments are not code (`_AppFiles`)."""

    #: Pages that still WRITE a model's name — display only, none decides what can be set. This
    #: list can only shrink.
    DECLARED_GAPS = {
        'enhancer/templates/enhancer/index.html': 'the help list names three upscalers by hand',
        # `reader/static/reader/js/reader.js` left the list on 2026-12-18 : the Reader declares
        # only `doctr` now, which its page no longer writes.
    }

    def _hits(self):
        import re
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.model_declarations import declarations
        hits, measured = {}, 0
        for app, spec in APP_CATALOG.items():
            ids = sorted((i for i in declarations(app) if len(i) >= 4), key=len, reverse=True)
            if (spec or {}).get('sandbox') or not ids:
                continue
            measured += 1
            files = cc._AppFiles(app)
            name = r'(?<![\w/-])(?:' + '|'.join(map(re.escape, ids)) + r')(?![\w-])'
            for pattern in cc.TEMPLATES + cc.JS:
                for path in files.glob(pattern):
                    found = files._find_in([path], name, code=True)
                    if found:
                        hits[found.rsplit(':', 1)[0]] = found
        return hits, measured

    def test_no_page_decides_by_the_name_of_a_model(self):
        hits, measured = self._hits()
        self.assertGreaterEqual(measured, 5, 'the apps that declare their models were read')
        self.assertEqual([], sorted(v for k, v in hits.items() if k not in self.DECLARED_GAPS))
        self.assertEqual([], sorted(set(self.DECLARED_GAPS) - set(hits)), 'a gap closed leaves the list')
