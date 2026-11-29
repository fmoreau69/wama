"""The creation tool of a sandbox TWIN — derived from the twin's OWN card (2026-11-26, `R250`).

Until then a twin received its source's tool RE-TARGETED by a hidden `app_label` (2026-10-29,
`sandbox.retarget_callable`) : it replayed the source's glue, not the twin's card. Now every app
that declares its triad gets `tool_api._card_creator(<label>)`, twins included.

What is held : no tool announces nor accepts an app label — a model never chooses the app it
writes into ; a twin's tool is the derived creator of the TWIN (its label fixed by construction),
named `add_to_<twin>` ; a twin not installed, without its triad, or whose name is already taken
gets nothing.
"""
from unittest import mock

from django.test import TestCase

from wama import tool_api as T


class AppLabelIsInternalTest(TestCase):

    def test_no_creation_tool_takes_an_app_label(self):
        for name in sorted(T.TOOL_REGISTRY):
            if not name.startswith('add_to_'):
                continue
            with self.subTest(tool=name):
                self.assertNotIn('app_label', T._tool_signature(T.TOOL_REGISTRY[name]).parameters)

    def test_a_caller_cannot_pass_app_label(self):
        port = T.primary_arg_name('add_to_reader')
        kept, _ignored = T.sanitize_tool_args('add_to_reader', {port: 'x.pdf', 'app_label': 'reader_01'})
        self.assertEqual('x.pdf', kept[port])
        self.assertNotIn('app_label', kept)

    def test_no_description_announces_it(self):
        for name, described in T.tool_descriptions().items():
            with self.subTest(tool=name):
                self.assertNotIn('app_label', described['args'])


class TwinCreatorIsDerivedTest(TestCase):

    def _register(self, registry, entries, installed):
        # The module namespace too : the derivation publishes `add_to_<twin>` there as well, and a
        # stand-in left behind would be what the NEXT test of the run calls.
        with mock.patch.dict(vars(T)), \
                mock.patch.dict(T.TOOL_REGISTRY, registry, clear=True), \
                mock.patch('wama.common.sandbox.load_registry', return_value=entries), \
                mock.patch('wama.common.sandbox.sandbox_labels', return_value=installed), \
                mock.patch.dict(T.TRIAD_SPECS, {'reader_01': T.TRIAD_SPECS.get('reader') or {}}):
            T._register_twin_creators()
            return dict(T.TOOL_REGISTRY)

    def test_the_twin_tool_is_the_derived_creator_of_the_twin(self):
        registry = self._register({}, [{'label': 'reader_01', 'generated_from': 'reader'}], ['reader_01'])
        twin = registry['add_to_reader_01']
        self.assertEqual('add_to_reader_01', twin.__name__)
        self.assertEqual('_card_creator.<locals>.creator', twin.__code__.co_qualname,
                         'the derived creator, not a re-targeted source tool')
        self.assertNotIn('app_label', T._tool_signature(twin).parameters)
        with mock.patch.object(T, '_deposit_on_card', return_value={'item_id': 1}) as deposit:
            twin(None)
        self.assertEqual('reader_01', deposit.call_args.args[1],
                         'it deposits on the TWIN, its label fixed by construction')

    def test_a_twin_not_installed_or_without_its_triad_gets_nothing(self):
        registry = self._register({}, [{'label': 'reader_01', 'generated_from': 'reader'},
                                       {'label': 'nowhere_01', 'generated_from': 'reader'}],
                                  ['nowhere_01'])
        self.assertEqual(set(), set(registry), 'reader_01 not installed ; nowhere_01 has no triad')

    def test_a_name_already_taken_is_kept(self):
        def kept(user, **params):
            return {'item_id': 1}
        registry = self._register({'add_to_reader_01': kept},
                                  [{'label': 'reader_01', 'generated_from': 'reader'}], ['reader_01'])
        self.assertIs(kept, registry['add_to_reader_01'])
