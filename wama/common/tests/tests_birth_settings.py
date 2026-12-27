"""An element is BORN by the common cascade — `user_settings.new_element_settings` (2026-10-18).

The rule (`ROADMAP §23.2quater`): an element is born COMPLETE — schema defaults ← the author's
panel preferences ← what the deposit posts. Measured the day the criterion was written: 2 apps out
of 10 used the brick; the others each had a cascade of their own (defaults copied from the schema
into a `get_user_app_settings` dict, schema defaults without preferences, a default written in the
view when reading the POST). The grid's `user_settings` criterion only measured the WRITING of the
preferences, so all ten were green.
"""
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

# Loaded HERE, not in the tests : the arguments of the creation tools are the card's ports, read from
# the catalogue when the module loads — after the switch to the test base it is empty, and this file
# failed when it ran alone (avatarizer, 2026-12-04).
from wama import tool_api  # noqa: F401
from wama.common.services import conformity_checker as checker
from wama.common.utils import user_settings
from wama.common.utils.param_schema import SettingsRefused

#: A schema of three settings, all on the panel — `gif_fps` has no column on the plain model.
SCHEMA = [
    {'name': 'quality', 'type': 'number', 'default': 85, 'min': 1, 'max': 100,
     'dom_id': 'q', 'contexts': ['panel', 'item']},
    {'name': 'flip', 'type': 'toggle', 'default': False, 'dom_id': 'f', 'contexts': ['panel', 'item']},
    {'name': 'gif_fps', 'type': 'number', 'default': 12, 'min': 1, 'max': 60,
     'dom_id': 'g', 'contexts': ['panel', 'item']},
]


def _model(*columns):
    """A stand-in model: the brick only reads its concrete column names."""
    return SimpleNamespace(_meta=SimpleNamespace(
        concrete_fields=[SimpleNamespace(name=c) for c in columns]))


class NewElementSettingsTest(TestCase):
    """What an element is born with — the behaviour every app and the generator now rely on."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('birth_settings_case', password='x')
        self.app = 'birth_settings_case'

    def _born(self, model, **kw):
        return user_settings.new_element_settings(self.user, self.app, SCHEMA, model, **kw)

    def test_schema_defaults_then_the_authors_preferences_then_the_post(self):
        model = _model('quality', 'flip')
        self.assertEqual({'quality': 85, 'flip': False}, self._born(model))
        user_settings.save_panel_settings(self.user, self.app, SCHEMA, {'quality': '70'})
        self.assertEqual({'quality': 70, 'flip': False}, self._born(model))
        # The POST wins, COERCED by the schema: a form posts strings ('false', '90').
        self.assertEqual({'quality': 90, 'flip': True},
                         self._born(model, post={'quality': '90', 'flip': 'true'}))
        self.assertEqual({'quality': 70, 'flip': False}, self._born(model, post={'flip': 'false'}))

    def test_a_posted_form_keeps_values_not_lists(self):
        """`{**request.POST}` unfolds into LISTS: a text field was kept as `['fr']`, an empty one
        as `['']` (measured in base on 2026-11-12). One posted value is that value."""
        from django.http import QueryDict
        schema = SCHEMA + [{'name': 'note', 'type': 'text', 'dom_id': 'n',
                            'contexts': ['panel', 'item']}]
        kept = user_settings.save_panel_settings(self.user, self.app, schema,
                                                 QueryDict('note=fr&quality=70'))
        self.assertEqual('fr', kept['n'])
        self.assertEqual('fr', user_settings.read_panel_settings(self.user, self.app, schema)['note'])
        # The EMPTY text is the case that was kept as a list (the coercion skips an empty value,
        # the raw `['']` stayed): it is the default, so nothing is kept at all.
        self.assertEqual({'q': 70}, user_settings.save_panel_settings(
            self.user, self.app, schema, QueryDict('note=&quality=70')))
        self.assertIn(user_settings.read_panel_settings(self.user, self.app, schema)['note'],
                      ('', None))
        # Counter-check: a plain dict (the JSON route of the panel) is taken as it is.
        self.assertEqual('en', user_settings.save_panel_settings(
            self.user, self.app, schema, {'note': 'en'})['n'])

    def test_a_value_outside_the_declared_choices_is_never_written(self):
        schema = SCHEMA + [{'name': 'style', 'type': 'select', 'default': 'detailed',
                            'choices': [('detailed', 'Détaillé'), ('short', 'Court')],
                            'dom_id': 's', 'contexts': ['panel', 'item']}]
        model = _model('quality', 'flip', 'style')
        born = lambda **kw: user_settings.new_element_settings(self.user, self.app, schema, model, **kw)
        # A preference remembered before a choice was withdrawn falls back to the default…
        user_settings.save_user_app_settings(self.user, self.app, {'s': 'meeting'})
        self.assertEqual('detailed', born()['style'])
        # …the panel that posts it back changed nothing : the default too ; a valid one is taken.
        self.assertEqual('detailed', born(post={'style': 'meeting'})['style'])
        self.assertEqual('short', born(post={'style': 'short'})['style'])
        # What the author GIVES and the schema cannot apply is turned down, by its name.
        for post in ({'style': 'novel'}, {'quality': 'beaucoup'}):
            with self.subTest(post=post), self.assertRaises(SettingsRefused) as caught:
                born(post=post)
            self.assertEqual(set(post), set(caught.exception.refusals))

    def test_the_panel_memory_turns_down_what_it_cannot_apply_and_keeps_nothing(self):
        user_settings.save_panel_settings(self.user, self.app, SCHEMA, {'quality': '70'})
        with self.assertRaises(SettingsRefused):
            user_settings.save_panel_settings(self.user, self.app, SCHEMA,
                                              {'flip': 'true', 'quality': 'beaucoup'})
        kept = user_settings.read_panel_settings(self.user, self.app, SCHEMA)
        self.assertEqual((70, False), (kept['quality'], kept['flip']), 'all or nothing')

    def test_what_the_deposited_file_proposes_is_never_judged(self):
        """The length of a song taken up again (247.3 s) is off the grid of the setting (5 s)."""
        schema = [{'name': 'length', 'type': 'range', 'min': 5, 'max': 600, 'step': 5, 'default': 210,
                   'dom_id': 'l', 'contexts': ['panel', 'item'],
                   'default_from': {'port': 'any', 'property': 'duration'}}]
        born = lambda **kw: user_settings.new_element_settings(  # noqa: E731
            self.user, self.app, schema, _model('length'), post={'length': '247.3'}, **kw)
        with mock.patch.object(user_settings, 'input_proposals',
                               return_value={'length': {'value': 247.3}}):
            self.assertEqual(247.3, born(inputs={'any': 'song.wav'})['length'])
        with self.assertRaises(SettingsRefused):
            born()

    def test_a_preset_sits_between_the_schema_defaults_and_what_is_given(self):
        model = _model('quality', 'flip')
        self.assertEqual(60, self._born(model, preset={'quality': 60})['quality'])
        user_settings.save_panel_settings(self.user, self.app, SCHEMA, {'quality': '70'})
        self.assertEqual(70, self._born(model, preset={'quality': 60})['quality'],
                         "the author's choice is never overwritten by a preset")
        self.assertEqual(90, self._born(model, preset={'quality': 60}, post={'quality': '90'})['quality'])

    def test_an_empty_post_drops_the_remembered_value_where_its_type_makes_empty_a_value(self):
        """2026-11-25 : the rule is read from the TYPE (`param_schema.emptied_values`), no app lists
        it any more — a number without a default emptied is unset, a text emptied is empty."""
        schema = SCHEMA + [{'name': 'width', 'type': 'number', 'default': None,
                            'dom_id': 'w', 'contexts': ['panel', 'item']},
                           {'name': 'note', 'type': 'text', 'default': '',
                            'dom_id': 'n', 'contexts': ['panel', 'item']}]
        model = _model('quality', 'flip', 'width', 'note')
        born = lambda **kw: user_settings.new_element_settings(self.user, self.app, schema, model, **kw)
        user_settings.save_panel_settings(self.user, self.app, schema,
                                          {'width': '640', 'note': 'kept', 'quality': '70'})
        self.assertEqual((640, 'kept', 70), tuple(born(post={})[k] for k in ('width', 'note', 'quality')))
        emptied = born(post={'width': '', 'note': '', 'quality': ''})
        self.assertIsNone(emptied.get('width'), 'a number without a default, emptied, is unset')
        self.assertIn(emptied.get('note'), ('', None), 'a text emptied is empty')
        self.assertEqual(70, emptied['quality'], 'a number WITH a default, left empty, says nothing')

    def test_a_default_the_author_never_set_does_not_bypass_a_show_if(self):
        """The defect the avatarizer showed: the panel's DEFAULTS were read as the author's
        choices, so a setting hidden by its `show_if` was written anyway."""
        schema = SCHEMA + [{'name': 'voice', 'type': 'text', 'default': 'fr', 'show_if': 'text',
                            'dom_id': 'v', 'contexts': ['panel', 'item']},
                           {'name': 'text', 'type': 'textarea', 'default': '', 'contexts': ['item']}]
        model = _model('quality', 'flip', 'voice', 'text')
        born = lambda **kw: user_settings.new_element_settings(self.user, self.app, schema, model, **kw)
        self.assertNotIn('voice', born(post={}))
        self.assertEqual('fr', born(post={'text': 'Bonjour'})['voice'])

    def test_a_setting_without_a_column_goes_to_the_declared_container_or_is_left_out(self):
        self.assertNotIn('gif_fps', self._born(_model('quality', 'flip')))
        born = self._born(_model('quality', 'flip', 'options'), options_field='options')
        self.assertEqual({'gif_fps': 12}, born['options'])
        # Counter-proof: without the declaration nothing is invented, even if the column exists.
        self.assertNotIn('options', self._born(_model('quality', 'flip', 'options')))

class ASliderThatWritesSettingsTest(TestCase):
    """A slider that WRITES settings (`Param.effect_source`, 2026-11-26) : the birth applies what
    its position writes, under what the author sets or keeps ; the panel memory does not keep it as
    a gesture ; the note under it reads the common route. Declared here on a source of the test's
    own — the contract is the common brick's, whichever app registers a source."""

    SOURCE = 'birth_settings_case_source'

    def setUp(self):
        from wama.common.utils import effect_sources
        self.user = get_user_model().objects.create_user('slider_effect_case', password='x')
        self.app = 'slider_effect_case'
        self.schema = SCHEMA + [
            {'name': 'nature', 'type': 'hidden', 'default': None, 'contexts': ['panel', 'item']},
            {'name': 'speed', 'type': 'intent', 'default': 50, 'min': 0, 'max': 100,
             'effect_source': self.SOURCE, 'dom_id': 'i', 'contexts': ['panel', 'item']}]
        self.model = _model('quality', 'flip', 'speed')
        saved = dict(effect_sources._SOURCES)
        self.addCleanup(lambda: (effect_sources._SOURCES.clear(), effect_sources._SOURCES.update(saved)))
        # Only an « image » is written to : the effect depends on what the element carries.
        # From 60 up it also turns a switch on : a form posts it as the TEXT 'true'.
        effect_sources.register_effect_source(self.SOURCE, lambda carriers, position: (
            {'quality': int(position), 'flip': int(position) >= 60}
            if carriers.get('nature') == 'image' else {}))

    def _born(self, **kw):
        return user_settings.new_element_settings(self.user, self.app, self.schema, self.model,
                                                  context={'nature': 'image'}, **kw)

    def test_the_birth_applies_what_the_position_writes_under_what_the_author_sets(self):
        self.assertEqual(50, self._born()['quality'], 'the schema position spreads')
        self.assertEqual(80, self._born(post={'speed': '80'})['quality'], 'a posted position')
        self.assertEqual(31, self._born(post={'speed': '80', 'quality': '31'})['quality'],
                         'the fine setting wins')
        self.assertEqual(85, user_settings.new_element_settings(
            self.user, self.app, self.schema, self.model, context={'nature': 'text'})['quality'],
            'counter-proof : nothing written for what the source does not cover — the schema default')

    def test_what_the_slider_wrote_is_not_kept_as_a_gesture(self):
        user_settings.save_panel_settings(self.user, self.app, self.schema, {'quality': '70'})
        self.assertEqual(70, self._born()['quality'], "the author's kept setting wins")
        # The panel posts what it shows : the position's effect is not a gesture — the kept
        # setting is withdrawn, so the slider writes again.
        user_settings.save_panel_settings(self.user, self.app, self.schema,
                                          {'speed': '60', 'quality': '60', 'flip': 'true'},
                                          context={'nature': 'image'})
        kept = user_settings.read_panel_settings(self.user, self.app, self.schema)
        self.assertEqual((60, 85, False), (kept['speed'], kept['quality'], kept['flip']),
                         'the switch it wrote, posted as text, is not kept either')
        self.assertEqual(60, self._born()['quality'])
        # Counter-proof : a value the slider did NOT write is a gesture, kept.
        user_settings.save_panel_settings(self.user, self.app, self.schema,
                                          {'speed': '60', 'quality': '42'}, context={'nature': 'image'})
        self.assertEqual(42, self._born()['quality'])

    def test_every_source_named_by_a_schema_is_registered(self):
        """2026-11-27 : the converter's source was keyed by its APP name, which a twin's generation
        renames (`converter` → `converter_01`) — the twin declared a source nobody registers, and
        its births and its note said nothing. A source key is never an app name ; every one that
        a declared schema names (twins included) has its declination."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.effect_sources import _SOURCES
        from wama.common.utils.param_schema import _pget, declared_param_schemas
        declared = []
        for app in APP_CATALOG:
            for schema_name, schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).items():
                for p in schema:
                    source = _pget(p, 'effect_source')
                    if source:
                        declared.append(source)
                        with self.subTest(app=app, schema=schema_name):
                            self.assertIn(source, _SOURCES)
                            self.assertNotIn(source, APP_CATALOG, 'a source key is not an app name')
        self.assertTrue(declared, 'no schema declares a slider that writes settings')

    def test_the_note_reads_the_common_route_of_the_source(self):
        from django.urls import reverse
        self.client.force_login(self.user)
        url = reverse('common:intent_effect', args=[self.SOURCE])
        self.assertEqual({'quality': 70, 'flip': True},
                         self.client.get(url, {'nature': 'image', 'position': '70'}).json()['effect'])
        self.assertEqual({}, self.client.get(url, {'nature': 'text', 'position': '70'}).json()['effect'])
        self.assertEqual({}, self.client.get(reverse('common:intent_effect', args=['unknown']),
                                             {'position': '70'}).json()['effect'])
        # The assistant reads the same route (`/api-outils` : a route gets its tool).
        from wama import tool_api as T
        self.assertEqual({'quality': 70, 'flip': True}, T.TOOL_REGISTRY['get_slider_effect'](
            self.user, self.SOURCE, 70, {'nature': 'image'})['effect'])


def _catalogue_row(key, **caps):
    """A catalogue row carrying `caps` — what the screen and the birth both read."""
    from wama.model_manager.models import AIModel
    AIModel.objects.create(model_key=key, name=key, model_type='diffusion',
                           source=key.split(':')[0], vram_gb=1.0, is_available=True,
                           is_downloaded=True, is_proposed=False,
                           capabilities={'task': 'text-to-image', **caps})


class TheChosenModelAtBirthAndAtLaunchTest(TestCase):
    """What the CHOSEN model sets (`param_schema.model_presets` : the size, the server twin of the
    `sizes` binding) is the birth's preset layer (2026-12-01) ; what it RECOMMENDS is left to it
    (Fabien, 2026-12-03 : « Vide = celui du modèle ») : a `model_range` is born EMPTY and read at
    launch on the model really drawn (`model_owned_values`) — an element under « auto » ran at 30
    steps and 7.5 whatever the model drawn."""

    SCHEMA = [
        {'name': 'model', 'type': 'select', 'default': 'auto', 'help_source': 'huggingface',
         'dom_id': 'm', 'contexts': ['panel', 'item']},
        {'name': 'steps', 'type': 'model_range', 'default': None, 'min': 1, 'max': 100, 'dom_id': 's',
         'contexts': ['panel', 'item'],
         'cap_from': {'field': 'model', 'capability': 'recommended_steps', 'mode': 'recommended'}},
        {'name': 'guidance', 'type': 'range', 'default': 7.5, 'min': 1, 'max': 20, 'dom_id': 'g',
         'contexts': ['panel', 'item'],
         'cap_from': {'field': 'model', 'capability': 'recommended_guidance', 'mode': 'note'}},
        {'name': 'width', 'type': 'number', 'default': 512, 'dom_id': 'w', 'contexts': ['panel', 'item'],
         'cap_from': {'field': 'model', 'capability': 'native_resolution', 'mode': 'sizes',
                      'pair': 'height'}},
        {'name': 'height', 'type': 'number', 'default': 512, 'dom_id': 'h',
         'contexts': ['panel', 'item']},
    ]

    def setUp(self):
        self.user = get_user_model().objects.create_user('model_at_birth_case', password='x')
        self.app = 'model_at_birth_case'
        self.model = _model('model', 'steps', 'guidance', 'width', 'height')
        # 512×512 (the schema's size) is below its bounds : the screen shows its native size.
        _catalogue_row('huggingface:Org/Distilled', recommended_steps=8, recommended_guidance=1.0,
                       native_resolution='1024x768', min_resolution=768, max_resolution=1344)

    def _born(self, **kw):
        return user_settings.new_element_settings(self.user, self.app, self.SCHEMA, self.model, **kw)

    def _save(self, **posted):
        user_settings.save_panel_settings(self.user, self.app, self.SCHEMA, posted)

    def test_the_size_is_the_models_and_the_steps_are_left_to_it(self):
        born = self._born(post={'model': 'huggingface:Org/Distilled', 'steps': ''})
        self.assertEqual((None, 1024, 768), (born.get('steps'), born['width'], born['height']))
        self.assertEqual(7.5, born['guidance'], "a `note` binding only says it : the schema decides")
        # A BARE id is read in the space the binding reads (`help_source`), as on screen.
        self.assertEqual(1024, self._born(post={'model': 'Org/Distilled'})['width'])

    def test_what_is_given_wins_and_nothing_known_leaves_the_schema(self):
        self.assertEqual((20, 1344), tuple(self._born(post={
            'model': 'huggingface:Org/Distilled', 'steps': '20', 'width': '1344'})[k] for k in ('steps', 'width')))
        for model in ('auto', 'huggingface:Org/Unknown'):
            with self.subTest(model=model):
                born = self._born(post={'model': model})
                self.assertEqual((None, 512, 512), (born.get('steps'), born['width'], born['height']))

    def test_the_launch_reads_the_model_really_drawn(self):
        """The element says « auto » ; the launch gives the key it drew."""
        from wama.common.utils.param_schema import model_owned_values
        element = SimpleNamespace(model='auto', steps=None, guidance=7.5)
        self.assertEqual({'steps': 8}, model_owned_values(self.SCHEMA, element, 'huggingface:Org/Distilled'))
        element.steps = 20
        self.assertEqual({'steps': 20}, model_owned_values(self.SCHEMA, element, 'huggingface:Org/Distilled'),
                         "the user's own value is always respected")
        # Nothing recommended : the key is ABSENT — the engine applies its own, none is made up.
        self.assertEqual({}, model_owned_values(self.SCHEMA, {'steps': None}, 'huggingface:Org/Unknown'))

    def test_a_size_the_model_offers_stays_as_on_screen(self):
        """The screen keeps a size the model offers or that fits its bounds (`sizeChoice`) : so
        does the birth (`size_choice`, its twin) — 512×512 under a model whose native is larger."""
        _catalogue_row('huggingface:Org/Roomy', native_resolution='1024x1024')
        born = self._born(post={'model': 'huggingface:Org/Roomy'})
        self.assertEqual((512, 512), (born['width'], born['height']))

    def test_what_the_model_sets_is_not_kept_as_the_authors_choice(self):
        """The screen WRITES the size when the model is chosen, and the panel posts what it shows :
        kept, it would come back under ANOTHER model (a tool, an import)."""
        _catalogue_row('huggingface:Org/Full', native_resolution='1024x1024', min_resolution=1024)
        self._save(model='huggingface:Org/Distilled', steps='', width='1024', height='768')
        born = self._born(post={'model': 'huggingface:Org/Full'})
        self.assertEqual((None, 1024, 1024), (born.get('steps'), born['width'], born['height']))
        # Counter-proof : a value the author set is kept — until given back to the model.
        self._save(model='huggingface:Org/Distilled', steps='12')
        self.assertEqual(12, self._born(post={'model': 'huggingface:Org/Full'})['steps'])
        self._save(model='huggingface:Org/Distilled', steps='')
        self.assertIsNone(self._born(post={'model': 'huggingface:Org/Full'}).get('steps'))

    def test_a_choice_equal_to_the_schema_default_is_kept_under_a_model_setting_otherwise(self):
        """Revérification of 2026-12-01 : 512×512 posted under a model that sets its native size
        equals the schema's default — removed as « a default », the next birth took the native."""
        self._save(model='huggingface:Org/Distilled', width='512', height='512')
        self.assertEqual(512, self._born(post={'model': 'huggingface:Org/Distilled'})['width'])
        self.assertEqual(512, user_settings.read_panel_settings(self.user, self.app, self.SCHEMA)['width'])

    def test_the_panel_reopens_on_what_the_kept_model_sets(self):
        self._save(model='huggingface:Org/Distilled', steps='', width='1024', height='768')
        shown = user_settings.read_panel_settings(self.user, self.app, self.SCHEMA)
        self.assertEqual(('huggingface:Org/Distilled', 1024, None),
                         (shown['model'], shown['width'], shown['steps']))
        self.assertEqual(1024, self._born()['width'], 'what the panel shows is what is born')
        # Counter-proof : under « auto » the schema decides, on screen and at birth.
        self._save(model='auto')
        self.assertEqual(512, user_settings.read_panel_settings(self.user, self.app, self.SCHEMA)['width'])

    def _schemas(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import declared_param_schemas
        for app, spec in APP_CATALOG.items():
            if not (spec or {}).get('sandbox'):
                for name, schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).items():
                    yield app, name, schema

    def test_every_writing_binding_of_an_app_schema_is_born_with_its_models_value(self):
        """Every app schema whose bindings WRITE a value (`MODEL_PRESET_MODES`) — its real model
        class, a catalogue row in the space its model field reads : no app named here."""
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.param_schema import MODEL_PRESET_MODES, cap_bindings
        seen = 0
        for app, name, schema in self._schemas():
            writing = [(p, cf) for p in schema for cf in cap_bindings(p)
                       if cf.get('mode') in MODEL_PRESET_MODES]
            if not writing:
                continue
            model_p = next(q for q in schema if q['name'] == writing[0][1]['field'])
            key = f"{model_p.get('help_source')}:birth-sets-{name.lower()}"
            # A lower bound above every schema's own size : the native size is what the screen shows.
            _catalogue_row(key, native_resolution='896x512', min_resolution=896)
            expected = {}
            for p, cf in writing:
                self.assertEqual('sizes', cf['mode'], 'give this mode its expected value')
                expected.update({p['name']: 896, cf['pair']: 512})
            born = user_settings.new_element_settings(
                self.user, app, schema, DetailRegistry.get(app)['model'], post={model_p['name']: key})
            with self.subTest(app=app, schema=name):
                self.assertEqual(expected, {k: born.get(k) for k in expected})
            seen += 1
        self.assertGreaterEqual(seen, 1, 'an app offers the sizes of its model')

    def test_every_setting_left_to_the_model_is_born_empty_and_read_at_launch(self):
        """Every `model_range` an app carries : a nullable column, no schema default, one binding
        that names the model's value — and the launch reads it."""
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.param_schema import MODEL_RANGE, cap_bindings, model_owned_values
        from wama.tool_api import _arg_text
        seen = 0
        for app, name, schema in self._schemas():
            for p in (q for q in schema if q.get('type') == MODEL_RANGE):
                model = DetailRegistry.get(app)['model']
                capability, = [cf['capability'] for cf in cap_bindings(p) if cf.get('mode') == 'recommended']
                key = f'huggingface:Org/launch-{app}-{name}-{p["name"]}'
                _catalogue_row(key, **{capability: 7})
                with self.subTest(app=app, schema=name, setting=p['name']):
                    self.assertTrue(model._meta.get_field(p['name']).null, 'empty must be storable')
                    self.assertIsNone(p.get('default'))
                    born = user_settings.new_element_settings(self.user, app, schema, model,
                                                              post={p['name']: ''})
                    self.assertIsNone(born.get(p['name']))
                    self.assertEqual(7, model_owned_values(schema, born, key)[p['name']])
                    self.assertIn('vide : valeur du modèle', _arg_text(p, None), 'the assistant is told')
                seen += 1
        self.assertGreaterEqual(seen, 4, 'steps and guidance, image and video')


REAL_APPS = ('anonymizer', 'avatarizer', 'composer', 'converter', 'describer', 'enhancer',
             'imager', 'reader', 'synthesizer', 'transcriber')


class BirthSettingsCriterionTest(SimpleTestCase):
    """Every departure from the common cascade turns the criterion red — the counter-proof that
    it MEASURES (`/contre-epreuve`)."""

    def _state(self, files, names=('quality', 'model')):
        with tempfile.TemporaryDirectory() as d:
            for rel, text in files.items():
                (Path(d) / rel).write_text(text, encoding='utf-8')
            app = checker._AppFiles('fake')
            app.root = Path(d)
            with mock.patch.object(checker, '_declared_setting_names', return_value=set(names)):
                return checker._birth_settings_common(app)[0]

    def test_each_local_cascade_turns_red_and_the_brick_alone_is_green(self):
        brick = "def new_x(user, post=None):\n    return new_element_settings(user, 'x', P, M, post=post)\n"
        cases = (
            ({'views.py': brick}, True),
            # Defaults copied from the schema into the preferences read.
            ({'views.py': brick + "last = get_user_app_settings(user, 'x', {'quality': 85})\n"}, 'partial'),
            ({'views.py': "last = get_user_app_settings(user, 'x', {\n    'quality': 85})\n"}, False),
            # Schema defaults WITHOUT the author's preferences.
            ({'views.py': "birth = applicable_defaults(SCH, {'media_type': t})\n"}, False),
            # A DECLARED setting given a default in the view.
            ({'views.py': brick + "q = request.POST.get('quality', 85)\n"}, 'partial'),
            ({'views.py': brick + "m = request.POST.get('model', 'auto')\n"}, 'partial'),
            # An undeclared name is not a setting (`restart`, `url`) — nothing to port.
            ({'views.py': brick + "r = request.POST.get('restart', '0')\n"}, True),
            # An empty default is not a value written in the view.
            ({'views.py': brick + "m = request.POST.get('model', '')\n"}, True),
            # A remembered value keyed by a variable is an app rule, not a copied schema default
            # (the converter's last format per nature, `format_router`).
            ({'views.py': brick + "get_user_app_settings(user, app, {key: ''})\n"}, True),
            # A comment that tells the brick is not a call of it.
            ({'views.py': "# new_element_settings(user, ...) told\n"}, False),
            # A test that calls the brick does not make the app born by it.
            ({'tests_x.py': brick}, False),
        )
        for files, expected in cases:
            with self.subTest(files=files):
                self.assertEqual(expected, self._state(files))

    def test_the_ten_apps_today(self):
        """What IS, measured — each port moves one app to True, and this line with it."""
        states = {a: checker._birth_settings_common(checker._AppFiles(a))[0] for a in REAL_APPS}
        self.assertEqual({'anonymizer': True, 'avatarizer': True, 'composer': True,
                          'converter': True, 'describer': True, 'enhancer': True,
                          'imager': True, 'reader': True, 'synthesizer': True,
                          'transcriber': True}, states)


#: The assistant's creation tools, each born by its APP's birth function — the one its card deposit
#: and the file manager's import call (2026-10-29). One row per app : the tool, its call, the birth
#: function, and one setting the spy adds to what that function returns. The converter is not here:
#: all its ways in go through `apply_birth_settings`, another shape (it sets an existing job).
#: Since 2026-11-26 every tool is the creator DERIVED from the card (`_card_creator`), which posts
#: the card's deposit view : `@<nature>` names the tool's file port of that nature (read at its
#: signature — the ports come from the catalogue), `@text` its text port.
TOOL_BIRTHS = (
    ('anonymizer', 'add_to_anonymizer', {'@image': 'png', 'precision_level': 60},
     'wama.anonymizer.views.new_media_settings', 'Media', 'blur_ratio', 41),
    # The AUDIO proposes the avatar job's settings (the card's rule : `create`), the avatar does not.
    ('avatarizer', 'add_to_avatarizer', {'@audio': 'wav', '@image': 'png', 'language': 'en'},
     'wama.avatarizer.views.new_avatar_settings', 'AvatarJob', 'bbox_shift', 3),
    ('composer', 'add_to_composer', {'@text': 'a calm piano'},
     'wama.composer.views.new_generation_settings', 'ComposerGeneration', 'duration', 13.0),
    ('describer', 'add_to_describer', {'@image': 'png', 'output_language': 'en'},
     'wama.describer.views.new_description_settings', 'Description', 'max_length', 321),
    ('enhancer', 'add_to_enhancer', {'@image': 'png', 'denoise': True},
     'wama.enhancer.views.new_enhancement_settings', 'Enhancement', 'blend_factor', 0.3),
    ('imager', 'add_to_imager', {'@text': 'a cat', 'num_images': 2},
     'wama.imager.views.new_generation_settings', 'ImageGeneration', 'steps', 13),
    ('reader', 'add_to_reader', {'@image': 'png', 'mode': 'printed'},
     'wama.reader.views.new_reading_settings', 'ReadingItem', 'language', 'xx'),
    ('synthesizer', 'add_to_synthesizer', {'@text': 'Bonjour à tous.', 'pitch': 1.2},
     'wama.synthesizer.views.new_synthesis_settings', 'VoiceSynthesis', 'speed', 1.3),
    ('transcriber', 'add_to_transcriber', {'@audio': 'wav', 'preprocess_audio': True},
     'wama.transcriber.views.new_transcript_settings', 'Transcript', 'hotwords', 'zz-sentinel'),
)


def _tool_port(tool_name, role):
    """The argument of `tool_name` for `@<role>` : its text port (`@text`), or its file port that
    takes that nature — a port whose token accepts it, else a port of the card that lists it."""
    import inspect

    from wama import tool_api as T
    from wama.common.app_registry import studio_node_ports
    from wama.common.utils.app_modes import INPUT_TYPES
    names = [n for n, p in inspect.signature(T.TOOL_REGISTRY[tool_name]).parameters.items()
             if p.kind is p.KEYWORD_ONLY and n != 'domain']
    if role == 'text':
        return next(n for n in names if (INPUT_TYPES.get(n) or {}).get('kind') == 'text')
    by_token = next((n for n in names if (INPUT_TYPES.get(n) or {}).get('accept') == role), None)
    if by_token:
        return by_token
    ports = {p['id']: p for p in (studio_node_ports(tool_name[len('add_to_'):]) or {}).get('inputs') or []}
    return next(n for n in names if role in ((ports.get(n) or {}).get('types') or ())
                or (INPUT_TYPES.get(n) or {}).get('kind') == 'file' and not (INPUT_TYPES.get(n) or {}).get('accept'))


def _posted(args, kw):
    """What a birth function was GIVEN as posted : its `post` keyword, or the first dict-like
    positional (the imager passes the deposit's `request.POST` by position)."""
    if kw.get('post') is not None:
        return kw['post']
    return next((a for a in args[1:] if hasattr(a, 'get') and hasattr(a, 'keys')), {})

_PNG = bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000'
                     '1f15c4890000000d49444154789c6360000000000200015e2b4d6b0000000049454e44ae426082')


def _wav():
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b'\x00\x00' * 8000)
    return buf.getvalue()


class ToolsAreBornLikeACardDepositTest(TestCase):
    """An element created by the assistant (or a Studio node, which calls the same tool) is born
    like a card deposit: by its app's birth function, given what the call gave. Before, eight tools
    wrote their own defaults in their signature (`musicgen-small` and 10 s against the schema's
    « auto » and 210 s, `hunyuan-image-2.1` against « auto »…) and ignored the author's retained
    settings. The spy adds one value to what the birth function returns : the element must carry
    it — whichever path the tool takes, it is the app's birth that decides."""

    def setUp(self):
        from django.conf import settings
        # An account that may use every app : the tool passes the app's gate (`_refus_app`), the
        # birth is what is measured here.
        self.user = get_user_model().objects.create_superuser('tool_birth_case', password='x')
        self.temp = Path(settings.MEDIA_ROOT) / f'users/{self.user.id}/temp'
        self.temp.mkdir(parents=True, exist_ok=True)
        self.files = {'png': self.temp / 'tool_birth.png', 'wav': self.temp / 'tool_birth.wav'}
        self.files['png'].write_bytes(_PNG)
        self.files['wav'].write_bytes(_wav())

    def tearDown(self):
        # By the paths created here, never by `MEDIA_ROOT` (AGENTS.md).
        for path in self.files.values():
            path.unlink(missing_ok=True)

    def _call(self, kwargs, tool=None):
        out = {}
        for key, value in kwargs.items():
            if isinstance(value, str) and value in self.files:
                value = f'users/{self.user.id}/temp/{self.files[value].name}'
            out[_tool_port(tool, key[1:]) if key.startswith('@') else key] = value
        return out

    def test_each_creation_tool_births_by_its_apps_function(self):
        from importlib import import_module

        from django.apps import apps as django_apps
        from wama import tool_api as T
        for app, tool, kwargs, birth, model_name, name, value in TOOL_BIRTHS:
            with self.subTest(app=app):
                module, attr = birth.rsplit('.', 1)
                original = getattr(import_module(module), attr)
                seen = []

                def spy(*args, _original=original, _name=name, _value=value, **kw):
                    seen.append(_posted(args, kw))
                    return {**_original(*args, **kw), _name: _value}

                with mock.patch(birth, side_effect=spy), \
                        mock.patch('celery.app.task.Task.apply_async',
                                   return_value=mock.Mock(id='no-task')):
                    out = T.TOOL_REGISTRY[tool](self.user, **self._call(kwargs, tool))
                self.assertNotIn('error', out, out)
                self.assertTrue(seen, f'{tool} does not call {birth}')
                given = {k: v for k, v in kwargs.items() if not k.startswith('@') and k != 'model'}
                for key, val in given.items():
                    # A deposit view gives its birth the POSTED form : the values are its text.
                    self.assertEqual(str(val), str(seen[-1].get(key)),
                                     f'{key} given, not posted to the birth')
                element = django_apps.get_model(app, model_name).objects.get(pk=out['item_id'])
                self.assertEqual(value, getattr(element, name),
                                 f'{tool} : the element does not carry what its birth returned')


class ADepositIsTurnedDownWholeTest(TestCase):
    """The deposit of every app's card, through its own route : a value the schema cannot apply is
    named (400) and NOTHING is created (2026-12-04 — the card was born with the default, silently).
    The form posted is the one the creation tool gives that route ; only its bad value is ours."""

    setUp = ToolsAreBornLikeACardDepositTest.setUp
    tearDown = ToolsAreBornLikeACardDepositTest.tearDown
    _call = ToolsAreBornLikeACardDepositTest._call

    def test_nothing_is_created_by_a_deposit_whose_setting_cannot_be_read(self):
        from django.apps import apps as django_apps
        from django.urls import reverse

        from wama import tool_api as T
        from wama.common.utils.param_schema import NUMERIC_TYPES, schema_for_app
        self.client.force_login(self.user)
        for app, tool, kwargs, _birth, model_name, *_ in TOOL_BIRTHS:
            seen = []
            with mock.patch.object(T, '_poster_vue', side_effect=lambda user, a, route, args, data=None: (
                    seen.append((route, data)), (400, {}))[1]):
                T.TOOL_REGISTRY[tool](self.user, **self._call(kwargs, tool))
            (route, form), = seen
            schema = [p if isinstance(p, dict) else p.to_dict() for p in schema_for_app(app)]
            name = next((p['name'] for p in schema if p['type'] in NUMERIC_TYPES
                         and 'panel' in (p.get('contexts') or ())), None)
            bad = {name: 'beaucoup'} if name else {next(
                p['name'] for p in schema if p['type'] == 'toggle'): 'perhaps'}
            model = django_apps.get_model(app, model_name)
            with self.subTest(app=app, posted=bad), \
                    mock.patch('celery.app.task.Task.apply_async', return_value=mock.Mock(id='no-task')):
                before = model.objects.count()
                r = self.client.post(reverse(f'{app}:{route}'), {**form, **bad})
                self.assertEqual(400, r.status_code, r.content[:300])
                self.assertIn('refusé', r.json()['error'])
                self.assertEqual(before, model.objects.count())
                # Counter-proof : the same form without it creates the element.
                r = self.client.post(reverse(f'{app}:{route}'), form)
                self.assertEqual((200, before + 1), (r.status_code, model.objects.count()), r.content[:300])


class AComposedSettingIsBornWholeTest(TestCase):
    """2026-12-03 (fresh reviewer) : `add_to_anonymizer(classes2blur=['face', 'plate'])` created a media
    that blurred the plates only — a form repeats a list, and the birth read its last value ; a table
    lost its values. Every composed setting (list, table of numbers, span) of every app a tool creates."""

    setUp = ToolsAreBornLikeACardDepositTest.setUp
    tearDown = ToolsAreBornLikeACardDepositTest.tearDown
    _call = ToolsAreBornLikeACardDepositTest._call

    def test_a_tool_gives_every_composed_setting_whole(self):
        from django.apps import apps as django_apps

        from wama import tool_api as T
        from wama.common.tests.tests_item_settings_contract import _writable_fields
        from wama.common.utils.param_schema import schema_for_app
        measured = []
        for app, tool, kwargs, _birth, model_name, *_ in TOOL_BIRTHS:
            model = django_apps.get_model(app, model_name)
            schema = [p if isinstance(p, dict) else p.to_dict() for p in schema_for_app(app)]
            # SEVERAL models (a list in place of the key, 2026-12-21) : a tool only takes models the
            # catalogue serves (`_domain_settings`) — the list it can always give is `["auto"]`, the
            # auto with several models, first of the contract's values. Until 2026-12-26 the whole
            # list was read as ONE key and the creator raised ; this test was red since the 21st.
            catalogue = {p['name'] for p in schema if p.get('options_source') == 'catalog'}
            composed = {name: values[0 if name in catalogue else -1]
                        for name, values in _writable_fields(model, schema)
                        if isinstance(values[-1], (list, dict))}
            if not composed:
                continue
            with self.subTest(app=app), \
                    mock.patch('celery.app.task.Task.apply_async', return_value=mock.Mock(id='no-task')):
                for name in catalogue & set(composed):
                    # Each model of a list is judged as if it were alone : an unknown one is named.
                    unknown = dict(_writable_fields(model, schema))[name][-1]
                    out = T.TOOL_REGISTRY[tool](self.user, **{**self._call(kwargs, tool), name: unknown})
                    self.assertIn(unknown[0], out.get('error', ''), out)
                # What the birth of the table already gives (a switch) yields to its composed value.
                out = T.TOOL_REGISTRY[tool](self.user, **{**self._call(kwargs, tool), **composed})
                self.assertNotIn('error', out, out)
                element = model.objects.get(pk=out['item_id'])
                self.assertEqual(composed, {name: getattr(element, name) for name in composed})
                measured += composed
        self.assertIn('classes2blur', measured)

    def test_a_form_that_repeats_a_list_is_read_whole(self):
        from django.http import QueryDict

        from wama.common.utils.param_schema import coerce_schema_values
        schema = [{'name': 'classes', 'type': 'multiselect'}]
        read = lambda query: coerce_schema_values(schema, QueryDict(query)).get('classes')  # noqa: E731
        self.assertEqual(['face', 'plate'], read('classes=face&classes=plate'))
        self.assertEqual(['face', 'plate'], read('classes=%5B%22face%22%2C%22plate%22%5D'),
                         'the JSON of the hidden field')
        self.assertEqual([], read('classes=%5B%5D'))
        self.assertIsNone(read('other=1'), 'absent is not empty')


class AToolCallLeavesTheAuthorsPanelTest(TestCase):
    """The tool REPLAYS the card's deposit (`_card_creator`, 2026-11-26), whose view keeps what it
    receives as the author's panel (`save_panel_settings`). What a call gave is not what the author
    set on screen : a replayed gesture writes nothing there (`user_settings.replayed_gesture`) — a
    Studio node creating a hundred elements does not rewrite its author's panel a hundred times."""

    setUp = ToolsAreBornLikeACardDepositTest.setUp
    tearDown = ToolsAreBornLikeACardDepositTest.tearDown
    _call = ToolsAreBornLikeACardDepositTest._call

    def _panel(self):
        from wama.common.models import UserAppSetting
        return sorted((a, n, repr(v)) for a, n, v in
                      UserAppSetting.objects.filter(user=self.user).values_list('app', 'name', 'value'))

    def test_no_tool_call_writes_the_authors_panel(self):
        from wama import tool_api as T
        for app, tool, kwargs, *_ in TOOL_BIRTHS:
            with self.subTest(app=app), \
                    mock.patch('celery.app.task.Task.apply_async', return_value=mock.Mock(id='no-task')):
                before = self._panel()
                out = T.TOOL_REGISTRY[tool](self.user, **self._call(kwargs, tool))
                self.assertNotIn('error', out, out)
                self.assertEqual(before, self._panel(), f'{tool} wrote the author’s panel')


#: A schema that DECLARES a proposal — for the guards below, whatever the app really declares.
_PROPOSING = {'schemas': {'X_PARAMS_JSON': [
    {'name': 'proposed', 'default_from': {'port': 'any', 'property': 'duration'}}]}}


class FilesProposeAtBirthTest(TestCase):
    """A gesture that HOLDS a file hands it to the birth (`inputs_by_port`, `Param.default_from`,
    2026-10-29) — the generated twins did, the original apps did not (`d6f88032` then this port).
    Covered : the assistant's creation tools that receive a file, and « Envoyer vers… »."""

    setUp = ToolsAreBornLikeACardDepositTest.setUp
    tearDown = ToolsAreBornLikeACardDepositTest.tearDown
    _call = ToolsAreBornLikeACardDepositTest._call

    def test_the_file_goes_to_the_work_port_of_its_nature(self):
        # The ports derive from the installed models (empty catalogue here) : they are given, as
        # the enhancer has them with its models — audio first, then image/video/audio.
        ports = {'inputs': [{'id': 'work_audio', 'group': 'travail', 'types': ['audio']},
                            {'id': 'work_file', 'group': 'travail', 'types': ['image', 'video', 'audio']},
                            {'id': 'reference_voice', 'group': 'reference', 'types': ['audio']}]}
        with mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                        return_value=_PROPOSING), \
                mock.patch('wama.common.app_registry.studio_node_ports', return_value=ports):
            self.assertEqual({'work_file': 'a.png', 'work_audio': 'b.wav'},
                             user_settings.inputs_by_port('enhancer', 'a.png', 'b.wav', None))

    def test_no_port_is_read_when_the_app_proposes_nothing(self):
        with mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                        return_value={'schemas': {'X_PARAMS_JSON': [{'name': 'plain'}]}}), \
                mock.patch('wama.common.app_registry.studio_node_ports',
                           side_effect=AssertionError('ports read for nothing')):
            self.assertEqual({}, user_settings.inputs_by_port('enhancer', 'a.png'))

    def _seen_inputs(self, birth, gesture):
        from importlib import import_module
        module, attr = birth.rsplit('.', 1)
        original = getattr(import_module(module), attr)
        seen = []

        def spy(*args, **kw):
            seen.append(kw.get('inputs') or {})
            return original(*args, **kw)

        with mock.patch(birth, side_effect=spy), \
                mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                           return_value=_PROPOSING), \
                mock.patch('celery.app.task.Task.apply_async', return_value=mock.Mock(id='no-task')):
            gesture()
        return seen

    def test_each_tool_holding_a_file_hands_it_to_the_birth(self):
        from wama import tool_api as T
        for app, tool, kwargs, birth, *_ in TOOL_BIRTHS:
            if not any(v in self.files for v in kwargs.values() if isinstance(v, str)):
                continue
            # The files alone : the schema is replaced by a proposing one here, and the creator
            # judges a setting on the schema — a setting of the real schema would be turned down.
            files = {k: v for k, v in kwargs.items() if k.startswith('@')}
            with self.subTest(app=app):
                seen = self._seen_inputs(birth, lambda: T.TOOL_REGISTRY[tool](
                    self.user, **self._call(files, tool)))
                self.assertTrue(seen and seen[-1], f'{tool} : the birth got no file')
                names = {str(getattr(v, 'name', v)) for v in seen[-1].values()}
                self.assertTrue(any(n.endswith(('tool_birth.png', 'tool_birth.wav')) for n in names),
                                f'{tool} : not the file it received ({names})')

    def test_each_import_hands_its_file_to_the_birth(self):
        from wama.filemanager.views import IMPORTERS
        rows = (('anonymizer', 'png', 'wama.anonymizer.views.new_media_settings'),
                ('describer', 'png', 'wama.describer.views.new_description_settings'),
                ('enhancer', 'png', 'wama.enhancer.views.new_enhancement_settings'),
                ('enhancer', 'wav', 'wama.enhancer.views.new_audio_settings'),
                ('imager', 'png', 'wama.imager.views.new_generation_settings'),
                ('reader', 'png', 'wama.reader.views.new_reading_settings'),
                ('transcriber', 'wav', 'wama.transcriber.views.new_transcript_settings'),
                ('converter', 'png', 'wama.converter.views.apply_birth_settings'))
        for app, kind, birth in rows:
            with self.subTest(app=app, kind=kind):
                seen = self._seen_inputs(birth, lambda: IMPORTERS[app](self.files[kind], self.user))
                self.assertTrue(seen and seen[-1], f'import to {app} : the birth got no file')
